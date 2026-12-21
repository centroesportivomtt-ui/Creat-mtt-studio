"""21/12 (Super Kal do dia, v1): o filme parou perguntando por 0,3 s da própria voz do locutor, e o teto contava a leitura do material."""
import copy
import time

from motor import banco, config
from motor import pipeline as PL
from motor.etapas import conserto_local as CL
from motor.etapas.qa import voz_externa as VE

A = {"id": "B4.0.0", "tipo": "voz", "fonte": "C02", "regua": "nivel_tom", "t": [21.88, 22.16], "s": [123.87, 124.19],
     "motivo": "longe do microfone", "medida": "-25 dB contra -16 dB da fala", "razao_tom": 1.074}


def test_mesma_pessoa_falando_mais_baixo():
    assert VE.mesma_pessoa_mais_baixo(A)
    assert not VE.mesma_pessoa_mais_baixo({**A, "razao_tom": 1.3})            # outro tom: outra pessoa
    assert not VE.mesma_pessoa_mais_baixo({**A, "s": [123.0, 124.19]})        # longo demais para ser um fim de palavra
    assert not VE.mesma_pessoa_mais_baixo({k: v for k, v in A.items() if k != "razao_tom"})


def test_teto_nao_conta_a_leitura_do_material(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t, agora = banco.agora_iso(), time.time()
    import json
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p1','k',?,?,?)",
                (t, t, json.dumps({"relogio": {"inicio": agora - 600, "pausa_s": 0, "etapas": {}}})))
    monkeypatch.setattr(PL, "custo_da_rodada", lambda *a, **k: {"custo_usd": 6.76, "por_tipo": {"visao_leve": 4.33, "conversa": 0.07, "direcao": 1.9, "critico": 0.46}})
    assert PL.teto_do_filme(cfg, con, "p1", agora=agora) is None
    monkeypatch.setattr(PL, "custo_da_rodada", lambda *a, **k: {"custo_usd": 9.0, "por_tipo": {"visao_leve": 4.33, "direcao": 4.67}})
    assert "4,67" in PL.teto_do_filme(cfg, con, "p1", agora=agora)


def _checagem(cid):
    return {"id": cid, "ok": False, "bloqueia": True, **({"valor": {"achados": [A]}} if cid == "voz_externa" else {})}


def test_fala_com_defeito_tambem_tem_volta_final():
    assert PL.volta_final_cabe({}, {"checagens": [_checagem("voz_externa"), _checagem("legenda_palavras"), _checagem("cobertura_sintonia")]})
    assert not PL.volta_final_cabe({}, {"checagens": [_checagem("frase_repetida")]})
    apoio = {**_checagem("voz_externa"), "valor": {"achados": [{**A, "tipo": "som_direto"}]}}
    assert not PL.volta_final_cabe({}, {"checagens": [apoio]})                          # apoio com conversa: regra fixa, não é fala
    assert not PL.volta_final_cabe({PL.VOLTA_FINAL: "v1"}, {"checagens": [_checagem("voz_externa")]})      # uma vez só


def _edl(final=True):
    voz = [{"id": f"B{k}.0.0", "bloco": f"B{k}", "fonte": "C02", "fala": f"F{k}", "s0": 10.0 * k, "s1": 10.0 * k + 4, "t0": 4.0 * (k - 1),
            "t1": 4.0 * k, "vel": 1.0, "texto": f"fala {k} boa"} for k in range(1, 9)]
    return {"duracao": 32.0, "voz": voz, "motion": [], "efeitos": [], "origem": {CL.VOLTA_FINAL_ORIGEM: True} if final else {}, "qa": {},
            "blocos": [{"id": f"B{k}", "funcao": "contexto", "t0": 4.0 * (k - 1), "t1": 4.0 * k} for k in range(1, 9)],
            "planos": [{"id": f"P{k}", "fonte": "C02", "s0": 10.0 * k, "t0": 4.0 * (k - 1), "t1": 4.0 * k, "vel": 1.0} for k in range(1, 9)]}


def test_na_volta_final_a_fala_com_voz_de_fora_sai_sozinha():
    qa = {"checagens": [{**_checagem("voz_externa"), "valor": {"achados": [{**A, "id": "B4.0.0"}]}}]}
    novo, feitos, resto = CL.consertar(copy.deepcopy(_edl()), qa)
    assert not resto and "B4.0.0" not in [v["id"] for v in novo["voz"]] and novo["duracao"] == 28.0
    assert any("voz de outra pessoa" in r for r in novo["qa"]["riscos"])
    _, feitos, resto = CL.consertar(copy.deepcopy(_edl(final=False)), qa)              # antes da última volta: o diretor troca o trecho
    assert resto == ["voz_externa"]
    qa["checagens"][0]["valor"]["achados"][0]["id"] = "B1.0.0"                          # o gancho nunca sai: aí sim pergunta
    _, feitos, resto = CL.consertar(copy.deepcopy(_edl()), qa)
    assert resto == ["voz_externa"] and not feitos


def test_a_legenda_nunca_escreve_palavra_que_nao_existe():
    from motor.etapas.qa import legenda_palavras as LP
    assert not LP.escrevivel("crâmica", {}, set(), "creme") and LP.escrevivel("rapaziada", {}, set(), "rapaziara")
    assert LP.escrevivel("crâmica", {"cramica": [("C1", 3.0, 0.97)]}, set())       # a análise ouviu com certeza em outro ponto
    assert LP.escrevivel("Marilan", {}, {"marilan"}) and LP.escrevivel("tempo", {}, set())
