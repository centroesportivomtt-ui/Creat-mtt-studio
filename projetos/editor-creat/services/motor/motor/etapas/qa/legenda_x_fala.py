"""legenda_x_fala: só legenda o que foi dito.
1) estrutural (sempre): cada palavra da legenda cai dentro de uma peça de voz do EDL;
2) de ouvido (com transcritor): >= 55% das palavras da legenda (3+ letras) aparecem na transcrição do mix final, a ±1 s.
   01/12: era 70%. Desde 30/11 a legenda mantém palavra de confiança baixa e nome próprio (ordem do dono: legenda completa), que o
   transcritor leve da conferência não repete; material de rua e academia ficava em 61% com a legenda certa. 55% ainda pega legenda trocada.

15/12 (releitura do editor, onda 3): a régua é a VOZ, não a música. Super Kal 15-12 (p_89aa45e10e): as 7 versões caíram aqui com
21% a 37% das palavras "ouvidas no mix". Ouvido de novo (v6): o Whisper no mix inteiro entra em laço nos 6 s do começo ("o, o, o")
e põe "já cheguei falando aqui" aos 28,7 s em vez de 0 a 6 s (a trilha a -13 dB atrapalha a janela de 30 s); a mesma faixa
transcrita por peça de voz deu 65 de 106 (61%), com a legenda certa. Então, quando o mix fica abaixo do mínimo, a conferência
ouve a VOZ: o stem `voz` da montagem (sem música; sem ele, o mix), transcrito janela por janela das peças de voz do EDL (com
JANELA_FOLGA_S de cada lado; peças a menos de JUNTA_S viram uma janela, no máximo JANELA_MAX_S). Só reprova se a legenda também
não bate com a voz. Música alta sozinha não reprova (vira observação no detalhe).
"""
import pathlib

ID, BLOQUEIA = "legenda_x_fala", True
RECALL_MIN = 0.55
JANELA_FOLGA_S = 0.3
JUNTA_S = 0.6
JANELA_MAX_S = 25.0


def recall(leg_alvo: list[tuple[float, str]], ouvidas: list[list]) -> tuple[int, int]:
    """Função pura: (achadas, conferidas): palavra da legenda achada na transcrição com o mesmo texto a até 1 s."""
    achou = [t for t, n in leg_alvo if any(o[2] == n and abs(float(o[0]) - t) <= 1.0 for o in ouvidas)]
    return len(achou), len(leg_alvo)


def janelas_da_voz(voz: list[dict], dur: float | None = None) -> list[tuple[float, float]]:
    """Função pura: janelas do filme (s) que cobrem as peças de voz, com folga, unidas quando estão perto."""
    out: list[list[float]] = []
    for v in sorted(voz, key=lambda v: float(v["t0"])):
        a, b = max(0.0, float(v["t0"]) - JANELA_FOLGA_S), float(v["t1"]) + JANELA_FOLGA_S
        if dur:
            b = min(b, float(dur))
        if out and a <= out[-1][1] + JUNTA_S and b - out[-1][0] <= JANELA_MAX_S:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in out if b - a > 0.05]


def ouvir_a_voz(c) -> tuple[list[list] | None, str, str | None]:
    """Transcrição da VOZ por janelas das peças de voz -> (palavras no tempo do filme, de onde ouviu, erro). Sem transcritor ou
    com transcrição quebrada em todas as janelas: (None, onde, motivo)."""
    import soundfile as sf

    from motor.etapas.montagem.comum import ler_audio
    stems = getattr(c, "stems", None) or {}
    arq, onde = (stems["voz"], "stem voz") if "voz" in stems else ((c.mix if c.mix is not None else c.final), "mix por janela")
    ouvidas, erro, ouvidas_ok = [], None, 0
    for a, b in janelas_da_voz(c.edl.get("voz") or [], c.edl.get("duracao")):
        nome = f"voz_janela:{'stem' if 'voz' in stems else 'mix'}:{a:.2f}-{b:.2f}"
        tmp = pathlib.Path(c.evid) / f"_{nome.replace(':', '_')}.wav"
        try:
            x = ler_audio(arq, s0=a, dur=b - a, sr=16000, cfg=getattr(c, "cfg", None))
            sf.write(str(tmp), x, 16000, subtype="PCM_16")
            tr = c.transcrever(nome, tmp)
        finally:
            tmp.unlink(missing_ok=True)
        if not tr or tr.get("erro"):
            erro = (tr or {}).get("erro") or "sem transcritor"
            continue
        ouvidas_ok += 1
        ouvidas += [[float(w[0]) + a, float(w[1]) + a, w[2], w[3]] for w in c.palavras(tr)]
    if not ouvidas_ok:
        return None, onde, erro
    return ouvidas, onde, None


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
    ouvidas = c.palavras(tr)
    # número que a verificação de fatos corrigiu na tela (falou 269, a tela diz 275) não conta contra o recall
    trocadas = {round(float(t["t"]), 2) for t in ((c.edl.get("qa") or {}).get("fatos") or {}).get("trocas") or [] if t.get("onde") == "legenda"}
    alvo = [(w[0], normalizar(w[2])) for w in leg if len(normalizar(w[2])) >= 3 and round(float(w[0]), 2) not in trocadas]
    n_achou, n_alvo = recall(alvo, ouvidas)
    rec = n_achou / max(1, n_alvo)
    val.update(recall=round(rec, 2), conferidas=n_alvo)
    det.append(f"{n_achou}/{n_alvo} palavras da legenda ouvidas no mix ({rec:.0%})")
    if alvo and rec < RECALL_MIN:
        # 15/12: o mix não bate; a régua passa a ser a voz (a música atrapalha a transcrição, não a legenda)
        pal_voz, onde, erro = ouvir_a_voz(c)
        if pal_voz is None:
            ok = False
            det.append(f"NÃO VERIFICADO na voz ({onde}: {str(erro)[:120]}); a versão não é entregue sem ouvir")
        else:
            v_achou, _ = recall(alvo, pal_voz)
            rec_v = v_achou / max(1, n_alvo)
            val.update(recall_voz=round(rec_v, 2), ouvido_na_voz=onde)
            if rec_v >= RECALL_MIN:
                det.append(f"na voz ({onde}): {v_achou}/{n_alvo} ({rec_v:.0%}): a legenda bate com a fala; a música atrapalha a "
                           f"transcrição do mix, não reprova")
            else:
                ok = False
                det.append(f"na voz ({onde}) também não bate: {v_achou}/{n_alvo} ({rec_v:.0%}, pede {RECALL_MIN:.0%})")
    return {"ok": ok, "valor": val, "detalhe": "; ".join(det)}
