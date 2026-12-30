"""30/12 (prova real, assistida quadro a quadro): o filme passou em toda conferência e não era o pedido. O título saiu com 34 px, a legenda em
blocos de 6 palavras com letra cursiva, «ABRIR INFELIZMENTE» sozinho ao lado de «FECHADO», e uma imagem de banco por baixo do painel."""
import copy
import types

import pytest
from test_apoio_completo_2312 import VAGO, _dirige, acervo  # noqa: F401
from test_prateleira import casa, pequena  # noqa: F401

from motor import legenda_pedida as LEG
from motor import pedido as PED
from motor.etapas import direcao as DIR
from motor.etapas import resolvedor as RES
from motor.etapas import tipografia as TI
from motor.etapas.montagem import rostos as R
from motor.etapas.montagem import sentido as S

PEDIDO = """1. CORTE:
- Faça um corte seco, com 3 blocos diretos e fonte de luz natural.

4. LEGENDAS (ESTILO RETENÇÃO):
- Gere legendas sincronizadas e dinâmicas (2 a 4 palavras por bloco), centralizadas na zona segura.
- Fonte: Sans-serif moderna e bold (ex: Montserrat ExtraBold ou The Bold Font) em branco com contorno.
- Destaques automáticos nas palavras-chave: "5x2", "SÁBADO", "18h24".
"""


@pytest.mark.parametrize("texto,espera", [
    (PEDIDO, {"palavras": [2, 4], "fonte": "montserrat_black", "reta": True}),
    ("legenda com 3 palavras por vez", {"palavras": [3, 3], "fonte": None, "reta": False}),
    ("quero a legenda com no máximo 2 palavras", {"palavras": [1, 2], "fonte": None, "reta": False}),
    ("legenda grande, fonte Bebas Neue", {"palavras": None, "fonte": "bebas", "reta": False}),
    ("legendas em letra grossa e sem serifa", {"palavras": None, "fonte": None, "reta": True}),
])
def test_le_o_que_o_dono_disse_da_legenda(texto, espera):
    assert LEG.ler(texto) == espera


@pytest.mark.parametrize("texto", [
    "", None, "Edita com legenda e música animada", "o Inter ganhou, põe legenda", "um vídeo forte, em 3 blocos, com 4 palavras do dono",
    "legenda bonita, sem fonte bold", "título em negrito: PROMOÇÃO", "legenda com letra cursiva forte", "tira a legenda",
])
def test_o_que_nao_e_pedido_de_letra(texto):
    assert LEG.ler(texto) is None


def test_o_item_entra_no_pedido_e_so_no_comeco():
    its = {i["id"]: i for i in PED.ler(PEDIDO, inicial=True)["itens"]}
    assert its[LEG.ID]["campo"] == "legenda" and its[LEG.ID]["texto"] == "Legenda com 2 a 4 palavras por vez e letra reta e forte (Montserrat)"
    assert LEG.ID not in {i["id"] for i in PED.ler("legenda com 3 palavras por vez")["itens"]}
    dados: dict = {}
    PED.registrar(dados, PEDIDO, PED.ler(PEDIDO, inicial=True), de=None, antes=None)
    assert PED.legenda_viva(PED.vivos(dados), "") == its[LEG.ID]["valor"] and LEG.ID not in PED.restricoes(PED.vivos(dados))
    PED.registrar(dados, "tira o trecho do começo e muda a cor da legenda", PED.ler("x"), de="v1", antes=None)
    assert PED.legenda_viva(PED.vivos(dados), "")
    PED.registrar(dados, "quero outra letra na legenda", PED.ler("x"), de="v2", antes=None)       # daí em diante quem decide é o ajuste
    assert PED.legenda_viva(PED.vivos(dados), PEDIDO) is None


@pytest.mark.parametrize("ajuste,muda", [
    ("quero outra letra na legenda", True), ("troca a fonte", True), ("muda o estilo da legenda", True), ("legenda maior", True), ("legenda com 5 palavras por vez", True),
    ("muda a cor da legenda", False), ("a legenda do novo horário está errada", False), ("troca a palavra Oi na legenda", False), ("tira a legenda do começo", False),
    ("nova música", False), ("sobe a legenda", False),
])
def test_o_ajuste_que_troca_a_letra_manda_mais(ajuste, muda):
    vivos = [{"id": "pd1", "texto": PEDIDO, "itens": [], "estado": "aberto", "de": None}, {"id": "pd2", "texto": ajuste, "itens": [], "estado": "aberto", "de": "v1"}]
    assert (PED.legenda_viva(vivos, PEDIDO) is None) is muda


def test_projeto_de_antes_sem_o_item_le_o_texto_do_pedido():
    base = DIR.pedido_para_resolver({"texto": PEDIDO}, [{"id": "pd1", "texto": PEDIDO, "itens": [], "estado": "aberto"}])
    assert base["_legenda"]["palavras"] == [2, 4]
    assert "_legenda" not in DIR.pedido_para_resolver({"texto": "faz um vídeo com legenda"}, [])


def _edl(**k):
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 10.0, "motion": [], "origem": {"cena_hoje": True},
            "legendas": {"modelo": "legenda_cinema", "y": 0.65, "palavras": [[0.1 * i, 0.1 * i + 0.09, w, 0, 0] for i, w in enumerate("a gente vai ter novos horários".split())], **k}}


def test_a_legenda_do_dono_vence_a_da_linguagem_e_a_do_encarte():
    v = LEG.ler(PEDIDO)
    e = _edl(acervo={"id": "x", "modelo": "legenda_cinema", "props": {"fonte": "outfit", "corChave": "#FFC629"}})
    assert LEG.atende(e, v) is False and LEG.aplicar(e, v) and LEG.atende(e, v) is True
    e["origem"]["linguagem"] = {"id": "oferta_varejo"}
    e["origem"]["conceito"] = "oferta do mercado"
    TI.vestir(e)
    p = e["legendas"]["acervo"]["props"]
    assert e["legendas"]["modelo"] == "legenda" and p["fonte"] == "montserrat_black" and p["porPagina"] == 3 and e["origem"]["letra"]["fonte"] == "montserrat_black"
    assert LEG.atende(e, v) is True


def test_so_o_tamanho_do_bloco_mantem_a_letra_do_filme():
    e = _edl(modelo="legenda", acervo={"id": "classica-bebas-aviso", "modelo": "legenda", "props": {"fonte": "bebas", "tamanho": 124, "porPagina": 3}})
    assert LEG.aplicar(e, LEG.ler("legenda com 2 palavras por vez"))
    assert e["legendas"]["acervo"]["props"]["fonte"] == "bebas" and e["legendas"]["acervo"]["props"]["porPagina"] == 2
    antes = _edl()
    assert not LEG.aplicar(antes, None) and antes == _edl()


def test_o_resolvedor_poe_a_legenda_do_pedido(acervo, casa):  # noqa: F811
    r = types.SimpleNamespace(_dono_disse=[{"_legenda": LEG.ler(PEDIDO)}, ""], cena_hoje=True, avisos=[])
    e = _edl()
    RES.Resolvedor._telas_do_pedido(r, e)
    assert LEG.atende(e, LEG.ler(PEDIDO)) is True
    r.cena_hoje, e = False, _edl()
    RES.Resolvedor._telas_do_pedido(r, e)
    assert e == _edl()                                      # filme da régua de antes sai igual


# ---------------------------------------------------------------- a frase negada
def _pal(txt, marcas=()):
    return [[0.3 * i, 0.3 * i + 0.28, w, 0, 2 if i in marcas else 0] for i, w in enumerate(txt.split())]


def test_a_sobra_da_frase_negada_sai_junto():
    pal = _pal("feriados não vamos mais abrir infelizmente tá bom De acordo", marcas=(8,))
    assert S.com_o_resto_da_negacao(pal, {0, 1, 2, 3}) == set(range(8))
    assert S.com_o_resto_da_negacao(pal, {0}) == {0}                               # nada negado saiu
    pal = _pal("não é aqui Vamos abrir sábado", marcas=(3,))
    assert S.com_o_resto_da_negacao(pal, {0, 1, 2}) == {0, 1, 2}                   # a frase negada saiu inteira: a outra fica
    pal = _pal("não vamos abrir")
    pal[2][0] += 2.0
    assert S.com_o_resto_da_negacao(pal, {0, 1}) == {0, 1}                         # pausa longa: é outra fala
    assert S.com_o_resto_da_negacao(pal, set()) == set() and S.com_o_resto_da_negacao(pal, {2}) == {2}


# ---------------------------------------------------------------- o título com painel
def test_o_titulo_com_painel_nunca_encolhe_ate_sumir():
    g = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.6, "props": {"linhas": ["COMUNICADO IMPORTANTE", "*ESCALA 5x2*"], "y": 0.3, "maximo": 116,
                                                                             "fonte": "montserrat_black", "placa": True}}
    rostos = {t: [(300.0, 500.0, 780.0, 1000.0)] for t in (0.0, 1.0, 2.0)}
    for placa in (True, False):
        g["props"]["placa"] = placa
        tams = [p["tamanho"] for _, p, _ in R._candidatos_gancho(copy.deepcopy(g), rostos, [], 1080, 1920, False) if p.get("tamanho")]
        assert all(t >= R.PISO_PAINEL for t in tams) if placa else min(tams) < R.PISO_PAINEL


# ---------------------------------------------------------------- a imagem de banco por baixo do painel
def test_a_imagem_de_banco_cede_ao_painel_e_a_do_material_fica():
    plano = lambda i, a, b, f, **k: {"id": i, "bloco": "B1", "t0": a, "t1": b, "fonte": f, "s0": a, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5]], "janela": None, **k}    # noqa: E731
    e = {"voz": [{"id": "v1", "fonte": "C01", "t0": 0.0, "t1": 9.0, "s0": 0.0, "s1": 9.0, "vel": 1.0}],
         "planos": [plano("P1", 0.0, 3.0, "C01"), plano("P2", 3.0, 5.0, "Aabc", origem="apoio"), plano("P3", 5.0, 7.0, "C01"), plano("P4", 7.0, 9.0, "Adef", origem="apoio")],
         "motion": [{"id": "pedido_1", "modelo": "quadro_pedido", "de": 3.5, "ate": 6.0, "props": {"tipo": "coracao"}}], "origem": {}}
    r = types.SimpleNamespace(avisos=[])
    RES.Resolvedor._banco_cede_ao_painel(r, e)
    assert [p["fonte"] for p in e["planos"]] == ["C01", "C01", "C01", "Adef"] and len(r.avisos) == 1
    assert e["planos"][1]["s0"] == pytest.approx(3.0) and "origem" not in e["planos"][1]
