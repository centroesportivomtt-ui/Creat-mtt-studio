import json
import pytest
from motor import apagar, banco, config


def _montar(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path))
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id,nome,estado,criado,atualizado,dados) VALUES ('p_abcd1','x','pronto','a','a','{}')")
    for v in ("v1", "v2", "v3"):
        con.execute("INSERT INTO versoes (id,projeto,estado,criado) VALUES (?,?,?,?)", (v, "p_abcd1", "entregue", "a"))
    con.commit()
    return cfg, con


def test_recusa_manter_inexistente(tmp_path, monkeypatch):
    cfg, con = _montar(tmp_path, monkeypatch)
    with pytest.raises(apagar.Recusa):
        apagar.limpar_versoes(cfg, "p_abcd1", ["v9"])


def test_simular_nao_apaga(tmp_path, monkeypatch):
    cfg, con = _montar(tmp_path, monkeypatch)
    r = apagar.limpar_versoes(cfg, "p_abcd1", ["v3"], simular=True)
    assert r["versoes"] == ["v1", "v2"] and r["mantidas"] == ["v3"]
    assert con.execute("SELECT COUNT(*) n FROM versoes").fetchone()["n"] == 3


def test_apaga_so_as_outras(tmp_path, monkeypatch):
    cfg, con = _montar(tmp_path, monkeypatch)
    r = apagar.limpar_versoes(cfg, "p_abcd1", ["v3"])
    assert [x["id"] for x in con.execute("SELECT id FROM versoes").fetchall()] == ["v3"]
    assert r["restos"] == [] or isinstance(r["restos"], list)


def test_recusa_com_job_rodando(tmp_path, monkeypatch):
    cfg, con = _montar(tmp_path, monkeypatch)
    banco.enfileirar(con, "montagem", "p_abcd1", "v3")
    with pytest.raises(apagar.Recusa):
        apagar.limpar_versoes(cfg, "p_abcd1", ["v3"])
