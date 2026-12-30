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


V = lambda p=None, f=None, r=False: {"palavras": p, "fonte": f, "reta": r}      # noqa: E731


@pytest.mark.parametrize("texto,espera", [
    (PEDIDO, V([2, 4], "montserrat_black", True)),
    ("Vídeo do aviso. Legenda: 2 a 4 palavras por bloco, letra sans-serif bold (ex: Montserrat ExtraBold).", V([2, 4], "montserrat_black", True)),
    ("legenda com 3 palavras por vez", V([3, 3])),
    ("legenda uma palavra por vez", V([1, 1])),
    ("quero a legenda com 5 palavras", V([5, 5])),
    ("quero a legenda com no máximo 2 palavras", V([1, 2])),
    ("legenda: não quero mais que 3 palavras por vez", V([1, 3])),
    ("legenda grande, fonte Bebas Neue", V(None, "bebas")),
    ("usa a fonte Anton na legenda", V(None, "anton")),
    ("Legenda grande. Fonte Montserrat.", V(None, "montserrat_black")),
    ("legendas em letra grossa e sem serifa", V(None, None, True)),
    ("No título quero a fonte Bebas, e a legenda em fonte Anton", V(None, "anton")),
    ("o título em fonte Bebas e a legenda em fonte Anton", V(None, "anton")), ("usa a fonte Anton na legenda e a Bebas no título", V(None, "anton")),
])
def test_le_o_que_o_dono_disse_da_legenda(texto, espera):
    assert LEG.ler(texto) == espera


@pytest.mark.parametrize("texto", [
    "", None, "Edita com legenda e música animada", "o Inter ganhou, põe legenda", "um vídeo forte, em 3 blocos, com 4 palavras do dono",
    "legenda bonita, sem fonte bold", "título em negrito: PROMOÇÃO", "legenda com letra cursiva forte", "tira a legenda",
    "Legenda: nada de 1 palavra por vez", "Coloca legenda bonita, letra clara, e uma música forte", "Põe legenda. No título use no máximo 3 palavras",
    "Legenda simples. No título quero a fonte Anton", "Põe legenda. A letra da música fala do Inter", "Legenda simples, no título a fonte Anton, bem grossa",
    "Legendas no vídeo e um cartão com até 2 palavras em cada linha.", "Legenda com a letra destacando a palavra forte da frase.",
    "Legenda normal. Na black friday as letras do preço em destaque.", "Legenda ok. Na letra miúda avisa que o outfit é da loja.",
    "Não quero legenda com 1 palavra por vez, fica cansativo.", "Quero legenda em tudo e o título com letra bold grande.",
    "No cartão, 3 palavras por linha. Põe legenda", "LEGENDAS:\n- em português\n\nTÍTULO:\n- fonte Anton\n- 2 palavras por linha",
])
def test_o_que_nao_e_pedido_de_letra(texto):
    assert LEG.ler(texto) is None


def _projeto(*ajustes, inicial=PEDIDO):
    dados: dict = {}
    PED.registrar(dados, inicial, PED.ler(inicial, inicial=True), de=None, antes=None)
    for k, a in enumerate(ajustes):
        PED.registrar(dados, a, PED.ler(a), de=f"v{k + 1}", antes={})
    return PED.vivos(dados)


def test_o_item_entra_no_pedido():
    its = {i["id"]: i for i in PED.ler(PEDIDO, inicial=True)["itens"]}
    assert its[LEG.ID]["campo"] == "legenda" and its[LEG.ID]["texto"] == "Legenda com 2 a 4 palavras por vez e letra reta e forte (Montserrat)"
    assert PED.legenda_viva(_projeto()) == its[LEG.ID]["valor"] and LEG.ID not in PED.restricoes(_projeto())


@pytest.mark.parametrize("ajuste,vale", [
    ("quero a legenda cursiva", None), ("não gostei, quero outra letra na legenda", None), ("muda o estilo da legenda", None), ("legenda maior", None),
    ("quero a legenda com 5 palavras", V([5, 5], "montserrat_black", True)), ("usa a fonte Anton na legenda", V([2, 4], "anton", False)),
    ("não gostei, quero outra letra", None), ("coloca 5 palavras por bloco", V([5, 5], "montserrat_black", True)), ("usa a fonte Anton", V([2, 4], "anton", False)),
    ("a letra do cartão tem que ser maior", V([2, 4], "montserrat_black", True)),
    ("coloca 5 palavras por bloco na legenda", V([5, 5], "montserrat_black", True)),
    ("muda a letra do título", V([2, 4], "montserrat_black", True)), ("muda a cor da legenda", V([2, 4], "montserrat_black", True)),
    ("a legenda do novo horário está errada", V([2, 4], "montserrat_black", True)), ("troca a palavra Oi na legenda", V([2, 4], "montserrat_black", True)),
    ("tira a legenda do começo", V([2, 4], "montserrat_black", True)), ("nova música", V([2, 4], "montserrat_black", True)),
])
def test_o_ajuste_manda_mais_e_a_conferencia_cobra_o_mesmo(ajuste, vale):
    vivos = _projeto(ajuste)
    assert PED.legenda_viva(vivos, PEDIDO) == vale
    cobrados = [i["valor"] for p in vivos for i in p["itens"] if i["campo"] == "legenda" and i["estado"] != "revogado"]
    assert cobrados == ([vale] if vale else [])              # nunca cobra o que ninguém vai pôr
    antigo = [{"id": "pd1", "texto": PEDIDO, "itens": [], "estado": "aberto", "de": None}, {"id": "pd2", "texto": ajuste, "itens": [], "estado": "aberto", "de": "v1"}]
    assert PED.legenda_viva(antigo, PEDIDO) == vale          # projeto de antes do item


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


@pytest.mark.parametrize("modelo,props,pedido,por", [
    ("legenda", {"fonte": "bebas", "tamanho": 124, "porPagina": 3}, "legenda com 2 palavras por vez", 2),
    ("legenda_cinetica", {"fonte": "lilita"}, "legenda com no máximo 3 palavras por bloco", 3),
    ("legenda_cinema", {}, "legenda com 5 a 6 palavras por bloco", None),
    ("legenda_cinema", {}, "legenda com 2 a 4 palavras por bloco", 3),
])
def test_so_o_tamanho_do_bloco_mantem_o_estilo_do_filme(modelo, props, pedido, por):
    e = _edl(modelo=modelo, acervo={"id": "x", "modelo": modelo, "props": dict(props)})
    v = LEG.ler(pedido)
    assert LEG.aplicar(e, v) and e["legendas"]["modelo"] == modelo and LEG.atende(e, v) is True
    p = e["legendas"]["acervo"]["props"]
    assert p.get("fonte") == props.get("fonte") and p.get("porPagina") == por


def test_no_encarte_o_pedido_so_do_bloco_mantem_a_letra_do_encarte(monkeypatch):
    monkeypatch.setattr(TI, "e_encarte", lambda e: True)
    v = LEG.ler("legenda com 2 a 3 palavras por vez")
    e = _edl(modelo="legenda_cinetica")
    LEG.aplicar(e, v)
    TI.vestir(e)
    p = e["legendas"]["acervo"]["props"]
    assert e["origem"]["letra"]["encarte"] is True and p["fonte"] == "lilita" and p["porPagina"] == 3 and LEG.atende(e, v) is True


def test_sem_pedido_nada_muda():
    antes = _edl()
    assert not LEG.aplicar(antes, None) and antes == _edl()


@pytest.mark.parametrize("item", [
    {"id": "a1", "modelo": "legenda_cinetica", "props": {"fonte": "caveat", "porPagina": 6}},
    {"id": "a1", "modelo": "legenda", "props": {"fonte": "anton", "porPagina": 3}},
])
def test_o_estilo_que_o_diretor_escolhe_no_acervo_nao_passa_por_cima(item):
    e, v = _edl(), LEG.ler(PEDIDO)
    LEG.aplicar(e, v)
    nav = {"legenda": [{**item, "no_filme": True, "provado": True}]}
    DIR.aplicar_no_edl({"linguagem": "comunicado_claro", "acervo": {"legenda": {"id": "a1"}}, "blocos": []}, e, nav=nav)
    assert LEG.atende(e, v) is True and e["legendas"]["acervo"]["props"]["fonte"] == "montserrat_black"
    e = _edl()
    DIR.aplicar_no_edl({"linguagem": "comunicado_claro", "acervo": {"legenda": {"id": "a1"}}, "blocos": []}, e, nav=nav)
    assert e["legendas"]["acervo"]["id"] == "a1"             # sem pedido do dono, o estilo do diretor vale


def test_o_conserto_que_parte_de_outra_legenda_poe_a_do_dono():
    e = _edl(y_trechos=[[0.0, 1.0, 0.5], [2.0, 3.0, 0.6]])
    e["origem"].update(letra={"id": "x"}, texto_rosto={"algo": "tr8", "trechos_escritos": [[0.0, 1.0, 0.5]]})
    feitos = DIR.aplicar_restricoes(e, _projeto())
    assert any("legenda" in f for f in feitos) and LEG.atende(e, LEG.ler(PEDIDO)) is True
    assert "letra" not in e["origem"] and "texto_rosto" not in e["origem"] and e["legendas"]["y_trechos"] == [[2.0, 3.0, 0.6]]
    assert DIR.aplicar_restricoes(e, _projeto()) == []       # a segunda vez não mexe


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


@pytest.mark.parametrize("txt,fora", [
    ("não perca, a costela está por 29,90 o quilo hoje", {0, 1}),
    ("não perca a costela por 29,90 o quilo", {0, 1}),
    ("sem taxa de entrega, pedido mínimo de 30 reais", {0, 1, 2, 3}),
    ("não esquece que a gente vai estar aqui esperando todo mundo", {0, 1}),
    ("não sei se vocês viram a loja nova", {0, 1, 2, 3, 4}),
])
def test_a_sobra_com_preco_longa_ou_longe_do_nao_fica(txt, fora):
    assert S.com_o_resto_da_negacao(_pal(txt), fora) == fora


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
