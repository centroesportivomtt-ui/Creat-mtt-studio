"""01/12 (estudo da casa, "Imagem: estabilização" e "Imagem: cor"): vidstab em 2 passos nos planos que tremem, com o LK de
plano B e régua, e HDR do iPhone (HLG / Dolby Vision 8.4, PQ, BT.2020) convertido para Rec.709 antes da cor."""
import json
import subprocess

import numpy as np
import pytest

from motor.etapas import cor as C
from motor.etapas.montagem import planos as PL

FMT = {"w": 540, "h": 960, "fps": 30}
PELE_BGR = (120, 150, 200)


def _textura(h, w, seed=7):
    """Cena com detalhe (cantos para o rastreio): ruído suavizado + blocos de cor + um rosto liso."""
    import cv2
    rng = np.random.default_rng(seed)
    base = cv2.GaussianBlur(rng.integers(0, 255, (h, w, 3)).astype(np.uint8), (0, 0), 3)
    img = cv2.addWeighted(base, 0.6, np.full_like(base, 110), 0.4, 0)
    for _ in range(40):
        x, y = int(rng.integers(0, w - 40)), int(rng.integers(0, h - 40))
        cv2.rectangle(img, (x, y), (x + int(rng.integers(10, 40)), y + int(rng.integers(10, 40))), [int(c) for c in rng.integers(0, 255, 3)], -1)
    cv2.ellipse(img, (w // 2, h // 2), (w // 7, h // 9), 0, 0, 360, PELE_BGR, -1)
    return img


def _tremido(arq, amp: float, n: int = 60, seed: int = 1):
    """Plano 540x960 com tremor de mão sintético (passeio em banda de 1 a 8 Hz, amplitude em px, giro pequeno)."""
    import cv2
    W, H = FMT["w"], FMT["h"]
    img = _textura(int(H * 1.2), int(W * 1.2))
    rng = np.random.default_rng(seed)
    t = np.arange(n) / 30

    def banda():
        x = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) / f ** 0.5 for f in rng.uniform(1, 8, 8))
        return x / max(1e-9, np.abs(x).max())
    dx, dy, rot = amp * banda(), amp * banda(), 0.4 * banda() * (amp / 6)
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30",
                          "-i", "-", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(arq)], stdin=subprocess.PIPE)
    ch, cw = img.shape[0] / 2, img.shape[1] / 2
    for k in range(n):
        M = cv2.getRotationMatrix2D((cw, ch), float(rot[k]), 1.0)
        M[0, 2] += W / 2 - cw + dx[k]
        M[1, 2] += H / 2 - ch + dy[k]
        p.stdin.write(cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT).tobytes())
    p.stdin.close()
    assert p.wait() == 0


def _plano(**k):
    return {"id": "P", "t0": 0, "t1": 1.5, "fonte": "a", "s0": 0.2, "estab": "sim", "cor": "neutro", **k}


def _contar_quadros(arq) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "json", str(arq)],
                       capture_output=True, text=True)
    return int(json.loads(r.stdout)["streams"][0]["nb_read_frames"])


# ---------------------------------------------------------------- estabilização
precisa_vidstab = pytest.mark.skipif(not PL.tem_vidstab(), reason="ffmpeg desta máquina sem libvidstab")


@precisa_vidstab
def test_estab_vidstab_tira_o_tremor_e_corta_pouco(tmp_path):
    src, out = tmp_path / "t.mp4", tmp_path / "p.mp4"
    _tremido(src, 6.0)
    info = PL.render_plano(_plano(estab="auto", estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab"] is True and info["estab_metodo"] == "vidstab", info
    assert info["jit_antes"] > 1.5                                   # o plano treme de verdade (o gatilho da montagem)
    assert info["jit_depois"] < info["jit_antes"] * 0.25             # medido na imagem estabilizada, não previsto
    assert info["jit_depois"] <= info["jit_lk_previsto"] + PL.LK_FOLGA_PX
    assert 1.0 <= info["zoom_x"] <= 1.10                             # cortar o mínimo: o LK pediria +5% fixo
    assert _contar_quadros(out) == 45
    assert PL.jitter_arquivo(str(out)) < PL.jitter_arquivo(str(src)) * 0.3   # régua independente: o clipe que sai
    import cv2
    cap = cv2.VideoCapture(str(out))
    bordas = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(float)
        bordas.append(min(g[:, :3].mean(), g[:, -3:].mean(), g[:3].mean(), g[-3:].mean()))
    assert min(bordas) > 25                                          # nunca borda preta


@precisa_vidstab
def test_estab_plano_firme_nao_passa_pelo_vidstab(tmp_path, monkeypatch):
    src, out = tmp_path / "f.mp4", tmp_path / "p.mp4"
    _tremido(src, 0.0)
    chamadas = []
    monkeypatch.setattr(PL, "vidstab", lambda *a, **k: chamadas.append(1))
    info = PL.render_plano(_plano(estab="auto", estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["jit_antes"] < 1.5 and info["estab"] is False and not chamadas


def test_estab_sem_libvidstab_vai_pelo_lk(tmp_path, monkeypatch):
    src, out = tmp_path / "t.mp4", tmp_path / "p.mp4"
    _tremido(src, 6.0)
    monkeypatch.setattr(PL, "_TEM_VIDSTAB", [False])
    monkeypatch.delenv("EDITOR_ESTAB_METODO", raising=False)
    assert PL.metodo_estab() == "lk"
    info = PL.render_plano(_plano(), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "lk" and info["jit_depois"] < info["jit_antes"] * 0.25 and "aviso_estab" not in info


@precisa_vidstab
def test_estab_vidstab_com_erro_cai_no_lk_com_aviso(tmp_path, monkeypatch):
    src, out = tmp_path / "t.mp4", tmp_path / "p.mp4"
    _tremido(src, 6.0)

    def quebra(*a, **k):
        raise RuntimeError("ffmpeg (vidstabdetect) saiu com -6")
    monkeypatch.setattr(PL, "vidstab", quebra)
    info = PL.render_plano(_plano(estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "lk" and "vidstab falhou" in info["aviso_estab"] and out.exists()


@precisa_vidstab
def test_estab_vidstab_pior_que_o_lk_fica_com_o_lk(tmp_path, monkeypatch):
    src, out = tmp_path / "t.mp4", tmp_path / "p.mp4"
    _tremido(src, 6.0)
    original = PL._estabilizar_vidstab
    monkeypatch.setattr(PL, "_estabilizar_vidstab", lambda *a, **k: {**original(*a, **k), "jit": 99.0})
    info = PL.render_plano(_plano(estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "lk" and info["jit_vidstab"] == 99.0 and "foi pelo LK" in info["aviso_estab"]


@precisa_vidstab
@pytest.mark.parametrize("buffer", ["disco", "jpeg"])
def test_estab_vidstab_em_buffer_jpeg(tmp_path, monkeypatch, buffer):
    """Plano grande: o vidstab roda em streaming e devolve o buffer no mesmo formato. 03/12 (bloco 5): o buffer do plano
    grande é cru em disco (sem perda); o JPEG ficou só para quando não há disco."""
    src, out = tmp_path / "t.mp4", tmp_path / "p.mp4"
    _tremido(src, 6.0)
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "1")
    if buffer == "jpeg":
        monkeypatch.setattr(PL, "livre_mb", lambda _p: 0.0)
    info = PL.render_plano(_plano(estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["buffer"] == buffer and info["estab_metodo"] == "vidstab" and info["jit_depois"] < info["jit_antes"] * 0.3


def test_estab_metodo_entra_na_chave_do_cache(tmp_path, monkeypatch):
    src = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1", "-pix_fmt", "yuv420p",
                    str(src)], check=True)
    fmt = {"w": 1080, "h": 1920, "fps": 30}
    p = {"id": "P", "t0": 0, "t1": 1.0, "fonte": "a", "s0": 0.2, "cor": "salao"}
    monkeypatch.setattr(PL, "_TEM_VIDSTAB", [True])
    monkeypatch.delenv("EDITOR_ESTAB_METODO", raising=False)
    com = PL.com_metodos(p, str(src))
    assert com["estab_metodo"] == "vidstab" and "hdr" not in com              # fonte comum não ganha chave de HDR
    assert PL.chave_plano(com, ["x"], fmt) != PL.chave_plano(p, ["x"], fmt)
    assert PL.com_metodos({**p, "estab": "nao"}, str(src)) == {**p, "estab": "nao"}   # sem estabilizar, chave de antes
    monkeypatch.setenv("EDITOR_ESTAB_METODO", "lk")                         # o método anterior mantém a chave de antes
    assert PL.com_metodos(p, str(src)) == p
    monkeypatch.setattr(PL, "_TEM_VIDSTAB", [False])
    monkeypatch.delenv("EDITOR_ESTAB_METODO")
    assert PL.com_metodos(p, str(src)) == p


# ---------------------------------------------------------------- cor: HDR do iPhone -> Rec.709
def test_cor_tipo_hdr_e_filtro_pelas_etiquetas():
    assert C.tipo_hdr({"color_transfer": "bt709", "color_primaries": "bt709", "color_space": "bt709"}) is None
    assert C.tipo_hdr({}) is None and C.filtro_para_709({}) is None and C.assinatura_hdr({}) is None
    hlg = {"color_transfer": "arib-std-b67", "color_primaries": "bt2020", "color_space": "bt2020nc"}
    assert C.tipo_hdr(hlg) == "hlg" and C.tipo_hdr({**hlg, "color_transfer": "smpte2084"}) == "pq"
    assert C.tipo_hdr({"color_transfer": "bt709", "color_primaries": "bt2020", "color_space": "bt2020nc"}) == "bt2020"
    f = C.filtro_para_709(hlg, "tv")
    assert "tin=arib-std-b67" in f and "min=2020_ncl" in f and "pin=2020" in f and "rin=limited" in f
    assert "npl=203" in f and "tonemap=tonemap=mobius" in f and "desat=0" in f and f.endswith("format=yuv420p")
    assert "rin=full" in C.filtro_para_709(hlg, "pc")
    assert "tonemap" not in C.filtro_para_709({"color_transfer": "bt709", "color_primaries": "bt2020", "color_space": "bt2020nc"})
    assert C.assinatura_hdr(hlg).startswith(C.VERSAO_HDR + ":hlg")


def _sdr_e_hlg(tmp_path):
    """O mesmo plano em SDR Rec.709 e em HLG BT.2020 10 bits (como o iPhone grava), pelo caminho BT.2408."""
    import cv2
    img = _textura(960, 540)
    sdr, hlg = tmp_path / "sdr.mp4", tmp_path / "hlg.mov"
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "540x960", "-r", "30", "-i", "-",
                          "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p",
                          "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", str(sdr)], stdin=subprocess.PIPE)
    for _ in range(20):
        p.stdin.write(cv2.GaussianBlur(img, (0, 0), 0.6).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(sdr), "-vf",
                    "zscale=tin=709:min=709:pin=709:rin=limited:t=linear:npl=203,format=gbrpf32le,"
                    "zscale=p=2020:t=arib-std-b67:m=2020_ncl:r=limited:npl=203,format=yuv420p10le",
                    "-c:v", "libx264", "-crf", "8", "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc",
                    str(hlg)], check=True)
    return sdr, hlg


def test_cor_hlg_do_iphone_volta_para_a_pele_e_a_cor_do_sdr(tmp_path, monkeypatch):
    sdr, hlg = _sdr_e_hlg(tmp_path)
    assert C.tipo_hdr(C.cor_da_fonte(hlg)) == "hlg"
    p = {"id": "P", "t0": 0, "t1": 0.4, "fonte": "a", "s0": 0.1, "estab": "nao", "cor": "neutro"}
    ref = PL.render_plano(p, str(sdr), 0.0, str(tmp_path / "r.mp4"), FMT, nice=0)["cor"]["antes"]
    novo = PL.render_plano(p, str(hlg), 0.0, str(tmp_path / "n.mp4"), FMT, nice=0)
    assert novo["hdr"] == "hlg"
    a = novo["cor"]["antes"]
    assert abs(a["pele"]["angulo"] - ref["pele"]["angulo"]) <= 2.0                    # a matiz da pele é a do SDR
    assert 0.9 <= a["pele"]["sat"] / ref["pele"]["sat"] <= 1.1                         # sem saturação inventada
    assert 0.9 <= a["sat_media"] / ref["sat_media"] <= 1.1 and abs(a["p50"] - ref["p50"]) <= 0.03
    # prova de que o teste pega o defeito: o caminho antigo (BT.2020 lido como 709) gira a pele e lava a cor
    monkeypatch.setattr(C, "filtro_para_709", lambda *a, **k: None)
    velho = PL.render_plano(p, str(hlg), 0.0, str(tmp_path / "v.mp4"), FMT, nice=0)["cor"]["antes"]
    assert abs(velho["pele"]["angulo"] - ref["pele"]["angulo"]) > 4.0 or velho["sat_media"] < ref["sat_media"] * 0.85


def test_cor_hdr_entra_na_chave_so_da_fonte_hdr(tmp_path):
    sdr, hlg = _sdr_e_hlg(tmp_path)
    p = {"id": "P", "t0": 0, "t1": 0.4, "fonte": "a", "s0": 0.1, "estab": "nao", "cor": "neutro"}
    assert "hdr" not in PL.com_metodos(p, str(sdr))
    assert PL.com_metodos(p, str(hlg))["hdr"] == C.assinatura_hdr(C.cor_da_fonte(hlg))
