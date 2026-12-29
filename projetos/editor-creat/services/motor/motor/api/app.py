"""Fábrica da API.  uso: uvicorn motor.api.app:criar --factory --port 8787"""
from __future__ import annotations

import importlib


import hmac
import os

from starlette.requests import Request  # nível de módulo: o FastAPI resolve a anotação pelo globals da função

LOOPBACK = ("127.0.0.1", "::1", "localhost", "testclient")


def _host_de_escuta() -> str:
    """Host informado ao processo (MOTOR_HOST, ou --host do uvicorn na linha de comando)."""
    import sys
    h = os.environ.get("MOTOR_HOST", "").strip()
    args = sys.argv
    for i, a in enumerate(args):
        if a == "--host" and i + 1 < len(args):
            h = args[i + 1]
        elif a.startswith("--host="):
            h = a.split("=", 1)[1]
    return h or "127.0.0.1"


def _trabalho_agora(cfg) -> dict | None:
    """Linha "trabalho" da /saude (09/12): {"rodando": [{projeto, nome, etapa, alvo, ha_s}], "na_fila": N}, lida da tabela jobs.
    Só leitura (conexão read-only, espera de no máximo 1 s pelo banco): nunca escreve, nunca trava a saúde; banco ausente ou
    com erro devolve None e a saúde segue."""
    import sqlite3
    import time
    import pathlib as _pl
    caminho = _pl.Path(cfg.banco)
    if not caminho.is_file():
        return None
    con = None
    try:
        con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True, timeout=1.0, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=1000")
        agora = time.time()
        rodando = [{"projeto": r["projeto"], "nome": r["nome"], "etapa": r["etapa"], "alvo": r["alvo"],
                    "ha_s": max(0, int(agora - float(r["atualizado"] or agora)))}
                   for r in con.execute(
                       "SELECT j.projeto, p.nome, j.etapa, j.alvo, j.atualizado FROM jobs j LEFT JOIN projetos p ON p.id = j.projeto "
                       "WHERE j.estado = 'rodando' ORDER BY j.atualizado LIMIT 20")]
        na_fila = int(con.execute("SELECT COUNT(*) FROM jobs WHERE estado = 'pendente'").fetchone()[0])
        return {"rodando": rodando, "na_fila": na_fila}
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None
    finally:
        if con is not None:
            con.close()


def criar():
    from fastapi import Depends, FastAPI, Header, HTTPException

    from motor import config

    cfg = config.carregar()
    token = (cfg.motor_token or "").strip()
    if not token and _host_de_escuta() not in LOOPBACK:
        raise RuntimeError("MOTOR_TOKEN vazio: o motor só sobe fora de 127.0.0.1 com token (gere um e ponha no .env)")
    esperado = f"Bearer {token}".encode()

    def autorizado(request: Request, authorization: str = Header(default="")):
        if token:
            if not hmac.compare_digest(authorization.encode(), esperado):
                raise HTTPException(401, "token do motor inválido")
        elif (request.client.host if request.client else "") not in LOOPBACK:
            raise HTTPException(401, "motor sem MOTOR_TOKEN só atende a própria máquina")

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def vida(_app):
        """Startup: trava de processo único da conversa e reconciliação das conversas interrompidas (nunca derruba o boot)."""
        try:
            from motor.conversa import laco as _laco
            await _laco.ao_subir()
        except Exception:  # noqa: BLE001
            import logging
            logging.getLogger("motor.conversa").exception("startup da conversa falhou")
            _laco = None
        yield
        if _laco is not None:
            await _laco.ao_descer()

    app = FastAPI(title="Motor do Editor creat.MTT", version="0.1.0", dependencies=[Depends(autorizado)], lifespan=vida)

    @app.get("/v1/saude")
    def saude(chave: bool = False, direcao: bool = False, olho: bool = False, entregas: bool = False, disco: bool = False):
        out = {"ok": True, "provedores": {t: cfg.provedor_efetivo(t) for t in ("armazenamento", "transcricao", "visao", "cerebro", "render", "publicacao")}}
        if cfg.motivo_queda("visao"):                       # bloco 3: o filtro de bastidor sem Gemini aparece na saúde, com o porquê
            out["quedas"] = {"visao": cfg.motivo_queda("visao")}
        if chave:
            from motor.cerebro.diagnostico import checar_chave
            out["chave_cerebro"] = checar_chave(cfg)
        if direcao:
            from motor.cerebro.diagnostico import testar_direcao
            out["direcao_real"] = testar_direcao(cfg)
        if olho:
            from motor.cerebro.diagnostico import testar_olho
            out["olho_ia"] = testar_olho(cfg)
        import pathlib as _pl
        from motor.etapas import falante as _fal, pessoa as _pes
        pasta = _pl.Path(cfg.dados) / "modelos"             # só olha o disco: a saúde nunca baixa nada

        def _tem(var, nome):
            v = os.environ.get(var, "").strip()
            return _pl.Path(v).is_file() if v else (pasta / nome).is_file()
        from motor import qualidade_voz as _qv
        from motor.etapas.montagem import dfn3 as _dfn
        _pdfn = _pl.Path(os.environ.get("EDITOR_DFN3", "").strip() or (pasta / "dfn3"))
        out["modelos"] = {"pessoa": _tem("EDITOR_PESSOA", _pes.MODELO_NOME), "voz": _tem("EDITOR_FALANTE", _fal.MODELO_NOME),
                          "limpeza_voz": all((_pdfn / n).is_file() for n in _dfn.ARQUIVOS),
                          "medidor_voz": _tem("EDITOR_DNSMOS", _qv.MODELO_NOME)}
        from motor.etapas import alinhar as _al                # bloco 1: o alinhador palavra por palavra (False = tempos do Whisper)
        out["modelos"]["alinhador"] = (not _al.desligado()) and _al.presente(_al._pasta_padrao(cfg))
        try:                                                # o boot confere o navegador do kit (motor/modelos.py)
            import json as _json
            out["modelos"]["navegador"] = _json.loads((pasta / "navegador.json").read_text()).get("ok")
        except (OSError, ValueError):
            out["modelos"]["navegador"] = None
        try:                                                # 22/12: banco de efeitos gravados (quantos há e quantos já estão aqui)
            from motor import sfx_gravados as _sfxg
            out["efeitos"] = _sfxg.estado(cfg)
        except Exception:  # noqa: BLE001 - a saúde nunca cai por causa de um número
            out["efeitos"] = None
        from motor import backup as _backup
        import re as _re
        _bk = _backup.estado(cfg)
        out["backup"] = {k: v for k, v in _bk.items() if k in ("destino", "estado", "ultimo_ok", "horas_desde_o_ultimo", "r2", "copias")}
        if _bk.get("estado") == "falha" and _bk.get("erro"):   # causa da falha, sem caminhos internos (a saúde é pública)
            out["backup"]["erro"] = _re.sub(r"(/[\w.@-]+)+/?", "<caminho>", str(_bk["erro"]))[:160]
        try:                                                # espaço no disco dos dados: o material entra e é montado aqui
            from motor import disco as _disco               # 09/12: + o mínimo da montagem e se ela cabe agora (motor/disco.py)
            out["disco"] = _disco.estado(cfg)
            if disco:                                       # 22/12: o que ocupa o disco (só nome de pasta da casa e GB)
                out["disco"].update(_disco.por_pasta(cfg))
        except OSError:
            out["disco"] = None
        out["trabalho"] = _trabalho_agora(cfg)                # 09/12: o que o worker está fazendo agora e quantos na fila
        try:                                                # 21/12: processos + threads do contêiner contra o teto (1000 em produção)
            from motor.etapas.montagem.comum import ler_cgroup
            cg = ler_cgroup() or {}
            out["tarefas"] = {"agora": cg.get("pids"), "pico": cg.get("pids_peak"), "teto": cg.get("pids_max")}
            out["memoria_mb"] = {k: round(v / 1e6) for k, v in (("processos", cg.get("mem_sem_cache")), ("cache_de_arquivo", cg.get("mem_cache")),
                                                                ("teto", cg.get("mem_max"))) if v is not None}   # 29/12
        except Exception:  # noqa: BLE001
            pass
        from motor import entregas_r2 as _ent
        out["entregas"] = _ent.estado_saude(cfg, provar=entregas)    # ?entregas=1 prova a permissão do token (list MaxKeys=1)
        try:                                                # 09/12: aviso no celular (Web Push); só lê o disco, nunca gera chave
            from motor import avisos_push as _av
            out["avisos"] = {"ligado": _av.disponivel(), "assinaturas": _av.contar(cfg),
                             **({"motivo": m} if (m := _av.motivo_desligado()) else {})}
        except Exception:  # noqa: BLE001
            out["avisos"] = {"ligado": False, "assinaturas": 0}
        from motor.etapas import espelho as _esp
        if _esp.ligado():
            out["espelho"] = {"ligado": True, "teto_gb": round(_esp.teto_bytes() / (1 << 30), 1)}
        return out

    if os.environ.get("EDITOR_BACKUP_AGENDAR") == "1":            # só no servidor (iniciar.sh); testes e aceites não agendam
        from motor import backup as _backup_ag
        _backup_ag.agendar(cfg)
        from motor import novidades as _nov                    # 03/12: aba Atualizações, pesquisa semanal com o Gemini
        _nov.agendar(cfg)
    # 16/12 (onda 8): editavel (projeto para Premiere/Resolve), ferramentas (painel do roteador e fila de geração) e acervo
    # (por família) entram atrás do MESMO token (a dependência `autorizado` vale para o app inteiro)
    for nome in ("projetos", "direcao", "versoes", "referencias", "backup", "gastos", "biblioteca", "cliente", "conversa",
                 "refazer", "apagar", "memoria", "marcas", "envio_r2", "avisos", "editavel", "ferramentas", "acervo", "bancos",
                 "mudancas"):               # 23/12: as telas do lápis (mudar o filme pronto, o roteiro e a fita)
        try:
            mod = importlib.import_module(f"motor.api.{nome}")
        except ModuleNotFoundError as e:
            if e.name != f"motor.api.{nome}":
                raise
            continue
        app.include_router(mod.rotas, prefix="/v1")
    return app
