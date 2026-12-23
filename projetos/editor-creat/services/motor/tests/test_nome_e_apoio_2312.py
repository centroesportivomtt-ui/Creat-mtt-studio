"""23/12: o filme do editor contra o filme feito à mão. O nome do produto só em cima do produto certo, o rótulo com o que foi dito junto,
a imagem de apoio que sai com a palavra dela. Tudo com dado sintético."""
import copy
import types

import pytest

from motor.etapas import camadas as CAM
from motor.etapas import produto_falado as PF
from motor.etapas import texto_dito as TD


# ---------------------------------------------------------------- o rótulo diz o que foi dito JUNTO
FALA = ["Hoje tem picanha na loja", "eu usaria o salzinho de parrilla", "top", "Jogou temperou", "botou na brasa e pronto", "o tempero pra churrasco tá aqui"]


def _filme_de_fala(texto, modelo="rotulo", **origem):
    voz = [{"id": f"V{i}", "fonte": "C01", "s0": 2.0 * i, "s1": 2.0 * i + 1.9, "t0": 2.0 * i, "t1": 2.0 * i + 1.9, "vel": 1.0, "texto": t} for i, t in enumerate(FALA)]
    return {"duracao": 14.0, "origem": origem, "voz": voz, "legendas": {"palavras": []},
            "motion": [{"id": "texto_B1_0", "modelo": modelo, "de": 2.0, "ate": 4.0, "props": {"titulo" if modelo == "rotulo" else "texto": texto}}]}


def _texto(edl):
    return next((m["props"].get("titulo") or m["props"].get("texto") for m in edl["motion"]), None)


@pytest.mark.parametrize("modelo", ["rotulo", "palavra_tela"])
@pytest.mark.parametrize("escrito,fica", [
    ("SAL DE PARRILLA NA BRASA", "SAL DE PARRILLA"),            # o sal e a brasa são de frases diferentes
    ("SAL NA BRASA", "SAL DE PARRILLA"),                        # e o nome volta inteiro, como foi dito
    ("SAL NA BRASA E PICANHA", "SAL DE PARRILLA E PICANHA"),    # cada item da lista vale sozinho
    ("PICANHA COM SAL", "PICANHA COM SAL"),                     # a fala não dá outro nome à picanha: fica
    ("TEMPERO DE CHURRASCO", "TEMPERO DE CHURRASCO"),           # dito junto, com outra preposição
    ("PICANHA NA LOJA", "PICANHA NA LOJA"),
    ("BOTOU NA BRASA", "BOTOU NA BRASA"),
])
def test_o_rotulo_so_junta_o_que_a_fala_disse_junto(modelo, escrito, fica):
    edl = _filme_de_fala(escrito, modelo)
    notas = TD.aplicar(edl)
    assert _texto(edl) == fica and bool(notas) is (escrito != fica)
    assert TD.aplicar(copy.deepcopy(edl)) == []                 # a conferência, depois, não acha mais nada
    assert edl["origem"]["texto_dito"]["regua"] == TD.REGUA


@pytest.mark.parametrize("escrito", ["PICANHA E FRANGO", "PICANHA, FRANGO", "PICANHA + FRANGO", "CARNE DE BOI E FRANGO", "PICANHA E LINGUIÇA TOSCANA",
                                     "CHURRASCO COM PICANHA", "BOLO DE CHOCOLATE", "SAL COM FRANGO", "SAL NA BRASA SEM MEDO", "CARNE NA BRASA"])
def test_o_produto_dito_longe_nunca_sai_do_rotulo(escrito):
    edl = _filme_de_fala(escrito)
    for v, t in zip(edl["voz"], ["Hoje tem picanha pro churrasco e a carne de boi", "a gente faz bolo e usa o salzinho de parrilla", "e hoje o recheio é de chocolate",
                                 "tem linguiça toscana e a carne de sol", "botou na brasa sem medo", "e leva o frango"]):
        v["texto"] = t
    assert TD.aplicar(edl) == [] and _texto(edl) == escrito


def test_a_coisa_com_dois_nomes_na_fala_fica_como_o_diretor_escreveu():
    edl = _filme_de_fala("SAL NA BRASA")
    edl["voz"][0]["texto"] = "Hoje tem picanha com sal de churrasco"
    assert TD.aplicar(edl) == [] and _texto(edl) == "SAL NA BRASA"


def test_o_filme_de_antes_e_o_que_nao_e_de_venda_saem_iguais():
    for origem in ({"texto_dito": {"regua": "2026-12-22-so-o-dito"}}, {"olhar_legenda": "x", "texto_rosto": {"algo": "tr5"}}):
        edl = _filme_de_fala("SAL NA BRASA", **copy.deepcopy(origem))
        assert TD.aplicar(edl) == [] and _texto(edl) == "SAL NA BRASA" and not TD.regua_de_hoje(edl)
    edl = _filme_de_fala("SAL NA BRASA")
    edl["voz"][0]["texto"] = "Hoje tem conversa boa"               # nenhuma fala de produto de varejo: nome de quadro é livre
    assert TD.aplicar(edl) == [] and _texto(edl) == "SAL NA BRASA"
    dono = _filme_de_fala("SAL NA BRASA")
    assert TD.aplicar(dono, "quero o texto sal na brasa") == []    # o dono escreveu


def test_ll_e_lh_sao_a_mesma_palavra_ouvida():
    assert TD.disputa("salzinho de parrilha", "salzinho de parrilla") == [] and TD.mesma_escuta("tortilla", "tortilha")
    assert TD.disputa("a vela", "a velha") == ["velha"] and not TD.mesma_escuta("fila", "filha")
    # a disputa que o EDL de antes guardou não derruba mais a palavra
    edl = _filme_de_fala("SAL DE PARRILLA", texto_dito={"disputadas": [{"palavra": "parrilla", "outra": "parrilha,", "t": 3.0}]})
    assert TD.aplicar(edl) == [] and _texto(edl) == "SAL DE PARRILLA"


# ---------------------------------------------------------------- o nome só em cima do produto certo
def _leitura(desc, rostos=(), **m):
    return {"midia": {"w": 1080, "h": 1920}, "sinais": {"rostos": [{"t": t, "caixas": [[0.3, 0.2, 0.2, 0.15, 0.9]]} for t in rostos]},
            "visao": {"momentos": [{"t0": 0.0, "t1": 6.0, "tipo": "produto", "desc": desc, **m}]}}


def _close(texto="PICANHA", modelo="palavra_tela", planos=None, **k):
    return {"duracao": 6.0, "formato": {"w": 1080, "h": 1920}, "sfx": [{"t": 2.0, "som": "texto"}], "voz": [],
            "planos": planos or [{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 6.0, "s0": 0.0, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}],
            "motion": [{"id": "texto_B1_0", "modelo": modelo, "de": 2.0, "ate": 3.4, "props": {"titulo" if modelo == "rotulo" else "texto": texto}, **k}]}


@pytest.mark.parametrize("desc,rostos,fica", [
    ("Câmera foca na bancada com peças grandes de Picanha", (), False),            # várias peças e ninguém sabe qual é a dela
    ("Close em um pacote de linguiça", (), False),                                  # outro produto
    ("Close na etiqueta da Picanha", (), True),                                     # só ela
    ("Câmera foca na bancada com peças grandes de Picanha", (2.1, 2.7, 3.2), True),  # quem fala está em quadro: o texto é a fala
])
def test_nome_de_produto_no_close_so_com_certeza(desc, rostos, fica):
    edl = _close()
    avisos = PF.nome_no_produto_certo(edl, lambda f: _leitura(desc, rostos))
    assert bool(edl["motion"]) is fica and bool(avisos) is (not fica)
    assert (edl["sfx"] == []) is (not fica)                                          # o som do texto sai com ele


def test_com_o_lugar_do_produto_o_nome_vai_para_cima_dele():
    edl = _close()
    ler = _leitura("Bancada com peças de carne", produto="picanha", aparece=True, ponto={"x": 0.5, "y": 0.3})
    assert PF.nome_no_produto_certo(edl, lambda f: ler) == [] and edl["motion"][0]["props"]["y"] == 0.3
    # o zoom muda onde o produto cai na tela
    edl = _close(planos=[{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 6.0, "s0": 0.0, "vel": 1.0, "enquadre": [[0, 2.0, 0.5, 0.4], [1, 2.0, 0.5, 0.4]]}])
    PF.nome_no_produto_certo(edl, lambda f: ler)
    assert edl["motion"][0]["props"]["y"] == pytest.approx(0.3)                      # (0,30 - 0,15) / 0,5
    ler["visao"]["momentos"][0]["ponto"] = {"x": 0.02, "y": 0.3}                     # na beira: o texto no meio cairia em outra peça
    edl = _close()
    PF.nome_no_produto_certo(edl, lambda f: ler)
    assert edl["motion"] == []


def test_o_nome_fica_no_pedaco_certo_do_tempo_dele():
    pl = [{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 3.2, "s0": 0.0}, {"id": "P2", "fonte": "C02", "t0": 3.2, "t1": 6.0, "s0": 0.0}]
    edl = _close(planos=pl)
    an = {"C01": _leitura("Pessoa fala", (2.0, 2.6, 3.1)), "C02": _leitura("Close em pacotes de linguiça")}
    [aviso] = PF.nome_no_produto_certo(edl, an.get)
    assert edl["motion"][0]["de"] == 2.0 and 3.1 <= edl["motion"][0]["ate"] <= 3.3 and "outro produto" in aviso


def test_o_apoio_sai_e_volta_o_take_em_que_o_nome_e_dito():
    """O apoio cobria a fala com a bancada cheia; no take da própria fala a pessoa está em quadro: o texto fica, em cima dela."""
    def filme():
        edl = _close(planos=[{"id": "P1", "bloco": "B1", "fonte": "C01", "t0": 0.0, "t1": 1.5, "s0": 20.0, "vel": 1.0},
                             {"id": "P2", "bloco": "B1", "fonte": "C02", "t0": 1.5, "t1": 4.0, "s0": 0.0, "vel": 1.0},
                             {"id": "P3", "bloco": "B1", "fonte": "C01", "t0": 4.0, "t1": 6.0, "s0": 24.0, "vel": 1.0}])
        edl["voz"] = [{"id": "V1", "fonte": "C01", "s0": 20.0, "s1": 26.0, "t0": 0.0, "t1": 6.0, "vel": 1.0, "texto": "tem picanha"}]
        return edl
    fala = _leitura("Close em pacotes de linguiça")
    fala["visao"]["momentos"][0].update(t0=20.0, t1=26.0, tipo="fala_dono")
    edl = filme()
    [aviso] = PF.nome_no_produto_certo(edl, {"C01": fala, "C02": _leitura("Bancada com peças de Picanha")}.get)
    p = next(p for p in edl["planos"] if p["id"] == "P2")                            # o id fica: os efeitos do plano o citam
    assert (p["fonte"], p["s0"], p["t0"], p["t1"]) == ("C01", 21.5, 1.5, 4.0) and edl["motion"] and "P2 saiu" in aviso
    edl = filme()
    edl["voz"][0].update(t1=3.7, s1=23.7)                                            # a fala acaba antes do apoio: não sobra lasca dele
    PF.nome_no_produto_certo(edl, {"C01": fala, "C02": _leitura("Bancada com peças de Picanha")}.get)
    assert [(p["id"], p["fonte"], p["t1"]) for p in edl["planos"]] == [("P1", "C01", 1.5), ("P2", "C01", 4.0), ("P3", "C01", 6.0)]
    fala["visao"]["momentos"][0]["tipo"] = "produto"                                 # o take da fala mostra outro produto: o apoio fica, o texto sai
    edl = filme()
    PF.nome_no_produto_certo(edl, {"C01": fala, "C02": _leitura("Bancada com peças de Picanha")}.get)
    assert next(p for p in edl["planos"] if p["id"] == "P2")["fonte"] == "C02" and edl["motion"] == []


def test_o_apoio_fica_quando_o_take_da_fala_tambem_nao_da_certeza():
    """A troca só vale se o nome ganhar certeza ali: sem isso o filme perdia a imagem de apoio e, logo depois, o nome também."""
    edl = _close(planos=[{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 1.5, "s0": 0.0, "vel": 1.0}, {"id": "P2", "fonte": "C02", "t0": 1.5, "t1": 4.0, "s0": 0.0, "vel": 1.0},
                         {"id": "P3", "fonte": "C01", "t0": 4.0, "t1": 6.0, "s0": 4.0, "vel": 1.0}])
    edl["voz"] = [{"id": "V1", "fonte": "C01", "s0": 0.0, "s1": 6.0, "t0": 0.0, "t1": 6.0, "vel": 1.0, "texto": "tem picanha"}]
    planos = copy.deepcopy(edl["planos"])
    an = {"C01": _leitura("close de uma peça de carne na bancada"), "C02": _leitura("close suculento de carne sendo fatiada na brasa")}
    [aviso] = PF.nome_no_produto_certo(edl, an.get)
    assert [{**p, "janela": None} for p in edl["planos"]] == [{**p, "janela": None} for p in planos]
    assert edl["motion"] == [] and "saiu" in aviso and "apoio" not in aviso


def test_texto_que_nao_nomeia_produto_preco_e_material_sem_leitura_ficam():
    for texto, ler in (("DIRETO PRO FORNO", _leitura("Close em linguiça")), ("PICANHA|R$ 59,90", _leitura("Close em linguiça")), ("PICANHA", None)):
        edl = _close(texto)
        assert PF.nome_no_produto_certo(edl, lambda f, ler=ler: ler) == [] and edl["motion"]
    oferta = _close()
    oferta["motion"][0]["id"] = "oferta_B1_0"                                        # no filme de oferta o nome dá sentido ao preço
    assert PF.nome_no_produto_certo(oferta, lambda f: _leitura("Várias peças de Picanha")) == [] and oferta["motion"]


def test_nomes_de_produto_le_o_nome_partido_e_o_outro_nome_do_corte():
    n = PF._nomes_de_produto
    assert n("CONTRAFILÉ") == n("peça de Contra Filé") != set() and n("CHÃ DE FORA") == n("o coxão duro na bancada") != set()
    assert n("CHÁ GELADO") == n("CEIA DE NATAL") == n("CARNES SELECIONADAS") == set()


# ---------------------------------------------------------------- a imagem sai com a palavra dela
def test_a_cauda_da_imagem_para_onde_a_frase_abre_outra_oracao():
    from test_apoio_externo import _res
    rv = _res()
    for hoje, rabo, z in (
            (True, "que nós temos", 4.15),          # a frase abre outra oração: a tela volta para quem fala, 0,25 s depois de «brasileiro»
            (False, "que nós temos", 4.8),          # filme de antes sai como era: a imagem ia até o fim da frase
            (True, "do seu domingo.", 4.8),         # a frase inteira ainda é da coisa: a imagem fica até o fim dela
            (True, "na mesa e a gente", 4.5),       # «na mesa» é da coisa; «e a gente», não
            (True, "", 4.15)):
        rv.cena_hoje = hoje
        ws = [[round(3.0 + 0.3 * i, 2), round(3.3 + 0.3 * i, 2), w, "B1"] for i, w in enumerate(("aquele churrasquinho brasileiro " + rabo).split())]
        rv._palavras_filme = lambda L, ws=ws: ws
        assert rv._faixa_do_apoio("apoio", 3.3, 3.3, 5.3, 2.0, 9.0, None, fim=3.9, coisa="churrasco")[1] == pytest.approx(z), rabo


@pytest.mark.parametrize("hoje", [True, False])
def test_o_resolvedor_chama_a_regua_do_nome_antes_da_grade_so_no_filme_de_hoje(hoje):
    edl = {**_close("PICANHA"), "formato": {"w": 1080, "h": 1920}, "legendas": {"palavras": []}, "fontes": {}}
    ler, f = _leitura("Peças de Picanha na bancada"), edl["planos"][0]["fonte"]
    R = types.SimpleNamespace(d={"blocos": []}, cat={}, cena_hoje=hoje, clipe={f: {"arquivo": "a001"}}, an={"a001": ler})
    avisos = CAM.arrumar_com_tarjas(R, edl)
    assert any("PICANHA" in a and "saiu" in a or "fica só" in a for a in avisos) == hoje


def test_o_close_do_produto_vem_para_a_palavra_escrita_na_tela():
    """23/12 (açougue, 9,7 s): o nome gigante do peru entrava sobre quem fala e o peru só aparecia 1,3 s depois."""
    def filme(desc="Close na embalagem da Picanha", **q):
        planos = [{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 3.2, "s0": 5.0, "vel": 1.0}, {"id": "P2", "fonte": "C02", "t0": 3.2, "t1": 5.0, "s0": 0.5, "vel": 1.0, **q}]
        edl = {**_close(planos=planos), "fx": [{"tipo": "gl", "t": 3.2}], "voz": [{"id": "V1", "fonte": "C01", "t0": 0.0, "t1": 5.0, "s0": 5.0, "s1": 10.0}]}
        an = {**_leitura(desc), "midia": {"w": 1080, "h": 1920, "duracao": 6.0}}
        av = PF.adiantar_produto(edl, lambda f: an if f == "C02" else None)
        return [(p["t0"], p["t1"], p["s0"]) for p in edl["planos"]], edl["fx"][0]["t"], av
    planos, t_fx, [aviso] = filme()
    assert planos == [(0.0, 2.0, 5.0), (2.0, 5.0, 0.5)] and t_fx == 2.0 and "PICANHA" in aviso
    parado = [(0.0, 3.2, 5.0), (3.2, 5.0, 0.5)]
    assert filme("Close em um pacote de linguiça") == (parado, 3.2, [])              # o plano seguinte é de outro produto
    assert filme(s0=4.5)[0][1] == (2.0, 5.0, pytest.approx(2.9))                     # a gravação acaba: começa antes na fonte
    assert filme(fonte="C01")[2] == []                                              # sem leitura, ou a própria fala: fica


def test_a_fala_sem_imagem_ganha_a_da_prateleira_e_nada_pago_e_chamado():
    """23/12 (açougue: 4 apoios em 72 s): a oferta local, só com a prateleira da casa."""
    from motor.etapas import broll_frase as BF
    pedidos = []

    class Fora:
        pedido = {}

        def proibido(self):
            return None

        def _na_prateleira(self, x, vistos):
            pedidos.append(x["busca"])
            return {"id": f"{len(pedidos):010d}", "provedor": "prateleira", "licenca": "cc0", "dur": 6.0}

        def achar(self, *a):
            raise AssertionError("a oferta não procura fora da casa")
    enche = " ".join(["palavra"] * 20)
    cat = {"clipes": [{"id": "C01", "falas": [{"id": "F1", "texto": f"olha o tempero {enche} chegou churrasco {enche} e tem batata"},
                                               {"id": "F2", "texto": f"{enche} pega a cerveja"}, {"id": "F3", "texto": f"{enche} bom Natal"}]}]}

    def dire(**k):
        fala = lambda i, de, ate: {"id": i, "de": de, "ate": ate}      # noqa: E731
        return {"tipo_video": "anuncio", "blocos": [{"id": "B1", "falas": [fala("F1", "olha o", "tem batata")], "cobertura": []},
                                                    {"id": "B2", "falas": [fala("F2", "palavra", "a cerveja"), fala("F3", "palavra", "Natal")], "cobertura": []}], **k}
    d = dire()
    rastro = BF.oferecer_apoio(d, cat, Fora())
    na = [(b["id"], c["sobre"], c["na_palavra"]) for b in d["blocos"] for c in b["cobertura"]]
    assert na == [("B1", "F1", "churrasco"), ("B1", "F1", "batata"), ("B2", "F2", "cerveja")]      # nem na abertura, nem na despedida
    assert len(rastro) == 3 and all(c["m"].startswith("M9") and c["apoio"] for b in d["blocos"] for c in b["cobertura"])
    assert BF.oferecer_apoio(d, cat, Fora()) == []                                  # duas vezes não dobra
    for outro in (dire(linguagem="comunicado_claro"), dire(tipo_video="depoimento")):
        assert BF.oferecer_apoio(outro, cat, Fora()) == []
    assert BF.oferecer_apoio(dire(), cat, None) == []


# ---------------------------------------------------------------- o olho de IA pergunta no mesmo pedido
def test_o_olho_pergunta_do_nome_do_produto_antes_do_texto_criativo():
    from motor.etapas.qa import olho_ia
    mot = [{"id": f"texto_{i}", "modelo": "rotulo", "de": 2.0 * i, "ate": 2.0 * i + 1.6, "props": {"titulo": t}}
           for i, t in enumerate(["DICA BOA", "OLHA ISSO", "VEM VER", "SEGREDO", "MESA FARTA", "PICANHA"])]
    edl = {"duracao": 14.0, "motion": mot, "planos": [], "voz": [], "origem": {}}
    pedidos = [p for p in olho_ia.pontos_de_risco(edl) if "nome de produto" in p["motivo"]]
    assert len(pedidos) == 1 and "«PICANHA» está sobre o produto certo?" in pedidos[0]["motivo"] and pedidos[0]["ordem"] <= 2
    assert "nome_no_produto_errado" in olho_ia.TIPOS and "nome_no_produto_errado" in olho_ia.SISTEMA and "nome_no_produto_errado" in olho_ia.NOME_TIPO
    antes = {**edl, "origem": {"texto_dito": {"regua": "2026-12-22-so-o-dito"}}}                    # filme de antes: o mesmo pedido de antes
    assert not any("nome de produto" in p["motivo"] for p in olho_ia.pontos_de_risco(antes))


def test_o_nome_sobre_outro_produto_segura_o_filme_e_o_conserto_e_de_graca(tmp_path, dados, monkeypatch):
    import numpy as np

    from motor import config
    from motor.etapas import conserto_local as CL
    from motor.etapas import qa
    from motor.etapas.qa import olho_ia
    monkeypatch.setenv("EDITOR_CEREBRO", "anthropic")
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "chave-de-teste-nao-usada")
    for k in ("EDITOR_REVISAO_IA", "EDITOR_REVISAO_TETO_USD", "EDITOR_MODELO_REVISAO", "EDITOR_VERTEX_KEY", "EDITOR_REVISAO_IA_PROVEDOR"):
        monkeypatch.delenv(k, raising=False)
    defeito = {"quadro": "Q2", "tipo": "nome_no_produto_errado", "gravidade": "bloqueia", "confianca": 0.95, "descricao": "o nome está em cima da peça vizinha"}
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: ({"resumo": "ok", "defeitos": [defeito]}, {"modelo": "x", "entrada": 1, "entrada_cache": 0, "saida": 1, "custo_usd": 0.01}))
    final = tmp_path / "final.mp4"
    final.write_bytes(b"filme")
    edl = {**_close(), "projeto": "p_teste", "origem": {}}
    c = qa.Conferencia(final, edl, config.carregar(), evidencias=tmp_path / "ev")
    c.quadro = lambda t: np.full((1920, 1080, 3), 90, np.uint8)
    r = olho_ia.checar(c)
    assert not r["ok"] and r["valor"]["defeitos"][0]["gravidade"] == "bloqueia"
    edl["sfx"] = [{"t": edl["motion"][0]["de"], "som": "chip", "g": -12}]
    notas, sem = CL.consertar_recorte(edl, {"defeitos": [dict(r["valor"]["defeitos"][0], t=t) for t in (2.0, 2.4)]})
    assert sem is None and len(notas) == 1 and edl["motion"] == []                 # dois quadros do mesmo nome: um conserto, nada para o diretor
    r = olho_ia.checar(c)                                                          # acusou de novo e não há mais o que tirar: aviso, o filme sai
    assert r["ok"] and r["valor"]["defeitos"][0]["gravidade"] == "aviso"


# ---------------------------------------------------------------- a legenda também é nome em cima de peça
def _fala_o_nome(**origem):
    edl = {**_close(), "motion": [], "origem": origem,
           "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": [[1.9, 2.1, "aqui", 0, 0], [2.2, 2.4, "contra", 0, 0], [2.4, 2.7, "filé", 1, 0], [2.8, 3.0, "bovino", 0, 0]]}}
    return edl, edl["planos"][0]


def test_legenda_com_nome_de_produto_sobe_no_close_que_nao_diz_qual_peca_e():
    edl, p = _fala_o_nome()
    [aviso] = PF.nome_no_produto_certo(edl, lambda f: _leitura("Várias peças de contra filé e coxão duro"))
    lg = edl["legendas"]
    assert lg["y_trechos"] == [[p["t0"], p["t1"], PF.LEGENDA_ALTO_Y]] and "«contra filé»" in aviso
    assert [w[3] for w in lg["palavras"]] == [0, 0, 0, 0]                          # o nome não é a palavra gigante
    for texto in ("Close em contra filé", None):                                   # só a peça certa em quadro, ou ninguém leu: nada muda
        edl, _ = _fala_o_nome()
        assert PF.nome_no_produto_certo(edl, lambda f, x=texto: _leitura(x) if x else None) == [] and "y_trechos" not in edl["legendas"]
    # o olho acusou a legenda: sobe de graça; acusou de novo e não há mais o que mudar: não segura o filme nem vai ao diretor pago
    from motor.etapas import conserto_local as CL
    edl, p = _fala_o_nome()
    acusa = {"defeitos": [{"tipo": "nome_no_produto_errado", "t": 2.5, "gravidade": "bloqueia"}]}
    assert CL.consertar_recorte(edl, acusa)[1] is None and edl["legendas"]["y_trechos"][0][2] == PF.LEGENDA_ALTO_Y
    antes = copy.deepcopy(edl)
    for ac in (acusa, {"defeitos": [{**acusa["defeitos"][0], "t": None}]}):
        notas, sem = CL.consertar_recorte(edl, ac)
        assert sem is None and edl == antes and all(CL.NOTA_NOME in n for n in notas)
