"""30/12: o grafismo que o dono DESCREVE no pedido vai para a tela, e a conferência olha se foi.

Por que existe (prova com o pedido real do comunicado): o texto listava o título «COMUNICADO IMPORTANTE: ESCALA 5x2», o calendário com X e a
etiqueta «FECHADO: DOMINGOS E FERIADOS», o cartão «SÁBADO: DE 15h -> AGORA ATÉ 18h24» com relógio, o coração da equipe e a barra com os ícones
das redes. O diretor escreveu metade; o encaixe tirou tudo («o rosto ocupa todos os lugares dele, e a fala não diz isso») e a conferência deu
«2 de 2 atendidos», porque o leitor do pedido só conhecia logo, @, música, velocidade e formato. O filme saiu «sem nada do que falei».

O que faz, sem custo de API:
- `ler(texto)`: os itens de tela do pedido (tipo, texto entre aspas, redes), um por frase que fala de elemento gráfico;
- `no_edl(edl, telas)`: põe cada um no filme, na palavra que ele acompanha, com o modelo `quadro_pedido` do kit (o título vira o gancho). O que o
  diretor pôs repetindo o mesmo texto sai. Nunca depende do diretor lembrar;
- `presente(edl, valor)`: a conferência (pedido.atende) olha o EDL.
Funções puras. Quem chama: pedido.ler, direcao.pedido_para_resolver (`_telas`), resolvedor._grade.
"""
from __future__ import annotations

import re
import unicodedata

MODELO = "quadro_pedido"
MAX_TELAS = 8
DUR = {"calendario": 2.8, "relogio": 3.4, "coracao": 2.4, "redes": 3.0, "aviso": 2.6}
MIN_S = 1.6                                    # menos que isto ninguém lê o painel
TITULO_S = 2.6
REDES = ("instagram", "tiktok", "youtube", "facebook", "whatsapp")


def _n(t) -> str:
    s = unicodedata.normalize("NFD", str(t or "").lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def _toks(t) -> list[str]:
    return re.findall(r"[a-z0-9]+", _n(t))


_ASPAS = re.compile(r"[\"“”]([^\"“”\n]{1,90})[\"“”]|«([^»\n]{1,90})»|(?<!\w)'([^'\n]{3,90})'(?!\w)")
_SETA = re.compile(r"\s*(?:->|=>|[➔→➜➡»]\ufe0f?)\s*")
_GRAFICO = re.compile(r"\b(?:titulos?|letreiros?|motion|icones?|card|cards|cartao|cartoes|barra|tag|selo|placa|quadro|banner|tarja|elementos? visua\w+|elementos? grafic\w+"
                      r"|grafismos?|calendario|relogio|textos? (?:na tela|animad\w+|grande\w*)|na tela|escrit[oa]s?|escrev\w+)\b")
# seção que fala de legenda, fonte, corte ou som: aspas ali são exemplo de palavra ou de fala, não grafismo
_NAO_GRAFICO = re.compile(r"\b(?:legendas?|fonte:|sans|palavras?.chave|sfx|efeitos? sonoros?|trilha|jump cut|corte seco|gaguejos?|fala positiva|falas? sobre)\b")
_NEGA = re.compile(r"\b(?:sem|nao (?:quero|coloc\w*|poe|ponha|precisa|bota|us[ae]\w*)|tir\w+|remov\w+|apag\w+|retir\w+)\b")
# Duas leituras (30/12, revisão). O pedido do COMEÇO descreve um filme que ainda não existe: aspas junto de elemento gráfico são para criar,
# menos a correção de grafia e a descrição do que já está escrito na cena. O AJUSTE fala de um filme pronto: queixa e elogio também citam o
# texto entre aspas, então só vale ordem direta de pôr, dita ANTES do elemento.
_MANDA = re.compile(r"\b(?:insir\w+|inser\w+|exib\w+|mostr\w+|coloc\w+|coloqu\w+|poe|ponh\w+|cri[ae]\w*|escrev\w+|adicion\w+|bot[ae]\w*|quer\w*|fa[zc]\w*|ger[ae]\w*|us[ae]\w*"
                    r"|aparec\w+|inclu\w+|mont[ae]\w*|anim\w+|entra\w*|precis\w+|mand[ae]\w*|deix[ae]\w*|com|titulo|tag|card|cartao|selo|barra)\b|^\W*\[[^\]]+\]|:\s*$")
_ORDEM = re.compile(r"\b(?:insir\w+|insere|inserir|coloca|colocar|coloque|coloquem|poe|por na tela|ponha|bota|bote|botar|adicion\w+|inclui|inclua|incluir|cria|crie|criar|escreve|escreva"
                    r"|escrever|quero|queria|faz|faca|fazer|manda|mande|exib[ae]|acrescent\w+)\b")
_CENA = re.compile(r"\b(?:diz(?:endo)?|esta(?:va)? escrit\w+|ta escrit\w+|tem (?:um|uma|o|a) \w+ escrit\w+|cert[oa]|errad\w+|corrig\w+|corret\w+)\b")
_QUEIXA = re.compile(r"\b(?:cert[oa]|errad\w+|corrig\w+|corret\w+|maior|menor|mais (?:tempo|alto|baixo)|sumi\w+|some|cortad\w+|ficou|apareceu|saiu|diz)\b")
_TROCA = re.compile(r"\b(?:troc\w+|troqu\w+|mud\w+|alter\w+)\b")
_NO_FECHO = re.compile(r"\bn[oa] (?:fecho|final|fim|encerramento|assinatura)\b")
_ROTULO = re.compile(r"^\W*\[([^\]\n]{3,40})\]")
_NOME = {"titulo": "título", "calendario": "calendário", "relogio": "relógio", "coracao": "coração", "redes": "barra das redes", "aviso": "texto"}
_PALAVRA_TIPO = {"titulo": r"titulos?", "calendario": r"calendario", "relogio": r"relogio|cartao d[eo] horario", "coracao": r"coracao|aperto de mao",
                 "redes": r"barra|icones? d[ae]s? redes|redes sociais", "aviso": r"(?!)"}


def _frases(texto: str, inicial: bool = True) -> list[str]:
    """Linha a linha; dentro da linha, frase a frase, sem partir o que está entre aspas."""
    out = []
    for linha in str(texto or "").splitlines():
        guard = _ASPAS.sub(lambda m: re.sub(r"[.;!?]", "\0", m[0]), linha)
        partes, ini = [], 0
        for m in re.finditer(r"[.;!?]+(?=\s|$)", guard):
            partes.append(linha[ini:m.end()])
            ini = m.end()
        partes.append(linha[ini:])
        rot = _ROTULO.match(linha)
        soltas = [q for p in partes for q in _por_elemento(p, inicial)]
        out += [(f"[{rot[1]}] " if rot and k and p.strip() else "") + p for k, p in enumerate(soltas) if p.strip()]
    return out


_NOVO = r"(?:no (?:final|fim|fecho)\W+|depois\W+|tambem\W+)?(?:com )?(?P<art>um |uma |o |a )?(?:barra|cartao|card|icones?|titulo|calendario|relogio|selo|tag|texto)\b"
_OUTRO = re.compile(r"(?:,?\s+e\s+|,\s+)(?=" + _NOVO + ")")


def _por_elemento(frase: str, inicial: bool = True) -> list[str]:
    """«um título "OFERTA DO DIA" e no final uma barra com as redes»: dois elementos numa frase só viram dois pedaços."""
    n, ini, out = _n(frase), 0, []
    if len(n) != len(frase):
        return [frase]
    for m in _OUTRO.finditer(n):
        resto = frase[m.end():]
        if not ((_aspas(resto) if inicial else m["art"] in ("um ", "uma ")) or sum(r in n[m.end():] for r in REDES) >= 2):
            continue                                       # no começo separa o que traz o próprio texto (ou as redes); no ajuste, só o elemento NOVO
        if _GRAFICO.search(n[ini:m.start()]) and _aspas(frase[ini:m.start()]):
            out.append(frase[ini:m.start()])
            ini = m.end()
    return [out[0], *("insira " + x for x in [*out[1:], frase[ini:]])] if out else [frase]      # a ordem («quero...») vale para os dois


def _aspas(frase: str) -> list[str]:
    out = []
    for m in _ASPAS.finditer(frase):
        t = " ".join(next(g for g in m.groups() if g).split())
        antes = _n(frase[:m.start()])[-14:]
        if len(re.sub(r"\W", "", t)) < 3 or re.search(r"\b(?:ex|exemplo|tipo|como)\W*$", antes):
            continue                                       # «X» vermelho e exemplo não são texto da tela
        out.append(t)
    return out


def _horas(t: str) -> float | None:
    m = re.search(r"\b(\d{1,2})\s*(?:h|:)\s*(\d{2})?\b", _n(t)) or re.search(r"\b(\d{1,2})\s*(?:horas?)\b", _n(t))
    if not m:
        return None
    h = int(m[1]) + (int(m[2]) / 60 if m.re.groups > 1 and m[2] else 0)
    return round(h, 3) if h < 24.01 else None


def _tipo(n: str, frase: str, aspas: list[str]) -> str | None:
    if re.search(r"\b(?:barra|icones?|redes)\b", n) and sum(r in n for r in REDES) >= 2:
        return "redes"
    if "calendario" in n:
        return "calendario"
    if any(_SETA.search(a) and _horas(a) is not None for a in aspas) or (re.search(r"\brelogio\b", n) and aspas):
        return "relogio"
    if re.search(r"\btitulos?\b", n) and aspas:
        return "titulo"
    if re.search(r"\b(?:coracao|aperto de mao)\b", n) and re.search(r"\b(?:icones?|elementos?|motion|grafismos?|selo)\b", n):
        return "coracao"
    return "aviso" if aspas else None


def ler(texto: str | None, inicial: bool = True) -> list[dict]:
    """[{tipo, texto, linhas..., redes}] na ordem do pedido. Frase sem elemento gráfico, seção de legenda ou de corte e frase que NEGA ficam fora."""
    out, vistos = [], set()
    for frase in _frases(texto or "", inicial):
        n = _n(_ASPAS.sub(" ", frase))
        aspas = _aspas(frase)
        g = _GRAFICO.search(n)
        if not g or _NAO_GRAFICO.search(n) or _NEGA.search(n[max(0, g.start() - 28):g.start() + 1]):
            continue
        ate = next((m.start() for m in _ASPAS.finditer(frase)), len(frase))
        if inicial:
            if _CENA.search(n) or not _MANDA.search(n):
                continue
        else:
            o = _ORDEM.search(_n(frase))
            if _QUEIXA.search(n) or not (_TROCA.search(n) or (o and o.start() < min(ate, g.start() if g.start() < ate else ate) + 1)):
                continue
        tipo = _tipo(n, frase, aspas)
        if not inicial and _TROCA.search(n):
            if tipo != "titulo":
                continue                                   # trocar um texto que já está no filme é do ajuste, não painel novo
            aspas = aspas[-1:]                             # «muda o título "A" para "B"»: vale o B
        if tipo == "aviso" and (_NO_FECHO.search(n) or re.search(r"r\$|\d,\d{2}\b", _n(aspas[0]))):
            continue                                       # o texto do fecho e o preço têm caminho próprio
        rot = _ROTULO.match(frase)
        rot = rot[1].strip() if rot else None
        if tipo is None:
            continue
        v: dict = {"tipo": tipo}
        if tipo == "redes":
            v["redes"] = [r for r in sorted((r for r in REDES if r in n), key=n.index)]
            v["texto"] = next((a for a in aspas if a.startswith("@")), None) or (aspas[0] if aspas else "")
        else:
            t = aspas[0] if aspas else (rot if tipo in ("calendario", "coracao") and rot else None)
            if t and not aspas:
                t = t.upper()                              # o rótulo da seção do pedido, escrito como os outros textos da tela
            if not t:
                continue                                   # sem texto e sem rótulo: é conversa solta; o diretor decide
            v["texto"] = t
        if tipo == "titulo" and re.search(r"\b(?:fundo|placa|tarja|translucid\w+|caixa)\b", n):
            v["placa"] = True
        if tipo == "aviso":
            m = re.search(r"\bicones? d[eo]a?s? (?:um |uma )?([a-z]+)", n)
            if m:
                v["icone"] = m[1]
        if any(x["tipo"] == "titulo" for x in out) and tipo == "titulo":
            v["tipo"] = "aviso"                            # um título de abertura só
        if not inicial and _TROCA.search(n):
            v["troca"] = True
        ch = (v["tipo"], _n(v["texto"]))
        if ch not in vistos:
            vistos.add(ch)
            out.append(v)
    return out[:MAX_TELAS]


def rotulo(v: dict) -> str:
    """Como o dono lê o item na lista do pedido."""
    nome = _NOME[v["tipo"]]
    return f"Na tela, {nome}" + (f": «{v['texto']}»" if v.get("texto") else "")


def itens(texto: str | None, inicial: bool = True) -> list[dict]:
    """Os itens do pedido vivo (pedido.ler). As palavras-chave da legenda vão junto: o projeto de antes, sem o item, sai igual ao refazer."""
    ch = palavras_chave(texto)
    chaves = [{"id": "palavras_chave", "texto": "Legenda com cor só em: " + ", ".join(ch), "tipo": "restricao", "campo": "chaves", "possivel": True,
               "valor": ch, **({"soma": True} if re.search(r"\b(?:tambem|alem d\w+|mais)\b", _n(_ASPAS.sub(" ", texto or ""))) and not inicial else {})}] if ch else []
    return chaves + [{"id": f"tela_{k + 1}", "texto": rotulo(v), "tipo": "restricao", "campo": "tela", "possivel": True, "valor": v} for k, v in enumerate(ler(texto, inicial))]


def ja_no_filme(v: dict, telas: list[dict], gancho: str = "") -> bool:
    """Ajuste que só CITA o que já está na tela («faz o título "OFERTAS" durar mais»): não é elemento novo nem título mais curto."""
    alvo = _toks(v.get("texto"))
    escritos = [t.get("texto") for t in telas if t["tipo"] == v["tipo"]] + ([gancho] if v["tipo"] == "titulo" else [])
    return bool(alvo) and not v.get("troca") and any(f" {' '.join(alvo)} " in f" {' '.join(_toks(e))} " for e in escritos)


def negados(texto: str | None, telas: list[dict]) -> list[int]:
    """Quais telas o pedido novo manda tirar («tira o calendário», «sem a barra das redes», «tira o "FECHADO..."»)."""
    fora = []
    for f in _frases(texto or ""):
        n = _n(f)
        for m in _NEGA.finditer(n):
            resto = n[m.end():m.end() + 60]
            for k, v in enumerate(telas):
                t = _toks(v.get("texto"))
                if re.match(rf"[^.;,]{{0,22}}\b(?:{_PALAVRA_TIPO[v['tipo']]})\b", resto) or (len(t) > 1 and " ".join(t) in " ".join(_toks(n[m.end():]))):
                    fora.append(k)
    return sorted(set(fora))


# ---------------------------------------------------------------- as palavras-chave da legenda
_PEDE_CHAVE = re.compile(r"\b(?:palavras?.chave|destaques?(?: automatic\w+)?|destac\w+|destaque)\b")


def palavras_chave(texto: str | None) -> list[str]:
    """As palavras que o dono mandou destacar na legenda («nas palavras-chave: "5x2", "SÁBADO"...»). Três ou mais entre aspas: é lista, não exemplo."""
    for f in _frases(texto or ""):
        if _PEDE_CHAVE.search(_n(_ASPAS.sub(" ", f))) and not _NEGA.search(_n(f)[:40]):
            ps = _aspas(f)
            if len(ps) >= 3:
                return ps[:20]
    return []


def _fala_da_chave(c: str) -> list[list[str]]:
    """Como a palavra-chave é dita: «5x2» = 5 por 2; «18h24» = 18 e 24, 6 horas e 24."""
    n = _n(c)
    m = re.fullmatch(r"\s*(\d+)\s*x\s*(\d+)\s*", n)
    if m:
        return [[m[1], "por", m[2]], [m[1], "x", m[2]], [f"{m[1]}x{m[2]}"]]
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:h|:)\s*(\d{2})?\s*", n)
    if m:
        hs = {m[1], str(int(m[1]) % 12 or 12)}
        fim = [["e", m[2]], [m[2]]] if m[2] and int(m[2]) else [[]]
        return [[h, *(["horas"] if w else []), *f] for h in sorted(hs) for w in (1, 0) for f in fim if w or f] + [_toks(c)]
    return [_toks(c)]


def destacar(edl: dict, chaves: list[str]) -> int:
    """NO LUGAR: na legenda, SÓ as palavras que o dono listou levam a cor. Antes a cor passeava por toda palavra falada, «NÉ» e «TÁ» incluídos.
    -> quantas palavras ficaram marcadas (0: nenhuma dita; a legenda segue como estava)."""
    pal = (edl.get("legendas") or {}).get("palavras") or []
    toks = [("".join(_toks(w[2]))) for w in pal]
    marca: set[int] = set()
    igual = lambda a, b: a == b or (len(b) >= 5 and len(a) >= 4 and a.rstrip("s") == b.rstrip("s"))                 # noqa: E731
    for c in chaves:
        partes = [c] if len(_toks(c)) < 3 else [c, *re.split(r"\s+[eE]\s+", c)]       # «DOMINGOS E FERIADOS»: junto ou cada um na sua frase
        for alvo in [a for p in partes for a in _fala_da_chave(p) if a]:
            for i in range(len(toks) - len(alvo) + 1):
                if all(igual(toks[i + k], a) for k, a in enumerate(alvo)):
                    marca |= set(range(i, i + len(alvo)))
    if not marca:
        return 0
    for i, w in enumerate(pal):
        while len(w) < 4:
            w.append(0)
        w[3] = 1 if i in marca else 0
    edl.setdefault("origem", {})["chaves_do_dono"] = list(chaves)
    return len(marca)


# ---------------------------------------------------------------- no filme
def _textos(m: dict) -> list[str]:
    p = m.get("props") or {}
    crus = [p.get(k) for k in ("titulo", "sub", "texto", "sobre", "antes", "agora", "apoio", "arroba", "sobrelinha")]
    for k in ("linhas", "partes", "cta"):
        crus += p.get(k) if isinstance(p.get(k), list) else [p.get(k)]
    return [str(x) for x in crus if isinstance(x, str) and x.strip()]


def ficou_de_fora(edl: dict, v: dict) -> bool:
    """O filme é curto demais para mais este elemento (`no_edl` avisou): a conferência informa e não segura a entrega."""
    return rotulo(v) in ((edl.get("origem") or {}).get("telas_de_fora") or [])


def presente(edl: dict, v: dict) -> bool:
    """O elemento pedido está no EDL: o painel dele, ou o texto dele escrito inteiro numa camada (a barra das redes e o desenho só valem no painel)."""
    alvo = _toks(v.get("texto"))
    for m in edl.get("motion") or []:
        if not isinstance(m, dict):
            continue
        p = m.get("props") or {}
        tem = [t for x in _textos(m) for t in _toks(x)]
        if m.get("modelo") == MODELO and v["tipo"] in (p.get("tipo"), p.get("pedido")) and all(t in tem for t in alvo):
            return True
        if v["tipo"] in ("titulo", "aviso") and alvo and str(m.get("modelo") or "").startswith(("gancho", "rotulo", "palavra", "carimbo", "cartao", "fecho")) \
                and all(t in tem for t in alvo):
            return True
    return False


_DIAS = {"segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"}
_SOLTAS = {"de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "na", "no", "ate", "agora", "com", "para", "pra", "por", "um", "uma", "h", "nossa",
           "nosso", "siga", "todos", "todas"}


def _pistas(v: dict) -> set[str]:
    """O que a fala costuma dizer na hora deste elemento."""
    if v["tipo"] == "redes":
        return set(v.get("redes") or ()) | {"siga", "segue", "redes"}
    ps = {t for t in _toks(v.get("texto")) if t not in _SOLTAS}
    for m in re.finditer(r"\b(\d{1,2})\s*(?:h|:)\s*(\d{2})?", _n(v.get("texto"))):
        ps |= {m[1], str(int(m[1]) % 12 or 12), "horas"} | ({m[2]} if m[2] else set())      # «18h24» é dito «6 horas e 24»
        ps -= {f"{m[1]}h{m[2] or ''}"}
    return ps


def _casa(p: str, pistas: set[str]) -> str | None:
    for x in pistas:
        if p == x or (len(x) >= 5 and len(p) >= 5 and p[:max(5, len(x) - 3)] == x[:max(5, len(x) - 3)]):
            return x                                       # «descansando» e «descanso», «domingo» e «domingos»
    return None


def _quando(v: dict, palavras: list, de: float, ate: float) -> float | None:
    """O instante em que a fala diz o que o elemento mostra: a janela de 3 s com mais pistas; empate, a primeira."""
    pistas = _pistas(v)
    bate = [(float(w[0]), x) for w in palavras if de <= float(w[0]) < ate for t in _toks(w[2]) for x in [_casa(t, pistas)] if x]
    # hora dita é o ponto forte: sozinho, «sábado» de outra frase não puxa o cartão do horário
    nota = lambda t0: len({x for t, x in bate if t0 <= t < t0 + 3.0})                          # noqa: E731
    return max(bate, key=lambda b: (nota(b[0]), -b[0]))[0] if bate else None


def _linhas(t: str, larga: int = 22) -> list[str]:
    ps = " ".join(t.split()).split()
    if len(" ".join(ps)) <= larga or len(ps) < 2:
        return [" ".join(ps)]
    k = min(range(1, len(ps)), key=lambda i: abs(len(" ".join(ps[:i])) - len(" ".join(ps[i:]))) + 20 * (_n(ps[i - 1]) in _SOLTAS))
    return [" ".join(ps[:k]), " ".join(ps[k:])]


def props(v: dict, icone=None) -> dict:
    """As props do `quadro_pedido` com o texto do dono, como ele escreveu."""
    t, sobre = str(v.get("texto") or "").strip(), None
    p: dict = {"tipo": v["tipo"]}
    if v["tipo"] == "redes":
        return {**p, "redes": list(v.get("redes") or []), "linhas": [t] if t else []}
    m = re.match(r"^([^:]{2,24}):\s+(\S.*)$", t)
    if m:
        sobre, t = m[1].strip(), m[2].strip()
    if v["tipo"] == "relogio":
        partes = [x for x in _SETA.split(t) if x.strip()]
        antes, agora = (partes[0], partes[-1]) if len(partes) > 1 else (None, t)
        h0, h1 = _horas(antes or ""), _horas(agora)
        return {**p, "sobre": sobre, "antes": antes, "agora": agora, **({"horas": [h0 if h0 is not None else max(0.0, h1 - 3), h1]} if h1 is not None else {})} \
            if antes else {"tipo": "aviso", "sobre": sobre, "linhas": _linhas(agora), "icone": "assets/elementos/icones/clock.svg", "pedido": "relogio"}
    out = {**p, "sobre": sobre, "linhas": _linhas(t)}
    if v["tipo"] == "aviso" and v.get("icone") and icone:
        arq = icone(v["icone"])
        if arq:
            out["icone"] = arq
    return out


def _titulo(edl: dict, v: dict) -> None:
    """O título de abertura com as palavras do dono: «COMUNICADO IMPORTANTE: ESCALA 5x2» = duas linhas brancas e a última na cor da marca."""
    from motor.etapas.resolvedor import com_destaque, linhas_do_titulo
    partes = [x.strip() for x in re.split(r":\s+|\s+[|]\s+", v["texto"]) if x.strip()]
    if len(partes) == 2 and v.get("placa") and max(map(len, partes)) <= 24:
        ls = [partes[0], f"*{partes[1]}*"]                 # no painel, cada parte numa linha: baixo o bastante para caber embaixo do rosto
    elif len(partes) > 1:
        ls = linhas_do_titulo(partes[:-1], teto=2) + [f"*{partes[-1]}*"]
    else:
        ls = com_destaque(linhas_do_titulo(partes, teto=3))
    g = next((m for m in edl["motion"] if m.get("id") == "gancho"), None)
    if g is None:
        g = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": TITULO_S, "props": {"y": 0.42, "modo": "quadro0", "cantos": False}}
        edl["motion"].insert(0, g)
    g["ate"] = round(max(float(g["ate"]), float(g["de"]) + TITULO_S), 3)
    p = g["props"]
    for k in ("troca", "batidas", "sobrelinha", "tamanho"):
        p.pop(k, None)
    p.update(linhas=ls, maximo={1: 240, 2: 190, 3: 150}.get(len(ls), 110) if len(partes) != 2 or len(ls) != 2 else 116)
    if v.get("placa"):
        g.pop("atras", None)                               # painel atrás da pessoa não se lê
        p.update(placa=True, cantos=False)


def _repete(m: dict, v: dict) -> bool:
    """A camada do diretor que diz o mesmo que o painel (ou o desenho solto do mesmo assunto)."""
    if m.get("modelo") == MODELO or str(m.get("modelo") or "").startswith(("fecho", "gancho", "legenda", "transicao", "chip", "placar", "produto")):
        return False
    ts = [t for x in _textos(m) for t in _toks(x) if t not in _SOLTAS]
    pistas = _pistas(v) | set(_toks(v.get("texto")))
    return bool(ts) and all(_casa(t, pistas) or re.fullmatch(r"\d{1,2}h\d{0,2}", t) or t == "nossas" for t in ts)


def no_edl(edl: dict, telas: list[dict], *, icone=None) -> list[str]:
    """NO LUGAR. Põe no filme cada elemento que o dono descreveu. -> avisos. Filme sem tela pedida: nada muda."""
    from motor.etapas import camadas as CAM
    from motor.etapas.montagem import texto_caixas as TC
    if not telas or not isinstance(edl.get("motion"), list):
        return []
    avisos: list[str] = []
    fim = min([float(m["de"]) for m in edl["motion"] if str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho"] + [float(edl.get("duracao") or 0)])
    for m in [m for m in edl["motion"] if m.get("modelo") == MODELO]:
        CAM.tirar(edl, m)                                  # a segunda passada refaz: nunca duplica
    tit = next((v for v in telas if v["tipo"] == "titulo"), None)
    if tit:
        _titulo(edl, tit)
    g = next((m for m in edl["motion"] if m.get("id") == "gancho"), None)
    ini = float(g["ate"]) + 0.1 if g else 0.2
    palavras = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if len(w) >= 3]
    quadros = [v for v in telas if v["tipo"] != "titulo"]
    tempos = [_quando(v, palavras, ini, fim) for v in quadros]
    for k, t in enumerate(tempos):                         # o que a fala não diz entra na ordem do pedido, entre os vizinhos
        if t is None:
            a = max([x for x in tempos[:k] if x is not None], default=ini)
            b = min([x for x in tempos[k + 1:] if x is not None and x > a], default=fim)
            tempos[k] = a + (b - a) * 0.5
            avisos.append(f"{rotulo(quadros[k])}: a fala não diz isso; entrou em {tempos[k]:.1f} s, na ordem do pedido".replace(".", ",", 1))
    ordem = sorted(range(len(quadros)), key=lambda k: tempos[k])
    # cabe todo mundo: de trás para a frente, ninguém começa tão tarde que o seguinte fique sem tempo; e da frente para trás, sem cruzar
    teto = fim
    for k in reversed(ordem):
        tempos[k] = min(tempos[k], teto - MIN_S)
        teto = tempos[k] - 0.12
    livre = ini
    postos: list[dict] = []
    fora: list[str] = []
    for i, k in enumerate(ordem):
        v = quadros[k]
        de = max(livre, tempos[k] - 0.1)
        prox = max(tempos[ordem[i + 1]] - 0.22, de + MIN_S) if i + 1 < len(ordem) else fim
        ate = min(de + DUR[v["tipo"]], prox, fim)
        if ate - de < MIN_S - 0.3:
            avisos.append(f"{rotulo(v)}: não sobrou tempo no filme para ler; ficou de fora")
            fora.append(rotulo(v))
            continue
        m = {"id": f"pedido_{k + 1}", "modelo": MODELO, "de": round(de, 3), "ate": round(ate, 3), "props": props(v, icone)}
        m["props"]["y"] = TC.y_do_quadro(m["props"])       # embaixo do rosto; o passo do rosto confere e, se preciso, manda para o alto
        postos.append(m)
        livre = ate + 0.12
        for o in [o for o in edl["motion"] if _repete(o, v)]:
            CAM.tirar(edl, o)
    fm = edl.get("formato") or {}
    W, H = int(fm.get("w") or 1080), int(fm.get("h") or 1920)
    for m in postos:
        cx = TC.caixa_quadro(m["props"], W, H)
        for o in list(edl["motion"]):
            c2 = TC.caixa_camada(o, W, H) if o.get("modelo") not in ("gancho", MODELO) else None
            if c2 and float(o["de"]) < m["ate"] and float(o["ate"]) > m["de"] and TC.sobrepoe(cx, c2):
                CAM.tirar(edl, o)
                avisos.append(f"{o.get('id')} saiu: o elemento que o dono pediu ocupa o lugar dele")
        edl["motion"].append(m)
        edl.setdefault("sfx", []).append({"t": m["de"], "som": "chip", "g": -9, "pan": 0})
    if fora:
        edl.setdefault("origem", {})["telas_de_fora"] = fora
    else:
        (edl.get("origem") or {}).pop("telas_de_fora", None)
    # o fecho é sempre a última camada
    edl["motion"].sort(key=lambda m: m.get("id") == "fecho")
    return avisos
