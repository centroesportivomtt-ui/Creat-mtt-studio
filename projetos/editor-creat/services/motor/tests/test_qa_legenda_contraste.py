"""legenda_contraste (09/12, skill de direção): a letra da legenda lê em cena clara e em close. Aviso, não bloqueia.
Overlay e filme sintéticos: a mesma legenda branca sobre fundo claro (ruim), com contorno escuro (bom) e sobre fundo escuro (bom)."""
import subprocess

import numpy as np
import pytest

from motor import config

W, H, FPS, DUR = 540, 960, 30, 1.0


def _cena(tmp_path, fundo: int, contorno: bool, cor=(255, 255, 255)):
    """Grava overlay (PNG RGBA por quadro) e o filme final (fundo + overlay). Devolve (final, pasta do overlay)."""
    import cv2
    ov = np.zeros((H, W, 4), np.uint8)
    org = (60, int(0.62 * H))
    if contorno:
        cv2.putText(ov, "OFERTA HOJE", org, cv2.FONT_HERSHEY_DUPLEX, 1.9, (0, 0, 0, 255), 14, cv2.LINE_AA)
    cv2.putText(ov, "OFERTA HOJE", org, cv2.FONT_HERSHEY_DUPLEX, 1.9, (*cor, 255), 5, cv2.LINE_AA)
    d = tmp_path / "overlay"
    d.mkdir()
    rng = np.random.default_rng(1)
    quadros = []
    for n in range(int(DUR * FPS)):
        cv2.imwrite(str(d / f"quadro_{n:05d}.png"), ov)
        bg = np.clip(fundo + rng.normal(0, 3, (H, W, 1)), 0, 255).repeat(3, 2).astype(np.float32)
        a = ov[:, :, 3:4].astype(np.float32) / 255
        quadros.append((bg * (1 - a) + ov[:, :, :3].astype(np.float32) * a).astype(np.uint8))
    out = tmp_path / "final.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out, d


def _edl(legenda=True, motion=None):
    return {"versao": "1", "projeto": "p", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": DUR, "fontes": {}, "voz": [], "planos": [],
            "motion": motion or [], "legendas": {"palavras": [[0.1, 0.4, "OFERTA", 1], [0.5, 0.8, "HOJE", 0]] if legenda else []},
            "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}}


def _rodar(final, edl, ov):
    from motor.etapas import qa
    rel = qa.conferir(final, edl, config.carregar(), overlay_dir=str(ov), so=["legenda_contraste"])
    c = rel["checagens"][0]
    # 19/12 (prova 11): abaixo de 3:1 segura a entrega (vai ao conserto grátis); entre 3 e 4,5:1 segue aviso
    pior = ((c.get("valor") or {}).get("pior") or {}).get("razao")
    assert rel["aprovado"] is not (pior is not None and pior < 3.0), c.get("detalhe")
    return c


def test_razao_wcag():
    from motor.etapas.qa.legenda_contraste import razao
    assert razao((255, 255, 255), (0, 0, 0)) == pytest.approx(21.0, abs=0.01)
    assert razao((255, 255, 255), (255, 255, 255)) == pytest.approx(1.0)
    assert razao((0x76, 0x76, 0x76), (255, 255, 255)) == pytest.approx(4.54, abs=0.01)     # o cinza-limite do AA da WCAG


@pytest.mark.parametrize("fundo,contorno,passa", [
    (235, False, False),     # branco sobre cena clara: não lê
    (235, True, True),       # mesmo fundo claro, letra com contorno escuro: lê
    (40, False, True),       # branco sobre cena escura: lê
])
def test_contraste_da_legenda(tmp_path, dados, fundo, contorno, passa):
    final, ov = _cena(tmp_path, fundo, contorno)
    c = _rodar(final, _edl(), ov)
    pior = ((c.get("valor") or {}).get("pior") or {}).get("razao")
    assert c["ok"] is passa and c["bloqueia"] is (pior is not None and pior < 3.0), c["detalhe"]   # 19/12: segura abaixo de 3:1
    pior = c["valor"]["pior"]["razao"]
    assert (pior >= 3.0) is passa, pior
    if not passa:
        assert "pouco contraste" in c["detalhe"] and "OFERTA" in c["detalhe"] and c["evidencia"], c


def test_tinta_da_palavra_chave_conta_a_parte(tmp_path, dados):
    """Letra amarela-clara sobre fundo claro reprova mesmo que outra tinta da mesma legenda leia."""
    import cv2

    from motor.etapas.qa.legenda_contraste import contraste_no_quadro
    ov = np.zeros((H, W, 4), np.uint8)
    cv2.putText(ov, "LEVA", (40, 600), cv2.FONT_HERSHEY_DUPLEX, 2.2, (20, 20, 20, 255), 7, cv2.LINE_AA)     # preta: lê no claro
    cv2.putText(ov, "DUAS", (300, 600), cv2.FONT_HERSHEY_DUPLEX, 2.2, (120, 230, 245, 255), 7, cv2.LINE_AA)  # amarelo claro: não lê
    q = np.full((H, W, 3), 235, np.uint8)
    a = ov[:, :, 3:4] / 255.0
    q = (q * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)
    m = contraste_no_quadro(ov, q)
    assert m["razao"] < 1.6 and m["letra"][0] > 200, m


def test_sem_legenda_ou_sem_overlay_nao_se_aplica(tmp_path, dados):
    final, ov = _cena(tmp_path, 235, False)
    c = _rodar(final, _edl(legenda=False), ov)
    assert c["ok"] and "não se aplica" in c["detalhe"], c
    from motor.etapas import qa
    c = qa.conferir(final, _edl(), config.carregar(), so=["legenda_contraste"])["checagens"][0]
    assert c["ok"] and "não medido" in c["detalhe"], c


def test_tela_cheia_por_cima_nao_mede(tmp_path, dados):
    final, ov = _cena(tmp_path, 235, False)
    c = _rodar(final, _edl(motion=[{"id": "f", "modelo": "fecho", "de": 0.0, "ate": 1.0, "props": {}}]), ov)
    assert c["ok"] and "não medido" in c["detalhe"], c
