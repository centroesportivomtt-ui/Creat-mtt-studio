"""O que mudou de uma versão para a outra, em frases curtas para o dono (09/12: "não sei se o vídeo foi mesmo corrigido").

Função pura e barata: compara o EDL da versão com o da anterior sem abrir vídeo nem chamar cérebro. Olha só o que o dono
percebe ao assistir: duração, trechos de fala que entraram ou saíram, número de planos, música, legendas, grafismos e efeitos.

    resumir(edl)                -> dict leve (dá para guardar em cache em vez do EDL inteiro)
    comparar(novo, anterior)    -> lista de frases (resumos de `resumir`)
    mudancas(edl, edl_anterior) -> atalho: resumir os dois e comparar

O conserto local já escreve o que fez (origem.conserto_local.feitos); quem monta a lista de versões usa essas frases quando
existem e esta comparação quando não existem.
"""
from __future__ import annotations

import pathlib

LIMITE = 8
SOBREPOR = 0.5           # dois trechos de fala são "o mesmo" quando a parte em comum cobre metade do menor
MIN_DURACAO_S = 0.5       # diferença de duração menor que isso não é mudança que se perceba


def _num(x, padrao: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return padrao


def _s(x: float) -> str:
    """1 casa, vírgula decimal, sem ',0' sobrando: 3,2 s / 42 s."""
    t = f"{x:.1f}".replace(".", ",")
    return t[:-2] if t.endswith(",0") else t


def _nome_trilha(chave) -> str | None:
    if not chave or not isinstance(chave, str):
        return None
    p = pathlib.PurePosixPath(chave)
    nome = p.stem if p.stem not in ("audio", "trilha", "musica", "original") else (p.parent.name or p.stem)
    return nome.replace("_", " ").replace("-", " ").strip() or None


def resumir(edl: dict | None) -> dict:
    """Só o que a comparação usa. Aceita EDL incompleto (versão antiga, teste) sem quebrar."""
    e = edl if isinstance(edl, dict) else {}
    if e.get("_resumo"):
        return e
    voz = []
    for v in e.get("voz") or []:
        if not isinstance(v, dict):
            continue
        s0, s1 = _num(v.get("s0")), _num(v.get("s1"))
        voz.append({"fonte": str(v.get("fonte") or ""), "s0": min(s0, s1), "s1": max(s0, s1),
                    "texto": (v.get("texto") or "").strip(), "t0": _num(v.get("t0"))})
    tr = e.get("trilha") if isinstance(e.get("trilha"), dict) else {}
    faixas = [f.get("chave") for f in (tr.get("faixas") or []) if isinstance(f, dict) and f.get("chave")]
    musicas = [m for m in ([tr.get("chave")] + faixas) if m]
    musicas = list(dict.fromkeys(musicas))               # sem repetir (a 1a faixa é a mesma de trilha.chave)
    leg = e.get("legendas") if isinstance(e.get("legendas"), dict) else {}
    return {"_resumo": True, "duracao": _num(e.get("duracao")), "planos": len(e.get("planos") or []), "voz": voz,
            "musicas": musicas, "legendas": bool(leg.get("palavras")), "motion": len(e.get("motion") or []),
            "fx": len(e.get("fx") or [])}


def _mesmo(a: dict, b: dict) -> bool:
    if a["fonte"] != b["fonte"]:
        return False
    comum = min(a["s1"], b["s1"]) - max(a["s0"], b["s0"])
    menor = max(0.05, min(a["s1"] - a["s0"], b["s1"] - b["s0"]))
    return comum >= SOBREPOR * menor


def _citar(v: dict) -> str:
    txt = " ".join(v["texto"].split())
    if txt:
        return "«" + (txt if len(txt) <= 48 else txt[:47].rstrip() + "…") + "»"
    return f"um trecho de {_s(v['s1'] - v['s0'])} s"


def _falas(lista: list[dict], verbo_um: str, verbo_varios: str) -> list[str]:
    if not lista:
        return []
    lista = sorted(lista, key=lambda v: v["t0"])
    if len(lista) == 1:
        return [f"{verbo_um} a fala {_citar(lista[0])}"]
    if len(lista) == 2:
        return [f"{verbo_varios} 2 falas: {_citar(lista[0])} e {_citar(lista[1])}"]
    return [f"{verbo_varios} {len(lista)} falas, entre elas {_citar(lista[0])}"]


def _contagem(n: int, antes: int, um: str, varios: str) -> str | None:
    if n == antes:
        return None
    d = n - antes
    nome = um if abs(d) == 1 else varios
    return f"{abs(d)} {nome} a {'mais' if d > 0 else 'menos'} ({antes} → {n})"


def comparar(novo: dict, anterior: dict | None, *, limite: int = LIMITE) -> list[str]:
    """Frases do que mudou de `anterior` para `novo` (resumos ou EDLs). Sem anterior: lista vazia."""
    if anterior is None:
        return []
    a, b = resumir(anterior), resumir(novo)
    out: list[str] = []
    dd = b["duracao"] - a["duracao"]
    if abs(dd) >= MIN_DURACAO_S:
        out.append(f"Ficou {_s(abs(dd))} s mais {'longo' if dd > 0 else 'curto'} ({_s(a['duracao'])} → {_s(b['duracao'])} s)")
    sairam = [v for v in a["voz"] if not any(_mesmo(v, x) for x in b["voz"])]
    entraram = [v for v in b["voz"] if not any(_mesmo(v, x) for x in a["voz"])]
    out += _falas(sairam, "Saiu", "Saíram")
    out += _falas(entraram, "Entrou", "Entraram")
    c = _contagem(b["planos"], a["planos"], "plano", "planos")
    if c:
        out.append(c)
    if a["musicas"] != b["musicas"]:
        na, nb = [_nome_trilha(m) for m in a["musicas"]], [_nome_trilha(m) for m in b["musicas"]]
        if not b["musicas"]:
            out.append("A música saiu")
        elif not a["musicas"]:
            out.append(f"Entrou música: «{nb[0]}»")
        elif len(b["musicas"]) != len(a["musicas"]) and set(a["musicas"]) & set(b["musicas"]):
            out.append(f"Agora são {len(b['musicas'])} músicas (antes {len(a['musicas'])})")
        else:
            out.append(f"Música trocada: «{na[0]}» → «{nb[0]}»")
    if a["legendas"] != b["legendas"]:
        out.append("Legendas ligadas" if b["legendas"] else "Legendas desligadas")
    c = _contagem(b["motion"], a["motion"], "grafismo", "grafismos")
    if c:
        out.append(c)
    c = _contagem(b["fx"], a["fx"], "efeito", "efeitos")
    if c:
        out.append(c)
    return out[:max(0, limite)]


def mudancas(edl: dict, edl_anterior: dict | None, *, limite: int = LIMITE) -> list[str]:
    return comparar(edl, edl_anterior, limite=limite)
