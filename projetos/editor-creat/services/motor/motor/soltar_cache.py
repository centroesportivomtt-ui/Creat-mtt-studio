"""29/12: com a fila vazia, devolve a memória que ficou presa em cache de arquivo.

O Railway cobra a memória do contêiner por segundo, e o cache de arquivo do sistema entra na conta. Cada job já sai com o processo
dele (isolado.py), mas os vídeos lidos e escritos ficavam no cache: em 26/12 o último job acabou por volta de 1h e o contêiner
passou o dia entre 12 e 2 GB sem trabalhar.

`posix_fadvise(DONTNEED)` só pede ao sistema para esquecer a cópia em memória do que JÁ está no disco: nunca muda nem apaga arquivo, e
página ainda não gravada fica. O próximo filme lê do disco de novo na primeira vez, por isso só vale depois de PARADO_S sem job (reedição
em seguida continua rápida). Uma volta por vez no contêiner (trava de arquivo), com prazo. EDITOR_SOLTAR_CACHE=0 desliga."""
from __future__ import annotations

import fcntl
import os
import pathlib
import stat
import tempfile
import time

PARADO_S = 180.0                 # quanto tempo sem job para a fila contar como parada
OLHAR_S = 60.0                   # de quanto em quanto tempo o worker ocioso confere
PISO_MB = 300.0                  # abaixo disto o cache não paga a volta
PRAZO_S = 45.0
_E = {"olhou": -1e9, "resto_mb": 0.0, "ultimo_job": None}


def ligado() -> bool:
    return (os.environ.get("EDITOR_SOLTAR_CACHE") or "1").strip() != "0" and hasattr(os, "posix_fadvise")


def pastas(cfg) -> list[pathlib.Path]:
    """Onde o editor lê e escreve vídeo: os dados, o cache de planos e o temporário. Sem repetir pasta dentro de pasta."""
    cand = [pathlib.Path(cfg.dados), pathlib.Path(tempfile.gettempdir())]
    for var in ("EDITOR_CACHE_PLANOS_DIR", "EDITOR_BUFFER_DIR"):
        if (os.environ.get(var) or "").strip():
            cand.append(pathlib.Path(os.environ[var].strip()))
    reais = sorted({p.resolve() for p in cand if p.is_dir()}, key=lambda p: len(p.parts))
    out: list[pathlib.Path] = []
    for p in reais:
        if not any(p.is_relative_to(q) for q in out):
            out.append(p)
    return out


def soltar(raizes, prazo_s: float = PRAZO_S) -> dict:
    """Passa por todos os arquivos comuns das pastas. Link nunca é seguido; o que não abre é pulado."""
    fim, n, parcial = time.monotonic() + prazo_s, 0, False
    for raiz in raizes:
        for d, _sub, arqs in os.walk(raiz):
            if time.monotonic() > fim:
                parcial = True
                break
            for a in arqs:
                try:
                    fd = os.open(os.path.join(d, a), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
                except OSError:
                    continue
                try:
                    if stat.S_ISREG(os.fstat(fd).st_mode):
                        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                        n += 1
                except OSError:
                    pass
                finally:
                    os.close(fd)
    return {"arquivos": n, "parcial": parcial}


def cache_mb() -> float | None:
    """MB de cache de arquivo na conta do contêiner. None sem cgroup legível."""
    from motor.etapas.montagem.comum import ler_cgroup
    v = (ler_cgroup() or {}).get("mem_cache")
    return None if v is None else v / 1e6


def parada_desde(con) -> float | None:
    """Hora do último movimento da fila; None com job rodando ou pronto para rodar."""
    if con.execute("SELECT 1 FROM jobs WHERE estado IN ('rodando','pendente') LIMIT 1").fetchone():
        return None
    r = con.execute("SELECT MAX(atualizado) m FROM jobs").fetchone()
    return float(r["m"] or 0.0)


def talvez(con, cfg) -> dict | None:
    """Chamado pelo worker ocioso. Só trabalha com a fila parada e cache que valha a volta; devolve o que fez, ou None."""
    agora = time.monotonic()
    if not ligado() or agora - _E["olhou"] < OLHAR_S:
        return None
    _E["olhou"] = agora
    desde = parada_desde(con)
    if desde is None or time.time() - desde < PARADO_S:
        return None
    antes = cache_mb()
    if antes is None:                                   # sem medida: uma volta por leva de jobs
        if desde == _E["ultimo_job"]:
            return None
    elif antes < _E["resto_mb"] + PISO_MB:              # o que a última volta não conseguiu soltar não conta de novo
        return None
    trava = pathlib.Path(tempfile.gettempdir()) / "editor-soltar-cache.lock"
    with open(trava, "a") as t:
        try:
            fcntl.flock(t, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None                                 # outro worker está nisso
        r = soltar(pastas(cfg))
        depois = cache_mb()
    _E.update(resto_mb=depois or 0.0, ultimo_job=desde)
    r |= {"antes_mb": None if antes is None else round(antes), "depois_mb": None if depois is None else round(depois)}
    print(f"[memoria] fila vazia: cache de arquivo {r['antes_mb']} -> {r['depois_mb']} MB ({r['arquivos']} arquivos"
          f"{', parou no prazo' if r['parcial'] else ''})", flush=True)
    try:                                                # o que ocupa o disco, no log do servidor (só pasta da casa e GB)
        from motor import disco
        e, pp = disco.estado(cfg), disco.por_pasta(cfg)
        print(f"[disco] livre {e['livre_gb']} de {e['total_gb']} GB: " + ", ".join(f"{k} {v}" for k, v in pp["pastas_gb"].items())
              + (" (parcial)" if pp["parcial"] else ""), flush=True)
    except OSError:
        pass
    return r
