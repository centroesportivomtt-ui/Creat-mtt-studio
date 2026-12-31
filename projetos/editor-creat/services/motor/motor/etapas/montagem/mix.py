"""MIX: voz (base) + trilha com ducking lento + SFX + som direto dos planos + tom de sala, master em -14 LUFS e pico real.

Reaproveita V2/py/mix.py (aprovado pelo dono em 17/11), como biblioteca:
- ducking pelo envelope da voz: ponte de 0,5 s sobre pausas curtas (sem bombear entre palavras), rampas assimétricas
  (desce `ducking.desce` s, sobe `ducking.sobe` s) e profundidade `ducking.db`;
- folga extra: onde a voz está fraca (fim de frase baixo), a cama desce mais, devagar, até a voz ficar >= 9 dB acima na
  banda da fala (250-4000 Hz);
- tom de sala SÓ do trecho `tom_sala` do EDL (o resolvedor escolhe trecho sem fala; o QA confere transcrevendo o stem
  'ambiente' — lição do laço "vai competir" de 17/11) + piso de ruído rosa a -66 dB para nunca haver silêncio digital;
- master: ganho para `master.lufs` (-14) e limitador de pico real (4x) com teto `master.tp` - 0,8 dB; depois, o pico real é
  medido DEPOIS do codec do filme (`limitar_no_codec`: AAC de verdade, ida e volta) e só onde o codec passa de `master.tp` -
  `MARGEM_CODEC` o ganho desce, até caber. Lição de 01/12 (Bastidor 27-11 V168/V172): mix em -1,8 dBTP, filme em +0,70 dBTP,
  um pico de 2 amostras no canal direito 0,3 s depois do "embaralha"; a margem fixa de 0,8 dB não cobre o que o codec faz;
- stems separados (voz, trilha, sfx, direto, ambiente) para o QA ouvir cada um;
- sons reais do banco (M6, opcional, `reais` = {"ambiente", "pontual"} de montagem/reais.py): ducking de -8 dB no ambiente e
  -4 dB no pontual com o MESMO envelope da voz, o ambiente segue a música (respiro +4 dB, drop -4 dB) e entra na folga extra
  junto com a cama; stem próprio `reais`. O som direto dos planos cobertos (> 50%) pelo ambiente real que ENTROU
  (`reais["ambiente_em"]`) desce 6 dB. Com reais=None a saída é idêntica à de antes.
"""
from __future__ import annotations

import pathlib

import numpy as np

from motor.etapas.montagem import nivel_som as NIV
from motor.etapas.montagem.comum import CODEC_AUDIO, SR, Fontes, ler_audio, montagem_de_hoje

MARGEM_CODEC = 0.3          # dB abaixo de master.tp que o áudio DEPOIS do AAC precisa ficar (a conferência mede o filme)
PASSADAS_CODEC = 4          # ida e volta pelo codec, no máximo; a última garantia é ganho global
QUADRO_AAC = 1024           # amostras por quadro AAC: a redução local se espalha por um quadro de cada lado


def picos4(x: np.ndarray) -> np.ndarray:
    """Pico real (4x) por amostra, em blocos."""
    from scipy.signal import resample_poly
    x2 = x if x.ndim == 2 else x[:, None]
    out = np.empty(len(x2), np.float32)
    B, P = SR * 8, 2048
    for i in range(0, len(x2), B):
        a = max(0, i - P)
        b = min(len(x2), i + B + P)
        up = resample_poly(x2[a:b].astype(np.float32), 4, 1, axis=0)
        pk = np.max(np.abs(up), 1)[: (b - a) * 4].reshape(-1, 4).max(1)
        n = min(B, len(x2) - i)
        out[i:i + n] = pk[i - a:i - a + n]
    return out


def true_peak_db(x: np.ndarray) -> float:
    return float(20 * np.log10(max(1e-9, float(picos4(x).max()))))


def limitar(x: np.ndarray, teto_db: float) -> np.ndarray:
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    pk = picos4(x)
    c = 10 ** (teto_db / 20)
    g = np.minimum(1, c / np.maximum(pk, 1e-9)).astype(np.float32)
    w = int(0.004 * SR)
    g = uniform_filter1d(minimum_filter1d(g, 2 * w + 1), 2 * w + 1)
    return x * (g[:, None] if x.ndim == 2 else g)


def pelo_codec(x: np.ndarray, pasta: pathlib.Path) -> np.ndarray:
    """Ida e volta pelo codec do filme (CODEC_AUDIO): o que a conferência e o celular vão ouvir, alinhado amostra a amostra."""
    import subprocess

    import soundfile as sf
    pasta = pathlib.Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    ent, sai = pasta / "_codec_in.wav", pasta / "_codec_out.m4a"
    x2 = _st(x)
    try:
        sf.write(str(ent), x2, SR, subtype="PCM_24")    # o mesmo formato do mix.wav que a composição codifica
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(ent), *CODEC_AUDIO, str(sai)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"codec de áudio falhou: {r.stderr[-400:]}")
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(sai), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                           capture_output=True)
        y = np.frombuffer(r.stdout, np.float32)
        y = y[: len(y) // 2 * 2].reshape(-1, 2)
    finally:
        for f in (ent, sai):
            f.unlink(missing_ok=True)
    out = np.zeros_like(x2)
    n = min(len(out), len(y))
    out[:n] = y[:n]
    return out


def limitar_no_codec(x: np.ndarray, teto_db: float, pasta: pathlib.Path, teto_mix: float | None = None,
                     passadas: int = PASSADAS_CODEC, codec=None) -> tuple[np.ndarray, dict]:
    """Limitador de pico real medido DEPOIS do codec (o mix sozinho pode estar em -1,8 dBTP e o AAC devolver +0,7).

    `x` já passou pelo limitador do mix (teto `teto_mix`). Cada passada: codifica, decodifica, mede o pico real (4x) por amostra
    e, onde passa de `teto_db`, (1) desce o ganho na medida do excesso, espalhado por um quadro AAC de cada lado (sem degrau), e
    (2) baixa o teto do limitador do mix em metade do excesso; o limitador roda de novo sobre o mix original. O resto do filme
    não muda. O codec é determinístico (medido em 01/12): o que passa aqui é o que a composição grava. Se ainda passar depois
    de `passadas`, a garantia final é ganho global pelo excesso (o LUFS cai na mesma medida, décimos de dB).
    `codec(x) -> x_decodificado` troca a ida e volta (testes). Devolve (mix, relatório)."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    ida = codec or (lambda a: pelo_codec(a, pasta))
    teto_mix = (teto_db - 0.5) if teto_mix is None else float(teto_mix)
    c = 10 ** (teto_db / 20)
    medidas: list[float] = []
    g_acc = np.ones(len(x), np.float32)
    extra = 0.0
    y = x

    def medir(z):
        pk = picos4(ida(z))
        tp = float(20 * np.log10(max(1e-9, float(pk.max()))))
        medidas.append(round(tp, 2))
        return pk, tp

    for _ in range(max(1, int(passadas))):
        pk, tp = medir(y)
        if tp <= teto_db:
            break
        g = np.minimum(1.0, c * 10 ** (-0.05 / 20) / np.maximum(pk, 1e-9)).astype(np.float32)   # 0,05 dB de folga só onde passa
        g_acc *= uniform_filter1d(minimum_filter1d(g, 2 * QUADRO_AAC + 1), 2 * QUADRO_AAC + 1)
        extra += 0.5 * (tp - teto_db)
        y = limitar(x * (g_acc[:, None] if x.ndim == 2 else g_acc), teto_mix - extra).astype(np.float32)
    else:
        pk, tp = medir(y)
    rel = {"true_peak_codec_db": round(tp, 2), "codec_passadas": medidas,
           "codec_reducao_local_max_db": round(max(0.0, float(-20 * np.log10(max(1e-9, float(g_acc.min()))))), 2),
           "codec_teto_extra_db": round(extra, 2)}
    k_total = 1.0
    for _ in range(3):                                      # garantia final: ganho global pelo excesso que sobrou
        if tp <= teto_db:
            break
        k = 10 ** ((teto_db - tp - 0.1) / 20)
        k_total *= k
        y = (y * k).astype(np.float32)
        pk, tp = medir(y)
    if k_total < 1.0:
        rel.update(true_peak_codec_db=round(tp, 2), codec_ganho_global_db=round(float(20 * np.log10(k_total)), 2))
    return y, rel


def audio_do_video(arquivo) -> np.ndarray:
    """Áudio do filme pronto, decodificado como a conferência decodifica (qa.Conferencia.audio_final)."""
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arquivo), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    y = np.frombuffer(r.stdout, np.float32)
    return y[: len(y) // 2 * 2].reshape(-1, 2).copy()


def conferir_final(final, mix_wav, edl: dict, pasta: pathlib.Path) -> dict:
    """Trava depois da composição (filme inteiro): mede o pico real do áudio DENTRO do final.mp4, como a conferência. Passou do
    teto (`master.tp`): o mix.wav passa de novo pelo limitador do codec, 0,2 dB mais fundo, e só o áudio do filme é refeito
    (vídeo copiado). Não devia acontecer (a mixagem já mede depois do mesmo codec); existe para nenhum caminho novo de áudio
    chegar à conferência com som estourando."""
    import os
    import subprocess

    import soundfile as sf
    master = {"lufs": -14.0, "tp": -1.0, **(edl.get("master") or {})}
    teto = float(master["tp"])
    tp = true_peak_db(audio_do_video(final))
    rel = {"true_peak_final_db": round(tp, 2)}
    if tp <= teto:
        return rel
    x, _ = sf.read(str(mix_wav), dtype="float32", always_2d=True)
    x, rc = limitar_no_codec(x, teto - MARGEM_CODEC - 0.2, pasta, teto_mix=teto - 0.8 - 0.2)
    sf.write(str(mix_wav), x, SR, subtype="PCM_24")
    final = pathlib.Path(final)
    tmp = final.with_name(final.stem + ".audio.tmp.mp4")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(final), "-i", str(mix_wav), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", *CODEC_AUDIO, "-t", f"{float(edl['duracao']):.4f}", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        return {**rel, "refeito": False, "erro": r.stderr[-300:]}
    os.replace(tmp, final)
    return {**rel, "refeito": True, "true_peak_final_db": round(true_peak_db(audio_do_video(final)), 2), "antes_db": round(tp, 2),
            **{k: v for k, v in rc.items() if k != "true_peak_codec_db"}}


def _st(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x], 1) if x.ndim == 1 else x


def tom_de_sala(edl: dict, fontes: Fontes, N: int, cfg=None) -> tuple[np.ndarray, dict]:
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(71)
    piso = sosfilt(butter(2, [120, 3500], "bp", fs=SR, output="sos"), rng.standard_normal((N, 2)), axis=0).astype(np.float32)
    piso *= 10 ** (-66 / 20) / (np.sqrt(np.mean(piso ** 2)) + 1e-9)
    ts = edl.get("tom_sala")
    if not ts:
        return piso, {"tom_sala": None}
    off = fontes.offset(ts["fonte"])
    x = ler_audio(fontes.audio(ts["fonte"]), ts["s0"] - off, ts["s1"] - ts["s0"], cfg=cfg)
    if len(x) < int(0.3 * SR) or float(np.abs(x).max()) < 1e-6:
        return piso, {"tom_sala": "vazio"}
    if ts.get("difuso"):
        # Ambiente com gente falando ao fundo (supermercado, evento): mantém o TIMBRE do lugar (espectro médio do trecho)
        # e joga fora a fase, então nenhuma palavra fica inteligível e o nível é constante (sem laço, sem bombear).
        from scipy.signal import welch
        f, pxx = welch(x, fs=SR, nperseg=4096)
        n = 1 << int(np.ceil(np.log2(N + 1)))
        fr = np.fft.rfftfreq(n, 1 / SR)
        mag = np.sqrt(np.interp(fr, f, pxx))
        out = np.zeros((N, 2), np.float32)
        for c in range(2):                      # dois canais com fases diferentes = largura estéreo natural
            fase = rng.uniform(0, 2 * np.pi, len(fr))
            out[:, c] = np.fft.irfft(mag * np.exp(1j * fase), n)[:N]
        alvo = 10 ** (float(ts.get("db", -48)) / 20)
        out *= alvo / (np.sqrt(np.mean(out ** 2)) + 1e-9)
        return out + piso, {"tom_sala": [ts["fonte"], ts["s0"], ts["s1"]], "difuso": True}
    # laço com crossfade longo (sem degrau, sem bombear)
    xf = min(int(0.4 * SR), len(x) // 3)
    out = np.zeros(N + len(x), np.float32)
    pos = 0
    w = np.sin(np.linspace(0, np.pi / 2, xf)) ** 2
    while pos < N:
        seg = x.copy()
        if pos > 0:
            seg[:xf] *= w
            pos -= xf
        seg[-xf:] *= w[::-1]
        out[pos:pos + len(seg)] += seg
        pos += len(seg)
    out = out[:N]
    alvo = 10 ** (float(ts.get("db", -48)) / 20)
    out *= alvo / (np.sqrt(np.mean(out ** 2)) + 1e-9)
    return _st(out) + piso, {"tom_sala": [ts["fonte"], ts["s0"], ts["s1"]], "laco_s": round(len(x) / SR, 2)}


# ------------------------------------------------------------------ 15/12: cama de ambiente casada com o fundo da fala
# Releitura, onda 3 (regra do dono de 11/11: "tom de sala constante por baixo da fala, sem corte de ruído entre um trecho e outro").
# Medido no ar em 15/12 (p_2455ef3278 v14, stems): o fundo DENTRO das peças de voz fica em -38 a -40 dB (a academia com música, que
# a limpeza deixa de propósito para a voz soar natural), e a cama do tom de sala em -52 dB; a cada vão entre peças o fundo caía
# 13 dB ("o ruído some entre os trechos" em 6 pontos). Sem `tom_sala` no EDL (p_374baca961 v5), o vão caía no piso rosa de -66 dB.
# Agora a cama acompanha o fundo da fala:
# - o fundo de cada peça é medido na própria pista de voz (percentil PISO_PCT dos quadros de 20 ms), limitado ao fundo da FONTE
#   (o menor entre as peças dela) + FUNDO_VARIA_DB: peça de fala corrida mede fala, não fundo;
# - (fechamento da onda, abaixo: a cama segue o fundo de CADA peça, não o maior) sob a peça o fundo somado fica entre a cama e a
#   cama + 3 dB (soma de potências), e no vão fica na cama. Salto máximo de 3 dB por construção; a cama nunca desce abaixo do nível
#   pedido no EDL (tom_sala.db);
# - sem tom de sala no EDL (ou trecho vazio), a cama nasce do próprio fundo da voz: o espectro dos quadros sem fala, com fase
#   aleatória (o timbre do lugar, nenhuma palavra), no mesmo nível;
# - teto TETO_CAMA_DB: fundo de fonte mais alto que isso não é copiado (a cama não vira chiado); o relatório diz o salto que sobra.
PISO_PCT = 5               # percentil dos quadros de 20 ms da peça que é o fundo (fala tem micro pausas; o fundo é o chão delas)
TETO_CAMA_DB = -36.0       # dB (nível da voz -17 LUFS): a cama nunca passa disso
QUADRO_CAMA = 0.02
CAMA_FOLGA_DB = 1.0        # a cama fica 1 dB acima do maior fundo medido: o percentil 5 dos quadros fica ~0,3 dB abaixo do nível
                           # médio do ruído, e com a folga o salto peça/vão fica em ~2,7 dB (sem ela passava de 3 dB)


def _env_db(x: np.ndarray) -> np.ndarray:
    h = max(1, int(QUADRO_CAMA * SR))
    n = len(x) // h
    if n == 0:
        return np.zeros(0)
    return 20 * np.log10(np.sqrt(np.mean(x[: n * h].reshape(n, h).astype(np.float64) ** 2, axis=1)) + 1e-10)


FUNDO_VARIA_DB = 6.0       # o fundo de uma mesma gravação não varia mais que isso entre as peças dela; acima, a peça mediu fala


def fundos_da_voz(voz: np.ndarray, pecas: list[dict]) -> dict:
    """{"pecas": {id: dB}, "fontes": {fonte: dB}}: o fundo de cada peça na pista de voz montada (sem 60 ms das pontas, que são
    o fade) e o de cada fonte (o menor das peças dela). O fundo da peça é limitado a fonte + FUNDO_VARIA_DB: peça de fala
    corrida, sem micro pausa, mede a fala e não o fundo (p_374baca961 v5: uma só fonte com "fundos" de -36 a -68 dB)."""
    brutos = {}
    for v in pecas or []:
        a, b = int((float(v["t0"]) + 0.06) * SR), int((float(v["t1"]) - 0.06) * SR)
        e = _env_db(voz[max(0, a):max(0, b)])
        e = e[e > -100]                                     # silêncio digital (peça sem som) não é fundo
        if len(e) < 10:
            continue
        brutos[v["id"]] = (v.get("fonte", "?"), float(np.percentile(e, PISO_PCT)))
    por_fonte: dict = {}
    for fid, f in brutos.values():
        por_fonte[fid] = round(min(por_fonte.get(fid, f), f), 1)
    por_peca = {i: round(min(f, por_fonte[fid] + FUNDO_VARIA_DB), 1) for i, (fid, f) in brutos.items()}
    return {"pecas": por_peca, "fontes": por_fonte}


def cama_do_fundo(voz: np.ndarray, pecas: list[dict], N: int, nivel_db: float, seed: int = 72) -> np.ndarray | None:
    """Cama estéreo com o timbre do fundo da própria voz: os quadros de 20 ms das peças que ficam a até 3 dB do fundo delas
    (só fundo, nenhuma palavra), espectro médio, fase aleatória, no nível pedido. None sem quadros de fundo suficientes."""
    from scipy.signal import welch
    h = int(QUADRO_CAMA * SR)
    trechos = []
    for v in pecas or []:
        a, b = int((float(v["t0"]) + 0.06) * SR), int((float(v["t1"]) - 0.06) * SR)
        x = voz[max(0, a):max(0, b)]
        e = _env_db(x)
        if len(e) < 10:
            continue
        lim = float(np.percentile(e[e > -100], PISO_PCT)) + 3.0 if (e > -100).any() else -200
        for i in np.flatnonzero((e <= lim) & (e > -100)):
            trechos.append(x[i * h:(i + 1) * h])
    if len(trechos) < 10:
        return None
    ruido = np.concatenate(trechos).astype(np.float64)
    f, pxx = welch(ruido, fs=SR, nperseg=min(2048, len(ruido)))
    rng = np.random.default_rng(seed)
    n = 1 << int(np.ceil(np.log2(N + 1)))
    fr = np.fft.rfftfreq(n, 1 / SR)
    mag = np.sqrt(np.interp(fr, f, pxx))
    out = np.zeros((N, 2), np.float32)
    for c in range(2):
        out[:, c] = np.fft.irfft(mag * np.exp(1j * rng.uniform(0, 2 * np.pi, len(fr))), n)[:N]
    out *= 10 ** (nivel_db / 20) / (10 ** (_rms_mono_db(out) / 20) + 1e-12)
    return out


def _rms_mono_db(x: np.ndarray) -> float:
    """Nível (dB) da soma mono (média dos canais): o que o celular em mono e a conferência ouvem. Dois canais de fase
    diferente (a cama difusa) somam 3 dB abaixo do nível de cada canal; a voz (igual nos dois) não perde nada."""
    m = x.mean(1) if x.ndim == 2 else x
    return float(20 * np.log10(float(np.sqrt(np.mean(m.astype(np.float64) ** 2))) + 1e-12))


# 15/12 (fechamento da onda 3): a cama acompanha o fundo LOCAL. Antes ela subia até o MAIOR fundo entre todas as peças de todas as
# fontes e cobria o filme inteiro, com o timbre de todas misturado: num Reel com o Marcos falando no carro (fundo -65 dB) e no salão
# (-38 dB, gente e música), a fala do carro ganhava por baixo o murmúrio do salão a -37 dB, quase 30 dB acima do que tinha ("fundo
# com ruído estranho", regra do dono de 11/11). Agora:
# - sob cada peça a cama fica no fundo DELA (+ CAMA_FOLGA_DB, até TETO_CAMA_DB); nos vãos, rampa em dB entre a peça de antes e a de
#   depois; antes da 1a e depois da última, o nível da peça da ponta. Na emenda colada entre fontes, rampa de RAMPA_EMENDA_S;
# - o fundo de uma peça nunca sobe mais que ~3 dB (a cama no nível do próprio fundo soma +3 dB, e é isso que tira o buraco);
# - sem tom de sala no EDL, o timbre da cama vem de CADA fonte (os quadros sem fala das peças dela), trocado com pesos de
#   potência constante nas rampas; com tom de sala, a cama dele recebe a curva de ganho (nunca abaixo do nível pedido no EDL).
RAMPA_EMENDA_S = 0.06       # meia rampa (s) nas pontas de cada peça: a troca de nível na emenda colada entre fontes não é seca
PASSO_CAMA_S = 0.01         # resolução da curva de nível da cama


def _curva(pontos: list[tuple[float, float]], N: int) -> np.ndarray:
    """Curva por amostra (N) a partir de pontos (t, valor) já em ordem, interpolada a cada PASSO_CAMA_S (constante nas pontas)."""
    xs = np.array([p[0] for p in pontos], np.float64)
    ys = np.array([p[1] for p in pontos], np.float64)
    nq = max(2, int(np.ceil(N / SR / PASSO_CAMA_S)) + 1)
    tt = np.arange(nq) * PASSO_CAMA_S
    grade = np.interp(tt, xs, ys)
    return np.interp(np.arange(N) / SR, tt, grade)


def _pontos_das_pecas(pecas: list[dict], valor) -> list[tuple[float, float]]:
    """(t, valor(peça)) nas duas pontas de cada peça (aparadas em RAMPA_EMENDA_S), em ordem de tempo. Peça sem valor fica de fora."""
    pts = []
    for v in pecas:
        y = valor(v)
        if y is None:
            continue
        a, b = float(v["t0"]) + RAMPA_EMENDA_S, float(v["t1"]) - RAMPA_EMENDA_S
        b = max(a, b)
        pts += [(a, float(y)), (b, float(y))]
    pts.sort(key=lambda p: p[0])
    return pts


def niveis_da_cama(pecas: list[dict], fundos: dict) -> dict:
    """{id: nível da cama sob a peça (dB)}: o fundo da peça + CAMA_FOLGA_DB, até TETO_CAMA_DB. Peça sem fundo medido fica de fora."""
    return {i: round(min(float(f) + CAMA_FOLGA_DB, TETO_CAMA_DB), 1) for i, f in (fundos or {}).items()}


SALA_NA_PAUSA_DB, SALA_SOBE_MAX_DB = -41.0, 12.0


def sala_na_pausa(amb: np.ndarray, edl: dict, N: int) -> np.ndarray:
    """23/12: onde a música se cala para a piada, o som da sala sobe até SALA_NA_PAUSA_DB. O vazio de -52 dB por meio segundo soava como falha no celular;
    no filme aprovado a pausa nunca passa de -45 dB."""
    trechos = [(float(a), float(b)) for a, b in (edl.get("trilha") or {}).get("cala") or []]
    atual = _rms_mono_db(amb) if trechos else 0.0
    sobe = min(SALA_SOBE_MAX_DB, SALA_NA_PAUSA_DB - atual)
    if not trechos or sobe <= 0.5 or atual < -75:
        return amb
    tt = np.arange(N) / SR
    k = np.zeros(N, np.float32)
    for a, b in trechos:
        k = np.maximum(k, np.interp(tt, [a - 0.1, a + 0.1, b - 0.1, b + 0.15], [0.0, 1.0, 1.0, 0.0]).astype(np.float32))
    return (amb * (10 ** (sobe * k / 20))[:, None]).astype(np.float32)


def _avisar(edl: dict, nota: str) -> None:
    avs = edl.setdefault("origem", {}).setdefault("avisos", [])
    if isinstance(avs, list) and nota not in avs:
        avs.append(nota)


def casar_cama(amb: np.ndarray, voz: np.ndarray, edl: dict, N: int, fontes: Fontes | None = None, cfg=None,
               limpeza: dict | None = None) -> tuple[np.ndarray, dict]:
    """A cama de ambiente (tom de sala + piso rosa) segue o fundo de cada trecho de fala (fundo local, no máximo TETO_CAMA_DB) e,
    sem tom de sala, nasce do fundo de cada fonte. Devolve (cama, relatório "cama")."""
    pecas = sorted(edl.get("voz") or [], key=lambda v: float(v["t0"]))
    if not pecas:
        return amb, {"cama": None}
    fd = fundos_da_voz(voz, pecas)
    if not fd["pecas"]:
        return amb, {"cama": {"motivo": "fundo da voz não medido"}}
    if montagem_de_hoje(edl):                              # 23/12: peça curta não tem pausa e media a própria fala como fundo
        fd = NIV.corrigir_fundos(fd, voz, pecas, fontes, cfg, _rms_mono_db(amb), limpeza)
    alvos = niveis_da_cama(pecas, fd["pecas"])
    maior = float(max(fd["pecas"].values()))
    alvo = float(max(alvos.values()))
    tem_tom = bool(edl.get("tom_sala"))
    atual = _rms_mono_db(amb)
    nivel = _curva(_pontos_das_pecas(pecas, lambda v: alvos.get(v["id"])), N)          # dB por amostra
    rel = {"fundos_fontes_db": fd["fontes"], "maior_fundo_db": round(maior, 1), "alvo_db": round(alvo, 1),
           "alvos_pecas_db": alvos, "antes_db": round(atual, 1),
           **({"fundos_corrigidos_db": fd["corrigidas"]} if fd.get("corrigidas") else {})}
    if montagem_de_hoje(edl) and (saltos := NIV.saltos_da_cama(pecas, alvos, atual)):
        rel["saltos_db"] = saltos
        _avisar(edl, "som: o fundo muda muito de um corte para o outro em " + ", ".join(f"{t:.1f} s ({abs(d):.0f} dB)" for t, d in saltos[:4]).replace(".", ","))
    if maior > TETO_CAMA_DB:
        rel["teto"] = f"fundo da fonte a {maior:.1f} dB, acima do teto da cama ({TETO_CAMA_DB:.0f} dB): sobra {maior - TETO_CAMA_DB:.1f} dB de salto"
    if not tem_tom or atual < -62.0:                       # sem tom de sala (ou só o piso rosa, -69 dB na soma mono): a cama vem do fundo da voz
        fontes = sorted({v.get("fonte", "?") for v in pecas if v["id"] in alvos})
        geral = None
        timbres = {}
        for f in fontes:                                   # o timbre de cada lugar, no nível 0 dB (a curva dá o nível)
            t = cama_do_fundo(voz, [v for v in pecas if v.get("fonte", "?") == f], N, 0.0, seed=72 + len(timbres))
            if t is None:
                geral = geral if geral is not None else cama_do_fundo(voz, pecas, N, 0.0)
                t = geral
            if t is not None:
                timbres[f] = t
        if not timbres:
            rel["motivo"] = "sem quadros de fundo para fazer a cama"
            return amb, {"cama": rel}
        pesos = {f: _curva(_pontos_das_pecas(pecas, lambda v, f=f: (1.0 if v.get("fonte", "?") == f else 0.0) if v["id"] in alvos else None), N)
                 for f in timbres}
        soma2 = np.sqrt(sum(w ** 2 for w in pesos.values())) + 1e-9          # potência constante na troca de lugar
        g = (10 ** (nivel / 20)).astype(np.float32)
        nova = np.zeros((N, 2), np.float32)
        for f, t in timbres.items():
            nova += t * ((pesos[f] / soma2).astype(np.float32) * g)[:, None]
        rel.update(origem="fundo da voz", depois_db=round(alvo, 1), timbres=sorted(timbres))
        return (amb + nova).astype(np.float32), {"cama": rel}
    alvo_t = np.maximum(nivel, atual)                     # nunca abaixo do nível que a direção pediu (tom_sala.db)
    if float(alvo_t.max()) <= atual + 0.5:                 # a cama pedida já cobre o fundo da fala
        rel.update(origem="tom de sala", depois_db=round(atual, 1))
        return amb, {"cama": rel}
    g = (10 ** ((alvo_t - atual) / 20)).astype(np.float32)
    rel.update(origem="tom de sala", depois_db=round(float(alvo_t.max()), 1), ganho_db=round(float(alvo_t.max()) - atual, 1))
    return (amb * g[:, None]).astype(np.float32), {"cama": rel}


# ------------------------------------------------------------------ 16/12: curva de energia vira automação de volume da trilha
# Onda 4 da releitura (frente de ritmo). Antes a música tocava num nível só do começo ao fim (só o ducking mexia): o gancho calmo,
# a prova e o AUGE tinham a mesma cama, e "A LINHA" v11 chegou ao clímax com a música no mesmo volume da explicação. Agora a
# intensidade de cada bloco (a curva que o diretor escreve, 1 a 5, guardada em `blocos[].intensidade`) vira automação: o pico da
# curva fica em 0 dB e cada ponto abaixo desce AUTOMACAO_DB_POR_NIVEL, até AUTOMACAO_MAX_DB. A subida para o pico é rápida (a
# explosão cai no corte do auge), a descida é lenta. A automação entra ANTES do nível da cama (o LUFS pedido em `ganho_db`
# continua valendo para a música inteira) e o ducking sob a fala continua por cima, igual. Curva plana ou blocos sem intensidade
# (EDL antigo): nada muda.
AUTOMACAO_DB_POR_NIVEL = 1.5
AUTOMACAO_MAX_DB = 6.0
RAMPA_SOBE_PICO_S = 0.08      # subida para o pico (o drop): quase seca, no corte
RAMPA_S = 0.6                 # as outras trocas de nível: sem degrau audível


def automacao_trilha(edl: dict, N: int) -> tuple[np.ndarray | None, dict]:
    """Função pura: ganho linear por amostra (N) da trilha pela curva de intensidade dos blocos, ou None quando a curva é plana
    ou não existe. Relatório: dB de cada bloco."""
    blocos = sorted((b for b in edl.get("blocos") or [] if isinstance(b.get("intensidade"), (int, float))
                     and b.get("t0") is not None and b.get("t1") is not None), key=lambda b: float(b["t0"]))
    if not blocos:
        return None, {"automacao": None}
    topo = max(float(b["intensidade"]) for b in blocos)
    if all(float(b["intensidade"]) == topo for b in blocos):
        return None, {"automacao": "curva plana"}
    dbs = [-min(AUTOMACAO_MAX_DB, (topo - float(b["intensidade"])) * AUTOMACAO_DB_POR_NIVEL) for b in blocos]
    pts: list[tuple[float, float]] = []
    for k, (b, g) in enumerate(zip(blocos, dbs)):
        t0, t1 = float(b["t0"]), float(b["t1"])
        if k > 0:
            ant = dbs[k - 1]
            r = RAMPA_SOBE_PICO_S if g > ant and g == 0.0 else RAMPA_S
            ini = max(t0, pts[-1][0] + 1e-3) if pts else t0
            pts.append((ini, ant))                            # a troca começa no corte e leva `r` s
            pts.append((min(ini + r, max(ini + 1e-3, t1)), g))
        else:
            pts.append((t0, g))
        pts.append((max(t1, pts[-1][0] + 1e-3), g))
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    tt = np.arange(N) / SR
    g = (10 ** (np.interp(tt, xs, ys) / 20)).astype(np.float32)
    # 16/12 (fechamento): bloco sem id (EDL escrito à mão) não derruba a mixagem; a automação é tempero
    return g, {"automacao": {str(b.get("id") or f"bloco{k}"): round(d, 1) for k, (b, d) in enumerate(zip(blocos, dbs))}}


DIRETO_SOB_REAL_DB = 6.0


def sob_ambiente_real(p: dict, ambiente_em) -> bool:
    """O plano está mais da metade sob um ambiente real que entrou na pista?"""
    if not ambiente_em:
        return False
    dur = max(1e-6, float(p["t1"]) - float(p["t0"]))
    cob = sum(max(0.0, min(float(p["t1"]), float(b)) - max(float(p["t0"]), float(a))) for a, b in ambiente_em)
    return cob / dur > 0.5


def som_direto(edl: dict, fontes: Fontes, N: int, cfg=None, ambiente_em=None) -> np.ndarray:
    """Som do próprio plano como textura (V1 'nat'), no ganho pedido, com fades de 40 ms. Sob ambiente real que entrou
    (`ambiente_em`, M6), 6 dB abaixo: dois "lugares" ao mesmo tempo embolam."""
    out = np.zeros(N, np.float32)
    for p in edl.get("planos", []):
        g = p.get("som_direto_db")
        if g is None:
            continue
        if sob_ambiente_real(p, ambiente_em):
            g = float(g) - DIRETO_SOB_REAL_DB
        vel = float(p.get("vel", 1.0) or 1.0)
        dur = p["t1"] - p["t0"]
        try:
            x = ler_audio(fontes.audio(p["fonte"]), p["s0"] - fontes.offset(p["fonte"]), dur * vel, cfg=cfg)
        except Exception:  # noqa: BLE001 - fonte sem áudio
            continue
        if abs(vel - 1) > 1e-3:
            n = int(round(dur * SR))
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
        fd = min(int(0.04 * SR), len(x) // 2)
        x[:fd] *= np.linspace(0, 1, fd)
        x[-fd:] *= np.linspace(1, 0, fd)
        a = int(round(p["t0"] * SR))
        n = min(len(x), N - a)
        if n > 0:
            out[a:a + n] += x[:n] * 10 ** ((-23 + float(g)) / 20)
    return out


def mixar(edl: dict, voz: np.ndarray, trilha: np.ndarray, fx: np.ndarray, fontes: Fontes, saida: pathlib.Path, cfg=None,
          reais: dict | None = None, codec=None, apoio: np.ndarray | None = None, limpeza: dict | None = None) -> dict:
    """Soma voz + cama + SFX (cartões, transições, pixelado, chips) + tom de sala + som direto (+ sons reais), leva a -14 LUFS e
    passa SEMPRE pelos dois limitadores no fim, depois de tudo somado e do fade: pico real do mix (teto - 0,8 dB) e pico real
    medido depois do codec (teto - MARGEM_CODEC). `codec` troca a ida e volta do AAC (testes). `apoio`: o som do que se vê já no nível do
    filme pronto (trilha.no_agudo): entra sem ducking, e quem cede lugar à voz é a música. `limpeza`: {id da peça: dB que a limpeza tirou do fundo dela}."""
    import pyloudnorm as pyln
    import soundfile as sf
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    from scipy.signal import butter, sosfilt

    N = int(round(edl["duracao"] * SR))
    saida.mkdir(parents=True, exist_ok=True)
    tr = edl.get("trilha", {}) or {}
    duck = {"db": 10.0, "desce": 0.4, "sobe": 0.55, **(tr.get("ducking") or {})}
    meter = pyln.Meter(SR)

    # trilha no nível pedido (LUFS integrado da cama antes do ducking)
    if np.abs(trilha).max() > 0:
        lt = meter.integrated_loudness(trilha.astype(np.float64))
        if np.isfinite(lt):
            trilha = trilha * 10 ** ((float(tr.get("ganho_db", -14)) - lt) / 20)
    # 16/12 (onda 4): a curva de intensidade dos blocos vira automação de volume, antes do ducking. Fechamento (achado do revisor):
    # entra DEPOIS do LUFS da cama, só descendo (pico a 0 dB): antes o LUFS vinha depois e os blocos baixos puxavam o integrado
    # para baixo, então o pico subia acima do nível antigo e a música ficava mais alta sob a voz no auge. E só no EDL do
    # contrato de 16/12: a remontagem de versão antiga não muda a mixagem que o dono já ouviu.
    rel_auto: dict = {"automacao": None}
    from motor.etapas.montagem.trilha import contrato_onda4
    if np.abs(trilha).max() > 0 and contrato_onda4(edl) and not tr.get("show"):
        g_auto, rel_auto = automacao_trilha(edl, N)
        if g_auto is not None:
            trilha = trilha * g_auto[: len(trilha), None]

    gmus = None
    if reais is not None:                                   # o ambiente real segue a música (envelope ANTES do ducking)
        from motor.etapas.montagem.reais import ganho_musica
        gmus = ganho_musica(trilha, N)[:, None]

    # ducking pelo envelope da voz (V2)
    h = int(0.01 * SR)
    e = np.sqrt(np.convolve(voz ** 2, np.ones(h) / h, "same")[::h] + 1e-12)
    fala = maximum_filter1d((e > 10 ** (-38 / 20)).astype(np.float32), int(0.50 / 0.01))
    t = np.arange(len(fala)) * 0.01
    g = np.zeros_like(fala)
    v = 0.0
    for i in range(len(fala)):
        v = min(fala[i], v + 0.01 / duck["desce"]) if fala[i] > v else max(fala[i], v - 0.01 / duck["sobe"])
        g[i] = v
    g = np.sin(g * np.pi / 2) ** 2
    tt = np.arange(N) / SR
    gm = np.interp(tt, t, 10 ** (-duck["db"] * g / 20)).astype(np.float32)[:, None]
    hoje, solta, rel_novo = montagem_de_hoje(edl), trilha, {}
    if hoje and apoio is not None:                          # 23/12: o chiado cede onde a voz está fraca, antes de a folga olhar para ele
        apoio, cedeu = NIV.ceder_a_fala(apoio, voz)
        rel_novo["apoio_cede_max_db"] = cedeu
    trilha = trilha * gm
    fx = fx * np.interp(tt, t, 10 ** (-4.0 * g / 20)).astype(np.float32)[:, None]
    rr = None
    if reais is not None:                                   # som real: -8 dB (ambiente) / -4 dB (pontual) sob a voz
        ra = reais["ambiente"][:N] * gmus * np.interp(tt, t, 10 ** (-8.0 * g / 20)).astype(np.float32)[:, None]
        rp = reais["pontual"][:N] * np.interp(tt, t, 10 ** (-4.0 * g / 20)).astype(np.float32)[:, None]
        rr = (ra + rp).astype(np.float32)

    # folga extra onde a voz está fraca: cama desce até a voz ficar >= 9 dB acima na banda da fala
    sosb = butter(2, [250, 4000], "bp", fs=SR, output="sos")
    vb = sosfilt(sosb, voz).astype(np.float32)
    cb = sosfilt(sosb, (trilha + fx + (rr if rr is not None else 0) + (apoio if apoio is not None and not hoje else 0)).mean(1)).astype(np.float32)
    hw = int(0.2 * SR)
    nh = N // hw
    extra_max = 0.0
    if nh > 0:
        rv = np.sqrt(np.mean(vb[:nh * hw].reshape(nh, hw) ** 2, 1) + 1e-12)
        rc = np.sqrt(np.mean(cb[:nh * hw].reshape(nh, hw) ** 2, 1) + 1e-12)
        marg = 20 * np.log10(rv / rc)
        # 23/12: na respiração entre duas palavras a voz está a -45 dB e a conta mandava descer mais 6 dB: a música sumia justo no buraco que ela
        # tapa. No filme novo a folga extra só vale enquanto alguém fala (o mesmo piso do ducking)
        piso_v = -38 if hoje else -52
        extra = np.where(rv > 10 ** (piso_v / 20), np.clip(9.0 - marg, 0, 6.0), 0.0)
        extra = uniform_filter1d(maximum_filter1d(extra, 5), 4)
        ge = np.interp(tt, (np.arange(nh) + 0.5) * 0.2, 10 ** (-extra / 20)).astype(np.float32)[:, None]
        trilha, fx = trilha * ge, (fx if hoje else fx * ge)      # no filme novo o efeito já entra no nível em que se ouve
        gm = gm * ge
        if rr is not None:
            rr = rr * ge
        extra_max = float(extra.max())
    if apoio is not None:
        fx = fx + apoio

    amb, rel_amb = tom_de_sala(edl, fontes, N, cfg)
    amb, rel_cama = casar_cama(amb, voz, edl, N, fontes, cfg, limpeza)  # 15/12: o fundo não some nem salta entre os trechos de fala
    ambiente_em = (reais or {}).get("ambiente_em") if reais is not None else None
    direto = _st(som_direto(edl, fontes, N, cfg, ambiente_em))
    if hoje:
        amb = sala_na_pausa(amb, edl, N)
        if np.abs(trilha).max() > 0:
            gp, rel_novo["pausas"] = NIV.piso_da_pausa(trilha, fx + amb + direto + (rr if rr is not None else 0), voz, tr.get("cala"))
            gm = gm[:, 0] * (gp if gp is not None else 1.0)
            gm, rel_novo["fecho"] = NIV.fecho_da_musica(solta, gm, voz)
            trilha = solta * gm[:, None]
    rel_amb.update(rel_cama)
    vz = _st(voz)
    mix = (vz + trilha + fx + amb + direto).astype(np.float32)
    if rr is not None:
        mix = (mix + rr).astype(np.float32)
    if hoje and np.abs(trilha).max() > 0 and (sobrou := NIV.buracos(mix, voz, tr.get("cala"))):
        rel_novo["buracos"] = sobrou
        _avisar(edl, "som: quase silêncio entre as falas em " + ", ".join(f"{a:.1f} s ({d:.1f} s)" for a, d in sobrou[:4]).replace(".", ",") + ": a música some nesse ponto")

    master = {"lufs": -14.0, "tp": -1.0, **(edl.get("master") or {})}
    teto = float(master["tp"]) - 0.8
    gt = 1.0
    for _ in range(5):
        lf = meter.integrated_loudness(mix.astype(np.float64))
        if not np.isfinite(lf):
            break
        k = 10 ** ((float(master["lufs"]) - lf) / 20)
        gt *= k
        mix = limitar(mix * k, teto)
    fd = int(0.3 * SR)
    if N > fd:
        mix[-fd:] *= (np.linspace(1, 0, fd) ** 1.5)[:, None]
    # o filme sai em AAC: o pico que a conferência e o celular medem é o DEPOIS do codec (01/12, V168/V172 +0,70 dBTP)
    mix, rel_codec = limitar_no_codec(mix, float(master["tp"]) - MARGEM_CODEC, saida, teto_mix=teto, codec=codec)
    sf.write(str(saida / "mix.wav"), mix, SR, subtype="PCM_24")
    stems = {}
    for nome, x in (("voz", vz), ("trilha", trilha), ("sfx", fx), ("direto", direto), ("ambiente", amb)) + ((("reais", rr),) if rr is not None else ()):
        p = saida / f"stem_{nome}.flac"
        sf.write(str(p), np.clip(x * gt, -1, 1).astype(np.float32), SR, subtype="PCM_24")
        stems[nome] = str(p)
    fm = np.interp(tt, t, fala) > 0.5
    margem = None
    if fm.any():                                            # margem na banda da fala (o grave do bumbo não mascara a voz)
        rv_ = np.sqrt(np.mean(sosfilt(sosb, voz)[fm] ** 2))
        rt_ = np.sqrt(np.mean(sosfilt(sosb, (trilha + fx + amb + (rr if rr is not None else 0)).mean(1))[fm] ** 2)) + 1e-12
        margem = round(float(20 * np.log10(rv_ / rt_)), 1)
    return {"mix": str(saida / "mix.wav"), "stems": stems, "lufs": round(float(meter.integrated_loudness(mix.astype(np.float64))), 2),
            "true_peak_db": round(true_peak_db(mix), 2), "ganho_total_db": round(20 * np.log10(gt), 2), "voz_sobre_cama_db": margem,
            "folga_extra_max_db": round(extra_max, 1), **rel_codec, **rel_amb, **rel_auto, **rel_novo,
            **({"direto_sob_real": [p.get("id") for p in edl.get("planos", []) if p.get("som_direto_db") is not None
                                    and sob_ambiente_real(p, ambiente_em)]} if reais is not None else {})}
