"""Velocidade da entrada (27/11): quadros-chave do ingest em fatias de tempo (E6) e a imagem da análise em paralelo com a
transcrição (E5). Vídeo SINTÉTICO gerado aqui, nada baixa da internet."""
import json
import subprocess
import threading
import time

import pytest

from motor import banco, config, importar, worker
from motor.etapas import analise as AN
from motor.etapas import ingest as IN
from motor.provedores import armazenamento_de

pytestmark = pytest.mark.filterwarnings("ignore")


def _clipe(dest, dur=73, gop=37, fps=30, audio=True):
    """GOP fixo que não divide a duração nem as fatias (37 quadros = 1,233 s): as bordas caem no meio de um GOP."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={fps}:duration={dur}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
            "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    subprocess.run(cmd + [str(dest)], check=True)
    return dest


@pytest.fixture(scope="module")
def clipe(tmp_path_factory):
    return _clipe(tmp_path_factory.mktemp("e6") / "longo.mp4")


def _midia(caminho):
    return IN.ler_midia(IN.ffprobe(caminho))


def _unica(clipe, pasta, monkeypatch):
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "1")
    info = {}
    q, wav = IN.extrair(clipe, pasta, _midia(clipe), 2, info)
    assert info["fatias"] == 1
    return q, wav


# ---------------------------------------------------------------- E6: fatias
def test_fatias_mesma_lista_da_passada_unica(clipe, tmp_path, monkeypatch):
    q1, w1 = _unica(clipe, tmp_path / "u", monkeypatch)
    for k in (3, 4, 7):                                     # 73 s / 3, 4, 7: bordas desalinhadas com o GOP de 1,233 s
        monkeypatch.setenv("EDITOR_INGEST_FATIAS", str(k))
        info = {}
        qk, wk = IN.extrair(clipe, tmp_path / f"f{k}", _midia(clipe), 2, info)
        assert info["fatias"] == k, k
        assert [round(t, 3) for t, _ in qk] == [round(t, 3) for t, _ in q1], k
        assert all(p.exists() for _, p in qk) and len({p for _, p in qk}) == len(qk)
        assert wk.exists() and abs(wk.stat().st_size - w1.stat().st_size) < 4096   # o mesmo WAV, só que num processo à parte
    assert len(q1) == 60                                    # 73 s * 30 fps / 37 = 59,2 -> 60 quadros-chave


def test_mesmos_pixels_nos_quadros(clipe, tmp_path, monkeypatch):
    from PIL import Image, ImageChops
    q1, _ = _unica(clipe, tmp_path / "u", monkeypatch)
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "4")
    q4, _ = IN.extrair(clipe, tmp_path / "f", _midia(clipe), 2)
    for (_, a), (_, b) in zip(q1, q4):
        ia, ib = Image.open(a), Image.open(b)
        assert ia.size == ib.size and ImageChops.difference(ia.convert("RGB"), ib.convert("RGB")).getbbox() is None


def test_fatia_que_perde_quadro_volta_para_passada_unica(clipe, tmp_path, monkeypatch, caplog):
    q1, _ = _unica(clipe, tmp_path / "u", monkeypatch)
    real = IN._fatia

    def perde_o_primeiro(orig, pasta, i, ini, dur, com_sdr):
        r = real(orig, pasta, i, ini, dur, com_sdr)
        return r[1:] if i == 2 else r                       # a borda da fatia 2 perdeu o quadro-chave
    monkeypatch.setattr(IN, "_fatia", perde_o_primeiro)
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "4")
    info = {}
    q, _ = IN.extrair(clipe, tmp_path / "f", _midia(clipe), 2, info)
    assert info["fatias"] == 1 and "passada única" in caplog.text
    assert [round(t, 3) for t, _ in q] == [round(t, 3) for t, _ in q1]


def test_fatia_que_falha_volta_para_passada_unica(clipe, tmp_path, monkeypatch):
    q1, _ = _unica(clipe, tmp_path / "u", monkeypatch)
    real = IN._fatia
    monkeypatch.setattr(IN, "_fatia", lambda orig, pasta, i, *a: None if i == 1 else real(orig, pasta, i, *a))
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "3")
    info = {}
    q, _ = IN.extrair(clipe, tmp_path / "f", _midia(clipe), 2, info)
    assert info["fatias"] == 1 and len(q) == len(q1)


def test_quem_fatia_e_quantas():
    longo = {"tem_video": True, "duracao": 210.0}
    assert IN.fatias_para({"tem_video": True, "duracao": 60.0}) == 1          # até 60 s: passada única
    assert IN.fatias_para({"tem_video": False, "duracao": 600.0}) == 1        # só áudio: nada a fatiar
    assert 2 <= IN.fatias_para(longo) <= 4                                     # Hobby: até 4 sem a variável
    import os
    os.environ["EDITOR_INGEST_FATIAS"] = "1"
    try:
        assert IN.fatias_para(longo) == 1                                      # desliga sem deploy
        os.environ["EDITOR_INGEST_FATIAS"] = "8"
        assert IN.fatias_para(longo) == 8                                      # Pro, pela variável
        os.environ["EDITOR_INGEST_FATIAS"] = "50"
        assert IN.fatias_para(longo) == 8                                      # teto
    finally:
        del os.environ["EDITOR_INGEST_FATIAS"]


def test_conferencia_das_bordas():
    p = None
    ts = [i * 1.0 for i in range(10)]
    assert IN.fatias_conferem([(t, p) for t in ts], 10.0, [3.3, 6.6])
    sem = [t for t in ts if t != 4.0]                                          # sumiu o quadro logo depois da borda 3,3
    assert not IN.fatias_conferem([(t, p) for t in sem], 10.0, [3.3, 6.6])
    assert not IN.fatias_conferem([(t, p) for t in ts[:-3]], 10.0, [3.3])     # fim descoberto
    assert not IN.fatias_conferem([(t, p) for t in ts[3:]], 10.0, [6.6])      # começo descoberto
    dup = IN.juntar_fatias([[(0.0, "a"), (1.0, "b")], [(1.0004, "c"), (2.0, "d")]])
    assert [t for t, _ in dup] == [0.0, 1.0, 2.0]                              # repetido na borda some (1 ms)


def test_passada_unica_leva_filter_threads(clipe, tmp_path, monkeypatch):
    vistos = []
    real = subprocess.run

    def espia(cmd, *a, **k):
        vistos.append(list(cmd))
        return real(cmd, *a, **k)
    monkeypatch.setattr(IN.subprocess, "run", espia)
    _unica(clipe, tmp_path / "u", monkeypatch)
    cmd = vistos[-1]
    assert cmd[cmd.index("-filter_threads") + 1] == "2"
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "2")
    vistos.clear()
    IN.extrair(clipe, tmp_path / "f", _midia(clipe), 2)
    fat = [c for c in vistos if "-skip_frame:v" in c]
    assert len(fat) == 2 and all(c[c.index("-threads") + 1] == "1" and c[c.index("-filter_threads") + 1] == "1" for c in fat)


# ---------------------------------------------------------------- E5: imagem em paralelo com a transcrição
@pytest.fixture()
def ambiente(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "0")
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (banco.agora_iso(), banco.agora_iso()))
    return cfg, con, armazenamento_de(cfg)


class _TrFalso:
    """Transcrição falsa: espera o movimento começar (só acontece se a imagem corre em paralelo) e manda progresso."""
    nome, modelo = "falso", "f1"

    def __init__(self, mov_comecou):
        self.mov_comecou = mov_comecou
        self.viu_movimento = None

    def transcrever(self, wav, idioma="pt", palavras=True, dicas=None, progresso=None):
        self.viu_movimento = self.mov_comecou.wait(8)
        progresso(0.5)
        return {"provedor": "fixture", "modelo": "f1", "idioma": "pt", "vad": False,
                "segmentos": [{"s": 0.5, "e": 2.0, "texto": "olha a festa", "palavras": [[0.5, 1.0, "olha", 0.9]]}]}


def _rodar_analise(ambiente, tmp_path, monkeypatch, paralela: str):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_ANALISE_PARALELA", paralela)
    v = _clipe(tmp_path / "c.mp4", dur=6, gop=30)
    arm.gravar("entrada/p1/c.mp4", v)
    importar.registrar_arquivo(con, "p1", "c.mp4", "entrada/p1/c.mp4", v.stat().st_size)
    worker.main(["--ate-ocioso", "--etapas", "ingest"])

    mov_comecou = threading.Event()
    tr = _TrFalso(mov_comecou)
    real_inst, real_mov = AN._instancia, AN.movimento
    monkeypatch.setattr(AN, "_instancia", lambda tipo, c: tr if tipo == "transcricao" else real_inst(tipo, c))
    threads_mov = []

    def mov(*a, **k):
        threads_mov.append(threading.get_ident())
        mov_comecou.set()
        time.sleep(0.3)
        return real_mov(*a, **k)
    monkeypatch.setattr(AN, "movimento", mov)
    threads_banco = set()
    real_emitir = banco.emitir

    def emitir(*a, **k):                                   # a conexão sqlite é da thread do job: ninguém mais emite
        threads_banco.add(threading.get_ident())
        return real_emitir(*a, **k)
    monkeypatch.setattr(banco, "emitir", emitir)
    worker.main(["--ate-ocioso", "--etapas", "analise"])
    jobs = {j["etapa"]: j for j in banco.jobs_do_projeto(con, "p1")}
    assert jobs["analise"]["estado"] == "feito", jobs["analise"]["erro"]
    an = arm.ler_json("derivados/p1/a001/analise.json")
    return tr, threads_mov, threads_banco, an


def test_imagem_corre_junto_da_transcricao(ambiente, tmp_path, monkeypatch):
    tr, threads_mov, threads_banco, an = _rodar_analise(ambiente, tmp_path, monkeypatch, "1")
    assert tr.viu_movimento is True                              # o movimento começou enquanto a transcrição rodava
    assert len(threads_banco) == 1 and threads_mov[0] not in threads_banco   # movimento fora, progresso só na thread do job
    assert an["sinais"]["movimento"]["passo"] == 0.5 and an["transcricao"]["segmentos"]
    assert "analise_imagem" in an["tempos"] and an["sinais"]["tremor"] is not None


def test_interruptor_desligado_volta_a_serie(ambiente, tmp_path, monkeypatch):
    tr, threads_mov, threads_banco, an = _rodar_analise(ambiente, tmp_path, monkeypatch, "0")
    assert tr.viu_movimento is False                             # em série o movimento só vem depois da transcrição
    assert len(threads_banco) == 1 and threads_mov[0] in threads_banco
    assert an["sinais"]["movimento"]["passo"] == 0.5


def test_ramo_da_imagem_nunca_chama_progresso(tmp_path, monkeypatch):
    """O ramo que sobe para a thread não recebe progresso: o movimento sai com None (progresso de outra thread quebraria o
    sqlite e gravaria o cache negativo do movimento para sempre)."""
    recebidos = []
    monkeypatch.setattr(AN, "movimento", lambda arm, base, ing, progresso=None: recebidos.append(progresso) or {"passo": 0.5})

    class _VL:
        def sinais(self, q):
            return {"tremor": {}, "cenas": [], "rostos": [], "telas": [], "_detector_rostos": "x"}
    s, mov, *_ = AN._ramo_imagem(_VL(), [(0.0, tmp_path / "a.jpg")], None, "b", {"midia": {"tem_video": True}})
    assert recebidos == [None] and mov == {"passo": 0.5} and "_detector_rostos" not in s


def test_ingest_grava_fatias_no_tempo(ambiente, tmp_path, monkeypatch):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_INGEST_FATIAS", "3")
    v = _clipe(tmp_path / "l.mp4", dur=65, gop=30)
    arm.gravar("entrada/p1/l.mp4", v)
    importar.registrar_arquivo(con, "p1", "l.mp4", "entrada/p1/l.mp4", v.stat().st_size)
    worker.main(["--ate-ocioso", "--etapas", "ingest"])
    ing = arm.ler_json("derivados/p1/a001/ingest.json")
    assert ing["tempos"]["ingest_fatias"] == 3 and len(ing["derivados"]["quadros_chave"]) == 65
    ts = [q["t"] for q in ing["derivados"]["quadros_chave"]]
    assert ts == sorted(ts) and ing["derivados"]["audio_wav"] and arm.existe(ing["derivados"]["audio_wav"])
    assert json.loads(json.dumps(ing))["midia"]["gop"] == 1.0
