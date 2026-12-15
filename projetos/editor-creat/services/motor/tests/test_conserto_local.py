"""Conserto cirúrgico depois da conferência (28/11, Bastidores creat de 21 vídeos): com dados REAIS da V12 e com som sintético."""
import json
import pathlib

import validar
from motor.etapas import conserto_local as CL
from motor.etapas.qa import cobertura_sintonia as CS

DADOS = pathlib.Path(__file__).parent / "dados"


def _dado(nome: str):
    """Dado real da V12 (Bastidores, 21 vídeos). Fica fora do git (dados/ no .gitignore): num checkout limpo o teste pula,
    com o motivo, em vez de quebrar com FileNotFoundError (revisão 03/12)."""
    import pytest
    f = DADOS / nome
    if not f.is_file():
        pytest.skip(f"sem tests/dados/{nome}: dado real da V12 fora do git (.gitignore dados/); roda onde o arquivo existe")
    return json.loads(f.read_text(encoding="utf-8"))


def _real():
    return _dado("bastidor21_v12_edl.json"), _dado("bastidor21_v12_qa.json")


def test_cobertura_real_da_v12_o_apoio_fica():
    """15/12 (onda 3): o conserto rápido não troca mais o apoio pelo plano de quem fala (antes: "volta para quem fala" 8x).
    Só o take da própria fala deslocado é ressincronizado; o resto da cobertura vai para o diretor. Nenhum plano some."""
    edl, qa = _real()
    reprovados = [c for c in qa["checagens"] if c["id"] == "cobertura_sintonia"][0]["valor"]["reprovados"]
    assert len(reprovados) == 8
    novo, feitos, restantes = CL.consertar(edl, qa)               # sem fontes: a fala cortada fica para a direção
    assert not [f for f in feitos if "volta para quem fala" in f]
    assert "fala_cortada" in restantes and ("cobertura_sintonia" in restantes or all("volta para a sincronia" in f for f in feitos if f.startswith("P")))
    assert {p["id"] for p in novo["planos"]} == {p["id"] for p in edl["planos"]}, "nenhum plano de apoio troca nem some"
    assert novo["legendas"]["y"] == 0.65 and edl["legendas"]["y"] == 0.62 and any(f.startswith("legendas:") for f in feitos)
    assert validar.erros("edl", novo) == []
    assert novo["voz"] == edl["voz"] and novo["legendas"]["palavras"] == edl["legendas"]["palavras"] and novo["trilha"] == edl["trilha"]   # o resto não mexe


def test_conserto_nao_altera_o_edl_de_entrada():
    edl, qa = _real()
    copia = json.dumps(edl, sort_keys=True)
    CL.consertar(edl, qa)
    assert json.dumps(edl, sort_keys=True) == copia


def test_so_o_trecho_troca_o_resto_do_plano_continua_alinhado():
    """A troca no lugar (consertar_cobertura) continua existindo para quem pedir de propósito; 15/12: `consertar` não a chama."""
    edl, qa = _real()
    p00 = next(p for p in edl["planos"] if p["id"] == "P00")
    reprovados = [c for c in qa["checagens"] if c["id"] == "cobertura_sintonia"][0]["valor"]["reprovados"]
    novo = json.loads(json.dumps(edl))
    CL.consertar_cobertura(novo, reprovados)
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


def test_voz_externa_no_som_direto_nao_silencia_o_som_do_lugar():
    """15/12 (onda 3): antes o conserto silenciava o som direto do plano de apoio; agora o som do lugar fica e o diretor decide."""
    edl, qa = _real()
    p = next(x for x in edl["planos"] if x["id"] == "P03")
    p["som_direto_db"] = -20
    qa2 = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True,
                          "valor": {"achados": [{"id": "P03", "tipo": "som_direto"}]}}]}
    novo, feitos, restantes = CL.consertar(edl, qa2)
    assert restantes == ["voz_externa"] and feitos == [] and next(x for x in novo["planos"] if x["id"] == "P03")["som_direto_db"] == -20


def test_som_direto_alem_do_fim_da_gravacao_sai_no_conserto_local():
    """09/12 (teste do modo ULTRA no ar): "o áudio da fonte tem 6,68 s e o som direto vai até 10,21 s" ficava sem conserto e a
    versão reprovava em toda tentativa. O som direto do plano que passa do fim da gravação sai; voz de fora sem conserto continua."""
    edl, _ = _real()
    p = next(x for x in edl["planos"] if x["id"] == "P03")
    p["som_direto_db"] = -20
    nv = {"id": "P03", "tipo": "som_direto", "motivo": "o áudio da fonte tem 6.68 s e o som direto vai até 10.21 s"}
    qa2 = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True, "valor": {"achados": [], "nao_verificados": [nv]}}]}
    novo, feitos, restantes = CL.consertar(edl, qa2)
    assert restantes == [] and next(x for x in novo["planos"] if x["id"] == "P03")["som_direto_db"] is None
    assert any("a gravação acaba antes" in f for f in feitos)
    # peça de voz que não se ouve na fonte continua sem conserto local (o diretor assume)
    qa3 = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True,
                          "valor": {"achados": [], "nao_verificados": [nv, {"id": "V9", "tipo": "voz", "motivo": "sem fala que se ouça"}]}}]}
    assert CL.consertar(edl, qa3)[2] == ["voz_externa"]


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


def test_novo_tom_sala_sai_de_cima_da_fala(monkeypatch):
    """29/11 (V36): o tom de sala foi tirado de um trecho com fala. Procura pausa sem palavra e fora das peças usadas."""
    from motor.etapas import conserto_local as K
    from motor.etapas.montagem import cortes as C
    monkeypatch.setattr(C, "palavras", lambda fontes, fid: [(0.0, 1.0, "a"), (1.2, 2.0, "b"), (9.0, 9.5, "c")])
    edl = {"tom_sala": {"fonte": "C1", "s0": 1.2, "s1": 3.2, "db": -48}, "fontes": {"C1": {}},
           "voz": [{"fonte": "C1", "s0": 0.0, "s1": 2.0}]}
    novo = K._novo_tom_sala(edl, object())
    assert novo["fonte"] == "C1" and 2.4 <= novo["s0"] and novo["s1"] <= 8.6 and round(novo["s1"] - novo["s0"], 2) == 2.0


def test_limpar_legenda_tira_palavra_fora_da_voz():
    from motor.etapas import conserto_local as K
    edl = {"voz": [{"t0": 0.0, "t1": 2.0}, {"t0": 3.0, "t1": 4.0}], "legendas": {"palavras": [[0.1, 0.4, "a", 0], [2.2, 2.6, "x", 0], [3.1, 3.4, "b", 0]]}}
    K._limpar_legenda(edl)
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["a", "b"]


def test_recuo_longo_acha_pausa_anterior(monkeypatch):
    from motor import audio_fala as AF
    from motor.etapas import conserto_local as K
    monkeypatch.setattr(AF, "corte_final_ok", lambda env, t: (abs(t - 5.0) < 1e-6, "x"))
    pal = [(3.0, 5.0), (5.0, 9.0)]
    assert K._recuo_longo({}, 9.5, pal, 0.0) == 5.0
    assert K._recuo_longo({}, 9.5, [(3.0, 5.2)], 0.0) is None


def test_zona_segura_sobe_a_legenda_em_vez_de_descer():
    from motor.etapas import conserto_local as K
    edl = {"legendas": {"y": 0.70}, "planos": [], "voz": []}
    qa = {"checagens": [{"id": "zona_segura", "ok": False, "bloqueia": True, "valor": {}}, {"id": "legenda_sobre_rosto", "ok": False, "bloqueia": False}]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert novo["legendas"]["y"] == 0.67 and restantes == [] and any("sobem" in f for f in feitos)
