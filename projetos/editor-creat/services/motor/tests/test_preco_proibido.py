"""22/12: o cliente proíbe preço na tela e a legenda escrevia «34,99» gigante (açougue do Super Kal)."""
import pytest

from motor.etapas import preco_proibido as P


@pytest.mark.parametrize("pedido, vale", [
    ({"proibido": ["Qualquer preço na tela: nenhum foi confirmado pelo cliente"]}, True), ({"proibido": ["Preço na tela"]}, True),
    ({"proibido": ["mostrar preço"]}, True), ({"texto": "Quero o filme sem preço na tela."}, True), ({"texto": "não mostre nenhum preço no vídeo"}, True),
    ({"proibido": ["Preço errado na tela"]}, False), ({"proibido": ["inventar preço"]}, False), ({"proibido": ["Preço que não foi dito na fala"]}, False),
    ({"texto": "mostre os preços grandes, sem preço cortado"}, False), ({"texto": "não esqueça o preço"}, False), ({}, False), (None, False)])
def test_so_proibe_quando_o_pedido_proibe(pedido, vale):
    assert P.proibido(pedido) is vale


@pytest.mark.parametrize("frase, sai", [
    ("vai encontrar ele por 34,99 o quilo E Prego", "por 34,99 o quilo"), ("por nove e noventa e nove o quilo da carne", "por nove e noventa e nove o quilo"),
    ("custa dez reais e cinquenta hoje", "dez reais e cinquenta"), ("49 centavos", "49 centavos"), ("leva por R$ 5 hoje", "por R$ 5"),
    ("são 14 vídeos e 2 quilos de carne", ""), ("às 8 e 30 da noite", ""), ("um quilo de carne é real", "")])
def test_palavras_do_preco(frase, sai):
    w = frase.split()
    assert " ".join(w[i] for i in P.palavras(w)) == sai


def _edl():
    ws = "peru Sadia por 34,99 o quilo aqui".split()
    return {"duracao": 5.0, "motion": [
        {"id": "a", "modelo": "rotulo", "de": 0, "ate": 1, "props": {"titulo": "R$ 34,99 O KG", "x": 60}},
        {"id": "b", "modelo": "rotulo", "de": 1, "ate": 2, "props": {"titulo": "PERU POR R$ 34,99", "x": 60}},
        {"id": "c", "modelo": "cartao_tipo", "de": 2, "ate": 3, "props": {"linhas": ["34", ",99"]}},
        {"id": "d", "modelo": "rotulo", "de": 3, "ate": 4, "props": {"titulo": "24 HORAS", "x": 60}}],
        "efeitos": [{"id": "e", "texto": "SÓ 61 REAIS"}, {"id": "f", "texto": "OFERTA"}], "sfx": [],
        "legendas": {"palavras": [[i * 0.5, i * 0.5 + 0.4, w, int(i == 3)] for i, w in enumerate(ws)]}}


def test_nenhum_preco_fica_escrito():
    e = _edl()
    assert P.aplicar(e, {"proibido": ["Qualquer preço na tela"]})
    assert " ".join(w[2] for w in e["legendas"]["palavras"]) == "peru Sadia aqui"
    assert {m["id"]: m["props"].get("titulo") for m in e["motion"]} == {"b": "PERU", "d": "24 HORAS"}
    assert [x["id"] for x in e["efeitos"]] == ["f"] and e["origem"]["preco_proibido"]


def test_sem_proibicao_nada_muda():
    e = _edl()
    assert P.aplicar(e, {"texto": "mostre o preço"}) == [] and e == _edl()
