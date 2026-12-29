"""29/12: o que ocupa o disco, projeto por projeto, no log do servidor. Só leitura: decide-se com número, não no palpite.
No log vai o código do projeto (nunca nome de projeto, cliente ou arquivo), estados, datas e GB. Arquivo com ligação física
(a mesma gravação em dois projetos) conta uma vez, no primeiro lugar em que aparece, e o GB dividido sai à parte."""
from __future__ import annotations

import json
import os
import pathlib
import re
import time

GB = 1 << 30
RE_P = re.compile(r"p_[a-z0-9]{4,40}")


def _gb(n) -> float:
    return round(n / GB, 2)


def medir(cfg, *, prazo_s: float = 90.0) -> dict:
    """{projetos: {pid: {parte: bytes}}, casa: {pasta: bytes}, dividido: {pid: bytes}, parcial}"""
    raiz, fim = pathlib.Path(cfg.dados), time.monotonic() + prazo_s
    out = {"projetos": {}, "casa": {}, "dividido": {}, "parcial": False}
    vistos: set = set()
    for d, sub, arqs in os.walk(raiz):
        if time.monotonic() > fim:
            out["parcial"] = True
            break
        sub.sort()
        partes = pathlib.Path(d).relative_to(raiz).parts
        i = next((n for n, x in enumerate(partes) if RE_P.search(x)), None)
        pid = RE_P.search(partes[i]).group(0) if i is not None else None
        if pid:
            nome = "/".join(partes[:i]).replace("armazenamento/", "")
            if i + 1 < len(partes) and re.fullmatch(r"v[0-9]{1,3}", partes[i + 1]):
                nome += "/" + partes[i + 1]
            alvo = out["projetos"].setdefault(pid, {})
        else:
            nome = "/".join(partes[:2]) or "."
            alvo = out["casa"]
        for a in arqs:
            try:
                st = os.lstat(os.path.join(d, a))
            except OSError:
                continue
            n = st.st_blocks * 512
            if st.st_nlink > 1:
                if (st.st_dev, st.st_ino) in vistos:
                    if pid:
                        out["dividido"][pid] = out["dividido"].get(pid, 0) + n
                    continue
                vistos.add((st.st_dev, st.st_ino))
            alvo[nome] = alvo.get(nome, 0) + n
    return out


def linhas(cfg, con) -> list[str]:
    m = medir(cfg)
    base = {r["id"]: r for r in con.execute("SELECT id, estado, criado, atualizado, dados FROM projetos")}
    out = ["[inventario] da casa (GB): " + ", ".join(f"{k} {_gb(v)}" for k, v in sorted(m["casa"].items(), key=lambda x: -x[1]) if v > 0.02 * GB)
           + (" (parcial)" if m["parcial"] else "")]
    for pid, partes in sorted(m["projetos"].items(), key=lambda x: -sum(x[1].values())):
        total = sum(partes.values())
        r = base.get(pid)
        if total < 0.02 * GB and r is not None:
            continue
        if r is None:
            sit = "SEM PROJETO NO BANCO"
        else:
            try:
                ent = json.loads(r["dados"] or "{}").get("entregas") or {}
            except (ValueError, AttributeError):
                ent = {}
            vs = con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (pid,)).fetchall()
            sit = (f"{r['estado']}, criado {str(r['criado'])[:10]}, mexido {str(r['atualizado'])[:10]}, versões "
                   + (" ".join(f"{v['id']}:{v['estado']}" for v in vs) or "nenhuma")
                   + (", na página " + " ".join(f"{k}:{(e or {}).get('estado')}" for k, e in ent.items()) if ent else ""))
        det = ", ".join(f"{k} {_gb(v)}" for k, v in sorted(partes.items(), key=lambda x: -x[1])[:14] if v >= 0.01 * GB)
        out.append(f"[inventario] {pid} {_gb(total)} GB ({sit}): {det}"
                   + (f"; dividido com outro {_gb(m['dividido'][pid])}" if m["dividido"].get(pid) else ""))
    return out


def registrar(cfg, con) -> None:
    for li in linhas(cfg, con):
        print(li, flush=True)
