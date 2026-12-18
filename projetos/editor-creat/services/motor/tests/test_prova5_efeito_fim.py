"""Prova 5 (17/12): efeito que o conserto deixou além do fim do filme cabe ou sai; tirar trecho move os efeitos."""
from motor.etapas import conserto_local as CL
from motor.etapas.montagem import efeitos as EFE


def test_efeito_alem_do_fim_cabe_ou_sai():
    edl = {"duracao": 69.8275, "efeitos": [{"id": "ef_B08_0", "tipo": "texto_objeto", "de": 69.235, "ate": 73.087},
                                           {"id": "ef_B07_0", "tipo": "janela_tela", "de": 60.0, "ate": 72.0},
                                           {"id": "ef_ok", "tipo": "texto_objeto", "de": 10.0, "ate": 12.0}]}
    notas = EFE.caber_no_filme(edl)
    assert [e["id"] for e in edl["efeitos"]] == ["ef_B08_0", "ef_B07_0", "ef_ok"]          # 0,59 s dentro: fica, ajustado
    assert edl["efeitos"][0]["ate"] == 69.8275 and edl["efeitos"][1]["ate"] == 69.8275
    assert len(notas) == 2 and EFE.problemas(edl) == []
    edl2 = {"duracao": 69.8275, "efeitos": [{"id": "x", "de": 69.5, "ate": 73.0}]}
    EFE.caber_no_filme(edl2)
    assert edl2["efeitos"] == []                                                             # menos de 0,5 s: sai


def test_tirar_trecho_move_os_efeitos():
    edl = {"duracao": 30.0, "planos": [], "voz": [], "efeitos": [{"id": "e1", "de": 20.0, "ate": 22.0},
                                                                  {"id": "e2", "de": 5.0, "ate": 6.0}]}
    CL._tirar_janela(edl, 10.0, 12.0)
    assert [(e["id"], e["de"], e["ate"]) for e in edl["efeitos"]] == [("e1", 18.0, 20.0), ("e2", 5.0, 6.0)]
    assert edl["duracao"] == 28.0


def test_tirar_trecho_move_o_tempo_dos_itens_do_pedido():
    edl = {"duracao": 90.0, "planos": [], "voz": [], "efeitos": [{"id": "e", "de": 63.0, "ate": 65.0}],
           "origem": {"itens_pedido": [{"id": "janela", "quando": [63.0, 65.0]}]}}
    CL._tirar_janela(edl, 10.0, 12.4)
    assert edl["origem"]["itens_pedido"][0]["quando"] == [60.6, 62.6] and edl["efeitos"][0]["de"] == 60.6
