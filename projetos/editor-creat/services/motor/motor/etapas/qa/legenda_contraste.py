"""legenda_contraste (aviso, não bloqueia): a letra da legenda lê em cena clara e em close de rosto (skill direcao-ultra-criativa).

Como mede, numa amostra das legendas (até 24 instantes, de 0,5 em 0,5 s no mínimo, só onde há legenda e o PNG do overlay existe):
1. A letra: o alfa > 200 do PNG do overlay naquele quadro (o mesmo quadro que zona_segura e legenda_sobre_rosto leem). Com outra
   camada de texto no ar (chip, gancho), só a faixa de altura da legenda (legendas.y ± 12% da tela).
2. As cores da letra: o miolo dos traços (distância à borda do traço no terço de cima) separado por cor; cada cor com >= 10% do
   miolo é uma "tinta" (a palavra-chave em âmbar conta à parte do branco).
3. O fundo imediato de cada tinta: o anel de 1 a 4 px em volta dela, lido NO QUADRO FINAL (o que a pessoa vê: contorno, sombra,
   véu e a cena). Contorno escuro da própria letra conta a favor, como conta para quem lê.
4. Contraste no padrão WCAG 2.x: (L1 + 0,05) / (L2 + 0,05), L = luminância relativa sRGB da mediana da tinta (no PNG, com alfa
   > 200 é a cor que vai à tela) e da mediana do anel (no quadro final).
   A amostra vale o pior contraste entre as tintas.
Mínimo 3:1 (WCAG AA para texto grande; legenda de Reels é texto grande). Abaixo disso: aviso com o instante e a palavra.
"""
from __future__ import annotations

import os

import numpy as np

# 15/12 (onda 3): só avisa até a calibragem no gabarito. Para segurar a entrega, troque BLOQUEIO_LIGADO para True (o conserto
# rápido já troca a cor da palavra-chave pelo fundo medido e liga o contorno quando o contrato da legenda tiver o campo:
# conserto_local.ajustar_contraste). Calibrado em 15/12 nos casos reais (Super Kal v1, v2, v5; A LINHA v19): 4 de 4 quadros de
# evidência têm a palavra-chave vermelha sobre fundo claro (camisa bege, fachada rosa) com 1,2 a 1,4:1 medidos, a razão é real;
# no olho, 3 dos 4 ainda se leem pelo tamanho (330 px, sombra dura). A régua mede certo; o limite de 3:1 para a chave gigante
# ainda não foi calibrado contra "ilegível de verdade", por isso não liga o bloqueio.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "legenda_contraste", BLOQUEIO_LIGADO
MINIMO = 3.0
AMOSTRAS = 24
PASSO_MIN = 0.5
MODELOS_LEGENDA = {"legenda", "legenda_cinetica", "legenda_cinema", "legenda_revelada", "legenda_adesivo", "legenda_letra"}


def luminancia(bgr) -> float:
    """Luminância relativa WCAG de uma cor BGR 0-255."""
    c = np.asarray(bgr, np.float64)[::-1] / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def razao(a, b) -> float:
    la, lb = luminancia(a), luminancia(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def contraste_no_quadro(ov: np.ndarray, q: np.ndarray, faixa: tuple[int, int] | None = None) -> dict | None:
    """Pior contraste letra x fundo imediato. ov = PNG BGRA do overlay, q = quadro final BGR do mesmo instante.
    None quando não há letra suficiente para medir."""
    import cv2
    a = ov[:, :, 3]
    G = a > 200
    if faixa is not None:
        z = np.zeros_like(G)
        z[max(0, faixa[0]):faixa[1]] = True
        G &= z
    if G.sum() < 300:
        return None
    ys, xs = np.flatnonzero(G.any(1)), np.flatnonzero(G.any(0))       # só a caixa da letra (+ folga do anel): 10x menos conta
    y0, y1 = max(0, ys[0] - 12), min(G.shape[0], ys[-1] + 13)
    x0, x1 = max(0, xs[0] - 12), min(G.shape[1], xs[-1] + 13)
    G, a, ov, q = G[y0:y1, x0:x1], a[y0:y1, x0:x1], ov[y0:y1, x0:x1], q[y0:y1, x0:x1]
    dist = cv2.distanceTransform(G.astype(np.uint8), cv2.DIST_L2, 3)
    corte = max(1.0, float(np.percentile(dist[G], 67)))
    D = G & (dist >= corte)
    if D.sum() < 60:
        return None
    cores = ov[:, :, :3].astype(np.int16)
    quant = (cores[D] // 48).astype(np.int32)
    chave = quant[:, 0] * 10000 + quant[:, 1] * 100 + quant[:, 2]
    vals, cont = np.unique(chave, return_counts=True)
    tintas = []
    for v, n in zip(vals, cont):
        if n < 0.10 * D.sum():
            continue
        cor = np.median(cores[D][chave == v], axis=0)
        tintas.append(cor)
    if not tintas:
        return None
    perto = [(np.abs(cores - cor).max(2) <= 40) & G for cor in tintas]
    todas = np.zeros_like(G)
    for m in perto:
        todas |= m
    k9 = np.ones((9, 9), np.uint8)
    borda_aa = (a > 0) & (a <= 200)                       # antisserrilhado da própria letra: nem letra nem fundo
    pior = None
    for cor, F in zip(tintas, perto):
        if F.sum() < 150:
            continue
        anel = (cv2.dilate(F.astype(np.uint8), k9) > 0) & ~todas & ~(borda_aa & (np.abs(cores - cor).max(2) <= 40))
        if anel.sum() < 100:
            continue
        letra = np.median(ov[:, :, :3][F], axis=0)       # a tinta desenhada (o quadro final pode estar a 1 quadro do PNG)
        fundo = np.median(q[anel], axis=0)
        r = razao(letra, fundo)
        if pior is None or r < pior["razao"]:
            pior = {"razao": round(r, 2), "letra": [int(x) for x in letra[::-1]], "fundo": [int(x) for x in fundo[::-1]]}
    return pior


def _amostra(c, leg) -> list[float]:
    ts, ult = [], -1e9
    for w in leg:
        t = (float(w[0]) + float(w[1])) / 2
        if t - ult >= PASSO_MIN:
            ts.append(t)
            ult = t
    if len(ts) > AMOSTRAS:
        ts = [ts[int(i * len(ts) / AMOSTRAS)] for i in range(AMOSTRAS)]
    return ts


def _faixa(c, t) -> tuple[int, int] | None:
    """Faixa de altura da legenda quando há outra camada de texto no ar; None = o quadro inteiro é legenda."""
    from motor.etapas.qa.zona_segura import TELA_CHEIA
    ativos = [m for m in c.edl.get("motion") or [] if float(m["de"]) <= t < float(m["ate"])]
    if any(m.get("modelo") in TELA_CHEIA for m in ativos):
        return (-1, -1)
    outros = [m for m in ativos if m.get("modelo") not in MODELOS_LEGENDA]
    if not outros:
        return None
    leg = c.edl.get("legendas") or {}
    if not leg.get("palavras"):
        return (-1, -1)                                   # legenda de camada (revelada) com outro texto junto: não separa
    y = float(leg.get("y", 0.62))
    for a, b, yy in leg.get("y_trechos") or []:
        if float(a) <= t < float(b):
            y = float(yy)
    return int((y - 0.12) * c.H), int((y + 0.12) * c.H)


def _texto(leg, t) -> str:
    return " ".join(str(w[2]) for w in leg if float(w[0]) - 0.6 <= t <= float(w[1]) + 0.6)[:60]


def checar(c):
    import cv2
    leg = c.palavras_legenda()
    if not leg:
        return {"ok": True, "detalhe": "filme sem legenda: não se aplica"}
    d = getattr(c, "overlay_dir", None)
    if not d or not os.path.isdir(d):
        return {"ok": True, "detalhe": "sem o overlay da legenda para medir o contraste (não medido)"}
    pedidos = []
    for t in _amostra(c, leg):
        n = round(t * c.FPS)
        p = os.path.join(d, f"quadro_{n:05d}.png")
        fx = _faixa(c, n / c.FPS)
        if os.path.exists(p) and fx != (-1, -1):
            pedidos.append((n / c.FPS, p, fx))
    if not pedidos:
        return {"ok": True, "detalhe": "nenhum quadro de legenda medível (só com tela cheia por cima): não medido"}
    from motor.etapas.qa import LoteDivergiu

    def quadros(ts):
        if hasattr(c, "quadros_em"):
            try:
                return list(c.quadros_em(ts))
            except LoteDivergiu:
                pass
        return [(t, c.quadro(t)) for t in ts]

    medidas = []
    for (t, q), (_, p, fx) in zip(quadros([t for t, _, _ in pedidos]), pedidos):
        ov = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        if q is None or ov is None or ov.ndim != 3 or ov.shape[2] != 4 or ov.shape[:2] != q.shape[:2]:
            continue
        m = contraste_no_quadro(ov, q, fx)
        if m is not None:
            medidas.append({"t": round(t, 2), **m, "texto": _texto(leg, t)})
    if not medidas:
        return {"ok": True, "detalhe": "não achei letra de legenda nos quadros amostrados (não medido)"}
    baixas = [m for m in medidas if m["razao"] < MINIMO]
    pior = min(medidas, key=lambda m: m["razao"])
    val = {"amostras": len(medidas), "minimo": MINIMO, "pior": pior, "baixas": baixas[:10]}
    if not baixas:
        return {"ok": True, "valor": val,
                "detalhe": f"{len(medidas)} legenda(s) medida(s), contraste mínimo {_br(pior['razao'])}:1 (pede {MINIMO:.0f}:1)"}
    evid = []
    q = c.quadro(pior["t"])
    if q is not None:
        evid.append(c.salvar_quadro(q, f"contraste_{pior['t']:.1f}.jpg"))
    lista = ", ".join(f"{str(round(m['t'], 1)).replace('.', ',')} s «{m['texto'][:24]}» {_br(m['razao'])}:1" for m in baixas[:4])
    return {"ok": False, "valor": val, "evidencia": evid,
            "detalhe": f"legenda com pouco contraste em {len(baixas)} de {len(medidas)} amostra(s) (pede {MINIMO:.0f}:1): {lista}"}


def _br(x: float) -> str:
    """Uma casa, para baixo (2,95:1 aparece 2,9:1, nunca 3,0:1 reprovando)."""
    import math
    return f"{math.floor(x * 10 + 1e-9) / 10:.1f}".replace(".", ",")
