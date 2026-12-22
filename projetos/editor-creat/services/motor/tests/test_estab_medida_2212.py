"""22/12 (filme do açougue, p_484280532a v3: «ondulando em 10 plano(s)», P26 com 171 px de escala, P42 81 px, P15 35 px). Regra do
dono: vídeo tremido é sempre estabilizado, sem ondular e sem borda preta. Aqui, com o movimento da câmera CONHECIDO (cena fabricada:
fundo com textura, uma pessoa grande de camisa estampada andando na frente, tremor de mão, panorâmica e aproximação):
- o LK segue o fundo, não a pessoa;
- o caminho novo é o mais liso que cabe na margem e a panorâmica passa inteira;
- a saída é medida na régua da conferência e fica a melhor entre LK, vidstab e a gravação: nunca pior do que a gravação;
- a régua diz ao lado o que é gesto de quem grava, sem mudar as medidas de sempre;
- o filme de antes (sem o contrato novo) monta igual."""
import copy
import json
import math
import pathlib
import subprocess

import numpy as np
import pytest

from motor.etapas import conserto_local as CL
from motor.etapas.montagem import planos as PL
from motor.etapas.qa import estab_borda as EB

from motor.etapas.rastro_fundo import RastroFundo

FPS = 30


TAM = (0.70, 0.70)            # a pessoa: largura e altura, em fração do quadro


def _fundo(w, h, seed=7):
    import cv2
    rng = np.random.default_rng(seed)
    b = cv2.GaussianBlur(rng.uniform(0, 255, (h, w)).astype(np.float32), (0, 0), 3)
    b = (b - b.min()) / (b.max() - b.min()) * 60 + 90
    for _ in range(w * h // 5200):                          # prateleiras e azulejos: contraste baixo
        x, y = int(rng.integers(0, w - 60)), int(rng.integers(0, h - 50))
        cv2.rectangle(b, (x, y), (x + int(rng.integers(14, 60)), y + int(rng.integers(10, 50))), float(rng.uniform(70, 175)), -1)
    return b


def _pessoa(w, h, seed=3):
    """Camisa estampada: poucos traços, contraste no máximo (os cantos mais fortes do quadro)."""
    import cv2
    rng = np.random.default_rng(seed)
    p = np.full((h, w), 235, np.float32)
    for _ in range(130):
        x, y = int(rng.integers(0, w - 14)), int(rng.integers(0, h - 14))
        cv2.rectangle(p, (x, y), (x + 9, y + 9), float(rng.choice([5, 250])), -1)
    m = np.zeros((h, w), np.float32)
    cv2.ellipse(m, (w // 2, h // 2), (w // 2 - 2, h // 2 - 2), 0, 0, 360, 1, -1)
    return p, m


def _tremor(t, a=1.0):
    return (a * (7 * math.sin(2 * math.pi * 3.1 * t) + 4 * math.sin(2 * math.pi * 5.3 * t + 1)),
            a * (6 * math.cos(2 * math.pi * 2.6 * t) + 3 * math.sin(2 * math.pi * 6.1 * t)))


def _curva(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _camera(n, cena):
    """(n, 4): x, y (px da fonte), giro e log da escala da câmera em cada quadro."""
    out = []
    for i in range(n):
        t = i / FPS
        x, y = _tremor(t)
        th, z = 0.006 * math.sin(2 * math.pi * 2.0 * t), 0.004 * math.sin(2 * math.pi * 2.7 * t)
        if cena == "panoramica":                            # vira a câmera: 300 px de fonte (70% da largura) em 0,8 s
            x += 300 * _curva((t - 0.9) / 0.8)
        if cena == "aproxima":                              # a lente do celular: 1x para 2x em 12 quadros
            z += math.log(2) * _curva((t - 1.1) / 0.4)
        out.append((x, y, th, z))
    return np.array(out)


def _quadros(cena="parada", pessoa=0.0, n=80, w=432, h=768):
    import cv2
    M0 = 420
    base = _fundo(w + 2 * M0, h + 2 * M0)
    cam = _camera(n, cena)
    pw, ph = int(w * TAM[0]), int(h * TAM[1])
    cam_p, m = _pessoa(pw, ph)
    out = []
    for i in range(n):
        x, y, th, z = cam[i]
        img = base
        if pessoa:                                          # anda no mundo: balança com o passo, na frente do fundo
            t = i / FPS
            px = M0 + w * (1 - TAM[0]) / 2 + pessoa * 26 * math.sin(2 * math.pi * 1.4 * t) + (300 * _curva((t - 0.9) / 0.8) if cena == "panoramica" else 0)
            py = M0 + h * 0.30 + pessoa * 12 * math.sin(2 * math.pi * 2.8 * t)
            img = base.copy()
            A = np.float32([[1, 0, px], [0, 1, py]])
            f = cv2.warpAffine(cam_p, A, (img.shape[1], img.shape[0]))
            mm = cv2.warpAffine(m, A, (img.shape[1], img.shape[0]))
            img = img * (1 - mm) + f * mm
        s = math.exp(z)
        co, si = math.cos(th) / s, math.sin(th) / s
        # ponto do quadro -> ponto do mundo (a câmera em x, y; giro e zoom no meio do quadro)
        A = np.array([[co, -si], [si, co]])
        c = np.array([M0 + w / 2 + x, M0 + h / 2 + y])
        b = c - A @ np.array([w / 2, h / 2])
        q = cv2.warpAffine(img, np.hstack([A, b[:, None]]), (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
        out.append(np.clip(q, 0, 255).astype(np.uint8))
    return out, cam


def _video(pasta, nome, quadros):
    h, w = quadros[0].shape
    out = pathlib.Path(pasta) / f"{nome}.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out


FMT = {"w": 540, "h": 960, "fps": FPS}


def _plano(**k):
    return {"id": "P01", "t0": 0.0, "t1": 2.6, "fonte": "C01", "s0": 0.0, "vel": 1.0, "estab": "sim", "estab_metodo": "lk",
            "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]], "cor": "neutro", **k}


def _regua(arq, p):
    """A conta da conferência (qa/estab_borda.checar) no clipe pronto."""
    j = EB.janela_do_plano(p, FPS, [])
    qs = EB.ler_cinza(arq, j[0], j[1] - j[0], 540, 960)
    g = qs[:, ::2, ::2]
    return EB.medir_ondulacao(g, None, EB.zoom_planejado(p, j[0], len(g), FPS), FPS, 960.0), {k for k, v in EB._bordas_do_plano(qs, 2)[0].items() if len(v) >= 2}


def _render(pasta, src, nome, **k):
    p = _plano(**k)
    out = pathlib.Path(pasta) / f"{nome}.mp4"
    info = PL.render_plano(p, str(src), 0.0, str(out), FMT, nice=0)
    on, bordas = _regua(out, p)
    return info, on, bordas


# ---------------------------------------------------------------- 1) segue o fundo, não quem se mexe
def _erro(passos, cam):
    """RMS (px) entre o caminho medido e o da câmera, sem o nível médio. A imagem anda ao contrário da câmera."""
    c = PL.caminho_de(passos)[:, :2]
    v = -(cam[:, :2] - cam[0, :2])
    d = c - v
    return float(np.sqrt(((d - d.mean(0)) ** 2).sum(1).mean()))


def test_o_rastro_segue_o_fundo_com_gente_grande_na_frente():
    import cv2
    qs, cam = _quadros(pessoa=1.0, n=60)
    r = RastroFundo(cv2, 432, 768)
    antes = [(0.0,) * 4]
    for a, b in zip(qs, qs[1:]):
        r.passo(a, b)
        antes.append(PL.passo_lk_escala(cv2, a, b))
    novo, velho = _erro(r.passos, cam), _erro(antes, cam)
    assert novo < 1.5, (novo, velho)
    assert velho > 6 * novo, (novo, velho)                  # o de antes seguia a camisa: o passo da pessoa entrava como câmera


# ---------------------------------------------------------------- 2) o caminho mais liso que cabe
def _sobra(x, k=15):
    return float(np.sqrt(np.mean(EB._residuo(np.asarray(x, float), k)[7:-7] ** 2)))


def test_caminho_liso_preserva_a_panoramica_e_nao_salta_no_limite():
    t = np.arange(120) / 30
    pan = np.array([400 * _curva((x - 1.2) / 0.7) for x in t])
    trem = 10 * np.sin(2 * np.pi * 3 * t)
    S = PL.suavizador(len(t), 15)
    d = PL.caminho_liso(pan + trem, -30, 30, S)
    assert np.abs(d).max() <= 30 + 1e-9
    longe = (t < 0.8) | (t > 2.4)                            # fora da virada o tremor some
    assert np.std((pan + trem + d - pan)[t < 0.8]) < 2.0
    assert abs((pan + trem + d)[-1] - (pan + trem + d)[0] - 400) < 45     # a panorâmica chega inteira no mesmo lugar
    velho = PL.correcao(np.stack([pan + trem, trem * 0, trem * 0], 1), PL.SIG_PADRAO, 30, 30)[:, 0]
    assert _sobra(pan + trem + d) < 0.85 * _sobra(pan + trem + velho)
    assert _sobra(pan + trem + d) < _sobra(pan + trem) and longe.any()
    # velocidade constante não custa nada: a correção de uma rampa pura é zero
    assert np.abs(PL.caminho_liso(np.arange(120) * 9.0, -30, 30, S)).max() < 0.5
    # sem folga de um lado (janela na beira da fonte), a correção só anda para o outro
    um = PL.caminho_liso(trem, 0, 30, S)
    assert um.min() >= 0 and _sobra(trem + um) < 0.5 * _sobra(trem)


def test_passo_sem_medida_segue_a_velocidade_dos_vizinhos():
    ps = [(0.0,) * 4] + [(12.0, 0.0, 0.0, 0.0)] * 5 + [None] * 3 + [(12.0, 0.0, 0.0, 0.0)] * 5
    c = PL.caminho_de(ps)[:, 0]
    assert np.allclose(np.diff(c)[1:], 12.0)                 # antes o passo sem medida (ou acima de 12% da largura) parava o caminho


# ---------------------------------------------------------------- 3) a régua: o gesto ao lado, as medidas de sempre iguais
def _ond(x, ls=None, y=None):
    n = len(x) - 1
    p = np.zeros((n, 3))
    p[:, 0] = np.diff(x)
    if y is not None:
        p[:, 1] = np.diff(y)
    if ls is not None:
        p[:, 2] = np.diff(ls)
    return EB.ondulacao(p, 30, 4.0, 960.0)


def test_regua_separa_o_gesto_e_nao_perdoa_tremor():
    t = np.arange(76) / 30
    pan = np.array([200 * _curva((x - 0.8) / 0.8) for x in t])                 # px de 270 de largura: 800 px na saída
    trem = 3.0 * np.sin(2 * np.pi * 4.5 * t)                                   # 12 px na saída
    so_pan, so_trem, os_dois = _ond(pan), _ond(trem), _ond(pan + trem)
    assert so_pan["tremor_px"] > 20 and so_pan["gesto"]["tremor_px"] < 0.2 * so_pan["tremor_px"]
    assert "gesto" not in so_trem and so_trem["tremor_px"] > 6 and EB.ondula(so_trem)
    assert os_dois["gesto"]["tremor_px"] > 4 and EB.ondula(os_dois)            # tremor durante a virada continua contando
    # balanço grande de mão ou de passo (vai e volta) não é gesto
    for f, a in ((1.0, 7), (2.0, 10), (2.0, 14), (3.0, 10)):
        assert "gesto" not in _ond(a * np.sin(2 * np.pi * f * t)), (f, a)
    # aproximar 1x para 2x em 12 quadros: 87 px de «escala» na régua, e quase nada fora o gesto
    z = _ond(t * 0, ls=np.array([math.log(2) * _curva((x - 1.0) / 0.4) for x in t]))
    assert z["escala_px"] > 80 and z["gesto"]["escala_px"] < 0.12 * z["escala_px"]
    assert _ond(t * 3.0) == {"tremor_px": 0.0, "escala_px": 0.0, "medidos": 75}


# ---------------------------------------------------------------- 4) fica a melhor, nunca pior do que a gravação
def _m(tr, es, g=None):
    return {"tremor_px": tr, "escala_px": es, **({"gesto": {"tremor_px": g[0], "escala_px": g[1]}} if g else {})}


def test_melhor_saida():
    M = PL.melhor_saida
    assert M({"original": _m(20, 5), "lk": _m(4, 2), "vidstab": _m(3, 2)}) == "vidstab"
    assert M({"original": _m(20, 5), "lk": _m(3, 2), "vidstab": _m(3, 9)}) == "lk"
    assert M({"original": _m(5, 5), "lk": _m(9, 2), "vidstab": _m(4, 12)}) == "original"      # os dois pioram numa das réguas
    assert M({"original": _m(35, 90, (6, 5)), "lk": _m(36, 93, (2, 2)), "vidstab": _m(60, 90, (1, 1))}) == "lk"
    assert M({"original": _m(1.0, 1.0), "lk": _m(1.9, 2.9)}) == "original"                    # já estava firme
    assert M({"lk": _m(9, 9)}) == "lk" and M({"original": _m(3, 3)}) == "original" and M({"lk": None}) == "lk"
    # as pontas do plano também contam (a conferência lê no máximo 2,5 s do miolo)
    p = lambda m, i: {**m, "inteiro": i}                                                       # noqa: E731
    assert M({"original": p(_m(9, 4), _m(9, 4)), "lk": p(_m(2, 2), _m(14, 4)), "e8": p(_m(4, 3), _m(4, 3))}) == "e8"


def test_tremor_que_despenca_paga_um_pouco_de_escala():
    """Casos reais da revisão de 22/12, com as medidas da montagem: a gravação tremida ia crua para o filme."""
    M = PL.melhor_saida
    assert M({"original": _m(27.12, 17.06, (21.8, 3.7)), "e8": _m(5.61, 22.61, (3.8, 5.1))}, "e8") == "e8"         # e_1520, 5 a 8 s
    assert M({"original": _m(2.46, 10.78, (0.53, 0.93)), "lk": _m(0.85, 12.35, (0.4, 0.95))}) == "lk"            # a_1230, 9,5 s
    assert M({"original": _m(12.41, 2.58, (0.97, 2.48)), "vidstab": _m(7.34, 2.56, (0.44, 2.33))}) == "vidstab"  # e_1520, 50 s
    assert M({"original": _m(27, 10), "lk": _m(20, 14)}) == "original"                        # sem o tremor cair à metade, não paga
    assert M({"original": _m(27, 10), "lk": _m(5, 30)}) == "original"                         # e escala que triplica nunca


def test_nunca_pior_do_que_a_estabilizacao_anterior():
    M = PL.melhor_saida
    med = {"original": _m(20, 6), "lk": _m(6, 2), "e8": _m(2, 5)}
    assert M(med) == "lk" and M(med, "e8") == "e8"            # soma melhor, mas treme mais do que a de antes
    assert M({**med, "lk": _m(1.5, 2)}, "e8") == "lk"         # melhor nas duas: a nova
    assert M({"original": _m(20, 6), "lk": _m(5.8, 2.9), "e8": _m(6, 3)}, "e8") == "e8"      # empate na régua: fica a de antes
    assert M({**med, "e8": _m(26, 5)}, "e8") == "lk"          # a de antes pior do que a gravação não serve de régua


def _fun(m, f):
    return {**m, "fundo": f}


def test_com_gente_em_cena_vale_o_fundo():
    M = PL.melhor_saida
    # medido na cena fabricada: firmar o fundo (20,7 -> 1,3 px) mostra o passo da pessoa na régua que segue a camisa (35,8 -> 40,5)
    assert M({"original": _fun(_m(35.8, 2.7), _m(20.7, 2.9)), "lk": _fun(_m(40.5, 0.2), _m(1.3, 0.4))}) == "lk"
    # de longe pior na pessoa não passa, e fundo que piora também não
    assert M({"original": _fun(_m(20, 2.7), _m(20.7, 2.9)), "lk": _fun(_m(40.5, 0.2), _m(1.3, 0.4))}) == "original"
    assert M({"original": _fun(_m(35.8, 2.7), _m(5, 2.9)), "lk": _fun(_m(10, 0.2), _m(9, 0.4))}) == "original"
    # a de antes firmava a camisa e balançava o fundo (20,7 -> 42): não serve de régua
    assert M({"original": _fun(_m(31, 2.7), _m(20.7, 2.9)), "lk": _fun(_m(40.5, 0.2), _m(1.3, 0.4)), "e8": _fun(_m(5.6, 2.8), _m(42, 2.6))}, "e8") == "lk"


def test_ganho_pequeno_no_fundo_nao_paga_a_pessoa_balancando_mais():
    """Gravação real (e_1520, 0,3 s: a câmera anda com o homem da caixa na frente de uma parede lisa): a 1a versão desta escolha pôs o
    LK no filme (fundo 3,65 -> 3,01 px) com a régua da conferência subindo de 7,96 para 12,19 px."""
    ori = _fun(_m(7.96, 5.81, (4.42, 5.81)), _m(6.06, 3.27, (3.65, 3.27)))
    lk = _fun(_m(12.19, 8.93, (8.7, 4.3)), _m(4.64, 3.0, (3.01, 3.0)))
    vs = _fun(_m(9.79, 6.12, (6.0, 6.12)), _m(6.66, 3.81, (3.24, 3.81)))
    assert PL.melhor_saida({"original": ori, "lk": lk, "vidstab": vs}) == "original"
    # e a leitura do fundo só vale quando existe em todas: sem ela no LK, as duas saídas são comparadas pela régua de sempre
    assert PL.melhor_saida({"original": _fun(_m(9, 2), _m(4, 2)), "lk": _m(6, 2)}) == "lk"
    assert PL.melhor_saida({"original": _fun(_m(5, 2), _m(20, 2)), "lk": _m(6, 2)}) == "original"


def _lk(mult=1.05, v=1.0):
    return {"d": np.full((5, 3), v), "ds": np.ones(5) * 0.01, "mult": mult, "previsto": _m(1, 1), "transbordo_px": 0.0, "notas": []}


class _Buf(dict):
    fechado = False

    def fechar(self):
        self.fechado = True


def test_escolha_mede_todas_e_fecha_os_buffers_que_nao_usa():
    buf, vbuf = _Buf(), _Buf()
    r = {"buf": vbuf, "jit": 1.0, "zoom": 1.08, "preto": 0.0, "respira": 0.0, "optzoom": 2, "faixa": 0.0, "canto_px": 0}
    med = {id(buf): lambda d, ds: _m(20, 8) if d is None else (_m(9, 9) if ds is not None else _m(9, 7)), id(vbuf): lambda d, ds: _m(2, 2)}
    b, d, ds, z, info = PL.escolher_estab(buf, {"lk": _lk(), "e8": _lk(1.1)}, 1.0, lambda b, d, ds, m: med[id(b)](d, ds), lambda oz: r,
                                          mais=lambda: {"lk_imagem": _lk(1.16)})
    assert b is vbuf and d is None and buf.fechado and not vbuf.fechado and info["estab_metodo"] == "vidstab"
    assert set(info["estab_guarda"]["escolha"]) == {"original", "lk", "lk_sem_escala", "e8", "e8_sem_escala", "lk_imagem", "vidstab"}
    # o vidstab com borda preta nunca entra, nem na segunda tentativa
    buf, tentou = _Buf(), []

    def com_borda(oz):
        tentou.append(oz)
        return {**r, "buf": _Buf(), "canto_px": 40}
    b, d, ds, z, info = PL.escolher_estab(buf, {"lk": _lk()}, 1.0, lambda b, d, ds, m: _m(20, 8) if d is None else _m(9, 7), com_borda)
    assert b is buf and not buf.fechado and info["estab_metodo"] == "lk" and tentou == [2, 1] and z == 1.05
    # nada melhora: a gravação como veio (sem recorte), e a conferência continua medindo o plano
    b, d, ds, z, info = PL.escolher_estab(buf, {"lk": _lk(), "e8": _lk()}, 1.0, lambda b, d, ds, m: _m(5, 5) if d is None else _m(9, 7), None)
    assert d is None and z == 1.0 and info["estab"] and info["estab_metodo"] == "original" and "como veio" in info["estab_guarda"]["notas"][-1]
    # o LK já firme não gasta os dois passos do vidstab nem os outros caminhos
    PL.escolher_estab(buf, {"lk": _lk()}, 1.0, lambda b, d, ds, m: _m(9, 5) if d is None else _m(0.8, 0.9), lambda oz: 1 / 0, mais=lambda: 1 / 0)


def test_a_saida_de_antes_e_sempre_candidata():
    """Só o LK da "e8" segura o tremor deste plano: é ele que vai, com o zoom e a escala dele."""
    conta = {1.0: _m(8, 2), 2.0: _m(3, 2)}
    b, d, ds, z, info = PL.escolher_estab(_Buf(), {"lk": _lk(1.05, 1.0), "e8": _lk(1.16, 2.0)}, 1.0,
                                          lambda b, d, ds, m: _m(9, 2) if d is None else conta[float(d[0, 0])], None)
    assert z == 1.16 and float(d[0, 0]) == 2.0 and info["estab_metodo"] == "lk" and info["estab_guarda"]["ficou"] == "e8"


# ---------------------------------------------------------------- 5) na imagem: gravação, antes (e8) e depois (e9), a mesma régua
@pytest.mark.parametrize("cena,pessoa", [("parada", 1.0), ("panoramica", 0.0), ("panoramica", 1.0), ("aproxima", 0.0)])
def test_plano_estabilizado_nunca_sai_pior_do_que_a_gravacao(tmp_path, cena, pessoa):
    qs, _ = _quadros(cena, pessoa, n=84)
    src = _video(tmp_path, "fonte", qs)
    _, cru, bordas_cru = _render(tmp_path, src, "cru", estab="nao")
    _, antes, _ = _render(tmp_path, src, "antes", estab_v=PL.ESTAB_VERSAO)
    info, novo, bordas = _render(tmp_path, src, "novo", estab_v=PL.ESTAB_MEDIDA)
    print("NUMEROS", cena, pessoa, json.dumps({"gravacao": cru, "antes": antes, "depois": novo, "metodo": info["estab_metodo"], "zoom": info["zoom_x"]}))
    assert not bordas - bordas_cru
    f = {k: m.get("fundo") or m for k, m in (("cru", cru), ("novo", novo))}
    for k in ("tremor_px", "escala_px"):                    # inteiro, com o gesto dentro: nunca pior do que a gravação
        assert f["novo"][k] <= f["cru"][k] * PL.FOLGA_REL + 0.5, (k, cru, novo)
    assert PL.nota_estab(cru) > 3 * PL.nota_estab(novo) or cena == "aproxima"       # e o que treme cai a menos de um terço
    assert EB.que_vale(novo)["tremor_px"] < 0.25 * EB.que_vale(cru)["tremor_px"]
    assert EB.que_vale(novo)["tremor_px"] <= max(1.0, EB.que_vale(antes)["tremor_px"])


@pytest.mark.parametrize("cena,s0", [("aproxima", 1.0), ("panoramica", 0.9)])
@pytest.mark.parametrize("dur,metodo", [(0.4, "lk"), (0.7, "lk"), (0.7, "vidstab"), (1.0, "lk")])
def test_plano_curto_com_gesto_monta(tmp_path, cena, s0, dur, metodo):
    """p_484280532a v5, P03 e P42 (21 quadros, a lente aproximando): a montagem do filme inteiro parou em «boolean index did not match»
    porque a janela de 1 s da conta do gesto era maior que o plano."""
    qs, _ = _quadros(cena, 0.0, n=84)
    src = _video(tmp_path, "fonte", qs)
    out = tmp_path / "curto.mp4"
    PL.render_plano(_plano(t1=dur, s0=s0, estab_metodo=metodo, estab_v=PL.ESTAB_MEDIDA), str(src), 0.0, str(out), FMT, nice=0)
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(out)],
                       capture_output=True, text=True).stdout.strip().strip(",")
    assert int(n) == round(dur * FPS)


@pytest.mark.parametrize("n", [12, 14, 20, 29, 30, 31, 45])
def test_a_conta_do_gesto_vale_em_plano_de_qualquer_tamanho(n):
    passos = np.zeros((n, 3))
    passos[2:9] = (12.0, 0.0, 0.06)
    on = EB.ondulacao(passos, FPS, 1.0, 960.0)
    assert on["gesto"]["escala_px"] <= on["escala_px"] and on["medidos"] == n


def test_caminho_que_nao_fecha_nao_derruba_o_plano(tmp_path, monkeypatch):
    qs, _ = _quadros("parada", 0.0, n=40)
    src = _video(tmp_path, "fonte", qs)
    monkeypatch.setattr(PL, "planejar_lk", lambda *a, **k: (_ for _ in ()).throw(IndexError("x")))
    info = PL.render_plano(_plano(t1=1.0, estab_v=PL.ESTAB_MEDIDA), str(src), 0.0, str(tmp_path / "o.mp4"), FMT, nice=0)
    assert (tmp_path / "o.mp4").stat().st_size > 0 and info["estab_metodo"]
    assert "caminho liso não saiu (IndexError)" in info["aviso_estab"]            # e o plano diz o que faltou


def test_sem_fundo_que_se_siga_vale_o_caminho_da_imagem(tmp_path, monkeypatch):
    """e_1520 de 5 a 8 s: o rastro ficou sem medida em 45 de 89 quadros, o caminho era quase todo interpolado e a gravação de 27 px foi
    crua para o filme. Aqui o rastro não mede nada (parede lisa) e o plano tem de sair firme do mesmo jeito."""
    from motor.etapas import rastro_fundo as RF9
    qs, _ = _quadros("parada", n=84)
    src = _video(tmp_path, "fonte", qs)
    _, cru, _ = _render(tmp_path, src, "cru", estab="nao")
    certo = RF9.RastroFundo._medir
    n = [0]

    def falha(self, a, b):
        n[0] += 1
        return certo(self, a, b) if n[0] % 2 else None
    monkeypatch.setattr(RF9.RastroFundo, "_medir", falha)
    info, novo, _ = _render(tmp_path, src, "novo", estab_v=PL.ESTAB_MEDIDA)
    assert info["estab_guarda"]["rastro"] < PL.RASTRO_MIN and info["estab_metodo"] != "original"
    assert novo["tremor_px"] < 0.2 * cru["tremor_px"], (cru, novo, info["estab_guarda"])


# ---------------------------------------------------------------- 6) contrato: o filme de antes monta igual
def test_contrato_novo_so_na_direcao_nova_ou_no_plano_que_o_conserto_mandou():
    p = {"id": "P1", "estab": "sim"}
    assert PL.versao_estab({"origem": {}}, p) is None
    assert PL.versao_estab({"origem": {"estab_onda7": True}}, p) == PL.ESTAB_VERSAO
    novo = {"origem": {"estab_onda7": True, "estab_medida": True}}
    assert PL.versao_estab(novo, p) == PL.ESTAB_MEDIDA and PL.versao_estab(novo, {**p, "estab": "nao"}) is None
    assert PL.versao_estab({"origem": {"estab_onda7": True}}, {**p, "estab_v": "e9"}) == PL.ESTAB_MEDIDA
    from motor.etapas import ajuste_direto as AJ
    from motor.etapas import direcao
    h = {"origem": {}}
    AJ.herdar(h, {"origem": {"estab_onda7": True, "estab_medida": True}})
    assert h["origem"]["estab_medida"] is True
    h = {"origem": {}}
    AJ.herdar(h, {"origem": {"estab_onda7": True}})
    assert "estab_medida" not in h["origem"]
    import inspect
    assert '["estab_medida"] = True' in inspect.getsource(direcao)


# ---------------------------------------------------------------- 7) o conserto e a conferência
def _edl():
    pl = [{"id": f"P{i}", "fonte": f"C0{i}", "s0": 10.0 * i, "vel": 1.0, "t0": 2.0 * (i - 1), "t1": 2.0 * i, "estab": "sim",
           "enquadre": [[0, 1.0, 0.5, 0.5]], "cor": "neutro"} for i in (1, 2, 3)]
    return {"duracao": 6.0, "planos": pl, "voz": [], "origem": {"estab_onda7": True}}


def _item(pid, tr, es=1.0, **k):
    return {"plano": pid, "metodo": "lk", "ondulacao": {"tremor_px": tr, "escala_px": es, "medidos": 60, **k.pop("on", {})}, **k}


def test_conserto_refaz_com_a_escolha_medida_em_vez_de_fechar_o_quadro():
    e = _edl()
    val = {"limiares": {"onda_px": 2.0, "escala_px": 3.0}, "planos": [
        _item("P1", 26.65, 171.6, melhor_medida=False), _item("P2", 30.0, melhor_medida=True),
        _item("P3", 40.0, 90.0, on={"gesto": {"tremor_px": 1.2, "escala_px": 2.0}})]}
    notas, motivo = CL.reestabilizar(e, val, aviso=True)
    pl = {p["id"]: p for p in e["planos"]}
    assert pl["P1"]["estab_v"] == "e9" and "estab_zoom" not in pl["P1"]                       # estabilização nova, sem zoom fixo
    assert "estab_v" not in pl["P2"] and "estab_zoom" not in pl["P2"] and "P2" in motivo     # já é a melhor: refazer não muda
    assert "estab_v" not in pl["P3"] and "estab_zoom" not in pl["P3"]                         # gesto de quem grava: não ondula
    assert any("P1" in n for n in notas) and not any("P3" in n for n in notas)
    antes = copy.deepcopy(e)
    CL.reestabilizar(e, val, aviso=True)                                                       # de novo: nada novo a fazer
    assert e == antes




def test_caminho_liso_e_o_otimo_e_aguenta_plano_longo():
    """A conta de faixa (scipy) contra a mesma conta com a matriz inteira e o resolvedor de referência; e um take de 90 s."""
    from scipy.optimize import lsq_linear
    rng = np.random.default_rng(1)
    c = np.cumsum(rng.normal(0, 3, 70)) + 9 * np.sin(np.arange(70) * 0.7)
    H = np.array([[(1.0 if j == i + 7 else 0.0) - (1 / 15 if i <= j < i + 15 else 0.0) for j in range(70)] for i in range(56)])
    D = np.diff(np.eye(70), 2, axis=0)
    A = np.vstack([H, D])
    ref = lsq_linear(A, -A @ c, (-6, 6), method="bvls").x
    d = PL.caminho_liso(c, -6, 6, PL.suavizador(70, 15), voltas=3000)
    custo = lambda x: float((((A @ (c + x)) ** 2).sum()))                                       # noqa: E731
    assert custo(d) <= custo(ref) * 1.02 + 1e-6 and custo(d) < 0.7 * custo(d * 0)
    import time
    t = time.time()
    longo = 8 * np.sin(np.arange(2700) * 0.6)
    assert np.std((longo + PL.caminho_liso(longo, -20, 20, PL.suavizador(2700, 15)))[20:-20]) < 0.5 and time.time() - t < 5
