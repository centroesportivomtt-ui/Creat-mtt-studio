"""Conserto cirúrgico depois da conferência (pedido do Marcos, 28/11): quando a conferência reprova, o editor conserta SÓ o ponto
que falhou, no EDL da versão anterior, e monta a versão seguinte. Nada de pedir ao diretor a direção inteira de novo (2,5 a 4 min
e dinheiro por rodada, e o que já estava certo podia mudar).

O que se conserta aqui, sem modelo e sem chamada paga:
- cobertura_sintonia: plano de apoio com rosto por cima da fala de outra pessoa. O trecho que falhou volta para o plano de quem
  fala (mesma câmera e mesmo relógio da peça de voz, então a boca bate por construção). O resto do plano fica como estava.
- fala_cortada: o fim da peça sobe até a primeira pausa de verdade depois da palavra (e o começo desce até a pausa antes), com
  as mesmas funções da conferência; o resto do filme anda no mapa de tempo de `cortes.aplicar`.

O que não se conserta aqui (voz_externa, frase_repetida, tom de sala...) volta na lista `restantes`: aí a direção normal assume,
como antes. Sem nada consertado, nada muda.

15/12 (releitura do editor, onda 3: "conserto nunca reduz camadas criativas"): o conserto só apagava. Trocava a imagem de apoio
pelo plano de quem fala, silenciava o som do lugar e tirava a logo do cliente para a conferência passar. Agora:
- cobertura_sintonia: o apoio FICA. Só o take da própria fala deslocado (mesma câmera, mesmo trecho de fonte, boca fora de
  sincronia) é ressincronizado no lugar (`ressincronizar_cobertura`: o mesmo take, alinhado à voz). O resto vai para o diretor.
- voz_externa: conversa de fundo no som direto não é mais silenciada (vai para o diretor). Som direto que passa do fim da
  gravação sai (não existe som ali para tirar).
- logo_100: logo do cliente sem vetor possível não sai mais do fecho (vai para o diretor).
- quadros_pretos (novo): buraco sem plano no EDL (Super Kal 15-12: a voz fala sobre 0,8 s de preto) é coberto esticando o
  plano vizinho (`cobrir_buracos`), sem tirar nada.
- legenda_sobre_rosto e legenda_contraste (novos; as checagens só avisam): entram no mesmo conserto quando alguma outra
  checagem reprovou ("todos os achados numa correção só"). Rosto: a legenda muda de altura só no plano do cruzamento
  (`legendas.y_trechos`, o mesmo campo que montagem/rostos.py respeita). Contraste: a palavra-chave troca de cor quando a outra
  cor lê melhor no fundo medido (`corChave`) e, quando o contrato da legenda tiver o campo `contorno`, liga o contorno escuro.
- estab_borda e voz_natural (15/12, regras do dono, novos; só quando a própria checagem barra): plano que ondula ou estica borda vai pela estabilização guardada
  (`reestabilizar`: estab sim + zoom fixo, o LK com a guarda da montagem; o take contínuo inteiro junto); fundo que some ou salta
  entre os trechos sobe o tom de sala a diferença medida, ou ganha um tom de sala se o EDL não tinha (`casar_tom_sala`). A montagem
  já faz o principal sozinha (planos.guarda_lk e a guarda do vidstab; mix.casar_cama): isto é o passo a mais do conserto.
  cor_medida (pele) não tem conserto no EDL: o giro de pele é da montagem (planos.decidir_pele).

16/12 (onda 7, ordem do dono: "sai a versão e depois olham os quadros"; Super Kal 15-12: v1, v4, v7, v8 e v9 reprovadas pelos
MESMOS bloqueios):
- a mesma régua: o ponto novo de fala cortada passa pelas funções da CONFERÊNCIA antes de virar conserto (`audio_vales.fim_passa`
  = réguas 1, 2 e 3 de qa/fala_cortada; `audio_vales.inicio_passa` = régua 1 do começo), no envelope com que ela julga (arquivo
  inteiro a 16 kHz + o envelope cheio da régua 2). Na v9 o conserto levou o fim da B6.0.0 a 44,46 s pela régua do envelope e a
  conferência reprovou pela régua 4 (voz ativa no corte, «muito» não ouvida no mix): o conserto mirava com uma régua e era
  julgado com outra. Ponto que a conferência reprovaria não vira conserto (vai em DIAGNOSTICO);
- memória de tentativa (`origem.memoria_conserto`, na linhagem do EDL): o que cada alvo (peça e ponta, plano de apoio, tom de
  sala) já tentou. O mesmo bloqueio no mesmo alvo que o conserto anterior mirou é falha do conserto e troca de estratégia
  (ESCALADA): fala cortada "pausa" -> "recuo_limpo" (o corte vai a um ponto que passa em TODAS as réguas, inclusive sem voz ativa
  no corte, o que dispensa a palavra ouvida no mix); voz de fora no apoio "diretor" (regra de 15/12) -> "mutar_apoio" (o apoio
  entra mudo); tom de sala "trocar_trecho" -> "sem_tom_sala" (fica o ruído do lugar). Sem estratégia nova o alvo vai em
  `esgotados` e o pipeline, no teto, pergunta ao dono em uma frase (motivos_qa.frase_do_que_falta).
16/12 (fecho da onda 7): o alvo da fala cortada é o TRECHO (fonte@segundo:ponta, `alvo_fala`), não o id da peça (o diretor renumera);
  a escalada da fala cortada termina no diretor trocando o trecho ("trocar_trecho_diretor", anotado só quando a direção de
  correção roda: `herdar_memoria`), e a memória atravessa o diretor. As estratégias contam por conjunto (`restam`). O tom de sala
  só cai em "sem_tom_sala" quando a régua de SÍLABA da conferência (qa.modulacao_db, fecho de 16/12) segura: aí o fundo tem fala
  de verdade e tirar a cama de tom de sala (a montagem faz a do fundo da voz, ruído sem sílaba) é o conserto da raiz."""
from __future__ import annotations

import copy
import re

from motor.etapas.qa import cobertura_sintonia as CS

MIN_SOBRA_S = 0.2          # sobra de plano menor que isto é absorvida pelo trecho trocado (não nasce plano de 2 quadros)
IDS_CONSERTAVEIS = ("cobertura_sintonia", "fala_cortada", "voz_externa", "tom_sala_sem_voz", "zona_segura", "true_peak", "logo_100",
                    "quadros_pretos", "estab_borda", "voz_natural")
# 15/12: só avisam; consertados junto quando algo reprovou. cor_medida não tem conserto no EDL: a pele é girada na montagem
# (planos.decidir_pele). estab_borda e voz_natural ficam SÓ em IDS_CONSERTAVEIS (agem quando a própria checagem barra, isto é,
# depois que o BLOQUEIO_LIGADO delas for ligado com >= 90% no gabarito). Fechamento da onda 3 (15/12): como aviso pegando carona
# no que outra checagem barrou, agiam quase sempre em alarme falso (borda 1 de 8, voz 6 de 13 nos casos reais): o zoom fixo de
# 1,10 tirava do vidstab o plano que tinha saído bom e fechava o selfie, e o tom de sala subia sem motivo. A montagem já faz o
# principal sozinha (planos.guarda_lk, a guarda do vidstab e mix.casar_cama).
AVISOS_CONSERTAVEIS = ("legenda_sobre_rosto", "legenda_contraste")
ESTAB_ZOOM_CONSERTO = 1.10  # 15/12: zoom fixo do plano reestabilizado (margem para a suavização mais forte; o contrato vai até 1,16)
ESTAB_ZOOM_PASSO = 0.04
ESTAB_ZOOM_MAX = 1.16
TETO_TOM_SALA_DB = -36.0    # 15/12: o tom de sala nunca sobe acima disso (o mesmo teto da cama em montagem/mix.py)
RESSINC_MAX_S = 2.0        # 15/12: deslocamento máximo do take da própria fala que a ressincronia aceita
Y_LEGENDA_MIN = 0.25       # 15/12: a legenda não sobe acima disto ao sair de cima do rosto
RE_LOGO_PNG_MARCA = re.compile(r"^(?:/@abs)?/?(?:[^\s]*/)?marcas/([a-z0-9][a-z0-9-]{0,39})/logo\.png$")
Y_LEGENDA_MAX = 0.66       # a zona segura (QA) barra texto abaixo de ~0,70 da altura com legenda de 2 linhas (V38, 29/11)
# 15/12 (revisão): meia altura do bloco de legenda, em fração da altura (cinética: chave de 330 px + 2 linhas de 72 px;
# cinema: chave de 163 px + 2 linhas de 42 px), e a folga entre o bloco e o rosto
MEIA_BLOCO = {"legenda_cinetica": 0.12, "legenda_cinema": 0.07}
MARGEM_ROSTO = 0.02
# 16/12 (onda 7): memória de tentativa. A estratégia de cada alvo, em ordem; a seguinte entra quando o mesmo alvo volta a barrar.
ESCALADA: dict[str, tuple[str, ...]] = {
    # 16/12 (fecho): o 3o passo da fala cortada é o diretor trocar o trecho (anotado só quando o diretor roda: herdar_memoria)
    "fala_cortada": ("pausa", "recuo_limpo", "trocar_trecho_diretor"),
    "voz_externa": ("diretor", "mutar_apoio"),
    "tom_sala_sem_voz": ("trocar_trecho", "sem_tom_sala"),
}
MEMORIA = "memoria_conserto"           # edl.origem[MEMORIA] = {"alvos", "tentou", "repetidos", "esgotados"}
RECUO_LIMPO_MAX_S = 8.0                # recuo_limpo: até 8 s para trás (a peça fica com pelo menos 1 s) ...
AVANCO_LIMPO_MAX_S = 2.5               # ... ou até 2,5 s para a frente, sem entrar na peça seguinte da mesma fonte


def _src(x: dict, t: float) -> float:
    return CS._src(x, t)


def _modelo(planos: list[dict], fonte: str, t: float, excluir: str) -> dict | None:
    """Plano da mesma câmera (de preferência o mais perto no tempo) para herdar enquadre, cor e tratamento."""
    cand = [p for p in planos if p["id"] != excluir and CS._base(p["fonte"]) == CS._base(fonte) and not p.get("janela") and not p.get("rampa")]
    return min(cand, key=lambda p: abs((float(p["t0"]) + float(p["t1"])) / 2 - t)) if cand else None


def ressincronizar_cobertura(edl: dict, reprovados: list[str]) -> tuple[list[str], list[str]]:
    """15/12: o take da própria fala deslocado volta para a sincronia, no lugar: o plano reprovado que cruza UMA peça de voz da
    mesma câmera e mostra o mesmo trecho de fonte dela (`CS.mesmo_trecho`), a menos de RESSINC_MAX_S, ganha o `s0` que põe a boca
    na voz. Nada sai do filme. Devolve (notas, ids que não têm esse conserto)."""
    vozes = edl.get("voz") or []
    notas, sem = [], []
    for p in edl.get("planos") or []:
        if p["id"] not in set(reprovados or []):
            continue
        cruz = [x for x in CS.cruzamentos([p], vozes) if not x["sincronizado"]]
        vs = {x["voz"] for x in cruz}
        v = next((q for q in vozes if q["id"] in vs), None) if len(vs) == 1 else None
        if v is None or p.get("janela") or not any(CS.mesmo_trecho(p, v, x["a"], x["b"]) for x in cruz):
            sem.append(p["id"])
            continue
        novo_s0 = _src(v, float(p["t0"]))
        desloc = novo_s0 - float(p["s0"])
        if abs(desloc) > RESSINC_MAX_S or novo_s0 < 0:
            sem.append(p["id"])
            continue
        vel_v = float(v.get("vel", 1.0) or 1.0)
        # 15/12 (revisão da onda 3): o take que atravessa um corte seco na voz (duas peças da mesma fonte, trechos diferentes)
        # não pode trocar uma sincronia por outra. Ressincronizar com a 2a peça tirava a 1a de sincronia, a volta seguinte
        # desfazia, e o laço ia até o teto de consertos (uma montagem inteira por volta). Só ressincroniza se nenhum cruzamento
        # que estava sincronizado sai de sincronia; senão vai para o diretor com o motivo.
        ja_ok = {x["voz"] for x in CS.cruzamentos([p], vozes) if x["sincronizado"]}
        teste = dict(p, s0=round(novo_s0, 4), vel=vel_v)
        perde = sorted({x["voz"] for x in CS.cruzamentos([teste], vozes) if x["voz"] in ja_ok and not x["sincronizado"]})
        if perde:
            sem.append(p["id"])
            DIAGNOSTICO["cobertura_sintonia"] = (f"{p['id']} atravessa um corte na voz: sincronizar com {v['id']} tiraria "
                                                 f"{', '.join(perde)} de sincronia (precisa partir o plano na emenda)")
            continue
        mudou_vel = abs(float(p.get("vel", 1.0) or 1.0) - vel_v) > 1e-6
        p["s0"], p["vel"] = round(novo_s0, 4), vel_v              # a imagem anda na velocidade da voz (Super Kal v1: 1,0 x 1,12)
        notas.append((f"{p['id']}: o take da fala {v['id']} volta para a sincronia ({desloc:+.2f} s na fonte"
                      + (f", velocidade {vel_v:.2f} como a voz" if mudou_vel else "") + "); o plano fica").replace(".", ","))
    return notas, sem


def consertar_cobertura(edl: dict, reprovados: list[str]) -> list[str]:
    """Troca, NO LUGAR, o trecho de cada plano reprovado que cobre fala que não é dele pelo plano de quem fala. Devolve as notas.
    15/12: `consertar` não chama mais (o conserto não troca o apoio pelo plano de quem fala para fugir da checagem); fica para
    quem conserta à mão pedir de propósito."""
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


# ------------------------------------------------------------------ 16/12 (onda 7): memória de tentativa e a mesma régua
def _base_plano(pid) -> str:
    pid = str(pid or "")
    return pid.split("p")[0] if "p" in pid[1:] else pid


def alvo_fala(x: dict) -> str:
    """16/12 (onda 7, fecho): o alvo de um problema de fala cortada é o TRECHO da fonte (fonte, segundo inteiro da ponta, ponta),
    não o id da peça: o diretor pago renumera as peças a cada direção (Super Kal: «muito» de C03 44 s foi B6.0.0 na V9 e outro
    id na V4 e na V7) e a memória por id esquecia o trecho a cada volta do diretor. Sem fonte ou tempo, o id (o de antes)."""
    s = x.get("s")
    s = s[0] if isinstance(s, (list, tuple)) and s else s
    try:
        return f"fala_cortada:{x['fonte']}@{int(float(s))}:{x.get('onde')}" if x.get("fonte") and s is not None else \
            f"fala_cortada:{x.get('id')}:{x.get('onde')}"
    except (TypeError, ValueError):
        return f"fala_cortada:{x.get('id')}:{x.get('onde')}"


def alvos_da_checagem(cid: str, item: dict) -> list[str]:
    """Os alvos de um bloqueio, pelo `valor` que a própria checagem grava: trecho e ponta da fala cortada (`alvo_fala`), plano de
    apoio da voz de fora, o tom de sala. Outras checagens: o próprio id."""
    v = item.get("valor") if isinstance(item.get("valor"), dict) else {}
    if cid == "fala_cortada":
        return [alvo_fala(x) for x in v.get("problemas") or [] if isinstance(x, dict)]
    if cid == "voz_externa":
        return sorted({f"voz_externa:{_base_plano(a.get('id'))}" for a in v.get("achados") or []
                       if isinstance(a, dict) and a.get("tipo") == "som_direto"})
    return [cid]


def _tentou(mem: dict) -> dict[str, list[str]]:
    return {str(k): [str(x) for x in v] for k, v in ((mem or {}).get("tentou") or {}).items() if isinstance(v, list)}


def restam(cid: str, tentou: list[str] | None) -> list[str]:
    """As estratégias da ESCALADA de `cid` que este alvo ainda não tentou, em ordem (16/12, fecho: conta por conjunto, não por
    quantidade: a mesma estratégia anotada duas vezes, pelo conserto e pela herança do diretor, não pula a seguinte)."""
    feitas = set(tentou or [])
    return [e for e in ESCALADA.get(cid, ()) if e not in feitas]


def memoria_de(edl: dict, barram: dict) -> dict:
    """A estratégia de cada alvo que barra, pela memória da linhagem (`origem.memoria_conserto`): a 1a da ESCALADA que o alvo ainda
    não tentou. `repetidos`: alvos que a volta ANTERIOR mirou e voltaram a barrar (falha do conserto); `esgotados`: alvos sem
    estratégia nova (o dono decide). -> {"estrategia": {alvo: str|None}, "repetidos", "esgotados", "tentou"}."""
    mem = ((edl.get("origem") or {}).get(MEMORIA)) if isinstance((edl.get("origem") or {}).get(MEMORIA), dict) else {}
    tentou = _tentou(mem)
    antes = set(mem.get("alvos") or [])
    est, rep, esg = {}, [], []
    for cid, item in barram.items():
        if cid not in ESCALADA:
            continue
        for a in alvos_da_checagem(cid, item):
            if a in antes:
                rep.append(a)
            r = restam(cid, tentou.get(a))
            est[a] = r[0] if r else None
            if est[a] is None:
                esg.append(a)
    return {"estrategia": est, "repetidos": sorted(set(rep)), "esgotados": sorted(set(esg)), "tentou": tentou}


def gravar_memoria(novo: dict, mem: dict, usados: dict) -> None:
    """Grava na origem do EDL novo o que esta volta tentou em cada alvo (a próxima volta escala a partir daqui)."""
    tentou = {k: list(v) for k, v in (mem.get("tentou") or {}).items()}
    for a, e in usados.items():
        for x in (e if isinstance(e, list) else [e]):
            if x not in tentou.setdefault(a, []):
                tentou[a].append(x)
    novo.setdefault("origem", {})[MEMORIA] = {"alvos": sorted(usados), "tentou": tentou, "repetidos": list(mem.get("repetidos") or []),
                                             "esgotados": list(mem.get("esgotados") or [])}


# 16/12 (onda 7, fecho; revisão: "a memória só sobrevive em cadeia de conserto_local"): o que o DIRETOR pago tenta conta na
# memória. A direção nova de uma correção (corrigir_qa) herda a memória da versão anterior e anota, em cada alvo que barrava, o
# passo do diretor: "trocar_trecho_diretor" na fala cortada (o 3o passo, depois da pausa e do recuo limpo), "diretor" na voz de
# fora (a regra de 15/12), "trocar_trecho" no tom de sala. Se o diretor devolver o MESMO trecho (Super Kal: C03 44 s na V1, V4,
# V7 e V8), o alvo fica sem estratégia e o pipeline para e pergunta ao dono numa frase, em vez de pagar outra direção.
PASSO_DO_DIRETOR = {"fala_cortada": "trocar_trecho_diretor", "voz_externa": "diretor", "tom_sala_sem_voz": "trocar_trecho"}


def herdar_memoria(novo: dict, edl_ant: dict | None, qa: dict | None) -> dict:
    """Leva `origem.memoria_conserto` do EDL anterior para o EDL que o diretor acabou de fazer e anota o passo do diretor nos alvos
    que barravam no relatório `qa` (o da tentativa anterior). Mexe em `novo`; devolve a memória gravada."""
    mem_ant = ((edl_ant or {}).get("origem") or {}).get(MEMORIA)
    tentou = _tentou(mem_ant if isinstance(mem_ant, dict) else {})
    alvos = []
    for cid, item in checagens_que_barram(qa or {}).items():
        passo = PASSO_DO_DIRETOR.get(cid)
        if not passo:
            continue
        for a in alvos_da_checagem(cid, item):
            alvos.append(a)
            if passo not in tentou.setdefault(a, []):
                tentou[a].append(passo)
    if not tentou:
        return {}
    esg = sorted(a for a in tentou if not restam(a.split(":")[0], tentou[a]))
    mem = {"alvos": sorted(set(alvos)), "tentou": tentou, "repetidos": [], "esgotados": esg, "herdada_do_diretor": True}
    novo.setdefault("origem", {})[MEMORIA] = mem
    return mem


def envelopes_da_conferencia(edl: dict, fontes, cfg=None) -> tuple[dict, dict]:
    """O envelope com que a CONFERÊNCIA julga a fala cortada (`qa.fala_cortada.envelope_fonte`: `audio_fala.envelope` do arquivo
    inteiro a 16 kHz, com a marca da onda 6) mais o envelope cheio de 10 ms da régua 2, por `audio_vales.envelope` (o mesmo do
    resolvedor). As chaves da régua 1 são as de `cortes.envelopes`: o resto do conserto continua igual."""
    from motor import audio_fala as AF
    from motor.etapas import audio_vales as AV
    from motor.etapas.montagem.comum import ler_audio
    vad = AF.contrato_onda6(edl)
    envs, offs = {}, {}
    for fid in sorted({v["fonte"] for v in edl.get("voz") or []}):
        envs[fid] = AV.envelope(ler_audio(fontes.audio(fid), sr=AV.SR, cfg=cfg), AV.SR, vad=vad)
        offs[fid] = float(fontes.offset(fid))
    return envs, offs


def _vizinhas(edl: dict, v: dict, off: float) -> tuple[float | None, float | None]:
    """(fim da peça anterior, começo da peça seguinte) da MESMA fonte, em tempo do arquivo (o corte não entra nelas)."""
    outras = [o for o in edl.get("voz") or [] if o is not v and o.get("fonte") == v["fonte"]]
    antes = [float(o["s1"]) - off for o in outras if float(o["s1"]) - off < float(v["s0"]) - off - 0.05]
    depois = [float(o["s0"]) - off for o in outras if float(o["s0"]) - off > float(v["s1"]) - off + 0.05]
    return (max(antes) if antes else None), (min(depois) if depois else None)


def validar_pela_conferencia(edl: dict, forcar: dict, envs: dict, offs: dict, pals: dict) -> tuple[dict, list[str]]:
    """Cada ponto que o conserto escolheu passa pelas funções da conferência (réguas 1, 2 e 3 do fim, régua 1 do começo, palavra
    da fonte). O que não passa tenta o ponto que o resolvedor acharia pela mesma régua (`audio_vales.ajustar_fim|inicio`); nem
    assim, sai do conserto (a conferência reprovaria de novo). -> (forcar aceito, motivos dos que saíram)."""
    from motor.etapas import audio_vales as AV
    vz = {v["id"]: v for v in edl.get("voz") or []}
    ok, fora = {}, []
    for vid, lados in forcar.items():
        v = vz.get(vid)
        if v is None or v["fonte"] not in envs:
            continue
        env, off, pal = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0)), (pals or {}).get(v["fonte"]) or []
        ant, prox = _vizinhas(edl, v, off)
        for lado, s in lados.items():
            x = float(s) - off
            if lado == "s1":
                if AV.fim_passa(env, x, pal, off)[0]:
                    ok.setdefault(vid, {})["s1"] = s
                    continue
                aj = AV.ajustar_fim(env, x, piso=float(v["s0"]) - off + 0.3, pal=pal, off=off, teto=(prox - 0.05) if prox else None)
                if aj["como"] != "colada" and AV.fim_passa(env, aj["s"], pal, off)[0]:
                    ok.setdefault(vid, {})["s1"] = round(aj["s"] + off, 3)
                else:
                    fora.append(f"{vid} fim em {float(s):.2f} s: a conferência reprovaria ({AV.fim_passa(env, x, pal, off)[1]})")
            else:
                dentro = any(float(w[0]) + 0.04 < x + off < float(w[1]) - 0.05 for w in pal if len(w) > 1)
                if AV.inicio_passa(env, x)[0] and not dentro:
                    ok.setdefault(vid, {})["s0"] = s
                    continue
                aj = AV.ajustar_inicio(env, x, teto=float(v["s1"]) - off - 0.3, piso=(ant + 0.05) if ant is not None else None, pal=pal, off=off)
                if aj["como"] != "colada" and AV.inicio_passa(env, aj["s"])[0]:
                    ok.setdefault(vid, {})["s0"] = round(aj["s"] + off, 3)
                else:
                    fora.append(f"{vid} começo em {float(s):.2f} s: a conferência reprovaria ({AV.inicio_passa(env, x)[1]})")
    return ok, fora


def fim_limpo(env: dict, s1: float, s0: float, pal: list, off: float, teto: float | None) -> float | None:
    """Estratégia "recuo_limpo" do fim (tempos do ARQUIVO): o ponto mais perto do corte que passa em TODAS as réguas da conferência,
    inclusive sem voz ativa no corte (`audio_vales.medir_corte`.ativo falso), o que dispensa a régua 4 (a última palavra ouvida
    no mix, que depende do Whisper debaixo da música). Primeiro para trás, no fim de uma palavra (até RECUO_LIMPO_MAX_S; a peça
    fica com pelo menos 1 s), depois para a frente (até AVANCO_LIMPO_MAX_S, sem entrar na peça seguinte). Nenhum: None."""
    from motor.etapas import audio_vales as AV
    dur = len(env["db"]) * AV.PASSO

    def passa(c: float) -> bool:
        if c <= s0 + 1.0 or c >= dur - AV.PASSO or (teto is not None and c > teto - 0.05):
            return False
        return AV.fim_passa(env, c, pal, off)[0] and not AV.medir_corte(env, c)["ativo"]
    fins = sorted({round(float(w[1]) - off, 2) for w in pal or [] if len(w) > 1})
    atras = [x for x in reversed(fins) if max(s0 + 1.0, s1 - RECUO_LIMPO_MAX_S) <= x < s1 - 0.02]
    frente = [x for x in fins if s1 < x <= s1 + AVANCO_LIMPO_MAX_S]
    for x in atras + frente:
        for d in (0.0, 0.03, 0.06, 0.1, 0.15):
            if passa(round(x + d, 2)):
                return round(x + d, 2)
    # sem palavra transcrita que sirva: varre de 10 em 10 ms (para trás, depois para a frente)
    for k in range(2, int(RECUO_LIMPO_MAX_S / AV.PASSO)):
        if passa(round(s1 - k * AV.PASSO, 2)):
            return round(s1 - k * AV.PASSO, 2)
    for k in range(1, int(AVANCO_LIMPO_MAX_S / AV.PASSO)):
        if passa(round(s1 + k * AV.PASSO, 2)):
            return round(s1 + k * AV.PASSO, 2)
    return None


def recuar_limpo(edl: dict, problemas: list[dict], envs: dict, offs: dict, pals: dict) -> tuple[dict, list[str]]:
    """Estratégia "recuo_limpo" (o mesmo alvo voltou depois da "pausa"): fim por `fim_limpo`; começo pela varredura longa da
    régua 1 do começo (`_varrer_inicio`, até 8 s para trás) validada pela conferência. -> (forcar, alvos sem ponto limpo)."""
    from motor.etapas import audio_vales as AV
    vz = {v["id"]: v for v in edl.get("voz") or []}
    out, sem = {}, []
    for pr in problemas:
        v = vz.get(pr.get("id"))
        if v is None or v["fonte"] not in envs:
            continue
        env, off = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0))
        pal = (pals or {}).get(v["fonte"]) or []
        ant, prox = _vizinhas(edl, v, off)
        if pr.get("onde") == "fim":
            c = fim_limpo(env, float(v["s1"]) - off, float(v["s0"]) - off, pal, off, prox)
            if c is not None:
                out.setdefault(v["id"], {})["s1"] = round(c + off, 3)
            else:
                sem.append(f"fala_cortada:{v['id']}:fim")
        elif pr.get("onde") == "inicio":
            pal_arq = [(float(w[0]) - off, float(w[1]) - off) for w in pal if len(w) > 1]
            c = _varrer_inicio(env, float(v["s0"]) - off, pal_arq, (ant + 0.05) if ant is not None else None, float(v["s1"]) - off)
            if c is not None and AV.inicio_passa(env, c)[0]:
                out.setdefault(v["id"], {})["s0"] = round(c + off, 3)
            else:
                sem.append(f"fala_cortada:{v['id']}:inicio")
    return out, sem


DIAGNOSTICO: dict = {}     # por que a fala cortada não teve conserto local (vai na mensagem do editor)


def consertar_logo(edl: dict, vetor=None, apagar: bool = False) -> list[str]:
    """09/12 (teste no ar): versão dirigida antes da logo em vetor guarda `marcas/<cliente>/logo.png` no fecho e a conferência
    reprova ("não é vetor"). Não é caso de diretor: a chave troca para o SVG da mesma marca (`vetor(slug)` vetoriza na hora, uma
    vez). 15/12: sem vetor possível, a logo do cliente FICA (o conserto não apaga camada; `consertar` devolve logo_100 como
    restante). `apagar=True` é o comportamento antigo (a logo sai), só para quem pedir de propósito."""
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
                elif eh_marca and apagar:
                    pr.pop(k, None)
    qa = edl.get("qa") if isinstance(edl.get("qa"), dict) else None
    if qa and qa.get("logos"):
        logos = []
        for q in qa["logos"]:
            nova, eh_marca = troca((q or {}).get("chave"))
            if not eh_marca or (not nova and not apagar):
                logos.append(q)
            elif nova:
                logos.append({**q, "chave": nova})
        qa["logos"] = logos
    return [f"logo de {s}: o fecho passa a usar o vetor" if ch else f"logo de {s} saiu do fecho (só existe em PNG e não deu para vetorizar)"
            for s, ch in sorted(chaves.items()) if ch or apagar]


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
    mem = memoria_de(edl, barram)          # 16/12 (onda 7): o que cada alvo já tentou na linhagem e a estratégia desta volta
    usados: dict[str, list[str] | str] = {}
    if mem["repetidos"]:
        DIAGNOSTICO["memoria"] = (f"voltaram depois do conserto anterior (falha do conserto, troca de estratégia): {', '.join(mem['repetidos'][:8])}"
                                  + (f"; sem estratégia nova: {', '.join(mem['esgotados'][:8])}" if mem["esgotados"] else ""))
    cs = barram.get("cobertura_sintonia")
    if cs:
        # 15/12: o apoio fica; só o take da própria fala deslocado é ressincronizado (ver o topo)
        notas, sem = ressincronizar_cobertura(novo, ((cs.get("valor") or {}).get("reprovados")) or [])
        feitos += notas
        if sem or not notas:
            restantes.append("cobertura_sintonia")
            msg = (f"apoio com quem fala fora de sincronia em {', '.join(sem)}: o conserto não troca o apoio "
                   "pelo plano de quem fala; o diretor escolhe outro apoio ou anota") if sem else "nada a ressincronizar"
            # 15/12 (revisão): o motivo do corte na voz (ressincronizar_cobertura) fica junto
            DIAGNOSTICO["cobertura_sintonia"] = "; ".join(x for x in (DIAGNOSTICO.get("cobertura_sintonia"), msg) if x)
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
        # 15/12: o som do lugar não é silenciado para passar (conversa de fundo vai para o diretor). Só sai o som direto que
        # passa do fim da gravação: ali não há som nenhum para tirar.
        # 16/12 (onda 7): a conversa que VOLTOU no mesmo apoio depois de a direção ter tido a chance de trocar o trecho (memória:
        # estratégia "mutar_apoio") faz o apoio entrar mudo. Na 1a vez continua a regra de 15/12 (o diretor escolhe outro trecho).
        mutar = {b for b in {_base_plano(x) for x in diretos} if mem["estrategia"].get(f"voz_externa:{b}") == "mutar_apoio"}
        for b in {_base_plano(x) for x in diretos}:
            e = mem["estrategia"].get(f"voz_externa:{b}")
            if e:
                usados[f"voz_externa:{b}"] = e
        curtos, mudos = [], []
        for p in novo.get("planos") or []:
            base = _base_plano(p["id"])
            if p.get("som_direto_db") is None:
                continue
            if base in mutar:
                p["som_direto_db"] = None
                mudos.append(p["id"])
            elif (p["id"] in alem or base in alem) and not (p["id"] in diretos or base in diretos):
                p["som_direto_db"] = None
                curtos.append(p["id"])
        if curtos:
            feitos.append(f"som direto retirado em {', '.join(curtos)} (a gravação acaba antes do fim do plano)")
        if mudos:
            feitos.append(f"apoio {', '.join(mudos)} entra mudo: a conversa de fundo voltou no mesmo apoio depois da troca de trecho")
        resto_diretos = {x for x in diretos if _base_plano(x) not in mutar}
        if resto_diretos:
            DIAGNOSTICO["voz_externa"] = (f"conversa de fundo no som direto de {', '.join(sorted(resto_diretos))}: o conserto não silencia o som "
                                          "do lugar na 1a vez; o diretor escolhe outro trecho (se voltar, o apoio entra mudo)")
        if resto_diretos or outros or nv_outros or not (curtos or mudos):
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
            if ruins:
                DIAGNOSTICO["logo_100"] = "logo sem vetor possível: o conserto não tira a logo do fecho; o diretor (ou o cadastro da marca) resolve"
    ts_ = barram.get("tom_sala_sem_voz")
    if ts_:
        est = mem["estrategia"].get("tom_sala_sem_voz", "trocar_trecho")
        nts = _novo_tom_sala(novo, fontes) if fontes is not None and est == "trocar_trecho" else None
        if est == "trocar_trecho" and not nts and fontes is not None:
            est = "sem_tom_sala"                 # nenhum trecho sem fala para trocar: a estratégia seguinte já nesta volta
        if est == "sem_tom_sala" and novo.get("tom_sala"):
            # 16/12 (onda 7): trocar o trecho não tirou o bloqueio (Super Kal v8 -> v9: C01 57,03 s -> 63,61 s e a modulação
            # ficou em 6,88 -> 6,84 dB): a cama de tom de sala sai e fica o ruído do lugar (a montagem faz a cama do fundo da voz)
            novo["tom_sala"] = None
            usados["tom_sala_sem_voz"] = est
            feitos.append("tom de sala retirado: a troca de trecho não tirou a modulação do fundo (fica o ruído do próprio lugar)")
        elif nts:
            novo["tom_sala"] = nts
            usados["tom_sala_sem_voz"] = est
            feitos.append(f"tom de sala trocado para {nts['fonte']} {nts['s0']:.2f}-{nts['s1']:.2f} s (o anterior tinha fala por cima)")
        else:
            restantes.append("tom_sala_sem_voz")
    fc = barram.get("fala_cortada")
    if fc:
        forcar = {}
        if fontes is not None:
            try:
                from motor.etapas.montagem import cortes as C
                # 16/12 (onda 7): o envelope com que a CONFERÊNCIA julga (régua 1 + o cheio da régua 2), não só o da régua 1
                envs, offs = envelopes_da_conferencia(novo, fontes, cfg)
                pals = {fid: C.palavras(fontes, fid) for fid in envs}
                probs = ((fc.get("valor") or {}).get("problemas")) or []
                # cada alvo começa na estratégia da memória; a que não acha ponto AQUI (pela régua da conferência) cede à seguinte
                # na mesma volta. A troca por memória é para o que só o portão ou a conferência sabem (o mix, a música).
                fora, sem_ponto, cobertos, ao_diretor = [], [], set(), []
                for x in (x for x in probs if isinstance(x, dict)):
                    a = alvo_fala(x)
                    lado = "s1" if x.get("onde") == "fim" else "s0"
                    for est in restam("fala_cortada", mem["tentou"].get(a)):
                        if est == "trocar_trecho_diretor":
                            # 16/12 (fecho): nem a pausa nem o recuo limpo acham ponto que passe: o diretor troca o trecho (a
                            # herança da memória anota quando ele rodar). Não é "sem saída" ainda.
                            ao_diretor.append(a)
                            break
                        usados.setdefault(a, []).append(est)
                        if est == "pausa":
                            f, motivos = validar_pela_conferencia(novo, forcar_cortes(novo, [x], envs, offs, pals), envs, offs, pals)
                            fora += motivos
                        else:
                            f, sem = recuar_limpo(novo, [x], envs, offs, pals)
                        if lado in (f.get(x.get("id")) or {}):
                            forcar.setdefault(x["id"], {})[lado] = f[x["id"]][lado]
                            cobertos.add(a)
                            break
                    else:
                        sem_ponto.append(a)
                        if a not in mem["esgotados"]:
                            mem["esgotados"] = sorted(set(mem["esgotados"]) | {a})
                if fora or sem_ponto or ao_diretor:
                    DIAGNOSTICO["fala_cortada_regua"] = "; ".join(
                        fora[:6] + [f"{a}: sem ponto que passe em todas as réguas da conferência (nem na pausa, nem recuando): o diretor "
                                    "troca o trecho" for a in ao_diretor[:6]]
                        + [f"{a}: sem estratégia nova (o diretor já trocou e o trecho voltou)" for a in sem_ponto[:6]])
                if sem_ponto or ao_diretor:
                    restantes.append("fala_cortada")     # o que ficou sem ponto continua barrando (antes o conserto parcial calava)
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
                feitos += [f"{i}: " + " e ".join(("fim" if k == "s1" else "começo") + f" em {float(x):.2f} s" for k, x in sorted(forcar[i].items(),
                           key=lambda kv: kv[0] != "s0")).replace(".", ",") + " (pausa que passa na régua da conferência)" for i in sorted(forcar)]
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
    qp = barram.get("quadros_pretos")
    if qp:
        notas, falta = cobrir_buracos(novo)
        feitos += notas
        if falta or not notas:
            restantes.append("quadros_pretos")
            DIAGNOSTICO["quadros_pretos"] = (f"buraco sem plano que o plano vizinho não cobre: {falta}" if falta
                                             else "preto com plano por cima (cena escura ou render): vai para o diretor")
    # 15/12: avisos das regras do dono com conserto, no mesmo passo (só quando alguma checagem reprovou e o conserto roda).
    # 15/12 (revisão): e só quando algo que BARRA foi consertado. Sem isso, um aviso bastava para virar versão nova com a mesma
    # reprovação (gastava uma volta e um número de versão, e mexia no corte escrito à mão sem motivo que barre)
    avisos = {c["id"]: c for c in (qa or {}).get("checagens") or [] if not c.get("ok") and c.get("id") in AVISOS_CONSERTAVEIS}
    if not feitos and avisos:
        DIAGNOSTICO["avisos"] = "avisos de legenda ficam para quando algo que barra for consertado: " + ", ".join(sorted(avisos))
        avisos = {}
    if "legenda_sobre_rosto" in avisos:
        notas, motivo = afastar_legenda_do_rosto(novo, avisos["legenda_sobre_rosto"].get("valor") or [])
        feitos += notas
        if motivo:
            DIAGNOSTICO["legenda_sobre_rosto"] = motivo
    if "legenda_contraste" in avisos:
        notas, motivo = ajustar_contraste(novo, avisos["legenda_contraste"].get("valor") or {})
        feitos += notas
        if motivo:
            DIAGNOSTICO["legenda_contraste"] = motivo
    # 15/12 (onda 3): as regras do dono de estabilização e voz natural, só quando a PRÓPRIA checagem barra (fechamento da onda:
    # como aviso de carona agiam em alarme falso; ver AVISOS_CONSERTAVEIS)
    for cid, fn in (("estab_borda", lambda c: reestabilizar(novo, c.get("valor") or {})),
                    ("voz_natural", lambda c: casar_tom_sala(novo, c.get("valor") or {}, fontes))):
        ch = barram.get(cid)
        if not ch:
            continue
        notas, motivo = fn(ch)
        feitos += notas
        if motivo:
            DIAGNOSTICO[cid] = motivo
        if cid in barram and not notas:
            restantes.append(cid)
    # 09/12: o texto sai de cima do rosto por medida, a cada montagem (montagem/rostos.py); descer a legenda às cegas aqui brigava com
    # ele. 15/12: o que sobra DEPOIS da montagem (medido no filme pronto) vira y_trechos do plano, que rostos.py mantém
    if usados or mem["tentou"]:
        gravar_memoria(novo, mem, usados)        # 16/12 (onda 7): a próxima volta escala a partir daqui
    return novo, feitos, sorted(set(restantes))


# ------------------------------------------------------------------ 15/12: consertos que não apagam
def cobrir_buracos(edl: dict) -> tuple[list[str], list]:
    """Buraco sem plano no EDL (preto na tela) coberto pelo plano vizinho, NO LUGAR: o 1o buraco (antes do 1o plano) puxa o
    começo do plano seguinte para trás (s0 recua junto, o take continua o mesmo); buraco no meio estica o plano anterior para a
    frente. Plano sincronizado com a voz continua sincronizado (o relógio da fonte anda junto). -> (notas, buracos que sobraram)."""
    from motor.etapas.qa.quadros_pretos import buracos_sem_plano
    notas, falta = [], []
    planos = sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))
    for a, b in buracos_sem_plano(edl):
        depois = next((p for p in planos if abs(float(p["t0"]) - b) < 1e-3 and not p.get("janela")), None)
        antes = next((p for p in reversed(planos) if abs(float(p["t1"]) - a) < 1e-3 and not p.get("janela")), None)
        if depois is not None and (antes is None or a < 1e-3):
            vel = float(depois.get("vel", 1.0) or 1.0)
            recua = (float(depois["t0"]) - a) * vel
            if float(depois["s0"]) - recua < -1e-6 or depois.get("rampa"):
                falta.append([a, b])
                continue
            depois["s0"] = round(float(depois["s0"]) - recua, 4)
            depois["t0"] = round(a, 4)
            notas.append(f"{depois['id']}: começa em {a:.2f} s em vez de {b:.2f} s (cobre o preto sem plano)".replace(".", ","))
        elif antes is not None and not antes.get("rampa"):
            antes["t1"] = round(b, 4)
            notas.append(f"{antes['id']}: vai até {b:.2f} s (cobre o preto sem plano em {a:.2f}-{b:.2f} s)".replace(".", ","))
        else:
            falta.append([a, b])
    return notas, falta


def afastar_legenda_do_rosto(edl: dict, achados: list) -> tuple[list[str], str | None]:
    """A legenda que ainda cruza o rosto no filme pronto (legenda_sobre_rosto, com a caixa do rosto) muda de altura SÓ no plano
    do cruzamento (`legendas.y_trechos` [t0, t1, y], do plano inteiro: a legenda não pula a cada palavra): vai para baixo do
    queixo se cabe na zona segura, senão para cima da testa. Nada sai. -> (notas, motivo de não ter feito)."""
    leg = edl.get("legendas") or {}
    if leg.get("modelo") not in ("legenda_cinetica", "legenda_cinema"):
        return [], f"a altura por trecho só existe na legenda cinética e na cinema (esta é {leg.get('modelo') or 'legenda'})"
    com_caixa = [a for a in achados if isinstance(a, dict) and isinstance(a.get("rosto"), (list, tuple)) and len(a["rosto"]) == 2]
    if not com_caixa:
        return [], "o achado não trouxe a caixa do rosto"
    planos = sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))
    trechos = [list(x) for x in leg.get("y_trechos") or []]
    y_base = float(leg.get("y", 0.62 if leg.get("modelo") != "legenda_cinema" else 0.72))
    notas, feitos_planos, sem = [], set(), []
    for a in sorted(com_caixa, key=lambda a: a["t"]):
        t = float(a["t"])
        p = next((q for q in planos if float(q["t0"]) <= t < float(q["t1"])), None)
        if p is None or p["id"] in feitos_planos:
            continue
        topo, base = float(a["rosto"][0]), float(a["rosto"][1])
        y_ant = next((float(x[2]) for x in trechos if float(x[0]) <= t < float(x[1])), y_base)
        # 15/12 (revisão): `y` é o CENTRO do bloco (legenda_cinetica.js), e a palavra-chave de 330 px ocupa ~0,17 da altura.
        # A conta usa a meia altura do bloco (topo do bloco abaixo do queixo, base do bloco acima da testa) e nunca move a
        # legenda NA DIREÇÃO do rosto: antes, y 0,62 com rosto até 0,50 ia para 0,60 (subia e continuava no queixo).
        meia = MEIA_BLOCO.get(leg.get("modelo"), 0.12)
        y_baixo, y_cima = round(base + MARGEM_ROSTO + meia, 3), round(topo - MARGEM_ROSTO - meia, 3)
        if y_ant >= y_baixo or y_ant <= y_cima:
            sem.append(p["id"])          # pela conta do bloco já está fora do rosto: não mexe às cegas
            continue
        if y_baixo <= Y_LEGENDA_MAX:
            y = y_baixo                  # desce (y_baixo > y_ant)
        elif y_cima >= Y_LEGENDA_MIN:
            y = y_cima                   # sobe (y_cima < y_ant)
        else:
            sem.append(p["id"])
            continue
        t0, t1 = round(float(p["t0"]), 3), round(float(p["t1"]), 3)
        trechos = [x for x in trechos if not (float(x[0]) < t1 and float(x[1]) > t0)] + [[t0, t1, y]]
        feitos_planos.add(p["id"])
        notas.append(f"legenda sai de cima do rosto no plano {p['id']} ({t0:.2f}-{t1:.2f} s): altura {y_ant:.2f} -> {y:.2f}".replace(".", ","))
    if notas:
        leg["y_trechos"] = sorted(trechos)
        edl["legendas"] = leg
    return notas, (f"sem altura livre (rosto grande ou já fora pela conta do bloco) no plano {', '.join(sem)}" if sem else None)


VERMELHO_CHAVE, AMBAR_CHAVE = (229, 35, 27), (245, 184, 77)     # as cores da palavra-chave do kit (RGB)


def _schema_legenda_aceita(campo: str) -> bool:
    """O contrato do EDL (packages/schemas/edl.schema.json) aceita `legendas.<campo>`? (legendas tem additionalProperties false)"""
    import json

    from motor import config
    try:
        sc = json.loads((config.SCHEMAS / "edl.schema.json").read_text(encoding="utf-8"))
        return campo in (((sc.get("properties") or {}).get("legendas") or {}).get("properties") or {})
    except Exception:  # noqa: BLE001
        return False


def ajustar_contraste(edl: dict, valor: dict) -> tuple[list[str], str | None]:
    """Legenda com pouco contraste (legenda_contraste, com a cor da letra e do fundo de cada amostra baixa), sem apagar nada:
    1. a tinta que falha é a palavra-chave (vermelho ou âmbar) e a outra cor da chave lê melhor no MESMO fundo medido: troca
       `legendas.corChave` (só a cinética tem as duas cores);
    2. a letra que falha é a branca (ou a troca não resolve): contorno escuro (`legendas.contorno`), quando o contrato da
       legenda tiver o campo; sem ele, o motivo diz o que falta. -> (notas, motivo do que ficou)."""
    from motor.etapas.qa.legenda_contraste import MINIMO, razao
    leg = edl.get("legendas") or {}
    baixas = [b for b in (valor or {}).get("baixas") or [] if isinstance(b, dict) and b.get("letra") and b.get("fundo")]
    if not baixas:
        return [], "sem as amostras baixas no relatório"
    bgr = lambda rgb: list(rgb)[::-1]                                    # noqa: E731 - razao() recebe BGR
    eh = lambda letra, cor: max(abs(int(x) - int(y)) for x, y in zip(letra, cor)) <= 40   # noqa: E731
    chave = [b for b in baixas if eh(b["letra"], VERMELHO_CHAVE) or eh(b["letra"], AMBAR_CHAVE)]
    resto = [b for b in baixas if b not in chave]
    notas, motivos = [], []
    if chave and leg.get("modelo") == "legenda_cinetica":
        atual = "ambar" if leg.get("corChave") == "ambar" else "vermelho"
        outra = "vermelho" if atual == "ambar" else "ambar"
        cor = {"vermelho": VERMELHO_CHAVE, "ambar": AMBAR_CHAVE}
        med = lambda nome: sorted(razao(bgr(cor[nome]), bgr(b["fundo"])) for b in chave)[len(chave) // 2]   # noqa: E731
        if med(outra) > med(atual) + 0.2:
            leg["corChave"] = outra
            edl["legendas"] = leg
            notas.append(f"palavra-chave da legenda passa de {atual} para {outra}: contraste mediano {med(atual):.1f}:1 -> "
                         f"{med(outra):.1f}:1 nos fundos medidos".replace(".", ","))
            if med(outra) < MINIMO:
                resto += chave
        else:
            resto += chave
    elif chave:
        resto += chave
    if resto:
        if _schema_legenda_aceita("contorno"):
            leg["contorno"] = True
            edl["legendas"] = leg
            notas.append(f"legenda ganha contorno escuro ({len(resto)} amostra(s) abaixo de {str(MINIMO).replace('.0', '').replace('.', ',')}:1)")
        else:
            motivos.append(f"{len(resto)} amostra(s) pedem contorno ou caixa na legenda, e o contrato da legenda ainda não tem o campo "
                           "`contorno` (packages/schemas/edl.schema.json, montagem/overlay.py e os modelos de legenda do kit)")
    return notas, ("; ".join(motivos) or None)


# ------------------------------------------------------------------ 15/12: regras do dono (estabilização e voz natural)
def _cadeia_do_take(planos: list[dict], alvo: dict) -> list[dict]:
    """O plano e os vizinhos colados do MESMO take contínuo (mesma fonte, o tempo da fonte segue sem salto): o zoom fixo da
    estabilização precisa ser o mesmo neles, senão o quadro salta de escala no corte (02/12, `estab_zoom`)."""
    pl = sorted(planos, key=lambda p: float(p["t0"]))
    i = next(j for j, p in enumerate(pl) if p is alvo)

    def colado(a, b):
        fim_a = float(a["s0"]) + (float(a["t1"]) - float(a["t0"])) * float(a.get("vel", 1.0) or 1.0)
        return (a["fonte"] == b["fonte"] and abs(float(b["t0"]) - float(a["t1"])) < 0.05 and abs(float(b["s0"]) - fim_a) < 0.1
                and not a.get("rampa") and not b.get("rampa"))
    ini = fim = i
    while ini > 0 and colado(pl[ini - 1], pl[ini]):
        ini -= 1
    while fim + 1 < len(pl) and colado(pl[fim], pl[fim + 1]):
        fim += 1
    return pl[ini:fim + 1]


def reestabilizar(edl: dict, valor: dict) -> tuple[list[str], str | None]:
    """Plano que a conferência estab_borda acusou (borda que não é da fonte, ou ondulação acima do limiar) vai pela
    estabilização guardada: `estab: "sim"` e `estab_zoom` fixo (vai pelo LK, com a guarda de montagem/planos.guarda_lk: suavização
    mais forte se ainda ondula e só translação se o giro amostraria fora da imagem, nunca borda). Sem zoom fixo, ESTAB_ZOOM_CONSERTO;
    com zoom fixo, um passo a mais de margem (até ESTAB_ZOOM_MAX). O take contínuo inteiro leva o mesmo zoom. Nada sai do filme.
    -> (notas, motivo do que ficou)."""
    lim = valor.get("limiares") or {}
    onda, escala = float(lim.get("onda_px", 2.0)), float(lim.get("escala_px", 3.0))
    por_id = {p["id"]: p for p in edl.get("planos") or []}
    notas, sem, feitos = [], [], set()
    for it in valor.get("planos") or []:
        on = it.get("ondulacao") or {}
        borda = it.get("borda")
        ondula = float(on.get("tremor_px") or 0) > onda or float(on.get("escala_px") or 0) > escala
        if not borda and not ondula:
            continue
        p = por_id.get(it.get("plano"))
        if p is None or p["id"] in feitos:
            continue
        atual = p.get("estab_zoom")
        novo = ESTAB_ZOOM_CONSERTO if not atual else round(min(ESTAB_ZOOM_MAX, float(atual) + ESTAB_ZOOM_PASSO), 2)
        if atual and novo <= float(atual) + 1e-6:
            sem.append(p["id"])
            continue
        cadeia = _cadeia_do_take(list(por_id.values()), p)
        for q in cadeia:
            q["estab"], q["estab_zoom"] = "sim", novo
            feitos.add(q["id"])
        porque = ("borda " + "/".join(borda.get("lados") or [])) if borda else (
            f"ondulando {max(float(on.get('tremor_px') or 0), float(on.get('escala_px') or 0)):.1f} px")
        ids = ", ".join(q["id"] for q in cadeia)
        notas.append(f"{ids}: reestabilizado com recorte mínimo e guarda (zoom fixo {novo:.2f}; {porque})".replace(".", ","))
    motivo = (f"já no zoom máximo da estabilização ({ESTAB_ZOOM_MAX:.2f}) sem sair do aviso: {', '.join(sem)}" if sem else None)
    return notas, motivo


def _buscar_tom_sala(edl: dict, fontes, dur: float = 2.0) -> dict | None:
    """Trecho sem palavra nenhuma e fora das peças usadas (o mesmo critério de _novo_tom_sala), para a cama de tom de sala de um
    EDL que veio sem ela. Prefere a fonte da maior parte da fala."""
    if fontes is None or not edl.get("voz"):
        return None
    conta: dict = {}
    for v in edl["voz"]:
        conta[v["fonte"]] = conta.get(v["fonte"], 0.0) + float(v["t1"]) - float(v["t0"])
    principal = max(conta, key=conta.get)
    falso = {**edl, "tom_sala": {"fonte": principal, "s0": 0.0, "s1": dur, "db": -48}}
    achado = _novo_tom_sala(falso, fontes)
    return {**achado, "difuso": True} if achado else None


def casar_tom_sala(edl: dict, valor: dict, fontes=None) -> tuple[list[str], str | None]:
    """voz_natural acusou o fundo sumindo entre os trechos (buraco) ou mudando de nível (salto): a cama de tom de sala sobe a
    diferença medida (a conta é em dB relativos: vale em qualquer ganho do master), até TETO_TOM_SALA_DB. Sem tom de sala no EDL,
    procura um trecho sem fala nas fontes (`_buscar_tom_sala`). A montagem já casa a cama com o fundo da voz a cada mix
    (montagem/mix.casar_cama); isto é o passo a mais quando a conferência ainda ouve o buraco. -> (notas, motivo)."""
    buracos = [b for b in valor.get("buracos") or [] if b.get("piso_db") is not None and b.get("vao_db") is not None]
    saltos = [s for s in valor.get("saltos") or [] if s.get("de") is not None and s.get("para") is not None]
    if not buracos and not saltos and not valor.get("silencio_digital"):
        return [], "o aviso não é de fundo que some ou salta (bombeamento é da limpeza da voz, não da cama)"
    falta = max([float(b["piso_db"]) - float(b["vao_db"]) for b in buracos] + [abs(float(s["para"]) - float(s["de"])) - 3.0 for s in saltos]
                + [0.0])
    ts = edl.get("tom_sala")
    if not ts:
        novo = _buscar_tom_sala(edl, fontes)
        if not novo:
            return [], "sem tom de sala no EDL e nenhum trecho sem fala nas fontes: a montagem faz a cama do fundo da própria voz"
        edl["tom_sala"] = novo
        return [f"tom de sala novo de {novo['fonte']} {novo['s0']:.2f}-{novo['s1']:.2f} s, difuso (o fundo não some entre os trechos)"
                .replace(".", ",")], None
    db = float(ts.get("db", -48))
    alvo = round(min(TETO_TOM_SALA_DB, db + falta), 1)
    if alvo <= db + 0.5:
        return [], (f"o tom de sala já está no teto ({TETO_TOM_SALA_DB:.0f} dB)" if db >= TETO_TOM_SALA_DB - 0.5
                    else "a diferença medida é menor que 0,5 dB")
    ts["db"] = alvo
    return [f"tom de sala sobe de {db:.1f} para {alvo:.1f} dB (o fundo caía {falta:.1f} dB entre os trechos)".replace(".", ",")], None
