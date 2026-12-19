"""19/12 (prova 11, diretor de produção: "a etiqueta 'CLIENTE · fora de quadro' virou um título vermelho gigante"). Etiqueta de
crédito (quem fala, cargo, "fora de quadro") é selo pequeno de terço inferior (o `chip` da casa), nunca tipografia de destaque.
Roda antes de toda montagem: a camada de texto grande (palavra_tela, palavra_contorno, rotulo, palavra_cores) cujo texto é um
crédito vira `chip` {nome, cargo} no mesmo tempo."""
from __future__ import annotations

import re

GRANDES = {"palavra_tela", "palavra_contorno", "rotulo", "palavra_cores"}
RE_CREDITO = re.compile(r"fora de quadro|\boff\b|\bcliente\b|\bdiretora?\b|\bfundadora?\b|\bceo\b|\bgerente\b|\bdono\b|\bdona\b|"
                        r"\bapresentador|\bentrevistad|\bconvidad|\banfitri|\bcargo\b|creat\.?mtt", re.I)


def _texto(m: dict) -> str:
    p = m.get("props") or {}
    for k in ("texto", "titulo", "palavra"):
        if isinstance(p.get(k), str) and p[k].strip():
            return p[k].strip()
    if isinstance(p.get("linhas"), list):
        return " ".join(str(x) for x in p["linhas"] if x).strip()
    return ""


def e_credito(txt: str) -> bool:
    t = txt.strip()
    if not t or len(t.split()) > 7:
        return False
    return ("·" in t or " | " in t or " - " in t) and bool(RE_CREDITO.search(t)) or bool(re.search(r"fora de quadro", t, re.I))


def selo(txt: str) -> dict:
    partes = [x.strip() for x in re.split(r"\s*(?:·|\||\s-\s)\s*", txt) if x.strip()]
    nome = partes[0] if partes else txt
    cargo = " · ".join(partes[1:]) if len(partes) > 1 else ""
    return {"nome": nome[:1].upper() + nome[1:].lower(), "cargo": cargo.upper()}


def aplicar(edl: dict) -> list[str]:
    notas = []
    for m in edl.get("motion") or []:
        if m.get("modelo") not in GRANDES:
            continue
        txt = _texto(m)
        if not e_credito(txt):
            continue
        m["modelo"] = "chip"
        m["props"] = selo(txt)
        notas.append(f"{m.get('id')}: «{txt}» vira selo de crédito (terço inferior)")
    if notas:
        o = edl.setdefault("origem", {})
        o["credito_selo"] = notas[:10]
    return notas
