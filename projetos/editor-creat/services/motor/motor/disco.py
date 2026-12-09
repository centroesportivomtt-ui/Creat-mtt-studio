"""Disco do volume de dados (09/12/2026): um ENOSPC no meio da montagem derrubava a versão.

Antes de cada etapa pesada (`garantir`):
1. mede o espaço livre do volume de dados (`cfg.dados`);
2. faltou: limpa o cache antigo, nesta ordem, até sobrar o mínimo:
   a. pastas de trabalho (`<dados>/tmp/montagem/<p>/<v>` e `<dados>/tmp/qa/<p>/<v>`) de versões ENTREGUES ou RETIRADAS
      (reprovada, erro, linha apagada por "limpar versões", projeto que não existe mais). O filme entregue mora no
      armazenamento (`saidas/`), não aqui: só sai o intermediário. Nunca sai a pasta de versão aprovada que ainda não foi
      entregue, nem de versão com job pendente ou rodando;
   b. o cache de sons reais mais velho (por uso), com a proteção de uso recente do próprio módulo de som;
3. ainda faltou: `DiscoCheio` ("disco cheio: liberei X GB, faltam Y GB"), antes de a etapa começar a escrever. O worker
   para a etapa com essa frase para o dono; a versão fica em "erro" (refazer depois de liberar espaço volta a montar).

Nunca apaga: gravações (armazenamento/entrada), leituras delas (derivados), saídas de versão (armazenamento/saidas),
marcas, banco, memória. Só mexe em `<dados>/tmp/{montagem,qa}` e `<dados>/cache/sons_reais`.

Mínimos (GB), por etapa: EDITOR_DISCO_MIN_GB_<ETAPA> (MONTAGEM 1.5, RENDER_KIT 1.0, MASTER 1.0) ou EDITOR_DISCO_MIN_GB
para todas. A montagem chama `garantir(cfg, "render_kit")` e `garantir(cfg, "master")` antes dessas fases (ponto de
chamada dentro de etapas/montagem, a cargo de quem cuida dela); o worker já confere antes da etapa "montagem".
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import re
import shutil

from motor.etapas import ErroDefinitivo

log = logging.getLogger("motor.disco")
GB = 1 << 30
MINIMOS_GB = {"montagem": 1.5, "render_kit": 1.0, "master": 1.0}
ETAPAS_DO_WORKER = ("montagem",)                 # etapas da fila conferidas pelo worker antes de rodar
MSG = "disco cheio"                              # começo fixo: a mesa e o pipeline reconhecem a causa
_RE_V = re.compile(r"^v[0-9]{1,3}$")
_RE_P = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RETIRADAS = ("reprovada", "erro")


class DiscoCheio(ErroDefinitivo):
    """Etapa parada antes de começar: o disco não tem o mínimo nem depois da limpeza. Nova tentativa só depois de liberar."""

    def __init__(self, etapa: str, liberado: int, falta: int):
        self.etapa, self.liberado, self.falta = etapa, liberado, falta
        super().__init__(f"{MSG}: liberei {_gb(liberado)} GB, faltam {_gb(falta)} GB")


def _gb(n: float) -> str:
    return f"{max(0.0, n) / GB:.1f}".replace(".", ",")


def minimo_bytes(etapa: str) -> int:
    for var in (f"EDITOR_DISCO_MIN_GB_{etapa.upper()}", "EDITOR_DISCO_MIN_GB"):
        v = os.environ.get(var, "").strip()
        if v:
            try:
                return int(max(0.0, float(v.replace(",", "."))) * GB)
            except ValueError:
                pass
    return int(MINIMOS_GB.get(etapa, 1.0) * GB)


def livre(dados) -> int:
    p = pathlib.Path(dados)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def estado(cfg) -> dict:
    """Para a /saude: livre, total, o mínimo da montagem e se ela cabe agora."""
    p = pathlib.Path(cfg.dados)
    du = shutil.disk_usage(p if p.exists() else p.parent)
    m = minimo_bytes("montagem")
    return {"livre_gb": round(du.free / GB, 1), "total_gb": round(du.total / GB, 1), "minimo_montagem_gb": round(m / GB, 1),
            "ok": du.free >= m}


# ---------------------------------------------------------------- limpeza
def _tamanho(d: pathlib.Path) -> int:
    n = 0
    for f in d.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                n += f.stat().st_size
        except OSError:
            pass
    return n


def _situacao(con, p: str, v: str, cache: dict) -> str:
    """"livre" (pode apagar o intermediário) ou "guarda". Sem banco: guarda tudo."""
    if con is None:
        return "guarda"
    if p not in cache:
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        if r is None:
            cache[p] = None
        else:
            try:
                d = json.loads(r["dados"] or "{}")
            except ValueError:
                d = {}
            vs = {x["id"]: x["estado"] for x in con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (p,))}
            ativos = {x["alvo"] for x in con.execute(
                "SELECT alvo FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando')", (p,))}
            cache[p] = {"versoes": vs, "aprovadas": set((d.get("aprovadas") or {})), "ativos": ativos}
    info = cache[p]
    if info is None:
        return "livre"                                   # projeto que não existe mais: tudo dele é resto
    if v in info["ativos"]:
        return "guarda"
    est = info["versoes"].get(v)
    if est is None:
        return "livre"                                   # versão retirada por "limpar versões"
    if v in info["aprovadas"] and est != "entregue":
        return "guarda"
    return "livre" if est == "entregue" or est in _RETIRADAS else "guarda"


def limpar_intermediarios(cfg, con, *, ate: int | None = None) -> int:
    """Apaga pastas de trabalho de versões entregues ou retiradas (a mais antiga primeiro) até liberar `ate` bytes."""
    raiz = pathlib.Path(cfg.dados) / "tmp"
    cands = []
    for etapa_dir in ("montagem", "qa"):
        base = raiz / etapa_dir
        if not base.is_dir() or base.is_symlink():
            continue
        for pd in base.iterdir():
            if not pd.is_dir() or pd.is_symlink() or not _RE_P.match(pd.name):
                continue
            for vd in pd.iterdir():
                if vd.is_dir() and not vd.is_symlink() and _RE_V.match(vd.name):
                    try:
                        cands.append((vd.stat().st_mtime, vd, pd.name))
                    except OSError:
                        pass
    cache: dict = {}
    liberado = 0
    for _, vd, p in sorted(cands, key=lambda x: x[0]):
        if ate is not None and liberado >= ate:
            break
        if _situacao(con, p, vd.name, cache) != "livre":
            continue
        n = _tamanho(vd)
        shutil.rmtree(vd, ignore_errors=True)
        liberado += n - (_tamanho(vd) if vd.exists() else 0)
    return liberado


def limpar_sons(cfg, *, ate: int) -> int:
    """Cache de sons reais: baixa o teto até sair `ate` bytes (os mais velhos por uso; o recente fica protegido)."""
    try:
        from motor import sons_reais
        from motor.sons_reais import indice
        pasta = indice.pasta_cache(cfg)
    except Exception:  # noqa: BLE001 - sem módulo de som, nada a limpar
        return 0
    if not pasta.is_dir():
        return 0
    atual = sum(f.stat().st_size for f in pasta.glob("*.flac") if f.is_file())
    alvo_mb = max(0.0, (atual - ate) / 1e6)
    return int(sons_reais.limpar_cache(pasta, alvo_mb))


def limpar(cfg, con=None, *, precisa: int) -> dict:
    """Libera espaço até ter `precisa` bytes livres (ou acabar o que pode sair). -> {liberado, livre}."""
    liberado = 0
    for passo in (lambda falta: limpar_intermediarios(cfg, con, ate=falta), lambda falta: limpar_sons(cfg, ate=falta)):
        falta = precisa - livre(cfg.dados)
        if falta <= 0:
            break
        try:
            liberado += passo(falta)
        except Exception:  # noqa: BLE001 - limpeza nunca derruba a etapa; o que não saiu conta como falta
            log.exception("limpeza do disco falhou num passo")
    return {"liberado": liberado, "livre": livre(cfg.dados)}


def garantir(cfg, etapa: str, con=None, *, precisa: int | None = None) -> dict:
    """Confere o espaço antes de uma etapa pesada; limpa se faltar; levanta DiscoCheio se ainda faltar."""
    precisa = minimo_bytes(etapa) if precisa is None else int(precisa)
    try:
        antes = livre(cfg.dados)
    except OSError:
        return {"ok": True, "medido": False}             # sem como medir: não trava a etapa por isso
    if antes >= precisa:
        return {"ok": True, "livre": antes, "liberado": 0}
    r = limpar(cfg, con, precisa=precisa)
    log.warning("disco antes de %s: livre %.2f GB, mínimo %.2f GB, liberei %.2f GB", etapa, antes / GB, precisa / GB, r["liberado"] / GB)
    if r["livre"] >= precisa:
        return {"ok": True, "livre": r["livre"], "liberado": r["liberado"]}
    raise DiscoCheio(etapa, r["liberado"], precisa - r["livre"])
