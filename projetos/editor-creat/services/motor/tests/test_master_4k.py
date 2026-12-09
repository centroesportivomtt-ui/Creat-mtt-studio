"""09/12: master 4K vertical depois da aprovação (motor/etapas/montagem/master.py).

O dono aprova -> job "master" na fila (prioridade 9, a última) -> a MESMA EDL remontada das gravações originais no dobro do
formato, com UMA codificação com perda (H.264 High), o áudio do filme aprovado copiado, a fonte pequena subindo em lanczos (e
registrada), o overlay do kit em --escala 2, e o disco conferido antes (recusa com frase clara). A API das versões mostra o
campo master_4k com o estado e o link. Vídeo sintético curto do ffmpeg; o formato base é pequeno (180x320 -> master 360x640)
para a suíte caber na máquina: a conta é a mesma do 1080x1920 -> 2160x3840.
"""
import json
import os
import pathlib
import shutil
import subprocess
import types

import pytest

from motor import banco, config
from motor.etapas.montagem import master as MS
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import planos as PL

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="sem ffmpeg")
W, H, FPS = 180, 320, 30


# ---------------------------------------------------------------- material
def _video(arq: pathlib.Path, s: str, dur: float = 2.5, audio: bool = False) -> str:
    cmd = [FFMPEG, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={s}:r=30:d={dur}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=f=440:d={dur}:sample_rate=48000", "-c:a", "aac", "-b:a", "128k"]
    cmd += ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", str(arq)]
    subprocess.run(cmd, check=True)
    return str(arq)


def _edl(pequena: str, grande: str) -> dict:
    """Dois planos: P1 de uma fonte 320x180 (menor que o master: sobe em lanczos), P2 de uma 1280x720 (não sobe)."""
    pl = {"cor": "neutro", "estab": "nao", "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}
    return {"versao": "1", "projeto": "p1", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": 2.0,
            "fontes": {"a": {"chave": pequena}, "b": {"chave": grande}}, "voz": [],
            "planos": [{"id": "P1", "fonte": "a", "t0": 0.0, "t1": 1.0, "s0": 0.2, **pl},
                       {"id": "P2", "fonte": "b", "t0": 1.0, "t1": 2.0, "s0": 0.2, **pl}],
            "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [], "master": {}, "origem": {}}


def _sonda(arq) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries",
                          "stream=codec_type,codec_name,profile,width,height,pix_fmt,nb_read_packets", "-of", "json", str(arq)],
                         capture_output=True, text=True, check=True).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


def _md5_audio(arq) -> str:
    return subprocess.run([FFMPEG, "-v", "error", "-i", str(arq), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"],
                          capture_output=True, text=True, check=True).stdout.strip()


def _cfg(tmp_path):
    return types.SimpleNamespace(dados=str(tmp_path / "dados"), nice=0, render_workers=1, threads=2)


# ---------------------------------------------------------------- disco
def test_disco_recusa_com_frase_clara(tmp_path, monkeypatch):
    edl = _edl("/x/a.mp4", "/x/b.mp4")
    edl["duracao"] = 60.0
    edl["planos"][1]["t1"] = 60.0
    est = MS.estimar_disco(edl)
    est1 = MS.estimar_disco(edl, fator=1)
    assert est["planos_mb"] == pytest.approx(4 * est1["planos_mb"], rel=0.01) and (est["w"], est["h"]) == (360, 640)
    pastas = {"planos": tmp_path / "pl", "buffer": tmp_path / "buf", "trabalho": tmp_path / "trab"}
    monkeypatch.setattr(PL, "livre_mb", lambda p: 300.0)
    with pytest.raises(MS.SemEspaco) as e:
        MS.conferir_disco(edl, pastas)
    msg = str(e.value)
    assert msg.startswith("Master 4K recusado: falta espaço no disco do editor") and "GB livres" in msg and "há 0.3 GB" in msg
    monkeypatch.setattr(PL, "livre_mb", lambda p: 10.0 ** 7)
    r = MS.conferir_disco(edl, pastas)
    assert len(r["discos"]) == 1 and r["discos"][0]["precisa_mb"] > est["planos_mb"]      # mesmo disco: tudo somado + reserva


def test_disco_real_1080_para_4k_de_um_minuto():
    """A conta do caso real: 60 s em 1080x1920 -> 2160x3840 pede dezenas de GB de intermediário sem perda (por isso a recusa
    antes de começar, e não no meio)."""
    edl = _edl("/x/a.mp4", "/x/b.mp4")
    edl.update(formato={"w": 1080, "h": 1920, "fps": 30}, duracao=60.0)
    edl["planos"][1]["t1"] = 60.0
    est = MS.estimar_disco(edl)
    assert (est["w"], est["h"]) == (2160, 3840)
    assert 28_000 < est["planos_mb"] < 35_000 and est["final_mb"] == 1800   # fator 0,7 (medido 0,57 a 0,69 em material granulado)


# ---------------------------------------------------------------- overlay em escala 2
def test_overlay_escala_em_fatias_com_screenshot(tmp_path, monkeypatch):
    cena = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 2.0, "camadas": [{"id": "x"}]}
    cmds = OV.comandos_escala(tmp_path / "c.json", tmp_path / "d", cena, 2, 3, 0)
    assert len(cmds) == 3
    fatias = [(round(float(c[c.index("--de") + 1]) * 30), round(float(c[c.index("--ate") + 1]) * 30)) for c in cmds]
    assert fatias == [(0, 20), (20, 40), (40, 60)]                       # contínuas, sem quadro repetido nem faltando
    assert all(c[c.index("--escala") + 1] == "2" and c[c.index("--workers") + 1] == "1" for c in cmds)
    vistos = []

    def falso(cmd, env=None):
        vistos.append((cmd, (env or {}).get("MK_BF")))
        import re
        n = 30 if "--escala" in cmd else 60
        return None, re.search(r"MKSTATS (\{.*\})", 'MKSTATS {"quadros": %d, "ms_quadro": 100, "captura": "screenshot"}' % n)
    monkeypatch.setattr(OV, "_rodar_kit", falso)
    edl = {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 2.0, "legendas": {"palavras": []},
           "motion": [{"id": "t", "modelo": "titulo", "de": 0, "ate": 2, "props": {}}]}
    r2 = OV.renderizar(edl, None, tmp_path / "ov", workers=2, nice=0, escala=2)
    assert r2["stats"]["escala"] == 2 and r2["stats"]["quadros"] == 60 and r2["stats"]["workers"] == 2
    assert [b for _, b in vistos] == ["0", "0"]                          # beginFrame ignora o deviceScaleFactor: screenshot
    r1 = OV.renderizar(edl, None, tmp_path / "ov", workers=2, nice=0)
    assert r1["dir"] != r2["dir"] and "--escala" not in vistos[-1][0]    # escala 1: o caminho de sempre, outra pasta


def _kit_de_teste():
    k = os.environ.get("EDITOR_TESTE_KIT")
    if k and (pathlib.Path(k) / "node_modules" / "gsap").exists():
        return pathlib.Path(k)
    return config.KIT if (config.KIT / "node_modules" / "gsap").exists() else None


@pytest.mark.skipif(_kit_de_teste() is None or shutil.which("node") is None, reason="kit sem node_modules nesta máquina")
def test_kit_desenha_em_4k_nativo(tmp_path, monkeypatch):
    """Com o kit de verdade: a legenda sai 2160x3840 desenhada (não ampliada): 4x os pixels com alfa e mais borda que o PNG
    1080 ampliado em lanczos."""
    import cv2
    import numpy as np
    monkeypatch.setattr(OV, "KIT", _kit_de_teste())
    edl = {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 0.4, "motion": [],
           "legendas": {"palavras": [[0.0, 0.3, "creat", 1], [0.05, 0.35, "master", 0]]}}
    r1 = OV.renderizar(edl, None, tmp_path / "ov", workers=1, nice=0)
    r2 = OV.renderizar(edl, None, tmp_path / "ov", workers=2, nice=0, escala=2)
    a = cv2.imread(OV.quadro_arquivo(r1["dir"], 8), cv2.IMREAD_UNCHANGED)
    b = cv2.imread(OV.quadro_arquivo(r2["dir"], 8), cv2.IMREAD_UNCHANGED)
    assert a.shape == (1920, 1080, 4) and b.shape == (3840, 2160, 4)
    assert (b[:, :, 3] > 0).sum() == pytest.approx(4 * (a[:, :, 3] > 0).sum(), rel=0.03)
    up = cv2.resize(a, (2160, 3840), interpolation=cv2.INTER_LANCZOS4)

    def borda(x):
        return float(np.abs(cv2.Laplacian(x[:, :, 3].astype(np.float32), cv2.CV_32F)).mean())
    assert borda(b) > 1.15 * borda(up)


# ---------------------------------------------------------------- ponta a ponta (sem fila)
def test_master_ponta_a_ponta(tmp_path):
    pequena = _video(tmp_path / "pequena.mp4", "320x180")
    grande = _video(tmp_path / "grande.mp4", "1280x720")
    final = _video(tmp_path / "final.mp4", f"{W}x{H}", dur=2.0, audio=True)       # o filme "aprovado": o som vem dele
    edl = _edl(pequena, grande)
    from motor.etapas.montagem.comum import Fontes
    rel = MS.montar_master(edl, tmp_path / "trab", Fontes(edl), _cfg(tmp_path), final_entregue=final, workers_pl=1, workers_ov=1)
    s = _sonda(rel["final"])
    v, a = s["video"], s["audio"]
    assert (v["width"], v["height"]) == (2 * W, 2 * H) and v["codec_name"] == "h264" and v["profile"] == "High"
    assert v["pix_fmt"] == "yuv420p" and int(v["nb_read_packets"]) == 60
    assert a["codec_name"] == "aac" and _md5_audio(rel["final"]) == _md5_audio(final)   # o mesmo áudio, bit a bit (copiado)
    c = rel["codificacao"]
    assert c["codificacoes_com_perda"] == 1 and c["intermediario"] == "utvideo" and c["crf"] == 14 and c["preset"] == "medium"
    assert list(rel["subidas"]) == ["P1"] and rel["subidas"]["P1"]["metodo"] == "lanczos" and rel["subidas"]["P1"]["fator"] > 3
    assert rel["fontes_abaixo_4k"] == [{"fonte": "a", "w": 320, "h": 180}] and "lanczos" in rel["avisos"][0]
    assert rel["disco"]["discos"] and rel["formato"] == {"w": 360, "h": 640, "fps": 30.0}


# ---------------------------------------------------------------- fila, etapa e API
@pytest.fixture()
def api(dados, monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    destino = dados.parent / "memoria"
    shutil.copytree(config.MEMORIA, destino)
    monkeypatch.setenv("EDITOR_MEMORIA", str(destino))
    monkeypatch.setenv("MOTOR_TOKEN", "t")
    from motor.api.app import criar
    c = TestClient(criar())
    c.headers.update({"Authorization": "Bearer t"})
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    from motor.provedores import armazenamento_de
    arm = armazenamento_de(cfg)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES ('p1','Teste master','entregue',?,?,'{}')", (t, t))
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v1','p1','entregue',?)", (t,))
    edl = _edl(_video(tmp_path / "pequena.mp4", "320x180"), _video(tmp_path / "grande.mp4", "1280x720"))
    arm.gravar("saidas/p1/v1/edl.json", pathlib.Path(_escrever(tmp_path / "edl.json", edl)))
    arm.gravar("saidas/p1/v1/final.mp4", pathlib.Path(_video(tmp_path / "final.mp4", f"{W}x{H}", dur=2.0, audio=True)))
    return types.SimpleNamespace(c=c, cfg=cfg, con=con, arm=arm)


def _escrever(arq: pathlib.Path, obj) -> str:
    arq.write_text(json.dumps(obj), encoding="utf-8")
    return str(arq)


def _worker(a):
    from motor import worker
    return worker.rodar_um(a.con, a.cfg, a.arm, "teste:1", etapas=["master"])


def _m4(a) -> dict:
    return a.c.get("/v1/projetos/p1/versoes").json()["versoes"][0]["master_4k"]


def test_aprovar_enfileira_e_a_api_mostra_o_link(api):
    assert _m4(api) is None                                              # versão não aprovada: sem campo
    r = api.c.post("/v1/projetos/p1/versoes/v1/aprovar", json={})
    assert r.status_code == 200 and r.json()["master_4k"] == {"estado": "na_fila"}
    j = [tuple(x) for x in api.con.execute("SELECT etapa, alvo, estado, prioridade FROM jobs")]
    assert j == [("master", "v1", "pendente", 9)]                        # a última da fila
    assert _m4(api)["estado"] == "na_fila" and _m4(api)["link"] is None
    assert _worker(api) is True
    m = _m4(api)
    assert m["estado"] == "pronto" and m["link"] == "/v1/arquivos/saidas/p1/v1/master_4k.mp4" and (m["w"], m["h"]) == (360, 640)
    assert m["subidas"] == 1
    assert api.c.head(m["link"]).status_code == 200
    rel = json.loads(pathlib.Path(api.arm.caminho_local("saidas/p1/v1/master_4k.json")).read_text())
    assert rel["codificacao"]["codificacoes_com_perda"] == 1
    assert api.con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "entregue"
    # nada do 4K ficou no disco de trabalho (sem perda em 4K: dezenas de GB num filme real)
    assert not (pathlib.Path(api.cfg.dados) / "tmp" / "master" / "p1" / "v1").exists()
    assert not (PL.pasta_cache(api.cfg.dados) / "_master" / "p1" / "v1").exists()
    # aprovar de novo com o mesmo EDL: o job volta e reaproveita o master pronto, sem render
    api.c.post("/v1/projetos/p1/versoes/v1/aprovar", json={})
    assert _worker(api) is True and _m4(api)["estado"] == "pronto"
    s = json.loads(api.con.execute("SELECT saida FROM jobs WHERE etapa='master'").fetchone()["saida"])
    assert s["reaproveitado"] is True


def test_sem_disco_recusa_e_o_projeto_nao_vai_a_erro(api, monkeypatch):
    api.c.post("/v1/projetos/p1/versoes/v1/aprovar", json={})
    monkeypatch.setattr(PL, "livre_mb", lambda p: 200.0)
    assert _worker(api) is True
    job = api.con.execute("SELECT estado FROM jobs WHERE etapa='master'").fetchone()
    assert job["estado"] == "falhou"                                     # definitivo: sem espaço não adianta repetir
    m = _m4(api)
    assert m["estado"] == "recusado" and m["link"] is None and m["motivo"].startswith("Master 4K recusado: falta espaço")
    assert m["frase"] == m["motivo"]
    assert api.con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "entregue"
    avisos = [r["mensagem"] for r in api.con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='aviso'")]
    assert any(x.startswith("Master 4K recusado") for x in avisos)
    assert not api.arm.existe("saidas/p1/v1/master_4k.mp4")


def test_sem_edl_guardado_ou_desligado_nao_enfileira(api, monkeypatch):
    monkeypatch.setenv("EDITOR_MASTER_4K", "0")
    r = api.c.post("/v1/projetos/p1/versoes/v1/aprovar", json={})
    assert "master_4k" not in r.json() and api.con.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"] == 0
    assert _m4(api)["estado"] == "nao_pedido"                            # aprovada, sem master: a tela diz como pedir
