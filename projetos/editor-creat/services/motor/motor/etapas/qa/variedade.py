"""variedade (15/12, onda 3 da releitura, itens 5 e 6; régua da onda 5): o filme não pode repetir a cara dos últimos.

Por que existe: o dono, 15/12: «os ajustes e as edições são sempre no mesmo padrão». Nos 108 EDLs do ar o gancho tinha 2,3 s
e "// creat.MTT" em 95 de 95, o fecho 3,6 s com a logo da creat em 91, a mesma trilha ("70 Abas") em 108 de 108 e "loja" em
80% dos planos, de supermercado a academia. Ninguém comparava um filme com os anteriores.

O que compara (a assinatura do filme, lida do EDL):
- família do gancho: modelo, risco (troca) e sobrelinha;
- fecho: modelo, logo, @ e duração;
- legenda: modelo (e letra por letra);
- trilha: o arquivo;
- cor: o look mais usado nos planos;
- transições: o conjunto de transições de bloco (repete quando a semelhança de Jaccard passa de 75%).
Contra os últimos 3 filmes do MESMO cliente e os últimos 5 no geral (outros projetos; de cada projeto vale a versão entregue
ou, sem ela, a mais nova), lidos dos EDLs guardados (`saidas/<p>/<v>/edl.json`). O próprio projeto fica de fora: as versões
dele são o mesmo filme. Campo que o dono mandou manter no pedido mais novo («mantém a música») não conta como repetição.

Só avisa (BLOQUEIA = False): a recusa automática da repetição é da onda 5, quando o diretor tiver como escolher a forma
(contrato aberto, linguagens). Antes disso segurar só criaria laço sem saída.
"""
from __future__ import annotations

import json
import pathlib
import re
from collections import Counter

ID, BLOQUEIA = "variedade", False

N_CLIENTE, N_GERAL = 3, 5
JACCARD_REPETE = 0.75
CAMPOS = ("gancho", "fecho", "legenda", "trilha", "cor", "transicoes")
_NOMES = {"gancho": "família do gancho", "fecho": "fecho", "legenda": "legenda", "trilha": "trilha", "cor": "cor",
          "transicoes": "transições"}
_EFEITOS = ("bloom", "impacto", "flash")          # efeito de pico, não transição de bloco
# campo da direção protegido no pedido ("manter") -> campos da assinatura
_MANTER = {"trilha": ("trilha",), "gancho": ("gancho",), "fecho": ("fecho",), "estilo": ("legenda", "cor"), "letras": ("legenda",)}


def _norm(s) -> str:
    return " ".join(re.sub(r"[^\w@/.]+", " ", str(s or "").lower()).split())


def assinatura(edl: dict) -> dict:
    """Função pura: a cara do filme em seis campos (None = o filme não tem aquilo)."""
    motion = edl.get("motion") or []
    g = next((m for m in motion if str(m.get("modelo") or "").startswith("gancho") or m.get("id") == "gancho"), None)
    gancho = None
    if g:
        pr = g.get("props") or {}
        gancho = str(g.get("modelo") or "gancho") + ("+risco" if pr.get("troca") else "") + (
            f"+sobre:{_norm(pr['sobrelinha'])}" if pr.get("sobrelinha") else "")
    f = next((m for m in motion if str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho"), None)
    fecho = None
    if f:
        pr = f.get("props") or {}
        dur = float(f.get("ate") or 0) - float(f.get("de") or 0)
        fecho = (str(f.get("modelo") or "fecho") + ("+logo" if pr.get("logo") else "") + ("+@" if "@" in json.dumps(pr, ensure_ascii=False) else "")
                 + f"+{dur:.1f}s")
    lg = edl.get("legendas") or {}
    legenda = (str(lg["modelo"]) + ("+letras" if lg.get("letras") else "")) if lg.get("modelo") else None
    ch = (edl.get("trilha") or {}).get("chave")
    trilha = pathlib.PurePosixPath(str(ch)).stem if ch else None
    cores = Counter(str(p.get("cor")) for p in edl.get("planos") or [] if p.get("cor"))
    cor = cores.most_common(1)[0][0] if cores else None
    trans = sorted({(f"{x.get('tipo')}:{x['nome']}" if x.get("nome") else str(x.get("tipo")))
                    for x in edl.get("fx") or [] if x.get("tipo") and x.get("tipo") not in _EFEITOS})
    return {"gancho": gancho, "fecho": fecho, "legenda": legenda, "trilha": trilha, "cor": cor, "transicoes": trans}


def repete(campo: str, a, b) -> bool:
    """O campo é o mesmo nos dois filmes? Transições: Jaccard >= 75% (dois conjuntos vazios não contam)."""
    if a is None or b is None:
        return False
    if campo == "transicoes":
        sa, sb = set(a), set(b)
        return bool(sa and sb) and len(sa & sb) / len(sa | sb) >= JACCARD_REPETE
    return a == b


def cliente_do_edl(edl: dict) -> str:
    """De quem é o filme: `origem.marca.slug`; EDL antigo de cliente, o cliente citado na tela; senão, a casa."""
    from motor import marca as MARCA
    s = ((edl.get("origem") or {}).get("marca") or {}).get("slug")
    if s:
        return str(s)
    try:
        if MARCA.dona_do_edl(edl) == MARCA.CLIENTE:
            txt = json.dumps([m.get("props") for m in edl.get("motion") or [] if not str(m.get("modelo", "")).startswith("legenda")],
                             ensure_ascii=False)
            return MARCA._achar_cliente(txt, MARCA._clientes_conhecidos(None)) or MARCA.SLUG_CASA
    except Exception:  # noqa: BLE001, S110 - na dúvida, conta como da casa (compara com o geral do mesmo jeito)
        pass
    return MARCA.SLUG_CASA


def janela(cliente: str, historico: list[dict]) -> list[dict]:
    """Os filmes a comparar: os últimos 3 do mesmo cliente e os últimos 5 no geral (histórico do mais novo ao mais velho),
    sem repetir. Cada filme leva `motivo`: cliente, geral ou os dois."""
    do_cliente = [h for h in historico if h.get("cliente") == cliente][:N_CLIENTE]
    geral = historico[:N_GERAL]
    out, vistos = [], set()
    for h in do_cliente + geral:
        k = (h.get("projeto"), h.get("versao"))
        if k in vistos:
            continue
        vistos.add(k)
        out.append(dict(h, motivo="cliente e geral" if h in do_cliente and h in geral else "cliente" if h in do_cliente else "geral"))
    return out


def comparar(atual: dict, cliente: str, historico: list[dict], manter=()) -> dict:
    """Função pura: a assinatura `atual` contra a janela do histórico. Devolve {repetidos: {campo: [filmes]}, semelhanca: [...]}"""
    pular = {c for m in manter or () for c in _MANTER.get(m, ())}
    jan = janela(cliente, historico)
    repetidos: dict[str, list[str]] = {}
    sem = []
    for h in jan:
        ass = h.get("assinatura") or {}
        iguais = [c for c in CAMPOS if c not in pular and repete(c, atual.get(c), ass.get(c))]
        comparaveis = [c for c in CAMPOS if c not in pular and atual.get(c) is not None and ass.get(c) is not None]
        for c in iguais:
            repetidos.setdefault(c, []).append(f"{h.get('projeto')}/{h.get('versao')}")
        sem.append({"filme": f"{h.get('projeto')}/{h.get('versao')}", "cliente": h.get("cliente"), "motivo": h["motivo"],
                    "iguais": iguais, "semelhanca": round(len(iguais) / len(comparaveis), 2) if comparaveis else None})
    return {"repetidos": repetidos, "semelhanca": sem, "comparados": len(jan), "pulados": sorted(pular)}


def conferir(edl: dict, historico: list[dict] | None, manter=()) -> dict:
    atual = assinatura(edl)
    cliente = cliente_do_edl(edl)
    if not historico:
        return {"ok": True, "valor": {"assinatura": atual, "cliente": cliente, "comparados": 0},
                "detalhe": "sem filmes anteriores guardados para comparar"}
    r = comparar(atual, cliente, historico, manter)
    valor = {"assinatura": atual, "cliente": cliente, **r}
    if not r["repetidos"]:
        return {"ok": True, "valor": valor,
                "detalhe": f"nenhum campo repete os últimos {r['comparados']} filme(s) (3 do cliente, 5 no geral)"}
    partes = []
    for c in CAMPOS:
        fs = r["repetidos"].get(c)
        if fs:
            v = atual[c] if c != "transicoes" else ", ".join(atual[c])
            partes.append(f"{_NOMES[c]} «{str(v)[:60]}» em {len(fs)} de {r['comparados']}")
    mais = max((s for s in r["semelhanca"] if s["semelhanca"] is not None), key=lambda s: s["semelhanca"], default=None)
    det = "repete a cara dos últimos filmes: " + "; ".join(partes)
    if mais:
        det += f"; o mais parecido é {mais['filme']} ({mais['semelhanca']:.0%} dos campos iguais)"
    return {"ok": False, "valor": valor, "detalhe": det}


# ------------------------------------------------------------------ histórico (EDLs guardados)
def carregar_historico(arm, con, projeto_atual: str | None, *, limite: int = 12) -> list[dict]:
    """Os últimos filmes de OUTROS projetos, do mais novo ao mais velho: de cada projeto a versão entregue (a mais nova entre
    as entregues) ou, sem ela, a versão mais nova com EDL guardado. Lê no máximo `limite` projetos. Nunca levanta."""
    out = []
    try:
        projs = con.execute("SELECT id FROM projetos WHERE id != ? ORDER BY COALESCE(atualizado, criado) DESC, criado DESC",
                            (projeto_atual or "",)).fetchall()
    except Exception:  # noqa: BLE001 - sem o banco, sem histórico (a checagem diz que não comparou)
        return out
    for row in projs[: limite * 2]:
        p = row["id"] if hasattr(row, "keys") else row[0]
        try:
            vs = con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (p,)).fetchall()
        except Exception:  # noqa: BLE001, S112
            continue
        num = lambda r: int(re.sub(r"\D", "", str(r["id"] if hasattr(r, "keys") else r[0])) or 0)
        est = lambda r: str(r["estado"] if hasattr(r, "keys") else r[1])
        ordem = sorted(vs, key=lambda r: (est(r) == "entregue", num(r)), reverse=True)
        for r in ordem:
            v = f"v{num(r)}"
            try:
                edl = arm.ler_json(f"saidas/{p}/{v}/edl.json")
            except Exception:  # noqa: BLE001, S112 - sem EDL guardado: tenta a versão anterior
                continue
            if isinstance(edl, dict):
                out.append({"projeto": p, "versao": v, "cliente": cliente_do_edl(edl), "assinatura": assinatura(edl)})
                break
        if len(out) >= limite:
            break
    return out


def checar(c):
    ctx = getattr(c, "contexto", None) or {}
    pedidos = ctx.get("pedidos") or []
    manter = (pedidos[-1].get("manter") or []) if pedidos and isinstance(pedidos[-1], dict) else []
    return conferir(c.edl, ctx.get("historico"), manter)
