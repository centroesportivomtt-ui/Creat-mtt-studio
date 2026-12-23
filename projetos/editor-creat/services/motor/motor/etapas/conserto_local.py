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
- voz_externa: (22/12: a voz de fora inteira na ponta de uma fala sai aparando a peça até a palavra, `aparar_vozes_de_fora`)
  conversa de fundo no som direto não é mais silenciada (vai para o diretor). Som direto que passa do fim da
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
  de verdade e tirar a cama de tom de sala (a montagem faz a do fundo da voz, ruído sem sílaba) é o conserto da raiz.

16/12 (onda 8, as sobras do portão; o bloco no fim do arquivo explica cada uma):
- relatório de régua antiga: antes de agir, o conserto mede de novo com a régua de hoje (`remedir`) e só age no que ela confirma;
  conversa confirmada no som direto do apoio faz o apoio entrar mudo já (como o resolvedor faz antes de montar);
- fala de outra pessoa na borda da peça (`alheias_da_peca`, régua em audio_vales): ponta nova que levaria fala que não é do texto
  da peça não vira conserto; a ponta que já leva sai de cima dela quando há ponto que passa na régua (`aparar_ponta`, exato);
- antes de "precisa de você": as saídas locais (pausa, recuo limpo, estender até o fim de frase limpo, outra tomada) na MESMA
  volta; trecho sem saída local cede a volta ao diretor (o teto de 3 tentativas não chega antes dele); depois do diretor, tirar o
  trecho quando o roteiro fecha sem ele (`pode_tirar`, `tirar_trecho`). Corte escrito à mão: só a ponta anda, como antes."""
from __future__ import annotations

import copy
import itertools
import math
import re

from motor.api.motivos_qa import REGRAS_FIXAS, so_regra_fixa  # noqa: F401 (onda 9)
from motor.etapas.qa import cobertura_sintonia as CS

SOBRA_PISCA_S = 0.7        # e no apoio que sai do filme de hoje (`tirar_plano`), a que ainda se lê como imagem que pisca
MIN_SOBRA_S = 0.2          # sobra de plano menor que isto é absorvida pelo trecho trocado (não nasce plano de 2 quadros)
IDS_CONSERTAVEIS = ("cobertura_sintonia", "fala_cortada", "voz_externa", "tom_sala_sem_voz", "zona_segura", "true_peak", "logo_100",
                    "quadros_pretos", "estab_borda", "voz_natural", "legenda_palavras",
                    "pedido_atendido",   # 17/12 (onda 11, A2): só o conceito (efeito que falta); o resto do pedido vai ao diretor
                    "cor_medida", "legenda_contraste", "legenda_sobre_rosto",   # 17/12 (onda 12): conserto local, nunca o diretor
                    "regra_memoria",     # 19/12 (prova 12): só a regra do @ no fecho (logo_no_fecho); as outras regras vão ao diretor
                    "olho_ia",           # 21/12: só o recorte da pessoa que falhou (`consertar_recorte`); o resto vai ao diretor
                    "fatos",             # 21/12: só o preço da LEGENDA diferente do falado (`consertar_preco_legenda`), sempre resolvido aqui
                    "legenda_x_fala",    # 22/12: só a palavra da legenda fora de qualquer fala (`encaixar_legenda_na_voz`)
                    "tela_cor_unica")    # 22/12: a transição gráfica que cobriu a tela sai (`conserto_transicao`)
# 17/12 (onda 12): as falhas de imagem, legenda, cor e som de fundo consertadas todas na mesma volta (ver `consertar`)
CONSERTOS_IMAGEM = ("estab_borda", "legenda_contraste", "legenda_sobre_rosto", "cor_medida", "voz_natural")
MEDIR_ESTAB = "medir_estab"                 # origem.medir_estab: planos do cache sem registro que a montagem refaz e mede
NOTA_MEDIR_ESTAB = "estabilização medida de novo"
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
    # 16/12 (onda 8): esta é a escalada que a MEMÓRIA nomeia; as saídas locais a mais (SAIDAS_LOCAIS: estender, outra tomada) rodam
    # na mesma volta da pausa e do recuo, e depois do diretor ainda há SAIDA_TIRAR (ver `consertar` e o bloco da onda 8, no fim)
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


def consertar_cobertura(edl: dict, reprovados: list[str], sobra: float = MIN_SOBRA_S) -> list[str]:
    """Troca, NO LUGAR, o trecho de cada plano reprovado que cobre fala que não é dele pelo plano de quem fala. Devolve as notas.
    15/12: `consertar` não chama mais (o conserto não troca o apoio pelo plano de quem fala para fugir da checagem); fica para
    quem conserta à mão pedir de propósito. `sobra`: pedaço do apoio menor que isto, antes, depois ou entre as falas, vai junto para quem fala."""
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
        for x in cruz:                                        # duas falas no mesmo trecho: a segunda começa onde a primeira acaba
            a = max(x["a"], trechos[-1][1]) if trechos else x["a"]
            if a == x["a"] or x["b"] - a >= CS.CRUZAMENTO_MIN_S:
                trechos.append([a, x["b"], x["voz"]])
        for tr in trechos:                                    # sobra pequena nas pontas é absorvida pelo trecho trocado
            if tr[0] - t0 < (sobra if _src(vozes[tr[2]], t0) >= 0 else MIN_SOBRA_S):
                tr[0] = t0
            if t1 - tr[1] < sobra:
                tr[1] = t1
        for tr, seg in zip(trechos, trechos[1:]) if sobra > MIN_SOBRA_S else ():
            if 0 < seg[0] - tr[1] < sobra:
                tr[1] = seg[0]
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
            for campo in ("origem", "reserva", "etiqueta"):               # 22/12: quem fala não herda a marca do apoio que saiu
                q.pop(campo, None)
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
    herdar_pedido_ao_diretor(novo, edl_ant, qa)       # 18/12 (prova 7): o efeito do conceito que o diretor já tentou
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


def _traz_alheia(v: dict, ponto: dict, ouvido, limpa: bool = False) -> str | None:
    """16/12 (onda 8, item b): a ponta nova `ponto` ({"s0"|"s1": tempo da fonte}) da peça `v` leva para dentro dela fala que não é
    do texto dela (`audio_vales.bordas_alheias`) que antes não estava? (Super Kal v8 -> v9: o começo da B6.0.0 voltou de 41,50
    para 40,06 s, por cima de «deixa eu ver aqui, já baixa».) `limpa`: o problema É a fala alheia na ponta; aí a ponta nova não
    pode deixar NENHUMA (recuar mais para trás não conserta). -> o motivo, ou None."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    f = ouvido.fonte(v["fonte"]) if ouvido is not None and v.get("texto") else None
    if f is None or not f[2]:
        return None
    env, off, pal, _ = f
    s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
    antes = AV.bordas_alheias(env, pal, s0, s1, v["texto"], off)
    depois = AV.bordas_alheias(env, pal, float(ponto.get("s0", s0)), float(ponto.get("s1", s1)), v["texto"], off)
    for lado, k in (("inicio", "s0"), ("fim", "s1")):
        if k in ponto and lado in depois and (limpa or lado not in antes or depois[lado]["n"] > antes[lado]["n"]):
            return (f"a ponta em {float(ponto[k]):.2f} s levaria «{depois[lado]['palavras'][:60]}» "
                    f"({depois[lado]['fala_s']:.1f} s de fala que não é do texto da peça)")
    return None


def _mover_para_tomada(edl: dict, vid: str, r: dict) -> None:
    """Outra tomada da mesma fala, na mesma gravação: a peça e os planos em sincronia com ela (a pessoa falando) andam na fonte
    a mesma distância; as pontas finas e a linha do tempo ficam com `cortes.ajustar_edl` (forcar), como em todo conserto."""
    v = next(q for q in edl.get("voz") or [] if q.get("id") == vid)
    delta = float(r["s0"]) - float(v["s0"])
    vel = float(v.get("vel", 1.0) or 1.0)
    for p in edl.get("planos") or []:
        a, b = max(float(p["t0"]), float(v["t0"])), min(float(p["t1"]), float(v["t1"]))
        if p.get("fonte") != v["fonte"] or b - a <= 0.05:
            continue
        tm = (a + b) / 2
        if abs((float(p["s0"]) + (tm - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)) - (float(v["s0"]) + (tm - float(v["t0"])) * vel)) < 0.25:
            p["s0"] = round(float(p["s0"]) + delta, 4)
    dur = float(v["s1"]) - float(v["s0"])
    v["s0"], v["s1"] = round(float(r["s0"]), 4), round(float(r["s0"]) + dur, 4)


DIAGNOSTICO: dict = {}     # por que a fala cortada não teve conserto local (vai na mensagem do editor)


ZS_PASSO = 0.03          # um passo da legenda (fração da tela, ~58 px no 9:16)
ZS_Y_MIN, ZS_Y_MAX = 0.3, 0.72
ZS_FOLGA_S = 0.4         # a palavra da legenda está no ar um pouco antes e depois do próprio tempo (página)
# legendas que o kit recorta na zona segura (clipPath da zona no próprio modelo): nunca são o texto que estourou
LEGENDA_PRESA_NA_ZONA = {"legenda_cinema", "legenda_cinetica"}


def _y_legenda_em(leg: dict, t: float) -> tuple[float, int | None]:
    """(altura em fração da tela, índice do y_trecho que vale em t ou None): a mesma regra de camadas.faixa_legenda."""
    modelo = str(leg.get("modelo") or "legenda")
    y = float(leg.get("y", 0.72 if modelo == "legenda_cinema" else (0.74 if modelo == "legenda_cinetica" else 0.62)))
    idx = None
    for i, tr in enumerate(leg.get("y_trechos") or []):
        if len(tr) >= 3 and float(tr[0]) <= t < float(tr[1]):
            y, idx = float(tr[2]), i
    return y, idx


def encaixar_legenda_na_voz(edl: dict, folga: float = 0.15) -> list[str]:
    """22/12 (batida de loja, filme 1: o preço juntado «2,99» ia do fim de uma fala ao começo da outra e a conferência legenda_x_fala o
    deu como «fora de qualquer fala»; a volta era uma direção nova inteira). A palavra da legenda que não cabe em nenhuma peça de voz
    (a mesma regra da conferência, ±0,15 s) é encaixada na peça que mais a cobre; sem peça nenhuma por baixo, sai. NO LUGAR -> notas."""
    pal = (edl.get("legendas") or {}).get("palavras")
    voz = [v for v in edl.get("voz") or [] if isinstance(v, dict) and "t0" in v and "t1" in v]
    if not isinstance(pal, list) or not voz:
        return []
    notas, fica, sai = [], [], set()
    for w in pal:
        w0, w1 = float(w[0]), float(w[1])
        if any(float(v["t0"]) - folga <= w0 and w1 <= float(v["t1"]) + folga for v in voz):
            fica.append(w)
            continue
        cobre = max(voz, key=lambda v: min(w1, float(v["t1"])) - max(w0, float(v["t0"])))
        dentro = min(w1, float(cobre["t1"])) - max(w0, float(cobre["t0"]))
        if dentro <= 0:
            notas.append(f"legenda: «{w[2]}» em {w0:.2f} s está fora de qualquer fala e sai".replace(".", ",", 1))
            sai.add(len(fica))
            fica.append(w)
            continue
        n0 = max(w0, float(cobre["t0"]))
        n1 = max(min(w1, float(cobre["t1"])), n0 + 0.06)
        novo = list(w)
        novo[0], novo[1] = round(n0, 3), round(n1, 3)
        fica.append(novo)
        notas.append(f"legenda: «{w[2]}» passa a caber na fala dela ({n0:.2f} a {n1:.2f} s)".replace(".", ","))
    if notas:
        from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
        edl["legendas"]["palavras"] = sem_palavras(fica, sai)
    return notas


def _valor_de_preco(txt: str) -> float | None:
    """«R$ 2,99», «2,99», «2,99/kg», «R$ 10,00» -> o valor; texto sem preço escrito com vírgula ou cifrão -> None."""
    import re as _re
    m = _re.search(r"(\d{1,4}(?:\.\d{3})*,\d{2})", str(txt)) or _re.search(r"[rR]\$\s*(\d{1,5})(?![\d,])", str(txt))
    if not m:
        return None
    try:
        return round(float(m.group(1).replace(".", "").replace(",", ".")), 2)
    except ValueError:
        return None


def consertar_preco_legenda(edl: dict, valor, ja_juntou: bool = False, pendentes: list | None = None) -> list[str]:
    """21/12: a conferência achou na LEGENDA um preço diferente do que a fala diz (`fatos`, `precos_x_fala.legenda_diverge`). O preço
    partido já foi juntado por `acertar_precos_no_edl` (quem chama diz em `ja_juntou`); o trecho que ainda mostra número sem ter sido
    juntado perde os NÚMEROS da legenda (sem preço na tela é melhor que preço errado). Nunca sobra para o diretor nem para o dono.
    NO LUGAR -> notas."""
    itens = [d for d in ((valor or {}).get("precos_x_fala") or {}).get("legenda_diverge") or [] if isinstance(d, dict)]
    pal = (edl.get("legendas") or {}).get("palavras")
    if not itens or not isinstance(pal, list):
        return []
    notas = []
    for d in itens:
        try:
            de, ate = float(d.get("t")), float(d.get("ate") if d.get("ate") is not None else float(d.get("t")) + 3.0)
        except (TypeError, ValueError):
            continue
        dentro = [w for w in pal if de - 0.05 <= float(w[0]) <= ate + 0.05]
        ditos = {v for v in (_valor_de_preco(x) for x in d.get("fala") or []) if v is not None}
        na_tela = {v for v in (_valor_de_preco(str(w[2])) for w in dentro) if v is not None}
        if ja_juntou and ditos and na_tela and na_tela <= ditos:
            continue                                        # juntado, o preço deste trecho é o que a fala diz (R$ 2,99)
        # (revisão) só as palavras do PRÓPRIO preço reprovado saem (o trecho que a conferência leu, «99 reais» ou «R$ 9,99»): os
        # outros preços e medidas da mesma frase ficam
        # (revisão de 22/12) a legenda guarda a pontuação da frase colada na palavra («49,00.», «reais,»): comparar sem ela
        nu = lambda x: str(x).strip().strip(".,;:!?…\"'«»()").lower()   # noqa: E731
        alvo = [nu(x) for x in str(d.get("tela") or "").split() if nu(x)]
        tira = []
        for i in range(len(dentro) - len(alvo) + 1) if alvo else []:
            if [nu(w[2]) for w in dentro[i:i + len(alvo)]] == alvo:
                tira = dentro[i:i + len(alvo)]
                break
        if not tira and alvo:                               # o preço numa palavra só («R$ 9,99», «R$9,99»)
            junto, colado = " ".join(alvo), "".join(alvo)
            tira = [w for w in dentro if nu(w[2]) in (junto, colado)][:1]
        if not tira:                                        # nem assim: a palavra do trecho que mostra o MESMO valor
            v_alvo = _valor_de_preco(str(d.get("tela") or ""))
            tira = [w for w in dentro if v_alvo is not None and _valor_de_preco(str(w[2])) == v_alvo][:1]
        if tira:
            from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca da palavra tirada passa para a seguinte
            edl["legendas"]["palavras"] = sem_palavras(pal, {k for k, w in enumerate(pal) if any(w is x for x in tira)})
            pal = edl["legendas"]["palavras"]
            notas.append(f"legenda: o preço de {de:.1f} s («{d.get('tela')}») não bate com a fala e sai da legenda".replace(".", ",", 1))
        elif pendentes is not None:
            # (revisão) sem palavra para tirar: ou outro conserto desta volta já a tirou (resolvido), ou ela está lá num formato
            # que este conserto não reconhece (pendente: os dígitos do preço ainda aparecem no trecho)
            digitos = re.sub(r"\D", "", str(d.get("tela") or ""))
            if digitos and digitos in "".join(re.sub(r"\D", "", str(w[2])) for w in dentro):
                pendentes.append(d)
    return notas


NOTA_RECORTE = "recorte da pessoa"
NOTA_NOME = "nome de produto conferido de novo"      # nada a mudar no EDL: volta à conferência, que já não segura por isso (olho_ia.checar)


def _titulo_e_o_culpado(m: dict, defeito: dict) -> bool:
    """O olho de IA usa «texto sobre o rosto» para título, rótulo E legenda. O título é o culpado quando a descrição cita palavras
    dele, ou quando ela não fala em legenda nem em rótulo (aí o texto grande no ar é ele)."""
    bruto = str(defeito.get("descricao") or "")
    desc = " ".join(_sem_acento_min(bruto))
    # (revisão) só vale a palavra do título que a descrição cita ENTRE ASPAS («As palavras 'SEM COLA' do texto de tela...»):
    # palavra comum solta («para», «cola» dita pela legenda) não acusa o título
    citado = " ".join(w for trecho in re.findall(r"['\"«“‘]([^'\"»”’]{2,60})['\"»”’]", bruto) for w in _sem_acento_min(trecho)).split()
    palavras = [w for ln in (m.get("props") or {}).get("linhas") or [] for w in _sem_acento_min(ln) if len(w) >= 3]
    if any(w in citado for w in palavras):
        return True
    return not any(x in desc for x in ("legenda", "subtitulo", "rotulo", "chip"))


def _desistir_do_titulo_atras(edl: dict, motivo: str, ref=None) -> None:
    """O item «título atrás da pessoa» do pedido sai da conta da conferência (não fica cobrando o que este filme não consegue)."""
    for it in (edl.get("origem") or {}).get("itens_pedido") or []:
        if isinstance(it, dict) and it.get("efeito") == "texto_atras" and not it.get("desistido") and (ref is None or it.get("ref") == ref):
            it["desistido"] = motivo
NOTA_TITULO_EFEITO = "título do efeito montado de novo"


def _EF_REGUA() -> str:
    from motor.etapas.montagem import efeitos as _EF
    return _EF.REGUA_TITULO


def _titulo_do_efeito_antigo(edl: dict, t: float) -> bool:
    """O instante cai num `texto_objeto` de mais de uma palavra e o filme ainda não foi remontado com a régua de hoje do título?"""
    if (edl.get("origem") or {}).get("titulo_efeito") == _EF_REGUA():
        return False
    for e in edl.get("efeitos") or []:
        if isinstance(e, dict) and e.get("tipo") == "texto_objeto" and len(str(e.get("texto") or "").split()) > 1 \
                and float(e.get("de") or 0) - 0.2 <= t <= float(e.get("ate") or 0) + 0.2:
            return True
    return False
FX_COM_RECORTE = ("mascara", "pessoa")      # transições que usam a máscara da pessoa (fx.tipo, ou fx.nome no «gl»)
# 22/12 (açougue, v11: «na transição por fusão, um fantasma duplo no rosto do atendente» aos 52,6 s, num `match`; v12: o mesmo
# fantasma aos 53,25 s, no meio do `bloom` com `impacto`): o olho de IA reprova o ROSTO no meio de um efeito. Todo efeito de
# imagem (fx) cuja janela cobre o ponto reprovado sai, e o corte fica seco. Os de fora da janela ficam como estão
FX_QUE_FICA = ("fundo_fecho",)              # o fundo do fecho não é efeito sobre rosto


def _fx_no_ar(fx: dict, t: float, folga: float = 0.1) -> bool:
    """O efeito está na tela em `t`? Os centrados (transições) valem meia duração para cada lado do `t` deles; os outros começam no `t`."""
    from motor.etapas.montagem import fx as _FX
    t0 = float(fx.get("t") or 0)
    dur = float(fx.get("dur") or _FX.PADRAO_DUR.get(fx.get("tipo"), 0.3) or 0.3)
    de, ate = (t0 - dur / 2, t0 + dur / 2) if fx.get("tipo") in _FX.CENTRADOS else (t0, t0 + dur)
    return de - folga <= t <= ate + folga


def consertar_recorte(edl: dict, valor) -> tuple[list[str], str | None]:
    """21/12 (batida de loja do Super Kal, filme 1 v7: «um buraco no maxilar revela o número do texto de fundo através da pele» com o
    título atrás da pessoa, e «o topo da cabeça some na prateleira» num plano com o fundo tratado): o olho de IA reprovou o RECORTE da
    pessoa e a volta era uma direção nova inteira. O conserto tira do ponto reprovado o que depende da máscara, sem mexer em fala nem
    em corte: o texto «atrás» passa para a frente, o tratamento do fundo sai do take inteiro (sem pulo de look no meio dele) e a
    transição com máscara vira corte seco. -> (notas, motivo do que ficou sem conserto local)."""
    defeitos = [d for d in (valor or {}).get("defeitos") or [] if isinstance(d, dict) and d.get("gravidade", "bloqueia") == "bloqueia"]
    if not defeitos:
        return [], "sem os defeitos no relatório do olho de IA"
    notas, sem = [], []
    planos = [p for p in edl.get("planos") or [] if isinstance(p, dict)]
    ja_sem_atras = bool((edl.get("origem") or {}).get("sem_atras"))   # o filme JÁ tinha sido montado sem texto atrás da pessoa?
    nome_fora: list[float] = []
    tratados: list[tuple[float, float, dict, bool]] = []    # (de, ate, título, saiu) dos títulos consertados NESTA chamada
    for d in defeitos:
        try:
            t = float(d.get("t"))
        except (TypeError, ValueError):
            t = None
        if d.get("tipo") == "texto_invertido_ou_errado" and t is not None and _titulo_do_efeito_antigo(edl, t):
            # 21/12 (açougue, v10: «PEGAmarido»): o título do efeito foi montado com as palavras coladas; a montagem de hoje põe
            # o espaço. Montar de novo resolve (uma vez por régua)
            edl.setdefault("origem", {})["titulo_efeito"] = _EF_REGUA()
            notas.append(f"{NOTA_TITULO_EFEITO} aos {t:.1f} s: a montagem nova escreve o título com o espaço entre as palavras".replace(".", ","))
            continue
        if d.get("tipo") == "nome_no_produto_errado":                         # 23/12: de graça, sem mexer em fala nem em corte
            if t is None:
                continue
            from motor.etapas import produto_falado as _PF
            nomes = [] if any(abs(t - x) < 1.0 for x in nome_fora) else _PF.tirar_nome_errado(edl, t)
            if not nomes and not any(abs(t - x) < 1.0 for x in nome_fora):     # dois quadros do mesmo nome: um conserto só
                nomes = [f"{NOTA_NOME} aos {t:.1f} s: nada mais a tirar nem a subir ali, fica como aviso".replace(".", ",")]
            nome_fora.append(t)                                                # este tipo nunca vai ao diretor, que é pago (olho_ia.checar)
            notas += nomes
            continue
        if d.get("tipo") not in ("rosto_manchado_transicao", "texto_sobre_rosto") or t is None:
            sem.append(d)
            continue
        fez = False
        # 22/12 (mesmo filme, v8 e v10: «SEM COLA cobrindo os olhos do apresentador»): antes o texto de trás só trocava de
        # camada (`atras: false`) e o passo do rosto o devolvia para trás; quando a composição não conseguia deixá-lo legível,
        # ele entrava na frente NO LUGAR DE TRÁS, em cima do rosto. Agora o filme fica marcado «sem texto atrás da pessoa»
        # (`origem.sem_atras`): a montagem põe o título na frente num lugar livre, fora do rosto, com a legenda em volta.
        # Se MESMO assim a conferência vê o título no rosto, ele sai do filme (título nenhum é melhor que rosto tapado)
        so_texto = d.get("tipo") == "texto_sobre_rosto"
        # (revisão) o mesmo título reprovado em outro quadro é o mesmo conserto: o que SAIU nesta chamada responde pelos outros
        # «texto sobre o rosto» da janela dele (se a descrição o acusa); o que só saiu de trás responde por qualquer defeito dela
        for a, b, m_t, saiu in tratados:
            if a - 0.3 <= t <= b + 0.3 and ((not saiu) or (so_texto and _titulo_e_o_culpado(m_t, d))):
                fez = True
        if not fez:
            for m in list(edl.get("motion") or []):
                de_m, ate_m = float(m.get("de") or 0), float(m.get("ate") or 0)
                titulo = str(m.get("modelo", "")).startswith("gancho")
                if not (de_m - 0.3 <= t <= ate_m + 0.3) or not (m.get("atras") or (titulo and so_texto)):
                    continue
                if so_texto and not _titulo_e_o_culpado(m, d):
                    continue                                # (revisão) «texto sobre o rosto» também é legenda e rótulo: título inocente fica
                if m.get("atras") and not ja_sem_atras:
                    edl.setdefault("origem", {})["sem_atras"] = True
                    _desistir_do_titulo_atras(edl, "o recorte da pessoa falhou neste filme: o título fica na frente, fora do rosto")
                    notas.append(f"{NOTA_RECORTE} falhou aos {t:.1f} s: o texto «{m.get('id')}» deixa de ir para trás da pessoa e entra na frente, fora do rosto".replace(".", ","))
                    saiu = False
                elif so_texto:
                    from motor.etapas import camadas as _CAM
                    _CAM.tirar(edl, m)                      # 22/12: com o som dele (antes o som do título ficava tocando sozinho)
                    _desistir_do_titulo_atras(edl, "o título tapava o rosto neste filme e saiu", ref=m.get("id"))
                    notas.append(f"{NOTA_RECORTE}: o texto «{m.get('id')}» continuava sobre o rosto aos {t:.1f} s e sai do filme".replace(".", ","))
                    saiu = True
                else:
                    continue                                # rosto manchado num filme que já não usa o recorte no título: não é o título
                tratados.append((de_m, ate_m, m, saiu))
                fez = True
        if so_texto:                                        # o resto (fundo tratado, efeitos) é só do rosto manchado
            if not fez:
                sem.append(d)
            continue
        for p in planos:
            fd = p.get("fundo")
            if isinstance(fd, dict) and (fd.get("destaque") or fd.get("desfoque")) and float(p["t0"]) - 0.35 <= t <= float(p["t1"]) + 0.35:
                cadeia = [x for x in _cadeia_do_take(planos, p) if isinstance(x.get("fundo"), dict)]
                for x in cadeia:
                    x.pop("fundo", None)
                notas.append(f"{NOTA_RECORTE} falhou aos {t:.1f} s: o tratamento do fundo sai de {', '.join(str(x.get('id')) for x in cadeia)}".replace(".", ","))
                fez = True
        for fx in list(edl.get("fx") or []):
            com = fx.get("tipo") in FX_COM_RECORTE or (fx.get("tipo") == "gl" and fx.get("nome") in FX_COM_RECORTE)
            mistura = fx.get("tipo") not in FX_QUE_FICA
            perto = (abs(float(fx.get("t") or 0) - t) <= max(0.5, float(fx.get("dur") or 0))) if com else _fx_no_ar(fx, t)
            if (com or mistura) and perto:
                edl["fx"] = [x for x in edl["fx"] if x is not fx]
                tirados = [m for m in edl.get("motion") or [] if m.get("modelo") == "transicao"
                           and float(m.get("de") or 0) - 0.1 <= float(fx.get("t") or 0) <= float(m.get("ate") or 0) + 0.1]
                if tirados:
                    edl["motion"] = [m for m in edl["motion"] if not any(m is x for x in tirados)]
                notas.append((f"{NOTA_RECORTE} falhou aos {t:.1f} s: a transição com máscara vira corte seco" if com else
                              f"{NOTA_RECORTE}: rosto manchado aos {t:.1f} s no efeito «{fx.get('nome') or fx.get('tipo')}», que sai (corte seco)").replace(".", ","))
                fez = True
        if not fez:
            sem.append(d)
    motivo = None
    if sem:
        motivo = (f"{len(sem)} defeito(s) do olho de IA sem conserto local ("
                  + "; ".join(f"{d.get('tipo')} aos {d.get('t')} s" for d in sem[:4]) + ")")
    return notas, motivo


def consertar_zona_segura(edl: dict, valor) -> list[str]:
    """Texto fora da zona segura (16/12, depois da onda 9; "A linha que vira filme" v23, v24 e v25 seguradas pelo MESMO quadro,
    55 px em 12,40 s). O conserto antigo só subia `legendas.y`, mas naquele trecho a legenda tinha altura própria
    (`legendas.y_trechos` [12,03 - 17,35] em 0,59), que vale por cima da geral: a altura mudava no EDL e nada mudava na tela.
    Agora o conserto usa o que a conferência mediu (`valor.pior_t` e `valor.caixa`, o retângulo do texto no pior quadro):
    - acha o lado que estourou (topo, base, esquerda, direita) contra a zona do formato;
    - se a legenda está no ar naquele instante e o estouro é em cima ou embaixo, move A ALTURA QUE VALE ali (o y_trecho do
      instante, ou a geral quando não há trecho), um passo para dentro;
    - senão, a camada de texto que está no ar ali (chip, rótulo, gancho...) e que não é de tela cheia sai do filme: um texto que
      a conferência não deixa passar não pode segurar o filme inteiro, e a retirada fica dita nos riscos da versão.
    Sem `valor` (relatório antigo) faz o de antes: sobe a altura geral um passo. Devolve o que foi feito ([] = nada a fazer)."""
    from motor.etapas.montagem import formatos as FMT
    from motor.etapas.qa.zona_segura import CAMPO_CHEIO, TELA_CHEIA
    leg = edl.get("legendas") or {}
    feitos: list[str] = []
    v = valor if isinstance(valor, dict) else {}
    t, bb = v.get("pior_t"), v.get("caixa")
    if t is None or not isinstance(bb, (list, tuple)) or len(bb) < 4:
        y = float(leg.get("y", 0.62))
        if y > 0.5:
            leg["y"] = round(max(0.5, y - ZS_PASSO), 3)
            edl["legendas"] = leg
            feitos.append(f"legendas: sobem de {y:.2f} para {leg['y']:.2f} (texto fora da zona segura)")
        return feitos
    t = float(t)
    f = edl.get("formato") or {}
    W, H = int(f.get("w") or 1080), int(f.get("h") or 1920)
    Z = FMT.zona(W, H)
    lados = {"topo": Z["topo"] - bb[1], "base": bb[3] - (H - Z["base"]), "esquerda": Z["esquerda"] - bb[0],
             "direita": bb[2] - (W - Z["direita"])}
    lado = max(lados, key=lambda k: lados[k])
    leg_no_ar = any(p and len(p) >= 3 and float(p[0]) - ZS_FOLGA_S <= t <= float(p[1]) + ZS_FOLGA_S for p in leg.get("palavras") or [])
    if leg_no_ar and lado in ("topo", "base") and leg.get("modelo") not in LEGENDA_PRESA_NA_ZONA:
        y, idx = _y_legenda_em(leg, t)
        # a caixa do estouro tem de ser da legenda: o centro dela perto da altura da legenda (meia tela de folga não basta)
        cy = (bb[1] + bb[3]) / 2 / H
        if abs(cy - y) < 0.12:
            passo = max(ZS_PASSO, (lados[lado] + 8) / H)
            novo_y = round(min(ZS_Y_MAX, max(ZS_Y_MIN, y - passo if lado == "base" else y + passo)), 3)
            if novo_y != round(y, 3):
                if idx is not None:
                    leg["y_trechos"][idx][2] = novo_y
                    a, b = leg["y_trechos"][idx][:2]
                    feitos.append(f"legenda de {float(a):.2f} a {float(b):.2f} s: {'sobe' if lado == 'base' else 'desce'} de {y:.2f} "
                                  f"para {novo_y:.2f} (texto fora da zona segura em {t:.2f} s)".replace(".", ","))
                else:
                    leg["y"] = novo_y
                    feitos.append(f"legendas: {'sobem' if lado == 'base' else 'descem'} de {y:.2f} para {novo_y:.2f} "
                                  f"(texto fora da zona segura em {t:.2f} s)".replace(".", ","))
                edl["legendas"] = leg
                return feitos
    ativos = [m for m in edl.get("motion") or [] if float(m.get("de", 0)) <= t < float(m.get("ate", 0))
              and m.get("modelo") not in TELA_CHEIA | CAMPO_CHEIO and not str(m.get("modelo", "")).startswith("legenda")]
    ac = leg.get("acervo") if isinstance(leg.get("acervo"), dict) else None
    if leg_no_ar and lado in ("esquerda", "direita") and not ativos and ac and isinstance(ac.get("props"), dict):
        # 18/12 (prova 8): a legenda do acervo (uma palavra por página a 140 px) estourou de lado: a letra encolhe na medida
        pr = ac["props"]
        tam = float(pr.get("tamanho") or 104)
        larg_cx = max(1.0, float(bb[2] - bb[0]))
        novo_tam = int(max(56, min(tam - 6, tam * (W - 2 * Z["direita"] - 16) / larg_cx)))
        if novo_tam < tam:
            pr["tamanho"] = novo_tam
            edl["legendas"] = leg
            feitos.append(f"legenda: a letra encolhe de {tam:.0f} para {novo_tam} px (texto {lados[lado]:.0f} px fora da zona segura, "
                          f"lado {lado}, em {t:.2f} s)".replace(".", ","))
            return feitos
    if not ativos:
        return feitos
    # a camada que sai é a cuja caixa (texto_caixas, a mesma conta da grade) cruza o texto medido; sem caixa conhecida de nenhuma,
    # só sai quando ela é a única no ar (com legenda no ar e mais de uma camada sem caixa, não há como saber: fica para o dono)
    from motor.etapas.montagem import texto_caixas as TC

    def _cruza(m) -> float:
        try:
            c = TC.caixa_camada(m, W, H)
        except Exception:  # noqa: BLE001 - modelo que a conta não mede
            c = None
        if not c:
            return -1.0
        return max(0.0, min(c[2], bb[2]) - max(c[0], bb[0])) * max(0.0, min(c[3], bb[3]) - max(c[1], bb[1]))
    medidas = [(_cruza(m), m) for m in ativos]
    com_cruz = [x for x in medidas if x[0] > 0]
    if com_cruz:
        alvo = max(com_cruz, key=lambda x: x[0])[1]
    elif len(ativos) == 1 and (not leg_no_ar or leg.get("modelo") in LEGENDA_PRESA_NA_ZONA):
        alvo = ativos[0]
    else:
        return feitos
    from motor.etapas import camadas as CAM
    CAM.tirar(edl, alvo)                                 # 22/12: com o som dela
    feitos.append(f"{alvo.get('modelo')} de {float(alvo.get('de', 0)):.2f} a {float(alvo.get('ate', 0)):.2f} s sai do filme "
                  f"(texto {lados[lado]:.0f} px fora da zona segura, lado {lado}, em {t:.2f} s)".replace(".", ","))
    qa_n = edl.setdefault("qa", {})
    risco = (f"o texto «{alvo.get('modelo')}» de {float(alvo.get('de', 0)):.1f} s saiu no conserto: ficava fora da zona segura "
             "do Reels; se fizer falta, peça de volta em outra posição").replace(".", ",")
    qa_n["riscos"] = [r for r in qa_n.get("riscos") or [] if r != risco] + [risco]
    return feitos


def logo_no_fecho(edl: dict) -> list[str]:
    """19/12 (prova 12: o diretor fez o fecho como `cartao_tipo` só de texto; o pedido «Voltar a logo» e a regra do @ no fecho
    barraram e a volta foi ao diretor pago). O fecho vira `fecho_logo` da marca DA PEÇA (origem.marca: logo em vetor e @), com o
    mesmo convite que já estava escrito. Peça sem logo de marca gravada não ganha logo inventada. -> notas."""
    marca = (edl.get("origem") or {}).get("marca") or {}
    logo, arroba = marca.get("logo"), marca.get("arroba")
    if not logo or not str(logo).lower().endswith((".svg", ".pdf")):
        return []
    motion = edl.get("motion") or []
    dur = float(edl.get("duracao") or 0)
    fecho = next((m for m in motion if m.get("id") == "fecho" or str(m.get("modelo") or "").startswith("fecho")), None)
    if fecho is None:
        fecho = max((m for m in motion if float(m.get("ate") or 0) >= dur - 0.3), key=lambda m: float(m.get("de") or 0), default=None)
    if fecho is None:
        return []
    pr = fecho.get("props") if isinstance(fecho.get("props"), dict) else {}
    if fecho.get("modelo") == "fecho_logo" and pr.get("logo") and (pr.get("arroba") or not arroba):
        return []
    textos = [str(x) for x in (pr.get("cta") or pr.get("partes") or pr.get("linhas") or []) if x and "@" not in str(x)]
    cta = [t.upper() if not t.startswith("*") else "*" + t.strip("*").upper() + "*" for t in textos[:2]] or ["CHAMA", f"*A {str(marca.get('nome') or '').upper()}*"]
    antes = fecho.get("modelo")
    fecho["modelo"] = "fecho_logo"
    fecho["props"] = {"cta": cta, "apoio": f"{marca.get('nome') or ''} · {arroba}".strip(" ·") if arroba else (marca.get("nome") or ""),
                      **({"arroba": arroba} if arroba else {}), "logo": logo}
    fecho["id"] = fecho.get("id") or "fecho"
    return [f"fecho: {antes} vira fecho com a logo animada da marca em vetor e o @ ({float(fecho['de']):.1f}-{float(fecho['ate']):.1f} s)"
            .replace(".", ",", 2)]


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


def consertar(edl: dict, qa: dict, *, fontes=None, cfg=None, vetor=None, apoio=None, olhar=None) -> tuple[dict, list[str], list[str]]:
    """(edl novo, o que foi consertado, o que NÃO tem conserto local). O EDL de entrada não é alterado.
    22/12: `olhar` (broll_frase.juiz_de_recorte) liga o take fechado no produto e `apoio` (broll_frase.apoio_de_fora), a troca por
    imagem de banco. Sem eles (o pré-voo a seco, que não pode baixar nada), a saída é a de sempre: quem fala volta à tela."""
    novo = copy.deepcopy(edl)
    DIAGNOSTICO.clear()
    barram = checagens_que_barram(qa)
    feitos, restantes = [], [i for i in barram if i not in IDS_CONSERTAVEIS]
    # 22/12 (açougue v16 a v18): o conserto parte do EDL de antes; a imagem da prateleira que a prateleira de hoje não escolheria para
    # a busca do plano sai aqui (a tela volta para quem fala e o texto de tela volta inteiro), sem rede e sem modelo
    from motor.etapas import broll_frase as _BF
    feitos += _BF.apoio_que_nao_serve(novo)
    com_o_dono: set[str] = set()            # 16/12 (onda 9): o que sobra só por decisão do dono (o diretor já teve a vez)
    fc_outro_resto = False
    # 16/12 (onda 8, item c): o relatório pode ser de régua antiga. Mede de novo com a de hoje e só age no que ela confirma. O que
    # já voltou uma vez à conferência sem se confirmar (origem.conserto_regua) e barra de novo é relatório fresco: vale o relatório.
    o_ant = edl.get("origem") or {}
    manual = bool(o_ant.get("manual") or o_ant.get("cerebro") == "direcao_manual")
    ouvido = _Ouvido(novo, fontes, cfg) if fontes is not None else None
    ja_reconf = set((o_ant.get("conserto_regua") or {}).get(RECONFERIDO) or [])
    try:
        med = {k: m for k, m in remedir(novo, barram, fontes, cfg, ouvido).items() if k not in ja_reconf} if ouvido is not None else {}
    except Exception:  # noqa: BLE001 - sem medir de novo, o conserto age no relatório como sempre
        med = {}
    # 16/12 (fecho da onda 8, achado do revisor): o relatório carimbado com a régua de HOJE (qa.json `regua`, gravado pelo
    # portão e pela conferência) é fresco: o conserto age nele e a medida de agora só acrescenta (apoio que entra mudo, fala
    # alheia na ponta). Só o relatório SEM o carimbo (feito antes desta régua) pode ser desmentido. Antes isso valia para todo
    # relatório, e o filme idêntico virava versão nova com a nota «régua antiga» num relatório que era de agora.
    from motor.etapas import audio_vales as _AV
    fresco = isinstance(qa, dict) and qa.get("regua") == _AV.REGUA_AUDIO
    nao_confirma = [] if fresco else sorted(k for k, m in med.items() if m.get("confirma") is False)
    fora_regua = [] if fresco else [t for m in med.values() for t in m.get("fora") or []]
    barram = {k: dict(c) for k, c in barram.items() if k not in nao_confirma}
    if med.get("fala_cortada", {}).get("confirma") and isinstance(barram["fala_cortada"].get("valor"), dict):
        probs_rel = [x for x in barram["fala_cortada"]["valor"].get("problemas") or [] if isinstance(x, dict)]
        probs_med = med["fala_cortada"]["problemas"]
        if fresco:                                          # relatório fresco: nenhuma ponta dele sai; só ganha a fala alheia medida
            ja = {(x.get("id"), x.get("onde")) for x in probs_med}
            probs_med = probs_med + [x for x in probs_rel if (x.get("id"), x.get("onde")) not in ja]
        barram["fala_cortada"]["valor"] = {**barram["fala_cortada"]["valor"], "problemas": probs_med}
    if fora_regua:
        DIAGNOSTICO["regua_atual"] = "medido de novo com a régua de hoje, não se confirma e fica como está: " + "; ".join(fora_regua[:8])
        novo.setdefault("origem", {})["conserto_regua"] = {"fora": fora_regua[:12], RECONFERIDO: sorted(ja_reconf | set(nao_confirma))}
    restantes = [i for i in restantes if i in barram]
    travada = fala_travada(barram)         # 17/12 (onda 12): só imagem, legenda, cor ou som de fundo barram: a fala não muda
    if travada:
        DIAGNOSTICO["fala_travada"] = "só barram imagem, legenda, cor ou som de fundo: nenhuma volta troca a lista de voz"
    mem = memoria_de(edl, barram)          # 16/12 (onda 7): o que cada alvo já tentou na linhagem e a estratégia desta volta
    usados: dict[str, list[str] | str] = {}
    if mem["repetidos"]:
        DIAGNOSTICO["memoria"] = (f"voltaram depois do conserto anterior (falha do conserto, troca de estratégia): {', '.join(mem['repetidos'][:8])}"
                                  + (f"; sem estratégia nova: {', '.join(mem['esgotados'][:8])}" if mem["esgotados"] else ""))
    if ouvido is not None and not manual:
        from motor.etapas.qa import legenda_palavras as _LP
        try:
            sobras = _LP.limpar_sobras(novo, _LP.palavras_das_fontes(novo, fontes))
        except Exception:  # noqa: BLE001 - sem a análise das fontes a legenda fica como veio
            sobras = []
        if sobras:
            avs = novo.setdefault("origem", {}).setdefault("avisos", [])
            avs += [s for s in sobras if s not in avs]
    lp = barram.get("legenda_palavras")
    if lp:
        # 21/12: vem PRIMEIRO. Os tempos do relatório são os deste filme; depois de um corte de fala a legenda anda e a palavra não
        # era mais achada (Super Kal do açougue: «99kg» só sobrou por causa da ordem, e o diretor pago foi chamado por isso)
        # 16/12 (onda 9): palavra da legenda que não existe ou sem certeza da transcrição (Super Kal v22: «ervam», «copo»). O
        # conserto na raiz é o da própria checagem: a palavra sai da lista (ou vira a forma que a segunda transcrição ouviu com
        # certeza), sem mexer no tempo de nenhuma outra. Nunca vai ao diretor por isso.
        from motor.etapas.qa import legenda_palavras as LP
        probs = (lp.get("valor") or {}).get("problemas") or [] if isinstance(lp.get("valor"), dict) else []
        ids_ouv = {x.get("peca") for x in (lp.get("valor") or {}).get("pecas") or [] if isinstance(x, dict)} if isinstance(lp.get("valor"), dict) else set()
        notas_ouv: list[str] = []
        if ids_ouv and fontes is not None:                      # 22/12: a legenda nasceu da transcrição errada: refeita pelo que se ouviu
            from motor.etapas import legenda_ouvido as LO
            notas_ouv = LO.refazer(novo, ids_ouv, LP.palavras_das_fontes(novo, fontes))
            feitos += notas_ouv
        corr, notas = LP.corrigir_legenda(novo, probs)
        if notas:
            novo["legendas"] = corr["legendas"]
            feitos += notas
        from motor.etapas import camadas as _CAM                # 22/12: a etiqueta presa numa palavra que a transcrição errou vai para a palavra certa
        notas_txt = _CAM.arrumar(novo) if _CAM.textos_fora_da_hora(novo) else []
        feitos += notas_txt
        if not notas and not notas_ouv and not notas_txt:
            restantes.append("legenda_palavras")
            DIAGNOSTICO["legenda_palavras"] = "as palavras do relatório não estão mais na legenda (o filme mudou): a conferência mede de novo"
    notas_preco: list[str] = []
    try:        # 21/12 (batida de loja, filme 1): «R» solto e preço partido entre duas peças («2» + «99 reais») viram o preço inteiro
        from motor.etapas.qa import legenda_palavras as _LPp
        notas_preco = _LPp.acertar_precos_no_edl(novo)
        feitos += notas_preco
    except Exception:  # noqa: BLE001 - a legenda fica como veio
        pass
    if "legenda_x_fala" in barram:                          # 22/12: palavra da legenda fora de qualquer fala entra na fala dela (ou sai)
        v_lx = barram["legenda_x_fala"].get("valor") if isinstance(barram["legenda_x_fala"].get("valor"), dict) else {}
        notas_lx = encaixar_legenda_na_voz(novo) if v_lx.get("fora_da_voz") else []
        feitos += notas_lx
        if not notas_lx:
            restantes.append("legenda_x_fala")
            DIAGNOSTICO["legenda_x_fala"] = "a legenda está toda dentro das falas: o que a conferência estranhou é outra coisa (palavras não ouvidas no mix)"
    if "fatos" in barram:                                   # o preço da legenda diferente do falado: sempre resolvido aqui
        pend_pl: list = []
        feitos += consertar_preco_legenda(novo, barram["fatos"].get("valor"), bool(notas_preco), pend_pl)
        # 22/12: texto de tela com afirmação que ninguém disse ou palavra em disputa: o pedaço sai, pela mesma régua da conferência
        v_td = (barram["fatos"].get("valor") or {}).get("texto_nao_dito") if isinstance(barram["fatos"].get("valor"), dict) else None
        if isinstance(v_td, dict) and v_td.get("notas"):
            from motor.etapas import texto_dito as _TD
            # segunda rodada: o conserto julga com o MESMO texto do dono da conferência (`dono`); sem ele tirava o que o dono pediu
            dono, fora, disp = str(v_td.get("dono") or ""), v_td.get("de_fora") or [], v_td.get("disputadas") or None
            notas_td = _TD.aplicar(novo, dono, conhecidas=fora, disputadas=disp)
            feitos += [f"texto de tela {n}" for n in notas_td]
            if not notas_td:                                # o filme mudou desde o relatório: não fingir conserto
                restantes.append("fatos")
                DIAGNOSTICO["fatos"] = "o texto de tela que a conferência reprovou não está mais no filme: a conferência mede de novo"
            elif _TD.medir(novo, dono, conhecidas=fora, disputadas=disp)["notas"]:
                restantes.append("fatos")                   # a régua ainda tiraria algo: a conferência barraria de novo
                DIAGNOSTICO["fatos"] = "depois do conserto ainda sobra texto de tela que a conferência reprova"
        if pend_pl and "fatos" not in restantes:            # (revisão) o preço reprovado continua na legenda: não fingir conserto
            restantes.append("fatos")
            DIAGNOSTICO["fatos"] = "o preço reprovado continua na legenda num formato que o conserto não reconhece: " + ", ".join(
                str(x.get("tela")) for x in pend_pl[:3])
    cs = barram.get("cobertura_sintonia")
    if cs:
        # 15/12: o apoio fica; só o take da própria fala deslocado é ressincronizado (ver o topo)
        # 16/12 (onda 9): e, sem isso, as outras saídas locais na ordem do dono (`consertar_sintonia`): partir o take na emenda da
        # voz, o mesmo apoio num trecho da mesma câmera sem fala, e por último o plano sai e quem fala volta à tela
        notas, sem, porque = consertar_sintonia(novo, ((cs.get("valor") or {}).get("reprovados")) or [], ouvido, manual=manual,
                                                 apoio=apoio, olhar=olhar)
        feitos += notas
        DIAGNOSTICO.pop("cobertura_sintonia", None)
        if sem or not notas:
            restantes.append("cobertura_sintonia")
            DIAGNOSTICO["cobertura_sintonia"] = ("; ".join(f"{k}: {porque.get(k, 'sem saída local')}" for k in sem) if sem
                                                 else "nenhum plano reprovado no relatório")
    ve = barram.get("voz_externa")
    if ve:
        aparou_voz = False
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
        # 16/12 (onda 8): a conversa que a régua 1b de HOJE confirma no som direto do apoio (medida agora, `remedir`) faz o apoio
        # entrar mudo já nesta volta, como o resolvedor faz antes de montar desde a onda 7 (mandar ao diretor só para ele devolver
        # o mesmo apoio mudo gastava uma direção paga e uma das 3 tentativas). O que não se confirma sai da lista. Corte escrito à
        # mão e conserto sem as fontes: a regra de 15/12 (1a vez, o diretor).
        mve = med.get("voz_externa")
        if mve is not None and not fresco:
            diretos = {x for x in diretos if _base_plano(x) in set(mve.get("apoios") or [])}
        # 16/12 (onda 9): regra fixa do dono (REGRAS_FIXAS): apoio com conversa no som direto entra mudo SEMPRE, na 1a volta, também
        # no corte escrito à mão (só o som do lugar sai; a imagem fica). Antes a 1a vez ia ao diretor (regra de 15/12) e a memória
        # perdia o alvo quando ele renumerava os planos (v19: P29 e P31 tentaram «diretor» de novo e o projeto parou perguntando
        # «deixo esse apoio mudo?»). O relatório fresco vale inteiro; o de régua antiga só no que a régua de hoje confirma.
        mutar |= {_base_plano(x) for x in diretos}
        for b in {_base_plano(x) for x in diretos}:
            e = "mutar_apoio" if b in mutar else mem["estrategia"].get(f"voz_externa:{b}")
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
            feitos.append(f"apoio {', '.join(mudos)} entra mudo: conversa de fundo no som direto dele (regra do dono: "
                          f"{REGRAS_FIXAS['voz_externa'][2]})")
        if outros and ouvido is not None:                   # 22/12: murmúrio só na ponta da fala: apara e pronto, sem diretor
            notas_vf, resolvidos, porque_vf = aparar_vozes_de_fora(novo, outros, valor, ouvido)
            feitos += notas_vf
            aparou_voz = bool(notas_vf)
            outros = [a for a in outros if id(a) not in resolvidos]
            if porque_vf:
                DIAGNOSTICO["voz_externa"] = "; ".join(porque_vf[:4])
            if notas_vf and "fala_cortada" in barram:
                # a ponta aparada já passou nas réguas de corte: o problema de fala cortada dessa mesma ponta não existe mais
                fora_p = {(x["id"], "fim" if x["ponta"] == "s1" else "inicio") for x in (novo.get("origem") or {}).get("pontas_firmes") or []
                          if x.get("voz_de_fora")}
                v_fc = barram["fala_cortada"].get("valor")
                if isinstance(v_fc, dict) and v_fc.get("problemas"):
                    ficam = [x for x in v_fc["problemas"] if (x.get("id"), x.get("onde")) not in fora_p]
                    if ficam:
                        barram["fala_cortada"]["valor"] = {**v_fc, "problemas": ficam}
                    else:
                        barram.pop("fala_cortada")
        resto_diretos = {x for x in diretos if _base_plano(x) not in mutar}
        if resto_diretos:
            DIAGNOSTICO["voz_externa"] = (f"conversa de fundo no som direto de {', '.join(sorted(resto_diretos))}: o conserto não silencia o som "
                                          "do lugar na 1a vez; o diretor escolhe outro trecho (se voltar, o apoio entra mudo)")
        tirados = []
        if outros and not manual and (novo.get("origem") or {}).get(VOLTA_FINAL_ORIGEM):
            # 21/12: última volta e ainda há voz de fora numa fala: a fala sai, se o roteiro fecha sem ela ("uma frase a menos é
            # melhor que um filme travado"); fica dito nos riscos. Antes o editor parava e perguntava «tiro esse trecho?».
            for vid in dict.fromkeys(str(a.get("id")) for a in outros):
                v = next((x for x in novo.get("voz") or [] if x.get("id") == vid), None)
                ok_t, porque_t = pode_tirar(novo, v) if v is not None else (False, "a fala não está mais no filme")
                if not ok_t:
                    DIAGNOSTICO["voz_externa"] = f"{vid}: voz de fora e a fala não pode sair ({porque_t})"
                    continue
                nota = re.sub(r" saiu do filme:.*? \(", " saiu do filme: tinha voz de outra pessoa junto (", tirar_trecho(novo, v), flags=re.S)
                novo.setdefault("qa", {}).setdefault("riscos", []).append(nota[:200])
                tirados.append(vid)
                feitos.append(nota)
            outros = [a for a in outros if a.get("id") not in tirados]
        if resto_diretos or outros or nv_outros or not (curtos or mudos or tirados or aparou_voz):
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
        forcar, pos, tirar, aparar = {}, [], [], []
        if fontes is not None:
            try:
                from motor.etapas import audio_vales as AV
                from motor.etapas.montagem import cortes as C
                # 16/12 (onda 7): o envelope com que a CONFERÊNCIA julga (régua 1 + o cheio da régua 2), não só o da régua 1
                envs, offs = envelopes_da_conferencia(novo, fontes, cfg)
                pals = {fid: C.palavras(fontes, fid) for fid in envs}
                probs = ((fc.get("valor") or {}).get("problemas")) or []
                vz = {v["id"]: v for v in novo.get("voz") or []}
                varias = str((novo.get("origem") or {}).get("vozes") or "auto") == "varias"
                # 16/12 (onda 8, item d): cada alvo tenta NESTA volta todas as saídas locais que ainda não tentou (pausa, recuo
                # limpo, estender até o fim de frase limpo, outra tomada), cada uma conferida pela régua da conferência e pela da
                # fala alheia. Nenhuma: o diretor troca o trecho (e o conserto cede a volta a ele, abaixo). O alvo que VOLTOU
                # depois de um conserto local vai direto ao diretor: o teto de 3 tentativas não chega antes dele. Depois do
                # diretor, a última saída é tirar o trecho quando o roteiro fecha sem ele; aí sim a decisão é do dono.
                fora, sem_ponto, ao_diretor, nao_tira, dono_decide = [], [], [], {}, []
                for x in (x for x in probs if isinstance(x, dict)):
                    a = alvo_fala(x)
                    lado = "s1" if x.get("onde") == "fim" else "s0"
                    v = vz.get(x.get("id"))
                    tent = set(mem["tentou"].get(a) or [])
                    diretor_ja = SAIDA_DIRETOR in tent
                    locais = [e for e in SAIDAS_LOCAIS if e not in tent]
                    if manual:
                        locais = [e for e in locais if e in ("pausa", "recuo_limpo")]      # corte à mão: só a ponta anda
                    elif a in mem["repetidos"] and not diretor_ja:
                        # 17/12: o que já foi tentado não repete; a saída que ainda não rodou nesta linhagem (juntar com a vizinha da
                        # mesma gravação, nova na prova do filme 1) ainda tem a vez antes do diretor e da pergunta ao dono
                        locais = [e for e in locais if e in ("juntar_vizinha", "fim_medido") and e not in (mem.get("tentou") or {}).get(a, [])]
                    if "fim_medido" in locais and (v is None or fim_medido(novo, v, x) is None):
                        locais = [e for e in locais if e != "fim_medido"]
                    if "juntar_vizinha" in locais and (v is None or "mesma pessoa continuando" not in str(x.get("motivo") or "")
                                                       or vizinha_da_mesma_fonte(novo, v, lado) is None):
                        locais = [e for e in locais if e != "juntar_vizinha"]   # sem vizinha da mesma gravação: nem conta como tentada
                    achou = False
                    for est in locais if v is not None and v["fonte"] in envs else []:
                        usados.setdefault(a, []).append(est)
                        ponto, extra = {}, None
                        if est == "pausa" and x.get("alheia"):
                            # item b: a ponta sai de cima da fala alheia, só onde a régua da conferência passa
                            env, off = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0))
                            dial = (lambda _lado, _c: True) if varias and x["alheia"].get("outra") else None
                            c = AV.sair_da_alheia(env, x.get("onde"), x["alheia"], pals.get(v["fonte"]), off, dialogo=dial,
                                                  ini_peca=float(v["s0"]) - off)
                            if c is not None:                 # a ponta entra na peça: aparo exato (`aparar_ponta`), depois dos cortes
                                aparar.append((v["id"], lado, round(c + off, 3)))
                                achou = True
                                break
                        elif est == "fim_medido" and lado == "s1":
                            novo_s1 = fim_medido(novo, v, x)
                            if novo_s1 is not None:
                                ponto = {"s1": novo_s1}
                        elif est == "juntar_vizinha":
                            viz = vizinha_da_mesma_fonte(novo, v, lado)
                            if viz is not None:
                                ponto = {lado: viz}
                        elif est == "pausa":
                            f, motivos = validar_pela_conferencia(novo, forcar_cortes(novo, [x], envs, offs, pals), envs, offs, pals)
                            fora += motivos
                            ponto = {k: y for k, y in (f.get(v["id"]) or {}).items() if k == lado}
                        elif est == "recuo_limpo":
                            f, _ = recuar_limpo(novo, [x], envs, offs, pals)
                            ponto = {k: y for k, y in (f.get(v["id"]) or {}).items() if k == lado}
                        elif est == "estender_limpo" and lado == "s1":
                            # fecho da onda 8: ponta com fala alheia não se conserta andando para a frente (mais fala alheia)
                            r = ({"recusa": "a ponta leva fala de outra pessoa: estender só levaria mais"} if x.get("alheia")
                                 else estender_limpo(novo, v, ouvido, fontes))
                            if r and r.get("recusa"):
                                fora.append(f"{v['id']} (estender): {r['recusa']}")
                            elif r:
                                ponto, extra = {"s1": r["s1"]}, ("estender", r)
                        elif est == "outra_fala":
                            r = outra_tomada(novo, v, ouvido)
                            if r:
                                ponto, extra = {"s0": r["s0"], "s1": r["s1"]}, ("tomada", r)
                        if not ponto:
                            continue
                        leva = _traz_alheia(v, ponto, ouvido, limpa=bool(x.get("alheia"))) if extra is None else None
                        if leva:
                            fora.append(f"{v['id']} ({est}): {leva}")
                            continue
                        forcar.setdefault(v["id"], {}).update(ponto)
                        if extra:
                            pos.append((v["id"], extra))
                        achou = True
                        break
                    if achou:
                        continue
                    if not manual and v is not None and not diretor_ja and SAIDA_TIRAR not in tent:
                        # 17/12 (onda 10, frente C; p_03f1398673 v26-v28): toda saída local desta ponta já foi tentada (nesta volta
                        # ou na anterior, `repetidos`) e o defeito sobrou. Repetir não adianta e o diretor pago tende a devolver o
                        # mesmo trecho (C03 ~126 s «gestão»: v27 igual à v26): a PRÓXIMA saída, tirar a peça e emendar na fala
                        # seguinte, entra NESTA volta quando o roteiro fecha sem ela (`pode_tirar`; a retirada vai em qa.riscos).
                        # Sem poder tirar (gancho, fecho, bloco forte...), o diretor ainda tem a vez, como antes.
                        ok_t, porque = pode_tirar(novo, v)
                        if ok_t:
                            usados.setdefault(a, []).append(SAIDA_TIRAR)
                            if v["id"] not in tirar:
                                tirar.append(v["id"])
                            continue
                        nao_tira[a] = porque
                    if manual or v is None:
                        sem_ponto.append(a)
                    elif not diretor_ja:
                        ao_diretor.append(a)
                    elif SAIDA_TIRAR not in tent:
                        ok_t, porque = pode_tirar(novo, v, diretor_ja=True)
                        if ok_t:                             # 22/12 (revisão): só é saída gasta quando a peça sai; a recusa anotada fechava
                            usados.setdefault(a, []).append(SAIDA_TIRAR)        # a volta final, que tiraria a fala, e o filme parava no dono
                            if v["id"] not in tirar:
                                tirar.append(v["id"])
                        else:
                            sem_ponto.append(a)
                            dono_decide.append(a)
                            nao_tira[a] = porque
                    else:
                        sem_ponto.append(a)
                        dono_decide.append(a)
                    if a in sem_ponto and a not in mem["esgotados"]:
                        mem["esgotados"] = sorted(set(mem["esgotados"]) | {a})
                if fora or sem_ponto or ao_diretor:
                    DIAGNOSTICO["fala_cortada_regua"] = "; ".join(
                        fora[:6] + [f"{a}: sem ponto que passe em todas as réguas da conferência (nem na pausa, nem recuando, nem "
                                    "estendendo, nem em outra tomada)" + (f"; não dá para tirar: {nao_tira[a]}" if a in nao_tira else "")
                                    + ": o diretor troca o trecho" for a in ao_diretor[:6]]
                        + [f"{a}: sem saída que não dependa do dono" + (f" (não dá para tirar: {nao_tira[a]})" if a in nao_tira else
                                                                          " (o diretor já trocou e o trecho voltou)") for a in sem_ponto[:6]])
                if ao_diretor:
                    # 16/12 (onda 8, item d): trecho sem saída local cede a volta INTEIRA ao diretor. Montar esta versão com o trecho
                    # ainda barrando gastaria uma das 3 tentativas no portão e o teto chegaria antes de o diretor trocar o trecho.
                    # Sem "feitos" a direção de correção roda (direcao._conserto_local) e refaz o resto pelo resolvedor.
                    DIAGNOSTICO["cede_ao_diretor"] = (f"{', '.join(ao_diretor[:6])}: sem saída local; o conserto não gasta a tentativa e "
                                                      "o diretor troca o trecho nesta volta")
                    return copy.deepcopy(edl), [], sorted(set(restantes) | {"fala_cortada"})
                if sem_ponto:
                    restantes.append("fala_cortada")     # o que ficou sem ponto continua barrando (antes o conserto parcial calava)
                    if set(sem_ponto) == set(dono_decide):
                        com_o_dono.add("fala_cortada")      # onda 9: o diretor já trocou; agora é decisão do dono
                if not forcar and not tirar and not aparar:
                    ids = {v["id"] for v in novo.get("voz") or []}
                    DIAGNOSTICO["fala_cortada"] = (f"nenhuma pausa achada: {len(probs)} problema(s), {sum(1 for x in probs if x.get('id') in ids)} "
                                                   f"com peça no EDL, fontes ouvidas {sorted(envs)}, palavras {sum(len(x) for x in pals.values())}")
            except Exception as e:  # noqa: BLE001 - sem ouvir a fonte, a fala cortada volta para a direção
                DIAGNOSTICO["fala_cortada"] = f"não ouvi as fontes ({type(e).__name__}: {str(e)[:160]})"
                forcar, pos, tirar, aparar = {}, [], [], []
        else:
            DIAGNOSTICO["fala_cortada"] = "sem as fontes"
        if forcar:
            from motor.etapas.montagem import cortes as C
            antes_pontas = {q["id"]: (q.get("fonte"), float(q["s0"]), float(q["s1"])) for q in novo.get("voz") or [] if q.get("id") in forcar}
            try:
                for vid, (tipo, r) in pos:
                    if tipo == "tomada":
                        _mover_para_tomada(novo, vid, r)
                rel = C.ajustar_edl(novo, fontes, cfg, forcar_marca=True, forcar=forcar)
            except Exception as e:  # noqa: BLE001 - a fala volta para a direção; os outros consertos ficam
                rel = {"motivo": f"{type(e).__name__}: {str(e)[:160]}"}
            if rel.get("estado") == "ajustado":
                _limpar_legenda(novo)
                como = {vid: tipo for vid, (tipo, _) in pos}
                for vid, pts in forcar.items():              # 17/12 (onda 12): a ponta consertada vale para a próxima direção
                    if vid in antes_pontas:
                        f0, a0, a1 = antes_pontas[vid]
                        for lado, sx in pts.items():
                            registrar_ponta(novo, f0, a0, a1, lado, sx, como.get(vid) or "conserto")
                lex_leg = None
                if pos:
                    from motor.etapas.qa import legenda_palavras as _LP
                    lex_leg = _LP.corpus(_LP.palavras_das_fontes(novo, fontes))
                for vid, (tipo, r) in pos:                    # a legenda e o texto acompanham a fala que andou ou trocou de tomada
                    vn = next((q for q in novo.get("voz") or [] if q.get("id") == vid), None)
                    if vn is None:
                        continue
                    palavras = " ".join(t for t in (_palavra_limpa(w[2]) for w in r["palavras"]) if t)
                    _legenda_da_peca(novo, vn, r["palavras"], trocar=tipo == "tomada", lex=lex_leg)
                    vn["texto"] = palavras if tipo == "tomada" else f"{vn.get('texto') or ''} {palavras}".strip()
                feitos += [f"{i}: " + " e ".join(("fim" if k == "s1" else "começo") + f" em {float(x):.2f} s" for k, x in sorted(forcar[i].items(),
                           key=lambda kv: kv[0] != "s0")).replace(".", ",") + {
                               "estender": " (a fala segue até o fim de frase limpo; a legenda acompanha)",
                               "tomada": " (outra tomada da mesma fala, com as pontas limpas)"}.get(como.get(i), " (pausa que passa na régua da conferência)")
                           for i in sorted(forcar)]
            else:
                DIAGNOSTICO["fala_cortada"] = f"o ajuste dos cortes não fechou ({rel.get('estado')}: {str(rel.get('motivo') or rel.get('avisos'))[:160]})"
                restantes.append("fala_cortada")
                fc_outro_resto = True
        elif not tirar and not aparar:
            DIAGNOSTICO.setdefault("fala_cortada", f"nenhuma pausa achada para {len(((fc.get('valor') or {}).get('problemas')) or [])} corte(s)")
            restantes.append("fala_cortada")
            # fecho da onda 9 (achado do revisor): quando TODO problema que sobrou é decisão do dono (`com_o_dono`, o diretor já
            # trocou o trecho), esta é a mesma sobra, não outra: antes este ramo apagava a exceção e o conserto cedia a volta ao
            # diretor pago no trecho que ele já tinha trocado (e o apoio mudo pela regra fixa se perdia)
            if "fala_cortada" not in com_o_dono:
                fc_outro_resto = True
        for vid, lado, ponto_s in aparar:                     # item b: a ponta sai de cima da fala de outra pessoa
            va = next((q for q in novo.get("voz") or [] if q.get("id") == vid), None)
            antes_a = (va.get("fonte"), float(va["s0"]), float(va["s1"])) if va else None
            try:
                tirou = aparar_ponta(novo, vid, lado, ponto_s)
            except StopIteration:
                tirou = 0.0
            if tirou > 0 and antes_a:
                registrar_ponta(novo, *antes_a, lado, ponto_s, "firme")
            if tirou > 0:
                feitos.append((f"{vid}: {'começo' if lado == 's0' else 'fim'} em {ponto_s:.2f} s, fora da fala de outra pessoa "
                               f"({tirou:.2f} s a menos; ponto que passa na régua da conferência)").replace(".", ",").replace(f"{vid.replace('.', ',')}:", f"{vid}:"))
            else:
                restantes.append("fala_cortada")
                fc_outro_resto = True
        for vid in tirar:                                     # depois dos cortes: o trecho sem saída sai (o roteiro fecha sem ele)
            vn = next((q for q in novo.get("voz") or [] if q.get("id") == vid), None)
            if vn is not None and pode_tirar(novo, vn, diretor_ja=True)[0]:      # quem pôs em `tirar` já julgou a vez do diretor
                registrar_tirado(novo, vn)                    # 17/12 (onda 12): a próxima direção não devolve o trecho tirado
                nota = tirar_trecho(novo, vn)
                feitos.append(nota)
                # fecho da onda 8 (achado do revisor): a retirada fica dita onde o dono e a conferência leem (riscos da versão)
                risco = (f"um trecho de fala saiu do filme no conserto («{str(vn.get('texto') or '')[:60]}»): não havia corte limpo nem "
                         "outra tomada; se fizer falta, peça de volta")
                qa_n = novo.setdefault("qa", {})
                qa_n["riscos"] = [r for r in qa_n.get("riscos") or [] if r != risco] + [risco]
            else:
                restantes.append("fala_cortada")
                fc_outro_resto = True
    if "zona_segura" in barram:                              # texto fora da zona segura
        nota_zs = consertar_zona_segura(novo, barram["zona_segura"].get("valor"))
        if nota_zs:
            feitos.extend(nota_zs)
        else:
            restantes.append("zona_segura")
    if "olho_ia" in barram:                                  # 21/12: o recorte da pessoa falhou (título atrás, fundo, transição)
        notas_oi, motivo_oi = consertar_recorte(novo, barram["olho_ia"].get("valor"))
        feitos.extend(notas_oi)
        if motivo_oi:
            DIAGNOSTICO["olho_ia"] = motivo_oi
            restantes.append("olho_ia")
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
    rm = barram.get("regra_memoria")
    if rm:
        falhas = set(((rm.get("valor") or {}) if isinstance(rm.get("valor"), dict) else {}).get("falhas") or [])
        if falhas and falhas <= {"c_arroba_fecho"}:
            nl = logo_no_fecho(novo)
            feitos += nl
            if not nl and not any("@" in str((m.get("props") or {})) for m in novo.get("motion") or [] if m.get("id") == "fecho"):
                restantes.append("regra_memoria")
        else:
            restantes.append("regra_memoria")
            DIAGNOSTICO["regra_memoria"] = f"regras da memória que só o diretor refaz: {', '.join(sorted(falhas)) or 'sem detalhe'}"
    pa = barram.get("pedido_atendido")
    if pa:
        # 17/12 (onda 11, A2): item do conceito do pedido que não está no filme (a janela que vira tela, as palavras do microfone):
        # o conserto põe o efeito que falta num plano de fala ou reforça o que o olho não viu, antes de voltar ao diretor. Os itens
        # do pedido antigo (logo, @, música, formato) seguem indo ao diretor, como antes.
        val = pa.get("valor") if isinstance(pa.get("valor"), dict) else {}
        velhos = [x for x in val.get("itens") or [] if isinstance(x, dict) and x.get("estado") == "nao_atendido"]
        if any(x.get("item") in ("com_logo", "com_arroba") for x in velhos):
            feitos += logo_no_fecho(novo)            # 19/12 (prova 12): logo e @ no fecho sem diretor
            from motor import pedido as PED
            velhos = [x for x in velhos if not (x.get("item") in ("com_logo", "com_arroba")
                                                and PED.atende({"id": x.get("item")}, novo) is True)]
        notas, falta = consertar_itens_pedido(novo, val.get("conceito") or [], fontes)
        feitos += notas
        conceito_falhou = any(isinstance(y, dict) and y.get("estado") == "nao_atendido" for y in val.get("conceito") or [])
        if velhos or falta or (conceito_falhou and not notas):
            restantes.append("pedido_atendido")
            partes = ([f"itens do pedido que só o diretor refaz: {', '.join(str(x.get('texto') or x.get('item')) for x in velhos[:4])}"]
                      if velhos else []) + falta[:4]
            DIAGNOSTICO["pedido_atendido"] = "; ".join(partes) or "nenhum item do conceito com conserto local"
    qp = barram.get("quadros_pretos")
    if qp:
        notas, falta = cobrir_buracos(novo)
        feitos += notas
        if falta or not notas:
            restantes.append("quadros_pretos")
            DIAGNOSTICO["quadros_pretos"] = (f"buraco sem plano que o plano vizinho não cobre: {falta}" if falta
                                             else "preto com plano por cima (cena escura ou render): vai para o diretor")
    tcu = barram.get("tela_cor_unica")
    if tcu:
        # 22/12 (açougue v14): a transição gráfica que deixou a tela de uma cor só sai do filme, sem diretor
        from motor.etapas import conserto_transicao as _CT
        notas, falta = _CT.consertar_tela_cor_unica(novo, tcu.get("valor"))
        feitos += notas
        if falta or not notas:
            restantes.append("tela_cor_unica")
            DIAGNOSTICO["tela_cor_unica"] = "; ".join(falta[:3]) or "o relatório não diz que trecho ficou de uma cor só"
    # 17/12 (onda 12, prova do filme 1 v36; regra do dono: "defeito conhecido se resolve no próprio filme, sem rodadas"): as
    # falhas de imagem, legenda, cor e som de fundo (CONSERTOS_IMAGEM) são consertadas TODAS na mesma volta, barrando ou só
    # avisando, desde que o conserto rode (algo barrou) e o que barra fora delas tenha sido consertado aqui. Antes: estabilização
    # e voz natural só agiam quando a própria checagem barrava, a legenda só pegava carona e cor_medida não tinha conserto (ia ao
    # diretor pago, que escolheu outro corte de fala e desfez o conserto da fala: v37). Sobrando o que barra sem conserto local,
    # a versão não sai (o diretor assume com a fala travada) e os avisos ficam para a volta em que a versão sair.
    falhas_img = {c["id"]: c for c in (qa or {}).get("checagens") or [] if not c.get("ok") and c.get("id") in CONSERTOS_IMAGEM}
    dono_ja = com_o_dono - ({"fala_cortada"} if fc_outro_resto else set())
    sobra_que_barra = set() if manual else (set(restantes) - set(CONSERTOS_IMAGEM)) - dono_ja
    if falhas_img and (not barram or sobra_que_barra):
        DIAGNOSTICO["avisos"] = ("falhas de imagem e som de fundo ficam para a volta em que a versão sair: " + ", ".join(sorted(falhas_img))
                                 + (f" (ainda barra sem conserto local: {', '.join(sorted(sobra_que_barra))})" if sobra_que_barra else ""))
        restantes += [k for k in falhas_img if k in barram]
        falhas_img = {}
    for cid, fn in (("estab_borda", lambda c: reestabilizar(novo, c.get("valor") or {}, aviso=not c.get("bloqueia"))),
                    ("legenda_contraste", lambda c: ajustar_contraste(novo, c.get("valor") or {})),
                    ("legenda_sobre_rosto", lambda c: afastar_legenda_do_rosto(novo, c.get("valor") or [])),
                    ("cor_medida", lambda c: compensar_saturacao(novo, c.get("valor") or [])),
                    ("voz_natural", lambda c: casar_tom_sala(novo, c.get("valor") or {}, fontes))):
        ch = falhas_img.get(cid)
        if not ch:
            continue
        try:
            notas, motivo = fn(ch)
        except Exception as e:  # noqa: BLE001 - um conserto de imagem que quebra não derruba os outros
            notas, motivo = [], f"o conserto quebrou ({type(e).__name__}: {str(e)[:120]})"
        feitos += notas
        if motivo:
            DIAGNOSTICO[cid] = motivo
        if cid in barram and not notas:
            restantes.append(cid)
    if travada and feitos:
        # a lista de voz desta volta é a da tentativa anterior (nenhum conserto de imagem mexe nela): fica dito na linhagem, e a
        # direção, se ainda for chamada, recebe a fala travada (direcao.rodar)
        novo.setdefault("origem", {})["fala_travada"] = {"de": sorted(barram), "voz": assinatura_voz(edl)}
    # 09/12: o texto sai de cima do rosto por medida, a cada montagem (montagem/rostos.py); descer a legenda às cegas aqui brigava com
    # ele. 15/12: o que sobra DEPOIS da montagem (medido no filme pronto) vira y_trechos do plano, que rostos.py mantém
    restantes = sorted(set(restantes))
    if fc_outro_resto:
        com_o_dono.discard("fala_cortada")
    if manual:
        com_o_dono |= set(restantes)            # corte escrito à mão: o diretor nunca refaz (direcao._direcao_protegida)
    if feitos and set(restantes) - com_o_dono:
        # 16/12 (onda 9): conserto PARCIAL não vira versão. Toda saída local já foi tentada NESTA volta (as das checagens acima rodam
        # todas de uma vez), então o que sobrou barraria a versão nova com certeza e gastaria uma tentativa (v16 -> v17: o P38
        # ressincronizado virou versão com P24 e P31 ainda fora de sincronia, e a v17 barrou na mesma checagem). A volta inteira vai
        # ao diretor com o porquê; o EDL volta como entrou (a direção de correção refaz o resto pelo resolvedor).
        # Exceção: o que sobra SÓ por decisão do dono (o diretor já trocou o trecho e ele voltou; `com_o_dono`) não volta ao diretor
        # (devolveria o mesmo trecho): a versão com o resto consertado segue e o portão para e pergunta ao dono numa frase.
        porque = "; ".join(f"{k}: {DIAGNOSTICO[k]}" for k in restantes if DIAGNOSTICO.get(k)) or "sem saída local"
        DIAGNOSTICO["cede_ao_diretor"] = (f"{', '.join(restantes)} sem saída local ({porque[:400]}); o conserto não monta uma versão que "
                                          f"barraria de novo e cede a volta ao diretor (o que tinha conserto: {'; '.join(feitos)[:300]})")
        return copy.deepcopy(edl), [], restantes
    if usados or mem["tentou"]:
        gravar_memoria(novo, mem, usados)        # 16/12 (onda 7): a próxima volta escala a partir daqui
    if nao_confirma and not barram and not feitos and not restantes:
        # 16/12 (onda 8, item c): TUDO que barrava foi medido de novo e a régua de hoje não confirma (relatório de régua antiga).
        # O filme não muda; a versão volta ao portão e à conferência de hoje como está, sem chamar o diretor pago. A nota vai nos
        # riscos da versão (fora da origem, para a direção de correção aceitar o EDL como versão nova) e isso só acontece uma vez
        # por checagem na linhagem (origem.conserto_regua): se barrar de novo, o relatório é fresco e o conserto age nele.
        nota = ("conferência anterior feita com régua antiga (" + ", ".join(nao_confirma) + " não se confirmam na régua de hoje): "
                "versão conferida de novo sem mudar o filme")
        qa_n = novo.setdefault("qa", {})
        qa_n["riscos"] = [r for r in qa_n.get("riscos") or [] if not str(r).startswith("conferência anterior feita com régua antiga")] + [nota]
        feitos.append("nada a consertar: " + "; ".join(fora_regua[:4]) + " (a versão volta à conferência de hoje como está)")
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
PONTO_CHIP = (255, 26, 26)                                      # o ponto final do chip (`--mk-ponto` do kit)


def _schema_legenda_aceita(campo: str) -> bool:
    """O contrato do EDL (packages/schemas/edl.schema.json) aceita `legendas.<campo>`? (legendas tem additionalProperties false)"""
    import json

    from motor import config
    try:
        sc = json.loads((config.SCHEMAS / "edl.schema.json").read_text(encoding="utf-8"))
        return campo in (((sc.get("properties") or {}).get("legendas") or {}).get("properties") or {})
    except Exception:  # noqa: BLE001
        return False


# 17/12 (onda 12, filme 1 v36: palavra-chave vermelha [255,26,26] sobre fundo claro, 1,4 a 3,5:1): nem o vermelho nem o âmbar
# chegam a 4,5:1 em fundo claro. A palavra-chave ganha uma cor ESCURA da casa (vinho, grafite) que a montagem usa só nas páginas
# em que a cor do filme não lê (`origem.paleta_destaque`: montagem/rostos.decidir_destaque escolhe por página, no fundo medido).
PALETA_CONTRASTE = (("vermelho", "#E5231B"), ("ambar", "#F5B84D"), ("vinho", "#7A0F0B"), ("grafite", "#1C1C1C"))
Y_ACIMA_DO_CHIP = 0.46        # centro do bloco da legenda tirado de cima do chip (a placa do chip fica de ~0,68 para baixo)


def _hex_rgb(hx: str) -> tuple[int, int, int]:
    h = str(hx).lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def cor_que_le(fundos_rgb: list, minimo: float | None = None) -> tuple[str, str, float]:
    """(nome, #hex, pior razão) da primeira cor de PALETA_CONTRASTE que lê em TODOS os fundos medidos (RGB) com `minimo`
    (o da conferência); nenhuma: a de maior pior razão."""
    from motor.etapas.qa.legenda_contraste import MINIMO, razao
    minimo = MINIMO if minimo is None else minimo
    pior = {nome: min(razao(list(_hex_rgb(hx))[::-1], list(f)[::-1]) for f in fundos_rgb) for nome, hx in PALETA_CONTRASTE}
    for nome, hx in PALETA_CONTRASTE:
        if pior[nome] >= minimo:
            return nome, hx, round(pior[nome], 2)
    nome, hx = max(PALETA_CONTRASTE, key=lambda c: pior[c[0]])
    return nome, hx, round(pior[nome], 2)


def tirar_legenda_do_chip(edl: dict, baixas: list) -> list[str]:
    """17/12 (onda 12): a amostra de pouco contraste "com chip na faixa" (a placa do chip dentro da faixa da legenda): a legenda
    sobe para cima do chip SÓ enquanto ele está no ar (`legendas.y_trechos`), o chip fica onde está. -> notas."""
    leg = edl.get("legendas") or {}
    if not str(leg.get("modelo") or "legenda").startswith("legenda"):      # 21/12 (prova 18): a adesivo e a padrão também
        return []
    ts = [float(b["t"]) for b in baixas if isinstance(b, dict) and b.get("t") is not None
          and any("chip" in str(j) for j in b.get("junto") or [])]
    if not ts:
        return []
    chips = [m for m in edl.get("motion") or [] if "chip" in str(m.get("modelo") or "")
             and any(float(m["de"]) <= t < float(m["ate"]) for t in ts)]
    trechos = [list(x) for x in leg.get("y_trechos") or []]
    y_base = float(leg.get("y", 0.62 if leg.get("modelo") != "legenda_cinema" else 0.72))
    notas = []
    for m in chips:
        a, b = round(float(m["de"]), 3), round(float(m["ate"]), 3)
        y_ant = next((float(x[2]) for x in trechos if float(x[0]) <= (a + b) / 2 < float(x[1])), y_base)
        # 21/12 (prova 14): só está resolvido quando um trecho acima do chip cobre o chip INTEIRO; um trecho estreito no meio dele
        # (o alinhamento aos cortes encolheu o 2,40-5,00 para 3,34-4,02) deixava a legenda em cima do chip nas pontas
        if any(float(x[0]) <= a + 0.06 and float(x[1]) >= b - 0.06 and float(x[2]) <= Y_ACIMA_DO_CHIP for x in trechos):
            continue
        trechos = [x for x in trechos if not (float(x[0]) < b and float(x[1]) > a)] + [[a, b, Y_ACIMA_DO_CHIP]]
        notas.append(f"legenda sobe para cima do chip enquanto ele está no ar ({a:.2f}-{b:.2f} s): altura {y_ant:.2f} -> "
                     f"{Y_ACIMA_DO_CHIP:.2f}".replace(".", ","))
    if notas:
        leg["y_trechos"] = sorted(trechos)
        edl["legendas"] = leg
    return notas


def tirar_legenda_do_titulo(edl: dict, baixas: list) -> tuple[list[dict], list[str]]:
    """22/12 (batida de loja, filme 1 v11: «Você tem 60 segundos» 2,8:1 «com gancho na faixa»): a amostra de pouco contraste em que
    o TÍTULO está na faixa da legenda (letra branca sobre letra branca). Não era caso de contorno nem de diretor: a legenda espera
    o título sair (as palavras que começam com ele na tela saem). -> (amostras resolvidas, notas)."""
    leg = edl.get("legendas") or {}
    pal = leg.get("palavras")
    if not isinstance(pal, list):
        return [], []
    from motor.etapas.montagem import texto_caixas as _TC
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    y_base = float(leg.get("y", 0.62 if leg.get("modelo") != "legenda_cinema" else 0.72))

    def y_em(t: float) -> float:
        return next((float(x[2]) for x in leg.get("y_trechos") or [] if float(x[0]) <= t < float(x[1])), y_base)

    feitas, notas = [], []
    for m in [m for m in edl.get("motion") or [] if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")
              and (m.get("props") or {}).get("linhas")]:
        de, ate = float(m.get("de") or 0), float(m.get("ate") or 0)
        cx = _TC.caixa_gancho(m.get("props") or {}, W, H)
        # (revisão) «junto» só diz que o título está no ar naquele instante. A culpa é dele quando a caixa do título cruza a
        # faixa da legenda (a mesma faixa de y ± 12% da altura que a conferência mede)
        minhas = [b for b in baixas if isinstance(b, dict) and b.get("t") is not None and de - 0.05 <= float(b["t"]) <= ate + 0.05
                  and any("gancho" in str(j) for j in b.get("junto") or [])
                  and cx[1] < (y_em(float(b["t"])) + 0.12) * H and cx[3] > (y_em(float(b["t"])) - 0.12) * H]
        if not minhas:
            continue
        fica = [w for w in pal if not (de - 0.05 <= float(w[0]) < ate)]
        if len(fica) < len(pal):                           # (revisão) só resolve a amostra quando alguma palavra saiu
            notas.append(f"legenda sai de cima do título enquanto ele está na tela ({de:.2f}-{ate:.2f} s): {len(pal) - len(fica)} palavra(s)".replace(".", ","))
            pal = fica
            feitas += minhas
    if notas:
        edl["legendas"] = {**leg, "palavras": pal}
    return feitas, notas


NOTA_COR_DESTAQUE = "palavra-chave deixa de usar a cor que não lê nem com contorno"


def trocar_cor_fraca(edl: dict, baixas: list[dict]) -> tuple[list[dict], str | None]:
    """As amostras baixas cuja letra é uma cor FRACA da paleta do destaque (razão contra o próprio contorno abaixo de
    rostos.CONTORNO_MIN) usada com contorno (`origem.texto_rosto.destaque.trechos`), num filme montado com a régua antiga da
    escolha. Marca `origem.destaque_remontado` com a régua de hoje (uma vez: sem laço) e garante uma cor forte na paleta.
    -> (amostras resolvidas pela montagem nova, nota) ou ([], None)."""
    from motor.etapas.montagem import rostos as _RO
    o = edl.get("origem") or {}
    if o.get("destaque_remontado") == _RO.REGUA_DESTAQUE:
        return [], None
    rel = (o.get("texto_rosto") or {}).get("destaque") or {}
    if rel.get("regua") == _RO.REGUA_DESTAQUE:
        return [], None                                   # já montado com a regra de hoje: remontar não muda a escolha
    pal = _RO.paleta_destaque(edl)
    fracas = [hx for _n, hx in pal if _RO.contorno_de(hx)[1] < _RO.CONTORNO_MIN]
    if not fracas:
        return [], None
    perto = lambda letra, hx: max(abs(int(x) - int(y)) for x, y in zip(letra, _hex_rgb(hx))) <= 40   # noqa: E731
    trechos = [t for t in rel.get("trechos") or [] if isinstance(t, (list, tuple)) and len(t) >= 4]

    def com_contorno(b):
        hx = next((h for h in fracas if perto(b["letra"], h)), None)
        if not hx:
            return False
        t = float(b.get("t") or 0.0)                      # sem os trechos da montagem não há prova do contorno: não é deste conserto
        return any(float(de) - 0.15 <= t <= float(ate) + 0.15 and str(cor).upper() == hx.upper() and cont
                   for de, ate, cor, cont in (x[:4] for x in trechos))
    troca = [b for b in baixas if b.get("letra") and com_contorno(b)]
    if not troca:
        return [], None
    o = edl.setdefault("origem", {})
    o["destaque_remontado"] = _RO.REGUA_DESTAQUE
    fortes = [hx for _n, hx in pal if hx not in fracas]
    extra = ""
    if not fortes:
        o["paleta_destaque"] = [hx for _n, hx in pal] + [dict(PALETA_CONTRASTE)["ambar"]]
        extra = "; a paleta ganha o âmbar"
    pior = min(float(b.get("razao") or 0.0) for b in troca)
    return troca, (f"{NOTA_COR_DESTAQUE} ({len(troca)} amostra(s), pior {pior:.1f}:1".replace(".", ",")
                   + f"): a montagem nova escolhe, por página, a cor que lê contra o contorno{extra}")


def ajustar_contraste(edl: dict, valor: dict) -> tuple[list[str], str | None]:
    """Legenda com pouco contraste (legenda_contraste, com a cor da letra e do fundo de cada amostra baixa), sem apagar nada:
    1. a tinta que falha é a palavra-chave (vermelho ou âmbar) e a outra cor da chave lê melhor no MESMO fundo medido: troca
       `legendas.corChave` (só a cinética tem as duas cores);
    2. 17/12 (onda 12): a chave que ainda fica abaixo de 4,5:1 ganha a cor escura da casa que lê em todos os fundos medidos
       (`origem.paleta_destaque` = [a cor do filme, a escura]: a montagem escolhe por página, no fundo de cada uma);
    3. 17/12 (onda 12): a amostra "com chip na faixa" tira a legenda de cima do chip enquanto ele está no ar (`tirar_legenda_do_chip`);
    4. a letra que falha é a branca (ou a troca não resolve): contorno escuro (`legendas.contorno`), quando o contrato da
       legenda tiver o campo; sem ele, o motivo diz o que falta. -> (notas, motivo do que ficou)."""
    from motor.etapas.qa.legenda_contraste import MINIMO, razao
    leg = edl.get("legendas") or {}
    baixas_todas = [b for b in (valor or {}).get("baixas") or [] if isinstance(b, dict)]
    baixas = [b for b in baixas_todas if b.get("letra") and b.get("fundo")]
    if not baixas and not baixas_todas:
        return [], "sem as amostras baixas no relatório"
    bgr = lambda rgb: list(rgb)[::-1]                                    # noqa: E731 - razao() recebe BGR
    eh = lambda letra, cor: max(abs(int(x) - int(y)) for x, y in zip(letra, cor)) <= 40   # noqa: E731
    no_chip = [b for b in baixas_todas if any("chip" in str(j) for j in b.get("junto") or [])]
    # 23/12: com o chip na faixa, a tinta da cor do ponto dele é o ponto, não a palavra-chave: não troca a cor da legenda
    do_ponto = [b for b in no_chip if b.get("letra") and max(abs(int(x) - y) for x, y in zip(b["letra"], PONTO_CHIP)) <= 8]
    chave = [b for b in baixas if b not in do_ponto and (eh(b["letra"], VERMELHO_CHAVE) or eh(b["letra"], AMBAR_CHAVE))]
    resto = [b for b in baixas if b not in chave and b not in no_chip]
    notas, motivos = [], []
    # 0. 21/12 (açougue do Super Kal, v8: vermelho com contorno preto media 4,48:1 e 2,0:1 sobre a carne; o conserto trocava
    # `corChave`, que a montagem não lê quando a peça tem paleta própria, e o filme parava com pergunta ao dono): a tinta que
    # falha é uma cor da paleta que não lê nem contra o próprio contorno. A montagem de hoje não a escolhe mais com contorno
    # (rostos.escolher_cor_destaque): montar de novo resolve. Uma vez por régua; paleta só de cores fracas ganha o âmbar.
    troca, nota0 = trocar_cor_fraca(edl, [b for b in baixas if b not in do_ponto])
    if troca:
        notas.append(nota0)
        baixas = [b for b in baixas if b not in troca]
        baixas_todas = [b for b in baixas_todas if b not in troca]
        chave = [b for b in chave if b not in troca]
        no_chip = [b for b in no_chip if b not in troca]
        resto = [b for b in resto if b not in troca]
    do_titulo, notas_tit = tirar_legenda_do_titulo(edl, baixas_todas)
    if do_titulo:
        notas += notas_tit
        baixas = [b for b in baixas if b not in do_titulo]
        baixas_todas = [b for b in baixas_todas if b not in do_titulo]
        chave = [b for b in chave if b not in do_titulo]
        no_chip = [b for b in no_chip if b not in do_titulo]
        resto = [b for b in resto if b not in do_titulo]
    n_antes = len(notas)
    notas += tirar_legenda_do_chip(edl, no_chip)
    leg = edl.get("legendas") or leg
    if no_chip and len(notas) == n_antes:
        resto += [b for b in no_chip if b in baixas and b not in chave]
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
    if chave:
        # 2. a cor escura que lê em todos os fundos medidos da chave, usada pela montagem só onde a do filme não lê
        filme = (leg.get("corChave") if leg.get("modelo") == "legenda_cinetica" else None) or "vermelho"
        hx_filme = dict(PALETA_CONTRASTE).get(filme, "#E5231B")
        piores = min(razao(bgr(_hex_rgb(hx_filme)), bgr(b["fundo"])) for b in chave)
        if piores < MINIMO:
            nome, hx, pior = cor_que_le([b["fundo"] for b in chave])
            if hx != hx_filme and pior > piores + 0.2:
                o = edl.setdefault("origem", {})
                # revisão da onda 12: a paleta da peça continua inteira (a do modelo, com o âmbar que lê no fundo escuro, ou a
                # marca do cliente), e a escura entra no FIM: a montagem só chega nela na página em que nenhuma outra lê
                from motor.etapas.montagem import rostos as _RO
                pal = [c for c in o.get("paleta_destaque") or [] if isinstance(c, str)] or [h for _n, h in _RO.paleta_destaque(edl)]
                if hx not in pal:
                    o["paleta_destaque"] = pal + [hx]
                    notas.append(f"palavra-chave ganha {nome} ({hx}) nas páginas em que {filme} não lê: pior contraste {piores:.1f}:1 -> "
                                 f"{pior:.1f}:1 nos fundos medidos".replace(".", ","))
                    if pior >= MINIMO:
                        resto = [b for b in resto if b not in chave]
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


ONDA_AVISO_PX = 8.0          # 17/12 (onda 12): como aviso (a checagem não barra), só a ondulação que passa disto (a régua mede
ESTAB_ZOOM_AVISO_MIN = 1.04  # também quem se mexe em cena) e com o recorte mínimo que esconde o tremor medido, a partir de 1,04


def reestabilizar(edl: dict, valor: dict, aviso: bool = False) -> tuple[list[str], str | None]:
    """Plano que a conferência estab_borda acusou (borda que não é da fonte, ou ondulação acima do limiar) vai pela
    estabilização guardada: `estab: "sim"` e `estab_zoom` fixo (vai pelo LK, com a guarda de montagem/planos.guarda_lk: suavização
    mais forte se ainda ondula e só translação se o giro amostraria fora da imagem, nunca borda). Sem zoom fixo, ESTAB_ZOOM_CONSERTO;
    com zoom fixo, um passo a mais de margem (até ESTAB_ZOOM_MAX). O take contínuo inteiro leva o mesmo zoom. Nada sai do filme.
    22/12: a conferência nova diz, por plano, se a montagem já mediu e escolheu a melhor saída (`melhor_medida`). Já escolheu: refazer
    dá o mesmo clipe (e fechar o quadro só perderia imagem), fica como está. Ainda não (filme de antes): o plano que ondula é
    refeito com a estabilização que mede e escolhe (`estab_v`), sem zoom fixo. O gesto de quem grava (`gesto`) não é ondulação.
    -> (notas, motivo do que ficou)."""
    lim = valor.get("limiares") or {}
    onda, escala = float(lim.get("onda_px", 2.0)), float(lim.get("escala_px", 3.0))
    por_id = {p["id"]: p for p in edl.get("planos") or []}
    from motor.etapas.qa import estab_borda as EB
    notas, sem, feitos, melhores = [], [], set(), []
    for it in valor.get("planos") or []:
        on = it.get("ondulacao") or {}
        on = EB.que_vale(on)
        borda = it.get("borda")
        ondula = float(on.get("tremor_px") or 0) > onda or float(on.get("escala_px") or 0) > escala
        if aviso and not borda and max(float(on.get("tremor_px") or 0), float(on.get("escala_px") or 0)) < ONDA_AVISO_PX:
            ondula = False
        if not borda and not ondula:
            continue
        p = por_id.get(it.get("plano"))
        if p is None or p["id"] in feitos:
            continue
        if not borda and it.get("melhor_medida") is not None:
            if it["melhor_medida"] or p.get("estab_v"):
                melhores.append(p["id"])
                continue
            p["estab"], p["estab_v"] = "sim", "e9"             # montagem/planos.ESTAB_MEDIDA
            feitos.add(p["id"])
            px = max(float(on.get("tremor_px") or 0), float(on.get("escala_px") or 0))
            notas.append(f"{p['id']}: estabilização refeita seguindo o fundo, com a melhor saída medida (ondulando {px:.1f} px)".replace(".", ","))
            continue
        atual = p.get("estab_zoom")
        novo = ESTAB_ZOOM_CONSERTO if not atual else round(min(ESTAB_ZOOM_MAX, float(atual) + ESTAB_ZOOM_PASSO), 2)
        if aviso and not atual:
            novo = ESTAB_ZOOM_AVISO_MIN               # aviso: o recorte mínimo (a borda de 4 px pede ~1,01; o tremor medido, o dele)
        # 17/12 (onda 12, filme 1 v36: ondulando 30,6 a 71,8 px): o recorte mínimo que ESCONDE o tremor medido (a correção anda
        # até o tremor para cada lado: 1 + 2 x px / 1080), arredondado para cima; o passo fixo de antes ficava aquém do tremor
        # grande e a volta seguinte barrava de novo. O take contínuo inteiro leva o maior zoom pedido entre os planos dele.
        px = max(float(on.get("tremor_px") or 0), float(on.get("escala_px") or 0)) if ondula else 0.0
        precisa = math.ceil((1.0 + 2.0 * px / 1080.0) * 100 - 1e-6) / 100 if px else 0.0
        novo = round(min(ESTAB_ZOOM_MAX, max(novo, precisa)), 2)
        if atual and novo <= float(atual) + 1e-6:
            sem.append(p["id"])
            continue
        cadeia = _cadeia_do_take(list(por_id.values()), p)
        novo = round(max([novo] + [float(q.get("estab_zoom") or 0) for q in cadeia if q["id"] in feitos]), 2)
        for q in cadeia:
            q["estab"], q["estab_zoom"] = "sim", novo
            feitos.add(q["id"])
        porque = ("borda " + "/".join(borda.get("lados") or [])) if borda else f"ondulando {px:.1f} px"
        if precisa > ESTAB_ZOOM_MAX:
            porque += f"; o tremor pediria {precisa:.2f}, fica no máximo da estabilização"
        ids = ", ".join(q["id"] for q in cadeia)
        notas.append(f"{ids}: reestabilizado com recorte mínimo e guarda (zoom fixo {novo:.2f}; {porque})".replace(".", ","))
    sem_reg = [i for i in valor.get("sem_registro") or [] if i in por_id and i not in feitos
               and por_id[i].get("estab", "auto") == "auto"]
    if sem_reg:
        # 17/12 (onda 12): plano do cache sem registro de estabilização não passa mais sem medir: a montagem refaz o clipe
        # "auto" listado em `origem.medir_estab` (montagem/planos.refazer_sem_registro), grava o registro e a conferência mede
        o = edl.setdefault("origem", {})
        o[MEDIR_ESTAB] = sorted(set(o.get(MEDIR_ESTAB) or []) | set(sem_reg))[:60]
        notas.append(f"{NOTA_MEDIR_ESTAB} em {len(sem_reg)} plano(s) do cache sem registro ({', '.join(sem_reg[:6])}): a montagem "
                     "refaz, estabiliza e a conferência mede")
    motivo = "; ".join(x for x in (
        f"já no zoom máximo da estabilização ({ESTAB_ZOOM_MAX:.2f}) sem sair do aviso: {', '.join(sem)}" if sem else "",
        f"já é a melhor saída medida pela montagem (a gravação é assim): {', '.join(melhores)}" if melhores else "") if x) or None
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


MISTURA_EMENDA_PASSO = 0.15     # 17/12 (onda 12): quanto a limpeza da peça mais ruidosa sobe numa emenda com salto de fundo
MISTURA_EMENDA_MAX = 0.95       # revisão: limpeza moderada (regra do dono), nunca a voz 100% processada


def casar_emendas(edl: dict, saltos: list) -> list[str]:
    """17/12 (onda 12, filme 1 v36: "fundo muda de nível entre trechos em 3 pontos: 23,5 s (10 dB), 26,5 s (12 dB), 31,2 s
    (9 dB)"): nível casado nas emendas. Em cada salto, a peça de fundo MAIS ALTO (o `de` é a peça que acaba, o `para` a que
    começa) ganha mais limpeza de voz (mistura fixa, sem a escolha automática por fonte): o fundo dela desce até perto do da
    vizinha, e a cama constante de tom de sala (`casar_tom_sala`) cobre o resto. Nenhuma peça muda de tempo. -> notas."""
    vozes = sorted(edl.get("voz") or [], key=lambda v: float(v["t0"]))
    notas, feitas = [], set()
    for sx in saltos:
        try:
            t, de, para = float(sx["t"]), float(sx["de"]), float(sx["para"])
        except (KeyError, TypeError, ValueError):
            continue
        q = next((v for v in vozes if abs(float(v["t0"]) - t) <= 0.06), None)
        if q is None:
            continue
        p_ = next((v for v in reversed(vozes) if float(v["t1"]) <= float(q["t0"]) + 0.06 and v is not q), None)
        alvo = q if para > de else p_
        if alvo is None or alvo.get("id") in feitas:
            continue
        lz = dict(alvo.get("limpeza") or {})
        atual = float(lz.get("mistura", 0.8) or 0.8)
        novo = round(min(MISTURA_EMENDA_MAX, atual + MISTURA_EMENDA_PASSO), 2)
        if novo <= atual + 1e-6:
            continue
        lz.update(mistura=novo, auto=False)
        alvo["limpeza"] = lz
        feitas.add(alvo.get("id"))
        notas.append(f"{alvo['id']}: limpeza da voz sobe de {atual:.2f} para {novo:.2f} na emenda de {t:.1f} s (o fundo dela estava "
                     f"{abs(para - de):.0f} dB acima do da vizinha)".replace(".", ","))
    return notas


def casar_tom_sala(edl: dict, valor: dict, fontes=None) -> tuple[list[str], str | None]:
    """voz_natural acusou o fundo sumindo entre os trechos (buraco) ou mudando de nível (salto): a cama de tom de sala sobe a
    diferença medida (a conta é em dB relativos: vale em qualquer ganho do master), até TETO_TOM_SALA_DB. Sem tom de sala no EDL,
    procura um trecho sem fala nas fontes (`_buscar_tom_sala`). A montagem já casa a cama com o fundo da voz a cada mix
    (montagem/mix.casar_cama); isto é o passo a mais quando a conferência ainda ouve o buraco. 17/12 (onda 12): e, nos saltos,
    o nível casado nas emendas (`casar_emendas`), na mesma volta. -> (notas, motivo)."""
    buracos = [b for b in valor.get("buracos") or [] if b.get("piso_db") is not None and b.get("vao_db") is not None]
    saltos = [s for s in valor.get("saltos") or [] if s.get("de") is not None and s.get("para") is not None]
    if not buracos and not saltos and not valor.get("silencio_digital"):
        return [], "o aviso não é de fundo que some ou salta (bombeamento é da limpeza da voz, não da cama)"
    emendas = casar_emendas(edl, saltos) if saltos else []
    falta = max([float(b["piso_db"]) - float(b["vao_db"]) for b in buracos] + [abs(float(s["para"]) - float(s["de"])) - 3.0 for s in saltos]
                + [0.0])
    ts = edl.get("tom_sala")
    if not ts:
        novo = _buscar_tom_sala(edl, fontes)
        if not novo:
            return emendas, (None if emendas else
                             "sem tom de sala no EDL e nenhum trecho sem fala nas fontes: a montagem faz a cama do fundo da própria voz")
        edl["tom_sala"] = novo
        return [f"tom de sala novo de {novo['fonte']} {novo['s0']:.2f}-{novo['s1']:.2f} s, difuso (o fundo não some entre os trechos)"
                .replace(".", ",")] + emendas, None
    db = float(ts.get("db", -48))
    alvo = round(min(TETO_TOM_SALA_DB, db + falta), 1)
    if alvo <= db + 0.5:
        return emendas, (None if emendas else (f"o tom de sala já está no teto ({TETO_TOM_SALA_DB:.0f} dB)" if db >= TETO_TOM_SALA_DB - 0.5
                                               else "a diferença medida é menor que 0,5 dB"))
    ts["db"] = alvo
    return [f"tom de sala sobe de {db:.1f} para {alvo:.1f} dB (o fundo caía {falta:.1f} dB entre os trechos)".replace(".", ",")] + emendas, None


# ================================================================== 16/12 (onda 8): as sobras do portão e do áudio da onda 7
# (c) O relatório pode ter sido feito com uma régua ANTIGA (Super Kal v8 e v9: `fala_cortada` «muito» pela régua 2 de antes e
#     `tom_sala_sem_voz` 6,8 dB pela modulação de antes; as duas réguas foram consertadas no fecho da onda 7 e o conserto, lendo o
#     qa.json velho, ainda mexia no fim da fala e no tom de sala). Antes de agir, `remedir` mede de novo, barato (só o envelope e
#     as palavras da fonte, sem montar nem transcrever), com as funções de HOJE da conferência; o conserto só age no que ela confirma.
# (d) Antes de "precisa de você", o editor tenta sozinho o que não depende do dono: além da pausa e do recuo limpo, estender a fala
#     até o próximo fim de frase limpo (com a legenda e o texto acompanhando), trocar por outra tomada da mesma fala e, depois de o
#     diretor ter tido a chance de trocar o trecho, tirar o trecho quando o roteiro fecha sem ele. E o teto de 3 tentativas não
#     chega antes do diretor: trecho sem saída local cede a volta inteira ao diretor em vez de gastar a tentativa.
# 17/12 (prova do filme 1, p_03f1398673 v30/v31): «gestão» (C03 126,58 s) e a peça seguinte «A pessoa...» (C03 127,27 s) são a
# MESMA gravação com 0,7 s entre elas; a fala segue até 127,18 s (som que a transcrição não pegou) e nenhuma régua de pausa acha
# corte. Juntar as duas (a ponta vai até a peça vizinha da mesma fonte) tira o corte de dentro da fala, sem perder roteiro.
JUNTAR_MAX_S = 1.2
# 17/12 (prova 3 do filme 1, v39): a direção nova terminou o bloco em «gestão» (sem peça vizinha para juntar). O portão MEDE onde a
# fala acaba ("a fala continua depois do corte em 126.81 s, até 127.18 s"): o fim vai até lá + FIM_MEDIDO_FOLGA_S, se for perto.
FIM_MEDIDO_MAX_S = 1.0
FIM_MEDIDO_FOLGA_S = 0.12
SAIDAS_LOCAIS = ("pausa", "recuo_limpo", "estender_limpo", "outra_fala", "juntar_vizinha", "fim_medido")   # sem custo e sem perder roteiro: todas na MESMA volta
SAIDA_DIRETOR = "trocar_trecho_diretor"
SAIDA_TIRAR = "tirar_trecho"               # 17/12 (onda 10): na mesma volta em que as saídas locais falham (antes do diretor), se pode_tirar
ESTENDER_LIMPO_MAX_S = 6.0                 # a fala anda no máximo isto até o próximo fim de frase limpo
OUTRA_FALA_MIN = 0.85                      # semelhança mínima do texto da outra tomada
TIRAR_MAX_FRACAO = 0.25                    # o trecho tirado não passa de um quarto do filme
TIRAR_MIN_FALAS = 3                        # e o filme fica com pelo menos isto de falas
# funções de bloco que o roteiro não dispensa. Fecho da onda 8 (achado do revisor): a virada e o clímax entram na lista, e o
# bloco forte (intensidade 4 ou 5) que ficaria SEM NENHUMA fala também não sai sozinho (Super Kal: a B6.0.0, a única fala do
# bloco de prova, saía e o filme pulava de «quer dar um alô» para «quanto a gente pode um falar pro outro»): aí o dono decide.
NAO_TIRAR = frozenset({"gancho", "convite", "fecho", "cta", "chamada", "oferta", "virada", "climax", "clímax"})
TIRAR_BLOCO_FORTE = 4                      # intensidade a partir da qual o bloco não pode ficar sem fala por decisão do conserto
TOL_JANELA = 0.05                          # s: o plano em sincronia nasce até isto antes da peça (arredondamento)
RECONFERIDO = "reconferido"                # origem.conserto_regua[RECONFERIDO]: o que já voltou à conferência sem mexer (uma vez só)
REMEDIVEIS = ("fala_cortada", "voz_externa", "tom_sala_sem_voz")


class _Ouvido:
    """O mínimo de `qa.Conferencia` que as funções de medida da conferência pedem (fontes, áudio da fonte com cache, memo)."""

    def __init__(self, edl: dict, fontes, cfg=None):
        self.edl, self.fontes, self.cfg, self.memo, self._audio = edl, fontes, cfg, {}, {}
        self._fonte: dict = {}

    def audio_fonte(self, fid: str, sr: int = 16000):
        k = (fid, sr)
        if k not in self._audio:
            from motor.etapas.montagem.comum import ler_audio
            self._audio[k] = (ler_audio(self.fontes.audio(fid), sr=sr, cfg=self.cfg), float(self.fontes.offset(fid)))
        return self._audio[k]

    def assinador(self):
        """A assinatura de voz da conferência (`falante.Assinador`), uma vez; sem o modelo neste motor: None."""
        if "assinador" not in self.memo:
            try:
                from motor.etapas.falante import Assinador
                a = Assinador(self.cfg)
                self.memo["assinador"] = a if getattr(a, "disponivel", False) else None
            except Exception:  # noqa: BLE001 - sem o modelo de voz ficam a altura da voz e as marcas do resolvedor
                self.memo["assinador"] = None
        return self.memo["assinador"]

    def fonte(self, fid: str):
        """(envelope da conferência, offset, palavras da fonte, áudio a 16 kHz) ou None quando a fonte não se lê."""
        if fid not in self._fonte:
            try:
                from motor import audio_fala as AF
                from motor.etapas import audio_vales as AV
                from motor.etapas.montagem import cortes as C
                x, off = self.audio_fonte(fid, AV.SR)
                self._fonte[fid] = (AV.envelope(x, AV.SR, vad=AF.contrato_onda6(self.edl)), off, C.palavras(self.fontes, fid), x)
            except Exception:  # noqa: BLE001 - fonte que não se lê não é medida de novo (o conserto age como antes)
                self._fonte[fid] = None
        return self._fonte[fid]


def outra_pessoa_marcada(edl: dict, v: dict, lado: str) -> str | None:
    """A fala colada na ponta `lado` da peça `v` foi MEDIDA como de outra pessoa quando o filme foi resolvido? O resolvedor grava
    em `origem.cortes_vale.outras` ({"fala", "ponta"}; onda 8) e, nos EDLs de antes, só no aviso em texto («fala F03.10: diálogo:
    a fala colada antes é de outra pessoa (assinatura 0.01 ...)»). Vale em máquina sem o modelo de voz. -> a prova, ou None."""
    o = edl.get("origem") or {}
    fala = v.get("fala")
    if not fala:
        return None
    for m in ((o.get("cortes_vale") or {}).get("outras") or []):
        if isinstance(m, dict) and m.get("fala") == fala and m.get("ponta") == lado:
            return str(m.get("motivo") or "outra pessoa medida pelo resolvedor")
    onde = "antes" if lado == "inicio" else "depois"
    marca = f"fala {fala}: diálogo: a fala colada {onde} é de outra pessoa"
    return next((str(a) for a in o.get("avisos") or [] if str(a).startswith(marca)), None)


def alheias_da_peca(edl: dict, v: dict, ouvido: _Ouvido, assinador=None) -> dict:
    """16/12 (onda 8, item b): as bordas da peça `v` que levam fala que não é dela (`audio_vales.bordas_alheias`: palavras da
    fonte fora do texto da peça, com fala no som), cada uma com a prova de que é de OUTRA pessoa: "outra" = a medida da
    conferência (`qa.fala_cortada.outra_pessoa`: assinatura de voz ou altura da voz, a peça contra o trecho alheio) ou a marca
    do resolvedor (`outra_pessoa_marcada`); sem prova, "outra" fica None (a mesma pessoa emendando a frase não é defeito de voz
    de fora: só observação). Peça sem texto ou fonte que não se lê: {}."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    f = ouvido.fonte(v["fonte"]) if v.get("texto") else None
    if f is None or not f[2]:
        return {}
    env, off, pal, x = f
    s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
    out = {}
    for lado, al in AV.bordas_alheias(env, pal, s0, s1, v.get("texto"), off).items():
        a, b = al["s"]
        dono = (max(s0, float(al["limite"])), min(s1, float(al["limite"]) + FC.TRECHO_MAX_S)) if lado == "inicio" else \
            (max(s0, float(al["limite"]) - FC.TRECHO_MAX_S), min(s1, float(al["limite"])))
        try:
            eh, quem = FC.outra_pessoa(VE._trecho(x, AV.SR, dono[0] - off, dono[1] - off), VE._trecho(x, AV.SR, a - off, b - off), AV.SR, assinador)
        except Exception:  # noqa: BLE001 - sem medir, vale a marca do resolvedor
            eh, quem = None, "sem como comparar as vozes"
        marca = outra_pessoa_marcada(edl, v, lado)
        out[lado] = {**al, "outra": (quem if eh else marca) if (eh or marca) else None, "medida": quem}
    return out


def remedir(edl: dict, barram: dict, fontes, cfg=None, ouvido: _Ouvido | None = None) -> dict:
    """(c) Mede de novo, com a régua ATUAL da conferência, o que o relatório diz que barra, sem montar nem transcrever:
    - fala_cortada: cada ponta do relatório, no EDL de agora: fim pelas réguas 1 a 4 (`audio_vales.motivos_do_fim`, a régua 4
      pessimista: a palavra não será ouvida no mix), começo pela régua 1 (`inicio_passa`); fala alheia na borda (item b) pela
      mesma régua do portão. Ponta que a régua de hoje não reprova NÃO se confirma;
    - voz_externa: a conversa no som direto de cada apoio (`audio_vales.conversa_no_som_direto`, a régua 1b);
    - tom_sala_sem_voz: o tom cruza fala? tem conversa na origem (`qa.tom_sala_sem_voz.conversa_na_origem`, a função da
      conferência)? o tom difuso refeito (`mix.tom_de_sala`) tem sílaba (`qa.modulacao_silaba` > 2,5 dB)? O tom não difuso é
      julgado por transcrição do stem: não dá para medir barato, fica como confirmado.
    -> {id: {"confirma": bool | None (não medido), "problemas"/"apoios": o que se confirmou, "fora": [o que não, com o porquê]}}.
    Sem as fontes ou com medida que quebra: a checagem fica de fora do resultado (o conserto age como antes)."""
    out: dict = {}
    if fontes is None:
        return out
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    ouv = ouvido or _Ouvido(edl, fontes, cfg)
    fc = barram.get("fala_cortada")
    if fc and isinstance(fc.get("valor"), dict):
        vz = {v["id"]: v for v in edl.get("voz") or []}
        sem_fim, sem_ini = FC.emendas(edl.get("voz") or [])
        conf, fora = [], []
        for pr in (x for x in fc["valor"].get("problemas") or [] if isinstance(x, dict)):
            v = vz.get(pr.get("id"))
            f = ouv.fonte(v["fonte"]) if v else None
            if v is None or f is None:
                conf.append(pr)                               # peça que mudou de id ou fonte que não se lê: age como antes
                continue
            env, off, pal, _ = f
            fim = pr.get("onde") == "fim"
            s = FC.fim_na_fonte(v) if fim else float(v["s0"])
            try:
                # fecho da onda 8 (achado do revisor): a MESMA medida do portão, com a assinatura de voz (antes media sem ela e
                # dava «passa na régua de hoje» numa ponta que o portão tinha acabado de segurar pela assinatura)
                al = alheias_da_peca(edl, v, ouv, ouv.assinador()).get("fim" if fim else "inicio")
                ral = pr.get("alheia") if isinstance(pr.get("alheia"), dict) else None
                if al and not al.get("outra") and ral and ral.get("outra"):
                    al = {**al, "outra": ral["outra"]}       # as palavras alheias continuam na ponta: vale a prova que o relatório mediu
                if fim:
                    mots = [m["motivo"] for m in AV.motivos_do_fim(env, s - off, pal, off)] if v["id"] not in sem_fim else []
                else:
                    ok_i, mot_i = AV.inicio_passa(env, s - off)
                    mots = [mot_i] if not ok_i and v["id"] not in sem_ini else []
            except Exception:  # noqa: BLE001 - sem medir: age como antes
                conf.append(pr)
                continue
            if mots or (al and al.get("outra")):
                # o `s` do relatório fica (é o nome do alvo na memória: `alvo_fala`); só a fala alheia medida agora entra
                conf.append({**pr, **({"alheia": al} if al and al.get("outra") else {})})
            else:
                fora.append(f"{pr.get('id')} {'fim' if fim else 'começo'} em {s:.2f} s (fonte {v['fonte']}): passa na régua de hoje "
                            f"(o relatório dizia: {str(pr.get('motivo') or '')[:90]})")
        out["fala_cortada"] = {"confirma": bool(conf), "problemas": conf, "fora": fora}
    ve = barram.get("voz_externa")
    if ve and isinstance(ve.get("valor"), dict):
        achados = [a for a in ve["valor"].get("achados") or [] if isinstance(a, dict)]
        bases = {_base_plano(a.get("id")) for a in achados if a.get("tipo") == "som_direto"}
        outros = [a for a in achados if a.get("tipo") != "som_direto"] or ve["valor"].get("nao_verificados")
        apoios, fora, medidos = set(), [], set()
        pisos: dict = {}
        for p in edl.get("planos") or []:
            b = _base_plano(p["id"])
            if b not in bases:
                continue
            if p.get("som_direto_db") is None:
                medidos.add(b)
                continue
            f = ouv.fonte(p["fonte"])
            if f is None:
                apoios.add(b)                                  # sem medir: fica como o relatório disse
                continue
            _, off, _, x = f
            try:
                if p["fonte"] not in pisos:
                    pisos[p["fonte"]] = AV.piso_f0(x)
                dur = (float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)
                medidos.add(b)
                if AV.conversa_no_som_direto(x, pisos[p["fonte"]], float(p["s0"]) - off, dur):
                    apoios.add(b)
            except Exception:  # noqa: BLE001
                apoios.add(b)
        fora = [f"som direto do apoio {b}: sem conversa na régua de hoje (ou já entra mudo)" for b in sorted(medidos - apoios)]
        out["voz_externa"] = {"confirma": bool(apoios or outros), "apoios": sorted(apoios), "medidos": sorted(medidos & apoios), "fora": fora}
    ts_ = barram.get("tom_sala_sem_voz")
    if ts_:
        ts = edl.get("tom_sala")
        try:
            if not ts:
                out["tom_sala_sem_voz"] = {"confirma": False, "fora": ["o EDL já está sem tom de sala"]}
            elif any(v["fonte"] == ts["fonte"] and float(v["s0"]) < float(ts["s1"]) and float(v["s1"]) > float(ts["s0"]) for v in edl.get("voz") or []):
                out["tom_sala_sem_voz"] = {"confirma": True, "porque": "o tom de sala cruza uma fala usada"}
            else:
                from motor.etapas.qa import tom_sala_sem_voz as TS
                origem = TS.conversa_na_origem(ouv, ts)
                if origem:
                    out["tom_sala_sem_voz"] = {"confirma": True, "porque": "conversa no trecho de origem do tom de sala"}
                elif ts.get("difuso"):
                    from motor.etapas import qa as QA
                    from motor.etapas.montagem import mix as MX
                    from motor.etapas.montagem.comum import SR
                    amb, _ = MX.tom_de_sala(edl, fontes, int(round(min(float(edl.get("duracao") or 20.0), 30.0) * SR)), cfg)
                    mod = QA.modulacao_silaba(amb, SR)
                    out["tom_sala_sem_voz"] = ({"confirma": True, "porque": f"modulação de sílaba {mod:.1f} dB no tom refeito"} if mod > 2.5 else
                                               {"confirma": False, "fora": [f"tom de sala difuso de {ts['fonte']} {float(ts['s0']):.2f}-{float(ts['s1']):.2f} s: "
                                                                            f"modulação de sílaba {mod:.1f} dB na régua de hoje (limite 2,5), sem conversa na origem"]})
        except Exception:  # noqa: BLE001 - sem medir: age como antes
            out.pop("tom_sala_sem_voz", None)
    return out


# palavra que abre uma oração nova (conjunção, marcador de conversa): a pausa ANTES dela é fim de oração, não o meio de uma
ABRE_ORACAO = frozenset("e mas entao ai porque pois agora olha ne ou so tipo bom enfim tambem".split())
PAUSA_DE_ORACAO_S = 0.4


def fins_de_frase(fontes, fid: str) -> list[float]:
    """Onde uma fala pode acabar sem ficar pela metade, pela transcrição da fonte (tempo da fonte), em ordem: o fim de cada
    segmento, de cada palavra com ponto final, exclamação, interrogação ou reticências, e de cada palavra seguida de uma pausa de
    PAUSA_DE_ORACAO_S ou mais ANTES de uma palavra que abre oração nova (ABRE_ORACAO: «...um grande empresário | e uma pessoa»).
    A pausa no meio da oração («...que a gente tem | de coração», 0,7 s na C03 real) não entra: a fala ficaria pela metade."""
    import json
    import pathlib

    from motor.etapas import audio_vales as AV
    try:
        ana = json.loads((pathlib.Path(fontes.audio(fid)).parent / "analise.json").read_text(encoding="utf-8"))
        out = set()
        todas = []
        for s in ana["transcricao"]["segmentos"]:
            pal = [p for p in s.get("palavras") or [] if str(p[2]).strip()]
            out.add(float(pal[-1][1]) if pal else float(s["e"]))
            out |= {float(p[1]) for p in pal if str(p[2]).strip()[-1:] in ".!?…"}
            todas += pal
        todas.sort(key=lambda p: float(p[0]))
        for a, b in zip(todas, todas[1:]):
            if float(b[0]) - float(a[1]) >= PAUSA_DE_ORACAO_S and (AV._tok(b[2]) or [""])[0] in ABRE_ORACAO:
                out.add(float(a[1]))
        return sorted(out)
    except Exception:  # noqa: BLE001 - sem a análise ao lado do áudio não há fim de frase conhecido
        return []


def _mesma_voz(peca, cont, sr: int, assinador=None) -> tuple[bool, str]:
    """Quem continua falando (`cont`) é a mesma pessoa da peça (`peca`)? Com a assinatura de voz da conferência (os dois trechos
    com 0,45 s ou mais), ela decide sozinha (cosseno >= 0,42 = a mesma). Sem o modelo, a medida conservadora da conferência
    (`qa.fala_cortada.outra_pessoa`): altura da voz 20% ou mais longe conta como outra pessoa e a fala NÃO anda por cima.
    (Medido na C03 real: a mesma pessoa, animada, vai de 132 a 177 Hz; só a altura da voz não separa isso de outra pessoa.)"""
    import numpy as np

    from motor.etapas.qa import fala_cortada as FC
    if assinador is not None and getattr(assinador, "disponivel", False) and min(len(peca), len(cont)) >= FC.OUTRA_MIN_S * sr:
        ea, eb = assinador.assinar(peca, sr, minimo=FC.OUTRA_MIN_S), assinador.assinar(cont, sr, minimo=FC.OUTRA_MIN_S)
        if ea is not None and eb is not None:
            cos = float(np.dot(ea, eb) / (np.linalg.norm(ea) * np.linalg.norm(eb) + 1e-9))
            return cos >= FC.OUTRA_COS, f"assinatura {cos:.2f}"
    eh, quem = FC.outra_pessoa(peca, cont, sr, None)
    return eh is not True, quem


def fim_medido(edl: dict, v: dict, problema: dict) -> float | None:
    """O fim da peça pode ir até onde a conferência MEDIU que a fala acaba ("... até 127.18 s")? Só quando é perto
    (FIM_MEDIDO_MAX_S), a mesma pessoa continua (o motivo diz) e não entra na peça seguinte da mesma fonte. -> novo s1 ou None."""
    import re as _re
    mot = str(problema.get("motivo") or "")
    if problema.get("onde") != "fim" or "mesma pessoa continuando" not in mot:
        return None
    m = _re.search(r"até (\d+(?:\.\d+)?) s", mot)
    if not m:
        return None
    fim = float(m.group(1)) + FIM_MEDIDO_FOLGA_S
    s1 = float(v["s1"])
    if not (s1 < fim <= s1 + FIM_MEDIDO_MAX_S):
        return None
    for q in edl.get("voz") or []:
        if q is not v and q.get("fonte") == v.get("fonte") and float(q["s0"]) > float(v["s0"]) and float(q["s0"]) < fim + 0.05:
            return None
    return round(fim, 3)


def vizinha_da_mesma_fonte(edl: dict, v: dict, lado: str) -> float | None:
    """A ponta `lado` ("s1" fim, "s0" começo) da peça `v` pode encostar na peça vizinha NO FILME (a seguinte para o fim, a anterior
    para o começo) que é da MESMA fonte e continua a gravação logo ali (0 < lacuna <= JUNTAR_MAX_S na fonte)? -> o ponto da fonte
    (o começo da seguinte ou o fim da anterior) ou None. Juntar = a fala corre sem corte de uma peça para a outra."""
    vozes = sorted((q for q in edl.get("voz") or [] if q is not v), key=lambda q: float(q["t0"]))
    if lado == "s1":
        viz = next((q for q in vozes if abs(float(q["t0"]) - float(v["t1"])) <= 0.12), None)
        if viz is None or viz.get("fonte") != v.get("fonte"):
            return None
        g = float(viz["s0"]) - float(v["s1"])
        return round(float(viz["s0"]), 4) if 0 < g <= JUNTAR_MAX_S else None
    viz = next((q for q in reversed(vozes) if abs(float(q["t1"]) - float(v["t0"])) <= 0.12), None)
    if viz is None or viz.get("fonte") != v.get("fonte"):
        return None
    g = float(v["s0"]) - float(viz["s1"])
    return round(float(viz["s1"]), 4) if 0 < g <= JUNTAR_MAX_S else None


def estender_limpo(edl: dict, v: dict, ouvido: _Ouvido, fontes, assinador=None) -> dict | None:
    """(d) Saída "estender_limpo" do FIM: a fala segue até o próximo fim de FRASE (`fins_de_frase`) em que o corte passa em todas
    as réguas da conferência sem voz ativa (`audio_vales.fim_passa` + `medir_corte`), até ESTENDER_LIMPO_MAX_S, sem entrar na
    peça seguinte da mesma fonte e só se quem continua falando for a mesma pessoa (`_mesma_voz`). Super Kal: «...que eu estimo
    muito» (C03 44 s) segue até «...e um grande empresário» (49,16 s). -> {"s1" (tempo da fonte), "palavras": [as que entram],
    "quem"}; None sem fim limpo; {"recusa": motivo} quando há fim limpo e quem continua não é (ou não se prova) a mesma pessoa."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    f = ouvido.fonte(v["fonte"])
    if f is None or not f[2]:
        return None
    env, off, pal, x = f
    assinador = assinador if assinador is not None else ouvido.assinador()
    s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
    # 16/12 (fecho da onda 8, achado do revisor): a fala NÃO anda quando o fim dela já é (ou encosta em) fala de outra pessoa.
    # Antes a continuação era comparada com a cauda da peça, que no defeito é a própria fala alheia («a mesma pessoa
    # continuando»), e as palavras alheias entravam no texto e na legenda: a régua ficava cega e o portão liberava.
    marca = outra_pessoa_marcada(edl, v, "fim")
    if marca:
        return {"recusa": f"a fala que vem depois é de outra pessoa pela medida do resolvedor ({str(marca)[:90]})"}
    al_fim = AV.bordas_alheias(env, pal, s0, s1, v.get("texto"), off).get("fim") if v.get("texto") else None
    if al_fim:
        return {"recusa": f"a peça já termina levando «{al_fim['palavras'][:50]}», que não é do texto dela"}
    _, prox = _vizinhas(edl, v, off)
    teto = min(s1 + ESTENDER_LIMPO_MAX_S, (prox + off - 0.05) if prox is not None else 1e9, len(env["db"]) * AV.PASSO + off - AV.PASSO)
    for fim in (t for t in fins_de_frase(fontes, v["fonte"]) if s1 + 0.05 < t <= teto):
        for k in range(-2, 36):                              # do fim da palavra menos 20 ms até 350 ms depois, na grade de 10 ms
            c = round(round((fim - off) / AV.PASSO + k) * AV.PASSO, 2)
            if c + off > teto or c + off <= s1 or not AV.fim_passa(env, c, pal, off)[0] or AV.medir_corte(env, c)["ativo"]:
                continue
            novas = [w for w in pal if s1 - 0.02 <= (float(w[0]) + float(w[1])) / 2 < c + off]
            if not novas:
                break
            mesma, quem = _mesma_voz(VE._trecho(x, AV.SR, max(s0, s1 - FC.TRECHO_MAX_S) - off, s1 - off),
                                     VE._trecho(x, AV.SR, float(novas[0][0]) - off, c), AV.SR, assinador)
            if not mesma:
                return {"recusa": f"quem continua até {c + off:.2f} s não é a mesma pessoa pela medida ({quem})"}
            return {"s1": round(c + off, 3), "palavras": novas, "quem": quem}
    return None


def outra_tomada(edl: dict, v: dict, ouvido: _Ouvido) -> dict | None:
    """(d) Saída "outra_fala": a MESMA fala dita de novo na mesma gravação (texto com OUTRA_FALA_MIN ou mais de semelhança), fora
    de qualquer trecho que o filme já usa, com as duas pontas passando nas réguas da conferência e sem fala alheia na borda.
    -> {"s0", "s1" (tempo da fonte), "palavras"} ou None. (Outra gravação fica para o diretor: muda o plano e o enquadre.)"""
    import difflib

    from motor.etapas import audio_vales as AV
    f = ouvido.fonte(v["fonte"])
    T = AV._tok(v.get("texto"))
    if f is None or not f[2] or len(T) < 2:
        return None
    env, off, pal, _ = f
    usados = [(float(o["s0"]), float(o["s1"])) for o in edl.get("voz") or [] if o.get("fonte") == v["fonte"]]
    toks = [(i, t) for i, w in enumerate(pal) for t in AV._tok(w[2])]
    alvo = " ".join(T)
    melhor = None
    for j in range(len(toks)):
        for n in (len(T) - 1, len(T), len(T) + 1):
            if n < 2 or j + n > len(toks):
                continue
            r = difflib.SequenceMatcher(None, " ".join(t for _, t in toks[j:j + n]), alvo).ratio()
            i0, i1 = toks[j][0], toks[j + n - 1][0]
            a, b = float(pal[i0][0]), float(pal[i1][1])
            if r < OUTRA_FALA_MIN or any(a < u1 + 0.3 and b > u0 - 0.3 for u0, u1 in usados):
                continue
            if melhor is None or r > melhor[0]:
                melhor = (r, i0, i1)
    if melhor is None:
        return None
    _, i0, i1 = melhor
    a, b = float(pal[i0][0]), float(pal[i1][1])
    ri = AV.ajustar_inicio(env, a - off - 0.06, teto=a - off + AV.PALAVRA_DENTRO, pal=pal, off=off, estender=False,
                           ant=(float(pal[i0 - 1][1]) - off) if i0 > 0 else None)
    rf = AV.ajustar_fim(env, b - off + 0.09, piso=b - off - AV.PALAVRA_DENTRO, pal=pal, off=off, estender=False,
                        prox=(float(pal[i1 + 1][0]) - off) if i1 + 1 < len(pal) else None)
    if ri["como"] == "colada" or rf["como"] == "colada" or not AV.inicio_passa(env, ri["s"])[0] or not AV.fim_passa(env, rf["s"], pal, off)[0]:
        return None
    s0, s1 = round(ri["s"] + off, 3), round(rf["s"] + off, 3)
    if AV.bordas_alheias(env, pal, s0, s1, v.get("texto"), off):
        return None
    return {"s0": s0, "s1": s1, "palavras": pal[i0:i1 + 1]}


def _palavra_limpa(w) -> str:
    from motor.etapas.resolvedor import _limpa
    t = str(w).strip()
    return _limpa(t) if "$" in t else t.strip(".,;:!?…\"'“”«»()")


def _legenda_da_peca(edl: dict, v: dict, palavras: list, *, trocar: bool, lex: dict | None = None) -> None:
    """A legenda acompanha a fala: as `palavras` da fonte ([s, e, texto, ...], tempo da fonte) entram em `legendas.palavras` no
    tempo do filme da peça `v`. `trocar`: as palavras que a legenda tinha dentro da peça saem antes (outra tomada)."""
    leg = edl.get("legendas") or {}
    if not isinstance(leg.get("palavras"), list):
        return
    vel = float(v.get("vel", 1.0) or 1.0)
    t0, t1 = float(v["t0"]), float(v["t1"])
    base = [w for w in leg["palavras"] if not (trocar and t0 - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= t1 + 0.05)]
    n = max((len(w) for w in leg["palavras"]), default=4)
    # 22/12: a pontuação presa à palavra (5º campo: vírgula ou fim de frase ANTES dela) é regravada com a fala nova da peça; a que
    # vinha antes da primeira palavra da peça continua (é da frase de trás). Só em legenda que já tem o campo (EDL antigo: 4 campos)
    from motor.etapas.resolvedor import _forca_da_pontuacao
    saem = sorted((w for w in leg["palavras"] if not any(w is x for x in base)), key=lambda w: float(w[0]))
    pend = int(saem[0][4] or 0) if saem and len(saem[0]) > 4 else 0
    # 16/12 (onda 9): a mesma régua da legenda do resolvedor (qa/legenda_palavras.py): palavra sem certeza da transcrição não entra
    from motor.etapas.qa import legenda_palavras as LP
    # fecho da onda 9: com o MESMO léxico da conferência (`lex`: as análises das fontes da voz) e os nomes que o resolvedor
    # gravou no EDL (origem.legenda_nomes); sem isso o conserto tirava o que a conferência e o resolvedor aceitam
    palavras, sai = LP.filtrar_peca(LP.juntar_numeros(list(palavras)), fonte=v.get("fonte"), lex=lex, nomes=LP.nomes_do_projeto(edl))
    if sai:
        riscos = edl.setdefault("qa", {}).setdefault("riscos", [])
        riscos += [a for a in LP.avisos(sai, v.get("fonte")) if a not in riscos]
    from motor.etapas import revisao_legenda as RL
    for w in palavras:
        a, b = t0 + (float(w[0]) - float(v["s0"])) / vel, t0 + (float(w[1]) - float(v["s0"])) / vel
        txt = _palavra_limpa(w[2])
        rev = RL.reaplicar(edl, v.get("fonte"), w)     # 21/12: a palavra que a revisão da legenda corrigiu não volta errada
        if rev is not None:
            txt = _palavra_limpa(rev) if rev else ""
        if txt and b > t0 - 0.05 and a < t1 + 0.05:
            nova = [round(max(t0, a), 3), round(min(t1, max(b, a + 0.04)), 3), txt] + ([0] * (n - 3) if n > 3 else [])
            if n > 4:
                nova[4] = pend
            pend = _forca_da_pontuacao(w[2])
            base.append(nova)
        else:
            pend = max(pend, _forca_da_pontuacao(w[2]))
    leg["palavras"] = sorted(base, key=lambda w: float(w[0]))


def _sem_acento_min(t) -> list[str]:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return ["".join(c for c in w if c.isalnum()) for w in "".join(c for c in t if not unicodedata.combining(c)).split()
            if any(c.isalnum() for c in w)]


def _fala_da_tese(edl: dict, v: dict) -> str | None:
    """17/12 (prova do filme 1, p_03f1398673 v30/v31): a raiz tirou «Quem não é visto não é vendido», a frase-tese que o cartão do
    filme mostra. A fala cujo texto aparece escrito numa camada do filme (cartão, palavra na tela, título), no conceito ou nos
    itens do pedido (3 palavras seguidas em comum) nunca sai sozinha. -> onde aparece, ou None."""
    pv = _sem_acento_min(v.get("texto"))
    if len(pv) < 4:
        return None
    quad = {tuple(pv[k:k + 4]) for k in range(len(pv) - 3)}
    for m in edl.get("motion") or []:                 # só o que o filme ESCREVE na tela (cartão, rótulo, palavra): 4 palavras seguidas
        pr = m.get("props") if isinstance(m.get("props"), dict) else {}
        w = _sem_acento_min(" ".join(str(x) for x in pr.values() if isinstance(x, str)))
        if any(tuple(w[k:k + 4]) in quad for k in range(len(w) - 3)):
            return f"camada {m.get('id')}"
    return None


def _efeito_do_nucleo(edl: dict, a: float, b: float, diretor_ja: bool = False) -> str | None:
    """22/12: mora em [a, b) um efeito que o filme não pode perder calado? O do bloco mais intenso (sem a fala dele a piada some) e, fora
    da volta final, a janela que vira tela em qualquer bloco: ela é núcleo do conceito, e quem a põe em outro lugar é o diretor. Na
    volta final a regra é a da produção: sai com o aviso nos riscos."""
    final = diretor_ja or bool((edl.get("origem") or {}).get(VOLTA_FINAL_ORIGEM))
    def forca(x):
        try:
            return int(x.get("intensidade") or 0)
        except (TypeError, ValueError):
            return 0
    topo = max((forca(x) for x in edl.get("blocos") or []), default=0)
    auges = {x.get("id") for x in edl.get("blocos") or [] if topo and forca(x) == topo}
    for it in (edl.get("origem") or {}).get("itens_pedido") or []:
        if not isinstance(it, dict) or it.get("desistido") or not it.get("ref"):
            continue
        if it.get("bloco") not in auges and (final or it.get("efeito") != "janela_tela"):
            continue
        q = it.get("quando") or []
        if len(q) == 2 and None not in q and min(float(q[1]), b) - max(float(q[0]), a) >= 0.5 * (float(q[1]) - float(q[0])) > 0:
            return str(it.get("descricao") or it.get("ref"))[:80]
    return None


def pode_tirar(edl: dict, v: dict, *, diretor_ja: bool = False) -> tuple[bool, str]:
    """(d) "tirar o trecho se o roteiro fecha sem ele": a peça `v` pode sair sem o dono decidir? Só quando: não é a primeira nem a
    última fala do filme (gancho e fecho), o bloco dela não é de função que o roteiro não dispensa (NAO_TIRAR), o filme fica com
    TIRAR_MIN_FALAS ou mais falas, o trecho é no máximo TIRAR_MAX_FRACAO do filme, nenhuma camada de tela cheia ou de logo mora
    nele, e nenhum plano com rampa ou janela é cortado ao meio. `diretor_ja` (22/12): o diretor já teve a vez neste trecho; a janela do
    conceito deixa de segurar a fala, como na volta final (sai com o aviso), e o auge segura sempre. -> (pode, motivo de não poder)."""
    voz = sorted(edl.get("voz") or [], key=lambda x: float(x["t0"]))
    i = next((k for k, x in enumerate(voz) if x.get("id") == v.get("id")), None)
    if i is None:
        return False, "a peça não está mais no filme"
    if i == 0:
        return False, "é a primeira fala do filme (o gancho)"
    if i == len(voz) - 1:
        return False, "é a última fala do filme (o fecho)"
    if len(voz) - 1 < TIRAR_MIN_FALAS:
        return False, f"o filme ficaria com menos de {TIRAR_MIN_FALAS} falas"
    bloco = next((b for b in edl.get("blocos") or [] if b.get("id") == v.get("bloco")), None) or {}
    if str(bloco.get("funcao") or "").lower() in NAO_TIRAR:
        return False, f"é o bloco de {bloco.get('funcao')} do roteiro"
    try:
        forte = int(bloco.get("intensidade") or 0) >= TIRAR_BLOCO_FORTE
    except (TypeError, ValueError):
        forte = False
    if forte and v.get("bloco") and not any(x.get("bloco") == v.get("bloco") and x.get("id") != v.get("id") for x in voz):
        return False, f"é a única fala de um bloco forte do roteiro ({bloco.get('funcao') or 'sem função'}, intensidade {bloco.get('intensidade')})"
    tese = _fala_da_tese(edl, v)
    if tese:
        return False, f"é a frase que o filme mostra ({tese})"
    a, b = float(v["t0"]), float(voz[i + 1]["t0"])
    nucleo = _efeito_do_nucleo(edl, a, b, diretor_ja)
    if nucleo:
        return False, f"é onde acontece a ideia central do filme ({nucleo})"
    dur = float(edl.get("duracao") or 0)
    if dur <= 0 or (b - a) > TIRAR_MAX_FRACAO * dur:
        return False, f"o trecho é mais de {TIRAR_MAX_FRACAO:.0%} do filme"
    try:
        from motor.etapas.qa.zona_segura import TELA_CHEIA
    except Exception:  # noqa: BLE001
        TELA_CHEIA = ()
    for m in edl.get("motion") or []:
        if float(m["de"]) < b and float(m["ate"]) > a:
            pr = m.get("props") if isinstance(m.get("props"), dict) else {}
            # 19/12 (prova 12): a transição gráfica não segura o trecho: ao tirar, ela encolhe e fica na emenda nova (_tirar_janela)
            if m.get("modelo") == "transicao":
                continue
            if m.get("modelo") in TELA_CHEIA or any(pr.get(k) for k in ("logo_cliente", "logo_parceiro", "logo")):
                return False, f"a camada {m.get('id')} ({m.get('modelo')}) mora nesse trecho"
    # 20/12 (prova 13, P34): o plano com rampa ou janela cortado ao meio não segura mais o trecho: fica o pedaço que sobra dele
    return True, ""


def _sem_a_janela(p: dict, a: float, b: float, f, fala_antes: bool, fala_depois: bool, ids: set) -> list[dict]:
    """O plano `p` sem a janela [a, b) do filme (`f` = tempo de antes -> de depois), sempre no relógio da fonte que já tinha
    (`_parte`). `fala_antes`, `fala_depois`: o plano mostra a boca de uma fala que fica daquele lado da janela. Só quem mostra as
    duas é partido em `a` (senão a voz anda e a boca não: 122 de 3.946 aparos em EDLs reais, 23/12). Só a de depois: o plano
    inteiro anda na fonte. Só a de antes, ou nenhuma (apoio): continua corrido e perde o rabo. Nenhum dos dois ganha corte seco."""
    t0, t1 = float(p["t0"]), float(p["t1"])
    if t1 <= a or t0 >= b:
        p["t0"], p["t1"] = f(t0), f(t1)
        return [p]
    antes, depois = max(0.0, a - t0), t1 - b
    partir = fala_antes and fala_depois and min(antes, depois) >= MIN_SOBRA_S - 1e-6      # sobra pequena não vira plano
    so_depois = not partir and depois > 0 and (antes < TOL_JANELA + 1e-9 or fala_depois and (not fala_antes or antes < depois))
    partes = []
    if antes > 0 and not so_depois:
        corrido = depois > 0 and not partir
        q = _parte(p, 0, t0, t1 - (b - a) if corrido else a)
        q.update(id=p["id"], t0=f(t0), t1=f(t1 if corrido else a))
        partes.append(q)
    if so_depois or partir:
        q = _parte(p, 1, b if partes else b - antes, t1, ids=ids)
        q.update(t0=f(a if partes else a - antes), t1=f(t1))
        if not partes:                                         # o clarão do corte é do começo do plano: segue nele
            q["id"] = p["id"]
            for campo in ("flash", "tremor"):
                if p.get(campo):
                    q[campo] = [e for e in p[campo] if float(e[0]) <= 1e-6] + q[campo]
        partes.append(q)
    return partes


def _efeito_num_lado(ef: dict, partes: list[dict]) -> None:
    """O efeito mora num plano só (é rastreado nele). Partido o plano, fica na parte em que passa mais tempo."""
    p = max(partes, key=lambda q: min(float(ef["ate"]), q["t1"]) - max(float(ef["de"]), q["t0"]))
    ef.update(plano=p["id"], de=max(float(ef["de"]), p["t0"]), ate=min(float(ef["ate"]), p["t1"]))


def _tirar_janela(edl: dict, a: float, b: float) -> float:
    """Tira a janela [a, b) da linha do tempo do filme, NO LUGAR e sem distorcer o que fica: o que vem depois anda b - a para
    trás; o plano que termina dentro da janela é aparado, o que começa dentro e segue anda na fonte junto; camadas, efeitos, sons
    e palavras da legenda que moravam só ali saem. (O mapa de tempo de `montagem.cortes.aplicar` interpola entre as pontas das
    peças: serve para ponta que anda dezenas de ms; num corte de segundos ele espremia a legenda de dentro da peça.) -> b - a."""
    from motor.etapas.montagem import cortes as C
    d = b - a

    def f(t: float) -> float:
        t = float(t)
        return round(t if t <= a else (a if t < b else t - d), 4)
    fala_antes, fala_depois = ({pid for v in edl.get("voz") or [] for pid in _planos_em_sincronia(edl, v, *lado)}
                               for lado in ((0.0, a), (b, math.inf)))
    ids = {p["id"] for p in edl.get("planos") or []}
    planos, partidos = [], {}
    for p in edl.get("planos") or []:
        partes = _sem_a_janela(p, a, b, f, p["id"] in fala_antes, p["id"] in fala_depois, ids)
        if len(partes) == 2:
            partidos[p["id"]] = partes
        planos += [q for q in partes if q["t1"] - q["t0"] > 0.02]
    edl["planos"] = planos
    for x in edl.get("voz") or []:
        x["t0"], x["t1"] = f(x["t0"]), f(x["t1"])
    blocos = []
    for bl in edl.get("blocos") or []:
        bl["t0"], bl["t1"] = f(bl["t0"]), f(bl["t1"])
        if bl["t1"] - bl["t0"] > 0.05 or any(x.get("bloco") == bl.get("id") for x in edl.get("voz") or []):
            blocos.append(bl)
    if "blocos" in edl:
        edl["blocos"] = blocos
    motion = []
    for m in edl.get("motion") or []:
        if a <= float(m["de"]) and float(m["ate"]) <= b:
            continue
        m["de"], m["ate"] = f(m["de"]), f(m["ate"])
        for it in ((m.get("props") or {}).get("itens") or []) if isinstance(m.get("props"), dict) else []:
            if isinstance(it, dict) and "t" in it:
                it["t"] = f(it["t"])
        C.remapear_tempos_props(m.get("props") or {}, f)
        if m["ate"] - m["de"] > 0.1:
            motion.append(m)
    if "motion" in edl:
        edl["motion"] = motion
    for it in (edl.get("origem") or {}).get("itens_pedido") or []:   # 18/12 (prova 7): o tempo pedido anda junto com o efeito
        if isinstance(it, dict) and isinstance(it.get("quando"), list) and len(it["quando"]) == 2:
            it["quando"] = [f(it["quando"][0]), f(it["quando"][1])]
    if edl.get("efeitos"):                                    # 17/12 (prova 5): os efeitos-assinatura andam com o filme
        efs = []
        for ef in edl["efeitos"]:
            if a <= float(ef["de"]) and float(ef["ate"]) <= b:
                continue
            ef["de"], ef["ate"] = f(ef["de"]), f(ef["ate"])
            if ef.get("plano") in partidos:
                _efeito_num_lado(ef, partidos[ef["plano"]])
            if ef["ate"] - ef["de"] > 0.3:
                efs.append(ef)
        edl["efeitos"] = efs
    for lista in ("fx", "sfx"):
        if lista in edl:
            edl[lista] = [dict(x, t=f(x["t"])) for x in edl[lista] or [] if not (a <= float(x["t"]) < b)]
    if edl.get("sons_reais"):
        sons = []
        for sr_ in edl["sons_reais"]:
            sr_["t0"], sr_["t1"] = f(sr_["t0"]), f(sr_["t1"])
            if sr_["t1"] - sr_["t0"] > 0.1:
                sons.append(sr_)
        edl["sons_reais"] = sons
    leg = edl.get("legendas") or {}
    if isinstance(leg.get("palavras"), list):
        leg["palavras"] = [[f(w[0]), f(w[1]), *w[2:]] for w in leg["palavras"] if not (a <= (float(w[0]) + float(w[1])) / 2 < b)]
    for campo in ("y_trechos", "aperto_trechos", "vozes", "dialogo"):   # 22/12: o aperto da letra por plano e a voz de trás andam junto
        if isinstance(leg.get(campo), list):
            leg[campo] = [[f(x[0]), f(x[1]), *x[2:]] for x in leg[campo] if f(x[1]) - f(x[0]) > 0.05]
    for lg in (edl.get("qa") or {}).get("logos", []) or []:
        lg["t"] = f(lg["t"])
    tr = edl.get("trilha") or {}
    if isinstance(tr.get("acorde_final"), (int, float)):
        tr["acorde_final"] = f(tr["acorde_final"])
    if tr.get("cala"):                                       # 22/12: o silêncio da música na piada anda com a fala
        tr["cala"] = [[f(x[0]), f(x[1])] for x in tr["cala"] if f(x[1]) - f(x[0]) > 0.3]
    for fx_ in tr.get("faixas") or []:
        fx_["entra_em"] = max(0.0, f(fx_["entra_em"]))
        if isinstance(fx_.get("troca_em"), (int, float)):
            fx_["troca_em"] = f(fx_["troca_em"])
    if tr.get("emendas"):
        tr["emendas"] = [[f(e[0]), *e[1:]] for e in tr["emendas"]]
        if len(tr["emendas"]) == 1 and len(tr["emendas"][0]) > 2 and isinstance(tr["emendas"][0][2], (int, float)):
            tr["emendas"][0][2] = round(max(0.5, float(tr["emendas"][0][2]) - d), 4)
    edl["duracao"] = round(float(edl["duracao"]) - d, 4)
    return d


def _fonte_no_tempo(x: dict, t: float) -> float:
    return float(x["s0"]) + (float(t) - float(x["t0"])) * float(x.get("vel", 1.0) or 1.0)


def _planos_em_sincronia(edl: dict, v: dict, desde: float = 0.0, ate: float = math.inf) -> list[str]:
    """Os planos que mostram a própria fala `v` entre `desde` e `ate` (mesma fonte, a menos de 0,25 s do som dela no meio do
    trecho em comum)."""
    out = []
    for p in edl.get("planos") or []:
        a, b = max(float(p["t0"]), float(v["t0"]), desde), min(float(p["t1"]), float(v["t1"]), ate)
        if p.get("fonte") == v.get("fonte") and b - a > 0.05 and not p.get("rampa") \
                and abs(_fonte_no_tempo(p, (a + b) / 2) - _fonte_no_tempo(v, (a + b) / 2)) < 0.25:
            out.append(p["id"])
    return out


def firmar_ponta(edl: dict, vid: str, lado: str, s: float) -> None:
    """16/12 (fecho da onda 8, achado do revisor): a ponta que saiu de cima de fala de outra pessoa fica FIRME em
    `origem.pontas_firmes` ([{"id", "ponta": "s0"|"s1", "s"}]). O passo de cortes pelo som da montagem e do portão
    (`cortes.ajustar_edl`) não sabe de quem é a fala seguinte: via a frase "pela metade" e devolvia a ponta para cima da fala
    alheia («frase completa até a pausa», B10.0.1 do Super Kal: 56,33 -> 57,13 s). Quem prepara o som (`montagem.audio.
    preparar_som`, a mesma função na montagem e no portão) lê `pontas_firmes` e, se os cortes levarem a ponta para fora, refaz
    os cortes com ela forçada no ponto firme (`cortes.ajustar_edl(forcar=...)`): as outras pontas são ajustadas como sempre."""
    lista = [x for x in (edl.setdefault("origem", {}).get("pontas_firmes") or []) if isinstance(x, dict)
             and not (x.get("id") == vid and x.get("ponta") == lado)]
    lista.append({"id": vid, "ponta": lado, "s": round(float(s), 3)})
    edl["origem"]["pontas_firmes"] = lista[-40:]


def pontas_firmes(edl: dict) -> dict:
    """{id da peça: {"s0"|"s1": ponto firme}} das pontas firmes que ainda valem: a peça existe e a ponta está NO ponto (2
    centésimos). A que não vale mais (a peça sumiu, mudou de id ou virou outro trecho) sai de `origem.pontas_firmes`: o portão
    mede a fala alheia de novo e segura se ela voltou."""
    o = edl.get("origem") or {}
    lista = [x for x in o.get("pontas_firmes") or [] if isinstance(x, dict)]
    medidas = _pontas_da_outra_pessoa(edl)
    if not lista:
        return medidas
    vz = {v.get("id"): v for v in edl.get("voz") or []}
    out, ficam = {}, []
    for x in lista:
        v = vz.get(x.get("id"))
        try:
            alvo, lado = float(x["s"]), str(x["ponta"])
        except (KeyError, TypeError, ValueError):
            continue
        if v is None or lado not in ("s0", "s1") or abs(float(v[lado]) - alvo) > 0.02:
            continue
        ficam.append(x)
        out.setdefault(v["id"], {})[lado] = float(v[lado])
    if ficam:
        edl.setdefault("origem", {})["pontas_firmes"] = ficam
    else:
        edl.setdefault("origem", {}).pop("pontas_firmes", None)
    for vid, pts in medidas.items():
        for lado, s in pts.items():
            out.setdefault(vid, {}).setdefault(lado, s)
    return out


PONTA_MARCADA_S = 0.6                 # a ponta da peça está no corte que o resolvedor mediu (ele ainda procura o vale ali perto)


def _pontas_da_outra_pessoa(edl: dict) -> dict:
    """21/12 (Super Kal do açougue): as pontas em que o resolvedor MEDIU outra pessoa falando colada (`cortes_vale.outras`: «sem
    extensão») são firmes desde o primeiro filme. O ajuste pelo som não sabe de quem é a voz: levou o começo da primeira fala de
    79,70 para 78,11 s, por cima de «timiture, então pega marido», de outra pessoa, e o portão segurou o próprio ajuste.
    -> {id da peça: {"s0"|"s1": ponto atual}}."""
    out: dict = {}
    voz = [v for v in edl.get("voz") or [] if v.get("fala")]
    for m in ((edl.get("origem") or {}).get("cortes_vale") or {}).get("outras") or []:
        if not isinstance(m, dict) or m.get("ponta") not in ("inicio", "fim"):
            continue
        if not isinstance(m.get("s"), (int, float)):
            continue
        lado = "s0" if m["ponta"] == "inicio" else "s1"
        for v in voz:                         # a mesma fala pode estar em mais de uma peça (gancho e corpo): vale a ponta que é a medida
            if v["fala"] == m.get("fala") and abs(float(v[lado]) - float(m["s"])) <= PONTA_MARCADA_S:
                out.setdefault(v["id"], {})[lado] = float(v[lado])
    return out


def como_o_portao_ouviu(edl: dict, fontes, cfg=None) -> dict:
    """21/12 (Super Kal do açougue): o relatório do portão fala do filme DEPOIS do ajuste dos cortes pelo som; o conserto recebia
    a edição de antes. Os tempos não batiam («as palavras do relatório não estão mais na legenda», «preto com plano por cima») e o
    diretor pago era chamado para o que se conserta de graça. Aqui a edição passa pela mesma função do portão e da montagem
    (`montagem.audio.preparar_som`). Já ajustada, sem fala ou sem as fontes: a mesma edição. Não mexe na que recebeu."""
    import copy
    from motor.etapas.montagem import audio as AUDIO
    from motor.etapas.montagem import cortes as CORTES
    if fontes is None or not edl.get("voz") or CORTES.ja_ajustado(edl):
        return edl
    e = copy.deepcopy(edl)
    try:
        AUDIO.preparar_som(e, fontes, cfg)
    except Exception:  # noqa: BLE001 - sem ouvir as fontes o conserto segue com a edição como veio
        return edl
    return e


def ponta_firme_andou(edl: dict, firmes: dict) -> list[str]:
    """As pontas firmes (`pontas_firmes`, lidas ANTES dos cortes pelo som) que os cortes levaram para fora: o fim além do ponto,
    o começo antes dele. -> ["B10.0.1: fim de 56.33 para 57.13 s", ...]."""
    vz = {v.get("id"): v for v in edl.get("voz") or []}
    out = []
    for vid, pts in (firmes or {}).items():
        v = vz.get(vid)
        for lado, alvo in pts.items():
            if v is None:
                out.append(f"{vid}: a peça mudou de id nos cortes pelo som")
            elif (lado == "s1" and float(v["s1"]) > alvo + 0.02) or (lado == "s0" and float(v["s0"]) < alvo - 0.02):
                out.append(f"{vid}: {'fim' if lado == 's1' else 'começo'} de {alvo:.2f} para {float(v[lado]):.2f} s")
    return out


def aparar_ponta(edl: dict, vid: str, lado: str, s: float, *, firme: bool = True) -> float:
    """A ponta `lado` ("s0" ou "s1") da peça `vid` vai para `s` (tempo da fonte) PARA DENTRO da peça (tira o começo ou o fim
    dela), NO LUGAR e exato: o pedaço que sai é uma janela do filme tirada por `_tirar_janela` (a legenda e os planos do resto
    da peça não se mexem um quadro). Ponta que iria para fora da peça não é aqui (`cortes.ajustar_edl`). -> segundos tirados.
    Fecho da onda 8: a ponta fica firme (`firmar_ponta`) e a marca dos cortes pelo som acompanha a voz nova."""
    v = next(q for q in edl.get("voz") or [] if q.get("id") == vid)
    vel = float(v.get("vel", 1.0) or 1.0)
    d = (float(s) - float(v["s0"]) if lado == "s0" else float(v["s1"]) - float(s)) / vel
    if d <= 0.005 or float(v["s1"]) - float(v["s0"]) - d * vel <= 0.2:
        return 0.0
    a = float(v["t0"]) if lado == "s0" else float(v["t1"]) - d
    _tirar_janela(edl, a, a + d)                             # antes de mexer na fonte da voz: é por ela que se vê quem mostra a fala
    v[lado] = round(float(s), 4)
    _limpar_legenda(edl)
    if firme:
        firmar_ponta(edl, vid, lado, s)
    marca = (edl.get("origem") or {}).get("cortes_audio")
    if isinstance(marca, dict) and marca.get("voz"):
        # a lista de falas mudou por decisão do conserto (ou do resolvedor): a marca acompanha, senão a montagem e o portão
        # rodam os cortes de novo nesta ponta e a devolvem para cima da fala alheia
        from motor.etapas.montagem import cortes as C
        marca["voz"] = C.hash_voz(edl.get("voz") or [])
    return round(d, 4)


# 22/12 (filme do açougue, p_484280532a v1: peça B2.1.0, «... temos aqui no Smart Super Kal», e 0,22 s de murmúrio de outra pessoa
# em C02 11,09-11,31 s, a 4 centésimos do fim da peça): a versão foi barrada por `voz_externa` e o conserto cedeu a volta ao diretor
# pago, que refez o filme inteiro para tirar um quarto de segundo. A voz de fora que está TODA na ponta, depois da última palavra da
# fala (ou antes da primeira), sai aparando a peça até a palavra, com folga, e o trecho é medido de novo com a régua da conferência.
# A palavra nunca é cortada: o ponto novo fica depois do fim dela na transcrição (o relógio dela erra centésimos: `VF_CRUZA_S`), e
# passa nas réguas de fim de fala (ou, com a outra voz colada, na do vale do diálogo, com a outra pessoa MEDIDA). No meio da fala,
# sem transcrição ou sem ponto que passe: tudo como antes (o diretor escolhe outro trecho).
VF_REGUAS = ("nivel_tom", "voz_do_filme", "tom_fraco")    # as réguas que apontam um trecho da peça (a assinatura julga a peça toda)
VF_FOLGA_S = 0.08                # respiro entre a palavra e a ponta nova
VF_CRUZA_S = 0.10                # quanto a voz de fora pode começar antes do fim da última palavra (o relógio da transcrição)
VF_DENTRO_S = 0.05               # a mesma tolerância da régua 3 da conferência (`reguas_do_fim`)
VF_PONTOS = 25                   # pontos medidos no máximo, do mais perto da folga ideal para o mais longe


def _palavras_da_fala(v: dict, pal: list, s0: float, s1: float) -> list:
    """As palavras da transcrição que são da fala da peça (pelo meio, dentro dela, sem as que não estão no texto nas bordas)."""
    from motor.etapas import audio_vales as AV
    al = AV.palavras_alheias(pal, s0, s1, v.get("texto"))
    a = float(al["inicio"]["limite"]) - 1e-3 if "inicio" in al else s0
    b = float(al["fim"]["limite"]) + 1e-3 if "fim" in al else s1
    ws = [w for w in pal if len(w) > 2 and s0 <= (float(w[0]) + float(w[1])) / 2 < s1]
    return sorted((w for w in ws if a <= (float(w[0]) + float(w[1])) / 2 <= b), key=lambda w: float(w[0]))


def ponto_sem_voz_de_fora(edl: dict, v: dict, achado: dict, conhecidos: list, ouvido: _Ouvido, refs: tuple) -> dict:
    """Onde a peça `v` acaba (ou começa) sem a voz de fora de `achado`. `conhecidos` = os outros trechos que a conferência já viu na
    peça (não contam contra o ponto novo); `refs` = `voz_externa.referencia_do_filme`. -> {"lado": "s0"|"s1", "s", "colada"} ou
    {"porque"}."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    if achado.get("regua") not in VF_REGUAS or not isinstance(achado.get("s"), (list, tuple)) or len(achado["s"]) != 2:
        return {"porque": "a voz de fora é a peça inteira"}
    f = ouvido.fonte(v["fonte"])
    if f is None or not f[2] or not v.get("texto"):
        return {"porque": "sem a transcrição da fonte para saber onde a fala acaba"}
    env, off, pal, x = f
    s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
    ws, T = _palavras_da_fala(v, pal, s0, s1), AV._tok(v.get("texto"))
    if not ws or not T:
        return {"porque": "nenhuma palavra da fala na transcrição"}
    a, b = float(achado["s"][0]), float(achado["s"][1])
    ini, fim = float(ws[0][0]), float(ws[-1][1])
    if a >= fim - VF_CRUZA_S:
        lado, borda, do_texto, da_fonte = "s1", fim, T[-1], (AV._tok(ws[-1][2]) or [""])[-1]
    elif b <= ini + VF_CRUZA_S:
        lado, borda, do_texto, da_fonte = "s0", ini, T[0], (AV._tok(ws[0][2]) or [""])[0]
    else:
        return {"porque": "a voz de fora está no meio da fala"}
    if not FC._parecida(do_texto, da_fonte):               # o texto tem palavra que a transcrição não tem na ponta: aparar a cortaria
        return {"porque": f"a palavra da ponta («{do_texto}») não está na transcrição ali"}
    P = AV.PASSO
    if lado == "s1":
        ideal, lo, hi = min(borda + VF_FOLGA_S, max(a, borda)), borda - VF_DENTRO_S, min(s1 - 0.02, max(a, borda) + 0.12)
    else:
        ideal, lo, hi = max(borda - VF_FOLGA_S, min(b, borda)), max(s0 + 0.02, min(b, borda) - 0.12), borda + 0.04
    pontos = [round(k * P, 2) for k in range(math.ceil((lo - off) / P - 1e-6), math.floor((hi - off) / P + 1e-6) + 1)]
    # primeiro os que ficam fora da palavra, do mais perto da folga ideal para o mais longe
    pontos.sort(key=lambda t: ((t + off < borda) if lado == "s1" else (t + off > borda), abs(t + off - ideal)))

    def limpo(t: float) -> bool:
        p0, p1 = (s0, t + off) if lado == "s1" else (t + off, s1)
        for r, *_ in VE.vozes_na_peca(VE._trecho(x, AV.SR, p0 - off, p1 - off), refs[0], refs[1].get(v["fonte"])):
            m = p0 + (r["a"] + r["b"]) / 2
            if not any(float(k["s"][0]) - 0.06 <= m <= float(k["s"][1]) + 0.06 for k in conhecidos):
                return False
        return True

    def colada(t: float) -> str | None:
        """A régua do diálogo da conferência (`fala_cortada.colada_em_outra`), no ponto novo: a prova, ou None."""
        ok, quem = FC.colada_em_outra(ouvido, {**v, "t1": float(v["t0"]) + (t + off - s0) / float(v.get("vel", 1.0) or 1.0), "s1": t + off}
                                      if lado == "s1" else {**v, "s0": t + off}, "fim" if lado == "s1" else "inicio", env, off, pal)
        return quem if ok else None
    medidos, passou_corte, reserva = 0, False, None
    for t in pontos:
        ok = AV.fim_passa(env, t, pal, off)[0] if lado == "s1" else (AV.inicio_passa(env, t)[0] and not AV._dentro_de_palavra(pal, t + off))
        prova, so_se_ouvir = None, False
        if not ok:
            if reserva is not None:
                continue
            prova = colada(t)
            if prova and lado == "s1":
                m = AV.medir_corte(env, t)
                if FC.reguas_do_fim(v, t + off, m, pal, None, None)[0]:
                    continue
                # colada de verdade (centésimos): a conferência vai exigir ouvir a palavra no som final; só sem ponto melhor
                so_se_ouvir = bool(FC.reguas_do_fim(v, t + off, m, pal, AV.OUVIDA_NO_MIX, None)[0])
            if not prova:
                continue
        passou_corte = True
        medidos += 1
        if limpo(t):
            r = {"lado": lado, "s": round(t + off, 3), "colada": prova}
            if not so_se_ouvir:
                return r
            reserva = r
        if medidos >= VF_PONTOS:
            break
    if reserva is not None:
        return reserva
    return {"porque": "em nenhum ponto depois da palavra a voz de fora some" if passou_corte
            else "a voz de fora está colada na palavra, sem um corte que passe nas réguas"}


# 22/12 (p_484280532a v4, o mesmo C02 11,09-11,31 s): o murmúrio começa em cima do fim de «Kal» e não há vale para cortar. Medido na
# gravação: a vogal a -9 dB, a cauda a -25 dB em 11,00-11,08 s e o murmúrio a -26 dB até 11,31 s. Onde o corte não passa, o volume SÓ
# do pedaço desce (`motor/etapas/abafo.py`, na montagem e na conferência): a peça, a legenda e os tempos do filme não mudam.
ABAFA_DB = (-14.0, -20.0, -26.0)  # o mais leve que resolve
ABAFA_MAX_S = 0.6                 # mais que isso é conversa, não murmúrio: outro trecho
ABAFA_FRACO_DB = 9.0              # só o que já está bem abaixo da fala (o mesmo degrau de `audio_fala.vozes_de_fora`)


def abafar_voz_de_fora(v: dict, achado: dict, conhecidos: list, ouvido: _Ouvido, refs: tuple) -> dict:
    """O volume que faz a voz de fora de `achado` sumir sem mexer no corte -> {"abafa": [a, b, dB]} ou {"porque"}. O trecho tem de
    estar FORA das palavras da fala: depois da última, antes da primeira ou entre duas palavras seguidas do texto, todas na
    transcrição (texto com palavra que a transcrição não ouviu ali não prova nada)."""
    import numpy as np

    from motor.etapas import abafo
    from motor.etapas import audio_vales as AV
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    if achado.get("regua") not in VF_REGUAS or not isinstance(achado.get("s"), (list, tuple)) or len(achado["s"]) != 2:
        return {"porque": "a voz de fora é a peça inteira"}
    a, b = float(achado["s"][0]), float(achado["s"][1])
    if b - a > ABAFA_MAX_S:
        return {"porque": f"a voz de fora dura {b - a:.2f} s, comprida demais para baixar o volume".replace(".", ",")}
    f = ouvido.fonte(v["fonte"])
    if f is None or not f[2] or not v.get("texto"):
        return {"porque": "sem a transcrição da fonte para saber onde estão as palavras"}
    _, off, pal, x = f
    s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
    ws, T = _palavras_da_fala(v, pal, s0, s1), AV._tok(v.get("texto"))
    if not ws or not T:
        return {"porque": "nenhuma palavra da fala na transcrição"}
    if any(min(b, float(w[1])) - max(a, float(w[0])) > min(VF_CRUZA_S, 0.5 * (float(w[1]) - float(w[0]))) for w in ws):
        return {"porque": "a voz de fora está em cima de uma palavra da fala"}
    antes, depois = [w for w in ws if float(w[0]) < a], [w for w in ws if float(w[0]) >= a]

    def tok(w, i):
        return (AV._tok(w[2]) or [""])[i]
    if antes and depois:                                    # no meio: as duas vizinhas são seguidas no texto?
        e, d = tok(antes[-1], -1), tok(depois[0], 0)
        if (e, d) not in set(zip(T, T[1:])):                 # iguais, não «parecidas»: «mesmo» se parece com «temos»
            return {"porque": "pode haver palavra da fala ali que a transcrição não ouviu"}
    elif not FC._parecida(T[-1] if antes else T[0], tok(antes[-1], -1) if antes else tok(depois[0], 0)):
        return {"porque": f"a palavra da ponta («{T[-1] if antes else T[0]}») não está na transcrição ali"}
    peca = VE._trecho(x, AV.SR, s0 - off, s1 - off)
    n = int(0.02 * AV.SR)
    q = 20 * np.log10(np.sqrt(np.mean(peca[:len(peca) // n * n].reshape(-1, n).astype(np.float64) ** 2, axis=1)) + 1e-9)
    ali = q[max(0, int((a - s0) / 0.02)):max(1, int(math.ceil((b - s0) / 0.02)))]
    if not len(ali) or float(np.percentile(q, 85)) - float(np.median(ali)) < ABAFA_FRACO_DB:
        return {"porque": "a voz de fora está quase tão alta quanto a fala: baixar o volume abriria um buraco"}
    ja = list(v.get("abafa") or [])
    for db in ABAFA_DB:
        y = abafo.aplicar(peca, AV.SR, s0, [*ja, [a, b, db]])
        if all(any(float(k["s"][0]) - 0.06 <= s0 + (r["a"] + r["b"]) / 2 <= float(k["s"][1]) + 0.06 for k in conhecidos)
               for r, *_ in VE.vozes_na_peca(y, refs[0], refs[1].get(v["fonte"]))):
            return {"abafa": [round(a, 3), round(b, 3), db]}
    return {"porque": "nem baixando o volume a voz de fora some"}


def aparar_vozes_de_fora(edl: dict, achados: list, valor: dict, ouvido: _Ouvido) -> tuple[list[str], set, list[str]]:
    """Cada voz de fora que está inteira na ponta de uma fala sai aparando a peça (`ponto_sem_voz_de_fora` + `aparar_ponta`: legenda,
    planos, camadas e sons andam pelo caminho de sempre das mudanças de duração). -> (notas, {id() dos achados resolvidos}, por que
    os outros não)."""
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    alvos = [a for a in achados if a.get("tipo") == "voz"]
    vozes = {v.get("id"): v for v in edl.get("voz") or []}
    if not any(a.get("regua") in VF_REGUAS and a.get("id") in vozes for a in alvos):
        return [], set(), []
    try:
        trechos = {}
        for v in vozes.values():
            x, off = ouvido.audio_fonte(v["fonte"], VE.SR_FALA)
            trechos[v["id"]] = VE._trecho(x, VE.SR_FALA, float(v["s0"]) - off, FC.fim_na_fonte(v) - off)
        refs = VE.referencia_do_filme(list(vozes.values()), trechos)
    except Exception as e:  # noqa: BLE001 - sem ouvir as fontes, tudo como antes (o diretor)
        return [], set(), [f"não ouvi as fontes ({type(e).__name__})"]
    vistos = [a for k in ("achados", "permitidos", "dialogo") for a in valor.get(k) or [] if isinstance(a, dict) and a.get("regua") in VF_REGUAS]
    notas, resolvidos, porque = [], set(), []
    for a in alvos:
        v = vozes.get(a.get("id"))
        if v is None:
            continue
        conhecidos = [k for k in vistos if k is not a and k.get("id") == v["id"] and k.get("s") != a.get("s")]
        r = ponto_sem_voz_de_fora(edl, v, a, conhecidos, ouvido, refs)
        if "porque" in r:
            m = abafar_voz_de_fora(v, a, conhecidos, ouvido, refs)
            if "abafa" in m:                                 # palavra da legenda ali é da fala: não se baixa
                vel = float(v.get("vel", 1.0) or 1.0)
                j0, j1 = (float(v["t0"]) + (z - float(v["s0"])) / vel for z in m["abafa"][:2])
                leg = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if j0 <= (float(w[0]) + float(w[1])) / 2 < j1]
                if leg:
                    m = {"porque": f"a legenda tem «{str(leg[0][2]).strip()}» no trecho da voz de fora"}
            if "porque" in m:
                porque.append(f"{v['id']}: {r['porque']}; {m['porque']}")
                continue
            v["abafa"] = [*(v.get("abafa") or []), m["abafa"]]
            resolvidos.add(id(a))
            notas.append((f"{v['id']}: volume baixado {-m['abafa'][2]:.0f} dB em {m['abafa'][0]:.2f}-{m['abafa'][1]:.2f} s da fonte: outra pessoa "
                          "murmura colada na fala, sem lugar limpo para cortar (nenhuma palavra da fala muda)").replace(".", ","))
            continue
        vel = float(v.get("vel", 1.0) or 1.0)
        corte = (float(v["t0"]) + (r["s"] - float(v["s0"])) / vel)
        jan = (corte, float(v["t1"])) if r["lado"] == "s1" else (float(v["t0"]), corte)
        leg = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if jan[0] <= (float(w[0]) + float(w[1])) / 2 < jan[1]]
        if leg:                                              # palavra na legenda ali: é da fala, não se apara
            porque.append(f"{v['id']}: a legenda tem «{str(leg[0][2]).strip()}» no trecho da voz de fora")
            continue
        antes = (v["fonte"], float(v["s0"]), float(v["s1"]))
        tirou = aparar_ponta(edl, v["id"], r["lado"], r["s"])
        if tirou <= 0:
            porque.append(f"{v['id']}: a peça ficaria curta demais")
            continue
        for x in edl["origem"]["pontas_firmes"]:
            if x.get("id") == v["id"] and x.get("ponta") == r["lado"]:
                x["voz_de_fora"] = True                      # a conferência mede a voz colada pela régua do diálogo (fala_cortada)
        registrar_ponta(edl, *antes, r["lado"], r["s"], "firme")
        resolvidos.add(id(a))
        notas.append((f"{'fim' if r['lado'] == 's1' else 'começo'} da fala aparado em {r['s']:.2f} s da fonte: a voz de outra pessoa "
                      f"({float(a['s'][1]) - float(a['s'][0]):.2f} s) estava só na ponta ({tirou:.2f} s a menos, nenhuma palavra da fala sai)")
                     .replace(".", ","))
        notas[-1] = f"{v['id']}: {notas[-1]}"
    return notas, resolvidos, porque


def tirar_trecho(edl: dict, v: dict) -> str:
    """Tira a peça `v` do filme, NO LUGAR: a janela dela (do começo dela até o começo da fala seguinte) sai da linha do tempo
    (`_tirar_janela`) e tudo que vem depois anda para trás. Quem chama confere `pode_tirar`."""
    voz = sorted(edl.get("voz") or [], key=lambda x: float(x["t0"]))
    i = next(k for k, x in enumerate(voz) if x.get("id") == v.get("id"))
    a, b = float(v["t0"]), float(voz[i + 1]["t0"])
    edl["voz"] = [x for x in edl.get("voz") or [] if x.get("id") != v.get("id")]

    def no_ar() -> set:
        return {str(x.get("id")) for lista in ("efeitos", "motion") for x in edl.get(lista) or [] if isinstance(x, dict)}
    antes = no_ar()
    d = _tirar_janela(edl, a, b)
    # 22/12 (p_484280532a v5: «o efeito sumiu do filme (não está mais no EDL)»): quem tirou a FALA diz por que o efeito dela saiu, e o
    # núcleo que sai vai para os riscos. Só aqui: ponta aparada, com a fala ainda no filme, não desobriga ninguém do efeito
    foram = antes - no_ar()
    perdeu = [it for it in (edl.get("origem") or {}).get("itens_pedido") or []
              if isinstance(it, dict) and it.get("ref") and str(it["ref"]) in foram and not it.get("desistido")]
    for it in perdeu:
        it["desistido"] = "a fala onde ele acontecia saiu do filme (não havia corte limpo nela)"
    if perdeu:
        marcar_nucleo(edl)
    # o bloco que ficou sem fala nenhuma sai da lista; o resto dele (a entrada antes da peça) fica com o bloco seguinte
    bid, blocos = v.get("bloco"), edl.get("blocos") or []
    k = next((j for j, bl in enumerate(blocos) if bl.get("id") == bid), None)
    if bid and k is not None and not any(x.get("bloco") == bid for x in edl["voz"]):
        resto = blocos.pop(k)
        if k < len(blocos):
            blocos[k]["t0"] = min(float(blocos[k]["t0"]), float(resto["t0"]))
        elif blocos:
            blocos[-1]["t1"] = max(float(blocos[-1]["t1"]), float(resto["t1"]))
    _limpar_legenda(edl)
    return (f"{v['id']} («{str(v.get('texto') or '')[:40]}») saiu do filme: o trecho não tem corte limpo nem outra tomada, o diretor já "
            f"tinha tentado trocar e o roteiro fecha sem ele ({f'{d:.1f}'.replace('.', ',')} s a menos)")


# ------------------------------------------------------------------ 16/12 (onda 9): conserto local sem redirigir
# Super Kal p_89aa45e10e, "filme do Léo": o ajuste do dono levou 11 tentativas internas (v13 a v21). Cada volta que caía no diretor
# pago refazia o filme inteiro de 81 s e 44 planos: resolvia um ponto e abria outro. Os três bloqueios reais têm saída local:
# - boca fora de sincronia (v16: P24, P31, P38), em ordem: o take da própria fala na mesma fonte (ressincronizar; e, quando o take
#   atravessa a emenda de duas peças da mesma fonte, partir o plano na emenda: cada parte na sincronia da sua peça); senão o mesmo
#   apoio num trecho da MESMA câmera em que ninguém fala (a régua da conferência: `voz_externa.voz_continua` e `fala_na_tela`);
#   senão o plano sai e quem fala volta à tela (`consertar_cobertura`, o take da voz no mesmo relógio). Corte escrito à mão: só a
#   sincronia (nada de trocar a imagem);
# - voz de fora no apoio (v18, v19, v21): o som direto do apoio com conversa entra mudo SEMPRE, na 1a volta. É regra fixa do dono
#   ("apoio com conversa entra mudo"): nunca vira pergunta (`REGRAS_FIXAS`, lida por api/motivos_qa e pelo pipeline);
# - fala cortada: as saídas locais de sempre (pausa e recuo para vale limpo pela régua atual, estender, outra tomada).
# E o buraco principal: conserto PARCIAL não vira versão. Se sobra o que barra (o conserto já tentou todas as saídas locais NESTA
# volta), a versão barraria de novo com certeza (v16 -> v17: P38 consertado, P24 e P31 sobraram): o conserto cede a volta inteira
# ao diretor e diz o porquê (DIAGNOSTICO["cede_ao_diretor"]).
APOIO_PASSO_S = 0.25          # passo da busca de trecho sem fala na mesma câmera
APOIO_MARGEM_S = 0.3          # folga do trecho novo para os trechos da mesma câmera que o filme já usa
APOIO_MARGEM_PALAVRA_S = 0.2  # folga para qualquer palavra da transcrição da fonte
APOIO_MAX_CANDIDATOS = 240    # trechos ouvidos no máximo (o mais perto do trecho original primeiro)


def regra_fixa_no_edl(edl: dict, qa: dict | None) -> list[str]:
    """16/12 (fecho da onda 9, achado do revisor): a regra fixa do dono ("apoio com conversa entra mudo") sobrevive quando a volta
    vai ao diretor. O conserto que cede (conserto parcial, ou a fala cortada sem saída local) devolve o EDL como entrou, e a direção
    nova renumera os planos: o mudo por número de plano se perdia e, no diálogo, o resolvedor só cala o que decide pelo EDL
    (`resolvedor.apoio_fora_da_cena`). Aqui o alvo é o TRECHO DA FONTE onde a conferência (ou o portão) mediu a conversa (achado
    `som_direto` com `fonte` e `s`): todo plano do EDL novo com som direto que toca esse trecho da mesma câmera entra mudo (só o som
    do lugar sai; a imagem fica). Mexe em `edl`. -> notas."""
    alvos = []
    for c in (qa or {}).get("checagens") or []:
        if not isinstance(c, dict) or c.get("id") not in REGRAS_FIXAS or c.get("ok") or not c.get("bloqueia", True):
            continue
        tipo = REGRAS_FIXAS[c["id"]][0]
        for a in ((c.get("valor") or {}).get("achados") or []) if isinstance(c.get("valor"), dict) else []:
            s_ = a.get("s") if isinstance(a, dict) else None
            if a.get("tipo") == tipo and a.get("fonte") and isinstance(s_, list) and len(s_) == 2:
                alvos.append((CS._base(str(a["fonte"])), float(s_[0]), float(s_[1])))
    if not alvos:
        return []
    mudos = []
    for p in edl.get("planos") or []:
        if p.get("som_direto_db") is None or not p.get("fonte"):
            continue
        a0 = float(p["s0"])
        a1 = a0 + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)
        if any(CS._base(p["fonte"]) == f and min(a1, b) - max(a0, a) > 0 for f, a, b in alvos):
            p["som_direto_db"] = None
            mudos.append(p["id"])
    if not mudos:
        return []
    return [f"apoio {', '.join(mudos)} entra mudo: o trecho da fonte tem a conversa de fundo medida na tentativa anterior (regra do "
            f"dono: {REGRAS_FIXAS['voz_externa'][2]})"]


def _remapear_enquadre(kf, u0: float, u1: float):
    """As chaves [u, zoom, cx, cy] (u de 0 a 1 no plano inteiro) da parte [u0, u1] do plano, com u de 0 a 1 na parte."""
    if not kf or u1 - u0 <= 1e-9:
        return kf
    from motor.etapas.montagem.comum import interp_kf
    k = sorted(kf, key=lambda x: x[0])
    novo = [[0.0, *[round(float(y), 4) for y in interp_kf(k, u0)]]]
    novo += [[round((float(x[0]) - u0) / (u1 - u0), 4), *x[1:]] for x in k if u0 < float(x[0]) < u1]
    novo.append([1.0, *[round(float(y), 4) for y in interp_kf(k, u1)]])
    return novo


def _remapear_eventos(evt, D: float, a_rel: float, b_rel: float):
    """16/12 (fecho da onda 9, achado do revisor): os eventos [u, dur, força] (flash, tremor; u de 0 a 1 no plano inteiro, como a
    montagem lê: `u * dur_plano`) da parte [a_rel, b_rel] s do plano, com u de 0 a 1 NA PARTE. Cada evento fica só na parte em que
    ele começa (antes ele se repetia nas duas partes: um flash a mais no meio de um take contínuo)."""
    if not evt:
        return evt
    dp = b_rel - a_rel
    out = []
    for e in evt:
        t = float(e[0]) * D
        if a_rel - 1e-6 <= t < b_rel - 1e-6 and dp > 0:
            out.append([round((t - a_rel) / dp, 4), *e[1:]])
    return out


def _recortar_relogio(x: dict, D: float, a_rel: float, b_rel: float) -> None:
    """`x` (plano de D s, ou o fundo da cena dele) passa a mostrar só [a_rel, b_rel] s: o começo na fonte, a rampa [u, s da fonte]
    e o enquadre são os daquele pedaço."""
    s0 = float(x["s0"]) + a_rel * float(x.get("vel", 1.0) or 1.0)
    if x.get("rampa"):
        r = _remapear_enquadre(x["rampa"], a_rel / D, b_rel / D)
        s0 = float(x["s0"]) + r[0][1] - float(min(x["rampa"], key=lambda k: k[0])[1])
        x["rampa"] = r
    x["s0"] = round(s0, 4)
    if x.get("enquadre"):
        x["enquadre"] = _remapear_enquadre(x["enquadre"], a_rel / D, b_rel / D)


def _parte(p: dict, k: int, a: float, b: float, s0: float | None = None, vel: float | None = None, ids=()) -> dict:
    """O pedaço [a, b] (tempo do filme) do plano `p`, como plano novo. `s0` e `vel`: outro relógio da fonte (o da peça de voz).
    `ids`: os planos que o filme já tem (o nome da parte não repete nenhum)."""
    q = copy.deepcopy(p)
    D = float(p["t1"]) - float(p["t0"])
    a_rel, b_rel = a - float(p["t0"]), b - float(p["t0"])
    if D > 0:
        _recortar_relogio(q, D, a_rel, b_rel)
        fundo = (q.get("cena") or {}).get("fundo") if isinstance(q.get("cena"), dict) else None
        if isinstance(fundo, dict):
            # fecho da onda 9: o fundo da pessoa recortada CONTINUA na 2a parte (o relógio dele anda junto; antes voltava ao s0
            # dele, um salto no fundo no meio do take) e o enquadre dele é o da parte
            _recortar_relogio(fundo, D, a_rel, b_rel)
        for campo in ("flash", "tremor"):               # fecho da onda 9: os eventos não se repetem nas duas partes
            if p.get(campo):
                q[campo] = _remapear_eventos(p[campo], D, a_rel, b_rel)
    nome = next(n for n in (f"{p['id']}p{j}" for j in itertools.count(k)) if n not in ids)
    q.update({"id": nome, "t0": round(a, 4), "t1": round(b, 4)})
    if s0 is not None:
        q.update({"s0": round(s0, 4), "vel": vel})
    return q


def partir_na_emenda(edl: dict, pid: str) -> list[str]:
    """O take da própria fala que atravessa a emenda de duas peças da MESMA fonte (v16 P24: C03 sobre B4.1.0|B4.1.1, emenda em
    43,127 s; ressincronizar com a 1a peça tirava a 2a de sincronia) é partido na emenda: cada parte ganha o `s0` e a velocidade da
    peça que ela cobre (a boca bate nas duas). Só quando TODA peça que o plano cruza é da mesma câmera e mostra o mesmo trecho
    (deslocado) ou já está em sincronia. Nada sai do filme: a emenda da imagem fica onde a voz já emenda. -> notas ([] = sem saída)."""
    planos = edl.get("planos") or []
    i = next((k for k, q in enumerate(planos) if q.get("id") == pid), None)
    if i is None:
        return []
    p = planos[i]
    if p.get("rampa") or p.get("janela"):
        return []
    fundo = (p.get("cena") or {}).get("fundo") if isinstance(p.get("cena"), dict) else None
    if isinstance(fundo, dict) and fundo.get("rampa"):
        return []                                   # fecho da onda 9: o relógio do fundo com rampa não se parte por conta simples
    vozes = edl.get("voz") or []
    vz = {v["id"]: v for v in vozes}
    cruz = CS.cruzamentos([p], vozes)
    if len({x["voz"] for x in cruz}) < 2:
        return []
    for x in cruz:
        v = vz[x["voz"]]
        if CS._base(v["fonte"]) != CS._base(p["fonte"]) or not (x["sincronizado"] or CS.mesmo_trecho(p, v, x["a"], x["b"])):
            return []
    t0, t1 = float(p["t0"]), float(p["t1"])
    cortes = sorted({round(float(vz[x["voz"]][k]), 4) for x in cruz for k in ("t0", "t1")})
    cortes = [c for c in cortes if t0 + MIN_SOBRA_S < c < t1 - MIN_SOBRA_S]
    if not cortes:
        return []
    bordas = [t0, *cortes, t1]
    pecas: list[dict] = []
    for k, (a, b) in enumerate(itertools.pairwise(bordas)):
        cob = max(((min(b, float(vz[x["voz"]]["t1"])) - max(a, float(vz[x["voz"]]["t0"])), vz[x["voz"]]) for x in cruz),
                  key=lambda c: c[0])
        if cob[0] >= CS.CRUZAMENTO_MIN_S:
            v = cob[1]
            s0, vel = _src(v, a), float(v.get("vel", 1.0) or 1.0)
        else:                                   # entre duas peças (sem voz): a imagem continua a parte anterior
            ant = pecas[-1] if pecas else p
            s0, vel = _src(ant, a), float(ant.get("vel", 1.0) or 1.0)
        if s0 < 0 or abs(s0 - _src(p, a)) > RESSINC_MAX_S:
            return []
        pecas.append(_parte(p, k, a, b, s0, vel, ids={q["id"] for q in (*planos, *pecas)}))
    if any(not x["sincronizado"] for x in CS.cruzamentos(pecas, vozes)):
        return []
    planos[i:i + 1] = pecas
    for ef in edl.get("efeitos") or []:
        if ef.get("plano") == pid:                  # senão o efeito aponta para um plano que não existe mais
            _efeito_num_lado(ef, pecas)
    desc = ", ".join(f"{q['id']} {float(q['t0']):.2f}-{float(q['t1']):.2f} s com {next(x['voz'] for x in CS.cruzamentos([q], vozes))}"
                     for q in pecas if CS.cruzamentos([q], vozes))
    return [f"{pid}: o take atravessa a emenda da voz e foi partido nela; cada parte volta à sincronia da sua peça ({desc})".replace(".", ",")]


def _usados_da_camera(edl: dict, fid: str, excluir: str) -> list[tuple[float, float]]:
    base = CS._base(fid)
    out = []
    for q in edl.get("planos") or []:
        if q.get("id") != excluir and CS._base(q.get("fonte", "")) == base:
            a = float(q["s0"])
            out.append((a, a + (float(q["t1"]) - float(q["t0"])) * float(q.get("vel", 1.0) or 1.0)))
    out += [(float(v["s0"]), float(v["s1"])) for v in edl.get("voz") or [] if CS._base(v.get("fonte", "")) == base]
    return out


def _retrato_de_quem_fala(edl: dict, fid: str, ouvido) -> list[tuple[float, float]]:
    """23/12: onde quem dá voz ao filme aparece de rosto grande nesta gravação. Calado por cima de uma voz, ele lê como boca parada na própria fala: o
    trecho «sem fala» que o conserto procura não pode ser esse. Só no filme de hoje."""
    from motor.etapas import cobertura_livre as COBL
    from motor.etapas.montagem.comum import montagem_de_hoje
    if not montagem_de_hoje(edl) or not any(CS._base(v.get("fonte", "")) == CS._base(fid) for v in edl.get("voz") or []):
        return []
    rs = ((CS.analise_da_fonte(ouvido.fontes, fid) or {}).get("sinais") or {}).get("rostos") or []
    ms = [(float(r["t"]), max((c for c in r.get("caixas") or [] if len(c) >= 4), key=lambda c: c[2] * c[3], default=None)) for r in rs if r.get("t") is not None]
    return COBL.rosto_grande(sorted(ms, key=lambda x: x[0]))


def apoio_sem_fala(edl: dict, pid: str, ouvido) -> tuple[list[str], str | None]:
    """O apoio em que a pessoa na tela fala outra frase (v16 P31: C03 12,65 s mostra a voz de B5.0.1, 188 x 178 Hz) troca de trecho
    na MESMA câmera (o mesmo enquadre, cor e tratamento): o trecho mais perto do original em que ninguém fala, medido com a régua da
    conferência (`voz_externa.voz_continua` sobre o piso da fonte inteira, como em `cobertura_sintonia.fala_na_tela`), sem palavra
    da transcrição e fora de todo trecho que o filme já usa daquela câmera. O trecho novo é conferido pela própria
    `fala_na_tela` antes de entrar. -> (notas, motivo de não ter achado)."""
    import numpy as np

    from motor import audio_fala
    from motor.etapas.montagem import cortes as C
    from motor.etapas.qa import voz_externa as VE
    if ouvido is None:
        return [], "sem as fontes para ouvir o take"
    p = next((q for q in edl.get("planos") or [] if q.get("id") == pid), None)
    if p is None or p.get("rampa"):
        return [], "plano com rampa de tempo"
    vel = float(p.get("vel", 1.0) or 1.0)
    dur = (float(p["t1"]) - float(p["t0"])) * vel
    fid = p["fonte"]
    try:
        sr = VE.SR_FALA
        x, off = ouvido.audio_fonte(fid, sr)
        piso = VE._piso_fonte(ouvido, fid)
    except Exception as e:  # noqa: BLE001 - sem ouvir a fonte, não há como provar que ninguém fala
        return [], f"a fonte {fid} não se lê ({type(e).__name__})"
    total = len(x) / sr + off
    pal = C.palavras(ouvido.fontes, fid)
    usados = _usados_da_camera(edl, fid, pid) + _retrato_de_quem_fala(edl, fid, ouvido)
    s_orig = float(p["s0"])
    cand = sorted((round(s, 3) for s in np.arange(max(0.0, off), total - dur, APOIO_PASSO_S)), key=lambda s: (abs(s - s_orig), s))
    vozes = edl.get("voz") or []
    ouvidos = 0
    for s in cand:
        if any(s < b + APOIO_MARGEM_S and s + dur > a - APOIO_MARGEM_S for a, b in usados):
            continue
        if any(float(w[0]) < s + dur + APOIO_MARGEM_PALAVRA_S and float(w[1]) > s - APOIO_MARGEM_PALAVRA_S for w in pal):
            continue
        ouvidos += 1
        if ouvidos > APOIO_MAX_CANDIDATOS:
            break
        seg = VE._trecho(x, sr, s - off, s + dur - off)
        ts, f, lv = audio_fala.f0_serie(seg, sr)
        pis = min(piso, float(np.percentile(lv, 10))) if len(lv) else piso
        if VE.voz_continua(ts, f, lv, pis):
            continue
        teste = dict(p, s0=round(s, 4))
        cruz = [(next(v for v in vozes if v["id"] == c["voz"]), c["a"], c["b"]) for c in CS.cruzamentos([teste], vozes) if not c["sincronizado"]]
        try:
            ft = CS.fala_na_tela(ouvido, teste, cruz) if cruz else {"fala": False}
        except Exception:  # noqa: BLE001 - sem a medida da conferência, o trecho não entra
            ft = None
        if not ft or ft.get("fala"):
            continue
        p["s0"] = round(s, 4)
        return [(f"{pid}: o apoio troca de trecho na mesma câmera ({fid} {s_orig:.2f} -> {s:.2f} s): ali ninguém fala (medido com a "
                 "régua da conferência), então a pessoa na tela não aparece falando outra frase").replace(".", ",")], None
    return [], f"nenhum trecho de {fid} com {dur:.1f} s sem fala, sem palavra e fora do que o filme já usa".replace(".", ",")


# ------------------------------------------------------------------ 22/12: duas saídas antes de o rosto voltar
# Super Kal do açougue (v1 a v5): os 4 planos de carne, peru e bancada (8,2 s) saíram um a um, porque em todo take de produto o
# açougueiro aparece falando outra frase. O filme terminou com 1,49 s de apoio. Agora, antes de devolver o rosto: (a) o MESMO
# take, fechado no produto e nas mãos, com a boca fora do quadro; (b) uma imagem de banco para a mesma frase.
REENQUADRE_AMPLIA_MAX = 1.6     # pixel da fonte ampliado mais que isto fica mole
REENQUADRE_ZOOM_MAX = 2.6       # mesmo em 4K: mais fechado que isto o plano perde o lugar
REENQUADRE_FOLGA = 0.02         # fração da altura da fonte entre o queixo e a borda do quadro
REENQUADRE_JANELAS_MAX = 16     # ~0,2 a 0,5 s cada uma no modelo (medido: 40 janelas levaram 21 a 42 s com a máquina ocupada)
APOIO_FORA_MAX_S = 3.0          # nenhuma imagem de fora fica mais que isto na tela
REENQUADRE_NOTA_MIN = 0.020     # ver broll_frase.juiz_de_recorte
REENQUADRE_KF_S = 1.2           # sem quadro-chave da análise a até isto do trecho, ninguém sabe onde a boca está
TENTOU_SINTONIA = "sintonia_tentou"     # edl.origem: takes já reenquadrados (fonte@s0); se voltar a reprovar, vai à saída seguinte


def _alvo_sintonia(p: dict) -> str:
    return f"{p['fonte']}@{float(p['s0']):.2f}"


def janelas_sem_rosto(caixas: list, w: int, h: int, W: int, H: int, zmax: float) -> list[tuple[float, float, float]]:
    """Função pura: [(zoom, cx, cy)] das janelas da saída, dentro da fonte, que não tocam em nenhum rosto (com folga). Do menor
    fechamento para o maior."""
    vw1, vh1 = (1.0, (w * H / W) / h) if w / h <= W / H else ((h * W / H) / w, 1.0)      # a janela no zoom 1, em fração da fonte
    proib = [(float(c[0]) - REENQUADRE_FOLGA, float(c[1]) - REENQUADRE_FOLGA, float(c[0]) + float(c[2]) + REENQUADRE_FOLGA,
              float(c[1]) + float(c[3]) + REENQUADRE_FOLGA) for c in caixas]
    queixo = max(c[3] for c in proib)
    zs = {round(1.0 + (zmax - 1.0) * k / 3, 3) for k in range(4)}
    if queixo < 1.0:                                       # o fechamento exato que encosta a borda de cima no queixo
        zs.add(round(vh1 / (1.0 - queixo) + 0.002, 3))
    out = []
    for z in sorted(z for z in zs if 1.0 <= z <= zmax + 1e-6):
        vw, vh = vw1 / z, vh1 / z
        for cy in sorted({round(y, 3) for y in (queixo + vh / 2 + 0.001, 0.5, 1 - vh / 2) if vh / 2 - 1e-3 <= y <= 1 - vh / 2 + 1e-3}):
            for cx in sorted({round(vw / 2 + (1 - vw) * k / 2, 3) for k in range(3)}):
                x0, y0, x1, y1 = cx - vw / 2, cy - vh / 2, cx + vw / 2, cy + vh / 2
                if all(x1 <= a or x0 >= c or y1 <= b or y0 >= d for a, b, c, d in proib):
                    out.append((z, cx, cy))
    passo = max(1, -(-len(out) // REENQUADRE_JANELAS_MAX))   # sobrando: uma amostra que vai do mais aberto ao mais fechado
    return out[::passo]


def reenquadrar_sem_boca(edl: dict, pid: str, analise: dict | None, olhar=None) -> tuple[list[str], str | None]:
    """O mesmo take fechado onde NÃO há rosto: o produto na bancada, as mãos trabalhando. As janelas possíveis saem de
    `janelas_sem_rosto` (os rostos são os da análise da fonte) e quem escolhe é `olhar(plano, janelas) -> [nota]`
    (broll_frase.juiz_de_recorte): medido em 22/12 nos quadros reais do açougue, fechar «abaixo do queixo» às cegas dá um tronco
    sem cabeça em metade dos takes, pior que o rosto. Sem juiz, ou sem janela que mostre alguma coisa, não mexe.
    -> (notas, motivo de não ter dado)."""
    from motor.movimento import ampliacao
    p = next((q for q in edl.get("planos") or [] if q.get("id") == pid), None)
    if p is None or p.get("rampa") or p.get("janela") or p.get("cena"):
        return [], "o plano tem rampa, janela ou recorte"
    if olhar is None:
        return [], "sem quem confira o recorte"
    if _alvo_sintonia(p) in ((edl.get("origem") or {}).get(TENTOU_SINTONIA) or []):
        return [], "este take já foi fechado no produto e o rosto continuou"
    midia = (analise or {}).get("midia") or {}
    w, h = midia.get("w"), midia.get("h")
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    if not w or not h or ((edl.get("fontes") or {}).get(p["fonte"]) or {}).get("rotacao"):
        return [], "sem a análise da fonte"
    s0 = float(p["s0"])
    s1 = s0 + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)
    caixas = [c for r in ((analise.get("sinais") or {}).get("rostos") or [])
              if r.get("t") is not None and s0 - REENQUADRE_KF_S <= float(r["t"]) <= s1 + REENQUADRE_KF_S
              for c in r.get("caixas") or [] if len(c) >= 4]
    if not caixas:
        return [], "a análise não diz onde está o rosto neste trecho"
    margem = 1.05 if p.get("estab") == "sim" else 1.0        # a estabilização ainda aperta o quadro
    zmax = min(REENQUADRE_ZOOM_MAX, REENQUADRE_AMPLIA_MAX / ampliacao(w, h, W, H) / margem)
    janelas = janelas_sem_rosto(caixas, w, h, W, H, zmax)
    if not janelas:
        return [], f"tirar o rosto do quadro ampliaria a imagem mais que {REENQUADRE_AMPLIA_MAX:.1f}x".replace(".", ",")
    try:
        notas = olhar(p, janelas)
    except Exception as e:  # noqa: BLE001 - quadro que não lê, modelo sem memória: a saída seguinte
        return [], f"o recorte não foi conferido ({type(e).__name__})"
    # entre notas parecidas, o quadro mais aberto
    nota, (z, cx, cy) = max(((float(n), j) for n, j in zip(notas, janelas)), key=lambda x: x[0] - 0.01 * x[1][0], default=(-1.0, (1.0, 0.5, 0.5)))
    if nota < REENQUADRE_NOTA_MIN:
        return [], "sem o rosto, o quadro não mostra produto nem mãos"
    p["enquadre"] = [[0, z, cx, cy], [1, z, cx, cy]]
    p["seguir"] = "nao"                                    # seguir o rosto traria a boca de volta
    p.pop("trajeto", None)
    org = edl.setdefault("origem", {})
    org[TENTOU_SINTONIA] = [*(org.get(TENTOU_SINTONIA) or []), _alvo_sintonia(p)][-40:]
    return [f"{pid}: o apoio fica, fechado no produto e nas mãos ({z:.2f}x): a boca de quem aparece sai do quadro".replace(".", ",")], None


def frase_do_plano(edl: dict, p: dict) -> dict | None:
    """O que procurar de fora para este plano: a reserva que o diretor escreveu, ou as palavras de imagem ditas debaixo dele."""
    from motor.apoio_externo import consultas
    a, b = float(p["t0"]), float(p["t1"])
    pal = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
    dito = " ".join(str(w[2]) for w in pal if float(w[0]) < b + 0.6 and float(w[1]) > a - 0.6) or \
        " ".join(str(v.get("texto") or "") for v in edl.get("voz") or [] if float(v["t0"]) < b and float(v["t1"]) > a)
    res = dict(p["reserva"]) if isinstance(p.get("reserva"), dict) else {}
    q = res if res.get("busca") or res.get("origem_ok") == "material" else consultas.da_fala(dito)
    if not q:
        return None
    # o que o cliente vende: os produtos do bloco (na reserva) e os que o filme já mostra com nome (`produto_palavra`, na palavra dita)
    prods = list(res.get("produtos") or [])
    for m in edl.get("motion") or []:
        if isinstance(m, dict) and m.get("modelo") == "produto_palavra":
            t = float(m.get("t0", 0.0))
            prods.append(" ".join([str((m.get("props") or {}).get("nome") or ""), *[str(w[2]) for w in pal if float(w[0]) < t + 0.5 and float(w[1]) > t - 0.05]]))
    # conserto não gera imagem por IA: no lugar de um take reprovado entra gravação de verdade ou volta quem fala
    return {**q, "fala": dito, "produtos": prods, "origem_ok": "material" if res.get("origem_ok") == "material" else "banco"}


def trocar_por_apoio(edl: dict, pid: str, apoio) -> tuple[list[str], str | None]:
    """O plano reprovado vira imagem de banco para a mesma frase (motor/apoio_externo), já baixada. Sobre preço ou oferta, não."""
    from motor.apoio_externo import fonte as AF
    from motor.apoio_externo.regras import fala_de_oferta
    p = next((q for q in edl.get("planos") or [] if q.get("id") == pid), None)
    if apoio is None or p is None:
        return [], "sem apoio de fora"
    q = frase_do_plano(edl, p)
    if q is None:
        return [], "a fala não pede nenhuma imagem"
    if fala_de_oferta(q["fala"]):
        return [], "a fala é de preço ou oferta: ali não entra imagem de banco"
    usados = {k[1:] for k, f in (edl.get("fontes") or {}).items() if (f or {}).get("origem") == AF.ORIGEM}
    try:
        f, motivo = apoio.achar([q], usados)[0]
        if f is None:
            return [], f"de fora: {motivo}"
        apoio.materializar(f)
    except Exception as e:  # noqa: BLE001 - rede, cota, arquivo: a saída seguinte é o rosto
        return [], f"de fora: {str(e)[:120]}"
    fid = AF.fonte_id(f)
    if float(p["t1"]) - float(p["t0"]) > APOIO_FORA_MAX_S + 0.7:      # plano comprido: 3 s de imagem e, no resto, quem fala volta
        i, corte = edl["planos"].index(p), float(p["t0"]) + APOIO_FORA_MAX_S
        resto = _parte(p, 9, corte, float(p["t1"]))
        p["t1"] = round(corte, 4)
        edl["planos"].insert(i + 1, resto)
        consertar_cobertura(edl, [resto["id"]])
        p = next(q for q in edl["planos"] if q["id"] == pid)
    dur = min(float(p["t1"]) - float(p["t0"]), float(f["dur"]))
    edl.setdefault("fontes", {})[fid] = AF.fonte_edl(f)
    n = sum(1 for x in edl["planos"] if x.get("origem") == AF.ORIGEM)
    s0 = round(min(0.15, max(0.0, float(f["dur"]) - dur)), 3)
    novo = {k: p[k] for k in ("id", "bloco", "t0", "t1", "cor", "mblur") if k in p}
    novo.update(fonte=fid, s0=s0, vel=1.0, origem=AF.ORIGEM, estab="nao", som_direto_db=None, seguir="nao",
                enquadre=AF.camera(n, *AF.foco(f)), etiqueta=AF.etiqueta(q["busca"], q.get("busca_en")))
    p.clear()
    p.update(novo)
    from motor.etapas.broll_frase import registrar_apoio
    registrar_apoio(edl)
    return [f"{pid}: o take (a pessoa falando outra frase) virou imagem de apoio para «{q['busca']}» ({f['provedor']}, {f['licenca']})"], None


def tirar_plano(edl: dict, pid: str) -> list[str]:
    """A última saída da boca fora de sincronia: o plano sai e quem fala volta à tela no trecho que ele cobria (`consertar_cobertura`:
    o take da voz, mesma câmera e mesmo relógio, sincronia por construção). A janela (PiP) do apoio sai junto. -> notas."""
    p = next((q for q in edl.get("planos") or [] if q.get("id") == pid), None)
    if p is None or p.get("rampa"):
        return []
    from motor.etapas.montagem.comum import montagem_de_hoje
    jan = p.get("janela")
    p["janela"] = None
    # 23/12: a imagem tirada piscava 0,3 a 0,6 s no vão entre o fim da voz e o corte
    notas = consertar_cobertura(edl, [pid], **({"sobra": SOBRA_PISCA_S} if montagem_de_hoje(edl) else {}))
    if not notas:
        p["janela"] = jan
        return []
    return [f"{n} (o apoio sai: não havia trecho da mesma câmera sem fala)" for n in notas]


def consertar_sintonia(edl: dict, reprovados: list[str], ouvido=None, *, manual: bool = False, apoio=None,
                       olhar=None) -> tuple[list[str], list[str], dict]:
    """A boca fora de sincronia, plano a plano, na ordem do dono: (1) o take da própria fala na mesma fonte (`ressincronizar_cobertura`;
    atravessando a emenda da voz, `partir_na_emenda`); (2) o mesmo apoio num trecho da mesma câmera em que ninguém fala
    (`apoio_sem_fala`); (3) 22/12: o mesmo take fechado no produto, com a boca fora do quadro (`reenquadrar_sem_boca`, com `olhar`); (4) imagem
    de banco para a mesma frase (`trocar_por_apoio`, com `apoio`); (5) o plano sai e quem fala volta à tela (`tirar_plano`).
    Corte escrito à mão: só (1). Mexe em `edl`.
    -> (notas, planos sem saída, {plano: por que não teve saída})."""
    notas, sem, porque = [], [], {}
    for pid in [str(x) for x in reprovados or []]:
        if not any(q.get("id") == pid for q in edl.get("planos") or []):
            sem.append(pid)
            porque[pid] = "o plano reprovado não está no EDL"
            continue
        n, _ = ressincronizar_cobertura(edl, [pid])
        if not n:
            n = partir_na_emenda(edl, pid)
        if not n and not manual and any(r["id"] == pid for r in CS.repetidos(edl)):
            n = tirar_plano(edl, pid)                         # 23/12: trecho que o filme já mostrou não se troca por vizinho: volta quem fala
        if not n and not manual and ouvido is None:
            # sem as fontes não dá para saber se há trecho sem fala: tirar o plano às cegas pularia a 2a saída (o diretor decide)
            porque[pid] = "sem as fontes para ouvir o take: o conserto não troca o apoio às cegas"
        elif not n and not manual:
            n, motivo = apoio_sem_fala(edl, pid, ouvido)
            if not n:
                fonte = next(q["fonte"] for q in edl["planos"] if q.get("id") == pid)
                n, porque_nao = reenquadrar_sem_boca(edl, pid, CS.analise_da_fonte(ouvido.fontes, fonte) if olhar else None, olhar)
                motivo = f"{motivo}; {porque_nao}" if porque_nao else motivo
            if not n:
                n, porque_nao = trocar_por_apoio(edl, pid, apoio)
                motivo = f"{motivo}; {porque_nao}" if porque_nao else motivo
            if not n:
                n = tirar_plano(edl, pid)
                if not n:
                    porque[pid] = f"{motivo}; e o plano não tem quem fala por baixo para voltar à tela"
        elif not n:
            porque[pid] = "corte escrito à mão: o conserto só ressincroniza (não troca a imagem)"
        if n:
            notas += n
        else:
            sem.append(pid)
    return notas, sem, porque


# ------------------------------------------------------------------ 17/12 (onda 11, A2): o conceito do pedido
REFORCO_PEDIDO_MAX = 1          # o efeito que o olho não viu é reforçado uma vez; na segunda, o diretor
EFEITO_MIN_S = 1.2
EFEITO_DUR_PADRAO = {"janela_tela": 4.0, "texto_objeto": 2.6, "texto_atras": 2.4}
NOTA_CARTAO = "a cena não tem tela, o vídeo abre num cartão no canto livre"      # remonta o mesmo EDL (direcao: so_remontar)
REGUA_CONSERTO = "2026-12-23b-cartao-na-primeira-volta"   # muda quando o conserto aprende algo novo: o mesmo pedido não devolve o conserto de antes
MEMORIA_PEDIDO = "memoria_pedido"  # edl.origem[MEMORIA_PEDIDO] = {ref do efeito: reforços já feitos}
# 18/12 (prova 7, p_8edfdec0d1 v7->v8->v9): item do conceito sem saída local cedia a volta INTEIRA ao diretor, os consertos de
# imagem ficavam "para a volta em que a versão sair", o diretor refazia o filme com os mesmos defeitos e o item de novo fora:
# um laço pago de ~25 min por volta que nunca entrega. Regra da produção ("uma frase a menos é melhor que um filme travado"):
# o diretor tenta o item UMA vez; voltando a falhar sem conserto local, o item sai da conta (`desistido`, com o porquê na
# conferência, não segura) e o conserto de imagem segue no próprio filme.
PEDIDO_AO_DIRETOR = "pedido_ao_diretor"   # edl.origem[PEDIDO_AO_DIRETOR] = [chave do item que o diretor já tentou]
VOLTA_FINAL_ORIGEM = "volta_final"       # edl.origem[VOLTA_FINAL_ORIGEM] = True só durante o conserto da volta final (direcao)


def chave_item_pedido(y: dict) -> str:
    """O diretor renumera os itens a cada direção: a chave é o tipo do efeito (ou "quadro", para item sem efeito ligado)."""
    return str((y or {}).get("efeito") or "quadro")


def herdar_pedido_ao_diretor(novo: dict, edl_ant: dict | None, qa: dict | None) -> list[str]:
    """Na direção de correção: anota no EDL novo os itens do conceito que barravam no relatório anterior (o diretor tentou-os
    agora) somados aos que a linhagem já anotava. -> a lista gravada."""
    antes = ((edl_ant or {}).get("origem") or {}).get(PEDIDO_AO_DIRETOR) or []
    chaves = {str(x) for x in antes if isinstance(x, str)}
    pa = checagens_que_barram(qa or {}).get("pedido_atendido")
    val = pa.get("valor") if isinstance(pa, dict) and isinstance(pa.get("valor"), dict) else {}
    chaves |= {chave_item_pedido(y) for y in val.get("conceito") or [] if isinstance(y, dict) and y.get("estado") == "nao_atendido"}
    if chaves:
        novo.setdefault("origem", {})[PEDIDO_AO_DIRETOR] = sorted(chaves)
    return sorted(chaves)


MAX_EFEITOS = 12      # o contrato do EDL (packages/schemas/edl.schema.json, efeitos.maxItems)


def caber_no_schema(edl: dict) -> list[str]:
    """21/12 (prova 17, v53: o conserto pôs de novo o GENTE e o filme ficou com 13 efeitos; o EDL saiu do contrato e o conserto
    inteiro foi jogado fora). Passou do teto: sai primeiro o efeito que nenhum item do conceito usa, do mais curto para o mais
    longo. -> notas."""
    efs = edl.get("efeitos") or []
    if len(efs) <= MAX_EFEITOS:
        return []
    refs = {str(i.get("ref")) for i in (edl.get("origem") or {}).get("itens_pedido") or [] if isinstance(i, dict) and i.get("ref")}
    dur = lambda e: (e.get("tipo") == "janela_tela", float(e.get("ate") or 0) - float(e.get("de") or 0))   # noqa: E731 - texto antes da janela
    sobra = sorted((e for e in efs if str(e.get("id")) not in refs), key=dur)
    sobra += sorted((e for e in efs if str(e.get("id")) in refs), key=dur)
    tirar = {id(e) for e in sobra[:len(efs) - MAX_EFEITOS]}
    edl["efeitos"] = [e for e in efs if id(e) not in tirar]
    return [f"efeito {e.get('id')} ({e.get('tipo')} «{str(e.get('texto') or '')[:30]}») sai: o filme passava de {MAX_EFEITOS} efeitos"
            for e in efs if id(e) in tirar]


def desistir_do_item(edl: dict, it: dict, desc: str, motivo: str) -> str:
    """O item sai da conta da conferência (fica no relatório como desistido) e o efeito que caiu fora do lugar sai do filme."""
    e = None
    try:
        from motor.etapas.qa import pedido_atendido as PA
        e = PA._efeito_no_edl(edl, it)
    except Exception:  # noqa: BLE001
        e = None
    if e is not None:
        chave = "motion" if it.get("efeito") == "texto_atras" else "efeitos"
        edl[chave] = [x for x in edl.get(chave) or [] if x is not e]
    it["desistido"] = motivo[:240]
    return f"pedido «{desc}»: sai do filme ({motivo[:160]}; o diretor já tentou e não coube)"


def _plano_de(edl: dict, pid) -> dict | None:
    return next((p for p in edl.get("planos") or [] if p.get("id") == pid), None)


def _reforcar(edl: dict, e: dict, tipo: str) -> str:
    """O efeito existe mas o olho não o reconheceu: mais tempo no ar (até o fim do plano) e mais presença."""
    p = _plano_de(edl, e.get("plano"))
    fim = float(p["t1"]) if p else float(e["ate"])
    de = float(e["de"])
    e["ate"] = round(max(float(e["ate"]), min(fim, de + max(3.5, 1.5 * (float(e["ate"]) - de)))), 3)   # +50%, até o fim do plano
    if tipo == "texto_objeto":
        e["tamanho"] = round(min(0.16, float(e.get("tamanho") or 0.075) * 1.35), 3)
    elif tipo == "janela_tela":
        e["brilho"] = round(min(1.0, float(e.get("brilho", 0.55)) + 0.25), 2)
        e["reflexo"] = round(max(0.0, float(e.get("reflexo", 0.12)) - 0.06), 2)
    return f"{de:.1f}-{e['ate']:.1f} s".replace(".", ",")


ANCORAS_FONE = ("orelha", "orelha_esq", "orelha_dir")


def e_do_fone(it: dict) -> bool:
    spec = it.get("spec") or {}
    return spec.get("ancora") in ANCORAS_FONE or bool(re.search(r"\b(?:fone|headset|concha)\b", str(it.get("descricao") or "").lower()))


def fonte_do_fone(edl: dict, sem: str | None = None) -> str | None:
    """19/12 (prova 11: «GENTE» entrou no ouvido do anfitrião, sem fone). A câmera de quem usa o fone é a dos outros efeitos do
    conceito (a janela que vira tela, a palavra que sai do microfone do headset): a fonte com mais efeitos, fora o próprio item."""
    planos = {p.get("id"): p for p in edl.get("planos") or []}
    conta: dict[str, int] = {}
    for e in edl.get("efeitos") or []:
        if e.get("id") == sem or e.get("tipo") not in ("janela_tela", "texto_objeto"):
            continue
        if e.get("tipo") == "texto_objeto" and e.get("ancora") in ANCORAS_FONE:
            continue
        p = planos.get(e.get("plano"))
        if p and p.get("fonte"):
            conta[p["fonte"]] = conta.get(p["fonte"], 0) + 1
    return max(conta, key=conta.get) if conta else None


def _plano_do_fone(edl: dict, it: dict, fonte: str, dur: float, sem: str | None = None) -> tuple[dict, float, float] | None:
    """O plano da câmera do fone mais perto do tempo pedido (ou do bloco), com folga para o efeito."""
    q = it.get("quando") or []
    blocos = {b.get("id"): b for b in edl.get("blocos") or []}
    b = blocos.get(it.get("bloco")) or {}
    alvo = float(q[0]) if q and q[0] is not None else float(b.get("t0") or 0.0)
    cands = [p for p in edl.get("planos") or [] if p.get("fonte") == fonte and "~" not in str(p.get("id"))
             and float(p["t1"]) - float(p["t0"]) >= EFEITO_MIN_S + 0.1]
    if not cands:
        return None
    def dist(p):
        a, bb = float(p["t0"]), float(p["t1"])
        return 0.0 if a <= alvo <= bb else min(abs(a - alvo), abs(bb - alvo))
    p = min(cands, key=dist)
    a, bb = float(p["t0"]), float(p["t1"])
    de = min(max(a + 0.1, alvo), bb - EFEITO_MIN_S)
    return p, round(de, 3), round(min(bb - 0.05, de + dur), 3)


def _na_palavra_do_item(edl: dict, it: dict, dur: float) -> tuple[dict, float, float] | None:
    """22/12: o efeito que ficou de fora volta na PALAVRA dele («pega marido»), no plano de quem fala, não no plano mais longo. A palavra
    vem da legenda, que é o que a fala diz no tempo do filme; repetida, vale a do bloco do item."""
    from motor.etapas import camadas as CAM
    spec = it.get("spec") or {}
    alvo = str(spec.get("na_palavra") or (spec.get("texto") if it.get("efeito") == "texto_objeto" else "") or "").strip()
    pal = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
    if not alvo or not pal:
        return None
    b = next((x for x in edl.get("blocos") or [] if x.get("id") == it.get("bloco")), None)
    jan = (float(b["t0"]), float(b["t1"])) if b else None
    a = CAM.achar(alvo, [[float(w[0]), float(w[1]), str(w[2])] for w in pal], perto=jan[0] if jan else 0.0, janela=jan)
    if not a["achou"] or (jan and not jan[0] - 0.05 <= float(a["t"]) < jan[1] + 0.05):       # dita só em outro bloco: não é a hora dele
        return None
    t = CAM.instante(a)
    v = next((x for x in edl.get("voz") or [] if float(x["t0"]) - 0.05 <= a["t"] < float(x["t1"])), None)
    p = next((x for x in edl.get("planos") or [] if "~" not in str(x.get("id")) and float(x["t0"]) - 1e-3 <= t < float(x["t1"])
              and (v is None or x.get("fonte") == v.get("fonte"))), None)
    if p is None or float(p["t1"]) - t < EFEITO_MIN_S:
        return None
    return p, round(t, 3), round(min(t + dur, float(p["t1"])), 3)


def _anfitriao(edl: dict, it: dict) -> tuple[dict, float, float] | None:
    """Plano de fala para o efeito que ficou de fora: o mais longo com voz da mesma fonte por cima, do bloco do item primeiro.
    19/12: a palavra que ENTRA no fone vai para a câmera de quem usa o fone (`fonte_do_fone`), não para quem fala."""
    spec = it.get("spec") or {}
    if e_do_fone(it):
        f = fonte_do_fone(edl)
        if f:
            lugar = _plano_do_fone(edl, it, f, float(spec.get("dur") or EFEITO_DUR_PADRAO.get(it.get("efeito"), 2.5)))
            if lugar:
                return lugar
    dur = float(spec.get("dur") or EFEITO_DUR_PADRAO.get(it.get("efeito"), 2.5))
    na_hora = _na_palavra_do_item(edl, it, dur)
    if na_hora:
        return na_hora
    cands = []
    for p in edl.get("planos") or []:
        if "~" in str(p.get("id")):
            continue
        for v in edl.get("voz") or []:
            if v.get("fonte") != p.get("fonte"):
                continue
            a, b = max(float(p["t0"]), float(v["t0"])), min(float(p["t1"]), float(v["t1"]))
            if b - a < EFEITO_MIN_S:
                continue
            prefer = (v.get("fala") == spec.get("sobre")) * 2 + (v.get("bloco") == it.get("bloco"))
            cands.append((prefer, b - a, p, a, min(a + dur, b)))
    if not cands:
        return None
    _, _, p, de, ate = max(cands, key=lambda c: (c[0], c[1]))
    return p, round(de, 3), round(ate, 3)


def _inserir_efeito(edl: dict, it: dict) -> str | None:
    tipo, spec = it.get("efeito"), it.get("spec") or {}
    txt = str(spec.get("texto") or "").strip()
    if tipo not in ("texto_objeto", "texto_atras") or not txt:
        return None
    lugar = _anfitriao(edl, it)
    if lugar is None:
        return None
    p, de, ate = lugar
    ids = {e.get("id") for e in edl.get("efeitos") or []} | {m.get("id") for m in edl.get("motion") or []}
    k = 0
    while (eid := f"ef_{it.get('bloco') or 'x'}_c{k}") in ids:
        k += 1
    if tipo == "texto_objeto":
        sentido = spec.get("sentido") or "sai"
        e = {"id": eid, "tipo": "texto_objeto", "bloco": it.get("bloco"), "de": de, "ate": ate, "plano": p["id"], "rastrear": True,
             "texto": txt[:80], "sentido": sentido, "ancora": spec.get("ancora") or "boca", "ponto": spec.get("ponto") or None,
             "destino": [0.5, 0.22 if sentido == "sai" else 0.16]}
        if e["ancora"] == "ponto" and not e["ponto"]:
            e["ponto"] = [0.5, 0.5]
        edl.setdefault("efeitos", []).append(e)
    else:
        modelo_de = next((m for m in edl.get("motion") or [] if m.get("atras")), None) or \
            next((m for m in edl.get("motion") or [] if m.get("id") == "gancho"), None)
        if modelo_de is None:
            return None
        pal = txt.upper().split()
        meio = (len(pal) + 1) // 2
        linhas = [" ".join(pal[:meio]), " ".join(pal[meio:])] if len(pal) > 3 else [" ".join(pal)]
        y = ((modelo_de.get("props") or {}).get("y") if modelo_de.get("atras") else None) or 0.30
        edl.setdefault("motion", []).append({"id": eid, "modelo": modelo_de["modelo"], "de": de, "ate": ate, "atras": True,
                                             "props": {"sobrelinha": None, "linhas": [x for x in linhas if x], "y": y}})
    it.update(ref=eid, quando=[de, ate], entrou=True, plano=p["id"])
    it.pop("motivo", None)
    return f"{de:.1f}-{ate:.1f} s no plano {p['id']}".replace(".", ",")


# 18/12 (decisão da produção, prova 7): o NÚCLEO do conceito não sai calado. A janela que vira tela é obrigatória e ao menos um
# texto ligado ao fone ou ao microfone (texto_objeto / texto_atras) também. Antes de desistir da janela, o conserto procura no
# próprio material um plano do filme em que a janela aparece de verdade (o detector da montagem nos quadros da fonte) e muda o
# efeito para lá. Núcleo que ainda assim não cabe é entregue com o motivo bem à vista (riscos da versão) e a produção decide.
NUCLEO_TEXTO = ("texto_objeto", "texto_atras")
JANELA_PLANOS_MAX = 10            # planos do filme olhados (3 quadros cada) antes de desistir da janela
JANELA_DUR_MIN = 1.5


def _quadro_da_fonte(arq: str, s: float, p: dict):
    """Um quadro da fonte no segundo `s`, no recorte 9:16 do plano (zoom e centro do 1o `enquadre`), em 540x960. None se não ler."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(arq))
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, s) * 1000.0)
        ok, img = cap.read()
        cap.release()
        if not ok or img is None:
            return None
        h, w = img.shape[:2]
        k = (p.get("enquadre") or [[0, 1.0, 0.5, 0.5]])[0]
        zoom, cx, cy = (float(k[1]), float(k[2]), float(k[3])) if len(k) >= 4 else (1.0, 0.5, 0.5)
        ch = h / max(zoom, 1.0)
        cw = min(w, ch * 9 / 16)
        ch = cw * 16 / 9 if cw < ch * 9 / 16 else ch
        x0 = int(min(max(cx * w - cw / 2, 0), w - cw))
        y0 = int(min(max(cy * h - ch / 2, 0), h - ch))
        return cv2.resize(img[y0:y0 + int(ch), x0:x0 + int(cw)], (540, 960))
    except Exception:  # noqa: BLE001 - quadro que não lê só tira o plano da lista
        return None


def mudar_janela(edl: dict, it: dict, e: dict, fontes, detectar=None, ler=None) -> str | None:
    """A janela_tela que a montagem não fez (sem janela no quadro) ou que caiu fora do tempo vai para o plano do filme mais perto
    do tempo pedido em que a janela aparece nos quadros da fonte. -> a nota, ou None (nenhum plano com janela)."""
    if fontes is None or e is None:
        return None
    if detectar is None:
        from motor.etapas.montagem import efeitos as EFE
        detectar = EFE.detectar_janela_estavel
    ler = ler or _quadro_da_fonte
    q = it.get("quando") or [e.get("de"), e.get("ate")]
    alvo = float(q[0] if q and q[0] is not None else e.get("de") or 0.0)
    dur = max(JANELA_DUR_MIN, min(float(e.get("ate") or 0) - float(e.get("de") or 0), 4.0))
    # 23/12 (açougue v21): a janela foi parar em cima da FOTO de banco do churrasco: plano de apoio não tem quem apresente nada
    cands = [p for p in edl.get("planos") or [] if p.get("id") != e.get("plano") and p.get("fonte") and p.get("origem") != "apoio"
             and float(p["t1"]) - float(p["t0"]) >= JANELA_DUR_MIN + 0.2]
    def dist(p):
        a, b = float(p["t0"]), float(p["t1"])
        return 0.0 if a <= alvo <= b else min(abs(a - alvo), abs(b - alvo))
    for p in sorted(cands, key=dist)[:JANELA_PLANOS_MAX]:
        try:
            arq = fontes.video(p["fonte"])
        except Exception:  # noqa: BLE001, S112
            continue
        a, b = float(p["t0"]), float(p["t1"])
        s0, vel = float(p.get("s0") or 0.0), float(p.get("vel") or 1.0)
        amostras = [x for x in (ler(str(arq), s0 + f * (b - a) * vel, p) for f in (0.1, 0.5, 0.9)) if x is not None]
        if len(amostras) < 2:
            continue
        quad, _ = detectar(amostras)
        if quad is None:
            continue
        de = round(min(max(a + 0.1, alvo), b - JANELA_DUR_MIN), 3)
        ate = round(min(b - 0.05, de + dur), 3)
        # 22/12: de onde a direção a tirou fica anotado (uma vez): se lá na frente o cartão não couber, ela volta para a frase dela
        edl.setdefault("origem", {}).setdefault(JANELA_VEIO, {}).setdefault(str(e.get("id")), [e.get("de"), e.get("ate"), e.get("plano")])
        e.update(de=de, ate=ate, plano=p["id"], quad=None)
        it.update(quando=[de, ate], plano=p["id"], entrou=True)
        it.pop("motivo", None)
        return f"{de:.1f}-{ate:.1f} s no plano {p['id']} (a janela aparece nos quadros da fonte)".replace(".", ",")
    return None


JANELA_VEIO = "janela_veio"          # edl.origem[JANELA_VEIO] = {id do efeito: [de, ate, plano] de antes de `mudar_janela`}
CARTAO_NAO_COUBE = "o cartão não coube"
_RE_CABE_EM = re.compile(r"cabe em x (\d,\d+) y (\d,\d+) l (\d,\d+)")      # montagem/janela_visao.PEDE_LUGAR


def _lugar_do_cartao_sem_camadas(edl: dict, p: dict, de: float, ate: float, fontes, ler=None) -> list | None:
    """Onde o cartão cabe no plano `p` entre `de` e `ate` olhando só os ROSTOS dos quadros da fonte (a legenda e o texto de tela dão
    lugar depois). None = sem as fontes, sem quadro, sem detector ou rosto no quadro todo."""
    if fontes is None or p is None or not p.get("fonte"):
        return None
    try:
        from motor.etapas.montagem import efeitos as EFE
        arq = fontes.video(p["fonte"])
        s0, vel, t0 = float(p.get("s0") or 0.0), float(p.get("vel") or 1.0), float(p["t0"])
        amostras = [x for x in ((ler or _quadro_da_fonte)(str(arq), s0 + (de + f * (ate - de) - t0) * vel, p) for f in (0.05, 0.3, 0.5, 0.7, 0.95)) if x is not None]
        if len(amostras) < 2:
            return None
        fmt = edl.get("formato") or {}
        lugar, _ = EFE.lugar_do_cartao(amostras, None, int(fmt.get("w") or 1080), int(fmt.get("h") or 1920))
        return lugar
    except Exception:  # noqa: BLE001 - sem medir, o conserto não inventa um lugar
        return None


def abrir_lugar_ao_cartao(edl: dict, it: dict, e: dict, motivo: str, fontes=None, ler=None) -> str | None:
    """22/12 (açougue v17 e v18: «o cartão não coube (não sobra canto livre)» e o conserto apagou a janela pedida pelo dono). O cartão
    vale mais que a legenda e o texto de tela do trecho: o conserto RESERVA o lugar dele no efeito (`quad` + `cartao`: a montagem
    desenha ali sem procurar de novo) e a legenda e o texto dão a vez (`camadas.dar_lugar_ao_cartao`). A janela que `mudar_janela`
    tinha levado para outro plano volta antes para a frase dela, se lá o cartão cabe. O lugar vem da própria montagem («cabe em x .. y ..
    l ..») ou dos rostos nos quadros da fonte. -> a nota, ou None quando nem sem legenda e texto há canto (rosto no quadro todo)."""
    from motor.etapas import camadas as CAM
    o = edl.setdefault("origem", {})
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w") or 1080), int(fmt.get("h") or 1920)
    onde = []                                                 # (de, ate, plano, lugar já medido pela montagem)
    veio = (o.get(JANELA_VEIO) or {}).get(str(e.get("id")))
    if not veio:
        # (conferência de 22/12, açougue v17 de verdade) a janela que mudou de plano ANTES de haver `janela_veio` também volta: o rastro
        # do resolvedor (`origem.efeitos_assinatura`) guarda o plano em que a direção a pôs (a frase do pedido). Sem isto o cartão era
        # reservado no plano para onde o conserto antigo a tinha levado («pra um pós-ceia», não «contrafilé»)
        r = next((x for x in o.get("efeitos_assinatura") or [] if isinstance(x, dict) and x.get("id") == e.get("id") and x.get("plano")), None)
        p0 = _plano_de(edl, r["plano"]) if r else None
        if p0 is not None and r["plano"] != e.get("plano"):
            try:
                dur = max(float(e["ate"]) - float(e["de"]), float((r.get("spec") or {}).get("dur") or 0.0))
                veio = [float(p0["t0"]), min(float(p0["t1"]), float(p0["t0"]) + dur), r["plano"]]
            except (TypeError, ValueError):
                veio = None
    if isinstance(veio, list) and len(veio) == 3 and _plano_de(edl, veio[2]) is not None and veio[2] != e.get("plano"):
        p0 = _plano_de(edl, veio[2])
        try:
            a, b = max(float(veio[0]), float(p0["t0"])), min(float(veio[1]), float(p0["t1"]))
            if b - a >= EFEITO_MIN_S:
                onde.append((round(a, 3), round(b, 3), p0, None))
        except (TypeError, ValueError):
            pass
    m = _RE_CABE_EM.search(str(motivo or ""))
    medido = None
    if m:
        x, y, lar = (float(v.replace(",", ".")) for v in m.groups())
        from motor.etapas.montagem import efeitos as EFE
        alt = lar * EFE.CARTAO_ASPECTO * W / H
        if 0 <= x and x + lar <= 1 and 0 <= y and y + alt <= 1 and lar > 0.1:
            medido = [[round(x, 4), round(y, 4)], [round(x + lar, 4), round(y, 4)], [round(x + lar, 4), round(y + alt, 4)], [round(x, 4), round(y + alt, 4)]]
    onde.append((float(e["de"]), float(e["ate"]), _plano_de(edl, e.get("plano")), medido))
    for de, ate, p, lugar in onde:
        lugar = lugar or _lugar_do_cartao_sem_camadas(edl, p, de, ate, fontes, ler)
        if not lugar:
            continue
        voltou = p is not None and p.get("id") != e.get("plano")
        e.update(de=de, ate=ate, plano=p["id"] if p else e.get("plano"), quad=lugar, cartao=True,
                 regiao_origem="cartão pedido pelo dono: a legenda e o texto de tela dão lugar")
        it.update(quando=[de, ate], plano=e.get("plano"), entrou=True)
        it.pop("motivo", None)
        cederam = CAM.dar_lugar_ao_cartao(edl, e)
        return ((f"a janela volta para a frase dela (plano {p['id']}) e " if voltou else "") + f"o cartão ganha lugar reservado de {de:.1f} a {ate:.1f} s "
                f"(x {lugar[0][0]:.2f}, y {lugar[0][1]:.2f})".replace(".", ",") + ": " + ("; ".join(cederam) if cederam else "nada precisou sair do caminho"))
    return None


def marcar_nucleo(edl: dict) -> list[str]:
    """Itens do núcleo que saíram do filme viram risco da versão, em frase simples (a produção decide). -> os riscos novos."""
    itens = [i for i in (edl.get("origem") or {}).get("itens_pedido") or [] if isinstance(i, dict)]
    fora = [i for i in itens if i.get("desistido") and i.get("efeito") == "janela_tela" and not i.get("de_proposito")]
    textos = [i for i in itens if i.get("efeito") in NUCLEO_TEXTO]
    if textos and all(i.get("desistido") for i in textos):
        fora += textos
    novos = []
    for i in fora:
        i["nucleo"] = True
        novos.append(f"NÚCLEO DO CONCEITO FORA DO FILME: «{str(i.get('descricao') or i.get('id'))[:120]}»: {i['desistido']}"
                     " (entregue assim para a produção decidir)")
    if novos:
        qa = edl.setdefault("qa", {})
        qa["riscos"] = [r for r in qa.get("riscos") or [] if not str(r).startswith("NÚCLEO DO CONCEITO")] + novos
    return novos


def consertar_itens_pedido(edl: dict, linhas: list[dict], fontes=None) -> tuple[list[str], list[str]]:
    """(o que foi consertado, o que fica para o diretor). Mexe no `edl` no lugar (o chamador passa a cópia)."""
    notas, falta = [], []
    o = edl.setdefault("origem", {})
    itens = {i.get("id"): i for i in o.get("itens_pedido") or [] if isinstance(i, dict)}
    ja_diretor = {str(x) for x in o.get(PEDIDO_AO_DIRETOR) or []}
    # a própria versão é uma direção de CORREÇÃO (nasceu de outra pelo diretor pago): o que falha nela o diretor já tentou,
    # mesmo numa linhagem gravada antes da anotação existir
    dir_correcao = bool(o.get("de")) and not o.get("manual") and o.get("cerebro") not in (None, "conserto_local", "direcao_manual", "reencaixe")
    dir_correcao = dir_correcao or bool((o.get("reencaixe") or {}).get("correcao"))      # 22/12: a direção guardada já era de correção
    for y in linhas or []:
        if not isinstance(y, dict) or y.get("estado") != "nao_atendido":
            continue
        it = itens.get(y.get("id"))
        desc = str(y.get("descricao") or y.get("id"))
        if it is None:
            falta.append(f"«{desc}»: item fora da lista desta versão")
            continue
        n_antes = len(falta)
        motivo_y = str(y.get("motivo") or "")
        if it.get("efeito") == "janela_tela" and CARTAO_NAO_COUBE in motivo_y and not it.get("desistido"):
            # 22/12 (açougue v18): «o cartão não coube» por causa de legenda ou texto de tela nunca se resolve apagando o efeito pedido
            # pelo dono: o lugar dele é reservado e a legenda e o texto dão a vez; uma vez por efeito. Só quando nem com a tela limpa
            # há canto (rosto no quadro todo: a montagem não diz «cabe em» e os quadros da fonte confirmam) o item segue o caminho
            # de sempre (outro plano; o diretor; e, se ele já tentou, sai com o aviso de núcleo à vista)
            from motor.etapas.qa import pedido_atendido as PA
            e_c = PA._efeito_no_edl(edl, it)
            mem = o.setdefault(MEMORIA_PEDIDO, {})
            nota = None
            if e_c is not None and not mem.get("lugar:" + str(e_c.get("id"))):
                nota = abrir_lugar_ao_cartao(edl, it, e_c, motivo_y, fontes)
                if nota:
                    mem["lugar:" + str(e_c.get("id"))] = 1
            if nota:
                notas.append(f"pedido «{desc}»: {nota}")
                continue
        if o.get(VOLTA_FINAL_ORIGEM):
            # 18/12 (prova 10): na volta final não há mais reforço nem nova tentativa: o item que ainda falha sai da conta.
            # 21/12 (prova 16, v51): a janela também (regra da produção: «o núcleo nunca some calado; se o material não deixar,
            # entrega com aviso visível»): o efeito torto sai do filme e `marcar_nucleo` põe o NÚCLEO FORA DO FILME nos riscos
            notas.append(desistir_do_item(edl, it, desc, str(y.get("motivo") or y.get("justificativa") or "não apareceu no filme")))
            continue
        if it.get("efeito") == "janela_tela" and y.get("por") == "olho" and not y.get("cartao") and fontes is not None:
            # 23/12 (açougue v19 e v20): a montagem colou o vídeo numa «tela» que não existe e o olho não viu janela nenhuma. Reforçar o
            # mesmo lugar errado custava uma montagem inteira e a volta seguinte levava a janela para outra frase. O cartão com lugar
            # marcado resolve já na primeira volta; uma vez por efeito
            from motor.etapas.qa import pedido_atendido as PA
            e_c = PA._efeito_no_edl(edl, it)
            mem = o.setdefault(MEMORIA_PEDIDO, {})
            if e_c is not None and not e_c.get("quad") and not mem.get("lugar:" + str(e_c.get("id"))):
                nota = abrir_lugar_ao_cartao(edl, it, e_c, "", fontes)
                if nota:
                    mem["lugar:" + str(e_c.get("id"))] = 1
                    notas.append(f"pedido «{desc}»: {nota}")
                    continue
        _um_item(edl, o, it, y, desc, notas, falta)
        if len(falta) > n_antes and it.get("efeito") == "janela_tela":
            from motor.etapas.qa import pedido_atendido as PA
            onde = mudar_janela(edl, it, PA._efeito_no_edl(edl, it), fontes)
            if onde:
                falta.pop()
                notas.append(f"pedido «{desc}»: a janela vai para outro plano ({onde})")
                continue
        if len(falta) > n_antes and (dir_correcao or chave_item_pedido(it) in ja_diretor):
            if it.get("efeito") == "janela_tela":
                # 22/12 (açougue v16): antes de tirar a janela que o olho não vê e que não tem outro plano, ela vira um cartão com o
                # lugar marcado (a montagem desenha ali sem depender de detector nem de visão); uma vez por efeito
                from motor.etapas.qa import pedido_atendido as PA
                e_c = PA._efeito_no_edl(edl, it)
                mem = o.setdefault(MEMORIA_PEDIDO, {})
                if e_c is not None and not e_c.get("quad") and not mem.get("lugar:" + str(e_c.get("id"))):
                    nota = abrir_lugar_ao_cartao(edl, it, e_c, "", fontes)
                    if nota:
                        mem["lugar:" + str(e_c.get("id"))] = 1
                        falta.pop()
                        notas.append(f"pedido «{desc}»: {nota}")
                        continue
            motivo = falta.pop().split(": ", 1)[-1]
            notas.append(desistir_do_item(edl, it, desc, motivo))
    marcar_nucleo(edl)
    return notas, falta


def _um_item(edl: dict, o: dict, it: dict, y: dict, desc: str, notas: list, falta: list) -> None:
    """Um item do conceito não atendido: reforça, põe de novo ou anota em `falta` o que fica para o diretor."""
    from motor.etapas.qa import pedido_atendido as PA
    tipo = it.get("efeito")
    e = PA._efeito_no_edl(edl, it)
    if e is not None and tipo == "texto_objeto" and e_do_fone(it):
        # 19/12 (prova 11): a palavra do fone sobre quem não usa fone vai para a câmera do fone (uma vez por item)
        f = fonte_do_fone(edl, sem=e.get("id"))
        planos = {p.get("id"): p for p in edl.get("planos") or []}
        atual = (planos.get(e.get("plano")) or {}).get("fonte")
        mem = o.setdefault(MEMORIA_PEDIDO, {})
        if f and atual != f and not mem.get("fone:" + str(e.get("id"))):
            lugar = _plano_do_fone(edl, it, f, max(EFEITO_MIN_S, float(e["ate"]) - float(e["de"])))
            if lugar:
                p, de, ate = lugar
                e.update(de=de, ate=ate, plano=p["id"])
                it.update(quando=[de, ate], plano=p["id"])
                mem["fone:" + str(e.get("id"))] = 1
                notas.append(f"pedido «{desc}»: a palavra vai para a câmera de quem usa o fone ({de:.1f}-{ate:.1f} s no plano {p['id']})"
                             .replace(".", ",", 2))
                return
    if e is not None and y.get("por") == "olho":
        mem = o.setdefault(MEMORIA_PEDIDO, {})
        n = int(mem.get(e["id"], 0))
        if n >= REFORCO_PEDIDO_MAX:
            falta.append(f"«{desc}»: reforçado e o olho ainda não vê ({y.get('justificativa') or 'sem justificativa'})")
            return
        onde = _reforcar(edl, e, tipo)
        mem[e["id"]] = n + 1
        it["quando"] = [e["de"], e["ate"]]
        notas.append(f"pedido «{desc}»: efeito reforçado ({onde}, mais tempo no ar e mais presença)")
        return
    if e is not None and tipo == "janela_tela" and re.search(r"nenhuma janela/tela achada no quadro(?! e o cartão)", str(y.get("motivo") or "")):
        # 22/12 (açougue, v8): esse filme foi montado quando a janela só existia com uma tela na cena. A montagem de hoje abre o vídeo
        # num cartão: monta de novo, uma vez; se nem o cartão couber, o motivo muda e o item segue o caminho de sempre
        mem = o.setdefault(MEMORIA_PEDIDO, {})
        if not mem.get("cartao:" + str(e.get("id"))):
            mem["cartao:" + str(e.get("id"))] = 1
            notas.append(f"pedido «{desc}»: {NOTA_CARTAO}")
            return
    if e is not None:
        falta.append(f"«{desc}»: {y.get('motivo') or 'o efeito não saiu'} (o diretor escolhe outro plano ou passa a região)")
        return
    onde = _inserir_efeito(edl, it)
    if onde:
        notas.append(f"pedido «{desc}»: efeito posto de novo ({onde})")
    else:
        falta.append(f"«{desc}»: {y.get('motivo') or 'o efeito não entrou'}; sem conserto local "
                     + ("(a tela da janela precisa do diretor: outro plano ou outro momento)" if tipo == "janela_tela"
                        else "(nenhum plano de fala com espaço)"))


# ================================================================== 17/12 (onda 12): a fala travada e os consertos de imagem
# Prova real do filme 1 (p_03f1398673): a v35 juntou «gestão» com a peça seguinte (mesma gravação) e o portão passou; a v36 montou e
# a conferência segurou por imagem, legenda, cor e som de fundo (estab_borda, legenda_contraste, voz_natural, cor_medida, legenda
# sobre o rosto e os efeitos pedidos). cor_medida não tinha conserto local: a volta foi ao diretor pago (v37), que escolheu de novo
# o corte em «gestão» (desfez o conserto da fala) e o editor parou. Regra do dono: defeito conhecido se resolve no próprio filme,
# sem rodadas; nunca uma volta desfaz o que já foi resolvido. Daqui para a frente:
# - quando o que barra é só imagem, legenda, cor ou som de fundo (CHECAGENS_SEM_FALA), a lista de voz fica TRAVADA: o conserto
#   local age sem diretor; se o diretor for inevitável, ele recebe as falas da direção anterior (`travar_falas`, o resolvedor
#   resolve as mesmas peças) e só muda imagem e texto;
# - as pontas de voz consertadas (juntadas, recuadas, firmes) e os trechos tirados ficam na linhagem (`origem.pontas_consertadas`,
#   `origem.trechos_tirados`) e são reaplicados na direção seguinte do mesmo pedido (`herdar_consertos_de_fala`);
# - cor_medida tem conserto local (`compensar_saturacao`: `sat_comp` no plano, aplicado pela montagem depois do look).
CHECAGENS_SEM_FALA = frozenset({
    "estab_borda", "legenda_contraste", "legenda_sobre_rosto", "cor_medida", "voz_natural",        # as cinco da prova do filme 1
    "zona_segura", "logo_100", "logo_animada", "marca_da_peca", "quadros_pretos", "telas_desfocadas",   # imagem
    "legenda_palavras",                                                                             # texto da legenda
    "true_peak", "lufs", "tom_sala_sem_voz",                                                        # som de fundo e master
    "cobertura_sintonia",                                                                           # a imagem sobre a fala
    "pedido_atendido", "variedade", "regra_memoria",
    "fatos",                                                                                        # 21/12: o preço da legenda (a fala não muda)
    "legenda_x_fala",                                                                               # 22/12: a palavra da legenda fora da fala
    "tela_cor_unica",                                                                               # 22/12: a transição gráfica que cobriu a tela
})
FALA_QUE_SAI = frozenset({"voz_externa"})      # 21/12: na volta final, a fala com voz de fora sai do filme (pode_tirar); a cortada já sai antes
ITENS_DE_FALA = frozenset({"gancho_novo", "fala_natural", "fala_mais_rapida"})   # item do pedido que muda a fala: não trava
SAT_COMP_MAX = 1.4


def fala_travada(barram: dict) -> bool:
    """O que barra é só imagem, legenda, cor ou som de fundo (nenhuma checagem de fala)? `barram` = {id: checagem}. O pedido do
    dono só trava quando nenhum item não atendido mexe na fala (gancho novo, fala mais rápida ou natural)."""
    ids = set(barram or {})
    if not ids or not ids <= CHECAGENS_SEM_FALA:
        return False
    pa = (barram or {}).get("pedido_atendido") if isinstance(barram, dict) else None
    val = pa.get("valor") if isinstance(pa, dict) and isinstance(pa.get("valor"), dict) else {}
    return not any(isinstance(x, dict) and x.get("estado") == "nao_atendido" and x.get("item") in ITENS_DE_FALA
                   for x in val.get("itens") or [])


def fala_travada_do_relatorio(qa: dict | None) -> bool:
    return fala_travada(checagens_que_barram(qa or {}))


def assinatura_voz(edl: dict) -> list:
    """A lista de voz em ordem do filme: [fonte, fala, s0, s1] por peça (o que a fala travada não deixa mudar)."""
    def n(x):
        try:
            return round(float(x), 3)
        except (TypeError, ValueError):
            return None
    return [[v.get("fonte"), v.get("fala"), n(v.get("s0")), n(v.get("s1"))]
            for v in sorted(((edl or {}).get("voz") or []), key=lambda v: float(v.get("t0") or 0.0))]


def sequencia_de_falas(edl: dict) -> list:
    """[fonte, fala] por peça, em ordem: igual quando a direção resolveu as mesmas falas (as pontas podem ter andado)."""
    return [x[:2] for x in assinatura_voz(edl)]


def travar_falas(d: dict, d_ant: dict | None) -> list[str]:
    """A direção nova recebe as falas da anterior (o resolvedor resolve as mesmas peças) e a velocidade da fala; imagem, cobertura,
    grafismo, legenda e cor ficam os da direção nova. Blocos em número diferente: os blocos da anterior inteiros (a cobertura
    deles junto), o resto da direção nova fica. -> notas (vazio = já eram as mesmas)."""
    if not isinstance(d, dict) or not isinstance(d_ant, dict) or not d_ant.get("blocos"):
        return []
    ba, bn = d_ant.get("blocos") or [], d.get("blocos") or []
    sig = lambda bs: [[(f.get("id"), f.get("de"), f.get("ate")) for f in b.get("falas") or []] for b in bs]   # noqa: E731
    notas = []
    if sig(ba) != sig(bn):
        if len(ba) == len(bn):
            for b, b_ant in zip(bn, ba):
                b["falas"] = copy.deepcopy(b_ant.get("falas") or [])
            notas.append("fala travada: as falas de cada bloco voltaram às da direção anterior (só imagem e texto mudam)")
        else:
            d["blocos"] = copy.deepcopy(ba)
            notas.append("fala travada: os blocos da direção anterior voltaram inteiros (a nova mudava o número de blocos)")
    # revisão da onda 12: direção anterior sem o campo = 1,0 (o padrão do contrato); a nova não acelera a fala travada
    if float(d.get("vel_fala") or 1.0) != float(d_ant.get("vel_fala") or 1.0):
        if d_ant.get("vel_fala") is None:
            d.pop("vel_fala", None)
        else:
            d["vel_fala"] = d_ant["vel_fala"]
        notas.append("fala travada: a velocidade da fala é a da direção anterior")
    return notas


def registrar_ponta(edl: dict, fonte, s0: float, s1: float, ponta: str, s: float, como: str) -> None:
    """A ponta consertada fica na linhagem pelo TRECHO DA FONTE (a direção nova renumera as peças): fonte e o trecho da peça
    antes do conserto, a ponta e o ponto novo. `herdar_consertos_de_fala` reaplica na direção seguinte."""
    o = edl.setdefault("origem", {})
    lista = [x for x in o.get("pontas_consertadas") or [] if isinstance(x, dict)
             and not (x.get("fonte") == fonte and x.get("ponta") == ponta and abs(float(x.get("s1" if ponta == "s1" else "s0", -99)) - float(s1 if ponta == "s1" else s0)) < 0.05)]
    lista.append({"fonte": fonte, "s0": round(float(s0), 3), "s1": round(float(s1), 3), "ponta": ponta, "s": round(float(s), 3), "como": como})
    o["pontas_consertadas"] = lista[-40:]


def registrar_tirado(edl: dict, v: dict) -> None:
    o = edl.setdefault("origem", {})
    lista = [x for x in o.get("trechos_tirados") or [] if isinstance(x, dict)]
    lista.append({"fonte": v.get("fonte"), "s0": round(float(v["s0"]), 3), "s1": round(float(v["s1"]), 3),
                  "texto": str(v.get("texto") or "")[:60]})
    o["trechos_tirados"] = lista[-20:]


def _peca_do_trecho(edl: dict, x: dict, ponta: str | None = None, tol: float = 1.0) -> dict | None:
    """A peça da direção nova que é o mesmo trecho da fonte (mesma fonte, metade do trecho em comum; com `ponta`, a ponta perto
    da ponta de antes do conserto)."""
    try:
        a, b = float(x["s0"]), float(x["s1"])
    except (KeyError, TypeError, ValueError):
        return None
    melhor, nota = None, 0.0
    for v in edl.get("voz") or []:
        if v.get("fonte") != x.get("fonte"):
            continue
        comum = min(b, float(v["s1"])) - max(a, float(v["s0"]))
        if comum <= 0.5 * min(b - a, float(v["s1"]) - float(v["s0"])):
            continue
        if ponta and abs(float(v[ponta]) - float(x[ponta])) > tol and abs(float(v[ponta]) - float(x["s"])) > 0.02:
            continue
        if comum > nota:
            melhor, nota = v, comum
    return melhor


PONTA_ACUSADA_TOL = 0.35   # s: a ponta acusada pela fala_cortada (s medido na fonte) bate com a consertada


def pontas_acusadas(qa: dict | None) -> list[tuple]:
    """[(fonte, s)] das pontas que a fala_cortada do relatório acusou (problemas e não verificadas)."""
    out = []
    for c in (qa or {}).get("checagens") or []:
        if c.get("id") != "fala_cortada" or c.get("ok"):
            continue
        val = c.get("valor") if isinstance(c.get("valor"), dict) else {}
        for it in (val.get("problemas") or []) + (val.get("nao_verificadas") or []):
            if isinstance(it, dict) and it.get("fonte") and isinstance(it.get("s"), (int, float)):
                out.append((it["fonte"], float(it["s"])))
    return out


def herdar_consertos_de_fala(novo: dict, ant: dict | None, fontes=None, cfg=None, evitar=None) -> list[str]:
    """Na direção nova de uma correção: as pontas consertadas na linhagem (`origem.pontas_consertadas` e as firmes da anterior) e
    os trechos tirados voltam a valer. O trecho tirado que a direção devolveu sai de novo (quando o roteiro fecha sem ele); a
    ponta que voltou ao corte de antes do conserto vai ao ponto consertado pelo ajuste dos cortes (`cortes.ajustar_edl` com
    `forcar`: o resto do filme anda no mapa de tempo). Sem as fontes, a lista fica na linhagem e o motivo vai nas notas.
    Revisão da onda 12: `evitar` = [(fonte, s)] das pontas que a conferência da versão anterior acusou (fala_cortada): a ponta
    consertada ali NÃO estava resolvida, e reaplicá-la desfaria o que a direção nova escolheu para consertar."""
    o_ant = (ant or {}).get("origem") or {}
    pontas = [dict(x) for x in o_ant.get("pontas_consertadas") or [] if isinstance(x, dict)]
    vz_ant = {v.get("id"): v for v in (ant or {}).get("voz") or []}
    for x in o_ant.get("pontas_firmes") or []:
        v = vz_ant.get((x or {}).get("id"))
        if v is not None and x.get("ponta") in ("s0", "s1"):
            if not any(p.get("fonte") == v.get("fonte") and p.get("ponta") == x["ponta"] and abs(float(p["s"]) - float(x["s"])) < 0.02
                       for p in pontas):
                pontas.append({"fonte": v.get("fonte"), "s0": float(v["s0"]), "s1": float(v["s1"]), "ponta": x["ponta"],
                               "s": float(x["s"]), "como": "firme"})
    tirados = [dict(x) for x in o_ant.get("trechos_tirados") or [] if isinstance(x, dict)]
    notas = []
    ruins = [(f, float(sx)) for f, sx in (evitar or []) if sx is not None]
    acusadas = [x for x in pontas if any(f == x.get("fonte") and abs(sx - float(x.get("s", -99))) <= PONTA_ACUSADA_TOL for f, sx in ruins)]
    for x in acusadas:                                       # sai da linhagem: a próxima direção também não a reaplica
        notas.append(f"a ponta consertada em {float(x['s']):.2f} s ({x.get('fonte')}) foi acusada pela conferência: fica a da "
                     "direção nova".replace(".", ",", 1))
    pontas = [x for x in pontas if x not in acusadas]
    o = novo.setdefault("origem", {})
    if pontas:
        o["pontas_consertadas"] = pontas[-40:]
    else:
        o.pop("pontas_consertadas", None)
    if tirados:
        o["trechos_tirados"] = tirados[-20:]
    for t in tirados:
        v = _peca_do_trecho(novo, t)
        if v is None:
            continue
        voz = sorted(novo.get("voz") or [], key=lambda q: float(q["t0"]))
        if voz and voz[-1] is v:
            continue                                         # a última peça não sai por aqui (tirar_trecho emenda na seguinte)
        ok, porque = pode_tirar(novo, v, diretor_ja=True)    # já saiu uma vez e o diretor o pôs de volta
        if ok:
            notas.append("trecho tirado no conserto continua fora: " + tirar_trecho(novo, v))
        else:
            notas.append(f"o trecho tirado no conserto («{t.get('texto') or ''}») voltou na direção e não sai de novo: {porque}")
    forcar = {}
    for x in pontas:
        lado = x.get("ponta")
        if lado not in ("s0", "s1"):
            continue
        v = _peca_do_trecho(novo, x, lado)
        if v is not None and abs(float(v[lado]) - float(x["s"])) > 0.02:
            forcar.setdefault(v["id"], {})[lado] = float(x["s"])
    if not forcar:
        return notas
    if fontes is None:
        return notas + [f"{len(forcar)} ponta(s) consertada(s) na linhagem voltaram ao corte antigo e ficam para o portão (sem as fontes)"]
    try:
        from motor.etapas.montagem import cortes as C
        rel = C.ajustar_edl(novo, fontes, cfg, forcar_marca=True, forcar=forcar)
    except Exception as e:  # noqa: BLE001 - sem o ajuste, a direção segue e o portão mede a ponta
        return notas + [f"as pontas consertadas não foram reaplicadas ({type(e).__name__}: {str(e)[:120]}); o portão mede"]
    if rel.get("estado") != "ajustado":
        return notas + [f"as pontas consertadas não foram reaplicadas ({rel.get('estado')}); o portão mede"]
    _limpar_legenda(novo)
    firmes = {(x.get("fonte"), x.get("ponta"), round(float(x["s"]), 3)) for x in pontas if x.get("como") == "firme"}
    vz = {v["id"]: v for v in novo.get("voz") or []}
    for vid, pts in forcar.items():
        for lado, sx in pts.items():
            if vid in vz and (vz[vid].get("fonte"), lado, round(sx, 3)) in firmes:
                firmar_ponta(novo, vid, lado, sx)
    return notas + [(f"{vid}: " + " e ".join(("fim" if k == "s1" else "começo") + f" em {sx:.2f} s" for k, sx in sorted(pts.items()))
                     + " (ponta consertada antes; a direção nova não desfaz)").replace(".", ",") for vid, pts in sorted(forcar.items())]


def compensar_saturacao(edl: dict, valor) -> tuple[list[str], str | None]:
    """cor_medida acusou o plano mais pálido que a fonte sem a direção ter pedido (`sat` [antes, depois], look sem `dessatura`):
    o plano ganha `sat_comp` = antes / depois (com 2% de folga, até SAT_COMP_MAX), que a montagem aplica depois do look
    (montagem/planos.com_sat_comp). Altas estouradas, pretos esmagados e pele não têm conserto no EDL (a pele é da montagem:
    planos.decidir_pele). -> (notas, motivo do que ficou)."""
    from motor.etapas import cor as CR
    itens = valor if isinstance(valor, list) else []
    por_id = {p["id"]: p for p in edl.get("planos") or []}
    notas, sem, outros = [], [], 0
    for it in itens:
        if not isinstance(it, dict):
            continue
        sat = it.get("sat")
        if not (isinstance(sat, (list, tuple)) and len(sat) == 2 and sat[0] is not None and sat[1] is not None):
            outros += 1
            continue
        a, d = float(sat[0]), float(sat[1])
        if a < 0.03 or d >= a * CR.SAT_TOLERANCIA or CR.dessatura(it.get("look") or "neutro"):
            continue
        p = por_id.get(it.get("plano"))
        if p is None:
            sem.append(str(it.get("plano")))
            continue
        atual = float(p.get("sat_comp") or 1.0)
        novo = round(min(SAT_COMP_MAX, atual * (a / max(d, 1e-3)) * 1.02), 3)
        if novo <= atual + 0.005:
            sem.append(p["id"])
            continue
        p["sat_comp"] = novo
        notas.append(f"{p['id']}: cor volta à saturação da fonte ({d:.2f} -> {a:.2f}; compensação {novo:.2f} depois do look)".replace(".", ","))
    motivo = None
    if sem:
        motivo = f"sem compensação possível (plano fora do EDL ou já no máximo de {SAT_COMP_MAX:.1f}): {', '.join(sem[:6])}".replace(".", ",")
    elif not notas:
        motivo = "o aviso de cor não é de saturação (altas, pretos ou pele: a montagem trata)"
    return notas, motivo


MARCAS_NOTA_IMAGEM = ("reestabilizado", NOTA_MEDIR_ESTAB, "palavra-chave", "contorno escuro", "legenda sobe para cima do chip", NOTA_RECORTE,
                      "legenda sai de cima do título",
                      NOTA_TITULO_EFEITO,
                      "legenda sai de cima do rosto", "cor volta à saturação", "tom de sala sobe", "tom de sala novo", "limpeza da voz sobe")


def nota_de_imagem(f) -> bool:
    """17/12 (onda 12): a nota é de um conserto de imagem, legenda, cor ou som de fundo (CONSERTOS_IMAGEM)?"""
    return any(m in str(f) for m in MARCAS_NOTA_IMAGEM)
