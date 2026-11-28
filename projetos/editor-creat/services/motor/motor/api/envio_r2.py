"""Envio direto do navegador para o R2, em partes (28/11). O navegador sobe cada parte por PUT numa URL pré-assinada, sem passar pelo
Railway; o servidor só abre o envio, reassina URLs, confere e fecha. Contrato igual ao de apps/web/lib/envioR2.ts.

POST   /projetos/{pid}/envio/iniciar        {nome, tamanho, tipo?} -> 201 {arquivo_id (da sessão), chave, upload_id, parte_bytes, paralelas, partes[{n,url}]}
                                              sem R2 neste servidor: 200 {"ligado": false} (o site cai no envio antigo sem erro no console)
GET    /projetos/{pid}/envio/{sessao}       -> {estado, parte_bytes, enviadas[{n, etag, tamanho}]}
POST   /projetos/{pid}/envio/{sessao}/partes {de, ate} -> {partes[{n,url}]}
POST   /projetos/{pid}/envio/{sessao}/concluir {partes[{n,etag}]} -> 202 {arquivo_id}: fecha o multipart, registra o arquivo e enfileira a
                                              leitura (que baixa do R2 para o disco do editor em várias conexões)
DELETE /projetos/{pid}/envio/{sessao}       -> aborta."""
from __future__ import annotations

import json
import pathlib
import re
import secrets
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from motor import banco, config, importar
from motor.provedores import envio_r2 as R2

rotas = APIRouter(tags=["envio"])
RE_PID = re.compile(r"^p_[a-z0-9]{4,40}$")
RE_SESSAO = re.compile(r"^e_[0-9a-f]{16}$")


def _s3() -> R2.EnvioR2:
    return R2.EnvioR2()


def _pasta(cfg) -> pathlib.Path:
    p = pathlib.Path(cfg.dados) / "envios"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _sessao(cfg, pid: str, sessao: str) -> dict:
    if not RE_PID.fullmatch(pid) or not RE_SESSAO.fullmatch(sessao):
        raise HTTPException(404, "envio não encontrado")
    arq = _pasta(cfg) / f"{sessao}.json"
    if not arq.exists():
        raise HTTPException(404, "envio não encontrado")
    s = json.loads(arq.read_text(encoding="utf-8"))
    if s.get("pid") != pid:
        raise HTTPException(404, "envio não encontrado")
    return s


def _n_partes(s: dict) -> int:
    return -(-int(s["tamanho"]) // int(s["parte"]))


def _urls(s3, s: dict, de: int, ate: int) -> list[dict]:
    return [{"n": n, "url": s3.url_parte(s["chave"], s["upload_id"], n)} for n in range(de, ate + 1)]


class Iniciar(BaseModel):
    nome: str = Field(..., min_length=1, max_length=300)
    tamanho: int = Field(..., ge=1)
    tipo: Optional[str] = Field(None, max_length=100)


class Intervalo(BaseModel):
    de: int = Field(..., ge=1)
    ate: int = Field(..., ge=1)


class ParteFeita(BaseModel):
    n: int = Field(..., ge=1, le=R2.MAX_PARTES)
    etag: str = Field(..., min_length=1, max_length=200)


class Concluir(BaseModel):
    partes: list[ParteFeita] = Field(..., min_length=1, max_length=R2.MAX_PARTES)


@rotas.post("/projetos/{pid}/envio/iniciar")
def iniciar(pid: str, corpo: Iniciar):
    if not RE_PID.fullmatch(pid):
        raise HTTPException(404, "projeto não encontrado")
    cfg = config.carregar()
    if not R2.ligado():
        return {"ligado": False, "motivo": "o envio direto não está ligado neste servidor"}
    con = banco.conectar(cfg.banco)
    try:
        if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
            raise HTTPException(404, "projeto não encontrado")
    finally:
        con.close()
    ext = pathlib.Path(corpo.nome).suffix.lower()[:8]
    if ext not in importar.EXT_MIDIA:
        raise HTTPException(422, "só vídeo e áudio entram aqui")
    if corpo.tamanho > R2.MAX_BYTES:
        raise HTTPException(422, f"o arquivo passa do limite de {R2.MAX_BYTES // 2**30} GB")
    sessao = "e_" + secrets.token_hex(8)
    chave = f"envio/{pid}/{sessao}{ext}"
    s3 = _s3()
    parte = R2.tamanho_da_parte(corpo.tamanho)
    s = {"pid": pid, "chave": chave, "nome": corpo.nome, "tamanho": corpo.tamanho, "parte": parte, "ext": ext,
         "tipo": corpo.tipo or "application/octet-stream", "criado": banco.agora_iso()}
    s["upload_id"] = s3.iniciar(chave, s["tipo"])
    (_pasta(cfg) / f"{sessao}.json").write_text(json.dumps(s), encoding="utf-8")
    return _resp_iniciar(s3, s, sessao)


def _resp_iniciar(s3, s: dict, sessao: str):
    from fastapi.responses import JSONResponse
    n = _n_partes(s)
    return JSONResponse(status_code=201, content={"arquivo_id": sessao, "chave": s["chave"], "upload_id": s["upload_id"], "parte_bytes": s["parte"],
                                                  "paralelas": R2.PARALELAS, "partes": _urls(s3, s, 1, n)})


@rotas.get("/projetos/{pid}/envio/{sessao}")
def estado(pid: str, sessao: str):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    try:
        enviadas = _s3().partes_enviadas(s["chave"], s["upload_id"])
    except Exception as e:  # noqa: BLE001 - R2 não conhece mais o envio (expirou, foi concluído): o site começa de novo
        raise HTTPException(404, "envio não encontrado no armazenamento") from e
    return {"estado": "enviando", "parte_bytes": s["parte"], "enviadas": enviadas}


@rotas.post("/projetos/{pid}/envio/{sessao}/partes")
def reassinar(pid: str, sessao: str, corpo: Intervalo):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    n = _n_partes(s)
    if corpo.ate < corpo.de or corpo.ate > n:
        raise HTTPException(422, f"as partes vão de 1 a {n}")
    return {"partes": _urls(_s3(), s, corpo.de, corpo.ate)}


@rotas.post("/projetos/{pid}/envio/{sessao}/concluir", status_code=202)
def concluir(pid: str, sessao: str, corpo: Concluir):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    n = _n_partes(s)
    nums = sorted(p.n for p in corpo.partes)
    if nums != list(range(1, n + 1)):
        raise HTTPException(422, f"faltam partes: esperava de 1 a {n}")
    s3 = _s3()
    try:
        s3.concluir(s["chave"], s["upload_id"], [{"n": p.n, "etag": p.etag} for p in corpo.partes])
        tam = s3.tamanho(s["chave"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(409, f"o armazenamento não aceitou fechar o envio ({type(e).__name__})") from e
    if tam != int(s["tamanho"]):
        raise HTTPException(409, f"o arquivo ficou com {tam} bytes e deveria ter {s['tamanho']}")
    con = banco.conectar(cfg.banco)
    try:
        aid, _ = importar.registrar_arquivo(con, pid, s["nome"], None, tam, entrada={"r2": {"chave": s["chave"]}}, ext=s["ext"])
    finally:
        con.close()
    (_pasta(cfg) / f"{sessao}.json").unlink(missing_ok=True)
    return {"arquivo_id": aid}


@rotas.delete("/projetos/{pid}/envio/{sessao}")
def abortar(pid: str, sessao: str):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    try:
        _s3().abortar(s["chave"], s["upload_id"])
    except Exception:  # noqa: BLE001 - já foi abortado ou concluído
        pass
    (_pasta(cfg) / f"{sessao}.json").unlink(missing_ok=True)
    return {"abortado": True}
