"""Rotas das telas do lápis (23/12): o que o dono muda no filme pronto sem falar com o diretor, o roteiro e a fita de quadros.

GET  /v1/projetos/{pid}/versoes/{v}/mudar   -> tudo o que dá para mudar neste filme agora (a tela só desenha o que vem daqui)
POST /v1/projetos/{pid}/versoes/{v}/mudar   {id, base, tirar_frases?, tirar_trechos?, corrigir?, musica?, volume_db?, legenda?,
                                             velocidade?} -> 202: a conta é feita na hora no filme montado e a versão nova entra na fila
GET  /v1/projetos/{pid}/roteiro             -> as falas lidas, as escolhidas e as que ficaram de fora
GET  /v1/projetos/{pid}/versoes/{v}/fita    -> 24 quadros do filme lado a lado (JPEG)

O refazer não chama diretor: a mudança é conta (`etapas/mudancas.py`, ajuste direto) sobre o EDL da versão pronta. O que custa é a
conferência do filme novo, que olha as imagens com IA como em toda versão (`etapas/qa/olho_ia.py`): `custo` no GET diz quanto. A versão de onde
a mudança saiu (aprovada ou não) não é tocada: continua entregue até a nova passar no portão e na conferência; se não passar, o
projeto volta a ela (`pipeline.voltar_ao_entregue`). O mesmo `id` nunca faz duas versões, e quem mandou primeiro ganha: a guarda, a
conta e a gravação moram num BEGIN IMMEDIATE só. EDITOR_MUDAR=0 desliga.
"""
from __future__ import annotations

import copy
import json
import logging
import pathlib
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from motor import banco, config, pipeline
from motor import pedido as PED
from motor.etapas import armazem_b
from motor.etapas import mudancas as MUD

log = logging.getLogger("motor.mudancas")
rotas = APIRouter(tags=["mudancas"])
RE_V = re.compile(r"v[0-9]{1,4}")
RE_P = re.compile(r"[A-Za-z0-9_-]{1,64}")
IDS_GUARDADOS = 10
FITA_N, FITA_W, FITA_H = 24, 90, 160
FITA_ESPERA_S = 2.0                      # quem chega com outra fita sendo feita espera isto, e não o ffmpeg inteiro
FITA_FALHA_S = 600.0                     # a que não saiu só é tentada de novo depois deste tempo
_FITA_VEZ = threading.Lock()
_FITA_FALHOU: dict[tuple[str, str], float] = {}


# ------------------------------------------------------------------ o pedido
class _Fechado(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


FraseId = Annotated[str, Field(min_length=1, max_length=64)]


class Correcao(_Fechado):
    frase: FraseId
    texto: str = Field(min_length=1, max_length=MUD.MAX_TEXTO)

    @field_validator("texto")
    @classmethod
    def _sem_marca_de_codigo(cls, t: str) -> str:
        # a legenda vira página no navegador que monta o filme: texto do dono nunca abre uma marca lá dentro (a ponte também escapa)
        if "<" in t or ">" in t:
            raise ValueError("a legenda não leva < nem >")
        return t


class Musica(_Fechado):
    trilha: Optional[str] = Field(None, pattern=r"^[a-z0-9_-]{2,64}$")
    sem: Optional[Literal[True]] = None

    @model_validator(mode="after")
    def _um_ou_outro(self):
        if (self.trilha is None) == (self.sem is None):
            raise ValueError("mande a trilha ou «sem»")
        return self


class Legenda(_Fechado):
    lugar: Optional[Literal["cima", "meio", "baixo", "sem"]] = None
    tamanho: Optional[float] = Field(None, ge=0.8, le=1.3)


class Pedido(_Fechado):
    id: str = Field(pattern=r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
    base: str = Field(min_length=1, max_length=64)
    tirar_frases: list[FraseId] = Field(default_factory=list, max_length=MUD.MAX_FRASES)
    tirar_trechos: list[tuple[float, float]] = Field(default_factory=list, max_length=MUD.MAX_TRECHOS)
    corrigir: list[Correcao] = Field(default_factory=list, max_length=MUD.MAX_CORRECOES)
    musica: Optional[Musica] = None
    volume_db: Optional[Literal[-3, 3]] = None
    legenda: Optional[Legenda] = None
    velocidade: Optional[float] = Field(None, ge=1.0, le=1.25)

    @model_validator(mode="after")
    def _sem_repetir(self):
        frases = [c.frase for c in self.corrigir]
        if len(set(self.tirar_frases)) != len(self.tirar_frases) or len(set(frases)) != len(frases):
            raise ValueError("frase repetida")
        return self


def _http(r: MUD.Recusa) -> HTTPException:
    if r.tecnico:
        log.warning("mudança recusada (%s): %s", r.codigo, r.tecnico)
    return HTTPException(409 if r.codigo in MUD.CONFLITO else 422, {"codigo": r.codigo, "frase": r.frase, **r.extra})


SEM_MARCA = "A legenda não pode ter os sinais < e >. Tire e mande de novo."


def _ler_pedido(corpo: Any) -> Pedido:
    try:
        return Pedido.model_validate(corpo)
    except ValidationError as e:
        erro = e.errors()[0]
        onde = erro.get("loc") or ()
        if erro.get("type") == "value_error" and onde and onde[0] == "corrigir":
            raise _http(MUD.Recusa("valor_fora", frase=SEM_MARCA, campo="corrigir")) from None
        raise _http(MUD.Recusa("valor_fora", campo=str(onde[0]) if onde else "corpo")) from None


# ------------------------------------------------------------------ leitura
@contextmanager
def _ctx():
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        yield cfg, con, armazem_b.Armazem(dados=cfg.dados, provedor=armazenamento_de(cfg))
    finally:
        con.close()


def _projeto(con, pid: str) -> dict:
    r = con.execute("SELECT estado, dados FROM projetos WHERE id=?", (pid,)).fetchone() if RE_P.fullmatch(pid) else None
    if r is None:
        raise HTTPException(404, "projeto não encontrado")
    return {"estado": r["estado"], "dados": json.loads(r["dados"] or "{}")}


def _versao(con, pid: str, v: str, dados: dict) -> str:
    """O estado da versão que a tela pode mostrar; 404 e 409 como nas outras rotas de versão."""
    from motor.api import versoes as V
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone() if RE_V.fullmatch(v) else None
    if r is None:
        raise HTTPException(404, "versão não encontrada")
    if V.interna(dados, v, r["estado"]):
        raise HTTPException(409, V.NAO_MOSTRA)
    return r["estado"]


def _entregue_mais_nova(con, pid: str) -> str | None:
    r = con.execute("SELECT id FROM versoes WHERE projeto=? AND estado='entregue' ORDER BY CAST(substr(id, 2) AS INTEGER) DESC LIMIT 1", (pid,)).fetchone()
    return r["id"] if r else None


def _json(arm, chave: str):
    try:
        return arm.ler_json(chave)
    except (OSError, ValueError):
        return None


def _edicao(arm, pid: str, v: str) -> dict | None:
    e = _json(arm, f"saidas/{pid}/{v}/edl.json")
    return e if isinstance(e, dict) and e.get("planos") and e.get("duracao") else None


def _guardas(con, arm, pid: str, v: str, dados: dict) -> dict:
    """O EDL da versão, se dá para mudar agora. Recusa com o porquê. A versão aprovada pode: ela não é tocada, a mudança nasce ao lado."""
    from motor import refazer
    if not MUD.ligado():
        raise MUD.Recusa("desligado")
    if _versao(con, pid, v, dados) != "entregue":
        raise MUD.Recusa("nao_entregue")
    nova = _entregue_mais_nova(con, pid)
    if nova != v:
        raise MUD.Recusa("base_mudou", versao_atual=nova)
    if refazer.fila_ocupada(con, pid):
        raise MUD.Recusa("ocupado")
    edl = _edicao(arm, pid, v)
    if edl is None:
        raise MUD.Recusa("sem_edicao")
    return edl


def _trilhas(cfg) -> list[dict]:
    from motor import refazer
    return refazer._trilhas(cfg)


def _recentes(cfg, edl: dict, pid: str) -> list[str]:
    """As músicas dos últimos filmes do cliente deste filme (não se oferecem de novo)."""
    from motor import biblioteca
    from motor.marca import SLUG_CASA
    try:
        cliente = ((edl.get("origem") or {}).get("marca") or {}).get("slug") or SLUG_CASA
        return biblioteca.recentes_do_cliente(cfg, cliente, fora_projeto=pid)
    except Exception:  # noqa: BLE001 - sem o livro de uso, oferece pela energia
        return []


OLHO_PEDIDO_TETO = 0.15                  # o padrão de EDITOR_PEDIDO_TETO_USD (qa/pedido_atendido.py)


OUVIDO_GRAVACAO = 0.06                   # 23/12, medido no ar: 4 gravações ouvidas pela primeira vez custaram US$ 0,21


def _falta_ouvir(cfg, arm, edl: dict) -> int:
    """Gravações da voz deste filme que o segundo ouvido ainda não ouviu: a conferência do filme novo ouve, uma vez cada, e é pago."""
    from motor.cerebro import gemini_vertex as G
    from motor.etapas import ouvido_cerebro as OC
    if not OC.ligado() or not G.disponivel():
        return 0
    falta = 0
    for fid in {v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}:
        x = OC._aid(edl, fid)
        tr = (_json(arm, f"derivados/{x[0]}/{x[1]}/analise.json") or {}).get("transcricao") if x else None      # sem análise ninguém ouve
        falta += bool(tr and any(q.get("palavras") for q in tr.get("segmentos") or []) and not OC.completo(tr))
    return falta


def _custo(cfg, dados: dict, arm=None, edl: dict | None = None) -> dict | None:
    """{"usd", "ate"}: quanto a conferência do filme novo deve custar (a mesma conta da tela de hoje, `refazer.custo_olho`), mais o olhar
    dos pedidos que ainda valem e as gravações que falta ouvir. None = não custa nada. `ate` = é teto (sem histórico, ou falta ouvir)."""
    from motor import refazer
    try:
        usd, ate = refazer.custo_olho(cfg)
        if usd > 0 and PED.vivos(dados):
            usd += refazer._media_gastos(cfg, "pedido_atendido_olho") or (OLHO_PEDIDO_TETO if ate else 0.0)
        falta = _falta_ouvir(cfg, arm, edl) if edl else 0
        if falta:
            usd, ate = usd + falta * OUVIDO_GRAVACAO, True
    except Exception as e:  # noqa: BLE001 - sem a conta, a tela não mostra número
        log.warning("custo da conferência não saiu: %s", type(e).__name__)
        return None
    return {"usd": round(usd, 3), "ate": bool(ate)} if usd > 0 else None


@rotas.get("/projetos/{pid}/versoes/{v}/mudar")
def ver_mudar(pid: str, v: str):
    out = {"versao": v, "base": None, "pode": False, "porque": None, "codigo": None, "duracao": None, "fim_util": None, "frases": [],
           "respiros": [], "musica": None, "legenda": None, "velocidade": None, "fita": None, "custo": None}
    with _ctx() as (cfg, con, arm):
        dados = _projeto(con, pid)["dados"]
        _versao(con, pid, v, dados)
        try:
            edl = _guardas(con, arm, pid, v, dados)
        except MUD.Recusa as r:
            return {**out, "codigo": r.codigo, "porque": r.frase}
    try:
        lista = [{k: f[k] for k in ("id", "inicio", "fim", "leva", "texto", "pode_tirar", "porque")} for f in MUD.frases(edl)]
        out.update(base=MUD.base_de(edl), pode=True, duracao=round(float(edl["duracao"]), 3), fim_util=MUD.fim_util(edl), frases=lista,
                   respiros=MUD.respiros(edl), fita={"url": f"/v1/projetos/{pid}/versoes/{v}/fita", "quadros": FITA_N}, custo=_custo(cfg, dados, arm, edl),
                   **MUD.opcoes(edl, _trilhas(cfg), _recentes(cfg, edl, pid), pid))
        return out
    except (KeyError, TypeError, ValueError, IndexError) as e:      # edição de outra época, com um campo que esta conta não conhece
        log.warning("mudar %s/%s: a edição não se lê (%s: %s)", pid, v, type(e).__name__, str(e)[:200])
        return {**out, "pode": False, "codigo": "sem_edicao", "porque": MUD.FRASES["sem_edicao"], "base": None}


# ------------------------------------------------------------------ o refazer
@rotas.post("/projetos/{pid}/versoes/{v}/mudar", status_code=202)
def mudar(pid: str, v: str, corpo: Any = Body(None)):
    p = _ler_pedido(corpo)
    with _ctx() as (cfg, con, arm):
        _versao(con, pid, v, _projeto(con, pid)["dados"])
        trilhas = _trilhas(cfg)                                   # antes da transação: pode olhar o armazenamento
        escritos: list[str] = []
        con.execute("BEGIN IMMEDIATE")
        try:
            resposta, novo = _mudar(con, arm, pid, v, p, trilhas, escritos)
            con.execute("COMMIT")
        except BaseException as e:
            con.execute("ROLLBACK")
            for chave in escritos:
                try:
                    arm.apagar(chave)
                except Exception:  # noqa: BLE001 - sobra de arquivo não vira versão (o número dela não está no banco)
                    log.warning("não apaguei %s depois de uma mudança que não entrou", chave)
            if isinstance(e, MUD.Recusa):
                raise _http(e) from None
            raise
        if novo is not None and p.musica is not None and p.musica.trilha:
            from motor.etapas.direcao import anotar_trilha
            anotar_trilha(cfg, pid, novo["origem"]["versao"], novo)
        return resposta


def _conferido(edl: dict, corpo: dict, trilhas: list[dict]) -> tuple[dict, list[str], int]:
    """A conta, com o filme novo dentro do contrato e das invariantes do render. O detalhe técnico fica no log."""
    import validar
    from motor.etapas.montagem import invariantes
    try:
        novo, itens, n = MUD.aplicar(edl, corpo, trilhas)
        erros = validar.erros("edl", novo) or invariantes.consertar(copy.deepcopy(novo))[1]
    except MUD.Recusa:
        raise
    except Exception as e:  # noqa: BLE001 - conta que não fecha é recusa em português, nunca erro 500 com a tela parada
        raise MUD.Recusa("nao_fecha", tecnico=f"{type(e).__name__}: {str(e)[:300]}") from e
    if erros:
        raise MUD.Recusa("nao_fecha", tecnico="; ".join(str(x) for x in erros[:3]))
    return novo, itens, n


def _mudar(con, arm, pid: str, v: str, p: Pedido, trilhas: list[dict], escritos: list[str]) -> tuple[dict, dict | None]:
    """Dentro da transação de quem chama. -> (resposta, EDL novo ou None quando é repetição)."""
    from motor.etapas import prevoo
    from motor.etapas.direcao import maior_versao
    dados = _projeto(con, pid)["dados"]
    ident = p.id.lower()
    guardadas = dados.get("mudancas_ids") if isinstance(dados.get("mudancas_ids"), dict) else {}
    if ident in guardadas:                                        # toque duplo ou nova tentativa sem rede: vale o que já foi feito
        return {**guardadas[ident], "repetida": True}, None
    edl = _guardas(con, arm, pid, v, dados)
    if p.base != MUD.base_de(edl):
        raise MUD.Recusa("base_mudou", versao_atual=v)
    corpo = p.model_dump(exclude={"id", "base"}, exclude_none=True)
    novo, itens, n_mud = _conferido(edl, corpo, trilhas)

    indice = _json(arm, f"projetos/{pid}/direcoes.json") or {"por_entrada": {}, "ultima": 0}
    n = max(int(indice.get("ultima") or 0), maior_versao(con, pid)) + 1
    while arm.existe(f"saidas/{pid}/v{n}/edl.json"):
        n += 1
    nova, agora = f"v{n}", banco.agora_iso()
    novo["origem"].update(versao=nova, de=v)

    frases = MUD.frases(edl)
    texto, leitura = MUD.leitura_do_pedido(edl, novo, corpo, frases)
    pedidos_antes = copy.deepcopy(dados.get("pedidos"))
    if texto:
        PED.registrar(dados, texto, leitura, de=v, antes=PED.assinatura(edl), em=agora)
        PED.marcar(dados, novo, nova)
    vivas = PED.restricoes(PED.vivos(dados))
    if vivas:
        novo["origem"]["restricoes"] = vivas
    else:
        novo["origem"].pop("restricoes", None)

    def gravar(chave: str, obj) -> None:
        escritos.append(chave)
        arm.gravar_json(chave, obj)
    direcao = _json(arm, f"projetos/{pid}/direcao_{v[1:]}.json")
    if isinstance(direcao, dict):
        gravar(f"projetos/{pid}/direcao_{n}.json", MUD.direcao_sem_as_falas(direcao, edl, novo, corpo, _json(arm, f"projetos/{pid}/catalogo.json")))
    gravar(f"projetos/{pid}/uso_{n}.json", {"versao": nova, "chamadas": [], "total": {"entrada": 0, "saida": 0, "custo_usd": 0.0},
                                            "cerebro": "ajuste_direto"})
    gravar(f"saidas/{pid}/{nova}/edl.json", novo)

    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (nova, pid, "montando", agora))
    resposta = {"feito": True, "id": p.id, "repetida": False, "mudancas": n_mud, "itens": itens, "duracao_prevista": round(novo["duracao"], 3),
                "estado": "montando"}
    pipeline._fechar_rodada(dados)
    for k in ("precisa_de_voce", "mudanca_falhou", "melhor_versao"):
        dados.pop(k, None)
    _, saem = MUD.janelas_fora(edl, frases, corpo.get("tirar_frases") or [], corpo.get("tirar_trechos") or [])
    dados[pipeline.DO_ENTREGUE] = v
    dados[pipeline.MUDANCA] = {"id": p.id, "de": v, "itens": itens, "tirar_frases": [f["id"] for f in frases if f["id"] in saem], "em": agora,
                               "pedidos_antes": pedidos_antes}
    dados["mudancas_ids"] = dict([*guardadas.items(), (ident, resposta)][-IDS_GUARDADOS:])
    con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(dados), pid))
    pipeline.marcar_interna(con, pid, nova)
    portao = prevoo.portao_ligado() and prevoo.portao_registrado()
    banco.enfileirar(con, "portao" if portao else "montagem", pid, nova, prioridade=1)
    banco.mudar_estado(con, pid, "montando", "Fazendo as mudanças que você pediu.", dados={"mudancas": itens})
    arm.gravar_json(f"projetos/{pid}/direcoes.json", {**indice, "ultima": n})      # por último: número pulado não faz mal, repetido faria
    return resposta, novo


# ------------------------------------------------------------------ o roteiro
MAX_LINHAS, MAX_FORA, MAX_LETRAS = 24, 10, 160


def _curta(texto, letras: int = MAX_LETRAS) -> str:
    t = " ".join(str(texto or "").split())
    return t if len(t) <= letras else t[:letras].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"


def _roteiro(fase: str, linhas: list[dict], lidas: int = 0, escolhidas: int = 0) -> dict:
    return {"fase": fase, "lidas": lidas, "escolhidas": escolhidas, "linhas": linhas}


@rotas.get("/projetos/{pid}/roteiro")
def roteiro(pid: str):
    with _ctx() as (_cfg, con, arm):
        p = _projeto(con, pid)
        dados, job = p["dados"], None
        r = con.execute("SELECT etapa FROM jobs WHERE projeto=? AND etapa IN ('catalogo','direcao','portao','montagem','qa','entrega') "
                        "AND estado IN ('pendente','rodando') ORDER BY estado='rodando' DESC LIMIT 1", (pid,)).fetchone()
        job = r["etapa"] if r else None
        mudanca, entregue = pipeline.mudanca_viva(dados), _entregue_mais_nova(con, pid)
    if mudanca:
        edl = _edicao(arm, pid, mudanca["de"])
        fora = set(mudanca.get("tirar_frases") or [])
        linhas = [{"id": f["id"], "texto": _curta(f["texto"]), "fica": f["id"] not in fora} for f in (MUD.frases(edl) if edl else []) if f["texto"]]
        return _roteiro("mudanca", linhas, len(linhas), sum(x["fica"] for x in linhas))
    catalogo = _json(arm, f"projetos/{pid}/catalogo.json")
    if not isinstance(catalogo, dict) or p["estado"] in ("recebendo", "lendo", "analisando", "catalogando"):
        return _roteiro("lendo", [])
    falas = [(c.get("id"), f) for c in catalogo.get("clipes") or [] for f in c.get("falas") or [] if f.get("id") and str(f.get("texto") or "").strip()]
    ultima = int((_json(arm, f"projetos/{pid}/direcoes.json") or {}).get("ultima") or 0)
    pronta = int(entregue[1:]) if entregue else 0
    primeira_volta = not dados.get("correcoes_auto") and not dados.get(pipeline.PORTAO_AUTO)
    dirigindo = job == "catalogo" or (job == "direcao" and primeira_volta)
    n = None if dirigindo else ultima if job and ultima > pronta else pronta if entregue and not job else ultima if not entregue else None
    direcao = _json(arm, f"projetos/{pid}/direcao_{n}.json") if n else None
    if not isinstance(direcao, dict):
        return _roteiro("lido", [{"id": f["id"], "texto": _curta(f["texto"]), "fica": None} for _, f in falas[:MAX_LINHAS]], len(falas))
    usadas = {f.get("id") for b in direcao.get("blocos") or [] for f in b.get("falas") or []}
    dentro = [f["id"] for _, f in falas if f["id"] in usadas]
    clipes = {c for c, f in falas if f["id"] in usadas}
    sobra = sorted((f for c, f in falas if c in clipes and f["id"] not in usadas), key=lambda f: len(str(f["texto"])))
    mostra = set(dentro[:MAX_LINHAS])
    mostra |= {f["id"] for f in sobra[:min(MAX_FORA, MAX_LINHAS - len(mostra))]}
    return _roteiro("escolhido", [{"id": f["id"], "texto": _curta(f["texto"]), "fica": f["id"] in usadas} for _, f in falas if f["id"] in mostra],
                    len(falas), len(dentro))


# ------------------------------------------------------------------ a fita de quadros
@rotas.get("/projetos/{pid}/versoes/{v}/fita")
@rotas.head("/projetos/{pid}/versoes/{v}/fita")
def fita(pid: str, v: str):
    with _ctx() as (cfg, con, arm):
        if _versao(con, pid, v, _projeto(con, pid)["dados"]) != "entregue":
            raise _http(MUD.Recusa("nao_entregue"))
    # mora na pasta da versão: sai do disco junto com ela (apagar o projeto, limpar versões antigas)
    alvo = pathlib.Path(cfg.dados) / "armazenamento" / "saidas" / pid / v / "fita.jpg"
    if not alvo.is_file():
        _fazer_fita(arm, pid, v, alvo)
    return FileResponse(alvo, media_type="image/jpeg", headers={"cache-control": "private, max-age=86400"})


def _fazer_fita(arm, pid: str, v: str, alvo: pathlib.Path) -> None:
    """Uma fita por vez, e quem não consegue responde 404 logo (a tela desenha blocos lisos): pedido repetido não prende o atendimento."""
    sem = HTTPException(404, "sem a fita deste filme")
    if time.monotonic() - _FITA_FALHOU.get((pid, v), float("-inf")) < FITA_FALHA_S:
        raise sem
    if not _FITA_VEZ.acquire(timeout=FITA_ESPERA_S):
        raise sem
    try:
        if alvo.is_file():
            return
        video = arm.caminho(f"saidas/{pid}/{v}/final.mp4")
        if not video.is_file():
            raise sem
        montar_fita(video, alvo)
        _FITA_FALHOU.pop((pid, v), None)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - sem a fita a tela desenha blocos lisos
        log.warning("fita de %s/%s não saiu: %s: %s", pid, v, type(e).__name__, str(e)[:200])
        if len(_FITA_FALHOU) > 500:
            _FITA_FALHOU.clear()
        _FITA_FALHOU[(pid, v)] = time.monotonic()
        raise sem from None
    finally:
        _FITA_VEZ.release()


def montar_fita(video: pathlib.Path, alvo: pathlib.Path) -> None:
    """Uma passada só pelos quadros-chave (barata: não decodifica o filme): em cada fatia, o quadro-chave mais perto do meio dela."""
    import numpy as np
    from PIL import Image
    r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-nostdin", "-v", "info", "-threads", "1", "-skip_frame", "nokey", "-i", str(video), "-an",
                        "-vf", f"scale={FITA_W}:{FITA_H}:force_original_aspect_ratio=increase,crop={FITA_W}:{FITA_H},showinfo", "-fps_mode", "passthrough",
                        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True, timeout=90, check=True)
    diz = r.stderr.decode("utf-8", "replace")
    tempos = [float(x) for x in re.findall(r"pts_time:\s*([0-9.]+)", diz)]
    m = re.search(r"Duration: (\d+):(\d+):([0-9.]+)", diz)
    quadros = np.frombuffer(r.stdout, np.uint8).reshape(-1, FITA_H, FITA_W, 3)
    if not len(quadros) or len(tempos) < len(quadros) or not m:
        raise ValueError("o vídeo não tem quadro que se leia")
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    meios = [(i + 0.5) * dur / FITA_N for i in range(FITA_N)]
    perto = [min(range(len(quadros)), key=lambda k: abs(tempos[k] - t)) for t in meios]
    alvo.parent.mkdir(parents=True, exist_ok=True)
    tmp = alvo.with_suffix(".tmp")
    Image.fromarray(np.concatenate([quadros[k] for k in perto], axis=1)).save(tmp, "JPEG", quality=78)
    tmp.replace(alvo)


# ------------------------------------------------------------------ o nome do filme e os quadros do material (lidos por api/projetos)
_CACHE: dict[tuple, Any] = {}


def _uma_vez(arm, chave: str, fazer):
    """O que `fazer(json)` tira de um arquivo que não muda depois de gravado (a edição de uma versão entregue, a leitura de um vídeo):
    lido uma vez por processo, porque a lista de filmes pergunta de todos a cada volta e o armazenamento pode ser de fora. None sem ele."""
    k = (chave, fazer.__name__)
    if k not in _CACHE:
        try:
            if not arm.existe(chave):
                return None
            valor = fazer(json.loads(pathlib.Path(arm.caminho_local(chave)).read_text(encoding="utf-8")))
        except Exception as e:  # noqa: BLE001 - é enfeite de GET /projetos/{id}, que serve todas as telas: armazenamento fora do ar não o derruba
            log.warning("não li %s: %s", chave, type(e).__name__)
            return None
        if len(_CACHE) > 4000:
            _CACHE.clear()
        _CACHE[k] = valor
    return _CACHE[k]


def _gancho(edl: dict) -> str | None:
    """As linhas do título de abertura (a mesma leitura da legenda do post), até 40 letras."""
    for m in edl.get("motion") or []:
        if str(m.get("modelo") or "").startswith("gancho"):
            pr = m.get("props") or {}
            linhas = pr.get("linhas") or (pr.get("a") or {}).get("linhas") or []
            t = " ".join(re.sub(r"[*~|]", "", str(x or "")) for x in linhas)
            t = " ".join(t.split()).capitalize()
            if t:
                return _curta(t, 40)
    return None


def _do_ingest(d: dict) -> dict:
    qs = [q["chave"] for q in (d.get("derivados") or {}).get("quadros_chave") or [] if q.get("chave")]
    n = min(6, len(qs))
    dur = (d.get("midia") or {}).get("duracao")
    return {"duracao_s": round(float(dur), 2) if isinstance(dur, (int, float)) and dur > 0 else None,
            "quadros": [qs[int((i + 0.5) * len(qs) / n)] for i in range(n)]}


def titulo(arm, pid: str, dados: dict, entregue: str | None) -> str | None:
    """O nome do filme tirado do título de abertura, só quando o nome do projeto foi dado pela tela (`nome_auto`)."""
    if not dados.get("nome_auto") or not entregue or arm is None:
        return None
    return _uma_vez(arm, f"saidas/{pid}/{entregue}/edl.json", _gancho)


def do_material(arm, pid: str, aid: str) -> dict:
    """{"duracao_s", "quadros"} do vídeo que o dono mandou (vazio enquanto não foi lido)."""
    return dict((_uma_vez(arm, f"derivados/{pid}/{aid}/ingest.json", _do_ingest) if arm is not None else None) or {"duracao_s": None, "quadros": []})
