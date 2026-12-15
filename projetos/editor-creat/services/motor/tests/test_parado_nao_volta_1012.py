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


# ---------- a posse é da EXECUÇÃO, não da linha (achado crítico da caça de 10/12) ----------
def test_pedido_novo_na_mesma_linha_nao_e_concluido_pela_execucao_velha(con, dados, monkeypatch):
    """/parar com a direção A pensando; o dono pede a direção B (mesma linha direcao/p1/-, volta a 'pendente'). A execução A
    termina: não pode concluir o pedido B com o resultado de A nem encadear a montagem de A."""
    import motor.worker as W
    _projeto(con, estado="dirigindo")
    banco.enfileirar(con, "direcao", "p1", entrada={"pedido": "A"})

    def etapa(ctx):
        _parar(con)
        banco.enfileirar(con, "direcao", "p1", entrada={"pedido": "B"})     # o dono pede de novo
        return {"versao": "v3"}
    monkeypatch.setattr(W, "obter", lambda nome: etapa)
    W.rodar_um(con, config.carregar(), None, "t")
    j = con.execute("SELECT estado, entrada, aluguel_ate FROM jobs WHERE projeto='p1' AND etapa='direcao'").fetchone()
    assert j["estado"] == "pendente" and json.loads(j["entrada"]) == {"pedido": "B"}
    assert j["aluguel_ate"] is None                  # a execução velha soltou a presença: o pedido B já pode rodar
    assert _jobs(con, "montagem") == []              # nada da direção A foi montado
    assert banco.pegar(con, "t2")["entrada"] == {"pedido": "B"}


def test_antes_de_gravar_recusa_quem_perdeu_a_linha(con, dados):
    from motor.etapas import direcao as D

    class Arm:
        def existe(self, k):
            return False

    class Ctx:
        pass
    _projeto(con, estado="dirigindo")
    banco.enfileirar(con, "direcao", "p1", entrada={"pedido": "A"})
    ctx = Ctx()
    ctx.con, ctx.job = con, banco.pegar(con, "t")
    assert D.antes_de_gravar(ctx, Arm(), "p1", 3) == (3, "v3")
    _parar(con)
    banco.enfileirar(con, "direcao", "p1", entrada={"pedido": "B"})        # linha volta a 'pendente': não é mais 'cancelado'
    with pytest.raises(ErroDefinitivo):
        D.antes_de_gravar(ctx, Arm(), "p1", 3)


def test_linha_devolvida_a_fila_espera_o_processo_velho_terminar(con, dados):
    """Enquanto a execução velha segue viva (batimento renovando), pegar não entrega a mesma linha nem outra montagem do
    projeto: nada de duas montagens 4K juntas nem rmtree da pasta em uso."""
    _projeto(con)
    banco.enfileirar(con, "montagem", "p1", "v1")
    velho = banco.pegar(con, "t")
    _parar(con)
    banco.enfileirar(con, "montagem", "p1", "v1")                          # o dono manda remontar a mesma versão
    banco.enfileirar(con, "montagem", "p1", "v2")
    banco.renovar(con, velho["id"], dono=velho["dono"])                    # batimento da execução velha
    assert banco.pegar(con, "t2") is None
    banco.soltar(con, velho)                                               # a execução velha terminou
    assert banco.pegar(con, "t2") is not None


def test_dono_e_unico_por_execucao(con, dados):
    _projeto(con)
    banco.enfileirar(con, "ingest", "p1", "a1")
    a = banco.pegar(con, "w")
    banco.falhar(con, a["id"], "x")                                        # volta à fila; o MESMO worker pega de novo
    b = banco.pegar(con, "w")
    assert a["dono"] != b["dono"] and banco.ainda_meu(con, b) and not banco.ainda_meu(con, a)


def test_entrega_parada_nao_promove_versao_reprovada(con, dados):
    """Entrega da v6 rodando; o dono para e reprova a v6. A execução velha não gera link nem põe a v6 'entregue'."""
    from motor.etapas import Contexto, obter
    import motor.etapas.entrega  # noqa: F401  (registra a etapa)
    _projeto(con)
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v6','p1','aprovada_qa',?)", (banco.agora_iso(),))
    banco.enfileirar(con, "entrega", "p1", "v6")
    job = banco.pegar(con, "t")
    _parar(con)
    con.execute("UPDATE versoes SET estado='reprovada' WHERE projeto='p1' AND id='v6'")

    class Arm:
        def __getattr__(self, n):
            raise AssertionError(f"a entrega parada não devia tocar o armazenamento ({n})")
    with pytest.raises(ErroDefinitivo):
        obter("entrega")(Contexto(con=con, cfg=config.carregar(), job=job, armazenamento=Arm()))
    assert con.execute("SELECT estado, link FROM versoes WHERE id='v6'").fetchone()["estado"] == "reprovada"


# ---------- 15/12: o defeito que travou o p_03f1398673 por 5 dias, e o laço v14→v15→v16 ----------
class _ArmMem:
    def __init__(self, arqs):
        self.arqs = dict(arqs)

    def ler_json(self, k):
        if k not in self.arqs:
            raise FileNotFoundError(k)
        return json.loads(json.dumps(self.arqs[k]))

    def gravar_json(self, k, obj):
        self.arqs[k] = json.loads(json.dumps(obj))

    def existe(self, k):
        return k in self.arqs

    def caminho(self, k):
        return k


def _ctx_direcao(con, pid="p1"):
    class Ctx:
        pass
    c = Ctx()
    c.con, c.cfg, c.job = con, config.carregar(), {}
    c.projeto = pid
    return c


@pytest.mark.parametrize("feitos,espera_versao", [(["fala cortada: B7.2.2 corta o fim em 80.87"], False),
                                                   (["pico real: 0.70 dBTP no filme"], True)])
def test_conserto_que_nao_muda_o_filme_nao_vira_versao(con, dados, monkeypatch, feitos, espera_versao):
    from motor.etapas import conserto_local as CL
    from motor.etapas import direcao as D
    _projeto(con, estado="dirigindo")
    edl = {"projeto": "p1", "duracao": 10.0, "planos": [], "voz": [], "origem": {"versao": "v14"}}
    arm = _ArmMem({"saidas/p1/v14/edl.json": edl, "projetos/p1/direcao_14.json": {"blocos": []},
                   "saidas/p1/v14/qa.json": {"checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True}]}})
    monkeypatch.setattr(CL, "consertar", lambda e, qa, **k: (json.loads(json.dumps(e)), list(feitos), []))
    monkeypatch.setattr(D, "marca_existe", lambda arm: None)
    import validar
    monkeypatch.setattr(validar, "erros", lambda tipo, obj: [])
    indice = {"por_entrada": {}, "ultima": 14}
    r = D._conserto_local(_ctx_direcao(con), arm, indice, "chave", {"versao_anterior": "v14"})
    if espera_versao:
        assert r is not None and "saidas/p1/v15/edl.json" in arm.arqs     # o pico pede a mesma EDL montada de novo, de propósito
    else:
        assert r is None and "saidas/p1/v15/edl.json" not in arm.arqs     # o diretor assume; nenhuma montagem gasta à toa


def test_pessoa_dentro_da_cena_le_o_fundo_sem_quebrar():
    """O TypeError de pular(k - p0, k) derrubou as montagens da v17, v18 e v19 (desde 01/12, só com pessoa dentro da cena)."""
    import inspect
    from motor.etapas.montagem import comp
    assert "pular(k - p0, k)" not in inspect.getsource(comp)
