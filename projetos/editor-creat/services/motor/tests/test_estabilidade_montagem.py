"""27/11 (velocidade A0, A1, A2): a montagem não cai inteira. Filho de plano morto pelo OOM não derruba o pool, leitor 4K
cortado vira erro (e não quadro congelado no cache), falta de thread tenta de novo, uma montagem por vez no servidor, modo
seguro na 2a tentativa, núcleos pela cota do cgroup e a telemetria barata do cgroup no montagem.json."""
import concurrent.futures.process as cfp
import dataclasses
import os
import pathlib
import subprocess
import time
import types

import numpy as np
import pytest

from motor import banco, config
from motor.etapas import escuta
from motor.etapas import montagem as M
from motor.etapas.montagem import comum as C
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import planos as PL


class _Fontes:
    def video(self, f): return f"/x/{f}.mov"
    def assinatura(self, f): return f
    def offset(self, f): return 0.0


def _edl(n=6):
    return {"formato": {"w": 270, "h": 480, "fps": 30},
            "planos": [{"id": f"P{i}", "fonte": "A", "s0": 0.0, "t0": float(i), "t1": float(i + 1)} for i in range(n)]}


# ---------------------------------------------------------------- pool que quebra (BrokenProcessPool)
def _trabalho_que_morre(args):
    """Roda no FILHO (spawn importa este módulo). P1 morre como no OOM na 1a vez; os outros terminam e gravam no cache."""
    p, _arq, _off, saida, _fmt, _nice = args
    pasta = pathlib.Path(saida).parent
    (pasta / "log").mkdir(exist_ok=True)
    with open("/proc/self/oom_score_adj") as f:
        oom = f.read().strip()
    (pasta / "log" / f"{p['id']}.{os.getpid()}.{time.time_ns()}").write_text(oom)
    if p["id"] == "P1" and not (pasta / "ja_morreu").exists():
        (pasta / "ja_morreu").write_text("1")
        pathlib.Path(saida + ".999.morto.tmp.mp4").write_bytes(b"pela metade")
        time.sleep(2.5)                          # os outros planos terminam antes: ficam no cache, sem voltar ao pai
        os._exit(9)
    pathlib.Path(saida).write_bytes(b"clipe")
    return {"id": p["id"], "ok": True}


def test_filho_morto_nao_derruba_e_nao_refaz_o_que_ja_esta_no_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "_trabalho", _trabalho_que_morre)
    est: dict = {}
    res = PL.renderizar(_edl(), _Fontes(), tmp_path, workers=3, estatisticas=est)
    assert est["quedas_pool"] == 1
    assert all(r["info"] or r["cache"] for r in res.values()), res
    assert all(pathlib.Path(r["arquivo"]).exists() for r in res.values())
    inicios: dict = {}
    for f in (tmp_path / "log").iterdir():
        inicios.setdefault(f.name.split(".")[0], []).append(f)
    assert len(inicios["P1"]) == 2                                   # o que morreu é refeito
    assert all(len(v) == 1 for k, v in inicios.items() if k != "P1")   # o que terminou no filho não é refeito
    filhos = [f.read_text() for v in inicios.values() for f in v if int(f.name.split(".")[1]) != os.getpid()]
    assert filhos and set(filhos) == {PL.OOM_FILHO}                   # o kernel mata um plano, não o worker
    assert not list(tmp_path.glob("*.tmp.mp4"))                       # o .tmp do filho morto saiu do cache


class _PoolQuebra:
    criados: list = []

    def __init__(self, max_workers=None, **k):
        _PoolQuebra.criados.append(max_workers)
        assert k.get("initializer") is PL._filho_de_plano

    def map(self, fn, tarefas):
        def gen():
            yield fn(tarefas[0])
            raise cfp.BrokenProcessPool("um filho morreu")
        return gen()

    def shutdown(self):
        pass


def test_pool_menor_e_depois_serie(tmp_path, monkeypatch):
    import concurrent.futures as cf
    _PoolQuebra.criados = []
    monkeypatch.setattr(cf, "ProcessPoolExecutor", _PoolQuebra)
    feitos = []
    monkeypatch.setattr(PL, "_trabalho", lambda t: feitos.append(t[0]["id"]) or {"id": t[0]["id"], "ok": True})
    est: dict = {}
    res = PL.renderizar(_edl(), _Fontes(), tmp_path, workers=3, estatisticas=est)
    assert _PoolQuebra.criados == [3, 2]                 # caiu: pool com um a menos; caiu de novo: em série
    assert feitos == ["P0", "P1", "P2", "P3", "P4", "P5"]  # cada plano uma vez só
    assert est["quedas_pool"] == 2 and all(r["info"] for r in res.values())


def test_plano_marcado_como_truncado_nao_vale_como_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "_trabalho", lambda t: {"id": t[0]["id"], "ok": True})
    edl = _edl(2)
    fmt = edl["formato"]
    chave = lambda p: PL.chave_plano(PL.com_metodos(p, _Fontes().video(p["fonte"])), "A", fmt)   # noqa: E731 - como o renderizar (01/12: método de estab. e HDR na chave)
    for p in edl["planos"]:                              # 03/12 (bloco 5): o cache do caminho padrão é o .mkv sem perda
        (tmp_path / f"{chave(p)}.mkv").write_bytes(b"x")
    PL.marca_truncado(str(tmp_path / f"{chave(edl['planos'][1])}.mkv")).write_text("10/20")
    res = PL.renderizar(edl, _Fontes(), tmp_path, workers=1)
    assert res["P0"]["cache"] and not res["P1"]["cache"] and res["P1"]["info"]
    PL.limpar_cache(tmp_path, 0)
    assert list(tmp_path.iterdir()) == []                # o cache leva a marca junto


# ---------------------------------------------------------------- leitor (stderr em arquivo, código de saída)
def _popen_falso(monkeypatch, scripts: list[str]):
    chamadas = []
    real = subprocess.Popen

    def falso(cmd, **kw):
        chamadas.append(cmd)
        return real(["sh", "-c", scripts.pop(0)], **kw)
    monkeypatch.setattr(PL.subprocess, "Popen", falso)
    monkeypatch.setattr(PL.time, "sleep", lambda s: None)
    return chamadas


_M = types.SimpleNamespace(start=0.0, fps=30.0)
_Q = 2 * 2 * 3          # quadro de 2x2 bgr24


def test_leitor_que_morre_no_meio_vira_erro(monkeypatch):
    _popen_falso(monkeypatch, [f"head -c {3 * _Q} /dev/zero; exit 1"])
    lidos = []
    with pytest.raises(RuntimeError, match="leitura truncada.*3/5"):
        for fr in PL.ler("a.mov", _M, 0, 5, "null", 2, 2, 3, nice=0):
            lidos.append(fr)
    assert len(lidos) == 3


def test_leitor_curto_com_codigo_zero_e_fim_do_arquivo(monkeypatch):
    chamadas = _popen_falso(monkeypatch, [f"head -c {3 * _Q} /dev/zero; exit 0"])
    assert len(list(PL.ler("a.mov", _M, 0, 5, "null", 2, 2, 3, nice=0))) == 3
    cmd = chamadas[0]
    assert cmd[cmd.index("-filter_threads") + 1] == "2"


def test_leitor_tenta_de_novo_quando_falta_thread(monkeypatch):
    chamadas = _popen_falso(monkeypatch, ["echo 'pthread_create: Resource temporarily unavailable' >&2; exit 1",
                                          f"head -c {5 * _Q} /dev/zero"])
    assert len(list(PL.ler("a.mov", _M, 0, 5, "null", 2, 2, 3, nice=0))) == 5 and len(chamadas) == 2


def test_leitor_desiste_depois_de_quatro_faltas(monkeypatch):
    chamadas = _popen_falso(monkeypatch, ["echo 'Resource temporarily unavailable' >&2; exit 1"] * 4)
    with pytest.raises(RuntimeError, match="Resource temporarily unavailable"):
        list(PL.ler("a.mov", _M, 0, 5, "null", 2, 2, 3, nice=0))
    assert len(chamadas) == 4


def test_fonte_que_acaba_antes_marca_o_plano_e_vai_ao_relatorio(tmp_path, monkeypatch):
    src = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    real = C.meta(src)
    p = {"id": "P", "t0": 0, "t1": 1.0, "fonte": "a", "s0": 1.5, "estab": "nao", "cor": "neutro"}
    fmt = {"w": 270, "h": 480, "fps": 30}
    # o arquivo diz ter mais quadros do que entrega (leitura cortada com código 0): segura o último, avisa e não guarda
    monkeypatch.setattr(PL, "meta", lambda a: dataclasses.replace(real, nb=real.nb + 30))
    saida = tmp_path / "c" / "x.mp4"
    saida.parent.mkdir()
    info = PL.render_plano(p, str(src), 0.0, str(saida), fmt, nice=0)
    assert saida.exists() and info["congelado_q"] > 0 and info["truncado"] and PL.marca_truncado(str(saida)).exists()
    assert not PL._pronto(str(saida)) and not list(saida.parent.glob("*.tmp.mp4"))
    # leitura inteira: sem aviso e sem marca (vale como cache)
    monkeypatch.setattr(PL, "meta", lambda a: real)
    info = PL.render_plano({**p, "s0": 0.2}, str(src), 0.0, str(saida), fmt, nice=0)
    assert "aviso" not in info and PL._pronto(str(saida))


# ---------------------------------------------------------------- JPEG do buffer
def _psnr(a, b):
    return 10 * np.log10(255 ** 2 / max(1e-12, float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))))


def test_jpeg_do_buffer_em_444_passa_do_alvo():
    import cv2
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:480, 0:270]
    img = np.stack([x * 255 / 270, y * 255 / 480, (x + y) * 255 / 750], 2)
    img[100:200, 60:200] = (20, 40, 230)                       # borda de cor saturada: onde o 4:2:0 perde croma
    grao = cv2.GaussianBlur(rng.normal(0, 4, img.shape).astype(np.float32), (0, 0), 1.2)   # grão de sensor, não ruído branco
    img = np.clip(img + grao, 0, 255).astype(np.uint8)
    novo = cv2.imdecode(cv2.imencode(".jpg", img, PL.jpeg_buffer(cv2))[1], cv2.IMREAD_COLOR)
    antigo = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 96])[1], cv2.IMREAD_COLOR)
    assert _psnr(img, novo) >= 45 and _psnr(img, novo) > _psnr(img, antigo) + 1


_MOV_REAL = pathlib.Path("/tmp/claude-0/-home-user-creat-mtt-studio/405b04e4-0871-5a29-ac04-4d1e835b28f9/scratchpad/blackprod/voz/real/IMG_1126.MOV")


@pytest.mark.real
def test_jpeg_444_num_mov_real_do_iphone():
    import cv2
    if not _MOV_REAL.exists():
        pytest.skip("sem o .MOV real do iPhone nesta máquina")
    m = C.meta(_MOV_REAL)
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", "1", "-i", str(_MOV_REAL), "-frames:v", "1", "-vf",
                        f"scale={m.w}:{m.h}:{PL.entrada_vf(m)}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    img = np.frombuffer(r.stdout, np.uint8).reshape(m.h, m.w, 3)
    novo = cv2.imdecode(cv2.imencode(".jpg", img, PL.jpeg_buffer(cv2))[1], cv2.IMREAD_COLOR)
    assert _psnr(img, novo) >= 45


# ---------------------------------------------------------------- uma montagem por vez
def test_uma_montagem_por_vez_no_servidor(dados):
    con = banco.conectar(config.carregar().banco)
    a = banco.enfileirar(con, "montagem", "p_a", "v1")
    b = banco.enfileirar(con, "montagem", "p_b", "v1")
    d = banco.enfileirar(con, "direcao", "p_c", "v1")
    assert banco.pegar(con, "w1")["id"] == a
    assert banco.pegar(con, "w2")["id"] == d          # outra etapa anda; a 2a montagem espera
    assert banco.pegar(con, "w3") is None
    banco.concluir(con, a)
    assert banco.pegar(con, "w3")["id"] == b


def test_montagem_de_worker_morto_nao_trava_a_fila(dados):
    con = banco.conectar(config.carregar().banco)
    a = banco.enfileirar(con, "montagem", "p_a", "v1")
    banco.enfileirar(con, "montagem", "p_b", "v1")
    banco.pegar(con, "w1", aluguel_s=0.01)
    time.sleep(0.05)
    assert banco.pegar(con, "w2")["id"] == a          # aluguel vencido não bloqueia: o próprio job volta primeiro


# ---------------------------------------------------------------- modo seguro e paralelismo
def test_modo_seguro_so_na_segunda_tentativa():
    assert not M.modo_seguro({"tentativas": 1}) and not M.modo_seguro(None) and not M.modo_seguro({})
    assert M.modo_seguro({"tentativas": 2}) and M.modo_seguro({"tentativas": 3})


def test_paralelismo_pela_cota_e_modo_seguro(monkeypatch):
    cfg = types.SimpleNamespace(render_workers=3)
    monkeypatch.delenv("EDITOR_PLANOS_WORKERS", raising=False)
    monkeypatch.setenv("EDITOR_RENDER_WORKERS", "3")    # a variável do overlay existe: o número dela manda
    monkeypatch.setattr(M, "memoria_gb", lambda: 8.6)
    monkeypatch.setattr(M, "nucleos", lambda: 8)
    assert M.paralelismo(cfg) == (3, 3)                 # 8 vCPU / 8 GB: como antes
    monkeypatch.setattr(M, "nucleos", lambda: 2)
    assert M.paralelismo(cfg) == (1, 3)
    monkeypatch.setenv("EDITOR_PLANOS_WORKERS", "5")
    assert M.paralelismo(cfg) == (5, 3)                 # a variável manda
    assert M.paralelismo(cfg, seguro=True) == (1, 2)    # modo seguro: 1 plano, um navegador a menos
    assert M.paralelismo(types.SimpleNamespace(render_workers=1), seguro=True) == (1, 1)


def test_paralelismo_sobe_com_nucleos_e_memoria_quando_as_variaveis_nao_vem(monkeypatch):
    """01/12: 24 vCPU e 24 GB usavam 9 vCPU no pico. Sem EDITOR_PLANOS_WORKERS nem EDITOR_RENDER_WORKERS, planos e overlay
    sobem com os núcleos (até 6), limitados pela memória; o modo seguro não sobe nada."""
    cfg = types.SimpleNamespace(render_workers=3)
    monkeypatch.delenv("EDITOR_PLANOS_WORKERS", raising=False)
    monkeypatch.delenv("EDITOR_RENDER_WORKERS", raising=False)
    monkeypatch.setattr(M, "nucleos", lambda: 24)
    monkeypatch.setattr(M, "memoria_gb", lambda: 25.7)
    assert M.paralelismo(cfg) == (6, 6)
    monkeypatch.setattr(M, "memoria_gb", lambda: 8.6)
    assert M.paralelismo(cfg) == (3, 4)                 # memória curta: planos 1 por 3 GB (o de antes fica), overlay 1 por 2 GB
    monkeypatch.setattr(M, "nucleos", lambda: 48)
    monkeypatch.setattr(M, "memoria_gb", lambda: None)  # sem teto legível: só os núcleos e o teto de 6
    assert M.paralelismo(cfg) == (6, 6)
    monkeypatch.setattr(M, "nucleos", lambda: 8)
    monkeypatch.setattr(M, "memoria_gb", lambda: 8.6)
    assert M.paralelismo(cfg) == (3, 3)
    assert M.paralelismo(cfg, seguro=True) == (1, 2)
    monkeypatch.setenv("EDITOR_PLANOS_WORKERS", "2")
    monkeypatch.setenv("EDITOR_RENDER_WORKERS", "2")
    monkeypatch.setattr(M, "nucleos", lambda: 24)
    assert M.paralelismo(types.SimpleNamespace(render_workers=2)) == (2, 2)   # com as variáveis: exatamente elas


def test_oom_da_tentativa_anterior_vem_no_relatorio(tmp_path):
    v = types.SimpleNamespace(ini={"oom_kill": 5})
    assert M._recursos_inicio(tmp_path, v) == {}
    v.ini = {"oom_kill": 7}                              # o worker morreu sem relatório: a base dele ficou
    assert M._recursos_inicio(tmp_path, v) == {"oom_kill_desde_tentativa_anterior": 2}


def test_escuta_usa_os_nucleos_da_cota(monkeypatch):
    monkeypatch.delenv("EDITOR_ESCUTA_THREADS", raising=False)
    monkeypatch.setattr(C, "nucleos", lambda: 2)
    assert escuta.threads() == 2
    monkeypatch.setattr(C, "nucleos", lambda: 48)
    assert escuta.threads() == 8        # 30/12: eram 4


def test_filter_threads_nunca_um(monkeypatch):
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "1")
    assert C.filter_threads() == "2"
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "4")
    assert C.filter_threads() == "4"
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "x")
    assert C.filter_threads() == "2"


# ---------------------------------------------------------------- cgroup (v2, v1, nenhum)
def _arqs(base: pathlib.Path, arquivos: dict):
    for nome, txt in arquivos.items():
        (base / nome).parent.mkdir(parents=True, exist_ok=True)
        (base / nome).write_text(txt)


def _v2(base, **extra):
    arqs = {"cgroup.controllers": "cpu memory pids", "memory.current": "1000000000",
            "memory.stat": "anon 500000000\ninactive_file 400000000\n", "memory.max": "max",
            "memory.events": "low 0\nhigh 0\nmax 3\noom 1\noom_kill 2\n", "pids.current": "120", "pids.max": "1000",
            "pids.peak": "640", "cpu.max": "200000 100000", "proc": "0::/\n"}
    arqs.update(extra)
    _arqs(base, arqs)
    return base, str(base / "proc")


def test_cgroup_v2(tmp_path, monkeypatch):
    raiz, proc = _v2(tmp_path)
    f = C.ler_cgroup(raiz, proc)
    assert f["cgroup"] == "v2" and f["mem_anon"] == 600000000 and f["mem_max"] is None and f["oom_kill"] == 2
    assert (f["pids"], f["pids_max"], f["pids_peak"], f["cpu_cota"]) == (120, 1000, 640, 2.0)
    monkeypatch.setattr(C.os, "cpu_count", lambda: 48)
    monkeypatch.setattr(C.os, "sched_getaffinity", lambda _p: set(range(48)))
    assert C.nucleos(raiz, proc) == 2                    # o host mostra 48; a cota é de 2
    (tmp_path / "cpu.max").write_text("max 100000")
    assert C.nucleos(raiz, proc) == 48                   # sem cota: os visíveis


def test_cgroup_v1_com_caminho_do_processo(tmp_path, monkeypatch):
    _arqs(tmp_path, {"memory/a/b/memory.usage_in_bytes": "900", "memory/a/b/memory.stat": "inactive_file 1\ntotal_inactive_file 300\n",
                     "memory/a/b/memory.limit_in_bytes": "9223372036854771712", "memory/a/b/memory.oom_control": "oom_kill_disable 0\noom_kill 1\n",
                     "pids/pids.current": "50", "pids/pids.max": "max",
                     "cpu/cpu.cfs_quota_us": "150000", "cpu/cpu.cfs_period_us": "100000",
                     "proc": "8:pids:/\n4:memory:/a/b\n1:cpu:/\n0::/\n"})
    f = C.ler_cgroup(tmp_path, str(tmp_path / "proc"))
    assert f["cgroup"] == "v1" and f["mem_anon"] == 600 and f["mem_max"] is None and f["oom_kill"] == 1
    assert f["pids"] == 50 and f["pids_max"] is None and f["cpu_cota"] == 1.5
    monkeypatch.setattr(C.os, "cpu_count", lambda: 48)
    assert C.nucleos(tmp_path, str(tmp_path / "proc")) == 1


def test_sem_cgroup_devolve_none_e_nucleos_visiveis(tmp_path, monkeypatch):
    assert C.ler_cgroup(tmp_path, str(tmp_path / "nao_existe")) is None
    monkeypatch.setattr(C.os, "cpu_count", lambda: 6)
    monkeypatch.setattr(C.os, "sched_getaffinity", lambda _p: set(range(6)))
    assert C.nucleos(tmp_path, str(tmp_path / "nao_existe")) == 6
    with C.Vigia(0.01, tmp_path, str(tmp_path / "nao_existe")) as v:
        pass
    assert v.relatorio() is None


def test_vigia_grava_pico_e_delta_de_oom(tmp_path):
    raiz, proc = _v2(tmp_path)
    with C.Vigia(0.01, raiz, proc) as v:
        time.sleep(0.05)
        _arqs(tmp_path, {"memory.current": "3000000000", "pids.current": "700",
                         "memory.events": "oom 2\noom_kill 3\n"})
        time.sleep(0.08)
        _arqs(tmp_path, {"memory.current": "1500000000", "pids.current": "200"})
    r = v.relatorio()
    assert r["oom_kill"] == 1 and r["mem_anon_pico_mb"] == 2600 and r["pids_pico"] == 700
    assert r["pids_max"] == 1000 and r["pids_peak_cgroup"] == 640 and r["cpu_cota"] == 2.0 and r["amostras"] >= 3


# ---------------------------------------------------------------- overlay marcado para o OOM
def test_overlay_marca_o_processo_do_kit(tmp_path, monkeypatch):
    marcados = []
    real = subprocess.Popen
    monkeypatch.setattr(OV.subprocess, "Popen", lambda cmd, **kw: real(["sh", "-c", 'echo \'MKSTATS {"quadros": 3}\''], **kw))
    monkeypatch.setattr(OV, "_abaixo_do_worker", lambda pid: marcados.append(pid))
    edl = {"duracao": 1.0, "motion": [{"id": "m1", "modelo": "titulo", "de": 0, "ate": 1, "props": {}}]}
    res = OV.renderizar(edl, None, tmp_path, workers=1, nice=0)
    assert res["stats"]["quadros"] == 3 and len(marcados) == 1


def test_oom_score_do_processo_filho(tmp_path):
    p = subprocess.Popen(["sleep", "5"])
    try:
        OV._abaixo_do_worker(p.pid)
        assert pathlib.Path(f"/proc/{p.pid}/oom_score_adj").read_text().strip() == PL.OOM_FILHO
    finally:
        p.kill()
        p.wait()
