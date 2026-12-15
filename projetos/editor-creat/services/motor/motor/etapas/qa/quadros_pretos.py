"""quadros_pretos: nenhum trecho preto (>= 3 quadros) fora dos pretos intencionais do EDL (fade, íris da aba71).

15/12 (releitura do editor, onda 3): DEFEITO REAL, não régua. Super Kal 15-12 (p_89aa45e10e): as 7 versões abrem com 0,77 a
0,83 s de preto puro (luma 15 de 255, corte seco para a imagem, sem fade) enquanto a voz já fala (-10 dB a partir de 0,4 s).
No EDL de todas: a 1a peça de voz começa em 0,00 s e o 1o plano só em 0,77 a 0,85 s. Origem: `montagem/cortes.aplicar` estende
o começo da 1a fala para trás até a pausa (fala colada) e a peça vai para 0 s, mas o 1o plano não acompanha (o mapa de tempo
empurra o plano para a frente e nada cobre o buraco). Por isso a checagem diz agora QUAL preto é: `sem_plano` (buraco do EDL
sem nenhum plano, com ou sem voz por baixo) vai no valor, e o conserto rápido (`conserto_local.cobrir_buracos`) estica o plano
vizinho para cobrir, sem tirar nada. Preto com plano por cima é a própria imagem (cena escura) ou erro de render, e segue como antes.
"""
import re
import subprocess

ID, BLOQUEIA = "quadros_pretos", True


def buracos_sem_plano(edl: dict, minimo: float = 0.05) -> list[tuple[float, float]]:
    """Função pura: trechos do filme (s) sem nenhum plano (de 0 até o fim do último plano ou da duração)."""
    pl = sorted((float(p["t0"]), float(p["t1"])) for p in edl.get("planos") or [] if p.get("t1") is not None)
    if not pl:
        return []
    out, cur = [], 0.0
    for a, b in pl:
        if a > cur + minimo:
            out.append((round(cur, 3), round(a, 3)))
        cur = max(cur, b)
    dur = float(edl.get("duracao") or cur)
    fecho = min([float(m["de"]) for m in edl.get("motion") or [] if str(m.get("modelo", "")).startswith("fecho")] or [dur])
    if min(dur, fecho) > cur + minimo:                # o cartão de fecho cobre o fim de propósito
        out.append((round(cur, 3), round(min(dur, fecho), 3)))
    return out


def checar(c):
    from motor.etapas.montagem.fx import janelas_escuras
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-i", str(c.final), "-an", "-vf",
                        f"blackdetect=d={3 / c.FPS:.3f}:pix_th=0.06:pic_th=0.97", "-f", "null", "-"], capture_output=True, text=True)
    pretos = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)]
    ok_jan = janelas_escuras(c.edl.get("fx", []) or [])
    ruins = [(a, b) for a, b in pretos if not any(a >= x - 0.05 and b <= y + 0.05 for x, y in ok_jan)]
    buracos = buracos_sem_plano(c.edl)
    voz = c.edl.get("voz") or []
    sem_plano = []
    for a, b in ruins:
        if any(x - 0.1 <= a and b <= y + 0.1 or (min(b, y) - max(a, x)) >= 0.5 * (b - a) for x, y in buracos):
            falando = any(min(b, float(v["t1"])) - max(a, float(v["t0"])) > 0.05 for v in voz)
            sem_plano.append({"t": [round(a, 2), round(b, 2)], "voz_por_baixo": falando})
    evid = []
    for i, (a, b) in enumerate(ruins[:3]):
        q = c.quadro((a + b) / 2)
        if q is not None:
            evid.append(c.salvar_quadro(q, f"preto_{i}.jpg"))
    det = (f"{len(ruins)} trecho(s) preto(s): " + ", ".join(f"{a:.2f}-{b:.2f} s" for a, b in ruins[:5])) if ruins else "nenhum quadro preto"
    if sem_plano:
        det += ("; buraco sem plano no EDL" + (" com a voz falando por baixo" if any(x["voz_por_baixo"] for x in sem_plano) else "")
                + ": defeito de montagem (o conserto rápido estica o plano vizinho)")
    val = [[round(a, 2), round(b, 2)] for a, b in ruins]
    return {"ok": not ruins, "valor": {"pretos": val, "sem_plano": sem_plano} if sem_plano else val, "detalhe": det, "evidencia": evid}
