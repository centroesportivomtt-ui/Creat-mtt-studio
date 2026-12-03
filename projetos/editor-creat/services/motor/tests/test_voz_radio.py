"""Voz de rádio (01/12): passa-altas 80 Hz, compressor 3:1, presença em 3 kHz, de-esser por limiar e nivelamento por peça,
depois da limpeza e antes do mix. EDITOR_VOZ_RADIO=0 volta à cadeia leve de 17/11."""
import numpy as np
import pytest

SR = 48000


def _db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12)


def _banda(x, lo, hi):
    from scipy.signal import butter, sosfiltfilt
    return sosfiltfilt(butter(4, [lo, hi], "bp", fs=SR, output="sos"), np.asarray(x, np.float64))


def _vogal(dur, f0=180.0, amp=0.1):
    """Vogal sintética: harmônicos de f0 até 3 kHz, sem energia em 5-8 kHz."""
    t = np.arange(int(dur * SR)) / SR
    x = sum((1 / k) * np.sin(2 * np.pi * f0 * k * t) for k in range(1, int(3000 / f0)))
    return (amp * x / np.abs(x).max()).astype(np.float32)


def _s(dur, amp, seed=3):
    """'s' sintético: ruído só em 5-8 kHz."""
    rng = np.random.default_rng(seed)
    x = _banda(rng.standard_normal(int(dur * SR)), 5200, 7800)
    return (amp * x / np.sqrt(np.mean(x ** 2))).astype(np.float32)


def test_desessar_nao_toca_na_vogal():
    from motor.etapas.montagem import voz
    x = _vogal(1.0)
    y, info = voz.desessar(x)
    assert info["ds_max_db"] == 0.0 and np.array_equal(y, x)                   # sem "s": a saída É a entrada


def test_desessar_desce_so_o_s_forte_e_no_maximo_6_db():
    from motor.etapas.montagem import voz
    v = _vogal(1.2)
    s = _s(0.25, 0.08)                                                          # "s" bem acima da vogal na banda 5-8 kHz
    x = v.copy()
    a = int(0.5 * SR)
    x[a:a + len(s)] += s
    y, info = voz.desessar(x)
    assert 1.0 < info["ds_max_db"] <= voz.DS_MAX_DB + 1e-6
    red = _db(_banda(x, 5200, 7800)[a + 2400:a + len(s) - 2400]) - _db(_banda(y, 5200, 7800)[a + 2400:a + len(s) - 2400])
    assert 1.0 < red <= voz.DS_MAX_DB + 0.3                                     # o "s" desceu, suave
    fora = slice(0, int(0.4 * SR))                                              # longe do "s": nada mudou
    assert np.allclose(y[fora], x[fora], atol=1e-5)
    grave = _db(_banda(x, 150, 2500)[a:a + len(s)]) - _db(_banda(y, 150, 2500)[a:a + len(s)])
    assert abs(grave) < 0.2                                                     # a vogal embaixo do "s" fica inteira


def test_desessar_nao_mexe_no_chiado_de_fundo():
    """Chiado fraco em 5-8 kHz (rua, ar-condicionado) passa a banda da voz nas pausas, mas fica abaixo do piso: o de-esser não
    age (se agisse, o fundo respiraria entre as palavras)."""
    from motor.etapas.montagem import voz
    v = np.concatenate([_vogal(0.6), np.zeros(int(0.5 * SR), np.float32), _vogal(0.6)])
    chiado = _s(len(v) / SR, 10 ** (-48 / 20), seed=9)
    y, info = voz.desessar(v + chiado)
    assert info["ds_max_db"] == 0.0 and np.array_equal(y, v + chiado)


def test_niveis_por_peca_iguala_com_teto_e_zona_morta():
    from motor.etapas.montagem import voz
    base = _vogal(1.0)
    ys = [base, base * 10 ** (-2 / 20), base * 10 ** (-6 / 20), base * 10 ** (0.5 / 20), base[: int(0.2 * SR)] * 0.1, base]
    c = voz.niveis_por_peca(ys)
    assert c[0] == 0.0 and c[5] == 0.0
    assert c[1] == pytest.approx(2.0, abs=0.05)                                 # 2 dB abaixo: sobe 2
    assert c[2] == pytest.approx(voz.NIVEL_MAX_DB)                              # 6 dB abaixo: sobe só o teto (3 dB)
    assert c[3] == 0.0                                                          # 0,5 dB: zona morta
    assert c[4] == 0.0                                                          # peça curta demais: não mede, não mexe
    assert voz.niveis_por_peca([base]) == [0.0]


def test_cadeia_radio_passa_altas_presenca_e_compressao(tmp_path):
    from motor.etapas.montagem import voz
    t = np.arange(SR * 2) / SR
    # tons fracos (abaixo do limiar do compressor): mede só o filtro
    x = (0.01 * (np.sin(2 * np.pi * 40 * t) + np.sin(2 * np.pi * 1000 * t) + np.sin(2 * np.pi * 3000 * t))).astype(np.float32)
    y, _ = voz.cadeia_radio(x, 1.0, tmp_path)
    assert len(y) == len(x)

    def amp(z, f):
        seg = z[SR // 2:]
        F = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        return F[np.argmin(np.abs(np.fft.rfftfreq(len(seg), 1 / SR) - f))]
    g40 = 20 * np.log10(amp(y, 40) / amp(x, 40))
    g1k = 20 * np.log10(amp(y, 1000) / amp(x, 1000))
    g3k = 20 * np.log10(amp(y, 3000) / amp(x, 3000))
    assert g40 < -9                                                             # 1 oitava abaixo de 80 Hz, 12 dB/oitava
    assert 1.2 < g3k - g1k < 2.2                                                # presença larga em 3 kHz (+1,8 dB)
    # nível alto: o compressor 3:1 segura (o tom 6 dB acima do limiar sai bem menos que 6 dB acima)
    alto = (10 ** ((voz.ALVO_LUFS + voz.RADIO_COMP_ACIMA_DB + 9) / 20) * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    ya, _ = voz.cadeia_radio(alto, 1.0, tmp_path)
    red = _db(alto[SR // 2:]) - _db(ya[SR // 2:])
    assert 2.5 < red < 8.0
    yv, _ = voz.cadeia_radio(x, 1.25, tmp_path)                                 # atempo continua na mesma chamada
    assert abs(len(yv) - len(x) / 1.25) < 0.01 * SR


def _edl_duas_pecas(tmp_path):
    import soundfile as sf
    v = _vogal(4.0)
    v[int(2.0 * SR):] *= 10 ** (-5 / 20)                                       # a segunda frase 5 dB mais baixa
    sf.write(tmp_path / "f.wav", v, SR)
    voz = [{"id": "V0", "fonte": "A", "s0": 0.3, "s1": 1.7, "t0": 0.2, "t1": 1.6, "vel": 1.0},
           {"id": "V1", "fonte": "A", "s0": 2.3, "s1": 3.7, "t0": 1.8, "t1": 3.2, "vel": 1.0}]
    return {"duracao": 3.5, "fontes": {"A": {"chave": str(tmp_path / "f.wav"), "audio": str(tmp_path / "f.wav")}}, "voz": voz}


class _Sem:
    disponivel = False


def test_montar_voz_radio_nivela_as_pecas_e_desliga_por_variavel(tmp_path, monkeypatch):
    from motor import config
    from motor.etapas.montagem import voz
    from motor.etapas.montagem.comum import Fontes
    monkeypatch.setattr(voz, "limpador", lambda cfg: _Sem())
    edl = _edl_duas_pecas(tmp_path)
    monkeypatch.delenv("EDITOR_VOZ_RADIO", raising=False)
    y, rel = voz.montar_voz(edl, Fontes(edl), tmp_path / "r", config.carregar())
    assert all("radio" in r for r in rel)
    assert abs(rel[0]["radio"]["nivel_peca_db"] - rel[1]["radio"]["nivel_peca_db"]) > 1.0
    d_radio = _db(y[int(0.4 * SR):int(1.4 * SR)]) - _db(y[int(2.0 * SR):int(3.0 * SR)])
    monkeypatch.setenv("EDITOR_VOZ_RADIO", "0")
    y0, rel0 = voz.montar_voz(edl, Fontes(edl), tmp_path / "l", config.carregar())
    assert not any("radio" in r for r in rel0)                                  # desligado: a cadeia de 17/11, sem nivelar
    d_leve = _db(y0[int(0.4 * SR):int(1.4 * SR)]) - _db(y0[int(2.0 * SR):int(3.0 * SR)])
    assert d_leve > 2.5 and abs(d_radio) < 1.5                                  # 5 dB de diferença viram menos de 1,5
    import pyloudnorm as pyln
    lf = pyln.Meter(SR).integrated_loudness(np.concatenate([y[int(0.2 * SR):int(1.6 * SR)], y[int(1.8 * SR):int(3.2 * SR)]]).astype(np.float64))
    assert lf == pytest.approx(voz.ALVO_LUFS, abs=1.0)                         # a voz volta ao alvo de -17 LUFS


def test_montar_voz_radio_respeita_ganho_pedido_no_edl(tmp_path, monkeypatch):
    """`ganho_db` do EDL é intenção de quem dirigiu: o nivelamento não desfaz."""
    import soundfile as sf

    from motor import config
    from motor.etapas.montagem import voz
    from motor.etapas.montagem.comum import Fontes
    monkeypatch.setattr(voz, "limpador", lambda cfg: _Sem())
    monkeypatch.delenv("EDITOR_VOZ_RADIO", raising=False)
    v = _vogal(4.0)
    sf.write(tmp_path / "f.wav", v, SR)
    edl = {"duracao": 3.5, "fontes": {"A": {"chave": str(tmp_path / "f.wav"), "audio": str(tmp_path / "f.wav")}},
           "voz": [{"id": "V0", "fonte": "A", "s0": 0.3, "s1": 1.7, "t0": 0.2, "t1": 1.6, "vel": 1.0},
                   {"id": "V1", "fonte": "A", "s0": 2.3, "s1": 3.7, "t0": 1.8, "t1": 3.2, "vel": 1.0, "ganho_db": -4}]}
    y, rel = voz.montar_voz(edl, Fontes(edl), tmp_path / "g", config.carregar())
    assert rel[1]["radio"]["nivel_peca_db"] == 0.0
    d = _db(y[int(0.4 * SR):int(1.4 * SR)]) - _db(y[int(2.0 * SR):int(3.0 * SR)])
    assert 2.0 < d < 5.5                                                        # a peça pedida 4 dB mais baixa continua mais baixa
