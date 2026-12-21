"""21/12: um processo por job, vigia de travamento e reserva de tarefas na fila."""
import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

from motor import banco, config, isolado, worker

RAIZ = pathlib.Path(__file__).resolve().parents[1]


def _projeto(con, pid="p1"):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES (?,?,?,?,?)", (pid, "teste", t, t, "{}"))


@pytest.fixture()
def con(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_JOB_ISOLADO", "1")
    monkeypatch.setattr(isolado, "PASSO_S", 0.1)
    c = banco.conectar(config.carregar().banco)
    _projeto(c)
    return c


def _filho(monkeypatch, codigo: str):
    monkeypatch.setattr(isolado, "comando", lambda: [sys.executable, "-c", codigo])


def _linha(con):
    return dict(con.execute("SELECT * FROM jobs").fetchone())


def _some(pid: int) -> bool:
    for _ in range(50):
        try:
            if pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                return True
        except OSError:
            return True
        time.sleep(0.05)
    return False


def test_job_travado_e_morto_com_os_filhos_e_volta_a_fila(con, monkeypatch, tmp_path):
    """A limpeza de voz da v60: thread presa, CPU zero, aluguel em dia. O vigia mata a árvore (até quem abriu sessão própria)."""
    arq = tmp_path / "neto"
    _filho(monkeypatch, "import subprocess,time,pathlib\n"
                        "p=subprocess.Popen(['sleep','600'],start_new_session=True)\n"
                        f"pathlib.Path({str(arq)!r}).write_text(str(p.pid))\ntime.sleep(600)")
    monkeypatch.setenv("EDITOR_VIGIA_PARADO_S", "1.0")
    banco.enfileirar(con, "montagem", "p1", "v1")
    t = time.time()
    assert worker.rodar_um(con, config.carregar(), None, "w")
    assert time.time() - t < 15
    j = _linha(con)
    assert j["estado"] == "pendente" and j["tentativas"] == 1 and "vigia" in j["erro"] and j["aluguel_ate"] is None
    assert _some(int(arq.read_text()))
    ev = [dict(r) for r in con.execute("SELECT * FROM eventos WHERE tipo='etapa_erro'")]
    assert len(ev) == 1 and json.loads(ev[0]["dados"])["vai_tentar"] is True and "demorou demais" in ev[0]["mensagem"]
    for _ in range(2):
        worker.rodar_um(con, config.carregar(), None, "w")
    assert _linha(con)["estado"] == "falhou"
    assert con.execute("SELECT estado FROM projetos").fetchone()["estado"] == "erro"


def test_job_trabalhando_ou_contando_o_que_faz_nao_e_morto(con, monkeypatch):
    monkeypatch.setenv("EDITOR_VIGIA_PARADO_S", "0.6")
    _filho(monkeypatch, "import time\nt=time.time()\nwhile time.time()-t<2: pass")
    banco.enfileirar(con, "montagem", "p1", "v1")
    worker.rodar_um(con, config.carregar(), None, "w")
    assert "vigia" not in _linha(con)["erro"]


def test_parado_e_funcao_do_gasto_e_dos_eventos():
    p = isolado.Parado(0, 10.0, 1)
    assert p.ver(100, 10.1, 1, 300) == 100            # batimento: não conta como trabalho
    assert p.ver(200, 10.1, 2, 300) == 0              # evento novo
    assert p.ver(300, 14.0, 2, 300) == 0              # gastou CPU
    assert p.ver(650, 14.2, 2, 300) == 350


def test_filho_morto_pelo_sistema_volta_na_hora(con, monkeypatch):
    _filho(monkeypatch, "import os\nos.kill(os.getpid(),9)")
    banco.enfileirar(con, "qa", "p1", "v1")
    worker.rodar_um(con, config.carregar(), None, "w")
    j = _linha(con)
    assert j["estado"] == "pendente" and "memory" in j["erro"]
    assert "faltou memória" in con.execute("SELECT mensagem FROM eventos WHERE tipo='etapa_erro'").fetchone()[0]


def test_cancelado_no_meio_nao_volta(con, monkeypatch):
    banco.enfileirar(con, "montagem", "p1", "v1")
    job = banco.pegar(con, "w")
    con.execute("UPDATE jobs SET estado='cancelado'")
    worker._fechar_morto(con, job, "morto")
    j = _linha(con)
    assert j["estado"] == "cancelado" and j["aluguel_ate"] is None
    assert con.execute("SELECT COUNT(*) FROM eventos WHERE tipo='etapa_erro'").fetchone()[0] == 0


def test_filho_de_verdade_roda_a_etapa_e_fecha_a_linha(con, tmp_path):
    """O caminho de produção inteiro: pai pega, `python -m motor.worker --job` lê o vídeo, conclui e encadeia a análise."""
    cfg = config.carregar()
    from motor.provedores import armazenamento_de
    arm = armazenamento_de(cfg)
    v = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x568:r=30:d=2", "-f", "lavfi", "-i", "sine=d=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(v)], check=True)
    chave = "entrada/p1/a001.mp4"
    destino = pathlib.Path(arm.caminho_local(chave))
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(v.read_bytes())
    con.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, criado) VALUES (?,?,?,?,?,?)",
                ("a001", "p1", "a.mp4", chave, v.stat().st_size, banco.agora_iso()))
    banco.enfileirar(con, "ingest", "p1", "a001")
    assert worker.rodar_um(con, cfg, arm, "w")
    feitos = {r["etapa"]: r["estado"] for r in con.execute("SELECT etapa, estado FROM jobs")}
    assert feitos == {"ingest": "feito", "analise": "pendente"}, [dict(r) for r in con.execute("SELECT etapa,erro FROM jobs")]


def test_servidor_recusa_abrir_processo_nao_derruba_o_worker_nem_gasta_tentativa(con, monkeypatch):
    def recusa(*a, **k):
        raise BlockingIOError(11, "Resource temporarily unavailable")
    monkeypatch.setattr(isolado.subprocess, "Popen", recusa)
    monkeypatch.setattr(worker, "ESPERA_RECUSA_S", 0)
    banco.enfileirar(con, "montagem", "p1", "v1")
    for _ in range(5):
        assert worker.rodar_um(con, config.carregar(), None, "w")
    j = _linha(con)
    assert j["estado"] == "pendente" and j["tentativas"] == 0


@pytest.mark.parametrize("ambiente", ["", ",env={'PATH':'/usr/bin:/bin'}"])
def test_filho_morto_nao_deixa_neto_de_outra_sessao(con, monkeypatch, tmp_path, ambiente):
    """Falta de memória mata só o Python do job: o navegador e o ouvido fino (sessão própria, um deles sem o ambiente) saem junto."""
    arq = tmp_path / "neto"
    _filho(monkeypatch, "import subprocess,time,pathlib,os\n"
                        f"p=subprocess.Popen(['sleep','600'],start_new_session=True{ambiente})\n"
                        f"pathlib.Path({str(arq)!r}).write_text(str(p.pid))\ntime.sleep(1)\nos.kill(os.getpid(),9)")
    banco.enfileirar(con, "montagem", "p1", "v1")
    worker.rodar_um(con, config.carregar(), None, "w")
    assert _some(int(arq.read_text()))


def test_aluguel_vale_enquanto_o_processo_existe(con, monkeypatch):
    """Filho travado por inteiro (nem o batimento dele roda): ninguém pega o mesmo job por cima."""
    monkeypatch.setattr(banco, "ALUGUEL_S", 0.4)
    monkeypatch.setenv("EDITOR_VIGIA_PARADO_S", "2")
    _filho(monkeypatch, "import time\ntime.sleep(600)")
    banco.enfileirar(con, "montagem", "p1", "v1")
    import threading
    pegos = []

    def outro():
        c2 = banco.conectar(config.carregar().banco)
        for _ in range(12):
            time.sleep(0.1)
            pegos.append(banco.pegar(c2, "w2"))
    th = threading.Thread(target=outro)
    job = banco.pegar(con, "w", aluguel_s=5)
    th.start()
    isolado.rodar(con, job)
    th.join()
    assert pegos and not any(pegos)


def test_progresso_de_versao_interna_e_sinal_de_vida(con):
    con.execute("UPDATE projetos SET dados=?", (json.dumps({"internas": ["v8"]}),))
    job = {"projeto": "p1", "etapa": "qa", "alvo": "v8"}
    a = isolado._marca_eventos(con, job)
    banco.emitir(con, "p1", "etapa_progresso", etapa="qa", alvo="v8", progresso=0.5, mensagem="x")
    assert isolado._marca_eventos(con, job) != a


def test_parado_a_pedido_e_morto_fecha_a_mesa(con):
    banco.enfileirar(con, "montagem", "p1", "v1")
    job = banco.pegar(con, "w")
    con.execute("UPDATE jobs SET estado='cancelado'")
    worker._fechar_morto(con, job, "parado há 420 s")
    ev = [json.loads(r["dados"]) for r in con.execute("SELECT dados FROM eventos WHERE tipo='etapa_fim'")]
    assert ev == [{"cancelado": True}]


def test_avisos_do_celular_saem_antes_de_o_processo_encerrar(monkeypatch):
    from motor import avisos_push as A
    saiu = []
    monkeypatch.setattr(A, "_processar", lambda i: (time.sleep(0.3), saiu.append(i)))
    A._garantir_thread()
    A._FILA.put_nowait({"pid": "p1"})
    assert A.esvaziar(5) and saiu


def test_job_pedido_de_novo_continua_ocupando_o_lugar(dados):
    con = banco.conectar(config.carregar().banco)
    banco.enfileirar(con, "montagem", "p1", "v1")
    a = banco.pegar(con, "w1", teto_tarefas=1000)
    con.execute("UPDATE jobs SET estado='pendente'")               # /parar e pedir de novo: o processo antigo segue vivo
    banco.renovar(con, a["id"], dono=a["dono"])
    banco.enfileirar(con, "qa", "p2", "v1")
    assert banco.pegar(con, "w2", teto_tarefas=1000) is None


def test_menor_passa_na_frente_so_sem_atrasar_o_primeiro():
    f = banco.escolher_que_cabe
    assert f(["qa", "ingest"], ["montagem"], 1000) == 1             # a leitura de outro projeto não espera a montagem
    assert f(["montagem", "analise"], ["analise"] * 5, 1000) is None  # mais uma leitura empurraria a montagem para nunca
    assert f(["montagem", "direcao"], ["qa"], 1000) == 1
    assert f(["qa"], ["montagem"], 1000) is None
    assert f([], [], 1000) is None and f(["qa", "ingest"], ["montagem"], None) == 0


def test_reserva_seis_leituras_nao_passam_do_teto():
    r = []
    while banco.cabe_no_teto("analise", r, 1000):
        r.append("analise")
    assert 5 <= len(r) <= 6
    assert banco.cabe_no_teto("montagem", ["direcao", "analise"], 1000)
    assert not banco.cabe_no_teto("montagem", ["qa"], 1000)
    assert banco.cabe_no_teto("montagem", [], 300)                      # sozinha entra sempre
    assert banco.cabe_no_teto("montagem", ["analise"] * 9, None)        # sem teto legível, a fila não limita


def test_fila_segura_quem_nao_cabe_e_entrega_depois(dados):
    con = banco.conectar(config.carregar().banco)
    banco.enfileirar(con, "qa", "p1", "v1")
    banco.enfileirar(con, "montagem", "p2", "v1")
    a = banco.pegar(con, "w1", teto_tarefas=1000)
    assert a and banco.pegar(con, "w2", teto_tarefas=1000) is None
    banco.concluir(con, a["id"])
    b = banco.pegar(con, "w2", teto_tarefas=1000)
    assert b and {a["etapa"], b["etapa"]} == {"qa", "montagem"}


def test_filho_so_ve_os_nucleos_dele():
    r = subprocess.run([sys.executable, "-c", "import os\nfrom motor import isolado\nfrom motor.etapas.montagem import comum\n"
                        "comum.nucleos=lambda *a: 1\nisolado.preparar_filho('montagem')\nprint(len(os.sched_getaffinity(0)))"],
                       capture_output=True, text=True, cwd=RAIZ)
    assert r.stdout.strip() == "1", r.stderr


def test_vigia_espera_mais_que_a_visao_pendurada():
    from motor.cerebro import gemini_vertex as G
    pior = 2 * float(getattr(G, "PRAZO_PADRAO_S", 600))
    assert isolado.parado_s("analise") > pior and isolado.parado_s("qa") > pior and isolado.parado_s("montagem") >= 600


def test_gasto_do_diretor_rival_entra_antes_de_o_processo_sair():
    from concurrent.futures import ThreadPoolExecutor
    from motor.etapas import direcao as D
    livro = []
    pool = ThreadPoolExecutor(1)
    fut = pool.submit(lambda: (time.sleep(0.3), (None, {"custo_usd": 0.5}))[1])
    D._abandonar_rivais({"r": (None, fut)}, lambda u, i: livro.append(u), 1)
    D.esperar_abandonados(5)
    time.sleep(0.05)
    assert livro and livro[0]["abandonado"] is True


def test_leituras_juntas_dividem_os_nucleos():
    f = isolado.threads_da_leitura
    assert f(8, 24, 6) == 4 and f(8, 24, 2) == 8 and f(8, 4, 6) == 2 and f(1, 24, 6) == 1


def test_producao_liga_o_isolamento_e_uma_thread_de_blas():
    sh = (RAIZ.parents[1] / "deploy" / "iniciar.sh").read_text(encoding="utf-8")
    assert 'BLAS_T="${EDITOR_BLAS_THREADS:-1}"' in sh and 'EDITOR_JOB_ISOLADO="${EDITOR_JOB_ISOLADO:-1}"' in sh
    subprocess.run(["bash", "-n", str(RAIZ.parents[1] / "deploy" / "iniciar.sh")], check=True)


def test_modelo_de_voz_abre_do_disco_e_so_baixa_na_primeira_vez():
    from motor.provedores.transcricao_fw import abrir_modelo
    chamadas = []

    def classe(nome, **k):
        chamadas.append(bool(k.get("local_files_only")))
        if k.get("local_files_only") and nome == "novo":
            raise RuntimeError("não está no cache")
        return nome
    assert abrir_modelo(classe, "small", device="cpu") == "small" and chamadas == [True]
    assert abrir_modelo(classe, "novo", device="cpu") == "novo" and chamadas == [True, True, False]
