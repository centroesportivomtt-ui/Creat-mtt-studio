"""JÚRI CEGO (16/12, onda 6): a versão nova ficou MELHOR que a anterior do mesmo projeto? Só registra e avisa; nunca segura.

Por que existe: cada correção pode resolver o que o dono pediu e piorar o resto (gancho mais lento, um buraco sem novidade,
a mesma cara dos filmes anteriores). Ninguém comparava a versão nova com a de antes pelos critérios do filme.

Como julga (cego): as duas versões entram sem nome, embaralhadas por um sorteio fixo pelo conteúdo (X e Y), e cada uma ganha
nota 0..10 por critério só com dados que já existem; o número da versão só é revelado depois da nota.
- gancho: primeiro estímulo (retencao: até 0,5 s vale 10, até 1 s vale 8,5, depois cai 2 por segundo); texto do gancho na tela
  curto (até 5 palavras; acima de 7 tira 1,5); sem gancho na tela tira 2;
- retenção: maior trecho sem novidade (até 3 s vale 10; cada segundo a mais tira 2), buraco de energia (-1,5 cada), ar morto
  com prova no filme (-3 cada), sem convite no fim (-2), fecho longo ou parado (-1 cada);
- aderência ao pedido: itens do pedido do dono atendidos / conferidos (pedido_atendido); item desfeito tira 1; sem pedido vivo,
  10 (neutro);
- novidade: campos que repetem os últimos filmes (variedade: -1,5 por campo); sem histórico para comparar, 7 (neutro);
- verdade: checagens de verdade que falharam (fatos, legenda x fala, voz de fora, frase repetida, marca da peça, fala cortada):
  -2,5 se a checagem segura, -1 se só avisa.
Sem o qa.json da versão, as medidas de retenção vêm do EDL (retencao.medir_edl) e o resto fica neutro, com a marca "pelo EDL".

Vencedor: a maior média; diferença até EMPATE (0,25) é empate.
16/12 (fechamento da onda 6, achado do revisor): a comparação só usa os critérios MEDIDOS do mesmo jeito nas duas versões
(`fonte`: "qa" nas duas, ou "edl" nas duas). Critério neutro numa delas (versão antiga, de antes das checagens de pedido,
variedade e marca) fica fora da média comparada, e a aderência só compara quando o pedido conferido é o mesmo nas duas.
Assim versão antiga sem checagem não "ganha" de graça com o 10 neutro, e o aviso não acusa piora que ninguém mediu. O resultado vai para `saidas/<p>/<v>/juri_cego.json` com as
notas, o vencedor e um aviso em texto curto quando a nova perde. Chamar depois da etapa de QA: `julgar_versao(arm, p, v)`.

16/12 (onda 8, ordem do dono: "é para usar tudo"): o júri roda SOZINHO no fim da conferência (etapas/qa.etapa_qa chama
`aviso_da_conferencia`). Toda versão que PASSOU na conferência é comparada com a anterior APROVADA do mesmo projeto
(`anterior_aprovada`: versões 'aprovada_qa' ou 'entregue' no banco, ou qa.json com aprovado=true; tentativa interna reprovada
nunca é a referência). O resultado vira AVISO: veredito "melhor", "igual" ou "pior", com a lista do que melhorou e do que
piorou (`melhor_em`, `pior_em`). Nunca bloqueia e nunca libera: `bloqueia` é sempre False e o `aprovado` da conferência não é
lido nem escrito aqui. Gasto zero (só lê JSON que já existe).

uso: python -m motor.etapas.qa.juri_cego <projeto> <versao>
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import time

log = logging.getLogger("motor.juri_cego")

CRITERIOS = ("gancho", "retencao", "aderencia", "novidade", "verdade")
NOMES = {"gancho": "gancho", "retencao": "retenção", "aderencia": "aderência ao pedido", "novidade": "novidade", "verdade": "verdade"}
VERDADE = ("fatos", "legenda_x_fala", "voz_externa", "frase_repetida", "marca_da_peca", "fala_cortada")
EMPATE = 0.25
ID, BLOQUEIA = "juri_cego", False


def _cheque(qa: dict | None, cid: str) -> dict | None:
    for x in (qa or {}).get("checagens") or []:
        if isinstance(x, dict) and x.get("id") == cid:
            return x
    return None


def _clip(x: float) -> float:
    return round(max(0.0, min(10.0, float(x))), 2)


def _gancho_texto(edl: dict) -> list[str] | None:
    g = next((m for m in edl.get("motion") or [] if str(m.get("modelo") or "").startswith("gancho") or m.get("id") == "gancho"), None)
    if g is None:
        return None
    pr = g.get("props") or {}
    linhas = pr.get("linhas") or pr.get("texto") or pr.get("titulo") or []
    if isinstance(linhas, str):
        linhas = [linhas]
    return [w for w in re.split(r"\s+", " ".join(map(str, linhas)).strip()) if w]


def notas(edl: dict, qa: dict | None) -> dict:
    """Função pura: nota 0..10 por critério, a média e de onde veio cada medida. Nunca levanta por campo faltando."""
    edl = edl if isinstance(edl, dict) else {}
    por: dict = {}
    fonte: dict = {}
    ret = _cheque(qa, "retencao")
    rv = (ret or {}).get("valor") if isinstance((ret or {}).get("valor"), dict) else None
    if rv is None:
        try:
            from motor.etapas.qa import retencao as RET
            m = RET.medir_edl(edl)
            rv = {"primeiro_estimulo_s": m["primeiro_estimulo"]["t"], "maior_trecho": m["maior_trecho"], "convite": m["convite"],
                  "trechos_longos": [], "energia": None, "fecho": None}
            por["retencao"], fonte["retencao"] = "pelo EDL", "edl"
        except Exception:  # noqa: BLE001 - EDL que não se mede: retenção neutra
            rv = None
            por["retencao"], fonte["retencao"] = "sem medida", None
    else:
        por["retencao"], fonte["retencao"] = "qa", "qa"
    # gancho
    g = 5.0
    if rv is not None and isinstance(rv.get("primeiro_estimulo_s"), (int, float)):
        t = float(rv["primeiro_estimulo_s"])
        g = 10.0 if t <= 0.5 else 8.5 if t <= 1.0 else 8.5 - 2.0 * (t - 1.0)
    pal = _gancho_texto(edl)
    if pal is None:
        g -= 2.0
    elif len(pal) > 7:
        g -= 1.5
    n = {"gancho": _clip(g)}
    por["gancho"] = por["retencao"]
    fonte["gancho"] = fonte["retencao"] if rv is not None and isinstance(rv.get("primeiro_estimulo_s"), (int, float)) else None
    # retenção
    if rv is not None:
        r = 10.0
        mt = rv.get("maior_trecho") or {}
        r -= 2.0 * max(0.0, float(mt.get("dur") or 0.0) - 3.0)
        en = rv.get("energia") or {}
        r -= 1.5 * len(en.get("buracos") or [])
        r -= 3.0 * sum(1 for x in rv.get("trechos_longos") or [] if isinstance(x, dict) and x.get("morto"))
        if not (rv.get("convite") or {}).get("ok", True):
            r -= 2.0
        fe = rv.get("fecho") or {}
        r -= 1.0 * bool(fe.get("longo")) + 1.0 * bool(fe.get("parado"))
        n["retencao"] = _clip(r)
    else:
        n["retencao"] = 5.0
    # aderência
    pa = _cheque(qa, "pedido_atendido")
    pv = (pa or {}).get("valor") if isinstance((pa or {}).get("valor"), dict) else None
    if pv is not None:
        itens = [x for x in pv.get("itens") or [] if isinstance(x, dict)]
        feitos = sum(1 for x in itens if x.get("estado") == "atendido")
        faltam = sum(1 for x in itens if x.get("estado") == "nao_atendido")
        desfeitos = sum(1 for x in itens if x.get("estado") == "desfeito")
        a = 10.0 * feitos / (feitos + faltam) if (feitos + faltam) else 10.0
        n["aderencia"] = _clip(a - 1.0 * desfeitos)
        por["aderencia"] = "qa" if (feitos + faltam) else "qa, sem item conferível"
        fonte["aderencia"] = "qa" if (feitos + faltam) else None
        pedido_assin = sorted(str(x.get("texto") or x.get("id") or "") for x in itens if x.get("estado") in ("atendido", "nao_atendido", "desfeito"))
    else:
        n["aderencia"], por["aderencia"] = 10.0, "sem pedido conferido (neutro)"
        fonte["aderencia"], pedido_assin = None, []
    # novidade
    va = _cheque(qa, "variedade")
    vv = (va or {}).get("valor") if isinstance((va or {}).get("valor"), dict) else None
    if vv is not None and int(vv.get("comparados") or 0) > 0:
        n["novidade"] = _clip(10.0 - 1.5 * len(vv.get("repetidos") or {}))
        por["novidade"], fonte["novidade"] = "qa", "qa"
    else:
        n["novidade"], por["novidade"], fonte["novidade"] = 7.0, "sem histórico (neutro)", None
    # verdade
    v = 10.0
    falhas = []
    vistos = 0
    for cid in VERDADE:
        x = _cheque(qa, cid)
        if x is None:
            continue
        vistos += 1
        if not x.get("ok", True):
            v -= 2.5 if x.get("bloqueia") else 1.0
            falhas.append(cid)
    n["verdade"] = _clip(v)
    por["verdade"] = ("qa" + (f", falhou: {', '.join(falhas)}" if falhas else "")) if vistos else "sem checagem de verdade (neutro)"
    # verdade só compara as MESMAS checagens nas duas versões (julgar): guarda quais foram vistas
    fonte["verdade"] = ("qa:" + ",".join(c for c in VERDADE if _cheque(qa, c) is not None)) if vistos else None
    n["total"] = round(sum(n[c] for c in CRITERIOS) / len(CRITERIOS), 2)
    return {"notas": n, "por": por, "fonte": fonte, "pedido": pedido_assin}


def comparaveis(x: dict, y: dict) -> list[str]:
    """16/12 (fechamento da onda 6): os critérios medidos do mesmo jeito nas duas versões (e, na aderência, contra o mesmo
    pedido). Neutro de um lado = fora da comparação."""
    fx, fy = x.get("fonte") or {}, y.get("fonte") or {}
    out = []
    for c in CRITERIOS:
        if not fx.get(c) or fx.get(c) != fy.get(c):
            continue
        if c == "aderencia" and (x.get("pedido") or []) != (y.get("pedido") or []):
            continue
        out.append(c)
    return out


def _impressao(edl: dict) -> str:
    try:
        return hashlib.sha256(json.dumps(edl, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    except Exception:  # noqa: BLE001
        return hashlib.sha256(repr(edl).encode()).hexdigest()


def julgar(a: dict, b: dict) -> dict:
    """Função pura e cega: a e b = {"edl", "qa", "rotulo"?}. A ordem de entrada não muda nada: X e Y saem de um sorteio fixo
    pelo conteúdo, a nota não vê o rótulo, e só no fim o rótulo é revelado. Devolve {cegos, vencedor, por_criterio, diferenca}."""
    cands = sorted([a, b], key=lambda c: _impressao(c.get("edl") or {}))
    cegos = {}
    for letra, c in zip(("X", "Y"), cands):
        cegos[letra] = {**notas(c.get("edl") or {}, c.get("qa")), "rotulo": c.get("rotulo")}
    comuns = comparaveis(cegos["X"], cegos["Y"])
    for letra in ("X", "Y"):                           # a média que vale na comparação: só os critérios medidos nas duas
        ns = cegos[letra]["notas"]
        cegos[letra]["comparada"] = round(sum(ns[c] for c in comuns) / len(comuns), 2) if comuns else None
    tx, ty = cegos["X"]["comparada"], cegos["Y"]["comparada"]
    venc = "empate" if not comuns or abs(tx - ty) <= EMPATE else ("X" if tx > ty else "Y")
    por_crit = {}
    for c in comuns:
        x, y = cegos["X"]["notas"][c], cegos["Y"]["notas"][c]
        por_crit[c] = "empate" if abs(x - y) <= EMPATE else ("X" if x > y else "Y")
    return {"cegos": cegos, "vencedor": venc, "vencedor_rotulo": cegos[venc]["rotulo"] if venc != "empate" else "empate",
            "por_criterio": {c: (cegos[w]["rotulo"] if w != "empate" else "empate") for c, w in por_crit.items()},
            "comparados": comuns, "fora": [c for c in CRITERIOS if c not in comuns],
            "diferenca": round(abs(tx - ty), 2) if comuns else 0.0}


def _n(v) -> int | None:
    try:
        return int(re.sub(r"\D", "", str(v)) or "x")
    except ValueError:
        return None


def _ler(arm, chave: str):
    try:
        if not arm.existe(chave):
            return None
        return arm.ler_json(chave) if hasattr(arm, "ler_json") else json.loads(arm.caminho_local(chave).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def anterior(arm, p: str, v: str, max_voltar: int = 12) -> str | None:
    """A versão anterior que tem EDL guardado (pula as que sumiram)."""
    n = _n(v)
    if not n:
        return None
    for k in range(n - 1, max(0, n - 1 - max_voltar), -1):
        if arm.existe(f"saidas/{p}/v{k}/edl.json"):
            return f"v{k}"
    return None


# ------------------------------------------------------------------ 16/12 (onda 8): o júri no fluxo, como aviso da conferência
ESTADOS_APROVADOS = ("aprovada_qa", "entregue")
# 16/12 (fecho da onda 8, achado do revisor): quando o dono pede mudança, a versão que ele viu (passou na conferência e foi
# entregue) vira 'reprovada' no banco (api/direcao). É o caminho MAIS COMUM de uma versão nova, e o júri ficava mudo ("primeira
# versão aprovada") justamente nele. 'reprovada' pelo dono vale como referência quando o qa.json dela diz aprovado=true;
# 'reprovada_qa' e 'tentativa_reprovada' (defeito) nunca valem.
ESTADO_RECUSADA_PELO_DONO = "reprovada"


def anterior_aprovada(arm, p: str, v: str, con=None, max_voltar: int = 40) -> str | None:
    """A versão anterior do projeto que PASSOU na conferência e tem EDL guardado. Com o banco: estado 'aprovada_qa' ou
    'entregue', ou 'reprovada' pelo dono com qa.json aprovado (tentativa interna reprovada fica de fora). Sem o banco (ou se
    ele não responde): qa.json com aprovado=true."""
    n = _n(v)
    if not n:
        return None
    aprovadas = pelo_dono = None
    if con is not None:
        try:
            marc = ",".join("?" * (len(ESTADOS_APROVADOS) + 1))
            linhas = [(r["id"], r["estado"]) if hasattr(r, "keys") else (r[0], r[1])
                      for r in con.execute(f"SELECT id, estado FROM versoes WHERE projeto=? AND estado IN ({marc})",
                                           (p, *ESTADOS_APROVADOS, ESTADO_RECUSADA_PELO_DONO))]
            aprovadas = {i for i, e in linhas if e in ESTADOS_APROVADOS}
            pelo_dono = {i for i, e in linhas if e == ESTADO_RECUSADA_PELO_DONO}
        except Exception:  # noqa: BLE001 - banco sem a tabela (bancada): cai no qa.json
            aprovadas = pelo_dono = None
    for k in range(n - 1, max(0, n - 1 - max_voltar), -1):
        vk = f"v{k}"
        if aprovadas is not None and vk not in aprovadas and vk not in (pelo_dono or ()):
            continue
        if not arm.existe(f"saidas/{p}/{vk}/edl.json"):
            continue
        if aprovadas is None or vk in (pelo_dono or ()):
            # sem banco, ou versão que o DONO recusou ao pedir mudança: só vale se a conferência dela aprovou
            qa = _ler(arm, f"saidas/{p}/{vk}/qa.json")
            if not (isinstance(qa, dict) and qa.get("aprovado") is True):
                continue
        return vk
    return None


def veredito(res: dict, nova: str, velha: str) -> dict:
    """{"veredito": "melhor" | "igual" | "pior", "melhor_em": [...], "pior_em": [...], "comparados": [...]} em nomes de tela."""
    por = res.get("por_criterio") or {}
    melhor_em = [NOMES[c] for c, w in por.items() if w == nova]
    pior_em = [NOMES[c] for c, w in por.items() if w == velha]
    vr = res.get("vencedor_rotulo")
    return {"veredito": "melhor" if vr == nova else ("pior" if vr == velha else "igual"), "melhor_em": melhor_em, "pior_em": pior_em,
            "comparados": [NOMES[c] for c in res.get("comparados") or []]}


def frase(vd: dict, velha: str | None = None) -> str:
    """A frase do aviso, sem número de versão que o dono não viu: "júri cego: melhor que a anterior aprovada (em gancho)"."""
    ref = "a anterior aprovada"
    if not vd.get("comparados"):
        return f"júri cego: sem medidas comparáveis com {ref}"
    base = {"melhor": f"júri cego: melhor que {ref}", "igual": "júri cego: igual à anterior aprovada", "pior": f"júri cego: pior que {ref}"}[vd["veredito"]]
    partes = []
    if vd.get("melhor_em"):
        partes.append("melhorou em " + ", ".join(vd["melhor_em"]))
    if vd.get("pior_em"):
        partes.append("piorou em " + ", ".join(vd["pior_em"]))
    return base + (" (" + "; ".join(partes) + ")" if partes else "") + ("; vale comparar as duas" if vd["veredito"] == "pior" else "")


def aviso_da_conferencia(arm, p: str, v: str, *, con=None, qa: dict | None = None, gravar: bool = True) -> dict | None:
    """O item de AVISO da conferência para a versão `v`, que acabou de passar: compara com a anterior aprovada e devolve
    {"id": "juri_cego", "ok": veredito != "pior", "bloqueia": False, "valor": {...}, "detalhe": frase}. None sem versão
    anterior aprovada (primeira do projeto) ou se qualquer coisa falhar. Só é chamado para versão aprovada; se `qa` vier
    reprovado, não julga (o júri não compara versão com defeito). Grava saidas/<p>/<v>/juri_cego.json. Nunca levanta."""
    try:
        if isinstance(qa, dict) and qa.get("aprovado") is not True:
            return None
        velha = anterior_aprovada(arm, p, v, con=con)
        if not velha or velha == v:
            return None
        edl_n, edl_v = _ler(arm, f"saidas/{p}/{v}/edl.json"), _ler(arm, f"saidas/{p}/{velha}/edl.json")
        if not isinstance(edl_n, dict) or not isinstance(edl_v, dict):
            return None
        qa_n = qa if isinstance(qa, dict) else _ler(arm, f"saidas/{p}/{v}/qa.json")
        res = julgar({"edl": edl_n, "qa": qa_n, "rotulo": v}, {"edl": edl_v, "qa": _ler(arm, f"saidas/{p}/{velha}/qa.json"), "rotulo": velha})
        vd = veredito(res, v, velha)
        txt = frase(vd, velha)
        notas_de = {c["rotulo"]: (c.get("comparada") if c.get("comparada") is not None else c["notas"]["total"]) for c in res["cegos"].values()}
        valor = {**vd, "contra": velha, "nota": notas_de.get(v), "nota_anterior": notas_de.get(velha), "diferenca": res.get("diferenca")}
        if gravar:
            out = {"versao": "1", "projeto": p, "nova": v, "anterior": velha, "anterior_aprovada": True,
                   "quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "vencedor": res["vencedor_rotulo"],
                   "nova_ganhou": res["vencedor_rotulo"] == v, **vd,
                   "notas": {c["rotulo"]: c["notas"] for c in res["cegos"].values()},
                   "por": {c["rotulo"]: c["por"] for c in res["cegos"].values()},
                   "por_criterio": res["por_criterio"], "diferenca": res["diferenca"], "bloqueia": False,
                   "fora_da_comparacao": res.get("fora"), "aviso": txt, "custo_usd": 0.0}
            arm.gravar(f"saidas/{p}/{v}/juri_cego.json", io.BytesIO(json.dumps(out, ensure_ascii=False, indent=1).encode()))
        return {"id": ID, "ok": vd["veredito"] != "pior", "bloqueia": False, "valor": valor, "detalhe": txt}
    except Exception as e:  # noqa: BLE001 - o júri é aviso; nunca derruba nem muda a conferência
        log.warning("júri cego (aviso da conferência) de %s/%s não rodou: %s", p, v, e)
        return None


def aviso(res: dict, nova: str, velha: str) -> str:
    """Texto curto da tela."""
    cx = res["cegos"]
    nota_de = {c["rotulo"]: (c.get("comparada") if c.get("comparada") is not None else c["notas"]["total"]) for c in cx.values()}
    if not res.get("comparados", CRITERIOS):
        return f"júri cego: {nova} e {velha} não têm medidas comparáveis (sem conferência igual nas duas)"
    if res["vencedor_rotulo"] == "empate":
        return f"júri cego: {nova} empatou com {velha} ({_fmt(nota_de[nova])} x {_fmt(nota_de[velha])})"
    perdeu_em = [NOMES[c] for c, w in res["por_criterio"].items() if w == velha]
    if res["vencedor_rotulo"] == nova:
        return f"júri cego: {nova} ganhou de {velha} ({_fmt(nota_de[nova])} x {_fmt(nota_de[velha])})" + (
            f"; ficou pior em {', '.join(perdeu_em)}" if perdeu_em else "")
    return (f"júri cego: {nova} PERDEU para {velha} ({_fmt(nota_de[nova])} x {_fmt(nota_de[velha])})"
            + (f" em {', '.join(perdeu_em)}" if perdeu_em else "") + "; vale olhar antes de entregar")


def _fmt(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def julgar_versao(arm, p: str, v: str, *, contra: str | None = None, gravar: bool = True) -> dict | None:
    """Compara a versão v com a anterior (ou `contra`) e grava saidas/<p>/<v>/juri_cego.json. Só avisa: nunca levanta,
    nunca muda o estado da versão. None quando não há versão anterior com EDL ou o EDL de v não se lê."""
    try:
        velha = contra or anterior(arm, p, v)
        if not velha or velha == v:
            return None
        edl_n, edl_v = _ler(arm, f"saidas/{p}/{v}/edl.json"), _ler(arm, f"saidas/{p}/{velha}/edl.json")
        if not isinstance(edl_n, dict) or not isinstance(edl_v, dict):
            return None
        res = julgar({"edl": edl_n, "qa": _ler(arm, f"saidas/{p}/{v}/qa.json"), "rotulo": v},
                     {"edl": edl_v, "qa": _ler(arm, f"saidas/{p}/{velha}/qa.json"), "rotulo": velha})
        out = {"versao": "1", "projeto": p, "nova": v, "anterior": velha, "quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "vencedor": res["vencedor_rotulo"], "nova_ganhou": res["vencedor_rotulo"] == v,
               "notas": {c["rotulo"]: c["notas"] for c in res["cegos"].values()},
               "por": {c["rotulo"]: c["por"] for c in res["cegos"].values()},
               "por_criterio": res["por_criterio"], "diferenca": res["diferenca"], "bloqueia": False,
               "comparados": res.get("comparados"), "fora_da_comparacao": res.get("fora"),
               "aviso": aviso(res, v, velha)}
        if gravar:
            arm.gravar(f"saidas/{p}/{v}/juri_cego.json", io.BytesIO(json.dumps(out, ensure_ascii=False, indent=1).encode()))
        return out
    except Exception as e:  # noqa: BLE001 - o júri é aviso; nunca derruba a versão
        log.warning("júri cego de %s/%s não rodou: %s", p, v, e)
        return None


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m motor.etapas.qa.juri_cego")
    ap.add_argument("projeto")
    ap.add_argument("versao")
    ap.add_argument("--contra")
    a = ap.parse_args(argv)
    from motor import config
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    r = julgar_versao(armazenamento_de(cfg), a.projeto, a.versao, contra=a.contra)
    print(json.dumps(r, ensure_ascii=False, indent=1) if r else "sem versão anterior para comparar")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
