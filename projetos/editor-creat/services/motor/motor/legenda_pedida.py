"""30/12 (prova real): como o dono pediu a legenda: quantas palavras por bloco e que tipo de letra.

O pedido dizia «2 a 4 palavras por bloco» e «sans-serif bold, ex: Montserrat ExtraBold»; o filme saiu com blocos de 6 palavras parados por 3 s e
a palavra-chave em letra cursiva fina. O diretor lê o pedido, mas quem escolhe o modelo da legenda é a linguagem do filme, que não o lia.

- `ler(texto)` (o pedido do começo) e `ler_ajuste(texto)`: {"palavras": [min, max] | None, "fonte": id do corte | None, "reta": bool} ou None (o texto não fala disso). Só conta o que está
  dito DA legenda: a letra do título, a letra da música e as palavras do cartão são outra coisa;
- `mexe_na_letra(texto)`: o ajuste quer outra letra na legenda sem dizer qual («quero a legenda cursiva»): aí quem decide é o diretor;
- `aplicar(edl, v)`: NO LUGAR. Pedido de letra troca o modelo e o corte; pedido só do tamanho do bloco não mexe no estilo;
- `atende(edl, v)`: a legenda do filme é a que ele pediu?
Funções puras. Quem chama: pedido (ler, registrar, atende, reaplicar), direcao (pedido_para_resolver, aplicar_no_edl), resolvedor._telas_do_pedido.
"""
from __future__ import annotations

import re

from motor.telas_pedidas import _n

ID = "legenda_do_pedido"
_LEGENDA = re.compile(r"\b(?:legendas?|legendad\w+|subtitulos?|captions?)\b")
_LETRA = re.compile(r"\b(?:fontes?|letras?|tipografia)\b")
# o que também tem letra e palavra num pedido, e não é a legenda. Os de `_OUTRO` seguem donos das orações seguintes («no título, fonte Anton, bem
# grossa»); os de `_CITADO` só da própria («destaque no preço em amarelo»)
_OUTRO = re.compile(r"\b(?:titulo\w*|gancho|abertura|capa|cart(?:ao|oes|az)|cards?|placas?|paine[li]s?|tarja\w*|chips?|selos?|music\w+|trilha|cancao|fecho|"
                    r"encerramento|cta|logo\w*|arte|banner|bio|post|descricao|calendario\w*|relogio\w*|coracao|barra|placar|contador|etiqueta\w*|rotulo\w*|letreiro\w*|"
                    r"avisos?|quadros?|faixas?|convites?|cupo[nm]\w*|cardapio\w*|assinatura|chamada|frases?|lista\w*|elementos?|animac\w+)\b")
_CITADO = re.compile(r"\b(?:precos?|valor\w*|nomes?|marca|datas?|horarios?|textos?|enderecos?|telefones?|numeros?|promoc\w+|ofertas?|@|arroba|redes)\b")
# na frase que não nomeia a legenda, qualquer «no/do X» diz que a letra é de X («no aviso usa letra bold», «a letra do cardápio»)
_DE_OUTRO_LUGAR = re.compile(r"\b(?:n[oa]s?|d[oa]s?|dess[ea]s?|dest[ea]s?|ness[ea]s?|nest[ea]s?)\s+(?!(?:maximo|minimo|video|filme|reel|tela|fala|bloco|vez|estilo|tipo|comeco|fim|geral|"
                             r"mesm[oa]|the)\b)\w+")
_NUM = {"uma": 1, "um": 1, "duas": 2, "dois": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}
_D = r"(\d|uma|duas|dois|tres|quatro|cinco|seis)"
_BLOCO = re.compile(rf"\b{_D}\s*(?:(?:a|ate|ou|e|-|–)\s*{_D}\s*)?palavras?\s+(?:por|em cada|de cada|a cada)\s+(?:bloco|vez|tela|linha|pagina|quadro|legenda)\b")
_MAXIMO = re.compile(rf"\b(?:ate|no maximo|maximo(?: de)?|(?:nao|nunca|sem)\s+(?:\w+\s+){{0,2}}mais\s+(?:de|que|do que))\s+{_D}\s+palavras?\b")
_SOLTO = re.compile(rf"\b(?:com|de|em blocos de|tenha|tendo)\s+{_D}\s*(?:(?:a|ate|ou)\s*{_D}\s*)?palavras\b")      # só com a legenda na mesma oração
_RETA = re.compile(r"\bsans\b|\bsem serifa\b|\breta\b|\bde forma\b")
_FORTE = re.compile(r"(?<!\bpalavra )(?<!\bpalavras )\b(?:bold|extrabold|negrito|gross[ao]s?|black|fortes?|encorpad\w+)\b")
_CURVA = re.compile(r"\b(?:cursiva|manuscrita|serifad\w+|com serifa|a mao|caligraf\w+|fin[ao]s?|delicad\w+)\b")
_NEGA = re.compile(r"\b(?:sem|nao|nada de|nunca|evit\w+)\s+(?:\w+\s+){0,3}$")
# (como ele escreve, o corte da casa). «The Bold Font» é paga: entra a mais parecida que a casa tem
_FONTES = (("montserrat", "montserrat_black"), ("the bold font", "montserrat_black"), ("poppins", "poppins_extra"), ("bebas", "bebas"), ("anton", "anton"),
           ("oswald", "oswald"), ("league gothic", "league_gothic"), ("archivo", "archivo_black"), ("inter", "inter_black"), ("outfit", "outfit"),
           ("rubik", "rubik_black"), ("nunito", "nunito_black"), ("fredoka", "fredoka"), ("lilita", "lilita"))
_COMUNS = ("inter", "outfit", "archivo")                   # também são time, roupa e arquivo: só logo depois de quem fala de fonte
_CHAMA_FONTE = r"(?:fontes?|letras?|tipografia|em|com|usa\w*|use|usando|tipo|estilo|ex|exemplo|como|ou)[:\s]+(?:(?:a|o|na|no)\s+)?"
_EXEMPLO = re.compile(r"^[\s(]*(?:ex|exemplo|por exemplo|tipo|como|ou|estilo)\b")
PADRAO_RETA = "montserrat_black"
RETAS = ("impacto", "grotesca", "cartaz", "arredondada")
# o corpo em que 3 palavras comuns cabem em até 2 linhas, por classe de largura da letra
_CORPO = {"impacto": 98, "cartaz": 90, "arredondada": 82}
CORPO = 76                                                # as grotescas largas (Montserrat, Poppins, Inter)
MARCA = "pedido"
POR_PAGINA = {"legenda": 3, "legenda_adesivo": 3, "legenda_cinetica": 5, "legenda_cinema": 6}      # o que o overlay usa sem o campo no estilo


def _fonte_em(o: str, falou_de_letra: bool) -> tuple[str, int] | None:
    achadas = []
    for nome, corte in _FONTES:
        solta = falou_de_letra and nome not in _COMUNS
        m = re.search(rf"\b{nome}\b" if solta else rf"\b{_CHAMA_FONTE}{nome}\b", o)
        if m and not _NEGA.search(o[:m.start()]):
            achadas.append((m.start(), corte))
    return (min(achadas)[1], min(achadas)[0]) if achadas else None


def _oracoes(texto: str) -> list[tuple[str, bool]]:
    """[(oração, tem a palavra «legenda»)] só do que fala da legenda. A oração que nomeia outra coisa da tela (título, música, cartão) leva junto as
    seguintes, até a legenda ser nomeada de novo. Na seção «LEGENDAS:» de um pedido em tópicos, os tópicos são da legenda; em texto corrido, a
    frase logo depois da que fala da legenda também é, se fala de letra ou de palavras por bloco e não nomeia outra coisa."""
    out, secao, antes = [], False, False
    for crua in re.split(r"\n+", str(texto or "")):
        linha = _n(crua).strip()
        if not linha:
            continue
        item = bool(re.match(r"[-*•]\s", linha))
        titulo = not item and (bool(re.match(r"(?:\d+[.)]|#+|\*\*)", linha)) or linha.endswith(":"))
        if titulo:
            secao = bool(_LEGENDA.search(linha))
        elif not item:
            secao = False
        herda = secao and item
        for frase in re.split(r"[.;!?](?:\s+|$)", linha):
            if not frase.strip():
                continue
            continua = antes and not _OUTRO.search(frase) and not _CITADO.search(frase) and not _DE_OUTRO_LUGAR.search(frase) and (_LETRA.search(frase) or _BLOCO.search(frase) or _MAXIMO.search(frase))
            dono, antes = ("legenda" if herda or continua else None), False
            for o in re.split(r",(?!\d)|\bmas\b", frase):
                leg, m = _LEGENDA.search(o), _OUTRO.search(o)
                if leg and m and m.start() > leg.start():
                    out.append((o[:m.start()], True))      # «legenda no vídeo e um cartão com 2 palavras por linha»: só a parte da legenda
                    dono, antes = "outro", True
                    continue
                if leg:
                    o, dono = o[leg.start():] if m else o, "legenda"      # «o título em Bebas e a legenda em Anton»
                elif m:
                    dono = "outro"
                elif _CITADO.search(o):
                    continue
                if dono == "legenda":
                    out.append((o, bool(leg)))
                    antes = True
    return out


def _v(x: str) -> int:
    return int(x) if x.isdigit() else _NUM[x]


def _ler(oracoes: list[tuple[str, bool]]) -> dict | None:
    palavras, fonte, reta, letra_antes = None, None, False, False
    for o, tem in oracoes:
        solta = lambda m: m is not None and not _NEGA.search(o[:m.start()])          # noqa: E731, B023
        if palavras is None:
            if m := _MAXIMO.search(o):
                palavras = [1, _v(m.group(1))]
            elif solta(m := _BLOCO.search(o)) or (tem and solta(m := _SOLTO.search(o))):
                a, b = _v(m.group(1)), _v(m.group(2) or m.group(1))
                palavras = [a, b] if a <= b else None
            if palavras and not 1 <= palavras[1] <= 8:
                palavras = None
        letra = bool(_LETRA.search(o)) or (letra_antes and bool(_EXEMPLO.search(o)))
        letra_antes = letra
        if fonte is None and (letra or tem) and (f := _fonte_em(o, letra)):
            fonte = f[0]
        if letra or (tem and _RETA.search(o)):             # «forte» sozinho é da música
            reta = reta or (not _CURVA.search(o) and (solta(_RETA.search(o)) or solta(_FORTE.search(o))))
    if palavras is None and fonte is None and not reta:
        return None
    return {"palavras": palavras, "fonte": fonte, "reta": bool(reta)}


def ler(texto: str | None) -> dict | None:
    """O pedido do começo."""
    return _ler(_oracoes(texto or ""))


# ---------------------------------------------------------------- o ajuste
# Três rodadas de revisão acharam, cada uma, frases novas que o leitor do começo entendia ao contrário («a legenda está com 6 palavras por bloco, quero
# no máximo 3» virava 6). O ajuste só muda a regra com VERBO DE PEDIDO seguido do valor; qualquer outra frase mantém o que já valia.
_POE = r"quero|queria|prefiro|coloc\w+|poe|ponha|bota\w*|usa|use|usar|faz|faca|deixa|deixe|precisa\w*|tem que"
_TROCA = r"muda|mude|mudar|troca|troque|trocar|passa|passe|diminu\w+|reduz\w*|aument\w+"      # o que vem logo depois destes é o que ele quer tirar
_PEDE = re.compile(rf"\b(?:{_POE}|{_TROCA})\b|^\s*(?:a\s+)?legendas?\s+(?:com|em|de)\b")
_LARGA = re.compile(r"\b(?:para|pare|deixa|deixe|chega|cansei|nada)\s+de\b")
_PARA = re.compile(r"\b(?:para|pra|pro|por|pel[ao])\b(?!\s+(?:de|bloco|vez|tela|linha|pagina|quadro|legenda|favor)\b)")
_MENOS_DE = re.compile(rf"\bmenos (?:de|que|do que)\s+{_D}\s+palavras?\b")
_NOMES = "|".join(sorted((n for n, _ in _FONTES), key=len, reverse=True))
_TEM_VALOR = re.compile(rf"\b(?:{_NOMES}|{_D[1:-1]})\b")
# sem a palavra «legenda», só a frase inteira que não pode ser de outra coisa: «quero outra letra», «troca a fonte de Montserrat para Poppins»
_SO_A_LETRA = re.compile(rf"\s*(?:(?:{_POE}|muda|mude|troca|troque)\s+)(?:(?:a|outra|nova|uma|de)\s+)*(?:letra|fonte)\s*"
                         rf"(?:(?:(?:de|do|da)\s+)?(?:{_NOMES})(?:\s+\w*bold)?\s*)?(?:(?:para|pra|por|pela)\s+(?:a\s+)?(?:{_NOMES})(?:\s+\w*bold)?\s*)?")
_SO_O_NUMERO = re.compile(rf"^\s*(?:(?:so|apenas|ate|no maximo|maximo|com|de)\s+)*{_D}(?:\s*(?:a|ate|ou)\s*{_D})?\s*(?:palavras?)?\s*(?:por\s+(?:bloco|vez|tela|linha))?\s*$")
_CURVA_PEDIDA = re.compile(rf"^(?:\s+(?!sem\b|nao\b)\w+){{0,5}}?\s+{_CURVA.pattern}")
_SEM_CURVA = re.compile(rf"\b(?:sem|nao quero|tir\w+|remov\w+)\s+(?:\w+\s+){{0,3}}?(?:legendas?|letras?|fontes?)\s+(?:\w+\s+){{0,1}}?{_CURVA.pattern}")
_OUTRA_LETRA = re.compile(r"^\s+(?:(?:a|o|uma|um|de)\s+)*(?:(?:outr[ao]|nov[ao])\s+(?:letra|fonte|tipografia|(?:tipo|modelo|estilo)\s+de\s+(?:letra|fonte|legenda))"
                          r"|(?:letra|fonte|tipografia|(?:tipo|modelo|estilo)\s+d[ea]\s+(?:letra|fonte|legenda)))(?:\s+(?:d[ao]s?|n[ao]s?)\s+(?:legendas?|video|filme))?\s*$")


def _do_ajuste(texto: str | None) -> list[str]:
    """As orações do ajuste que podem ser da legenda: da que a nomeia em diante, até nomear outra coisa. Sem a palavra «legenda» não há como saber de
    que letra ele fala («coloca o pix em letra bold»): só valem as palavras por bloco e a frase que é inteira sobre a letra."""
    n = _n(texto)
    os_ = [o for o in re.split(r"[.;!?\n]|,(?!\d)|\bmas\b", n) if o.strip()]
    if not _LEGENDA.search(n):
        if _OUTRO.search(n) or _CITADO.search(n):
            return []
        bloco = any(_BLOCO.search(o) for o in os_)
        return [o for o in os_ if _SO_A_LETRA.fullmatch(o) or _SEM_CURVA.fullmatch(o.strip()) or (bloco and (_BLOCO.search(o) or _so_numero(o)))]
    out, dentro = [], False
    for o in os_:
        leg, m = _LEGENDA.search(o), _OUTRO.search(o) or _CITADO.search(o)
        if leg and m:
            # «usa Anton na legenda e Bebas no título»: a metade de cada um
            partes = [x for x in re.split(r"\be\b", o) if _LEGENDA.search(x) and not _OUTRO.search(x) and not _CITADO.search(x)]
            out += partes
            dentro = False
        elif leg:
            out.append(o)
            dentro = True
        elif m or _DE_OUTRO_LUGAR.search(o):
            dentro = False
        elif dentro:
            out.append(o)
    return out


def _so_numero(o: str) -> bool:
    m = _PEDE.search(o)
    return bool(m and _SO_O_NUMERO.search(o[m.end():]))


def _valor_pedido(o: str) -> str | None:
    """O que ele pede nesta oração. Depois de «quero/coloca/usa», o que vem em seguida; com «para/pela», o que vem depois dele; «troca/muda/diminui»
    sem «para» só diz o que sai."""
    if _LARGA.search(o):
        return None
    m = _PEDE.search(o)
    if not m or re.search(r"\b(?:nao|nunca|sem)\s+(?:\w+\s+){0,2}$", o[:m.start()]):
        return None
    resto = o[m.end():] if _LEGENDA.search(m.group(0)) is None else " com" + o[m.end():]
    troca = bool(re.fullmatch(_TROCA, m.group(0).strip()))
    if (para := _PARA.search(resto)) and (troca or _TEM_VALOR.search(resto[para.end():])):
        return resto[para.end():]
    if troca:
        return None
    return resto[:para.start()] if para else resto         # «usa Poppins na legenda pra ficar mais legível»: o valor vem antes do motivo


def ler_ajuste(texto: str | None) -> dict | None:
    palavras = fonte = None
    reta = falou_de_bloco = False
    for o in _do_ajuste(texto):
        bloco = _BLOCO.search(o) or _SOLTO.search(o) or _MAXIMO.search(o)
        if _SEM_CURVA.search(o):                           # reclamar da cursiva é pedir letra reta
            reta = True
        x = _valor_pedido(o)
        if x is not None:
            m = _MAXIMO.search(x)
            b = None if m else _BLOCO.search(x) or _SOLTO.search(x) or (_SO_O_NUMERO.search(x) if bloco or falou_de_bloco else None)
            if q := _MENOS_DE.search(x):
                palavras = [1, max(1, _v(q.group(1)) - 1)]
            elif m:
                palavras = [1, _v(m.group(1))]
            elif b and not _NEGA.search(x[:b.start()]):
                lo, hi = _v(b.group(1)), _v(b.group(2) or b.group(1))
                palavras = [1, hi] if re.search(r"\b(?:no maximo|maximo|ate)\b", x[:b.end()]) else [lo, hi] if lo <= hi else palavras
            cita = [(q.start(), c) for nome, c in _FONTES
                    if (q := re.search(rf"\b{_CHAMA_FONTE}{nome}\b" if nome in _COMUNS else rf"\b{nome}\b", " em " + x)) and not _NEGA.search((" em " + x)[:q.start()])]
            fonte = min(cita)[1] if cita else fonte
            for rx in (_RETA, _FORTE):
                q = rx.search(x)
                reta = reta or bool(q and _LETRA.search(o) and not _CURVA.search(x) and not _NEGA.search(x[:q.start()]))
        falou_de_bloco = falou_de_bloco or bool(bloco)
    if palavras and not 1 <= palavras[1] <= 8:
        palavras = None
    return {"palavras": palavras, "fonte": fonte, "reta": reta} if palavras or fonte or reta else None


def mexe_na_letra(texto: str | None) -> bool:
    """«quero a legenda cursiva», «troca a fonte»: o dono quer outra letra e não diz qual conferir. Daí em diante quem escolhe é o diretor."""
    if ler_ajuste(texto) is not None:
        return False
    for o in _do_ajuste(texto):
        m = None if _LARGA.search(o) else _PEDE.search(o)
        if not m or re.match(r"\s*(?:diminu|reduz|aument)", m.group(0)) or re.search(r"\b(?:nao|nunca|sem)\s+(?:\w+\s+){0,2}$", o[:m.start()]):
            continue                                       # tamanho não é outra letra
        if _OUTRA_LETRA.search(o[m.end():]) or (_CURVA_PEDIDA.search(o[m.end():]) and (_LETRA.search(o) or _LEGENDA.search(o))):
            return True
    return False


def juntar(antes: dict | None, novo: dict) -> dict:
    """O ajuste diz uma parte («5 palavras por bloco»): o resto do que ele já tinha pedido continua."""
    a = antes or {}
    letra = novo.get("fonte") or novo.get("reta")
    return {"palavras": novo.get("palavras") or a.get("palavras"), "fonte": novo.get("fonte") if letra else a.get("fonte"), "reta": bool(novo.get("reta") if letra else a.get("reta"))}


def rotulo(v: dict) -> str:
    ps = []
    if v.get("palavras"):
        a, b = v["palavras"]
        ps.append(f"{a} a {b} palavras por vez" if a != b else f"{a} palavra{'s' if a > 1 else ''} por vez")
    if v.get("fonte") or v.get("reta"):
        nome = (_cortes().get(v.get("fonte") or "") or {}).get("familia")
        ps.append("letra reta e forte" + (f" ({nome})" if nome else ""))
    return "Legenda com " + " e ".join(ps)


def item(v: dict) -> dict:
    return {"id": ID, "texto": rotulo(v), "tipo": "restricao", "campo": "legenda", "possivel": True, "valor": v}


def itens(texto: str | None, ajuste: bool = False) -> list[dict]:
    v = ler_ajuste(texto) if ajuste else ler(texto)
    return [item(v)] if v else []


def _cortes() -> dict:
    from motor.etapas.montagem import texto_caixas as TC
    return TC.cortes()


def _estilo(lg: dict) -> tuple[str, dict]:
    modelo = str(lg.get("modelo") or "legenda")
    ac = lg.get("acervo") if isinstance(lg.get("acervo"), dict) else {}
    return modelo, dict(ac.get("props") or {}) if ac.get("modelo") in (None, modelo) else {}


def por_pagina(v: dict, atual: int) -> int:
    """O bloco do estilo, se já cabe no que ele pediu; senão, o do pedido."""
    ps = v.get("palavras")
    return atual if not ps or ps[0] <= atual <= ps[1] else _bloco(v)


def _bloco(v: dict) -> int:
    a, b = v.get("palavras") or (1, 3)
    return b if a == b else max(a, min(b, 3))


def _letra_ok(modelo: str, props: dict, v: dict) -> bool:
    if not v.get("fonte") and not v.get("reta"):
        return True
    if modelo not in ("legenda", "legenda_adesivo"):       # a cinética e a de cinema misturam letras no desenho delas
        return False
    fonte = props.get("fonte") or ("anton" if modelo == "legenda" else "lilita")
    chave = props.get("fonteChave") or fonte
    if v.get("fonte") in _cortes():
        return fonte == chave == v["fonte"]
    return all((_cortes().get(f) or {}).get("classe") in RETAS for f in (fonte, chave))


def aplicar(edl: dict, v: dict | None) -> bool:
    """NO LUGAR. False: nada a fazer (sem pedido ou filme sem legenda)."""
    lg = edl.get("legendas")
    if not isinstance(v, dict) or not isinstance(lg, dict) or not lg.get("palavras"):
        return False
    edl.setdefault("origem", {})["legenda_do_dono"] = dict(v)
    modelo, antes = _estilo(lg)
    ac = dict(lg.get("acervo") or {})
    if _letra_ok(modelo, antes, v) and modelo in POR_PAGINA:
        if v.get("palavras") and not v["palavras"][0] <= int(antes.get("porPagina") or POR_PAGINA[modelo]) <= v["palavras"][1]:
            lg["acervo"] = {**ac, "id": ac.get("id") or MARCA, "modelo": modelo, "props": {**antes, "porPagina": _bloco(v)}}
        return True
    cortes = _cortes()
    fonte = v["fonte"] if v.get("fonte") in cortes else PADRAO_RETA
    base = antes if modelo == "legenda" else {k: x for k, x in antes.items() if k in ("corChave",)}
    props = {k: x for k, x in base.items() if k not in ("fonteChave", "inclinar", "largura", "espaco") and (k != "tamanho" or antes.get("fonte") == fonte)}
    props.update(fonte=fonte, tamanho=props.get("tamanho") or _CORPO.get((cortes.get(fonte) or {}).get("classe"), CORPO), porPagina=_bloco(v), largura=0.8)
    if not props.get("corContorno"):
        props.update(corContorno="#0B0D12", contorno=0.125)
    lg["modelo"] = "legenda"
    lg.pop("letras", None)
    lg["acervo"] = {"id": MARCA, "modelo": "legenda", "props": props}
    return True


def atende(edl: dict, v: dict) -> bool | None:
    lg = edl.get("legendas") or {}
    if not lg.get("palavras") or lg.get("oculta") or not (edl.get("origem") or {}).get("cena_hoje"):
        return None                                        # filme da régua de antes: ninguém troca a letra dele
    modelo, props = _estilo(lg)
    if modelo not in POR_PAGINA:                           # bloco HyperFrames ou modelo que não se mede: só não atende se ele pediu letra
        return False if v.get("fonte") or v.get("reta") else None
    if v.get("palavras") and int(props.get("porPagina") or POR_PAGINA[modelo]) > v["palavras"][1]:
        return False
    return _letra_ok(modelo, props, v)
