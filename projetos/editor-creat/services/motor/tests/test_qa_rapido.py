"""QA mais rápido sem afrouxar nada (02/12): zona_segura e legenda_sobre_rosto dão EXATAMENTE os mesmos achados do caminho
antigo no mesmo filme; a leitura em lote dá os mesmos quadros do seek (e, se divergir, volta ao seek); as duas checagens de
imagem rodam em paralelo sem mudar o relatório; e a transcrição adiantada na montagem só é usada quando é a mesma que a
conferência faria (mesmo arquivo, mesmo transcritor)."""
from __future__ import annotations

import glob
import json
import os
import pathlib
import shutil
import subprocess
import types

import numpy as np
import pytest
import soundfile as sf

from motor.etapas import qa as QA
from motor.etapas.qa import legenda_sobre_rosto as ROSTO
from motor.etapas.qa import zona_segura as ZS

W, H, FPS = 540, 960, 30


def _yunet() -> str | None:
    for c in [os.environ.get("EDITOR_YUNET", ""), *glob.glob("/tmp/claude-0/*/modelos/face_detection_yunet_2023mar.onnx"),
              str(pathlib.Path(__file__).resolve().parents[3] / "dados" / "modelos" / "face_detection_yunet_2023mar.onnx")]:
        if c and os.path.isfile(c):
            return c
    return None


def _rosto():
    import cv2
    from skimage import data
    f = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)[20:300, 120:360]
    return cv2.resize(f, (200, int(200 * f.shape[0] / f.shape[1])))


def _video(arq, dur=8.0, w=W, h=H):
    """Rosto que sobe e desce pela faixa da legenda, sobre um degradê que anda (mesmo encode do filme final)."""
    face = _rosto()
    fh, fw = face.shape[:2]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", f"sine=d={dur}", "-shortest", "-vf", "noise=c0s=2:c0f=t+u", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(arq)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    yy, xx = np.mgrid[0:h, 0:w]
    for k in range(int(dur * FPS)):
        t = k / FPS
        b = np.empty((h, w, 3), np.uint8)
        b[..., 0] = (128 + 90 * np.sin(xx / 70.0 + t * 1.3)).astype(np.uint8)
        b[..., 1] = (110 + 70 * np.sin(yy / 90.0 - t * 0.9)).astype(np.uint8)
        b[..., 2] = 90
        cy, cx = int(h * (0.55 + 0.2 * np.sin(2 * np.pi * t / 4.0))), int(w * 0.5)
        y0, x0 = max(0, cy - fh // 2), max(0, cx - fw // 2)
        b[y0:y0 + fh, x0:x0 + fw] = face[: h - y0, : w - x0]
        p.stdin.write(b.tobytes())
    p.stdin.close()
    assert p.wait() == 0


def _overlay(d, n, w=W, h=H, fora=(), cheio=(), rgb=(), y_leg=0.62):
    """PNG do kit: faixa de legenda na altura 0,62; `fora` = quadros com texto fora da zona; `cheio` = tela cheia; `rgb` =
    PNG sem alfa. Quadros iguais seguidos viram links físicos (como o kit grava)."""
    import cv2
    d.mkdir(parents=True, exist_ok=True)
    ant = None
    for k in range(n):
        p = d / f"quadro_{k:05d}.png"
        if k in cheio:
            o = np.full((h, w, 4), 255, np.uint8)
        else:
            o = np.zeros((h, w, 4), np.uint8)
            y = int(y_leg * h)
            o[y - 30:y + 30, int(0.2 * w):int(0.8 * w)] = (255, 255, 255, 255)
            if k in fora:
                o[10:40, 5:int(0.5 * w)] = (0, 255, 255, 255)
        if k in rgb:
            cv2.imwrite(str(p), o[:, :, :3])
            ant = None
            continue
        chave = (k in cheio, k in fora)
        if ant is not None and ant[0] == chave:
            os.link(ant[1], p)
        else:
            cv2.imwrite(str(p), o)
            ant = (chave, p)


def _edl(dur, motion=None, palavras=None):
    pal = palavras if palavras is not None else [[round(0.2 + 0.3 * i, 3), round(0.45 + 0.3 * i, 3), f"p{i}"] for i in range(int((dur - 0.5) / 0.3))]
    return {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": dur, "motion": motion or [], "legendas": {"palavras": pal},
            "planos": [], "voz": []}


def _cfg(tmp_path, yunet):
    d = tmp_path / "dados"
    (d / "modelos").mkdir(parents=True, exist_ok=True)
    if yunet:
        shutil.copyfile(yunet, d / "modelos" / "face_detection_yunet_2023mar.onnx")
    return types.SimpleNamespace(dados=str(d), threads=2)


# ---------------------------------------------------------------- zona_segura: a caixa de cada PNG, agora em threads
def _zona_antiga(c):
    """O laço de antes (02/12), copiado: referência do resultado."""
    import cv2
    d = c.overlay_dir
    mot = c.edl.get("motion", []) or []
    x0, x1 = ZS.ZONA["esquerda"] - ZS.TOL, c.W - ZS.ZONA["direita"] + ZS.TOL
    y0, y1 = ZS.ZONA["topo"] - ZS.TOL, c.H - ZS.ZONA["base"] + ZS.TOL
    piores, medidos, cache = [], 0, {}
    for n in range(0, int(round(c.edl["duracao"] * c.FPS)), 3):
        t = n / c.FPS
        if any(m["modelo"] in ZS.TELA_CHEIA for m in mot if m["de"] <= t < m["ate"]):
            continue
        p = os.path.join(d, f"quadro_{n:05d}.png")
        if not os.path.exists(p):
            continue
        ino = os.stat(p).st_ino
        if ino not in cache:
            o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            if o is None or o.ndim < 3 or o.shape[2] < 4:
                cache[ino] = None
            else:
                a = o[:, :, 3] > 200
                ys, xs = np.where(a.any(1))[0], np.where(a.any(0))[0]
                if a.mean() >= ZS.CHEIO:
                    ys = xs = []
                cache[ino] = None if len(ys) == 0 else (int(xs[0]), int(ys[0]), int(xs[-1]), int(ys[-1]))
        bb = cache[ino]
        if bb is None:
            continue
        medidos += 1
        fora = max(x0 - bb[0], bb[2] - x1, y0 - bb[1], bb[3] - y1)
        if fora > 0:
            piores.append((fora, n, bb))
    piores.sort(reverse=True)
    return medidos, piores


def test_zona_segura_mesmo_resultado_do_laco_antigo(tmp_path, monkeypatch):
    dur, n = 6.0, 180
    ov = tmp_path / "ov"
    _overlay(ov, n, fora=set(range(30, 60)) | {91, 150}, cheio=set(range(120, 135)), rgb={99})
    final = tmp_path / "f.mp4"
    _video(final, dur)
    edl = _edl(dur, motion=[{"modelo": "fecho", "de": 5.0, "ate": 6.0}, {"modelo": "chip", "de": 1.0, "ate": 2.0}])
    c = QA.Conferencia(final, edl, types.SimpleNamespace(dados=str(tmp_path), threads=2), overlay_dir=str(ov), evidencias=tmp_path / "ev")
    medidos, piores = _zona_antiga(c)
    for th in ("1", "6"):
        monkeypatch.setenv("EDITOR_QA_PNG_THREADS", th)
        r = ZS.checar(c)
        assert r["ok"] is False and piores
        fora, nq, bb = piores[0]
        assert r["valor"] == {"quadros_fora": len(piores), "pior_px": int(fora), "pior_t": round(nq / FPS, 2), "caixa": list(bb)}
        assert r["detalhe"] == f"{len(piores)} quadro(s) com texto fora da zona; pior {fora} px em {nq / FPS:.2f} s"
    shutil.rmtree(ov)
    _overlay(ov, n, y_leg=0.4)                                           # tudo dentro da zona (em 540x960)
    medidos, piores = _zona_antiga(c)
    assert not piores and ZS.checar(c)["valor"] == {"quadros_medidos": medidos}


# ---------------------------------------------------------------- leitura em lote = seek, quadro a quadro
def test_quadros_em_igual_ao_seek(tmp_path):
    final = tmp_path / "f.mp4"
    _video(final, 6.0, 180, 320)
    edl = {"formato": {"w": 180, "h": 320, "fps": FPS}, "duracao": 6.0}
    c = QA.Conferencia(final, edl, types.SimpleNamespace(dados=str(tmp_path), threads=2), evidencias=tmp_path / "ev")
    rng = np.random.default_rng(7)
    ts = sorted({*np.round(np.arange(0.013, 6.2, 0.5), 6), *np.round(rng.uniform(0, 6.1, 40), 6), 1.0, 2.0, 1 / 3, 5.99, 6.0, 6.05})
    lote = list(c.quadros_em(ts))
    assert [t for t, _ in lote] == ts
    for t, q in lote:
        ref = c.quadro(t)
        assert (ref is None) == (q is None), t
        if ref is not None:
            assert np.array_equal(ref, q), t


def test_lote_que_diverge_do_seek_levanta(tmp_path, monkeypatch):
    final = tmp_path / "f.mp4"
    _video(final, 3.0, 180, 320)
    edl = {"formato": {"w": 180, "h": 320, "fps": FPS}, "duracao": 3.0}
    c = QA.Conferencia(final, edl, types.SimpleNamespace(dados=str(tmp_path), threads=2), evidencias=tmp_path / "ev")
    monkeypatch.setattr(c, "indice_quadro", lambda t: int(t * FPS) + 3)        # mapa errado: a conferência pega
    with pytest.raises(QA.LoteDivergiu):
        list(c.quadros_em([0.1 * i for i in range(10)]))


# ---------------------------------------------------------------- legenda_sobre_rosto: mesmos achados, mais rápido
@pytest.fixture
def rosto_material(tmp_path):
    y = _yunet()
    if not y:
        pytest.skip("YuNet não está nesta máquina (o teste não baixa modelo)")
    dur = 8.0
    final = tmp_path / "f.mp4"
    _video(final, dur)
    ov = tmp_path / "ov"
    _overlay(ov, int(dur * FPS), rgb={36, 66})
    cfg = _cfg(tmp_path, y)
    c = QA.Conferencia(final, _edl(dur), cfg, overlay_dir=str(ov), evidencias=tmp_path / "ev")
    return c


def test_legenda_sobre_rosto_lote_igual_ao_antigo(rosto_material, monkeypatch):
    c = rosto_material
    from motor.provedores.visao_local import DetectorRostos
    det = DetectorRostos(c.cfg)
    assert det.nome == "yunet"
    amostra = ROSTO._amostra(c, c.palavras_legenda())
    antigo = ROSTO._medir_em_serie(c, det, amostra)
    for th in ("1", "4"):
        monkeypatch.setenv("EDITOR_QA_IMAGEM_THREADS", th)
        assert ROSTO._medir_em_lote(c, det, amostra) == antigo
    assert antigo[0], "o vídeo de teste tem de ter rosto embaixo da legenda (senão a comparação não prova nada)"
    assert antigo[1] == len(amostra) - 2                                     # os dois PNG sem alfa não contam
    monkeypatch.setenv("EDITOR_QA_ROSTO_LOTE", "0")
    r_antigo = ROSTO.checar(c)
    monkeypatch.setenv("EDITOR_QA_ROSTO_LOTE", "1")
    assert ROSTO.checar(c) == r_antigo and r_antigo["ok"] is False


def test_legenda_sobre_rosto_volta_ao_seek_se_o_lote_diverge(rosto_material, monkeypatch):
    c = rosto_material
    monkeypatch.setenv("EDITOR_QA_ROSTO_LOTE", "0")
    ref = ROSTO.checar(c)
    monkeypatch.setenv("EDITOR_QA_ROSTO_LOTE", "1")
    monkeypatch.setattr(c, "indice_quadro", lambda t: int(t * FPS) + 2)
    assert ROSTO.checar(c) == ref


def test_conferir_com_imagem_em_paralelo_igual_ao_serie(rosto_material, monkeypatch):
    c = rosto_material
    rels = []
    for v in ("0", "1"):
        monkeypatch.setenv("EDITOR_QA_IMAGEM_PARALELA", v)
        r = QA.conferir(c.final, c.edl, c.cfg, overlay_dir=c.overlay_dir, evidencias=c.evid,
                        so=["duracao", "zona_segura", "legenda_sobre_rosto"])
        for x in r["checagens"]:
            x["detalhe"] = x["detalhe"].rsplit(" [", 1)[0]                   # o tempo de cada checagem muda, o resto não
        r.pop("tempo_s")
        rels.append(r)
    assert rels[0] == rels[1]
    assert [x["id"] for x in rels[1]["checagens"]] == ["duracao", "zona_segura", "legenda_sobre_rosto"]


# ---------------------------------------------------------------- transcrição adiantada na montagem
class Falso:
    concorrente = True
    nome = "falso"
    modelo = "m1"
    chamadas: list = []  # noqa: RUF012

    def __init__(self, cfg, *, threads=None, trabalhadores=1):
        pass

    def transcrever(self, wav, idioma="pt", palavras=True, **k):
        x, _ = sf.read(str(wav), dtype="float32")
        Falso.chamadas.append(pathlib.Path(wav).name)
        s = float(np.abs(x).sum())
        return {"segmentos": [{"s": 0.0, "e": 1.0, "texto": f"soma {s:.3f}", "palavras": [[0.0, 1.0, f"s{s:.3f}", 0.9]]}]}


@pytest.fixture
def falso(monkeypatch):
    Falso.chamadas = []
    import motor.provedores as P
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg: Falso(cfg))
    monkeypatch.setenv("EDITOR_QA_PARALELO", "3")
    monkeypatch.setenv("EDITOR_QA_THREADS", "3")
    return Falso


def _wav(p, seg, amp, seed):
    sf.write(str(p), np.random.default_rng(seed).normal(0, amp, int(seg * 16000)).astype(np.float32), 16000, subtype="PCM_16")
    return p


def test_escuta_adiantada_e_usada_so_quando_bate(tmp_path, falso):
    mix = _wav(tmp_path / "mix.wav", 2, 0.1, 1)
    dire = _wav(tmp_path / "dir.wav", 2, 0.01, 3)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 2.0, "voz": [], "planos": []}
    cfg = types.SimpleNamespace(dados=str(tmp_path), threads=2)
    r = QA.adiantar_escuta(edl, cfg, mix=mix, stems={"direto": dire}, pasta=tmp_path / "previo")
    assert sorted(r["nomes"]) == ["mix", "stem_direto"] and pathlib.Path(r["arquivo"]).is_file()
    previas = QA.carregar_previas(r["arquivo"])
    feitas = len(falso.chamadas)
    # a conferência sem prévia e com prévia dá o MESMO texto; com prévia, não transcreve de novo
    c0 = QA.Conferencia(tmp_path / "x.mp4", edl, cfg, mix=mix, stems={"direto": dire}, evidencias=tmp_path / "e0")
    sem = (c0.transcrever("mix", mix), c0.transcrever("stem_direto", dire, normalizar_nivel=True))
    c1 = QA.Conferencia(tmp_path / "x.mp4", edl, cfg, mix=mix, stems={"direto": dire}, evidencias=tmp_path / "e1", previas=previas)
    antes = len(falso.chamadas)
    com = (c1.transcrever("mix", mix), c1.transcrever("stem_direto", dire, normalizar_nivel=True))
    assert json.loads(json.dumps(list(sem))) == list(com) and len(falso.chamadas) == antes and feitas == 2
    # arquivo mudou (outro mix), nivelamento diferente ou outro transcritor: a prévia não vale e a conferência transcreve
    _wav(mix, 2, 0.2, 9)
    c2 = QA.Conferencia(tmp_path / "x.mp4", edl, cfg, mix=mix, evidencias=tmp_path / "e2", previas=previas)
    assert c2.previa("mix", mix) is None
    assert c2.transcrever("mix", mix)["segmentos"][0]["texto"] != com[0]["segmentos"][0]["texto"]
    c3 = QA.Conferencia(tmp_path / "x.mp4", edl, cfg, stems={"direto": dire}, evidencias=tmp_path / "e3", previas=previas)
    assert c3.previa("stem_direto", dire, False) is None and c3.previa("stem_direto", dire, True) is not None
    Falso.modelo = "m2"
    try:
        assert QA.Conferencia(tmp_path / "x.mp4", edl, cfg, evidencias=tmp_path / "e4", previas=previas).previa("stem_direto", dire, True) is None
    finally:
        Falso.modelo = "m1"


def test_escuta_adiantada_sem_transcritor_local_nao_faz_nada(tmp_path, monkeypatch):
    import motor.provedores as P

    class Pago:
        concorrente = False

        def transcrever(self, *a, **k):
            raise AssertionError("nada pago roda na montagem")
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg: Pago())
    mix = _wav(tmp_path / "mix.wav", 1, 0.1, 1)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "voz": [], "planos": []}
    assert QA.adiantar_escuta(edl, types.SimpleNamespace(dados=str(tmp_path), threads=2), mix=mix, stems={}, pasta=tmp_path / "p") == {}


def test_cobertura_sintonia_lote_igual_ao_seek(rosto_material):
    from motor.etapas.qa import cobertura_sintonia as CS
    from motor.provedores.visao_local import DetectorRostos
    c = rosto_material
    det = DetectorRostos(c.cfg)
    planos = {"A": CS.tempos_amostra([(0.0, 3.1)]), "B": CS.tempos_amostra([(2.5, 2.9), (4.0, 7.9)]), "C": CS.tempos_amostra([(7.5, 8.4)])}
    caixas = CS._caixas_em(c, det, [t for ts in planos.values() for t in ts])
    for i, ts in planos.items():
        antigo, novo = CS.medir_rosto(c, det, ts), CS.medir_rosto_de(caixas, ts)
        assert {k: v for k, v in antigo.items() if k != "quadro"} == {k: v for k, v in novo.items() if k != "quadro"}, i
        if antigo["quadro"] is None:
            assert novo["quadro"] is None
        else:
            assert antigo["quadro"][0] == novo["quadro"][0] and np.array_equal(antigo["quadro"][1], c.quadro(novo["quadro"][0]))
    assert any(CS.medir_rosto_de(caixas, ts)["fracao"] for ts in planos.values())


# ---------------------------------------------------------------- o rosto grande no quadro cheio (23/12)
class _YunetFalso:
    """Os dois limites medidos no YuNet de verdade: não vê rosto com mais de ~650 px nem rosto amassado."""
    yunet, nome = True, "yunet"

    def __init__(self, *a, **k):
        pass

    def detectar(self, q):
        ys, xs = np.flatnonzero((q[..., 2] > 200).any(1)), np.flatnonzero((q[..., 2] > 200).any(0))
        h, w = ys[-1] - ys[0] + 1, xs[-1] - xs[0] + 1
        if h > 650 or not 0.6 < w / h < 0.9:
            return []
        return [[xs[0] / q.shape[1], ys[0] / q.shape[0], w / q.shape[1], h / q.shape[0], 0.9]]


@pytest.mark.parametrize("w,h,rosto", [(1080, 1920, 900), (1920, 1080, 900), (1920, 1080, 400), (1080, 1350, 900), (540, 960, 300)])
def test_close_nao_some_da_conferencia(monkeypatch, w, h, rosto):
    from motor.provedores import visao_local as VL
    monkeypatch.setattr(VL, "DetectorRostos", _YunetFalso)
    q, lr = np.zeros((h, w, 3), np.uint8), int(rosto * 0.75)
    y0, x0 = (h - rosto) // 2, (w - lr) // 2
    q[y0:y0 + rosto, x0:x0 + lr] = 255
    assert ZS.rostos_fora_da_zona(None, w, h, 30.0, 1.0, "m", ler=lambda t: q)["com_rosto"] == 1
    c, letra = types.SimpleNamespace(W=w, H=h), np.ones((h, w), bool)
    (a,) = ROSTO._achados_no_quadro(_YunetFalso(), q, letra, c, 1.0)
    assert a["rosto"] == pytest.approx([y0 / h, (y0 + rosto) / h], abs=0.005)            # a caixa volta na escala do quadro


@pytest.mark.real
def test_close_nao_some_com_o_yunet_de_verdade():
    modelo = _yunet()
    if not modelo:
        pytest.skip("YuNet não está nesta máquina (o teste não baixa modelo)")
    pytest.importorskip("skimage")
    import cv2
    from motor.provedores.visao_local import DetectorRostos
    det = DetectorRostos(None, modelo=modelo)
    for w, h in ((1080, 1920), (1920, 1080), (1080, 1350)):
        f = _rosto()[20:220, 20:180]
        e = min(h / f.shape[0], w / f.shape[1])
        g = cv2.resize(f, None, fx=e, fy=e)[:h, :w]
        q = np.full((h, w, 3), 90, np.uint8)
        y0, x0 = (h - g.shape[0]) // 2, (w - g.shape[1]) // 2
        q[y0:y0 + g.shape[0], x0:x0 + g.shape[1]] = g
        assert ZS.rostos_no_quadro(det, q), (w, h)
