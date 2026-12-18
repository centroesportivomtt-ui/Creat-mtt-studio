"""18/12 (prova 8, p_8edfdec0d1 v13): legenda do acervo «classica-uma-palavra» (140 px, uma palavra por página) com
«ECOSSISTEMA» estourou 59 px à direita da zona segura; o conserto só sabia subir/descer a legenda e cedeu ao diretor pago."""
import pathlib

from motor.etapas import conserto_local as CL


def _edl():
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": [],
            "legendas": {"modelo": "legenda", "y": 0.68, "palavras": [[51.19, 51.86, "ecossistema", 1]],
                         "acervo": {"id": "classica-uma-palavra", "modelo": "legenda", "props": {"tamanho": 140, "porPagina": 1, "largura": 0.86}}}}


def test_estouro_lateral_da_legenda_encolhe_a_letra():
    e = _edl()
    feitos = CL.consertar_zona_segura(e, {"pior_t": 51.2, "caixa": [63, 1224, 1019, 1397], "pior_px": 43})
    assert feitos and "encolhe" in feitos[0]
    assert e["legendas"]["acervo"]["props"]["tamanho"] <= 122


def test_sem_acervo_o_estouro_lateral_segue_como_antes():
    e = _edl()
    e["legendas"].pop("acervo")
    assert CL.consertar_zona_segura(e, {"pior_t": 51.2, "caixa": [63, 1224, 1019, 1397]}) == []


def test_kit_legenda_tem_teto_da_zona_e_encolhe_palavra_longa():
    src = (pathlib.Path(__file__).resolve().parents[3] / "packages/kit/kit/modelos/legenda.js").read_text()
    assert "W - 2 * Math.round(W * 0.111)" in src and "tamPag" in src


def test_espelho_da_geometria_usa_o_mesmo_teto():
    from motor.etapas.montagem import texto_caixas as TC
    pg = TC.layout_bloco({"tamanho": 140, "porPagina": 1, "largura": 0.86, "palavras": [{"p": "X"}]}, "legenda", 1080, 1920)
    x0, _, x1, _ = pg[0]["rects"][0]
    assert x1 - x0 <= 1080 - 2 * 120 + 1
