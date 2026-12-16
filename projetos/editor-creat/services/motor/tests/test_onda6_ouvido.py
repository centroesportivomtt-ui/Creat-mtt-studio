"""Onda 6 (16/12), frente OUVIDO E RITMO: (a) o detector de voz Silero no lugar do corte só por volume, (b) o Parakeet como
segunda opinião da transcrição e (c) as batidas do beat_this gravadas na entrada do acervo e lidas pela montagem.

Cada teste falha no código de antes (funções, módulos e campos não existiam; a música alta contava como fala; a frase inventada
pelo Whisper sob a música ia para a legenda; a trilha entrava com o detector de autocorrelação) e passa no novo. Sem rede e sem
modelo grande: o Silero (já vem no faster-whisper, 2 MB) roda de verdade num teste; o Parakeet e o beat_this são trocados por
testemunhas falsas, e o teste que precisa do modelo de verdade é pulado quando ele não está no disco.
"""
import json
import os
import pathlib
import stat

import numpy as np
import pytest

SR = 16000


# ================================================================== (a) detector de voz
def _fala_e_musica(dur=5.0):
    """Fala sintética (ruído na banda da voz, modulado em sílabas) de 0,5 a 2,0 s; silêncio; música alta de 2,2 s em diante."""
    rng = np.random.default_rng(3)
    t = np.arange(int(dur * SR)) / SR
    x = np.zeros_like(t)
    fala = (t >= 0.5) & (t < 2.0)
    silabas = 0.5 * (1 + np.sin(2 * np.pi * 4 * t))
    from scipy.signal import butter, sosfilt
    voz = sosfilt(butter(2, [300, 3000], "bp", fs=SR, output="sos"), rng.normal(0, 1, len(t)))
    x[fala] = (0.3 * voz * silabas)[fala]
    mus = (t >= 2.2)
    acorde = sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330, 440)) / 4
    x[mus] = (0.5 * acorde + 0.05 * rng.normal(0, 1, len(t)))[mus]
    return x.astype(np.float32)


def test_musica_alta_depois_da_fala_nao_e_mais_fala(monkeypatch):
    """O corte em 2,15 s (fala acabou em 2,0; música entra em 2,2): pelo volume a música "retoma" a fala e o corte reprova;
    com a voz do Silero (trecho 0,4-2,1 s) a música deixa de ser fala e o corte passa."""
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: [(0.4, 2.1)], raising=False)
    x = _fala_e_musica()
    so_volume = AF.envelope(x, SR, vad=False) if "vad" in AF.envelope.__code__.co_varnames else AF.envelope(x, SR)
    assert AF.corte_final_ok(so_volume, 2.15)[0] is False              # o de antes: a música conta como fala
    env = AF.envelope(x, SR, vad=True)      # 16/12 (fechamento): o Silero entra quando pedido (contrato do EDL)
    ok, motivo = AF.corte_final_ok(env, 2.15)
    assert ok, motivo
    assert env["vad"]["usado"] is True and env["vad"]["som_fora_da_voz_s"] > 2.5
    assert np.array_equal(env["db_volume"], so_volume["db"])           # o envelope cru continua guardado
    # a fala de verdade continua fala: cortar em 1,5 s (no meio dela) reprova
    assert AF.corte_final_ok(env, 1.5)[0] is False


def test_quem_corta_e_quem_confere_ouvem_igual(monkeypatch):
    """audio_vales.envelope (quem corta, resolvedor) e audio_fala.envelope (a conferência, fala_cortada) passam pelo mesmo Silero."""
    from motor import audio_fala as AF
    from motor.etapas import audio_vales as AV
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: [(0.4, 2.1)], raising=False)
    x = _fala_e_musica()
    a, b = AV.envelope(x, SR, vad=True), AF.envelope(x, SR, vad=True)
    assert np.array_equal(a["db"], b["db"]) and a["vad"]["usado"] is True


@pytest.mark.parametrize("trechos,motivo", [(None, "indisponível"), ([], "não ouviu fala")])
def test_sem_detector_ou_silero_mudo_fica_o_volume(monkeypatch, trechos, motivo):
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: trechos)
    x = _fala_e_musica()
    env = AF.envelope(x, SR, vad=True)
    assert env["vad"]["usado"] is False and motivo in env["vad"]["motivo"]
    assert np.array_equal(env["db"], AF.envelope(x, SR, vad=False)["db"])


def test_silero_que_cobre_quase_nada_do_som_nao_apaga_fala(monkeypatch):
    """Voz sintética, gritada ou distante: o Silero ouve 0,3 s num arquivo de som alto. Mais provável erro dele que música:
    fica o volume (não se apaga fala na dúvida)."""
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: [(0.6, 0.9)])
    x = _fala_e_musica()
    env = AF.envelope(x, SR, vad=True)
    assert env["vad"]["usado"] is False and "cobre só" in env["vad"]["motivo"]
    assert np.array_equal(env["db"], AF.envelope(x, SR, vad=False)["db"])


def test_som_curto_fora_da_voz_continua_fala(monkeypatch):
    """Borda do Silero: um pedaço alto de menos de VAD_SOM_MIN_S fora da voz (sílaba que ele perdeu) não é apagado."""
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: [(0.4, 1.7)])     # perdeu os últimos 0,3 s da fala
    x = _fala_e_musica()
    env = AF.envelope(x, SR, vad=True)
    assert env["vad"]["usado"] is True
    i, j = int(1.72 / AF.PASSO), int(1.98 / AF.PASSO)
    assert np.array_equal(env["db"][i:j], env["db_volume"][i:j])          # a cauda da fala ficou
    k = int(3.0 / AF.PASSO)
    assert env["db"][k] < env["limiar"] < env["db_volume"][k]               # a música (longa) saiu


def test_desligado_por_variavel_nao_chama_o_detector(monkeypatch):
    from motor import audio_fala as AF
    chamou = []
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: chamou.append(1) or [(0.0, 1.0)])
    monkeypatch.setenv("EDITOR_VAD_FALA", "0")
    env = AF.envelope(_fala_e_musica(), SR, vad=True)
    assert not chamou and "vad" not in env


def test_voz_separada_e_o_que_o_silero_ouve(monkeypatch):
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    ouviu = {}

    def falso(x, sr, **k):
        ouviu["n"], ouviu["sr"] = len(x), sr
        return [(0.4, 2.1)]
    monkeypatch.setattr(AF, "trechos_de_voz", falso)
    x = _fala_e_musica()
    voz = np.zeros(48000 * 3, np.float32)
    env = AF.envelope(x, SR, vad=True, voz=voz, sr_voz=48000)
    assert ouviu == {"n": len(voz), "sr": 48000} and env["vad"]["sobre"] == "voz separada"


def test_mascara_dos_trechos_na_grade_de_10ms():
    from motor import audio_fala as AF
    m = AF.mascara_de_trechos([(0.1, 0.2), (0.5, 0.505)], 100)
    assert m[10:20].all() and not m[20] and not m[9] and m[50] and m.sum() == 11


def test_silero_de_verdade_nao_ouve_voz_em_musica():
    """O Silero que vem no faster-whisper (parâmetros do garimpo) roda aqui: música sintética com bumbo, acorde e chimbal não
    tem voz (garimpo: nenhum falso positivo em música sozinha)."""
    pytest.importorskip("faster_whisper")
    from motor import audio_fala as AF
    t = np.arange(SR * 12) / SR
    x = 0.15 * sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330))
    for b in np.arange(0, 12, 0.5):
        i, n = int(b * SR), int(0.12 * SR)
        x[i:i + n] += 0.6 * np.sin(2 * np.pi * 60 * np.arange(n) / SR) * np.exp(-np.arange(n) / (0.03 * SR))
    tr = AF.trechos_de_voz(x.astype(np.float32), SR)
    assert tr == []
    assert (AF.VAD_LIMIAR, AF.VAD_SILENCIO_MS, AF.VAD_FOLGA_MS) == (0.5, 300, 100)


# ================================================================== (b) segunda opinião (Parakeet)
def _seg(palavras):
    return {"s": palavras[0][0], "e": palavras[-1][1], "texto": " ".join(p[2] for p in palavras), "falante": None, "conf": 0.8,
            "palavras": [list(p) for p in palavras]}


def _tr(*segs):
    return {"provedor": "faster-whisper", "modelo": "small", "idioma": "pt", "vad": False, "segmentos": list(segs)}


def _pal(t0, txt, passo=0.4):
    return [[round(t0 + k * passo, 2), round(t0 + k * passo + 0.3, 2), w, 0.9] for k, w in enumerate(txt.split())]


def test_portugues_ou_ingles():
    from motor.provedores import segunda_opiniao as SO
    assert SO.parece_portugues("a gente tem a melhor oferta do mês aqui") is True
    assert SO.parece_portugues("Oography class is the best of the year") is False
    assert SO.parece_portugues("Super Kal 2026") is None


def test_frase_inventada_sob_a_musica_sai_e_a_fala_limpa_fica():
    """Super Kal: o Whisper "ouviu" inglês por baixo da música; o Parakeet não ouviu nada. Na janela de fala limpa os dois
    concordam e nada sai."""
    from motor.provedores import segunda_opiniao as SO
    limpa = _pal(1.0, "olha só a oferta de hoje no super kal")
    inventada = _pal(26.0, "Oography class is the best")
    tr = _tr(_seg(limpa), _seg(inventada))
    jan = [{"start": 0.0, "end": 24.0, "texto": "olha só a oferta de hoje no super cal", "palavras": _pal(1.02, "olha só a oferta de hoje no super cal")},
           {"start": 24.0, "end": 40.0, "texto": "", "palavras": []}]
    rel = SO.comparar(tr, jan, musica=[False, True])
    assert [j["marcada"] for j in rel["janelas"]] == [False, True]
    assert "música por baixo" in rel["janelas"][1]["motivos"] and "o Whisper saiu em inglês" in rel["janelas"][1]["motivos"]
    nova, tiradas = SO.aplicar(tr, rel["retirar"])
    assert [w[2] for w in tiradas] == "Oography class is the best".split()
    assert len(nova["segmentos"]) == 1 and nova["segmentos"][0]["texto"] == " ".join(p[2] for p in limpa)


def test_discordancia_forte_tira_so_o_que_o_whisper_ouviu_sozinho():
    from motor.provedores import segunda_opiniao as SO
    w = _pal(2.0, "promoção de carne hoje também tem cerveja gelada pra você")
    p = _pal(2.0, "promoção de cama tô bem assim cerveja")
    tr = _tr(_seg(w))
    rel = SO.comparar(tr, [{"start": 0.0, "end": 22.0, "texto": " ".join(x[2] for x in p), "palavras": p}], musica=None)
    j = rel["janelas"][0]
    assert j["marcada"] and j["concordancia"] < SO.CONCORDA_MIN
    nova, tiradas = SO.aplicar(tr, rel["retirar"])
    fica = [x[2] for x in nova["segmentos"][0]["palavras"]]
    assert fica[:2] == ["promoção", "de"] and "cerveja" in fica and "gelada" not in fica
    assert nova["segmentos"][0]["texto"] == " ".join(fica)


def test_parakeet_em_ingles_nao_vale_como_opiniao():
    """Risco 4 do garimpo: o Parakeet não trava no português. Se ele saiu em inglês, a fala do Whisper em português fica."""
    from motor.provedores import segunda_opiniao as SO
    w = _pal(2.0, "a gente vai abrir a loja amanhã cedo")
    p = _pal(2.0, "the gentle via of the lodge and the shadow")
    rel = SO.comparar(_tr(_seg(w)), [{"start": 0.0, "end": 22.0, "texto": " ".join(x[2] for x in p), "palavras": p}], musica=[True])
    assert rel["retirar"] == [] and rel["janelas"][0]["pt_parakeet"] is False


def test_palavra_parecida_perto_confirma():
    from motor.provedores import segunda_opiniao as SO
    ok = SO.confirmadas(_pal(0.0, "kal oferta"), [[0.05, 0.3, "Cal", 0.9], [0.9, 1.1, "ofertas", 0.8]])
    assert ok == [False, True]          # "kal" x "cal" fica abaixo da semelhança; "oferta" x "ofertas" perto confirma


def test_tokens_do_parakeet_viram_palavras_com_confianca():
    from motor.provedores import segunda_opiniao as SO
    ws = SO.palavras_de_tokens([" ol", "ha", " só", "."], [0.0, 0.16, 0.48, 0.8], [0.16, 0.4, 0.72, 0.88],
                               [-0.1, -0.1, -0.5, -0.05], base=10.0, fim_janela=12.0)
    assert [w[2] for w in ws] == ["olha", "só."]
    assert ws[0][:2] == [10.0, 10.4] and ws[0][3] == pytest.approx(np.exp(-0.1), abs=0.01)


class _Testemunha:
    modelo = "falso"

    def __init__(self, janelas):
        self._j = janelas

    def janelas(self, audio, sr, progresso=None):
        return self._j


def _wav(tmp_path, dur=40.0):
    import soundfile as sf
    p = tmp_path / "a.wav"
    sf.write(str(p), np.zeros(int(dur * SR), np.float32), SR)
    return p


def test_provedor_whisper_com_testemunha_tira_a_frase_e_respeita_o_schema(tmp_path, monkeypatch):
    from motor import config
    from motor.provedores import provedor
    from motor.provedores import segunda_opiniao as SO
    from motor.provedores.transcricao_fw import FasterWhisper
    limpa, inventada = _pal(1.0, "olha só a oferta de hoje"), _pal(26.0, "Oography class is the best")
    monkeypatch.setattr(FasterWhisper, "transcrever", lambda self, wav, **k: _tr(_seg(limpa), _seg(inventada)))
    monkeypatch.setattr(SO, "_testemunha", lambda cfg: _Testemunha(
        [{"start": 0.0, "end": 24.0, "texto": "olha só a oferta de hoje", "palavras": _pal(1.0, "olha só a oferta de hoje")},
         {"start": 24.0, "end": 40.0, "texto": "", "palavras": []}]))
    monkeypatch.setattr(SO, "musica_nas_janelas", lambda audio, sr, jan: [False, True])
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "faster-whisper+parakeet")
    tr_prov = provedor("transcricao", config.carregar())
    assert isinstance(tr_prov, SO.WhisperComSegundaOpiniao) and tr_prov.nome == "faster-whisper"   # assinatura do cache igual
    wav = _wav(tmp_path)
    r = tr_prov.transcrever(wav, idioma="pt", palavras=True, dicas=[])
    assert [s["texto"] for s in r["segmentos"]] == ["olha só a oferta de hoje"]
    assert set(r) <= {"provedor", "modelo", "idioma", "vad", "alinhamento", "segmentos"}            # schema estrito da análise
    assert tr_prov.ultimo_relatorio["retiradas"] == "Oography class is the best".split()
    assert tr_prov.ultimo_relatorio["custo_usd"] == 0.0
    # a conferência (lote) e a conversa (sem palavras) não pagam a testemunha
    assert len(tr_prov.transcrever(wav, palavras=True, lote=True)["segmentos"]) == 2
    # sem Parakeet nenhum: o Whisper de sempre
    monkeypatch.setattr(SO, "_testemunha", lambda cfg: None)
    assert len(tr_prov.transcrever(wav, palavras=True)["segmentos"]) == 2
    assert tr_prov.ultimo_relatorio["usada"] is False


def test_testemunha_que_quebra_nao_derruba_a_transcricao(tmp_path, monkeypatch):
    from motor.provedores import segunda_opiniao as SO

    class Quebra:
        def janelas(self, *a, **k):
            raise RuntimeError("onnx explodiu")
    tr = _tr(_seg(_pal(1.0, "olha a oferta")))
    nova, rel = SO.revisar_com_testemunha(tr, _wav(tmp_path, 5.0), None, testemunha=Quebra())
    assert nova is tr and rel["usada"] is False and "onnx explodiu" in rel["motivo"]


def test_parakeet_onnx_sem_modelo_diz_por_que(tmp_path, monkeypatch):
    from motor.provedores import segunda_opiniao as SO
    monkeypatch.setenv("EDITOR_PARAKEET_ONNX_DIR", str(tmp_path / "vazio"))
    cfg = type("C", (), {"dados": str(tmp_path), "threads": 2})()
    with pytest.raises(RuntimeError):
        SO.ParakeetOnnx(cfg)
    assert SO.disponivel(cfg)


def test_janelas_de_20_a_25_s():
    from motor.provedores import segunda_opiniao as SO
    from motor.provedores.transcricao_fw import cortes_por_energia
    x = np.random.default_rng(0).normal(0, 0.1, SR * 100).astype(np.float32)
    cs = cortes_por_energia(x, SR, max_s=SO.JANELA_MAX_S, busca_s=SO.JANELA_BUSCA_S)
    durs = [c["end"] - c["start"] for c in cs[:-1]]
    assert all(20.0 - 1e-6 <= d <= 25.0 + 1e-6 for d in durs) and cs[-1]["end"] == pytest.approx(100.0)


def test_parakeet_de_verdade_quando_o_modelo_esta_no_disco(tmp_path):
    """Só roda com o pacote e o modelo (EDITOR_PARAKEET_ONNX_DIR); a suíte normal pula (memória da máquina é dividida)."""
    pytest.importorskip("onnx_asr")
    from motor.provedores import segunda_opiniao as SO
    cfg = type("C", (), {"dados": "/nao/existe", "threads": 2})()
    if SO.disponivel(cfg):
        pytest.skip(SO.disponivel(cfg))
    p = SO.ParakeetOnnx(cfg)
    assert p.janelas(np.zeros(SR * 3, np.float32), SR)[0]["palavras"] == []


# ================================================================== (c) batidas (beat_this)
def _beats_txt(bpm=100.0, n=40, inicio=0.37, por_compasso=4, pickup=1):
    b = 60.0 / bpm
    linhas = []
    for k in range(n):
        num = ((k - pickup) % por_compasso) + 1
        linhas.append(f"{inicio + k * b:.4f}\t{num}")
    return "\n".join(linhas) + "\n"


def test_le_o_arquivo_beats_e_tira_a_grade():
    from motor.ferramentas import batidas as BT
    ts, ns = BT.ler_beats(_beats_txt())
    g = BT.grade(ts, ns)
    assert g["bpm"] == pytest.approx(100.0, abs=0.05) and g["compasso"] == 4
    assert g["fase"] == pytest.approx(0.37 + 0.6, abs=1e-3)          # 1º tempo forte, não a anacruse
    assert len(g["batidas"]) == 40 and len(g["tempos_fortes"]) == 10 and g["grade_fonte"] == "beat_this"
    assert BT.grade(ts[:5], ns[:5]) is None


def _exe_falso(tmp_path, conteudo=None, codigo=0):
    """Um `beat_this` falso: escreve o .beats pedido em -o (como o de verdade) e sai com `codigo`."""
    txt = tmp_path / "saida.beats.txt"
    txt.write_text(conteudo if conteudo is not None else _beats_txt())
    exe = tmp_path / "beat_this"
    exe.write_text("#!/bin/sh\n"
                   "out=''\nwhile [ $# -gt 0 ]; do if [ \"$1\" = '-o' ]; then out=\"$2\"; fi; shift; done\n"
                   f"cp '{txt}' \"$out\"\nexit {codigo}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def test_medir_chama_o_processo_separado_e_cai_com_seguranca(tmp_path, monkeypatch):
    from motor.ferramentas import batidas as BT
    wav = _wav(tmp_path, 20.0)
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(_exe_falso(tmp_path)))
    assert BT.medir(wav)["bpm"] == pytest.approx(100.0, abs=0.05)
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(_exe_falso(tmp_path, codigo=1)))
    assert BT.medir(wav) is None
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(tmp_path / "nao_existe"))
    assert BT.executavel() is None and BT.medir(wav) is None


def _registrar(tmp_path, monkeypatch, ficha=None):
    from motor import biblioteca as B
    from motor import config
    from motor.provedores import armazenamento_de
    import soundfile as sf
    monkeypatch.delenv("EDITOR_TRILHAS", raising=False)
    sr = 48000
    t = np.arange(int(30 * sr)) / sr
    x = (0.3 * np.exp(-((t % 0.5) / 0.03)) * np.sin(2 * np.pi * 110 * t)).astype(np.float32)   # pulso a 120 bpm
    arq = tmp_path / "faixa.wav"
    sf.write(str(arq), np.stack([x, x], 1), sr)
    cfg = config.carregar()
    lic = {"tipo": "propria", "fonte": "creat.MTT", "autor": "casa", "termos_url": "https://creatmtt.com.br", "uso_comercial": True}
    return B.registrar(cfg, armazenamento_de(cfg), arq, tipo="trilha", titulo="Faixa teste", licenca=lic, ficha=ficha)


def test_entrada_do_acervo_grava_batidas_tempos_fortes_e_andamento(tmp_path, dados, monkeypatch):
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(_exe_falso(tmp_path)))
    it = _registrar(tmp_path, monkeypatch)
    assert it["grade_fonte"] == "beat_this" and it["bpm_medido"] is True
    assert it["bpm"] == pytest.approx(100.0, abs=0.05)               # o beat_this vence o detector de autocorrelação (120)
    assert it["fase"] == pytest.approx(0.97, abs=1e-3) and it["compasso"] == 4
    assert len(it["batidas"]) == 40 and len(it["tempos_fortes"]) == 10
    from motor import biblioteca as B
    from motor import config
    gravado = next(i for i in B.ler(config.carregar(), "trilha") if i["id"] == it["id"])
    assert gravado["batidas"] == it["batidas"]


def test_entrada_do_acervo_sem_beat_this_fica_como_antes(tmp_path, dados, monkeypatch):
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(tmp_path / "nao_existe"))
    it = _registrar(tmp_path, monkeypatch)
    assert "batidas" not in it and "grade_fonte" not in it
    assert it["bpm"] == pytest.approx(120.0, rel=0.03)                # o detector de antes


def test_andamento_declarado_na_ficha_manda_e_a_fase_vem_do_tempo_forte(tmp_path, dados, monkeypatch):
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(_exe_falso(tmp_path)))
    it = _registrar(tmp_path, monkeypatch, ficha={"bpm": 100.0, "fase": 0.05})
    assert it["bpm"] == 100.0 and it["fase"] == pytest.approx(0.97, abs=1e-3)     # bate com o declarado: fase do 1º tempo forte
    it2 = _registrar(tmp_path, monkeypatch, ficha={"bpm": 130.0, "fase": 0.05})
    # não bate (meio tempo/dobro): tudo da ficha e a grade do beat_this NÃO vai para o item (16/12, fechamento: senão a
    # montagem leria outro andamento que o resolvedor usou)
    assert it2["bpm"] == 130.0 and it2["fase"] == 0.05 and "batidas" not in it2 and "grade_fonte" not in it2


def test_montagem_le_a_grade_gravada_no_lugar_do_120_de_reserva():
    from motor.etapas.montagem import trilha as T
    from motor.ferramentas import batidas as BT
    g = BT.grade(*BT.ler_beats(_beats_txt(bpm=100.0)))
    reserva = {"chave": "x.wav", "bpm": 120.0, "bpm_medido": False, "fase": 0.0}
    assert T.grade_gravada(reserva) == (None, 0.0)                    # sem batidas: o de antes (reserva não é grade)
    assert T.grade_gravada(reserva, cru=True) == (120.0, 0.0)         # laço do EDL antigo: igual
    com = {**reserva, "batidas": g["batidas"], "tempos_fortes": g["tempos_fortes"]}
    bpm, fase = T.grade_gravada(com)
    assert bpm == pytest.approx(100.0, abs=0.05) and fase == pytest.approx(0.97, abs=1e-3)
    assert T.grade_gravada(com, cru=True) == (bpm, fase)


def test_casar_auge_usa_a_meia_batida_da_grade_gravada():
    """A montagem casa a virada no auge com a tolerância de meia batida da grade do beat_this (0,30 s a 100 bpm); antes, com
    o 120 de reserva, não havia grade e a tolerância era de 50 ms."""
    from motor.etapas.montagem import trilha as T
    from motor.ferramentas import batidas as BT
    sr = T.SR
    t = np.arange(int(30 * sr)) / sr
    pulso = np.exp(-((t % 0.6) / 0.03)) * np.sin(2 * np.pi * 110 * t)
    m = (pulso * np.where(t < 20.0, 10 ** (-24 / 20), 10 ** (-6 / 20))).astype(np.float32)
    m = np.stack([m, m], 1)
    g = BT.grade(*BT.ler_beats(_beats_txt(bpm=100.0, inicio=0.0, pickup=0)))
    edl = {"duracao": 20.0, "origem": {"ritmo_onda4": True}, "fx": [], "sfx": [],
           "blocos": [{"id": "B1", "funcao": "gancho", "intensidade": 3, "t0": 0.0, "t1": 8.0},
                      {"id": "B2", "funcao": "climax", "intensidade": 5, "t0": 8.0, "t1": 20.0}],
           "trilha": {"chave": "m.wav", "bpm": 120.0, "bpm_medido": False, "fase": 0.0, "emendas": [[0.0, 0.0, 20.0, 0.0]],
                      "batidas": g["batidas"], "tempos_fortes": g["tempos_fortes"]}}
    _, rel = T.casar_auge(edl, m)
    assert rel["meia_batida_s"] == pytest.approx(0.3, abs=1e-3)
