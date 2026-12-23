"""Junta fichas novas à prateleira da casa (23/12): `python -m motor.apoio_externo.juntar videos.json [...]`.

Cada arquivo é uma lista de fichas ou {"itens": [...], "fontes": {...}, "conceitos": {...}} no formato de `prateleira.json`. Só entra a ficha
inteira (a mesma régua da leitura), de imagem que ainda não está lá (id, sha256 e endereço). Conceito que já existe ganha só os termos que
nenhum outro usa. O que ficou de fora sai na tela com o motivo; nada é baixado aqui."""
from __future__ import annotations

import json
import pathlib
import sys

from motor.apoio_externo import prateleira


def juntar(base: dict, novo) -> tuple[list[str], list[str]]:
    """Muda `base` no lugar. -> (ids que entraram, o que ficou de fora e por quê)."""
    novo = {"itens": novo} if isinstance(novo, list) else novo
    for k, f in (novo.get("fontes") or {}).items():
        base["fontes"].setdefault(k, f)
    donos = {tuple(prateleira._tokens(t)) for c in base["conceitos"].values() for lingua in ("pt", "en") for t in c.get(lingua) or []}
    for k, c in (novo.get("conceitos") or {}).items():
        meu = base["conceitos"].setdefault(k, {**c, "pt": [], "en": []})
        for lingua in ("pt", "en"):
            for t in c.get(lingua) or []:
                if tuple(prateleira._tokens(t)) not in donos:
                    donos.add(tuple(prateleira._tokens(t)))
                    meu[lingua].append(t)
    tem = {m[k] for m in base["itens"] for k in ("id", "sha256", "url")}
    entrou, fora = [], []
    for m in novo.get("itens") or []:
        porque = "já está na prateleira" if any(m.get(k) in tem for k in ("id", "sha256", "url")) else \
            "" if prateleira._serve(m, base["fontes"], base["conceitos"]) else "a ficha não está inteira (endereço, licença, medida ou conceito)"
        if porque:
            fora.append(f"{m.get('id')}: {porque}")
            continue
        base["itens"].append(m)
        tem |= {m[k] for k in ("id", "sha256", "url")}
        entrou.append(m["id"])
    return entrou, fora


def gravar(base: dict, arq: pathlib.Path) -> None:
    """Uma ficha e um conceito por linha: a diferença no repositório se lê."""
    linha = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))      # noqa: E731
    partes = [f'"{k}":{{\n' + ",\n".join(f"{linha(a)}:{linha(b)}" for a, b in v.items()) + "\n}" if k in ("fontes", "conceitos", "compostos") else
              f'"{k}":[\n' + ",\n".join(map(linha, v)) + "\n]" if k == "itens" else f'"{k}":{linha(v)}' for k, v in base.items()]
    arq.write_text("{\n" + ",\n".join(partes) + "\n}\n", encoding="utf-8")


def main(args: list[str]) -> int:
    base = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    for a in args:
        entrou, fora = juntar(base, json.loads(pathlib.Path(a).read_text(encoding="utf-8")))
        print(f"{a}: {len(entrou)} entraram, {len(fora)} ficaram de fora", *fora, sep="\n  ")
    gravar(base, prateleira.ARQ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
