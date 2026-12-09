"""Envio direto do navegador para o R2, em partes (28/11). O navegador sobe cada parte por PUT numa URL pré-assinada, sem passar pelo
Railway; o servidor só abre o envio, reassina URLs, confere e fecha. Contrato igual ao de apps/web/lib/envioR2.ts.

POST   /projetos/{pid}/envio/iniciar        {nome, tamanho, tipo?, parte_mb?, paralelas?} -> 201 {arquivo_id (da sessão), chave, upload_id, parte_bytes, paralelas, partes[{n,url}]}
                                              sem R2 neste servidor: 200 {"ligado": false} (o site cai no envio antigo sem erro no console)
                                              projeto fora de "recebendo"/"lendo": 409, a mesma regra do tus (route.ts) e de /arquivos
GET    /projetos/{pid}/envio/{sessao}       -> {estado: "enviando"|"concluido", parte_bytes, enviadas[{n, etag, tamanho}], arquivo_id?}
POST   /projetos/{pid}/envio/{sessao}/partes {de, ate} -> {partes[{n,url}]}
POST   /projetos/{pid}/envio/{sessao}/concluir {partes[{n,etag}]} -> 202 {arquivo_id}: fecha o multipart, registra o arquivo e enfileira a
                                              leitura (que baixa do R2 para o disco do editor em várias conexões). Idempotente: a sessão fica marcada
                                              como concluída, e o celular que perdeu a resposta (tela bloqueou) pergunta de novo sem reenviar o vídeo.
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
from motor.api.projetos import ESTADOS_ABERTOS
from motor.provedores import envio_r2 as R2

rotas = APIRouter(tags=["envio"])
RE_PID = re.compile(r"^p_[a-z0-9]{4,40}$")
RE_SESSAO = re.compile(r"^e_[0-9a-f]{16}$")
MSG_FECHADO = "este projeto já está em direção/montagem; crie uma nova versão para mandar material novo"   # mesma frase do tus


def _conferir_aberto(cfg, pid: str) -> None:
    """404 se o projeto não existe; 409 se ele já não recebe material (mesma regra do tus e de POST /arquivos)."""
    con = banco.conectar(cfg.banco)
    try:
        p = con.execute("SELECT estado FROM projetos WHERE id=?", (pid,)).fetchone()
    finally:
        con.close()
    if p is None:
        raise HTTPException(404, "projeto não encontrado")
    if p["estado"] not in ESTADOS_ABERTOS:
        raise HTTPException(409, MSG_FECHADO)


def _s3() -> R2.EnvioR2:
    return R2.EnvioR2()


def _pasta(cfg) -> pathlib.Path:
    p = pathlib.Path(cfg.dados) / "envios"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _gravar(cfg, sessao: str, s: dict) -> None:
    (_pasta(cfg) / f"{sessao}.json").write_text(json.dumps(s), encoding="utf-8")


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
    parte_mb: Optional[int] = Field(None, ge=1, le=1024)     # celular pede parte menor; o servidor ajusta para 8 a 100 MiB
    paralelas: Optional[int] = Field(None, ge=1, le=16)      # celular pede 2; nunca passa de R2.PARALELAS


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
    _conferir_aberto(cfg, pid)
    ext = pathlib.Path(corpo.nome).suffix.lower()[:8]
    # Só vídeo e áudio: o ingest roda ffprobe e exige duração, então imagem, PDF e SVG reprovariam lá. O site recebe 422 e manda
    # esses arquivos pelo tus, como sempre fez.
    if ext not in importar.EXT_MIDIA:
        raise HTTPException(422, "só vídeo e áudio entram aqui")
    if corpo.tamanho > R2.MAX_BYTES:
        raise HTTPException(422, f"o arquivo passa do limite de {R2.MAX_BYTES // 2**30} GB")
    sessao = "e_" + secrets.token_hex(8)
    chave = f"envio/{pid}/{sessao}{ext}"
    s3 = _s3()
    parte = R2.tamanho_da_parte(corpo.tamanho, corpo.parte_mb)
    paralelas = min(R2.PARALELAS, corpo.paralelas or R2.PARALELAS)
    s = {"pid": pid, "chave": chave, "nome": corpo.nome, "tamanho": corpo.tamanho, "parte": parte, "ext": ext,
         "tipo": corpo.tipo or "application/octet-stream", "paralelas": paralelas, "criado": banco.agora_iso()}
    s["upload_id"] = s3.iniciar(chave, s["tipo"])
    s3.garantir_cors()                         # 09/12: sem CORS o PUT do navegador é bloqueado; uma vez por processo, nunca quebra
    _gravar(cfg, sessao, s)
    return _resp_iniciar(s3, s, sessao)


def _resp_iniciar(s3, s: dict, sessao: str):
    from fastapi.responses import JSONResponse
    n = _n_partes(s)
    return JSONResponse(status_code=201, content={"arquivo_id": sessao, "chave": s["chave"], "upload_id": s["upload_id"], "parte_bytes": s["parte"],
                                                  "paralelas": s.get("paralelas", R2.PARALELAS), "partes": _urls(s3, s, 1, n)})


@rotas.get("/projetos/{pid}/envio/{sessao}")
def estado(pid: str, sessao: str):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    if s.get("concluido"):
        return {"estado": "concluido", "arquivo_id": s["concluido"], "parte_bytes": s["parte"], "enviadas": []}
    try:
        enviadas = _s3().partes_enviadas(s["chave"], s["upload_id"])
    except Exception as e:  # noqa: BLE001 - R2 não conhece mais o envio (expirou, foi concluído): o site começa de novo
        raise HTTPException(404, "envio não encontrado no armazenamento") from e
    return {"estado": "enviando", "parte_bytes": s["parte"], "enviadas": enviadas}


@rotas.post("/projetos/{pid}/envio/{sessao}/partes")
def reassinar(pid: str, sessao: str, corpo: Intervalo):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    if s.get("concluido"):
        raise HTTPException(409, "este envio já foi concluído")
    n = _n_partes(s)
    if corpo.ate < corpo.de or corpo.ate > n:
        raise HTTPException(422, f"as partes vão de 1 a {n}")
    return {"partes": _urls(_s3(), s, corpo.de, corpo.ate)}


@rotas.post("/projetos/{pid}/envio/{sessao}/concluir", status_code=202)
def concluir(pid: str, sessao: str, corpo: Concluir):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    if s.get("concluido"):                     # a resposta se perdeu (tela bloqueada, rede): devolve o mesmo arquivo, sem duplicar
        return {"arquivo_id": s["concluido"]}
    n = _n_partes(s)
    nums = sorted(p.n for p in corpo.partes)
    if nums != list(range(1, n + 1)):
        raise HTTPException(422, f"faltam partes: esperava de 1 a {n}")
    s3 = _s3()
    try:
        _conferir_aberto(cfg, pid)             # a edição começou no meio do envio: o vídeo não entra (como no tus)
    except HTTPException as e:
        if e.status_code == 409:
            try:
                s3.abortar(s["chave"], s["upload_id"])
            except Exception:  # noqa: BLE001
                pass
            (_pasta(cfg) / f"{sessao}.json").unlink(missing_ok=True)
        raise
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
    s["concluido"] = aid
    _gravar(cfg, sessao, s)
    return {"arquivo_id": aid}


@rotas.delete("/projetos/{pid}/envio/{sessao}")
def abortar(pid: str, sessao: str):
    cfg = config.carregar()
    s = _sessao(cfg, pid, sessao)
    if s.get("concluido"):                     # já virou arquivo do projeto: só esquece a sessão
        (_pasta(cfg) / f"{sessao}.json").unlink(missing_ok=True)
        return {"abortado": False, "concluido": s["concluido"]}
    try:
        _s3().abortar(s["chave"], s["upload_id"])
    except Exception:  # noqa: BLE001 - já foi abortado ou concluído
        pass
    (_pasta(cfg) / f"{sessao}.json").unlink(missing_ok=True)
    return {"abortado": True}
