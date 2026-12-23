"""23/12 (noite): o som do filme novo. O fundo não salta de um corte para o outro, a música termina e fica abaixo da voz no fecho, a pausa não vira
buraco (e a da piada continua muda), cada frase sai no mesmo nível, a limpeza não apaga palavra, o chiado cede à fala e o efeito se ouve sem
estalar. Tudo sintético. Cada regra é medida no filme novo e no antigo (`hoje=False`), que tem de continuar como era."""
from __future__ import annotations

import copy

import numpy as np
import pytest
import soundfile as sf

from motor import config
from motor import sfx_gravados as SG
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import nivel_som as NIV
from motor.etapas.montagem import trilha as TR
from motor.etapas.montagem import voz as VZ
from motor.etapas.montagem.comum import Fontes

SR = 48000


def _db(x):
    return float(20 * np.log10(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12))


def _pega(x, a, b):
    x = x.mean(1) if x.ndim == 2 else x
    return x[int(a * SR):int(b * SR)]


def _fala(dur, amp=0.2, f0=160.0):
    """Fala corrida: harmônicos até 3 kHz com sílabas, sem nenhuma pausa que chegue ao fundo."""
    t = np.arange(int(dur * SR)) / SR
    x = sum((1 / k) * np.sin(2 * np.pi * f0 * k * t) for k in range(1, int(3000 / f0)))
    return (amp * x / np.abs(x).max() * (0.65 + 0.35 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def _ruido(n, db, seed=5, canais=0):
    x = np.random.default_rng(seed).standard_normal((n, canais) if canais else n)
    return (10 ** (db / 20) * x).astype(np.float32)


def _edl(dur, hoje=True, **k):
    return {"duracao": dur, "origem": {"avisos": [], **({"cena_hoje": True, "montagem_hoje": True} if hoje else {})}, "voz": [], "planos": [], "sfx": [], "fontes": {},
            "tom_sala": None, "trilha": {"ganho_db": -14, "ducking": {"db": 10, "desce": 0.25, "sobe": 0.32}}, "master": {"lufs": -14, "tp": -1.0}, **k}


def _mixar(edl, voz, mus, pasta, **k):
    N = len(voz)
    r = MIX.mixar(edl, voz, mus if mus is not None else np.zeros((N, 2), np.float32), np.zeros((N, 2), np.float32), Fontes(edl), pasta, codec=lambda z: z, **k)
    g = 10 ** (-r["ganho_total_db"] / 20)                                                                   # os stems saem com o ganho do master
    return r, {n: sf.read(a, dtype="float32")[0] * g for n, a in r["stems"].items()}, sf.read(r["mix"], dtype="float32")[0]


# ---------------------------------------------------------------- S3
@pytest.mark.parametrize("hoje", [True, False])
def test_peca_curta_nao_leva_a_propria_fala_como_fundo(tmp_path, hoje):
    """Duas gravações: uma longa com pausa, e uma despedida de 0,7 s sem pausa. A cama sob a despedida subia ao nível da fala."""
    N = 8 * SR
    longa, curta = _ruido(20 * SR, -58, 1), _ruido(8 * SR, -56, 2)                                          # os brutos: a sala
    curta[int(3.0 * SR):int(3.7 * SR)] += _fala(0.7)
    longa[SR:3 * SR] += _fala(2.0)
    longa[4 * SR:6 * SR] += _fala(2.0)
    for n, x in (("a", longa), ("b", curta)):
        sf.write(tmp_path / f"{n}.wav", x, SR)
    voz = np.zeros(N, np.float32)
    voz[SR // 2:SR // 2 + 5 * SR] = longa[SR:6 * SR]
    voz[int(5.6 * SR):int(6.3 * SR)] = curta[int(3.0 * SR):int(3.7 * SR)]
    e = _edl(8.0, hoje, voz=[{"id": "V0", "fonte": "A", "s0": 1.0, "s1": 6.0, "t0": 0.5, "t1": 5.5}, {"id": "V1", "fonte": "B", "s0": 3.0, "s1": 3.7, "t0": 5.6, "t1": 6.3}],
             fontes={k: {"chave": str(tmp_path / f"{n}.wav"), "audio": str(tmp_path / f"{n}.wav")} for k, n in (("A", "a"), ("B", "b"))})
    _, st, _ = _mixar(e, voz, None, tmp_path / "m")
    salto = _db(_pega(st["ambiente"], 5.8, 7.5)) - _db(_pega(st["ambiente"], 1.0, 5.0))
    assert abs(salto) < 6.0 if hoje else salto > 12.0, salto


def _dois_lugares(tmp_path, dur, sala_b, voz_b, hoje=True, pausa=False):
    """Peça A longa, com pausa, fundo a -60 dB no filme; peça B de `dur` s, única da gravação dela (sala a `sala_b` dB no bruto e `voz_b` dB depois da
    limpeza). Devolve (salto da cama no corte, relatório, avisos)."""
    b0 = 0.0 if not pausa else 0.5
    fala = _fala(dur)
    if pausa:
        fala[int(0.6 * SR):int((0.6 + b0) * SR)] = 0
    for n, x in (("a", _ruido(20 * SR, -46, 1)), ("b", _ruido(9 * SR, sala_b, 2))):
        if n == "b":
            x[3 * SR:3 * SR + len(fala)] += fala
        else:
            x[SR:3 * SR] += _fala(2.0)
            x[4 * SR:6 * SR] += _fala(2.0)
        sf.write(tmp_path / f"{n}.wav", x, SR)
    N = 10 * SR
    voz = np.zeros(N, np.float32)
    voz[SR // 2:SR // 2 + 5 * SR] = _ruido(5 * SR, -60, 3)
    voz[SR // 2:SR // 2 + 2 * SR] += _fala(2.0)
    voz[int(3.5 * SR):int(5.5 * SR)] += _fala(2.0)
    voz[int(5.6 * SR):int(5.6 * SR) + len(fala)] = fala + _ruido(len(fala), voz_b, 4)
    e = _edl(10.0, hoje, voz=[{"id": "V0", "fonte": "A", "s0": 1.0, "s1": 6.0, "t0": 0.5, "t1": 5.5}, {"id": "V1", "fonte": "B", "s0": 3.0, "s1": 3.0 + dur, "t0": 5.6, "t1": 5.6 + dur}],
             fontes={k: {"chave": str(tmp_path / f"{n}.wav"), "audio": str(tmp_path / f"{n}.wav")} for k, n in (("A", "a"), ("B", "b"))})
    r, st, _ = _mixar(e, voz, None, tmp_path / "m")
    return _db(_pega(st["ambiente"], 5.8, 5.5 + dur)) - _db(_pega(st["ambiente"], 1.0, 5.0)), r["cama"], e["origem"]["avisos"]


@pytest.mark.parametrize("dur", [1.7, 2.5])
def test_peca_media_sem_pausa_nao_serve_de_referencia_para_ela_mesma(tmp_path, dur):
    """De 1,5 a 3 s, dita sem pausa e única da gravação: a peça contava como referência dela, e a gravação em volta era medida antes da limpeza."""
    salto, _, avisos = _dois_lugares(tmp_path, dur, -38, -60)
    assert abs(salto) < 7.5 and not avisos, salto
    antigo, _, avisos = _dois_lugares(tmp_path, dur, -38, -60, hoje=False)
    assert antigo > 15 and not avisos                                                                        # o filme entregue monta igual


def test_peca_com_pausa_de_verdade_fica_com_o_fundo_do_lugar_dela_e_o_salto_vira_aviso(tmp_path):
    salto, cama, avisos = _dois_lugares(tmp_path, 2.5, -40, -40, pausa=True)                                 # salão cheio: o barulho é do lugar
    assert 17 < salto < 23 and "fundos_corrigidos_db" not in cama
    assert len(avisos) == 1 and "o fundo muda muito de um corte para o outro em 5,6 s" in avisos[0]


def test_o_fundo_da_gravacao_em_volta_e_medido_ja_limpo(tmp_path):
    """A gravação tem a sala a -38 dB; a limpeza tirou 20 dB: o fundo da peça é -58, não -38."""
    x, fala = _ruido(9 * SR, -38, 2), _fala(1.7)
    x[3 * SR:3 * SR + len(fala)] += fala
    sf.write(tmp_path / "b.wav", x, SR)
    fontes = Fontes({"fontes": {"B": {"chave": str(tmp_path / "b.wav"), "audio": str(tmp_path / "b.wav")}}})
    v = {"id": "V1", "fonte": "B", "s0": 3.0, "s1": 4.7, "t0": 0.0, "t1": 1.7}
    assert abs(NIV.fundo_no_bruto(fala, v, fontes) + 38) < 2.5 and abs(NIV.fundo_no_bruto(fala, v, fontes, None, 20.0) + 58) < 2.5
    assert 32 < NIV.queda_do_fundo(x, 0.02 * x) < 36 and 12.5 < NIV.queda_na_mistura(34.0, 0.8) < 14.0 and NIV.queda_na_mistura(34.0, 0.0) == 0


def test_filme_so_de_cortes_rapidos_nao_tem_salto_de_fundo(tmp_path, monkeypatch):
    """Varejo: nenhuma peça chega a 1,5 s nem tem pausa. Voz montada e limpa de verdade, da gravação ao stem de ambiente."""
    monkeypatch.setattr(VZ, "limpador", lambda cfg: _Apaga())
    monkeypatch.delenv("EDITOR_VOZ_RADIO", raising=False)
    for n, sala in (("a", -52), ("b", -50)):
        x = _ruido(16 * SR, sala, sum(map(ord, n)))
        for k in range(4):
            x[(2 + 3 * k) * SR:(2 + 3 * k) * SR + int(1.6 * SR)] += _fala(1.6, 0.25)
        sf.write(tmp_path / f"{n}.wav", x, SR)
    pecas, t = [], 0.3
    for k, (fo, s0, d) in enumerate((("A", 2.2, 0.9), ("A", 5.2, 1.2), ("B", 2.2, 0.8), ("B", 5.2, 1.1), ("A", 8.2, 1.2))):
        pecas.append({"id": f"V{k}", "fonte": fo, "s0": s0, "s1": s0 + d, "t0": round(t, 3), "t1": round(t + d, 3), "vel": 1.0, "limpeza": {"mistura": 0.8}})
        t += d
    piso = {}
    for hoje in (True, False):
        e = _edl(6.5, hoje, voz=copy.deepcopy(pecas), fontes={k: {"chave": str(tmp_path / f"{n}.wav"), "audio": str(tmp_path / f"{n}.wav")} for k, n in (("A", "a"), ("B", "b"))})
        voz, rel = VZ.montar_voz(e, Fontes(e), tmp_path / "t", config.carregar())
        assert all(r.get("limpeza_abaixa_db", 0) > 10 for r in rel) is hoje
        _, st, _ = _mixar(e, voz, None, tmp_path / "m", limpeza={r["id"]: r.get("limpeza_abaixa_db", 0.0) for r in rel})
        piso[hoje] = [_db(_pega(st["ambiente"], v["t0"] + 0.15, v["t1"] - 0.15)) for v in pecas]
    assert max(piso[True]) - min(piso[True]) < 7 and max(piso[True]) < -50, piso
    assert max(piso[False]) > -40


# ---------------------------------------------------------------- S4
def _trilha(tmp_path, hoje, dur_musica=30.0, morre=False):
    m = _ruido(int(dur_musica * SR), -16, 7, 2)
    if morre:
        m[-SR:] *= (np.linspace(1, 0, SR) ** 3)[:, None].astype(np.float32)
    sf.write(tmp_path / "m.wav", m, SR)
    e = _edl(12.0, hoje)
    e["trilha"].update(emendas=[[0.0, 0.0, 12.0, 0.0]], acorde_final=9.0)                                     # o resolvedor marca sempre, sem ouvir a música
    return TR.montar_trilha(e, tmp_path / "m.wav")[0]


def test_a_musica_sai_devagar_em_vez_de_ser_cortada(tmp_path):
    x = _trilha(tmp_path, True)
    cheio = _db(_pega(x, 5, 10))
    niveis = [_db(_pega(x, t, t + 0.1)) - cheio for t in (10.3, 11.0, 11.5, 11.9)]
    assert abs(niveis[0]) < 1.0 and niveis[0] > niveis[1] > niveis[2] > niveis[3] and niveis[3] < -20 and niveis[1] > -6
    antes = _trilha(tmp_path, False)
    assert abs(_db(_pega(antes, 11.9, 12.0)) - cheio) < 1.0                                                  # o filme entregue monta igual


def test_musica_que_termina_sozinha_no_fim_do_filme_nao_leva_fade_e_arquivo_cortado_leva(tmp_path):
    m = _ruido(12 * SR, -16, 7, 2)
    m[-SR:] *= (np.linspace(1, 0, SR) ** 3)[:, None].astype(np.float32)
    assert np.allclose(_trilha(tmp_path, True, 12.0, morre=True)[-SR // 2:], m[-SR // 2:], atol=1e-4)
    assert _db(_trilha(tmp_path, True, 12.0)[-SR // 20:]) < -45                                              # o arquivo acaba ali, mas em volume cheio


@pytest.mark.parametrize("falta", [0.05, 0.2, 0.28, 0.6])
def test_arquivo_cheio_que_acaba_pouco_antes_do_filme_tambem_sai_devagar(tmp_path, falta):
    """O vazio depois do arquivo era lido como «a música já vem morrendo», e ela cortava seco."""
    x, fim = _trilha(tmp_path, True, 12.0 - falta), 12.0 - falta
    cheio = _db(_pega(x, 5, 10))
    niveis = [_db(_pega(x, fim - q, fim - q + 0.05)) - cheio for q in (1.0, 0.5, 0.06)]
    assert -5 < niveis[0] < -1 and niveis[0] > niveis[1] > niveis[2] and niveis[2] < -24 and len(x) == 12 * SR
    m = _ruido(int(fim * SR), -16, 7, 2)
    m[-SR:] *= (np.linspace(1, 0, SR) ** 3)[:, None].astype(np.float32)
    if falta < 0.3:                                                                                         # a que já vem morrendo fica como foi gravada
        assert np.allclose(_trilha(tmp_path, True, fim, morre=True)[len(m) - SR // 2:len(m)], m[-SR // 2:], atol=1e-4)


# ---------------------------------------------------------------- S5 e S6
def _duas_frases(dur=14.0, pausa=0.45):
    voz = np.zeros(int(dur * SR), np.float32)
    voz[SR:4 * SR] = _fala(3.0, 0.33)                                                                         # a voz entra no mix a -17 LUFS
    a = int((4.0 + pausa) * SR)
    voz[a:a + 3 * SR] = _fala(3.0, 0.33)
    return voz, 4.0, 4.0 + pausa, 7.0 + pausa


def test_no_fecho_a_musica_sobe_devagar_e_fica_abaixo_da_fala(tmp_path):
    voz, _, _, fim = _duas_frases()
    mus = _ruido(len(voz), -14, 3, 2)
    e = _edl(14.0)
    e["trilha"]["ganho_db"] = -11                                                                           # música forte: a do varejo
    r, st, x = _mixar(e, voz, mus, tmp_path / "a")
    fala, fecho = NIV._lufs(x[int(1.0 * SR):int(fim * SR)]), NIV._lufs(x[int((fim + 1.3) * SR):int(13.5 * SR)])
    assert -3.5 < fecho - fala < -0.8, (fala, fecho)
    sobe = _db(_pega(st["trilha"], fim + 0.4, fim + 0.5)) - _db(_pega(st["trilha"], fim - 0.4, fim - 0.1))
    assert sobe < 5.0 and r["fecho"]["desce_db"] > 1.0
    antes = _edl(14.0, False)
    antes["trilha"]["ganho_db"] = -11
    _, _, y = _mixar(antes, voz, mus, tmp_path / "b")
    assert NIV._lufs(y[int((fim + 1.3) * SR):int(13.5 * SR)]) > NIV._lufs(y[int(1.0 * SR):int(fim * SR)])
    e["trilha"]["ganho_db"] = -24                                                                           # música já baixa: a regra nunca sobe
    r, _, _ = _mixar(e, voz, mus, tmp_path / "c")
    assert r["fecho"]["desce_db"] == 0.0


def test_a_pausa_entre_frases_nao_vira_buraco_e_a_da_piada_continua_muda(tmp_path):
    voz, a, b, _ = _duas_frases()
    mus = _ruido(len(voz), -14, 3, 2)
    nivel = {}
    for hoje in (True, False):
        e = _edl(14.0, hoje)
        e["trilha"]["ganho_db"] = -20
        r, st, x = _mixar(e, voz, mus, tmp_path / str(hoje))
        nivel[hoje] = _db(_pega(x, a + 0.1, b - 0.1)) - _db(_pega(x, 2.0, 3.8))
    assert nivel[False] < -20 and nivel[True] > -16 and r.get("pausas") is None
    g, feitas = NIV.piso_da_pausa(mus * 0.02, mus * 0, voz)
    assert len(feitas) == 1 and feitas[0][2] <= NIV.PAUSA_SOBE_MAX_DB and np.abs(np.diff(20 * np.log10(g))).max() * SR < 130      # rampa, nunca degrau
    assert np.allclose(g[:int((a - 0.05) * SR)], 1) and np.allclose(g[int((b + 0.05) * SR):], 1)                               # só na pausa: nada sob a fala
    assert NIV.piso_da_pausa(mus * 0.02, mus * 0, voz, [[a, b]]) == (None, [])
    e = _edl(14.0)
    e["trilha"].update(ganho_db=-20, cala=[[a, b]])
    calada = TR.calar(mus.copy(), e["trilha"]["cala"])
    _, st, _ = _mixar(e, voz, calada, tmp_path / "piada")
    assert np.abs(_pega(st["trilha"], a + 0.05, b - 0.05)).max() == 0


def test_pausa_que_o_som_direto_ja_preenche_nao_levanta_a_musica(tmp_path):
    """Risada ou resposta gravada na pausa: não é buraco, e a música subia até 8 dB por cima dela."""
    voz, a, b, _ = _duas_frases()
    mus = _ruido(len(voz), -14, 3, 2)
    sf.write(tmp_path / "d.wav", _ruido(6 * SR, -20, 4), SR)
    nivel = {}
    for direto in (None, 23.0):                                                                              # 23 dB: o som do plano entra como foi gravado
        e = _edl(14.0, fontes={"A": {"chave": str(tmp_path / "d.wav"), "audio": str(tmp_path / "d.wav")}},
                 planos=[{"id": "P1", "fonte": "A", "t0": a, "t1": b, "s0": 1.0, "s1": 1.0 + b - a, "som_direto_db": direto}])
        e["trilha"]["ganho_db"] = -20
        r, st, _ = _mixar(e, voz, mus, tmp_path / "m")
        nivel[direto] = _db(_pega(st["trilha"], a + 0.1, b - 0.1))
        assert bool(r["pausas"]) is (direto is None)
    assert nivel[23.0] < nivel[None] - 5


def test_quase_silencio_que_sobra_vira_aviso(tmp_path):
    voz, a, b, _ = _duas_frases(pausa=1.2)
    mus = _ruido(len(voz), -14, 3, 2)
    mus[int(a * SR):int(b * SR)] = 0                                                                         # a própria gravação para ali
    e = _edl(14.0)
    r, _, _ = _mixar(e, voz, mus, tmp_path / "a")
    assert len(r["buracos"]) == 1 and any("quase silêncio" in x for x in e["origem"]["avisos"])
    MIX.mixar(e, voz, mus, np.zeros((len(voz), 2), np.float32), Fontes(e), tmp_path / "b", codec=lambda z: z)
    assert len(e["origem"]["avisos"]) == 1


# ---------------------------------------------------------------- S7 e S8
class _Apaga:
    """Limpeza que tira o ruído e engole tudo o que é mais baixo que `lim`: a palavra dita baixo some, como a IA fez."""
    disponivel = True

    def enhance(self, x):
        from scipy.ndimage import uniform_filter1d
        e = np.sqrt(uniform_filter1d(x.astype(np.float64) ** 2, int(0.05 * SR)))
        return np.where(e > 0.02, x, 0.02 * x).astype(np.float32)


class _Sem:
    disponivel = False


def _voz(tmp_path, monkeypatch, x, hoje, palavras=(), limpador=_Sem):
    sf.write(tmp_path / "f.wav", x, SR)
    dur = len(x) / SR
    e = _edl(dur, hoje, voz=[{"id": "V0", "fonte": "A", "s0": 0.1, "s1": dur - 0.1, "t0": 0.1, "t1": dur - 0.1, "vel": 1.0, "limpeza": {"mistura": 1.0}}],
             fontes={"A": {"chave": str(tmp_path / "f.wav"), "audio": str(tmp_path / "f.wav")}}, legendas={"palavras": [[a, b, w, 0, 0] for a, b, w in palavras]})
    monkeypatch.setattr(VZ, "limpador", lambda cfg: limpador())
    monkeypatch.delenv("EDITOR_VOZ_RADIO", raising=False)
    return VZ.montar_voz(e, Fontes(e), tmp_path / "t", config.carregar())


def test_cada_frase_da_mesma_peca_sai_no_mesmo_nivel(tmp_path, monkeypatch):
    baixa, alta = _fala(2.4, 0.08), _fala(2.4, 0.16)                                                          # 6 dB entre a conversa e o grito
    x = np.concatenate([np.zeros(SR // 2, np.float32), baixa, np.zeros(int(0.4 * SR), np.float32), alta, np.zeros(SR // 2, np.float32)])
    sf.write(tmp_path / "f.wav", x, SR)
    dif = {}
    for hoje in (True, False):
        fim = len(x) / SR
        e = _edl(fim + 3.0, hoje, voz=[{"id": "V0", "fonte": "A", "s0": 0.3, "s1": fim - 0.3, "t0": 0.3, "t1": fim - 0.3, "vel": 1.0},
                                       {"id": "V1", "fonte": "A", "s0": 0.6, "s1": 2.6, "t0": fim + 0.5, "t1": fim + 2.5, "vel": 1.0, "ganho_db": 0}],
                 fontes={"A": {"chave": str(tmp_path / "f.wav"), "audio": str(tmp_path / "f.wav")}})
        monkeypatch.setattr(VZ, "limpador", lambda cfg: _Sem())
        y, rel = VZ.montar_voz(e, Fontes(e), tmp_path / "t", config.carregar())
        dif[hoje] = _db(_pega(y, 3.6, 5.4)) - _db(_pega(y, 0.8, 2.6))
    assert "frases_db" not in rel[0] and dif[False] > 3.0                                                    # um ganho só para a peça: o salto fica
    assert dif[True] < dif[False] - 2.0 and dif[True] < 2.5


def test_depoimento_numa_peca_so_tambem_e_nivelado(tmp_path, monkeypatch):
    x = np.concatenate([_fala(2.4, 0.08), np.zeros(int(0.4 * SR), np.float32), _fala(2.4, 0.2)])
    dif = {}
    for hoje in (True, False):
        y, _ = _voz(tmp_path, monkeypatch, x, hoje)
        dif[hoje] = _db(_pega(y, 3.2, 4.8)) - _db(_pega(y, 0.4, 2.0))
    assert dif[True] < dif[False] - 2.0


def test_o_ganho_da_frase_so_muda_na_pausa_ou_no_vale():
    x = np.concatenate([_fala(1.5, 0.08), np.zeros(int(0.3 * SR), np.float32), _fala(1.5, 0.2)])
    ref = VZ.nivel_ativo_db(_fala(2.0, 0.12))
    g, frases = NIV.curva_das_frases(x, ref)
    assert frases[0] > 0.8 and frases[-1] < -1.5 and max(frases) <= NIV.SOBE_FRASE_DB and min(frases) >= -NIV.DESCE_FRASE_DB
    mexe = np.flatnonzero(np.abs(np.diff(g)) > 1e-9) / SR
    assert 1.45 < mexe.min() and mexe.max() < 1.85
    assert NIV.curva_das_frases(_fala(0.9, 0.1), ref)[0] is None                                             # uma frase só: vale o ganho da peça


def test_a_limpeza_nao_apaga_palavra_dita(tmp_path, monkeypatch):
    n = int(4.0 * SR)
    x = _ruido(n, -58, 9)
    x[int(0.5 * SR):int(1.5 * SR)] += _fala(1.0, 0.3)
    x[int(1.7 * SR):int(2.1 * SR)] += _fala(0.4, 0.03)                                                        # a palavra dita baixo
    x[int(2.3 * SR):int(2.3 * SR) + int(1.2 * SR)] += _fala(1.2, 0.3)
    ps = [(0.5, 1.5, "compre"), (1.7, 2.1, "aqui"), (2.3, 3.5, "hoje")]
    r = {}
    for hoje in (True, False):
        y, rel = _voz(tmp_path, monkeypatch, x, hoje, ps, _Apaga)
        r[hoje] = _db(_pega(y, 1.75, 2.05)) - _db(_pega(y, 2.5, 3.3))
        assert rel[0].get("palavras_devolvidas") == (["aqui"] if hoje else None)
    assert r[False] < -40 and r[True] > -26
    y, rel = _voz(tmp_path, monkeypatch, x, True, [(0.5, 1.5, "compre"), (2.3, 3.5, "hoje")], _Apaga)         # barulho fora de palavra continua limpo
    assert "palavras_devolvidas" not in rel[0] and _db(_pega(y, 1.75, 2.05)) - _db(_pega(y, 2.5, 3.3)) < -40


# ---------------------------------------------------------------- S10, S11 e S12
def _golpes(n=5, dur=2.0):
    """Faca na tábua: estalo de 3 ms com um corpo de 60 ms, e silêncio entre um golpe e outro."""
    x = np.zeros(int(dur * SR), np.float64)
    rng = np.random.default_rng(4)
    for k in range(n):
        i = int((0.1 + k * 0.38) * SR)
        m = int(0.08 * SR)
        x[i:i + m] += rng.standard_normal(m) * (np.exp(-np.arange(m) / (0.002 * SR)) + 0.06 * np.exp(-np.arange(m) / (0.02 * SR)))
    return np.stack([x, x], 1).astype(np.float32) * 0.2


def test_golpe_seco_nao_vira_estalo_e_chiado_continuo_mantem_o_nivel():
    x = _golpes()
    antes, agora = TR.no_agudo(x, -29.0), TR.no_agudo(x, -29.0, True)
    assert np.abs(antes).max() > 0.39 and np.abs(agora).max() <= 0.21
    assert NIV.ouvido_db(agora) > NIV.ouvido_db(antes) - 3.0                                                  # o estalo some, o golpe não
    r = _ruido(2 * SR, -40, 6, 2)
    assert abs(NIV.ouvido_db(TR.no_agudo(r, -29.0, True)) - NIV.ouvido_db(TR.no_agudo(r, -29.0))) < 1.5


def test_o_chiado_cede_so_onde_a_voz_esta_fraca(tmp_path):
    N = 8 * SR
    voz = np.zeros(N, np.float32)
    voz[SR:3 * SR] = _fala(2.0, 0.5)
    voz[5 * SR:7 * SR] = _fala(2.0, 0.06)
    rng_ap = _ruido(N, -34, 8, 2)
    st = {}
    for hoje in (True, False):
        _, s, _ = _mixar(_edl(8.0, hoje), voz, None, tmp_path / str(hoje), apoio=rng_ap.copy())
        st[hoje] = [_db(_pega(s["sfx"], a, b)) - _db(_pega(rng_ap, a, b)) for a, b in ((3.7, 4.3), (5.5, 6.5))]
    assert abs(st[True][0]) < 0.3 and -6.1 < st[True][1] < -3.0
    assert max(map(abs, st[False])) < 0.3


def _som_no_filme(monkeypatch, x, item, hoje, dur=3.0):
    monkeypatch.setattr(SG, "ler", lambda real, cfg=None: (x.copy(), 0.0) if real else None)
    e = _edl(dur, hoje, sfx=item if isinstance(item, list) else [item], formato={"fps": 30})
    ap = np.zeros((int(dur * SR), 2), np.float32)
    return TR.montar_sfx(e, None, None, ap)[0] + ap


def test_efeito_que_ninguem_ouvia_sobe_e_o_pedido_mais_baixo_continua_mais_baixo(monkeypatch):
    raspao = np.zeros((int(0.13 * SR), 2), np.float32)
    raspao[100:103] = 0.35
    raspao += _ruido(len(raspao), -46, 2, 2)
    real = {"id": 1, "familia": "whoosh_curto", "papel": "troca_rapida"}
    vira = {"t": 1.0, "som": "whip", "g": -5, "real": real, "transicao": {"tipo": "whoosh", "fx": "whip", "de": "whip"}}
    antes, agora = (_som_no_filme(monkeypatch, raspao, vira, h) for h in (False, True))
    assert NIV.ouvido_db(antes) < -42 and NIV.ouvido_db(agora) > NIV.ouvido_db(antes) + 7 and np.abs(agora).max() <= 10 ** (-9.9 / 20)
    sopro = _ruido(SR // 2, -28, 3, 2)
    texto = _som_no_filme(monkeypatch, sopro, {"t": 1.0, "som": "abre", "g": -12, "real": {**real, "papel": "texto"}}, True)
    mudo = _som_no_filme(monkeypatch, sopro, {"t": 1.0, "som": "abre", "g": -40, "real": {**real, "papel": "texto"}}, True)
    assert -33 < NIV.ouvido_db(texto) < -28 and NIV.ouvido_db(mudo) < NIV.ouvido_db(texto) - 15
    forte = _ruido(SR // 2, -12, 3, 2)
    assert np.allclose(*(_som_no_filme(monkeypatch, forte, vira, h) for h in (False, True)), atol=1e-6)        # o que já se ouve não muda


def test_a_mesma_gravacao_nao_soa_identica_duas_vezes(monkeypatch):
    x = _ruido(3 * SR, -30, 11, 2)
    itens = [{"t": t, "som": "ar_sala", "g": -15, "dur": 1.0, "real": {"id": 7, "familia": "foley", "papel": "foley", "agudo": -29.0}} for t in (0.5, 3.0)]
    for hoje in (True, False):
        y = _som_no_filme(monkeypatch, x, copy.deepcopy(itens), hoje, 5.0).mean(1)
        a, b = (y[int((t + 1 / 30) * SR) + 4800:][:SR // 2] for t in (0.5, 3.0))
        igual = max(abs(np.corrcoef(a[100:-100], b[100 + d:len(b) - 100 + d])[0, 1]) for d in range(-3, 4))
        assert igual < 0.2 if hoje else igual > 0.98
    brinde = np.zeros((3 * SR, 2), np.float32)
    brinde[2000:9000] = _ruido(7000, -20, 12, 2)
    assert NIV.ouvido_db(TR.outra_vez(brinde, 1, 1.0)[:SR]) > NIV.ouvido_db(brinde) - 1.5                      # o segundo brinde também tem o tim-tim


@pytest.mark.parametrize("pt, conceito", [("tigela de sal grosso, com alho ao fundo", None), ("mão jogando sal na carne crua", "sal"), ("mão girando o moedor de sal", "sal"),
                                          ("faca picando ervas na tábua", "faca"), ("frango assado inteiro na tábua", None), ("barbeiro cortando cabelo com tesoura", "tesoura"),
                                          ("editor cortando o áudio no computador", "teclado"), ("pernas de salto alto dançando no confete", None)])
def test_o_som_do_apoio_so_entra_com_o_gesto_na_imagem(monkeypatch, pt, conceito):
    from motor.apoio_externo import prateleira
    monkeypatch.setattr(prateleira, "item", lambda i: {"x1": {"pt": pt}}.get(i))
    e = {"projeto": "p", "origem": {"montagem_hoje": True}, "fontes": {"A1": {"licenca": {"id": "x1"}}}, "sfx": [],
         "planos": [{"id": "P1", "origem": "apoio", "fonte": "A1", "t0": 1.0, "t1": 2.6, "etiqueta": {"pt": "", "en": ""}}]}
    SG.vestir_apoios(e)
    tocou = [SG.por_id()[c["real"]["id"]] for c in e["sfx"]]
    assert [x["c"] for x in tocou] == ([conceito] if conceito else [])
    if conceito == "sal" and "moedor" not in pt:
        assert "grinder" not in tocou[0]["n"].lower()                                                         # mão jogando sal não gira moedor


def test_a_virada_nova_nunca_e_um_raspao():
    curtas = {int(e["id"]) for e in SG.lista()["whoosh_curto"] if e["b"] - e["a"] < SG.VIRADA_MIN_S}
    assert curtas
    itens = [{"t": float(k), "som": "whip", "g": -5, "transicao": {"tipo": "whoosh", "fx": "whip", "de": "whip"}} for k in range(20)]
    novo, velho = copy.deepcopy(itens), copy.deepcopy(itens)
    for sem in map(str, range(6)):
        SG.vestir(novo, [], semente=sem, sobre="comida")
        assert not curtas & {c["real"]["id"] for c in novo}
    assert any(curtas & {c["real"]["id"] for c in (SG.vestir(velho, [], semente=str(s)), velho)[1]} for s in range(6))
