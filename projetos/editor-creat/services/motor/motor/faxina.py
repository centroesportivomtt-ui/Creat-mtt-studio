"""29/12: faxina única do disco, pedida pelo dono ("pode apagar"). Tira só o VÍDEO E O SOM das tentativas que não valeram.

Sai: arquivo de mídia com 1 MB ou mais em `saidas/<projeto>/<versão>/` de versão reprovada, com erro ou abandonada no meio.
Fica, sempre: as gravações (entrada/) e as leituras delas, toda versão entregue, aprovada, montada ou na página de entregas, a versão mais
nova do projeto, as 2 mais novas que o dono vê com filme, os 2 últimos filmes que chegaram a ele, o que foi criado há menos de 2 dias, projeto com job na fila, e a receita (edl.json,
qa.json, montagem.json...) de TODAS as versões: a que fizer falta pode ser montada de novo.

Só roda com EDITOR_FAXINA=simular (conta e não apaga) ou EDITOR_FAXINA=apagar, uma vez por modo (faxina.json nos dados guarda o que saiu)."""
from __future__ import annotations

import fcntl
import json
import os
import pathlib
import time
from datetime import datetime, timezone

RETIRADAS = ("reprovada_qa", "tentativa_reprovada", "reprovada", "erro", "montando")
MIDIA = {".mp4", ".mov", ".mkv", ".webm", ".wav", ".flac", ".m4a", ".mp3", ".aac", ".png"}
MIN_BYTES = 1_000_000
NOVO_S = 2 * 86400
VISIVEIS = 2


def _n(v: str) -> int:
    return int(v[1:]) if v[1:].isdigit() else 10 ** 6


def _idade_s(iso) -> float:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return time.time() - (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0                                       # data ilegível conta como nova: fica


def sair(con, arm, pid: str) -> list[str]:
    """As versões do projeto que podem perder a mídia. Consulta na hora."""
    if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando') LIMIT 1", (pid,)).fetchone():
        return []
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()
    try:
        d = json.loads(r["dados"] or "{}")
        fica = set(d.get("aprovadas") or {}) | set(d.get("entregas") or {})
        internas = {str(x) for x in d.get("internas") or []}
    except (TypeError, ValueError, AttributeError):
        return []                                        # sem ler o projeto não se decide nada
    vs = sorted(con.execute("SELECT id, estado, criado FROM versoes WHERE projeto=?", (pid,)).fetchall(), key=lambda v: _n(v["id"]), reverse=True)
    if not vs:
        return []
    fica.add(vs[0]["id"])
    com_filme = [v for v in vs if arm.existe(f"saidas/{pid}/{v['id']}/final.mp4")]
    fica |= {v["id"] for v in [v for v in com_filme if v["estado"] != "tentativa_reprovada"][:VISIVEIS]} | {v["id"] for v in com_filme[:1]}
    # o filme que chegou ao dono e ele mandou mudar vira "reprovada": as tentativas seguradas depois dele não ocupam a vaga
    fica |= {v["id"] for v in [v for v in com_filme if v["estado"] in ("entregue", "reprovada") and v["id"] not in internas][:VISIVEIS]}
    return [v["id"] for v in vs if v["estado"] in RETIRADAS and v["id"] not in fica and _idade_s(v["criado"]) > NOVO_S]


def rodar(con, cfg, *, apagar: bool) -> dict:
    from motor.apagar import RE_VERSAO, _apagar_chave, pid_valido
    from motor.provedores import armazenamento_de
    arm = armazenamento_de(cfg)
    rel = {"projetos": {}, "arquivos": [], "bytes": 0, "falhas": 0}
    if getattr(arm, "nome", "") != "local":
        return rel
    for p in con.execute("SELECT id FROM projetos").fetchall():
        pid = p["id"]
        if not pid_valido(pid):
            continue
        for v in sair(con, arm, pid):
            base = f"saidas/{pid}/{v}/"
            if not RE_VERSAO.fullmatch(v):
                continue
            for k in list(arm.listar(base)):
                try:
                    if not k.startswith(base) or pathlib.PurePath(k).suffix.lower() not in MIDIA or (tam := arm.tamanho(k)) < MIN_BYTES:
                        continue
                    if apagar:
                        _apagar_chave(arm, k)
                except Exception:  # noqa: BLE001 - um arquivo que não sai não para a faxina
                    rel["falhas"] += 1
                    continue
                rel["arquivos"].append([k, tam])
                rel["bytes"] += tam
                x = rel["projetos"].setdefault(pid, {"versoes": [], "bytes": 0})
                x["bytes"] += tam
                if v not in x["versoes"]:
                    x["versoes"].append(v)
    return rel


def talvez(con, cfg) -> dict | None:
    """Chamado pelo worker ocioso. Uma vez por modo."""
    modo = (os.environ.get("EDITOR_FAXINA") or "").strip()
    if modo not in ("simular", "apagar"):
        return None
    with open(pathlib.Path(cfg.dados) / "faxina.json", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None
        f.seek(0)
        ja = json.loads(f.read() or "{}")
        if modo in ja:
            return None
        from motor import disco
        antes = disco.estado(cfg)["livre_gb"]
        rel = rodar(con, cfg, apagar=modo == "apagar")
        ja[modo] = {"em": time.time(), "bytes": rel["bytes"], "arquivos": rel["arquivos"]}
        f.seek(0)
        f.truncate()
        f.write(json.dumps(ja))
    for pid, x in sorted(rel["projetos"].items(), key=lambda i: -i[1]["bytes"]):
        print(f"[faxina] {modo} {pid}: {x['bytes'] / (1 << 30):.2f} GB de {len(x['versoes'])} versões ({' '.join(x['versoes'])})", flush=True)
    print(f"[faxina] {modo}: {rel['bytes'] / (1 << 30):.2f} GB em {len(rel['arquivos'])} arquivos, {rel['falhas']} falhas; "
          f"livre {antes} -> {disco.estado(cfg)['livre_gb']} GB", flush=True)
    return rel
