"""01/12, Bastidor 27-11: V164 passou em true_peak (-1,54 dBTP) e as versões do conserto (V168, V172) saíram com +0,70 dBTP.

Causa medida nos arquivos reais: o mix.wav das três estava em -1,80 dBTP (montagem.json); o estouro era um pico de 2 amostras no
canal direito do AAC, 0,3 s depois do "embaralha", criado pelo codec (substituição perceptual de ruído do AAC do ffmpeg, ligada por
padrão). O conserto não somava voz em dobro (nenhuma sobreposição de voz no EDL da V172). Correção: AAC sem PNS (comum.CODEC_AUDIO),
pico real medido DEPOIS do codec na mixagem (mix.limitar_no_codec), trava no filme pronto (mix.conferir_final) e, como regra
nova, nenhuma peça de voz por cima de outra no filme (resolvedor, montagem e conserto)."""
import copy
import pathlib
import subprocess

import numpy as np
import pytest
import soundfile as sf

from motor.etapas.montagem import cortes as C
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import voz as VZ
from motor.etapas.montagem.comum import CODEC_AUDIO, SR, Fontes

MOTOR = pathlib.Path(__file__).resolve().parents[1] / "motor"


def _tp(x):
    return MIX.true_peak_db(x)


def _rajadas_agudas(N: int, semente: int = 5, n: int = 60, ganho: float = 3.0) -> np.ndarray:
    """Som de "embaralha"/risco: rajadas curtas de ruído agudo (3-12 kHz), só no canal direito, ataque seco."""
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(semente)
    sos = butter(2, [3000, 12000], "bp", fs=SR, output="sos")
    out = np.zeros((N, 2), np.float32)
    m = int(0.015 * SR)
    for _ in range(n):
        a = int(rng.integers(0, N - m))
        out[a:a + m, 1] += (sosfilt(sos, rng.standard_normal(m)) * np.exp(-np.arange(m) / (0.003 * SR)) * ganho).astype(np.float32)
    return out


def _filme_falado(N: int, semente: int = 5):
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(semente)
    t = np.arange(N) / SR
    voz = (sosfilt(butter(2, [150, 3500], "bp", fs=SR, output="sos"), rng.standard_normal(N)) * (0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)) ** 2
           * 0.25).astype(np.float32)
    chimbal = sosfilt(butter(4, 6000, "hp", fs=SR, output="sos"), rng.standard_normal((N, 2)), axis=0)
    env = np.zeros(N)
    for k in range(0, N, int(SR * 0.125)):
        m = min(int(0.03 * SR), N - k)
        env[k:k + m] = np.exp(-np.arange(m) / (0.005 * SR))
    mus = (0.3 * np.stack([np.sin(2 * np.pi * 110 * t)] * 2, 1) + chimbal * env[:, None] * 0.6).astype(np.float32)
    return voz, mus


# ------------------------------------------------------------------ codec
def test_codec_do_filme_sem_pns_e_a_composicao_usa_o_mesmo():
    assert CODEC_AUDIO[CODEC_AUDIO.index("-aac_pns") + 1] == "0"
    assert CODEC_AUDIO[CODEC_AUDIO.index("-b:a") + 1] == "256k" and CODEC_AUDIO[CODEC_AUDIO.index("-c:a") + 1] == "aac"
    comp = (MOTOR / "etapas" / "montagem" / "comp.py").read_text(encoding="utf-8")
    assert comp.count("*CODEC_AUDIO]") == 2 and '"-c:a", "aac"' not in comp      # filme inteiro e filme em partes


def test_ida_e_volta_pelo_codec_e_alinhada_e_deterministica(tmp_path):
    rng = np.random.default_rng(0)
    x = (0.1 * rng.standard_normal((SR * 2 + 77, 2))).astype(np.float32)
    x[SR:SR + 8] += 0.7
    a, b = MIX.pelo_codec(x, tmp_path), MIX.pelo_codec(x, tmp_path)
    assert a.shape == x.shape and np.array_equal(a, b)
    janela = slice(SR - 200, SR + 200)
    c = np.correlate(a[janela, 0], x[SR - 100:SR + 100, 0], "valid")
    assert int(np.argmax(c)) - 100 == 0                                       # sem atraso do codec
    assert not list(tmp_path.iterdir())                                       # não deixa arquivo de trabalho


def test_limitador_do_codec_desce_so_onde_o_codec_estoura(tmp_path):
    """Codec de mentira que sobe 4 dB os picos de um trecho (o que a PNS fazia): o mix desce ali e o resto fica igual."""
    N = SR * 4
    t = np.arange(N) / SR
    x = np.stack([0.5 * np.sin(2 * np.pi * 300 * t)] * 2, 1).astype(np.float32)
    x[int(2.0 * SR):int(2.05 * SR)] *= 1.6                                   # 0,8: perto do teto do mix (-1,8 dBTP = 0,81)
    zona = np.zeros(N, np.float32)
    zona[int(2.0 * SR):int(2.05 * SR)] = 1.0

    def codec_ruim(z):
        return (z * (1 + zona[:, None] * (10 ** (4 / 20) - 1))).astype(np.float32)

    assert _tp(codec_ruim(x)) > 1.0
    y, rel = MIX.limitar_no_codec(x, -1.3, tmp_path, teto_mix=-1.8, codec=codec_ruim)
    assert _tp(codec_ruim(y)) <= -1.3 and rel["true_peak_codec_db"] <= -1.3
    assert len(rel["codec_passadas"]) >= 2 and rel["codec_passadas"][0] > 1.0
    longe = np.r_[0:int(1.5 * SR), int(2.6 * SR):N]
    assert np.allclose(y[longe], x[longe], atol=1e-6)                         # só a vizinhança do estouro mudou
    assert "codec_ganho_global_db" not in rel


def test_limitador_do_codec_nao_mexe_quando_o_codec_nao_passa(tmp_path):
    x = (0.05 * np.random.default_rng(1).standard_normal((SR, 2))).astype(np.float32)   # picos ~ -12 dBTP
    y, rel = MIX.limitar_no_codec(x, -1.3, tmp_path, codec=lambda z: z)
    assert y is x and rel["codec_passadas"] == [rel["true_peak_codec_db"]]


def test_mix_com_sfx_agudo_alto_fica_no_teto_depois_do_aac(tmp_path):
    """Voz + música com chimbal + "embaralha" muito alto no canal direito: o filme em AAC (o codec de verdade, como a composição
    grava num .mp4) fica <= -1 dBTP, o que a conferência exige."""
    N = SR * 12
    voz, mus = _filme_falado(N)
    fx = _rajadas_agudas(N)
    edl = {"duracao": N / SR, "trilha": {"ganho_db": -13}, "master": {"lufs": -14, "tp": -1.0}, "sfx": [], "planos": [], "fontes": {},
           "tom_sala": None}
    r = MIX.mixar(edl, voz, mus, fx, Fontes(edl), tmp_path)
    assert abs(r["lufs"] + 14) <= 0.5 and r["true_peak_db"] <= -1.0
    assert r["true_peak_codec_db"] <= -1.3
    mp4 = tmp_path / "filme.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30", "-i", r["mix"],
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", *CODEC_AUDIO, "-t", f"{N / SR:.4f}", str(mp4)],
                   check=True)
    assert _tp(MIX.audio_do_video(mp4)) <= -1.0


def test_trava_no_filme_pronto_refaz_so_o_audio_quando_estoura(tmp_path):
    N = SR * 3
    rng = np.random.default_rng(3)
    x = (rng.standard_normal((N, 2)) * 0.35).astype(np.float32)
    x = x / np.abs(x).max() * 0.999                                          # quente de propósito: sem limitador nenhum
    mix_wav = tmp_path / "mix.wav"
    sf.write(str(mix_wav), x, SR, subtype="PCM_24")
    final = tmp_path / "final.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=64x64:r=30:d=3", "-i", str(mix_wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-b:a", "256k", str(final)], check=True)
    antes = _tp(MIX.audio_do_video(final))
    assert antes > -1.0
    v_antes = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=size", "-of", "csv=p=0", str(final)],
                             capture_output=True, text=True).stdout
    rel = MIX.conferir_final(final, mix_wav, {"duracao": 3.0, "master": {"tp": -1.0}}, tmp_path / "w")
    assert rel["refeito"] is True and rel["antes_db"] == round(antes, 2)
    assert rel["true_peak_final_db"] <= -1.0 and _tp(MIX.audio_do_video(final)) <= -1.0
    v_depois = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=size", "-of", "csv=p=0", str(final)],
                              capture_output=True, text=True).stdout
    assert v_antes == v_depois                                                # vídeo copiado, só o áudio mudou
    assert MIX.conferir_final(final, mix_wav, {"duracao": 3.0, "master": {"tp": -1.0}}, tmp_path / "w") == {
        "true_peak_final_db": rel["true_peak_final_db"]}                     # filme dentro do teto: nada a fazer


# ------------------------------------------------------------------ voz sobreposta
def _edl_sobreposto(sobra=0.3):
    """V2 começa `sobra` s antes de V1 acabar: a montagem da voz somaria as duas."""
    return {"versao": "1", "projeto": "p", "duracao": 4.0, "formato": {"w": 1080, "h": 1920, "fps": 30},
            "fontes": {"A": {"chave": "a.wav", "audio": "a.wav", "offset": 0.0}},
            "voz": [{"id": "V1", "fonte": "A", "s0": 1.0, "s1": 2.5, "t0": 0.2, "t1": 1.7, "vel": 1.0, "texto": "um dois"},
                    {"id": "V2", "fonte": "A", "s0": 5.0, "s1": 6.0, "t0": round(1.7 - sobra, 4), "t1": round(2.7 - sobra, 4), "vel": 1.0,
                     "texto": "tres"}],
            "planos": [{"id": "P1", "fonte": "A", "s0": 1.0, "t0": 0.0, "t1": 1.7, "vel": 1.0},
                       {"id": "P2", "fonte": "A", "s0": 5.0 - (1.7 - sobra), "t0": 1.7, "t1": 4.0, "vel": 1.0}],
            "blocos": [{"id": "B1", "t0": 0.0, "t1": 4.0}], "motion": [], "fx": [], "sfx": [{"t": 2.0, "som": "risco", "g": -8}],
            "legendas": {"palavras": []}, "trilha": {"chave": None}, "qa": {"logos": [], "riscos": []}, "origem": {"avisos": []}}


def test_detecta_sobreposicao_e_ignora_emenda_colada():
    edl = _edl_sobreposto(0.3)
    assert VZ.sobreposicoes(edl["voz"]) == [{"antes": "V1", "depois": "V2", "s": 0.3}]
    colada = _edl_sobreposto(0.0)
    assert VZ.sobreposicoes(colada["voz"]) == []                              # t0 = t1 anterior: emenda colada, não soma
    assert VZ.sobreposicoes(_edl_sobreposto(0.003)["voz"]) == []              # arredondamento


def test_separar_empurra_a_sobreposta_sem_cortar_palavra_e_o_filme_acompanha():
    edl = _edl_sobreposto(0.3)
    antes = copy.deepcopy(edl)
    rel = C.separar_sobrepostas(edl)
    assert rel["sobrepostas"] == [{"antes": "V1", "depois": "V2", "s": 0.3}]
    assert VZ.sobreposicoes(edl["voz"]) == []
    v1, v2 = edl["voz"]
    assert (v1["s0"], v1["s1"], v2["s0"], v2["s1"]) == (1.0, 2.5, 5.0, 6.0)  # nenhuma palavra cortada
    assert abs(v2["t0"] - v1["t1"]) < 1e-6                                    # começa onde a anterior acaba (emenda colada)
    assert abs(edl["duracao"] - (antes["duracao"] + 0.3)) < 1e-3              # o filme anda junto
    assert edl["sfx"][0]["t"] > antes["sfx"][0]["t"]
    assert any("V2" in a and "dobro" in a for a in edl["origem"]["avisos"]) and any("V2" in a for a in edl["qa"]["riscos"])


def test_separar_sem_sobreposicao_nao_mexe_em_nada():
    edl = _edl_sobreposto(0.0)
    antes = copy.deepcopy(edl)
    assert C.separar_sobrepostas(edl) == {"sobrepostas": [], "avisos": []}
    assert edl == antes


def test_separar_mantem_a_marca_do_corte_pelo_som():
    edl = _edl_sobreposto(0.3)
    edl["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(edl["voz"])}
    assert C.ja_ajustado(edl)
    C.separar_sobrepostas(edl)
    assert C.ja_ajustado(edl)                                                 # a montagem não refaz o corte por causa disso


def test_aplicar_nunca_devolve_voz_sobreposta():
    edl = _edl_sobreposto(0.5)
    vz = sorted(copy.deepcopy(edl["voz"]), key=lambda v: v["t0"])
    for v in vz:
        v["_s0"], v["_s1"], v["_nota"], v["_mexeu"] = v["s0"], v["s1"], [], set()
    vz[0]["_s1"] = 2.7                                                        # o conserto estende o fim de V1 (deixa a frase terminar)
    vz[0]["_mexeu"].add("fim")
    novo, _, _ = C.aplicar(edl, vz)
    assert VZ.sobreposicoes(novo["voz"]) == []
    v1, v2 = sorted(novo["voz"], key=lambda v: v["t0"])
    assert v1["s1"] == 2.7 and v2["t0"] >= v1["t1"] - 1e-6                     # a cauda nova de V1 não toca por baixo de V2


def test_resolvedor_separa_a_pequena_e_recusa_a_grande():
    from motor.etapas.resolvedor import ErroResolucao, Resolvedor
    edl = _edl_sobreposto(0.3)
    Resolvedor._sem_voz_sobreposta(None, edl)
    assert VZ.sobreposicoes(edl["voz"]) == []
    with pytest.raises(ErroResolucao) as e:
        Resolvedor._sem_voz_sobreposta(None, _edl_sobreposto(0.9))
    assert "V2" in str(e.value.args[0] if e.value.args else e.value) or "V2" in " ".join(getattr(e.value, "problemas", []))


def test_conserto_do_pico_monta_de_novo_e_separa_voz_sobreposta():
    from motor.etapas import conserto_local as CL
    edl = _edl_sobreposto(0.3)
    copia = copy.deepcopy(edl)
    qa = {"checagens": [{"id": "true_peak", "ok": False, "bloqueia": True, "valor": 0.7, "detalhe": "0.70 dBTP (teto -1)"},
                        {"id": "lufs", "ok": True, "bloqueia": True}]}
    novo, feitos, restantes = CL.consertar(edl, qa)
    assert restantes == [] and any(f.startswith("pico real") for f in feitos)
    assert any("V2 separada de V1" in f for f in feitos)
    assert VZ.sobreposicoes(novo["voz"]) == [] and edl == copia               # a versão anterior não muda


def test_conserto_do_pico_sem_sobreposicao_so_pede_montagem_nova():
    from motor.etapas import conserto_local as CL
    edl = _edl_sobreposto(0.0)
    qa = {"checagens": [{"id": "true_peak", "ok": False, "bloqueia": True, "valor": 0.7, "detalhe": "0.70 dBTP (teto -1)"}]}
    novo, feitos, restantes = CL.consertar(edl, qa)
    assert feitos and restantes == [] and novo["voz"] == edl["voz"] and novo["duracao"] == edl["duracao"]
