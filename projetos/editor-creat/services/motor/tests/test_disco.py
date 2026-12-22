"""Disco do volume de dados (09/12/2026): confere antes da etapa pesada, limpa o cache antigo, para com frase clara."""
import json
import os
import pathlib
import time

import pytest

from motor import banco, config, disco

MB = 1 << 20


def _arq(p, n):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\0" * n)


def _usado(dados):
    """Bytes ocupados de verdade: cada inode uma vez (o hardlink do cache de partes não conta duas)."""
    vistos, n = set(), 0
    for f in dados.rglob("*"):
        if f.is_file() and not f.is_symlink():
            st = f.stat()
            if (st.st_dev, st.st_ino) not in vistos:
                vistos.add((st.st_dev, st.st_ino))
                n += st.st_size
    return n


def _disco_falso(monkeypatch, dados, capacidade):
    """livre = capacidade - o que há em <dados> (apagar libera de verdade; o bloco ainda referenciado não)."""
    monkeypatch.setattr(disco, "livre", lambda _d: capacidade - _usado(dados))


def _envelhecer(raiz, s=3600):
    """Tudo em <raiz> com mtime de `s` segundos atrás (pasta recém-mexida não sai na limpeza)."""
    t = time.time() - s
    for f in [*raiz.rglob("*"), raiz]:
        if not f.is_symlink():
            os.utime(f, (t, t))


def _proj(con, pid, versoes, aprovadas=()):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES (?,?,?,?,?)",
                (pid, pid, t, t, json.dumps({"aprovadas": {v: True for v in aprovadas}})))
    for v, est in versoes.items():
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, pid, est, t))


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
    _envelhecer(tmp)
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


# ---------------------------------------------------------------- revisão 09/12: os quatro defeitos
def _impasse(dados):
    """V1 a V3 paradas (reprovada_qa, aprovada_qa, montada; nenhuma aprovada pelo dono) no p1, montagem da V4 na fila;
    V5 aprovada e não entregue; outro projeto com versão reprovada_qa."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _proj(con, "p1", {"v1": "reprovada_qa", "v2": "aprovada_qa", "v3": "montada", "v4": "montando", "v5": "aprovada_qa"},
          aprovadas=("v5",))
    _proj(con, "p2", {"v1": "reprovada_qa"})
    banco.enfileirar(con, "montagem", "p1", "v4")
    tmp = dados / "tmp"
    for v in ("v1", "v2", "v3"):
        _arq(tmp / "montagem" / "p1" / v / "planos.mkv", 8 * MB)
        _arq(tmp / "qa" / "p1" / v / "q.jpg", 2 * MB)
    _arq(tmp / "montagem" / "p1" / "v4" / "planos.mkv", 1 * MB)
    _arq(tmp / "montagem" / "p1" / "v5" / "planos.mkv", 1 * MB)
    _arq(tmp / "montagem" / "p2" / "v1" / "planos.mkv", 5 * MB)
    _envelhecer(tmp)
    return cfg, con


def test_item1_versoes_paradas_do_mesmo_projeto_liberam_a_montagem(dados, monkeypatch):
    cfg, con = _impasse(dados)
    _disco_falso(monkeypatch, dados, _usado(dados) + 2 * MB)
    r = disco.garantir(cfg, "montagem", con, precisa=32 * MB, atual=("p1", "v4"))   # pede os 30 MB das paradas
    assert r["ok"] and r["liberado"] == 30 * MB
    t = dados / "tmp"
    for v in ("v1", "v2", "v3"):
        assert not (t / "montagem/p1" / v).exists() and not (t / "qa/p1" / v).exists()
    assert (t / "montagem/p1/v4").is_dir()                          # a do job atual
    assert (t / "montagem/p1/v5").is_dir()                          # aprovada e não entregue
    assert (t / "montagem/p2/v1").is_dir()                          # parada de OUTRO projeto


def test_item1_sem_atual_as_paradas_continuam_guardadas(dados, monkeypatch):
    cfg, con = _impasse(dados)
    _disco_falso(monkeypatch, dados, _usado(dados) + 2 * MB)
    with pytest.raises(disco.DiscoCheio):
        disco.garantir(cfg, "montagem", con, precisa=32 * MB)
    t = dados / "tmp"
    assert all((t / "montagem/p1" / v).is_dir() and (t / "qa/p1" / v).is_dir() for v in ("v1", "v2", "v3"))
    assert (t / "montagem/p2/v1").is_dir()
    assert disco._situacao(con, "p2", "v1", ("p1", "v4")) == "guarda"
    assert disco._situacao(con, "p1", "v4", ("p1", "v4")) == "guarda"
    assert disco._situacao(con, "p1", "v1", ("p1", "v4")) == "livre"


def test_item1_nunca_saidas_entrada_backup_memoria_nem_link(dados, monkeypatch):
    cfg, con = _impasse(dados)
    protegidos = [dados / "armazenamento/saidas/p1/v1/final.mp4", dados / "armazenamento/saidas/p1/v1/edl.json",
                  dados / "armazenamento/saidas/p1/v1/master_4k.mp4", dados / "armazenamento/entrada/p1/bruto.mp4",
                  dados / "backup/banco.db", dados / "memoria/dono.json"]
    for f in protegidos:
        _arq(f, 1 * MB)
    (dados / "tmp/montagem/p1/v7").symlink_to(dados / "armazenamento/saidas/p1/v1")      # link para o filme: não segue
    (dados / "tmp/qa/p9").symlink_to(dados / "armazenamento/entrada/p1")
    (dados / "tmp/master/p1").mkdir(parents=True)
    (dados / "tmp/master/p1/v8").symlink_to(dados / "backup")
    assert disco.PASTAS_DE_TRABALHO == ("montagem", "qa", "master")
    raiz = (dados / "tmp").resolve()
    for _, vd, _p in disco._candidatos(cfg):
        assert not vd.is_symlink() and not vd.parent.is_symlink()
        rel = vd.resolve().relative_to(raiz).parts
        assert len(rel) == 3 and rel[0] in disco.PASTAS_DE_TRABALHO, vd
    _disco_falso(monkeypatch, dados, _usado(dados))
    with pytest.raises(disco.DiscoCheio):
        disco.garantir(cfg, "montagem", con, precisa=10_000 * MB, atual=("p1", "v4"))
    assert all(f.is_file() for f in protegidos)
    assert not (dados / "tmp/montagem/p1/v1").exists()             # a limpeza rodou de fato


def test_item2_hardlink_do_cache_nao_conta_como_liberado(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _proj(con, "p1", {"v1": "entregue", "v3": "reprovada"})
    tmp = dados / "tmp/montagem/p1"
    _arq(tmp / "v1" / "parte.mkv", 10 * MB)
    (dados / "cache/partes").mkdir(parents=True)
    os.link(tmp / "v1" / "parte.mkv", dados / "cache/partes/parte.mkv")    # o cache de partes segura o bloco
    _arq(tmp / "v3" / "planos.mkv", 10 * MB)
    _envelhecer(dados / "tmp")
    os.utime(tmp / "v1", (time.time() - 7200,) * 2)                        # v1 é a mais antiga: sai primeiro
    _disco_falso(monkeypatch, dados, _usado(dados))
    r = disco.garantir(cfg, "montagem", con, precisa=5 * MB)
    assert r["ok"] and r["liberado"] == 10 * MB                           # só o que o disco ganhou (v3), não 20
    assert not (tmp / "v1").exists() and not (tmp / "v3").exists()        # não parou cedo depois da v1
    # só pasta com hardlink: "liberei 0,0", nunca um número falso
    _arq(tmp / "v1" / "parte2.mkv", 600 * MB // 600)
    os.link(tmp / "v1" / "parte2.mkv", dados / "cache/partes/parte2.mkv")
    _envelhecer(dados / "tmp")
    assert disco.limpar_intermediarios(cfg, con, ate=1 * MB) == 0


def test_item4_recheca_o_banco_antes_de_cada_rmtree_e_pula_pasta_recente(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _proj(con, "p1", {"v1": "reprovada", "v3": "reprovada", "v5": "reprovada"})
    tmp = dados / "tmp/montagem/p1"
    for v in ("v1", "v3", "v5"):
        _arq(tmp / v / "planos.mkv", 4 * MB)
    _envelhecer(dados / "tmp")
    os.utime(tmp / "v1", (time.time() - 9000,) * 2)
    _arq(tmp / "v5" / "novo.mkv", 1 * MB)                                  # alguém escrevendo na v5 agora
    original = disco.shutil.rmtree
    chamadas = []

    def rmtree(d, *a, **k):
        if not chamadas:                                                   # o rmtree demora: chega um "refazer" da v3
            banco.enfileirar(con, "montagem", "p1", "v3")
        chamadas.append(pathlib.Path(d).name)
        return original(d, *a, **k)
    monkeypatch.setattr(disco.shutil, "rmtree", rmtree)
    _disco_falso(monkeypatch, dados, _usado(dados))
    with pytest.raises(disco.DiscoCheio):
        disco.garantir(cfg, "montagem", con, precisa=100 * MB)
    assert chamadas == ["v1"]
    assert (tmp / "v3/planos.mkv").is_file() and (tmp / "v5/novo.mkv").is_file()


def _worker_com_outro(dados, monkeypatch, dono_outro="w2"):
    from motor import worker
    from motor.etapas import carregar_todas
    import motor.etapas as E
    carregar_todas()
    cfg, con = _cenario(dados)
    jid = banco.enfileirar(con, "master", "p2", "v1")
    con.execute("UPDATE jobs SET estado='rodando', dono=?, aluguel_ate=?, tentativas=1 WHERE id=?",
                (dono_outro, time.time() + 300, jid))
    chamou = []
    monkeypatch.setattr(disco, "garantir", lambda *a, **k: (_ for _ in ()).throw(disco.DiscoCheio("montagem", 0, 1 << 30)))
    monkeypatch.setattr(worker, "obter", lambda et: (lambda ctx: chamou.append(et) or {}))
    assert worker.rodar_um(con, cfg, None, "w1", etapas=["montagem"])
    assert chamou == []
    return worker, cfg, con


def test_item3_outro_job_pesado_rodando_volta_para_a_fila_com_atraso(dados, monkeypatch):
    worker, cfg, con = _worker_com_outro(dados, monkeypatch)
    job = con.execute("SELECT * FROM jobs WHERE projeto='p1' AND alvo='v2'").fetchone()
    assert job["estado"] == "rodando" and job["dono"] == worker.DONO_ESPERANDO
    assert job["aluguel_ate"] >= time.time() + worker.ESPERA_DISCO_S - 5 and job["tentativas"] == 0   # tentativa devolvida
    assert con.execute("SELECT estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["estado"] == "montando"
    ev = [dict(x) for x in con.execute("SELECT tipo, mensagem, dados FROM eventos WHERE projeto='p1' ORDER BY id")]
    assert any(e["tipo"] == "etapa_erro" and "esperando espaço: outro filme está montando" in (e["mensagem"] or "")
               and json.loads(e["dados"])["vai_tentar"] is True for e in ev), ev
    assert banco.pegar(con, "w3", ["montagem"]) is None                     # não volta em segundos
    con.execute("UPDATE jobs SET aluguel_ate=? WHERE id=?", (time.time() - 1, job["id"]))
    assert banco.recolher_mortos(con) == []                                 # aluguel vencido não vira "worker morto"
    j = banco.pegar(con, "w3", ["montagem"])
    assert j is not None and j["id"] == job["id"] and j["tentativas"] == 1


def test_item3_sem_outro_rodando_de_verdade_e_definitivo(dados, monkeypatch):
    worker, cfg, con = _worker_com_outro(dados, monkeypatch, dono_outro="esperando-espaco")   # o outro também só espera
    job = con.execute("SELECT estado FROM jobs WHERE projeto='p1' AND alvo='v2'").fetchone()
    assert job["estado"] == "falhou"
    assert con.execute("SELECT estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["estado"] == "erro"


def test_item1_worker_passa_a_versao_do_job(dados, monkeypatch):
    from motor import worker
    from motor.etapas import carregar_todas
    carregar_todas()
    cfg, con = _cenario(dados)
    visto = {}
    monkeypatch.setattr(disco, "garantir", lambda *a, **k: visto.update(k) or {"ok": True})
    monkeypatch.setattr(worker, "obter", lambda et: (lambda ctx: {}))
    monkeypatch.setattr(worker.pipeline, "depois", lambda *a, **k: None)
    assert worker.rodar_um(con, cfg, None, "w1", etapas=["montagem"])
    assert visto.get("atual") == ("p1", "v2")


def test_por_pasta_diz_o_que_ocupa_sem_nome_de_projeto(tmp_path, monkeypatch):
    """22/12: o servidor estava com 2,7 GB livres de 87 e ninguém sabia o que ocupava."""
    import types

    from motor import disco
    monkeypatch.setattr(disco, "GB", 1000)
    for nome, n in (("armazenamento/entrada/p_abc123/bruto.mp4", 90_000), ("cache/planos/a.mkv", 40_000), ("p_segredo/x.bin", 20_000)):
        f = tmp_path / nome
        f.parent.mkdir(parents=True)
        f.write_bytes(b"x" * n)
    r = disco.por_pasta(types.SimpleNamespace(dados=str(tmp_path)))
    assert list(r["pastas_gb"])[:2] == ["armazenamento/entrada", "cache/planos"] and not r["parcial"]
    assert "p_" not in json.dumps(r) and r["pastas_gb"]["outros"] >= 20
