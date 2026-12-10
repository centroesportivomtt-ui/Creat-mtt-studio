"""10/12 (p_03f1398673): o dono parou o projeto e cada deploy reabriu a esteira sozinho.

O reconciliador do start do worker reaplicava o 'depois' da direção já descartada (montagem v9, conferência, conserto v10),
6 vezes por subida (uma por worker). E um job parado a pedido que terminava em exceção saía como erro; no erro definitivo,
o projeto ia para 'erro' e o celular do dono recebia aviso de erro.
"""
import json

import pytest

from motor import banco, config, pipeline
from motor.etapas import ErroDefinitivo


@pytest.fixture()
def con(dados):
    c = banco.conectar(config.carregar().banco)
    yield c
    c.close()


def _projeto(con, pid="p1", estado="montando"):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, tipo_video, criado, atualizado, dados) VALUES (?,?,?,?,?,?,?)",
                (pid, "t", estado, None, t, t, json.dumps({})))


def _jobs(con, etapa):
    return con.execute("SELECT alvo, estado FROM jobs WHERE projeto='p1' AND etapa=?", (etapa,)).fetchall()


def _parar(con, pid="p1"):
    """O mesmo UPDATE da rota /parar."""
    con.execute("UPDATE jobs SET estado='cancelado', erro='parado pelo dono', atualizado=? WHERE projeto=? AND estado IN ('pendente','rodando')",
                (banco.time.time() + 1, pid))
    banco.mudar_estado(con, pid, "parado", "Edição parada.")


def test_projeto_parado_nao_reabre_no_reinicio(con, dados):
    _projeto(con)
    jid = banco.enfileirar(con, "direcao", "p1")
    banco.concluir(con, jid, {"versao": "v9"})       # a direção terminou e gravou a v9
    _parar(con)                                      # o dono parou (nada mais na fila)
    assert pipeline.reconciliar(con) == 0
    assert _jobs(con, "montagem") == []
    assert con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "parado"


def test_ultimo_job_cancelado_nao_ressuscita_a_direcao_anterior(con, dados):
    """O cenário exato de hoje: direção feita → montagem v9 cancelada pelo /parar. Mesmo que o estado do projeto tenha
    mudado depois (outra rota), o último job é o cancelado: não há o que reaplicar."""
    _projeto(con)
    jd = banco.enfileirar(con, "direcao", "p1")
    banco.concluir(con, jd, {"versao": "v9"})
    banco.enfileirar(con, "montagem", "p1", "v9")
    _parar(con)
    banco.mudar_estado(con, "p1", "montando", "outra rota mudou o estado")
    assert pipeline.reconciliar(con) == 0
    assert [r["estado"] for r in _jobs(con, "montagem")] == ["cancelado"]


def test_varios_workers_no_mesmo_boot_enfileiram_uma_vez(con, dados):
    """Seis workers sobem juntos: o primeiro reaplica, os outros veem o job na fila (sem 6 mensagens iguais na mesa)."""
    _projeto(con)
    jid = banco.enfileirar(con, "montagem", "p1", "v1")
    banco.concluir(con, jid, {"versao": "v1"})        # caiu entre concluir e depois: o caso que o reconciliador existe para salvar
    c2 = banco.conectar(config.carregar().banco)
    try:
        assert pipeline.reconciliar(con) == 1
        assert pipeline.reconciliar(c2) == 0
    finally:
        c2.close()
    assert [r["estado"] for r in _jobs(con, "qa")] == ["pendente"]
    n = con.execute("SELECT COUNT(*) n FROM eventos WHERE projeto='p1' AND tipo='estado'").fetchone()["n"]
    assert n == 1


def _rodar_com_erro(con, monkeypatch, erro):
    import motor.worker as W
    _projeto(con)
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v10','p1','montando',?)", (banco.agora_iso(),))
    banco.enfileirar(con, "montagem", "p1", "v10")
    avisos = []
    monkeypatch.setattr(pipeline.avisos_push, "avisar", lambda *a, **k: avisos.append((a, k)))

    def etapa(ctx):
        _parar(con)              # o /parar chega enquanto a montagem roda e mata o ffmpeg
        raise erro
    monkeypatch.setattr(W, "obter", lambda nome: etapa)
    W.rodar_um(con, config.carregar(), None, "t")
    return avisos


@pytest.mark.parametrize("erro", [RuntimeError("concat: Impossible to open parte_0.mp4"), ErroDefinitivo("parado a pedido")])
def test_job_parado_que_quebra_nao_vira_erro(con, dados, monkeypatch, erro):
    avisos = _rodar_com_erro(con, monkeypatch, erro)
    assert con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "parado"
    assert con.execute("SELECT estado FROM jobs WHERE projeto='p1' AND etapa='montagem'").fetchone()["estado"] == "cancelado"
    assert avisos == []                              # nenhum aviso de erro no celular
    tipos = [r["tipo"] for r in con.execute("SELECT tipo FROM eventos WHERE projeto='p1' AND etapa='montagem'")]
    assert "etapa_erro" not in tipos
    msg = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='etapa_fim'").fetchone()["mensagem"]
    assert msg.startswith("Parado a pedido")
