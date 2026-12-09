"""estab_borda (09/12, regra do dono de 11/11): plano estabilizado sem borda preta/esticada e sem ondular. Aviso, não bloqueia.
Vídeo sintético (textura que anda devagar) com o plano P2 estabilizado; os defeitos são desenhados só nele."""
import math
import subprocess

import numpy as np
import pytest

from motor import config

W, H, FPS, DUR = 540, 960, 30, 4.0
PUNCH_DUR = 1.4


def _textura(seed=3):
    import cv2
    rng = np.random.default_rng(seed)
    base = rng.uniform(0, 255, (H + 200, W + 200)).astype(np.float32)
    base = cv2.GaussianBlur(base, (0, 0), 3)
    base = (base - base.min()) / (base.max() - base.min()) * 140 + 60
    for _ in range(60):                                  # cantos fortes para o LK
        x, y = rng.integers(0, W + 150), rng.integers(0, H + 150)
        cv2.rectangle(base, (int(x), int(y)), (int(x) + 30, int(y) + 20), float(rng.uniform(40, 220)), -1)
    return base


def _video(tmp_path, defeito=None, nome="f.mp4"):
    base = _textura()
    n = int(DUR * FPS)
    quadros = []
    for i in range(n):
        t = i / FPS
        ox, oy = 100 + 8 * t, 100 + 4 * t                      # câmera que anda devagar e liso (movimento de verdade)
        if defeito == "onda" and t >= 2.0:
            ox += 4 * math.sin(2 * math.pi * 3 * t)               # ondulação de 3 Hz, 4 px (8 px numa saída de 1080)
            oy += 3 * math.cos(2 * math.pi * 3 * t)
        q = base[int(oy):int(oy) + H, int(ox):int(ox) + W].copy()
        if defeito == "escala" and t >= 2.0:                      # respiração de escala: 1 +- 1,5% a 2 Hz (zoom que pulsa)
            import cv2
            z = 1 + 0.015 * math.sin(2 * math.pi * 2 * t)
            cw, ch = W / z, H / z
            q = cv2.getRectSubPix(base, (int(cw), int(ch)), (ox + W / 2, oy + H / 2))
            q = cv2.resize(q, (W, H), interpolation=cv2.INTER_LINEAR)
        if defeito == "punch" and 2.0 <= t < 2.0 + PUNCH_DUR:       # zoom PLANEJADO do enquadre (punch 1,0 -> 1,15, smoothstep)
            import cv2
            u = (t - 2.0) / PUNCH_DUR
            z = 1 + 0.15 * u * u * (3 - 2 * u)
            q = cv2.getRectSubPix(base, (int(W / z), int(H / z)), (ox + W / 2, oy + H / 2))
            q = cv2.resize(q, (W, H), interpolation=cv2.INTER_LINEAR)
        if defeito in ("preta", "tarja") and (t >= 2.0 or defeito == "tarja"):
            q[:, :16] = 0                                         # faixa preta de 16 px na esquerda
        if defeito == "esticada" and t >= 2.0:
            q[:, :16] = q[:, 16:17]                               # borda replicada (o que o BORDER_REPLICATE deixa)
        quadros.append(np.repeat(q[:, :, None], 3, 2).clip(0, 255).astype(np.uint8))
    out = tmp_path / nome
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out


def _edl(estab_p2="auto"):
    return {"versao": "1", "projeto": "p", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": DUR, "fontes": {}, "voz": [],
            "planos": [{"id": "P1", "fonte": "a", "s0": 0, "t0": 0.0, "t1": 2.0, "estab": "nao"},
                       {"id": "P2", "fonte": "a", "s0": 2, "t0": 2.0, "t1": 4.0, "estab": estab_p2}],
            "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}}


MONT = {"planos": {"P1": {"estab": False}, "P2": {"estab": True, "estab_metodo": "vidstab", "jit_depois": 0.4}}}


def _rodar(f, edl, montagem=MONT):
    from motor.etapas import qa
    rel = qa.conferir(f, edl, config.carregar(), so=["estab_borda"], montagem=montagem)
    assert rel["aprovado"], "estab_borda é aviso: nunca reprova a versão"
    return rel["checagens"][0]


def test_plano_limpo_passa(tmp_path, dados):
    c = _rodar(_video(tmp_path), _edl())
    assert c["ok"] and not c["bloqueia"], c["detalhe"]
    p2 = c["valor"]["planos"][0]
    assert p2["plano"] == "P2" and "borda" not in p2 and p2["ondulacao"]["tremor_px"] < 2.0, p2


@pytest.mark.parametrize("defeito,palavra", [("preta", "preta"), ("esticada", "esticada")])
def test_borda_no_plano_estabilizado_avisa(tmp_path, dados, defeito, palavra):
    c = _rodar(_video(tmp_path, defeito), _edl())
    assert not c["ok"] and not c["bloqueia"], c
    assert palavra in c["detalhe"] and "borda" in c["detalhe"] and "2," in c["detalhe"], c["detalhe"]
    p2 = c["valor"]["planos"][0]
    assert p2["borda"]["lados"] == ["esquerda"] and c["evidencia"], p2


def test_tarja_da_fonte_nao_conta(tmp_path, dados):
    """A mesma faixa no plano vizinho SEM estabilização é da gravação (tarja), não da estabilização."""
    c = _rodar(_video(tmp_path, "tarja"), _edl())
    assert c["ok"], c["detalhe"]
    assert c["valor"]["planos"][0].get("faixa_da_fonte") == ["esquerda"]


def test_ondulacao_avisa(tmp_path, dados):
    c = _rodar(_video(tmp_path, "onda"), _edl())
    assert not c["ok"] and "ondulando" in c["detalhe"], c["detalhe"]
    assert c["valor"]["planos"][0]["ondulacao"]["tremor_px"] > 2.0


def test_respiracao_de_escala_avisa(tmp_path, dados):
    c = _rodar(_video(tmp_path, "escala"), _edl())
    on = c["valor"]["planos"][0]["ondulacao"]
    assert not c["ok"] and "ondulando" in c["detalhe"] and on["escala_px"] > 3.0, (on, c["detalhe"])


def test_sem_plano_estabilizado_nao_se_aplica(tmp_path, dados):
    f = _video(tmp_path, "preta")
    mont = {"planos": {"P1": {"estab": False}, "P2": {"estab": False}}}
    c = _rodar(f, _edl(), montagem=mont)
    assert c["ok"] and "não se aplica" in c["detalhe"], c
    # sem registro da montagem (plano do cache) e estab "auto": não mede e diz quantos ficaram de fora
    c = _rodar(f, _edl("auto"), montagem={})
    assert c["ok"] and "cache" in c["detalhe"], c
    # sem registro, mas o EDL manda estabilizar: mede
    c = _rodar(f, _edl("sim"), montagem={})
    assert not c["ok"] and "borda" in c["detalhe"], c


def test_cena_escura_nao_vira_borda():
    """Quadro com o miolo escuro não é medido (cena escura de verdade); miolo claro com faixa preta é."""
    from motor.etapas.qa.estab_borda import bordas
    g = np.full((480, 270), 20, np.uint8)
    g[:, :6] = 0
    assert bordas(g, 2) is None
    g[:] = 120
    g[:, :6] = 0
    assert bordas(g, 2) == {"esquerda": {"tipo": "preta", "cobre": 1.0}}
    g[:, :6] = 120
    assert bordas(g, 2) == {}


def test_zoom_planejado_do_enquadre_nao_e_ondulacao(tmp_path, dados):
    """09/12 (revisão): plano curto estabilizado com punch (enquadre 1,0 -> 1,15) dava "ondulando" sem tremor nenhum."""
    edl = _edl()
    edl["planos"][1].update(t1=2.0 + PUNCH_DUR, enquadre=[[0, 1.0, 0.5, 0.5], [1, 1.15, 0.5, 0.5]])
    edl["planos"].append({"id": "P3", "fonte": "a", "s0": 3.4, "t0": 2.0 + PUNCH_DUR, "t1": 4.0, "estab": "nao"})
    mont = {"planos": {**MONT["planos"], "P3": {"estab": False}}}
    c = _rodar(_video(tmp_path, "punch"), edl, montagem=mont)
    on = c["valor"]["planos"][0]["ondulacao"]
    assert c["ok"] and "ondulando" not in c["detalhe"] and on["escala_px"] < 1.5, (on, c["detalhe"])


def test_zoom_planejado_conta_o_enquadre_e_residuo_preserva_rampa():
    from motor.etapas.qa.estab_borda import _residuo, zoom_planejado
    p = {"t0": 2.0, "t1": 3.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.15, 0.5, 0.5]]}
    passos = zoom_planejado(p, 2.0, 31, 30.0)
    assert len(passos) == 30 and abs(float(passos.sum()) - np.log(1.15)) < 1e-6
    rampa = np.linspace(0, 10, 40)
    assert np.abs(_residuo(rampa, 15)).max() < 1e-9          # antes ("edge"): sobrava resíduo nas pontas
