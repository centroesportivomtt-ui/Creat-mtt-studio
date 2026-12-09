"""09/12: limpeza de imagem em gravação escura ou noturna (planos.py, `limpeza_do_plano` / `filtro_limpeza`).

Plano cuja luz média (a régua da análise: `sinais.cenas[].luz`, ou o signalstats do ffmpeg sem análise) fica abaixo de 0,28
ganha atadenoise + hqdn3d no formato da fonte, com força proporcional ao escuro; o plano claro não muda (nem a chave do cache).
A decisão fica gravada em edl.origem.limpeza_imagem. Vídeo sintético curto do ffmpeg: barras paradas, escurecidas, com ruído
temporal de sensor (o mesmo plano parado mede o ruído pela diferença entre quadros e o detalhe pela média no tempo).
"""
import json
import pathlib
import shutil
import subprocess

import numpy as np
import pytest

from motor.etapas.montagem import comp as C
from motor.etapas.montagem import planos as PL
from motor.etapas.montagem.comum import Fontes

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="sem ffmpeg")
W, H, FPS = 180, 320, 30


def _fonte(arq: pathlib.Path, escura: bool, dur: float = 1.5) -> str:
    """Barras paradas 640x360 com ruído temporal (alls=22, t+u). Escura: luma comprimida para ~15% da faixa."""
    vf = ("lutyuv=y=16+(val-16)*0.22:u=128+(val-128)*0.5:v=128+(val-128)*0.5," if escura else "") + "noise=alls=22:allf=t+u"
    subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"smptebars=s=640x360:r=30:d={dur}",
                    "-vf", vf, "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", str(arq)], check=True)
    return str(arq)


def _plano(**k) -> dict:
    p = {"id": "P1", "fonte": "a", "t0": 0.0, "t1": 1.0, "s0": 0.2, "vel": 1.0, "cor": "neutro", "estab": "nao",
         "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}
    p.update(k)
    return p


def _edl(arq: str, **k) -> dict:
    return {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "fontes": {"a": {"chave": arq}}, "planos": [_plano(**k)]}


def _quadros(arq) -> np.ndarray:
    return np.stack([q.astype(np.float32) for q in C.leitor(str(arq), W, H)])


# ---------------------------------------------------------------- régua e filtro
def test_forca_proporcional_ao_escuro():
    assert PL.forca_limpeza(None) == 0 and PL.forca_limpeza(0.28) == 0 and PL.forca_limpeza(0.6) == 0
    fs = [PL.forca_limpeza(x) for x in (0.27, 0.22, 0.16, 0.10, 0.06, 0.01)]
    assert fs == sorted(fs) and fs[0] == PL.FORCA_MINIMA and fs[-2] == 1.0 and fs[-1] == 1.0


def test_filtro_moderado_e_valido_no_ffmpeg(tmp_path):
    """A luma espacial do hqdn3d nunca passa de 3 (o padrão do filtro é 4: a pele mantém textura); a string roda no ffmpeg em
    8 e 10 bits."""
    for f in (0.2, 0.6, 1.0):
        fil = PL.filtro_limpeza(f)
        ls = float(fil.split("hqdn3d=")[1].split(":")[0])
        assert ls <= 3.0 and fil.startswith("atadenoise=")
        for pix in ("yuv420p", "yuv420p10le"):
            r = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:d=0.3", "-vf", f"format={pix},{fil}",
                                "-f", "null", "-"], capture_output=True, text=True)
            assert r.returncode == 0, r.stderr


def test_luz_da_analise_pesada_pela_sobreposicao():
    an = {"sinais": {"cenas": [{"t0": 0, "t1": 2, "luz": 0.10}, {"t0": 2, "t1": 10, "luz": 0.50}, {"t0": 10, "t1": 12, "luz": None}]}}
    assert PL.luz_da_analise(an, 1.0, 3.0) == pytest.approx(0.30)
    assert PL.luz_da_analise(an, 0.5, 1.5) == pytest.approx(0.10)
    assert PL.luz_da_analise(an, 10.5, 11.0) is None and PL.luz_da_analise(None, 0, 1) is None


# ---------------------------------------------------------------- decisão por plano e registro no EDL
def test_decide_pela_analise_e_sem_ela_pelo_signalstats(tmp_path):
    escura = _fonte(tmp_path / "escura.mp4", True)
    clara = _fonte(tmp_path / "clara.mp4", False)
    # sem analise.json: mede com o signalstats
    lz = PL.limpeza_do_plano(_plano(), Fontes(_edl(escura)), nice=0)
    assert lz and lz["fonte"] == "signalstats" and lz["luz"] < 0.2 and lz["forca"] > 0.5, lz
    assert PL.limpeza_do_plano(_plano(), Fontes(_edl(clara)), nice=0) is None
    # com analise.json ao lado do vídeo, vale a luz da análise (a mesma régua da etapa de análise)
    (tmp_path / "analise.json").write_text(json.dumps({"sinais": {"cenas": [{"t0": 0, "t1": 5, "luz": 0.20}]}}))
    lz = PL.limpeza_do_plano(_plano(), Fontes(_edl(clara)), nice=0)
    assert lz["fonte"] == "analise" and lz["luz"] == pytest.approx(0.20) and lz["forca"] == PL.forca_limpeza(0.20)


def test_registra_no_edl_origem_e_e_idempotente(tmp_path):
    escura = _fonte(tmp_path / "escura.mp4", True)
    clara = _fonte(tmp_path / "clara.mp4", False)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 2.0, "fontes": {"a": {"chave": escura}, "b": {"chave": clara}},
           "planos": [_plano(id="P1"), _plano(id="P2", fonte="b", t0=1.0, t1=2.0)], "origem": {"cerebro": "x"}}
    reg = PL.registrar_limpeza(edl, Fontes(edl), nice=0)
    assert list(reg["planos"]) == ["P1"] and edl["origem"]["limpeza_imagem"] is reg and edl["origem"]["cerebro"] == "x"
    assert reg["algo"] == PL.ALGO_LIMPEZA and reg["planos"]["P1"]["fonte"] == "signalstats"
    reg["planos"]["P1"]["forca"] = 0.5                       # a decisão gravada vale (o master remonta com ela)
    assert PL.registrar_limpeza(edl, Fontes(edl), nice=0)["planos"]["P1"]["forca"] == 0.5
    res, tarefas = PL._a_fazer(edl, Fontes(edl), tmp_path / "cache", tocar=False)
    assert res["P1"]["limpeza"]["forca"] == 0.5 and "limpeza" not in res["P2"]
    assert [t[0].get("limpeza", {}).get("forca") for t in tarefas] == [0.5, None]


# ---------------------------------------------------------------- render: menos ruído, mesma luz, detalhe mantido
def test_render_do_plano_escuro_limpa_sem_lavar(tmp_path, monkeypatch):
    escura = _fonte(tmp_path / "escura.mp4", True)
    edl = _edl(escura)
    limpo = PL.renderizar(edl, Fontes(edl), tmp_path / "c1", workers=1, nice=0)["P1"]
    assert limpo["limpeza"]["forca"] > 0.5
    monkeypatch.setattr(PL, "LIMIAR_ESCURO", 0.0)            # o mesmo plano sem limpeza (outra chave de cache)
    cru = PL.renderizar(edl, Fontes(edl), tmp_path / "c2", workers=1, nice=0)["P1"]
    assert "limpeza" not in cru and cru["arquivo"] != limpo["arquivo"]
    a, b = _quadros(cru["arquivo"]), _quadros(limpo["arquivo"])
    assert len(a) == len(b) == 30
    ruido_a = float(np.abs(np.diff(a, axis=0)).mean())       # imagem parada: o que muda de um quadro ao outro é ruído
    ruido_b = float(np.abs(np.diff(b, axis=0)).mean())
    media_a, media_b = float(a.mean()), float(b.mean())
    m_a, m_b = a[8:].mean(0), b[8:].mean(0)                  # média no tempo: sobra o detalhe da imagem, sem o ruído
    import cv2
    borda_a = float(np.abs(cv2.Laplacian(cv2.cvtColor(m_a.astype(np.uint8), cv2.COLOR_BGR2GRAY), cv2.CV_32F)).mean())
    borda_b = float(np.abs(cv2.Laplacian(cv2.cvtColor(m_b.astype(np.uint8), cv2.COLOR_BGR2GRAY), cv2.CV_32F)).mean())
    print(f"ruído {ruido_a:.2f} -> {ruido_b:.2f}; média {media_a:.1f} -> {media_b:.1f}; borda {borda_a:.2f} -> {borda_b:.2f}")
    assert ruido_b < 0.6 * ruido_a                            # ruído temporal cai pelo menos 40%
    assert abs(media_b - media_a) < 0.03 * max(1.0, media_a)  # a luz do plano não muda (não clareia nem escurece)
    assert borda_b > 0.7 * borda_a                            # o detalhe parado fica (não lava)


def test_plano_claro_mantem_a_chave_de_sempre(tmp_path):
    """Plano claro: nada de limpeza e a mesma chave de cache de antes (o cache de planos claros não é refeito)."""
    clara = _fonte(tmp_path / "clara.mp4", False)
    edl = _edl(clara)
    res, tarefas = PL._a_fazer(edl, Fontes(edl), tmp_path / "cache", tocar=False)
    p = tarefas[0][0]
    assert "limpeza" not in p and "limpeza" not in res["P1"]
    assert PL.chave_plano(p, Fontes(edl).assinatura("a"), edl["formato"]) in res["P1"]["arquivo"]
