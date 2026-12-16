"""OVERLAY: `motion[]` + `legendas` do EDL viram uma cena do kit (packages/kit/cenas/*.json) e o kit renderiza a sequência
PNG RGBA por beginFrame com N workers (`EDITOR_RENDER_WORKERS`). Quadro repetido vira link físico (não ocupa disco).

Legendas: se o EDL não trouxer camadas `legenda` prontas (filme legado), as palavras [t0, t1, texto, ênfase] viram páginas
do modelo `legenda` do kit, quebrando em pausa > 0,45 s ou pontuação final (máx. 3 palavras por página). Ênfase 1 = *palavra*.
Camada de legenda própria no EDL (`legenda` pronta ou `legenda_revelada`, a de frase inteira do kit): o overlay NÃO gera a
legenda padrão; `legendas.palavras` continua sendo a lista das palavras ditas que o QA confere contra a fala.
Legenda cinética (`legendas.modelo == "legenda_cinetica"`, direção com estilo "cinetico"): páginas de até 5 palavras
(quebra em pausa > 0,45 s, pontuação final ou 2a palavra-chave), uma camada por página; ênfase 1 = palavra-chave gigante.
Durante um `cartao_tipo` (cartão opaco de tela cheia com a tese) e durante o fecho/vitrine a legenda cinética dá lugar à
camada de tela cheia: as palavras ditas sob ela (ou que começam a menos de 0,25 s dela, que não dariam para ler) não são
desenhadas e continuam em `legendas.palavras` para o QA; a página que está no ar sai quando ela entra.
Legenda cinema (`legendas.modelo == "legenda_cinema"`, direção com estilo "cinema"): a frase quebra em pausa > 0,45 s,
pontuação final ou 2a palavra-chave e vira páginas EQUILIBRADAS de até 6 palavras (`paginas_cinema`, a mesma conta do kit);
uma camada por página, que aparece inteira. Com chip de série ou de nome no ar, o bloco sobe (`base`); com o título do gancho,
desce (`topo`). A página troca por corte quando a seguinte nasce logo depois (`saida`), e dá lugar ao cartão e ao fecho
como a cinética.
A página nunca nasce com uma palavra curta sozinha ("a", "e", "em"...): a curta cola na seguinte no kit, a quebra de página
não separa as duas, e se a seguinte é a palavra-chave a página nasce no tempo da chave (`nasce_pagina`, a mesma conta do kit).
Imagens das camadas (src/imagem/logo) que são chaves do armazenamento ou caminhos absolutos viram `/@abs/<caminho>`.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import time

from motor import config
from motor.etapas.montagem.comum import Fontes, gravar_json, hash_obj

KIT = config.KIT
CHAVES_IMG = ("src", "imagem", "logo", "logo_cliente", "logo_parceiro")
MODELOS_LEGENDA = ("legenda", "legenda_revelada", "legenda_adesivo", "legenda_cinetica", "legenda_cinema")   # camadas que JÁ são a legenda do filme: com uma delas, nada de padrão


def _fixa_caminhos(obj, fontes: Fontes | None):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(v, str) and k in CHAVES_IMG and not re.match(r"^(https?:|data:|/@abs/|assets/|kit/)", v):
                p = pathlib.Path(v) if v.startswith("/") else (fontes.arquivo_qualquer(v) if fontes else pathlib.Path(v))
                out[k] = "/@abs" + str(pathlib.Path(p).resolve())
            else:
                out[k] = _fixa_caminhos(v, fontes)
        return out
    if isinstance(obj, list):
        return [_fixa_caminhos(x, fontes) for x in obj]
    return obj


CINETICA_POR_PAGINA = 5
CINETICA_PAUSA = 0.45
CINETICA_SOBRA = 0.6      # a página cinética fica no ar até 0,6 s depois da última palavra (ou até a próxima começar)
CINETICA_JUSTA = 0.25     # palavra que começa a menos disto de um cartão/fecho não dá para ler: não é desenhada
CINETICA_COLA = 0.45      # palavra curta cola na seguinte se ela começa até 0,45 s depois (COLA do legenda_cinetica.js)
# as mesmas do kit (CURTAS em legenda_cinetica.js): artigo, preposição e conjunção que nunca ficam soltas na tela
CURTAS = {"a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "um", "uma", "que", "pra",
          "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"}
COBRE_LEGENDA = ("cartao_tipo", "fecho", "fecho2", "fecho_logo", "vitrine", "segue_perfil")   # camadas opacas de tela cheia: a legenda cinética sai
# formato "problema que é dom" (01/12): os cartões de tela cheia cobrem a legenda; a palavra na tela e a palavra em cores
# SÃO a legenda daquele instante (um recurso por frase): a cinética e a cinema dão lugar a elas do mesmo jeito
COBRE_LEGENDA += ("cartao_numero", "cartao_relogio", "palavra_contorno", "palavra_tela", "palavra_cores")
CINETICA_BASE_CHIP = 0.66  # com chip no ar (placa encostada em y 1480, topo ~1300) o bloco cinético termina acima de y 1267
CINETICA_TOPO_GANCHO = 0.6   # com o título do gancho no ar (centro y 0,42, pé ~0,57) o bloco começa abaixo de y 1152...
CINETICA_CHAVE_GANCHO = 170  # ... com a chave menor (170 px), para caber entre o título e o fim da zona
LEGENDA_SOB_TITULO_MIN = 300  # 09/12: título fora da altura padrão: abaixo dele precisa sobrar isto (px) para a legenda ir embaixo


def limite_gancho(g: dict | None, W: int = 1080, H: int = 1920) -> tuple[str, float]:
    """09/12 (texto fora do rosto): o limite que o título do gancho impõe à legenda que divide a tela com ele.
    Título na altura padrão (y 0,42, corpo automático): ("topo", 0,6), exatamente como antes. Título que o passo `rostos`
    moveu (ou encolheu): a caixa real dele (`texto_caixas.caixa_gancho`); a legenda vai para baixo do título se sobram
    300 px até o fim da zona segura, senão para cima dele (`base`)."""
    p = (g or {}).get("props") or {}
    if g is None or (abs(float(p.get("y", 0.42)) - 0.42) < 1e-6 and not p.get("tamanho")):
        return "topo", CINETICA_TOPO_GANCHO
    from motor.etapas.montagem import texto_caixas as TC
    x0, y0, x1, y1 = TC.caixa_gancho(p, W, H)
    if (H - TC.ZONA["base"] - 30) - (y1 + 14) >= LEGENDA_SOB_TITULO_MIN:
        return "topo", round((y1 + 14) / H, 4)
    return "base", round((y0 - 14) / H, 4)


def _gancho_mais_junto(ms: list[dict], de: float, ate: float) -> dict | None:
    junto = [(max(0.0, min(ate, float(m["ate"])) - max(de, float(m["de"]))), m) for m in ms]
    junto = [x for x in junto if x[0] > 0]
    return max(junto, key=lambda x: x[0])[1] if junto else None


def _chave(w) -> bool:
    return len(w) > 3 and bool(w[3])


def _curta(txt) -> bool:
    s = str(txt).strip()
    nu = re.sub(r"[^\w]", "", s.lstrip("~*").rstrip("*").lower())
    return bool(nu) and not re.search(r"\s", s) and (len(nu) <= 2 or nu in CURTAS)


def _cola(w, nx) -> bool:
    """A curta `w` cola na seguinte `nx` (regra do kit): nenhuma das duas é chave, sem pontuação na curta, até 0,45 s."""
    return (_curta(w[2]) and not _chave(w) and not _chave(nx) and not re.search(r"[.,;:!?]$", str(w[2]).strip())
            and nx[0] - w[0] <= CINETICA_COLA)


def nasce_pagina(g: list) -> float:
    """Quando a página aparece: na 1a palavra, ou na 2a se a 1a é curta, não cola na 2a (a 2a é a chave, ou a curta tem
    pontuação) e a 2a vem até 0,45 s depois. Mesma regra do kit (legenda_cinetica.js, passo 3); a página anterior segura
    até lá, para nunca haver uma curta sozinha nem tela vazia."""
    if len(g) > 1 and _curta(g[0][2]) and not _cola(g[0], g[1]) and g[1][0] - g[0][0] <= CINETICA_COLA:
        return g[1][0]
    return g[0][0]


def paginas_cineticas(pal: list, por_pagina: int = CINETICA_POR_PAGINA, por_chave: bool = True) -> list[list]:
    """Páginas da legenda cinética, na mesma regra do kit (legenda_cinetica.js): enche com `por_pagina` palavras, quebra em
    pausa > 0,45 s, depois de pontuação final e (por_chave) quando chega uma 2a palavra-chave. O resolvedor usa a mesma
    função, sem por_chave, para escolher no máximo uma chave por página."""
    pags, atual = [], []
    for w in sorted(pal, key=lambda w: w[0]):
        if atual and (len(atual) >= por_pagina or w[0] - atual[-1][1] > CINETICA_PAUSA or re.search(r"[.!?]$", str(atual[-1][2]))
                      or (por_chave and _chave(w) and any(_chave(x) for x in atual))):
            # página cheia: a curta do fim não fica separada da palavra em que ela cola (vai junto para a nova página)
            leva = [atual.pop()] if (len(atual) >= por_pagina and len(atual) > 1 and _cola(atual[-1], w)) else []
            pags.append(atual)
            atual = leva
        atual.append(w)
    if atual:
        pags.append(atual)
    return pags


def _texto_cinetico(txt: str) -> str:
    """O kit põe tudo em minúsculas; sigla e marca (maiúscula depois da 1a letra: creat.MTT, CT) mantêm a caixa com '~'."""
    return "~" + txt if re.search(r"[A-ZÀ-Ý]", txt[1:]) else txt


def _y_trecho(lg: dict, de: float, ate: float, padrao: float) -> float:
    """02/12 (legenda desvia do rosto): `legendas.y_trechos` [[t0, t1, y]] troca a altura das páginas que passam mais da
    metade do tempo dentro do trecho (selfie fechado em que a altura padrão cai sobre a boca, estampa de camisa...)."""
    for t0, t1, y in lg.get("y_trechos") or []:
        if min(ate, t1) - max(de, t0) >= 0.5 * max(1e-6, ate - de):
            return y
    return padrao


def camadas_legenda_cinetica(edl: dict, pal: list) -> list[dict]:
    lg = edl.get("legendas") or {}
    dur = float(edl["duracao"])
    cartoes = sorted((float(m["de"]), float(m["ate"])) for m in edl.get("motion", []) if m.get("modelo") in COBRE_LEGENDA)
    # sob o cartão opaco (ou o fecho) a legenda não é desenhada; a palavra que começa a menos de 0,25 s dele também não
    # (ficaria 0 a poucos quadros e a chave perderia o soco); a página que começa antes dele sai quando ele entra
    pal = [w for w in pal if not any(a - CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cartoes)]
    chips = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion", []) if m.get("modelo") == "chip"]
    ganchos_m = [m for m in edl.get("motion", []) if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")]
    ganchos = [(float(m["de"]), float(m["ate"])) for m in ganchos_m]
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    # a página vira quando um cartão entra e quando o título do gancho sai (a de depois volta à altura normal)
    viradas = [a for a, _ in cartoes] + [b for _, b in ganchos]
    paginas, atual = [], []
    for g in paginas_cineticas(pal):
        for w in g:
            if atual and any(atual[-1][0] < a <= w[0] for a in viradas):
                paginas.append(atual)
                atual = []
            atual.append(w)
        paginas.append(atual)
        atual = []
    # página só de curtas ("e" que sobrou quando a chave seguinte caiu sob o cartão) não é desenhada: seria texto solto
    paginas = [g for g in paginas if not all(_curta(w[2]) for w in g)]
    camadas, antes = [], 0.0
    for n, g in enumerate(paginas):
        de = max(0.0, nasce_pagina(g) - 0.05, antes)        # nunca duas páginas no ar ao mesmo tempo
        lim = nasce_pagina(paginas[n + 1]) if n + 1 < len(paginas) else dur
        ate = min(g[-1][1] + CINETICA_SOBRA, lim - 0.04)
        ate = max(ate, min(g[-1][1] + 0.02, lim))           # a última palavra fica inteira até acabar de ser dita
        ate = min([ate, dur] + [a for a, _ in cartoes if a > de])   # o cartão opaco entra por cima: a página sai
        antes = ate
        palavras = [{"p": _texto_cinetico(str(w[2]).strip()), "i": round(w[0], 3), "f": round(w[1], 3), **({"chave": True} if _chave(w) else {})}
                    for w in g]
        props = {"palavras": palavras, "y": _y_trecho(lg, de, ate, lg.get("y", 0.62)), "porPagina": CINETICA_POR_PAGINA}
        if lg.get("corChave"):                      # palavra-chave âmbar: filme em ambiente vermelho (camisa/parede), 02/12
            props["corChave"] = lg["corChave"]
        if lg.get("letras"):                                  # chave letra por letra (direção `letras`, kit legenda_cinetica.js)
            props["letras"] = True
        # a palavra-chave gigante não pousa em cima do chip nem do título do gancho; com os dois no ar (raro, poucos
        # quadros), vale o que fica mais tempo junto da página
        junto = lambda xs: sum(max(0.0, min(ate, b) - max(de, a)) for a, b in xs)   # noqa: E731
        com_chip, com_gancho = junto(chips), junto(ganchos)
        if com_chip > 0 and com_chip >= com_gancho:
            props["base"] = CINETICA_BASE_CHIP
        elif com_gancho > 0:
            lado, lim = limite_gancho(_gancho_mais_junto(ganchos_m, de, ate), W, H)
            props[lado] = lim
            props["tamanhoChave"] = CINETICA_CHAVE_GANCHO
        camadas.append({"id": f"leg{n + 1}", "modelo": "legenda_cinetica", "de": round(de, 3), "ate": round(ate, 3), "props": props})
    return camadas


CINEMA_POR_PAGINA = 6      # porPagina do legenda_cinema.js
CINEMA_SOBRA = 0.6         # a página cinema fica no ar até 0,6 s depois da última palavra (ou até a próxima nascer)
CINEMA_CORTE = 0.25        # CORTE do kit: a próxima nasce até 0,25 s depois -> troca por corte, sem fade de saída
CINEMA_BASE_CHIP = 0.66    # chip de nome no ar (topo da placa ~1300 px): o bloco termina acima
CINEMA_BASE_SERIE = 0.69   # chip de série no ar (topo da placa ~1365 px): o bloco termina acima


def paginas_cinema(pal: list, por_pagina: int = CINEMA_POR_PAGINA) -> list[list]:
    """Páginas da legenda cinema, a mesma conta do kit (`paginar` em legenda_cinema.js): frase = quebra em pausa > 0,45 s,
    pontuação final ou 2a palavra-chave; frase maior que `por_pagina` vira páginas equilibradas (7 = 4 + 3, nunca 6 + 1);
    a curta do fim de uma página (sem pontuação, não chave) passa para a seguinte se ela tem vaga."""
    frases = []
    for w in sorted(pal, key=lambda w: w[0]):
        fr = frases[-1] if frases else None
        if not fr or w[0] - fr[-1][1] > CINETICA_PAUSA or re.search(r"[.!?]$", str(fr[-1][2])) or (_chave(w) and any(_chave(x) for x in fr)):
            frases.append([w])
        else:
            fr.append(w)
    out = []
    for fr in frases:
        k = -(-len(fr) // por_pagina)
        pags, a = [], 0
        for j in range(k):
            n = len(fr) // k + (1 if j < len(fr) % k else 0)
            pags.append(fr[a:a + n])
            a += n
        for j in range(len(pags) - 1):
            ult = pags[j][-1]
            if len(pags[j]) > 1 and len(pags[j + 1]) < por_pagina and _curta(ult[2]) and not re.search(r"[.,;:!?]$", str(ult[2]).strip()) and not _chave(ult):
                pags[j + 1].insert(0, pags[j].pop())
        out += pags
    return out


def camadas_legenda_cinema(edl: dict, pal: list) -> list[dict]:
    lg = edl.get("legendas") or {}
    dur = float(edl["duracao"])
    mot = edl.get("motion", []) or []
    cartoes = sorted((float(m["de"]), float(m["ate"])) for m in mot if m.get("modelo") in COBRE_LEGENDA)
    pal = [w for w in pal if not any(a - CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cartoes)]
    chips = [(float(m["de"]), float(m["ate"])) for m in mot if m.get("modelo") == "chip"]
    series = [(float(m["de"]), float(m["ate"])) for m in mot if m.get("modelo") == "chip_serie"]
    ganchos_m = [m for m in mot if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")]
    ganchos = [(float(m["de"]), float(m["ate"])) for m in ganchos_m]
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    # a página vira quando um cartão entra. Quando o título do gancho sai, NÃO (diferente da cinética): a linha aparece inteira,
    # e virar ali deixava uma página de uma palavra por 0,3 s ("Ruan", sonda de 01/12); a página fica toda abaixo do título
    viradas = [a for a, _ in cartoes]
    paginas = []
    for g in paginas_cinema(pal):
        atual = []
        for w in g:
            if atual and any(atual[-1][0] < a <= w[0] for a in viradas):
                paginas.append(atual)
                atual = []
            atual.append(w)
        paginas.append(atual)
    paginas = [g for g in paginas if not all(_curta(w[2]) for w in g)]
    camadas, antes = [], 0.0
    for n, g in enumerate(paginas):
        de = max(0.0, g[0][0] - 0.05, antes)                 # a página aparece inteira na 1a palavra
        prox = paginas[n + 1][0][0] if n + 1 < len(paginas) else dur   # a seguinte nasce na 1a palavra dela (o kit faz igual)
        ate = min(g[-1][1] + CINEMA_SOBRA, prox)
        ate = max(ate, min(g[-1][1] + 0.02, prox))
        corte_cartao = [a for a, _ in cartoes if a > de]
        ate = min([ate, dur] + corte_cartao)
        antes = ate
        palavras = [{"p": _texto_cinetico(str(w[2]).strip()), "i": round(w[0], 3), "f": round(w[1], 3), **({"chave": True} if _chave(w) else {})}
                    for w in g]
        # corte quando a seguinte emenda (ou o cartão/fecho entra por cima); fade curto quando vem silêncio
        emenda = (n + 1 < len(paginas) and prox - ate < CINEMA_CORTE) or any(abs(ate - a) < 1e-6 for a in corte_cartao) or ate >= dur - 1e-6
        props = {"palavras": palavras, "y": _y_trecho(lg, de, ate, lg.get("y", 0.72)), "porPagina": CINEMA_POR_PAGINA, "saida": "corte" if emenda else "fade"}
        junto = lambda xs: sum(max(0.0, min(ate, b) - max(de, a)) for a, b in xs)   # noqa: E731
        bases = ([CINEMA_BASE_CHIP] if junto(chips) > 0 else []) + ([CINEMA_BASE_SERIE] if junto(series) > 0 else [])
        if bases and junto(chips) + junto(series) >= junto(ganchos):
            props["base"] = min(bases)
        elif junto(ganchos) > 0:
            lado, lim = limite_gancho(_gancho_mais_junto(ganchos_m, de, ate), W, H)
            props[lado] = lim
        camadas.append({"id": f"leg{n + 1}", "modelo": "legenda_cinema", "de": round(de, 3), "ate": round(ate, 3), "props": props})
    return camadas


def trechos_de_destaque(edl: dict) -> list[list]:
    """16/12 (fechamento da onda 4, achado do revisor): a cor (e o contorno) do destaque por página, medida no fundo pelo encaixe
    (montagem/rostos.decidir_destaque, gravada em `origem.texto_rosto.destaque.trechos` [de, ate, cor, contorno]). Só itens
    bem formados; EDL antigo sem o campo devolve [] e a legenda sai como sempre."""
    tr = (((edl.get("origem") or {}).get("texto_rosto") or {}).get("destaque") or {}).get("trechos") or []
    out = []
    for x in tr if isinstance(tr, list) else []:
        try:
            de, ate, cor = float(x[0]), float(x[1]), str(x[2])
        except (TypeError, ValueError, IndexError):
            continue
        contorno = x[3] if len(x) > 3 and isinstance(x[3], str) else None
        if ate > de and cor:
            out.append([round(de, 3), round(ate, 3), cor, contorno])
    return out


def camadas_legenda(edl: dict) -> list[dict]:
    """As camadas de legenda do filme. 16/12 (fechamento da onda 4): cada camada leva `destaqueTrechos` (só os trechos que
    cruzam o tempo dela) para os três modelos do kit (cinética, cinema e a padrão) pintarem a palavra-chave da página com a
    cor medida no fundo e, quando nenhuma cor da paleta lê, com o contorno. Antes a medida ficava só no relatório."""
    cams = _camadas_legenda(edl)
    tr = trechos_de_destaque(edl)
    if tr:
        for c in cams:
            meu = [x for x in tr if x[0] < float(c["ate"]) and float(c["de"]) < x[1]]
            if meu:
                c.setdefault("props", {})["destaqueTrechos"] = meu
    return cams


def _camadas_legenda(edl: dict) -> list[dict]:
    lg = edl.get("legendas") or {}
    pal = sorted(lg.get("palavras") or [], key=lambda w: w[0])
    if not pal:
        return []
    if lg.get("modelo") == "legenda_cinetica":
        return camadas_legenda_cinetica(edl, pal)
    if lg.get("modelo") == "legenda_cinema":
        return camadas_legenda_cinema(edl, pal)
    # 16/12 (releitura, onda 4, grade de camadas): a legenda padrão também sai de baixo do cartão opaco. Só a cinética e a
    # cinema davam lugar a ele; na padrão a página seguia por baixo (Tmp car v1 a v6: leg3 de 8,1 a 14,5 s sob o cartão de
    # relógio de 8,0 a 9,2 s, leg5 sob o cartão de número). Mesma regra das outras: palavra sob o cartão (ou a menos de
    # 0,25 s dele) não é desenhada e continua em `legendas.palavras` para o QA; a página vira quando o cartão entra e sai
    # quando ele entra por cima.
    cartoes = sorted((float(m["de"]), float(m["ate"])) for m in edl.get("motion", []) if m.get("modelo") in COBRE_LEGENDA)
    pal = [w for w in pal if not any(a - CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cartoes)]
    grupos, atual = [], []
    for w in pal:
        if atual and (w[0] - atual[-1][1] > 0.45 or re.search(r"[.!?]$", str(atual[-1][2]))
                      or any(atual[-1][0] < a <= w[0] for a, _ in cartoes)):
            grupos.append(atual)
            atual = []
        atual.append(w)
    if atual:
        grupos.append(atual)
    camadas = []
    for n, g in enumerate(grupos):
        de = max(0.0, g[0][0] - 0.05)
        ate = g[-1][1] + 0.25
        if n + 1 < len(grupos):
            ate = min(ate, grupos[n + 1][0][0] - 0.06)
        ate = min(max(ate, g[-1][1] + 0.02), float(edl["duracao"]))
        ate = min([ate] + [a for a, _ in cartoes if a > de])      # o cartão entra por cima: a página sai
        if ate <= de:
            continue
        palavras = []
        for k, w in enumerate(g):
            txt = str(w[2]).strip()
            if len(w) > 3 and w[3]:
                txt = f"*{txt}*"
            palavras.append({"p": txt, "i": round(w[0], 3), "f": round(w[1], 3), "quebra": k > 0 and k % 3 == 0})
        camadas.append({"id": f"leg{n + 1}", "modelo": lg.get("modelo", "legenda"), "de": round(de, 3), "ate": round(ate, 3),
                        "props": {"palavras": palavras, "y": lg.get("y", 0.62), "porPagina": 3,
                                  "tamanho": lg.get("tamanho", 94), "largura": 0.72}})
    return camadas


# ---------------------------------------------------------------- produto citado na fala (16/12/2026, onda 5b)
# A entrada do `produto_palavra` do kit (a camada nasce em motor/etapas/camadas.produtos_na_palavra, na palavra que nomeia o
# produto). Aqui, antes do render: a imagem precisa existir no projeto (ausente: aviso em origem.avisos e a camada sai, o filme
# segue sem ela); página de PDF vira PNG pelo pdftoppm (o mesmo da ferramenta do kit, pagina_pdf.cjs); fundo transparente
# sempre (recorte "nenhum" vira "auto": o modelo tira o fundo branco liso ou esfuma a borda, nunca um retângulo); e a caixa
# máxima fica dentro da zona segura do kit.
PRODUTO = "produto_palavra"
PDF_LADO = 2000           # lado maior da página rasterizada (o mesmo padrão de pagina_pdf.cjs)


def _imagem_produto(img: str, fontes: Fontes | None) -> pathlib.Path | str | None:
    """A imagem do produto no disco (ou a URL como veio), ou None se não está no projeto."""
    if re.match(r"^(https?:|data:)", img):
        return img
    try:
        if img.startswith(("assets/", "kit/")):
            p = KIT / img
        elif img.startswith("/@abs/"):
            p = pathlib.Path(img[len("/@abs"):])
        elif img.startswith("/"):
            p = pathlib.Path(img)
        elif fontes is not None:
            p = pathlib.Path(fontes.arquivo_qualquer(img))
        else:
            p = pathlib.Path(img)
        return p if p.is_file() else None
    except Exception:  # noqa: BLE001 - chave sem armazenamento, caminho estranho: a imagem não está no projeto
        return None


def _pagina_pdf(pdf: pathlib.Path, pagina) -> pathlib.Path | None:
    """Página do PDF do cliente em PNG (cache pelo arquivo, data e página). Sem pdftoppm ou página que não sai: None."""
    import hashlib
    import tempfile
    exe = shutil.which("pdftoppm") or next((x for x in ("/usr/local/bin/pdftoppm", "/usr/bin/pdftoppm") if os.path.exists(x)), None)
    if not exe:
        return None
    n = max(1, int(pagina or 1)) if str(pagina or 1).isdigit() else 1
    st = pdf.stat()
    h = hashlib.sha256(f"{pdf.resolve()}|{st.st_size}|{int(st.st_mtime)}|{n}|{PDF_LADO}".encode()).hexdigest()[:20]
    dest = pathlib.Path(tempfile.gettempdir()) / "editor-produto-pdf" / f"{h}.png"
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([exe, "-png", "-f", str(n), "-l", str(n), "-singlefile", "-scale-to", str(PDF_LADO), str(pdf.resolve()),
                        str(dest.with_suffix(""))], check=True, capture_output=True, timeout=120)
    except Exception:  # noqa: BLE001 - PDF quebrado ou página que não existe
        return None
    return dest if dest.is_file() else None


def _na_zona(props: dict, W: int, H: int) -> dict:
    """A caixa máxima do produto (x, y, largura, altura em fração) dentro da zona segura do kit: encolhe se não cabe, desliza
    para dentro se passa da borda."""
    from motor.etapas.montagem.texto_caixas import ZONA
    zx0, zy0, zx1, zy1 = ZONA["esquerda"] / W, ZONA["topo"] / H, 1 - ZONA["direita"] / W, 1 - ZONA["base"] / H
    out = dict(props)
    w = min(float(props.get("largura", 0.62)), zx1 - zx0)
    h = min(float(props.get("altura", 0.36)), zy1 - zy0)
    x = min(max(float(props.get("x", 0.5)), zx0 + w / 2), zx1 - w / 2)
    y = min(max(float(props.get("y", 0.4)), zy0 + h / 2), zy1 - h / 2)
    out.update(x=round(x, 4), y=round(y, 4), largura=round(w, 4), altura=round(h, 4))
    return out


def produtos_na_cena(motion: list[dict], fontes: Fontes | None, edl: dict | None = None) -> list[str]:
    """Confere e prepara (no lugar) as camadas `produto_palavra` de `motion` e devolve os avisos. Camada sem imagem no
    projeto sai. Nada mais muda: as outras camadas passam como vieram."""
    avisos: list[str] = []
    W, H = int((edl or {}).get("formato", {}).get("w") or 1080), int((edl or {}).get("formato", {}).get("h") or 1920)
    for m in list(motion):
        if m.get("modelo") != PRODUTO:
            continue
        props = dict(m.get("props") or {})
        img = str(props.get("imagem") or "").strip()
        local = _imagem_produto(img, fontes) if img else None
        if local is None:
            motion.remove(m)
            avisos.append(f"{m.get('id')}: a imagem do produto «{img or '-'}» não está no projeto; o produto saiu (o filme segue sem ele)")
            continue
        if isinstance(local, pathlib.Path) and local.suffix.lower() == ".pdf":
            png = _pagina_pdf(local, props.get("pagina"))
            if png is None:
                motion.remove(m)
                avisos.append(f"{m.get('id')}: a página {props.get('pagina') or 1} do PDF «{local.name}» não virou imagem; o produto saiu")
                continue
            local = png
        props.pop("pagina", None)
        props["imagem"] = str(local.resolve()) if isinstance(local, pathlib.Path) else local
        if props.get("recorte") not in ("auto", "branco", "suave"):
            props["recorte"] = "auto"                    # fundo transparente sempre: nunca a imagem com o retângulo dela
        m["props"] = _na_zona(props, W, H)
    return avisos


def cena_do_edl(edl: dict, fontes: Fontes | None = None, atras: bool | None = None) -> dict:
    """atras=None: todas as camadas; True: só as que vão ATRÁS da pessoa; False: só as da frente (a legenda é sempre da frente)."""
    motion = [dict(m) for m in edl.get("motion", []) if atras is None or bool(m.get("atras")) == atras]
    if atras is not True and not any(m["modelo"] in MODELOS_LEGENDA for m in edl.get("motion", [])):
        motion += camadas_legenda(edl)
    if any(m.get("modelo") == PRODUTO for m in motion):
        # 16/12 (onda 5b): a entrada do produto citado na fala; imagem ausente vira aviso do filme e a camada sai
        avs = edl.setdefault("origem", {}).setdefault("avisos", [])
        for a in produtos_na_cena(motion, fontes, edl):
            if a not in avs:
                avs.append(a)
    motion = _fixa_caminhos(motion, fontes)
    for m in motion:
        m.pop("atras", None)                              # o kit não conhece a marca: quem decide a ordem é a composição
        m.pop("ancora", None)                             # 16/12: rastro da âncora na palavra (resolvedor); o kit não usa
        m["de"] = max(0.0, float(m["de"]))
        m["ate"] = min(float(edl["duracao"]), float(m["ate"]))
    return {"nome": f"overlay-{edl.get('projeto', 'p')}", "formato": edl.get("formato", {"w": 1080, "h": 1920, "fps": 30}),
            "duracao": float(edl["duracao"]), "cor": "transparent", "camadas": [m for m in motion if m["ate"] > m["de"]]}


def _versao_kit() -> str:
    """Impressão do código do kit (nome, tamanho e data de cada .js/.css/.html): mudar um modelo invalida o cache do overlay.
    Sem isso, um ajuste no kit com o EDL igual reaproveitava o overlay antigo em silêncio (Maryna, 25/11/2026)."""
    raiz = pathlib.Path(KIT)
    itens = sorted((str(f.relative_to(raiz)), f.stat().st_size, int(f.stat().st_mtime))
                   for f in raiz.rglob("*") if f.is_file() and f.suffix in (".js", ".css", ".html"))
    return hash_obj(itens)


def _abaixo_do_worker(pid: int) -> None:
    """oom_score_adj 800 no processo do kit (o mesmo dos filhos de plano). O pai escreve no /proc do filho logo depois de
    abri-lo, como a escuta: preexec_fn num processo com threads pode travar no fork."""
    from motor.etapas.montagem.planos import OOM_FILHO
    try:
        with open(f"/proc/{pid}/oom_score_adj", "w") as f:
            f.write(OOM_FILHO)
    except OSError:
        pass


def comandos_escala(arq_cena: pathlib.Path, d: pathlib.Path, cena: dict, escala: float, workers: int, nice: int,
                    janela: tuple[float, float] | None = None) -> list[list[str]]:
    """09/12 (master 4K): um comando do kit por fatia da linha do tempo, cada um com 1 worker e `--escala`. O modo paralelo do
    render.cjs (`--workers N`) não repassa o --escala aos filhos, então a divisão é feita daqui, com a mesma conta de quadros
    (a fatia k cobre [a + k*passo, a + (k+1)*passo) e os PNG saem com o número absoluto do quadro)."""
    import math
    fps = float((cena.get("formato") or {}).get("fps") or 30)
    de = float(janela[0]) if janela else 0.0
    ate = min(float(janela[1]) if janela else float(cena["duracao"]), float(cena["duracao"]))
    a, b = int(round(de * fps)), int(round(ate * fps))
    n = max(1, int(workers))
    passo = max(1, math.ceil((b - a) / n))
    cmds = []
    for k in range(n):
        x, y = a + k * passo, min(b, a + (k + 1) * passo)
        if y <= x:
            continue
        cmds.append((["nice", "-n", str(nice)] if nice else []) + [
            "node", str(KIT / "ferramentas" / "render.cjs"), str(arq_cena), "--alfa", "png", "--out", str(d) + "/",
            "--de", f"{x / fps:.6f}", "--ate", f"{y / fps:.6f}", "--fps", f"{fps:g}", "--escala", f"{escala:g}",
            "--workers", "1", "--json", "--filho"])
    return cmds


def _renderizar_escala(cmds: list[list[str]]) -> dict:
    """Roda as fatias ao mesmo tempo, com MK_BF=0: a captura por beginFrame devolve o quadro no tamanho CSS e ignora o
    deviceScaleFactor (medido em 09/12: --escala 2 com beginFrame saiu 1080x1920; pelo screenshot, 2160x3840 nativo)."""
    import concurrent.futures as cf
    env = {**os.environ, "MK_BF": "0"}

    def um(cmd):
        return _rodar_kit(cmd, env=env)[1]
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=max(1, len(cmds))) as ex:
        st = [json.loads(m.group(1)) for m in ex.map(um, cmds)]
    n = sum(int(x.get("quadros") or 0) for x in st) or 1
    rel = time.time() - t0
    return {"quadros": n, "ms_quadro": round(sum(float(x.get("ms_quadro") or 0) * int(x.get("quadros") or 0) for x in st) / n, 1),
            "ms_efetivo": round(rel * 1000 / n, 1), "workers": len(st), "repetidos": sum(int(x.get("repetidos") or 0) for x in st),
            "captura": (st[0].get("captura") if st else None), "erros": sum(int(x.get("erros") or 0) for x in st)}


def renderizar(edl: dict, fontes: Fontes | None, base: pathlib.Path, *, workers: int = 3, janela: tuple[float, float] | None = None,
               nice: int = 5, progresso=None, atras: bool | None = None, escala: float = 1.0) -> dict:
    """Devolve {'dir', 'stats', 'cena', 'cache'}. Idempotente por hash da cena + janela. `atras` como em cena_do_edl.
    `escala` (09/12, master 4K): a cena continua no formato do EDL (1080x1920, a régua de todos os modelos do kit) e o
    Chromium desenha com deviceScaleFactor = escala: texto e vetores nítidos em 2160x3840, nunca um PNG ampliado."""
    cena = cena_do_edl(edl, fontes, atras)
    if not cena["camadas"]:
        return {"dir": None, "stats": {"quadros": 0}, "cena": cena, "cache": False}
    escala = float(escala or 1.0)
    if abs(escala - 1.0) > 1e-9:
        h = hash_obj(cena, janela, "ov2", _versao_kit(), ["escala", escala])
        d = base / h
        feito = d / "_feito.json"
        if feito.exists():
            return {**json.loads(feito.read_text()), "cache": True}
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        arq_cena = base / f"{h}.cena.json"
        gravar_json(arq_cena, cena)
        if progresso:
            progresso(0.0, f"Motion em escala {escala:g}: {len(cena['camadas'])} camadas, {workers} fatias")
        t0 = time.time()
        stats = _renderizar_escala(comandos_escala(arq_cena, d, cena, escala, workers, nice, janela))
        stats["relogio_s"] = round(time.time() - t0, 1)
        stats["escala"] = escala
        if stats.get("erros"):
            stats["aviso"] = "o navegador registrou erros (ver log do kit)"
        res = {"dir": str(d), "stats": stats, "cena": str(arq_cena)}
        gravar_json(feito, res)
        return {**res, "cache": False}
    h = hash_obj(cena, janela, "ov2", _versao_kit())
    d = base / h
    feito = d / "_feito.json"
    if feito.exists():
        return {**json.loads(feito.read_text()), "cache": True}
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    arq_cena = base / f"{h}.cena.json"
    gravar_json(arq_cena, cena)
    cmd = (["nice", "-n", str(nice)] if nice else []) + ["node", str(KIT / "ferramentas" / "render.cjs"), str(arq_cena), "--alfa", "png",
                                                         "--out", str(d) + "/", "--workers", str(max(1, workers)), "--json"]
    if janela:
        cmd += ["--de", f"{janela[0]:.4f}", "--ate", f"{janela[1]:.4f}"]
    if progresso:
        progresso(0.0, f"Motion: {len(cena['camadas'])} camadas, {workers} workers")
    t0 = time.time()
    try:
        r, m = _rodar_kit(cmd)
    except RuntimeError:
        if workers <= 1:
            raise
        # 09/12 ("Edit" V5, 04/12): um worker do kit saiu com 1 e a versão parou. Quase sempre é aperto de memória com 3
        # Chromium abertos: refaz uma vez com 1 worker (mais lento, metade da memória) antes de desistir.
        if progresso:
            progresso(0.0, "Motion: o kit caiu; refazendo com 1 worker")
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        cmd = [("1" if i > 0 and cmd[i - 1] == "--workers" else x) for i, x in enumerate(cmd)]
        r, m = _rodar_kit(cmd)
    stats = json.loads(m.group(1))
    stats["relogio_s"] = round(time.time() - t0, 1)
    if stats.get("erros"):
        stats["aviso"] = "o navegador registrou erros (ver log do kit)"
    res = {"dir": str(d), "stats": stats, "cena": str(arq_cena)}
    gravar_json(feito, res)
    return {**res, "cache": False}


def _causa_kit(err: str) -> str:
    """A linha que explica a queda (o fim do stderr é só a pilha do pai: 'worker 1 saiu com 1')."""
    chaves = ("Error:", "error:", "ENOSPC", "ENOMEM", "Killed", "Target closed", "crash", "ffmpeg", "out of memory", "Timeout")
    ls = [x.strip() for x in (err or "").splitlines() if x.strip() and not x.strip().startswith("at ")]
    boas = [x for x in ls if any(k in x for k in chaves) and "saiu com" not in x]
    return " | ".join(dict.fromkeys(boas))[:600]


def _rodar_kit(cmd: list, env: dict | None = None):
    # 27/11: Popen para marcar o node logo ao abrir (o Chromium que ele lança herda): num aperto de memória o kernel mata o
    # overlay, que se refaz, e não o worker, a API ou o site (ver planos._filho_de_plano)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(KIT), env=env)
    _abaixo_do_worker(proc.pid)
    out, err = proc.communicate()
    r = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    m = re.search(r"MKSTATS (\{.*\})", r.stdout)
    if r.returncode != 0 or not m:
        causa = _causa_kit(r.stderr)
        raise RuntimeError(f"overlay do kit falhou ({r.returncode})" + (f": {causa}" if causa else "") +
                           f" || fim do log: {r.stderr[-700:]} {r.stdout[-300:]}")
    return r, m


def limpar(base: pathlib.Path, manter: str | None = None) -> None:
    if not base.exists():
        return
    for p in base.iterdir():
        if manter and p.name.startswith(manter):
            continue
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)


def quadro_arquivo(dir_ov: str | None, n: int) -> str | None:
    if not dir_ov:
        return None
    p = os.path.join(dir_ov, f"quadro_{n:05d}.png")
    return p if os.path.exists(p) else None
