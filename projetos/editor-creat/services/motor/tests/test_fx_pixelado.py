"""FX "pixelado": transição em mosaico do formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md).
Janela centrada no corte; o bloco cresce de 4 a 80 px (quadro 1080 de largura) até o corte e volta, em escala geométrica;
`tinta` tinge de vermelho Aba 71 junto do corte; fora da janela o quadro passa intacto; o schema do EDL aceita o tipo."""
import copy
import json

import numpy as np
import pytest

from motor import config
from motor.etapas.montagem import fx as FX

FPS = 30


def _quadro(h=192, w=108):
    """Quadro BGR com degradê nos dois eixos e listras finas: qualquer mosaico muda a imagem."""
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.zeros((h, w, 3), np.uint8)
    img[..., 0] = (xx * 255 // max(1, w - 1)).astype(np.uint8)
    img[..., 1] = (yy * 255 // max(1, h - 1)).astype(np.uint8)
    img[..., 2] = np.where((xx // 2 + yy // 3) % 2 == 0, 230, 30).astype(np.uint8)
    return img


def _px(t=1.0, dur=None, tinta=None):
    e = {"tipo": "pixelado", "t": t}
    if dur is not None:
        e["dur"] = dur
    if tinta is not None:
        e["tinta"] = tinta
    return e


def test_padrao_centrado_no_corte():
    e = _px()
    assert FX.PADRAO_DUR["pixelado"] == 0.5 and "pixelado" in FX.CENTRADOS
    assert FX.janela(e) == pytest.approx((0.75, 1.25))
    assert FX.janelas_escuras([e]) == []                      # mosaico não é preto intencional
    assert FX.ativos([e], 1.0) and not FX.ativos([e], 0.74) and not FX.ativos([e], 1.25)


def test_lado_cresce_de_4_a_80_e_volta():
    e = _px()
    assert FX.lado_pixelado(e, 0.75) == pytest.approx(FX.PIXEL_MIN)
    assert FX.lado_pixelado(e, 1.0) == pytest.approx(FX.PIXEL_MAX)
    assert FX.lado_pixelado(e, 0.7) == 0.0 and FX.lado_pixelado(e, 1.3) == 0.0
    lados = [FX.lado_pixelado(e, 0.75 + k / FPS) for k in range(0, 15)]   # 0,75 .. 1,2167
    sobe = lados[:8]                                                       # até o corte (k = 7 -> 0,9833)
    assert all(b > a for a, b in zip(sobe, sobe[1:]))
    razoes = [b / a for a, b in zip(sobe, sobe[1:])]
    assert max(razoes) / min(razoes) == pytest.approx(1.0, abs=1e-6)       # geométrico: cada quadro cresce na mesma proporção
    for k in range(1, 7):                                                  # simétrico em volta do corte
        assert FX.lado_pixelado(e, 1.0 - k / FPS) == pytest.approx(FX.lado_pixelado(e, 1.0 + k / FPS))


def test_no_corte_vira_blocos_do_tamanho_certo():
    img = _quadro()
    out = FX.aplicar(img.copy(), 1.0, [_px()], [])
    assert out.shape == img.shape and out.dtype == np.uint8
    s = int(round(FX.PIXEL_MAX * img.shape[1] / FX.REF_W))                # 8 px num quadro de 108 de largura
    assert s == 8
    for y0 in range(0, img.shape[0], s):
        for x0 in range(0, img.shape[1], s):
            bloco = out[y0:y0 + s, x0:x0 + s].reshape(-1, 3)
            assert (bloco == bloco[0]).all(), (y0, x0)
    # a média de cada bloco é a média da imagem ali (INTER_AREA), sem desvio de cor
    assert np.abs(out[:s, :s].astype(int).mean(axis=(0, 1)) - img[:s, :s].astype(int).mean(axis=(0, 1))).max() <= 1.0


def test_fora_da_janela_intacto_e_deterministico():
    img = _quadro()
    e = _px()
    for tt in (0.0, 0.74, 1.25, 2.0):
        assert np.array_equal(FX.aplicar(img.copy(), tt, [e], []), img), tt
    a = FX.aplicar(img.copy(), 0.9, [e], [])
    b = FX.aplicar(img.copy(), 0.9, [e], [])
    assert np.array_equal(a, b) and not np.array_equal(a, img)


def test_tinta_vermelha_no_corte():
    img = _quadro()
    puro = FX.aplicar(img.copy(), 1.0, [_px(tinta=0.0)], [])
    cheio = FX.aplicar(img.copy(), 1.0, [_px(tinta=1.0)], [])
    meio = FX.aplicar(img.copy(), 1.0, [_px(tinta=0.6)], [])
    b, g, r = (cheio[..., i].astype(int).mean() for i in range(3))
    assert r > 2.5 * g and r > 2.5 * b                                    # vermelho Aba 71 / vinho, nada de azul ou verde
    assert np.abs(meio.astype(int) - (0.4 * puro + 0.6 * cheio)).max() <= 2
    # a tinta acompanha o mosaico: some nas pontas da janela
    borda = FX.aplicar(img.copy(), 0.75, [_px(tinta=1.0)], [])
    sem = FX.aplicar(img.copy(), 0.75, [_px()], [])
    assert np.array_equal(borda, sem)


def test_problemas_tinta_e_duracao():
    base = {"formato": {"fps": 30}, "planos": [], "motion": []}
    assert FX.problemas({**base, "fx": [_px(dur=0.5, tinta=0.6)]}) == []
    pr = FX.problemas({**base, "fx": [_px(tinta=1.5)]})
    assert len(pr) == 1 and "tinta" in pr[0]
    pr = FX.problemas({**base, "fx": [_px(dur=0.1)]})
    assert len(pr) == 1 and "pisca" in pr[0]


def test_schema_do_edl_aceita_pixelado():
    from validar import erros
    esquema = json.loads((config.SCHEMAS / "edl.schema.json").read_text(encoding="utf-8"))
    assert "pixelado" in esquema["properties"]["fx"]["items"]["properties"]["tipo"]["enum"]
    exemplo = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text(encoding="utf-8"))
    edl = copy.deepcopy(exemplo)
    edl["fx"] = list(edl.get("fx") or []) + [{"tipo": "pixelado", "t": 1.0, "dur": 0.5, "tinta": 0.6}]
    assert erros("edl", edl) == []
    edl["fx"][-1]["tinta"] = 1.4
    assert erros("edl", edl) != []
    edl["fx"][-1] = {"tipo": "mosaico", "t": 1.0}
    assert erros("edl", edl) != []
