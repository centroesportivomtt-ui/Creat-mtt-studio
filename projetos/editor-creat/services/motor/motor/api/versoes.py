"""Rotas da frente C: versões do projeto (link, QA resumido, capa, entrega) e publicação pelo provedor.

GET  /v1/projetos/{pid}/versoes                 -> versões com estado, link, capa, QA (aprovado + falhas) e tempos da montagem;
                                                09/12: cada versão traz `origem` {de, pedido, cerebro, modelo, quem, mudancas}
                                                e `comparar_video` (o filme dela para o "Comparar com a V5" na tela)
GET|HEAD /v1/projetos/{pid}/versoes/{v}/comparar/video -> o filme de uma versão entregue ou reprovada (pelo dono ou pela
                                                conferência), só para assistir na tela do projeto, como a segurada
POST /v1/projetos/{pid}/versoes/{v}/publicar    {rede, quando?} -> só versão entregue e aprovada pelo QA
POST /v1/projetos/{pid}/versoes/{v}/aprovar     {nota?, cliente?} -> o dono aprova a versão entregue; vira caso de referência da
                                                casa e (com as entregas no Cloudflare ligadas) vai para a página de entregas;
                                                09/12: o master 4K (2160x3840) entra na fila; aprovar de novo = tentar de novo.
                                                A lista das versões traz `master_4k` {estado, link, motivo, frase} na aprovada
POST /v1/projetos/{pid}/versoes/{v}/entregas    {cliente?} -> "Tentar agora" (só versão aprovada)
GET  /v1/entregas/clientes?projeto=<pid>        -> clientes para escolher antes de aprovar + o sugerido para o projeto
GET  /v1/projetos/{pid}/versoes/{v}/segurada    -> versão segurada pela conferência: motivos em frase do dono + endereço do vídeo
GET|HEAD /v1/projetos/{pid}/versoes/{v}/segurada/video -> o filme segurado, só para assistir na tela (onda 4, D50)

16/12 (onda 7, ordem do dono: "sai a versão e depois olham os quadros para ver o defeito... um dos piores erros"): tentativa
interna (projetos.dados["internas"], ou estado 'tentativa_reprovada') não aparece na lista, não toca como segurada e não compara:
a tela só mostra versão que passou em tudo que bloqueia. O histórico técnico das tentativas fica em projetos.dados["tentativas"]
e em saidas/<p>/<v>/portao.json|qa.json, para a engenharia. Versão reprovada antiga (de antes da onda 7) continua como estava.

Regra do dono: versão não entregue nunca sai do editor: não baixa, não tem link e não vai para o cliente. A segurada pela
conferência pode ser assistida só aqui, na tela do projeto, marcada como não entregue. Por isso a rota da segurada responde só
com a sessão do site (o proxy exige), só para `reprovada_qa`, com `no-store` e `inline`, e nunca redireciona para o R2
(`/v1/arquivos/...final.mp4` continua 403 para ela).
"""
from __future__ import annotations

import json
import pathlib
import re
from contextlib import contextmanager
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from motor import banco, config, entregas_r2

rotas = APIRouter(tags=["versoes"])
ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ESTADO_TENTATIVA = "tentativa_reprovada"      # 16/12 (onda 7): tentativa interna que o portão ou a conferência segurou e foi superada
NAO_MOSTRA = "esta versão é uma tentativa interna do editor: não é mostrada (só versão que passou em tudo que bloqueia aparece)"


def interna(dados_p: dict | None, versao: str, estado: str | None = None) -> bool:
    """16/12 (onda 7): a versão é tentativa interna (ainda não passou em tudo que bloqueia) e não vai para a tela."""
    return estado == ESTADO_TENTATIVA or versao in ((dados_p or {}).get("internas") or [])


def _dados_projeto(con, pid: str) -> dict:
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()
    try:
        return json.loads((r["dados"] if r else None) or "{}")
    except ValueError:
        return {}


@contextmanager
def _ctx():
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        from motor.provedores import armazenamento_de
        yield cfg, con, armazenamento_de(cfg)
    finally:
        con.close()


def _ler(arm, chave: str):
    try:
        if arm is not None and arm.existe(chave):
            return json.loads(pathlib.Path(arm.caminho_local(chave)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return None


def _valida(pid: str, v: str | None = None):
    if not ID.match(pid) or (v is not None and not ID.match(v)):
        raise HTTPException(422, "identificador inválido")


@rotas.get("/projetos/{pid}/versoes")
def listar(pid: str):
    _valida(pid)
    with _ctx() as (cfg, con, arm):
        if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
            raise HTTPException(404, "projeto não encontrado")
        out = []
        dados_p = json.loads(con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"] or "{}")
        ent_r2 = (dados_p.get("entregas") or {}) if entregas_r2.ligado() else {}
        linhas = [dict(r) for r in con.execute("SELECT * FROM versoes WHERE projeto=? ORDER BY criado", (pid,))]
        numeros = banco.numeros_mostrados(dados_p, linhas)      # 17/12 (onda 10): V1, V2... sem buraco, só das que o dono viu
        internas_ids = {d["id"] for d in linhas if interna(dados_p, d["id"], d.get("estado"))}
        for d in linhas:
            if interna(dados_p, d["id"], d.get("estado")):
                continue                     # 16/12 (onda 7): tentativa interna não vai para a tela
            d["numero_mostrado"], d["rotulo"] = numeros.get(d["id"]), banco.rotulo(numeros, d["id"])
            base = f"saidas/{pid}/{d['id']}"
            qa = _ler(arm, f"{base}/qa.json")
            ent = _ler(arm, f"{base}/entrega.json")
            mont = _ler(arm, f"{base}/montagem.json")
            d["qa_resumo"] = None if qa is None else {
                "aprovado": qa["aprovado"], "tempo_s": qa.get("tempo_s"),
                "falhas": [{"id": c["id"], "detalhe": c.get("detalhe", "")} for c in qa["checagens"] if not c["ok"] and c["bloqueia"]],
                "avisos": [{"id": c["id"], "detalhe": c.get("detalhe", "")} for c in qa["checagens"] if not c["ok"] and not c["bloqueia"]]}
            entregue = d["estado"] == "entregue"
            # segurada pela conferência: dá para ASSISTIR na tela do projeto (rota própria), nunca baixar nem ter link
            d["segurada"] = d["estado"] == "reprovada_qa" and arm is not None and arm.existe(f"{base}/final.mp4")
            if not entregue:         # versão não entregue não tem link nem vídeo para o site: não baixa, não vai para o cliente
                d["video"] = None
            d["link"] = (d.get("link") or (arm.url(f"{base}/final.mp4") if arm is not None and arm.existe(f"{base}/final.mp4") else None)) if entregue else None
            d["capa"] = arm.url(f"{base}/capa.jpg") if arm is not None and arm.existe(f"{base}/capa.jpg") else None
            d["legenda_post"] = ent.get("legenda_post") if ent else None
            d["tempos_montagem"] = mont.get("tempos") if mont else None
            if d["id"] in ent_r2:          # só com as entregas no Cloudflare ligadas (sem as variáveis, o campo não existe)
                d["entregas"] = _entregas_publico(ent_r2[d["id"]])
            d["master_4k"] = _master_4k(con, arm, pid, d, dados_p)      # 09/12: master 4K da versão aprovada (None nas outras)
            d["comparar_video"] = (f"/v1/projetos/{pid}/versoes/{d['id']}/comparar/video"
                                   if d["estado"] in COMPARAVEIS and getattr(arm, "nome", "") == "local" and arm.existe(f"{base}/final.mp4")
                                   else None)
            out.append(d)
        _origens(arm, pid, out, _linhagem(con, pid, out))
        for d in out:                        # 16/12 (onda 7): "veio da V8" não aponta para uma tentativa interna que a tela não mostra
            o = d.get("origem") if isinstance(d.get("origem"), dict) else None
            if o and o.get("de") and interna(dados_p, str(o["de"])):
                o["de"], o["depois_de_tentativas_internas"] = None, True
            if o:                            # 17/12 (onda 10): "veio da V19" no número que o dono vê; `de` continua técnico
                if o.get("de"):
                    o["de_rotulo"] = banco.rotulo(numeros, o["de"])
                if isinstance(o.get("mudancas"), list):
                    o["mudancas"] = [banco.para_o_dono(x, internas_ids, numeros) for x in o["mudancas"]]
        return {"projeto": pid, "versoes": out}


# ---------------- 09/12: master 4K (motor/etapas/montagem/master.py)
FRASE_MASTER = {"na_fila": "Na fila: sai depois do que está montando agora.", "renderizando": "Renderizando em 2160x3840.",
                "pronto": "Pronto para baixar.", "recusado": None, "erro": None, "nao_pedido": "Aprove a versão de novo para pedir."}


def _master_4k(con, arm, pid: str, d: dict, dados_p: dict) -> dict | None:
    """{estado, link, motivo, frase, w, h, tamanho_mb, subidas}. O estado vem do job da fila (na_fila, renderizando) e, no
    fim, do que a etapa gravou em projetos.dados.master_4k (pronto, recusado, erro). Link só com o arquivo no armazenamento e
    a versão entregue e aprovada. Versão que nunca foi aprovada nem teve master: None."""
    v = d["id"]
    reg = (dados_p.get("master_4k") or {}).get(v) or {}
    aprovada = v in (dados_p.get("aprovadas") or {})
    job = con.execute("SELECT estado, tentativas, max_tentativas FROM jobs WHERE etapa='master' AND projeto=? AND alvo=?",
                      (pid, v)).fetchone()
    if not aprovada and not reg and job is None:
        return None
    chave = f"saidas/{pid}/{v}/master_4k.mp4"
    tem = arm is not None and arm.existe(chave)
    je = job["estado"] if job is not None else None
    if je == "pendente":
        estado = "na_fila"
    elif je == "rodando":
        estado = "renderizando"
    elif tem and reg.get("estado") in (None, "pronto"):
        estado = "pronto"
    elif je == "falhou":
        estado = "recusado" if reg.get("estado") == "recusado" else "erro"
    elif reg.get("estado") in ("recusado", "erro") and not tem:
        estado = reg["estado"]
    elif tem:
        estado = "pronto"
    else:
        estado = "nao_pedido"
    pode_baixar = estado == "pronto" and d.get("estado") == "entregue" and aprovada
    motivo = reg.get("motivo") if estado in ("recusado", "erro", "na_fila") else None
    out = {"estado": estado, "link": arm.url(chave) if pode_baixar else None, "motivo": motivo,
           "frase": motivo if estado in ("recusado", "erro") else FRASE_MASTER.get(estado),
           "tentando_de_novo": bool(estado == "na_fila" and job is not None and int(job["tentativas"] or 0) > 0)}
    if estado == "pronto":
        out.update({k: reg.get(k) for k in ("w", "h", "tamanho_mb", "subidas") if reg.get(k) is not None})
    return out


# ---------------- 09/12: de onde veio cada versão e o que mudou ("não sei se o vídeo foi mesmo corrigido") ----------------
_CACHE: dict[tuple, dict] = {}         # (chave, mtime, tamanho) -> o pedaço leve do EDL/uso: o EDL de uma versão não muda depois de gravado
_CACHE_MAX = 4000
NOMES_CEREBRO = {"gemini": "Gemini", "anthropic": "Claude", "sessao": "Claude", "fixture": "Cérebro de teste", "fixture-edl": "EDL de teste"}
SELO_SEM_MODELO = {"conserto_local": "Conserto rápido, sem custo", "reencaixe": "Mesma direção, encaixada de novo, sem custo", "direcao_manual": "Direção escrita à mão, sem custo",
                   "sem_cerebro": "Troca de música, sem custo", "ajuste_direto": "Ajuste direto, sem nova direção"}


def _leve(arm, chave: str, fazer):
    """Lê o JSON uma vez por processo (enquanto o arquivo não muda) e guarda só o que `fazer(json)` devolve."""
    if arm is None:
        return None
    try:
        if not arm.existe(chave):
            return None
        caminho = pathlib.Path(arm.caminho_local(chave))
        st = caminho.stat()
        k = (chave, st.st_mtime_ns, st.st_size)
        if k not in _CACHE:
            if len(_CACHE) >= _CACHE_MAX:
                _CACHE.clear()
            _CACHE[k] = fazer(json.loads(caminho.read_text(encoding="utf-8")))
        return _CACHE[k]
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _do_edl(edl: dict) -> dict:
    from motor.etapas import diferenca
    o = edl.get("origem") if isinstance(edl.get("origem"), dict) else {}
    cl = o.get("conserto_local") if isinstance(o.get("conserto_local"), dict) else {}
    local = o.get("cerebro") == "conserto_local"            # o conserto copia o EDL anterior: o "de" e o pedido dele não valem aqui
    return {"resumo": diferenca.resumir(edl),
            "origem": {"de": (cl.get("de") if local else None) or o.get("de") or cl.get("de") or o.get("trocou_trilha_de"),
                       "tem_de": "de" in o or bool(cl.get("de")),
                       "pedido": None if local else o.get("pedido"), "cerebro": o.get("cerebro"), "modelo": o.get("modelo"),
                       "feitos": [str(x) for x in (cl.get("feitos") or (o.get("mudancas") if o.get("direto") else None) or [])][:30],
                       "direto": bool(o.get("direto")), "resumo_direto": str(o.get("resumo") or "")[:500] if o.get("direto") else ""}}


def _do_uso(uso: dict) -> dict:
    chamadas = [c for c in (uso.get("chamadas") or []) if isinstance(c, dict)]
    diretor = next((c for c in chamadas if c.get("chamada") != "critico" and c.get("modelo")), None) \
        or next((c for c in chamadas if c.get("modelo")), None)
    return {"cerebro": uso.get("cerebro"), "modelo": (diretor or {}).get("modelo")}


def nome_modelo(modelo: str | None) -> str | None:
    """"gemini-4-carbon" -> "Gemini 4 Carbon"; "claude-opus-5-5" -> "Claude Opus 5.5" (o nome da tela Sistema quando existe)."""
    if not modelo or not isinstance(modelo, str):
        return None
    from motor.cerebro import escolha
    conhecido = escolha.MODELOS_GEMINI.get(modelo) or escolha.MODELOS_CLAUDE.get(modelo)
    if modelo and conhecido:
        return conhecido.split(" (")[0].strip()
    partes, out = [p for p in re.split(r"[-_]", modelo) if p], []
    for p in partes:
        if out and re.fullmatch(r"[0-9]+", p) and re.fullmatch(r"[0-9.]+", out[-1]):
            out[-1] += "." + p
        else:
            out.append(p if re.fullmatch(r"[0-9.]+", p) else p.capitalize())
    return " ".join(out)[:40] or None


def selo(cerebro: str | None, modelo: str | None) -> str | None:
    if cerebro in SELO_SEM_MODELO:
        return SELO_SEM_MODELO[cerebro]
    nome = nome_modelo(modelo) if cerebro not in ("fixture", "fixture-edl") else None
    nome = nome or NOMES_CEREBRO.get(cerebro or "") or (cerebro or None)
    return f"{nome} dirigiu" if nome else None


NOME_CHECAGEM = {"frase_repetida": "frase repetida no áudio", "lufs": "volume", "true_peak": "pico de áudio", "zona_segura": "texto fora da zona segura",
                 "legenda_x_fala": "legenda fora da fala", "fala_cortada": "fala cortada", "quadros_pretos": "quadro preto",
                 "sincronia": "som fora de sincronia", "logo_100": "logo", "olho_ia": "olho de IA", "voz_externa": "voz de fora",
                 "sons_reais": "efeito sonoro com voz", "cobertura_sintonia": "imagem fora da fala", "duracao": "duração",
                 "legenda_sobre_rosto": "legenda sobre o rosto", "cor_medida": "cor", "tom_sala_sem_voz": "tom de sala",
                 "estab_borda": "borda ou ondulação na estabilização", "voz_natural": "fundo da voz irregular",
                 "legenda_contraste": "legenda com pouco contraste", "logo_animada": "logo parada",
                 # 15/12 (onda 3): as 4 conferências novas
                 "pedido_atendido": "pedido do dono não atendido", "retencao": "ar morto", "variedade": "repetição dos últimos filmes",
                 "taxa_fala": "fala acelerada sem decisão"}


def _num(v) -> int:
    m = re.fullmatch(r"v([0-9]{1,4})", str(v or ""))
    return int(m.group(1)) if m else -1


RE_MODELO_CEREBRO = re.compile(r"^(gemini|claude|gpt|o[0-9])", re.I)


def _linhagem(con, pid: str, versoes: list[dict]) -> dict:
    """09/12: de onde veio cada versão antiga (sem origem.de no EDL), pela ordem exata dos fatos do banco: a primeira versão
    criada depois de um ajuste do dono (evento "Versão vN reprovada") ou de uma reprovação da conferência (qa_reprovado de vN)
    responde a ele. Devolve {versao: {"de": vN, "pedido": texto do dono ou None}}."""
    try:
        marcos = []
        for r in con.execute("SELECT ts, tipo, alvo, mensagem, dados FROM eventos WHERE projeto=? AND (tipo='qa_reprovado' OR "
                             "(tipo='estado' AND mensagem LIKE 'Versão v%reprovada%')) ORDER BY id", (pid,)):
            m = re.match(r"Versão (v\d+) reprovada", r["mensagem"] or "") if r["tipo"] == "estado" else None
            v = m.group(1) if m else (r["alvo"] if r["tipo"] == "qa_reprovado" else None)
            if v:
                falhas = []
                if r["tipo"] == "qa_reprovado":
                    try:
                        falhas = [str(c.get("id")) for c in (json.loads(r["dados"] or "{}").get("checagens") or []) if not c.get("ok", True)]
                    except (ValueError, AttributeError):
                        falhas = []
                marcos.append((str(r["ts"]), v, r["tipo"] == "estado", falhas))
        motivo = {d["id"]: d.get("reprovacao") for d in versoes}
        out: dict = {}
        criadas = sorted(((str(d.get("criado") or ""), d["id"]) for d in versoes))
        usados: set = set()
        for c, vid in criadas:
            # 09/12 (revisão): cada VERSÃO escolhe o seu marco (antes cada marco pegava a próxima versão livre e, com dois marcos
            # da mesma versão, conferência às 10:00 e dono às 10:05, o pedido do dono caía na versão seguinte à certa).
            # O marco é o mais recente com ts <= criação (">=": o conserto rápido cria a versão no MESMO segundo da reprovação)
            # e de versão de número menor; no empate de segundo, o do dono vence o da conferência.
            cand = [(ts, dono, i) for i, (ts, v, dono, _f) in enumerate(marcos)
                    if i not in usados and ts <= c and _num(v) < _num(vid)]
            if not cand:
                continue
            _ts, dono, i = max(cand)
            usados.add(i)
            v, falhas = marcos[i][1], marcos[i][3]
            out[vid] = {"de": v, "pedido": motivo.get(v) if dono else None, "conferencia": falhas}
        return out
    except Exception:  # noqa: BLE001 - a linhagem é conforto: sem ela vale o EDL
        return {}


def _origens(arm, pid: str, versoes: list[dict], linhagem: dict | None = None) -> None:
    """Põe em cada versão `origem` {de, pedido, cerebro, modelo, quem, mudancas}. Nunca derruba a lista: sem EDL, origem=None."""
    from motor.etapas import diferenca
    info = {}
    for d in versoes:
        try:
            info[d["id"]] = _leve(arm, f"saidas/{pid}/{d['id']}/edl.json", _do_edl)
        except Exception:  # noqa: BLE001 - versão com EDL estranho fica sem origem, a lista continua
            info[d["id"]] = None
    ids = [d["id"] for d in versoes]
    for i, d in enumerate(versoes):
        e = info.get(d["id"])
        if e is None:
            d["origem"] = None
            continue
        o = e["origem"]
        ant = versoes[i - 1] if i > 0 else None
        lin = (linhagem or {}).get(d["id"]) if not o["tem_de"] else None
        de = o["de"] if o["de"] in ids and o["de"] != d["id"] else (lin["de"] if lin and lin["de"] in ids else (ant["id"] if ant else None))
        pedido = o["pedido"] or (lin or {}).get("pedido")
        cerebro = o["cerebro"]
        m = re.fullmatch(r"v([0-9]{1,4})", d["id"])
        uso = _leve(arm, f"projetos/{pid}/uso_{m.group(1)}.json", _do_uso) if m else None
        cerebro = cerebro or (uso or {}).get("cerebro")
        # 09/12 (teste no ar): `origem.modelo` do EDL pode ser o FORMATO do filme ("anuncio-produto"), e a tela dizia
        # "Anuncio Produto dirigiu". Quem dirigiu é o modelo realmente chamado (uso); o do EDL só vale se for nome de cérebro.
        modelo = (uso or {}).get("modelo") or (o["modelo"] if RE_MODELO_CEREBRO.match(str(o["modelo"] or "")) else None)
        if o["feitos"]:
            mud = o["feitos"][:diferenca.LIMITE]
        else:
            e_ant = info.get(de) if de else None
            mud = diferenca.comparar(e["resumo"], e_ant["resumo"]) if e_ant else []
        fato = (linhagem or {}).get(d["id"]) or {}
        if not mud and fato.get("conferencia"):          # conserto de ajuste fino (som, legenda): diz o que a conferência pediu
            mud = ["Corrigiu o que a conferência apontou na " + str(de).upper() + ": " + ", ".join(NOME_CHECAGEM.get(x, x) for x in fato["conferencia"][:4])]
        elif not mud:
            est_de = next((x.get("estado") for x in versoes if x["id"] == de), None)
            mud = ([f"Refez a montagem da {str(de).upper()}, que tinha parado com erro" if est_de == "erro"
                    else f"Mesmo corte da {str(de).upper()}, montado de novo"] if de else [])
        d["origem"] = {"de": de, "pedido": (pedido or None) and str(pedido)[:500], "cerebro": cerebro,
                       "modelo": modelo if cerebro not in SELO_SEM_MODELO else None,
                       "quem": selo(cerebro, modelo), "mudancas": mud,
                       # 09/12: ajuste direto (sem diretor): a tela mostra o selo e a frase do que mudou
                       **({"direto": True, "resumo": o["resumo_direto"] or None} if o.get("direto") else {})}


COMPARAVEIS = ("entregue", "reprovada", "reprovada_qa")


def _comparar(con, arm, pid: str, v: str) -> str:
    """Filme de uma versão para comparar na tela: entregue, reprovada pelo dono ou segurada pela conferência. Mesmo cuidado da
    segurada: só com a sessão do site (o proxy exige), inline, no-store, nunca 307 para o R2 (não vira link copiável)."""
    if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
        raise HTTPException(404, "projeto não encontrado")
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
    if r is None:
        raise HTTPException(404, "versão não encontrada")
    if interna(_dados_projeto(con, pid), v, r["estado"]):
        raise HTTPException(409, NAO_MOSTRA)
    if r["estado"] not in COMPARAVEIS:
        raise HTTPException(409, "esta versão ainda não tem filme para comparar")
    chave = f"saidas/{pid}/{v}/final.mp4"
    if arm is None or not arm.existe(chave):
        raise HTTPException(410, "o vídeo desta versão não existe mais")
    if getattr(arm, "nome", "") != "local":
        raise HTTPException(409, "comparar versões só funciona com o armazenamento local")
    return chave


@rotas.get("/projetos/{pid}/versoes/{v}/comparar/video")
def video_comparar(pid: str, v: str, range: Optional[str] = Header(default=None)):
    _valida(pid, v)
    from motor.api.projetos import com_range
    with _ctx() as (cfg, con, arm):
        chave = _comparar(con, arm, pid, v)
        caminho = arm.caminho_local(chave)
    return com_range(caminho, range, "video/mp4", dict(CAB_SEGURADA))


@rotas.head("/projetos/{pid}/versoes/{v}/comparar/video")
def cabecalho_comparar(pid: str, v: str):
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        chave = _comparar(con, arm, pid, v)
        tam = arm.tamanho(chave)
    return Response(headers={"Accept-Ranges": "bytes", "Content-Length": str(tam), "Content-Type": "video/mp4", **CAB_SEGURADA})


class Publicar(BaseModel):
    rede: Literal["instagram", "tiktok", "youtube", "facebook"] = "instagram"
    quando: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2})?$")


@rotas.post("/projetos/{pid}/versoes/{v}/publicar")
def publicar(pid: str, v: str, corpo: Publicar):
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        r = con.execute("SELECT * FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
        if r is None:
            raise HTTPException(404, "versão não encontrada")
        if r["estado"] != "entregue":
            raise HTTPException(409, "só publico versão entregue (aprovada pelo QA)")
        ent = _ler(arm, f"saidas/{pid}/{v}/entrega.json")
        qa = _ler(arm, f"saidas/{pid}/{v}/qa.json")
        if not ent or not qa or not qa.get("aprovado"):
            raise HTTPException(409, "versão sem entrega ou sem QA aprovado")
        from motor.provedores import provedor
        try:
            res = provedor("publicacao", cfg).publicar(ent["link"], ent.get("legenda_post", ""), rede=corpo.rede, quando=corpo.quando)
        except NotImplementedError as e:
            raise HTTPException(501, str(e)) from e
        banco.emitir(con, pid, "estado", etapa="entrega", alvo=v, mensagem="Publicado." if res.get("publicado") else "Link pronto para postar.", dados=res)
        return res


class Aprovar(BaseModel):
    nota: Optional[str] = Field(default=None, max_length=500)
    cliente: Optional[str] = Field(default=None, pattern=r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")   # pasta da página de entregas (?c=<cliente>)
    entregas: Optional[bool] = None      # False: aprova SEM mandar para a página de entregas (que é pública para quem tem o link)


CAMPOS_ENTREGAS = ("estado", "cliente", "nome_cliente", "painel", "video_url", "capa_url", "motivo", "proxima", "substituida_por", "em")


def _entregas_publico(e: dict) -> dict:
    out = {k: e.get(k) for k in CAMPOS_ENTREGAS if k != "nome_cliente"}
    out["nome_cliente"] = entregas_r2.nome_cliente(e.get("cliente") or entregas_r2.CLIENTE_PADRAO)
    return out


def _mandar_para_entregas(con, pid: str, v: str, cliente: str) -> dict:
    """Marca a versão como 'enviando' e põe a etapa de fundo na fila. A data da pasta é a da 1ª aprovação (fuso da Bahia):
    re-aprovar no dia seguinte cai na mesma pasta da página."""
    def mexer(d):
        d.setdefault("entregas_data", entregas_r2.hoje_bahia())
        e = d.setdefault("entregas", {}).setdefault(v, {})
        e.update(estado="enviando", cliente=cliente, motivo=None, proxima=None, proxima_ts=None, pendente_desde=None, acao="enviar")
    d = banco.atualizar_dados(con, pid, mexer)
    banco.enfileirar(con, "entregas", pid, v, entrada={"acao": "enviar"}, prioridade=6)
    return _entregas_publico(d["entregas"][v])


@rotas.post("/projetos/{pid}/versoes/{v}/aprovar")
def aprovar(pid: str, v: str, corpo: Aprovar):
    """A claquete: só versão entregue (QA aprovado). Marca em projetos.dados.aprovadas e grava o caso na memória da casa."""
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        r = con.execute("SELECT * FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
        if r is None:
            raise HTTPException(404, "versão não encontrada")
        if r["estado"] != "entregue":
            raise HTTPException(409, "só dá para aprovar versão entregue (conferida pelo QA)")
        pedido = _ler(arm, f"projetos/{pid}/pedido.json")
        n = v.lstrip("v")
        direcao = _ler(arm, f"projetos/{pid}/direcao_{n}.json") if n.isdigit() else None
        from motor.memoria.loja import Loja
        caso = Loja().registrar_aprovacao(pid, v, pedido=pedido, direcao=direcao, nota=corpo.nota)
        banco.atualizar_dados(con, pid, lambda d: d.setdefault("aprovadas", {}).__setitem__(v, {"em": banco.agora_iso(), "nota": corpo.nota}))
        con.execute("UPDATE projetos SET atualizado=? WHERE id=?", (banco.agora_iso(), pid))
        banco.emitir(con, pid, "estado", etapa="entrega", alvo=v, mensagem=f"Corta! Versão {v} aprovada. Virou caso de referência da casa.")
        out = {"aprovada": v, "caso": caso["id"]}
        from motor import pipeline                  # 09/12: o master 4K da versão aprovada entra na fila (o último a sair)
        m4 = pipeline.enfileirar_master(con, arm, pid, v)
        if m4 is not None:                          # sem EDL/filme guardados ou EDITOR_MASTER_4K=0: a resposta fica igual
            out["master_4k"] = m4
        if entregas_r2.ligado() and corpo.entregas is not False:   # sem as variáveis, a resposta e a fila ficam iguais às de antes
            nome = con.execute("SELECT nome FROM projetos WHERE id=?", (pid,)).fetchone()["nome"]
            out["entregas"] = _mandar_para_entregas(con, pid, v, entregas_r2.escolher_cliente(corpo.cliente, pedido, nome))
        return out


class TentarEntregas(BaseModel):
    cliente: Optional[str] = Field(default=None, pattern=r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")


@rotas.post("/projetos/{pid}/versoes/{v}/entregas", status_code=202)
def tentar_entregas(pid: str, v: str, corpo: Optional[TentarEntregas] = None):
    """Botão "Tentar agora" / "Tentar de novo" (e troca de cliente): só para versão aprovada pelo dono."""
    _valida(pid, v)
    if not entregas_r2.ligado():
        raise HTTPException(409, "as entregas no Cloudflare estão desligadas neste editor")
    with _ctx() as (cfg, con, arm):
        p = con.execute("SELECT nome, dados FROM projetos WHERE id=?", (pid,)).fetchone()
        if p is None:
            raise HTTPException(404, "projeto não encontrado")
        r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
        if r is None:
            raise HTTPException(404, "versão não encontrada")
        d = json.loads(p["dados"] or "{}")
        if r["estado"] != "entregue" or v not in (d.get("aprovadas") or {}):
            raise HTTPException(409, "só vai para a página de entregas a versão que você aprovou")
        atual = ((d.get("entregas") or {}).get(v) or {})
        # mesmo caminho do aprovar (normaliza e nunca deixa slug vazio virar pasta "/...")
        cliente = entregas_r2.escolher_cliente((corpo.cliente if corpo and corpo.cliente else None) or atual.get("cliente"),
                                               _ler(arm, f"projetos/{pid}/pedido.json"), p["nome"])
        return {"entregas": _mandar_para_entregas(con, pid, v, cliente)}


@rotas.get("/entregas/clientes")
def clientes_entregas(projeto: Optional[str] = None):
    """Lista para o "Vai para as entregas de: [ ▾ ]": fixos + os que já têm entrega na página (sem rede: só os fixos)."""
    if projeto is not None:
        _valida(projeto)
    slugs = list(entregas_r2.CLIENTES_FIXOS)
    if entregas_r2.ligado():
        slugs += [c for c in entregas_r2.clientes_do_indice() if c not in slugs and entregas_r2.RE_CLIENTE.match(c)]
    out = {"ligado": entregas_r2.ligado(), "clientes": [{"slug": c, "nome": entregas_r2.nome_cliente(c)} for c in slugs],
           "padrao": entregas_r2.CLIENTE_PADRAO}
    if projeto:
        with _ctx() as (cfg, con, arm):
            p = con.execute("SELECT nome, dados FROM projetos WHERE id=?", (projeto,)).fetchone()
            if p is None:
                raise HTTPException(404, "projeto não encontrado")
            d = json.loads(p["dados"] or "{}")
            ultimo = next((e.get("cliente") for e in reversed(list((d.get("entregas") or {}).values())) if e.get("cliente")), None)
            out["sugerido"] = ultimo or entregas_r2.escolher_cliente(None, _ler(arm, f"projetos/{projeto}/pedido.json"), p["nome"])
            if out["sugerido"] not in slugs:
                out["clientes"].append({"slug": out["sugerido"], "nome": entregas_r2.nome_cliente(out["sugerido"])})
    return out


# ---------------------------------------------------------------- versão segurada pela conferência (onda 4, D50/D51)
REGRA_SEGURADA = "Só para assistir aqui. Não foi entregue: não baixa, não compartilha e não vai para o cliente."
CAB_SEGURADA = {"Content-Disposition": "inline", "Cache-Control": "no-store, private", "X-Robots-Tag": "noindex, nofollow",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def _segurada(con, arm, pid: str, v: str) -> str:
    """Confere tudo e devolve a chave do final.mp4 da versão segurada (404, 409 ou 410 com a frase do dono)."""
    if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
        raise HTTPException(404, "projeto não encontrado")
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
    if r is None:
        raise HTTPException(404, "versão não encontrada")
    if interna(_dados_projeto(con, pid), v, r["estado"]):
        raise HTTPException(409, NAO_MOSTRA)          # 16/12 (onda 7): a tentativa com defeito nunca toca na tela
    if r["estado"] != "reprovada_qa":
        raise HTTPException(409, "esta versão não está segurada pela conferência")
    chave = f"saidas/{pid}/{v}/final.mp4"
    if arm is None or not arm.existe(chave):
        raise HTTPException(410, "o vídeo desta versão não existe mais")
    if getattr(arm, "nome", "") != "local":       # nunca 307 para o R2: o endereço assinado viraria um link copiável
        raise HTTPException(409, "assistir a versão segurada só funciona com o armazenamento local")
    return chave


def _duracao(qa: dict | None) -> float | None:
    for c in (qa or {}).get("checagens") or []:
        val = c.get("valor") if isinstance(c, dict) else None
        if c.get("id") == "duracao" and isinstance(val, dict) and isinstance(val.get("video_s"), (int, float)):
            return round(float(val["video_s"]), 2)
    return None


@rotas.get("/projetos/{pid}/versoes/{v}/segurada")
def ver_segurada(pid: str, v: str):
    _valida(pid, v)
    from motor.api import motivos_qa
    with _ctx() as (cfg, con, arm):
        _segurada(con, arm, pid, v)
        qa = _ler(arm, f"saidas/{pid}/{v}/qa.json")
        dur = _duracao(qa)
        return {"versao": v, "estado": "reprovada_qa", "nao_entregue": True, "video": f"/v1/projetos/{pid}/versoes/{v}/segurada/video",
                "duracao": dur, "motivos": motivos_qa.motivos(qa, dur), "regra": REGRA_SEGURADA}


@rotas.get("/projetos/{pid}/versoes/{v}/segurada/video")
def video_segurada(pid: str, v: str, range: Optional[str] = Header(default=None)):
    _valida(pid, v)
    from motor.api.projetos import com_range
    with _ctx() as (cfg, con, arm):
        chave = _segurada(con, arm, pid, v)
        caminho = arm.caminho_local(chave)
    return com_range(caminho, range, "video/mp4", dict(CAB_SEGURADA))


@rotas.head("/projetos/{pid}/versoes/{v}/segurada/video")
def cabecalho_segurada(pid: str, v: str):
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        chave = _segurada(con, arm, pid, v)
        tam = arm.tamanho(chave)
    return Response(headers={"Accept-Ranges": "bytes", "Content-Length": str(tam), "Content-Type": "video/mp4", **CAB_SEGURADA})


# ---------------------------------------------------------------- Dropbox do dono (10/12)
class DropboxProjeto(BaseModel):
    """Endereço de uma solicitação de arquivos do Dropbox (só upload, sem chave). Vazio desliga."""
    pedido: Optional[str] = Field(default=None, max_length=120)
    nome: Optional[str] = Field(default=None, max_length=80)        # nome do filme no arquivo (sem acento é aplicado na hora)
    remetente: Optional[str] = Field(default=None, max_length=40)   # o Dropbox põe este nome na frente do arquivo
    empresa: Optional[str] = Field(default=None, max_length=40)     # 17/12 (onda 11): a dona da peça no nome; vazio = marca do EDL


@rotas.put("/projetos/{pid}/dropbox")
def configurar_dropbox(pid: str, corpo: DropboxProjeto):
    """Liga a entrega automática: toda versão entregue deste projeto cai sozinha na pasta da solicitação de arquivos."""
    from motor import backup
    _valida(pid)
    url = (corpo.pedido or "").strip()
    if url and not backup.PEDIDO_OK.match(url):
        raise HTTPException(422, "o endereço precisa ser uma solicitação de arquivos do Dropbox (https://www.dropbox.com/request/...)")
    with _ctx() as (cfg, con, arm):
        if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
            raise HTTPException(404, "projeto não encontrado")

        def mexer(d):
            db = d.setdefault("dropbox", {})
            if url:
                db.update(pedido=url, nome=(corpo.nome or "").strip() or db.get("nome"), remetente=(corpo.remetente or "").strip() or db.get("remetente"),
                          empresa=(corpo.empresa or "").strip() or db.get("empresa"))
                db.pop("desligado", None)
            else:
                db.pop("pedido", None)
                db["desligado"] = True          # 31/12: sem isto, o endereço da casa religaria a entrega que o dono desligou
        d = banco.atualizar_dados(con, pid, mexer)
        return _resumo_dropbox(d.get("dropbox") or {})


def _resumo_dropbox(db: dict) -> dict:
    from motor.etapas.dropbox import pedido_do
    return {"ligado": bool(pedido_do(db)), "nome": db.get("nome"), "remetente": db.get("remetente"), "empresa": db.get("empresa"),
            "enviados": db.get("enviados") or {}, "mover_para_antigas": db.get("mover_para_antigas") or []}


@rotas.post("/projetos/{pid}/dropbox/antigas/feito")
def antigas_movidas(pid: str, versao: Optional[str] = None):
    """17/12 (onda 11): quem moveu pelo conector a versão antiga para "9 - Versões antigas" tira o item da lista (sem `versao`:
    todos)."""
    _valida(pid)
    with _ctx() as (cfg, con, arm):
        if con.execute("SELECT 1 FROM projetos WHERE id=?", (pid,)).fetchone() is None:
            raise HTTPException(404, "projeto não encontrado")

        def mexer(d):
            db = d.setdefault("dropbox", {})
            fila = [i for i in db.get("mover_para_antigas") or [] if versao and i.get("versao") != versao]
            if fila:
                db["mover_para_antigas"] = fila
            else:
                db.pop("mover_para_antigas", None)
        return _resumo_dropbox(banco.atualizar_dados(con, pid, mexer).get("dropbox") or {})


@rotas.post("/projetos/{pid}/versoes/{v}/dropbox", status_code=202)
def mandar_dropbox(pid: str, v: str, forcar: bool = False):
    """Manda (de novo) ao Dropbox uma versão já entregue: a etapa de fundo cuida do envio e avisa na mesa. 17/12 (onda 11): o
    mesmo arquivo (mesmo sha256) já enviado não sobe de novo, a não ser com `forcar=true` (ex.: o dono apagou o arquivo lá)."""
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()
        if r is None:
            raise HTTPException(404, "projeto não encontrado")
        from motor.etapas.dropbox import pedido_do
        if not pedido_do(json.loads(r["dados"] or "{}").get("dropbox")):
            raise HTTPException(409, "este projeto ainda não tem o endereço do Dropbox (PUT /projetos/{pid}/dropbox)")
        est = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
        if est is None or est["estado"] != "entregue":
            raise HTTPException(409, "só versão entregue (aprovada na conferência) vai ao Dropbox")
        jid = banco.enfileirar(con, "dropbox", pid, v, entrada={"de_novo": True, "forcar": bool(forcar)}, prioridade=6)
        return {"job": jid, "versao": v}


@rotas.get("/projetos/{pid}/versoes/{v}/diagnostico")
def diagnostico(pid: str, v: str, completo: bool = False):
    """17/12 (engenharia, prova do filme 1): o porquê de uma tentativa, INCLUSIVE interna, só em JSON resumido, sem vídeo, sem
    áudio e sem endereço de arquivo (nada que deixe a versão com defeito sair do editor). Serve para achar a causa de uma
    barrada no portão sem abrir a tentativa ao cliente: as checagens que barraram (id, detalhe, valor) e, do EDL, as peças de
    voz (fonte, s0, s1, t0, t1, texto) e as notas da raiz e dos vales.
    18/12: `?completo=1` devolve também o EDL inteiro, para a engenharia reproduzir a barrada no portão do servidor
    (POST /projetos/{pid}/prevoo {"edl": ...}). Continua só JSON: nenhum vídeo, áudio ou link (todo texto http(s) do EDL sai,
    `_sem_links`); as chaves internas das fontes ficam, porque são o que o pré-voo do servidor lê."""
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
        if r is None:
            raise HTTPException(404, "versão não encontrada")
        qa = _ler(arm, f"saidas/{pid}/{v}/qa.json") or {}
        edl = _ler(arm, f"saidas/{pid}/{v}/edl.json") or {}
    barram = [{k: c.get(k) for k in ("id", "detalhe", "valor", "bloqueia")} for c in (qa.get("checagens") or [])
              if isinstance(c, dict) and not c.get("ok", True)]
    voz = [{k: p.get(k) for k in ("id", "fonte", "s0", "s1", "t0", "t1", "vel", "texto")} for p in edl.get("voz") or []
           if isinstance(p, dict)]
    o = edl.get("origem") or {}
    return {"versao": v, "estado": r["estado"], "portao": bool(qa.get("portao")), "aprovado": qa.get("aprovado"),
            "barram": barram, "voz": voz, "riscos": (edl.get("qa") or {}).get("riscos"),
            "cortes_vale": o.get("cortes_vale"), "regua_portao": o.get("regua_portao"),
            **({"edl": _sem_links(edl)} if completo else {})}


def _sem_links(x):
    """Cópia do JSON sem endereço de rede: todo texto que começa com http:// ou https:// vira None (o diagnóstico nunca leva link)."""
    if isinstance(x, dict):
        return {k: _sem_links(y) for k, y in x.items()}
    if isinstance(x, list):
        return [_sem_links(y) for y in x]
    if isinstance(x, str) and x.strip().lower().startswith(("http://", "https://")):
        return None
    return x
