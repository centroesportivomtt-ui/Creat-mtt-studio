"""taxa_fala (15/12, onda 3 da releitura, item 15): fala acelerada acima de 1,1x sem decisão do diretor avisa.

Por que existe: 91 de 108 EDLs do ar saíram com a fala a 1,1x ou mais. A v5 do comunicado da loja de motos tinha todas as
peças de voz a 1,2x e o dono escreveu «Vídeo todo acelerado, fora de tempo». A regra da casa é acelerar «quando ajudar»
(1,1x a 1,2x); o resolvedor fez disso o padrão (`vel_fala or 1.1`) e ainda sobe até 1,2x para caber no alvo de duração
(aviso «fala acelerada de X para Y para caber no alvo»). A onda 4 troca o padrão para 1,0; esta checagem é a régua que mostra.

O que conta como decisão (qualquer uma libera até o valor decidido):
- a direção da versão traz `vel_fala` escrito pelo diretor (`contexto["direcao"]`, lido do direcao_<n>.json na etapa), ou
  `vel_fala` num bloco da direção (trecho a trecho, como a onda 4 pede);
- o EDL traz `origem.vel_diretor` (número ou {bloco: vel}) ou `qa.vel_confirmada: true` (o dono confirmou à mão);
- o dono pediu fala mais rápida (item vivo `fala_mais_rapida` na lista de pedidos do projeto).
Acelerar além do decidido para caber no tempo nunca é decisão: avisa sempre.

Mede também palavras por segundo de fala (legenda / tempo de voz) e põe no valor, para calibrar (sem segurar nada).
Só avisa (BLOQUEIA = False): «fala natural» pedida pelo dono é conferida e segurada por `pedido_atendido`.

16/12 (onda 4 da releitura, frente de ritmo): o padrão virou 1,0 (motor/etapas/direcao.py, `PADRAO_VEL_FALA`). A régua desceu
junto: QUALQUER aceleração acima de 1,0x sem decisão avisa (antes 1,1x passava calado, e era justamente o 1,1 padrão que acelerava
91 de 108 filmes). E acelerar para caber no tempo avisa sempre, mesmo com decisão do diretor: a decisão é sobre o trecho, não
sobre a duração (para caber, corta fala).
"""
from __future__ import annotations

import re

ID, BLOQUEIA = "taxa_fala", False

LIMITE_VEL = 1.0                  # 16/12: o padrão é 1,0; acima disto (com folga de 0,005) precisa de decisão (era 1,1)
FOLGA = 0.005
_PARA_CABER = re.compile(r"fala acelerada de ([\d.,]+)x para ([\d.,]+)x para caber")


def _f(x) -> float | None:
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None


def medir_edl(edl: dict) -> dict:
    """Função pura: velocidade da fala por peça e no filme, trechos acima de 1,1x e palavras por segundo de fala."""
    voz = edl.get("voz") or []
    pecas = [(v.get("id"), v.get("bloco"), float(v.get("vel") or edl.get("vel_fala") or 1.0), float(v["t1"]) - float(v["t0"]))
             for v in voz if v.get("t0") is not None and v.get("t1") is not None]
    tempo = sum(d for *_, d in pecas)
    vel_max = max((x[2] for x in pecas), default=float(edl.get("vel_fala") or 1.0))
    vel_media = (sum(x[2] * x[3] for x in pecas) / tempo) if tempo > 0 else float(edl.get("vel_fala") or 1.0)
    acima = [{"id": i, "bloco": b, "vel": round(vel, 3)} for i, b, vel, _ in pecas if vel > LIMITE_VEL + FOLGA]
    n_pal = len((edl.get("legendas") or {}).get("palavras") or [])
    caber = None
    for a in (edl.get("origem") or {}).get("avisos") or []:
        m = _PARA_CABER.search(str(a))
        if m:
            caber = {"de": _f(m.group(1)), "para": _f(m.group(2))}
    return {"vel_max": round(vel_max, 3), "vel_media": round(vel_media, 3), "acima": acima,
            "tempo_fala_s": round(tempo, 2), "palavras_por_s": round(n_pal / tempo, 2) if tempo > 0 and n_pal else None,
            "acelerou_para_caber": caber}


def decisao(edl: dict, direcao: dict | None = None, pedidos: list | None = None) -> dict:
    """Função pura: o que libera a aceleração. {geral: vel ou None, por_bloco: {bloco: vel}, dono: bool, confirmada: bool, fonte}."""
    out: dict = {"geral": None, "por_bloco": {}, "dono": False, "confirmada": bool((edl.get("qa") or {}).get("vel_confirmada")),
                 "fonte": []}
    if isinstance(direcao, dict):
        if _f(direcao.get("vel_fala")) is not None:
            out["geral"] = _f(direcao["vel_fala"])
            out["fonte"].append("direção")
        for b in direcao.get("blocos") or []:
            if isinstance(b, dict) and b.get("id") and _f(b.get("vel_fala")) is not None:
                out["por_bloco"][str(b["id"])] = _f(b["vel_fala"])
        if out["por_bloco"]:
            out["fonte"].append("direção por bloco")
    vd = (edl.get("origem") or {}).get("vel_diretor")
    if _f(vd) is not None:
        out["geral"] = max(out["geral"] or 0, _f(vd))
        out["fonte"].append("origem.vel_diretor")
    elif isinstance(vd, dict):
        for k, x in vd.items():
            if _f(x) is not None:
                out["por_bloco"][str(k)] = _f(x)
        out["fonte"].append("origem.vel_diretor por bloco")
    for p in pedidos or []:
        for i in p.get("itens") or []:
            if i.get("id") == "fala_mais_rapida" and i.get("estado") != "revogado":
                out["dono"] = True
    if out["dono"]:
        out["fonte"].append("pedido do dono")
    if out["confirmada"]:
        out["fonte"].append("qa.vel_confirmada")
    return out


def conferir_edl(edl: dict, direcao: dict | None = None, pedidos: list | None = None) -> dict:
    """A régua no EDL (sem vídeo). Peça acima de 1,1x sem decisão, ou acima do valor decidido, avisa."""
    m = medir_edl(edl)
    d = decisao(edl, direcao, pedidos)
    sem_decisao = []
    for p in m["acima"]:
        if d["dono"] or d["confirmada"]:
            continue
        teto = d["por_bloco"].get(str(p.get("bloco")), d["geral"])
        if teto is None or p["vel"] > teto + FOLGA:
            sem_decisao.append(dict(p, decidido=teto))
    valor = {**m, "decisao": d, "sem_decisao": len(sem_decisao)}
    caber = m["acelerou_para_caber"]
    if caber and caber.get("para") and caber["para"] > (caber.get("de") or 1.0) + FOLGA and not d["confirmada"]:
        # 16/12: acelerar para caber no tempo nunca é decisão, nem com o diretor tendo escolhido a velocidade do trecho
        det = (f"o motor acelerou a fala de {caber['de']:.2f}x para {caber['para']:.2f}x para caber no tempo: para caber, corte fala; "
               "não acelere")
        if sem_decisao:
            det += f" ({len(sem_decisao)} peça(s) acima de {LIMITE_VEL:.1f}x sem decisão)"
        return {"ok": False, "valor": valor, "detalhe": det}
    if not sem_decisao:
        if m["acima"]:
            det = f"fala a até {m['vel_max']:.2f}x por decisão ({', '.join(d['fonte'])})"
        else:
            det = f"fala a até {m['vel_max']:.2f}x (sem aceleração acima de {LIMITE_VEL:.1f}x)"
        return {"ok": True, "valor": valor, "detalhe": det}
    decidido = {x["decidido"] for x in sem_decisao}
    det = (f"fala acelerada sem decisão do diretor: {len(sem_decisao)} de {len(edl.get('voz') or [])} peça(s) acima de {LIMITE_VEL:.1f}x "
           f"(até {max(x['vel'] for x in sem_decisao):.2f}x")
    det += (")" if decidido == {None} else f"; o diretor decidiu {', '.join(f'{x:.2f}x' for x in sorted(v for v in decidido if v is not None))})")
    return {"ok": False, "valor": valor, "detalhe": det}


def checar(c):
    ctx = getattr(c, "contexto", None) or {}
    return conferir_edl(c.edl, ctx.get("direcao"), ctx.get("pedidos"))
