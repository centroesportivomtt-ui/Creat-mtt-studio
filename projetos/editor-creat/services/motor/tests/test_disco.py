"""Disco do volume de dados (09/12/2026): confere antes da etapa pesada, limpa o cache antigo, para com frase clara."""
import json
import os
import time

import pytest

from motor import banco, config, disco

MB = 1 << 20


def _arq(p, n):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\0" * n)


def _disco_falso(monkeypatch, dados, capacidade):
    """livre = capacidade - o que há em <dados> (apagar libera de verdade)."""
    def livre(_d):
        usado = sum(f.stat().st_size for f in dados.rglob("*") if f.is_file())
        return capacidade - usado
    monkeypatch.setattr(disco, "livre", livre)


def _cenario(dados):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES (?,?,?,?,?)",
                ("p1", "Super Kal", t, t, json.dumps({"aprovadas": {"v4": True}})))
    for v, est in (("v1", "entregue"), ("v2", "montando"), ("v3", "reprovada"), ("v4", "montada")):
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, "p1", est, t))
    banco.enfileirar(con, "montagem", "p1", "v2")
    tmp = dados / "tmp"
    for v in ("v1", "v2", "v3", "v4", "v9"):                       # v9: retirada por "limpar versões" (sem linha)
        _arq(tmp / "montagem" / "p1" / v / "planos.mkv", 10 * MB)
    _arq(tmp / "qa" / "p1" / "v1" / "q.jpg", 2 * MB)
    _arq(tmp / "montagem" / "p_apagado" / "v1" / "x.mkv", 5 * MB)  # projeto que não existe mais
    _arq(dados / "armazenamento" / "entrada" / "p1" / "bruto.mp4", 20 * MB)     # original: nunca sai
    _arq(dados / "armazenamento" / "saidas" / "p1" / "v1" / "final.mp4", 8 * MB)  # versão entregue: nunca sai
    velho = time.time() - 30 * 86400
    for i in range(3):
        f = dados / "cache" / "sons_reais" / f"{i}.flac"
        _arq(f, 4 * MB)
        os.utime(f, (velho + i, velho + i))
    return cfg, con


def test_com_espaco_nao_limpa_nada(dados, monkeypatch):
    cfg, con = _cenario(dados)
    _disco_falso(monkeypatch, dados, 10_000 * MB)
    r = disco.garantir(cfg, "montagem", con)
    assert r["ok"] and r["liberado"] == 0 and (dados / "tmp/montagem/p1/v1").is_dir()


def test_limpa_so_intermediario_de_versao_entregue_ou_retirada(dados, monkeypatch):
    cfg, con = _cenario(dados)
    usado = sum(f.stat().st_size for f in dados.rglob("*") if f.is_file())
    _disco_falso(monkeypatch, dados, usado + 1 * MB)              # quase cheio
    r = disco.garantir(cfg, "montagem", con, precisa=40 * MB)
    assert r["ok"] and r["liberado"] >= 37 * MB
    t = dados / "tmp"
    assert not (t / "montagem/p1/v1").exists() and not (t / "qa/p1/v1").exists()      # entregue
    assert not (t / "montagem/p1/v3").exists() and not (t / "montagem/p1/v9").exists()  # reprovada, retirada
    assert not (t / "montagem/p_apagado").joinpath("v1").exists()
    assert (t / "montagem/p1/v2").is_dir()                         # job rodando/pendente: fica
    assert (t / "montagem/p1/v4").is_dir()                         # aprovada e não entregue: fica
    assert (dados / "armazenamento/entrada/p1/bruto.mp4").is_file()
    assert (dados / "armazenamento/saidas/p1/v1/final.mp4").is_file()
    # o intermediário (37 MB) não bastou para 39 MB: saiu só o som mais velho, o resto do cache fica
    assert sorted(f.name for f in (dados / "cache/sons_reais").glob("*.flac")) == ["1.flac", "2.flac"]


def test_sem_espaco_depois_da_limpeza_para_com_frase_clara(dados, monkeypatch):
    cfg, con = _cenario(dados)
    usado = sum(f.stat().st_size for f in dados.rglob("*") if f.is_file())
    _disco_falso(monkeypatch, dados, usado)                        # zero livre
    monkeypatch.setenv("EDITOR_DISCO_MIN_GB_MONTAGEM", "1")
    with pytest.raises(disco.DiscoCheio) as e:
        disco.garantir(cfg, "montagem", con)
    msg = str(e.value)
    assert msg.startswith("disco cheio: liberei 0,0 GB, faltam 1,0 GB"), msg
    assert not list((dados / "cache/sons_reais").glob("*.flac"))   # o cache de sons velho saiu na tentativa
    assert (dados / "armazenamento/entrada/p1/bruto.mp4").is_file() and (dados / "tmp/montagem/p1/v2").is_dir()


def test_worker_para_a_montagem_antes_de_escrever_e_versao_fica_em_erro(dados, monkeypatch):
    from motor import worker
    from motor.etapas import carregar_todas
    carregar_todas()
    cfg, con = _cenario(dados)
    chamou = []
    monkeypatch.setattr(disco, "garantir", lambda *a, **k: (_ for _ in ()).throw(disco.DiscoCheio("montagem", 3 * (1 << 30) // 10, 1 << 30)))
    import motor.etapas as E
    monkeypatch.setattr(E, "obter", lambda et: (lambda ctx: chamou.append(et) or {}))
    monkeypatch.setattr(worker, "obter", E.obter)
    assert worker.rodar_um(con, cfg, None, "w1", etapas=["montagem"])
    assert chamou == []                                            # a etapa nem começou
    job = con.execute("SELECT estado FROM jobs WHERE projeto='p1' AND alvo='v2'").fetchone()
    assert job["estado"] == "falhou"
    assert con.execute("SELECT estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["estado"] == "erro"
    p = con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()
    assert p["estado"] == "erro"
    ev = [dict(x) for x in con.execute("SELECT tipo, mensagem FROM eventos WHERE projeto='p1' ORDER BY id")]
    assert any(e["tipo"] == "etapa_erro" and "disco cheio: liberei 0,3 GB, faltam 1,0 GB" in (e["mensagem"] or "") for e in ev), ev
    assert any("Libere espaço" in (e["mensagem"] or "") for e in ev), ev


def test_saude_mostra_o_disco(dados, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.delenv("MOTOR_TOKEN", raising=False)
    from motor.api.app import criar
    d = TestClient(criar()).get("/v1/saude").json()["disco"]
    assert {"livre_gb", "total_gb", "minimo_montagem_gb", "ok"} <= set(d) and d["minimo_montagem_gb"] == 1.5
