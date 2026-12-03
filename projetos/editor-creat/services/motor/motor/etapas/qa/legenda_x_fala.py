"""legenda_x_fala: só legenda o que foi dito.
1) estrutural (sempre): cada palavra da legenda cai dentro de uma peça de voz do EDL;
2) de ouvido (com transcritor): >= 55% das palavras da legenda (3+ letras) aparecem na transcrição do mix final, a ±1 s.
   01/12: era 70%. Desde 30/11 a legenda mantém palavra de confiança baixa e nome próprio (ordem do dono: legenda completa), que o
   transcritor leve da conferência não repete; material de rua e academia ficava em 61% com a legenda certa. 55% ainda pega legenda trocada.
"""
ID, BLOQUEIA = "legenda_x_fala", True
RECALL_MIN = 0.55


def checar(c):
    from motor.etapas.qa import normalizar
    leg = c.palavras_legenda()
    if not leg:
        return {"ok": True, "detalhe": "filme sem legenda"}
    voz = c.edl.get("voz", []) or []
    soltas = [w for w in leg if not any(v["t0"] - 0.15 <= w[0] and w[1] <= v["t1"] + 0.15 for v in voz)]
    det, val = [], {"palavras_legenda": len(leg), "fora_da_voz": [w[2] for w in soltas][:10]}
    ok = not soltas
    if soltas:
        det.append(f"{len(soltas)} palavra(s) de legenda fora de qualquer fala: {[w[2] for w in soltas][:6]}")
    tr = c.transcrever("mix", c.mix if c.mix is not None else c.final)
    falta = c.nao_verificado(tr, "mix")
    if falta:
        det.append(falta["detalhe"])
        return {"ok": False, "bloqueia": True, "valor": val, "detalhe": "; ".join(det)}
    else:
        ouvidas = c.palavras(tr)
        # número que a verificação de fatos corrigiu na tela (falou 269, a tela diz 275) não conta contra o recall
        trocadas = {round(float(t["t"]), 2) for t in ((c.edl.get("qa") or {}).get("fatos") or {}).get("trocas") or [] if t.get("onde") == "legenda"}
        alvo = [(w[0], normalizar(w[2])) for w in leg if len(normalizar(w[2])) >= 3 and round(float(w[0]), 2) not in trocadas]
        achou = [t for t, n in alvo if any(o[2] == n and abs(o[0] - t) <= 1.0 for o in ouvidas)]
        rec = len(achou) / max(1, len(alvo))
        val.update(recall=round(rec, 2), conferidas=len(alvo))
        if alvo and rec < RECALL_MIN:
            ok = False
        det.append(f"{len(achou)}/{len(alvo)} palavras da legenda ouvidas no mix ({rec:.0%})")
    return {"ok": ok, "valor": val, "detalhe": "; ".join(det)}
