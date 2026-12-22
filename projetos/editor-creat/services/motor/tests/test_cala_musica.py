"""22/12: a música se cala na piada e volta depois da frase (receita do filme do açougue aprovado)."""
import copy
import json

import numpy as np

from motor import config
from motor.etapas import cala_musica as CM
from motor.etapas.montagem import trilha as TR

SR = 48000


def _edl():
    pal = [[2.0, 2.4, "tempero"], [2.4, 2.6, "o"], [2.6, 3.0, "quê?"], [4.0, 4.5, "essa"], [4.5, 5.0, "carne."], [5.5, 6.0, "NÃO."],
           [12.0, 12.5, "leva"], [12.5, 13.0, "agora"], [18.5, 19.2, "tchau"]]
    return {"duracao": 20.0, "trilha": {"chave": "biblioteca/trilhas/x.wav", "bpm": 120, "emendas": [[0, 0, 20, 0]]},
            "blocos": [{"id": "B1", "t0": 0, "t1": 3.2}, {"id": "B2", "t0": 3.2, "t1": 8}, {"id": "B3", "t0": 8, "t1": 14}, {"id": "B4", "t0": 14, "t1": 20}],
            "voz": [{"id": "V1", "fala": "F1", "t0": 2.0, "t1": 3.0}, {"id": "V2", "fala": "F2", "t0": 4.0, "t1": 6.0}, {"id": "V3", "fala": "F3", "t0": 12.0, "t1": 13.0}],
            "legendas": {"palavras": pal}}


def test_direcao_marca_a_palavra_e_a_musica_volta_no_fim_da_frase():
    e = _edl()
    assert CM.aplicar(e, {"trilha": {"cala": [{"bloco": "B2", "palavra": "não"}, {"bloco": "B3", "ate": "bloco"}]}}) == []
    assert e["trilha"]["cala"] == [[5.45, 6.22], [11.95, 14.22]]


def test_pedido_que_nao_cabe_vira_aviso_e_o_filme_segue():
    e = _edl()
    av = CM.aplicar(e, {"trilha": {"drop_em": "B3", "cala": [{"bloco": "B9"}, {"bloco": "B2", "palavra": "picanha"}, {"bloco": "B3", "palavra": "leva"}]}})
    assert len(av) == 3 and "cala" not in e["trilha"]
    assert "não é dita" in av[1] and "auge" in av[2]
    e = _edl()
    av = CM.aplicar(e, {"trilha": {"cala": [{"bloco": "B4", "palavra": "tchau"}]}})
    assert "fecho" in av[0] and "cala" not in e["trilha"]


def test_sem_marca_a_piada_da_leitura_cala_so_a_frase_final_dela():
    e = _edl()
    cat = {"clipes": [{"falas": [{"id": "F2", "funcao": "piada"}, {"id": "F3", "funcao": "preco"}]}]}
    assert CM.aplicar(e, {"trilha": {"clima": "x"}}, cat) == [] and e["trilha"]["cala"] == [[5.45, 6.22]]
    for direcao, catalogo in (({}, {}), ({"trilha": {}}, None), (None, {"clipes": [{"falas": [{"id": "F2"}]}]})):    # sem piada: igual
        e = _edl()
        antes = json.dumps(e)
        assert CM.aplicar(e, direcao, catalogo) == [] and json.dumps(e) == antes
    sem = _edl()
    sem["trilha"] = {"chave": None}
    assert CM.aplicar(sem, {"trilha": {"cala": [{"bloco": "B2"}]}}) == [] and "cala" not in sem["trilha"]


def test_o_som_some_de_verdade_e_volta_sem_estalo():
    m = np.full((SR * 6, 2), 0.3, np.float32)
    y = TR.calar(m.copy(), [[2.0, 3.0]])
    assert np.abs(y[int(2.0 * SR):int(3.0 * SR)]).max() == 0
    assert np.allclose(y[:int(1.9 * SR)], 0.3) and np.allclose(y[int(3.17 * SR):], 0.3)
    assert np.abs(np.diff(y[:, 0])).max() < 0.002                       # rampa: nenhum degrau
    assert np.array_equal(TR.calar(m.copy(), None), m) and np.array_equal(TR.calar(m.copy(), [[50, 60]]), m)
    assert np.abs(TR.calar(m.copy(), [[5.5, 9.0]])[int(5.5 * SR):]).max() == 0


def test_silencio_anda_com_o_conserto_que_tira_um_trecho():
    from motor.etapas import conserto_local as CL
    e = _edl()
    e.update(planos=[], motion=[], fx=[], sfx=[], fontes={}, qa={})
    e["trilha"]["cala"] = [[5.45, 6.22]]
    CL._tirar_janela(e, 0.0, 1.0)
    assert e["trilha"]["cala"] == [[4.45, 5.22]]


def test_contratos_aceitam_o_silencio():
    import jsonschema
    edl = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text())
    edl["trilha"]["cala"] = [[1.0, 2.0]]
    jsonschema.validate(edl, json.loads((config.SCHEMAS / "edl.schema.json").read_text()))
    d = json.loads((config.SCHEMAS / "exemplos" / "direcao.json").read_text())
    d2 = copy.deepcopy(d)
    d2["trilha"]["cala"] = [{"bloco": d["blocos"][0]["id"], "palavra": "NÃO", "ate": "frase"}]
    jsonschema.validate(d2, json.loads((config.SCHEMAS / "direcao.schema.json").read_text()))


def test_a_piada_de_duas_palavras_tambem_cala_a_musica():
    """22/12 (açougue): a direção pediu «pega -marido» (como a transcrição escreveu) e a música seguiu por cima da piada."""
    from motor.etapas import cala_musica as CM
    ws = "salzinho grosso ou chimichurri ou tempero pega marido".split()
    edl = {"duracao": 30.0, "trilha": {"chave": "biblioteca/trilhas/x.wav"}, "blocos": [{"id": "B5", "t0": 8.0, "t1": 14.0}],
           "legendas": {"palavras": [[8.0 + i * 0.5, 8.4 + i * 0.5, w, 0] for i, w in enumerate(ws)]}}
    for pedida in ("pega -marido", "pega-marido", "tempero pega marido"):
        e = {**edl, "trilha": dict(edl["trilha"])}
        av = CM.aplicar(e, {"trilha": {"cala": [{"bloco": "B5", "palavra": pedida}]}})
        assert e["trilha"].get("cala"), (pedida, av)
        assert 10.3 < e["trilha"]["cala"][0][0] < 11.1


def test_a_piada_que_fecha_o_bloco_do_auge_cala_a_musica_longe_da_virada():
    """Açougue v10: o auge ia de 40,3 a 53,7 s e a piada («pega marido») caía em 52,7 s; o bloco inteiro recusava o silêncio."""
    e = _edl()
    e["blocos"][2]["t1"], e["blocos"][3]["t0"] = 17.0, 17.0
    e["legendas"]["palavras"][6:8] = [[14.6, 15.1, "pega"], [15.1, 15.7, "marido."]]
    assert CM.aplicar(e, {"trilha": {"drop_em": "B3", "cala": [{"bloco": "B3", "palavra": "pega"}]}}) == []
    assert e["trilha"]["cala"] == [[14.55, 15.92]]
    e = _edl()                                      # na virada (os 4 s que abrem o auge) continua recusado
    e["legendas"]["palavras"][6:8] = [[9.0, 9.5, "pega"], [9.5, 10.0, "marido."]]
    av = CM.aplicar(e, {"trilha": {"drop_em": "B3", "cala": [{"bloco": "B3", "palavra": "pega"}]}})
    assert "virada" in av[0] and "cala" not in e["trilha"]
