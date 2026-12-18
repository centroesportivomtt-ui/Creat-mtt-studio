"""17/12 (onda 11, ordem do dono: "me entregue uma ferramenta renovada onde possa vender e usar sem medo").

(1) Toda parada "precisa de você" diz O QUE falta, ONDE e o que o editor RECOMENDA, com `pergunta` = {frase, opcoes curtas,
    recomendo}; nada de «quer que eu tente outro caminho?» genérico. O aviso no celular leva a mesma frase.
(2) Cada versão entregue grava o tempo de relógio (do primeiro job da rodada até a entrega, por etapa, sem a espera pelo dono)
    e o custo da rodada (livro de gastos do projeto naquela janela) em projetos.dados["medidas"][versao], e GET /projetos/{pid}
    devolve em cada versão (`medida`).
"""
from __future__ import annotations

import json

import pytest

from motor import avisos_push, banco, config, pipeline
from motor.api import motivos_qa as MQ

ZONA = {"id": "zona_segura", "ok": False, "bloqueia": True, "detalhe": "texto embaixo dos botões",
        "valor": {"pior_t": 12.4, "caixa": [0, 1700, 1080, 1900]}}
PEDIDO = {"id": "pedido_atendido", "ok": False, "bloqueia": True, "detalhe": "NÃO atendido",
          "valor": {"itens": [{"pedido": "p1", "item": "trocar_musica", "texto": "trocar a música", "estado": "nao_atendido"}]}}
FIXA = {"id": "voz_externa", "ok": False, "bloqueia": True,
        "valor": {"achados": [{"tipo": "som_direto", "id": "B2", "t": [8.0, 9.0]}]}}


# ------------------------------------------------------------------ (1) a frase e a pergunta
def test_toda_conferencia_da_tabela_tem_acao_recomendada():
    assert set(MQ.TABELA) <= set(MQ.ACOES)
    for cid, (acao, rotulo) in MQ.ACOES.items():
        assert acao and rotulo and len(rotulo) <= 28, cid          # botão curto


@pytest.mark.parametrize("cid", sorted(MQ.TABELA))
def test_frase_nunca_e_generica(cid):
    """Para qualquer conferência que segure, a frase diz o que é e o que o editor faz; nunca só «tento outro caminho?»."""
    f = MQ.frase_do_que_falta([{"id": cid, "ok": False, "bloqueia": True, "valor": {}}], parou=True)
    assert "quer que eu tente outro caminho" not in f
    assert f.endswith("?") or "entra mudo" in f
    assert MQ.acao_recomendada(cid) in f or cid in ("fala_cortada", "voz_externa", "quadros_pretos", "pedido_atendido",
                                                     "tom_sala_sem_voz", "legenda_x_fala")


def test_frase_generica_diz_onde_e_o_que_recomenda():
    f = MQ.frase_do_que_falta([ZONA], parou=True)
    assert f == ("um texto fica embaixo dos botões do Instagram, fora da área segura (em 12 s): "
                 "subo o texto para dentro da área segura?")


def test_frase_do_pedido_atendido_nomeia_o_item():
    f = MQ.frase_do_que_falta([PEDIDO], parou=True)
    assert "«trocar a música»" in f and f.endswith("refaço a versão para cumprir esse item?")


def test_pergunta_tem_opcoes_curtas_e_recomendacao():
    p = MQ.pergunta_do_que_falta([ZONA, PEDIDO], parou=True)
    assert p["frase"].endswith("(e mais 1 ponto)?")
    assert [o["id"] for o in p["opcoes"]] == ["sim", "outro_caminho", "eu_olho"]
    assert p["opcoes"][0]["rotulo"] == "Suba o texto" and p["recomendo"] == "sim" and p["checagem"] == "zona_segura"


def test_pergunta_da_regra_fixa_e_do_edl_externo():
    p = MQ.pergunta_do_que_falta([FIXA], parou=True)
    assert p["opcoes"][0] == {"id": "sim", "rotulo": "Monte com o apoio mudo"} and "entra mudo" in p["frase"]
    e = MQ.pergunta_do_que_falta([ZONA], externo=True)
    assert e["opcoes"] == [{"id": "mandar_edl", "rotulo": "Mando o EDL corrigido"}] and e["recomendo"] == "mandar_edl"


# ------------------------------------------------------------------ banco de teste
@pytest.fixture()
def con(dados):
    cfg = config.carregar()
    k = banco.conectar(cfg.banco)
    agora = banco.agora_iso()
    k.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES (?,?,?,?,?,?)",
              ("p1", "Super Kal - Reel", "conferindo", agora, agora, "{}"))
    yield k
    k.close()


@pytest.fixture()
def avisos(monkeypatch):
    feitos = []
    monkeypatch.setattr(avisos_push, "avisar", lambda cfg, pid, tipo, **kw: feitos.append((tipo, kw)) or True)
    return feitos


def _dados(k) -> dict:
    return json.loads(k.execute("SELECT dados FROM projetos WHERE id='p1'").fetchone()["dados"])


def _gravar(k, d: dict) -> None:
    k.execute("UPDATE projetos SET dados=? WHERE id='p1'", (json.dumps(d),))


def test_teto_da_tentativa_interna_grava_pergunta_e_avisa_com_a_frase(con, avisos):
    # 18/12 (prova 9): a volta final grátis já foi usada nesta rodada; sem ela, a rodada para e pergunta
    _gravar(con, {"internas": ["v3"], "correcoes_auto": 2, pipeline.PORTAO_AUTO: 4, pipeline.VOLTA_FINAL: "v2"})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','montada',?)", (banco.agora_iso(),))
    pipeline.reprovou(con, {"projeto": "p1", "alvo": "v3"}, {"checagens": [ZONA]}, onde="qa")
    d = _dados(con)
    pv = d["precisa_de_voce"]
    assert pv["frase"].startswith("Parei antes de gastar mais: um texto fica embaixo")
    assert pv["pergunta"]["opcoes"][0]["rotulo"] == "Suba o texto" and pv["pergunta"]["frase"] == pv["falta"]
    assert avisos == [("precisa", {"estado": "reprovado_qa", "motivo": pv["falta"]})]


def test_versao_visivel_que_para_tambem_diz_o_que_falta(con, avisos):
    _gravar(con, {"correcoes_auto": 2, pipeline.PORTAO_AUTO: 4})
    pipeline.reprovou(con, {"projeto": "p1", "alvo": "v2"}, {"checagens": [ZONA]}, onde="qa")
    pv = _dados(con)["precisa_de_voce"]
    assert "Precisa de olho humano. O que falta: um texto fica embaixo" in pv["frase"]
    assert pv["pergunta"]["recomendo"] == "sim" and avisos[0][1]["motivo"] == pv["falta"]


def test_direcao_sem_versao_nova_em_tentativa_interna_usa_a_pergunta_do_laco(con, avisos):
    _gravar(con, {"internas": ["v4"], "laco": {"falta_parado": "x falta: faço y?",
                                                "pergunta_parado": MQ.pergunta_do_que_falta([ZONA])}})
    pipeline.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None},
                    {"sem_versao": True, "de": "v4", "motivo": "a correção desfaria o pedido"})
    pv = _dados(con)["precisa_de_voce"]
    assert pv["falta"] == "x falta: faço y?" and pv["pergunta"]["checagem"] == "zona_segura"


def test_direcao_sem_versao_sem_laco_explica_o_porque(con, avisos):
    _gravar(con, {"internas": ["v4"]})
    pipeline.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None},
                    {"sem_versao": True, "de": "v4", "motivo": "a direção nova é igual à v4"})
    pv = _dados(con)["precisa_de_voce"]
    assert "daria o mesmo filme (a direção nova é igual à v4)" in pv["falta"] and "recomendo" in pv["falta"]
    assert [o["id"] for o in pv["pergunta"]["opcoes"]] == ["sim", "eu_olho"]


def test_direcao_sem_versao_visivel_ganha_pergunta(con, avisos):
    pipeline.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None}, {"sem_versao": True, "de": "v1", "motivo": "igual"})
    est = con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"]
    pv = _dados(con)["precisa_de_voce"]
    assert est == "reprovado_qa" and pv["frase"].startswith("A direção nova saiu igual à versão anterior (igual)")
    assert pv["pergunta"]["opcoes"][0]["id"] == "sim" and avisos[0][1]["motivo"] == pv["frase"]


def test_edl_externo_pergunta_so_mandar_de_novo(con, avisos):
    _gravar(con, {"internas": ["v5"]})
    pipeline.reprovou(con, {"projeto": "p1", "alvo": "v5"}, {"checagens": [ZONA], "edl_externo": {"de": None}}, onde="qa")
    assert _dados(con)["precisa_de_voce"]["pergunta"]["recomendo"] == "mandar_edl"


# ------------------------------------------------------------------ (2) tempo e custo por versão entregue
def test_relogio_soma_etapas_e_tira_a_espera_pelo_dono(dados):
    d: dict = {}
    pipeline.marcar_relogio(d, {"etapa": "ingest", "atualizado": 1000.0}, agora=1010.0)
    pipeline.marcar_relogio(d, {"etapa": "direcao", "atualizado": 1010.0}, agora=1100.0)
    pipeline.parar_relogio(d, agora=1100.0)                        # parou esperando o dono por 1 h
    pipeline.marcar_relogio(d, {"etapa": "direcao", "atualizado": 4700.0}, agora=4760.0)
    pipeline.marcar_relogio(d, {"etapa": "entrega", "atualizado": 4760.0}, agora=4800.0)
    med = pipeline.fechar_relogio(d, "p1", "v2", cfg=config.carregar(), agora=4800.0)
    assert med["pausa_s"] == 3600.0 and med["tempo_s"] == 200.0 and med["tempo_min"] == 3.3
    assert med["etapas"]["direcao"] == {"s": 150.0, "vezes": 2} and med["etapas"]["ingest"]["s"] == 10.0
    assert d["medidas"]["v2"] is med and d["relogio"]["fechado"]
    # a próxima rodada começa do zero
    pipeline.marcar_relogio(d, {"etapa": "direcao", "atualizado": 9000.0}, agora=9030.0)
    assert d["relogio"]["inicio"] == 9000.0 and d["relogio"]["etapas"] == {"direcao": {"s": 30.0, "vezes": 1}}


def test_custo_da_rodada_soma_so_o_projeto_na_janela(dados):
    import time
    cfg = config.carregar()
    from motor.cerebro import gastos
    t0 = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
    gastos.registrar(cfg, "direcao", {"custo_usd": 0.42}, projeto="p1", versao="v2", quando=iso(t0 + 10))
    gastos.registrar(cfg, "olho_ia", {"custo_usd": 0.08}, projeto="p1", quando=iso(t0 + 20))
    gastos.registrar(cfg, "direcao", {"custo_usd": 9.0}, projeto="outro", quando=iso(t0 + 20))
    gastos.registrar(cfg, "direcao", {"custo_usd": 5.0}, projeto="p1", quando=iso(t0 - 4000))     # rodada anterior
    c = pipeline.custo_da_rodada(cfg, "p1", t0, t0 + 60)
    assert c["custo_usd"] == 0.5 and c["chamadas"] == 2 and c["por_tipo"] == {"direcao": 0.42, "olho_ia": 0.08}
    assert "ElevenLabs" in c["fora"]


def test_entrega_grava_medida_na_versao_e_a_rota_devolve(con, avisos, monkeypatch):
    import time
    t = time.time()
    pipeline.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None, "atualizado": t - 300},
                    {"versao": "v1", "cerebro": "claude"})
    pipeline.depois(con, {"etapa": "entrega", "projeto": "p1", "alvo": "v1", "atualizado": t - 5}, {})
    med = _dados(con)["medidas"]["v1"]
    assert 290 <= med["tempo_s"] <= 400 and set(med["etapas"]) == {"direcao", "entrega"}
    assert med["custo_usd"] == 0.0 and med["chamadas"] == 0
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v1','p1','entregue',?)", (banco.agora_iso(),))
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOTOR_TOKEN", "tok-onda11")
    from motor.api.app import criar
    cli = TestClient(criar())
    cli.headers.update({"Authorization": "Bearer tok-onda11"})
    # a versão já não é interna (a entrega libera): some de "internas" para a rota mostrar
    d = _dados(con)
    d["internas"] = []
    _gravar(con, d)
    p = cli.get("/v1/projetos/p1").json()
    v = next(x for x in p["versoes"] if x["id"] == "v1")
    assert v["medida"]["tempo_s"] == med["tempo_s"] and v["medida"]["custo_usd"] == 0.0


def test_dropbox_depois_da_entrega_nao_mexe_no_relogio(con, avisos):
    d = {"relogio": {"inicio": 1.0, "pausa_s": 0, "etapas": {}, "fechado": True}}
    _gravar(con, d)
    pipeline.depois(con, {"etapa": "dropbox", "projeto": "p1", "alvo": "v1", "atualizado": 5.0}, {})
    assert _dados(con)["relogio"] == d["relogio"]


def test_pergunta_leva_as_chaves_que_a_tela_nova_le():
    """Revisão da onda 11: a tela nova lê `pergunta.pergunta` (o texto) e `pergunta.sim` (o botão que responde na conversa)."""
    p = MQ.pergunta_do_que_falta([ZONA], parou=True)
    assert p["pergunta"] == p["frase"] and p["sim"] == "Suba o texto"
    e = MQ.pergunta_do_que_falta([ZONA], externo=True)
    assert "sim" not in e and e["pergunta"] == e["frase"]
    s = MQ.pergunta_simples("a direção saiu igual")
    assert s["sim"] == "Tente outro caminho"


def test_no_teto_a_primeira_parada_sem_fala_vira_volta_final_gratis(con, avisos):
    """18/12 (prova 9): antes de perguntar, uma volta final só com o conserto grátis."""
    _gravar(con, {"internas": ["v3"], "correcoes_auto": 2, pipeline.PORTAO_AUTO: 4})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','montada',?)", (banco.agora_iso(),))
    pipeline.reprovou(con, {"projeto": "p1", "alvo": "v3"}, {"checagens": [ZONA]}, onde="qa")
    d = _dados(con)
    assert "precisa_de_voce" not in d and d[pipeline.VOLTA_FINAL] == "v3"
    job = con.execute("SELECT entrada FROM jobs WHERE projeto='p1' AND etapa='direcao' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert job is not None and '"volta_final": true' in job[0]
