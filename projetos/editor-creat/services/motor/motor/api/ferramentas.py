"""Leitura para a tela (16/12, onda 8): o painel das ferramentas e a fila de geração. Só GET; nada aqui gera, gasta ou muda.

Por quê (ordens do dono, 16/12: "é para você usar tudo" e "o cérebro sempre busca uma ferramenta que entregue um nível de
qualidade diferenciado... de forma que a gente não tenha que gastar"): o roteador (motor/ferramentas_registro.py) e a fila
(motor/ferramentas/fila_geracao.py) só respondiam por comando. A tela precisa mostrar o que o editor escolheu em cada função e
por quê, quanto custou no mês, o teto por versão e os pedidos que esperam uma ferramenta de fora do servidor.

GET /v1/ferramentas?mes=AAAA-MM          -> {funcoes[], gasto_mes{}, teto{}, sugestoes[]}
GET /v1/geracao/fila?estado=&projeto=&limite=  -> {pedidos[], contagem{}, custo{}, teto{}}
GET /v1/projetos/{pid}/geracao?estado=&limite= -> o mesmo, só deste projeto (404 se o projeto não existe)

Regras:
- mesmas funções que já existem (ferramentas_registro.escolher, ler_usos, ler_sugestoes, teto_versao; fila_geracao.listar), sem
  mudar esses arquivos. Peça ausente (registro ilegível, função que ainda não existe nesta versão do motor) nunca vira 500: o
  bloco vem vazio com `erro` curto;
- nada de caminho do servidor, chave do armazenamento ou valor de variável nas frases (`_tela.sem_caminho`); o pedido da fila
  diz `tem_arquivo`, nunca onde o arquivo está;
- número de versão só de versão que a tela mostra (`_tela.Visiveis`): pedido ou uso de tentativa interna sai com `versao`
  vazio e o número em `versao_tecnica` (a engenharia continua sabendo), e as frases saem sem o "V8";
- o painel roda `escolher` em cada função com os MESMOS parâmetros que `ferramentas_registro.no_fluxo` usa (roteador ligado
  ou não, pagas ligadas ou não, teto da versão), em modo só leitura: não registra sugestão, não grava pedido, não confere
  saldo pela rede (só o saldo já guardado pelo fluxo, `_SALDOS`, enquanto vale). Antes chamava `painel(cfg)` sem saldo nem
  orçamento: API paga aparecia sempre "saldo não conferido" e o `vai` podia divergir do fluxo. O resultado vale
  PAINEL_VALE_S no processo.
"""
from __future__ import annotations

import re
import threading
import time
from contextlib import contextmanager
from typing import Optional

from fastapi import APIRouter, HTTPException

from motor import banco, config
from motor.api._tela import ID, Visiveis, sem_caminho

rotas = APIRouter(tags=["ferramentas"])
ESTADOS = ("aberto", "concluido", "cancelado")
PAINEL_VALE_S = 30.0
_PAINEL: dict = {}
_TRAVA = threading.Lock()
CAMPOS_PEDIDO = ("id", "estado", "funcao", "ferramenta", "ferramenta_nome", "plataforma", "tipo", "projeto", "prompt", "formato",
                 "onde_entra", "prazo", "criado_em", "concluido_em", "cancelado_em", "custo_estimado_usd", "custo_usd", "teto_usd",
                 "dentro_do_teto", "preco_a_conferir", "acervo_id", "como_atender")
TEXTOS_PEDIDO = ("seguiu_com", "porque", "nota", "motivo")


@contextmanager
def _ctx():
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        from motor.provedores import armazenamento_de
        yield cfg, con, armazenamento_de(cfg)
    finally:
        con.close()


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def teto() -> dict:
    """O teto de gasto com ferramenta paga por versão e se alguma paga pode rodar sozinha (padrão do motor: não)."""
    from motor import ferramentas_registro as R
    out = {"por_versao_usd": None, "pagas_ligadas": False, "roteador_ligado": True}
    try:
        if callable(getattr(R, "teto_versao", None)):
            out["por_versao_usd"] = round(float(R.teto_versao()), 4)
        if callable(getattr(R, "pagas_ligadas", None)):
            out["pagas_ligadas"] = bool(R.pagas_ligadas())
        if callable(getattr(R, "ligado", None)):
            out["roteador_ligado"] = bool(R.ligado())
    except Exception:  # noqa: BLE001 - sem o teto, a tela mostra "sem teto definido"; nunca derruba a rota
        pass
    return out


# ---------------------------------------------------------------- painel das ferramentas
SEM_SALDO_EM_CACHE = "saldo conferido só na hora de gastar"


def saldo_em_cache(servico: str) -> dict:
    """`saldo_fn` do painel: o saldo que o FLUXO já conferiu e ainda vale (`ferramentas_registro._SALDOS`); nunca faz rede."""
    from motor import ferramentas_registro as R
    ant = (getattr(R, "_SALDOS", None) or {}).get(servico)
    vale = float(getattr(R, "SALDO_VALE_S", 300.0))
    if ant and time.time() - ant[0] < vale and isinstance(ant[1], dict):
        return ant[1]
    return {"saldo_usd": None, "erro": SEM_SALDO_EM_CACHE}


def escolha_do_fluxo(cfg, funcao: str, *, saldo_fn=None, disponivel_fn=None) -> dict:
    """A escolha que `no_fluxo` faria AGORA para a função (sem projeto: o teto inteiro da versão cabe), em modo só leitura.
    Mesmas regras: roteador desligado = cada ponto usa o padrão dele (nada escolhido aqui); sem o "pode" das pagas na variável,
    nenhuma paga entra; com ele, o saldo (só o guardado) e o teto da versão decidem."""
    from motor import ferramentas_registro as R
    if callable(getattr(R, "ligado", None)) and not R.ligado():
        return {"funcao": funcao, "id": None, "fila": False, "porque": "roteador desligado: cada ponto do filme usa a ferramenta de sempre",
                "avisos": [], "saldo_conferido": None, "teto": None}
    orc, sfn, teto_v = None, None, None
    if callable(getattr(R, "pagas_ligadas", None)) and R.pagas_ligadas():
        sfn = saldo_fn or saldo_em_cache
        tv = float(R.teto_versao())
        teto_v = {"teto_usd": tv, "gasto_usd": 0.0, "cabe_usd": tv}
        orc = tv
    e = R.escolher(funcao, 0.0, cfg=cfg, disponivel_fn=disponivel_fn, saldo_fn=sfn, orcamento_usd=orc)
    e["teto"] = teto_v
    return e


def linhas_do_fluxo(cfg) -> list[dict]:
    """Uma linha por função, como `ferramentas_registro.painel`, mas com a escolha do fluxo (`escolha_do_fluxo`)."""
    from motor import ferramentas_registro as R
    reg = R.carregar()
    out = []
    for fn in R.funcoes(reg):
        e = escolha_do_fluxo(cfg, fn)
        out.append({"funcao": fn, "nome": reg["funcoes"][fn].get("nome"), "vai": e.get("id"), "fila": bool(e.get("fila")),
                    "porque": e.get("porque"), "avisos": list(e.get("avisos") or []), "saldo_conferido": e.get("saldo_conferido"),
                    "preco_a_conferir": bool(e.get("preco_a_conferir"))})
    return out


def _chave_painel(cfg) -> tuple:
    """O painel guardado só vale para o mesmo disco e as mesmas variáveis que mudam a escolha do fluxo."""
    import os
    return (str(getattr(cfg, "dados", "")), os.environ.get("EDITOR_ROTEADOR", ""), os.environ.get("EDITOR_FERRAMENTAS_PAGAS", ""),
            os.environ.get("EDITOR_FERRAMENTAS_TETO_USD", ""), os.environ.get("EDITOR_FERRAMENTAS_DESLIGADAS", ""))


def _painel(cfg) -> tuple[list[dict], str | None]:
    """(linhas do roteador por função, erro). Guardado por PAINEL_VALE_S (a escolha olha o disco em cada ferramenta)."""
    agora = time.monotonic()
    chave = _chave_painel(cfg)
    with _TRAVA:
        ant = _PAINEL.get("v")
        if ant and agora - ant[0] < PAINEL_VALE_S and ant[1] == chave:
            return ant[2], None
    try:
        linhas = linhas_do_fluxo(cfg)
    except Exception as e:  # noqa: BLE001 - registro ilegível: a tela diz que o painel não respondeu
        return [], f"o painel das ferramentas não respondeu ({type(e).__name__})"
    with _TRAVA:
        _PAINEL["v"] = (agora, chave, linhas)
    return linhas, None


def _ferramenta(R, fid) -> dict:
    try:
        ach = R.achar(fid) if fid else None
    except Exception:  # noqa: BLE001
        ach = None
    return ach[1] if ach else {}


def _linha_funcao(R, ln: dict) -> dict:
    f = _ferramenta(R, ln.get("vai"))
    tipo = f.get("tipo")
    return {"funcao": ln.get("funcao"), "nome": ln.get("nome") or ln.get("funcao"), "vai": ln.get("vai"),
            "vai_nome": f.get("nome") or ln.get("vai"), "tipo": tipo, "tipo_nome": getattr(R, "NOME_TIPO", {}).get(tipo),
            "nota": _num(f.get("qualidade")), "medida": bool(f.get("medida")) if f else None,
            "custo_usd": _num(f.get("custo_usd")), "custo_unidade": f.get("custo_unidade"),
            "fila": bool(ln.get("fila")), "porque": sem_caminho(ln.get("porque")),
            "avisos": [sem_caminho(str(a)) for a in (ln.get("avisos") or [])][:6],
            "usos_mes": 0, "gasto_mes_usd": 0.0, "ultimo_uso": None}


def _uso_publico(R, vis: Visiveis, u: dict) -> dict:
    pid = u.get("projeto")
    v = vis.versao(pid, u.get("versao"))
    out = {"quando": u.get("quando"), "funcao": u.get("funcao"), "ferramenta": u.get("ferramenta"),
           "ferramenta_nome": _ferramenta(R, u.get("ferramenta")).get("nome") or u.get("ferramenta"),
           "projeto": pid if vis.nome(pid) else None, "projeto_nome": vis.nome(pid), "versao": v, "rotulo": vis.rotulo(pid, v),
           "custo_usd": round(float(_num(u.get("custo_usd")) or 0.0), 5), "estimado": bool(u.get("estimado")),
           "porque": vis.texto(pid, u.get("porque")), "detalhe": vis.texto(pid, u.get("detalhe"))}
    if u.get("versao") and v is None:
        out["versao_tecnica"] = u.get("versao")
    return out


@rotas.get("/ferramentas")
def painel(mes: Optional[str] = None):
    """O que o roteador escolhe AGORA em cada função e por quê, o que cada função usou e gastou no mês, o teto por versão e as
    sugestões de ferramenta do dono (conector ou app do PC) que o servidor não chama sozinho."""
    if mes is not None and not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes):
        raise HTTPException(422, "mês no formato AAAA-MM")
    from motor import ferramentas_registro as R
    mes = mes or time.strftime("%Y-%m", time.gmtime())
    with _ctx() as (cfg, con, _arm):
        vis = Visiveis(con)
        linhas, erro = _painel(cfg)
        funcoes = [_linha_funcao(R, ln) for ln in linhas]
        por_funcao = {f["funcao"]: f for f in funcoes}
        try:
            usos = [u for u in R.ler_usos(cfg, mes) if isinstance(u, dict)]
        except Exception:  # noqa: BLE001 - livro ilegível: o painel vem sem o gasto, com o aviso
            usos, erro = [], erro or "o livro de usos das ferramentas não pôde ser lido"
        por_ferr: dict[str, dict] = {}
        total = estimado = 0.0
        for u in sorted(usos, key=lambda x: str(x.get("quando") or "")):
            custo = float(_num(u.get("custo_usd")) or 0.0)
            total += custo
            estimado += custo if u.get("estimado") else 0.0
            k = str(u.get("ferramenta") or "?")
            acc = por_ferr.setdefault(k, {"id": k, "nome": _ferramenta(R, k).get("nome") or k, "funcao": u.get("funcao"), "usos": 0, "custo_usd": 0.0})
            acc["usos"] += 1
            acc["custo_usd"] = round(acc["custo_usd"] + custo, 5)
            f = por_funcao.get(u.get("funcao"))
            if f is not None:
                f["usos_mes"] += 1
                f["gasto_mes_usd"] = round(f["gasto_mes_usd"] + custo, 5)
                f["ultimo_uso"] = _uso_publico(R, vis, u)
        sugestoes = []
        try:
            lidas = R.ler_sugestoes(cfg) if callable(getattr(R, "ler_sugestoes", None)) else []
        except Exception:  # noqa: BLE001
            lidas = []
        for s in [x for x in lidas if isinstance(x, dict)][-30:][::-1]:
            pid = s.get("projeto")
            sugestoes.append({"quando": s.get("quando"), "funcao": s.get("funcao"), "ferramenta": s.get("ferramenta"), "nome": s.get("nome"),
                              "plataforma": s.get("plataforma"), "tipo": s.get("tipo"), "projeto": pid if vis.nome(pid) else None,
                              "projeto_nome": vis.nome(pid), "versao": vis.versao(pid, s.get("versao")),
                              "frase": vis.texto(pid, s.get("frase")), "pedido": vis.frase(pid, s.get("pedido"))})
        ultimos = [_uso_publico(R, vis, u) for u in sorted(usos, key=lambda x: str(x.get("quando") or ""), reverse=True)[:30]]
        return {"mes": mes, "funcoes": funcoes,
                "gasto_mes": {"mes": mes, "total_usd": round(total, 4), "estimado_usd": round(estimado, 4), "usos": len(usos),
                              "por_ferramenta": sorted(por_ferr.values(), key=lambda x: (-x["custo_usd"], -x["usos"], x["id"])),
                              "ultimos": ultimos},
                "teto": teto(), "sugestoes": sugestoes, **({"erro": erro} if erro else {})}


# ---------------------------------------------------------------- fila de geração
def _pedido_publico(vis: Visiveis, p: dict, agora: str) -> dict:
    pid = p.get("projeto")
    out = {k: p.get(k) for k in CAMPOS_PEDIDO}
    out["projeto"] = pid if vis.nome(pid) else None
    out["projeto_nome"] = vis.nome(pid)
    tecnica = p.get("versao_tecnica") or p.get("versao")
    out["versao"] = vis.versao(pid, p.get("versao"))                 # só a versão que a tela mostra
    out["rotulo"] = vis.rotulo(pid, out["versao"])                   # 17/12 (onda 10): o número que o dono vê ("V20")
    if tecnica and out["versao"] is None:
        out["versao_tecnica"] = tecnica
    for k in TEXTOS_PEDIDO:
        out[k] = vis.texto(pid, p.get(k))
    out["prompt"] = vis.frase(pid, p.get("prompt"))
    out["como_atender"] = sem_caminho(p.get("como_atender"))
    out["tem_arquivo"] = bool(p.get("arquivo"))                       # onde o arquivo mora no servidor nunca sai
    out["vencido"] = bool(p.get("estado") == "aberto" and p.get("prazo") and str(p["prazo"]) < agora)
    for k in ("custo_estimado_usd", "custo_usd", "teto_usd"):
        out[k] = _num(out.get(k))
    return out


def _fila(estado: Optional[str], projeto: Optional[str], limite: int) -> dict:
    if estado is not None and estado not in ESTADOS + ("todos",):
        raise HTTPException(422, f"estado deve ser um de {', '.join(ESTADOS)} ou todos")
    if projeto is not None and not ID.match(projeto):
        raise HTTPException(422, "identificador inválido")
    limite = max(1, min(200, limite))
    from motor.ferramentas import fila_geracao as FG
    agora = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _ctx() as (cfg, con, arm):
        if projeto is not None and con.execute("SELECT 1 FROM projetos WHERE id=?", (projeto,)).fetchone() is None:
            raise HTTPException(404, "projeto não encontrado")
        erro = None
        try:
            todos = FG.listar(arm, estado=None, projeto=projeto) if arm is not None else []
        except Exception as e:  # noqa: BLE001 - fila ilegível: a tela diz que não respondeu, sem derrubar
            todos, erro = [], f"a fila de geração não respondeu ({type(e).__name__})"
        vis = Visiveis(con)
        contagem = {e: sum(1 for p in todos if p.get("estado") == e) for e in ESTADOS}
        abertos = [p for p in todos if p.get("estado") == "aberto"]
        custo = {"estimado_abertos_usd": round(sum(_num(p.get("custo_estimado_usd")) or 0.0 for p in abertos), 4),
                 "gasto_concluidos_usd": round(sum(_num(p.get("custo_usd")) or 0.0 for p in todos if p.get("estado") == "concluido"), 4),
                 "preco_a_conferir": sum(1 for p in abertos if _num(p.get("custo_estimado_usd")) is None),
                 "fora_do_teto": sum(1 for p in abertos if p.get("dentro_do_teto") is False)}
        quais = todos if estado == "todos" else [p for p in todos if p.get("estado") == (estado or "aberto")]
        # abertos pelo prazo (o que vence primeiro em cima); os fechados, do mais recente para o mais antigo
        quais = sorted(quais, key=lambda p: str(p.get("concluido_em") or p.get("cancelado_em") or ""), reverse=True) \
            if (estado or "aberto") in ("concluido", "cancelado") else quais
        return {"estado": estado or "aberto", "projeto": projeto, "pedidos": [_pedido_publico(vis, p, agora) for p in quais[:limite]],
                "total": len(quais), "contagem": contagem, "custo": custo, "teto": teto(), **({"erro": erro} if erro else {})}


@rotas.get("/geracao/fila")
def fila(estado: Optional[str] = None, projeto: Optional[str] = None, limite: int = 50):
    """Os pedidos de geração de todos os projetos (padrão: os abertos). `estado`: aberto, concluido, cancelado ou todos."""
    return _fila(estado, projeto, limite)


@rotas.get("/projetos/{pid}/geracao")
def fila_do_projeto(pid: str, estado: Optional[str] = None, limite: int = 50):
    """A fila de geração deste projeto (o caminho já passa pelo proxy do site, como as outras rotas de projeto)."""
    if not ID.match(pid):
        raise HTTPException(422, "identificador inválido")
    return _fila(estado, pid, limite)
