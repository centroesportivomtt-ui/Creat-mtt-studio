"""Conserto cirúrgico depois da conferência (28/11, Bastidores creat de 21 vídeos): com dados REAIS da V12 e com som sintético."""
import json
import pathlib

import validar
from motor.etapas import conserto_local as CL
from motor.etapas.qa import cobertura_sintonia as CS

DADOS = pathlib.Path(__file__).parent / "dados"


def _real():
    return (json.loads((DADOS / "bastidor21_v12_edl.json").read_text(encoding="utf-8")),
            json.loads((DADOS / "bastidor21_v12_qa.json").read_text(encoding="utf-8")))


def test_cobertura_real_da_v12_e_consertada_so_no_trecho_que_falhou():
    edl, qa = _real()
    reprovados = [c for c in qa["checagens"] if c["id"] == "cobertura_sintonia"][0]["valor"]["reprovados"]
    assert len(reprovados) == 8
    novo, feitos, restantes = CL.consertar(edl, qa)               # sem fontes: a fala cortada fica para a direção
    assert restantes == ["fala_cortada"] and len([f for f in feitos if "volta para quem fala" in f]) == 8
    assert novo["legendas"]["y"] == 0.70 and edl["legendas"]["y"] == 0.62 and any(f.startswith("legendas:") for f in feitos)
    cob = CS.coberturas(novo["planos"], novo["voz"])
    assert not (set(cob) & set(reprovados)), "nenhum plano reprovado cobre fala de outra pessoa depois do conserto"
    assert validar.erros("edl", novo) == []
    ps = sorted(novo["planos"], key=lambda p: p["t0"])
    assert all(abs(a["t1"] - b["t0"]) < 1e-3 for a, b in zip(ps, ps[1:])), "sem buraco nem sobreposição"
    assert abs(ps[-1]["t1"] - edl["planos"][-1]["t1"]) < 1e-6 and abs(ps[0]["t0"]) < 1e-6
    assert novo["voz"] == edl["voz"] and novo["legendas"]["palavras"] == edl["legendas"]["palavras"] and novo["trilha"] == edl["trilha"]   # o resto não mexe


def test_conserto_nao_altera_o_edl_de_entrada():
    edl, qa = _real()
    copia = json.dumps(edl, sort_keys=True)
    CL.consertar(edl, qa)
    assert json.dumps(edl, sort_keys=True) == copia


def test_so_o_trecho_troca_o_resto_do_plano_continua_alinhado():
    edl, qa = _real()
    p00 = next(p for p in edl["planos"] if p["id"] == "P00")
    novo, _, _ = CL.consertar(edl, qa)
    ficou = [p for p in novo["planos"] if p["id"].startswith("P00p") and p["fonte"] == p00["fonte"]]
    assert ficou and ficou[0]["t0"] == p00["t0"] and abs(ficou[0]["s0"] - p00["s0"]) < 1e-3     # começo do P00 igual
    troca = [p for p in novo["planos"] if p["id"].startswith("P00p") and p["fonte"] != p00["fonte"]]
    assert troca and 1.8 < troca[0]["t0"] < 1.9                                                   # só do ponto reprovado em diante


def test_sem_nada_a_consertar_devolve_igual():
    edl, qa = _real()
    qa2 = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True}]}
    novo, feitos, restantes = CL.consertar(edl, qa2)
    assert feitos == [] and restantes == ["voz_externa"] and novo["planos"] == edl["planos"]


def test_fim_cortado_sobe_ate_a_pausa_de_verdade():
    from tests.test_onda4_cortes import _env_de
    env = _env_de([(True, 1.4), (False, 0.4), (True, 0.5)])
    edl = {"voz": [{"id": "V1", "fonte": "A", "s0": 0.0, "s1": 1.0, "t0": 0, "t1": 1, "vel": 1.0}]}
    out = CL.forcar_cortes(edl, [{"id": "V1", "onde": "fim"}], {"A": env}, {"A": 0.0})
    assert 1.45 <= out["V1"]["s1"] <= 1.75


def test_fim_nao_passa_de_outra_peca_da_mesma_camera():
    from tests.test_onda4_cortes import _env_de
    env = _env_de([(True, 1.4), (False, 0.4), (True, 0.5)])
    edl = {"voz": [{"id": "V1", "fonte": "A", "s0": 0.0, "s1": 1.0, "t0": 0, "t1": 1, "vel": 1.0},
                   {"id": "V2", "fonte": "A", "s0": 1.1, "s1": 1.3, "t0": 1, "t1": 1.2, "vel": 1.0}]}
    assert CL.forcar_cortes(edl, [{"id": "V1", "onde": "fim"}], {"A": env}, {"A": 0.0}) == {}


def test_fim_sem_pausa_recua_para_antes_da_palavra_partida():
    """V14 (28/11): «…pilar | Isso» sem pausa até 1,6 s: o fim volta para antes de «Isso» (a frase acaba em «pilar»)."""
    from tests.test_onda4_cortes import _env_de
    env = _env_de([(True, 1.0), (False, 0.2), (True, 3.0)])            # fala corrida depois de «Isso»: não há pausa para frente
    pal = [(0.2, 0.98, "pilar"), (1.2, 1.6, "Isso")]
    edl = {"voz": [{"id": "V1", "fonte": "A", "s0": 0.0, "s1": 1.3, "t0": 0, "t1": 1.3, "vel": 1.0}]}
    out = CL.forcar_cortes(edl, [{"id": "V1", "onde": "fim"}], {"A": env}, {"A": 0.0}, {"A": pal})
    assert 1.0 < out["V1"]["s1"] < 1.2


def test_voz_externa_no_som_direto_silencia_so_o_plano_de_apoio():
    edl, qa = _real()
    p = next(x for x in edl["planos"] if x["id"] == "P03")
    p["som_direto_db"] = -20
    qa2 = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True,
                          "valor": {"achados": [{"id": "P03", "tipo": "som_direto"}]}}]}
    novo, feitos, restantes = CL.consertar(edl, qa2)
    assert restantes == [] and next(x for x in novo["planos"] if x["id"] == "P03")["som_direto_db"] is None
    assert [x["som_direto_db"] for x in novo["planos"] if x["id"] != "P03"] == [x["som_direto_db"] for x in edl["planos"] if x["id"] != "P03"]


def test_varrer_fim_estende_ate_a_pausa_quando_a_fala_segue_sem_palavra_transcrita(monkeypatch):
    """29/11 (V28 do Bastidor): «Tamo junto demais» e mais fala sem transcrição até 42,03 s; o corte vai para depois dela."""
    from motor import audio_fala as AF
    from motor.etapas import conserto_local as K
    monkeypatch.setattr(AF, "corte_final_ok", lambda env, t: (t >= 42.1, "x"))
    pal = [(40.62, 40.9), (40.9, 41.12), (41.12, 41.24), (41.24, 41.5)]
    assert K._varrer_fim({}, 40.95, pal, 31.9, None) == 42.1


def test_varrer_fim_prefere_recuo_curto(monkeypatch):
    from motor import audio_fala as AF
    from motor.etapas import conserto_local as K
    monkeypatch.setattr(AF, "corte_final_ok", lambda env, t: (abs(t - 40.5) < 1e-6 or t > 41.4, "x"))
    assert K._varrer_fim({}, 40.95, [(40.06, 40.5), (40.56, 40.62)], 31.9, None) == 40.5


def test_varrer_fim_nao_passa_da_proxima_peca(monkeypatch):
    from motor import audio_fala as AF
    from motor.etapas import conserto_local as K
    monkeypatch.setattr(AF, "corte_final_ok", lambda env, t: (t >= 42.1, "x"))
    assert K._varrer_fim({}, 40.95, [(41.24, 41.5)], 31.9, 41.8) is None


def test_dentro_de_palavra_segue_a_regua_das_palavras_da_fonte():
    from motor.etapas import conserto_local as K
    pal = [(298.0, 298.46), (298.46, 299.2)]
    assert K._dentro_de_palavra(pal, 298.9)           # no meio de «Então»
    assert not K._dentro_de_palavra(pal, 298.46)      # no fim de «importante»
    assert not K._dentro_de_palavra(pal, 299.2)
