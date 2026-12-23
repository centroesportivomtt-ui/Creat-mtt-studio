"""O arquivo do banco vira uma FONTE do filme (22/12): MP4 H.264 a 30 qps, sem o som original (faixa muda, porque quem mede as
fontes espera áudio), na proporção de origem. O 9:16 e o movimento de câmera são do plano (enquadre e reframe), como em
qualquer fonte. Os tamanhos saem de `dims`, conta pura: o resolvedor já sabe a largura e a altura antes de baixar."""
from __future__ import annotations

import os
import pathlib
import subprocess

from motor.etapas.montagem.comum import ffmpeg, meta

DUR_VIDEO_MAX_S = 4.0                 # nenhum plano de apoio passa de 3 s (3,7 no conserto); o resto é folga. Disco do servidor é curto
DUR_IMAGEM_S = 6.0
SOBRA = 1.16                          # pixels a mais que a saída: o que o zoom do plano consome (fonte.FOTO_ZOOM)
PIXELS_MAX = 64_000_000               # foto ou vídeo maior que isto não é aberto: a memória do servidor não é para isso
OLHA_S, OLHA_FPS = 14.0, 8             # quanto do começo do vídeo é lido para achar o melhor pedaço, e em quantos quadros por segundo
PEDACO_S = 2.4                        # o pedaço que se mede: o tamanho de um plano de apoio
PARADO_MAX = 0.012                    # vídeo que muda menos que isto (média entre quadros, 0 a 1) lê como foto: a câmera anda mais
AMPLIA_MAX = 1.6                      # acima disto a imagem fica mole (o mesmo teto do reenquadre do conserto)


def dims(w: int, h: int, fmt: dict) -> tuple[int, int]:
    """O tamanho do clipe preparado: nunca aumenta a origem; reduz até a janela da saída ter SOBRA de folga."""
    W, H = float(fmt.get("w", 1080)), float(fmt.get("h", 1920))
    esc = min(1.0, max(W * SOBRA / w, H * SOBRA / h))
    return max(2, int(round(w * esc / 2)) * 2), max(2, int(round(h * esc / 2)) * 2)


def variante(achado: dict, fmt: dict, teto_mb: float) -> dict | None:
    """A menor versão do arquivo que cobre a saída sem ampliar mais que AMPLIA_MAX. None = nenhuma serve."""
    from motor.movimento import ampliacao
    for v in achado.get("variantes") or []:
        if v["w"] * v["h"] > PIXELS_MAX:
            continue
        amp = ampliacao(v["w"], v["h"], int(fmt.get("w", 1080)), int(fmt.get("h", 1920)))
        if amp is not None and amp <= AMPLIA_MAX and float(v.get("mb") or 0) <= teto_mb:
            return v
    return None


def medidas(arq) -> tuple[int, int] | None:
    """(largura, altura) pelo cabeçalho, sem decodificar a imagem."""
    r = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(arq)], capture_output=True, text=True, timeout=30)
    try:
        w, h = (int(x) for x in r.stdout.strip().splitlines()[0].split("x")[:2])
    except (IndexError, ValueError):
        return None
    return (w, h) if w > 0 and h > 0 else None


def _quadros(origem, fps: int, ate: float, lado: int = 144):
    """Os quadros em cinza, já pequenos, do começo do vídeo até `ate` segundos."""
    import numpy as np
    m = medidas(origem)
    if not m:
        return np.zeros((0, 2, 2), np.uint8)
    esc = lado / max(m)
    w, h = max(2, int(m[0] * esc / 2) * 2), max(2, int(m[1] * esc / 2) * 2)
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-threads", "2", "-i", str(origem), "-t", f"{ate:.2f}", "-an",
                        "-vf", f"fps={fps},scale={w}:{h}:flags=area,setsar=1,format=gray", "-f", "rawvideo", "pipe:"], capture_output=True, timeout=120)
    n = len(r.stdout) // (w * h)
    return np.frombuffer(r.stdout[:n * w * h], np.uint8).reshape(n, h, w)


def melhor_pedaco(origem, dur: float) -> float:
    """23/12: onde o vídeo do banco começa a servir. O pedaço de PEDACO_S com mais ação e mais nitidez, sem emenda de
    cena no meio; o corte cai com o movimento já acontecendo. `dur` = o que o clipe preparado precisa ter dali em diante. Vídeo que não se lê
    ou curto demais: começa do zero. Sempre a mesma resposta para o mesmo arquivo (o filme remonta igual)."""
    import cv2
    import numpy as np
    q = _quadros(origem, OLHA_FPS, OLHA_S)
    n = int(PEDACO_S * OLHA_FPS)
    if len(q) < 3:
        return 0.0
    mexe = np.abs(np.diff(q.astype(np.int16), axis=0)).mean(axis=(1, 2)) / 255.0
    nitido = np.array([cv2.Laplacian(x, cv2.CV_64F).var() for x in q])
    corte = mexe > max(0.12, 5 * float(np.median(mexe)))       # emenda de cena dentro do vídeo do banco
    acao = np.where(corte, 0.0, mexe)
    acao = acao / max(1e-6, float(np.percentile(acao, 90)))
    nitido = nitido / max(1e-6, float(np.percentile(nitido, 90)))
    ultimo = min(len(q) - 1 - n, int((duracao(origem) - dur) * OLHA_FPS))
    melhor = (-1.0, 0)
    for i in range(0, max(0, ultimo) + 1):
        a, s = acao[i:i + n], nitido[i:i + n]
        nota = float(np.clip(a, 0, 1).mean() + np.clip(s, 0, 1).mean() + 0.25 * min(1.0, a[0] if len(a) else 0.0)) - 2.0 * bool(corte[i:i + n].any())
        if nota > melhor[0] + 0.02:                            # empate: o mais cedo
            melhor = (nota, i)
    return round(melhor[1] / OLHA_FPS, 3)


def parado(arq) -> bool:
    """O clipe preparado quase não se mexe? Lê como foto."""
    import numpy as np
    q = _quadros(arq, OLHA_FPS, PEDACO_S)
    return len(q) > 2 and float(np.median(np.abs(np.diff(q.astype(np.int16), axis=0)).mean(axis=(1, 2)))) / 255.0 < PARADO_MAX


def duracao(arq) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries", "format=duration", "-of", "csv=p=0", str(arq)],
                       capture_output=True, text=True, timeout=30)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def corrida(origem, dur: float) -> float:
    """23/12 (soluço cinco vezes por segundo): o vídeo de 24 ou 25 quadros posto em 30 repetia um quadro a cada 5. Quantos segundos da origem cabem
    em 1 s do filme quando cada quadro dela vira um quadro dele (25: 1,2; 24: 1,25). 1,0 = fica o de antes: taxa que já serve, que varia no
    meio do arquivo, ou origem curta demais para `dur` segundos assim."""
    r = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,avg_frame_rate",
                        "-of", "default=nk=1:nw=1", str(origem)], capture_output=True, text=True, timeout=30)
    try:
        base, media = (float(a) / float(b) for a, b in (x.split("/") for x in r.stdout.split()[:2]))
    except (ValueError, ZeroDivisionError):
        return 1.0
    if not 23.0 <= media <= 29.0 or abs(base - media) > 0.05 * media or duracao(origem) < dur * 30.0 / media + 0.05:
        return 1.0
    return 30.0 / media


def luz(arq, cx: float = 0.5, cy: float = 0.5, razao: float = 9 / 16) -> dict | None:
    """A cor do que vai para a tela (o recorte em volta do assunto), na mesma conta das cenas do filme (etapas/cor.medir)."""
    import cv2

    from motor.etapas import cor as COR
    cap, meds = cv2.VideoCapture(str(arq)), []
    try:
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        for k in (0.15, 0.5, 0.85):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * k))
            ok, q = cap.read()
            if not ok:
                continue
            h, w = q.shape[:2]
            lw, lh = min(w, int(h * razao)), min(h, int(w / razao))
            x0, y0 = min(max(0, int(cx * w - lw / 2)), w - lw), min(max(0, int(cy * h - lh / 2)), h - lh)
            meds.append(COR.medir(q[y0:y0 + lh, x0:x0 + lw]))
    finally:
        cap.release()
    m = COR.mediana(meds)
    return {k: m[k] for k in ("p50", "p98", "ganho_wb")} if m else None


def clipe(origem: pathlib.Path, destino: pathlib.Path, *, tipo: str, w: int, h: int, dur: float, cfg=None, ini: float = 0.0, corrido: bool = False) -> dict:
    """Prepara (a partir de `ini` segundos do original; `corrido`: ver `corrida`) e confere. Levanta RuntimeError se o arquivo não se lê ou saiu mais curto que o combinado."""
    destino = pathlib.Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f"{destino.stem}.{os.getpid()}.tmp.mp4")          # dois workers preparando o mesmo arquivo não se atropelam
    parada = tipo != "video"
    b = medidas(origem)                                    # o que o arquivo É (só o cabeçalho), não o que o banco disse que era
    if not b or b[0] * b[1] > PIXELS_MAX:
        raise RuntimeError("o arquivo não se lê ou passa de 64 megapixels")
    # só arquivo local (`file`): uma lista de reprodução disfarçada de vídeo não consegue abrir endereço nenhum
    entrada = ["-protocol_whitelist", "file", *(["-framerate", "30"] if parada else ["-ss", f"{ini:.3f}"] if ini > 0 else []), "-i", str(origem)]
    vf = f"scale={w}:{h}:flags=lanczos,setsar=1,fps=30,format=yuv420p"
    if corrido and not parada:                             # cada quadro da origem é um quadro do filme, nenhum repetido
        vf = f"scale={w}:{h}:flags=lanczos,setsar=1,settb=1/30,setpts=N,fps=30,format=yuv420p"
    if parada:                                             # a foto é aberta e reduzida UMA vez; o quadro pronto é que se repete (abrir 24 MP a cada quadro: 50 s; assim, 9 s)
        vf = f"scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p,loop=loop=-1:size=1:start=0,setpts=N/(30*TB)"
    try:
        ffmpeg([*entrada, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-map", "0:v:0", "-map", "1:a:0", "-t", f"{dur:.3f}", "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", *(["-tune", "stillimage"] if parada else []), "-g", "30",
                "-threads", str(getattr(cfg, "threads", 2) or 2), "-c:a", "aac", "-b:a", "32k", "-map_metadata", "-1",
                "-movflags", "+faststart", str(tmp)], cfg, timeout=180)
        m = meta(tmp)
        tem = m.nb / 30.0                                  # os quadros, não a duração do arquivo: a faixa muda vai até o fim sozinha
        if not m.tem_video or (m.w, m.h) != (w, h) or tem < dur - 0.35:
            raise RuntimeError(f"o clipe de apoio saiu {m.w}x{m.h} com {tem:.1f} s (esperado {w}x{h}, {dur:.1f} s)")
        tmp.replace(destino)
    finally:
        tmp.unlink(missing_ok=True)
    return {"w": w, "h": h, "dur": round(dur, 2)}
