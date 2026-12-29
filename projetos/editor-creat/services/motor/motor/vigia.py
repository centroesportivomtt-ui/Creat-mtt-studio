"""29/12: alarme antes do prejuízo. O worker ocioso confere e avisa o dono no celular (o mesmo aviso de "vídeo pronto"):
  - memória alta com a fila parada (foi o que fez a fatura de US$ 110: ~18 GB presos por 3 dias sem trabalho);
  - disco no fim (com pouco espaço o próximo filme pode falhar).
Só avisa e registra `[vigia]` no log: não apaga, não reinicia, não desliga nada. Um aviso entregue por assunto a cada 24 h, mesmo com
reinício no meio (vigia.json nos dados); sem ninguém para receber, tenta de novo a cada hora. EDITOR_VIGIA=0 desliga."""
from __future__ import annotations

import fcntl
import json
import os
import pathlib
import time

OLHAR_S = 300.0
REPETIR_S = 24 * 3600.0
INSISTIR_S = 3600.0             # ninguém recebeu (nenhum celular inscrito, ou o envio falhou): tenta de novo em 1 h
INVENTARIO_S = 6 * 3600.0        # com o disco baixo, a lista de quem ocupa o quê
PARADO_S = 1800.0                # meia hora sem job: memória que ainda está presa não é trabalho
MEM_GB = 4.0                     # parado ele usa menos de 1 GB; 4 GB o mês inteiro dariam ~US$ 40
DISCO_GB = 8.0
_E = {"olhou": -1e9}


def memoria_gb() -> float | None:
    """Tudo o que o contêiner ocupa (programa e cache de arquivo): é o que o Railway cobra."""
    for p in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            return int(pathlib.Path(p).read_text()) / 1e9
        except (OSError, ValueError):
            continue
    return None


def problemas(con, cfg) -> list[tuple[str, str, str]]:
    from motor import disco, soltar_cache
    out = []
    e = disco.estado(cfg)
    if e["livre_gb"] < DISCO_GB:
        out.append(("disco", "Disco do editor quase cheio",
                    f"Restam {_n(e['livre_gb'])} de {_n(e['total_gb'])} GB. O próximo vídeo pode falhar."))
    desde, m = soltar_cache.parada_desde(con), memoria_gb()
    if desde is not None and time.time() - desde > PARADO_S and m is not None and m > MEM_GB:
        out.append(("memoria", "Editor gastando parado", f"{_n(round(m, 1))} GB de memória presos sem nenhum vídeo na fila. Isso encarece o Railway."))
    return out


def _n(v) -> str:
    return str(v).replace(".", ",")


def _adiar(cfg, assunto: str) -> None:
    with open(pathlib.Path(cfg.dados) / "vigia.json", "r+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        ja = json.loads(f.read() or "{}")
        ja[assunto] = time.time() - REPETIR_S + INSISTIR_S
        f.seek(0)
        f.truncate()
        f.write(json.dumps(ja))


def talvez(con, cfg) -> list[str]:
    """Chamado pelo worker ocioso. Devolve os assuntos avisados agora."""
    if (os.environ.get("EDITOR_VIGIA") or "1").strip() == "0" or time.monotonic() - _E["olhou"] < OLHAR_S:
        return []
    _E["olhou"] = time.monotonic()
    achados = problemas(con, cfg)
    if not achados:
        return []
    from motor import avisos_push as ap
    feitos = []
    with open(pathlib.Path(cfg.dados) / "vigia.json", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return []                                    # outro worker está nisso
        f.seek(0)
        try:
            ja = json.loads(f.read() or "{}")
        except ValueError:
            ja = {}
        novos = [a for a in achados if time.time() - float(ja.get(a[0]) or 0) >= REPETIR_S]
        listar = any(a[0] == "disco" for a in achados) and time.time() - float(ja.get("inventario") or 0) >= INVENTARIO_S
        if not novos and not listar:
            return []
        ja |= {a[0]: time.time() for a in novos} | ({"inventario": time.time()} if listar else {})
        f.seek(0)
        f.truncate()
        f.write(json.dumps(ja))
    if listar:
        from motor import inventario
        inventario.registrar(cfg, con)                   # quem ocupa o quê, para decidir o que sai
    for assunto, titulo, corpo in novos:
        r = {"enviados": 0, "falhas": 0}
        if not ap.desligado_por_variavel():
            r = ap.enviar_todos(cfg, {"titulo": titulo, "corpo": corpo, "url": "/", "tag": f"vigia-{assunto}"},
                                ap._topico(f"vigia-{assunto}"), dono=ap.DONO_DA_CASA)
        print(f"[vigia] {titulo}: {corpo} (avisos enviados: {r['enviados']}, falhas: {r['falhas']})", flush=True)
        feitos.append(assunto)
        if not r["enviados"]:
            _adiar(cfg, assunto)
    return feitos
