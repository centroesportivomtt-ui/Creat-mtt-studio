"""logo_animada (09/12, regra do dono de 02/12: "a logo entra SEMPRE animada ... nunca parada"). Aviso, não bloqueia.
Overlay sintético do fecho: logo que sobe com fade (boa), que surge inteira num quadro e fica (ruim) e que surge e respira (boa)."""
import math
import subprocess

import numpy as np
import pytest

from motor import config

W, H, FPS, DUR = 540, 960, 30, 2.5
DE, ATE = 0.5, 2.5
SVG = str(config.KIT / "assets" / "marca" / "logo_creatMTT_studio_claro.svg")


def _logo(ov, cx, cy, alfa=1.0, esc=1.0):
    import cv2
    w, h = int(150 * esc), int(45 * esc)
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    cv2.rectangle(ov, (x0, y0), (x0 + w, y0 + h), (255, 255, 255, int(255 * alfa)), -1)
    cv2.putText(ov, "LOGO", (x0 + 12, y0 + int(34 * esc)), cv2.FONT_HERSHEY_DUPLEX, 1.1 * esc, (30, 30, 200, int(255 * alfa)), 2)


def _cena(tmp_path, jeito: str, com_overlay=True):
    import cv2
    d = tmp_path / "overlay"
    d.mkdir()
    cx, cy = 270, 288                                       # onde o fecho põe a logo (30% da altura), em 540x960
    quadros = []
    for n in range(int(DUR * FPS)):
        t = n / FPS
        ov = np.zeros((H, W, 4), np.uint8)
        if t >= DE:
            u = t - DE
            if jeito == "animada":
                k = min(1.0, u / 0.4)
                _logo(ov, cx, cy + 40 * (1 - k) ** 3, alfa=k)
            elif jeito == "parada":
                _logo(ov, cx, cy)
            elif jeito == "respira":
                _logo(ov, cx, cy, esc=1 + 0.03 * math.sin(2 * math.pi * 1.2 * u))
        cv2.imwrite(str(d / f"quadro_{n:05d}.png"), ov)
        a = ov[:, :, 3:4] / 255.0
        quadros.append((np.full((H, W, 3), 20.0) * (1 - a) + ov[:, :, :3] * a).astype(np.uint8))
    out = tmp_path / "final.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out, (str(d) if com_overlay else None)


def _edl(com_logo=True):
    mot = [{"id": "fe", "modelo": "fecho", "de": DE, "ate": ATE, "props": {"logo": SVG, "larguraLogo": 620}}] if com_logo else []
    return {"versao": "1", "projeto": "p", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": DUR, "fontes": {}, "voz": [], "planos": [],
            "motion": mot, "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}}


def _rodar(final, edl, ov):
    from motor.etapas import qa
    rel = qa.conferir(final, edl, config.carregar(), overlay_dir=ov, so=["logo_animada"])
    assert rel["aprovado"], "logo_animada é aviso: nunca reprova a versão"
    return rel["checagens"][0]


@pytest.mark.parametrize("com_overlay", [True, False])
@pytest.mark.parametrize("jeito,passa", [("animada", True), ("parada", False), ("respira", True)])
def test_entrada_da_logo(tmp_path, dados, jeito, passa, com_overlay):
    final, ov = _cena(tmp_path, jeito, com_overlay)
    c = _rodar(final, _edl(), ov)
    assert c["ok"] is passa and not c["bloqueia"], c
    v = c["valor"][0]
    assert v["origem"] == ("overlay" if com_overlay else "filme") and v["camada"] == "fe"
    if jeito == "animada":
        assert v["quadros_em_movimento"] >= 4 and v["maior_salto"] < 0.85, v
    if not passa:
        assert "entra parada" in c["detalhe"] and "fe" in c["detalhe"] and c["evidencia"], c
        assert v["quadros_em_movimento"] <= 2 and v["maior_salto"] >= 0.85 and not v["respira_depois"], v


def test_sem_logo_nao_se_aplica(tmp_path, dados):
    final, ov = _cena(tmp_path, "parada")
    c = _rodar(final, _edl(com_logo=False), ov)
    assert c["ok"] and "não se aplica" in c["detalhe"], c


def test_camada_com_logo_que_nao_aparece_nao_inventa(tmp_path, dados):
    final, ov = _cena(tmp_path, "nenhuma")
    c = _rodar(final, _edl(), ov)
    assert c["ok"] and "não medido" in c["detalhe"], c
