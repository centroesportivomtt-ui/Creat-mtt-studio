"""Biblioteca da casa (trilhas e efeitos) com licença registrada.
GET  /v1/biblioteca                   -> fichas (com licença, se pode tocar e por quê) e o que está entrando
POST /v1/biblioteca {url, tipo, titulo, nome?, clima?, licenca{...}} -> baixa pelo link (Dropbox/Drive) e registra em segundo plano
GET  /v1/biblioteca/{trilha|sfx}/{id}/ouvir -> o som em MP3 leve, com Range (o botão de ouvir da tela)
POST /v1/biblioteca/{tipo}/{id}/retirar -> tira de uso (a ficha fica, para histórico)
POST /v1/biblioteca/gerar {clima, bpm?, duracao_s, curva?, titulo?} -> trilha original por IA (Google Lyria), `gerada_ia`, em segundo plano

Acervo grande em pacote (onda 3, 15/12), pelo MESMO envio em partes do material (motor/api/envio_r2.py: R2, partes de 8 a 100 MiB,
até 60 GB, mesma autenticação do motor). O zip (com `indice.json`) vai direto para o R2 em partes; ao concluir, o motor baixa,
confere sha256, licença e ficha de cada item e registra (trilha, lut, textura, legenda, broll). Rodar de novo não duplica.
POST   /v1/biblioteca/acervo/envio/iniciar        {nome (.zip), tamanho, parte_mb?, paralelas?} -> 201 {sessao, chave, parte_bytes, partes[{n,url}]}
                                                   sem R2: 200 {"ligado": false}
GET    /v1/biblioteca/acervo/envio/{sessao}       -> {estado: enviando|registrando|pronto|erro, enviadas[], resultado?, erro?}
POST   /v1/biblioteca/acervo/envio/{sessao}/partes {de, ate} -> {partes[{n,url}]}
POST   /v1/biblioteca/acervo/envio/{sessao}/concluir {partes[{n,etag}]} -> 202 {estado}: fecha o envio e registra em segundo plano.
                                                   Idempotente: repetir devolve o estado; registro interrompido (servidor reiniciou) recomeça.
DELETE /v1/biblioteca/acervo/envio/{sessao}       -> aborta
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from motor import biblioteca as BIB
from motor import config

rotas = APIRouter(tags=["biblioteca"])
_ANDAMENTO: dict[str, dict] = {}


class Licenca(BaseModel):
    tipo: Literal["propria", "comprada", "gerada_ia", "livre"]
    fonte: str = Field(min_length=2, max_length=120)
    autor: Optional[str] = Field(default=None, max_length=120)
    termos_url: Optional[str] = Field(default=None, max_length=300, pattern=r"^https://")
    atribuicao: Optional[str] = Field(default=None, max_length=200)
    uso_comercial: bool


class NovoSom(BaseModel):
    url: str = Field(min_length=12, max_length=500)
    tipo: Literal["trilha", "sfx"]
    titulo: str = Field(min_length=2, max_length=80)
    nome: Optional[str] = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{1,40}$")
    clima: Optional[str] = Field(default=None, max_length=40)
    licenca: Licenca


def _importar(corpo: dict, rid: str):
    from motor import importar
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    try:
        with tempfile.TemporaryDirectory() as d:
            link, tipo = importar.link_direto(corpo["url"])
            if tipo != "arquivo":
                raise ValueError("mande o link de UM arquivo de áudio (não de uma pasta)")
            arq, _nome, _n = importar.baixar(link, pathlib.Path(d) / "som", max_bytes=300 << 20)
            item = BIB.registrar(cfg, armazenamento_de(cfg), arq, tipo=corpo["tipo"], titulo=corpo["titulo"], licenca=corpo["licenca"],
                                 clima=corpo.get("clima"), nome=corpo.get("nome"), origem_url=corpo["url"])
        _ANDAMENTO.pop(rid, None)
        return item
    except Exception as e:  # noqa: BLE001 - o motivo aparece para o dono
        _ANDAMENTO[rid] = {"id": rid, "titulo": corpo["titulo"], "estado": "erro", "erro": str(e)[:300]}
        return None


@rotas.get("/biblioteca")
def lista():
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    return {**BIB.listar(cfg, armazenamento_de(cfg)), "andamento": list(_ANDAMENTO.values())}


@rotas.post("/biblioteca", status_code=202)
def novo(corpo: NovoSom):
    from motor import importar
    prob = BIB.problema_licenca(corpo.licenca.model_dump())
    if prob:
        raise HTTPException(422, f"não registro som sem licença válida: {prob}")
    if corpo.tipo == "sfx" and not corpo.nome:
        raise HTTPException(422, "o efeito precisa de um nome curto (ex.: impacto, chip, cta)")
    try:
        importar.link_direto(corpo.url.strip())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, str(e)) from e
    rid = uuid.uuid4().hex[:10]
    _ANDAMENTO[rid] = {"id": rid, "titulo": corpo.titulo, "estado": "entrando"}
    threading.Thread(target=_importar, args=(corpo.model_dump(), rid), daemon=True).start()
    return {"id": rid, "estado": "entrando"}


class NovaTrilhaIA(BaseModel):
    clima: str = Field(min_length=2, max_length=80)
    bpm: Optional[float] = Field(default=None, ge=50, le=200)
    duracao_s: float = Field(ge=10, le=184)
    curva: Optional[list[int]] = Field(default=None, max_length=14)
    titulo: Optional[str] = Field(default=None, min_length=2, max_length=80)


def _gerar(corpo: dict, rid: str):
    from motor.provedores import armazenamento_de
    from motor.provedores import musica_lyria as ML
    cfg = config.carregar()
    try:
        item = ML.gerar_e_registrar(cfg, armazenamento_de(cfg), clima=corpo["clima"], bpm=corpo.get("bpm"), duracao_s=corpo["duracao_s"],
                                    curva=corpo.get("curva"), titulo=corpo.get("titulo"))
        _ANDAMENTO.pop(rid, None)
        return item
    except Exception as e:  # noqa: BLE001 - o motivo aparece para o dono
        _ANDAMENTO[rid] = {"id": rid, "titulo": corpo.get("titulo") or corpo["clima"], "estado": "erro", "erro": str(e)[:300]}
        return None


def _teto_do_dia() -> int:
    """23/12: a rota passou a ser aberta no site e cada faixa custa US$ 0,08. O teto do dia segura toque repetido e laço."""
    try:
        return max(0, int(os.environ.get("EDITOR_MUSICA_IA_DIA", "4")))
    except ValueError:
        return 4


def _faixas_de_hoje(cfg) -> int:
    from motor.cerebro import gastos
    hoje = time.strftime("%Y-%m-%d", time.gmtime())
    feitas = sum(1 for g in gastos.ler(cfg) if g.get("o_que") == "musica_ia" and str(g.get("quando") or "").startswith(hoje))
    return feitas + sum(1 for a in _ANDAMENTO.values() if a.get("estado") == "gerando")


@rotas.post("/biblioteca/gerar", status_code=202)
def gerar(corpo: NovaTrilhaIA):
    from motor.provedores import musica_lyria as ML
    if corpo.curva and any(not 1 <= v <= 5 for v in corpo.curva):
        raise HTTPException(422, "curva vai de 1 a 5 por bloco")
    if not ML.rotas_disponiveis():
        raise HTTPException(503, "música por IA desligada: falta a credencial do Google (projeto + OAuth no Vertex, ou GEMINI_API_KEY)")
    if _faixas_de_hoje(config.carregar()) >= _teto_do_dia():
        raise HTTPException(429, f"já foram {_teto_do_dia()} músicas por IA hoje, o limite do dia; amanhã dá para gerar mais")
    rid = uuid.uuid4().hex[:10]
    _ANDAMENTO[rid] = {"id": rid, "titulo": corpo.titulo or f"IA {corpo.clima}", "estado": "gerando", "estimativa": ML.estimar()}
    threading.Thread(target=_gerar, args=(corpo.model_dump(), rid), daemon=True).start()
    return {"id": rid, "estado": "gerando", "estimativa": ML.estimar()}


_OUVIR = threading.Lock()                       # uma conversão por vez: tocar várias seguidas não ocupa a máquina que monta


@rotas.get("/biblioteca/{tipo}/{ident}/ouvir")
def ouvir(tipo: Literal["trilha", "sfx"], ident: str, range: Optional[str] = Header(default=None)):
    """23/12: a tela mostrava as músicas e não deixava ouvir. O original é WAV (uns 35 MB numa faixa de 3 min): vai um MP3 leve, feito
    uma vez por arquivo."""
    from motor.api.projetos import com_range
    from motor.provedores import armazenamento_de
    if not BIB.ID_OK.match(ident):
        raise HTTPException(422, "identificador inválido")
    cfg, sem = config.carregar(), HTTPException(404, "som não encontrado")
    item = next((i for i in BIB.ler(cfg, tipo) if i.get("id") == ident and i.get("ativo") is not False), None)
    try:
        if item is not None:
            origem = pathlib.Path(armazenamento_de(cfg).caminho_local(str(item.get("chave") or "")))
        else:
            casa = next((s for s in BIB.sfx_da_casa() if s.get("id") == ident), None) if tipo == "sfx" else None
            if casa is None:
                raise sem
            origem = config.KIT / "assets" / "sfx" / casa["arquivo"]
        st = origem.stat()
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - ficha sem o arquivo (ou armazenamento fora do ar): não há o que ouvir
        raise sem from e
    alvo = pathlib.Path(cfg.dados) / "tmp" / "ouvir" / f"{tipo}-{ident}-{st.st_size}-{int(st.st_mtime)}.mp3"
    if not alvo.is_file():
        with _OUVIR:
            if not alvo.is_file():
                alvo.parent.mkdir(parents=True, exist_ok=True)
                parte = alvo.with_suffix(".parte.mp3")
                try:
                    subprocess.run(["nice", "-n", "10", "ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "1", "-i", str(origem), "-vn", "-ac", "2",
                                    "-ar", "44100", "-b:a", "128k", str(parte)], capture_output=True, timeout=60, check=True)
                except (subprocess.SubprocessError, OSError) as e:
                    parte.unlink(missing_ok=True)
                    raise HTTPException(422, "não consegui abrir este som") from e
                os.replace(parte, alvo)
    return com_range(alvo, range, "audio/mpeg", {"Cache-Control": "private, max-age=3600"})


@rotas.post("/biblioteca/{tipo}/{ident}/retirar")
def retirar(tipo: Literal["trilha", "sfx", "lut", "textura", "legenda", "broll"], ident: str):
    if not BIB.ID_OK.match(ident):
        raise HTTPException(422, "identificador inválido")
    try:
        achou = BIB.retirar(config.carregar(), tipo, ident)
    except BIB.BibliotecaOcupada as e:                          # 22/12: o worker está gravando o índice agora
        raise HTTPException(503, str(e), headers={"Retry-After": "5"}) from e
    if not achou:
        raise HTTPException(404, "som não encontrado")
    return {"retirado": ident}


# ================================================================ acervo grande em pacote (onda 3, 15/12)
# Por quê: o zip das 34 trilhas estava no Dropbox do dono (link privado, o servidor não baixa) e o acervo vai crescer para
# filtros, texturas, estilos de legenda e b-roll ("preciso de um banco de dados bem grande pra tudo", dono, 15/12). O envio
# em partes pelo R2 já existia para o material dos projetos e aguenta 60 GB retomando de onde parou; aqui ele é reaproveitado
# (mesmos limites, mesmas URLs pré-assinadas, mesma autenticação do motor), sem projeto: a sessão vive em `<dados>/envios_acervo`.
import json as _json  # noqa: E402
import re as _re  # noqa: E402
import secrets as _secrets  # noqa: E402
import shutil as _shutil  # noqa: E402

from motor.api import envio_r2 as _ENV  # noqa: E402
from motor.provedores import envio_r2 as _R2  # noqa: E402

RE_SESSAO_ACERVO = _re.compile(r"^a_[0-9a-f]{16}$")
FOLGA_DISCO_ACERVO = 2 << 30                   # 15/12: o que fica livre no volume de dados além do zip e do conteúdo aberto
_REGISTRANDO: set[str] = set()                  # sessões com registro rodando NESTE processo (outro estado = interrompido)
_TRAVA_ACERVO = threading.Lock()


def _s3():
    return _ENV._s3()                           # o mesmo cliente do envio do material (os testes trocam num lugar só)


def _pasta_acervo(cfg) -> pathlib.Path:
    p = pathlib.Path(cfg.dados) / "envios_acervo"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _gravar_sessao(cfg, sessao: str, s: dict) -> None:
    arq = _pasta_acervo(cfg) / f"{sessao}.json"
    tmp = arq.with_name(arq.name + ".tmp")
    tmp.write_text(_json.dumps(s, ensure_ascii=False), encoding="utf-8")
    tmp.replace(arq)


def _sessao_acervo(cfg, sessao: str) -> dict:
    if not RE_SESSAO_ACERVO.fullmatch(sessao):
        raise HTTPException(404, "envio não encontrado")
    arq = _pasta_acervo(cfg) / f"{sessao}.json"
    if not arq.exists():
        raise HTTPException(404, "envio não encontrado")
    return _json.loads(arq.read_text(encoding="utf-8"))


@rotas.post("/biblioteca/acervo/envio/iniciar")
def acervo_iniciar(corpo: _ENV.Iniciar):
    from fastapi.responses import JSONResponse
    if not _R2.ligado():
        return {"ligado": False, "motivo": "o envio direto (R2) não está ligado neste servidor"}
    if pathlib.Path(corpo.nome).suffix.lower() != ".zip":
        raise HTTPException(422, "o pacote do acervo é um .zip com indice.json")
    if corpo.tamanho > _R2.MAX_BYTES:
        raise HTTPException(422, f"o arquivo passa do limite de {_R2.MAX_BYTES // 2**30} GB")
    # 15/12 (fechamento da onda 3): o pacote aberto tem teto de BIB.MAX_DESCOMPACTADO (20 GiB) e mídia (mp4, flac, png) quase não
    # comprime: zip maior que isso falhava SÓ depois de horas de envio e do download inteiro. Recusa já na abertura.
    if corpo.tamanho > BIB.MAX_DESCOMPACTADO:
        raise HTTPException(422, f"o pacote passa de {BIB.MAX_DESCOMPACTADO >> 30} GB (o limite do pacote aberto); divida em pacotes menores")
    cfg = config.carregar()
    sessao = "a_" + _secrets.token_hex(8)
    s = {"chave": f"envio/acervo/{sessao}.zip", "nome": corpo.nome[:300], "tamanho": corpo.tamanho,
         "parte": _R2.tamanho_da_parte(corpo.tamanho, corpo.parte_mb), "paralelas": min(_R2.PARALELAS, corpo.paralelas or _R2.PARALELAS),
         "tipo": "application/zip", "estado": "enviando", "criado": _agora()}
    s3 = _s3()
    s["upload_id"] = s3.iniciar(s["chave"], s["tipo"])
    s3.garantir_cors()
    _gravar_sessao(cfg, sessao, s)
    return JSONResponse(status_code=201, content={"sessao": sessao, "chave": s["chave"], "parte_bytes": s["parte"],
                                                  "paralelas": s["paralelas"], "partes": _ENV._urls(s3, s, 1, _ENV._n_partes(s))})


def _agora() -> str:
    from motor import banco
    return banco.agora_iso()


@rotas.get("/biblioteca/acervo/envio/{sessao}")
def acervo_estado(sessao: str):
    cfg = config.carregar()
    s = _sessao_acervo(cfg, sessao)
    base = {"estado": s["estado"], "parte_bytes": s["parte"], "nome": s["nome"]}
    if s["estado"] != "enviando":
        if s["estado"] == "registrando" and sessao not in _REGISTRANDO:
            base["interrompido"] = True         # o servidor reiniciou no meio: concluir de novo recomeça (o zip segue no R2)
        return {**base, "enviadas": [], **{k: s[k] for k in ("resultado", "erro") if k in s}}
    try:
        enviadas = _s3().partes_enviadas(s["chave"], s["upload_id"])
    except Exception as e:  # noqa: BLE001 - o R2 não conhece mais o envio: começa de novo
        raise HTTPException(404, "envio não encontrado no armazenamento") from e
    return {**base, "enviadas": enviadas}


@rotas.post("/biblioteca/acervo/envio/{sessao}/partes")
def acervo_partes(sessao: str, corpo: _ENV.Intervalo):
    cfg = config.carregar()
    s = _sessao_acervo(cfg, sessao)
    if s["estado"] != "enviando":
        raise HTTPException(409, "este envio já foi concluído")
    n = _ENV._n_partes(s)
    if corpo.ate < corpo.de or corpo.ate > n:
        raise HTTPException(422, f"as partes vão de 1 a {n}")
    return {"partes": _ENV._urls(_s3(), s, corpo.de, corpo.ate)}


def _baixar_do_r2(s3, chave: str, destino: pathlib.Path) -> None:
    corpo = s3.s3.get_object(Bucket=s3.bucket, Key=chave)["Body"]
    with open(destino, "wb") as f:
        for bloco in iter(lambda: corpo.read(8 << 20), b""):
            f.write(bloco)


def _registrar_sessao(sessao: str) -> None:
    """Baixa o zip do R2, abre, confere e registra cada item. O resultado (novos, atualizados, iguais, fora) fica na sessão."""
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    trabalho = pathlib.Path(cfg.dados) / "tmp" / "acervo" / sessao
    s = _sessao_acervo(cfg, sessao)
    try:
        _shutil.rmtree(trabalho, ignore_errors=True)
        trabalho.mkdir(parents=True, exist_ok=True)
        # 15/12 (fechamento da onda 3): o zip baixa para o volume de dados (o mesmo do banco, dos projetos e das montagens em
        # andamento). Sem espaço para o zip + o conteúdo aberto + folga, nem começa: antes o download enchia o disco no meio e
        # derrubava a montagem que rodava junto.
        livre, precisa = _shutil.disk_usage(trabalho).free, 2 * int(s["tamanho"]) + FOLGA_DISCO_ACERVO
        if livre < precisa:
            raise RuntimeError(f"sem espaço no servidor para abrir o pacote: precisa de {precisa / 2**30:.1f} GB livres e há "
                               f"{livre / 2**30:.1f} GB; divida em pacotes menores ou libere espaço")
        s3 = _s3()
        zip_arq = trabalho / "pacote.zip"
        _baixar_do_r2(s3, s["chave"], zip_arq)
        pasta = BIB.extrair_pacote(zip_arq, trabalho / "aberto")
        zip_arq.unlink(missing_ok=True)
        res = BIB.registrar_pacote(cfg, armazenamento_de(cfg), pasta)
        s.update(estado="pronto", resultado=res, pronto_em=_agora())
        s.pop("erro", None)
        _gravar_sessao(cfg, sessao, s)
        try:
            s3.apagar(s["chave"])               # o acervo já está no armazenamento da biblioteca: o zip não ocupa o R2
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001 - o motivo aparece para quem enviou
        s.update(estado="erro", erro=str(e)[:300])
        _gravar_sessao(cfg, sessao, s)
    finally:
        _shutil.rmtree(trabalho, ignore_errors=True)
        with _TRAVA_ACERVO:
            _REGISTRANDO.discard(sessao)


def _disparar(sessao: str) -> bool:
    with _TRAVA_ACERVO:
        if sessao in _REGISTRANDO:
            return False
        _REGISTRANDO.add(sessao)
    threading.Thread(target=_registrar_sessao, args=(sessao,), daemon=True).start()
    return True


@rotas.post("/biblioteca/acervo/envio/{sessao}/concluir", status_code=202)
def acervo_concluir(sessao: str, corpo: _ENV.Concluir):
    cfg = config.carregar()
    s = _sessao_acervo(cfg, sessao)
    if s["estado"] in ("pronto",):
        return {"estado": s["estado"], "resultado": s.get("resultado")}
    if s["estado"] in ("registrando", "erro"):  # resposta perdida, servidor reiniciou ou erro de registro: recomeça sem reenviar
        if s["estado"] == "erro" or sessao not in _REGISTRANDO:
            s["estado"] = "registrando"
            _gravar_sessao(cfg, sessao, s)
            _disparar(sessao)
        return {"estado": "registrando"}
    n = _ENV._n_partes(s)
    if sorted(p.n for p in corpo.partes) != list(range(1, n + 1)):
        raise HTTPException(422, f"faltam partes: esperava de 1 a {n}")
    s3 = _s3()
    try:
        s3.concluir(s["chave"], s["upload_id"], [{"n": p.n, "etag": p.etag} for p in corpo.partes])
        tam = s3.tamanho(s["chave"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(409, f"o armazenamento não aceitou fechar o envio ({type(e).__name__})") from e
    if tam != int(s["tamanho"]):
        raise HTTPException(409, f"o arquivo ficou com {tam} bytes e deveria ter {s['tamanho']}")
    s.update(estado="registrando", concluido_em=_agora())
    _gravar_sessao(cfg, sessao, s)
    _disparar(sessao)
    return {"estado": "registrando"}


@rotas.delete("/biblioteca/acervo/envio/{sessao}")
def acervo_abortar(sessao: str):
    cfg = config.carregar()
    s = _sessao_acervo(cfg, sessao)
    if s["estado"] == "registrando" and sessao in _REGISTRANDO:
        raise HTTPException(409, "o pacote está sendo registrado agora; espere terminar")
    try:
        if s["estado"] == "enviando":
            _s3().abortar(s["chave"], s["upload_id"])
        elif s["estado"] != "pronto":           # fechado mas não registrado (erro ou interrompido): o zip sai do R2
            _s3().apagar(s["chave"])
    except Exception:  # noqa: BLE001 - já foi abortado ou apagado
        pass
    (_pasta_acervo(cfg) / f"{sessao}.json").unlink(missing_ok=True)
    return {"abortado": s["estado"] == "enviando", "estado": s["estado"]}
