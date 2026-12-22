"""O som pedido é o som DAQUELA coisa, ou nenhum (22/12).

O que estava errado: quando nenhuma gravação tinha todas as palavras do pedido, a busca aceitava qualquer uma delas. No filme
do supermercado, "supermarket ambience" virou «Dystopia – Ambience & Drone» só por causa de "ambience"; "shopping cart" virou
cartucho de videogame; "scanner beep", criatura robótica.

As regras, todas determinísticas e só sobre o NOME da gravação e o TÍTULO da biblioteca (o nome do fabricante não conta:
"Mechanical Wave - Toys" não é onda do mar):
- `peso(termo)`: palavra genérica (ambience, room, loop, sound, stereo...) vale 0 e nunca sustenta um resultado; qualidade
  (soft, large, outside...) vale pouco; a coisa e a ação valem 1.
- `cobertura(...)`: quanto do que importa no pedido aparece no nome. Pedido com uma ou duas palavras que importam exige
  todas; com três ou mais, pode faltar só a ação que é o próprio som da coisa (o "flowing" de "creek water flowing"), nunca uma
  coisa nem outra ação: "water pouring into glass" não vira cereal caindo na tigela de vidro. Pedido só com genéricas não acha nada.
- `tema_errado(...)`: gore, criatura, terror, drone, ficção científica, videogame, arma, resposta de impulso, som desenhado e
  sintetizado ficam de fora ("sword" fora, "knife sharpening" dentro). Whoosh, instrumento e afins só entram se o pedido os
  chama pelo nome.
- `parece_lugar(...)`: quem pede "kitchen ambience" quer o lugar; uma faca sendo afiada na cozinha não serve.
"""
from __future__ import annotations

import re
import unicodedata

COBERTURA_MIN = 0.6
QUALIDADE = 0.25

# não dizem QUE som é: sozinhas não acham nada, e também não derrubam quem não as tem no nome
GENERICAS = frozenset("""
ambience ambiences ambient ambiente ambiencia atmos atmosphere atmospheres atmosfera amb bg background fundo room tone roomtone tom sala
loop loops loopable looping sound sounds som sons ruido noise noises barulho audio sfx fx effect effects efeito efeitos foley
recording gravacao stereo estereo mono binaural xy ortf ms wide mix take real natural nature natureza general geral generic various
short long curto longa longo single multiple series version perspective close far distant near perto longe distante day daytime dia
the a an of on in at to and or with from by for into onto de da do das dos na no nas nos em um uma e com para por o as os ao
hd high low mid scene cena video film filme brazil brazilian brasil brasileiro brasileira local
""".split())
# dizem COMO é: ajudam a ordenar, não decidem
QUALIDADES = frozenset("""
soft gentle light suave leve fraco fraca loud heavy strong forte hard big large grande small little pequeno pequena tiny medium slow fast quick
lento rapido rapida quiet calm calmo calma busy movimentada movimentado empty vazio warm cold hot cabin quente frio fria fresh fresco fresca old new
velho novo antique vintage modern moderno nice clean crisp crispy crunchy juicy suculenta suculento dry wet seco seca secas molhado
exterior interior ext int inside outside outdoor outdoors indoor indoors dentro fora afternoon tarde evening morning manha
hand hands mao maos person people pessoa pessoas family familia home house casa thick thin grosso fino whole piece pieces pedaco
vazia movimentada cheio cheia dawn dusk electric eletrico eletrica start stop inicio fim up down happy alegre professional
""".split())
# ações (já na raiz de `raiz`): num pedido longo, uma pode faltar no nome da gravação
ACOES = frozenset("""
open clos pour cut chop slic drop hit pass flow run walk sizzl crackl driv fly turn start stop mov shak rattl rub scrap roll slid fall ring beep buzz
hum click slam bark chirp sing blow rustl handl grab tak pick put plac push pull press splash drip bubbl boil fry stir mix grind crush crunch break
tear rip fold wrap unwrap clink clank jingl bounc kick throw catch wash clean wip sweep scrub spray cook grill burn whistl honk rev idl accelerat
approach away flip shuffl type writ draw sharpen saw drill hammer sand paint knock lock unlock squeak creak count print work crawl swing
""".split())
# lugar x objeto: "ambience" no pedido quer o lugar
LUGAR = frozenset("ambience ambient ambiente ambiencia atmos* amb atmosphere atmosfera background roomtone".split())
_RE_LUGAR = re.compile(r"\b(amb|ambi?ence|ambiences|ambient|atmos\w*|room ?tones?|rt|ext|int|exterior|interior|day(time)?|night|noon|morning|street|city|"
                       r"town|village|traffic|forest|park|store|shop)\b|\bamb[a-z]{3,5}\b", re.I)

# tema que não é da vida real do comércio: fora sempre
_RE_TEMA = re.compile(
    r"\b(gore|gorification|blood\w*|bloodbath|creatures?|monsters?|zomb\w*|undead|demon\w*|devil\w*|ghosts?|witch\w*|spirits?|horror\w*|scary|creepy|"
    r"haunt\w*|nightmare\w*|sinister|eerie|dread|doom|torture\w*|morgue|corpse\w*|carcass|infected|stabs?|slime|mutation|dystopia\w*|apocalyp\w*|"
    r"sci ?fi|sci|futuristic|retrofuturistic|spaceships?|spacecraft|space ?station|aliens?|robot\w*|robobiotics|android|cyborg|cyber\w*|mech|mecha|"
    r"lasers?|blasters?|plasma|steampunk|portals?|dimension\w*|surreal|dreamscapes?|unearthy|supernatural|"
    r"magic\w*|spells?|sorcery|elemental|dragons?|orcs?|dinosaurs?|dungeon|medieval|fantasy|warrior|armou?r|swords?|melee|archery|arrows?|"
    r"weapons?|firearms?|guns?|gunshots?|rifles?|pistols?|shotguns?|ammo|firing|bullets?|cannons?|grenades?|tanks?|military|soldiers?|combat|battle\w*|wars?|"
    r"punch(es)?|fight\w*|slingshot|gaming|video ?games?|retro (?:computer|collect|impact|beep|coin|laser|jump|power|video|games?|8)\w*|teleport\w*|level ?up|puzzle|user interface|ui|power ?ups?|arcade|8 ?bit|snes|nes|sega|cartridges?|"
    r"designed|sound design|dsgn\w*|synth\w*|sinematic|cinematic\w*|trailers?|tension|risers?|braams?|stingers?|sub ?drops?|glitch\w*|drones?|"
    r"dystopian|impulse|impulses|ir pack|convolution|processed|reversed?|granular|vocoder|bpm|emf|electromagnetic|contact ?mic|"
    r"cartoons?|slapstick|boing|farts?|winds project|burps?|vomit|puke|pee|spit|comedy|walla)\b", re.I)
# contexto legítimo em que a palavra acima não é o tema
_RE_TEMA_OK = re.compile(r"\b(?:nail|spray|heat|glue|staple|price|label|water) guns?\b|\b(?:water|gas|fish|toilet) tanks?\b|\bboard games?\b|\btank lid\b", re.I)
# só entram quando o pedido chama pelo nome (a mesma família)
_SO_SE_PEDIR = (
    re.compile(r"\b(whoosh\w*|woosh\w*|swoosh\w*|swish\w*|swipes?|transitions?)\b", re.I),
    re.compile(r"\b(guitars?|zither|cymbals?|pianos?|violin|marimba|xylophone|flute|gongs?|saxophone|kalimba|percussion|drums?)\b", re.I),
    re.compile(r"\b(underwater|hydrophones?|submerged|unfathomed)\b", re.I),
    re.compile(r"\b(break\w*|broken|smash\w*|shatter\w*|crash\w*|destroy\w*|quebra\w*)\b", re.I),
    re.compile(r"\b(explosions?|explosive|demolition)\b", re.I),
    re.compile(r"\b(dry ice|electric(al)? interference|radio static)\b", re.I),
)


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


# o acento muda a palavra: cada uma vira um termo próprio antes de os acentos caírem ("maçã" não é "maca")
_DISTINTAS = {"maçã": "macafruta", "maçãs": "macafruta", "chá": "chabebida", "chás": "chabebida", "chã": "chacarne", "cocô": "cocobicho", "metrô": "metrotrem",
              "pá": "paferramenta", "pás": "paferramenta", "bebê": "bebenenem", "bebês": "bebenenem", "bebé": "bebenenem", "sabiá": "sabiapassaro", "louça": "loucaprato",
              "louças": "loucaprato", "avó": "vovo", "avô": "vovo", "roça": "rocasitio", "forró": "forrodanca", "caça": "cacabicho", "forças": "forcas", "calça": "calcaroupa",
              "calças": "calcaroupa", "praça": "pracalugar", "laço": "lacofita", "coça": "cocar", "caçá": "cacabicho"}
# o gênero também: "o caixa" é a registradora (ou quem atende), "a caixa" é a de papelão
_GENERO = re.compile(r"\b(o|do|no|ao|pelo|um|dum|num|meu|seu|nosso|este|esse|deste|desse|neste|nesse) (caixa|grama)\b(?! (?:de|d) )")
_MASCULINO = {"caixa": "caixaregistro", "grama": "gramapeso"}
_PORTUGUES = frozenset("de da das dos na nas nos com em sendo uma ao aos pra para pelo pela".split())


def distinguir(s: str) -> str:
    """Texto em português sem acento, menos nas palavras em que o acento é a diferença."""
    s = unicodedata.normalize("NFC", s or "").lower()
    s = sem_acento(re.sub(r"[^\W\d_]+", lambda m: _DISTINTAS.get(m.group(0), m.group(0)), s))
    return _GENERO.sub(lambda m: f"{m.group(1)} {_MASCULINO[m.group(2)]}", s)


def portugues(s: str) -> bool:
    """O texto está em português? Acento ou preposição nossa entregam."""
    return sem_acento(s) != (s or "").lower() or bool(_PORTUGUES & set(re.findall(r"[a-z]+", (s or "").lower())))


def titulo_biblioteca(bib: str | None) -> str:
    """'Fabricante - Título' -> 'Título' (sem o separador, o texto todo é o título)."""
    p = re.split(r"\s[-–—]+\s*", bib or "", maxsplit=1)
    return p[1] if len(p) > 1 else p[0]


def separar(t: str) -> str:
    """'FireCracklingInAWoodstove_02' -> 'Fire Crackling In A Woodstove 02' (a busca enxerga as palavras coladas)."""
    t = re.sub(r"[^0-9A-Za-zÀ-ÿ]+", " ", t or "")
    t = re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", t)
    t = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z]{2,})", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def texto(r: dict) -> str:
    """O que vale para dizer QUE som é: o nome e o título da biblioteca, com as palavras coladas separadas."""
    bruto = f"{r.get('nome') or ''} {titulo_biblioteca(r.get('biblioteca'))}"
    return sem_acento(f"{bruto} {separar(bruto)}".replace("_", " "))


def raiz(t: str) -> str:
    """Forma comum das variações inglesas (sizzling/sizzle/sizzles): devolve um prefixo com '*', ou a própria palavra."""
    if t.endswith("*") or not t.isalpha() or len(t) < 5:
        return t
    b = t
    if b.endswith("ing") and len(b) >= 6 and re.search(r"[aeiouy]", b[:-3]):
        b = b[:-3]
    elif b.endswith("ed") and len(b) >= 6 and re.search(r"[aeiouy]", b[:-2]):
        b = b[:-2]
    elif b.endswith("ies"):
        b = b[:-3]
    elif re.search(r"(ch|sh|ss|x)es$", b):
        b = b[:-2]
    elif b.endswith("s") and not b.endswith("ss"):
        b = b[:-1]
    if b != t and len(b) >= 4 and b[-1] == b[-2] and b[-1] not in "slzf":
        b = b[:-1]                                           # chopping -> chop
    if len(b) >= 5 and re.search(r"[^aeiou](le|ce|se|ge|ze)$", b) and b not in ("table", "horse", "house", "nurse", "bottle"):
        b = b[:-1]                                           # crackle -> crackl*, slice fica com o 'c'
    return (b if len(b) >= 3 else t) + "*"


_GEN = GENERICAS | {raiz(x).rstrip("*") for x in GENERICAS} | {x.rstrip("*") for x in LUGAR}
_QUA = QUALIDADES | {raiz(x).rstrip("*") for x in QUALIDADES}


def peso(termos: list[str]) -> float:
    """Peso de um grupo (as traduções de UMA palavra do pedido)."""
    limpos = [x.strip('"*') for x in termos]
    if any(x in _GEN for x in limpos):
        return 0.0
    if all(x in _QUA for x in limpos):
        return QUALIDADE
    return 1.0


def acao(termos: list[str]) -> bool:
    return all(any(x.strip('"*').rstrip("e") == a or x.strip('"*') == a for a in ACOES) for x in termos)


# as que descrevem o próprio som contínuo da coisa ("creek water flowing"): só estas podem faltar no nome. "chop", "wash" e
# "clean" dizem outro som, e a gravação sem elas é de outra cena
_ACOES_PERDIVEIS = frozenset("flow run fall mov roll driv burn blow idl ring sing work swing crawl approach".split())


def perdivel(termos: list[str]) -> bool:
    return all(x.strip('"*').rstrip("e") in _ACOES_PERDIVEIS or x.strip('"*') in _ACOES_PERDIVEIS for x in termos)


def bate(termos: list[str], palavras: set[str]) -> bool:
    for x in termos:
        x = x.replace('"', "")
        if x.endswith("*"):
            if any(w.startswith(x[:-1]) for w in palavras):
                return True
        elif x in palavras:
            return True
    return False


def cobertura(grupos: list[list[str]], r: dict, pesos: list[float] | None = None) -> tuple[float, bool]:
    """(fração do que importa que aparece no nome, serve?)."""
    pesos = pesos if pesos is not None else [peso(g) for g in grupos]
    palavras = set(re.findall(r"[a-z0-9]+", texto(r)))
    nucleo = [g for g, p in zip(grupos, pesos) if p >= 1.0]
    if not nucleo:
        return 0.0, False
    tem = sum(1 for g in nucleo if bate(g, palavras))
    extra = [g for g, p in zip(grupos, pesos) if 0 < p < 1.0]
    c = tem / len(nucleo)
    bonus = sum(1 for g in extra if bate(g, palavras)) / len(extra) if extra else 0.0
    faltam = [g for g in nucleo if not bate(g, palavras)]
    serve = not faltam if len(nucleo) <= 2 else c >= COBERTURA_MIN and all(perdivel(g) for g in faltam)
    return round(c + 0.1 * bonus, 4), serve


def diz_tudo(grupos: list[list[str]], r: dict) -> bool:
    """O nome diz todas as palavras do pedido, menos as genéricas."""
    palavras = set(re.findall(r"[a-z0-9]+", texto(r)))
    return all(bate(g, palavras) for g in grupos if peso(g) > 0)


def tema_errado(r: dict, pedido: str = "") -> bool:
    t = texto(r)
    limpo = _RE_TEMA_OK.sub(" ", t)
    if _RE_TEMA.search(limpo):
        return True
    p = sem_acento(pedido)
    p += " break crash" if re.search(r"quebr|smash|shatter|break|crash|\b(ondas?|waves?|surf|mar)\b", p) else ""
    return any(rx.search(limpo) and not rx.search(p) for rx in _SO_SE_PEDIR)


def pede_lugar(pedido: str) -> bool:
    ps = set(re.findall(r"[a-z]+", sem_acento(pedido)))
    return bool(ps & {x.strip("*") for x in LUGAR}) or any(p.startswith("atmos") for p in ps)


def parece_lugar(r: dict) -> bool:
    return "ambiente" in str(r.get("categorias") or "").split() or bool(_RE_LUGAR.search(texto(r)))
