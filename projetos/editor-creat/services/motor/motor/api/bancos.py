"""As chaves dos bancos de imagem do apoio de fala (22/12, motor/apoio_externo).

GET /v1/bancos/chaves -> {"bancos": {"pixabay": {"ligado", "origem"}, "pexels": {...}}, "apoio_externo", "imagem_ia",
 "prateleira": quantas imagens da casa estão prontas (0 com ela ou o apoio desligado)}
PUT /v1/bancos/chaves {"pixabay": "<chave>" | null, "pexels": "<chave>" | null} -> o mesmo, mais "teste" por banco

A chave só entra: nenhuma resposta, erro ou log a devolve. O corpo é lido à mão porque o erro 422 automático do FastAPI devolve o
texto recebido. Cada chave nova faz 1 busca no banco antes de ser guardada: recusada (400, 401 ou 403), não entra e a antiga
fica; sem resposta do banco, entra e o teste diz que não deu para conferir. `null` apaga a chave guardada."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from motor import apoio_externo, config
from motor.apoio_externo import chaves, geracao, prateleira, provedores

rotas = APIRouter(tags=["bancos"])
CORPO_MAX = 4096


def _estado(cfg) -> dict:
    da_casa = len(prateleira.catalogo()["itens"]) if apoio_externo.ligado() and prateleira.ligada() else 0
    return {"bancos": chaves.estado(cfg), "apoio_externo": apoio_externo.ligado(), "imagem_ia": geracao.ligada(cfg), "prateleira": da_casa}


@rotas.get("/bancos/chaves")
def ver():
    return _estado(config.carregar())


@rotas.put("/bancos/chaves")
async def gravar(request: Request):
    bruto = await request.body()
    try:
        d = json.loads(bruto) if len(bruto) <= CORPO_MAX else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not d or set(d) - set(chaves.VARIAVEIS):
        raise HTTPException(422, 'mande {"pixabay": "<chave>"} e/ou {"pexels": "<chave>"} (null apaga)')
    novas = {k: v.strip() if isinstance(v, str) else v for k, v in d.items()}
    ruins = [k for k, v in novas.items() if v is not None and not (isinstance(v, str) and chaves.RE_CHAVE.match(v))]
    if ruins:
        raise HTTPException(422, f"a chave de {', '.join(ruins)} está fora do formato (de 16 a 128 letras, números, - ou _)")
    return await run_in_threadpool(_gravar, config.carregar(), novas)


def _gravar(cfg, novas: dict) -> dict:
    teste = {b: provedores.testar(cfg, b, v) for b, v in novas.items() if v}
    chaves.gravar(cfg, {b: v for b, v in novas.items() if v is None or teste[b]["funciona"] is not False})
    out = _estado(cfg)
    for b, t in teste.items():
        t["guardada"] = t["funciona"] is not False
        if t["guardada"] and out["bancos"][b]["origem"] == "variavel":
            t["motivo"] = (t["motivo"] + "; " if t["motivo"] else "") + "a variável do servidor vence esta chave enquanto existir"
    return {**out, "teste": teste}
