"""23/12: a piada traz a continuação dela. Num filme real, a resposta gigante era seguida, na gravação, de «serve pra quê?» e do que fecha a graça;
a direção parava antes e o bloco seguinte abria do nada, com outra pessoa.

`continuacao(d, catalogo)` acha, só com o catálogo e a direção, a pergunta e a resposta ditas logo depois da piada na mesma gravação. Direção nova:
`pontos` devolve a frase para o diretor/crítico. Direção guardada (reencaixe, sem diretor): `trazer` abre o bloco seguinte com ela."""
from __future__ import annotations

import re

from motor.etapas.catalogo import tokens

PERTO_S = 10.0                # a pergunta começa até isto depois da resposta da piada
CABE_S = 9.0                  # pergunta e resposta juntas
_INTERROGA = frozenset("que qual quais como quando onde quem quanto quantos quanta quantas".split())
_MULETA = frozenset("entendeu ne certo viu ok hein".split())


def _frases(c: dict) -> list[dict]:
    """As frases da gravação, em ordem: {"id": fala, "texto", "t0", "t1"} (o tempo é a parte da fala, pelas letras: serve para medir distância)."""
    out = []
    for f in sorted(c.get("falas") or [], key=lambda f: float(f["t0"])):
        partes = [p for p in re.split(r"(?<=[.!?…])\s+", str(f.get("texto") or "").strip()) if tokens(p)]
        n, t = sum(len(p) for p in partes) or 1, float(f["t0"])
        for p in partes:
            t1 = t + (float(f["t1"]) - float(f["t0"])) * len(p) / n
            out.append({"id": f["id"], "texto": p, "t0": t, "t1": t1})
            t = t1
    return out


def _da_piada(d: dict, catalogo: dict) -> tuple[int, dict, str] | None:
    """(índice do bloco, clipe, texto da resposta) da piada que a direção armou: o texto que sai da boca com a música calada, ou a fala lida como piada."""
    falas = {f["id"]: (c, f) for c in (catalogo or {}).get("clipes") or [] for f in c.get("falas") or []}
    calados = {x.get("bloco") for x in (d.get("trilha") or {}).get("cala") or [] if isinstance(x, dict)}
    for k, b in enumerate(d.get("blocos") or []):
        lidas = [fd["id"] for fd in b.get("falas") or [] if (falas.get(fd.get("id")) or ({}, {}))[1].get("funcao") == "piada"]
        for e in b.get("efeitos") or []:
            if e.get("tipo") == "texto_objeto" and (e.get("sentido") or "sai") == "sai" and tokens(str(e.get("texto") or "")) and (b.get("id") in calados or lidas):
                fid = e.get("sobre") if e.get("sobre") in falas else (lidas or [fd["id"] for fd in b.get("falas") or [] if fd.get("id") in falas] or [None])[-1]
                if fid:
                    return k, falas[fid][0], str(e["texto"])
    return None


def continuacao(d: dict, catalogo: dict) -> dict | None:
    achado = _da_piada(d, catalogo)
    if achado is None or achado[0] + 1 >= len(d["blocos"]):
        return None
    k, c, resposta = achado
    fr, alvo = _frases(c), tokens(resposta)
    do_bloco = {fd["id"] for fd in d["blocos"][k].get("falas") or []}
    onde = [i for i, f in enumerate(fr) if f["id"] in do_bloco and any(tokens(f["texto"])[j:j + len(alvo)] == alvo for j in range(len(tokens(f["texto"]))))]
    if not onde:
        return None
    i0 = onde[-1]
    for i in range(i0 + 1, len(fr)):
        if fr[i]["t0"] - fr[i0]["t1"] > PERTO_S:
            return None
        ts = tokens(fr[i]["texto"])
        if not fr[i]["texto"].rstrip().endswith("?") or len(ts) < 2 or not set(ts) & _INTERROGA or ts[-1] in _MULETA:
            continue
        j = i + 1
        while j < len(fr) and fr[j]["texto"].rstrip().endswith("?"):       # «serve pra quê? pra esse tempero aí?»: a mesma pergunta
            j += 1
        if j >= len(fr) or len(tokens(fr[j]["texto"])) < 3 or fr[j]["t1"] - fr[i]["t0"] > CABE_S:
            return None
        usadas = {fd["id"] for b in d["blocos"] for fd in b.get("falas") or []}
        if fr[i]["id"] in usadas - do_bloco or fr[j]["id"] in usadas - do_bloco:
            return None                                       # o filme já traz a continuação (ou parte dela) noutro ponto
        for fd in d["blocos"][k].get("falas") or []:
            if fd["id"] in (fr[i]["id"], fr[j]["id"]) and (not fd.get("ate") or set(tokens(fd["ate"])[-2:]) <= set(ts + tokens(fr[j]["texto"]))):
                return None                                   # a fala da piada já segue até ela
        return {"bloco": d["blocos"][k + 1]["id"], "fala": fr[i]["id"], "de": " ".join(fr[i]["texto"].split()[:4]), "ate": " ".join(fr[j]["texto"].split()[-4:]),
                "texto": " ".join(f["texto"] for f in fr[i:j + 1])}
    return None


def pontos(d: dict, catalogo: dict) -> list[str]:
    """O que o crítico precisa olhar na história da direção recém-escrita."""
    try:
        x = continuacao(d, catalogo)
    except Exception:  # noqa: BLE001 - direção torta: quem acusa é o resolvedor
        return []
    if x is None:
        return []
    return [f"piada sem a continuação: logo depois da resposta, na mesma gravação, vem «{x['texto'][:160]}» ({x['fala']}). Abra o bloco {x['bloco']} com ela "
            f"(de «{x['de']}» até «{x['ate']}»)"]


def trazer(d: dict, catalogo: dict) -> list[str]:
    """NO LUGAR: a continuação abre o bloco seguinte ao da piada. Repetir não muda nada. -> notas."""
    try:
        x = continuacao(d, catalogo)
    except Exception:  # noqa: BLE001 - a história a mais nunca derruba o encaixe
        return []
    if x is None:
        return []
    b = next(b for b in d["blocos"] if b["id"] == x["bloco"])
    b["falas"] = [{"id": x["fala"], "de": x["de"], "ate": x["ate"], "corrigir": None, "imagem": "falante"}, *(b.get("falas") or [])]
    return [f"a piada ganhou a continuação dela: o bloco {x['bloco']} abre com «{x['texto'][:120]}»"]
