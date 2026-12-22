"""Conceitos do comércio local e da vida real -> gravações escolhidas A DEDO no índice (22/12).

A busca por palavra não basta: "meat sizzle grill" não existe no banco com esse nome, e quem tem o som é «Pressing Down Sizzling
Burger». Aqui cada conceito tem as palavras que o chamam (português e inglês, sem acento) e os ids das gravações, da melhor para
a reserva. Cada id foi BAIXADO e medido fora do servidor em 22/12: espectrograma (chiado contínuo na fritura, estalos soltos na
brasa, ataque seco na faca), nível, silêncio, classificador de som (CLAP) contra todos os outros conceitos e o transcritor local
do motor (menos de 3 palavras, o mesmo corte da produção). O que era quase mudo, chiado, som desenhado, de quatro canais ou acusado
de voz ficou de fora. O transcritor inventa palavra em som ritmado (passo, batida, grilo) e nem sempre a mesma: por isso as reservas.
O repositório só leva o número: o áudio continua no archive.org (a licença da Sonniss proíbe redistribuir).

Formato de uma gravação: "id" (o arquivo inteiro ou os primeiros segundos) ou "id@inicio+duracao" (só o trecho em que o som
acontece, em segundos do WAV). `SEM` = o banco não tem esse som limpo e sem voz: o pedido volta vazio, com o motivo.
"""
from __future__ import annotations

import functools
import re

from motor.sons_reais import relevancia as RV

SEM = "sem"
# matéria e companhia: não dizem a coisa ("meat sizzle grill", "ice cubes glass", "supermarket crowd")
COMPANHIA = frozenset("""water agua meat carne food comida drink bebida beer cerveja wine vinho juice suco soda glass vidro copo metal wood wooden madeira plastic plastico leather crowd people
gente customers clientes chef cook butcher baker barber waiter worker man woman machine maquina engine motor hair cabelo skin oil oleo fat gordura butter
close up table mesa counter balcao floor chao wall parede board tabua pan pans pot pots knife faca bottle garrafa can lata bag sacola box caixa cube cubes
movement movements motion celebration party shaker set stack pile fries chips crust cut crack cracks crow moo cluck flyover flyby hit rub touch
computer computador tela screen batata batatas potato frango peixe fish queijo cheese corredor prateleira aisle shelf
business shop store market loja mercado kitchen cozinha street rua garden jardim backyard house trees arvores leaves""".split())
_RE_LIGACAO = re.compile(r"\b(?:in|on|into|onto|at|with|from|over|under|near|through|inside|while|during|against)\b")

# (chave, nome em português, palavras que o chamam, gravações para o pontual, gravações para o ambiente[, SEM])
# A ordem é a prioridade: o específico antes do genérico ("porta de carro" antes de "porta").
TABELA = (
    ("faca_afiar", "faca sendo afiada", r"afia(r|ndo|dor|cao)|amol(a|ar|ando)|chaira|sharpen\w*|knife steel|honing",
     "2237@4.45+2.76 45", ""),
    ("moer_cafe", "moedor de café", r"(moe|moa|moi)\w* (de |o )?(graos de )?cafe|cafe (sendo )?moido|coffee grind\w*|grind\w* coffee",
     "2174 568", ""),
    ("moedor_carne", "moedor de carne", r"(moe|moi)\w* (de |a )?carne|carne moida|meat (grinder|mincer|grinding)|minc(er|ing)",
     "", "", SEM),
    ("serra_acougue", "serra de açougue", r"serra (de )?(acougue|fita|osso|carne)|(bone|meat|butcher|band) ?saw",
     "49@2.96+7 3067@1.3+7 3300@4.42+7", ""),
    ("carne_tabua", "carne caindo na tábua", r"(carne|bife|picanha|costela|peca)\w* .{0,18}(tabua|mesa|balcao|cai|batendo|caindo|batida)|tapa na carne|meat (slap|drop|thud|slam|hit|throw|flop|put|plac)\w*|raw meat|slap\w* (the )?meat",
     "47@0.34+1.51", ""),
    ("faca_tabua", "faca cortando na tábua", r"faca|facao|cutelo|picando|fatiando|cortando (a )?(carne|legum\w*|verdur\w*|cebola|tomate|fruta|queijo|frango)|corte de carne|tabua de corte|knife|knives|cleaver|chop(s|ped|ping)?\b|cutting board|slic(e|es|ing|ed)|dic(e|ing) (vegetable|onion)\w*",
     "81 2681@46.7+5.5", ""),
    ("moedor_sal", "moedor de sal ou pimenta", r"moedor (de )?(sal|pimenta|tempero)|(sal|pimenta) mo(ida|ido|endo)|(salt|pepper|spice) (mill|grinder|grind\w*)|grind\w* .{0,8}(salt|pepper)",
     "3025@0.14+3.97 6502@0.89+4.89", ""),
    ("sal", "sal ou tempero polvilhado", r"sal grosso|\bsal\b|salg(a|ando)\w*|pimenta|temper(o|os|ando|ar)|\bsalt\w*|season(ing|ings)|spices?|(ground|black) pepper|sprinkl\w*",
     "6502@0.89+4.89 6501 3025@0.14+3.97", ""),
    ("acucar", "açúcar caindo no copo", r"acucar|\bsugar\b",
     "1313", ""),
    ("farinha", "farinha polvilhada", r"farinha|polvilh\w*|\bflour\b|dusting",
     "", "", SEM),
    ("fritura", "óleo fritando", r"frit(a|o|ando|ar|ura|uras)|frigideira|oleo quente|batatas? fritas?|\bfry(ing|er)?\b|fried|deep fry\w*|hot oil|skillet",
     "504@1.15+8 4756@0.32+8 3237@0.17+8", "3237 5763"),
    ("churrasco", "carne chiando na grelha", r"churrasc\w*|grelh\w*|picanha|costela|espet\w*|bife|hamburguer|chapa quente|carne assando|chia(ndo|do|r)|linguica|sizzl\w*|\bgrill\w*|barbecue\w*|\bbbq\b|steak\w*|burger\w*|skewer\w*|meat (cook|roast|sear)\w*",
     "5763@2.22+8 3237@0.17+8 504@1.15+8 3961@0.2+8", "3237 5763"),
    ("sirene", "sirene", r"sirenes?|ambulancia|viatura|bombeiros?|\bsirens?\b|ambulance|fire ?(truck|engine)",
     "2781@0.59+5.1 114@3.36+7.83 111", ""),
    ("extintor", "extintor de incêndio", r"extintor|fire ?(extinguisher|alarm|department)|alarme de incendio",
     "", "", SEM),
    ("fosforo", "fósforo ou isqueiro", r"fosforo|isqueiro|acende(r|ndo)? (o )?(fogo|vela|carvao|fogao)|match(es)? ?(strike|light|box|stick)?\b(?! \w*(point|day|game))|strik\w* (a )?match|lighter",
     "1567@3.6+1.7 503@1.01+2.2", ""),
    ("fogos", "fogos de artifício", r"fogos( de artificio)?|foguet\w*|rojao|rojoes|reveillon|firework\w*|firecracker\w*",
     "749 6001@1.9+3.72 751@0.38+3.72 7412@2.56+3.96", "7411 7429"),
    ("brasa", "fogo e brasa estalando", r"brasa\w*|carvao|fogueira|lareira|fogo|chamas?\b|lenha|estal(ando|o|os)|\bfire\b|camp ?fire|bon ?fire|fire ?(place|wood|pit)|embers?|charcoal|flames?|crackl\w*|wood ?stove",
     "3017@0.14+5.87 4472@0.01+7.92 2966@1.44+7.91 6469@0+6.87", "6469 4472 2765 7406"),
    ("agua_fervendo", "água fervendo", r"ferv\w*|boil\w*|simmer\w*|bubbling (water|pot)",
     "419@7.13+8 4711@50.2+8", "419 4711"),
    ("chaleira", "chaleira", r"chaleira|kettle|tea ?pot",
     "2188@13.2+6", ""),
    ("liquidificador", "liquidificador ou espremedor", r"liquidificador|espremedor|processador de aliment\w*|blender|juicer|food processor",
     "3236@20.76+7", ""),
    ("microondas", "micro-ondas", r"micro ?ondas|microwave",
     "2176@0+2.84 7115@2.13+2.59 424@4.35+2", ""),
    ("forno", "forno", r"\bforno\b|\boven\b",
     "", "", SEM),
    ("ovo", "ovo", r"\bovos?\b|\beggs?\b",
     "", "", SEM),
    ("pao", "pão sendo partido", r"\bpao\b|\bpaes\b|padaria|baguete|bread|bakery|baguette|loaf|crust",
     "359@0.23+1.8", ""),
    ("legume", "legume fresco quebrando", r"legum\w*|verdur\w*|hortali\w*|salada|alface|repolho|cenoura|cebola|pimentao|aipo|vegetabl\w*|lettuce|cabbage|carrots?|onions?|celery|bell pepper|salad|greens",
     "3521 225 222 3522 1796", ""),
    ("mordida", "mordida crocante", r"mord(e|ida|endo|er)\w*|mastig\w*|comendo|crocante|\bbit(e|es|ing)\b|chew\w*|eating|munch\w*|crunch\w*",
     "225 2137@0+2.26 223", ""),
    ("fruta", "fruta suculenta", r"frut\w*|laranja|limao|tomate\w*|abacaxi|melancia|maca\b|suculent\w*|fruits?|orange|lemon|lime|tomato\w*|pineapple|watermelon|apples?",
     "2620@0.24+1.8 165 2621@0.49+1.95", ""),
    ("graos", "grãos caindo no pote", r"graos?|arroz|feijao|cereal|castanha\w*|milho|\bgrains?\b|\brice\b|\bbeans?\b|cereal|\bnuts\b",
     "1312 5618 3019 1311", ""),
    ("abrir_garrafa", "garrafa sendo aberta", r"garrafas? (de \w+ )?abr\w*|(abr\w*|abert\w*|tampinha|tampa) .{0,12}(garrafa|vinho)|abridor|(open\w*|uncap\w*|pop\w*) .{0,16}bottles?|bottles? .{0,10}(open|cap|pop)\w*|bottle opener|crown cap",
     "1957@1.4+0.95 6822@1.3+0.6 5474", ""),
    ("abrir_lata", "lata sendo aberta", r"cerveja .{0,10}abr\w*|abrindo (a |uma )?(cerveja|gelada)|(abr\w*|abert\w*|clique) .{0,8}(lat(a|as|inha|inhas))|latinha|lata de (cerveja|refri\w*)|(open\w*|pop\w*|crack\w*) .{0,16}\bcans?\b|\bcans?\b .{0,8}(open|pop|tab|crack)\w*|(beer|soda|cola|coke) (can )?(open|pop|crack|fizz)\w*|open\w* (a )?(beer|soda)|tin lid",
     "3234 2238@0.95+1 1119@0+0.8", ""),
    ("rolha", "rolha saindo da garrafa", r"rolha|champanhe|champagne|espumante|\bcork\w*|prosecco",
     "2185 6670@0.07+0.67", ""),
    ("tampa_plastica", "garrafa de plástico sendo aberta", r"garrafa (de )?(plastico|pet)|(garrafa|tampa) .{0,10}(agua|rosca)|plastic bottle|screw ?cap|water bottle|bottle twist",
     "2830 1959@0.66+3.72", ""),
    ("servir_bebida", "bebida servida no copo", r"(cerveja|vinho|suco|refri\w*|agua|bebida|cafe) (no|na|enchendo o) (copo|taca|jarra)|serv(e|ir|indo|ida|ido) .{0,16}(bebida|cerveja|vinho|suco|agua|refri\w*|copo|cafe|drink|chopp)|enchendo (o |a )?(copo|taca|jarra)|despej\w*|chopp|\bpour\w*|fill\w* (a |the )?(glass|cup|mug)|glass fill\w*|fizz\w*",
     "423 3022@0+6 5616 5476", ""),
    ("gelo", "gelo no copo", r"\bgelo\b|\bice\b(?! ?(cream|skat|hockey))|ice ?cubes?",
     "287 1117@0.31+2.48 2175@0.19+1.52", ""),
    ("beber", "gole", r"\bgoles?\b|bebendo|tomando (um |uma )?(gole|cafe|cerveja|agua)|drinking|\bsip\w*|gulp\w*|slurp\w*",
     "", "", SEM),
    ("lavar_louca", "louça sendo lavada", r"lava\w* .{0,6}(louca|prato|copo|panela)\w*|louca|wash\w* .{0,6}(dish|plate|glass|cup)\w*|dish ?wash\w*|rins\w* (dish|plate|glass)\w*",
     "7113 7114 7112", ""),
    ("talheres", "talheres", r"talher\w*|garfos?|colher(es)?|cutlery|silverware|forks?\b|spoons?\b|flatware",
     "4037 4754 5336", ""),
    ("xicara", "xícara no pires", r"xicaras?|pires|caneca|coffee cup|tea ?cup|\bmugs?\b|saucer|cup (on|down|put|place)\w*",
     "4757 5579@3.32+1.2 5581@12.7+1.8", ""),
    ("cafe", "máquina de café expresso", r"cafe\w*|expresso|cappuccino|barista|coffee|espresso|steam wand|milk froth\w*",
     "421@4.03+7 5477", ""),
    ("pratos", "pratos na mesa", r"\bpratos?\b|louca|mesa posta|\bplates?\b|dishes|crockery|tableware|china plates?",
     "2841@0.15+3.89 7114 695@0.06+3.11", ""),
    ("brinde", "copos brindando", r"tacas? (batendo|se tocando)|brindando|tacas\b|brind\w*|tim ?tim|saude dos copos|clink\w*|cheers|(glasses|glass) (toast|touch|tap|ting)\w*|toast\w* glasses|wine glass(es)?",
     "885@1+1.7 1116@0.29+1", ""),
    ("torrada", "manteiga na torrada", r"torrad\w*|manteiga|toast\b(?! (glass|cheers))|butter",
     "3026@1.72+3.91", ""),
    ("panela", "panela e tampa", r"panelas?|cacarola|\bpots?\b|\bpans?\b|saucepan|cookware|pot lid",
     "", "", SEM),
    ("cozinha_amb", "cozinha", r"cozinha\w*|kitchen|cooking",
     "2681@47.44+6.17", "7074"),
    ("feira", "feira livre", r"feira( livre)?|barracas?|street market|farmers? market|open ?air market|flea market|bazaar",
     "", "", SEM),
    ("mercado", "supermercado", r"passando (as )?compras|check ?out (counter|lane|line)|super ?mercados?|mercad(o|inho|ao)|mercearia|hortifruti|corredor (de |do )?(loja|mercado)|gondola|super ?market\w*|grocer\w*|convenience store|store aisle",
     "", "6732 5778"),
    ("acougue_amb", "açougue", r"acougue\w*|balcao (de carne|refrigerado)|camara fria|butcher\w*( shop| counter)?|deli counter|meat (counter|shop|market)|cold room",
     "", "5778 7418"),
    ("shopping", "shopping", r"shopping( center)?\b(?! (cart|bag))|\bmall\b|galeria de lojas",
     "", "", SEM),
    ("loja", "loja", r"\blojas?\b|comercio|vitrine|\bshops?\b(?! ?(cart|bag|shutter))|\bstores?\b(?! shutter)|retail|boutique",
     "", "6732 6731 3231"),
    ("restaurante", "restaurante ou café cheio", r"restaurante\w*|lanchonete|\bbar\b|boteco|pizzaria|restaurants?|diner|cafeteria|canteen|\bpub\b|food court|coffee ?shop",
     "", "", SEM),
    ("sacola_papel", "sacola de papel", r"(sacola|saco|pacote) (de )?papel|paper bags?",
     "700 4347@0.06+2.04", ""),
    ("sacola_plastica", "sacola plástica", r"sacol\w*|saco plastico|(plastic|shopping|grocery) bags?|bags? .{0,8}plastic",
     "6977@0.03+2.99 3021@0+3.99 168@0.19+3.21", ""),
    ("presente", "presente sendo aberto", r"presentes?\b|embrulh\w*|papel de presente|\bgifts?\b|(unwrap\w*|open\w*) .{0,8}presents?|wrapping paper",
     "7200@0.27+4.91", ""),
    ("embalagem", "embalagem sendo aberta", r"embala\w*|pacote\w*|packag\w*|wrapper\w*|cellophane|crisp packet|chips? bag|unwrap\w*",
     "2138@0+3.8 1311 4347@0.06+3.57", ""),
    ("rasgar_papelao", "papelão rasgando", r"rasg\w* .{0,8}(papelao|caixa)|(rip|tear)\w* .{0,8}cardboard|cardboard (rip|tear)\w*",
     "360@0.03+1.8 1514 3202@0.21+2.99", ""),
    ("fita_adesiva", "fita adesiva", r"fita (adesiva|crepe|isolante|gomada)|durex|(packing|packaging|duct|masking|adhesive|shipping|sticky|scotch|sello) ?tape|tape (pull|rip|dispens)\w*",
     "4653@0.45+2.76 4075@1.36+2.53 2587@0.8+2.25", ""),
    ("caixa_papelao", "caixa de papelão", r"papelao|caix(a|as|ote|otes) (de )?(papelao|entrega|encomenda|mercadoria)|encomenda|abrindo (a )?caixa|cardboard|(delivery|shipping|moving) box(es)?|parcel|box (open|handl|drop|slid|clos)\w*|open\w* (a |the )?box|unbox\w*",
     "2822@0.11+3.39 2235@0.79+3.07 3201 2968", ""),
    ("impressora_nota", "nota fiscal impressa", r"nota fiscal|cupom|comanda|receipt|thermal printer",
     "2088@0.11+3.98 2087@3.38+3.9", ""),
    ("bip_leitor", "bip do leitor de código de barras", r"\bbips?\b|bipando|leitor|codigo de barras|scanner|scan\b|scanning|bar ?code",
     "", "", SEM),
    ("caixa_registradora", "caixa registradora", r"registradora|caixa abrindo|gaveta do caixa|cash (register|drawer|box)|cha ?ching|ka ?ching|cash ?till",
     "4035@1.41+4.41 2089@3.32+4.49", ""),
    ("dinheiro", "notas de dinheiro", r"dinheiro|cedulas?|contando notas|(paper )?money|bank ?notes?|(dollar|cash) bills?|count\w* (cash|bills)|\bcash\b",
     "5569@0.2+2.9", ""),
    ("moedas", "moedas", r"moedas?|troco|cofrinho|\bcoins?\b|loose change",
     "2390@0.29+1.8 1680 2389@0.32+1.99 2392@1.51+1.96 4716", ""),
    ("cartao", "maquininha de cartão", r"maquininha|maquina de cartao|cartao|\bpix\b|card (machine|reader|payment|terminal)|credit card|pos terminal",
     "", "", SEM),
    ("carrinho", "carrinho de compras", r"carrinho|(shopping|grocery|supermarket) (cart|trolley)|trolley|cart wheels?",
     "5777@35.6+7 5777@134.6+7", ""),
    ("porta_malas", "porta-malas", r"porta ?malas|mala do carro|tampa traseira|(car |suv )?(trunk|tailgate|boot) (open|clos|lid|slam|hatch)\w*|(open|clos)\w* .{0,8}(trunk|tailgate)|hatchback|car trunk",
     "5410@0.02+4 6135@0.41+1.8 5352@0.14+1.51 5401@0.39+1.2", ""),
    ("porta_carro", "porta de carro", r"porta (do |de )?carro|car door|vehicle door",
     "7451@1.75+1.1 22@1.3+0.9 5413@0.05+0.95 1200@0.09+1.1", ""),
    ("geladeira_porta", "porta de geladeira", r"(porta|abr\w*|fech\w*) .{0,8}(geladeira|freezer)|(fridge|refrigerator|freezer) .{0,8}(door|open|clos)\w*|(open|clos)\w* .{0,8}(fridge|refrigerator|freezer)",
     "425@3.2+1.6 3211", ""),
    ("geladeira", "motor de geladeira", r"geladeira\w*|freezer|refrigerador|fridge|refrigerat\w*|cooler hum",
     "", "7418 7417 6751 684"),
    ("portao", "portão ou porta de aço", r"portao|portoes|porta de (aco|enrolar|loja)|(metal|garage|iron|steel|big) gate|roller shutter|(store|shop|metal) shutter\w*|garage door",
     "6063@1.7+3.5 4242 6062@0.5+3", ""),
    ("elevador", "elevador", r"elevador|elevator",
     "6044@0.69+4.5 2480@0.11+4.78", ""),
    ("porta_automatica", "porta automática", r"porta (automatica|de correr|deslizante)|(automatic|sliding|slide) (glass )?doors?|doors? slid\w*",
     "3016 2076@0.78+2.4", ""),
    ("porta_vidro", "porta de vidro", r"porta (de )?(vidro|loja)|glass door|shop door|store door|patio door",
     "3016 563@3.29+1.79", ""),
    ("bater_porta", "batida na porta", r"bat(e|endo|ida|idas) (na|a) porta|toc ?toc|knock\w*",
     "6043@2.07+2.14 2162", ""),
    ("campainha", "campainha", r"sino da porta|campainha|door ?bell|entry chime|door chime",
     "6042@6.75+2.3 6042@16.6+3", ""),
    ("sino_balcao", "sineta de balcão", r"sinet\w*|sininho|sino (de|do) balcao|(counter|service|reception|desk|hotel|waiter) bell|\bding\b",
     "6829@0+2.86", ""),
    ("sino_igreja", "sino de igreja", r"sinos?\b|igreja|(church|temple|cathedral|tower) bells?\b|church|\bbells (ring|toll)\w*",
     "7409@23.95+8", "6079 7410"),
    ("gaveta", "gaveta", r"gavet\w*|drawers?",
     "2236@3.79+2.99 4091@0.98+1.8 5336", ""),
    ("armario", "porta de armário", r"armario\w*|cupboard|cabinet|closet|wardrobe",
     "5338@0.02+3.49 2829@0.57+3.03 3023 78@2.4+3.05", ""),
    ("porta", "porta", r"\bportas?\b|macaneta|doors?\b",
     "677 676 7027@4.57+2.76 76@2.15+1.83 1958@0+2.4", ""),
    ("interruptor", "interruptor de luz", r"interruptor|acend\w* (a )?luz|light ?switch|switch (on|off|click)",
     "6535@2.2+0.5", ""),
    ("chave_impacto", "chave pneumática na roda", r"chave (na|de) roda|chave pneumatica|borracharia|troc\w* (de )?pneu|impact wrench|pneumatic wrench|air wrench|lug nuts?|wheel nuts?|tire change",
     "2944@0.1+3.2", ""),
    ("chaves", "chaves", r"\bchaves?\b(?! (de fenda|catraca|inglesa))|chaveiro|fechadura|\bkeys?\b(?!board|pad)|keychain|\block(ing)?\b|unlock\w*",
     "5158@0.51+2.94 4349@1.3+2.06 1314@0.17+1.8", ""),
    ("passos_folhas", "passos em folhas secas", r"(pis\w*|passos?|andando|caminhando) .{0,12}folhas?|(foot ?steps?|walk\w*|steps?) .{0,10}(leaves|leaf)|leaves .{0,10}(foot ?steps?|walk\w*)",
     "2938@0.68+6.1 2937@6.5+5 2939@1.27+6.56", "2938 2937"),
    ("passos_terra", "passos na terra", r"(pis\w*|passos?|andando|caminhando) .{0,12}(terra|cascalho|brita|barro|mato|grama|areia)|(foot ?steps?|walk\w*|steps?) .{0,12}(dirt|gravel|grass|mud|ground|soil)|(dirt|gravel|grass) .{0,10}(foot ?steps?|walk\w*)",
     "3758@12+5", ""),
    ("chinelo", "chinelo andando", r"chinelo\w*|havaianas?|flip ?flops?|sandals?|slippers?",
     "7485@0.34+6.46 7486@0.48+5.43", ""),
    ("passos", "passos", r"passos?\b|pisad\w*|andando|caminh\w*|foot ?steps?|walking|walks?\b|high heels",
     "2974@0.11+4.29 851@8+4 2973@1.69+4.28", ""),
    ("corrida", "pessoa correndo", r"corrida|correndo|jogging|\brunn(ing|er)\b(?! (water|tap|faucet))",
     "2099@0+5.95 2972@8+4", ""),
    ("betoneira", "betoneira", r"betoneira|(concrete|cement) mixer",
     "", "", SEM),
    ("escavadeira", "máquina de obra", r"escavadeira|retroescavadeira|trator de obra|excavator|bulldozer|backhoe|heavy machinery",
     "6120@2.22+8", "6120"),
    ("britadeira", "britadeira", r"britadeira|jack ?hammer|pneumatic drill",
     "1896@2.26+8 543@0.66+8", "1896 543"),
    ("furadeira", "furadeira", r"furad\w*|\bdrill\w*",
     "5568@0.63+6 6749@0.92+6 544", ""),
    ("parafusadeira", "parafusadeira", r"parafus\w*|chave de fenda|(electric |power |cordless )?screw ?driver|impact driver",
     "6748 2383@2.54+5", ""),
    ("catraca", "chave catraca", r"catraca|chave (de roda|inglesa|de boca)|soquete|ratchet|wrench|spanner|lug nut",
     "5746@0.61+3.02", ""),
    ("martelo", "martelo no prego", r"martel\w*|marreta|\bpregos?\b|pregando|hammer\w*|\bnail(s|ing)?\b(?! (polish|salon|clip|file))",
     "5635 5567 4759@0.71+3.53 542@0.83+2.51", ""),
    ("serra", "serra elétrica", r"\bserr(a|as|ando|ote)\b|marcenaria|(circular |wood |table |hand |miter |jig ?|electric )saw\w*|\bsaw(ing)?\b|carpent\w*|woodwork\w*",
     "3067@1.3+7 540@13.15+7 3300@4.42+7 5622@3.55+7", ""),
    ("lixa", "lixa na madeira", r"\blix(a|ando|adeira)\b|sand ?paper|sanding|sander",
     "3070@2.47+6", ""),
    ("solda", "solda", r"\bsold(a|ando|ador)\b|weld\w*",
     "6778@3.05+6 3052@5.08+6", ""),
    ("compressor", "compressor de ar", r"compressor|calibra\w*|ar comprimido|air compressor|compressed air|tire (inflat|pump)\w*",
     "1582", ""),
    ("trena", "trena", r"\btrena\b|fita metrica|tape measure\w*|measuring tape",
     "5636@1.74+3.76", ""),
    ("tijolo", "tijolo", r"tijolos?|\bbricks?\b|masonry",
     "5566", ""),
    ("pa", "pá na terra", r"\bpa\b (de|na|com)|cavando|enxada|shovel\w*|digging|spade",
     "5637@0.66+4.38 6503@0.79+3.73", ""),
    ("ferramentas", "caixa de ferramentas", r"ferramentas?|oficina|mecanico|tool ?box|\btools?\b|garage (work|tool)\w*|workshop|mechanic",
     "6973@0.02+2.54 3447@2.06+3.69", ""),
    ("obra", "obra", r"\bobras?\b|construcao|reforma|pedreiro|construction|building site",
     "7336@27.46+7.8 3622@33+7.54", "7336 3622 1175 6724"),
    ("carga", "galpão de carga", r"galpao|estoque|deposito|carga e descarga|pallets?|warehouse|loading dock|forklift",
     "", "", SEM),
    ("buzina", "buzina de carro", r"buzin\w*|\bhorns?\b|honk\w*",
     "7455", ""),
    ("moto_partida", "moto dando partida", r"(moto|motocicleta|scooter) .{0,10}(lig\w*|partida|dando)|(ligando|partida) (a |da )?moto|(motorcycle|motorbike|scooter|moped) .{0,10}(start|kick|ignition)\w*",
     "756@0.15+5.28 3880@0.14+7.84 5738@3.16+7.43", ""),
    ("moto", "moto passando", r"\bmotos?\b|motoboy|motoqueiro|motocicleta|entregador|delivery de moto|motor ?cycles?|motor ?bikes?|scooter|moped|vespa",
     "754@5.22+7.66 5334@7.5+7.99 755@0.16+6.73", ""),
    ("bicicleta", "bicicleta", r"biciclet\w*|\bbike\b|bicycle|cycling",
     "2806@4.59+7 3965@18.32+7 2805@15.35+7", "2805"),
    ("carro_partida", "carro dando partida", r"motor (ligando|dando partida)|ligando (o )?motor|(carro|veiculo) .{0,10}(lig\w*|partida)|(ligando|partida) (o |do )?(carro|motor)|(car|vehicle) (engine )?(start|ignition)\w*|engine start\w*",
     "5493@0.24+6.05 5750@10.23+6.92 4081@1.45+5.67", ""),
    ("estacionamento", "estacionamento", r"estacionamento|garagem|parking (lot|garage)|car park",
     "", "2907"),
    ("skate", "skate", r"skate\w*|skateboard\w*",
     "5150@1+6 5149@4+4", ""),
    ("carro_passando", "carro passando", r"(?!car wash)(carro\w*|veiculo\w*)|\bcars?\b .{0,10}(pass|by|driv)\w*|pass ?by|drive ?by|\bcars?\b(?! wash)|vehicles?",
     "5270 5269@11.72+6.83 2835@6.53+7.99 3520@0.8+7.84", ""),
    ("caminhao", "caminhão", r"caminhao|caminhoes|\btrucks?\b|lorry",
     "1855@7.21+7.03", ""),
    ("onibus", "ônibus", r"onibus|\bbus\b|coach interior",
     "5779@45.05+8", "5779 4639"),
    ("trem", "trem", r"\btrem\b|metro\b|\btrains?\b|subway|railway",
     "5781@12.86+7.04 119@18.48+6.29", "3321 119"),
    ("aviao", "avião", r"aviao|aeronave|airplane|aircraft|\bjet\b|\bplane\b",
     "6166@22.71+7.29", "1130 5982 4273"),
    ("rua", "rua com trânsito", r"\bruas?\b|transito|trafego|avenida|estrada|cidade|centro da cidade|calcada|traffic|streets?\b|avenue|\broads?\b|highway|city|urban|downtown|sidewalk",
     "7462@7.29+7.9 704@19.11+6.51", "6725 5"),
    ("trovao", "trovão", r"trov\w*|tempestade|relampago|thunder\w*|storm|lightning",
     "2923@0.06+6.49 5415@0.46+7.25", "3595 3906"),
    ("pingos", "água pingando", r"ping(o|os|ando)|gotas?|gotej\w*|\bdrip\w*|water drops?|droplets?",
     "6679 2895@0.86+4.87", ""),
    ("chuva_janela", "chuva na janela", r"chuva .{0,8}(janela|vidro)|rain .{0,12}(window|glass|windshield)|(window|glass) rain",
     "6537@12.5+8 7420@2.61+8", "6537 7420"),
    ("chuva", "chuva", r"chuv\w*|\brain\w*|drizzle",
     "1516@3.94+8 515@0.93+8 871@1.03+8", "515 516 3212 3904"),
    ("torneira", "torneira", r"torneira|\bpia\b|faucet|\btap\b (water|run|open)\w*|\btap\b|kitchen sink|\bsink\b|running water|water running",
     "422@7.76+7 2682@6.42+7 74@23+7", ""),
    ("lavar_maos", "mãos sendo lavadas", r"maos? (sendo )?lav\w*|lav\w* (a )?mao|lav\w* (as )?maos|sabonete|wash\w* hands?|hand ?wash\w*|soap",
     "2683@0+4.8", ""),
    ("chuveiro", "chuveiro", r"chuveiro|\bbanho\b|shower\w*",
     "3529@9.62+8 873@2.6+8 905@10.66+8", "905 3529"),
    ("descarga", "descarga", r"descarga|vaso sanitario|toilet|flush\w*",
     "3530@0.26+7 2143@0.12+7", ""),
    ("piscina", "piscina", r"piscina|mergulh\w*|swimming|\bpool\b|dive|diving",
     "", "1936"),
    ("fonte", "fonte de água", r"\bfonte\b|chafariz|fountain",
     "1326@16.23+8", "1326 1328"),
    ("mar", "ondas do mar", r"\bmar\b|praia|\bondas?\b|litoral|ocean|\bsea\b|\bsea ?(side|shore)\b|beach|surf\b|(ocean|sea|beach) waves?|waves?\b",
     "1429@1+6.85 396 5295", "555 5683 1794 5512 2378"),
    ("rio", "água corrente de rio", r"\brios?\b|riacho|cachoeira|corrego|correnteza|\brivers?\b|creek|stream\b|brook|waterfall",
     "437@20.33+8 2380@6.57+8 1492@9.5+8", "437 440 439 2380"),
    ("splash", "respingo de água", r"respingo\w*|\bsplash\w*|agua espirr\w*|jogando agua",
     "2144@0.11+2.95 5614@0.23+1.97", ""),
    ("galo", "galo cantando", r"\bgalos?\b|rooster|cockerel",
     "6820@0.47+1.96", ""),
    ("galinha", "galinhas", r"galinh\w*|pintinh\w*|chickens?\b|\bhens?\b|poultry",
     "6818@0.03+5.26", "1408"),
    ("passaros", "passarinhos", r"passar(o|os|inho|inhos)\b|canto de aves|\bbirds?\b|birdsong|chirp\w*",
     "6773@14.03+5.43 6785@23.41+5.54", "4207 5792 975"),
    ("grilos", "grilos à noite", r"grilos?|cigarra\w*|crickets?|cicadas?",
     "5678@2.05+8 3171@37.88+8", "3171 1343 243"),
    ("noite", "noite calma", r"noite|madrugada|\bnight\b",
     "", "3171 1343 243"),
    ("abelha", "abelhas", r"abelh\w*|\bmel\b|\bbees?\b|honey",
     "6026@19.82+8", "6026"),
    ("cachorro", "cachorro latindo", r"cachorr\w*|\bcao\b|\bcaes\b|latid\w*|latindo|pet ?shop|\bdogs?\b|bark\w*|pupp(y|ies)",
     "3368 7214@0.21+2.58", ""),
    ("gato", "gato miando", r"\bgat(o|os|inho)\b|miando|miado|\bcats?\b|meow\w*|kitten",
     "6828 5371 5370@0.33+3.32", ""),
    ("vaca", "vaca mugindo", r"\bvacas?\b|\bboi(s|ada)?\b|\bgado\b|\bcows?\b|cattle|\bmoo\b",
     "1162@15.9+1.29", ""),
    ("porco", "porco", r"\bporcos?\b|leitao|\bpigs?\b|snort\w*",
     "6817 4308", ""),
    ("cavalo", "cavalo andando", r"\bcaval(o|os|gada)\b|horses?\b|hoove?s",
     "1588@1.09+6.86", ""),
    ("vento", "vento nas folhas", r"\bventos?\b|ventania|brisa|\bwind\b|breeze|folhas balanc\w*|(leaves|trees) rustl\w*|rustl\w* (leaves|trees)",
     "3441@1.87+8 1391@22+8", "1391 4307 2597 5198"),
    ("fazenda", "fazenda", r"fazenda|\bsitio\b|\broca\b|farm\b|barn|countryside",
     "", "1408 2433"),
    ("bairro", "bairro residencial", r"bairro|vizinhanca|quintal|condominio|neighbou?rhood|suburb\w*|residential|back ?yard",
     "", "5523 3159"),
    ("bola", "bola", r"\bbolas?\b|futebol|basquete|\bball\b|soccer|football|basketball",
     "1918@0+2.95 1266 1917@0+3.89", ""),
    ("estadio", "torcida", r"torcida|estadio|\bgol\b|crowd cheer\w*|stadium|cheering",
     "", "", SEM),
    ("palmas", "palmas", r"palmas|aplau\w*|applau\w*|clapp\w*",
     "3115@16.64+6 5774@0.79+6", "3115"),
    ("festa", "festa", r"festa|aniversario|party|birthday",
     "", "", SEM),
    ("confete", "confete", r"confet\w*|serpentina|lanca confete|party popper|streamers?",
     "", "", SEM),
    ("balao", "balão", r"bal(ao|oes)|bexiga|balloons?",
     "", "", SEM),
    ("celular_vibra", "celular vibrando", r"(celular|telefone) .{0,8}vibr\w*|vibracall|(phone|cell ?phone|smartphone) .{0,8}vibrat\w*|vibrat\w* .{0,8}(phone|cell)",
     "3173", ""),
    ("notificacao", "notificação de celular", r"mensagem (no|do|de) (celular|zap\w*)|notific\w*|whats ?app|mensagem chegando|(message|text) (tone|alert|received|ping)|notification|phone (ping|alert|ding)|sms",
     "5670", ""),
    ("telefone", "telefone tocando", r"telefon\w*|(phone|telephone) (ring|call)\w*|telephone|ring ?tone|\bphones?\b ring\w*",
     "3994@0+3.99 1889@0.26+2.98 3991@0.04+3.97", ""),
    ("celular_toque", "dedo na tela do celular", r"(tocando|dedo|digitando|toque) .{0,12}(tela|celular)|(phone|screen|smartphone) (tap|swip|touch|typ)\w*|(tap|swip|touch|typ)\w* .{0,10}(phone|screen|smartphone)",
     "", "", SEM),
    ("maquina_escrever", "máquina de escrever", r"maquina de escrever|datilograf\w*|typewriter",
     "6435@0.18+5.98", "5944"),
    ("teclado", "teclado de computador", r"teclad\w*|digitando|digitacao|notebook|keyboard|typing|laptop",
     "5620@0.69+4.65 2588@0.29+4.23 502@0.13+5.93", "502 5620"),
    ("mouse", "clique de mouse", r"clique (do|de) mouse|mouse click|computer mouse",
     "", "", SEM),
    ("impressora", "impressora", r"impressora|xerox|printer|photocopier|copier",
     "", "", SEM),
    ("camera", "clique de câmera", r"(camera|foto\w*|obturador) .{0,12}(clique|disparo|tirando)|tirando foto\w*|fotograf\w*|obturador|camera(?! roll)|(camera|photo) shutter|shutter (click|release|sound)|photo\w*",
     "5199 1994@0+1.92 4829", ""),
    ("despertador", "despertador", r"despertador|alarm clock|alarme",
     "3172@0+4.93", ""),
    ("relogio", "relógio", r"relogio\w*|tique ?taque|clocks?\b|tick(ing)?\b|\bwatch(es)? tick",
     "5996@0+4.77 7160@0+3.6", "6041"),
    ("maquina_cabelo", "máquina de cortar cabelo", r"maquina no cabelo|maquina (de )?(cortar )?(cabelo|barba|barbear)|maquininha de cabelo|barbeador|aparador|(hair|beard) (clippers?|trimmers?)|clippers?|electric (razor|shaver)|trimmer|shaver",
     "7179@15.43+7 2142@4.42+7 7108@0.33+7", "4196 1565"),
    ("tesoura", "tesoura", r"tesoura\w*|cort\w* (o )?cabelo|scissors?|hair ?cut\w*|snip\w*",
     "7178@0.33+3.33", ""),
    ("navalha", "navalha", r"navalha|barbear|straight razor|razor|shaving",
     "", "", SEM),
    ("barbearia", "barbearia", r"barbearia|barbeiro|barber\w*",
     "7179@15.43+7 7178@0.33+3.33", "4196 1565"),
    ("secador", "secador de cabelo", r"secador|salao de beleza|cabeleireir\w*|(hair|blow) ?dr(y|i)er|hair ?dry\w*",
     "7175@3.36+7", ""),
    ("escova_cabelo", "escova no cabelo", r"escov\w* .{0,6}cabelo|pente\w*|hair ?brush\w*|brush\w* hair|comb(ing)?\b",
     "", "", SEM),
    ("aerosol", "spray aerossol", r"aeros?sol|spray (de )?(cabelo|tinta|desodorante)|laque|aerosol|hair ?spray|spray (can|paint)|deodorant",
     "4074@0.33+2.93 904@0.86+2.43 3527", ""),
    ("borrifador", "borrifador", r"borrif\w*|perfume|spray\w*|squirt bottle",
     "4077@0.29+2.42 7176", ""),
    ("cadeira_barbeiro", "cadeira de barbeiro", r"cadeira (de|do) barbeiro|barber chair",
     "7174@0.98+4.8", ""),
    ("creme", "creme na mão", r"creme|shampoo|hidratante|hand cream|lotion|pump dispenser|moisturi[sz]er",
     "", "", SEM),
    ("vassoura", "vassoura no chão", r"vassour\w*|varr\w*|broom|sweep\w*",
     "7126@0+5", ""),
    ("aspirador", "aspirador de pó", r"aspirador|vacuum\w*|hoover",
     "5798@3.74+7 5795@21.8+7", "5795"),
    ("esponja", "esponja esfregando", r"esponja|esfreg\w*|sponge|scrub\w*",
     "2986@0.21+4.2 2985@1.93+5.41", ""),
    ("pano", "pano limpando", r"\bpano\b|flanela|limp(ando|eza|ar)\w*|wip(e|ing)\b|cleaning|\bcloth\b",
     "2983@0+3.84", ""),
    ("rasgar_tecido", "tecido rasgando", r"rasg\w* .{0,8}(tecido|pano|roupa)|(fabric|cloth\w*) (rip|tear)\w*|(rip|tear)\w* .{0,6}(fabric|cloth\w*)",
     "6720@0.01+2.98", ""),
    ("ziper", "zíper", r"zipers?|fecho ecler|zip(per|ping|pers)?\b",
     "251@0.56+2.12 1960 5643@1.74+2.78", ""),
    ("velcro", "velcro", r"velcro",
     "1585 5529@0+1.2", ""),
    ("costura", "máquina de costura", r"costur\w*|maquina de costura|sew\w*",
     "6125@5.26+6 4658@15.02+6", "4658"),
    ("cortina", "cortina", r"cortin\w*|persiana|curtains?|blinds?",
     "2997@0.37+2.4", ""),
    ("cadeira", "cadeira arrastando", r"cadeiras?|chairs?",
     "2161@4.5+1.9", ""),
    ("tecido", "tecido e roupa", r"tecidos?|roupas?|camis\w*|toalha|lencol|provador|fabric|cloth(es|ing)?|garment|shirt|towel|apparel",
     "7372 7373 2828", ""),
    ("quadro_branco", "caneta no quadro branco", r"quadro branco|lousa|marcador|white ?board|marker",
     "7121@4.61+4.72 1951", ""),
    ("escrever", "caneta no papel", r"escrev\w*|canetas?|lapis|assinando|assinatura|writing|\bpens?\b|pencils?|signature|signing",
     "4166@0.69+4.28 4165@0.03+3.27", ""),
    ("folhear", "página virando", r"folhe\w*|pagin\w*|livros?|revista\w*|cardapio|catalogo|encarte|page (turn|flip)\w*|(turn|flip)\w* .{0,8}pages?|\bbooks?\b|magazine|\bpages?\b|menu",
     "1253@0.22+2.31 4193 3711 2128", ""),
    ("rasgar_papel", "papel rasgando", r"rasg\w* .{0,8}papel|(paper|page) (rip|tear)\w*|(rip|tear)\w* .{0,6}paper",
     "1255 393 2093", ""),
    ("papel", "papel", r"\bpape(l|is)\b|jornal|panfleto|\bpaper\w*|newspaper|flyer|leaflet",
     "2590@0.45+3.38 5621@0.46+3.63 2094", ""),
    ("raspadinha", "raspadinha", r"raspad\w*|scratch ?card",
     "7387", ""),
    ("baralho", "baralho", r"baralho|\bcartas\b|playing cards|shuffl\w* cards|cards shuffl\w*|deck of cards",
     "1296", ""),
    ("vidro_quebra", "vidro quebrando", r"(vidro|copo|garrafa) .{0,8}quebr\w*|quebr\w* .{0,8}(vidro|copo|garrafa)|glass (break|smash|shatter|crash)\w*|(break|smash|shatter)\w* .{0,6}glass",
     "1422 505@0.08+1.82", ""),
    ("halter", "pesos de academia", r"academia|halter\w*|anilha\w*|musculacao|\bgym\b|dumbbells?|barbell|weights?\b|weight ?lifting",
     "1381@0+1.82 2344@0+1.8", ""),
    ("coracao", "batimento do coração", r"coracao|batiment\w*|heart ?beat\w*|\bheart\b",
     "1148@13.88+6", "1148"),
    ("beijo", "beijo", r"beij\w*|kiss\w*",
     "", "", SEM),
    ("bebe", "bebê", r"\bbebes?\b|\bbaby\b|infant|newborn",
     "395 3180@0.21+3.76", ""),
    ("brinquedo", "brinquedo", r"brinqued\w*|\btoys?\b",
     "959", ""),
    ("comprimidos", "comprimidos no frasco", r"comprimido\w*|remedio\w*|farmacia|\bpills?\b|medicine|pharmacy|tablets? bottle",
     "4195@1.39+4.49", ""),
    ("mala", "mala ou maleta", r"\bmalas?\b|maleta|suitcase|briefcase|luggage",
     "2177@2.49+2.4", ""),
    ("bolsa", "bolsa", r"\bbolsas?\b|mochila|hand ?bag|purse|back ?pack",
     "3437@0.17+3.13 3438@0.06+3.35", ""),
    ("trator", "trator", r"trator\w*|tractor",
     "1165@17.85+8 5931@4.74+8", "1165"),
    ("cortador_grama", "cortador de grama", r"(cort\w*|apar\w*) .{0,6}grama|rocadeira|lawn ?mower|mowing|brush ?cutter|weed ?(eater|whacker)",
     "6961@3.5+8 4744@14.78+8", "6961"),
    ("ventilador", "ventilador", r"ventilador|exaustor|ar condicionado|\bfans?\b|air condition\w*|\bhvac\b",
     "685@7.22+8", "685"),
    ("escritorio", "escritório", r"escritorio|recepcao|\boffice\b|reception|waiting room",
     "", "1468 1469 3139"),
    ("pop", "estalinho", r"\bpop\b|estalinho|bubble pop",
     "5474", ""),
)


@functools.lru_cache(maxsize=1)
def _compilada() -> tuple:
    return tuple({"i": i, "chave": t[0], "nome": t[1], "re": re.compile(rf"\b(?:{t[2]})(?![a-z0-9])"), "pontual": _gravacoes(t[3]),
                  "ambiente": _gravacoes(t[4]), "sem": len(t) > 5} for i, t in enumerate(TABELA))


def _gravacoes(s: str) -> tuple:
    """'81 2681@46.7+5.5' -> ((81, None), (2681, (46.7, 5.5)))."""
    out = []
    for x in s.split():
        i, _, corte = x.partition("@")
        out.append((int(i), tuple(float(v) for v in corte.split("+")) if corte else None))
    return tuple(out)


def _achar(t: str) -> list[tuple[dict, list[tuple[int, int]]]]:
    out = []
    for c in _compilada():
        vaos = [m.span() for m in c["re"].finditer(t) if m.end() > m.start()]
        if vaos:
            out.append((c, vaos))
    return out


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


def do_texto(texto: str | None, ingles: bool = True, papel: str | None = None) -> tuple[dict, list[str]] | None:
    """(conceito, palavras que ele não explica) do texto de UM campo, ou None.

    A cabeça do pedido precisa ser coisa conhecida: em inglês é a última coisa antes da preposição ("beach umbrella" é
    guarda-sol, não praia; "wind in the trees" é vento), em português a primeira ("cachorro na praia"). Com `papel`, o conceito que tem gravação para ele passa na frente ("porta da
    loja" num pontual é a porta; "loja" é lugar)."""
    t = " ".join(re.sub(r"[^a-z0-9]+", " ", RV.sem_acento(texto or "")).split())
    achados = _achar(t)
    if not achados:
        return None
    nucleo = _nucleo(t)
    vaos = [v for _, vs in achados for v in vs]
    corte = _RE_LIGACAO.search(t) if ingles else None
    coisas = [n for n in nucleo if not n[3] and n[0] not in COMPANHIA]
    if corte and any(n[2] <= corte.start() for n in coisas):
        coisas = [n for n in coisas if n[2] <= corte.start()]
    if coisas:
        cab = coisas[-1] if ingles else coisas[0]
        if not any(a <= cab[1] and cab[2] <= b for a, b in vaos):
            return None
    c, vs = next((x for x in achados if papel and (x[0]["sem"] or x[0][papel])), achados[0])
    return c, [n[0] for n in nucleo if not n[3] and n[0] not in COMPANHIA and not any(a <= n[1] and n[2] <= b for a, b in vs)]


def do_pedido(pedido: dict, papel: str | None = None) -> tuple[dict, list[str]] | None:
    """O conceito mais específico entre a `busca` (inglês) e a `desc` (português), de preferência com gravação para o papel."""
    papel = papel or pedido.get("papel")
    busca, desc = pedido.get("busca"), pedido.get("desc")
    r = [x for x in (do_texto(busca, True, papel), do_texto(desc, False, papel) if desc != busca else None) if x]
    return min(r, key=lambda x: (not (x[0]["sem"] or not papel or x[0][papel]), x[0]["i"])) if r else None


def por_chave(chave: str) -> dict | None:
    return next((c for c in _compilada() if c["chave"] == chave), None)


def ids() -> set[int]:
    return {i for c in _compilada() for p in ("pontual", "ambiente") for i, _ in c[p]}
