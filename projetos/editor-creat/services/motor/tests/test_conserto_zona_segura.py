"""Conserto do texto fora da zona segura (16/12, depois da onda 9).

"A linha que vira filme" (p_03f1398673) teve v23, v24 e v25 seguradas pelo MESMO quadro (55 px em 12,40 s): o conserto subia
`legendas.y`, mas o trecho tinha `y_trechos` próprio, que vale por cima, e a tela não mudava. Agora o conserto usa o pior
instante e a caixa medidos pela conferência."""
from motor.etapas import conserto_local as CL


def _edl(**leg):
    return {"formato": {"w": 1080, "h": 1920}, "duracao": 30.0,
            "legendas": {"modelo": "legenda", "y": 0.62, "palavras": [[12.0, 12.6, "olá", False], [12.6, 13.0, "gente", False]], **leg},
            "motion": []}


def test_sem_valor_faz_o_de_antes():
    e = _edl()
    feitos = CL.consertar_zona_segura(e, None)
    assert e["legendas"]["y"] == 0.59 and feitos


def test_move_o_y_trecho_que_vale_no_instante_e_nao_a_altura_geral():
    e = _edl(y_trechos=[[11.0, 14.0, 0.7]])
    # caixa da legenda embaixo: base 1496+55 (estourou 55 px pela base), centro perto de 0,7 da tela
    valor = {"pior_t": 12.4, "caixa": [200, 1290, 880, 1551]}
    feitos = CL.consertar_zona_segura(e, valor)
    assert e["legendas"]["y"] == 0.62                      # a geral não muda
    assert e["legendas"]["y_trechos"][0][2] < 0.7 - 0.03   # o trecho sobe o suficiente para o estouro medido
    assert "sobe" in feitos[0]


def test_legenda_presa_na_zona_nao_e_o_alvo_e_a_camada_sai():
    e = _edl(modelo="legenda_cinema", y_trechos=[[12.0, 17.3, 0.59]])
    e["motion"] = [{"modelo": "chip_serie", "de": 6.7, "ate": 17.5, "props": {"serie": "x", "tese": "y"}}]
    valor = {"pior_t": 12.4, "caixa": [60, 1400, 700, 1551]}
    feitos = CL.consertar_zona_segura(e, valor)
    assert e["legendas"]["y_trechos"][0][2] == 0.59
    assert e["motion"] == [] and "sai do filme" in feitos[0]
    assert any("zona segura" in r for r in e["qa"]["riscos"])


def test_camada_de_tela_cheia_nunca_sai():
    e = _edl()
    e["legendas"]["palavras"] = []
    e["motion"] = [{"modelo": "fecho", "de": 10.0, "ate": 15.0, "props": {}}]
    assert CL.consertar_zona_segura(e, {"pior_t": 12.4, "caixa": [0, 0, 1080, 300]}) == []
    assert len(e["motion"]) == 1


def test_varias_camadas_sem_caixa_com_legenda_simples_no_ar_fica_para_o_dono():
    e = _edl()
    e["motion"] = [{"modelo": "x_desconhecido", "de": 10.0, "ate": 15.0, "props": {}},
                   {"modelo": "y_desconhecido", "de": 11.0, "ate": 15.0, "props": {}}]
    assert CL.consertar_zona_segura(e, {"pior_t": 12.4, "caixa": [10, 600, 500, 700]}) == []
    assert len(e["motion"]) == 2


def test_consertar_usa_o_valor_da_conferencia():
    e = _edl(y_trechos=[[11.0, 14.0, 0.7]])
    qa = {"checagens": [{"id": "zona_segura", "ok": False, "bloqueia": True,
                         "valor": {"pior_t": 12.4, "caixa": [200, 1290, 880, 1551], "pior_px": 55}}]}
    novo, feitos, restantes = CL.consertar(e, qa)
    assert "zona_segura" not in restantes
    assert novo["legendas"]["y_trechos"][0][2] < 0.67
    assert e["legendas"]["y_trechos"][0][2] == 0.7          # o EDL de entrada não muda
