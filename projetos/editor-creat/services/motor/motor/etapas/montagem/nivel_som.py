"""NÍVEL DO SOM no filme novo (23/12, noite): as contas que faltavam para a mixagem soar como a do filme feito à mão. Só entram com
`comum.montagem_de_hoje(edl)`; o filme já entregue monta de novo igual. Funções puras, em arrays de 48 kHz:

- fundo da peça sem pausa (`mediu_fundo`, `fundo_no_bruto`, `corrigir_fundos`): em fala corrida não há pausa, e o "fundo" medido era a própria
  voz: a cama subia 15 a 30 dB no corte;
- frase a frase (`pedacos`, `curva_das_frases`): numa peça de 9 s com frase baixa e frase gritada, um ganho só deixa o salto dentro dela;
- palavra apagada (`devolver_palavras`): a limpeza que tira mais de APAGA_DB de uma palavra dita devolve o original só ali;
- pausa sem buraco (`piso_da_pausa`): a música sobe o que falta para o filme não ficar quase mudo entre duas frases (`buracos`: o que sobrou);
- fecho (`fecho_da_musica`): depois da última fala a música volta devagar e fica abaixo da voz;
- o som do que se vê cede (`ceder_a_fala`) e os efeitos são nivelados pelo que se OUVE (`nivelar_efeito`), não pelo pico."""
from __future__ import annotations

import numpy as np

from motor.etapas.montagem.comum import SR

PASSO_S = 0.01


def _db(x) -> float:
    return float(10 * np.log10(float(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12)) if len(x) else -120.0


def _mono(x: np.ndarray) -> np.ndarray:
    return x.mean(1) if x.ndim == 2 else x


def _banda(x: np.ndarray, a: float, b: float) -> np.ndarray:
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, [a, b], "bp", fs=SR, output="sos"), x).astype(np.float32)


def _quadros(x: np.ndarray, passo_s: float = PASSO_S, jan_s: float = 0.05) -> np.ndarray:
    """Nível (dB) em janelas de `jan_s` a cada `passo_s`."""
    from scipy.ndimage import uniform_filter1d
    return 10 * np.log10(np.maximum(uniform_filter1d(np.asarray(x, np.float64) ** 2, max(1, int(jan_s * SR)), mode="nearest")[::int(passo_s * SR)], 0) + 1e-12)


def trechos(m: np.ndarray, passo_s: float = PASSO_S, minimo_s: float = 0.0) -> list[tuple[float, float]]:
    """Os trechos seguidos de True em `m`, em segundos, com pelo menos `minimo_s`."""
    d = np.diff(np.concatenate([[0], np.asarray(m, np.int8), [0]]))
    return [(a * passo_s, b * passo_s) for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if (b - a) * passo_s >= minimo_s - 1e-9]


def _ganho(pontos: list, N: int) -> np.ndarray:
    """Ganho linear por amostra a partir de pontos (t, dB) em ordem."""
    return (10 ** (np.interp(np.arange(N) / SR, [p[0] for p in pontos], [p[1] for p in pontos]) / 20)).astype(np.float32)


# ---------------------------------------------------------------- fundo da peça curta (S3)
CURTA_S = 1.5              # abaixo disto o fundo das outras peças da mesma gravação vale mais que o medido na peça
CONFERE_S = 3.0            # daqui para cima a fala quase sempre tem uma pausa: a peça não leva o teto das outras
EM_VOLTA_S = 3.0
ACIMA_DAS_OUTRAS_DB = 6.0  # a cama de uma peça sem medida própria não passa disto acima da mediana das outras
FUNDO_S, FUNDO_IGUAL_DB = 0.2, 5.0      # fundo de verdade é um trecho parado deste tamanho; o fecho de um "p" ou "t" dura no máximo 0,15 s
SALTO_AVISO_DB, OUVE_DB = 12.0, -50.0      # cama abaixo de OUVE_DB (33 dB sob a voz) ninguém ouve mudar


def _sem_ronco(x: np.ndarray) -> np.ndarray:
    """Sem o que fica abaixo de 80 Hz, que a cadeia da voz também tira."""
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, 80, "hp", fs=SR, output="sos"), x)


def queda_do_fundo(cru: np.ndarray, limpo: np.ndarray) -> float:
    """Quantos dB a limpeza tira do fundo neste trecho (peça + o que vem antes dela), com a limpeza inteira."""
    a, b = (_quadros(_sem_ronco(x), 0.02, 0.02)[5:-2] for x in (cru, limpo))
    ok = a > -90
    return max(0.0, float(np.percentile(a[ok], 5) - np.percentile(b[ok], 5))) if ok.sum() >= 10 else 0.0


def queda_na_mistura(queda_db: float, mistura: float) -> float:
    """A mesma queda quando só `mistura` do limpo entra: o resto do original segura o fundo (80% de limpo tira no máximo 14 dB)."""
    return float(-20 * np.log10(max(1e-3, mistura * 10 ** (-queda_db / 20) + 1 - mistura)))


def baixo_e_fala(x: np.ndarray) -> tuple[float, float] | None:
    """(o que há de mais baixo na peça, o nível da fala dela), em dB."""
    from motor.etapas.montagem.voz import nivel_ativo_db
    y = _sem_ronco(x)
    e = _quadros(y, 0.02, 0.02)
    e, n = e[e > -100], nivel_ativo_db(y)
    return (float(np.percentile(e, 5)), n) if len(e) >= 10 and n is not None else None


def mediu_fundo(voz: np.ndarray, v: dict) -> bool:
    """A peça tem uma pausa de verdade? Sem ela, o "fundo" medido é o vão entre duas sílabas."""
    a, b = int((float(v["t0"]) + 0.06) * SR), int((float(v["t1"]) - 0.06) * SR)
    e = _quadros(voz[max(0, a):max(0, b)], 0.02, 0.02)
    e = e[e > -100]
    return len(e) >= 10 and bool(trechos(e <= np.percentile(e, 5) + FUNDO_IGUAL_DB, 0.02, FUNDO_S))


def fundo_no_bruto(voz: np.ndarray, v: dict, fontes, cfg=None, limpeza_db: float = 0.0) -> float | None:
    """O fundo da peça medido na GRAVAÇÃO em volta dela (3 s para cada lado), no nível em que a voz dela entrou no filme e já sem o que a limpeza
    tirou (`limpeza_db`). É teto, nunca piso. None quando não dá para medir."""
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.montagem.voz import nivel_ativo_db
    try:
        s0, s1 = float(v["s0"]) - fontes.offset(v["fonte"]), float(v["s1"]) - fontes.offset(v["fonte"])
        a = max(0.0, s0 - EM_VOLTA_S)
        x = ler_audio(fontes.audio(v["fonte"]), a, s1 + EM_VOLTA_S - a, cfg=cfg)
    except Exception:  # noqa: BLE001 - sem a gravação à mão fica a medida da pista
        return None
    x = x[:int(np.flatnonzero(x)[-1]) + 1] if np.any(x) else x[:0]          # depois do fim do arquivo a leitura completa com zeros: não é fundo
    if len(x) < int(0.5 * SR):
        return None
    x = _sem_ronco(x)
    e = _quadros(x, 0.02, 0.02)[5:-2]
    e = e[e > -90]
    dita, no_filme = nivel_ativo_db(x[int((s0 - a) * SR):int((s1 - a) * SR)]), nivel_ativo_db(voz[int(float(v["t0"]) * SR):int(float(v["t1"]) * SR)])
    if len(e) < 25 or dita is None or no_filme is None:
        return None
    return float(np.percentile(e, 5)) + no_filme - dita - limpeza_db


def corrigir_fundos(fd: dict, voz: np.ndarray, pecas: list[dict], fontes, cfg=None, sala_db: float = -120.0, limpeza: dict | None = None) -> dict:
    """`mix.fundos_da_voz` sem a peça que mede a própria fala. Quem tem pausa de verdade fica com a medida dela. Quem não tem herda o fundo das OUTRAS
    peças da mesma gravação e o que a gravação mostra em volta (já limpa: `limpeza`, {id: dB}). Peça curta sem nenhuma outra da gravação dela fica
    no máximo ACIMA_DAS_OUTRAS_DB acima do que se ouve no resto do filme (o fundo ou o tom de sala, `sala_db`)."""
    por, corrigidas, sozinhas = dict(fd["pecas"]), {}, set()
    dur = {v["id"]: float(v["t1"]) - float(v["t0"]) for v in pecas}
    certa = {v["id"] for v in pecas if v["id"] in por and mediu_fundo(voz, v)}
    for v in pecas:
        i = v["id"]
        if i not in por or (i in certa and dur[i] >= CURTA_S):
            continue
        irmas = [fd["pecas"][w["id"]] for w in pecas if w["id"] != i and w.get("fonte") == v.get("fonte") and w["id"] in certa]
        if not irmas and i not in certa and dur[i] < CONFERE_S:
            sozinhas.add(i)
        b = fundo_no_bruto(voz, v, fontes, cfg, float((limpeza or {}).get(i) or 0.0))
        por[i] = min([por[i], *([min(irmas)] if irmas else []), *([b] if b is not None else [])])
    resto = [max(f, sala_db) for k, f in por.items() if k not in sozinhas]
    # filme só de cortes rápidos: nenhuma peça mediu pausa, e a referência é a mais baixa delas
    ref = float(np.median(resto)) if resto else max(sala_db, min(por.values()))
    for i in por:
        if i in sozinhas:
            por[i] = min(por[i], ref + ACIMA_DAS_OUTRAS_DB)
        por[i] = round(por[i], 1)
        if por[i] < fd["pecas"][i] - 0.5:
            corrigidas[i] = [fd["pecas"][i], por[i]]
    fontes_db: dict = {}
    for v in pecas:
        if v["id"] in por:
            f = v.get("fonte", "?")
            fontes_db[f] = min(fontes_db.get(f, 99.0), por[v["id"]])
    return {"pecas": por, "fontes": fontes_db, **({"corrigidas": corrigidas} if corrigidas else {})}


def saltos_da_cama(pecas: list[dict], alvos: dict, sala_db: float = -120.0) -> list[list[float]]:
    """[[t, dB]]: onde a cama ainda muda mais de SALTO_AVISO_DB de uma peça para a seguinte (dois lugares de barulho muito diferente). Vira aviso."""
    ps = [(float(v["t0"]), max(float(alvos[v["id"]]), sala_db)) for v in pecas if v["id"] in alvos]
    return [[round(q[0], 1), round(q[1] - p[1], 1)] for p, q in zip(ps, ps[1:]) if abs(q[1] - p[1]) > SALTO_AVISO_DB and max(p[1], q[1]) > OUVE_DB]


# ---------------------------------------------------------------- frase a frase (S7, S8)
PAUSA_FRASE_S = 0.20
ABAIXO_DB = 18.0           # a pausa fica pelo menos isto abaixo do nível da fala da peça
VALE_S, VALE_DB = 0.03, 12.0       # sem pausa, a troca de ganho cai num vale entre duas palavras
PEDACO_MIN_S = 0.6
PEDACO_S = 1.0             # frase comprida é lida em pedaços deste tamanho para cima
DESCE_FRASE_DB, SOBE_FRASE_DB = 3.0, 4.0
SOLTO_DB = 0.5             # até isto de diferença é o jeito de falar, e fica
DEGRAU_MAX_DB = 4.0        # entre dois pedaços vizinhos


def pedacos(y: np.ndarray, ativo: float) -> list[tuple[float, float, float]]:
    """A fala da peça em pedaços [(a, b, meio da troca seguinte)] em segundos: corta em toda pausa e, dentro da frase comprida, no vale entre
    palavras. Nunca no meio do som de uma palavra."""
    q = _quadros(y, PASSO_S, 0.03)
    fim = len(y) / SR
    pausas = trechos(q < ativo - ABAIXO_DB, minimo_s=PAUSA_FRASE_S)
    cortes = [(a, b, True) for a, b in pausas] + [(a, b, False) for a, b in trechos(q < ativo - VALE_DB, minimo_s=VALE_S) if not any(a < d and b > c for c, d in pausas)]
    out, ini = [], 0.0
    ordem = sorted(cortes)
    for k, (a, b, pausa) in enumerate(ordem):
        prox = next((c for c, _, p in ordem[k + 1:] if p), fim)      # o que sobra da frase não pode virar um toco
        if a - ini > 0.05 and (pausa or (a - ini >= PEDACO_S and prox - b >= PEDACO_MIN_S)):
            out.append((ini, a, (a + b) / 2))
            ini = b
        elif pausa and a - ini <= 0.05:
            ini = b
    if fim - ini > 0.05:
        out.append((ini, fim, fim))
    return out


def curva_das_frases(y: np.ndarray, ref: float) -> tuple[np.ndarray | None, list[float]]:
    """Ganho por amostra que traz cada pedaço da fala para perto do nível `ref` (de -3 a +4 dB; a diferença de até SOLTO_DB fica), trocando na pausa ou
    no vale entre palavras. None: um pedaço só, e vale o ganho da peça."""
    from motor.etapas.montagem.voz import nivel_ativo_db
    ativo = nivel_ativo_db(y)
    fr = pedacos(y, ativo) if ativo is not None else []
    if len(fr) < 2:
        return None, []
    g: list = []
    for a, b, _ in fr:
        n = nivel_ativo_db(y[int(a * SR):int(b * SR)]) if b - a >= PEDACO_MIN_S else None
        g.append(None if n is None else float(np.clip(np.sign(ref - n) * max(0.0, abs(ref - n) - SOLTO_DB), -DESCE_FRASE_DB, SOBE_FRASE_DB)))
    ks = [k for k, x in enumerate(g) if x is not None]
    if not ks:
        return None, []
    g = [x if x is not None else float(np.interp(k, ks, [g[j] for j in ks])) for k, x in enumerate(g)]      # interjeição curta vai com as vizinhas
    for ida in (range(1, len(g)), range(len(g) - 2, -1, -1)):
        for k in ida:
            v = g[k - 1] if ida.step > 0 else g[k + 1]
            g[k] = min(g[k], v + DEGRAU_MAX_DB)
    pts = [(0.0, g[0])]
    for k in range(1, len(fr)):
        meio = fr[k - 1][2]
        r = min(0.05, max(0.015, (fr[k][0] - fr[k - 1][1]) / 2))
        pts += [(max(meio - r, pts[-1][0] + 1e-4), g[k - 1]), (meio + r, g[k])]
    return _ganho([*pts, (len(y) / SR, g[-1])], len(y)), [round(float(x), 1) + 0.0 for x in g]


# ---------------------------------------------------------------- palavra que a limpeza apagou (S8)
APAGA_DB = 6.0
FALA_SOBRE_FUNDO_DB = 8.0  # a palavra está mesmo na gravação: passa disto acima do fundo dela
MISTURA_PALAVRA = 0.4


def palavras_da_peca(edl: dict, v: dict) -> list[tuple[float, float, str]]:
    """[(a, b, palavra)] em segundos a partir de `t0` da peça, da legenda e das palavras que o título levou."""
    ws = [*((edl.get("legendas") or {}).get("palavras") or []), *(((edl.get("origem") or {}).get("palavras_do_titulo") or {}).get("palavras") or [])]
    t0, t1 = float(v["t0"]), float(v["t1"])
    return sorted((float(w[0]) - t0, float(w[1]) - t0, str(w[2])) for w in ws if t0 - 0.02 <= float(w[0]) and float(w[1]) <= t1 + 0.05 and float(w[1]) > float(w[0]))


def devolver_palavras(cru: np.ndarray, limpo: np.ndarray, m: float, palavras: list, folga_s: float, vel: float = 1.0) -> tuple[np.ndarray, list[str]]:
    """A mistura limpo/original de uma peça, com o original de volta (até 1 - MISTURA_PALAVRA) dentro da palavra que a limpeza apagou na faixa da
    fala. O ruído que volta junto fica atrás da própria palavra."""
    fixo = (m * limpo + (1 - m) * cru).astype(np.float32)
    if m <= MISTURA_PALAVRA or not palavras or len(cru) < int(0.2 * SR):
        return fixo, []
    bc, bf = _banda(cru, 250, 4000), _banda(fixo, 250, 4000)
    piso = float(np.percentile(_quadros(bc, 0.02, 0.02), 5))
    peso, voltaram = np.zeros(len(cru), np.float32), []
    for a, b, w in palavras:
        i, j = int((a * vel + folga_s) * SR), int((b * vel + folga_s) * SR)
        i, j = max(0, i), min(len(cru), j)
        if j - i < int(0.04 * SR):
            continue
        dita = _db(bc[i:j])
        if dita > piso + FALA_SOBRE_FUNDO_DB and dita - _db(bf[i:j]) > APAGA_DB:
            r = int(0.05 * SR)
            i0, j0 = max(0, i - r), min(len(cru), j + r)
            peso[i0:j0] = np.maximum(peso[i0:j0], np.interp(np.arange(i0, j0), [i - r, i, j, j + r], [0, 1, 1, 0]))
            voltaram.append(w)
    if not voltaram:
        return fixo, []
    k = m - (m - MISTURA_PALAVRA) * peso
    return (k * limpo + (1 - k) * cru).astype(np.float32), voltaram


# ---------------------------------------------------------------- a música em volta da fala (S5, S6)
VOZ_PAROU_DB = -38.0       # o mesmo piso do ducking
PAUSA_S = 0.20
PAUSA_VOZ_DB = 19.0
PAUSA_ABAIXO_DB = 12.0     # na pausa, o filme fica no máximo isto abaixo da fala
PAUSA_SOBE_MAX_DB = 8.0
RAMPA_PAUSA_S = 0.08
FECHO_ABAIXO_DB = 1.5
FECHO_SOBE_S = 1.2


def piso_da_pausa(musica: np.ndarray, resto: np.ndarray, voz: np.ndarray, cala: list | None = None) -> tuple[np.ndarray | None, list]:
    """Entre duas frases a voz some e a música ainda está abaixada: ela sobe só o que falta para o conjunto ficar PAUSA_ABAIXO_DB abaixo da fala em
    volta, e devolve com rampa. A pausa da piada (`cala`) continua muda. -> (ganho por amostra, [[t, dur, dB]])."""
    from scipy.ndimage import uniform_filter1d

    from motor.etapas.montagem.voz import nivel_ativo_db
    N, geral = len(voz), nivel_ativo_db(voz)
    if geral is None:
        return None, []
    q = _quadros(voz, PASSO_S, 0.03)
    calada = q <= max(VOZ_PAROU_DB, geral - PAUSA_VOZ_DB)      # o fiapo de som no fim da palavra não segura a pausa
    fala = np.flatnonzero(~calada) * PASSO_S
    if not len(fala):
        return None, []
    ini, fim = float(fala[0]), float(fala[-1])
    em, er = (10 ** (_quadros(_mono(x), PASSO_S, 0.2) / 10) for x in (musica, resto))
    sobe, feitas = np.zeros(len(q)), []
    for a, b in trechos(calada, minimo_s=PAUSA_S):
        if a < ini or b > fim or any(a < float(c[1]) + 0.2 and b > float(c[0]) - 0.1 for c in cala or []):
            continue
        i, j = int(round(a / PASSO_S)), int(round(b / PASSO_S))
        nivel = nivel_ativo_db(np.concatenate([voz[max(0, int((a - 2) * SR)):int(a * SR)], voz[int(b * SR):int((b + 2) * SR)]]))
        if nivel is None or em[i:j].max() < 1e-9:
            continue
        falta = 10 ** ((nivel - PAUSA_ABAIXO_DB) / 10) - er[i:j]                                # o som do que se vê também tapa a pausa
        d = np.clip(10 * np.log10(np.maximum(falta, 1e-12) / np.maximum(em[i:j], 1e-9)), 0, PAUSA_SOBE_MAX_DB)
        r = max(1, int(min(RAMPA_PAUSA_S, (b - a) / 3) / PASSO_S))
        d = uniform_filter1d(d, 2 * r + 1, mode="nearest") * np.minimum(1, np.minimum(np.arange(j - i), np.arange(j - i)[::-1]) / r)
        if d.max() < 0.5:
            continue
        sobe[i:j] = d
        feitas.append([round(a, 2), round(b - a, 2), round(float(d.max()), 1)])
    return ((10 ** (np.interp(np.arange(N) / SR, np.arange(len(sobe)) * PASSO_S, sobe) / 20)).astype(np.float32) if feitas else None), feitas


BURACO_DB, BURACO_S = -35.0, 0.6


def buracos(mix: np.ndarray, voz: np.ndarray, cala: list | None = None) -> list[list[float]]:
    """O que ainda sobrou de quase silêncio entre a primeira e a última fala, fora da pausa pedida: [[t, dur]]. Vira aviso."""
    fala = np.flatnonzero(_quadros(voz, PASSO_S, 0.03) > VOZ_PAROU_DB) * PASSO_S
    if not len(fala):
        return []
    return [[round(float(a), 2), round(float(b - a), 2)] for a, b in trechos(_quadros(_mono(mix)) < BURACO_DB, minimo_s=BURACO_S)
            if a > fala[0] and b < fala[-1] and not any(a < float(c[1]) + 0.2 and b > float(c[0]) - 0.1 for c in cala or [])]


def _lufs(x: np.ndarray) -> float | None:
    import pyloudnorm as pyln
    if len(x) < int(0.45 * SR):
        return None
    v = pyln.Meter(SR).integrated_loudness((np.stack([x, x], 1) if x.ndim == 1 else x).astype(np.float64))
    return float(v) if np.isfinite(v) else None


def fecho_da_musica(antes: np.ndarray, ganho: np.ndarray, voz: np.ndarray) -> tuple[np.ndarray, dict | None]:
    """Da última fala ao fim: a música (`antes`, sem ducking) sai do nível abaixado e sobe em FECHO_SOBE_S até ficar FECHO_ABAIXO_DB abaixo da voz (a
    voz dos últimos 15 s de fala). Só desce em relação ao `ganho` que o ducking daria. -> (ganho novo, {"fala", "musica", "desce_db"})."""
    N = len(voz)
    fala = trechos(_quadros(voz, PASSO_S, 0.03) > VOZ_PAROU_DB, minimo_s=0.05)
    if not fala:
        return ganho, None
    f = int(fala[-1][1] * SR)
    if N - f < int(0.5 * SR):
        return ganho, None
    lv, lm = _lufs(voz[max(0, f - 15 * SR):f]), _lufs(antes[f:])
    if lv is None or lm is None:
        return ganho, None
    desce = max(0.0, lm - (lv - FECHO_ABAIXO_DB))
    tt = np.clip(np.arange(N - f) / SR / FECHO_SOBE_S, 0, 1)
    de = float(20 * np.log10(max(1e-4, float(np.median(ganho[max(0, f - int(0.05 * SR)):f + 1])))))
    curva = de + (-desce - de) * np.sin(tt * np.pi / 2) ** 2
    novo = ganho.copy()
    novo[f:] = np.minimum(ganho[f:], 10 ** (curva / 20))
    return novo.astype(np.float32), {"t": round(f / SR, 2), "fala_lufs": round(lv, 1), "musica_lufs": round(lm, 1), "desce_db": round(desce, 1)}


# ---------------------------------------------------------------- som do que se vê e efeitos (S8, S11, S12)
CEDE_MAX_DB = 5.0
CEDE_MARGEM_DB = 6.0
VIRADA_BASE_DB, APOIO_BASE_DB = -18.0, -12.0     # nível ouvido = base + o ganho do EDL, antes dos 4 dB que a fala tira: virada (-5) em -23, texto (-12) em -30, apoio (-15) em -27
EFEITO_SOBE_MAX_DB = 15.0


def ceder_a_fala(apoio: np.ndarray, voz: np.ndarray) -> tuple[np.ndarray, float]:
    """O chiado abre espaço só onde a voz está fraca: onde ela não fica CEDE_MARGEM_DB acima dele entre 2 e 6 kHz, ele desce até CEDE_MAX_DB. A descida
    vale para a passagem inteira (meio segundo), não sílaba a sílaba: não bombeia."""
    from scipy.ndimage import maximum_filter1d, median_filter, uniform_filter1d
    N, h = len(voz), int(0.1 * SR)
    n = N // h
    if n < 1 or not np.abs(apoio).max() > 0:
        return apoio, 0.0
    e = lambda x: 10 * np.log10(np.mean(x[:n * h].reshape(n, h).astype(np.float64) ** 2, 1) + 1e-12)      # noqa: E731
    ea = median_filter(e(_banda(_mono(apoio), 2000, 6000)), 5, mode="nearest")      # golpe solto (faca) não cobre palavra: só o som contínuo cede
    falta = np.where((e(voz) > VOZ_PAROU_DB) & (ea > -60), np.clip(CEDE_MARGEM_DB - (e(_banda(voz, 2000, 6000)) - ea), 0, CEDE_MAX_DB), 0.0)
    falta = uniform_filter1d(maximum_filter1d(falta, 5), 3)
    g = _ganho([((k + 0.5) * 0.1, -float(d)) for k, d in enumerate(falta)], N)
    return (apoio * g[:, None]).astype(np.float32), round(float(falta.max()), 1)


def ouvido_db(x: np.ndarray) -> float:
    """O nível que se ouve de um efeito: a maior média de 100 ms (o pico de um clique de 2 ms não diz nada)."""
    from scipy.ndimage import uniform_filter1d
    m = _mono(x).astype(np.float64)
    h = int(0.1 * SR)
    m = np.concatenate([np.zeros(h), m, np.zeros(h)])
    return float(10 * np.log10(uniform_filter1d(m ** 2, h).max() + 1e-12))


def nivelar_efeito(x: np.ndarray, ganho_edl_db: float, papel: str = "") -> np.ndarray:
    """O efeito (já no ganho do EDL) que ninguém ouviria sobe até o nível do papel dele, no máximo EFEITO_SOBE_MAX_DB, com o pico contido. O ganho do
    EDL continua mandando na ordem entre eles: quem pediu mais baixo ouve mais baixo. Nunca desce."""
    from motor.etapas.montagem.mix import limitar
    base = APOIO_BASE_DB if papel in ("foley", "fecho") else VIRADA_BASE_DB
    sobe = min(EFEITO_SOBE_MAX_DB, base + float(ganho_edl_db) - ouvido_db(x))
    if sobe <= 0.5:
        return x
    teto = -10.0 if ganho_edl_db > -9 else -14.0
    y = (x * 10 ** (sobe / 20)).astype(np.float32)
    return limitar(y, max(teto, float(20 * np.log10(np.abs(x).max() + 1e-9)))).astype(np.float32)


GOLPES_DB = 12.0
CHIADO_TETO_DB = -14.0
CHIADO_SEGURA_DB = 14.0    # o limitador não segura mais que isto: gravação só de cliques fica mais baixa, não esmagada


def chiado(x: np.ndarray, agudo: np.ndarray, alvo_db: float) -> np.ndarray:
    """A gravação no nível em que é ouvida sem virar estalo: som contínuo (fritura) se mede pelo meio dele; golpes soltos (faca) pelos golpes, porque
    entre eles é silêncio e o ganho disparava. O pico que ainda passa de CHIADO_TETO_DB é segurado em 4 ms, sem abaixar o resto."""
    from motor.etapas.montagem.mix import limitar
    h = int(0.05 * SR)
    n = max(1, len(agudo) // h)
    q = np.sqrt(np.mean(agudo[:n * (len(agudo) // n)].reshape(n, -1) ** 2, axis=1)) + 1e-9
    p60, p95 = np.percentile(q, 60), np.percentile(q, 95)
    ref = p95 if 20 * np.log10(p95 / p60) > GOLPES_DB else p60
    g = min(10 ** (alvo_db / 20) / max(1e-6, float(ref)), 10 ** ((CHIADO_TETO_DB + CHIADO_SEGURA_DB) / 20) / max(1e-6, float(np.abs(x).max())))
    return limitar((x * g).astype(np.float32), CHIADO_TETO_DB).astype(np.float32)
