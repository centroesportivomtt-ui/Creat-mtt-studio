"""17/12 (onda 12): conserto local de estab_borda, legenda_contraste, voz_natural, cor_medida e legenda_sobre_rosto, todos na MESMA
volta, sem diretor. Caso de origem: prova real do filme 1 (p_03f1398673), v36 segurada por essas cinco e a v37 paga ao diretor."""
from __future__ import annotations

import copy
import json

import numpy as np
import pytest

from motor.etapas import conserto_local as CL


def _edl():
    return {"versao": "1", "projeto": "p", "duracao": 40.0, "formato": {"w": 1080, "h": 1920, "fps": 30},
            "voz": [{"id": "V1", "fonte": "a", "fala": "F1", "s0": 0.0, "s1": 23.5, "t0": 0.0, "t1": 23.5,
                     "limpeza": {"atenuacao_db": 15, "mistura": 0.8, "auto": True}},
                    {"id": "V2", "fonte": "b", "fala": "F2", "s0": 10.0, "s1": 26.5, "t0": 23.5, "t1": 40.0,
                     "limpeza": {"atenuacao_db": 15, "mistura": 0.8, "auto": True}}],
            "planos": [{"id": "P1", "fonte": "a", "s0": 0.0, "t0": 0.0, "t1": 10.0, "estab": "auto"},
                       {"id": "P2", "fonte": "a", "s0": 30.0, "t0": 10.0, "t1": 23.5, "estab": "auto", "cor": "loja"},
                       {"id": "P3", "fonte": "b", "s0": 10.0, "t0": 23.5, "t1": 40.0, "estab": "auto"}],
            "motion": [{"id": "M1", "modelo": "chip", "de": 30.0, "ate": 34.0, "props": {}}],
            "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": [[0.1, 0.4, "oi", 0]], "corChave": "vermelho"},
            "tom_sala": {"fonte": "a", "s0": 50.0, "s1": 52.0, "db": -48}}


TRAVA = {"id": "true_peak", "ok": False, "bloqueia": True, "detalhe": "+0,3 dBTP"}       # algo barrou e tem conserto: o conserto roda
ESTAB = {"id": "estab_borda", "ok": False, "bloqueia": False,
         "valor": {"planos": [{"plano": "P1", "ondulacao": {"tremor_px": 53.4, "escala_px": 1.0}},
                              {"plano": "P3", "ondulacao": {"tremor_px": 5.8, "escala_px": 1.0}}],
                   "limiares": {"onda_px": 2.0, "escala_px": 3.0}, "sem_registro": ["P2"]}}
CONTRASTE = {"id": "legenda_contraste", "ok": False, "bloqueia": False,
             "valor": {"baixas": [{"t": 5.0, "razao": 1.4, "letra": [255, 26, 26], "fundo": [235, 230, 225]},
                                  {"t": 8.0, "razao": 2.0, "letra": [255, 26, 26], "fundo": [210, 205, 200]},
                                  {"t": 31.0, "razao": 3.5, "letra": [255, 255, 255], "fundo": [200, 200, 200], "junto": ["chip"]}]}}
VOZ = {"id": "voz_natural", "ok": False, "bloqueia": False,
       "valor": {"saltos": [{"t": 23.5, "de": -50.0, "para": -40.0}], "buracos": []}}
COR = {"id": "cor_medida", "ok": False, "bloqueia": False,
       "valor": [{"plano": "P2", "look": "neutro", "sat": [0.38, 0.36]}, {"plano": "P1", "look": "neutro", "sat": [0.30, 0.31]}]}
ROSTO = {"id": "legenda_sobre_rosto", "ok": False, "bloqueia": False, "valor": [{"t": 12.0, "cobertura": 0.14, "rosto": [0.30, 0.50]}]}


def test_v36_as_cinco_falhas_saem_na_mesma_volta_sem_diretor_e_a_fala_nao_muda():
    edl = _edl()
    antes = copy.deepcopy(edl)
    novo, feitos, restantes = CL.consertar(edl, {"checagens": [TRAVA, ESTAB, CONTRASTE, VOZ, COR, ROSTO]})
    assert restantes == [] and "cede_ao_diretor" not in CL.DIAGNOSTICO
    pl = {p["id"]: p for p in novo["planos"]}
    # estab_borda: o recorte mínimo que esconde 53,4 px (1 + 2 x 53,4 / 1080 = 1,099 -> 1,10); o P3 (5,8 px, aviso) fica
    assert pl["P1"]["estab"] == "sim" and pl["P1"]["estab_zoom"] == pytest.approx(1.10)
    assert "estab_zoom" not in pl["P3"]
    assert novo["origem"]["medir_estab"] == ["P2"]                                  # do cache sem registro: refeito e medido
    # legenda_contraste: a chave ganha a cor escura que lê no fundo claro; a legenda sai de cima do chip enquanto ele está no ar
    # (revisão: a paleta do modelo fica inteira, com o âmbar que lê no fundo escuro, e a escura entra no fim)
    assert novo["origem"]["paleta_destaque"][:2] == ["#F5B84D", "#E5231B"] and len(novo["origem"]["paleta_destaque"]) == 3      # 23/12: a que lê no contorno da linha vem primeiro
    assert novo["origem"]["paleta_destaque"][2] in dict(CL.PALETA_CONTRASTE[2:]).values()
    assert [30.0, 34.0, CL.Y_ACIMA_DO_CHIP] in novo["legendas"]["y_trechos"]
    # legenda_sobre_rosto: só no plano do cruzamento
    assert any(t[0] == 10.0 and t[1] == 23.5 and t[2] > 0.62 for t in novo["legendas"]["y_trechos"])
    # cor_medida: o plano pálido ganha a compensação; o que não perdeu cor fica
    assert pl["P2"]["sat_comp"] == pytest.approx(round(0.38 / 0.36 * 1.02, 3)) and "sat_comp" not in pl["P1"]
    # voz_natural: a cama sobe e a peça de fundo mais alto (V2, a que começa em 23,5 s) ganha mais limpeza
    assert novo["tom_sala"]["db"] > -48
    v2 = next(v for v in novo["voz"] if v["id"] == "V2")
    assert v2["limpeza"]["mistura"] == pytest.approx(0.95) and v2["limpeza"]["auto"] is False
    # a fala é a mesma (fala travada: só imagem, legenda, cor e som de fundo barraram)
    assert CL.assinatura_voz(novo) == CL.assinatura_voz(antes)
    assert novo["origem"]["fala_travada"]["voz"] == CL.assinatura_voz(antes)
    assert edl == antes                                                              # o EDL de entrada não muda
    assert all(CL.nota_de_imagem(f) for f in feitos if "pico real" not in f)
    import validar
    erros = validar.erros("edl", novo)                                             # o EDL de teste é parcial: só os campos mexidos contam
    assert not [e for e in erros if any(k in e for k in ("sat_comp", "estab_zoom", "y_trechos", "limpeza", "tom_sala", "legendas"))], erros


def test_cor_medida_que_barra_tem_conserto_local_e_nao_vai_ao_diretor():
    edl = _edl()
    novo, feitos, restantes = CL.consertar(edl, {"checagens": [{**COR, "bloqueia": True}]})
    assert restantes == [] and any("cor volta à saturação" in f for f in feitos)
    assert {p["id"]: p.get("sat_comp") for p in novo["planos"]}["P2"] > 1.0


def test_cor_medida_de_pele_sem_conserto_continua_barrando():
    edl = _edl()
    pele = {"id": "cor_medida", "ok": False, "bloqueia": True, "valor": [{"plano": "P2", "look": "neutro", "pele": [100, 98]}]}
    novo, feitos, restantes = CL.consertar(edl, {"checagens": [pele]})
    assert feitos == [] and restantes == ["cor_medida"] and "não é de saturação" in CL.DIAGNOSTICO["cor_medida"]


def test_sobra_que_barra_sem_conserto_os_avisos_ficam_e_dizem_por_que():
    edl = _edl()
    novo, feitos, restantes = CL.consertar(edl, {"checagens": [{"id": "frase_repetida", "ok": False, "bloqueia": True}, COR, ESTAB]})
    assert feitos == [] and restantes == ["frase_repetida"] and novo == edl
    assert "frase_repetida" in CL.DIAGNOSTICO["avisos"]


def test_estab_que_barra_usa_o_recorte_que_esconde_o_tremor_grande_e_o_take_inteiro_junto():
    edl = _edl()
    edl["planos"][1]["s0"] = 10.0                     # P2 continua o take de P1 (mesma fonte, tempo seguido): mesmo zoom
    est = {"id": "estab_borda", "ok": False, "bloqueia": True,
           "valor": {"planos": [{"plano": "P2", "ondulacao": {"tremor_px": 71.8, "escala_px": 1.0}}], "limiares": {"onda_px": 2.0}}}
    novo, feitos, _ = CL.consertar(edl, {"checagens": [est]})
    z = {p["id"]: p.get("estab_zoom") for p in novo["planos"]}
    assert z["P2"] == pytest.approx(1.14) and z["P1"] == z["P2"]                 # ceil((1 + 143,6/1080) x 100)/100 = 1,14
    est["valor"]["planos"][0]["ondulacao"]["tremor_px"] = 200.0                  # pediria mais que o máximo: fica no máximo e diz
    novo, feitos, _ = CL.consertar(edl, {"checagens": [est]})
    assert {p["id"]: p.get("estab_zoom") for p in novo["planos"]}["P2"] == CL.ESTAB_ZOOM_MAX and any("máximo" in f for f in feitos)


def test_contraste_cor_que_le_escolhe_a_escura_no_fundo_claro():
    nome, hx, pior = CL.cor_que_le([[235, 230, 225], [210, 205, 200]])
    assert nome in ("vinho", "grafite") and pior >= 4.5
    nome, hx, pior = CL.cor_que_le([[10, 10, 12]])                               # fundo escuro: o âmbar da casa já lê
    assert nome == "ambar"


def test_legenda_do_chip_so_sobe_enquanto_o_chip_esta_no_ar():
    edl = _edl()
    notas = CL.tirar_legenda_do_chip(edl, [{"t": 31.0, "junto": ["chip"]}, {"t": 12.0}])
    assert notas and edl["legendas"]["y_trechos"] == [[30.0, 34.0, CL.Y_ACIMA_DO_CHIP]]
    assert CL.tirar_legenda_do_chip(edl, [{"t": 31.0, "junto": ["chip"]}]) == []   # já acima: não mexe de novo


def test_emendas_cada_salto_mexe_na_peca_de_fundo_mais_alto():
    edl = _edl()
    notas = CL.casar_emendas(edl, [{"t": 23.5, "de": -38.0, "para": -50.0}])       # a que acaba (V1) é a mais ruidosa
    v = {x["id"]: x for x in edl["voz"]}
    assert notas and v["V1"]["limpeza"]["mistura"] == pytest.approx(0.95) and v["V2"]["limpeza"]["mistura"] == 0.8
    assert [x["t0"] for x in edl["voz"]] == [0.0, 23.5]                             # ninguém muda de tempo


def test_montagem_aplica_a_compensacao_de_saturacao_depois_do_look():
    from motor.etapas.montagem import planos as PL
    img = np.zeros((4, 4, 3), np.uint8)
    img[:] = (90, 120, 160)                                                         # BGR com cor
    ident = lambda x: x                                                             # noqa: E731
    assert PL.com_sat_comp(ident, None) is ident and PL.com_sat_comp(ident, 1.0) is ident
    out = PL.com_sat_comp(ident, 1.2)(img)
    sat = lambda a: float(np.ptp(a.reshape(-1, 3).astype(float), axis=1).mean())   # noqa: E731
    assert sat(out) > sat(img)
    assert PL.chave_plano({"id": "P", "fonte": "a", "s0": 0, "t0": 0, "t1": 1, "sat_comp": 1.1}, ["x"], {}) != \
        PL.chave_plano({"id": "P", "fonte": "a", "s0": 0, "t0": 0, "t1": 1}, ["x"], {})   # o cache do plano compensado é outro


def test_registro_da_estabilizacao_volta_com_o_cache_e_o_sem_registro_mandado_medir_e_refeito(tmp_path):
    from motor.etapas.montagem import planos as PL
    clipe = tmp_path / "abc.mkv"
    clipe.write_bytes(b"x")
    PL.gravar_registro_estab(str(clipe), {"id": "P1", "estab": True, "estab_metodo": "lk", "jit_depois": 0.8, "ms_quadro": 3})
    assert PL.ler_registro_estab(clipe) == {"estab": True, "estab_metodo": "lk", "jit_depois": 0.8}
    assert PL.refazer_sem_registro({"id": "P2", "estab": "auto"}, {"P2"})
    assert not PL.refazer_sem_registro({"id": "P2", "estab": "auto"}, set())        # sem o pedido do conserto, o cache vale
    assert not PL.refazer_sem_registro({"id": "P2", "estab": "sim"}, {"P2"})


def test_estab_borda_relata_quais_planos_vieram_do_cache_sem_registro():
    from motor.etapas.qa import estab_borda as EB

    class C:
        edl = {"planos": [{"id": "P1", "estab": "auto"}, {"id": "P2", "estab": "auto"}, {"id": "P3", "estab": "nao"}]}
        montagem = {"planos": {"P1": {"estab": False}}}
    assert EB.ids_sem_registro(C()) == ["P2"]
    r = EB.checar(C())
    assert r["ok"] and r["valor"]["sem_registro"] == ["P2"] and "cache" in r["detalhe"]
    json.dumps(r)


def test_o_ponto_vermelho_do_chip_nao_e_a_palavra_chave():
    """23/12: a legenda já sai de cima do chip; o ponto dele (#FF1A1A) era lido como a palavra-chave (#E5231B) e a cor mudava à toa."""
    ponto = {"t": 31.0, "razao": 1.1, "letra": [255, 26, 26], "fundo": [125, 118, 113], "junto": ["chip"]}
    edl = _edl()
    edl["origem"] = {"texto_rosto": {"destaque": {"trechos": [[30.0, 34.0, "#E5231B", "#000000"]]}}}      # nem remonta por cor fraca
    notas, motivo = CL.ajustar_contraste(edl, {"baixas": [ponto]})
    assert len(notas) == 1 and "chip" in notas[0] and motivo is None
    assert edl["legendas"]["corChave"] == "vermelho" and set(edl["origem"]) == {"texto_rosto"}
    # a palavra-chave de verdade com o chip na faixa, e o mesmo vermelho sem chip nenhum, continuam sendo da legenda
    for b in ({**ponto, "letra": [229, 35, 27]}, {k: v for k, v in ponto.items() if k != "junto"}):
        edl = _edl()
        CL.ajustar_contraste(edl, {"baixas": [b]})
        assert edl["legendas"]["corChave"] == "ambar"
