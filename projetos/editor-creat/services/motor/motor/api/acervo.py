"""O acervo por família, para a tela "Acervo" (16/12, onda 8). Só GET.

Por quê (ordem do dono, 16/12: "preciso ter um banco de dados bem grande pra ter infinitas possibilidades" e "as edições são
sempre no mesmo padrão"): o acervo cresceu (filtros de cor, texturas, estilos de legenda, trilhas) e a tela só tinha a lista
corrida de GET /v1/biblioteca. Aqui ele vem como o diretor o enxerga: por FAMÍLIA, com a ficha que decide a escolha.

GET /v1/acervo?tipo=&familia=&itens=1&limite=200
  -> {tipos: [{tipo, nome, agrupa_por, total, fora_de_uso, familias: [{id, nome, total, resumo{}, itens[]}]}], totais{}}
  tipo: lut (filtro de cor, por família), textura (por categoria), legenda (por personalidade) ou trilha (por clima);
  sem `tipo` vêm os quatro. `familia` devolve só aquela. `itens=0` devolve só a contagem (leve, para o resumo da tela).

Regras:
- usa o que a biblioteca já sabe (motor/biblioteca.acervo_navegavel, a mesma leitura que o diretor recebe no prompt), sem
  mudar esse arquivo. Biblioteca de antes da navegação por família cai no agrupamento simples (clima, categoria, modelo): a
  rota responde nas duas;
- só entra o que PODE ir para um filme agora (ativo, licença válida, arquivo presente); o que ficou de fora é contado em
  `fora_de_uso`, sem detalhe (o detalhe é de GET /v1/biblioteca);
- a ficha nunca leva a chave do armazenamento nem o caminho do arquivo;
- tipo ilegível vem vazio com `erro` curto: a tela nunca recebe 500 por causa de uma ficha quebrada.
"""
from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, HTTPException

from motor import biblioteca as BIB
from motor import config

rotas = APIRouter(tags=["acervo"])
TIPOS = ("lut", "textura", "legenda", "trilha")
NOMES = {"lut": "Filtros de cor", "textura": "Texturas", "legenda": "Estilos de legenda", "trilha": "Trilhas"}
AGRUPA = {"lut": "familia", "textura": "categoria", "legenda": "personalidade", "trilha": "clima"}
SEM_GRUPO = {"lut": "outros", "textura": "outras", "legenda": "outras", "trilha": "sem clima"}
# o que a ficha de cada tipo mostra na tela (lista fechada: campo novo da biblioteca não vaza sem passar por aqui)
CAMPOS = {"lut": ("forca", "usos", "clima", "pele", "intensidade"),
          "textura": ("mistura", "midia"),
          "legenda": ("modelo", "clima", "fundo", "contraste", "no_filme", "provado"),
          "trilha": ("bpm", "energia")}
CAMPOS_CRUS = {"lut": ("descricao", "ambiente"), "textura": ("descricao", "clima"), "legenda": ("descricao",),
               "trilha": ("descricao", "dur", "tom")}
RE_FAMILIA = re.compile(r"^[A-Za-z0-9À-ÿ _-]{1,60}$")
FORCAS = ("suave", "media", "forte")


def _simples(cfg, arm, tipo: str) -> list[dict]:
    """Biblioteca sem a navegação por família: a ficha curta de sempre, agrupada pelo campo mais próximo."""
    por = {"lut": "clima", "textura": "categoria", "legenda": "modelo", "trilha": "clima"}[tipo]
    out = []
    for i in BIB.catalogo_por_tipo(cfg, arm, [tipo]).get(tipo) or []:
        out.append({**i, AGRUPA[tipo]: i.get(por) or SEM_GRUPO[tipo]})
    return out


def _fichas(cfg, arm, tipo: str) -> list[dict]:
    nav = getattr(BIB, "acervo_navegavel", None)
    if callable(nav):
        return list((nav(cfg, arm, [tipo]) or {}).get(tipo) or [])
    return _simples(cfg, arm, tipo)


def _nome_familia(tipo: str, ident: str) -> str:
    if tipo == "lut":
        try:
            nome = (BIB.meta_do_pacote().get("familias_lut") or {}).get(ident) if callable(getattr(BIB, "meta_do_pacote", None)) else None
        except Exception:  # noqa: BLE001
            nome = None
        if nome:
            return str(nome)
    return str(ident).replace("-", " ").replace("_", " ")


def _item(tipo: str, f: dict, cru: dict) -> dict:
    out = {"id": f.get("id"), "titulo": f.get("titulo") or f.get("id"), "etiquetas": [str(e) for e in (f.get("etiquetas") or [])][:12]}
    for k in CAMPOS[tipo]:
        if k in f and f[k] not in ("", []):
            out[k] = f[k]
    for k in CAMPOS_CRUS[tipo]:
        v = cru.get(k)
        if v not in (None, "", []) and k not in out:
            out[k] = str(v)[:200] if isinstance(v, str) else v
    return out


def _resumo(tipo: str, itens: list[dict]) -> dict:
    """O que a tela mostra na linha da família, sem abrir: quantos em cada força, os usos, a faixa de bpm..."""
    if tipo == "lut":
        return {"forcas": {fo: sum(1 for i in itens if i.get("forca") == fo) for fo in FORCAS if any(i.get("forca") == fo for i in itens)},
                "usos": sorted({str(u) for i in itens for u in (i.get("usos") or [])}),
                "prova_de_pele": {"passou": sum(1 for i in itens if i.get("pele") is True),
                                  "reprovou": sum(1 for i in itens if i.get("pele") is False),
                                  "sem_prova": sum(1 for i in itens if i.get("pele") is None)}}
    if tipo == "textura":
        return {"misturas": sorted({str(i["mistura"]) for i in itens if i.get("mistura")}),
                "em_video": sum(1 for i in itens if i.get("midia") == "video")}
    if tipo == "legenda":
        return {"climas": sorted({str(i["clima"]) for i in itens if i.get("clima")}),
                "contraste_medido": sum(1 for i in itens if i.get("provado")), "entram_no_filme": sum(1 for i in itens if i.get("no_filme"))}
    bpm = sorted(float(i["bpm"]) for i in itens if isinstance(i.get("bpm"), (int, float)) and not isinstance(i.get("bpm"), bool) and i["bpm"])
    return {"bpm_min": bpm[0] if bpm else None, "bpm_max": bpm[-1] if bpm else None}


def por_familia(cfg, arm, tipo: str, *, familia: str | None = None, itens: bool = True, limite: int = 200) -> dict:
    """Um tipo do acervo agrupado: {tipo, nome, agrupa_por, total, fora_de_uso, familias[]}. Nunca levanta."""
    base = {"tipo": tipo, "nome": NOMES[tipo], "agrupa_por": AGRUPA[tipo], "total": 0, "fora_de_uso": 0, "familias": []}
    try:
        fichas = _fichas(cfg, arm, tipo)
        try:
            crus = {str(i.get("id")): i for i in BIB.ler(cfg, tipo) if isinstance(i, dict)}
        except Exception:  # noqa: BLE001 - sem a ficha crua, o item vem sem descrição
            crus = {}
        base["fora_de_uso"] = max(0, sum(1 for i in crus.values() if i.get("id")) - len(fichas))
        grupos: dict[str, list[dict]] = {}
        for f in fichas:
            g = str(f.get(AGRUPA[tipo]) or SEM_GRUPO[tipo])
            grupos.setdefault(g, []).append(_item(tipo, f, crus.get(str(f.get("id"))) or {}))
        base["total"] = len(fichas)
        for g in sorted(grupos):
            if familia is not None and g != familia:
                continue
            its = sorted(grupos[g], key=lambda i: (FORCAS.index(i["forca"]) if i.get("forca") in FORCAS else 9, str(i["id"])))
            fam = {"id": g, "nome": _nome_familia(tipo, g), "total": len(its), "resumo": _resumo(tipo, its)}
            if itens:
                fam["itens"] = its[:limite]
            base["familias"].append(fam)
    except Exception as e:  # noqa: BLE001 - ficha quebrada: o tipo vem vazio com o aviso, os outros tipos seguem
        base.update(familias=[], erro=f"o acervo de {NOMES[tipo].lower()} não pôde ser lido ({type(e).__name__})")
    return base


@rotas.get("/acervo")
def acervo(tipo: Optional[str] = None, familia: Optional[str] = None, itens: bool = True, limite: int = 200):
    if tipo is not None and tipo not in TIPOS:
        raise HTTPException(422, f"tipo deve ser um de {', '.join(TIPOS)}")
    if familia is not None and not RE_FAMILIA.match(familia):
        raise HTTPException(422, "família inválida")
    limite = max(1, min(500, limite))
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    tipos = [por_familia(cfg, arm, t, familia=familia, itens=itens, limite=limite) for t in ((tipo,) if tipo else TIPOS)]
    return {"tipos": tipos, "totais": {t["tipo"]: t["total"] for t in tipos}}
