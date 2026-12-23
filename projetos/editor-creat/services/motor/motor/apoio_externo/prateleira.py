"""A PRATELEIRA DA CASA (22/12/2026): o banco de apoio de fala que funciona sem chave nenhuma.

Por quê: sem chave de Pixabay ou Pexels, sobravam Commons e Openverse, lentos, no limite (429) e com pouca coisa; os filmes saíam sem
imagem nenhuma e o texto do diretor já desistia antes. Aqui fica só METADADO (`prateleira.json`): endereço, sha256, medidas, ponto de
foco do recorte, autor, página de origem, licença e os conceitos que a imagem mostra. Nenhuma imagem mora neste repositório: o arquivo
é baixado quando fica num filme, conferido pelo sha256 e tratado como qualquer apoio de fora (servico.Apoio.materializar).

Como cada item entrou: licença CC0 lida na página da própria fonte (`fontes` no JSON guarda o endereço e a frase) e a imagem OLHADA uma a
uma, já no recorte 9:16. Ficou de fora: escura, datada, com texto, marca ou embalagem, gerada por IA e gente reconhecível (CC0 não cobre
direito de imagem, e isto é anúncio): pessoa só de costas, em silhueta, desfocada ou só as mãos.

A escolha é por CONCEITO, sem modelo e sem rede (22/12: refeição só com comida na imagem, `so_com`): a palavra falada e a `busca` do diretor viram conceitos (termo mais comprido primeiro),
e cada conceito diz também o que NÃO é ele («manga da camisa», «barco à vela», «pão duro»). Conceito que não está aqui segue para os bancos de
fora, como antes. As proibições (regras.py) são do serviço, antes de chegar aqui.

EDITOR_PRATELEIRA=0 desliga. Item que não baixou ou veio diferente descansa DESCANSO_S e a vez passa para o próximo do mesmo conceito."""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import pathlib
import re
import threading
import time

from motor.etapas.catalogo import norm

log = logging.getLogger("motor.apoio.prateleira")

ARQ = pathlib.Path(__file__).with_name("prateleira.json")
PROVEDOR = "prateleira"
RE_ID = re.compile(r"^pr-[a-z0-9-]{2,60}$")
RE_SHA = re.compile(r"^[0-9a-f]{64}$")
DESCANSO_S = 3 * 86400
DESCANSO_REDE_S = 1800
USOS_MAX = 2000
ZOOM_MAX = 1.45                                             # mais que isto, com a câmera andando, amolece a imagem de 1080
TERMO_MAX = 5                                              # palavras do maior termo
_TRAVA = threading.Lock()


def ligada() -> bool:
    return os.environ.get("EDITOR_PRATELEIRA", "1").strip() != "0"


# ---------------------------------------------------------------- catálogo
def _raiz(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


_CHA = re.compile(r"\bch(?:ã|a\u0303)(s?)\b", re.I)          # «chã» é carne e «chá» é bebida: sem acento seriam a mesma palavra


def _palavras(t) -> list[str]:
    return norm(_CHA.sub(r"chan\1", str(t or "")).replace("-", " ")).split()


def _tokens(t) -> list[str]:
    return [_raiz(w) for w in _palavras(t)]


def _serve(m: dict, fontes: dict, conceitos: dict) -> bool:
    """A ficha está inteira? Endereço de site conhecido, licença livre, sha256, medida e conceito que existe."""
    from motor.apoio_externo import licencas
    from motor.apoio_externo.rede import host_ok, pagina_ok
    try:
        return bool(RE_ID.match(m["id"]) and RE_SHA.match(m["sha256"]) and host_ok(m["url"]) and pagina_ok(m["pagina"]) and m["fonte"] in fontes
                    and m["licenca"] in licencas.POR_PROVEDOR[PROVEDOR] and m["tipo"] in ("imagem", "video") and int(m["w"]) > 0 and int(m["h"]) > 0
                    and 0 <= float(m["cx"]) <= 1 and 0 <= float(m["cy"]) <= 1 and int(m["bytes"]) > 0 and m["conceitos"]
                    and all(c in conceitos for c in [*m["conceitos"], *(m.get("aparece") or []), *(m.get("era") or [])]) and (m["tipo"] == "imagem" or float(m["dur"]) >= 2))
    except (KeyError, TypeError, ValueError):
        return False


@functools.lru_cache(maxsize=2)
def _catalogo(arq: str, _marca: float) -> dict:
    d = json.loads(pathlib.Path(arq).read_text(encoding="utf-8"))
    conceitos, itens = d["conceitos"], {}
    for m in d["itens"]:
        if _serve(m, d["fontes"], conceitos):
            itens[m["id"]] = m
        else:
            log.warning("prateleira: a ficha %s não está inteira e ficou de fora", m.get("id") if isinstance(m, dict) else m)
    indice: dict[str, dict] = {"pt": {}, "en": {}}
    for c, x in conceitos.items():
        for lingua in indice:
            for t in x.get(lingua) or []:
                indice[lingua].setdefault(tuple(_tokens(t)), c)
    nao = {c: [([_raiz(norm(t[1:]))], True) if t.startswith("+") else (_tokens(t), False) for t in x.get("nao") or []] for c, x in conceitos.items()}
    por: dict[str, list[dict]] = {}
    for m in itens.values():
        for c in m["conceitos"]:
            # 22/12 (açougue v14: a mesa com velas respondeu a «ceia»): a refeição é a comida. A imagem só responde a um conceito com
            # `so_com` quando mostra também uma das comidas da lista dele; sem isso a ficha continua valendo para os outros conceitos dela
            if conceitos[c].get("so_com") and not set(conceitos[c]["so_com"]) & set(m["conceitos"]):
                continue
            por.setdefault(c, []).append(m)
    x = d.get("compostos") or {}
    compostos = {lingua: frozenset(tuple(_tokens(t)) for t in x.get(lingua) or []) for lingua in indice}
    exige = {c: {tuple(_tokens(t)): tuple(ps) for t, ps in {**(x.get("exige") or {}), **(x.get("exige_hoje") or {})}.items()} for c, x in conceitos.items()}
    # 23/12: exigência nova (`exige_hoje`) não tira a imagem de filme já entregue (`responde`)
    exige_hoje = {c: {tuple(_tokens(t)) for t in x["exige_hoje"]} for c, x in conceitos.items() if x.get("exige_hoje")}
    # nomes que não têm imagem aqui, mas são o mesmo produto quando é ele que o cliente vende («Muçarela» e queijo)
    vende = {tuple(_tokens(t)): c for c, x in conceitos.items() for t in x.get("vende") or []}
    miudos = {k: frozenset(_raiz(w) for w in x.get(k) or []) for k in ("partes", "bichos")}
    return {"fontes": d["fontes"], "conceitos": conceitos, "itens": itens, "indice": indice, "nao": nao, "por": por, "compostos": compostos, "miudos": miudos,
            "exige": exige, "exige_hoje": exige_hoje, "vende": vende}


def catalogo() -> dict:
    """Arquivo ausente ou ilegível: prateleira vazia, com aviso no log."""
    try:
        return _catalogo(str(ARQ), ARQ.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("prateleira ilegível (%s): o apoio segue só com os bancos de fora", type(e).__name__)
        return {"fontes": {}, "conceitos": {}, "itens": {}, "indice": {"pt": {}, "en": {}}, "nao": {}, "por": {},
                "compostos": {"pt": frozenset(), "en": frozenset()}, "miudos": {"partes": frozenset(), "bichos": frozenset()}, "exige": {}, "vende": {}}


def item(ref) -> dict | None:
    return catalogo()["itens"].get(str(ref or ""))


def foco(ref) -> tuple[float, float]:
    """O centro do assunto: é em volta dele que o recorte da tela e o zoom acontecem."""
    m = item(ref)
    return (float(m["cx"]), float(m["cy"])) if m else (0.5, 0.5)


def aperto(ref) -> float:
    """23/12: quanto a câmera já começa fechada em volta do assunto. No vídeo do sal, metade do quadro em pé eram potes desfocados."""
    return max(1.0, min(ZOOM_MAX, float((item(ref) or {}).get("zoom") or 1.0)))


def comeco(ref) -> float | None:
    """O segundo do vídeo em que o que a ficha promete está na tela (o sal caindo, as ervas saindo da tábua), marcado por quem olhou o vídeo. None: a
    conta do preparo escolhe pelo movimento."""
    x = (item(ref) or {}).get("ini")
    return float(x) if x is not None else None


def nome_da_fonte(ref) -> str:
    m = item(ref)
    return f"{PROVEDOR} da casa ({catalogo()['fontes'][m['fonte']]['nome']})" if m else PROVEDOR


# ---------------------------------------------------------------- palavra -> conceito
def _acha(ts: list[str], sub: list[str]) -> list[int]:
    n = len(sub)
    return [i for i in range(len(ts) - n + 1) if ts[i:i + n] == sub] if n else []


# «copo DE leite» é leite; «sabão DE coco», «caldo DE galinha», «coração DE boi» não são a comida nem o bicho. Antes do «de» só valem medida,
# vasilha e modo de ver; nome de planta aceita ainda o pé e a roça; bicho vivo só o rebanho
_MEDIDA = {"vivo": "criacao criador fazenda rebanho manada pasto foto imagem close cena plano grupo monte cheio",
           "comida": "a as o os um uma close detalhe imagem foto cena plano prato copo caneca taca xicara garrafa jarra pote tigela cumbuca travessa cesta cesto caixa caixote pacote saco "
                     "sacola bandeja cartela tabua panela frigideira assadeira forma mesa balcao pilha monte porcao punhado colher colherada pitada pedaco fatia rodela metade tira cubo naco lasca posta gomo cacho "
                     "peca barra tablete bola escorrido quilo kilo kg grama litro duzia lote variedade tipo mistura cheio cheia farto farta repleto repleta cor cheiro aroma gosto gosta gostar "
                     "falar falando fala precisa preciso atras perto lado depois antes hora pausa intervalo dia cima dentro fio espeto espetinho churrasco assado bife corte tamanho preparo ponto mulher homem "
                     "pessoa gente familia mao maos ceia almoco jantar lanche receita comida bebida refeicao rei"}
_MEDIDA["planta"] = _MEDIDA["comida"] + " pe plantacao colheita lavoura pomar horta safra feira banca folha ramo maco"
_MEDIDA = {k: frozenset(_tokens(v)) for k, v in _MEDIDA.items()}
_DE = ("de", "do", "da", "dos", "das")
_DEPOIS = [_tokens(t) for t in ("em po", "em lata", "em conserva", "em calda", "em capsula", "em flocos", "enlatado", "enlatada", "instantaneo", "desidratado", "liofilizado", "vegetal")]


def _outra_coisa(ts: list[str], i: int, fim: int, parte: str | None) -> bool:
    """O termo em ts[i:fim] só completa o nome de outra coisa? «sabor uva», «gelatina de morango», «milho em lata»."""
    if i and (ts[i - 1] == "sabor" or ts[max(0, i - 2):i] == ["sabor", "de"]):
        return True
    if not parte:
        return False
    if i > 1 and ts[i - 1] in _DE and ts[i - 2] not in _MEDIDA[parte]:
        return True
    return any(ts[fim:fim + len(d)] == d for d in _DEPOIS)


def _composto(cat: dict, ts: list[str], i: int, lingua: str) -> int:
    """Quantas palavras, a partir de `i`, são um nome que a prateleira não mostra («pé de moleque», «língua de boi»). 0 = nenhuma."""
    m = cat["miudos"]
    if lingua == "pt" and ts[i] in m["partes"]:
        j = i + 1 + (ts[i + 1:i + 2] != [] and ts[i + 1] in _DE)
        if j < len(ts) and ts[j] in m["bichos"]:
            return j + 1 - i
    return next((n for n in range(min(TERMO_MAX, len(ts) - i), 0, -1) if tuple(ts[i:i + n]) in cat["compostos"][lingua]), 0)


def _ler(texto, lingua: str = "pt", termos: dict | None = None) -> tuple[list[str], set[int]]:
    """(conceitos citados, na ordem; posições das palavras que parecem um conceito e são outra coisa). `termos` recebe {posição: (quantas
    palavras, conceito)} de cada termo aceito. O termo mais comprido vem na frente
    («batata frita» não é «batata»; «pão de queijo» não é pão nem queijo). Ocorrência que faz parte de um contexto proibido do conceito
    («pão duro», «manga da camisa») não conta; «+palavra» no `nao` proíbe em qualquer ponto da frase."""
    cat, ts = catalogo(), _tokens(texto)
    indice, preso = cat["indice"][lingua], {}
    achados: list[str] = []
    barradas: set[int] = set()
    i = 0
    while i < len(ts):
        composto, passo, daqui = _composto(cat, ts, i, lingua), 1, set()
        for n in range(min(TERMO_MAX, len(ts) - i), composto, -1):
            c = indice.get(tuple(ts[i:i + n]))
            if c is None or c in daqui:                      # «milho verde em lata» barrado não volta como «milho»
                continue
            if c not in preso:
                preso[c] = {p for sub, solta in cat["nao"].get(c, []) for j in _acha(ts, sub)
                            for p in (range(len(ts)) if solta else range(j, j + len(sub)))}
            if any(p in preso[c] for p in range(i, i + n)) or (lingua == "pt" and _outra_coisa(ts, i, i + n, cat["conceitos"][c].get("parte"))):
                barradas |= set(range(i, i + n))
                daqui.add(c)
                continue
            if c not in achados:
                achados.append(c)
            barradas -= set(range(i, i + n))
            if termos is not None:
                termos[i] = (n, c)
            passo = n
            break
        else:
            if composto:
                barradas |= set(range(i, i + composto))
                passo = composto
        i += passo
    return achados, barradas


def conceitos_de(texto, lingua: str = "pt") -> list[str]:
    return _ler(texto, lingua)[0]


def leitura(texto) -> list[tuple[str, str]]:
    """O texto para o dicionário de busca (consultas.py): [("pt", palavra) ou ("en", nome do conceito)]. Saem as palavras que parecem uma coisa
    e são outra («o coração de boi tá barato» não fala de boi), e o termo que muda o sentido da palavra vira o conceito («peça de boi» é
    corte de carne; «café da manhã» não é só café)."""
    cat, termos = catalogo(), {}
    _, fora = _ler(texto, termos=termos)
    ws, out, i = _palavras(texto), [], 0
    while i < len(ws):
        n, c = termos.get(i, (1, None))
        sos = {cat["indice"]["pt"].get((_raiz(w),)) for w in ws[i:i + n]} - {None} if n > 1 else set()
        if (sos and c not in sos or n > 1 and tuple(map(_raiz, ws[i:i + n])) in cat["exige"].get(c, {})) and cat["conceitos"][c].get("en"):
            out.append(("en", cat["conceitos"][c]["en"][0]))
        else:
            out += [("pt", ws[k]) for k in range(i, i + n) if k not in fora]
        i += n
    return out


def so_engano(texto) -> bool:
    """A frase só tem nome que parece uma coisa e é outra («língua de boi», «sabão de coco»)?"""
    cs, fora = _ler(texto)
    return bool(fora) and not cs


def vendidos(produtos) -> set[str]:
    """Os conceitos dos produtos do cliente e os que mostram a mesma coisa (picanha e bife; chã de fora e carne crua)."""
    tudo = catalogo()
    cat, cs = tudo["conceitos"], {c for p in produtos or () for c in conceitos_de(p)}
    for ts in map(_tokens, produtos or ()):
        cs |= {c for t, c in tudo["vende"].items() if _acha(ts, list(t))}
    perto = {x for c in cs for x in (cat[c].get("parente"), *(cat[c].get("irmao") or ())) if x}
    return cs | perto | {c for c, x in cat.items() if x.get("parente") in cs or cs & set(x.get("irmao") or ())}


# palavra que pode abrir a busca sem ser o assunto dela («close de batata», «mulher bebendo café»)
_ABRE = set(_tokens("a as o os um uma uns umas de da do das dos com sem no na nos nas em e ao aos para por sobre close detalhe imagem cena plano prato pratos copo "
                    "taca xicara garrafa jarra pote tigela cesta caixa pilha monte porcao pedaco fatia fatias mesa mulher homem pessoa pessoas gente jovem moca rapaz alguem "
                    "senhor senhora muito muita muitos muitas varias varios bem mais belo bela lindo linda grande pequeno fresco fresca frescos frescas quente quentinho "
                    "gelado gelada dourado dourada suculento suculenta cheio cheia peca corte bandeja quilo comida alimento assando grelhando comendo bebendo servindo segurando pegando fazendo preparando "
                    "tomando colocando cru crua novo nova bom boa bebida folha folhas dia belas lindas"))


def _abre_com_outra_coisa(busca, cs: list[str]) -> bool:
    """A primeira palavra de peso não é de nenhum conceito achado («prego perto da batata», «rua pela janela»)? Então o assunto é outro."""
    ts = [t for t in _tokens(busca) if t not in _ABRE and not t.isdigit()]
    if not ts:
        return False
    return ts[0] not in {t for chave, c in catalogo()["indice"]["pt"].items() if c in cs for t in chave}


def _classe(c: str) -> str:
    return str(catalogo()["conceitos"].get(c, {}).get("classe") or "")


NATAL = {"natal", "ceia", "peru", "luzes"}              # quem fala disto pode receber imagem com cara de Natal; os outros, nunca


def entender(x: dict) -> tuple[list[str], str | None]:
    """(conceitos da frase, o principal). O principal é o da palavra falada, quando a busca fala dele; senão o primeiro da busca que é
    coisa (o ambiente só decide sozinho)."""
    busca, palavra = str(x.get("busca") or ""), str(x.get("palavra") or "")
    cs, enganos = _ler(busca)
    do_ingles = not cs and not enganos and bool(x.get("busca_en"))      # «coração de boi» não vira o coração do «beef heart»
    if do_ingles:
        cs = conceitos_de(x["busca_en"], "en")
    if not cs:
        return [], None
    falados = [c for c in conceitos_de(palavra) if c in cs]
    if falados:
        return cs, falados[0]
    if do_ingles or _abre_com_outra_coisa(busca, cs):
        return cs, None
    return cs, next((c for c in cs if "a" not in _classe(c)), cs[0])


def _pede(x: dict, c: str) -> list[tuple[str, ...]]:
    """O que a imagem do conceito `c` tem de mostrar nesta frase: «suco de laranja» não aceita o suco de limão, «salmão» não aceita outro peixe."""
    exige, out = catalogo()["exige"].get(c) or {}, []
    for t in (x.get("busca"), x.get("palavra")) if exige else ():
        termos: dict = {}
        conhece = frozenset(w for chave in catalogo()["indice"]["pt"] for w in chave)
        ts = [_raiz(_como_se_escreve(w, conhece)) for w in _tokens(t)]                      # «salzinho de parrilla» é sal de parrilla
        _ler(" ".join(ts), termos=termos)
        novas = (catalogo().get("exige_hoje") or {}).get(c, ()) if x.get("de_antes") else ()
        out += [exige[k] for i, (n, d) in termos.items() if d == c and (k := tuple(ts[i:i + n])) in exige and k not in novas]
    return out


def _mostra(m: dict, pede: list[tuple[str, ...]]) -> bool:
    return all(any(w.startswith(ps) for w in _tokens(m["pt"])) for ps in pede)


# ---------------------------------------------------------------- a escolha
def _estado(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "apoio_prateleira.json"


def _ler_estado(cfg) -> dict:
    try:
        d = json.loads(_estado(cfg).read_text(encoding="utf-8"))
        return {"usos": dict(d.get("usos") or {}), "fora": dict(d.get("fora") or {})}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"usos": {}, "fora": {}}


def _anotar(cfg, parte: str, ref: str, valor) -> None:
    """Duas montagens anotando juntas: a última vence. É só preferência de escolha, nunca derruba nada."""
    try:
        with _TRAVA:
            d = _ler_estado(cfg)
            d[parte][str(ref)] = valor
            if len(d["usos"]) > USOS_MAX:
                d["usos"] = dict(sorted(d["usos"].items(), key=lambda kv: kv[1][1])[-USOS_MAX:])
            arq = _estado(cfg)
            tmp = arq.with_name(f"{arq.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(arq)
    except (OSError, TypeError, IndexError) as e:
        log.warning("prateleira: o uso de %s não ficou anotado (%s)", ref, type(e).__name__)


def usou(cfg, ref: str, projeto: str) -> None:
    _anotar(cfg, "usos", ref, [projeto, int(time.time())])


def descansar(cfg, ref: str, *, mudou: bool = True) -> None:
    """`mudou` = o endereço não existe mais ou entrega outra coisa; senão foi a rede de agora, e o item volta logo."""
    _anotar(cfg, "fora", ref, int(time.time() + (DESCANSO_S if mudou else DESCANSO_REDE_S)))


NOTA_PERTO = 1.5                                           # a imagem que é mais disto e a que também tem isto: pouco para repetir a mesma em todo filme


# 23/12 (açougue v23 contra o filme feito à mão): o que dá fome é a ação (a mão que tempera, a fumaça na grelha, o vinho caindo na taça); depois a
# comida pronta; por último a coisa parada. A descrição da ficha (`pt`) diz qual é
_RE_ACAO = re.compile(r"\b(sendo|\w{3,}(?:ando|endo|indo)|derramad\w+|caindo|fumaca|vapor|labaredas?|chamas?|faiscas|brasa viva|chapa quente|pinca|maos?)\b")
_RE_PRONTA = re.compile(r"\b(assad|grelhad|dourad|frit|crocant|suculent|gratinad|derretid)\w*\b")


def apetite(m: dict) -> int:
    """0 = a imagem mostra a ação; 1 = a comida pronta, ou o vídeo sem ação na descrição; 2 = a coisa parada."""
    pt = norm(m.get("pt"))
    return 0 if _RE_ACAO.search(pt) else 1 if m.get("tipo") == "video" or _RE_PRONTA.search(pt) else 2


# comidas que são o mesmo assunto na tela: num filme de carne, sal caindo na costela serve; sal caindo no salmão, não
_ASSUNTOS = (frozenset(("carne", "carne_crua", "bife", "corte_boi", "picanha", "costela", "porco", "churrasco", "espeto", "linguica", "carne_moida", "marinada")),
             frozenset(("frango", "peru", "frango_frito", "marinada")), frozenset(("peixe", "camarao", "sushi")))


def _vale_no_filme(assunto) -> set[str]:
    return set(assunto or ()) | {x for g in _ASSUNTOS if g & set(assunto or ()) for x in g}


def comida_da_vez(palavras) -> list[str]:
    """23/12 (o tempero do peru saiu com a mão num bife cru): o produto de que a fala está tratando na última destas palavras, isto é, a última carne,
    ave ou peixe que ela nomeou. Lista de um só, ou vazia."""
    return next(([c] for *_, c in reversed(coisas_ditas(list(palavras), comida=None)) if any(c in g for g in _ASSUNTOS)), [])


def _fora_do_assunto(m: dict, c: str, assunto) -> bool:
    """A imagem responde a «sal», mas o que ela mostra é uma comida de que este filme não trata?"""
    if not assunto or m["conceitos"][0] == c:
        return False
    vale = _vale_no_filme(assunto)
    return any(x not in vale and x != c for x in m["conceitos"] if any(x in g for g in _ASSUNTOS))


_PRATOS = frozenset(x for g in _ASSUNTOS for x in g) - {"marinada"} | {"pizza", "pao", "bolo", "hamburguer", "ovo", "macarrao", "lasanha", "salada", "doces", "biscoito", "sorvete",
                                                                        "cachorro_quente", "sanduiche", "croissant", "salgados", "sopa", "arroz", "feijao", "frios"}


def _outro_prato(m: dict, c: str, da_vez) -> bool:
    """A fala está no peru: «tempero» e «bota pra assar» não mostram bife, ovo nem pizza. A refeição («ceia») é a mesa inteira: fica com a regra dela.
    `aparece` (23/12, o sal rosa com macarrão atrás no filme de carne): a comida que se vê no quadro sem ser o que a ficha oferece."""
    if not da_vez or c == "ceia":
        return False
    vale, ve = _vale_no_filme(da_vez), list(m.get("aparece") or [])
    # o churrasco já diz com que comida ele vale (`so_com`): ali só conta o que se vê sem ter sido oferecido (o hambúrguer na grelha das linguiças)
    return any(x in _PRATOS and x not in vale and x != c for x in (ve if catalogo()["conceitos"].get(c, {}).get("so_com") else [*m["conceitos"], *ve]))


def candidatos(x: dict, *, projeto: str, cfg=None, usados=(), produtos=(), natal_vale: bool = False) -> list[dict]:
    """Os itens que servem para a frase, melhor primeiro. `usados` = refs já no filme. Entre os que servem quase igual
    (até NOTA_PERTO da melhor), o que nenhum filme usou vem antes, primeiro o que mostra a ação (`apetite`); usados todos, o de há mais
    tempo (a mesma imagem não vira a de todo filme); depois a nota, e o resto é sorteado pelo projeto. O que este filme já usou continua sendo o dele. `natal_vale` = quem pergunta não sabe a palavra falada (`responde`
    sobre o EDL já montado): a imagem com cara de Natal não é barrada por isso. `x.assunto` (23/12) = os conceitos que o filme inteiro diz."""
    cs, principal = entender(x)
    if not principal:
        return []
    cat, est, agora = catalogo(), _ler_estado(cfg) if cfg is not None else {"usos": {}, "fora": {}}, time.time()
    # o que o cliente vende não aparece nem de coadjuvante: a brasa com picanha em cima não entra no filme que vende picanha
    vende = vendidos(produtos)
    if principal in vende:
        return []
    de_natal = natal_vale or bool(NATAL & set(cs)) or bool(NATAL & set(conceitos_de(x.get("palavra"))))
    out = []
    # conceito sem item próprio aponta para o parente que não engana (picanha: bife grelhado; chimichurri: ervas frescas)
    onde = principal if cat["por"].get(principal) else str(cat["conceitos"][principal].get("parente") or principal)
    pede = _pede(x, principal)
    for m in cat["por"].get(onde, []):
        meus = set(m["conceitos"])
        if _fora_do_assunto(m, onde, x.get("assunto")) or _outro_prato(m, onde, x.get("da_vez")) or not _mostra(m, pede) or m["id"] in usados or meus & vende or ("natal" in meus and not de_natal):
            continue
        if float(est["fora"].get(m["id"]) or 0) > agora:
            continue
        nota = 2.0 * len(meus & set(cs)) + (1.5 if m["conceitos"][0] == onde else 0.0)
        uso = est["usos"].get(m["id"])
        quando = 0 if not (isinstance(uso, list) and len(uso) == 2) else -1 if uso[0] == projeto else uso[1]
        sorte = hashlib.sha1(f"{projeto}:{m['id']}".encode()).hexdigest()
        out.append((nota, quando, sorte, m))
    melhor = max((nota for nota, *_ in out), default=0.0)
    # entre duas ceias, a do filme de peru é a do assado, não a do pão; entre dois churrascos, o do filme de contrafilé é o do bife
    dito, comidas = set(x.get("assunto") or ()), set((cat["conceitos"].get("ceia") or {}).get("so_com") or ())
    vale = _vale_no_filme(dito)
    longe = lambda m: (m["conceitos"][0] != onde, len(comidas & set(m["conceitos"]) - vale), len(comidas & set(m["conceitos"]) - dito), -len(dito & set(m["conceitos"]))) if dito else ()      # noqa: E731
    # 23/12 (o filme feito à mão tem 14 cenas de comida em vídeo; o do editor, 4 fotos): o vídeo que é disto vem antes de qualquer foto
    # (não vale para o ambiente: em «mão escrevendo» só «mão» é conhecida, e o vídeo de mãos dadas não é disto)
    video = lambda nota, m: m["tipo"] == "video" and "a" not in _classe(principal) and (m["conceitos"][0] == onde or melhor - nota <= NOTA_PERTO)      # noqa: E731
    return [m for *_, m in sorted(out, key=lambda t: (not video(t[0], t[3]), melhor - t[0] > NOTA_PERTO, (t[1] > 0) - (t[1] < 0) if melhor - t[0] <= NOTA_PERTO else 0,
                                                      apetite(t[3]) if t[1] <= 0 else 0, longe(t[3]), t[1] if melhor - t[0] <= NOTA_PERTO else 0, -t[0], t[1], t[2]))]


def responde(ref, x: dict, produtos=(), hoje: bool = False) -> str:
    """22/12 (açougue v15 a v18: a mesa com velas, presa ao projeto pela direção antiga, voltou ao filme por «ceia» depois de a ficha
    perder o conceito): a prateleira de HOJE ainda escolheria a imagem `ref` para esta frase? "" = sim; senão o porquê, em frase curta.
    Só as regras (conceito, `so_com`, produto do cliente, o que a frase exige, Natal): descanso e uso em outros filmes não contam.
    Sem `palavra` (o EDL já montado não a guarda), vale qualquer conceito da busca como principal: na dúvida a imagem fica.
    (conferência de 22/12) Também sem `palavra` a regra do Natal não é aplicada: ela depende da palavra FALADA («presente» dito em
    «presente de Natal»), e sem ela o conserto tirava do filme de Natal a imagem de Natal escolhida hoje para «presente», «biscoito»,
    «mesa posta», «pipoca» e «vela» (11 imagens do acervo). Com a palavra (a direção guardada), a regra vale como na escolha.
    `hoje` (23/12): o filme é do jeito de hoje; sem isso as exigências novas da ficha (`exige_hoje`) não tiram a imagem do filme entregue, nem o conceito que ela
    perdeu (`era`)."""
    cat = catalogo()
    m = cat["itens"].get(str(ref or ""))
    if m is None:
        return "a imagem saiu da prateleira da casa"
    x = {**{k: x.get(k) for k in ("busca", "busca_en", "palavra") if x.get(k)}, **({} if hoje else {"de_antes": True})}
    cs, principal = entender(x)
    if not cs:
        return "a busca não nomeia nada que a prateleira da casa tenha"
    frases = [x] if x.get("palavra") and principal else [x, *({**x, "palavra": cat["conceitos"][c]["nome"]} for c in cs)]
    if any(m["id"] == y["id"] for f in frases for y in candidatos(f, projeto="", produtos=produtos, natal_vale=not x.get("palavra"))):
        return ""
    c = principal or cs[0]
    nome = str(cat["conceitos"][c].get("nome") or c)
    if c in vendidos(produtos) or set(m["conceitos"]) & vendidos(produtos):
        return f"«{nome}» é o que o cliente vende: só a gravação mostra"
    onde = c if cat["por"].get(c) else str(cat["conceitos"][c].get("parente") or c)
    if not hoje and set(m.get("era") or []) & {onde, *cs}:     # o conceito que a ficha perdeu na revisão de 23/12: no filme entregue ela fica
        return ""
    if onde in m["conceitos"] and cat["conceitos"][onde].get("so_com"):
        return f"«{nome}» é a comida, e a imagem não mostra comida"
    if onde not in m["conceitos"]:
        return f"a imagem não é mais de «{nome}» na prateleira da casa"
    return f"a prateleira da casa não escolheria esta imagem para «{nome}»"


def achado(m: dict) -> dict:
    """A ficha da prateleira na cara de um achado de banco (provedores.Provedor._achado)."""
    f = catalogo()["fontes"][m["fonte"]]
    return {"provedor": PROVEDOR, "id": m["id"], "tipo": m["tipo"], "url_previa": None, "url_arquivo": m["url"], "w": m["w"], "h": m["h"],
            "dur": m.get("dur"), "licenca": m["licenca"], "autor": m.get("autor") or f["nome"], "pagina": m["pagina"], "tags": m.get("en") or "", "ia": False,
            "sha256": m["sha256"], "declaracao_url": f["declaracao"],
            "variantes": [{"url": m["url"], "w": m["w"], "h": m["h"], "mb": round(m["bytes"] / (1 << 20), 1)}]}


# a fala diz a ação, e a prateleira guarda a coisa: «bota pra assar» é forno, «jogou, temperou» é tempero
_VERBOS = {v: c for c, vs in {"forno": "assar assa assando assado assada assou", "temperos": "tempera temperou temperando tempere",
                                    "churrasco": "grelhar grelhou grelhando", "cortar": "corta cortou cortado fatiado fatiou"}.items() for v in vs.split()}
# de sentido fraco, só a cozinha: «massa», «hora», «conta» e «caminho» na fala quase nunca são a coisa
_DE_COZINHA = frozenset(("forno", "cortar", "cozinhar", "marinada", "fogo", "mesa_posta", "salgados"))
_FIM_FALADO = re.compile(r"z?inh[ao]s?$|z?a(?:o|os)$")


def _como_se_escreve(w: str, conhece: frozenset) -> str:
    """«temperozinho», «salzinho» e «churrascão» ditos na fala são tempero, sal e churrasco. Palavra que o dicionário já tem («salsinha»,
    «coxinha», «limão») e a que não vira nenhuma conhecida ficam como estão."""
    if w in conhece:
        return w
    d = _FIM_FALADO.sub("", w)
    if d == w or len(d) < 3:
        return w
    d = d[:-2] + "c" if d.endswith("qu") else d
    return next((x for x in (d, d + "o", d + "a", d + "e") if x in conhece), w)


# comida sem `parte` na ficha do conceito
_COMIDAS = frozenset(("churrasco", "brasa", "carne_crua", "costela", "espeto", "batata_frita", "ceia", "cerveja", "panela", "frigideira", "fogao", "cafe_da_manha", "carne_moida", "frango_frito",
                      "cachorro_quente", "sanduiche", "chimichurri", "pure", "lasanha", "croissant", "sopa", "drinque", "sushi", "corte_boi", "couve_flor", "molho", "refrigerante", "cha",
                      "doces")) | _DE_COZINHA
# «calça vinho», «blusa café», «cor chocolate», «esmalte uva»: é a cor da peça, não a comida
_TEM_COR = frozenset(_tokens("cor tom calca blusa camisa camiseta vestido saia short bermuda jaqueta casaco sapato tenis bolsa sandalia cinto roupa look batom esmalte cabelo parede "
                             "tinta sofa cadeira cortina tecido couro"))


def _de_comer(c: str) -> bool:
    return c in _COMIDAS or catalogo()["conceitos"].get(c, {}).get("parte") in ("comida", "planta")


def _e_cor(toks: list[str], i: int) -> bool:
    return any(t in _TEM_COR for t in toks[max(0, i - 2):i]) and (i < 1 or toks[i - 1] not in _DE)


def filme_de_comida(palavras, pedido: dict | None = None) -> bool | None:
    """23/12: o filme é de comida? Quem diz primeiro é o pedido (o ramo do cliente); sem ele, a fala que nomeia duas comidas diferentes. None: não se sabe."""
    from motor.etapas import tipografia
    ramos = tipografia.assuntos_do_filme(pedido)
    if ramos:
        return "comida" in ramos
    return True if len({c for *_, c in coisas_ditas(list(palavras), comida=None) if _de_comer(c)}) >= 2 else None


def coisas_ditas(palavras: list, comida: bool | None = True) -> list[tuple[int, int, str]]:
    """23/12: tudo o que a fala nomeia e a prateleira mostra, na ordem: [(1a palavra, quantas, conceito)]. Ao contrário de `busca_na_fala`,
    vale também a cozinha (forno, cortar, cozinhar); gente, lugar e sentimento não. «pós-ceia» não é a ceia.
    `comida` (ver `filme_de_comida`): só no filme de comida «corta» é faca e «assa» é forno; no filme de outro ramo nem o nome de comida vale
    (a barbearia que corta não é alho na tábua). None = não se sabe: vale a coisa, não a ação. Comida que é cor («blusa café») nunca vale."""
    cat, toks, dono = catalogo(), [], []
    conhece = frozenset(t for chave in cat["indice"]["pt"] for t in chave)
    for i, w in enumerate(palavras):
        for t in _palavras(w) if not norm(w).startswith(("pos ", "pre ", "pos-", "pre-")) else ["-"]:
            toks.append(_raiz(_como_se_escreve(t, conhece) if _raiz(t) not in conhece else t))
            dono.append(i)
    termos: dict = {}
    _ler(" ".join(toks), termos=termos)
    lidas = {j for i, (n, _) in termos.items() for j in range(i, i + n)}
    if comida:
        termos.update({i: (1, _VERBOS[t]) for i, t in enumerate(toks) if t in _VERBOS and i not in lidas and _VERBOS[t] in cat["conceitos"]})
    out = []
    for i, (n, c) in sorted(termos.items()):
        x = cat["conceitos"][c]
        if n == 1 and toks[i].startswith("temperad"):          # «já vem temperado» é como o produto é, não alguém temperando
            continue
        if _de_comer(c) and (comida is False or _e_cor(toks, i)) or c in _DE_COZINHA and not comida:
            continue
        if (not _classe(c) or c in _DE_COZINHA) and (cat["por"].get(c) or x.get("parente")):
            out.append((dono[i], dono[min(len(dono), i + n) - 1] - dono[i] + 1, c))
    return out


def busca_na_fala(texto) -> dict | None:
    """A fala crua (sem frase do diretor: o conserto) nomeia algo daqui? Só conceito que não engana sozinho: gente, ambiente e palavra de
    dois sentidos («conta», «hora», «amor») ficam de fora."""
    cat = catalogo()
    termos, ts, dito = {}, _tokens(texto), {}
    achados, _ = _ler(texto, termos=termos)
    for i, (n, c) in termos.items():                        # «ovo frito» segue como foi dito: a imagem tem de ser de ovo frito
        if tuple(ts[i:i + n]) in cat["exige"].get(c, {}):
            dito.setdefault(c, " ".join(ts[i:i + n]))
    cs = [c for c in achados if not _classe(c) and (cat["por"].get(c) or cat["conceitos"][c].get("parente"))]
    return {"busca": " ".join(dito.get(c) or cat["conceitos"][c]["nome"] for c in cs[:2]), "busca_en": cat["conceitos"][cs[0]]["en"][0]} if cs else None


# ---------------------------------------------------------------- o que o diretor lê
def nomes(teto_tokens: int = 300) -> str:
    """Os conceitos que a prateleira TEM, na ordem do arquivo (os mais falados primeiro), até caber no teto."""
    from motor.cerebro import orcamento
    cat = catalogo()
    quais = [x["nome"] for c, x in cat["conceitos"].items() if cat["por"].get(c)]
    todos = len(quais)
    while quais and orcamento.estimar_tokens(", ".join(quais)) > teto_tokens:
        quais.pop()
    return ", ".join(quais) + (f" e mais {todos - len(quais)}" if quais and len(quais) < todos else "")
