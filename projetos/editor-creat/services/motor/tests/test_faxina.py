"""29/12: a faxina única tira só a mídia das tentativas que não valeram."""
import json

import pytest

from motor import banco, config, faxina

VELHO = "2026-01-01T00:00:00Z"


@pytest.fixture()
def amb(dados):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    raiz = cfg.dados / "armazenamento"

    def projeto(pid, versoes, d=None, criado=VELHO):
        con.execute("INSERT INTO projetos (id,nome,estado,criado,atualizado,dados) VALUES (?,'x','entregue',?,?,?)", (pid, VELHO, VELHO, json.dumps(d or {})))
        for v, est in versoes.items():
            con.execute("INSERT INTO versoes (id,projeto,estado,criado) VALUES (?,?,?,?)", (v, pid, est, criado))
            b = raiz / "saidas" / pid / v
            (b / "stems").mkdir(parents=True)
            (b / "final.mp4").write_bytes(b"f" * 1_500_000)
            (b / "stems" / "voz.wav").write_bytes(b"s" * 1_200_000)
            (b / "edl.json").write_text("{}")
        e = raiz / "entrada" / pid
        e.mkdir(parents=True)
        (e / "g.mp4").write_bytes(b"g" * 2_000_000)

    def com_filme(pid):
        return sorted(p.parent.name for p in (raiz / "saidas" / pid).glob("v*/final.mp4"))
    return cfg, con, raiz, projeto, com_filme


def test_fica_o_que_vale_e_a_receita_de_tudo(amb, monkeypatch, capsys):
    cfg, con, raiz, projeto, com_filme = amb
    projeto("p_abcd1", {"v1": "reprovada_qa", "v2": "entregue", "v3": "tentativa_reprovada", "v4": "reprovada", "v5": "montada", "v6": "reprovada_qa",
                        "v7": "erro", "v8": "reprovada_qa", "v9": "reprovada_qa", "v10": "tentativa_reprovada"}, {"aprovadas": {"v4": 1}, "entregas": {"v1": {}}})
    monkeypatch.setenv("EDITOR_FAXINA", "simular")
    r = faxina.talvez(con, cfg)
    assert r["projetos"]["p_abcd1"]["versoes"] == ["v7", "v6", "v3"] and len(com_filme("p_abcd1")) == 10
    assert faxina.talvez(con, cfg) is None
    monkeypatch.setenv("EDITOR_FAXINA", "apagar")
    faxina.talvez(con, cfg)
    assert com_filme("p_abcd1") == ["v1", "v10", "v2", "v4", "v5", "v8", "v9"]
    assert len(list((raiz / "saidas/p_abcd1").glob("v*/edl.json"))) == 10
    assert (raiz / "entrada/p_abcd1/g.mp4").exists() and not (raiz / "saidas/p_abcd1/v3/stems/voz.wav").exists()
    assert len(json.loads((cfg.dados / "faxina.json").read_text())["apagar"]["arquivos"]) == 6
    assert con.execute("SELECT COUNT(*) n FROM versoes").fetchone()["n"] == 10


def test_projeto_sem_entrega_guarda_o_que_o_dono_ainda_ve(amb):
    cfg, con, _, projeto, com_filme = amb
    projeto("p_abcd2", {"v1": "reprovada_qa", "v2": "reprovada_qa", "v3": "reprovada_qa", "v4": "erro"})
    faxina.rodar(con, cfg, apagar=True)
    assert com_filme("p_abcd2") == ["v3", "v4"]


def test_com_trabalho_na_fila_recente_ou_desligada_nao_mexe(amb, monkeypatch):
    cfg, con, _, projeto, com_filme = amb
    vs = {f"v{i}": "reprovada_qa" for i in range(1, 7)}
    projeto("p_abcd3", vs)
    banco.enfileirar(con, "montagem", "p_abcd3", "v6")
    projeto("p_abcd4", vs, criado=banco.agora_iso())
    monkeypatch.delenv("EDITOR_FAXINA", raising=False)
    assert faxina.talvez(con, cfg) is None
    faxina.rodar(con, cfg, apagar=True)
    assert len(com_filme("p_abcd3")) == 6 and len(com_filme("p_abcd4")) == 6


def test_o_filme_que_ele_mandou_mudar_nao_perde_a_vaga_para_as_seguradas(amb):
    cfg, con, _, projeto, com_filme = amb
    projeto("p_abcd5", {"v1": "reprovada", "v2": "reprovada_qa", "v3": "reprovada_qa"})
    projeto("p_abcd6", {"v1": "reprovada", "v2": "reprovada", "v3": "reprovada", "v4": "entregue"}, {"internas": ["v2", "v3"]})
    faxina.rodar(con, cfg, apagar=True)
    assert "v1" in com_filme("p_abcd5") and {"v1", "v4"} <= set(com_filme("p_abcd6"))
