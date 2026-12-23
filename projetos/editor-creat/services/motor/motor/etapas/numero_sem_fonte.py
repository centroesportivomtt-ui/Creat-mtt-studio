"""21/12 (prova 14, diretor de produção: «número na tela que não está na fala gravada nem no pedido tem que sair»). O título
«100% OFFLINE · SÓ NO BOCA A BOCA» inventou o 100%: a fala dizia «ela é offline» e «a mídia dele é boca a boca». A regra da casa
é verdade no conteúdo, e o proibido do pedido diz «afirmar resultado, número ou contrato que não aconteceu».

Roda na montagem, ANTES da verificação de fatos, de graça: em todo texto de tela (camadas e efeitos, menos a legenda, que É a
fala, e o crédito do chip), o número (com %, R$, x, mil...) que nem a fala do filme nem o pedido do cliente dizem sai do texto. A
camada que fica sem texto sai, com o som dela (elemento na tela com desenho próprio perde só o recado). O número dito na fala ou escrito no pedido fica (e a conferência de fatos só avisa).

22/12 (conferência final do açougue): o número que sai leva junto o que só existia por causa dele. «ARROZ 5 KG» virava «ARROZ KG» e
«ARROZ TIPO 1» virava «ARROZ TIPO»: a unidade, a moeda e o «tipo» saem com o número («ARROZ»), e a ligação que ficaria pendurada
também («ARROZ DE 5 KG» -> «ARROZ»). O que sobra passa pela conferência única do texto aparado (`texto_dito.bem_formado`): se não é
uma frase limpa, o texto sai inteiro.

22/12 (conferência da frente): o número destacado que saía deixava a marcação vazia («*3* CORTES» -> «* * CORTES»), e no kit isso
pinta a linha inteira na cor de destaque: a marcação vazia sai com ele. E a família «unidade sem número» fecha para hora, minuto,
grau, km, ano, «off» e a letra de código («ABERTO ATÉ 22H» -> «ABERTO», nunca «ABERTO H»). As linhas de uma lista (`linhas`, `cta`)
são uma frase só: a que sai não deixa a vizinha pendurada, e o fecho que perde o convite fica com o nome da marca."""
from __future__ import annotations

import re

from motor.etapas import camadas as CAM
from motor.etapas import texto_dito as TD
from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.qa import fatos as F

RE_NUM = re.compile(r"(?:R\$\s*)?\d+(?:[.,]\d+)*\s*(?:%|x\b|mil\b|k\b)?", re.I)
CHAVES_TEXTO = ("texto", "titulo", "palavra", "cta", "apoio", "linhas", "frase")
SEM_TEXTO_DE_TELA = ("legenda", "chip")
# 22/12 (revisão): elemento na tela com imagem ou desenho próprio; o texto dele é só um recado, e sem ele a figura ainda diz algo
COM_DESENHO = tuple(x for x in TC.ELEMENTOS if x != "texto_balcao")


def _valores_de_texto(texto: str) -> set[float]:
    toks = [(w, 0.0) for w in re.findall(r"[\w,.]+", F._sem_acento(texto or ""))]
    out = set()
    for tipo, v, _t, _d in F._numeros(toks):
        if tipo == "num" or v:
            out.add(round(float(v), 4))
    return out


def _valor(tok: str) -> float | None:
    d = re.sub(r"(?i)r\$|%|\bx\b|\bmil\b|\bk\b|\s", "", tok)
    try:
        v, _ = F._valor_digitos(d)
    except (ValueError, IndexError):
        return None
    if re.search(r"(?i)\bmil\b|\bk\b", tok):
        v *= 1000
    return round(v, 4)


# 22/12: o que só existe por causa do número e sai com ele. Antes: «TIPO», «Nº». Depois: a moeda e a unidade de medida, com o
# artigo dela («5 KG», «R$ 34,99 O KG», «9 REAIS CADA»). O nome que vem depois («3 LOJAS», «3 CORTES») não é unidade: fica
_UNIDADES = "|".join(sorted({w for w, g in TD.UNIDADE.items() if g in ("kg", "g", "l", "ml", "un") and w != "cada"} | {"gr"}, key=len, reverse=True))
# 22/12 (conferência da frente: «ABERTO ATÉ 22H» virava «ABERTO H», «FORNO POR 40 MIN» virava «FORNO POR MIN», «FORNO A 200°C»
# virava «FORNO A °C», «HÁ 20 ANOS» virava «HÁ ANOS», «PICANHA COM 10% OFF» virava «PICANHA COM OFF», «VITAMINA B12» virava
# «VITAMINA B»): a medida de tempo, distância e temperatura, o «off» do desconto e a letra do código também só existem por causa
# do número. Sem ele, dizem uma coisa que ninguém disse («há anos») ou não dizem nada
_MEDIDAS = "horas|hora|hrs|hr|hs|h|minutos|minuto|mins|min|segundos|segundo|segs|seg|graus|grau|km|cm|mm|m|anos|ano|meses|mes|semanas|semana|dias|dia"
# (no número ficam a hora com minutos e o grau, que vêm colados: «22h30», «200°C», «2ª»; a medida escrita como palavra sai em
# `_fechar_buracos`, que também a alcança do outro lado de uma marcação: «*10%* OFF», «ARROZ *5* KG»)
_RE_NUM_INTEIRO = re.compile(
    rf"(?P<pre>\b(?:tipo|n[º°]\.?|n[uú]mero)\s*|\b[^\W\d_]{{1,3}}(?=\d)|\b(?:{_UNIDADES})\s+(?=R\$\s*\d))?(?P<num>{RE_NUM.pattern})"
    rf"(?P<pos>(?::\d{{2}}\b)?(?:\s*(?:reais|real|centavos?)\b)?"
    rf"(?:\s*(?:/\s*|(?:o|a|por)\s+)?(?:{_UNIDADES})\b|\s*\bcada\b|\s*(?:h|hs|hrs?)\s?\d{{2}}\b|\s*[°ºª]\s*[cf]?(?![^\W_]))?)", re.I)
_RE_SOLTA = re.compile(rf"(?:{_UNIDADES}|{_MEDIDAS}|reais|real|centavos?|cada|desconto|off)$")      # (casa com a ficha: sem acento)
_BURACO = "\x00"
_ANTES_DO_NUMERO = TD.LIGACAO | frozenset(("so", "somente", "apenas", "partir", "ha", "faz", "fazem", "cada"))
_CONTA = (("mais", "de"), ("menos", "de"), ("acima", "de"), ("abaixo", "de"), ("cerca", "de"), ("quase",), ("ate",))
_SO_CONTA = frozenset(("so", "somente", "apenas", "partir", "ha", "faz", "fazem", "ate"))   # não regem a medida: só contam («SÓ 2 KG DE PICANHA»)
_SEGUE_SAI = frozenset("de da do das dos".split())          # «4 KG DE PERU»: o «de» era do peso, e sem ele fica «PERU»
# o que vem depois do buraco do começo e não se sustenta sem o número; o resto fica («30 MIN NO FORNO» -> «NO FORNO», «R$ 5 O PACOTE» -> «O PACOTE»)
_SEGUE_QUEBRA = frozenset("e ou que nem mas com ate entre desde".split())
_DIA = frozenset("segunda terca quarta quinta sexta sabado domingo seg ter qua qui sex sab dom feira".split())
_FAIXA = frozenset("a e ou ate as ao aos".split())          # «DE 1 A 2 KG»: os dois números são uma medida só
_NAO_NOME = frozenset("so somente apenas hoje amanha agora aqui ja tambem".split())    # depois do buraco não vem nome: «PICANHA A ␀ SÓ HOJE»
_RE_SO_UNIDADE = re.compile(rf"(?:{_UNIDADES})$")


def _liga(w: str, conjunto=TD.LIGACAO) -> bool:
    fs = TD.fichas(w)
    return bool(fs) and all(f in conjunto for f in fs)


def _tem_algarismo(w: str) -> bool:
    return any(ch.isdigit() for ch in w)


def _marca_inteira(w: str) -> bool:
    return w.count("*") % 2 == 0 and w.count("~") % 2 == 0


def _buracos_fora_da_marca(txt: str) -> str:
    """22/12: o número destacado («*3* CORTES», «ARROZ *5 KG*») que sai não deixa a marcação vazia para trás. O buraco na ponta de
    um trecho marcado passa para fora dele: «*␀*» vira «␀», «*TOP ␀*» vira «*TOP* ␀». Marcação que já vinha torta não se mexe."""
    for c in "*~":
        if c not in txt or txt.count(c) % 2:
            continue
        ps = txt.split(c)
        for k in range(1, len(ps), 2):
            ws = ps[k].split()
            ini = 0
            while ini < len(ws) and ws[ini] == _BURACO:
                ini += 1
            fim = len(ws)
            while fim > ini and ws[fim - 1] == _BURACO:
                fim -= 1
            if ini == 0 and fim == len(ws):
                ps[k] = c + ps[k] + c                        # nenhum buraco na ponta: fica como estava
            else:
                meio = f"{c}{' '.join(ws[ini:fim])}{c}" if fim > ini else ""
                ps[k] = " " + " ".join([_BURACO] * ini + ([meio] if meio else []) + [_BURACO] * (len(ws) - fim)) + " "
        txt = "".join(ps)
    return txt


_SO_COM_NUMERO = (["vezes"], ["vez"], ["parcelas"], ["prestacoes"])          # contam: sem o número não dizem nada
_TROCA_POR = (["compre"], ["leve"], ["pague"], ["ganhe"], ["comprando"], ["pagando"])


def _fechar_buracos(parte: str) -> str:
    """O lugar de onde o número saiu, dentro de uma parte do texto. Se depois dele não vem um nome (acabou a parte, ou vem outra
    ligação), a ligação que vinha antes só existia por causa do número e sai junto: «ARROZ DE 5 KG» -> «ARROZ», «PICANHA POR R$ 9,99»
    -> «PICANHA». Se vem um nome, a ligação é dele e fica («OS 3 MELHORES CORTES» -> «OS MELHORES CORTES»); só a conta sai («MAIS DE
    500 CLIENTES» -> «CLIENTES»).
    22/12 (conferência da frente): a unidade que uma marcação separava do número sai com ele («*10%* OFF», «ARROZ *5* KG»); o
    número que ficou de uma faixa sai com o outro («PICANHA DE 1 A 2 KG» -> «PICANHA», antes «PICANHA DE 1»); e o buraco no COMEÇO
    leva o «de» que era da medida («4 KG DE PERU» -> «PERU», «3 HORAS DE FORNO» -> «FORNO»; «30 MIN NO FORNO» -> «NO FORNO»). A
    parte montada em volta da medida («A 5 KM DE VOCÊ», «2ª A SÁBADO», «3 EM 1», «DE 2 A 3 KG» com um número só) não tem conserto:
    volta vazia."""
    def solta(w: str) -> bool:
        return _marca_inteira(w) and bool(_RE_SOLTA.fullmatch("".join(TD.fichas(w))))
    cru, ws, k = parte.split(), [], 0
    while k < len(cru):                                     # os buracos seguidos e a unidade solta logo depois do buraco
        w, depois = cru[k], (cru[k + 1] if k + 1 < len(cru) else "")
        if ws and ws[-1] == _BURACO and (w == _BURACO or solta(w)):
            k += 1
        elif ws and ws[-1] == _BURACO and TD.fichas(w) in _SO_COM_NUMERO:
            k += 1                                          # 23/12: «EM ATÉ 3 VEZES» sem o número não é «EM VEZES»
        elif ws and ws[-1] == _BURACO and _marca_inteira(w) and solta(depois) and (
                (TD.fichas(w) == ["de"] and TD.fichas(depois) == ["desconto"]) or (TD.fichas(w) in (["o"], ["a"], ["por"]) and TD.fichas(depois) != ["desconto"])):
            k += 2                                          # «*10%* DE DESCONTO», «*R$ 39,90* O KG»
        else:
            ws.append(w)
            k += 1
    out, tirar_de = [], False
    for i, w in enumerate(ws):
        if w != _BURACO:
            if tirar_de and _liga(w, _SEGUE_SAI):
                tirar_de = False
                continue
            tirar_de = False
            out.append(w)
            continue
        segue = next((x for x in ws[i + 1:] if x != _BURACO), None)
        depois = ws[i + 2] if i + 2 < len(ws) else None
        if out and segue is not None and TD.fichas(out[-1]) in _TROCA_POR and TD.fichas(segue) in _TROCA_POR:
            return ""                                       # 23/12: «LEVE 3 PAGUE 2» sem os números não é «LEVE PAGUE»
        if segue is not None and _liga(segue, _FAIXA) and depois is not None and _tem_algarismo(depois):
            return ""                                       # «DE ␀ A 3 KG»: metade de uma faixa
        regia = False                                       # saiu uma preposição que regia a medida («A 5 KM», «EM 2 HORAS»)
        fim = tuple(f for x in out[-2:] for f in TD.fichas(x))
        for conta in _CONTA:
            if fim[-len(conta):] == conta and len(out) >= len(conta):
                del out[-len(conta):]
                break
        if segue is None or _liga(segue) or _liga(segue, _NAO_NOME):
            faixa = saiu = False
            while out:
                if _liga(out[-1], _ANTES_DO_NUMERO):
                    faixa, saiu = _liga(out[-1], _FAIXA), True
                    regia = regia or not _liga(out[-1], _SO_CONTA)
                elif faixa and _tem_algarismo(out[-1]):
                    faixa = False                           # «DE 1 A ␀»: o número que ficou era da mesma medida
                elif saiu and _RE_SO_UNIDADE.fullmatch("".join(TD.fichas(out[-1]))) and not (len(out) >= 2 and _tem_algarismo(out[-2])):
                    faixa = False                           # «PICANHA O KG POR ␀»: a unidade era do preço («ARROZ 5 KG POR ␀» fica «ARROZ 5 KG»)
                else:
                    break
                out.pop()
        if not out and segue is not None and _liga(segue):
            if _liga(segue, _SEGUE_SAI) and not regia:
                tirar_de = True
            elif _liga(segue, _SEGUE_QUEBRA) or (depois is not None and (_tem_algarismo(depois) or (_liga(segue, _FAIXA) and _liga(depois, _DIA)))):
                return ""                                   # «2ª A SÁBADO», «3 EM 1», «10% E MAIS»: o que sobra dependia do número
    return " ".join(out)


def fechar(com_buracos: str, era: str) -> str:
    """22/12: o fechamento único do texto de onde saiu número ou preço (`_limpar` daqui e `preco_proibido._sem_preco`). `com_buracos`
    é o texto com `_BURACO` no lugar de cada um. Fecha os buracos parte por parte, tira a parte que ficou vazia (e a vizinha que
    só dizia a unidade dela: «PICANHA|R$ 39,90|O KG» -> «PICANHA»), arruma a marcação do kit e passa o que sobra pela conferência
    única (`texto_dito.bem_formado`): se não é frase limpa, volta vazio."""
    cacos = TD._SEPARA_GUARDA.split(_buracos_fora_da_marca(com_buracos))
    # o separador volta como o diretor escreveu: o espaço em volta do buraco não entra nele («A|R$ 5 B» ficava «A| B») e a quebra
    # de linha não vira espaço («A\n3 B» ficava «A B», uma linha só)
    do_diretor = TD._SEPARA_GUARDA.findall(era)
    if len(do_diretor) != len(cacos) // 2:
        do_diretor = ["\n" if "\n" in x else re.sub(r"[ \t]{2,}", " ", x) for x in cacos[1::2]]    # (o número que atravessava uma quebra)
    partes = [[do_diretor[i // 2 - 1] if i else "", _fechar_buracos(cacos[i]), _BURACO in cacos[i]] for i in range(0, len(cacos), 2)]
    vazia = [not any(ch.isalnum() for ch in parte) for _sep, parte, _b in partes]           # «09/12 · X» sem a data: a barra não fica
    ficam = [(sep, parte) for k, (sep, parte, buraco) in enumerate(partes)
             if not vazia[k] and (buraco or _diz_algo(parte) or not ((k > 0 and vazia[k - 1] and partes[k - 1][2]) or (k + 1 < len(partes) and vazia[k + 1] and partes[k + 1][2])))]
    novo = "".join((sep if k else "") + parte for k, (sep, parte) in enumerate(ficam))
    novo = re.sub(r"[ \t]{2,}", " ", re.sub(r"^[\s·|\-–—:,/=+]+|[\s·|\-–—:,/=+]+$", "", novo)).strip()
    novo = TD.marcas_fechadas(novo, era)
    # 23/12: a promoção com dois números («LEVE 3, PAGUE 2», «LEVE 3|PAGUE 2») e o parcelamento só existem com eles
    verbos = {f for f in TD.fichas(novo) if [f] in _TROCA_POR}
    if len(verbos) > 1 or TD.fichas(novo) in (["parcele"], ["divida"], ["parcelado"]):
        return ""
    return novo if novo and TD.bem_formado(novo, era) else ""     # («LEVE PAGUE» não se detecta; «TUDO», «ARROZ KG», «ABERTO H», sim)


def _limpar(txt: str, ditos: set[float]) -> tuple[str, list[str]]:
    tirados = []

    def troca(m):
        tok = m.group("num")
        v = _valor(tok)
        if v is None or v in ditos:
            return m.group(0)
        tirados.append(tok.strip())
        return f" {_BURACO} "
    sem_marca = txt.replace("*", "").replace("~", "")
    if sem_marca != txt and len(_RE_NUM_INTEIRO.findall(sem_marca)) < len(_RE_NUM_INTEIRO.findall(txt)):
        novo = _RE_NUM_INTEIRO.sub(troca, sem_marca)         # «R$ *39*,90»: o destaque parte o número no meio; ele é julgado inteiro
    else:
        novo = _RE_NUM_INTEIRO.sub(troca, txt)
    if not tirados:
        return txt, tirados                                  # nada saiu: o texto fica como estava, letra por letra
    return fechar(novo, txt), tirados


_PRECO_PARTIDO = re.compile(r"(?<![\d,.])(\d{1,4})\s*(?:reais|real)?\s*(?:e|com|v[ií]rgula)?\s+[,.]?(\d{2})(?!\d|[,.]\d)", re.I)
_SO_LIGACAO = frozenset(("o", "a", "os", "as", "de", "do", "da", "por", "kg", "quilo", "quilos", "reais", "real", "cada", "un", "unidade", "so",
                         "apenas", "em", "no", "na", "e", "l", "g", "ml", "litro", "litros", "r", "ou", "com", "ao"))


def _precos_ditos(texto: str) -> set[float]:
    """21/12 (Super Kal do açougue: o cartão «R$ 34,99 O KG» virou «O KG»): o preço falado chega da transcrição partido («por 34 99kg»,
    «34 e 99», «trinta e quatro e noventa e nove»). O inteiro seguido de dois algarismos também vale como o preço com centavos."""
    out: set[float] = set()
    t = F._sem_acento(texto or "")
    for a, b in _PRECO_PARTIDO.findall(t):
        out.add(round(float(f"{int(a)}.{b}"), 4))
    from motor.etapas.ouvido_cerebro import valores              # 22/12: «49 centavos» dito é «R$ 0,49» na tela (o título saía do filme)
    out |= {round(v, 4) for v in valores(texto or "")}
    toks = [(w, 0.0) for w in re.findall(r"[\w,.]+", t)]
    try:
        seq = F._numeros(toks)
    except Exception:  # noqa: BLE001 - sem ler os números por extenso, valem os algarismos
        seq = []
    for i, (tipo, v, _t, dec) in enumerate(seq):
        if tipo != "num" or dec or v != int(v) or v <= 0:
            continue
        j = i + 1
        if j < len(seq) and seq[j][0] in ("e", "com", "reais", "real", "virgula"):
            j += 1
        if j < len(seq) and seq[j][0] == "num" and not seq[j][3] and seq[j][1] == int(seq[j][1]) and 0 < seq[j][1] < 100:
            out.add(round(v + seq[j][1] / 100.0, 4))
    return out


_INTEIRO_DE_PRECO = re.compile(r"(R\$\s*)?(?<![\d,.])(\d{1,4})(?!\d|[,.]\d)(\s*(?:reais|real)\b)?", re.I)


def _precos_cortados(texto: str) -> dict[int, str]:
    """21/12 (batida de loja do Super Kal: a fala diz «61 99» e o cartão saiu «SÓ 61 REAIS», um preço menor que o da loja): o inteiro que a
    fala SEMPRE diz com os mesmos centavos -> o preço completo («61,99»). Inteiro dito também sozinho, ou com centavos diferentes, fica fora."""
    t = F._sem_acento(texto or "")
    cent: dict[int, set[str]] = {}
    for a, b in _PRECO_PARTIDO.findall(t) + re.findall(r"(?<![\d,.])(\d{1,4}),(\d{2})(?!\d|[,.]\d)", t):
        cent.setdefault(int(a), set()).add(b)
    out = {}
    for a, bs in cent.items():
        b = next(iter(bs))
        if len(bs) != 1 or b == "00":
            continue
        todas = len(re.findall(rf"(?<![\d,.]){a}(?!\d)", t))
        com = len(re.findall(rf"(?<![\d,.]){a}(?:\s*(?:reais|real))?(?:\s*(?:e|com|virgula))?\s*[,.]?\s*{b}(?!\d|[,.]\d)", t))
        if todas and todas == com:
            out[a] = f"{a},{b}"
    return out


def _completar(txt: str, cortados: dict[int, str]) -> tuple[str, list[str]]:
    """O preço inteiro da tela («R$ 61», «61 REAIS») ganha os centavos que a fala diz. Só com marca de preço (R$ ou «reais»)."""
    feitos = []

    def troca(m):
        rs, num, reais = m.group(1), m.group(2), m.group(3)
        cheio = cortados.get(int(num))
        if not cheio or not (rs or reais):
            return m.group(0)
        feitos.append(f"{num} -> {cheio}")
        return f"{rs or ''}{cheio}{reais or ''}"
    return (_INTEIRO_DE_PRECO.sub(troca, txt), feitos) if cortados else (txt, feitos)


def _diz_algo(texto: str) -> bool:
    """O que sobrou depois de tirar o número ainda diz alguma coisa? «O KG», «POR», «CADA» não dizem."""
    return any(w not in _SO_LIGACAO for w in re.findall(r"[a-z0-9]+", F._sem_acento(texto or "").lower()))


def aplicar(edl: dict, pedido: str = "") -> list[str]:
    ditos = _valores_de_texto(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or []))
    ditos |= _valores_de_texto(pedido)
    for t in re.findall(r"\d+(?:[.,]\d+)*", pedido or ""):
        v = _valor(t)
        if v is not None:
            ditos.add(v)
    for t in re.findall(r"\d+(?:[.,]\d+)*", " ".join(str(v.get("texto") or "") for v in edl.get("voz") or [])):
        v = _valor(t)
        if v is not None:
            ditos.add(v)
    ditos |= _precos_ditos(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or []))
    ditos |= _precos_ditos(pedido)
    cortados = _precos_cortados(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or []))
    notas, vazias, completos = [], [], []
    camadas = [("motion", m, m.get("props") if isinstance(m.get("props"), dict) else None) for m in edl.get("motion") or []]
    camadas += [("efeitos", e, e.get("props") if isinstance(e.get("props"), dict) else e) for e in edl.get("efeitos") or []]
    for lista, m, pr in camadas:
        if pr is None or any(s in str(m.get("modelo") or m.get("efeito") or "") for s in SEM_TEXTO_DE_TELA):
            continue
        sobrou_texto = False
        mexeu = False
        for k in CHAVES_TEXTO:
            v = pr.get(k)
            if isinstance(v, str) and v.strip():
                v2, comp = _completar(v, cortados)
                if comp:
                    completos.append(f"{m.get('id')}: «{v}» -> «{v2}» (a fala diz o preço com os centavos)")
                    pr[k] = v = v2
                novo, tir = _limpar(v, ditos)
                if tir and not _diz_algo(novo):
                    novo = ""                              # «R$ 34,99 O KG» sem o preço seria «O KG»: a camada sai inteira
                if tir:
                    pr[k] = novo
                    mexeu = True
                    notas.append(f"{m.get('id')}: «{v}» -> «{novo}» (número que a fala e o pedido não dizem: {', '.join(tir)})")
                sobrou_texto = sobrou_texto or bool(pr[k].strip())
            elif isinstance(v, list):
                nl, mexeu_aqui = [], False
                for x in v:
                    if isinstance(x, str):
                        x2, comp = _completar(x, cortados)
                        if comp:
                            completos.append(f"{m.get('id')}: «{x}» -> «{x2}» (a fala diz o preço com os centavos)")
                            x = x2
                        novo, tir = _limpar(x, ditos)
                        if tir and not _diz_algo(novo):
                            novo = ""
                        if tir:
                            mexeu = mexeu_aqui = True
                            notas.append(f"{m.get('id')}: «{x}» -> «{novo}» (número que a fala e o pedido não dizem: {', '.join(tir)})")
                        if novo.strip():
                            nl.append(novo)
                    else:
                        nl.append(x)
                # 22/12 (conferência da frente): as linhas são uma frase só. A que saiu não deixa a de cima pendurada («PICANHA COM» /
                # «*10%* OFF» ficava «PICANHA COM» no fecho): o que sobra das linhas juntas passa pela mesma conferência
                fica, era = " ".join(x for x in nl if isinstance(x, str)), " ".join(x for x in v if isinstance(x, str))
                if mexeu_aqui and fica.strip() and not TD.bem_formado(fica, era):
                    notas.append(f"{m.get('id')}: «{fica}» saiu inteiro (sem o número, as linhas que sobravam não eram uma frase inteira)")
                    nl = [x for x in nl if not isinstance(x, str)]
                if k == "cta" and mexeu_aqui and v and not nl and lista == "motion" and str(m.get("modelo") or "").startswith("fecho"):
                    # o fecho fica (é o convite e a logo). Sem `cta` o kit desenha o apoio solto no alto do quadro: entra o nome da
                    # marca ou o convite que não afirma nada, como a régua do texto dito já faz
                    marca = (edl.get("origem") or {}).get("marca") if isinstance(edl.get("origem"), dict) else None
                    marca = str(marca.get("nome") or "").strip() if isinstance(marca, dict) else ""
                    nl = [f"*{marca.upper()}*"] if marca else list(TD.CONVITE_NEUTRO)
                    notas.append(f"{m.get('id')}: o convite do fecho virou «{' '.join(nl).replace('*', '')}»")
                pr[k] = nl
                sobrou_texto = sobrou_texto or any(str(x).strip() for x in nl)
        if mexeu and not sobrou_texto and lista == "motion" and m.get("modelo") in COM_DESENHO:
            for k in CHAVES_TEXTO:                         # 22/12 (revisão): sai a legendinha, a foto ou a seta fica
                if k in pr and not pr[k]:
                    pr.pop(k)
            notas.append(f"{m.get('id')}: o recado saiu e a figura ficou")
        elif mexeu and not sobrou_texto:
            vazias.append((lista, m))
    for lista, m in vazias:
        if lista == "motion":
            CAM.tirar(edl, m)                              # 22/12 (revisão): o som da camada sai com ela
        else:
            edl[lista] = [x for x in edl.get(lista) or [] if x is not m]
        notas.append(f"{m.get('id')}: a camada ficou sem texto e saiu")
    if notas:
        o = edl.setdefault("origem", {})
        o["numero_sem_fonte"] = notas[:12]
        q = edl.setdefault("qa", {})
        riscos = q.get("riscos") if isinstance(q.get("riscos"), list) else []
        q["riscos"] = riscos + [f"NÚMERO SEM FONTE TIRADO DA TELA: {n}" for n in notas[:6]]
    if completos:
        edl.setdefault("origem", {})["preco_completado"] = completos[:12]
    return notas + completos
