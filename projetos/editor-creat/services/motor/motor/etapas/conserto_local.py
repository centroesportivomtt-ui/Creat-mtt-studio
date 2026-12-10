"""Conserto cirúrgico depois da conferência (pedido do Marcos, 28/11): quando a conferência reprova, o editor conserta SÓ o ponto
que falhou, no EDL da versão anterior, e monta a versão seguinte. Nada de pedir ao diretor a direção inteira de novo (2,5 a 4 min
e dinheiro por rodada, e o que já estava certo podia mudar).

O que se conserta aqui, sem modelo e sem chamada paga:
- cobertura_sintonia: plano de apoio com rosto por cima da fala de outra pessoa. O trecho que falhou volta para o plano de quem
  fala (mesma câmera e mesmo relógio da peça de voz, então a boca bate por construção). O resto do plano fica como estava.
- fala_cortada: o fim da peça sobe até a primeira pausa de verdade depois da palavra (e o começo desce até a pausa antes), com
  as mesmas funções da conferência; o resto do filme anda no mapa de tempo de `cortes.aplicar`.

O que não se conserta aqui (voz_externa, frase_repetida, tom de sala...) volta na lista `restantes`: aí a direção normal assume,
como antes. Sem nada consertado, nada muda."""
from __future__ import annotations

import copy
import re

from motor.etapas.qa import cobertura_sintonia as CS

MIN_SOBRA_S = 0.2          # sobra de plano menor que isto é absorvida pelo trecho trocado (não nasce plano de 2 quadros)
IDS_CONSERTAVEIS = ("cobertura_sintonia", "fala_cortada", "voz_externa", "tom_sala_sem_voz", "zona_segura", "true_peak", "logo_100")
RE_LOGO_PNG_MARCA = re.compile(r"^(?:/@abs)?/?(?:[^\s]*/)?marcas/([a-z0-9][a-z0-9-]{0,39})/logo\.png$")
Y_LEGENDA_MAX = 0.66       # a zona segura (QA) barra texto abaixo de ~0,70 da altura com legenda de 2 linhas (V38, 29/11)


def _src(x: dict, t: float) -> float:
    return CS._src(x, t)


def _modelo(planos: list[dict], fonte: str, t: float, excluir: str) -> dict | None:
    """Plano da mesma câmera (de preferência o mais perto no tempo) para herdar enquadre, cor e tratamento."""
    cand = [p for p in planos if p["id"] != excluir and CS._base(p["fonte"]) == CS._base(fonte) and not p.get("janela") and not p.get("rampa")]
    return min(cand, key=lambda p: abs((float(p["t0"]) + float(p["t1"])) / 2 - t)) if cand else None


def consertar_cobertura(edl: dict, reprovados: list[str]) -> list[str]:
    """Troca, NO LUGAR, o trecho de cada plano reprovado que cobre fala que não é dele pelo plano de quem fala. Devolve as notas."""
    planos = sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))
    vozes = {v["id"]: v for v in edl.get("voz") or []}
    alvo = set(reprovados or [])
    novos, notas = [], []
    for p in planos:
        if p["id"] not in alvo or p.get("janela") or p.get("rampa"):
            novos.append(p)
            continue
        cruz = sorted((x for x in CS.cruzamentos([p], list(vozes.values())) if not x["sincronizado"]), key=lambda x: x["a"])
        if not cruz:
            novos.append(p)
            continue
        t0, t1 = float(p["t0"]), float(p["t1"])
        trechos = []                                         # [a, b, voz] sem sobreposição
        for x in cruz:
            if trechos and x["a"] < trechos[-1][1] + 1e-6:
                if x["voz"] == trechos[-1][2]:
                    trechos[-1][1] = max(trechos[-1][1], x["b"])
                continue                                      # duas câmeras no mesmo trecho: fica o primeiro
            trechos.append([x["a"], x["b"], x["voz"]])
        for tr in trechos:                                    # sobra pequena nas pontas é absorvida pelo trecho trocado
            if tr[0] - t0 < MIN_SOBRA_S:
                tr[0] = t0
            if t1 - tr[1] < MIN_SOBRA_S:
                tr[1] = t1
        cursor, n = t0, 0
        for a, b, vid in trechos:
            v = vozes[vid]
            if a > cursor + 1e-6:                             # parte do plano antes do trecho: continua o plano de apoio
                novos.append({**copy.deepcopy(p), "id": f"{p['id']}p{n}", "t0": round(cursor, 4), "t1": round(a, 4),
                              "s0": round(_src(p, cursor), 4)})
                n += 1
            modelo = _modelo(planos, v["fonte"], (a + b) / 2, p["id"]) or p
            q = copy.deepcopy(modelo)
            q.update({"id": f"{p['id']}p{n}", "bloco": p.get("bloco", modelo.get("bloco")), "t0": round(a, 4), "t1": round(b, 4),
                      "fonte": v["fonte"], "vel": float(v.get("vel", 1.0) or 1.0), "s0": round(_src(v, a), 4)})
            novos.append(q)
            notas.append(f"{p['id']}: {a:.2f}-{b:.2f} s volta para quem fala ({vid}, câmera {v['fonte']})")
            n += 1
            cursor = b
        if t1 > cursor + 1e-6:                                # resto do plano depois do último trecho
            novos.append({**copy.deepcopy(p), "id": f"{p['id']}p{n}", "t0": round(cursor, 4), "t1": round(t1, 4),
                          "s0": round(_src(p, cursor), 4)})
    novos.sort(key=lambda p: float(p["t0"]))
    edl["planos"] = novos
    return notas


def _recuar_fim(env: dict, s1: float, pal: list, piso: float) -> float | None:
    """Sem pausa para estender: o fim volta para a pausa ANTES da palavra que o corte partiu (a frase acaba na palavra anterior),
    com a mesma régua de pausa da conferência (_deixar_terminar procurando do fim da palavra anterior até o começo da partida)."""
    from motor.etapas.montagem import cortes as C
    partidas = sorted((w for w in pal if w[0] < s1 - 0.02 < w[1] + 0.3), key=lambda w: -w[0])
    for w in partidas:
        antes = [x[1] for x in pal if x[1] <= w[0] + 0.01]
        de = (max(antes) if antes else w[0] - 0.6) - 0.02
        if de <= piso + 0.3:
            continue
        ext = C._deixar_terminar(env, de, w[0] - 0.01)
        if ext is not None:
            return ext
    return None


def _dentro_de_palavra(pal: list, c: float) -> bool:
    """A mesma régua das palavras da fonte da conferência (qa/fala_cortada.reguas_do_fim): corte no meio de uma palavra."""
    return any(w[0] + 0.04 < c < w[1] - 0.05 for w in pal if len(w) > 1)


def _varrer_fim(env: dict, s1: float, pal: list, piso: float, teto: float | None) -> float | None:
    """Último recurso, com a MESMA régua da conferência (audio_fala.corte_final_ok). Ordem: recuo curto (até 0,6 s, só tira
    a palavra partida), depois estender até a primeira pausa de verdade depois de uma palavra (até 2,5 s; a legenda não perde
    palavra dita). Recuo longo não entra: tiraria fala que a legenda ainda mostra."""
    from motor import audio_fala as AF
    fins = sorted({round(w[1], 3) for w in pal if len(w) > 1})
    perto = [x for x in reversed(fins) if max(piso + 0.5, s1 - 0.6) < x < s1 - 0.02]
    frente = [x for x in fins if s1 < x < s1 + 2.5 and (teto is None or x + 0.2 < teto)]
    # a transcrição não pega tudo (fala sem palavra no fim do clipe): depois das palavras, varre de 10 em 10 ms
    perto += [round(s1 - k * 0.01, 3) for k in range(2, 61) if s1 - k * 0.01 > piso + 0.5 and round(s1 - k * 0.01, 3) not in perto]
    frente += [round(s1 + k * 0.01, 3) for k in range(1, 251) if teto is None or s1 + k * 0.01 < teto - 0.2]
    for x in perto + frente:
        for d in (0.0, 0.03, 0.06, 0.1, 0.15):
            c = x + d
            if (x in perto and c >= s1) or (teto is not None and c > teto - 0.05) or _dentro_de_palavra(pal, c):
                continue
            if AF.corte_final_ok(env, c)[0]:
                return round(c, 3)
    return None


def _recuo_longo(env: dict, s1: float, pal: list, piso: float) -> float | None:
    """Fala contínua, sem pausa nem para a frente nem por perto: o fim recua até a pausa natural anterior mais perto (até 8 s,
    a peça mantém pelo menos 1,5 s). A frase fica mais curta, mas termina limpa, no fim de uma palavra e fora de palavra."""
    from motor import audio_fala as AF
    fins = sorted({round(w[1], 3) for w in pal if len(w) > 1}, reverse=True)
    for x in fins:
        if x >= s1 - 0.6 or x < max(piso + 1.5, s1 - 8.0):
            continue
        for d in (0.0, 0.03, 0.06, 0.1, 0.15):
            c = x + d
            if c < s1 and not _dentro_de_palavra(pal, c) and AF.corte_final_ok(env, c)[0]:
                return round(c, 3)
    return None


def _avancar_inicio(env: dict, s0: float, pal: list, teto: float) -> float | None:
    """Começo colado sem pausa antes: a peça começa na palavra seguinte (sem o resto de sílaba)."""
    from motor import audio_fala as AF
    for w in sorted((w for w in pal if s0 + 0.02 < w[0] < s0 + 0.8), key=lambda w: w[0]):
        for cand in (w[0] - 0.05, w[0] - 0.03):
            if cand < teto - 0.3 and AF.corte_inicial_ok(env, cand)[0]:
                return round(cand, 3)
    return None


def _varrer_inicio(env: dict, s0: float, pal: list, piso: float | None, teto: float) -> float | None:
    """10/12 (projeto ULTRA no ar, "porque todo momento"): fala corrida, sem pausa logo antes nem logo depois do corte. Com a
    MESMA régua da conferência (audio_fala.corte_inicial_ok), nesta ordem: recuar até o começo de uma palavra anterior que
    tenha pausa antes (até 3 s: a frase ganha a palavra de ligação, a legenda acompanha), avançar algumas palavras (até 1,5 s)
    e, por último, recuar até o começo da frase (até 8 s). Nunca entra na peça anterior da mesma câmera (`piso`) e a peça
    fica com pelo menos 1 s."""
    from motor import audio_fala as AF
    inicios = sorted({round(w[0], 3) for w in pal if len(w) > 1})
    lim = (piso if piso is not None else -1e9)

    def tenta(cands):
        for x in cands:
            for d in (0.03, 0.06, 0.1, 0.15, 0.0):
                c = x - d
                if c <= lim or c < 0 or c > teto - 1.0 or _dentro_de_palavra(pal, c):
                    continue
                if AF.corte_inicial_ok(env, c)[0]:
                    return round(c, 3)
        return None
    atras_perto = [x for x in reversed(inicios) if s0 - 3.0 <= x < s0 - 0.02]
    frente = [x for x in inicios if s0 + 0.02 < x <= s0 + 1.5]
    atras_longe = [x for x in reversed(inicios) if s0 - 8.0 <= x < s0 - 3.0]
    return tenta(atras_perto) or tenta(frente) or tenta(atras_longe)


def forcar_cortes(edl: dict, problemas: list[dict], envs: dict, offs: dict, pals: dict | None = None) -> dict:
    """{id da peça: {"s1"|"s0": novo ponto}} para as pontas que a conferência reprovou: o fim vai até a primeira pausa de verdade
    depois da palavra, o começo volta até a pausa antes. Ponta que bateria em outra peça da mesma câmera fica de fora."""
    from motor.etapas.montagem import cortes as C
    vz = {v["id"]: v for v in edl.get("voz") or []}
    out: dict[str, dict] = {}
    for pr in problemas or []:
        v = vz.get(pr.get("id"))
        if v is None or v["fonte"] not in envs:
            continue
        env, off = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0))
        outras = [o for o in vz.values() if o is not v and o["fonte"] == v["fonte"]]
        if pr.get("onde") == "fim":
            depois = [o["s0"] - off for o in outras if o["s0"] - off > v["s1"] - off + 0.05]
            pal = [(w[0] - off, w[1] - off) for w in (pals or {}).get(v["fonte"], []) if len(w) > 1]
            ext = C._deixar_terminar(env, v["s1"] - off, (min(depois) - 0.05) if depois else None)
            if ext is not None and _dentro_de_palavra(pal, ext):
                ext = None                      # o som diz que acabou, mas a transcrição põe o corte no meio de uma palavra
            if ext is None:
                ext = _recuar_fim(env, v["s1"] - off, pal, v["s0"] - off)
                if ext is not None and _dentro_de_palavra(pal, ext):
                    ext = None
                if ext is None:
                    ext = _varrer_fim(env, v["s1"] - off, pal, v["s0"] - off, (min(depois) - 0.05) if depois else None)
                if ext is None:
                    ext = _recuo_longo(env, v["s1"] - off, pal, v["s0"] - off)
            if ext is not None:
                out.setdefault(v["id"], {})["s1"] = round(ext + off, 3)
        elif pr.get("onde") == "inicio":
            antes = [o["s1"] - off for o in outras if o["s1"] - off < v["s0"] - off - 0.05]
            ext = C._deixar_comecar(env, v["s0"] - off, (max(antes) + 0.05) if antes else None)
            if ext is None:
                pal = [(w[0] - off, w[1] - off) for w in (pals or {}).get(v["fonte"], []) if len(w) > 1]
                ext = _avancar_inicio(env, v["s0"] - off, pal, v["s1"] - off)
                if ext is None:
                    ext = _varrer_inicio(env, v["s0"] - off, pal, (max(antes) + 0.05) if antes else None, v["s1"] - off)
            if ext is not None:
                out.setdefault(v["id"], {})["s0"] = round(ext + off, 3)
    return out


DIAGNOSTICO: dict = {}     # por que a fala cortada não teve conserto local (vai na mensagem do editor)


def consertar_logo(edl: dict, vetor=None) -> list[str]:
    """09/12 (teste no ar): versão dirigida antes da logo em vetor guarda `marcas/<cliente>/logo.png` no fecho e a conferência
    reprova ("não é vetor"). Não é caso de diretor: a chave troca para o SVG da mesma marca (`vetor(slug)` vetoriza na hora, uma
    vez) e, sem vetor possível, a logo do cliente sai do fecho. O filme nunca fica preso por causa da logo."""
    chaves: dict[str, str | None] = {}

    def troca(ch):
        m = RE_LOGO_PNG_MARCA.match(str(ch or ""))
        if not m:
            return ch, False
        slug = m.group(1)
        if slug not in chaves:
            try:
                chaves[slug] = (vetor(slug) if vetor else None) or None
            except Exception:  # noqa: BLE001 - sem vetorizar, a logo sai; o filme segue
                chaves[slug] = None
        return chaves[slug], True

    for mo in edl.get("motion") or []:
        pr = mo.get("props") if isinstance(mo, dict) else None
        if not isinstance(pr, dict):
            continue
        for k in ("logo_cliente", "logo_parceiro"):
            if pr.get(k):
                nova, eh_marca = troca(pr[k])
                if eh_marca and nova:
                    pr[k] = nova
                elif eh_marca:
                    pr.pop(k, None)
    qa = edl.get("qa") if isinstance(edl.get("qa"), dict) else None
    if qa and qa.get("logos"):
        logos = []
        for q in qa["logos"]:
            nova, eh_marca = troca((q or {}).get("chave"))
            if not eh_marca:
                logos.append(q)
            elif nova:
                logos.append({**q, "chave": nova})
        qa["logos"] = logos
    return [f"logo de {s}: o fecho passa a usar o vetor" if ch else f"logo de {s} saiu do fecho (só existe em PNG e não deu para vetorizar)"
            for s, ch in sorted(chaves.items())]


def _novo_tom_sala(edl: dict, fontes) -> dict | None:
    """O tom de sala (cama de ambiente sob as pausas) foi tirado de um trecho que tem fala (29/11, Bastidor: C08 102-105 s caía em
    cima de «Qualidade mensurável»). Procura, na mesma fonte (e depois nas outras), a pausa mais longa sem nenhuma palavra da
    transcrição e fora de qualquer peça de voz usada, com folga de 0,4 s de cada lado."""
    from motor.etapas.montagem import cortes as C
    ts = edl.get("tom_sala") or {}
    if not ts:
        return None
    dur = float(ts["s1"]) - float(ts["s0"])
    fontes_ids = [ts["fonte"]] + [f for f in (edl.get("fontes") or {}) if f != ts["fonte"]]
    for fid in fontes_ids:
        try:
            pal = sorted((float(w[0]), float(w[1])) for w in C.palavras(fontes, fid) if len(w) > 1)
        except Exception:  # noqa: BLE001
            continue
        if not pal:
            continue
        usados = [(float(v["s0"]), float(v["s1"])) for v in edl.get("voz") or [] if v.get("fonte") == fid]
        folga = 0.4
        melhor = None
        bordas = [(0.0, pal[0][0])] + [(pal[i][1], pal[i + 1][0]) for i in range(len(pal) - 1)]
        for a, b in bordas:
            ini, fim = a + folga, b - folga
            if fim - ini < dur:
                continue
            ini2 = ini
            ok = False
            while ini2 + dur <= fim:                          # desliza a janela até sair de cima das peças de voz
                if all(ini2 + dur <= u0 - folga or ini2 >= u1 + folga for u0, u1 in usados):
                    ok = True
                    break
                ini2 += 0.25
            if ok and (melhor is None or (fim - ini) > melhor[2]):
                melhor = (ini2, ini2 + dur, fim - ini)
        if melhor:
            return {**ts, "fonte": fid, "s0": round(melhor[0], 2), "s1": round(melhor[1], 2)}
    return None


def _limpar_legenda(edl: dict) -> None:
    """A legenda só mostra palavra dita: tira as que ficaram fora de toda peça de voz (cauda cortada pelo conserto)."""
    leg = edl.get("legendas") or {}
    pal = leg.get("palavras")
    if not pal:
        return
    faixas = [(float(v["t0"]) - 0.08, float(v["t1"]) + 0.08) for v in edl.get("voz") or []]
    leg["palavras"] = [w for w in pal if any(a <= (float(w[0]) + float(w[1])) / 2 <= b for a, b in faixas)]


def veio_de_fora(edl: dict) -> dict | None:
    """02/12: o EDL (ou um conserto local dele) nasceu de POST .../edl, mandado por quem conserta fora com o pré-voo.
    `origem.conserto_externo` passa adiante na linhagem (o conserto local copia a origem). None = EDL do editor."""
    ce = ((edl or {}).get("origem") or {}).get("conserto_externo")
    return ce if isinstance(ce, dict) else None


def checagens_que_barram(qa: dict) -> dict[str, dict]:
    return {c["id"]: c for c in (qa or {}).get("checagens") or [] if not c.get("ok") and c.get("bloqueia")}


def consertar(edl: dict, qa: dict, *, fontes=None, cfg=None, vetor=None) -> tuple[dict, list[str], list[str]]:
    """(edl novo, o que foi consertado, o que NÃO tem conserto local). O EDL de entrada não é alterado."""
    novo = copy.deepcopy(edl)
    DIAGNOSTICO.clear()
    barram = checagens_que_barram(qa)
    feitos, restantes = [], [i for i in barram if i not in IDS_CONSERTAVEIS]
    cs = barram.get("cobertura_sintonia")
    if cs:
        notas = consertar_cobertura(novo, ((cs.get("valor") or {}).get("reprovados")) or [])
        if notas:
            feitos += notas
        else:
            restantes.append("cobertura_sintonia")
    ve = barram.get("voz_externa")
    if ve:
        valor = ve.get("valor") or {}
        achados = valor.get("achados") or []
        # 09/12 (teste do modo ULTRA no ar): plano com som direto além do fim da gravação ficava "NÃO VERIFICADO" para sempre
        # (não é achado, não tinha conserto). O que não existe na fonte não toca: o som direto desse plano sai.
        nv = valor.get("nao_verificados") or []
        alem = {a["id"] for a in nv if a.get("tipo") == "som_direto" and "o áudio da fonte tem" in str(a.get("motivo") or "")}
        nv_outros = [a for a in nv if a.get("id") not in alem]
        diretos = {a["id"] for a in achados if a.get("tipo") == "som_direto"}
        outros = [a for a in achados if a.get("tipo") != "som_direto"]
        mudos, curtos = [], []
        for p in novo.get("planos") or []:
            base = p["id"].split("p")[0] if "p" in p["id"][1:] else p["id"]
            if p.get("som_direto_db") is None:
                continue
            if p["id"] in diretos or base in diretos:
                p["som_direto_db"] = None
                mudos.append(p["id"])
            elif p["id"] in alem or base in alem:
                p["som_direto_db"] = None
                curtos.append(p["id"])
        if mudos:
            feitos.append(f"som direto silenciado em {', '.join(mudos)} (tinha conversa de fundo)")
        if curtos:
            feitos.append(f"som direto retirado em {', '.join(curtos)} (a gravação acaba antes do fim do plano)")
        if outros or nv_outros or not (mudos or curtos):
            restantes.append("voz_externa")
    lg = barram.get("logo_100")
    if lg:
        ruins = [i for i in (lg.get("valor") or []) if isinstance(i, dict) and i.get("erro")] if isinstance(lg.get("valor"), list) else []
        # só o caso "logo.png de marca cadastrada que não é vetor"; logo pequena, serrilhada ou imagem solta volta para a direção
        notas = consertar_logo(novo, vetor) if ruins and all(i.get("erro") == "não é vetor" and i.get("logo") == "logo.png" for i in ruins) else []
        if notas:
            feitos += notas
        else:
            restantes.append("logo_100")
    ts_ = barram.get("tom_sala_sem_voz")
    if ts_:
        nts = _novo_tom_sala(novo, fontes) if fontes is not None else None
        if nts:
            novo["tom_sala"] = nts
            feitos.append(f"tom de sala trocado para {nts['fonte']} {nts['s0']:.2f}-{nts['s1']:.2f} s (o anterior tinha fala por cima)")
        else:
            restantes.append("tom_sala_sem_voz")
    fc = barram.get("fala_cortada")
    if fc:
        forcar = {}
        if fontes is not None:
            try:
                from motor.etapas.montagem import cortes as C
                envs, offs = C.envelopes(novo, fontes, cfg)
                pals = {fid: C.palavras(fontes, fid) for fid in envs}
                probs = ((fc.get("valor") or {}).get("problemas")) or []
                forcar = forcar_cortes(novo, probs, envs, offs, pals)
                if not forcar:
                    ids = {v["id"] for v in novo.get("voz") or []}
                    DIAGNOSTICO["fala_cortada"] = (f"nenhuma pausa achada: {len(probs)} problema(s), {sum(1 for x in probs if x.get('id') in ids)} "
                                                   f"com peça no EDL, fontes ouvidas {sorted(envs)}, palavras {sum(len(x) for x in pals.values())}")
            except Exception as e:  # noqa: BLE001 - sem ouvir a fonte, a fala cortada volta para a direção
                DIAGNOSTICO["fala_cortada"] = f"não ouvi as fontes ({type(e).__name__}: {str(e)[:160]})"
                forcar = {}
        else:
            DIAGNOSTICO["fala_cortada"] = "sem as fontes"
        if forcar:
            from motor.etapas.montagem import cortes as C
            try:
                rel = C.ajustar_edl(novo, fontes, cfg, forcar_marca=True, forcar=forcar)
            except Exception as e:  # noqa: BLE001 - a fala volta para a direção; os outros consertos ficam
                rel = {"motivo": f"{type(e).__name__}: {str(e)[:160]}"}
            if rel.get("estado") == "ajustado":
                _limpar_legenda(novo)
                feitos += [f"{i}: fala termina na pausa de verdade" for i in sorted(forcar)]
            else:
                DIAGNOSTICO["fala_cortada"] = f"o ajuste dos cortes não fechou ({rel.get('estado')}: {str(rel.get('motivo') or rel.get('avisos'))[:160]})"
                restantes.append("fala_cortada")
        else:
            DIAGNOSTICO.setdefault("fala_cortada", f"nenhuma pausa achada para {len(((fc.get('valor') or {}).get('problemas')) or [])} corte(s)")
            restantes.append("fala_cortada")
    if "zona_segura" in barram:                              # texto fora da zona segura: a legenda sobe um passo (não desce nunca por isso)
        leg = novo.get("legendas") or {}
        y = float(leg.get("y", 0.62))
        if y > 0.5:
            leg["y"] = round(max(0.5, y - 0.03), 3)
            novo["legendas"] = leg
            feitos.append(f"legendas: sobem de {y:.2f} para {leg['y']:.2f} (texto fora da zona segura)")
        else:
            restantes.append("zona_segura")
    tp = barram.get("true_peak")
    if tp:
        # 01/12 (Bastidor 27-11 V168/V172, +0,70 dBTP com o mix em -1,8): o estouro nascia no codec, não no EDL. A montagem nova
        # (m2) mede o pico depois do AAC e limita ali; o EDL fica igual e a versão seguinte só monta de novo
        feitos.append(f"pico real: {tp.get('detalhe') or tp.get('valor')} no filme; a montagem nova limita o som medido depois do codec")
    if feitos:                                               # 01/12: o conserto nunca entrega voz por cima de voz
        from motor.etapas.montagem import cortes as C
        sb = C.separar_sobrepostas(novo)
        if sb["sobrepostas"]:
            _limpar_legenda(novo)
            feitos += [f"voz {x['depois']} separada de {x['antes']} ({x['s']:.2f} s por cima; sairia em dobro)".replace(".", ",")
                       for x in sb["sobrepostas"]]
    # 09/12: o texto sai de cima do rosto por medida, a cada montagem (montagem/rostos.py); descer a legenda às cegas aqui brigava com ele
    return novo, feitos, sorted(set(restantes))
