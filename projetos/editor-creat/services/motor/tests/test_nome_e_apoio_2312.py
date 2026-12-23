"""23/12: o filme do editor contra o filme feito à mão. O nome do produto só em cima do produto certo, o rótulo com o que foi dito junto,
a imagem de apoio que sai com a palavra dela. Tudo com dado sintético."""
import copy
import types

import pytest

from motor.etapas import broll_frase as BF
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
def _com_apoio(rabo=("que", "nós", "temos"), t1=6.0):
    pal, t = [], 3.0
    for w in ("aquele", "churrasquinho", "brasileiro", *rabo):
        pal.append([round(t, 2), round(t + 0.4, 2), w])
        t += 0.4
    return {"duracao": 8.0, "origem": {}, "legendas": {"palavras": pal}, "motion": [], "fontes": {},
            "voz": [{"id": "V1", "fonte": "C01", "s0": 10.0, "s1": 16.0, "t0": 0.0, "t1": 6.0, "vel": 1.0, "texto": "x"}],
            "planos": [{"id": "P1", "bloco": "B1", "fonte": "C01", "t0": 0.0, "t1": 3.2, "s0": 10.0, "vel": 1.0},
                       {"id": "P2", "bloco": "B1", "fonte": "Aaaaaaaaaaa", "origem": "apoio", "t0": 3.2, "t1": t1, "s0": 0.15, "vel": 0.95, "etiqueta": {"pt": "churrasco"}}]}


def test_a_imagem_sai_no_fim_da_expressao_e_quem_fala_volta_em_sincronia():
    edl = _com_apoio()
    [nota] = BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"})
    p, volta = edl["planos"][1:]
    assert p["origem"] == "apoio" and p["t1"] == pytest.approx(4.45) and "4,45 s" in nota        # a palavra acaba em 4,2 s
    assert volta["fonte"] == "C01" and "origem" not in volta and (volta["t0"], volta["t1"]) == (p["t1"], 6.0)
    assert volta["s0"] == pytest.approx(10.0 + volta["t0"])                                       # a boca bate com a voz


def test_o_resto_do_nome_da_coisa_ainda_e_da_imagem():
    """«churrasquinho brasileiro do fim de semana.»: a frase inteira é da coisa, e a imagem vai até o fim dela, como o resolvedor manda."""
    for rabo in (("do", "fim", "de", "semana."), ("na", "sua", "casa")):
        edl = _com_apoio(rabo, t1=4.2 + 0.4 * len(rabo))
        antes = copy.deepcopy(edl)
        assert BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"}) == [] and edl == antes
    edl = _com_apoio(("na", "brasa", "e", "a", "gente"))                                           # «na brasa» é da imagem; «e a gente» não
    BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"})
    assert edl["planos"][1]["t1"] == pytest.approx(5.25)


def test_entre_duas_imagens_coladas_nao_nasce_um_pisca_de_rosto():
    def filme(t1):
        edl = _com_apoio(t1=t1)
        edl["planos"].append({**edl["planos"][1], "id": "P3", "fonte": "Abbbbbbbbbb", "t0": t1, "t1": 6.0})
        return edl
    edl = filme(5.05)                                                                             # sobrariam 0,6 s de rosto
    antes = copy.deepcopy(edl)
    assert BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"}) == [] and edl == antes
    edl = filme(5.2)                                                                              # 0,75 s: é uma volta de verdade
    assert BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"}) and [p["t1"] for p in edl["planos"]] == [3.2, 4.45, 5.2, 6.0]


def test_a_imagem_fica_quando_a_sobra_e_so_um_respiro():
    for edl in (_com_apoio((), t1=4.6), _com_apoio(("aí",), t1=4.8)):
        antes = copy.deepcopy(edl)
        assert BF.sair_com_a_palavra(edl, {"Aaaaaaaaaaa": "churrasquinho brasileiro"}) == [] and edl == antes
    sem_voz = _com_apoio()
    sem_voz["voz"] = []                                                                           # ninguém fala por baixo: não há a quem voltar
    antes = copy.deepcopy(sem_voz)
    assert BF.sair_com_a_palavra(sem_voz, {"Aaaaaaaaaaa": "churrasquinho brasileiro"}) == [] and sem_voz == antes


def test_o_resolvedor_chama_as_duas_reguas_antes_da_grade():
    edl = _com_apoio()
    edl["formato"] = {"w": 1080, "h": 1920}
    edl["motion"] = _close("PICANHA")["motion"]
    ler = _leitura("Peças de Picanha na bancada")
    ler["visao"]["momentos"][0].update(t0=10.0, t1=16.0)
    R = types.SimpleNamespace(d={"blocos": []}, cat={}, _ancoras=[{"quem": "apoio de fora M901.1 (B1)", "achou": True, "ouvida": "churrasquinho brasileiro"}],
                              mom={"M901.1": ({"id": "Aaaaaaaaaaa"}, {})}, clipe={"C01": {"arquivo": "a001"}}, an={"a001": ler})
    avisos = CAM.arrumar_com_tarjas(R, edl)
    assert edl["planos"][1]["t1"] == pytest.approx(4.45) and any("PICANHA" in a and "saiu" in a or "fica só" in a for a in avisos)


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


def test_o_nome_sobre_outro_produto_e_aviso_ate_ter_conserto_local(tmp_path, dados, monkeypatch):
    """Sem conserto local, a acusação com «bloqueia» iria para o diretor, que é pago: ela aparece no relatório e não segura o filme."""
    import numpy as np

    from motor import config
    from motor.etapas import conserto_local as CL
    from motor.etapas import qa
    from motor.etapas.qa import olho_ia
    monkeypatch.setenv("EDITOR_CEREBRO", "anthropic")
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "chave-de-teste-nao-usada")
    for k in ("EDITOR_REVISAO_IA", "EDITOR_REVISAO_TETO_USD", "EDITOR_MODELO_REVISAO", "EDITOR_VERTEX_KEY", "EDITOR_REVISAO_IA_PROVEDOR"):
        monkeypatch.delenv(k, raising=False)
    defeito = {"quadro": "Q1", "tipo": "nome_no_produto_errado", "gravidade": "bloqueia", "confianca": 0.95, "descricao": "o nome está em cima da peça vizinha"}
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: ({"resumo": "ok", "defeitos": [defeito]}, {"modelo": "x", "entrada": 1, "entrada_cache": 0, "saida": 1, "custo_usd": 0.01}))
    final = tmp_path / "final.mp4"
    final.write_bytes(b"filme")
    edl = {**_close(), "projeto": "p_teste", "origem": {}}
    c = qa.Conferencia(final, edl, config.carregar(), evidencias=tmp_path / "ev")
    c.quadro = lambda t: np.full((1920, 1080, 3), 90, np.uint8)
    r = olho_ia.checar(c)
    assert r["ok"] and "em cima da peça vizinha" in r["detalhe"] and r["valor"]["defeitos"][0]["gravidade"] == "aviso"
    assert CL.consertar_recorte(edl, r["valor"])[0] == [] and edl["motion"]        # nada vai para conserto nem para o diretor
