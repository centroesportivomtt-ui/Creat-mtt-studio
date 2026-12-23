"""22/12: o cliente proíbe preço na tela e a legenda escrevia «34,99» gigante (açougue do Super Kal)."""
import pytest

from motor.etapas import preco_proibido as P


@pytest.mark.parametrize("pedido, vale", [
    ({"proibido": ["Qualquer preço na tela: nenhum foi confirmado pelo cliente"]}, True), ({"proibido": ["Preço na tela"]}, True),
    ({"proibido": ["mostrar preço"]}, True), ({"texto": "Quero o filme sem preço na tela."}, True), ({"texto": "não mostre nenhum preço no vídeo"}, True),
    ({"proibido": ["Preço errado na tela"]}, False), ({"proibido": ["inventar preço"]}, False), ({"proibido": ["Preço que não foi dito na fala"]}, False),
    ({"texto": "mostre os preços grandes, sem preço cortado"}, False), ({"texto": "não esqueça o preço"}, False), ({}, False), (None, False),
    # a revisão derrubou a 1ª versão com estes; o 1º é de um pedido real
    ({"proibido": ["Preço, promoção ou número que não esteja dito no material"]}, False), ({"texto": "Nenhum produto pode ficar sem preço."}, False),
    ({"texto": "Não publique sem preço!"}, False), ({"texto": "O último saiu sem preço, arruma."}, False), ({"texto": "não quero preço escrito errado"}, False),
    ({"texto": "não quero preço na legenda, só no cartão grande"}, False), ({"proibido": ["Preço na tela errado"]}, False),
    ({"proibido": ["Preço na tela diferente do encarte"]}, False), ({"proibido": ["Preço escrito errado"]}, False), ({"proibido": ["Preço: nunca arredondar"]}, False),
    ({"texto": "ficou feio, sem preço na tela, arruma"}, False), ({"texto": "sem preço no gancho; mostre o preço no fim"}, False),
    ({"texto": "Não pode ter preço, promoção ou número que não esteja dito no material."}, False), ({"texto": "Não mostre preço, exceto o do peru."}, False),
    ({"texto": "Sem preço na tela, a não ser o que o cliente confirmou."}, False), ({"texto": "Não quero preço na tela, só o da picanha."}, False),
    ({"proibido": ["Preço na tela: nenhum além dos confirmados pelo cliente"]}, False), ({"proibido": ["Preço: nenhum que não esteja confirmado no encarte"]}, False),
    ({"proibido": ["Preço na tela, o cliente só confirmou o do peru"]}, False), ({"proibido": ["Preço na tela: o cliente não confirmou"]}, True),
    ({"texto": "sem preço"}, False), ({"texto": "Não colocar preço nenhum"}, True), ({"texto": "Tira os preços da tela."}, True),
    ({"texto": "Reel animado, sem preço na tela, com música alegre"}, True)])
def test_so_proibe_quando_o_pedido_proibe(pedido, vale):
    assert P.proibido(pedido) is vale


@pytest.mark.parametrize("frase, sai", [
    ("vai encontrar ele por 34,99 o quilo E Prego", "por 34,99 o quilo"), ("por nove e noventa e nove o quilo da carne", "por nove e noventa e nove o quilo"),
    ("custa dez reais e cinquenta hoje", "dez reais e cinquenta"), ("49 centavos", "49 centavos"), ("leva por R$ 5 hoje", "por R$ 5"),
    ("são 14 vídeos e 2 quilos de carne", ""), ("às 8 e 30 da noite", ""), ("um quilo de carne é real", ""),
    ("corta 1,50 metro de pano", ""), ("refri de 2,25 litros", ""), ("abre às 18,00 horas", ""), ("é um real prazer", ""), ("uma real diferença", ""),
    ("leva por 10 hoje", "por 10"), ("válido por 10 dias", ""), ("sai 34 e 99 cada", "34 e 99"), ("sai por apenas 9 e 90 hoje", "por apenas 9 e 90"),
    ("de 39 por 29 agora", "de 39 por 29"), ("picanha cem por cento fresca", ""), ("abre a 8 e 30", ""), ("o jogo é a 9 e 45", ""), ("chegou a 5 e 20", ""), ("tá saindo a 59 e 90 hoje", "a 59 e 90"), ("por apenas 9 e 90", "por apenas 9 e 90"), ("sai 34.99 o quilo", "34.99 o quilo"), ("cinquenta por cento de desconto", ""), ("por três motivos", ""),
    ("por duas gerações a família", ""), ("passa por nove cidades", ""), ("peça por 2 quilos de carne", ""), ("leve por 2 quilos", ""), ("por 10 cada", "por 10"),
    ("custa por um real só", "por um real"),
    # 22/12: sem «reais» nem «quilo»
    ("a picanha tá saindo a 59 e 90 hoje", "a 59 e 90"), ("saindo a cinquenta e nove e noventa", "a cinquenta e nove e noventa"), ("por 9 e 90 tá bom", "por 9 e 90"), ("sai a 10 hoje", "a 10"), ("vende a 5 o pacote", "a 5"),
    ("tá a 10 minutos daqui", ""), ("das 8 e 30 às 20 e 30", ""), ("de 8 a 12 e 30", ""), ("daqui a 2 e 30", ""), ("dias 24 e 31", ""), ("de 20 a 30 pessoas", "")])
def test_palavras_do_preco(frase, sai):
    w = frase.split()
    assert " ".join(w[i] for i in P.palavras(w)) == sai


@pytest.mark.parametrize("texto, fica", [("REFRI 2,25 L", "REFRI 2,25 L"), ("R$ *34*,99", ""), ("CARNE A PARTIR DE 34", "CARNE"), ("LEVE POR 10", "LEVE"),
                                         ("OFERTAS A PARTIR DE 15/12", "OFERTAS A PARTIR DE 15/12"), ("ABERTO A PARTIR DE 8:00", "ABERTO A PARTIR DE 8:00"),
                                         ("A PARTIR DE 8 DE MARÇO", "A PARTIR DE 8 DE MARÇO"), ("A PARTIR DE 2026", "A PARTIR DE 2026"), ("DE 39 POR 29", ""),
                                         ("100% FRESCA", "100% FRESCA"), ("POR 3 MOTIVOS", "POR 3 MOTIVOS"), ("CARNE A PARTIR DE 34 O QUILO", "CARNE"),
                                         ("R$34.9 o kg", ""), ("ENTREGA EM 24 HORAS", "ENTREGA EM 24 HORAS"), ("VÁLIDO POR 3 DIAS", "VÁLIDO POR 3 DIAS"),
                                         ("O *MELHOR* DE 2026", "O *MELHOR* DE 2026"),
                                         # 22/12: o que sobra passa pela conferência única do texto aparado (antes: «COSTELA A E ALCATRA»)
                                         ("COSTELA R$ 19,90 E ALCATRA", "COSTELA E ALCATRA"),
                                         # 22/12: o preço fecha igual ao número: a ligação que era dele sai junto (antes a camada saía inteira)
                                         ("COSTELA A R$ 19,90 E ALCATRA", "COSTELA E ALCATRA"), ("PICANHA A R$ 39,90", "PICANHA"),
                                         ("PICANHA A R$ 39,90 NA BRASA", "PICANHA NA BRASA"), ("PICANHA *R$ 39,90* O KG", "PICANHA"),
                                         ("*PICANHA* *R$ 39,90*", "*PICANHA*"), ("TUDO A R$ 1,99", "")])
def test_texto_do_cartao(texto, fica):
    assert P._sem_preco(texto) == fica


def test_cartao_de_numero_sai_inteiro():
    e = {"motion": [{"id": "n", "modelo": "cartao_numero", "de": 0, "ate": 1, "props": {"numero": "R$ 34,99", "sobrelinha": "OFERTA"}}], "legendas": {"palavras": []}}
    P.aplicar(e, {"proibido": ["Preço na tela"]})
    assert e["motion"] == [] and "PREÇO FORA DA TELA" in e["qa"]["riscos"][0]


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


@pytest.mark.parametrize("fala, preco", [("o refri é um e noventa e nove", "um e noventa e nove"), ("o refri de dois litros de 8 e 99", "8 e 99"),
                                         ("culto de 8 e 30", ""), ("um e meio de carne", ""), ("um dia e trinta pessoas", "")])
def test_a_imagem_de_apoio_nunca_cobre_o_preco_falado(fala, preco):
    from motor.apoio_externo import regras
    w = fala.split()
    assert " ".join(w[i] for i in regras.palavras_de_preco(w)) == preco
