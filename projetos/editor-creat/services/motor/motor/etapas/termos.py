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

Revisão 03/12 (item 9): variante que também é palavra ou nome legítimo ("juan", "sumeria", "cimeria") tem `contexto` no
arquivo: a palavra logo antes (`antes`) ou logo depois (`depois`) desmente a troca e ela não acontece ("Juan Carlos", "San
Juan", "a Suméria antiga", "civilização suméria"). Essas variantes ficam FORA de `ortografia()` (a legenda troca palavra a
palavra, sem ver a vizinha); a troca delas acontece só aqui, na transcrição, onde a vizinha é vista.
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
        ctx = {}
        for c in t.get("contexto") or []:
            if not isinstance(c, dict):
                continue
            antes = {" ".join(fichas(x)) for x in c.get("antes") or [] if fichas(x)}
            depois = {" ".join(fichas(x)) for x in c.get("depois") or [] if fichas(x)}
            for v in c.get("variantes") or []:
                f = tuple(fichas(v))
                if f:
                    a, d = ctx.get(f, (set(), set()))
                    ctx[f] = (a | antes, d | depois)
        out.append({"grafia": g, "variantes": vs, "prompt": bool(t.get("prompt", True)),
                    "contexto": {k: (sorted(a), sorted(d)) for k, (a, d) in ctx.items()}})
    _CACHE[str(p)] = (mt, out)
    return out


def versao(raiz=None) -> str:
    """Assinatura curta do conteúdo (entra na marca `alinhamento.termos` da transcrição: lista mudou, corrige de novo)."""
    base = json.dumps([[t["grafia"], t["variantes"]] + ([sorted([list(k), list(v)] for k, v in t["contexto"].items())]
                                                       if t.get("contexto") else []) for t in carregar(raiz)], ensure_ascii=False)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:12]


def prompt(raiz=None) -> list[str]:
    return [t["grafia"] for t in carregar(raiz) if t["prompt"]]


def excecoes(raiz=None) -> dict:
    """Ficha de UMA variante -> (antes, depois): as vizinhas que desmentem a troca ("juan" antes de "carlos"). A legenda troca
    palavra por palavra (vocabulário do dono e ortografia fixa) e consulta isto para não escrever "Ruan Carlos"."""
    out: dict = {}
    for t in carregar(raiz):
        for k, (a, d) in (t.get("contexto") or {}).items():
            if len(k) == 1:
                x = out.setdefault(k[0], (set(), set()))
                x[0].update(a)
                x[1].update(d)
    return out


def ortografia(raiz=None) -> dict:
    """Variante de UMA ficha -> grafia de uma palavra (para a legenda, palavra a palavra). Variante com `contexto` fica de
    fora: sem a vizinha, a legenda não sabe se é o nome da casa ou outro ("Juan Carlos")."""
    out = {}
    for t in carregar(raiz):
        if len(t["grafia"].split()) != 1:
            continue
        for v in t["variantes"]:
            if len(v) == 1 and tuple(v) not in (t.get("contexto") or {}):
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


def _regras(termos: list[dict]) -> list[tuple[list[str], str, tuple]]:
    """(variante, grafia, (antes, depois)): `antes`/`depois` = fichas vizinhas que desmentem a troca (vazio = sempre troca)."""
    regras = [(v, t["grafia"], tuple(set(x) for x in (t.get("contexto") or {}).get(tuple(v), ((), ()))))
              for t in termos for v in t["variantes"]]
    regras.sort(key=lambda r: (-len(r[0]), -sum(len(x) for x in r[0])))
    return regras


def _desmentida(ctx: tuple, fw: list[list[str]], i: int, j: int) -> bool:
    """A palavra logo antes de pal[i] ou logo depois de pal[j-1] está na lista de exceções da variante."""
    antes, depois = ctx
    ant = fw[i - 1][-1] if i > 0 and fw[i - 1] else None
    prox = fw[j][0] if j < len(fw) and fw[j] else None
    return (ant is not None and ant in antes) or (prox is not None and prox in depois)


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
            for var, graf, ctx in regras:
                acc, j = [], i
                while j < n and len(acc) < len(var):
                    acc += fw[j]
                    j += 1
                    if acc != var[:len(acc)]:
                        break
                if acc == var and not _desmentida(ctx, fw, i, j):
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
