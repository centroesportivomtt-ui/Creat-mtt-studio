"""21/12 (açougue do Super Kal, v8): a palavra-chave vermelha com contorno preto media 4,48:1 e 2,0:1 e segurava o filme sem
conserto (o conserto trocava `legendas.corChave`, que a montagem não lê quando a peça tem paleta própria). A escolha da cor
com contorno pede folga contra o contorno, e o conserto grátis remonta o filme montado com a regra antiga."""
import copy

import numpy as np

from motor.etapas import conserto_local as CL
from motor.etapas.montagem import rostos as RO

PAL_ACOUGUE = [("#C6F432", "#C6F432"), ("#F5B84D", "#F5B84D"), ("#E5231B", "#E5231B")]


def _fundo_misto():
    """Fundo de balcão de açougue: carne escura com brilhos claros (nenhuma cor chega a 4,5:1 no percentil 20)."""
    rng = np.random.default_rng(21)
    carne = np.tile(np.array([[23, 32, 138]], np.uint8), (300, 1))            # BGR
    claro = np.tile(np.array([[235, 240, 245]], np.uint8), (300, 1))
    meio = rng.integers(90, 170, (300, 3)).astype(np.uint8)
    return np.concatenate([carne, claro, meio])


def test_com_contorno_nunca_a_cor_que_nao_le_no_contorno():
    e = RO.escolher_cor_destaque(_fundo_misto(), PAL_ACOUGUE)
    assert e["contorno"] == "#000000" and e["cor"] != "#E5231B"
    assert e["razao_contorno"] >= RO.CONTORNO_MIN


def test_vermelho_continua_onde_le_sem_contorno():
    branco = np.full((500, 3), 255, np.uint8)
    e = RO.escolher_cor_destaque(branco, [("#E5231B", "#E5231B"), ("#C6F432", "#C6F432")])
    assert e["cor"] == "#E5231B" and e["contorno"] is None


def test_paleta_so_de_cor_fraca_ainda_devolve_algo():
    e = RO.escolher_cor_destaque(_fundo_misto(), [("vermelho", "#E5231B")])
    assert e["cor"] == "#E5231B" and e["contorno"] == "#000000"


def test_folga_do_contorno():
    assert RO.contorno_de("#E5231B")[1] < RO.CONTORNO_MIN            # 4,59: media 4,48 no filme
    assert RO.contorno_de("#C6F432")[1] > 15 and RO.contorno_de("#F5B84D")[1] > 10


BAIXAS_V8 = {"amostras": 21, "minimo": 4.5, "baixas": [
    {"t": 4.53, "razao": 4.48, "letra": [229, 35, 27], "fundo": [11, 2, 2], "texto": "maravilhoso no fundo da sua casa"},
    {"t": 36.37, "razao": 2.0, "letra": [229, 35, 27], "fundo": [138, 32, 23], "texto": "O tempero aqui é o"}]}


def _edl_v8(paleta=("#C6F432", "#F5B84D", "#E5231B")):
    return {"legendas": {"modelo": "legenda_cinetica", "corChave": "vermelho"},
            "origem": {"paleta_destaque": list(paleta),
                       "texto_rosto": {"destaque": {"paleta": list(paleta), "trechos": [
                           [2.71, 4.605, "#E5231B", "#000000"], [6.624, 8.237, "#C6F432", "#000000"],
                           [36.351, 36.834, "#E5231B", "#000000"]]}}}}


def test_conserto_remonta_o_acougue_sem_pergunta():
    edl = _edl_v8()
    antes = copy.deepcopy(edl)
    notas, motivo = CL.ajustar_contraste(edl, BAIXAS_V8)
    assert motivo is None, motivo
    assert any(CL.NOTA_COR_DESTAQUE in n for n in notas) and all(CL.nota_de_imagem(n) for n in notas)
    assert edl["origem"]["destaque_remontado"] == RO.REGUA_DESTAQUE
    assert edl["origem"]["paleta_destaque"] == antes["origem"]["paleta_destaque"]      # a marca do cliente continua inteira
    assert edl["legendas"] == antes["legendas"]                                        # nada trocado às cegas


def test_conserto_uma_vez_so_sem_laco():
    edl = _edl_v8()
    CL.ajustar_contraste(edl, BAIXAS_V8)
    troca, nota = CL.trocar_cor_fraca(edl, BAIXAS_V8["baixas"])
    assert troca == [] and nota is None


def test_filme_ja_montado_com_a_regua_de_hoje_nao_remonta():
    edl = _edl_v8()
    edl["origem"]["texto_rosto"]["destaque"]["regua"] = RO.REGUA_DESTAQUE
    assert CL.trocar_cor_fraca(edl, BAIXAS_V8["baixas"]) == ([], None)


def test_paleta_so_vermelha_ganha_o_ambar():
    edl = _edl_v8(paleta=("#E5231B",))
    troca, nota = CL.trocar_cor_fraca(edl, BAIXAS_V8["baixas"])
    assert len(troca) == 2 and "âmbar" in nota
    assert edl["origem"]["paleta_destaque"] == ["#E5231B", "#F5B84D"]
    e = RO.escolher_cor_destaque(_fundo_misto(), RO.paleta_destaque(edl))
    assert e["cor"] == "#F5B84D"


def test_cor_fraca_sem_contorno_no_trecho_nao_e_deste_conserto():
    edl = _edl_v8()
    edl["origem"]["texto_rosto"]["destaque"]["trechos"] = [[2.71, 4.605, "#E5231B", None], [36.351, 36.834, "#E5231B", None]]
    assert CL.trocar_cor_fraca(edl, BAIXAS_V8["baixas"]) == ([], None)


def test_letra_branca_nao_e_deste_conserto():
    edl = _edl_v8()
    baixas = [{"t": 4.53, "razao": 2.1, "letra": [250, 250, 250], "fundo": [200, 200, 200], "texto": "x"}]
    assert CL.trocar_cor_fraca(edl, baixas) == ([], None)


def test_relatorio_da_montagem_leva_a_regua():
    rel = RO.decidir_destaque({"legendas": {"modelo": "legenda_cinetica"}}, {}, 1080, 1920)
    assert rel["regua"] == RO.REGUA_DESTAQUE


def test_direcao_remonta_com_a_nota_da_cor():
    import inspect

    from motor.etapas import direcao as D
    assert "NOTA_COR_DESTAQUE" in inspect.getsource(D._conserto_local)


def test_sem_os_trechos_da_montagem_o_conserto_antigo_continua_valendo():
    """A bateria pegou: vermelho SEM contorno em fundo claro (Super Kal v6, filme 1 v36) é do conserto antigo (troca a cor da chave ou
    acrescenta a cor escura), não deste."""
    edl = {"legendas": {"modelo": "legenda_cinetica", "corChave": "vermelho"}, "origem": {}}
    baixas = [{"t": 12.3, "razao": 1.23, "letra": [229, 35, 27], "fundo": [161, 124, 115]}]
    assert CL.trocar_cor_fraca(edl, baixas) == ([], None) and "destaque_remontado" not in edl["origem"]


def test_a_montagem_nao_pula_o_filme_que_o_conserto_mandou_remontar():
    """Revisão de 21/12: `encaixar` pulava («já encaixado») porque a marca não via a paleta nem a régua; a remontagem saía igual."""
    edl = {"formato": {"w": 1080, "h": 1920}, "planos": [], "fontes": [], "legendas": {"modelo": "legenda_cinetica"},
           "origem": {"paleta_destaque": ["#E5231B"]}}
    m0 = RO.marca(edl)
    edl["origem"]["paleta_destaque"] = ["#E5231B", "#F5B84D"]
    assert RO.marca(edl) != m0                                            # a paleta entra na marca
    antiga = RO.hash_obj(RO.ALGO, [], {k: edl["legendas"].get(k) for k in ("modelo", "y", "y_trechos", "palavras")}, [], edl.get("fontes"))
    assert RO.marca({**edl, "origem": {}}) != antiga                      # filme montado com a régua antiga decide a cor de novo


def test_amostra_no_chip_ainda_pede_contorno_quando_a_cor_fraca_tambem_agiu(monkeypatch):
    """Revisão de 21/12: a nota do passo 0 não pode esconder a amostra «com chip na faixa» que ficou sem conserto."""
    monkeypatch.setattr(CL, "tirar_legenda_do_chip", lambda edl, no_chip: [])
    monkeypatch.setattr(CL, "_schema_legenda_aceita", lambda campo: False)
    edl = _edl_v8()
    valor = {"baixas": BAIXAS_V8["baixas"] + [{"t": 20.0, "razao": 2.0, "letra": [250, 250, 250], "fundo": [200, 200, 200], "junto": ["chip"]}]}
    notas, motivo = CL.ajustar_contraste(edl, valor)
    assert any(CL.NOTA_COR_DESTAQUE in n for n in notas) and motivo and "1 amostra" in motivo
