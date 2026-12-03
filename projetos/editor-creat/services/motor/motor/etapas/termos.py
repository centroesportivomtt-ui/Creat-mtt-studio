"""Termos fixos da casa (bloco 1, 03/12): `memoria/termos/casa.json` (versionado; o boot copia para o volume pelo `semear`).

Três usos, todos a partir do mesmo arquivo:
- `prompt()`: os termos com `prompt: true` entram nas dicas do ouvido fino (`escuta.dicas_do_pedido`, initial_prompt do turbo);
- `corrigir_segmentos()`: correção pós-transcrição palavra por palavra, inclusive termo de várias palavras ("super cal" ->
  "Super Kal", "creat emitete" -> "creat.MTT"), com os TEMPOS corrigidos junto: mesmo número de palavras troca uma a uma (cada
  palavra fica com o tempo dela); número diferente divide o intervalo [início da primeira, fim da última] pelas letras;
- `ortografia()` e `nomes()`: a parte de uma palavra vira `ORTOGRAFIA_DA_CASA` e `NOMES_DA_CASA` do resolvedor (legenda).

A comparação é por fichas normalizadas (minúsculas, sem acento, pontuação vira espaço: "creat.MTT" = "creat mtt") e só casa em
palavra inteira, a variante mais longa primeiro ("grupo super cal" antes de "super cal"). Idempotente: a grafia casa com ela
mesma e não conta como troca. Nunca levanta: arquivo ausente ou ilegível = lista vazia (a transcrição fica como está).
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import unicodedata

_CACHE: dict = {}
_PONTA = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


def fichas(txt: str) -> list[str]:
    t = unicodedata.normalize("NFD", str(txt).lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).split()


def arquivo(raiz: pathlib.Path | str | None = None) -> pathlib.Path:
    if raiz is None:
        from motor import config
        raiz = os.environ.get("EDITOR_MEMORIA") or config.MEMORIA
    return pathlib.Path(raiz) / "termos" / "casa.json"


def carregar(raiz=None) -> list[dict]:
    """[{grafia, variantes: [[fichas]...], prompt}] (cache pelo mtime). Item sem grafia é ignorado."""
    p = arquivo(raiz)
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return []
    c = _CACHE.get(str(p))
    if c and c[0] == mt:
        return c[1]
    try:
        bruto = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for t in (bruto.get("termos") if isinstance(bruto, dict) else None) or []:
        if not isinstance(t, dict) or not str(t.get("grafia") or "").strip():
            continue
        g = " ".join(str(t["grafia"]).split())
        vs, vistos = [], set()
        for v in [g] + [str(x) for x in (t.get("variantes") or [])]:
            f = tuple(fichas(v))
            if f and f not in vistos:
                vistos.add(f)
                vs.append(list(f))
        out.append({"grafia": g, "variantes": vs, "prompt": bool(t.get("prompt", True))})
    _CACHE[str(p)] = (mt, out)
    return out


def versao(raiz=None) -> str:
    """Assinatura curta do conteúdo (entra na marca `alinhamento.termos` da transcrição: lista mudou, corrige de novo)."""
    base = json.dumps([[t["grafia"], t["variantes"]] for t in carregar(raiz)], ensure_ascii=False)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:12]


def prompt(raiz=None) -> list[str]:
    return [t["grafia"] for t in carregar(raiz) if t["prompt"]]


def ortografia(raiz=None) -> dict:
    """Variante de UMA ficha -> grafia de uma palavra (para a legenda, palavra a palavra)."""
    out = {}
    for t in carregar(raiz):
        if len(t["grafia"].split()) != 1:
            continue
        for v in t["variantes"]:
            if len(v) == 1:
                out[v[0]] = t["grafia"]
    return out


def nomes(raiz=None) -> set:
    """Fichas das grafias (a legenda mantém nome da casa mesmo com confiança baixa do reconhecimento)."""
    out = set()
    for t in carregar(raiz):
        for w in t["grafia"].split():
            f = fichas(w)
            if f:
                out |= {" ".join(f), "".join(f)}          # "creat.MTT": o norm() do resolvedor dá "creat mtt"
    return out


def _regras(termos: list[dict]) -> list[tuple[list[str], str]]:
    regras = [(v, t["grafia"]) for t in termos for v in t["variantes"]]
    regras.sort(key=lambda r: (-len(r[0]), -sum(len(x) for x in r[0])))
    return regras


def _dividir(s: float, e: float, partes: list[str]) -> list[tuple[float, float]]:
    """[s, e] dividido pelas letras de cada parte (termo que vira mais palavras do que foi dito)."""
    pesos = [max(1, len("".join(fichas(x)))) for x in partes]
    tot, out, a = float(sum(pesos)), [], s
    for i, w in enumerate(pesos):
        b = e if i == len(pesos) - 1 else a + (e - s) * w / tot
        out.append((round(a, 3), round(b, 3)))
        a = b
    return out


def corrigir_palavras(pal: list[list], termos: list[dict] | None = None) -> tuple[list[list], int]:
    """pal = [[s, e, texto, conf], ...]. Devolve (nova lista, trocas). Pontuação de fora da primeira e da última palavra fica
    ("super cal," -> "Super Kal,"); a confiança do termo é a menor das palavras trocadas (corrigido não vira certeza)."""
    termos = carregar() if termos is None else termos
    if not pal or not termos:
        return [list(p) for p in pal], 0
    regras = _regras(termos)
    fw = [fichas(p[2]) for p in pal]
    out, trocas, i, n = [], 0, 0, len(pal)
    while i < n:
        achou = None
        if fw[i]:
            for var, graf in regras:
                acc, j = [], i
                while j < n and len(acc) < len(var):
                    acc += fw[j]
                    j += 1
                    if acc != var[:len(acc)]:
                        break
                if acc == var:
                    achou = (j, graf)
                    break
        if not achou:
            out.append(list(pal[i]))
            i += 1
            continue
        j, graf = achou
        orig = pal[i:j]
        pre = _PONTA.match(str(orig[0][2])).group(1)
        pos = _PONTA.match(str(orig[-1][2])).group(3)
        partes = graf.split()
        partes[0], partes[-1] = pre + partes[0], partes[-1] + pos
        conf = min(float(p[3]) for p in orig)
        if len(partes) == len(orig):
            novas = [[p[0], p[1], partes[k], p[3]] for k, p in enumerate(orig)]
        else:
            novas = [[a, b, partes[k], conf] for k, (a, b) in enumerate(_dividir(float(orig[0][0]), float(orig[-1][1]), partes))]
        if [x[2] for x in novas] != [x[2] for x in orig]:
            trocas += 1
        out += novas
        i = j
    return out, trocas


def corrigir_segmentos(segmentos: list[dict], termos: list[dict] | None = None) -> tuple[list[dict], int]:
    """Cada segmento com `palavras` corrigidas; o `texto` do segmento é refeito das palavras só quando houve troca nele."""
    termos = carregar() if termos is None else termos
    out, total = [], 0
    for s in segmentos or []:
        pal = s.get("palavras") or []
        if not pal or not termos:
            out.append(dict(s))
            continue
        novas, k = corrigir_palavras(pal, termos)
        if k:
            out.append({**s, "palavras": novas, "texto": " ".join(str(p[2]) for p in novas)})
            total += k
        else:
            out.append(dict(s))
    return out, total
