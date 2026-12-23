"""EFEITOS GRAVADOS: o banco de efeitos sonoros de verdade do editor (comando do dono, 22/12: "sound effects de verdade, não
são sound effects que têm essa característica de vídeo editado por IA").

O que mudou: os sons de transição, título, chip, preço e fecho tinham 7 gravações do kit; o resto era síntese (seno e ruído
filtrado). Aqui o `som` pedido pelo modelo de edição vira um PAPEL ("a troca de plano", "o título que entra", "o preço"), e cada
papel escolhe UMA gravação de uma lista curada (`sfx_gravados.json`), sem repetir no filme.

- LISTA: gravações do pacote Sonniss #GameAudioGDC (uso livre em produção, sem crédito; proibido redistribuir o arquivo solto e
  treinar IA). O repositório é público, então só vai METADADO: o endereço no archive.org com MD5 e tamanho, o corte (início, pico,
  fim), o ganho e a família. Cada arquivo foi baixado, ouvido por um classificador (CLAP) e medido fora do servidor; ficou
  de fora o que tinha voz, música, chiado, pico no lugar errado ou família trocada.
- PICO NO QUADRO: a gravação entra com o PICO dela no instante do corte (o sopro vem antes, o impacto bate junto), em vez de
  começar no corte. O `riser` termina no corte.
- `vestir(sfx, motion, ...)`: põe `real` em cada item do EDL (escolha determinística por projeto; o `som` antigo fica como
  reserva). `preparar(edl, cfg)`: baixa o que falta ANTES do render (mesmo download educado dos sons reais, MD5 conferido).
  `ler(real, cfg)`: só o cache. Faltou no cache: toca a reserva e o relatório diz qual.
- CACHE: <dados>/cache/efeitos, já cortado e no nível (FLAC de 50 a 300 KB). A lista inteira cabe em CACHE_MB; `aquecer` baixa o
  resto aos poucos quando o editor está parado.
- O SOM DO QUE SE VÊ (`vestir_apoios`): a imagem de apoio entra muda (vem de banco). Pela receita do filme do açougue que o dono
  aprovou, ela ganha o som gravado do que mostra: brasa estala, faca corta, taça brinda. O conceito sai da etiqueta do plano
  (CONCEITOS); sem gravação daquele conceito, fica muda: nunca um som qualquer no lugar.
Desliga com EDITOR_SFX_GRAVADOS=0 (volta ao kit e à síntese).
"""
from __future__ import annotations

import functools
import hashlib
import io
import json
import math
import os
import pathlib
import re
import time

import numpy as np

SR = 48000
LISTA = pathlib.Path(__file__).with_name("sfx_gravados.json")
ORIGEM = "https://archive.org/download/"
CACHE_MB = 400.0
REDE_S = 100.0                    # quanto um filme espera, no máximo, pelos efeitos que faltam
ESPERA_S = 900.0                  # rede lenta: por este tempo ninguém tenta de novo (o portão já pagou a espera; a montagem não paga outra)
ARQUIVO_MAX = 20_000_000           # ambiente longo (mercado, chuva, mar) passa de 10 MB; mais que isto não vale o download
MAX_NO_FILME = 28                  # teto de gravações diferentes por filme (o resto repete a mais antiga do papel)
VERSAO = "g1"

# papel -> famílias, na ordem de preferência. A família vem da curadoria; o papel, de quem pediu o som.
PAPEIS = {
    "troca_rapida": ("whoosh_curto",),                     # whip, chicote, zoom: sopro curto com o pico no corte
    "troca_larga": ("whoosh_longo", "whoosh_curto"),       # máscara, íris, passagem em profundidade
    "corte_seco": ("camera", "clique", "papel", "pop"),    # flash e corte marcado
    "falha": ("glitch", "clique"),                         # glitch, pixel, congelada digital
    "impacto": ("impacto",),
    "subida": ("riser",),                                  # termina no corte do auge
    "ar": ("whoosh_longo", "roupa_toque", "whoosh_curto"),   # fusão lenta: presença, não efeito
    "titulo": ("impacto", "whoosh_curto"),
    "texto": ("papel", "whoosh_curto", "clique", "roupa_toque"),
    "chip": ("pop", "clique", "sino"),
    "preco": ("caixa_dinheiro", "sino", "clique"),
    "embaralha": ("papel", "clique"),
    "risco": ("papel", "whoosh_curto"),
    "fecho": ("sino", "whoosh_longo", "impacto"),
}
# 23/12 (açougue v23: 13 dos 24 efeitos eram lápis, caneta, baralho e folha, num filme de carne): o papel só toca em filme que fala de papel,
# e o texto entra com sopro e toque seco. Em filme de comida, até dois textos ganham o som da casa: a faca na chaira
PAPEIS_HOJE = {**PAPEIS, "texto": ("whoosh_curto", "pop", "roupa_toque"), "embaralha": ("whoosh_curto", "clique"), "risco": ("whoosh_curto",),
               "corte_seco": ("camera", "clique", "pop")}
ASSUNTOS = (("papel", r"livros?|cadernos?|escola|aulas?|curso|contratos?|documentos?|cartas?|escritorio|papelaria|jornal|assinatura"),
            ("comida", r"carnes?|churras\w*|temper\w*|ceia|receitas?|cozinha|picanha|contrafile|costela|linguica|frango|peixe|acougue|padaria|pao|paes|bolos?|pizza|feijao|almoco|jantar"))
FAMILIA_MAX = 3                                        # da mesma família no filme, antes de passar para a seguinte
_ESTRANHO = re.compile(r"bullet|spell|evil|soldier|magic|fight|laser|zombie", re.I)
DA_CASA, DA_CASA_MAX, DA_CASA_CADA_S = {"comida": "afiar_faca"}, 2, 20.0
SOM_PAPEL = {"whoosh_curto": "troca_rapida", "abre": "troca_larga", "impacto": "impacto", "chip": "chip", "cta": "fecho",
             "embaralha": "embaralha", "risco": "risco"}
FX_PAPEL = {"whip": "troca_rapida", "chicote": "troca_rapida", "zoom_blur": "troca_rapida", "mascara": "troca_larga", "aba71": "troca_larga",
            "pessoa": "troca_larga", "revela": "troca_larga", "impacto": "impacto", "flash": "corte_seco", "match": "corte_seco",
            "corte_batida": "corte_seco", "salto": "corte_seco", "glitch": "falha", "pixelize": "falha", "fade": "ar", "luma": "ar"}
TIPO_PAPEL = {"riser": "subida", "impacto": "impacto", "ambiencia": "ar", "corte_seco": "corte_seco", "whoosh": "troca_rapida"}
# o clima do filme: quanto de força (0 a 1) a gravação pode ter. "calmo" fica com os sopros e toques leves; "pancada", com os fortes
FORCA = {"calmo": (0.0, 0.45), "medio": (0.15, 0.8), "pancada": (0.4, 1.0)}
_RE_PRECO = re.compile(r"R\$|\breais\b|\bcentavos\b|\d ?%", re.I)


def ligado() -> bool:
    return os.environ.get("EDITOR_SFX_GRAVADOS", "1").strip() != "0"


@functools.lru_cache(maxsize=1)
def lista() -> dict:
    """{família: [entrada]}. Sem o arquivo (ou ilegível): {} e o filme usa o kit e a síntese."""
    try:
        d = json.loads(LISTA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, list] = {}
    for e in d.get("sons") or []:
        out.setdefault(e["f"], []).append(e)
    return out


@functools.lru_cache(maxsize=1)
def por_conceito() -> dict:
    out: dict[str, list] = {}
    for e in lista().get("foley") or []:
        out.setdefault(e["c"], []).append(e)
    for pobre, vizinho in (("fritura", "grelha"), ("torcida", "palmas")):      # poucas gravações próprias: soma as do vizinho
        out[pobre] = [*(out.get(pobre) or []), *(out.get(vizinho) or [])]
    return out


@functools.lru_cache(maxsize=1)
def por_id() -> dict:
    return {int(e["id"]): e for v in lista().values() for e in v}


def _sorteio(sem: str, *partes) -> float:
    return int(hashlib.sha256("|".join([sem, *map(str, partes)]).encode()).hexdigest()[:12], 16) / 16 ** 12


def papel_do_item(c: dict, motion: list) -> str:
    """Para que serve este som: a transição que ele acompanha, ou o grafismo que entra no mesmo instante."""
    tr = c.get("transicao") or {}
    if tr:
        if tr.get("tipo") == "riser" or c.get("ancora") == "fim":
            return "subida"
        return FX_PAPEL.get(str(tr.get("fx")), TIPO_PAPEL.get(str(tr.get("tipo")), "troca_rapida"))
    t = float(c.get("t") or 0)
    junto = [m for m in motion if abs(float(m.get("de", -9)) - t) <= 0.08 and not str(m.get("modelo", "")).startswith("legenda")]
    txt = " ".join(json.dumps(m.get("props") or {}, ensure_ascii=False) for m in junto)
    nomes = {str(m.get("modelo") or "") for m in junto}
    if any(n.startswith("fecho") for n in nomes):
        return "fecho"
    if any(n.startswith("gancho") for n in nomes):
        return "titulo"
    if junto and _RE_PRECO.search(txt):
        return "preco"
    if nomes & {"chip", "chip_serie", "carimbo"}:
        return "chip"
    papel = SOM_PAPEL.get(str(c.get("som") or ""))
    if papel in ("impacto", "fecho", "embaralha", "risco"):
        return papel
    if junto:
        return "texto"
    return papel or "troca_rapida"


def clima_do_filme(origem: dict | None, blocos: list | None = None) -> str:
    """"calmo", "medio" ou "pancada", do que a direção gravou (emoção, ritmo) e da intensidade média dos blocos."""
    txt = " ".join(json.dumps(v, ensure_ascii=False) for k in ("clima", "emocao", "tom", "vibe", "estilo", "linguagem", "ritmo")
                   if (v := (origem or {}).get(k))).lower()
    if re.search(r"calm|emocional|emotiv|emocionante|comovente|íntim|intim|suave|delicad|docum|triste|saudad|contempl|sério|serio", txt):
        return "calmo"
    ns = [float(b.get("intensidade") or 3) for b in blocos or []]
    media = sum(ns) / len(ns) if ns else 3.0
    return "pancada" if media >= 3.8 else ("calmo" if media <= 2.0 else "medio")


def assunto(texto: str) -> str:
    """Do que o filme fala, para os efeitos de texto não saírem de outro mundo: "papel", "comida" ou "" (nada especial)."""
    t = _plano_texto(texto)
    n = {k: len(re.findall(rf"\b(?:{r})\b", t)) for k, r in ASSUNTOS}
    k = max(n, key=n.get)
    return k if n[k] >= 2 else ""


def vestir(sfx: list, motion: list | None = None, *, semente: str = "", clima: str = "medio", evitar=(), sobre: str | None = None) -> dict:
    """Escolhe a gravação de cada som, NO LUGAR (`c["real"]`). Nunca a mesma gravação duas vezes no filme enquanto a família
    tiver outra; vizinhos nunca da mesma biblioteca+nome-base (três variações do mesmo sopro em seguida soam iguais).
    `sobre` (filme novo): o `assunto` do filme; None = as famílias de antes. Devolve {"vestidos", "sem_gravacao", "papeis": {papel: n}}."""
    rel = {"vestidos": 0, "sem_gravacao": 0, "papeis": {}}
    banco = lista()
    if not ligado() or not banco:
        for c in sfx:
            c.pop("real", None)
        return rel
    lo, hi = FORCA.get(clima, FORCA["medio"])
    evitar = {int(x) for x in evitar or ()}
    usados: dict[int, int] = {}
    ultimo_grupo: dict[str, str] = {}
    papeis = PAPEIS if sobre is None or sobre == "papel" else PAPEIS_HOJE
    da_familia: dict[str, int] = {}
    casa = [e for e in banco.get("foley") or [] if e.get("c") == DA_CASA.get(sobre or "")]
    da_casa: list[float] = []
    ordem = sorted(range(len(sfx)), key=lambda i: (float(sfx[i].get("t") or 0), i))
    for n, i in enumerate(ordem):
        c = sfx[i]
        papel = papel_do_item(c, motion or [])
        rel["papeis"][papel] = rel["papeis"].get(papel, 0) + 1
        melhor = None
        t = float(c.get("t") or 0)
        if casa and papel in ("texto", "embaralha") and len(da_casa) < min(DA_CASA_MAX, len(casa)) and (not da_casa or t - da_casa[-1] >= DA_CASA_CADA_S):
            melhor = (0.0, casa[(len(da_casa) + int(2 * _sorteio(semente, "casa"))) % len(casa)], "foley")
            da_casa.append(t)
        for k, fam in enumerate(papeis[papel] if melhor is None else ()):
            for e in banco.get(fam) or []:
                eid = int(e["id"])
                if sobre is not None and (_ESTRANHO.search(e["n"]) or (papel == "troca_rapida" and float(e["b"]) - float(e["a"]) < VIRADA_MIN_S)):
                    continue
                if len(usados) >= MAX_NO_FILME and eid not in usados:
                    continue
                fora = max(0.0, lo - e["e"], e["e"] - hi)
                nota = (usados.get(eid, 0) * 10 + (3.0 if eid in evitar else 0.0) + (1.5 if ultimo_grupo.get(fam) == e.get("gr") else 0.0)
                        + fora * 4 + k * 0.55 + _sorteio(semente, papel, n, eid)
                        + (0.0 if sobre is None or len(papeis[papel]) < 2 else 1.2 * (da_familia.get(fam, 0) // FAMILIA_MAX)))
                if melhor is None or nota < melhor[0]:
                    melhor = (nota, e, fam)
        if melhor is None:
            c.pop("real", None)
            rel["sem_gravacao"] += 1
            continue
        _, e, fam = melhor
        usados[int(e["id"])] = usados.get(int(e["id"]), 0) + 1
        ultimo_grupo[fam] = e.get("gr")
        da_familia[fam] = da_familia.get(fam, 0) + 1
        c["real"] = {"id": int(e["id"]), "familia": fam, "papel": papel, "nome": e["n"][:60]}
        rel["vestidos"] += 1
    return rel


# ---------------------------------------------------------------- o som do que se vê na imagem de apoio
# conceito -> palavras (português e inglês) que aparecem na etiqueta ou na busca do plano. A ORDEM decide: o mais específico vem
# primeiro ("carne na brasa" é grelha, não brasa; "sal na carne" é sal). Só palavra inteira, sem acento.
CONCEITOS = (
    ("sal", r"sal grosso|salgando|\bsal\b|temper\w*|pimenta|\bsalt\w*|season\w*|pepper"),
    ("afiar_faca", r"afia\w*|chaira|sharpen\w*"),
    ("faca", r"faca|cortando|corte de carne|fatia\w*|picando|tabua|knife|chop\w*|slic\w*|cutting"),
    ("grelha", r"churrasc\w*|grelha\w*|picanha|espet\w*|bife|assando carne|barbecue|bbq|grill\w*|steak|skewer\w*"),
    ("brasa", r"brasa\w*|carvao|fogueira|lareira|chama\w*|fogo|ember\w*|charcoal|bonfire|campfire|fireplace|flame\w*|\bfire\b"),
    ("fritura", r"frit\w*|frigideira|oleo quente|batata\w*|frying|fried|\bpan\b|sizzl\w*"),
    ("brinde", r"brind\w*|tacas?|cheers|toast(?:ing)?|clink\w*"),
    ("abrir_garrafa", r"rolha|champanhe|espumante|abrindo (?:o )?vinho|champagne|cork|opening (?:a )?bottle"),
    ("abrir_lata", r"abrindo (?:a )?lat\w*|latinha|opening (?:a )?can"),
    ("gelo", r"gelo|\bice\b"),
    ("cafe", r"cafe\w*|expresso|coffee|espresso"),
    ("pratos", r"servindo (?:o |a )?(?:assado|assada|comida|prato|refeicao)"),      # travessa, não garrafa
    ("servir_bebida", r"servindo|enchendo o copo|suco|refrigerante|cerveja|vinho|bebida\w*|drink\w*|pour\w*|juice|beer|wine|soda"),
    ("pratos", r"mesa posta|mesa de natal|ceia|jantar|almoco|pratos?|talher\w*|dinner|lunch|table setting|feast|plates?|cutlery"),
    ("panela", r"panelas?|cozinhando|fogao|cooking|stove|saucepan"),
    ("mexer_tigela", r"mexendo|batendo massa|tigela|receita|stirr\w*|whisk\w*|bowl|dough"),
    ("mordida", r"mordida|mordendo|comendo|crocante|bite|biting|eating|crunch\w*"),
    ("pao", r"pao|paes|padaria|bread|bakery"),
    ("ovo", r"ovos?|eggs?"),
    ("agua_torneira", r"lavando|torneira|pia|washing|faucet|\bsink\b"),
    ("carrinho", r"carrinho de compras?|shopping cart|trolley"),
    ("caixa_registradora", r"caixa registradora|cash register|checkout"),
    ("moedas", r"moedas?|dinheiro|troco|coins?|money"),
    ("embalagem", r"embalagem|embalando|sacola\w*|pacote|presente|package|packaging|wrapp\w*|gift|bag"),
    ("mercado", r"supermercado|mercado|corredor de loja|prateleira\w*|supermarket|grocery|store aisle"),
    ("coracao", r"coracao batendo|heartbeat"),
    ("beijo", r"beijo\w*|beijando|kiss\w*"),
    ("fogos", r"fogos|reveillon|ano novo|firework\w*|new year"),
    ("balao", r"baloes|balao|aniversario|balloon\w*|birthday"),
    ("palmas", r"palmas|aplau\w*|plateia|applau\w*|audience"),
    ("torcida", r"torcida|comemorando|comemoracao|estadio|cheering|celebrat\w*|stadium"),
    ("foto", r"fotograf\w*|tirando foto|camera fotografica|photographer|taking (?:a )?photo"),
    ("teclado", r"digitando|computador|notebook|typing|keyboard|laptop"),
    ("celular", r"celular|smartphone|phone"),
    ("escrever", r"escrevendo|caneta|lapis|writing|pencil|\bpen\b"),
    ("folhear", r"folheando|livro|revista|jornal|\bbook|magazine|newspaper"),
    ("tesoura", r"tesoura|scissors"),
    ("relogio", r"relogio|clock|\bwatch\b"),
    ("secador", r"salao de beleza|cabeleireir\w*|secador|hairdresser|hair dryer|barber\w*"),
    ("academia", r"academia|musculacao|halter\w*|anilha\w*|\bgym\b|dumbbell\w*|weightlifting|workout"),
    ("bola", r"futebol|bola|basquete|soccer|football|basketball|\bball\b"),
    ("construcao", r"obra|construcao|furadeira|construction|drill\w*"),
    ("martelo", r"martelo|marcenaria|hammer\w*|carpent\w*"),
    ("chuveiro", r"chuveiro|banho|shower"),
    ("mar", r"praia|\bmar\b|ondas|beach|ocean|waves?|\bsea\b"),
    ("cachoeira", r"cachoeira|\brio\b|riacho|waterfall|river|stream"),
    ("chuva", r"chuva|chovendo|\brain\w*"),
    ("passarinhos", r"passar\w*|jardim|floresta|natureza|fazenda|birds?|garden|forest|nature|farm"),
    ("moto", r"\bmotos?\b|motocicleta|entregador|motorcycle|scooter|delivery rider"),
    ("bicicleta", r"bicicleta|bicycle|cycling"),
    ("carro", r"carros?|estrada|transito|\bcars?\b|driving|road|traffic"),
    ("cachorro", r"cachorro|\bcao\b|\bdogs?\b|puppy"),
    ("passos", r"caminhando|andando|walking|footsteps"),
    ("porta", r"abrindo (?:a )?porta|opening (?:a |the )?door|\bdoor\b"),
)
_RE_CONCEITOS = tuple((k, re.compile(rf"\b(?:{r})\b")) for k, r in CONCEITOS)
EVENTOS = frozenset({"abrir_lata", "abrir_garrafa", "brinde", "gelo", "beijo", "foto", "martelo", "ovo", "balao", "porta", "moedas"})
APOIO_G_EVENTO, APOIO_G_TEXTURA = -11.0, -15.0     # medido no filme de referência: evento 5 a 15 dB abaixo da fala, textura 13 a 20
MAX_APOIOS = 16
# 23/12: o som da comida e do fogo é ouvido, não adivinhado. No filme aprovado a energia acima de 5 kHz sobe 18 a 21 dB no corte e fica entre -26
# e -32 dB; aqui, com ganho fixo, sumia debaixo da música (batata -46, brasa -51). O nível passa a ser o do que se ouve no filme pronto
# 23/12 (noite): sal e faca são GESTOS. A palavra na etiqueta não basta: «tigela de sal grosso» parada tocava um moedor girando, e a frase de quem
# olhou a imagem diz se há gesto. Sem gesto, a imagem fica muda; com faca de outro ofício (tesoura, serra), procura o som dele
ATO = {"sal": r"jog\w*|cai|caindo|espalh\w*|esfreg\w*|temperando|salgando|polvilh\w*|pitada|moendo|moedor|sprinkl\w*|rubbing|seasoning|grinder",
       "faca": r"cortando|cortar|picando|picar|fatiando|limpando|descascando|abrindo|chopping|slicing|cutting"}
NAO_ATO = {"sal": r"salto|confete|danc\w*",
           "faca": r"cabelos?|tesoura|serra|ferro|metal|esmerilhadeira|audio|videos?|ceu|laser|raio|torta|bolo|rocambole|massa|torneira|chopeira|carro"}
MOEDOR = re.compile(r"moedor|moendo|grinder")
VIRADA_MIN_S = 0.2                                     # gravação mais curta que isto é um raspão: a virada de cena passava muda
CHIADO = frozenset({"sal", "afiar_faca", "faca", "grelha", "brasa", "fritura", "panela"})
AGUDO_DB = -29.0


def _plano_texto(x) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(x or "").lower())
    return re.sub(r"[^a-z0-9 ]+", " ", "".join(c for c in t if not unicodedata.combining(c)))


def conceito_de(*textos, fora=()) -> str | None:
    """O que a imagem mostra, em um conceito que tem gravação; None se nenhuma palavra casa. O primeiro texto manda (a etiqueta
    vale mais que a busca). `fora`: conceitos que não servem para esta imagem."""
    for t in textos:
        t = _plano_texto(t)
        for k, r in _RE_CONCEITOS:
            if t.strip() and r.search(t) and k not in fora and por_conceito().get(k):
                return k
    return None


def som_do_gesto(visto: str | None, k: str | None) -> str | None:
    """O conceito `k` conferido com a frase de quem olhou a imagem (`visto`): sal parado não faz som; barbeiro «cortando» não é faca na tábua."""
    if k not in ATO or not visto:
        return k
    t = _plano_texto(visto)
    if re.search(rf"\b(?:{NAO_ATO[k]})\b", t):
        return som_do_gesto(visto, conceito_de(visto, fora=(k,))) if k == "faca" else None
    return k if re.search(rf"\b(?:{ATO[k]})\b", t) else None


def _da_prateleira(ident) -> str | None:
    """O que a imagem da prateleira MOSTRA (a frase de quem olhou o arquivo), e não a palavra que a chamou."""
    from motor.apoio_externo import prateleira
    return (prateleira.item(ident) or {}).get("pt") if ident else None


def vestir_apoios(edl: dict) -> int:
    """Refaz os sons dos planos de apoio que vieram de fora (`planos[].origem == "apoio"`), NO LUGAR. Sai da lista de planos a cada
    montagem: plano que o conserto tirou ou moveu leva o som junto. Devolve quantos planos ganharam som."""
    antes = edl.get("sfx") or []
    outros = [c for c in antes if (c.get("real") or {}).get("papel") != "foley"]
    planos = [p for p in edl.get("planos") or [] if isinstance(p, dict) and p.get("origem") == "apoio" and not p.get("janela")]
    from motor.etapas.montagem.comum import montagem_de_hoje
    hoje = montagem_de_hoje(edl)
    novos: list[dict] = []
    if ligado() and planos and por_conceito():
        sem = str(edl.get("projeto") or "")
        usados: dict[int, int] = {}
        ultimo = None
        for p in sorted(planos, key=lambda p: float(p.get("t0") or 0)):
            res = p.get("reserva") or {}
            lic = (((edl.get("fontes") or {}).get(p.get("fonte")) or {}).get("licenca") or {}) if isinstance(edl.get("fontes"), dict) else {}
            et = p.get("etiqueta") if isinstance(p.get("etiqueta"), dict) else {"pt": p.get("etiqueta")}
            visto = (_da_prateleira(lic.get("id")),) if hoje else ()        # «tempero» na fala e uma faca picando alho na tela: o som é o da faca
            k = conceito_de(*visto, et.get("pt"), et.get("en"), res.get("busca"), res.get("busca_en"), lic.get("nome"))
            k = som_do_gesto(visto[0], k) if hoje and k == conceito_de(*visto) else k
            dur = float(p.get("t1") or 0) - float(p.get("t0") or 0)
            if k is None or dur < 0.3 or len(novos) >= MAX_APOIOS:
                continue
            if ultimo is not None and ultimo[0] == k and float(p["t0"]) - ultimo[1]["t"] - ultimo[1]["dur"] < 0.06 and k not in EVENTOS:
                ultimo[1]["dur"] = round(float(p["t1"]) - ultimo[1]["t"], 3)          # dois planos de brasa colados: um som só, sem emenda
                continue
            # 23/12: a faca antiga dá um golpe surdo a cada 1,2 s; a nova corta em ritmo. Filme de antes fica com a dele
            servem = [e for e in por_conceito()[k] if e.get("so") != ("antes" if hoje else "hoje")]
            if hoje and k == "sal" and not MOEDOR.search(_plano_texto(" ".join(str(x or "") for x in (*visto, et.get("pt"), et.get("en"))))):
                servem = [e for e in servem if not MOEDOR.search(e["n"].lower())] or servem      # mão jogando sal não gira moedor
            e = min(servem, key=lambda e: (usados.get(int(e["id"]), 0), _sorteio(sem, k, p.get("id"), e["id"])))
            usados[int(e["id"])] = usados.get(int(e["id"]), 0) + 1
            ev = k in EVENTOS
            c = {"t": round(float(p["t0"]), 3), "som": "ar_sala", "g": APOIO_G_EVENTO if ev else APOIO_G_TEXTURA, "pan": 0, "dur": round(dur, 3),
                 "real": {"id": int(e["id"]), "familia": "foley", "papel": "foley", "nome": e["n"][:60], **({"agudo": AGUDO_DB} if hoje and k in CHIADO else {})}}
            novos.append(c)
            ultimo = (k, c)
    if novos or len(outros) != len(antes):
        edl["sfx"] = sorted([*outros, *novos], key=lambda c: float(c.get("t") or 0))
    return len(novos)


# ---------------------------------------------------------------- cache e download
def pasta(cfg=None) -> pathlib.Path:
    from motor.sons_reais.indice import _dados
    return _dados(cfg) / "cache" / "efeitos"


def _arquivo(e: dict, cfg=None) -> pathlib.Path:
    assin = hashlib.sha1(json.dumps([VERSAO, e["a"], e["p"], e["b"], e["g"], *e.get("golpes", ())]).encode()).hexdigest()[:8]
    return pasta(cfg) / f"{int(e['id'])}_{assin}.flac"


GOLPE_S = 0.36


def cortar(x: np.ndarray, sr: int, e: dict) -> np.ndarray:
    """O trecho curado, em 48 kHz estéreo, com rampas nas pontas (nunca corte seco) e no nível da lista."""
    if x.ndim == 1:
        x = x[:, None]
    x = x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1)
    if sr != SR:
        from scipy.signal import resample_poly
        d = math.gcd(int(sr), SR)
        x = resample_poly(x, SR // d, int(sr) // d, axis=0)
    a, p, b = (int(round(float(e[k]) * SR)) for k in ("a", "p", "b"))
    y = np.array(x[max(0, a):max(a + 1, min(len(x), b))], np.float64)
    if e.get("golpes"):                                               # golpes soltos na gravação viram um corte em ritmo: um a cada GOLPE_S, na mão
        y = np.zeros((int(SR * GOLPE_S * len(e["golpes"])), 2))
        for k, t in enumerate(e["golpes"]):
            i = int((k * GOLPE_S + 0.03 * (k % 2)) * SR)
            z = x[int((t - (p - a) / SR) * SR):][:len(y) - i][:int(1.4 * GOLPE_S * SR)] * np.linspace(1, 0, int(1.4 * GOLPE_S * SR))[:len(y) - i, None] ** 0.5
            y[i:i + len(z)] += z
    if len(y) < 64:
        raise ValueError("trecho curto demais")
    ent = max(48, min(int(0.35 * max(0, p - a)), int(0.12 * SR)))      # entrada: até um terço do caminho até o pico
    sai = max(96, min(int(0.45 * max(0, b - p)), int(0.5 * SR)))
    ent, sai = min(ent, len(y) // 2), min(sai, len(y) // 2)
    y[:ent] *= (np.sin(np.linspace(0, np.pi / 2, ent)) ** 2)[:, None]
    y[-sai:] *= (np.cos(np.linspace(0, np.pi / 2, sai)) ** 2)[:, None]
    y *= 10 ** (float(e["g"]) / 20)
    pico = float(np.abs(y).max())
    if pico > 0.5:                                                    # -6 dBFS é o teto do efeito antes do ganho do EDL
        y *= 0.5 / pico
    return y.astype(np.float32)


def _gravar(e: dict, dados: bytes, cfg) -> pathlib.Path:
    import soundfile as sf

    from motor.sons_reais import baixar as BX
    x, sr, _ = BX.decodificar(dados)
    y = cortar(x, sr, e)
    destino = _arquivo(e, cfg)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(f".{os.getpid()}.tmp")
    buf = io.BytesIO()
    sf.write(buf, y, SR, format="FLAC", subtype="PCM_16")
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, destino)
    return destino


def no_cache(eid: int, cfg=None) -> pathlib.Path | None:
    e = por_id().get(int(eid))
    if e is None:
        return None
    p = _arquivo(e, cfg)
    return p if p.is_file() and p.stat().st_size > 200 else None


def _baixar(ids: list[int], cfg, sessao=None) -> dict:
    """Um arquivo por vez (a trava do servidor é a mesma dos sons reais). Nunca levanta."""
    from motor.sons_reais import baixar as BX
    from motor.sons_reais import indice as IX
    rel = {"baixados": 0, "faltaram": [], "bytes": 0, "bloqueio": None}
    faltam = [i for i in dict.fromkeys(ids) if i in por_id() and no_cache(i, cfg) is None]
    if not faltam:
        return rel
    marca = pasta(cfg) / ".espera_ate"
    try:
        if sessao is None and float(marca.read_text()) > time.time():
            rel["faltaram"] = [{"id": i, "motivo": "rede lenta há pouco: fica para depois"} for i in faltam]
            return rel
    except (OSError, ValueError):
        pass
    try:
        cache = IX.pasta_cache(cfg)
        s = sessao or BX.Sessao(cache, teto_bytes=120_000_000, teto_s=REDE_S)
    except OSError as err:                      # sem disco: o filme sai com a reserva
        rel["faltaram"] = [{"id": i, "motivo": f"{type(err).__name__}: {str(err)[:80]}"} for i in faltam]
        return rel
    for i in faltam:
        if rel["bloqueio"]:
            rel["faltaram"].append({"id": i, "motivo": rel["bloqueio"]})
            continue
        e = por_id()[i]
        try:
            if int(e["t"]) > ARQUIVO_MAX:
                raise BX.Indisponivel("arquivo grande demais para um efeito", pendente=False)
            with s.trava():
                dados, _ = BX.arquivo_inteiro(s, ORIGEM + e["u"], e["m"], int(e["t"]))
            _gravar(e, dados, cfg)
            rel["baixados"] += 1
        except BX.Bloqueado as err:
            rel["bloqueio"] = err.motivo[:120]
            rel["faltaram"].append({"id": i, "motivo": err.motivo[:120]})
        except Exception as err:  # noqa: BLE001 - uma gravação que não veio nunca derruba o filme
            rel["faltaram"].append({"id": i, "motivo": f"{getattr(err, 'motivo', '') or type(err).__name__}"[:120]})
    rel["bytes"] = s.bytes
    if rel["faltaram"] and s.resta_s() <= 1.0:
        try:
            marca.parent.mkdir(parents=True, exist_ok=True)
            marca.write_text(str(time.time() + ESPERA_S))
        except OSError:
            pass
    return rel


def preparar(edl: dict, cfg, sessao=None) -> dict:
    """Deixa no cache as gravações que o filme usa. Só aqui a rede é usada; `montar_sfx` lê o cache."""
    vestir_apoios(edl)
    ids = [int((c.get("real") or {}).get("id") or 0) for c in edl.get("sfx") or [] if c.get("real")]
    if not ids or not ligado():
        return {"pedidos": 0, "baixados": 0, "faltaram": []}
    r = _baixar(ids, cfg, sessao)
    podar(cfg)
    return {"pedidos": len(set(ids)), **r}


def ler(real: dict | None, cfg=None) -> tuple[np.ndarray, float] | None:
    """(áudio estéreo 48 kHz, segundos do começo até o PICO) da gravação, só do cache. None: use a reserva."""
    if not real or not ligado():
        return None
    e = por_id().get(int(real.get("id") or 0))
    p = no_cache(int(real.get("id") or 0), cfg) if e else None
    if p is None:
        return None
    try:
        st = p.stat()
        x = _abrir(str(p), st.st_size)
        if time.time() - st.st_mtime > 3600:
            os.utime(p)                                     # cache por uso: o mais usado fica
    except OSError:                                         # outro processo apagou entre uma linha e outra: toca a reserva
        return None
    if x is None:
        return None
    return x, max(0.0, float(e["p"]) - float(e["a"]))


@functools.lru_cache(maxsize=96)
def _abrir(arq: str, _tam: int) -> np.ndarray | None:
    import soundfile as sf
    try:
        x, sr = sf.read(arq, dtype="float32", always_2d=True)
    except Exception:  # noqa: BLE001 - cache ilegível: apaga e o próximo filme baixa de novo
        pathlib.Path(arq).unlink(missing_ok=True)
        return None
    return x if sr == SR and x.shape[1] == 2 and len(x) else None


def podar(cfg=None, limite_mb: float = CACHE_MB) -> int:
    """Mantém o cache no limite: sai o que está há mais tempo sem uso (e o que a lista não conhece mais)."""
    validos = {_arquivo(e, cfg).name for e in por_id().values()}
    arqs = []
    for p in pasta(cfg).glob("*"):
        try:
            st = p.stat()
        except OSError:
            continue
        if p.suffix == ".flac" and p.name not in validos:
            p.unlink(missing_ok=True)
            continue
        arqs.append((st.st_mtime, st.st_size, p))
    total, tirados = sum(a[1] for a in arqs), 0
    for _, tam, p in sorted(arqs, key=lambda a: a[0]):
        if total <= limite_mb * 1e6:
            break
        p.unlink(missing_ok=True)
        total -= tam
        tirados += 1
    return tirados


def estado(cfg=None) -> dict:
    """Para a tela Sistema e a saúde: quantas gravações existem na lista, por família, e quantas já estão no servidor."""
    fam = {f: len(v) for f, v in lista().items()}
    prontas = sum(1 for i in por_id() if no_cache(i, cfg) is not None)
    return {"ligado": ligado(), "gravacoes": sum(fam.values()), "familias": fam, "no_servidor": prontas}


def aquecer(cfg, n: int = 12) -> dict:
    """Baixa mais `n` gravações da lista (as famílias em rodízio). O worker chama quando a fila está vazia."""
    if not ligado():
        return {"baixados": 0, "faltam": 0}
    filas = [[int(e["id"]) for e in v if no_cache(int(e["id"]), cfg) is None] for v in lista().values()]
    ids = [f[k] for k in range(max(map(len, filas), default=0)) for f in filas if k < len(f)]
    if not ids:
        return {"baixados": 0, "faltam": 0}
    r = _baixar(ids[:n], cfg)
    return {"baixados": r["baixados"], "faltam": len(ids) - r["baixados"], "bloqueio": r["bloqueio"]}
