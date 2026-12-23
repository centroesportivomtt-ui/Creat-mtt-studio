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


def _diz_oferta(texto: str | None) -> bool:
    t = str(texto or "").lower()
    return bool("r$" in t or RE_OFERTA.search(norm(t)))


def fala_de_oferta(texto: str | None) -> bool:
    """A fala diz preço ou oferta? Vale também o número solto («hoje 9,99», «saindo a 59 e 90»)."""
    return _diz_oferta(texto) or bool(_numeros_de_preco(str(texto or "").split()))


_NUMERO = re.compile(r"^(\d[\d ]*|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|"
                     r"dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|e|por)$")


_DEZENA = ("dez", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa")
_CENTAVOS = re.compile(rf"^(?:\d\d|{'|'.join(_DEZENA)})$")
_NAO_CONTA = re.compile(r"^(?:horas?|h|hs|minutos?|min|anos?|dias?|pessoas?|graus|metros?|km|por|cento|partes?|vezes|lojas?|itens)$")


def _numeros_de_preco(palavras: list[str]) -> list[int]:
    """O preço dito sem «reais» nem «quilo». Além do que a legenda já reconhece (etapas/preco_proibido), «59 e 90» e «nove e noventa»
    soltos: aqui o engano custa só uma imagem a menos."""
    from motor.etapas import preco_proibido                 # lá se importa `norm` daqui
    ns = [norm(w) for w in palavras]
    out = set(preco_proibido.palavras([str(w) for w in palavras]))
    for i in range(len(ns) - 2):
        a, e, b = ns[i:i + 3]
        valor = re.fullmatch(r"\d{1,3}", a) or (_NUMERO.match(a) and a not in ("e", "por", "uma", *_DEZENA))
        if not (valor and e == "e" and _CENTAVOS.match(b)):
            continue
        j = i
        while j > 1 and ns[j - 1] == "e" and _NUMERO.match(ns[j - 2]) and ns[j - 2] not in ("e", "por"):      # «cinquenta E NOVE e noventa»
            j -= 2
        k = i + 2
        while k + 2 < len(ns) and ns[k + 1] == "e" and _NUMERO.match(ns[k + 2]) and ns[k + 2] not in ("e", "por"):      # «... e noventa E NOVE»
            k += 2
        antes, depois = ns[j - 1] if j else "", ns[k + 1] if k + 1 < len(ns) else ""
        if antes == "de" and ns[i + 2] in ("15", "30", "45", "quinze", "trinta", "quarenta"):
            continue                                        # «culto de 8 e 30»; «refri de 8 e 99» é preço
        if antes in ("as", "das", "ate", "entre", "umas", "uns", "dia", "dias") or _NAO_CONTA.match(depois):
            continue
        out |= set(range(j, k + 1))
    return sorted(out)


def palavras_de_preco(palavras: list[str]) -> list[int]:
    """Índices das palavras que dizem preço ou oferta, com o número falado antes ou depois delas («trinta e quatro e noventa o quilo»)."""
    ns = [norm(w) or w.strip() for w in palavras]
    marca = {i for i, w in enumerate(palavras) if _diz_oferta(w) or norm(w) in ("quilo", "real")}
    out = set(_numeros_de_preco(palavras))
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


# palavra curta do nome do produto que não é o produto
_LIGA = frozenset("de da do das dos com sem em no na nos nas ao aos por pra para the of and or with in on to at kg ml lt un pct cx tipo os as um uma fora dentro".split())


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
    vende = {raiz(w) for x in produtos or () for w in norm(x).split() if len(w) > 1 and w not in _LIGA and not w[0].isdigit()}
    if vende & {raiz(w) for w in n.split()}:
        return "é o produto do cliente: só a gravação real"
    if produtos:                                            # o mesmo produto com outro nome: «Bombom Garoto» e chocolate, «Pão francês» e pães
        from motor.apoio_externo import prateleira
        if prateleira.vendidos(produtos) & set(prateleira.conceitos_de(busca)):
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


# ---------------------------------------------------------------- a imagem e a palavra dela (22/12, filme do açougue v14)
# palavra que não é a coisa: liga, verbo de apoio e advérbio de lugar («fazer sua ceia AQUI»)
_VAZIAS = _LIGA | frozenset("que e o a ou eu voce nos ele ela isso esse essa este esta aquele aquela sua seu meu minha aqui ali la ai ja vai vem tem temos fazer faz "
                            "botar bota botou colocar pega pegar ser estar esta muito mais bem bom boa so todo toda cada como quando onde porque mas tambem "
                            "natal".split())


_DIMINUTIVO = re.compile(r"z?inh[ao]$")


def radicais(texto) -> frozenset:
    """As palavras de peso de um texto, sem plural: é por elas que se sabe se a imagem e o texto de tela falam da mesma coisa.
    «Natal» não conta: é o clima do filme inteiro, não a coisa («CARNES DE NATAL» e a imagem da ceia de Natal são duas coisas)."""
    return frozenset(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in norm(str(texto or "").replace("-", " ")).split()
                     if len(w) > 2 and w not in _VAZIAS and not w.isdigit())


def _diminutivo_de(x: str, y: str) -> bool:
    """`x` é o diminutivo de `y`? O «-inho» entra no lugar da vogal final (carne, carninha; churrasco, churrasquinho; fogo, foguinho);
    o «-zinho» entra na palavra inteira (sal, salzinho; pão, pãozinho)."""
    d = _DIMINUTIVO.sub("", x)
    if d == x or len(d) < 2:
        return False
    if d == y:
        return True
    d = d[:-2] + "c" if d.endswith("qu") else d[:-1] if d.endswith("gu") else d
    return len(y) > 2 and y[-1] in "aeo" and d == y[:-1]


def _parecem(a: str, b: str) -> bool:
    """A mesma palavra, a menos da terminação: «assado» e «assada», «flor» e «flore(s)», e o diminutivo («churrasco» e «churrasquinho»,
    «batata» e «batatinha», «sal» e «salzinho»). 22/12 (conferência): o começo igual de 5 letras dava «picanha» = «picante» e
    «linguiça» = «linguagem», e o diminutivo que troca a vogal não batia («carne» e «carninha», «bolo» e «bolinho»)."""
    if a == b or _diminutivo_de(a, b) or _diminutivo_de(b, a):
        return True
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return (n >= 5 and len(a) - n <= 1 and len(b) - n <= 1) or a + "e" == b or b + "e" == a


def mesma_coisa(a, b) -> bool:
    """Dois textos (ou conjuntos de `radicais`) nomeiam a mesma coisa? Basta uma palavra de peso em comum."""
    ra, rb = (x if isinstance(x, frozenset) else radicais(x) for x in (a, b))
    return any(_parecem(x, y) for x in ra for y in rb)


def nome_composto(palavras) -> bool:
    """As palavras seguidas são o nome composto de algo que se vê («coxão duro», «chã de fora», «sal grosso»)? Só a prateleira diz."""
    try:
        from motor.apoio_externo import prateleira
        cat = prateleira.catalogo()
        chave = tuple(norm(" ".join(str(p or "") for p in palavras).replace("-", " ")).split())
        c = cat["indice"]["pt"].get(chave) if len(chave) > 1 else None
        return bool(c and not cat["conceitos"].get(c, {}).get("classe"))
    except Exception:  # noqa: BLE001 - régua de apoio nunca derruba a montagem
        return False


def coisa_concreta(palavra) -> bool:
    """A palavra dita, sozinha, nomeia algo que se vê (carne, ceia, brasa)? Vale o dicionário de busca e a prateleira da casa; gente, lugar
    e sentimento não contam. Na dúvida, não: aqui o engano só faz a imagem entrar na palavra dela em vez do começo da frase."""
    try:
        from motor.apoio_externo import consultas, prateleira
        ws = [w for w in norm(str(palavra or "").replace("-", " ")).split() if len(w) > 2]
        cat = prateleira.catalogo()
        for w in ws:
            r = w[:-1] if w.endswith("s") and len(w) > 3 else w
            if (w in consultas.PT_EN or r in consultas.PT_EN) and w not in consultas.FRACAS and r not in consultas.FRACAS:
                return True
            c = cat["indice"]["pt"].get((r,))
            if c and not cat["conceitos"].get(c, {}).get("classe"):
                return True
    except Exception:  # noqa: BLE001 - régua de apoio nunca derruba a montagem
        pass
    return False
