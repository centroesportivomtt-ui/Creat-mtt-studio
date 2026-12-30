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
import math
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


# 22/12 (tipografia variada): `props.fonte` (estilo de legenda, par tipográfico do filme) é um CORTE de assets/fonts/fontes.json, o
# mesmo que o kit carrega (kit/fontes.js). A largura sai do MESMO arquivo, no mesmo peso (eixos da fonte variável) e com o mesmo
# corpo óptico do Chromium. Antes toda legenda era medida como Inter: numa condensada a caixa saía 40% larga demais e numa
# grotesca larga saía curta (a legenda cobria o rosto sem ninguém saber). Prova: tests/test_tipografia_medida.py (erro até 3%).
@functools.lru_cache(maxsize=1)
def cortes() -> dict:
    """{corte: ficha} de assets/fonts/fontes.json; {} se o manifesto não abre (tudo volta à fonte do modelo)."""
    try:
        return json.loads((FONTES / "fontes.json").read_text(encoding="utf-8")).get("cortes") or {}
    except (OSError, ValueError):
        return {}


def corte_ou(props: dict, campo: str, padrao: str) -> str:
    """O corte pedido em `props[campo]` se ele existe no kit; senão `padrao` (o que o kit também faz)."""
    c = props.get(campo)
    return c if isinstance(c, str) and c in cortes() else padrao


@functools.lru_cache(maxsize=128)
def _fonte_corte(ident: str, opsz: float | None):
    """A fonte do corte a 1000 px, com o peso dele. `opsz`: o corpo em que o texto vai à tela (o Chromium casa o eixo óptico)."""
    from PIL import ImageFont
    c = cortes()[ident]
    f = ImageFont.truetype(str(FONTES / c["arquivo"]), 1000)
    if c.get("eixos"):
        f.set_variation_by_axes([min(mx, max(mn, c["peso"])) if tag == "wght" else min(mx, max(mn, opsz or pad)) if tag == "opsz" else pad
                                 for tag, mn, pad, mx in c["eixos"]])
    return f


def _largura_corte(txt: str, ident: str, px: float, ls_em: float) -> float:
    tem_opsz = any(e[0] == "opsz" for e in cortes()[ident].get("eixos") or [])
    f = _fonte_corte(ident, float(round(px)) if tem_opsz else None)
    try:
        w = float(f.getlength(txt, features=["-liga", "-clig"]))
    except (KeyError, ValueError, OSError):            # Pillow sem a libraqm: sem as opções de ligadura (kerning da tabela kern)
        w = float(f.getlength(txt))
    return w * px / 1000.0 + ls_em * px * len(txt)


def _em(v, padrao: float = 0.0) -> float:
    """"0.02em" -> 0.02 (o `em` de kit/fontes.js)."""
    m = re.match(r"\s*(-?\d*\.?\d+)", str(v)) if v is not None else None
    return float(m.group(1)) if m else padrao


def _na_caixa(t: str, caixa: str) -> str:
    return t.upper() if caixa == "alta" else t.lower().replace("r$", "R$") if caixa == "baixa" else t


def largura(txt: str, arquivo: str, px: float, ls_em: float = 0.0) -> float:
    """Largura em px do texto numa linha (com letter-spacing em em, como o CSS: um espaçamento por letra). `arquivo`: o arquivo
    de sempre (Anton, Inter) ou o nome de um corte de fontes.json."""
    if not txt:
        return 0.0
    px = max(1.0, float(px))
    if arquivo in cortes():
        try:
            return _largura_corte(txt, arquivo, px, ls_em)
        except Exception:  # noqa: BLE001 - arquivo da fonte ausente ou ilegível: a média conservadora de baixo
            return (0.62 + ls_em) * px * len(txt)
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


def da_letra(props: dict) -> bool:
    """23/12: a camada está com a letra do filme (contorno grosso, sem placa: `daLetra` de gancho.js e rotulo.js)."""
    return bool(props.get("letra") and props.get("corContorno")) and corte_ou(props, "fonte", ANTON) != ANTON


def gancho_centrado(props: dict) -> bool:
    return da_letra(props) and bool(props.get("centro"))


def tamanho_gancho(props: dict, W: int = W_PADRAO) -> list[float]:
    """Corpo (px) de cada linha do título, a conta do gancho.js (ajustar na largura útil, entre 34 e `maximo`)."""
    x0 = props.get("x", ZONA["margem"])
    larg = (W - ZONA["direita"] - ZONA["esquerda"] - 28) if gancho_centrado(props) else min(W * float(props.get("largura") or 0.84), W - x0 - ZONA["direita"] - 8)
    troca = props.get("troca") or None
    fonte = corte_ou(props, "fonte", ANTON)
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
            w100 = largura(v + pt if fonte == ANTON else (v + pt).upper(), fonte, 100)
            tams.append(max(34, min(float(props.get("maximo") or 300), int((larg / 1.03) / max(1e-6, w100) * 100))))
        out.append(float(min(tams)))
    return out


def _vaos_gancho(props: dict, tams: list[float], gap: float) -> list[float]:
    """O vão entre as linhas do título: `gap`; com fonte própria, o que a tinta e o contorno das duas linhas pedem (gancho.js)."""
    F = corte_ou(props, "fonte", ANTON)
    if F == ANTON:
        return [gap] * max(0, len(tams) - 1)
    out, pe = [], 0.0
    base = (0.92 - 1.2) / 2 + float(cortes()[F]["sobe"])
    troca = props.get("troca") or {}
    for ln, px in zip(props.get("linhas") or [], tams):
        ps = _palavras_gancho(ln)
        txt = " ".join(w["t"] for w in ps) + (f" {troca.get('para', '')}." if troca else "") + ("." if any(w["ponto"] for w in ps) else "")
        a, d = (v / 100 for v in _tinta(txt.upper(), F, 100))
        fora = traco_estilo(px, {"contorno": 0.13, "tetoTraco": 28} if da_letra(props) else {"contorno": 0.08}) / 2
        out.append(max(gap, math.floor(pe + (a - base) * px + fora + gap + 0.5)))
        pe = (d - (0.92 - base)) * px + fora
    return out[1:]


def batidas_do_titulo(props: dict) -> list[list[str]]:
    """As linhas de cada tempo do título (kit: gancho.js, `batidas`), ou [] quando ele fica inteiro na tela."""
    bs, ls = props.get("batidas") or [], list(props.get("linhas") or [])
    if len(bs) < 2 or sum(int(b["n"]) for b in bs) != len(ls) or props.get("troca"):
        return []
    fins = [sum(int(b["n"]) for b in bs[:k + 1]) for k in range(len(bs))]
    return [ls[a:b] for a, b in zip([0, *fins], fins)]


def caixa_gancho(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) do título do gancho com as cantoneiras, em px do quadro. Título em batidas: a caixa que cabe todas."""
    if (gr := batidas_do_titulo(props)):
        cs = [caixa_gancho({**props, "batidas": None, "linhas": ls}, W, H) for ls in gr]
        return min(c[0] for c in cs), min(c[1] for c in cs), max(c[2] for c in cs), max(c[3] for c in cs)
    tams = tamanho_gancho(props, W)
    gap = float(props.get("entrelinha") or 6)
    linhas = sum(t * 0.92 for t in tams) + sum(_vaos_gancho(props, tams, gap))
    # o kit centra o bloco com a sobrelinha contada como 28 + 18 px, mas no DOM ela ocupa a linha inteira da JetBrains Mono
    # (28 px x 1,32 + 18 = 55 px): o pé real do bloco fica 9 px abaixo da conta do kit (medido no Super Kal v5)
    alt_kit = (28 + 18 if props.get("sobrelinha") else 0) + linhas
    alt_real = (SOBRELINHA_REAL if props.get("sobrelinha") else 0) + linhas
    yc = H * float(props.get("y", GANCHO_Y))
    x0 = float(props.get("x", ZONA["margem"]))
    fonte = corte_ou(props, "fonte", ANTON)
    alta = (lambda t: t) if fonte == ANTON else str.upper      # com fonte própria a medida é a da caixa alta que vai à tela
    larg = max([largura(alta(" ".join(w["t"] for w in _palavras_gancho(ln))), fonte, t) for ln, t in zip(props.get("linhas") or [], tams)] or [0])
    top = round(yc - alt_kit / 2)
    if gancho_centrado(props):
        x0 = (ZONA["esquerda"] + W - ZONA["direita"] - larg) / 2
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
    s = _nu(t)          # 22/12: número nunca é palavra curta («49» é o preço, não um artigo)
    return not re.search(r"\s", str(t).strip()) and bool(s) and not re.search(r"[0-9]", s) and (len(s) <= 2 or s in CURTAS)


def _palavras_cineticas(props: dict) -> list[dict]:
    """As palavras da camada como o kit as lê (passo 1 de legenda_cinetica.js): `t` na caixa do estilo, `b` como veio."""
    cruas = []
    proprio = bool(props.get("fonte"))                 # os campos do estilo só valem com `fonte` (a regra do kit)
    padrao = "alta" if props.get("reta") else "baixa"     # 23/12: `reta` = linha reta e caixa alta (a mesma conta do kit)
    cx_p = str(props.get("caixa") or padrao) if proprio else padrao
    cx_k = str(props.get("caixaChave") or cx_p) if proprio else padrao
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
        cruas.append({"t": t if cru else _na_caixa(t, cx_k if chave else cx_p), "b": t, "i": i, "f": f if f > i else i + 0.25, "chave": chave, "cor": bool(w.get("cor"))})
    cruas.sort(key=lambda w: w["i"])
    return cruas


def _unidades(ws: list[dict]) -> list[dict]:
    """A curta colada na seguinte vira uma unidade só (`unidades` de legenda_cinetica.js); `partes` = as palavras dela."""
    from motor.etapas.montagem import sentido as S
    g, lista, k = S.colas([{"t": w["b"], "i": w["i"], "f": w["f"], "chave": w["chave"]} for w in ws], COLA), [], 0
    while k < len(ws):
        w, junto = ws[k], ws[k:k + 2] if g[k] else ws[k:k + 1]
        lista.append({"t": " ".join(x["t"] for x in junto), "i": w["i"], "f": junto[-1]["f"], "chave": w["chave"] and not g[k], "partes": junto})
        k += len(junto)
    return lista


def paginas_cineticas_kit(props: dict) -> list[list[dict]]:
    """As páginas e as unidades que o kit desenha (passos 2 e 3 de legenda_cinetica.js). 22/12: a página quebra pelo sentido
    (montagem/sentido.py, o espelho de kit/sentido.js) sobre o texto como veio, e a cola é feita dentro da página."""
    from motor.etapas.montagem import sentido as S
    por = int(props.get("porPagina") or 5)
    cruas = _palavras_cineticas(props)
    brutas = [{"t": w["b"], "i": w["i"], "f": w["f"], "chave": w["chave"]} for w in cruas]
    pags: list[list[dict]] = []
    inteira = props.get("inteira") and props.get("fonte") and brutas       # 23/12: a página vem pronta do motor
    for a, b in [[0, len(brutas)]] if inteira else S.faixas(brutas, por, True, props.get("marcas") or ()):
        if all(S.vazia(w["t"]) for w in brutas[a:b]):
            continue                                   # página só de palavras vazias não é desenhada
        pags.append(_unidades(cruas[a:b]))
    for p in pags:
        if len(p) > 1 and _curta(p[0]["t"]) and p[1]["i"] - p[0]["i"] <= COLA:
            p[0]["i"] = p[1]["i"]
    return pags


AR_RETA = 0.1          # 23/12: o ar a mais no espaço dentro da unidade (word-spacing do kit) com `reta` e a Inter Black apertada


def _mede_unidade(props: dict, F: str, tam: float, ls: float, ar: float):
    """(a largura de uma unidade, o vão entre duas) da letra comum, a conta de `medirU` de legenda_cinetica.js: com `vao` ou `escalaCor` (a letra
    do filme) cada palavra é medida no corpo dela, com o mesmo vão dentro e fora da cola."""
    proprio = F != INTER_BLACK
    vao = tam * (float(props["vao"]) if proprio and props.get("vao") is not None else 0.32)
    esc = float(props.get("escalaCor") or 1) if proprio else 1.0
    if proprio and (props.get("vao") is not None or esc != 1.0):
        return (lambda u: sum(largura(x["t"], F, tam * (esc if x.get("cor") else 1.0), ls) for x in u["partes"]) + vao * (len(u["partes"]) - 1)), vao
    return (lambda u: largura(u["t"], F, tam, ls) + ar * tam * u["t"].count(" ")), vao


def largura_maior_cinetica(props: dict) -> float:
    """22/12 (piso de leitura): a largura, em px a 100 px de corpo, da unidade comum mais larga da camada (a chave tem a conta dela).
    O overlay usa para o piso do tamanho nunca passar da largura útil."""
    F = corte_ou(props, "fonte", INTER_BLACK)
    ls = -0.035 if F == INTER_BLACK else _em(props.get("espaco"))
    ar = AR_RETA if props.get("reta") and F == INTER_BLACK else 0.0
    pags = paginas_cineticas_kit(props)
    mede, vao = _mede_unidade(props, F, 100.0, ls, ar)
    larguras = [mede(w) for pag in pags for w in pag if not w["chave"]]
    if props.get("semSolta"):                            # 23/12: o artigo ou a preposição sempre cabe com a palavra seguinte
        from motor.etapas.montagem import sentido as S
        ws = [[x for w in pag if not w["chave"] for x in w["partes"]] for pag in pags]
        larguras += [mede({"t": f"{a['t']} {b['t']}", "partes": [a, b]}) for pag in ws for a, b in zip(pag, pag[1:]) if S.solta(a["b"])]
    return max(larguras, default=0.0)


def _em_linhas_inteiras(pag: list[dict], mede, vao: float, larg: float, forte: bool = False) -> list[dict]:
    """23/12 (`semSolta`): a página com a linha decidida palavra a palavra e a cola feita dentro de cada linha (o mesmo passo de
    legenda_cinetica.js). Cada unidade sai com o número da `linha`."""
    from motor.etapas.montagem import sentido as S
    k = next((j for j, w in enumerate(pag) if w["chave"]), -1)
    nova, r = [], 0
    for lado in ([pag] if k < 0 else [pag[:k], [pag[k]], pag[k + 1:]]):
        ws = [x for w in lado for x in w["partes"]]

        def da_linha(a, b, ws=ws):
            us = _unidades(ws[a:b])
            return sum(mede(u) for u in us) + vao * (len(us) - 1)
        for a, b in [[0, 1]] if k >= 0 and lado and lado[0] is pag[k] else S.linhas([w["b"] for w in ws], da_linha, larg, forte):
            nova += [{**u, "linha": r} for u in _unidades(ws[a:b])]
            r += 1
    nova[0]["i"] = pag[0]["i"]
    return nova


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
    F = corte_ou(props, "fonte", INTER_BLACK)           # 22/12: o corte do estilo; sem ele, a Inter Black apertada de sempre
    FK = corte_ou(props, "fonteChave", F) if F != INTER_BLACK else INTER_BLACK
    ls, lsK = (-0.035, -0.055) if F == INTER_BLACK else (_em(props.get("espaco")), _em(props.get("espacoChave"), _em(props.get("espaco"))))
    balanco = (0.0 if props.get("reta") else 0.7) if F == INTER_BLACK or props.get("balanco") is None else float(props["balanco"])
    gira = 0.0 if F == INTER_BLACK else max(-4.0, min(4.0, float(props.get("inclinar") or 0)))
    hb, passo, degrau, folgaK = tam * 1.08, tam * float((props.get("entrelinha") if F != INTER_BLACK else None) or 1.12), (0.0 if props.get("reta") else tam * 0.22), tam * 0.12
    ar = AR_RETA if props.get("reta") and F == INTER_BLACK else 0.0
    mede, vao = _mede_unidade(props, F, tam, ls, ar)
    out = []
    pags = paginas_cineticas_kit(props)
    if props.get("semSolta"):
        pags = [_em_linhas_inteiras(pag, mede, vao, larg, props.get("semSolta") == 2) for pag in pags]
    for n, pag in enumerate(pags):
        k = next((j for j, w in enumerate(pag) if w["chave"]), -1)
        sk = tamK
        for j, w in enumerate(pag):
            if j == k:
                w100 = largura(w["t"], FK, 100, lsK)
                alvo = min(W * float(props.get("chaveLargura") or 0.62), R - L - 8)
                cabe = int((R - L - 8) / max(1e-6, w100) * 100)
                sk = min(cabe, max(tam * 1.8, min(tamK, int(alvo / max(1e-6, w100) * 100))))
                w["w"], w["h"] = largura(w["t"], FK, sk, lsK), sk * 0.96
                if F != INTER_BLACK:                   # o ar da gigante com o contorno (a conta de legenda_cinetica.js)
                    ta, td = (v / 100 for v in _tinta(w["t"], FK, 100))
                    linha, fora = float(cortes()[FK]["sobe"]) - 0.12, traco_estilo(sk, props) / 2
                    w["ar"] = (max(0.0, (ta - linha) * sk + fora), max(0.0, (td - (0.96 - linha)) * sk + fora))
            else:
                w["w"], w["h"] = mede(w), hb

        def em_linhas(ws):
            linhas = []
            for w in ws:
                if linhas and (linhas[-1][0]["linha"] == w["linha"] if "linha" in w else
                               len(linhas[-1]) < 2 and linhas[-1][0]["w"] + vao + w["w"] <= larg):
                    linhas[-1].append(w)
                else:
                    linhas.append([w])
            return linhas

        def por_linha(linha, r, y):
            lado = -1 if r % 2 == 0 else 1
            rw = sum(w["w"] for w in linha) + vao * (len(linha) - 1)
            x0 = cx + lado * tam * balanco - rw / 2
            x0 = min(max(x0, pL), pR - rw)
            for j, w in enumerate(linha):
                w["x"], w["y"] = x0, y - (degrau if j == 1 and len(linha) == 2 else 0)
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
                y += folgaK - (passo - hb) + ch.get("ar", (0.0, 0.0))[0]
            ch["x"], ch["y"] = cx - ch["w"] / 2, y
            y += ch["h"] + folgaK + (ch.get("ar", (0.0, 0.0))[1] if lD else 0.0)
        for ln in lD:
            d = degrau if len(ln) == 2 else 0
            por_linha(ln, r, y + d)
            r += 1
            y += passo + d
        topo = min(w["y"] for w in pag)
        base = max(w["y"] + w["h"] for w in pag)
        prox = pags[n + 1][0]["i"] if n + 1 < len(pags) else None
        out.append({"i": pag[0]["i"], "f": pag[-1]["f"], "prox": prox,
                    "rects": [_girado((w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]), gira if j == k else 0.0, eixo=0.55)
                              for j, w in enumerate(pag)],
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


# ---------------------------------------------------------------- 22/12: legenda, adesivo e cinema com fonte própria (a conta do kit)
def _girado(r: tuple, graus: float, centro: tuple | None = None, eixo: float = 0.5) -> tuple[float, float, float, float]:
    """A caixa que envolve `r` girada de `graus` em torno de `centro` (padrão: o meio dela, com a altura em `eixo`)."""
    if not graus:
        return r
    ox, oy = centro or ((r[0] + r[2]) / 2, r[1] + (r[3] - r[1]) * eixo)
    a = math.radians(graus)
    pts = [(ox + (x - ox) * math.cos(a) - (y - oy) * math.sin(a), oy + (x - ox) * math.sin(a) + (y - oy) * math.cos(a))
           for x in (r[0], r[2]) for y in (r[1], r[3])]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def _tokens_pagina(props: dict, caixa: str) -> list[list[dict]]:
    """Páginas de `legenda` e `legenda_adesivo` como o kit as monta: `quebra` ou `porPagina`, sem o ponto final (que vira um
    "." à parte), `*palavra*` = chave, `~marca` com a caixa original."""
    por = int(props.get("porPagina") or 3)
    pags: list[list[dict]] = []
    for w in props.get("palavras") or []:
        t = str(w.get("p", ""))
        ponto = bool(re.search(r"\.\*?$", t))
        t = re.sub(r"\.(\*?)$", r"\1", t)
        m = re.match(r"^\*(.*)\*([,;:!?]*)$", t)
        chave = bool(m)
        if m:
            t = m.group(1) + m.group(2)
        cru = t.startswith("~")
        b = t[1:] if cru else t
        t = b if cru else _na_caixa(t, caixa)
        i = float(w.get("i", 0))
        item = {"t": t + ("." if ponto else ""), "b": b + ("." if ponto else ""), "chave": chave, "i": i, "f": float(w.get("f", i + 0.25))}
        if not pags or w.get("quebra") or len(pags[-1]) >= por:
            pags.append([item])
        else:
            pags[-1].append(item)
    return pags


# (margem de cada palavra em em, escala da chave, espaço, graus) do modelo quando o estilo não diz
_FLUXO = {"legenda": (0.12, 1.22, 0.0, 0.0), "legenda_adesivo": (0.26, 1.18, 0.01, 2.2)}


def traco_estilo(px: float, props: dict) -> int:
    """O traço (px) do contorno de um estilo com fonte própria (tracoEstilo de kit/destaque.js): metade fica fora da letra."""
    return min(int(props.get("tetoTraco") or 20), max(8, math.floor(px * float(props.get("contorno") or 0.055) + 0.5)))


def _entrelinha(pag: list[dict], fora: float, pe: float) -> float:
    """A menor entrelinha em que o contorno de uma linha não encosta na outra (entrelinhaCom de kit/fontes.js)."""
    sobras = []
    for w in pag:
        a, d = (v / 100 for v in _tinta(re.sub(r"\.$", "", w["t"]), w["fonte"], 100))
        c = cortes()[w["fonte"]]
        sobras.append(max(a - float(c["sobe"]), d + pe - float(c["desce"])))
    return 1.2 + 2 * (max(sobras) + fora + 0.015)


def layout_fluxo(props: dict, modelo: str, W: int = W_PADRAO, H: int = H_PADRAO) -> list[dict]:
    """`legenda` e `legenda_adesivo` com `fonte` própria: uma entrada por página, com a caixa de cada palavra (a linha quebra
    como no Chromium: palavras em sequência até a largura útil, centradas, alinhadas pela linha de base)."""
    marg, esc_p, ls_p, gira_p = _FLUXO[modelo]
    F = corte_ou(props, "fonte", ANTON)
    FK = corte_ou(props, "fonteChave", F)
    esc, lh_min, ls = float(props.get("escalaChave") or esc_p), float(props.get("entrelinha") or 1.0), _em(props.get("espaco"), ls_p)
    gira = float(props["inclinar"]) if props.get("inclinar") is not None else gira_p
    tam = float(props.get("tamanho") or 104)
    larg = min(W * float(props.get("largura") or 0.78), W - 2 * round(W * 0.111))
    pags = _tokens_pagina(props, str(props.get("caixa") or "alta"))
    ficha = cortes()

    def alturas(ident: str, px: float, lh: float) -> tuple[float, float]:      # (acima, abaixo) da linha de base na caixa da palavra
        sobe = float((ficha.get(ident) or {}).get("sobe", 0.95))
        a = px * ((lh - 1.2) / 2 + sobe)
        return a, px * lh - a
    out = []
    for n, pag in enumerate(pags):
        for w in pag:
            w["fonte"], w["esc"] = (FK, esc) if w["chave"] else (F, 1.0)
        ems = [(largura(w["t"], w["fonte"], 100, ls) / 100 + 2 * marg) * w["esc"] for w in pag]
        maior = max(ems)
        if props.get("semSolta"):                        # 23/12: a preposição sempre cabe com a palavra seguinte
            from motor.etapas.montagem import sentido as S
            maior = max([maior, *(ems[k] + ems[k + 1] for k in range(len(pag) - 1) if S.solta(pag[k]["t"]))])
        px = float(int(larg / maior)) if maior * tam > larg else tam
        lh = max(lh_min, _entrelinha(pag, float(props.get("contorno") or 0.16) / 2, 0.07) if modelo == "legenda_adesivo" else
                 _entrelinha(pag, traco_estilo(px, props) / 2 / px, 0.05 if props.get("sombra") == "dura" else 0.0))
        linhas: list[list[dict]] = []
        usado = 0.0
        for w in pag:
            w["px"] = px * w["esc"]
            w["w"] = largura(w["t"], w["fonte"], w["px"], ls)
        if props.get("semSolta"):                        # 23/12: a divisão do kit (`linhas`), não a gulosa do navegador
            from motor.etapas.montagem import sentido as S
            linhas = [pag[a:b] for a, b in S.linhas([w["b"] for w in pag], lambda a, b, pag=pag: sum(w["w"] + 2 * marg * w["px"] for w in pag[a:b]), larg + 0.5, props["semSolta"] == 2)]
        for w in pag if not linhas else ():
            cheio = w["w"] + 2 * marg * w["px"]
            if linhas and usado + cheio <= larg + 0.5:
                linhas[-1].append(w)
                usado += cheio
            else:
                linhas.append([w])
                usado = cheio
        rects, y = [], 0.0
        for ln in linhas:
            alts = [alturas(w["fonte"], w["px"], lh) for w in ln] + [alturas(F, px, lh)]
            acima, abaixo = max(a for a, _ in alts), max(b for _, b in alts)
            x = W / 2 - sum(w["w"] + 2 * marg * w["px"] for w in ln) / 2
            for w, (a, b) in zip(ln, alts):
                x += marg * w["px"]
                rects.append((x, y + acima - a, x + w["w"], y + acima + b))
                x += w["w"] + marg * w["px"]
            y += acima + abaixo
        lado = -1 if modelo == "legenda_adesivo" and n % 2 == 0 else 1
        rects = [_girado(r, lado * gira, (W / 2, y / 2)) for r in rects]
        prox = pags[n + 1][0]["i"] if n + 1 < len(pags) else None
        # o kit centra o bloco em `y` sem prender na zona: a caixa prevista também não (topo e base simétricos em volta do centro)
        out.append({"i": pag[0]["i"], "f": pag[-1]["f"], "prox": prox, "rects": rects, "topo": 0.0, "base": y, "topoZ": 0.0, "baseZ": float(H),
                    "px": px})
    return out


def _tinta(txt: str, ident: str, px: float) -> tuple[float, float]:
    """(acima, abaixo) da linha de base que as letras de `txt` ocupam (o actualBoundingBox do canvas)."""
    try:
        if ident in cortes():
            b = _fonte_corte(ident, float(round(px))).getbbox(txt, anchor="ls")
            return -b[1] * px / 1000.0, b[3] * px / 1000.0
        b = _fonte(ident, 100).getbbox(txt, anchor="ls")
        return -b[1] * px / 100.0, b[3] * px / 100.0
    except Exception:  # noqa: BLE001
        return 0.74 * px, 0.2 * px


def layout_cinema(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> list[dict]:
    """`legenda_cinema` com `fonte` própria: as linhas da página (apoio, frase-chave, apoio) empilhadas pela tinta, como o kit."""
    F, FK = corte_ou(props, "fonte", INTER), corte_ou(props, "fonteChave", "instrument_italica")
    ls = _em(props.get("espaco"), 0.2)
    tam, tamK = float(props.get("tamanho") or round(H * 0.022)), float(props.get("tamanhoChave") or round(H * 0.085))
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    larg = min(W * float(props.get("largura") or 0.8), R - L)
    cx_l, cx_k = str(props.get("caixa") or "alta"), str(props.get("caixaChave") or "baixa")
    ws = []
    for w in props.get("palavras") or []:
        t = str(w.get("p", "")).strip()
        m = re.match(r"^\*(.+)\*([,;:!?.]*)$", t)
        chave = bool(w.get("chave")) or bool(m)
        t = m.group(1) + m.group(2) if m else t
        cru = t.startswith("~")
        if t.strip("~"):
            ws.append({"t": t[1:] if cru else _na_caixa(t, cx_k if chave else cx_l), "b": t[1:] if cru else t, "chave": chave})
    if not ws:
        return []

    def linhas(itens: list[dict], px: float) -> list[dict]:
        out: list[list[str]] = []
        if props.get("semSolta"):                        # 23/12: a divisão do kit (`linhas`), não a gulosa
            from motor.etapas.montagem import sentido as S
            ts = [w["t"] for w in itens]
            out = [ts[a:b] for a, b in S.linhas([w["b"] for w in itens], lambda a, b: largura(" ".join(ts[a:b]), F, px, ls) - ls * px, larg, props["semSolta"] == 2)]
        for w in itens if not out else ():
            if out and largura(" ".join(out[-1] + [w["t"]]), F, px, ls) - ls * px <= larg:
                out[-1].append(w["t"])
            else:
                out.append([w["t"]])
        return [{"w": largura(" ".join(ln), F, px, ls) - ls * px, "v": _tinta(" ".join(ln), F, px)} for ln in out]
    k = next((j for j, w in enumerate(ws) if w["chave"]), -1)
    itens = []
    if k < 0:
        itens = [{**ln, "gap": tam * 0.62} for ln in linhas(ws, tam)]
    else:
        pxA, pxB = round(tam * float(props.get("acima") or 1.0)), round(tam * float(props.get("abaixo") or 1.3))
        itens += [{**ln, "gap": pxA * 0.55} for ln in linhas(ws[:k], pxA)]
        w100 = max(1e-6, largura(ws[k]["t"], FK, 100))
        alvo = min(W * float(props.get("chaveLargura") or 0.8), R - L - 8)
        sk = max(round(tam * 1.6), min(tamK, int(alvo / w100 * 100)))
        sk = min(sk, int((R - L - 8) / w100 * 100))
        itens.append({"w": largura(ws[k]["t"], FK, sk), "v": _tinta(ws[k]["t"], FK, sk), "gap": tam * 0.5})
        itens += [{**ln, "gap": pxB * 0.55} for ln in linhas(ws[k + 1:], pxB)]
    rects, y = [], 0.0
    for j, it in enumerate(itens):
        if j:
            y += max(itens[j - 1]["gap"], it["gap"])
        x = min(max(W / 2 - it["w"] / 2, L), R - it["w"])
        alt = it["v"][0] + it["v"][1]
        rects.append((x, y, x + it["w"], y + alt))
        y += alt
    topoZ = max(ZONA["topo"] + 12, H * props["topo"] if props.get("topo") is not None else 0)
    baseZ = min(H - ZONA["base"] - 12, H * props["base"] if props.get("base") is not None else float("inf"))
    return [{"i": None, "f": None, "rects": rects, "topo": 0.0, "base": y, "topoZ": topoZ, "baseZ": baseZ, "y_padrao": 0.72}]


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
    if p.get("fonte") in cortes() and camada.get("modelo") in _FLUXO:      # 22/12: a conta exata, página a página
        pags = layout_fluxo(p, camada["modelo"], W, H)
        for pg in pags:
            pg["de"], pg["ate"] = max(de, pg["i"]), min(ate, pg["prox"] if pg["prox"] is not None else ate)
        return [pg for pg in pags if pg["ate"] > pg["de"]]
    if p.get("fonte") in cortes() and camada.get("modelo") == "legenda_cinema":
        pags = layout_cinema(p, W, H)
    else:
        pags = layout_bloco(p, camada.get("modelo", "legenda"), W, H)
    for pg in pags:
        pg["de"], pg["ate"] = de, ate
    return pags


# ---------------------------------------------------------------- rótulo e chip (obstáculos)
def linhas_rotulo(props: dict, W: int = W_PADRAO) -> int:
    """22/12 (conferência: com o corpo de celular o título de 33 a 36 letras quebra em 2 linhas no quadro e a grade contava uma,
    55 px a menos): em quantas linhas o kit escreve o título. O cartão vai de x até a zona segura (max-width do rotulo.js); dentro
    dele sobram a borda (5), o respiro (18 + 22), o ponto (16) e o vão (14). Quebra por palavra, como o navegador."""
    tam = float(props.get("tam") or 30)
    x = max(ZONA["esquerda"], min(float(props.get("x", 60)), W - ZONA["direita"] - 260))
    fonte = corte_ou(props, "fonte", INTER_BLACK)
    esp = 0.03 if fonte == INTER_BLACK else 0.01
    util = (W - ZONA["direita"] - x) - (45 if da_letra(props) else 75)
    n, linha = 1, ""
    for palavra in str(props.get("titulo", "")).split():
        tenta = f"{linha} {palavra}".strip()
        if linha and largura(tenta, fonte, tam, esp) > util:
            n, linha = n + 1, palavra
        else:
            linha = tenta
    return n


def caixa_rotulo(props: dict, W: int = W_PADRAO) -> tuple[float, float, float, float]:
    tam = float(props.get("tam") or 30)
    x = max(ZONA["esquerda"], min(float(props.get("x", 60)), W - ZONA["direita"] - 260))
    y = float(props.get("y", 400))
    fonte = corte_ou(props, "fonte", INTER_BLACK)
    n = linhas_rotulo(props, W)
    # título que quebra ocupa o cartão inteiro (até a zona segura) e uma linha a mais de altura
    w = (W - ZONA["direita"] - x) if n > 1 else 18 + (0 if da_letra(props) else 16 + 14) + largura(str(props.get("titulo", "")), fonte, tam, 0.03 if fonte == INTER_BLACK else 0.01) + 22
    h = 28 + n * tam * 1.21 + ((3 + float(props.get("tamSub") or 18) * 1.3) if props.get("sub") else 0)
    return (x, y, min(W - ZONA["direita"], x + w), y + h)


PLACAR_TAM = 84          # corpo do número do placar (placar.js); a legenda tem 94
PLACAR_TAM_CANTOS = 76   # contador à esquerda e relógio à direita: cada placa cabe no canto, fora da zona do rosto (camadas.ROSTO_PADRAO)


def caixa_placar(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """22/12: a placa do contador de itens e do cronômetro (placar.js, função `medidas`: a mesma conta, sem medir letra)."""
    r = lambda v: int(v + 0.5)                               # noqa: E731 - o Math.round do kit (o round do Python arredonda ,5 para o par)
    tam = max(56, r(float(props.get("tam") or PLACAR_TAM)))
    pad_h, pad_v, casa, barra = r(tam * 0.3), r(tam * 0.2), r(tam * 0.54), r(tam * 0.3)
    n_dig = len(str(max(1, r(float(props.get("total") or 1)))))
    tem_cont = props.get("mostra") != "relogio"
    w = pad_h * 2 + (n_dig * 2 * casa + barra if tem_cont else 0)
    tp = props.get("tempo") if isinstance(props.get("tempo"), dict) else None
    try:
        tem_tempo = props.get("mostra") != "contador" and bool(tp) and float(tp["ate"]) > float(tp["de"])
    except (KeyError, TypeError, ValueError):
        tem_tempo = False
    if tem_tempo:
        tam_t = r(tam * 0.72)
        longo = max(float(tp.get("limite") or 0), float(tp["ate"]) - float(tp["de"])) >= 600
        w += (r(tam * 0.36) if tem_cont else 0) + (4 if longo else 3) * r(tam_t * 0.54) + r(tam_t * 0.3)
    h = tam + pad_v * 2
    z_e, z_d = ZONA["esquerda"] + 8, W - ZONA["direita"] - 8
    lado = props.get("lado")
    x = z_e if lado == "esquerda" else r((z_e + z_d - w) / 2) if lado == "centro" else z_d - w
    y = r(float(props.get("y") if props.get("y") is not None else ZONA["topo"] + 8))
    return (float(x), float(y), float(x + w), float(y + h))


# 30/12: o painel do elemento que o dono descreveu no pedido (quadro_pedido.js, `ALTURA` e `medidas`: a mesma conta)
QUADRO_ALTURA = {"calendario": 252, "relogio": 300, "coracao": 156, "redes": 236, "aviso": 220}
QUADRO_Y = 0.685


def y_do_quadro(props: dict, H: int = H_PADRAO, alto: bool = False) -> float:
    """O centro do painel (fração da altura) encostado no pé da zona segura, ou no topo dela."""
    h = QUADRO_ALTURA.get(str(props.get("tipo")), QUADRO_ALTURA["aviso"])
    return round((ZONA["topo"] + 6 + h / 2) / H if alto else (H - ZONA["base"] - 6 - h / 2) / H, 4)


def caixa_quadro(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    util = W - ZONA["esquerda"] - ZONA["direita"]
    w = min(760, util) if props.get("tipo") == "coracao" else util
    h = QUADRO_ALTURA.get(str(props.get("tipo")), QUADRO_ALTURA["aviso"])
    x, y = ZONA["esquerda"] + (util - w) / 2, H * float(props.get("y") or QUADRO_Y) - h / 2
    return (float(x), float(y), float(x + w), float(y + h))


def caixa_chip(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """A placa do chip (a base encosta em y 1480 sem `y`; topo ~1290)."""
    y = props.get("y")
    if y is None:
        return (ZONA["esquerda"], H - ZONA["base"] - 190.0, W - ZONA["direita"], H - ZONA["base"])
    return (ZONA["esquerda"], float(y), W - ZONA["direita"], float(y) + 190.0)


def placa_do_chip(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """A placa do chip com a largura do texto dela (chip.js: respiro 26 + 40, selo 92 + 26) e as cantoneiras (folga 12)."""
    x0, y0, x1, y1 = caixa_chip(props, W, H)
    x = float(props.get("x") or ZONA["margem"])
    nome, cargo = str(props.get("nome") or "").upper() + ".", str(props.get("cargo") or "")
    txt = max(largura(nome, ANTON, 74), largura(cargo if props.get("cargoCru") else cargo.upper(), INTER, 27, 0.16))
    return (x - 12, y0 - 12, min(x1, x + txt + 66 + (118 if props.get("aba") is not False else 0) + 12), y1 + 12)


# ---------------------------------------------------------------- 16/12 (releitura, onda 4): caixas para a grade de camadas
# A grade única de camadas (motor/etapas/camadas.py) precisa da caixa de TODO texto que dá para sobrepor, não só do gancho, da
# legenda, do rótulo e do chip: a palavra na tela, a palavra em cores e o minimapa entram aqui, com a mesma conta dos modelos
# (palavra_tela.js, palavra_cores.js, minimapa.js). Por que: nos 116 EDLs do ar a sobreposição só era vista no quadro pronto.
def _alt_desenho(txt: str, arquivo: str, px: float) -> float:
    """Altura do desenho das letras (ascendente + descendente reais) em px, como o measureText do canvas."""
    if arquivo in cortes():
        return sum(_tinta(txt or "H", arquivo, float(px)))
    try:
        f = _fonte(arquivo, 100)
        b = f.getbbox(txt or "H")
        return float(b[3] - b[1]) * float(px) / 100.0
    except Exception:  # noqa: BLE001 - sem a fonte: 0,74 do corpo (caixa alta da Anton)
        return 0.74 * float(px)


def caixa_palavra_tela(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """palavra_tela.js: letras com 9% da altura, quebra em 2 linhas antes de encolher abaixo de 80%, centro em y 0,70, preso
    na zona segura. A caixa inclui o respiro (pd) das linhas."""
    rs, torto, _alt = _palavra_tela(props, W, H)
    cx4 = (min(r[0] for r in rs), rs[0][1], max(r[2] for r in rs), rs[-1][3])
    return _girado(cx4, 2.5) if torto else cx4


def linhas_palavra_tela(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> list[tuple[float, float, float, float]]:
    """23/12: a caixa de cada linha da palavra na tela, já com o giro do bloco: a linha curta de cima não ocupa a largura da de baixo."""
    rs, torto, _alt = _palavra_tela(props, W, H)
    meio = ((min(r[0] for r in rs) + max(r[2] for r in rs)) / 2, (rs[0][1] + rs[-1][3]) / 2)
    return [_girado(r, 2.5, meio) if torto else r for r in rs]


def altura_palavra_tela(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> float:
    """23/12: a altura que a letra tem de fato, na unidade de `props.altura`: a palavra comprida é a largura que manda, e pedir menos altura sem
    saber disto não muda nada."""
    return _palavra_tela(props, W, H)[2] / H


def _palavra_tela(props: dict, W: int, H: int) -> tuple[list[tuple[float, float, float, float]], bool, float]:
    """(as caixas das linhas sem o giro, se o bloco pousa torto, a altura da maiúscula em px): a conta de palavra_tela.js."""
    cru = str(props.get("texto") or "").strip().upper()
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    F = corte_ou(props, "fonte", ANTON)
    com_realce = bool(props.get("letra")) and F != ANTON and props.get("realce") is not None      # 23/12: a letra do filme (palavra_tela.js)
    larg, cx = (R - L) * (0.96 if com_realce else 1.0), (L + R) / 2
    corpo = lambda i, n: 0.75 if com_realce and n > 1 and props["realce"] != "tudo" and i != props["realce"] else 1.0       # noqa: E731
    h100 = max(1e-6, _alt_desenho("H", F, 100))
    alvo = int(float(props.get("altura") or 0.09) * H / (h100 / 100))

    def cabe(ls):
        return int(min((larg * 0.98) / 1.08 / max(1e-6, corpo(i, len(ls)) * largura(s, F, 100) / 100) for i, s in enumerate(ls)))
    linhas = [s.strip() for s in cru.split("|") if s.strip()][:2] if "|" in cru else [cru]
    medido = bool(re.match(r"^#[0-9a-fA-F]{6}$", str(props.get("contorno") or "")))     # 23/12: cor medida (o contorno grosso)
    if len(linhas) == 1 and cabe(linhas) < alvo * 0.8 and " " in cru:
        from motor.etapas.montagem import sentido as S
        ps = cru.split()
        pares = [[" ".join(ps[:k]), " ".join(ps[k:])] for k in range(1, len(ps))]
        if medido:                                      # nenhum artigo ou preposição sozinho na linha; sem jeito, uma linha só, menor
            pares = [par for par in pares if not any(S.solta(x) for x in par)] or [linhas]
        linhas = min(pares,
                     key=lambda par: max(largura(par[0], F, 100), largura(par[-1], F, 100))
                     + (1e5 if props.get("semSolta") == 2 and len(par) > 1 and S.solta(par[0].split()[-1]) else 0))
    px = min(alvo, cabe(linhas))
    pd, vao = round(px * 0.05), round(px * 0.1) + (traco_estilo(px, {"contorno": 0.18, "tetoTraco": 36} if com_realce else {"contorno": 0.12 if medido else 0.09}) if F != ANTON or medido else 0)
    alt = sum(_alt_desenho(s, F, px * corpo(i, len(linhas))) for i, s in enumerate(linhas)) + vao * (len(linhas) - 1)
    topo = round(H * float(props.get("y") or 0.7) - alt / 2)
    topo = max(ZONA["topo"] + 16, min(topo, H - ZONA["base"] - 16 - alt - round(px * (0.3 if com_realce else 0.06))))      # (o pulo de entrada e o giro ficam na zona)
    out, y = [], float(topo)
    for i, s in enumerate(linhas):
        w, h = largura(s, F, px * corpo(i, len(linhas))), _alt_desenho(s, F, px * corpo(i, len(linhas)))
        out.append((cx - w / 2 - pd, y - pd, cx + w / 2 + pd, y + h + pd))
        y += h + vao
    return out, com_realce and "?" not in cru, px * h100 / 100


def caixa_palavra_cores(props: dict, W: int = W_PADRAO, H: int = H_PADRAO) -> tuple[float, float, float, float]:
    """palavra_cores.js: Inter Black com ~62% da largura (máx. 330 px), centro em y 0,60, com o pulinho das letras (14%)."""
    txt = str(props.get("texto") or "")
    F = corte_ou(props, "fonte", INTER_BLACK)
    txt = txt if F == INTER_BLACK else txt.strip().lower()
    L, R = ZONA["esquerda"] + 14, W - ZONA["direita"] - 14
    # com fonte própria a largura é a soma das letras (cada uma é uma caixa no kit, sem o kerning do par)
    mede = (lambda px: largura(txt, F, px)) if F == INTER_BLACK else (lambda px: sum(largura(ch, F, px, 0.04) for ch in txt))
    w100 = max(1e-6, mede(100))
    px = int(min(float(props.get("maior") or 330), float(props.get("largura") or 0.62) * W / (w100 / 100), (R - L - 8) / (w100 / 100)))
    alt, hop = _alt_desenho(txt, F, px), round(px * 0.14)
    topo = round(H * float(props.get("y") or 0.6) - alt / 2)
    topo = max(ZONA["topo"] + 16 + hop, min(topo, H - ZONA["base"] - 20 - alt))
    w = mede(px)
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
        if mod == "placar":                             # 22/12: o placar entra na grade (nenhum texto por cima dele)
            return caixa_placar(p, W, H)
        if mod == "chip_serie":                         # canto de baixo, placa mais baixa que o chip de nome (topo ~1365)
            return (ZONA["esquerda"], H - ZONA["base"] - 115.0, W - ZONA["direita"], H - ZONA["base"])
        if mod == "quadro_pedido":
            return caixa_quadro(p, W, H)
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
