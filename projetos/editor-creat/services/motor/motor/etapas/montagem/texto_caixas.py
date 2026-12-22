"""TEXTO_CAIXAS: onde o kit vai desenhar cada texto, calculado em Python, sem abrir o navegador (09/12/2026).

Função pura (só lê as fontes do kit): a mesma conta de layout dos modelos `gancho.js`, `legenda_cinetica.js`,
`legenda_cinema.js`, `legenda.js`, `rotulo.js` e `chip.js`, com a largura do texto medida pelo PIL nas MESMAS fontes do kit
(Anton, Inter Black). Serve para decidir a posição do texto ANTES do render do overlay (passo `rostos`) e para o overlay
saber a caixa real do título do gancho quando ele sai da altura padrão.

Precisão: a altura é a das caixas de linha do kit (line-height), a largura é a do PIL (diferença de kerning de poucos px
contra o canvas do Chromium). As caixas incluem a folga das cantoneiras do gancho. Conferido contra o filme do Super Kal
(v5, 09/12): título do gancho previsto em y 714..907 (no quadro: cantoneiras de 715 a 905; alfa medido até 907).
"""
from __future__ import annotations

import functools
import json
import re

from motor import config

W_PADRAO, H_PADRAO = 1080, 1920
ZONA = {"topo": 285, "base": 440, "direita": 120, "esquerda": 60, "margem": 84}   # ZONA do kit (nucleo.js)
FONTES = config.KIT / "assets" / "fonts"
ANTON = "Anton-Regular.ttf"
INTER_BLACK = "static_InterBlack.ttf"
INTER = "Inter-Regular.otf"
CURTAS = {"a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "um", "uma", "que", "pra",
          "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"}
COLA = 0.45
PAUSA = 0.45
GANCHO_Y = 0.42          # y padrão do título do gancho (gancho.js)
GANCHO_FOLGA = 26        # cantoneiras do gancho: folga em volta do bloco (ctx.cantos folga 26)
SOBRELINHA_REAL = 55     # altura real da sobrelinha do gancho no DOM (linha de 28 px da JetBrains Mono + margem de 18)


@functools.lru_cache(maxsize=64)
def _fonte(arquivo: str, px: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTES / arquivo), max(1, int(px)))


def largura(txt: str, arquivo: str, px: float, ls_em: float = 0.0) -> float:
    """Largura em px do texto numa linha (com letter-spacing em em, como o CSS: um espaçamento por letra)."""
    if not txt:
        return 0.0
    px = max(1.0, float(px))
    try:
        f = _fonte(arquivo, 100)
        w100 = float(f.getlength(txt))
    except Exception:  # noqa: BLE001 - sem a fonte: média de 0,56 em por letra (Inter Black), conservador
        w100 = 56.0 * len(txt)
    return w100 * px / 100.0 + ls_em * px * len(txt)


# ---------------------------------------------------------------- gancho
def _palavras_gancho(linha: str) -> list[dict]:
    out, aberto = [], False
    for bruta in str(linha).strip().split():
        t, ponto, dest = bruta, False, aberto
        if re.search(r"\.\*?$", t) and not t.endswith(".."):
            ponto, t = True, re.sub(r"\.(\*?)$", r"\1", t)
        if t.startswith("*") and t.endswith("*") and len(t) > 1:
            t = t[1:-1]
        elif t.startswith("*"):
            aberto, t = True, t[1:]
        elif t.endswith("*") and aberto:
            aberto, t = False, t[:-1]
        out.append({"t": t, "ponto": ponto})
    return out


def tamanho_gancho(props: dict, W: int = W_PADRAO) -> list[float]:
    """Corpo (px) de cada linha do título, a conta do gancho.js (ajustar na largura útil, entre 34 e `maximo`)."""
    x0 = props.get("x", ZONA["margem"])
    larg = min(W * float(props.get("largura") or 0.84), W - x0 - ZONA["direita"] - 8)
    troca = props.get("troca") or None
    out = []
    for linha in props.get("linhas") or []:
        ps = _palavras_gancho(linha)
        if props.get("tamanho"):
            out.append(float(props["tamanho"]))
            continue
        versoes = [" ".join(w["t"] for w in ps)]
        if troca:
            versoes.append(" ".join((troca.get("para", "") + ("" if troca.get("ponto") is False else ".")) if w["t"] == troca.get("de") else w["t"]
                                    for w in ps))
        pt = "." if any(w["ponto"] for w in ps) else ""
        tams = []
        for v in versoes:
            w100 = largura(v + pt, ANTON, 100)
            tams.append(max(34, min(float(props.get("maximo") or 300), int((larg / 1.03) / max(1e-6, w100) * 100))))
        out.append(float(min(tams)))
    return out


def caixa_gancho(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) do título do gancho com as cantoneiras, em px do quadro."""
    tams = tamanho_gancho(props, W)
    gap = float(props.get("entrelinha") or 6)
    linhas = sum(t * 0.92 for t in tams) + gap * max(0, len(tams) - 1)
    # o kit centra o bloco com a sobrelinha contada como 28 + 18 px, mas no DOM ela ocupa a linha inteira da JetBrains Mono
    # (28 px x 1,32 + 18 = 55 px): o pé real do bloco fica 9 px abaixo da conta do kit (medido no Super Kal v5)
    alt_kit = (28 + 18 if props.get("sobrelinha") else 0) + linhas
    alt_real = (SOBRELINHA_REAL if props.get("sobrelinha") else 0) + linhas
    yc = H * float(props.get("y", GANCHO_Y))
    x0 = float(props.get("x", ZONA["margem"]))
    larg = max([largura(" ".join(w["t"] for w in _palavras_gancho(ln)), ANTON, t) for ln, t in zip(props.get("linhas") or [], tams)] or [0])
    top = round(yc - alt_kit / 2)
    return (x0 - GANCHO_FOLGA, top - GANCHO_FOLGA, x0 + larg + GANCHO_FOLGA, top + alt_real + GANCHO_FOLGA)


def y_gancho_para(props: dict, *, topo: float | None = None, pe: float | None = None, W: int = W_PADRAO, H: int = H_PADRAO) -> float:
    """O `y` (fração) que põe a caixa do título com o topo (ou o pé) em `topo`/`pe` px."""
    y = float(props.get("y", GANCHO_Y))
    cx = caixa_gancho({**props, "y": y}, W, H)
    alvo, atual = (topo, cx[1]) if topo is not None else (pe, cx[3])
    y += (alvo - atual) / H
    cx = caixa_gancho({**props, "y": round(y, 4)}, W, H)          # o arredondamento do kit (topo inteiro): um ajuste fino
    atual = cx[1] if topo is not None else cx[3]
    return round(y + (alvo - atual) / H, 4)


# ---------------------------------------------------------------- legenda cinética (legenda_cinetica.js)
def _nu(t: str) -> str:
    return re.sub(r"[^\w]", "", re.sub(r"^[~*]+|[*]+$", "", str(t).lower()))


def _curta(t: str) -> bool:
    s = _nu(t)
    return not re.search(r"\s", str(t).strip()) and bool(s) and (len(s) <= 2 or s in CURTAS)


def _palavras_cineticas(props: dict) -> list[dict]:
    cruas = []
    for w in props.get("palavras") or []:
        t = str(w.get("p", "")).strip()
        chave = bool(w.get("chave"))
        m = re.match(r"^\*(.+)\*([,;:!?.]*)$", t)
        if m:
            chave, t = True, m.group(1) + m.group(2)
        cru = t.startswith("~")
        if cru:
            t = t[1:]
        if not t:
            continue
        i = float(w.get("i", 0))
        f = float(w.get("f", i + 0.25))
        cruas.append({"t": t if cru else t.lower(), "i": i, "f": f if f > i else i + 0.25, "chave": chave})
    cruas.sort(key=lambda w: w["i"])
    lista, k = [], 0
    while k < len(cruas):
        w = cruas[k]
        nx = cruas[k + 1] if k + 1 < len(cruas) else None
        if nx and not w["chave"] and not nx["chave"] and _curta(w["t"]) and not re.search(r"[.,;:!?]$", w["t"]) and nx["i"] - w["i"] <= COLA:
            lista.append({"t": w["t"] + " " + nx["t"], "i": w["i"], "f": nx["f"], "chave": False})
            k += 2
        else:
            lista.append(dict(w))
            k += 1
    return lista


def paginas_cineticas_kit(props: dict) -> list[list[dict]]:
    por = int(props.get("porPagina") or 5)
    pags: list[list[dict]] = []
    for w in _palavras_cineticas(props):
        pag = pags[-1] if pags else None
        novo = not pag or len(pag) >= por or (w["i"] - pag[-1]["f"]) > PAUSA or (w["chave"] and any(x["chave"] for x in pag))
        if novo:
            pags.append([w])
        else:
            pag.append(w)
    pags = [p for p in pags if not all(_curta(w["t"]) for w in p)]
    for p in pags:
        if len(p) > 1 and _curta(p[0]["t"]) and p[1]["i"] - p[0]["i"] <= COLA:
            p[0]["i"] = p[1]["i"]
    return pags


def layout_cinetica(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> list[dict]:
    """Páginas da legenda cinética com as caixas das palavras em dy = 0 e os limites do bloco.
    Cada item: {"i", "f", "rects": [(x0, y0, x1, y1)], "topo", "base", "topoZ", "baseZ"}; `posicionar` aplica o y."""
    tam = float(props.get("tamanho") or 72)
    tamK = float(props.get("tamanhoChave") or 330)
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    topoZ = max(ZONA["topo"] + 10, H * props["topo"] if props.get("topo") is not None else 0)
    baseZ = min(H - ZONA["base"] - 10 - 20, H * props["base"] if props.get("base") is not None else float("inf"))
    cx = (L + R) / 2
    larg = min(W * float(props.get("largura") or 0.78), R - L)
    pL, pR = cx - larg / 2, cx + larg / 2
    hb, passo, degrau, folgaK, vao = tam * 1.08, tam * 1.12, tam * 0.22, tam * 0.12, tam * 0.32
    out = []
    pags = paginas_cineticas_kit(props)
    for n, pag in enumerate(pags):
        k = next((j for j, w in enumerate(pag) if w["chave"]), -1)
        sk = tamK
        for j, w in enumerate(pag):
            if j == k:
                w100 = largura(w["t"], INTER_BLACK, 100, -0.055)
                alvo = min(W * float(props.get("chaveLargura") or 0.62), R - L - 8)
                cabe = int((R - L - 8) / max(1e-6, w100) * 100)
                sk = min(cabe, max(tam * 1.8, min(tamK, int(alvo / max(1e-6, w100) * 100))))
                w["w"], w["h"] = largura(w["t"], INTER_BLACK, sk, -0.055), sk * 0.96
            else:
                w["w"], w["h"] = largura(w["t"], INTER_BLACK, tam, -0.035), hb

        def em_linhas(ws):
            linhas = []
            for w in ws:
                if linhas and len(linhas[-1]) < 2 and linhas[-1][0]["w"] + vao + w["w"] <= larg:
                    linhas[-1].append(w)
                else:
                    linhas.append([w])
            return linhas

        def por_linha(linha, r, y):
            lado = -1 if r % 2 == 0 else 1
            rw = sum(w["w"] for w in linha) + vao * (len(linha) - 1)
            x0 = cx + lado * tam * 0.7 - rw / 2
            x0 = min(max(x0, pL), pR - rw)
            for j, w in enumerate(linha):
                w["x"], w["y"] = x0, y - (degrau if j == 1 else 0)
                x0 += w["w"] + vao

        antes = pag[:k] if k >= 0 else pag
        depois = pag[k + 1:] if k >= 0 else []
        lA, lD = em_linhas(antes), em_linhas(depois)
        y, r = 0.0, 0
        for ln in lA:
            d = degrau if len(ln) == 2 else 0
            por_linha(ln, r, y + d)
            r += 1
            y += passo + d
        if k >= 0:
            ch = pag[k]
            if lA:
                y += folgaK - (passo - hb)
            ch["x"], ch["y"] = cx - ch["w"] / 2, y
            y += ch["h"] + folgaK
        for ln in lD:
            d = degrau if len(ln) == 2 else 0
            por_linha(ln, r, y + d)
            r += 1
            y += passo + d
        topo = min(w["y"] for w in pag)
        base = max(w["y"] + w["h"] for w in pag)
        prox = pags[n + 1][0]["i"] if n + 1 < len(pags) else None
        out.append({"i": pag[0]["i"], "f": pag[-1]["f"], "prox": prox,
                    "rects": [(w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]) for w in pag],
                    "topo": topo, "base": base, "topoZ": topoZ, "baseZ": baseZ})
    return out


def posicionar(pagina: dict, y: float, H: int = H_PADRAO) -> list[tuple[float, float, float, float]]:
    """Caixas da página com o centro do bloco em `y` (fração da altura), presas em topo/base como o kit (a base vence)."""
    dy = H * y - (pagina["topo"] + pagina["base"]) / 2
    if pagina["topo"] + dy < pagina["topoZ"]:
        dy = pagina["topoZ"] - pagina["topo"]
    if pagina["base"] + dy > pagina["baseZ"]:
        dy = pagina["baseZ"] - pagina["base"]
    return [(a, b + dy, c, d + dy) for a, b, c, d in pagina["rects"]]


# ---------------------------------------------------------------- legenda cinema / legenda simples (aproximadas)
def layout_bloco(props: dict, modelo: str, W: int = W_PADRAO, H: int = H_PADRAO) -> list[dict]:
    """Uma caixa por camada (centrada), com a altura estimada pelo número de linhas. Para `legenda_cinema` e `legenda`."""
    ws = [str(w.get("p", "")).strip("*~") for w in props.get("palavras") or []]
    if not ws:
        return []
    if modelo == "legenda_cinema":
        tam = float(props.get("tamanho") or round(H * 0.022))
        tamK = float(props.get("tamanhoChave") or round(H * 0.085))
        larg = min(W * float(props.get("largura") or 0.8), W - ZONA["esquerda"] - ZONA["direita"] - 28)
        tem_k = any(w.get("chave") or str(w.get("p", "")).startswith("*") for w in props.get("palavras") or [])
        txt = " ".join(ws).upper()
        linhas = max(1, -(-int(largura(txt, INTER, tam, 0.2)) // max(1, int(larg))))
        alt = (tamK * 1.1 + tam * 1.3 * 2 + 24) if tem_k else (tam * 1.35 * linhas)
        meia = larg / 2 if tem_k else min(larg, largura(txt, INTER, tam, 0.2)) / 2
        topoZ = max(ZONA["topo"] + 12, H * props["topo"] if props.get("topo") is not None else 0)
        baseZ = min(H - ZONA["base"] - 12, H * props["base"] if props.get("base") is not None else float("inf"))
        y_pad = 0.72
    else:
        tam = float(props.get("tamanho") or 94)
        larg = min(W * float(props.get("largura") or 0.72), W - 2 * round(W * 0.111))   # 18/12: o mesmo teto do legenda.js
        por = int(props.get("porPagina") or 3)
        alt = tam * 1.12 * max(1, min(2, -(-len(ws) // por)))
        meia = larg / 2
        topoZ, baseZ, y_pad = ZONA["topo"], H - ZONA["base"], 0.62
    cx = W / 2
    return [{"i": None, "f": None, "rects": [(cx - meia, 0.0, cx + meia, alt)], "topo": 0.0, "base": alt,
             "topoZ": topoZ, "baseZ": baseZ, "y_padrao": y_pad}]


def layout_legenda(camada: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> list[dict]:
    """Páginas (com o tempo em que cada uma está no ar) de uma camada de legenda do overlay."""
    p = camada.get("props") or {}
    de, ate = float(camada["de"]), float(camada["ate"])
    if camada.get("modelo") == "legenda_cinetica":
        pags = layout_cinetica(p, W, H)
        for pg in pags:                                  # a página fica até a próxima nascer, ou 1,2 s depois da fala
            fim = min(pg["prox"], pg["f"] + 1.2) if pg["prox"] is not None else ate
            pg["de"], pg["ate"] = max(de, pg["i"]), min(ate, fim)
        return [pg for pg in pags if pg["ate"] > pg["de"]]
    pags = layout_bloco(p, camada.get("modelo", "legenda"), W, H)
    for pg in pags:
        pg["de"], pg["ate"] = de, ate
    return pags


# ---------------------------------------------------------------- rótulo e chip (obstáculos)
def caixa_rotulo(props: dict, W: int = W_PADRAO) -> tuple[float, float, float, float]:
    tam = float(props.get("tam") or 30)
    x = max(ZONA["esquerda"], min(float(props.get("x", 60)), W - ZONA["direita"] - 260))
    y = float(props.get("y", 400))
    w = 18 + 16 + 14 + largura(str(props.get("titulo", "")), INTER_BLACK, tam, 0.03) + 22
    h = 28 + tam * 1.21 + ((3 + float(props.get("tamSub") or 18) * 1.3) if props.get("sub") else 0)
    return (x, y, min(W - ZONA["direita"], x + w), y + h)


def caixa_chip(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """A placa do chip (a base encosta em y 1480 sem `y`; topo ~1290)."""
    y = props.get("y")
    if y is None:
        return (ZONA["esquerda"], H - ZONA["base"] - 190.0, W - ZONA["direita"], H - ZONA["base"])
    return (ZONA["esquerda"], float(y), W - ZONA["direita"], float(y) + 190.0)


# ---------------------------------------------------------------- 16/12 (releitura, onda 4): caixas para a grade de camadas
# A grade única de camadas (motor/etapas/camadas.py) precisa da caixa de TODO texto que dá para sobrepor, não só do gancho, da
# legenda, do rótulo e do chip: a palavra na tela, a palavra em cores e o minimapa entram aqui, com a mesma conta dos modelos
# (palavra_tela.js, palavra_cores.js, minimapa.js). Por que: nos 116 EDLs do ar a sobreposição só era vista no quadro pronto.
def _alt_desenho(txt: str, arquivo: str, px: float) -> float:
    """Altura do desenho das letras (ascendente + descendente reais) em px, como o measureText do canvas."""
    try:
        f = _fonte(arquivo, 100)
        b = f.getbbox(txt or "H")
        return float(b[3] - b[1]) * float(px) / 100.0
    except Exception:  # noqa: BLE001 - sem a fonte: 0,74 do corpo (caixa alta da Anton)
        return 0.74 * float(px)


def caixa_palavra_tela(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """palavra_tela.js: letras com 9% da altura, quebra em 2 linhas antes de encolher abaixo de 80%, centro em y 0,70, preso
    na zona segura. A caixa inclui o respiro (pd) das linhas."""
    cru = str(props.get("texto") or "").strip().upper()
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    larg, cx = R - L, (L + R) / 2
    h100 = max(1e-6, _alt_desenho("H", ANTON, 100))
    alvo = int(float(props.get("altura") or 0.09) * H / (h100 / 100))

    def cabe(ls):
        return int(min((larg * 0.98) / 1.08 / max(1e-6, largura(s, ANTON, 100) / 100) for s in ls))
    linhas = [s.strip() for s in cru.split("|") if s.strip()][:2] if "|" in cru else [cru]
    if len(linhas) == 1 and cabe(linhas) < alvo * 0.8 and " " in cru:
        ps = cru.split()
        linhas = min(([" ".join(ps[:k]), " ".join(ps[k:])] for k in range(1, len(ps))),
                     key=lambda par: max(largura(par[0], ANTON, 100), largura(par[1], ANTON, 100)))
    px = min(alvo, cabe(linhas))
    pd, vao = round(px * 0.05), round(px * 0.1)
    alt = sum(_alt_desenho(s, ANTON, px) for s in linhas) + vao * (len(linhas) - 1)
    topo = round(H * float(props.get("y") or 0.7) - alt / 2)
    topo = max(ZONA["topo"] + 16, min(topo, H - ZONA["base"] - 16 - alt - round(px * 0.06)))
    w = max(largura(s, ANTON, px) for s in linhas)
    return (cx - w / 2 - pd, topo - pd, cx + w / 2 + pd, topo + alt + pd)


def caixa_palavra_cores(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """palavra_cores.js: Inter Black com ~62% da largura (máx. 330 px), centro em y 0,60, com o pulinho das letras (14%)."""
    txt = str(props.get("texto") or "")
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    w100 = max(1e-6, largura(txt, INTER_BLACK, 100))
    px = int(min(float(props.get("maior") or 330), float(props.get("largura") or 0.62) * W / (w100 / 100), (R - L - 8) / (w100 / 100)))
    alt, hop = _alt_desenho(txt, INTER_BLACK, px), round(px * 0.14)
    topo = round(H * float(props.get("y") or 0.6) - alt / 2)
    topo = max(ZONA["topo"] + 16 + hop, min(topo, H - ZONA["base"] - 20 - alt))
    w = largura(txt, INTER_BLACK, px)
    cx = (L + R) / 2
    return (cx - w / 2, topo - hop, cx + w / 2, topo + alt)


def caixa_minimapa(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """minimapa.js: 320 x 124 no canto de cima à direita da zona segura, 16 px de folga."""
    x0, y0 = W - ZONA["direita"] - 16 - 320, ZONA["topo"] + 16
    return (x0, y0, x0 + 320, y0 + 124)


# ---------------------------------------------------------------- 22/12: elementos na tela (emoji, seta, destaque, foto, adesivo, ícone)
# A mesma conta dos modelos do kit (emoji.js, seta.js, destaque.js, foto_flutuante.js, adesivo.js, icone_linha.js), já com a
# folga do giro de pouso e do respiro: quem escolhe o lugar (etapas/elementos.py) mede com ela contra rosto, legenda e texto.
ELEMENTOS = ("emoji", "seta", "destaque", "foto_flutuante", "adesivo", "icone_linha", "coracao", "mascara_coracao", "texto_balcao",
             "lista_mao")
CAVEAT = "CaveatBrush-Regular.ttf"
NOTA_SETA_PX = 82                                 # corpo do recado na cauda da seta (seta.js)
FOTO_FORMA = {"polaroid": (0.055, 0.055, 0.17, 0.245, 1.0), "papel": (0.075, 0.085, 0.085, 0.245, 0.82),   # margem lateral, topo,
              "cartao": (0.018, 0.018, 0.018, 0.018, 0.82)}                              # pé sem e com legenda, proporção da foto


def _em_volta(cx: float, cy: float, w: float, h: float) -> tuple[float, float, float, float]:
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def linha_pintada(px: float) -> tuple[float, float, float]:
    """(altura, passo, contorno) em px de uma linha do letreiro à mão (elementos_comum.linhaPintada). A altura é a do desenho mais
    alto e mais fundo (Á, Ç, g) JÁ COM o contorno: medida só pela letra, uma linha entrava no contorno da outra (22/12)."""
    cont = max(6.0, px * 0.16)
    try:
        b = _fonte(CAVEAT, 200).getbbox("ÁÉÇÃgjpqQ", anchor="ls")
        alt = (b[3] - b[1]) * px / 200.0
    except Exception:  # noqa: BLE001 - sem a fonte: o maior caso
        alt = 1.2 * px
    return alt + cont, alt + cont + px * 0.05, cont


def tamanho_letreiro(textos: list[str], px: float) -> tuple[float, float]:
    alt, passo, cont = linha_pintada(px)
    return max([largura(t, CAVEAT, px) for t in textos] or [0]) + cont, alt + passo * max(0, len(textos) - 1)


def tamanho_foto(props: dict, W: int = W_PADRAO) -> tuple[float, float]:
    """Largura e altura (px) da peça da foto_flutuante, sem o giro."""
    lw = W * float(props.get("largura") or 0.36)
    if props.get("moldura") == "adesivo":
        return lw, lw * 1.26                        # recorte do cliente: o kit limita a altura a 1,2 x a largura
    if props.get("moldura") == "coracao":
        return lw, lw * 0.98
    ml, mt, mb, mbl, prop = FOTO_FORMA.get(str(props.get("moldura") or "polaroid"), FOTO_FORMA["polaroid"])
    jw = lw * (1 - 2 * ml)
    return lw, jw / float(props.get("proporcao") or prop) + lw * (mt + (mbl if props.get("texto") else mb))


@functools.lru_cache(maxsize=1)
def janelas_elementos() -> dict[str, dict]:
    """{modelo: {entra, sai}} em segundos, lido do arquivo do kit (kit/janelas_elementos.js): os mesmos números com que os modelos
    animam e medem o «seguro» deles. 22/12 (revisão): fora dessa janela o elemento está pousado e vale a zona segura."""
    txt = (config.KIT / "kit" / "janelas_elementos.js").read_text(encoding="utf-8")
    ini = txt.index("{", txt.index("export const JANELAS"))
    return json.loads(txt[ini:txt.rindex("}") + 1])


def pousando(camada: dict, t: float) -> bool:
    """O elemento está entrando ou saindo no instante `t` (a peça ainda atravessa a borda da tela)?"""
    j = janelas_elementos().get(str(camada.get("modelo") or ""))
    return bool(j) and (t < float(camada["de"]) + j["entra"] - 1e-6 or t > float(camada["ate"]) - j["sai"] + 1e-6)


@functools.lru_cache(maxsize=1)
def metade_do_coracao() -> tuple[tuple[float, float], ...]:
    """Metade direita do coração do kit (elementos_comum.coracao), da covinha à ponta, em fração da largura e a partir do centro."""
    import math
    return tuple((abs(math.sin(a)) ** (2 if math.cos(a) < 0 else 2.5) / 2,
                  0.92 * (-(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 29.5 - 0.07))
                 for a in (math.pi * k / 90 for k in range(91)))


def caixas_elemento(camada: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> list[tuple[float, float, float, float]]:
    """As caixas (px) de um elemento pousado. Uma só para as figuras; várias em fila para a seta (a caixa única de uma seta em
    diagonal reservaria um retângulo vazio) e a do recado dela."""
    p, mod = camada.get("props") or {}, str(camada.get("modelo") or "")
    cx, cy = W * float(p.get("x", 0.5)), H * float(p.get("y", 0.4 if mod in ("seta", "destaque", "foto_flutuante") else 0.35))
    if mod == "emoji":
        w = W * float(p.get("tamanho") or 0.24)
        return [_em_volta(cx, cy, w * 1.14, w * 1.14)]
    if mod == "adesivo":
        w = W * float(p.get("tamanho") or 0.34)
        return [_em_volta(cx, cy, w * 1.2, w * 1.2)]
    if mod == "icone_linha":
        w = W * float(p.get("tamanho") or 0.2)
        return [_em_volta(cx, cy, w * 1.1, w * 1.1)]
    if mod == "coracao":
        w = W * float(p.get("tamanho") or 0.24)
        return [_em_volta(cx, cy, w * 1.14, w * 1.14)]
    if mod == "texto_balcao":                       # `y` é a borda: o texto fica em cima dela
        px = W * float(p.get("corpo") or 0.12)
        w, h = tamanho_letreiro([str(t) for t in p.get("linhas") or []][:2], px)
        yb = H * float(p.get("y", 0.6))
        r = px * 0.35 if p.get("borda") else 0.0
        return [(cx - w / 2 - 8 - r, yb - h - w * 0.02 - 6, cx + w / 2 + 8 + r, yb + (max(12.0, px * 0.12) * 1.8 if r else 0.0))]
    if mod == "lista_mao":
        px = W * float(p.get("corpo") or 0.075)
        w, h = tamanho_letreiro([str(i.get("texto")) for i in p.get("itens") or []], px)
        return [_em_volta(cx, cy, w + px * 0.95 + 16, h + w * 0.03 + 10)]
    if mod == "foto_flutuante":
        w, h = tamanho_foto(p, W)
        s, c = 0.1, 0.995                           # giro de pouso de até 5 graus e o balanço do respiro
        return [_em_volta(cx, cy, w * c + h * s, h * c + w * s + 14)]
    if mod == "destaque":
        esp = float(p.get("espessura") or 18)
        w, h = W * float(p.get("largura") or 0.34), H * float(p.get("altura") or 0.14)
        if p.get("forma") == "sublinhado":
            return [_em_volta(cx, cy + h / 2 + esp * 0.7, w * 1.04 + esp, esp * 5 + w * 0.04)]
        if p.get("forma") == "risco":
            return [_em_volta(cx, cy + esp * 0.5, w * 1.04 + esp, esp * 4 + w * 0.17)]
        return [_em_volta(cx, cy, w * 1.12 + esp * 2 + h * 0.08, h * 1.12 + esp * 2 + w * 0.08)]
    if mod == "seta":
        esp = float(p.get("espessura") or 20)
        if isinstance(p.get("origem"), (list, tuple)):
            qx, qy = W * float(p["origem"][0]), H * float(p["origem"][1])
        else:
            import math
            g, comp = math.radians(float(p.get("angulo", 135))), W * float(p.get("comprimento") or 0.24)
            qx, qy = cx + math.cos(g) * comp, cy + math.sin(g) * comp
        comp_px = ((qx - cx) ** 2 + (qy - cy) ** 2) ** 0.5
        # a barriga da curva e as farpas (o laço, que o kit pode sortear sem `estilo`, dá uma volta mais larga); cauda e ponta
        meio, pontas, n = max(esp * 5, (0.42 if p.get("estilo") in ("curva", "reta") else 0.82) * comp_px + esp), esp * 4, 5
        out = [_em_volta(qx + (cx - qx) * k / n, qy + (cy - qy) * k / n, *([pontas if k in (0, n) else meio] * 2)) for k in range(n + 1)]
        if p.get("texto"):
            px = float(p.get("corpo") or NOTA_SETA_PX)
            nw, nh = largura(str(p["texto"]), CAVEAT, px) + px * 0.14 + 28, px + 16
            comp = max(1.0, ((cx - qx) ** 2 + (cy - qy) ** 2) ** 0.5)
            ux, uy = (cx - qx) / comp, (cy - qy) / comp
            nx = max(ZONA["esquerda"] + 6, min(W - ZONA["direita"] - 6 - nw, qx - nw / 2 - ux * nw * 0.42))
            ny = max(ZONA["topo"] + 6, min(H - ZONA["base"] - 6 - nh, qy - nh / 2 - uy * nh * 0.85))
            out.append((nx - 6, ny - nw * 0.05, nx + nw + 6, ny + nh + nw * 0.05))
        return out
    return []


def caixa_elemento(camada: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float] | None:
    cs = caixas_elemento(camada, W, H)
    return (min(c[0] for c in cs), min(c[1] for c in cs), max(c[2] for c in cs), max(c[3] for c in cs)) if cs else None


def caixa_camada(camada: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float] | None:
    """A caixa (px do quadro 9:16 de referência) de uma camada de texto do `motion`, ou None quando o modelo não é texto
    que se mede aqui (transição, cartão de tela cheia, fecho, legenda: a legenda tem as páginas dela em `layout_legenda`)."""
    p = camada.get("props") or {}
    mod = str(camada.get("modelo") or "")
    try:
        if mod.startswith("gancho"):
            return caixa_gancho(p, W, H)
        if mod == "rotulo":
            return caixa_rotulo(p, W)
        if mod == "chip":
            return caixa_chip(p, W, H)
        if mod == "chip_serie":                         # canto de baixo, placa mais baixa que o chip de nome (topo ~1365)
            return (ZONA["esquerda"], H - ZONA["base"] - 115.0, W - ZONA["direita"], H - ZONA["base"])
        if mod == "palavra_tela":
            return caixa_palavra_tela(p, W, H)
        if mod == "palavra_cores":
            return caixa_palavra_cores(p, W, H)
        if mod == "minimapa":
            return caixa_minimapa(p, W, H)
        if mod in ELEMENTOS:                            # 22/12: a grade conta os elementos na tela
            return caixa_elemento(camada, W, H)
    except Exception:  # noqa: BLE001 - prop estranha de EDL antigo: a camada não entra na conta (nunca quebra)
        return None
    return None


def sobrepoe(a, b, tol: float = 4.0) -> bool:
    """Duas caixas (x0, y0, x1, y1) se cruzam por mais de `tol` px nos dois eixos."""
    return min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol
