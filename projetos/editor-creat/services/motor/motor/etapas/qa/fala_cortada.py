"""fala_cortada: nenhuma peça de voz corta a fala antes de a frase terminar, nem começa no meio de um som (revisão do dono
19/11: "fala alguma coisa antes de terminar a frase, já teve o recorte"; "comum" saía "com", "tradicional" saía "tradição").

Integração de 19/11 (duas sessões fizeram a mesma checagem): uma checagem só, que REPROVA quando QUALQUER régua reprova.
Régua 1, `motor.audio_fala` (a mesma de quem corta, `ferramentas/ajustar_cortes.py`), no envelope do arquivo inteiro da fonte:
   fim com `corte_final_ok` (fala que continua depois do corte, oclusão de "t/p/k" com a voz voltando, fim sem respiro) e
   começo com `corte_inicial_ok` (corte no meio de um som; desde 20/11 também a peça que começa a menos de 150 ms do fim de
   outra fala da fonte, o resto de palavra como o "-zer" de "freezer" depois de uma oclusão).
Régua 2, a cauda da última sílaba, numa janela de 1,6 s em volta do corte: se a voz está ativa no corte e morre 50 a 450 ms
   depois (antes da palavra seguinte), o corte comeu a cauda (`medir_corte`).
Régua 3, palavra a palavra da fonte (transcrição da análise, quando existe ao lado do áudio): corte dentro de uma palavra.
Régua 4, de ouvido no mix final: voz ativa no corte e a última palavra da peça não ouvida perto do fim dela (palavra
   parecida conta como ouvida: marca ou número corrigido no EDL não bate letra a letra, `_parecida`). Com a onda calma,
   palavra não ouvida vira só observação (o Whisper erra palavra sob música).

O fim de cada peça é o fim REAL na fonte: min(s1, s0 + (t1 - t0) * vel) (peça encurtada na linha do tempo acaba antes de s1).
Peças coladas não contam na emenda: a próxima no filme é da mesma fonte, começa onde esta acaba na fonte (|Δs| < 0,03 s) E
encosta nela no filme (|Δt| < 0,02 s, a mesma tolerância da montagem para o crossfade; com vão no filme cada peça entra com fade
próprio e o corte no meio da palavra se ouve).

Diálogo (onda 4, D46, SÓ com `edl.origem.vozes == "varias"`; em "uma" e no automático nada muda): no diálogo uma pessoa
responde colada na outra e não há pausa onde cortar. A régua 1 aceita (com a nota "colada em outra pessoa, corte no vale") o fim
de peça cuja próxima fala na fonte começa a até 0,25 s do corte quando TODOS: a fala seguinte é de OUTRA pessoa (assinatura de
voz com cosseno < 0,42 em trecho >= 0,45 s, ou mediana do F0 >= 20% longe da peça); o corte está no vale (|corte - vale| <=
0,03 s, vale = mínimo do envelope em [corte - 0,15; corte + 0,15]); o vale fica >= 6 dB abaixo do pico dos 0,3 s antes; e a
última palavra da peça (transcrição da fonte) termina antes de corte + 0,04 s. O começo da peça seguinte, colado no fim da
fala da outra pessoa, tem a mesma conta espelhada (pico dos 0,3 s depois; a primeira palavra começa depois de corte - 0,04 s).
Sem transcrição da fonte não há prova: reprova. As réguas 2, 3 e 4 continuam valendo. A mesma pessoa continuando, corte fora
do vale, vale raso ou palavra passando do corte: reprova como sempre.

Dispensa: `edl.qa.cortes_confirmados` (ids que o diretor ouviu e manteve de propósito), sempre listados no detalhe. NÃO VERIFICADO (reprova e bloqueia, sem dispensa): conferência sem as fontes, áudio
da fonte que não se lê, e peça sem fala que se ouça na fonte (áudio mudo, só ruído ou mais curto que a peça: o envelope sem
fala diria "a fala já tinha terminado" e aprovaria calado).

Emenda pedida pelo dono (16/12, Super Kal p_89aa45e10e v13: "cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo mundo'"):
na fala corrida, tirar uma palavra do meio da frase SEMPRE "continua depois do corte" e "começa no meio de um som". A ponta que
está em `edl.origem.cortes_pedidos` (gravado pelo gancho `etapas/corte_pedido.py`) só vale quando o `pedido` dela é um pedido do
dono que vale AGORA, lido pela própria conferência do banco do motor pelo projeto do JOB (`pedidos_do_dono`, contexto
"projeto"; aberto ou o da rodada atual; nunca do EDL; sem o projeto do job, nenhuma marca vale), e BATE com as peças (ids consecutivos no filme, mesma fonte, vão de até 4 s, o fim e o
começo nos tempos da marca e dentro da janela das palavras da fonte: no máximo 30 ms dentro da palavra mantida; as palavras
tiradas no pedido; `corte_pedido.marcas_validas`). Essa ponta não reprova por aquelas duas frases da régua 1 e passa por uma régua própria, no áudio
da fonte (envelope de 10 ms em passos de 5 ms, banda da fala): a energia no ponto do corte fica pelo menos 12 dB abaixo do p90
dos 250 ms em volta (corte no vale entre palavras, não no meio da vogal) e o ruído do lugar (p10 de 1 s de cada lado) não salta
mais que 10 dB na emenda. As réguas 2, 3 e 4 continuam valendo nessas pontas; toda outra ponta segue a régua de sempre."""
from __future__ import annotations

import json
import pathlib
from itertools import pairwise

import numpy as np

from motor import audio_fala

ID, BLOQUEIA = "fala_cortada", True
COLADA_S = 0.03
COLADA_T_S = 0.02             # montagem/voz.py: colar_ant = |t1_ant - t0| < 0,02
SR_FALA = 16000
PASSO = 0.01                  # s por amostra do envelope da régua 2
ANTES, DEPOIS = 1.0, 0.6      # janela da régua 2 em volta do corte
CAUDA_MS = (50, 450)
# diálogo (varias, onda 4)
COLADA_OUTRA_S = 0.25         # a outra fala começa (ou acabou) a até 0,25 s do corte
VALE_JANELA_S = 0.15          # vale = mínimo do envelope em [corte - 0,15; corte + 0,15]
VALE_TOL_S = 0.03             # o corte a até 30 ms do vale
VALE_ABAIXO_DB = 6.0          # o vale >= 6 dB abaixo do pico dos 0,3 s do lado da peça
PICO_LADO_S = 0.30
PALAVRA_FOLGA_S = 0.04        # a última palavra da peça termina antes de corte + 0,04 s (a primeira começa depois de corte - 0,04)
OUTRA_COS = 0.42              # assinatura: cosseno abaixo disso = outra pessoa (o mesmo limiar de falante.LIMIAR)
OUTRA_MIN_S = 0.45            # trecho mínimo para a assinatura valer
OUTRA_TOM = 0.20              # mediana do F0 20% ou mais longe = outra pessoa
TRECHO_MAX_S = 3.0            # quanto da peça e da outra fala se ouve para comparar as vozes


def fim_na_fonte(v: dict) -> float:
    """Fim real da peça na fonte: a linha do tempo pode usar menos que s1 - s0 (peça encurtada)."""
    vel = float(v.get("vel", 1.0) or 1.0)
    s0, s1 = float(v["s0"]), float(v["s1"])
    if v.get("t0") is None or v.get("t1") is None:
        return s1
    return min(s1, s0 + (float(v["t1"]) - float(v["t0"])) * vel)


def emendas(voz: list[dict]) -> tuple[set, set]:
    """(ids cujo FIM não se confere, ids cujo COMEÇO não se confere): pares colados na fonte E no filme, na ordem do filme."""
    pecas = sorted(voz, key=lambda v: v["t0"])
    sem_fim, sem_inicio = set(), set()
    for a, b in pairwise(pecas):
        if a["fonte"] == b["fonte"] and abs(b["s0"] - fim_na_fonte(a)) < COLADA_S and abs(b["t0"] - a["t1"]) < COLADA_T_S:
            sem_fim.add(a["id"])
            sem_inicio.add(b["id"])
    return sem_fim, sem_inicio


def _palavra(texto, ultima: bool = True) -> str:
    ws = [w.strip(".,;:!?…\"'“”«»()") for w in str(texto or "").split()]
    ws = [w for w in ws if w]
    return (ws[-1] if ultima else ws[0]) if ws else "—"


# ------------------------------------------------------------------ corte na fala corrida, entre duas palavras (23/12)
VALE_ATAQUE_DB, VALE_ATAQUE_ACIMA_DB = 14.0, 4.0      # o começo colado de verdade: 15 a 16 dB abaixo da voz, 3 dB acima do limiar; no meio da vogal, 0 a 6 dB
VALE_PALAVRA_DB = 12.0        # o mesmo limite da emenda pedida pelo dono (EMENDA_LIMITE_DB, medido em fonte real)


def vale_entre_palavras(env: dict, s_arq: float) -> bool:
    """O corte em `s_arq` (tempo do arquivo) está no fundo entre duas palavras: abaixo do limiar da fala e pelo menos `VALE_PALAVRA_DB` abaixo do p90
    dos 250 ms de cada lado? No meio da vogal nunca está."""
    e, j = env["db"], int(round(s_arq / audio_fala.PASSO))
    viz = e[max(0, j - 25):j + 26]
    if j < 1 or j + 1 >= len(e) or len(viz) < 20:
        return False
    aqui = float(max(e[j - 1:j + 1]))
    return aqui <= env["limiar"] and aqui <= float(np.percentile(viz, 90)) - VALE_PALAVRA_DB


def vale_do_ataque(env: dict, s_arq: float) -> bool:
    """23/12: a frase que começa colada na anterior («... também | é o molho o quê?»): em `s_arq` o som está no fundo (pelo menos `VALE_ATAQUE_DB` abaixo do
    p90 dos 250 ms de cada lado, no máximo `VALE_ATAQUE_ACIMA_DB` acima do limiar) e sobe `VALE_PALAVRA_DB` em 60 ms? Só vale para o COMEÇO marcado."""
    e, j = env["db"], int(round(s_arq / audio_fala.PASSO))
    viz = e[max(0, j - 25):j + 26]
    if j < 1 or j + 6 >= len(e) or len(viz) < 20:
        return False
    aqui = float(max(e[j - 1:j + 1]))
    return aqui <= env["limiar"] + VALE_ATAQUE_ACIMA_DB and aqui <= float(np.percentile(viz, 90)) - VALE_ATAQUE_DB and float(max(e[j + 1:j + 7])) >= aqui + VALE_PALAVRA_DB


def _vale_marcado(env: dict, v: dict, onde: str, s_fonte: float, off: float) -> bool:
    """A ponta que o resolvedor cortou de propósito entre duas palavras, para a frase não se repetir (`voz[].corte_vale`, fala_limpa). A marca só vale no
    ponto marcado e quando o som confirma o vale: sozinha ela não aprova nada."""
    m = (v.get("corte_vale") or {}).get(onde)
    return m is not None and abs(float(m) - s_fonte) < 0.02 and (vale_entre_palavras(env, s_fonte - off) or (onde == "inicio" and vale_do_ataque(env, s_fonte - off)))


# ------------------------------------------------------------------ régua 1 (audio_fala, arquivo inteiro)
def conferir_pecas(voz: list[dict], envelopes: dict, offsets: dict | None = None) -> list[dict]:
    """Função pura: peças de voz + envelope de cada fonte (audio_fala.envelope do arquivo inteiro) -> problemas.

    Cada problema: {"id", "onde": "fim"|"inicio", "t" (tempo do filme), "fonte", "s" (tempo da fonte), "palavra", "motivo"}."""
    offsets = offsets or {}
    sem_fim, sem_inicio = emendas(voz)
    out = []
    for v in sorted(voz, key=lambda v: v["t0"]):
        env = envelopes[v["fonte"]]
        off = float(offsets.get(v["fonte"], 0.0))
        if v["id"] not in sem_fim:
            fim = fim_na_fonte(v)
            ok, motivo = audio_fala.corte_final_ok(env, fim - off)
            if not ok and not _vale_marcado(env, v, "fim", fim, off):
                out.append({"id": v["id"], "onde": "fim", "t": round(float(v["t1"]), 2), "fonte": v["fonte"], "s": round(fim, 2),
                            "palavra": _palavra(v.get("texto")), "motivo": motivo})
        if v["id"] not in sem_inicio:
            ok, motivo = audio_fala.corte_inicial_ok(env, float(v["s0"]) - off)
            if not ok and not _vale_marcado(env, v, "inicio", float(v["s0"]), off):
                out.append({"id": v["id"], "onde": "inicio", "t": round(float(v["t0"]), 2), "fonte": v["fonte"], "s": round(float(v["s0"]), 2),
                            "palavra": _palavra(v.get("texto"), ultima=False), "motivo": motivo})
    return out


def sem_cabeca(edl: dict, voz: list[dict]) -> list[dict]:
    """23/12: a peça que ainda começa no meio da oração («... fazer aquela | ceia»), que o resolvedor marcou porque o começo da frase não coube
    (`origem.fala_limpa.sem_cabeca`). A ponta que andou depois da marca não é mais acusada."""
    out = []
    for x in ((edl.get("origem") or {}).get("fala_limpa") or {}).get("sem_cabeca") or []:
        v = next((v for v in voz if v.get("fala") == x.get("fala") and v["fonte"] == x.get("fonte") and abs(float(v["s0"]) - float(x["s"])) < 0.2), None)
        if v is not None:
            out.append({"id": v["id"], "onde": "inicio", "t": round(float(v["t0"]), 2), "fonte": v["fonte"], "s": round(float(v["s0"]), 2), "regua": "frase",
                        "palavra": _palavra(v.get("texto"), ultima=False), "motivo": f"a fala começa no meio da frase («{x.get('texto')}»)"})
    return out


def nao_ouvidas(voz: list[dict], envelopes: dict, offsets: dict | None = None) -> list[dict]:
    """Função pura: peças sem fala que se ouça na fonte (audio_fala.audivel falso) -> [{"id", "t", "fonte", "s", "motivo"}].
    Áudio mudo, só ruído ou mais curto que a peça não pode virar "a fala já tinha terminado"."""
    offsets = offsets or {}
    out = []
    for v in sorted(voz, key=lambda v: v["t0"]):
        # 16/12 (fechamento da onda 6, achado do revisor): a peça "surda" é julgada no VOLUME, sem o Silero. O detector de voz só
        # pode deixar a conferência mais tolerante (música alta não é fala), nunca segurar a versão porque perdeu um grito.
        env = audio_fala.so_volume(envelopes[v["fonte"]])
        off = float(offsets.get(v["fonte"], 0.0))
        a, b = float(v["s0"]) - off, float(v["s1"]) - off
        if audio_fala.audivel(env, a, b):
            continue
        dur = len(env["db"]) * audio_fala.PASSO
        if b > dur + 0.05:
            motivo = f"o áudio da fonte tem {dur:.2f} s e a peça vai até {b:.2f} s"
        elif env["alto"] - env["piso"] < audio_fala.FAIXA_MIN_DB:
            motivo = f"áudio da fonte sem fala (faixa de {env['alto'] - env['piso']:.0f} dB entre piso e nível alto: mudo ou só ruído)"
        else:
            motivo = "nenhuma fala acima do limiar dentro da peça (a palavra do texto pode ter ficado fora do corte)"
        out.append({"id": v["id"], "t": round(float(v["t0"]), 2), "fonte": v["fonte"], "s": [round(float(v["s0"]), 2), round(float(v["s1"]), 2)],
                    "motivo": motivo})
    return out


def envelope_fonte(c, fid: str) -> tuple[dict, float] | None:
    """Envelope do arquivo inteiro da fonte (o limiar fala x ambiente depende do arquivo todo), com cache na conferência."""
    vad = audio_fala.contrato_onda6(getattr(c, "edl", None))   # 16/12 (fechamento da onda 6): a mesma marca de quem corta
    k = ("envelope", fid, vad)
    if k not in c.memo:
        a = c.audio_fonte(fid, SR_FALA)
        if a is None:
            return None
        c.memo[k] = (audio_fala.envelope(a[0], SR_FALA, vad=vad), a[1])
    return c.memo[k]


# ------------------------------------------------------------------ régua 2 (cauda da última sílaba, janela em volta do corte)
def envelope_db(x: np.ndarray, sr: int) -> np.ndarray:
    hop = max(1, int(round(sr * PASSO)))
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, np.float32)
    q = x[: n * hop].astype(np.float64).reshape(n, hop)
    return (10 * np.log10((q * q).mean(axis=1) + 1e-12)).astype(np.float32)


# 16/12 (onda 7, fecho; Super Kal p_89aa45e10e, o MESMO fim «muito» de C03 reprovou V1, V4, V7, V8 e V9): a régua 2 dizia "voz
# ativa no corte" numa pausa só com o barulho da loja. Medido na fonte real (a003.wav, C03, «muito» acaba em 44,28 s e «e é o
# primo» começa em 44,87 s): no corte em 44,46 s não há F0 nenhum de 44,22 a 44,62 s (sem voz), o nível é o da loja (-30 a
# -35 dBFS), mas a janela de 1,6 s tem só 8,4 dB de contraste (pico -25,6, p10 -33,7): fala baixa num lugar barulhento. Sem
# contraste a régua supunha "fala corrida, sem pausa" e chamava de ativo tudo acima de -35 dBFS (no corte: -30,1 dBFS, -4,5 dB do
# pico = o "-4,5" do qa_v9). O piso da FONTE inteira (p10 do mesmo envelope de 10 ms no arquivo todo) é -37,1 dBFS: o lugar tem
# contraste, a janela é que é curta. Agora: sem contraste na janela e COM contraste na fonte, o piso é o da fonte (só nesse
# caso; com contraste na janela nada muda), e o corte só é calmo se os 150 ms seguintes também ficarem abaixo do limiar (a fala
# que continua logo depois do corte, a sílaba cortada no meio, segue ativa). C03 44,46 s: limiar -29,1 dBFS, no corte -30,1, os
# 150 ms seguintes -32,5 (mediana) -> calmo. Quem corta (audio_vales.medir_corte) passa o mesmo piso do arquivo: a mesma régua.
CONTRASTE_DB = 10.0
DEPOIS_CALMO_S = 0.15
# 22/12 (batida, v17: quatro pontas acusadas de cortar palavra, todas no silêncio de 160 a 280 ms entre duas palavras): o começo da palavra
# na transcrição erra uns décimos. Corte no meio de uma pausa deste tamanho não corta palavra: a oclusão de «t», «p» e «k» fica abaixo de 100 ms.
PAUSA_DE_VERDADE_MS = 130
SEGUE_NO_FILME_S = 0.35        # a peça seguinte retoma a mesma gravação a até isto: só a pausa saiu


def piso_da_fonte(env_arquivo: np.ndarray) -> float | None:
    """p10 do envelope da régua 2 (`envelope_db`, 10 ms) no ARQUIVO inteiro da fonte: o ruído do lugar."""
    e = np.asarray(env_arquivo, np.float64)
    return float(np.percentile(e, 10)) if len(e) >= 50 else None


def medir_corte(env: np.ndarray, i_corte: int, piso_fonte: float | None = None) -> dict:
    """env: envelope em dB (10 ms); i_corte: índice do corte. Diz se a voz estava ativa no corte e em quanto tempo morre.
    `piso_fonte` (16/12): o p10 do envelope no arquivo inteiro (`piso_da_fonte`); vale só quando a janela não tem contraste."""
    antes = env[max(0, i_corte - int(ANTES / PASSO)):i_corte]
    if len(antes) < 8:
        return {"ativo": False, "cauda_ms": None, "motivo": "trecho curto demais para medir"}
    ref = float(np.percentile(antes, 90))
    piso = float(np.percentile(env, 10))
    contraste = ref - piso > CONTRASTE_DB
    emprestado = False
    if not contraste and piso_fonte is not None and ref - float(piso_fonte) > CONTRASTE_DB:
        piso, contraste, emprestado = float(piso_fonte), True, True
    lim_ativo = max(ref - 14.0, piso + 8.0) if contraste else ref - 14.0
    lim_calmo = min(max(ref - 24.0, piso + 4.0), lim_ativo - 4.0) if contraste else ref - 24.0
    ult = antes[-3:]
    no_corte = float(10 * np.log10(np.mean(10 ** (ult / 10))))
    # sem contraste voz/sala na janela (fala corrida, sem pausa) só vale se o nível for mesmo de voz (acima de -35 dBFS)
    ativo = no_corte > lim_ativo and (contraste or ref > -35.0)
    if emprestado and not ativo:
        seg = env[i_corte:i_corte + int(round(DEPOIS_CALMO_S / PASSO))]
        if len(seg) >= 5 and float(np.median(seg)) > lim_ativo:
            ativo = True                # a fala segue logo depois do corte: não é pausa
    cauda = None
    if ativo:
        depois = env[i_corte:]
        for k in range(0, max(0, len(depois) - 3)):
            if np.all(depois[k:k + 3] < lim_calmo):
                cauda = int(round(k * PASSO * 1000))
                break
    quieto = np.asarray(env) < min(lim_ativo, ref - 12.0)       # 12 dB abaixo da voz: barulho da loja perto da voz não é pausa
    ini = next((k for k in range(i_corte, min(len(env), i_corte + 3)) if quieto[k]), None)        # a pausa começa no corte (até 20 ms)
    a = b = ini if ini is not None else i_corte
    while ini is not None and a > 0 and quieto[a - 1]:
        a -= 1
    while ini is not None and b < len(env) and quieto[b]:
        b += 1
    encosta = b > a and not ativo and no_corte - ref <= -12.0
    out = {"ativo": bool(ativo), "cauda_ms": cauda, "no_corte_db": round(no_corte - ref, 1),
           "pausa_ms": int(round((b - a) * PASSO * 1000)) if encosta and (contraste or ref > -35.0) else 0}
    if emprestado:
        out["piso_fonte_db"] = round(float(piso_fonte), 1)
    return out


def medir_fim(x: np.ndarray, sr: int, fim_arq: float, piso_fonte: float | None = None) -> dict:
    """Régua 2 no áudio do arquivo inteiro: janela [fim - ANTES, fim + DEPOIS] (tempos do arquivo) e `medir_corte`."""
    a = max(0.0, fim_arq - ANTES)
    i, j = int(round(a * sr)), int(round((fim_arq + DEPOIS) * sr))
    env = envelope_db(np.asarray(x[i:j], np.float32).reshape(-1), sr)
    return medir_corte(env, min(len(env), int(round((fim_arq - a) / PASSO))), piso_fonte)


# ------------------------------------------------------------------ diálogo: fala colada de outra pessoa (varias, onda 4)
def corte_no_vale(env: dict, s_arq: float, onde: str) -> tuple[bool, str]:
    """Função pura: o corte em `s_arq` (tempo do arquivo) está no vale entre duas falas coladas? A outra fala começa (fim) ou
    acabou (início) a até COLADA_OUTRA_S do corte; o corte fica a até VALE_TOL_S do vale; o vale fica VALE_ABAIXO_DB abaixo do
    pico dos PICO_LADO_S do lado da peça."""
    e, lim = env["db"], env["limiar"]
    P = audio_fala.PASSO
    j = int(round(s_arq / P))
    if onde == "fim":
        outra = next((k for k in range(j, min(len(e), j + int(round(COLADA_OUTRA_S / P)) + 1)) if e[k] > lim), None)
    else:
        outra = next((k for k in range(j, max(-1, j - int(round(COLADA_OUTRA_S / P)) - 1), -1) if 0 <= k < len(e) and e[k] > lim), None)
    if outra is None:
        return False, f"nenhuma fala colada a até {COLADA_OUTRA_S:.2f} s do corte"
    a, b = max(0, j - int(round(VALE_JANELA_S / P))), min(len(e), j + int(round(VALE_JANELA_S / P)) + 1)
    if b <= a:
        return False, "corte fora do áudio"
    iv = a + int(np.argmin(e[a:b]))
    vale = iv * P
    if abs(vale - s_arq) > VALE_TOL_S + 1e-9:
        return False, f"corte {abs(vale - s_arq) * 1000:.0f} ms fora do vale (em {vale:.2f} s; tolerância {VALE_TOL_S * 1000:.0f} ms)"
    lado = (s_arq - PICO_LADO_S, s_arq) if onde == "fim" else (s_arq, s_arq + PICO_LADO_S)
    pico = audio_fala._pico(e, *lado)
    if pico - float(e[iv]) < VALE_ABAIXO_DB:
        return False, f"vale raso: só {pico - float(e[iv]):.1f} dB abaixo do pico da fala (precisa {VALE_ABAIXO_DB:.0f} dB)"
    return True, f"corte no vale ({abs(vale - s_arq) * 1000:.0f} ms), {pico - float(e[iv]):.0f} dB abaixo do pico"


def _fala_vizinha(env: dict, s_arq: float, onde: str) -> tuple[float, float] | None:
    """Trecho (tempo do arquivo) da outra fala colada ao corte: depois dele (fim) ou antes (início), até a primeira pausa de 80
    ms ou TRECHO_MAX_S."""
    e, lim = env["db"], env["limiar"]
    P = audio_fala.PASSO
    j = int(round(s_arq / P))
    passo = 1 if onde == "fim" else -1
    k0 = next((k for k in range(j, j + passo * (int(round(COLADA_OUTRA_S / P)) + 1), passo) if 0 <= k < len(e) and e[k] > lim), None)
    if k0 is None:
        return None
    k, quietos, n = k0, 0, 0
    while 0 <= k < len(e) and n * P < TRECHO_MAX_S:
        quietos = quietos + 1 if e[k] <= lim else 0
        if quietos >= 8:
            k -= passo * 7
            break
        k += passo
        n += 1
    a, b = sorted((k0 * P, max(0, min(len(e) - 1, k)) * P))
    return (a, b + P) if b + P - a > 0.05 else None


def outra_pessoa(peca: np.ndarray, outra: np.ndarray, sr: int, assinador=None) -> tuple[bool | None, str]:
    """A fala `outra` é de outra pessoa que a `peca`? Assinatura (cosseno < OUTRA_COS, os dois trechos >= OUTRA_MIN_S) ou altura
    da voz (mediana do F0 >= OUTRA_TOM longe). None quando não dá para medir nenhuma das duas."""
    from motor.etapas import falante as F
    medidas = []
    if assinador is not None and getattr(assinador, "disponivel", False) and len(peca) >= OUTRA_MIN_S * sr and len(outra) >= OUTRA_MIN_S * sr:
        ea, eb = assinador.assinar(peca, sr, minimo=OUTRA_MIN_S), assinador.assinar(outra, sr, minimo=OUTRA_MIN_S)
        if ea is not None and eb is not None:
            cos = float(np.dot(ea, eb) / (np.linalg.norm(ea) * np.linalg.norm(eb) + 1e-9))
            if cos < OUTRA_COS:
                return True, f"assinatura {cos:.2f} (outra pessoa abaixo de {OUTRA_COS})"
            medidas.append(f"assinatura {cos:.2f}")
    ta, tb = F.tom_hz(peca, sr), F.tom_hz(outra, sr)
    if ta and tb:
        r = tb / ta
        if abs(r - 1.0) >= OUTRA_TOM:
            return True, f"altura da voz {tb:.0f} Hz contra {ta:.0f} Hz da peça"
        medidas.append(f"altura da voz {tb:.0f} Hz contra {ta:.0f} Hz da peça")
    if not medidas:
        return None, "sem como comparar as vozes (trechos curtos ou sem voz clara)"
    return False, "a mesma pessoa continuando (" + ", ".join(medidas) + ")"


def palavra_dentro(pal: list | None, s: float, s0: float, onde: str) -> tuple[bool, str]:
    """Função pura: a última (fim) ou a primeira (início) palavra da peça na transcrição da fonte respeita o corte em `s`?"""
    if not pal:
        return False, "sem transcrição da fonte para provar que a palavra terminou"
    if onde == "fim":
        w = next((w for w in reversed(pal) if float(w[0]) < s and float(w[1]) > s0), None)
        if w is None:
            return False, "nenhuma palavra da transcrição dentro da peça"
        if float(w[1]) > s + PALAVRA_FOLGA_S:
            return False, f"a palavra «{str(w[2]).strip()}» termina {round((float(w[1]) - s) * 1000)} ms depois do corte"
        return True, f"«{str(w[2]).strip()}» termina antes do corte"
    w = next((w for w in pal if float(w[1]) > s), None)
    if w is None:
        return False, "nenhuma palavra da transcrição dentro da peça"
    if float(w[0]) < s - PALAVRA_FOLGA_S:
        return False, f"a palavra «{str(w[2]).strip()}» começa {round((s - float(w[0])) * 1000)} ms antes do corte"
    return True, f"«{str(w[2]).strip()}» começa depois do corte"


def pontas_de_fora(edl: dict) -> dict:
    """22/12: {(id da peça, "fim"|"inicio"): ponto na fonte} das pontas que o conserto aparou para fora da voz de outra pessoa
    (`origem.pontas_firmes` com `voz_de_fora`). O que soa colado depois delas é essa voz: a marca só abre a régua do diálogo, que
    MEDE de novo que é outra pessoa, que o corte está no vale e que a palavra ficou inteira (`colada_em_outra`)."""
    out = {}
    for x in (edl.get("origem") or {}).get("pontas_firmes") or []:
        if isinstance(x, dict) and x.get("voz_de_fora") and isinstance(x.get("s"), (int, float)):
            out[(x.get("id"), "fim" if x.get("ponta") == "s1" else "inicio")] = float(x["s"])
    return out


def colada_em_outra(c, v: dict, onde: str, env: dict, off: float, pal: list | None) -> tuple[bool, str]:
    """Diálogo: a ponta `onde` da peça `v` encosta na fala de OUTRA pessoa, com o corte no vale e a palavra inteira?"""
    from motor.etapas.qa import voz_externa as VE
    s = fim_na_fonte(v) if onde == "fim" else float(v["s0"])
    s_arq = s - off
    ok, vale = corte_no_vale(env, s_arq, onde)
    if not ok:
        return False, vale
    ok, pw = palavra_dentro(pal, s, float(v["s0"]), onde)
    if not ok:
        return False, pw
    viz = _fala_vizinha(env, s_arq, onde)
    if viz is None:
        return False, "nenhuma fala colada para comparar a voz"
    x, _ = c.audio_fonte(v["fonte"], SR_FALA)
    a0, a1 = float(v["s0"]) - off, fim_na_fonte(v) - off
    a0, a1 = (max(a0, a1 - TRECHO_MAX_S), a1) if onde == "fim" else (a0, min(a1, a0 + TRECHO_MAX_S))
    peca = VE._trecho(x, SR_FALA, a0, a1)
    outra = VE._trecho(x, SR_FALA, viz[0], viz[1])
    try:
        assinador = VE._assinador(c)
    except Exception:  # noqa: BLE001 - sem modelo de voz: só a altura da voz decide
        assinador = None
    eh, quem = outra_pessoa(peca, outra, SR_FALA, assinador)
    if not eh:
        return False, quem
    return True, f"colada em outra pessoa, corte no vale: {quem}; {vale}; {pw}"


# ------------------------------------------------------------------ régua 3 (palavras da fonte)
def _palavras_fonte(c, fid: str) -> list | None:
    try:
        arq = pathlib.Path(c.fontes.audio(fid)).parent / "analise.json"
        if not arq.exists():
            return None
        from motor.etapas.resolvedor import palavras_do_arquivo
        return palavras_do_arquivo(json.loads(arq.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 - sem transcrição da fonte, valem as outras réguas
        return None


def _parecida(a: str, b: str) -> bool:
    """Palavra do EDL (já corrigida: marca, número) x palavra ouvida no mix: igual, uma contém a outra ou 60% parecida."""
    import difflib
    if not a or not b:
        return False
    return a == b or (len(b) >= 3 and (a in b or b in a)) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def segue_no_filme(voz: list[dict], v: dict) -> bool:
    """A peça seguinte do filme encosta nesta e retoma a mesma gravação logo adiante: entre as duas só saiu uma pausa."""
    fim = fim_na_fonte(v)
    return any(x is not v and x.get("fonte") == v.get("fonte") and abs(float(x["t0"]) - float(v["t1"])) < COLADA_T_S
               and 0.0 <= float(x["s0"]) - fim <= SEGUE_NO_FILME_S for x in voz)


def reguas_do_fim(v: dict, fim: float, m: dict | None, pal: list | None, ouvida: bool | None, ultima: str | None,
                  segue: bool = False) -> tuple[list[str], str | None]:
    """Função pura: réguas 2, 3 e 4 para o fim de uma peça -> (motivos de reprovação, observação ou None).
    `m` = medir_corte no fim; `pal` = palavras da fonte [[s, e, palavra...]]; `ouvida` = última palavra ouvida no mix; `segue` =
    `segue_no_filme` (o preço falado com pausa, «2 ... 99», só pode ser partido quando a peça seguinte o completa)."""
    motivos, obs = [], None
    dentro = next((w for w in pal or [] if w[0] + 0.04 < fim < w[1] - 0.05), None)
    if dentro is not None and int((m or {}).get("pausa_ms") or 0) >= PAUSA_DE_VERDADE_MS and (segue or not any(ch.isdigit() for ch in str(dentro[2]))):
        dentro = None
    seguinte = next((w[0] for w in pal or [] if w[0] >= fim - 0.03), None)
    if dentro is not None:
        motivos.append(f"o corte cai dentro da palavra «{str(dentro[2]).strip()}», faltam {int((dentro[1] - fim) * 1000)} ms")
    ativo = bool(m and m.get("ativo"))
    cauda = m.get("cauda_ms") if m else None
    if ativo and cauda is not None and CAUDA_MS[0] <= cauda <= CAUDA_MS[1] and (seguinte is None or fim + cauda / 1000 <= seguinte + 0.03):
        motivos.append(f"a última sílaba continua por {cauda} ms depois do corte")
    if ativo and ouvida is False:
        motivos.append("a voz está ativa no corte e a última palavra não é ouvida no mix final")
    elif ouvida is False and not motivos:
        obs = f"{v['id']}: «{ultima}» não reconhecida no mix (onda calma no corte)"
    return motivos, obs


# ------------------------------------------------------------------ emenda pedida pelo dono (16/12)
# Números medidos na fonte real (a004.wav, C04 do Super Kal p_89aa45e10e): o corte escolhido no fim de «abraço» (37,055 s) fica
# 34,7 dB abaixo do p90 dos 250 ms em volta; o começo em «a» (38,035 s, «e a» colados) fica 17,7 dB abaixo. O mesmo corte
# deslocado 80 a 120 ms para dentro de uma sílaba (para trás ou para frente, nos dois lados) fica entre +0,6 e -7,3 dB. O limite
# de 12 dB fica no meio dos dois grupos (5,7 dB de folga para o começo real, 4,7 dB para o pior deslocado). O ruído do lugar nos
# dois lados da emenda real: p10 de -49,4 dBFS (1 s antes do fim) e -53,0 dBFS (1 s depois do começo), salto de 3,6 dB.
EMENDA_JANELA_S = 0.010       # janela do envelope fino (RMS)
EMENDA_PASSO_S = 0.005        # passo do envelope fino
EMENDA_VIZ_S = 0.25           # vizinhança: p90 do envelope em [corte - 0,25; corte + 0,25]
EMENDA_LIMITE_DB = 12.0       # o corte fica pelo menos 12 dB abaixo do p90 da vizinhança
EMENDA_PISO_S = 1.0           # ruído do lugar: p10 do envelope em 1 s antes do fim e 1 s depois do começo
EMENDA_SALTO_DB = 10.0        # salto do ruído do lugar na emenda acima disto se ouve
_PAD_FILTRO_S = 0.10          # o filtro passa-banda assenta antes da janela medida


def envelope_fino(x: np.ndarray, sr: int, a: float, b: float) -> tuple[np.ndarray, np.ndarray]:
    """(tempos do arquivo, dB) do envelope fino na banda da fala (200-7500 Hz): RMS de 10 ms a cada 5 ms, centros em [a, b]."""
    from scipy.signal import butter, sosfilt
    x = np.asarray(x, np.float32).reshape(-1)
    i0, i1 = max(0, round((a - _PAD_FILTRO_S) * sr)), min(len(x), round((b + _PAD_FILTRO_S) * sr))
    w, h = max(1, round(EMENDA_JANELA_S * sr)), max(1, round(EMENDA_PASSO_S * sr))
    if i1 - i0 < w:
        return np.zeros(0), np.zeros(0)
    y = sosfilt(butter(2, [200, min(7500, sr / 2 - 100)], "bp", fs=sr, output="sos"), x[i0:i1].astype(np.float64))
    n = (len(y) - w) // h + 1
    idx = np.arange(n) * h
    ts = (i0 + idx + w / 2) / sr
    q = np.lib.stride_tricks.sliding_window_view(y, w)[::h][:n]
    db = 10 * np.log10((q * q).mean(axis=1) + 1e-12)
    m = (ts >= a - 1e-9) & (ts <= b + 1e-9)
    return ts[m], db[m]


def energia_no_corte(x: np.ndarray, sr: int, s_arq: float) -> dict:
    """Função pura: energia no ponto do corte contra a vizinhança -> {"no_corte_db", "vizinhanca_db", "rel_db"} (rel = no corte
    menos o p90 dos EMENDA_VIZ_S em volta; quanto mais negativo, mais no vale)."""
    ts, db = envelope_fino(x, sr, s_arq - EMENDA_VIZ_S, s_arq + EMENDA_VIZ_S)
    if len(db) < 5:
        return {"no_corte_db": None, "vizinhanca_db": None, "rel_db": None}
    i = int(np.argmin(np.abs(ts - s_arq)))
    viz = float(np.percentile(db, 90))
    return {"no_corte_db": round(float(db[i]), 1), "vizinhanca_db": round(viz, 1), "rel_db": round(float(db[i]) - viz, 1)}


def piso_do_lado(x: np.ndarray, sr: int, a: float, b: float) -> float | None:
    """p10 do envelope fino em [a, b] (tempos do arquivo): o ruído do lugar daquele lado da emenda."""
    _, db = envelope_fino(x, sr, a, b)
    return round(float(np.percentile(db, 10)), 1) if len(db) >= 20 else None


def conferir_emenda(x: np.ndarray, sr: int, s_fim_arq: float, s_inicio_arq: float) -> tuple[list[tuple[str, str]], dict]:
    """Função pura: a emenda pedida pelo dono (fim da peça de antes em `s_fim_arq`, começo da de depois em `s_inicio_arq`, tempos do
    arquivo da MESMA fonte) -> ([(ponta "fim"|"inicio", motivo)], medidas). Vazio = o corte está num ponto bom."""
    fim, ini = energia_no_corte(x, sr, s_fim_arq), energia_no_corte(x, sr, s_inicio_arq)
    pa = piso_do_lado(x, sr, s_fim_arq - EMENDA_PISO_S, s_fim_arq)
    pb = piso_do_lado(x, sr, s_inicio_arq, s_inicio_arq + EMENDA_PISO_S)
    med = {"fim": fim, "inicio": ini, "piso_antes_db": pa, "piso_depois_db": pb,
           "salto_piso_db": round(abs(pa - pb), 1) if pa is not None and pb is not None else None}
    motivos = []
    for onde, m in (("fim", fim), ("inicio", ini)):
        if m["rel_db"] is None:
            motivos.append((onde, "sem áudio da fonte em volta do corte para medir a emenda"))
        elif m["rel_db"] > -EMENDA_LIMITE_DB:
            motivos.append((onde, (f"emenda pedida pelo dono, mas o corte cai em som forte: {m['rel_db']:+.1f} dB contra a vizinhança "
                                   f"(precisa ficar {EMENDA_LIMITE_DB:.0f} dB abaixo; corte no meio da sílaba)")))
    if med["salto_piso_db"] is not None and med["salto_piso_db"] > EMENDA_SALTO_DB:
        motivos.append(("fim", (f"emenda pedida pelo dono, mas o ruído do lugar salta {med['salto_piso_db']:.1f} dB na emenda "
                                f"({pa:.1f} -> {pb:.1f} dBFS; acima de {EMENDA_SALTO_DB:.0f} dB se ouve)")))
    return motivos, med


def conferir_pedaco(x: np.ndarray, sr: int, s_arq: float, borda_arq: float) -> tuple[str | None, dict]:
    """Função pura (rodada 3, N3): o pedaço da palavra MANTIDA entre o corte (`s_arq`) e a borda dela (`borda_arq`: fim da última
    palavra mantida, ou começo da primeira) tem de ficar EMENDA_LIMITE_DB abaixo do p90 da vizinhança do corte; senão o corte come
    som que se ouve (C01 «muito»: o «o» final). -> (motivo ou None, {"ms", "rel_db"})."""
    a, b = sorted((float(s_arq), float(borda_arq)))
    med = {"ms": round((b - a) * 1000), "rel_db": None}
    if b - a < EMENDA_PASSO_S:
        return None, med
    ref = energia_no_corte(x, sr, s_arq)["vizinhanca_db"]
    _, db = envelope_fino(x, sr, a, b)
    if ref is None or len(db) == 0:
        return "sem áudio da fonte para medir o pedaço da palavra mantida", med
    med["rel_db"] = round(float(db.max()) - ref, 1)
    if med["rel_db"] > -EMENDA_LIMITE_DB:
        return (f"o corte come {med['ms']} ms da palavra mantida com som de {med['rel_db']:+.1f} dB contra a vizinhança "
                f"(precisa ficar {EMENDA_LIMITE_DB:.0f} dB abaixo)"), med
    return None, med


def _linha(p: dict) -> str:
    if p["onde"] == "fim":
        return f"{p['id']} corta o fim em {p['t']:.2f} s do filme (fonte {p['fonte']} {p['s']:.2f} s, «{p['palavra']}»): {p['motivo']}"
    return f"{p['id']} começa no meio de um som em {p['t']:.2f} s do filme (fonte {p['fonte']} {p['s']:.2f} s, «{p['palavra']}»): {p['motivo']}"


def _juntar(probs: list[dict]) -> list[dict]:
    """Um problema por (peça, ponta): os motivos das réguas que reprovaram a mesma ponta vão juntos."""
    por: dict = {}
    for p in probs:
        k = (p["id"], p["onde"])
        if k not in por:
            por[k] = {**p, "reguas": [p.get("regua", "audio_fala")]}
        elif p["motivo"] not in por[k]["motivo"]:
            por[k]["motivo"] += " · " + p["motivo"]
            por[k]["reguas"].append(p.get("regua", "audio_fala"))
        por[k].pop("regua", None)
    return list(por.values())


def checar(c):
    from motor.etapas.qa import normalizar
    voz = sorted(c.edl.get("voz") or [], key=lambda v: v["t0"])
    if not voz:
        return {"ok": True, "detalhe": "sem peças de voz"}
    if c.fontes is None:
        return {"ok": False, "bloqueia": True,
                "detalhe": "NÃO VERIFICADO: a conferência não recebeu as fontes; sem o áudio da origem não dá para saber se a fala foi cortada"}
    envs, offs = {}, {}
    for fid in sorted({v["fonte"] for v in voz}):
        try:
            envs[fid], offs[fid] = envelope_fonte(c, fid)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "bloqueia": True,
                    "detalhe": f"NÃO VERIFICADO: não consegui ler o áudio da fonte '{fid}' ({type(e).__name__}); a versão não é entregue sem conferir o fim das falas"}
    surdas = nao_ouvidas(voz, envs, offs)
    surdas_ids = {p["id"] for p in surdas}
    probs = [p for p in conferir_pecas(voz, envs, offs) if p["id"] not in surdas_ids]
    pal_cache: dict = {}
    # 16/12: a emenda que o DONO pediu (origem.cortes_pedidos, conferida contra as peças e as palavras da fonte) sai da régua 1
    # nas duas pontas da emenda e passa pela régua da emenda (energia no corte e salto do ruído do lugar). Marca que não bate: ignorada.
    pedidas, ignoradas, emendas_med = _emendas_pedidas(c, voz, pal_cache, surdas_ids)
    pontas_pedidas = {(m["de"], "fim") for m in pedidas} | {(m["para"], "inicio") for m in pedidas}
    probs = [p for p in probs if (p["id"], p["onde"]) not in pontas_pedidas]
    probs += [p for e in emendas_med for p in e.pop("_probs")]
    dialogo = []
    varias = str((c.edl.get("origem") or {}).get("vozes") or "auto") == "varias"
    de_fora = {} if varias else pontas_de_fora(c.edl)       # 22/12: a ponta que o conserto tirou de cima de voz de fora, idem
    if probs and (varias or de_fora):                       # diálogo: fala colada de outra pessoa com o corte no vale
        vid = {v["id"]: v for v in voz}
        resto = []
        for p in probs:
            v = vid[p["id"]]
            if not varias:
                s_p = fim_na_fonte(v) if p["onde"] == "fim" else float(v["s0"])
                if abs(de_fora.get((p["id"], p["onde"]), -9.0) - s_p) > 0.02:
                    resto.append(p)
                    continue
            if p.get("regua") == "emenda_pedida":           # a régua da emenda pedida não vira diálogo colado
                resto.append(p)
                continue
            if v["fonte"] not in pal_cache:
                pal_cache[v["fonte"]] = _palavras_fonte(c, v["fonte"])
            ok, nota = colada_em_outra(c, v, p["onde"], envs[v["fonte"]], offs[v["fonte"]], pal_cache[v["fonte"]])
            if ok:
                dialogo.append({**p, "motivo": nota})
            else:
                resto.append({**p, "motivo": f"{p['motivo']} (não é diálogo colado: {nota})"})
        probs = resto
    # réguas 2, 3 e 4 no fim de cada peça (a transcrição do mix vem do cache da legenda_x_fala)
    tr = c.transcrever("mix", c.mix if c.mix is not None else c.final)
    ouvidas = c.palavras(tr) if tr and not tr.get("erro") else None
    sem_fim, _ = emendas(voz)
    fins, obs = [], []
    pisos: dict = {}
    for v in voz:
        if v["id"] in sem_fim or v["id"] in surdas_ids:
            continue
        fim = fim_na_fonte(v)
        item = {"voz": v["id"], "t": round(float(v["t1"]), 2)}
        ultima = next((n for n in reversed(normalizar(v.get("texto") or "").split()) if len(n) >= 3), None)
        ouvida = None
        if ultima and ouvidas is not None:
            perto = [o[2] for o in ouvidas if v["t1"] - 1.5 <= o[0] <= v["t1"] + 0.7]
            ouvida = any(_parecida(ultima, o) for o in perto) or _parecida(ultima, "".join(perto[-2:]))
            item["ultima_palavra"], item["ouvida_no_mix"] = ultima, ouvida
        x, off = c.audio_fonte(v["fonte"], SR_FALA)
        if v["fonte"] not in pisos:             # 16/12 (onda 7): o piso da fonte inteira (régua 2 sem contraste na janela)
            pisos[v["fonte"]] = piso_da_fonte(envelope_db(np.asarray(x, np.float32).reshape(-1), SR_FALA))
        m = medir_fim(x, SR_FALA, fim - off, pisos[v["fonte"]])
        item.update(m)
        if v["fonte"] not in pal_cache:
            pal_cache[v["fonte"]] = _palavras_fonte(c, v["fonte"])
        motivos, o = reguas_do_fim(v, fim, m, pal_cache[v["fonte"]], ouvida, ultima, segue_no_filme(voz, v))
        for mot in motivos:
            probs.append({"id": v["id"], "onde": "fim", "t": round(float(v["t1"]), 2), "fonte": v["fonte"], "s": round(fim, 2),
                          "palavra": _palavra(v.get("texto")), "motivo": mot, "regua": "cauda" if "sílaba" in mot else
                          ("palavras_fonte" if "dentro da palavra" in mot else "mix")})
        if o:
            obs.append(o)
        fins.append(item)
    probs = _juntar(probs)
    # só avisa: segurando, o conserto grátis tirava a fala inteira, e com ela o produto; quem volta ao começo da frase é o resolvedor
    obs = [_linha(p) for p in sem_cabeca(c.edl, voz)] + obs
    confirmados = set((c.edl.get("qa") or {}).get("cortes_confirmados") or [])
    falhas = [p for p in probs if p["id"] not in confirmados]
    dispensados = [p for p in probs if p["id"] in confirmados]
    det = [f"{len(voz)} peça(s) de voz ouvida(s) na fonte ({len(sem_fim)} emenda(s) colada(s) fora da conta)"]
    if surdas:
        det.insert(0, f"NÃO VERIFICADO: {len(surdas)} peça(s) sem fala que se ouça na fonte, sem como saber se a fala foi cortada: "
                   + "; ".join(f"{p['id']} ({p['t']:.2f} s do filme, fonte {p['fonte']} {p['s'][0]:.2f}-{p['s'][1]:.2f} s): {p['motivo']}" for p in surdas))
    if falhas:
        det.append(f"{len({p['id'] for p in falhas})} peça(s) com a fala cortada: " + "; ".join(_linha(p) for p in falhas))
    elif not surdas:
        det.append(f"{len(fins)} fim(ns) de fala conferido(s): nenhum corte antes da última sílaba")
    if emendas_med:
        det.append(f"emenda pedida pelo dono: {len(emendas_med)} (" + "; ".join(
            f"{e['de']} -> {e['para']}, fonte {e['fonte']} {e['s_fim']:.2f}-{e['s_inicio']:.2f} s, «{e['palavras']}» tirado: "
            + ("reprovada pela régua da emenda" if e["reprova"] else "corte no vale")
            + f" (fim {_db(e['medidas']['fim']['rel_db'])}, começo {_db(e['medidas']['inicio']['rel_db'])} contra a vizinhança"
            + f"; ruído do lugar {_db(e['medidas']['salto_piso_db'], sinal=False)} de salto)" for e in emendas_med) + ")")
    if ignoradas:
        det.append("marca de emenda pedida ignorada (não bate com as peças): " + "; ".join(f"{m['de']} -> {m['para']}: {m['motivo']}" for m in ignoradas[:5]))
    if dialogo:
        det.append(f"{len(dialogo)} ponta(s) aceita(s) no diálogo (várias pessoas falam): "
                   + "; ".join(f"{p['id']} ({p['onde']}, {p['t']:.2f} s do filme): {p['motivo']}" for p in dialogo[:5]))
    if dispensados:
        det.append("confirmados pelo diretor (cortes_confirmados): " + "; ".join(_linha(p) for p in dispensados))
    if obs:
        det.append("observação: " + "; ".join(obs[:3]))
    return {"ok": not falhas and not surdas, "bloqueia": True,
            "valor": {"pecas": len(voz), "reprovadas": sorted({p["id"] for p in falhas}), "problemas": falhas[:30],
                      "confirmadas": sorted({p["id"] for p in dispensados}), "nao_verificadas": surdas[:30], "fins": fins[:60],
                      "dialogo": dialogo[:30], "emendas_pedidas": emendas_med[:10], "marcas_ignoradas": ignoradas[:10]},
            "detalhe": "; ".join(det)}


def _db(v, sinal: bool = True) -> str:
    return "—" if v is None else (f"{v:+.1f} dB" if sinal else f"{v:.1f} dB")


def pedidos_do_dono(c) -> list[str] | None:
    """Os pedidos do dono que valem agora (`corte_pedido.textos_do_projeto`), lidos pela PRÓPRIA conferência da fonte de verdade.
    O projeto vem SÓ do job (`c.contexto["projeto"]`: `qa.contexto_da_etapa` e o portão passam), nunca do EDL (rodada 3, N1: um
    EDL de fora com o projeto de outro projeto fazia a emenda passar). Com o projeto: projetos.dados no banco do motor (só
    leitura; vale também o pedido do formulário, com a lista viva vazia); sem banco, a lista viva do mesmo contexto. Sem o
    projeto do job: None, e nenhuma marca de emenda vale (a régua de sempre)."""
    import sqlite3

    from motor.etapas import corte_pedido as CP
    ctx = getattr(c, "contexto", None) or {}
    pid = str(ctx.get("projeto") or "")
    if not pid:
        return None
    try:
        arq = pathlib.Path(c.cfg.banco) if c.cfg is not None and getattr(c.cfg, "banco", None) else None
    except Exception:  # noqa: BLE001 - cfg sem banco: tenta a lista do contexto
        arq = None
    if arq is not None and arq.exists():
        try:
            con = sqlite3.connect(f"file:{arq}?mode=ro", uri=True, timeout=5)
            try:
                r = con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()
            finally:
                con.close()
            if r is not None:
                return CP.textos_do_projeto(json.loads(r[0] or "{}"))
        except Exception:  # noqa: BLE001, S110 - banco que não se lê: tenta a lista do contexto
            pass
    if isinstance(ctx.get("pedidos"), list):
        return CP.textos_que_valem(ctx["pedidos"])
    return None


def _emendas_pedidas(c, voz: list[dict], pal_cache: dict, surdas_ids: set) -> tuple[list[dict], list[dict], list[dict]]:
    """(marcas válidas, marcas ignoradas, medidas de cada emenda com os problemas em "_probs"). As válidas vêm de
    `corte_pedido.marcas_validas` (ids consecutivos, mesma fonte, vão, tempos e palavras tiradas no pedido do dono)."""
    from motor.etapas import corte_pedido as CP
    if not isinstance((c.edl.get("origem") or {}).get("cortes_pedidos"), list):
        return [], [], []

    def palavras_de(fid):
        if fid not in pal_cache:
            pal_cache[fid] = _palavras_fonte(c, fid)
        return pal_cache[fid]
    validas, ignoradas = CP.marcas_validas(c.edl, voz, palavras_de, pedidos_do_dono(c))
    validas = [m for m in validas if m["de"] not in surdas_ids and m["para"] not in surdas_ids]
    vid = {v["id"]: v for v in voz}
    meds = []
    for m in validas:
        x, off = c.audio_fonte(m["fonte"], SR_FALA)
        motivos, med = conferir_emenda(x, SR_FALA, float(m["s_fim"]) - off, float(m["s_inicio"]) - off)
        for onde, s_m, borda in (("fim", m["s_fim"], m.get("borda_fim")), ("inicio", m["s_inicio"], m.get("borda_inicio"))):
            dentro = borda is not None and ((onde == "fim" and float(s_m) < float(borda)) or (onde == "inicio" and float(s_m) > float(borda)))
            mot, pd = conferir_pedaco(x, SR_FALA, float(s_m) - off, float(borda) - off) if dentro else (None, None)
            med["pedaco_" + onde] = pd
            if mot:
                motivos.append((onde, "emenda pedida pelo dono, mas " + mot))
        probs = []
        for onde, mot in motivos:
            v = vid[m["de"] if onde == "fim" else m["para"]]
            probs.append({"id": v["id"], "onde": onde, "t": round(float(v["t1"] if onde == "fim" else v["t0"]), 2), "fonte": v["fonte"],
                          "s": round(float(m["s_fim"] if onde == "fim" else m["s_inicio"]), 2),
                          "palavra": _palavra(v.get("texto"), ultima=onde == "fim"), "motivo": mot, "regua": "emenda_pedida"})
        meds.append({"de": m["de"], "para": m["para"], "fonte": m["fonte"], "s_fim": float(m["s_fim"]), "s_inicio": float(m["s_inicio"]),
                     "palavras": m.get("tiradas") or "", "medidas": med, "reprova": bool(probs), "_probs": probs})
    return validas, ignoradas, meds
