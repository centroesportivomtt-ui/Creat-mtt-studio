"""Conferência mais rápida sem mudar o texto (01/12): mix, stems e janelas do diálogo transcritos juntos (`antecipar`), com
o mesmo nome de cache e os mesmos parâmetros do caminho de sempre; e o modo em lote do faster-whisper, que só liga por
EDITOR_WHISPER_LOTE. Transcritor falso, sem modelo: o que se prova aqui é o encanamento (uma vez por nome, mesmo resultado,
em paralelo de verdade, nada de arquivo sobrando). A igualdade com o modelo de verdade foi medida à parte (ver relatório)."""
from __future__ import annotations

import itertools
import threading
import time

import numpy as np
import pytest
import soundfile as sf

from motor import config
from motor.etapas import qa as QA
from motor.provedores import transcricao_fw as FW

SR = 16000


class Falso:
    """Transcritor que aceita chamadas simultâneas: o 'texto' é a soma do áudio lido (prova que leu o arquivo certo, com
    a normalização certa), e guarda quem chamou e quantas estavam rodando juntas."""
    concorrente = True
    chamadas: list = []  # noqa: RUF012 - estado de teste compartilhado entre instâncias
    juntas = 0
    max_juntas = 0
    trava = threading.Lock()
    criado_com: list = []  # noqa: RUF012

    def __init__(self, cfg, *, threads=None, trabalhadores=1):
        Falso.criado_com.append((threads, trabalhadores))

    def transcrever(self, wav, idioma="pt", palavras=True, **k):
        with Falso.trava:
            Falso.juntas += 1
            Falso.max_juntas = max(Falso.max_juntas, Falso.juntas)
        try:
            x, _ = sf.read(str(wav), dtype="float32")
            time.sleep(0.2)
            Falso.chamadas.append((str(wav), threading.current_thread().name, k))
            return {"segmentos": [{"s": 0.0, "e": 1.0, "texto": f"soma {float(np.abs(x).sum()):.3f}",
                                   "palavras": [[0.0, 1.0, f"s{float(np.abs(x).sum()):.3f}", 0.9]]}]}
        finally:
            with Falso.trava:
                Falso.juntas -= 1


@pytest.fixture
def falso(monkeypatch):
    Falso.chamadas, Falso.juntas, Falso.max_juntas, Falso.criado_com = [], 0, 0, []
    import motor.provedores as P
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg: Falso(cfg))
    for k in ("EDITOR_QA_PARALELO", "EDITOR_QA_THREADS", "EDITOR_ESCUTA_THREADS"):
        monkeypatch.delenv(k, raising=False)
    return Falso


def _wav(p, seg, amp, seed):
    x = np.random.default_rng(seed).normal(0, amp, int(seg * SR)).astype(np.float32)
    sf.write(str(p), x, SR, subtype="PCM_16")
    return p


def _conf(tmp_path, edl=None, fontes=None, nome="ev"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    mix = _wav(tmp_path / "mix.wav", 3, 0.1, 1)
    amb = _wav(tmp_path / "amb.wav", 3, 0.001, 2)
    dire = _wav(tmp_path / "dir.wav", 3, 0.01, 3)
    edl = edl or {"formato": {}, "tom_sala": {"fonte": "f", "s0": 0, "s1": 1}}
    return QA.Conferencia(mix, edl, config.Config(), mix=mix, stems={"ambiente": amb, "direto": dire},
                          evidencias=tmp_path / nome, fontes=fontes)


def test_orcamento_de_threads(monkeypatch):
    cfg = config.Config()
    for k in ("EDITOR_QA_PARALELO", "EDITOR_QA_THREADS", "EDITOR_ESCUTA_THREADS", "EDITOR_THREADS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EDITOR_THREADS", "2")
    assert QA.escuta_paralela(config.Config()) == (2, 1)            # sem nada: o EDITOR_THREADS de sempre, em 2 de 1
    monkeypatch.setenv("EDITOR_ESCUTA_THREADS", "6")
    assert QA.escuta_paralela(cfg) == (3, 2)                         # produção (24 vCPU): 3 transcrições de 2 threads
    monkeypatch.setenv("EDITOR_QA_THREADS", "12")
    assert QA.escuta_paralela(cfg) == (3, 4)
    monkeypatch.setenv("EDITOR_QA_PARALELO", "1")
    assert QA.escuta_paralela(cfg) == (1, 12)                        # desligado: uma por vez com o orçamento todo
    monkeypatch.setenv("EDITOR_QA_PARALELO", "lixo")
    assert QA.escuta_paralela(cfg) == (3, 4)


def test_adiantado_da_o_mesmo_resultado_uma_vez_por_nome_e_em_paralelo(tmp_path, falso, monkeypatch):
    monkeypatch.setenv("EDITOR_QA_THREADS", "6")
    c = _conf(tmp_path / "a")
    adiantados = c.antecipar(QA.CHECAGENS)
    assert adiantados == ["mix", "stem_ambiente", "stem_direto"]
    assert falso.criado_com[-1] == (2, 3)                            # 6 threads divididas por 3 trabalhadores
    r = {n: c.transcrever(n, a, normalizar_nivel=nv) for n, a, nv in
         (("mix", c.mix, False), ("stem_ambiente", c.stems["ambiente"], True), ("stem_direto", c.stems["direto"], True))}
    c.encerrar()
    assert len(falso.chamadas) == 3 and all(t.startswith("qa-escuta") for _, t, _ in falso.chamadas)
    assert falso.max_juntas >= 2                                     # rodaram juntas de verdade
    assert not list((tmp_path / "a" / "ev").glob("*.wav"))          # o stem normalizado temporário não fica
    # o mesmo, um por vez, pelo caminho de sempre (sem adiantar)
    monkeypatch.setenv("EDITOR_QA_PARALELO", "1")
    falso.chamadas.clear()
    c2 = _conf(tmp_path / "b")
    assert c2.antecipar(QA.CHECAGENS) == []
    r2 = {n: c2.transcrever(n, a, normalizar_nivel=nv) for n, a, nv in
          (("mix", c2.mix, False), ("stem_ambiente", c2.stems["ambiente"], True), ("stem_direto", c2.stems["direto"], True))}
    assert r == r2 and len(falso.chamadas) == 3
    assert all(t == threading.main_thread().name for _, t, _ in falso.chamadas)


def test_so_adianta_o_que_as_checagens_vao_pedir(tmp_path, falso):
    c = _conf(tmp_path)
    assert c.antecipar(["formato", "lufs"]) == []                    # nenhuma checagem de fala: nada sai da fila
    assert c.antecipar(["legenda_x_fala"]) == []                     # uma só: transcreve na hora, como antes
    assert set(c.antecipar(["frase_repetida"])) == {"mix", "stem_ambiente", "stem_direto"}
    c.encerrar()


def test_ambiente_difuso_sem_silaba_nao_e_adiantado(tmp_path, falso, monkeypatch):
    edl = {"formato": {}, "tom_sala": {"fonte": "f", "s0": 0, "s1": 1, "difuso": True}}
    c = _conf(tmp_path, edl)
    monkeypatch.setattr(QA, "modulacao_db", lambda arq: 1.0)          # difuso e sem sílaba: frase_repetida e tom_sala pulam
    assert c.antecipar(QA.CHECAGENS) == ["mix", "stem_direto"]
    c.encerrar()


def test_janela_do_dialogo_adiantada_espera_a_fila_e_nao_deixa_arquivo(tmp_path, falso):
    fonte = _wav(tmp_path / "fonte.wav", 10, 0.05, 4)

    class Fontes:
        def audio(self, fid):
            return fonte

        def offset(self, fid):
            return 0.0

    edl = {"formato": {}, "origem": {"vozes": "varias"},
           "voz": [{"id": "v1", "fonte": "f1", "s0": 1.0, "s1": 3.0, "t0": 0.0, "t1": 2.0},
                   {"id": "v2", "fonte": "f1", "s0": 6.0, "s1": 8.0, "t0": 2.0, "t1": 4.0}]}
    c = _conf(tmp_path, edl, fontes=Fontes())
    adiantados = c.antecipar(["frase_repetida"])
    janelas = [n for n in adiantados if n.startswith("janela:")]
    assert janelas == [QA.nome_janela("f1", 1.0, 3.0), QA.nome_janela("f1", 6.0, 8.0)]
    r = c.transcrever_janela("f1", 1.0, 3.0)
    assert r and r["segmentos"]
    c.encerrar()
    assert len(falso.chamadas) == len(adiantados)                    # a checagem não transcreveu de novo
    assert not list((tmp_path / "ev").glob("_pre_*.wav")) and not list((tmp_path / "ev").glob("_janela*.wav"))
    # mesmo texto que a janela ouvida na hora, sem fila
    c2 = QA.Conferencia(c.mix, edl, config.Config(), mix=c.mix, evidencias=tmp_path / "ev2", fontes=Fontes())
    assert c2.transcrever_janela("f1", 1.0, 3.0) == r


def test_antecipar_que_quebra_nao_derruba_a_conferencia(tmp_path, falso, monkeypatch):
    monkeypatch.setattr(QA.Conferencia, "antecipar", lambda self, nomes: 1 / 0)
    mix = _wav(tmp_path / "m.wav", 1, 0.1, 5)
    rel = QA.conferir(mix, {"formato": {}, "projeto": "p"}, config.Config(), mix=mix, evidencias=tmp_path / "ev", so=["legenda_x_fala"])
    assert rel["checagens"][0]["id"] == "legenda_x_fala"


def test_lote_desligado_por_padrao_e_so_com_valor_claro(monkeypatch):
    pytest.importorskip("faster_whisper")
    monkeypatch.delenv("EDITOR_WHISPER_LOTE", raising=False)
    assert FW.tamanho_lote() == 0                                    # muda o texto: só liga quem pedir
    for v, esperado in (("0", 0), ("lixo", 0), ("16", 16), ("64", 32)):
        monkeypatch.setenv("EDITOR_WHISPER_LOTE", v)
        assert FW.tamanho_lote() == esperado
    from faster_whisper import transcribe as T
    monkeypatch.setenv("EDITOR_WHISPER_LOTE", "1")
    assert FW.tamanho_lote() == (FW.LOTE_PADRAO if hasattr(T, "BatchedInferencePipeline") else 0)


def test_cortes_por_energia_cobrem_tudo_e_caem_no_silencio():
    rng = np.random.default_rng(7)
    x = rng.normal(0, 0.1, 75 * SR).astype(np.float32)
    for t in (24.0, 50.0):                                           # dois vales de silêncio de 0,4 s
        x[int(t * SR): int((t + 0.4) * SR)] = 0
    cortes = FW.cortes_por_energia(x, SR)
    assert cortes[0]["start"] == 0 and abs(cortes[-1]["end"] - 75.0) < 1e-6
    assert all(abs(a["end"] - b["start"]) < 1e-9 for a, b in itertools.pairwise(cortes))   # contíguo: nada fica de fora
    assert all(c["end"] - c["start"] <= 29.0 + 1e-6 for c in cortes)
    assert 24.0 <= cortes[0]["end"] <= 24.4 and 50.0 <= cortes[1]["end"] <= 50.4
    assert FW.cortes_por_energia(x[: 20 * SR], SR) == [{"start": 0.0, "end": 20.0}]
