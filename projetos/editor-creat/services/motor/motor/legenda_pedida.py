"""30/12 (prova real): como o dono pediu a legenda no começo do projeto: quantas palavras por bloco e que tipo de letra.

O pedido dizia «2 a 4 palavras por bloco» e «sans-serif bold, ex: Montserrat ExtraBold»; o filme saiu com blocos de 6 palavras parados por 3 s e
a palavra-chave em letra cursiva fina. O diretor lê o pedido, mas quem escolhe o modelo da legenda é a linguagem do filme, que não o lia.

- `ler(texto)`: {"palavras": [min, max] | None, "fonte": id do corte | None, "reta": bool} ou None (o pedido não fala disso);
- `aplicar(edl, v)`: NO LUGAR, o modelo, o corte e o tamanho do bloco; a cor da palavra-chave e a altura continuam de quem as decide;
- `atende(edl, v)`: a legenda do filme é a que ele pediu?
Funções puras. Quem chama: pedido.ler, direcao.pedido_para_resolver (`_legenda`), resolvedor._telas_do_pedido.
"""
from __future__ import annotations

import re

from motor.telas_pedidas import _n

ID = "legenda_do_pedido"
_LEGENDA = re.compile(r"\b(?:legenda\w*|subtitul\w*|caption\w*)\b")
_BLOCO = re.compile(r"\b(\d)\s*(?:(?:a|ate|ou|-|–)\s*(\d)\s*)?palavras?\s+(?:por|em cada|de cada|a cada)\s+(?:bloco|vez|tela|linha|pagina|quadro|legenda)\b"
                    r"|\b(?:ate|no maximo|maximo de)\s+(\d)\s+palavras\b")
_RETA = re.compile(r"\bsans\b|\bsem serifa\b|\bletra (?:reta|de forma)\b|\bfonte (?:reta|grossa|forte)\b")
_FORTE = re.compile(r"\b(?:bold|extrabold|negrito|gross[ao]|black|forte)\b")
_NEGA = re.compile(r"\b(?:sem|nao|nada de|evit\w+)\s+(?:\w+\s+){0,3}$")
# (como ele escreve, o corte da casa). «The Bold Font» é paga: entra a mais parecida que a casa tem
_FONTES = (("montserrat", "montserrat_black"), ("the bold font", "montserrat_black"), ("poppins", "poppins_extra"), ("bebas", "bebas"), ("anton", "anton"),
           ("oswald", "oswald"), ("league gothic", "league_gothic"), ("archivo", "archivo_black"), ("inter", "inter_black"), ("outfit", "outfit"),
           ("rubik", "rubik_black"), ("nunito", "nunito_black"), ("bangers", "bowlby"), ("fredoka", "fredoka"), ("lilita", "lilita"))
PADRAO_RETA = "montserrat_black"
# o corpo em que 3 palavras comuns cabem em até 2 linhas, por classe de largura da letra
_CORPO = {"impacto": 98, "cartaz": 90, "arredondada": 82}
CORPO = 76                                                # as grotescas largas (Montserrat, Poppins, Inter)
MARCA = "pedido"


def _parte_da_legenda(texto: str) -> list[str]:
    """As linhas do pedido que falam da legenda: a que a nomeia e, quando ela é o título de uma lista, os itens dela."""
    out, dentro = [], False
    for crua in re.split(r"\n+", str(texto or "")):
        n = _n(crua).strip()
        if not n:
            continue
        titulo = bool(re.match(r"(?:\d+[.)]|#+|\*\*)", n)) or (n.endswith(":") and not re.match(r"[-*•]", n))
        if titulo:
            dentro = bool(_LEGENDA.search(n))
        if _LEGENDA.search(n) or (dentro and re.match(r"[-*•]", n)):
            out.append(n)
    return out


def ler(texto: str | None) -> dict | None:
    palavras, fonte, reta = None, None, False
    for n in _parte_da_legenda(texto or ""):
        for m in _BLOCO.finditer(n):
            a, b = (int(m.group(1)), int(m.group(2) or m.group(1))) if m.group(1) else (1, int(m.group(3)))
            if palavras is None and 1 <= a <= b <= 8:
                palavras = [a, b]
        # a fonte só conta na frase que fala de fonte ou de letra («Inter» é também time e verbo)
        if not re.search(r"\b(?:fontes?|letras?|tipografia)\b", n):
            continue
        sem_nega = lambda m: m is not None and not _NEGA.search(n[:m.start()])      # noqa: E731, B023
        if fonte is None:
            achadas = [(m.start(), corte) for nome, corte in _FONTES if sem_nega(m := re.search(rf"\b{nome}\b", n))]
            fonte = min(achadas)[1] if achadas else None
        reta = reta or sem_nega(_RETA.search(n)) or (sem_nega(_FORTE.search(n)) and not re.search(r"\b(?:cursiva|manuscrita|serifad\w+|com serifa)\b", n))
    if palavras is None and fonte is None and not reta:
        return None
    return {"palavras": palavras, "fonte": fonte, "reta": bool(reta)}


def rotulo(v: dict) -> str:
    ps = []
    if v.get("palavras"):
        a, b = v["palavras"]
        ps.append(f"{a} a {b} palavras por vez" if a != b else f"{a} palavra{'s' if a > 1 else ''} por vez")
    if v.get("fonte") or v.get("reta"):
        ps.append("letra reta e forte" + (" (Montserrat)" if v.get("fonte") == "montserrat_black" else ""))
    return "Legenda com " + " e ".join(ps)


def itens(texto: str | None) -> list[dict]:
    v = ler(texto)
    return [{"id": ID, "texto": rotulo(v), "tipo": "restricao", "campo": "legenda", "possivel": True, "valor": v}] if v else []


def _cortes() -> dict:
    from motor.etapas.montagem import texto_caixas as TC
    return TC.cortes()


def aplicar(edl: dict, v: dict | None) -> bool:
    """NO LUGAR. False: nada a fazer (sem pedido, sem legenda, ou o pedido só diz o tamanho do bloco e o estilo já o cumpre)."""
    lg = edl.get("legendas")
    if not v or not isinstance(lg, dict) or not lg.get("palavras"):
        return False
    cortes = _cortes()
    ac = lg.get("acervo") if isinstance(lg.get("acervo"), dict) else {}
    antes = dict(ac.get("props") or {}) if ac.get("modelo") in (None, "legenda") and str(lg.get("modelo") or "legenda") == "legenda" else {}
    fonte = v.get("fonte") if v.get("fonte") in cortes else None
    if fonte is None:
        atual = antes.get("fonte") or "anton"
        serve = (cortes.get(atual) or {}).get("classe") in ("impacto", "grotesca", "cartaz", "arredondada") or not v.get("reta")
        fonte = atual if antes and serve else PADRAO_RETA
    maximo = (v.get("palavras") or [1, 3])[1]
    props = {k: x for k, x in antes.items() if k not in ("fonteChave", "inclinar", "largura", "espaco") and (k != "tamanho" or antes.get("fonte") == fonte)}
    corpo = props.get("tamanho") or _CORPO.get((cortes.get(fonte) or {}).get("classe"), CORPO)
    props.update(fonte=fonte, tamanho=corpo, porPagina=max(1, min(maximo, 3 if maximo <= 4 else 4)), largura=0.8)
    if not props.get("corContorno"):
        props.update(corContorno="#0B0D12", contorno=0.125)
    lg["modelo"] = "legenda"
    lg["acervo"] = {"id": MARCA, "modelo": "legenda", "props": props}
    edl.setdefault("origem", {})["legenda_do_dono"] = dict(v)
    return True


def atende(edl: dict, v: dict) -> bool | None:
    lg = edl.get("legendas") or {}
    if not lg.get("palavras") or lg.get("oculta"):
        return None
    if str(lg.get("modelo") or "legenda") != "legenda":
        return False
    p = (lg.get("acervo") or {}).get("props") or {}
    if v.get("palavras") and int(p.get("porPagina") or 3) > v["palavras"][1]:
        return False
    corte = _cortes().get(p.get("fonte") or "anton") or {}
    if v.get("fonte") and v["fonte"] in _cortes():
        return (p.get("fonte") or "anton") == v["fonte"]
    return not v.get("reta") or corte.get("classe") in ("impacto", "grotesca", "cartaz", "arredondada")
