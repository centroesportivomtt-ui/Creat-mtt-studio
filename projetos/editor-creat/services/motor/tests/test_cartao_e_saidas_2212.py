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
def _det(*faces):
    """Detector de mentira: faces (x, y, w, h, nota) em px do quadro de lado menor 1080, vistas em qualquer cópia reduzida."""
    class D:
        def __init__(self, w, h):
            self.k = min(w, h) / 1080

        def detect(self, _):
            return 1, np.array([[*(v * self.k for v in c), *([0] * 10), n] for *c, n in faces], np.float32) if faces else None
    return D


def _px(q, w=W, h=H):
    p = np.array(q) * [w, h]
    return (*p.min(0), *p.max(0))


def _mascara(*caixas, w=W, h=H):
    m = np.zeros((h, w), bool)
    for a, b, c, d in caixas:
        m[b:d, a:c] = True
    return m


@pytest.mark.parametrize("w, h", [(1080, 1920), (1080, 1350), (1080, 1080), (1920, 1080), (2160, 3840)])
def test_o_cartao_foge_do_rosto_e_do_que_esta_desenhado(w, h):
    from motor.etapas.montagem.texto_caixas import sobrepoe
    im, e = [np.zeros((h, w, 3), np.uint8)], min(w, h) / 1080
    achou = 0
    for fx in (0.15, 0.45, 0.7):
        rosto = (fx * w / e, 0.32 * h / e, 170, 230)
        texto = tuple(int(v) for v in (0.1 * w, 0.68 * h, 0.85 * w, 0.8 * h))
        q, porque = EFE.lugar_do_cartao(im, _mascara(texto, w=w, h=h), w, h, _det((*rosto, 0.9)))
        if q is None:
            assert "canto livre" in porque
            continue
        achou += 1
        cx, (x, y, a, b) = _px(q, w, h), (v * e for v in rosto)
        assert not sobrepoe(cx, (x, y, x + a, y + b)) and not sobrepoe(cx, texto)
        assert cx[0] >= 55 * e and cx[1] >= 55 * e and cx[2] <= w - 55 * e and cx[3] <= h - 55 * e
        if h > 1.5 * w:
            assert cx[1] >= 225 * e and cx[2] <= w - 115 * e
        assert (cx[3] - cx[1]) / (cx[2] - cx[0]) == pytest.approx(4 / 3, abs=0.03)
    assert achou >= 2


def test_rosto_que_enche_o_quadro_nota_baixa_e_sem_detector():
    im, leg = [np.zeros((H, W, 3), np.uint8)], _mascara((150, 1160, 930, 1370))
    assert EFE.lugar_do_cartao(im, leg, W, H, _det((250, 380, 560, 640, 0.95)))[0] is None
    assert EFE.lugar_do_cartao(im, leg, W, H, _det((250, 380, 560, 640, 0.62)))[0] is not None      # a peça de carne «parecia» rosto
    q, porque = EFE.lugar_do_cartao(im, leg, W, H, lambda w, h: None)
    assert q is None and "detector" in porque


def test_o_master_4k_escolhe_o_mesmo_lugar():
    leg = (150, 1160, 930, 1370)
    a, _ = EFE.lugar_do_cartao([np.zeros((H, W, 3), np.uint8)], _mascara(leg), W, H, _det((490, 590, 230, 315, 0.9)))
    b, _ = EFE.lugar_do_cartao([np.zeros((2 * H, 2 * W, 3), np.uint8)], _mascara(*[tuple(2 * v for v in leg)], w=2 * W, h=2 * H), 2 * W, 2 * H,
                               _det((490, 590, 230, 315, 0.9)))
    assert a == b


def _edl(motion=(), efeitos=()):
    return {"projeto": "p_t", "formato": {"w": W, "h": H, "fps": 30}, "duracao": 4.0, "motion": list(motion),
            "legendas": {"palavras": [[0.5, 1.0, "contrafilé", 1], [1.0, 1.6, "macio", 0]], "y": 0.62},
            "planos": [{"id": "P1", "t0": 0.0, "t1": 4.0, "fonte": "C05", "s0": 36.0, "vel": 1.0}],
            "efeitos": [{"id": "j1", "tipo": "janela_tela", "de": 0.5, "ate": 2.5, "plano": "P1", "quad": None, "conteudo": {"fonte": "C03", "s0": 2.0}}, *efeitos]}


def _camadas(pasta, caixas, de=0, ate=90):
    """Os PNG do kit no trecho: alfa cheio nas `caixas`."""
    import cv2
    pasta.mkdir(exist_ok=True)
    im = np.zeros((H, W, 4), np.uint8)
    im[_mascara(*caixas)] = 255
    for k in range(de, ate):
        cv2.imwrite(str(pasta / f"quadro_{k:05d}.png"), im, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return {"dir": str(pasta)}


@pytest.fixture()
def sem_tela(monkeypatch, tmp_path):
    """A cena não tem tela: o detector e a visão respondem não."""
    arq = tmp_path / "p1.mp4"
    arq.write_bytes(b"x")
    monkeypatch.setattr(EFE, "detectar_janela_estavel", lambda q: (None, {}))
    monkeypatch.setattr(EFE, "_detector_rosto", _det((490, 590, 230, 315, 0.9)))
    monkeypatch.setattr(JV, "cantos_janela", lambda *a, **k: (None, {"motivo": "não viu janela"}))

    def fazer(edl, camadas=None, **k):
        k.setdefault("quadro", lambda *a: np.zeros((H, W, 3), np.uint8))
        return JV.completar_regioes(edl, {"P1": {"arquivo": str(arq)}}, None, camadas={"dir": None} if camadas is None else camadas, **k)
    return fazer


def test_sem_tela_na_cena_o_video_abre_no_cartao_longe_do_que_esta_desenhado(sem_tela, monkeypatch, tmp_path):
    from motor.etapas.montagem.texto_caixas import sobrepoe
    edl = _edl()
    rel = sem_tela(edl)
    livre = _px(edl["efeitos"][0]["quad"])
    assert edl["efeitos"][0]["cartao"] is True and "cartão" in rel[0]["decisao"]
    # uma tarja desenhada bem ali, só no FIM do trecho: o cartão vai para outro canto (qualquer modelo: mede o PNG, não o nome)
    tarja = tuple(int(v) for v in livre)
    edl = _edl([{"id": "s", "modelo": "stats", "de": 2.2, "ate": 3.0, "props": {}}])
    sem_tela(edl, _camadas(tmp_path / "ov", [tarja], de=66, ate=80))
    q = edl["efeitos"][0]["quad"]
    assert q is None or not sobrepoe(_px(q), tarja)
    # tela cheia desenhada: sem cartão, com o porquê; e o relatório da composição repete o porquê
    edl = _edl()
    rel = sem_tela(edl, _camadas(tmp_path / "ov2", [(0, 0, W, H)]))
    assert not edl["efeitos"][0].get("cartao") and "canto livre" in rel[0]["sem_cartao"]
    # quem não entrega as camadas não arrisca; e a chave desliga
    edl = _edl()
    JV.completar_regioes(edl, {"P1": {"arquivo": str(tmp_path / "p1.mp4")}}, None, quadro=lambda *a: np.zeros((H, W, 3), np.uint8))
    assert not edl["efeitos"][0].get("cartao")
    monkeypatch.setenv("EDITOR_JANELA_CARTAO", "0")
    edl = _edl()
    sem_tela(edl)
    assert not edl["efeitos"][0].get("cartao")


def test_titulo_atras_ou_palavra_voando_no_mesmo_instante_nao_tem_cartao(sem_tela):
    atras = {"id": "g", "modelo": "gancho", "de": 2.0, "ate": 3.0, "atras": True, "props": {"linhas": ["OI"]}}
    voa = {"id": "t", "tipo": "texto_objeto", "de": 1.0, "ate": 2.0, "plano": "P1", "texto": "PEGA MARIDO"}
    for edl in (_edl([atras]), _edl(efeitos=[voa])):
        rel = sem_tela(edl)
        assert not edl["efeitos"][0].get("cartao") and "mesmo instante" in rel[0]["sem_cartao"]
    longe = _edl([dict(atras, de=3.0, ate=3.9)], [dict(voa, de=2.8, ate=3.6)])
    sem_tela(longe)
    assert longe["efeitos"][0]["cartao"] is True


def test_pessoa_recortada_em_outra_cena_nao_tem_cartao(sem_tela):
    edl = _edl()
    edl["planos"][0]["cena"] = {"fundo": "C09", "pos": "esq"}
    rel = sem_tela(edl)
    assert not edl["efeitos"][0].get("cartao") and "outra cena" in rel[0]["sem_cartao"]


def test_o_master_usa_o_lugar_do_filme_aprovado(sem_tela):
    lugar = [[0.5, 0.2], [0.8, 0.2], [0.8, 0.4], [0.5, 0.4]]
    edl = _edl()
    sem_tela(edl, prontas=[{"id": "j1", "cartao": lugar}])
    assert edl["efeitos"][0]["quad"] == lugar and edl["efeitos"][0]["cartao"] is True
    edl = _edl()                                                   # aprovado sem cartão: o master também sai sem
    sem_tela(edl, prontas=[])
    assert not edl["efeitos"][0].get("cartao")


def test_rosto_grande_real_e_visto_na_copia_reduzida():
    """O YuNet de verdade num rosto desenhado não serve; aqui só a conta: as três cópias, a caixa volta ao tamanho do quadro."""
    vistos = []

    def det(w, h):
        vistos.append((w, h))
        return _det((250, 380, 650, 860, 0.9))(w, h)
    for w, h in ((1080, 1920), (2160, 3840)):
        r = EFE.rostos_do_quadro(np.zeros((h, w, 3), np.uint8), det)
        assert len(r) == 3 and all(c == pytest.approx([v * w / 1080 for v in (250, 380, 650, 860)], rel=0.01) for c in r)
    assert vistos[:3] == vistos[3:] == [(270, 480), (360, 640), (720, 1280)]


def test_o_cartao_fica_na_frente_do_desfoque_e_da_pessoa(sem_tela, tmp_path):
    """Composição de ponta a ponta, com o fundo desfocado e uma pessoa recortada no quadro inteiro: o cartão sai nítido e inteiro."""
    from motor.etapas.montagem import comp as COMP
    from test_onda11b_efeitos_reais import _video
    listras = np.zeros((H, W, 3), np.uint8)
    listras[:, (np.arange(W) // 40) % 2 == 0] = (0, 220, 0)
    a, b = _video(tmp_path, "p1.mp4", [np.full((H, W, 3), 60, np.uint8)] * 60), _video(tmp_path, "c.mp4", [listras] * 60)
    edl = _edl()
    edl.update(duracao=2.0, legendas={"palavras": []})
    edl["planos"][0].update(t1=2.0, fundo={"desfoque": 0.8})
    edl["efeitos"][0].update(de=0.2, ate=1.8)
    sem_tela(edl)
    x0, y0, x1, y1 = (int(v) for v in _px(edl["efeitos"][0]["quad"]))

    class Rec:
        disponivel = True
        _estado: list = []

        def novo_plano(self, *a, **k):
            pass

        def alfa(self, fr):
            m = np.zeros(fr.shape[:2], np.float32)
            m[:, W // 2:] = 1.0                                   # a «pessoa» fica do outro lado: o cartão cai no fundo que desfoca
            return m
    vistos = []
    real = EFE.Efeitos.aplicar_textos

    def espia(self, img, k):
        vistos.append((k, img.copy()))
        return real(self, img, k)
    EFE.Efeitos.aplicar_textos = espia
    try:
        r = COMP.compor(edl, {"P1": {"arquivo": str(a)}, "j1~janela": {"arquivo": str(b)}}, None, None, tmp_path / "f.mp4", so_video=True, partes=1,
                    recortador=Rec())
    finally:
        EFE.Efeitos.aplicar_textos = real
    assert r["pessoa"]["desfoque_quadros"] > 30, r["pessoa"]        # o fundo foi mesmo desfocado
    img = next(i for k, i in vistos if k == 30)
    meio = img[(y0 + y1) // 2, x0 + 40:x1 - 40, 1].astype(int)
    assert meio.max() > 170 and meio.min() < 40                    # as listras do vídeo, nítidas: nem borradas nem cobertas
    assert (img[y0 - 10:y1 + 10, x0 - 10:x1 + 10] > 240).all(-1).sum() > 2000


# ---------------------------------------------------------------- 3) o filme montado antes do cartão ganha o cartão, uma vez
def test_o_conserto_monta_de_novo_com_o_cartao_em_vez_de_tirar_a_ideia():
    from motor.etapas import conserto_local as CL
    velho = "a montagem não fez o efeito: nenhuma janela/tela achada no quadro: o trecho entra como gravado"
    novo = "a montagem não fez o efeito: nenhuma janela/tela achada no quadro e o cartão não coube (não sobra canto livre para o cartão): o trecho entra como gravado"
    for motivo, fica in ((velho, True), (novo, False)):
        edl = _edl()
        edl["origem"] = {"cerebro": "reencaixe", "de": "v5", "reencaixe": {"correcao": True},
                         "itens_pedido": [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "bloco": "B3", "ref": "j1", "entrou": True, "quando": [0.5, 2.5]}]}
        linhas = [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "estado": "nao_atendido", "motivo": motivo}]
        notas, falta = CL.consertar_itens_pedido(edl, linhas)
        assert falta == [] and any("cartão no canto livre" in n for n in notas) is fica
        assert bool(edl["efeitos"]) is fica
        if fica:                                                   # se voltar igual, não fica montando sem fim
            notas, _ = CL.consertar_itens_pedido(edl, linhas)
            assert not any("cartão no canto livre" in n for n in notas)


def test_a_conferencia_sabe_que_a_janela_virou_cartao():
    edl = _edl()
    edl["origem"] = {"itens_pedido": [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "ref": "j1", "entrou": True, "quando": [0.5, 2.5]}]}
    mont = lambda **k: {"composicao": {"efeitos": [{"id": "j1", "tipo": "janela_tela", "feito": True, "decisao": "x", **k}]}}     # noqa: E731
    com, sem = (PA.conferir_itens_edl(copy.deepcopy(edl), mont(**k))[0] for k in ({"cartao": True}, {}))
    assert com["estado"] == sem["estado"] == "no_edl" and com["cartao"] is True and "cartao" not in sem
    assert PA.chave_item(edl, com) != PA.chave_item(edl, sem)       # o veredito de um não vale para o outro


def test_a_transicao_que_passa_por_cima_nao_tira_o_cartao(sem_tela, tmp_path):
    """Açougue v11 e v12: a janela ia até o fim do bloco e a transição de colagem (tela cheia) começava ali; a medida das camadas
    respondia «não sobra canto livre» e o cartão sumia. A transição é pintada por cima do cartão: não é lugar ocupado."""
    tr = {"id": "hftr3", "modelo": "transicao", "de": 2.5, "ate": 4.0, "props": {"hf": "hf_tr_colagem", "corte": 2.5}}
    edl = _edl([tr])
    rel = sem_tela(edl, _camadas(tmp_path / "ov", [(0, 0, W, H)], de=75, ate=120))        # tela cheia só durante a transição
    assert edl["efeitos"][0]["cartao"] is True and "cartão" in rel[0]["decisao"]
    # o caso real: a transição começa FORA da grade de quadros (39,976 s = quadro 1199,28) e o kit a cola desde o quadro round()
    edl = _edl([{**tr, "de": 2.61}])
    edl["efeitos"][0]["ate"] = 2.61
    rel = sem_tela(edl, _camadas(tmp_path / "ov1", [(0, 0, W, H)], de=78, ate=120))        # round(2,61 x 30) = 78 (2,600 s, antes do `de`)
    assert edl["efeitos"][0]["cartao"] is True, rel
    edl = _edl()                                                                            # a mesma tela cheia SEM ser transição: não há cartão
    rel = sem_tela(edl, _camadas(tmp_path / "ov2", [(0, 0, W, H)], de=75, ate=120))
    assert not edl["efeitos"][0].get("cartao") and "canto livre" in rel[0]["sem_cartao"]
    edl = _edl([{**tr, "de": 0.9}])                                                         # a transição cobre quase todo o tempo dele
    rel = sem_tela(edl, _camadas(tmp_path / "ov3", [(0, 0, W, H)], de=27, ate=120))
    assert not edl["efeitos"][0].get("cartao") and "transição" in rel[0]["sem_cartao"]


def test_o_olho_sabe_que_ha_transicao_grafica_no_quadro():
    from motor.etapas.qa import olho_ia
    edl = {"motion": [{"id": "hftr2", "modelo": "transicao", "de": 26.4, "ate": 28.6, "props": {"hf": "hf_tr_rabisco"}}]}
    assert "rabisco à mão" in olho_ia._grafica_em(edl, 27.4) and olho_ia._grafica_em(edl, 20.0) == ""
    assert "TRANSIÇÃO GRÁFICA" in olho_ia.SISTEMA
