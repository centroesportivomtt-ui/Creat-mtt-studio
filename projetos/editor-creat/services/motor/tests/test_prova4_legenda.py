"""Prova 4 do filme 1 (17/12): a palavra duvidosa é achada mesmo com o tempo arredondado pela conferência."""
from motor.etapas.qa import legenda_palavras as LP


def test_acha_com_tempo_arredondado_e_troca_pela_forma():
    edl = {"legendas": {"palavras": [[65.0, 65.6, "meu", False], [65.68, 65.93, "serrão,", False], [66.0, 66.3, "olha", False]]}}
    novo, notas = LP.corrigir_legenda(edl, [{"i": 225, "t0": 65.679, "texto": "serrão", "forma": "irmão"}])
    assert novo["legendas"]["palavras"][1][2] == "irmão" and notas


def test_sem_forma_a_palavra_sai():
    edl = {"legendas": {"palavras": [[10.0, 10.4, "penso", False], [10.5, 10.9, "assim", False]]}}
    novo, notas = LP.corrigir_legenda(edl, [{"i": 0, "t0": 10.03, "texto": "penso"}])
    assert [w[2] for w in novo["legendas"]["palavras"]] == ["assim"]
