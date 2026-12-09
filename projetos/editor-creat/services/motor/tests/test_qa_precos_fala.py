"""Preço na tela x preço na fala (09/12, portão de áudio do dono: "preço e moeda conferidos no áudio"), dentro da checagem fatos.
Transcritor falso: devolve a fala pedida, palavra a palavra; nada pago, nada de modelo."""
import types

import pytest

from motor import config
from motor.etapas.qa import fatos as Q


def _toks(frase: str, t0: float = 10.0):
    return [(w, t0 + i * 0.3) for i, w in enumerate(frase.split())]


@pytest.mark.parametrize("fala,valor", [
    ("por apenas R$ 9,99 hoje", 9.99),
    ("leva por R$9,99", 9.99),
    ("custa 9,99 no caixa", 9.99),
    ("sai por nove e noventa e nove", 9.99),
    ("sai por nove noventa e nove", 9.99),
    ("só dez reais", 10.0),
    ("só 10 reais", 10.0),
    ("um real", 1.0),
    ("nove reais e noventa e nove centavos", 9.99),
    ("cento e vinte reais", 120.0),
    ("R$ 1.299,90 à vista", 1299.90),
    ("mil e duzentos reais", 1200.0),
    ("noventa e nove centavos", 0.99),
])
def test_preco_falado(fala, valor):
    vs = [v for v, _ in Q.precos_falados(_toks(fala))]
    assert vs and abs(vs[0] - valor) < 0.005, (fala, vs)


@pytest.mark.parametrize("fala", ["há 30 anos na cidade", "são 3 dias de festa", "nove em cada dez clientes", "cem por cento natural"])
def test_numero_que_nao_e_preco_nao_vira_preco(fala):
    assert Q.precos_falados(_toks(fala)) == []


def test_limite_conhecido_hora_vira_preco():
    """"8 e 30" (hora) lê como R$ 8,30: só pesa porque a fala só é procurada perto (3-4 s) de um preço escrito na tela."""
    assert [round(v, 2) for v, _ in Q.precos_falados(_toks("abre às 8 e 30"))] == [8.3]


@pytest.mark.parametrize("tela,valor", [("R$ 9,99", 9.99), ("R$9,99", 9.99), ("10 reais", 10.0), ("R$ 1.299,90", 1299.9), ("275 ml", None)])
def test_preco_da_tela(tela, valor):
    assert Q.preco_da_tela(tela) == (pytest.approx(valor) if valor is not None else None)


def _edl(pal, motion=None):
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 30.0, "fontes": {}, "voz": [],
            "planos": [], "motion": motion or [], "legendas": {"palavras": pal}, "trilha": {"chave": None}, "sfx": [],
            "master": {"lufs": -14, "tp": -1.0},
            "qa": {"fatos": {"estado": "conferido", "conferido_em": "2026-12-09", "itens": [{"status": "confirmado", "dito": "R$ 9,99"}]}}}


def _conf(tmp_path, monkeypatch, edl, fala):
    from motor.etapas import qa

    def transcrever(self, nome, arq, **k):
        assert nome == "mix"
        ws = [[10.0 + i * 0.3, 10.25 + i * 0.3, w, 0.9] for i, w in enumerate(fala.split())]
        return {"segmentos": [{"texto": fala, "palavras": ws}] if ws else []}
    monkeypatch.setattr(qa.Conferencia, "transcrever", transcrever)
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), mix=tmp_path / "mix.wav", so=["fatos"])
    assert rel["aprovado"], "fatos é aviso"
    return rel["checagens"][0]


LEG = [[10.0, 10.3, "leva"], [10.3, 10.6, "por"], [10.6, 10.9, "R$"], [10.9, 11.4, "9,99"]]


def test_preco_igual_passa(tmp_path, dados, monkeypatch):
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por nove e noventa e nove")
    assert c["ok"], c["detalhe"]
    assert "1 preço(s) da tela conferido(s) com a fala" in c["detalhe"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "igual"


def test_preco_diferente_avisa(tmp_path, dados, monkeypatch):
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por R$ 10")
    assert not c["ok"] and not c["bloqueia"], c
    assert "PREÇO DIFERENTE NA FALA: a tela diz R$ 9,99 e a fala diz R$ 10,00 (10,0 s)" in c["detalhe"], c["detalhe"]


def test_preco_da_legenda_nao_ouvido_avisa_e_do_cartao_nao(tmp_path, dados, monkeypatch):
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por um precinho")
    assert not c["ok"] and "não ouvi na fala: R$ 9,99" in c["detalhe"], c["detalhe"]
    cartao = [{"id": "m1", "modelo": "cartao", "de": 9.0, "ate": 12.0, "props": {"linhas": ["R$ 9,99"]}}]
    c = _conf(tmp_path, monkeypatch, _edl([[10.0, 10.3, "leva"]], cartao), "leva hoje")
    assert c["ok"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "nao_ouvido", c


def test_sem_transcricao_nao_muda_o_resultado():
    edl = _edl(LEG)
    r = Q.checar(types.SimpleNamespace(edl=edl))
    assert r["ok"] is True and "preço x fala não conferido" in r["detalhe"], r


def test_sem_preco_na_tela_nao_ouve_nada(tmp_path, dados, monkeypatch):
    edl = _edl([[10.0, 10.3, "vem"], [10.3, 10.6, "comigo"]])
    edl["qa"]["fatos"] = {"estado": "sem_numeros"}
    from motor.etapas import qa
    monkeypatch.setattr(qa.Conferencia, "transcrever", lambda *a, **k: pytest.fail("não devia transcrever sem preço na tela"))
    c = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), so=["fatos"])["checagens"][0]
    assert c["ok"] and "preço" not in c["detalhe"], c
