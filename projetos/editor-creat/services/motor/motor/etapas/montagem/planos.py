"""PLANOS: cada plano do EDL vira um clipe 1080x1920 renderizado só a partir do trecho usado da fonte (4K nunca inteiro).

Reaproveita o pipeline aprovado de 17/11 (V2/py/planos.py + V1/py/shot.py), agora como biblioteca sem caminho fixo:
- reenquadre 9:16 por quadros-chave `enquadre` [[u, zoom, cx, cy]] (smoothstep), para fonte de qualquer tamanho/orientação;
- rampa de velocidade (`rampa` [[u, s_fonte]]) ou velocidade constante (`vel`);
- estabilização: o tremor de CADA plano é medido (LK afim global, `jit_antes`) e o plano que treme vai pelo ffmpeg vidstab em
  2 passos (detect shakiness=8 accuracy=15 -> transform smoothing=20, zoom ótimo dinâmico, bicúbico, + unsharp leve), com o
  tremor da saída MEDIDO de novo (`jit_depois`); sem libvidstab, com erro ou sem ganho, cai no método anterior (LK + caminho
  suave com correção limitada à margem e zoom extra automático até +16%). `estab_metodo` diz qual valeu; o método entra na
  chave do cache. Regra do dono: estabilizar o que treme, cortar o mínimo (estab auto|sim; 'nao' desliga);
- fonte HDR do iPhone (HLG / Dolby Vision 8.4), PQ ou BT.2020 vira Rec.709 com zscale+tonemap ANTES da cor (cor.filtro_para_709);
- cor por ambiente (tabela COR, LUT 1D + saturação), vinheta, nitidez leve;
- faixa de cor lida do arquivo (iPhone = yuvj420p faixa cheia; o V2 forçava 'tv' e esmagava pretos — achado do turbo);
- desfoque de telas (`desfocar`, caixas normalizadas da saída), `flash` e `tremor` de impacto ([u, dur, força]), `mblur`.
Idempotente: o clipe fica no cache por hash (parâmetros + assinatura da fonte), então corrigir uma versão refaz só o que mudou.

03/12 (bloco 5, export master sem recompressão): o clipe do cache é INTERMEDIÁRIO SEM PERDA (UT Video em RGB planar, .mkv,
bit a bit igual ao quadro que o render entregou) e o buffer do plano grande vai cru para um arquivo temporário em disco (não
mais JPEG). A única codificação com perda do vídeo é a do filme final (comp.py). Sem disco para o sem perda, cai no H.264
crf 14 de antes (.mp4) e o motivo vai ao relatório (`intermediario`).

03/12 (bloco 6, reframe 9:16 seguindo o rosto): plano `seguir: "rosto"` com fonte horizontal ganha uma trajetória da janela
(reframe.py: YuNet a 8 amostras/s, cortes de cena, zona morta, teto de velocidade, suavização). Com `trajeto` (calculado aqui ou
vindo do EDL), cx/cy de cada quadro vêm dele, por interpolação LINEAR; o zoom continua o do `enquadre`. A região de trabalho
cobre TODAS as posições da trajetória. Sem o YuNet: o enquadre fixo de antes, e a montagem avisa.
"""
from __future__ import annotations

import logging
import math
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import uuid

import numpy as np

from motor.etapas import cor as CR
from motor.etapas import rastro_fundo
from motor.etapas.montagem import luz_rosto as LR
from motor.etapas.montagem import reframe as RF
from motor.etapas.montagem.comum import (FPS_PADRAO, H_PADRAO, W_PADRAO, Fontes, _sem_recurso, filter_threads, hash_obj,
                                         interp_kf, meta, quadro)

log = logging.getLogger(__name__)

# p6 (27/11): buffer JPEG em 4:4:4 q95 (o 4:2:0 q96 dava 42 dB) e fim do cache de planos lidos pela metade (quadro congelado
# que era reaproveitado em todas as versões); o p5 inteiro sai do cache uma vez.
# p7 (15/12, releitura onda 3): guarda da estabilização (sem borda esticada/preta, sem ondular) e giro de pele medido no rosto
# mudam a imagem do plano estabilizado e do plano de pele fora da faixa: o cache p6 é refeito uma vez.
VERSAO = "p7"
# e8 (16/12, onda 7): a janela estabilizada fica no meio da janela do enquadre (a folga do zoom dos dois lados, nunca colada na
# beira da fonte) e o LK corrige também a respiração de escala. Entra na chave dos planos com estab "sim" (16 de 17 na v9).
ESTAB_VERSAO = "e8"
# e9 (22/12): o LK segue o FUNDO (não quem se mexe em cena), o caminho é o mais liso que cabe na margem (sem saltos do limite) e a
# saída de cada saída possível (LK, vidstab e a gravação sem estabilizar) é medida na régua da conferência: fica a melhor. Só no
# EDL do contrato novo (origem.estab_medida) ou no plano que o conserto mandou refazer (`estab_v` no próprio plano).
ESTAB_MEDIDA = "e9"

# ganho r,g,b; gama; contraste em S; saturação; ponto preto  (V2 calibrado em 17/11 + equivalentes dos looks do V1)
COR = {
    "neutro":   dict(g=(1.00, 1.00, 1.00), gama=1.00, con=0.08, sat=1.00, preto=0.006),
    "mesa":     dict(g=(1.03, 1.00, 0.97), gama=0.97, con=0.16, sat=1.10, preto=0.012),
    "note":     dict(g=(1.04, 1.00, 0.95), gama=0.98, con=0.14, sat=1.04, preto=0.010),
    "corredor": dict(g=(1.07, 1.00, 0.90), gama=0.96, con=0.16, sat=1.02, preto=0.012),
    "salao":    dict(g=(0.95, 1.00, 1.06), gama=0.98, con=0.14, sat=0.86, preto=0.014),
    "evento":   dict(g=(0.99, 1.00, 1.01), gama=0.97, con=0.14, sat=0.98, preto=0.012),
    "rosa":     dict(g=(0.93, 1.02, 1.00), gama=0.95, con=0.12, sat=0.84, preto=0.012),
    "sala":     dict(g=(0.95, 1.00, 1.09), gama=0.90, con=0.16, sat=0.96, preto=0.010),
    "claro":    dict(g=(1.00, 1.00, 1.00), gama=0.98, con=0.12, sat=1.06, preto=0.010),
    "laranja":  dict(g=(0.94, 1.00, 1.07), gama=0.98, con=0.12, sat=0.86, preto=0.012),
    "palco":    dict(g=(0.98, 1.00, 1.02), gama=0.98, con=0.12, sat=1.04, preto=0.012),
    "frio":     dict(g=(0.93, 1.00, 1.08), gama=1.06, con=0.20, sat=0.55, preto=0.030),
}
COR["cru"] = COR["neutro"]


def _cv2():
    import cv2
    cv2.setNumThreads(int(os.environ.get("EDITOR_THREADS", "2") or 2))
    return cv2


# ---------------------------------------------------------------- leitura
def _cauda(f, n: int = 2000) -> bytes:
    f.seek(0, 2)
    f.seek(max(0, f.tell() - n))
    return f.read()


def ler(arq, m, n0: int, n: int, vf: str, w: int, h: int, ch: int, *, rapido: bool = False, nice: int = 5):
    """Decodifica n quadros a partir do quadro-fonte n0 (busca rápida -ss antes do -i).

    27/11 (estabilidade): o stderr vai para um arquivo temporário (PIPE sem leitor travaria o ffmpeg num .MOV corrompido) e a
    leitura curta olha o código de saída. Falta de thread/memória antes do 1o quadro tenta de novo, como o ler_audio; leitor
    que morre no meio (OOM, EAGAIN, sinal) vira erro em vez de quadro congelado calado. Curta com código 0 = fim do arquivo."""
    T = max(0.0, m.start + (n0 - 0.4) / m.fps)
    cmd = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2",
                                                         "-filter_threads", filter_threads()]
    if rapido:
        cmd += ["-skip_loop_filter", "all"]
    cmd += ["-ss", f"{T:.4f}", "-i", str(arq), "-frames:v", str(n), "-fps_mode", "passthrough", "-vf", vf,
            "-pix_fmt", "bgr24" if ch == 3 else "gray", "-f", "rawvideo", "-"]
    sz = w * h * ch
    entregues = 0
    for tentativa in range(4):
        err_f = tempfile.TemporaryFile()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err_f, bufsize=w * h * ch * 2)
        rc, err = 0, b""
        try:
            for _ in range(n):
                b = p.stdout.read(sz)
                if len(b) < sz:
                    break
                entregues += 1
                yield np.frombuffer(b, np.uint8).reshape((h, w, ch) if ch == 3 else (h, w))
            else:
                return
            try:
                rc = p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                rc = None
            err = _cauda(err_f)
        finally:
            p.stdout.close()
            if p.poll() is None:
                p.kill()
            p.wait()
            err_f.close()
        if rc == 0:
            return
        if entregues == 0 and _sem_recurso(err) and tentativa < 3:
            time.sleep(0.5 * (2 ** tentativa))
            continue
        raise RuntimeError(f"leitura truncada de {arq}: {entregues}/{n} quadros, ffmpeg saiu com {rc}: {err[-300:]!r}")


def jpeg_buffer(cv2) -> list:
    """Parâmetros do JPEG do buffer de plano grande. 27/11: 4:4:4 q95 (47 dB medidos) no lugar do 4:2:0 q96 (42 dB, abaixo do
    alvo de 45): o croma não é mais cortado antes do warp e da cor."""
    fator = getattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR", None)
    if fator is None:
        return [cv2.IMWRITE_JPEG_QUALITY, 95]
    return [cv2.IMWRITE_JPEG_QUALITY, 95, fator, getattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR_444", 0x111111)]


def base_clipe(saida) -> str:
    """Caminho do clipe sem a extensão (.mp4 do H.264 antigo ou .mkv do sem perda): base dos arquivos ao lado dele."""
    s = str(saida)
    return s[:-4] if s.endswith((".mp4", ".mkv")) else s


def marca_truncado(saida: str) -> pathlib.Path:
    """Ao lado do clipe: a fonte acabou antes do fim do plano sem ser o fim real do arquivo. O clipe serve a ESTA montagem,
    mas não vale como cache (a próxima versão lê de novo)."""
    return pathlib.Path(base_clipe(saida) + ".truncado")


# ---------------------------------------------------------------- intermediário (bloco 5)
# Sem perda: UT Video em gbrp (RGB planar, intra). Medido em 03/12 com iPhone 4K HEVC -> 1080x1920, 150 quadros: bit a bit
# igual ao bgr24 entregue (md5), 1,3 MB/quadro (~2,3 GB por minuto), 14 ms/quadro para gravar e 13 para ler (2 threads).
# FFV1 RGB dava 0,83 MB/quadro, mas 50 ms para gravar e 30 a 85 para ler (a composição lê todo quadro de novo): perdeu.
# H.264 crf 14 (o de antes, só como queda): 0,06 MB/quadro, com perda, e o filme passava por DUAS codificações.
SEM_PERDA, H264 = "sem_perda", "h264"
INTERMEDIARIOS = {
    SEM_PERDA: {"ext": ".mkv", "codec": "utvideo", "args": ["-pix_fmt", "gbrp", "-c:v", "utvideo", "-pred", "median", "-threads", "2",
                                                              "-f", "matroska"]},
    H264: {"ext": ".mp4", "codec": "h264", "args": ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264",
                                                     "-preset", "veryfast", "-crf", "14", "-g", None, "-threads", "2", "-colorspace",
                                                     "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                                                     "-f", "mp4"]},
}
# bytes por quadro do sem perda, sobre o bgr24 cru. Revisão 03/12 (fechada em 09/12): o 0,5 era otimista; medido 0,21 no
# testsrc e 0,57 a 0,69 em material granulado depois da nitidez. 0,7 cobre o pior medido.
FATOR_SEM_PERDA = 0.7
# o mesmo para a queda H.264 crf 14 (0,06 MB por quadro 1080x1920 medidos = 0,01 do cru; o dobro de folga)
FATOR_H264 = 0.02
SEM_ESPACO = "No space left on device"


def args_intermediario(modo: str, fps: float) -> list:
    return [str(int(fps)) if a is None else a for a in INTERMEDIARIOS[modo]["args"]]


def mb_intermediario(quadros: int, fmt: dict, modo: str = SEM_PERDA) -> float:
    """MB que o intermediário de `quadros` quadros ocupa no disco do cache (estimativa alta de propósito)."""
    W, H = int(fmt.get("w", W_PADRAO)), int(fmt.get("h", H_PADRAO))
    return quadros * W * H * 3 * (FATOR_SEM_PERDA if modo == SEM_PERDA else FATOR_H264) / 1e6


def sem_espaco(e: BaseException | None = None, err: str | bytes = "") -> bool:
    """ENOSPC: OSError errno 28, ou o ffmpeg dizendo "No space left on device" (no stderr ou na mensagem do erro)."""
    import errno as _errno
    if isinstance(e, OSError) and e.errno == _errno.ENOSPC:
        return True
    if isinstance(err, bytes):
        err = err.decode(errors="replace")
    t = f"{err} {e if e is not None else ''}".lower()
    return SEM_ESPACO.lower() in t or "errno 28" in t or "enospc" in t


def destino_h264(saida) -> str:
    """O clipe da queda H.264 ao lado do sem perda (mesma chave, .mp4): é o que `_destino` acha no modo H.264."""
    return base_clipe(saida) + INTERMEDIARIOS[H264]["ext"]


def modo_intermediario(clipe) -> str:
    return SEM_PERDA if str(clipe).endswith(INTERMEDIARIOS[SEM_PERDA]["ext"]) else H264


def reserva_disco_mb() -> float:
    """O que fica livre no disco depois do intermediário e do buffer: o resto da montagem (partes, filme, mix) cabe aí."""
    try:
        return max(0.0, float(os.environ.get("EDITOR_RESERVA_DISCO_MB", "1024")))
    except ValueError:
        return 1024.0


def livre_mb(pasta) -> float | None:
    pasta = pathlib.Path(pasta)
    while not pasta.exists() and pasta != pasta.parent:
        pasta = pasta.parent
    try:
        return shutil.disk_usage(pasta).free / 1e6
    except OSError:
        return None


def escolher_intermediario(quadros: int, fmt: dict, cache: pathlib.Path) -> dict:
    """Sem perda por padrão. EDITOR_INTERMEDIARIO=h264 força o de antes. Cai no H.264 (e diz por quê) quando o disco do cache
    não comporta os quadros que faltam renderizar + a reserva: nunca enche o volume no meio da montagem."""
    pedido = (os.environ.get("EDITOR_INTERMEDIARIO") or SEM_PERDA).strip().lower()
    if pedido in ("h264", "x264", "libx264"):
        return {"modo": H264, "codec": "h264", "motivo": "EDITOR_INTERMEDIARIO=h264 (forçado)"}
    precisa = mb_intermediario(quadros, fmt, SEM_PERDA)
    livre = livre_mb(cache)
    r = {"modo": SEM_PERDA, "codec": INTERMEDIARIOS[SEM_PERDA]["codec"], "precisa_mb": round(precisa), "livre_mb": None if livre is None else round(livre)}
    if livre is not None and livre - precisa < reserva_disco_mb():
        return {**r, "modo": H264, "codec": "h264",
                "motivo": f"disco do cache sem espaço para o intermediário sem perda ({round(precisa)} MB + reserva "
                          f"{round(reserva_disco_mb())} MB; livre {round(livre)} MB): planos em H.264 crf 14, duas codificações"}
    return r


def pasta_cache(dados) -> pathlib.Path:
    """Onde fica o cache de planos. EDITOR_CACHE_PLANOS_DIR (no Railway: disco efêmero do contêiner, 100 GB no Hobby, que
    zera a cada deploy) ou, sem ela, <dados>/cache/planos (o volume de 5 GB). O intermediário sem perda ocupa ~2,3 GB por
    minuto de filme: no volume, o teto de 15% expulsa quase tudo depois de cada montagem."""
    d = os.environ.get("EDITOR_CACHE_PLANOS_DIR")
    return pathlib.Path(d) if d else pathlib.Path(dados) / "cache" / "planos"


# ---------------------------------------------------------------- buffer do plano (bloco 5)
def pasta_buffer() -> str:
    return os.environ.get("EDITOR_BUFFER_DIR") or tempfile.gettempdir()


# Quantos planos rodam ao mesmo tempo neste pool (o initializer do pool grava no filho; na série fica 1). Revisão 03/12: com
# EDITOR_PLANOS_WORKERS > 1 cada filho olhava o MESMO espaço livre e todos podiam escrever o buffer juntos: cada um agora
# conta só com a sua parte do que sobra acima da reserva.
_PARALELOS = 1
# Revisão 03/12 (item 4, fechado em 09/12): buffer e intermediário dividem o disco com orçamentos separados. Cada tarefa leva
# o que os intermediários desta montagem ainda vão gravar a partir dela (ela incluída); `_trabalho` grava aqui, no processo
# do plano. O buffer em disco desconta isso quando cai no mesmo disco do cache, e o plano sem perda que já não cabe vai
# direto para o H.264.
_RESTO: dict = {"mb": 0.0, "cache": None}


def _dispositivo(pasta) -> int | None:
    p = pathlib.Path(pasta)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return os.stat(p).st_dev
    except OSError:
        return None


def resto_no_disco(pasta) -> float:
    """MB que os intermediários ainda vão gravar no disco de `pasta` (0 se o cache está em outro disco)."""
    mb, cache = float(_RESTO.get("mb") or 0.0), _RESTO.get("cache")
    if mb <= 0 or not cache:
        return 0.0
    a, b = _dispositivo(pasta), _dispositivo(cache)
    return mb if a is None or b is None or a == b else 0.0


def nao_cabe_sem_perda(saida, resto_mb: float) -> str | None:
    """Antes de começar o plano: o livre do disco do cache ainda comporta o que falta gravar (este plano e os seguintes) mais
    a reserva? Não: o motivo da queda para o H.264 (só deste plano em diante; o que já foi gravado fica sem perda)."""
    if not resto_mb:
        return None
    livre = livre_mb(pathlib.Path(saida).parent)
    if livre is None or livre - resto_mb >= reserva_disco_mb():
        return None
    return (f"disco do cache sem espaço para o resto dos planos sem perda ({round(resto_mb)} MB ainda por gravar + reserva "
            f"{round(reserva_disco_mb())} MB; livre {round(livre)} MB): plano em H.264 crf 14")


class Buffer:
    """Quadros decodificados do plano até a correção ficar pronta. `cru`: na RAM. `disco`: crus num arquivo temporário já
    apagado do diretório (some sozinho se o processo morrer), lidos por pread: sem perda e sem RAM. `jpeg` (só quando não há
    disco): JPEG 4:4:4 q95, o buffer de antes (47 dB), registrado no relatório."""

    def __init__(self, modo: str, forma: tuple | None = None, pasta: str | None = None):
        self.modo, self.forma, self.pasta = modo, forma, pasta
        self._d: dict = {}
        self._f = None
        self._fim = 0
        self._jpg = None
        if modo == "disco":
            self._f = tempfile.TemporaryFile(prefix="plano_buf_", dir=pasta)
        elif modo == "jpeg":
            self._jpg = jpeg_buffer(_cv2())

    @classmethod
    def escolher(cls, quadros: int, w: int, h: int) -> "Buffer":
        bytes_ = quadros * w * h * 3
        if bytes_ <= float(os.environ.get("EDITOR_PLANO_RAM_MB", "1500")) * 1e6:
            return cls("cru")
        pasta = pasta_buffer()
        livre = livre_mb(pasta)
        resto = resto_no_disco(pasta)                    # 09/12: o que os intermediários ainda vão gravar no mesmo disco
        # 2x: o vidstab escreve um buffer novo enquanto lê o antigo; dividido pelos planos que rodam juntos (revisão 03/12)
        if livre is None or (livre - reserva_disco_mb() - resto) / max(1, _PARALELOS) >= 2 * bytes_ / 1e6:
            try:
                return cls("disco", (h, w, 3), pasta)
            except OSError:
                pass
        b = cls("jpeg")
        b.motivo = (f"sem disco para o buffer sem perda em {pasta} ({round(2 * bytes_ / 1e6)} MB; livre {livre and round(livre)} MB"
                    + (f", {round(resto)} MB ainda por gravar nos planos" if resto else "")
                    + (f" para {_PARALELOS} planos ao mesmo tempo" if _PARALELOS > 1 else "") + ")")
        return b

    def novo(self) -> "Buffer":
        b = Buffer(self.modo, self.forma, self.pasta)
        if hasattr(self, "motivo"):
            b.motivo = self.motivo
        return b

    def __setitem__(self, n, fr) -> None:
        if self.modo == "cru":
            self._d[n] = fr.copy()
        elif self.modo == "jpeg":
            self._d[n] = _cv2().imencode(".jpg", fr, self._jpg)[1]
        else:
            b = np.ascontiguousarray(fr, np.uint8).tobytes()
            novo = n not in self._d
            pos = self._fim if novo else self._d[n]
            try:
                os.pwrite(self._f.fileno(), b, pos)
            except OSError as e:                         # disco acabou no meio do plano (ENOSPC): vira JPEG e segue
                self._para_jpeg(f"o disco do buffer encheu no meio do plano ({e.strerror or e})")
                self[n] = fr
                return
            if novo:
                self._d[n] = pos
                self._fim += len(b)

    def _para_jpeg(self, motivo: str) -> None:
        """Revisão 03/12: queda no meio do plano. O que já estava no disco passa a JPEG q95 (o buffer de antes), o arquivo
        fecha e libera o espaço, e o motivo vai ao relatório (`aviso_buffer`), como na escolha sem disco."""
        cv2 = _cv2()
        jpg = jpeg_buffer(cv2)
        sz = int(np.prod(self.forma))
        conv = {}
        for k, pos in self._d.items():
            fr = np.frombuffer(os.pread(self._f.fileno(), sz, pos), np.uint8).reshape(self.forma)
            conv[k] = cv2.imencode(".jpg", fr, jpg)[1]
        self._f.close()
        self._f, self._d, self._fim = None, conv, 0
        self.modo, self._jpg, self.motivo = "jpeg", jpg, motivo

    def __getitem__(self, n):
        x = self._d[n]
        if self.modo == "cru":
            return x
        if self.modo == "jpeg":
            return _cv2().imdecode(x, _cv2().IMREAD_COLOR)
        sz = int(np.prod(self.forma))
        return np.frombuffer(os.pread(self._f.fileno(), sz, x), np.uint8).reshape(self.forma)

    def __contains__(self, n) -> bool:
        return n in self._d

    def __len__(self) -> int:
        return len(self._d)

    def __iter__(self):
        return iter(sorted(self._d))

    def fechar(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = None
        self._d = {}


def entrada_vf(m) -> str:
    return f"in_color_matrix=bt709:in_range={m.faixa}"


# ---------------------------------------------------------------- limpeza de imagem no escuro (09/12)
# Gravação escura ou noturna do celular (ISO alto) chega com ruído de sensor: chuvisco na luma e manchas coloridas no croma,
# que a nitidez e o contraste da cor por ambiente ainda realçam. O plano cuja luz média (a mesma régua da análise:
# cinza médio 0..1, `sinais.cenas[].luz`; abaixo de 0,28 a análise já chama de "escuro") fica abaixo do limiar ganha
# atadenoise (média temporal que respeita borda) + hqdn3d, com força proporcional ao escuro. A luma espacial fica baixa
# (no máximo 3, abaixo do 4 padrão do hqdn3d) para não lavar a textura da pele; quem trabalha mais é o croma e o temporal.
# O filtro entra logo depois do crop, ANTES da escala que converte a cor (bt709, faixa certa): no formato da fonte.
ALGO_LIMPEZA = "lz1"
LIMIAR_ESCURO = 0.28
LUZ_FORCA_MAXIMA = 0.06              # daqui para baixo, força 1
FORCA_MINIMA = 0.2                   # logo abaixo do limiar a limpeza já é perceptível, nunca um filtro que não faz nada
_LUZ_MEDIDA: dict = {}               # (arquivo, tamanho, mtime, a, b) -> luz: o signalstats roda uma vez por processo


def intervalo_fonte(p: dict) -> tuple[float, float]:
    """Trecho da fonte (s, tempo do EDL, sem offset) que o plano usa."""
    if p.get("rampa"):
        vals = [float(k[1]) for k in p["rampa"]]
        return min(vals), max(vals)
    s0 = float(p.get("s0", 0.0))
    return s0, s0 + max(0.0, float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)


def luz_da_analise(analise: dict | None, a: float, b: float) -> float | None:
    """Média da `luz` das cenas da análise que cruzam [a, b], pesada pela sobreposição. None sem cena medida no trecho."""
    cenas = ((analise or {}).get("sinais") or {}).get("cenas") or []
    soma = peso = 0.0
    for c in cenas:
        if not isinstance(c, dict) or not isinstance(c.get("luz"), (int, float)):
            continue
        ov = min(b, float(c.get("t1", 0))) - max(a, float(c.get("t0", 0)))
        if b - a < 1e-6 and float(c.get("t0", 0)) <= a <= float(c.get("t1", 0)):
            ov = 1.0
        if ov > 0:
            soma += float(c["luz"]) * ov
            peso += ov
    return round(soma / peso, 4) if peso > 0 else None


def _analise_da_fonte(fontes: Fontes, fid: str) -> dict | None:
    """analise.json ao lado do áudio derivado (o mesmo lugar que cortes.palavras usa) ou ao lado do vídeo."""
    import json
    vistos = []
    for f in (lambda: fontes.audio(fid), lambda: fontes.video(fid)):
        try:
            arq = pathlib.Path(f()).parent / "analise.json"
        except Exception:  # noqa: BLE001 - fonte sem áudio derivado ou sem vídeo: tenta o outro lado
            continue
        if arq in vistos or not arq.exists():
            continue
        vistos.append(arq)
        try:
            return json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def luz_medida(arq: str, a: float, b: float, *, amostras: int = 6, nice: int = 5) -> float | None:
    """Plano sem análise (clipe pronto, fixture): mede a luma média com o signalstats do ffmpeg em até `amostras` quadros do
    trecho, em 320 px, e normaliza para a régua da análise (faixa tv: (Y-16)/219; cheia: Y/255). None se não deu."""
    try:
        st = os.stat(arq)
    except OSError:
        return None
    k = (str(arq), st.st_size, int(st.st_mtime), round(a, 3), round(b, 3))
    if k in _LUZ_MEDIDA:
        return _LUZ_MEDIDA[k]
    try:
        m = meta(arq)
    except Exception:  # noqa: BLE001
        return None
    dur = max(0.04, b - a)
    taxa = max(0.5, amostras / dur)
    cmd = (["nice", "-n", str(nice)] if nice else []) + [
        "ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, m.start + a):.3f}", "-t", f"{dur:.3f}", "-i", str(arq),
        "-vf", f"fps={taxa:.4f},scale=320:-2,format=yuv420p,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-",
        "-frames:v", str(amostras), "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    ys = [float(x.split("=", 1)[1]) for x in r.stdout.splitlines() if "signalstats.YAVG=" in x]
    if not ys:
        return None
    y = sum(ys) / len(ys)
    luz = (y - 16.0) / 219.0 if m.faixa == "tv" else y / 255.0
    _LUZ_MEDIDA[k] = round(min(1.0, max(0.0, luz)), 4)
    return _LUZ_MEDIDA[k]


def forca_limpeza(luz: float | None) -> float:
    """0 (nada) na luz >= limiar ou sem medida; abaixo, cresce linear até 1 em LUZ_FORCA_MAXIMA."""
    if luz is None or luz >= LIMIAR_ESCURO:
        return 0.0
    f = (LIMIAR_ESCURO - float(luz)) / (LIMIAR_ESCURO - LUZ_FORCA_MAXIMA)
    return round(min(1.0, max(FORCA_MINIMA, f)), 2)


def filtro_limpeza(forca: float) -> str:
    """atadenoise (temporal, só mistura o que é parecido: borda e pele ficam) + hqdn3d moderado. Limiares do atadenoise
    são relativos (servem a 8 e 10 bits)."""
    f = min(1.0, max(0.0, float(forca)))
    la, lb = 0.015 + 0.025 * f, 0.030 + 0.050 * f         # luma (ruído de ISO alto passa de 0,02: o padrão nem tocaria nele)
    ca, cb = 0.020 + 0.030 * f, 0.040 + 0.060 * f         # croma (o ruído colorido do escuro)
    ls, cs = 1.0 + 2.0 * f, 2.0 + 3.0 * f                 # hqdn3d espacial: luma 1..3 (pele com textura), croma 2..5
    lt, ct = 4.0 + 4.0 * f, 6.0 + 6.0 * f                 # hqdn3d temporal (adaptativo: recua onde a imagem anda)
    return (f"atadenoise=0a={la:.3f}:0b={lb:.3f}:1a={ca:.3f}:1b={cb:.3f}:2a={ca:.3f}:2b={cb:.3f}:s=7,"
            f"hqdn3d={ls:.2f}:{cs:.2f}:{lt:.2f}:{ct:.2f}")


def limpeza_do_plano(p: dict, fontes: Fontes, *, nice: int = 5) -> dict | None:
    """{algo, luz, forca, fonte: analise|signalstats} para o plano escuro; None para o claro ou sem medida."""
    a, b = intervalo_fonte(p)
    off = fontes.offset(p["fonte"]) if hasattr(fontes, "offset") else 0.0
    luz, de = luz_da_analise(_analise_da_fonte(fontes, p["fonte"]), a + off, b + off), "analise"
    if luz is None:
        try:
            luz, de = luz_medida(str(fontes.video(p["fonte"])), a + off, b + off, nice=nice), "signalstats"
        except Exception:  # noqa: BLE001 - sem medida não há limpeza (nunca derruba o plano)
            luz = None
    f = forca_limpeza(luz)
    if f <= 0:
        return None
    return {"algo": ALGO_LIMPEZA, "luz": luz, "forca": f, "fonte": de}


def registrar_limpeza(edl: dict, fontes: Fontes, *, nice: int = 5) -> dict:
    """Decide UMA vez por EDL quais planos recebem limpeza e grava em `edl.origem.limpeza_imagem` (o EDL guardado diz o que
    foi limpo; o master 4K e uma remontagem leem a mesma decisão). Idempotente: com o registro do mesmo algoritmo, nada muda."""
    o = edl.setdefault("origem", {})
    ant = o.get("limpeza_imagem")
    ids = sorted(p["id"] for p in edl.get("planos") or [])
    if isinstance(ant, dict) and ant.get("algo") == ALGO_LIMPEZA and ant.get("ids") == ids:
        return ant
    planos: dict = {}
    for p in edl.get("planos") or []:
        for q in (p, plano_de_fundo(p)):
            if q is None:
                continue
            try:
                lz = limpeza_do_plano(q, fontes, nice=nice)
            except Exception:  # noqa: BLE001
                lz = None
            if lz:
                planos[q["id"]] = {k: lz[k] for k in ("luz", "forca", "fonte")}
    o["limpeza_imagem"] = {"algo": ALGO_LIMPEZA, "limiar": LIMIAR_ESCURO, "ids": ids, "planos": planos}
    return o["limpeza_imagem"]


def _limpeza_registrada(edl: dict, pid: str):
    """(registrado?, limpeza do plano ou None) a partir de edl.origem.limpeza_imagem."""
    r = (edl.get("origem") or {}).get("limpeza_imagem")
    if not isinstance(r, dict) or r.get("algo") != ALGO_LIMPEZA:
        return False, None
    lz = (r.get("planos") or {}).get(pid)
    return True, ({"algo": ALGO_LIMPEZA, **lz} if isinstance(lz, dict) and lz.get("forca") else None)


# ---------------------------------------------------------------- master 4K (09/12): fonte menor que a saída sobe em lanczos
def fator_decodificacao(W: int, bw: float, zmax: float, mult_max: float, subir: bool) -> float:
    """Escala da região de trabalho na decodificação. Sem `subir` (o filme 1080 de sempre): nunca amplia (<= 1); o warp
    final amplia o que faltar. Com `subir` (master 4K): a fonte menor que a janela de saída sobe já na decodificação, pelo
    lanczos do ffmpeg (até 4x), e o warp trabalha em ~1:1."""
    f = W / (bw / (zmax * mult_max))
    return min(4.0, f) if subir else min(1.0, f)


# ---------------------------------------------------------------- estabilização
def _sm(x: np.ndarray, sig: float) -> np.ndarray:
    n = len(x)
    if n < 3:
        return x.copy()
    r = int(3 * sig) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2)
    k /= k.sum()
    mm = min(n - 1, max(2, int(sig)))
    a = (x[mm] - x[0]) / mm
    b = (x[-1] - x[-1 - mm]) / mm
    return np.convolve(np.concatenate([x[0] + a * np.arange(-r, 0), x, x[-1] + b * np.arange(1, r + 1)]), k, "valid")


def correcao(c: np.ndarray, sig: float, mx: float, my: float, mrot: float = 0.010) -> np.ndarray:
    """d = caminho suave - real, limitado à margem (V2 suaviza, com borda por extrapolação linear do V1)."""
    lim = np.array([mx, my, mrot])
    tgt = np.stack([_sm(c[:, j], sig) for j in range(3)], 1)
    for _ in range(5):
        tgt = np.stack([_sm(c[:, j] + np.clip(tgt[:, j] - c[:, j], -lim[j], lim[j]), sig) for j in range(3)], 1)
    return np.clip(tgt - c, -lim, lim)


# 15/12 (releitura, onda 3: a regra do dono "estabiliza sempre, sem ondular nem borda preta" ganha conserto na montagem). Antes,
# o plano saía como saísse: o LK com giro amostrava fora da região lida (BORDER_REPLICATE: borda esticada, A LINHA v19 P26 aos
# 56,6 s, conferida no quadro) e o vidstab com zoom adaptativo podia "respirar". Agora a montagem confere a própria saída:
# - LK: tremor que sobra acima de ONDA_GUARDA_PX tenta suavização mais forte (SIG_FORTE) com o recorte mínimo que cabe; quadro
#   que amostraria fora da região (transbordo > TRANSBORDO_MAX_PX) faz o plano ir SÓ por translação (sem giro: a janela fica
#   dentro da fonte por construção, nunca há borda);
# - vidstab: sai com borda PRETA (crop=black) para ela ser medida sem ambiguidade; preto novo dentro da área das janelas (que a
#   fonte não tinha) ou respiração de escala acima de ESCALA_GUARDA_PX refaz com zoom fixo (optzoom=1) e, se ainda falhar, vai
#   pelo LK com a guarda acima. Nenhum quadro com preenchimento chega ao filme (no fechamento da onda, a faixa fina e a cunha de
#   canto, que a fração de área deixava passar, também recusam: FAIXA_LINHA_MIN e CANTO_PX).
SIG_PADRAO = 12.0          # suavização do LK (quadros), a de sempre
SIG_FORTE = 24.0           # suavização mais forte quando o tremor que sobra ainda ondula
ONDA_GUARDA_PX = 2.0       # tremor residual (px numa saída de 1080) acima disso = ondulando (a régua da conferência estab_borda)
ESCALA_GUARDA_PX = 3.0     # respiração de escala (px na borda) acima disso = o zoom adaptativo pulsou (régua da conferência)
TRANSBORDO_MAX_PX = 0.5    # px (da região lida) que um canto do quadro pode cair fora antes de virar borda esticada
PRETO_VIDSTAB = 3          # canal máximo do preenchimento preto do vidstab (crop=black) depois da ida e volta de cor
PRETO_FRACAO_MAX = 0.002   # fração da área das janelas que pode ficar preta-nova num quadro antes de o vidstab ser recusado
# 15/12 (fechamento da onda 3): a fração de área sozinha deixava passar a borda preta FINA, que é a que aparece: uma faixa de 2 px
# na lateral de uma fonte vertical 1080x1920 dá 0,185% (abaixo de 0,2%) e uma cunha de giro de 40 px no canto, 0,04%. O
# preenchimento do vidstab sempre entra pela beira: agora a beira é medida em resolução cheia (`faixa_preta`) e QUALQUER faixa ou
# cunha visível recusa o vidstab (refaz com zoom fixo ou vai pelo LK). A fração de área fica para o preto grande no miolo.
FAIXA_LINHA_MIN = 0.3      # linha da beira (coluna ou fileira) com 30% ou mais de preto novo = faixa preta
CANTO_PX = 6               # preto novo contínuo a partir de um canto, ao longo da beira, com 6 px ou mais = cunha de giro visível


def transbordo_px(A: np.ndarray, b: np.ndarray, ww: int, wh: int, W: int, H: int) -> float:
    """Quanto (px da região lida, ww x wh) o quadro de saída W x H amostra FORA da região: o maior excesso entre os 4 cantos
    mapeados pela afim inversa (o warpAffine com WARP_INVERSE_MAP leva o pixel de saída (x, y) a A @ (x, y) + b). 0 = dentro.
    É o que vira borda esticada (BORDER_REPLICATE) no filme."""
    cantos = np.array([[0.0, 0.0], [W - 1.0, 0.0], [0.0, H - 1.0], [W - 1.0, H - 1.0]])
    m = cantos @ np.asarray(A, np.float64).T + np.asarray(b, np.float64)
    fora = np.maximum.reduce([-m[:, 0], m[:, 0] - (ww - 1), -m[:, 1], m[:, 1] - (wh - 1), np.zeros(4)])
    return float(fora.max())


def respiracao_px(zs: list, meia_altura_px: float) -> float:
    """Respiração de escala de um plano estabilizado (px na borda): a variação do zoom medido entre a fonte e a saída nas
    amostras. Zoom fixo dá 0; o zoom adaptativo do vidstab que sobe e desce dá a pulsação que a conferência chama de ondular."""
    zs = [float(z) for z in zs if z]
    if len(zs) < 3:
        return 0.0
    return round((max(zs) - min(zs)) * meia_altura_px, 2)


def guarda_lk(c: np.ndarray, sel: np.ndarray, bw: float, bh: float, zmin: float, mults: tuple, W: int, transbordo) -> dict:
    """15/12: escolhe a correção do LK com a guarda da regra do dono. `c` = caminho acumulado (x, y, giro) na escala da fonte,
    `sel` = os quadros usados, `transbordo(d, mult)` = maior transbordo (px) dos quadros com essa correção.
    Ordem: suavização padrão no MENOR zoom em que a correção cabe na margem; se o tremor que sobra passa de ONDA_GUARDA_PX, a
    suavização mais forte (no menor zoom em que ELA cabe); se algum quadro amostra fora da região, a mesma correção sem giro
    (só translação; 15/12, fechamento: antes disso o próximo zoom com o giro e o giro em parte). Devolve {"d", "mult", "jit", "sig",
    "translacao", "giro" (fração do giro corrigida), "transbordo_px", "notas"}; d None = sem correção possível."""
    def tentar(sig):
        ultimo = (None, 1.0)                                 # como antes: nenhum zoom com folga = fica o último que coube
        for mult in mults:
            mx = (bw - bw / (zmin * mult)) / 2 * 0.92
            my = (bh - bh / (zmin * mult)) / 2 * 0.92
            if mx < 4 or my < 4:
                continue
            d = correcao(c, sig, mx, my)
            ultimo = (d, mult)
            if np.mean((np.abs(d[sel, 0]) >= mx * 0.999) | (np.abs(d[sel, 1]) >= my * 0.999)) < 0.2:
                return d, mult
        return ultimo

    meia_diag = math.hypot(W, W * bh / bw) / 2              # px da saída do centro ao canto: o giro que sobra anda isso por rad

    def jit_de(d, mult):
        # 15/12 (fechamento da onda 3): o giro que sobra entra na régua (meia diagonal x resíduo angular). Antes só x e y contavam:
        # o plano que perdia a correção de giro saía dado como estabilizado e seguia balançando ~11 px no canto, sem aviso
        if d is None:
            return None
        xy = jitter((c + d)[sel], W / (bw / (zmin * mult)))
        return round(float(math.hypot(xy, tremor_giro((c + d)[sel, 2], meia_diag))), 2)

    def margens(mult):
        return (bw - bw / (zmin * mult)) / 2 * 0.92, (bh - bh / (zmin * mult)) / 2 * 0.92

    notas = []
    d, mult = tentar(SIG_PADRAO)
    sig = SIG_PADRAO
    jit = jit_de(d, mult)
    if d is not None and jit is not None and jit > ONDA_GUARDA_PX:
        d2, m2 = tentar(SIG_FORTE)
        j2 = jit_de(d2, m2)
        if d2 is not None and j2 is not None and j2 < jit:
            notas.append(f"suavização mais forte ({SIG_PADRAO:.0f} -> {SIG_FORTE:.0f}): tremor {jit} -> {j2} px")
            d, mult, jit, sig = d2, m2, j2, SIG_FORTE
    translacao, tb, giro = False, 0.0, 1.0
    if d is not None:
        tb = float(transbordo(d, mult))
        if tb > TRANSBORDO_MAX_PX:
            # 15/12 (fechamento da onda 3): antes, qualquer transbordo tirava o giro do plano inteiro (fonte vertical com tremor de
            # mão: 13 de 30 planos no zoom 1,05 iam só por translação, e o giro sem correção rolava até 11 px no canto). Agora, em
            # ordem: (1) o próximo zoom da lista COM o giro inteiro; (2) no mesmo zoom, o giro corrigido em parte (o que cabe na
            # margem); (3) só então, só translação (que por construção nunca deixa borda).
            achou = None
            for m2 in [x for x in mults if x > mult + 1e-9]:
                mx, my = margens(m2)
                if mx < 4 or my < 4:
                    continue
                d2 = correcao(c, sig, mx, my)
                t2 = float(transbordo(d2, m2))
                if t2 <= TRANSBORDO_MAX_PX:
                    achou = (d2, m2, t2)
                    break
            if achou is not None:
                notas.append(f"zoom {mult:.2f} -> {achou[1]:.2f} para o giro caber sem borda (amostrava {tb:.1f} px fora)".replace(".", ","))
                d, mult, tb = achou
                jit = jit_de(d, mult)
            else:
                for f in (0.75, 0.5, 0.25):
                    d2 = d.copy()
                    d2[:, 2] *= f
                    t2 = float(transbordo(d2, mult))
                    if t2 <= TRANSBORDO_MAX_PX:
                        achou = (d2, f, t2)
                        break
                if achou is not None:
                    notas.append(f"giro corrigido a {achou[1] * 100:.0f}%: o giro inteiro amostrava {tb:.1f} px fora da imagem".replace(".", ","))
                    d, giro, tb = achou
                else:
                    d = d.copy()
                    d[:, 2] = 0.0                            # sem giro: a janela só anda, presa dentro da fonte (sem borda)
                    notas.append(f"só translação: o giro amostrava {tb:.1f} px fora da imagem (borda esticada)")
                    translacao, giro, tb = True, 0.0, float(transbordo(d, mult))
                jit = jit_de(d, mult)
                if jit is not None and jit > ONDA_GUARDA_PX:
                    notas.append(f"o giro que sobra deixa {jit} px de tremor (acima de {ONDA_GUARDA_PX:.0f} px)".replace(".", ","))
    return {"d": d, "mult": mult, "jit": jit, "sig": sig, "translacao": translacao, "giro": giro, "transbordo_px": round(tb, 2),
            "notas": notas}


# 16/12 (onda 7, "nada sai errado"): a janela presa na beira da fonte comia a margem da estabilização. Super Kal v9, P01 (C01
# a 1,06 s, fonte vertical 2160x3840, enquadre zoom 1,0 com o rosto em x = 0,22): a janela de zoom 1 já cobre a largura inteira;
# com o zoom da estabilização (x1,10) ela ficava menor e o centro era preso pela janela MENOR, então ia colada na beira esquerda
# (x = 0). A correção para a esquerda era cortada pelo `min/max` (o tremor daquele lado voltava inteiro) e o giro amostrava
# 10,1 px fora da imagem em TODO zoom (1,05: 10,6; 1,10: 10,1; 1,16: 9,6), então a guarda tirava o giro do plano ("só
# translação") e sobravam 6,78 px de tremor (a régua da conferência na saída refeita da fonte real: 11,3 px; na v9, 8,0 px).
# A mesma nota "só translação: o giro amostrava 5 a 11 px fora" está em P00, P03, P07, P08 e P12 da v8/v9.
# Depois (mesma fonte, mesma régua): zoom 1,16 com o giro inteiro, tremor previsto 1,85 px, na saída 11,32 -> 3,44 px. P03 (C01
# a 28,6 s): 16,69 -> 9,43 px (o resto é a cena andando pelas janelas do carro e o motor do carro; a montagem agora avisa).
# Agora o centro é preso pela janela do enquadre SEM o zoom da estabilização: a folga do zoom extra fica dos dois lados, para a
# correção (que é limitada a 92% dela) e para o giro. Sem estabilização (mult 1) a conta é a mesma de antes.
def contrato_estab7(edl: dict | None) -> bool:
    """16/12 (fecho da onda 7): o EDL nasceu da direção nova da onda 7 (origem.estab_onda7, posto em direcao.py e levado adiante
    pelo conserto e por ajuste_direto.herdar). Só ele usa a estabilização nova; o EDL de antes monta como sempre montou."""
    return bool(((edl or {}).get("origem") or {}).get("estab_onda7"))


def versao_estab(edl: dict | None, p: dict) -> str | None:
    """22/12: a estabilização do plano: "e9" no EDL do contrato novo (origem.estab_medida) ou no plano que o conserto mandou refazer
    (`estab_v` no plano, conserto_local.reestabilizar); "e8" no contrato da onda 7; None no EDL de antes (nada muda)."""
    if p.get("estab", "auto") not in ("sim", "auto"):
        return None
    if ((edl or {}).get("origem") or {}).get("estab_medida") or p.get("estab_v") == ESTAB_MEDIDA:
        return ESTAB_MEDIDA
    return ESTAB_VERSAO if contrato_estab7(edl) else None


def centro_da_janela(cx: float, cy: float, ww0: float, wh0: float, mult: float, fw: float, fh: float) -> tuple:
    """(centro x, centro y, largura, altura) da janela na fonte fw x fh. `cx`, `cy` = centro pedido (fração da fonte); `ww0`,
    `wh0` = a janela do enquadre (zoom do plano, sem a estabilização); `mult` = o zoom extra da estabilização. O centro fica
    onde a janela do ENQUADRE cabe inteira, e a janela estabilizada (menor) fica no meio dela, com a folga dos dois lados."""
    ww, wh = ww0 / mult, wh0 / mult
    mx, my = min(max(ww0, ww), fw) / 2, min(max(wh0, wh), fh) / 2
    return min(max(cx * fw, mx), fw - mx), min(max(cy * fh, my), fh - my), ww, wh


def tremor_giro(rot: np.ndarray, meia_diag: float) -> float:
    """15/12: o tremor de GIRO que sobra (px no canto da saída): RMS do desvio do ângulo para a média móvel de 0,5 s (a mesma
    janela de `jitter`) vezes a meia diagonal da saída."""
    rot = np.asarray(rot, np.float64)
    if len(rot) < 5:
        return 0.0
    k = min(15, len(rot) // 2 * 2 - 1)
    sm = np.convolve(np.pad(rot, (k // 2, k // 2), mode="edge"), np.ones(k) / k, "valid")
    return float(np.sqrt(np.mean((rot - sm) ** 2))) * meia_diag


def jitter(c: np.ndarray, escala: float) -> float:
    """tremor residual (px na saída 1080): RMS do desvio para a média móvel de 0,5 s."""
    if len(c) < 5:
        return 0.0
    k = min(15, len(c) // 2 * 2 - 1)
    ker = np.ones(k) / k
    sm = lambda x: np.convolve(np.pad(x, (k // 2, k // 2), mode="edge"), ker, "valid")
    res = np.stack([c[:, j] - sm(c[:, j]) for j in range(2)], 1)
    return float(np.sqrt(np.mean(res[:, 0] ** 2 + res[:, 1] ** 2))) * escala


def passo_lk(cv2, prev, g) -> tuple[float, float, float]:
    """Movimento global entre dois quadros cinza (dx, dy em px do cinza, rotação em rad): LK em cantos + afim parcial RANSAC.
    Sem pontos suficientes: (0, 0, 0)."""
    return passo_lk_escala(cv2, prev, g)[:3]


def passo_lk_escala(cv2, prev, g, centro: tuple | None = None) -> tuple[float, float, float, float]:
    """O mesmo passo de `passo_lk` com o log da escala (16/12: a respiração de escala da fonte também é corrigida).
    `centro` (x, y em px do cinza) = o ponto onde o deslocamento é medido (padrão: o meio do cinza). Com escala e giro, cada
    ponto anda diferente: o deslocamento que a janela corrige é o do MEIO DA JANELA, não o da região lida (16/12: com a janela
    na beira da região, o meio da região andava outra coisa e a diferença virava tremor). Sem pontos suficientes: (0, 0, 0, 0)."""
    gh, gw = g.shape[:2]
    pts = cv2.goodFeaturesToTrack(prev, 400, 0.006, 8)
    if pts is None or len(pts) < 12:
        return 0.0, 0.0, 0.0, 0.0
    q, st, _ = cv2.calcOpticalFlowPyrLK(prev, g, pts, None)
    ok = st.ravel() == 1
    if ok.sum() < 8:
        return 0.0, 0.0, 0.0, 0.0
    M, _ = cv2.estimateAffinePartial2D(pts[ok], q[ok], method=cv2.RANSAC, ransacReprojThreshold=1.5)
    if M is None:
        return 0.0, 0.0, 0.0, 0.0
    px, py = centro if centro is not None else (gw / 2, gh / 2)
    c = M @ np.array([px, py, 1.0])
    return (float(c[0] - px), float(c[1] - py), math.atan2(M[1, 0], M[0, 0]),
            math.log(max(1e-6, math.hypot(M[0, 0], M[1, 0]))))


# 16/12 (onda 7): a respiração de ESCALA da fonte (o celular indo e voltando na direção da cena, foco que respira) passava
# inteira: o LK e o vidstab só corrigem deslocamento e giro. Super Kal v9, P01: a conferência mediu 22,5 px de escala na borda
# (limite 3 px), e a mesma medida na fonte crua dá 28,4 px; não era o estabilizador, era a fonte. Agora o LK também suaviza a
# escala (o caminho do log da escala, com a mesma suavização da translação) e a janela cresce ou encolhe o que falta, dentro da
# folga do zoom da estabilização (a guarda confere o transbordo com a escala junto; não cabe: metade, um quarto, nada).
ESCALA_MAX = 0.04          # correção de escala máxima (log, ~4%): mais que isso é zoom de verdade, não respiração
SIG_ESCALA = 12.0          # suavização do caminho da escala (quadros), a mesma da translação


def correcao_escala(cs: np.ndarray, sig: float = SIG_ESCALA, lim: float = ESCALA_MAX) -> np.ndarray:
    """ds = caminho suave - real do log da escala acumulada `cs`, limitado a `lim`. A janela do quadro k é multiplicada por
    exp(-ds[k]): conteúdo maior que o suave (câmera chegou perto) pede janela maior, e vice-versa."""
    cs = np.asarray(cs, np.float64)
    if len(cs) < 3:
        return np.zeros_like(cs)
    tgt = _sm(cs, sig)
    for _ in range(5):
        tgt = _sm(cs + np.clip(tgt - cs, -lim, lim), sig)
    return np.clip(tgt - cs, -lim, lim)


def _guarda_escala(esc_lk: list, sel: np.ndarray, d, mult: float, ds_escala: list, transbordo, fps: float,
                   meia_altura_px: float) -> dict:
    """16/12: liga a correção de escala do LK (em `ds_escala[0]`) quando a respiração medida passa de ESCALA_GUARDA_PX e cabe
    sem transbordo (inteira, metade ou um quarto). Devolve o relatório {antes_px, depois_px, corrigida}."""
    ls = np.asarray(esc_lk, np.float64).copy()
    ls[np.abs(ls) > 0.08] = 0.0                            # salto de 8% num quadro é corte/varrida, não respiração
    cs = np.cumsum(ls)
    sel = np.clip(np.asarray(sel, int), 0, len(cs) - 1)
    antes = respiracao_caminho(cs[sel], fps, meia_altura_px)
    if antes <= ESCALA_GUARDA_PX:
        return {"antes_px": antes, "corrigida": 0.0}
    ds = correcao_escala(cs)
    for f in (1.0, 0.5, 0.25):
        ds_escala[0] = ds * f
        if transbordo(d, mult) <= TRANSBORDO_MAX_PX:
            return {"antes_px": antes, "depois_px": respiracao_caminho((cs + ds * f)[sel], fps, meia_altura_px), "corrigida": f}
    ds_escala[0] = None
    return {"antes_px": antes, "corrigida": 0.0, "nota": "a correção de escala não coube na folga do zoom"}


def nota_onda(m: dict) -> float:
    """Quanto a medida passa do limite da conferência (1,0 = no limite): o pior entre tremor e escala."""
    return max(float(m["tremor_px"]) / ONDA_GUARDA_PX, float(m["escala_px"]) / ESCALA_GUARDA_PX)


def medir_saida(cv2, quadro_de, afim_de, nf: int, W: int, H: int, p: dict, fps: float, marcas: dict | None = None) -> dict | None:
    """16/12 (onda 7): a ondulação da SAÍDA do plano com a régua da conferência (qa/estab_borda: cinza 540x960 por área, metade
    disso, cantos + LK + afim parcial, zoom do enquadre descontado, sem 0,2 s de cada ponta). `quadro_de(k)` = quadro da região
    lida para o quadro k de saída; `afim_de(k)` = (A, b, sc) da janela dele. Prévia sem cor nem nitidez: só o movimento.
    None = plano curto demais para medir. `marcas` = os gestos da gravação (ver `estab_borda.ondulacao`). No contrato "e9" vai junto
    `inteiro`: a régua de sempre no plano todo (até INTEIRO_MAX_S), porque quem assiste vê também as pontas."""
    from motor.etapas.qa import estab_borda as EB
    # 16/12 (fecho; revisão: "a régua da montagem e a da conferência medem trechos diferentes": P03 no plano inteiro 16,67 ->
    # 9,47 px, no miolo que a conferência lê 10,21 -> 10,53): o MESMO trecho da conferência (estab_borda.janela_do_plano: no
    # máximo 2,5 s do miolo, sem as pontas e sem o tremor de impacto do plano). Os efeitos do EDL (fx, tela cheia) a montagem
    # do plano não vê: ali o trecho pode diferir.
    t0 = float(p["t0"])
    jan = EB.janela_do_plano(p, fps, EB.tremor_do_plano(p))
    if jan is None:
        return None
    ks = [k for k in range(int(round((jan[0] - t0) * fps)), int(round((jan[1] - t0) * fps))) if 0 <= k < nf]
    if len(ks) < 12:
        return None
    w5, h5 = 540, int(round(540 * H / W)) // 2 * 2
    qs = []
    e9 = p.get("estab_v") == ESTAB_MEDIDA
    todos = ks
    if e9:
        folga = max(0, (int(INTEIRO_MAX_S * fps) - len(ks)) // 2)
        todos = list(range(max(0, ks[0] - folga), min(nf, ks[-1] + 1 + folga)))
    for k in todos:
        A, b, _ = afim_de(k)
        A5 = np.asarray(A, np.float64) * (W / w5)                   # px da prévia 540 -> px da região lida
        f = min(1.0, 1.0 / max(1e-6, math.hypot(A5[0, 0], A5[1, 0])))
        fr = quadro_de(k)
        if f < 0.999:                                              # reduz por área antes (como o scale=area da conferência)
            fr = cv2.resize(fr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        M = np.hstack([A5 * f, (np.asarray(b, np.float64) * f)[:, None]])
        g = cv2.warpAffine(fr, M, (w5, h5), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        qs.append((cv2.cvtColor(g, cv2.COLOR_BGR2GRAY) if g.ndim == 3 else g)[::2, ::2])
    qs = np.stack(qs)
    if e9:                                                  # 22/12: com a leitura do fundo ao lado, como na conferência
        i0, n0 = ks[0] - todos[0], len(ks)
        passos = EB.passos_afim(qs)
        on = EB.medir_ondulacao(qs[i0:i0 + n0], None, EB.zoom_planejado(p, t0 + ks[0] / fps, n0, fps), fps, H / 2 * 1080.0 / W, marcas,
                                passos=passos[i0:i0 + n0 - 1])
        if on is not None and len(todos) > n0:
            passos[:, 2] -= EB.zoom_planejado(p, t0 + todos[0] / fps, len(qs), fps)
            x = EB.ondulacao(passos, fps, escala_px=1080.0 / qs.shape[2], meia_altura_px=H / 2 * 1080.0 / W)
            if x is not None:
                on["inteiro"] = {k: x[k] for k in ("tremor_px", "escala_px")}
        return on
    pa = EB.passos_afim(qs)
    if len(pa):
        pa[:, 2] -= EB.zoom_planejado(p, t0 + ks[0] / fps, len(qs), fps)
    return EB.ondulacao(pa, fps, escala_px=1080.0 / qs.shape[2], meia_altura_px=H / 2 * 1080.0 / W)


def respiracao_caminho(cs: np.ndarray, fps: float, meia_altura_px: float) -> float:
    """Respiração de escala (px na borda) de um caminho de log da escala: RMS do desvio para a média móvel de 1 s, vezes a
    meia altura. A mesma régua da conferência (qa/estab_borda.ondulacao), para a montagem saber antes o que ela vai medir."""
    cs = np.asarray(cs, np.float64)
    k = max(3, min(round(fps) | 1, len(cs) // 2 * 2 - 1))
    if len(cs) <= k // 2:
        return 0.0
    sm = np.convolve(np.pad(cs, (k // 2, k // 2), mode="reflect", reflect_type="odd"), np.ones(k) / k, "valid")
    return round(float(np.sqrt(np.mean((cs - sm) ** 2))) * meia_altura_px, 2)


# ---------------------------------------------------------------- 22/12: a melhor saída, medida (contrato "e9")
# Filme do açougue (p_484280532a v3), 10 planos «ondulando» depois de estabilizados: P26 171 px de escala, P42 81 px, P15 35 px,
# quase todos no LK. Causa, reproduzida com o LK de antes em gravação crua de celular do mesmo tipo (supermercado) e em cena
# fabricada com o movimento conhecido:
# 1. quem grava VIRA a câmera e APROXIMA (1x para 2x em 12 quadros). O LK de antes apagava do caminho todo passo acima de 12% da
#    largura (ou 8% de escala): o caminho parava no meio da virada e a "correção" empurrava a imagem contra ela; e a suavização de
#    12 quadros com o limite cortado (np.clip) ia de um lado ao outro da margem em poucos quadros, um solavanco a mais;
# 2. os 400 cantos mais fortes do quadro caem na estampa da camisa e na embalagem: a maioria do RANSAC era a pessoa, não o fundo,
#    e o fundo saía balançando com o passo dela;
# 3. só o PREVISTO do LK era comparado com o vidstab; a saída era medida, mas servia para um aviso, nunca para escolher. O plano
#    que saía pior do que a gravação ia para o filme.
GIRO_MAX = 0.02              # rad (~1,1°): o giro máximo da correção, o mesmo do vidstab
INTEIRO_MAX_S = 5.0          # s: o máximo do plano lido na medida "inteiro"
FOLGA_PX = (0.3, 0.5)        # px (tremor, escala): folga ao comparar duas saídas (o ruído da régua) ...
FOLGA_REL = 1.08             # ... e 8%: com a câmera virando, o borrão faz a mesma imagem medir isso a mais ou a menos
FOLGA_REL_GESTO = 1.3        # com o gesto descontado o ruído é maior: a MESMA gravação, regravada, mediu 13,1 e 19,0 px (b_1124, 7 s)
FIRME_PX = (0.7, 1.05)       # px (tremor, escala): abaixo disto (35% do limite da conferência) é firme, e firme não piora
TROCA_TREMOR = 0.5           # tremor que cai à metade ou menos paga um excesso de escala de até TROCA_ESCALA vezes + 1 px
TROCA_ESCALA = 1.5
GANHO_CLARO = 0.8            # a saída nova troca a da estabilização anterior quando ondula pelo menos 20% menos
FOLGA_PESSOA = 1.5           # a régua que segue quem se mexe em cena: o quanto ela pode subir quando o fundo fica firme
RASTRO_MIN = 0.9             # parte dos quadros em que o fundo precisa ser seguido para o caminho dele valer
NOTA_BOA = 0.6               # nota_onda do LK já bem dentro do limite: não gasta os dois passos do vidstab


def caminho_de(passos: list, gsx: float = 1.0, gsy: float = 1.0) -> np.ndarray:
    """(n, 4) x, y (vezes `gsx`, `gsy`), giro e log da escala acumulados. Passo sem medida (None: corte da fonte, borrão, quadro
    liso) segue a velocidade dos vizinhos: nem para o caminho no meio da virada, nem inventa um salto."""
    n = len(passos)
    p = np.zeros((n, 4))
    tem = np.array([x is not None for x in passos], bool)
    if tem.any():
        k = np.arange(n)
        val = np.array([x if x is not None else (0.0,) * 4 for x in passos], np.float64)
        for j in range(4):
            p[:, j] = np.interp(k, k[tem], val[tem, j])
    return np.cumsum(p * (gsx, gsy, 1.0, 1.0), 0)


def suavizador(n: int, k: int, rho: float = 0.05) -> dict:
    """O caminho mais liso para `n` quadros, pronto para resolver: a soma dos quadrados do que a régua da conferência mede (desvio da
    média móvel de `k` quadros, onde a janela cabe inteira) mais os da 2a diferença (o tremor rápido, e as pontas). A matriz é de
    faixa (k diagonais): um plano de um minuto pesa menos de 1 MB e resolve em milissegundos."""
    from scipy.linalg import cholesky_banded
    k = max(3, min(k, (n - 1) // 2 * 2 - 1))
    h = np.full(k, -1.0 / k)
    h[k // 2] += 1.0
    faixa = np.zeros((k, n))                                # forma "upper" do scipy: faixa[k - 1 - j, j:] = diagonal j
    for v in (h, np.array([1.0, -2.0, 1.0])):
        for j in range(min(len(v), n)):
            if n >= len(v):
                faixa[k - 1 - j, j:] += np.convolve(np.ones(n - len(v) + 1), v[:len(v) - j] * v[j:])
    faixa[k - 1] += rho + 1e-4
    return {"h": h, "rho": rho, "chol": cholesky_banded(faixa)}


def caminho_liso(c: np.ndarray, lo, hi, S: dict, voltas: int = 300) -> np.ndarray:
    """A correção d, lo <= d <= hi (número ou um por quadro), que deixa c + d o mais liso possível (mínimos quadrados com caixa,
    ADMM). Panorâmica e aproximação passam inteiras: velocidade constante não custa nada, e o que passa da margem
    segue a gravação com a entrada e a saída amaciadas. Suavizar e cortar no limite (`correcao`) fazia a correção saltar de um lado
    ao outro da margem."""
    c = np.asarray(c, np.float64)
    lo, hi = np.minimum(np.broadcast_to(lo, c.shape), 0.0), np.maximum(np.broadcast_to(hi, c.shape), 0.0)
    larg = float((hi - lo).max())
    if larg <= 0 or len(c) < 5:
        return np.zeros_like(c)
    from scipy.linalg import cho_solve_banded
    x = c - c.mean()
    q = np.zeros_like(c)                                    # -(HtH + DtD) x: o quanto cada quadro puxa para o caminho liso
    for v in (S["h"], np.array([1.0, -2.0, 1.0])):
        if len(x) >= len(v):
            q -= np.convolve(np.convolve(x, v, "valid"), v)  # os dois filtros são simétricos: a transposta é o mesmo filtro
    z = np.zeros_like(c)
    u = np.zeros_like(c)
    for _ in range(voltas):
        d = cho_solve_banded((S["chol"], False), q + S["rho"] * (z - u), check_finite=False)
        x = 1.6 * d - 0.6 * z
        z1 = np.clip(x + u, lo, hi)
        u += x - z1
        parou = float(np.abs(z1 - z).max()) < 5e-5 * larg
        z = z1
        if parou:
            break
    return z


def previsto(c: np.ndarray, d: np.ndarray, ds: np.ndarray, sel: np.ndarray, escala: float, meia_diag: float, meia_altura_px: float,
             fps: float) -> dict | None:
    """A régua da conferência no caminho (não na imagem) depois da correção, com o giro que sobra somado ao tremor (px no canto)."""
    from motor.etapas.qa import estab_borda as EB
    cs, dd, e = c[sel], d[sel], ds[sel]
    p = np.diff(cs, axis=0)
    # o deslocamento já dado cresce junto quando a câmera aproxima: a imagem anda o passo dela + d novo - escala x d de antes
    p[:, :2] += dd[1:, :2] - np.exp(p[:, 3:4]) * dd[:-1, :2]
    p[:, 3] += np.diff(e)
    on = EB.ondulacao(p[:, [0, 1, 3]], fps, escala, meia_altura_px)
    if on is None:
        return None
    g = tremor_giro(cs[:, 2] + dd[:, 2], meia_diag)
    for x in (on, on.get("gesto")):
        if x:
            x["tremor_px"] = round(float(math.hypot(x["tremor_px"], g)), 2)
    return on


def sem_gesto(x: np.ndarray, fps: float, minimo: float) -> np.ndarray:
    """O caminho `x` sem o movimento proposital: nos trechos de gesto (`estab_borda.gestos`) a curva suave sai e fica o que treme em
    volta dela. É o que a correção de escala alisa: a aproximação de quem grava não se corrige (nem gasta a margem)."""
    from motor.etapas.qa import estab_borda as EB
    passos = np.diff(x)
    m = EB.gestos(passos[:, None], fps, minimo)
    if not m.any():
        return x
    suave = x - EB._curva(x, round(0.5 * fps) | 1)
    passos = np.where(m, passos - np.diff(suave), passos)
    return np.concatenate([[0.0], np.cumsum(passos)])


def planejar_lk(c: np.ndarray, sel: np.ndarray, janelas, mults: tuple, fonte: tuple, saida: tuple, limite: float, fps: float,
                transbordo) -> dict:
    """22/12: a correção do LK pelo caminho mais liso que cabe. `c` = (n, 4) de `caminho_de`, em px da fonte; `janelas(mult)` = (nf,
    4) centro e tamanho da janela em cada quadro de saída; `fonte` e `saida` = (largura, altura); `limite` = o máximo que a janela
    anda (a região lida acaba ali); `transbordo(d, ds, mult)` = quanto a pior janela sai da imagem. A folga é a que existe DE VERDADE
    em cada quadro e de cada lado (a fonte larga tem muita sem zoom nenhum; a janela na beira não tem nenhuma daquele lado). A
    escala e o giro levam o que precisam até metade dela, o deslocamento fica com o resto. Fica o MENOR zoom que já entrega o que o
    melhor entrega. -> {"d" (n, 3), "ds", "mult", "previsto", "transbordo_px", "notas", "folgado": o plano que prevê menos ondulação,
    se for outro}; d None = nenhuma folga."""
    n, (fw, fh), (W, H) = len(c), fonte, saida
    S, S1 = suavizador(n, round(0.5 * fps) | 1), suavizador(n, round(fps) | 1)
    meia_diag, meia_alt = math.hypot(1080.0, H * 1080.0 / W) / 2, H / 2 * 1080.0 / W
    from motor.etapas.qa import estab_borda as EB
    esc = sem_gesto(c[:, 3], fps, EB.GESTO_ESCALA)
    respira = respiracao_caminho(esc[sel], fps, meia_alt) > ESCALA_GUARDA_PX / 2        # sem respiração, a margem é do deslocamento
    pede_e = float(np.abs(caminho_liso(esc, -ESCALA_MAX, ESCALA_MAX, S1)[sel]).max()) if respira else 0.0
    Z = np.exp(c[:, 3] - c[:, 3].mean())                    # px de agora por px do mundo: a correção anda no mundo
    xy = np.vstack([np.zeros((1, 2)), np.cumsum(np.diff(c[:, :2], axis=0) / Z[1:, None], axis=0)])
    pede_g = float(np.abs(caminho_liso(c[:, 2], -GIRO_MAX, GIRO_MAX, S)[sel]).max())
    cands = []
    for mult in mults:
        J = np.asarray(janelas(mult), np.float64)
        mw, mh = J[:, 2].max() / 2, J[:, 3].max() / 2
        # a janela vai para c - d: d positivo anda para a esquerda (ou para cima)
        lados = [np.clip(v, 0.0, limite) * 0.97 for v in (fw - J[:, 2] / 2 - J[:, 0], J[:, 0] - J[:, 2] / 2,
                                                          fh - J[:, 3] / 2 - J[:, 1], J[:, 1] - J[:, 3] / 2)]
        if max(float(v.max()) for v in lados) < 4:
            continue
        fx, fy = (float(min(lados[i].min(), lados[i + 1].min())) for i in (0, 2))
        # a janela que cresce e^e pede meia janela x (e^e - 1) de folga; o giro, meia janela do outro eixo x ângulo
        lim_e = min(pede_e, math.log1p(0.5 * min(fx / mw, fy / mh)))
        lim_g = min(pede_g, 0.35 * min(fx / mh, fy / mw))
        gx, gy = mw * math.expm1(lim_e) + mh * lim_g, mh * math.expm1(lim_e) + mw * lim_g
        k = np.arange(n)
        ordem = np.argsort(sel, kind="stable")
        dir_, esq, baixo, cima = (np.interp(k, sel[ordem], v[ordem]) for v in lados)
        d = np.stack([caminho_liso(xy[:, 0], -(dir_ - gx) / Z, (esq - gx) / Z, S) * Z,
                      caminho_liso(xy[:, 1], -(baixo - gy) / Z, (cima - gy) / Z, S) * Z, caminho_liso(c[:, 2], -lim_g, lim_g, S)], 1)
        ds = caminho_liso(esc, -lim_e, lim_e, S1)
        notas, tb = [], transbordo(d, ds, mult)
        for f in (0.5, 0.0):                                # arredondamento da região lida: o giro e a escala cedem
            if tb <= TRANSBORDO_MAX_PX:
                break
            d[:, 2] *= 0.5 if f else 0.0
            ds = ds * (0.5 if f else 0.0)
            tb = transbordo(d, ds, mult)
            notas.append(f"giro e escala corrigidos a {f * 100:.0f}% para não sair da imagem")
        pr = previsto(c, d, ds, sel, 1080.0 / float(J[:, 2].mean()), meia_diag, meia_alt, fps)
        cands.append({"d": d, "ds": ds, "mult": mult, "previsto": pr, "transbordo_px": round(float(tb), 2), "notas": notas})
    if not cands:
        return {"d": None, "ds": None, "mult": 1.0, "previsto": None, "transbordo_px": 0.0, "notas": ["sem margem para estabilizar"]}
    ns = [(nota_estab(x["previsto"]), nota_onda(x["previsto"]) if x["previsto"] else float("inf")) for x in cands]
    a0, a1 = max(NOTA_BOA, 1.15 * min(a for a, _ in ns)), max(NOTA_BOA, 1.3 * min(b for _, b in ns))
    topo = cands[ns.index(min(ns))]
    fica = next((x for x, nt in zip(cands, ns) if nt[0] <= a0 and nt[1] <= a1), topo)
    return {**fica, "folgado": topo if topo is not fica else None}


def nota_estab(m: dict | None) -> float:
    """`nota_onda` do que ondula de verdade (`estab_borda.que_vale`: o fundo, com o gesto de quem grava descontado); sem medida, a
    pior nota."""
    from motor.etapas.qa import estab_borda as EB
    return nota_onda(EB.que_vale(m)) if m else float("inf")


def _reguas(m: dict, com_fundo: bool) -> list[tuple[dict, str]]:
    """As leituras de uma saída: [(medida, "cheia" | "gesto" | "pessoa")]. Com o fundo medido, a régua de sempre (que segue a pessoa)
    fica de testemunha; sem ele, é ela que vale. Cada uma inteira e com o gesto de quem grava descontado, e a do plano todo."""
    x = m["fundo"] if com_fundo else m
    out = [(x, "cheia"), (x.get("gesto") or x, "gesto" if x.get("gesto") else "cheia")]
    if com_fundo:
        out.append((m, "pessoa"))
    if m.get("inteiro"):
        out.append((m["inteiro"], "pessoa" if com_fundo else "cheia"))
    return out


def ficou_pior(m: dict, ref: dict, com_fundo: bool, folga: float = 1.0) -> bool:
    """A saída `m` ficou pior do que `ref` em alguma leitura? Pior = mais tremor ou mais escala do que o ruído da régua explica. Um
    tremor que cai à metade paga um excesso pequeno de escala (e_1520 de 5 a 8 s: 27,3 -> 5,6 px de tremor com a escala de 17 para 22;
    recusar isso punha a gravação tremida no filme). Firmar o fundo mostra o passo de quem anda em cena: a régua que segue a pessoa
    pode subir até 50%, só quando o que ondula no fundo cai à metade. Com o gesto descontado, o que está dentro do limite da
    conferência não ondula: não é piora. `folga` = quanto da folga do ruído vale (contra a saída de antes, metade)."""
    metade = nota_estab(m if com_fundo else _sem_fundo(m)) <= 0.5 * nota_estab(ref if com_fundo else _sem_fundo(ref))
    for (a, tipo), (b, _) in zip(_reguas(m, com_fundo), _reguas(ref, com_fundo)):
        t, e, T, E = (float(x[k]) for x in (a, b) for k in ("tremor_px", "escala_px"))
        rel = FOLGA_REL_GESTO if tipo == "gesto" else (FOLGA_PESSOA if tipo == "pessoa" and metade else FOLGA_REL)
        rel, chao = 1 + (rel - 1) * folga, _chao(tipo)
        if t > max(chao[0], T * rel + FOLGA_PX[0] * folga):
            return True
        teto = E * TROCA_ESCALA + 1.0 if t <= TROCA_TREMOR * T else E * rel + FOLGA_PX[1] * folga
        if e > max(chao[1], teto):
            return True
    return False


def _chao(tipo: str) -> tuple[float, float]:
    """(tremor, escala) em px abaixo do que duas saídas valem o mesmo nesta leitura."""
    return (ONDA_GUARDA_PX, ESCALA_GUARDA_PX) if tipo == "gesto" else FIRME_PX


def _sem_fundo(m: dict) -> dict:
    return {k: v for k, v in m.items() if k != "fundo"}


def quanto_ondula(m: dict, ori: dict, com_fundo: bool) -> float:
    """A média, nas leituras que não seguem a pessoa, do que sobrou do tremor e da escala da gravação: 1 = igual a ela, 0 = parado.
    Cada um pela sua proporção: numa aproximação a escala da própria cena (dezenas de px) esconderia o tremor que caiu à metade."""
    def resta(x, y, chao):
        return sum(max(float(x[k]), p) / max(float(y[k]), p) for k, p in (("tremor_px", chao[0]), ("escala_px", chao[1]))) / 2
    pares = [(a, b, tuple(v / 2 for v in FIRME_PX) if tipo == "cheia" else _chao(tipo))
             for (a, tipo), (b, _) in zip(_reguas(m, com_fundo), _reguas(ori, com_fundo)) if tipo != "pessoa"]
    return sum(resta(*x) for x in pares) / len(pares)


def melhor_saida(medidas: dict, antes: str | None = None) -> str:
    """Função pura. Qual saída vai para o filme, de {"original": medida, "lk": ..., "vidstab": ...} (`medir_saida`): a que menos
    ondula (`quanto_ondula`) entre as que não ficaram piores do que a gravação (`ficou_pior`) nem do que `antes`, a saída que a
    estabilização anterior ("e8") entregaria neste plano, quando ela mesma não é pior do que a gravação; só troca aquela por um ganho
    claro (GANHO_CLARO), porque empate na prévia vira perda ou ganho no clipe pronto conforme o ruído da régua. Vídeo tremido sai
    estabilizado (regra do dono): a gravação crua só fica quando TODAS as saídas medem pior do que ela, ou nenhuma ondula menos.
    O fundo só vale se foi medido em todas. Sem a medida da gravação não há como provar que piorou: vale a menor nota."""
    com_fundo = all((m or {}).get("fundo") for m in medidas.values())
    ori = medidas.get("original")
    cands = {k: m for k, m in medidas.items() if k != "original" and m}
    if not ori:
        return min(cands, key=lambda k: nota_onda(cands[k])) if cands else next((k for k in medidas if k != "original"), "original")
    cands = {k: m for k, m in cands.items() if not ficou_pior(m, ori, com_fundo, 1.5 if k == antes else 1.0)}
    nota = {k: quanto_ondula(m, ori, com_fundo) for k, m in cands.items()}
    if antes in cands:
        nota = {k: x for k, x in nota.items() if k == antes or (x <= GANHO_CLARO * nota[antes] and not ficou_pior(cands[k], cands[antes], com_fundo, 0.5))}
    qual = min(nota, key=nota.get) if nota else "original"
    return qual if nota and nota[qual] < 1.0 else "original"


def escolher_estab(buf, lks: dict, zoom_base: float, medir, vidstab_de, *, mais=None, limite_jit: float = float("inf")) -> tuple:
    """22/12: mede na saída (a régua da conferência, no mesmo trecho dela) a gravação sem estabilizar e cada saída possível, e fica a
    melhor (`melhor_saida`). `lks` = {"lk": o caminho mais liso (`planejar_lk`), "e8": o LK da estabilização anterior}; `mais()` = outros
    planos de LK ({nome: plano}), só pedidos quando o primeiro não fica bem dentro do limite; `medir(buf, d, ds, mult)` =
    `medir_saida`; `vidstab_de(optzoom)` = `_estabilizar_vidstab` ou None; `limite_jit` = o tremor acima do qual a "e8" recusava o
    vidstab. A saída que a "e8" entregaria está sempre entre as candidatas: nenhum plano sai pior do que nela. -> (buffer escolhido,
    d, ds, zoom, o que vai no info do plano). Os outros buffers são fechados aqui. Medida que quebra não derruba o plano."""
    notas: list = []

    def mede(*a):
        try:
            return medir(*a)
        except Exception as e:  # noqa: BLE001 - a medida nunca derruba o plano
            notas.append(f"não medi uma saída ({type(e).__name__}: {str(e)[:80]})")
            return None
    med: dict = {"original": mede(buf, None, None, zoom_base)}
    saidas: dict = {"original": (None, None, zoom_base)}

    def por(nome, pl, sem_escala):
        if not pl or pl["d"] is None:
            return
        com = pl["ds"] is not None and float(np.abs(pl["ds"]).max()) > 1e-4
        saidas[nome] = (pl["d"], pl["ds"] if com else None, pl["mult"])
        med[nome] = mede(buf, *saidas[nome]) or pl.get("previsto")
        if com and sem_escala:
            # quem anda na frente não cresce junto com o fundo: às vezes só a posição e o giro já é a melhor saída
            saidas[nome + "_sem_escala"] = (pl["d"], None, pl["mult"])
            med[nome + "_sem_escala"] = mede(buf, *saidas[nome + "_sem_escala"])

    def firme():
        """A melhor até aqui já está firme em TODA leitura, também com o gesto dentro e no plano inteiro? Então não se gasta mais nada."""
        tem = {k: x for k, x in med.items() if x}
        k = melhor_saida(tem, antes())
        return k != "original" and max(nota_onda(x) for x, _ in _reguas(tem[k], bool(tem[k].get("fundo")))) <= NOTA_BOA

    def antes():
        """A saída que a "e8" entregaria: o vidstab que ela aceitaria, senão o LK dela, com ou sem a escala (a melhor na régua cheia)."""
        if vs is not None and vs["jit"] < limite_jit and vs["respira"] <= ESCALA_GUARDA_PX and med.get("vidstab"):
            return "vidstab"
        e8 = {k: med[k] for k in ("e8", "e8_sem_escala") if med.get(k)}
        return min(e8, key=lambda k: nota_onda(e8[k])) if e8 else None
    vs, extra = None, {}
    ori = med["original"]
    parado = bool(ori) and all(float(x["tremor_px"]) <= FIRME_PX[0] and float(x["escala_px"]) <= FIRME_PX[1]
                               for x, _ in _reguas(ori, bool(ori.get("fundo"))))       # tripé: nem um px de recorte
    if not parado:
        por("lk", lks.get("lk"), False)
        por("e8", lks.get("e8"), True)
    if ori and not parado and not firme():
        if saidas.get("lk") and saidas["lk"][1] is not None:
            saidas["lk_sem_escala"] = (saidas["lk"][0], None, saidas["lk"][2])
            med["lk_sem_escala"] = mede(buf, *saidas["lk_sem_escala"])
        for nome, pl in (mais() if mais else {}).items():
            por(nome, pl, False)
        if vidstab_de is not None:
            try:
                for oz in (2, 1):
                    r = vidstab_de(oz)
                    extra["jit_vidstab"] = r["jit"]
                    ruim = []
                    if r["preto"] > PRETO_FRACAO_MAX or r.get("faixa", 0.0) >= FAIXA_LINHA_MIN or r.get("canto_px", 0) >= CANTO_PX:
                        ruim.append(f"borda preta ({r['preto'] * 100:.1f}% da área, {r.get('canto_px', 0)} px no canto)")
                    if r["respira"] > ESCALA_GUARDA_PX and oz == 2:
                        ruim.append(f"zoom respirando {r['respira']:.1f} px")
                    if not ruim:
                        vs = r
                        break
                    r["buf"].fechar()
                    notas.append(f"vidstab optzoom={oz}: " + " e ".join(ruim))
                    if r["jit"] >= limite_jit:              # já tremia mais do que o LK previa: o zoom fixo não muda isso
                        break
                if vs is not None:
                    med["vidstab"] = mede(vs["buf"], None, None, zoom_base)
            except Exception as e:  # noqa: BLE001 - qualquer falha do vidstab deixa as outras saídas
                extra["aviso_estab"] = f"vidstab falhou ({type(e).__name__}: {str(e)[:160]})"
    med = {k: m for k, m in med.items() if m or k == "lk"}
    if vs is not None and "vidstab" not in med:
        vs["buf"].fechar()
        vs = None
    qual = melhor_saida(med, antes()) if med else "original"
    fica = med.get(qual) or {}
    if qual == "vidstab":
        buf.fechar()
        buf = vs["buf"]
        out = (buf, None, None, zoom_base)
        extra.update(zoom_x=vs["zoom"])
    else:
        if vs is not None:
            vs["buf"].fechar()
        out = (buf, *saidas.get(qual, saidas["original"]))
        extra.update(zoom_x=out[3])
    if fica and nota_estab(fica) > 1.0:
        from motor.etapas.qa import estab_borda as EB
        x = EB.que_vale(fica)
        extra["aviso_estab"] = "; ".join(t for t in (extra.get("aviso_estab"), (
            f"na saída ainda ondula: tremor {x['tremor_px']} px, escala {x['escala_px']} px"
            + (" (fora o gesto da câmera)" if "anda" in x else "")).replace(".", ",")) if t)
    base = qual.replace("_sem_escala", "")
    notas += (lks.get(base) or {}).get("notas") or []
    if qual == "original":
        notas.append("a gravação fica como veio: já está firme, ou nenhuma estabilização mediu melhor do que ela")
    # "original" também leva estab True: a conferência continua medindo o plano no filme pronto
    extra.update(estab=True, estab_metodo=qual if qual in ("original", "vidstab") else "lk", jit_depois=(fica.get("tremor_px") if fica else None),
                 estab_guarda={"escolha": {k: {x: v for x, v in (m or {}).items() if x != "medidos"} for k, m in med.items()}, "ficou": qual,
                               "medido_saida": fica or None, "zoom": out[3], "transbordo_px": (lks.get(base) or {}).get("transbordo_px", 0.0),
                               "notas": notas})
    return (*out, extra)


# ---------------------------------------------------------------- estabilização vidstab (01/12, estudo da casa)
VIDSTAB_DETECT = "vidstabdetect=shakiness=8:accuracy=15"
VIDSTAB_TRANSFORM = "vidstabtransform=smoothing=20:optzoom=2:zoomspeed=0.5:interpol=bicubic"
# 15/12: crop=black (antes, o padrão "keep" enchia a falta com o quadro anterior, que na borda vira faixa esticada e não se mede).
# O preto é conferido quadro a quadro em _estabilizar_vidstab e nunca chega ao filme. optzoom=1 = zoom fixo do plano inteiro
# (sem respirar), a segunda tentativa quando o adaptativo pulsa ou deixa borda.
VIDSTAB_CROP = "crop=black"


def transform_vidstab(optzoom: int = 2) -> str:
    """O filtro de transformação com o zoom pedido: 2 = adaptativo (o de sempre), 1 = fixo no plano inteiro."""
    base = VIDSTAB_TRANSFORM if optzoom == 2 else VIDSTAB_TRANSFORM.replace("optzoom=2:zoomspeed=0.5", f"optzoom={int(optzoom)}")
    return f"{base}:{VIDSTAB_CROP}"
VIDSTAB_NITIDEZ = "unsharp=5:5:0.5:5:5:0"                 # devolve o que o bicúbico amacia, sem halo (luma 0,5; croma 0)
VIDSTAB_DESLOC_MAX = 0.07     # fração do menor lado: com o giro máximo, o zoom ótimo fica perto de +16% (o teto do LK)
VIDSTAB_GIRO_MAX = 0.02       # rad (~1,1°)
LK_FOLGA_PX = 1.0             # o vidstab perde para o LK só se deixar mais de 1 px (na saída 1080) acima do previsto do LK
_TEM_VIDSTAB: list = []


def tem_vidstab() -> bool:
    """O ffmpeg desta máquina tem libvidstab (os dois filtros)? Cache por processo."""
    if not _TEM_VIDSTAB:
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20)
            _TEM_VIDSTAB.append("vidstabdetect" in r.stdout and "vidstabtransform" in r.stdout)
        except (OSError, subprocess.SubprocessError):
            _TEM_VIDSTAB.append(False)
    return _TEM_VIDSTAB[0]


def metodo_estab() -> str:
    """'vidstab' (padrão, se o ffmpeg tem libvidstab) ou 'lk'. EDITOR_ESTAB_METODO=lk força o método anterior."""
    pedido = (os.environ.get("EDITOR_ESTAB_METODO") or "vidstab").strip().lower()
    if pedido == "lk":
        return "lk"
    return "vidstab" if tem_vidstab() else "lk"


def vidstab(n: int, w: int, h: int, fps: float, pega, recebe=None, *, nice: int = 5, optzoom: int = 2) -> list:
    """Estabiliza n quadros BGR uint8 de w x h com o vidstab em 2 passos, por pipe (sem vídeo intermediário em disco; o .trf
    fica numa pasta temporária). `pega(i)` devolve o quadro i (chamado uma vez por passo, em ordem: nada fica todo na RAM);
    `recebe(i, quadro)` recebe cada quadro estabilizado. Sem `recebe`, devolve a lista estabilizada."""
    import threading
    saida_lista: list = []
    if recebe is None:
        recebe = lambda i, q: saida_lista.append(q)        # noqa: E731
    if n < 3:
        for i in range(n):
            recebe(i, pega(i))
        return saida_lista
    pre = (["nice", "-n", str(nice)] if nice else []) + ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2",
                                                         "-filter_threads", filter_threads(), "-f", "rawvideo", "-pix_fmt", "bgr24",
                                                         "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-"]
    with tempfile.TemporaryDirectory(prefix="vidstab_") as td:
        def rodar(nome: str, vf: str, ler_saida: bool) -> None:
            err_f = tempfile.TemporaryFile()
            cmd = pre + ["-vf", vf] + (["-pix_fmt", "bgr24", "-f", "rawvideo", "-"] if ler_saida else ["-f", "null", "-"])
            pr = subprocess.Popen(cmd, cwd=td, stdin=subprocess.PIPE, stdout=subprocess.PIPE if ler_saida else subprocess.DEVNULL,
                                  stderr=err_f)
            falhas: list = []

            def escrever():
                try:
                    for i in range(n):
                        pr.stdin.write(np.ascontiguousarray(pega(i)).tobytes())
                except Exception as e:  # noqa: BLE001 - o leitor vê a falha pelo código de saída/contagem
                    falhas.append(e)
                finally:
                    try:
                        pr.stdin.close()
                    except OSError:
                        pass
            th = threading.Thread(target=escrever, daemon=True)
            th.start()
            lidos, rc, err = 0, None, b""
            try:
                if ler_saida:
                    sz = w * h * 3
                    while lidos < n:
                        b = pr.stdout.read(sz)
                        if len(b) < sz:
                            break
                        recebe(lidos, np.frombuffer(b, np.uint8).reshape(h, w, 3))
                        lidos += 1
                th.join()
                rc = pr.wait()
                err = _cauda(err_f)
            finally:
                if pr.stdout:
                    pr.stdout.close()
                if pr.poll() is None:
                    pr.kill()
                    pr.wait()
                th.join(timeout=5)
                err_f.close()
            if rc != 0 or falhas:
                raise RuntimeError(f"ffmpeg ({nome}) saiu com {rc}: {(falhas or [''])[0]!r} {err[-300:]!r}")
            if ler_saida and lidos != n:
                raise RuntimeError(f"vidstabtransform devolveu {lidos}/{n} quadros")

        # o libvidstab só aceita formato planar (bgr24 aborta em vsFrameAllocate: planes==1): YUV 4:4:4 faixa cheia, ida e
        # volta com a mesma matriz (sem perder croma nem faixa)
        ida, volta = "scale=out_color_matrix=bt709:out_range=pc,format=yuv444p", "scale=in_color_matrix=bt709:in_range=pc"
        rodar("vidstabdetect", f"{ida},{VIDSTAB_DETECT}:result=t.trf", False)
        # teto do corte: deslocamento e giro limitados (o zoom ótimo segue o que foi limitado), no máximo o mesmo +16% do LK
        teto = f"maxshift={max(4, int(VIDSTAB_DESLOC_MAX * min(w, h)))}:maxangle={VIDSTAB_GIRO_MAX}"
        rodar("vidstabtransform", f"{ida},{transform_vidstab(optzoom)}:{teto}:input=t.trf,{VIDSTAB_NITIDEZ},{volta}", True)
    return saida_lista


class Trajetoria:
    """Caminho acumulado (x, y, rot) quadro a quadro, na escala da medição do plano (px da fonte), alimentado aos poucos."""

    def __init__(self, cv2, gw: int, gh: int, gsx: float, gsy: float, corte: float):
        self.cv2, self.gw, self.gh, self.gsx, self.gsy, self.corte = cv2, gw, gh, gsx, gsy, corte
        self.tr, self.prev = [(0.0, 0.0, 0.0)], None

    def add(self, q) -> None:
        cv2 = self.cv2
        g = cv2.resize(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY), (self.gw, self.gh), interpolation=cv2.INTER_AREA)
        if self.prev is not None:
            dx, dy, rot = passo_lk(cv2, self.prev, g)
            self.tr.append((dx * self.gsx, dy * self.gsy, rot))
        self.prev = g

    def caminho(self) -> np.ndarray:
        c = np.array(self.tr, np.float64)
        c[np.hypot(c[:, 0], c[:, 1]) > self.corte] = 0
        return np.cumsum(c, 0)


def escala_entre(cv2, a, b) -> float | None:
    """Escala do afim que leva o quadro a ao b (quanto a estabilização ampliou), em cinza de 360 px."""
    gw = 360
    gh = max(2, int(round(gw * a.shape[0] / a.shape[1])))
    ga = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (gw, gh), interpolation=cv2.INTER_AREA)
    gb = cv2.resize(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (gw, gh), interpolation=cv2.INTER_AREA)
    pts = cv2.goodFeaturesToTrack(ga, 400, 0.006, 8)
    if pts is None or len(pts) < 12:
        return None
    q, st, _ = cv2.calcOpticalFlowPyrLK(ga, gb, pts, None)
    ok = st.ravel() == 1
    if ok.sum() < 8:
        return None
    M, _ = cv2.estimateAffinePartial2D(pts[ok], q[ok], method=cv2.RANSAC, ransacReprojThreshold=1.5)
    return None if M is None else float(math.hypot(M[0, 0], M[1, 0]))


def preto_novo(saida: np.ndarray, fonte: np.ndarray, area: tuple | None = None) -> float:
    """15/12: fração da `area` (x0, y0, x1, y1 em px do quadro; None = o quadro todo) em que a saída do vidstab ficou PRETA
    (preenchimento do crop=black: todos os canais <= PRETO_VIDSTAB) onde a fonte NÃO era preta. Cena escura de verdade não
    conta (a fonte já era preta ali); o banco preto do carro e a camisa preta também não (não são novos)."""
    h, w = saida.shape[:2]
    x0, y0, x1, y1 = area if area else (0, 0, w, h)
    x0, y0 = max(0, int(x0)), max(0, int(y0))
    x1, y1 = min(w, int(x1)), min(h, int(y1))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return 0.0
    s = saida[y0:y1:2, x0:x1:2]
    f = fonte[y0:y1:2, x0:x1:2]
    novo = (s.max(axis=2) <= PRETO_VIDSTAB) & (f.max(axis=2) > PRETO_VIDSTAB + 12)
    return float(novo.mean())


def faixa_preta(saida: np.ndarray, fonte: np.ndarray, area: tuple | None = None) -> tuple[float, int]:
    """15/12 (fechamento da onda 3): o preenchimento preto do vidstab medido NA BEIRA da `area`, em resolução cheia (é por ali que
    ele sempre entra). Devolve (maior fração de preto novo numa linha da beira, maior trecho contínuo de preto novo a partir de um
    canto ao longo da beira, em px). Preto novo = saída <= PRETO_VIDSTAB onde a fonte não era preta (o que a fonte já tinha
    não conta). Faixa de 2 px na lateral: linha com 100%; cunha de giro de 40 px no canto: trecho de 40 px."""
    h, w = saida.shape[:2]
    x0, y0, x1, y1 = area if area else (0, 0, w, h)
    x0, y0 = max(0, int(round(x0))), max(0, int(round(y0)))
    x1, y1 = min(w, int(round(x1))), min(h, int(round(y1)))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return 0.0, 0
    linhas = (saida[y0, x0:x1], saida[y1 - 1, x0:x1], saida[y0:y1, x0], saida[y0:y1, x1 - 1])
    fontes = (fonte[y0, x0:x1], fonte[y1 - 1, x0:x1], fonte[y0:y1, x0], fonte[y0:y1, x1 - 1])
    frac, canto = 0.0, 0
    for s_, f_ in zip(linhas, fontes):
        novo = (s_.max(axis=-1) <= PRETO_VIDSTAB) & (f_.max(axis=-1) > PRETO_VIDSTAB + 12)
        frac = max(frac, float(novo.mean()))
        for ponta in (novo, novo[::-1]):
            corre = int(np.argmin(ponta)) if not ponta.all() else len(ponta)
            canto = max(canto, corre)
    return round(frac, 4), canto


def _estabilizar_vidstab(cv2, buf: "Buffer", idx: np.ndarray, fps: float, gwh: tuple, gs: tuple, corte: float,
                         esc_saida: float, nice: int, *, optzoom: int = 2, area: tuple | None = None,
                         meia_altura_px: float = 960.0) -> dict:
    """Passa os quadros do buffer do plano (em ordem) pelo vidstab e MEDE o tremor que sobrou na imagem estabilizada, com a
    mesma métrica e escala do `jit_antes` (a janela do plano recorta a imagem já ampliada, então a escala é a mesma).
    Em streaming: buffer em disco (plano grande) nunca é aberto inteiro na RAM. Devolve {'buf', 'jit', 'zoom'}.
    15/12 (guarda da regra do dono): também {'preto': maior fração de preto novo dentro de `area` (a área das janelas do plano,
    em px do buffer) num quadro, 'respira': respiração de escala em px na borda (12 amostras de zoom)}."""
    chaves = sorted(buf)
    h, w = buf[chaves[0]].shape[:2]
    pega = lambda i: buf[chaves[i]]                      # noqa: E731
    amostras = set(np.linspace(0, len(chaves) - 1, min(12, len(chaves))).astype(int).tolist())
    traj = Trajetoria(cv2, gwh[0], gwh[1], gs[0], gs[1], corte)
    novo = buf.novo()
    zs = []
    pretos = [0.0]
    faixas = [(0.0, 0)]

    def recebe(i, q):
        traj.add(q)
        src = pega(i)
        if i in amostras:
            z = escala_entre(cv2, src, q)
            if z:
                zs.append(z)
        pretos.append(preto_novo(q, src, area))
        faixas.append(faixa_preta(q, src, area))
        novo[chaves[i]] = q

    try:
        vidstab(len(chaves), w, h, fps, pega, recebe, nice=nice, optzoom=optzoom)
    except BaseException:
        novo.fechar()
        raise
    c = traj.caminho()
    pos = {n: i for i, n in enumerate(chaves)}
    sel = np.array([pos.get(int(n), 0) for n in idx])
    return {"buf": novo, "jit": round(jitter(c[sel], esc_saida), 2), "zoom": round(max([1.0] + zs), 3),
            "preto": round(max(pretos), 4), "respira": respiracao_px(zs, meia_altura_px), "optzoom": optzoom,
            "faixa": max(f for f, _ in faixas), "canto_px": max(k for _, k in faixas)}


def jitter_arquivo(arq: str, largura: int = 360) -> float:
    """Tremor residual de um clipe pronto (px da largura real do clipe), com a mesma métrica do plano: para comparar
    métodos pela imagem que sai, não pela correção prevista."""
    cv2 = _cv2()
    cap = cv2.VideoCapture(str(arq))
    traj, n, esc = None, 0, 1.0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if traj is None:
            h, w = fr.shape[:2]
            esc = w / largura
            traj = Trajetoria(cv2, largura, max(2, int(round(largura * h / w)) // 2 * 2), esc, esc, 0.12 * w)
        traj.add(fr)
        n += 1
    cap.release()
    if traj is None or n < 5:
        return 0.0
    return round(jitter(traj.caminho(), 1.0), 2)


# ---------------------------------------------------------------- cor e acabamento
_LUT: dict = {}


def grade(img, nome: str):
    cv2 = _cv2()
    nome = nome if nome in COR else "neutro"
    if nome not in _LUT:
        c = COR[nome]
        x = np.linspace(0, 1, 256)
        luts = []
        for g in (c["g"][2], c["g"][1], c["g"][0]):          # BGR
            v = np.clip(x * g, 0, 1) ** c["gama"]
            v = v + c["con"] * (v - 0.5) * (1 - (2 * v - 1) ** 2) * 1.6
            v = np.clip((v - c["preto"]) / (1 - c["preto"]), 0, 1)
            luts.append((v * 255 + 0.5).astype(np.uint8))
        s = c["sat"]
        wv = np.array([0.0722, 0.7152, 0.2126])
        Msat = ((1 - s) * np.tile(wv, (3, 1)) + s * np.eye(3)).astype(np.float32)
        _LUT[nome] = (np.stack(luts, 1).reshape(256, 1, 3), Msat, abs(s - 1) < 1e-3)
    lut, Msat, sem_sat = _LUT[nome]
    o = cv2.LUT(img, lut)
    return o if sem_sat else cv2.transform(o, Msat)


_VIG: dict = {}


def vinheta(img):
    h, w = img.shape[:2]
    if (h, w) not in _VIG:
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.hypot((x - w / 2) / (w * 0.80), (y - h / 2) / (h * 0.80))
        _VIG[(h, w)] = (np.clip(1 - 0.34 * np.clip(r - 0.42, 0, None) ** 1.7, 0, 1) * 256).astype(np.uint16)[:, :, None]
    return ((img.astype(np.uint16) * _VIG[(h, w)]) >> 8).astype(np.uint8)


def desfoca(img, caixas: list):
    """Caixas [x0, y0, x1, y1] normalizadas da saída, com um 5o valor opcional: o desfoque (sigma) em px do quadro de 1080
    de largura (padrão 16). Caixas com sigmas diferentes são desfocadas cada uma com o seu."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    por_sigma: dict = {}
    for cx in caixas:
        x0, y0, x1, y1 = cx[:4]
        sig = float(cx[4]) * w / 1080 if len(cx) > 4 and cx[4] else 16.0   # sem o 5o valor: o de sempre (16 px)
        a, b = int(max(0, min(x0, x1)) * w), int(max(0, min(y0, y1)) * h)
        c, d = int(min(1, max(x0, x1)) * w), int(min(1, max(y0, y1)) * h)
        if c > a and d > b:
            por_sigma.setdefault(sig, np.zeros((h, w), np.float32))[b:d, a:c] = 1.0
    out = img
    for sig, mask in por_sigma.items():
        mask = cv2.GaussianBlur(mask, (0, 0), 9)[:, :, None]
        bl = cv2.GaussianBlur(out, (0, 0), max(0.5, sig))
        out = (out * (1 - mask) + bl * mask).astype(np.uint8)
    return out


# ---------------------------------------------------------------- plano
# ---------------------------------------------------------------- pele (15/12)
# Releitura, onda 3: a regra do dono "pele tratada" ganha conserto. Plano em que a pele saiu fora da faixa natural do
# vetorscópio (CR.PELE_FAIXA, 105° a 145°) é girado de volta, SÓ na pele, até 4° para dentro da faixa, quando:
# - a pele foi medida NO ROSTO (YuNet): nos casos reais de 15/12 a máscara de cor de pele do quadro inteiro pegava o cenário (parede
#   vermelha da academia, 53% do quadro; parede bege da loja, 25% a 55%) e todo aviso de pele era a parede (p_2455ef3278 v14 P00
#   conferido no quadro: a pele do rosto estava natural). Sem rosto, nada gira;
# - o look NÃO é escolha de cor da direção (look que dessatura, look que guarda a cor da luz de propósito, como palco e rua à
#   noite, ou look antigo tingido): aí a pele fica como a direção quis;
# - a fonte permite: o giro cabe em PELE_GIRO_MAX e a cor da pele não é a do cenário (a máscara do giro, perto da cor medida no
#   rosto, cobre no máximo PELE_FRACAO_MAX do quadro).
PELE_GIRO_MAX = 20.0       # graus: mais que isso, a "pele" medida não é pele ou a fonte não tem como voltar sem cor falsa
PELE_MARGEM = 4.0          # graus para dentro da faixa (o mínimo que tira do vermelho/verde sem trocar o caráter da luz)
PELE_JANELA = 20.0         # graus em volta da cor medida no rosto que o giro alcança (o resto da imagem não muda)
PELE_FRACAO_MAX = 0.15     # fração do quadro que a máscara do giro pode cobrir (mais que isso, o cenário tem a cor da pele)


def look_de_escolha(look: str | None) -> bool:
    """O look é uma escolha de cor da direção que mexe na pele de propósito?"""
    L = CR.LOOKS.get(look or "")
    if L:
        return bool(L.get("dessatura")) or float(L.get("wb", 1.0)) < 0.4
    c = COR.get(look or "")
    if c:
        return max(abs(g - 1.0) for g in c["g"]) >= 0.05 or float(c["sat"]) < 0.7
    return False


def _angulos_croma(img) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cv2 = _cv2()
    ycc = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    cr, cb = ycc[:, :, 1] - 128.0, ycc[:, :, 2] - 128.0
    return ycc, np.degrees(np.arctan2(cr, cb)) % 360.0, (cr, cb)


def mascara_giro_pele(img, ang_ref: float) -> np.ndarray:
    """Peso 0..1 de cada pixel no giro: pele (faixa YCrCb da casa) com a cor perto da medida no rosto, suavizado."""
    cv2 = _cv2()
    _, ang, _ = _angulos_croma(img)
    dist = np.abs((ang - float(ang_ref) + 180.0) % 360.0 - 180.0)
    peso = np.clip(1.0 - dist / PELE_JANELA, 0.0, 1.0) * (CR.mascara_pele(img) > 0)
    return cv2.GaussianBlur(peso.astype(np.float32), (0, 0), 2.0)


def girar_pele(img, giro: float, ang_ref: float) -> np.ndarray:
    """Gira a matiz da pele `giro` graus no vetorscópio (Cb, Cr), só onde mascara_giro_pele pesa. Luma intacta."""
    cv2 = _cv2()
    if not giro:
        return img
    ycc, _, (cr, cb) = _angulos_croma(img)
    peso = mascara_giro_pele(img, ang_ref)
    if not peso.any():
        return img
    th = np.radians(float(giro)) * peso
    co, si = np.cos(th), np.sin(th)
    ycc[:, :, 2] = cb * co - cr * si + 128.0          # o ângulo é atan2(Cr, Cb): girar de Cb para Cr soma graus
    ycc[:, :, 1] = cb * si + cr * co + 128.0
    return cv2.cvtColor(np.clip(ycc, 0, 255).astype(np.uint8), cv2.COLOR_YCrCb2BGR)


def medir_pele_no_rosto(img, rostos: list | None) -> tuple[dict, bool]:
    """(medição de CR.medir, a pele foi medida no rosto?). CR.medir só restringe aos rostos com >= 30 px de pele dentro deles."""
    med = CR.medir(img, rostos)
    if not rostos or not med.get("pele"):
        return med, False
    peq = CR._peq(img)
    h, w = peq.shape[:2]
    m = CR.mascara_pele(peq) > 0
    dentro = np.zeros_like(m)
    for c in rostos:
        x0, y0, cw, ch = c[:4]
        a, b = int((x0 + cw * 0.2) * w), int((y0 + ch * 0.2) * h)
        c1, d1 = int((x0 + cw * 0.8) * w), int((y0 + ch * 0.8) * h)
        dentro[max(0, b):max(0, d1), max(0, a):max(0, c1)] = True
    return med, bool((m & dentro).sum() >= 30)


def decidir_pele(depois_rosto: dict | None, ancorada: bool, look: str | None, fracao_giro: float | None) -> dict:
    """{"giro": graus (0 = não gira), "motivo"} pela regra do topo. `depois_rosto` = medição do quadro do meio já com a cor,
    `fracao_giro` = fração do quadro que a máscara do giro cobriria."""
    pele = (depois_rosto or {}).get("pele")
    if not pele:
        return {"giro": 0.0, "motivo": "sem pele medida"}
    ang = float(pele["angulo"])
    if CR.pele_ok(pele):
        return {"giro": 0.0, "motivo": "pele na faixa", "angulo": ang}
    if not ancorada:
        return {"giro": 0.0, "motivo": "sem rosto para ancorar a pele (a máscara pode ser o cenário)", "angulo": ang}
    if look_de_escolha(look):
        return {"giro": 0.0, "motivo": f"look {look} é escolha de cor da direção", "angulo": ang}
    lo, hi = CR.PELE_FAIXA
    lado = ((ang - CR.PELE_LINHA + 180.0) % 360.0) - 180.0           # < 0: verde/amarelo demais; > 0: magenta demais
    alvo = lo + PELE_MARGEM if lado < 0 else hi - PELE_MARGEM
    giro = ((alvo - ang + 180.0) % 360.0) - 180.0
    if abs(giro) > PELE_GIRO_MAX:
        return {"giro": 0.0, "motivo": f"a fonte não permite: {abs(giro):.0f}° fora (máximo {PELE_GIRO_MAX:.0f}°)", "angulo": ang}
    if fracao_giro is not None and fracao_giro > PELE_FRACAO_MAX:
        return {"giro": 0.0, "motivo": f"o cenário tem a cor da pele ({fracao_giro * 100:.0f}% do quadro): girar mudaria o cenário",
                "angulo": ang}
    return {"giro": round(giro, 1), "motivo": "pele fora da faixa: girada", "angulo": ang, "alvo": round(alvo, 1)}


def tempos_fonte(p: dict, nf: int, fps: float) -> np.ndarray:
    if p.get("rampa"):
        return np.array([interp_kf(p["rampa"], k / max(1, nf - 1))[0] for k in range(nf)])
    return p["s0"] + np.arange(nf) / fps * float(p.get("vel", 1.0) or 1.0)


def camera_lenta(p: dict) -> bool:
    """Plano em câmera lenta (vel < 0,95, sem rampa): os quadros vizinhos da fonte são misturados, em vez de repetidos."""
    return (not p.get("rampa")) and float(p.get("vel", 1.0) or 1.0) < 0.95


def indices_de_quadro(ts: np.ndarray, inicio: float, fps_fonte: float, nb: int, lento: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Função pura: tempos da fonte de cada quadro do filme (`ts`, s) -> (índice do quadro da fonte, fração para o seguinte).

    `inicio` = offset da fonte + início do vídeo no arquivo; `nb` = quadros na fonte. NÃO usar np.round: ele arredonda meio
    para o par, e um plano que começa em "meio quadro" (s0 = 0,15 s numa fonte de 30 fps dá 4,5) saía 4, 6, 6, 8, 8... = um
    quadro repetido a cada dois, 15 fps aos trancos (achado da auditoria do Super Kal, 19/11). Aqui o meio sobe sempre.
    Em câmera lenta (`lento`) o índice é o de baixo e a fração diz quanto misturar do quadro seguinte; fora dela a fração é 0."""
    pos = (np.asarray(ts, float) - inicio) * fps_fonte
    if lento:
        idx = np.clip(np.floor(pos + 1e-4).astype(int), 0, max(0, nb - 1))
        frac = np.clip(pos - np.floor(pos + 1e-4), 0.0, 1.0)
    else:
        idx = np.clip(np.floor(pos + 0.5 + 1e-4).astype(int), 0, max(0, nb - 1))
        frac = np.zeros(len(idx))
    return idx, frac


CORTE_HIST = 0.35   # distância de Bhattacharyya (HSV 16x8) entre quadros vizinhos do plano: acima disso é corte seco da fonte


def colorizador(cor: str, bal: dict | None, rosto: dict | None = None):
    """A correção de uma cena: look + balanço (biblioteca nova), balanço + look da tabela antiga, ou só o look antigo.
    22/12: `rosto` = a decisão de luz_rosto (exposição que volta e curva das sombras antes do look); None = como sempre."""
    if rosto:
        base, gama = colorizador(cor, LR.balanco_do_rosto(bal, rosto)), float(rosto.get("gama") or 1.0)
        return base if gama >= 1.0 else (lambda img: base(LR.aplicar_curva(img, gama)))
    if _look_novo({"cor": cor, "balanco": bal}):           # biblioteca nova: balanço da cena + look + pele protegida
        return lambda img: CR.aplicar(img, cor, bal)
    if bal:                                                 # look da tabela antiga com primárias medidas
        return lambda img: grade(CR.aplicar_balanco(img, bal), cor)
    return lambda img: grade(img, cor)


SAT_COMP_MAX = 1.4


def com_sat_comp(fn, s):
    """17/12 (onda 12): o plano que a conferência cor_medida mediu mais pálido que a fonte (sem a direção pedir) ganha no EDL
    `sat_comp` (conserto_local.compensar_saturacao): a saturação sobe esse fator DEPOIS do look, com o mesmo peso de luma do
    nó de saturação (a luz do quadro não muda). Sem o campo (ou 1,0), a função de cor fica a mesma e o cache também."""
    try:
        s = float(s or 1.0)
    except (TypeError, ValueError):
        return fn
    if s <= 1.0 + 1e-3:
        return fn
    s = min(SAT_COMP_MAX, s)
    wv = np.array([0.0722, 0.7152, 0.2126])
    M = ((1 - s) * np.tile(wv, (3, 1)) + s * np.eye(3)).astype(np.float32)

    def aplicar(img):
        return _cv2().transform(fn(img), M)
    return aplicar


def histograma_cena(cv2, img):
    """O mesmo histograma HSV da detecção de cena da análise (visao_local), num quadro reduzido."""
    h, w = img.shape[:2]
    peq = cv2.resize(img, (160, max(2, int(h * 160 / max(1, w)))), interpolation=cv2.INTER_AREA)
    hist = cv2.calcHist([cv2.cvtColor(peq, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def pesos_cor_cenas(trocas: list, ts, dist, limiar: float = CORTE_HIST) -> tuple[list, list]:
    """Função pura (03/12, bloco 4). Para cada troca de cena dentro do plano ({s, de}: a análise viu a cena nova no quadro-chave
    `s`; o corte real está depois de `de`, o quadro-chave anterior), o peso 0..1 da correção da cena nova em cada quadro.

    Procura o corte seco entre os quadros do plano com tempo da fonte em (de, s]: o par vizinho de maior `dist(k)` (quadro k-1
    contra k). Passou do `limiar`: a correção troca seca nesse quadro, junto com a imagem. Não achou (a câmera andou de um
    ambiente ao outro, ou o corte ficou antes do início do plano): a correção passa de uma cena à outra ao longo da janela,
    sem pulo de cor no meio do take."""
    ts = np.asarray(ts, float)
    pesos, rel = [], []
    for t in trocas:
        s = float(t["s"])
        de = min(float(t.get("de", s)), s)
        cands = [k for k in range(1, len(ts)) if de < ts[k] <= s + 1e-3 and ts[k - 1] < ts[k]]
        notas = {k: dist(k) for k in cands}
        k_c = max(notas, key=notas.get) if notas else None
        if k_c is not None and notas[k_c] >= limiar:
            w = (ts >= ts[k_c] - 1e-9).astype(float)
            rel.append({"s": s, "corte": "seco", "quadro": int(k_c), "dist": round(float(notas[k_c]), 3)})
        else:
            w = np.clip((ts - de) / (s - de), 0.0, 1.0) if s - de > 1e-3 else (ts >= s).astype(float)
            rel.append({"s": s, "corte": "gradual", "dist": round(float(max(notas.values())), 3) if notas else None})
        pesos.append(w)
    return pesos, rel


def segmento_cor(pesos: list, k: int) -> tuple[int, float]:
    """(cena de base, quanto da cena seguinte misturar) no quadro k. As janelas das trocas não se sobrepõem (cena >= 1 s)."""
    j, mix = 0, 0.0
    for i, w in enumerate(pesos):
        if w[k] >= 1.0 - 1e-6:
            j = i + 1
        else:
            mix = float(w[k]) if w[k] > 1e-6 else 0.0
            break
    return j, mix


def render_plano(p: dict, arq: str, offset: float, saida: str, fmt: dict, nice: int = 5) -> dict:
    """Renderiza um plano em `saida` (.mkv sem perda; .mp4 H.264 crf 14 se o destino for .mp4: a queda sem disco). Roda em
    processo separado (spawn).

    UMA decodificação do 4K (era o custo dominante: ~110 ms/quadro em HEVC 4K): os quadros saem já recortados na região
    de trabalho, a trajetória é medida neles mesmos (cinza reduzido) e ficam num buffer (`Buffer`: RAM, ou cru num arquivo
    temporário se o plano for grande) até a correção ficar pronta. Turbo item 3.
    27/11: JPEG do buffer em 4:4:4 q95; o tmp leva pid e sorteio no nome (dois processos nunca escrevem o mesmo arquivo).
    """
    # 16/12 (fecho da onda 7; revisão: "o filme antigo muda no conserto"): a janela com folga dos dois lados, a correção de escala
    # e a medida da saída valem só para o EDL do contrato da onda 7 (a montagem põe `estab_v` no plano: contrato_estab7)
    estab9 = p.get("estab_v") == ESTAB_MEDIDA               # 22/12: fundo, caminho mais liso que cabe e a melhor saída medida
    estab7 = estab9 or p.get("estab_v") == ESTAB_VERSAO
    cv2 = _cv2()
    t_ini = time.time()
    W, H, FPS = int(fmt.get("w", W_PADRAO)), int(fmt.get("h", H_PADRAO)), float(fmt.get("fps", FPS_PADRAO))
    m = meta(arq)
    if not m.tem_video:
        raise RuntimeError(f"plano {p['id']}: a fonte não tem vídeo ({arq})")
    giro = int(p.get("giro") or 0)
    if giro in (90, 270):                                   # conteúdo de lado: a janela de corte vale na imagem JÁ girada
        import dataclasses
        m = dataclasses.replace(m, w=m.h, h=m.w)
    nf = quadro(p["t1"], FPS) - quadro(p["t0"], FPS)
    if nf <= 0:
        raise RuntimeError(f"plano {p['id']} sem quadros")
    ts = tempos_fonte(p, nf, FPS)
    lento = camera_lenta(p)
    idx, frac = indices_de_quadro(ts, offset + m.start, m.fps, m.nb, lento)
    kf = p.get("enquadre") or [[0, 1.0, 0.5, 0.5], [1, 1.03, 0.5, 0.5]]
    kf = [k if len(k) == 4 else [k[0], k[1], 0.5, 0.5] for k in kf]
    if m.w / m.h > W / H:                                   # janela base 9:16 dentro da fonte (zoom 1)
        bh = float(m.h); bw = bh * W / H
    else:
        bw = float(m.w); bh = bw * H / W
    estab = p.get("estab", "auto")
    medir = estab != "nao" and nf >= 8
    info = {"id": p["id"], "quadros": nf, "jit_antes": None, "jit_depois": None, "zoom_x": 1.0, "estab": False}
    # 02/12: `estab_zoom` FIXA o zoom extra da estabilização (vai pelo LK, sem a escolha automática nem o vidstab). Planos do
    # mesmo take contínuo levam o mesmo valor: antes cada um escolhia o seu (1,00 a 1,19) e o quadro saltava de escala no
    # corte; e em selfie fechado o +16% automático cortava o rosto na borda.
    fixo = p.get("estab_zoom")
    MULTS = ((float(fixo),) if fixo else (1.0, 1.05, 1.10, 1.16)) if medir else (1.0,)
    zs = [k[1] for k in kf]
    zmin, zmax = min(zs), max(zs)
    # 03/12 (bloco 6): trajetória da janela (fonte horizontal seguindo o rosto). Qualquer falha: enquadre fixo de antes + aviso
    traj = p.get("trajeto") or None
    if not traj and p.get("reframe") and p.get("_rostos"):
        try:
            traj, info["reframe"] = RF.para_plano(p, arq, m, ts, offset, fmt, kf, nice,
                                                  pasta_cache=pathlib.Path(saida).parent / "reframe")
        except Exception as e:  # noqa: BLE001 - o reframe nunca derruba o plano
            traj, info["reframe"] = None, {"erro": f"{type(e).__name__}: {str(e)[:200]}", "algo": RF.ALGO}
    cxs = cys = None
    if traj:
        cxs, cys = RF.posicoes(traj, ts)

    def janela(u, mult, k=None):
        z, cx, cy = interp_kf(kf, u)
        if cxs is not None:
            k = int(round(u * (nf - 1))) if k is None else k
            cx, cy = cxs[k], cys[k]
        if estab7:
            return centro_da_janela(cx, cy, bw / z, bh / z, mult, m.w, m.h)
        z *= mult                                          # EDL de antes da onda 7: a conta de sempre (o filme não muda)
        ww, wh = bw / z, bh / z
        return min(max(cx * m.w, ww / 2), m.w - ww / 2), min(max(cy * m.h, wh / 2), m.h - wh / 2), ww, wh

    # região de trabalho: cobre as janelas com zoom 1 + a margem máxima que a estabilização pode usar
    js = [janela(u, 1.0) for u in np.linspace(0, 1, 9)]
    if cxs is not None:                                     # com trajetória: todas as posições, e os dois lados de cada corte
        js += [janela(k / max(1, nf - 1), 1.0, k) for k in range(nf)]
        for c in RF.cortes_do_trajeto(traj):
            if np.any((ts > c["ta"]) & (ts <= c["tb"] + 1e-6)):
                for cx_, cy_ in (c["antes"], c["depois"]):
                    ww_, wh_ = bw / zmin, bh / zmin
                    js.append((min(max(cx_ * m.w, ww_ / 2), m.w - ww_ / 2), min(max(cy_ * m.h, wh_ / 2), m.h - wh_ / 2), ww_, wh_))
    mg = 0.12 * bw if medir else 0.0
    rx0 = int(max(0, min(j[0] - j[2] / 2 for j in js) - mg)) // 2 * 2
    ry0 = int(max(0, min(j[1] - j[3] / 2 for j in js) - mg)) // 2 * 2
    rx1 = min(m.w, int(max(j[0] + j[2] / 2 for j in js) + mg + 2)) // 2 * 2
    ry1 = min(m.h, int(max(j[1] + j[3] / 2 for j in js) + mg + 2)) // 2 * 2
    subir = bool(fmt.get("subir"))                          # master 4K: fonte menor que a saída sobe em lanczos (09/12)
    fz = fator_decodificacao(W, bw, zmax, MULTS[-1], subir)
    if fz > 1.0 + 1e-6:
        info["subida"] = {"fator": round(fz, 3), "metodo": "lanczos", "fonte": [int(m.w), int(m.h)]}
    ww = max(2, int((rx1 - rx0) * fz) // 2 * 2)
    wh = max(2, int((ry1 - ry0) * fz) // 2 * 2)
    fzx, fzy = ww / (rx1 - rx0), wh / (ry1 - ry0)
    # 09/12: plano escuro (p["limpeza"], posto por _a_fazer) ganha a limpeza no formato da fonte, antes da escala/cor
    lz = p.get("limpeza") if isinstance(p.get("limpeza"), dict) else None
    limpa = (filtro_limpeza(lz["forca"]) + ",") if lz and lz.get("forca") else ""
    if limpa:
        info["limpeza"] = {"luz": lz.get("luz"), "forca": lz["forca"], "fonte": lz.get("fonte")}
    f709 = CR.filtro_para_709(CR.cor_da_fonte(arq), m.faixa)   # 01/12: HLG/DV/PQ/BT.2020 -> Rec.709 antes da cor
    if f709:
        info["hdr"] = CR.tipo_hdr(CR.cor_da_fonte(arq))
        vf = f"crop={rx1 - rx0}:{ry1 - ry0}:{rx0}:{ry0},{limpa}scale={ww}:{wh}:flags=lanczos,{f709},scale=in_color_matrix=bt709:in_range=tv"
    else:
        vf = f"crop={rx1 - rx0}:{ry1 - ry0}:{rx0}:{ry0},{limpa}scale={ww}:{wh}:flags=lanczos:{entrada_vf(m)}"
    if giro:
        vf = {90: "transpose=1", 270: "transpose=2", 180: "hflip,vflip"}[giro] + "," + vf

    # 1) decodificação única + trajetória (px da fonte) + buffer
    pad = 12 if medir else 0
    a0 = max(0, int(idx.min()) - pad)
    b0 = min(max(0, m.nb - 1), int(idx.max()) + pad + (1 if lento else 0))
    precisa = set(int(i) for i in idx) | (set(int(i) + 1 for i in idx) if lento else set())
    # 03/12 (bloco 5): RAM, disco cru ou (sem disco) JPEG. O arquivo do buffer em disco já nasce apagado do diretório: numa
    # exceção ele some quando o objeto é coletado; no caminho normal, fecha no fim do plano
    buf = Buffer.escolher(b0 - a0 + 1, ww, wh)
    gw = 360
    gh = max(2, int(round(gw * wh / ww)) // 2 * 2)
    gsx, gsy = (ww / gw) / fzx, (wh / gh) / fzy
    tr = [(0.0, 0.0, 0.0)]
    esc_lk = [0.0]                                          # 16/12: log da escala de cada passo (respiração da fonte)
    jm = janela(0.5, 1.0)                                   # 16/12: o deslocamento é medido no meio da janela (no cinza)
    centro_g = ((jm[0] - rx0) * fzx * gw / ww, (jm[1] - ry0) * fzy * gh / wh)
    rastro = rastro_fundo.RastroFundo(cv2, gw, gh, centro_g) if estab9 and medir else None      # 22/12: o fundo, não quem se mexe
    prev = None
    ult_idx = a0 - 1
    for j, fr in enumerate(ler(arq, m, a0, b0 - a0 + 1, vf, ww, wh, 3, nice=nice)):
        n = a0 + j
        ult_idx = n
        if medir:
            g = cv2.resize(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (gw, gh), interpolation=cv2.INTER_AREA)
            if prev is not None:
                if rastro is not None:
                    rastro.passo(prev, g)
                dx, dy, rot, ls = passo_lk_escala(cv2, prev, g, centro_g if estab7 else None)
                tr.append((dx * gsx, dy * gsy, rot))
                esc_lk.append(ls)
            prev = g
        if n in precisa:
            buf[n] = fr
    if not buf:
        raise RuntimeError(f"plano {p['id']}: nenhum quadro decodificado de {arq}")

    def afim(k, d_, mult_, ox=0.0, oy=0.0):
        """15/12: a afim inversa (A, b) do quadro k de saída para a região lida, com a correção `d_` e o zoom `mult_`. É a
        MESMA conta do laço de quadros abaixo (que a usa), para a guarda conferir o transbordo antes de renderizar."""
        n_ = int(idx[k])
        cx, cy, ww_, wh_ = janela(k / max(1, nf - 1), mult_)
        th = 0.0
        if d_ is not None:
            dd = d_[int(np.clip(n_ - a0, 0, len(d_) - 1))]
            cx = min(max(cx - dd[0], ww_ / 2), m.w - ww_ / 2)
            cy = min(max(cy - dd[1], wh_ / 2), m.h - wh_ / 2)
            th = -dd[2]
            if ds_escala[0] is not None:                   # 16/12: a janela cresce/encolhe o que falta para a escala suave
                ww_ *= math.exp(-float(ds_escala[0][int(np.clip(n_ - a0, 0, len(ds_escala[0]) - 1))]))
        sc = ww_ / W                                       # px de fonte por px de saída
        co, si = math.cos(th), math.sin(th)
        A = np.array([[co * sc * fzx, -si * sc * fzx], [si * sc * fzy, co * sc * fzy]])
        b = np.array([(cx - rx0) * fzx, (cy - ry0) * fzy]) - A @ np.array([W / 2 + ox, H / 2 + oy])
        return A, b, sc

    ds_escala: list = [None]                                # 16/12: correção de escala do LK (None = sem)

    def transbordo(d_, mult_) -> float:
        return max(transbordo_px(*afim(k, d_, mult_)[:2], ww, wh, W, H) for k in range(nf))

    d = None
    mult = 1.0
    if medir and estab9 and len(tr) > 8:
        c8 = np.array(tr, np.float64)                           # o caminho da "e8": passo acima de 12% da largura fica de fora
        c8[np.hypot(c8[:, 0], c8[:, 1]) > 0.12 * m.w] = 0
        c8 = np.cumsum(c8, 0)
        sel = np.clip(idx - a0, 0, len(c8) - 1)
        esc_saida = W / (bw / zmin)
        info["jit_antes"] = round(jitter(c8[sel], esc_saida), 2)
        if estab == "sim" or info["jit_antes"] > 1.5:
            # área das janelas do plano (zoom 1) em px do buffer: preto novo do vidstab ali dentro apareceria no filme
            area = ((min(j[0] - j[2] / 2 for j in js) - rx0) * fzx, (min(j[1] - j[3] / 2 for j in js) - ry0) * fzy,
                    (max(j[0] + j[2] / 2 for j in js) - rx0) * fzx, (max(j[1] + j[3] / 2 for j in js) - ry0) * fzy)
            # a prévia de 540 de largura no tamanho da janela mais fechada do enquadre (como o scale=area da conferência)
            f0 = min(1.0, max(540 / W / max(1e-6, math.hypot(*afim(k, None, 1.0)[0][:, 0])) for k in (0, nf // 2, nf - 1)))
            peq: dict = {"de": None, "q": {}}
            marcas: dict = {}                                   # os gestos da gravação (a 1a medida), impostos às outras saídas

            def transbordo9(d_, ds_, mult_):
                ds_escala[0] = ds_
                return transbordo(d_, mult_)

            def medir9(buf_, d_, ds_, mult_):
                ds_escala[0] = ds_
                if peq["de"] is not buf_:                       # os quadros pequenos em cinza valem para todas as saídas do buffer
                    peq.update(de=buf_, q={})

                def quadro9(k):
                    n = int(idx[k])
                    if n not in peq["q"]:
                        peq["q"][n] = cv2.resize(cv2.cvtColor(buf_[n], cv2.COLOR_BGR2GRAY), None, fx=f0, fy=f0, interpolation=cv2.INTER_AREA)
                    return peq["q"][n]

                def afim9(k):
                    A, b, sc = afim(k, d_, mult_)
                    return A * f0, b * f0, sc
                return medir_saida(cv2, quadro9, afim9, nf, W, H, p, FPS, marcas)

            quebrou: list = []

            def liso(passos, gx=1.0, gy=1.0):
                try:
                    return planejar_lk(caminho_de(passos, gx, gy), sel, lambda x: [janela(k / max(1, nf - 1), x) for k in range(nf)], MULTS,
                                       (m.w, m.h), (W, H), 0.12 * bw, FPS, transbordo9)
                except Exception as e:  # noqa: BLE001 - 22/12: um caminho que não fecha não derruba o filme; ficam as outras saídas
                    log.warning("plano %s: caminho liso não saiu (%s: %s)", p.get("id"), type(e).__name__, str(e)[:160])
                    quebrou.append(f"o caminho liso não saiu ({type(e).__name__}); a estabilização usou as outras saídas")
                    return {"d": None, "ds": None, "mult": 1.0, "previsto": None, "transbordo_px": 0.0, "notas": []}
            # sem fundo que se siga (parede lisa, borrão), o caminho dele é quase todo inventado entre os vizinhos: vale o da imagem
            # inteira. e_1520 de 5 a 8 s: 45 de 89 quadros sem medida, e nenhum LK saía melhor do que a gravação de 27 px
            medidos = sum(x is not None for x in rastro.passos) / len(rastro.passos)
            imagem = [None if k and not any(x) else (*x, e) for k, (x, e) in enumerate(zip(tr, esc_lk))]
            imagem = [None if x is not None and (abs(x[2]) > rastro_fundo.ROT_PASSO_MAX or abs(x[3]) > rastro_fundo.ESCALA_PASSO_MAX) else x
                      for x in imagem]
            lk = liso(rastro.passos, gsx, gsy) if medidos >= RASTRO_MIN else liso(imagem)
            g8 = guarda_lk(c8, sel, bw, bh, zmin, MULTS, W, transbordo)
            ds_escala[0] = None
            if g8["d"] is not None:
                esc8 = _guarda_escala(esc_lk, sel, g8["d"], g8["mult"], ds_escala, transbordo, m.fps, H / 2 * 1080.0 / W)
                g8 = {**g8, "ds": ds_escala[0], "notas": list(g8["notas"]) + ([esc8["nota"]] if esc8.get("nota") else [])}

            def mais():
                out = {"lk_folgado": lk.get("folgado")}
                if medidos >= RASTRO_MIN:
                    out["lk_imagem"] = liso(imagem)
                    out["lk_imagem_folgado"] = out["lk_imagem"].get("folgado")
                return {k: x for k, x in out.items() if x}
            usa_vs = not fixo and (p.get("estab_metodo") or metodo_estab()) == "vidstab"
            buf, d, ds_escala[0], mult, res = escolher_estab(
                buf, {"lk": lk, "e8": g8}, float(fixo or 1.0), medir9,
                (lambda oz: _estabilizar_vidstab(cv2, buf, idx, m.fps, (gw, gh), (gsx, gsy), 0.12 * m.w, esc_saida, nice, optzoom=oz,
                                                 area=area, meia_altura_px=H / 2 * 1080.0 / W)) if usa_vs else None,
                mais=mais, limite_jit=min(info["jit_antes"], g8["jit"] + LK_FOLGA_PX if g8["jit"] is not None else info["jit_antes"]))
            peq.clear()
            info.update(res)
            if quebrou:                                         # a falha vai no plano, não só no log do servidor
                info["aviso_estab"] = "; ".join(x for x in (info.get("aviso_estab"), *dict.fromkeys(quebrou)) if x)
            info["estab_guarda"]["rastro"] = round(medidos, 2)
    elif medir and len(tr) > 8:
        c = np.array(tr, np.float64)
        c[np.hypot(c[:, 0], c[:, 1]) > 0.12 * m.w] = 0          # corte/varrida não é tremor
        c = np.cumsum(c, 0)
        sel = np.clip(idx - a0, 0, len(c) - 1)
        esc_saida = W / (bw / zmin)                              # px de fonte -> px da saída 1080
        info["jit_antes"] = round(jitter(c[sel], esc_saida), 2)
        if estab == "sim" or info["jit_antes"] > 1.5:
            # LK primeiro (só conta, não renderiza): é o plano B e a régua do vidstab. 15/12: com a guarda (suavização mais
            # forte se ainda ondula; só translação se o giro amostraria fora da imagem)
            g = guarda_lk(c, sel, bw, bh, zmin, MULTS, W, transbordo)
            d, mult, jit_lk = g["d"], g["mult"], g["jit"]
            guarda = {"sig": g["sig"], "translacao": g["translacao"], "giro": g["giro"], "transbordo_px": g["transbordo_px"],
                      "notas": list(g["notas"])}
            notas_lk = list(g["notas"])
            metodo = "lk" if fixo else (p.get("estab_metodo") or metodo_estab())
            if metodo == "vidstab":
                # área das janelas do plano (zoom 1) em px do buffer: preto novo ali dentro apareceria no filme
                area = ((min(j[0] - j[2] / 2 for j in js) - rx0) * fzx, (min(j[1] - j[3] / 2 for j in js) - ry0) * fzy,
                        (max(j[0] + j[2] / 2 for j in js) - rx0) * fzx, (max(j[1] + j[3] / 2 for j in js) - ry0) * fzy)
                meia = H / 2 * 1080.0 / W
                try:
                    limite = min(info["jit_antes"], jit_lk + LK_FOLGA_PX if jit_lk is not None else info["jit_antes"])
                    aceito = None
                    for oz in (2, 1):
                        r = _estabilizar_vidstab(cv2, buf, idx, m.fps, (gw, gh), (gsx, gsy), 0.12 * m.w, esc_saida, nice,
                                                 optzoom=oz, area=area, meia_altura_px=meia)
                        info["jit_vidstab"] = r["jit"]
                        # vale se o tremor MEDIDO na saída caiu e não ficou visivelmente (> 1 px) pior que o previsto do LK
                        if r["jit"] >= limite:
                            r["buf"].fechar()
                            info["aviso_estab"] = (f"vidstab deixou {r['jit']} px de tremor (antes {info['jit_antes']}, LK previsto "
                                                   f"{jit_lk}); foi pelo LK")
                            break
                        ruim = []
                        if r["preto"] > PRETO_FRACAO_MAX:
                            ruim.append(f"borda preta em {r['preto'] * 100:.1f}% da área visível")
                        elif r.get("faixa", 0.0) >= FAIXA_LINHA_MIN or r.get("canto_px", 0) >= CANTO_PX:
                            # 15/12 (fechamento da onda 3): faixa fina ou cunha no canto também recusa (nunca borda preta)
                            ruim.append(f"faixa preta na beira ({r.get('faixa', 0.0) * 100:.0f}% de uma linha, {r.get('canto_px', 0)} px no canto)")
                        if r["respira"] > ESCALA_GUARDA_PX:
                            ruim.append(f"zoom respirando {r['respira']:.1f} px")
                        if not ruim:
                            aceito = r
                            break
                        r["buf"].fechar()
                        guarda["notas"].append(f"vidstab optzoom={oz}: " + " e ".join(ruim) + ("; refeito com zoom fixo" if oz == 2 else "; foi pelo LK"))
                    if aceito is not None:
                        buf.fechar()
                        buf, d, mult = aceito["buf"], None, 1.0
                        info.update(estab=True, estab_metodo="vidstab", jit_depois=aceito["jit"], zoom_x=aceito["zoom"], jit_lk_previsto=jit_lk)
                        # o que vale é o vidstab: a guarda do LK (plano B que não foi usado) sai das notas e vai ao lado
                        guarda = {"optzoom": aceito["optzoom"], "respira_px": aceito["respira"], "preto": aceito["preto"],
                                  "notas": [x for x in guarda["notas"] if x not in notas_lk], "lk_plano_b": notas_lk or None}
                except Exception as e:  # noqa: BLE001 - qualquer falha do vidstab cai no método anterior
                    info["aviso_estab"] = f"vidstab falhou ({type(e).__name__}: {str(e)[:200]}); foi pelo LK"
            if not info["estab"] and d is not None:
                info.update(estab=True, estab_metodo="lk", zoom_x=mult, jit_depois=jit_lk)
                if estab7:
                    guarda["escala"] = _guarda_escala(esc_lk, sel, d, mult, ds_escala, transbordo, m.fps, H / 2 * 1080.0 / W)
            if info["estab"] and estab7:
                # 16/12 (onda 7): a MESMA régua da conferência (qa/estab_borda) medida na saída do plano antes de gravar, numa
                # prévia pequena das janelas (sem cor). Com a correção de escala ligada, mede com e sem e fica a melhor.
                try:
                    def med():
                        return medir_saida(cv2, lambda k: buf[int(idx[k])], lambda k: afim(k, d, mult), nf, W, H, p, FPS)
                    ms = med()
                    if ds_escala[0] is not None and ms is not None:
                        salvo, ds_escala[0] = ds_escala[0], None
                        sem = med()
                        if sem is not None and nota_onda(sem) <= nota_onda(ms):
                            guarda["escala"].update(corrigida=0.0, nota="medida na saída, a escala corrigida ficou pior")
                            ms = sem
                        else:
                            ds_escala[0] = salvo
                    if ms is not None:
                        guarda["medido_saida"] = ms
                        if nota_onda(ms) > 1.0:
                            info["aviso_estab"] = ((info.get("aviso_estab") + "; ") if info.get("aviso_estab") else "") + (
                                f"na saída ainda ondula: tremor {ms['tremor_px']} px, escala {ms['escala_px']} px".replace(".", ","))
                except Exception as e:  # noqa: BLE001 - a medida nunca derruba o plano
                    guarda["medido_saida"] = {"erro": f"{type(e).__name__}: {str(e)[:120]}"}
            if info["estab"]:
                info["estab_guarda"] = guarda

    # 2) quadros
    seed = int(hash_obj(p["id"])[:8], 16)
    sacode = np.random.default_rng(seed).uniform(-1, 1, (nf + 8, 2))
    dur_p = nf / FPS
    flashes = [(u * dur_p, du, f) for u, du, f in p.get("flash", []) or []]
    tremores = [(u * dur_p, du, f) for u, du, f in p.get("tremor", []) or []]
    caixas = p.get("desfocar") or []
    # 03/12 (bloco 4): cada cena da fonte dentro do plano leva a correção dela (`cor_cenas`), trocada no corte de verdade
    trocas = sorted(p.get("cor_cenas") or [], key=lambda t: float(t["s"]))
    segs = [(p.get("cor", "neutro"), p.get("balanco"))] + [(t.get("cor", "neutro"), t.get("balanco")) for t in trocas]
    rostos_seg = [p.get("rosto_luz")] + [t.get("rosto_luz") for t in trocas]            # 22/12: a luz que o rosto pediu
    cores_seg = [com_sat_comp(colorizador(c, b, r), p.get("sat_comp")) for (c, b), r in zip(segs, rostos_seg)]   # 17/12 (onda 12): compensação medida
    if any(rostos_seg):
        info["rosto_luz"] = [r for r in rostos_seg if r]
    pesos: list = []                                        # preenchido depois do buffer (o corte é achado nos quadros)

    def colorir(img, k):
        j, mix = segmento_cor(pesos, k)
        o = cores_seg[j](img)
        if mix > 0 and j + 1 < len(cores_seg):              # troca sem corte seco (a câmera andou de um ambiente ao outro)
            o = cv2.addWeighted(o, 1.0 - mix, cores_seg[j + 1](img), mix, 0)
        return o
    k_meio = nf // 2
    antes_depois = None
    mblur = bool(p.get("mblur"))
    disp = sorted(buf)

    def pega(n):
        if n not in buf:                                    # passou do fim do arquivo: o último que existe
            n = disp[-1] if n > disp[-1] else disp[0]
        return buf[n]

    hist_cache: dict = {}

    def hist_de(n):
        if n not in hist_cache:
            hist_cache[n] = histograma_cena(cv2, pega(n))
        return hist_cache[n]

    def dist(k):
        a, b = int(idx[k - 1]), int(idx[k])
        return 0.0 if a == b else float(cv2.compareHist(hist_de(a), hist_de(b), cv2.HISTCMP_BHATTACHARYYA))
    if trocas:
        pesos[:], info["cor_cenas"] = pesos_cor_cenas(trocas, ts, dist)
    if cxs is not None:                                     # 03/12 (bloco 6): o corte seco da janela no quadro exato
        rf = info.setdefault("reframe", {"algo": RF.ALGO, "do_edl": True})
        rf["cortes_quadro"] = RF.refinar(cxs, cys, ts, traj, dist, dicas=p.get("cor_cenas"))
        if RF.alta(m.w, m.h, fmt):                          # 15/12: na vertical, o passo e o passeio são em alturas de janela
            jh = RF.altura_janela(m.w, m.h, fmt, zmin)
            rf["salto_max"] = round(RF.salto_max(cys, jh), 4)
            rf["passeio"] = round(float((np.max(cys) - np.min(cys)) / max(1e-9, jh)), 3)
        else:
            jw = RF.largura_janela(m.w, m.h, fmt, zmin)
            rf["salto_max"] = round(RF.salto_max(cxs, jw), 4)     # maior passo entre quadros, em larguras de janela
            rf["passeio"] = round(float((np.max(cxs) - np.min(cxs)) / max(1e-9, jw)), 3)
    seg_meio = segmento_cor(pesos, k_meio)[0]
    cor_meio, bal_meio = segs[seg_meio]
    # 15/12 (onda 3, pele): o quadro do meio, com a cor, medido NO ROSTO decide o giro de pele do plano (decidir_pele)
    pele_giro, pele_ref, rostos_meio = 0.0, None, None
    try:
        A_, b_, _ = afim(k_meio, d, mult)
        q_meio = cv2.warpAffine(pega(int(idx[k_meio])), np.hstack([A_, b_[:, None]]), (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                borderMode=cv2.BORDER_REPLICATE)
        modelo_r = p.get("_pele_rostos") or p.get("_rostos") or RF.modelo_rostos(None)
        if modelo_r:
            from motor.provedores.visao_local import DetectorRostos
            rostos_meio = [r[:4] for r in DetectorRostos(None, modelo=modelo_r).detectar(q_meio)] or None
        dep = colorir(q_meio, k_meio)
        med_d, ancorada = medir_pele_no_rosto(dep, rostos_meio)
        fr_giro = None
        if med_d.get("pele"):
            fr_giro = float((mascara_giro_pele(dep, med_d["pele"]["angulo"]) > 0.5).mean())
        dec = decidir_pele(med_d, ancorada, cor_meio, fr_giro)
        if dec.get("giro"):
            pele_giro, pele_ref = float(dec["giro"]), float(dec["angulo"])
        if med_d.get("pele") and not CR.pele_ok(med_d["pele"]):
            info["pele"] = {k: v for k, v in dec.items()}
    except Exception as e:  # noqa: BLE001 - a medida de pele nunca derruba o plano
        info["aviso_pele"] = f"{type(e).__name__}: {str(e)[:160]}"
    modo = modo_intermediario(saida)
    ext = INTERMEDIARIOS[modo]["ext"]
    tmp = f"{saida}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp{ext}"
    enc = subprocess.Popen((["nice", "-n", str(nice)] if nice else []) + [
        "ffmpeg", "-nostdin", "-v", "error", "-filter_threads", filter_threads(), "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        *args_intermediario(modo, FPS), tmp], stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        ant = None
        for k in range(nf):
            n = int(idx[k])
            fr = pega(n)
            if lento and frac[k] > 0.02:                    # câmera lenta: mistura com o quadro seguinte
                fr = cv2.addWeighted(fr, float(1 - frac[k]), pega(n + 1), float(frac[k]), 0)
            base = cv2.addWeighted(ant, 0.5, fr, 0.5, 0) if (mblur and ant is not None) else fr
            ant = fr
            tt = k / FPS
            ox = oy = 0.0
            for t0_, du, f in tremores:
                if t0_ <= tt < t0_ + du:
                    e = (1 - (tt - t0_) / du) ** 2
                    ox += sacode[k, 0] * 40 * f * e
                    oy += sacode[k, 1] * 40 * f * e
            A, b, sc = afim(k, d, mult, ox, oy)            # 15/12: a mesma conta que a guarda da estabilização conferiu
            interp = cv2.INTER_LINEAR if sc * fzx >= 0.95 else cv2.INTER_CUBIC
            o = cv2.warpAffine(base, np.hstack([A, b[:, None]]), (W, H), flags=interp | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
            if caixas:
                o = desfoca(o, caixas)
            antes = o if k == k_meio else None
            o = colorir(o, k)
            if pele_giro:
                o = girar_pele(o, pele_giro, pele_ref)
            bl =cv2.GaussianBlur(o, (0, 0), 1.0)
            o = vinheta(cv2.addWeighted(o, 1.18, bl, -0.18, 0))
            if antes is not None:
                antes_depois = (antes, o.copy())
            for t0_, du, f in flashes:
                if t0_ <= tt < t0_ + du:
                    e = f * (1 - (tt - t0_) / du) ** 1.5
                    o = np.clip(o.astype(np.float32) * (1 + e * 0.6) + 255 * e * 0.55, 0, 255).astype(np.uint8)
            enc.stdin.write(o.tobytes())
        enc.stdin.close()
        err = enc.stderr.read().decode(errors="replace")
        if enc.wait() != 0:
            raise RuntimeError(f"plano {p['id']}: encode falhou: {err[-500:]}")
    except BaseException as e:
        # 27/11: plano que quebra no meio não deixa o .tmp no cache (volume de 5 GB)
        if enc.poll() is None:
            enc.kill()
        enc.wait()
        pathlib.Path(tmp).unlink(missing_ok=True)
        # 09/12: o disco do cache acabou no meio do encode. O stdin quebrado (BrokenPipe) esconde a causa, que está no stderr
        # do ffmpeg: sobe como ENOSPC para `_trabalho` refazer o plano em H.264 em vez de derrubar a montagem
        if isinstance(e, Exception) and not sem_espaco(e):
            try:
                cauda = enc.stderr.read()[-2000:] if enc.stderr and not enc.stderr.closed else b""
            except (OSError, ValueError):
                cauda = b""
            if sem_espaco(None, cauda):
                buf.fechar()
                raise OSError(28, f"{SEM_ESPACO} (plano {p['id']}, encode do intermediário)") from None
        buf.fechar()
        raise
    buf.fechar()
    os.replace(tmp, saida)
    # 27/11: fonte que acaba antes do plano sem ser o fim real do arquivo (ult_idx < nb-1) é suspeita de leitura cortada; o
    # clipe serve agora, mas fica marcado e não é reaproveitado pela próxima versão. Fim real do arquivo continua no cache.
    truncado = ult_idx < int(idx.max()) and ult_idx < m.nb - 1
    # 03/12 (bloco 6): reframe que falhou (leitura, memória) deixa o clipe de enquadre fixo para ESTA montagem, sem virar cache:
    # a próxima tenta seguir o rosto de novo, em vez de reaproveitar o fixo para sempre
    rf_erro = (info.get("reframe") or {}).get("erro")
    if truncado or rf_erro:
        marca_truncado(saida).write_text(f"{ult_idx}/{int(idx.max())}" if truncado else f"reframe: {rf_erro}")
    else:
        marca_truncado(saida).unlink(missing_ok=True)
    if antes_depois is not None:
        try:                                                # é só revisão: falha aqui nunca derruba o plano pronto
            info["cor"] = gravar_antes_depois(saida, {**p, "cor": cor_meio, "balanco": bal_meio, "rosto_luz": rostos_seg[seg_meio]}, *antes_depois, rostos=rostos_meio,
                                              pele=info.get("pele"))
        except Exception as e:  # noqa: BLE001
            info["aviso_cor"] = f"{type(e).__name__}: {e}"
    info["ms_quadro"] = round((time.time() - t_ini) * 1000 / nf, 1)
    info["janela_trabalho"] = [ww, wh]
    info["buffer"] = buf.modo
    if getattr(buf, "motivo", None):
        info["aviso_buffer"] = f"buffer JPEG q95 (com perda): {buf.motivo}"
    info["intermediario"] = INTERMEDIARIOS[modo]["codec"]
    if ult_idx < int(idx.max()):
        info["aviso"] = f"fonte acabou no quadro {ult_idx}; segurou o último"
        info["congelado_q"] = int(idx.max()) - ult_idx          # 27/11: vai ao relatório da montagem, não fica calado
        info["truncado"] = truncado
    return info


SUFIXO_CENA = "~cena"
CHAVES_FUNDO = ("fonte", "s0", "vel", "rampa", "enquadre", "estab", "cor", "balanco", "cor_cenas", "desfocar")


def id_cena(pid: str) -> str:
    """Id do clipe de FUNDO de um plano com `cena` (pessoa dentro da cena) no resultado de `renderizar`."""
    return f"{pid}{SUFIXO_CENA}"


def plano_de_fundo(p: dict) -> dict | None:
    """01/12 (pessoa dentro da cena): o fundo de `p["cena"]` vira um plano comum (mesmo render, mesma cor, mesma estabilização,
    mesmo cache), do MESMO tamanho no filme (t0..t1 do plano da fala). None sem cena."""
    fundo = (p.get("cena") or {}).get("fundo") if isinstance(p.get("cena"), dict) else None
    if not fundo or not fundo.get("fonte"):
        return None
    q = {k: fundo[k] for k in CHAVES_FUNDO if k in fundo}
    q.setdefault("vel", 1.0)
    return {**q, "id": id_cena(p["id"]), "t0": p["t0"], "t1": p["t1"]}


def chave_plano(p: dict, assinatura: list, fmt: dict) -> str:
    # "cena" não muda a imagem do plano da fala (o fundo é outro clipe, com chave própria): fora da chave
    # 03/12 (bloco 6): "seguir" sozinho não muda a imagem (o que muda é "reframe", posto por com_reframe só na fonte horizontal
    # com detector, ou o "trajeto" do EDL); "_rostos" é o caminho do modelo, só para o processo do plano
    q = {k: v for k, v in p.items() if k not in ("bloco", "som_direto_db", "janela", "cena", "seguir", "_rostos", "_pele_rostos")}
    q["t1"] = round(p["t1"] - p["t0"], 4)
    q.pop("t0", None)
    if isinstance(q.get("limpeza"), dict):                  # 09/12: só o que muda a imagem (de onde veio a luz, não)
        q["limpeza"] = [q["limpeza"].get("algo"), q["limpeza"].get("forca")]
    # 16/12 (fecho da onda 7): a estabilização nova entra na chave pelo próprio plano (`estab_v`, posto pela montagem só no EDL
    # do contrato da onda 7, origem.estab_onda7): o EDL de antes (e o conserto dele) fica com a chave e o filme de sempre.
    cor = p.get("cor", "neutro")
    # 03/12: as cenas seguintes do plano (cor_cenas) já entram pelo `q`; a definição dos looks delas também. Sem cor_cenas, a
    # chave fica a mesma de antes (o cache dos planos que não atravessam cena não é refeito)
    mais = [[CR.LOOKS.get(t.get("cor")) or COR.get(t.get("cor"), COR["neutro"]) for t in p["cor_cenas"]], CR.VERSAO] if p.get("cor_cenas") else []
    if _look_novo(p) or p.get("balanco"):
        return hash_obj(q, assinatura, fmt, CR.LOOKS[cor] if _look_novo(p) else COR.get(cor, COR["neutro"]), CR.VERSAO, VERSAO, *mais)
    return hash_obj(q, assinatura, fmt, COR.get(cor, COR["neutro"]), VERSAO, *mais)


def com_metodos(p: dict, arq: str) -> dict:
    """01/12: o que muda a imagem sem estar no EDL entra no plano (e portanto na chave do cache): o método de estabilização
    (só quando estabiliza; 'lk' é o de antes e não muda a chave) e a conversão HDR -> Rec.709 (só fonte HDR/BT.2020)."""
    extra = {}
    if p.get("estab", "auto") != "nao" and not p.get("estab_metodo"):
        metodo = metodo_estab()
        if metodo != "lk":
            extra["estab_metodo"] = metodo
    hdr = CR.assinatura_hdr(CR.cor_da_fonte(arq))
    if hdr:
        extra["hdr"] = hdr
    return {**p, **extra} if extra else p


def com_reframe(p: dict, arq: str, fmt: dict, rostos: str | None) -> tuple[dict, str | None]:
    """03/12 (bloco 6): (plano, estado). Plano `seguir: "rosto"` sem `trajeto` no EDL, com fonte mais larga que a saída:
    - com o YuNet no disco, ganha `reframe` (algoritmo + detector: entra na chave do cache) e `_rostos` (fora da chave);
    - sem o modelo, fica como antes (enquadre fixo), estado "sem_detector" (a montagem avisa);
    - EDITOR_REFRAME=0, estado "desligado". Plano vertical, sem `seguir` ou com trajeto pronto: estado None, nada muda."""
    if p.get("seguir") != "rosto" or p.get("trajeto"):
        return p, None
    try:
        m = meta(arq)
    except Exception:  # noqa: BLE001 - sem meta não há como decidir: segue como antes
        return p, None
    w, h = (m.h, m.w) if int(p.get("giro") or 0) in (90, 270) else (m.w, m.h)
    # 15/12 (item 11): fonte mais ALTA que a saída (o 9:16 do celular num filme 4:5, 1:1 ou 16:9) também segue o rosto, na
    # vertical. Antes só a fonte larga seguia, e a janela do 4:5 ficava parada onde o resolvedor pôs.
    ex = RF.eixo(w, h, fmt) if m.tem_video else None
    if ex is None:
        return p, None
    if not RF.ativo():
        return p, "desligado"
    if not rostos:
        return p, "sem_detector"
    return {**p, "reframe": f"{RF.ALGO_Y if ex == 'y' else RF.ALGO}:yunet", "_rostos": rostos}, "seguindo"


def _look_novo(p: dict) -> bool:
    """Look da biblioteca nova. 'neutro' e 'palco' existem também na tabela antiga: sem balanço medido, o plano é de
    EDL antigo e continua no caminho (e na chave de cache) de antes."""
    cor = p.get("cor", "neutro")
    return cor in CR.LOOKS and (cor not in COR or bool(p.get("balanco")))


def gravar_antes_depois(saida: str, p: dict, antes, depois, rostos: list | None = None, pele: dict | None = None) -> dict:
    """Quadro do meio do plano antes e depois da cor (540x960) + medição dos dois, ao lado do clipe no cache.
    15/12: com `rostos` (caixas do YuNet no quadro do meio), a pele é medida NO ROSTO e o sidecar diz `pele_ancora` ("rosto" ou
    "quadro": a conferência cor_medida só acusa pele medida no rosto); `pele` = a decisão do giro (decidir_pele)."""
    cv2 = _cv2()
    base = base_clipe(saida)
    for nome, img in (("antes", antes), ("depois", depois)):
        peq = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)
        tmp = f"{base}.{nome}.{os.getpid()}.tmp.jpg"
        if not cv2.imwrite(tmp, peq, [cv2.IMWRITE_JPEG_QUALITY, 86]):
            raise OSError(f"não gravou {nome}.jpg")
        os.replace(tmp, f"{base}.{nome}.jpg")
    (m_a, anc_a), (m_d, anc_d) = medir_pele_no_rosto(antes, rostos), medir_pele_no_rosto(depois, rostos)
    info = {"look": p.get("cor", "neutro"), "look_nome": (CR.LOOKS.get(p.get("cor", "")) or {}).get("nome", p.get("cor", "neutro")),
            "balanco": p.get("balanco"), "antes": m_a, "depois": m_d, "versao": CR.VERSAO,
            "pele_ancora": "rosto" if (anc_a and anc_d) else "quadro", "look_de_escolha": look_de_escolha(p.get("cor"))}
    if pele:
        info["pele_giro"] = pele
    if p.get("rosto_luz"):
        info["rosto_luz"] = p["rosto_luz"]
    import json
    tmp = pathlib.Path(f"{base}.cor.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f"{base}.cor.json")
    return info


def ler_antes_depois(arquivo: str) -> dict | None:
    """Sidecar de cor de um clipe do cache (existe para clipes renderizados desde a cor c1)."""
    import json
    base = base_clipe(arquivo)
    j = pathlib.Path(f"{base}.cor.json")
    if not j.exists() or not pathlib.Path(f"{base}.antes.jpg").exists() or not pathlib.Path(f"{base}.depois.jpg").exists():
        return None
    try:
        info = json.loads(j.read_text(encoding="utf-8"))
    except ValueError:
        return None
    info["antes_jpg"], info["depois_jpg"] = f"{base}.antes.jpg", f"{base}.depois.jpg"
    return info


def _trabalho(args):
    """Um plano, no processo do pool (ou em série). `args` = (p, arq, offset, saida, fmt, nice); `p["_resto_mb"]` (fora da
    chave do cache, posto por `com_resto`) = o que os intermediários ainda vão gravar a partir deste plano.
    09/12 (revisão 03/12, item 4): plano sem perda que não cabe mais no orçamento (o que ainda falta gravar + reserva) vai
    direto para o H.264; ENOSPC no meio do intermediário sem perda não derruba a montagem: o parcial já saiu (render_plano
    apaga o .tmp), o plano é refeito em H.264 crf 14 e o motivo volta em `queda_disco` (e no `aviso` do plano)."""
    p, arq, off, saida, fmt, nice = args
    resto = float(p.get("_resto_mb") or 0.0)
    p = {k: v for k, v in p.items() if k != "_resto_mb"}
    _RESTO.update(mb=resto, cache=str(pathlib.Path(saida).parent))
    queda = None
    try:
        if modo_intermediario(saida) == SEM_PERDA:
            queda = nao_cabe_sem_perda(saida, resto)
        if queda is None:
            try:
                return render_plano(p, arq, off, saida, fmt, nice)
            except Exception as e:  # noqa: BLE001
                if modo_intermediario(saida) != SEM_PERDA or not sem_espaco(e):
                    raise
                queda = f"o disco do cache encheu no meio do intermediário sem perda ({str(e)[:160]}): plano refeito em H.264 crf 14"
        # fora do except: o traceback (e o buffer em disco preso nele) já foi solto antes de refazer
        import gc
        gc.collect()
        alt = destino_h264(saida)
        fps = float(fmt.get("fps", FPS_PADRAO))
        _RESTO["mb"] = max(0.0, resto - mb_intermediario(quadro(p["t1"], fps) - quadro(p["t0"], fps), fmt, SEM_PERDA))
        info = render_plano(p, arq, off, alt, fmt, nice)
        info["arquivo"], info["queda_disco"] = alt, queda
        info["aviso"] = "; ".join(x for x in (info.get("aviso"), queda) if x)
        return info
    except Exception as e:  # noqa: BLE001 - devolve o erro ao processo pai
        out = {"id": p["id"], "erro": f"{type(e).__name__}: {e}"}
        if sem_espaco(e):
            out["sem_espaco"] = True
        return out


OOM_FILHO = "800"


def _filho_de_plano(paralelos: int = 1) -> None:
    """initializer do pool de planos. 27/11: o filho (e o ffmpeg que ele abre, que herda) fica em 800 no oom_score_adj; num
    aperto de memória o kernel mata um plano, que se refaz, e nunca o worker, a API ou o site (o `wait -n` do iniciar.sh
    derrubaria o contêiner inteiro). Subir o próprio valor não exige privilégio; o ouvido fino fica em 1000 e morre antes.
    `paralelos`: quantos planos o pool roda juntos (o buffer em disco de cada um conta só com a sua parte do espaço livre)."""
    global _PARALELOS
    _PARALELOS = max(1, int(paralelos or 1))
    try:
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write(OOM_FILHO)
    except OSError:
        pass


def _pool(n: int):
    import concurrent.futures as cf
    import multiprocessing as mp
    return cf.ProcessPoolExecutor(max_workers=n, mp_context=mp.get_context("spawn"), initializer=_filho_de_plano,
                                  initargs=(n,))


def _transitorio(erro: str) -> bool:
    """Erro de recurso do momento (leitor cortado, falta de thread ou memória): vale refazer mesmo sem pool."""
    e = (erro or "").lower()
    return any(x in e for x in ("leitura truncada", "nenhum quadro decodificado", "resource temporarily unavailable",
                                "cannot allocate memory"))


def _pronto(destino: str) -> bool:
    return os.path.exists(destino) and not marca_truncado(destino).exists()


def _limpa_tmp(destino: str) -> None:
    """.tmp.mp4/.tmp.mkv que um filho morto deixou pela metade no cache."""
    d = pathlib.Path(destino)
    for t in d.parent.glob(d.name + ".*tmp.m[kp][v4]"):
        t.unlink(missing_ok=True)


def renderizar(edl: dict, fontes: Fontes, cache: pathlib.Path, *, workers: int = 2, nice: int = 5,
               ids: set | None = None, janela: tuple[float, float] | None = None, progresso=None,
               estatisticas: dict | None = None, rostos: str | None = None) -> dict:
    """Renderiza os planos que faltam no cache. Devolve {id: {'arquivo', 'info', 'cache'}}.
    `estatisticas` (opcional) recebe quedas do pool, planos refeitos e os pools usados, para o relatório da montagem.
    03/12 (bloco 5): e `intermediario` ({modo, codec, motivo?}): sem perda por padrão; H.264 só sem disco ou forçado."""
    cache.mkdir(parents=True, exist_ok=True)
    est = estatisticas if estatisticas is not None else {}
    est.update(quedas_pool=0, refeitos=0, pools=[])
    fmt = edl.get("formato", {"w": W_PADRAO, "h": H_PADRAO, "fps": FPS_PADRAO})
    _, faltam = _a_fazer(edl, fontes, cache, ids=ids, janela=janela, nice=nice, tocar=False, rostos=rostos)
    fps = float(fmt.get("fps", FPS_PADRAO))
    quadros = sum(max(0, quadro(t[0]["t1"], fps) - quadro(t[0]["t0"], fps)) for t in faltam)
    esc = escolher_intermediario(quadros, fmt, cache)
    est["intermediario"] = esc
    res, tarefas = _a_fazer(edl, fontes, cache, ids=ids, janela=janela, nice=nice, tocar=True, modo=esc["modo"], rostos=rostos)
    if any(v.get("reframe") for v in res.values()):
        RF.limpar(cache / "reframe")
    if tarefas:
        _renderizar_tarefas(com_resto(tarefas), res, workers, est, progresso)
        quedas = [{"id": k, "motivo": v["info"]["queda_disco"]} for k, v in res.items() if (v.get("info") or {}).get("queda_disco")]
        if quedas:                                          # 09/12: vai ao relatório da montagem (intermediario.escolha)
            esc = est["intermediario"] = {**esc, "quedas_disco": quedas}
            esc.setdefault("motivo", f"o disco do cache encheu no meio da montagem: {len(quedas)} plano(s) refeito(s) em H.264 crf 14")
    return res


def com_resto(tarefas: list) -> list:
    """09/12: o plano de cada tarefa ganha `_resto_mb`, o que os intermediários ainda vão gravar a partir dela (ela incluída), em MB, para o
    orçamento do buffer e do próprio intermediário (`_trabalho`). Em série é exato; no pool, o que os planos anteriores ainda
    em curso gravam cabe na reserva e na folga do fator 0,7."""
    mbs = []
    for t in tarefas:
        p, fmt = t[0], t[4]
        fps = float(fmt.get("fps", FPS_PADRAO))
        mbs.append(mb_intermediario(max(0, quadro(p["t1"], fps) - quadro(p["t0"], fps)), fmt, modo_intermediario(t[3])))
    return [({**t[0], "_resto_mb": round(sum(mbs[i:]), 1)}, *t[1:]) for i, t in enumerate(tarefas)]


def pendentes(edl: dict, fontes: Fontes, cache: pathlib.Path, *, janela: tuple[float, float] | None = None,
              rostos: str | None = None) -> int:
    """02/12: quantos clipes `renderizar` ainda vai fazer (0 na reedição com tudo no cache). A montagem usa para dividir o
    orçamento de pids entre os planos e o Chromium do overlay. Não toca no cache."""
    return len(_a_fazer(edl, fontes, cache, janela=janela, tocar=False, rostos=rostos)[1])


def _destino(cache: pathlib.Path, h: str, modo: str) -> pathlib.Path:
    """Clipe do cache para a chave h. Sem perda (.mkv) sempre serve; o H.264 antigo (.mp4) só serve quando a montagem está na
    queda H.264: no caminho padrão ele é refeito sem perda (senão o filme passaria por duas codificações)."""
    sem = cache / f"{h}{INTERMEDIARIOS[SEM_PERDA]['ext']}"
    if modo == SEM_PERDA or _pronto(str(sem)):
        return sem
    return cache / f"{h}{INTERMEDIARIOS[H264]['ext']}"


def _lista_de_planos(edl: dict, ids: set | None = None, janela=None) -> list:
    """Todos os clipes que o filme pede: os planos, o fundo da pessoa dentro da cena e o que passa dentro da janela_tela."""
    lista = []
    for p in edl["planos"]:
        if ids and p["id"] not in ids:
            continue
        if janela and (p["t1"] <= janela[0] or p["t0"] >= janela[1]):
            continue
        fundo = plano_de_fundo(p)
        lista.append({k: v for k, v in p.items() if k != "cena"} if "cena" in p else p)
        if fundo is not None:                               # pessoa dentro da cena: o fundo é renderizado como mais um plano
            lista.append(fundo)
    from motor.etapas.montagem import efeitos as EFE
    for e in edl.get("efeitos") or []:                      # 17/12 (onda 11): o que passa DENTRO da janela_tela, plano comum
        q = EFE.plano_da_janela(e)
        if q is None or (ids and q["id"] not in ids and e.get("plano") not in ids):
            continue
        if janela and (q["t1"] <= janela[0] or q["t0"] >= janela[1]):
            continue
        lista.append(q)
    return lista


def registrar_luz_rosto(edl: dict, fontes: Fontes, rostos: str | None, *, cache: pathlib.Path | None = None, nice: int = 5) -> dict | None:
    """22/12: decide UMA vez por EDL a exposição pedida pelo rosto (luz_rosto) e grava em `edl.origem.rosto_luz`; o render e o
    master 4K leem a mesma decisão. `rostos` = caminho do YuNet; sem ele nada muda."""
    return LR.registrar(edl, _lista_de_planos(edl), fontes, rostos, pasta=(cache / "luz_rosto") if cache else None, nice=nice)


def _a_fazer(edl: dict, fontes: Fontes, cache: pathlib.Path, *, ids: set | None = None, janela=None, nice: int = 5,
             tocar: bool = True, modo: str = SEM_PERDA, rostos: str | None = None) -> tuple[dict, list]:
    """(resultado com os clipes do cache, tarefas dos que faltam): a mesma conta de chave de sempre."""
    fmt = edl.get("formato", {"w": W_PADRAO, "h": H_PADRAO, "fps": FPS_PADRAO})
    res, tarefas = {}, []
    medir_estab = {str(x) for x in ((edl.get("origem") or {}).get("medir_estab") or [])}   # 17/12 (onda 12)
    lista = _lista_de_planos(edl, ids, janela)
    for p in lista:
        arq = str(fontes.video(p["fonte"]))
        giro = fontes.giro(p["fonte"]) if hasattr(fontes, "giro") else 0
        if giro:
            p = {**p, "giro": giro}                         # entra na chave do cache: o clipe girado nunca é o de antes
        p = LR.no_plano(edl, com_metodos(p, arq))            # 22/12: a luz que o rosto pediu (registrar_luz_rosto)
        p, estado_rf = com_reframe(p, arq, fmt, rostos)
        # 09/12: limpeza de imagem no escuro. A decisão gravada no EDL (montagem.registrar_limpeza) vale; sem ela (montar
        # chamado direto), decide aqui pela mesma régua. Entra no plano e, portanto, na chave do cache
        registrado, lz = _limpeza_registrada(edl, p["id"])
        if not registrado:
            try:
                lz = limpeza_do_plano(p, fontes, nice=nice)
            except Exception:  # noqa: BLE001 - medida que falha: plano sem limpeza, como antes
                lz = None
        if lz:
            p = {**p, "limpeza": lz}
        ev = versao_estab(edl, p) if p.get("estab") in ("sim", "auto") else None
        if ev:
            p = {**p, "estab_v": ev}                        # 16/12 (onda 7) e 22/12: a versão da estabilização entra na chave
        h = chave_plano(p, fontes.assinatura(p["fonte"]), fmt)
        destino = _destino(cache, h, modo)
        pronto = _pronto(str(destino))
        reg = ler_registro_estab(destino) if pronto else None
        if pronto and reg is None and refazer_sem_registro(p, medir_estab):
            pronto = False                                  # 17/12 (onda 12): cache sem registro de estabilização é refeito e medido
        res[p["id"]] = {"arquivo": str(destino), "cache": pronto, "info": ({"id": p["id"], **reg} if reg else None),
                        **({"reframe": estado_rf} if estado_rf else {}),
                        **({"limpeza": {k: lz[k] for k in ("luz", "forca", "fonte") if k in lz}} if lz else {})}
        if pronto:
            if tocar:
                os.utime(destino)
            continue
        # 15/12: o caminho do YuNet vai ao processo do plano para medir a pele no rosto (fora da chave do cache, como `_rostos`)
        tarefas.append(({**p, "_pele_rostos": rostos} if rostos else p, arq, fontes.offset(p["fonte"]), str(destino), fmt, nice))
    return res, tarefas


def _renderizar_tarefas(tarefas: list, res: dict, workers: int, est: dict, progresso) -> None:
    if tarefas:
        import concurrent.futures.process as cfp
        erros, feitos = [], set()

        def receber(info):
            feitos.add(info["id"])
            if "erro" in info:
                erros.append(info)
            else:
                _aceitar(res, info)
            if progresso:
                progresso(len(feitos) / len(tarefas), f"Planos: {len(feitos)}/{len(tarefas)} renderizados")

        pendentes, n_pool, em_pool = list(tarefas), workers, False
        while pendentes:
            if n_pool <= 1 or len(pendentes) == 1:
                for info in map(_trabalho, pendentes):
                    receber(info)
                break
            em_pool = True
            est["pools"].append(min(n_pool, len(pendentes)))
            ex = _pool(min(n_pool, len(pendentes)))
            try:
                for info in ex.map(_trabalho, pendentes):
                    receber(info)
                pendentes = []
            except cfp.BrokenProcessPool:
                # 27/11: um filho morto pelo OOM quebrava o pool inteiro e derrubava a montagem (2 a 3 min refeitos). Agora
                # o que não voltou e não chegou ao cache vai para um pool menor e, se cair de novo, para a série.
                est["quedas_pool"] += 1
                sobra = []
                for t in pendentes:
                    if t[0]["id"] in feitos:
                        continue
                    _limpa_tmp(t[3])
                    _limpa_tmp(destino_h264(t[3]))
                    if _pronto(t[3]):                       # terminou no filho, mas o resultado não voltou: já está no cache
                        res[t[0]["id"]]["cache"] = True
                    elif modo_intermediario(t[3]) == SEM_PERDA and _pronto(destino_h264(t[3])):   # 09/12: idem, na queda
                        res[t[0]["id"]].update(cache=True, arquivo=destino_h264(t[3]))
                    else:
                        sobra.append(t)
                pendentes = sobra
                n_pool = max(1, workers - 1) if est["quedas_pool"] == 1 else 1
            finally:
                ex.shutdown()
        # 27/11 (Bastidores Super Kal, .MOV de 640 MB e 1,1 GB em 4K): com 3 leitores de 4K ao mesmo tempo a memória acaba e
        # o leitor volta vazio ou cortado; a montagem caía e só passava na 2a ou 3a tentativa do job. Os planos que falharam
        # no paralelo são refeitos aqui, UM POR VEZ, antes de dar erro; em série, só os de falta de recurso.
        de_novo_ids = {e["id"] for e in erros if em_pool or _transitorio(e["erro"])}
        if de_novo_ids:
            por_id = {t[0]["id"]: t for t in tarefas}
            erros = [e for e in erros if e["id"] not in de_novo_ids]
            for info in map(_trabalho, [por_id[i] for i in por_id if i in de_novo_ids]):
                est["refeitos"] += 1
                if "erro" in info:
                    erros.append(info)
                else:
                    _aceitar(res, info)
        cheios = [e for e in erros if e.get("sem_espaco")]
        if cheios:                                          # 09/12: nem o H.264 coube: para com a frase do disco
            raise _disco_cheio(tarefas, cheios)
        if erros:
            raise RuntimeError("planos com erro: " + "; ".join(f"{e['id']}: {e['erro']}" for e in erros[:5]))


def _aceitar(res: dict, info: dict) -> None:
    """Resultado de um plano: o info e, na queda H.264 por falta de disco, o clipe .mp4 no lugar do .mkv."""
    r = res[info["id"]]
    r["info"] = info
    if info.get("arquivo"):
        r["arquivo"] = info["arquivo"]
    gravar_registro_estab(r["arquivo"], info)


# 17/12 (onda 12, prova do filme 1 v36: "29 plano(s) vindo(s) do cache sem registro de estabilização (não medidos)"): o registro
# da estabilização (estab, método, tremor depois, zoom) ia só no info do plano renderizado agora. O clipe que voltava do cache
# chegava sem ele e a conferência estab_borda não media o plano "auto". Agora o registro fica num sidecar ao lado do clipe
# (`<base>.estab.json`) e volta junto do cache; o clipe "auto" do cache SEM o sidecar (cache de antes desta onda) que o conserto
# mandou medir (`origem.medir_estab`) é refeito uma vez, estabilizado e medido, em vez de passar sem medir
# (EDITOR_ESTAB_SEM_REGISTRO=0 volta ao de antes).
CAMPOS_REGISTRO_ESTAB = ("estab", "estab_metodo", "jit_antes", "jit_depois", "zoom_x", "jit_vidstab", "aviso_estab", "estab_guarda")


def _sidecar_estab(arquivo: str) -> pathlib.Path:
    return pathlib.Path(f"{base_clipe(arquivo)}.estab.json")


def gravar_registro_estab(arquivo, info: dict) -> None:
    if not arquivo or not isinstance(info, dict) or "estab" not in info:
        return
    try:
        import json
        reg = {k: info[k] for k in CAMPOS_REGISTRO_ESTAB if k in info}
        j = _sidecar_estab(str(arquivo))
        tmp = j.with_name(j.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, j)
    except Exception:  # noqa: BLE001 - o sidecar é registro; nunca derruba a montagem
        pass


def ler_registro_estab(arquivo) -> dict | None:
    try:
        import json
        j = _sidecar_estab(str(arquivo))
        return json.loads(j.read_text(encoding="utf-8")) if j.exists() else None
    except Exception:  # noqa: BLE001
        return None


def refazer_sem_registro(p: dict, medir: set | None = None) -> bool:
    """O clipe do cache sem registro de estabilização é refeito (e medido)? Só o plano "auto" (o "sim" a conferência mede pelo EDL)
    que o conserto mandou medir (`origem.medir_estab`, a lista que a conferência estab_borda deu como "sem registro"): o resto do
    cache vale como sempre (refazer tudo o que veio de antes desta onda custaria a montagem inteira de novo)."""
    return (p.get("estab", "auto") == "auto" and p.get("id") in (medir or set())
            and os.environ.get("EDITOR_ESTAB_SEM_REGISTRO", "1") != "0")


def _disco_cheio(tarefas: list, cheios: list):
    """disco.DiscoCheio ("disco cheio: liberei 0,0 GB, faltam X GB"): o que os planos que não couberam pedem em H.264 mais a
    reserva, menos o livre do disco do cache agora."""
    from motor import disco as DISCO
    por_id = {t[0]["id"]: t for t in tarefas}
    precisa = reserva_disco_mb()
    for e in cheios:
        t = por_id.get(e["id"])
        if t is not None:
            fps = float(t[4].get("fps", FPS_PADRAO))
            precisa += mb_intermediario(max(0, quadro(t[0]["t1"], fps) - quadro(t[0]["t0"], fps)), t[4], H264)
    livre = livre_mb(pathlib.Path(tarefas[0][3]).parent) if tarefas else None
    falta = max(0.1 * DISCO.GB, (precisa - (livre or 0.0)) * 1e6)
    erro = DISCO.DiscoCheio("montagem", 0, int(falta))
    erro.planos = [e["id"] for e in cheios]
    return erro


def limpar_cache(cache: pathlib.Path, limite_mb: int) -> int:
    """Apaga os clipes mais antigos (por uso) até o cache caber no limite. Devolve bytes apagados."""
    if not cache.exists():
        return 0
    # 03/12 (bloco 5): .mkv sem perda e .mp4 H.264 da queda (ou de antes do bloco 5); o H.264 antigo sai primeiro
    arqs = sorted(list(cache.glob("*.mp4")) + list(cache.glob("*.mkv")), key=lambda p: (p.suffix == ".mkv", p.stat().st_mtime))
    total = sum(p.stat().st_size for p in arqs)
    apagado = 0
    while arqs and total > limite_mb * 1e6:
        p = arqs.pop(0)
        s = p.stat().st_size
        p.unlink(missing_ok=True)
        if not any(p.with_suffix(x).exists() for x in (".mp4", ".mkv")):   # o outro formato da mesma chave usa os mesmos
            for extra in (".antes.jpg", ".depois.jpg", ".cor.json", ".truncado", ".estab.json"):
                p.with_name(p.stem + extra).unlink(missing_ok=True)
        total -= s
        apagado += s
    return apagado


def tocar_cache(edl: dict, fontes: Fontes, cache: pathlib.Path, *, rostos: str | None = None) -> int:
    """09/12 (revisão 03/12, item 6): marca como "usados agora" os clipes do cache que ESTE filme vai usar, antes da expulsão
    por mtime. Antes o os.utime dos acertos só rodava dentro de `renderizar`, depois da limpeza: na reedição, os planos mais
    antigos do próprio filme saíam primeiro e eram refeitos. Os dois formatos da chave (.mkv e .mp4 da queda) contam."""
    res, _ = _a_fazer(edl, fontes, cache, tocar=False, rostos=rostos)
    n = 0
    for v in res.values():
        base = base_clipe(v["arquivo"])
        for ext in (INTERMEDIARIOS[SEM_PERDA]["ext"], INTERMEDIARIOS[H264]["ext"]):
            try:
                os.utime(base + ext)
                n += 1
            except OSError:
                pass
    return n


def pasta_cache_antiga(dados) -> pathlib.Path:
    return pathlib.Path(dados) / "cache" / "planos"


def limpar_cache_orfao(dados) -> int:
    """09/12 (revisão 03/12, item 6): com EDITOR_CACHE_PLANOS_DIR apontando para outro lugar (o disco efêmero no Railway), o
    <dados>/cache/planos de antes (até 1,2 GB no volume) não é mais usado nem limpo por ninguém: sai inteiro, uma vez (a
    pasta deixa de existir). Nunca mexe quando a pasta atual é a antiga ou fica dentro dela. Devolve os bytes apagados."""
    if not os.environ.get("EDITOR_CACHE_PLANOS_DIR"):
        return 0
    antiga, atual = pasta_cache_antiga(dados), pasta_cache(dados)
    if not antiga.is_dir() or antiga.is_symlink():
        return 0
    try:
        a, b = antiga.resolve(), atual.resolve()
    except OSError:
        return 0
    if a == b or a in b.parents:
        return 0
    n = 0
    for f in antiga.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                n += f.stat().st_size
        except OSError:
            pass
    shutil.rmtree(antiga, ignore_errors=True)
    return 0 if antiga.exists() else n
