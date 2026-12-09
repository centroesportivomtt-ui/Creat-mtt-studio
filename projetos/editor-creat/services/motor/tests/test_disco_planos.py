"""09/12: três pendências da revisão de 03/12 do motor.

Item 4 (disco na montagem dos planos): fator 0,7, orçamento que desconta o que ainda falta gravar, ENOSPC no meio do
intermediário sem perda refaz o plano em H.264 (e registra), e sem espaço nem para o H.264 para com disco.DiscoCheio.
Item 6 (cache de planos): o órfão <dados>/cache/planos sai uma vez; os planos do filme atual são tocados antes da expulsão.
/saude: a linha "trabalho" (o que o worker faz agora e quantos na fila), só leitura e sem quebrar a saúde.
"""
import json
import os
import pathlib
import shutil
import stat
import subprocess
import time
import types

import pytest

from motor import banco, config, disco
from motor.etapas.montagem import planos as PL

FFMPEG = shutil.which("ffmpeg")
FMT = {"w": 1080, "h": 1920, "fps": 30}


class _Fontes:
    def video(self, f): return f"/x/{f}.mov"
    def assinatura(self, f): return f
    def offset(self, f): return 0.0


def _edl(n=3, fonte="A"):
    return {"formato": {"w": 270, "h": 480, "fps": 30},
            "planos": [{"id": f"P{i}", "fonte": fonte, "s0": 0.0, "t0": float(i), "t1": float(i + 1), "estab": "nao"} for i in range(n)]}


@pytest.fixture(autouse=True)
def _resto_limpo(monkeypatch):
    monkeypatch.setattr(PL, "_RESTO", {"mb": 0.0, "cache": None})


# ---------------------------------------------------------------- item 4: orçamento
def test_fator_sem_perda_cobre_o_pior_medido():
    assert PL.FATOR_SEM_PERDA >= 0.69
    assert PL.mb_intermediario(100, FMT) == pytest.approx(100 * 1080 * 1920 * 3 * 0.7 / 1e6)
    assert PL.mb_intermediario(100, FMT, PL.H264) < PL.mb_intermediario(100, FMT) / 10


def test_cada_tarefa_leva_o_que_ainda_falta_gravar():
    fmt = {"w": 270, "h": 480, "fps": 30}
    tarefas = [({"id": f"P{i}", "t0": 0.0, "t1": 1.0}, "a", 0.0, f"/c/{i}.mkv", fmt, 5) for i in range(3)]
    um = PL.mb_intermediario(30, fmt)
    com = PL.com_resto(tarefas)
    assert [t[0]["_resto_mb"] for t in com] == pytest.approx([3 * um, 2 * um, um], abs=0.1)
    assert len(com[0]) == 6 and com[0][1:] == tarefas[0][1:] and "_resto_mb" not in tarefas[0][0]


def test_buffer_desconta_o_intermediario_que_falta_no_mesmo_disco(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setenv("EDITOR_BUFFER_DIR", str(tmp_path))
    monkeypatch.setenv("EDITOR_RESERVA_DISCO_MB", "100")
    precisa = 2 * 100 * 1080 * 1920 * 3 / 1e6
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 100 + precisa + 50)
    b = PL.Buffer.escolher(100, 1080, 1920)
    assert b.modo == "disco"
    b.fechar()
    PL._RESTO.update(mb=500.0, cache=str(tmp_path))            # mesmo disco: os 500 MB que faltam gravar não cabem junto
    b = PL.Buffer.escolher(100, 1080, 1920)
    assert b.modo == "jpeg" and "500 MB ainda por gravar" in b.motivo
    outro = tmp_path / "outro"
    outro.mkdir()
    monkeypatch.setattr(PL, "_dispositivo", lambda p: 1 if str(p).startswith(str(outro)) else 2)
    PL._RESTO.update(cache=str(outro))                         # cache em outro disco: o buffer não desconta nada
    b = PL.Buffer.escolher(100, 1080, 1920)
    assert b.modo == "disco"
    b.fechar()


def test_plano_que_nao_cabe_mais_vai_direto_para_o_h264(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_RESERVA_DISCO_MB", "100")
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 1000.0)
    feitos = []
    monkeypatch.setattr(PL, "render_plano", lambda p, a, o, s, f, n: feitos.append(s) or {"id": p["id"]})
    saida = str(tmp_path / "abc.mkv")
    p = {"id": "P1", "t0": 0.0, "t1": 1.0}
    assert "queda_disco" not in PL._trabalho(({**p, "_resto_mb": 800.0}, "a", 0.0, saida, FMT, 0))   # 800 + 100 <= 1000
    info = PL._trabalho(({**p, "_resto_mb": 1500.0}, "a", 0.0, saida, FMT, 0))
    assert feitos == [saida, str(tmp_path / "abc.mp4")]
    assert info["arquivo"].endswith("abc.mp4") and "1500 MB ainda por gravar" in info["queda_disco"]
    assert info["queda_disco"] in info["aviso"]


def test_enospc_reconhecido_por_errno_e_pelo_ffmpeg():
    assert PL.sem_espaco(OSError(28, "x"))
    assert PL.sem_espaco(RuntimeError("plano P1: encode falhou: av_interleaved_write_frame(): No space left on device"))
    assert PL.sem_espaco(None, b"[matroska] Error writing: No space left on device")
    assert not PL.sem_espaco(RuntimeError("leitura truncada"), b"Invalid data")


def _ffmpeg_que_enche(pasta: pathlib.Path) -> pathlib.Path:
    """ffmpeg do PATH que, só no encode do intermediário sem perda (.tmp.mkv), começa a gravar e morre com ENOSPC."""
    pasta.mkdir()
    sh = pasta / "ffmpeg"
    sh.write_text(f"""#!/bin/sh
for a in "$@"; do
  case "$a" in *.tmp.mkv) head -c 300000 > /dev/null; : > "$a"; echo "$a: No space left on device" >&2; exit 1;; esac
done
exec {FFMPEG} "$@"
""")
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC)
    return pasta


@pytest.mark.skipif(not FFMPEG, reason="sem ffmpeg")
def test_enospc_no_meio_do_intermediario_refaz_o_plano_em_h264(tmp_path, monkeypatch):
    fonte = tmp_path / "a.mp4"
    subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(fonte)], check=True)
    monkeypatch.setenv("PATH", f"{_ffmpeg_que_enche(tmp_path / 'bin')}{os.pathsep}{os.environ['PATH']}")
    cache = tmp_path / "cache"
    cache.mkdir()
    p = {"id": "P1", "fonte": "a", "t0": 0.0, "t1": 1.0, "s0": 0.2, "vel": 1.0, "cor": "mesa", "estab": "nao",
         "enquadre": [[0, 1.1, 0.5, 0.5], [1, 1.2, 0.5, 0.5]]}
    info = PL._trabalho(({**p, "_resto_mb": 50.0}, str(fonte), 0.0, str(cache / "k.mkv"), {"w": 180, "h": 320, "fps": 30}, 0))
    assert "erro" not in info, info
    assert info["arquivo"] == str(cache / "k.mp4") and info["intermediario"] == "h264"
    assert "encheu no meio do intermediário" in info["queda_disco"]
    clipes = sorted(f.name for f in cache.iterdir() if f.suffix in (".mkv", ".mp4") or ".tmp" in f.name)
    assert clipes == ["k.mp4"], "o parcial .mkv saiu e o H.264 ficou"


def test_montagem_usa_o_clipe_da_queda_e_registra(tmp_path, monkeypatch):
    def trabalho(t):
        alt = PL.destino_h264(t[3])
        return {"id": t[0]["id"], "arquivo": alt, "queda_disco": "o disco do cache encheu", "aviso": "o disco do cache encheu"} \
            if t[0]["id"] == "P1" else {"id": t[0]["id"]}
    monkeypatch.setattr(PL, "_trabalho", trabalho)
    est = {}
    res = PL.renderizar(_edl(), _Fontes(), tmp_path, workers=1, estatisticas=est)
    assert res["P1"]["arquivo"].endswith(".mp4") and res["P0"]["arquivo"].endswith(".mkv")
    assert est["intermediario"]["quedas_disco"] == [{"id": "P1", "motivo": "o disco do cache encheu"}]
    assert "refeito(s) em H.264" in est["intermediario"]["motivo"]
    from motor.etapas.montagem import intermediario_planos
    im = intermediario_planos(est, res)
    assert im["codec"] == "misto" and "disco do cache encheu no meio da montagem" in im["aviso"]


def test_sem_espaco_nem_para_o_h264_para_com_disco_cheio(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "_trabalho", lambda t: {"id": t[0]["id"], "erro": "OSError: [Errno 28] No space left on device",
                                                    "sem_espaco": True})
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 10.0)
    with pytest.raises(disco.DiscoCheio, match=r"^disco cheio: liberei 0,0 GB, faltam 0,9 GB$") as e:   # 1024 MB de reserva + o H.264 - 10 MB livres
        PL.renderizar(_edl(), _Fontes(), tmp_path, workers=1)
    assert e.value.planos == ["P0", "P1", "P2"]


def test_erro_comum_continua_runtime_error(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "_trabalho", lambda t: {"id": t[0]["id"], "erro": "RuntimeError: arquivo corrompido"})
    with pytest.raises(RuntimeError, match="arquivo corrompido"):
        PL.renderizar(_edl(), _Fontes(), tmp_path, workers=1)


# ---------------------------------------------------------------- item 6: cache
def _esparso(p: pathlib.Path, mb: int, idade_s: float):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(mb * 1_000_000)                             # tamanho lógico, sem ocupar o disco
    t = time.time() - idade_s
    os.utime(p, (t, t))


def test_planos_do_filme_atual_sao_tocados_antes_da_expulsao(dados, monkeypatch, tmp_path):
    from motor.etapas import montagem as M
    cache = tmp_path / "planos"
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(cache))
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_MB", "200")
    dados.mkdir(parents=True, exist_ok=True)
    edl = _edl(2)
    res, _ = PL._a_fazer(edl, _Fontes(), cache, tocar=False)
    meus = [pathlib.Path(v["arquivo"]) for v in res.values()]
    for f in meus:
        _esparso(f, 100, 3 * 86400)                            # do filme reeditado: os mais antigos do cache
    outros = [cache / f"outro{i}.mkv" for i in range(3)]
    for f in outros:
        _esparso(f, 100, 86400)
    cfg = types.SimpleNamespace(dados=str(dados))
    out = M.limpar_cache_planos(cfg, edl, _Fontes())
    assert out["tocados"] == 2
    assert all(f.exists() for f in meus), "os planos do filme atual nunca saem primeiro"
    assert not any(f.exists() for f in outros)


def test_cache_orfao_no_volume_sai_uma_vez(dados, monkeypatch, tmp_path):
    from motor.etapas import montagem as M
    antigo = pathlib.Path(dados) / "cache" / "planos"
    _esparso(antigo / "velho.mkv", 5, 0)
    _esparso(antigo / "reframe" / "x.json", 1, 0)
    cfg = types.SimpleNamespace(dados=str(dados))
    monkeypatch.delenv("EDITOR_CACHE_PLANOS_DIR", raising=False)
    assert M.limpar_cache_planos(cfg)["orfao"] == 0 and antigo.is_dir(), "sem a variável, o do volume é o cache em uso"
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(antigo))
    assert M.limpar_cache_planos(cfg)["orfao"] == 0 and antigo.is_dir(), "apontando para ele mesmo, fica"
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(antigo / "sub"))
    assert PL.limpar_cache_orfao(dados) == 0 and antigo.is_dir(), "a pasta atual dentro da antiga, fica"
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(tmp_path / "efemero"))
    assert M.limpar_cache_planos(cfg)["orfao"] == 6_000_000
    assert not antigo.exists()
    assert M.limpar_cache_planos(cfg)["orfao"] == 0


def test_env_example_do_deploy_tem_as_variaveis_e_nenhum_segredo():
    txt = (pathlib.Path(__file__).resolve().parents[3] / "deploy" / ".env.example").read_text(encoding="utf-8")
    linhas = dict(l.split("=", 1) for l in txt.splitlines() if l and not l.startswith("#"))
    for v in ("EDITOR_CACHE_PLANOS_DIR", "EDITOR_CACHE_PLANOS_MB", "EDITOR_BUFFER_DIR", "EDITOR_PLANO_RAM_MB", "EDITOR_INTERMEDIARIO",
              "EDITOR_RESERVA_DISCO_MB", "EDITOR_DISCO_MIN_GB_MONTAGEM", "EDITOR_DISCO_MIN_GB_MASTER", "EDITOR_MASTER_4K",
              "EDITOR_NOVIDADES", "EDITOR_ORIGEM_SITE", "EDITOR_CONVERSA_CEREBRO", "EDITOR_VERTEX_KEY"):
        assert v in linhas, v
    for segredo in ("EDITOR_VERTEX_KEY", "EDITOR_ANTHROPIC_KEY", "MOTOR_TOKEN", "R2_SECRET_ACCESS_KEY", "EDITOR_SEGREDO_SESSAO"):
        assert linhas[segredo] == "", segredo


# ---------------------------------------------------------------- /saude: trabalho
def test_saude_diz_o_que_o_worker_faz_agora(dados, monkeypatch):
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES (?,?,?,?,?)", ("p1", "Super Kal", t, t, "{}"))
    banco.enfileirar(con, "montagem", "p1", "v2")
    banco.enfileirar(con, "qa", "p1", "v1")
    banco.enfileirar(con, "analise", "p2", None)
    con.execute("UPDATE jobs SET estado='rodando', atualizado=? WHERE etapa='montagem'", (time.time() - 75,))
    d = TestClient(criar()).get("/v1/saude").json()
    assert d["ok"] is True
    tr = d["trabalho"]
    assert tr["na_fila"] == 2
    assert len(tr["rodando"]) == 1
    r = tr["rodando"][0]
    assert (r["projeto"], r["nome"], r["etapa"], r["alvo"]) == ("p1", "Super Kal", "montagem", "v2") and 74 <= r["ha_s"] <= 90


def test_saude_segue_com_o_banco_quebrado(dados, monkeypatch):
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    cfg = config.carregar()
    pathlib.Path(cfg.banco).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(cfg.banco).write_bytes(b"isto nao e um banco sqlite" * 100)
    d = TestClient(criar()).get("/v1/saude").json()
    assert d["ok"] is True and d["trabalho"] is None
