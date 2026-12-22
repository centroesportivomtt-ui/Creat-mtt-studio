"""22/12: o som pedido é o som DAQUELA coisa, ou nenhum. Pedido -> gravação no índice REAL (só metadados), sem rede."""
import re
import sqlite3

import pytest
from b_sons_reais import sem_internet  # noqa: F401 - fixture

from motor import sons_reais as SR
from motor.sons_reais import conceitos as CO
from motor.sons_reais import indice as IX
from motor.sons_reais import relevancia as RV


@pytest.fixture(scope="module")
def indice_real(tmp_path_factory):
    """O sqlite do índice real montado UMA vez para o arquivo inteiro (5 MB; por teste seriam centenas)."""
    p = tmp_path_factory.mktemp("sons") / "indice.sqlite"
    IX.montar(IX.JSONL, p)
    return p


@pytest.fixture()
def con(indice_real, monkeypatch, sem_internet):  # noqa: F811
    monkeypatch.setenv("EDITOR_SFX_BANCO", str(indice_real))
    c = IX.abrir(None)
    yield c
    c.close()


def _pedir(con, busca=None, desc=None, papel="pontual", **k):
    return SR.escolher(con, {"busca": busca, "desc": desc or busca}, papel=papel, necessario_s=8.0 if papel == "ambiente" else 1.0, **k)


# (pedido em inglês, em português, papel, o que o nome da 1ª gravação precisa dizer)
ESPERADO = [
    ("supermarket ambience", "ambiente de supermercado", "ambiente", r"shop|supermarket"),
    ("supermarket ambience crowd", "corredor do supermercado", "ambiente", r"shop|supermarket"),
    ("grocery store ambience", "mercearia", "ambiente", r"shop|supermarket"),
    ("checkout counter beep", "caixa do supermercado", "ambiente", r"shop|supermarket"),
    ("butcher shop ambience", "balcão do açougue", "ambiente", r"chilled section"),
    ("kitchen ambience", "cozinha trabalhando", "ambiente", r"kitchen"),
    ("street brazil ambience", "rua com trânsito", "ambiente", r"road|traffic"),
    ("family party backyard", "quintal da casa", "ambiente", r"residential|suburb|town"),
    ("barbecue party ambience", "churrasco no quintal", "ambiente", r"grill|sizzl"),
    ("beach waves", "praia", "ambiente", r"wave|surf"),
    ("rain falling", "chuva caindo", "ambiente", r"rain"),
    ("birds chirping morning", "passarinhos de manhã", "ambiente", r"bird"),
    ("construction site", "obra", "ambiente", r"construction"),
    ("meat sizzle grill", "carne chiando na grelha", "pontual", r"sizzl"),
    ("skewer turning on charcoal grill", "espeto virando na brasa", "pontual", r"sizzl"),
    ("frying oil", "batata fritando", "pontual", r"sizzle_frying"),
    ("knife sharpen", "faca afiando", "pontual", r"knife sharpen"),
    ("knife chop board", "faca na tábua", "pontual", r"knife cutting"),
    ("butcher knife", "faca do açougueiro", "pontual", r"knife cutting"),
    ("bone saw", "serra de osso", "pontual", r"saw"),
    ("meat slap", "carne batendo na tábua", "pontual", r"meat drop"),
    ("salt sprinkle", "sal grosso caindo", "pontual", r"C&S"),
    ("pepper grinder", "moedor de pimenta", "pontual", r"grinder"),
    ("fire crackle", "brasa estalando", "pontual", r"fire ?crackling"),
    ("vegetable crunch", "legume fresco quebrando", "pontual", r"celery|pepper"),
    ("water boiling pot", "água fervendo", "pontual", r"boiling"),
    ("beer open", "latinha abrindo", "pontual", r"can_open"),
    ("beer bottle open", "garrafa de cerveja abrindo", "pontual", r"beerbottle"),
    ("champagne cork pop", "rolha do champanhe", "pontual", r"cork"),
    ("beer pour glass", "chopp servido", "pontual", r"filling a glass"),
    ("ice cubes glass", "gelo no copo", "pontual", r"ice cube"),
    ("glasses clink toast", "taças brindando", "pontual", r"glass"),
    ("cutlery clink", "talheres na mesa", "pontual", r"cutlery"),
    ("plates on table", "pratos na mesa", "pontual", r"dishes"),
    ("espresso machine", "café expresso saindo", "pontual", r"espresso"),
    ("coffee grinder", "moendo café", "pontual", r"coffee grinder"),
    ("paper bag rustle", "sacola de papel", "pontual", r"paper_bag"),
    ("bag plastic", "sacola plástica", "pontual", r"plastic bag"),
    ("cardboard box open", "abrindo a caixa de papelão", "pontual", r"cardboard"),
    ("packing tape", "fita adesiva", "pontual", r"tape"),
    ("cash register", "caixa registradora", "pontual", r"cash-register"),
    ("coins jingle", "moedas na mão", "pontual", r"coin"),
    ("counting money", "contando dinheiro", "pontual", r"money"),
    ("shopping cart", "carrinho de compras", "pontual", r"trolley"),
    ("car trunk open", "porta-malas abrindo", "pontual", r"trunk"),
    ("fridge door open", "porta da geladeira", "pontual", r"refrigerator"),
    ("automatic door open", "porta automática", "pontual", r"slidingglass"),
    ("door bell", "campainha", "pontual", r"door bell"),
    ("roller shutter opening", "porta de aço da loja subindo", "pontual", r"metal gate"),
    ("footsteps walking", "passos", "pontual", r"footsteps"),
    ("motorcycle passing by", "moto do entregador", "pontual", r"motorcycle"),
    ("car passing by", "carro passando", "pontual", r"vehicles"),
    ("thunder", "trovão", "pontual", r"thunder"),
    ("dog barking", "cachorro latindo", "pontual", r"dog.*bark"),
    ("phone ringing", "telefone tocando", "pontual", r"telephone"),
    ("phone notification", "notificação do celular", "pontual", r"notif"),
    ("phone vibrating", "celular vibrando", "pontual", r"vibrate"),
    ("typing keyboard", "digitando no computador", "pontual", r"typing_keyboard"),
    ("clock ticking", "relógio", "pontual", r"clock"),
    ("applause clapping", "palmas", "pontual", r"clapping"),
    ("scissors haircut", "tesoura cortando cabelo", "pontual", r"hair scissor"),
    ("hair clippers buzzing", "máquina de cortar cabelo", "pontual", r"trimmer"),
    ("hair dryer", "secador", "pontual", r"hair dryer"),
    ("spray bottle", "borrifador", "pontual", r"water spray"),
    ("electric drill", "furadeira", "pontual", r"drill"),
    ("hammer nail wood", "martelo no prego", "pontual", r"hammer"),
    ("circular saw wood", "serra cortando madeira", "pontual", r"saw"),
    ("cloth movement", "tecido", "pontual", r"cloth"),
    ("sewing machine", "máquina de costura", "pontual", r"sewing"),
    ("fireworks", "fogos de artifício", "pontual", r"firework"),
    ("creek water flowing", "água de riacho", "pontual", r"river"),
]


@pytest.mark.parametrize("busca,desc,papel,nome", ESPERADO, ids=[e[0] for e in ESPERADO])
def test_pedido_traz_o_som_da_coisa(con, busca, desc, papel, nome):
    for r in (_pedir(con, busca, desc, papel), _pedir(con, None, desc, papel)):       # com a busca em inglês e só com o português
        assert r, f"{busca} / {desc}: vazio"
        assert re.search(nome, f"{r[0]['nome']} {r[0]['biblioteca']}", re.I), r[0]["nome"]
        assert all(x["risco_voz"] == 0 for x in r)
        assert all(SR.conferir_no_indice(con, SR.candidato(x, papel, 8.0), papel) is None for x in r)
    assert [x["id"] for x in _pedir(con, busca, desc, papel)] == [x["id"] for x in _pedir(con, busca, desc, papel)]      # estável


# o que entrava antes, medido em 22/12 no índice real
RUINS = re.compile(r"renewal works|dystopia|signal_loop|gore|creature|slime|newsreel|slingshot|impulse|horse carriage|cartridge|snes|robot|"
                   r"cannon|sword|drone|water crowded|street car|printshop|ironworks|flatbed", re.I)


def test_nenhum_dos_sons_errados_volta(con):
    for busca, desc, papel, _ in ESPERADO:
        for r in _pedir(con, busca, desc, papel):
            assert not RUINS.search(f"{r['nome']} {r['biblioteca']}"), (busca, r["nome"], r["biblioteca"])


@pytest.mark.parametrize("busca,desc", [("scanner beep", "bip do leitor"), ("street market crowd", "feira livre"), ("shopping mall", "shopping"), ("restaurant ambience", "restaurante cheio"),
                                        ("meat grinder", "moedor de carne"), ("mouse click", "clique de mouse"), ("egg crack", "ovo quebrando"),
                                        ("balloon pop", "balão estourando"), ("credit card machine", "maquininha de cartão")])
def test_o_que_o_banco_nao_tem_volta_vazio_e_com_motivo(con, busca, desc):
    for papel in ("pontual", "ambiente"):
        if (busca, papel) == ("scanner beep", "ambiente"):
            continue
        assert _pedir(con, busca, desc, papel) == []
    assert "o banco não tem gravação limpa de" in SR.sem_no_banco({"busca": busca, "desc": desc})
    assert SR.sem_no_banco({"busca": "knife sharpen", "desc": "faca"}) is None


def test_pedido_vago_ou_desconhecido_fica_mudo(con):
    for q in ("ambience", "ambience loop stereo", "soft room tone sound", "happy ambience", "success sound", "som de sucesso", "ambiente animado",
              "beach umbrella opening", "robot arm", "sword fight", "zzzqqq"):
        for papel in ("pontual", "ambiente"):
            assert _pedir(con, q, papel=papel) == [], q


def test_quem_pede_mais_que_o_conceito_ganha_a_gravacao_exata(con):
    assert "umbrella" in _pedir(con, "rain umbrella", papel="ambiente")[0]["nome"].lower()
    assert "typewriter" in _pedir(con, "typewriter carriage")[0]["nome"].lower()


def test_genericas_nao_sustentam_e_o_parcial_so_perde_acao():
    def cob(q, nome, bib="Fake - Library"):
        return RV.cobertura(IX.montar_consulta(q), {"nome": nome, "biblioteca": bib})[1]
    assert not cob("supermarket ambience", "Atmospheric-Ambience")
    assert not cob("scanner beep", "Scan 10") and not cob("meat slap", "Lexi Back Double Slap")
    assert not cob("water pouring glass", "Pour cereal into Glass Bowl")          # falta a coisa (água): não serve
    assert cob("creek water flowing", "Creek water small")                         # falta só a ação
    assert not cob("dog bark", "Dog Drinking")                                     # com duas palavras, precisa das duas
    assert cob("fire crackle", "FireCracklingInAWoodstove") and cob("knife sharpen", "KITCHEN knife sharpening")
    assert not cob("ocean wave", "Xylophone Toy", "Mechanical Wave - Toys")        # fabricante não é assunto
    assert not cob("shopping cart", "Inserting SNES Cartridge")


def test_tema_errado_sai_e_o_da_vida_real_fica():
    def fora(nome, bib="", pedido=""):
        return RV.tema_errado({"nome": nome, "biblioteca": f"Fulano - {bib}"}, pedido)
    for n, b in (("Knife_Sword_Drop", "Blades"), ("Meat,Blood,Long", "Gore"), ("AMBIENCE_SIGNAL_LOOP", "Dystopia"), ("Beep", "Robotic Creatures"),
                 ("hit", "Impulse Cabinetism"), ("Crackle", "8-Bit Games"), ("amb deep", "Doom Drones"), ("fire", "Designed Fire"),
                 ("door", "Haunted Doors"), ("Whoosh fast", "Hits"), ("Laser", "Sci-Fi UI")):
        assert fora(n, b), (n, b)
    for n, b in (("KITCHEN knife sharpening", "Essential Kitchen"), ("Impact Nail Gun 01", "Scene Shop"), ("Toilet Tank", "Old Stuff"),
                 ("Computer Keyboard Space-Bar", "Office"), ("Skil saw", "House"), ("Domino", "SFX for Board Games")):
        assert not fora(n, b), (n, b)
    assert not fora("Whoosh fast", "Hits", "whoosh fast")                          # pedido pelo nome: vale


def test_tabela_de_conceitos_bate_com_o_indice(con):
    chaves = [t[0] for t in CO.TABELA]
    assert len(chaves) == len(set(chaves))
    com_som = [c for c in CO._compilada() if not c["sem"]]
    assert len(com_som) >= 120
    for c in CO._compilada():
        assert c["sem"] != bool(c["pontual"] or c["ambiente"]), c["chave"]           # tem gravação OU está marcado sem
        for papel in ("pontual", "ambiente"):
            for i, corte in c[papel]:
                r = IX.info(con, i)
                assert r and r["principal"] == 1 and r["risco_voz"] == 0 and r["canais"] not in ("surround", "ambisonico"), (c["chave"], i)
                assert r["url_wav"] and (papel == "pontual" or r["dur_s"] >= 20), (c["chave"], i)
                if corte:
                    assert corte[0] + corte[1] <= r["dur_s"] + 0.05 and 0.3 <= corte[1] <= 8.0, (c["chave"], i)
                cand = SR.candidato({**r, "corte": corte}, papel, 14.0)
                assert SR.conferir_no_indice(con, cand, papel) is None, (c["chave"], i)
                if corte and papel == "pontual":
                    assert cand["formato"] == "wav" and cand["trecho"] == [round(corte[0], 3), round(corte[1], 3)]


def test_lista_negra_e_ja_usados_continuam_valendo(con):
    ids = [r["id"] for r in _pedir(con, "meat sizzle grill")]
    assert len(ids) == 3
    assert ids[0] not in [r["id"] for r in _pedir(con, "meat sizzle grill", com_voz={ids[0]})]
    assert not set(ids) & {r["id"] for r in _pedir(con, "meat sizzle grill", excluir=set(ids))}


def test_indice_da_versao_antiga_e_refeito(dados, sem_internet):  # noqa: F811
    p, _ = IX.caminho_banco(None)
    IX.abrir(None).close()
    c = sqlite3.connect(p)
    c.execute("UPDATE meta SET valor='1' WHERE chave='versao'")
    c.commit()
    c.close()
    IX.abrir(None).close()
    assert IX._meta(p)["versao"] == IX.VERSAO_INDICE
