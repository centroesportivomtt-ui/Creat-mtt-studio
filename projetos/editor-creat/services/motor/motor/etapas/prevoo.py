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
`conferir` é função pura sobre o EDL: não grava nada, não cria versão nem job.

16/12 (onda 7): aqui mora também o PORTÃO (`portao`, etapa "portao" da fila, entre a direção e a montagem): monta só o áudio e
roda as checagens de áudio da conferência pelas mesmas funções antes do render do vídeo. Ver o bloco no fim do arquivo."""
from __future__ import annotations

import copy
import os
import pathlib
import shutil
import time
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


# ================================================================== 16/12 (onda 7): o portão antes do render
# Ordem do dono (16/12, "um dos piores erros que tem"): "Quando os vídeos saem, acontecem essas versões de erros, tipo V8, V9: sai a
# versão e depois olham os quadros para ver o defeito depois que já saiu." Super Kal 15-12 (p_89aa45e10e): v1, v4, v7, v8 e v9
# reprovaram pelos MESMOS bloqueios (fala_cortada, voz_externa, tom_sala_sem_voz), todos de ÁUDIO, e cada uma gastou o render do
# vídeo (planos e composição: ~127 s dos 128 s da montagem da v9; o áudio levou ~19 s) e a conferência inteira antes de reprovar.
#
# O portão: depois da direção (ou do conserto) e ANTES do render do vídeo, monta SÓ o áudio, pelos mesmos passos e funções da
# montagem (cortes pelo som, voz sobreposta separada, sincronia das câmeras; voz, trilha, efeitos, sons reais do cache e mix), e
# roda nele as checagens de áudio da conferência pelas MESMAS funções (`qa.conferir_audio`: legenda_x_fala, fala_cortada,
# voz_externa, tom_sala_sem_voz), mais o preto sem plano do EDL (`qa.quadros_pretos.buracos_sem_plano`, a mesma função com que a
# conferência diz qual preto é buraco do EDL). Reprovou: a versão não vai para a montagem e volta ao conserto com o motivo exato
# (o pipeline decide; nada aparece para o dono). Passou: a montagem segue e a conferência completa ainda julga o filme pronto.
# O portão que quebra (fonte que não se lê, ffmpeg) não segura nada: a montagem segue e a conferência completa julga (como antes).

PORTAO_PRETO_MIN_QUADROS = 3       # a conferência usa blackdetect com d = 3 quadros (qa/quadros_pretos.py)


def portao_ligado() -> bool:
    """EDITOR_PORTAO=0 desliga (volta ao caminho antigo: direção -> montagem -> conferência)."""
    return (os.environ.get("EDITOR_PORTAO") or "1").strip() != "0"


def portao_registrado() -> bool:
    """A etapa está no registro que o worker usa agora (`registrar` roda no import deste módulo; o worker importa no início)."""
    from motor import etapas
    return "portao" in etapas._REGISTRO


def preparar_edl(edl: dict, fontes, cfg=None) -> tuple[dict, list[str]]:
    """O EDL como a montagem vai usá-lo no ÁUDIO: uma cópia com os passos da etapa de montagem que mexem na voz e no som direto, na
    mesma ordem e pelas mesmas funções (`cortes.ajustar_edl`, `cortes.separar_sobrepostas`, `montagem._sincronizar`). Os passos
    de imagem (fatos, que chama serviço pago; limpeza de imagem; texto fora do rosto) não mudam o som e ficam de fora. A marca
    `origem.cortes_audio` faz a montagem não mexer de novo no que já está ajustado: o resultado aqui é o mesmo de lá."""
    from motor.etapas import montagem as M
    from motor.etapas.montagem import cortes as C
    e = copy.deepcopy(edl)
    notas = []
    rel = C.ajustar_edl(e, fontes, cfg)
    if rel.get("mexidas") or rel.get("juntadas"):
        notas.append(f"cortes pelo som: {rel.get('mexidas') or 0} ponta(s) mexida(s), {rel.get('juntadas') or 0} junção(ões)")
    sb = C.separar_sobrepostas(e)
    if sb.get("sobrepostas"):
        notas.append(f"{len(sb['sobrepostas'])} voz(es) sobreposta(s) separada(s)")
    M._sincronizar(e, fontes, cfg)
    return e, notas


def montar_audio(edl: dict, fontes, cfg, pasta) -> dict:
    """Só o áudio do filme, pela mesma sequência de `montagem._montar.audio()` (16/12; enquanto a montagem não expõe a função, a
    sequência fica espelhada aqui, chamando as MESMAS funções com os mesmos argumentos): voz (`voz.montar_voz`), trilha e faixas
    (`trilha.montar_trilha`), efeitos (`trilha.montar_sfx`), sons reais só do cache (`sons_reais.carregar` + `reais.pista`) e o mix
    (`mix.mixar`, que grava mix.wav e os stems). -> {"mix", "stems", "s"}."""
    from motor import biblioteca as BIB
    from motor.etapas import ErroDefinitivo
    from motor.etapas.montagem import mix as MIX
    from motor.etapas.montagem import reais as REAIS
    from motor.etapas.montagem import trilha as TR
    from motor.etapas.montagem import voz as VZ
    from motor.etapas.montagem.comum import SR
    t0 = time.time()
    pasta = pathlib.Path(pasta)
    voz, _ = VZ.montar_voz(edl, fontes, pasta / "tmp_audio", cfg)
    chave_tr = (edl.get("trilha") or {}).get("chave")
    arq_tr = fontes.arquivo_qualquer(chave_tr) if chave_tr else None
    if arq_tr is not None and not pathlib.Path(arq_tr).exists():
        raise ErroDefinitivo(f"trilha não encontrada: {chave_tr}")
    arquivos = {}
    for f in (edl.get("trilha") or {}).get("faixas") or []:
        a = fontes.arquivo_qualquer(f["chave"])
        if not pathlib.Path(a).exists():
            raise ErroDefinitivo(f"trilha não encontrada: {f['chave']}")
        arquivos[f["chave"]] = a
    trilha, _ = TR.montar_trilha(edl, arq_tr, arquivos)
    sfx, _ = TR.montar_sfx(edl, getattr(cfg, "som", "") or os.environ.get("MK_SOM") or str(BIB.pasta_sfx(cfg)))
    pista = None
    if edl.get("sons_reais"):
        from motor import sons_reais as SONS
        try:
            carregados = SONS.carregar(edl, cfg)
        except Exception:  # noqa: BLE001 - a montagem também segue sem os sons reais quando o cache não se lê
            carregados = []
        if carregados:
            try:
                pista, _ = REAIS.pista(edl, carregados, int(round(edl["duracao"] * SR)))
            except Exception:  # noqa: BLE001 - idem
                pista = None
    rel = MIX.mixar(edl, voz, trilha, sfx, fontes, pasta / "audio", cfg, reais=pista)
    shutil.rmtree(pasta / "tmp_audio", ignore_errors=True)
    return {"mix": rel["mix"], "stems": rel["stems"], "s": round(time.time() - t0, 1)}


def pretos_do_edl(edl: dict) -> dict:
    """Item `quadros_pretos` do portão: trecho do filme sem NENHUM plano (`qa.quadros_pretos.buracos_sem_plano`, a função com que
    a conferência separa o buraco do EDL do preto de cena), de 3 quadros ou mais (o d do blackdetect da conferência), fora do preto
    de propósito (`fx.janelas_escuras`: fade, íris) e fora de camada de tela cheia (`zona_segura.TELA_CHEIA`). O valor tem o
    formato da conferência ({pretos, sem_plano}), então o conserto (`conserto_local.cobrir_buracos`) age igual."""
    from motor.etapas.montagem.fx import janelas_escuras
    from motor.etapas.qa.quadros_pretos import buracos_sem_plano
    from motor.etapas.qa.zona_segura import TELA_CHEIA
    fps = float((edl.get("formato") or {}).get("fps") or 30)
    ok_jan = janelas_escuras(edl.get("fx", []) or [])
    cheias = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if m.get("modelo") in TELA_CHEIA]
    voz = edl.get("voz") or []
    ruins = []
    for a, b in buracos_sem_plano(edl, minimo=PORTAO_PRETO_MIN_QUADROS / fps - 1e-6):
        if any(a >= x - 0.05 and b <= y + 0.05 for x, y in ok_jan) or any(a >= x - 0.02 and b <= y + 0.02 for x, y in cheias):
            continue
        falando = any(min(b, float(v["t1"])) - max(a, float(v["t0"])) > 0.05 for v in voz)
        ruins.append({"t": [round(a, 2), round(b, 2)], "voz_por_baixo": falando})
    if not ruins:
        return {"id": "quadros_pretos", "ok": True, "bloqueia": True, "valor": [], "detalhe": "nenhum trecho sem plano no EDL"}
    inicio = [r for r in ruins if r["t"][0] < 0.05]
    det = (f"{len(ruins)} trecho(s) sem plano no EDL (tela preta): " + ", ".join(f"{r['t'][0]:.2f}-{r['t'][1]:.2f} s" for r in ruins[:5])
           + ("; o filme abre no preto" if inicio else "")
           + ("; com a voz falando por baixo" if any(r["voz_por_baixo"] for r in ruins) else ""))
    return {"id": "quadros_pretos", "ok": False, "bloqueia": True,
            "valor": {"pretos": [r["t"] for r in ruins], "sem_plano": ruins}, "detalhe": det}


def portao(edl: dict, fontes, cfg, pasta, *, preparado: bool = False) -> dict:
    """O portão inteiro, sem gravar nada fora de `pasta` (apagada no fim por quem chama). -> {"aprovado", "checagens" (todas, no
    formato do relatório da conferência), "notas", "audio_s", "tempo_s"}. `preparado=True`: o EDL já passou por `preparar_edl`."""
    from motor.etapas import qa as QA
    t0 = time.time()
    pasta = pathlib.Path(pasta)
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True, exist_ok=True)
    e, notas = (edl, []) if preparado else preparar_edl(edl, fontes, cfg)
    itens = [pretos_do_edl(e)]
    au = montar_audio(e, fontes, cfg, pasta)
    itens += QA.conferir_audio(e, cfg, mix=au["mix"], stems=au["stems"], fontes=fontes, evidencias=pasta / "evid")
    sem_corte = anotar_reprovaveis(itens, ((e.get("origem") or {}).get("cortes_vale") or {}).get("reprovaveis") or [])
    return {"aprovado": not any(not x["ok"] and x["bloqueia"] for x in itens), "checagens": itens, "notas": notas,
            "audio_s": au["s"], "tempo_s": round(time.time() - t0, 1), **({"trechos_sem_corte": sem_corte} if sem_corte else {})}


def anotar_reprovaveis(itens: list[dict], reprovaveis: list[dict]) -> list[dict]:
    """16/12 (onda 7, fecho; revisão: "`reprovaveis` é saída que ninguém lê"): o resolvedor grava em `origem.cortes_vale.
    reprovaveis` a ponta que ficou colada porque NENHUM ponto perto dela passa nas réguas da conferência (a busca dele vai até
    1,2 s de cada lado). Quando a fala cortada do portão segura a MESMA ponta (mesma fonte, mesma ponta, a até 0,3 s), o problema
    leva `medido_antes` e o detalhe diz que o trecho não tem corte limpo: é o que chega ao diretor na correção (o relatório vai no
    prompt dele, direcao._prompt), para ele trocar o trecho em vez de escolher o mesmo. -> os trechos anotados."""
    fc = next((x for x in itens if x.get("id") == "fala_cortada" and not x.get("ok")), None)
    if fc is None or not reprovaveis or not isinstance(fc.get("valor"), dict):
        return []
    out = []
    for pr in fc["valor"].get("problemas") or []:
        if not isinstance(pr, dict):
            continue
        try:
            s = float(pr.get("s"))
        except (TypeError, ValueError):
            continue
        r = next((r for r in reprovaveis if isinstance(r, dict) and r.get("fonte") == pr.get("fonte") and r.get("ponta") == pr.get("onde")
                  and abs(float(r.get("s") or -99) - s) <= 0.3), None)
        if r is not None:
            pr["medido_antes"] = str(r.get("motivo") or "")[:300]
            out.append({"fonte": pr.get("fonte"), "s": round(s, 2), "ponta": pr.get("onde"), "palavra": pr.get("palavra")})
    if out:
        fc["detalhe"] = (fc.get("detalhe") or "") + "; medido antes de montar (resolvedor): " + ", ".join(
            f"{t['fonte']} {t['s']:.0f} s («{t['palavra']}», {t['ponta']})" for t in out) + \
            " não tem ponto de corte que passe nas réguas da conferência: troque o trecho em vez de mexer no corte"
    return out


def relatorio_portao(projeto: str, v: str, rel: dict) -> dict:
    """O relatório do portão no formato do qa.schema.json (marcado `portao`): gravado como qa.json da tentativa que o portão
    segurou, para o conserto ler o relatório COMPLETO (valor de cada checagem) como lê o da conferência."""
    return {"versao": "1", "projeto": projeto, "video": f"saidas/{projeto}/{v} (portão: só o áudio, sem vídeo montado)",
            "aprovado": bool(rel["aprovado"]), "portao": True,
            "checagens": [{k: x[k] for k in ("id", "ok", "bloqueia", "valor", "detalhe", "evidencia") if k in x} for x in rel["checagens"]],
            "tempo_s": rel.get("tempo_s")}


def etapa_portao(ctx) -> dict:
    """Etapa `portao` (fila do motor, entre a direção e a montagem). Grava saidas/<p>/<v>/portao.json (histórico técnico de toda
    tentativa) e, quando segura, o qa.json da tentativa (relatório completo para o conserto). Nunca muda o estado da versão: quem
    decide é o pipeline."""
    import io
    import json

    from motor.etapas import ainda_e_minha
    from motor.etapas.conserto_local import veio_de_fora
    from motor.etapas.montagem.comum import Fontes
    p, v = ctx.projeto, ctx.alvo or "v1"
    arm = ctx.armazenamento
    base = f"saidas/{p}/{v}"
    edl = json.loads(pathlib.Path(arm.caminho_local(f"{base}/edl.json")).read_text(encoding="utf-8"))
    ext = {"edl_externo": veio_de_fora(edl)} if veio_de_fora(edl) else {}
    if not portao_ligado():
        return {"aprovado": True, "portao": True, "desligado": True, **ext}
    trabalho = pathlib.Path(ctx.cfg.dados) / "tmp" / "portao" / p / v
    ctx.progresso(0.05, "Conferindo o áudio antes de montar o vídeo")
    try:
        rel = portao(edl, Fontes(edl, arm, ctx.cfg.dados), ctx.cfg, trabalho)
    except Exception as e:  # noqa: BLE001 - o portão nunca segura sozinho por defeito dele: a montagem e a conferência completa seguem
        rel = {"aprovado": True, "checagens": [], "nao_rodou": f"{type(e).__name__}: {str(e)[:300]}"}
    finally:
        shutil.rmtree(trabalho, ignore_errors=True)
    ainda_e_minha(ctx)
    arm.gravar(f"{base}/portao.json", io.BytesIO(json.dumps(rel, ensure_ascii=False, indent=1).encode()))
    falhas = [{"id": x["id"], "ok": False, "bloqueia": True, "detalhe": x.get("detalhe", ""), "valor": x.get("valor")}
              for x in rel["checagens"] if not x["ok"] and x["bloqueia"]]
    if falhas:
        arm.gravar(f"{base}/qa.json", io.BytesIO(json.dumps(relatorio_portao(p, v, rel), ensure_ascii=False, indent=1).encode()))
    resumo_txt = ("aprovado no portão" if not falhas else "segurado no portão — " + " | ".join(f"{f['id']}: {f['detalhe']}" for f in falhas))
    sem_estrategia = sem_estrategia_nova(edl, falhas)
    return {"aprovado": not falhas, "portao": True, "resumo": resumo_txt[:2000], "checagens": falhas, "tempo_s": rel.get("tempo_s"),
            "audio_s": rel.get("audio_s"), **({"nao_rodou": rel["nao_rodou"]} if rel.get("nao_rodou") else {}),
            **({"sem_estrategia": sem_estrategia} if sem_estrategia else {}),
            **({"trechos_sem_corte": rel["trechos_sem_corte"]} if rel.get("trechos_sem_corte") else {}), **ext}


def sem_estrategia_nova(edl: dict, falhas: list[dict]) -> list[str]:
    """Os alvos que barram agora, quando TODOS já tentaram toda a ESCALADA na memória da linhagem (`origem.memoria_conserto.tentou`,
    que desde o fecho de 16/12 inclui o passo do diretor: conserto_local.herdar_memoria): mais uma volta daria o mesmo filme (e
    chamaria o diretor pago de novo para o mesmo trecho). Vazio quando algum alvo ainda tem saída ou quando barra uma checagem
    sem escalada (o diretor ainda pode resolver).
    Escolha de projeto (assumida em 16/12): a fala cortada só fica sem saída DEPOIS de o diretor ter tido a chance de trocar o
    trecho; aí o editor para e pergunta ao dono ("tiro esse trecho?") em vez de pagar outra direção que devolveria o mesmo."""
    from motor.etapas import conserto_local as CL
    o = edl.get("origem") or {}
    tentou = CL._tentou(o.get(CL.MEMORIA) if isinstance(o.get(CL.MEMORIA), dict) else {})
    alvos = [(f["id"], a) for f in falhas for a in CL.alvos_da_checagem(f["id"], f)]
    if not alvos or any(cid not in CL.ESCALADA for cid, _ in alvos):
        return []
    sem = [a for cid, a in alvos if not CL.restam(cid, tentou.get(a))]
    return sorted(set(sem)) if len(sem) == len(alvos) else []


def registrar() -> None:
    """`portao` não está em etapas.ORDEM/FUNDO (outro escritor): o registro é direto, como o do master 4K."""
    from motor.etapas import _REGISTRO
    _REGISTRO["portao"] = etapa_portao


registrar()
