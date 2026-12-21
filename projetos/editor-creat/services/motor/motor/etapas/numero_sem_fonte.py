"""21/12 (prova 14, diretor de produção: «número na tela que não está na fala gravada nem no pedido tem que sair»). O título
«100% OFFLINE · SÓ NO BOCA A BOCA» inventou o 100%: a fala dizia «ela é offline» e «a mídia dele é boca a boca». A regra da casa
é verdade no conteúdo, e o proibido do pedido diz «afirmar resultado, número ou contrato que não aconteceu».

Roda na montagem, ANTES da verificação de fatos, de graça: em todo texto de tela (camadas e efeitos, menos a legenda, que É a
fala, e o crédito do chip), o número (com %, R$, x, mil...) que nem a fala do filme nem o pedido do cliente dizem sai do texto. A
camada que fica sem texto sai. O número dito na fala ou escrito no pedido fica (e a conferência de fatos só avisa)."""
from __future__ import annotations

import re

from motor.etapas.qa import fatos as F

RE_NUM = re.compile(r"(?:R\$\s*)?\d+(?:[.,]\d+)*\s*(?:%|x\b|mil\b|k\b)?", re.I)
CHAVES_TEXTO = ("texto", "titulo", "palavra", "cta", "apoio", "linhas", "frase")
SEM_TEXTO_DE_TELA = ("legenda", "chip")


def _valores_de_texto(texto: str) -> set[float]:
    toks = [(w, 0.0) for w in re.findall(r"[\w,.]+", F._sem_acento(texto or ""))]
    out = set()
    for tipo, v, _t, _d in F._numeros(toks):
        if tipo == "num" or v:
            out.add(round(float(v), 4))
    return out


def _valor(tok: str) -> float | None:
    d = re.sub(r"(?i)r\$|%|\bx\b|\bmil\b|\bk\b|\s", "", tok)
    try:
        v, _ = F._valor_digitos(d)
    except (ValueError, IndexError):
        return None
    if re.search(r"(?i)\bmil\b|\bk\b", tok):
        v *= 1000
    return round(v, 4)


def _limpar(txt: str, ditos: set[float]) -> tuple[str, list[str]]:
    tirados = []

    def troca(m):
        tok = m.group(0)
        v = _valor(tok)
        if v is None or v in ditos:
            return tok
        tirados.append(tok.strip())
        return ""
    novo = RE_NUM.sub(troca, txt)
    novo = re.sub(r"\s{2,}", " ", re.sub(r"^\s*[·|\-–—:,]\s*|\s*[·|\-–—:,]\s*$", "", novo.strip())).strip()
    return novo, tirados


_PRECO_PARTIDO = re.compile(r"(?<![\d,.])(\d{1,4})\s*(?:reais|real)?\s*(?:e|com|v[ií]rgula)?\s+[,.]?(\d{2})(?![\d,.])", re.I)
_SO_LIGACAO = frozenset(("o", "a", "os", "as", "de", "do", "da", "por", "kg", "quilo", "quilos", "reais", "real", "cada", "un", "unidade", "so",
                         "apenas", "em", "no", "na", "e", "l", "g", "ml", "litro", "litros", "r", "ou", "com", "ao"))


def _precos_ditos(texto: str) -> set[float]:
    """21/12 (Super Kal do açougue: o cartão «R$ 34,99 O KG» virou «O KG»): o preço falado chega da transcrição partido («por 34 99kg»,
    «34 e 99», «trinta e quatro e noventa e nove»). O inteiro seguido de dois algarismos também vale como o preço com centavos."""
    out: set[float] = set()
    t = F._sem_acento(texto or "")
    for a, b in _PRECO_PARTIDO.findall(t):
        out.add(round(float(f"{int(a)}.{b}"), 4))
    toks = [(w, 0.0) for w in re.findall(r"[\w,.]+", t)]
    try:
        seq = F._numeros(toks)
    except Exception:  # noqa: BLE001 - sem ler os números por extenso, valem os algarismos
        seq = []
    for i, (tipo, v, _t, dec) in enumerate(seq):
        if tipo != "num" or dec or v != int(v) or v <= 0:
            continue
        j = i + 1
        if j < len(seq) and seq[j][0] in ("e", "com", "reais", "real", "virgula"):
            j += 1
        if j < len(seq) and seq[j][0] == "num" and not seq[j][3] and seq[j][1] == int(seq[j][1]) and 0 < seq[j][1] < 100:
            out.add(round(v + seq[j][1] / 100.0, 4))
    return out


def _diz_algo(texto: str) -> bool:
    """O que sobrou depois de tirar o número ainda diz alguma coisa? «O KG», «POR», «CADA» não dizem."""
    return any(w not in _SO_LIGACAO for w in re.findall(r"[a-z0-9]+", F._sem_acento(texto or "").lower()))


def aplicar(edl: dict, pedido: str = "") -> list[str]:
    ditos = _valores_de_texto(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or []))
    ditos |= _valores_de_texto(pedido)
    for t in re.findall(r"\d+(?:[.,]\d+)*", pedido or ""):
        v = _valor(t)
        if v is not None:
            ditos.add(v)
    for t in re.findall(r"\d+(?:[.,]\d+)*", " ".join(str(v.get("texto") or "") for v in edl.get("voz") or [])):
        v = _valor(t)
        if v is not None:
            ditos.add(v)
    ditos |= _precos_ditos(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or []))
    ditos |= _precos_ditos(pedido)
    notas, vazias = [], []
    camadas = [("motion", m, m.get("props") if isinstance(m.get("props"), dict) else None) for m in edl.get("motion") or []]
    camadas += [("efeitos", e, e.get("props") if isinstance(e.get("props"), dict) else e) for e in edl.get("efeitos") or []]
    for lista, m, pr in camadas:
        if pr is None or any(s in str(m.get("modelo") or m.get("efeito") or "") for s in SEM_TEXTO_DE_TELA):
            continue
        sobrou_texto = False
        mexeu = False
        for k in CHAVES_TEXTO:
            v = pr.get(k)
            if isinstance(v, str) and v.strip():
                novo, tir = _limpar(v, ditos)
                if tir and not _diz_algo(novo):
                    novo = ""                              # «R$ 34,99 O KG» sem o preço seria «O KG»: a camada sai inteira
                if tir:
                    pr[k] = novo
                    mexeu = True
                    notas.append(f"{m.get('id')}: «{v}» -> «{novo}» (número que a fala e o pedido não dizem: {', '.join(tir)})")
                sobrou_texto = sobrou_texto or bool(pr[k].strip())
            elif isinstance(v, list):
                nl = []
                for x in v:
                    if isinstance(x, str):
                        novo, tir = _limpar(x, ditos)
                        if tir and not _diz_algo(novo):
                            novo = ""
                        if tir:
                            mexeu = True
                            notas.append(f"{m.get('id')}: «{x}» -> «{novo}» (número que a fala e o pedido não dizem: {', '.join(tir)})")
                        if novo.strip():
                            nl.append(novo)
                    else:
                        nl.append(x)
                pr[k] = nl
                sobrou_texto = sobrou_texto or any(str(x).strip() for x in nl)
        if mexeu and not sobrou_texto:
            vazias.append((lista, m))
    for lista, m in vazias:
        edl[lista] = [x for x in edl.get(lista) or [] if x is not m]
        notas.append(f"{m.get('id')}: a camada ficou sem texto e saiu")
    if notas:
        o = edl.setdefault("origem", {})
        o["numero_sem_fonte"] = notas[:12]
        q = edl.setdefault("qa", {})
        riscos = q.get("riscos") if isinstance(q.get("riscos"), list) else []
        q["riscos"] = riscos + [f"NÚMERO SEM FONTE TIRADO DA TELA: {n}" for n in notas[:6]]
    return notas
