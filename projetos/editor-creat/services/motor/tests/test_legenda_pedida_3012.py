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
    ("Legendas dinâmicas. Use de 2 a 4 palavras por bloco, com fonte bold.", V([2, 4], None, True)),
    ("Coloca legenda em todo o vídeo. Quero letra bold e no máximo 3 palavras por vez.", V([1, 3], None, True)),
    ("Legendas com destaque nos preços, fonte Montserrat.", V(None, "montserrat_black")),
    ("Legenda com fonte sans-serif bold, ex: Montserrat ExtraBold", V(None, "montserrat_black", True)),
    ("legenda em fonte Montserrat, destaque no preço em amarelo, 3 palavras por vez", V([3, 3], "montserrat_black")),
    ("quero a legenda em Anton", V(None, "anton")), ("usa Bebas na legenda", V(None, "bebas")), ("legenda em Poppins", V(None, "poppins_extra")),
    ("o título em fonte Bebas e a legenda em fonte Anton", V(None, "anton")), ("usa a fonte Anton na legenda e a Bebas no título", V(None, "anton")),
])
def test_le_o_que_o_dono_disse_da_legenda(texto, espera):
    assert LEG.ler(texto) == espera


@pytest.mark.parametrize("texto", [
    "", None, "Edita com legenda e música animada", "o Inter ganhou, põe legenda", "um vídeo forte, em 3 blocos, com 4 palavras do dono",
    "legenda bonita, sem fonte bold", "título em negrito: PROMOÇÃO", "legenda com letra cursiva forte", "tira a legenda",
    "Legenda: nada de 1 palavra por vez", "Coloca legenda bonita, letra clara, e uma música forte", "Põe legenda. No título use no máximo 3 palavras",
    "Legenda simples. No título quero a fonte Anton", "Põe legenda. A letra da música fala do Inter", "Legenda simples, no título a fonte Anton, bem grossa",
    "Sem legenda. Letra bold no aviso.", "Legenda normal. O quadro do final com letra grossa.", "Legenda normal. Na vitrine quero letra grossa.",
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
    ("quero a legenda cursiva", None), ("não gostei, quero outra letra na legenda", None), ("muda o estilo da legenda", None), ("troca a fonte", None), ("deixa a letra da legenda mais fina", None),
    *((a, V([2, 4], "montserrat_black", True)) for a in (
        "não muda a legenda, ficou ótima", "a legenda ficou bonita, só tira o começo", "deixa a legenda maior", "legenda maior", "muda a letra do calendário",
        "a letra do horário está fina", "no calendário usa letra bold", "quero a data com letra cursiva", "sobe a legenda", "a legenda ficou feia no começo",
        "a letra da música é ruim, troca", "não troca a letra", "a legenda ficou com 6 palavras por vez, está errado", "essa letra bold ficou feia",
        "muda a legenda pra cima", "aumenta a letra", "aumenta a letra da legenda", "diminui a fonte da legenda", "faz um ajuste fino", "deixa a letra mais fina",
        "troca essa fonte Anton da legenda", "para de usar Anton na legenda", "troca a legenda que está em Anton", "muda essa legenda com 6 palavras por bloco",
        "diminui as 6 palavras por bloco", "deixa de fazer blocos de 6 palavras", "chega de 6 palavras por bloco", "coloca o pix em letra bold", "a legenda ficou ótima com a letra Anton do título", "quero a legenda mais embaixo", "no aviso usa letra bold",
        "a letra do cardápio em Anton", "muda a legenda onde diz cinco para cinco por dois", "a legenda está atrasada, coloca no tempo certo")),
    *((a, V([1, 3], "montserrat_black", True)) for a in ("a legenda está com 6 palavras por bloco, quero no máximo 3", "deixa a legenda com no máximo 3 palavras")),
    *((a, V([3, 3], "montserrat_black", True)) for a in ("tem 6 palavras por bloco, coloca 3", "muda a legenda de 6 para 3 palavras por bloco", "legenda com 3 palavras por vez",
        "coloca 3 palavras por bloco na legenda pra ficar mais fácil de ler")),
    ("usa menos de 6 palavras por bloco", V([1, 5], "montserrat_black", True)),
    *((a, V([2, 4], "poppins_extra", False)) for a in ("troca a fonte de Montserrat para Poppins", "a legenda veio em Anton, troca pra Poppins", "coloca a legenda na fonte Poppins",
        "troca a Montserrat pela Poppins na legenda", "usa a fonte Poppins", "usa Poppins na legenda pra ficar mais legível", "muda a fonte da legenda, usa Poppins")),
    *((a, V([2, 4], None, True)) for a in ("tira essa letra cursiva", "não quero letra cursiva na legenda")),
    ("quero a legenda em Anton", V([2, 4], "anton", False)),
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
    # (no de Anton e no de letra reta a regra nova leva o que o ajuste disse; o resto do pedido continua)
    cobrados = [i["valor"] for p in vivos for i in p["itens"] if i["campo"] == "legenda" and i["estado"] != "revogado"]
    assert cobrados == ([vale] if vale else [])              # nunca cobra o que ninguém vai pôr
    antigo = [{"id": "pd1", "texto": PEDIDO, "itens": [], "estado": "aberto", "de": None}, {"id": "pd2", "texto": ajuste, "itens": [], "estado": "aberto", "de": "v1"}]
    assert PED.legenda_viva(antigo, PEDIDO) == vale          # projeto de antes do item


@pytest.mark.parametrize("ajuste", ["tira a letra cursiva do pix", "coloca o pix sem letra cursiva", "remove a letra fina do começo", "coloca o whatsapp com letra grossa", "coloca o pix em letra bold", "faz o 5x2 em letra bold", "coloca a contagem em letra grossa",
    "no começo usa letra bold", "usa letra bold na tela final", "quero letra bold", "no calendário usa letra bold", "no aviso usa letra bold", "no convite usa letra bold", "a letra da assinatura em Anton", "essa letra bold ficou feia", "a letra está muito grossa", "quero a data com letra bold", "o título em Anton", "a legenda ficou ótima", "letra da música mais alta"])
def test_ajuste_de_outra_coisa_nao_vira_regra_da_legenda(ajuste):
    dados: dict = {}
    PED.registrar(dados, "faz um vídeo", PED.ler("faz um vídeo", inicial=True), de=None, antes=None)
    PED.registrar(dados, ajuste, PED.ler(ajuste), de="v1", antes={})
    e = _edl(modelo="legenda_cinetica")
    assert PED.legenda_viva(PED.vivos(dados), "faz um vídeo") is None and DIR.aplicar_restricoes(e, PED.vivos(dados)) == [] and e["legendas"]["modelo"] == "legenda_cinetica"


def test_a_regra_revogada_nao_volta_sozinha():
    assert PED.legenda_viva(_projeto("quero a legenda cursiva e troca a música", "troca a música de novo", inicial="legenda em fonte Anton"), "legenda em fonte Anton") is None


def test_filme_da_regua_de_antes_nao_e_cobrado_nem_trocado():
    e = _edl()
    e["origem"] = {}
    antes = copy.deepcopy(e)
    assert LEG.atende(e, LEG.ler(PEDIDO)) is None and DIR.aplicar_restricoes(e, _projeto()) == [] and e["legendas"] == antes["legendas"]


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


# ---------------------------------------------------------------- a letra maior e a zona segura
@pytest.mark.parametrize("y,rosto", [(0.76, None), (0.65, None), (0.70, (330.0, 420.0, 750.0, 1010.0))])
def test_a_legenda_pedida_fica_dentro_da_zona_segura(y, rosto):
    """A Montserrat em duas linhas descia para 0,75 e passava 54 px dos botões do Reels; a conferência barrava o filme pronto."""
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.montagem import texto_caixas as TC
    e = _edl()
    e["legendas"]["palavras"] = [[0.4 * i, 0.4 * i + 0.38, w, 0, 0] for i, w in enumerate("funcionamento extraordinário importante sindicato infelizmente funcionávamos".split() * 2)]
    e["legendas"]["y"] = y
    e["planos"] = [{"id": "P1", "t0": 0.0, "t1": 10.0, "fonte": "C01"}]
    LEG.aplicar(e, LEG.ler(PEDIDO))
    pgs = R._paginas(OV, e, 1080, 1920)
    rostos = {0.4 * k: [rosto] if rosto else [] for k in range(14)}
    novo, trechos = R._decidir_legenda(e, pgs, rostos, [], y, [], 1080, 1920)
    altura = lambda pg: next((yy for a, b, yy in trechos if a <= pg["de"] < b), novo)      # noqa: E731
    assert len(pgs) >= 3
    for pg in pgs:
        pe = max(r[3] for r in TC.posicionar(pg, altura(pg), 1920))
        assert pe <= 1920 - TC.ZONA["base"] + R.TOL_ZONA, (altura(pg), pe)


@pytest.mark.parametrize("w,h,y", [(1080, 1080, 0.76), (1080, 1350, 0.73)])
def test_no_quadrado_e_no_feed_a_legenda_nao_sobe_para_a_boca(w, h, y):
    """A zona que conta é a do formato: com a do 9:16 a legenda que já cabia no 1:1 e no 4:5 subia para cima do rosto."""
    from motor.etapas.montagem import overlay as OV
    e = _edl()
    e["formato"] = {"w": w, "h": h, "fps": 30}
    e["legendas"]["palavras"] = [[0.4 * i, 0.4 * i + 0.38, p, 0, 0] for i, p in enumerate("hoje o posto vai abrir mais cedo para todos".split())]
    e["legendas"]["y"] = y
    e["planos"] = [{"id": "P1", "t0": 0.0, "t1": 10.0, "fonte": "C01"}]
    LEG.aplicar(e, LEG.ler(PEDIDO))
    pgs = R._paginas(OV, e, w, h)
    rostos = {0.4 * k: [(0.30 * w, 0.30 * h, 0.70 * w, 0.52 * h)] for k in range(14)}
    novo, trechos = R._decidir_legenda(e, pgs, rostos, [], y, [], w, h)
    assert len(pgs) >= 2 and novo == y and not trechos


def _telas(texto, chaves=(), marca=None):
    """As telas da legenda pedida para a fala `texto` (0,3 s por palavra)."""
    from motor.etapas.montagem import overlay as OV
    e = _edl()
    e["legendas"]["palavras"] = [[0.3 * i, 0.3 * i + 0.28, w, int(i in chaves), 0] for i, w in enumerate(texto.split())]
    e["planos"] = [{"id": "P1", "t0": 0.0, "t1": 20.0, "fonte": "C01"}]
    if marca:
        e.setdefault("origem", {})["marca"] = {"nome": marca}
    LEG.aplicar(e, LEG.ler(PEDIDO))
    out = []
    for c in OV._camadas_legenda(e):
        for w in c["props"]["palavras"]:
            if w["quebra"] or not out or w is c["props"]["palavras"][0]:
                out.append([])
            out[-1].append(w["p"].strip("*"))
        assert max(map(len, out)) <= c["props"]["porPagina"]      # o kit vira a página sozinho a cada `porPagina`
    return [" ".join(p) for p in out]


def test_o_ne_nao_e_escrito_e_continua_na_fala():
    telas = _telas("podem ficar tranquilos né vamos pedir calma né")
    assert "né" not in " ".join(telas).lower().split()


def test_o_numero_e_o_nome_da_casa_ficam_inteiros():
    telas = _telas("importante falar de 5 por 2 hoje no Grupo Boa Feira em todas as lojas", chaves=(3, 4, 5, 8, 9, 10), marca="Boa Feira")
    assert any("5 por 2" in t for t in telas) and any("Grupo Boa Feira" in t for t in telas), telas
    assert all(len(t.split()) <= 4 for t in telas), telas


def test_a_outra_metade_do_numero_nao_abre_pagina():
    from motor.etapas.montagem import sentido as S
    ws = [(t, 0.3 * i, 0.3 * i + 0.28, False) for i, t in enumerate("falar de 5 por 2".split())]
    assert [S.gruda(ws, k, 0, 5) for k in (3, 4)] == [2, 2]


def test_o_painel_no_quadrado_nao_empurra_a_legenda_para_o_meio():
    """A multa de fugir do painel para baixo usa a zona do formato: no 1:1 a altura 0,76 é segura e não é multada."""
    from motor.etapas.montagem import formatos as FMT, texto_caixas as TC
    pg = {"de": 0.0, "ate": 1.0, "camada": {"modelo": "legenda", "props": {}}, "rects": [(200, 0, 880, 90)], "topo": 0.0, "base": 90.0, "topoZ": 0.0, "baseZ": 1080.0}
    painel = R.CaixaCartao((100, 100, 900, 200))
    painel.quadro = True
    assert TC.posicionar(pg, 0.76, 1080)
    assert R._custo_pagina(pg, 0.76, {}, [(0.0, 1.0, painel)], [], 1080, FMT.zona(1080, 1080)) == 0.0
    assert R._custo_pagina(pg, 0.76, {}, [(0.0, 1.0, painel)], [], 1080) > 0


@pytest.mark.parametrize("pedido,fala", [
    ("legenda com 1 palavra por vez", "parcela sem juros no cartão"),
    ("legenda com 1 palavra por vez", "entrega sem taxa nenhuma"),
    ("legenda com 1 a 2 palavras por bloco", "só na loja do centro"),
    ("legenda com 1 palavra por vez", "R$ 99 o quilo"),
    ("legenda com 2 a 4 palavras por bloco", "não vamos mais abrir sem hora marcada nem só no centro"),
])
def test_a_legenda_pedida_nao_come_palavra_que_muda_o_sentido(pedido, fala):
    from motor.etapas.montagem import overlay as OV
    e = _edl(modelo="legenda")
    e["legendas"]["palavras"] = [[0.2 * i, 0.2 * i + 0.19, w, 0, 0] for i, w in enumerate(fala.split())]
    assert LEG.aplicar(e, LEG.ler(pedido))
    ditas = [w["p"].strip("*") for c in OV._camadas_legenda(e) for w in c["props"]["palavras"]]
    assert ditas == fala.split()


@pytest.mark.parametrize("y,curtas", [(0.65, 1), (0.70, 3), (0.72, 3)])
def test_ficar_na_zona_segura_vem_antes_de_encostar_no_rosto(y, curtas):
    """Rosto grande e uma tela de duas linhas entre telas curtas: descer livrava as curtas do rosto e punha a alta atrás dos botões."""
    def pg(k, alto):
        return {"de": float(k), "ate": k + 0.9, "camada": {"modelo": "legenda", "props": {}}, "rects": [(200.0, 0.0, 880.0, float(alto))],
                "topo": 0.0, "base": float(alto), "topoZ": 0.0, "baseZ": 1920.0}
    pgs = [pg(0, 250)] + [pg(k + 1, 90) for k in range(curtas)]
    e = {"origem": {"cena_hoje": True}, "planos": [{"id": "P1", "t0": 0.0, "t1": 10.0}], "motion": []}
    rostos = {0.5 * k: [(162.0, 384.0, 918.0, 1267.0)] for k in range(20)}
    novo, trechos = R._decidir_legenda(e, pgs, rostos, [], y, [], 1080, 1920)
    assert not R._fora_da_zona(pgs[0], trechos[0][2] if trechos else novo, 1920)


def test_o_plano_vizinho_nao_herda_altura_que_o_tira_da_zona_segura():
    """Alturas a 0,01 uma da outra viravam um trecho só, e a tela alta do segundo plano passava 23 px dos botões."""
    def pg(k, alto):
        return {"de": float(k), "ate": k + 0.9, "camada": {"modelo": "legenda", "props": {}}, "rects": [(200.0, 0.0, 880.0, float(alto))],
                "topo": 0.0, "base": float(alto), "topoZ": 0.0, "baseZ": 1920.0}
    pgs = [pg(0, 212), pg(1, 212), pg(2, 250), pg(3, 250)]
    e = {"origem": {"cena_hoje": True}, "planos": [{"id": "P1", "t0": 0.0, "t1": 2.0}, {"id": "P2", "t0": 2.0, "t1": 4.0}], "motion": []}
    rostos = {0.5 * k: [(162.0, 384.0, 918.0, 1267.0)] for k in range(8)}
    novo, trechos = R._decidir_legenda(e, pgs, rostos, [], 0.60, [], 1080, 1920)
    altura = lambda p: next((yy for a, b, yy in trechos if a <= p["de"] < b), novo)      # noqa: E731
    assert not [p["de"] for p in pgs if R._fora_da_zona(p, altura(p), 1920)], (novo, trechos)
