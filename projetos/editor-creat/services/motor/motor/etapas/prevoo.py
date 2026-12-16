"""Pré-voo do EDL, sem render (02/12): o que a montagem e a conferência fariam com um EDL, em segundos, antes de gastar uma
montagem de 10 a 15 min no Railway.

Medido em 02/12: uma reedição levou mais de 2 horas porque cada tentativa era uma montagem completa, e a conferência reprovava
coisas que dava para saber antes de montar. Aqui entram só as réguas que não precisam do filme pronto, e sempre as MESMAS
funções da montagem e da conferência (nada de cópia):

- cortes: as pontas de voz que a régua 1 da conferência reprova (`cortes.reprovadas`, que chama `qa.fala_cortada.conferir_pecas`)
  e o ponto que a montagem escolheria (`cortes.novos_limites`), com os envelopes e as palavras das fontes do projeto pelo mesmo
  caminho do conserto local (`cortes.envelopes`, `cortes.palavras`, `Fontes`). Peça em `qa.cortes_confirmados` fica de fora.
  Quando alguma ponta anda, a montagem reacomoda o filme (`cortes.aplicar`): a simulação diz quanto a duração muda.
- linha_do_tempo: planos contíguos, voz sem sobreposição (`voz.sobreposicoes`, a régua de `separar_sobrepostas`), duração igual
  ao fim do último plano, camadas de motion dentro do filme e tempos absolutos das props dentro da própria camada.
- legenda: palavra fora de toda janela de voz (a régua de `conserto_local._limpar_legenda`) e, só para informação, palavras
  que cairiam sob camada que cobre a legenda (`overlay.COBRE_LEGENDA`).

Fonte cujo áudio não dá para ler vai em `nao_verificado` (e `ok` fica falso: o que não foi ouvido não é dado como certo).
Função pura sobre o EDL: não grava nada, não cria versão nem job."""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor

TOL_PLANO = 0.02           # s: menos que um quadro a 30 fps; a montagem arredonda a 4 casas
TOL_DURACAO = 0.05
TOL_MOTION = 0.01
FOLGA_PROPS = 0.5          # tempo absoluto de prop vale de `de - 0,5` até `ate + 0,5` da própria camada
FOLGA_LEGENDA = 0.08       # a mesma de conserto_local._limpar_legenda
PROPS_TEMPO = ("toque", "segue")
LISTA_MAX = 60


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# ------------------------------------------------------------------ fontes
def ouvir_fontes(edl: dict, fontes, cfg=None) -> tuple[dict, dict, dict, list[dict]]:
    """(envelopes, offsets, palavras, nao_verificado). Uma fonte por vez em paralelo, cada uma pela mesma `cortes.envelopes` da
    montagem; a que falha (arquivo sumido, sem áudio, ffmpeg) vai para `nao_verificado` e as outras seguem."""
    from motor.etapas.montagem import cortes as C
    ids = sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")})

    def um(fid):
        try:
            # 16/12 (fechamento da onda 6): a origem vai junto (a marca ouvido_onda6 decide se o Silero entra, igual à conferência)
            sub = {"voz": [v for v in edl.get("voz") or [] if v.get("fonte") == fid], "origem": edl.get("origem") or {}}
            e, o = C.envelopes(sub, fontes, cfg)
            return fid, e[fid], o[fid], C.palavras(fontes, fid), None
        except Exception as ex:  # noqa: BLE001 - a fonte fica sem verificar; o pré-voo nunca quebra por uma fonte
            return fid, None, None, None, f"{type(ex).__name__}: {str(ex)[:200]}"
    envs, offs, pals, nao = {}, {}, {}, []
    if not ids:
        return envs, offs, pals, nao
    with ThreadPoolExecutor(max_workers=min(4, len(ids))) as ex:
        for fid, env, off, pal, erro in ex.map(um, ids):
            if erro:
                nao.append({"fonte": fid, "motivo": erro})
            else:
                envs[fid], offs[fid], pals[fid] = env, off, pal
    return envs, offs, pals, nao


# ------------------------------------------------------------------ cortes
def conferir_cortes(edl: dict, envs: dict, offs: dict, pals: dict, completo: bool) -> dict:
    from motor.etapas.montagem import cortes as C
    from motor.etapas.qa.fala_cortada import conferir_pecas
    voz = [v for v in edl.get("voz") or [] if v.get("fonte") in envs]
    out = {"itens": [], "confirmados_ignorados": [], "montagem_mexe": not C.ja_ajustado(edl), "reacomoda": None}
    if not voz:
        return out
    ruins = C.reprovadas(voz, envs, offs)
    detalhe = {(p["id"], p["onde"]): p for p in conferir_pecas(voz, envs, offs)}
    sub = {**edl, "voz": voz}
    limites = C.novos_limites(sub, envs, offs, pals)
    por_id = {v["id"]: v for v in limites}
    confirmados = set((edl.get("qa") or {}).get("cortes_confirmados") or [])
    for vid, onde in sorted(ruins, key=lambda r: (float(por_id[r[0]]["t0"]) if r[0] in por_id else 0.0, r[1] != "inicio")):
        if vid in confirmados:
            out["confirmados_ignorados"].append({"id": vid, "ponta": onde})
            continue
        v, d = por_id.get(vid), detalhe.get((vid, onde)) or {}
        if v is None:
            continue
        lado = "s1" if onde == "fim" else "s0"
        atual = float(d.get("s", v[lado]))
        novo = float(v["_" + lado])
        out["itens"].append({"id": vid, "ponta": onde, "fonte": v["fonte"], "t": d.get("t"), "s": round(atual, 3),
                             "palavra": d.get("palavra"), "motivo": d.get("motivo"),
                             "montagem": {lado: round(novo, 3), "anda_s": round(novo - float(v[lado]), 3)},
                             "nota": "; ".join(v["_nota"]) or None})
    if not out["montagem_mexe"] and out["itens"]:
        for it in out["itens"]:
            it["nota"] = ((it["nota"] + "; ") if it["nota"] else "") + ("a marca origem.cortes_audio bate com esta lista de voz: "
                                                                          "a montagem NÃO mexe, a conferência reprova como está")
    mexidas = [v for v in limites if v["_mexeu"] and v["id"] not in confirmados]
    if completo and out["montagem_mexe"] and mexidas:
        try:                                                # a montagem reacomoda o filme: quanto a duração anda e o que junta
            novo, rel, avisos = C.aplicar(copy.deepcopy(edl), limites)
            out["reacomoda"] = {"duracao_antes": edl.get("duracao"), "duracao_depois": novo["duracao"],
                                "delta_s": round(float(novo["duracao"]) - float(edl["duracao"]), 3),
                                "juntadas": sum(len(r["juntou"]) - 1 for r in rel if r["juntou"]), "avisos": avisos[:10]}
        except Exception as e:  # noqa: BLE001 - a simulação é conforto; os cortes já foram listados
            out["reacomoda"] = {"erro": f"{type(e).__name__}: {str(e)[:160]}"}
    return out


# ------------------------------------------------------------------ linha do tempo
def _tempos_das_props(props: dict) -> list[tuple[str, float]]:
    """(nome, t) de cada tempo ABSOLUTO das props: tempos [t, ...], letras [[t, ...], ...], toque, segue, itens [{t}] e qualquer
    número (ou lista de números) de prop cujo nome começa com «t_». `letras` booleano (legenda cinética) não é tempo."""
    out = []
    if not isinstance(props, dict):
        return out
    tempos = props.get("tempos")
    if isinstance(tempos, list):
        out += [(f"tempos[{i}]", float(x)) for i, x in enumerate(tempos) if _num(x)]
    letras = props.get("letras")
    if isinstance(letras, list):
        out += [(f"letras[{i}]", float(x[0])) for i, x in enumerate(letras) if isinstance(x, (list, tuple)) and x and _num(x[0])]
    for k in PROPS_TEMPO:
        if _num(props.get(k)):
            out.append((k, float(props[k])))
    for i, it in enumerate(props.get("itens") or [] if isinstance(props.get("itens"), list) else []):
        if isinstance(it, dict) and _num(it.get("t")):
            out.append((f"itens[{i}].t", float(it["t"])))
    for k, x in props.items():
        if not str(k).startswith("t_"):
            continue
        if _num(x):
            out.append((k, float(x)))
        elif isinstance(x, list):
            out += [(f"{k}[{i}]", float(y)) for i, y in enumerate(x) if _num(y)]
    return out


def conferir_linha_do_tempo(edl: dict) -> list[dict]:
    from motor.etapas.montagem import voz as VZ
    probs: list[dict] = []
    fontes = set((edl.get("fontes") or {}).keys())
    planos = sorted((p for p in edl.get("planos") or [] if not p.get("janela")), key=lambda p: (float(p["t0"]), float(p["t1"])))
    dur = float(edl.get("duracao") or 0)
    for p in edl.get("planos") or []:
        if p.get("fonte") not in fontes:
            probs.append({"tipo": "fonte_desconhecida", "id": p.get("id"), "detalhe": f"plano usa a fonte {p.get('fonte')}, fora de edl.fontes"})
        if float(p["t1"]) - float(p["t0"]) <= 0:
            probs.append({"tipo": "plano_vazio", "id": p.get("id"), "detalhe": f"t0 {p['t0']} >= t1 {p['t1']}"})
    if planos and float(planos[0]["t0"]) > TOL_PLANO:
        probs.append({"tipo": "buraco", "id": planos[0]["id"], "de": 0.0, "ate": float(planos[0]["t0"]),
                      "detalhe": f"o primeiro plano começa em {float(planos[0]['t0']):.3f} s (tela preta antes)"})
    for a, b in zip(planos, planos[1:]):
        gap = float(b["t0"]) - float(a["t1"])
        if gap > TOL_PLANO:
            probs.append({"tipo": "buraco", "id": f"{a['id']}/{b['id']}", "de": float(a["t1"]), "ate": float(b["t0"]),
                          "detalhe": f"{gap:.3f} s sem plano entre {a['id']} e {b['id']}"})
        elif gap < -TOL_PLANO:
            probs.append({"tipo": "planos_sobrepostos", "id": f"{a['id']}/{b['id']}", "de": float(b["t0"]), "ate": float(a["t1"]),
                          "detalhe": f"{b['id']} começa {-gap:.3f} s antes do fim de {a['id']}"})
    if planos:
        fim = max(float(p["t1"]) for p in planos)
        if abs(fim - dur) > TOL_DURACAO:
            probs.append({"tipo": "duracao", "detalhe": f"duracao {dur:.3f} s, mas o último plano acaba em {fim:.3f} s", "duracao": dur, "fim_planos": fim})
    else:
        probs.append({"tipo": "sem_planos", "detalhe": "o EDL não tem plano de imagem"})
    for v in edl.get("voz") or []:
        if v.get("fonte") not in fontes:
            probs.append({"tipo": "fonte_desconhecida", "id": v.get("id"), "detalhe": f"voz usa a fonte {v.get('fonte')}, fora de edl.fontes"})
        if float(v["t1"]) > dur + TOL_DURACAO or float(v["t0"]) < -TOL_MOTION:
            probs.append({"tipo": "voz_fora", "id": v.get("id"), "detalhe": f"voz {float(v['t0']):.2f}-{float(v['t1']):.2f} s fora do filme (0-{dur:.2f} s)"})
    for s in VZ.sobreposicoes(edl.get("voz") or []):
        probs.append({"tipo": "voz_sobreposta", "id": s["depois"], "antes": s["antes"], "s": s["s"],
                      "detalhe": f"voz {s['depois']} começa {s['s']:.3f} s antes do fim de {s['antes']}: a montagem empurra e reacomoda o filme"})
    for m in edl.get("motion") or []:
        de, ate = float(m["de"]), float(m["ate"])
        if de < -TOL_MOTION or ate > dur + TOL_MOTION or ate <= de:
            probs.append({"tipo": "motion_fora", "id": m.get("id"), "modelo": m.get("modelo"), "de": de, "ate": ate,
                          "detalhe": f"camada {m.get('id')} ({m.get('modelo')}) em {de:.2f}-{ate:.2f} s, filme 0-{dur:.2f} s"})
        # cartao_tipo puxa para o início da camada a parte cujo tempo (da fala) veio antes dela (kit cartao_tipo.js): só conta o depois
        antes_ok = m.get("modelo") == "cartao_tipo"
        fora = [(k, t) for k, t in _tempos_das_props(m.get("props") or {})
                if (t < de - FOLGA_PROPS and not (antes_ok and k.startswith("tempos"))) or t > ate + FOLGA_PROPS]
        if fora:
            pior = max(fora, key=lambda x: max(de - x[1], x[1] - ate))
            dist = max(de - pior[1], pior[1] - ate)
            probs.append({"tipo": "props_fora", "id": m.get("id"), "modelo": m.get("modelo"), "de": de, "ate": ate,
                          "props": [k for k, _ in fora][:LISTA_MAX], "pior": {"prop": pior[0], "t": round(pior[1], 3), "fora_s": round(dist, 3)},
                          "detalhe": f"{len(fora)} tempo(s) das props de {m.get('id')} fora da camada ({de:.2f}-{ate:.2f} s); "
                                     f"pior {pior[0]} = {pior[1]:.2f} s, {dist:.2f} s fora (tempos das props são absolutos, do filme)"})
    return probs


# ------------------------------------------------------------------ legenda
def conferir_legenda(edl: dict) -> dict:
    from motor.etapas.montagem.overlay import CINETICA_JUSTA, COBRE_LEGENDA
    pal = sorted((w for w in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) >= 3),
                 key=lambda w: float(w[0]))
    faixas = [(float(v["t0"]) - FOLGA_LEGENDA, float(v["t1"]) + FOLGA_LEGENDA) for v in edl.get("voz") or []]
    fora = [{"t0": round(float(w[0]), 3), "t1": round(float(w[1]), 3), "texto": str(w[2])} for w in pal
            if not any(a <= (float(w[0]) + float(w[1])) / 2 <= b for a, b in faixas)]
    sob = []
    for m in edl.get("motion") or []:
        if m.get("modelo") not in COBRE_LEGENDA:
            continue
        a, b = float(m["de"]), float(m["ate"])
        ocultas = [str(w[2]) for w in pal if a - CINETICA_JUSTA - 1e-6 <= float(w[0]) < b]
        if ocultas:
            sob.append({"camada": m.get("id"), "modelo": m.get("modelo"), "de": a, "ate": b, "n": len(ocultas),
                        "palavras": " ".join(ocultas)[:300]})
    return {"fora_da_voz": fora[:LISTA_MAX], "n_fora_da_voz": len(fora), "sob_camada": sob}


# ------------------------------------------------------------------ tudo
def conferir(edl: dict, fontes, cfg=None) -> dict:
    envs, offs, pals, nao = ouvir_fontes(edl, fontes, cfg)
    cortes = conferir_cortes(edl, envs, offs, pals, completo=not nao)
    linha = conferir_linha_do_tempo(edl)
    leg = conferir_legenda(edl)
    ok = not cortes["itens"] and not linha and not leg["n_fora_da_voz"] and not nao
    return {"ok": ok, "cortes": cortes["itens"], "cortes_confirmados_ignorados": cortes["confirmados_ignorados"],
            "montagem_mexe_nos_cortes": cortes["montagem_mexe"], "reacomoda": cortes["reacomoda"],
            "linha_do_tempo": linha, "legenda": leg, "nao_verificado": nao,
            "resumo": resumo(cortes["itens"], linha, leg, nao)}


def resumo(cortes: list, linha: list, leg: dict, nao: list) -> str:
    partes = []
    if cortes:
        partes.append(f"{len(cortes)} corte(s) de voz que a conferência reprovaria")
    if linha:
        tipos = sorted({p["tipo"] for p in linha})
        partes.append(f"{len(linha)} problema(s) na linha do tempo ({', '.join(tipos)})")
    if leg["n_fora_da_voz"]:
        partes.append(f"{leg['n_fora_da_voz']} palavra(s) da legenda fora da voz")
    if nao:
        partes.append(f"{len(nao)} fonte(s) sem verificar ({', '.join(x['fonte'] for x in nao)})")
    return "; ".join(partes) if partes else "nada que a montagem mexa nem que a conferência reprove nestas réguas"
