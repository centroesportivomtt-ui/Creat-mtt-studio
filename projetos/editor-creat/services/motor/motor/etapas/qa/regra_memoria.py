"""regra_memoria: as checagens que nasceram das reprovações do dono (memoria/checagens.json, executor 'edl') rodam aqui.
As de executor 'qa' já são checagens próprias (frase_repetida, tom_sala_sem_voz, logo_100, fala_cortada, voz_externa,
cobertura_sintonia). 'revisao_humana' vira aviso.

15/12 (releitura, C1): cada checagem com "marca" só vale na peça daquela dona (`Loja.avaliar` dispensa a da creat, como
c_arroba_fecho, em peça de cliente); a c_marca_da_peca (marca "cliente") segura o filme de cliente com a creat.MTT dentro.
Peça de cliente sem logo vetorial segura (revisão de 15/12, decisão do dono: «o editor para e pede o arquivo»): a
c_marca_da_peca reprova e o aviso do resolvedor sobe para a mesa pedindo o SVG ou o PDF."""
ID, BLOQUEIA = "regra_memoria", True


def _marca_fixa(edl: dict) -> dict | None:
    """16/12 (achado no ar, Super Kal v22): a marca da casa em peça de cliente segura SEMPRE, com ou sem a regra na memória
    gravada no servidor (a decisão do dono é fixa; a memória pode estar vazia, sem a regra ou indisponível)."""
    from motor.etapas.qa.marca_da_peca import conferir_edl
    r = conferir_edl(edl)
    return None if r.get("ok") else {"id": "c_marca_da_peca", "ok": False, "gravidade": "bloqueia", "detalhe": r.get("detalhe", "")}


def checar(c):
    fixa = _marca_fixa(c.edl)
    try:
        from motor.memoria.loja import Loja
        loja = Loja()
        res = loja.avaliar_edl(c.edl)
        humanas = [ch for ch in loja.checagens_da_peca(c.edl) if ch.get("tipo") == "revisao_humana"]
    except Exception as e:  # noqa: BLE001
        if fixa:
            return {"ok": False, "valor": {"falhas": [fixa["id"]], "avisos": [], "humanas": 0},
                    "detalhe": f"reprovadas: {fixa['id']} ({fixa['detalhe']}); memória indisponível ({e})"}
        return {"ok": True, "bloqueia": False, "detalhe": f"memória indisponível ({e})"}
    if fixa and not any(r.get("id") == fixa["id"] and not r.get("ok") for r in res):
        res = [r for r in res if r.get("id") != fixa["id"]] + [fixa]
    falhas = [r for r in res if not r["ok"] and r.get("gravidade", "bloqueia") == "bloqueia"]
    avisos = [r for r in res if not r["ok"] and r.get("gravidade", "bloqueia") != "bloqueia"]
    det = [f"{len(res)} regra(s) da memória conferida(s) no EDL"]
    if falhas:
        det.append("reprovadas: " + "; ".join(f"{r['id']} ({r['detalhe']})" for r in falhas))
    if avisos:
        det.append("avisos: " + "; ".join(r["id"] for r in avisos))
    if humanas:
        det.append(f"{len(humanas)} pedido(s) do dono para conferir à mão: " + "; ".join(h.get("descricao", "")[:80] for h in humanas[:3]))
    out = {"ok": not falhas, "valor": {"falhas": [r["id"] for r in falhas], "avisos": [r["id"] for r in avisos], "humanas": len(humanas)},
           "detalhe": "; ".join(det)}
    from motor.etapas.qa.marca_da_peca import aviso_sem_logo
    sem_logo = aviso_sem_logo(c.edl)
    if sem_logo:                                     # a c_marca_da_peca já segura; o pedido do arquivo vai junto para a mesa
        out["aviso"] = sem_logo
        out["detalhe"] += f". Aviso: {sem_logo}"
    return out
