"""19/12 (prova 12, pedido da produção): teto duro por filme. A prova 12 levou 1 h 13 e US$ 8,73 porque cada defeito novo virava
uma volta do diretor pago. Agora: depois da direção inicial, o diretor pago volta no máximo 1 vez, e com o filme em US$ 4 ou
mais nada pago a mais. No teto, a correção vira a volta final grátis; o que segurar depois dela para, sem gastar."""
from __future__ import annotations

import json
import time

from conversa_util import app_conversa  # noqa: F401
from motor import banco, config, pipeline as PL
from test_onda7_portao import _estado, _projeto


def _saida(*ids):
    return {"checagens": [{"id": i, "ok": False, "bloqueia": True} for i in ids]}


def test_teto_por_voltas_pagas(dados):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    assert PL.teto_do_filme(cfg, con, "p1") is None
    _projeto(con, pid="p2", voltas_pagas=1)
    assert "voltou 1 vez" in PL.teto_do_filme(cfg, con, "p2")


def test_teto_por_custo(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    agora = time.time()
    _projeto(con, relogio={"inicio": agora - 600, "pausa_s": 0, "etapas": {}})
    monkeypatch.setattr(PL, "custo_da_rodada", lambda *a, **k: {"custo_usd": 4.2})
    assert "4,20" in PL.teto_do_filme(cfg, con, "p1", agora=agora)
    monkeypatch.setattr(PL, "custo_da_rodada", lambda *a, **k: {"custo_usd": 3.1})
    assert PL.teto_do_filme(cfg, con, "p1", agora=agora) is None


def test_so_a_correcao_paga_conta_e_a_rodada_nova_zera():
    d = {}
    assert not PL.contar_volta_paga(d, {"entrada": {}}, {"versao": "v1", "custo_usd": 1.2})              # direção inicial
    assert not PL.contar_volta_paga(d, {"entrada": {"corrigir_qa": {}}}, {"versao": "v2", "custo_usd": 0.0})   # conserto grátis
    assert PL.contar_volta_paga(d, {"entrada": {"corrigir_qa": {}}}, {"versao": "v3", "custo_usd": 1.4})
    assert d[PL.VOLTAS_PAGAS] == 1
    PL._fechar_rodada(d)
    assert PL.VOLTAS_PAGAS not in d


def test_no_teto_a_correcao_vira_a_volta_final_gratis(dados):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, internas=["v3"], voltas_pagas=1)
    cq = _saida("estab_borda", "pedido_atendido")
    PL.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None, "entrada": {"corrigir_qa": cq}},
              {"versao": None, "sem_versao": True, "teto": True, "de": "v3", "corrigir_qa": cq, "motivo": "teto"})
    est, d = _estado(con)
    assert est == "dirigindo" and d[PL.VOLTA_FINAL] == "v3"
    job = con.execute("SELECT entrada FROM jobs WHERE projeto='p1' AND etapa='direcao'").fetchone()
    assert json.loads(job["entrada"])["volta_final"] is True


def test_no_teto_com_fala_barrando_para_sem_gastar(dados):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, internas=["v3"], voltas_pagas=1)
    cq = _saida("fala_cortada")
    PL.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None, "entrada": {"corrigir_qa": cq}},
              {"versao": None, "sem_versao": True, "teto": True, "de": "v3", "corrigir_qa": cq, "motivo": "teto"})
    est, d = _estado(con)
    assert est == "reprovado_qa" and d.get("precisa_de_voce")
    assert con.execute("SELECT COUNT(*) FROM jobs WHERE projeto='p1' AND etapa='direcao'").fetchone()[0] == 0


def test_rota_revoga_o_pedido_sem_apagar_o_historico(app_conversa):
    from conversa_util import con as _con, novo_projeto
    from motor import pedido as PED
    pedidos = [{"id": "pd1", "texto": "Voltar a logo", "itens": [{"id": "com_logo", "tipo": "restricao", "estado": "atendido"}]}]
    with app_conversa() as c:
        pid = novo_projeto(c, estado="reprovado_qa", dados={"pedidos": pedidos})
        assert c.post(f"/v1/projetos/{pid}/pedidos/pd9/revogar").status_code == 404
        assert c.post(f"/v1/projetos/{pid}/pedidos/x;1/revogar").status_code in (404, 422)
        r = c.post(f"/v1/projetos/{pid}/pedidos/pd1/revogar")
        assert r.status_code == 200 and r.json() == {"revogado": "pd1", "vivos": []}
        k = _con()
        try:
            d = json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"])
        finally:
            k.close()
        assert d["pedidos"][0]["estado"] == "revogado" and PED.vivos(d) == [] and PED.restricoes(PED.vivos(d)) == []


def test_pedido_novo_pelo_catalogo_recomeca_o_relogio_da_rodada_parada():
    d = {"relogio": {"inicio": 1000.0, "pausa_s": 0, "etapas": {}, "parado_em": 5000.0}, PL.VOLTAS_PAGAS: 1}
    PL._rodada_nova(d, {"etapa": "catalogo", "atualizado": 9000.0})
    assert d["relogio"]["inicio"] >= 9000.0 and PL.VOLTAS_PAGAS not in d
    vivo = {"relogio": {"inicio": 1000.0, "pausa_s": 0, "etapas": {}}}
    PL._rodada_nova(vivo, {"etapa": "catalogo", "atualizado": 9000.0})
    assert vivo["relogio"]["inicio"] == 1000.0           # rodada andando (sem parada): o relógio segue


def test_rota_le_o_pedido_gravado_inteiro(app_conversa):
    from conversa_util import novo_projeto
    with app_conversa() as c:
        pid = novo_projeto(c)
        assert c.get(f"/v1/projetos/{pid}/pedido").status_code == 404
        texto = "PROVA " + "x" * 600
        assert c.post(f"/v1/projetos/{pid}/pedido", json={"texto": texto, "duracao_alvo": 90, "modo": "ultra"}).status_code == 201
        r = c.get(f"/v1/projetos/{pid}/pedido")
        assert r.status_code == 200 and r.json()["texto"] == texto and r.json()["duracao_alvo"] == 90
