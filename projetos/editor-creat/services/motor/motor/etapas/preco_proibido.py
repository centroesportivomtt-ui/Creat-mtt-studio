"""22/12 (açougue do Super Kal): o pedido dizia «proibido: qualquer preço na tela, nenhum foi confirmado», a fala diz «34,99 o quilo» e a
legenda escreveu 34,99 gigante. Quando o cliente proíbe preço na tela, nenhum preço é escrito: a palavra do preço sai da legenda (a fala
continua) e sai de cartão, rótulo, título e elemento. Roda em toda montagem, de graça; vale também para o conserto que refaz a legenda."""
from __future__ import annotations

import re

from motor.apoio_externo.regras import norm
from motor.etapas import camadas as CAM

_FIM = r"\s*(?:$|[:;,.!?(]|(?:na|em) (?:tela|nenhum|lugar|legenda)|no (?:video|filme|reel|texto)|escrit|aparecendo|em lugar)"
_ITEM = re.compile(r"^(?:qualquer|nenhum|todo(?: e qualquer)?|algum|os?|mostrar|colocar|por|escrever|exibir|aparecer|tem|ter|texto (?:de|com)|cartao (?:de|com)|"
                   r"legenda com|falar)?\s*(?:qualquer |o |os |nenhum )?(?:precos?|valor(?:es)? em reais)" + _FIM)
_TEXTO = re.compile(r"\b(?:sem|nenhum|nada de|(?:nao|nunca)(?: (?:quero|pode|deve|e para|e pra))?(?: (?:que )?(?:mostr\w*|coloc\w*|coloqu\w*|po[er]\w*|ponha|escrev\w*|"
                    r"exib\w*|aparec\w*|ter|tenha|bot\w*))?(?: (?:o|os|nenhum|qualquer))?)\s+(?:nenhum |qualquer |os? )?precos?" + _FIM)

_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,4}[.,]\d{2}(?!\d)|\d{1,5}"
_UNID = r"(?:\s*(?:o|a|cada|/)?\s*(?:kg|quilos?|unidade|un|litro|pacote|duzia)\b)?"
RE_PRECO = re.compile(rf"(?:\b(?:por|so|só|apenas|a partir de)\s+)?(?:(?:r\$\s*(?:{_NUM}))|(?<![\d.,])\d{{1,4}},\d{{2}}(?![\d,%])|(?<![\d.,])(?:{_NUM})\s*(?:reais|centavos)\b"
                      rf"(?:\s+e\s+\d{{1,2}}(?:\s*centavos)?)?){_UNID}", re.I)
_MARCA = re.compile(r"^(?:reais|real|centavos?|quilo|kg)$")
_VALOR = re.compile(r"^(?:\d[\d ]*|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|"
                    r"vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento)$")
_COLA = frozenset(("e", "o", "a", "por", "com", "um", "uma"))
SEM_TEXTO_DE_TELA = ("legenda",)


def proibido(pedido: dict | None) -> bool:
    """O pedido proíbe preço na tela? «Preço errado», «inventar preço» e «preço que não foi dito» não proíbem o preço certo."""
    p = pedido if isinstance(pedido, dict) else {}
    itens = p.get("proibido") or []
    if any(_ITEM.search(_plano(x)) for x in ([itens] if isinstance(itens, str) else itens)):
        return True
    return bool(_TEXTO.search(_plano(p.get("texto"))))


def _plano(x) -> str:
    """Minúsculo e sem acento, com a pontuação (`norm` a tira, e ela diz onde a proibição termina)."""
    import unicodedata
    t = unicodedata.normalize("NFD", str(x or "").lower())
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


def palavras(textos: list[str]) -> list[int]:
    """Índices das palavras que escrevem um preço: o número com a marca dele («34,99 o quilo», «dez reais», «9,99»). Número que não é preço
    («14 vídeos», «2 quilos», «às 8 e 30») fica."""
    ns = [" ".join(norm(w).split()) for w in textos]
    brutos = [_plano(w).strip(".,;:!?") for w in textos]
    certo = {i for i, w in enumerate(brutos) if re.search(r"r\$", w) or re.fullmatch(r"(?:r\$)?\d{1,3}(?:\.?\d{3})*,\d{2}", w)}
    out = set(certo)
    for i, w in enumerate(ns):
        if not _MARCA.match(w):
            continue
        j, achou, leva = i - 1, False, set()
        while j >= 0 and i - j <= 9 and (_VALOR.match(ns[j]) or ns[j] in _COLA or _MARCA.match(ns[j]) or j in certo):
            if _VALOR.match(ns[j]) or j in certo or (ns[j] in ("um", "uma") and w in ("real", "centavo")):
                achou = True
                leva |= set(range(j, i))
            j -= 1
        if achou and (w not in ("quilo", "kg") or leva & certo or any(_MARCA.match(ns[k]) for k in leva) or sum(bool(_VALOR.match(ns[k])) for k in leva) > 1):
            out |= leva | {i}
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
    from motor.etapas.numero_sem_fonte import _diz_algo
    novo = RE_PRECO.sub(" ", txt)
    if novo == txt:
        return txt
    novo = re.sub(r"\*\s*\*", "", re.sub(r"\s{2,}", " ", novo))
    novo = re.sub(r"^[\s·|\-–—:,/]+|[\s·|\-–—:,/]+$", "", novo)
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
        leg["palavras"] = [w for i, w in enumerate(pal) if i not in fora]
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
    return notas
