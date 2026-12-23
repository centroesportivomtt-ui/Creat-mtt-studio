"""22/12: só vai para a tela o que foi dito com certeza (`motor/etapas/texto_dito.py`). Tudo aqui é dado sintético (um mercado e um
açougue de mentira): o texto de tela que afirma o que ninguém disse sai, e a palavra em que os dois ouvidos discordam não sobe."""
import copy
import json
import types

import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, conserto_local as CL, ouvido_cerebro as OC, resolvedor, texto_dito as TD
from motor.etapas.qa import fatos as QF
from motor.memoria.loja import Loja

FALA = "hoje tem arroz na promoção por 9,99 e o feijão sai por apenas 7,99 só aqui no Mercado Bom"
CHURRASCO = "o salzinho de parrilla botou na brasa as carnes selecionadas pra um churrasquinho e contrafilé bovino"
BASTIDOR = "a gente grava o dia inteiro e monta o filme de noite"            # filme que não vende nada: o nome de quadro é da direção


def _edl(motion, fala=FALA, sfx=None, marca=None):
    e = {"duracao": 20.0, "voz": [{"id": "B1.0", "bloco": "B1", "fonte": "C01", "s0": 0.0, "s1": 10.0, "t0": 0.0, "t1": 10.0, "vel": 1.0, "texto": fala}],
         "motion": motion, "sfx": sfx or [], "legendas": {"palavras": []}}
    if marca:
        e["origem"] = {"marca": {"nome": marca, "slug": marca.lower().replace(" ", "-")}}
    return e


def _rot(texto, i="t1", modelo="rotulo", chave="titulo"):
    return {"id": i, "modelo": modelo, "de": 1.0, "ate": 3.0, "props": {chave: texto}}


def _fecho(apoio):
    return {"id": "fecho", "modelo": "fecho", "de": 18.0, "ate": 20.0, "props": {"cta": ["VEM PRO", "*MERCADO BOM*"], "apoio": apoio, "logo": "m.svg"}}


# ---------------------------------------------------------------- item 7 da reprovação: a frase que ninguém disse
def test_afirmacao_que_ninguem_disse_sai_do_fecho_e_o_convite_fica():
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    notas = TD.aplicar(e)
    assert e["motion"][0]["props"]["apoio"] == "" and e["motion"][0]["props"]["cta"] == ["VEM PRO", "*MERCADO BOM*"]
    assert len(notas) == 1 and "imbativeis" in notas[0] and "ninguém disse" in notas[0]
    assert e["origem"]["texto_dito"]["regua"] == TD.REGUA and e["origem"]["texto_dito"]["tirados"] == notas
    assert notas[0] in e["origem"]["avisos"] and any("TEXTO NÃO DITO" in r for r in e["qa"]["riscos"])
    assert TD.aplicar(e) == []                                             # passar de novo não mexe em mais nada


def test_a_mesma_frase_fica_quando_a_fala_ou_o_dono_dizem():
    dita = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")], fala=FALA + " com preços imbatíveis")
    assert TD.aplicar(dita) == [] and dita["motion"][0]["props"]["apoio"] == "PREÇOS IMBATÍVEIS SEMPRE"
    pedida = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    assert TD.aplicar(pedida, {"texto": "reel das ofertas", "obrigatorio": ["dizer que o preço é imbatível"]}) == []
    ajuste = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    assert TD.aplicar(ajuste, {"texto": "reel", "_ajustes_do_dono": ["põe no fim: preços imbatíveis sempre"]}) == []


def test_o_arroba_e_a_parte_dita_ficam_quando_so_um_pedaco_cai():
    e = _edl([_fecho("OFERTAS RELÂMPAGO · @mercadobom")])
    TD.aplicar(e)
    assert e["motion"][0]["props"]["apoio"] == "@mercadobom"


@pytest.mark.parametrize("texto,fala", [
    ("PROMOÇÃO DO ARROZ", FALA), ("OFERTAS DE HOJE", FALA),                 # sinônimo do mesmo grupo: a fala diz «promoção»
    ("SÓ AQUI", FALA), ("SÓ NO MERCADO BOM", FALA),                         # «só aqui» foi dito
    ("SÓ R$ 9,99", FALA), ("APENAS R$ 7,99", FALA), ("FEIJÃO R$ 7,99", FALA),   # «só» antes do preço é o jeito de dizer o preço
    ("SAL DE PARRILLA NA BRASA", CHURRASCO), ("CARNE SELECIONADA", CHURRASCO),  # diminutivo, plural, acento
    ("CHURRASCÃO", CHURRASCO), ("NA BRASA: A PARRILLA", CHURRASCO),         # aumentativo; as mesmas palavras em outra ordem
    ("DIRETO PRO FORNO", CHURRASCO), ("DESAFIO ACEITO", BASTIDOR),          # nome de quadro: não afirma nada (no filme de oferta só fica se foi dito)
    ("HORA DO CHURRASCO", CHURRASCO),                                       # moldura de título em volta do que foi dito
])
def test_o_que_foi_dito_fica_como_esta(texto, fala):
    e = _edl([_rot(texto)], fala=fala)
    antes = copy.deepcopy(e)
    assert TD.aplicar(e, registrar=False) == [] and e == antes


def test_marca_vocabulario_e_tarja_valem_como_ditos():
    e = _edl([_rot("ARROZ ZIRBEL NO MERCADO BOM"), {"id": "c", "modelo": "chip", "de": 0, "ate": 2, "props": {"nome": "PREGO", "cargo": "AÇOUGUEIRO"}},
              _rot("ARROZ DO PREGO", i="t2")], marca="Mercado Bom")
    assert TD.aplicar(e, vocabulario=[{"de": "zirbéu", "para": "Zirbel"}]) == []
    assert sorted(e["origem"]["texto_dito"]["de_fora"]) == ["prego", "zirbel"]          # o que veio de fora da fala fica anotado
    sem = _edl([_rot("ARROZ ZIRBEL")])
    assert TD.aplicar(sem) and sem["motion"][0]["props"]["titulo"] == "ARROZ"     # sem o vocabulário, «zirbel» é palavra que ninguém disse


def test_rotulo_de_produto_com_palavra_que_ninguem_disse_sai():
    e = _edl([_rot("CONTRAFILÉ RESERVA"), _rot("PICANHA", i="t2"), _rot("ARROZ PREMIUM", i="t3", modelo="palavra_tela", chave="texto"),
              _rot("CONTRAFILÉ BOVINO", i="t4")],
             fala=CHURRASCO + " e arroz", sfx=[{"t": 1.0, "som": "texto", "g": -12, "pan": 0}] * 4)
    notas = TD.aplicar(e)
    # o nome dito fica e só o atributo que ninguém disse sai; o produto que ninguém disse sai inteiro, com o som dele
    assert {m["id"]: m["props"].get("titulo") or m["props"].get("texto") for m in e["motion"]} == {"t1": "CONTRAFILÉ", "t3": "ARROZ", "t4": "CONTRAFILÉ BOVINO"}
    assert len(e["sfx"]) == 3
    assert any("reserva" in n for n in notas) and any("picanha" in n for n in notas) and any("premium" in n for n in notas)


def test_titulo_criativo_so_perde_a_linha_que_afirma():
    g = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["O AÇOUGUE", "RESOLVE", "COM PICANHA GRÁTIS"], "y": 0.4}}
    e = _edl([g], fala=CHURRASCO)
    TD.aplicar(e)
    assert e["motion"][0]["props"]["linhas"] == ["O AÇOUGUE", "RESOLVE"]
    so = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["A MELHOR OFERTA"], "troca": {"de": "OFERTA", "para": "PICANHA"}}}
    e = _edl([so], fala=CHURRASCO)
    notas = TD.aplicar(e)
    assert e["motion"] == [] and any("saiu do filme" in n for n in notas)   # nenhuma linha sobrou: o título sai
    hoje = _edl([{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["HOJE TEM", "CHURRASCO"]}}], fala=CHURRASCO)
    TD.aplicar(hoje)
    assert hoje["motion"][0]["props"]["linhas"] == ["CHURRASCO"]            # «hoje» ninguém disse


def _gancho(*linhas):
    return {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": list(linhas)}}


def test_comparativo_so_e_afirmacao_quando_o_titulo_fala_de_comercio():
    for linhas in (("QUAL A SUA", "MAIOR DOR?"), ("A MELHOR PARTE", "VEM AGORA"), ("O ÚNICO JEITO",)):      # jeito de falar: fica
        e = _edl([_gancho(*linhas)], fala="vem pra cá")
        assert TD.aplicar(e, registrar=False) == [] and e["motion"][0]["props"]["linhas"] == list(linhas)
    e = _edl([_gancho("O MELHOR", "AÇOUGUE", "DA CIDADE")], fala=CHURRASCO)                              # a outra linha fala de comércio
    TD.aplicar(e)
    assert e["motion"][0]["props"]["linhas"] == ["AÇOUGUE"]                 # «da cidade» é o alcance da afirmação: também ninguém disse
    e = _edl([_gancho("A CARNE", "DO MENOR PREÇO")], fala=CHURRASCO)
    TD.aplicar(e)
    assert e["motion"][0]["props"]["linhas"] == ["A CARNE"]
    dito = _edl([_gancho("O MELHOR", "AÇOUGUE", "DA CIDADE")], fala=CHURRASCO + " é o melhor da cidade")
    assert TD.aplicar(dito, registrar=False) == []
    marca = _edl([_gancho("O MAIOR", "MERCADO BOM")], fala="vem pra cá", marca="Mercado Bom")
    TD.aplicar(marca)
    assert marca["motion"][0]["props"]["linhas"] == ["MERCADO BOM"]
    # o nome da marca da peça, sozinho, já faz o título falar de comércio (sem a marca, «O MAIOR ZIRBEL» é só um título)
    da_marca = _edl([_gancho("O MAIOR", "ZIRBEL")], fala="vem pra cá", marca="Zirbel")
    TD.aplicar(da_marca)
    assert da_marca["motion"][0]["props"]["linhas"] == ["ZIRBEL"]
    assert TD.aplicar(_edl([_gancho("O MAIOR", "ZIRBEL")], fala="vem pra cá"), registrar=False) == []


def test_titulo_que_fica_sem_pe_nem_cabeca_sai_inteiro():
    e = _edl([_gancho("QUEM TEM O", "MENOR PREÇO?")], fala=CHURRASCO)
    notas = TD.aplicar(e)
    assert e["motion"] == [] and any("saiu do filme" in n for n in notas)   # sobraria «QUEM TEM O»
    assert TD.pendurado(["QUEM TEM O"]) and TD.pendurado(["DA CIDADE"]) and not TD.pendurado(["AÇOUGUE", "DA CIDADE"]) and not TD.pendurado(["10 OFERTAS", "EM 60"])


def test_cartoes_guardam_o_que_ainda_vale():
    tipo = {"id": "tese_B1", "modelo": "cartao_tipo", "de": 5.0, "ate": 7.0,
            "props": {"partes": ["CHURRASCO", "O MELHOR DA CIDADE", "NA BRASA"], "tempos": [5.0, 5.4, 5.8], "cor": "preto"}}
    num = {"id": "n1", "modelo": "cartao_numero", "de": 8.0, "ate": 9.0, "props": {"linha": "PICANHA A", "numero": "10"}}
    e = _edl([tipo, num], fala=CHURRASCO)
    TD.aplicar(e)
    assert e["motion"][0]["props"]["partes"] == ["CHURRASCO", "NA BRASA"] and e["motion"][0]["props"]["tempos"] == [5.0, 5.8]
    assert e["motion"][1]["props"] == {"linha": "", "numero": "10"}        # o cartão é o número: fica, sem a linha que ninguém disse
    fecho = _fecho(None)
    fecho["props"]["cta"] = ["A MELHOR OFERTA"]
    e = _edl([fecho], fala=CHURRASCO, marca="Mercado Bom")
    TD.aplicar(e)
    assert e["motion"][0]["props"]["cta"] == ["*MERCADO BOM*"]             # o fecho nunca fica sem convite (o kit poria o texto de exemplo)


# ---------------------------------------------------------------- a palavra em que os dois ouvidos discordam
LOMBO = "temos o chã de fora que é uma carne muito boa pra lombo"
DISPUTA = [{"palavra": "lombo", "outra": "longo", "t": 4.0, "fonte": "C01"}]


def test_palavra_disputada_nao_vai_para_a_tela_e_o_resto_do_texto_fica():
    tr = {"id": "hftr1", "modelo": "transicao", "de": 9.0, "ate": 10.0, "props": {"hf": "hf_tr_colagem", "corte": 9.5, "texto": "CHÃ DE FORA · LOMBO"}}
    e = _edl([_rot("CHÃ DE FORA · LOMBO"), tr, _rot("LOMBO", i="t2", modelo="palavra_tela", chave="texto")], fala=LOMBO)
    livre = copy.deepcopy(e)
    notas = TD.aplicar(e, disputadas=DISPUTA)
    assert e["motion"][0]["props"]["titulo"] == "CHÃ DE FORA" and e["motion"][1]["props"]["texto"] == "CHÃ DE FORA"
    assert [m["id"] for m in e["motion"]] == ["t1", "hftr1"] and "os dois ouvidos discordam" in notas[0] and "longo" in notas[0]
    assert e["origem"]["texto_dito"]["disputadas"] == DISPUTA
    assert TD.aplicar(livre, registrar=False) == []                         # sem disputa, «lombo» foi dito: fica
    # a disputa guardada no EDL vale para quem confere depois sem as análises (montagem, conserto, conferência)
    depois = _edl([_rot("LOMBO SUÍNO")], fala=LOMBO + " suíno")
    depois["origem"] = {"texto_dito": {"regua": TD.REGUA, "disputadas": DISPUTA}}
    assert TD.aplicar(depois) and depois["motion"] == []
    pedido = _edl([_rot("CHÃ DE FORA · LOMBO")], fala=LOMBO)
    assert TD.aplicar(pedido, "quero o lombo e o chã de fora no vídeo", disputadas=DISPUTA) == []      # o dono escreveu a palavra


@pytest.mark.parametrize("de,para,disputa", [
    ("longo,", "lombo", ["lombo"]), ("Liga Linha Zarge", "galinha Zaggi", ["zaggi"]), ("Sonduria", "ação do dia", ["acao", "dia"]),
    ("bom bom", "Bombom", []), ("zugine,", "Zugini,", []), ("para a", "pra", []), ("está", "tá", []),     # a mesma palavra, outra grafia
    ("R 49 00", "49 centavos", []), ("tem um Coca Cola", "é, tenho Coca-Cola", []), ("Mini nada", "meninada", []), ("", "é", []),
])
def test_o_que_e_disputa_entre_os_dois_ouvidos(de, para, disputa):
    assert TD.disputa(de, para) == disputa


def test_veredito_da_escuta_as_cegas():
    t = {"de": "longo,", "para": "lombo"}
    assert TD.veredito(t, "é uma carne muito boa pra lombo") == "igual"
    assert TD.veredito(t, "é uma carne muito boa pra longo") == "outra"
    assert TD.veredito(t, "é uma carne muito boa") == "nada"
    assert TD.veredito({"de": "Zarge", "para": "Zaggi", "disputa": ["zaggi"]}, "caldo Zagi hoje") == "igual"     # a mesma palavra, grafia parecida


def _analise_com_troca(troca=None, texto=LOMBO, ouvido=True):
    ws, pal, t = texto.split(), [], 2.0
    for w in ws:
        pal.append([round(t, 2), round(t + 0.3, 2), w, 0.85 if w == "lombo" else 0.9])
        t += 0.34
    tr = {"segmentos": [{"s": 2.0, "e": round(t, 2), "texto": texto, "palavras": pal}]}
    if ouvido:
        tr["ouvido"] = {"algo": OC.ALGO, "entrada": "x", "trocas": [troca] if troca else []}
    return {"transcricao": tr}


def test_disputadas_no_filme_pela_pista_e_pela_reserva():
    fim = 2.0 + 0.34 * (len(LOMBO.split()) - 1)
    voz = [{"fonte": "C01", "s0": 2.0, "s1": 7.0, "t0": 10.0, "t1": 15.0, "vel": 1.0}]
    marcada = {"s": round(fim, 2), "e": round(fim + 0.3, 2), "de": "longo,", "para": "lombo", "disputa": ["lombo"]}
    d = TD.disputadas_no_filme({"voz": voz}, lambda fid: _analise_com_troca(marcada))
    assert [(x["palavra"], x["outra"], x["fonte"]) for x in d] == [("lombo", "longo,", "C01")] and abs(d[0]["t"] - (10.0 + fim - 2.0)) < 0.02
    # análise feita antes da marca: a disputa sai das trocas que ela já guarda (reserva 1)
    antiga = {k: v for k, v in marcada.items() if k != "disputa"}
    assert [x["palavra"] for x in TD.disputadas_no_filme({"voz": voz}, lambda fid: _analise_com_troca(antiga))] == ["lombo"]
    # a escuta às cegas concordou: a palavra deixa de ser disputa
    assert TD.disputadas_no_filme({"voz": voz}, lambda fid: _analise_com_troca({**marcada, "cega": "igual"})) == []
    assert [x["palavra"] for x in TD.disputadas_no_filme({"voz": voz}, lambda fid: _analise_com_troca({**marcada, "cega": "outra"}))] == ["lombo"]
    # dita de novo, sem disputa, em outro ponto do filme: vale como dita
    duas = _analise_com_troca(marcada, texto=LOMBO + " lombo suíno")
    assert TD.disputadas_no_filme({"voz": voz + [{"fonte": "C01", "s0": 7.0, "s1": 9.0, "t0": 15.0, "t1": 17.0, "vel": 1.0}]}, lambda fid: duas) == []
    # análise sem as trocas: compara com a transcrição automática guardada ao lado (reserva 2)
    automatica = _analise_com_troca(texto=LOMBO.replace("lombo", "longo"), ouvido=False)["transcricao"]
    d = TD.disputadas_no_filme({"voz": voz}, lambda fid: _analise_com_troca(None), lambda fid: automatica)
    assert [(x["palavra"], x["outra"]) for x in d] == [("lombo", "longo")]
    assert TD.disputadas_no_filme({"voz": voz}, lambda fid: None) is None      # sem análise nenhuma: quem chama usa o que o EDL guarda


# ---------------------------------------------------------------- o segundo ouvido guarda a pista e faz a escuta às cegas
def seg(s, e, palavras, conf=0.9):
    ws = palavras.split()
    p = (e - s) / len(ws)
    return {"s": s, "e": e, "texto": palavras, "palavras": [[round(s + i * p, 3), round(s + (i + 1) * p, 3), w, conf] for i, w in enumerate(ws)]}


def test_a_troca_guarda_a_pista_da_disputa():
    _, trocas, _ = OC.juntar(seg(0, 3, "é uma carne muito boa pra longo"), "é uma carne muito boa pra lombo", 95)
    assert [(t["de"], t["para"], t.get("disputa")) for t in trocas] == [("longo", "lombo", ["lombo"])]
    _, trocas, _ = OC.juntar(seg(8.0, 10.0, "Temos bom bom garoto hoje"), "Temos Bombom Garoto hoje", 95)
    assert trocas and "disputa" not in trocas[0]                            # a mesma palavra com outra grafia não é disputa


def test_escuta_as_cegas_das_palavras_em_disputa():
    trocas = [{"s": 2.4, "e": 2.9, "de": "longo", "para": "lombo", "disputa": ["lombo"]}, {"s": 9.0, "e": 9.5, "de": "cupoca", "para": "pipoca"},
              {"s": 12.0, "e": 12.2, "de": "para", "para": "pra"}]
    vistos = []

    def perguntar(instr, partes, esquema):
        vistos.append((instr, partes))
        return {"audios": [{"n": 1, "texto": "é uma carne muito boa pra lombo"}, {"n": 2, "texto": "milho de copo"}]}
    janelas = []

    def cortar(w, a, b):
        janelas.append(round(b - a, 2))
        return b"mp3"
    # uma chamada para as duas e mais uma, de janela maior, só para a que a primeira escuta não ouviu («nada»)
    assert OC.confirmar_palavras("a.wav", trocas, perguntar, cortar=cortar) == 2
    instr, partes = vistos[0]
    assert instr is OC.INSTRUCAO_CEGA and [p for p in partes if isinstance(p, str)] == ["Áudio 1:", "Áudio 2:"]   # nenhum texto da fala vai junto
    assert [p for p in vistos[1][1] if isinstance(p, str)] == ["Áudio 1:"]
    assert janelas == [0.5 + 2 * OC.CEGA_FOLGA_S, 0.5 + 2 * OC.CEGA_FOLGA_S, 0.5 + 2 * OC.CEGA_FOLGA_LARGA_S]
    assert [t.get("cega") for t in trocas] == ["igual", "nada", None] and trocas[1]["disputa"] == ["pipoca"]
    assert trocas[0]["cega_voltas"] == 1 and trocas[1]["cega_voltas"] == OC.CEGA_VOLTAS and trocas[1]["cega_palavras"] == {"pipoca": "nada"}
    assert OC.confirmar_palavras("a.wav", trocas, perguntar, cortar=lambda w, a, b: b"mp3") == 0          # com veredito, não pergunta de novo
    falha = [{"s": 1.0, "e": 1.4, "de": "longo", "para": "lombo"}]
    for _ in range(3):
        OC.confirmar_palavras("a.wav", falha, lambda *a: 1 / 0, cortar=lambda w, a, b: b"")
    assert "cega" not in falha[0] and falha[0]["cega_falhas"] == OC.CEGA_TENTATIVAS and OC.a_confirmar(falha) == []
    assert TD.disputas_da_transcricao({"ouvido": {"trocas": falha}})        # sem resposta, a palavra continua em disputa


class Arm:
    def __init__(self, raiz):
        self.raiz = raiz

    def caminho(self, k):
        return self.raiz / k

    def existe(self, k):
        return (self.raiz / k).exists()

    def ler_json(self, k, padrao=None):
        return json.loads((self.raiz / k).read_text()) if self.existe(k) else padrao

    def gravar_json(self, k, o):
        (self.raiz / k).parent.mkdir(parents=True, exist_ok=True)
        (self.raiz / k).write_text(json.dumps(o))


def test_passo_do_ouvido_marca_confirma_e_atualiza_a_analise_antiga(tmp_path, monkeypatch):
    from motor.etapas import analise as A
    monkeypatch.setattr(A, "validar_analise", lambda o: None)
    monkeypatch.setattr(OC, "recorte", lambda w, a, b: b"mp3")
    monkeypatch.setattr(OC.ouvir_transcricao, "__defaults__", (None, "", lambda w, a, b: b"mp3"))
    arm = Arm(tmp_path)
    an = {"arquivo": {"id": "a001"}, "derivados": {"audio_wav": "derivados/p1/a001/audio.wav"},
          "transcricao": {"provedor": "fixture", "modelo": "t", "idioma": "pt", "segmentos": [seg(2.0, 5.0, "é uma carne muito boa pra longo")]}}
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    (tmp_path / "derivados/p1/a001/audio.wav").write_bytes(b"x")
    chamadas = []

    def perguntar(instr, partes, esquema):
        chamadas.append(instr)
        if instr is OC.INSTRUCAO_CEGA:
            return {"audios": [{"n": 1, "texto": "muito boa pra lombo"}]}
        return {"trechos": [{"n": 1, "texto": "é uma carne muito boa pra lombo", "certeza": 95}]}
    assert OC.ouvir(arm, "p1", [an], None, perguntar=perguntar)["estado"] == "pronto"
    troca = arm.ler_json("derivados/p1/a001/analise.json")["transcricao"]["ouvido"]["trocas"][0]
    assert chamadas == [OC.INSTRUCAO, OC.INSTRUCAO_CEGA] and troca["disputa"] == ["lombo"] and troca["cega"] == "igual"
    assert TD.disputas_da_transcricao(an["transcricao"]) == []
    # análise ouvida antes de 22/12 (a troca sem a marca e sem a escuta às cegas): a rodada seguinte faz só a escuta às cegas
    guardada = arm.ler_json("derivados/p1/a001/analise.json")
    guardada["transcricao"]["ouvido"]["trocas"] = [{k: v for k, v in troca.items() if k in ("s", "e", "de", "para")}]
    arm.gravar_json("derivados/p1/a001/analise.json", guardada)
    assert [x["palavras"] for x in TD.disputas_da_transcricao(guardada["transcricao"])] == [["lombo"]]     # até lá, vale a reserva
    del chamadas[:]
    assert OC.ouvir(arm, "p1", [guardada], None, perguntar=perguntar)["do_cache"] == 1
    assert chamadas == [OC.INSTRUCAO_CEGA]
    assert arm.ler_json("derivados/p1/a001/analise.json")["transcricao"]["ouvido"]["trocas"][0]["cega"] == "igual"
    del chamadas[:]
    OC.ouvir(arm, "p1", [guardada], None, perguntar=perguntar)
    assert chamadas == []                                                  # com o veredito gravado, não paga de novo
    # a direção pede a mesma escuta antes de resolver (o projeto que não passa de novo pelo catálogo)
    guardada["transcricao"]["ouvido"]["trocas"] = [{k: v for k, v in troca.items() if k in ("s", "e", "de", "para")}]
    arm.gravar_json("derivados/p1/a001/analise.json", guardada)
    assert OC.cegas_que_faltam(arm, "p1", {"a001": guardada}, None, perguntar=perguntar) == 1 and chamadas == [OC.INSTRUCAO_CEGA]
    assert guardada["transcricao"]["ouvido"]["trocas"][0]["cega"] == "igual"                      # quem resolve em seguida já vê o veredito
    assert arm.ler_json("derivados/p1/a001/analise.json")["transcricao"]["ouvido"]["trocas"][0]["cega"] == "igual"
    assert OC.cegas_que_faltam(arm, "p1", {"a001": guardada}, None, perguntar=lambda *a: 1 / 0) == 0   # nada pendente: nem chama
    monkeypatch.setenv("EDITOR_OUVIDO_CEREBRO", "0")
    guardada["transcricao"]["ouvido"]["trocas"][0] = {k: v for k, v in troca.items() if k in ("s", "e", "de", "para")}
    assert OC.cegas_que_faltam(arm, "p1", [guardada], None, perguntar=lambda *a: 1 / 0) == 0           # segundo ouvido desligado


# ---------------------------------------------------------------- na raiz: o resolvedor
@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d, **kw):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def _por_id(edl):
    return {m["id"]: m for m in edl["motion"]}


def test_resolvedor_nao_poe_no_fecho_a_frase_que_ninguem_disse(base):
    d = direcao()
    d["fecho"]["apoio"] = "OFERTAS IMBATÍVEIS HOJE"
    edl = _resolver(base, d)
    apoio = _por_id(edl)["fecho"]["props"].get("apoio") or ""
    assert "IMBAT" not in apoio and "OFERTA" not in apoio
    aviso = next(a for a in edl["origem"]["avisos"] if "OFERTAS IMBATÍVEIS HOJE" in a)
    assert aviso.startswith("texto de tela fecho") and "ninguém disse" in aviso and aviso in edl["qa"]["riscos"]
    assert edl["origem"]["texto_dito"]["regua"] == TD.REGUA
    pedido = _resolver(base, d, pedido={"texto": "reel das ofertas imbatíveis de hoje"})
    assert "OFERTAS IMBATÍVEIS HOJE" in _por_id(pedido)["fecho"]["props"]["apoio"]      # o dono pediu: fica


def test_resolvedor_nao_poe_palavra_disputada_no_rotulo(base):
    an, cat, loja = base
    d = direcao()
    d["blocos"][0]["texto_tela"] = [{"texto": "CAPTURANDO TUDO · FILMAGEM", "na_palavra": "capturando tudo"}]
    assert _por_id(_resolver(base, d))["texto_B1_0"]["props"]["titulo"] == "CAPTURANDO TUDO · FILMAGEM"   # sem disputa: como antes
    s = next(w[0] for sg in an["transcricao"]["segmentos"] for w in sg["palavras"] if w[2] == "filmagem")
    an["transcricao"]["ouvido"] = {"algo": OC.ALGO, "entrada": "x", "trocas": [{"s": s, "e": s + 0.3, "de": "vila gente", "para": "filmagem"}]}
    edl = _resolver(base, d)                                                # a troca nem tem a marca: vale a reserva (de -> para)
    assert _por_id(edl)["texto_B1_0"]["props"]["titulo"] == "CAPTURANDO TUDO"
    # («ruan» vem do `corrigir` da direção de teste: é nome da casa, sabido, e por isso pode ir para a tela)
    assert [(x["palavra"], x["fonte"]) for x in edl["origem"]["texto_dito"]["disputadas"]] == [("filmagem", "C01"), ("ruan", "corrigir")]
    assert any("os dois ouvidos discordam" in a for a in edl["origem"]["avisos"])
    assert "filmagem" in " ".join(str(w[2]) for w in edl["legendas"]["palavras"])               # a legenda segue com o melhor palpite
    an["transcricao"]["ouvido"]["trocas"][0]["cega"] = "igual"                                  # a segunda escuta às cegas concordou
    assert _por_id(_resolver(base, d))["texto_B1_0"]["props"]["titulo"] == "CAPTURANDO TUDO · FILMAGEM"


def test_ajustes_do_dono_chegam_ao_resolvedor():
    from motor.etapas.direcao import pedido_para_resolver
    p = pedido_para_resolver({"texto": "reel"}, [{"texto": "põe OFERTA RELÂMPAGO no fim", "de": "dono"}], "e o título maior")
    assert p["_ajustes_do_dono"] == ["põe OFERTA RELÂMPAGO no fim", "e o título maior"]
    e = _edl([_fecho("OFERTA RELÂMPAGO")], fala="vem pra cá")
    assert TD.aplicar(e, p) == []
    assert "_ajustes_do_dono" not in pedido_para_resolver({"texto": "reel"}, [], None)          # sem ajuste, o pedido não muda


# ---------------------------------------------------------------- a conferência e o conserto (para o defeito não voltar)
def test_conferencia_segura_e_o_conserto_local_resolve():
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE"), _rot("ARROZ DO MERCADO BOM")], marca="Mercado Bom")
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=None, fontes=None))
    assert r["ok"] is False and r["bloqueia"] is True and "TEXTO DE TELA QUE NINGUÉM DISSE" in r["detalhe"]
    assert len(r["valor"]["texto_nao_dito"]["notas"]) == 1 and "imbativeis" in r["valor"]["texto_nao_dito"]["notas"][0]
    qa = {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "detalhe": r["detalhe"], "valor": r["valor"]}]}
    novo, feitos, restantes = CL.consertar(e, qa)
    assert any("imbativeis" in f for f in feitos) and "fatos" not in restantes
    assert novo["motion"][0]["props"]["apoio"] == "" and novo["motion"][1]["props"]["titulo"] == "ARROZ DO MERCADO BOM"
    assert e["motion"][0]["props"]["apoio"] == "PREÇOS IMBATÍVEIS SEMPRE"                       # o EDL de entrada não muda
    assert QF.textos_nao_ditos(types.SimpleNamespace(edl=novo, contexto=None, fontes=None)) is None


def test_conferencia_usa_o_pedido_e_os_ajustes_do_contexto():
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    for ctx in ({"pedido": {"texto": "filme dos preços imbatíveis"}}, {"pedidos": [{"texto": "escreve preços imbatíveis sempre no fim"}]}):
        r = QF.checar(types.SimpleNamespace(edl=e, contexto=ctx, fontes=None))
        assert "texto_nao_dito" not in (r.get("valor") or {}) and not r.get("bloqueia")
    limpo = QF.checar(types.SimpleNamespace(edl=_edl([_rot("PROMOÇÃO DO ARROZ")]), contexto=None, fontes=None))
    assert "texto_nao_dito" not in (limpo.get("valor") or {}) and "TEXTO DE TELA" not in str(limpo.get("detalhe"))


def test_conferencia_le_a_disputa_das_analises_ao_lado_do_audio(tmp_path):
    fim = 2.0 + 0.34 * (len(LOMBO.split()) - 1)
    an = _analise_com_troca({"s": round(fim, 2), "e": round(fim + 0.3, 2), "de": "longo,", "para": "lombo"})
    (tmp_path / "a001").mkdir()
    (tmp_path / "a001" / "analise.json").write_text(json.dumps(an), encoding="utf-8")
    fontes = types.SimpleNamespace(audio=lambda fid: str(tmp_path / "a001" / "audio.wav"))
    e = _edl([_rot("CHÃ DE FORA · LOMBO")], fala=LOMBO)
    e["voz"][0].update(s0=2.0, s1=7.0)
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=None, fontes=fontes))
    assert r["bloqueia"] is True and [x["palavra"] for x in r["valor"]["texto_nao_dito"]["disputadas"]] == ["lombo"]
    novo, feitos, restantes = CL.consertar(e, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}]})
    assert novo["motion"][0]["props"]["titulo"] == "CHÃ DE FORA" and "fatos" not in restantes


def test_montagem_tira_antes_de_montar_e_nao_toca_no_edl_limpo(tmp_path):
    from motor.etapas import montagem as MT
    from motor.etapas.montagem.comum import hash_obj
    fim = 2.0 + 0.34 * (len(LOMBO.split()) - 1)
    (tmp_path / "a001").mkdir()
    (tmp_path / "a001" / "analise.json").write_text(json.dumps(_analise_com_troca({"s": round(fim, 2), "e": round(fim + 0.3, 2), "de": "longo,", "para": "lombo"})), encoding="utf-8")
    fontes = types.SimpleNamespace(audio=lambda fid: str(tmp_path / "a001" / "audio.wav"))
    e = _edl([_rot("CHÃ DE FORA · LOMBO"), _fecho("PREÇOS IMBATÍVEIS SEMPRE")], fala=LOMBO)
    e["voz"][0].update(s0=2.0, s1=7.0)
    notas = MT.texto_so_dito(e, fontes, "Projeto: teste. Pedido do cliente: reel do açougue")
    assert len(notas) == 2 and e["motion"][0]["props"]["titulo"] == "CHÃ DE FORA" and e["motion"][1]["props"]["apoio"] == ""
    limpo = _edl([_rot("CHÃ DE FORA"), _fecho("Do açougue pra sua mesa")], fala=LOMBO)
    antes = hash_obj(limpo)
    assert MT.texto_so_dito(limpo, fontes, "Projeto: teste. Pedido do cliente: reel do açougue") == [] and hash_obj(limpo) == antes
    dono = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")], fala=LOMBO)
    assert MT.texto_so_dito(dono, fontes, "Pedido do cliente: reel | escreve preços imbatíveis sempre no fim") == []      # ajuste do dono


# ================================================================ segunda rodada (22/12): o que a conferência independente barrou
# ---------------------------------------------------------------- a prova da afirmação: dita JUNTO do que ela afirma
SOLTA = "hoje tem arroz por apenas 12,99 com os preços lá embaixo e o melhor vinho da casa"


def _apoio(texto, fala, pedido="", **kw):
    e = _edl([_fecho(texto)], fala=fala, **kw)
    notas = TD.aplicar(e, pedido)
    return e["motion"][0]["props"]["apoio"], notas, e


@pytest.mark.parametrize("texto", [
    "OFERTAS SÓ HOJE", "SÓ HOJE", "SOMENTE AMANHÃ",          # a fala diz «hoje» e «apenas», nunca os dois juntos
    "SÓ NO MERCADO BOM", "SÓ ATÉ SÁBADO",                    # «só» + lugar ou prazo que ninguém disse junto
    "ÚLTIMOS DIAS", "ÚLTIMA CHANCE",
    "PREÇO EXCLUSIVO", "O ÚNICO DA CIDADE",                  # «apenas» não prova «exclusivo» nem «único»
    "TUDO BARATO",                                           # «preços» não prova «barato» (a raiz de «precinho» é a mesma)
    "AS MELHORES OFERTAS DA CIDADE", "AS MELHORES OFERTAS",  # «o melhor vinho» não prova «as melhores ofertas»
    "A CASA DO ARROZ, A ÚNICA",                              # «apenas», dito perto de «arroz», não prova «a única»
    "OFERTAS DA SEMANA", "PROMOÇÃO NA CIDADE TODA",          # alcance e prazo da oferta que ninguém disse
    "QUEIMA DE ESTOQUE", "DESCONTO NO ARROZ",                # a fala diz «preços»: liquidação e desconto pedem a própria palavra
])
def test_afirmacao_solta_na_fala_nao_prova_o_texto(texto):
    apoio, notas, _ = _apoio(texto, SOLTA)
    assert apoio == "" and len(notas) == 1 and "ninguém disse" in notas[0], (apoio, notas)


@pytest.mark.parametrize("texto,fala", [
    ("OFERTAS SÓ HOJE", "as ofertas são só hoje viu"), ("SÓ HOJE", "é somente hoje gente"), ("SÓ ATÉ SÁBADO", "vale só até sábado"),
    ("ÚLTIMOS DIAS", "são os últimos dias da promoção"), ("PREÇO EXCLUSIVO", "um preço exclusivo pra você"),
    ("TUDO BARATO", "aqui tá tudo barato"), ("O MELHOR VINHO", SOLTA), ("O VINHO MELHOR", SOLTA),
    ("AS MELHORES OFERTAS DA CIDADE", "aqui tem as melhores ofertas da cidade"), ("O ÚNICO DA CIDADE", "é o único da cidade com isso"),
    ("OFERTAS DA SEMANA", "chegaram as ofertas da semana"),
])
def test_a_mesma_afirmacao_dita_junto_fica(texto, fala):
    apoio, notas, _ = _apoio(texto, fala)
    assert apoio == texto and notas == []


def test_so_e_o_complemento_em_linhas_separadas_e_so_aqui_pela_marca():
    g = _edl([_gancho("OFERTAS", "SÓ", "HOJE")], fala=SOLTA)                   # «SÓ» numa linha, «HOJE» na seguinte: é a mesma afirmação
    notas = TD.aplicar(g)
    assert g["motion"] == [] and any("so hoje" in n for n in notas)            # e sem a linha do meio o título sai inteiro
    apoio, notas, _ = _apoio("SÓ NO MERCADO BOM", "isso é só aqui gente", marca="Mercado Bom")
    assert apoio == "SÓ NO MERCADO BOM" and notas == []                        # «só aqui», dito na loja, é «só no <a marca>»
    assert _apoio("SÓ NO MERCADO BOM", "isso é só aqui gente")[0] == ""        # sem saber de quem é a peça, não
    fora_da_venda = _edl([_rot("SÓ NO GOGÓ")], fala="ele vende pouco só que canta bem")
    assert TD.aplicar(fora_da_venda, registrar=False) == []                     # filme que não é de venda: «só no X» é jeito de falar


def test_afirmacao_junta_que_so_o_dono_escreveu_fica_anotada_para_quem_confere_sem_o_pedido():
    pedido = {"texto": "reel", "obrigatorio": ["escrever só hoje e as melhores ofertas no fim"]}
    apoio, notas, e = _apoio("AS MELHORES OFERTAS · SÓ HOJE", "vem pra cá", pedido)
    assert apoio == "AS MELHORES OFERTAS · SÓ HOJE" and notas == []
    assert {"so hoje", "melhores ofertas", "ofertas"} <= set(e["origem"]["texto_dito"]["de_fora"])
    assert TD.medir(e)["notas"] == []                                          # a conferência sem o pedido aceita igual
    assert _apoio("AS MELHORES OFERTAS · SÓ HOJE", "vem pra cá", {"texto": "hoje tem as ofertas e só o melhor"})[0] == ""   # as palavras soltas no pedido não bastam


def test_titulo_criativo_nao_nomeia_produto_que_ninguem_disse_mas_segue_livre_no_resto():
    e = _edl([_gancho("HORA DA", "PICANHA")], fala=CHURRASCO)
    assert TD.aplicar(e) and e["motion"] == []                                  # sobraria meia frase («HORA DA»): o título sai
    e = _edl([_gancho("O SEGREDO", "DO BACON")], fala=CHURRASCO)
    assert TD.aplicar(e) and e["motion"][0]["props"]["linhas"] == ["O SEGREDO"]
    livre = _edl([_gancho("O SEGREDO", "DA BRASA", "PERFEITA")], fala=CHURRASCO)   # «perfeita» ninguém disse: título criativo pode
    assert TD.aplicar(livre, registrar=False) == []
    rotulo = _edl([_rot("BRASA PERFEITA DA PARRILLA")], fala=CHURRASCO)          # no rótulo de bloco também (não fala de produto nem de preço)
    assert TD.aplicar(rotulo, registrar=False) == []
    cartao = _edl([_rot("CONTRAFILÉ PERFEITO", modelo="cartao_tipo", chave="titulo")], fala=CHURRASCO)
    assert TD.aplicar(cartao, registrar=False) == []                            # o cartão tipográfico é título da direção: isento da regra 4
    assert TD.aplicar(_edl([_rot("CONTRAFILÉ PERFEITO")], fala=CHURRASCO)) != []  # o mesmo texto no rótulo de bloco perde o que ninguém disse


def test_gancho_que_perde_a_linha_do_meio_sai_inteiro():
    e = _edl([_gancho("NÃO É", "PROMOÇÃO", "É PRESENTE")], fala="vem pra cá")
    notas = TD.aplicar(e)
    assert e["motion"] == [] and any("saiu do filme" in n for n in notas)       # «NÃO É / É PRESENTE» seria outra frase
    fim = _edl([_gancho("VEM PRA CÁ", "É PRESENTE", "E PROMOÇÃO")], fala="vem pra cá")
    TD.aplicar(fim)
    assert fim["motion"][0]["props"]["linhas"] == ["VEM PRA CÁ", "É PRESENTE"]   # a da ponta pode sair


# ---------------------------------------------------------------- o rótulo perde só a palavra quando o nome dito fica de pé
@pytest.mark.parametrize("texto,fala,disputadas,fica", [
    ("BISCOITO BONITO", "tem biscoito bonito aqui", [{"palavra": "bonito", "outra": "bom, não é"}], "BISCOITO"),   # a marca em disputa sai, o produto fica
    ("CALDO DE GALINHA ZIRBEL", "tem um caldo de galinha zirbel hoje", [{"palavra": "zirbel", "outra": "zir bel"}], "CALDO DE GALINHA"),
    ("CONTRAFILÉ RESERVA", CHURRASCO, [], "CONTRAFILÉ"),                         # o atributo que ninguém disse
    ("CHÃ DE FORA PRA LOMBO", LOMBO, DISPUTA, "CHÃ DE FORA"),                     # a preposição que ficaria solta sai junto
    ("*BISCOITO* BONITO", "tem biscoito bonito aqui", [{"palavra": "bonito", "outra": "bom"}], "*BISCOITO*"),       # a marcação do kit fica
    ("GOIABA PALUMA", "tem a goiaba paluma", [{"palavra": "goiaba", "outra": "uma jabuta"}, {"palavra": "paluma", "outra": "uma jabuta"}], None),
    ("LOMBO SUÍNO", LOMBO + " suíno", DISPUTA, None),                            # o que cai é o próprio nome: sai inteiro
    ("CONTRAFILÉ SEM PICANHA", CHURRASCO, [], None),                             # com negação, tirar uma palavra vira o sentido
    ("ENCHER O CESTINHO", "é dia de encher o cestinho", [{"palavra": "cestinho", "outra": "caminho,"}], None),   # sobraria o verbo sem o complemento
])
def test_rotulo_de_bloco_perde_so_a_palavra_reprovada(texto, fala, disputadas, fica):
    e = _edl([_rot(texto)], fala=fala)
    notas = TD.aplicar(e, disputadas=disputadas)
    assert notas and ([m["props"]["titulo"] for m in e["motion"]] == ([fica] if fica else []))


def test_titulo_criativo_nunca_perde_palavra_solta():
    e = _edl([_gancho("BISCOITO BONITO", "CHEGOU")], fala="tem biscoito bonito aqui")
    TD.aplicar(e, disputadas=[{"palavra": "bonito", "outra": "bom"}])
    assert e["motion"][0]["props"]["linhas"] == ["CHEGOU"]                       # a linha sai inteira, nunca «BISCOITO» sozinho no título


def test_parte_que_sobra_de_um_texto_com_partes_nao_e_afirmacao_solta():
    e = _edl([_rot("FEIJÃO CARIOCA · EXCLUSIVO")], fala="o feijão sai por apenas 7,99")
    TD.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "FEIJÃO"                         # «apenas» não prova «EXCLUSIVO»; «carioca» ninguém disse


# ---------------------------------------------------------------- qualidade de produto e unidade
@pytest.mark.parametrize("texto,fala", [
    ("MOMENTO ESPECIAL", "a gente grava o dia inteiro"), ("CONTEÚDO ORIGINAL", "a gente grava o dia inteiro"),
    ("ZERO ENROLAÇÃO", "a gente grava o dia inteiro"), ("LUZ NATURAL", "a gente grava o dia inteiro"), ("EXTRA", "a gente grava o dia inteiro"),
    ("PICANHA R$ 69,90 O QUILO", "a picanha sai por 69,90kg"), ("LEITE R$ 4,99 O LITRO", "o leite tá 4,99 o litro"),
])
def test_qualidade_sozinha_e_unidade_nao_derrubam_o_rotulo(texto, fala):
    e = _edl([_rot(texto)], fala=fala)
    antes = copy.deepcopy(e)
    assert TD.aplicar(e, registrar=False) == [] and e == antes


def test_qualidade_junto_de_coisa_dita_ou_de_outra_qualidade_pede_a_fala():
    e = _edl([_rot("CHÃ DE FORA PREMIUM"), _rot("ZERO LACTOSE", i="t2"), _rot("LUZ NATURAL", i="t3")], fala=LOMBO + " com luz boa")
    TD.aplicar(e)
    # «premium», «zero lactose» e «natural» ninguém disse: o atributo sai e o nome dito fica
    assert {m["id"]: m["props"]["titulo"] for m in e["motion"]} == {"t1": "CHÃ DE FORA", "t3": "LUZ"}


# ---------------------------------------------------------------- o que a régua não julga e o que sai junto
def test_legenda_e_tarja_nao_sao_julgadas():
    leg = {"id": "leg1", "modelo": "legenda_cinetica", "de": 0.0, "ate": 5.0, "props": {"texto": "PICANHA IMBATÍVEL HOJE", "linhas": ["PICANHA GRÁTIS"]}}
    chip = {"id": "chip_B1_0", "modelo": "chip", "de": 0.0, "ate": 2.0, "props": {"nome": "PICANHA", "cargo": "OFERTA IMBATÍVEL"}}
    e = _edl([leg, chip], fala="vem pra cá")
    antes = copy.deepcopy(e)
    assert TD.aplicar(e, registrar=False) == [] and e == antes                  # a legenda é a fala; a tarja tem a régua dela


def test_efeito_com_texto_perde_o_que_ninguem_disse():
    e = _edl([], fala=CHURRASCO)
    e["efeitos"] = [{"id": "ef1", "tipo": "texto_atras", "t0": 1.0, "t1": 3.0, "props": {"texto": "PICANHA"}},
                    {"id": "ef2", "tipo": "texto_atras", "t0": 4.0, "t1": 6.0, "props": {"texto": "CHURRASCO · GRÁTIS"}},
                    {"id": "ef3", "tipo": "zoom", "t0": 7.0, "t1": 8.0}]
    notas = TD.aplicar(e)
    assert [(x["id"], (x.get("props") or {}).get("texto")) for x in e["efeitos"]] == [("ef2", "CHURRASCO"), ("ef3", None)]
    assert any("ef1" in n and "saiu do filme" in n for n in notas)


def test_transicao_que_perde_o_texto_volta_a_ser_a_do_kit():
    precisa = {"id": "trans_B1", "modelo": "transicao", "de": 3.5, "ate": 4.6,
               "props": {"tipo": "whip", "corte": 4.0, "hf": "hf_tr_parede", "kit_de": 3.85, "kit_ate": 4.15, "texto": "PICANHA"}}
    sem_kit = {"id": "hftr2", "modelo": "transicao", "de": 8.5, "ate": 9.6, "props": {"corte": 9.0, "hf": "hf_tr_parede", "texto": "PICANHA"}}
    dispensa = {"id": "trans_B3", "modelo": "transicao", "de": 12.5, "ate": 13.6, "props": {"tipo": "whip", "corte": 13.0, "hf": "hf_tr_flash", "texto": "PICANHA"}}
    e = _edl([precisa, sem_kit, dispensa], fala=CHURRASCO)
    TD.aplicar(e)
    por = {m["id"]: m for m in e["motion"]}
    assert por["trans_B1"]["props"] == {"tipo": "whip", "corte": 4.0} and (por["trans_B1"]["de"], por["trans_B1"]["ate"]) == (3.85, 4.15)
    assert "hftr2" not in por                                                   # bloco que precisa de texto e não tinha a do kit por baixo: sai
    assert por["trans_B3"]["props"] == {"tipo": "whip", "corte": 13.0, "hf": "hf_tr_flash"}      # bloco que não precisa de texto: fica, sem ele


def test_minimapa_lista_e_figura():
    mapa = {"id": "mapa", "modelo": "minimapa", "de": 0.0, "ate": 9.0, "props": {"pontos": ["BRASA", "PICANHA", "PARRILLA"], "ativo": 1}}
    lista = {"id": "lista", "modelo": "lista_mao", "de": 2.0, "ate": 8.0,
             "props": {"itens": [{"texto": "BRASA", "i": 2.0}, {"texto": "PICANHA", "i": 4.0}, {"texto": "PARRILLA", "i": 6.0}]}}
    seta = {"id": "seta1", "modelo": "seta", "de": 3.0, "ate": 5.0, "props": {"texto": "PICANHA", "x": 0.4, "y": 0.5}}
    balcao = {"id": "balcao1", "modelo": "texto_balcao", "de": 3.0, "ate": 5.0, "props": {"texto": "PICANHA"}}
    sfx = [{"t": 4.0, "som": "risco", "g": -12, "pan": 0}, {"t": 6.0, "som": "risco", "g": -12, "pan": 0}, {"t": 3.0, "som": "risco", "g": -12, "pan": 0},
           {"t": 3.0, "som": "whoosh_curto", "g": -12, "pan": 0}]
    e = _edl([mapa, lista, seta, balcao], fala=CHURRASCO, sfx=sfx)
    notas = TD.aplicar(e)
    por = {m["id"]: m for m in e["motion"]}
    assert "mapa" not in por                                                    # o mapa conta os pontos pela posição: sem um deles, sai
    assert [x["texto"] for x in por["lista"]["props"]["itens"]] == ["BRASA", "PARRILLA"]
    assert por["seta1"]["props"] == {"x": 0.4, "y": 0.5} and any("a figura ficou" in n for n in notas)   # a seta fica, o recado sai
    assert "balcao1" not in por                                                 # o letreiro é só texto: sai, com o som dele
    assert sorted((x["t"], x["som"]) for x in e["sfx"]) == [(3.0, "risco"), (6.0, "risco")]      # o risco do item que saiu foi com ele


def test_troca_do_gancho_com_palavra_nao_dita_sai_e_o_titulo_fica():
    g = _gancho("NA BRASA", "CHURRASCO")
    g["props"]["troca"] = {"de": "CHURRASCO", "para": "PICANHA"}
    e = _edl([g], fala=CHURRASCO)
    notas = TD.aplicar(e)
    assert "troca" not in e["motion"][0]["props"] and e["motion"][0]["props"]["linhas"] == ["NA BRASA", "CHURRASCO"] and "a troca" in notas[0]
    fica = _gancho("NA BRASA", "CHURRASCO")
    fica["props"]["troca"] = {"de": "CHURRASCO", "para": "PARRILLA"}
    e = _edl([fica], fala=CHURRASCO)
    assert TD.aplicar(e, registrar=False) == [] and e["motion"][0]["props"]["troca"]["para"] == "PARRILLA"


def test_as_disputadas_ficam_todas_guardadas_no_edl():
    muitas = [{"palavra": f"palavra{i}x", "outra": "?", "t": float(i), "fonte": "C01"} for i in range(55)]
    e = _edl([_rot("ARROZ")])
    TD.aplicar(e, disputadas=muitas)
    assert len(e["origem"]["texto_dito"]["disputadas"]) == 55                   # com corte, a 41ª voltava para a tela na conferência


def test_familia_da_palavra_disputada_nao_e_a_palavra():
    e = _edl([_gancho("NÃO É SÓ", "FILMAR.")], fala="a filmagem de hoje vai filmar tudo")
    assert TD.aplicar(e, disputadas=[{"palavra": "filmagem", "outra": "vila gente"}], registrar=False) == []
    e = _edl([_rot("FILMAGENS")], fala="a filmagem de hoje")
    assert TD.aplicar(e, disputadas=[{"palavra": "filmagem", "outra": "vila gente"}]) and e["motion"] == []      # o plural é a mesma palavra


# ---------------------------------------------------------------- a disputa pelo som e o veredito palavra por palavra
@pytest.mark.parametrize("de,para,disputa", [
    ("caminho,", "carrinho,", ["carrinho"]), ("patinho", "pratinho", ["pratinho"]), ("maminha", "maninha", ["maninha"]),   # palavras diferentes, letras parecidas
    ("zirbelã", "Zirbelan", []), ("dos grandourado,", "do Grão Dourado,", []),                                                # nome próprio com outra grafia
    ("segundos,", "segundinhos,", []), ("vamos", "vamo", []), ("Zagi", "Zaggi", []), ("zugi", "Zuji", []),               # a mesma palavra
    ("a goia bapa luma, né", "a goiaba Paluma, né", []), ("a mas sã roxa", "a maçã roxa", []), ("um ti jela", "uma tigela", []),   # os mesmos sons, cortados em outro lugar
    ("muito", "litro. O", ["litro"]),                                                                                     # a unidade trocada também é disputa
    ("patinho.", "Pratinho.", ["pratinho"]), ("tem patinho", "Tem. Pratinho", ["pratinho"]),                             # maiúscula de começo de frase não é nome próprio
    ("zir, não é", "Zirbo, né,", ["zirbo"]), ("o biscoito zirbel", "o biscoito Zirbal", []), ("o biscoito zirbel", "o biscoito zirbal", ["zirbal"]),                                 # no meio da frase é: a grafia parecida passa
])
def test_disputa_e_pelo_som_e_a_folga_e_so_do_nome_proprio(de, para, disputa):
    assert TD.disputa(de, para) == disputa


def test_veredito_e_de_cada_palavra():
    t = {"de": "uma jabutica, lá no canto", "para": "a goiaba Paluma, né, no setor da feira", "disputa": ["goiaba", "paluma", "setor", "feira"]}
    por = TD.veredito_palavras(t, "tem a goiaba Palluma né")                     # a escuta às cegas não trouxe o fim da frase
    assert por == {"goiaba": "igual", "paluma": "igual", "setor": "nada", "feira": "nada"} and TD.resumo_do_veredito(por) == "parte"
    assert TD.veredito(t, "uma jabutica lá no canto") == "outra" and TD.veredito(t, "barulho de loja") == "nada"
    assert TD.veredito({"de": "caminho,", "para": "carrinho,"}, "é dia de encher o caminho") == "outra"   # letras parecidas não confirmam
    assert TD.veredito({"de": "bom bom", "para": "Bombom garoto", "disputa": ["bombom"]}, "temos bom bom") == "igual"   # a escuta partiu a palavra
    # só o que continua sem «igual» é disputa: a palavra confirmada sobe mesmo com a vizinha em aberto
    tr = {"ouvido": {"trocas": [{**t, "s": 3.0, "e": 5.0, "cega": "parte", "cega_palavras": por}]}}
    assert [d["palavras"] for d in TD.disputas_da_transcricao(tr)] == [["setor", "feira"]]
    assert TD.em_aberto({**t, "cega": "igual"}) == [] and TD.em_aberto({**t, "cega": "nada"}) == t["disputa"]   # troca de antes do veredito por palavra


def test_segunda_escuta_de_janela_maior_so_para_o_que_deu_nada():
    t = {"s": 3.0, "e": 5.0, "de": "uma jabutica, lá no canto", "para": "a goiaba Paluma, né, no setor da feira"}
    outra = {"s": 9.0, "e": 9.4, "de": "caminho", "para": "carrinho"}
    respostas = [{"audios": [{"n": 1, "texto": "tem a goiaba paluma né"}, {"n": 2, "texto": "encher o caminho"}]},
                 {"audios": [{"n": 1, "texto": "né no setor da feira de 10 99"}]}]      # a segunda escuta nem traz o começo: o «igual» já dado fica
    janelas = []

    def cortar(w, a, b):
        janelas.append((round(a, 2), round(b, 2)))
        return b"mp3"
    trocas = [t, outra]
    assert OC.confirmar_palavras("a.wav", trocas, lambda *a: respostas.pop(0), cortar=cortar) == 2
    assert janelas == [(2.0, 6.0), (8.0, 10.4), (0.5, 7.5)]                      # a segunda escuta só do que deu «nada», com mais frase em volta
    assert t["cega"] == "igual" and t["cega_palavras"] == {"goiaba": "igual", "paluma": "igual", "setor": "igual", "feira": "igual"} and t["cega_voltas"] == 2
    assert outra["cega"] == "outra" and outra["cega_voltas"] == 1                # «outra» é veredito: as duas escutas contra o segundo ouvido
    assert OC.a_confirmar(trocas) == [] and TD.disputas_da_transcricao({"ouvido": {"trocas": trocas}})[0]["palavras"] == ["carrinho"]
    # a troca de análise antiga com «nada» gravado (sem a segunda volta) ganha a segunda escuta
    antiga = {"s": 1.0, "e": 1.4, "de": "cupoca", "para": "pipoca", "disputa": ["pipoca"], "cega": "nada"}
    assert OC.a_confirmar([antiga]) == [antiga]
    assert OC.confirmar_palavras("a.wav", [antiga], lambda *a: {"audios": [{"n": 1, "texto": "milho de pipoca"}]}, cortar=cortar) == 1
    assert antiga["cega"] == "igual" and janelas[-1] == (1.0 - OC.CEGA_FOLGA_LARGA_S, 1.4 + OC.CEGA_FOLGA_LARGA_S)
    # com o teto de chamadas, para onde mandaram
    cheias = [{"s": float(i), "e": i + 0.3, "de": "longo", "para": "lombo"} for i in range(OC.CEGA_LOTE + 1)]
    assert OC.confirmar_palavras("a.wav", cheias, lambda *a: {"audios": []}, cortar=cortar, teto=1) == 1


def test_so_palavra_de_quatro_letras_ou_mais_vale_a_chamada():
    curtas = [{"s": 1.0, "e": 1.2, "de": "vocês", "para": "cês"}, {"s": 2.0, "e": 2.2, "de": "a hora", "para": "alô"}]
    assert OC.a_confirmar(curtas) == [] and curtas[0]["disputa"] == ["ces"]      # ficam em disputa (fora da tela) e não custam chamada
    assert OC.confirmar_palavras("a.wav", curtas, lambda *a: 1 / 0, cortar=lambda w, a, b: b"") == 0
    assert OC.a_confirmar([{"s": 1.0, "e": 1.2, "de": "zir", "para": "Zirbo"}]) != []


# ---------------------------------------------------------------- a palavra que o diretor trocou na fala (`corrigir`)
def test_palavra_trocada_pelo_corrigir_do_diretor_nao_vira_rotulo(base):
    d = direcao()
    d["blocos"][0]["falas"][0]["corrigir"].append({"de": "tudo", "para": "turbo"})
    d["blocos"][0]["texto_tela"] = [{"texto": "CAPTURANDO · TURBO", "na_palavra": "capturando"}]
    edl = _resolver(base, d)
    assert "turbo" in " ".join(str(v.get("texto")) for v in edl["voz"]).lower()             # a fala e a legenda seguem com a troca do diretor
    assert _por_id(edl)["texto_B1_0"]["props"]["titulo"] == "CAPTURANDO"
    assert {"palavra": "turbo", "outra": "tudo", "t": None, "fonte": "corrigir"} in edl["origem"]["texto_dito"]["disputadas"]
    voz = [{"fonte": "C01", "s0": 2.0, "s1": 7.0, "t0": 0.0, "t1": 5.0, "vel": 1.0}]
    firme = _analise_com_troca(None, texto=LOMBO + " lombo")
    assert TD.disputadas_no_filme({"voz": voz}, lambda fid: firme, corrigidas=[{"de": "longo", "para": "lombo"}]) == []   # dita sem troca no filme
    assert [x["palavra"] for x in TD.disputadas_no_filme({"voz": voz}, lambda fid: None, corrigidas=[{"de": "longo", "para": "lombo"}])] == ["lombo"]
    assert TD.disputadas_no_filme({"voz": voz}, lambda fid: None, corrigidas=[{"de": "bom bom", "para": "Bombom"}]) == []   # acerto de grafia não é disputa


def test_resolvedor_passa_a_regua_antes_da_grade_e_depois_dos_elementos(base, monkeypatch):
    from motor.etapas import elementos as ELEM
    d = direcao()
    d["blocos"][0]["texto_tela"] = [{"texto": "PICANHA NOBRE", "na_palavra": "capturando tudo"}, {"texto": "CAPTURANDO TUDO", "na_palavra": "capturando tudo"}]
    edl = _resolver(base, d)
    avisos = edl["origem"]["avisos"]
    # antes da grade: o texto que ninguém disse sai pelo motivo certo, e não porque «a caixa cruza» a do texto dito na mesma palavra
    assert any("PICANHA NOBRE" in a and "ninguém disse" in a for a in avisos) and not any(a.startswith("texto_B1_0 saiu: a caixa") for a in avisos)
    assert _por_id(edl)["texto_B1_1"]["props"]["titulo"] == "CAPTURANDO TUDO" and "texto_B1_0" not in _por_id(edl)

    def elemento(self, edl_):                                                   # um elemento na tela que escreve o que ninguém disse
        edl_["motion"].append({"id": "elem_B1_0", "modelo": "texto_balcao", "de": 3.0, "ate": 4.5, "props": {"texto": "PICANHA NOBRE", "y": 0.3}})
        return []
    monkeypatch.setattr(ELEM, "do_resolvedor", elemento)
    edl = _resolver(base, direcao())
    assert "elem_B1_0" not in _por_id(edl) and any("elem_B1_0" in a and "ninguém disse" in a for a in edl["origem"]["avisos"])


# ---------------------------------------------------------------- a direção: a transição HyperFrames, a escuta antes de dirigir
def test_direcao_passa_a_regua_no_texto_que_a_transicao_copia(base):
    from motor.etapas import direcao as D
    an, cat, _loja = base
    d = direcao()
    d["linguagem"] = "oferta_varejo"
    d["blocos"][0]["texto_tela"] = [{"texto": "TUDO · FILMAGEM", "na_palavra": "capturando tudo"}]
    d["blocos"][0]["saida_hf"] = "hf_tr_parede"                                 # a parede de palavras copia o texto do bloco

    def resolver_():
        edl, prob = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"},
                                    trilhas=TRILHAS, hf_estado=lambda: None)
        assert not prob
        return next(m for m in edl["motion"] if (m.get("props") or {}).get("hf") == "hf_tr_parede"), edl
    assert resolver_()[0]["props"]["texto"] == "TUDO · FILMAGEM"                # sem disputa: como antes
    s = next(w[0] for sg in an["transcricao"]["segmentos"] for w in sg["palavras"] if w[2] == "filmagem")
    an["transcricao"]["ouvido"] = {"algo": OC.ALGO, "entrada": "x", "trocas": [{"s": s, "e": s + 0.3, "de": "vila gente", "para": "filmagem"}]}
    tr, edl = resolver_()
    assert tr["props"]["texto"] == "TUDO" and _por_id(edl)["texto_B1_0"]["props"].get("texto", _por_id(edl)["texto_B1_0"]["props"].get("titulo")) == "TUDO"
    assert sum("os dois ouvidos discordam" in a for a in edl["origem"]["avisos"]) == 2          # o rótulo e a transição, cada um com o aviso dele


class _ArmDirecao(Arm):
    def pedido(self, p):
        return {"versao": "1", "projeto": p, "texto": "reel"}


def test_direcao_pede_a_escuta_as_cegas_so_nos_caminhos_que_dirigem(tmp_path, monkeypatch):
    from motor.etapas import direcao as D

    class Pare(Exception):
        pass
    arm = _ArmDirecao(tmp_path)
    arm.gravar_json("projetos/p1/catalogo.json", {"projeto": "p1", "clipes": []})
    (tmp_path / "projetos/p1/catalogo.txt").write_text("catálogo de teste", encoding="utf-8")
    monkeypatch.setattr(D.armazem_b, "Armazem", lambda ctx: arm)
    monkeypatch.setattr(D, "maior_versao", lambda *a, **k: 0)
    monkeypatch.setattr(D, "pedidos_vivos", lambda *a, **k: [])
    monkeypatch.setattr(D, "nome_do_projeto", lambda *a, **k: "Teste")
    monkeypatch.setattr(D, "marca_existe", lambda *a, **k: (lambda *a2, **k2: False))
    monkeypatch.setattr(D, "parar_sem_logo", lambda *a, **k: None)
    monkeypatch.setattr(D, "_trocar_trilha", lambda *a, **k: {"caminho": "troca de música"})
    monkeypatch.setattr(D, "consertar_entregue", lambda *a, **k: {"caminho": "conserto da entrega"})
    chamadas = []

    def escuta(ctx, arm_, p):
        chamadas.append((arm_ is arm, p))
        raise Pare
    monkeypatch.setattr(D, "escuta_as_cegas_que_falta", escuta)
    ctx = types.SimpleNamespace(projeto="p1", con=None, cfg=types.SimpleNamespace(cerebro="fixture"), job={"entrada": {"trocar_trilha": {"id": "t2"}}})
    assert D.rodar(ctx) == {"caminho": "troca de música"} and chamadas == []    # caminho que promete não gastar com o cérebro
    ctx.job = {"entrada": {"consertar_entregue": True}}
    assert D.rodar(ctx) == {"caminho": "conserto da entrega"} and chamadas == []
    ctx.job = {"entrada": {}}
    with pytest.raises(Pare):
        D.rodar(ctx)
    assert chamadas == [(True, "p1")]                                           # antes de dirigir: as análises ganham o veredito


def test_escuta_as_cegas_da_direcao_le_as_analises_e_nunca_derruba(monkeypatch):
    from motor.etapas import direcao as D
    visto = []
    monkeypatch.setattr(D, "ler_analises", lambda arm, p: {"a001": {"arquivo": {"id": "a001"}}})
    monkeypatch.setattr(OC, "cegas_que_faltam", lambda arm, p, analises, cfg, **k: visto.append((arm, p, sorted(analises), cfg)) or 2)
    ctx = types.SimpleNamespace(cfg="cfg")
    assert D.escuta_as_cegas_que_falta(ctx, "arm", "p1") == 2 and visto == [("arm", "p1", ["a001"], "cfg")]
    monkeypatch.setattr(OC, "cegas_que_faltam", lambda *a, **k: 1 / 0)
    assert D.escuta_as_cegas_que_falta(ctx, "arm", "p1") == 0


# ---------------------------------------------------------------- a montagem inteira chama a régua
def test_etapa_de_montagem_passa_a_regua_antes_de_montar(tmp_path, monkeypatch):
    import sqlite3

    from motor.etapas import montagem as MT
    from motor.etapas import preco_proibido

    class Pare(Exception):
        pass
    visto = {}

    def para(edl, pedido):                                                      # o passo seguinte ao da régua: o teste para aqui, antes de renderizar
        visto["edl"] = copy.deepcopy(edl)
        raise Pare
    monkeypatch.setattr(preco_proibido, "aplicar", para)
    sujo = _edl([_rot("ARROZ DO MERCADO BOM"), _fecho("PREÇOS IMBATÍVEIS SEMPRE"), _rot("FEIJÃO NOTA DEZ", i="t2")])
    (tmp_path / "saidas/p1/v1").mkdir(parents=True)
    (tmp_path / "saidas/p1/v1/edl.json").write_text(json.dumps(sujo), encoding="utf-8")
    (tmp_path / "projetos/p1").mkdir(parents=True)
    (tmp_path / "projetos/p1/pedido.json").write_text(json.dumps({"texto": "reel das ofertas"}), encoding="utf-8")

    class ArmM(Arm):
        def caminho_local(self, k):
            return str(self.raiz / k)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projetos (id TEXT, nome TEXT, dados TEXT)")
    con.execute("INSERT INTO projetos VALUES ('p1', 'Mercado Bom', ?)", (json.dumps({"pedidos": [{"texto": "põe FEIJÃO NOTA DEZ no rótulo", "de": "dono"}]}),))
    ctx = types.SimpleNamespace(projeto="p1", alvo="v1", armazenamento=ArmM(tmp_path), con=con, cfg=types.SimpleNamespace(dados=str(tmp_path / "dados")),
                                progresso=lambda *a, **k: None, job={"etapa": "montagem", "id": "j1", "projeto": "p1"})
    with pytest.raises(Pare):
        MT.etapa_montagem(ctx)
    por = {m["id"]: m["props"] for m in visto["edl"]["motion"]}
    assert por["fecho"]["apoio"] == "" and por["t1"]["titulo"] == "ARROZ DO MERCADO BOM"
    assert por["t2"]["titulo"] == "FEIJÃO NOTA DEZ"                              # o ajuste do dono (pedidos vivos do projeto) vale como fonte
    assert any("imbativeis" in a for a in visto["edl"]["origem"]["avisos"])


# ---------------------------------------------------------------- a conferência: o contexto da etapa, o preço junto, o conserto
def test_contexto_da_conferencia_traz_o_pedido_e_o_nome_do_projeto():
    import sqlite3

    from motor.etapas.qa import contexto_da_etapa

    class ArmQ:
        def ler_json(self, k):
            if k == "projetos/p1/pedido.json":
                return {"texto": "reel", "cliente": "mercado-bom", "obrigatorio": ["escrever preços imbatíveis sempre no fim"], "modo": "ultra"}
            raise FileNotFoundError(k)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projetos (id TEXT, nome TEXT, dados TEXT, criado TEXT, atualizado TEXT)")
    con.execute("CREATE TABLE versoes (id TEXT, projeto TEXT, estado TEXT, criado TEXT)")
    con.execute("INSERT INTO projetos VALUES ('p1', 'Feirão Zirbel', '{}', 'x', 'x')")
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE"), _rot("FEIRÃO ZIRBEL DO ARROZ")])
    ctx = contexto_da_etapa(con, ArmQ(), "p1", "v1", e)
    assert ctx["pedido"] == {"texto": "reel", "cliente": "mercado-bom", "obrigatorio": ["escrever preços imbatíveis sempre no fim"]}
    assert ctx["nome_projeto"] == "Feirão Zirbel"
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=ctx, fontes=None))
    assert "texto_nao_dito" not in (r.get("valor") or {}) and not r.get("bloqueia")              # o dono pediu a frase; «Zirbel» é o nome do projeto
    sem = QF.checar(types.SimpleNamespace(edl=e, contexto={"projeto": "p1"}, fontes=None))
    notas = sem["valor"]["texto_nao_dito"]["notas"]
    assert sem["bloqueia"] is True and any("imbativeis" in n for n in notas) and any("zirbel" in n for n in notas)


def test_bloqueio_do_texto_nao_dito_sobrevive_a_conferencia_do_preco():
    e = _edl([_rot("ARROZ R$ 8,99"), _fecho("PREÇOS IMBATÍVEIS SEMPRE")], fala="hoje tem arroz por 9,99 na promoção")
    fala = {"segmentos": [{"s": 0.5, "e": 3.0, "texto": "arroz por 9,99", "palavras": [[0.5, 1.0, "arroz", 0.9], [1.0, 1.3, "por", 0.9], [1.3, 2.0, "9,99", 0.9]]}]}
    c = types.SimpleNamespace(edl=e, contexto=None, fontes=None, final="f.mp4", mix=None, transcrever=lambda nome, arq: fala)
    r = QF.checar(c)
    assert r["valor"]["precos_x_fala"]["divergentes"] and not r["valor"]["precos_x_fala"].get("legenda_diverge")   # o ramo do preço rodou (cartão, só aviso)
    assert r["bloqueia"] is True and r["ok"] is False and "imbativeis" in r["valor"]["texto_nao_dito"]["notas"][0]


def test_conserto_nao_tira_o_que_o_dono_pediu_e_a_conferencia_aceitou():
    # afirmação que só o pedido prova + um rótulo que ninguém disse: a conferência barra só o rótulo, e o conserto tira só ele
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE"), _rot("PICANHA")])
    ctx = {"pedido": {"texto": "reel", "obrigatorio": ["escrever preços imbatíveis sempre no fim"]}}
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=ctx, fontes=None))
    assert r["bloqueia"] is True and all("picanha" in n or n.startswith("t1:") for n in r["valor"]["texto_nao_dito"]["notas"])
    assert "imbativeis" in r["valor"]["texto_nao_dito"]["de_fora"]               # a afirmação que só o pedido provou fica anotada
    novo, feitos, restantes = CL.consertar(e, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}]})
    assert [m["id"] for m in novo["motion"]] == ["fecho"] and novo["motion"][0]["props"]["apoio"] == "PREÇOS IMBATÍVEIS SEMPRE"
    assert "fatos" not in restantes and any("picanha" in f for f in feitos)
    # as duas pontes valem sozinhas: o texto do dono que a conferência usou (`dono`) e as palavras que ela anotou (`de_fora`)
    for sem in ("dono", "de_fora"):
        valor = {"texto_nao_dito": {k: v for k, v in r["valor"]["texto_nao_dito"].items() if k != sem}}
        novo, _f, _r = CL.consertar(e, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": valor}]})
        assert novo["motion"][0]["props"]["apoio"] == "PREÇOS IMBATÍVEIS SEMPRE", sem
    # a palavra em disputa que o dono escreveu
    d = _edl([_rot("CHÃ DE FORA · LOMBO"), _rot("PICANHA", i="t2")], fala=LOMBO)
    d["origem"] = {"texto_dito": {"regua": TD.REGUA, "disputadas": DISPUTA}}
    r = QF.checar(types.SimpleNamespace(edl=d, contexto={"pedidos": [{"texto": "quero o lombo no rótulo"}]}, fontes=None))
    assert all(n.startswith("t2:") for n in r["valor"]["texto_nao_dito"]["notas"]) and "lombo" in r["valor"]["texto_nao_dito"]["de_fora"]
    for sem in ("nada", "dono", "de_fora"):
        valor = {"texto_nao_dito": {k: v for k, v in r["valor"]["texto_nao_dito"].items() if k != sem}}
        novo, _f, restantes = CL.consertar(d, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": valor}]})
        assert [m["props"]["titulo"] for m in novo["motion"]] == ["CHÃ DE FORA · LOMBO"] and "fatos" not in restantes, sem
    # só a anotação, sem fingir prova: «só hoje» escrito pelo dono vale junto; o conserto não o confunde com «hoje» solto
    so = _edl([_fecho("OFERTAS · SÓ HOJE"), _rot("PICANHA")], fala="vem pra cá que tem oferta")
    r = QF.checar(types.SimpleNamespace(edl=so, contexto={"pedido": {"texto": "escreve só hoje no fim"}}, fontes=None))
    novo, _f, restantes = CL.consertar(so, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}]})
    assert novo["motion"][0]["props"]["apoio"] == "OFERTAS · SÓ HOJE" and "fatos" not in restantes


def test_fecho_sem_marca_ganha_convite_neutro_e_a_conferencia_para_de_barrar():
    f = _fecho(None)
    f["props"]["cta"] = ["OFERTAS", "*SÓ HOJE*"]
    e = _edl([f], fala="vem pra cá")                                             # EDL antigo: sem `origem.marca`
    for _volta in range(2):
        r = QF.checar(types.SimpleNamespace(edl=e, contexto=None, fontes=None))
        if not (r.get("valor") or {}).get("texto_nao_dito"):
            break
        e, feitos, restantes = CL.consertar(e, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}]})
        assert feitos and "fatos" not in restantes
    assert _volta == 1 and e["motion"][0]["props"]["cta"] == TD.CONVITE_NEUTRO   # uma volta de conserto e a conferência seguinte passa
    assert TD.medir(e)["notas"] == []


def test_conserto_que_nao_resolve_nao_conta_como_conserto(monkeypatch):
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=None, fontes=None))
    monkeypatch.setattr(TD, "medir", lambda *a, **k: {"notas": ["ainda sobra"], "de_fora": [], "disputadas": [], "dono": ""})
    _novo, _feitos, restantes = CL.consertar(e, {"aprovado": False, "checagens": [{"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}]})
    assert "fatos" in restantes and "ainda sobra" in CL.DIAGNOSTICO["fatos"]


def test_motivo_do_dono_fala_de_texto_e_nao_de_numero():
    from motor.api import motivos_qa as MQ
    e = _edl([_fecho("PREÇOS IMBATÍVEIS SEMPRE")])
    r = QF.checar(types.SimpleNamespace(edl=e, contexto=None, fontes=None))
    c = {"id": "fatos", "ok": False, "bloqueia": True, "valor": r["valor"]}
    assert MQ.frase(c)["titulo"] == "Texto que ninguém disse" and MQ.frase(c)["id"] == "fatos"
    assert "tiro esse texto da tela" in MQ.frase_do_que_falta([c]) and "número" not in MQ.frase_do_que_falta([c])
    assert MQ.pergunta_do_que_falta([c])["opcoes"][0]["rotulo"] == "Tire o texto"
    numero = {"id": "fatos", "ok": False, "bloqueia": True, "valor": {"precos_x_fala": {"legenda_diverge": [{"tela": "R$ 49,00"}]}}}
    assert MQ.frase(numero)["titulo"] == "Número na tela" and "número" in MQ.frase_do_que_falta([numero])
    assert set(MQ.TABELA) <= set(MQ.ACOES)


# ================================================================ terceira rodada (22/12): a conferência da junção das três frentes
# ---------------------------------------------------------------- o fato de comércio que ninguém disse (lista fechada não fecha)
FATOS = ["ENTREGA EM CASA", "METADE DO PREÇO", "PREÇO BAIXO TODO DIA", "ACEITAMOS PIX", "PREÇO DE ATACADO", "SEM JUROS", "ABERTO DOMINGO",
         "CARTÃO DA LOJA", "LEVE E PAGUE DEPOIS", "DESAFIO ACEITO"]


@pytest.mark.parametrize("texto", FATOS)
def test_filme_de_oferta_so_escreve_no_bloco_e_no_apoio_o_que_foi_dito(texto):
    for camada in (_rot(texto), _rot(texto, modelo="palavra_tela", chave="texto"), _fecho(texto)):
        e = _edl([copy.deepcopy(camada)])                                   # a fala diz preço: filme de oferta
        notas = TD.aplicar(e)
        assert notas and "ninguém disse" in notas[0], (texto, camada["modelo"])
        if camada["modelo"] == "fecho":
            assert e["motion"][0]["props"]["apoio"] == "" and e["motion"][0]["props"]["cta"] == ["VEM PRO", "*MERCADO BOM*"]
        else:
            assert e["motion"] == []
        pedido = _edl([copy.deepcopy(camada)])
        assert TD.aplicar(pedido, {"texto": f"reel das ofertas; escrever {texto.lower()}"}) == []      # o dono pediu: fica
    dita = _edl([_rot(texto)], fala=FALA + " " + texto.lower())
    assert TD.aplicar(dita) == []                                           # a fala diz: fica


def test_o_que_define_o_filme_de_oferta_e_o_de_varejo():
    assert TD.contexto(_edl([]))["venda"] == 2                              # a fala diz preço
    assert TD.contexto(_edl([], fala="o pão sai por 49 centavos"))["venda"] == 2
    assert TD.contexto(_edl([], fala=CHURRASCO))["venda"] == 1              # nomeia contrafilé, sem preço
    assert TD.contexto(_edl([], fala=BASTIDOR))["venda"] == 0
    # sem preço na fala, o nome e o preço na palavra ou o placar dizem que o filme é de oferta
    assert TD.contexto(_edl([_rot("SUCO", i="oferta_B2_0", modelo="palavra_tela", chave="texto")], fala=BASTIDOR))["venda"] == 2
    assert TD.contexto(_edl([{"id": "placar", "modelo": "placar", "de": 1.0, "ate": 9.0, "props": {"total": 3}}], fala=BASTIDOR))["venda"] == 2
    # filme de varejo sem preço: só o texto que fala de comércio pede a fala; o nome de quadro segue livre
    e = _edl([_rot("ENTREGA EM CASA"), _rot("DIRETO PRO FORNO", i="t2"), _rot("DESAFIO ACEITO", i="t3")], fala=CHURRASCO)
    TD.aplicar(e)
    assert [m["id"] for m in e["motion"]] == ["t2", "t3"]
    # filme que não vende nada: nada disso é julgado
    e = _edl([_rot("ENTREGA EM CASA"), _rot("DESAFIO ACEITO", i="t2")], fala=BASTIDOR)
    assert TD.aplicar(e, registrar=False) == []


def test_parte_dita_fica_e_o_comeco_dito_fica_quando_nomeia_uma_coisa():
    e = _edl([_rot("ARROZ · METADE DO PREÇO"), _rot("GOIABA PALUMA GRAÚDA", i="t2"), _rot("PREÇO BAIXO TODO DIA", i="t3"),
              _rot("CAFÉ TORRADO NA HORA E MOÍDO NA LOJA", i="t4")], fala=FALA + " e a goiaba paluma pelo melhor preço, tem café na loja")
    TD.aplicar(e)
    # «PREÇO BAIXO TODO DIA» não vira «PREÇO TODO DIA» nem «PREÇO»: sai inteiro. A frase não perde a palavra do meio («CAFÉ NA HORA E NA LOJA»)
    assert [(m["id"], m["props"]["titulo"]) for m in e["motion"]] == [("t1", "ARROZ"), ("t2", "GOIABA PALUMA"), ("t4", "CAFÉ")]


@pytest.mark.parametrize("apoio", ["ARROZ TIO JOÃO", "FEIJÃO CARIOCA", "ARROZ INTEGRAL", "PREÇO BAIXO TODO DIA"])
def test_apoio_do_fecho_e_texto_de_bloco_e_sai_inteiro(apoio):
    e = _edl([_fecho(apoio + " · @mercadobom")])
    notas = TD.aplicar(e)
    assert notas and e["motion"][0]["props"]["apoio"] == "@mercadobom"      # nunca «ARROZ» sozinho embaixo da logo
    assert e["motion"][0]["props"]["cta"] == ["VEM PRO", "*MERCADO BOM*"]   # o convite é da direção e fica


# ---------------------------------------------------------------- a camada «nome|preço» da frente do produto
def _oferta(texto, i="oferta_B1_0"):
    return {"id": i, "modelo": "palavra_tela", "de": 1.0, "ate": 2.4, "props": {"texto": texto, "cor": "vermelho"}}


CALDO = "tenho caldo de galinha zirbel hoje 2,99 e arroz por 9,99"
ZIRBEL = [{"palavra": "zirbel", "outra": "zebra", "t": 1.0, "fonte": "C01"}]


@pytest.mark.parametrize("texto,fica", [
    ("CALDO ZIRBEL|R$ 2,99", "CALDO|R$ 2,99"),                               # era «CALDO · R$ 2,99»: ponto solto no fim da linha
    ("ZIRBEL|R$ 2,99", "R$ 2,99"),                                           # o nome cai inteiro: fica o preço, sem separador na ponta
    ("ARROZ PREMIUM|R$ 9,99", "ARROZ|R$ 9,99"),
    ("CALDO ZIRBEL · R$ 2,99", "CALDO · R$ 2,99"), ("CALDO ZIRBEL\nR$ 2,99", "CALDO\nR$ 2,99"),      # cada separador volta como veio
    ("ARROZ|ZIRBEL · R$ 9,99", "ARROZ · R$ 9,99"),
])
def test_texto_com_partes_guarda_o_separador_que_tinha(texto, fica):
    e = _edl([_oferta(texto)], fala=CALDO)
    assert TD.aplicar(e, disputadas=ZIRBEL) and e["motion"][0]["props"]["texto"] == fica
    assert TD.aplicar(e, disputadas=ZIRBEL, registrar=False) == []          # e a segunda passada não mexe mais


def test_regua_vale_para_as_camadas_de_nome_e_preco_da_frente_do_produto():
    e = _edl([_oferta("CALDO ZIRBEL"), _oferta("R$ 2,99", "preco_B1_0"), _oferta("R$ 9,99|CADA", "preco_B1_1"),
              {"id": "placar", "modelo": "placar", "de": 0.5, "ate": 9.0, "props": {"total": 2, "marcos": [1.0, 3.0], "mostra": "contador"}}], fala=CALDO)
    TD.aplicar(e, disputadas=ZIRBEL)
    por = {m["id"]: m["props"] for m in e["motion"]}
    assert por["oferta_B1_0"]["texto"] == "CALDO" and por["preco_B1_0"]["texto"] == "R$ 2,99"
    assert por["preco_B1_1"]["texto"] == "R$ 9,99"                          # «cada» ninguém disse: a unidade sai, o preço dito fica
    assert por["placar"] == {"total": 2, "marcos": [1.0, 3.0], "mostra": "contador"}      # o placar não é texto: fica como está


# ---------------------------------------------------------------- o nome que fica igual ao de outro produto
def test_nome_que_perde_a_palavra_e_fica_igual_ao_de_outro_produto_sai_e_a_legenda_volta():
    fala = "temos milho de zirbel 2,99 e o milho verde da horta 3,49"
    sfx = [{"t": 1.0, "som": "tic", "g": -12, "pan": 0}, {"t": 5.0, "som": "tic", "g": -12, "pan": 0}]
    e = _edl([_oferta("MILHO DE ZIRBEL"), _oferta("R$ 2,99", "preco_B1_0"), {**_oferta("MILHO VERDE", "oferta_B1_1"), "de": 5.0, "ate": 6.4}], fala=fala, sfx=sfx)
    notas = TD.aplicar(e, disputadas=ZIRBEL)
    # sem «zirbel» o rótulo seria «MILHO», o mesmo começo de «MILHO VERDE»: duas ofertas de milho. A palavra grande cobre a legenda;
    # sem a camada, a legenda mostra a fala naquele trecho
    assert [m["id"] for m in e["motion"]] == ["preco_B1_0", "oferta_B1_1"]
    assert any("o mesmo de «MILHO VERDE»" in n and "legenda" in n for n in notas) and not any("ficou sem texto" in n for n in notas)
    assert TD.medir(e, disputadas=ZIRBEL)["notas"] == []
    # nome e preço na mesma camada: fica o preço dito
    junta = _edl([_oferta("MILHO DE ZIRBEL|R$ 2,99"), _oferta("MILHO VERDE", "oferta_B1_1")], fala=fala)
    TD.aplicar(junta, disputadas=ZIRBEL)
    assert [m["props"]["texto"] for m in junta["motion"]] == ["R$ 2,99", "MILHO VERDE"]
    # o nome que NÃO perdeu palavra não é mexido, mesmo com outro produto de nome maior no filme
    inteiro = _edl([_oferta("MILHO"), _oferta("MILHO VERDE", "oferta_B1_1")], fala=fala)
    assert TD.aplicar(inteiro, disputadas=ZIRBEL, registrar=False) == []
    # e o que perde palavra sem ficar igual a outro continua na tela, com o que é certo
    so = _edl([_oferta("CALDO ZIRBEL"), _oferta("MILHO VERDE", "oferta_B1_1")], fala=CALDO + " milho verde")
    TD.aplicar(so, disputadas=ZIRBEL)
    assert [m["props"]["texto"] for m in so["motion"]] == ["CALDO", "MILHO VERDE"]
    # nem o que só perdeu a unidade (o NOME não mudou)
    un = _edl([_oferta("MILHO|R$ 2,99|CADA"), _oferta("MILHO VERDE", "oferta_B1_1")], fala=fala)
    TD.aplicar(un, disputadas=ZIRBEL)
    assert [m["props"]["texto"] for m in un["motion"]] == ["MILHO|R$ 2,99", "MILHO VERDE"]


# ---------------------------------------------------------------- a palavra em disputa que a imagem do material mostra
def _com_visao(an, tipo, desc, nota=5):
    an["visao"] = {"provedor": "fixture", "resumo": "r", "momentos": [{"t0": 1.0, "t1": 5.0, "tipo": tipo, "desc": desc, "nota": nota}]}
    return an


def test_palavra_em_disputa_que_a_imagem_do_material_mostra_vale_como_confirmada():
    fim = 2.0 + 0.34 * (len(LOMBO.split()) - 1)
    voz = [{"fonte": "C01", "s0": 2.0, "s1": 7.0, "t0": 10.0, "t1": 15.0, "vel": 1.0}]
    marcada = {"s": round(fim, 2), "e": round(fim + 0.3, 2), "de": "longo,", "para": "lombo", "disputa": ["lombo"]}
    fala = _analise_com_troca(marcada)
    placa = _com_visao({}, "produto", "Close na etiqueta do Lombo suíno com o preço")
    ouviu = _com_visao({}, "fala_evento", "Açougueiro anuncia o lombo sem mostrar o produto")
    edl = {"voz": voz, "fontes": {"C01": {}, "S02": {}}}

    def por_fonte(extra):
        return lambda fid: fala if fid == "C01" else extra
    d = TD.disputadas_no_filme(edl, por_fonte(placa))                       # a placa está numa gravação do próprio filme
    assert [(x["palavra"], x["vista"]) for x in d] == [("lombo", "Close na etiqueta do Lombo suíno com o preço")]
    assert "vista" not in TD.disputadas_no_filme(edl, por_fonte(ouviu))[0]  # a visão que só OUVIU o mesmo áudio não confirma
    assert "vista" not in TD.disputadas_no_filme(edl, por_fonte(None))[0]
    d = TD.disputadas_no_filme(edl, por_fonte(None), material=[placa])      # o resolvedor entrega o material inteiro do projeto
    assert d[0]["vista"]
    # vista: o rótulo fica; a marca é guardada no EDL e quem mede depois, só com as gravações do filme, respeita
    e = _edl([_rot("CHÃ DE FORA · LOMBO")], fala=LOMBO)
    e["voz"], e["fontes"] = [{**e["voz"][0], **voz[0]}], {"C01": {}}
    assert TD.aplicar(e, disputadas=d) == [] and e["motion"][0]["props"]["titulo"] == "CHÃ DE FORA · LOMBO"
    assert e["origem"]["texto_dito"]["disputadas"][0]["vista"]
    depois = TD.disputadas_no_filme(e, lambda fid: fala)                    # a montagem e a conferência: sem a gravação da placa
    assert depois[0]["vista"] and TD.aplicar(e, disputadas=depois, registrar=False) == []
    sem = _edl([_rot("CHÃ DE FORA · LOMBO")], fala=LOMBO)                   # sem a imagem, a disputa continua valendo
    TD.aplicar(sem, disputadas=TD.disputadas_no_filme(edl, por_fonte(None)))
    assert sem["motion"][0]["props"]["titulo"] == "CHÃ DE FORA"
    # a palavra que o DIRETOR trocou na fala não ganha confirmação pela imagem
    d = TD.disputadas_no_filme(edl, por_fonte(_com_visao({}, "produto", "Close no pernil")), corrigidas=[{"de": "peito", "para": "pernil"}])
    assert [("vista" in x) for x in d if x["fonte"] == "corrigir"] == [False]


# ---------------------------------------------------------------- unidade ao lado do preço e nome com cara de verbo
@pytest.mark.parametrize("texto,fala,fica", [
    ("PICANHA R$ 69,90 O QUILO", "a picanha sai por 69,90", "PICANHA R$ 69,90"),
    ("PICANHA R$ 69,90 CADA", "a picanha sai por 69,90", "PICANHA R$ 69,90"),
    ("PICANHA · R$ 6,99 100 G", "a picanha sai por 6,99", "PICANHA · R$ 6,99"),
    ("LEITE R$ 4,99 O LITRO", "o leite tá 4,99", "LEITE R$ 4,99"),
    ("PICANHA R$ 69,90 O QUILO", "a picanha sai por 69,90 o kg", None),      # «kg» e «quilo» são a mesma unidade: fica como está
    ("PICANHA R$ 69,90 A UNIDADE", "a picanha sai por 69,90 cada", None),
    ("PICANHA 500 G · R$ 34,90", "a picanha de meio quilo sai por 34,90", None),      # o tamanho do produto, antes do preço, não é isto
])
def test_unidade_ao_lado_do_preco_so_fica_se_a_fala_traz_a_unidade(texto, fala, fica):
    e = _edl([_rot(texto)], fala=fala)
    notas = TD.aplicar(e, registrar=False)
    assert bool(notas) == (fica is not None) and e["motion"][0]["props"]["titulo"] == (fica or texto)


@pytest.mark.parametrize("texto,fala,fica", [
    ("BISCOITO ZIRBEL CRACKER", "tem biscoito zirbel cracker hoje", "BISCOITO CRACKER"),
    ("CERVEJA ZIRBEL PILSNER", "tem cerveja zirbel pilsner hoje", "CERVEJA PILSNER"),
    ("ENCHER O ZIRBEL", "é dia de encher o zirbel", None),                   # sobraria o verbo sozinho: sai inteiro
    ("TUDO POR", FALA, None),                                                # o que sobra de «TUDO POR R$ 1,99» sem o preço não dito
])
def test_nome_que_termina_com_cara_de_verbo_perde_so_a_palavra_em_disputa(texto, fala, fica):
    e = _edl([_rot(texto)], fala=fala)
    assert TD.aplicar(e, disputadas=ZIRBEL)
    assert [m["props"]["titulo"] for m in e["motion"]] == ([fica] if fica else [])


# ---------------------------------------------------------------- a junção, pelo resolvedor: produto na palavra, placar e a régua
FALAS_LOJA = [(1.0, "valendo o tempo começou gente"),
              (4.0, "temos suco Zirbel hoje 9,99 na oferta do dia"),
              (9.0, "tem o café Serrano de meio quilo por 12,99 viu"),
              (14.0, "e o pão da Vila quentinho 49 centavos cada"),
              (19.0, "então chega pra cá que hoje é dia de oferta")]


def _direcao_loja():
    def bloco(i, funcao, fala, produtos=None):
        b = {"id": i, "funcao": funcao, "intensidade": 4, "falas": [{"id": fala, "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"}
        if produtos:
            b["produtos"] = produtos
        return b
    return {"versao": "1", "tipo_video": "anuncio", "modelo": "evento-reel", "duracao_alvo": 22, "vel_fala": 1.0, "linguagem": "bastidor_vivo",
            "conceito": "teste", "alem_do_pedido": [], "gancho": {"texto_tela": ["3 OFERTAS", "NO RELÓGIO"]},
            "blocos": [bloco("B1", "gancho", "F01.1"),
                       bloco("B2", "oferta", "F01.2", [{"nome": "Suco Zirbel", "na_palavra": "suco Zirbel", "preco": "R$ 9,99"}]),
                       bloco("B3", "oferta", "F01.3", [{"nome": "Café Serrano", "na_palavra": "café Serrano", "preco": "R$ 12,99"}]),
                       bloco("B4", "oferta", "F01.4", [{"nome": "Pão da Vila", "na_palavra": "pão da Vila", "preco": "R$ 0,49"}]),
                       bloco("B5", "convite", "F01.5")],
            "trilha": {"id": "t_teste", "clima": "energia", "curva": [4, 4, 4, 4, 5], "drop_em": "B5"},
            "lista": {"total": 3, "tempo_s": 30, "comeca_em": "o tempo começou"},
            "fecho": {"cta": "VEM PRA LOJA", "apoio": "ENTREGA EM CASA", "arroba": None, "logo_cliente": None}, "riscos": []}


def _resolver_loja(d, outros=(), disputa=True):
    from motor.etapas import direcao as D
    an = analise(falas=FALAS_LOJA)
    if disputa:                                                             # o segundo ouvido trocou «zebra» por «Zirbel», sem escuta às cegas
        s = next(w[0] for sg in an["transcricao"]["segmentos"] for w in sg["palavras"] if w[2] == "Zirbel")
        an["transcricao"]["ouvido"] = {"algo": OC.ALGO, "entrada": "x", "trocas": [{"s": s, "e": s + 0.3, "de": "zebra", "para": "Zirbel"}]}
    cat, _ = catalogo.montar([an], {}, "p_t")
    analises = {an["arquivo"]["id"]: an, **{o["arquivo"]["id"]: o for o in outros}}
    edl, prob = D._resolver_uma(d, catalogo=cat, analises=analises, loja=Loja(), pedido={}, trilhas=TRILHAS)
    assert prob == [], prob
    return edl, an


def _tx(m):
    return str(m["props"].get("texto") or m["props"].get("titulo") or "")


def test_juncao_pelo_resolvedor_produto_na_palavra_placar_e_a_regua_do_dito():
    d = _direcao_loja()
    d["blocos"][2]["texto_tela"] = [{"texto": "ACEITAMOS PIX", "na_palavra": "meio quilo"}]
    edl, _ = _resolver_loja(d)
    por = _por_id(edl)
    assert _tx(por["oferta_B2_0"]) == "SUCO"                                # a palavra em disputa não sobe; o nome dito fica
    assert _tx(por["preco_B2_0"]) == "R$ 9,99" and _tx(por["preco_B3_0"]) == "R$ 12,99"
    assert "R$ 0,49" in " ".join(_tx(m) for m in edl["motion"] if m["id"] in ("oferta_B4_0", "preco_B4_0"))      # «49 centavos», por extenso
    assert por["placar"]["props"]["total"] == 3 and len(por["placar"]["props"]["marcos"]) == 3                 # o placar passa pela régua inteiro
    assert "texto_B3_0" not in por and not (por["fecho"]["props"].get("apoio") or "")                          # o fato que ninguém disse sai
    assert any("ACEITAMOS PIX" in a and "filme de oferta" in a for a in edl["origem"]["avisos"])
    assert any("ENTREGA EM CASA" in a for a in edl["origem"]["avisos"])
    assert "Zirbel" in " ".join(str(w[2]) for w in edl["legendas"]["palavras"])                               # a legenda segue com o melhor palpite
    assert TD.medir(edl)["notas"] == []                                     # e quem confere depois não acha mais nada
    limpo, _ = _resolver_loja(_direcao_loja(), disputa=False)               # sem disputa: o nome inteiro, como a frente do produto escreve
    assert _tx(_por_id(limpo)["oferta_B2_0"]) == "SUCO ZIRBEL"


def test_resolvedor_confirma_a_palavra_em_disputa_pela_imagem_do_material_do_projeto():
    outro = _com_visao(analise(aid="a002", nome="20261118_101500.mov", falas=[(1.0, "olha a ponta de gôndola")], dur=20.0),
                       "produto", "Close nas caixas de suco Zirbel com o cartaz de preço", nota=2)
    edl, an = _resolver_loja(_direcao_loja(), outros=[outro])               # a gravação da placa NÃO entra no filme (nota baixa para
    assert not any("a002" in str(f.get("chave")) for f in edl["fontes"].values())      # apoio de cena): é só material do projeto
    assert _tx(_por_id(edl)["oferta_B2_0"]) == "SUCO ZIRBEL"
    assert [(x["palavra"], bool(x.get("vista"))) for x in edl["origem"]["texto_dito"]["disputadas"]] == [("zirbel", True)]
    # a montagem e a conferência só têm as gravações do filme: respeitam a marca guardada
    depois = TD.disputadas_no_filme(edl, lambda fid: an)
    assert TD.aplicar(copy.deepcopy(edl), disputadas=depois, registrar=False) == []


def test_ficha_e_cartao_ficam_com_as_regras_e_conferencias_deles():
    # a regra do filme de oferta julga o texto de bloco; o cartão de ficha («LONG NECK 275 ML», conferido com fonte por `fatos`) não
    ficha = {"id": "m1", "modelo": "cartao", "de": 1.0, "ate": 4.0, "props": {"titulo": "Arroz", "linhas": ["Pacote retornável", "Grão longo fino"]}}
    e = _edl([ficha])
    assert TD.aplicar(e, registrar=False) == []
    e = _edl([{**ficha, "props": {"titulo": "Arroz", "linhas": ["Pacote imbatível"]}}])      # a afirmação de anúncio continua barrada
    assert TD.aplicar(e) and "imbat" not in json.dumps(e["motion"], ensure_ascii=False).lower()


# ---------------------------------------------------------------- 22/12, quarta rodada: o que sobra do texto aparado é frase limpa
COZINHA = "o molho de tucupi vai na panela com a pimenta e o caldo fica pronto"
TUCUPI = [{"palavra": "tucupi", "outra": "tu cupim", "t": 1.0, "fonte": "C01"}]


@pytest.mark.parametrize("texto,fica", [
    ("MOLHO DE TUCUPI NA PANELA", "MOLHO NA PANELA"),            # a ligação que só existia por causa da palavra sai com ela
    ("CALDO COM O TUCUPI NA PANELA", "CALDO NA PANELA"),         # as duas ligações da frente («com o»)
    ("MOLHO DE TUCUPI", "MOLHO"),                                # no fim, como antes
    ("PIMENTA E TUCUPI NA PANELA", "PIMENTA NA PANELA"),
    ("MOLHO *TUCUPI* NA PANELA", "MOLHO NA PANELA"),             # sem ligação nenhuma: só a palavra
])
def test_a_palavra_que_sai_leva_junto_a_ligacao_que_so_existia_por_causa_dela(texto, fica):
    e = _edl([_rot(texto)], fala=COZINHA)
    notas = TD.aplicar(e, disputadas=TUCUPI)
    assert e["motion"][0]["props"]["titulo"] == fica and len(notas) == 1 and f"-> «{fica}»" in notas[0]
    assert TD.bem_formado(fica, texto) and TD.medir(e, disputadas=TUCUPI)["notas"] == []


@pytest.mark.parametrize("sobra,era,limpa", [
    ("MOLHO NA PANELA", "MOLHO DE TUCUPI NA PANELA", True),
    ("MOLHO DE NA PANELA", "MOLHO DE TUCUPI NA PANELA", False),   # duas ligações emendadas pelo corte
    ("MOLHO DE NA PANELA", None, False),                         # sem o texto de antes: duas preposições seguidas
    ("TUDO POR", "TUDO POR R$ 1,99", False),                     # acaba em preposição
    ("MOLHO DE", "MOLHO DE TUCUPI", False),
    ("E PIMENTA", "TUCUPI E PIMENTA", False),                    # começa pendurado no que saiu
    ("ARROZ KG", "ARROZ 5 KG", False),                           # a unidade sem o número
    ("ARROZ TIPO", "ARROZ TIPO 1", False),
    ("O KG", "R$ 34,99 O KG", False),                            # não diz nada
    ("TUDO", "TUDO POR R$ 1,99", False),
    ("", "TUCUPI", False),
    # o que o diretor escreveu assim, e o corte não criou, passa
    ("QUEM TEM O", "QUEM TEM O", True),
    ("E O PREÇO CAIU", "E O PREÇO CAIU DE NOVO", True),
    ("COM O MELHOR CALDO", "COM O MELHOR CALDO DE TUCUPI", True),
    ("VITAMINA A", "TUCUPI · VITAMINA A", True),
    ("R$ 9,99 O KG", "PICANHA R$ 9,99 O KG", True),              # «O KG» ao lado do preço é unidade de preço
    ("R$ 9,99", "R$ 9,99 CADA", True),
    ("@mercadobom", "OFERTAS · @mercadobom", True),              # o arroba sozinho é texto inteiro
    ("TUDO", "TUDO · FILMAGEM", True),                           # a parte que o diretor escreveu inteira
    ("MOLHO · NA PANELA", "MOLHO · TUCUPI · NA PANELA", True),    # partes são frases à parte
])
def test_bem_formado_e_a_conferencia_unica_do_texto_aparado(sobra, era, limpa):
    assert TD.bem_formado(sobra, era) is limpa


def test_o_que_sobra_sem_ser_frase_limpa_sai_inteiro():
    # a parte que sai deixa a vizinha pendurada: antes ficava «FEITO COM» na tela
    e = _edl([_rot("FEITO COM · TUCUPI")], fala=BASTIDOR)
    notas = TD.aplicar(e, disputadas=TUCUPI)
    assert e["motion"] == [] and any("não era uma frase inteira" in n for n in notas) and any("saiu do filme" in n for n in notas)
    # a negação continua saindo inteira, e o texto sem palavra em disputa não muda uma letra
    e = _edl([_rot("FEITO COM · CARINHO"), _rot("DE NOITE NA ILHA", i="t2")], fala=BASTIDOR)
    antes = copy.deepcopy(e)
    assert TD.aplicar(e, disputadas=TUCUPI, registrar=False) == [] and e == antes


def test_resto_de_frase_que_a_regua_de_antes_gravou_e_julgado_de_novo():
    # o EDL já montado pela régua de antes: o rótulo guarda «MOLHO DE NA PANELA» e a nota do corte guarda o texto inteiro
    nota = "t1: «MOLHO DE TUCUPI NA PANELA» -> «MOLHO DE NA PANELA» («tucupi» é palavra em que os dois ouvidos discordam)"
    boa = "t2: «CALDO PREMIUM» -> «CALDO» (fala de «caldo» e junta «premium», que ninguém disse na fala nem está no pedido)"

    def velho():
        e = _edl([_rot("MOLHO DE NA PANELA"), _rot("CALDO", i="t2")], fala=COZINHA)
        e["origem"] = {"texto_dito": {"regua": TD.REGUA, "tirados": [nota, boa], "disputadas": TUCUPI}}
        return e
    e = velho()
    assert len(TD.medir(e)["notas"]) == 1                                   # a conferência acusa o resto de frase
    notas = TD.aplicar(e, registrar=False)                                  # o caminho da montagem (e o do conserto) refaz o corte
    assert [m["props"]["titulo"] for m in e["motion"]] == ["MOLHO NA PANELA", "CALDO"]
    assert len(notas) == 1 and "«MOLHO DE TUCUPI NA PANELA» -> «MOLHO NA PANELA»" in notas[0]
    assert e["origem"]["texto_dito"]["tirados"] == [boa, notas[0]]          # a nota do corte refeito dá lugar à de hoje
    assert TD.medir(e)["notas"] == [] and TD.aplicar(e, registrar=False) == []
    # a palavra deixou de estar em disputa (a imagem mostrou): o texto inteiro volta, com aviso
    e = velho()
    e["origem"]["texto_dito"]["disputadas"] = [dict(TUCUPI[0], vista=True)]
    notas = TD.aplicar(e, registrar=False)
    assert e["motion"][0]["props"]["titulo"] == "MOLHO DE TUCUPI NA PANELA" and len(notas) == 1 and "voltou a ser" in notas[0]
    # o corte de antes que deixou frase limpa não é mexido: o filme já montado sai igual, byte a byte
    e = velho()
    e["motion"][0]["props"]["titulo"] = "MOLHO"
    e["origem"]["texto_dito"]["tirados"] = [boa]
    antes = copy.deepcopy(e)
    assert TD.aplicar(e, registrar=False) == [] and e == antes


# ---------------------------------------------------------------- 22/12 (conferência da frente)
@pytest.mark.parametrize("sobra,era,limpa", [
    # a marcação do kit vazia ou sem o par: no kit ela abre o destaque e não fecha (a linha inteira saía na cor de destaque)
    ("ARROZ * *", "ARROZ *5 KG*", False),
    ("* * CORTES PRA CEIA", "*3* CORTES PRA CEIA", False),
    ("PICANHA ~ ~", "PICANHA ~R$ 49,90~", False),
    ("*MOLHO NA PANELA", "*MOLHO DE TUCUPI* NA PANELA", False),
    ("*MOLHO* NA PANELA", "*MOLHO* DE TUCUPI NA PANELA", True),
    ("MOLHO *BOM NA PANELA", "MOLHO *BOM DE TUCUPI NA PANELA", True),          # a marcação que já vinha torta não é obra do corte
    # a medida de tempo, distância e temperatura que perdeu o número, a letra que sobrou de um código e a moeda sem o valor
    ("ABERTO H", "ABERTO ATÉ 22H", False),
    ("DAS H ÀS H", "DAS 7H ÀS 22H", False),
    ("MIN NO FORNO", "30 MIN NO FORNO", False),
    ("FORNO POR MIN", "FORNO POR 40 MIN", False),
    ("FORNO A °C", "FORNO A 200°C", False),
    ("GRAUS NO FORNO", "200 GRAUS NO FORNO", False),
    ("ABERTO HORAS", "ABERTO 24 HORAS", False),
    ("PANELA · HORAS DE FORNO", "PANELA 4 KG · 3 HORAS DE FORNO", False),
    ("HÁ ANOS", "HÁ 20 ANOS", False),
    ("VITAMINA B", "VITAMINA B12", False),
    ("MOLHO R$", "MOLHO R$ 39,90", False),
    ("ABERTO H", None, False),
    # a medida que já vinha sem número, ou que ficou com o dela, passa
    ("HORA DO CALDO", "HORA DO CALDO DE TUCUPI", True),
    ("3 HORAS DE FORNO", "3 HORAS DE FORNO · TUCUPI", True),
    ("VITAMINA C", "VITAMINA C · 500 MG", True),
    ("O ANO DO CALDO", "O ANO DO CALDO · 2026", True),
    ("CALDO E PIMENTA", "CALDO R$ 19,90 E PIMENTA", True),                       # o «e» que vinha depois do preço não é letra de código
    ("CALDO R$ 9,99 O KG", "CALDO 5 KG R$ 9,99 O KG", True),                     # «O KG» ao lado do preço é unidade de preço, não resto do peso
    ("CALDO KG", "CALDO 5 KG R$ 9,99 O KG", False),
    # a parte que o diretor escreveu inteira e ninguém aparou vale sozinha; só «e», «ou», «nem» e «mas» continuam pendurados
    ("DE DOMINGO A DOMINGO", "TUCUPI · DE DOMINGO A DOMINGO", True),
    ("QUE TAL UM CALDO?", "TUCUPI · QUE TAL UM CALDO?", True),
    ("COM PIMENTA", "TUCUPI · COM PIMENTA", True),
    ("E MUITO MAIS", "TUCUPI · E MUITO MAIS", False),
    ("OU PIMENTA", "TUCUPI · OU PIMENTA", False),
    ("MAS SÓ HOJE", "TUCUPI · MAS SÓ HOJE", False),
    ("DE PIMENTA", "TUCUPI DE PIMENTA", False),                                 # a parte aparada que começa pendurada continua saindo
])
def test_bem_formado_marcacao_medida_sem_numero_e_parte_intocada(sobra, era, limpa):
    assert TD.bem_formado(sobra, era) is limpa


def test_marcas_fechadas_tira_o_par_vazio_e_a_marca_sem_par():
    assert TD.marcas_fechadas("ARROZ * *", "ARROZ *5 KG*") == "ARROZ"
    assert TD.marcas_fechadas("* * CORTES PRA CEIA", "*3* CORTES PRA CEIA") == "CORTES PRA CEIA"
    assert TD.marcas_fechadas("*TOP * GRÃOS", "*TOP 3* GRÃOS") == "*TOP* GRÃOS"
    assert TD.marcas_fechadas("*PÃO* * *", "*PÃO* *R$ 5*") == "*PÃO*"              # o par vazio é o segundo, não o que fecha o primeiro
    assert TD.marcas_fechadas("*MOLHO NA PANELA", "*MOLHO DE TUCUPI* NA PANELA") == "MOLHO NA PANELA"
    for igual in ("MOLHO NA PANELA", "O *MELHOR*  CALDO", "MOLHO *BOM", ""):         # sem defeito de marca, não muda uma letra
        assert TD.marcas_fechadas(igual, igual) == igual


def test_a_palavra_que_sai_nao_deixa_o_asterisco_dela_aberto():
    # «*MOLHO DE TUCUPI* NA PANELA»: a palavra em dúvida fecha o destaque. Antes ficava «*MOLHO NA PANELA»: no kit, a linha toda em destaque
    e = _edl([_rot("*MOLHO DE TUCUPI* NA PANELA")], fala=COZINHA)
    notas = TD.aplicar(e, disputadas=TUCUPI)
    fica = e["motion"][0]["props"]["titulo"]
    assert fica == "MOLHO NA PANELA" and len(notas) == 1 and TD.bem_formado(fica, "*MOLHO DE TUCUPI* NA PANELA")


def test_parte_intocada_que_comeca_por_de_fica_quando_a_vizinha_sai():
    # antes desta rodada o texto inteiro saía (o começo «DE» contava como resto da parte que saiu)
    e = _edl([_rot("TUCUPI · DE DOMINGO A DOMINGO"), _rot("TUCUPI · E MUITO MAIS", i="t2")], fala=COZINHA + " de domingo a domingo e muito mais")
    TD.aplicar(e, disputadas=TUCUPI)
    assert [m["props"]["titulo"] for m in e["motion"]] == ["DE DOMINGO A DOMINGO"]


def test_resto_de_frase_gravado_em_lista_e_em_efeito_tambem_e_julgado_de_novo():
    def nota(quem):
        return f"{quem}: «MOLHO DE TUCUPI NA PANELA» -> «MOLHO DE NA PANELA» («tucupi» é palavra em que os dois ouvidos discordam)"
    e = _edl([{"id": "g1", "modelo": "cartao_lista", "de": 1.0, "ate": 3.0, "props": {"titulo": "PANELA", "itens": ["MOLHO DE NA PANELA", {"texto": "MOLHO DE NA PANELA"}]}},
              {"id": "g2", "modelo": "gancho", "de": 4.0, "ate": 6.0, "props": {"linhas": ["O CALDO", "MOLHO DE NA PANELA"]}}], fala=COZINHA)
    e["efeitos"] = [{"id": "ef1", "tipo": "texto_atras", "de": 7.0, "ate": 8.0, "texto": "MOLHO DE NA PANELA"},
                    {"id": "ef2", "tipo": "texto_atras", "de": 8.0, "ate": 9.0, "props": {"texto": "MOLHO DE NA PANELA"}}]
    e["origem"] = {"texto_dito": {"regua": TD.REGUA, "tirados": [nota("g1"), nota("g2"), nota("ef1"), nota("ef2")], "disputadas": TUCUPI}}
    voltam = TD._desfazer_mal_aparados(e)
    assert sorted(q for q, *_ in voltam) == ["ef1", "ef2", "g1", "g1", "g2"]
    assert e["motion"][0]["props"]["itens"] == ["MOLHO DE TUCUPI NA PANELA", {"texto": "MOLHO DE TUCUPI NA PANELA"}]
    assert e["motion"][1]["props"]["linhas"] == ["O CALDO", "MOLHO DE TUCUPI NA PANELA"]
    assert e["efeitos"][0]["texto"] == e["efeitos"][1]["props"]["texto"] == "MOLHO DE TUCUPI NA PANELA"
    # e a régua de hoje julga de novo: em lugar nenhum fica o resto de frase
    TD.aplicar(e, registrar=False)
    assert "MOLHO DE NA PANELA" not in json.dumps(e, ensure_ascii=False).replace(nota("g1")[4:], "")


def test_nota_do_corte_refeito_sai_dos_avisos_e_dos_riscos():
    velha = "t1: «MOLHO DE TUCUPI NA PANELA» -> «MOLHO DE NA PANELA» («tucupi» é palavra em que os dois ouvidos discordam)"
    e = _edl([_rot("MOLHO DE NA PANELA")], fala=COZINHA)
    e["origem"] = {"texto_dito": {"regua": TD.REGUA, "tirados": [velha], "disputadas": TUCUPI}, "avisos": [velha, "outro aviso"]}
    e["qa"] = {"riscos": [f"TEXTO NÃO DITO TIRADO DA TELA: {velha}", "outro risco"]}
    notas = TD.aplicar(e)
    assert e["motion"][0]["props"]["titulo"] == "MOLHO NA PANELA" and len(notas) == 1
    assert e["origem"]["avisos"] == ["outro aviso", notas[0]] and "MOLHO DE NA PANELA" not in json.dumps(e["origem"]["avisos"], ensure_ascii=False)
    assert e["qa"]["riscos"] == ["outro risco", f"TEXTO NÃO DITO TIRADO DA TELA: {notas[0]}"]
