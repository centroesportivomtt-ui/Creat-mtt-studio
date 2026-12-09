"""Rotas do aviso no celular (Web Push, VAPID). A lógica mora em motor/avisos_push.py.

GET    /v1/avisos/chave        -> {"ligado": bool, "chave_publica": "<base64url 65 bytes>" | null}
POST   /v1/avisos/assinatura   {"endpoint", "chaves": {"p256dh", "auth"}, "aparelho"?, "usuario"?} -> 201 {"id"} (repetir atualiza)
DELETE /v1/avisos/assinatura   {"endpoint"} -> 204 (idempotente)
GET    /v1/avisos/assinaturas  -> {"assinaturas": [{id, aparelho, usuario, criada_em, ultimo_ok, falhas}]} (sem endpoint nem chaves)
POST   /v1/avisos/teste        -> {"enviados": n, "falhas": n}

09/12 (revisão): o usuário da assinatura vem do cabeçalho x-editor-usuario que o site põe a partir da sessão (o "usuario" do
corpo só vale sem o cabeçalho, e só se for um dos logins). O teste vai só aos aparelhos de quem apertou.

Todas atrás do MOTOR_TOKEN (dependência global em motor/api/app.py): só o site, com o dono logado, chega aqui.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from motor import avisos_push as A
from motor import config

rotas = APIRouter(tags=["avisos"])


class Chaves(BaseModel):
    model_config = ConfigDict(extra="ignore")
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class NovaAssinatura(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=1, max_length=A.MAX_ENDPOINT)
    chaves: Chaves
    aparelho: str | None = Field(default=None, max_length=200)
    usuario: str | None = Field(default=None, max_length=200)


class Cancelar(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=1, max_length=A.MAX_ENDPOINT)


def _cfg():
    return config.carregar()


def _usuario(cabecalho: str | None, corpo: str | None = None) -> str | None:
    """Login de quem chama: o cabeçalho do site (sessão) vence; sem ele, o do corpo, se for um dos logins. None = sem usuário."""
    from motor.api.projetos import USUARIOS
    for v in (cabecalho, corpo):
        v = (v or "").strip().lower()
        if v in USUARIOS:
            return v
    return None


def _exigir_ligado(cfg) -> None:
    if A.chave_publica(cfg) is None:
        raise HTTPException(503, "avisos desligados neste motor")


@rotas.get("/avisos/chave")
def chave():
    pub = A.chave_publica(_cfg())
    return {"ligado": pub is not None, "chave_publica": pub}


@rotas.post("/avisos/assinatura", status_code=201)
def assinar(corpo: NovaAssinatura, x_editor_usuario: Optional[str] = Header(default=None)):
    cfg = _cfg()
    _exigir_ligado(cfg)
    try:
        aid = A.salvar(cfg, corpo.endpoint, corpo.chaves.p256dh, corpo.chaves.auth, corpo.aparelho,
                       _usuario(x_editor_usuario, corpo.usuario))
    except A.ErroAssinatura as e:
        raise HTTPException(422, str(e)) from e
    return {"id": aid}


@rotas.delete("/avisos/assinatura", status_code=204)
def cancelar(corpo: Cancelar):
    A.apagar(_cfg(), corpo.endpoint)
    return Response(status_code=204)


@rotas.get("/avisos/assinaturas")
def assinaturas():
    return {"assinaturas": A.listar(_cfg())}


@rotas.post("/avisos/teste")
def teste(x_editor_usuario: Optional[str] = Header(default=None)):
    cfg = _cfg()
    _exigir_ligado(cfg)
    return A.enviar_teste(cfg, _usuario(x_editor_usuario))
