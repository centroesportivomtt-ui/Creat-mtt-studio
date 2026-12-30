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
22/12 (batida de loja: páginas «lá né», «é tenho», «ml 49», «e de»): a página quebra pelo SENTIDO (montagem/sentido.py, o espelho de
kit/sentido.js): a frase que cabe fica inteira, o corte cai na vírgula, número fica com a unidade e artigo com o substantivo. A
pontuação que a transcrição tinha vem presa a cada palavra (5º campo de `legendas.palavras`); a troca de gravação da voz (outra
pessoa, outro lugar) também é página nova, e a página termina no corte para a outra pessoa (`fim_no_corte`). A página fica no ar
o tempo de ler (`sentido`, leitura mínima). A letra comum tem piso de leitura (`piso_leitura_cinetica`, `piso_leitura_fluxo`), que
cede onde a página não cabe na faixa do formato e onde o passo do rosto não acha lugar para ela (`legendas.aperto_trechos`).
Imagens das camadas (src/imagem/logo) que são chaves do armazenamento ou caminhos absolutos viram `/@abs/<caminho>`.
"""
from __future__ import annotations

import functools
import json
import os
import pathlib
import re
import shutil
import subprocess
import time

from motor import config
from motor.etapas.montagem import sentido as S
from motor.etapas.montagem.comum import Fontes, gravar_json, hash_obj, montagem_de_hoje
from motor.etapas.montagem.texto_caixas import ELEMENTOS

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
    # 22/12: número nunca é palavra curta («49» é o preço, não um artigo: a página «ml 49» nascia daqui)
    return bool(nu) and not re.search(r"\s", s) and not re.search(r"[0-9]", nu) and (len(nu) <= 2 or nu in CURTAS)


def _cola(w, nx) -> bool:
    """A curta `w` cola na seguinte `nx` (regra do kit): nenhuma das duas é chave, sem pontuação na curta, até 0,45 s. 22/12: a
    unidade («ml») e a palavra que anda com a de antes («lá») não colam (`sentido.colas`)."""
    return S.colas([w, nx], CINETICA_COLA)[0]


def nasce_pagina(g: list, antes: bool = False) -> float:
    """Quando a página aparece: na 1a palavra, ou na 2a se a 1a é curta, não cola na 2a (a 2a é a chave, a curta tem pontuação
    ou a 2a já cola na 3a) e a 2a vem até 0,45 s depois. Mesma regra do kit (legenda_cinetica.js); a página anterior segura
    até lá, para nunca haver uma curta sozinha nem tela vazia. `antes`: a conta de antes de 22/12 (filme antigo sai igual)."""
    if antes:
        if len(g) > 1 and _curta_antes(g[0][2]) and not _cola_antes(g[0], g[1]) and g[1][0] - g[0][0] <= CINETICA_COLA:
            return g[1][0]
        return g[0][0]
    if len(g) > 1 and _curta(g[0][2]) and not S.colas(g, CINETICA_COLA)[0] and g[1][0] - g[0][0] <= CINETICA_COLA:
        return g[1][0]
    return g[0][0]


def _curta_antes(txt) -> bool:
    s = str(txt).strip()
    nu = re.sub(r"[^\w]", "", s.lstrip("~*").rstrip("*").lower())
    return bool(nu) and not re.search(r"\s", s) and (len(nu) <= 2 or nu in CURTAS)


def _cola_antes(w, nx) -> bool:
    return (_curta_antes(w[2]) and not _chave(w) and not _chave(nx) and not re.search(r"[.,;:!?]$", str(w[2]).strip())
            and nx[0] - w[0] <= CINETICA_COLA)


def paginas_cineticas(pal: list, por_pagina: int = CINETICA_POR_PAGINA, por_chave: bool = True, marcas=None, por_de=None) -> list[list]:
    """Páginas da legenda cinética, na mesma regra do kit (legenda_cinetica.js, que chama kit/sentido.js). 22/12: pelo sentido
    (montagem/sentido.py): pausa > 0,45 s, pontuação final e marca de fim de frase abrem página; a frase que cabe em `por_pagina`
    fica inteira e a que não cabe é cortada na vírgula, sem separar o que anda junto; (por_chave) no máximo uma palavra-chave por
    página. O resolvedor usa a mesma função, sem por_chave, para escolher a chave de cada página. `marcas`: `marcas_de_sentido`.
    `por_de(t)`: menos palavras por página para a página que começa em t (o aperto por plano, `legendas.aperto_trechos`)."""
    return S.paginar(sorted(pal, key=lambda w: w[0]), por_pagina, por_chave, marcas or (), por_de)


# ---------------------------------------------------------------- sentido, corte e leitura (22/12)
RESPIRO_DE_FRASE_S = 0.35 # 23/12, letra do filme: a pausa que o corte tirou da fala também separava duas ideias («TOP! | JOGOU, TEMPEROU»)
FRASE_SALTO_S = 0.6       # a mesma gravação retomada mais de 0,6 s adiante (ou para trás): o que foi cortado separava duas frases
HESITACAO = frozenset(("é", "eh", "ah", "ahn", "hum", "hã", "hm", "ãh"))
DEPOIS_DO_VERBO = frozenset(("a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas",
                             "pra", "pro", "para"))        # «é, o vinho», «é, de um litro»: o «é» entre vírgulas é o verbo


def marcas_de_sentido(edl: dict) -> list[list[float]]:
    """[[t, força]] para a quebra de página, tudo lido do EDL de AGORA (nada guardado pelo relógio):
      - a pontuação que a transcrição tinha, presa à palavra que vem depois dela (5º campo da palavra, gravado pelo resolvedor:
        1 = vírgula, 2 = fim de frase, 3 = outra voz);
      - o que a voz do filme diz sozinha: troca de gravação entre duas peças (outra pessoa, outro lugar: força 3) e a mesma
        gravação retomada longe (força 2).
    EDL antigo, com palavras de 4 campos, fica só com as da voz."""
    lg = edl.get("legendas") or {}
    out = S.marcas_das_palavras([w for w in lg.get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) > 2])
    try:
        voz = sorted((v for v in edl.get("voz") or [] if isinstance(v, dict) and "t0" in v), key=lambda v: float(v["t0"]))
        salto = RESPIRO_DE_FRASE_S if letra(edl) else FRASE_SALTO_S
        for a, b in zip(voz, voz[1:]):
            if a.get("fonte") != b.get("fonte"):
                out.append([float(b["t0"]), 3])
            elif "s0" in b and "s1" in a and not -0.05 <= float(b["s0"]) - float(a["s1"]) <= salto:
                out.append([float(b["t0"]), 2])
            elif salto < FRASE_SALTO_S and "s0" in b and "s1" in a and float(b["s0"]) - float(a["s1"]) > 0.08 \
                    and not S.vazia(next((w[2] for w in reversed(lg.get("palavras") or []) if float(w[0]) < float(b["t0"]) - 0.02), "e")):
                out.append([float(b["t0"]), 1])               # a pausa curta que o aperto da fala tirou vale uma vírgula
    except (TypeError, ValueError):
        pass
    return sorted(out)


def sem_hesitacao(pal: list, marcas) -> list:
    """O «é,» de quem procura a palavra («tá na oferta do dia, é, tenho suco») não é desenhado: só quando a transcrição o isolou
    com pontuação dos dois lados (ou no começo da frase, com vírgula depois). Continua em `legendas.palavras` para o QA.
    22/12 (conserto da junção): o «é» VERBO fica («o melhor vinho, é, o vinho Serrano» perdia o verbo: «o melhor vinho / o vinho
    Serrano»): entre vírgulas, com artigo ou preposição logo depois, ele é o verbo da frase. E o «é» que a transcrição deixou
    sozinho entre dois fins de frase («É.») sai: sozinho na tela ele piscava 0,2 s."""
    if not marcas:
        return pal
    ws = [S._v(w) for w in pal]
    L = S.limites(ws, marcas)

    def fora(k: int) -> bool:
        w = ws[k]
        if S.nu(w[0]) not in HESITACAO or w[3] or not (k == 0 or L[k] >= 1):
            return False
        depois = L[k + 1] if k + 1 < len(ws) else 3
        if depois >= 2:                                        # fim de frase logo depois: «..., é.» e o «É.» sozinho
            return True
        if depois != 1:
            return False
        return not (S.nu(w[0]) == "é" and S.nu(ws[k + 1][0]) in DEPOIS_DO_VERBO and not S.tem_digito(ws[k + 1][0]))

    tira = {k for k in range(len(ws)) if fora(k)}
    return [w for k, w in enumerate(pal) if k not in tira] if tira else pal


GAGUEJO = frozenset(("a", "o", "as", "os", "e", "é", "eu", "um", "uma", "de", "do", "da", "no", "na", "pra", "aí", "né", "ó"))
GAGUEJO_S = 0.3


def sem_gaguejo(pal: list) -> list:
    """23/12, letra do filme: a palavrinha dita duas vezes seguidas por quem procura a próxima («uma opção boa, aí, aí») é escrita uma
    vez. Só palavra vazia e colada (até 0,3 s): «muito, muito bom» é ênfase e fica. Continua em `legendas.palavras` para o QA."""
    return [w for k, w in enumerate(pal) if not (k and S.nu(w[2]) in GAGUEJO and S.nu(w[2]) == S.nu(pal[k - 1][2])
                                                 and float(w[0]) - float(pal[k - 1][1]) <= GAGUEJO_S)]


def letra_pedida(edl: dict) -> bool:
    """A legenda deste filme é a que o dono escreveu no pedido (`legenda_pedida`)."""
    return isinstance((edl.get("origem") or {}).get("legenda_do_dono"), dict)


def sem_ne(pal: list) -> list:
    """30/12 (prova real: «NÉ» sozinho na tela quatro vezes e no fim de metade das frases): na legenda pedida pelo dono a muleta «né» não é
    escrita. Continua na voz e em `legendas.palavras` para o QA."""
    return [w for w in pal if S.nu(w[2]) != "né"]


def sem_contagem_do_filme(edl: dict, pal: list, marcas) -> list:
    """22/12 (regra 3 da produção: «contagem como fala solta: vira contador ou sai»): os números da CONTAGEM do filme
    (`sentido.sequencia_de_contagem`: soltos, ditos quase sempre por quem filma, e subindo: «quatro ... seis ... sete», pelo menos
    dois) não são desenhados na legenda. Quem faz contador os mostra no contador; sem contador, saem. Sozinhos numa página eles
    piscavam 0,3 s entre uma oferta e outra. Continuam em `legendas.palavras` (o QA confere a fala; o contador os acha ali). Um
    número solto que não faz sequência fica na tela, na página dele."""
    try:
        fora = set(S.sequencia_de_contagem(pal, marcas, (edl.get("legendas") or {}).get("vozes") or ()))
    except (TypeError, ValueError, IndexError):
        fora = set()
    try:                                                      # 22/12 (junção com o placar): com o contador no ar, a contagem que
        from motor.etapas import produto_falado as PF         # ELE mostra sai mesmo sendo uma só («Quatro» com o 4/10 na tela)
        fora |= PF.contagem_do_placar(edl, pal)
    except Exception:  # noqa: BLE001 - a leitura do placar nunca derruba a legenda
        pass
    return [w for k, w in enumerate(pal) if k not in fora] if fora else pal


# ---------------------------------------------------------------- 22/12 (conserto da junção das três frentes)
# FILME ANTIGO SAI IGUAL. O filme resolvido com a régua de 22/12 leva `legendas.leitura` = "2212" (o resolvedor grava). O que foi
# resolvido e montado antes (sem a marca, com `origem.texto_rosto.algo` de antes) fica com a legenda de antes quando é remontado
# (conserto local, ajuste direto, entrega): a mesma quebra de página, a letra do estilo, a mesma altura. O açougue v14 remontado
# saía com 55 páginas no lugar de 49, a letra de 70 para 92 px e a palavra grande na testa do açougueiro, sem ninguém olhar.
LEITURA_NOVA = "2212"
LEITURA_ANTES = "antes"
ALGOS_2212, OLHAR_2212 = ("tr4", "tr5"), "2212"
ALGOS_DE_ANTES = ("tr1", "tr2", "tr3")                      # `rostos.ALGO` até a manhã de 22/12


def regua_de_antes(edl: dict) -> bool:
    """A legenda deste EDL é a de antes de 22/12? Vale a marca (`legendas.leitura`); sem ela, a prova de que o filme já foi
    encaixado pelo passo do rosto antigo. EDL sem marca e sem essa prova (teste, cena de prova, filme novo) usa a régua de hoje."""
    lg = edl.get("legendas") or {}
    if lg.get("leitura"):
        return lg.get("leitura") == LEITURA_ANTES
    return ((edl.get("origem") or {}).get("texto_rosto") or {}).get("algo") in ALGOS_DE_ANTES


def olhar_de_antes(edl: dict) -> bool:
    """23/12: o filme encaixado em 22/12 (passo tr4 ou tr5) foi aprovado com a legenda em escada, sem cor e com o título
    acompanhado. O master 4K e o conserto pontual dele saem como o dono aprovou; a linha reta e centrada, a palavra em cor e o
    título sozinho valem para filme novo. A marca (`origem.olhar_legenda`) fica no EDL porque o encaixe seguinte troca o `algo`."""
    o = edl.get("origem") or {}
    return regua_de_antes(edl) or o.get("olhar_legenda") == OLHAR_2212 or (o.get("texto_rosto") or {}).get("algo") in ALGOS_2212


def _paginas_contadas(pal: list, por_pagina: int = CINETICA_POR_PAGINA) -> list[list]:
    """A quebra de página da cinética de ANTES de 22/12 (enche até `por_pagina`, pausa, pontuação final, segunda chave), para o
    filme antigo sair igual (`regua_de_antes`)."""
    cola = _cola_antes
    pags, atual = [], []
    for w in sorted(pal, key=lambda w: w[0]):
        if atual and (len(atual) >= por_pagina or w[0] - atual[-1][1] > CINETICA_PAUSA or re.search(r"[.!?]$", str(atual[-1][2]))
                      or (_chave(w) and any(_chave(x) for x in atual))):
            leva = [atual.pop()] if (len(atual) >= por_pagina and len(atual) > 1 and cola(atual[-1], w)) else []
            pags.append(atual)
            atual = leva
        atual.append(w)
    if atual:
        pags.append(atual)
    return pags


# UM ESTILO SÓ PARA PREÇO E PRODUTO (regra 5 da produção). Quando o filme tem o apoio de fala (`produto_falado.oferta_na_palavra`:
# camadas `oferta_*` e `preco_*`, nome e preço na palavra exata, num estilo só), a legenda não faz um segundo estilo: número e
# preço saem como palavra comum (o «10» gigante de «por 10 reais» caía sobre o microfone 4 s depois do «R$ 10,99» do cartão) e o
# nome do produto que tem cartão também («milho» âmbar 0,6 s antes do «MILHO» vermelho). Filme sem essas camadas não muda.
_UNIDADE_DE_PRECO = frozenset(("real", "reais", "centavo", "centavos"))


def camadas_de_oferta(edl: dict) -> list[dict]:
    return [m for m in edl.get("motion") or [] if isinstance(m, dict) and str(m.get("id") or "").startswith(("oferta_", "preco_"))]


def sem_destaque_de_oferta(edl: dict, pal: list) -> list:
    """Cópia de `pal` em que o preço, o número e o nome de produto que tem cartão deixam de ser a palavra grande (ver acima).
    `legendas.palavras` não muda: a marca fica lá para quem confere a fala."""
    ofertas = camadas_de_oferta(edl)
    if not ofertas:
        return pal
    nomes = set()
    for m in ofertas:
        if not str(m.get("id")).startswith("oferta_"):
            continue
        pr = m.get("props") if isinstance(m.get("props"), dict) else {}
        anc = m.get("ancora") if isinstance(m.get("ancora"), dict) else {}
        for txt in (re.split(r"[|·]", str(pr.get("texto") or pr.get("titulo") or ""))[0], anc.get("na_palavra")):
            nomes.update(S.nu(t) for t in str(txt or "").split() if len(S.nu(t)) >= 3 and not S.tem_digito(t) and not S.vazia(t))

    def comum(w) -> bool:
        return _chave(w) and (S.numero(w[2]) or S.nu(w[2]) in _UNIDADE_DE_PRECO or S.nu(w[2]) in nomes)

    return [[*w[:3], 0, *w[4:]] if comum(w) else w for w in pal]


# A SOBRA DA FRASE PARTIDA PELO CARTÃO. A camada de nome/preço (e o cartão de tela cheia) tira da legenda as palavras que caem
# debaixo dela. O que sobrava da frase virava página solta, sem sentido, às vezes piscando: «É» 0,21 s, «Tem», «apenas», «do
# horti», «O que tem», e «um litro» colado na frase seguinte («um litro o melhor vinho»). Era a quebra no meio do sentido voltando
# pela junção. O pedaço de frase que fica de um lado do cartão só é desenhado se ainda diz alguma coisa: 3 palavras ou mais, 2 com
# conteúdo. E não começa em «né»/«viu» (andavam com a palavra que o cartão cobriu) nem termina em artigo ou preposição.
SOBRA_PALAVRAS = 3
SOBRA_CONTEUDO = 2


def _tira_do_cartao(pal: list, cartoes: list, marcas=None, sobras: bool = True) -> set[int]:
    """Índices de `pal` que os cartões tiram da legenda (ver `fora_do_cartao`)."""
    tampada = [any(a - CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cartoes) for w in pal]
    if not any(tampada):
        return set()
    tira = {k for k, x in enumerate(tampada) if x}
    if sobras:
        ws = [S._v(w) for w in pal]
        L = S.limites(ws, marcas or ())
        ini = 0
        for fim in range(1, len(pal) + 1):
            if fim < len(pal) and L[fim] < 2:
                continue
            k = ini                                           # a frase [ini, fim): os pedaços dela que o cartão deixou de fora
            while k < fim and any(tampada[ini:fim]):
                if tampada[k]:
                    k += 1
                    continue
                j = k
                while j < fim and not tampada[j]:
                    j += 1
                a, b = k, j
                while k > ini and a < b and (S.nu(ws[a][0]) in S.LIGA_TRAS or S.nu(ws[a][0]) in HESITACAO):
                    a += 1                                    # «né», «viu», «é»: andavam com a palavra que o cartão cobriu
                while j < fim and b > a and not ws[b - 1][3] and not S.tem_digito(ws[b - 1][0]) and S.nu(ws[b - 1][0]) in S.LIGA_FRENTE:
                    b -= 1                                    # o artigo ou a preposição da palavra que o cartão cobriu
                if b - a < SOBRA_PALAVRAS or sum(1 for x in range(a, b) if not S.vazia(ws[x][0])) < SOBRA_CONTEUDO:
                    a = b = k                                 # não diz nada sozinho: o pedaço inteiro sai
                tira.update(range(k, a))
                tira.update(range(b, j))
                k = j
            ini = fim
    return tira


def fora_do_cartao(pal: list, cartoes: list, marcas=None, sobras: bool = True) -> list:
    """As palavras da legenda que são desenhadas com estes cartões no filme: sai a que começa sob o cartão ou a menos de 0,25 s
    dele (ficaria 0 a poucos quadros) e, com `sobras`, a sobra da frase que o cartão partiu (ver acima). `pal` em ordem de tempo.
    Todas continuam em `legendas.palavras` para o QA."""
    tira = _tira_do_cartao(pal, cartoes, marcas, sobras)
    return [w for k, w in enumerate(pal) if k not in tira] if tira else pal


# O TEXTO DE TELA QUE ESCREVE A PALAVRA DITA É A LEGENDA DELA (22/12, açougue v18, de 2,7 a 4,2 s). Quem fala diz «carnes
# selecionadas»; o rótulo «CARNES SELECIONADAS» entra na palavra e a página de legenda escrevia as mesmas duas palavras 16 px
# abaixo dele, na testa de quem fala. Só os cartões e a palavra grande (COBRE_LEGENDA) tiravam palavra da legenda; o rótulo, que
# não cobre a tela, não tirava nada. No filme aprovado da produção o texto de apoio É a legenda daquela palavra («ALCATRA
# MAMINHA», «RECEITA DIFERENTE!», «TEMPERO O QUÊ? PEGA MARIDO»: sem legenda embaixo) e a legenda segue com o resto da fala
# («PREGO» grande, «AGORA EU QUERO» na legenda).
# Regra (23/12, segunda volta, depois de três filmes reais desmontados pela primeira): o rótulo só é a legenda quando a fala DIZ
# o texto dele, em SEQUÊNCIA e na ordem (palavra vazia no meio pode faltar ou ser outra: «TEMPERO DE CHURRASCO» / «tempero pra
# churrasco»), todas as palavras com conteúdo dele, com o rótulo no ar (ou até 0,25 s antes de ele entrar). Sai da legenda só
# essa sequência, com a palavra vazia do próprio texto na ponta («EU vou lá e crio») e o artigo ou a preposição colados nela («O
# chã de fora»). O resto da frase fica inteiro: a regra de sobra do cartão não vale aqui (ela apagava «39 centavos», dito 1 s
# antes de «NÃO É VALIDADE» entrar). O rótulo que é paráfrase ou placa não tira nada: «NÃO É VALIDADE» sobre «não é data de
# validade», «CARNE FRESCA» com as duas palavras em frases diferentes, «RECEITA DO PREGO» sobre «já vem temperado», e o de uma
# palavra só («VARIEDADE», «CHEGA · CONVERSA · ENTREGA»). E quando tirar deixaria um nome partido («no Smart | SUPER KAL», «uma
# boa | CARNE FRESCA», «CARNE FRESCA | do dia») ou um pedaço de frase que não se sustenta («hoje | A CARNE FRESCA»), também não
# tira nada: a palavra repetida é o defeito menor. Só na régua de hoje (`regua_de_antes`).
TEXTO_QUE_DIZ = {"rotulo": ("titulo", "sub"), "texto_objeto": ("texto",)}                # modelo -> campos escritos na tela (os de COBRE_LEGENDA já cobrem tudo)
_SEPARA_TEXTO = r"[·•|/\n]+|\s[-–—]+\s"                      # «CHÃ DE FORA · LOMBO»: dois textos, cada um com a sua fala
_COLA_NO_NOME = frozenset(x for x in S.LIGA_FRENTE if x not in ("e", "ou", "mas", "nem", "que", "se", "me", "te", "lhe", "não", "é", "tá"))
_NOME_SEGUE = frozenset(("de", "do", "da", "dos", "das"))   # «carne fresca DO dia»: o nome não acabou
_DETERMINANTE = frozenset(("a", "o", "as", "os", "um", "uma", "uns", "umas", "meu", "minha", "meus", "minhas", "seu", "sua", "seus", "suas",
                           "nosso", "nossa", "esse", "essa", "esses", "essas", "este", "esta", "aquele", "aquela", "cada"))   # «UMA boa | carne fresca»
DITA_CONTEUDO = 2                                            # o texto de tela só é a legenda com duas palavras com conteúdo ou mais
DITA_RESTO_PALAVRAS = 2                                      # o que fica da frase de cada lado da sequência: 2 palavras, 1 com conteúdo
DITA_RESTO_CONTEUDO = 1


def _partes(t) -> list[str]:
    """A palavra em pedaços sem caixa nem acento: «pós-ceia,» -> [pos, ceia] (o rótulo «PÓS-CEIA» é lido do mesmo jeito)."""
    import unicodedata
    cru = unicodedata.normalize("NFD", S._cru(t).lower())
    return [x for x in re.split(r"[\W_]+", "".join(c for c in cru if not unicodedata.combining(c))) if x]


def _textos_da_camada(m: dict) -> list[list[tuple[str, bool]]]:
    """Os textos que a camada escreve, cada um como [(pedaço, é palavra vazia?)]: o campo inteiro e, quando ele tem separador
    («CHÃ DE FORA · LOMBO»), cada parte. Só entra o texto com DUAS palavras com conteúdo ou mais: o rótulo de uma palavra
    («VARIEDADE», «CHEGA · CONVERSA · ENTREGA») é placa, e tirar a palavra dele do meio da fala deixava um buraco na frase."""
    pr = m.get("props") if isinstance(m.get("props"), dict) else {}
    out = []
    for c in TEXTO_QUE_DIZ.get(m.get("modelo")) or ():
        v = pr.get(c)
        if not isinstance(v, str):
            continue
        partes = [[(p, S.vazia(t)) for t in seg.split() for p in _partes(t)] for seg in re.split(_SEPARA_TEXTO, v)]
        partes = [x for x in partes if x]
        for toks in ([[y for x in partes for y in x]] if len(partes) > 1 else []) + partes:
            if sum(1 for _, vz in toks if not vz) >= DITA_CONTEUDO:
                out.append(toks)
    return out


def _sequencias_ditas(seg: list, falas: list, L: list, k0: int, k1: int) -> list[tuple[int, int]]:
    """Onde a fala [k0, k1) diz o texto `seg` em sequência: [(primeira palavra, última)]. `falas[k]`: os pedaços da palavra k e
    se ela é vazia. Vale a sequência que diz TODAS as palavras com conteúdo do texto, na ordem, só com palavra vazia entre elas
    (a do texto pode faltar na fala e a da fala pode não estar no texto), sem fim de frase no meio."""
    cheias = sum(1 for _, vz in seg if not vz)
    p0 = next(p for p, (_, vz) in enumerate(seg) if not vz)   # começa na primeira palavra com conteúdo; a vazia da ponta entra depois
    out, livre = [], k0
    for i in range(k0, k1):
        if i < livre:
            continue
        s, t, ult, ditas = i, p0, None, 0
        while s < k1 and t < len(seg):
            if s > i and L[s] >= 2:
                break                                         # a frase acabou (pausa, ponto, outra voz) no meio do texto
            ps, vz = falas[s]
            if ps and [x for x, _ in seg[t:t + len(ps)]] == ps:
                ditas += sum(1 for _, v in seg[t:t + len(ps)] if not v)
                ult, s, t = s, s + 1, t + len(ps)
            elif seg[t][1]:
                t += 1                                        # a palavra vazia do texto que a fala não disse
            elif vz and ult is not None:
                s += 1                                        # a palavra vazia da fala que o texto não tem
            else:
                break
        if ult is None or ditas < cheias:
            continue
        a, s, tp, outro = i, i - 1, p0, False                 # a palavra vazia do próprio texto na ponta («EU vou lá e crio», «TV de 75»)
        while s >= max(k0, livre) and L[s + 1] < 2 and tp > 0:
            ps, vz = falas[s]
            if ps and tp - len(ps) >= 0 and [x for x, _ in seg[tp - len(ps):tp]] == ps:
                a, tp = s, tp - len(ps)
            elif not vz:
                # a ponta do texto está na fala, mas com outra palavra no meio: «SÓ NO SUPER KAL» sobre «no SMART Super Kal» é
                # outro nome, não a fala escrita
                outro = s - 1 >= k0 and L[s] < 2 and falas[s - 1][0] == [seg[tp - 1][0]]
                break
            s -= 1
        if not outro:
            out.append((a, ult))
        livre = ult + 1
    return out


# 23/12 (açougue v23: «NÓS TEM TUDO» na tela). A legenda escreve a concordância certa do verbo colado no «nós»; o áudio não muda.
# Só o «nós», e só quando ele é o sujeito sem dúvida: abre a oração (começo de frase ou vírgula) ou vem depois de uma palavra de
# `_ANTES_DO_NOS`. No resto ele pode ser o objeto ou o termo da comparação: «quem atende nós tem carinho», «pra nós tem desconto»,
# «mais barato que nós não tem». «Vocês», «eles» e «a gente» ficaram de fora por isso («atender vocês é»), e «é», «tá» e «foi»
# também («quem fez foi»). Se um texto da tela escreve a mesma expressão, ela é a graça do filme e fica.
_VERBO_DO_NOS = {"tem": "temos", "vai": "vamos", "faz": "fazemos", "vende": "vendemos", "trabalha": "trabalhamos", "quer": "queremos",
                 "pode": "podemos", "tinha": "tínhamos", "fez": "fizemos", "entrega": "entregamos", "atende": "atendemos",
                 "prepara": "preparamos", "corta": "cortamos"}
_NO_MEIO = frozenset(("já", "só", "também", "aqui", "sempre", "não", "ainda"))           # «nós também tem»
_ANTES_DO_NOS = frozenset(("aqui", "lá", "hoje", "agora", "então", "mas", "porque", "onde", "quando", "se"))
# sem pontuação na transcrição, a maiúscula ou a respirada antes do «nós» abre a oração, menos depois do que pede objeto ou compara
PAUSA_ORACAO = 0.15
_PEDE_O_NOS = re.compile(r".*(?:ar|er|ir|ndo)|quem|como|igual|feito|entre|menos|você|sobre|serve|espera|ajuda|visita|conhece|procura|recebe|chama|ama|busca")


def abre_com_nos(pal: list, k: int) -> bool:
    """«... pega marido (0,19 s) nós tem tudo», «... o básico Nós tem»: o «nós» da palavra `k` começa a oração?"""
    antes = S.nu(pal[k - 1][2]) if k else ""
    return bool(k and S.nu(pal[k][2]) == "nós" and (S.maiuscula(str(pal[k][2])) or float(pal[k][0]) - float(pal[k - 1][1]) >= PAUSA_ORACAO)
                and not S.vazia(antes) and antes not in _VERBO_DO_NOS and not _PEDE_O_NOS.fullmatch(antes))


def concordancia(pal: list, na_tela: str = "") -> dict[int, str]:
    """{índice em `pal`: o verbo certo} do verbo que discorda do «nós» que é o sujeito dele."""
    ws, out = [S._v(w) for w in pal], {}
    L, tela = S.limites(ws, S.marcas_das_palavras(pal)), f" {' '.join(_partes(na_tela))} "
    nus = [S.nu(w[0]) for w in ws]

    def abre(k: int) -> bool:
        return k == 0 or L[k] >= 1
    for k in range(1, len(ws)):
        a = k - 2 if nus[k - 1] in _NO_MEIO and k > 1 and L[k - 1] < 1 else k - 1
        certo = _VERBO_DO_NOS.get(nus[k])
        if not certo or nus[a] != "nós" or L[k] >= 1:
            continue
        if not (abre(a) or abre_com_nos(pal, a) or nus[a - 1] in _ANTES_DO_NOS or (nus[a - 1] == "e" and abre(a - 1))):
            continue
        if f" {' '.join(_partes(' '.join(w[0] for w in ws[a:k + 1])))} " in tela:
            continue
        cru = str(pal[k][2]).strip()
        out[k] = (certo[:1].upper() + certo[1:] if S.maiuscula(cru) else certo) + cru[len(cru.rstrip(".,;:!?…")):]
    return out


# 23/12 (noite): a forma FALADA que, escrita, lê como erro de digitação, e a palavra que o Brasil escreve com «lh». Só o texto muda, com nota; o
# áudio fica. Lista curta de propósito: trocar todo «ll» quebraria marca, nome próprio e «tortilla», e gíria («pra», «tá») e diminutivo certo
# («temperozinho») são o jeito de quem fala.
_COMO_SE_ESCREVE = {"poucozinho": "pouquinho", "poucozinha": "pouquinha", "poucozinhos": "pouquinhos", "poucozinhas": "pouquinhas",
                    "parrilla": "parrilha", "parrillas": "parrilhas"}
_CHAMA = frozenset(("ó", "olha", "olhe", "aqui", "aí", "daí", "agora", "então", "e"))      # «ó, aqui bota uma batatinha»: o que pode vir antes do verbo
FALA_PERTO_S = 12.0


def _nomes_que_ficam(edl: dict, pal: list) -> set[str]:
    """As palavras que são nome neste filme e não mudam de grafia: a marca e os nomes do projeto, a que a imagem do material mostra escrita
    e a dita com maiúscula no meio da frase."""
    o = edl.get("origem") or {}
    marca = o.get("marca") if isinstance(o.get("marca"), dict) else {}
    vistas = [d.get("palavra") for d in (o.get("texto_dito") or {}).get("disputadas") or [] if isinstance(d, dict) and d.get("vista")]
    fora = {p for t in (marca.get("nome"), *(o.get("legenda_nomes") or []), *vistas) for p in _partes(t or "")}
    for a, b in zip(pal, pal[1:]):
        if S.maiuscula(str(b[2])) and not S.fim_forte(a[2]) and not (len(b) > 4 and b[4]) and float(b[0]) - float(a[1]) < PAUSA_ORACAO:
            fora.update(_partes(b[2]))
    return fora


def como_se_escreve(texto: str, ficam=()) -> str:
    """O texto com as palavras de `_COMO_SE_ESCREVE` na forma escrita, na caixa em que vieram."""
    def por(m: re.Match) -> str:
        novo = _COMO_SE_ESCREVE.get(m[0].lower())
        if not novo or set(_partes(m[0])) & set(ficam):
            return m[0]
        return novo.upper() if m[0].isupper() else novo.capitalize() if m[0][0].isupper() else novo
    return re.sub(r"[^\W\d_]+", por, texto)


_OLHA = ("ó", "olha", "olhe")
_ARTIGO = frozenset(("o", "a", "os", "as", "um", "uma", "uns", "umas"))
_LIGA_NOME = frozenset(("de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "em", "com", "pra", "pro", "por"))
_FIM_DA_ORDEM = frozenset(("aqui", "aí", "ali", "lá", "né", "também", "hoje", "agora", "gente", "pessoal"))
_VERBO_DA_FRASE = frozenset(("não", "já", "era", "ficou", "ajuda", "custa", "vale", "muda", "faz", "dá"))


def _so_o_objeto(ws: list, nus: list[str], L: list, M: list, k: int) -> bool:
    """Depois da palavra k a oração tem só o objeto da ordem («uma batatinha do lado»), ou outra ordem igual emendada («fazer um molho»)?
    Qualquer outra palavra pode ser o verbo da frase («aqui comprar um carro é fácil», «...na loja ajuda muito»), e aí o infinitivo está certo.
    O verbo depois da pausa também conta («comprar uma casa... é um sonho»), a não ser que abra frase nova."""
    abre = lambda x: S.maiuscula(ws[x][0]) and ws[x][1] - ws[x - 1][2] >= PAUSA_ORACAO      # noqa: E731 - a maiúscula depois da pausa abre frase («... É uma opção»)
    j, fim = k + 1, next((x for x in range(k + 1, len(nus)) if L[x] >= 2 or abre(x)), len(nus))
    while True:
        if fim - j < 2 or nus[j] not in _ARTIGO:
            return False
        j += 2                                                # o artigo e o nome
        while j < fim and nus[j] in _LIGA_NOME:
            j += 2 if j + 1 < fim and nus[j + 1] not in _ARTIGO else 3
        while j < fim and nus[j] in _FIM_DA_ORDEM:
            j += 1
        if j >= fim or not re.fullmatch(r"[^\W\d_]{2,}[aei]r", nus[j]):
            break
        j += 1
    frase_nova = fim >= len(nus) or M[fim] >= 2 or S.fim_forte(ws[fim - 1][0]) or S.maiuscula(ws[fim][0])
    return j == fim and (frase_nova or nus[fim] not in S.AUXILIAR | _VERBO_DA_FRASE)


def infinitivo_solto(pal: list) -> dict[int, str]:
    """{índice: a forma sem o «r»} do infinitivo dito como ordem («ó, aqui botar uma batatinha do lado»). Infinitivo é português certo quase
    sempre («aqui comprar é fácil», «agora malhar cedo muda tudo»), então vale só com tudo junto: o chamado «ó» ou «olha» na mesma oração, sem
    auxiliar nem preposição antes; depois dele só o objeto (`_so_o_objeto`); e a mesma fala já disse o verbo sem o «r» («bota pra assar»)."""
    ws, out = [S._v(w) for w in pal], {}
    M = S.forcas_das_marcas(ws, S.marcas_das_palavras(pal))
    L, nus = S.limites(ws, (), M), [S.nu(w[0]) for w in ws]
    for k in range(1, len(ws) - 1):
        v = nus[k]
        if not re.fullmatch(r"[^\W\d_]{2,}ar", v) or L[k] >= 2 or L[k + 1] >= 2 or nus[k - 1] not in _CHAMA - {"e"}:
            continue
        a = k - 1
        while a > 0 and L[a] < 2 and nus[a] not in _OLHA and nus[a - 1] in _CHAMA:
            a -= 1
        if not set(nus[a:k]) & set(_OLHA) or not _so_o_objeto(ws, nus, L, M, k):
            continue
        if not any(nus[j] == v[:-1] and abs(ws[j][1] - ws[k][1]) <= FALA_PERTO_S for j in range(len(ws)) if j != k):
            continue
        cru = str(pal[k][2]).strip()
        n = len(cru.rstrip(".,;:!?…"))
        out[k] = cru[:n - 1] + cru[n:]
    return out


def _escrita_certa(edl: dict, pal: list) -> tuple[list, list[str]]:
    """(as palavras da legenda como se escrevem, notas); os textos da tela mudam NO LUGAR, pela mesma tabela."""
    notas, ficam = [], _nomes_que_ficam(edl, pal)
    trocas = {k: n for k, w in enumerate(pal) if (n := como_se_escreve(str(w[2]), ficam)) != str(w[2])}
    soltos = infinitivo_solto(pal)
    if trocas or soltos:
        notas.append("legenda: escrito como se escreve (" + ", ".join(f"{str(pal[k][2]).strip()} -> {n.strip()}" for k, n in sorted({**trocas, **soltos}.items()))
                     + "); o áudio não muda")
        pal = [[*w[:2], {**trocas, **soltos}[k], *w[3:]] if k in trocas or k in soltos else w for k, w in enumerate(pal)]

    def nos(v):
        if isinstance(v, str):
            return como_se_escreve(v, ficam)
        return [nos(x) for x in v] if isinstance(v, list) else {k: nos(x) if k == "texto" else x for k, x in v.items()} if isinstance(v, dict) else v
    for m in [*(edl.get("motion") or []), *(edl.get("efeitos") or [])]:
        alvo = m.get("props") if isinstance(m, dict) and isinstance(m.get("props"), dict) else m
        for c in ("texto", "titulo", "sub", "linhas", "partes", "itens", "cta", "apoio") if isinstance(alvo, dict) else ():
            if alvo.get(c) and (novo := nos(alvo[c])) != alvo[c]:
                notas.append(f"texto de tela: «{alvo[c]}» escrito «{novo}»")
                alvo[c] = novo
    return pal, notas


def arrumar_palavras(edl: dict) -> list[str]:
    """NO LUGAR, no começo da montagem de filme do olhar de hoje. O que o açougue v22 e o v23 mostraram e nenhuma conferência viu:
    - concordância: «nós tem» sai escrito «nós temos» (`concordancia`);
    - gaguejo colapsado: a transcrição põe duas palavras no mesmo instante e repete a de antes («É uma É opção», «uma» e «É» aos
      25,864 s). Só com as TRÊS palavras no mesmo instante a repetição sai («que tem que falar» é fala: ali a primeira nasce 0,16 s antes);
    - nome partido entre páginas («pega | marido»): o termo que outro texto da tela escreve inteiro (item de lista, palavra que sai da
      boca) vai com maiúscula nas palavras dele, e a regra do nome próprio nunca o separa."""
    lg = edl.get("legendas")
    if not isinstance(lg, dict) or not lg.get("palavras") or olhar_de_antes(edl):
        return []
    from motor.etapas import tipografia as TIP
    TIP.vestir(edl)                                           # 23/12: a letra do filme, uma só para todo texto, decidida antes de medir
    pal, notas = lg["palavras"], []
    fora = {k for k in range(2, len(pal)) if S.nu(pal[k][2]) and S.nu(pal[k][2]) == S.nu(pal[k - 2][2])
            and abs(float(pal[k][0]) - float(pal[k - 1][0])) < (0.08 if len(S.nu(pal[k][2])) <= 2 and float(pal[k - 1][1]) - float(pal[k - 1][0]) < 0.1 else 0.03)
            and float(pal[k - 1][0]) - float(pal[k - 2][0]) < 0.06}
    if fora:
        notas.append("legenda: palavra repetida no mesmo instante saiu (" + ", ".join(str(pal[k][2]) for k in sorted(fora)) + ")")
        pal = S.sem_palavras(pal, fora)
    if tela_dita(edl):
        pal, escritas = _escrita_certa(edl, pal)
        notas += escritas
    trocas = concordancia(pal, " | ".join(str(v) for m in edl.get("motion") or [] if isinstance(m, dict)
                                          for v in (m.get("props") or {}).values() if isinstance(v, (str, list))))
    if trocas:
        pal = [[*w[:2], trocas[k], *w[3:]] if k in trocas else w for k, w in enumerate(pal)]
        notas.append("legenda: concordância escrita certa (" + ", ".join(trocas[k] for k in sorted(trocas)) + "); o áudio não muda")
    abrem = [[float(w[0]), 2] for k, w in enumerate(pal) if abre_com_nos(pal, k) and not (len(w) > 4 and w[4])]
    if abrem:                                                 # e a página vira ali, como na frase com ponto
        pal = [list(w) for w in pal]
        S.prender_marcas(pal, abrem)
        notas.append("legenda: a página vira antes do «nós» que abre a oração")
    termos = [str(i.get("texto") or "") for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "lista_mao"
              for i in (m.get("props") or {}).get("itens") or [] if isinstance(i, dict)]
    termos += [str(x.get("texto") or "") for x in edl.get("efeitos") or [] if isinstance(x, dict) and x.get("tipo") == "texto_objeto"]
    for chave in {tuple(S.nu(p) for p in t.split()) for t in termos}:
        if not 2 <= len(chave) <= 3 or any(S.vazia(p) for p in chave):
            continue
        for a in range(len(pal) - len(chave) + 1):
            if tuple(S.nu(w[2]) for w in pal[a:a + len(chave)]) == chave and not all(S.maiuscula(str(w[2])) for w in pal[a:a + len(chave)]):
                pal = [([*w[:2], str(w[2])[:1].upper() + str(w[2])[1:], *w[3:]] if a <= k < a + len(chave) else w) for k, w in enumerate(pal)]
                notas.append("legenda: «" + " ".join(str(w[2]) for w in pal[a:a + len(chave)]) + "» não se separa")
    if notas:
        lg["palavras"] = pal
    return notas


def letra(edl: dict) -> dict | None:
    """A letra do filme (`origem.letra`, tipografia.vestir), quando a legenda está com ela. None: filme de antes, ou de outro estilo."""
    le = (edl.get("origem") or {}).get("letra")
    ac = (edl.get("legendas") or {}).get("acervo")
    return le if isinstance(le, dict) and isinstance(ac, dict) and ac.get("id") == le.get("id") else None


def nomes_inteiros(edl: dict, pal: list) -> set[int]:
    """Os índices k em que `pal[k-1]` e `pal[k]` são o mesmo nome e nunca ficam em páginas diferentes («NO MERCADO | BOA FEIRA»): o nome da casa, o
    nome composto do produto («sal grosso») e o produto com a marca dele («costela Ribeirão»)."""
    from motor.apoio_externo import prateleira
    from motor.apoio_externo.regras import coisa_concreta, nome_composto
    _coisa = lambda t: bool(prateleira.coisas_ditas([str(t)]))      # noqa: E731 - «churrasco. Salzinho grosso»: a segunda é outra coisa, não a marca da primeira
    o = edl.get("origem") or {}
    marca = o.get("marca") if isinstance(o.get("marca"), dict) else {}
    casa = {S.nu(p) for t in (marca.get("nome"), *(o.get("legenda_nomes") or [])) if t for p in str(t).split() if S.nu(p)}
    out, n = set(), len(pal)
    nome = lambda w: S.maiuscula(str(w[2])) and S.nu(w[2]) not in S.ABRE_FRASE and S.nu(w[2]) not in _VERBO_DO_NOS       # noqa: E731
    for k in range(1, n):
        a, b = pal[k - 1], pal[k]
        if float(b[0]) - float(a[1]) > CINETICA_PAUSA or (len(b) > 4 and b[4]):
            continue
        if nome(b) and (nome(a) and (S.nu(a[2]) in casa or S.nu(b[2]) in casa or float(b[0]) - float(a[1]) < 0.12) or coisa_concreta(a[2]) and not _coisa(b[2])):
            out.add(k)
        for j in range(k + 1, min(n, k + 3) + 1):
            if nome_composto([w[2] for w in pal[k - 1:j]]):
                out.update(range(k, j))
    return out


def abre_a_pagina(g: list) -> tuple[float, int]:
    """(quando a página da letra do filme aparece, com quantas palavras): já com a segunda, para nunca haver uma palavra sozinha fora do
    centro. A primeira espera no máximo ABRE_ESPERA (ainda está sendo dita) e a segunda se adianta no máximo ABRE_ADIANTA; sem jeito, a
    primeira abre só."""
    k = 2 if len(g) > 2 and all(S.vazia(w[2]) for w in g[:2]) and S.colas(g, CINETICA_COLA)[0] else 1      # «que é | uma carne»: as vazias esperam a palavra
    t0 = float(g[0][0])
    if len(g) <= k:
        return t0, 1
    t = max(t0, float(g[k][0]) - ABRE_ADIANTA)
    return (round(t, 3), k + 1) if t - t0 <= ABRE_ESPERA else (t0, 1)


ABRE_ESPERA, ABRE_ADIANTA = 0.3, 0.2
# no filme de encarte, a palavra que elogia também vende: é ela que leva a cor na página sem produto («bem FRESQUINHO», «é um
# SUCESSO»), como no filme aprovado
_ELOGIO = frozenset(("melhor", "melhores", "especial", "especiais", "fácil", "fresco", "fresca", "frescos", "frescas", "fresquinho", "fresquinha", "temperado",
                     "temperada", "selecionada", "selecionadas", "selecionado", "selecionados", "diferente", "diferenciada", "diferenciado", "tradicional", "maravilhoso",
                     "maravilhosa", "delicioso", "deliciosa", "gostoso", "gostosa", "suculento", "suculenta", "macio", "macia", "saboroso", "saborosa", "sucesso",
                     "show", "top", "perfeito", "perfeita", "incrível", "grátis", "promoção", "oferta", "ofertas", "desconto", "economia", "barato", "novidade",
                     "exclusivo", "exclusiva", "artesanal", "caseiro", "caseira", "requinte", "procurado", "procurada", "imperdível", "premium", "receita"))
_GESTO = frozenset(("abraço", "abraços", "abraco", "beijo", "beijos", "aperto", "sorriso"))      # têm foto na prateleira, mas não se vendem


def palavras_que_vendem(edl: dict, g: list) -> list[int]:
    """23/12, a régua do filme aprovado da produção («DA CEIA DO NATAL», «NO SMART SUPER KAL», «UMA BATATINHA DO LADO»): em cada página,
    a palavra que nomeia o que se vende sai na cor de destaque, no tamanho da linha. Uma por página: a marca inteira (as palavras do
    nome da casa seguidas) ou, sem ela, a coisa concreta mais comprida, com o nome composto inteiro («coxão duro»). Filme com o apoio nome + preço na tela: nenhuma (um estilo só
    para produto, `sem_destaque_de_oferta`). -> índices em `g`."""
    from motor.apoio_externo.regras import coisa_concreta, nome_composto
    if any(str(m.get("id") or "").startswith(("oferta_", "preco_")) for m in edl.get("motion") or [] if isinstance(m, dict)):
        return []
    o = edl.get("origem") or {}
    marca = o.get("marca") if isinstance(o.get("marca"), dict) else {}
    casa = {S.nu(p) for t in (marca.get("nome"), *[m["props"].get("cargo") for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "chip"
                                                    and isinstance(m.get("props"), dict)]) if t for p in re.split(r"[\s·•|]+", str(t)) if S.nu(p)}
    nomes = casa & {S.nu(x) for x in o.get("legenda_nomes") or []}
    if nomes:                                                 # «Smart Super Kal»: o nome conhecido e o que anda colado nele no nome da casa
        com = [k for k, w in enumerate(g) if S.nu(w[2]) in casa and S.maiuscula(str(w[2]))]
        if any(S.nu(g[k][2]) in nomes for k in com):
            while com[0] > 0 and S.maiuscula(str(g[com[0] - 1][2])) and not S.vazia(g[com[0] - 1][2]) and g[com[0]][0] - g[com[0] - 1][1] < 0.15:
                com.insert(0, com[0] - 1)                     # «Novo Mercado Azul», com a casa cadastrada só como «Mercado Azul»
            return com
    cand = [[k] for k, w in enumerate(g) if not S.vazia(w[2]) and not S.tem_digito(w[2]) and S.nu(w[2]) not in _GESTO and coisa_concreta(w[2])]
    cand += [list(range(a, b)) for a in range(len(g)) for b in range(a + 2, min(len(g), a + 4) + 1) if nome_composto([w[2] for w in g[a:b]])]
    le = letra(edl)
    if le:                                                    # o produto com a marca dele («costela Ribeirão»), e o elogio na página sem produto
        junto = nomes_inteiros(edl, g)
        cand = [ks + [k for k in range(ks[-1] + 1, len(g)) if all(x in junto for x in range(ks[-1] + 1, k + 1))] for ks in cand]
        if not cand and le.get("encarte"):
            cand = [[k] for k, w in enumerate(g) if S.nu(w[2]) in _ELOGIO]
    return max(cand, key=lambda ks: (sum(len(S.nu(g[k][2])) for k in ks), -ks[0])) if cand else []


def cor_que_vende(edl: dict, est: dict) -> str:
    """A cor da palavra que vende: a primeira da paleta do filme que lê no contorno da linha; sem nenhuma, o âmbar. Nunca a cor da linha
    (o vermelho não lê no contorno preto, e o kit o devolvia branco: açougue, 21 páginas sem uma palavra em cor)."""
    from motor.etapas.montagem import rostos as RO
    cont, dele = est.get("corContorno"), est.get("corChave")
    cores = [RO.CORES_CHAVE.get(dele, dele)] if isinstance(dele, str) else []
    cores = [c for c in [*cores, *(hx for _, hx in RO.paleta_destaque(edl)), RO.CORES_CHAVE["ambar"]] if re.fullmatch(r"#[0-9A-Fa-f]{6}", c)]
    le = lambda c: float(RO.razao_wcag(RO._rgb(c), RO._rgb(cont or "#000000"))) >= (4.5 if cont else RO.CONTORNO_MIN)      # noqa: E731
    return next((c for c in cores if le(c)), cores[0])


def chave_da_pagina(edl: dict, g: list, vende: list[int]) -> int | None:
    """23/12 (açougue: «NO SMART / SUPER / KAL» com SUPER gigante e KAL pequeno; «JOGOU» gigante): a palavra grande da página `g`. Nome de
    várias palavras não cresce pela metade: fica inteiro, na cor. Em peça de cliente a grande é a palavra que vende; na página sem ela, só
    preço, marca ou o que a transcrição pontuada garante que é nome (sem pontuação, a maiúscula de «Jogou» é começo de frase)."""
    k = next((k for k, w in enumerate(g) if _chave(w)), None)
    if k is None or S.tem_digito(g[k][2]):
        return k
    o = edl.get("origem") or {}
    marca = o.get("marca") if isinstance(o.get("marca"), dict) else {}
    if k in vende:
        return k if len(vende) == 1 else None
    if marca.get("dona") != "cliente":
        return k
    if vende:
        return vende[0] if len(vende) == 1 else None
    nomes = {S.nu(x) for x in (*str(marca.get("nome") or "").split(), *(o.get("legenda_nomes") or []))}
    return k if S.nu(g[k][2]) in nomes or any(len(w) > 4 and w[4] == 1 for w in (edl.get("legendas") or {}).get("palavras") or []) else None      # vírgula: só a transcrição pontuada tem


# o texto da lista só cala a legenda quando a fala é afirmação: «sem taxa, sem juros», «sal grosso não» e «tudo menos mel» ficam escritos
_NEGA = frozenset(("sem", "nao", "nem", "nunca", "jamais", "nada", "nenhum", "nenhuma", "zero", "menos", "exceto"))
_PLURAL = (("oes", "ao"), ("aes", "ao"), ("ais", "al"), ("eis", "el"), ("ois", "ol"), ("ns", "m"), ("res", "r"), ("zes", "z"), ("s", ""))


def _mesma_coisa(dita: str, item: str) -> bool:
    """A palavra da fala é a do item: igual, no plural ou no diminutivo («salzinho» / «sal»). Nunca por começo («melhores» / «mel»).
    As duas já sem caixa nem acento (`_partes`)."""
    def singular(p: str) -> set[str]:
        return {p} | {p[:-len(f)] + b for f, b in _PLURAL if p.endswith(f) and len(p) > 3}
    formas = singular(dita)
    for p in tuple(formas):
        if m := re.fullmatch(r"(.{2,})zinh[oa]", p):
            formas.add(m[1])                                  # «pãozinho», «cafezinho»
        if m := re.fullmatch(r"(.{3,})inh([oa])", p):         # «queijinho», «carninha», «franguinho», «porquinho»
            r = re.sub("qu$", "c", re.sub("gu$", "g", m[1]))
            formas |= {m[1], r + m[2], m[1] + "e"}
    return bool(formas & singular(item))


def lista_se_le(m: dict) -> bool:
    """A lista na tela está em letra de legenda (`CINETICA_PISO_TAMANHO`)? Abaixo disso ela não substitui a legenda."""
    from motor.etapas.montagem import texto_caixas as TC
    return float((m.get("props") or {}).get("corpo") or 0) >= round(CINETICA_PISO_TAMANHO / TC.W_PADRAO, 4) - 1e-6


def _ditas_na_lista(edl: dict, ws: list, L: list, fora: set) -> set[int]:
    """23/12 (açougue v23: a lista dos temperos no alto e a legenda escrevendo as mesmas palavras embaixo): com a lista no ar e em
    letra que se lê, a legenda não escreve os itens. Saem só as palavras do item e o «e»/«ou» entre dois itens seguidos; o resto da
    frase fica. A frase com negação fica inteira, e o item também quando tirá-lo deixaria um pedaço solto: preposição ou artigo
    antes dele («com mel»), ou o nome que continua («queijo coalho»)."""
    n, tira = len(ws), set()
    partes = [_partes(w[0]) for w in ws]
    for m in edl.get("motion") or []:
        if not isinstance(m, dict) or m.get("modelo") != "lista_mao" or not lista_se_le(m):
            continue
        achados, k = [], 0
        for it in m["props"].get("itens") or []:
            alvo = [p for p in _partes(it.get("texto")) if not S.vazia(p)] if isinstance(it, dict) else []
            t = float(it.get("i", m["de"])) if alvo else 0.0
            for a in [x for x in range(k, n) if t - 0.15 <= ws[x][1] < min(float(m["ate"]), t + 1.5)] if alvo else ():
                x, p = a, 0
                while x < n and p < len(alvo) and x not in fora and (x == a or L[x] < 3):
                    ps = partes[x]
                    if ps and all(q < len(alvo) and _mesma_coisa(y, alvo[q]) for q, y in enumerate(ps, p)):
                        p += len(ps)
                    elif x == a or not S.vazia(ws[x][0]):
                        break
                    x += 1
                if p == len(alvo):
                    achados.append((a, x))
                    k = x
                    break
        if not achados:
            continue
        ini, fim = achados[0][0], achados[-1][1]              # as frases inteiras em que os itens são ditos
        while ini > 0 and L[ini] < 2:
            ini -= 1
        while fim < n and L[fim] < 2:
            fim += 1
        if any(p in _NEGA for ps in partes[ini:fim] for p in ps):
            continue
        comecos = {a for a, _ in achados}
        for a, b in achados:
            e = a - 1 if a >= 2 and S.nu(ws[a - 1][0]) in ("e", "ou") and a - 2 in tira else a
            if e and L[e] < 2 and e - 1 not in tira | fora and S.nu(ws[e - 1][0]) in S.LIGA_FRENTE:
                continue
            if b < n and L[b] < 1 and b not in comecos and S.nu(ws[b][0]) not in ("e", "ou"):
                continue
            tira.update(range(e, b))
    return tira


def ditas_na_tela(edl: dict, pal: list, marcas=None, fora=()) -> set[int]:
    """Índices de `pal` (em ordem de tempo) que não são desenhados na legenda porque um texto de tela os escreve enquanto são
    ditos (ver acima): a sequência, o artigo ou a preposição colados antes dela e o «né» colado depois. `marcas`: as de
    `marcas_de_sentido` (sem elas, as do EDL); `fora`: os índices que os cartões já tiraram (valem como fim de frase)."""
    ws = [S._v(w) for w in pal]
    if not ws:
        return set()
    L = S.limites(ws, marcas_de_sentido(edl) if marcas is None else marcas)
    fora = set(fora or ())
    falas = [(_partes(w[0]), S.vazia(w[0])) for w in ws]
    n = len(ws)
    tira: set[int] = set() if olhar_de_antes(edl) else _ditas_na_lista(edl, ws, L, fora)

    def borda(k: int) -> bool:                                # entre a palavra k-1 e a k a frase acaba (ou um cartão, ou outro texto)
        return k <= 0 or k >= n or L[k] >= 2 or k in fora or (k - 1) in fora or k in tira or (k - 1) in tira

    def sustenta(a: int, b: int) -> bool:
        return b - a >= DITA_RESTO_PALAVRAS and sum(1 for x in range(a, b) if not falas[x][1]) >= DITA_RESTO_CONTEUDO

    # 23/12 (açougue): a palavra que sai da boca («PEGA MARIDO», efeito texto_objeto) também é texto de tela: a legenda não a repete
    voam = [{"modelo": "texto_objeto", "de": x.get("de"), "ate": x.get("ate"), "props": {"texto": x.get("texto")}}
            for x in edl.get("efeitos") or [] if isinstance(x, dict) and x.get("tipo") == "texto_objeto" and x.get("sentido") != "entra"
            and not olhar_de_antes(edl) and not (tela_dita(edl) and x.get("id") == ((edl["origem"].get("piada") or {}).get("efeito")))]      # (o que ENTRA na cabeça some antes de a palavra ser dita: a legenda a escreve)
    for m in [*(edl.get("motion") or []), *voam]:
        if not isinstance(m, dict) or m.get("modelo") not in TEXTO_QUE_DIZ:
            continue
        try:
            de, ate = float(m["de"]), float(m["ate"])
        except (KeyError, TypeError, ValueError):
            continue
        dentro = [k for k in range(n) if de - CINETICA_JUSTA - 1e-6 <= ws[k][1] < ate and k not in fora]
        if not dentro:
            continue
        k0, k1 = dentro[0], dentro[-1] + 1
        for seg in _textos_da_camada(m):
            for a, b in _sequencias_ditas(seg, falas, L, k0, k1):
                if any(k in fora or k in tira for k in range(a, b + 1)) or ate - ws[b][1] < CINETICA_JUSTA:
                    continue                                  # (o texto sai antes de a última palavra dele ser lida)
                sai = set(range(a, b + 1))
                # antes da sequência: o artigo ou a preposição dela saem junto; o que fica da frase tem de se sustentar
                e = a
                while not borda(e) and not ws[e - 1][3] and not S.tem_digito(ws[e - 1][0]) and S.nu(ws[e - 1][0]) in _COLA_NO_NOME:
                    e -= 1
                ini = e
                while not borda(ini):
                    ini -= 1
                if e > ini:
                    colada = e == a and L[a] == 0             # palavra com conteúdo grudada na sequência, sem vírgula
                    nome = colada and ((S.maiuscula(ws[a - 1][0]) and S.maiuscula(ws[a][0]) and a - 1 > ini)
                                       or (a - 2 >= ini and S.nu(ws[a - 2][0]) in _DETERMINANTE and not falas[a - 1][1]))
                    if nome or not sustenta(ini, e):
                        continue                              # «no Smart | SUPER KAL», «uma boa | CARNE FRESCA», «hoje | A CARNE FRESCA»
                # depois dela: o «né» sai junto; o nome que continua («carne fresca DO dia», «Mercado Bom ATACADO») não é partido
                d = b + 1
                while not borda(d) and S.nu(ws[d][0]) in S.LIGA_TRAS:
                    d += 1
                fim = d
                while not borda(fim):
                    fim += 1
                if fim > d:
                    segue = d == b + 1 and L[d] == 0 and (S.nu(ws[d][0]) in _NOME_SEGUE or (S.maiuscula(ws[b][0]) and S.maiuscula(ws[d][0])))
                    if segue or not sustenta(d, fim):
                        continue
                tira |= sai | set(range(e, a)) | set(range(b + 1, d))
    # a resposta gigante da piada ocupa a faixa da legenda: nada dito enquanto ela cresce é escrito por cima («ou ENTÃO pega marido»)
    da_piada = ((edl.get("origem") or {}).get("piada") or {}).get("efeito")
    for x in edl.get("efeitos") or [] if da_piada and voam and not tela_dita(edl) else ():
        if isinstance(x, dict) and x.get("id") == da_piada:
            tira |= {k for k in range(n) if float(x["de"]) - 0.02 <= ws[k][1] < float(x["ate"]) and k not in fora}
    return tira


# 23/12 (noite): O TEXTO GRANDE SÓ CALA O QUE ELE ESCREVE. A palavra na tela e a resposta da piada ocupam o lugar da legenda, e tudo o que era
# dito com elas no ar sumia: «que é o coxão duro» com «CHÃ DE FORA», a resposta com a pergunta ainda na tela. No filme novo
# (`origem.tela_dita`, resolvedor) a legenda perde só as palavras que o texto escreve; o resto da fala é desenhado antes de ele entrar ou
# logo que ele sai. O tempo do texto é acertado antes, em `etapas/texto_tela.acertar_tempos`, para essa espera ser curta.
TEXTO_GRANDE = ("palavra_tela", "palavra_cores")
ESPERA_DO_TEXTO = 0.65      # quanto a palavra dita sob o texto pode atrasar na legenda; mais que isso o texto vale como cartão (`_tira_do_cartao`)
EMENDA_NO_TEXTO = 0.15      # a palavra que começa até isto depois de o texto entrar ainda cabe na página de antes («ou ENTÃO»)
FORA_DO_TEXTO = 0.6         # a palavra do texto dita até isto antes de ele entrar já é dele («no» de «SÓ NO MERCADO»)


def tela_dita(edl: dict) -> bool:
    """O filme nasceu com a régua «o texto grande só cala o que ele escreve»? O filme encaixado antes dela remonta igual."""
    return montagem_de_hoje(edl) and bool((edl.get("origem") or {}).get("tela_dita"))


def texto_e_fala(m: dict) -> bool:
    """O texto grande que escreve a fala (`sob_os_textos`). O de nome e preço (`produto_falado`) e o que tem número continuam valendo como
    cartão: o «R$ 10,99» da tela é o «dez e noventa e nove» da fala, e palavra por palavra ninguém diria que é o mesmo."""
    return (isinstance(m, dict) and m.get("modelo") in TEXTO_GRANDE and not str(m.get("id") or "").startswith(("oferta_", "preco_"))
            and not S.tem_digito((m.get("props") or {}).get("texto") or ""))


def textos_grandes(edl: dict) -> list[tuple[float, float, str]]:
    """[(de, ate, o que está escrito)] dos textos que tomam o lugar da legenda: a palavra na tela e a resposta gigante da piada."""
    out = [(float(m["de"]), float(m["ate"]), str(m["props"].get("texto") or "")) for m in edl.get("motion") or [] if texto_e_fala(m)]
    da_piada = ((edl.get("origem") or {}).get("piada") or {}).get("efeito")
    out += [(float(x["de"]), float(x["ate"]), str(x.get("texto") or "")) for x in edl.get("efeitos") or []
            if isinstance(x, dict) and da_piada and x.get("id") == da_piada]
    return sorted(out)


def trechos_escritos(texto: str, ws: list, L: list, k0: int, k1: int) -> list[tuple[int, int]]:
    """[(primeira, última)] das palavras ditas [k0, k1) que o texto escreve, com a palavra de ligação colada antes e o «né» depois. O melhor
    trecho precisa ter metade das palavras com conteúdo do texto; os outros («pega marido, pega marido») todas. Entre duas palavras do texto
    cabe uma da fala que ele não tem («não é data de validade» / «NÃO É VALIDADE»)."""
    toks = [(p, S.vazia(t)) for t in re.split(r"[\s|·•]+", str(texto)) if t for p in _partes(t)]
    cheias = [p for p, vz in toks if not vz] or [p for p, _ in toks]
    escreve = {p for p, _ in toks}
    if not cheias:
        return []

    def bate(k: int, t: int) -> int:                          # quantas palavras do texto a palavra k escreve a partir da t (0 = nenhuma)
        ps = _partes(ws[k][0])
        return len(ps) if ps and t + len(ps) <= len(cheias) and all(_mesma_coisa(a, b) for a, b in zip(ps, cheias[t:])) else 0
    achados = []
    for i in range(k0, k1):
        for t in range(len(cheias)):
            n = bate(i, t)
            if not n:
                continue
            fim, soma, t2, soltas, j = i, n, t + n, 0, i + 1
            while j < k1 and t2 < len(cheias) and L[j] < 3:
                pulo = next(((u, m) for u in range(t2, len(cheias)) if (m := bate(j, u))), None)
                if pulo:
                    fim, soma, t2, soltas = j, soma + pulo[1], pulo[0] + pulo[1], 0
                elif not S.vazia(ws[j][0]):
                    soltas += 1
                    if soltas > 1:
                        break
                j += 1
            achados.append((soma, i, fim))
            break
    achados.sort(key=lambda x: (-x[0], x[1]))
    out: list[tuple[int, int]] = []
    for soma, i, fim in achados:
        if any(i <= b and fim >= a for a, b in out) or soma < (len(cheias) if out else (len(cheias) + 1) // 2):
            continue
        while i > 0 and L[i] < 2 and ws[i][1] - ws[i - 1][2] < 0.35 and not S.tem_digito(ws[i - 1][0]) and (
                S.nu(ws[i - 1][0]) in _COLA_NO_NOME or (S.vazia(ws[i - 1][0]) and set(_partes(ws[i - 1][0])) <= escreve)):
            i -= 1
        while fim + 1 < len(ws) and L[fim + 1] < 2 and S.nu(ws[fim + 1][0]) in S.LIGA_TRAS:
            fim += 1
        out.append((i, fim))
    return sorted(out)


def sob_os_textos(edl: dict, pal: list, marcas=None) -> tuple[set[int], dict[int, float], list[tuple[float, float]]]:
    """(índices que os textos grandes escrevem, {índice: quando a palavra dita sob eles aparece}, os textos que valem como cartão porque a fala
    sob eles esperaria demais). `pal` em ordem de tempo."""
    ws, tira, novo, cartao = [S._v(w) for w in pal], set(), {}, []
    if not ws:
        return tira, novo, cartao
    L = S.limites(ws, marcas or ())
    for de, ate, texto in textos_grandes(edl):
        k0 = next((k for k, w in enumerate(ws) if w[1] >= de - FORA_DO_TEXTO), len(ws))
        k1 = next((k for k, w in enumerate(ws) if w[1] >= ate - 1e-6), len(ws))
        dele = {k for a, b in trechos_escritos(texto, ws, L, k0, k1) if ws[b][1] >= de - CINETICA_JUSTA for k in range(a, b + 1)}
        tira |= dele
        sob = [k for k in range(k0, k1) if ws[k][1] >= de - 1e-6 and k not in dele]
        emenda = 0
        while sob and ws[sob[0]][1] < de + EMENDA_NO_TEXTO and sob[0] and sob[0] - 1 not in tira and ws[sob[0] - 1][1] < de and L[sob[0]] < 2 \
                and ws[sob[0]][1] - ws[sob[0] - 1][2] < 0.3:
            novo[sob[0]] = max(ws[sob[0] - 1][1] + 0.02, de - 0.2)
            emenda = sob.pop(0)
        c = z = max((k + 1 for k in range(k0, k1) if ws[k][1] < de and k not in dele), default=k0)
        while not emenda and c > k0 and S.vazia(ws[c - 1][0]) and c - 1 not in tira:      # o que nasce colado no texto e não diz nada («é» | O TEMPERO)
            c -= 1
            if L[c] >= 2:
                tira.update(range(c, z))
                break
        while not emenda and z > k0 and z - 1 not in tira and S.vazia(ws[z - 1][0]) and S.nu(ws[z - 1][0]) in S.LIGA_FRENTE and L[z - 1] < 2:
            z -= 1                                            # a ligação que só existia por causa da palavra que o texto escreve
            tira.add(z)
        seguinte = any(x[0] <= ate + 0.05 < x[1] for x in textos_grandes(edl) if x[0] > de)      # outro texto entra na hora: não há onde escrever
        if sob and (seguinte or any(ate - ws[k][1] > ESPERA_DO_TEXTO and not S.vazia(ws[k][0]) for k in sob)):
            cartao.append((de, ate))
            continue
        novo.update({k: round(ate + 0.05 + 0.001 * n, 3) for n, k in enumerate(sob)})
    return tira, {k: t for k, t in novo.items() if k not in tira}, cartao


def adiar_sob_texto(edl: dict, pal: list, novo: dict[float, float]) -> list:
    """`pal` com as palavras de `novo` ({começo: quando aparece}) no tempo em que a legenda as desenha. A palavra seguinte, dita na hora em que o
    texto sai, espera as adiadas: o kit desenha em ordem de tempo, e a frase saía de trás para a frente (a última palavra em cima)."""
    if not novo:
        return pal
    out, ult = {}, None
    for k in sorted(range(len(pal)), key=lambda k: float(pal[k][0])):
        w = pal[k]
        t = novo.get(round(float(w[0]), 3))
        if t is None and ult is not None and float(w[0]) < ult:
            t = round(ult + 0.001, 3)
        out[k] = w if t is None else [t, max(float(w[1]), t + 0.05), *w[2:]]
        ult = max(ult or t, t) if t is not None else ult
    return [out[k] for k in range(len(pal))]


def fora_da_tela(edl: dict, pal: list, cartoes: list, marcas=None, nova: bool = True, adiadas: dict | None = None) -> tuple[list, list[float]]:
    """(as palavras que a legenda desenha, a vez do texto de tela): fora do cartão (`fora_do_cartao`) e, na régua de hoje, sem as
    que um texto de tela já escreve (`ditas_na_tela`); a vez = o começo de cada palavra que saiu por isso (`da_a_vez`). O mesmo
    para os quatro modelos (padrão, adesivo, cinética, cinema). Falhou: vale só o cartão. `adiadas`: quem recebe os tempos novos da fala dita
    sob o texto grande para aplicar depois (`adiar_sob_texto`); sem ele, já voltam aplicados."""
    escritas, tempos = set(), {}
    if nova and tela_dita(edl):
        try:
            escritas, atraso, velhos = sob_os_textos(edl, pal, marcas)
            dos_textos = {(a, b) for a, b, _ in textos_grandes(edl)}
            cartoes = sorted([c for c in cartoes if tuple(c) not in dos_textos] + velhos)
            tempos = {round(float(pal[k][0]), 3): t for k, t in atraso.items()}
        except Exception:  # noqa: BLE001 - nada novo derruba a montagem: o texto grande volta a valer como cartão
            escritas, tempos = set(), {}
    tira = _tira_do_cartao(pal, cartoes, marcas, sobras=nova) | escritas
    try:
        ditas = (ditas_na_tela(edl, pal, marcas, tira) - tira) if nova else set()
    except Exception:  # noqa: BLE001 - nada novo derruba a montagem: a legenda sai como antes
        ditas = set()
    fora = tira | ditas
    fica = [w for k, w in enumerate(pal) if k not in fora] if fora else pal
    if adiadas is not None:
        adiadas.update(tempos)
    else:
        fica = adiar_sob_texto(edl, fica, tempos)
    return fica, sorted(float(pal[k][0]) for k in ditas)


def tempos_ditos_na_tela(edl: dict) -> set[float]:
    """Os começos (3 casas) das palavras de `legendas.palavras` que a legenda NÃO desenha porque um texto de tela as escreve
    (`ditas_na_tela`), com as mesmas palavras e os mesmos cartões do filme. É para quem confere o filme: o olho não pode
    esperar na legenda a palavra que só o rótulo mostra (`qa/olho_ia._frases_legenda`). Régua de antes ou qualquer falha: vazio."""
    try:
        pal = sorted((edl.get("legendas") or {}).get("palavras") or [], key=lambda w: w[0])
        if not pal or regua_de_antes(edl):
            return set()
        marcas = marcas_de_sentido(edl)
        pal = sem_hesitacao(sem_contagem_do_filme(edl, pal, marcas), marcas)
        pal = sem_destaque_de_oferta(edl, sem_gaguejo(pal) if letra(edl) else pal)
        cartoes = cartoes_da_legenda(edl)
        tira = _tira_do_cartao(pal, cartoes, marcas)
        if tela_dita(edl):
            escritas = sob_os_textos(edl, pal, marcas)[0]
            return {round(float(pal[k][0]), 3) for k in escritas | (ditas_na_tela(edl, pal, marcas, tira | escritas) - tira)}
        return {round(float(pal[k][0]), 3) for k in ditas_na_tela(edl, pal, marcas, tira) - tira}
    except Exception:  # noqa: BLE001 - a conferência segue com o que já sabia
        return set()


def _palavras_e_cartoes(edl: dict) -> tuple[list, list, list]:
    """(as palavras da legenda depois das limpezas de texto, os cartões que a cobrem, as marcas de sentido), como o desenho as recebe."""
    pal = sorted((edl.get("legendas") or {}).get("palavras") or [], key=lambda w: w[0])
    marcas = marcas_de_sentido(edl) if pal else []
    if pal:
        pal = sem_destaque_de_oferta(edl, sem_gaguejo(sem_hesitacao(sem_contagem_do_filme(edl, pal, marcas), marcas)))
    return pal, sorted((float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") in COBRE_LEGENDA), marcas


def palavras_desenhadas(edl: dict) -> list:
    """As palavras que a legenda do filme novo (`tela_dita`) desenha, no tempo em que aparecem: sem as que um texto de tela escreve ou esconde, e a
    dita sob o texto grande na hora em que ele sai. É o que a conferência pode esperar ver na faixa da legenda (`qa/olho_ia._frases_legenda`)."""
    pal, cartoes, marcas = _palavras_e_cartoes(edl)
    return sorted(fora_da_tela(edl, pal, cartoes, marcas)[0], key=lambda w: float(w[0])) if pal else []


def fala_sem_letra(edl: dict) -> list[tuple[float, float, str]]:
    """[(de, ate, o que é dito)] dos trechos de fala do filme novo com duas palavras de conteúdo ou mais que nem a legenda nem outro texto escreve:
    quem vê sem som perde a frase. É aviso, com o tempo, para quem confere o filme."""
    if not tela_dita(edl):
        return []
    from motor.etapas.texto_tela import ditas_com_numero
    pal, cartoes, marcas = _palavras_e_cartoes(edl)
    escrita = {round(float(w[0]), 3) for w in fora_da_tela(edl, pal, cartoes, marcas, adiadas={})[0]} | tempos_ditos_na_tela(edl)
    escrita |= ditas_com_numero(edl, pal)
    out, grupo = [], []
    for w in [*pal, None]:
        if w is not None and round(float(w[0]), 3) not in escrita:
            grupo.append(w)
            continue
        if sum(1 for x in grupo if not S.vazia(x[2])) >= 2:
            out.append((float(grupo[0][0]), float(grupo[-1][1]), " ".join(str(x[2]) for x in grupo)))
        grupo = []
    return out


def cartoes_da_legenda(edl: dict) -> list[tuple[float, float]]:
    """[(de, ate)] das camadas que calam a legenda inteira enquanto estão no ar. No filme novo a palavra na tela não entra: ela cala só o que
    escreve (`sob_os_textos`)."""
    novo = tela_dita(edl)
    return sorted((float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") in COBRE_LEGENDA
                  and not (novo and texto_e_fala(m)))


def da_a_vez(g: list, de: float, ate: float, vez: list) -> float:
    """O fim da página `g` quando a palavra seguinte da fala é escrita por um texto de tela: a página dá a vez a ele na hora em
    que a palavra é dita (como no filme aprovado: «COMO POR EXEMPLO» sai quando «ALCATRA» entra), mas a última palavra dela fica
    pelo menos 0,25 s na tela. Sem isso a página ficava os 0,6 s de sobra por cima da palavra que o rótulo já mostra (açougue
    v18: «que tá procurando algumas» ainda no ar, 0,2 s dentro do plano fechado seguinte, com «CARNES SELECIONADAS» na tela)."""
    t = next((v for v in vez if v > g[-1][0]), None)
    if t is None:
        return ate
    fim = min(ate, max(t - 0.04, g[-1][1] + CINETICA_JUSTA))  # 0,04 s antes da palavra, como a página que dá lugar à seguinte
    return fim if fim > de else ate


def cortes_para_outra(edl: dict) -> list[tuple[float, str]]:
    """[(t, gravação de depois)] dos cortes de imagem para OUTRA gravação do projeto (outra pessoa, outro lugar). Corte para imagem
    de apoio não entra: a fala segue por cima dela e a legenda é dessa fala."""
    fontes = edl.get("fontes") or {}
    try:
        pl = sorted((x for x in edl.get("planos") or [] if isinstance(x, dict) and "t0" in x), key=lambda x: float(x["t0"]))
        return [(float(b["t0"]), str(b.get("fonte"))) for a, b in zip(pl, pl[1:])
                if b.get("fonte") != a.get("fonte") and b.get("origem") != "apoio" and (fontes.get(b.get("fonte")) or {}).get("origem") != "apoio"]
    except (TypeError, ValueError):
        return []


def fim_no_corte(edl: dict, cortes: list, ult, ate: float) -> float:
    """22/12 (açougue v10: «marido» ficou 0,1 s no ar em cima do plano de outra pessoa): a página não fica no ar depois do corte
    para outra gravação que não é a de quem falou. Ela sai no corte, ou quando a última palavra acaba de ser dita se ela passa do
    corte. `ult`: a última palavra da página. Sem peça de voz para a palavra, nada muda."""
    if not cortes:
        return ate
    meio = (float(ult[0]) + float(ult[1])) / 2
    fonte = next((v.get("fonte") for v in edl.get("voz") or []
                  if isinstance(v, dict) and "t0" in v and float(v["t0"]) - 0.05 <= meio <= float(v["t1"]) + 0.05), None)
    if fonte is None:
        return ate
    for c, depois in cortes:
        if float(ult[0]) < c < ate - 1e-6 and depois != fonte:
            return min(ate, max(c, float(ult[1]) + 0.02))
    return ate


# A letra comum da legenda tem piso de leitura no celular. Medido em 22/12 no quadro 1080x1920: o filme reprovado (cinética, Inter
# Black minúscula a 72 px) tinha 37 px de corpo de letra e 52 px no número; o aprovado do açougue (caixa alta) tem 61 px. Com 92 px
# a minúscula fica com 47 px e o número e a maiúscula com 66 px; em caixa alta, 84 px dão os 61 px do aprovado.
CINETICA_PISO_TAMANHO = 92
CINETICA_PISO_ALTA = 84
FLUXO_PISO_TAMANHO = 84           # legenda padrão e adesivo (caixa alta); o kit já encolhe a página que não cabe


def piso_leitura_cinetica(props: dict, W: int = 1080, H: int | None = None, teto: float | None = None, encolhe: bool = False) -> dict:
    """NO LUGAR: `tamanho` da letra comum da cinética nunca abaixo do piso, até onde a página cabe:
      - na LARGURA: a unidade mais larga da página tem de caber na largura útil;
      - na ALTURA (segunda volta; `H`): o bloco da página tem de caber na faixa em que o kit a desenha (zona segura, menos o chip
        ou o título no ar: `topo`/`base`). No 1:1 e no 16:9 a faixa tem 315 px e a página de 5 palavras a 92 px tinha 346: o kit
        recortava o alto do texto. No 9:16 isto também é o que acomoda a página que divide a tela com o título do gancho.
    Se não cabe no piso, vale o maior tamanho que cabe, nunca menor que o do estilo: com `encolhe` (o olhar de hoje) a letra desce
    também abaixo dele, o que a palavra mais comprida pedir («no estabelecimento» na Syne a 58 px começava em x = 7, fora da zona
    segura); filme aprovado antes sai igual. `teto`: o tamanho que o passo do rosto mandou para o plano
    (`legendas.aperto_trechos`), abaixo do piso."""
    try:
        atual = float(props.get("tamanho") or 72)
    except (TypeError, ValueError):
        atual = 72.0
    piso = CINETICA_PISO_ALTA if props.get("fonte") and props.get("caixa") == "alta" else CINETICA_PISO_TAMANHO
    if teto:
        piso = min(piso, max(atual, float(teto)))
    from motor.etapas.montagem import texto_caixas as TC
    try:
        larg = min(W * float(props.get("largura") or 0.78), (W - TC.ZONA["direita"] - 14) - (TC.ZONA["esquerda"] + 14))
        maior = TC.largura_maior_cinetica(props)
        cabe = int(larg / maior * 100) if maior > 0 else max(piso, atual)
    except Exception:  # noqa: BLE001 - sem a medida da fonte o piso vale inteiro
        cabe = max(piso, atual)
    if encolhe and cabe < atual:
        props["tamanho"] = max(1, cabe)
        return props
    if atual >= piso:
        return props
    alvo = int(max(atual, min(piso, cabe)))
    if H and alvo > atual:
        def na_faixa(t: int) -> bool:
            return all(pg["base"] - pg["topo"] <= pg["baseZ"] - pg["topoZ"] + 0.5 for pg in TC.layout_cinetica({**props, "tamanho": t}, W, H))
        try:
            while alvo > atual and not na_faixa(alvo):
                alvo = max(int(atual), alvo - 2)
        except Exception:  # noqa: BLE001 - sem a medida da fonte fica o que a largura deu
            pass
    props["tamanho"] = int(alvo) if alvo > atual else (int(atual) if float(atual).is_integer() else atual)
    return props


def aperto_do_trecho(lg: dict, de: float, ate: float) -> tuple[int, float, bool]:
    """(palavras por página, tamanho, sem palavra grande) que o passo do rosto mandou para a página que passa mais da metade do
    tempo num trecho de `legendas.aperto_trechos` [[t0, t1, por, tamanho, sem palavra grande]]; (0, 0, False) = nada (a página do
    estilo, a letra no piso, a palavra grande). Daqui a camada lê o tamanho e a palavra grande; as palavras por página entram na
    quebra do filme (`camadas_legenda_cinetica`: a página que começa no trecho). O 5º campo é opcional (conserto da junção)."""
    for x in lg.get("aperto_trechos") or []:
        try:
            t0, t1, por, tam = float(x[0]), float(x[1]), int(x[2]), float(x[3])
            sem = len(x) > 4 and bool(x[4])
        except (TypeError, ValueError, IndexError):
            continue
        if min(ate, t1) - max(de, t0) >= 0.5 * max(1e-6, ate - de):
            return por, tam, sem
    return 0, 0.0, False


def piso_leitura_fluxo(props: dict) -> dict:
    try:
        props["tamanho"] = max(FLUXO_PISO_TAMANHO, int(float(props.get("tamanho") or 0)))
    except (TypeError, ValueError):
        props["tamanho"] = FLUXO_PISO_TAMANHO
    return props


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


# 16/12 (onda 8, «os 40 estilos de legenda entram no filme»): `legendas.acervo` = {id, modelo, props} é um estilo do acervo
# (biblioteca/legendas) escolhido pela direção. Os props de ESTILO (tamanho, palavras por página, largura, cor e tamanho da
# chave...) entram por cima dos da casa; o que o overlay mede por página fica com ele: as palavras, a altura (`y`, `y_trechos`,
# que rostos.py tira de cima do rosto), `base`/`topo` (chip e título no ar), a saída e a cor medida no fundo. Estilo de outro
# modelo que não o da legenda do filme é ignorado. EDL sem o campo: {} e a legenda sai exatamente como antes.
ESTILO_FORA = ("palavras", "paginas", "texto", "frases", "ritmo", "inicio", "y", "base", "topo", "saida", "destaqueTrechos")


# 19/12 (prova 11, diretor de produção: "letra fina, caixa alta espaçada, pequena, branca sobre a camisa branca"; o acervo
# «cinema-gelo-tech» pedia 42 px, peso 400 e 0,2em). O padrão da casa é peso forte e corpo que lê no celular: a linha comum da
# legenda_cinema nunca fica abaixo de 60 px nem de peso 700, o espaçamento não passa de 0,05em e o véu escuro fica ligado.
CINEMA_PISO_TAMANHO = 60
CINEMA_PISO_PESO = 700
CINEMA_TETO_ESPACO_EM = 0.05


def piso_leitura_cinema(props: dict) -> dict:
    try:
        props["tamanho"] = max(CINEMA_PISO_TAMANHO, int(float(props.get("tamanho") or 0)))
    except (TypeError, ValueError):
        props["tamanho"] = CINEMA_PISO_TAMANHO
    try:
        props["peso"] = max(CINEMA_PISO_PESO, int(float(props.get("peso") or 0)))
    except (TypeError, ValueError):
        props["peso"] = CINEMA_PISO_PESO
    esp = str(props.get("espaco") or "")
    try:
        em = float(esp[:-2]) if esp.endswith("em") else None
    except ValueError:
        em = None
    if em is None or em > CINEMA_TETO_ESPACO_EM:
        props["espaco"] = f"{CINEMA_TETO_ESPACO_EM}em"
    props["veu"] = True
    return props


def estilo_do_acervo(edl: dict, modelo: str) -> dict:
    ac = (edl.get("legendas") or {}).get("acervo")
    if not isinstance(ac, dict) or not isinstance(ac.get("props"), dict):
        return {}
    if ac.get("modelo") and ac["modelo"] != modelo:
        return {}
    return {k: v for k, v in ac["props"].items() if k not in ESTILO_FORA}


def _por_pagina(est: dict, padrao: int) -> int:
    try:
        return max(1, min(8, int(est.get("porPagina") or padrao)))
    except (TypeError, ValueError):
        return padrao


def chips_na_faixa(edl: dict) -> list[tuple[float, float]]:
    """[(de, ate)] das tarjas de nome que dividem a faixa de baixo com a legenda. 23/12: a que o encaixe pôs no alto
    (`rostos.subir_chips`) não empurra mais a legenda; no filme de antes, toda tarja conta, como contava."""
    H, antes = int((edl.get("formato") or {}).get("h", 1920)), olhar_de_antes(edl)
    return [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if m.get("modelo") == "chip"
            and (antes or (m.get("props") or {}).get("y") is None or float(m["props"]["y"]) > H * 0.45)]


def _solta_adiante(paginas: list[list], por: int) -> None:
    """NO LUGAR, 23/12: a palavra de ligação dita logo depois da palavra grande abre a página seguinte, se a fala emenda e ela tem lugar.
    Feito aqui, uma vez: o kit e o espelho (`texto_caixas`) desenham a página como ela chega."""
    for g, prox in zip(paginas, paginas[1:]):
        if len(g) > 1 and _chave(g[-2]) and not _chave(g[-1]) and S.solta(g[-1][2]) and len(prox) < por and prox[0][0] - g[-1][1] <= CINETICA_PAUSA:
            prox.insert(0, g.pop())


def _solta_na_chave(palavras: list[dict]) -> None:
    """NO LUGAR, 23/12: o artigo ou a preposição que ficaria sozinho na linha de cima da palavra grande («DE» / «CHURRASCO») entra nela. E o
    que ficaria sozinho embaixo, no fim da página («PESSOA» / «QUE»), quando não foi para a página seguinte (`_solta_adiante`)."""
    if len(palavras) > 1 and palavras[-2].get("chave") and not palavras[-1].get("chave") and S.solta(palavras[-1]["p"]):
        a, b = palavras[-2:]
        palavras[-2:] = [{**a, "p": f"{'~' if '~' in a['p'] + b['p'] else ''}{a['p'].lstrip('~')} {b['p'].lstrip('~')}", "f": b["f"]}]
    if len(palavras) > 1 and palavras[1].get("chave") and not palavras[0].get("chave") and S.solta(palavras[0]["p"]):
        a, b = palavras[:2]
        palavras[:2] = [{**b, "p": f"{'~' if '~' in a['p'] + b['p'] else ''}{a['p'].lstrip('~')} {b['p'].lstrip('~')}",
                         "i": b["i"] if b["i"] - a["i"] <= CINETICA_COLA else a["i"]}]


def _paginas_da_letra(edl: dict, pal: list, est: dict, por: int, marcas, por_de, entra_cartao: list, de_tras, W: int, H: int) -> list[list]:
    """As páginas da letra do filme (`sentido.paginas_de_fala`): viram quando um cartão entra e quando a fala troca de pessoa, e contam as linhas
    com a mesma medida que vai à tela."""
    from motor.etapas.montagem import texto_caixas as TC

    def linhas_de(a: int, b: int) -> int:
        ws = [{"p": _texto_cinetico(str(w[2]).strip()), "i": w[0], "f": w[1]} for w in pal[a:b]]
        try:
            return len({round(w[1]) for pg in TC.layout_cinetica({**est, "palavras": ws, "inteira": True, "semSolta": 2 if tela_dita(edl) else True}, W, H) for w in pg["rects"]})
        except Exception:  # noqa: BLE001 - sem a medida da fonte, valem só as palavras
            return 1
    quebras = {k for k in range(1, len(pal)) if any(pal[k - 1][0] < a <= pal[k][0] for a in entra_cartao) or de_tras(pal[k]) != de_tras(pal[k - 1])}
    return S.paginas_de_fala(pal, marcas, por=por, por_de=por_de, juntas=nomes_inteiros(edl, pal), quebras=quebras, linhas_de=linhas_de)


def camadas_legenda_cinetica(edl: dict, pal: list) -> list[dict]:
    lg = edl.get("legendas") or {}
    est = estilo_do_acervo(edl, "legenda_cinetica")
    por = _por_pagina(est, CINETICA_POR_PAGINA)
    dur = float(edl["duracao"])
    ficha = (edl.get("origem") or {}).get("piada") or {}       # 23/12: enquanto a letra gigante da piada está no ar, a legenda espera
    cartoes = sorted([*((float(m["de"]), float(m["ate"])) for m in edl.get("motion", []) if m.get("modelo") in COBRE_LEGENDA),
                      *((float(e["de"]), float(e["ate"])) for e in edl.get("efeitos") or [] if ficha.get("efeito") and e.get("id") == ficha["efeito"])])
    nova = not regua_de_antes(edl)                            # 22/12: filme antigo sai igual (a quebra, a letra e a altura de antes)
    marcas, cortes = (marcas_de_sentido(edl), cortes_para_outra(edl)) if nova else ([], [])   # página pelo sentido e que sai no corte
    # sob o cartão opaco (ou o fecho) a legenda não é desenhada; a palavra que começa a menos de 0,25 s dele também não
    # (ficaria 0 a poucos quadros e a chave perderia o soco); a página que começa antes dele sai quando ele entra. 22/12: a
    # sobra da frase que o cartão partiu também não («um litro», «do horti»)
    inteira = pal
    adiadas: dict = {}
    pal, vez = fora_da_tela(edl, pal, cartoes, marcas, nova, adiadas)  # 22/12: nem a palavra que o rótulo no ar já escreve
    if nova and letra(edl):                                    # 23/12: «filé | mignon»: o fim do nome que o texto grande cobriu não abre página sozinho
        fica, nomes = {round(float(w[0]), 3) for w in pal}, nomes_inteiros(edl, inteira)
        orfa = set()
        for k in sorted(nomes):
            if round(float(inteira[k - 1][0]), 3) not in fica or k - 1 in orfa:
                orfa.add(k)
        pal = [w for w in pal if round(float(w[0]), 3) not in {round(float(inteira[k][0]), 3) for k in orfa}]
    pal = adiar_sob_texto(edl, pal, adiadas)                  # 23/12: a fala dita sob o texto grande aparece quando ele sai
    chips = chips_na_faixa(edl)
    ganchos_m = [m for m in edl.get("motion", []) if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")]
    ganchos = [(float(m["de"]), float(m["ate"])) for m in ganchos_m]
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    # a página vira quando um cartão entra e quando o título do gancho sai (a de depois volta à altura normal)
    entra_cartao, sai_titulo = [a for a, _ in cartoes], [b for _, b in ganchos]
    # 22/12 (segunda volta): no plano em que a página no tamanho de leitura não acha lugar fora do rosto, o passo do rosto manda
    # menos palavras por página (bloco mais baixo). A página que COMEÇA no trecho leva as palavras dele; a quebra é a do filme
    # inteiro, com a leitura mínima por cima (cortar página a página deixava «você» sozinho, 0,2 s no ar)
    apertos = []
    for x in lg.get("aperto_trechos") or []:
        try:
            if int(x[2]) > 0:
                apertos.append((float(x[0]), float(x[1]), int(x[2])))
        except (TypeError, ValueError, IndexError):
            continue
    # (conserto da junção) a página que nasce a menos de 0,25 s do fim do trecho já é do plano seguinte: a fala adianta o corte, e
    # o aperto de um plano partia a primeira página do outro («Por | 10 reais»: o «por» sozinho nem era desenhado)
    por_de = (lambda t: next((n for a, b, n in apertos if a - 0.05 <= t < b - CINETICA_JUSTA), 0)) if apertos and nova else None

    def vira(g: list, k: int) -> bool:
        """A página `g` vira antes da palavra k? Sempre quando um cartão entra. Quando o título do gancho sai, só se os dois
        lados ficam com 2 palavras e o tempo de leitura (22/12: «preços» ficava sozinho 0,42 s depois de o título sair; a página
        que não vira segue com a faixa do título até acabar)."""
        if any(g[k - 1][0] < a <= g[k][0] for a in entra_cartao):
            return True
        if not any(g[k - 1][0] < b <= g[k][0] for b in sai_titulo):
            return False
        if not nova:
            return True
        ini = max((j for j in range(1, k) if any(g[j - 1][0] < a <= g[j][0] for a in entra_cartao + sai_titulo)), default=0)
        return (k - ini >= 2 and len(g) - k >= 2 and g[k][0] - g[ini][0] >= S.LEITURA_MIN - 1e-6
                and g[-1][1] + S.LEITURA_SOBRA - g[k][0] >= S.LEITURA_MIN - 1e-6)

    le = letra(edl) if nova else None
    vozes = [(float(v[0]), float(v[1])) for v in lg.get("vozes") or []] if le and est.get("corVoz2") else []
    de_tras = lambda w: any(a - 0.02 <= float(w[0]) < b for a, b in vozes)       # noqa: E731
    paginas = _paginas_da_letra(edl, pal, est, por, marcas, por_de, entra_cartao, de_tras, W, H) if le else []
    for g in () if le else paginas_cineticas(pal, por, marcas=marcas, por_de=por_de) if nova else _paginas_contadas(pal, por):
        atual = [g[0]]
        for k in range(1, len(g)):
            if vira(g, k):
                paginas.append(atual)
                atual = []
            atual.append(g[k])
        paginas.append(atual)
    # página só de palavras vazias ("e" que sobrou quando a chave seguinte caiu sob o cartão) não é desenhada: seria texto solto
    paginas = [g for g in paginas if not all((S.vazia if nova else _curta_antes)(w[2]) for w in g)]
    camadas, antes, antigo_olhar = [], 0.0, olhar_de_antes(edl)
    if nova and not antigo_olhar and not le:
        _solta_adiante(paginas, por)
    grandes = textos_grandes(edl) if tela_dita(edl) else []
    nasce = (lambda g: abre_a_pagina(g)[0]) if le else (lambda g: nasce_pagina(g, not nova))      # noqa: E731
    for n, g in enumerate(paginas):
        de = max(0.0, nasce(g) - 0.05, antes)                 # nunca duas páginas no ar ao mesmo tempo
        de = next((b for a, b, _ in grandes if a < de < b <= de + 0.1), de)      # nem a página e o texto grande que está saindo
        lim = nasce(paginas[n + 1]) if n + 1 < len(paginas) else dur
        ate = min(g[-1][1] + CINETICA_SOBRA, lim - 0.04)
        ate = max(ate, min(g[-1][1] + 0.02, lim))           # a última palavra fica inteira até acabar de ser dita
        ate = min([ate, dur] + [a for a, _ in cartoes if a > de])   # o cartão opaco entra por cima: a página sai
        ate = fim_no_corte(edl, cortes, g[-1], ate)         # 22/12: nem fica em cima do plano de outra pessoa
        ate = da_a_vez(g, de, ate, vez)                     # 22/12: nem por cima da palavra que o rótulo escreve
        antes = ate
        # a palavra-chave gigante não pousa em cima do chip nem do título do gancho; com os dois no ar (raro, poucos
        # quadros), vale o que fica mais tempo junto da página
        junto = lambda xs: sum(max(0.0, min(ate, b) - max(de, a)) for a, b in xs)   # noqa: E731
        com_chip, com_gancho = junto(chips), junto(ganchos)
        if nova and 0 < com_gancho <= CINETICA_JUSTA:
            # (conserto da junção) a página que nasce quando o título do gancho já está saindo (até 0,25 s juntos) espera ele sair e
            # é desenhada na altura normal: presa à faixa do título ela ficava 1 s acima dele, em cima do rosto, com o título já fora
            sai = max(b for a, b in ganchos if a < ate and b > de)
            if ate - sai >= S.LEITURA_MIN:
                de, com_gancho = sai, 0.0
        so_gancho = com_gancho > 0 and not (com_chip > 0 and com_chip >= com_gancho)
        ap = aperto_do_trecho(lg, de, ate) if nova else (0, 0.0, False)
        # 22/12 (conserto da junção): com o título do gancho no ar a página não leva palavra grande (o «60» gigante empilhava no
        # título: quatro linhas de dois estilos), nem no plano em que o passo do rosto mandou tirá-la para a página caber
        sem_grande = nova and (so_gancho or ap[2])
        hoje = nova and not antigo_olhar
        vende = palavras_que_vendem(edl, g) if hoje else []
        grande = None if sem_grande else chave_da_pagina(edl, g, vende) if hoje else None
        if le:                                                # 23/12: um tamanho só; a palavra que ia ser gigante leva a cor
            vende, grande = vende or ([grande] if grande is not None else []), None
        palavras = [{"p": _texto_cinetico(str(w[2]).strip()), "i": round(w[0], 3), "f": round(w[1], 3),
                     **({"chave": True} if (k == grande if hoje else _chave(w) and not sem_grande) else {})} for k, w in enumerate(g)]
        if le:
            t, juntas = abre_a_pagina(g)
            for k, (w, x) in enumerate(zip(palavras, g)):
                w["i"] = t if k < juntas else w["i"]
                w["f"] = max(w["f"], round(w["i"] + 0.05, 3))
                if de_tras(x):
                    w["voz"] = 2
        props = {"palavras": palavras, "y": _y_trecho(lg, de, ate, lg.get("y", 0.62)), "porPagina": por, **({"inteira": True} if le else {})}
        if lg.get("corChave"):                      # palavra-chave âmbar: filme em ambiente vermelho (camisa/parede), 02/12
            props["corChave"] = lg["corChave"]
        if lg.get("letras"):                                  # chave letra por letra (direção `letras`, kit legenda_cinetica.js)
            props["letras"] = True
        if est:                                               # 16/12 (onda 8): estilo do acervo por cima (tamanho, cor da chave...)
            props.update({k: v for k, v in est.items() if k != "porPagina"})
        if hoje:
            props["corChave"] = cor_que_vende(edl, est)
            if grande is None and (le or not so_gancho):
                for k in vende:                               # 23/12: a palavra que vende, na cor, no mesmo tamanho
                    palavras[k]["cor"] = True
            if tela_dita(edl) and est.get("caixa") == "alta":  # «COXÃO | DURO»: a maiúscula que a caixa alta esconde diz à quebra de linha que é um nome só
                for k in nomes_inteiros(edl, g):
                    for x in (k - 1, k):
                        palavras[x]["p"] = palavras[x]["p"][:1].upper() + palavras[x]["p"][1:]
            _solta_na_chave(palavras)
            props["semSolta"] = 2 if tela_dita(edl) else True                          # 23/12: nenhuma linha com artigo ou preposição sozinho (S.linhas)
        if hoje and not props.get("caixa"):
            # 23/12 (açougue v18 contra o filme aprovado): linha reta e caixa alta. A produção reprovou a legenda «minúscula» e, a
            # 92 px, o degrau da segunda palavra lia como desalinho. O estilo que traz a própria `caixa` continua mandando
            props["reta"] = True
        if com_chip > 0 and com_chip >= com_gancho:
            props["base"] = CINETICA_BASE_CHIP
        elif com_gancho > 0:
            lado, lim = limite_gancho(_gancho_mais_junto(ganchos_m, de, ate), W, H)
            props[lado] = lim
            if not sem_grande:
                # (filme antigo) com o título no ar a chave encolhe para caber; estilo do acervo com chave ainda menor fica com a dele
                props["tamanhoChave"] = (min(CINETICA_CHAVE_GANCHO, props["tamanhoChave"]) if isinstance(props.get("tamanhoChave"), (int, float))
                                         else CINETICA_CHAVE_GANCHO)
        # 22/12: a letra comum lê no celular (72 px era pequena), em todas as páginas do filme, até onde a página cabe na faixa dela
        # (com o título do gancho no ar a faixa é menor e o piso cede só o que precisa) e onde o passo do rosto achou lugar para
        # ela (`legendas.aperto_trechos`: a letra menor é a última saída dele). (conserto da junção) A página de 1 ou 2 palavras
        # cabe sempre e fica no piso («preços» sozinho saía pequeno sem tocar em nada)
        if nova:
            piso_leitura_cinetica(props, W, H, teto=(ap[1] or None) if len(g) > 2 else None, encolhe=not antigo_olhar)
        camadas.append({"id": f"leg{n + 1}", "modelo": "legenda_cinetica", "de": round(de, 3), "ate": round(ate, 3), "props": props})
    return camadas


CINEMA_POR_PAGINA = 6      # porPagina do legenda_cinema.js
CINEMA_SOBRA = 0.6         # a página cinema fica no ar até 0,6 s depois da última palavra (ou até a próxima nascer)
CINEMA_CORTE = 0.25        # CORTE do kit: a próxima nasce até 0,25 s depois -> troca por corte, sem fade de saída
CINEMA_BASE_CHIP = 0.66    # chip de nome no ar (topo da placa ~1300 px): o bloco termina acima
CINEMA_BASE_SERIE = 0.69   # chip de série no ar (topo da placa ~1365 px): o bloco termina acima


def _paginas_cinema_antes(pal: list, por_pagina: int) -> list[list]:
    """A paginação da legenda cinema de antes de 22/12, para o filme já montado sair igual (`regua_de_antes`): 7 EDLs reais
    mudavam de 2 a 6 páginas ao remontar, entre eles um filme aprovado."""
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
            if (len(pags[j]) > 1 and len(pags[j + 1]) < por_pagina and _curta_antes(ult[2])
                    and not re.search(r"[.,;:!?]$", str(ult[2]).strip()) and not _chave(ult)):
                pags[j + 1].insert(0, pags[j].pop())
        out += pags
    return out


def paginas_cinema(pal: list, por_pagina: int = CINEMA_POR_PAGINA, marcas=None, nova: bool = True) -> list[list]:
    """Páginas da legenda cinema, a mesma conta do kit (`paginar` em legenda_cinema.js): frase = quebra em pausa > 0,45 s,
    pontuação final ou 2a palavra-chave; frase maior que `por_pagina` vira páginas equilibradas (7 = 4 + 3, nunca 6 + 1);
    a curta do fim de uma página (sem pontuação, não chave) passa para a seguinte se ela tem vaga. 22/12: marca de fim de frase
    (`marcas`) também abre frase."""
    if not nova:
        return _paginas_cinema_antes(pal, por_pagina)
    frases, mole = [], []
    pal = sorted(pal, key=lambda w: w[0])
    M = S.forcas_das_marcas([S._v(w) for w in pal], marcas or ())    # a força da marca antes de cada palavra
    for k, w in enumerate(pal):
        fr = frases[-1] if frases else None
        duro = bool(fr) and (w[0] - fr[-1][1] > CINETICA_PAUSA or bool(re.search(r"[.!?]$", str(fr[-1][2])))
                             or (_chave(w) and any(_chave(x) for x in fr)) or M[k] >= 3)
        if not fr or duro or M[k] == 2:
            frases.append([w])
            mole.append(bool(fr) and not duro)
        else:
            fr.append(w)
    # 22/12 (segunda volta): a frase de uma ou duas palavras entre dois pontos («Vinho.») piscava 0,4 s: junta na vizinha quando cabe
    frases = S.juntar_frases_curtas(frases, mole, por_pagina)
    out = []
    for fr in frases:
        k = -(-len(fr) // por_pagina)
        pags, a = [], 0
        for j in range(k):
            n = len(fr) // k + (1 if j < len(fr) % k else 0)
            pags.append(fr[a:a + n])
            a += n
        # 22/12: a página não termina no que anda junto com a seguinte (`sentido.gruda`, a mesma conta do kit): além da curta, o
        # número fica com a unidade, «R$» com o número e «vamos lá» inteiro; passa quantas forem preciso, enquanto há vaga
        ws, lim = [S._v(w) for w in fr], 0
        for j in range(len(pags) - 1):
            lim += len(pags[j])
            while (len(pags[j]) > 1 and len(pags[j + 1]) < por_pagina and not _chave(fr[lim - 1])
                   and ((_curta(fr[lim - 1][2]) and not re.search(r"[.,;:!?]$", str(fr[lim - 1][2]).strip())) or S.gruda(ws, lim, 0, len(fr)))):
                pags[j + 1].insert(0, pags[j].pop())
                lim -= 1
        out += pags
    return out


def camadas_legenda_cinema(edl: dict, pal: list) -> list[dict]:
    lg = edl.get("legendas") or {}
    est = estilo_do_acervo(edl, "legenda_cinema")
    por = _por_pagina(est, CINEMA_POR_PAGINA)
    dur = float(edl["duracao"])
    mot = edl.get("motion", []) or []
    cartoes = sorted((float(m["de"]), float(m["ate"])) for m in mot if m.get("modelo") in COBRE_LEGENDA)
    nova = not regua_de_antes(edl)                            # 22/12: filme antigo sai igual
    marcas, cortes = (marcas_de_sentido(edl), cortes_para_outra(edl)) if nova else ([], [])   # frase nova na marca; a página sai no corte
    pal, vez = fora_da_tela(edl, pal, cartoes, marcas, nova)  # 22/12: nem a sobra da frase que o cartão partiu, nem a palavra do rótulo
    chips = chips_na_faixa(edl)
    series = [(float(m["de"]), float(m["ate"])) for m in mot if m.get("modelo") == "chip_serie"]
    ganchos_m = [m for m in mot if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")]
    ganchos = [(float(m["de"]), float(m["ate"])) for m in ganchos_m]
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    # a página vira quando um cartão entra. Quando o título do gancho sai, NÃO (diferente da cinética): a linha aparece inteira,
    # e virar ali deixava uma página de uma palavra por 0,3 s ("Ruan", sonda de 01/12); a página fica toda abaixo do título
    viradas = [a for a, _ in cartoes]
    paginas = []
    for g in paginas_cinema(pal, por, marcas, nova):
        atual = []
        for w in g:
            if atual and any(atual[-1][0] < a <= w[0] for a in viradas):
                paginas.append(atual)
                atual = []
            atual.append(w)
        paginas.append(atual)
    paginas = [g for g in paginas if not all((S.vazia if nova else _curta_antes)(w[2]) for w in g)]
    if not olhar_de_antes(edl):
        _solta_adiante(paginas, por)
    camadas, antes = [], 0.0
    for n, g in enumerate(paginas):
        de = max(0.0, g[0][0] - 0.05, antes)                 # a página aparece inteira na 1a palavra
        prox = paginas[n + 1][0][0] if n + 1 < len(paginas) else dur   # a seguinte nasce na 1a palavra dela (o kit faz igual)
        ate = min(g[-1][1] + CINEMA_SOBRA, prox)
        ate = max(ate, min(g[-1][1] + 0.02, prox))
        corte_cartao = [a for a, _ in cartoes if a > de]
        ate = min([ate, dur] + corte_cartao)
        ate = fim_no_corte(edl, cortes, g[-1], ate)          # 22/12: nem fica em cima do plano de outra pessoa
        ate = da_a_vez(g, de, ate, vez)                      # 22/12: nem por cima da palavra que o rótulo escreve
        antes = ate
        palavras = [{"p": _texto_cinetico(str(w[2]).strip()), "i": round(w[0], 3), "f": round(w[1], 3), **({"chave": True} if _chave(w) else {})}
                    for w in g]
        if not olhar_de_antes(edl):
            _solta_na_chave(palavras)
        # corte quando a seguinte emenda (ou o cartão/fecho entra por cima); fade curto quando vem silêncio
        emenda = (n + 1 < len(paginas) and prox - ate < CINEMA_CORTE) or any(abs(ate - a) < 1e-6 for a in corte_cartao) or ate >= dur - 1e-6
        props = {"palavras": palavras, "y": _y_trecho(lg, de, ate, lg.get("y", 0.72)), "porPagina": por, "saida": "corte" if emenda else "fade"}
        if est:                                               # 16/12 (onda 8): estilo do acervo por cima
            props.update({k: v for k, v in est.items() if k != "porPagina"})
        if not olhar_de_antes(edl):
            props["semSolta"] = 2 if tela_dita(edl) else True                          # 23/12: ver a cinética
        piso_leitura_cinema(props)                            # 19/12 (prova 11): nunca letra fina, pequena e espaçada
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
    cams = _na_escala(edl, _camadas_legenda(edl))
    tr = trechos_de_destaque(edl)
    if tr:
        for c in cams:
            meu = [x for x in tr if x[0] < float(c["ate"]) and float(c["de"]) < x[1]]
            if meu:
                c.setdefault("props", {})["destaqueTrechos"] = meu
    return cams


# modelo do kit -> (piso de leitura, letra comum e palavra grande que o kit usa sem o tamanho nas props)
_LETRA = {"legenda_cinetica": (CINETICA_PISO_TAMANHO, 72, 330), "legenda_cinema": (CINEMA_PISO_TAMANHO, 42, 163)}


def _na_escala(edl: dict, cams: list[dict]) -> list[dict]:
    """23/12: a legenda maior ou menor que o dono escolheu (`legendas.escala`). Menor nunca passa do piso de leitura; maior cresce até
    onde a página cabe na zona segura. Bloco do HyperFrames não tem tamanho para mexer. Sem o campo, nada muda."""
    try:
        e = min(1.3, max(0.8, float((edl.get("legendas") or {}).get("escala") or 1.0)))
    except (TypeError, ValueError):
        e = 1.0
    if abs(e - 1.0) < 1e-6:
        return cams
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    for c in cams:
        if str(c["modelo"]).startswith(HF_LEGENDA):
            continue
        p = c["props"]
        piso, letra, grande = _LETRA.get(c["modelo"], (FLUXO_PISO_TAMANHO, 94, None))
        if c["modelo"] == "legenda_cinetica" and p.get("fonte") and p.get("caixa") == "alta":
            piso = CINETICA_PISO_ALTA
        base = float(p.get("tamanho") or letra)
        alvo = max(min(piso, base), base * e)
        while alvo > base + 1 and not _cabe_a_letra(c, alvo, W, H):
            alvo -= 3
        p["tamanho"] = int(round(max(alvo, min(piso, base))))
        if grande or p.get("tamanhoChave"):
            p["tamanhoChave"] = int(round(float(p.get("tamanhoChave") or grande) * e))      # o kit encolhe a que não cabe
    return cams


def _cabe_a_letra(cam: dict, tamanho: float, W: int, H: int) -> bool:
    from motor.etapas.montagem import texto_caixas as TC
    props = {**cam["props"], "tamanho": tamanho}
    if cam["modelo"] != "legenda_cinetica":
        return _legenda_na_zona({**cam, "props": props}, W, H)
    try:
        larg = min(W * float(props.get("largura") or 0.78), (W - TC.ZONA["direita"] - 14) - (TC.ZONA["esquerda"] + 14))
        return TC.largura_maior_cinetica(props) * tamanho / 100 <= larg and all(
            pg["base"] - pg["topo"] <= pg["baseZ"] - pg["topoZ"] + 0.5 for pg in TC.layout_cinetica(props, W, H))
    except Exception:  # noqa: BLE001 - sem a medida da fonte, vale o que o dono pediu
        return True


def palavra_do_auge(edl: dict, pal: list) -> list | None:
    """A palavra com ênfase dita no bloco do auge (função de auge; sem ela, o de maior intensidade a partir de 5): uma no filme."""
    from motor.etapas.linguagens import FUNCOES_AUGE
    bl = edl.get("blocos") or []
    alvos = [b for b in bl if str(b.get("funcao") or "").lower() in FUNCOES_AUGE] or [b for b in bl if (b.get("intensidade") or 0) >= 5]
    if not alvos:
        return None
    alvo = max(alvos, key=lambda b: float(b.get("intensidade") or 0))      # «virada» 4 e «climax» 5: o auge é o climax
    return next((w for w in pal if float(alvo["t0"]) - 0.05 <= w[0] < float(alvo["t1"]) and len(w) > 3 and w[3]), None)


def _inicios(paginas: list[list]) -> set[int]:
    """O índice da palavra que abre cada página."""
    out, n = set(), 0
    for g in paginas:
        out.add(n)
        n += len(g)
    return out


# a página que abre a fala só com estas não faz falta («com a» 0,15 s antes de «5 por 2»); «sem», «só», «não», «mais» e «R$» mudam o sentido: ficam
_ABRE_SEM_FALTA = frozenset(("a", "o", "as", "os", "de", "do", "da", "dos", "das", "com", "em", "no", "na", "e", "que"))


@functools.lru_cache(maxsize=20000)
def _linhas_do_fluxo(textos: tuple, modelo: str, props: str, W: int, H: int) -> int:
    """Em quantas linhas a página com estas palavras é escrita na legenda clássica ou na de adesivo."""
    from motor.etapas.montagem import texto_caixas as TC
    ws = [{"p": t, "i": float(k), "f": k + 0.5} for k, t in enumerate(textos)]
    try:
        return len({round((r[1] + r[3]) / 2) for pg in TC.layout_fluxo({**json.loads(props), "palavras": ws, "porPagina": len(ws)}, modelo, W, H) for r in pg["rects"]})
    except Exception:  # noqa: BLE001 - sem a medida da fonte, valem só as palavras
        return 1


def _paginas_pedidas(edl: dict, g: list, marcas, por: int, props: dict, W: int, H: int) -> tuple[list, list[list]]:
    """A fala `g` dividida nas páginas da legenda que o dono pediu: até o máximo de palavras dele, com o nome da casa e o destaque de até três
    palavras inteiros («novo horário», «5 por 2»). -> (as palavras desenhadas, as páginas). A página que abre a fala só com artigo ou preposição e
    ficaria menos de 0,35 s no ar («com a») não é desenhada. `props`: o desenho da legenda, para a página ficar em até duas linhas."""
    modelo = str((edl.get("legendas") or {}).get("modelo") or "legenda")
    chave = lambda w: len(w) > 3 and bool(w[3])               # noqa: E731
    desenho = json.dumps(piso_leitura_fluxo(dict(props)), sort_keys=True, default=str)      # com a letra do tamanho que vai à tela

    def linhas_de(a: int, b: int) -> int:
        n = _linhas_do_fluxo(tuple(f"*{str(w[2]).strip()}*" if chave(w) else str(w[2]).strip() for w in g[a:b]), modelo, desenho, W, H) if b - a > 1 else 1
        return n if n <= 2 else 4                             # três linhas no meio do peito: só se não há outro jeito
    dono = ((edl.get("origem") or {}).get("legenda_do_dono") or {}).get("palavras")
    juntas, k = set(nomes_inteiros(edl, g)), 0
    while k < len(g):
        n = k
        while n < len(g) and chave(g[n]) and (n == k or not (len(g[n]) > 4 and g[n][4])):
            n += 1
        if 2 <= n - k <= 3:
            juntas |= set(range(k + 1, n))
        k = max(n, k + 1)
    pags = S.paginas_de_fala(g, marcas, por=por, juntas=juntas, teto=max(por, int(dono[1])) if dono else por, linhas_de=linhas_de)
    solta = len(pags) > 1 and por > 1 and all(S.nu(w[2]) in _ABRE_SEM_FALTA and not S.tem_digito(w[2]) for w in pags[0]) and pags[1][0][0] - pags[0][0][0] < 0.35
    fica = pags[1:] if solta else pags
    return [w for p in fica for w in p], fica


def _camadas_legenda(edl: dict) -> list[dict]:
    lg = edl.get("legendas") or {}
    pal = sorted(lg.get("palavras") or [], key=lambda w: w[0])
    if not pal or lg.get("oculta"):                           # 23/12: o dono tirou a legenda; as palavras ficam para a conferência
        return []
    nova = not regua_de_antes(edl)                            # 22/12: filme antigo (resolvido e montado antes) sai igual
    marcas = marcas_de_sentido(edl) if nova else []           # 22/12: a pontuação da transcrição e as trocas de gravação da voz
    if nova:
        pal = sem_contagem_do_filme(edl, pal, marcas)         # a contagem de quem filma vira contador ou sai
        pal = sem_hesitacao(pal, marcas)                      # o «é,» de quem procura a palavra não é desenhado
        pal = sem_gaguejo(pal) if letra(edl) else pal         # «aí, aí» é escrito uma vez
        pal = sem_ne(pal) if letra_pedida(edl) else pal
        pal = sem_destaque_de_oferta(edl, pal)                # um estilo só para preço e produto: o do apoio de fala
    if not pal:
        return []
    if str(lg.get("modelo") or "").startswith(HF_LEGENDA):
        # 16/12 (onda 6): estilo de legenda do HyperFrames; bloco sem prova verde cai no modelo do kit que ele indica
        rec = hf_blocos().get(lg["modelo"])
        if rec:
            return camadas_legenda_hf(edl, pal, lg["modelo"], rec)
        return _camadas_legenda({**edl, "legendas": {**lg, "modelo": hf_cai_para(lg["modelo"])}})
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
    todas = pal                                                  # com as que o cartão cobre: é por elas que se sabe o que é sobra
    # 22/12: nem a sobra da frase que o cartão partiu («É», «do horti»), nem a palavra que o rótulo escreve (a página corrida já
    # sai 0,25 s depois da última palavra dela: não precisa de `da_a_vez`)
    pal = fora_da_tela(edl, pal, cartoes, marcas, nova)[0]
    est = estilo_do_acervo(edl, str(lg.get("modelo", "legenda")))      # 16/12 (onda 8): estilo do acervo (legenda e adesivo)
    por = _por_pagina(est, 3)
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    # 22/12 (referência aprovada do açougue): duas vozes, duas cores (`legendas.vozes`: [[t0, t1]] da fala de trás da câmera) e uma
    # cor só para a palavra do auge. Só quando o estilo tem essas cores; a página nunca mistura as duas vozes.
    vozes = [(float(v[0]), float(v[1])) for v in lg.get("vozes") or []] if est.get("corVoz2") else []
    fora = (lambda w: any(a - 0.02 <= w[0] < b for a, b in vozes))
    auge = palavra_do_auge(edl, pal) if est.get("corAuge") else None
    cortes = cortes_para_outra(edl) if nova else []
    M = S.forcas_das_marcas([S._v(w) for w in pal], marcas)      # a força da marca antes de cada palavra
    grupos, mole = [], []
    for k, w in enumerate(pal):
        ant = grupos[-1][-1] if grupos else None
        duro = ant is not None and (w[0] - ant[1] > 0.45 or fora(w) != fora(ant) or bool(re.search(r"[.!?]$", str(ant[2])))
                                    or any(ant[0] < a <= w[0] for a, _ in cartoes) or M[k] >= 3)
        if ant is None or duro or M[k] == 2:
            grupos.append([w])
            mole.append(ant is not None and not duro)
        else:
            grupos[-1].append(w)
    # 22/12 (segunda volta): a frase de uma ou duas palavras entre dois pontos («Vinho.») piscava 0,4 s: junta na vizinha, até 3 linhas
    grupos = S.juntar_frases_curtas(grupos, mole, 3 * por, uma_chave=False)
    if nova:
        # 22/12 (conserto da junção): página só de palavra vazia ou de hesitação («É» 0,21 s na tela) não é desenhada, como na cinética
        # (bateria de 22/12: o «Oi» que é a fala inteira sumia junto) só a SOBRA sai: a página vazia com outra palavra colada nela
        # (dita ou coberta pelo cartão); a fala de uma palavra só, isolada por pausa dos dois lados, é desenhada
        def _sobra(g: list) -> bool:
            if all(S.nu(w[2]) in HESITACAO for w in g):
                return True
            meus = {(w[0], w[1]) for w in g}
            # (revisão: a transcrição sobrepõe palavras vizinhas em até 0,1 s; com vão negativo a sobra voltava)
            return any((x[0], x[1]) not in meus and (-0.1 <= g[0][0] - x[1] <= 0.45 or -0.1 <= x[0] - g[-1][1] <= 0.45) for x in todas)
        grupos = [g for g in grupos if not (all(S.vazia(w[2]) or S.nu(w[2]) in HESITACAO for w in g) and _sobra(g))]
    camadas, antes = [], 0.0
    for n, g in enumerate(grupos):
        de = max(0.0, g[0][0] - 0.05, antes if nova else 0.0)     # 22/12: nunca duas páginas no ar ao mesmo tempo (como a cinética)
        ate = g[-1][1] + 0.25
        if n + 1 < len(grupos):
            ate = min(ate, grupos[n + 1][0][0] - 0.06)
        ate = min(max(ate, g[-1][1] + 0.02), float(edl["duracao"]))
        ate = min([ate] + [a for a, _ in cartoes if a > de])      # o cartão entra por cima: a página sai
        ate = fim_no_corte(edl, cortes, g[-1], ate)               # 22/12: nem fica em cima do plano de outra pessoa
        if ate <= de:
            continue
        antes = ate
        # 22/12: a linha quebra pelo sentido (`sentido.faixas`), não a cada `por` palavras contadas: «200» ficava numa página e
        # «ml» na outra. A frase que cabe fica inteira; a que não cabe é cortada na vírgula, sem separar o que anda junto.
        def palavras_com(inicio: set, g=g) -> list:
            out = []
            for k, w in enumerate(g):
                txt = str(w[2]).strip()
                if len(w) > 3 and w[3]:
                    txt = f"*{txt}*"
                # 22/12 (junção): a 1ª palavra nunca começa antes da camada (a página que espera a anterior sair). O kit punha a
                # opacidade 1 no começo da palavra e a 0 no `de` da camada: o 0 vinha depois e a página ficava invisível a vida inteira
                out.append({"p": txt, "i": round(max(w[0], de) if k == 0 else w[0], 3), "f": round(max(w[1], de) if k == 0 else w[1], 3), "quebra": k > 0 and k in inicio,
                            **({"voz": 2} if fora(w) else {}), **({"auge": True} if w is auge else {})})
            return out
        # 21/12 (prova 18, legenda_adesivo): a legenda padrão e a adesivo também seguem `y_trechos` (fora do rosto, de cima do
        # chip); antes só a cinética e a cinema seguiam e o conserto mudava a altura sem nada mudar na tela
        # 30/12: na legenda pedida a frase é dividida de uma vez, pelo menor custo: enchendo página a página ficava «JÁ» e «COM A» 0,15 s no ar
        pedida = nova and letra_pedida(edl)
        inicio, cabem = None, por
        if pedida:
            g, pags = _paginas_pedidas(edl, g, marcas, por, {"tamanho": lg.get("tamanho", 94), "largura": 0.72, **est,
                                         **({} if olhar_de_antes(edl) else {"semSolta": 2 if tela_dita(edl) else True})}, W, H)
            inicio, cabem = _inicios(pags), max(len(x) for x in pags)      # o kit também vira a página a cada `porPagina` palavras
        contadas = {k for k in range(len(g)) if k % por == 0}     # a quebra de linha de antes de 22/12 (a cada `por` palavras)
        props = {"palavras": palavras_com(inicio if pedida else {a for a, _ in S.faixas(g, por, False, marcas)} if nova else contadas, g),
                 "y": _y_trecho(lg, de, ate, lg.get("y", 0.62)), "porPagina": max(por, cabem), "tamanho": lg.get("tamanho", 94), "largura": 0.72}
        if est:
            props.update({k: v for k, v in est.items() if k != "porPagina"})
        if nova:
            piso_leitura_fluxo(props)                             # 22/12: a letra lê no celular
        if nova and not olhar_de_antes(edl):
            props["semSolta"] = 2 if tela_dita(edl) else True                              # 23/12: ver a cinética
        cam = {"id": f"leg{n + 1}", "modelo": lg.get("modelo", "legenda"), "de": round(de, 3), "ate": round(ate, 3), "props": props}
        # 22/12 (segunda volta): a quebra pelo sentido pode juntar numa página palavras compridas que antes ficavam em duas, e o
        # bloco de um estilo de letra grande (138 px) descia para fora da zona segura. Se isso acontece e a quebra contada de
        # antes cabia, vale a contada naquela página
        if nova and not _legenda_na_zona(cam, W, H):
            contada = {**cam, "props": {**props, "palavras": palavras_com(contadas, g)}}
            if _legenda_na_zona(contada, W, H):
                cam = contada
        camadas.append(cam)
    return camadas


def _legenda_na_zona(cam: dict, W: int, H: int, tol: int = 16) -> bool:
    """A camada de legenda cabe na zona segura (com a tolerância da conferência)? Sem a medida do texto, vale que sim."""
    from motor.etapas.montagem import texto_caixas as TC
    try:
        y = float(cam["props"].get("y", 0.62))
        for pg in TC.layout_legenda(cam, W, H):
            rects = TC.posicionar(pg, y, H)
            if rects and (min(r[1] for r in rects) < TC.ZONA["topo"] - tol or max(r[3] for r in rects) > H - TC.ZONA["base"] + tol):
                return False
    except Exception:  # noqa: BLE001 - estilo que a conta de caixas não mede: fica a quebra pelo sentido
        return True
    return True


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


# ---------------------------------------------------------------- HyperFrames no kit (16/12/2026, onda 6)
# Blocos `hf_*` (legenda, transição) vêm do registro do kit (packages/kit/hyperframes/registro.json) e só valem com prova
# verde em provas.json. Não passam pelo Chromium do kit: a ponte (hyperframes/ponte.cjs) renderiza cada um numa sequência
# PNG RGBA e o overlay cola por cima do quadro do kit (legenda e transição são o topo da grade de camadas), na posição que a
# ponte devolve (a caixa da zona segura, ou o quadro inteiro). HyperFrames ausente, bloco sem prova ou render que falha: a
# legenda sai no modelo do kit indicado em `cai_para`, a transição vira corte seco, e o aviso vai para origem.avisos. EDL sem
# bloco hf_ monta a mesma cena de sempre (nenhuma chave nova): filme antigo remontado sai igual.
HF_PREFIXO = "hf_"
HF_LEGENDA = "hf_leg_"
HF_DIR = KIT / "hyperframes"
HF_SEM_PROVA = "sem prova"


def _hf_ler() -> tuple[dict, dict]:
    try:
        reg = json.loads((HF_DIR / "registro.json").read_text(encoding="utf-8")).get("blocos") or {}
        prv = json.loads((HF_DIR / "provas.json").read_text(encoding="utf-8")).get("blocos") or {}
    except (OSError, ValueError):
        return {}, {}
    return reg, prv


def hf_blocos(tipo: str | None = None) -> dict:
    """id -> receita (com `prova`) dos blocos HyperFrames com prova verde; `tipo` filtra (legenda, transicao, titulo)."""
    reg, prv = _hf_ler()
    return {k: {**v, "prova": prv[k]} for k, v in reg.items() if (prv.get(k) or {}).get("ok") and (tipo is None or v.get("tipo") == tipo)}


def hf_cai_para(bloco: str) -> str:
    reg, _ = _hf_ler()
    return (reg.get(bloco) or {}).get("cai_para") or "legenda_cinetica"


def camadas_legenda_hf(edl: dict, pal: list, bloco: str, rec: dict) -> list[dict]:
    """A legenda do filme num estilo HyperFrames: as palavras sob cartão/fecho saem (a mesma regra das outras), as páginas são
    as da casa (paginas_cineticas, com a curta que cola na seguinte) e o filme vira trechos que param em cada cartão (o bloco
    nunca desenha por cima de camada opaca). Uma camada por trecho; tempo das palavras absoluto (a ponte recebe relativo)."""
    dur = float(edl["duracao"])
    lg = edl.get("legendas") or {}
    cartoes = sorted((float(m["de"]), float(m["ate"])) for m in edl.get("motion", []) if m.get("modelo") in COBRE_LEGENDA)
    pal = [w for w in pal if not any(a - CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cartoes_da_legenda(edl))]
    if not regua_de_antes(edl):                               # 22/12: nem a palavra que o rótulo no ar já escreve
        pal = fora_da_tela(edl, pal, [], marcas_de_sentido(edl))[0]
    pags = [g for g in paginas_cineticas(pal, int(rec.get("por_pagina") or 4), marcas=marcas_de_sentido(edl)) if not all(S.vazia(w[2]) for w in g)]
    trechos, atual = [], []
    for g in pags:
        if atual and any(atual[-1][-1][0] < a <= g[0][0] for a, _ in cartoes):
            trechos.append(atual)
            atual = []
        atual.append(g)
    if atual:
        trechos.append(atual)
    camadas = []
    for n, tr in enumerate(trechos):
        de = max(0.0, tr[0][0][0] - 0.05)
        ate = min([dur, tr[-1][-1][1] + CINETICA_SOBRA] + [a for a, _ in cartoes if a > de])
        if n + 1 < len(trechos):
            ate = min(ate, trechos[n + 1][0][0][0] - 0.06)
        palavras, paginas, alturas = [], [], []
        for k, g in enumerate(tr):
            paginas.append([len(palavras), len(palavras) + len(g) - 1])
            palavras += [{"p": str(w[2]).strip(), "i": round(w[0], 3), "f": round(w[1], 3), **({"chave": True} if _chave(w) else {})} for w in g]
            # 16/12 (fechamento da onda 6, achado do revisor): a altura de cada página é a mesma régua das outras legendas
            # (legendas.y e y_trechos, que rostos.py move para fora do rosto); a colagem põe o bloco nela (_hf_colar)
            p0 = max(de, g[0][0] - 0.05)
            p1 = (tr[k + 1][0][0] - 0.05) if k + 1 < len(tr) else ate
            alturas.append([round(p0, 3), round(max(p0, p1), 3), round(float(_y_trecho(lg, p0, max(p0 + 1e-3, p1), lg.get("y", 0.62))), 4)])
        if ate > de:
            camadas.append({"id": f"hfleg{n + 1}", "modelo": bloco, "de": round(de, 3), "ate": round(ate, 3),
                            "props": {"palavras": palavras, "paginas": paginas, "y": alturas[0][2] if alturas else lg.get("y", 0.62),
                                      "yPaginas": alturas}})
    return camadas


def _hf_disponivel() -> str | None:
    """None se a ponte acha o HyperFrames na versão fixada e o Node serve; senão o motivo (vira aviso).
    16/12 (onda 8): a ponte passou a dizer a versão do Node e o mínimo do registro (22.19.0); Node mais velho é motivo aqui,
    antes de qualquer render (o relatório da onda 6 prometia essa queda e a ponte não conferia)."""
    try:
        r = subprocess.run(["node", str(HF_DIR / "ponte.cjs"), "--ver"], capture_output=True, text=True, timeout=30, cwd=str(KIT))
    except (OSError, subprocess.SubprocessError) as e:
        return f"node indisponível ({e.__class__.__name__})"
    if r.returncode == HF_SAIDA_NODE_VELHO:
        return "Node abaixo do mínimo do HyperFrames" + (f" ({(r.stderr or '').strip()[-80:]})" if (r.stderr or "").strip() else "")
    m = re.search(r"HFVER (\{.*\})", r.stdout or "")
    if r.returncode != 0 or not m:
        return "HyperFrames não está nesta máquina"
    v = json.loads(m.group(1))
    if v.get("node_ok") is False:
        return f"Node {v.get('node')} abaixo do mínimo do HyperFrames ({v.get('node_minimo')})"
    return None if v.get("confere") else f"HyperFrames {v.get('versao')} diferente da fixada ({v.get('fixada')})"


HF_SAIDA_NODE_VELHO = 7                                    # a ponte sai com 7 quando o Node é mais velho que o mínimo
HF_ESTADO_S = 300.0                                        # a resposta de `hf_estado` vale 5 min no processo
_HF_ESTADO: dict = {}


def hf_estado(agora: float | None = None) -> str | None:
    """16/12 (onda 8): `_hf_disponivel()` com cache curto, para quem decide ANTES de montar (a direção só põe bloco hf_ no EDL
    se o HyperFrames está na máquina; sem ele o filme já nasce com o bloco do kit, e todas as conferências medem o que vai
    sair). Nunca levanta: erro vira motivo."""
    t = time.time() if agora is None else float(agora)
    if _HF_ESTADO and t - _HF_ESTADO.get("t", -1e18) < HF_ESTADO_S:
        return _HF_ESTADO["motivo"]
    try:
        motivo = _hf_disponivel()
    except Exception as e:  # noqa: BLE001
        motivo = f"HyperFrames indisponível ({e.__class__.__name__})"
    _HF_ESTADO.update(t=t, motivo=motivo)
    return motivo


HF_MARCA = re.compile(r"\bcreat(?![a-z])", re.I)          # creat, creat.MTT, Creat Nuvem; não "create", "creative"
HF_S_POR_QUADRO = 1.5                                      # teto de tempo do render: 1,5 s por quadro (medido: 0,05 a 0,9)
HF_MARGEM_S = 60.0                                         # folga do motor sobre o tempo-limite da própria ponte


def _hf_pedido(edl: dict, m: dict, escala: float, workers: int, rec: dict | None = None) -> dict:
    """16/12 (fechamento da onda 6, achados do revisor): (a) a limpeza da marca na peça de cliente usa fronteira de palavra e
    olha também as variáveis; (b) bloco que exige texto (`requer_texto`, a parede de palavras) sem texto do filme NÃO inventa
    um ("OFERTA" saía em filme de academia): levanta e o bloco cai; (c) no master, a legenda da zona segura (sem escala nativa
    no HyperFrames) é renderizada a 1x e ampliada na colagem (`ampliar`), no mesmo estilo da versão aprovada; (d) o tempo-limite
    acompanha o tamanho do bloco."""
    from motor import marca as MARCA
    from motor.etapas.montagem.texto_caixas import ZONA
    rec = rec or {}
    de = float(m["de"])
    p = m.get("props") or {}
    cliente = MARCA.dona_do_edl(edl) == MARCA.CLIENTE
    texto = str(p.get("texto") or "")
    if texto and cliente and HF_MARCA.search(texto):
        texto = ""                                          # peça de cliente: nada da creat.MTT, nem dentro de um bloco
    variaveis = {k: ("" if cliente and HF_MARCA.search(str(v)) else v) for k, v in (p.get("variaveis") or {}).items()}
    if rec.get("requer_texto") and not texto.strip():
        raise RuntimeError(f"{m['modelo']}: bloco pede o texto do filme e não veio nenhum (não se inventa palavra)")
    fmt = edl.get("formato") or {}
    fps = float(fmt.get("fps", 30))
    dur = round(float(m["ate"]) - de, 3)
    ampliar = (rec.get("area") or "zona") != "tela" and abs(float(escala) - 1.0) > 1e-9
    return {"bloco": m["modelo"], "formato": {"w": int(fmt.get("w", 1080)), "h": int(fmt.get("h", 1920)), "fps": fps},
            "escala": 1.0 if ampliar else float(escala), **({"ampliar": float(escala)} if ampliar else {}),
            "duracao": dur, "texto": texto, "variaveis": variaveis,
            "palavras": [{**w, "i": round(float(w["i"]) - de, 3), "f": round(float(w["f"]) - de, 3)} for w in p.get("palavras") or []],
            "paginas": p.get("paginas") or [], "zona": {k: ZONA[k] for k in ("topo", "base", "esquerda", "direita")},
            "workers": max(1, min(2, int(workers))),
            "timeout_s": int(min(3600, max(300, 60 + dur * fps * HF_S_POR_QUADRO)))}


def _versao_hf() -> str:
    """16/12 (fechamento da onda 6, achado do revisor): impressão de TUDO que muda um bloco HyperFrames: a ponte (.cjs), o
    registro, as provas, os arquivos vendorizados, as fontes do kit e o GSAP. Antes só .js/.css/.html do kit entravam, e
    consertar a ponte ou trocar uma fonte reaproveitava os quadros antigos em silêncio."""
    itens = []
    for raiz in (HF_DIR, KIT / "assets" / "fonts"):
        if raiz.is_dir():
            itens += [(f"{raiz.name}/{f.relative_to(raiz)}", f.stat().st_size, int(f.stat().st_mtime)) for f in raiz.rglob("*") if f.is_file()]
    gs = KIT / "node_modules" / "gsap" / "package.json"
    if gs.is_file():
        itens.append(("gsap", gs.stat().st_size, int(gs.stat().st_mtime)))
    return hash_obj(sorted(itens))


def _hf_tinta(d: pathlib.Path, quadros: int) -> list[int] | None:
    """Faixa vertical [y0, y1] (px da caixa) onde o bloco desenha, pela união do alfa de quadros amostrados. Serve para a
    colagem pôr a legenda na altura da régua da casa (_hf_colar)."""
    from PIL import Image
    import numpy as np
    y0, y1 = None, None
    passo = max(1, int(quadros) // 24)
    for k in range(0, int(quadros), passo):
        arq = d / f"quadro_{k:05d}.png"
        if not arq.exists():
            continue
        a = np.asarray(Image.open(arq).getchannel("A"))
        linhas = np.flatnonzero((a > 24).any(axis=1))
        if len(linhas):
            y0 = int(linhas[0]) if y0 is None else min(y0, int(linhas[0]))
            y1 = int(linhas[-1]) if y1 is None else max(y1, int(linhas[-1]))
    return None if y0 is None else [y0, y1 + 1]


def _matar_grupo(proc) -> None:
    import signal
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:
            pass


def _hf_render(ped: dict, base: pathlib.Path) -> dict:
    """Um bloco pela ponte, com cache pelo pedido e por tudo que muda o bloco (_versao_hf). Falha: RuntimeError com o motivo.
    16/12 (fechamento): estouro de tempo mata o grupo inteiro (node da ponte e o Chrome do HyperFrames), sem órfão."""
    h = hash_obj(ped, _versao_hf(), "hf2")
    d = base / "hf" / h
    feito = d / "_feito.json"
    if feito.exists():
        return json.loads(feito.read_text())
    d.parent.mkdir(parents=True, exist_ok=True)
    arq = d.parent / f"{h}.pedido.json"
    gravar_json(arq, {**ped, "saida": str(d)})
    proc = subprocess.Popen(["node", str(HF_DIR / "ponte.cjs"), str(arq)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            cwd=str(KIT), start_new_session=True)
    _abaixo_do_worker(proc.pid)
    try:
        out, err = proc.communicate(timeout=float(ped.get("timeout_s") or 900) + HF_MARGEM_S)
    except subprocess.TimeoutExpired:
        _matar_grupo(proc)
        proc.communicate()
        raise RuntimeError(f"{ped['bloco']}: o render passou de {int(float(ped.get('timeout_s') or 900))} s (cancelado)")
    m = re.search(r"HFSTATS (\{.*\})", out or "")
    if proc.returncode != 0 or not m:
        causa = {3: "HyperFrames não está nesta máquina", 6: "sem escala nativa para o master",
                 HF_SAIDA_NODE_VELHO: "Node abaixo do mínimo do HyperFrames"}.get(proc.returncode, (err or "").strip()[-300:])
        raise RuntimeError(f"{ped['bloco']}: {causa}")
    res = {**json.loads(m.group(1)), "dir": str(d)}
    if ped.get("ampliar"):
        res["ampliar"] = float(ped["ampliar"])
    try:
        res["tinta"] = _hf_tinta(d, int(res.get("quadros") or 0))
    except Exception:  # noqa: BLE001 - sem a faixa, o bloco fica onde a ponte pôs
        res["tinta"] = None
    gravar_json(feito, res)
    return res


def _hf_preparar(edl: dict, cena: dict, base: pathlib.Path, escala: float, workers: int) -> tuple[dict, list[dict], list[str]]:
    """Renderiza os blocos hf_ da cena. Devolve (cena sem eles, com o modelo do kit no lugar do que falhou; blocos prontos;
    avisos). Legenda que falha em qualquer trecho volta inteira no `cai_para` (o filme não mistura dois estilos)."""
    hf = cena.pop("hyperframes", None) or []
    if not hf:
        return cena, [], []
    avisos, prontos, caiu_leg = [], [], None
    provados = hf_blocos()
    motivo_geral = _hf_disponivel()
    for m in hf:
        try:
            if motivo_geral:
                raise RuntimeError(motivo_geral)
            if m["modelo"] not in provados:
                raise RuntimeError(f"{m['modelo']}: {HF_SEM_PROVA} em quadro")
            r = _hf_render(_hf_pedido(edl, m, escala, workers, provados[m["modelo"]]), base)
            pr = {**r, "de": float(m["de"]), "ate": float(m["ate"]), "modelo": m["modelo"],
                  "props": {k: v for k, v in (m.get("props") or {}).items() if k in ("y", "yPaginas")}}
            if provados[m["modelo"]].get("tipo") == "transicao":
                # 22/12 (açougue v14: 0,8 s de tela amarela): trava de cobertura. Mede os PNG do bloco; quadro inteiro de uma
                # cor só por mais de 0,25 s é encurtado para caber e o pico vai para cima do corte; se nem assim cabe, levanta
                # e a camada sai pelo `except` de sempre. O aviso vai para o relatório (montagem/cobertura.py)
                from motor.etapas.montagem import cobertura as COB
                av = COB.travar_bloco(pr, m, provados[m["modelo"]], float((edl.get("formato") or {}).get("fps") or 30))
                if av:
                    avisos.append(av)
            prontos.append(pr)
        except Exception as e:  # noqa: BLE001 - bloco que não sai nunca derruba o filme: cai para o kit, com aviso
            if str(m["modelo"]).startswith(HF_LEGENDA):
                caiu_leg = caiu_leg or (m["modelo"], str(e))
            elif isinstance((m.get("props") or {}).get("reserva"), dict) and m["props"]["reserva"].get("modelo"):
                # 16/12 (fechamento, achado do revisor): quem pôs a transição HyperFrames deixou a de sempre de reserva
                rs = dict(m["props"]["reserva"])
                cena["camadas"] = cena["camadas"] + [_fixa_caminhos(rs, None)]
                avisos.append(f"{m.get('id')}: transição HyperFrames não saiu ({e}); ficou a de sempre ({rs['modelo']})")
            elif (m.get("props") or {}).get("fx"):
                # 16/12 (onda 8): o corte já tem a transição do vídeo por baixo (a `saida` do bloco): ela continua
                avisos.append(f"{m.get('id')}: transição HyperFrames não saiu ({e}); ficou a de sempre ({m['props']['fx']})")
            else:
                avisos.append(f"{m.get('id')}: transição HyperFrames não saiu ({e}); ficou o corte seco")
    if caiu_leg:
        prontos = [p for p in prontos if not str(p["modelo"]).startswith(HF_LEGENDA)]
        cai = hf_cai_para(caiu_leg[0])
        avisos.append(f"legenda HyperFrames «{caiu_leg[0]}» não saiu ({caiu_leg[1]}); entrou a do kit ({cai})")
        lg = edl.get("legendas") or {}
        reserva = camadas_legenda({**edl, "legendas": {**lg, "modelo": cai}})
        cena["camadas"] = cena["camadas"] + [_fixa_caminhos(c, None) for c in reserva if float(c["ate"]) > float(c["de"])]
    return cena, prontos, avisos


def _hf_dy(b: dict, t: float, H: int) -> float:
    """16/12 (fechamento da onda 6, achado do revisor): deslocamento vertical (px a 1x) que põe o centro do que o bloco desenha
    (`tinta`) na altura da página no ar (`yPaginas`, a mesma régua de legendas.y e y_trechos que rostos.py e camadas.py medem).
    O bloco fica dentro da zona segura (preso em topo e base). Sem a faixa medida: onde a ponte pôs."""
    from motor.etapas.montagem.texto_caixas import ZONA
    tinta = b.get("tinta")
    p = b.get("props") or {}
    if not tinta or p.get("y") is None:
        return 0.0
    y = float(p["y"])
    for a, z, yy in p.get("yPaginas") or []:
        if float(a) - 1e-6 <= t < float(z) + 1e-6:
            y = float(yy)
            break
    t0, t1 = float(b["y"]) + tinta[0], float(b["y"]) + tinta[1]
    dy = H * y - (t0 + t1) / 2
    topo, base = float(ZONA["topo"]), float(H - ZONA["base"])
    if t0 + dy < topo:
        dy = topo - t0
    if t1 + dy > base:
        dy = base - t1
    return dy


def _hf_colar(d: pathlib.Path, prontos: list[dict], cena: dict, escala: float, janela: tuple[float, float] | None) -> int:
    """Cola os quadros dos blocos (na ordem da cena) por cima dos PNG do kit. Quadro repetido do kit é link físico: grava um
    arquivo novo e troca (os outros quadros que dividem o inode ficam como estavam). Devolve quantos quadros mudaram."""
    import concurrent.futures as cf
    from PIL import Image
    fps = float((cena.get("formato") or {}).get("fps") or 30)
    W = int(round(int((cena.get("formato") or {}).get("w") or 1080) * escala))
    H = int(round(int((cena.get("formato") or {}).get("h") or 1920) * escala))
    a0 = int(round(janela[0] * fps)) if janela else 0
    a1 = int(round(janela[1] * fps)) if janela else int(round(float(cena["duracao"]) * fps))
    por_quadro: dict[int, list] = {}
    # grade de camadas: legenda, depois título, e a transição por cima de tudo (ela cobre o quadro no corte)
    reg, _ = _hf_ler()
    ordem = {"legenda": 0, "titulo": 1, "transicao": 2}
    H1 = int((cena.get("formato") or {}).get("h") or 1920)
    for b in sorted(prontos, key=lambda b: ordem.get((reg.get(b["modelo"]) or {}).get("tipo"), 1)):
        n0 = int(round(b["de"] * fps))
        mapa = b.get("mapa")                             # 22/12 (trava de cobertura): os quadros do bloco que entram, em ordem
        n1 = min(int(round(b["ate"] * fps)), n0 + (len(mapa) if mapa else int(b["quadros"])))
        amp = float(b.get("ampliar") or 1.0)
        for n in range(max(n0, a0), min(n1, a1)):
            dy = _hf_dy(b, n / fps, H1) if str(b["modelo"]).startswith(HF_LEGENDA) else 0.0
            por_quadro.setdefault(n, []).append((pathlib.Path(b["dir"]) / f"quadro_{(mapa[n - n0] if mapa else n - n0):05d}.png", int(round(b["x"] * escala)),
                                                 int(round((b["y"] + dy) * escala)), amp))

    def um(item):
        n, camadas = item
        alvo = d / f"quadro_{n:05d}.png"
        tela = Image.open(alvo).convert("RGBA") if alvo.exists() else Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for arq, x, y, amp in camadas:
            if arq.exists():
                img = Image.open(arq).convert("RGBA")
                if abs(amp - 1.0) > 1e-9:                  # master: a legenda da zona sai a 1x e é ampliada (mesmo estilo)
                    img = img.resize((int(round(img.width * amp)), int(round(img.height * amp))), Image.LANCZOS)
                tela.alpha_composite(img, (x, y))
        tmp = alvo.with_suffix(".hf.png")
        tela.save(tmp, compress_level=1)
        os.replace(tmp, alvo)
        return 1
    d.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        return sum(ex.map(um, sorted(por_quadro.items())))


def _hf_da_transicao(m: dict) -> dict:
    """16/12 (onda 8): a transição HyperFrames escolhida pela direção vem no EDL como camada `transicao` do kit com
    `props.hf` = o bloco (linguagens.transicao_hf_no_edl): a conferência a trata como a transição de sempre (tela cheia) e a
    queda é natural. Aqui ela vira o bloco hf_ que a ponte renderiza, com a camada do kit (as mesmas props, sem `hf`) de
    reserva quando ela tem um `tipo` do kit. Qualquer outra camada passa como veio."""
    p = m.get("props") or {}
    if m.get("modelo") != "transicao" or not str(p.get("hf") or "").startswith(HF_PREFIXO):
        return m
    props: dict = {k: p[k] for k in ("texto", "variaveis", "fx", "corte") if p.get(k)}   # 22/12: `corte` para a trava de cobertura
    if p.get("tipo"):
        # fecho da onda 8: a reserva volta no tempo ORIGINAL da transição do kit (kit_de/kit_ate), não no do bloco
        rs = {**m, "props": {k: v for k, v in p.items() if k not in ("hf", "texto", "variaveis", "fx", "kit_de", "kit_ate")}}
        try:
            kd, ka = float(p["kit_de"]), float(p["kit_ate"])
            if ka > kd >= 0.0:
                rs["de"], rs["ate"] = kd, ka
        except (KeyError, TypeError, ValueError):
            pass                                           # EDL sem o tempo guardado: a reserva fica como antes
        props["reserva"] = rs
    return {"id": m["id"], "modelo": str(p["hf"]), "de": m["de"], "ate": m["ate"], "props": props}


def _sem_marca_da_casa(edl: dict, motion: list) -> list:
    """23/12: peça de cliente nunca mostra a marca da creat.MTT. O kit a desenha quando falta a logo; aqui o fecho sem logo leva o nome do
    cliente em texto, e o selo sem logo não entra."""
    from motor import marca as MARCA
    if MARCA.dona_do_edl(edl) != MARCA.CLIENTE:
        return motion
    nome, out = str(((edl.get("origem") or {}).get("marca") or {}).get("nome") or ""), []
    for m in motion:
        p = m.get("props") or {}
        if m.get("modelo") in ("fecho_logo", "fecho2") and not p.get("logo"):
            m = {**m, "modelo": "fecho"}
        if m.get("modelo") == "selo" and not p.get("logo"):
            continue
        out.append({**m, "props": {**p, "casa": False, "nome": nome}} if m.get("modelo") == "fecho" else m)
    return out


def cena_do_edl(edl: dict, fontes: Fontes | None = None, atras: bool | None = None) -> dict:
    """atras=None: todas as camadas; True: só as que vão ATRÁS da pessoa; False: só as da frente (a legenda é sempre da frente)."""
    motion = [dict(m) for m in edl.get("motion", []) if atras is None or bool(m.get("atras")) == atras]
    if atras is not True and not any(m["modelo"] in MODELOS_LEGENDA or str(m["modelo"]).startswith(HF_LEGENDA) for m in edl.get("motion", [])):
        motion += camadas_legenda(edl)
    if any(m.get("modelo") == PRODUTO for m in motion):
        # 16/12 (onda 5b): a entrada do produto citado na fala; imagem ausente vira aviso do filme e a camada sai
        avs = edl.setdefault("origem", {}).setdefault("avisos", [])
        for a in produtos_na_cena(motion, fontes, edl):
            if a not in avs:
                avs.append(a)
    if any(m.get("modelo") in ELEMENTOS for m in motion):
        # 22/12: elementos na tela; a imagem que falta vira aviso e o momento do material vira foto
        from motor.etapas import elementos as ELEM
        avs = edl.setdefault("origem", {}).setdefault("avisos", [])
        avs += [a for a in ELEM.preparar_na_cena(motion, fontes, edl) if a not in avs]
    if montagem_de_hoje(edl):
        motion = _sem_marca_da_casa(edl, motion)
    motion = _fixa_caminhos(motion, fontes)
    if not olhar_de_antes(edl):                           # 23/12: nenhuma linha com artigo ou preposição sozinho (blocos_comum.quebrar)
        for m in motion:
            if m.get("modelo") in ("marca_texto", "corte_vertical"):
                m["props"] = {**(m.get("props") or {}), "semSolta": True}
    for m in motion:
        m.pop("atras", None)                              # o kit não conhece a marca: quem decide a ordem é a composição
        m.pop("ancora", None)                             # 16/12: rastro da âncora na palavra (resolvedor); o kit não usa
        m["de"] = max(0.0, float(m["de"]))
        m["ate"] = min(float(edl["duracao"]), float(m["ate"]))
    vivas = [_hf_da_transicao(m) for m in motion if m["ate"] > m["de"]]
    cena = {"nome": f"overlay-{edl.get('projeto', 'p')}", "formato": edl.get("formato", {"w": 1080, "h": 1920, "fps": 30}),
            "duracao": float(edl["duracao"]), "cor": "transparent",
            "camadas": [m for m in vivas if not str(m["modelo"]).startswith(HF_PREFIXO)]}
    hf = [m for m in vivas if str(m["modelo"]).startswith(HF_PREFIXO)]
    if hf:
        cena["hyperframes"] = hf                          # 16/12 (onda 6): fora do Chromium do kit; a ponte renderiza
    return cena


def _versao_kit() -> str:
    """Impressão do código do kit (nome, tamanho e data de cada .js/.css/.html): mudar um modelo invalida o cache do overlay.
    Sem isso, um ajuste no kit com o EDL igual reaproveitava o overlay antigo em silêncio (Maryna, 25/11/2026)."""
    raiz = pathlib.Path(KIT)
    # 16/12 (fechamento da onda 6): os arquivos do HyperFrames (hyperframes/) não entram aqui (têm a impressão própria,
    # _versao_hf, no cache de cada bloco): filme sem bloco hf_ mantém o cache e o hash de antes
    itens = sorted((str(f.relative_to(raiz)), f.stat().st_size, int(f.stat().st_mtime))
                   for f in raiz.rglob("*") if f.is_file() and f.suffix in (".js", ".css", ".html")
                   and f.relative_to(raiz).parts[0] != "hyperframes")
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
    escala = float(escala or 1.0)
    # 16/12 (onda 6): blocos HyperFrames saem da cena do kit, renderizam pela ponte e são colados depois; o que falha volta
    # como modelo do kit (legenda) ou corte seco (transição), com aviso no filme. Sem bloco hf_ nada disto roda.
    hf_pedidos = [str(m.get("modelo")) for m in cena.get("hyperframes") or []]
    cena, hf_prontos, hf_avisos = _hf_preparar(edl, cena, base, escala, workers)
    if hf_avisos:
        avs = edl.setdefault("origem", {}).setdefault("avisos", [])
        avs += [a for a in hf_avisos if a not in avs]
    if hf_pedidos:
        # 16/12 (onda 8): o que foi pedido, o que saiu pela ponte e o que caiu para o kit ficam registrados no filme
        sairam = [str(p["modelo"]) for p in hf_prontos]
        edl.setdefault("origem", {})["hyperframes"] = {"pedidos": sorted(set(hf_pedidos)), "sairam": sorted(set(sairam)),
                                                       "cairam": sorted(set(hf_pedidos) - set(sairam)), "avisos": list(hf_avisos)}
    if not cena["camadas"] and not hf_prontos:
        return {"dir": None, "stats": {"quadros": 0}, "cena": cena, "cache": False}
    hf_chave = [["hf", [p["dir"] for p in hf_prontos]]] if hf_prontos else []   # vazio: o mesmo hash de antes da onda 6
    if any(p.get("trava") for p in hf_prontos):
        hf_chave.append(["trava", [p.get("trava") for p in hf_prontos]])        # 22/12: sem trava agindo, a chave de sempre
    if abs(escala - 1.0) > 1e-9:
        h = hash_obj(cena, janela, "ov2", _versao_kit(), ["escala", escala], *hf_chave)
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
        stats = _renderizar_escala(comandos_escala(arq_cena, d, cena, escala, workers, nice, janela)) if cena["camadas"] else {"quadros": 0}
        stats["relogio_s"] = round(time.time() - t0, 1)
        stats["escala"] = escala
        if stats.get("erros"):
            stats["aviso"] = "o navegador registrou erros (ver log do kit)"
        if hf_prontos:
            stats["hyperframes"] = {"blocos": [p["modelo"] for p in hf_prontos], "quadros_colados": _hf_colar(d, hf_prontos, cena, escala, janela)}
        res = {"dir": str(d), "stats": stats, "cena": str(arq_cena)}
        gravar_json(feito, res)
        return {**res, "cache": False}
    h = hash_obj(cena, janela, "ov2", _versao_kit(), *hf_chave)
    d = base / h
    feito = d / "_feito.json"
    if feito.exists():
        return {**json.loads(feito.read_text()), "cache": True}
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    arq_cena = base / f"{h}.cena.json"
    gravar_json(arq_cena, cena)
    if not cena["camadas"]:                                # só blocos HyperFrames: nada para o Chromium do kit
        stats = {"quadros": 0, "hyperframes": {"blocos": [p["modelo"] for p in hf_prontos],
                                               "quadros_colados": _hf_colar(d, hf_prontos, cena, 1.0, janela)}}
        res = {"dir": str(d), "stats": stats, "cena": str(arq_cena)}
        gravar_json(feito, res)
        return {**res, "cache": False}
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
    if hf_prontos:
        stats["hyperframes"] = {"blocos": [p["modelo"] for p in hf_prontos], "quadros_colados": _hf_colar(d, hf_prontos, cena, 1.0, janela)}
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
