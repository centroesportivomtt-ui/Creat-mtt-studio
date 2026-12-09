"""Números e símbolos por extenso em português do Brasil, para o alinhador CTC (bloco 1, revisão 03/12).

O modelo acústico só conhece letras. Palavra sem letra ("100%", "1.250", "R$19,90") ficava fora do Viterbi e as vizinhas
roubavam o tempo dela: medido em 4 gravações reais (388 cortes), "é 100% chocolate" jogou o "é" para dentro do "cento".
Aqui cada palavra com dígito ou símbolo vira o que se FALA ("cem por cento", "mil duzentos e cinquenta", "dezenove reais e
noventa"); o alinhador usa as letras disso e devolve o tempo para a palavra ORIGINAL (a legenda continua "100%").

Só leitura de texto, sem rede e sem estado. Quando a leitura é ambígua (gênero, "vírgula" ou "e"), vale a mais comum na fala;
o CTC tolera uma letra trocada, não tolera palavra sem letra nenhuma.
"""
from __future__ import annotations

import re

_UNID = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze",
         "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CEM = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"]
_ESCALAS = [(10 ** 12, "trilhão", "trilhões"), (10 ** 9, "bilhão", "bilhões"), (10 ** 6, "milhão", "milhões")]
_ORD_M = ["", "primeiro", "segundo", "terceiro", "quarto", "quinto", "sexto", "sétimo", "oitavo", "nono", "décimo"]

# moeda: (singular, plural) da unidade; o centavo é sempre "centavo(s)"
MOEDAS = {"r$": ("real", "reais"), "us$": ("dólar", "dólares"), "$": ("dólar", "dólares"), "€": ("euro", "euros"),
          "£": ("libra", "libras")}
# unidade colada ao número ("2kg", "500ml", "10h"): (singular, plural)
UNIDADES = {"kg": ("quilo", "quilos"), "g": ("grama", "gramas"), "mg": ("miligrama", "miligramas"), "km": ("quilômetro", "quilômetros"),
            "m": ("metro", "metros"), "cm": ("centímetro", "centímetros"), "mm": ("milímetro", "milímetros"),
            "l": ("litro", "litros"), "ml": ("mililitro", "mililitros"), "x": ("vez", "vezes"), "h": ("hora", "horas"),
            "min": ("minuto", "minutos"), "s": ("segundo", "segundos"), "k": ("mil", "mil"), "gb": ("giga", "gigas"),
            "mb": ("mega", "megas"), "hz": ("hertz", "hertz")}
FEMININAS = {"h", "x", "l"}          # "uma hora", "duas vezes"; litro é masculino, mas fica fora (ver _genero)
SIMBOLOS = {"%": "por cento", "&": "e", "+": "mais", "@": "arroba", "=": "igual", "°": "graus", "º": "", "ª": "",
            "/": "barra", "#": "", "*": "", "-": "", "–": "", "—": ""}
_FALADOS = {k for k, v in SIMBOLOS.items() if v} | set("$€£")
_BORDA = "\"'“”‘’()[]{}«»¿¡!?;:…,."


def inteiro(n: int, feminino: bool = False) -> str:
    """Por extenso: 1.250 -> 'mil duzentos e cinquenta', 1.200 -> 'mil e duzentos', 2.000.000 -> 'dois milhões'.
    13 dígitos ou mais (cartão, protocolo, ID falado) vai dígito a dígito: ninguém fala "um quatrilhão..." e o grupo acima
    de 999 trilhões estourava `_ate_999` (IndexError, revisão 2)."""
    n = int(n)
    if n < 0:
        return "menos " + inteiro(-n, feminino)
    if n == 0:
        return "zero"
    if n >= 10 ** 12:
        return " ".join(_UNID[int(d)] for d in str(n))
    partes: list[tuple[int, str]] = []          # (valor do grupo, texto), do maior para o menor
    resto = n
    for valor, sing, plur in _ESCALAS:
        q, resto = divmod(resto, valor)
        if q:
            partes.append((q * valor, f"{_ate_999(q)} {sing if q == 1 else plur}"))
    q, resto = divmod(resto, 1000)
    if q:
        partes.append((q * 1000, "mil" if q == 1 else f"{_ate_999(q, feminino)} mil"))
    if resto:
        partes.append((resto, _ate_999(resto, feminino)))
    if len(partes) == 1:
        return partes[0][1]
    # o "e" entra antes do último grupo quando ele é < 100 ou centena redonda ("mil e cinquenta", "mil e duzentos")
    ult_valor, ult = partes[-1]
    lig = " e " if (ult_valor < 100 or (ult_valor < 1000 and ult_valor % 100 == 0)) else " "
    return " ".join(t for _, t in partes[:-1]) + lig + ult


def _ate_999(n: int, feminino: bool = False) -> str:
    c, r = divmod(n, 100)
    if n == 100:
        return "cem"
    txt = []
    if c:
        cen = _CEM[c]
        txt.append(cen[:-2] + "as" if feminino and c > 1 else cen)
    if r:
        if r < 20:
            u = _UNID[r]
            if feminino and r in (1, 2):
                u = "uma" if r == 1 else "duas"
            txt.append(u)
        else:
            d, u = divmod(r, 10)
            uu = _UNID[u] if u else ""
            if feminino and u in (1, 2):
                uu = "uma" if u == 1 else "duas"
            txt.append(_DEZ[d] + (f" e {uu}" if u else ""))
    return " e ".join(txt)


def ordinal(n: int, feminino: bool = False) -> str:
    if 1 <= n <= 10:
        t = _ORD_M[n]
    elif 10 < n < 20:
        t = "décimo " + _ORD_M[n - 10]
    else:
        return inteiro(n, feminino)
    return " ".join(w[:-1] + "a" if feminino else w for w in t.split())


def _num(txt: str) -> tuple[int, str] | None:
    """'1.250' -> (1250, ''); '19,90' -> (19, '90'); '1.5' -> (1, '5') (ponto que não separa milhar é decimal)."""
    if not re.fullmatch(r"\d+(?:[.,]\d+)*", txt):
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", txt) or re.fullmatch(r"\d+(?:,\d+)?", txt):
        inteira, _, dec = txt.partition(",")
        return int(inteira.replace(".", "")), dec
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", txt) and len(txt.split(",")[-1]) == 3 and txt.count(",") > 1:
        return int(txt.replace(",", "")), ""        # 1,250,000 (milhar à inglesa)
    inteira, _, dec = txt.partition(".")
    if "." in dec or "," in dec:
        return None
    return int(inteira), dec


def _decimal(dec: str) -> str:
    """Parte depois da vírgula como se fala: '5' -> 'cinco', '05' -> 'zero cinco', '25' -> 'vinte e cinco'."""
    zeros = len(dec) - len(dec.lstrip("0"))
    resto = dec.lstrip("0")
    return " ".join(["zero"] * zeros + ([inteiro(int(resto))] if resto else []))


def dinheiro(valor: str, moeda: str = "r$") -> str:
    """'19,90' -> 'dezenove reais e noventa'; '1.250,00' -> 'mil duzentos e cinquenta reais'; '0,50' -> 'cinquenta centavos'."""
    sing, plur = MOEDAS.get(moeda.lower(), MOEDAS["r$"])
    n = _num(valor)
    if n is None:
        return ""
    inteira, dec = n
    cent = int((dec + "00")[:2]) if dec else 0
    if inteira == 0 and cent:
        return f"{inteiro(cent)} centavo{'s' if cent != 1 else ''}"
    base = f"{inteiro(inteira)} {sing if inteira == 1 else plur}"
    if inteira >= 10 ** 6 and inteira % 10 ** 6 == 0:
        base = f"{inteiro(inteira)} de {plur}"      # "um milhão de reais"
    return base + (f" e {inteiro(cent)}" if cent else "")


def _numero(txt: str, *, feminino: bool = False) -> str:
    n = _num(txt)
    if n is None:
        return " ".join(inteiro(int(d)) for d in re.findall(r"\d+", txt))
    inteira, dec = n
    return inteiro(inteira, feminino) + (f" vírgula {_decimal(dec)}" if dec else "")


_TOKEN = re.compile(r"(?P<moeda>r\$|us\$|[$€£])|(?P<num>\d+(?:[.,]\d+)*)|(?P<ord>[ºª])|(?P<letra>[^\W\d_]+)|(?P<sim>.)",
                    re.IGNORECASE | re.UNICODE)


def soletrar(palavra: str, *, moeda: str | None = None) -> str:
    """O que se fala para a palavra escrita. Palavra só de letras volta igual. `moeda`: a palavra anterior era 'R$' sozinha
    (o número leva a moeda: 'R$ 19,90' -> '' + 'dezenove reais e noventa')."""
    w = str(palavra).strip()
    if not any(ch.isdigit() or ch in _FALADOS for ch in w):
        return w                                    # palavra comum (inclusive com hífen ou apóstrofo): igual
    w = w.strip(_BORDA) or w
    m = re.fullmatch(r"(?i)(r\$|us\$|[$€£])?\s*(\d+(?:[.,]\d+)*)", w)
    if m and (m.group(1) or moeda):                 # R$19,90 | 19,90 depois de "R$"
        return dinheiro(m.group(2), (m.group(1) or moeda))
    m = re.fullmatch(r"(?i)(\d+)\s*h\s*(\d{2})(?:min)?", w)
    if m:                                           # 10h30 -> dez e trinta
        return f"{inteiro(int(m.group(1)), True)} e {inteiro(int(m.group(2)))}"
    m = re.fullmatch(r"(\d+)([ºª])", w)
    if m:
        return ordinal(int(m.group(1)), m.group(2) == "ª")
    m = re.fullmatch(r"(?i)(\d+(?:[.,]\d+)*)\s*([a-z]{1,3})", w)
    if m and m.group(2).lower() in UNIDADES and (len(m.group(2)) > 1 or m.group(2).islower()):   # 2kg, 500ml, 3x, 10h, 5k
        # (letra sozinha maiúscula não é unidade: "5G" é "cinco g", não "cinco gramas")
        sing, plur = UNIDADES[m.group(2).lower()]
        n = _num(m.group(1))
        um = n is not None and n[0] == 1 and not n[1]
        fem = m.group(2).lower() in ("h", "x")
        num = _numero(m.group(1), feminino=fem)
        return f"{num} {sing if um else plur}" if sing != "mil" else f"{num} mil"
    out: list[str] = []
    toks = list(_TOKEN.finditer(w))
    for k, t in enumerate(toks):
        if t.group("moeda"):
            continue                                # moeda solta no meio: o número que vem depois diz
        if t.group("num"):
            ant = toks[k - 1] if k else None
            if ant is not None and ant.group("moeda"):
                out.append(dinheiro(t.group("num"), ant.group("moeda")))
            else:
                out.append(_numero(t.group("num")))
        elif t.group("letra"):
            out.append(t.group("letra"))
        elif t.group("sim"):
            s = SIMBOLOS.get(t.group("sim"))
            if s:
                out.append(s)
    return " ".join(x for x in out if x).strip()


def eh_moeda(palavra: str) -> str | None:
    """'R$' (sozinha, com pontuação em volta) -> 'r$'. None se não é só um símbolo de moeda."""
    w = str(palavra).strip().strip(_BORDA).lower()
    return w if w in MOEDAS else None


def soletrar_frase(palavras: list[str]) -> tuple[list[str], list[bool]]:
    """Cada palavra por extenso, com o contexto da vizinha: 'R$' sozinha antes de um número não tem som próprio (o número a
    fala: 'dezenove reais'). Devolve (textos falados, junto_da_proxima): True = a palavra fica com o tempo da seguinte."""
    falados, junto = [], []
    for i, w in enumerate(palavras):
        moeda = eh_moeda(w)
        prox = palavras[i + 1] if i + 1 < len(palavras) else ""
        if moeda and re.match(r"\d", str(prox).strip()):
            falados.append("")
            junto.append(True)
            continue
        ant = eh_moeda(palavras[i - 1]) if i > 0 else None
        falados.append(soletrar(w, moeda=ant))
        junto.append(False)
    return falados, junto
