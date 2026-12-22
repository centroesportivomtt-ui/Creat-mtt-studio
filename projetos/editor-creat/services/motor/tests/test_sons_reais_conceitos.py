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
    ("checkout counter beep", "caixa do supermercado", "ambiente", r"grocery store, checkout"),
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
    ("fridge door open", "porta da geladeira", "pontual", r"fridge"),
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


@pytest.mark.parametrize("busca,desc", [("shopping mall", "shopping"), ("meat grinder", "moedor de carne"), ("confetti popper", "confete"), ("flour sprinkle", "farinha caindo"),
                                        ("straight razor shave", "navalha"), ("credit card machine", "maquininha de cartão")])
def test_o_que_o_banco_nao_tem_volta_vazio_e_com_motivo(con, busca, desc):
    for papel in ("pontual", "ambiente"):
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


# ---------------------------------------------------------------- a cena é outra (revisão de 22/12)
# (português, inglês): nada disto tem som no banco, e o que saía antes era outra coisa
OUTRA_CENA = [
    # comida e produto não são o bicho vivo
    ("cachorro quente", "hot dog"), ("cachorro quente com molho", "dog"), ("carne de porco na bancada", "pork meat"), ("carne de vaca", "beef meat"), ("carne de vaca", "cow"),
    ("carne de gado fresca", "beef cut"), ("coxa de frango", "chicken meat"), ("coxa de frango", "chicken"), ("bolsa de couro de porco", "pig leather bag"),
    ("ovos de galinha", "chicken eggs"), ("leite de vaca", "cow milk"), ("ração de gato", "cat food"), ("ração de cachorro na prateleira", "dog"), ("corda de cavalo", "horse"),
    ("mel de abelha", "honey"), ("galinha caipira ao molho", "chicken stew"), ("porco inteiro no gancho", "pig"), ("leitão assado na mesa", "roast pig"),
    ("pernil de porco no forno", "pork leg roasting"), ("gato de pelúcia", "stuffed cat"), ("rabo de cavalo pronto", "ponytail"), ("coleira de cachorro", "dog collar"),
    ("cachorro comendo ração", "dog"), ("gato dormindo", "cat"),
    # palavra de outra língua, composto e palavra que o acento muda
    ("salto alto", "high heels"), ("salto de paraquedas", "parachute jump"), ("criança saltando", "kid jumping"), ("carne salteada na frigideira", "meat in pan"),
    ("legumes salteados", "sauteed vegetables"), ("lixando a unha", "nail filing"), ("lixa de unha", "nail file"), ("unhas de gel", "manicure nails"), ("esmaltando a unha", "nail"),
    ("bola de sorvete", "ice cream ball"), ("bola de sorvete", "ball"), ("bola de massa", "dough ball"), ("maca de massagem", "massage table"), ("maca do hospital", "stretcher"),
    ("vela acesa", "candle flame"), ("vela do carro", "spark plug"), ("obra de arte na parede", "art gallery"), ("café da manhã", "breakfast"), ("promoção louca", "crazy sale"),
    ("criança que bebe água", "child drinking"), ("carrinho de bebê", "baby stroller"), ("coração de frango no espeto", "chicken hearts"),
    # a ação manda
    ("lavando o carro", "car wash"), ("lavando o carro", "car"), ("lavando o carro com esponja", "scrub brush"), ("limpando o peixe", "fish scaling"), ("limpando o peixe", "fish"),
    ("amaciando o bife", "meat tenderizer"), ("amaciando o bife", "steak"), ("polindo o capô", "car polishing"), ("cortando a pizza", "pizza cutter"), ("lavando o rosto", "water splash face"),
    # a peça de outra coisa, e o produto parado
    ("grelha do carro", "car grille"), ("grelha do forno", "oven rack"), ("grelha sendo limpa", "grill grate"), ("grelha do radiador", "radiator grille"), ("relógio na vitrine", "watch"),
    ("frasco de remédio na prateleira", "medicine bottle"), ("sapato de salto na vitrine", "high heels display"), ("melancia na gôndola", "watermelon"), ("arroz e feijão no prato", "rice and beans"),
    # palavra solta em inglês que no banco é outra coisa
    ("castanha a granel", "nuts"), ("cardápio na mesa", "menu"), ("toalha quente", "towel"), ("maçã na banca", "apples"), ("cerveja gelada na mesa", "cold beer"),
    ("chave de ouro", "gold key"), ("lata de tinta abrindo", "paint can open"), ("bicicleta ergométrica", "exercise bike"),
    ("descarga elétrica", "electric shock"), ("bateria de cozinha", "cookware set"), ("carrinho de mão na obra", "wheelbarrow"), ("alarme da loja", "store alarm"), ("capacete de moto", "motorcycle helmet"),
    ("abanando a brasa", "fanning embers"), ("limpando o ar condicionado", "cleaning air conditioner"), ("porta-retrato", "picture frame"),
    # "andando" não é bicicleta, manteiga na carne não é torrada, figura de linguagem não faz barulho
    ("fila andando", "running line"), ("o negócio andando", "business moving"), ("a entrega andando", "delivery moving"), ("esteira andando", "treadmill"),
    ("passando manteiga na carne", "butter on meat"), ("batendo o martelo no preço", "hammer price"), ("passando a roupa", "ironing clothes"), ("smash burger na bandeja", "burger tray"),
    ("mordendo o sanduíche", "sandwich crunch"), ("maquininha de cartão", "card machine"),
    # a coisa do som novo, parada ou em outra cena (22/12, com as gravações CC0)
    ("ovo frito", "fried egg"), ("ovos na prateleira", "eggs"), ("balões coloridos na entrada", "colorful balloons"), ("panela de feijão no fogo", "bean pot"), ("pizza no forno", "pizza oven"),
    ("forno ligado", "oven"), ("extintor na parede", "fire extinguisher"), ("alarme de incêndio tocando", "fire alarm"), ("janela abrindo", "window opening"), ("pipoca estourando na panela", "popcorn popping"),
    ("bolo de aniversário", "birthday cake"), ("mouse em cima da mesa", "computer mouse"), ("mangueira de gasolina", "gas pump hose"), ("leitor de cartão", "card reader"), ("festa infantil", "kids party"),
    ("sabonete líquido", "liquid soap"),
    # revisão: tampa que não é de panela, café que não é servido, dispenser de outra coisa, bip de outro aparelho
    ("colocando a tampa na marmita", "putting lid on container"), ("colocando a tampa no copo de açaí", "lid on cup"), ("guardando as tampas dos potes", "storing lids"),
    ("colocando café na prateleira", "stocking shelves"), ("colocando o café na gôndola", "stocking coffee"), ("colocando café no carrinho", "coffee in cart"),
    ("dispenser de guardanapo no balcão", "napkin dispenser"), ("dispenser de papel toalha", "paper towel"), ("dispenser de água", "water dispenser"), ("apertando a válvula de gás", "gas valve"),
    ("bip da maquininha de cartão", "card machine beep"), ("bip da maquininha", "scanner beep"), ("bip da balança", "scale beep"), ("balança bipando", "scale beep"),
]


@pytest.mark.parametrize("desc,busca", OUTRA_CENA, ids=[f"{d}/{b}" for d, b in OUTRA_CENA])
def test_outra_cena_fica_muda(con, desc, busca):
    assert _pedir(con, busca, desc) == [] and _pedir(con, None, desc) == []


# o vizinho certo de cada caso acima continua com som
CENA_CERTA = [
    ("cachorro latindo no quintal", "dog barking", r"dog.*bark"), ("gato miando", "cat meow", r"cat"), ("vaca leiteira no curral", "cow", r"cow"), ("cavalo no pasto", "horse", r"horse"),
    ("galo cantando", "rooster", r"rooster"), ("passarinho cantando na gaiola", "bird singing", r"bird"), ("cortando carne de porco", "pork meat cut", r"knife cutting"),
    ("lombo de porco sendo cortado", "meat on counter", r"knife cutting"), ("picanha na grelha", "grill", r"sizzl"), ("costela de boi assando na brasa", "ribs roasting", r"sizzl"),
    ("cliente andando de salto alto", "high heels walking", r"footsteps"), ("passos de salto alto", "high heel steps", r"footsteps"), ("mordendo a maçã", "apple bite", r"bite"),
    ("bola quicando na quadra", "basketball bounce", r"basketball"), ("lixando a porta", "sanding wood", r"sand"), ("martelando prego na madeira", "hammer nail", r"hammer"),
    ("carro passando", "car passing by", r"vehicles"), ("limpando o balcão", "wiping counter", r"cloth"), ("lavando a alface", "washing lettuce", r"faucet"),
    ("acendendo a vela", "match strike", r"match"), ("sal grosso caindo na picanha", "salt sprinkle", r"C&S"), ("chá sendo servido", "tea pouring", r"filling a glass"),
    ("bebê chorando", "baby crying", r"baby"), ("pá na areia", "shovel sand", r"shovel"), ("louça sendo lavada", "washing dishes", r"sink|kitchen"), ("trena medindo a parede", "tape measure", r"tape_measure"),
    ("ronco da moto", "engine rev", r"royal enfield"), ("moto acelerando", "motorcycle rev", r"royal enfield"), ("ronco do motor do carro", "car engine rev", r"rev"),
    ("ligando a moto", "motorbike start", r"motorcycle.*start"), ("caixa de papelão", "cardboard box", r"cardboard"), ("furadeira na parede", "drill", r"drill"),
    ("comprimidos caindo na mão", "pills", r"pill"), ("motosserra", "chainsaw", r"^chainsaw"), ("escada de alumínio", "ladder", r"^ladder"),
    ("carro andando", "car driving", r"vehicles"), ("o ônibus andando", "bus moving", r"bus"), ("cavalo andando", "horse walking", r"horse"), ("andando de bicicleta", "riding bicycle", r"bicycle"),
    ("pessoal andando", "people walking", r"footsteps"), ("fechando o caixa", "closing cash register", r"cash-register"), ("abrindo o caixa", "open cash register", r"cash-register"),
    ("fechando a caixa", "closing box", r"cardboard"), ("abrindo as caixas", "opening boxes", r"cardboard"), ("amassando o hambúrguer na chapa", "burger smash", r"pressing down sizzling"),
    ("prensando o hambúrguer", "burger press", r"pressing down sizzling"), ("smash burger na chapa", "smash burger", r"pressing down sizzling"), ("passando a máquina", "hair clipper buzzing", r"trimmer"),
    ("maquininha no degradê", "hair clipper buzz", r"trimmer"), ("apertando com a catraca", "ratchet", r"ratchet"), ("cutelo partindo o osso", "cleaver chopping bone", r"knife cutting"),
    ("golpe de cutelo", "cleaver chop", r"knife cutting"), ("esmerilhando", "grinding metal", r"grinding"), ("embrulhando a carne no papel", "wrapping meat paper", r"paper"),
    ("embrulhando presente", "gift wrap", r"present"), ("abrindo a geladeira", "fridge door", r"fridge_open"), ("fechando a geladeira", "closing fridge", r"closing the door"),
    ("fechando a porta", "door close", r"door_close"), ("abrindo a porta", "door open", r"door_open"), ("passando o café no coador", "coffee filter", r"hot water, pour"),
    ("passando manteiga no pão", "butter on bread", r"butter"), ("cortando pimentão", "cutting pepper", r"knife cutting"),
    # o que só as gravações CC0 têm (22/12)
    ("bip do leitor", "scanner beep", r"barcode scanner"), ("produto passando no caixa", "barcode scanner beep", r"barcode scanner"), ("passando compras no caixa", "grocery checkout beep", r"barcode scanner"),
    ("cupom saindo da impressora", "receipt printer", r"receipt printout"), ("impressora imprimindo", "printer printing", r"printer"), ("liquidificador", "blender running", r"blender"),
    ("batedeira batendo a massa", "mixer dough", r"electric mixer"), ("clique do mouse", "mouse click", r"mouse, clicking"), ("balão estourando", "balloon pop", r"popping balloons"),
    ("enchendo balão", "inflating balloon", r"balloon, inflate"), ("tampa de panela", "pot lid", r"pot lid"), ("quebrando os ovos na tigela", "egg crack", r"egg, crack"),
    ("batendo claras em neve", "whisking egg whites", r"mixing, egg"), ("tomando um gole", "gulp", r"swallow"), ("bebendo no canudo", "drinking straw sip", r"straw"),
    ("abrindo o forno", "oven door", r"oven"), ("acendendo o fogão", "gas stove ignition", r"gas stove"), ("álcool em gel na mão", "hand sanitizer pump", r"pump"),
    ("extintor de incêndio disparando", "fire extinguisher spray", r"extinguisher"), ("lavando a calçada com mangueira", "hosing down sidewalk", r"hose"),
    ("limpando a vitrine", "window wiping", r"window, mirror"), ("café sendo servido na xícara", "pouring coffee into mug", r"coffee, into mug"),
    ("fragmentadora de papel", "paper shredder", r"shredder"), ("secadora de roupa", "clothes dryer", r"dryer"),
    ("colocando a tampa na panela", "pot lid", r"pot lid"), ("guardando as panelas", "stacking pots", r"pot lid"), ("café na xícara", "coffee in cup", r"coffee, into mug"),
    ("colocando café na xícara", "pouring coffee", r"coffee, into mug"), ("dispenser de sabonete", "soap dispenser", r"soap pump"), ("dispenser de álcool em gel", "hand sanitizer dispenser", r"soap pump"),
    ("bip de mensagem no celular", "phone notification", r"notif"), ("celular bipando", "scanner beep", r"notif"), ("bip do caixa", "register beep", r"barcode scanner"),
    ("bipando os produtos", "scanner beep", r"barcode scanner"), ("bip no PDV", "scanner beep", r"barcode scanner"), ("bip do checkout", "scanner beep", r"barcode scanner"),
    ("bip do item no caixa", "scanner beep", r"barcode scanner"), ("bip no terminal do caixa", "scanner beep", r"barcode scanner"), ("bip na farmácia", "scanner beep", r"barcode scanner"),
    ("colocando café quente na xícara", "pouring coffee", r"coffee, into mug"), ("colocando mais café no copo", "pouring coffee", r"coffee, into mug"),
]


@pytest.mark.parametrize("desc,busca,nome", CENA_CERTA, ids=[c[0] for c in CENA_CERTA])
def test_a_cena_certa_continua_com_som(con, desc, busca, nome):
    r = _pedir(con, busca, desc)
    assert r and re.search(nome, f"{r[0]['nome']} {r[0]['biblioteca']}", re.I), r and r[0]["nome"]


@pytest.mark.parametrize("desc,busca,nome", [("feira livre", "street market crowd", r"outdoor crowd"), ("restaurante cheio", "restaurant ambience", r"restaurant"), ("festa animada", "party crowd", r"party walla"),
                                             ("lava-rápido", "car wash", r"car wash"), ("fila do caixa", "supermarket checkout", r"checkout"), ("bar cheio à noite", "crowded bar", r"bar walla")])
def test_lugar_com_gente_sem_ninguem_falando(con, desc, busca, nome):
    r = _pedir(con, busca, desc, "ambiente")
    assert r and re.search(nome, r[0]["nome"], re.I), r and r[0]["nome"]


def test_gravacao_exata_da_curadoria_leva_o_corte(con):
    """A busca acha o mesmo arquivo pelo nome: vale o corte conferido, não o arquivo inteiro."""
    r = _pedir(con, "pouring coffee into mug", "café sendo servido na xícara")[0]
    assert r["corte"] and r["id"] == 900034


def test_cada_lingua_le_o_seu_texto_e_o_acento_conta():
    def chave(t, ingles, papel="pontual"):
        r = CO.do_texto(t, ingles, papel)
        return r and r[0]["chave"]
    assert chave("salt", True) == "sal" and chave("salto", False) is None and chave("salt", False) is None
    assert chave("nails into wood", True) == "martelo" and chave("nails", True) is None
    assert RV.distinguir("Maçã") != RV.distinguir("maca") and RV.distinguir("chá") != RV.distinguir("chã") and RV.distinguir("cocô") != RV.distinguir("coco")
    assert RV.distinguir("fechando o caixa") != RV.distinguir("fechando a caixa") == "fechando a caixa" and RV.distinguir("no caixa de som") == "no caixa de som"
    assert RV.distinguir("Açaí na TIGELA") == "acai na tigela"
    assert IX.montar_consulta("maca de massagem", "pt") == [] and IX.montar_consulta("salto", "pt") == []             # sem tradução: não procura
    assert IX.montar_consulta("porta de vidro", "pt") == IX.montar_consulta("porta de vidro")


def test_todo_padrao_diz_a_lingua_e_as_familias_de_verbo_existem():
    for c in CO._compilada():
        assert c["pt"].pattern and c["en"].pattern
        assert c["verbos"] <= set(CO.VERBOS) | {"bicho"}, c["chave"]


# ---------------------------------------------------------------- o mesmo conceito duas vezes no filme
def test_dois_pedidos_do_mesmo_som_nunca_tocam_a_mesma_gravacao(con):
    """A 1ª escolha do pedido 1 não veio e a reserva dele é a 1ª escolha do pedido 2: a reserva é do 2, e só ele toca."""
    def cand(i):
        return SR.candidato({**IX.info(con, i), "corte": None}, "pontual", 1.0)
    a = {"id": "R01", "papel": "pontual", **cand(2174), "reservas": [cand(568), cand(45)]}
    b = {"id": "R02", "papel": "pontual", **cand(568), "reservas": [cand(45)]}
    livres = SR._livres([a, b])
    assert [c["id_banco"] for _, c in livres(a)] == [2174, 45] and [k for k, _ in livres(a)] == [0, 2]
    livres.pegou(45)
    assert [c["id_banco"] for _, c in livres(b)] == [568]                              # e a reserva que o 1 pegou não volta no 2


@pytest.mark.parametrize("desc, busca, bicicleta", [("andando de carro", "driving car", False), ("andando de skate", "skateboarding", False),
                                                    ("andando de ônibus", "riding bus", False), ("andando de bicicleta", "riding bicycle", True), ("pedalando na rua", "cycling", True)])
def test_andar_de_outra_coisa_nao_e_bicicleta(desc, busca, bicicleta):
    from motor import sons_reais as S
    from motor.sons_reais import indice as IX
    con = IX.abrir(None)
    r = S.escolher(con, {"busca": busca, "desc": desc}, papel="ambiente", necessario_s=5)
    assert any("bicycle" in x["nome"].lower() or "bike" in x["nome"].lower() for x in r[:1]) is bicicleta
