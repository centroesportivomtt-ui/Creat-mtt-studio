"""22/12/2026, frente «produto na palavra» (reprovação de um filme de oferta: 10 produtos falados e nenhum na tela, três estilos
de preço, sem contador nem relógio, etiqueta do topo pequena demais para celular).

Tudo com material sintético (marcas inventadas, sem cliente). Cada teste de regra falha no código de antes:
- preço em `texto_tela` saía ora no rótulo, ora na palavra grande (rodízio de `escolher_grafismo`);
- `produtos` sem `imagem` era recusado («sem imagem; o produto saiu») e não havia nome nem preço na palavra;
- não existia `lista` na direção nem `placar` no kit;
- o rótulo saía com o corpo padrão do kit (30 px);
- o momento de outro vídeo do projeto não podia cobrir a fala (`momento ... não existe no catálogo`).

22/12, segunda rodada (o que a conferência independente barrou, cada um com o teste que falha sem a correção):
preço de milhar («R$ 2.499,00» saía «R$ 2,00»); a grade encurtava o placar quando outra caixa cruzava a placa; o contador contradizia
a contagem que o locutor fala; «momento sem fala» decidido só pelo rótulo da visão (rosto falando entrava mudo, e o plano seguia o
rosto); vírgula depois do nome do produto no catálogo derrubava a cena, calada.

22/12, terceira rodada (conferência da junção das três frentes, no filme real): a contagem na ponta da fala tirava o contador do
filme inteiro; com o contador no ar a contagem que sobra sozinha voltava para a legenda; a página de legenda que começa antes da
camada dela nunca era desenhada; o nome e o preço deixavam sobras de frase piscando (palavra solta ao lado deles); a régua do dito
devolvia «NOME · R$ 0,39» com o ponto solto na segunda linha; as placas ficavam em 10/10 e 0:00 até o fim do bloco.
"""
import copy
import json
import pathlib
import re
import shutil
import subprocess

import pytest
import validar
from b_sintetico import TRILHAS, analise

from motor.etapas import catalogo
from motor.etapas import direcao as D
from motor.etapas import produto_falado as PF
from motor.etapas.montagem import texto_caixas as TC
from motor.memoria.loja import Loja

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"

FALAS = [(1.0, "valendo o tempo começou gente"),
         (4.0, "temos suco Aurora hoje 9,99 na oferta do dia"),
         (9.0, "tem o café Serrano de meio quilo por 12,99 viu"),
         (14.0, "e o pão da Vila quentinho 49 centavos cada"),
         (19.0, "então chega pra cá que hoje é dia de oferta")]


def _direcao(**extra):
    d = {
        "versao": "1", "tipo_video": "anuncio", "modelo": "evento-reel", "duracao_alvo": 22, "vel_fala": 1.0, "linguagem": "bastidor_vivo",
        "conceito": "teste", "alem_do_pedido": [], "gancho": {"texto_tela": ["3 OFERTAS", "NO RELÓGIO"]},
        "blocos": [
            {"id": "B1", "funcao": "gancho", "intensidade": 4, "falas": [{"id": "F01.1", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
            {"id": "B2", "funcao": "oferta", "intensidade": 4, "falas": [{"id": "F01.2", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
            {"id": "B3", "funcao": "oferta", "intensidade": 4, "falas": [{"id": "F01.3", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
            {"id": "B4", "funcao": "oferta", "intensidade": 4, "falas": [{"id": "F01.4", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
            {"id": "B5", "funcao": "convite", "intensidade": 5, "falas": [{"id": "F01.5", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
        ],
        "trilha": {"id": "t_teste", "clima": "energia", "curva": [4, 4, 4, 4, 5], "drop_em": "B5"},
        "fecho": {"cta": "VEM PRA LOJA", "apoio": None, "arroba": None, "logo_cliente": None},
        "riscos": [],
    }
    d.update(extra)
    return d


PRODUTOS = {"B2": [{"nome": "Suco Aurora", "na_palavra": "suco Aurora", "preco": "R$ 9,99"}],
            "B3": [{"nome": "Café Serrano", "na_palavra": "café Serrano", "preco": "R$ 12,99"}],
            "B4": [{"nome": "Pão da Vila", "na_palavra": "pão da Vila", "preco": "R$ 0,49"}]}


def _com_produtos(d, produtos=None):
    for b in d["blocos"]:
        if b["id"] in (produtos or PRODUTOS):
            b["produtos"] = copy.deepcopy((produtos or PRODUTOS)[b["id"]])
    return d


def _outro_video():
    """Outro vídeo do MESMO projeto, fora do catálogo do filme (o que a série deu a outro filme): só imagem de produto."""
    a = analise(aid="a002", nome="20261118_101500.mov", falas=[(1.0, "o suco Aurora está aqui na ponta de gôndola")], dur=40.0)
    a["visao"]["momentos"] = [
        {"t0": 0.0, "t1": 6.0, "tipo": "fala_evento", "desc": "Locutor mostra o suco Aurora falando para a câmera", "nota": 5},
        {"t0": 8.0, "t1": 13.0, "tipo": "produto", "desc": "Close nas caixas de suco Aurora com cartaz de preço", "nota": 5},
        {"t0": 15.0, "t1": 20.0, "tipo": "produto", "desc": "Prateleira de café em grãos de outra marca", "nota": 4},
        {"t0": 22.0, "t1": 27.0, "tipo": "ambiente", "desc": "Locutor anuncia café Serrano sem mostrar o produto", "nota": 4}]
    return a


def _resolver(d, *, outros=(), pedido=None, falas=None):
    an = analise(falas=falas or FALAS)
    cat, _ = catalogo.montar([an], {}, "p_t")
    analises = {an["arquivo"]["id"]: an, **{o["arquivo"]["id"]: o for o in outros}}
    edl, prob = D._resolver_uma(d, catalogo=cat, analises=analises, loja=Loja(), pedido=pedido or {}, trilhas=TRILHAS)
    assert prob == [], prob
    return edl


def _palavra(edl, texto):
    return next(float(w[0]) for w in edl["legendas"]["palavras"] if PF._plano(w[2]).startswith(PF._plano(texto)))


def _texto(m):
    return str(m["props"].get("texto") or m["props"].get("titulo") or "")


# ================================================================ um estilo de preço por filme (item 5)
def test_preco_escrito_pela_direcao_sai_sempre_no_mesmo_modelo():
    d = _direcao()
    for b, (tx, na) in zip(d["blocos"][1:4], (("POR R$ 9,99", "9,99"), ("SÓ R$ 12,99", "12,99"), ("R$ 0,49", "49 centavos"))):
        b["texto_tela"] = [{"texto": tx, "na_palavra": na}]
        b["grafismo"] = "rotulo"                               # o que o diretor pediu para o preço não muda o estilo do filme
    edl = _resolver(d)
    precos = [m for m in edl["motion"] if m["id"].startswith("texto_") and PF.e_preco(_texto(m))]
    assert len(precos) == 3
    assert {m["modelo"] for m in precos} == {"palavra_tela"}       # antes: rotulo, palavra_tela, rotulo (rodízio)
    assert len({json.dumps(sorted(k for k in m["props"])) for m in precos}) == 1


def test_o_rodizio_continua_valendo_para_o_que_nao_e_preco():
    d = _direcao()
    for b, (tx, na) in zip(d["blocos"][1:4], (("SUCO AURORA", "suco Aurora"), ("R$ 12,99", "12,99"), ("PÃO DA VILA", "pão da Vila"))):
        b["texto_tela"] = [{"texto": tx, "na_palavra": na}]
    edl = _resolver(d)
    por_texto = {_texto(m): m["modelo"] for m in edl["motion"] if m["id"].startswith("texto_")}
    assert por_texto["R$ 12,99"] == "palavra_tela"
    assert por_texto["SUCO AURORA"] != por_texto["PÃO DA VILA"]     # o preço no meio não gasta a vez do rodízio


def test_estilo_de_preco_respeita_a_linguagem():
    assert PF.preco_modelo({"texto_tela": ["rotulo", "palavra_tela"]}) == "palavra_tela"
    assert PF.preco_modelo({"texto_tela": ["rotulo", "carimbo"]}) == "rotulo"          # linguagem sóbria: o texto dela, sempre o mesmo
    assert PF.preco_modelo(None) == "rotulo"


# ================================================================ produto sem imagem: nome e preço na palavra exata (item 1)
def test_produto_sem_imagem_poe_nome_e_preco_na_palavra_exata():
    d = _com_produtos(_direcao())
    assert validar.erros("direcao", d) == []                          # antes: `imagem` obrigatória
    edl = _resolver(d)
    assert validar.erros("edl", edl) == []
    nomes = {m["id"]: m for m in edl["motion"] if m["id"].startswith("oferta_")}
    precos = {m["id"]: m for m in edl["motion"] if m["id"].startswith("preco_")}
    assert sorted(nomes) == ["oferta_B2_0", "oferta_B3_0", "oferta_B4_0"] and sorted(precos) == ["preco_B2_0", "preco_B3_0", "preco_B4_0"]
    for bid, nome, dita, preco, dito in (("B2", "SUCO AURORA", "suco", "R$ 9,99", "9,99"), ("B3", "CAFÉ SERRANO", "café", "R$ 12,99", "12,99"),
                                         ("B4", "PÃO DA VILA", "pão", "R$ 0,49|CADA", "49")):
        n, p = nomes[f"oferta_{bid}_0"], precos[f"preco_{bid}_0"]
        # um formato só: «R$ 0,49» para o «49 centavos» dito; a unidade que a fala diz («cada») vai na linha de baixo
        assert _texto(n) == nome and _texto(p) == preco
        assert n["de"] == pytest.approx(_palavra(edl, dita) - 0.1, abs=0.02)
        assert p["de"] == pytest.approx(_palavra(edl, dito) - 0.1, abs=0.02)
        assert n["ate"] <= p["de"] and p["ate"] - p["de"] >= 0.6     # o nome sai antes de o preço entrar
        assert n["ancora"]["achou"] and p["ancora"]["achou"]
    assert {m["modelo"] for m in [*nomes.values(), *precos.values()]} == {"palavra_tela"}
    assert not [a for a in edl["origem"]["avisos"] if "sem imagem" in a]


def test_preco_que_a_fala_nao_diz_perto_do_produto_fica_fora():
    prods = copy.deepcopy(PRODUTOS)
    prods["B2"][0]["preco"] = "R$ 12,99"                              # dito, mas no produto seguinte: não é o preço deste
    prods["B3"][0]["preco"] = "R$ 7,49"                               # nunca dito
    edl = _resolver(_com_produtos(_direcao(), prods))
    ids = {m["id"] for m in edl["motion"]}
    assert {"oferta_B2_0", "oferta_B3_0", "preco_B4_0"} <= ids and not ids & {"preco_B2_0", "preco_B3_0"}
    av = [a for a in edl["origem"]["avisos"] if "não foi dito entre este produto e o próximo" in a]
    assert len(av) == 2 and "R$ 7,49" in " ".join(av)
    assert "7,49" not in json.dumps(edl["motion"], ensure_ascii=False)


def test_produto_que_a_fala_nao_nomeia_sai_com_aviso():
    prods = copy.deepcopy(PRODUTOS)
    prods["B3"][0]["na_palavra"] = "refrigerante de uva"
    edl = _resolver(_com_produtos(_direcao(), prods))
    assert not [m for m in edl["motion"] if m["id"] in ("oferta_B3_0", "preco_B3_0")]
    assert any("«refrigerante de uva» não foi achada na fala" in a for a in edl["origem"]["avisos"])


def test_o_preco_do_produto_nao_aparece_duas_vezes():
    d = _com_produtos(_direcao())
    d["blocos"][2]["texto_tela"] = [{"texto": "POR R$ 12,99", "na_palavra": "12,99"}]
    edl = _resolver(d)
    com = [m for m in edl["motion"] if "12,99" in _texto(m)]
    assert [m["id"] for m in com] == ["preco_B3_0"]
    assert any("texto_B3_0" in a and "já entra na palavra exata" in a for a in edl["origem"]["avisos"])


def test_preco_dito_le_as_formas_da_fala():
    w = lambda *ts: [[1.0 + i, 1.5 + i, t] for i, t in enumerate(ts)]      # noqa: E731
    assert PF.preco_dito(9.99, w("suco", "hoje", "9,99")) == 3.0
    assert PF.preco_dito(0.49, w("pão", "quentinho", "49", "centavos")) == 3.0
    assert PF.preco_dito(34.99, w("carne", "trinta", "e", "quatro", "e", "noventa", "e", "nove")) is not None
    assert PF.preco_dito(9.99, w("de", "12,99", "por", "9,99")) == 4.0     # a palavra que É o preço, não o primeiro número
    assert PF.preco_dito(9.99, w("suco", "200", "ml", "bem", "gelado")) is None
    assert PF.valor("49 centavos") == 0.49 and PF.formato(0.49) == "R$ 0,49" and PF.valor("SÓ R$ 12,99 O KG") == 12.99


# ---------------------------------------------------------------- conferência: preço com ponto de milhar
def _falas_geladeira(preco_dito):
    return [FALAS[0], (4.0, f"temos geladeira Polar hoje por {preco_dito} na oferta do dia"), *FALAS[2:]]


@pytest.mark.parametrize("dito, direcao_preco", [("2.499,00", "R$ 2.499,00"), ("2.499", "R$ 2.499"), ("1.299", "R$ 1.299,00")])
def test_preco_de_milhar_sai_inteiro_na_tela(dito, direcao_preco):
    """Barrado: «R$ 2.499,00» saía «R$ 2,00» em letra gigante (o ponto virava espaço e a conta lia só o primeiro grupo, dos dois lados)."""
    prods = copy.deepcopy(PRODUTOS)
    prods["B2"] = [{"nome": "Geladeira Polar", "na_palavra": "geladeira Polar", "preco": direcao_preco}]
    edl = _resolver(_com_produtos(_direcao(), prods), falas=_falas_geladeira(dito))
    [p] = [m for m in edl["motion"] if m["id"] == "preco_B2_0"]
    assert _texto(p) == PF.formato(PF.valor(direcao_preco)) and _texto(p).startswith(("R$ 2.499,00", "R$ 1.299,00"))
    assert p["de"] == pytest.approx(_palavra(edl, dito) - 0.1, abs=0.02)
    assert not re.search(r"R\$ [12],00", json.dumps(edl["motion"], ensure_ascii=False))


def test_preco_de_milhar_que_nao_bate_com_a_fala_fica_fora():
    prods = copy.deepcopy(PRODUTOS)
    prods["B2"] = [{"nome": "Geladeira Polar", "na_palavra": "geladeira Polar", "preco": "R$ 2.999,00"}]      # a fala diz 2.499,00
    edl = _resolver(_com_produtos(_direcao(), prods), falas=_falas_geladeira("2.499,00"))
    assert not [m for m in edl["motion"] if m["id"] == "preco_B2_0"] and [m for m in edl["motion"] if m["id"] == "oferta_B2_0"]
    assert any("R$ 2.999,00 não foi dito" in a for a in edl["origem"]["avisos"])
    assert not re.search(r"2\.999|R\$ 2,00", json.dumps(edl["motion"], ensure_ascii=False))


def test_valor_le_milhar_e_formato_escreve_com_ponto():
    for texto, v, tela in (("R$ 2.499,00", 2499.0, "R$ 2.499,00"), ("R$ 1.299", 1299.0, "R$ 1.299,00"), ("R$ 2.499,90", 2499.9, "R$ 2.499,90"),
                           ("12.990", 12990.0, "R$ 12.990,00"), ("1299", 1299.0, "R$ 1.299,00"), ("9.99", 9.99, "R$ 9,99"),
                           ("R $9 ,99", 9.99, "R$ 9,99"), ("R$ 3,5 mil", 3500.0, "R$ 3.500,00"), ("34,90", 34.9, "R$ 34,90")):
        assert PF.valor(texto) == v and PF.formato(v) == tela, texto
    w = lambda *ts: [[1.0 + i, 1.5 + i, t] for i, t in enumerate(ts)]      # noqa: E731
    assert PF.preco_dito(2499.0, w("geladeira", "por", "2.499,00")) == 3.0 and PF.preco_dito(2499.0, w("por", "2.499", "reais")) == 2.0
    assert PF.preco_dito(2.0, w("geladeira", "por", "2.499,00")) is None            # antes: «2.499,00» valia como 2,00
    assert PF.preco_dito(2499.0, w("geladeira", "por", "2.999,00")) is None
    # o cartaz da cena de apoio também é lido com milhar (preço diferente do da direção: a cena fica de fora)
    tv = [{"arquivo": "a9", "t0": 1.0, "t1": 5.0, "tipo": "produto", "nota": 5, "desc": "Close na geladeira Polar com cartaz de R$ 2.499,00"}]
    assert PF.achar_cena("Geladeira Polar", tv, "R$ 2.499,00") is tv[0] and PF.achar_cena("Geladeira Polar", tv, "R$ 2.999,00") is None


# ---------------------------------------------------------------- conferência: o nome na tela é o que a fala diz
def test_nome_do_produto_so_leva_para_a_tela_o_que_a_fala_diz():
    prods = copy.deepcopy(PRODUTOS)
    prods["B2"][0]["nome"] = "Suco Aurora Premium Zero 1 litro"       # «premium zero 1 litro» nunca é dito
    prods["B3"][0]["nome"] = "Achocolatado Montanha"                  # outro produto, ancorado em «café Serrano»
    edl = _resolver(_com_produtos(_direcao(), prods))
    nomes = {m["id"]: _texto(m) for m in edl["motion"] if m["id"].startswith("oferta_")}
    assert nomes == {"oferta_B2_0": "SUCO AURORA", "oferta_B4_0": "PÃO DA VILA"}
    av = " | ".join(edl["origem"]["avisos"])
    assert "«Premium Zero 1 litro» não é dito na fala" in av and "nenhuma palavra do nome é dita" in av
    assert "PREMIUM" not in json.dumps(edl["motion"], ensure_ascii=False) and "ACHOCOLATADO" not in json.dumps(edl["motion"], ensure_ascii=False)
    w = lambda *ts: [[1.0 + i, 1.5 + i, t] for i, t in enumerate(ts)]      # noqa: E731
    assert PF.nome_dito("Refri-Brisa 200 ml", w("tenho", "Refri-Brisa", "200", "ml,", "49", "centavos")) == ("Refri-Brisa 200 ml", [])
    assert PF.nome_dito("Pães doces", w("tem", "o", "pão", "doce,", "bem", "quentinho")) == ("Pães doces", [])       # plural e vírgula
    assert PF.nome_dito("Caldo de galinha Tropeiro", w("tem", "um", "Tropeiro", "hoje")) == ("Tropeiro", ["Caldo", "de", "galinha"])


def _edl_de_palavras(palavras, dur=20.0):
    return {"formato": {"w": 1080, "h": 1920}, "duracao": dur, "blocos": [{"id": "B1", "t0": 0.0, "t1": dur}], "motion": [], "sfx": [],
            "legendas": {"palavras": [[a, b, tx, 0] for a, b, tx in palavras]}}


def test_nome_e_preco_ditos_de_uma_vez_saem_juntos_e_o_preco_nunca_fica_sozinho():
    """Conferência: com o preço entre 0,60 e 0,65 s depois do nome, o nome saía (menos de 0,6 s de leitura) e o preço ficava sozinho."""
    d = {"blocos": [{"id": "B1", "produtos": [{"nome": "Suco Serrano", "na_palavra": "suco Serrano", "preco": "R$ 12,99"}]}]}
    for atraso in (0.3, 0.62, 0.64):
        edl = _edl_de_palavras([(1.0, 1.2, "temos"), (2.0, 2.25, "suco"), (2.27, 2.55, "Serrano"), (2.0 + atraso, 3.3, "12,99"), (3.4, 3.6, "viu")])
        PF.oferta_na_palavra(d, edl, modelo="palavra_tela", props_de=lambda mod, tx: {"texto": tx})
        assert [(m["id"], _texto(m)) for m in edl["motion"]] == [("oferta_B1_0", "SUCO SERRANO|R$ 12,99")], atraso
    edl = _edl_de_palavras([(1.0, 1.2, "temos"), (2.0, 2.25, "suco"), (2.27, 2.55, "Serrano"), (2.9, 3.3, "12,99"), (3.4, 3.6, "viu")])
    PF.oferta_na_palavra(d, edl, modelo="palavra_tela", props_de=lambda mod, tx: {"texto": tx})
    assert [(m["id"], _texto(m)) for m in edl["motion"]] == [("oferta_B1_0", "SUCO SERRANO"), ("preco_B1_0", "R$ 12,99")]      # com tempo, separados


def test_preco_leva_a_unidade_que_a_fala_diz_e_centavos_e_preco():
    d = {"blocos": [{"id": "B1", "produtos": [{"nome": "Acém", "na_palavra": "acém", "preco": "R$ 34,90 o kg"}]}]}
    edl = _edl_de_palavras([(1.0, 1.3, "tem"), (1.4, 1.8, "acém"), (2.0, 2.3, "moído"), (3.0, 3.6, "34,90"), (3.62, 3.7, "o"), (3.72, 4.0, "quilo")])
    PF.oferta_na_palavra(d, edl, modelo="palavra_tela", props_de=lambda mod, tx: {"texto": tx})
    assert [_texto(m) for m in edl["motion"]] == ["ACÉM", "R$ 34,90|O QUILO"]          # a unidade com a palavra que foi dita
    w = lambda *ts: [[1.0 + 0.3 * i, 1.25 + 0.3 * i, t] for i, t in enumerate(ts)]      # noqa: E731
    assert PF.unidade_dita(1.0, w("12,99", "viu", "gente")) is None and PF.unidade_dita(1.0, w("49", "centavos", "cada")) == "CADA"
    assert PF.unidade_dita(1.0, w("dez", "reais", "a", "unidade")) == "A UNIDADE" and PF.unidade_dita(1.0, w("34", "90", "kg")) == "O KG" and PF.unidade_dita(1.0, w("9,99", "na", "oferta", "o", "quilo")) is None
    assert PF.e_preco("49 CENTAVOS") and PF.e_preco("POR R$ 9,99") and not PF.e_preco("100% NATURAL") and not PF.e_preco("10 OFERTAS")


# ================================================================ placar: contador e relógio
def test_lista_numerada_liga_o_contador_na_palavra_de_cada_item():
    d = _com_produtos(_direcao(lista={"total": 3, "tempo_s": 30, "comeca_em": "o tempo começou"}))
    assert validar.erros("direcao", d) == []
    edl = _resolver(d)
    p, r = sorted((m for m in edl["motion"] if m["modelo"] == "placar"), key=lambda m: m["id"])
    assert (p["id"], r["id"]) == ("placar", "placar_relogio") and validar.erros("edl", edl) == []
    assert p["props"]["total"] == 3 and p["props"]["mostra"] == "contador" and r["props"]["mostra"] == "relogio"
    assert p["props"]["marcos"] == pytest.approx([_palavra(edl, x) for x in ("suco", "café", "pão")], abs=0.02)
    tp = r["props"]["tempo"]
    assert tp["limite"] == 30 and tp["ate"] - tp["de"] <= 30 and p["de"] <= tp["de"] < p["props"]["marcos"][0] < tp["ate"] <= p["ate"]
    fecho = next(m for m in edl["motion"] if m["id"] == "fecho")
    assert p["ate"] <= fecho["de"] and (r["de"], r["ate"]) == (p["de"], p["ate"])
    from motor.etapas.camadas import ROSTO_PADRAO
    for m in (p, r):                                                 # a grade conhece a caixa: zona segura, no topo, fora da zona do rosto
        cx = TC.caixa_camada(m, 1080, 1920)
        assert cx[0] >= 60 and cx[2] <= 960 and cx[1] >= 285 and cx[3] <= 440
        assert cx[2] <= ROSTO_PADRAO[0] * 1080 or cx[0] >= ROSTO_PADRAO[2] * 1080


def test_relogio_que_estouraria_o_tempo_prometido_nao_entra_e_avisa_quanto_cortar():
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3, "tempo_s": 8, "comeca_em": "o tempo começou"})))
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert "tempo" not in p["props"] and len(p["props"]["marcos"]) == 3          # o contador é verdade; o relógio mostraria o tempo estourado
    [a] = [a for a in edl["origem"]["avisos"] if a.startswith("placar:")]
    assert "o prometido são 8,0 s" in a and re.search(r"corte \d+,\d s", a)


def test_o_desafio_acaba_no_ultimo_preco_dito_nao_no_fim_do_bloco():
    """Conferência (filme real): 67 s até o fim do bloco do último item e cerca de 60 até o 10º preço. A despedida não é tempo de desafio."""
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3, "tempo_s": 11.3, "comeca_em": "o tempo começou"})))
    p, r = sorted((m for m in edl["motion"] if m["modelo"] == "placar"), key=lambda m: m["id"])
    tp, bloco = r["props"]["tempo"], next(b for b in edl["blocos"] if b["id"] == "B4")
    assert tp["ate"] == pytest.approx(_palavra(edl, "49") + 0.3 + PF.PLACAR_PRECO_S, abs=0.05)       # a palavra do preço, mais o resto dele
    assert bloco["t1"] - tp["de"] > 11.3 + PF.PLACAR_FOLGA_S and tp["ate"] - tp["de"] <= 11.3                 # até o fim do bloco o relógio estouraria
    assert p["ate"] >= bloco["t1"]                                                                  # bloco que acaba logo: a placa vai até o fim dele


def test_as_placas_saem_pouco_depois_do_ultimo_preco():
    """Terceira rodada (filme real: 10/10 e 0:00 parados 6,8 s, até o fim do bloco, com a pessoa na despedida: lia «tempo esgotado»)."""
    falas = FALAS[:3] + [(14.0, "e o pão da Vila quentinho 49 centavos cada e tem muito mais coisa boa aqui na loja pra você vem conferir tudo isso gente")]
    d = _com_produtos(_direcao(lista={"total": 3, "tempo_s": 30, "comeca_em": "o tempo começou"}))
    d["blocos"], d["trilha"] = d["blocos"][:4], {**d["trilha"], "curva": [4, 4, 4, 4], "drop_em": "B4"}
    edl = _resolver(d, falas=falas)
    p, r = sorted((m for m in edl["motion"] if m["modelo"] == "placar"), key=lambda m: m["id"])
    tp, bloco = r["props"]["tempo"], next(b for b in edl["blocos"] if b["id"] == "B4")
    assert p["ate"] == pytest.approx(tp["ate"] + PF.PLACAR_FECHO_S + 0.3, abs=0.02) and p["ate"] < bloco["t1"] - 1.0
    assert p["ate"] >= p["props"]["marcos"][-1] + PF.PLACAR_SAIDA_S and r["ate"] == p["ate"]
    assert not [a for a in edl["origem"]["avisos"] if "placar saiu" in a or "relógio do placar saiu" in a]


def test_contador_que_nao_fecha_a_conta_nao_entra():
    edl = _resolver(_com_produtos(_direcao(lista={"total": 10})))             # promete 10, a fala tem 3
    assert not [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert any("promete 10 itens e a fala do filme tem 3" in a for a in edl["origem"]["avisos"])
    edl = _resolver(_direcao(lista={"total": 3, "itens": ["suco Aurora", "geleia de amora", "pão da Vila"]}))
    assert not [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert any("o item 2 («geleia de amora») não foi achado" in a for a in edl["origem"]["avisos"])


def test_lista_sem_produto_conta_pelos_itens_da_direcao():
    edl = _resolver(_direcao(lista={"total": 3, "itens": ["suco Aurora", "café Serrano", "pão da Vila"]}))
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert len(p["props"]["marcos"]) == 3 and "tempo" not in p["props"]


def test_etiqueta_do_topo_desce_para_baixo_do_placar():
    d = _com_produtos(_direcao(lista={"total": 3}, linguagem="comunicado_claro"))      # linguagem só de rótulo
    d["blocos"][2]["texto_tela"] = [{"texto": "CAFÉ TORRADO NA HORA E MOÍDO NA LOJA", "na_palavra": "meio quilo"}]
    # (frente «dito», terceira rodada: no filme de oferta o rótulo só leva o que foi dito ou o que o dono pediu; aqui o dono pediu)
    edl = _resolver(d, pedido={"texto": "escrever café torrado na hora e moído na loja"})
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    cp = TC.caixa_camada(p, 1080, 1920)
    juntos = [m for m in edl["motion"] if m["modelo"] == "rotulo" and min(m["ate"], p["ate"]) - max(m["de"], p["de"]) > 0.05]
    assert juntos
    for m in juntos:
        assert not TC.sobrepoe(TC.caixa_rotulo(m["props"], 1080), cp), m["id"]


# ---------------------------------------------------------------- conferência: a grade nunca corta o placar
FALAS_NOME_LONGO = [FALAS[0], FALAS[1], (9.0, "tem o café Serrano torrado e moído por 12,99 viu"), *FALAS[3:]]


@pytest.mark.parametrize("formato", ["1:1", "16:9", "4:5", "9:16"])
def test_grade_nao_corta_o_placar_quando_outra_caixa_cruza_a_placa(formato):
    """Barrado: em 1:1 o nome de 2 linhas cruzava a placa e a grade encurtava quem entrou antes: o contador mostrava 1/3 e sumia
    antes do 2º item. Agora o placar fica a lista inteira e quem cruza desce ou encolhe."""
    prods = copy.deepcopy(PRODUTOS)
    prods["B3"][0]["nome"] = "Café Serrano Torrado e Moído"             # quebra em 2 linhas na palavra grande
    d = _com_produtos(_direcao(lista={"total": 3, "tempo_s": 30, "comeca_em": "o tempo começou"}), prods)
    edl = _resolver(d, pedido={"formato": formato}, falas=FALAS_NOME_LONGO)
    from motor.etapas import camadas as CAM
    W, H = CAM._fmt(edl)
    p, r = sorted((m for m in edl["motion"] if m["modelo"] == "placar"), key=lambda m: m["id"])
    ultimo = p["props"]["marcos"][-1]
    assert p["ate"] >= ultimo + PF.PLACAR_SAIDA_S and p["de"] < p["props"]["marcos"][1] and (r["de"], r["ate"]) == (p["de"], p["ate"])
    assert not [a for a in edl["origem"]["avisos"] if a.startswith("placar sai ")]            # antes: «placar sai 7,20 s antes»
    nome = next(m for m in edl["motion"] if m["id"] == "oferta_B3_0")                          # o nome de 2 linhas continua no filme
    assert _texto(nome) == "CAFÉ SERRANO TORRADO E MOÍDO" and CAM.medir(edl)["sobrepostas"] == 0
    for placa in (p, r):
        assert not TC.sobrepoe(TC.caixa_camada(nome, W, H), TC.caixa_camada(placa, W, H))


@pytest.mark.parametrize("formato", ["1:1", "16:9", "4:5"])
def test_produto_com_imagem_escolhe_lugar_livre_do_placar(formato):
    """A imagem do produto escolhia o lugar antes de o placar existir, caía em cima da placa e a grade a tirava. Agora o placar
    entra primeiro e a imagem acha o lugar livre dele."""
    from motor.etapas import camadas as CAM
    prods = copy.deepcopy(PRODUTOS)
    prods["B3"] = [{"imagem": str(KIT / "assets" / "amostras" / "produto_garrafa.png"), "na_palavra": "café Serrano"}]
    an = analise(falas=FALAS)
    an["sinais"]["rostos"] = []
    cat, _ = catalogo.montar([an], {}, "p_t")
    edl, prob = D._resolver_uma(_com_produtos(_direcao(lista={"total": 3}), prods), catalogo=cat, analises={"a001": an}, loja=Loja(),
                                pedido={"formato": formato}, trilhas=TRILHAS)
    assert prob == []
    W, H = CAM._fmt(edl)
    [pl] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    [img] = [m for m in edl["motion"] if m["modelo"] == "produto_palavra"]
    assert not TC.sobrepoe(CAM._caixa(img, W, H), CAM._caixa(pl, W, H)) and pl["ate"] >= pl["props"]["marcos"][-1] + PF.PLACAR_SAIDA_S
    assert not [a for a in edl["origem"]["avisos"] if a.startswith("produto_B3_0 saiu")]


def _edl_com_placar(outra):
    return {"formato": {"w": 1080, "h": 1080}, "duracao": 20.0, "sfx": [], "legendas": {"palavras": []}, "motion": [
        {"id": "placar", "modelo": "placar", "de": 2.0, "ate": 14.0,
         "props": {"total": 3, "marcos": [3.0, 7.0, 11.0], "mostra": "contador", "lado": "esquerda", "tam": TC.PLACAR_TAM_CANTOS}}, outra]}


def test_na_grade_quem_cruza_o_placar_desce_encolhe_ou_sai_e_ele_fica_inteiro():
    from motor.etapas import camadas as CAM
    # palavra grande de 2 linhas num quadro de 1080 de altura: encolhe e fica abaixo da placa
    edl = _edl_com_placar({"id": "t1", "modelo": "palavra_tela", "de": 6.9, "ate": 8.3, "props": {"texto": "CAFÉ SERRANO TORRADO E MOÍDO"},
                           "ancora": {"na_palavra": "café", "t_palavra": 7.0, "achou": True}})
    av = CAM.arrumar(edl)
    pl, t1 = (next(m for m in edl["motion"] if m["id"] == i) for i in ("placar", "t1"))
    assert (pl["de"], pl["ate"]) == (2.0, 14.0) and (t1["de"], t1["ate"]) == (6.9, 8.3)
    assert t1["props"]["altura"] < 0.09 and not TC.sobrepoe(TC.caixa_camada(t1, 1080, 1080), TC.caixa_camada(pl, 1080, 1080))
    assert any(a.startswith("t1 encolheu") and "placar" in a for a in av)
    # rótulo em cima da placa: desce
    edl = _edl_com_placar({"id": "t2", "modelo": "rotulo", "de": 6.9, "ate": 8.3, "props": {"titulo": "OFERTA", "x": 60, "y": 300}})
    av = CAM.arrumar(edl)
    pl, t2 = (next(m for m in edl["motion"] if m["id"] == i) for i in ("placar", "t2"))
    assert (pl["de"], pl["ate"]) == (2.0, 14.0) and t2["props"]["y"] >= TC.caixa_camada(pl, 1080, 1080)[3] and any(a.startswith("t2 desceu") for a in av)
    # camada sem lugar abaixo (palavra de cores presa no topo): ela sai, com aviso; o placar não é tocado
    edl = _edl_com_placar({"id": "t3", "modelo": "palavra_cores", "de": 6.9, "ate": 8.3, "props": {"texto": "OFERTA", "y": 0.3}})
    assert TC.sobrepoe(TC.caixa_camada(edl["motion"][1], 1080, 1080), TC.caixa_camada(edl["motion"][0], 1080, 1080))
    av = CAM.arrumar(edl)
    assert [m["id"] for m in edl["motion"]] == ["placar"] and (edl["motion"][0]["de"], edl["motion"][0]["ate"]) == (2.0, 14.0)
    assert any(a.startswith("t3 saiu") and "placar" in a for a in av)
    # o título do gancho segue na frente: o placar entra quando ele sai e mantém o fim
    edl = _edl_com_placar({"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.6, "props": {"linhas": ["3 OFERTAS", "NO RELÓGIO"]}})
    assert TC.sobrepoe(TC.caixa_camada(edl["motion"][1], 1080, 1080), TC.caixa_camada(edl["motion"][0], 1080, 1080))
    CAM.arrumar(edl)
    pl, g = (next(m for m in edl["motion"] if m["id"] == i) for i in ("placar", "gancho"))
    assert pl["de"] == pytest.approx(2.65) and pl["ate"] == 14.0 and (g["de"], g["ate"]) == (0.0, 2.6)


def test_placar_que_ficou_curto_depois_da_grade_sai_inteiro():
    """A rede de segurança: qualquer passo que encurte o contador (ele sumiria no meio da lista) tira o placar inteiro, com aviso."""
    def edl(de, ate, rel_ate=14.0):
        return {"motion": [
            {"id": "placar", "modelo": "placar", "de": de, "ate": ate, "props": {"total": 3, "marcos": [3.0, 7.0, 11.0], "mostra": "contador"}},
            {"id": "placar_relogio", "modelo": "placar", "de": 2.0, "ate": rel_ate,
             "props": {"total": 3, "tempo": {"de": 2.2, "ate": 13.5, "limite": 30}, "mostra": "relogio"}}]}
    e = edl(2.0, 14.0)
    assert PF.conferir_placar(e) == [] and len(e["motion"]) == 2
    e = edl(2.0, 6.6)                                                    # o caso barrado: some antes do 2º item
    av = PF.conferir_placar(e)
    assert e["motion"] == [] and "placar saiu inteiro" in av[0] and "sem o contador" in av[1]
    e = edl(7.5, 14.0)                                                   # entraria já no 2º item
    assert PF.conferir_placar(e) and e["motion"] == []
    e = edl(2.6, 14.0)                                                   # atrasado pelo título, antes do 2º item: fica, e o relógio entra junto
    assert PF.conferir_placar(e) == [] and [m["de"] for m in e["motion"]] == [2.6, 2.6]
    e = edl(2.0, 14.0, rel_ate=9.0)                                      # só o relógio encurtado: sai só ele
    assert len(PF.conferir_placar(e)) == 1 and [m["id"] for m in e["motion"]] == ["placar"]


# ---------------------------------------------------------------- conferência: o contador não contradiz a contagem falada
def _falas_contando(n1, n2, n3):
    return [FALAS[0], (4.0, f"Temos suco Aurora hoje 9,99 na oferta do dia {n1}"), (9.0, f"Tem o café Serrano de meio quilo por 12,99 viu {n2}"),
            (14.0, f"E o pão da Vila quentinho 49 centavos cada {n3}"), (19.0, "Então chega pra cá que hoje é dia de oferta")]


def test_contagem_falada_que_bate_com_o_contador_deixa_o_placar_entrar():
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3})), falas=_falas_contando("Um", "Dois", "Três"))
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert p["props"]["marcos"] == pytest.approx([_palavra(edl, x) for x in ("suco", "café", "pão")], abs=0.02)


def _falas_contando_no_meio():
    """A contagem errada no MEIO da fala (não dá para aparar sem cortar a frase)."""
    return [FALAS[0], (4.0, "Temos suco Aurora hoje 9,99 na oferta do dia Um"), (9.0, "Tem o café Serrano de meio quilo por 12,99 Três Aproveita gente"),
            (14.0, "E o pão da Vila quentinho 49 centavos cada"), (19.0, "Então chega pra cá que hoje é dia de oferta")]


def test_contagem_falada_que_nao_bate_tira_o_contador_e_diz_a_palavra_e_o_tempo():
    """Barrado no filme real: a direção cortou um item do bruto e a fala seguiu a conta dele: o locutor diz «Seis» com a tela em 5/10."""
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3, "tempo_s": 30})), falas=_falas_contando_no_meio())
    assert not [m for m in edl["motion"] if m["modelo"] == "placar"]
    [a] = [a for a in edl["origem"]["avisos"] if a.startswith("placar:")]
    t = _palavra(edl, "Três")
    assert "a fala conta «Três»" in a and f"{t:.1f}".replace(".", ",") + " s" in a and "mostraria 2/3" in a and "Corte o «Três»" in a
    assert [m for m in edl["motion"] if m["id"].startswith("oferta_")]             # nome e preço continuam; só o contador sai


def test_contagem_na_ponta_da_fala_que_nao_bate_e_aparada_e_o_contador_entra():
    """Terceira rodada (conferência da junção, filme real): a contagem que não batia era a última palavra da fala; o contador saía do filme
    inteiro e voltava a reprovação «10 produtos falados e nenhum contador». A contagem na ponta sai da fala e o contador entra."""
    d = _com_produtos(_direcao(lista={"total": 3, "tempo_s": 30}))
    antes = copy.deepcopy(d)
    edl = _resolver(d, falas=_falas_contando("Um", "Três", "Quatro"))
    p, r = sorted((m for m in edl["motion"] if m["modelo"] == "placar"), key=lambda m: m["id"])
    assert validar.erros("edl", edl) == [] and d == antes                           # a direção de quem chamou não ganha campo novo
    ditas = [PF._plano(w[2]) for w in edl["legendas"]["palavras"]]
    assert "tres" not in ditas and "quatro" not in ditas and "um" in ditas          # só a contagem que não batia saiu da fala
    assert not any("tres" in PF._plano(v["texto"]).split() or "quatro" in PF._plano(v["texto"]).split() for v in edl["voz"])
    assert p["props"]["marcos"] == pytest.approx([_palavra(edl, x) for x in ("suco", "café", "pão")], abs=0.02)
    assert p["props"]["contagem"] == pytest.approx([_palavra(edl, "Um")], abs=0.02) and "tempo" in r["props"]
    [a] = [a for a in edl["origem"]["avisos"] if a.startswith("placar:")]
    assert "«Três»" in a and "«Quatro»" in a and "aparada" in a and "ficou de fora" not in a
    assert sum(1 for m in edl["motion"] if m["id"].startswith(("oferta_", "preco_"))) == 6      # nomes e preços seguem todos
    sem_contar = _resolver(_com_produtos(_direcao(lista={"total": 3, "tempo_s": 30})), falas=_falas_contando("Um", "", ""))
    assert edl["origem"]["direcao"] == sem_contar["origem"]["direcao"]             # o rastro é o da direção de quem chamou, sem `_apara`
    assert [w[2] for w in edl["legendas"]["palavras"]] == [w[2] for w in sem_contar["legendas"]["palavras"]]      # igual ao filme sem a contagem errada


def test_contagem_na_ponta_do_comeco_da_fala_tambem_e_aparada():
    falas = [FALAS[0], (4.0, "Temos suco Aurora hoje 9,99 na oferta do dia"), (9.0, "Tem o café Serrano de meio quilo por 12,99 viu"),
             (14.0, "Cinco E o pão da Vila quentinho 49 centavos cada"), FALAS[4]]
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3})), falas=falas)
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert "cinco" not in [PF._plano(w[2]) for w in edl["legendas"]["palavras"]] and "contagem" not in p["props"]
    assert p["props"]["marcos"] == pytest.approx([_palavra(edl, x) for x in ("suco", "café", "pão")], abs=0.02)


def _camadas_de_legenda(edl):
    from motor.etapas.montagem import overlay as OV
    return [c for c in OV.cena_do_edl(copy.deepcopy(edl), None)["camadas"] if c["modelo"].startswith("legenda")]


def _na_legenda(edl):
    return [PF._plano(str(w["p"]).strip("*")) for c in _camadas_de_legenda(edl) for w in c["props"].get("palavras") or []]


def test_contagem_que_o_contador_mostra_sai_da_legenda_mesmo_sendo_uma_so():
    """Terceira rodada (item 3 da reprovação: a contagem vira contador ou sai). A legenda só tirava a contagem com dois números em
    sequência; cortado o «Seis», o «Quatro» virava uma página de 0,47 s junto com o 4/10 na tela."""
    falas = [FALAS[0], FALAS[1], (9.0, "Tem o café Serrano de meio quilo por 12,99 viu gente boa demais da conta mesmo Dois"),
             (16.0, "E o pão da Vila quentinho 49 centavos cada"), (21.0, FALAS[4][1])]
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3})), falas=falas)
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert p["props"]["contagem"] == pytest.approx([_palavra(edl, "Dois")], abs=0.02)
    assert "dois" in [PF._plano(w[2]) for w in edl["legendas"]["palavras"]]          # a fala continua inteira para o QA
    assert "dois" not in _na_legenda(edl) and "serrano" in " ".join(_na_legenda(edl) + [PF._plano(_texto(m)) for m in edl["motion"]])
    sem = copy.deepcopy(edl)
    sem["motion"] = [m for m in sem["motion"] if m["modelo"] != "placar"]
    assert "dois" in _na_legenda(sem)                                              # sem contador no ar o número solto segue na tela
    assert PF.contagem_do_placar(edl, [[1.0, 1.3, "viu", 0], [float(p["props"]["contagem"][0]), 9.9, "gente", 0]]) == set()     # só numeral


def _w(t0, t1, txt, marca=0):
    return [t0, t1, txt, 0, marca]


def _edl_queijo():
    """«Olha queijo coalho, a peça, somente 12,99, tá bom. Corre pra feira minha gente.» (fala e produto inventados)."""
    pal = [_w(1.0, 1.25, "Olha", 2), _w(1.3, 1.5, "queijo"), _w(1.5, 1.9, "coalho"), _w(2.0, 2.1, "a", 1), _w(2.1, 2.45, "peça"),
           _w(2.75, 3.2, "somente", 1), _w(3.5, 4.6, "12,99"), _w(4.9, 5.0, "tá", 1), _w(5.0, 5.3, "bom"),
           _w(5.9, 6.2, "Corre", 2), _w(6.2, 6.4, "pra"), _w(6.4, 6.7, "feira"), _w(6.7, 6.9, "minha"), _w(6.9, 7.3, "gente")]
    return {"formato": {"w": 1080, "h": 1920}, "duracao": 12.0, "blocos": [{"id": "B1", "t0": 0.0, "t1": 12.0}], "motion": [], "sfx": [],
            "legendas": {"modelo": "legenda", "palavras": pal}}


def _com_queijo(edl):
    d = {"blocos": [{"id": "B1", "produtos": [{"nome": "Queijo coalho", "na_palavra": "queijo coalho", "preco": "R$ 12,99"}]}]}
    avisos = PF.oferta_na_palavra(d, edl, modelo="palavra_tela", props_de=lambda m, tx: {"texto": tx})
    return avisos, {m["id"]: m for m in edl["motion"]}


def test_nome_fica_ate_o_preco_quando_o_vao_e_curto():
    """Terceira rodada (filme real: uma palavra sozinha 0,54 s entre o nome e o preço). Vão de menos de 1 s: o nome não sai antes."""
    from motor.etapas import camadas as CAM
    avisos, m = _com_queijo(_edl_queijo())
    assert avisos == [] and _texto(m["oferta_B1_0"]) == "QUEIJO COALHO" and _texto(m["preco_B1_0"]) == "R$ 12,99"
    assert m["oferta_B1_0"]["ate"] == pytest.approx(m["preco_B1_0"]["de"] - CAM.FOLGA_COLISAO, abs=0.011)
    assert m["oferta_B1_0"]["ate"] - m["oferta_B1_0"]["de"] > PF.NOME_DUR + 0.5
    longe = _edl_queijo()                                                             # preço dito bem depois: o nome fica o tempo dele e sai
    for w in longe["legendas"]["palavras"][6:]:
        w[0], w[1] = w[0] + 2.0, w[1] + 2.0
    _, m2 = _com_queijo(longe)
    assert m2["oferta_B1_0"]["ate"] - m2["oferta_B1_0"]["de"] == pytest.approx(PF.NOME_DUR, abs=0.011)


def test_resto_de_frase_colado_no_nome_ou_no_preco_nao_vira_legenda():
    """Terceira rodada (item 2 da reprovação, legenda quebrada no meio do sentido): o que o nome e o preço deixam visível da MESMA
    frase («tá bom» depois do preço) não é desenhado; a frase inteira que vem depois fica."""
    edl = _edl_queijo()
    _com_queijo(edl)
    tela = _na_legenda(edl)
    assert "ta" not in tela and "bom" not in tela and "somente" not in tela and "olha" not in tela
    assert tela == ["corre", "pra", "feira", "minha", "gente"]
    assert len(edl["legendas"]["palavras"]) == 14                                  # nada sai da fala guardada
    longe = _edl_queijo()                                                          # o nome sai e sobra «somente» entre ele e o preço
    for w in longe["legendas"]["palavras"][5:]:
        w[0], w[1] = w[0] + 2.0, w[1] + 2.0
    _com_queijo(longe)
    assert "somente" not in _na_legenda(longe) and _na_legenda(longe)[-5:] == ["corre", "pra", "feira", "minha", "gente"]
    pal = longe["legendas"]["palavras"]
    sem_produto = {**longe, "motion": []}                                          # filme sem produto na palavra: a mesma lista
    assert PF.sem_sobra_de_produto(sem_produto, pal) is pal
    rotulo = {**longe, "motion": [{**m, "modelo": "rotulo"} for m in longe["motion"]]}      # preço no rótulo não cobre a legenda
    assert PF.sem_sobra_de_produto(rotulo, pal) is pal


def test_frase_inteira_ao_lado_do_preco_fica_na_legenda():
    """Só a sobra da frase engolida sai: a frase própria logo depois do preço («Tá bom.») continua."""
    edl = _edl_queijo()
    edl["legendas"]["palavras"][7:9] = [_w(4.9, 5.0, "Tá", 2), _w(5.0, 5.3, "bom")]      # agora «Tá bom.» é outra frase
    _com_queijo(edl)
    assert _na_legenda(edl)[:2] == ["ta", "bom"]


def test_pagina_de_legenda_nunca_comeca_antes_da_camada_dela():
    """Terceira rodada (filme real: três páginas de legenda sumiam com a pessoa falando). A página que
    espera a anterior sair começava 0,02 s depois da 1ª palavra dela, e o kit a deixava invisível a vida inteira."""
    pal = [_w(1.0, 1.3, "Chega"), _w(1.3, 1.6, "aqui."), _w(1.6, 1.9, "Tem", 2), _w(1.9, 2.3, "oferta"), _w(2.3, 2.6, "boa.")]
    edl = {"formato": {"w": 1080, "h": 1920}, "duracao": 6.0, "motion": [], "legendas": {"modelo": "legenda", "palavras": pal}}
    cams = _camadas_de_legenda(edl)
    assert len(cams) == 2 and cams[1]["de"] > 1.6                                   # a 2ª página espera a 1ª sair (a 1ª palavra começa em 1,6)
    for c in cams:
        assert c["props"]["palavras"][0]["i"] >= c["de"] and c["props"]["palavras"][0]["f"] >= c["props"]["palavras"][0]["i"]


@pytest.mark.parametrize("modelo", ["legenda", "legenda_adesivo"])
def test_kit_desenha_a_pagina_cuja_palavra_comeca_antes_da_camada(modelo):
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    comp = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0, "cor": "#0B0B0C",
            "camadas": [{"id": "leg2", "modelo": modelo, "de": 1.62, "ate": 2.6,
                         "props": {"palavras": [{"p": "Tem", "i": 1.6, "f": 1.9}, {"p": "oferta", "i": 1.9, "f": 2.3}], "y": 0.62, "tamanho": 94}}]}
    js = f"""
const {{ abrir }} = require("./ferramentas/comum.cjs");
(async () => {{
  const s = await abrir({json.dumps(comp)}, {{ escala: 0.5 }});
  const r = await s.page.evaluate(() => {{ window.__mk.seek(2.0);
    return [...document.querySelectorAll('[data-id="leg2"] .mk-leg')].map((x) => {{ const b = x.getBoundingClientRect(); let op = 1, n = x;
      while (n && n !== document.body) {{ op *= +getComputedStyle(n).opacity; n = n.parentElement; }}
      return {{ t: x.textContent, larg: b.right - b.left, op }}; }}); }});
  console.log(JSON.stringify({{ r, erros: s.erros }}));
  await s.fechar();
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    out = _node(js)
    assert not out["erros"] and [x["t"].upper() for x in out["r"]] == ["TEM", "OFERTA"]
    assert all(x["op"] == 1 and x["larg"] > 20 for x in out["r"]), out["r"]


def test_regua_do_dito_devolve_a_palavra_grande_com_a_quebra_de_linha_dela():
    """Terceira rodada: «BISCOITO BONO|R$ 0,39» (a barra é a quebra de linha da palavra grande) voltava «BISCOITO · R$ 0,39» e o kit
    desenhava «· R$ 0,39» na segunda linha."""
    from motor.etapas import texto_dito as TD
    edl = {"duracao": 6.0, "voz": [{"t0": 1.0, "t1": 4.0, "fonte": "C01", "texto": "tem o biscoito bom não 39 centavos"}],
           "legendas": {"palavras": [[1.0, 1.2, "tem", 0], [1.2, 1.3, "o", 0], [1.3, 1.6, "biscoito", 0], [1.6, 1.8, "Bono", 0], [2.0, 2.9, "0,39", 0]]},
           "motion": [{"id": "oferta_B1_0", "modelo": "palavra_tela", "de": 1.2, "ate": 3.0, "props": {"texto": "BISCOITO BONO|R$ 0,39"}}]}
    TD.aplicar(edl, disputadas=[{"palavra": "bono", "outra": "bom não", "t": 1.6, "fonte": "C01"}])
    assert edl["motion"][0]["props"]["texto"] == "BISCOITO|R$ 0,39"


def test_contagem_dita_antes_de_cada_item_faz_o_contador_subir_na_propria_palavra():
    falas = [FALAS[0], (4.0, "Temos suco Aurora hoje 9,99 na oferta do dia"), (9.0, "Dois Tem o café Serrano de meio quilo por 12,99 viu"),
             (14.0, "Três E o pão da Vila quentinho 49 centavos cada"), FALAS[4]]
    edl = _resolver(_com_produtos(_direcao(lista={"total": 3})), falas=falas)
    [p] = [m for m in edl["motion"] if m["modelo"] == "placar"]
    assert p["props"]["marcos"] == pytest.approx([_palavra(edl, x) for x in ("suco", "Dois", "Três")], abs=0.02)


def test_numero_dentro_de_frase_nao_e_contagem():
    def w(*ts, passo=0.34):
        return [[1.0 + passo * i, 1.3 + passo * i, t] for i, t in enumerate(ts)]
    achou = lambda pal: [(n, tx) for _, n, tx in PF.contagem_falada(pal, 0.0, 99.0, 10)]      # noqa: E731
    assert achou(w("São", "30", "segundos", "pra", "falar", "5", "ofertas")) == []
    assert achou(w("Tenho", "Refri-Brisa", "200", "ml", "49", "centavos", "e", "Dois", "reais", "o", "pão")) == []
    assert achou(w("por", "12,99", "viu", "gente", "Seis", "Tem", "mais", "oferta")) == [(6, "Seis")]          # frase de uma palavra só
    assert achou(w("viu", "gente.", "Quatro!", "Temos", "suco")) == [(4, "Quatro!")]                           # com a pontuação da transcrição
    assert achou([[1.0, 1.3, "bom"], [2.0, 2.3, "quatro"], [3.0, 3.3, "temos"]]) == [(4, "quatro")]            # minúscula, isolada por pausa
    assert achou(w("Dois", "e", "noventa", "e", "nove")) == [] and achou(w("leve", "3", "pague", "2")) == []
    assert achou([[1.0, 1.3, "viu"], [2.0, 2.3, "15"], [3.0, 3.3, "Temos"]]) == []                             # fora da lista (total 10)


# ================================================================ etiqueta do topo em tamanho de celular (item 6)
def test_rotulo_sai_com_corpo_de_celular():
    d = _direcao(linguagem="comunicado_claro")
    d["blocos"][1]["texto_tela"] = [{"texto": "OFERTA DO DIA", "na_palavra": "oferta do dia"}]
    d["blocos"][2]["texto_tela"] = [{"texto": "CAFÉ TORRADO NA HORA E MOÍDO NA LOJA", "na_palavra": "meio quilo"}]
    # (frente «dito», terceira rodada: no filme de oferta o rótulo só leva o que foi dito ou o que o dono pediu; aqui o dono pediu)
    edl = _resolver(d, pedido={"texto": "escrever café torrado na hora e moído na loja"})
    rot = {_texto(m): m for m in edl["motion"] if m["modelo"] == "rotulo"}
    assert rot["OFERTA DO DIA"]["props"]["tam"] == PF.ROTULO_TAM == 56            # antes: sem `tam`, o kit desenhava a 30 px
    longo = rot["CAFÉ TORRADO NA HORA E MOÍDO NA LOJA"]["props"]
    assert PF.ROTULO_TAM_MIN <= longo["tam"] < 56                                 # o longo encolhe para caber, até 44, antes de quebrar
    for m in rot.values():
        cx = TC.caixa_rotulo(m["props"], 1080)
        assert cx[2] <= 960 and cx[3] - cx[1] >= 28 + 44 * 1.21 - 1


def test_rotulo_que_ja_traz_o_corpo_fica_com_o_dele():
    edl = {"formato": {"w": 1080, "h": 1920}, "motion": [{"id": "a", "modelo": "rotulo", "de": 0, "ate": 2, "props": {"titulo": "AVISO", "tam": 34}},
                                                         {"id": "b", "modelo": "rotulo", "de": 3, "ate": 5, "props": {"titulo": "NOVO", "sub": "só hoje"}}]}
    PF.rotulos_de_celular(edl)
    assert edl["motion"][0]["props"]["tam"] == 34 and edl["motion"][1]["props"] == {"titulo": "NOVO", "sub": "só hoje", "tam": 56, "tamSub": 30}


# ================================================================ apoio de cena do próprio material
def test_cena_de_outro_video_do_projeto_cobre_a_palavra_do_produto_muda():
    d = _com_produtos(_direcao())
    guardada = copy.deepcopy(d)
    edl = _resolver(d, outros=[_outro_video()])
    assert d == guardada                                              # a direção guardada não ganha campo novo
    assert validar.erros("edl", edl) == []
    assert edl["fontes"]["Sa002"]["chave"] == "entrada/p_t/a002.mov" and edl["fontes"]["Sa002"].get("origem") is None
    [p] = [p for p in edl["planos"] if p["fonte"] == "Sa002"]
    assert 8.0 <= p["s0"] < 13.0 and p["som_direto_db"] is None       # o momento SEM fala que mostra o produto; nunca o som dele
    t = _palavra(edl, "suco")
    assert p["t0"] <= t < p["t1"] and 0.7 <= p["t1"] - p["t0"] <= 3.0 + 1e-6      # na palavra, sem roubar o plano de quem fala
    assert p["t1"] <= _palavra(edl, "9,99") + 0.01                    # o rosto volta no preço (receita aprovada)
    assert edl["origem"]["apoio_de_cena"] == [{"bloco": "B2", "produto": "Suco Aurora", "m": "M800.1", "arquivo": "a002", "t0": 8.0, "t1": 13.0,
                                               "desc": "Close nas caixas de suco Aurora com cartaz de preço"}]
    assert any(a.startswith("apoio de cena (B2)") for a in edl["origem"]["avisos"])
    # o café só aparece em «outra marca» e num momento que diz «sem mostrar o produto»: não entra imagem errada
    assert len([p for p in edl["planos"] if p["fonte"].startswith("S")]) == 1
    # re-resolver dá o mesmo filme
    edl2 = _resolver(copy.deepcopy(guardada), outros=[_outro_video()])
    assert edl2["planos"] == edl["planos"] and edl2["fontes"] == edl["fontes"]


def test_sem_o_outro_video_no_projeto_o_filme_segue_como_antes():
    edl = _resolver(_com_produtos(_direcao()))                        # o irmão da série só tem os vídeos dele
    assert not [p for p in edl["planos"] if p["fonte"].startswith("S")] and "apoio_de_cena" not in edl["origem"]


def test_a_palavra_que_o_diretor_ja_cobriu_fica_com_a_escolha_dele():
    d = _com_produtos(_direcao())
    d["blocos"][1]["cobertura"] = [{"m": "M01.2", "sobre": "F01.2", "na_palavra": "suco Aurora", "dur": 1.2, "efeito": "nenhum"}]
    an = analise(falas=FALAS)
    cat, _ = catalogo.montar([an], {}, "p_t")
    d2, rastro = PF.cenas_do_material(d, cat, {"a001": an, "a002": _outro_video()})
    assert d2 is d and rastro == []


def test_busca_da_cena_so_aceita_momento_sem_fala_que_mostra_o_produto():
    cands = PF.candidatos([_outro_video()])
    assert [c["t0"] for c in cands] == [8.0, 15.0]                    # fala fora; «sem mostrar o produto» fora
    assert PF.achar_cena("Suco Aurora", cands)["t0"] == 8.0
    assert PF.achar_cena("Café Serrano", cands) is None               # «café» sozinho não basta: outra marca
    milho = [{"arquivo": "a9", "t0": 1.0, "t1": 5.0, "tipo": "produto", "nota": 5, "desc": "Close em sachês de milho verde Campestre e cartaz"}]
    assert PF.achar_cena("milho verde Campestre", milho) is milho[0]
    assert PF.achar_cena("milho de pipoca Estrela", milho) is None    # só «milho» em comum
    assert PF.achar_cena("tomate", [{**milho[0], "desc": "Banca de tomates e cebolas"}]) is not None
    # a imagem nunca contradiz a fala: outra medida ou cartaz com outro preço ficam de fora
    refri = [{**milho[0], "desc": "Mão mostra refrigerante Brisa de 3L e o cartaz de R$ 7,49"}]
    assert PF.achar_cena("Refrigerante Brisa 200 ml", refri) is None and PF.achar_cena("Refrigerante Brisa 3 L", refri, "R$ 7,49") is refri[0]
    assert PF.achar_cena("Refrigerante Brisa", refri, "R$ 0,49") is None and PF.achar_cena("Refrigerante Brisa", refri) is refri[0]
    assert PF.achar_cena("Refrigerante Brisa 200 ml", [{**milho[0], "desc": "Latinha de refrigerante Brisa perto da câmera"}]) is None


# ---------------------------------------------------------------- conferência: a cena de apoio nunca mostra um rosto falando
def _video_com_locutor(rostos, fala=(8.2, "olha aqui o suco Aurora gente está muito barato hoje viu só isso mesmo pessoal")):
    o = _outro_video()
    o["visao"]["momentos"] = [{"t0": 8.0, "t1": 14.0, "tipo": "produto", "nota": 5,
                               "desc": "Locutor mostra a caixa de suco Aurora para a câmera e anuncia o preço ao microfone"}]
    o["transcricao"]["segmentos"] = analise(aid="a002", falas=[fala])["transcricao"]["segmentos"]
    o["sinais"]["rostos"] = [{"t": t, "caixas": [[0.4, 0.2, 0.2, 0.15]]} for t in rostos]
    return o


def test_momento_produto_com_rosto_falando_nao_entra_mudo():
    """Barrado: «momento sem fala» era decidido só pelo rótulo `tipo` da visão. No material real o momento «produto» tinha o locutor
    falando para a câmera o trecho inteiro: boca fora de sincronia."""
    o = _video_com_locutor([8.5, 9.5, 10.5, 11.5, 12.5, 13.5])
    assert PF.candidatos([o]) == []
    edl = _resolver(_com_produtos(_direcao()), outros=[o])
    assert not [p for p in edl["planos"] if p["fonte"].startswith("S")] and "apoio_de_cena" not in edl["origem"]
    # o mesmo rosto SEM fala por perto (mostra o produto calado) pode entrar: não há boca dizendo outra coisa
    calado = _video_com_locutor([8.5, 9.5, 10.5, 11.5, 12.5, 13.5], fala=(30.0, "outra coisa bem depois"))
    assert [(c["t0"], c["t1"]) for c in PF.candidatos([calado])] == [(8.0, 14.0)]
    # rosto pequeno ao fundo (cliente passando) não é quem fala
    fundo = _video_com_locutor([8.5, 9.5, 10.5])
    for r in fundo["sinais"]["rostos"]:
        r["caixas"] = [[0.2, 0.18, 0.05, 0.03]]
    assert [(c["t0"], c["t1"]) for c in PF.candidatos([fundo])] == [(8.0, 14.0)]


def test_momento_e_aparado_para_o_trecho_sem_rosto_e_o_plano_nao_segue_rosto():
    o = _video_com_locutor([8.5, 9.5])                                 # o locutor sai do quadro; a câmera fica no produto
    [c] = PF.candidatos([o])
    assert (c["t0"], c["t1"]) == (10.5, 14.0)                          # uma amostra depois do último rosto
    edl = _resolver(_com_produtos(_direcao()), outros=[o])
    [p] = [p for p in edl["planos"] if p["fonte"] == "Sa002"]
    assert 10.5 <= p["s0"] < 14.0 and p["som_direto_db"] is None
    assert p["seguir"] == "nao"                                        # antes: «rosto», com o enquadre no rosto de 1 s antes (y 0,275)
    assert {k[3] for k in p["enquadre"]} == {0.5} and sum(k[2] for k in p["enquadre"]) / len(p["enquadre"]) == pytest.approx(0.5)
    assert edl["origem"]["apoio_de_cena"][0]["t0"] == 10.5


# ---------------------------------------------------------------- conferência: pontuação depois do nome do produto
@pytest.mark.parametrize("fala", ["temos suco Aurora, 9,99 na oferta do dia viu", "olha o suco Aurora. Hoje 9,99 na oferta do dia",
                                  "temos Suco... Aurora, hoje 9,99 na oferta"])
def test_virgula_ou_ponto_depois_do_nome_nao_derruba_a_cena(fala):
    """Barrado: «suco Aurora» não casava com «suco Aurora, 9,99» do catálogo e a cena achada não entrava, sem aviso."""
    edl = _resolver(_com_produtos(_direcao()), outros=[_outro_video()], falas=[FALAS[0], (4.0, fala), *FALAS[2:]])
    [p] = [p for p in edl["planos"] if p["fonte"] == "Sa002"]
    assert 8.0 <= p["s0"] < 13.0 and [m for m in edl["motion"] if m["id"] == "oferta_B2_0"]


def test_cena_achada_que_nao_entra_avisa():
    # (1) a palavra do produto não está em nenhuma fala do bloco, no catálogo: vai para o rastro com o motivo, sem `m`
    an = analise(falas=FALAS)
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = _com_produtos(_direcao())
    d["blocos"][1]["falas"] = [{"id": "F01.5", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}]      # a fala errada no bloco
    d2, rastro = PF.cenas_do_material(d, cat, {"a001": an, "a002": _outro_video()})
    assert d2 is d and len(rastro) == 1 and rastro[0]["produto"] == "Suco Aurora" and "m" not in rastro[0] and "nenhuma fala do bloco" in rastro[0]["fora"]
    # (2) achada, com fala, mas o apoio não coube. O caso do filme real: a MESMA fala partida em dois blocos (`de`/`ate`); a janela da
    # cobertura é a do primeiro bloco e a palavra do segundo fica fora dela. O filme segue e o aviso diz que a imagem existe.
    falas = [FALAS[0], (4.0, "temos pão da Vila por 49 centavos cada e tem suco Aurora hoje 9,99 na oferta"),
             (11.0, "tem o café Serrano de meio quilo por 12,99 viu"), (16.0, "e aqui a turma animada com as ofertas de hoje"), (21.0, FALAS[4][1])]
    d = _direcao()
    d["blocos"][1]["falas"][0]["ate"] = "49 centavos cada"
    d["blocos"][2]["falas"] = [{"id": "F01.2", "de": "e tem suco", "ate": None, "corrigir": None, "imagem": "falante"}]
    d["blocos"][1]["produtos"] = [{"nome": "Pão da Vila", "na_palavra": "pão da Vila", "preco": "R$ 0,49"}]
    d["blocos"][2]["produtos"] = [{"nome": "Suco Aurora", "na_palavra": "suco Aurora", "preco": "R$ 9,99"}]
    d["blocos"][3]["falas"][0]["id"] = "F01.3"
    edl = _resolver(d, outros=[_outro_video()], falas=falas)
    assert not [p for p in edl["planos"] if p["fonte"].startswith("S")] and "apoio_de_cena" not in edl["origem"]
    assert any("a cena de «Suco Aurora» foi achada (a002, 8,00 a 13,00 s) e NÃO entrou" in a for a in edl["origem"]["avisos"])
    assert {m["id"] for m in edl["motion"]} >= {"oferta_B2_0", "preco_B2_0", "oferta_B3_0", "preco_B3_0"}      # nome e preço não dependem da cena


def test_video_do_proprio_catalogo_tambem_serve_de_cena_no_trecho_que_o_filme_nao_usa():
    """Conferência: num projeto comum (os dois vídeos no catálogo do filme) a busca achava 0 cenas, porque excluía todo arquivo do
    catálogo. Agora o trecho que o filme não usa também serve; o que a direção já usa (fala ou cobertura) não se repete."""
    an1, an2 = analise(falas=FALAS), _outro_video()
    cat, _ = catalogo.montar([an1, an2], {}, "p_t")
    d = _com_produtos(_direcao())
    d2, rastro = PF.cenas_do_material(d, cat, {"a001": an1, "a002": an2})
    assert [(r["produto"], r["arquivo"], r["t0"], r["t1"]) for r in rastro] == [("Suco Aurora", "a002", 8.0, 13.0)] and d2 is not d
    edl, prob = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={"a001": an1, "a002": an2}, loja=Loja(), pedido={}, trilhas=TRILHAS)
    assert prob == [] and validar.erros("edl", edl) == []
    [p] = [p for p in edl["planos"] if p["fonte"] == "Sa002"]
    assert 8.0 <= p["s0"] < 13.0 and p["som_direto_db"] is None and p["seguir"] == "nao"
    # a direção já usa esse momento como cobertura em outro bloco: a mesma imagem não entra duas vezes
    m_suco = next(m["id"] for c in cat["clipes"] if c["arquivo"] == "a002" for m in c["momentos"] if m["t0"] == 8.0)
    d["blocos"][4]["cobertura"] = [{"m": m_suco, "sobre": "F01.5", "na_palavra": "chega pra cá", "dur": 1.2, "efeito": "nenhum"}]
    assert PF.cenas_do_material(d, cat, {"a001": an1, "a002": an2}) == (d, [])
    # momento em cima de uma fala que o filme usa (o mesmo vídeo de quem fala): fora
    an1["visao"]["momentos"].append({"t0": 4.5, "t1": 6.5, "tipo": "produto", "nota": 5, "desc": "Mão mostra o pão da Vila no balcão"})
    an1["sinais"]["rostos"] = []
    assert [c for c in PF.candidatos({"a001": an1}, ocupados={"a001": [(4.0, 7.06)]}) if "pão" in c["desc"]] == []
    assert [c for c in PF.candidatos({"a001": an1}) if "pão" in c["desc"]]


# ================================================================ o diretor é avisado só no filme de oferta ou de lista
def test_linhas_do_pedido_so_no_material_com_preco_ou_lista():
    cat = "C01 F01.1 «Você tem 60 segundos para passar 10 preços. Temos suco, R $9 ,99. Tem café por 12 ,99, tá bom?»"
    linhas = PF.para_prompt(cat, {"texto": "faz um reel"})
    assert len(linhas) == 2 and "SEM `imagem`" in linhas[0] and "`lista`" in linhas[1] and "preço 2 vezes" in linhas[0]
    assert PF.para_prompt("C01 F01.1 «hoje foi um dia incrível de evento com 300 pessoas»", {"texto": "reel do evento"}) == []
    so_lista = PF.para_prompt("C01 F01.1 «a primeira dica é dormir cedo»", {"texto": "x", "serie": {"titulo": "5 dicas de sono", "foco": "dicas"}})
    assert len(so_lista) == 1 and so_lista[0].startswith("LISTA NUMERADA")
    an = analise(falas=FALAS)
    _, txt = catalogo.montar([an], {}, "p_t")
    _, _, pedido_txt = D.montar_prompt(Loja(), txt, {"texto": "reel das ofertas"})
    assert "PRODUTO NA PALAVRA" in pedido_txt
    sistema, _, sem = D.montar_prompt(Loja(), "", {"texto": "reel do evento"})
    assert "PRODUTO NA PALAVRA" not in sem and "PRODUTO NA PALAVRA" not in sistema       # o sistema (no teto) não cresceu


def test_direcao_sem_produto_de_texto_nem_lista_nao_ganha_camada():
    edl = _resolver(_direcao())
    assert not [m for m in edl["motion"] if m["modelo"] == "placar" or m["id"].startswith(("oferta_", "preco_"))]
    assert not [p for p in edl["planos"] if p["fonte"].startswith("S")]


# ================================================================ kit: o modelo `placar`
def test_player_registra_o_placar_com_cena_de_prova_e_sem_a_marca_da_casa():
    js = (KIT / "kit" / "player.js").read_text(encoding="utf-8")
    assert 'import placar from "./modelos/placar.js"' in js and re.search(r"Object\.assign\(modelos, \{ placar \}\)", js)
    assert (KIT / "cenas" / "teste-placar.json").exists()
    src = (KIT / "kit" / "modelos" / "placar.js").read_text(encoding="utf-8")
    codigo = "\n".join(ln.split("//")[0] for ln in src.splitlines())
    assert not re.search(r"creat\.?mtt|creat_mtt|logo_|marca/|aba 71", codigo, re.I)         # filme de cliente não mostra a casa
    assert "clipPath" not in codigo and "clip-path" not in codigo                            # sai inteiro: nenhuma cortina recorta algarismo
    assert "Math.random" not in codigo and "Date.now" not in codigo                          # função pura de t


def _sem_chromium():
    if not shutil.which("node"):
        return "sem node"
    if not (KIT / "node_modules" / "gsap").exists():
        return "kit sem node_modules (npm ci --omit=dev em packages/kit)"
    return None


def _node(js: str) -> dict:
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=180, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_kit_checar_a_cena_de_prova_do_placar():
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(KIT / "cenas" / "teste-placar.json")], capture_output=True, text=True,
                       timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout and ".mk-placar-placa" in r.stdout
    assert "seguro" in r.stdout and "parado" in r.stdout and "legenda-clara" in r.stdout


def test_placar_conta_no_tempo_mede_igual_ao_motor_e_sai_inteiro():
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    props = {"total": 10, "marcos": [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5], "tempo": {"de": 0.5, "ate": 5.8, "limite": 60}}
    comp = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 8.0, "cor": "#0B0B0C",
            "camadas": [{"id": "p", "modelo": "placar", "de": 0.2, "ate": 7.0, "props": props}]}
    js = f"""
const {{ abrir }} = require("./ferramentas/comum.cjs");
(async () => {{
  const s = await abrir({json.dumps(comp)}, {{ escala: 0.5 }});
  const ler = (t) => s.page.evaluate((t) => {{ window.__mk.seek(t);
    const e = document.querySelector('.mk-placar-placa'), b = e.getBoundingClientRect();
    const n = [...e.querySelectorAll('.mk-placar-n')].map((x) => x.textContent).join(''), r = [...e.querySelectorAll('.mk-placar-r')].map((x) => x.textContent).join('');
    const alt = Math.min(...[...e.querySelectorAll('.mk-placar-t')].map((x) => parseFloat(getComputedStyle(x).fontSize)));
    return {{ caixa: [b.left, b.top, b.right, b.bottom], n, r, alt, op: +getComputedStyle(e).opacity, clip: getComputedStyle(e).clipPath }}; }}, t);
  const out = {{ a: await ler(0.8), b: await ler(2.2), c: await ler(5.6), d: await ler(6.5), e: await ler(6.9), erros: s.erros }};
  console.log(JSON.stringify(out));
  await s.fechar();
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    r = _node(js)
    assert not r["erros"]
    assert (r["a"]["n"], r["b"]["n"], r["c"]["n"]) == ("0", "3", "10")              # sobe na palavra de cada item
    assert (r["a"]["r"], r["b"]["r"], r["c"]["r"], r["d"]["r"]) == ("100", "059", "055", "055")     # o que falta do minuto; para no fim do desafio
    assert r["b"]["caixa"] == pytest.approx(list(TC.caixa_placar(props)), abs=1.0)  # a caixa que a grade do motor usa é a do quadro
    assert r["b"]["alt"] >= 80                                                     # número de celular (a legenda tem 94 px)
    assert 0 < r["e"]["op"] < 1 and r["e"]["clip"] in ("none", "") and r["e"]["n"] == "10"      # saindo: some inteiro, o número completo


def test_rotulo_de_celular_que_quebra_em_duas_linhas_tem_a_caixa_do_quadro():
    """Conferência: com o corpo de celular o título de 33 a 36 letras quebra em 2 linhas no quadro; a grade contava uma (55 px a menos)."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    cams = []
    for i, t in enumerate(("OFERTA DO DIA", "CAFÉ TORRADO NA HORA E MOÍDO NA LOJA", "FATIADO NA HORA PELO ATENDENTE DA CASA")):
        edl = {"formato": {"w": 1080, "h": 1920}, "motion": [{"id": f"r{i}", "modelo": "rotulo", "de": 0.1, "ate": 3.6, "props": {"titulo": t, "x": 60, "y": 330 + 220 * i}}]}
        PF.rotulos_de_celular(edl)
        cams.append(edl["motion"][0])
    assert [TC.linhas_rotulo(c["props"]) for c in cams] == [1, 2, 2]
    comp = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0, "cor": "#0B0B0C", "camadas": cams}
    js = f"""
const {{ abrir }} = require("./ferramentas/comum.cjs");
(async () => {{
  const s = await abrir({json.dumps(comp)}, {{ escala: 0.5 }});
  const out = await s.page.evaluate(() => {{ window.__mk.seek(2.0);
    return {{ caixas: [...document.querySelectorAll('.mk-chip')].map((e) => {{ const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }}) }}; }});
  out.erros = s.erros;
  console.log(JSON.stringify(out));
  await s.fechar();
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    r = _node(js)
    assert not r["erros"] and len(r["caixas"]) == 3
    for c, real in zip(cams, r["caixas"]):
        assert list(TC.caixa_rotulo(c["props"], 1080)) == pytest.approx(real, abs=6.0), c["props"]["titulo"]


def test_placar_em_dois_cantos_tem_a_caixa_que_o_motor_calcula():
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    cont = {"total": 10, "marcos": [1.0, 2.0], "mostra": "contador", "lado": "esquerda", "tam": TC.PLACAR_TAM_CANTOS}
    rel = {"total": 10, "tempo": {"de": 0.5, "ate": 3.0, "limite": 60}, "mostra": "relogio", "lado": "direita", "tam": TC.PLACAR_TAM_CANTOS}
    comp = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0, "cor": "#0B0B0C",
            "camadas": [{"id": "c", "modelo": "placar", "de": 0.2, "ate": 3.8, "props": cont}, {"id": "r", "modelo": "placar", "de": 0.2, "ate": 3.8, "props": rel}]}
    js = f"""
const {{ abrir }} = require("./ferramentas/comum.cjs");
(async () => {{
  const s = await abrir({json.dumps(comp)}, {{ escala: 0.5 }});
  const out = await s.page.evaluate(() => {{ window.__mk.seek(2.4);
    const cx = (id) => {{ const e = document.querySelector(`[data-id="${{id}}"] .mk-placar-placa`), b = e.getBoundingClientRect(); return {{ caixa: [b.left, b.top, b.right, b.bottom], txt: e.textContent }}; }};
    return {{ c: cx("c"), r: cx("r") }}; }});
  out.erros = s.erros;
  console.log(JSON.stringify(out));
  await s.fechar();
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    r = _node(js)
    assert not r["erros"] and r["c"]["txt"] == "2/10" and r["r"]["txt"] == "0:59"
    assert r["c"]["caixa"] == pytest.approx(list(TC.caixa_placar(cont)), abs=1.0) and r["r"]["caixa"] == pytest.approx(list(TC.caixa_placar(rel)), abs=1.0)
