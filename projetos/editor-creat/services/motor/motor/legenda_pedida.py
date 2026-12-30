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
                    r"encerramento|cta|logo\w*|arte|banner|bio|post|descricao|calendario\w*|relogio\w*|coracao|barra|placar|contador|etiqueta\w*|rotulo\w*|letreiro\w*)\b")
_CITADO = re.compile(r"\b(?:precos?|valor\w*|nomes?|marca|datas?|horarios?|textos?|enderecos?|telefones?|numeros?|promoc\w+|ofertas?|@|arroba|redes)\b")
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
            continua = antes and not _OUTRO.search(frase) and not _CITADO.search(frase) and (_LETRA.search(frase) or _BLOCO.search(frase) or _MAXIMO.search(frase))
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


_QUER = r"(?:quero|queria|prefiro|deixa\w*|deixe|coloc\w+|poe|ponha|bota\w*|usa\w*|use|faz|faca|muda\w*|mude|troc\w+|troque|precisa\w*|tem que)"
_OUTRA_LETRA = re.compile(rf"\b(?:outra|nova)\s+(?:letra|fonte|tipografia|legenda)\b|\boutro\s+(?:tipo|modelo|estilo)\s+de\s+(?:letra|fonte|legenda)\b"
                          r"|\b(?:mud\w+|troc\w+|troque)\s+(?:(?:a|o|as|de)\s+)?(?:(?:estilo|tipo|modelo|fonte|letra)\s+(?:da\s+|de\s+)?)?(?:legendas?|letras?|fontes?)\b")
_QUER_CURVA = re.compile(rf"\b{_QUER}\b[^,.;!?]*{_CURVA.pattern}|^\s*(?:legendas?|letras?)\s+(?:\w+\s+){{0,2}}{_CURVA.pattern}")
_SEM_CURVA = re.compile(rf"\b(?:tir\w+|remov\w+|troc\w+)\s+(?:\w+\s+){{0,3}}{_CURVA.pattern}")
_NAO_E_LETRA = re.compile(r"\b(?:cor|cores|lugar|altura|posicao|palavras?|erro|errad\w+|hora|tempo|tamanho|grande|maior\w*|menor\w*|pequen\w+)\b")


def _do_ajuste(texto: str | None) -> list[tuple[str, bool]]:
    """As orações do ajuste que são da legenda. Sem nomear a legenda nem outra coisa da tela, «quero outra letra» e «5 palavras por bloco» são dela."""
    n = _n(texto)
    if _LEGENDA.search(n):
        return _oracoes(texto or "")
    if _OUTRO.search(n) or _CITADO.search(n):
        return []
    return [(o, True) for o in re.split(r"[.;!?\n]|,(?!\d)|\bmas\b", n) if _LETRA.search(o) or _BLOCO.search(o)]


def ler_ajuste(texto: str | None) -> dict | None:
    """O que o ajuste pede da legenda, e só o que ele diz com todas as letras. Reclamar da cursiva é pedir letra reta."""
    os_ = _do_ajuste(texto)
    v = _ler(os_)
    if v is None and any(_SEM_CURVA.search(o) or (m := _CURVA.search(o)) and _NEGA.search(o[:m.start()]) for o, _ in os_):
        v = {"palavras": None, "fonte": None, "reta": True}
    return v


def mexe_na_letra(texto: str | None) -> bool:
    """O ajuste quer outra letra na legenda e não diz qual conferir («quero a legenda cursiva», «outra letra»)? Só o pedido claro conta: elogio,
    «não muda a legenda», tamanho, cor e lugar deixam valendo o que o dono já tinha pedido."""
    if ler_ajuste(texto) is not None:
        return False
    for o, _ in _do_ajuste(texto):
        for rx in (_OUTRA_LETRA, _QUER_CURVA):
            m = rx.search(o)
            if m and not _NEGA.search(o[:m.start()]) and not re.search(r"\b(?:sem|nao)\b", m.group(0)) and not _NAO_E_LETRA.search(o):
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
