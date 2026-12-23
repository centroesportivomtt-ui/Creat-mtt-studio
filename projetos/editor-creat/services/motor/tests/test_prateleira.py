"""22/12: a prateleira da casa (motor/apoio_externo/prateleira.py): palavra vira conceito sem falso positivo, a escolha vem antes dos bancos e
respeita as proibições, o arquivo só entra se o sha256 confere, e sem rede o filme sai como saía. Nenhum teste faz rede."""
from __future__ import annotations

import hashlib
import json
import re
import time
import types
import urllib.error

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao
from test_apoio_externo import VERDE, VERMELHO, Internet, _consertar, _foto, _reprovado

from motor import disco
from motor.apoio_externo import consultas, fonte, licencas, prateleira
from motor.apoio_externo.rede import Rede, host_ok, pagina_ok
from motor.apoio_externo.servico import Apoio
from motor.cerebro import orcamento
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo
from motor.etapas import direcao as D
from motor.etapas.armazem_b import Armazem
from motor.memoria.loja import Loja

FOTOS = {"brasa-1": _foto(VERMELHO), "brasa-2": _foto(VERDE), "casal": _foto((200, 0, 0))}


def _item(n, conceitos, foto=None, **k):
    b = foto or FOTOS.get(n) or n.encode()
    return {"id": f"pr-{n}", "fonte": "teste", "tipo": "imagem", "conceitos": conceitos, "pt": n, "en": n, "url": f"https://isorepublic.com/{n}.jpg",
            "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b), "w": 853, "h": 1280, "cx": 0.5, "cy": 0.5, "autor": "Ana",
            "pagina": f"https://isorepublic.com/photo/{n}/", "licenca": "cc0", "pessoas": "nenhuma", "porque": "teste", **k}


ITENS = [_item("brasa-1", ["brasa", "churrasco"]), _item("brasa-2", ["brasa"]), _item("picanha", ["picanha", "carne", "brasa"]),
         _item("casal", ["casal"]), _item("arvore", ["natal"]), _item("vela-de-natal", ["vela", "natal"]), _item("vela", ["vela"]),
         _item("manga", ["manga", "fruta"]), _item("batata", ["batata"]), _item("larga", ["praia"], w=6000, h=4000, cx=0.8, cy=0.4)]


@pytest.fixture(autouse=True)
def _isolado(monkeypatch):
    monkeypatch.setattr(Rede, "_descanso", {})
    for n in ("EDITOR_PRATELEIRA", "EDITOR_APOIO_EXTERNO", "EDITOR_APOIO_IA", "PIXABAY_API_KEY", "PEXELS_API_KEY", "EDITOR_APOIO_FILME_MAX", "EDITOR_APOIO_LIVRE_GB"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("EDITOR_APOIO_ABERTOS", "0")
    monkeypatch.setenv("EDITOR_NICE", "0")
    monkeypatch.setattr(disco, "livre", lambda _d: 50 << 30)


@pytest.fixture()
def pequena(tmp_path, monkeypatch):
    """Dez itens inventados com os conceitos de verdade."""
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    arq = tmp_path / "prateleira.json"
    arq.write_text(json.dumps({"fontes": {"teste": {"nome": "Fonte de teste", "licenca": "cc0", "declaracao": "https://isorepublic.com/license/", "diz": "CC0"}},
                               "conceitos": d["conceitos"], "compostos": d["compostos"], "itens": ITENS}), encoding="utf-8")
    monkeypatch.setattr(prateleira, "ARQ", arq)


@pytest.fixture()
def casa(tmp_path):
    cfg = types.SimpleNamespace(dados=tmp_path / "dados", nice=0, threads=2)
    cfg.dados.mkdir()
    return cfg, Armazem(dados=cfg.dados)


class SemOlho:
    """O modelo de imagem não pode ser chamado pela prateleira."""
    def __getattr__(self, n):
        raise AssertionError(f"a prateleira pediu o modelo ({n})")


def _servico(casa, net=None, projeto="p_t", **k):
    return Apoio(casa[0], casa[1], projeto, rede=Rede(net or Internet()), vetorizador=SemOlho(), **k)


def _refs(casa, itens, **k):
    s = _servico(casa, **k)
    return [f and f["ref"] for f, _ in s.achar(itens)]


# ================================================================ 1. o arquivo de verdade
def test_o_arquivo_da_casa_esta_inteiro_e_so_tem_metadado():
    bruto = prateleira.ARQ.read_text(encoding="utf-8")
    d, cat = json.loads(bruto), prateleira.catalogo()
    assert len(d["itens"]) >= 250 and len(cat["itens"]) == len(d["itens"])                     # nenhuma ficha caiu fora na leitura
    assert "base64" not in bruto and "@" not in bruto                                          # nem imagem, nem endereço de e-mail de autor
    assert len({m["sha256"] for m in d["itens"]}) == len(d["itens"]) == len({m["url"] for m in d["itens"]})
    for m in d["itens"]:
        assert host_ok(m["url"]) and pagina_ok(m["pagina"]) and m["licenca"] in ("cc0", "pdm", "pexels") and m["bytes"] <= (60 if m["tipo"] == "video" else 25) << 20, m["id"]
        assert min(m["w"], m["h"]) >= (1080 if m["tipo"] == "video" else 1400), m["id"]
        assert m["pessoas"] in ("nenhuma", "maos", "costas", "silhueta", "desfocada", "parte do corpo", "longe") and m["porque"] and m["pt"] and m["en"], m["id"]
    for f in d["fontes"].values():
        assert f["declaracao"].startswith("https://") and f["diz"]
    for c in ("carne", "churrasco", "brasa", "batata", "natal", "casal", "sal", "ervas", "cerveja", "pao", "queijo", "cafe"):
        assert len(cat["por"].get(c, [])) >= 3, c
    # 22/12 (açougue v14: a mesa com velas entrou como «ceia»): «ceia» saiu da lista de cima. Das 6 fichas, 5 eram mesa posta, velas e
    # enfeite, sem comida; ficou a que tem comida. Poucas e certas: sem imagem certa não entra imagem (faltam ceias com comida no acervo)
    assert 1 <= len(cat["por"]["ceia"]) and all(set(m["conceitos"]) & set(d["conceitos"]["ceia"]["so_com"]) for m in cat["por"]["ceia"])
    for c, x in d["conceitos"].items():                                                        # `so_com` só aponta para conceito que existe
        assert all(k in d["conceitos"] for k in x.get("so_com") or []), c


def test_nenhum_termo_vale_para_dois_conceitos():
    vistos = {}
    for c, x in json.loads(prateleira.ARQ.read_text(encoding="utf-8"))["conceitos"].items():
        for t in x["pt"]:
            k = tuple(prateleira._tokens(t))
            assert vistos.setdefault(k, c) == c, (t, c, vistos[k])


# ================================================================ 2. palavra -> conceito
@pytest.mark.parametrize("texto,quer", [
    ("sal grosso na carne", ["sal", "carne"]), ("batata frita crocante", ["batata_frita"]), ("batata na brasa", ["batata", "brasa"]),
    ("contra-filé grelhado", ["bife"]), ("manga madura", ["manga"]), ("homem dobrando a manga da camisa", []), ("camisa azul de manga", []),
    ("vela acesa", ["vela"]), ("barco à vela", []), ("ele é pão duro", []), ("pão de queijo", []), ("pães fresquinhos", ["pao"]),
    ("vai mandar brasa", []), ("chuva de ofertas", []), ("suco de laranja", ["suco"]), ("ceia de Natal", ["ceia"]), ("moro em Natal RN", []),
    ("peru assado", ["peru"]), ("viagem ao Peru", ["viagem"]), ("banco da praça", []), ("descascar o abacaxi", []), ("lua de mel", []),
    ("chimichurri", ["chimichurri"]), ("água de coco", ["coco"]), ("dar água na boca", []), ("leve de brinde", [])])
def test_conceito_sem_falso_positivo(texto, quer):
    assert prateleira.conceitos_de(texto) == quer


def test_a_palavra_falada_decide_e_busca_de_outro_assunto_nao_e_atendida(pequena, casa):
    assert _refs(casa, [{"busca": "casal com carne na brasa", "palavra": "casal"}]) == ["pr-casal"]
    assert _refs(casa, [{"busca": "batata na brasa", "palavra": "batatinha"}]) == ["pr-batata"]
    assert _refs(casa, [{"busca": "prego enferrujado perto da batata"}, {"busca": "rua pela janela"}, {"busca": "sapateado irlandês", "busca_en": "potato"}, {"busca": "homem arregaçando a manga", "palavra": "manga"}]) == [None] * 4


def test_fala_crua_do_conserto_so_vale_para_palavra_que_nao_engana(monkeypatch):
    assert consultas.da_fala("joga a batata aqui")["busca"] == "batata"
    assert consultas.da_fala("me dá um minuto, amor, e faz a conta") is None
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")
    assert consultas.da_fala("joga a batata aqui") is None


# a revisão de 22/12 (filme de açougue): nome de corte, miúdo e produto composto não é a palavra solta que mora nele
NADA = """língua de boi;língua bovina;coração de boi;rabo de boi;pata de boi;fígado de boi;bucho de boi;rim de boi;osso de boi;cabeça de boi;mocotó de boi;couro de boi;meio boi;costela bovina;
carne de sol;carne seca;carne de soja;caldo de carne;picanha suína;pé de porco;orelha de porco;rabo de porco;banha de porco;barriga de porco;coração de frango;coração de galinha;pé de galinha;moela de frango;
fígado de frango;pele de frango;caldo de galinha;canja de galinha;galinha caipira;torta de frango;coxinha de frango;peito de peru;ovo de codorna;cabeça de peixe;caldo de peixe;ração de peixe;bacalhau;lombo de bacalhau;
casquinha de siri;leite de coco;leite de rosas;leite em pó;leite condensado;creme de leite;doce de leite;pão de queijo;pão de alho;pão de mel;pé de moleque;dente de leite;batata palha;milho verde em lata;milho em conserva;
amido de milho;óleo de milho;água sanitária;água na boca;sabão de coco;sabão em barra;óleo de soja;óleo de coco;azeite de dendê;manteiga de garrafa;manteiga de amendoim;couve manteiga;folha de louro;creme de cebola;creme dental;
farinha de rosca;arroz doce;erva-doce;extrato de tomate;polpa de fruta;vinagre de maçã;suco de uva;suco em pó sabor uva;gelatina de morango;gelatina sabor morango;bala de coco;coco ralado;banana da terra;
maçã do amor;papel toalha;esponja de aço;vela de sete dias;areia de gato;ração de cachorro;casa de cachorro;gás de cozinha;chocolate em pó;ovo de páscoa;bolo de milho;pastel de queijo;pastel de carne;salada de frutas;
salada de maionese;chá de panela;chá de bebê;sal rosa;sal de frutas;queijo ralado;queijo do reino;queijo coalho;semente de abóbora;doce de banana;casca de ovo;segunda-feira;dia de feira;show de bola""".replace("\n", "").split(";")


@pytest.mark.parametrize("nome", NADA)
def test_nome_composto_de_mercado_nao_vira_a_palavra_solta(nome):
    """Pela frase do diretor (com cada palavra do nome falada, e com o inglês dele) e pela fala crua do conserto: a prateleira não mostra nada."""
    for palavra in {nome, *nome.split()}:
        assert prateleira.candidatos({"busca": nome, "palavra": palavra}, projeto="p_t") == [], palavra
    q = consultas.da_fala(f"hoje temos {nome} aqui")
    assert q is None or prateleira.candidatos(q, projeto="p_t") == [], q
    assert not {"cattle", "tea", "apple", "bread", "milk", "chicken", "fish"} & set(consultas.traduzir(nome).split())      # nem o banco de fora procura a coisa errada


@pytest.mark.parametrize("nome,quer", [(n, "carne_crua") for n in ("chã", "chã de fora", "chã de dentro", "peça de chã de fora", "coxão mole", "coxão duro", "maçã de peito", "maçã do peito", "capa de filé", "maminha", "acém",
                                                                 "miolo da paleta", "ponta de agulha", "peito de boi", "peça inteira de boi", "bombom de alcatra")] + [
    ("boi ralado", "carne_moida"), ("patinho moído", "carne_moida"), ("carne de boi", "carne"), ("picanha", "bife"), ("contra-filé", "bife"), ("filé de peito", "frango"), ("filé de frango", "frango"), ("sobrecoxa", "frango"),
    ("coxinha da asa", "frango_frito"), ("asinha", "frango_frito"), ("pernil", "porco"), ("filé mignon suíno", "porco"), ("costelinha de porco", "costela"), ("posta de peixe", "peixe"), ("ovo de galinha", "ovo"), ("leite de vaca", "leite"),
    ("dente de alho", "alho"), ("cabeça de alho", "alho"), ("milho de pipoca", "pipoca"), ("água de coco", "coco"), ("flor de sal", "sal"), ("couve-flor", "couve_flor"), ("café da manhã", "cafe_da_manha"), ("vela de aniversário", "aniversario"),
    ("boi", "boi"), ("chá de camomila", "cha"), ("maçã verde", "maca"), ("galinha", "galinha")])
def test_corte_e_nome_composto_trazem_a_coisa_certa(nome, quer):
    for m in prateleira.candidatos({"busca": nome, "palavra": nome}, projeto="p_t") or [{"conceitos": []}]:
        assert quer in m["conceitos"], m


@pytest.mark.parametrize("busca,mostra", [("suco de laranja", "laranja"), ("salmão grelhado", "salm"), ("ovo frito", "frito"), ("azeitonas", "azeitona"), ("castanha de caju", "caju"), ("espetinho de carne", "carne")])
def test_a_imagem_mostra_o_que_a_frase_pede_e_nao_um_parente(busca, mostra):
    ms = prateleira.candidatos({"busca": busca}, projeto="p_t")
    assert ms and all(mostra in m["pt"].lower() for m in ms)


def test_o_ingles_do_diretor_nao_traz_de_volta_o_que_o_portugues_negou(casa):
    assert _refs(casa, [{"busca": "coração de boi", "busca_en": "beef heart", "palavra": "coração"}, {"busca": "pão de queijo", "busca_en": "cheese bread", "palavra": "pão"}]) == [None, None]
    (f, porque), = _servico(casa).achar([{"busca": "língua de boi", "palavra": "boi"}])
    assert f is None and "engana" in porque
    assert consultas.da_fala("o coração de boi tá barato") is None and consultas.da_fala("Temos o chã de fora hoje")["busca"] == "corte de boi"


def test_chan_com_acento_de_qualquer_jeito():
    import unicodedata
    for t in ("chã de fora", unicodedata.normalize("NFD", "Chã de fora"), "CHÃ DE FORA", "cha de fora"):
        assert prateleira.conceitos_de(t) == ["corte_boi"], t
    assert prateleira.conceitos_de("xícara de chá") == ["cha"]


# ================================================================ 3. a escolha
@pytest.mark.parametrize("produto,busca,palavra", [
    ("Ovo branco", "ovos", "ovo"), ("Pão francês", "pão quentinho", "pão"), ("Pão francês", "pães no forno", "pães"), ("Sal grosso Cisne", "sal", "sal"), ("Uva Itália", "uvas", "uva"), ("Bombom Garoto", "chocolate", "chocolate"),
    ("Chã de fora", "carne crua na tábua", "carne"), ("Chã de fora", "chá", "chã"), ("Contra filé", "bife", "bife"), ("Picanha Maturatta", "bife na chapa", "bife"), ("Muçarela", "tábua de queijos", "queijo"), ("Vinho Santomé", "taça de vinho", "vinho"),
    ("Asinha de frango", "frango assado", "frango"), ("Coca-Cola", "refrigerante gelado", "refrigerante"), ("Mel", "pote de mel", "mel")])
def test_o_produto_declarado_nunca_e_trocado_por_foto(casa, produto, busca, palavra):
    for prods in ([produto], [f"{produto} {palavra}"]):
        assert _refs(casa, [{"busca": busca, "palavra": palavra, "produtos": prods}]) == [None]
        assert prateleira.candidatos({"busca": busca, "palavra": palavra}, projeto="p_t", produtos=prods) == [] or "chã" in palavra
    assert "produto do cliente" in _servico(casa).achar([{"busca": busca, "palavra": palavra, "produtos": [produto]}])[0][1]
    assert _refs(casa, [{"busca": "casal na praia", "palavra": "casal", "produtos": [produto]}]) != [None]              # o resto da fala continua com imagem


# 22/12: «ceia de Natal» saiu desta lista: sobrou uma imagem só (a que tem comida), não há o que revezar
@pytest.mark.parametrize("busca", ["gelo", "cenoura", "mão escrevendo", "refrigerante", "dormir", "janela", "churrasco em família", "linguiça na grelha"])
def test_o_uso_em_outros_filmes_vence_diferenca_pequena_de_nota(casa, busca):
    x, usadas = {"busca": busca}, []
    todas = prateleira.candidatos(x, projeto="p_0", cfg=casa[0])
    for i in range(min(4, len(todas))):
        m = prateleira.candidatos(x, projeto=f"p_{i}", cfg=casa[0])[0]
        prateleira._anotar(casa[0], "usos", m["id"], [f"p_{i}", 1000 + i])
        usadas.append(m["id"])
        assert prateleira.candidatos(x, projeto=f"p_{i}", cfg=casa[0])[0]["id"] == m["id"]                            # remontar o mesmo filme não troca
    assert len(set(usadas)) >= 2 and (len(todas) > 2 or len(set(usadas)) == len(usadas))


def test_vem_antes_dos_bancos_sem_rede_e_sem_modelo(pequena, casa, monkeypatch):
    net = Internet()
    s = _servico(casa, net)
    (f, motivo), = s.achar([{"busca": "brasa", "busca_en": "charcoal", "palavra": "brasa"}])
    assert f["provedor"] == "prateleira" and f["ref"] in ("pr-brasa-1", "pr-brasa-2") and motivo == "" and net.pedidos == [] and fonte.valida(f)
    monkeypatch.setenv("PIXABAY_API_KEY", "chave-falsa-de-teste-0123456789")
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")                                                # desligada: a frase vai para o banco, como antes
    assert s.achar([{"busca": "brasa", "busca_en": "charcoal"}])[0][0] is None and net.pedidos and s.da_prateleira() == ""


def test_nao_repete_no_filme_e_varia_entre_projetos(pequena, casa):
    pede = [{"busca": "brasa", "palavra": "brasa"}] * 4
    achou = _refs(casa, pede)
    assert len(set(achou[:3])) == 3 and achou[3] is None and achou[2] == "pr-picanha"            # a que é mais outra coisa fica por último
    assert achou == _refs(casa, pede)                                                          # o mesmo projeto escolhe sempre igual
    assert {_refs(casa, pede[:1], projeto=f"p_{i}")[0] for i in range(12)} == {"pr-brasa-1", "pr-brasa-2"}
    prateleira.usou(casa[0], achou[0], "p_outro")                                              # outro filme usou: a vez passa
    assert _refs(casa, pede[:1]) == [achou[1]]
    prateleira.usou(casa[0], achou[0], "p_t")                                                  # o uso do próprio filme não muda a escolha dele
    assert _refs(casa, pede[:1]) == [achou[0]]


def test_as_proibicoes_continuam_valendo(pequena, casa):
    assert _refs(casa, [{"busca": "brasa"}], pedido={"proibido": ["cenas de banco de imagem"]}) == [None]
    assert _refs(casa, [{"busca": "brasa"}], recado="não use imagem de fora") == [None]
    assert _refs(casa, [{"busca": "brasa", "origem_ok": "material"}]) == [None]
    assert _refs(casa, [{"busca": "picanha na grelha"}]) == ["pr-picanha"]
    assert _refs(casa, [{"busca": "picanha na grelha", "produtos": ["Picanha Maturatta picanha"]}]) == [None]
    # nem de coadjuvante: a brasa que tem picanha em cima não entra no filme que vende picanha
    assert _refs(casa, [{"busca": "brasa", "produtos": ["Picanha"]}] * 3) .count("pr-picanha") == 0
    assert _refs(casa, [{"busca": "açougue com brasa"}, {"busca": "logo na brasa"}]) == [None, None]


def test_refeicao_so_e_respondida_por_imagem_com_comida(tmp_path, monkeypatch, casa):
    """22/12 (açougue v14: «fazer sua ceia» recebeu a mesa com velas, sem comida). Sem a régua do `so_com` a mesa com velas responde."""
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    itens = [_item("mesa-com-velas", ["ceia", "mesa_posta", "vela"]), _item("ave-na-mesa", ["peru", "ceia"]), _item("chama", ["brasa", "churrasco", "fogo"]),
             _item("bife-na-grelha", ["churrasco", "bife"])]
    arq = tmp_path / "prateleira.json"
    arq.write_text(json.dumps({"fontes": {"teste": {"nome": "Fonte de teste", "licenca": "cc0", "declaracao": "https://isorepublic.com/license/", "diz": "CC0"}},
                               "conceitos": d["conceitos"], "compostos": d["compostos"], "itens": itens}), encoding="utf-8")
    monkeypatch.setattr(prateleira, "ARQ", arq)
    ids = lambda x, **k: [m["id"] for m in prateleira.candidatos(x, projeto="p_t", **k)]  # noqa: E731
    assert ids({"busca": "ceia de Natal", "palavra": "fazer sua ceia"}) == ["pr-ave-na-mesa"]
    assert ids({"busca": "ceia de Natal", "palavra": "fazer sua ceia"}, produtos=["Peru Campo Alegre"]) == []      # o açougue vende peru: fica quem fala
    assert ids({"busca": "churrasco", "palavra": "churrasquinho"}) == ["pr-bife-na-grelha"]                  # chama sozinha não é churrasco
    assert ids({"busca": "brasa", "palavra": "brasa"}) == ["pr-chama"]                                       # e continua sendo brasa
    assert ids({"busca": "mesa posta com velas"})[0] == "pr-mesa-com-velas"                                  # a ficha vale para o que ela mostra
    assert _refs(casa, [{"busca": "ceia de Natal", "palavra": "ceia", "produtos": ["Peru Campo Alegre"]}]) == [None]


def test_a_mesa_com_velas_do_acervo_nao_responde_mais_a_ceia():
    refs = {m["id"] for m in prateleira.candidatos({"busca": "ceia de Natal", "busca_en": "christmas dinner table", "palavra": "fazer sua ceia"}, projeto="p_484280532a")}
    assert "pr-mesa-de-festa-posta-com-velas" not in refs and "pr-ave-assada-sendo-cortada-na-mesa" in refs
    # quem vende peru: a ceia pode ter outra comida, nunca o peru de outra marca
    vende = prateleira.candidatos({"busca": "ceia de Natal", "palavra": "fazer sua ceia"}, projeto="p_t", produtos=["Peru Campo Alegre", "Paleta", "Maminha"])
    assert not {"peru", "bife", "carne_crua"} & {c for m in vende for c in m["conceitos"]}


def test_natal_so_quando_a_frase_fala_de_natal(pequena, casa):
    assert _refs(casa, [{"busca": "vela acesa"}] * 2) == ["pr-vela", None]
    assert "pr-vela-de-natal" in _refs(casa, [{"busca": "vela de natal na mesa", "palavra": "vela"}])


def test_formato_deitado_nao_recebe_foto_em_pe(pequena, casa):
    assert _refs(casa, [{"busca": "brasa"}, {"busca": "praia"}], pedido={"formato": "16:9"}) == [None, "pr-larga"]


# ================================================================ 4. da direção ao filme
def _filme(casa, net, item):
    s = _servico(casa, net)
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [item]
    achar = lambda fs: {}
    achar.fora = s
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar)
    assert prob == []
    return d, edl, s


ITEM = {"busca": "casal cozinhando", "sobre": "F01.2", "na_palavra": "automação", "dur": 1.5}


def test_do_pedido_ao_arquivo_conferido_com_licenca_e_uso_anotado(pequena, casa):
    net = Internet(("casal.jpg", FOTOS["casal"]))
    d, edl, s = _filme(casa, net, dict(ITEM))
    f = d["blocos"][1]["cobertura"][0]["apoio"]
    assert f["ref"] == "pr-casal" and net.pedidos == [] and validar.erros("direcao", d) == [] and validar.erros("edl", edl) == []
    lic = edl["fontes"][fonte.fonte_id(f)]["licenca"]
    assert lic["tipo"] == "cc0" and lic["fonte"] == "prateleira da casa (Fonte de teste)" and lic["pagina"].endswith("/casal/")
    assert BF.materializar_apoio(s, d, edl) == [] and net.pedidos == ["https://isorepublic.com/casal.jpg"]
    reg = casa[1].ler_json(f["chave"][:-4] + ".json")
    assert casa[1].existe(f["chave"]) and reg["declaracao_url"] == "https://isorepublic.com/license/" and reg["autor"] == "Ana"
    assert prateleira._ler_estado(casa[0])["usos"]["pr-casal"][0] == "p_t"


@pytest.mark.parametrize("corpo,volta", [(b"outra foto", False), (urllib.error.HTTPError("https://x", 404, "x", {}, None), False), (TimeoutError("x"), True)])
def test_arquivo_que_mudou_ou_nao_veio_nao_entra_e_descansa(pequena, casa, corpo, volta):
    net = Internet(("casal.jpg", corpo))
    d, edl, s = _filme(casa, net, dict(ITEM))
    avisos = BF.materializar_apoio(s, d, edl)
    assert len(avisos) == 1 and "não entrou" in avisos[0] and validar.erros("edl", edl) == [] and all(p.get("origem") != "apoio" for p in edl["planos"])
    assert not list((casa[0].dados / "cache/apoio/arquivos").glob("*"))
    ate = prateleira._ler_estado(casa[0])["fora"]["pr-casal"]
    assert _refs(casa, [{"busca": "casal"}]) == [None] and (ate - time.time() < 3600) is volta       # a rede caiu: volta logo


def test_o_site_caiu_e_a_irma_de_outro_site_entra_no_lugar(pequena, casa):
    d0 = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    b = FOTOS["brasa-2"]
    irma = {**_item("casal-2", ["casal"], foto=b), "url": "https://freestocks.org/casal-2.jpg", "cx": 0.3}
    mesmo = {**_item("casal-3", ["casal"], foto=b + b"0")}
    d0["itens"] = [ITENS[3], mesmo, irma]
    prateleira.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    net = Internet(("casal-2.jpg", b), ("isorepublic.com", TimeoutError("x")))
    d, edl, s = _filme(casa, net, dict(ITEM))
    antes = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    if d["blocos"][1]["cobertura"][0]["apoio"]["ref"] == "pr-casal-2":                          # o sorteio já caiu na que funciona: força a outra
        prateleira.usou(casa[0], "pr-casal-2", "p_outro")
        d, edl, s = _filme(casa, net, dict(ITEM))
        antes = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    t0, t1 = antes["t0"], antes["t1"]
    assert BF.materializar_apoio(s, d, edl) == [] and validar.erros("edl", edl) == [] and validar.erros("direcao", d) == []
    f = d["blocos"][1]["cobertura"][0]["apoio"]
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    assert f["ref"] == "pr-casal-2" and p["fonte"] == fonte.fonte_id(f) and (p["t0"], p["t1"]) == (t0, t1) and p["enquadre"][0][2] == 0.3
    assert [k for k, x in edl["fontes"].items() if x.get("origem") == "apoio"] == [p["fonte"]] and casa[1].existe(edl["fontes"][p["fonte"]]["chave"])
    assert sum("isorepublic.com" in u for u in net.pedidos) == 1                                 # não insiste no site que caiu


def test_o_recorte_segue_o_ponto_de_foco(pequena, casa):
    _, edl, _ = _filme(casa, Internet(), {**ITEM, "busca": "praia"})
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    assert [kf[2:] for kf in p["enquadre"]] == [[0.8, 0.4], [0.8, 0.4]]
    assert fonte.foco({"provedor": "pixabay", "ref": "1"}) == (0.5, 0.5, False) == fonte.foco({"provedor": "prateleira", "ref": "sumiu"})


def test_a_foto_parada_ganha_movimento_e_o_video_segue_o_zoom_de_antes():
    """23/12: as 4 imagens de apoio do filme eram fotos com 8% de zoom em 2 s: liam como paradas."""
    assert fonte.camera(0, 0.5, 0.5, False) == [[0, 1.0, 0.5, 0.5], [1, 1.08, 0.5, 0.5]]
    quatro = [fonte.camera(k, *fonte.foco({"provedor": "pixabay", "tipo": "imagem"})) for k in range(4)]
    assert len({str(q) for q in quatro}) == 4                                                    # nenhum movimento igual ao vizinho
    for (_, z0, x0, y0), (_, z1, x1, y1) in quatro:
        assert abs(z1 - z0) >= 0.15 or (min(z0, z1) >= 1.15 and abs(x1 - x0) + abs(y1 - y0) >= 0.05)
    assert all(0 <= v <= 1 for q in (fonte.camera(k, 0.99, 0.01, True) for k in range(4)) for kf in q for v in kf[2:])


@pytest.mark.parametrize("busca,palavra", [("churrasco", "churrasquinho"), ("sal grosso", "salzinho"), ("batata", "batatinha"), ("vinho", "vinho")])
def test_o_que_da_fome_vem_antes_da_coisa_parada(casa, busca, palavra):
    ordem = [prateleira.apetite(m) for p in range(12) for m in prateleira.candidatos({"busca": busca, "palavra": palavra}, projeto=f"p_{p}")[:1]]
    melhor = min(prateleira.apetite(m) for m in prateleira.candidatos({"busca": busca, "palavra": palavra}, projeto="p_t"))
    assert melhor < 2 and set(ordem) == {melhor}


def test_conserto_troca_o_take_pela_imagem_da_casa(pequena, casa, monkeypatch):
    edl, an = _reprovado([0.3, 0.35, 0.4, 0.3], 1080, 1920, reserva={"busca": "casal cozinhando"})
    notas, sem, _ = _consertar(monkeypatch, edl, an, _servico(casa, Internet(("casal.jpg", FOTOS["casal"]))))
    assert sem == [] and "prateleira, cc0" in notas[0]


def test_ficha_torta_fica_de_fora_e_arquivo_ausente_nao_derruba(pequena, casa, monkeypatch):
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    tortas = [{"url": "https://golpe.example/x.jpg"}, {"licenca": "cc-by"}, {"sha256": "abc"}, {"cx": 3}, {"conceitos": ["nao_existe"]}, {"pagina": "http://x"}]
    d["itens"] = [{**ITENS[0], "id": f"pr-t{i}", **t} for i, t in enumerate(tortas)] + [ITENS[1]]
    prateleira.ARQ.write_text(json.dumps(d), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    assert list(prateleira.catalogo()["itens"]) == ["pr-brasa-2"]
    monkeypatch.setattr(prateleira, "ARQ", casa[0].dados / "nao-existe.json")
    assert _refs(casa, [{"busca": "brasa"}]) == [None] and prateleira.nomes() == ""


def test_licenca_da_prateleira_e_a_da_lista_branca():
    """23/12: os vídeos da casa vêm do Pexels (uso comercial livre), cada um com a licença dele na ficha."""
    assert all(licencas.permitida({"provedor": "prateleira", "licenca": x}) for x in ("cc0", "pdm", "pexels"))
    assert not any(licencas.permitida({"provedor": "prateleira", "licenca": x}) for x in ("cc-by", "gerada_ia", ""))


# ================================================================ 5. o que o diretor lê
def test_o_diretor_ve_os_nomes_do_que_existe_e_o_texto_pessimista_sai(casa):
    nomes = _servico(casa).da_prateleira()
    txt = D.acervo_para_prompt({}, apoio=True, hf=False, fora=True, prateleira=nomes)
    assert all(re.search(rf"\b{n}\b", nomes) for n in ("brasa", "churrasco", "batata", "sal grosso", "ceia de Natal", "casal"))
    assert nomes in txt and "é para usar" in txt and "quase nunca tem a cena" not in txt and "{" not in nomes and "{nomes}" not in txt and "{resto}" not in txt
    assert orcamento.estimar_tokens(txt) - orcamento.estimar_tokens(D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)) <= 350
    assert "35% a 50%" in D.texto_do_apoio(True, False, nomes) and "35%" not in txt
    assert "quase nunca tem a cena" in D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)     # desligada: o texto de antes, inteiro
