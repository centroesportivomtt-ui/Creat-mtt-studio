"""30/12 (prova real): a legenda nítida media 1,0 a 3,9:1 e segurava o filme. Dois enganos da régua: o olho do A, do O e do D (tinta do
contorno, cercada de letra) contava como letra, e os ícones do painel pedido pelo dono contavam como legenda. A letra ruim continua barrada."""
import types

import numpy as np
import pytest

from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.qa import legenda_contraste as LC

W, H = 1080, 1920
ESCURO, CREME, AMARELO = (59, 20, 32), (255, 208, 170), (255, 225, 0)


def _quadro(textos, contorno, traco=7, cena=(110, 110, 110), corpo=120):
    """(overlay BGRA, quadro final BGR): cada texto = (palavra, x, y, cor RGB)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = TC._fonte(TC.ANTON, corpo)
    for txt, x, y, cor in textos:
        d.text((x, y), txt, font=f, fill=(*cor, 255), stroke_width=traco if contorno else 0, stroke_fill=(*(contorno or cor), 255))
    ov = np.array(im)[:, :, [2, 1, 0, 3]]
    a = ov[:, :, 3:].astype(np.float64) / 255
    return ov, (np.array(cena[::-1], np.float64) * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)


@pytest.mark.parametrize("corpo", [70, 120, 200])
@pytest.mark.parametrize("cena", [(110, 110, 110), (235, 235, 235), (30, 30, 30)])
def test_o_olho_da_letra_nao_e_letra(corpo, cena):
    ov, q = _quadro([("BOA DOADORA", 90, 900, CREME)], ESCURO, traco=max(3, corpo // 16), cena=cena, corpo=corpo)
    m = LC.contraste_no_quadro(ov, q)
    assert m and max(abs(x - y) for x, y in zip(m["letra"], CREME)) <= 40 and m["razao"] >= 4.5, m


@pytest.mark.parametrize("curta", [(255, 255, 255), (255, 250, 245)])
def test_a_palavra_curta_de_outra_cor_nao_deixa_o_contorno_orfao(curta):
    ov, q = _quadro([("A", 90, 900, curta), ("DOMINGADOBO", 180, 900, CREME)], ESCURO)
    m = LC.contraste_no_quadro(ov, q)
    assert m and m["razao"] >= 4.5, m


def test_traco_fino_nao_tira_a_letra_da_medicao():
    ov, q = _quadro([("BOA DOADORA", 90, 900, (255, 255, 255))], (0, 0, 0), traco=2)
    assert LC.contraste_no_quadro(ov, q) is not None


@pytest.mark.parametrize("contorno,cena", [
    (None, (235, 190, 150)),                     # sem contorno sobre cena da mesma cor
    ((205, 158, 120), (110, 110, 110)),          # contorno quase da cor da letra
])
def test_letra_que_nao_le_continua_barrada(contorno, cena):
    ov, q = _quadro([("BOA DOADORA", 90, 900, CREME)], contorno, cena=cena)
    m = LC.contraste_no_quadro(ov, q)
    assert m and m["razao"] < LC.MINIMO_BLOQUEIO, m


def _c(motion):
    return types.SimpleNamespace(W=W, H=H, FPS=30, edl={"motion": motion, "legendas": {"palavras": [[0.0, 3.0, "BOA", 0]], "y": 0.55}})


def _painel(ov, q, props):
    x0, y0, x1, y1 = (int(v) for v in TC.caixa_quadro(props, W, H))
    for im in (ov[:, :, :3], q):
        im[y0:y1, x0:x1] = (18, 13, 11)
        im[y0 + 20:y1 - 20, x0 + 20:x0 + 160] = (41, 198, 255)              # o cartão amarelo do ícone
        im[y0 + 60:y1 - 60, x0 + 60:x0 + 120] = (60, 215, 255)              # e o desenho quase da mesma cor
    ov[y0:y1, x0:x1, 3] = 255


@pytest.mark.parametrize("cor,passa", [((255, 255, 255), True), (None, False)])
def test_o_painel_do_dono_nao_e_medido_como_legenda_e_a_legenda_ao_lado_e(cor, passa):
    props = {"tipo": "calendario", "y": 0.70}
    c = _c([{"id": "pedido_1", "modelo": "quadro_pedido", "de": 0.0, "ate": 3.0, "props": props}])
    ov, q = _quadro([("BOA DOADORA", 90, 950, cor or CREME)], (0, 0, 0) if cor else None, cena=(235, 190, 150))
    _painel(ov, q, props)
    assert LC._faixa(c, 1.0) is None and LC._outras(c, 1.0) == []
    m = LC.contraste_no_quadro(LC.sem_paineis(c, 1.0, ov), q, LC._faixa(c, 1.0))
    assert m and (m["razao"] >= 4.5) is passa, m
    # fora do tempo do painel o overlay é o mesmo; e o original nunca é mexido
    assert LC.sem_paineis(c, 5.0, ov) is ov and ov[:, :, 3].max() == 255 and ov[int(0.70 * H), 200, 3] == 255


def test_o_instante_da_revisao_por_ia_e_o_do_defeito():
    from motor.api.motivos_qa import quando
    pontos = [{"t": 0.9, "tipo": "gancho"}, {"t": 22.3, "tipo": "transicao"}, {"t": 40.0, "tipo": "miolo"}]
    v = {"defeitos": [{"t": 22.3, "gravidade": "bloqueia"}, {"t": 30.1, "gravidade": "aviso"}, {"t": 5.0, "gravidade": "bloqueia", "desmentida": "x"},
                      {"t": 52.9, "gravidade": "bloqueia"}], "pontos": pontos}
    assert quando(v, 67.0) == [22.3, 52.9]
    assert quando({"defeitos": [{"t": 30.1, "gravidade": "aviso"}], "pontos": pontos}, 67.0) == [30.1]
    assert quando({"defeitos": [], "pontos": pontos}, 67.0) is None
