"""19/12 (prova 11, diretor de produção: "o pedido tinha 90 s e saiu 61,5 s; passou calado"). A duração que o dono pediu vira
`origem.duracao_pedida` na direção; quando o filme fica longe dela (mais de 15% ou 8 s), o editor entrega dizendo o porquê, nos
riscos da versão e na conferência (checagem `duracao_pedida`, aviso que não segura: faltar material bom não trava o filme)."""
from __future__ import annotations

import re
import unicodedata

FOLGA_FRAC = 0.15
FOLGA_S = 8.0
PREFIXO = "DURAÇÃO DIFERENTE DO PEDIDO"


# 21/12 (Super Kal do dia: «quero videos grandes para postar varios» saiu com 36 s): duração dita por PALAVRA vira alvo. Número escrito
# sempre vence. Só vale colada no vídeo («vídeos bem longos»): «letra grande», «cortes rápidos» e «os vídeos grandes que mandei» não são
# duração do filme.
GRANDE_S, CURTO_S = 90.0, 25.0
FAIXA_GRANDE, FAIXA_CURTO, FAIXA_LIVRE = (60.0, 90.0), (20.0, 25.0), (30.0, 60.0)     # de quanto a quanto cada filme de uma série pode ter
_VIDEO = r"(?:v[ie]{0,2}d[eiu]{0,2}[oue]{1,2}s?|re+ls?|filmes?|shorts?|conteudos?|algo|coisa)"
_NO_MEIO = r"(?: (?:mais|bem|muito|super|um|uns|pouco|meio|que|sejam|seja|tipo|e))*"
_GRANDE = re.compile(rf"\b{_VIDEO}{_NO_MEIO} (?:grand(?:e|es|inhos?|ao|oes)|long(?:o|os|uinhos?)|comprid(?:o|os)|extens(?:o|os)|complet(?:o|os)|maior(?:es)?|demorad(?:o|os))\b")
_CURTO = re.compile(rf"\b{_VIDEO}{_NO_MEIO} (?:curt(?:o|os|inhos?|issimos?)|rapid(?:o|os|inhos?)|pequen(?:o|os|inhos?)|breves?)\b")
_DO_MATERIAL = {"esses", "estes", "esse", "este", "dos", "nos", "meus", "desses", "destes", "nesses", "nestes", "com", "nao", "nem", "sem", "nunca"}
_POR_EXTENSO = {"um": 1, "dois": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10}
_NUM_MIN = r"(\d{1,2}|" + "|".join(_POR_EXTENSO) + ")"
# o tempo que é um PONTO do filme, um pedaço dele ou o tamanho do material, não a duração pedida
_NAO_E_DURACAO = re.compile(r"(?:\b(?:primeir[oa]s?|ultim[oa]s?|cada|aos|nos|os|esses|estes|dos|apos|depois de|antes de|pausa de|entre|as|mais|tenho|tem|gravei|gravamos|mandei"
                            r"|enviei|sao|ha)(?: (?:uns|umas|mais de|quase))? *)\Z")
_DE_MATERIAL = re.compile(r" *(?:de|do) (?:material|gravac|video bruto|bruto|filmagem|fala)")
# 21/12 (revisão da série): com o alvo mandando no diretor, «tira os 10 segundos do começo» virava filme de 10 s e «9:16», de 9 min 16 s
_PARTE_DEPOIS = re.compile(r" *(?:(?:de |d[oae]s? |n[oa]s? )?(?:comeco|inicio|fim|final|finais|iniciais|meio|abertura|entrada|introducao|intro|fecho|encerramento)\b|"
                           r"(?:de |d[oae]s? |so |[oa]s? )(?:b ?-?roll|legenda\w*|letras?|textos?|voz|som|drone|logo\w*|musica|trilha|silencio|pausa|tela|imagem|imagens|takes?|cenas?|fachada|vinheta)\b|"
                           r"(?:a|de) mais\b|a menos\b|depois\b|antes\b|atras\b|adiantad|atrasad)")
_COISA = re.compile(r"(?:logo\w*|letras?|musicas?|trilha|legendas?|textos?|titulo|pausa|silencio|fotos?|imagem|imagens|cenas?|telas?|drone|vinheta|falas?|voz|som|transicao|trechos?|"
                    r"partes?|takes?|corte|cortes|plano|planos|fachada|roll|zoom|efeito|efeitos|cartela)\Z")
_MEXE_NA_PARTE = re.compile(r"(?:tir[ae]\w*|cort[ae]\w*|remov\w+|apag[ae]\w*|apague|acrescent\w+|adicion\w+|aument\w+|poe|ponha|bota\w*|bote|coloc\w+|coloque|comec\w+|comece|abr(?:e|a|em|ir|indo)|"
                            r"inici\w+|termin\w+|diminu\w+|reduz\w*|encurt\w+|along\w+|estic\w+|esper\w+|entr[ae]\w*|aparec\w+)\Z")
_ATE_TOTAL = re.compile(r"\b(?:cort|aument|diminu|reduz|encurt|along|estic)\w*(?: [a-z]+){0,3} (?:para|pra|pro|ate)(?: (?:uns|umas|no maximo))? *\Z")
_MANDA_NO_TOTAL = re.compile(r"(?:deix[ae]\w*|fique\w*|fica\w*|fech[ae]\w*|feche|dur[ae]\w*|duracao|total|resum\w+|quero|queria|preciso|faz|faca|fazer)\Z")
_LIGA = {"com", "de", "em", "ate", "no", "maximo", "uns", "umas", "total", "o", "ele", "isso", "tudo", "por", "volta", "mais", "que", "tenha", "para", "pra", "um", "uma", "a"}
_PRAZO = re.compile(r"\b(?:entreg\w+|manda|mande|preciso|pront\w+|volt\w+)\b.* em *\Z")
_FILME = re.compile(rf"(?:{_VIDEO}|videozinhos?|versao|edicao|comercial|propaganda|peca)\Z")
_FIM_ORACAO = re.compile(r"[.,;:!?\n]| (?:e|mas|porque|pois) ")
_PROPORCAO = {(9, 16), (3, 4), (1, 1), (4, 5), (16, 9), (2, 3)}
_HORA_ANTES = re.compile(r"\b(?:as|das|ate|abr\w+|fech\w+|hora|horario|desde|partir de|partir das|entre|tipo) *\Z")
_HORA_DEPOIS = re.compile(r" *(?:h\b|hs\b|hrs?\b|horas?\b|da (?:manha|tarde|noite)|(?:as|ate|a) \d)")


def _do_filme(s: str, m: re.Match, ajuste: bool) -> bool:
    """O tempo achado é a duração do FILME (e não um trecho, um ponto, um prazo ou o material)? Olha a oração dele: a palavra que manda é a mais perto,
    andando para trás. No ajuste a exigência é maior: o número precisa estar ligado ao filme ou sozinho na oração."""
    antes, depois = s[:m.start()], s[m.end():]
    if _ATE_TOTAL.search(antes):                              # «corta para 30 segundos», «aumenta para 90»
        return True
    oracao = antes[max((x.end() for x in _FIM_ORACAO.finditer(antes)), default=0):]
    if _NAO_E_DURACAO.search(antes) or _DE_MATERIAL.match(depois) or _PARTE_DEPOIS.match(depois) or _PRAZO.search(oracao):
        return False
    ts, solto = re.findall(r"[a-z]+|\d+", oracao), True       # solto: só palavra de ligação entre o número e o começo da oração
    for k in range(len(ts) - 1, -1, -1):
        t = ts[k]
        if _COISA.match(t) or _MEXE_NA_PARTE.match(t):
            return False
        if _MANDA_NO_TOTAL.match(t):
            return True
        if _FILME.match(t) and not (k and ts[k - 1] in ("do", "no", "da", "na", "nesse", "neste", "desse", "deste")):
            return True
        solto = solto and t in _LIGA
    return solto or not ajuste


def _minutos_dois_pontos(s: str, m: re.Match) -> bool:
    """«m:ss» é duração? Proporção (9:16) e hora do dia não são. Vale colado no filme ou na duração («vídeo de 1:30», «duração 2:00») ou sozinho entre
    pontuações, até 3 minutos («Não muda: 1:30, só a voz»)."""
    a, b = int(m.group(1)), int(m.group(2))
    antes, depois = s[:m.start()], s[m.end():]
    if (a, b) in _PROPORCAO or _HORA_DEPOIS.match(depois):
        return False
    liga = re.search(r"\b(\S+)(?: (?:com|de|em|ate|no maximo|uns|curto|curtinho|longo|grande|vertical))* *\Z", antes)
    if liga and (_FILME.match(liga.group(1)) or re.match(r"(?:dur\w+|deixa|deixe|fique|total)\Z", liga.group(1))):
        return True
    return a <= 3 and not _HORA_ANTES.search(antes) and bool(re.search(r"(?:^|[.,;:!?(])\s*\Z", antes)) and bool(re.match(r"\s*(?:$|[.,;:!?)])", depois))


def _plano(txt) -> str:
    s = unicodedata.normalize("NFD", str(txt or "").lower())
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").split())


def _em_segundos(txt: str, ajuste: bool = False) -> float | None:
    """A duração do filme escrita em número (ou «um minuto e meio») no texto do pedido ou de um ajuste."""
    s = _plano(txt)
    regras = (
        (r"\b(\d{1,2}):([0-5]\d)\b", lambda m: int(m.group(1)) * 60 + int(m.group(2))),
        (r"\b(\d{2,3})\s*(?:s|seg|segs|segundos?)\b", lambda m: int(m.group(1))),
        (rf"\b(?:{_NUM_MIN} )?(?:min|minutos?) e meio\b", lambda m: (_quantos(m.group(1)) or 1) * 60 + 30),
        (r"\bmeio minuto\b", lambda m: 30),
        (rf"\b{_NUM_MIN}\s*(?:min|mins|minutos?)\b", lambda m: _quantos(m.group(1)) * 60),
    )
    for rx, f in regras:
        for m in re.finditer(rx, s):
            v = float(f(m))
            if 5 <= v <= 600 and (_minutos_dois_pontos(s, m) if ":" in m.group(0) else _do_filme(s, m, ajuste)):
                return v
    return None


def _quantos(x) -> int:
    return int(x) if str(x or "").isdigit() else _POR_EXTENSO.get(str(x or ""), 0)


def por_palavra(txt) -> float | None:
    """«vídeos grandes / longos / completos» -> 90 s; «curtinho / rápido» -> 25 s; as duas coisas, nenhuma ou negado -> None."""
    s = _plano(txt)

    def diz(rx) -> bool:
        for m in rx.finditer(s):
            antes = s[:m.start()].split()[-2:]
            if not _DO_MATERIAL & set(antes) and not re.search(r"\bnao\b(?: \w+){0,2} ?\Z", s[:m.start()]):
                return True
        return False
    g, c = diz(_GRANDE), diz(_CURTO)
    return None if g == c else GRANDE_S if g else CURTO_S


def _campo(p: dict) -> float | None:
    try:
        v = float(p.get("duracao_alvo") or 0)
        return v if v >= 5 else None
    except (TypeError, ValueError):
        return None


def em_numero(pedido: dict | None) -> float | None:
    """A duração que o dono disse em NÚMERO: o campo do pedido ou o texto. (O campo que a série preencheu não é número do dono.)"""
    p = pedido or {}
    return (None if isinstance(p.get("serie"), dict) else _campo(p)) or _em_segundos(p.get("texto"))


def faixa(pedido: dict | None) -> tuple[float, float]:
    """(mínimo, máximo) de cada filme de uma série: o número dito vale exato; «grandes» = 60 a 90 s; sem nada dito, 30 a 60 s."""
    n = em_numero(pedido)
    if n:
        return n, n
    w = por_palavra((pedido or {}).get("texto"))
    return FAIXA_GRANDE if w == GRANDE_S else FAIXA_CURTO if w == CURTO_S else FAIXA_LIVRE


def do_pedido(pedido: dict | None, direcao: dict | None = None) -> float | None:
    """A duração pedida, em segundos: o campo do pedido; senão o texto ("1:30", "90 s", "90 segundos", "1 minuto e meio"); senão a palavra
    («vídeos grandes» 90 s, «curtinho» 25 s); senão o alvo da direção."""
    p = pedido or {}
    v = _campo(p) or _em_segundos(p.get("texto")) or por_palavra(p.get("texto"))
    if v:
        return float(v)
    return _campo(direcao or {})


_TAMANHO = re.compile(r"\b(?:curt[oa]s?|curtinh[oa]s?|long[oa]s?|comprid[oa]s?|maior(?:es)?|menor(?:es)?|extens[oa]s?)\b")
_ENCHE = _LIGA | {"bem", "muito", "demais", "quero", "queria", "deixa", "deixe", "faz", "faca", "ficou", "fica", "fique", "ta", "esta", "achei", "pouco", "meio", "so", "ainda", "agora",
                  "seja", "ser", "precisa", "pode", "super", "tao", "nao", "nem", "favor", "se", "der", "ai", "la", "eu", "acho"}


def fala_de_duracao(txt) -> bool:
    """O ajuste do dono mexe na duração do FILME («mais curto», «quero maior», «o vídeo está longo»)? Aí o alvo do pedido do começo não manda mais. «A letra está
    maior que a tela» e «durante a fala» não falam disso."""
    s = _plano(txt)
    if re.search(r"\b(?:dura(?:r|cao)|encurt[ae]\w*|along(?:a|ar|ue))\b", s):
        return True
    for o in _FIM_ORACAO.split(s):
        if _TAMANHO.search(o):
            ts = [t for t in re.findall(r"[a-z]+", _TAMANHO.sub(" ", o)) if t not in _ENCHE]
            if not any(_COISA.match(t) for t in ts) and (not ts or any(_FILME.match(t) for t in ts)):
                return True
    return False


def alvo_do_pedido(pedido: dict | None, ajustes: list[str] | None = None) -> float | None:
    """O alvo que vai ao diretor e ao resolvedor. `ajustes`: os textos dos ajustes do dono, do mais novo ao mais velho; o primeiro que fala da duração do
    filme manda (com número, o número; sem número, «mais curto», ninguém impõe alvo). Número de um trecho («tira os 10 segundos do começo») não conta."""
    for t in ajustes or []:
        n = _em_segundos(t, ajuste=True)
        if n:
            return n
        if fala_de_duracao(t):
            return None
    return do_pedido(pedido)


def linha_do_prompt(alvo: float) -> str:
    """21/12: só «duração alvo (s): 90» o diretor tratava como sugestão e fechava em 36 s."""
    return (f"DURAÇÃO PEDIDA PELO DONO: {alvo:.0f} s. Ponha `duracao_alvo` = {alvo:.0f} e feche o filme entre {alvo * 0.9:.0f} e {alvo * 1.1:.0f} s: some o tempo das "
            "falas citadas (fim menos início de cada F) antes de responder e, se faltar, entre com mais falas e mais blocos do catálogo. Só fique abaixo "
            "se não houver mais fala boa e diferente, e diga isso em `riscos`.")


def aviso_ao_critico(edl: dict | None, alvo: float | None) -> str | None:
    """O que o crítico recebe quando a direção não chegou na duração pedida."""
    if not edl or not alvo:
        return None
    feita = float(edl.get("duracao") or 0)
    if abs(feita - alvo) <= 0.1 * alvo:
        return None
    if feita < alvo:
        return (f"DURAÇÃO: o dono pediu {alvo:.0f} s e a direção dá {feita:.0f} s. Acrescente falas e blocos do catálogo (material ainda não usado) até ficar "
                f"entre {alvo * 0.9:.0f} e {alvo * 1.1:.0f} s, sem repetir trecho nem esticar com fala fraca")
    return f"DURAÇÃO: o dono pediu {alvo:.0f} s e a direção dá {feita:.0f} s. Corte as falas mais fracas até caber; não acelere a fala"


def longe(feita: float, pedida: float) -> bool:
    return abs(float(feita) - float(pedida)) > max(FOLGA_S, FOLGA_FRAC * float(pedida))


def porque(edl: dict) -> str:
    riscos = [str(r) for r in (edl.get("qa") or {}).get("riscos") or []]
    tirados = [r for r in riscos if "saiu do filme" in r]
    if tirados:
        return f"{len(tirados)} trecho(s) de fala saíram por corte que a régua de áudio não aceita, e o material bom fecha antes"
    return "o roteiro da direção fecha com o material bom que existe; esticar com fala fraca pioraria o filme"


def frase(edl: dict, pedida: float) -> str:
    return (f"{PREFIXO}: pedido de {pedida:.0f} s, entreguei {int(float(edl.get('duracao') or 0))} s porque {porque(edl)}. "
            "Se precisar do tempo cheio, peça e eu refaço com mais material.")


def marcar(edl: dict, pedido: dict | None, direcao: dict | None = None) -> str | None:
    """Grava `origem.duracao_pedida` e, se o filme ficou longe, o risco em frase simples. -> a frase, ou None."""
    pedida = do_pedido(pedido, direcao)
    if not pedida:
        return None
    edl.setdefault("origem", {})["duracao_pedida"] = pedida
    qa = edl.setdefault("qa", {})
    qa["riscos"] = [r for r in qa.get("riscos") or [] if not str(r).startswith(PREFIXO)]
    if not longe(float(edl.get("duracao") or 0), pedida):
        return None
    f = frase(edl, pedida)
    qa["riscos"].append(f)
    return f


def checar(c):
    """Checagem da conferência: aviso (não segura) com a mesma frase, para aparecer na versão."""
    pedida = (c.edl.get("origem") or {}).get("duracao_pedida")
    if not pedida:
        return {"ok": True, "bloqueia": False, "detalhe": "sem duração pedida para comparar"}
    feita = float(c.edl.get("duracao") or 0)
    if not longe(feita, float(pedida)):
        return {"ok": True, "bloqueia": False, "detalhe": f"{feita:.0f} s para {float(pedida):.0f} s pedidos"}
    return {"ok": False, "bloqueia": False, "detalhe": frase(c.edl, float(pedida)), "valor": {"pedida": pedida, "feita": feita}}
