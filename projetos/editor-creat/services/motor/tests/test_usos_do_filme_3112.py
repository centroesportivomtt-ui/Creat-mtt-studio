"""31/12: o painel de ferramentas mostrava zero uso em grafismo, legenda, cor e efeitos: cada filme agora anota o que usa."""
from motor import ferramentas_registro as R
from motor.pipeline import usos_do_filme


def test_anota_so_o_que_o_filme_usa_com_nome_que_existe_no_registro():
    edl = {"legendas": {"modelo": "hf_leg_x", "palavras": [["oi", 0, 1]]},
           "motion": [{"modelo": "transicao", "props": {"hf": "hf_tr"}}, {"modelo": "titulo", "props": {}}],
           "sfx": [{"id": "a"}], "planos": [{"vel": 0.5}, {"vel": 1.0}]}
    ids = [i for i, _ in usos_do_filme(edl)]
    assert ids == ["hyperframes", "hyperframes_legenda", "kit_casa", "kit_sons_reais", "looks_casa", "mistura_quadros"]
    assert all(R.achar(i) for i in ids)


def test_legenda_do_kit_e_filme_vazio():
    assert [i for i, _ in usos_do_filme({"legendas": {"modelo": "legenda", "palavras": [["oi", 0, 1]]}})] == ["kit_legenda"]
    assert usos_do_filme({}) == []
