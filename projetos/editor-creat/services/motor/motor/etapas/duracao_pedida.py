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
_NAO_E_DURACAO = re.compile(r"(?:\b(?:primeir[oa]s?|ultim[oa]s?|cada|aos|nos|apos|depois de|antes de|pausa de|entre|as|tenho|tem|gravei|gravamos|mandei|enviei|sao|ha)"
                            r"(?: (?:uns|umas|mais de|quase))? *)\Z")
_DE_MATERIAL = re.compile(r" *(?:de|do) (?:material|gravac|video bruto|bruto|filmagem|fala)")


def _plano(txt) -> str:
    s = unicodedata.normalize("NFD", str(txt or "").lower())
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").split())


def _em_segundos(txt: str) -> float | None:
    """A duração escrita em número (ou «um minuto e meio») no texto do pedido."""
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
            if 5 <= v <= 600 and not _NAO_E_DURACAO.search(s[:m.start()]) and not _DE_MATERIAL.match(s[m.end():]):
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


def fala_de_duracao(txt) -> bool:
    """O ajuste do dono mexe na duração («mais curto», «deixa com 40 segundos»)? Aí o alvo do pedido do começo não manda mais."""
    return bool(re.search(r"\b(?:segundos?|seg|minutos?|min|\d+ ?s|curt\w+|long\w+|comprid\w+|dura\w*|encurt\w*|alonga\w*|estic\w*|maior|menor)\b", _plano(txt)))


def alvo_do_pedido(pedido: dict | None, ajustes: list[str] | None = None) -> float | None:
    """O alvo que vai ao diretor e ao resolvedor. `ajustes`: os textos dos ajustes do dono, do mais novo ao mais velho; o primeiro que fala de
    duração manda (com número, o número; sem número, «mais curto», ninguém impõe alvo)."""
    for t in ajustes or []:
        if fala_de_duracao(t):
            return _em_segundos(t)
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
