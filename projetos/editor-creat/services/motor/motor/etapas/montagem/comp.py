"""COMP: junta os planos, aplica os FX, põe o overlay do kit por cima e codifica o vídeo final COM o áudio numa passada só
(V2/py/comp.py + pesquisa B: PNG direto no overlay + x264 veryfast, sem intermediário).

Saída: H.264 high yuv420p bt709 (faixa tv), grão leve (evita banding), AAC 48 kHz 256k, faststart — o formato que o QA confere.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas import pessoa as PESSOA
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import maos as MAOS
from motor.etapas.montagem.comum import _sem_recurso, quadro


def _cv2():
    import cv2
    cv2.setNumThreads(2)
    return cv2


def filter_threads() -> str:
    """27/11 (teto de 1000 processos do contêiner): o filtro do ffmpeg abre uma thread por núcleo VISÍVEL (o host inteiro,
    no Railway). Teto fixo, nunca 1 (leitor 4K com 1 ficou 70 a 85% mais lento)."""
    try:
        n = int(os.environ.get("EDITOR_FFMPEG_FILTER_THREADS") or 2)
    except ValueError:
        n = 2
    return str(max(2, n))


TENTATIVAS_LEITOR = 4


def leitor(arq: str, W: int, H: int, pular_s: float = 0.0):
    """Quadros BGR do plano a partir de `pular_s`. Para começar no quadro n, passe meio quadro ANTES de n (ver `pular` em
    `_compor`): o -ss sai com 4 casas e, arredondado para cima, a busca exata do ffmpeg descarta o próprio quadro n."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-filter_threads", filter_threads()]
    if pular_s > 0:
        cmd += ["-ss", f"{pular_s:.4f}"]
    cmd += ["-i", arq, "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=bgr24", "-f", "rawvideo", "-"]
    n = W * H * 3
    # 27/11: o stderr fica num arquivo temporário (não DEVNULL) para separar a falta momentânea de thread (EAGAIN) do
    # arquivo ruim; sem nenhum quadro por EAGAIN, tenta de novo em vez de o plano sair congelado no último quadro.
    for tentativa in range(TENTATIVAS_LEITOR):
        if tentativa:
            time.sleep(0.25 * (2 ** (tentativa - 1)))
        with tempfile.TemporaryFile() as err:
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, bufsize=n * 2)
            except BlockingIOError:                       # o próprio fork foi negado (mesmo teto): mesma espera curta
                if tentativa == TENTATIVAS_LEITOR - 1:
                    raise
                continue
            lidos, rc = 0, None
            try:
                while True:
                    b = p.stdout.read(n)
                    if len(b) < n:
                        break
                    lidos += 1
                    yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
                rc = p.wait()
            finally:
                p.stdout.close()
                if p.poll() is None:
                    p.kill()
                p.wait()
            if rc == 0 or lidos or tentativa == TENTATIVAS_LEITOR - 1:
                return
            err.seek(0)
            if not _sem_recurso(err.read()[-4000:]):
                return


def _ler_png(p: str):
    """Lê e prepara um PNG do kit (roda no pool: o imread do OpenCV solta o GIL). 27/11: guarda rgb e alfa em uint8 e só a
    caixa y0:y1 x x0:x1 que tem alfa (antes: uint16 na largura inteira, o dobro da memória e conta nos px vazios)."""
    cv2 = _cv2()
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if o is None:
        return None
    if o.ndim == 3 and o.shape[2] == 4:
        a = o[:, :, 3]
        ys = np.flatnonzero(a.any(1))
        if not len(ys):
            return None
        y0, y1 = int(ys[0]), int(ys[-1]) + 1
        xs = np.flatnonzero(a[y0:y1].any(0))
        x0, x1 = int(xs[0]), int(xs[-1]) + 1
        return ("rgba", y0, y1, np.ascontiguousarray(o[y0:y1, x0:x1, :3]), np.ascontiguousarray(a[y0:y1, x0:x1, None]), x0, x1)
    return ("opaco", o[:, :, :3] if o.ndim == 3 else cv2.cvtColor(o, cv2.COLOR_GRAY2BGR))


def _tem_png(p: str) -> bool:
    """Só a presença (a passada prévia não guarda o quadro): PNG legível e com algum alfa."""
    cv2 = _cv2()
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if o is None:
        return False
    return bool(o[:, :, 3].any()) if (o.ndim == 3 and o.shape[2] == 4) else True


def _rgba(val):
    """(y0, y1, x0, x1, rgb, al) de uma camada rgba; aceita o formato antigo (largura inteira, sem x0:x1)."""
    y0, y1, rgb, al = val[1:5]
    x0, x1 = (val[5], val[6]) if len(val) > 5 else (0, rgb.shape[1])
    return y0, y1, x0, x1, rgb, al


def _misturar(base: np.ndarray, rgb: np.ndarray, al: np.ndarray) -> np.ndarray:
    """Alfa do kit sobre a base, em inteiro: (base*(255-a) + rgb*a + 127) // 255, a mesma conta de antes (bit a bit),
    com as operações nativas do OpenCV (de ~9 para ~2 ms numa faixa de 700 px)."""
    cv2 = _cv2()
    base, rgb = np.asarray(base, np.uint8), np.asarray(rgb, np.uint8)
    a8 = np.asarray(al, np.uint8).reshape(al.shape[:2])
    a3 = cv2.merge([a8] * 3)
    s = cv2.add(cv2.multiply(base, cv2.bitwise_not(a3), dtype=cv2.CV_16U), cv2.multiply(rgb, a3, dtype=cv2.CV_16U))
    s += 127
    s //= 255
    return s.astype(np.uint8)


class Overlay:
    """Lê os PNG do kit uma vez por arquivo (quadros repetidos são links físicos: mesmo inode = mesmo cache).

    27/11 (velocidade do comp): com `pool`, os PNG k+1..k+3 são lidos em outra thread enquanto o quadro k é composto
    (um Future por inode, nunca o mesmo arquivo duas vezes). O cache é LRU de 16 camadas (antes: até 65 e clear(), de 300
    a 900 MB de pico); o que é vazio fica num conjunto à parte, sem memória."""

    PROFUNDIDADE = 3
    LRU = 16

    def __init__(self, d: str | None, pool: ThreadPoolExecutor | None = None):
        self.d = d
        self.pool = pool
        self.cache: OrderedDict = OrderedDict()
        self.vazios: set = set()
        self.tem: dict = {}                         # inode -> tem conteúdo (passada prévia, sem guardar o quadro)
        self.voo: dict = {}                         # inode -> (quadro pedido, Future)
        self._inos: dict = {}
        self.lidos = 0                              # PNG decodificados (medida e teste)

    def _caminho(self, n: int) -> str:
        return os.path.join(self.d, f"quadro_{n:05d}.png")

    def _ino(self, n: int):
        if n not in self._inos:
            try:
                self._inos[n] = os.stat(self._caminho(n)).st_ino
            except FileNotFoundError:
                self._inos[n] = None
        return self._inos[n]

    def _sabido(self, ino) -> bool:
        return ino in self.cache or ino in self.vazios or self.tem.get(ino) is False

    def _guardar(self, ino, val):
        if val is None:
            self.vazios.add(ino)
            return
        self.cache[ino] = val
        self.cache.move_to_end(ino)
        while len(self.cache) > self.LRU:
            self.cache.popitem(last=False)

    def _antecipar(self, n: int, atual=None):
        for ino, (kq, f) in list(self.voo.items()):   # pedido que ficou para trás ou longe demais: solta (memória)
            if kq < n or kq > n + self.PROFUNDIDADE:
                f.cancel()
                del self.voo[ino]
        for j in range(n + 1, n + 1 + self.PROFUNDIDADE):
            ino = self._ino(j)
            if ino is None or ino == atual or ino in self.voo or self._sabido(ino):
                continue
            self.voo[ino] = (j, self.pool.submit(_ler_png, self._caminho(j)))
            self.lidos += 1

    def pegar(self, n: int):
        if not self.d:
            return None
        ino = self._ino(n)
        if ino is None:
            return None
        meu = self.voo.pop(ino, None)                  # o pedido deste inode sai antes da limpeza dos atrasados
        if self.pool is not None:
            self._antecipar(n, ino)
        if ino in self.cache:
            self.cache.move_to_end(ino)
            return self.cache[ino]
        if ino in self.vazios or self.tem.get(ino) is False:
            return None
        if meu is not None:
            val = meu[1].result()
        else:
            val = _ler_png(self._caminho(n))
            self.lidos += 1
        self._guardar(ino, val)
        return val

    def presentes(self, ks) -> list[int]:
        """Quadros de `ks` com camada (alfa não vazio). Cada inode é decodificado uma vez, em paralelo no pool, e só o sim/não
        fica guardado (antes a passada prévia preparava todo PNG em uint16, e o clear() jogava fora)."""
        if not self.d:
            return []
        ks = list(ks)
        falta: dict = {}
        for k in ks:
            ino = self._ino(k)
            if ino is not None and ino not in self.tem and ino not in self.cache and ino not in self.vazios:
                falta.setdefault(ino, self._caminho(k))
        caminhos = list(falta.values())
        if self.pool is not None and len(caminhos) > 1:
            res = list(self.pool.map(_tem_png, caminhos))
        else:
            res = [_tem_png(c) for c in caminhos]
        self.lidos += len(caminhos)
        self.tem.update(zip(falta.keys(), res))

        def tem(k):
            ino = self._ino(k)
            return ino is not None and (ino in self.cache or (ino not in self.vazios and self.tem.get(ino, False)))
        return [k for k in ks if tem(k)]

    @staticmethod
    def aplicar(base: np.ndarray, val) -> np.ndarray:
        if val is None:
            return base
        if val[0] == "opaco":
            return val[1].copy()
        y0, y1, x0, x1, rgb, al = _rgba(val)
        base[y0:y1, x0:x1] = _misturar(base[y0:y1, x0:x1], rgb, al)
        return base


def desfocar_fundo(img: np.ndarray, a: np.ndarray, forca: float) -> np.ndarray:
    """Fundo desfocado atrás da pessoa (a = máscara 0..1, 1 = pessoa). Convolução NORMALIZADA: o borrão do fundo não puxa a cor
    da pessoa (sem halo em volta do corpo). Calculado em 1/4 da resolução e ampliado (lente aberta é suave; custo baixo)."""
    cv2 = _cv2()
    if forca <= 0:
        return img
    h, w = img.shape[:2]
    pw, ph = max(8, w // 4), max(8, h // 4)
    peq = cv2.resize(img, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    fpeq = 1.0 - cv2.resize(a, (pw, ph), interpolation=cv2.INTER_AREA)[:, :, None]
    sig = (1.5 + 6.5 * float(forca)) * pw / 270.0
    num = cv2.GaussianBlur(peq * fpeq, (0, 0), sig)
    den = cv2.GaussianBlur(fpeq, (0, 0), sig)[:, :, None]
    borrado = np.where(den > 1e-3, num / np.maximum(den, 1e-3), peq)
    # 27/11 (velocidade do comp): o borrado vira uint8 ainda em 1/4 e a mistura é nativa em uint8 (antes: float32 no quadro
    # inteiro, ~36 ms); até 2 níveis de diferença por arredondamento, abaixo do grão do encode
    borrado = cv2.resize(np.clip(borrado + 0.5, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    a = a.astype(np.float32, copy=False)
    return cv2.blendLinear(img, borrado, a, 1.0 - a)


def destacar(img: np.ndarray, a: np.ndarray, forca: float) -> np.ndarray:
    """Janela de luz do colorista (power window) na pessoa: o fundo baixa ~1/3 de ponto e perde um pouco de cor, a pessoa sobe
    um pouco. Separa quem fala de uma loja cheia sem parecer recorte (a máscara já é macia na borda). Operações nativas do
    OpenCV em uint8 (~15 ms em 1080x1920)."""
    if forca <= 0:
        return img
    cv2 = _cv2()
    f = float(min(1.0, forca))
    luz, cor = 1.0 - 0.20 * f, 1.0 - 0.22 * f                                # -20% de luz (~1/3 ponto) e -22% de cor no fundo
    cinza = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    fundo = cv2.addWeighted(img, luz * cor, cinza, luz * (1.0 - cor), 0.5)
    pessoa = cv2.convertScaleAbs(img, alpha=1.0 + 0.05 * f, beta=0.5)
    return cv2.blendLinear(pessoa, fundo, a, 1.0 - a)


def suavizar_pele(img: np.ndarray, a: np.ndarray, forca: float) -> np.ndarray:
    """Pele tratada (regra do dono), só na pele DA PESSOA: separação de frequências leve. A textura fina (poro, marquinha)
    perde até 55% da força; olho, boca, cabelo e roupa ficam (não são pele); o fundo nunca é tocado, mesmo que tenha cor de
    pele (embalagem laranja, madeira), porque a máscara de pele é cruzada com a da pessoa. O liso é calculado em meia
    resolução e só na caixa da pele (rosto, colo, braços)."""
    if forca <= 0:
        return img
    cv2 = _cv2()
    from motor.etapas.cor import mascara_pele
    h, w = img.shape[:2]
    meia = (max(2, w // 2), max(2, h // 2))
    img2 = cv2.resize(img, meia, interpolation=cv2.INTER_AREA)
    a2 = cv2.resize(a, meia, interpolation=cv2.INTER_AREA)
    pele2 = (mascara_pele(img2).astype(np.float32) / 255.0) * a2
    ys, xs = np.where(pele2 > 0.5)
    if len(ys) < 50:
        return img
    m = 6
    y0, y1, x0, x1 = max(0, ys.min() - m), min(meia[1], ys.max() + m + 1), max(0, xs.min() - m), min(meia[0], xs.max() + m + 1)
    roi2 = img2[y0:y1, x0:x1]
    base2 = cv2.bilateralFilter(roi2, 0, 18, max(1.0, 1.1 * w / 1080.0))      # o liso preserva a borda (contorno do rosto)
    k2 = cv2.GaussianBlur(pele2[y0:y1, x0:x1], (0, 0), 1.5) * (0.55 * float(min(1.0, forca)))
    Y0, Y1, X0, X1 = y0 * 2, min(h, y1 * 2), x0 * 2, min(w, x1 * 2)
    tam = (X1 - X0, Y1 - Y0)
    base = cv2.resize(base2, tam, interpolation=cv2.INTER_LINEAR)
    k = cv2.resize(k2, tam, interpolation=cv2.INTER_LINEAR)
    roi = img[Y0:Y1, X0:X1]
    img[Y0:Y1, X0:X1] = cv2.blendLinear(base, roi, k, 1.0 - k)
    return img


def texto_atras(img: np.ndarray, val, a: np.ndarray) -> tuple[np.ndarray, float]:
    """Camada do kit ATRÁS da pessoa: fundo + texto, e a pessoa (máscara a) volta por cima. Devolve (quadro, parte do texto que
    a pessoa cobre, 0..1)."""
    if val is None:
        return img, 0.0
    if val[0] == "opaco":
        return Overlay.aplicar(img, val), 0.0
    y0, y1, x0, x1, rgb, al = _rgba(val)
    faixa = img[y0:y1, x0:x1]                             # só a caixa do texto: o resto do quadro não muda
    sob = _misturar(faixa, rgb, al)
    ab = a[y0:y1, x0:x1].astype(np.float32, copy=False)
    img[y0:y1, x0:x1] = _cv2().blendLinear(faixa, sob, ab, 1.0 - ab)   # 27/11: uint8 nativo, só na caixa
    return img, cobertura_por_linha(al[:, :, 0].astype(np.float32) / 255.0, ab)


def cobertura(val, a: np.ndarray) -> float:
    """Só a medida (sem montar o quadro): parte da linha mais coberta do texto da camada `val` sob a máscara `a`."""
    if val is None or val[0] != "rgba":
        return 0.0
    y0, y1, x0, x1, _rgb, al = _rgba(val)
    return cobertura_por_linha(al[:, :, 0].astype(np.float32) / 255.0, a[y0:y1, x0:x1])


def cobertura_por_linha(texto: np.ndarray, a: np.ndarray) -> float:
    """Parte do texto coberta pela pessoa NA LINHA MAIS COBERTA (linhas = faixas de rows com texto, separadas por rows vazias).
    A média do bloco engana: 33% no total era "SOB…TA" na segunda linha (teste real de 20/11, 'NÃO É / SOBRE DIETA')."""
    tem = texto.max(1) > 0.15                         # sombra/brilho de alfa baixo não junta as linhas numa faixa só
    pior, i = 0.0, 0
    while i < len(tem):
        if not tem[i]:
            i += 1
            continue
        j = i
        while j < len(tem) and tem[j]:
            j += 1
        tot = float(texto[i:j].sum())
        if tot > texto.sum() * 0.05:                 # ignora risco fino (sublinhado, sombra solta)
            pior = max(pior, float((texto[i:j] * a[i:j]).sum()) / tot)
        i = j
    return pior


OCULTO_MAX = 0.30          # a pessoa pode cobrir até 30% da linha mais coberta do texto de trás (p90 da janela)
DESLOCA = (0.0, -0.08, -0.16, 0.08, -0.24)   # posições testadas para o texto de trás (fração da altura), na ordem de preferência
ZONA = (0.06, 0.78)        # o texto deslocado não sai da zona segura vertical do Reels


def deslocar(val, dy: int, H: int):
    """Camada RGBA do kit deslocada dy px na vertical (cortada nas bordas)."""
    if val is None or val[0] != "rgba" or dy == 0:
        return val
    _, y0, y1, rgb, al = val[:5]
    a, b = y0 + dy, y1 + dy
    c0, c1 = max(0, -a), (y1 - y0) - max(0, b - H)
    if c1 <= c0:
        return None
    return ("rgba", max(0, a), min(H, b), rgb[c0:c1], al[c0:c1], *val[5:])


def janelas(ks: list[int]) -> list[tuple[int, int]]:
    """Quadros seguidos viram janelas [a, b)."""
    out = []
    for k in sorted(ks):
        if out and k == out[-1][1]:
            out[-1] = (out[-1][0], k + 1)
        else:
            out.append((k, k + 1))
    return out


def escolher_posicao(cobertura: dict[float, list[float]], vazio: bool) -> tuple[float | None, str]:
    """Função pura: cobertura[desloc] = parte do texto coberta pela pessoa, por quadro. Devolve (deslocamento, motivo); None =
    texto vai para a FRENTE (nenhuma posição se lê). Prefere a posição original; entre as legíveis, a que tem a pessoa
    passando na frente de verdade (>= 5% coberto), senão a original."""
    if vazio:
        return 0.0, "sem pessoa na janela: texto normal"
    p90 = {d: float(np.percentile(v, 90)) if v else 0.0 for d, v in cobertura.items()}
    legiveis = [d for d in DESLOCA if d in p90 and p90[d] <= OCULTO_MAX]
    if not legiveis:
        return None, f"a pessoa cobriria {min(p90.values()):.0%} do texto em qualquer posição: texto na frente"
    com_efeito = [d for d in legiveis if p90[d] >= 0.05]
    d = (com_efeito or legiveis)[0]
    return d, f"atrás da pessoa, {p90[d]:.0%} coberto" + (f", deslocado {d:+.0%} da altura" if d else "")


def compor(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, *,
           partes: int | None = None, **kw) -> dict:
    """Ver `_compor`. 27/11: um pool de 2 threads, dividido pela camada da frente e pela de trás, lê os PNG do kit adiantado.

    01/12: `partes` (padrão: EDITOR_COMP_PARTES, 1) > 1 divide a linha do tempo em trechos compostos em processos separados
    (`_compor_partes`); sem corte seguro, ou com recortador que não vai para outro processo, cai no caminho de sempre."""
    n = partes_comp() if partes is None else max(1, int(partes))
    if n > 1 and kw.get("quadros") is None:
        r = _compor_partes(edl, planos_res, dir_overlay, mix_wav, pathlib.Path(saida), n, **kw)
        if r is not None:
            return r
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="overlay")
    try:
        return _compor(edl, planos_res, dir_overlay, mix_wav, saida, pool=pool, **kw)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _compor(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, *,
            janela: tuple[float, float] | None = None, crf: int | None = None, threads: int = 3, nice: int = 5, progresso=None,
            dir_overlay_atras: str | None = None, recortador=None, pool: ThreadPoolExecutor | None = None,
            quadros: tuple[int, int] | None = None, so_video: bool = False) -> dict:
    """`dir_overlay_atras`: camadas que vão ATRÁS da pessoa; `recortador` (motor.etapas.pessoa) dá a máscara de pessoa por
    quadro. Sem recortador (ou sem modelo), as camadas de trás entram por cima como as outras e o fundo não é desfocado:
    o filme sai igual ao de antes, nunca com texto sumido.

    `quadros` (a, b) e `so_video` são da composição em partes (`_compor_partes`): só os quadros [a, b), sem áudio e sem
    faststart; o quadro "anterior" (o que o filme inteiro estaria segurando em a) é lido do plano sob demanda."""
    fmt = edl.get("formato", {})
    W, H, FPS = int(fmt.get("w", 1080)), int(fmt.get("h", 1920)), float(fmt.get("fps", 30))
    NF = quadro(edl["duracao"], FPS)
    fa, fb = (quadro(janela[0], FPS), min(NF, quadro(janela[1], FPS))) if janela else (0, NF)
    if quadros is not None:
        fa, fb = int(quadros[0]), int(quadros[1])
    crf = int(crf if crf is not None else (edl.get("master") or {}).get("crf", 17))
    planos = sorted(edl["planos"], key=lambda p: p["t0"])
    efeitos = FX.preparar(list(edl.get("fx", []) or []), planos)
    saltos = [e for e in efeitos if e["tipo"] == "salto"]
    um_cache: dict = {}

    def pular(n: int) -> float:
        """Segundos a pular num plano para o leitor começar no quadro n DELE: meio quadro antes de n. O -ss com 4 casas
        arredonda n/fps para cima (20/30 vira 0,6667 > 0,66667) e o ffmpeg, com busca exata, descarta o próprio quadro n:
        o trecho saía um quadro adiantado (01/12, visto na composição em partes). Meio quadro antes cai sempre entre n-1 e n
        (o erro do arredondamento é < 0,0001 s) e o primeiro quadro devolvido é o n. Vale para toda busca no meio de um plano:
        a janela, a passada prévia do texto de trás, os planos sobrepostos, o quadro anterior a uma parte e o primeiro quadro
        de cada parte (antes só este último). n <= 0: do começo, como sempre."""
        return (n - 0.5) / FPS if n > 0 else 0.0

    def um_quadro(i: int, ultimo: bool):
        """Primeiro (ou último) quadro do plano i, lido sob demanda e guardado: o salto mostra o vizinho na emenda."""
        if not 0 <= i < len(planos):
            return None
        if (i, ultimo) not in um_cache:
            pl = planos[i]
            arq = planos_res.get(pl["id"], {}).get("arquivo")
            fr = None
            if arq and os.path.exists(arq):
                n = quadro(pl["t1"], FPS) - quadro(pl["t0"], FPS)
                rd = leitor(arq, W, H, pular(n - 3) if ultimo else 0.0)
                for q in rd:
                    fr = q
                    if not ultimo:
                        break
                rd.close()
            um_cache[(i, ultimo)] = fr
        return um_cache[(i, ultimo)]

    def vizinhos(tt: float, i: int, anterior):
        """Só quando um salto está no ar: o anterior é o último quadro já visto (ou lido do plano i-1); o seguinte, o 1o de i+1."""
        if not saltos or not FX.ativos(saltos, tt):
            return None
        return {"anterior": (lambda: anterior) if anterior is not None else (lambda: um_quadro(i - 1, True)),
                "seguinte": lambda: um_quadro(i + 1, False)}
    saida.parent.mkdir(parents=True, exist_ok=True)
    tmp = saida.with_name(saida.stem + ".tmp.mp4")
    cmd = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-y",
           "-filter_threads", filter_threads(), "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if mix_wav and not so_video:
        cmd += ["-ss", f"{fa / FPS:.4f}", "-i", mix_wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=2:c0f=t+u", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", str(crf), "-profile:v", "high", "-x264-params", "aq-mode=3", "-threads", str(threads),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-t", f"{(fb - fa) / FPS:.4f}"] + ([] if so_video else ["-movflags", "+faststart"]) + [str(tmp)]
    ov = Overlay(dir_overlay, pool)
    ov_atras = Overlay(dir_overlay_atras, pool)
    rec = recortador if (recortador is not None and getattr(recortador, "disponivel", False)) else None
    pessoa = {"quadros_mascara": 0, "maos_quadros": 0, "atras_quadros": 0, "atras_oculto_max": 0.0, "atras_oculto_medio": 0.0, "desfoque_quadros": 0, "destaque_quadros": 0, "pele_quadros": 0,
              "ms_mascara": 0.0, "sem_modelo": bool(dir_overlay_atras or any((p.get("fundo") or {}).get("desfoque") or (p.get("fundo") or {}).get("destaque")
                                                     for p in edl["planos"]))
              and rec is None,
              "pele_sem_modelo": rec is None and any((p.get("pessoa") or {}).get("pele") for p in edl["planos"])}   # automática: só registra
    oculto_soma = 0.0
    t_masc = 0.0

    # passada prévia: em cada janela do texto de trás, mede quanto a pessoa cobre o texto em cada posição e escolhe a posição
    plano_de = {}
    for i, p in enumerate(planos):
        for k in range(quadro(p["t0"], FPS), quadro(p["t1"], FPS)):
            plano_de.setdefault(k, i)
    posicao: dict[int, float | None] = {}
    guardadas: dict[int, np.ndarray] = {}
    estado_fim: dict[int, tuple[int, list]] = {}
    pessoa["janelas_atras"] = []
    if rec is not None and dir_overlay_atras:
        ks = ov_atras.presentes(k for k in range(fa, fb) if k in plano_de)
        for a0, b0 in janelas(ks):
            cob: dict[float, list[float]] = {}
            fora_da_zona: set[float] = set()
            pessoa_vista = False
            i_atual, rd = None, None
            for k in range(a0, b0):
                i = plano_de[k]
                if i != i_atual:
                    if rd is not None and hasattr(rd, "close"):
                        rd.close()
                    pl = planos[i]
                    arq = planos_res.get(pl["id"], {}).get("arquivo")
                    rd = leitor(arq, W, H, pular(k - quadro(pl["t0"], FPS))) if arq and os.path.exists(arq) else iter(())
                    rec.novo_plano()
                    i_atual = i
                fr = next(rd, None)
                if fr is None:
                    continue
                tm = time.time()
                pq = rec.alfa_pequena(fr) if hasattr(rec, "alfa_pequena") else None
                a = PESSOA.ampliar(pq, W, H) if pq is not None else rec.alfa(fr)
                if pq is not None:
                    guardadas[k] = pq                        # a composição reaproveita (não roda o modelo duas vezes)
                t_masc += time.time() - tm
                pessoa["quadros_mascara"] += 1
                pessoa_vista = pessoa_vista or float(a.mean()) > 0.02
                val = ov_atras.pegar(k)
                for d in DESLOCA:
                    v = deslocar(val, int(round(d * H)), H)
                    if d != 0.0 and (v is None or (v[0] == "rgba" and (v[1] < ZONA[0] * H or v[2] > ZONA[1] * H))):
                        fora_da_zona.add(d)                  # um quadro fora da zona segura já tira a posição inteira
                        continue
                    cob.setdefault(d, []).append(cobertura(v, a))
            if rd is not None and hasattr(rd, "close"):
                rd.close()
            if i_atual is not None and hasattr(rec, "_estado"):
                estado_fim[b0] = (i_atual, list(rec._estado))   # a composição continua a memória do modelo depois da janela
            d, motivo = escolher_posicao({x: v for x, v in cob.items() if x not in fora_da_zona}, not pessoa_vista)
            if d is None:                                    # texto foi para a frente: só fica a máscara de quem vai desfocar
                for k in range(a0, b0):
                    if not PESSOA.usa_mascara(planos[plano_de[k]]):
                        guardadas.pop(k, None)
            for k in range(a0, b0):
                posicao[k] = d
            pessoa["janelas_atras"].append({"de": round(a0 / FPS, 2), "ate": round(b0 / FPS, 2), "deslocamento": d, "decisao": motivo})

    def frente(img, k):
        """Quadro sem plano por baixo (buraco/fecho): a camada de trás entra por cima, sem máscara."""
        return Overlay.aplicar(Overlay.aplicar(img, ov_atras.pegar(k)), ov.pegar(k))
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)   # depois da passada prévia: erro nela não deixa o ffmpeg pendurado
    preto = np.zeros((H, W, 3), np.uint8)
    semente: list = [] if (quadros is not None and fa > 0) else [None]

    def reserva():
        """O quadro segurado quando falta imagem: o último visto; no começo de uma parte, o que o filme inteiro estaria
        segurando em fa (lido uma vez, só se precisar). No filme inteiro (sem `quadros`) é exatamente o `ult` ou o preto."""
        if ult is not None:
            return ult
        if not semente:
            semente.append(_quadro_antes(fa))
        return semente[0] if semente[0] is not None else preto

    def _quadro_antes(c: int):
        i = plano_de.get(c - 1)
        if i is None:
            return None
        pl = planos[i]
        arq = planos_res.get(pl["id"], {}).get("arquivo")
        fr = None
        if arq and os.path.exists(arq):
            rd = leitor(arq, W, H, pular(c - 1 - quadro(pl["t0"], FPS)))
            fr = next(rd, None)
            rd.close()
        return fr if fr is not None else um_quadro(i, True)
    t0 = time.time()
    ult = None
    hist: list = []
    escritos = 0
    buracos = 0
    k = fa
    for i, p in enumerate(planos):
        p0, p1 = quadro(p["t0"], FPS), quadro(p["t1"], FPS)
        if p1 <= fa or p0 >= fb:
            continue
        while k < min(p0, fb):                               # buraco entre planos: segura o último quadro
            img = reserva().copy()
            img = frente(FX.aplicar(img, k / FPS, efeitos, hist, vizinhos(k / FPS, i - 1, ult)), k)
            enc.stdin.write(img.tobytes())
            k += 1
            escritos += 1
            buracos += 1
        arq = planos_res.get(p["id"], {}).get("arquivo")
        rd = leitor(arq, W, H, pular(k - p0)) if arq and os.path.exists(arq) else iter(())
        anterior = ult                                       # último quadro do plano anterior (o salto mostra na emenda)
        desf = float((p.get("fundo") or {}).get("desfoque") or 0.0)
        dest = float((p.get("fundo") or {}).get("destaque") or 0.0)
        pele = float((p.get("pessoa") or {}).get("pele") or 0.0)
        mao = (p.get("pessoa") or {}).get("maos_na_frente")
        # 30/11 (dono, 4ª queixa: "legenda transparecendo com erro"): a mão por cima da legenda usa cor de pele e, em plano fechado,
        # confundia pescoço, ombro e dobra da camisa com mão e APAGAVA as letras (AMBIENTE/PERCEBER/CADA, v70 aos 31 s).
        # Legenda inteira vale mais que a mão na frente: padrão desligado; quem quiser liga com pessoa.maos_na_frente no plano.
        mao = float(os.environ.get("EDITOR_MAOS_NA_FRENTE", "0") or 0.0) if mao is None else float(mao)
        if rec is not None:
            rec.novo_plano()                                 # a máscara tem memória entre quadros: zera no corte
        while k < min(p1, fb):
            fr = next(rd, None)
            if fr is None:
                fr = reserva()
            ult = fr
            img = fr.copy()
            atras_val = ov_atras.pegar(k)
            a = None
            d_at = posicao.get(k, 0.0)
            if atras_val is not None and d_at is None:     # nenhuma posição legível: o texto entra na frente
                atras_val, atras_frente = None, atras_val
            else:
                atras_frente = None
                atras_val = deslocar(atras_val, int(round((d_at or 0.0) * H)), H)
            if rec is not None and (desf > 0 or dest > 0 or pele > 0 or atras_val is not None):
                tm = time.time()
                if k in estado_fim and estado_fim[k][0] == i:   # saiu da janela guardada: o modelo segue quente, sem pulo
                    rec._estado = estado_fim.pop(k)[1]
                pq = guardadas.pop(k, None)
                if pq is not None:
                    a = PESSOA.ampliar(pq, W, H)
                else:
                    a = rec.alfa(fr)
                    pessoa["quadros_mascara"] += 1
                t_masc += time.time() - tm
                if pele > 0:
                    img = suavizar_pele(img, a, pele)
                    pessoa["pele_quadros"] += 1
                if dest > 0:
                    img = destacar(img, a, dest)
                    pessoa["destaque_quadros"] += 1
                if desf > 0:
                    img = desfocar_fundo(img, a, desf)
                    pessoa["desfoque_quadros"] += 1
                if atras_val is not None:
                    img, oc = texto_atras(img, atras_val, a)
                    pessoa["atras_quadros"] += 1
                    oculto_soma += oc
                    pessoa["atras_oculto_max"] = max(pessoa["atras_oculto_max"], round(oc, 3))
            elif atras_val is not None:                     # sem modelo: por cima e depois do FX, exatamente como antes
                atras_frente = atras_val
            if efeitos:
                img = FX.aplicar(img, k / FPS, efeitos, hist, vizinhos(k / FPS, i, anterior))
                hist.append(fr)
                if len(hist) > 4:
                    hist.pop(0)
            if atras_frente is not None:
                img = Overlay.aplicar(img, atras_frente)
            frente_val = ov.pegar(k)
            if a is not None and mao > 0 and frente_val is not None:   # máscara já calculada neste quadro: sem custo extra
                caixa = MAOS.peso_maos_caixa(fr, a, mao)     # 27/11: antes do texto, e só a caixa da mão é guardada
                if caixa is not None:
                    y0, x0, pm = caixa
                    antes = img[y0:y0 + pm.shape[0], x0:x0 + pm.shape[1]].copy()
                img = Overlay.aplicar(img, frente_val)
                if caixa is not None:
                    img = MAOS.por_cima_caixa(img, antes, caixa)
                    pessoa["maos_quadros"] += 1
            else:
                img = Overlay.aplicar(img, frente_val)
            enc.stdin.write(img.tobytes())
            k += 1
            escritos += 1
            if progresso and escritos % 60 == 0:
                progresso(escritos / max(1, fb - fa), f"Composição: {escritos}/{fb - fa} quadros")
        if hasattr(rd, "close"):
            rd.close()
    while k < fb:                                            # depois do último plano (fecho cheio do kit)
        img = reserva().copy()
        img = frente(FX.aplicar(img, k / FPS, efeitos, hist, vizinhos(k / FPS, len(planos) - 1, ult)), k)
        enc.stdin.write(img.tobytes())
        k += 1
        escritos += 1
        buracos += 1
    enc.stdin.close()
    err = enc.stderr.read().decode(errors="replace")
    if enc.wait() != 0:
        raise RuntimeError(f"composição falhou: {err[-800:]}")
    os.replace(tmp, saida)
    dt = time.time() - t0
    if pessoa["atras_quadros"]:
        pessoa["atras_oculto_medio"] = round(oculto_soma / pessoa["atras_quadros"], 3)
    pessoa["ms_mascara"] = round(t_masc * 1000 / max(1, pessoa["quadros_mascara"]), 1)
    return {"final": str(saida), "quadros": escritos, "quadros_sem_plano": buracos, "s": round(dt, 1), "pessoa": pessoa,
            "ms_quadro": round(dt * 1000 / max(1, escritos), 1), "janela": [fa / FPS, fb / FPS]}


# ---------------------------------------------------------------- composição em partes (01/12)
# Medido no v138: composição = 158 de 234 s (3061 quadros, ~52 ms por quadro), um laço Python por quadro num processo só,
# com 9 de 24 vCPU ocupadas no pico. Cada parte é o mesmo laço em outro processo (spawn: o laço é CPU em Python, thread não
# ajuda), sobre um trecho contíguo de quadros, para um parte_k.mp4 só de vídeo com os mesmos parâmetros de codificação; o
# demuxer concat junta sem recodificar e uma passada final põe o áudio e o faststart.
# O corte só cai onde nenhum estado de um quadro passa para o seguinte: fora da janela de qualquer FX (com folga, o
# `gagueira` olha 2 quadros para trás e o `salto` o vizinho), fora de uma janela do texto de trás (a posição é escolhida
# para a janela inteira) e, no meio de um plano, só se o plano não usa a máscara de pessoa (ela tem memória).

PARTES_MAX = 16
FOLGA_FX = 4                  # quadros livres de FX antes e depois do corte


def partes_comp() -> int:
    """EDITOR_COMP_PARTES: em quantos processos a composição roda (padrão 1 = um processo, o comportamento de sempre)."""
    try:
        n = int(os.environ.get("EDITOR_COMP_PARTES") or 1)
    except ValueError:
        n = 1
    return max(1, min(PARTES_MAX, n))


def escolher_cortes(edl: dict, planos_res: dict, fa: int, fb: int, n: int, *, mascara: bool = False,
                    atras_presentes=None) -> list[int]:
    """Quadros onde a linha do tempo [fa, fb) pode ser cortada em `n` trechos sem mudar nenhum quadro. Função pura (fora
    `atras_presentes(ks) -> lista`, a presença do texto de trás, que lê PNG). Prefere a fronteira de plano mais perto do
    alvo (até 20% do tamanho da parte); sem ela, um quadro no meio de um plano que não usa a máscara; trecho com menos de
    1 s ou de 1/4 da parte não vira parte. Devolve os cortes em ordem (vazio = não divide)."""
    fmt = edl.get("formato", {})
    FPS = float(fmt.get("fps", 30))
    tot = fb - fa
    if n <= 1 or tot < 2 * max(1, int(FPS)):
        return []
    planos = sorted(edl["planos"], key=lambda p: p["t0"])
    pq = [(quadro(p["t0"], FPS), quadro(p["t1"], FPS)) for p in planos]
    bloq = np.zeros(tot + 1, bool)                       # bloq[c - fa]: corte em c proibido pelo FX
    for e in FX.preparar(list(edl.get("fx", []) or []), planos):
        a, b = FX.janela(e)
        k0 = max(fa, int(np.floor(a * FPS)) - FOLGA_FX)
        k1 = min(fb, int(np.ceil(b * FPS)) + FOLGA_FX)
        if k1 >= k0:
            bloq[k0 - fa:k1 - fa + 1] = True

    def existe(i: int) -> bool:
        arq = planos_res.get(planos[i]["id"], {}).get("arquivo")
        return bool(arq and os.path.exists(arq))

    fronteiras, meio = [], np.zeros(tot + 1, bool)
    for i, (p0, p1) in enumerate(pq):
        if fa < p0 < fb and not bloq[p0 - fa] and i > 0 and all(q0 < p0 for q0, _ in pq[:i]) \
                and max(q1 for _, q1 in pq[:i]) == p0 and existe(i) and existe(i - 1):
            fronteiras.append(p0)                        # contíguo: nem buraco nem sobreposição antes do plano
        if p1 - p0 < 2 or not existe(i) or (mascara and PESSOA.usa_mascara(planos[i])):
            continue
        a, b = max(fa + 1, p0 + 1), min(fb - 1, p1 - 1)
        if b < a:
            continue
        outros = [(q0, q1) for j, (q0, q1) in enumerate(pq) if j != i and q1 > a - 1 and q0 < b + 1]
        for c in range(a, b + 1):
            if not bloq[c - fa] and not any(q0 < c + 1 and q1 > c - 1 for q0, q1 in outros):
                meio[c - fa] = True
    fronteiras = sorted(set(fronteiras))
    meios = [fa + int(x) for x in np.flatnonzero(meio)]
    tam = tot / n
    minimo = max(int(FPS), int(tam / 4))
    vetados: set = set()

    def pode(c: int) -> bool:
        if c in vetados:
            return False
        if mascara and atras_presentes is not None and len(atras_presentes([c - 1, c])) == 2:
            vetados.add(c)                               # dentro de uma janela do texto de trás
            return False
        return True

    cortes: list[int] = []
    for j in range(1, n):
        alvo = fa + tam * j
        escolha = None
        for lista, raio in ((fronteiras, 0.2 * tam), (meios, 0.5 * tam), (fronteiras, tam)):
            for c in sorted((c for c in lista if abs(c - alvo) <= raio), key=lambda c: abs(c - alvo)):
                ant = cortes[-1] if cortes else fa
                if c - ant >= minimo and fb - c >= minimo and pode(c):
                    escolha = c
                    break
            if escolha is not None:
                break
        if escolha is not None:
            cortes.append(escolha)
    return cortes


_CONTADOR = None


def _filho_de_comp(contador) -> None:
    """initializer das partes: o mesmo oom_score_adj dos filhos de plano (num aperto, o kernel mata uma parte, que se refaz
    no processo principal, e nunca o worker) e o contador de quadros compartilhado (progresso)."""
    global _CONTADOR
    from motor.etapas.montagem.planos import _filho_de_plano
    _filho_de_plano()
    _CONTADOR = contador


def _parte(idx: int, edl: dict, planos_res: dict, dir_overlay, saida: str, quadros: tuple[int, int], kw: dict,
           rec_bytes: bytes | None) -> dict:
    """Uma parte, no processo filho: o mesmo `compor`, só os quadros [a, b), só vídeo."""
    import pickle
    import resource
    rec = pickle.loads(rec_bytes) if rec_bytes else None
    nq = quadros[1] - quadros[0]
    cont = _CONTADOR

    def prog(p, m=None):
        if cont is not None:
            cont[idx] = int(p * nq)
    r = compor(edl, planos_res, dir_overlay, None, pathlib.Path(saida), partes=1, quadros=quadros, so_video=True,
               progresso=prog, recortador=rec, **kw)
    if cont is not None:
        cont[idx] = nq
    r["rss_pico_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    r["rss_filho_pico_mb"] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024)   # o maior ffmpeg da parte
    return r


def _juntar_pessoa(rs: list[dict]) -> dict:
    ps = [r["pessoa"] for r in rs]
    out = dict(ps[0])
    for c in ("quadros_mascara", "maos_quadros", "atras_quadros", "desfoque_quadros", "destaque_quadros", "pele_quadros"):
        out[c] = sum(p.get(c, 0) for p in ps)
    out["atras_oculto_max"] = max(p.get("atras_oculto_max", 0.0) for p in ps)
    out["atras_oculto_medio"] = (round(sum(p.get("atras_oculto_medio", 0.0) * p.get("atras_quadros", 0) for p in ps)
                                       / out["atras_quadros"], 3) if out["atras_quadros"] else 0.0)
    out["ms_mascara"] = round(sum(p.get("ms_mascara", 0.0) * p.get("quadros_mascara", 0) for p in ps)
                              / max(1, out["quadros_mascara"]), 1)
    out["janelas_atras"] = [j for p in ps for j in p.get("janelas_atras", [])]
    return out


def _compor_partes(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, n: int, *,
                   janela: tuple[float, float] | None = None, crf: int | None = None, threads: int = 3, nice: int = 5,
                   progresso=None, dir_overlay_atras: str | None = None, recortador=None) -> dict | None:
    """Composição em `n` processos. Devolve o mesmo relatório de `_compor` (mais `partes`), ou None quando não dá para
    dividir com segurança (o chamador compõe num processo só)."""
    import concurrent.futures as cf
    import multiprocessing as mp
    import pickle
    import shutil
    from concurrent.futures.process import BrokenProcessPool
    fmt = edl.get("formato", {})
    FPS = float(fmt.get("fps", 30))
    NF = quadro(edl["duracao"], FPS)
    fa, fb = (quadro(janela[0], FPS), min(NF, quadro(janela[1], FPS))) if janela else (0, NF)
    rec = recortador if (recortador is not None and getattr(recortador, "disponivel", False)) else None
    rec_bytes = None
    if rec is not None:
        try:
            rec_bytes = pickle.dumps(rec)
        except Exception:  # noqa: BLE001 - recortador que não vai para outro processo: compõe num processo só
            return None
    ov_at = Overlay(dir_overlay_atras) if (rec is not None and dir_overlay_atras) else None
    cortes = escolher_cortes(edl, planos_res, fa, fb, n, mascara=rec is not None,
                             atras_presentes=ov_at.presentes if ov_at is not None else None)
    if not cortes:
        return None
    limites = [fa, *cortes, fb]
    trechos = list(zip(limites, limites[1:]))
    m = len(trechos)
    th = max(2, int(threads) // m + 1)
    pasta = saida.with_name(saida.stem + ".partes")
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True, exist_ok=True)
    arqs = [str(pasta / f"parte_{k}.mp4") for k in range(m)]
    kw = {"crf": crf, "threads": th, "nice": nice, "dir_overlay_atras": dir_overlay_atras}
    t0 = time.time()
    res: list = [None] * m
    ctx = mp.get_context("spawn")
    contador = ctx.Array("l", m, lock=False)
    try:
        try:
            with cf.ProcessPoolExecutor(max_workers=m, mp_context=ctx, initializer=_filho_de_comp, initargs=(contador,)) as ex:
                fut = {ex.submit(_parte, k, edl, planos_res, dir_overlay, arqs[k], trechos[k], kw, rec_bytes): k for k in range(m)}
                pendentes = set(fut)
                while pendentes:
                    feitos, pendentes = cf.wait(pendentes, timeout=0.5)
                    for f in feitos:
                        try:
                            res[fut[f]] = f.result()
                        except Exception:  # noqa: BLE001 - parte que caiu (OOM, teto de processos) refaz abaixo
                            pass
                    if progresso:
                        q = sum(contador[k] for k in range(m))
                        progresso(min(0.99, q / max(1, fb - fa)), f"Composição em {m} partes: {q}/{fb - fa} quadros")
        except BrokenProcessPool:
            pass
        refeitas = [k for k in range(m) if res[k] is None]
        for k in refeitas:                               # no processo principal, uma por vez (como os planos que caem)
            if rec is not None and hasattr(rec, "novo_plano"):
                rec.novo_plano()
            res[k] = compor(edl, planos_res, dir_overlay, None, pathlib.Path(arqs[k]), partes=1, quadros=trechos[k],
                            so_video=True, recortador=recortador, **kw)
        t_comp = time.time() - t0
        lista = pasta / "lista.txt"
        lista.write_text("".join("file '" + a.replace("'", "'\\''") + "'\n" for a in arqs), encoding="utf-8")
        tmp = saida.with_name(saida.stem + ".tmp.mp4")
        cmd = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", str(lista)]
        if mix_wav:
            cmd += ["-ss", f"{fa / FPS:.4f}", "-i", mix_wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "256k", "-ar", "48000"]
        cmd += ["-c:v", "copy", "-t", f"{(fb - fa) / FPS:.4f}", "-movflags", "+faststart", str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"composição (junção das partes) falhou: {r.stderr[-800:]}")
        os.replace(tmp, saida)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    dt = time.time() - t0
    escritos = sum(x["quadros"] for x in res)
    return {"final": str(saida), "quadros": escritos, "quadros_sem_plano": sum(x["quadros_sem_plano"] for x in res),
            "s": round(dt, 1), "pessoa": _juntar_pessoa(res), "ms_quadro": round(dt * 1000 / max(1, escritos), 1),
            "janela": [fa / FPS, fb / FPS],
            "partes": [{"de": round(a / FPS, 3), "ate": round(b / FPS, 3), "quadros": x["quadros"], "s": x["s"],
                        "ms_quadro": x["ms_quadro"], "rss_pico_mb": x.get("rss_pico_mb"),
                        "rss_filho_pico_mb": x.get("rss_filho_pico_mb"), "refeita": k in refeitas}
                       for k, ((a, b), x) in enumerate(zip(trechos, res))],
            "s_partes": round(t_comp, 1), "s_juncao": round(dt - t_comp, 1), "threads_parte": th}
