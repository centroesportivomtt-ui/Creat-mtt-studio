"""As chaves dos bancos (Pixabay e Pexels): variável do servidor ou <dados>/segredos/bancos.json (0600). 22/12.

Daqui a chave só sai para o pedido ao próprio banco. Nunca em log, erro, EDL ou resposta de rota."""
from __future__ import annotations

import json
import os
import pathlib
import re
import secrets
import threading

VARIAVEIS = {"pixabay": "PIXABAY_API_KEY", "pexels": "PEXELS_API_KEY"}
RE_CHAVE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_TRAVA = threading.Lock()


def _arq(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "segredos" / "bancos.json"


def _do_arquivo(cfg) -> dict:
    try:
        d = json.loads(_arq(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if k in VARIAVEIS and isinstance(v, str) and RE_CHAVE.match(v)} if isinstance(d, dict) else {}


def chave(cfg, banco: str) -> str:
    """A variável do servidor vence o arquivo. Texto vazio = sem chave."""
    v = os.environ.get(VARIAVEIS[banco], "").strip()
    return v or _do_arquivo(cfg).get(banco, "")


def estado(cfg) -> dict:
    """{banco: {"ligado": bool, "origem": "variavel" | "arquivo" | None}}: nunca o valor."""
    arq = _do_arquivo(cfg)
    out = {}
    for b, var in VARIAVEIS.items():
        org = "variavel" if os.environ.get(var, "").strip() else "arquivo" if b in arq else None
        out[b] = {"ligado": org is not None, "origem": org}
    return out


def gravar(cfg, novas: dict) -> None:
    """Grava (ou, com None, apaga) as chaves no arquivo 0600, por troca atômica. As que não vieram ficam como estão."""
    for b, v in novas.items():
        if b not in VARIAVEIS or (v is not None and not RE_CHAVE.match(str(v))):
            raise ValueError(f"chave de {b} fora do formato")
    arq = _arq(cfg)
    with _TRAVA:
        arq.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(arq.parent, 0o700)
        except OSError:
            pass
        d = {k: v for k, v in {**_do_arquivo(cfg), **novas}.items() if v}
        tmp = arq.with_name(f".{arq.name}.{secrets.token_hex(6)}.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, arq)
        finally:
            tmp.unlink(missing_ok=True)
