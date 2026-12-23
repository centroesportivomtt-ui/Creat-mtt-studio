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


def test_pedido_novo_pelo_catalogo_recomeca_o_relogio_da_rodada_parada(dados):
    # 20/12 (prova 13): o recomeço tem de rodar ANTES de marcar_relogio (que transforma a parada em pausa); a prova 13 leu US$ 11,11
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, relogio={"inicio": 1000.0, "pausa_s": 0, "etapas": {}, "parado_em": 5000.0}, voltas_pagas=1)
    agora = time.time()
    PL.depois(con, {"etapa": "catalogo", "projeto": "p1", "alvo": None, "atualizado": agora - 60, "entrada": {}}, {})
    _, d = _estado(con)
    assert d["relogio"]["inicio"] >= agora - 61 and d["relogio"].get("pausa_s") == 0 and PL.VOLTAS_PAGAS not in d
    _projeto(con, pid="p2", relogio={"inicio": 1000.0, "pausa_s": 0, "etapas": {}})
    PL.depois(con, {"etapa": "catalogo", "projeto": "p2", "alvo": None, "atualizado": agora - 60, "entrada": {}}, {})
    _, d2 = _estado(con, "p2")
    assert d2["relogio"]["inicio"] == 1000.0           # rodada andando (sem parada): o relógio segue


def test_tirar_trecho_com_plano_de_rampa_cortado_ao_meio():
    from motor.etapas import conserto_local as CL
    edl = {"duracao": 60.0, "voz": [{"id": f"B{i}", "t0": i * 6.0, "t1": i * 6.0 + 5.5, "bloco": "b1", "texto": "x"} for i in range(10)],
           "blocos": [{"id": "b1", "t0": 0, "t1": 60, "funcao": "desenvolvimento", "intensidade": 1}],
           "planos": [{"id": "P1", "t0": 10.0, "t1": 20.0, "s0": 0.0, "fonte": "C1", "rampa": [[0, 1.0], [1, 2.0]]}], "motion": []}
    ok, porque = CL.pode_tirar(edl, edl["voz"][3])
    assert ok, porque
    CL.tirar_trecho(edl, edl["voz"][3])
    p = edl["planos"][0]
    assert p["rampa"][0] == [0.0, 1.0] and 1.0 < p["rampa"][-1][1] <= 2.0 and abs((p["t1"] - p["t0"]) - 8.0) < 1e-3


def test_rota_le_o_pedido_gravado_inteiro(app_conversa):
    from conversa_util import novo_projeto
    with app_conversa() as c:
        pid = novo_projeto(c)
        assert c.get(f"/v1/projetos/{pid}/pedido").status_code == 404
        texto = "PROVA " + "x" * 600
        assert c.post(f"/v1/projetos/{pid}/pedido", json={"texto": texto, "duracao_alvo": 90, "modo": "ultra"}).status_code == 201
        r = c.get(f"/v1/projetos/{pid}/pedido")
        assert r.status_code == 200 and r.json()["texto"] == texto and r.json()["duracao_alvo"] == 90


def test_trecho_que_tira_a_legenda_do_chip_sobrevive_ao_alinhamento():
    # 21/12 (prova 14, v41-v43): o plano maior que o chip engolia o trecho e a legenda seguia em cima do chip a cada volta
    from motor.etapas.montagem import rostos as RO
    edl = {"duracao": 20.0, "planos": [{"id": "P1", "t0": 0.0, "t1": 12.0, "fonte": "C1", "s0": 0.0},
                                       {"id": "P2", "t0": 12.0, "t1": 20.0, "fonte": "C1", "s0": 12.0}],
           "motion": [{"id": "chip_B2_0", "modelo": "chip", "de": 7.474, "ate": 10.074, "props": {"nome": "CLIENTE", "cargo": "fora de quadro"}}],
           "legendas": {"modelo": "legenda_cinema", "y": 0.74, "y_trechos": [[7.474, 10.074, 0.46]], "palavras": []}}
    RO._alinhar_no_edl(edl, None, 1080, 1920)
    assert edl["legendas"]["y_trechos"][0] == [7.474, 10.074, 0.46]


def test_trecho_estreito_no_meio_do_chip_nao_conta_como_resolvido():
    from motor.etapas import conserto_local as CL
    edl = {"motion": [{"id": "chip_B1_0", "modelo": "chip", "de": 2.4, "ate": 5.0, "props": {}}],
           "legendas": {"modelo": "legenda_cinema", "y": 0.74, "y_trechos": [[3.338, 4.022, 0.46]]}}
    notas = CL.tirar_legenda_do_chip(edl, [{"t": 4.2, "junto": ["chip_B1_0"]}])
    assert notas and [2.4, 5.0, CL.Y_ACIMA_DO_CHIP] in edl["legendas"]["y_trechos"]
    assert CL.tirar_legenda_do_chip(edl, [{"t": 4.2, "junto": ["chip_B1_0"]}]) == []


def test_conserto_com_13_efeitos_cabe_no_contrato():
    # 21/12 (prova 17, v53): o 13º efeito tirava o EDL do contrato e o conserto inteiro sumia calado
    from motor.etapas import conserto_local as CL
    efs = [{"id": f"e{i}", "tipo": "janela_tela" if i < 3 else "texto_objeto", "de": i, "ate": i + 1 + i * 0.1} for i in range(13)]
    edl = {"efeitos": efs, "origem": {"itens_pedido": [{"id": "x", "ref": "e3"}]}}
    notas = CL.caber_no_schema(edl)
    assert len(edl["efeitos"]) == CL.MAX_EFEITOS and len(notas) == 1 and "e4" in notas[0]       # texto mais curto sem item sai


def test_volta_final_chega_na_correcao():
    import pathlib
    import re
    s = pathlib.Path(__file__).parents[1].joinpath("motor/etapas/direcao.py").read_text(encoding="utf-8")
    assert re.search(r'correcao = \{k: entrada\[k\] for k in \([^)]*"repetiu",\s*"volta_final"', s)


def test_legenda_adesivo_segue_a_altura_por_trecho():
    # 21/12 (prova 18): a adesivo ignorava y_trechos (o conserto do chip e o fora-do-rosto não mudavam nada na tela)
    from motor.etapas.montagem import overlay as OV
    edl = {"duracao": 10.0, "motion": [], "legendas": {"modelo": "legenda_adesivo", "y": 0.66, "y_trechos": [[2.4, 5.0, 0.46]],
                                                       "palavras": [[3.0, 3.4, "você"], [3.4, 3.8, "tem"], [7.0, 7.5, "depois"]]}}
    camadas = OV._camadas_legenda(edl)
    assert camadas[0]["props"]["y"] == 0.46 and camadas[-1]["props"]["y"] == 0.66
