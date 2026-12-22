"""22/12 (açougue p_484280532a, v8 e v9): (1) a tarja de nome saía por uma cortina que deixava «PER KAL» no ar; (2) «abrimos uma janela
com o Prego erguendo a peça» saía do filme porque a cozinha não tem tela nenhuma: agora o vídeo abre num cartão, num canto livre."""
import copy
import re

import numpy as np
import pytest
from motor.etapas.montagem import efeitos as EFE
from motor.etapas.montagem import janela_visao as JV
from motor.etapas.qa import pedido_atendido as PA
from test_onda9_antes_render import KIT, _render

W, H = 1080, 1920


# ---------------------------------------------------------------- 1) a saída nunca recorta palavra
def test_nenhum_modelo_do_kit_sai_por_cortina_de_lado():
    ruins = []
    for f in sorted((KIT / "kit" / "modelos").glob("*.js")):
        for n, lin in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            m = re.search(r'tl\.to\(.*clipPath: "inset\(([^)]*?)(?: round[^)]*)?\)"', lin)
            v = m[1].split() if m else []
            if len(v) == 4 and "100%" in (v[1], v[3]):
                ruins.append(f"{f.name}:{n}")
    assert ruins == []


@pytest.mark.parametrize("modelo, props", [
    ("chip", {"nome": "Pedro", "cargo": "Açougue Smart Super Kal", "aba": False}),
    ("stats", {"titulo": "AÇOUGUE SUPER KAL", "itens": [{"rot": "CORTES", "n": 12}], "rodape": "SMART SUPER KAL"}),
    ("checklist", {"titulo": "TEMPERO", "sub": "SMART SUPER KAL", "itens": [{"rot": "SAL GROSSO", "t": 0.8}, {"rot": "CHIMICHURRI", "t": 1.0}]}),
])
def test_a_tarja_sai_inteira(tmp_path, modelo, props):
    from PIL import Image
    comp = {"nome": modelo, "formato": {"w": W, "h": H, "fps": 30}, "duracao": 3.2, "cor": "#0B0B0C",
            "camadas": [{"id": "c", "modelo": modelo, "de": 0.3, "ate": 2.7, "props": props}]}

    def caixa(f):
        a = np.asarray(Image.open(f).convert("RGBA"))[:, :, 3]
        cols = np.where((a > 40).any(0))[0]
        return int(cols.max() - cols.min() + 1) if len(cols) else 0
    q = [caixa(f) for f in sorted(_render(tmp_path, comp, "--alfa", "png", "--de", "2.2", "--ate", "2.76").glob("*.png"))]
    vistos = [x for x in q if x]
    assert q[0] > 200 and len(vistos) >= 10 and min(vistos) >= q[0] - 50, q       # some inteira (só as cantoneiras vão antes)
    assert q[-1] == 0


# ---------------------------------------------------------------- 2) o cartão
class _Rostos:
    def __init__(self, *faces):
        self.f = np.array([[*c, *([0] * 10), n] for *c, n in faces], np.float32) if faces else None

    def detect(self, _):
        return 1, self.f


def _px(q):
    p = np.array(q) * [W, H]
    return (*p.min(0), *p.max(0))


def test_o_cartao_foge_do_rosto_e_do_texto_e_fica_na_zona_segura():
    from motor.etapas.montagem.texto_caixas import sobrepoe
    im = [np.zeros((H, W, 3), np.uint8)]
    legenda = (150, 1160, 930, 1370)
    for rosto in ((490, 590, 230, 315), (200, 545, 170, 260), (640, 500, 200, 260)):
        cx = _px(EFE.lugar_do_cartao(im, [legenda], W, H, _Rostos((*rosto, 0.9))))
        x, y, w, h = rosto
        assert not sobrepoe(cx, (x, y, x + w, y + h)) and not sobrepoe(cx, legenda)
        assert cx[0] >= 59 and cx[2] <= 961 and cx[1] >= 229 and cx[3] <= 1480 and cx[2] - cx[0] >= 0.25 * W
    # rosto que enche o quadro: sem lugar, sem cartão; «rosto» de nota baixa (a peça de carne) não conta; sem detector não arrisca
    assert EFE.lugar_do_cartao(im, [legenda], W, H, _Rostos((250, 380, 560, 640, 0.95))) is None
    assert EFE.lugar_do_cartao(im, [legenda], W, H, _Rostos((250, 380, 560, 640, 0.62))) is not None


def test_sem_detector_de_rosto_nao_arrisca(monkeypatch):
    monkeypatch.setattr(EFE, "_detector_rosto", lambda w, h: None)
    assert EFE.lugar_do_cartao([np.zeros((H, W, 3), np.uint8)], [], W, H) is None


def _edl(motion=()):
    return {"projeto": "p_t", "formato": {"w": W, "h": H, "fps": 30}, "duracao": 4.0, "motion": list(motion),
            "legendas": {"palavras": [[0.5, 1.0, "contrafilé", 1], [1.0, 1.6, "macio", 0]], "y": 0.62},
            "planos": [{"id": "P1", "t0": 0.0, "t1": 4.0, "fonte": "C05", "s0": 36.0, "vel": 1.0}],
            "efeitos": [{"id": "j1", "tipo": "janela_tela", "de": 0.5, "ate": 2.5, "plano": "P1", "quad": None, "conteudo": {"fonte": "C03", "s0": 2.0}}]}


@pytest.fixture()
def sem_tela(monkeypatch, tmp_path):
    """A cena não tem tela: o detector e a visão respondem não."""
    arq = tmp_path / "p1.mp4"
    arq.write_bytes(b"x")
    monkeypatch.setattr(EFE, "detectar_janela_estavel", lambda q: (None, {}))
    monkeypatch.setattr(EFE, "_detector_rosto", lambda w, h: _Rostos((490, 590, 230, 315, 0.9)))
    monkeypatch.setattr(JV, "cantos_janela", lambda *a, **k: (None, {"motivo": "não viu janela"}))
    return lambda edl: JV.completar_regioes(edl, {"P1": {"arquivo": str(arq)}}, None, quadro=lambda *a: np.zeros((H, W, 3), np.uint8))


def test_sem_tela_na_cena_o_video_abre_no_cartao(sem_tela, monkeypatch):
    edl = _edl()
    rel = sem_tela(edl)
    e = edl["efeitos"][0]
    assert e["cartao"] is True and "cartão" in rel[0]["decisao"] and _px(e["quad"])[3] < 1160
    # com uma camada que não se mede (cartão de tela cheia) ou desligado: como antes
    edl = _edl([{"id": "x", "modelo": "cartao_tipo", "de": 1.0, "ate": 2.0, "props": {"partes": ["OI"]}}])
    sem_tela(edl)
    assert not edl["efeitos"][0].get("cartao") and edl["efeitos"][0]["quad"] is None
    monkeypatch.setenv("EDITOR_JANELA_CARTAO", "0")
    edl = _edl()
    sem_tela(edl)
    assert not edl["efeitos"][0].get("cartao")


def test_o_cartao_e_pintado_na_frente_e_o_relatorio_diz(sem_tela, tmp_path):
    edl = _edl()
    sem_tela(edl)
    arqs = {"P1": {"arquivo": str(tmp_path / "p1.mp4")}, "j1~janela": {"arquivo": str(tmp_path / "c.mp4")}}
    (tmp_path / "c.mp4").write_bytes(b"x")
    verde = np.zeros((H, W, 3), np.uint8)
    verde[:, :, 1] = 200

    def ler(arq, s):
        while True:
            yield (verde if str(arq).endswith("c.mp4") else np.full((H, W, 3), 60, np.uint8)).copy()
    ef = EFE.Efeitos(edl, arqs, W, H, 30, ler)
    cena = np.full((H, W, 3), 60, np.uint8)
    x0, y0, x1, y1 = (int(v) for v in _px(edl["efeitos"][0]["quad"]))
    meio = ((y0 + y1) // 2, (x0 + x1) // 2)
    antes, _ = ef.aplicar_janelas(cena.copy(), 10)
    assert (antes == cena).all()
    cheio, mascara = ef.aplicar_janelas(cena.copy(), 40)
    assert mascara is None                                          # ninguém volta por cima do cartão
    assert tuple(cheio[meio]) == (0, 200, 0) and (cheio[y1 + 200:, :] == 60).all()
    assert (cheio[y0 - 20:y1 + 20, x0 - 20:x1 + 20] > 240).all(-1).sum() > 2000              # a moldura branca
    for k in range(15, 75):                                         # o filme inteiro do cartão, até ele sumir
        ult, _ = ef.aplicar_janelas(cena.copy(), k)
    assert int(ult[meio][1]) < 110
    r = ef.relatorio()[0]
    assert r["feito"] is True and r["cartao"] is True and "cartão" in r["decisao"]


def test_a_conferencia_sabe_que_a_janela_virou_cartao():
    edl = _edl()
    edl["origem"] = {"itens_pedido": [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "ref": "j1", "entrou": True, "quando": [0.5, 2.5]}]}
    mont = lambda **k: {"composicao": {"efeitos": [{"id": "j1", "tipo": "janela_tela", "feito": True, "decisao": "x", **k}]}}     # noqa: E731
    com, sem = (PA.conferir_itens_edl(copy.deepcopy(edl), mont(**k))[0] for k in ({"cartao": True}, {}))
    assert com["estado"] == sem["estado"] == "no_edl" and com["cartao"] is True and "cartao" not in sem
    assert PA.chave_item(edl, com) != PA.chave_item(edl, sem)       # o veredito de um não vale para o outro
