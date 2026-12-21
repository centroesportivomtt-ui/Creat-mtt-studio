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
