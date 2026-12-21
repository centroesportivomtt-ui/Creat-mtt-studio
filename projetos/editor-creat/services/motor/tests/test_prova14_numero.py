"""21/12 (prova 14): número na tela que nem a fala nem o pedido dizem sai antes da entrega (o «100% OFFLINE» inventado)."""
from motor.etapas import numero_sem_fonte as N


def _edl(titulo, fala="a empresa dele é offline e a mídia dele é boca a boca", modelo="rotulo"):
    return {"voz": [{"id": "B1", "texto": fala}],
            "motion": [{"id": "t1", "modelo": modelo, "de": 1.0, "ate": 2.0, "props": {"titulo": titulo}},
                       {"id": "c1", "modelo": "chip", "de": 1.0, "ate": 2.0, "props": {"nome": "Loja 24", "cargo": "x"}}]}


def test_tira_o_numero_inventado_e_deixa_o_resto():
    e = _edl("100% OFFLINE · SÓ NO BOCA A BOCA")
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "OFFLINE · SÓ NO BOCA A BOCA" and notas
    assert e["motion"][1]["props"]["nome"] == "Loja 24"                    # chip (crédito) fica como está
    assert any("NÚMERO SEM FONTE" in r for r in e["qa"]["riscos"])


def test_numero_dito_na_fala_ou_no_pedido_fica():
    e = _edl("100% OFFLINE", fala="a gente é cem por cento offline")
    assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == "100% OFFLINE"
    e2 = _edl("ARROZ R$ 9,99", fala="o arroz está barato")
    assert N.aplicar(e2, pedido="Oferta: arroz por R$ 9,99") == [] and e2["motion"][0]["props"]["titulo"] == "ARROZ R$ 9,99"


def test_camada_que_fica_sem_texto_sai():
    e = _edl("300%")
    N.aplicar(e)
    assert [m["id"] for m in e["motion"]] == ["c1"]


def test_plano_menor_que_um_quadro_e_engolido_pelo_vizinho():
    # 21/12 (prova 15, v46): P50 de 0,029 s derrubou a montagem 3 vezes ("plano P50 sem quadros")
    from motor.etapas.montagem import engolir_planos_minimos
    edl = {"planos": [{"id": "P49", "t0": 80.0, "t1": 86.4168, "s0": 10.0, "vel": 1.1},
                      {"id": "P50", "t0": 86.4168, "t1": 86.4454, "s0": 1063.8, "vel": 1.1},
                      {"id": "P51", "t0": 86.4454, "t1": 88.4628, "s0": 370.34, "vel": 1.0}]}
    assert engolir_planos_minimos(edl)
    assert [p["id"] for p in edl["planos"]] == ["P49", "P51"] and edl["planos"][0]["t1"] == 86.4454
    primeiro = {"planos": [{"id": "A", "t0": 0.0, "t1": 0.02, "s0": 5.0}, {"id": "B", "t0": 0.02, "t1": 3.0, "s0": 7.0, "vel": 1.0}]}
    engolir_planos_minimos(primeiro)
    assert primeiro["planos"] == [{"id": "B", "t0": 0.0, "t1": 3.0, "s0": 6.98, "vel": 1.0}]


def test_preco_falado_partido_pela_transcricao_fica_na_tela():
    """21/12 (Super Kal do açougue): a fala «por 34 99kg» é o preço R$ 34,99; o cartão «R$ 34,99 O KG» tinha virado «O KG»."""
    import pytest
    for fala in ("aqui você vai encontrar ele por 34 99kg", "sai por 34 e 99", "por trinta e quatro e noventa e nove o quilo",
                 "por 34,99 o quilo", "34 reais e 99"):
        e = _edl("R$ 34,99 O KG", fala=fala)
        assert N.aplicar(e) == [], fala
        assert e["motion"][0]["props"]["titulo"] == "R$ 34,99 O KG"
    assert N._precos_ditos("levei 2 em 2024 e paguei 15") == set() or 2.2 not in N._precos_ditos("levei 2 em 2024 e paguei 15")
    e = _edl("R$ 39,99 O KG", fala="aqui você vai encontrar ele por 34 99kg")       # outro preço: não é o que foi dito
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]                 # «O KG» sozinho não fica: a camada sai
    e = _edl("SÓ R$ 5 CADA", fala="é barato")
    N.aplicar(e)
    assert [m["id"] for m in e["motion"]] == ["c1"]
    e = _edl("PERU SADIA 12 KG", fala="é o peru")
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "PERU SADIA KG"                      # ainda diz o produto: fica


def test_preco_cortado_na_tela_ganha_os_centavos_da_fala():
    """21/12 (batida de loja do Super Kal): a fala diz «ela tá ali de 61 99» e o cartão saiu «SÓ 61 REAIS» (preço menor que o da loja)."""
    fala = "Império é o seguinte ela tá ali de 61 99 só que ela é a garrafa grande ela não é uns 275 ml não"
    e = _edl("SÓ 61 REAIS", fala=fala)
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "SÓ 61,99 REAIS" and len(notas) == 1 and "centavos" in notas[0]
    assert e["origem"]["preco_completado"] and "numero_sem_fonte" not in e["origem"]
    for tela, sai in (("R$ 61", "R$ 61,99"), ("POR R$ 61 A CAIXA", "POR R$ 61,99 A CAIXA"), ("61 reais", "61,99 reais")):
        e = _edl(tela, fala=fala)
        N.aplicar(e)
        assert e["motion"][0]["props"]["titulo"] == sai, tela
    for tela in ("R$ 61,99", "SÓ 61,99", "275 ML"):                       # já completo, ou não é preço: fica como está
        e = _edl(tela, fala=fala)
        assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == tela, tela
    e = _edl("61 GARRAFAS", fala=fala)                                    # sem marca de preço não vira preço
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "61 GARRAFAS"


def test_inteiro_dito_sozinho_ou_com_centavos_diferentes_nao_e_completado():
    assert N._precos_cortados("custa 61 99 a caixa") == {61: "61,99"}
    assert N._precos_cortados("custa 61 99 e são 61 garrafas") == {}       # o inteiro também é dito sozinho
    assert N._precos_cortados("era 61 99 e agora 61 49") == {}             # centavos diferentes: não dá para saber qual
    assert N._precos_cortados("sai por 34 reais e 99, só 34,99") == {34: "34,99"}
    assert N._precos_cortados("por 10 00") == {}
    e = _edl("R$ 61", fala="custa 61 99 e são 61 garrafas")
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "R$ 61"
