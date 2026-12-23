"""O arquivo do banco vira uma FONTE do filme (22/12): MP4 H.264 a 30 qps, sem o som original (faixa muda, porque quem mede as
fontes espera áudio), na proporção de origem. O 9:16 e o movimento de câmera são do plano (enquadre e reframe), como em
qualquer fonte. Os tamanhos saem de `dims`, conta pura: o resolvedor já sabe a largura e a altura antes de baixar."""
from __future__ import annotations

import os
import pathlib
import subprocess

from motor.etapas.montagem.comum import ffmpeg, meta

DUR_VIDEO_MAX_S = 6.0                 # nenhum plano de apoio passa de 3 s (3,7 no conserto); o resto é folga. Disco do servidor é curto
DUR_IMAGEM_S = 6.0
SOBRA = 1.16                          # pixels a mais que a saída: o que o zoom do plano consome (fonte.FOTO_ZOOM)
PIXELS_MAX = 64_000_000               # foto ou vídeo maior que isto não é aberto: a memória do servidor não é para isso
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


def clipe(origem: pathlib.Path, destino: pathlib.Path, *, tipo: str, w: int, h: int, dur: float, cfg=None) -> dict:
    """Prepara e confere. Levanta RuntimeError se o arquivo não se lê ou saiu mais curto que o combinado."""
    destino = pathlib.Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f"{destino.stem}.{os.getpid()}.tmp.mp4")          # dois workers preparando o mesmo arquivo não se atropelam
    parada = tipo != "video"
    b = medidas(origem)                                    # o que o arquivo É (só o cabeçalho), não o que o banco disse que era
    if not b or b[0] * b[1] > PIXELS_MAX:
        raise RuntimeError("o arquivo não se lê ou passa de 64 megapixels")
    # só arquivo local (`file`): uma lista de reprodução disfarçada de vídeo não consegue abrir endereço nenhum
    entrada = ["-protocol_whitelist", "file", *(["-framerate", "30"] if parada else []), "-i", str(origem)]
    vf = f"scale={w}:{h}:flags=lanczos,setsar=1,fps=30,format=yuv420p"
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
