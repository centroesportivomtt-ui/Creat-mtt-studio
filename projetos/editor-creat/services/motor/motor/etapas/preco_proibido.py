"""22/12 (açougue do Super Kal): o pedido dizia «proibido: qualquer preço na tela, nenhum foi confirmado», a fala diz «34,99 o quilo» e a
legenda escreveu 34,99 gigante. Quando o cliente proíbe preço na tela, nenhum preço é escrito: a palavra do preço sai da legenda (a fala
continua) e sai de cartão, rótulo, título e elemento. Roda em toda montagem, de graça; vale também para o conserto que refaz a legenda."""
from __future__ import annotations

import re

from motor.apoio_externo.regras import norm
from motor.etapas import camadas as CAM

# A proibição é aceita só quando a frase INTEIRA diz isso (22/12, revisão: «preço, promoção ou número que não esteja dito no material» é
# do pedido real de outro filme e NÃO proíbe o preço dito). Na dúvida, o preço fica: apagar os preços de um encarte é o erro pior.
_ONDE = r"(?:\s+(?:escritos?|aparecendo))?(?:\s+(?:na tela|na tela do (?:video|filme)|no (?:video|filme|reel)|em lugar nenhum))?"
_PORQUE = (r"(?:\s*[:;,(-]\s*(?:(?:porque|pois)\s+)?(?:nenhum(?:\s+preco)?\s+(?:foi|esta)\s+confirmado|o cliente\s+(?:ainda\s+)?nao\s+confirmou(?:\s+nenhum)?|"
           r"ainda nao (?:foi|foram|esta|estao) confirmados?)(?:\s+(?:pelo cliente|pela loja|ainda))?\)?)?")
_RESSALVA = re.compile(r"\b(?:a nao ser|exceto|salvo|menos|alem d\w+|so (?:o|a|os|as|do|da|dos|das|no|na)|apenas|somente|que nao|que nenhum|promoc\w+|numero|errad\w+|poe|ponha|bota|embaixo)\b")
_POR = r"(?:mostr\w+|coloc\w+|coloqu\w+|por|ponha|escrev\w+|exib\w+|bot\w+|ter|pode ter|quero|queremos)"
_ITEM = re.compile(rf"(?:nao\s+)?(?:{_POR}\s+)?(?:qualquer|nenhum|todo(?: e qualquer)?|os?)?\s*precos?(?:\s+nenhum)?{_ONDE}{_PORQUE}\s*[.!]?")
_QUERO = r"(?:(?:eu\s+)?(?:quero|queria|faz|faca|monta|monte)\s+)?(?:(?:tudo|um|o|esse|este|filme|video|reel)\s+){0,3}"
_TEXTO = (re.compile(rf"(?P<pede>{_QUERO})sem\s+(?:nenhum\s+|qualquer\s+)?precos?(?:\s+nenhum)?(?P<onde>{_ONDE})"),
          re.compile(rf"(?:eu\s+)?nao\s+{_POR}\s+(?:nenhum\s+|qualquer\s+|os?\s+)?precos?(?:\s+nenhum)?{_ONDE}{_PORQUE}"),
          re.compile(r"(?:tir\w+|remov\w+)\s+(?:todos\s+)?(?:os?|qualquer)\s+precos?\s+(?:da tela|do (?:video|filme|reel))"))
_QUEIXA = re.compile(r"\b(?:ficou|ficaram|saiu|sairam|veio|vieram|esta|estao|tava|faltou|falta)\b")
_QUER_PRECO = re.compile(r"\b(?:mostr\w+|coloc\w+|coloqu\w+|destac\w+|destaqu\w+|com)\s+(?:os?\s+|cada\s+|todos os\s+)?precos?\b")

_NAO_MOEDA = r"(?!\s*(?:l|lt|litros?|ml|m|metros?|cm|mm|h|hs|horas?|graus|%)(?![\wà-ÿ]))"
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,4}[.,]\d{1,2}(?!\d)|\d{1,5}"
_UNID = r"(?:\s*(?:o|a|cada|/)?\s*(?:kg|quilos?|unidade|un|litro|pacote|duzia)\b|\s+cada\b)?"
_TEMPO = r"(?!\s*(?:dias?|minutos?|min|horas?|h|anos?|mes(?:es)?|semanas?|segundos?|pessoas?|vezes|vez|x|cento|%|lojas?|itens|produtos?|videos?|km|metros?|m)(?![\wà-ÿ]))"
RE_PRECO = re.compile(rf"(?:\b(?:de\s+)?(?:por|so|só|apenas|a partir de|de)\s+)?(?:(?:r\$\s*(?:{_NUM}))|(?<![\d.,])\d{{1,4}},\d{{2}}(?![\d,%]){_NAO_MOEDA}"
                      rf"|(?<![\d.,])(?:{_NUM})\s*(?:reais|centavos)\b(?:\s+e\s+\d{{1,2}}(?:\s*centavos)?)?){_UNID}"
                      rf"|\bde\s+(?:{_NUM})\s+por\s+(?:{_NUM})(?![\d.,/:]*\d){_TEMPO}{_UNID}"
                      rf"|(?:\ba\s+partir\s+de|(?<=\bleve )por|(?<=\bsai )por)\s+(?!(?:19|20)\d\d\b)(?:{_NUM})(?![\d.,/:]*\d)(?:\s*(?:o|a|cada)\s*(?:kg|quilo|unidade|un)\b"
                      rf"|\s+cada\b|(?=\s*[!.]?\s*$))", re.I)
_MARCA = re.compile(r"^(?:reais|real|centavos?|quilo|kg)$")
_UNIDADE = re.compile(r"^(?:quilo|kg|unidade|pacote|litro|lata|garrafa|caixa|duzia|bandeja|peca|cartela|pote|saco)$")
_VALOR = re.compile(r"^(?:\d[\d ]*|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|"
                    r"vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento)$")
_DEZENAS = frozenset(("dez", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"))
_COLA = frozenset(("e", "o", "a", "por", "com", "um", "uma"))
SEM_TEXTO_DE_TELA = ("legenda",)


def proibido(pedido: dict | None) -> bool:
    """O pedido proíbe QUALQUER preço na tela? «Preço errado», «preço que não foi dito», «não publique sem preço» não proíbem."""
    p = pedido if isinstance(pedido, dict) else {}
    itens = p.get("proibido") or []
    if any(_ITEM.fullmatch(_plano(x)) for x in ([itens] if isinstance(itens, str) else itens)):
        return True
    sim = False
    for frase in re.split(r"[.;!?\n]+", _plano(p.get("texto"), linhas=True)):
        if _RESSALVA.search(frase):                         # «sem preço na tela, a não ser o confirmado»: não é qualquer preço
            continue
        for o in [frase, *frase.split(",")]:
            o = re.sub(r"^(?:e|mas|so que)\s+|[\s,]*por favor\s*$", "", o.strip()).strip(" ,")
            m = _TEXTO[0].fullmatch(o)
            if m and not _QUEIXA.search(frase) and (m["pede"].strip() or (m["onde"] or "").strip()):
                sim = True
            elif any(r.fullmatch(o) for r in _TEXTO[1:]):
                sim = True
            elif _QUER_PRECO.search(o) and not re.search(r"\b(?:nao|nunca|sem)\b", o):
                return False                                # o mesmo texto manda mostrar preço: na dúvida, ele fica
    return sim


def _plano(x, linhas: bool = False) -> str:
    """Minúsculo e sem acento, com a pontuação (`norm` a tira, e ela diz onde a proibição termina)."""
    import unicodedata
    t = unicodedata.normalize("NFD", str(x or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return "\n".join(" ".join(x.split()) for x in t.splitlines()) if linhas else " ".join(t.split())


def palavras(textos: list[str]) -> list[int]:
    """Índices das palavras que escrevem um preço: o número com a marca dele («34,99 o quilo», «dez reais», «9,99», «saindo a 59 e 90»). Número que não é preço
    («14 vídeos», «2 quilos», «às 8 e 30») fica."""
    ns = [" ".join(norm(w).split()) for w in textos]
    brutos = [_plano(w).strip(".,;:!?") for w in textos]
    certo = {i for i, w in enumerate(brutos) if re.search(r"r\$", w) or re.fullmatch(r"(?:r\$)?(?:\d{1,3}(?:\.?\d{3})*,\d{2}|\d{1,4}\.\d{2})", w)}
    medida = re.compile(r"(?:l|lt|litros?|ml|m|metros?|cm|mm|h|horas?|graus)$")
    certo = {i for i in certo if not (i + 1 < len(ns) and medida.match(ns[i + 1]) and "$" not in brutos[i])}
    out = set(certo)
    for i, w in enumerate(ns):
        if not _MARCA.match(w):
            continue
        j, achou, leva = i - 1, False, set()
        while j >= 0 and i - j <= 9 and (_VALOR.match(ns[j]) or ns[j] in _COLA or _MARCA.match(ns[j]) or j in certo):
            if _VALOR.match(ns[j]) or j in certo or (ns[j] == "um" and j == i - 1 and w in ("real", "centavo") and j > 0
                                                     and ns[j - 1] in ("por", "a", "so", "apenas", "custa", "sai")):
                achou = True
                leva |= set(range(j, i))
            j -= 1
        if achou and (w not in ("quilo", "kg") or leva & certo or any(_MARCA.match(ns[k]) for k in leva) or sum(bool(_VALOR.match(ns[k])) for k in leva) > 1):
            out |= leva | {i}
    tempo = re.compile(r"(?:dias?|minutos?|horas?|anos?|mes|meses|semanas?|segundos?|pessoas?|vezes|vez|cento|lojas?|itens|produtos?|videos?|metros?|km|quilometros?)$")

    def numero(j: int) -> int:                              # onde termina o número que começa em j («9 e 90», «trinta e quatro»); -1: não é número
        if not (0 <= j < len(ns) and (_VALOR.match(ns[j]) or j in certo)):
            return -1
        while j + 2 < len(ns) and ns[j + 1] == "e" and _VALOR.match(ns[j + 2]):
            j += 2
        return j
    for i, w in enumerate(ns):                              # preço sem marca: «por 10», «por apenas 9 e 90», «de 39 por 29», «34 e 99 cada»
        if w in ("por", "a"):
            j = i + 1 + (i + 1 < len(ns) and ns[i + 1] in ("so", "apenas"))
            k = numero(j)
            if k < 0:
                continue
            seg = ns[k + 1:k + 3]
            de = i - 1
            while de >= 0 and (_VALOR.match(ns[de]) or ns[de] == "e"):
                de -= 1
            de_por = 0 <= de < i - 1 and ns[de] == "de"     # «de 39 por 29»
            unid = seg[:1] == ["cada"] or (seg[:1] in (["o"], ["a"]) and seg[1:] and bool(_UNIDADE.match(seg[1])))
            verbo = i > 0 and re.match(r"(?:sai|saindo|leva|leve|custa|custando|fica|ficou|ta|esta|vende|vendendo|compra|pague|paga)$" if w == "por" else
                                       r"(?:sai|saiu|saindo|vende|vendendo|vendido|vendida)$", ns[i - 1])      # «fica a 10 minutos» é distância
            # sem moeda, «por + número» só é preço com verbo de preço, unidade ou «de X por Y»; e nunca antes do que se conta («por 2 quilos»)
            conta = bool(seg) and not unid and (tempo.match(seg[0]) or seg[0] not in ("hoje", "agora", "aqui", "so", "e", "no", "na", "aproveite", "aproveita"))
            # «por apenas 9 e 90», «a nove e noventa», «a cinquenta e nove e noventa e nove»
            centavos = k > j and (bool(re.fullmatch(r"\d\d", ns[k])) or (ns[k] in _DEZENAS and ns[k - 2] not in _DEZENAS) or k - j > 3)
            if centavos and not (seg and (tempo.match(seg[0]) or seg[0] in ("h", "min", "de"))):
                conta = False                               # «por 9 e 90 TÁ BOM»: nada se conta em «9 e 90»
            if w == "a" and i > 0 and (_VALOR.match(ns[i - 1]) or ns[i - 1] in ("daqui", "hora", "horas", "as", "das")):
                continue                                    # «de 8 a 12 e 30», «daqui a 2 e 30»
            # «a» sozinho é também hora escrita sem o S («abre a 8 e 30»): pede verbo de venda ou unidade
            if (de_por or unid or verbo or (centavos and w == "por")) and not conta:
                out |= set(range(i, k + 1)) | (set(range(de, i)) if de_por else set())
        elif w in ("cada", "unidade") and i >= 3 and re.fullmatch(r"\d\d", ns[i - 1]) and ns[i - 2] == "e" and _VALOR.match(ns[i - 3]):
            out |= {i - 3, i - 2, i - 1}
    for i in sorted(out):                                   # a sobra que só anunciava o número: «por», «e», «o»
        for j in (i - 1, i + 1):
            while 0 <= j < len(ns) and j not in out and (ns[j] == "por" and j < i or ns[j] in _COLA and j - 1 in out and j + 1 in out):
                out.add(j)
                j += 1 if j > i else -1
    for i, w in enumerate(brutos):                          # «R$» separado do número
        if w == "r$" and i + 1 < len(ns) and re.match(r"\d", brutos[i + 1]):
            out |= {i, i + 1}
    # «R$ 9 e 99»: os centavos falados depois da marca
    for i in sorted(out):
        if _MARCA.match(ns[i]) and i + 2 < len(ns) and ns[i + 1] in ("e", "com") and _VALOR.match(ns[i + 2]):
            out |= {i + 1, i + 2}
    return sorted(out)


def _sem_preco(txt: str) -> str:
    # 22/12: o que sobra passa pela conferência única do texto aparado (`texto_dito.bem_formado`; «COSTELA A E ALCATRA» não fica).
    # 22/12 (conferência da frente): o preço que sai fecha igual ao número que sai (`numero_sem_fonte.fechar`): a ligação que só
    # existia por causa dele vai junto («PICANHA A R$ 39,90» -> «PICANHA», antes a camada inteira saía) e a marcação não fica vazia
    from motor.etapas.numero_sem_fonte import _BURACO, _diz_algo, fechar
    if "*" in txt and re.search(r"\d", txt) and len(RE_PRECO.findall(txt.replace("*", ""))) > len(RE_PRECO.findall(txt)):
        txt = txt.replace("*", "")                          # «R$ *34*,99»: o destaque parte o número no meio (o inteiro, «*R$ 39,90*», fecha com a marca dele)
    novo, n = RE_PRECO.subn(f" {_BURACO} ", txt)
    if not n:
        return txt
    novo = fechar(novo, txt)
    return novo if _diz_algo(novo) else ""


def _varrer(v):
    """(valor novo, mexeu, sobrou texto) de um texto, lista ou dicionário de props."""
    if isinstance(v, str):
        n = _sem_preco(v)
        return n, n != v, bool(n.strip())
    if isinstance(v, list):
        rs = [_varrer(x) for x in v]
        if not any(m for _, m, _ in rs):                    # «34» numa linha e «,99» na outra
            junto = [x for x in v if isinstance(x, str)]
            if len(junto) > 1 and (RE_PRECO.search("".join(junto)) or RE_PRECO.search(" ".join(junto))) and all(isinstance(x, str) for x in v):
                return [], True, False
        return [n for n, m, s in rs if s or not m], any(m for _, m, _ in rs), any(s for *_, s in rs)
    if isinstance(v, dict):
        out, mexeu, sobrou = {}, False, False
        for k, x in v.items():
            if k in ("numero", "valor", "hora") and _varrer(x)[1]:
                return {}, True, False                      # o cartão É o número: sem ele o modelo escreveria o número de exemplo
            if k in ("preco", "precoDe", "precoPor") and x not in (None, "", False):
                mexeu = True
                continue
            n, m, s = _varrer(x)
            mexeu = mexeu or m
            if m and not s and isinstance(x, str):
                continue
            out[k] = n
            sobrou = sobrou or (s and k in _DIZ)
        return out, mexeu, sobrou
    return v, False, False


_DIZ = frozenset(("texto", "titulo", "palavra", "cta", "apoio", "linhas", "frase", "itens", "sobrelinha", "sub", "nome", "rotulo", "imagem", "img", "logo", "figura"))


def aplicar(edl: dict, pedido: dict | None) -> list[str]:
    """Tira do EDL todo preço escrito, se o pedido proíbe. Devolve o que saiu (vai para origem.preco_proibido). No lugar."""
    if not proibido(pedido):
        return []
    notas = []
    leg = edl.get("legendas") or {}
    pal = leg.get("palavras") or []
    fora = set(palavras([str(w[2]) for w in pal]))
    if fora:
        notas.append("legenda: " + " ".join(str(pal[i][2]) for i in sorted(fora))[:120])
        from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
        leg["palavras"] = sem_palavras(pal, fora)
    for m in list(edl.get("motion") or []):
        if any(s in str(m.get("modelo") or "") for s in SEM_TEXTO_DE_TELA) or not isinstance(m.get("props"), dict):
            continue
        novo, mexeu, sobrou = _varrer(m["props"])
        if not mexeu:
            continue
        notas.append(f"{m.get('id')} ({m.get('modelo')})")
        if sobrou:
            m["props"] = novo
        else:
            CAM.tirar(edl, m)
    fica = []
    for e in edl.get("efeitos") or []:
        alvo = e.get("props") if isinstance(e.get("props"), dict) else e
        novo, mexeu, sobrou = _varrer(alvo)
        if mexeu:
            notas.append(f"efeito {e.get('id') or e.get('efeito')}")
            if not sobrou:
                continue
            if alvo is e:
                e = novo
            else:
                e["props"] = novo
        fica.append(e)
    if edl.get("efeitos"):
        edl["efeitos"] = fica
    if notas:
        o = edl.setdefault("origem", {})
        o["preco_proibido"] = notas[:12]
        q = edl.setdefault("qa", {})                        # o dono vê o que saiu e por quê
        riscos = q.get("riscos") if isinstance(q.get("riscos"), list) else []
        q["riscos"] = riscos + ["PREÇO FORA DA TELA: o pedido proíbe qualquer preço na tela; saiu " + "; ".join(notas[:4])]
    return notas
