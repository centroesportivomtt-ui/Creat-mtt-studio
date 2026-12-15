"""Onda 2 da releitura (15/12), item 11: formato além do 9:16.

Antes: 108 de 108 EDLs em 1080x1920, o resolvedor com o tamanho fixo, «Manter 4:5» virando só aviso, o reenquadre pelo rosto
só para fonte horizontal e a zona segura do Reels fixa em px na conferência. Agora o formato é campo do pedido (9:16, 4:5, 1:1,
16:9) e o caminho todo respeita: resolvedor (tamanho, legenda e título na zona do formato), montagem (reenquadre pelo rosto
também na vertical, previsão do texto fora do rosto), conferência (proporção pedida e zona do formato), master 4K e capa.

A prova de ponta a ponta (marcada `real`) monta um EDL do resolvedor em 4:5 (1080x1350) sobre uma fonte vertical sintética
com um rosto de verdade (astronauta da NASA, domínio público) que sobe e desce, e mede o rosto 1 vez por segundo no filme
final: 100% das amostras dentro da zona segura do 4:5. Com o reenquadre desligado (o comportamento de antes), não passa.
Precisa do YuNet no disco (EDITOR_YUNET ou dados/modelos) e da imagem do rosto (scikit-image ou EDITOR_ROSTO_TESTE): sem
eles, pula (o teste não baixa nada).
"""
import copy
import glob
import json
import os
import pathlib
import subprocess
import types

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor import pedido as PED
from motor.etapas import catalogo, resolvedor
from motor.etapas.montagem import formatos as FMT
from motor.etapas.montagem import reframe as RF
from motor.etapas.montagem import texto_caixas as TC
from motor.memoria.loja import Loja


# ---------------------------------------------------------------- tabela e zona de cada formato
def test_tabela_de_formatos_e_o_9x16_igual_ao_de_sempre():
    assert FMT.dimensoes("4:5") == {"w": 1080, "h": 1350, "fps": 30}
    assert FMT.dimensoes("1:1") == {"w": 1080, "h": 1080, "fps": 30}
    assert FMT.dimensoes("16:9") == {"w": 1920, "h": 1080, "fps": 30}
    assert FMT.dimensoes(None) == FMT.dimensoes("9:16") == FMT.dimensoes("2:3") == {"w": 1080, "h": 1920, "fps": 30}
    for forma in ("4x5", "4/5", " 4 : 5 ", "1080x1350", {"w": 2160, "h": 2700}):
        assert FMT.normalizar(forma) == "4:5", forma
    assert FMT.normalizar("2:3") is None and FMT.normalizar("") is None
    # 9:16: a zona é exatamente a de sempre (a do kit e a da conferência de antes): nenhum filme vertical muda
    from motor.etapas.qa import zona_segura as ZS
    assert FMT.zona(1080, 1920) == ZS.ZONA == {k: TC.ZONA[k] for k in ("topo", "base", "direita", "esquerda")}
    assert FMT.y_no_formato(0.62, 1080, 1920) == 0.62 and FMT.y_no_formato(0.42, 1080, 1920) == 0.42
    # quadro de teste em escala (540x960) e master: a zona da razão, em px fixos (o kit posiciona em px fixos em qualquer
    # tamanho, e a conferência de sempre media assim)
    assert FMT.zona(540, 960) == ZS.ZONA and FMT.zona(432, 540) == FMT.ZONAS["4:5"] and FMT.zona(1000, 333) == ZS.ZONA


@pytest.mark.parametrize("f", ["9:16", "4:5", "1:1", "16:9"])
def test_zona_do_formato_contem_a_zona_do_kit(f):
    """O kit posiciona chip, rótulo e título pela zona dele em px (topo 285, base 440, direita 120, esquerda 60). Em todo
    formato essa faixa fica DENTRO da zona do formato: texto que o kit põe sozinho nunca vira alarme da conferência."""
    W, H = FMT.FORMATOS[f]
    z = FMT.zona(W, H)
    assert z["topo"] <= TC.ZONA["topo"] and z["base"] <= TC.ZONA["base"]
    assert z["esquerda"] <= TC.ZONA["esquerda"] and z["direita"] <= TC.ZONA["direita"]
    assert H - z["base"] - z["topo"] > 0.5 * H                    # sobra mais da metade do quadro para o texto


def test_legenda_vai_para_a_mesma_altura_relativa_da_zona_do_formato():
    y45 = FMT.y_no_formato(0.62, 1080, 1350)
    a0, a1 = FMT.faixa(1080, 1920)
    b0, b1 = FMT.faixa(1080, 1350)
    assert abs((0.62 - a0) / (a1 - a0) - (y45 - b0) / (b1 - b0)) < 0.002
    assert 0.66 < y45 < 0.70                                       # mais baixa que 0,62: longe do queixo de quem fala
    assert b0 < FMT.y_no_formato(0.30, 1080, 1350) < FMT.y_no_formato(0.42, 1080, 1350) < y45 < b1


# ---------------------------------------------------------------- o pedido
def test_formato_do_pedido_deixa_de_ser_nao_faco():
    lr = PED.ler("Insta pessoal, documentário cru: tirar logo e @. Manter 4:5")
    it = next(i for i in lr["itens"] if i["id"] == "formato")
    assert it["possivel"] is True and it["valor"] == "4:5"          # antes: possivel False e "o editor monta só em 9:16"
    assert any("1080x1350" in a for a in lr["avisos"]) and not any("ainda monta só em 9:16" in a for a in lr["avisos"])
    assert "Formato 4:5" in PED.resumo(lr)
    # formulário em 1:1 sem nada no texto: item possível; formulário fora da tabela: aviso e 9:16
    assert next(i for i in PED.ler("faz o reel", formato="1:1")["itens"] if i["id"] == "formato")["valor"] == "1:1"
    fora = PED.ler("faz o reel", formato="2:3")
    assert next(i for i in fora["itens"] if i["id"] == "formato")["possivel"] is False and any("9:16" in a for a in fora["avisos"])
    # "volta para 9:16" também é pedido de formato (sem aviso: é o de sempre)
    v = PED.ler("volta para 9:16")
    assert [i["valor"] for i in v["itens"] if i["id"] == "formato"] == ["9:16"] and not v["avisos"]


def test_formato_da_peca_o_pedido_vivo_mais_novo_manda():
    assert PED.formato_da_peca(None) == "9:16"
    assert PED.formato_da_peca({"formato": "16:9"}) == "16:9"
    dados: dict = {}
    PED.registrar(dados, "Manter 4:5", PED.ler("Manter 4:5"), de="v1", antes=None)
    assert PED.formato_da_peca({"formato": "9:16"}, PED.vivos(dados)) == "4:5"     # a reprovação vence o formulário
    PED.registrar(dados, "agora quadrado 1:1", PED.ler("agora quadrado 1:1"), de="v2", antes=None)
    antigo = dados["pedidos"][0]["itens"]
    assert next(i for i in antigo if i["id"] == "formato")["estado"] == "revogado"  # o 1:1 substitui o 4:5
    assert PED.formato_da_peca({"formato": "9:16"}, PED.vivos(dados)) == "1:1"
    # o item de formato é conferido no EDL (era "não faço", nunca conferido)
    item = {"id": "formato", "valor": "4:5"}
    assert PED.atende(item, {"formato": {"w": 1080, "h": 1350, "fps": 30}}) is True
    assert PED.atende(item, {"formato": {"w": 1080, "h": 1920, "fps": 30}}) is False


# ---------------------------------------------------------------- resolvedor
@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, **kw):
    an, cat, loja = base
    return resolvedor.resolver(direcao(), cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def test_resolvedor_monta_no_formato_do_pedido(base):
    antes = _resolver(base)
    assert antes["formato"] == {"w": 1080, "h": 1920, "fps": 30} and antes["origem"]["formato_pedido"] == "9:16"
    assert antes["legendas"]["y"] == 0.62                          # 9:16: a mesma legenda de sempre
    g9 = next(m for m in antes["motion"] if m["id"] == "gancho")["props"]["y"]
    assert g9 == 0.42

    edl = _resolver(base, pedido={"formato": "4:5", "texto": "reel"})
    assert edl["formato"] == {"w": 1080, "h": 1350, "fps": 30} and edl["origem"]["formato_pedido"] == "4:5"
    assert edl["legendas"]["y"] == FMT.y_no_formato(0.62, 1080, 1350)
    assert next(m for m in edl["motion"] if m["id"] == "gancho")["props"]["y"] == FMT.y_no_formato(0.42, 1080, 1350)
    assert validar.erros("edl", edl) == []
    assert PED.atende({"id": "formato", "valor": "4:5"}, edl) is True
    # o formato de quem chama (o pedido vivo mais novo) vence o do formulário; o resto do filme é o mesmo
    e169 = _resolver(base, pedido={"formato": "4:5"}, formato="16:9")
    assert e169["formato"] == {"w": 1920, "h": 1080, "fps": 30} and validar.erros("edl", e169) == []
    assert [p["t0"] for p in e169["planos"]] == [p["t0"] for p in antes["planos"]]
    assert [w[2] for w in e169["legendas"]["palavras"]] == [w[2] for w in antes["legendas"]["palavras"]]


# ---------------------------------------------------------------- reenquadre pelo rosto na vertical
def _amostras_y(n, f_cy, cx=0.5, w=0.18, hz=RF.HZ):
    out = []
    for i in range(n):
        t = i / hz
        cy = f_cy(t)
        out.append({"t": round(t, 4), "rostos": [[cx - w / 2, cy - w * 0.32, w, w * 0.64, 0.95]], "dist": 0.02 if i else None,
                    "mov": None})
    return out


def test_fonte_alta_segue_o_rosto_na_vertical():
    fmt = {"w": 1080, "h": 1350}
    assert RF.eixo(1080, 1920, fmt) == "y" and RF.eixo(1920, 1080, fmt) == "x"
    assert RF.eixo(1080, 1920, {"w": 1080, "h": 1920}) is None     # 9:16 sobre 9:16: nada muda
    jh = RF.altura_janela(1080, 1920, fmt, 1.0)
    assert abs(jh - 1350 / 1920) < 1e-6
    dur = 8.0
    n = int(dur * RF.HZ) + 1

    def f_cy(t):
        return 0.45 + 0.25 * np.sin(2 * np.pi * t / dur)
    traj, rel = RF.trajeto(_amostras_y(n, f_cy), janela_w=1.0, cx0=0.5, cy0=0.45, aspecto=1080 / 1920, eixo="y", janela_h=jh)
    assert rel["eixo"] == "y" and [c["segue"] for c in rel["cenas"]] == ["rosto"]
    ts = np.arange(int(dur * 30)) / 30
    cx, cy = RF.posicoes(traj, ts)
    assert np.allclose(cx, 0.5)
    rosto_na_janela = (f_cy(ts) - (cy - jh / 2)) / jh                # 0 = topo da janela, 1 = pé
    assert 0.25 < rosto_na_janela.min() and rosto_na_janela.max() < 0.65, (rosto_na_janela.min(), rosto_na_janela.max())
    assert RF.salto_max(cy, jh) <= RF.VEL_MAX / 30 + 1e-6            # sem salto
    # sem rosto: fica no centro que o resolvedor deu (preso na fonte)
    vazio = [dict(a, rostos=[]) for a in _amostras_y(n, f_cy)]
    tr2, rel2 = RF.trajeto(vazio, janela_w=1.0, cx0=0.5, cy0=0.2, aspecto=1080 / 1920, eixo="y", janela_h=jh)
    assert rel2["cenas"][0]["segue"] == "centro" and all(abs(p[2] - jh / 2) < 1e-4 for p in tr2)


def _fonte(arq, w, h, dur=1.0):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r=30:d={dur}",
                    "-pix_fmt", "yuv420p", str(arq)], check=True)


def test_plano_vertical_num_filme_4x5_liga_o_reenquadre(tmp_path, monkeypatch):
    from motor.etapas.montagem.planos import chave_plano, com_reframe
    monkeypatch.delenv("EDITOR_REFRAME", raising=False)
    vert = tmp_path / "v.mp4"
    _fonte(vert, 360, 640)
    p = {"id": "P0", "t0": 0, "t1": 1, "fonte": "f", "s0": 0, "vel": 1, "seguir": "rosto",
         "enquadre": [[0, 1, 0.5, 0.45], [1, 1.02, 0.5, 0.45]]}
    f916 = {"w": 1080, "h": 1920, "fps": 30}
    f45 = {"w": 1080, "h": 1350, "fps": 30}
    assert com_reframe(p, str(vert), f916, "/m.onnx") == (p, None)          # o vertical de sempre: nada muda
    q, est = com_reframe(p, str(vert), f45, "/m.onnx")                      # antes: (p, None), janela parada
    assert est == "seguindo" and q["reframe"] == f"{RF.ALGO_Y}:yunet"
    assert chave_plano(q, ["x"], f45) != chave_plano(p, ["x"], f45)
    assert com_reframe(p, str(vert), f45, None) == (p, "sem_detector")


def test_previsao_do_texto_acha_o_rosto_na_janela_que_anda_na_vertical():
    from motor.etapas.montagem import rostos as R
    p = {"t0": 0.0, "t1": 2.0, "seguir": "rosto", "enquadre": [[0, 1.0, 0.5, 0.45], [1, 1.0, 0.5, 0.45]]}
    x0, y0, ww, wh = R.janela_plano(p, 1.0, 540, 960, 1080, 1350, rosto_cx=0.5, rosto_cy=0.55)
    assert abs(ww - 540) < 1e-6 and abs(wh - 675) < 1e-6
    # rosto a 0,55 da fonte: a janela desce até ele e o põe a 42% da altura, como o reframe (antes a janela ficava no 0,45 do
    # enquadre e a previsão via o rosto a 64% do quadro, onde a legenda ia ser posta)
    rosto_na_janela = (0.55 * 960 - y0) / wh
    assert abs(rosto_na_janela - (0.5 - RF.ROSTO_ACIMA)) < 0.01, rosto_na_janela
    # perto do pé da fonte a janela para na borda (nunca sai da imagem)
    _, y1, _, wh1 = R.janela_plano(p, 1.0, 540, 960, 1080, 1350, rosto_cx=0.5, rosto_cy=0.9)
    assert abs(y1 + wh1 - 960) < 1e-6


# ---------------------------------------------------------------- conferência
class _Ctx:
    def __init__(self, edl, W, H, overlay_dir=None, final="/nao/existe.mp4", video=None):
        self.edl, self.W, self.H, self.FPS = edl, W, H, 30.0
        self.overlay_dir, self.final, self.cfg = overlay_dir, final, None
        self._video = video or {}
        self.salvos = []

    def stream(self, tipo):
        if tipo == "video":
            return self._video
        return {"codec_name": "aac", "sample_rate": "48000"}

    def quadro(self, t):
        return np.zeros((self.H, self.W, 3), np.uint8)

    def salvar_quadro(self, q, nome):
        self.salvos.append(nome)
        return nome


def test_conferencia_de_formato_reprova_a_proporcao_diferente_da_pedida(monkeypatch):
    from motor.etapas.qa import formato as F
    monkeypatch.setattr(F, "_faststart", lambda _arq: True)
    vid = {"width": 1080, "height": 1920, "r_frame_rate": "30/1", "codec_name": "h264", "profile": "High", "pix_fmt": "yuv420p"}
    # o EDL nasceu 1080x1920 mas o pedido era 4:5: o arquivo bate com o EDL e, antes, passava
    errado = F.checar(_Ctx({"formato": {"w": 1080, "h": 1920}, "origem": {"formato_pedido": "4:5"}}, 1080, 1920, video=vid))
    assert not errado["ok"] and "4:5" in errado["detalhe"] and "9:16" in errado["detalhe"]
    vid45 = dict(vid, height=1350)
    certo = F.checar(_Ctx({"formato": {"w": 1080, "h": 1350}, "origem": {"formato_pedido": "4:5"}}, 1080, 1350, video=vid45))
    assert certo["ok"] and certo["valor"]["razao"] == "4:5" and "1080x1350" in certo["detalhe"]
    # EDL antigo (sem formato_pedido): a régua de sempre
    assert F.checar(_Ctx({"formato": {"w": 1080, "h": 1920}}, 1080, 1920, video=vid))["ok"]


def _overlay(pasta, W, H, caixa, n=30):
    import cv2
    pasta.mkdir(parents=True, exist_ok=True)
    img = np.zeros((H, W, 4), np.uint8)
    x0, y0, x1, y1 = caixa
    img[y0:y1, x0:x1] = (255, 255, 255, 255)
    for k in range(0, n, 3):
        cv2.imwrite(str(pasta / f"quadro_{k:05d}.png"), img)
    return str(pasta)


def test_zona_segura_mede_na_zona_do_formato(tmp_path, monkeypatch):
    from motor.etapas.qa import zona_segura as ZS
    monkeypatch.setenv("EDITOR_YUNET", str(tmp_path / "sem_modelo.onnx"))       # a medida do rosto fica de fora aqui
    edl = {"duracao": 1.0, "motion": [{"modelo": "legenda", "de": 0, "ate": 1}], "legendas": {"palavras": [[0, 1, "a", 0]]}}
    # legenda baixa no 4:5 (y 1100..1180): dentro da zona do 4:5 (o pé vai até 1190). Com a zona do Reels fixa em px o limite
    # era 1350 - 440 = 910 e o 4:5 reprovava por 270 px de alarme falso
    ok = ZS.checar(_Ctx(edl, 1080, 1350, _overlay(tmp_path / "a", 1080, 1350, (100, 1100, 900, 1180))))
    assert ok["ok"], ok["detalhe"]
    assert ok["valor"]["zona"] == FMT.ZONAS["4:5"]
    # texto embaixo dos botões do Reels (x 1000..1060) continua reprovando no 4:5
    ruim = ZS.checar(_Ctx(edl, 1080, 1350, _overlay(tmp_path / "b", 1080, 1350, (700, 600, 1060, 680))))
    assert not ruim["ok"] and ruim["valor"]["pior_px"] > 0
    # 9:16: a mesma régua de antes (texto em y 1500 reprova)
    v = ZS.checar(_Ctx(edl, 1080, 1920, _overlay(tmp_path / "c", 1080, 1920, (100, 1500, 900, 1560))))
    assert not v["ok"]


def test_master_4k_e_capa_seguem_o_formato():
    from motor.etapas.montagem import master as MS
    assert MS.formato_master({"w": 1080, "h": 1350, "fps": 30}, 2) == {"w": 2160, "h": 2700, "fps": 30.0}
    assert FMT.razao(2160, 2700) == "4:5"                            # a conferência do master enxerga a mesma proporção


# ---------------------------------------------------------------- prova de ponta a ponta: EDL do resolvedor em 4:5
def _yunet() -> str | None:
    cands = [os.environ.get("EDITOR_YUNET", ""), *glob.glob("/tmp/claude-0/*/modelos/face_detection_yunet_2023mar.onnx"),
             *glob.glob("/tmp/claude-0/*/*/scratchpad/dados/modelos/face_detection_yunet_2023mar.onnx"),
             *glob.glob("/tmp/claude-0/*/*/*/scratchpad/*/dados/modelos/face_detection_yunet_2023mar.onnx")]
    return next((c for c in cands if c and os.path.isfile(c)), None)


def _imagem_rosto():
    import cv2
    try:
        from skimage import data
        return cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
    except Exception:  # noqa: BLE001 - sem scikit-image: a mesma imagem salva no disco
        for c in [os.environ.get("EDITOR_ROSTO_TESTE", ""), *glob.glob("/tmp/claude-0/*/*/scratchpad/rosto/astronaut.png")]:
            if c and os.path.isfile(c):
                return cv2.imread(c)
    return None


def _fonte_vertical_com_rosto(arq, img, w=720, h=1280, dur=30.0):
    """Fonte do celular (9:16) com um rosto real que sobe e desce (centro de 0,16 a 0,80 da altura, ciclo de 8 s) e anda um
    pouco de lado, sobre um fundo com textura (o histograma da cena não muda: nenhum corte)."""
    import cv2
    rosto = cv2.resize(img[20:300, 120:360], (220, int(220 * 280 / 240)))
    fh, fw = rosto.shape[:2]
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                          "-r", "30", "-i", "-", "-f", "lavfi", "-i", f"sine=f=220:d={dur}:sample_rate=48000", "-shortest",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(arq)],
                         stdin=subprocess.PIPE)
    yy, xx = np.mgrid[0:h, 0:w]
    fundo = np.empty((h, w, 3), np.uint8)
    fundo[..., 0] = (110 + 50 * np.sin(xx / 45.0)).astype(np.uint8)
    fundo[..., 1] = (90 + 40 * np.cos(yy / 60.0)).astype(np.uint8)
    fundo[..., 2] = 70
    for k in range(int(dur * 30)):
        t = k / 30
        cy = int(h * (0.48 + 0.32 * np.sin(2 * np.pi * t / 8.0)))
        cx = int(w * (0.5 + 0.08 * np.sin(2 * np.pi * t / 11.0)))
        b = fundo.copy()
        b[cy - fh // 2:cy - fh // 2 + fh, cx - fw // 2:cx - fw // 2 + fw] = rosto
        p.stdin.write(b.tobytes())
    p.stdin.close()
    assert p.wait() == 0


@pytest.mark.real
def test_edl_real_em_4x5_rosto_na_zona_segura(tmp_path, monkeypatch, dados):
    modelo = _yunet()
    img = _imagem_rosto()
    if not modelo or img is None:
        pytest.skip("YuNet ou a imagem do rosto não estão nesta máquina (o teste não baixa nada)")
    from motor.etapas import montagem
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.montagem.comum import Fontes
    from motor.etapas.qa import formato as F
    from motor.etapas.qa import zona_segura as ZS
    from test_audio_ponta_a_ponta import _trilha

    src = tmp_path / "a001.mp4"
    _fonte_vertical_com_rosto(src, img)
    an = analise(dur=30.0)
    an["arquivo"]["chave"] = str(src)
    an["midia"].update(w=720, h=1280)
    an["sinais"]["tremor"]["media_px"] = 0.5
    an["sinais"]["rostos"] = []                                   # sem quadro-chave de rosto: o centro de sempre (0,5; 0,45)
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    # o pedido do dono na v8 de "marcos 71": «Manter 4:5»
    dados_proj: dict = {}
    PED.registrar(dados_proj, "Manter 4:5", PED.ler("Manter 4:5"), de="v8", antes=None)
    fmt = PED.formato_da_peca({"formato": "9:16"}, PED.vivos(dados_proj))
    edl = resolvedor.resolver(direcao(), cat, [an], loja.modelo("evento-reel"), [_trilha(tmp_path / "trilha.wav")],
                              vocabulario=loja.vocabulario(), formato=fmt)
    assert edl["formato"] == {"w": 1080, "h": 1350, "fps": 30} and validar.erros("edl", edl) == []
    assert any(p.get("seguir") == "rosto" for p in edl["planos"])
    monkeypatch.setattr(OV, "renderizar", lambda *a, **k: {"dir": None, "stats": {}})   # o kit (navegador) fica de fora
    monkeypatch.setenv("EDITOR_CACHE_PARTES", "0")
    monkeypatch.setenv("EDITOR_YUNET", modelo)

    def montar(nome):
        cfg = types.SimpleNamespace(dados=str(tmp_path / "dados"), nice=0, render_workers=2, threads=2, som=str(tmp_path / "sem_kit"))
        rel = montagem.montar(copy.deepcopy(edl), tmp_path / nome / "trab", Fontes(edl), cfg, cache_planos=tmp_path / nome / "cache")
        return pathlib.Path(rel["final"]), rel

    final, rel = montar("com_reframe")
    v = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                   "-of", "json", str(final)], capture_output=True, text=True, check=True).stdout)["streams"][0]
    assert (v["width"], v["height"]) == (1080, 1350)
    # todo plano da fonte vertical seguiu o rosto na vertical (relatório do reframe de cada plano)
    rfs = {k: x.get("reframe") for k, x in rel["planos"].items() if isinstance(x.get("reframe"), dict)}
    assert rfs and all(r["algo"] == RF.ALGO_Y and "erro" not in r for r in rfs.values()), rfs
    assert all(c["segue"] == "rosto" for r in rfs.values() for c in r["cenas"]), rfs
    # a conferência de formato passa (tamanho do EDL e proporção pedida)
    ctx = types.SimpleNamespace(edl=edl, W=1080, H=1350, FPS=30.0, final=final,
                                stream=lambda tipo: _stream(final, tipo))
    r = F.checar(ctx)
    assert r["ok"], r["detalhe"]
    # o rosto, 1 quadro por segundo do filme final (fora do fecho, que desfoca a cena de propósito): visto e dentro da zona
    # segura do 4:5 em 100% das amostras
    pular = ZS.janelas_tela_cheia(edl)
    assert pular and pular[-1][1] == pytest.approx(edl["duracao"])
    med = ZS.rostos_fora_da_zona(final, 1080, 1350, 30.0, edl["duracao"], modelo, pular=pular)
    print(f"\n4:5 com reenquadre: {med}")
    assert med["amostras"] >= 8 and med["com_rosto"] == med["amostras"], med
    assert med["fora"] == 0, med

    # o comportamento de antes (janela parada no centro do resolvedor): o rosto sai da zona
    monkeypatch.setenv("EDITOR_REFRAME", "0")
    final0, _ = montar("sem_reframe")
    med0 = ZS.rostos_fora_da_zona(final0, 1080, 1350, 30.0, edl["duracao"], modelo, pular=pular)
    print(f"4:5 com a janela parada (antes): {med0}")
    assert med0["fora"] >= 2, med0


def _stream(final, tipo):
    r = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,profile,width,height,r_frame_rate,pix_fmt,sample_rate",
                                   "-of", "json", str(final)], capture_output=True, text=True, check=True).stdout)
    return next((s for s in r["streams"] if s.get("codec_type") == tipo), None)
