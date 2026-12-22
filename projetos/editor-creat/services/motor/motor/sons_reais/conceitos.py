"""Conceitos do comércio local e da vida real -> gravações escolhidas A DEDO no índice (22/12).

A busca por palavra não basta: "meat sizzle grill" não existe no banco com esse nome, e quem tem o som é «Pressing Down Sizzling
Burger». Aqui cada conceito tem as palavras que o chamam e os ids das gravações, da melhor para a reserva. Cada id foi BAIXADO e
medido fora do servidor em 22/12: espectrograma (chiado contínuo na fritura, estalos soltos na brasa, ataque seco na faca),
nível, silêncio, classificador de som (CLAP) contra todos os outros conceitos e o transcritor local do motor (menos de 3
palavras, o mesmo corte da produção). O que era quase mudo, chiado, som desenhado, de quatro canais ou acusado de voz ficou de
fora. O transcritor inventa palavra em som ritmado (passo, batida, grilo) e nem sempre a mesma: por isso as reservas.
O repositório só leva o número: o áudio continua no archive.org (a licença da Sonniss proíbe redistribuir).

Como o pedido é lido (as regras, nesta ordem):
1. Cada língua no seu texto: o padrão em português lê a `desc`, o em inglês lê a `busca`. "salto alto" não é "salt".
2. O acento conta quando muda a palavra (`relevancia.distinguir`): maçã não é maca, chá não é chã, bebê não é "bebe".
3. O composto vence a palavra solta (`COMPOSTOS`): cachorro quente não late, bola de sorvete não quica, unha não é prego.
4. O som é o da coisa que ABRE a frase, ou o da ação: "pote de mel" é pote, "couro de porco" é couro.
5. Bicho só quando a cena é o bicho vivo: "carne de vaca" e "coxa de frango" não mugem nem piam.
6. Havendo verbo, o som é da AÇÃO sobre o objeto: "lavando o carro" não é carro passando. Conceito que não aceita o verbo
   (4º campo da linha) não serve; aí só vale gravação do banco que diga a coisa E a ação.
7. Produto parado ("na vitrine", "na prateleira") não faz som.
Nada passou = vazio, com o motivo. Nunca um parecido.

Formato de uma gravação: "id" (o arquivo inteiro ou os primeiros segundos) ou "id@inicio+duracao" (só o trecho em que o som
acontece, em segundos do WAV). `SEM` = o banco não tem esse som limpo e sem voz: o pedido volta vazio, com o motivo.
Nos padrões, "@" é um artigo opcional ("abrindo @porta" = "abrindo a porta", "abrindo porta").
"""
from __future__ import annotations

import functools
import re

from motor.sons_reais import relevancia as RV

SEM = "sem"
# matéria e companhia: não dizem a coisa em inglês nem no lugar ("ice cubes glass", "balcão do açougue")
COMPANHIA = frozenset("""water agua meat carne food comida drink bebida beer cerveja wine vinho juice suco soda glass vidro copo metal wood wooden madeira plastic plastico leather crowd people
gente customers clientes chef cook butcher baker barber waiter worker man woman machine maquina engine motor hair cabelo skin oil oleo fat gordura butter
close up table mesa counter balcao floor chao wall parede board tabua pan pans pot pots knife faca bottle garrafa can lata bag sacola box caixa cube cubes
movement movements motion celebration party shaker set stack pile fries chips crust cut crack cracks crow moo cluck flyover flyby hit rub touch
computer computador tela screen batata batatas potato frango peixe fish queijo cheese corredor prateleira aisle shelf fila mesas
business shop store market loja mercado kitchen cozinha street rua garden jardim backyard house trees arvores leaves""".split())
_RE_LIGACAO = re.compile(r"\b(?:in|on|into|onto|at|with|from|over|under|near|through|inside|while|during|against)\b")

# ---------------------------------------------------------------- verbos: a ação que se vê na cena, por família
# (radicais em português, formas em inglês). `soar` e `mostrar` são neutros: não dizem outro som.
VERBOS = {
    "abrir": ("abr fech destranc tranc", "open clos shut unlock lock slam"),
    "mover": ("pass cheg sa entr and caminh corr aceler dirig pilot atravess rod rol estacion sub desc anda", "driv pass rid arriv walk run mov roll accelerat"),
    "puxar": ("pux arrast empurr desliz afast", "drag pull push slid scrap"),
    "cair": ("ca derram jog solt escorr polvilh espalh derrub arremess", "drop fall throw toss sprinkl spill shak"),
    "por": ("coloc pond bot encaix peg tir guard arrum organiz mex manuse retir entreg separ cont carreg descarreg mont desmont empilh embal dobr pendur vest repo pes escolh_ segur", "put plac pick grab tak handl pack unpack stack count rustl fold carr hold remov unload"),
    "cortar": ("cort fati pic descasc desoss trinch ral apar rasp", "cut slic chop dic carv peel trim grat saw shav"),
    "quebrar": ("quebr part rasg mord mastig amass esmag esprem estour", "break snap crack rip tear bit crunch squeez crush burst chew eat sip gulp slurp"),
    "lavar": ("lav enxagu ensabo", "wash rins soap"),
    "limpar": ("limp esfreg encer varr aspir desinfet escam escov", "clean wip scrub mop sweep polish brush scratch"),
    "lixar": ("lix pol", "sand fil polish"),
    "amaciar": ("amaci sov model massage alis massaj", "tenderiz knead massag press"),
    "servir": ("serv despej ench mistur bat_ decor recheh reche", "pour fill serv stir mix whisk"),
    "cozinhar": ("frit assa grelh cozinh ferv refog salte tost dour esquent sel", "fry grill roast bak cook boil saut sear toast"),
    "bater": ("bat martel soc chut", "hit knock tap pound bang kick"),
    "pintar": ("pint esmalt maqui aplic tatu", "paint apply spread tattoo"),
    "voz": ("lat mi mug relinch cant cacarej pi ronron zumb grunh guinch rosn uiv", "bark meow moo cluck crow oink squeal chirp buzz neigh whinny sing purr snort growl"),
    "mostrar": ("mostr olh escolh exib apresent sorr compr vend experiment esper convers atend us fic provand admir decid pos", "show choos display smil try wear look wait shop"),
    "soar": ("toc so apit lig deslig funcion trabalh est faz gir vibr acion quic balanc estal chi ronc sendo prepar tilint borbulh queim", ""),
}
# formas que são nome, não verbo ("a grelha", "corte de carne", "a lixa", "batata frita")
_NOMES = frozenset("""grelha corte cortes lixa frita massa pinta serve marca conta conte passe compra venda prova passo bata sola solta mora pique pia pio meia mia rolo rola rode roda rosa toca toco
canto conto apare parte partes corra passar_ carrega cola selo sela sele uso usa peso pesa pega bate_ corda monte fica late cai_ rala entre sobe desce anda para caso casa pose fila lata pole pule
polo solda pinte pique tosta torra ferve_ lava cante mexe vista""".split())
_FLEX_PT = r"(?:a|am|ar|ando|e|em|er|endo|ir|indo|i|iu|ou|eu|indo)"
_NAO_GERUNDIO = frozenset("quando mundo lindo vindo segundo fundo comando bando brando redondo sendo estando havendo tendo indo imundo oriundo".split())

# ---------------------------------------------------------------- composto conhecido: a palavra solta de dentro dele não vale
COMPOSTOS = {
    "pt": r"cachorros? quentes?|unhas?|manicure|pedicure|esmalt\w*|cuticula|(?:bola|bolinha)s? de (?!futebol|basquete|volei|tenis|boliche|gude)\w+|(?:(?<!de )|(?<=par de ))salto alto(?! (?:andando|caminhando|no piso|no chao|batendo))"
          r"|salto (?:de|em|com|do) \w+|(?:grelha|grade) (?:do|da|de) (?:carro|forno|ar|radiador|ventila\w*|fogao|esgoto)|(?<!acendendo a )(?<!acendendo uma )(?<!acendendo )(?<!acende a )velas?(?: \w+)?|cafe da manha"
          r"|carro de (?:som|mao|boi|brinquedo|pipoca)|(?:boi|vaca) (?:ralad[oa]|atolada|preta|bumba)|olho de (?:boi|gato|cabra)|pe de (?:moleque|galinha|porco|boi)|obras? de arte|obra prima"
          r"|chave de (?:ouro|cadeia)|corrida de (?:uber|aplicativo|taxi)|porta (?:retrato|copo|joia|lapis|moeda|guardanapo|treco|aviao)s?|folha de (?:pagamento|louro)|cavalo de pau|gelo seco|martelo no preco|passo a passo|descarga (?:eletrica|do caminhao|de caminhao)|trem de pouso|bateria de cozinha|estrada de (?:terra|chao|barro)|grilo falante|rabo de cavalo|pata de vaca"
          r"|bicho de pelucia|(?:urso|cachorro|gato) de (?:pelucia|brinquedo)|ovos? de pascoa|gata borralheira|teclado musical|trem bala|bomba de chocolate|sinos? de natal",
    "en": r"(?:hot|corn) ?dogs?|(?:finger|toe|gel|acrylic)? ?nails?(?! ?gun)(?! (?:in|into|on) (?:the )?(?:wood|board))(?! wood)(?: (?:polish|fil\w*|salon|art|care|clip\w*|tap\w*|paint\w*|buff\w*|dry\w*))?|manicure|pedicure"
          r"|(?:ice cream|dough|meat|cotton|cheese|snow|melon|rice) (?:balls?|scoops?)|ball of \w+|(?<!light a )(?<!lighting a )(?<!light the )(?<!lighting the )(?<!lighting )(?<!light )candles?(?: (?:flame|burn\w*|light))?|car grill\w*|oven (?:rack|grate)s?|grill grates?"
          r"|(?:tree|elephant) trunks?|high heels?(?! (?:step|walk|click|on|foot)\w*)|license plates?|running (?:shoe|machine|late)\w*|cow ?bells?|teddy bear|stuffed \w+|fire ?sale|bell ?peppers?(?! (?:crunch|snap|break|crack|cut|chop|slic)\w*)|christmas bells?|dry ice|step by step|on fire|landing gear|dirt roads?",
}
# bicho servido, vendido ou de mentira: a palavra depois (ou o lugar) entrega
_BICHO_MORTO = re.compile(r"\b(?:assad|frit|cozid|caipira|ensopad|congelad|resfriad|temperad|rechead|desfiad|recem abatid|abatid|inteir[oa]s? (?:na|no)|defumad|grelhad|pururuca|ao molho|no rolete|"
                          r"(?:no|na|em|ao) (?:prato|bandeja|bancada|balcao|acougue|vitrine|forno|brasa|churrasqueira|panela|molho|rolete|espeto|grelha|chapa|mesa|geladeira|freezer|gancho|cardapio))")
_BICHO_SOM = re.compile(r"^(?:(?:manha|tarde|noite|dia|amanhecer|entardecer|fim de tarde|mata|floresta|campo)\w* (?:com|chei[oa] de) )?(?:(?:som|barulho|latid|miad|mugid|cant|grit|relinch|ronc|bando|grupo|rebanho|filhote|ninhada|par|casal)\w* (?:de |do |da |dos |das )?)?(?:(?:um|uma|o|a|os|as|dois|duas|varios|varias|muitos|muitas|pequen[oa]s?) )*")
_BICHO_EN = re.compile(r"\b(?:in|on|at|near|outside|inside|from|far|close|distant|ambien\w*|sounds?|noise|single|multiple|loop|calls?|songs?|singing|flock|herd|morning|night|dawn|day|"
                       r"bark\w*|meow\w*|moo\w*|cluck\w*|crow\w*|oink\w*|squeal\w*|chirp\w*|buzz\w*|neigh\w*|whinny\w*|snort\w*|growl\w*|walk\w*|run\w*|trot\w*|gallop\w*|hoov?e?s?|footsteps?)\b")
_RE_PARADO = {
    "pt": re.compile(r"\b(?:na|no|nas|nos|em) (?:vitrine|prateleira|gondola|bandeja|expositor|estante|arara|cabide|estoque|embalagem|pacote|etiqueta|cardapio|foto|promocao|oferta)s?\b|\ba venda\b"),
    "en": re.compile(r"\bon (?:the |a )?(?:shelf|shelves|display|tray|sale)\b|\bdisplay\b|\bshowcase\b|\bfor sale\b"),
}
_ARTIGO = r"(?:(?:o|a|os|as|um|uma|uns|umas|seu|sua) )?"

# (chave, nome em português, padrão em português, padrão em inglês, famílias de verbo que o som aceita, gravações para o pontual,
#  gravações para o ambiente[, SEM])
# A ordem é a prioridade: o específico antes do genérico ("porta de carro" antes de "porta").
# "bicho" no lugar das famílias: só o animal vivo.
TABELA = (
    ("faca_afiar", "faca sendo afiada",
     r"afi(a|ar|ando|acao)|amol(a|ar|ando)|chaira|(faca|facao|cutelo) sendo (afiad|amolad)\w*",
     r"sharpen\w*|knife steel|honing",
     "bater", "2237@4.45+2.76 45", ""),
    ("moer_cafe", "moedor de café",
     r"(moe|moa|moi)\w* @(de )?(graos de )?cafe|cafe sendo moido|moedor de cafe",
     r"coffee grind\w*|grind\w* (the )?coffee( beans)?",
     "", "2174 568", ""),
    ("moedor_carne", "moedor de carne",
     r"(moe|moi)\w* (de )?@carne|carne sendo moida|moedor de carne",
     r"meat (grinder|mincer|grinding)|(minc|grind)ing (the )?meat|mincer",
     "", "", "", SEM),
    ("serra_acougue", "serra de açougue",
     r"serra (de |do )?(acougue\w*|fita|osso|carne)|serrando @(osso|carne|costela)\w*",
     r"(bone|meat|butcher|band) ?saw\w*",
     "cortar", "49@2.96+7 3067@1.3+7 3300@4.42+7", ""),
    ("carne_tabua", "carne caindo na tábua",
     r"(carne|bife|picanha|costela|alcatra|peca)s? .{0,14}(caindo|cai|batendo|bate|sendo (colocad|jogad|batid)\w*) ?(na|no|sobre a|em cima da)?|(coloc|jog|bat)ando @(carne|bife|peca|picanha|costela)s?( de carne)? .{0,10}(tabua|mesa|balcao|bancada)|tapa na carne",
     r"meat (slap|drop|thud|slam|throw|flop|hit)\w*|slap\w* (the )?meat|raw meat (on|drop|slap)\w*",
     "cair por bater", "47@0.34+1.51", ""),
    ("faca_tabua", "faca cortando na tábua",
     r"(pic|fati|cort|trinch|desoss|destrinch)(a|ar|ando) .{0,24}(carne|bife|picanha|costela|alcatra|file|porco|boi|frango|peixe|legum\w*|verdur\w*|cebola|alho|tomate|cenoura|pepino|repolho|alface|batata\w*|fruta\w*|melancia|abacaxi|pimentao|pimentoes|berinjela|abobrinha|abobora|beterraba|mandioca|chuchu|gengibre|manga|mamao|banana|laranja|limao|maca\w*|kiwi|morango|pera|coco\b|queijo|presunto|linguica|salsinha|cheiro verde|tempero\w*|lombo|pernil|cupim|maminha|fraldinha|paleta|coxa|bacon|salame|mortadela|frios)|(carne|bife|picanha|frango|peixe|lombo|pernil|cupim|legum\w*|verdur\w*|queijo|cebola|tomate)s? .{0,14}sendo (cort|pic|fati)\w*|(faca|facao|cutelo) .{0,12}(tabua|carne|acougueiro)|faca cortando|(golpes?|batidas?) de (cutelo|facao)|(part|quebr|cort|bat|separ)(indo|ando|endo) @(osso|costela|carne|junta|frango)s? (com|no) @(cutelo|facao)|cutelo( (partindo|quebrando|cortando|batendo|descendo|separando)( (na|no|em) \w+| @\w+)?)?",
     r"chop(s|ped|ping)?\b(?! ?stick)|slic(e|es|ing) (the )?(meat|beef|steak|chicken|vegetable\w*|onions?|cheese|ham|fruit|tomato\w*|carrots?)|(chop|slic|cutt)\w* (the )?(bell )?peppers?|(meat|beef|vegetable|onion|cheese|ham|carrot|pepper) (slic|cut|chop)\w*|knife (cut|chop|slic|board|on)\w*|(butcher|chef|kitchen) knife|cleaver|cutting board|cutting (the )?(meat|beef|vegetable\w*|onions?|cheese)|dic(e|ing) (the )?(vegetable|onion)\w*",
     "cortar", "81 2681@46.7+5.5", ""),
    ("moedor_sal", "moedor de sal ou pimenta",
     r"moedor de (sal|pimenta|tempero)|(moe|moi)\w* @(sal|pimenta|tempero)|pimenta moida na hora|(sal|pimenta) sendo moid\w*",
     r"(salt|pepper|spice) (mill|grinder|grind\w*)|grind\w* .{0,8}(salt|pepper)",
     "", "3025@0.14+3.97 6502@0.89+4.89", ""),
    ("sal", "sal ou tempero polvilhado",
     r"sal grosso(?! (na|no) (prateleira|gondola|pacote|saco))|(jog|polvilh|coloc|pass|espalh)ando @(sal|pimenta|tempero)\w*|(sal|pimenta|tempero)s? .{0,10}(caindo|sendo (jogad|polvilhad|colocad|espalhad)\w*)|salg(ar|ando)|temper(ar|ando)|sal (na|no|sobre) @(carne|bife|picanha|comida|frango|batata)",
     r"\bsalt (sprinkl|pour|shak|fall|drop|on|throw)\w*|(sprinkl|pour|shak|throw|add)\w* (the )?(salt|pepper|spices?|seasoning)|seasoning (meat|the|steak)\w*|(pepper|spices?|seasoning) sprinkl\w*|salt",
     "cair por servir", "6502@0.89+4.89 6501 3025@0.14+3.97", ""),
    ("acucar", "açúcar caindo no copo",
     r"acucar .{0,16}(caindo|copo|xicara|cafe|pote|tigela)|(coloc|jog|despej|polvilh)ando @acucar",
     r"sugar (pour|into|in|sprinkl|fall)\w*|(pour|sprinkl|add)\w* (the )?sugar",
     "cair por servir", "1313", ""),
    ("farinha", "farinha polvilhada",
     r"(jog|polvilh|peneir|espalh)ando @farinha|farinha .{0,10}(caindo|sendo \w+|na bancada|na mesa)|enfarinh\w*",
     r"(sift|sprinkl|dust)\w* (the )?flour|flour (sprinkl|sift|dust|on|pour)\w*",
     "", "", "", SEM),
    ("fritura", "óleo fritando",
     r"frit(ando|ar|adeira)|fritura|sendo frit\w*|refog(ando|ar)|(no|em) oleo quente|oleo (quente|fervendo|borbulhando)|(na|numa) frigideira|frigideira (quente|chiando)",
     r"\bfry(ing|er)?\b(?! ?(box|day))|deep fr(y|ied)\w*|hot oil|saut[e]\w*|(in|on) (a |the )?(skillet|frying pan)|skillet siz\w*",
     "cozinhar por servir", "504@1.15+8 900037@2+8 4756@0.32+8 3237@0.17+8", "3237 5763 900037"),
    ("churrasco", "carne chiando na grelha",
     r"(carne|picanha|costela|bife|file|contrafile|alcatra|linguica|espet\w*|frango|hamburguer|burger|maminha|fraldinha|coracao de frango|asa|queijo( coalho)?|peixe|pao|panqueca|salsicha|calabresa|bacon|ovo)s? .{0,22}(na|em|sobre a) (grelha|brasa|chapa|churrasqueira)|(assa|grelh|dour|sel|vir)ando .{0,22}(carne|picanha|costela|bife|linguica|espet\w*|frango|hamburguer|churrasc\w*|brasa|grelha|chapa)|(carne|picanha|costela|bife|linguica|frango|hamburguer|espet\w*|bacon|peixe|salsicha|camarao|queijo|pao|ovo)s? .{0,12}(assando|chiando|grelhando|dourando|selando|virando)|(oleo|gordura|manteiga|chapa|grelha) chiando|chiando na (chapa|grelha|frigideira|brasa)|chiado da (carne|chapa|grelha)|(amass|prens|esmag|achat)ando @(hamburguer|burger|smash|blend|carne moida)(( de \w+)? na chapa)?|(hamburguer|burger|blend) .{0,10}sendo (amass|prens|esmag|achat)\w*|smash( burger)? na (chapa|grelha)|churrasc(o|ada|ando)|churrasqueira|chapa quente|grelha (quente|com carne|chiando)",
     r"sizzl\w*|barbecue\w*|\bbbq\b|(meat|steak|beef|burger|sausage|chicken|ribs|skewer|pork)s? .{0,16}(grill|sear|roast|cook|bbq|charcoal|griddle)\w*|(grill|sear|roast|cook)ing (the )?(meat|steak|beef|burger|sausage|chicken|ribs|skewer|pork)s?|skewers? turn\w*|(smash|press)\w* (the |a |down )*(burger|patty|patties)|smash ?burgers?|(burger|patty) (smash|press)\w*",
     "cozinhar por mover", "5763@2.22+8 3237@0.17+8 900038@2+8 504@1.15+8", "3237 5763 900038"),
    ("sirene", "sirene",
     r"sirenes?|ambulancia|viatura|carro (de|dos) bombeiros?",
     r"\bsirens?\b|ambulance|fire ?(truck|engine)|police car",
     "mover", "2781@0.59+5.1 114@3.36+7.83 111", ""),
    ("extintor", "extintor de incêndio",
     r"extintor( de incendio)? (sendo \w+|disparando|em uso|apagando .*)|(us|acion|dispar|test)(ando|ar) @extintor|apagando .{0,14}extintor",
     r"fire ?extinguisher (blast|spray|discharg|use)\w*|(spray|us|discharg)\w* .{0,6}(fire )?extinguisher",
     "", "900030@0.5+2.1", ""),
    ("extintor_mudo", "extintor parado ou alarme de incêndio",
     r"extintor|alarme de incendio",
     r"fire ?(extinguisher|alarm)",
     "por", "", "", SEM),
    ("fogao", "fogão acendendo",
     r"(acend|lig)\w* @(fogao|boca( do fogao)?|fogo do fogao)|fogao (acendendo|ligando|sendo aceso)|chama do fogao",
     r"(gas )?stove (ignit|light|click|on|turn)\w*|(light|ignit)\w* .{0,8}stove",
     "", "900028@0+1.4", ""),
    ("fosforo", "fósforo ou isqueiro",
     r"fosforos?|isqueiro|acend\w* @(fogo|vela|carvao|churrasqueira|charuto|cigarro)",
     r"match(es)? ?(strike|light|lit|box|stick)\w*|strik\w* (a |the )?match(es)?|lighter|light\w* (a |the )?(candle|match|charcoal)",
     "", "1567@3.6+1.7 503@1.01+2.2", ""),
    ("fogos", "fogos de artifício",
     r"fogos( de artificio)?|foguet(e|es|orio)|rojao|rojoes|queima de fogos",
     r"firework\w*|firecracker\w*",
     "", "749 6001@1.9+3.72 751@0.38+3.72 7412@2.56+3.96", "7411 7429"),
    ("brasa", "fogo e brasa estalando",
     r"brasas?|carvao (aceso|em brasa|queimando|estalando)|fogueira|lareira|fogo (aceso|estalando|queimando|a lenha|na lenha|de lenha)(?! (na|no) (frigideira|panela|wok))|fogo alto na (churrasqueira|lareira|fogueira|lenha)|chamas (altas|subindo)|lenha (queimando|estalando|acesa|no fogo)|forno a lenha|fogao a lenha|(lenha|fogo|madeira) .{0,10}estal\w*",
     r"(camp|bon) ?fire|fire ?(place|pit|crackl\w*|burn\w*|wood)|embers?|charcoal (burn|glow|crackl)\w*|crackl\w* (fire|wood|embers|flames?)|wood ?(stove|fire|burning)|burning wood|\bfire\b(?! ?(truck|engine|alarm|extinguisher|fighter|work|drill|exit|hydrant))",
     "cozinhar", "3017@0.14+5.87 4472@0.01+7.92 2966@1.44+7.91 6469@0+6.87", "6469 4472 2765 7406"),
    ("agua_fervendo", "água fervendo",
     r"(agua|panela|caldo|sopa|feijao|molho|macarrao|cafe) .{0,14}(ferv|borbulh)\w*|fervendo|fervura|cozinhando @(macarrao|feijao|sopa|caldo)|(macarrao|feijao|sopa|molho|caldo)s? cozinhando",
     r"boil\w*|simmer\w*|bubbling (water|pot|sauce|soup)",
     "cozinhar", "419@7.13+8 4711@50.2+8", "419 4711"),
    ("chaleira", "chaleira",
     r"chaleira",
     r"(tea ?)?kettle|tea ?pot whistl\w*",
     "cozinhar", "2188@13.2+6", ""),
    ("liquidificador", "liquidificador ou espremedor",
     r"liquidificador|espremedor (de|eletrico)|processador de aliment\w*|batendo @(vitamina|suco|milk ?shake|acai)",
     r"blender( running| blending)?|juicer|food processor|juice machine|blending",
     "servir", "900006@0.2+8 900007@0+8 3236@20.76+7", ""),
    ("batedeira", "batedeira",
     r"(bat|mistur|sov)\w* .{0,20}na batedeira|batedeira",
     r"(?<!concrete )(?<!cement )(?:(stand|hand|dough|cake|kitchen|electric) )?mixers?( running)?",
     "bater servir", "900008@0.02+6", ""),
    ("microondas", "micro-ondas",
     r"micro ?ondas",
     r"microwave",
     "abrir cozinhar por", "2176@0+2.84 7115@2.13+2.59 424@4.35+2", ""),
    ("forno", "forno",
     r"(abr|fech)\w* @(porta do |tampa do )?forno(?! a lenha)|portas? do forno( \w+ndo)?|forno (abrindo|fechando)|(tir|coloc|pux|bot)(ando|ar) .{0,24}(do|no) forno(?! a lenha)|(pao|paes|pizza|bolo|torta|assadeira|forma|fornada)s?( \w+)? saindo do forno(?! a lenha)",
     r"oven door|(open|clos)\w* (the |an? )?oven|oven (open|clos)\w*|out of (the )?oven",
     "abrir", "900026@25.3+1.15 900027@2.3+1", ""),
    ("forno_mudo", "forno ligado",
     r"\bfornos?\b",
     r"\bovens?\b",
     "", "", "", SEM),
    ("ovo_bate", "ovos sendo batidos",
     r"(bat|mex|mistur)\w* @(ovos?|gemas?|claras?)|(ovos?|gemas?|claras?) sendo (batid|mexid|misturad)\w*",
     r"(whisk|beat|mix)\w* (the )?(eggs?|yolks?)|eggs? (whisk|beat|mix)\w*",
     "", "900022@1+6", ""),
    ("ovo", "ovo",
     r"(quebr|rach|part)\w* @ovos?|ovos? .{0,8}(quebr|rach)\w*",
     r"eggs? (crack|break)\w*|(crack|break)\w* (an |the )?eggs?",
     "", "900021@0+0.85 900021@4.55+0.6", ""),
    ("pao", "pão sendo partido",
     r"(part|rasg|abr|quebr)(indo|ando) @(pao|paes|baguete|casca)( frances)?|(pao|baguete)( frances)? .{0,12}(sendo (partid|rasgad|abert|quebrad)\w*|crocante quebrando|estalando)|casca do pao",
     r"(tear|break|rip|crack)\w* (the )?(bread|loaf|baguette|crust)|(bread|loaf|baguette|crust) (tear|break|rip|crack|crunch)\w*",
     "quebrar", "359@0.23+1.8", ""),
    ("legume", "legume fresco quebrando",
     r"(quebr|part|mord)(ando|indo|endo) @(cenoura|pimentao|aipo|pepino|alface|repolho|legum\w*|verdur\w*|folha)s?|(cenoura|pimentao|aipo|pepino|alface|legum\w*|verdur\w*)( \w+)? (quebrando|crocantes?|estalando|sendo (quebrad|partid)\w*)",
     r"(vegetable|carrot|celery|bell pepper|cucumber|lettuce|cabbage)s? (crunch|snap|break|crack|bit)\w*|(crunch|snap|break|bit)\w* (into )?(the |a )?(vegetable|carrot|celery|pepper|cucumber|lettuce)s?",
     "quebrar", "3521 225 222 3522 1796", ""),
    ("mordida", "mordida crocante",
     r"mord(e|er|endo|ida|idas)(?! .{0,6}(hamburguer|bolo|sanduiche|lanche|sonho|doce|sorvete|carne|banana|pizza|pao\b|croissant))|mastig\w*|comendo .{0,16}(crocante|torrada|biscoito|salgadinho|batata|pastel|coxinha|pizza|maca\w*|castanha)\w*",
     r"(?<!burger )(?<!sandwich )(?<!cake )(?<!pizza )(?<!bread )(?<!croissant )(?<!pastry )\bbit(e|es|ing)\b(?! (into )?(a |the )?(burger|sandwich|cake|pizza|bread|croissant|pastry))|chew\w*|munch\w*|(?<!sandwich )(?<!burger )crunch\w*|eating (chips|crisps|crunchy|nuts|cookies?|apple)",
     "quebrar", "225 2137@0+2.26 223", ""),
    ("fruta", "fruta suculenta",
     r"(esprem|amass|esmag|descasc|part|cort|abr)(endo|ando|indo) @(laranja|limao|limoes|tomate|fruta|macafruta|melancia|abacaxi|manga|mamao|uva)s?|(laranja|limao|tomate|fruta|melancia|macafruta)s? .{0,8}sendo (esprem|amass|esmag|part)\w*",
     r"(squeez|crush|squash|smash)\w* (the |an? )?(orange|lemon|lime|tomato|fruit|apple|grape)\w*|(orange|lemon|lime|tomato|fruit)(e?s)? (squeez|crush|squash|squish)\w*",
     "quebrar", "2620@0.24+1.8 165 2621@0.49+1.95", ""),
    ("graos", "grãos caindo no pote",
     r"(graos?|arroz|feijao|cereal|castanhas?|milho|amendoim|racao) .{0,14}(caindo|(sendo )?(despej|derram|coloc|jog)\w*)|(despej|derram|ench|coloc|jog|pes)(ando|endo) .{0,16}(graos?|arroz|feijao|cereal|castanhas?|milho|amendoim|racao)",
     r"(pour|drop|fill|fall|scoop)\w* .{0,12}(grains?|rice|beans?|cereal|nuts|corn|kibble)|(grains?|rice|beans?|cereal|nuts|corn|kibble) (pour|drop|fall|into|scoop)\w*",
     "cair servir por", "1312 5618 3019 1311", ""),
    ("abrir_garrafa", "garrafa sendo aberta",
     r"abr\w* .{0,6}(garrafas?|cerveja (de garrafa|long neck)|long neck)|garrafas? (de \w+ )?(sendo )?(abr\w*|abert\w*)|tampinha (de|da) (garrafa|cerveja)|tampinha (saindo|abrindo)|abridor (de garrafa)?",
     r"(open\w*|uncap\w*|pop\w*) .{0,16}bottles?|bottles? .{0,10}(open|cap|pop)\w*|bottle opener|crown cap",
     "abrir", "1957@1.4+0.95 6822@1.3+0.6 5474", ""),
    ("abrir_lata", "lata sendo aberta",
     r"abr\w* .{0,6}(lat(a|as|inha|inhas)(?! de (tinta|lixo|leite|spray|oleo))|cerveja|gelada|refri\w*|energetico)|(lat(a|as|inha|inhas)(?! de (tinta|lixo|leite|spray|oleo))|cerveja|refri\w*)( de \w+)? .{0,8}(abr\w*|sendo abert\w*)",
     r"(open\w*|pop\w*|crack\w*) .{0,16}(?<!paint )(?<!trash )(?<!spray )\bcans?\b|(?<!paint )(?<!trash )(?<!spray )\bcans?\b .{0,8}(open|pop|tab|crack)\w*|(beer|soda|cola|coke) (can )?(open|pop|crack|fizz)\w*|open\w* (a )?(beer|soda)",
     "abrir", "3234 2238@0.95+1 1119@0+0.8", ""),
    ("rolha", "rolha saindo da garrafa",
     r"rolhas?|(abr|estour)\w* .{0,6}(vinho|champanhe|espumante)|(vinho|champanhe|espumante) .{0,8}(abrindo|estourando|sendo abert\w*)",
     r"\bcork(s|ed|ing)?\b|(champagne|wine|prosecco) (open|pop)\w*|(open|pop)\w* (the )?(champagne|wine|prosecco)",
     "abrir mover bater", "2185 6670@0.07+0.67", ""),
    ("tampa_plastica", "garrafa de plástico sendo aberta",
     r"abr\w* .{0,6}(garrafa (de )?(plastico|pet|agua)|agua mineral)|garrafa (de )?(plastico|pet|agua) .{0,8}(abr\w*|sendo abert\w*)|tampa de rosca",
     r"(open|twist)\w* .{0,8}(plastic|water) bottle|(plastic|water) bottle (open|twist|cap)\w*|screw ?cap|bottle twist",
     "abrir", "2830 1959@0.66+3.72", ""),
    ("cafe_xicara", "café servido na xícara",
     r"(serv|despej|ench)\w* .{0,6}cafe|coloc\w* @(mais )?cafe( \w+)? (na|no) (xicara|caneca|copo|garrafa termica)|cafe (na|no|caindo na|caindo no) (xicara|caneca|copo|garrafa termica)|cafe sendo servido",
     r"coffee (pour\w*|into|in (a )?(mug|cup))|pour\w* (the |a |some )?(cup of )?coffee",
     "servir", "900034@0.04+3.4 423", ""),
    ("servir_bebida", "bebida servida no copo",
     r"(cerveja|vinho|suco|refri\w*|agua|bebida|cafe|leite|chopp|chabebida|caldo de cana|drink)s? .{0,8}(no|na|enchendo @|caindo no) ?(copo|taca|jarra|caneca|xicara)|serv(e|ir|indo) .{0,16}(bebida|cerveja|vinho|suco|agua|refri\w*|copo|cafe|drink|chopp|leite|chabebida)|(cerveja|vinho|suco|chopp|refri\w*|cafe|chabebida|leite|bebida|drink) .{0,8}(sendo servid|servid)\w*|ench(e|er|endo) @(copo|taca|jarra|caneca)|despej\w* .{0,14}(copo|taca|jarra|suco|vinho|cerveja|agua|leite|refri\w*)|chopp? sendo tirado|tirando @chope?",
     r"pour\w* .{0,18}(beer|wine|juice|water|drink|coffee|milk|soda|glass|cup|mug|tea|liquid)|(beer|wine|juice|water|drink|coffee|milk|soda|tea|liquid|bottle) pour\w*|fill\w* (a |the )?(glass|cup|mug)|glass fill\w*",
     "servir", "423 3022@0+6 5616 5476", ""),
    ("gelo", "gelo no copo",
     r"gelo (no|na|caindo no|batendo no) (copo|taca|balde|caneca)|cubos? de gelo|(coloc|jog|pedra)\w* .{0,6}gelo|gelo .{0,6}(caindo|tilintando|batendo)",
     r"ice ?cubes?|\bice (in|into|drop|clink|glass|bucket|rattl)\w*|(drop|add|clink)\w* ice",
     "cair por servir", "287 1117@0.31+2.48 2175@0.19+1.52", ""),
    ("canudo", "canudo",
     r"(beb|tom|sug|chup)\w* .{0,24}canudinho|(beb|tom|sug|chup)\w* .{0,24}canudo|canudo|canudinho",
     r"(drinking )?straw (suck|sip|slurp)\w*|(suck|sip|slurp|drink)\w* .{0,14}straw",
     "", "900024@0.05+2", ""),
    ("beber", "gole",
     r"\bgoles?\b|bebendo|bebe @(agua|cerveja|cafe|suco)|tomando .{0,6}(gole|cafe|cerveja|agua|suco|refri\w*|vitamina)",
     r"drinking|\bsip(s|ping)?\b|gulp\w*|slurp\w*",
     "", "900023", ""),
    ("lavar_louca", "louça sendo lavada",
     r"lav\w* .{0,6}(louca\w*|pratos?|copos?|panelas?|talheres)|(louca\w*|pratos?|copos?|panelas?) sendo lavad\w*|loucaprato na pia",
     r"wash\w* (the |up )?(dish|plate|glass|cup|pan|pot)\w*|dish ?wash\w*|rins\w* (the )?(dish|plate|glass)\w*",
     "lavar", "7113 7114 7112", ""),
    ("talheres", "talheres",
     r"talher(es)?|garfos?|colher(es)?",
     r"cutlery|silverware|forks?\b|spoons?\b|flatware",
     "por bater servir", "4037 4754 5336", ""),
    ("xicara", "xícara no pires",
     r"xicaras?|pires|(caneca|xicara) (na|sobre a|no) (mesa|balcao|pires)",
     r"(coffee|tea) ?cup(s)?( (on|down|put|place|set)\w*)?|\bmugs?\b|saucer|cup (on|down|put|place)\w*",
     "por bater", "4757 5579@3.32+1.2 5581@12.7+1.8", ""),
    ("cafe_coado", "café sendo coado",
     r"(pass|co)ando @cafe(?! (na|no) (maquina|caixa\w*|leitor))|cafe (sendo )?(coado|passando|passado)( na hora)?|coador( de cafe)?|(cafe|agua) .{0,10}(no|pelo) (coador|filtro)",
     r"(coffee )?(filter|pour ?over|drip) (coffee|brew)\w*|coffee (filter|pouring|drip)\w*|pour\w* (hot water|coffee) .{0,12}(filter|coffee)|coffee brew\w*",
     "servir mover", "3022@0+6 423", ""),
    ("cafe", "máquina de café expresso",
     r"(maquina|cafeteira) de cafe|cafeteira|cafe (expresso|saindo)|expresso|cappuccino|barista|vapor do leite|vaporizando @leite|(tir|prepar|faz)(ando|endo) @cafe(?! .{0,8}(coador|filtro|coado))",
     r"(coffee|espresso) (machine|maker|brew)\w*|espresso|barista|steam wand|(milk )?froth\w*|steam\w* milk|cappuccino|coffee brew\w*",
     "servir mover", "421@4.03+7 5477", ""),
    ("pratos", "pratos na mesa",
     r"pratos? (na|sobre a|em cima da) mesa|(coloc|empilh|arrum|recolh|tir)\w* @(pratos?|loucaprato)|pratos? .{0,8}(batendo|empilh\w*)|pilha de pratos|louca\w* (batendo|empilhada)",
     r"plates? (on|stack|clink|clatter|put|plac|set)\w*|dishes (clink|clatter|stack|rattl)\w*|(stack|put|plac)\w* (the )?(plates?|dishes)|crockery|china plates?",
     "por bater", "2841@0.15+3.89 7114 695@0.06+3.11", ""),
    ("brinde", "copos brindando",
     r"tacas? .{0,6}(batendo|se tocando|brindando|tilint\w*)|brind(e|es|ar|ando)\b(?! gratis)|tim ?tim|copos? .{0,4}(brindando|batendo|se tocando)",
     r"(glass(es)?|wine) .{0,8}(clink|cheers|toast|touch|tap)\w*|clink\w* (the )?glass(es)?|cheers|toast\w* (with )?glasses",
     "bater", "885@1+1.7 1116@0.29+1", ""),
    ("torrada", "manteiga na torrada",
     r"(pass|espalh)ando @(manteiga|geleia|requeijao)(?! (na|no|nas|nos|em) (?!@?(pao|paes|torrada|bisnaga|baguete|broa|fatia)))|(manteiga|geleia) (no|na) (pao|torrada)",
     r"butter\w* (the )?(toast|bread)|(toast|bread) .{0,6}butter\w*|spread\w* (the )?butter",
     "pintar", "3026@1.72+3.91", ""),
    ("panela", "panela e tampa",
     r"tampa (da|de|na) panela|(des)?tamp\w* @panela|(coloc|guard|empilh|bat|derrub)(ando|endo|ar|er) @((tampa (da|de|na) )?panelas?)|panelas? (batendo|caindo|empilh\w*)|panelaco",
     r"pot lid|(pots?|pans?) (clang|clank|clatter|lid|drop|bang|stack)\w*|(clang|clank|bang|stack|drop)\w* .{0,8}(pots?|pans?)",
     "", "900020@4.22+1 900020@13.28+0.8", ""),
    ("panela_muda", "panela no fogo",
     r"panelas?|cacarola|tacho",
     r"\bpots?\b|\bpans?\b|saucepan|cookware|pot lid",
     "", "", "", SEM),
    ("cozinha_amb", "cozinha",
     r"cozinhas?|cozinhando",
     r"kitchen|cooking",
     "cozinhar cortar por servir", "2681@47.44+6.17", "7074"),
    ("feira", "feira livre",
     r"feiras?( livre)?|mercad(o|ao) (municipal|de peixe|popular)|mercadao|barracas? (de|da) (feira|fruta|verdura)\w*",
     r"street market|farmers? market|open ?air market|flea market|bazaar|market crowd|(fish|busy|public) market",
     "", "", "900013 900012"),
    ("mercado_caixa", "caixa de supermercado",
     r"passando @compras|fila do caixaregistro|caixa(registro)? do (super)?mercado|(super ?)?mercado (cheio|movimentado|lotado)",
     r"check ?out (counter|lane|line)|busy (super ?market|grocery)\w*|(super ?market|grocery store) check ?out",
     "mostrar mover por", "", "900015 6732 5778"),
    ("mercado", "supermercado",
     r"super ?mercados?|mercad(o|inho|ao)|mercearia|hortifruti|sacolao|corredor (de |do )?mercado|gondolas?",
     r"super ?market\w*|grocer\w*|convenience store|store aisle",
     "mostrar mover por", "", "6732 5778"),
    ("acougue_amb", "açougue",
     r"acougue\w*|camara fria|balcao (de carnes?|refrigerado)",
     r"butcher\w*( shop| counter)?|deli counter|meat (counter|shop|market)|cold room",
     "mostrar por cortar", "", "5778 7418"),
    ("shopping", "shopping",
     r"shopping( center)?|galeria de lojas",
     r"shopping (center|mall|centre)|\bmall\b",
     "", "", "", SEM),
    ("loja", "loja",
     r"\blojas?\b|comercio|boutique|papelaria|\bfarmacia|drogaria|otica|perfumaria",
     r"\bshops?\b(?! ?(cart|bag|shutter|lift|front|vac))|\bstores?\b(?! ?(shutter|front|room))|retail|boutique|pharmacy|drugstore",
     "mostrar mover por", "", "6732 6731 3231"),
    ("restaurante", "restaurante ou café cheio",
     r"restaurantes?|lanchonete|\bbar\b|barzinho|boteco|pizzaria|hamburgueria|cafeteria|praca de alimentacao|churrascaria|refeitorio",
     r"restaurants?( (crowd|chatter|walla))?|diner|cafeteria|canteen|\bpub\b|food court|coffee ?shop|\bcafe\b( (crowd|chatter|walla))?|\bbar\b (ambien|crowd)\w*",
     "", "", "900011 900010"),
    ("sacola_papel", "sacola de papel",
     r"(sacola|saco|saquinho|pacote)s? de (papel|pao)|sacolas? kraft",
     r"paper bags?",
     "por abrir", "700 4347@0.06+2.04", ""),
    ("sacola_plastica", "sacola plástica",
     r"(sacola|saco|saquinho|sacolinha)s?( de plastico| plastic[oa]s?)?(?! de (pancada|boxe|dormir|cimento|cafe|racao|areia))",
     r"plastic bags?|(shopping|grocery) bags?|bags? .{0,8}plastic",
     "por abrir", "6977@0.03+2.99 3021@0+3.99 168@0.19+3.21", ""),
    ("presente", "presente sendo aberto",
     r"(abr|embrulh|desembrulh|empacot|rasg)\w* .{0,8}presentes?|presentes? sendo \w+|papel de presente|embrulhando (para|pra) presente",
     r"(un)?wrap\w* .{0,8}(gift|present)s?|(open\w*) .{0,8}(gift|present)s?|gift wrap\w*|wrapping paper",
     "abrir por", "7200@0.27+4.91", ""),
    ("embalagem", "embalagem sendo aberta",
     r"(abr|rasg|fech|manuse|sel)\w* @(embala\w*|pacotes?|salgadinho|biscoito)|(embala\w*|pacotes?) .{0,14}(sendo (abert|fechad|rasgad)\w*|abrindo)|embaland\w*(?!.* a vacuo)|empacotando",
     r"packag\w* (open|tear|rustl|crinkl)\w*|(open|tear)\w* (the |a )?(packag\w*|wrapper|bag of chips)|wrappers?|cellophane|crisp packet|chips? bag|unwrap\w*",
     "abrir quebrar por", "2138@0+3.8 1311 4347@0.06+3.57", ""),
    ("rasgar_papelao", "papelão rasgando",
     r"rasg\w* .{0,8}(papelao|caixa)",
     r"(rip|tear)\w* .{0,8}cardboard|cardboard (rip|tear)\w*",
     "", "360@0.03+1.8 1514 3202@0.21+2.99", ""),
    ("fita_adesiva", "fita adesiva",
     r"(fita (adesiva|crepe|isolante|gomada)|durex)|passando @fita|lacrando @(caixa|encomenda)",
     r"(packing|packaging|duct|masking|adhesive|shipping|sticky|scotch|sello) ?tape|tape (gun|pull|rip|dispens)\w*",
     "por puxar", "4653@0.45+2.76 4075@1.36+2.53 2587@0.8+2.25", ""),
    ("caixa_papelao", "caixa de papelão",
     r"(caixas? de )?papelao|caixas? de (entrega|encomenda|mercadoria|mudanca)|encomendas?|(abr|fech|empilh|mont|carreg|descarreg)\w* @(caixas?|encomendas?|mercadorias?)(?! (de (som|remedio|leite|bombom|joia|oculos|ovos|ferramentas?)|registradora|eletronico))|unboxing|caixas? sendo (abert|fechad|empilhad|montad)\w*",
     r"cardboard|(delivery|shipping|moving) box(es)?|parcels?|box (open|handl|drop|slid|clos)\w*|open\w* (a |the )?box|unbox\w*",
     "abrir por cair puxar", "2822@0.11+3.39 2235@0.79+3.07 3201 2968", ""),
    ("impressora_nota", "nota fiscal impressa",
     r"(imprim\w*|saindo|cort\w*|emit\w*) .{0,8}(nota|cupom|comanda|recibo|etiqueta)s?( fiscal)?|(nota|cupom)( fiscal)? .{0,10}(saindo|imprimindo|sendo \w+)|cupom fiscal|impressora (de cupom|fiscal|termica)",
     r"receipt( print\w*)?|thermal printer|print\w* (the )?(receipt|bill)",
     "cortar", "900002@0+1.9 900003@0+1.25 2088@0.11+3.98 2087@3.38+3.9", ""),
    ("bip_mensagem", "bip de mensagem no celular",
     r"bips? (de|da|do|no) (mensagem|notificac\w*|celular|telefone|whats\w*|zap\w*|aplicativo)( (no|do|de) (celular|telefone|whats\w*|zap\w*))?|(celular|telefone) bipando",
     r"(message|notification|phone|text) beep\w*",
     "", "5670", ""),
    ("bip_outro", "bip de outro aparelho",
     r"bips? (de|da|do|das|dos|na|no) (?!leitor|codigo|caixa|produto|mercadoria|compra|etiqueta|scanner|supermercado|mercado|mercearia|preco|pdv|checkout|item|itens|terminal d[oe] caixa|loja|farmacia|padaria|acougue)\w+|(balanca|maquininha|maquina|micro ?ondas|relogio|alarme|elevador|forno|caminhao|monitor|aparelho)s?( \w+| de \w+)? bipando",
     r"(?:scale|microwave|oven|elevator|alarm|timer|card (?:machine|reader|terminal)|payment|terminal|monitor|truck) beep\w*",
     "", "", "", SEM),
    ("bip_leitor", "bip do leitor de código de barras",
     r"\bbips?\b|bipando|leitor( de codigo( de barras)?)?(?! de (cartao|livro|noticias|qr))|codigo de barras|passando @compras( no caixaregistro)?|compras passando no caixaregistro|passando @(produto|mercadoria)s? n[oa] (caixaregistro|leitor)|(produto|mercadoria)s? passando (no|pelo) (caixaregistro|leitor)",
     r"(bar ?code|price|laser|checkout) scan\w*|scanner|scan(ning)? (item|product|beep|groceries)\w*|bar ?code|register beep",
     "", "900001@3.02+0.4 900001@9.96+1.15", ""),
    ("caixa_registradora", "caixa registradora",
     r"(caixa )?registradora|caixaregistro (abrindo|fechando|sendo \w+)|gaveta do caixaregistro|(abr|fech)\w* @(gaveta do )?caixaregistro",
     r"cash (register|drawer|box)|cha ?ching|ka ?ching|cash ?till",
     "abrir", "4035@1.41+4.41 2089@3.32+4.49", ""),
    ("dinheiro", "notas de dinheiro",
     r"cont\w* .{0,6}(dinheiro|cedulas?|notas)|(dinheiro|cedulas|notas) .{0,8}(sendo contad\w*|na mao)|cedulas|notas de (dinheiro|cem|cinquenta|dez|vinte)|macos? de dinheiro",
     r"count\w* (the )?(money|cash|bills|bank ?notes?)|(money|cash|bills) count\w*|bank ?notes?|(dollar|cash) bills?|paper money",
     "por", "5569@0.2+2.9", ""),
    ("moedas", "moedas",
     r"moedas?|cofrinho",
     r"\bcoins?\b|loose change|piggy bank",
     "por cair", "2390@0.29+1.8 1680 2389@0.32+1.99 2392@1.51+1.96 4716", ""),
    ("cartao", "maquininha de cartão",
     r"maquininha( de cartao)?(?! (no|na|de|da|do) (degrade|cabelo|barba|pezinho|nuca|corte|cortar))|maquina de cartao|(pass|aproxim|inser)\w* @cartao|pagamento (no|com|por) (cartao|aproximacao|pix)|pagando (no|com|por) (cartao|pix)",
     r"card (machine|reader|payment|terminal|swipe)|(swip|tap|insert)\w* (a |the )?(credit )?card|pos terminal|contactless",
     "", "", "", SEM),
    ("carrinho", "carrinho de compras",
     r"carrinhos?( (de|do) (compras?|supermercado|mercado))?(?! (de|do|da|para) (?!compra|supermercado|mercado))",
     r"(shopping|grocery|supermarket) (cart|trolley)s?|trolleys?",
     "mover puxar", "5777@35.6+7 5777@134.6+7", ""),
    ("porta_malas", "porta-malas",
     r"porta ?malas|mala do carro|tampa traseira",
     r"(car |suv )?(trunk|tailgate|boot) (open|clos|lid|slam|hatch)\w*|(open|clos|slam)\w* .{0,8}(trunk|tailgate)|hatchback|car trunk",
     "abrir por", "5410@0.02+4 6135@0.41+1.8 5352@0.14+1.51 5401@0.39+1.2", ""),
    ("porta_carro", "porta de carro",
     r"portas? (do|de) carro",
     r"car doors?|vehicle door",
     "abrir bater", "7451@1.75+1.1 22@1.3+0.9 5413@0.05+0.95 1200@0.09+1.1", ""),
    ("geladeira_fecha", "geladeira fechando",
     r"fech\w* .{0,14}(geladeira|freezer)|(geladeira|freezer) (fechando|sendo fechad\w*)",
     r"(clos|shut|slam)\w* .{0,12}(fridge|refrigerator|freezer)|(fridge|refrigerator|freezer) (door )?(clos|shut|slam)\w*",
     "", "425@3.2+1.6 3211", ""),
    ("geladeira_porta", "porta de geladeira",
     r"(portas?|abr\w*|fech\w*) .{0,8}(geladeira|freezer)|(geladeira|freezer) .{0,8}(abrindo|fechando|sendo abert\w*)",
     r"(fridge|refrigerator|freezer) .{0,8}(door|open|clos)\w*|(open|clos)\w* .{0,8}(fridge|refrigerator|freezer)",
     "abrir", "3211 425@3.2+1.6", ""),
    ("geladeira", "motor de geladeira",
     r"geladeiras?|freezer|refrigerador",
     r"fridge|refrigerat\w*|freezer|cooler hum",
     "", "", "7418 7417 6751 684"),
    ("portao", "portão ou porta de aço",
     r"port(ao|oes)|portas? de (aco|enrolar)|porta da loja (subindo|descendo)|(abr|fech|sub|baix)\w* @(porta da )?loja",
     r"(metal|garage|iron|steel|big) gates?|(roller|rolling|store|shop|metal) shutters?|garage door",
     "abrir puxar mover", "6063@1.7+3.5 4242 6062@0.5+3", ""),
    ("elevador", "elevador",
     r"elevador(?! (automotivo|hidraulico|de carro))",
     r"elevator",
     "abrir mover", "6044@0.69+4.5 2480@0.11+4.78", ""),
    ("porta_automatica", "porta automática",
     r"portas? (automatica|de correr|deslizante)",
     r"(automatic|sliding|slide) (glass )?doors?|doors? slid\w*",
     "abrir mover", "3016 2076@0.78+2.4", ""),
    ("porta_vidro", "porta de vidro",
     r"portas? (de |da )(vidro|loja|padaria|farmacia|salao|recepcao)",
     r"glass door|(shop|store|patio) door",
     "abrir", "3016 563@3.29+1.79", ""),
    ("bater_porta", "batida na porta",
     r"bat(e|endo|er|ida|idas) (na|a) porta(?! do carro)|toc ?toc",
     r"(door )?knock(s|ing)?( on)?( the)? ?(door)?",
     "", "6043@2.07+2.14 2162", ""),
    ("campainha", "campainha",
     r"sino da porta|campainha",
     r"door ?bell|(entry|door) chime|bell (on|over|above) (the |a )?door",
     "", "6042@6.75+2.3 6042@16.6+3", ""),
    ("sino_balcao", "sineta de balcão",
     r"sinet\w*|sininho|sino (de|do) balcao",
     r"(counter|service|reception|desk|hotel|waiter) bell",
     "bater", "6829@0+2.86", ""),
    ("sino_igreja", "sino de igreja",
     r"sinos?( da igreja)?(?! de natal| natalino)",
     r"(church|temple|cathedral|tower) bells?\b|\bbells (ring|toll)\w*|\bbell ring\w*",
     "bater", "7409@23.95+8", "6079 7410"),
    ("gaveta", "gaveta",
     r"gavet(a|as|eiro)",
     r"drawers?",
     "abrir puxar por", "2236@3.79+2.99 4091@0.98+1.8 5336", ""),
    ("armario", "porta de armário",
     r"armarios?|guarda ?roupa",
     r"cupboard|cabinet|closet|wardrobe",
     "abrir", "5338@0.02+3.49 2829@0.57+3.03 3023 78@2.4+3.05", ""),
    ("porta_fecha", "porta fechando",
     r"(fech|bat)(ando|endo|er|ar) @portas?(?! ?(malas|retrato|do carro|de aco|da loja))|portas? (fechando|batendo|sendo fechad\w*)",
     r"doors? (clos|shut|slam)\w*|(clos|shut|slam)\w* (the |a )?doors?",
     "", "676 1958@0+2.4 677", ""),
    ("janela", "janela de casa abrindo",
     r"janelas? (abrindo|fechando)(?! do (carro|onibus))|(abr|fech)\w* @janelas?(?! (do|de) (carro|onibus|navegador))",
     r"(?<!car )(?<!passenger )windows? (open|clos)\w*|(open|clos)\w* (the |a )?windows?",
     "abrir", "", "", SEM),
    ("porta", "porta",
     r"portas?(?! ?(retrato|copo|joia|objeto|lapis|mala|moeda|cd|bandeira|guardanapo|treco|a porta))s?\b|macaneta",
     r"doors?\b(?! ?(lock|bell|mat|step))|door ?(handle|knob)",
     "abrir bater", "677 676 7027@4.57+2.76 76@2.15+1.83 1958@0+2.4", ""),
    ("interruptor", "interruptor de luz",
     r"interruptor|(acend|apag|lig|deslig)\w* @(luz(es)?|lampadas?)|(luz|luzes|lampadas?) (acendendo|apagando|sendo \w+)",
     r"light ?switch|switch (on|off|click)",
     "", "6535@2.2+0.5 900041@1.34+0.35", ""),
    ("chave_impacto", "chave pneumática na roda",
     r"chave (na|de) roda|chave pneumatica|(troc|tir|apert|coloc)\w* .{0,6}(pneus?|rodas?)",
     r"(impact|pneumatic|air) wrench|(lug|wheel) nuts?|tires? change|chang\w* (the |a )?tires?",
     "", "2944@0.1+3.2", ""),
    ("chaves", "chaves",
     r"molho de chaves|chaveiros?|fechadura|chaves (balancando|na mao|batendo|do carro)|(gir|vir)\w* @chave|(tranc|destranc)(a|ar|ando)( @porta)?|chave (na|girando na) (porta|fechadura)",
     r"\bkeys? (jingl|rattl|turn|in|ring)\w*|\bkeys\b|keychain|door ?lock\w*|\block(ing)? (the |a )?door|unlock\w*|(jingl|turn)\w* (the )?keys?",
     "por abrir", "5158@0.51+2.94 4349@1.3+2.06 1314@0.17+1.8", ""),
    ("passos_folhas", "passos em folhas secas",
     r"(pis\w*|passos?|andando|caminhando) .{0,12}folhas?",
     r"(foot ?steps?|walk\w*|steps?) .{0,10}(leaves|leaf)|leaves .{0,10}(foot ?steps?|walk\w*)",
     "mover", "2938@0.68+6.1 2937@6.5+5 2939@1.27+6.56", "2938 2937"),
    ("passos_terra", "passos na terra",
     r"(pis\w*|passos?|andando|caminhando) .{0,12}(terra|cascalho|brita|barro|mato|grama|areia)",
     r"(foot ?steps?|walk\w*|steps?) .{0,12}(dirt|gravel|grass|mud|ground|soil)|(dirt|gravel|grass) .{0,10}(foot ?steps?|walk\w*)",
     "mover", "3758@12+5", ""),
    ("chinelo", "chinelo andando",
     r"(passos? de|andando de|arrastando @) ?chinelos?|chinelos? (andando|arrastando|no chao|batendo)",
     r"(flip ?flops?|sandals?|slippers?) (walk|step|foot|slap)\w*|(walk|foot)\w* .{0,8}(flip ?flops?|sandals?|slippers?)",
     "mover", "7485@0.34+6.46 7486@0.48+5.43", ""),
    ("passos", "passos",
     r"passos|pisad(a|as)|(pessoa|cliente|homem|mulher|gente|pessoal|povo|funcionari[oa]|pes|pe|sapatos?|salto alto|botas?)s? (andando|caminhando|subindo|descendo)|andando (a pe|de salto|pela|pelo|na|no)|caminhada|subindo @escadas?|descendo @escadas?",
     r"foot ?steps?|(heels?|shoes?|boots?) (walk|step|click)\w*|\bwalking( (on|in|down|up|through|by)\b)?|walks?\b|heel steps",
     "mover", "2974@0.11+4.29 851@8+4 2973@1.69+4.28", ""),
    ("corrida", "pessoa correndo",
     r"(pessoa|homem|mulher|cliente|crianca|atleta|gente|alun[oa])s? correndo|correndo (na|no|pela|pelo) (rua|parque|praia|pista|calcada|quadra)|corrida (de rua|na rua|no parque)|passos (rapidos|correndo)",
     r"(person|man|woman|people|feet|athlete) running|running (feet|steps|footsteps|on|in|down|outside)|jogging|runner",
     "mover", "2099@0+5.95 2972@8+4", ""),
    ("betoneira", "betoneira",
     r"betoneira",
     r"(concrete|cement) mixer",
     "", "", "", SEM),
    ("escavadeira", "máquina de obra",
     r"(retro)?escavadeira|trator de obra|patrola",
     r"excavator|bulldozer|backhoe|heavy machinery",
     "mover", "6120@2.22+8", "6120"),
    ("britadeira", "britadeira",
     r"britadeira|martelete",
     r"jack ?hammer|pneumatic drill",
     "quebrar", "1896@2.26+8 543@0.66+8", "1896 543"),
    ("furadeira", "furadeira",
     r"furadeira|furando @(parede|madeira|chapa|azulejo|concreto|teto|metal)",
     r"\b(electric |power |hammer )?drill(s|ing)?\b",
     "", "5568@0.63+6 6749@0.92+6 544", ""),
    ("catraca", "chave catraca",
     r"(apert|solt|gir)\w* .{0,14}(com )?@catraca|(chave )?catraca(?! (do|de|da) (onibus|metro\w*|estadio|academia|acesso|entrada))( (apertando|soltando|girando)( @\w+)?)?|chave (de roda|inglesa|de boca|soquete)|soquete",
     r"ratchet|(socket )?wrench|spanner",
     "", "5746@0.61+3.02", ""),
    ("parafusadeira", "parafusadeira",
     r"parafusadeira|(apert|parafus|solt)(ando|ar) @(parafusos?|movel|porta)|parafusando|chave de fenda( \w+)?|\bparafusos? (sendo )?apert\w*",
     r"(electric |power |cordless )?screw ?driver|impact driver|screwing",
     "", "6748 2383@2.54+5", ""),
    ("martelo", "martelo no prego",
     r"martel(o|ada|adas|ando|ar)|marreta|pregando|batendo @pregos?",
     r"hammer(s|ing)?\b(?! drill)|(pound|driv)\w* (a |the )?nails?|nails? (into|in) (the )?wood",
     "bater", "5635 5567 4759@0.71+3.53 542@0.83+2.51", ""),
    ("serra", "serra elétrica",
     r"serra (eletrica|circular|de bancada|tico tico|cortando \w+|marmore)|serr(ando|ote)|marcenaria|(cort|aparelh)ando @(madeira|tabua|mdf|compensado)|madeira sendo cortada",
     r"(circular|wood|table|hand|miter|jig ?|electric|power) ?saw\w*|\bsaw(ing)?\b|carpent\w*|woodwork\w*|cut\w* (the )?wood",
     "cortar", "3067@1.3+7 540@13.15+7 3300@4.42+7 5622@3.55+7", ""),
    ("lixa", "lixa na madeira",
     r"lix(ando|ar) @(madeira|parede|movel|moveis|porta|tabua|mesa|massa)|lixa (na madeira|de parede|na parede)|lixadeira|(madeira|parede|movel) sendo lixad\w*",
     r"sand ?paper|sanding|sander",
     "lixar", "3070@2.47+6", ""),
    ("esmerilhadeira", "esmerilhadeira no metal",
     r"esmeril\w*|lixadeira (angular|no metal|no ferro)|(cort|desbast)ando @(ferro|metal|chapa|aco|vergalhao|cano)s?",
     r"(angle|metal|disc) grinder|grind\w* (the )?(metal|steel|iron|weld)|(metal|steel) grind\w*",
     "cortar lixar", "6778@3.05+6 5320", ""),
    ("solda", "solda",
     r"\bsold(a|ando|ador|agem)\b",
     r"weld\w*",
     "", "3052@5.08+6 6778@3.05+6", ""),
    ("compressor", "compressor de ar",
     r"compressor|calibr(ando|ar|agem|ador)|ar comprimido|enchendo @pneus?",
     r"(air )?compressor|compressed air|tires? (inflat|pump|air)\w*|(inflat|pump)\w* (a |the )?tires?",
     "servir", "1582", ""),
    ("trena", "trena",
     r"\btrena\b|fita metrica|medindo (com )?@(trena|fita|metro)",
     r"tape measure\w*|measuring tape",
     "por puxar", "5636@1.74+3.76", ""),
    ("tijolo", "tijolo",
     r"(assent|coloc|empilh|levant)\w* .{0,8}tijolos?|tijolos? .{0,10}(sendo \w+|empilhando|caindo)|tijolos?",
     r"\bbricks?\b( (lay|stack|drop)\w*)?|(lay|stack)\w* bricks?|masonry",
     "por cair bater", "5566", ""),
    ("pa", "pá na terra",
     r"(paferramenta|\bpa\b) (de|na|com) (terra|areia|pedreiro|obra|cimento|brita|cascalho)|cavando|cavar|enxada|paferramenta",
     r"shovel\w*|digging|spade",
     "servir por", "5637@0.66+4.38 6503@0.79+3.73", ""),
    ("ferramentas", "caixa de ferramentas",
     r"ferramentas?|caixa de ferramentas",
     r"tool ?box|\btools?\b|mechanic (work|tool)\w*",
     "por cair", "6973@0.02+2.54 3447@2.06+3.69", ""),
    ("obra", "obra",
     r"\bobras?\b(?! de arte|s de arte| prima)|canteiro de obras?|construcao|reforma|pedreiros?",
     r"construction( site)?|building site",
     "mover por servir", "7336@27.46+7.8 3622@33+7.54", "7336 3622 1175 6724"),
    ("carga", "galpão de carga",
     r"galpao|estoque|deposito|carga e descarga|paletes?|pallets?|empilhadeira",
     r"warehouse|loading dock|forklift|pallets?",
     "", "", "", SEM),
    ("buzina", "buzina de carro",
     r"buzin(a|as|ada|ando)",
     r"\b(car |truck )?horns?\b|honk\w*",
     "", "7455", ""),
    ("moto_ronco", "moto acelerando",
     r"(ronco|roncando|barulho|motor|aceler\w*) .{0,8}(da |de |do )?@(moto|motocicleta|escapamento)|motos? (acelerando|roncando)|(moto|motocicleta) .{0,6}(cortando giro|dando grau)|escapamento da moto",
     r"(motorcycle|motorbike|moto|scooter|bike) (rev|engine|throttl|idl|exhaust)\w*",
     "mover", "4427@0.4+5.5 755@4+6.5", ""),
    ("carro_ronco", "motor de carro acelerando",
     r"(ronco|roncando|aceler\w*) .{0,8}(da |de |do )?@(carro|motor)( do carro)?|carros? (acelerando|roncando)|motor (do carro )?(acelerando|roncando)",
     r"(sports? )?(car|engine|motor)( engine)? rev\w*|revving",
     "mover", "5750@28+6.5 294", ""),
    ("moto_partida", "moto dando partida",
     r"(moto|motocicleta|scooter) .{0,10}(ligando|partida|dando partida)|(ligando|partida (da|na)) @(moto|motocicleta|scooter)",
     r"(motorcycle|motorbike|scooter|moped) .{0,10}(start|kick|ignition)\w*|start\w* (a |the )?(motorcycle|motorbike|scooter)",
     "", "756@0.15+5.28 3880@0.14+7.84 5738@3.16+7.43", ""),
    ("moto", "moto passando",
     r"motos?\b(?! ?serra)|motoboys?|motoqueir\w*|motocicletas?|motociclista|entregador (de moto|chegando|saindo)",
     r"motor ?cycles?|motor ?bikes?|scooter|moped|vespa scooter",
     "mover", "754@5.22+7.66 5334@7.5+7.99 755@0.16+6.73", ""),
    ("bicicleta", "bicicleta",
     r"(corrente|pedal|roda) da bicicleta|pedalando|andando de @(bicicleta|bike)|bicicletas?(?! (ergometrica|de spinning))|\bbike\b(?! ergometrica)",
     r"bicycle|(?<!exercise )(?<!stationary )\bbike\b|cycling",
     "mover", "2806@4.59+7 3965@18.32+7 2805@15.35+7", "2805"),
    ("carro_partida", "carro dando partida",
     r"motor( do carro)? (ligando|dando partida)|ligando @(motor|carro)|(carro|veiculo|caminhonete) .{0,10}(ligando|dando partida)|partida (no|do) (carro|motor)|dando partida",
     r"(car|vehicle|auto) (engine )?(start|ignition)\w*|engine start\w*|start\w* (a |the )?(car|engine)",
     "", "5493@0.24+6.05 5750@10.23+6.92 4081@1.45+5.67", ""),
    ("estacionamento", "estacionamento",
     r"estacionamento|garagem",
     r"parking (lot|garage)|car park",
     "mover", "", "2907"),
    ("skate", "skate",
     r"skat(e|es|ista)",
     r"skateboard\w*|skate\w*",
     "mover", "5150@1+6 5149@4+4", ""),
    ("lavajato", "lava-jato",
     r"lava ?(jato|rapido|car)\b",
     r"automatic car ?wash|car ?wash (machine|tunnel|brush)\w*",
     "lavar mover", "", "900032"),
    ("carro_passando", "carro passando",
     r"carros? .{0,6}(pass|and|cheg|sain|acelerando|na (rua|estrada|avenida|pista))\w*|(dirig|pilot)\w* .{0,8}(carro|caminhonete)?|carros?|veiculos?",
     r"\bcars?\b .{0,10}(pass|by|driv|on)\w*|(car )?(pass|drive) ?by|driving( (a |the )?car)?|\bcars?\b(?! ?(wash|grill|seat|radio|batter|part|polish|wax|dealer|show|window|horn|paint|repair|mechanic|lift|hood|tire|engine|jack|key|chain|interior|mat)\w*)|vehicles?",
     "mover", "5270 5269@11.72+6.83 2835@6.53+7.99 3520@0.8+7.84", ""),
    ("caminhao", "caminhão",
     r"caminhao|caminhoes|carreta",
     r"\btrucks?\b|lorry",
     "mover", "1855@7.21+7.03", ""),
    ("onibus", "ônibus",
     r"onibus",
     r"\bbus\b|coach interior",
     "mover", "5779@45.05+8", "5779 4639"),
    ("trem", "trem",
     r"\btrem\b|\btrens\b|metrotrem",
     r"\btrains?\b|subway|railway",
     "mover", "5781@12.86+7.04 119@18.48+6.29", "3321 119"),
    ("aviao", "avião",
     r"aviao|avioes|aeronave",
     r"airplane|aircraft|\bjet\b|\bplane\b",
     "mover", "6166@22.71+7.29", "1130 5982 4273"),
    ("rua", "rua com trânsito",
     r"\bruas?\b|transito|trafego|avenida|estrada|cidade|calcada|centro da cidade",
     r"traffic|streets?\b(?! ?(food|market|wear|light))|avenue|\broads?\b|highway|city|urban|downtown|sidewalk",
     "mover", "7462@7.29+7.9 704@19.11+6.51", "6725 5"),
    ("trovao", "trovão",
     r"trov(ao|oes|oada)|tempestade|relampagos?",
     r"thunder\w*|storm|lightning",
     "", "2923@0.06+6.49 5415@0.46+7.25", "3595 3906"),
    ("pingos", "água pingando",
     r"ping(o|os|ando)( d agua| de agua)?|gotej\w*|gotas? (d agua|de agua|caindo|pingando)|torneira pingando",
     r"\bdrip(s|ping)?\b|water drops?|water droplets?",
     "cair", "6679 2895@0.86+4.87", ""),
    ("chuva_janela", "chuva na janela",
     r"chuva .{0,10}(janela|vidro|vitrine|para brisa)",
     r"rain .{0,12}(window|glass|windshield)|(window|glass) rain",
     "cair bater", "6537@12.5+8 7420@2.61+8", "6537 7420"),
    ("chuva", "chuva",
     r"chuvas?|chovendo|chuvisco",
     r"\brain(s|ing|fall|storm|y)?\b|drizzle",
     "cair", "1516@3.94+8 515@0.93+8 871@1.03+8", "515 516 3212 3904"),
    ("mangueira", "mangueira de água",
     r"(lav|molh|reg|jog|limp|enxag)\w* .{0,24}mangueira|mangueira (aberta|ligada|jorrando|molhando|esguich\w*)|(agua|jato) d[ae] mangueira|mangueira de (jardim|agua)",
     r"(garden|water) hose|hos(e|ing) (down|spray|water)\w*|spray\w* .{0,8}hose|car wash hose|wash\w* .{0,14}(with )?hose",
     "lavar limpar", "900031@0+8", "900031"),
    ("torneira", "torneira",
     r"torneira|pia (com agua|aberta|enchendo)|agua (da|na) (pia|torneira)|lav(a|ar|ando) .{0,6}(verdura|legume|fruta|alface|tomate|folha|salada|hortalica|arroz)s?|enchendo @balde",
     r"faucet|\btap\b (water|run|open)\w*|water tap|(kitchen )?sink (water|run)\w*|running water|water running|wash\w* (the )?(vegetable|fruit|lettuce|salad|tomato|rice)\w*|\btap\b$",
     "abrir lavar", "422@7.76+7 2682@6.42+7 74@23+7", ""),
    ("lavar_maos", "mãos sendo lavadas",
     r"maos sendo lavad\w*|lav\w* (@)?maos?",
     r"wash\w* (the |your )?hands?|hand ?wash\w*",
     "lavar", "2683@0+4.8", ""),
    ("chuveiro", "chuveiro",
     r"chuveiro|ducha|tomando banho|banho (de chuveiro|quente|gelado)|box do banheiro",
     r"\bshower(s|ing)?\b",
     "lavar abrir", "3529@9.62+8 873@2.6+8 905@10.66+8", "905 3529"),
    ("descarga", "descarga",
     r"descarga|vaso sanitario",
     r"toilet( flush\w*)?|flush\w*",
     "", "3530@0.26+7 2143@0.12+7", ""),
    ("piscina", "piscina",
     r"piscinas?",
     r"swimming( pool)?|\bpool\b",
     "mover", "", "1936"),
    ("fonte", "fonte de água",
     r"(fonte|chafariz) (de agua|da praca|jorrando)|chafariz",
     r"fountain(?! pen)",
     "", "1326@16.23+8", "1326 1328"),
    ("mar", "ondas do mar",
     r"\bmar\b(?! de )|praia|ondas (do mar|quebrando|na|batendo)|beira ?mar|litoral",
     r"(ocean|sea|beach) waves?|ocean|\bsea\b(?! ?(food|son))|\bsea ?(side|shore)\b|beach(?! ?(umbrella|chair|towel|ball|wear))|surf\b|waves (crash|break|on)\w*",
     "bater quebrar", "1429@1+6.85 396 5295", "555 5683 1794 5512 2378"),
    ("rio", "água corrente de rio",
     r"\brios?\b(?! (de janeiro|grande|branco|preto|claro))|riacho|cachoeira|corrego|correnteza|agua de riacho",
     r"\brivers?\b|creek|stream\b|brook|waterfall",
     "mover cair", "437@20.33+8 2380@6.57+8 1492@9.5+8", "437 440 439 2380"),
    ("splash", "respingo de água",
     r"respingo\w*|agua espirrando|jogando agua|mergulh\w*|pul\w* na (piscina|agua)",
     r"\bsplash\w*|\bdiv(e|ing) (in|into)\w*",
     "cair", "2144@0.11+2.95 5614@0.23+1.97", ""),
    ("galo", "galo cantando",
     r"\bgalos?\b",
     r"rooster|cockerel",
     "bicho", "6820@0.47+1.96", ""),
    ("galinha", "galinhas",
     r"galinhas?|pintinhos?|galinheiro",
     r"chickens?\b|\bhens?\b|\bchicks\b",
     "bicho", "6818@0.03+5.26", "1408"),
    ("passaros", "passarinhos",
     r"passar(o|os|inho|inhos)\b|aves cantando|canto (de|das) aves|sabiapassaro|bem te vi",
     r"\bbirds?\b|birdsong",
     "bicho", "6773@14.03+5.43 6785@23.41+5.54", "4207 5792 975"),
    ("grilos", "grilos à noite",
     r"grilos?|cigarras?",
     r"crickets?|cicadas?",
     "bicho", "5678@2.05+8 3171@37.88+8", "3171 1343 243"),
    ("noite", "noite calma",
     r"noite|madrugada",
     r"\bnight\b",
     "", "", "3171 1343 243"),
    ("abelha", "abelhas",
     r"abelhas?|colmeia|apiario",
     r"\bbees?\b|beehive",
     "bicho", "6026@19.82+8", "6026"),
    ("cachorro", "cachorro latindo",
     r"cachorr(o|os|a|as|inho|inha|inhos)\b|\bcao\b|\bcaes\b|filhotes?|latid(o|os)|latindo",
     r"\bdogs?\b|bark(s|ing)?\b|pupp(y|ies)",
     "bicho", "3368 7214@0.21+2.58", ""),
    ("gato", "gato miando",
     r"\bgat(o|os|inho|inhos)\b(?! ronron)|miando|miad(o|os)",
     r"\bcats?\b|meow\w*|kittens?",
     "bicho", "6828 5371 5370@0.33+3.32", ""),
    ("vaca", "vaca mugindo",
     r"\bvacas?\b|\bboi(s|ada)?\b|\bgado\b|mugid(o|os)|mugindo",
     r"\bcows?\b|cattle|\bmoo(s|ing)?\b",
     "bicho", "1162@15.9+1.29", ""),
    ("porco", "porco",
     r"\bporc(o|os|a|as)\b|leit(ao|oes)|chiqueiro",
     r"\bpigs?\b|piglets?",
     "bicho", "6817 4308", ""),
    ("cavalo", "cavalo andando",
     r"\bcaval(o|os|gada)\b|galop(e|ando)|cascos",
     r"horses?\b|hoove?s|gallop\w*",
     "bicho", "1588@1.09+6.86", ""),
    ("vento", "vento nas folhas",
     r"\bventos?\b|ventania|brisa|folhas balanc\w*|vento nas arvores",
     r"\bwind(s|y)?\b(?! ?(shield|ow|chime|turbine|mill|instrument)\w*)|breeze|(leaves|trees) rustl\w*|rustl\w* (leaves|trees)|wind (in|through) (the )?trees",
     "mover bater", "3441@1.87+8 1391@22+8", "1391 4307 2597 5198"),
    ("fazenda", "fazenda",
     r"fazendas?|\bsitio\b|zona rural|curral",
     r"farm\b|farmyard|barn|countryside",
     "mover", "", "1408 2433"),
    ("bairro", "bairro residencial",
     r"bairro|vizinhanca|quintal|condominio",
     r"neighbou?rhood|suburb\w*|residential|back ?yard",
     "mover", "", "5523 3159"),
    ("bola", "bola",
     r"bola (de basquete )?(quicando|batendo|no chao|na quadra)|quicando @bola|basquete|drible|driblando",
     r"(basket)?ball bounc\w*|bounc\w* (a |the )?(basket)?ball|basketball|dribbl\w*",
     "bater", "1918@0+2.95 900040 1266 1917@0+3.89", ""),
    ("estadio", "torcida",
     r"torcida|estadio|\bgol\b",
     r"crowd cheer\w*|stadium|cheering",
     "", "", "", SEM),
    ("palmas", "palmas",
     r"palmas(?! (de|da|do) )|aplau\w*",
     r"applau\w*|clapp\w*|hand ?claps?",
     "bater", "3115@16.64+6 5774@0.79+6", "3115"),
    ("festa", "festa",
     r"festas?(?! (infantil|junina|de crianca))|balada|confraternizacao",
     r"(birthday )?party(?! popper)( (crowd|people|guests|ambien\w*|walla|chatter))?",
     "", "", "900014"),
    ("confete", "confete",
     r"confet\w*|serpentina|lanca confete",
     r"confetti|party popper|streamers?",
     "", "", "", SEM),
    ("balao_enche", "balão enchendo",
     r"(ench|infl|sopr)\w* .{0,6}(balao|baloes|bexigas?)|(balao|baloes|bexigas?) (enchendo|inflando)",
     r"(inflat|blow)\w* .{0,8}balloons?|balloons? inflat\w*",
     "", "900019@0.1+2", ""),
    ("balao", "balão",
     r"(estour|espoc|fur)\w* .{0,6}(balao|baloes|bexigas?)|(balao|baloes|bexigas?) .{0,8}(estour|espoc)\w*",
     r"balloons? (pop|burst|snap)\w*|(pop|burst)\w* (the |a |of )?balloons?",
     "", "900018@2.92+0.4 900018@5.64+0.4", ""),
    ("balao_mudo", "balão parado",
     r"bal(ao|oes)|bexigas?",
     r"balloons?",
     "", "", "", SEM),
    ("celular_vibra", "celular vibrando",
     r"(celular|telefone) .{0,8}vibr\w*|vibracall",
     r"(phone|cell ?phone|smartphone) .{0,8}vibrat\w*|vibrat\w* .{0,8}(phone|cell)",
     "", "3173", ""),
    ("notificacao", "notificação de celular",
     r"mensagem (no|do|de) (celular|zap\w*|whats\w*)|notificac\w*|whats ?app (chegando|tocando|apitando)|mensagem (chegando|recebida)|(pedido|mensagem) (chegando|caindo) no (celular|whats\w*|app\w*|zap\w*)",
     r"(message|text) (tone|alert|received|ping|notification)|notification|phone (ping|alert|ding)|sms",
     "", "5670", ""),
    ("telefone", "telefone tocando",
     r"telefones? .{0,6}(tocando|toca)|toque de telefone|telefone|celular tocando",
     r"(phone|telephone) (ring|call)\w*|telephone|ring ?tone|\bphones?\b ring\w*",
     "", "3994@0+3.99 1889@0.26+2.98 3991@0.04+3.97", ""),
    ("celular_toque", "dedo na tela do celular",
     r"(tocando|dedo|digitando|mexendo|deslizando|rolando|clicando) .{0,12}(tela|celular|aplicativo)|(celular|tela) .{0,8}(sendo tocad\w*|deslizando)",
     r"(phone|screen|smartphone) (tap|swip|touch|typ|scroll)\w*|(tap|swip|touch|typ|scroll)\w* .{0,10}(phone|screen|smartphone)",
     "", "", "", SEM),
    ("maquina_escrever", "máquina de escrever",
     r"maquina de escrever|datilograf\w*",
     r"typewriter",
     "", "6435@0.18+5.98", "5944"),
    ("teclado", "teclado de computador",
     r"teclado|digitando|digitacao|digitar",
     r"keyboard|typing",
     "", "5620@0.69+4.65 2588@0.29+4.23 502@0.13+5.93", "502 5620"),
    ("mouse", "clique de mouse",
     r"clique (do|de) mouse|mouse do computador|clicando (com o|no) mouse",
     r"mouse click\w*|computer mouse click\w*|click\w* (a |the )?mouse",
     "", "900016@1.42+0.35 900017@3.02+0.35", ""),
    ("impressora", "impressora",
     r"impressora|xerox|imprimindo|fotocopiadora",
     r"(office |laser |inkjet )?printer|photocopier|copier|print\w* (documents?|paper|pages?)",
     "", "900004@4+8 900005@0.38+5.8", ""),
    ("camera", "clique de câmera",
     r"tirando @(foto|fotos|selfie)|fotografando|(clique|disparo|flash) da camera|fotograf[oa]\b|obturador|camera (fotografica|disparando|clicando)|sessao de fotos",
     r"(camera|photo) (shutter|click|flash)\w*|shutter (click|release|sound)|(tak|snap)\w* (a |the )?(photo|picture)s?|photographer|\bcamera\b",
     "", "5199 1994@0+1.92 4829", ""),
    ("despertador", "despertador",
     r"despertador|alarme do (celular|relogio)",
     r"alarm clock",
     "", "3172@0+4.93", ""),
    ("relogio", "relógio",
     r"relogio( de parede)?|tique ?taque|ponteiros?",
     r"clocks?\b|tick(ing)?\b",
     "", "5996@0+4.77 7160@0+3.6", "6041"),
    ("maquina_cabelo", "máquina de cortar cabelo",
     r"(maquina|maquininha) (no|na|de cortar|de|do) (cabelo|barba|barbear|degrade|pezinho|nuca|corte)|passando @(maquina|maquininha)(?! (de|na|no|do|da) (lavar|cartao|cafe|costura|solda|estoque|conta|produto|leitor|cliente|chao|piso|grama|rua))( zero| um| dois| (no|na) (cabelo|barba|nuca|degrade|lateral))?|fazendo @(degrade|pezinho)|barbeador|(apar|rasp)ando @(cabelo|barba|bigode|nuca)|aparador (de pelos?|de barba)|degrade|(corte|cabelo) na maquina",
     r"(hair|beard) (clippers?|trimmers?)|\bclippers?\b(?! ?nail)|electric (razor|shaver)|trimmer|shaver|trimming (the )?(beard|hair)",
     "cortar", "7179@15.43+7 2142@4.42+7 7108@0.33+7 900025@0.36+2.5", "4196 1565"),
    ("tesoura", "tesoura",
     r"tesouras?( no cabelo)?|cort\w* @(cabelo|franja|pontas)|corte de cabelo|cabelo sendo cortado",
     r"scissors?|hair ?cut\w*|snip\w*|cut\w* (the )?hair",
     "cortar", "7178@0.33+3.33", ""),
    ("navalha", "navalha",
     r"navalha(da|ndo)?|(faz|fazendo|raspando) @barba|barbear(?!ia)",
     r"(straight|safety) razor|razor|shaving(?! (cream|foam))",
     "", "", "", SEM),
    ("cadeira_barbeiro", "cadeira de barbeiro",
     r"cadeira (de|do|da) barbe\w*",
     r"barber chair",
     "mover", "7174@0.98+4.8", ""),
    ("barbearia", "barbearia",
     r"barbearia|barbeir\w*",
     r"barber\w*",
     "mostrar cortar", "7179@15.43+7 7178@0.33+3.33", "4196 1565"),
    ("secadora", "secadora de roupa",
     r"secadora( de roupas?)?",
     r"(clothes|tumble|laundry) dryer|dryer running",
     "", "900036@4+8", ""),
    ("secador", "secador de cabelo",
     r"secador( de cabelo)?|sec(ar|ando) @cabelo|escova progressiva|fazendo @escova",
     r"(hair|blow) ?dr(y|i)er|hair ?dry\w*|dry\w* (the )?hair|blow ?dry\w*",
     "", "7175@3.36+7", ""),
    ("escova_cabelo", "escova no cabelo",
     r"escov\w* .{0,6}cabelo|pente(s|ando|ar)?\b",
     r"hair ?brush\w*|brush\w* (the )?hair|comb(ing)?\b",
     "", "", "", SEM),
    ("aerosol", "spray aerossol",
     r"aeros?sol|spray (de |para )?(cabelo|tinta|desodorante)|laque|(espuma|spray) de barbear|desodorante|pintura (com|a) spray|grafit(e|ando)",
     r"aeros?sol|hair ?spray|spray (can|paint)\w*|deodorant|shaving (cream|foam)",
     "pintar", "4074@0.33+2.93 904@0.86+2.43 3527", ""),
    ("borrifador", "borrifador",
     r"borrif\w*|(perfume|agua|produto|alcool) (sendo )?borrifad\w*|(pass|us|coloc)ando @perfume|spray",
     r"(spray|squirt) (bottle|water|clean)\w*|spray(s|ing)?\b|perfume spray\w*|spray\w* perfume|water spray",
     "limpar pintar", "4077@0.29+2.42 7176", ""),
    ("dispenser", "dispenser de sabonete ou creme",
     r"(apert|us|bombe)ando @((dispenser|valvula|pump|frasco)s? (de |do |da )?(creme|shampoo|sabonete|alcool)|saboneteira)|dispenser (de |do |com )?(creme|shampoo|sabonete|alcool)( (em )?gel| liquido)?|alcool (em )?gel na mao",
     r"(soap|lotion|hand sanitizer|shampoo) (pump|dispenser)\w*|pump\w* (soap|lotion|sanitizer)",
     "", "900029@0.04+2.5", ""),
    ("creme", "creme na mão",
     r"(pass|espalh|aplic)\w* .{0,8}(creme|hidratante|pomada|gel|shampoo|condicionador|protetor)|creme (na mao|no rosto|na pele)",
     r"(hand|face|body) cream|lotion|pump dispenser|moisturi[sz]er|shampoo",
     "", "", "", SEM),
    ("vassoura", "vassoura no chão",
     r"vassouras?|varr(endo|er|ida)",
     r"broom|sweep\w*(?! ?stake)",
     "limpar", "7126@0+5", ""),
    ("aspirador", "aspirador de pó",
     r"aspirador( de po)?|aspirando",
     r"vacuum\w*( cleaner)?|hoover",
     "limpar", "5798@3.74+7 5795@21.8+7", "5795"),
    ("esponja", "esponja esfregando",
     r"esponja|esfreg(ando|ar|ao)",
     r"spong\w*|scrub\w*",
     "limpar", "2986@0.21+4.2 2985@1.93+5.41", ""),
    ("limpa_vidro", "vidro sendo limpo",
     r"(limp|lustr|sec)(ando|ar) .{0,6}(vidro|vidraca|vitrine|janela|espelho|para brisa)s?|(vidro|vitrine|espelho) sendo limp\w*|rodo no vidro",
     r"(wip|clean|squeegee)\w* (the |a )?(window|mirror|windshield|glass (door|window))s?|(window|mirror|windshield|glass) (clean|wip)\w*|squeegee",
     "limpar", "900033@0.16+4.4 900033@4.9+4", ""),
    ("pano", "pano limpando",
     r"(pass|torc)\w* @(pano|flanela)|(limp|sec)(ando|ar) .{0,6}(mesa|balcao|bancada|vidro|vitrine|janela|espelho|prateleira|superficie|movel|moveis|painel|tela|oculos|lente|copo|taca|prato)s?|pano (na mesa|no balcao|umido|limpando \w+)",
     r"(wip|clean|polish)(e|ing) (the |a |down )?(table|counter|glass|window|mirror|surface|desk|shelf|screen|lens)\w*|wip(e|ing)\b|cleaning cloth|cloth wip\w*",
     "limpar", "2983@0+3.84", ""),
    ("rasgar_tecido", "tecido rasgando",
     r"rasg\w* .{0,8}(tecido|pano|roupa)",
     r"(fabric|cloth\w*) (rip|tear)\w*|(rip|tear)\w* .{0,6}(fabric|cloth\w*)",
     "", "6720@0.01+2.98", ""),
    ("ziper", "zíper",
     r"zipers?|fecho ecler",
     r"zip(per|pers|ping)?\b(?! ?(line|code|lock))",
     "abrir puxar", "251@0.56+2.12 1960 5643@1.74+2.78", ""),
    ("velcro", "velcro",
     r"velcro",
     r"velcro",
     "abrir puxar", "1585 5529@0+1.2", ""),
    ("costura", "máquina de costura",
     r"maquina de costura|costur\w*",
     r"sewing( machine)?|sew(s|n)?\b",
     "", "6125@5.26+6 4658@15.02+6", "4658"),
    ("cortina", "cortina",
     r"cortinas?|persianas?",
     r"curtains?|blinds",
     "abrir puxar mover", "2997@0.37+2.4", ""),
    ("cadeira", "cadeira arrastando",
     r"(arrast|pux|empurr|afast)\w* .{0,4}(cadeira|banco|banqueta|banquinho)s?|cadeiras? .{0,8}(arrast\w*|sendo (puxad|arrastad)\w*)|cadeira rangendo|(cadeira|banco) (no chao|de madeira arrast\w*)",
     r"chairs? (drag|slid|scrap|pull|push|mov|creak)\w*|(drag|slid|scrap|pull|push|mov)\w* (a |the )?chairs?|stool drag\w*",
     "puxar mover", "2161@4.5+1.9", ""),
    ("tecido", "tecido e roupa",
     r"(dobr|vest|sacud|mex|prov|pendur|estend)\w* .{0,8}(roupa|camis\w*|tecido|calca|vestido|blusa|casaco|jaqueta|toalha|lencol)s?(?! a ferro)|(roupa|tecido|camis\w*|toalha|lencol|vestido)s? .{0,12}(balancando|sendo \w+|dobrando|sacudindo|em movimento)|tecidos?|provador",
     r"(cloth|fabric|clothes|clothing|shirt|garment|towel)s? (mov|rustl|fold|handl|shak|flap|swish)\w*|(fold|shak|handl|put|rustl)\w* .{0,8}(cloth\w*|fabric|shirt|towel|garment)s?|cloth\b(?! ?wip)|fabric",
     "por mostrar puxar", "7372 7373 2828", ""),
    ("quadro_branco", "caneta no quadro branco",
     r"quadro branco|lousa",
     r"white ?board",
     "pintar", "7121@4.61+4.72 1951", ""),
    ("escrever", "caneta no papel",
     r"escrev(e|er|endo)|anotando|caneta (no|sobre o|assinando) ?\w*|assin(ando|ar|atura)|(lapis|caneta) .{0,8}(papel|caderno|contrato)|preenchendo \w+ (ficha|formulario|contrato)",
     r"writing|\bpens?\b (on|writ|scratch|sign)\w*|pencils? (on|writ|scratch|draw)\w*|sign\w* (a |the )?(contract|document|paper|check)|signature|handwriting",
     "", "4166@0.69+4.28 4165@0.03+3.27", ""),
    ("folhear", "página virando",
     r"folhe(ando|ar)|(vir|pass)(ando|ar) @(pagina|folha)s?|pagina virando|abr(indo|ir) @(livro|cardapio|revista|catalogo|caderno)|(livro|cardapio|revista|catalogo|caderno|pagina)s? .{0,8}(sendo (folhead|abert)\w*|virando|abrindo)",
     r"pages? (turn|flip)\w*|(turn|flip)\w* .{0,8}pages?|(flip|leaf|brows)\w* (through )?.{0,6}(book|magazine|menu|catalog)|book (open|page|clos)\w*|(open|clos)\w* (a |the )?book",
     "abrir", "1253@0.22+2.31 4193 3711 2128", ""),
    ("fragmentadora", "fragmentadora de papel",
     r"fragmentadora|picot\w* @(papel|papeis|documentos?)",
     r"paper shredder|shred\w* (the )?(paper|document)s?",
     "", "900035", ""),
    ("rasgar_papel", "papel rasgando",
     r"rasg\w* .{0,10}papel(?!ao)",
     r"(paper|page) (rip|tear)\w*|(rip|tear)\w* .{0,8}paper",
     "", "1255 393 2093", ""),
    ("papel", "papel",
     r"(embrulh|enrol)\w* .{0,22}(no|em|com) @?(papel|jornal)|(amass|mex|manuse|dobr|organiz|separ|embrulh)\w* .{0,8}(papel|papeis|jornal|documentos?)|(papel|papeis|jornal) .{0,8}(amassando|dobrando|sendo \w+|em movimento)|papeis|folhas? de papel",
     r"wrap\w* .{0,12}(in )?(butcher )?paper|paper wrap\w*|paper (rustl|shuffl|crumpl|fold|handl|crinkl|mov)\w*|(shuffl|crumpl|fold|handl|rustl)\w* .{0,6}papers?|papers\b|\bnewspaper",
     "por quebrar", "2590@0.45+3.38 5621@0.46+3.63 2094", ""),
    ("raspadinha", "raspadinha",
     r"raspadinhas?|raspando @(cartao|bilhete)",
     r"scratch ?card",
     "", "7387", ""),
    ("baralho", "baralho",
     r"baralho|embaralh\w*",
     r"playing cards|shuffl\w* cards|cards shuffl\w*|deck of cards",
     "por", "1296", ""),
    ("vidro_quebra", "vidro quebrando",
     r"(vidro|copo|garrafa|prato|espelho)s? .{0,8}(quebrando|se quebrando|estilhac\w*|sendo quebrad\w*)|quebr(ando|ar) .{0,8}(vidro|copo|garrafa|espelho)",
     r"glass (break|smash|shatter|crash)\w*|(break|smash|shatter)\w* .{0,6}glass",
     "cair", "1422 505@0.08+1.82", ""),
    ("halter", "pesos de academia",
     r"halter(es)?|anilhas?|(levant|pux|solt|coloc)\w* .{0,6}(pesos?|barra|halter\w*)(?! de chocolate)|pesos? (da|na) academia|musculacao|supino|agachamento",
     r"\bgym (weight|foley|equipment)\w*|dumbbells?|barbell|weights (drop|clank|plate|rack)\w*|weight ?lifting|gym weights",
     "por cair puxar bater", "1381@0+1.82 2344@0+1.8", ""),
    ("coracao", "batimento do coração",
     r"batiment\w*|coracao (batendo|acelerado|disparado)|bate(ndo)? (forte )?@coracao",
     r"heart ?beat\w*|heart (beat|pound|thump)\w*",
     "bater", "1148@13.88+6", "1148"),
    ("beijo", "beijo",
     r"beij\w*(?!inho)",
     r"kiss\w*",
     "", "", "", SEM),
    ("bebe", "bebê",
     r"bebenenem (chorando|rindo|balbuciando|resmungando)|(choro|riso|risada) (de|do) bebe\w*",
     r"baby (cry|laugh|coo|babbl|vocal|giggl)\w*|(infant|newborn) (cry|laugh|coo)\w*",
     "", "395 3180@0.21+3.76", ""),
    ("brinquedo", "brinquedo",
     r"brinquedo (de borracha|apitando|de apertar)|apertando @brinquedo",
     r"(squeak|rubber|squeez)\w* toy|toy (squeak|squeez)\w*",
     "quebrar por", "959", ""),
    ("comprimidos", "comprimidos no frasco",
     r"(comprimido|remedio|capsula)s? .{0,12}(frasco|caindo|na mao|no pote|sendo \w+)|frasco de (remedio|comprimido|vitamina)s?|(abr|tom|separ)\w* .{0,14}(comprimido|remedio|capsula)s?",
     r"pills? (bottle|shak|rattl|pour|drop)\w*|(shak|pour|open)\w* .{0,6}(pills?|pill bottle|medicine)|medicine bottle|tablets? bottle",
     "abrir cair por", "4195@1.39+4.49", ""),
    ("mala", "mala ou maleta",
     r"(abr|fech|arrum)\w* @(malas?|maletas?)|(mala|maleta)s? .{0,8}(abrindo|fechando|sendo \w+)",
     r"(suitcase|briefcase|luggage) (open|clos|latch|lock|zip)\w*|(open|clos|pack)\w* (a |the )?(suitcase|briefcase|luggage)",
     "abrir", "2177@2.49+2.4", ""),
    ("bolsa", "bolsa",
     r"(peg|abr|fech|mex|coloc|guard|procur|pendur)\w* .{0,8}(bolsas?|mochilas?)|(bolsa|mochila)s? .{0,8}(abrindo|sendo \w+|no ombro|em movimento)",
     r"(hand ?bag|purse|back ?pack|duffel)s? (open|handl|grab|drop|mov|rustl)\w*|(grab|open|handl|pick|put)\w* .{0,8}(hand ?bag|purse|back ?pack)",
     "por abrir cair", "3437@0.17+3.13 3438@0.06+3.35", ""),
    ("trator", "trator",
     r"trator(es)?",
     r"tractors?",
     "mover", "1165@17.85+8 5931@4.74+8", "1165"),
    ("cortador_grama", "cortador de grama",
     r"(cort\w*|apar\w*) .{0,6}grama|rocadeira|rocando",
     r"lawn ?mower|mowing|(electric|gas) mower|weed ?(eater|whacker)",
     "cortar", "6961@3.5+8 4744@14.78+8", "6961"),
    ("ventilador", "ventilador",
     r"ventilador(es)?|exaustor|ar condicionado",
     r"(ceiling|electric|overhead|exhaust) fan|air condition\w*|\bhvac\b|\bfan\b (hum|spin|run|noise)\w*",
     "", "685@7.22+8", "685"),
    ("escritorio", "escritório",
     r"escritorio|recepcao|sala de espera|consultorio",
     r"\boffice\b(?! ?(chair|printer))|reception( area| desk| room)?|waiting room",
     "mostrar por", "", "1468 1469 3139"),
    ("pop", "estalinho",
     r"estalinho|pop de bolha",
     r"(bubble|mouth|bottle)? ?\bpop\b(?! ?(corn|sicle|star|music))",
     "", "5474", ""),
)


@functools.lru_cache(maxsize=1)
def _compilada() -> tuple:
    def rx(p: str) -> re.Pattern:
        return re.compile(rf"\b(?:{p.replace('@', _ARTIGO)})(?![a-z0-9])")
    return tuple({"i": i, "chave": t[0], "nome": t[1], "pt": rx(t[2]), "en": rx(t[3]), "verbos": frozenset(t[4].split()), "pontual": _gravacoes(t[5]),
                  "ambiente": _gravacoes(t[6]), "sem": len(t) > 7} for i, t in enumerate(TABELA))


def _gravacoes(s: str) -> tuple:
    """'81 2681@46.7+5.5' -> ((81, None), (2681, (46.7, 5.5)))."""
    out = []
    for x in s.split():
        i, _, corte = x.partition("@")
        out.append((int(i), tuple(float(v) for v in corte.split("+")) if corte else None))
    return tuple(out)


@functools.lru_cache(maxsize=1)
def _verbos_re() -> dict:
    pt = {f: "|".join(x.strip("_") for x in a.split()) for f, (a, _) in VERBOS.items()}
    en = {f: "|".join(b.split()) for f, (_, b) in VERBOS.items() if b}
    return {"pt": [(f, re.compile(rf"\bsendo (?:bem )?(?:{r})\w*|\b(?:{r}){_FLEX_PT}\b")) for f, r in pt.items()],
            "en": [(f, re.compile(rf"\b(?:{r})(?:e|es|s|y|ed|ing|[a-z]ing)?\b")) for f, r in en.items()]}


def verbos(t: str, lingua: str) -> list[tuple[str, int, int]]:
    """As ações do texto já normalizado: (família, início, fim). Gerúndio desconhecido em português é família "outro"."""
    out = []
    for f, rx in _verbos_re()[lingua]:
        out += [(f, m.start(), m.end()) for m in rx.finditer(t) if m.group(0) not in _NOMES]
    if lingua == "pt":
        vistos = [(a, b) for _, a, b in out]
        out += [("outro", m.start(), m.end()) for m in re.finditer(r"\b\w{2,}(?:ando|endo|indo)\b", t)
                if m.group(0) not in _NAO_GERUNDIO and not any(a <= m.start() and m.end() <= b for a, b in vistos)]
    return sorted(out, key=lambda x: x[1])


def acoes(vs: list[tuple[str, int, int]]) -> set[str]:
    """As famílias que mudam o som. "olhando", "usando", "ligado" não dizem outro som."""
    return {f for f, _, _ in vs} - {"soar", "mostrar"}


def normalizar(texto: str | None, lingua: str) -> str:
    t = RV.distinguir(texto or "") if lingua == "pt" else RV.sem_acento(texto or "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _nucleo(t: str) -> list[tuple[str, int, int, bool]]:
    """As palavras que dizem QUE som é: (palavra, início, fim, é ação?), sem as genéricas e as de qualidade."""
    from motor.sons_reais import indice as IX
    out = []
    for m in re.finditer(r"[a-z0-9]+", t):
        g = IX.montar_consulta(m.group(0))
        if g and RV.peso(g[0]) >= 1.0:
            gerundio = len(m.group(0)) >= 6 and m.group(0).endswith(("ing", "ando", "endo", "indo"))
            out.append((m.group(0), m.start(), m.end(), gerundio or RV.acao(g[0])))
    return out


def _bicho_vivo(c: dict, t: str, lingua: str, vs: list) -> bool:
    if acoes(vs) - {"voz", "mover"}:
        return False
    if lingua == "pt":
        resto = t[_BICHO_SOM.match(t).end():]
        return bool(c["pt"].match(resto) or c["pt"].match(t)) and not _BICHO_MORTO.search(t)
    m = c["en"].search(t)
    antes, depois = t[: m.start()].split(), t[m.end():].split()
    return (not depois or bool(_BICHO_EN.match(depois[0]))) and all(RV.peso([w]) < 1.0 or _BICHO_EN.match(w) or w in ("bird", "farm", "wild") for w in antes)


def _aceita(c: dict, vs: list, vaos: list, papel: str | None) -> bool:
    """O verbo do pedido é o som deste conceito? Está dentro do padrão dele, ou é de uma família que ele aceita."""
    if c["sem"] or (papel == "ambiente" and not c["pontual"]):    # lugar: o que se faz nele não muda o fundo
        return True
    fortes = [v for v in vs if v[0] not in ("soar", "mostrar")]
    if fortes:
        # gerúndio que a casa não conhece, colado na coisa, é o que ela faz ("trena medindo", "porta rangendo")
        return any(f in c["verbos"] or any((a <= i and j <= b) or (f == "outro" and i == b + 1) for a, b in vaos) for f, i, j in fortes)
    mostra = [v for v in vs if v[0] == "mostrar"]
    return not mostra or "mostrar" in c["verbos"] or any(a <= i and j <= b for _, i, j in mostra for a, b in vaos)


def ler(texto: str | None, lingua: str, papel: str | None = None) -> dict:
    """O que o texto de UM campo pede: {"tipo": "conceito" | "recusado" | "composto" | "nada", "c", "sobra", "verbos"}.

    "recusado": a palavra existe na tabela, mas a cena é outra (a ação, o bicho servido, o produto parado).
    "composto": a palavra só aparece dentro de um composto que não é ela. Com `papel`, o conceito que tem gravação para ele
    passa na frente ("porta da loja" num pontual é a porta; "loja" é lugar)."""
    t = normalizar(texto, lingua)
    comp = re.compile(rf"\b(?:{COMPOSTOS[lingua]})(?![a-z0-9])")
    limpo = comp.sub(lambda m: "x" * len(m.group(0)), t)          # mesmo tamanho: as posições continuam valendo
    vs = verbos(limpo, lingua)
    out = {"tipo": "composto" if limpo != t else "nada", "c": None, "sobra": [], "verbos": vs, "texto": t}
    achados = []
    for c in _compilada():
        vaos = [m.span() for m in c[lingua].finditer(limpo) if m.end() > m.start()]
        if vaos:
            achados.append((c, vaos))
    if not achados:
        return out
    if out["tipo"] == "nada":
        out["tipo"] = "recusado"
    nucleo = _nucleo(limpo)
    if lingua == "pt":                                            # em português só o gerúndio é ação ("furadeira" é coisa)
        nucleo = [(w, a, b, len(w) >= 6 and w.endswith(("ando", "endo", "indo"))) for w, a, b, _ in nucleo]
    coisas = [n for n in nucleo if not n[3] and (n[0] not in COMPANHIA or (lingua == "pt" and papel != "ambiente"))]
    corte = _RE_LIGACAO.search(limpo) if lingua == "en" else None
    if corte and any(n[2] <= corte.start() for n in coisas):
        coisas = [n for n in coisas if n[2] <= corte.start()]
    cab = (coisas[-1] if lingua == "en" else coisas[0]) if coisas else None
    todos = [v for _, vs_ in achados for v in vs_]
    parado = papel == "pontual" and not acoes(vs) and _RE_PARADO[lingua].search(limpo)
    ordem = sorted(achados, key=lambda x: not (x[0]["sem"] or not papel or x[0][papel]))      # estável: a prioridade da tabela
    for c, vaos in ordem:
        com_acao = any(a <= i and j <= b for f, i, j in vs for a, b in vaos if f != "mostrar")
        if cab and not com_acao:
            onde = vaos if lingua == "pt" and papel else todos
            cabs = [cab] + ([n for n in nucleo if not n[3]][:1] if lingua == "pt" else [])
            if not any(a <= x[1] and x[2] <= b for a, b in onde for x in cabs):
                continue
        if parado or not (_bicho_vivo(c, limpo, lingua, vs) if "bicho" in c["verbos"] else _aceita(c, vs, vaos, papel)):
            continue
        out.update(tipo="conceito", c=c, vaos=vaos,
                   sobra=[n[0] for n in nucleo if not n[3] and n[0] not in COMPANHIA and not any(a <= n[1] and n[2] <= b for a, b in vaos)])
        return out
    return out


def do_texto(texto: str | None, ingles: bool = True, papel: str | None = None) -> tuple[dict, list[str]] | None:
    """O conceito de UM campo sozinho, ou None (para inspeção e teste)."""
    r = ler(texto, "en" if ingles else "pt", papel)
    return (r["c"], r["sobra"]) if r["tipo"] == "conceito" else None


MUDO = {"i": -1, "chave": "outra_cena", "nome": "", "verbos": frozenset(), "pontual": (), "ambiente": (), "sem": True}


def do_pedido(pedido: dict, papel: str | None = None) -> tuple[dict, list[str]] | None:
    """(conceito, palavras do pedido que ele não explica), ou None quando a tabela não conhece o assunto (aí vale a busca).

    A `desc` (português) manda: é a descrição honesta da cena. A `busca` (inglês) escolhe o conceito quando a `desc` não chega a
    um, ou o torna mais específico, sempre respeitando a ação da `desc`. Devolve `MUDO` (com `estrita`) quando a tabela conhece
    as palavras e a cena é outra."""
    papel = papel or pedido.get("papel")
    busca, desc = pedido.get("busca"), pedido.get("desc")
    p = ler(desc, "pt", papel) if desc and (desc != busca or RV.portugues(desc)) else None
    e = ler(busca, "en", papel) if busca and not (desc == busca and p) else None
    nada = {"tipo": "nada", "c": None, "sobra": [], "verbos": [], "texto": ""}
    p, e = p or nada, e or nada

    def mudo(estrita: bool):
        return {**MUDO, "estrita": estrita}, []
    if p["tipo"] == "composto":
        return mudo(False)
    serve_e = e["tipo"] == "conceito" and "bicho" not in e["c"]["verbos"] and (
        not acoes(p["verbos"]) or bool(acoes(p["verbos"]) & (e["c"]["verbos"] | acoes(e["verbos"]))) or (papel == "ambiente" and not e["c"]["pontual"]))
    def sobra(c):                                                 # o que a busca pede além do conceito: vale tentar a gravação exata
        if not e["texto"]:
            return p["sobra"]
        vaos = [m.span() for m in c["en"].finditer(e["texto"])]
        return [n[0] for n in _nucleo(e["texto"]) if vaos and not n[3] and n[0] not in COMPANHIA and not any(a <= n[1] and n[2] <= b for a, b in vaos)]
    tem = (lambda x: x["c"]["sem"] or not papel or bool(x["c"][papel]))
    if p["tipo"] == "recusado" and not acoes(p["verbos"]):
        return mudo(False)                                        # a cena em português é outra coisa: a busca não a desmente
    if p["tipo"] == "conceito":
        if serve_e and "bicho" not in p["c"]["verbos"] and (not tem(e), e["c"]["i"]) < (not tem(p), p["c"]["i"]):
            return e["c"], e["sobra"]
        return p["c"], sobra(p["c"])
    if e["tipo"] == "conceito" and "bicho" in e["c"]["verbos"] and p["tipo"] == "nada" and not acoes(p["verbos"]) and not _de_bicho(p["texto"]):
        serve_e = True
    if serve_e:
        return e["c"], e["sobra"]
    if p["tipo"] == "nada" and e["tipo"] == "nada":
        return None
    # a tabela conhece as palavras, mas a cena é outra: só serve gravação que diga a coisa E a ação
    return mudo(e["tipo"] in ("nada", "recusado") and (not acoes(p["verbos"]) or bool(acoes(p["verbos"]) & acoes(e["verbos"]))))


def _de_bicho(t: str) -> bool:
    """O texto em português fala de um pedaço ou produto ("coxa de frango", "ração de gato")."""
    return bool(re.search(r"\b\w+ (?:de|do|da|dos|das) \w+", t)) or bool(_BICHO_MORTO.search(t))


def acao_perdida(pedido: dict) -> bool:
    """A `desc` tem uma ação ("limpando o peixe") que a `busca` não diz ("fish"): a busca sozinha traria outro som."""
    a = acoes(verbos(normalizar(pedido.get("desc"), "pt"), "pt")) if pedido.get("desc") != pedido.get("busca") else set()
    return bool(a) and not a & acoes(verbos(normalizar(pedido.get("busca"), "en"), "en"))


def outra_acao(pedido: str, nome: str, lingua: str = "en") -> bool:
    """O pedido não tem ação e o nome da gravação tem ("apples" x «Apple, Rip, Snap»): é outra cena."""
    n = normalizar(nome, "en")
    return not acoes(verbos(normalizar(pedido, lingua), lingua)) and bool(acoes(verbos(n, "en")) - {"voz"} or re.search(r"\binto\b", n))


def e_a_coisa(pedido: str, nome: str, desc: str | None = None) -> bool:
    """Pedido de uma palavra só: o português tem de confirmar a coisa e a gravação tem de COMEÇAR por ela ("ladder" -> «LADDER Metal Small Rattle»). No meio do nome a
    palavra costuma ser outra coisa ("nuts" -> «Wheel nuts», "menu" -> «Menu AccessDenied» de videogame, "towel" -> «nails on towel»)."""
    from motor.sons_reais import indice as IX
    ps = sorted({n[0] for n in _nucleo(normalizar(pedido, "en"))})
    if len(ps) != 1:
        return True
    if desc and desc != pedido and not any(RV.bate(IX.PT.get(w) or [], {ps[0], ps[0].rstrip("s")}) for w in normalizar(desc, "pt").split()):
        return False
    ns = [w for w in normalizar(nome, "en").split() if not any(ch.isdigit() for ch in w)]
    r = RV.raiz(ps[0]).rstrip("*")
    return bool(ns) and ns[0].startswith(r) and (ps[0].endswith("ing") or not ns[0].endswith("ing"))


def por_chave(chave: str) -> dict | None:
    return next((c for c in _compilada() if c["chave"] == chave), None)


def ids() -> set[int]:
    return {i for c in _compilada() for p in ("pontual", "ambiente") for i, _ in c[p]}
