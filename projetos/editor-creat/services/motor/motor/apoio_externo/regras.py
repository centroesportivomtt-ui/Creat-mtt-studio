"""O que o apoio de fora não pode fazer (22/12): entrar quando o dono proibiu, e a IA fingir o que é do cliente."""
from __future__ import annotations

import re

from motor.etapas.catalogo import norm as _norm


def norm(t) -> str:
    return " ".join(_norm(str(t or "")).split())


_COISA = r"(cenas?|imagens?|imagem|planos?|takes?|videos?|fotos?|material|b roll|broll)"
_FORA = re.compile(rf"\b{_COISA}\b[^.;]{{0,30}}\b(de|do|da|dos|das) (fora|banco|bancos|internet|stock|estoque|terceiros)\b"
                   rf"|\b{_COISA}\b[^.;]{{0,20}}\b(fora d[aeo]s?|que nao (seja|sejam|foi|foram)|generic[ao]s?|stock)\b"
                   r"|\bbancos? de (imagem|imagens|video|videos)\b")
# no texto livre a frase precisa negar («não use imagem de banco») ou restringir («só com o material gravado»)
_NEGA = re.compile(rf"\b(nao|nunca|sem|nada de|proibid[ao]s?|evite)\b[^.;]{{0,30}}(?:{_FORA.pattern})")
_SO = re.compile(r"\b(so|somente|apenas)\b[^.;]{0,20}\b(imagens?|cenas?|videos?|material|takes?)\b[^.;]{0,20}"
                 r"\b(gravad[ao]s?|do projeto|enviad[ao]s?|que (eu )?(mandei|enviei|gravei|subi)|meus?|minhas?)\b")
_IA = re.compile(r"\b(inteligencia artificial|ia|geracao|gerad[ao]s?)\b")
_IA_NEGA = re.compile(r"\b(nao|nunca|sem|nada de|proibid[ao]s?)\b[^.;]{0,30}\b(inteligencia artificial|(de|por|com|da|feit[ao]s? em) ia)\b")
# 22/12: preço, oferta e chamada: a imagem de fora nunca se passa pelo produto anunciado
RE_OFERTA = re.compile(r"\b(reais|centavos|oferta|ofertas|promocao|promocoes|desconto|descontos|preco|precos|por apenas|"
                       r"o quilo|kg|leve \d|parcel\w+)\b")
_IA_NUNCA = re.compile(r"\b(logo|logotipo|marca|marcas|embalagem|embalagens|rotulo|etiqueta|preco|precos|oferta|cartaz|fachada|"
                       r"placa|letreiro|encarte|celebridade|famos[ao])\b")


# 22/12 (revisão): a loja e quem trabalha nela. O banco mostra a SITUAÇÃO da fala (churrasco em família, casal na cozinha, trânsito);
# lugar de venda e equipe de loja, em português ou inglês, são sempre a gravação real, seja qual for o pedido: imagem de outra loja
# no filme de um mercado passa por ser a dele.
_LOJA = re.compile(
    r"\b(lojas?|lojinha|mercados?|mercadinho|mercearia|supermercados?|hipermercado|atacad\w+|acougues?|padarias?|farmacias?|"
    r"compras|carrinhos? de compras|shopping cart|balcao|balcoes|gondolas?|prateleiras?|vitrines?|estoque|deposito|caixas? registradoras?|"
    r"equipes?|funcionari[ao]s?|atendentes?|vendedor(a|es|as)?|gerentes?|repositor(es)?|acougueir[ao]s?|padeir[ao]s?|"
    r"operador(a|es|as)? de caixa|empacotador(a|es)?|"
    r"stores?|shops?|supermarkets?|grocery|markets?|butchers?|bakery|baker|pharmacy|counters?|shelf|shelves|aisles?|showcase|"
    r"warehouse|cashiers?|checkout|staff|employees?|clerks?|sellers?|salesperson|shopkeeper)\b"
    # «caixa» sozinha é a do mercado; caixa de som, de presente, de papelão não é
    r"|\bcaixas?\b(?! (de|da|do) (som|presentes?|papelao|leite|ovos|bombom|ferramentas|correio|agua|madeira|surpresa))")


def fora_proibido(pedido: dict | None, recado: str | None = None) -> str | None:
    """O motivo de não usar nada de fora, ou None. Lê `proibido` e o texto do pedido, e o recado do ajuste do dono."""
    p = pedido or {}
    for x in p.get("proibido") or []:
        if _FORA.search(norm(x)):
            return f"o pedido proíbe: «{str(x)[:80]}»"
    for t in (p.get("texto"), recado):
        n = norm(t)
        if n and (_NEGA.search(n) or _SO.search(n)):
            return "o pedido manda usar só o material gravado"
    return None


def ia_proibida(pedido: dict | None, recado: str | None = None) -> str | None:
    p = pedido or {}
    if any(_IA.search(norm(x)) for x in p.get("proibido") or []) or \
            any(_IA_NEGA.search(norm(t)) for t in (p.get("texto"), recado)):
        return "o pedido proíbe imagem gerada por IA"
    return None


def fala_de_oferta(texto: str | None) -> bool:
    t = str(texto or "").lower()
    return bool("r$" in t or RE_OFERTA.search(norm(t)))


_NUMERO = re.compile(r"^(\d[\d ]*|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|"
                     r"dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|e|por)$")


def palavras_de_preco(palavras: list[str]) -> list[int]:
    """Índices das palavras que dizem preço ou oferta, com o número falado antes ou depois delas («trinta e quatro e noventa o quilo»)."""
    ns = [norm(w) or w.strip() for w in palavras]
    marca = {i for i, w in enumerate(palavras) if fala_de_oferta(w) or norm(w) in ("quilo", "real")}
    out = set()
    for i in marca:
        lados = set()
        for passo in (-1, 1):
            j = i + passo
            if passo < 0 and j >= 0 and ns[j] == "o":        # «... e nove O quilo»
                j -= 1
            while 0 <= j < len(ns) and _NUMERO.match(ns[j]):
                lados.add(j)
                j += passo
        # «quilo» e «real» sozinhos não são preço («um quilo de carne», «é real»): só com número antes de verdade
        if ns[i] in ("quilo", "real") and not any(j < i and ns[j] not in ("um", "uma", "e", "por") for j in lados):
            continue
        out |= {i} | lados
    return sorted(out)


def so_a_gravacao(busca: str, pedido: dict | None, produtos=()) -> str | None:
    """O que é do cliente (produto à venda, marca, loja, gente dele) é sempre a gravação real: nem banco, nem IA."""
    n = norm(busca)
    if _IA_NUNCA.search(n):
        return "a frase pede marca, preço, rótulo ou logo"
    if _LOJA.search(n):
        return "é a loja ou a equipe: só a gravação real"
    if re.search(r"\b(do|da|dos|das|nosso|nossa) cliente\b", n):
        return "a frase cita o cliente ou uma pessoa de verdade"
    raiz = lambda w: w[:-1] if w.endswith("s") else w  # noqa: E731 - «picanhas» é «picanha»
    vende = {raiz(w) for x in produtos or () for w in norm(x).split() if len(w) > 3}
    if vende & {raiz(w) for w in n.split()}:
        return "é o produto do cliente: só a gravação real"
    nomes = {w for w in norm(str((pedido or {}).get("cliente") or "").replace("-", " ")).split() if len(w) > 3}
    nomes |= {"marcos", "ruan", "juan", "xande", "prego"}
    if nomes & set(n.split()):
        return "a frase cita o cliente ou uma pessoa de verdade"
    return None


def ia_nao_pode(busca: str, fala: str | None, pedido: dict | None, produtos=()) -> str | None:
    if fala_de_oferta(fala):
        return "a fala é de preço ou oferta: ali só vale o produto de verdade"
    return so_a_gravacao(busca, pedido, produtos)
