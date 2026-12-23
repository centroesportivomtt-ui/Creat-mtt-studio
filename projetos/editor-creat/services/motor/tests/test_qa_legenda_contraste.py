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


def _cena_com_entrada(tmp_path, atraso: int = 1):
    """Overlay com a palavra ENTRANDO (sem letra até o quadro 2, crescendo nos quadros 3 a 6, parada do 7 em diante) sobre fundo claro,
    e o filme final 1 quadro atrás do PNG (o caso medido no açougue do Super Kal: letra de um quadro, «fundo» do vizinho)."""
    import cv2
    d = tmp_path / "overlay"
    d.mkdir()
    org = (60, int(0.62 * H))
    ovs = []
    for n in range(int(DUR * FPS)):
        ov = np.zeros((H, W, 4), np.uint8)
        if n >= 3:
            esc = 1.9 * (1.18 - 0.045 * min(n - 3, 4))                 # 1,18 -> 1,00 em 4 quadros
            cv2.putText(ov, "OFERTA HOJE", org, cv2.FONT_HERSHEY_DUPLEX, esc, (0, 0, 0, 255), 14, cv2.LINE_AA)
            cv2.putText(ov, "OFERTA HOJE", org, cv2.FONT_HERSHEY_DUPLEX, esc, (50, 244, 198, 255), 5, cv2.LINE_AA)
        cv2.imwrite(str(d / f"quadro_{n:05d}.png"), ov)
        ovs.append(ov)
    rng = np.random.default_rng(1)
    quadros = []
    for n in range(len(ovs)):
        ov = ovs[max(0, n - atraso)]
        bg = np.clip(215 + rng.normal(0, 3, (H, W, 1)), 0, 255).repeat(3, 2).astype(np.float32)
        a = ov[:, :, 3:4].astype(np.float32) / 255
        quadros.append((bg * (1 - a) + ov[:, :, :3].astype(np.float32) * a).astype(np.uint8))
    out = tmp_path / "final.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out, d


def test_amostra_na_entrada_da_palavra_mede_com_a_legenda_parada(tmp_path, dados):
    """21/12 (açougue do Super Kal, v8 e v9): a chave com contorno preto lê a 16:1, mas a amostra caía no 1º quadro da página e o
    quadro final lido era o vizinho, ainda sem a legenda. A régua anda até o overlay parar."""
    from motor.etapas.qa import legenda_contraste as LC
    final, ov = _cena_com_entrada(tmp_path)
    assert LC.quadro_parado(str(ov), 3) == 8 and LC.quadro_parado(str(ov), 4) == 8      # do 7 em diante o PNG é igual; o 8 tem os dois vizinhos iguais
    assert LC.quadro_parado(str(ov), 12) == 12                                          # parado fica onde está
    assert LC.quadro_parado(str(tmp_path / "nao_existe"), 5) == 5                       # sem overlay para comparar, mede como antes
    edl = _edl()
    t3 = 3 / FPS
    edl["legendas"]["palavras"] = [[t3, t3 + 0.06, "OFERTA", 1], [t3 + 0.5, t3 + 0.8, "HOJE", 0]]     # a amostra cai no quadro da entrada
    c = _rodar(final, edl, ov)
    assert c["ok"], c.get("detalhe")
    assert c["valor"]["pior"]["razao"] >= 4.5


def test_regua_da_checagem_entra_na_chave_da_conferencia(monkeypatch):
    from motor.etapas import qa
    from motor.etapas.qa import legenda_contraste as LC
    a = qa.chave_conferencia("sha", {"x": 1})
    monkeypatch.setattr(LC, "REGUA", "outra")
    assert qa.chave_conferencia("sha", {"x": 1}) != a          # medida nova: o relatório guardado não vale e dá para conferir de novo


def test_palavra_grande_no_quadro_em_que_entra_nao_e_medida_como_legenda():
    """23/12: a letra gigante desenhada 1 quadro antes do `de` do EDL era lida como legenda e segurava o filme."""
    import types
    from motor.etapas.qa import legenda_contraste
    c = types.SimpleNamespace(FPS=30, H=1920, edl={"motion": [{"modelo": "palavra_tela", "de": 47.48, "ate": 49.44}], "legendas": {"palavras": [[47, 48, "a"]]}})
    fora = (-1, -1)
    assert legenda_contraste._faixa(c, 1424 / 30) == fora and legenda_contraste._faixa(c, 48.0) == fora and legenda_contraste._faixa(c, 49.46) == fora
    assert legenda_contraste._faixa(c, 47.3) is None and legenda_contraste._faixa(c, 49.6) is None
