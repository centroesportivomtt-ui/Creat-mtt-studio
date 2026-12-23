"""22/12 (filme do açougue v10): rosto escuro em sala de parede branca. A exposição do plano com gente é decidida também pelo rosto.

A parede puxa a mediana do quadro para cima, o balanço da cena escurecia o plano inteiro e o rosto de pele escura chegava ao filme
quase preto. Aqui tudo é imagem inventada: um retângulo cor de pele numa parede branca, e um detector de mentira que o acha."""
import inspect
import subprocess

import numpy as np
import pytest

from motor.etapas import cor as C
from motor.etapas.montagem import luz_rosto as LR
from motor.etapas.montagem import planos as PL
from motor.etapas.montagem.comum import Fontes

W, H, FPS = 180, 320, 30
PAREDE = (158, 156, 154)                 # luma ~0,61: a mediana do quadro
LAMPADA = (236, 236, 236)
PELE_ESCURA = (56, 78, 118)              # BGR, luma ~0,33
PELE_CLARA = (128, 158, 214)             # luma ~0,66
CAIXA = (60, 90, 60, 80)                 # x, y, w, h do rosto em px
BAL = {"ganho": [1.0, 1.0, 1.02], "exp": 0.88}       # o balanço que a mediana da parede pede (loja)


def _quadro(pele=PELE_ESCURA, caixa=CAIXA):
    q = np.zeros((H, W, 3), np.uint8)
    q[:] = PAREDE
    q[10:40, 60:120] = LAMPADA
    x, y, w, h = caixa
    q[y:y + h, x:x + w] = pele
    return q


def _video(arq, *quadros, dur=2.0):
    """Cada quadro parado por `dur` segundos, sem perda, faixa tv bt709."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv444p", "-colorspace", "bt709", "-color_range", "tv",
                          "-c:v", "libx264", "-qp", "0", "-g", "15", str(arq)], stdin=subprocess.PIPE)
    for q in quadros:
        for _ in range(int(dur * FPS)):
            p.stdin.write(q.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return str(arq)


@pytest.fixture(autouse=True)
def _detector(monkeypatch):
    """O "rosto" é o retângulo cor de pele: caixa pela máscara de pele do quadro. Conta as leituras."""
    import motor.provedores.visao_local as VL

    class Falso:
        vezes = 0

        def __init__(self, cfg, modelo=None):
            pass

        def detectar(self, bgr):
            Falso.vezes += 1
            m = C.mascara_pele(bgr) > 0
            if m.sum() < 60:
                return []
            ys, xs = np.nonzero(m)
            h, w = m.shape
            return [[xs.min() / w, ys.min() / h, (xs.max() - xs.min() + 1) / w, (ys.max() - ys.min() + 1) / h, 0.95]]
    monkeypatch.setattr(VL, "DetectorRostos", Falso)
    LR._MEDIDAS.clear()
    return Falso


def _plano(pid, t0, t1, s0, **k):
    return {"id": pid, "bloco": "b", "t0": t0, "t1": t1, "fonte": "a", "s0": s0, "vel": 1.0, "enquadre": [[0, 1, .5, .5], [1, 1, .5, .5]],
            "cor": "loja", "balanco": dict(BAL), "estab": "nao", **k}


def _edl(arq, *planos):
    return {"formato": {"w": W, "h": H, "fps": FPS}, "fontes": {"a": {"chave": arq}}, "planos": list(planos), "origem": {"cerebro": "x"}}


def _luma(px):
    return float(np.asarray(px, np.float64).reshape(-1, 3).mean(0) @ C._WY / 255)


def _rosto(q):
    x, y, w, h = CAIXA
    return q[y + 20:y + h - 20, x + 15:x + w - 15]


def _filme(arq):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", arq, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, H, W, 3)


def _angulo(q):
    b, g, r = np.asarray(q, np.float64).reshape(-1, 3).mean(0) / 255
    return C.angulo_rgb([r, g, b])


# ---------------------------------------------------------------- o defeito, de ponta a ponta (com o render de verdade)
def test_rosto_escuro_em_parede_branca_sai_claro_e_a_parede_nao_estoura(tmp_path):
    fonte = _quadro()
    edl = _edl(_video(tmp_path / "a.mp4", fonte), _plano("P1", 0.0, 1.0, 0.2), _plano("P2", 1.0, 1.5, 1.3))
    antes = _filme(PL.renderizar(edl, Fontes(edl), tmp_path / "c0", workers=1, nice=0)["P1"]["arquivo"])
    reg = PL.registrar_luz_rosto(edl, Fontes(edl), "yunet", cache=tmp_path / "c1", nice=0)
    res = PL.renderizar(edl, Fontes(edl), tmp_path / "c1", workers=1, nice=0)
    p1, p2 = _filme(res["P1"]["arquivo"]), _filme(res["P2"]["arquivo"])
    na_fonte = _luma(_rosto(fonte))
    assert _luma(_rosto(antes[15])) < 0.85 * na_fonte             # o defeito: o motor escurecia o rosto que a câmera gravou
    agora = _luma(_rosto(p1[15]))
    assert 1.05 * na_fonte < agora <= LR.GANHO_MAX * na_fonte      # claro, com teto sobre a gravação
    assert abs(_angulo(_rosto(p1[15])) - _angulo(_rosto(antes[15]))) < 2.5          # o matiz da pele é o mesmo
    lampada = p1[15][15:35, 70:110]
    assert lampada.max() < 250 and _luma(lampada) < 0.96           # lâmpada não vira branco chapado
    assert _luma(p1[15][200:260, 20:60]) < 0.80                    # nem a parede
    # igual no plano inteiro e entre os planos do mesmo take
    assert reg["planos"]["P1"] == reg["planos"]["P2"] == edl["origem"]["rosto_luz"]["planos"]["P1"]
    assert np.ptp([_luma(_rosto(q)) for q in [*p1, *p2]]) < 0.006
    assert res["P1"]["info"]["rosto_luz"][0]["rosto"] == pytest.approx(na_fonte, abs=0.02)


def test_rosto_bem_exposto_e_plano_sem_gente_ficam_identicos(tmp_path):
    sem_gente = _quadro(PAREDE)
    for nome, q in (("clara", _quadro(PELE_CLARA)), ("vazia", sem_gente)):
        edl = _edl(_video(tmp_path / f"{nome}.mp4", q), _plano("P1", 0.0, 1.0, 0.2))
        chave = PL._a_fazer(edl, Fontes(edl), tmp_path / "c", tocar=False)[0]["P1"]["arquivo"]
        assert PL.registrar_luz_rosto(edl, Fontes(edl), "yunet") is None
        assert edl["origem"] == {"cerebro": "x"}                   # nem a marca entra: o filme pronto continua reaproveitável
        assert PL._a_fazer(edl, Fontes(edl), tmp_path / "c", tocar=False)[0]["P1"]["arquivo"] == chave
    escura = _edl(_video(tmp_path / "e.mp4", _quadro()), _plano("P1", 0.0, 1.0, 0.2))
    chave = PL._a_fazer(escura, Fontes(escura), tmp_path / "c", tocar=False)[0]["P1"]["arquivo"]
    assert PL.registrar_luz_rosto(escura, Fontes(escura), "yunet")
    assert PL._a_fazer(escura, Fontes(escura), tmp_path / "c", tocar=False)[0]["P1"]["arquivo"] != chave     # o clipe escuro do cache não volta


# ---------------------------------------------------------------- a pele
def test_ninguem_vira_o_tom_do_outro_e_o_teto_vale_sobre_a_gravacao():
    lumas = [0.10, 0.16, 0.22, 0.28, 0.34, 0.40]
    quer = [LR.desejado(x, "loja") for x in lumas]
    assert all(b > a + 0.01 for a, b in zip(quer, quer[1:]))       # a ordem dos tons de pele é a da gravação
    assert all(x < q <= LR.GANHO_MAX * x + 1e-9 for x, q in zip(lumas, quer))
    assert LR.desejado(0.7, "loja") == LR.alvo_rosto("loja")       # rosto claro não é clareado
    assert LR.desejado(0.3, "palco") < 0.3 < LR.desejado(0.3, "loja")      # show e noite continuam baixos de propósito


def test_curva_levanta_sombra_e_meio_tom_sem_tocar_nas_altas_nem_no_matiz():
    x = np.linspace(0, 1, 256)
    for g in (0.9, 0.75, LR.GAMA_MIN):
        c = LR.curva(g, x)
        assert c[0] == 0 and np.all(np.diff(c) > 0) and np.all(c >= x - 1e-12)
        assert np.allclose(c[x >= LR.ALTAS[1]], x[x >= LR.ALTAS[1]])
        assert c[90] - x[90] > c[200] - x[200]
    ref = np.array([[PELE_ESCURA, (30, 30, 200), (240, 240, 240), (0, 0, 0)]], np.uint8)
    o = LR.aplicar_curva(ref, LR.GAMA_MIN)
    assert abs(_angulo(o[0, 0]) - _angulo(ref[0, 0])) < 1.0 and _luma(o[0, 0]) > 1.2 * _luma(ref[0, 0])
    assert o[0, 1, 2] < 230 and np.array_equal(o[0, 2:], ref[0, 2:])       # vermelho forte não estoura; branco e preto iguais


# ---------------------------------------------------------------- a decisão
def test_cada_luz_do_take_tem_a_sua_decisao_e_a_cor_cenas_tambem(tmp_path):
    """Fonte com duas salas: na primeira o rosto está escuro, na segunda está bem. O plano que atravessa leva uma decisão por cena."""
    arq = _video(tmp_path / "a.mp4", _quadro(), _quadro(PELE_CLARA))
    outra = {"ganho": [1.0, 1.0, 1.0], "exp": 1.1}
    edl = _edl(arq, _plano("P1", 0, 1, 0.3), _plano("P2", 1, 2, 2.6, balanco=outra),
               _plano("P3", 2, 4, 1.0, cor_cenas=[{"s": 2.0, "de": 1.9, "cor": "loja", "balanco": outra}]))
    ds = PL.registrar_luz_rosto(edl, Fontes(edl), "yunet")["planos"]
    assert set(ds) == {"P1", "P3"} and ds["P3"][0] == ds["P1"][0] and ds["P3"][1] is None
    q = LR.no_plano(edl, edl["planos"][2])
    assert q["rosto_luz"] == ds["P1"][0] and "rosto_luz" not in q["cor_cenas"][0] and "rosto_luz" not in edl["planos"][2]


def test_figurante_e_rosto_fora_do_enquadramento_nao_decidem(tmp_path):
    def decide(nome, q, **k):
        edl = _edl(_video(tmp_path / nome, q), _plano("P1", 0.0, 1.0, 0.2, **k))
        return PL.registrar_luz_rosto(edl, Fontes(edl), "yunet")
    assert decide("grande.mp4", _quadro())
    assert decide("figurante.mp4", _quadro(caixa=(80, 90, 12, 13))) is None
    assert decide("fora.mp4", _quadro(), enquadre=[[0, 3, .85, .85], [1, 3, .85, .85]]) is None      # zoom na outra ponta do quadro


def test_poucas_leituras_por_take_e_a_medida_fica_guardada(tmp_path, _detector):
    edl = _edl(_video(tmp_path / "a.mp4", _quadro(), dur=6), *[_plano(f"P{i}", i, i + 1, i * 0.9) for i in range(6)])
    a = PL.registrar_luz_rosto(edl, Fontes(edl), "yunet", cache=tmp_path / "c")
    assert a and len(a["planos"]) == 6 and 1 <= _detector.vezes <= LR.AMOSTRAS
    LR._MEDIDAS.clear()                                            # outro processo: vale o que está no disco
    n = _detector.vezes
    assert PL.registrar_luz_rosto(edl, Fontes(edl), "yunet", cache=tmp_path / "c") == a and _detector.vezes == n


def test_sem_detector_desligado_ou_com_erro_a_cor_e_a_de_sempre(tmp_path, monkeypatch):
    edl = _edl(_video(tmp_path / "a.mp4", _quadro()), _plano("P1", 0.0, 1.0, 0.2))
    p = edl["planos"][0]
    assert PL.registrar_luz_rosto(edl, Fontes(edl), "yunet") and LR.no_plano(edl, p) != p
    monkeypatch.setenv("EDITOR_ROSTO_LUZ", "0")
    assert LR.no_plano(edl, p) is p and PL.registrar_luz_rosto(edl, Fontes(edl), "yunet") is None and "rosto_luz" not in edl["origem"]
    monkeypatch.delenv("EDITOR_ROSTO_LUZ")
    edl["origem"]["rosto_luz"] = {"algo": LR.ALGO, "planos": {"P1": [{"algo": LR.ALGO, "gama": 0.7}]}}
    assert PL.registrar_luz_rosto(edl, Fontes(edl), None) is None and "rosto_luz" not in edl["origem"]   # decisão velha não sobra
    LR._MEDIDAS.clear()
    monkeypatch.setattr(LR, "ler_quadro", lambda *a, **k: 1 / 0)
    assert PL.registrar_luz_rosto(edl, Fontes(edl), "yunet") is None and LR.no_plano(edl, p) is p


def test_a_montagem_decide_antes_de_gravar_o_edl_e_de_olhar_o_cache():
    import motor.etapas.montagem as M
    fonte = inspect.getsource(M)
    assert 0 < fonte.index("PL.registrar_luz_rosto(") < fonte.index("if hash_obj(edl) != antes:") < fonte.index("limpar_cache_planos(ctx.cfg, edl, fontes_edl)")


def test_o_pedaco_escuro_da_abertura_decide_a_luz_sozinho(monkeypatch):
    """23/12: a câmera ainda acertava a luz no começo do take. Na média do take inteiro o pedaço continuava escuro."""
    import types

    from motor.etapas.montagem import luz_rosto as LR
    grupos = []
    monkeypatch.setattr(LR, "meta", lambda v: types.SimpleNamespace(w=2160, h=3840, tem_video=True))
    monkeypatch.setattr(LR, "_decidir_luz", lambda grupo, *a: grupos.append([p["id"] for p, *_ in grupo]))
    planos = [{"id": i, "fonte": "C01", "t0": k, "t1": k + 1, "s0": k, "cor": "neutro"} for k, i in enumerate(("P00", "P01", "P02"))]
    edl = {"formato": {}, "planos": planos, "origem": {"abertura": {"escuro": "P00"}}}
    fontes = types.SimpleNamespace(video=lambda f: "x")
    LR.registrar(edl, planos, fontes, "modelo")
    assert sorted(grupos) == [["P00"], ["P01", "P02"]]
    grupos.clear()
    LR.registrar({**edl, "origem": {}}, planos, fontes, "modelo")
    assert grupos == [["P00", "P01", "P02"]]
