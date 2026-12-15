"""cor_medida: a cor de cada plano, medida antes do texto por cima (quadro do meio, montagem), não estoura nem esmaga
e a pele fica na faixa natural do vetorscópio (105° a 145°; a linha de pele é ~123°). Não bloqueia: vira aviso para a
revisão, com o antes/depois do plano como evidência. Se a pele já estava fora antes da cor, o aviso diz isso.
Cor viva (regra do dono, 25/11): plano que saiu mais pálido que a fonte sem a direção ter pedido (look sem `dessatura`)
também vira aviso, com a saturação média antes e depois.

15/12 (releitura, onda 3, calibragem nos casos reais): todo aviso de pele dos 5 projetos da releitura era o CENÁRIO. A máscara de
cor de pele do quadro inteiro cobria de 17% a 74% do quadro (parede vermelha da academia, parede bege da loja); p_2455ef3278 v14
P00 conferido no quadro: a "pele a 102°" era a parede, o rosto estava natural. Agora a pele só conta quando foi medida NO ROSTO
(`pele_ancora: "rosto"`, gravado pela montagem desde a p7) ou, em medição antiga sem âncora, quando a máscara cobre no máximo
PELE_FRACAO_MAX do quadro. Plano com look que é escolha de cor da direção (`look_de_escolha`) não acusa pele: a direção quis assim.
O conserto da pele é da montagem (montagem/planos.decidir_pele: giro só na pele, medido no rosto)."""
from motor.etapas import cor as CR

# 15/12 (onda 3): só avisa. Precisão conferida da régua ANTIGA de pele nos casos reais: 0 de 1 conferido no quadro (2455 v14 P00) e
# os 17 avisos de pele dos 5 projetos com máscara de 17% a 74% do quadro (cenário, não pele). Com a âncora no rosto, a régua nova
# ainda não tem caso real medido: para segurar a entrega, troque BLOQUEIO_LIGADO para True depois de conferir >= 90% num gabarito.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "cor_medida", BLOQUEIO_LIGADO
ESTOURO_MAX, ESMAGADO_MAX = 0.04, 0.08
PELE_FRACAO_MAX = 0.15     # 15/12: medição sem âncora no rosto com máscara maior que isso é o cenário, não pele


def pele_medida(it: dict, pele: dict | None) -> tuple[bool, str]:
    """(a pele deste item vale como pele?, motivo quando não vale)."""
    if not pele:
        return False, "sem pele"
    ancora = it.get("pele_ancora")
    if ancora == "rosto":
        return True, ""
    if ancora == "quadro":
        return False, "sem rosto no quadro para medir a pele"
    if float(pele.get("fracao") or 0.0) > PELE_FRACAO_MAX:
        return False, f"a máscara de pele cobre {float(pele['fracao']) * 100:.0f}% do quadro (cenário, não pele)"
    return True, ""


def checar(c):
    itens = getattr(c, "cor", None) or []
    if not itens:
        return {"ok": True, "detalhe": "sem medição de cor (planos sem quadro de revisão)"}
    probs, val, notas = [], [], []
    for it in itens:
        a, d = it.get("antes") or {}, it.get("depois") or {}
        v = {"plano": it["plano"], "look": it.get("look"), "p50": [a.get("p50"), d.get("p50")],
             "estouro": d.get("estouro"), "esmagado": d.get("esmagado"),
             "pele": [(a.get("pele") or {}).get("angulo"), (d.get("pele") or {}).get("angulo")],
             "pele_ancora": it.get("pele_ancora")}
        sat = it.get("saturacao") or CR.checar_saturacao(a, d, it.get("look") or "neutro")
        if sat:
            v["sat"] = [sat["antes"], sat["depois"]]
            if sat["aviso"]:
                probs.append(f"{it['plano']}: {sat['aviso']}")
        if it.get("pele_giro"):
            v["pele_giro"] = it["pele_giro"]
        val.append(v)
        if (d.get("estouro") or 0) > max(ESTOURO_MAX, (a.get("estouro") or 0) * 1.5):
            probs.append(f"{it['plano']}: altas estouradas ({d['estouro'] * 100:.1f}% do quadro)")
        if (d.get("esmagado") or 0) > max(ESMAGADO_MAX, (a.get("esmagado") or 0) * 1.5):
            probs.append(f"{it['plano']}: pretos esmagados ({d['esmagado'] * 100:.1f}% do quadro)")
        if not CR.pele_ok(d.get("pele")):
            vale, motivo = pele_medida(it, d.get("pele"))
            if not vale:
                v["pele_nao_conta"] = motivo
                notas.append(f"{it['plano']}: {motivo}")
                continue
            if it.get("look_de_escolha"):
                v["pele_nao_conta"] = f"look {it.get('look')} é escolha de cor da direção"
                notas.append(f"{it['plano']}: pele a {d['pele']['angulo']:.0f}° pelo look da direção ({it.get('look')})")
                continue
            ja = "" if CR.pele_ok(a.get("pele")) else " (já vinha assim do material)"
            probs.append(f"{it['plano']}: pele a {d['pele']['angulo']:.0f}° no vetorscópio{ja}")
    sem = len(getattr(c, "edl", {}).get("planos", [])) - len(itens)
    resto = f" ({sem} plano(s) vieram do cache antigo, sem medição)" if sem > 0 else ""
    fora = f"; pele não conferida em {len(notas)} plano(s): {'; '.join(notas[:3])}" if notas else ""
    return {"ok": not probs, "valor": val,
            "detalhe": ("; ".join(probs[:6]) if probs else f"{len(itens)} plano(s) com cor medida: altas, pretos, pele e saturação dentro da faixa") + fora + resto}
