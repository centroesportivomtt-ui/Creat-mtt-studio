"""29/12: o editor avisa o dono antes de o disco acabar ou a memória parada virar fatura; nunca mexe em nada."""
import json
import time

import pytest

from motor import avisos_push, banco, config, disco, vigia


@pytest.fixture()
def amb(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p1','teste',?,?,'{}')", (t, t))
    enviados = []
    monkeypatch.setattr(vigia, "_E", {"olhou": -1e9})
    monkeypatch.setattr(vigia, "OLHAR_S", 0.0)
    monkeypatch.setattr(vigia, "memoria_gb", lambda: 0.7)
    monkeypatch.setattr(disco, "estado", lambda c: {"livre_gb": 40.0, "total_gb": 87.6})
    monkeypatch.setattr(avisos_push, "desligado_por_variavel", lambda: False)
    monkeypatch.setattr(avisos_push, "enviar_todos", lambda c, m, topico, dono=None: enviados.append((m, dono)) or {"enviados": 1, "falhas": 0})
    return con, cfg, enviados


def _job(con, estado, ha_s):
    t = time.time() - ha_s
    con.execute("INSERT OR REPLACE INTO jobs (id, etapa, projeto, alvo, estado, criado, atualizado) VALUES ('j1','qa','p1','v1',?,?,?)", (estado, t, t))


def test_tudo_certo_nao_avisa(amb):
    con, cfg, env = amb
    assert vigia.talvez(con, cfg) == [] and env == []


def test_disco_no_fim_avisa_o_dono_uma_vez_por_dia(amb, monkeypatch):
    con, cfg, env = amb
    monkeypatch.setattr(disco, "estado", lambda c: {"livre_gb": 2.3, "total_gb": 87.6})
    assert vigia.talvez(con, cfg) == ["disco"]
    assert env[0][1] == "marcos" and "2,3 de 87,6 GB" in env[0][0]["corpo"]
    assert vigia.talvez(con, cfg) == [] and len(env) == 1
    arq = cfg.dados / "vigia.json"
    arq.write_text(json.dumps({"disco": time.time() - 25 * 3600}))
    assert vigia.talvez(con, cfg) == ["disco"]


@pytest.mark.parametrize("estado,ha_s,avisa", [("rodando", 9999, False), ("pendente", 9999, False), ("feito", 60, False), ("feito", 9999, True)])
def test_memoria_alta_so_e_problema_parado(amb, monkeypatch, estado, ha_s, avisa):
    con, cfg, env = amb
    _job(con, estado, ha_s)
    monkeypatch.setattr(vigia, "memoria_gb", lambda: 18.0)
    assert (vigia.talvez(con, cfg) == ["memoria"]) is avisa


def test_desliga_e_aguenta_arquivo_estragado(amb, monkeypatch):
    con, cfg, env = amb
    monkeypatch.setattr(disco, "estado", lambda c: {"livre_gb": 1.0, "total_gb": 87.6})
    monkeypatch.setenv("EDITOR_VIGIA", "0")
    assert vigia.talvez(con, cfg) == []
    monkeypatch.delenv("EDITOR_VIGIA")
    (cfg.dados / "vigia.json").write_text("{quebrado")
    assert vigia.talvez(con, cfg) == ["disco"]


def test_sem_ninguem_para_receber_insiste_em_uma_hora(amb, monkeypatch):
    con, cfg, env = amb
    monkeypatch.setattr(disco, "estado", lambda c: {"livre_gb": 2.3, "total_gb": 87.6})
    monkeypatch.setattr(avisos_push, "enviar_todos", lambda c, m, topico, dono=None: {"enviados": 0, "falhas": 0})
    assert vigia.talvez(con, cfg) == ["disco"]
    assert vigia.talvez(con, cfg) == []
    agora = time.time()
    monkeypatch.setattr(vigia.time, "time", lambda: agora + 3700)
    assert vigia.talvez(con, cfg) == ["disco"]


def test_inventario_conta_por_projeto_sem_nome_e_sem_apagar(amb):
    import os
    from motor import inventario
    con, cfg, _ = amb
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p_vivo1','Cliente Secreto',?,?,'{}')", (t, t))
    b = cfg.dados / "armazenamento"
    for rel in ("entrada/p_vivo1/a.mp4", "saidas/p_vivo1/v1/f.mp4", "entrada/p_sumiu/b.mp4"):
        (b / rel).parent.mkdir(parents=True, exist_ok=True)
        (b / rel).write_bytes(b"x" * 30_000_000)
    os.link(b / "entrada/p_sumiu/b.mp4", b / "entrada/p_vivo1/b.mp4")
    li = "\n".join(inventario.linhas(cfg, con))
    assert "p_sumiu 0.03 GB (SEM PROJETO NO BANCO)" in li and "saidas/v1 0.03" in li and "dividido com outro 0.03" in li
    assert "Secreto" not in li and "a.mp4" not in li
    assert (b / "entrada/p_sumiu/b.mp4").exists()
