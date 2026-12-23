"""O TEXTO GRANDE E A FALA (23/12, noite): nada dito fica sem letra, nada é escrito duas vezes, a linha quebra pelo sentido, a palavra na tela não
cobre queixo nem letra da cena, e o fecho leva o nome da loja como a fala o diz. Loja, produtos e falas inventados."""
import copy
import json
import pathlib
import shutil
import subprocess

import numpy as np
import pytest

from motor.etapas import texto_tela as TT
from motor.etapas.montagem import lugar_texto as LT
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import sentido as S
from motor.etapas.montagem import texto_caixas as TC

W, H = 1080, 1920
KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"
LOJA = {"dona": "cliente", "slug": "boa-feira", "nome": "Mercado Boa Feira"}


def _pal(txt: str, t0=0.0, passo=0.3, dita=0.28):
    """«palavra» a cada `passo`; «|» abre frase nova; «_» é meio segundo de silêncio."""
    out, t, marca = [], t0, 0
    for x in txt.split():
        if x == "|":
            marca = 2
        elif x == "_":
            t += 0.5
        else:
            out.append([round(t, 3), round(t + dita, 3), x, 0, marca])
            t, marca = t + passo, 0
    return out


def _tela(texto, de, ate, id_="texto_B1_0", **props):
    return {"id": id_, "modelo": "palavra_tela", "de": de, "ate": ate, "props": {"texto": texto, "cor": "vermelho", **props}}


def _edl(pal, motion=(), *, novo=True, efeitos=(), **origem):
    return {"projeto": "p", "formato": {"w": W, "h": H, "fps": 30}, "duracao": pal[-1][1] + 2.0, "fontes": {}, "planos": [], "voz": [], "sfx": [],
            "origem": {"modelo": "anuncio-produto", "linguagem": {"id": "oferta_varejo"}, "marca": dict(LOJA), "conceito": "oferta de carne no mercado",
                       "cena_hoje": True, "montagem_hoje": True, **({"tela_dita": True} if novo else {}), **origem},
            "motion": copy.deepcopy(list(motion)), "efeitos": copy.deepcopy(list(efeitos)),
            "legendas": {"modelo": "legenda_cinetica", "y": 0.67, "leitura": "2212", "palavras": copy.deepcopy(pal)}}


def _escrito(edl) -> str:
    OV.arrumar_palavras(edl)
    return " ".join(w["p"].lstrip("~").lower() for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"])


def _t(pal, palavra, n=0):
    return [w for w in pal if w[2].lower() == palavra][n][0]


# ---------------------------------------------------------------- nada dito fica sem letra
def test_o_texto_grande_so_cala_o_que_ele_escreve_e_a_fala_seguinte_aparece():
    pal = _pal("temos também aqui a maminha de forno que é o corte macio | que rende muito")
    t = _t(pal, "maminha")
    tela = [_tela("MAMINHA DE FORNO", t - 0.1, t + 1.1)]
    velho = _escrito(_edl(pal, tela, novo=False))
    assert "que é" not in velho                               # o defeito: o começo da explicação do produto sumia
    edl = _edl(pal, tela)
    TT.acertar_tempos(edl)
    m = edl["motion"][0]
    assert m["ate"] == pytest.approx(_t(pal, "que"), abs=0.01) and m["ate"] - m["de"] >= TT.MINIMO - 1e-3
    escrito = _escrito(edl)
    assert "que é o corte macio" in escrito and "maminha" not in escrito and "temos também aqui" in escrito
    # e nenhuma página divide a tela com o texto
    for c in OV.camadas_legenda(edl):
        assert c["ate"] <= m["de"] + 1e-3 or c["de"] >= m["ate"] - 1e-3


def test_a_palavra_de_antes_acaba_antes_de_o_texto_entrar_e_o_som_vai_junto():
    pal = _pal("aqui nós temos tempero de churrasco _ venha provar")
    t = _t(pal, "tempero")
    edl = _edl(pal, [_tela("TEMPERO DE CHURRASCO", round(t - 0.1, 3), round(t + 1.1, 3))])
    edl["sfx"] = [{"t": round(t - 0.1, 3), "som": "embaralha", "g": -12}]
    TT.acertar_tempos(edl)
    m = edl["motion"][0]
    assert m["de"] == pytest.approx(_t(pal, "temos") + 0.28, abs=0.01) and edl["sfx"][0]["t"] == m["de"]
    assert "aqui nós temos" in _escrito(edl)


def test_a_ultima_palavra_do_texto_dita_depois_dele_nao_e_escrita_duas_vezes():
    pal = _pal("temos o frango") + _pal("caipira especial muito procurado", 1.2, passo=0.5)
    t = _t(pal, "frango")
    tela = [_tela("FRANGO CAIPIRA ESPECIAL", t - 0.1, t + 0.9)]
    assert "especial" in _escrito(_edl(pal, tela, novo=False))      # o defeito: no texto e na legenda, em seguida
    edl = _edl(pal, tela)
    TT.acertar_tempos(edl)
    assert edl["motion"][0]["ate"] >= _t(pal, "especial") + 0.28
    assert _escrito(edl).split()[-2:] == ["muito", "procurado"] and "especial" not in _escrito(edl)


def test_sem_poder_segurar_o_texto_perde_a_palavra_que_nao_coube():
    pal = _pal("temos o frango") + _pal("caipira especial muito procurado", 1.2, passo=0.5)
    t, e = _t(pal, "frango"), _t(pal, "especial")
    edl = _edl(pal, [_tela("FRANGO CAIPIRA ESPECIAL", t - 0.1, t + 0.9), {"id": "x", "modelo": "cartao_tipo", "de": e - 0.05, "ate": e + 0.1, "props": {}}])
    avs = TT.acertar_tempos(edl)
    assert edl["motion"][0]["props"]["texto"] == "FRANGO CAIPIRA" and any("virou «FRANGO CAIPIRA»" in a for a in avs)


def test_a_pergunta_da_piada_sai_quando_a_resposta_comeca_e_a_frase_de_depois_e_escrita():
    pal = _pal("molho o quê | o vinagrete ou então segura sogra _ é especial pra domingo") + _pal("venha provar", 7.6)
    q, r, d = _t(pal, "molho"), _t(pal, "segura"), _t(pal, "especial")
    ef = [{"id": "ef", "tipo": "texto_objeto", "de": round(r - 0.1, 3), "ate": round(d + 1.6, 3), "texto": "SEGURA SOGRA", "sentido": "sai"}]
    tela = [_tela("MOLHO|O QUÊ?", q, r - 0.1, "pergunta_B1", y=0.66)]
    piada = {"piada": {"efeito": "ef"}}
    velho = _escrito(_edl(pal, tela, novo=False, efeitos=ef, **piada))
    assert "vinagrete" not in velho and "especial" not in velho
    edl = _edl(pal, tela, efeitos=ef, **piada)
    assert TT.acertar_tempos(edl) == []
    assert edl["motion"][0]["ate"] == pytest.approx(_t(pal, "vinagrete") - 0.3, abs=0.02)
    e = edl["efeitos"][0]
    assert e["ate"] < ef[0]["ate"] and e["ate"] - e["de"] >= TT.PIADA_MIN
    escrito = _escrito(edl)
    assert "o vinagrete ou então" in escrito and "é especial pra domingo" in escrito and "sogra" not in escrito


def test_a_frase_colada_na_resposta_nao_apaga_a_piada_e_vira_aviso():
    pal = _pal("segura sogra | é especial pra domingo | venha provar hoje")
    ef = [{"id": "ef", "tipo": "texto_objeto", "de": 0.0, "ate": 2.6, "texto": "SEGURA SOGRA", "sentido": "sai"}]
    edl = _edl(pal, efeitos=ef, piada={"efeito": "ef"})
    avs = TT.acertar_tempos(edl)
    assert edl["efeitos"][0]["ate"] - edl["efeitos"][0]["de"] >= TT.PIADA_MIN and (avs or edl["efeitos"][0]["ate"] < 2.6)


def test_preco_e_nome_de_oferta_continuam_valendo_como_cartao():
    pal = _pal("o tomate está por dez reais o quilo | aproveite muito")
    edl = _edl(pal, [_tela("R$ 9,99", 0.9, 2.0, "preco_1"), _tela("TOMATE", 0.2, 0.9, "oferta_1")])
    assert OV.textos_grandes(edl) == [] and len(OV.cartoes_da_legenda(edl)) == 2


def test_filme_de_antes_sai_igual():
    pal = _pal("temos também aqui a maminha de forno que é o corte macio | que rende muito")
    t = _t(pal, "maminha")
    e = _edl(pal, [_tela("MAMINHA DE FORNO", t - 0.1, t + 1.1)], novo=False)
    assert not OV.tela_dita(e) and OV.cartoes_da_legenda(e) == [(t - 0.1, t + 1.1)]
    OV.arrumar_palavras(e)
    assert all(c["props"]["semSolta"] is True for c in OV.camadas_legenda(e))
    so_marca = _edl(pal, novo=True)
    so_marca["origem"].pop("montagem_hoje")
    assert not OV.tela_dita(so_marca)


def test_o_que_ainda_fica_sem_letra_vira_aviso_com_o_tempo():
    pal = _pal("temos carne fresca hoje | aqui na loja nova da rua | venha provar")
    assert OV.fala_sem_letra(_edl(pal)) == []
    # o cartão de tela cheia cobre a frase inteira: ninguém escreve
    e = _edl(pal, [{"id": "c", "modelo": "cartao_tipo", "de": _t(pal, "aqui") - 0.05, "ate": _t(pal, "venha") - 0.05, "props": {"partes": ["X"]}}])
    (a, b, t), = OV.fala_sem_letra(e)
    assert t.endswith("aqui na loja nova da rua") and _t(pal, "fresca") < a <= _t(pal, "aqui") < b


def test_a_conferencia_so_espera_na_legenda_o_que_ela_desenha():
    from motor.etapas.qa import olho_ia as OL
    pal = _pal("a banda tocou até o sol nascer na praia | foi lindo demais", 0.9)
    e = _edl(pal, [_tela("UMA NOITE PRA SEMPRE", 1.5, 2.7)])
    desenha = " ".join(w["p"].lstrip("~").lower() for c in OV.camadas_legenda(copy.deepcopy(e)) for w in c["props"]["palavras"]).split()
    espera = " ".join(x for _, _, x in OL._frases_legenda(e)).lower().split()
    assert set(espera) <= set(desenha) and "tocou" not in espera and "lindo" in espera
    q = next(x for x in OL.pontos_de_risco(e) if x["esperado"] and "UMA NOITE" in x["esperado"])
    assert "legenda" not in q["esperado"]
    # a palavra dita sob o texto e escrita quando ele sai é esperada na hora em que aparece
    pal = _pal("temos a maminha de forno que é o corte macio | que rende muito")
    m = _t(pal, "maminha")
    e = _edl(pal, [_tela("MAMINHA DE FORNO", m - 0.1, _t(pal, "corte") - 0.02)])
    a = min(a for a, _, x in OL._frases_legenda(e) if "corte" in x)
    assert a >= e["motion"][0]["ate"] - 1e-3


def test_a_palavra_de_antes_do_texto_grande_nao_pisca():
    pal = [[0.2, 0.5, "olha", 0, 0], [0.5, 0.8, "só", 0, 0], [0.8, 1.1, "isso", 0, 0], [2.2, 2.33, "barba", 0, 3], [2.33, 2.7, "alinhada", 0, 0], [2.7, 3.1, "sempre", 0, 0],
           [3.9, 4.2, "venha", 0, 3], [4.2, 4.5, "provar", 0, 0]]
    e = _edl(pal, [_tela("ALINHADA SEMPRE", 2.23, 3.4)])
    e["sfx"] = [{"t": 2.23, "som": "embaralha", "g": -12}]
    dura = lambda x: [c["ate"] - c["de"] for c in OV.camadas_legenda(copy.deepcopy(x)) if any("barba" in w["p"].lower() for w in c["props"]["palavras"])]      # noqa: E731
    so_tempo = copy.deepcopy(e)
    so_tempo["origem"]["tela_dita"] = True
    TT.acertar_tempos(so_tempo)
    assert dura(so_tempo) and dura(so_tempo)[0] < 0.25         # o defeito: piscava
    TT.no_edl(e)
    m = e["motion"][0]
    assert dura(e)[0] >= TT.PISCA_S - 0.01 and m["ate"] - m["de"] >= TT.MINIMO and e["sfx"][0]["t"] == m["de"] <= 2.33 + TT.ATRASA_S


# ---------------------------------------------------------------- o texto diz o que a fala diz
def test_texto_que_ninguem_diz_vira_o_trecho_dito_ou_desce_para_a_etiqueta():
    pal = _pal("fica show | bota pra grelhar e fica pronto")
    de = _t(pal, "bota") - 0.1
    assert TT.fala_do_texto("DIRETO NA CHAMA", "bota pra grelhar", pal, de) == "BOTA PRA GRELHAR"
    assert TT.fala_do_texto("BOTA PRA GRELHAR", "bota pra grelhar", pal, de) is None
    assert TT.fala_do_texto("DIRETO NA CHAMA", "bota", pal, de) == ""          # uma palavra só não é frase
    assert TT.fala_do_texto("DIRETO NA CHAMA", "outra coisa", pal, de) == ""
    # o pedaço que não se entende sozinho não vai para a tela
    assert TT.fala_do_texto("DIRETO NA CHAMA", "quando eu", _pal("quando eu chego em casa cansado"), 0.0) == ""
    assert TT.fala_do_texto("DIRETO NA CHAMA", "a carne fica", _pal("a carne fica macia demais na brasa"), 0.0) == ""
    # metade dita (com o diminutivo da fala), ou sem fala embaixo que faça falta, fica como a direção escreveu
    assert TT.fala_do_texto("DIRETO NA CHAMA", None, _pal("vem _ _ _ _ _ bota pra grelhar"), 0.0) is None
    assert TT.fala_do_texto("SAL NA GRELHA", "salzinho grosso", _pal("eu iria de salzinho grosso"), 0.8) is None


@pytest.mark.parametrize("texto,na,fala,fica", [
    ("3 CORTES POR 50", "leva três cortes", "leva três cortes por cinquenta reais", None),          # o número dito por extenso é o mesmo
    ("20% OFF", "vinte por cento", "tudo com vinte por cento de desconto hoje", None),
    ("2 CAIXAS", "duas caixas", "leva duas caixas de morango fresco", None),
    ("LEVE 3 PAGUE 2", "leva três", "leva três bandejas de carne moída fresca", ""),
    ("40% NA MAMINHA", "maminha maturada", "essa maminha maturada tem desconto grande", ""),
    ("SÁBADO, 28/12, 9H", "nesse sábado", "nesse sábado tem festa na loja inteira", ""),
    ("ENTREGA GRÁTIS", "chega na sua", "chega na sua casa rapidinho e quentinho", ""),
    ("SÓ HOJE", "corre pra loja", "corre pra loja que acaba tudo rapidinho", ""),
    ("SEM TAXA", "chega na sua", "chega na sua casa rapidinho e quentinho", ""),
    ("RUA DAS FLORES", "vem visitar", "vem visitar nossa casa nova bonita", ""),
    ("FRALDINHA", "essa aqui", "essa aqui fica macia demais na brasa", ""),
    ("LEVE TRÊS PAGUE DOIS", "essa aqui", "essa aqui fica macia demais na brasa", "")])
def test_oferta_data_e_condicao_nunca_viram_um_pedaco_de_fala(texto, na, fala, fica):
    assert TT.fala_do_texto(texto, na, _pal(fala), 0.0) == fica


def test_o_texto_que_o_dono_escreveu_fica_e_o_de_filme_que_nao_vende_desce_inteiro():
    pal = _pal("bota pra grelhar e fica pronto na hora")
    f = lambda **k: TT.fala_do_texto("DIRETO NA CHAMA", "bota pra grelhar", pal, 0.0, **k)      # noqa: E731
    assert f() == "BOTA PRA GRELHAR"
    assert f(pedido="Escreve na tela «direto na chama», por favor") is None and f(troca=False) == ""
    assert f(pedido="quero a chama aparecendo") == "BOTA PRA GRELHAR"
    assert TT.fala_do_texto("CHAMA DO SOL", "bota pra grelhar", pal, 0.0, nomes=("Casa do Sol",)) == ""


# ---------------------------------------------------------------- o nome da loja
def test_o_fecho_leva_o_nome_da_loja_como_a_fala_diz():
    pal = _pal("aqui no Novo Mercado Azul você acha _ só no Novo Mercado Azul")
    assert TT.nome_completo_dito(pal, "Mercado Azul") == ("Novo Mercado Azul", 2)
    assert TT.genero_do_nome(pal, "Novo Mercado Azul") == "m"
    f = lambda t, pedido="", g="m": TT.com_nome_completo(t, "Mercado Azul", "Novo Mercado Azul", pedido, g)      # noqa: E731
    assert f("PASSE NO AÇOUGUE DO MERCADO AZUL") == ("PASSE NO AÇOUGUE DO NOVO MERCADO AZUL", False)
    assert f("SÓ NO NOVO MERCADO AZUL") == ("SÓ NO NOVO MERCADO AZUL", False)
    # o texto que o dono ditou no pedido fica
    assert f("PASSE NO MERCADO AZUL", "fecha com: passe no Mercado Azul, por favor") == ("PASSE NO MERCADO AZUL", False)
    # sem o artigo na fala ninguém sabe se é «no» ou «na»: fica, com aviso
    assert f("PASSE NO MERCADO AZUL", g=None) == ("PASSE NO MERCADO AZUL", True)
    # dito uma vez pelo nome curto, ou com outra palavra antes, o cadastro manda
    assert TT.nome_completo_dito(_pal("no Novo Mercado Azul _ no Mercado Azul"), "Mercado Azul") == (None, 2)
    assert TT.nome_completo_dito(_pal("no Novo Mercado Azul _ hoje Grande Mercado Azul"), "Mercado Azul")[0] is None
    assert TT.nome_completo_dito(_pal("venha no Mercado Azul _ Você Mercado Azul"), "Mercado Azul")[0] is None


def test_o_nome_completo_nao_entra_em_perfil_site_nem_palavra_comum_e_leva_o_artigo_dele():
    pal = _pal("aqui na Barbearia Bom Corte você relaxa _ só na Barbearia Bom Corte")
    assert TT.nome_completo_dito(pal, "Bom Corte") == ("Barbearia Bom Corte", 2) and TT.genero_do_nome(pal, "Barbearia Bom Corte") == "f"
    f = lambda t: TT.com_nome_completo(t, "Bom Corte", "Barbearia Bom Corte", "", "f")      # noqa: E731
    assert f("CORTE NO BOM CORTE") == ("CORTE NA BARBEARIA BOM CORTE", False) and f("Agende pelo Bom Corte")[0] == "Agende pela Barbearia Bom Corte"
    assert f("O FIM DE UM BOM CORTE") == ("O FIM DE UM BOM CORTE", False)
    # nome de uma palavra só: pode ser a palavra comum, então só avisa; e perfil e site nunca mudam nem avisam
    um = lambda t: TT.com_nome_completo(t, "Navalha", "Barbearia Navalha", "", "f")      # noqa: E731
    assert um("ACABAMENTO NA NAVALHA") == ("ACABAMENTO NA NAVALHA", True)
    for t in ("SIGA @navalha", "SIGA NO @navalha", "AGENDE EM navalha.com.br", "AGENDE NO navalha.com.br", "FIO DE NAVALHA", "#navalha"):
        assert um(t) == (t, False)
    dois = lambda t: TT.com_nome_completo(t, "bom corte", "Barbearia bom corte", "", "f")      # noqa: E731
    assert dois("VEJA NO bom corte.com.br")[0] == "VEJA NO bom corte.com.br"


# ---------------------------------------------------------------- como se escreve
def test_a_forma_falada_vira_a_escrita_no_texto_e_o_nome_proprio_fica():
    pal = _pal("bota pra assar | bota mais um poucozinho de sal de parrilla | ó aqui botar uma cebola do lado")
    e = _edl(pal, [_tela("SAL DE PARRILLA", 90, 91)])
    notas = OV.arrumar_palavras(e)
    txt = " ".join(w[2] for w in e["legendas"]["palavras"])
    assert "um pouquinho de sal de parrilha" in txt and "ó aqui bota uma cebola" in txt and any("o áudio não muda" in n for n in notas)
    assert e["motion"][0]["props"]["texto"] == "SAL DE PARRILHA"
    assert [w[:2] for w in e["legendas"]["palavras"]] == [w[:2] for w in pal]
    antes = json.dumps(e, sort_keys=True)
    OV.arrumar_palavras(e)
    assert json.dumps(e, sort_keys=True) == antes
    velho = _edl(pal, novo=False)
    OV.arrumar_palavras(velho)
    assert "poucozinho" in str(velho["legendas"]) and "botar" in str(velho["legendas"])
    # a casa que se chama assim não muda de nome
    casa = _edl(_pal("aqui no La Parrilla tem carne"), [_tela("LA PARRILLA", 90, 91)])
    OV.arrumar_palavras(casa)
    assert "Parrilla" in str(casa["legendas"]) and casa["motion"][0]["props"]["texto"].replace("|", " ") == "LA PARRILLA"


@pytest.mark.parametrize("fala", ["bota sal | ó você vai botar uma cebola", "bota sal | ó pra botar uma cebola", "ó aqui botar uma cebola do lado",
                                  "bota sal | eu gosto de aqui botar uma cebola", "bota sal | o segredo é botar uma cebola",
                                  "você compra pelo celular | aqui comprar é fácil demais", "todo mundo trabalha junto | ó aqui trabalhar é alegria",
                                  "ela trabalha | agora trabalhar com isso é bom", "a gente janta | aí jantar fora é caro", "ela casa hoje | então casar é um sonho",
                                  "ele malha | agora malhar cedo muda tudo", "olha só | então olhar de perto ajuda", "compra logo | ó aqui comprar um carro é fácil",
                                  "compra logo | ó aqui comprar um carro na loja ajuda muito", "compra logo | olha comprar uma casa _ é um sonho",
                                  "compra logo | ó aqui comprar um carro fazer um seguro é fácil",
                                  "bota sal | aqui botar uma cebola do lado"])
def test_infinitivo_de_verdade_fica(fala):
    assert OV.infinitivo_solto(_pal(fala)) == {}


@pytest.mark.parametrize("fala", ["bota pra assar | ó aqui botar uma cebola do lado", "bota pra assar | olha botar um limão no peixe também",
                                  "bota pra assar | ó aqui botar uma cebola do lado fazer um molho | é uma opção boa"])
def test_a_ordem_dita_no_infinitivo_e_escrita_como_ordem(fala):
    assert list(OV.infinitivo_solto(_pal(fala)).values()) == ["bota"]
    # sem marca nenhuma, a maiúscula depois da pausa abre a frase; sem ela, o «é» é o verbo e o infinitivo fica
    for e, sai in (("É", ["bota"]), ("é", [])):
        assert list(OV.infinitivo_solto(_pal("bota pra assar | ó aqui botar uma cebola") + _pal(f"{e} uma opção", 2.7)).values()) == sai


# ---------------------------------------------------------------- a linha quebra pelo sentido
def _linhas_da_tela(texto, **p):
    props = {"texto": texto, "letra": "x", "fonte": "lilita", "realce": "tudo", "contorno": "#10223E", **p}
    return [r[2] - r[0] for r in TC.linhas_palavra_tela(props)]


def test_a_preposicao_desce_com_o_nome_na_palavra_na_tela():
    antes, hoje = _linhas_da_tela("SAL DE ESPECIARIA"), _linhas_da_tela("SAL DE ESPECIARIA", semSolta=2)
    assert len(antes) == len(hoje) == 2 and hoje[0] < 0.6 * hoje[1] and antes[0] > hoje[0]      # «SAL» em cima, «DE ESPECIARIA» embaixo


def test_a_preposicao_nao_fecha_a_linha_da_legenda_quando_ha_outro_corte():
    t = "aquela ceia de natal".split()
    mede = lambda a, b: sum(len(x) for x in t[a:b]) + (b - a - 1)      # noqa: E731
    assert S.linhas(t, mede, 14)[0] == [0, 3] or S.linhas(t, mede, 14)[0] == [0, 2]
    assert S.linhas(t, mede, 14, True) == [[0, 2], [2, 4]]
    # nunca à custa de uma linha a mais
    assert len(S.linhas(t, mede, 14, True)) == len(S.linhas(t, mede, 14))


def test_o_kit_quebra_no_mesmo_lugar_que_o_motor(tmp_path):
    if not shutil.which("node"):
        pytest.skip("sem node")
    casos = [t.split() for t in ("aquela ceia de natal", "um pouco de sal na carne de sol", "que é o Coxão Duro", "bota uma batata do lado da carne")]
    arq = tmp_path / "x.mjs"
    arq.write_text(f"import {{ linhas }} from '{(KIT / 'kit' / 'sentido.js').as_uri()}';\n"
                   f"const c = {json.dumps(casos)};\nconst out = [];\n"
                   "for (const t of c) for (const larg of [10, 14, 18]) for (const f of [false, true]) {\n"
                   "  const mede = (a, b) => t.slice(a, b).reduce((s, x) => s + x.length, 0) + (b - a - 1);\n"
                   "  out.push(linhas(t.map((x) => ({ t: x })), mede, larg, f)); }\nconsole.log(JSON.stringify(out));", encoding="utf-8")
    r = subprocess.run(["node", str(arq)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
    meus = [S.linhas(t, lambda a, b, t=t: sum(len(x) for x in t[a:b]) + (b - a - 1), larg, f) for t in casos for larg in (10, 14, 18) for f in (False, True)]
    assert json.loads(r.stdout) == meus


# ---------------------------------------------------------------- fora do queixo e da letra da cena
def _placa(texto_y: int) -> np.ndarray:
    import cv2
    q = np.full((960, 540, 3), (40, 30, 180), np.uint8)      # tecido liso, com o nome bordado
    cv2.putText(q, "MERCADO", (190, texto_y), cv2.FONT_HERSHEY_DUPLEX, 1.0, (250, 250, 250), 2, cv2.LINE_AA)
    return q


def test_acha_a_letra_da_cena_e_nao_ve_letra_em_tecido_liso_nem_em_grade():
    achou = LT.letra_na_cena(_placa(600), W, H)
    assert len(achou) == 1 and 1100 < achou[0][1] < 1210 and achou[0][0] < 400 < achou[0][2]
    liso = np.full((960, 540, 3), 120, np.uint8)
    assert LT.letra_na_cena(liso, W, H) == []
    ruido = np.random.default_rng(3).integers(0, 255, (960, 540, 3), np.uint8)
    assert LT.letra_na_cena(ruido, W, H) == []


def _com_tela(**props):
    pal = _pal("temos carnes selecionadas pra você | venha provar hoje")
    e = _edl(pal, [_tela("CARNES|SELECIONADAS", 0.3, 1.5, letra="x", fonte="lilita", realce=0, corContorno="#10223E", **props)])
    e["planos"] = [{"id": "P1", "t0": 0.0, "t1": 9.0, "fonte": "A", "s0": 0.0}]
    e["sfx"] = [{"t": 0.3, "som": "embaralha"}]
    return e


def test_a_palavra_na_tela_encolhe_ou_espera_para_sair_do_queixo():
    e = _com_tela()
    topo = TC.linhas_palavra_tela({**e["motion"][0]["props"], "contorno": "#10223E"})[0][1]
    alto, baixo = (400.0, 700.0, 680.0, topo - 60), (400.0, 760.0, 680.0, topo + 30)
    # cabeça baixa a vida toda do texto: a letra diminui um pouco e fica livre
    mud, avs = LT.por_no_lugar(e, {t: [baixo] for t in (0.32, 0.6, 1.0, 1.4)}, {}, W, H)
    m = e["motion"][0]
    assert mud and not avs and LT.ALTURA_MIN <= m["props"]["altura"] < 0.09 and m["de"] == 0.3
    assert LT._pisa({**m["props"], "contorno": "#10223E"}, m["de"], m["ate"], {0.5: [baixo]}, {}, W, H)[0] <= 0.004
    # só no comecinho, e fundo demais para o tamanho resolver: o texto espera, com o som dele
    e = _com_tela()
    fundo = (400.0, 760.0, 680.0, topo + 260)
    mud, avs = LT.por_no_lugar(e, {0.32: [fundo], 0.44: [fundo], 0.56: [alto], 0.9: [alto], 1.4: [alto]}, {}, W, H)
    assert mud[0]["espera"] == pytest.approx(0.2) and e["motion"][0]["de"] == 0.5 and e["sfx"][0]["t"] == 0.5 and not avs
    # sem lugar nenhum: fica, com aviso (quem segura o filme é a conferência)
    e = _com_tela()
    _mud, avs = LT.por_no_lugar(e, {t: [(100.0, 400.0, 1000.0, 1700.0)] for t in (0.32, 0.8, 1.3, 1.7)}, {}, W, H)
    assert any("em cima do rosto" in a or "de cima do rosto" in a for a in avs)


@pytest.mark.parametrize("rosto,desceu,como", [((250, 250, 850, 760), True, "peito"), ((250, 250, 850, 760), False, "saiu"), ((60, 250, 960, 1200), True, "avisa")])
def test_a_oferta_que_desceu_para_a_etiqueta_procura_lugar_antes_de_sair(rosto, desceu, como):
    e = _edl(_pal("leva três bandejas de carne moída fresca"), [{"id": "r", "modelo": "rotulo", "de": 0.2, "ate": 2.4,
                                                                "props": {"titulo": "LEVE 3 PAGUE 2", "x": 60, "y": 330, "tam": 56, "fonte": "barlow_cond_black"}}],
             **({"texto_desceu": ["r"]} if desceu else {}))
    RO.tirar_rotulo_do_rosto(e, {0.3: [rosto], 1.5: [rosto]}, W, H)
    if como == "peito":
        c = TC.caixa_rotulo(e["motion"][0]["props"], W)
        assert c[1] > rosto[3] and c[3] < 0.6 * H
    else:
        assert not e["motion"] and any("LEVE 3 PAGUE 2" in a for a in e["origem"].get("avisos") or []) is (como == "avisa")


def test_a_palavra_na_tela_sai_de_cima_do_nome_que_a_cena_mostra():
    e = _com_tela()
    topo = TC.linhas_palavra_tela({**e["motion"][0]["props"], "contorno": "#10223E"})[0][1]
    marca = (450.0, topo - 20, 650.0, topo + 40)
    mud, _ = LT.por_no_lugar(e, {}, {0.32: [marca], 0.6: [marca], 1.0: [marca], 1.4: [marca]}, W, H)
    assert mud and mud[0]["como"] == "saiu de cima da letra da cena"
    limpo = _com_tela()
    antes = json.dumps(limpo, sort_keys=True)
    assert LT.por_no_lugar(limpo, {0.5: [(400.0, 300.0, 680.0, 700.0)]}, {0.5: [(100.0, 200.0, 300.0, 260.0)]}, W, H) == ([], [])
    assert json.dumps(limpo, sort_keys=True) == antes


class _SemRosto:
    nome = "falso"

    def detectar(self, bgr):
        return []


def test_o_titulo_segura_a_tela_ate_o_texto_grande():
    def filme(novo):
        pal = _pal("pra você que procura", 0.1, passo=0.5) + _pal("algumas carnes selecionadas pra você | venha provar hoje", 2.35, passo=0.45)
        e = _edl(pal, [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["CARNE BOA?", "*AQUI TEM*"], "y": 0.58}},
                       _tela("CARNES|SELECIONADAS", 2.8, 3.8)], novo=novo)
        e["planos"] = [{"id": "P1", "t0": 0.0, "t1": e["duracao"], "fonte": "A", "s0": 0.0}]
        e["fontes"] = {"A": {}}
        RO.encaixar(e, None, None, detector=_SemRosto(), ler=lambda fid, s: np.full((960, 540, 3), 90, np.uint8), atras_possivel=False)
        return e
    assert filme(False)["motion"][0]["ate"] == 2.3
    e = filme(True)
    assert e["motion"][0]["ate"] == 2.8
    assert "algumas" in [w[2] for w in e["origem"]["palavras_do_titulo"]["palavras"]]


# ---------------------------------------------------------------- a conferência
def test_a_conferencia_ve_a_palavra_na_tela_no_queixo():
    from types import SimpleNamespace

    from motor.etapas.qa import legenda_sobre_rosto as Q

    class Det:
        def __init__(self, *a):
            pass

        def detectar(self, q):
            return [(0.35, 0.40, 0.30, 0.20, 0.99)]
    a = np.zeros((H, W), bool)
    a[int(0.575 * H):int(0.70 * H), 100:900] = True           # as letras no queixo, abaixo da boca
    q = np.zeros((960, 540, 3), np.uint8)
    e = _edl(_pal("temos carnes selecionadas"), [_tela("CARNES", 0.0, 2.0)])
    achado = Q._achados_no_quadro(Det(), q, a, SimpleNamespace(W=W, H=H, edl=e), 1.0)
    assert achado and achado[0]["texto"] == "texto_B1_0" and "rosto" not in achado[0]
    e["origem"].pop("tela_dita")
    assert Q._achados_no_quadro(Det(), q, a, SimpleNamespace(W=W, H=H, edl=e), 1.0) == []


def test_o_resolvedor_marca_a_regua_so_no_filme_novo():
    e = _edl(_pal("temos carnes selecionadas pra você"), [_tela("CARNES SELECIONADAS", 0.2, 1.4)], novo=False)
    TT.no_edl(e)
    assert OV.tela_dita(e) and e["motion"][0]["props"]["semSolta"] == 2


def test_o_chromium_desenha_a_palavra_na_tela_onde_o_motor_mediu():
    from test_tipografia_medida import ERRO_MAX, _comp, _kit, _uniao
    pal = _pal("temos aquela ceia de natal com sal de especiaria e coxão duro")
    base = {"letra": "varejo-forte", "fonte": "lilita", "corContorno": "#10223E", "contorno": "#10223E", "corTexto": "#FFFFFF", "cor": "#FDBD02", "semSolta": 2}
    e = _edl(pal, [_tela("SAL DE ESPECIARIA", 10.0, 11.4, "a", realce="tudo", **base), _tela("CARNES|SELECIONADAS", 12.0, 13.4, "b", realce=0, altura=0.045, **base)])
    leg = OV.camadas_legenda({**e, "duracao": 20.0, "motion": []})
    assert all(c["props"]["semSolta"] == 2 for c in leg)
    out = _kit({"comp": _comp([*leg, *e["motion"]], 20), "tempos": [[round(c["ate"] - 0.05, 3), f'[data-id="{c["id"]}"] .mk-leg'] for c in leg]
                + [[m["de"] + 0.9, f'[data-id="{m["id"]}"] .mk-pt-linha'] for m in e["motion"]]})["quadros"]
    for c, q in zip(leg, out):
        (pg,), r = TC.layout_legenda(c), _uniao(q)
        p = _uniao(TC.posicionar(pg, c["props"]["y"]))
        assert len(q) == len(pg["rects"]) and abs(p[1] - r[1]) <= 6 and abs(p[3] - r[3]) <= 6, (p, r)
    for m, q in zip(e["motion"], out[len(leg):]):
        ps = TC.linhas_palavra_tela(m["props"])
        assert len(q) == len(ps) == 2
        for a, b in zip(ps, sorted(q, key=lambda r: r[1])):
            assert abs((a[2] - a[0]) / (b[2] - b[0]) - 1) <= 2 * ERRO_MAX and abs(a[1] - b[1]) <= 10 and abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2) <= 8, (a, b)


# ---------------------------------------------------------------- pelo resolvedor inteiro
def _pelo_resolvedor(hoje: bool, mexe=None, falas=None, pedido="reel do Mercado Azul", nome="Mercado Azul", cliente="mercado-azul"):
    from b_sintetico import TRILHAS, analise, direcao

    from motor.etapas import catalogo
    from motor.etapas import resolvedor as R
    from motor.memoria.loja import Loja
    f = {"de": None, "ate": None, "corrigir": None, "imagem": "falante"}
    falas = falas or [(2.0, "aqui no Novo Mercado Azul tem carne para o seu churrasco"), (8.0, "coloca pra grelhar com calma e fica pronto na hora"), (14.0, "vem no Novo Mercado Azul")]
    clipe = analise(aid="a001", nome="20261118_101000.mov", falas=falas, dur=30.0)
    cat, _ = catalogo.montar([clipe], {"texto": "reel do Mercado Azul"}, "p_t")
    d = copy.deepcopy(direcao())
    d.update(tipo_video="anuncio", modelo="anuncio-produto", gancho={"texto_tela": ["TEM CARNE BOA?"]}, duracao_alvo=14, vel_fala=1.0)
    bl = lambda i, func, texto: {"id": f"B{i}", "funcao": func, "intensidade": 3, "falas": [{"id": f"F01.{i}", **f}], "cobertura": [], "texto_tela": texto, "chips": [], "saida": "corte_batida"}      # noqa: E731
    d["blocos"] = [bl(1, "gancho", []), bl(2, "prova", [{"texto": "DIRETO NA CHAMA", "na_palavra": "coloca pra grelhar"}]), bl(3, "convite", [])]
    d["blocos"][1]["grafismo"] = "palavra_tela"
    d["trilha"].update(drop_em=None, cala=[])
    d["fecho"] = {"cta": "PASSE NO AÇOUGUE DO MERCADO AZUL", "apoio": None, "arroba": None, "logo_cliente": "mercado-azul"}
    d["tipografia"] = {"par": "acougue_de_bairro"}
    d["linguagem"] = "bastidor_vivo"
    if mexe:
        mexe(d)
    loja = Loja()

    def existe(slug):
        return True
    existe.chave_logo = lambda slug: f"marcas/{slug}/logo.svg"
    existe.listar = lambda: [{"slug": "mercado-azul", "nome": nome}]
    existe.ficha = lambda slug: {"slug": "mercado-azul", "nome": nome}
    return R.resolver(d, cat, [clipe], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), cena_hoje=hoje, cliente=cliente,
                      marca_existe=existe, pedido={"texto": pedido, **({"cliente": cliente} if cliente else {})}, nome_projeto="reel")


def test_o_resolvedor_escreve_a_fala_e_o_nome_inteiro_so_no_filme_novo(dados):
    novo, velho = _pelo_resolvedor(True), _pelo_resolvedor(False)
    fecho = lambda e: " ".join(next(m for m in e["motion"] if m["id"] == "fecho")["props"]["cta"]).replace("*", "")      # noqa: E731
    texto = lambda e: [str(m["props"].get("texto") or m["props"].get("titulo")) for m in e["motion"] if m["id"].startswith("texto_")]      # noqa: E731
    assert OV.tela_dita(novo) and not OV.tela_dita(velho)
    assert fecho(novo) == "PASSE NO AÇOUGUE DO NOVO MERCADO AZUL" and fecho(velho) == "PASSE NO AÇOUGUE DO MERCADO AZUL"
    m = next(m for m in novo["motion"] if m["id"].startswith("texto_"))
    assert m["modelo"] == "palavra_tela" and texto(novo) == ["COLOCA PRA GRELHAR"] and any("a fala não diz isso ali" in a for a in novo["origem"]["avisos"])
    assert texto(velho) == ["DIRETO NA CHAMA"]
    assert not OV.fala_sem_letra(novo)


def _texto(e):
    return next((m["modelo"], str(m["props"].get("texto") or m["props"].get("titulo"))) for m in e["motion"] if m["id"].startswith("texto_"))


@pytest.mark.parametrize("texto,na,fala,esperado", [
    ("3 CORTES POR 50", "leva três cortes", "leva três cortes por cinquenta reais e volta feliz pra casa", ("palavra_tela", "3 CORTES POR 50")),
    ("LEVE 3 PAGUE 2", "leva três", "leva três bandejas de carne moída fresca pra família", ("rotulo", "LEVE 3 PAGUE 2")),
    ("SÁBADO, 28/12, 9H", "nesse sábado", "nesse sábado tem festa na loja inteira com muita música", ("rotulo", "SÁBADO, 28/12, 9H"))])
def test_pelo_resolvedor_a_oferta_e_a_data_ficam_inteiras(dados, texto, na, fala, esperado):
    def mexe(d):
        d["blocos"][1]["texto_tela"] = [{"texto": texto, "na_palavra": na}]
    e = _pelo_resolvedor(True, mexe, [(2.0, "aqui no Novo Mercado Azul tem carne para o seu churrasco"), (8.0, fala), (14.0, "vem no Novo Mercado Azul")],
                         "reel com 3 cortes por 50, quem leve 3 só pague 2, sábado dia 28/12 às 9h")
    assert _texto(e) == esperado and not OV.fala_sem_letra(e)


def test_pelo_resolvedor_o_texto_do_dono_e_o_do_filme_que_nao_vende_ficam_inteiros(dados):
    e = _pelo_resolvedor(True, pedido="Reel do Mercado Azul. Escreve na tela \"DIRETO NA CHAMA\"")
    assert _texto(e) == ("palavra_tela", "DIRETO NA CHAMA") and "texto_desceu" not in e["origem"]

    def evento(d):
        d.update(tipo_video="evento", modelo="evento-reel")
    e = _pelo_resolvedor(True, evento)
    assert _texto(e) == ("rotulo", "DIRETO NA CHAMA") and not OV.fala_sem_letra(e) and e["origem"]["texto_desceu"] == ["texto_B2_0"]
    assert _texto(_pelo_resolvedor(False, evento)) == ("palavra_tela", "DIRETO NA CHAMA")


def test_pelo_resolvedor_o_perfil_no_fecho_nao_muda(dados):
    def mexe(d):
        d["fecho"]["cta"] = "SIGA @navalha"
        d["blocos"][1]["texto_tela"] = [{"texto": "ACABAMENTO NA NAVALHA", "na_palavra": "acabamento na lâmina"}]
    e = _pelo_resolvedor(True, mexe, [(2.0, "aqui na Barbearia Navalha tem corte para o seu estilo"), (8.0, "com acabamento na lâmina e toalha quente na hora"),
                                      (14.0, "vem na Barbearia Navalha")], "reel da Navalha", "Navalha")
    cta = " ".join(next(m for m in e["motion"] if m["id"] == "fecho")["props"]["cta"]).replace("*", "")
    assert "@navalha" in cta and "Barbearia" not in cta and "BARBEARIA" not in _texto(e)[1]


def test_a_palavra_dita_quando_o_texto_sai_nao_passa_na_frente_das_adiadas():
    """23/12: «é especial pra» esperava o texto grande sair e «churrasco», dito na mesma hora, era desenhado antes: «CHURRASCO É ESPECIAL PRA»."""
    pal = [[1.0, 1.1, "é", 0, 2], [1.1, 1.4, "especial", 0, 0], [1.4, 1.6, "pra", 0, 0], [1.6, 2.0, "churrasco", 0, 0], [2.4, 2.8, "leva", 0, 2]]
    out = OV.adiar_sob_texto({}, pal, {1.0: 1.65, 1.1: 1.651, 1.4: 1.652})
    assert [w[2] for w in sorted(out, key=lambda w: w[0])] == ["é", "especial", "pra", "churrasco", "leva"]
    assert out[3][0] < 1.7 and out[4] == pal[4] and OV.adiar_sob_texto({}, pal, {}) is pal


def test_o_letreiro_que_espera_nao_passa_para_a_cena_seguinte():
    """23/12: para não cobrir a marca da cena o texto entrava 0,2 s depois e saía 0,2 s depois, já em cima de outra pessoa."""
    def roda(outra):
        e = _com_tela()
        e["planos"] = [{"id": "P1", "t0": 0.0, "t1": 1.48, "fonte": "A", "s0": 0.0}, {"id": "P2", "t0": 1.48, "t1": 9.0, "fonte": outra, "s0": 5.0}]
        topo = TC.linhas_palavra_tela({**e["motion"][0]["props"], "contorno": "#10223E"})[0][1]
        fundo, alto = (400.0, 760.0, 680.0, topo + 260), (400.0, 500.0, 680.0, topo - 60)
        LT.por_no_lugar(e, {0.32: [fundo], 0.44: [fundo], 0.56: [alto], 0.9: [alto], 1.4: [alto]}, {}, W, H)
        return e["motion"][0]
    assert roda("B")["de"] > 0.35 and roda("B")["ate"] < 1.48 < roda("A")["ate"]
