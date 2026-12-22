"""22/12 (batida, v18): «MAÇÃ FUJI» na tela enquanto a fala dizia «tomate»."""
import copy

from motor.etapas import camadas as CAM


def _edl(**k):
    ws = "tem o tomate hoje na promoção a 7,99 tem a maçã Fuji no setor do horti de 10,99".split()
    return {"duracao": 12.0, "voz": [], "motion": [{"id": "r", "modelo": "rotulo", "de": 0.2, "ate": 2.4, "props": {"titulo": "MAÇÃ FUJI"},
                                                    "ancora": {"na_palavra": "uma sanfuge", "t_palavra": None, "achou": False}, **k}],
            "sfx": [{"id": "s", "som": "texto", "t": 0.2}], "legendas": {"palavras": [[i * 0.6, i * 0.6 + 0.5, w, 0] for i, w in enumerate(ws)]}}


def test_a_etiqueta_vai_para_a_palavra_dela_com_o_som():
    e = _edl()
    assert CAM.textos_fora_da_hora(e)[0]["t"] == 6.0
    assert "MAÇÃ FUJI" in CAM.arrumar(e)[0]
    m = e["motion"][0]
    assert (m["de"], m["ate"]) == (5.9, 8.1) and e["sfx"][0]["t"] == 5.9 and m["ancora"]["achou"]
    assert CAM.textos_fora_da_hora(e) == []                              # idempotente
    b = copy.deepcopy(e)
    CAM.arrumar(b)
    assert b == e


def test_o_que_nao_muda():
    for k in ({"ancora": {"na_palavra": "tem", "t_palavra": 0.3, "achou": True}}, {"props": {"titulo": "OFERTA DO DIA"}}, {"props": {"titulo": "SÓ R$ 10,99"}},
              {"props": {"titulo": "TOMATE"}}, {"modelo": "chip"}, {"ancora": None}):
        e = _edl(**k)
        assert CAM.textos_fora_da_hora(e) == [], k


def test_o_filme_pronto_com_a_etiqueta_errada_e_acusado():
    from types import SimpleNamespace

    from motor.etapas.qa import legenda_palavras as LP
    e = _edl()
    fontes = SimpleNamespace(audio=lambda f: "/nao/existe.wav")
    import unittest.mock as um
    with um.patch.object(LP, "palavras_das_fontes", lambda *a: {"C01": [[0, 1, "x", 0.9]]}), um.patch.object(LP, "problemas", lambda *a, **k: []):
        r = LP.checar(SimpleNamespace(edl=e, fontes=fontes, cfg=None, contexto={}))
    assert not r["ok"] and "MAÇÃ FUJI" in r["detalhe"] and r["valor"]["textos"]
