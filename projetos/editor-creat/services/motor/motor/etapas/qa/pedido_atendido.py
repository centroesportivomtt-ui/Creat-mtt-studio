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

import re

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


# ------------------------------------------------------------------ 17/12 (onda 11, frente A2): o conceito do pedido
# A direção grava em `origem.itens_pedido` (motor/itens_pedido.py) o que o pedido exige ver: a janela que vira tela, as palavras
# que saem do microfone, o título atrás da pessoa. Cada item é conferido em duas camadas:
#   1. EDL: o efeito que realiza o item existe, cai no tempo do item e a montagem o fez (montagem.json, composicao.efeitos[]).
#      Faltou = NÃO atendido, sem gastar nada.
#   2. Olho de IA: quadros do filme final dentro do tempo do item, uma chamada só para todos os itens, sim/não por item com
#      justificativa curta (o mesmo provedor de visão do olho_ia: Claude ou Gemini). "Não" com confiança >= 0,7 = NÃO atendido.
#      Sem provedor, desligado, acima do teto ou versão que já reprovou: o item fica "visto só no EDL" (não segura).
# Item NÃO atendido SEGURA a entrega com o motivo em linguagem simples; o conserto local tenta pôr o efeito antes do diretor.
CONFIANCA_MIN = 0.7
# 18/12 (nota do diretor de produção, prova 8): o tempo pedido de um efeito é intenção de direção, não sincronia de lábio. Só é
# "fora do tempo pedido" o efeito que fica a mais de 1,5 s da janela pedida (cai em outra frase); 1 s de folga não barra o filme.
TOLERANCIA_TEMPO_S = 1.5
QUADROS_POR_ITEM = 2
LARGURA_QUADRO = 540
VERSAO_OLHO = "pa1"
NOME_EFEITO = {"janela_tela": "janela que vira tela", "texto_objeto": "palavras no microfone/fone", "texto_atras": "título atrás da pessoa"}

SISTEMA_ITENS = (
    "Você confere se um filme vertical cumpre o que o cliente pediu. Para cada ITEM você recebe a descrição, o que se vê no quadro "
    "quando ele está atendido e os quadros do filme no tempo em que ele deve aparecer (etiquetados com o id do item). Responda, "
    "para cada item, se ele aparece DE VERDADE nos quadros (atendido true/false), com uma justificativa curta do que você vê "
    "(até 30 palavras, em português do Brasil) e sua confiança de 0 a 1. Seja rigoroso: efeito que mal aparece, aparece em outro "
    "lugar do quadro ou não dá para reconhecer conta como não atendido. Não invente o que não está nos quadros.")
ESQUEMA_ITENS = {
    "type": "object", "additionalProperties": False, "required": ["itens"],
    "properties": {"itens": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "atendido", "confianca", "justificativa"],
        "properties": {"id": {"type": "string"}, "atendido": {"type": "boolean"}, "confianca": {"type": "number"},
                       "justificativa": {"type": "string"}}}}},
}


def itens_pedido(edl: dict) -> list[dict]:
    return [i for i in (edl.get("origem") or {}).get("itens_pedido") or [] if isinstance(i, dict) and i.get("id")]


def _efeito_no_edl(edl: dict, it: dict) -> dict | None:
    ref = it.get("ref")
    if not ref:
        return None
    if it.get("efeito") == "texto_atras":
        # 22/12: no filme em que o recorte da pessoa foi reprovado (`origem.sem_atras`) o título fica na frente; ele não «sumiu»
        sem_atras = bool((edl.get("origem") or {}).get("sem_atras"))
        return next((m for m in edl.get("motion") or [] if m.get("id") == ref and (m.get("atras") or sem_atras)), None)
    return next((e for e in edl.get("efeitos") or [] if e.get("id") == ref), None)


def _rel_montagem(montagem: dict | None) -> dict | None:
    """{id do efeito: relatório da composição} ou None quando a montagem não deixou relatório de efeitos."""
    comp = (montagem or {}).get("composicao") if isinstance(montagem, dict) else None
    efs = comp.get("efeitos") if isinstance(comp, dict) else None
    if not isinstance(efs, list):
        return None
    return {r.get("id"): r for r in efs if isinstance(r, dict)}


def conferir_itens_edl(edl: dict, montagem: dict | None = None) -> list[dict]:
    """Camada 1 (pura, sem custo): cada item de `origem.itens_pedido` contra o EDL e o relatório da montagem.
    estado: "no_edl" (o efeito está lá, no tempo, e a montagem não disse que falhou), "nao_atendido" (com `motivo` em frase
    simples) ou "so_quadro" (item sem efeito ligado: só o olho de IA confere)."""
    rel = _rel_montagem(montagem)
    out = []
    for it in itens_pedido(edl):
        linha = {"id": it["id"], "descricao": str(it.get("descricao") or it["id"])[:200], "efeito": it.get("efeito"),
                 "bloco": it.get("bloco"), "ref": it.get("ref"), "quando": it.get("quando"),
                 "verificar": str(it.get("verificar") or "")[:240], "sentido": (it.get("spec") or {}).get("sentido")}
        if it.get("desistido"):           # 18/12 (prova 7): o diretor tentou, não coube; sai da conta (não segura)
            linha.update(estado="desistido", motivo=f"sai do filme: {it['desistido']}")
        elif not it.get("efeito"):
            linha["estado"] = "so_quadro"
        elif it.get("entrou") is False or not it.get("ref"):
            linha.update(estado="nao_atendido", motivo=f"o efeito não entrou no filme: {it.get('motivo') or 'ficou de fora na direção'}")
        else:
            e = _efeito_no_edl(edl, it)
            q = it.get("quando") or [None, None]
            if e is None:
                linha.update(estado="nao_atendido", motivo="o efeito sumiu do filme (não está mais no EDL desta versão)")
            elif q[0] is not None and (float(e.get("ate") or 0) < float(q[0]) - TOLERANCIA_TEMPO_S
                                       or float(e.get("de") or 0) > float(q[1]) + TOLERANCIA_TEMPO_S):
                linha.update(estado="nao_atendido", motivo=f"o efeito está fora do tempo pedido ({_br(q[0])} a {_br(q[1])} s)")
            elif (rel is not None and e.get("id") in rel and rel[e["id"]].get("feito") is False
                  and rel[e["id"]].get("decisao") != "fora do trecho composto"):   # trecho de prévia: não é falha do efeito
                dec = str(rel[e["id"]].get("decisao") or rel[e["id"]].get("motivo") or "a montagem não conseguiu fazer")
                linha.update(estado="nao_atendido", motivo=f"a montagem não fez o efeito: {dec[:160]}")
            else:
                linha.update(estado="no_edl", quando=[e.get("de"), e.get("ate")], sentido=e.get("sentido") or linha.get("sentido"))
                if ((rel or {}).get(e.get("id")) or {}).get("cartao"):
                    linha["cartao"] = True                   # 22/12: a cena não tinha tela; o vídeo abriu num cartão na frente
        out.append(linha)
    return out


def _br(x) -> str:
    try:
        return f"{float(x):.1f}".replace(".", ",")
    except (TypeError, ValueError):
        return "?"


# 18/12 (prova 9): o texto_objeto voa só no começo do efeito (montagem/efeitos.desenhar_texto_objeto: a palavra sai da boca e
# pousa no título em ~0,7 s, ou entra no fone e some). Aos 40% e 75% o olho via o título parado ou nada e dizia «legenda estática,
# sem o efeito». Os quadros desse efeito caem DURANTE o voo, e o olho é avisado de que são uma sequência no tempo.
FRACOES_VOO = {"sai": (0.12, 0.26, 0.6), "entra": (0.22, 0.38, 0.52)}   # entra: o voo vai até ~0,6 da duração (efeitos.py)


def tempos_do_item(linha: dict, duracao: float, n: int = QUADROS_POR_ITEM) -> list[float]:
    q = linha.get("quando")
    if q and q[0] is not None and q[1] is not None and float(q[1]) > float(q[0]) and linha.get("efeito") == "texto_objeto":
        a, b = float(q[0]), float(q[1])
        fr = FRACOES_VOO["entra" if linha.get("sentido") == "entra" else "sai"]
        return [round(a + (b - a) * f, 3) for f in fr]
    if q and q[0] is not None and q[1] is not None and float(q[1]) > float(q[0]):
        a, b = float(q[0]), float(q[1])
        return [round(a + (b - a) * f, 3) for f in ((0.4, 0.75) if n == 2 else [(k + 1) / (n + 1) for k in range(n)])]
    d = max(float(duracao or 0), 1.0)              # item sem tempo (só no quadro): espalhado pelo filme, fora do fecho
    return [round(d * f, 3) for f in (0.15, 0.4, 0.65)]


def revisores_visao(cfg) -> list[str]:
    from motor.etapas.qa import olho_ia
    return olho_ia.revisores(cfg)


def _perguntar_anthropic(cfg, imagens: list[bytes], texto: str) -> tuple[dict, dict]:
    import base64

    from motor.cerebro.anthropic_api import CerebroAnthropic
    from motor.etapas.qa import olho_ia
    cer = CerebroAnthropic(cfg)
    cer.cli = cer.cli.with_options(timeout=180, max_retries=1)
    cer._sem_gramatica = False
    conteudo = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(b).decode()}}
                for b in imagens]
    conteudo.append({"type": "text", "text": texto})
    corpo = {"system": [{"type": "text", "text": SISTEMA_ITENS}], "messages": [{"role": "user", "content": conteudo}]}
    modelo = olho_ia.modelo_de(cfg, "anthropic")
    bruto, uso = cer._chamar(modelo, "low", corpo, ESQUEMA_ITENS, 6000)
    return cer._conserta(modelo, "low", corpo, ESQUEMA_ITENS, bruto, uso, tentativas=1)


def _perguntar_gemini(cfg, imagens: list[bytes], texto: str) -> tuple[dict, dict]:
    import base64
    import json

    import jsonschema

    from motor.cerebro import gemini_vertex as _G
    from motor.cerebro.anthropic_api import contrato_texto
    g = _G.CerebroGemini(cfg)
    partes = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.standard_b64encode(b).decode()}} for b in imagens]
    partes += [texto, "Responda APENAS com um objeto JSON que cumpra este contrato:\n" + contrato_texto(ESQUEMA_ITENS)]
    bruto, uso = g._gerar(SISTEMA_ITENS, partes, max_saida=16000, prazo_s=_G.PRAZO_OPCIONAL_S)   # 21/12: folga para o raciocínio
    obj = json.loads(_G._json(bruto))
    jsonschema.validate(obj, ESQUEMA_ITENS)
    return obj, uso


def perguntar_itens(provedor: str, cfg, imagens: list[bytes], texto: str) -> tuple[dict, dict]:
    """A chamada de visão (o teste troca por um provedor falso)."""
    return (_perguntar_gemini if provedor == "gemini" else _perguntar_anthropic)(cfg, imagens, texto)


def _cache_olho(cfg, chave: str):
    import pathlib
    return pathlib.Path(cfg.dados) / "cache" / "olho" / f"pedido_{chave}.{VERSAO_OLHO}.json"


LEITURAS_MAIORIA = 3        # 21/12 (prova 16): o item que o olho reprova é lido 3 vezes e vale a maioria


def chave_item(edl: dict, x: dict) -> str:
    """21/12 (prova 16, produção: «juiz que muda de nota sem o filme mudar gera volta inútil»): a impressão do que o olho vê de UM
    item: o item (o que verificar e quando), o efeito ligado no EDL e os planos debaixo dele. Igual = o mesmo trecho: o veredito
    da versão anterior vale de novo, sem chamar o olho (v48 5/5, v49 2/5, v50 3/5 com os mesmos efeitos)."""
    import hashlib
    import json
    q = x.get("quando") or [0, 0]
    try:
        a, b = float(q[0]), float(q[1])
    except (TypeError, ValueError, IndexError):
        a, b = 0.0, 0.0
    e = _efeito_no_edl(edl, x) if x.get("ref") else None
    pl = [{k: p.get(k) for k in ("fonte", "s0", "vel", "rampa", "enquadre", "estab", "estab_zoom", "cor", "janela")}
          for p in edl.get("planos") or [] if float(p.get("t0") or 0) < b and float(p.get("t1") or 0) > a]
    corpo = json.dumps([x.get("id"), x.get("verificar"), x.get("descricao"), [round(a, 2), round(b, 2)], e, pl, *(["cartao"] if x.get("cartao") else [])],
                       sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(corpo.encode()).hexdigest()[:32]


def _cache_item(cfg, chave: str):
    import pathlib
    return pathlib.Path(cfg.dados) / "cache" / "olho" / f"item_{chave}.{VERSAO_OLHO}.json"


def maioria(leituras: list[dict]) -> dict:
    """As leituras de um item -> o veredito da maioria, com a confiança média dela e a justificativa da mais confiante."""
    sim = [r for r in leituras if r.get("atendido")]
    nao = [r for r in leituras if not r.get("atendido")]
    lado = sim if len(sim) > len(nao) else nao
    melhor = max(lado, key=lambda r: float(r.get("confianca") or 0))
    return {"atendido": lado is sim, "confianca": round(sum(float(r.get("confianca") or 0) for r in lado) / len(lado), 2),
            "justificativa": melhor.get("justificativa", ""), "leituras": len(leituras), "votos": f"{len(sim)} sim, {len(nao)} não"}


def olhar_itens(c, linhas: list[dict]) -> dict:
    """Camada 2: o olho de IA nos itens que passaram no EDL (ou que só o quadro confere). Devolve
    {"respostas": {id: {atendido, confianca, justificativa}}, "uso": {...}|None, "nao_visto": motivo|None, "evidencia": [...]}."""
    import hashlib
    import json
    import os

    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia
    alvo = [x for x in linhas if x["estado"] in ("no_edl", "so_quadro")]
    out: dict = {"respostas": {}, "uso": None, "nao_visto": None, "evidencia": []}
    if not alvo:
        return out
    if os.environ.get("EDITOR_REVISAO_IA", "1").strip() == "0" or os.environ.get("EDITOR_PEDIDO_OLHO", "1").strip() == "0":
        out["nao_visto"] = "olho de IA desligado"
        return out
    if getattr(c, "ja_reprovou", False):
        out["nao_visto"] = "a versão já reprovou em outra conferência (não gasta em versão que vai ser refeita)"
        return out
    try:
        if c.final is None or not c.final.exists():
            out["nao_visto"] = "sem o filme final"
            return out
    except Exception:  # noqa: BLE001
        out["nao_visto"] = "sem o filme final"
        return out
    revs = revisores_visao(c.cfg)
    if not revs:
        out["nao_visto"] = "este motor está sem Claude e sem Gemini"
        return out
    # 21/12 (prova 16): o item cujo trecho não mudou herda o veredito guardado; só o resto vai ao olho
    chaves_item = {}
    for x in list(alvo):
        try:
            ck = chave_item(c.edl, x)
        except Exception:  # noqa: BLE001 - sem impressão, o item é olhado como sempre
            continue
        chaves_item[x["id"]] = ck
        arq_i = _cache_item(c.cfg, ck)
        if arq_i.exists():
            try:
                out["respostas"][x["id"]] = dict(json.loads(arq_i.read_text(encoding="utf-8")), herdado=True)
                alvo.remove(x)
            except (ValueError, OSError):
                pass
    if not alvo:
        out["uso"] = {"reaproveitado": True, "herdados": len(out["respostas"])}
        return out
    try:
        from motor.etapas.montagem.comum import sha256_arquivo
        sha = sha256_arquivo(c.final)
    except Exception:  # noqa: BLE001
        sha = None
    chave = None
    if sha:
        assin = json.dumps([[x["id"], x.get("quando"), x.get("verificar")] for x in alvo], sort_keys=True, ensure_ascii=False)
        chave = hashlib.sha256((sha + assin).encode()).hexdigest()[:32]
        arq = _cache_olho(c.cfg, chave)
        if arq.exists():
            try:
                g = json.loads(arq.read_text(encoding="utf-8"))
                out["respostas"].update(g["respostas"])
                out["uso"] = dict(g.get("uso") or {}, reaproveitado=True)
                return out
            except (ValueError, KeyError):
                pass
    import cv2
    dur = float(c.edl.get("duracao") or 0)
    imagens, linhas_txt, rotulos = [], [], []
    for x in alvo:
        ts = tempos_do_item(x, dur)
        seq = (" (sequência no tempo: as palavras estão EM MOVIMENTO entre um quadro e o outro; julgue o trajeto, não um quadro só)"
               if x.get("efeito") == "texto_objeto" else "")
        if x.get("cartao"):
            seq += (" (neste filme a janela é um CARTÃO com moldura branca, na frente da cena, com outro vídeo passando dentro: vale quando o "
                    "cartão aparece e mostra a cena pedida)")
        if re.search(r"\b(?:fone|headset|concha)\b", str(x.get("descricao") or "").lower()):   # 19/12 (prova 11): palavra no ouvido de quem não usa fone não vale
            seq += " ATENÇÃO: só vale se a pessoa do quadro estiver de fone/headset visível e a palavra entrar nele."
        linhas_txt.append(f"- ITEM {x['id']}: {x['descricao']} · ver: {x.get('verificar') or '-'} · quadros aos "
                          + ", ".join(f"{t:.2f} s" for t in ts) + seq)
        for k, t in enumerate(ts):
            try:
                q = c.quadro(t)
            except Exception:  # noqa: BLE001
                q = None
            if q is None:
                continue
            h, w = q.shape[:2]
            if w > LARGURA_QUADRO:
                q = cv2.resize(q, (LARGURA_QUADRO, int(h * LARGURA_QUADRO / w)), interpolation=cv2.INTER_AREA)
            q = olho_ia._etiqueta(q.copy(), f"{x['id']} {t:.1f}s")
            imagens.append(q)
            rotulos.append(f"{x['id']}_{k}")
    if not imagens:
        out["nao_visto"] = "não consegui tirar quadros do filme final"
        return out
    texto = (f"Filme de {dur:.1f} s. {len(imagens)} quadro(s), na ordem dos itens abaixo (a etiqueta no canto diz o item e o "
             "segundo):\n" + "\n".join(linhas_txt))
    teto = float(os.environ.get("EDITOR_PEDIDO_TETO_USD", "0.15") or 0.15)
    from motor.cerebro import orcamento
    entrada = sum(olho_ia.tokens_imagem(q) for q in imagens) + orcamento.estimar_tokens(SISTEMA_ITENS + texto)
    falhas = []
    resp = uso = None
    for prov in revs:
        modelo = olho_ia.modelo_de(c.cfg, prov)
        previsto = olho_ia.custo_previsto(prov, modelo, entrada, 1500)
        if previsto > teto:
            falhas.append(f"custo previsto US$ {previsto:.2f} acima do teto de US$ {teto:.2f}")
            continue
        try:
            resp, uso = perguntar_itens(prov, c.cfg, [olho_ia._jpg(q, 84) for q in imagens], texto)
        except Exception as e:  # noqa: BLE001 - API fora ou contrato: o item fica visto só no EDL
            if olho_ia._foi_cobrado(e):
                gastos.registrar(c.cfg, "pedido_atendido_olho_falhou", {"modelo": modelo, "custo_usd": previsto, "estimado": True},
                                 projeto=c.edl.get("projeto"), versao=_versao(c), servico=olho_ia.SERVICO[prov])
                falhas.append(f"a chamada falhou depois de cobrar ({type(e).__name__})")
                break
            falhas.append(f"a chamada falhou sem cobrar ({type(e).__name__})")
            continue
        uso = {k: (uso or {}).get(k) for k in ("modelo", "entrada", "saida", "custo_usd")}
        uso.update(provedor=prov, quadros=len(imagens), modelo=uso.get("modelo") or modelo)
        gastos.registrar(c.cfg, "pedido_atendido_olho", uso, projeto=c.edl.get("projeto"), versao=_versao(c),
                         servico=olho_ia.SERVICO[prov])
        break
    if resp is None:
        out["nao_visto"] = "; ".join(falhas)[:200] or "sem resposta do olho de IA"
        return out
    ids = {x["id"] for x in alvo}
    for r in resp.get("itens") or []:
        if isinstance(r, dict) and r.get("id") in ids:
            out["respostas"][r["id"]] = {"atendido": bool(r.get("atendido")), "confianca": round(float(r.get("confianca") or 0), 2),
                                         "justificativa": str(r.get("justificativa") or "")[:240]}
    # 21/12 (prova 16): o item reprovado é lido mais vezes, só com os quadros dele (barato), e vale a maioria
    reprov = [iid for iid in ids if (out["respostas"].get(iid) or {}).get("atendido") is False]
    if reprov and LEITURAS_MAIORIA > 1 and prov:
        idx = [k for k, rot in enumerate(rotulos) if rot.rsplit("_", 1)[0] in reprov]
        sub_img = [olho_ia._jpg(imagens[k], 84) for k in idx]
        sub_txt = (f"Filme de {dur:.1f} s. {len(sub_img)} quadro(s), na ordem dos itens abaixo (a etiqueta no canto diz o item e o "
                   "segundo):\n" + "\n".join(t for t in linhas_txt if any(f"ITEM {i}:" in t for i in reprov)))
        leituras = {i: [out["respostas"][i]] for i in reprov}
        for _ in range(LEITURAS_MAIORIA - 1):
            try:
                r2, u2 = perguntar_itens(prov, c.cfg, sub_img, sub_txt)
            except Exception:  # noqa: BLE001 - sem a segunda leitura, vale a primeira
                break
            u2 = {k: (u2 or {}).get(k) for k in ("modelo", "entrada", "saida", "custo_usd")}
            gastos.registrar(c.cfg, "pedido_atendido_olho", dict(u2, provedor=prov, quadros=len(sub_img), maioria=True),
                             projeto=c.edl.get("projeto"), versao=_versao(c), servico=olho_ia.SERVICO[prov])
            for r in r2.get("itens") or []:
                if isinstance(r, dict) and r.get("id") in leituras:
                    leituras[r["id"]].append({"atendido": bool(r.get("atendido")), "confianca": round(float(r.get("confianca") or 0), 2),
                                              "justificativa": str(r.get("justificativa") or "")[:240]})
        for i, ls in leituras.items():
            out["respostas"][i] = maioria(ls)
    for iid in ids:                                            # o veredito fica guardado pelo trecho (a próxima versão herda)
        ck = chaves_item.get(iid)
        if ck and iid in out["respostas"]:
            try:
                arq_i = _cache_item(c.cfg, ck)
                arq_i.parent.mkdir(parents=True, exist_ok=True)
                arq_i.write_text(json.dumps(out["respostas"][iid], ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
    out["uso"] = uso
    for q, rot in zip(imagens, rotulos, strict=False):         # prova dos itens que o olho reprovou
        iid = rot.rsplit("_", 1)[0]
        r = out["respostas"].get(iid)
        if r and not r["atendido"] and rot.endswith("_0"):
            try:
                out["evidencia"].append(c.salvar_quadro(q, f"pedido_item_{iid}.jpg"))
            except Exception:  # noqa: BLE001, S110
                pass
    if chave:
        try:
            arq = _cache_olho(c.cfg, chave)
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps({"respostas": out["respostas"], "uso": uso}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return out


def _versao(c) -> str | None:
    v = (getattr(c, "contexto", None) or {}).get("versao")
    return str(v) if v else None


def julgar_itens(linhas: list[dict], olho: dict) -> list[dict]:
    """Junta as duas camadas. estado final: atendido (EDL e olho), nao_atendido (segura), visto_no_edl (sem olho; não segura),
    duvida (olho disse não com pouca confiança; não segura) e nao_conferido (item só de quadro sem olho; não segura)."""
    out = []
    for x in linhas:
        y = dict(x)
        r = (olho.get("respostas") or {}).get(x["id"])
        if x["estado"] == "nao_atendido":
            y["por"] = "edl"
        elif x["estado"] == "desistido":
            y["por"] = "conserto"
        elif r is None:
            y["estado"] = "visto_no_edl" if x["estado"] == "no_edl" else "nao_conferido"
            y["por"] = "edl" if x["estado"] == "no_edl" else None
            if olho.get("nao_visto"):
                y["motivo"] = f"não visto pela IA: {olho['nao_visto']}"
        elif r["atendido"]:
            y.update(estado="atendido", por="olho", justificativa=r["justificativa"], confianca=r["confianca"])
        elif x["estado"] == "so_quadro":
            # revisão da onda 11: item sem efeito ligado é olhado em 3 instantes espalhados pelo filme; "não vi" nesses 3 quadros
            # não prova que falta (pode estar em outro segundo). Fica dúvida no relatório e NÃO segura: segurar aqui prendia o
            # filme num laço que nem o conserto nem o diretor resolvem.
            y.update(estado="duvida", por="olho", justificativa=r["justificativa"], confianca=r["confianca"],
                     motivo="não vi nos quadros olhados (item sem tempo marcado: não segura)")
        elif r["confianca"] >= CONFIANCA_MIN:
            y.update(estado="nao_atendido", por="olho", justificativa=r["justificativa"], confianca=r["confianca"],
                     motivo=f"não aparece no filme: {r['justificativa']}" if r["justificativa"] else "não aparece no filme")
        else:
            y.update(estado="duvida", por="olho", justificativa=r["justificativa"], confianca=r["confianca"])
        out.append(y)
    return out


def frase_item(y: dict) -> str:
    onde = f" (aos {_br(y['quando'][0])} s)" if y.get("quando") and y["quando"][0] is not None else ""
    return f"«{y['descricao']}»{onde}: {y.get('motivo') or y['estado']}"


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
    # 17/12 (onda 11, A2): o conceito do pedido, item a item (EDL e olho de IA)
    cl = conferir_itens_edl(c.edl, getattr(c, "montagem", None))
    if cl:
        olho = olhar_itens(c, cl)
        jl = julgar_itens(cl, olho)
        r["valor"]["conceito"] = jl
        if olho.get("uso"):
            r["valor"]["olho_conceito"] = olho["uso"]
        ev += olho.get("evidencia") or []
        faltam = [y for y in jl if y["estado"] == "nao_atendido"]
        ok = [y for y in jl if y["estado"] == "atendido"]
        so_edl = [y for y in jl if y["estado"] in ("visto_no_edl", "duvida", "nao_conferido")]
        n_conta = len([y for y in jl if y["estado"] != "desistido"])
        det = f"conceito do pedido: {len(ok) + len([y for y in so_edl if y['estado'] == 'visto_no_edl'])} de {n_conta} item(ns) no filme"
        if faltam:
            det += "; NÃO atendido: " + "; ".join(frase_item(y) for y in faltam[:4])
        if so_edl:
            det += "; sem confirmação no quadro: " + ", ".join(f"«{y['descricao']}»" for y in so_edl[:4])
        fora = [y for y in jl if y["estado"] == "desistido"]
        nuc = {i.get("id") for i in itens_pedido(c.edl) if i.get("nucleo")}
        if [y for y in fora if y["id"] in nuc]:
            det += "; NÚCLEO DO CONCEITO FORA DO FILME (a produção decide): " + ", ".join(
                f"«{y['descricao']}» ({y.get('motivo')})" for y in fora if y["id"] in nuc)
        prop = {i.get("id") for i in itens_pedido(c.edl) if i.get("de_proposito")}
        if [y for y in fora if y["id"] in prop]:
            det += "; fora por escolha do editor: " + ", ".join(f"«{y['descricao']}» ({y.get('motivo')})" for y in fora if y["id"] in prop)
        if [y for y in fora if y["id"] not in nuc | prop]:
            det += "; fora do filme (o diretor tentou e não coube): " + ", ".join(f"«{y['descricao']}»" for y in fora if y["id"] not in nuc | prop)
        r["detalhe"] = (r.get("detalhe") or "") + " · " + det if r.get("detalhe") else det
        if faltam:
            r["ok"], r["bloqueia"] = False, True
        elif so_edl and r.get("ok"):
            r["ok"], r["bloqueia"] = False, False           # aparece no relatório, não segura
    if ev:
        r["evidencia"] = ev
    return r
