"""O núcleo: fila com aluguel (sobrevive a reinício), idempotência e encadeamento completo com etapas falsas."""
import json
import time

from motor import banco, config, etapas, pipeline, worker


def _projeto(con, pid="p1", **dados):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES (?,?,?,?,?)", (pid, "teste", t, t, json.dumps(dados)))


def test_enfileirar_idempotente_e_pegar(dados):
    con = banco.conectar(config.carregar().banco)
    a = banco.enfileirar(con, "ingest", "p1", "a001")
    b = banco.enfileirar(con, "ingest", "p1", "a001")
    assert a == b
    j = banco.pegar(con, "w1")
    assert j["id"] == a and j["estado"] == "pendente"
    assert banco.pegar(con, "w2") is None          # está alugado


def test_aluguel_vencido_volta_para_fila(dados):
    """Simula reinício da máquina: o job ficou 'rodando' com aluguel vencido."""
    con = banco.conectar(config.carregar().banco)
    banco.enfileirar(con, "analise", "p1", "a001")
    j = banco.pegar(con, "w1", aluguel_s=0.01)
    time.sleep(0.05)
    j2 = banco.pegar(con, "w2")
    assert j2 and j2["id"] == j["id"] and j2["tentativas"] == 2


def test_falha_tres_vezes_desiste(dados):
    con = banco.conectar(config.carregar().banco)
    jid = banco.enfileirar(con, "qa", "p1", "v1")
    for _ in range(3):
        assert banco.pegar(con, "w")["id"] == jid
        estado = banco.falhar(con, jid, "erro")
    assert estado == "falhou" and banco.pegar(con, "w") is None


def test_pipeline_ponta_a_ponta_com_etapas_falsas(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, envio_fechado=True, pedido={"texto": "reel"})
    for aid in ("a001", "a002"):
        con.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, criado) VALUES (?,?,?,?,?,?)", (aid, "p1", aid, aid, 1, banco.agora_iso()))
        banco.enfileirar(con, "ingest", "p1", aid)
    qa_chamadas = []

    def qa_falso(ctx):
        qa_chamadas.append(ctx.alvo)
        return {"aprovado": len(qa_chamadas) > 1}           # reprova a 1a, aprova a 2a
    falsas = {n: (lambda ctx, n=n: {"versao": "v1"} if n == "direcao" else {}) for n in etapas.ORDEM}
    falsas["qa"] = qa_falso
    monkeypatch.setattr(etapas, "_REGISTRO", falsas)
    monkeypatch.setattr(worker, "carregar_todas", lambda: falsas)
    n = 0
    while worker.rodar_um(con, cfg, None, "w") and n < 50:
        n += 1
    estado = con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"]
    assert estado == "entregue", banco.jobs_do_projeto(con, "p1")
    assert qa_chamadas == ["v1", "v1"]
    tipos = [e["tipo"] for e in banco.eventos_desde(con, "p1")]
    assert "qa_reprovado" in tipos and tipos[-1] == "entregue"


def test_provedor_pago_sem_chave_cai_no_local(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_CEREBRO", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("EDITOR_RENDER", "modal")
    cfg = config.carregar()
    assert cfg.provedor_efetivo("cerebro") == "fixture"
    assert cfg.provedor_efetivo("render") == "cpu"


def test_job_cancelado_enquanto_rodava_nao_ressuscita(dados, monkeypatch):
    """01/12 (Bastidor, v81 a v93): /parar marcava 'cancelado', mas o worker terminava a montagem, marcava 'feito' e encadeava a
    conferência: nascia uma linhagem fantasma. Cancelado no meio fica cancelado e não enfileira nada."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, envio_fechado=True, pedido={"texto": "reel"})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", ("v1", "p1", "montando", banco.agora_iso()))
    jid = banco.enfileirar(con, "montagem", "p1", "v1")

    def montagem_parada_no_meio(ctx):
        ctx.con.execute("UPDATE jobs SET estado='cancelado', erro='parado pelo dono' WHERE id=?", (jid,))   # o dono mandou parar
        return {"versao": "v1"}
    falsas = {n: (lambda ctx: {}) for n in etapas.ORDEM}
    falsas["montagem"] = montagem_parada_no_meio
    monkeypatch.setattr(etapas, "_REGISTRO", falsas)
    monkeypatch.setattr(worker, "carregar_todas", lambda: falsas)
    assert worker.rodar_um(con, cfg, None, "w") is True
    jobs = banco.jobs_do_projeto(con, "p1")
    assert [(j["etapa"], j["estado"]) for j in jobs] == [("montagem", "cancelado")], jobs     # nada de qa enfileirado
    assert worker.rodar_um(con, cfg, None, "w") is False


def test_versao_superada_nao_segue_na_esteira_e_montagens_do_projeto_nao_rodam_juntas(dados):
    """01/12: com a v2 na esteira, a v1 que termina de montar não vai para a conferência; e dois workers não pegam
    montagem/conferência do mesmo projeto ao mesmo tempo."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, envio_fechado=True)
    for v in ("v1", "v2"):
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, "p1", "montando", banco.agora_iso()))
    j1 = banco.enfileirar(con, "montagem", "p1", "v1")
    banco.enfileirar(con, "montagem", "p1", "v2")
    a = banco.pegar(con, "w1")
    assert a["id"] == j1
    assert banco.pegar(con, "w2") is None                      # a v2 espera a v1 sair: nunca duas juntas no mesmo projeto
    assert pipeline._superada(con, "p1", "v1") is True         # v2 está na esteira: a v1 não segue
    assert pipeline._superada(con, "p1", "v2") is False
    banco.concluir(con, j1, {})
    pipeline.depois(con, a, {})
    assert [(j["etapa"], j["alvo"]) for j in banco.jobs_do_projeto(con, "p1") if j["estado"] == "pendente"] == [("montagem", "v2")]


def test_job_cancelado_que_quebra_nao_volta_para_a_fila(tmp_path, monkeypatch):
    """01/12: /parar marcou 'cancelado'; a exceção da etapa chamava falhar(), que devolvia o job à fila como 'pendente'."""
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path))
    from motor import banco, config
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id,nome,estado,criado,atualizado,dados) VALUES ('p_zz01','x','montando','a','a','{}')")
    jid = banco.enfileirar(con, "montagem", "p_zz01", "v9")
    con.execute("UPDATE jobs SET estado='cancelado' WHERE id=?", (jid,))
    con.commit()
    assert banco.falhar(con, jid, "quebrou") == "cancelado"
    assert con.execute("SELECT estado FROM jobs WHERE id=?", (jid,)).fetchone()["estado"] == "cancelado"
