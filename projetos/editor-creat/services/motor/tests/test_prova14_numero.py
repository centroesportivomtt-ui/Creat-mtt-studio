"""21/12 (prova 14): número na tela que nem a fala nem o pedido dizem sai antes da entrega (o «100% OFFLINE» inventado)."""
import pytest

from motor.etapas import numero_sem_fonte as N


def _edl(titulo, fala="a empresa dele é offline e a mídia dele é boca a boca", modelo="rotulo"):
    return {"voz": [{"id": "B1", "texto": fala}],
            "motion": [{"id": "t1", "modelo": modelo, "de": 1.0, "ate": 2.0, "props": {"titulo": titulo}},
                       {"id": "c1", "modelo": "chip", "de": 1.0, "ate": 2.0, "props": {"nome": "Loja 24", "cargo": "x"}}]}


def test_tira_o_numero_inventado_e_deixa_o_resto():
    e = _edl("100% OFFLINE · SÓ NO BOCA A BOCA")
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "OFFLINE · SÓ NO BOCA A BOCA" and notas
    assert e["motion"][1]["props"]["nome"] == "Loja 24"                    # chip (crédito) fica como está
    assert any("NÚMERO SEM FONTE" in r for r in e["qa"]["riscos"])


def test_numero_dito_na_fala_ou_no_pedido_fica():
    e = _edl("100% OFFLINE", fala="a gente é cem por cento offline")
    assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == "100% OFFLINE"
    e2 = _edl("ARROZ R$ 9,99", fala="o arroz está barato")
    assert N.aplicar(e2, pedido="Oferta: arroz por R$ 9,99") == [] and e2["motion"][0]["props"]["titulo"] == "ARROZ R$ 9,99"


def test_camada_que_fica_sem_texto_sai():
    e = _edl("300%")
    N.aplicar(e)
    assert [m["id"] for m in e["motion"]] == ["c1"]


def test_plano_menor_que_um_quadro_e_engolido_pelo_vizinho():
    # 21/12 (prova 15, v46): P50 de 0,029 s derrubou a montagem 3 vezes ("plano P50 sem quadros")
    from motor.etapas.montagem import engolir_planos_minimos
    edl = {"planos": [{"id": "P49", "t0": 80.0, "t1": 86.4168, "s0": 10.0, "vel": 1.1},
                      {"id": "P50", "t0": 86.4168, "t1": 86.4454, "s0": 1063.8, "vel": 1.1},
                      {"id": "P51", "t0": 86.4454, "t1": 88.4628, "s0": 370.34, "vel": 1.0}]}
    assert engolir_planos_minimos(edl)
    assert [p["id"] for p in edl["planos"]] == ["P49", "P51"] and edl["planos"][0]["t1"] == 86.4454
    primeiro = {"planos": [{"id": "A", "t0": 0.0, "t1": 0.02, "s0": 5.0}, {"id": "B", "t0": 0.02, "t1": 3.0, "s0": 7.0, "vel": 1.0}]}
    engolir_planos_minimos(primeiro)
    assert primeiro["planos"] == [{"id": "B", "t0": 0.0, "t1": 3.0, "s0": 6.98, "vel": 1.0}]


def test_preco_falado_partido_pela_transcricao_fica_na_tela():
    """21/12 (Super Kal do açougue): a fala «por 34 99kg» é o preço R$ 34,99; o cartão «R$ 34,99 O KG» tinha virado «O KG»."""
    import pytest
    for fala in ("aqui você vai encontrar ele por 34 99kg", "sai por 34 e 99", "por trinta e quatro e noventa e nove o quilo",
                 "por 34,99 o quilo", "34 reais e 99"):
        e = _edl("R$ 34,99 O KG", fala=fala)
        assert N.aplicar(e) == [], fala
        assert e["motion"][0]["props"]["titulo"] == "R$ 34,99 O KG"
    assert N._precos_ditos("levei 2 em 2024 e paguei 15") == set() or 2.2 not in N._precos_ditos("levei 2 em 2024 e paguei 15")
    e = _edl("R$ 39,99 O KG", fala="aqui você vai encontrar ele por 34 99kg")       # outro preço: não é o que foi dito
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]                 # «O KG» sozinho não fica: a camada sai
    e = _edl("SÓ R$ 5 CADA", fala="é barato")
    N.aplicar(e)
    assert [m["id"] for m in e["motion"]] == ["c1"]
    e = _edl("PERU SADIA 12 KG", fala="é o peru")
    N.aplicar(e)
    # 22/12: o número que ninguém disse leva a unidade dele junto («PERU SADIA KG» ia para a tela); o produto, dito, fica
    assert e["motion"][0]["props"]["titulo"] == "PERU SADIA"


def test_preco_cortado_na_tela_ganha_os_centavos_da_fala():
    """21/12 (batida de loja do Super Kal): a fala diz «ela tá ali de 61 99» e o cartão saiu «SÓ 61 REAIS» (preço menor que o da loja)."""
    fala = "Império é o seguinte ela tá ali de 61 99 só que ela é a garrafa grande ela não é uns 275 ml não"
    e = _edl("SÓ 61 REAIS", fala=fala)
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "SÓ 61,99 REAIS" and len(notas) == 1 and "centavos" in notas[0]
    assert e["origem"]["preco_completado"] and "numero_sem_fonte" not in e["origem"]
    for tela, sai in (("R$ 61", "R$ 61,99"), ("POR R$ 61 A CAIXA", "POR R$ 61,99 A CAIXA"), ("61 reais", "61,99 reais")):
        e = _edl(tela, fala=fala)
        N.aplicar(e)
        assert e["motion"][0]["props"]["titulo"] == sai, tela
    for tela in ("R$ 61,99", "SÓ 61,99", "275 ML"):                       # já completo, ou não é preço: fica como está
        e = _edl(tela, fala=fala)
        assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == tela, tela
    e = _edl("61 GARRAFAS", fala=fala)                                    # sem marca de preço não vira preço
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "61 GARRAFAS"


def test_inteiro_dito_sozinho_ou_com_centavos_diferentes_nao_e_completado():
    assert N._precos_cortados("custa 61 99 a caixa") == {61: "61,99"}
    assert N._precos_cortados("custa 61 99 e são 61 garrafas") == {}       # o inteiro também é dito sozinho
    assert N._precos_cortados("era 61 99 e agora 61 49") == {}             # centavos diferentes: não dá para saber qual
    assert N._precos_cortados("sai por 34 reais e 99, só 34,99") == {34: "34,99"}
    assert N._precos_cortados("por 10 00") == {}
    e = _edl("R$ 61", fala="custa 61 99 e são 61 garrafas")
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "R$ 61"


# ---------------------------------------------------------------- 22/12: o número que sai leva junto o que só existia por causa dele
@pytest.mark.parametrize("titulo,fica", [
    ("ARROZ 5 KG", "ARROZ"),                              # antes: «ARROZ KG»
    ("ARROZ TIPO 1", "ARROZ"),                            # antes: «ARROZ TIPO»
    ("ARROZ 5KG INTEGRAL", "ARROZ INTEGRAL"),
    ("ARROZ DE 5 KG", "ARROZ"),                           # a ligação que só existia por causa do peso
    ("ARROZ DE 5 KG NA GÔNDOLA", "ARROZ NA GÔNDOLA"),
    ("FEIJÃO POR 9 REAIS", "FEIJÃO"),                     # antes: «FEIJÃO POR REAIS»
    ("FEIJÃO R$ 7,99 O KG", "FEIJÃO"),                    # antes: «FEIJÃO O KG»
    ("FEIJÃO 1KG R$ 7,99 CADA", "FEIJÃO"),
    ("ARROZ TIPO 1 · 5 KG", "ARROZ"),                     # a parte que fica vazia sai com o separador dela
    ("09/12 · ARROZ NA GÔNDOLA", "ARROZ NA GÔNDOLA"),     # antes: «/· ARROZ NA GÔNDOLA»
    ("OS 3 MELHORES GRÃOS", "OS MELHORES GRÃOS"),         # o artigo é do nome que vem depois: fica
    ("PARCELE EM ATÉ 3 VEZES SEM JUROS", "PARCELE SEM JUROS"),   # 23/12: sem o número, «VEZES» não diz nada
    ("LEVE 3 PICANHAS", "LEVE PICANHAS"),
    ("MAIS DE 500 CLIENTES", "CLIENTES"),                 # a conta sai com o número
])
def test_o_numero_que_sai_leva_a_unidade_o_tipo_e_a_ligacao_dele(titulo, fica):
    from motor.etapas import texto_dito as TD
    e = _edl(titulo, fala="o arroz e o feijão estão na gôndola")
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == fica and notas and f"-> «{fica}»" in notas[0]
    assert TD.bem_formado(fica, titulo)


@pytest.mark.parametrize("titulo", ["TUDO POR R$ 1,99", "SÓ 5 KG", "R$ 34,99 O KG", "A PARTIR DE R$ 9,99"])
def test_o_que_sobra_sem_dizer_nada_sai_com_a_camada(titulo):
    e = _edl(titulo, fala="o arroz e o feijão estão na gôndola")
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]         # nunca «TUDO POR», «TUDO» nem «O KG» na tela


def test_numero_dito_fica_com_a_unidade_e_o_texto_nao_muda_uma_letra():
    for titulo, fala in (("ARROZ  5 KG", "leva o arroz de 5 quilos"), ("ARROZ TIPO 1", "arroz tipo 1"), ("FEIJÃO R$ 7,99 O KG", "o feijão sai por 7,99 o quilo"),
                         ("3 LOJAS · 5 ANOS", "são 3 lojas em 5 anos")):
        e = _edl(titulo, fala=fala)
        assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == titulo
    e = _edl("3 LOJAS NA CIDADE", fala="temos lojas na cidade")              # o nome depois do número não é unidade: fica
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "LOJAS NA CIDADE"


# ---------------------------------------------------------------- 22/12 (conferência da frente)
GRAOS = "o arroz e o feijão estão na gôndola"


def _linhas(linha, chave="linhas", modelo="gancho"):
    return {"voz": [{"id": "B1", "texto": GRAOS}], "motion": [{"id": "g1", "modelo": modelo, "de": 0.0, "ate": 2.0, "props": {chave: [linha]}}]}


@pytest.mark.parametrize("titulo,fica", [
    ("*3* GRÃOS NA GÔNDOLA", "GRÃOS NA GÔNDOLA"),          # antes: «* * GRÃOS NA GÔNDOLA» (no kit, a linha inteira na cor de destaque)
    ("ARROZ *5 KG*", "ARROZ"),                              # antes: «ARROZ * *»
    ("ARROZ *5* KG", "ARROZ"),                              # a unidade que a marcação separava do número sai com ele
    ("FEIJÃO *R$ 7,99* O KG", "FEIJÃO"),                    # antes: «FEIJÃO * * O KG»
    ("FEIJÃO COM *10%* OFF", "FEIJÃO"),                     # antes: «FEIJÃO COM * * OFF»
    ("FEIJÃO ~R$ 9,99~ *R$ 7,99*", "FEIJÃO"),               # antes: «FEIJÃO ~ ~ * *»
    ("*TOP 3* GRÃOS", "*TOP* GRÃOS"),                       # o destaque que ainda tem palavra fecha em volta dela (antes: «*TOP * GRÃOS»)
    ("FEIJÃO R$ *7*,99", "FEIJÃO"),                         # o destaque que parte o número no meio: julgado inteiro (antes: «FEIJÃO R$ * *»)
    ("*ARROZ* 5 KG", "*ARROZ*"),                            # o destaque do nome não é mexido
])
def test_numero_destacado_que_sai_nao_deixa_a_marcacao_vazia(titulo, fica):
    from motor.etapas import texto_dito as TD
    e = _edl(titulo, fala=GRAOS)
    assert N.aplicar(e) and e["motion"][0]["props"]["titulo"] == fica
    for chave, modelo in (("linhas", "gancho"), ("cta", "fecho")):          # as listas do gancho e do fecho, que o kit lê com `palavras()`
        e = _linhas(titulo, chave, modelo)
        N.aplicar(e)
        (linha,) = e["motion"][0]["props"][chave]
        assert linha == fica and "* *" not in linha and "**" not in linha and linha.count("*") % 2 == 0 and "~" not in linha
        assert TD.bem_formado(linha, titulo)


def test_o_destaque_que_o_kit_le_abre_e_fecha_na_mesma_palavra():
    """A conta do kit (`kit/nucleo.js`, `palavras()`): a palavra que começa por «*» abre o destaque e só a que acaba em «*» fecha.
    «* *» são duas palavras que abrem e nunca fecham: o resto da linha sai na cor de destaque."""
    def destaques(linha):
        aberto, out = False, []
        for t in linha.split():
            d = aberto
            if t.startswith("*") and t.endswith("*") and len(t) > 1:
                d = True
            elif t.startswith("*"):
                d = aberto = True
            elif t.endswith("*") and aberto:
                d, aberto = True, False
            out.append(d)
        return out
    assert destaques("* * GRÃOS NA GÔNDOLA") == [True] * 5                 # o defeito: a linha inteira em destaque
    for titulo in ("*3* GRÃOS NA GÔNDOLA", "FEIJÃO COM *10%* OFF", "ARROZ *5 KG* NA GÔNDOLA", "OS *3* GRÃOS"):
        e = _linhas(titulo)
        N.aplicar(e)
        assert not any(destaques(e["motion"][0]["props"]["linhas"][0])), titulo   # sem o número destacado, nada fica em destaque


@pytest.mark.parametrize("titulo,fica", [
    ("ABERTO ATÉ 22H", "ABERTO"),                           # antes: «ABERTO H»
    ("ABERTO ATÉ 22H30", "ABERTO"),
    ("ABERTO ATÉ 22:30", "ABERTO"),
    ("FORNO POR 40 MIN", "FORNO"),                          # antes: «FORNO POR MIN»
    ("FORNO A 200°C", "FORNO"),                             # antes: «FORNO A °C»
    ("200 GRAUS NO FORNO", "NO FORNO"),                     # antes: «GRAUS NO FORNO»
    ("30 MIN NO FORNO", "NO FORNO"),                        # antes: «MIN NO FORNO»
    ("ABERTO 24 HORAS", "ABERTO"),                          # antes: «ABERTO HORAS»
    ("ARROZ 4 KG · 3 HORAS DE FORNO", "ARROZ · FORNO"),     # antes: «ARROZ · HORAS DE FORNO»
    ("HÁ 20 ANOS NA GÔNDOLA", "NA GÔNDOLA"),                # antes: «HÁ ANOS NA GÔNDOLA», que afirma o que ninguém disse
    ("FEIJÃO COM 10% OFF", "FEIJÃO"),                       # antes: «FEIJÃO COM OFF»
    ("FEIJÃO KG R$ 7,99", "FEIJÃO"),                        # antes: «FEIJÃO KG»
    ("FEIJÃO O KG POR R$ 7,99", "FEIJÃO"),                  # antes: «FEIJÃO O KG»
    ("FEIJÃO|R$ 7,99|O KG", "FEIJÃO"),                      # a unidade na parte vizinha sai com o preço (antes: «FEIJÃO |O KG»)
    ("VITAMINA B12", "VITAMINA"),                           # antes: «VITAMINA B»
    ("4 KG DE ARROZ", "ARROZ"),                             # o buraco no começo leva o «de» da medida (antes a camada saía inteira)
    ("SÓ 2 KG DE FEIJÃO", "FEIJÃO"),
    ("FEIJÃO A R$ 7,99 SÓ HOJE", "FEIJÃO SÓ HOJE"),          # antes: «FEIJÃO A SÓ HOJE»
])
def test_medida_de_tempo_distancia_temperatura_e_codigo_saem_com_o_numero(titulo, fica):
    from motor.etapas import texto_dito as TD
    e = _edl(titulo, fala=GRAOS)
    notas = N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == fica and notas and f"-> «{fica}»" in notas[0]
    assert TD.bem_formado(fica, titulo)


@pytest.mark.parametrize("titulo", ["DAS 7H ÀS 22H", "DAS 8 ÀS 20 H", "HÁ 20 ANOS", "A 5 KM DE VOCÊ", "2ª A SÁBADO", "3 EM 1", "50% OFF", "24 HORAS", "EM 5 MIN",
                                    "1 A CADA 3", "*5 KG*", "*R$ 7,99* O KG"])
def test_texto_montado_em_volta_do_numero_sai_inteiro(titulo):
    e = _edl(titulo, fala=GRAOS)                             # nunca «DAS H ÀS H», «ÀS H», «HÁ ANOS», «EM 1», «OFF», «HORAS», «* *»
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]


def test_faixa_de_numeros_e_uma_medida_so_e_o_numero_dito_fica_com_a_medida():
    e = _edl("ARROZ DE 1 A 2 KG", fala="leva um arroz pra casa")            # o «1» é dito, o «2 KG» não: antes ficava «ARROZ DE 1»
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "ARROZ"
    e = _edl("DE 2 A 3 KG DE ARROZ", fala="o arroz de 3 quilos")            # metade de uma faixa não tem conserto
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]
    e = _edl("ARROZ 5 KG POR R$ 9,99", fala="o arroz de 5 quilos")           # a unidade do peso dito não sai com o preço
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "ARROZ 5 KG"
    for titulo, fala in (("ABERTO ATÉ 22H", "a loja fica aberta até as 22 horas"), ("FORNO A 200°C", "forno a 200 graus"), ("VITAMINA B12", "tem vitamina b 12"),
                         ("ABERTO ATÉ 22H30", "aberto até as 22"), ("ABERTO ATÉ 22:30", "aberto até as 22"),   # os minutos são da hora dita
                         ("FEIJÃO COM 10% OFF", "o feijão com 10 por cento de desconto")):
        e = _edl(titulo, fala=fala)
        assert N.aplicar(e) == [] and e["motion"][0]["props"]["titulo"] == titulo   # dito: não muda uma letra


def test_linhas_sao_uma_frase_so_e_o_fecho_nao_fica_sem_convite():
    # a linha que sai não deixa a de cima pendurada: antes o fecho ia para a tela com «PICANHA COM» (e, no kit, «OFF» em destaque)
    e = {"voz": [{"id": "B1", "texto": GRAOS}], "origem": {"marca": {"nome": "Mercado Bom"}},
         "motion": [{"id": "fecho", "modelo": "fecho", "de": 8.0, "ate": 10.0, "props": {"cta": ["FEIJÃO COM", "*10%* OFF"], "apoio": "Na gôndola", "logo": "m.svg"}},
                    {"id": "g1", "modelo": "gancho", "de": 0.0, "ate": 2.0, "props": {"linhas": ["O FEIJÃO DE", "5 KG"]}},
                    {"id": "g2", "modelo": "gancho", "de": 2.0, "ate": 4.0, "props": {"linhas": ["OS 3", "MELHORES GRÃOS"]}}]}
    notas = N.aplicar(e)
    por_id = {m["id"]: m["props"] for m in e["motion"]}
    assert por_id["fecho"]["cta"] == ["*MERCADO BOM*"] and por_id["fecho"]["apoio"] == "Na gôndola"       # o fecho fica, com o nome da marca
    assert "g1" not in por_id                                                 # «O FEIJÃO DE» sozinho não é frase: a camada sai
    assert por_id["g2"]["linhas"] == ["MELHORES GRÃOS"]                       # a linha que fica de pé sozinha fica
    assert any("não eram uma frase inteira" in n for n in notas) and any("o convite do fecho virou «MERCADO BOM»" in n for n in notas)
    e["origem"] = {}                                                          # sem marca (EDL antigo): o convite que não afirma nada
    e["motion"] = [{"id": "fecho", "modelo": "fecho", "de": 8.0, "ate": 10.0, "props": {"cta": ["50% OFF"], "apoio": "Na gôndola"}}]
    N.aplicar(e)
    from motor.etapas import texto_dito as TD
    assert e["motion"][0]["props"]["cta"] == TD.CONVITE_NEUTRO


@pytest.mark.parametrize("titulo,fica", [
    ("FEIJÃO\n*3* GRÃOS", "FEIJÃO\nGRÃOS"),                 # a quebra de linha não vira espaço (antes: «FEIJÃO GRÃOS», uma linha só)
    ("FEIJÃO|R$ 7,99 NA GÔNDOLA", "FEIJÃO|NA GÔNDOLA"),     # o espaço em volta do número não entra no separador (antes: «FEIJÃO| NA GÔNDOLA»)
    ("ARROZ | 5 KG | FEIJÃO 3 KG", "ARROZ | FEIJÃO"),
    ("FEIJÃO\n5 KG\nNA GÔNDOLA", "FEIJÃO\nNA GÔNDOLA"),
])
def test_o_separador_volta_como_o_diretor_escreveu(titulo, fica):
    e = _edl(titulo, fala=GRAOS)
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == fica


def test_marcacao_que_perde_o_par_e_metade_de_faixa_no_meio_do_texto():
    e = _edl("5 KG *DE ARROZ*", fala=GRAOS)                  # o «de» da medida levava o asterisco que abria: sem o par, o destaque sai
    N.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "ARROZ"
    e = _edl("ARROZ DE 2 A 3 KG", fala="o arroz de 3 quilos")                # nunca «ARROZ A 3 KG»: metade de uma faixa não tem conserto
    assert N.aplicar(e) and [m["id"] for m in e["motion"]] == ["c1"]


@pytest.mark.parametrize("texto", ["EM 10 PARCELAS", "LEVE 3 PAGUE 2", "COMPRE 2 LEVE 3", "LEVE 3, PAGUE 2", "LEVE 3|PAGUE 2", "LEVE 3 KG E PAGUE 2", "PARCELE EM 3 VEZES"])
def test_frase_que_so_existe_com_o_numero_sai_inteira(texto):
    """23/12: sem os números sobrava «EM PARCELAS» e «LEVE PAGUE» na tela."""
    from motor.etapas.numero_sem_fonte import _limpar
    assert _limpar(texto, set())[0] == ""
    assert _limpar(texto, {2.0, 3.0, 10.0}) == (texto, [])       # ditos: ficam
