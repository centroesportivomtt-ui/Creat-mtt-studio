"""19/12 (prova 11, diretor de produção: "o pedido tinha 90 s e saiu 61,5 s; passou calado"). A duração que o dono pediu vira
`origem.duracao_pedida` na direção; quando o filme fica longe dela (mais de 15% ou 8 s), o editor entrega dizendo o porquê, nos
riscos da versão e na conferência (checagem `duracao_pedida`, aviso que não segura: faltar material bom não trava o filme)."""
from __future__ import annotations

import re

FOLGA_FRAC = 0.15
FOLGA_S = 8.0
PREFIXO = "DURAÇÃO DIFERENTE DO PEDIDO"


def do_pedido(pedido: dict | None, direcao: dict | None = None) -> float | None:
    """A duração pedida, em segundos: o campo do pedido; senão o texto ("1:30", "90 s", "90 segundos", "1 minuto e meio");
    senão o alvo da direção."""
    p = pedido or {}
    for v in (p.get("duracao_alvo"),):
        try:
            if v and float(v) >= 5:
                return float(v)
        except (TypeError, ValueError):
            pass
    txt = str(p.get("texto") or "").lower()
    m = re.search(r"\b(\d{1,2}):([0-5]\d)\b", txt)
    if m and 5 <= int(m.group(1)) * 60 + int(m.group(2)) <= 600:
        return float(int(m.group(1)) * 60 + int(m.group(2)))
    m = re.search(r"\b(\d{2,3})\s*(?:s\b|seg\b|segundos?\b)", txt)
    if m and 5 <= int(m.group(1)) <= 600:
        return float(m.group(1))
    if "minuto e meio" in txt:
        return 90.0
    m = re.search(r"\b(\d)\s*minutos?\b", txt)
    if m:
        return float(int(m.group(1)) * 60)
    try:
        v = float((direcao or {}).get("duracao_alvo") or 0)
        return v if v >= 5 else None
    except (TypeError, ValueError):
        return None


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
