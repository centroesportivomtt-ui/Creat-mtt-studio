"""Comp mais rápido (27/11, plano de velocidade A5 a/b e a parte do A1 que cabe ao comp): a conta só na caixa que muda, em
uint8 nativo, o overlay lido adiantado com cache LRU, e o leitor que tenta de novo no EAGAIN. Cada mudança é comparada com
a conta antiga (copiada aqui) num quadro de referência 1080x1920: até 2 níveis de diferença, nunca mais."""
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest

from motor.etapas.montagem import comp as C
from motor.etapas.montagem import maos as MAOS

TOL = 2
PELE = (120, 150, 200)


# ---------------------------------------------------------------- a conta antiga (até 27/11), referência
def _peso_antigo(bgr, a, forca=1.0):
    H, W = a.shape[:2]
    m = MAOS.pele_maos(bgr, a)
    if not m.any() or forca <= 0:
        return np.zeros((H, W), np.float32)
    h = cv2.resize(m.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    h = cv2.GaussianBlur(h, (0, 0), max(1.0, 4.0 * W / 1080.0)) * a.astype(np.float32)
    return np.clip(h * 1.4, 0, 1) * float(min(1.0, forca))


def _por_cima_antigo(com, sem, peso):
    if not peso.any():
        return com
    p = peso[..., None]
    return (com.astype(np.float32) * (1 - p) + sem.astype(np.float32) * p + 0.5).astype(np.uint8)


def _desfoque_antigo(img, a, forca):
    h, w = img.shape[:2]
    pw, ph = max(8, w // 4), max(8, h // 4)
    peq = cv2.resize(img, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32)
    fpeq = 1.0 - cv2.resize(a, (pw, ph), interpolation=cv2.INTER_AREA)[:, :, None]
    sig = (1.5 + 6.5 * float(forca)) * pw / 270.0
    num = cv2.GaussianBlur(peq * fpeq, (0, 0), sig)
    den = cv2.GaussianBlur(fpeq, (0, 0), sig)[:, :, None]
    borrado = np.where(den > 1e-3, num / np.maximum(den, 1e-3), peq)
    borrado = cv2.resize(borrado, (w, h), interpolation=cv2.INTER_LINEAR)
    a3 = a[:, :, None]
    return np.clip(img * a3 + borrado * (1 - a3), 0, 255).astype(np.uint8)


def _val_antigo(o):
    a = o[:, :, 3]
    ys = np.where(a.any(1))[0]
    y0, y1 = int(ys[0]), int(ys[-1]) + 1
    return ("rgba", y0, y1, o[y0:y1, :, :3].astype(np.uint16), a[y0:y1, :, None].astype(np.uint16))


def _aplicar_antigo(base, val):
    _, y0, y1, rgb, al = val
    base[y0:y1] = ((base[y0:y1].astype(np.uint16) * (255 - al) + rgb * al + 127) // 255).astype(np.uint8)
    return base


def _texto_atras_antigo(img, val, a):
    _, y0, y1, rgb, al = val
    faixa = img[y0:y1]
    sob = ((faixa.astype(np.uint16) * (255 - al) + rgb * al + 127) // 255).astype(np.float32)
    a3 = a[y0:y1, :, None]
    img[y0:y1] = (faixa.astype(np.float32) * a3 + sob * (1 - a3) + 0.5).astype(np.uint8)
    return img, C.cobertura_por_linha(al[:, :, 0].astype(np.float32) / 255.0, a[y0:y1])


# ---------------------------------------------------------------- quadro de referência
def _cena(W=1080, H=1920, borda=False, seed=0, com_mao=True):
    """Loja com textura e degradê, pessoa com máscara MACIA (borda borrada, como a do modelo), rosto no alto e mãos.
    borda=True: uma mão encostada na esquerda e outra no pé do quadro."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W]
    img = np.stack([(30 + 150 * xx / W), (60 + 120 * yy / H), np.full((H, W), 170.0)], -1)
    img = np.clip(img + rng.normal(0, 6, img.shape), 0, 255).astype(np.uint8)
    a = np.zeros((H, W), np.float32)
    px0, px1 = int(0.30 * W), int(0.72 * W)
    a[int(0.10 * H):, px0:px1] = 1.0
    img[int(0.10 * H):, px0:px1] = (40, 40, 40)
    fy0, fy1, fx0, fx1 = int(0.12 * H), int(0.30 * H), int(0.40 * W), int(0.62 * W)
    img[fy0:fy1, fx0:fx1] = PELE
    a[fy0:fy1, fx0:fx1] = 1.0
    if borda:
        maos = [(int(0.45 * H), int(0.55 * H), 0, int(0.28 * W)), (int(0.90 * H), H, int(0.50 * W), int(0.80 * W))]
    else:
        maos = [(int(0.55 * H), int(0.62 * H), int(0.12 * W), int(0.45 * W))] if com_mao else []
    for y0, y1, x0, x1 in maos:
        img[y0:y1, x0:x1] = PELE
        a[y0:y1, x0:x1] = 1.0
    img[a > 0] = np.clip(img[a > 0].astype(int) + rng.integers(-4, 5, (int((a > 0).sum()), 3)), 0, 255).astype(np.uint8)
    a = cv2.GaussianBlur(a, (0, 0), 6.0 * W / 1080.0)                 # borda macia de verdade
    return img, np.clip(a, 0, 1).astype(np.float32)


def _legenda(W, H, y0, y1, seed=1):
    """Camada RGBA do kit: texto branco com sombra de alfa parcial, sem ocupar a largura toda."""
    rng = np.random.default_rng(seed)
    o = np.zeros((H, W, 4), np.uint8)
    o[y0:y1, int(0.08 * W):int(0.90 * W), :3] = 255
    o[y0:y1, int(0.08 * W):int(0.90 * W), 3] = 255
    o[y1:y1 + 12, int(0.10 * W):int(0.92 * W), 3] = 90                 # sombra
    o[y0:y1:7, int(0.08 * W):int(0.90 * W), :3] = rng.integers(0, 256, (len(range(y0, y1, 7)), int(0.90 * W) - int(0.08 * W), 3))
    return o


def _maxdif(x, y):
    return int(np.abs(x.astype(int) - y.astype(int)).max())


@pytest.mark.parametrize("W,H,borda", [(1080, 1920, False), (1080, 1920, True), (1080, 1350, False), (1080, 1350, True)])
def test_mao_na_caixa_igual_ao_quadro_inteiro(W, H, borda):
    img, a = _cena(W, H, borda)
    assert MAOS.pele_maos(img, a).any(), "a cena tem que ter mão"
    novo, velho = MAOS.peso_maos(img, a), _peso_antigo(img, a)
    assert float(np.abs(novo - velho).max()) < 1e-4                    # a caixa cobre todo o borrão (borda inclusive)
    com = img.copy()
    com[int(0.50 * H):int(0.60 * H)] = (255, 255, 255)                 # legenda atravessando a mão e a camiseta
    if borda:
        com[int(0.93 * H):] = (250, 250, 250)
    ref = _por_cima_antigo(com.copy(), img, velho)
    caixa = MAOS.peso_maos_caixa(img, a)
    y0, x0, p = caixa
    if W % 4 == 0 and H % 4 == 0:
        assert p.size < 0.5 * W * H, "a conta tem que ser na caixa, não no quadro"
    out = MAOS.por_cima_caixa(com.copy(), img[y0:y0 + p.shape[0], x0:x0 + p.shape[1]].copy(), caixa)
    assert _maxdif(out, ref) <= TOL
    assert _maxdif(MAOS.por_cima(com.copy(), img, novo), ref) <= TOL


def test_sem_mao_nao_tem_caixa():
    img, a = _cena()
    sem, a2 = _cena(com_mao=False)
    assert MAOS.peso_maos_caixa(sem, a2) is None and not MAOS.peso_maos(sem, a2).any()   # só o rosto: nunca por cima
    assert MAOS.peso_maos_caixa(img, a, 0.0) is None


def test_desfoque_uint8_igual_ao_float_no_degrade():
    img, a = _cena()
    for forca in (0.3, 0.8):
        assert _maxdif(C.desfocar_fundo(img.copy(), a, forca), _desfoque_antigo(img.copy(), a, forca)) <= TOL


def test_overlay_uint8_na_caixa_igual_bit_a_bit(tmp_path):
    W, H = 1080, 1920
    img, a = _cena(W, H)
    o = _legenda(W, H, 980, 1120)
    cv2.imwrite(str(tmp_path / "quadro_00000.png"), o)
    val = C.Overlay(str(tmp_path)).pegar(0)
    assert val[0] == "rgba" and val[3].dtype == np.uint8 and val[4].dtype == np.uint8
    assert val[5] > 0 and val[6] < W, "o cache guarda só a caixa x0:x1"
    assert np.array_equal(C.Overlay.aplicar(img.copy(), val), _aplicar_antigo(img.copy(), _val_antigo(o)))
    novo, cob = C.texto_atras(img.copy(), val, a)
    velho, cob_v = _texto_atras_antigo(img.copy(), _val_antigo(o), a)
    assert _maxdif(novo, velho) <= TOL and abs(cob - cob_v) < 1e-6 and cob > 0
    assert abs(C.cobertura(val, a) - cob_v) < 1e-6
    d = C.deslocar(val, -100, H)
    assert d[1] == val[1] - 100 and d[5:] == val[5:]                   # deslocar mantém a caixa x0:x1
    assert _maxdif(C.texto_atras(img.copy(), d, a)[0], _texto_atras_antigo(img.copy(), C.deslocar(_val_antigo(o), -100, H), a)[0]) <= TOL


def _pasta_overlay(tmp_path, n, W=270, H=480, repetir=3):
    """n quadros; cada PNG distinto se repete `repetir` vezes por link físico (como o render do kit); o último terço é vazio."""
    d = tmp_path / "ov"
    d.mkdir()
    vazio = np.zeros((H, W, 4), np.uint8)
    cv2.imwrite(str(d / "vazio.png"), vazio)
    for k in range(n):
        if k >= 2 * n // 3:
            os.link(d / "vazio.png", d / f"quadro_{k:05d}.png")
        elif k % repetir:
            os.link(d / f"quadro_{k - k % repetir:05d}.png", d / f"quadro_{k:05d}.png")
        else:
            o = np.zeros((H, W, 4), np.uint8)
            o[100 + k % 50:150 + k % 50, 20:250] = (255, 255, 255, 255)
            cv2.imwrite(str(d / f"quadro_{k:05d}.png"), o)
    return str(d)


def test_overlay_adiantado_le_cada_inode_uma_vez_e_devolve_o_mesmo(tmp_path):
    n = 90
    d = _pasta_overlay(tmp_path, n)
    seco = C.Overlay(d)
    esperado = [seco.pegar(k) for k in range(n)]
    with ThreadPoolExecutor(2) as pool:
        ov = C.Overlay(d, pool)
        for k in range(n):
            v = ov.pegar(k)
            e = esperado[k]
            assert (v is None) == (e is None)
            if v is not None:
                assert v[1:3] == e[1:3] and v[5:] == e[5:] and np.array_equal(v[3], e[3]) and np.array_equal(v[4], e[4])
            assert len(ov.cache) <= C.Overlay.LRU and len(ov.voo) <= C.Overlay.PROFUNDIDADE
    distintos = len({os.stat(os.path.join(d, f"quadro_{k:05d}.png")).st_ino for k in range(n)})
    assert ov.lidos == distintos, "nenhum PNG decodificado duas vezes"


def test_passada_previa_so_presenca_uma_vez_por_inode(tmp_path):
    n = 90
    d = _pasta_overlay(tmp_path, n)
    with ThreadPoolExecutor(2) as pool:
        ov = C.Overlay(d, pool)
        ks = ov.presentes(range(n + 5))                                    # 5 quadros além do fim: sem arquivo
        assert ks == list(range(2 * n // 3))
        lidos = ov.lidos
        assert lidos == len({os.stat(os.path.join(d, f"quadro_{k:05d}.png")).st_ino for k in range(n)})
        assert ov.presentes(range(n)) == ks and ov.lidos == lidos          # já sabido: não lê de novo
        assert ov.pegar(n - 1) is None and ov.lidos == lidos               # vazio sabido: nem decodifica
        assert len(ov.cache) == 0                                          # a presença não guarda quadro


def test_lru_no_lugar_do_clear(tmp_path):
    d = _pasta_overlay(tmp_path, 120, repetir=1)
    ov = C.Overlay(d)
    for k in range(60):
        ov.pegar(k)
    assert len(ov.cache) == C.Overlay.LRU
    lidos = ov.lidos
    ov.pegar(59)
    ov.pegar(50)
    assert ov.lidos == lidos, "os últimos 16 continuam no cache"


# ---------------------------------------------------------------- leitor: -filter_threads e nova tentativa no EAGAIN
def _ffmpeg_falso(tmp_path, monkeypatch, erros: list[str], quadros=3, W=8, H=4):
    """ffmpeg de mentira no PATH: as primeiras chamadas saem com cada erro de `erros`; depois entrega `quadros` quadros."""
    b = tmp_path / "bin"
    b.mkdir()
    cont = tmp_path / "chamadas.txt"
    f = b / "ffmpeg"
    f.write_text(f"""#!{sys.executable}
import sys, pathlib
c = pathlib.Path({str(cont)!r})
linhas = c.read_text().splitlines() if c.exists() else []
c.write_text("\\n".join(linhas + [" ".join(sys.argv[1:])]) + "\\n")
erros = {erros!r}
if len(linhas) < len(erros):
    sys.stderr.write(erros[len(linhas)] + "\\n")
    sys.exit(1)
sys.stdout.buffer.write(bytes([7]) * ({W} * {H} * 3 * {quadros}))
""")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{b}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    return lambda: cont.read_text().splitlines() if cont.exists() else []


def test_leitor_tenta_de_novo_quando_falta_thread(tmp_path, monkeypatch):
    chamadas = _ffmpeg_falso(tmp_path, monkeypatch, ["Error: Resource temporarily unavailable", "pthread_create failed: Resource temporarily unavailable"])
    q = list(C.leitor("x.mp4", 8, 4))
    assert len(q) == 3 and q[0].shape == (4, 8, 3) and int(q[0][0, 0, 0]) == 7
    assert len(chamadas()) == 3
    assert "-filter_threads 2" in chamadas()[0]


def test_leitor_nao_insiste_em_arquivo_ruim(tmp_path, monkeypatch):
    chamadas = _ffmpeg_falso(tmp_path, monkeypatch, ["Invalid data found when processing input"])
    assert list(C.leitor("x.mp4", 8, 4)) == []
    assert len(chamadas()) == 1                                           # erro de verdade: uma tentativa só, como antes


def test_leitor_desiste_depois_das_tentativas(tmp_path, monkeypatch):
    chamadas = _ffmpeg_falso(tmp_path, monkeypatch, ["Resource temporarily unavailable"] * 10)
    assert list(C.leitor("x.mp4", 8, 4)) == []
    assert len(chamadas()) == C.TENTATIVAS_LEITOR


def test_leitor_tenta_de_novo_quando_o_fork_e_negado(tmp_path, monkeypatch):
    _ffmpeg_falso(tmp_path, monkeypatch, [])
    real, vezes = C.subprocess.Popen, []

    def Popen(*a, **k):
        vezes.append(1)
        if len(vezes) == 1:
            raise BlockingIOError(11, "Resource temporarily unavailable")
        return real(*a, **k)
    monkeypatch.setattr(C.subprocess, "Popen", Popen)
    assert len(list(C.leitor("x.mp4", 8, 4))) == 3 and len(vezes) == 2


def test_filter_threads_nunca_abaixo_de_2(monkeypatch):
    monkeypatch.delenv("EDITOR_FFMPEG_FILTER_THREADS", raising=False)
    assert C.filter_threads() == "2"
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "1")
    assert C.filter_threads() == "2"
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "4")
    assert C.filter_threads() == "4"
    monkeypatch.setenv("EDITOR_FFMPEG_FILTER_THREADS", "x")
    assert C.filter_threads() == "2"


def test_leitor_real_fecha_no_meio(tmp_path):
    """Consumidor que para no 1o quadro (o salto lê só um): o ffmpeg morre e nada fica pendurado."""
    import subprocess
    arq = tmp_path / "p.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x2060c0:s=64x32:r=30:d=2", "-pix_fmt", "yuv420p",
                    str(arq)], check=True)
    rd = C.leitor(str(arq), 64, 32)
    assert next(rd).shape == (32, 64, 3)
    rd.close()
    assert len(list(C.leitor(str(arq), 64, 32))) == 60
