"""Download em várias conexões com HTTP Range, direto para o arquivo final (28/11). Serve ao R2 (URL pré-assinada) e a qualquer link que
aceite Range. Escrita posicional (sem juntar partes no fim), mapa de partes prontas ao lado do arquivo (retomada), tamanho conferido,
volta para download simples quando o servidor não aceita Range."""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import pathlib
import time
import urllib.request

MIB = 1 << 20
PARTE = 32 * MIB


class FalhaDownload(Exception):
    pass


def _tamanho(url: str) -> tuple[int | None, bool]:
    """(tamanho total, aceita Range) com um GET de 1 byte (URL pré-assinada de GET não serve para HEAD)."""
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        cr = r.headers.get("Content-Range")
        if r.status == 206 and cr and "/" in cr and cr.rsplit("/", 1)[1].isdigit():
            return int(cr.rsplit("/", 1)[1]), True
        cl = r.headers.get("Content-Length")
        return (int(cl) if cl and cl.isdigit() else None), False


def _parte(url: str, ini: int, fim: int, destino: pathlib.Path, tentativas: int = 5) -> int:
    for t in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={ini}-{fim}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status != 206:
                    raise FalhaDownload(f"o servidor devolveu {r.status} no lugar de 206")
                pos = ini
                with open(destino, "r+b") as f:
                    while True:
                        bloco = r.read(1 * MIB)
                        if not bloco:
                            break
                        f.seek(pos)
                        f.write(bloco)
                        pos += len(bloco)
            if pos != fim + 1:
                raise FalhaDownload(f"parte {ini}-{fim} veio com {pos - ini} bytes")
            return fim - ini + 1
        except Exception as e:  # noqa: BLE001 - rede: tenta de novo com recuo
            if t == tentativas - 1:
                raise FalhaDownload(f"parte {ini}-{fim}: {type(e).__name__}: {e}") from e
            time.sleep(min(10.0, 0.5 * 2 ** t))
    return 0


def baixar(url: str, destino: str | os.PathLike, *, conexoes: int = 8, parte: int = PARTE, progresso=None) -> int:
    """Baixa `url` para `destino`. Devolve o tamanho. `progresso(feito, total)` é chamado a cada parte pronta."""
    destino = pathlib.Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    total, range_ok = _tamanho(url)
    if not range_ok or not total:
        tmp = destino.with_name(destino.name + ".simples")
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
            feito = 0
            while True:
                b = r.read(4 * MIB)
                if not b:
                    break
                f.write(b)
                feito += len(b)
                if progresso:
                    progresso(feito, total or feito)
        os.replace(tmp, destino)
        return feito
    mapa = destino.with_name(destino.name + ".partes")
    prontas: set[int] = set()
    if destino.exists() and mapa.exists() and destino.stat().st_size == total:
        try:
            ant = json.loads(mapa.read_text())
            if ant.get("total") == total and ant.get("parte") == parte:
                prontas = set(ant.get("prontas") or [])
        except ValueError:
            prontas = set()
    if not (destino.exists() and destino.stat().st_size == total):
        with open(destino, "wb") as f:
            f.truncate(total)
        prontas = set()
    faixas = [(i, i * parte, min(total, (i + 1) * parte) - 1) for i in range(-(-total // parte))]
    feito = sum(min(total, (i + 1) * parte) - i * parte for i in prontas)
    pendentes = [x for x in faixas if x[0] not in prontas]
    if progresso and feito:
        progresso(feito, total)
    with cf.ThreadPoolExecutor(max_workers=max(1, conexoes)) as ex:
        futuros = {ex.submit(_parte, url, ini, fim, destino): i for i, ini, fim in pendentes}
        for fu in cf.as_completed(futuros):
            feito += fu.result()
            prontas.add(futuros[fu])
            mapa.write_text(json.dumps({"total": total, "parte": parte, "prontas": sorted(prontas)}))
            if progresso:
                progresso(feito, total)
    if destino.stat().st_size != total:
        raise FalhaDownload("o arquivo final não tem o tamanho esperado")
    mapa.unlink(missing_ok=True)
    return total
