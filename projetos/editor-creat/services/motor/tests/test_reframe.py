"""Bloco 6 (03/12): reframe 9:16 seguindo o rosto, para fonte horizontal.

Detector falso (funções puras): rosto que anda, rosto parado com ruído de detecção, rosto que some, troca de cena, dois rostos,
sem rosto (assunto e centro). Depois o render de verdade: vídeo 1280x720 com um rosto real andando e um corte de cena, YuNet em
CPU (pula sem o modelo nesta máquina), medido nos quadros do plano renderizado contra o enquadre fixo de antes.
"""
import glob
import json
import os
import pathlib
import subprocess

import numpy as np
import pytest

from motor.etapas.montagem import reframe as RF

FPS = 30
JW = 0.316                         # janela 9:16 numa fonte 16:9 no zoom 1


def _am(n, f_rosto=None, f_dist=None, f_mov=None, hz=RF.HZ):
    out = []
    for i in range(n):
        t = i / hz
        r = f_rosto(i, t) if f_rosto else None
        out.append({"t": round(t, 4), "rostos": ([r] if r and not isinstance(r[0], list) else (r or [])),
                    "dist": (f_dist(i, t) if f_dist else 0.02) if i else None, "mov": f_mov(i, t) if f_mov else None})
    return out


def _rosto(cx, cy=0.4, w=0.08, conf=0.95):
    return [cx - w / 2, cy - w * 0.9, w, w * 1.8 * 16 / 9 / 1.8, conf]


def _quadros(traj, dur):
    ts = np.arange(int(dur * FPS)) / FPS
    return ts, RF.posicoes(traj, ts)[0]


# ---------------------------------------------------------------- caminho com detector falso
def test_rosto_andando_e_seguido_sem_salto():
    dur = 5.0
    n = int(dur * RF.HZ) + 1
    am = _am(n, lambda i, t: _rosto(0.2 + 0.6 * t / dur))        # atravessa 60% da fonte em 5 s
    traj, rel = RF.trajeto(am, janela_w=JW, cx0=0.5)
    assert rel["cenas"] == [{"de": 0.0, "ate": round(am[-1]["t"], 3), "segue": "rosto"}] and rel["cortes"] == 0
    ts, cx = _quadros(traj, dur)
    # sem salto: o passo entre quadros nunca passa do teto (meia janela por segundo)
    assert RF.salto_max(cx, JW) <= RF.VEL_MAX / FPS + 1e-6
    # e segue: o rosto nunca sai da janela (fica dentro de 40% da largura da janela a partir do centro)
    face = 0.2 + 0.6 * ts / dur
    assert np.max(np.abs(face - cx)) < 0.40 * JW, np.max(np.abs(face - cx)) / JW
    assert cx[-1] - cx[0] > 0.4                                  # andou junto
    # sem tremer: aceleração pequena (nada de anda-e-para quadro a quadro)
    assert np.max(np.abs(np.diff(cx, 2))) / JW < 0.004


@pytest.mark.parametrize("vel", [0.25, 0.40, 0.60])
def test_rosto_andando_rapido_nao_sai_do_quadro(vel):
    """Revisão 2 (03/12): pessoa atravessando 0,7 da fonte de lado, a 0,25/0,40/0,60 da largura por segundo (cruza o quadro
    em 4 s, 2,5 s e 1,7 s). Antes do `prende`, o teto de velocidade deixava a janela a 0,69 e 1,05 janela do rosto (fora)."""
    dur, t0 = 6.0, 1.0
    t1 = t0 + 0.7 / vel
    n = int(dur * RF.HZ) + 1

    def fx(t):
        return 0.15 + vel * min(max(t - t0, 0.0), t1 - t0)

    traj, rel = RF.trajeto(_am(n, lambda i, t: _rosto(fx(t))), janela_w=JW, cx0=0.5)
    assert [c["segue"] for c in rel["cenas"]] == ["rosto"] and rel["cortes"] == 0
    ts, cx = _quadros(traj, dur)
    off = np.abs(np.array([fx(t) for t in ts]) - cx) / JW
    # o centro do rosto fica sempre dentro da janela, com folga (o limite do quadro é 0,5)
    assert off.max() < 0.45, off.max()
    # parado no começo e no fim: centrado nele (antes, a câmera ficava 0,2 janela adiantada mais de 1 s antes de ele andar)
    assert off[ts < t0 - 0.5].max() < 0.12 and off[ts > t1 + 1.0].max() < 0.12
    # sem salto: rosto rápido pede câmera rápida, mas nunca mais rápida que o próprio rosto (nem que o teto, se ele for maior)
    assert RF.salto_max(cx, JW) <= max(RF.VEL_MAX, 1.1 * vel / JW) / FPS, RF.salto_max(cx, JW)
    # e sem tremer
    assert np.max(np.abs(np.diff(cx, 2))) / JW < 0.012


def test_rosto_parado_com_ruido_nao_mexe_a_camera():
    rng = np.random.default_rng(3)
    am = _am(40, lambda i, t: _rosto(0.62 + rng.normal(0, 0.006)))
    traj, rel = RF.trajeto(am, janela_w=JW, cx0=0.5)
    _, cx = _quadros(traj, 4.8)
    assert np.ptp(cx) < 1e-9                                     # zona morta: o ruído do detector não treme a imagem
    assert abs(cx[0] - 0.62) < 0.02                              # centrado no rosto, não no centro do resolvedor


def test_rosto_que_some_segura_a_posicao_e_volta():
    def r(i, t):
        if 1.5 <= t < 2.3:                                       # some por 0,8 s (vira de costas)
            return None
        return _rosto(0.3 if t < 2 else 0.33)                       # volta quase no mesmo lugar (dentro da zona morta)
    am = _am(32, r)
    traj, rel = RF.trajeto(am, janela_w=JW)
    _, cx = _quadros(traj, 3.9)
    assert rel["cenas"][0]["segue"] == "rosto"
    assert RF.salto_max(cx, JW) <= RF.VEL_MAX / FPS + 1e-6
    assert np.ptp(cx) < 1e-9                                     # buraco não vira passeio nem salto


def test_troca_de_cena_muda_seco_so_no_corte():
    corte = 20                                                   # amostra 20 (2,5 s) já é a cena nova
    am = _am(40, lambda i, t: _rosto(0.25 if i < corte else 0.75), lambda i, t: 0.8 if i == corte else 0.03)
    traj, rel = RF.trajeto(am, janela_w=JW)
    assert rel["cortes"] == 1 and [c["segue"] for c in rel["cenas"]] == ["rosto", "rosto"]
    cs = RF.cortes_do_trajeto(traj)
    assert len(cs) == 1 and cs[0]["ta"] < cs[0]["s"] < cs[0]["tb"]
    ts, cx = _quadros(traj, 4.9)
    saltos = np.abs(np.diff(cx)) / JW
    grandes = np.nonzero(saltos > RF.VEL_MAX / FPS + 1e-6)[0]
    assert len(grandes) == 1                                     # um só salto, o do corte
    k = grandes[0] + 1
    assert cs[0]["s"] - 1 / FPS <= ts[k] <= cs[0]["s"] + 1 / FPS
    assert abs(cx[k - 1] - 0.25) < 0.02 and abs(cx[k] - 0.75) < 0.02
    # cada cena começa centrada no seu rosto (não herda a posição da outra)
    assert abs(cx[0] - 0.25) < 0.02 and abs(cx[-1] - 0.75) < 0.02


def test_troca_que_a_analise_viu_baixa_o_limiar():
    am = _am(30, lambda i, t: _rosto(0.3 if i < 15 else 0.7), lambda i, t: 0.25 if i == 15 else 0.03)
    assert RF.trajeto(am, janela_w=JW)[1]["cortes"] == 0         # 0,25 sozinho não é corte
    dica = [{"s": am[16]["t"], "de": am[13]["t"]}]               # a cor por cena (bloco 4) viu a troca ali
    assert RF.trajeto(am, janela_w=JW, dicas=dica)[1]["cortes"] == 1


def test_dois_rostos_vale_o_maior_e_continuo():
    am = _am(24, lambda i, t: [_rosto(0.25, w=0.12), *([_rosto(0.8, w=0.05)] if i % 3 == 0 else [])])
    traj, _ = RF.trajeto(am, janela_w=JW, cx0=0.5)
    _, cx = _quadros(traj, 2.9)
    assert abs(np.median(cx) - 0.25) < 0.03


def test_sem_rosto_segue_o_assunto_e_sem_nada_fica_no_centro_de_antes():
    am = _am(32, f_mov=lambda i, t: 0.3 + 0.4 * t / 4)
    traj, rel = RF.trajeto(am, janela_w=JW, cx0=0.5)
    assert rel["cenas"][0]["segue"] == "assunto"
    _, cx = _quadros(traj, 3.9)
    assert RF.salto_max(cx, JW) <= RF.VEL_MAX / FPS + 1e-6 and cx[-1] > cx[0] + 0.1
    traj, rel = RF.trajeto(_am(32), janela_w=JW, cx0=0.41, cy0=0.45)
    assert rel["cenas"][0]["segue"] == "centro"
    _, cx = _quadros(traj, 3.9)
    assert np.allclose(cx, 0.41)                                 # o centro que o resolvedor deu, como antes


def test_assunto_desconta_a_camera_na_mao():
    import cv2
    rng = np.random.default_rng(1)
    fundo = cv2.GaussianBlur(rng.integers(0, 255, (120, 240), dtype=np.uint8), (0, 0), 2.0) * 3
    fundo = np.clip(fundo, 0, 255).astype(np.uint8)

    def quadro(shift, x_obj=None):
        q = np.roll(fundo, shift, axis=1).copy()
        if x_obj is not None:
            q[50:80, x_obj:x_obj + 16] = 250
        return q
    # só a câmera andou (fundo inteiro desloca 3 px): nada se mexe de verdade
    assert RF.movimento(cv2, quadro(0), quadro(3)) is None
    # a câmera andou E um objeto andou: o centro é o do objeto, não o do fundo
    x = RF.movimento(cv2, quadro(0, 170), quadro(3, 182))
    assert x is not None and abs(x - 182 / 240) < 0.08, x


def test_borda_da_fonte_prende_a_janela():
    am = _am(16, lambda i, t: _rosto(0.02))
    traj, _ = RF.trajeto(am, janela_w=JW)
    assert min(p[1] for p in traj) >= JW / 2 - 1e-9


def test_refinar_acha_o_quadro_exato_do_corte():
    am = _am(40, lambda i, t: _rosto(0.25 if i < 20 else 0.75), lambda i, t: 0.8 if i == 20 else 0.03)
    traj, _ = RF.trajeto(am, janela_w=JW)
    ts = np.arange(150) / FPS
    cx, cy = RF.posicoes(traj, ts)
    c = RF.cortes_do_trajeto(traj)[0]
    alvo = int(np.nonzero(ts > c["ta"])[0][1])                   # o corte real: 2o quadro depois da amostra anterior
    rel = RF.refinar(cx, cy, ts, traj, lambda k: 0.9 if k == alvo else 0.02)
    assert rel == [{"s": c["s"], "quadro": alvo, "dist": 0.9}]
    assert abs(cx[alvo - 1] - 0.25) < 0.02 and abs(cx[alvo] - 0.75) < 0.02



def test_refinar_com_dica_da_analise_acha_corte_fraco():
    """Revisão 2: corte que só a dica da análise viu (distância 0,25: abaixo de 0,28, acima de 0,21) também acha o quadro."""
    am = _am(40, lambda i, t: _rosto(0.25 if i < 20 else 0.75), lambda i, t: 0.25 if i == 20 else 0.03)
    dicas = [{"s": round(am[20]["t"] - 0.06, 3)}]
    traj, rel_t = RF.trajeto(am, janela_w=JW, dicas=dicas)
    assert rel_t["cortes"] == 1
    ts = np.arange(150) / FPS
    c = RF.cortes_do_trajeto(traj)[0]
    alvo = int(np.nonzero(ts > c["ta"])[0][1])

    def dist(k):
        return 0.25 if k == alvo else 0.02
    cx, cy = RF.posicoes(traj, ts)
    assert RF.refinar(cx.copy(), cy.copy(), ts, traj, dist)[0]["quadro"] is None      # sem a dica: não acha
    rel = RF.refinar(cx, cy, ts, traj, dist, dicas=dicas)
    assert rel == [{"s": c["s"], "quadro": alvo, "dist": 0.25}]
    assert abs(cx[alvo - 1] - 0.25) < 0.02 and abs(cx[alvo] - 0.75) < 0.02

# ---------------------------------------------------------------- quando liga, chave do cache e relatório
def _fonte(arq, w, h, dur=1.0):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r=30:d={dur}",
                    "-pix_fmt", "yuv420p", str(arq)], check=True)


def test_so_fonte_horizontal_e_vertical_fica_com_a_mesma_chave(tmp_path, monkeypatch):
    from motor.etapas.montagem.planos import chave_plano, com_reframe
    monkeypatch.delenv("EDITOR_REFRAME", raising=False)
    fmt = {"w": 1080, "h": 1920, "fps": 30}
    vert, hor = tmp_path / "v.mp4", tmp_path / "h.mp4"
    _fonte(vert, 360, 640)
    _fonte(hor, 640, 360)
    base = {"id": "P0", "t0": 0, "t1": 1, "fonte": "f", "s0": 0, "vel": 1, "enquadre": [[0, 1, 0.5, 0.45], [1, 1.02, 0.5, 0.45]]}
    p = {**base, "seguir": "rosto"}
    # fonte vertical: nada muda, nem a chave do cache (os planos que já estão no cache continuam valendo)
    assert com_reframe(p, str(vert), fmt, "/m.onnx") == (p, None)
    assert chave_plano(p, ["x"], fmt) == chave_plano(base, ["x"], fmt)
    # horizontal sem modelo: enquadre fixo de antes, dito
    assert com_reframe(p, str(hor), fmt, None) == (p, "sem_detector")
    # horizontal com modelo: algoritmo + detector entram na chave; o caminho do modelo não
    q, est = com_reframe(p, str(hor), fmt, "/m.onnx")
    assert est == "seguindo" and q["reframe"] == f"{RF.ALGO}:yunet" and q["_rostos"] == "/m.onnx"
    assert chave_plano(q, ["x"], fmt) != chave_plano(p, ["x"], fmt)
    assert chave_plano(q, ["x"], fmt) == chave_plano({**q, "_rostos": "/outro.onnx"}, ["x"], fmt)
    # plano sem seguir (EDL antigo, fundo da cena) e plano com trajeto pronto no EDL: não recalcula
    assert com_reframe(base, str(hor), fmt, "/m.onnx") == (base, None)
    pt = {**p, "trajeto": [[0, 0.5, 0.45]]}
    assert com_reframe(pt, str(hor), fmt, "/m.onnx") == (pt, None)
    monkeypatch.setenv("EDITOR_REFRAME", "0")
    assert com_reframe(p, str(hor), fmt, "/m.onnx") == (p, "desligado")


def test_relatorio_e_reaproveitamento(monkeypatch, tmp_path):
    from motor.etapas import montagem as M
    res = {"P0": {"reframe": "seguindo", "info": {"reframe": {"cenas": []}}}, "P1": {"reframe": "sem_detector"},
           "P2": {"reframe": "seguindo", "info": {"reframe": {"erro": "RuntimeError: x"}}}, "P3": {}}
    r = M.resumo_reframe(res)
    assert (r["horizontais"], r["seguindo"], r["sem_detector"], r["falhas"]) == (3, 1, 1, 1)
    assert any("YuNet indisponível" in a for a in r["avisos"]) and any("P2" in a for a in r["avisos"])
    # filme com plano horizontal de enquadre fixo por falta do modelo: refeito quando o modelo chega; sem modelo, reaproveita
    edl = {"planos": []}
    ant = {"edl_hash": M.hash_obj(edl), "versao": M.VERSAO, "kit": M.OV._versao_kit(), "reframe": {"sem_detector": 1}}
    monkeypatch.setattr(M, "_dfn3_no_disco", lambda cfg: False)
    monkeypatch.setenv("EDITOR_YUNET", str(tmp_path / "nao_existe.onnx"))
    assert M.pode_reaproveitar(ant, edl, None)
    (tmp_path / "y.onnx").write_bytes(b"x")
    monkeypatch.setenv("EDITOR_YUNET", str(tmp_path / "y.onnx"))
    assert not M.pode_reaproveitar(ant, edl, None)
    assert M.pode_reaproveitar({**ant, "reframe": {"sem_detector": 0}}, edl, None)


def test_schema_aceita_seguir_e_trajeto():
    import validar
    edl = json.loads((pathlib.Path(validar.__file__).resolve().parents[1] / "exemplos" / "edl.json").read_text())
    edl["planos"][0].update(seguir="rosto", trajeto=[[0.0, 0.4, 0.45], [1.0, 0.4, 0.45], [1.0, 0.6, 0.45]])
    assert not validar.erros("edl", edl)
    edl["planos"][0]["trajeto"] = [[0.0, 0.4]]
    assert validar.erros("edl", edl)


def test_resolvedor_marca_o_enquadre_automatico():
    from motor.etapas import resolvedor as R
    src = pathlib.Path(R.__file__).read_text(encoding="utf-8")
    assert '"seguir": "rosto"' in src.split("def _plano(")[1].split("def _planos(")[0]


# ---------------------------------------------------------------- render de verdade (YuNet em CPU)
def _yunet() -> str | None:
    for c in [os.environ.get("EDITOR_YUNET", ""), *glob.glob("/tmp/claude-0/*/modelos/face_detection_yunet_2023mar.onnx"),
              *glob.glob("/tmp/claude-0/*/*/*/scratchpad/*/dados/modelos/face_detection_yunet_2023mar.onnx"),
              str(pathlib.Path(__file__).resolve().parents[3] / "dados" / "modelos" / "face_detection_yunet_2023mar.onnx")]:
        if c and os.path.isfile(c):
            return c
    return None


def _video_andando(arq, w=1280, h=720, dur=4.0, corte=2.5):
    """Rosto real (astronauta do scikit-image) andando da esquerda para a direita sobre um fundo; em `corte` s a cena troca
    (outro fundo, o rosto do outro lado)."""
    import cv2
    from skimage import data
    f = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)[20:300, 120:360]
    face = cv2.resize(f, (150, int(150 * f.shape[0] / f.shape[1])))
    fh, fw = face.shape[:2]
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                          str(arq)], stdin=subprocess.PIPE)
    yy, xx = np.mgrid[0:h, 0:w]
    for k in range(int(dur * FPS)):
        t = k / FPS
        b = np.empty((h, w, 3), np.uint8)
        if t < corte:
            b[..., 0] = (120 + 60 * np.sin(xx / 50.0)).astype(np.uint8)
            b[..., 1], b[..., 2] = 100, 70
            cx = int(w * (0.22 + 0.45 * t / corte))
        else:
            b[..., 0], b[..., 1] = 40, (60 + 50 * np.sin(yy / 40.0)).astype(np.uint8)
            b[..., 2] = 170
            cx = int(w * 0.80)
        y0, x0 = h // 2 - fh // 2, cx - fw // 2
        b[y0:y0 + fh, x0:x0 + fw] = face
        p.stdin.write(b.tobytes())
    p.stdin.close()
    assert p.wait() == 0


def _rostos_na_saida(arq, modelo, w, h):
    import cv2
    from motor.provedores.visao_local import DetectorRostos
    det = DetectorRostos(None, modelo=modelo)
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True, check=True).stdout
    q = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    out = []
    for fr in q:
        rs = det.detectar(cv2.resize(fr, (w * 2, h * 2)))
        out.append(max(rs, key=lambda r: r[2] * r[3])[0] + max(rs, key=lambda r: r[2] * r[3])[2] / 2 if rs else None)
    return out


@pytest.mark.real
def test_render_segue_o_rosto_de_verdade(tmp_path):
    modelo = _yunet()
    if not modelo:
        pytest.skip("YuNet não está nesta máquina (o teste não baixa modelo)")
    pytest.importorskip("skimage")
    from motor.etapas.montagem.planos import com_reframe, render_plano
    src = tmp_path / "horizontal.mp4"
    _video_andando(src)
    fmt = {"w": 270, "h": 480, "fps": FPS}
    base = {"id": "P0", "t0": 0.0, "t1": 3.9, "fonte": "f", "s0": 0.0, "vel": 1.0, "estab": "nao", "cor": "neutro",
            "enquadre": [[0, 1.0, 0.5, 0.45], [1, 1.02, 0.5, 0.45]]}
    p, est = com_reframe({**base, "seguir": "rosto"}, str(src), fmt, modelo)
    assert est == "seguindo"
    info = render_plano(p, str(src), 0.0, str(tmp_path / "seguindo.mkv"), fmt, nice=0)
    rf = info["reframe"]
    assert "erro" not in rf, rf
    assert rf["cortes"] == 1 and [c["segue"] for c in rf["cenas"]] == ["rosto", "rosto"]
    corte_q = rf["cortes_quadro"][0]["quadro"]
    assert corte_q is not None and abs(corte_q - int(2.5 * FPS)) <= 1        # o corte da janela no quadro do corte da fonte
    fixo = render_plano(base, str(src), 0.0, str(tmp_path / "fixo.mkv"), fmt, nice=0)
    assert "reframe" not in fixo
    seg = _rostos_na_saida(tmp_path / "seguindo.mkv", modelo, fmt["w"], fmt["h"])
    ant = _rostos_na_saida(tmp_path / "fixo.mkv", modelo, fmt["w"], fmt["h"])
    n = len(seg)
    vistos_seg = sum(x is not None for x in seg) / n
    vistos_ant = sum(x is not None for x in ant) / n
    dentro = [abs(x - 0.5) < 0.30 for x in seg if x is not None]
    print(f"\nreframe real: rosto visível {vistos_seg:.0%} dos quadros (enquadre fixo: {vistos_ant:.0%}); "
          f"dentro do miolo {np.mean(dentro):.0%}; salto máx {rf['salto_max']} janelas/quadro; passeio {rf['passeio']} janelas; "
          f"{rf['ms']} ms de detecção")
    assert vistos_seg >= 0.9 and vistos_seg > vistos_ant + 0.3              # o fixo perde o rosto; o reframe não
    assert np.mean(dentro) >= 0.9
    assert rf["salto_max"] > RF.VEL_MAX / FPS                              # houve o corte seco...
    xs = np.array([x if x is not None else np.nan for x in seg])
    dx = np.abs(np.diff(xs))
    dx[corte_q - 1] = 0                                                    # ...e fora dele o rosto não pula na tela
    assert np.nanmax(dx) < 0.08, np.nanmax(dx)
    # o mesmo plano de novo usa o cache das amostras (a fonte 4K não é decodificada outra vez)
    assert list((tmp_path / "reframe").glob("*.json"))


@pytest.mark.real
def test_renderizar_sem_modelo_fica_como_antes(tmp_path):
    from motor.etapas.montagem import planos as PL
    from motor.etapas.montagem.comum import Fontes
    src = tmp_path / "h.mp4"
    _fonte(src, 640, 360, 1.0)
    edl = {"formato": {"w": 180, "h": 320, "fps": 30}, "fontes": {"f": {"chave": str(src)}},
           "planos": [{"id": "P0", "t0": 0.0, "t1": 0.8, "fonte": "f", "s0": 0.0, "vel": 1.0, "estab": "nao", "cor": "neutro",
                       "seguir": "rosto", "enquadre": [[0, 1.0, 0.5, 0.45], [1, 1.02, 0.5, 0.45]]}]}
    res = PL.renderizar(edl, Fontes(edl), tmp_path / "cache", workers=1, nice=0, rostos=None)
    assert res["P0"]["reframe"] == "sem_detector" and "reframe" not in res["P0"]["info"]
    # com um "modelo" que não carrega, o plano sai igual (enquadre fixo) e o erro vai ao relatório, sem derrubar nada
    ruim = tmp_path / "ruim.onnx"
    ruim.write_bytes(b"nao e onnx")
    res = PL.renderizar(edl, Fontes(edl), tmp_path / "cache2", workers=1, nice=0, rostos=str(ruim))
    assert res["P0"]["reframe"] == "seguindo" and "erro" in res["P0"]["info"]["reframe"]
    assert pathlib.Path(res["P0"]["arquivo"]).stat().st_size > 0
    # o clipe de enquadre fixo serve a esta montagem, mas não vira cache: a próxima tenta seguir o rosto de novo
    assert PL.pendentes(edl, Fontes(edl), tmp_path / "cache2", rostos=str(ruim)) == 1
    assert PL.pendentes(edl, Fontes(edl), tmp_path / "cache", rostos=None) == 0
