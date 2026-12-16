"""Memória contra repetição (16/12, releitura do editor, onda 5 «cada filme com a sua cara»).

Por quê: o diagnóstico de 15/12 mediu ~100% de semelhança de gancho, fecho e trilha entre filmes de nichos diferentes; a
checagem `etapas/qa/variedade.py` (onda 3) só AVISA depois de montar. Aqui a memória entra ANTES, no cérebro:
- `familias(edl)`: a família de gancho, fecho, legenda e trilha do filme (mais larga que a assinatura do QA: o texto do
  gancho e a duração do fecho não contam; o que conta é a FORMA que o espectador reconhece);
- `carregar(arm, con, projeto)`: os últimos filmes de OUTROS projetos guardados localmente (EDL + direção), do mais novo ao
  mais velho, com o cliente de cada um e se foi entregue;
- `proibidas(cliente, historico)`: as famílias dos últimos 3 filmes do mesmo cliente e dos últimos 5 no geral, com teto por
  campo para sempre sobrar saída (o fecho tem poucas famílias: proibir todas criaria laço sem saída);
- `conferir(edl, ...)`: a recusa vira PROBLEMA devolvido ao crítico com as famílias proibidas (nunca quebra o filme: se o
  crítico não conseguir variar, segue com aviso);
- `exemplos_para_prompt(casos, pedido)`: casos aprovados escolhidos por semelhança com o pedido E diversidade entre si,
  guardando a IDEIA (conceito, gancho, nota do dono), nunca a receita de transições.
Projeto que pede «igual ao anterior» libera (`pede_igual`). Campo que o dono mandou manter («mantém a música») não conta.
"""
from __future__ import annotations

import pathlib
import re

N_CLIENTE, N_GERAL = 3, 5
CAMPOS = ("gancho", "fecho", "legenda", "trilha")
_NOMES = {"gancho": "gancho", "fecho": "fecho", "legenda": "legenda", "trilha": "trilha"}
# 16/12: teto de famílias proibidas por campo (as mais recentes primeiro). O fecho tem 3 a 4 formas (logo, cartão de texto,
# nenhum): proibir mais de 2 deixaria o diretor sem saída. A trilha também respeita o tamanho da biblioteca (n_trilhas - 1).
TETO = {"gancho": 5, "fecho": 2, "legenda": 3, "trilha": 5}
# campo da direção protegido no pedido ("manter") -> campos da memória que deixam de contar
_MANTER = {"trilha": ("trilha",), "gancho": ("gancho",), "fecho": ("fecho",), "estilo": ("legenda",), "letras": ("legenda",)}
_IGUAL = re.compile(r"\b(igual (ao|a|o|à) (anterior|ultim[oa]|último|outro|passad[oa])|mesm[oa] (padr[aã]o|cara|estilo|formato|"
                    r"modelo|edi[cç][aã]o) d[oa] (anterior|ultim[oa]|último|outro)|como (o|a) (anterior|ultim[oa]|último)|"
                    r"repet[ei]r? (o|a) (anterior|ultim[oa]|último)|seguindo (o|a) (anterior|ultim[oa]|último)|mesma linha d[oa] anterior)\b",
                    re.IGNORECASE)


# ------------------------------------------------------------------ família do filme (lida do EDL)
def familias(edl: dict | None) -> dict:
    """Função pura: {gancho, fecho, legenda, trilha} -> família (None = o filme não tem aquilo)."""
    edl = edl or {}
    motion = edl.get("motion") or []
    g = next((m for m in motion if str(m.get("modelo") or "").startswith("gancho") or m.get("id") == "gancho"), None)
    gancho = None
    if g:
        pr = g.get("props") or {}
        gancho = "+".join([str(g.get("modelo") or "gancho"), str(pr.get("modo") or "entrada")]
                          + (["troca"] if pr.get("troca") else []) + (["atras"] if g.get("atras") else []))
    # o fecho é a camada de id "fecho" (fecho_logo, fecho ou cartao_tipo no fecho só de texto); sem ela, «nenhum»
    f = next((m for m in motion if m.get("id") == "fecho" or str(m.get("modelo") or "").startswith("fecho")), None)
    if f:
        pr = f.get("props") or {}
        fecho = str(f.get("modelo") or "fecho") + ("+logo" if (pr.get("logo") or pr.get("logo_cliente")) else "+texto")
    else:
        fecho = "nenhum" if motion or edl.get("planos") else None
    lg = edl.get("legendas") or {}
    legenda = (str(lg["modelo"]) + ("+letras" if lg.get("letras") else "")) if lg.get("modelo") else None
    ch = (edl.get("trilha") or {}).get("chave")
    trilha = pathlib.PurePosixPath(str(ch)).stem if ch else None
    return {"gancho": gancho, "fecho": fecho, "legenda": legenda, "trilha": trilha}


def legivel(campo: str, fam: str) -> str:
    """A família em palavras do diretor (ele escolhe linguagem, troca, atrás da pessoa, fecho.tipo e trilha, não «modelo+modo»)."""
    p = str(fam).split("+")
    if campo == "gancho":
        modo = {"entrada": "título que entra", "quadro0": "título já no primeiro quadro"}.get(p[1] if len(p) > 1 else "", p[1] if len(p) > 1 else "")
        extra = [{"troca": "com troca de palavra (risca -> para)", "atras": "atrás da pessoa"}[x] for x in p[2:] if x in ("troca", "atras")]
        return f"gancho {modo}" + (" " + " e ".join(extra) if extra else "")
    if campo == "fecho":
        if fam == "nenhum":
            return "sem fecho (fecho.tipo nenhum)"
        return f"fecho {p[0]} com logo (fecho.tipo logo)" if "logo" in p else f"fecho {p[0]} só de texto (fecho.tipo texto)"
    if campo == "legenda":
        fam_kit = {"legenda": "inter", "legenda_cinetica": "inter_cinetica", "legenda_cinema": "inter_serifa"}.get(p[0], p[0])
        return f"legenda {p[0]} (família {fam_kit})" + (" letra por letra" if "letras" in p else "")
    return f"trilha {fam}"


# ------------------------------------------------------------------ histórico (EDLs e direções guardados)
def _cliente(edl: dict) -> str:
    from motor.etapas.qa import variedade as QAV
    return QAV.cliente_do_edl(edl)


def carregar(arm, con, projeto_atual: str | None, *, limite: int = 12) -> list[dict]:
    """Os últimos filmes de OUTROS projetos, do mais novo ao mais velho (mesma ordem da checagem do QA): de cada projeto a
    versão entregue mais nova ou, sem ela, a mais nova com EDL guardado. Cada item: projeto, versao, cliente, entregue,
    familias e a direção (se guardada). Nunca levanta: sem banco ou armazém, histórico vazio (a memória não recusa nada)."""
    out: list[dict] = []
    try:
        projs = con.execute("SELECT id FROM projetos WHERE id != ? ORDER BY COALESCE(atualizado, criado) DESC, criado DESC",
                            (projeto_atual or "",)).fetchall()
    except Exception:  # noqa: BLE001
        return out
    for row in projs[: limite * 2]:
        p = row["id"] if hasattr(row, "keys") else row[0]
        try:
            vs = con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (p,)).fetchall()
        except Exception:  # noqa: BLE001, S112
            continue
        num = lambda r: int(re.sub(r"\D", "", str(r["id"] if hasattr(r, "keys") else r[0])) or 0)  # noqa: E731
        est = lambda r: str(r["estado"] if hasattr(r, "keys") else r[1])                          # noqa: E731
        for r in sorted(vs, key=lambda r: (est(r) == "entregue", num(r)), reverse=True):
            v = f"v{num(r)}"
            try:
                edl = arm.ler_json(f"saidas/{p}/{v}/edl.json")
            except Exception:  # noqa: BLE001, S112
                continue
            if not isinstance(edl, dict):
                continue
            try:
                d = arm.ler_json(f"projetos/{p}/direcao_{num(r)}.json")
            except Exception:  # noqa: BLE001
                d = None
            out.append({"projeto": p, "versao": v, "cliente": _cliente(edl), "entregue": est(r) == "entregue",
                        "familias": familias(edl), "direcao": d if isinstance(d, dict) else None})
            break
        if len(out) >= limite:
            break
    return out


def janela(cliente: str, historico: list[dict]) -> list[dict]:
    """Os últimos 3 do mesmo cliente e os últimos 5 no geral (sem repetir), na ordem: cliente primeiro, depois o geral."""
    do_cliente = [h for h in historico if h.get("cliente") == cliente][:N_CLIENTE]
    out, vistos = [], set()
    for h in do_cliente + list(historico[:N_GERAL]):
        k = (h.get("projeto"), h.get("versao"))
        if k not in vistos:
            vistos.add(k)
            out.append(h)
    return out


def pede_igual(*textos) -> bool:
    """O pedido libera a repetição? («igual ao anterior», «mesmo padrão do último», «como o anterior»)."""
    return any(_IGUAL.search(str(t or "")) for t in textos)


def proibidas(cliente: str, historico: list[dict] | None, *, manter=(), n_trilhas: int | None = None) -> dict[str, list[str]]:
    """{campo: [famílias proibidas]} (mais recentes primeiro, com o teto do campo). Campo mantido pelo dono não proíbe nada."""
    pular = {c for m in manter or () for c in _MANTER.get(m, ())}
    out: dict[str, list[str]] = {}
    for h in janela(cliente, historico or []):
        for c in CAMPOS:
            f = (h.get("familias") or {}).get(c)
            if c in pular or f is None:
                continue
            lst = out.setdefault(c, [])
            if f not in lst:
                lst.append(f)
    for c in list(out):
        teto = TETO[c]
        if c == "trilha" and n_trilhas is not None:
            teto = min(teto, max(0, int(n_trilhas) - 1))
        out[c] = out[c][:teto]
        if not out[c]:
            del out[c]
    return out


def texto_proibidas(proib: dict[str, list[str]]) -> str:
    """Para o prompt do diretor (e do crítico): o que NÃO repetir, em palavras dele."""
    if not proib:
        return ""
    partes = [f"{_NOMES[c]}: " + "; ".join(legivel(c, f) for f in proib[c]) for c in CAMPOS if proib.get(c)]
    return ("MEMÓRIA CONTRA REPETIÇÃO (últimos 3 filmes deste cliente e 5 no geral; escolha outra forma, outra linguagem ou "
            "outra trilha): NÃO use " + " | ".join(partes) + ".")


def repetidos(edl: dict, proib: dict[str, list[str]]) -> dict[str, str]:
    """{campo: família} do filme que caiu numa família proibida."""
    fam = familias(edl)
    return {c: fam[c] for c in CAMPOS if fam.get(c) is not None and fam[c] in (proib.get(c) or [])}


def conferir(edl: dict | None, proib: dict[str, list[str]]) -> list[str]:
    """A recusa da memória como problemas para o crítico (lista vazia = nada repete). Começa com «memória: »."""
    if not edl or not proib:
        return []
    rep = repetidos(edl, proib)
    return [f"memória: o filme repete a família de {_NOMES[c]} dos últimos filmes ({legivel(c, f)}); proibidas: "
            + "; ".join(legivel(c, x) for x in proib[c]) for c, f in rep.items()]


def novidade(edl: dict | None, proib: dict[str, list[str]]) -> float:
    """0..10: quanto o filme foge das famílias proibidas (10 = nada repete ou não há memória)."""
    if not edl:
        return 0.0
    campos = [c for c in CAMPOS if proib.get(c)]
    if not campos:
        return 10.0
    return round(10.0 * (1 - len(repetidos(edl, proib)) / len(campos)), 1)


# ------------------------------------------------------------------ exemplos aprovados (ideia, nunca receita)
def _toks(s) -> set[str]:
    from motor.etapas.catalogo import tokens
    return {t for t in tokens(str(s or "")) if len(t) > 3}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def escolher_exemplos(casos: list[dict], pedido: dict | None, n: int = 2, *, peso_div: float = 0.5) -> list[dict]:
    """Seleção gulosa por relevância marginal (MMR): semelhança com o pedido (texto, tipo e modo) menos a semelhança com os
    já escolhidos (conceito e gancho). Dois casos com a mesma ideia não entram juntos."""
    p = pedido or {}
    alvo = _toks(" ".join(str(p.get(k) or "") for k in ("texto", "tipo_video", "modo", "cliente")))
    tipo = p.get("tipo_video")

    def sem(c):
        s = _jaccard(alvo, _toks(" ".join(str(c.get(k) or "") for k in ("pedido", "conceito", "tipo_video", "modo"))))
        return s + (0.3 if tipo and tipo != "auto" and c.get("tipo_video") == tipo else 0.0)

    def ideia(c):
        return _toks(f"{c.get('conceito', '')} {c.get('gancho', '')}")
    resto = list(casos or [])
    out: list[dict] = []
    while resto and len(out) < n:
        melhor = max(resto, key=lambda c: sem(c) - peso_div * max((_jaccard(ideia(c), ideia(o)) for o in out), default=0.0))
        out.append(melhor)
        resto.remove(melhor)
    return out


def exemplos_para_prompt(casos: list[dict], pedido: dict | None, n: int = 2) -> str:
    """Os casos escolhidos SÓ com a ideia: pedido, conceito, gancho e a nota do dono. A estrutura de blocos com as saídas
    (receita de transições) fica de fora: copiar a receita é o que fazia todo filme sair igual."""
    linhas = []
    for c in escolher_exemplos(casos, pedido, n):
        linhas.append(f"- caso {c.get('id')} ({c.get('tipo_video')}): pedido «{str(c.get('pedido', ''))[:160]}» · ideia: "
                      f"{str(c.get('conceito') or '—')[:200]}" + (f" · gancho «{str(c['gancho'])[:80]}»" if c.get("gancho") else "")
                      + f" · nota do dono: {c.get('nota_dono', '—')}")
    if linhas:
        linhas.append("  (a ideia inspira; a forma, as transições e a trilha deste filme são novas)")
    return "\n".join(linhas)
