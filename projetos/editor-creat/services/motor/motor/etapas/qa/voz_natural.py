"""voz_natural (aviso, não bloqueia): o fundo por baixo da fala é constante, sem liga-desliga e sem bombear.

Regra do dono (11/11/2026): "atenção com edição de áudio e voz pra não ficar artificial ou com fundo com um ruído estranho".
Na prática da casa: tom de sala constante por baixo da fala, sem corte de ruído entre um trecho e outro, sem bombeamento.

O que se ouve: a soma dos stems voz + direto + ambiente (o "fundo da fala", sem música nem efeito). Sem o stem de voz, o áudio
do filme (com a música por baixo): aí só valem (a) e o silêncio digital, porque a música sobe nos vãos de propósito (ducking).
Envelope em quadros de 20 ms (dB). Trechos = peças de voz do EDL. Pausas = vãos >= 0,25 s entre palavras da legenda dentro da
peça (sem legenda: vãos de energia baixa dentro da peça), sem 60 ms de cada lado.
(a) liga-desliga: o piso (percentil 20 das pausas) de uma peça para a seguinte muda mais de SALTO_DB; ou o vão entre duas peças
    fica BURACO_DB abaixo do piso das duas (o ruído some entre os trechos); ou alguma pausa/vão cai em silêncio digital.
(b) bombeamento: nas pausas longas (>= 0,5 s), o piso no fim da pausa fica BOMBA_DB acima do começo (o ganho volta enquanto
    ninguém fala; mediana de >= 3 pausas no filme), ou os pisos das pausas de uma mesma peça variam mais de ESPALHA_DB.

Limiares (CHUTE inicial, calibrar em filme real): SALTO 6 dB, BURACO 10 dB, BOMBA 4 dB, ESPALHA 9 dB, silêncio < -80 dBFS.
"""
from __future__ import annotations

import itertools
import pathlib

import numpy as np

# 15/12 (onda 3): só avisa. Calibrado em 15/12 nos 5 casos da releitura (qa.json do ar; stems só das versões entregues):
# p_2455ef3278 v14, 6 "o ruído some" conferidos nos stems, 6 de 6 reais (fundo da voz -38 a -40 dB, vão -52 dB); p_374baca961 v5,
# 7 alarmes (4 saltos, 3 buracos) numa só fonte, 0 de 7 reais (peça sem pausa mediu fala: corrigido abaixo, FUNDO_VARIA_DB);
# A LINHA v19 e Super Kal v7 sem stems (não entregues): não conferidos. Precisão conferida 6/13 = 46%: não segura a entrega.
# O conserto existe (montagem/mix.casar_cama na montagem, conserto_local.casar_tom_sala no conserto); para segurar, troque
# BLOQUEIO_LIGADO para True depois de conferir >= 90% num gabarito com stems.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "voz_natural", BLOQUEIO_LIGADO
QUADRO = 0.02
PAUSA_MIN = 0.25
APARA = 0.06
PAUSA_LONGA = 0.5
SALTO_DB = 6.0
BURACO_DB = 10.0
SILENCIO_DBFS = -80.0
BOMBA_DB = 4.0
ESPALHA_DB = 9.0
VAO_MIN = 0.3
FALA_MIN = 2.0            # segundos de fala para valer a medida
PCT_SEM_PAUSA = 5         # 15/12: peça sem pausa: o fundo é o chão das micro pausas (era o percentil 10, que pega fala)
FUNDO_VARIA_DB = 5.0      # 15/12: peça sem pausa mede no máximo o fundo da fonte + isto (abaixo do SALTO_DB: a estimativa sozinha nunca vira salto)


def _mono(arq) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(str(arq), dtype="float32", always_2d=True)
    return x.mean(1), sr


def fundo(c) -> tuple[np.ndarray, int, str] | None:
    """(sinal mono, taxa, origem). origem 'stems' = voz+direto+ambiente; 'filme' = o áudio do filme inteiro (com música)."""
    stems = getattr(c, "stems", None) or {}
    if "voz" in stems and pathlib.Path(stems["voz"]).exists():
        partes, sr = [], None
        for n in ("voz", "direto", "ambiente"):
            p = stems.get(n)
            if p and pathlib.Path(p).exists():
                x, s = _mono(p)
                if sr is None or s == sr:
                    sr = s
                    partes.append(x)
        n = max(len(x) for x in partes)
        soma = np.zeros(n, np.float32)
        for x in partes:
            soma[: len(x)] += x
        return soma, sr, "stems"
    try:
        from motor.etapas.montagem.comum import SR
        a = c.audio_final()
        if a is None or len(a) == 0:
            return None
        return a.mean(1).astype(np.float32), SR, "filme"
    except Exception:  # noqa: BLE001 - sem áudio legível: não se aplica
        return None


def envelope(x: np.ndarray, sr: int) -> np.ndarray:
    h = max(1, int(QUADRO * sr))
    n = len(x) // h
    if n == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(x[: n * h].reshape(n, h).astype(np.float64) ** 2, axis=1))
    return 20 * np.log10(rms + 1e-10)


def _fatia(env, a, b):
    i, j = max(0, round(a / QUADRO)), min(len(env), round(b / QUADRO))
    return env[i:j] if j > i else env[:0]


def _pausas(env, peca, palavras) -> list[tuple[float, float]]:
    """Pausas (a, b) dentro da peça, já aparadas. Pelas palavras da legenda; sem elas, pela energia da própria peça."""
    t0, t1 = float(peca["t0"]), float(peca["t1"])
    ws = sorted([w for w in palavras if t0 - 0.05 <= w[0] and w[1] <= t1 + 0.05], key=lambda w: w[0])
    out = []
    if len(ws) >= 2:
        for w, nxt in itertools.pairwise(ws):
            a, b = float(w[1]), float(nxt[0])
            if b - a >= PAUSA_MIN:
                out.append((a + APARA, b - APARA))
        return out
    seg = _fatia(env, t0, t1)
    if len(seg) < 10:
        return out
    baixo = seg <= np.percentile(seg, 10) + 8.0
    d = np.diff(np.concatenate(([0], baixo.astype(np.int8), [0])))
    for i, j in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
        a, b = t0 + i * QUADRO, t0 + j * QUADRO
        if b - a >= PAUSA_MIN and a > t0 + 0.05 and b < t1 - 0.05:      # vão que encosta na ponta da peça é o fade
            out.append((a + APARA, b - APARA))
    return out


def _piso(env, a, b, pct=20) -> float | None:
    s = _fatia(env, a, b)
    return float(np.percentile(s, pct)) if len(s) >= 3 else None


def _fmt(t: float) -> str:
    return f"{t:.1f} s".replace(".", ",")


def checar(c):
    voz = sorted(c.edl.get("voz") or [], key=lambda v: float(v["t0"]))
    fala = sum(max(0.0, float(v["t1"]) - float(v["t0"])) for v in voz)
    if not voz:
        return {"ok": True, "detalhe": "filme sem fala: não se aplica"}
    if fala < FALA_MIN:
        return {"ok": True, "detalhe": f"fala curta demais para medir o fundo ({fala:.1f} s)".replace(".", ",")}
    f = fundo(c)
    if f is None:
        return {"ok": True, "detalhe": "sem áudio para medir o fundo da fala (não medido)"}
    x, sr, origem = f
    env = envelope(x, sr)
    palavras = c.palavras_legenda() if hasattr(c, "palavras_legenda") else []
    pecas = []
    for v in voz:
        ps = _pausas(env, v, palavras)
        pisos = [(a, b, _piso(env, a, b)) for a, b in ps]
        pisos = [(a, b, p) for a, b, p in pisos if p is not None]
        piso = float(np.median([p for *_, p in pisos])) if pisos else _piso(env, float(v["t0"]), float(v["t1"]), PCT_SEM_PAUSA)
        pecas.append({"id": v["id"], "fonte": v.get("fonte"), "t0": float(v["t0"]), "t1": float(v["t1"]), "pausas": pisos, "piso": piso,
                      "estimado": not pisos})
    # 15/12 (calibragem nos casos reais): peça sem pausa de verdade mede a fala, não o fundo. No comunicado (p_374baca961 v5),
    # uma só fonte, mesmo microfone e mesma limpeza deu "fundos" de -36 a -68 dB e 4 saltos de 11 a 18 dB, todos falsos (a única
    # peça com pausa medida dá o fundo real, -68). O fundo estimado fica limitado ao menor fundo da mesma fonte + FUNDO_VARIA_DB.
    menor: dict = {}
    for p in pecas:
        if p["piso"] is not None:
            menor[p["fonte"]] = min(menor.get(p["fonte"], p["piso"]), p["piso"])
    for p in pecas:
        if p["estimado"] and p["piso"] is not None:
            p["piso"] = min(p["piso"], menor[p["fonte"]] + FUNDO_VARIA_DB)
    saltos, buracos, silencios, bombas, irregulares = [], [], [], [], []
    for p, q in itertools.pairwise(pecas):
        if p["piso"] is not None and q["piso"] is not None and abs(p["piso"] - q["piso"]) > SALTO_DB:
            saltos.append({"t": round(q["t0"], 2), "de": round(p["piso"], 1), "para": round(q["piso"], 1)})
        if q["t0"] - p["t1"] >= VAO_MIN:
            pv = _piso(env, p["t1"] + APARA, q["t0"] - APARA, 50)
            if pv is None:
                continue
            if pv < SILENCIO_DBFS:
                silencios.append(round(p["t1"], 2))
            elif origem == "stems" and p["piso"] is not None and q["piso"] is not None and pv < min(p["piso"], q["piso"]) - BURACO_DB:
                buracos.append({"t": round(p["t1"], 2), "vao_db": round(pv, 1), "piso_db": round(min(p["piso"], q["piso"]), 1)})
    subidas = []
    for p in pecas:
        silencios += [round(a, 2) for a, b, piso in p["pausas"] if piso < SILENCIO_DBFS]
        if origem != "stems":
            continue
        for a, b, _ in p["pausas"]:
            if b - a >= PAUSA_LONGA - 2 * APARA:
                ini, fim = _piso(env, a + 0.12, a + 0.24), _piso(env, b - 0.12, b)
                if ini is not None and fim is not None:
                    subidas.append((a, fim - ini))
        pp = [piso for *_, piso in p["pausas"]]
        if len(pp) >= 4 and np.percentile(pp, 90) - np.percentile(pp, 10) > ESPALHA_DB:
            irregulares.append({"t": round(p["t0"], 2), "faixa_db": round(float(np.percentile(pp, 90) - np.percentile(pp, 10)), 1)})
    sobe = float(np.median([s for _, s in subidas])) if len(subidas) >= 3 else None
    if sobe is not None and sobe > BOMBA_DB:
        bombas = [round(a, 2) for a, s in subidas if s > BOMBA_DB]
    partes = []
    if saltos:
        partes.append(f"fundo muda de nível entre trechos em {len(saltos)} ponto(s): "
                      + ", ".join(f"{_fmt(s['t'])} ({abs(s['para'] - s['de']):.0f} dB)" for s in saltos[:4]))
    if buracos:
        partes.append(f"o ruído some entre os trechos em {len(buracos)} ponto(s): " + ", ".join(_fmt(b["t"]) for b in buracos[:4]))
    if silencios:
        partes.append(f"silêncio digital no meio da fala em {len(silencios)} ponto(s): " + ", ".join(_fmt(t) for t in sorted(silencios)[:4]))
    if bombas:
        partes.append(f"fundo bombeando nas pausas (sobe {sobe:.0f} dB enquanto ninguém fala): ".replace(".", ",")
                      + ", ".join(_fmt(t) for t in bombas[:4]))
    if irregulares:
        partes.append(f"fundo irregular entre as pausas em {len(irregulares)} trecho(s): " + ", ".join(_fmt(i["t"]) for i in irregulares[:4]))
    n_pausas = sum(len(p["pausas"]) for p in pecas)
    val = {"origem": origem, "pecas": [{"id": p["id"], "t0": p["t0"], "piso_db": None if p["piso"] is None else round(p["piso"], 1),
                                       "pausas": len(p["pausas"])} for p in pecas][:40],
           "saltos": saltos[:10], "buracos": buracos[:10], "silencio_digital": sorted(silencios)[:10],
           "subida_mediana_db": None if sobe is None else round(sobe, 1), "bombeamento": bombas[:10], "irregular": irregulares[:10],
           "limiares": {"salto_db": SALTO_DB, "buraco_db": BURACO_DB, "bomba_db": BOMBA_DB, "espalha_db": ESPALHA_DB}}
    onde = "voz, direto e ambiente" if origem == "stems" else "áudio do filme, com música (sem o stem de voz)"
    if partes:
        return {"ok": False, "valor": val, "detalhe": "; ".join(partes) + f" (medido em {onde})",
                "evidencia": ["stems/voz.flac"] if origem == "stems" else []}
    return {"ok": True, "valor": val,
            "detalhe": f"fundo da fala constante em {len(pecas)} trecho(s) e {n_pausas} pausa(s), sem liga-desliga nem bombeamento (medido em {onde})"}
