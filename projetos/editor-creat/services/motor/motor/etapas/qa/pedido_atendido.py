"""pedido_atendido (15/12, onda 3 da releitura, itens 1, 3 e 8): o que o dono pediu é conferido item a item no EDL da versão.

Por que existe: a conferência não sabia o que o dono tinha pedido. Em "marcos 71" a v8 tirou o @ a pedido dele, a conferência
barrou por `c_arroba_fecho` e a v9 devolveu o @; «Mude a música também» (v11) saiu com a mesma trilha, sem aviso; o «Manter 4:5»
virou 9:16. A onda 1 criou a lista viva dos pedidos do projeto (projetos.dados["pedidos"], motor/pedido.py) e a direção já não
monta versão que deixa pedido de fora; mas a correção automática, o conserto rápido e a remontagem chegam aqui por outro caminho.
Esta checagem é a última trava: cada item vivo da lista (não revogado) contra o EDL que vai ser entregue.

O que confere (a régua é `pedido.atende`, a mesma da direção, num lugar só): sem logo, sem @ / com @, trilha trocada, música
fora, volume da música, formato, velocidade da fala e gancho novo. Itens de mudança comparam com a assinatura da versão de antes
do pedido (`pedido.antes`, gravada quando o pedido entrou).

Resultado por item: atendido (vai para o relatório), não atendido (SEGURA a entrega), não conferível (sem a versão de antes, ou
gancho novo quando a versão de antes não tinha gancho: só informa), avisado (o editor disse antes de montar que não faz,
`possivel: false`: aparece, não segura) e desfeito (15/12: item de mudança atendido numa versão anterior que voltou ao que era;
aparece, não segura, porque «volta a música de antes» não vira item no leitor).

De onde vem a lista: `c.contexto["pedidos"]` (a etapa de QA lê do banco). Sem o contexto (conferência chamada direto, prova
de EDL), as restrições vivas que a direção grava no EDL (`origem.restricoes`, e o formato em `origem.formato_pedido`).
"""
from __future__ import annotations

from motor import pedido as PED

ID, BLOQUEIA = "pedido_atendido", True

_FECHO = ("sem_logo", "com_logo", "sem_arroba", "com_arroba")
_ROTULO = {i[0]: i[2] for i in PED.ITENS}


def itens_do_edl(edl: dict) -> list[dict]:
    """Sem a lista do banco: as restrições vivas gravadas no EDL viram um pedido só (sem a versão de antes)."""
    o = edl.get("origem") or {}
    tipos = {i[0]: i[3] for i in PED.ITENS}
    itens = []
    for ident in o.get("restricoes") or []:
        if ident == "formato":
            if o.get("formato_pedido"):
                itens.append({"id": "formato", "texto": f"Formato {o['formato_pedido']}", "tipo": "restricao",
                              "possivel": True, "valor": o["formato_pedido"], "estado": "aberto"})
            continue
        if tipos.get(ident) == "restricao":
            itens.append({"id": ident, "texto": _ROTULO.get(ident, ident), "tipo": "restricao", "possivel": True, "estado": "aberto"})
    if not itens:
        return []
    return [{"id": "edl", "texto": str(o.get("pedido") or "restrições vivas do projeto")[:160], "itens": itens, "antes": None}]


def _num(v) -> int | None:
    try:
        return int("".join(ch for ch in str(v or "") if ch.isdigit()) or "x")
    except ValueError:
        return None


def atendidos_antes(pedidos: list[dict] | None, versao: str | None, ler_edl, max_versoes: int = 12) -> dict[str, list[str]]:
    """15/12 (fechamento da onda 3): {pedido: [itens de MUDANÇA já atendidos numa versão anterior]}. Lê os EDLs das versões
    desde a que respondeu ao pedido (`respondido_em`) até a anterior à atual (`ler_edl(n)` devolve o EDL da versão n ou levanta)
    e passa a mesma régua (`pedido.atende`). Versão que não se lê fica de fora. Sem a versão atual, devolve {}."""
    atual = _num(versao)
    out: dict[str, list[str]] = {}
    if atual is None:
        return out
    cache: dict[int, dict | None] = {}

    def edl_de(n):
        if n not in cache:
            try:
                cache[n] = ler_edl(n)
            except Exception:  # noqa: BLE001 - versão sem EDL guardado: não prova nada
                cache[n] = None
        return cache[n]
    for p in pedidos or []:
        if not isinstance(p, dict) or p.get("estado") == "revogado":
            continue
        ini = _num(p.get("respondido_em"))
        if ini is None or ini >= atual:
            continue
        antes = p.get("antes") if isinstance(p.get("antes"), dict) else None
        mud = [i for i in p.get("itens") or [] if isinstance(i, dict) and i.get("tipo") == "mudanca" and i.get("estado") != "revogado"]
        for n in range(max(ini, atual - max_versoes), atual):
            if not mud:                                    # só restrições (ou tudo já achado): nenhum EDL a mais é lido
                break
            e = edl_de(n)
            if e is None:
                continue
            for i in list(mud):
                if PED.atende(i, e, antes) is True:
                    out.setdefault(p.get("id"), []).append(i.get("id"))
                    mud.remove(i)
    return out


def conferir(edl: dict, pedidos: list[dict] | None, atendidos: dict | None = None) -> dict:
    """Função pura: cada item vivo dos pedidos contra o EDL. Devolve {ok, bloqueia, valor, detalhe}.
    15/12 (fechamento da onda 3): `atendidos` = {pedido: [itens de mudança já atendidos numa versão anterior]}
    (`atendidos_antes`). Item de MUDANÇA (trocar a música, gancho novo, volume, fala mais rápida) que já foi atendido e agora
    voltou ao que era vira "desfeito": aparece, não segura. Antes ficava vivo para sempre e segurava toda versão que não
    diferisse do `antes` daquele pedido; quando o dono pede «volta a música de antes» o leitor não gera item nenhum (conferido
    em pedido.ler), e a versão certa ficava presa. As restrições (sem logo, sem/com @, sem música, formato, fala natural) seguem
    segurando sempre."""
    linhas = []
    atendidos = atendidos or {}
    for p in pedidos or []:
        if not isinstance(p, dict) or p.get("estado") == "revogado":
            continue
        antes = p.get("antes") if isinstance(p.get("antes"), dict) else None
        for i in p.get("itens") or []:
            if not isinstance(i, dict) or i.get("estado") == "revogado":
                continue
            ident = i.get("id")
            texto = str(i.get("texto") or _ROTULO.get(ident) or ident)
            if ident == "gancho_novo" and not (antes or {}).get("gancho"):
                r = None                      # sem gancho na versão de antes não há com o que comparar (como na direção)
            else:
                r = PED.atende(i, edl, antes)
            possivel = i.get("possivel", True) is not False
            if r is True:
                estado = "atendido"
            elif r is None:
                estado = "nao_conferivel" if possivel else "avisado"
            elif i.get("tipo") == "mudanca" and ident in (atendidos.get(p.get("id")) or ()):
                estado = "desfeito"
            else:
                estado = "nao_atendido" if possivel else "avisado"
            linhas.append({"pedido": p.get("id"), "pedido_texto": str(p.get("texto") or "")[:120], "item": ident, "texto": texto,
                           "estado": estado})
    feitos = [x for x in linhas if x["estado"] == "atendido"]
    faltam = [x for x in linhas if x["estado"] == "nao_atendido"]
    avisados = [x for x in linhas if x["estado"] == "avisado"]
    nao_conf = [x for x in linhas if x["estado"] == "nao_conferivel"]
    desfeitos = [x for x in linhas if x["estado"] == "desfeito"]
    valor = {"itens": linhas, "atendidos": len(feitos), "nao_atendidos": len(faltam)}
    if not linhas:
        return {"ok": True, "valor": valor, "detalhe": "nenhum pedido vivo do dono para conferir neste filme"}

    def lista(xs):
        return ", ".join(f"«{x['texto']}» ({x['pedido']})" for x in xs[:6])
    conferidos = len(feitos) + len(faltam)
    det = f"pedido do dono conferido no EDL: {len(feitos)} de {conferidos} item(ns) atendido(s)"
    if feitos:
        det += f"; atendido: {lista(feitos)}"
    if faltam:
        det += f"; NÃO atendido: {lista(faltam)}"
    if avisados:
        det += f"; o editor avisou antes que não faz: {lista(avisados)}"
    if nao_conf:
        det += f"; sem como conferir no EDL: {lista(nao_conf)}"
    if desfeitos:
        det += (f"; atendido numa versão anterior e agora voltou ao que era (se o dono pediu para voltar, está certo): "
                f"{lista(desfeitos)}")
    if faltam:
        return {"ok": False, "bloqueia": True, "valor": valor, "detalhe": det}
    if avisados or desfeitos:
        return {"ok": False, "bloqueia": False, "valor": valor, "detalhe": det}
    return {"ok": True, "valor": valor, "detalhe": det}


def _quadros(c, linhas) -> list[str]:
    """Quadro do filme novo onde o item se vê (fecho para logo e @; gancho para gancho novo): no máximo 2."""
    evid = []
    try:
        if c.final is None or not c.final.exists():
            return evid
    except Exception:  # noqa: BLE001
        return evid
    ids = {x["item"] for x in linhas}
    alvos = []
    if ids & set(_FECHO):
        fe = [m for m in c.edl.get("motion") or [] if str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho"]
        if fe:
            alvos.append(("fecho", min(float(fe[0]["de"]) + 1.0, float(fe[0].get("ate") or fe[0]["de"]) - 0.1)))
    if "gancho_novo" in ids:
        g = [m for m in c.edl.get("motion") or [] if m.get("modelo") == "gancho" or m.get("id") == "gancho"]
        if g:
            alvos.append(("gancho", float(g[0]["de"]) + 0.6))
    for nome, t in alvos[:2]:
        try:
            q = c.quadro(t)
            if q is not None:
                evid.append(c.salvar_quadro(q, f"pedido_{nome}.jpg"))
        except Exception:  # noqa: BLE001, S112 - o quadro é prova a mais; o resultado do item vale sem ele
            continue
    return evid


def checar(c):
    ctx = getattr(c, "contexto", None) or {}
    pedidos = ctx.get("pedidos")
    fonte = "lista viva do projeto"
    if pedidos is None:
        pedidos, fonte = itens_do_edl(c.edl), "restrições gravadas no EDL"
    r = conferir(c.edl, pedidos, ctx.get("atendidos_antes"))
    r.setdefault("valor", {})["fonte"] = fonte
    linhas = [x for x in r["valor"].get("itens") or [] if x["estado"] in ("atendido", "nao_atendido")]
    ev = _quadros(c, linhas) if linhas else []
    if ev:
        r["evidencia"] = ev
    return r
