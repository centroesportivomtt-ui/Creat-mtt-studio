"""COMP: junta os planos, aplica os FX, põe o overlay do kit por cima e codifica o vídeo final COM o áudio numa passada só
(V2/py/comp.py + pesquisa B: PNG direto no overlay + x264 veryfast, sem intermediário).

Saída: H.264 high yuv420p bt709 (faixa tv), grão leve (evita banding), AAC 48 kHz 256k, faststart — o formato que o QA confere.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas import pessoa as PESSOA
from motor.etapas.montagem import efeitos as EFE
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import maos as MAOS
from motor.etapas.montagem.comum import CODEC_AUDIO, _sem_recurso, montagem_de_hoje, quadro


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


def gop(fps: float) -> int:
    """Quadros entre quadros-chave no filme final: 2 s (o que o Instagram/Reels recomenda para o envio)."""
    return max(1, int(round(2 * float(fps))))


def _escapar_filtro(caminho: str) -> str:
    """Caminho de arquivo dentro de um argumento de filtro do ffmpeg (barra invertida, aspas e dois-pontos escapados)."""
    return str(caminho).replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def leitor(arq: str, W: int, H: int, pular_s: float = 0.0, lut: str | None = None):
    """Quadros BGR do plano a partir de `pular_s`. Para começar no quadro n, passe meio quadro ANTES de n (ver `pular` em
    `_compor`): o -ss sai com 4 casas e, arredondado para cima, a busca exata do ffmpeg descarta o próprio quadro n.
    16/12 (onda 5b): `lut` = .cube já misturado (cor.cube_misturado) aplicado pela lut3d do ffmpeg na leitura do plano, que já
    traz a cor por ambiente: o filtro do acervo fica DEPOIS da correção e ANTES de qualquer camada do kit (legenda intacta)."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-filter_threads", filter_threads()]
    if pular_s > 0:
        cmd += ["-ss", f"{pular_s:.4f}"]
    vf = "scale=in_color_matrix=bt709:in_range=tv,format=bgr24"
    if lut:
        vf += f",lut3d=file={_escapar_filtro(lut)}:interp=tetrahedral"
    cmd += ["-i", arq, "-vf", vf, "-f", "rawvideo", "-"]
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


# ---------------------------------------------------------------- acervo no filme: LUT e textura (onda 5b, 16/12)
# Por quê (releitura do editor, onda 5b): o acervo tem filtros de cor (.cube) e texturas (grão, poeira, vazamento de luz,
# papel) e agora a direção escolhe por id, por filme ou por bloco (`edl.acervo`, escrito pelo resolvedor). Ordem das camadas:
#   plano (cor por ambiente, já no cache de planos) -> LUT do acervo (lut3d do ffmpeg na leitura, pele protegida na tabela)
#   -> pessoa (pele, cena, destaque, desfoque) -> TEXTURA (mistura suave, 4 a 12%) -> texto atrás da pessoa -> FX -> kit
#   (legenda e grafismos, por cima de tudo: a textura nunca suja a letra).
# Item sem arquivo no servidor, .cube ilegível ou textura que não abre: aviso no relatório e o filme segue sem ele.
TEXTURA_LADO_VIDEO = 1080        # textura em vídeo fica guardada com no máximo este lado (memória: 24 quadros)
TEXTURA_QUADROS_MAX = 48


def _arquivo_acervo(chave: str | None) -> str | None:
    """Caminho local da chave do acervo: absoluta (teste, ferramenta) ou pelo armazenamento do motor (R2 baixa para o cache)."""
    if not chave:
        return None
    if str(chave).startswith("/"):
        return str(chave) if os.path.exists(chave) else None
    if chave in _ARQ_ACERVO:
        # 16/12 (fechamento da 5b, achado do revisor): o caminho guardado só vale se o arquivo ainda existe (a limpeza do cache
        # local pode apagá-lo num worker que roda dias); e a falta (None) nunca é guardada: o R2 que caiu um instante não deixa
        # todo filme seguinte sem filtro até reiniciar. Cada Acervo pergunta uma vez por item (cache dele), então é barato.
        if os.path.exists(_ARQ_ACERVO[chave]):
            return _ARQ_ACERVO[chave]
        _ARQ_ACERVO.pop(chave, None)
    arq = None
    try:
        from motor import config as CONFIG
        from motor import provedores as PROV
        arm = PROV.armazenamento_de(CONFIG.Config())
        if arm is not None and arm.existe(chave):
            p = str(arm.caminho_local(chave))
            arq = p if os.path.exists(p) else None
    except Exception:  # noqa: BLE001 - armazenamento fora do ar: o filme segue sem o item (aviso no relatório)
        arq = None
    if arq is not None:
        _ARQ_ACERVO[chave] = arq
    return arq


_IMPRESSAO_ACERVO: dict = {}


def impressao_acervo(edl: dict) -> list:
    """16/12 (fechamento da 5b, achado do revisor): o CONTEÚDO dos arquivos do acervo que o EDL usa (cube e textura), para a
    chave das partes guardadas. Só o id e a chave não bastam: o .cube subido de novo com a mesma chave reaproveitava a parte
    com o filtro velho. Arquivo ausente entra como None (quando ele aparecer, a chave muda e a parte é refeita)."""
    import hashlib
    a = edl.get("acervo") if isinstance(edl.get("acervo"), dict) else {}
    chaves = set()
    for grupo in [a] + [b for b in (a.get("blocos") or {}).values() if isinstance(b, dict)]:
        for t in ("lut", "textura"):
            e = grupo.get(t)
            if isinstance(e, dict) and e.get("chave"):
                chaves.add(str(e["chave"]))
    out = []
    for ch in sorted(chaves):
        arq = _arquivo_acervo(ch)
        dig = None
        if arq:
            try:
                st = os.stat(arq)
                k = (arq, st.st_size, st.st_mtime_ns, st.st_ino)
                if k not in _IMPRESSAO_ACERVO:
                    h = hashlib.blake2b(digest_size=16)
                    with open(arq, "rb") as f:
                        for bloco in iter(lambda: f.read(1 << 20), b""):
                            h.update(bloco)
                    _IMPRESSAO_ACERVO[k] = h.hexdigest()
                dig = _IMPRESSAO_ACERVO[k]
            except OSError:
                dig = None
        out.append([ch, dig])
    return out


_ARQ_ACERVO: dict = {}


def _cobrir(img: np.ndarray, W: int, H: int) -> np.ndarray:
    """Redimensiona cobrindo W x H (sem faixa) e corta o centro."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    s = max(W / w, H / h)
    nw, nh = max(W, int(round(w * s))), max(H, int(round(h * s)))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x0, y0 = (nw - W) // 2, (nh - H) // 2
    return np.ascontiguousarray(r[y0:y0 + H, x0:x0 + W])


GRAO_GANHO_MAX = 8.0


def ganho_textura(tex_bgr: np.ndarray, mistura: str) -> float:
    """Ganho que leva uma placa centrada no cinza (grão em overlay/soft_light) à faixa cheia: o pico (p99,5) do desvio do cinza
    vai a 0,5. Por quê: as placas de grão do acervo foram feitas para 100% (grão fino com desvio de ~8 níveis), e a regra é
    textura a 4-12% de opacidade, que numa placa assim não mexe nem 1 nível. Normalizada, a opacidade da linguagem passa a
    dizer o quanto de grão se vê (6% = ~2 níveis de desvio, «se sente e não se vê»). Screen, add e multiply não mudam (poeira,
    luz e papel já vêm na faixa cheia)."""
    if mistura not in ("overlay", "soft_light"):
        return 1.0
    d = np.abs(tex_bgr[::4, ::4].astype(np.float32) * (1.0 / 255.0) - 0.5)
    s = float(np.percentile(d, 99.5))
    return 1.0 if s < 0.01 else float(min(GRAO_GANHO_MAX, max(1.0, 0.5 / s)))


def preparar_textura(tex_bgr: np.ndarray, mistura: str, opacidade: float, ganho: float = 1.0) -> np.ndarray:
    """Do quadro da textura (BGR uint8 já em W x H) ao termo T (int16, em 1/256) que a mistura soma. Com a = base em 0..255 e
    t = textura em 0..1, cada modo misturado com a opacidade o é exatamente:
    - screen:      saída = a + T x (255 - a),       T = o x t
    - add:         saída = a + T x 255,             T = o x t
    - multiply:    saída = a - T x a,               T = o x (1 - t)        (papel: a fibra escurece, o branco some)
    - overlay:     saída = a + T x min(a, 255 - a), T = o x (2t - 1)       (grão: meio-tom mexe, preto e branco não estouram)
    - soft_light:  saída = a + T x a x (255 - a) / 255
    Inteiro de propósito: em float32 eram ~36 ms por quadro 1080x1920; em int16 com as operações do OpenCV, ~13 ms (erro de
    no máximo 1 nível)."""
    tf = tex_bgr.astype(np.float32) * (1.0 / 255.0)
    o = float(opacidade)
    if mistura in ("screen", "add"):
        T = o * tf
    elif mistura == "multiply":
        T = o * (1.0 - tf)
    else:                                           # overlay e soft_light (placa de grão levada à faixa cheia: ganho_textura)
        T = o * np.clip((2.0 * tf - 1.0) * float(ganho), -1.0, 1.0)
    return np.round(T * 256.0).astype(np.int16)


def misturar_textura(img: np.ndarray, T: np.ndarray, mistura: str) -> np.ndarray:
    cv2 = _cv2()
    a = np.asarray(img, np.uint8)
    if mistura == "screen":
        m = cv2.bitwise_not(a)                      # 255 - a
    elif mistura == "add":
        m = np.full_like(a, 255)
    elif mistura == "multiply":
        m = a
    elif mistura == "soft_light":
        m = cv2.multiply(a, cv2.bitwise_not(a), scale=1.0 / 255.0)
    else:                                           # overlay
        m = cv2.min(a, cv2.bitwise_not(a))
    d = cv2.multiply(m.astype(np.int16), T, scale=1.0 / 256.0, dtype=cv2.CV_16S)
    s = cv2.subtract(a.astype(np.int16), d, dtype=cv2.CV_16S) if mistura == "multiply" else cv2.add(a.astype(np.int16), d, dtype=cv2.CV_16S)
    return cv2.convertScaleAbs(s)


class _Textura:
    """Uma textura do acervo no tamanho do filme: imagem (um termo só) ou vídeo (até TEXTURA_QUADROS_MAX quadros em laço, no
    ritmo dela, guardados com lado <= TEXTURA_LADO_VIDEO; o termo do quadro atual é refeito só quando o quadro muda)."""

    def __init__(self, arq: str, mistura: str, opacidade: float, midia: str, W: int, H: int, FPS: float):
        self.mistura, self.o, self.W, self.H, self.FPS = mistura, float(opacidade), W, H, float(FPS)
        self.video = midia == "video" or os.path.splitext(arq)[1].lower() in (".mp4", ".mov", ".webm", ".m4v")
        self._ult: tuple | None = None
        if not self.video:
            cv2 = _cv2()
            img = cv2.imread(arq, cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError("textura que eu não consigo abrir")
            img = _cobrir(img, W, H)
            self.ganho = ganho_textura(img, mistura)
            self.T = preparar_textura(img, mistura, self.o, self.ganho)
            return
        s = min(1.0, TEXTURA_LADO_VIDEO / max(W, H))
        w2, h2 = max(2, int(round(W * s)) // 2 * 2), max(2, int(round(H * s)) // 2 * 2)
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of",
                            "csv=p=0", arq], capture_output=True, text=True, timeout=60)
        try:
            num, den = (r.stdout.strip() or "24/1").split("/")
            self.fps_tex = max(1.0, float(num) / max(1.0, float(den)))
        except ValueError:
            self.fps_tex = 24.0
        b = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", arq, "-frames:v", str(TEXTURA_QUADROS_MAX), "-vf",
                            f"scale={w2}:{h2}:force_original_aspect_ratio=increase,crop={w2}:{h2},format=bgr24",
                            "-f", "rawvideo", "-"], capture_output=True, timeout=300).stdout
        n = len(b) // (w2 * h2 * 3)
        if n < 1:
            raise ValueError("textura em vídeo sem quadro legível")
        self.quadros = np.frombuffer(b[:n * w2 * h2 * 3], np.uint8).reshape(n, h2, w2, 3)
        self.ganho = ganho_textura(self.quadros[0], mistura)        # um ganho só para o laço inteiro (o grão não pisca)

    def termo(self, k: int) -> np.ndarray:
        if not self.video:
            return self.T
        i = int(k / self.FPS * self.fps_tex) % len(self.quadros)
        if self._ult is None or self._ult[0] != i:
            cv2 = _cv2()
            T = preparar_textura(self.quadros[i], self.mistura, self.o, self.ganho)   # no tamanho guardado (menor), depois amplia
            if T.shape[:2] != (self.H, self.W):
                T = cv2.resize(T, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
            self._ult = (i, T)
        return self._ult[1]

    def aplicar(self, img: np.ndarray, k: int) -> np.ndarray:
        return misturar_textura(img, self.termo(k), self.mistura)


class Acervo:
    """O `edl.acervo` resolvido para a composição: LUT por plano (cube misturado, para o leitor) e textura por plano (o bloco
    vence o filme; null no bloco desliga ali). Buraco e fecho usam a textura do filme. Tudo o que falha vira aviso."""

    def __init__(self, edl: dict, W: int, H: int, FPS: float, pasta_luts: str | None = None):
        self.cfg = edl.get("acervo") if isinstance(edl.get("acervo"), dict) else {}
        self.W, self.H, self.FPS = W, H, FPS
        self.pasta_luts = pasta_luts
        self.avisos: list[str] = []
        self._luts: dict = {}
        self._tex: dict = {}
        self.ms_textura = 0.0
        self.quadros_textura = 0
        self.planos_lut = 0

    @staticmethod
    def de(edl: dict, W: int, H: int, FPS: float) -> "Acervo | None":
        a = edl.get("acervo")
        return Acervo(edl, W, H, FPS) if isinstance(a, dict) and (a.get("lut") or a.get("textura") or a.get("blocos")) else None

    def _do_plano(self, tipo: str, plano: dict | None):
        if plano is not None:
            b = (self.cfg.get("blocos") or {}).get(str(plano.get("bloco")))
            if isinstance(b, dict) and tipo in b:
                return b[tipo]                       # None = desligado no bloco
        return self.cfg.get(tipo)

    def lut(self, plano: dict | None) -> str | None:
        e = self._do_plano("lut", plano)
        if not isinstance(e, dict) or not e.get("chave"):
            return None
        k = (e["chave"], round(float(e.get("intensidade", 1.0)), 4))
        if k not in self._luts:
            arq = _arquivo_acervo(e["chave"])
            if arq is None:
                self.avisos.append(f"filtro de cor «{e.get('id')}» sem arquivo no servidor ({e['chave']}): o filme segue sem ele")
                self._luts[k] = None
            else:
                from motor.etapas import cor as COR
                try:
                    self._luts[k] = COR.cube_misturado(arq, k[1], self.pasta_luts)[0]
                except Exception as ex:  # noqa: BLE001 - .cube ruim não derruba o filme
                    self.avisos.append(f"filtro de cor «{e.get('id')}» ilegível ({str(ex)[:80]}): o filme segue sem ele")
                    self._luts[k] = None
        return self._luts[k]

    def textura(self, plano: dict | None) -> _Textura | None:
        e = self._do_plano("textura", plano)
        if not isinstance(e, dict) or not e.get("chave") or float(e.get("opacidade") or 0) <= 0:
            return None
        k = (e["chave"], e.get("mistura"), round(float(e["opacidade"]), 4))
        if k not in self._tex:
            arq = _arquivo_acervo(e["chave"])
            if arq is None:
                self.avisos.append(f"textura «{e.get('id')}» sem arquivo no servidor ({e['chave']}): o filme segue sem ela")
                self._tex[k] = None
            else:
                try:
                    self._tex[k] = _Textura(arq, str(e.get("mistura") or "overlay"), k[2], str(e.get("midia") or "imagem"),
                                            self.W, self.H, self.FPS)
                except Exception as ex:  # noqa: BLE001 - textura ruim não derruba o filme
                    self.avisos.append(f"textura «{e.get('id')}» não abriu ({str(ex)[:80]}): o filme segue sem ela")
                    self._tex[k] = None
            if len([v for v in self._tex.values() if v is not None]) > 3:      # memória: no máximo 3 texturas vivas
                velho = next(kk for kk, v in self._tex.items() if v is not None and kk != k)
                self._tex[velho] = None
                self._tex.pop(velho)
        return self._tex.get(k)

    def aplicar_textura(self, img: np.ndarray, plano: dict | None, k: int) -> np.ndarray:
        tx = self.textura(plano)
        if tx is None:
            return img
        t = time.time()
        out = tx.aplicar(img, k)
        self.ms_textura += (time.time() - t) * 1000
        self.quadros_textura += 1
        return out

    def relatorio(self) -> dict:
        return {"avisos": list(dict.fromkeys(self.avisos)), "planos_lut": self.planos_lut, "quadros_textura": self.quadros_textura,
                "ms_textura": round(self.ms_textura / max(1, self.quadros_textura), 2)}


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


# ---------------------------------------------------------------- pessoa dentro da cena (01/12)
# Referência docs/referencias/formato-cinema-podcast-deepstory.md: quem fala sai do fundo real (máscara RVM) e entra no
# plano de outro momento do catálogo (`plano.cena.fundo`, renderizado como um plano comum, id `<plano>~cena`). O áudio
# continua o da fala; a imagem do falante é a mesma câmera da voz (o QA cobertura_sintonia vê o plano como sincronizado).
CENA_ALTURA = 0.70         # a pessoa ocupa ~70% da altura do quadro
CENA_POS = {"esq": 0.32, "centro": 0.50, "dir": 0.68}   # centro horizontal da pessoa (fração da largura)
CENA_DESFOQUE = 0.35       # fundo: lente um pouco aberta (profundidade, não borrão)
CENA_DESSAT = 0.30         # fundo: -30% de cor
CENA_LUZ = 0.92            # fundo: -8% de luz (a pessoa, na frente, lê como mais perto)
CENA_SOMBRA = 0.40         # sombra suave no contato (opacidade máxima)
CENA_PE = 0.93             # pés visíveis: a base da pessoa pousa a 93% da altura
CENA_ESCALA = (0.35, 1.0)  # nunca amplia o falante (nitidez); no mínimo 35%
CENA_AMOSTRAS = 8          # quadros do começo do plano que fixam a escala e a posição (mediana da caixa)
CENA_TOQUE_ALTO = 0.70     # pessoa que encosta nas DUAS laterais acima disto (fração da altura): close, o enquadre fica
                           # (01/12, prova real: selfie com o ombro na lateral a 0,59 da altura virava ombro fantasma ao encolher)
CENA_RAMPA = 0.14          # dissolve lateral (fração da largura) onde o tronco encosta nas laterais da fonte e a pessoa encolhe


def caixa_pessoa(a: np.ndarray, limiar: float = 0.5) -> tuple[int, int, int, int, int, int] | None:
    """(x0, y0, x1, y1, ye, yd, cx_cabeca) da pessoa na máscara; linha/coluna só conta com >= 0,5% de pixels de pessoa (fio solto não
    estica a caixa). ye/yd = 1a linha em que a pessoa encosta na lateral esquerda/direita da fonte (h = não encosta). None sem
    pessoa."""
    m = a > limiar
    h, w = m.shape
    ys = np.flatnonzero(m.sum(1) >= max(1, 0.005 * w))
    xs = np.flatnonzero(m.sum(0) >= max(1, 0.005 * h))
    if len(ys) < 2 or len(xs) < 2:
        return None
    b = max(1, int(0.01 * w))

    def toque(col: np.ndarray) -> int:
        lin = np.flatnonzero(col)
        return int(lin[0]) if len(lin) >= max(1, 0.005 * h) else h
    cab = m[ys[0]:ys[0] + max(2, int(0.10 * h))]                 # a cabeça (10% da altura do topo da pessoa): é ela que o olho centra
    hx = np.flatnonzero(cab.any(0))
    meio = int(round(float(hx.mean()))) if len(hx) else (int(xs[0]) + int(xs[-1])) // 2
    return (int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1, toque(m[:, :b].any(1)), toque(m[:, w - b:].any(1)), meio)


def transformacao_cena(caixas: list, W: int, H: int, cena: dict) -> dict | None:
    """Função pura: caixas da pessoa nos primeiros quadros do plano -> escala e posição FIXAS no plano inteiro (a pessoa não
    pula de tamanho quadro a quadro; o push-in do plano continua lendo como câmera). Pessoa cortada pela base do quadro (busto)
    fica apoiada na base; com os pés à vista, pousa em CENA_PE com sombra de contato."""
    cx = [c for c in caixas if c is not None]
    if not cx:
        return None
    x0, y0, x1, y1 = (float(np.median([c[i] for c in cx])) for i in range(4))
    toca = {"esq": x0 <= 0.01 * W, "dir": x1 >= 0.99 * W, "topo": y0 <= 0.01 * H, "base": y1 >= 0.97 * H}
    te = float(np.median([c[4] if len(c) > 4 else (0 if c[0] <= 0.01 * W else H) for c in cx]))
    td = float(np.median([c[5] if len(c) > 5 else (0 if c[2] >= 0.99 * W else H) for c in cx]))
    pos = str(cena.get("pos") or "centro")
    alto = toca["esq"] and toca["dir"] and min(te, td) < CENA_TOQUE_ALTO * H
    if toca["topo"] or alto:
        # cabeça cortada no topo, ou rosto/ombros encostando nas duas laterais (close de selfie): encolher deixaria o corte
        # da fonte solto no meio do quadro. O enquadre fica o da fala, só o fundo muda.
        return {"M": np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], np.float32), "s": 1.0, "busto": True, "toca": toca,
                "ancora": "quadro", "pos": "enquadre da fala (close: o corte da fonte fica na borda)", "pes": None}
    alt = max(1.0, y1 - y0)
    s = float(np.clip(float(cena.get("altura") or CENA_ALTURA) * H / alt, *CENA_ESCALA))
    busto = bool(toca["base"])
    base = float(H) if busto else CENA_PE * H
    ty = base - s * (float(H) if busto else y1)       # busto: a base do QUADRO da fonte vai para a base (o corte some na borda)
    alvo = CENA_POS.get(pos, 0.5) * W
    cab = float(np.median([c[6] if len(c) > 6 else (c[0] + c[2]) / 2 for c in cx]))
    tx = alvo - s * cab                               # a cabeça no ponto pedido (o corpo se ajusta dentro do quadro abaixo)
    larg = s * (x1 - x0)
    ancora = None
    if toca["esq"] and not toca["dir"]:               # braço/perna cortados pela lateral da fonte: o corte fica na borda do
        tx, ancora = 0.0, "esq"                       # quadro (a pessoa entra pela lateral), nunca solto no meio
    elif toca["dir"] and not toca["esq"]:
        tx, ancora = W - s * W, "dir"
    elif not (toca["esq"] or toca["dir"]) and larg < 0.96 * W:   # a pessoa inteira dentro do quadro (2% de folga)
        tx = float(np.clip(tx, 0.02 * W - s * x0, 0.98 * W - s * x1))
    else:                                             # tronco largo (encosta embaixo nas duas laterais): a borda do quadro corta
        tx = float(np.clip(tx, 0.15 * W - s * cab, 0.85 * W - s * cab))   # o corpo, a cabeça fica a 15% da borda no mínimo
    if ancora and ancora != pos:
        pos = f"{ancora} (pedido {cena.get('pos') or 'centro'}: o corte da fonte fica na borda)"
    return {"M": np.array([[s, 0.0, tx], [0.0, s, ty]], np.float32), "s": round(s, 4), "busto": busto, "toca": toca,
            "ancora": ancora, "pos": pos, "toque": (round(te / H, 3), round(td / H, 3)),
            "pes": None if busto else (round(tx + s * (x0 + x1) / 2, 1), round(base, 1), round(larg, 1))}


def preparar_mascara(a: np.ndarray, tf: dict) -> np.ndarray:
    """Máscara do recorte no quadro da FONTE: borda apertada (sem o anel de fundo antigo), pena de ~2 px (no quadro de 1080) e
    rampa nas bordas da fonte que a pessoa toca (ombro cortado pela lateral, cabeça cortada no topo), menos na base do busto,
    que fica na base do quadro."""
    cv2 = _cv2()
    h, w = a.shape[:2]
    m = np.clip((a.astype(np.float32) - 0.2) / 0.6, 0.0, 1.0)   # aperta a meia-tinta da borda (o halo mora em a < 0,2)
    sig = max(0.5, 0.85 * w / 1080.0)                            # pena ~2 px
    m = cv2.GaussianBlur(m, (0, 0), sig)
    toca, ancora = tf.get("toca") or {}, tf.get("ancora")
    if ancora == "quadro":                                       # enquadre da fala mantido: as bordas da fonte são as do quadro
        return m
    # tronco/braço cortado pela lateral da fonte com a pessoa encolhida: dissolve largo (14% da largura), com curva suave e
    # só da altura em que encosta para baixo (o rosto e os ombros de cima ficam inteiros)
    r = max(2, int(CENA_RAMPA * w))
    u = np.linspace(0.0, 1.0, r, dtype=np.float32)
    rampa = u * u * (3.0 - 2.0 * u)
    te, td = tf.get("toque") or (1.0, 1.0)
    for lado, frac in (("esq", te), ("dir", td)):
        if not toca.get(lado) or ancora == lado:
            continue
        y0 = max(0, int((frac - 0.08) * h))
        alt = np.clip((np.arange(h - y0, dtype=np.float32)) / max(1.0, 0.08 * h), 0.0, 1.0)[:, None]   # entra em 8% da altura
        fator = 1.0 - alt * (1.0 - (rampa[None, :] if lado == "esq" else rampa[::-1][None, :]))
        if lado == "esq":
            m[y0:, :r] *= fator
        else:
            m[y0:, w - r:] *= fator
    if toca.get("base") and not tf.get("busto"):
        rb = max(2, int(0.06 * h))
        m[h - rb:, :] *= np.linspace(1.0, 0.0, rb, dtype=np.float32)[:, None]
    return m


def _cor_da_pessoa(fr: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Descontaminação da borda: onde a máscara é parcial, a cor do pixel ainda tem o fundo ANTIGO; troca pela cor da própria
    pessoa vizinha (convolução normalizada do miolo, em 1/4 da resolução: a cor de borda não pede detalhe). Sem isso o recorte
    sai com um anel da sala original. Só a caixa da borda é misturada (de ~47 para ~12 ms em 1080x1920)."""
    cv2 = _cv2()
    h, w = fr.shape[:2]
    borda = (a > 0.02) & (a < 0.95)
    ys, xs = np.flatnonzero(borda.any(1)), np.flatnonzero(borda.any(0))
    if not len(ys):
        return fr
    pw, ph = max(8, w // 4), max(8, h // 4)
    peq = cv2.resize(fr, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    miolo = cv2.resize((a > 0.9).astype(np.float32), (pw, ph), interpolation=cv2.INTER_AREA)
    sig = max(1.0, 1.5 * pw / 270.0)
    num = cv2.GaussianBlur(peq * miolo[:, :, None], (0, 0), sig)
    den = cv2.GaussianBlur(miolo, (0, 0), sig)[:, :, None]
    viz = np.clip(np.where(den > 1e-3, num / np.maximum(den, 1e-3), peq) + 0.5, 0, 255).astype(np.uint8)
    y0, y1, x0, x1 = int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1
    fy, fx = h / ph, w / pw
    qy0, qx0 = max(0, int(y0 / fy) - 1), max(0, int(x0 / fx) - 1)
    qy1, qx1 = min(ph, int(np.ceil(y1 / fy)) + 1), min(pw, int(np.ceil(x1 / fx)) + 1)
    Y0, X0 = int(round(qy0 * fy)), int(round(qx0 * fx))
    sub = cv2.resize(viz[qy0:qy1, qx0:qx1], (int(round(qx1 * fx)) - X0, int(round(qy1 * fy)) - Y0), interpolation=cv2.INTER_LINEAR)
    viz = sub[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0]
    peso = np.clip((a[y0:y1, x0:x1].astype(np.float32) - 0.5) / 0.45, 0.0, 1.0)   # a >= 0,95: o pixel é da pessoa, fica
    out = fr.copy()
    out[y0:y1, x0:x1] = cv2.blendLinear(fr[y0:y1, x0:x1], viz, peso, 1.0 - peso)
    return out


def fundo_profundo(fundo: np.ndarray, cena: dict) -> np.ndarray:
    """O plano do momento atrás da pessoa: leve desfoque, menos cor e um pouco menos de luz (profundidade)."""
    cv2 = _cv2()
    h, w = fundo.shape[:2]
    desf = float(cena.get("desfoque", CENA_DESFOQUE) or 0.0)
    dess = float(cena.get("dessat", CENA_DESSAT) or 0.0)
    out = fundo
    if desf > 0:
        pw, ph = max(8, w // 2), max(8, h // 2)
        peq = cv2.resize(fundo, (pw, ph), interpolation=cv2.INTER_AREA)
        peq = cv2.GaussianBlur(peq, (0, 0), (1.0 + 7.0 * desf) * pw / 540.0)
        out = cv2.resize(peq, (w, h), interpolation=cv2.INTER_LINEAR)
    if dess > 0 or CENA_LUZ != 1.0:
        cinza = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        out = cv2.addWeighted(out, CENA_LUZ * (1.0 - dess), cinza, CENA_LUZ * dess, 0.5)
    return out


def compor_cena(fr: np.ndarray, a: np.ndarray, fundo: np.ndarray, tf: dict, cena: dict) -> tuple[np.ndarray, np.ndarray]:
    """Função pura: falante `fr` (máscara `a` 0..1, no quadro da fonte) recortado, escalado e posto (tf) sobre o `fundo` (outro
    plano, mesmo tamanho). Devolve (quadro, máscara da pessoa JÁ no quadro final): o texto de trás e a mão na frente usam ela."""
    cv2 = _cv2()
    h, w = fr.shape[:2]
    pessoa = _cor_da_pessoa(fr, a)
    pw_ = cv2.warpAffine(pessoa, tf["M"], (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    mw = mascara_na_cena(a, tf)
    bg = fundo_profundo(fundo, cena)
    forca = float(cena.get("sombra", CENA_SOMBRA) or 0.0)
    if forca > 0:
        # sombra suave: a silhueta borrada, um pouco abaixo e ao lado (luz de cima), só no fundo; em 1/4 da resolução
        qw, qh = max(8, w // 4), max(8, h // 4)
        sq = cv2.resize(mw, (qw, qh), interpolation=cv2.INTER_AREA)
        sq = cv2.warpAffine(sq, np.float32([[1, 0, 0.010 * qw], [0, 1, 0.008 * qh]]), (qw, qh))
        sq = cv2.GaussianBlur(sq, (0, 0), 0.012 * qh + 0.5) * (0.55 * forca)
        pes = tf.get("pes")
        if pes:                                          # pés à vista: sombra de contato (elipse achatada no chão)
            el = np.zeros((qh, qw), np.float32)
            cx, cy, larg = pes[0] * qw / w, pes[1] * qh / h, pes[2] * qw / w
            cv2.ellipse(el, (int(round(cx)), int(round(cy))), (max(1, int(0.45 * larg)), max(1, int(0.012 * qh))), 0, 0, 360, 1.0, -1)
            sq = np.maximum(sq, cv2.GaussianBlur(el, (0, 0), 0.008 * qh + 0.5) * forca)
        sombra = cv2.resize(sq, (w, h), interpolation=cv2.INTER_LINEAR)
        bg = cv2.blendLinear(np.zeros_like(bg), bg, sombra, 1.0 - sombra)
    out = cv2.blendLinear(pw_, bg, mw, 1.0 - mw)
    return out, mw


def mascara_na_cena(a: np.ndarray, tf: dict) -> np.ndarray:
    """A máscara da pessoa no lugar em que ela fica no quadro final (a mesma de `compor_cena`)."""
    cv2 = _cv2()
    h, w = a.shape[:2]
    return cv2.warpAffine(preparar_mascara(a, tf), tf["M"], (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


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


# 16/12 (releitura, onda 4, "letra legível"): o título atrás da pessoa precisa de pelo menos 90% das letras visíveis em TODO
# quadro da janela (0 a 2,3 s no gancho). Antes valia o p90 da janela com até 30% coberto: 1 quadro em 10 podia esconder a
# palavra inteira e 30% de "SOBRE DIETA" já é "SOB…TA". Agora a régua é o pior quadro (máximo), na linha mais coberta.
VISIVEL_MIN = 0.90         # parte mínima de cada linha do texto de trás que fica visível, em todo quadro
OCULTO_MAX = round(1.0 - VISIVEL_MIN, 2)     # 0,10: a pessoa cobre no máximo 10% da linha mais coberta, no pior quadro
EFEITO_MIN = 0.02          # abaixo disto a pessoa não passa na frente de verdade (o "atrás" não aparece)
DESLOCA = (0.0, -0.08, -0.16, 0.08, -0.24)   # posições testadas para o texto de trás (fração da altura), na ordem de preferência
ESCALAS = (1.0, 0.85, 0.72)  # 16/12: escalas testadas (o título menor cabe acima da cabeça ou entre os ombros)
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


def escalar(val, s: float, W: int, H: int):
    """16/12: camada RGBA do kit escalada `s` em volta do centro da caixa dela (cortada nas bordas do quadro). s = 1: a mesma.
    Reduzir com INTER_AREA: a letra menor continua nítida (nunca amplia: as escalas testadas são <= 1)."""
    if val is None or val[0] != "rgba" or abs(s - 1.0) < 1e-6:
        return val
    cv2 = _cv2()
    y0, y1, x0, x1, rgb, al = _rgba(val)
    h, w = y1 - y0, x1 - x0
    nh, nw = max(1, int(round(h * s))), max(1, int(round(w * s)))
    # 16/12 (fechamento da onda 4, achado do revisor): a camada do kit tem alfa DIRETO (RGB do pixel transparente = 0). Reduzir
    # RGB e alfa separados puxava a cor da borda para o preto (anel escuro em volta da letra branca). Pré-multiplica o RGB pelo
    # alfa antes do resize e divide depois: a borda fica com a cor da letra e só o alfa cai.
    af = np.asarray(al, dtype=np.float32).reshape(h, w, 1) / 255.0
    pm = np.asarray(rgb, dtype=np.float32) * af
    pm2 = cv2.resize(pm, (nw, nh), interpolation=cv2.INTER_AREA).reshape(nh, nw, -1)
    af2 = cv2.resize(af.reshape(h, w), (nw, nh), interpolation=cv2.INTER_AREA).reshape(nh, nw, 1)
    r2 = np.where(af2 > 1e-4, pm2 / np.maximum(af2, 1e-4), 0.0)
    r2 = np.clip(np.rint(r2), 0, 255).astype(rgb.dtype).reshape((nh, nw) + tuple(np.asarray(rgb).shape[2:]))
    a2 = np.clip(np.rint(af2 * 255.0), 0, 255).astype(al.dtype).reshape(nh, nw, 1)
    ny0, nx0 = int(round((y0 + y1) / 2 - nh / 2)), int(round((x0 + x1) / 2 - nw / 2))
    cy0, cx0 = max(0, -ny0), max(0, -nx0)
    cy1, cx1 = nh - max(0, ny0 + nh - H), nw - max(0, nx0 + nw - W)
    if cy1 <= cy0 or cx1 <= cx0:
        return None
    return ("rgba", ny0 + cy0, ny0 + cy1, np.ascontiguousarray(r2[cy0:cy1, cx0:cx1]), np.ascontiguousarray(a2[cy0:cy1, cx0:cx1]),
            nx0 + cx0, nx0 + cx1)


def posicionar_atras(val, cand, W: int, H: int):
    """16/12: o texto de trás numa posição candidata (deslocamento, escala); aceita o deslocamento sozinho (formato antigo)."""
    d, s = cand if isinstance(cand, tuple) else (float(cand or 0.0), 1.0)
    return deslocar(escalar(val, s, W, H), int(round(d * H)), H)


def lugar_na_frente(edl: dict, de: float, ate: float) -> tuple[float, float] | None:
    """22/12: onde o texto de trás da janela [de, ate] (s) entra quando vai para a FRENTE. É a reserva que o passo `rostos` deixou
    em `origem.texto_rosto.reserva_frente` (fora do rosto, na zona segura, sem bater na legenda): (deslocamento, escala).
    None = não há lugar fora do rosto: o texto sai do filme. Sem reserva escrita (EDL de antes, sem detector de rosto): o lugar
    da direção, como sempre foi."""
    res = ((edl.get("origem") or {}).get("texto_rosto") or {}).get("reserva_frente")
    if not isinstance(res, dict):
        return (0.0, 1.0)
    ms = [m for m in edl.get("motion") or [] if m.get("atras") and float(m.get("de") or 0) < ate and float(m.get("ate") or 0) > de]
    if not ms or any(str(m.get("id")) not in res for m in ms):
        return (0.0, 1.0)
    vals = [res[str(m.get("id"))] for m in ms]
    if any(not isinstance(v, (list, tuple)) or len(v) != 2 for v in vals):
        return None
    lugares = {(float(v[0]), float(v[1])) for v in vals}
    return next(iter(lugares)) if len(lugares) == 1 else None   # dois títulos de trás juntos, cada um com um lugar: a camada é uma só


def candidatos_atras() -> list[tuple[float, float]]:
    """Na ordem de preferência: o tamanho da direção em todas as alturas, depois cada escala menor em todas as alturas."""
    return [(d, s) for s in ESCALAS for d in DESLOCA]


def janelas(ks: list[int]) -> list[tuple[int, int]]:
    """Quadros seguidos viram janelas [a, b)."""
    out = []
    for k in sorted(ks):
        if out and k == out[-1][1]:
            out[-1] = (out[-1][0], k + 1)
        else:
            out.append((k, k + 1))
    return out


def escolher_posicao(cobertura: dict, vazio: bool) -> tuple:
    """Função pura: cobertura[candidato] = parte da linha mais coberta do texto sob a pessoa, por quadro. O candidato é o
    deslocamento (float, formato antigo) ou (deslocamento, escala). Devolve (candidato, motivo); None = texto vai para a
    FRENTE (nenhuma posição se lê).

    16/12 (onda 4): legível = no PIOR quadro a pessoa cobre no máximo OCULTO_MAX (90% das letras visíveis em todo quadro;
    antes era o p90 até 30%). Ordem: tamanho da direção em todas as alturas, depois as escalas menores; entre as legíveis, a
    primeira em que a pessoa passa na frente de verdade (>= EFEITO_MIN no pior quadro), senão a primeira legível."""
    if vazio:
        return 0.0, "sem pessoa na janela: texto normal"
    if not cobertura:
        return None, "sem medida da pessoa: texto na frente"
    pior = {c: max(v) if v else 0.0 for c, v in cobertura.items()}

    def chave(c):
        return c if isinstance(c, tuple) else (float(c), 1.0)
    ordem = {c: i for i, c in enumerate(candidatos_atras())}
    cands = sorted(pior, key=lambda c: ordem.get(chave(c), len(ordem)))
    legiveis = [c for c in cands if pior[c] <= OCULTO_MAX + 1e-9]
    if not legiveis:
        m = min(pior.values())
        return None, (f"a pessoa cobriria {m:.0%} do texto em algum quadro em qualquer altura e escala (só {1 - m:.0%} visível; "
                      f"mínimo {VISIVEL_MIN:.0%}): texto na frente")
    # 16/12 (fechamento da onda 4, achado do revisor): o tamanho da direção legível vence qualquer escala menor, mesmo sem o
    # efeito atrás (antes «85% do tamanho com 5% coberto» vencia «100% do tamanho com 0% coberto» só pelo efeito, e o título do
    # gancho perdia 15% a 28% do tamanho). Reduz só quando nenhuma altura no tamanho da direção se lê.
    cheio = [c for c in legiveis if abs(chave(c)[1] - 1.0) < 1e-6]
    grupo = cheio or legiveis
    com_efeito = [c for c in grupo if pior[c] >= EFEITO_MIN]
    c = (com_efeito or grupo)[0]
    d, s = chave(c)
    return c, (f"atrás da pessoa, no pior quadro {pior[c]:.0%} coberto ({1 - pior[c]:.0%} visível)"
               + (f", deslocado {d:+.0%} da altura" if d else "") + (f", {s:.0%} do tamanho" if abs(s - 1.0) > 1e-6 else ""))


def compor(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, *,
           partes: int | None = None, cache_partes: pathlib.Path | None = None, **kw) -> dict:
    """Ver `_compor`. 27/11: um pool de 2 threads, dividido pela camada da frente e pela de trás, lê os PNG do kit adiantado.

    01/12: `partes` > 1 divide a linha do tempo em trechos compostos em processos separados (`_compor_partes`); sem corte
    seguro, ou com recortador que não vai para outro processo, cai no caminho de sempre.
    02/12: sem `partes`, o número sai de `decidir_partes` (cota de CPU, duração, memória e pids livres; ver a regra acima).
    `cache_partes`: pasta onde cada parte fica guardada pela impressão das entradas dela (`chave_parte`); a reedição que só
    mexe num trecho recodifica só a parte daquele trecho."""
    regra = None
    if partes is None:
        if kw.get("quadros") is None:
            fmt = edl.get("formato", {})
            fps = float(fmt.get("fps", 30))
            jan = kw.get("janela")
            dur = (min(float(edl["duracao"]), jan[1]) - jan[0]) if jan else float(edl["duracao"])
            n, regra = decidir_partes(max(0.0, dur) if fps else None)
        else:
            n = 1
    else:
        n = max(1, int(partes))
    if n > 1 and kw.get("quadros") is None:
        r = _compor_partes(edl, planos_res, dir_overlay, mix_wav, pathlib.Path(saida), n, cache_partes=cache_partes, **kw)
        if r is not None:
            if regra is not None:
                r["partes_regra"] = regra
            return r
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="overlay")
    try:
        r = _compor(edl, planos_res, dir_overlay, mix_wav, saida, pool=pool, **kw)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    if regra is not None:
        r["partes_regra"] = regra
    return r


def _compor(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, *,
            janela: tuple[float, float] | None = None, crf: int | None = None, threads: int = 3, nice: int = 5, progresso=None,
            dir_overlay_atras: str | None = None, recortador=None, pool: ThreadPoolExecutor | None = None,
            quadros: tuple[int, int] | None = None, so_video: bool = False, preset: str = "veryfast") -> dict:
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
    # 09/12: o fundo do fecho desfocado vem ANTES dos outros efeitos (a íris da aba71 abre já sobre o fundo borrado)
    efeitos = FX.efeitos_fecho(edl) + FX.preparar(list(edl.get("fx", []) or []), planos)
    if montagem_de_hoje(edl):
        # 23/12: o plano troca no quadro mais perto do corte, e a transição comparava o segundo exato: corte em 14,438 s, quadro em 14,433 s. Um quadro do
        # plano novo passava por «ainda não cortou» e mostrava o plano SEGUINTE a ele, um lampejo de outra cena. O corte da transição é o do quadro
        efeitos = [{**e, "t": quadro(float(e["t"]), FPS) / FPS - 1e-6} if e["tipo"] in ("salto", "gl", "whip", "mascara", "aba71") else e for e in efeitos]
        # e sem o aro: o fio de cor em volta não acompanhava a silhueta e parecia recorte malfeito
        efeitos = [{**e, "params": {"borda": [0.0, 0.0, 0.0, 0.0], **(e.get("params") or {})}} if e.get("nome") == "pessoa" else e for e in efeitos]
    saltos = [e for e in efeitos if e["tipo"] in ("salto", "gl")]
    um_cache: dict = {}
    # 16/12 (onda 5b): filtro de cor e textura do acervo (edl.acervo). Sem o campo: None, e nada abaixo muda (filme de hoje)
    acv = Acervo.de(edl, W, H, FPS)

    def lut_de(i: int) -> str | None:
        return acv.lut(planos[i]) if (acv is not None and 0 <= i < len(planos)) else None

    def tex(img, i: int | None, k: int):
        """Textura do acervo no quadro k (plano i; None = buraco/fecho, vale a do filme). Sem acervo: o próprio quadro."""
        if acv is None:
            return img
        return acv.aplicar_textura(img, planos[i] if i is not None and 0 <= i < len(planos) else None, k)

    def pular(n: int) -> float:
        """Segundos a pular num plano para o leitor começar no quadro n DELE: meio quadro antes de n. O -ss com 4 casas
        arredonda n/fps para cima (20/30 vira 0,6667 > 0,66667) e o ffmpeg, com busca exata, descarta o próprio quadro n:
        o trecho saía um quadro adiantado (01/12, visto na composição em partes). Meio quadro antes cai sempre entre n-1 e n
        (o erro do arredondamento é < 0,0001 s) e o primeiro quadro devolvido é o n. Vale para toda busca no meio de um plano:
        a janela, a passada prévia do texto de trás, os planos sobrepostos, o quadro anterior a uma parte e o primeiro quadro
        de cada parte (antes só este último). n <= 0: do começo, como sempre."""
        return (n - 0.5) / FPS if n > 0 else 0.0

    def um_quadro(i: int, ultimo: bool, cru: bool = False):
        """Primeiro (ou último) quadro do plano i, lido sob demanda e guardado: o salto mostra o vizinho na emenda.
        16/12 (fechamento da 5b, achado do revisor): `cru=True` devolve o quadro SEM a textura do acervo, para quem ainda vai
        passá-lo pelo tex() (o buraco no começo de uma parte): antes o grão entrava duas vezes ali."""
        if not 0 <= i < len(planos):
            return None
        if cru:
            um_quadro(i, ultimo)
            return um_cache.get(("cru", i, ultimo))
        if (i, ultimo) not in um_cache:
            pl = planos[i]
            arq = planos_res.get(pl["id"], {}).get("arquivo")
            fr = None
            if arq and os.path.exists(arq):
                n = quadro(pl["t1"], FPS) - quadro(pl["t0"], FPS)
                rd = leitor(arq, W, H, pular(n - 3) if ultimo else 0.0, lut=lut_de(i))
                for q in rd:
                    fr = q
                    if not ultimo:
                        break
                rd.close()
            q = cena_solta(i, fr, ultimo)
            um_cache[("cru", i, ultimo)] = q
            if q is not None and acv is not None:          # 16/12: o vizinho do salto com a mesma textura do plano dele
                q = tex(q.copy(), i, quadro(pl["t1"], FPS) - 1 if ultimo else quadro(pl["t0"], FPS))
            um_cache[(i, ultimo)] = q
        return um_cache[(i, ultimo)]

    from motor.etapas.montagem.planos import id_cena
    tf_cache: dict = {}

    def cena_de(i: int) -> dict | None:
        c = planos[i].get("cena") if 0 <= i < len(planos) else None
        return c if isinstance(c, dict) and c.get("fundo") else None

    def arq_fundo(i: int) -> str | None:
        a2 = planos_res.get(id_cena(planos[i]["id"]), {}).get("arquivo")
        return a2 if a2 and os.path.exists(a2) else None

    def com_memoria_guardada(fn):
        """Roda fn com o modelo zerado e devolve a memória como estava (passada prévia e composição seguem de onde estavam)."""
        guarda = list(rec._estado) if getattr(rec, "_estado", None) is not None else None
        rec.novo_plano()
        try:
            return fn()
        finally:
            if guarda is not None:
                rec._estado = guarda

    def tf_cena(i: int) -> dict | None:
        """Escala e posição da pessoa no plano i: mediana da caixa nos CENA_AMOSTRAS primeiros quadros, uma vez por plano. É
        a mesma conta em toda parte da composição em partes (mesmos quadros, mesmo modelo): a pessoa nunca pula de lugar."""
        if i not in tf_cache:
            tf = None
            arq = planos_res.get(planos[i]["id"], {}).get("arquivo")
            if rec is not None and cena_de(i) and arq_fundo(i) and arq and os.path.exists(arq):
                def medir():
                    caixas = []
                    rd = leitor(arq, W, H, 0.0)
                    for q in rd:
                        caixas.append(caixa_pessoa(rec.alfa(q)))
                        if len(caixas) >= CENA_AMOSTRAS:
                            break
                    rd.close()
                    return caixas
                tf = transformacao_cena(com_memoria_guardada(medir), W, H, cena_de(i))
            tf_cache[i] = tf
        return tf_cache[i]

    def cena_solta(i: int, fr, ultimo: bool):
        """Quadro solto do plano i (o vizinho que o salto/gl mostra na emenda) já com a pessoa dentro da cena."""
        if fr is None or cena_de(i) is None or tf_cena(i) is None:
            return fr
        n = quadro(planos[i]["t1"], FPS) - quadro(planos[i]["t0"], FPS)
        rd = leitor(arq_fundo(i), W, H, max(0, n - 3) / FPS if ultimo else 0.0, lut=lut_de(i))
        f2 = None
        for q in rd:
            f2 = q
            if not ultimo:
                break
        rd.close()
        if f2 is None:
            return fr
        a = com_memoria_guardada(lambda: rec.alfa(fr))
        return compor_cena(fr, a, f2, tf_cena(i), cena_de(i))[0]

    def vizinhos(tt: float, i: int, anterior):
        """Só quando um salto está no ar: o anterior é o último quadro já visto (ou lido do plano i-1); o seguinte, o 1o de i+1."""
        if not saltos or not FX.ativos(saltos, tt):
            return None
        if anterior is not None and acv is not None:
            # 16/12 (fechamento da 5b): o último quadro visto é guardado SEM textura; na emenda do salto ele leva a mesma
            # textura que o vizinho seguinte (um_quadro), e o grão não muda de cara por 1 ou 2 quadros
            cru_ant = anterior
            return {"anterior": lambda: tex(cru_ant.copy(), max(0, i - 1), max(0, int(round(tt * FPS)) - 1)),
                    "seguinte": lambda: um_quadro(i + 1, False)}
        return {"anterior": (lambda: anterior) if anterior is not None else (lambda: um_quadro(i - 1, True)),
                "seguinte": lambda: um_quadro(i + 1, False)}
    saida.parent.mkdir(parents=True, exist_ok=True)
    tmp = saida.with_name(saida.stem + ".tmp.mp4")
    cmd = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-y",
           "-filter_threads", filter_threads(), "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if mix_wav and not so_video:
        cmd += ["-ss", f"{fa / FPS:.4f}", "-i", mix_wav, "-map", "0:v", "-map", "1:a", *CODEC_AUDIO]
    # 03/12 (bloco 5): a ÚNICA codificação com perda do vídeo (os planos chegam sem perda). Quadro-chave a cada 2 s (GOP do
    # Instagram/Reels; o padrão do x264 era 250 quadros); a junção das partes e o pico do mix só copiam o fluxo (-c:v copy)
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=2:c0f=t+u", "-c:v", "libx264",
            "-preset", str(preset or "veryfast"), "-crf", str(crf), "-profile:v", "high", "-g", str(gop(FPS)), "-x264-params", "aq-mode=3",
            "-threads", str(threads),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-t", f"{(fb - fa) / FPS:.4f}"] + ([] if so_video else ["-movflags", "+faststart"]) + [str(tmp)]
    ov = Overlay(dir_overlay, pool)
    ov_atras = Overlay(dir_overlay_atras, pool)
    rec = recortador if (recortador is not None and getattr(recortador, "disponivel", False)) else None
    pessoa = {"quadros_mascara": 0, "maos_quadros": 0, "atras_quadros": 0, "atras_oculto_max": 0.0, "atras_oculto_medio": 0.0, "desfoque_quadros": 0, "destaque_quadros": 0, "pele_quadros": 0,
              "ms_mascara": 0.0, "sem_modelo": bool(dir_overlay_atras or any((p.get("fundo") or {}).get("desfoque") or (p.get("fundo") or {}).get("destaque")
                                                     for p in edl["planos"]))
              and rec is None,
              "pele_sem_modelo": rec is None and any((p.get("pessoa") or {}).get("pele") for p in edl["planos"]),   # automática: só registra
              "cena_quadros": 0, "cena_planos": [], "cena_sem_modelo": rec is None and any((p.get("cena") or {}).get("fundo") for p in edl["planos"])}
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
    # 17/12 (onda 11): efeitos-assinatura (janela que vira tela, palavras que saem/entram num objeto). Sem `efeitos`: vazio,
    # e nada abaixo muda (o filme de antes)
    efs = EFE.Efeitos(edl, planos_res, W, H, FPS, lambda arq, s: leitor(arq, W, H, s))
    pessoa["avisos"] = []                                    # 16/12: título que não coube atrás da pessoa (foi para a frente)
    # 22/12 (batida de loja do Super Kal, filme 1 v8 e v10): o título de trás que vai para a FRENTE entrava no lugar de trás, em
    # cima do rosto. Agora entra na reserva fora do rosto (`lugar_na_frente`), ou sai do filme se não há lugar
    frente_de: dict[int, tuple | None] = {}
    sem_atras = bool((edl.get("origem") or {}).get("sem_atras"))   # a conferência reprovou o recorte da pessoa neste filme

    def para_a_frente(a0: int, b0: int, porque: str) -> tuple | None:
        lugar = lugar_na_frente(edl, a0 / FPS, b0 / FPS)
        for k in range(a0, b0):
            posicao[k] = None
            frente_de[k] = lugar
        fim = ("não há lugar na frente fora do rosto: o título saiu do filme" if lugar is None else
               "entrou na frente da pessoa, sem o efeito atrás" if lugar == (0.0, 1.0) else
               f"entrou na frente, fora do rosto (escala {lugar[1]:g}, {lugar[0]:+.0%} da altura)")
        pessoa["avisos"].append(f"texto de trás de {a0 / FPS:.2f} a {b0 / FPS:.2f} s: {porque}; {fim}")
        return lugar

    if dir_overlay_atras and (rec is None or sem_atras):
        for a0, b0 in janelas(ov_atras.presentes(k for k in range(fa, fb) if k in plano_de)):
            lugar = para_a_frente(a0, b0, "o recorte da pessoa foi reprovado pela conferência" if sem_atras else "sem o modelo de recorte no disco")
            pessoa["janelas_atras"].append({"de": round(a0 / FPS, 2), "ate": round(b0 / FPS, 2), "deslocamento": None, "escala": None,
                                            "visivel_min": None, "decisao": "na frente", "frente": list(lugar) if lugar else None})
    elif rec is not None and dir_overlay_atras:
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
                if tf_cena(i) is not None:                   # pessoa dentro da cena: o texto é medido contra a pessoa já posta
                    a = mascara_na_cena(a, tf_cena(i))
                pessoa_vista = pessoa_vista or float(a.mean()) > 0.02
                val = ov_atras.pegar(k)
                for cand in candidatos_atras():              # 16/12: altura E escala (antes só a altura)
                    if cand in fora_da_zona:
                        continue
                    v = posicionar_atras(val, cand, W, H)
                    if cand != (0.0, 1.0) and (v is None or (v[0] == "rgba" and (v[1] < ZONA[0] * H or v[2] > ZONA[1] * H))):
                        fora_da_zona.add(cand)               # um quadro fora da zona segura já tira a posição inteira
                        cob.pop(cand, None)
                        continue
                    cob.setdefault(cand, []).append(cobertura(v, a))
            if rd is not None and hasattr(rd, "close"):
                rd.close()
            if i_atual is not None and hasattr(rec, "_estado"):
                estado_fim[b0] = (i_atual, list(rec._estado))   # a composição continua a memória do modelo depois da janela
            cob_ok = {x: v for x, v in cob.items() if x not in fora_da_zona}
            d, motivo = escolher_posicao(cob_ok, not pessoa_vista)
            if d is not None and not isinstance(d, tuple):
                d = (float(d), 1.0)                          # "sem pessoa": a posição da direção
            lugar = None
            for k in range(a0, b0):
                posicao[k] = d
            if d is None:                                    # texto foi para a frente: só fica a máscara de quem vai desfocar
                for k in range(a0, b0):
                    if not PESSOA.usa_mascara(planos[plano_de[k]]):
                        guardadas.pop(k, None)
                pior = min((max(v) for v in cob_ok.values() if v), default=None)
                lugar = para_a_frente(a0, b0, f"nenhuma altura nem escala deixa {VISIVEL_MIN:.0%} das letras visíveis em todo quadro"
                                      + (f" (melhor: {1 - pior:.0%})" if pior is not None else ""))
            pior_esc = max(cob_ok.get(d) or [0.0]) if d is not None else None
            pessoa["janelas_atras"].append({"de": round(a0 / FPS, 2), "ate": round(b0 / FPS, 2),
                                            "deslocamento": d[0] if d is not None else None,
                                            "escala": d[1] if d is not None else None,
                                            "visivel_min": round(1.0 - pior_esc, 3) if pior_esc is not None else None,
                                            "decisao": motivo, **({"frente": list(lugar) if lugar else None} if d is None else {})})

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
            rd = leitor(arq, W, H, pular(c - 1 - quadro(pl["t0"], FPS)), lut=lut_de(i))
            fr = next(rd, None)
            rd.close()
        return fr if fr is not None else um_quadro(i, True, cru=True)   # 16/12: cru, o tex() do buraco põe o grão uma vez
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
            img = tex(reserva().copy(), None, k)
            img = frente(FX.aplicar(img, k / FPS, efeitos, hist, vizinhos(k / FPS, i - 1, ult)), k)
            enc.stdin.write(img.tobytes())
            k += 1
            escritos += 1
            buracos += 1
        arq = planos_res.get(p["id"], {}).get("arquivo")
        lut_p = lut_de(i)
        if lut_p and acv is not None:
            acv.planos_lut += 1
        rd = leitor(arq, W, H, pular(k - p0), lut=lut_p) if arq and os.path.exists(arq) else iter(())
        anterior = ult                                       # último quadro do plano anterior (o salto mostra na emenda)
        desf = float((p.get("fundo") or {}).get("desfoque") or 0.0)
        dest = float((p.get("fundo") or {}).get("destaque") or 0.0)
        pele = float((p.get("pessoa") or {}).get("pele") or 0.0)
        mao = (p.get("pessoa") or {}).get("maos_na_frente")
        # 30/11 (dono, 4ª queixa: "legenda transparecendo com erro"): a mão por cima da legenda usa cor de pele e, em plano fechado,
        # confundia pescoço, ombro e dobra da camisa com mão e APAGAVA as letras (AMBIENTE/PERCEBER/CADA, v70 aos 31 s).
        # Legenda inteira vale mais que a mão na frente: padrão desligado; quem quiser liga com pessoa.maos_na_frente no plano.
        mao = float(os.environ.get("EDITOR_MAOS_NA_FRENTE", "0") or 0.0) if mao is None else float(mao)
        cena = cena_de(i)
        rd2, tf, f2 = None, None, None
        if cena is not None:
            tf = tf_cena(i)                                  # antes do novo_plano: a medida devolve a memória como estava
            info = {"plano": p["id"], "momento": cena.get("momento")}
            if rec is None:
                info["decisao"] = "sem modelo de pessoa: o plano da fala entra como gravado"
            elif arq_fundo(i) is None:
                info["decisao"] = "sem o clipe do fundo: o plano da fala entra como gravado"
            elif tf is None:
                info["decisao"] = "nenhuma pessoa achada no começo do plano: o plano da fala entra como gravado"
            else:
                rd2 = leitor(arq_fundo(i), W, H, pular(k - p0), lut=lut_p)
                info.update(escala=tf["s"], pos=tf["pos"], busto=tf["busto"], decisao="pessoa dentro da cena")
            pessoa["cena_planos"].append(info)
        ult_cena = None
        if rec is not None:
            rec.novo_plano()                                 # a máscara tem memória entre quadros: zera no corte
        while k < min(p1, fb):
            fr = next(rd, None)
            if fr is None:
                fr = reserva()
            ult = fr
            img = fr.copy()
            m_tela = None
            if efs:
                img, m_tela = efs.aplicar_janelas(img, k)  # a janela vira tela ANTES da pessoa (ela continua na frente)
            if rd2 is not None:
                q2 = next(rd2, None)
                if q2 is not None:
                    f2 = q2                                  # fundo que acaba antes do plano: segura o último quadro
            na_cena = rd2 is not None and f2 is not None
            tex_feita = False
            atras_val = ov_atras.pegar(k)
            a = None
            d_at = posicao.get(k, (0.0, 1.0))
            if atras_val is not None and d_at is None:     # nenhuma posição legível: o texto entra na frente, fora do rosto
                lugar_k = frente_de.get(k, (0.0, 1.0))
                atras_frente = posicionar_atras(atras_val, lugar_k, W, H) if lugar_k is not None else None
                atras_val = None
            else:
                atras_frente = None
                atras_val = posicionar_atras(atras_val, d_at, W, H)   # 16/12: altura e escala da passada prévia
            if rec is not None and (desf > 0 or dest > 0 or pele > 0 or atras_val is not None or na_cena or m_tela is not None):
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
                if m_tela is not None:                       # quem está na frente da janela continua na frente da tela
                    am = (a * m_tela)[..., None]
                    img = np.clip(img.astype(np.float32) * (1 - am) + fr.astype(np.float32) * am, 0, 255).astype(np.uint8)
                if pele > 0:
                    img = suavizar_pele(img, a, pele)
                    pessoa["pele_quadros"] += 1
                if na_cena:                                  # o fundo real sai; o destaque e o desfoque dele não se aplicam
                    img, a = compor_cena(img, a, f2, tf, cena)
                    ult_cena = img.copy()                    # cópia: o texto de trás escreve no img logo abaixo
                    pessoa["cena_quadros"] += 1
                if dest > 0 and not na_cena:
                    img = destacar(img, a, dest)
                    pessoa["destaque_quadros"] += 1
                if desf > 0 and not na_cena:
                    img = desfocar_fundo(img, a, desf)
                    pessoa["desfoque_quadros"] += 1
                img, tex_feita = tex(img, i, k), True        # 16/12: textura na imagem, antes do texto atrás da pessoa
                if atras_val is not None:
                    img, oc = texto_atras(img, atras_val, a)
                    pessoa["atras_quadros"] += 1
                    oculto_soma += oc
                    pessoa["atras_oculto_max"] = max(pessoa["atras_oculto_max"], round(oc, 3))
            elif atras_val is not None:                     # sem modelo: por cima e depois do FX, exatamente como antes
                atras_frente = atras_val
            base_pessoa = ult_cena if na_cena and ult_cena is not None else fr   # o quadro SEM texto (gagueira, mão na frente)
            if not tex_feita:
                img = tex(img, i, k)                         # 16/12: sem modelo de pessoa, a textura entra aqui (antes do FX)
            if efeitos:
                img = FX.aplicar(img, k / FPS, efeitos, hist, vizinhos(k / FPS, i, anterior))
                hist.append(base_pessoa)
                if len(hist) > 4:
                    hist.pop(0)
            if atras_frente is not None:
                img = Overlay.aplicar(img, atras_frente)
            if efs:
                img = efs.aplicar_cartoes(img, k)            # 22/12: a janela sem tela na cena, na frente de tudo o que é imagem
                img = efs.aplicar_textos(img, k)             # palavras que saem do microfone / entram no fone
            frente_val = ov.pegar(k)
            if a is not None and mao > 0 and frente_val is not None:   # máscara já calculada neste quadro: sem custo extra
                caixa = MAOS.peso_maos_caixa(base_pessoa, a, mao)     # 27/11: antes do texto, e só a caixa da mão é guardada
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
        if rd2 is not None:
            rd2.close()
        if ult_cena is not None:
            ult = ult_cena                                   # o vizinho do salto e o buraco seguram o quadro COMPOSTO
    while k < fb:                                            # depois do último plano (fecho cheio do kit)
        img = tex(reserva().copy(), None, k)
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
    efs.fechar()
    dt = time.time() - t0
    if pessoa["atras_quadros"]:
        pessoa["atras_oculto_medio"] = round(oculto_soma / pessoa["atras_quadros"], 3)
    pessoa["ms_mascara"] = round(t_masc * 1000 / max(1, pessoa["quadros_mascara"]), 1)
    r = {"final": str(saida), "quadros": escritos, "quadros_sem_plano": buracos, "s": round(dt, 1), "pessoa": pessoa,
         "ms_quadro": round(dt * 1000 / max(1, escritos), 1), "janela": [fa / FPS, fb / FPS]}
    if acv is not None:
        r["acervo"] = acv.relatorio()
    if efs:
        r["efeitos"] = efs.relatorio()
    return r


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

# ---------------------------------------------------------------- quantas partes (02/12): regra explícita
# Medido em produção (v238, 163 s, 24 vCPU / 24 GB / pids_max 1000): 4 partes = composição de 112 s (~100 s cada parte). O
# número de partes agora sai de quatro tetos, o menor vence (e nunca passa de PARTES_MAX):
#   cpu      = núcleos da cota (cpu.max) / CPU_POR_PARTE. Cada parte ocupa ~3 núcleos: o laço Python por quadro (1), o x264
#              com 2 threads (~1,3) e o leitor do plano + PNG do kit (~0,5). 24 vCPU -> 8; 8 vCPU -> 2.
#   duracao  = segundos do trecho / SEG_POR_PARTE. Parte com menos de 15 s não paga o custo fixo (processo novo, imports,
#              modelo de pessoa, abertura do x264). 163 s -> 10; 2 min -> 8; 30 s -> 2; < 30 s -> 1 (um processo, como antes).
#   memoria  = memória LIVRE do cgroup (memory.max - anônima atual) * 0,75 / MEM_POR_PARTE_GB. Uma parte 1080x1920 fica em
#              ~0,6 a 0,9 GB (Python + x264 veryfast + leitor); 1,5 GB deixa folga para o modelo de pessoa e o LRU do kit.
#   pids     = (pids.max - pids atuais - PIDS_FOLGA) / PIDS_POR_PARTE. Uma parte abre ~30 tarefas (Python com 2 threads do
#              OpenCV, 2 do PNG e o BLAS do iniciar.sh; leitor ffmpeg com -threads 2; x264 com -threads 2 e as threads do
#              ffmpeg); 40 com folga. pids_max 1000 já bateu 1000 (planos + Chromium): a folga de 200 fica para API, site e
#              os outros workers, e a conta é feita na hora da composição (o overlay e os planos já fecharam).
# 24 vCPU, 24 GB, 163 s -> min(8, 10, ~12, ~18) = 8 partes. EDITOR_COMP_PARTES fixa o número à mão (1 desliga), mas os tetos
# de memória e de pids continuam valendo (segurança, nunca velocidade).
CPU_POR_PARTE = 3
SEG_POR_PARTE = 15.0
MEM_POR_PARTE_GB = 1.5
PIDS_POR_PARTE = 40
PIDS_FOLGA = 200


def _recursos_agora() -> dict:
    """Núcleos da cota, memória livre (GB) e pids livres do contêiner agora (None no que não se lê). Separado para o teste."""
    from motor.etapas.montagem.comum import ler_cgroup, nucleos
    try:
        cg = ler_cgroup() or {}
    except Exception:  # noqa: BLE001 - leitura do cgroup nunca derruba a composição
        cg = {}
    mem_livre = None
    usada = cg.get("mem_sem_cache") if cg.get("mem_sem_cache") is not None else cg.get("mem_anon")
    if cg.get("mem_max") and usada is not None:
        mem_livre = max(0.0, (cg["mem_max"] - usada) / 1e9)
    pids_livres = None
    if cg.get("pids_max") and cg.get("pids") is not None:
        pids_livres = max(0, int(cg["pids_max"]) - int(cg["pids"]))
    return {"nucleos": nucleos(), "mem_livre_gb": mem_livre, "pids_livres": pids_livres}


def regra_partes(dur_s: float, nucleos: int, mem_livre_gb: float | None = None, pids_livres: int | None = None,
                 manual: int | None = None) -> tuple[int, dict]:
    """Função pura: (partes, conta). `manual` (EDITOR_COMP_PARTES) troca os tetos de cpu e de duração pelo número dado."""
    tetos: dict = {}
    if manual is not None:
        tetos["manual"] = max(1, int(manual))
    else:
        tetos["cpu"] = max(1, int(nucleos) // CPU_POR_PARTE)
        tetos["duracao"] = max(1, int(float(dur_s) // SEG_POR_PARTE))
    if mem_livre_gb is not None:
        tetos["memoria"] = max(1, int(float(mem_livre_gb) * 0.75 // MEM_POR_PARTE_GB))
    if pids_livres is not None:
        tetos["pids"] = max(1, int((int(pids_livres) - PIDS_FOLGA) // PIDS_POR_PARTE))
    n = max(1, min(PARTES_MAX, *tetos.values()))
    return n, {"tetos": tetos, "partes": n, "nucleos": int(nucleos),
               "mem_livre_gb": round(mem_livre_gb, 1) if mem_livre_gb is not None else None, "pids_livres": pids_livres}


def _manual() -> int | None:
    v = os.environ.get("EDITOR_COMP_PARTES")
    if v is None or not str(v).strip():
        return None
    try:
        return max(1, int(v))
    except ValueError:
        return None


def decidir_partes(dur_s: float | None) -> tuple[int, dict]:
    """Partes da composição deste trecho, com a conta (vai para o relatório da montagem)."""
    manual = _manual()
    if manual is None and dur_s is None:
        return 1, {"tetos": {}, "partes": 1}
    r = _recursos_agora()
    return regra_partes(float(dur_s or 0.0), r["nucleos"], r["mem_livre_gb"], r["pids_livres"], manual=manual)


# Trechos x processos (02/12, reuso entre versões): a linha do tempo é cortada numa GRADE de trechos que só depende da duração
# (e do EDL, pelas regras de corte), nunca de quantos processos há agora; os processos (a regra acima) pegam os trechos de uma
# fila. Assim a memória livre ou os pids de um momento não mudam os cortes, e a reedição acha as mesmas partes no cache. A grade
# tem múltiplo de 8 trechos de ~10 s (163 s -> 16 trechos de ~10 s; 60 s -> 8): 8, 4, 2 ou 1 processo terminam juntos.
TRECHO_ALVO_S = 10.0
GRADE_TRECHOS = 8
TRECHO_MIN_S = 3.0
TRECHOS_MAX = 32


def n_trechos(dur_s: float, processos: int) -> int:
    """Função pura: em quantos trechos a linha do tempo é cortada (nunca menos que os processos)."""
    g = GRADE_TRECHOS * max(1, round(float(dur_s) / (GRADE_TRECHOS * TRECHO_ALVO_S)))
    g = min(g, TRECHOS_MAX, max(1, int(float(dur_s) // TRECHO_MIN_S)))
    return max(int(processos), g)


def partes_comp(dur_s: float | None = None) -> int:
    """Em quantos processos a composição roda. Sem duração e sem EDITOR_COMP_PARTES: 1 (o comportamento de sempre)."""
    return decidir_partes(dur_s)[0]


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
    for e in edl.get("efeitos") or []:                   # 17/12 (onda 11): o rastreio do efeito é do trecho inteiro dele
        k0 = max(fa, int(np.floor(float(e["de"]) * FPS)) - 1)
        k1 = min(fb, int(np.ceil(float(e["ate"]) * FPS)) + 1)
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


def _juntar_acervo(rs: list[dict]) -> dict:
    """16/12 (fechamento da 5b, achado do revisor): o relatório do acervo das partes junto, como o do filme inteiro. Antes a
    composição em partes (o caminho dos filmes longos) perdia os avisos «sem arquivo no servidor», «ilegível» e «não abriu»:
    o filme saía sem o item e sem aviso. A parte guardada traz o relatório de quando foi feita."""
    acs = [x["acervo"] for x in rs if isinstance(x.get("acervo"), dict)]
    qt = sum(int(a.get("quadros_textura") or 0) for a in acs)
    return {"avisos": list(dict.fromkeys(av for a in acs for av in a.get("avisos") or [])),
            "planos_lut": sum(int(a.get("planos_lut") or 0) for a in acs), "quadros_textura": qt,
            "ms_textura": round(sum(float(a.get("ms_textura") or 0) * int(a.get("quadros_textura") or 0) for a in acs) / max(1, qt), 2)}


def _juntar_pessoa(rs: list[dict]) -> dict:
    ps = [r["pessoa"] for r in rs]
    out = dict(ps[0])
    for c in ("quadros_mascara", "maos_quadros", "atras_quadros", "desfoque_quadros", "destaque_quadros", "pele_quadros", "cena_quadros"):
        out[c] = sum(p.get(c, 0) for p in ps)
    out["atras_oculto_max"] = max(p.get("atras_oculto_max", 0.0) for p in ps)
    out["atras_oculto_medio"] = (round(sum(p.get("atras_oculto_medio", 0.0) * p.get("atras_quadros", 0) for p in ps)
                                       / out["atras_quadros"], 3) if out["atras_quadros"] else 0.0)
    out["ms_mascara"] = round(sum(p.get("ms_mascara", 0.0) * p.get("quadros_mascara", 0) for p in ps)
                              / max(1, out["quadros_mascara"]), 1)
    out["janelas_atras"] = [j for p in ps for j in p.get("janelas_atras", [])]
    out["avisos"] = [a for p in ps for a in p.get("avisos", [])]   # 16/12
    vistos: set = set()
    out["cena_planos"] = [c for p in ps for c in p.get("cena_planos", []) if not (c["plano"] in vistos or vistos.add(c["plano"]))]
    return out



# ---------------------------------------------------------------- reuso de partes (02/12)
# Cada parte é um arquivo só de vídeo (o áudio entra inteiro na junção). A chave de uma parte é a impressão de TUDO que muda
# os pixels dela: o código que compõe (bytes de comp/fx/gl/maos/pessoa/comum e dos shaders, versões do OpenCV, do numpy e do
# ffmpeg), os parâmetros do encode (tamanho, fps, crf, threads do x264), o trecho [a, b), os planos que tocam [a-1, b] e um
# vizinho de cada lado (o dicionário do EDL e a identidade do clipe no cache: nome, tamanho e inode), o conteúdo dos PNG do
# kit (frente e trás) em cada quadro do trecho, os FX cuja janela encosta no trecho, o recortador de pessoa (assinatura do
# modelo) e EDITOR_MAOS_NA_FRENTE. Igual = o arquivo guardado É a parte (mesmo código, mesmas entradas, mesmo encode). O corte
# nunca cai dentro de FX, de janela do texto de trás ou de plano com máscara, então nada de fora do trecho entra nele.
# Antes da junção, todas as partes (novas e guardadas) têm de ter o mesmo SPS/PPS (extradata), perfil, nível, tamanho,
# fps e timebase, e o número de quadros certo; a guardada que destoa é recodificada.

VERSAO_PARTE = "pt1"
_IMPRESSAO: list = []


def _impressao_codigo() -> str:
    """Bytes do código que decide os pixels da composição + versões das bibliotecas (uma vez por processo)."""
    if _IMPRESSAO:
        return _IMPRESSAO[0]
    import hashlib
    h = hashlib.sha256()
    aqui = pathlib.Path(__file__).resolve().parent
    arqs = [aqui / n for n in ("comp.py", "fx.py", "gl.py", "maos.py", "comum.py", "efeitos.py")]
    # 16/12 (fechamento da 5b, achado do revisor): cor.py decide pixels da composição desde a 5b (cube_misturado: proteção da
    # pele, recuos, reamostragem); mudar a mistura do filtro precisa refazer as partes guardadas
    arqs.append(aqui.parent / "cor.py")
    arqs.append(pathlib.Path(PESSOA.__file__).resolve())
    sh = aqui / "shaders"
    if sh.is_dir():
        arqs += sorted(p for p in sh.rglob("*") if p.is_file())
    for p in arqs:
        try:
            h.update(str(p.relative_to(aqui.parent)).encode())
            h.update(p.read_bytes())
        except (OSError, ValueError):
            h.update(str(p).encode())
    try:
        ver = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=20, check=False).stdout.splitlines()[:1]
    except Exception:  # noqa: BLE001
        ver = ["?"]
    try:
        import cv2
        cvv = cv2.__version__
    except Exception:  # noqa: BLE001
        cvv = "?"
    h.update(repr((ver, cvv, np.__version__)).encode())
    _IMPRESSAO.append(h.hexdigest())
    return _IMPRESSAO[0]


def _id_arquivo(arq: str | None):
    """Identidade de um clipe do cache de planos: nome (= hash dos parâmetros), tamanho e inode (o clipe refeito é um arquivo
    novo, por os.replace). Não usa o mtime: o cache de planos toca o arquivo a cada uso."""
    if not arq:
        return None
    try:
        st = os.stat(arq)
    except OSError:
        return None
    return [os.path.basename(arq), st.st_size, st.st_ino]


def _digests_png(d: str | None, ks: range) -> list:
    """Impressão do conteúdo do PNG do kit em cada quadro de `ks` ("" = sem arquivo). Cada inode é lido uma vez (os quadros
    repetidos são links físicos), em 8 threads (a leitura e o blake2b soltam o GIL)."""
    import hashlib
    if not d:
        return [""] * len(ks)
    inos: dict = {}
    por_k: list = []
    for k in ks:
        p = os.path.join(d, f"quadro_{k:05d}.png")
        try:
            ino = os.stat(p).st_ino
        except FileNotFoundError:
            por_k.append(None)
            continue
        inos.setdefault(ino, p)
        por_k.append(ino)

    def dig(p):
        with open(p, "rb") as f:
            return hashlib.blake2b(f.read(), digest_size=16).hexdigest()
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="png-hash") as ex:
        res = dict(zip(inos.keys(), ex.map(dig, inos.values())))
    return [res[i] if i is not None else "" for i in por_k]


def chaves_partes(edl: dict, planos_res: dict, dir_overlay: str | None, dir_overlay_atras: str | None, trechos: list,
                  *, crf: int, threads: int, recortador=None) -> list[str | None]:
    """A chave de cada trecho (None = não guarda: recortador sem assinatura)."""
    import hashlib
    if recortador is not None and not callable(getattr(recortador, "assinatura", None)):
        return [None] * len(trechos)
    rec_id = recortador.assinatura() if recortador is not None else None
    fmt = edl.get("formato", {})
    W, H, FPS = int(fmt.get("w", 1080)), int(fmt.get("h", 1920)), float(fmt.get("fps", 30))
    planos = sorted(edl["planos"], key=lambda p: p["t0"])
    from motor.etapas.montagem.planos import id_cena
    pq = [(quadro(p["t0"], FPS), quadro(p["t1"], FPS)) for p in planos]
    efeitos = FX.efeitos_fecho(edl) + FX.preparar(list(edl.get("fx", []) or []), planos)
    fa, fb = trechos[0][0], trechos[-1][1]
    frente = _digests_png(dir_overlay, range(fa, fb))
    atras = _digests_png(dir_overlay_atras, range(fa, fb))
    base = [VERSAO_PARTE, _impressao_codigo(), [W, H, FPS], int(crf), int(threads), rec_id,
            os.environ.get("EDITOR_MAOS_NA_FRENTE", "0")]
    if edl.get("acervo"):                                    # 16/12 (onda 5b): trocar o filtro ou a textura refaz as partes
        base.append(edl["acervo"])
        base.append(impressao_acervo(edl))                   # 16/12 (fechamento): e o conteúdo dos arquivos, não só a chave
    if any(m.get("atras") for m in edl.get("motion") or []):   # 22/12: para onde o texto de trás vai na frente também muda os pixels
        base.append(["frente", bool((edl.get("origem") or {}).get("sem_atras")),
                     ((edl.get("origem") or {}).get("texto_rosto") or {}).get("reserva_frente")])
    out = []
    for a, b in trechos:
        idx = [i for i, (p0, p1) in enumerate(pq) if p0 < b + 1 and p1 > a - 1]
        if idx:
            idx = list(range(max(0, min(idx) - 1), min(len(planos), max(idx) + 2)))
        pl = [[i, planos[i], _id_arquivo(planos_res.get(planos[i]["id"], {}).get("arquivo")),
               _id_arquivo(planos_res.get(id_cena(planos[i]["id"]), {}).get("arquivo"))] for i in idx]
        t_a, t_b = (a - FOLGA_FX) / FPS, (b + FOLGA_FX) / FPS
        fx = [e for e in efeitos if FX.janela(e)[1] >= t_a and FX.janela(e)[0] <= t_b]
        ef = [[e, _id_arquivo(planos_res.get(EFE.id_janela(e["id"]), {}).get("arquivo"))] for e in (edl.get("efeitos") or [])
              if float(e["ate"]) >= t_a and float(e["de"]) <= t_b]
        h = hashlib.sha256(json.dumps([base, [a, b], pl, fx] + ([ef] if ef else []), sort_keys=True, ensure_ascii=False,
                                      default=str).encode())
        h.update("".join(frente[a - fa:b - fa]).encode())
        h.update(b"|")
        h.update("".join(atras[a - fa:b - fa]).encode())
        out.append(h.hexdigest()[:40])
    return out


def _assinatura_video(arq: str) -> dict | None:
    """O que a junção sem recodificar exige igual em todas as partes (e o nº de quadros, que confere a parte guardada)."""
    campos = ("stream=codec_name,profile,level,width,height,pix_fmt,r_frame_rate,time_base,color_space,color_primaries,"
              "color_transfer,color_range,extradata_hash,nb_frames")
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", campos, "-show_data_hash", "sha256",
                        "-of", "json", str(arq)], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        return None
    try:
        s = (json.loads(r.stdout).get("streams") or [None])[0]
    except ValueError:
        return None
    return s


def _guardar_parte(cache: pathlib.Path, chave: str, arq: str, rel: dict) -> None:
    """Link físico (mesmo volume; senão cópia) do arquivo da parte e o relatório dela ao lado, atômico."""
    import shutil
    try:
        cache.mkdir(parents=True, exist_ok=True)
        destino = cache / f"{chave}.mp4"
        tmp = cache / f".{chave}.{os.getpid()}.tmp"
        tmp.unlink(missing_ok=True)
        try:
            os.link(arq, tmp)
        except OSError:
            shutil.copyfile(arq, tmp)
        os.replace(tmp, destino)
        info = {k: v for k, v in rel.items() if k not in ("final",)}
        tj = cache / f".{chave}.{os.getpid()}.json.tmp"
        tj.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        os.replace(tj, cache / f"{chave}.json")
    except OSError:
        pass                                             # cache é só atalho: falhar em guardar nunca derruba a composição


def _parte_guardada(cache: pathlib.Path | None, chave: str | None, quadros: int, destino: str) -> dict | None:
    """A parte guardada com esta chave, posta em `destino` (link físico), ou None."""
    import shutil
    if cache is None or chave is None:
        return None
    arq, info = cache / f"{chave}.mp4", cache / f"{chave}.json"
    try:
        rel = json.loads(info.read_text(encoding="utf-8"))
        if int(rel.get("quadros") or -1) != int(quadros) or arq.stat().st_size <= 0:
            return None
        try:
            os.link(arq, destino)
        except OSError:
            shutil.copyfile(arq, destino)
        os.utime(arq)                                    # LRU por uso, como o cache de planos
        os.utime(info)
    except (OSError, ValueError):
        return None
    return {**rel, "final": destino, "s": 0.0, "reaproveitada": True}


def limpar_cache_partes(cache: pathlib.Path, limite_mb: int) -> int:
    """Apaga as partes mais antigas (por uso) até o cache caber no limite. Devolve bytes apagados."""
    if not cache.exists():
        return 0
    arqs = []
    for p in cache.glob("*.mp4"):
        try:
            arqs.append((p.stat().st_mtime, p.stat().st_size, p))
        except OSError:
            continue
    arqs.sort()
    total = sum(s for _, s, _ in arqs)
    apagado = 0
    for _, s, p in arqs:
        if total <= limite_mb * 1e6:
            break
        p.unlink(missing_ok=True)
        p.with_suffix(".json").unlink(missing_ok=True)
        total -= s
        apagado += s
    for t in cache.glob(".*.tmp"):                       # sobra de um processo morto no meio da gravação
        try:
            if time.time() - t.stat().st_mtime > 3600:
                t.unlink(missing_ok=True)
        except OSError:
            pass
    return apagado


def _compor_partes(edl: dict, planos_res: dict, dir_overlay: str | None, mix_wav: str | None, saida: pathlib.Path, n: int, *,
                   janela: tuple[float, float] | None = None, crf: int | None = None, threads: int = 3, nice: int = 5,
                   progresso=None, dir_overlay_atras: str | None = None, recortador=None,
                   cache_partes: pathlib.Path | None = None, preset: str | None = None) -> dict | None:
    """Composição em `n` processos. Devolve o mesmo relatório de `_compor` (mais `partes`), ou None quando não dá para
    dividir com segurança (o chamador compõe num processo só). Com `cache_partes`, a parte cuja chave já está guardada não é
    recodificada (ver `chaves_partes`)."""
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
    cortes = escolher_cortes(edl, planos_res, fa, fb, n_trechos((fb - fa) / FPS, n), mascara=rec is not None,
                             atras_presentes=ov_at.presentes if ov_at is not None else None)
    if not cortes:
        return None
    limites = [fa, *cortes, fb]
    trechos = list(zip(limites, limites[1:]))
    m = len(trechos)
    th = max(2, int(threads) // m + 1)                  # depende só dos trechos (entra na chave da parte)
    crf_ef = int(crf if crf is not None else (edl.get("master") or {}).get("crf", 17))
    pasta = saida.with_name(saida.stem + ".partes")
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True, exist_ok=True)
    arqs = [str(pasta / f"parte_{k}.mp4") for k in range(m)]
    kw = {"crf": crf, "threads": th, "nice": nice, "dir_overlay_atras": dir_overlay_atras}
    if preset and preset != "veryfast":                 # 09/12 (master 4K): outro preset não entra na chave da parte: sem cache
        kw["preset"] = preset
        cache_partes = None
    t0 = time.time()
    res: list = [None] * m
    chaves: list = [None] * m
    s_chaves = 0.0
    if cache_partes is not None:
        try:
            chaves = chaves_partes(edl, planos_res, dir_overlay, dir_overlay_atras, trechos, crf=crf_ef, threads=th, recortador=rec)
        except Exception:  # noqa: BLE001 - impressão que quebra: compõe tudo (só perde o atalho)
            chaves = [None] * m
        s_chaves = time.time() - t0
        for k in range(m):
            res[k] = _parte_guardada(pathlib.Path(cache_partes), chaves[k], trechos[k][1] - trechos[k][0], arqs[k])
    a_fazer = [k for k in range(m) if res[k] is None]
    refeitas: list[int] = []
    try:
        def compor_lote(ks: list[int]) -> None:
            if not ks:
                return
            ctx = mp.get_context("spawn")
            contador = ctx.Array("l", m, lock=False)
            for k in range(m):
                if k not in ks:
                    contador[k] = trechos[k][1] - trechos[k][0]
            try:
                with cf.ProcessPoolExecutor(max_workers=max(1, min(n, len(ks))), mp_context=ctx, initializer=_filho_de_comp,
                                            initargs=(contador,)) as ex:
                    fut = {ex.submit(_parte, k, edl, planos_res, dir_overlay, arqs[k], trechos[k], kw, rec_bytes): k for k in ks}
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
            for k in ks:                                 # no processo principal, uma por vez (como os planos que caem)
                if res[k] is None:
                    refeitas.append(k)
                    if rec is not None and hasattr(rec, "novo_plano"):
                        rec.novo_plano()
                    res[k] = compor(edl, planos_res, dir_overlay, None, pathlib.Path(arqs[k]), partes=1, quadros=trechos[k],
                                    so_video=True, recortador=recortador, **kw)
        compor_lote(a_fazer)
        # a junção copia o vídeo: SPS/PPS, perfil, nível, tamanho, fps e timebase iguais em todas as partes
        assin = [_assinatura_video(a) for a in arqs]
        def campos(x):
            return {k: v for k, v in (x or {}).items() if k != "nb_frames"}
        novas = [assin[k] for k in range(m) if not res[k].get("reaproveitada")]
        ref = campos(novas[0]) if novas else campos(assin[0])
        destoam = [k for k in range(m) if res[k].get("reaproveitada")
                   and (assin[k] is None or campos(assin[k]) != ref
                        or int((assin[k] or {}).get("nb_frames") or -1) != trechos[k][1] - trechos[k][0])]
        if destoam:
            for k in destoam:
                pathlib.Path(arqs[k]).unlink(missing_ok=True)
                res[k] = None
            compor_lote(destoam)
            a_fazer = sorted(set(a_fazer) | set(destoam))
        if cache_partes is not None:
            for k in a_fazer:
                if chaves[k] is not None and res[k] is not None:
                    _guardar_parte(pathlib.Path(cache_partes), chaves[k], arqs[k], res[k])
        t_comp = time.time() - t0
        lista = pasta / "lista.txt"
        lista.write_text("".join("file '" + a.replace("'", "'\\''") + "'\n" for a in arqs), encoding="utf-8")
        tmp = saida.with_name(saida.stem + ".tmp.mp4")
        cmd = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", str(lista)]
        if mix_wav:
            cmd += ["-ss", f"{fa / FPS:.4f}", "-i", mix_wav, "-map", "0:v", "-map", "1:a", *CODEC_AUDIO]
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
                        "rss_filho_pico_mb": x.get("rss_filho_pico_mb"), "refeita": k in refeitas,
                        "reaproveitada": bool(x.get("reaproveitada"))}
                       for k, ((a, b), x) in enumerate(zip(trechos, res))],
            "partes_reaproveitadas": sum(1 for x in res if x.get("reaproveitada")),
            "s_partes": round(t_comp, 1), "s_juncao": round(dt - t_comp, 1), "s_chaves": round(s_chaves, 2), "threads_parte": th,
            "processos": n, **({"acervo": _juntar_acervo(res)} if any(isinstance(x.get("acervo"), dict) for x in res) else {}),
            **({"efeitos": EFE.juntar_relatorios([x.get("efeitos") for x in res])} if any(x.get("efeitos") for x in res) else {})}
