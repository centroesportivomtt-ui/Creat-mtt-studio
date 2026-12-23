"""VOZ: a espinha do filme. Cada peça `voz[]` do EDL sai da fonte, passa pela cadeia leve de 17/11 e é colocada em t0.

Reaproveita V2/py/voz_build.py, sem caminho fixo:
- trecho s0..s1 lido direto do arquivo (offset da fonte respeitado), com 40 ms de folga para a emenda;
- limpeza com IA: DeepFilterNet3 em ONNX (dfn3.py, sem torch), com 1 s de contexto antes da peça. A mistura do limpo com o
  original é escolhida POR FONTE pelo medidor de voz DNSMOS (`limpeza.auto`): o máximo de fundo limpo sem a nota da voz cair
  (regra do dono: voz natural, sem artefato). Mistura fixa quando o EDL manda (`limpeza.mistura` sem `auto`). Sem o modelo,
  só a cadeia leve;
- voz de rádio (01/12, padrão): passa-alta 80 Hz, compressor 3:1 suave, presença +1,8 dB em 3 kHz e de-esser por limiar
  (5-8 kHz, só no "s" que passa da vogal); depois, nivelamento por peça (±3 dB) e a voz inteira de volta a -17 LUFS.
  EDITOR_VOZ_RADIO=0 volta à cadeia leve de 17/11 (passa-alta 85 Hz, de-esser do ffmpeg, compressor 1,8:1);
- nível: cada fonte é levada a -17 LUFS medidos só nas peças usadas dela (vozes de câmeras diferentes ficam iguais);
- velocidade da fala (`vel`) por atempo (sem mudar o tom) e emendas com fade de 25 ms (crossfade de 28 ms entre peças coladas).
Saída: (voz_mono float32 em 48 kHz com o tamanho do filme, relatório por peça).
"""
from __future__ import annotations

import numpy as np

from motor.etapas import abafo
from motor.etapas.montagem import nivel_som as NIV
from motor.etapas.montagem.comum import SR, Fontes, ffmpeg, ler_audio, montagem_de_hoje

FOLGA = 0.04
FADE = 0.025
ALVO_LUFS = -17.0


SOBREPOE_TOL = 0.005    # s: menos que isto é arredondamento (a emenda colada de 28 ms é feita aqui, a partir de t0 = t1 anterior)


def sobreposicoes(voz: list[dict], tol: float = SOBREPOE_TOL) -> list[dict]:
    """Peças de voz que começam antes de uma anterior acabar NO FILME (t0 < t1 de alguma peça anterior - tol). A colocação abaixo
    SOMA as duas: voz em dobro, pico alto e palavra repetida. Devolve [{"antes", "depois", "s"}] na ordem do filme."""
    out = []
    ordem = sorted(voz or [], key=lambda v: (float(v["t0"]), float(v["t1"])))
    fim, dono = None, None
    for v in ordem:
        if fim is not None and float(v["t0"]) < fim - tol:
            out.append({"antes": dono, "depois": v.get("id"), "s": round(fim - float(v["t0"]), 4)})
        if fim is None or float(v["t1"]) > fim:
            fim, dono = float(v["t1"]), v.get("id")
    return out


CONTEXTO = 2.0           # s de áudio antes da peça só para a IA (a normalização dela tem memória de ~1 s); é descartado
MISTURAS = (0.0, 0.6, 0.7, 0.8, 0.9, 1.0)
QUEDA_VOZ_MAX = 0.15     # a nota da VOZ (DNSMOS SIG) não pode cair mais que isso em relação à melhor: regra "sem artefato"
GANHO_MIN = 0.10         # limpar só vale se a nota geral subir pelo menos isso (fonte já limpa: fica o original)
MARGEM_TOTAL = 0.10      # 100% IA só se ganhar da mistura de 90% por mais que isso (voz 100% da IA é o último recurso)
AMOSTRA_S = 30.0
_LIMPADOR = None
_TRAVA = __import__("threading").Lock()
log = __import__("logging").getLogger(__name__)


def limpador(cfg):
    """DeepFilterNet3 em ONNX (motor/etapas/montagem/dfn3.py). Só guarda a instância que carregou: sem modelo agora, o próximo
    filme tenta de novo (o download do boot pode terminar depois)."""
    global _LIMPADOR
    with _TRAVA:
        if _LIMPADOR is not None and _LIMPADOR.disponivel:
            return _LIMPADOR
        from motor.etapas.montagem.dfn3 import Limpador
        L = Limpador(cfg)
        if L.disponivel:
            _LIMPADOR = L
        return L


def escolher_mistura(cru: np.ndarray, limpo: np.ndarray, cfg, sr: int = SR, padrao: float = 0.8) -> dict:
    """Quanto do limpo entra (0..1), escolhido pelo medidor de voz (DNSMOS) nesta FONTE: o máximo de fundo limpo sem a voz
    perder qualidade. Regra: entre as misturas cuja nota de voz (SIG) fica a até 0,15 da melhor, a de maior nota geral
    (OVRL); empate (até 0,03) fica com a mistura MENOR (mais natural). Sem medidor: `padrao`.
    Devolve {"mistura", "antes", "depois", "medida": bool}."""
    from motor import qualidade_voz as Q
    antes = Q.notas(cru, sr, cfg)
    if antes is None:
        log.warning("medidor de voz indisponível: mistura de reserva %.2f", padrao)
        return {"mistura": padrao, "antes": None, "depois": None, "medida": False}
    cand = {m: (antes if m == 0.0 else Q.notas(m * limpo + (1 - m) * cru, sr, cfg)) for m in MISTURAS}
    cand = {m: c for m, c in cand.items() if c}
    sig_max = max(c["sig"] for c in cand.values())
    ok = {m: c for m, c in cand.items() if c["sig"] >= sig_max - QUEDA_VOZ_MAX}
    if 1.0 in ok and 0.9 in ok and ok[1.0]["ovrl"] < ok[0.9]["ovrl"] + MARGEM_TOTAL:
        ok.pop(1.0)                                        # 100% IA só quando ganha com folga
    melhor = max(c["ovrl"] for c in ok.values())
    m = min(k for k, c in ok.items() if c["ovrl"] >= melhor - 0.03)
    if m > 0.0 and cand[m]["ovrl"] < antes["ovrl"] + GANHO_MIN:
        m = 0.0                                            # a limpeza não melhorou de verdade: fica o original
    return {"mistura": m, "antes": antes, "depois": cand[m], "medida": True}


def amostra(crus: list, limpos: list, energias: list, sr: int = SR, seg: float = AMOSTRA_S):
    """Peças de MAIS ENERGIA (fala de verdade, não silêncio nem abertura) até `seg` segundos, sem copiar a fonte inteira."""
    ordem = sorted(range(len(crus)), key=lambda i: -energias[i])
    a, b, total = [], [], 0
    for i in ordem:
        a.append(crus[i])
        b.append(limpos[i])
        total += len(crus[i])
        if total >= seg * sr:
            break
    n = int(seg * sr)
    return np.concatenate(a)[:n], np.concatenate(b)[:n]


# ------------------------------------------------------------------ voz de rádio (01/12)
# Depois da limpeza (DFN3) e antes do mix: passa-altas 80 Hz (12 dB/oitava), compressão suave 3:1 (ataque 10 ms, release
# 120 ms, 3 a 5 dB nos picos), presença larga em 3 kHz e de-esser por limiar (5 a 8 kHz, só onde o "s" passa da vogal).
# Depois, nivelamento por peça (no máximo ±3 dB) em volta do alvo de -17 LUFS da voz (o mix continua levando o filme a -14).
# EDITOR_VOZ_RADIO=0 volta à cadeia leve de 17/11, sem nivelamento por peça.
RADIO_HP = "highpass=f=80:poles=2"                               # 2 polos = 12 dB/oitava
RADIO_COMP = "acompressor=threshold={thr:.1f}dB:ratio=3:attack=10:release=120:knee=4:makeup=1:detection=rms"
RADIO_COMP_ACIMA_DB = 5.0     # limiar = alvo da voz (-17 LUFS) + 5 dB = -12 dB: 3,3 a 4,5 dB de redução (p95) nos picos das 6
                              # gravações reais do dono (bench 01/12); -13 dB passava de 5 dB em 4 das 6
RADIO_PRESENCA = "equalizer=f=3000:t=q:w=0.6:g=1.8"              # Q 0,6 ~ 2,3 oitavas: largo, sem cor nasal
DS_BANDA = (5000.0, 8000.0)
DS_VOZ = (300.0, 3000.0)
DS_LIMIAR_DB = 0.0            # "s" acima da vogal: energia 5-8 kHz passa da banda da voz (300-3000 Hz) na mesma janela
DS_RAZAO = 2.5                # acima do limiar, a banda desce (1 - 1/2,5) do excesso
DS_MAX_DB = 6.0               # de-esser suave: nunca mais que 6 dB, só na banda
DS_PISO_DB = 22.0             # só mexe com a banda acima de (nível ativo da peça - 22 dB): o "s" forte das gravações do dono
                              # fica de -11 a -20 dB do nível ativo (bench 01/12); abaixo disso é "s" fraco ou fundo
DS_SOBRE_FUNDO_DB = 10.0      # e só 10 dB acima do chiado constante da própria banda (percentil 20 da peça)
NIVEL_MAX_DB = 3.0            # nivelamento por peça: no máximo ±3 dB (dinâmica de quem fala continua)
NIVEL_MORTO_DB = 1.0          # diferença menor que isso não mexe
NIVEL_MIN_S = 0.35            # peça mais curta que isso não tem nível confiável: fica com o da fonte


def radio_ligado() -> bool:
    import os
    return os.environ.get("EDITOR_VOZ_RADIO", "1").strip() != "0"


def _janelas_db(x: np.ndarray, sr: int, jan_s: float, passo_s: float) -> np.ndarray:
    """Nível RMS (dB) em janelas `jan_s` a cada `passo_s`, centradas em k*passo."""
    from scipy.ndimage import uniform_filter1d
    p = int(round(passo_s * sr))
    e = uniform_filter1d((x.astype(np.float64)) ** 2, max(1, int(round(jan_s * sr))), mode="nearest")[::p]
    return 10 * np.log10(e + 1e-14)


def nivel_ativo_db(x: np.ndarray, sr: int = SR) -> float | None:
    """Nível ativo da fala (dB): energia média das janelas de 50 ms que estão a até 25 dB da mais forte (pausas e ruído fora),
    no espírito do ITU-T P.56. Serve a peças curtas, onde o LUFS integrado (blocos de 400 ms) não mede."""
    if len(x) < int(0.05 * sr):
        return None
    lv = _janelas_db(x, sr, 0.05, 0.01)
    ok = lv > lv.max() - 25
    if ok.sum() < 3:
        return None
    return float(10 * np.log10(np.mean(10 ** (lv[ok] / 10))))


def desessar(x: np.ndarray, sr: int = SR) -> tuple[np.ndarray, dict]:
    """De-esser por limiar, em faixa: só a banda 5-8 kHz desce, e só onde ela passa da banda da voz (300-3000 Hz) na mesma
    janela de 5 ms ("s", "x", "ch" fortes). Filtros de fase zero: com ganho 1 a saída é a entrada, amostra a amostra.
    Ganho com ataque de 1 ms e soltura de 60 ms, suavizado (sem estalo, sem "lisp"). Devolve (y, {"ds_max_db", "ds_pct"})."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import butter, sosfiltfilt
    x = np.asarray(x, np.float32)
    if len(x) < int(0.03 * sr):
        return x, {"ds_max_db": 0.0, "ds_pct": 0.0}
    banda = sosfiltfilt(butter(3, DS_BANDA, "bp", fs=sr, output="sos"), x.astype(np.float64))
    vozb = sosfiltfilt(butter(2, DS_VOZ, "bp", fs=sr, output="sos"), x.astype(np.float64))
    passo = 0.001
    lb = _janelas_db(banda, sr, 0.005, passo)
    lv = _janelas_db(vozb, sr, 0.005, passo)
    ativo = nivel_ativo_db(x, sr)
    piso = (ativo - DS_PISO_DB) if ativo is not None else -200.0
    piso = max(piso, float(np.percentile(lb, 20)) + DS_SOBRE_FUNDO_DB)   # e acima do chiado constante (o "s" sobe dele)
    excesso = np.where(lb > piso, lb - lv - DS_LIMIAR_DB, 0.0)
    alvo = np.clip(excesso * (1 - 1 / DS_RAZAO), 0.0, DS_MAX_DB)
    # balística: ataque 1 ms, soltura 60 ms (a 1 kHz de controle)
    ka, kr = 1 - np.exp(-passo / 0.001), 1 - np.exp(-passo / 0.060)
    gr = np.empty_like(alvo)
    v = 0.0
    for i, a in enumerate(alvo):
        v += (a - v) * (ka if a > v else kr)
        gr[i] = v
    gr = uniform_filter1d(gr, 3)
    if float(gr.max()) < 0.05:
        return x, {"ds_max_db": 0.0, "ds_pct": 0.0}
    t = np.arange(len(gr)) * passo
    g = 10 ** (-np.interp(np.arange(len(x)) / sr, t, gr) / 20)
    y = (x - (1 - g) * banda).astype(np.float32)
    return y, {"ds_max_db": round(float(gr.max()), 1), "ds_pct": round(100 * float((gr > 1.0).mean()), 1)}


def cadeia_radio(x: np.ndarray, vel: float, tmpdir, cfg=None) -> tuple[np.ndarray, dict]:
    """passa-alta 80 Hz + compressor 3:1 + presença 3 kHz + atempo (uma chamada de ffmpeg) e o de-esser por limiar (numpy),
    depois da compressão (o compressor segura a vogal mais que o "s": de-esser antes deixaria o "s" subir de novo)."""
    import soundfile as sf
    ent = tmpdir / "_v_in.wav"
    sai = tmpdir / "_v_out.wav"
    sf.write(ent, x, SR, subtype="FLOAT")
    af = ",".join((RADIO_HP, RADIO_COMP.format(thr=ALVO_LUFS + RADIO_COMP_ACIMA_DB), RADIO_PRESENCA))
    af += _atempo(vel)
    ffmpeg(["-i", str(ent), "-af", af, "-c:a", "pcm_f32le", str(sai)], cfg)
    y, _ = sf.read(sai, dtype="float32")
    return desessar(y, SR)


def nivel_de_referencia(ys: list, sr: int = SR) -> float | None:
    """O nível do filme: a mediana (pesada pela duração) do nível ativo das peças. None com menos de duas peças que dê para medir."""
    ok = [(n, len(y)) for y in ys if len(y) >= NIVEL_MIN_S * sr and (n := nivel_ativo_db(y, sr)) is not None]
    if len(ok) < 2:
        return None
    meio, acc = sum(w for _, w in ok) / 2, 0
    for ref, w in sorted(ok):
        acc += w
        if acc >= meio:
            break
    return ref


def niveis_por_peca(ys: list, sr: int = SR) -> list[float]:
    """Correção (dB) de cada peça para a mesma sonoridade: a diferença do nível ativo dela para a mediana das peças (pesada
    pela duração), no máximo ±NIVEL_MAX_DB, zero abaixo de NIVEL_MORTO_DB e em peça curta demais para medir."""
    niv = [nivel_ativo_db(y, sr) if len(y) >= NIVEL_MIN_S * sr else None for y in ys]
    ref = nivel_de_referencia(ys, sr)
    if ref is None:
        return [0.0] * len(ys)
    out = []
    for n in niv:
        d = 0.0 if n is None else ref - n
        out.append(0.0 if abs(d) < NIVEL_MORTO_DB else float(np.clip(d, -NIVEL_MAX_DB, NIVEL_MAX_DB)))
    return out


def _atempo(vel: float) -> str:
    af = ""
    v = float(vel or 1.0)
    if abs(v - 1.0) > 1e-3:
        while v > 2.0:
            af += ",atempo=2.0"
            v /= 2.0
        af += f",atempo={v:.5f}"
    return af


def cadeia(x: np.ndarray, vel: float, tmpdir, cfg=None) -> np.ndarray:
    """passa-alta + de-esser + compressor (cadeia de 17/11) + atempo, numa chamada de ffmpeg (EDITOR_VOZ_RADIO=0)."""
    import soundfile as sf
    ent = tmpdir / "_v_in.wav"
    sai = tmpdir / "_v_out.wav"
    sf.write(ent, x, SR, subtype="FLOAT")
    af = "highpass=f=85:poles=2,deesser=i=0.3:m=0.5:f=0.5,acompressor=threshold=-26dB:ratio=1.8:attack=18:release=260:makeup=1:knee=8"
    v = float(vel or 1.0)
    if abs(v - 1.0) > 1e-3:
        while v > 2.0:
            af += ",atempo=2.0"
            v /= 2.0
        af += f",atempo={v:.5f}"
    ffmpeg(["-i", str(ent), "-af", af, "-c:a", "pcm_f32le", str(sai)], cfg)
    y, _ = sf.read(sai, dtype="float32")
    return y


def montar_voz(edl: dict, fontes: Fontes, tmpdir, cfg=None, progresso=None) -> tuple[np.ndarray, list[dict]]:
    import pyloudnorm as pyln
    tmpdir.mkdir(parents=True, exist_ok=True)
    N = int(round(edl["duracao"] * SR))
    voz = np.zeros(N, np.float32)
    pecas = sorted(edl.get("voz", []), key=lambda v: v["t0"])
    if not pecas:
        return voz, []
    # 1) trechos crus (com folga) e limpeza por IA (DeepFilterNet3 ONNX), com 1 s de contexto antes só para a IA
    L = limpador(cfg)
    crus, limpos, rel = [], [], []
    hoje, queda = montagem_de_hoje(edl), {}                # 23/12: quanto a limpeza abaixa o fundo de cada gravação (a cama do mix precisa saber)
    for i, v in enumerate(pecas):
        off = fontes.offset(v["fonte"])
        a = v["s0"] - off - FOLGA
        ctx = min(CONTEXTO, max(0.0, a)) if L.disponivel else 0.0
        x = ler_audio(fontes.audio(v["fonte"]), a - ctx, (v["s1"] - v["s0"]) + 2 * FOLGA + ctx, cfg=cfg)
        k = int(round(ctx * SR))
        crus.append(x[k:])
        lx = L.enhance(x) if L.disponivel else None
        limpos.append(lx[k:] if lx is not None else None)
        if hoje and lx is not None:
            queda[v["fonte"]] = max(queda.get(v["fonte"], 0.0), NIV.queda_do_fundo(x, lx))
        rel.append({"id": v["id"], "fonte": v["fonte"], "limpeza_ia": bool(L.disponivel)})
        if progresso:
            progresso(0.4 * (i + 1) / len(pecas), f"Voz: limpeza {i + 1}/{len(pecas)}")
    # mistura por FONTE para as peças `auto` (mesmo ruído, mesmo tratamento); peça com mistura fixa no EDL usa a dela
    misturas: dict[int, float] = {}
    medidas: dict[int, dict] = {}
    if L.disponivel:
        for fid in {v["fonte"] for v in pecas}:
            auto = [i for i, v in enumerate(pecas) if v["fonte"] == fid and (v.get("limpeza") or {}).get("auto")]
            if auto:
                en = [float(np.mean(crus[i] ** 2)) for i in auto]
                cru_a, limpo_a = amostra([crus[i] for i in auto], [limpos[i] for i in auto], en)
                r = escolher_mistura(cru_a, limpo_a, cfg, padrao=float((pecas[auto[0]].get("limpeza") or {}).get("mistura", 0.8)))
                for i in auto:
                    misturas[i], medidas[i] = r["mistura"], r
        for i, v in enumerate(pecas):
            if i not in misturas:
                misturas[i] = float((v.get("limpeza") or {}).get("mistura", 0.8))
                medidas[i] = {"antes": None, "depois": None}
    brutos = []
    for i, v in enumerate(pecas):
        m = misturas.get(i)
        y = crus[i] if m is None else (m * limpos[i] + (1 - m) * crus[i]).astype(np.float32)
        if hoje and m:                                     # 23/12: a IA tirava 28 dB de um «aqui» dito baixo: palavra dita não some
            y, voltaram = NIV.devolver_palavras(crus[i], limpos[i], m, NIV.palavras_da_peca(edl, v), FOLGA, float(v.get("vel", 1.0) or 1.0))
            rel[i]["limpeza_abaixa_db"] = round(NIV.queda_na_mistura(queda.get(v["fonte"], 0.0), m), 1)
            if voltaram:
                rel[i]["palavras_devolvidas"] = voltaram
        brutos.append(abafo.aplicar(y, SR, float(v["s0"]) - FOLGA, v.get("abafa")))      # 22/12: murmúrio colado na palavra
        limpos[i] = None                                   # solta a memória do limpo assim que a peça está pronta
        if m is not None:
            rel[i].update(mistura=m, voz_antes=medidas[i]["antes"], voz_depois=medidas[i]["depois"])
    if progresso:
        progresso(0.5, "Voz: limpeza pronta")
    # 2) nível por fonte: -17 LUFS medidos nas peças usadas
    meter = pyln.Meter(SR)
    ganho = {}
    for fid in {v["fonte"] for v in pecas}:
        xs = np.concatenate([b for b, v in zip(brutos, pecas) if v["fonte"] == fid])
        if len(xs) < int(0.5 * SR):
            xs = np.tile(xs, int(np.ceil(0.5 * SR / max(1, len(xs)))) + 1)
        lf = meter.integrated_loudness(xs.astype(np.float64))
        ganho[fid] = 10 ** ((ALVO_LUFS - lf) / 20) if np.isfinite(lf) else 1.0
        ganho[fid] = float(min(ganho[fid], 10 ** (24 / 20)))
    # 3) cadeia + atempo (voz de rádio por padrão; EDITOR_VOZ_RADIO=0 = cadeia leve de 17/11)
    radio = radio_ligado()
    ys = []
    antes = [NIV.baixo_e_fala(b) if hoje else None for b in brutos]
    for i, (v, x) in enumerate(zip(pecas, brutos)):
        pedido = 10 ** (float(v.get("ganho_db", 0) or 0) / 20)
        if radio:                                          # o ganho pedido no EDL entra DEPOIS do nivelamento (fica exato)
            y, info = cadeia_radio(x * ganho[v["fonte"]], float(v.get("vel", 1.0) or 1.0), tmpdir, cfg)
            rel[i]["radio"] = info
        else:
            y = cadeia(x * ganho[v["fonte"]] * pedido, float(v.get("vel", 1.0) or 1.0), tmpdir, cfg)
        ys.append(y)
        brutos[i] = None
    if radio:
        # 3b) nivelamento: cada peça para a mesma sonoridade (±3 dB no máximo) e a voz inteira de volta ao alvo de -17 LUFS (a
        # compressão tirou nível; a cama e o ducking do mix contam com ele); por fim, o `ganho_db` pedido no EDL
        corr = niveis_por_peca(ys)
        ref = nivel_de_referencia(ys) if hoje else None
        if hoje and ref is None and len(ys) == 1:          # um depoimento inteiro numa peça só: as frases se acertam pelo nível dele
            ref = nivel_ativo_db(ys[0])
        for i, c in enumerate(corr):                       # 23/12: peça com mais de uma frase é nivelada frase a frase, e o ganho troca na pausa
            curva, por_frase = NIV.curva_das_frases(ys[i], ref) if ref is not None else (None, [])
            ys[i] = ys[i] * (10 ** (c / 20) if curva is None else curva)
            if por_frase:
                rel[i]["frases_db"] = por_frase
        tudo = np.concatenate(ys).astype(np.float64)
        if len(tudo) < int(0.5 * SR):
            tudo = np.tile(tudo, int(np.ceil(0.5 * SR / max(1, len(tudo)))) + 1)
        lf = meter.integrated_loudness(tudo)
        gg = float(np.clip(ALVO_LUFS - lf, -6.0, 6.0)) if np.isfinite(lf) else 0.0
        ys = [(y * 10 ** ((gg + float(v.get("ganho_db", 0) or 0)) / 20)).astype(np.float32) for y, v in zip(ys, pecas)]
        for i, c in enumerate(corr):
            rel[i]["radio"].update(nivel_peca_db=round(c, 1), nivel_global_db=round(gg, 1))
    for i, y in enumerate(ys if hoje else []):             # o compressor aproxima o fundo da voz: desconta do que a limpeza abaixou
        depois = NIV.baixo_e_fala(y)
        if antes[i] and depois:
            perto = (depois[0] - depois[1]) - (antes[i][0] - antes[i][1])
            rel[i]["limpeza_abaixa_db"] = round(rel[i].get("limpeza_abaixa_db", 0.0) - max(0.0, perto), 1)
    # 4) colocação
    fd = int(FADE * SR)
    for i, (v, y) in enumerate(zip(pecas, ys)):
        vel = float(v.get("vel", 1.0) or 1.0)
        corta = int(round(FOLGA / vel * SR))
        colar_ant = i > 0 and abs(pecas[i - 1]["t1"] - v["t0"]) < 0.02
        xf = int(0.028 * SR) if colar_ant else fd
        inicio = int(round(v["t0"] * SR)) - (xf if colar_ant else 0)
        y = y[max(0, corta - (xf if colar_ant else 0)):]
        alvo = int(round((v["t1"] - v["t0"]) * SR)) + (xf if colar_ant else 0)
        fade_fim = int(round(float(v.get("fade_fim") or 0) * SR))     # 01/12: corte sem vale limpo, fade que TERMINA no corte
        y = y[: alvo + (0 if fade_fim else fd)]
        if len(y) == 0:
            continue
        ent = min(xf, len(y))
        y[:ent] *= np.sin(np.linspace(0, np.pi / 2, ent)) ** 2
        sai = min(fade_fim or fd, len(y))
        y[-sai:] *= np.cos(np.linspace(0, np.pi / 2, sai)) ** 2
        a = max(0, inicio)
        b = min(N, a + len(y))
        voz[a:b] += y[: b - a]
        rel[i].update(t0=v["t0"], dur_real=round(len(y) / SR, 3), dur_edl=round(v["t1"] - v["t0"], 3), ganho_db=round(20 * np.log10(ganho[v["fonte"]]), 1))
        if progresso:
            progresso(0.5 + 0.5 * (i + 1) / len(pecas), f"Voz: emenda {i + 1}/{len(pecas)}")
    for f in ("_v_in.wav", "_v_out.wav"):
        (tmpdir / f).unlink(missing_ok=True)
    return voz, rel
