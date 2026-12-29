"""Banco do motor (SQLite em WAL): projetos, arquivos, versões, fila de jobs e eventos de status.

Por que SQLite: uma máquina, reinício sem aviso, zero serviço extra. A fila usa "aluguel" (lease):
um job rodando cujo aluguel venceu (máquina reiniciou) volta a ficar disponível sozinho.
Toda etapa é idempotente (pula o que já tem saída válida), então repetir um job é seguro.
Produção com vários workers em máquinas diferentes: trocar por Postgres mantendo esta interface.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

ESQUEMA = """
CREATE TABLE IF NOT EXISTS projetos (
  id TEXT PRIMARY KEY, nome TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'recebendo',
  tipo_video TEXT, criado TEXT NOT NULL, atualizado TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS arquivos (
  id TEXT NOT NULL, projeto TEXT NOT NULL, nome TEXT NOT NULL, chave TEXT NOT NULL, bytes INTEGER NOT NULL,
  estado TEXT NOT NULL DEFAULT 'recebido', criado TEXT NOT NULL, PRIMARY KEY (projeto, id)
);
CREATE TABLE IF NOT EXISTS versoes (
  id TEXT NOT NULL, projeto TEXT NOT NULL, estado TEXT NOT NULL, video TEXT, qa TEXT, link TEXT,
  reprovacao TEXT, criado TEXT NOT NULL, PRIMARY KEY (projeto, id)
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, etapa TEXT NOT NULL, projeto TEXT NOT NULL, alvo TEXT,
  estado TEXT NOT NULL DEFAULT 'pendente', prioridade INTEGER NOT NULL DEFAULT 5,
  tentativas INTEGER NOT NULL DEFAULT 0, max_tentativas INTEGER NOT NULL DEFAULT 3,
  aluguel_ate REAL, dono TEXT, entrada TEXT NOT NULL DEFAULT '{}', saida TEXT, erro TEXT,
  criado REAL NOT NULL, atualizado REAL NOT NULL,
  UNIQUE (etapa, projeto, alvo)
);
CREATE INDEX IF NOT EXISTS jobs_fila ON jobs (estado, prioridade, criado);
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, projeto TEXT NOT NULL, ts TEXT NOT NULL, tipo TEXT NOT NULL,
  etapa TEXT, alvo TEXT, progresso REAL, estado TEXT, mensagem TEXT, dados TEXT
);
CREATE INDEX IF NOT EXISTS eventos_proj ON eventos (projeto, id);
CREATE TABLE IF NOT EXISTS nuvem (
  chave TEXT PRIMARY KEY, projeto TEXT NOT NULL, bytes INTEGER NOT NULL DEFAULT 0, estado TEXT NOT NULL DEFAULT 'pendente',
  conferido_em TEXT, erro TEXT, tentativas INTEGER NOT NULL DEFAULT 0, proxima REAL
);
CREATE INDEX IF NOT EXISTS nuvem_proj ON nuvem (projeto, estado);
CREATE TABLE IF NOT EXISTS conversa_capitulos (
  projeto TEXT NOT NULL, capitulo INTEGER NOT NULL, modelo TEXT NOT NULL,
  prompt_versao TEXT NOT NULL, ferramentas_versao TEXT NOT NULL,
  system_json TEXT NOT NULL, tools_json TEXT NOT NULL,
  criado TEXT NOT NULL, fechado TEXT, PRIMARY KEY (projeto, capitulo)
);
CREATE TABLE IF NOT EXISTS conversa_msgs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, projeto TEXT NOT NULL, capitulo INTEGER NOT NULL,
  papel TEXT NOT NULL CHECK (papel IN ('user','assistant','system','parcial')),
  conteudo TEXT NOT NULL, turno TEXT NOT NULL, cliente_msg_id TEXT, uso TEXT, criado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS conversa_msgs_cap ON conversa_msgs (projeto, capitulo, id);
CREATE UNIQUE INDEX IF NOT EXISTS conversa_msgs_cmid ON conversa_msgs (projeto, cliente_msg_id) WHERE cliente_msg_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS conversa_espera (
  projeto TEXT PRIMARY KEY, tipo TEXT NOT NULL CHECK (tipo IN ('pergunta','confirmacao')),
  tool_use_id TEXT NOT NULL, turno TEXT NOT NULL, entrada_hash TEXT, cartao TEXT NOT NULL, desde TEXT NOT NULL
);
"""


def agora_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _com_tentativas(fn, tentativas: int = 40, espera: float = 0.25):
    """Abrir o banco no boot disputa o PRAGMA journal_mode=WAL e o esquema entre API e workers (o sqlite devolve 'database is locked'
    sem respeitar o timeout nessa hora). Tenta de novo por até ~10 s; qualquer outro erro sobe na hora."""
    for i in range(tentativas):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "locked" not in str(e).lower() and "busy" not in str(e).lower():
                raise
            if i == tentativas - 1:
                raise
            time.sleep(espera)


def conectar(caminho) -> sqlite3.Connection:
    con = sqlite3.connect(str(caminho), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    _com_tentativas(lambda: con.execute("PRAGMA journal_mode=WAL"))
    con.execute("PRAGMA synchronous=NORMAL")
    _com_tentativas(lambda: con.executescript(ESQUEMA))
    return con


def atualizar_dados(con, projeto: str, mexer) -> dict:
    """Lê, muda (mexer(dados) altera o dict no lugar) e grava projetos.dados numa transação só: duas rotas ou um worker
    mexendo ao mesmo tempo não apagam o que o outro gravou. Não pode ser chamada de dentro de outra transação."""
    con.execute("BEGIN IMMEDIATE")
    try:
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
        d = json.loads(r["dados"] or "{}") if r else {}
        mexer(d)
        if r is not None:
            con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return d
def conectar_leitura(caminho) -> sqlite3.Connection:
    """Conexão só de leitura para quem fica muito tempo aberto (um cliente SSE): sem PRAGMA de escrita, sem esquema.
    check_same_thread=False porque o SSE consulta por asyncio.to_thread (a thread muda a cada consulta)."""
    con = sqlite3.connect(str(caminho), timeout=5, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=1")
    return con


# ---------------- eventos (status ao vivo) ----------------
# 16/12 (onda 7, fecho; ordem do dono: "sai a versão e depois olham os quadros para ver o defeito... um dos piores erros"). A
# tentativa interna (projetos.dados["internas"]: ainda não passou em tudo que bloqueia) não aparece na mesa do dono com número de
# versão. Os eventos saem de muitos lugares (direção, conserto, montagem, conferência, passos, avisos) e a mesa do site rotula a
# linha pelo `alvo` ("V2", "V3"...): o único ponto por onde todos passam é aqui. Evento de tentativa interna: o `alvo` vai para
# dados.versao_tecnica (a engenharia continua sabendo) e "V8"/"versão v8" no texto vira "tentativa interna". A versão que a
# DIREÇÃO acabou de criar ('montando', antes de o pipeline marcar) já conta como interna: "Direção pronta" e a decisão do
# diretor saem sem número. Quando a conferência completa aprova (pipeline.liberar_interna), a versão aparece normalmente.
_RE_VER = __import__("re").compile(r"^v[0-9]{1,4}$")
_RE_VTXT = __import__("re").compile(r"(?:\b[Vv]ers[ãa]o\s+)?\b[Vv]([0-9]{1,4})\b")
TIPOS_DADOS_FECHADOS = ("passo", "decisao")


def _internas(con, projeto: str) -> set[str]:
    try:
        r = con.execute("SELECT json_extract(dados, '$.internas') AS i FROM projetos WHERE id=?", (projeto,)).fetchone()
        return set(json.loads(r["i"])) if r and r["i"] else set()
    except Exception:  # noqa: BLE001 - sem JSON1 (ou dados ilegíveis): lê o JSON inteiro; na dúvida, nada é escondido
        try:
            r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
            return set((json.loads(r["dados"] or "{}") if r else {}).get("internas") or [])
        except Exception:  # noqa: BLE001
            return set()


def sem_tentativa_interna(con, projeto: str, etapa, alvo, mensagem, dados, tipo: str | None = None):
    """(alvo, mensagem, dados) do evento sem o número de versão de tentativa interna (ver o bloco acima)."""
    internas = _internas(con, projeto)
    if etapa == "direcao" and alvo and _RE_VER.match(str(alvo)) and alvo not in internas:
        try:
            r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (projeto, alvo)).fetchone()
            if r is None or r["estado"] == "montando":    # nascendo nesta direção (a decisão sai antes do INSERT da versão)
                internas.add(str(alvo))
        except Exception:  # noqa: BLE001
            pass
    if not internas:
        return alvo, mensagem, dados
    if alvo in internas:
        # passo e decisão têm dados de schema fechado (conversa.schema.json): só o alvo sai
        if tipo not in TIPOS_DADOS_FECHADOS and (dados is None or isinstance(dados, dict)):
            dados = {**(dados or {}), "versao_tecnica": alvo}
        alvo = None
    if mensagem:
        mensagem = _sem_numero(str(mensagem), internas)
    if isinstance(dados, dict) and isinstance(dados.get("achado"), str):     # o achado do passo também vai à mesa (Bastidores)
        dados = {**dados, "achado": _sem_numero(dados["achado"], internas)}
    return alvo, mensagem, dados


def _sem_numero(txt: str, internas: set[str], numeros: dict[str, int] | None = None) -> str:
    """Número de tentativa interna sai ("tentativa interna"); com `numeros` (17/12, onda 10), o número técnico de versão que o
    dono vê vira o número dele ("V29" -> "V20"). Só para texto gravado com o número TÉCNICO: nunca rodar duas vezes no mesmo texto."""
    def troca(m):
        tec = f"v{m.group(1)}"
        if tec in internas:
            return "versão" if m.group(0).lower().startswith("vers") else "tentativa interna"
        if numeros and tec in numeros:
            s, i = m.group(0), m.start(1) - m.start(0)
            return s[:i] + str(numeros[tec]) + s[i + len(m.group(1)):]
        return m.group(0)
    novo = _RE_VTXT.sub(troca, txt)
    return (novo[:1].upper() + novo[1:]) if novo != txt and txt[:1].isupper() else novo


# ---------------- 17/12 (onda 10): o número que o dono vê ----------------
# Regra do dono: "não ter essas repetições de V1, V2, V3... V26, V28, não existe isso". O id técnico (vN: pasta saidas/<p>/vN,
# linha da tabela versoes, jobs) continua contando toda tentativa interna; o dono vê só as versões que passaram, numeradas sem
# buraco (V1, V2, V3...) na ordem em que apareceram. O número fica gravado em projetos.dados["numeros_mostrados"] quando a versão
# aparece (pipeline.liberar_interna): versão vista nunca muda de número. Versão de antes da onda 10 (sem número gravado) é
# numerada pela posição entre as visíveis, e o primeiro liberar_interna grava o mapa inteiro.
NUMEROS = "numeros_mostrados"


def _num_tecnico(v) -> int:
    s = str(v or "")
    return int(s[1:]) if _RE_VER.match(s) else 10 ** 6


def numeros_mostrados(dados: dict | None, linhas: Iterable[dict]) -> dict[str, int]:
    """{id técnico: número que o dono vê} das versões que a tela mostra (regra: `motor.api.versoes.interna`). Pura."""
    from motor.api.versoes import interna
    dados = dados if isinstance(dados, dict) else {}
    vis = [dict(l) for l in linhas if not interna(dados, str(l["id"]), l.get("estado"))]
    vis.sort(key=lambda l: (_num_tecnico(l["id"]), str(l.get("criado") or "")))
    ids = {str(l["id"]) for l in vis}
    gravados = dados.get(NUMEROS) if isinstance(dados.get(NUMEROS), dict) else {}
    out: dict[str, int] = {}
    for k, n in gravados.items():
        if k in ids and isinstance(n, int) and not isinstance(n, bool) and n > 0 and n not in out.values():
            out[k] = n
    prox = max(out.values(), default=0)
    for l in vis:
        if str(l["id"]) not in out:
            prox += 1
            out[str(l["id"])] = prox
    return out


def numeros_do_projeto(con, projeto: str, dados: dict | None = None) -> dict[str, int]:
    """O mapa de `numeros_mostrados` lido do banco (vazio se o projeto não existe ou o banco falha)."""
    try:
        if dados is None:
            r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
            if r is None:
                return {}
            dados = json.loads(r["dados"] or "{}")
        linhas = [dict(r) for r in con.execute("SELECT id, estado, criado FROM versoes WHERE projeto=?", (projeto,))]
        return numeros_mostrados(dados, linhas)
    except Exception:  # noqa: BLE001 - sem o mapa, o texto sai como estava (nunca derruba a leitura)
        return {}


def rotulo(numeros: dict[str, int], versao) -> str | None:
    """"V20" (o número que o dono vê) da versão técnica; None se a tela não a mostra."""
    n = numeros.get(str(versao or ""))
    return f"V{n}" if n else None


def rotulo_do_projeto(con, projeto: str, versao) -> str | None:
    return rotulo(numeros_do_projeto(con, projeto), versao)


def para_o_dono(txt, internas: set[str], numeros: dict[str, int] | None):
    """Texto gravado com número técnico, pronto para o dono: sem tentativa interna e com o número que ele vê."""
    if not isinstance(txt, str) or not (internas or numeros):
        return txt
    return _sem_numero(txt, internas, numeros)


def emitir(con, projeto: str, tipo: str, *, etapa=None, alvo=None, progresso=None, estado=None, mensagem=None, dados=None) -> int:
    achado = dados.get("achado") if isinstance(dados, dict) else None
    if projeto and ((alvo and _RE_VER.match(str(alvo))) or (mensagem and _RE_VTXT.search(str(mensagem)))
                    or (isinstance(achado, str) and _RE_VTXT.search(achado))):
        alvo, mensagem, dados = sem_tentativa_interna(con, projeto, etapa, alvo, mensagem, dados, tipo)
    cur = con.execute(
        "INSERT INTO eventos (projeto, ts, tipo, etapa, alvo, progresso, estado, mensagem, dados) VALUES (?,?,?,?,?,?,?,?,?)",
        (projeto, agora_iso(), tipo, etapa, alvo, progresso, estado, mensagem, json.dumps(dados) if dados is not None else None),
    )
    return cur.lastrowid


def eventos_desde(con, projeto: str, depois_de: int = 0, limite: int = 200, sem: Iterable[str] | None = None) -> list[dict]:
    """Eventos depois de `depois_de`. `sem`: tipos que ficam de fora, filtrados no SQL (o cursor anda sobre o que sobra)."""
    sem = [t for t in (sem or ()) if t]
    if sem:
        linhas = con.execute(f"SELECT * FROM eventos WHERE projeto=? AND id>? AND tipo NOT IN ({','.join('?' * len(sem))}) ORDER BY id LIMIT ?",
                             (projeto, depois_de, *sem, limite)).fetchall()
    else:
        linhas = con.execute("SELECT * FROM eventos WHERE projeto=? AND id>? ORDER BY id LIMIT ?", (projeto, depois_de, limite)).fetchall()
    out = []
    mapa = None                     # 17/12 (onda 10): lido só se algum evento leva número de versão
    for r in linhas:
        d = dict(r)
        d["dados"] = json.loads(d["dados"]) if d["dados"] else None
        achado = d["dados"].get("achado") if isinstance(d["dados"], dict) else None
        if ((d.get("alvo") and _RE_VER.match(str(d["alvo"]))) or (d.get("mensagem") and _RE_VTXT.search(str(d["mensagem"])))
                or (isinstance(achado, str) and _RE_VTXT.search(achado))):
            if mapa is None:
                mapa = (_internas(con, projeto), numeros_do_projeto(con, projeto))
            internas, numeros = mapa
            # o texto foi gravado com o número técnico: sai com o número que o dono vê (V29 -> V20); o `alvo` continua técnico
            # (o site abre a versão por ele) e o número do dono vai ao lado, em `numero_mostrado`
            d["mensagem"] = para_o_dono(d.get("mensagem"), internas, numeros)
            if isinstance(achado, str):
                d["dados"] = {**d["dados"], "achado": para_o_dono(achado, internas, numeros)}
            if d.get("alvo") in numeros:
                d["numero_mostrado"] = numeros[d["alvo"]]
        out.append(d)
    return out


def mudar_estado(con, projeto: str, estado: str, mensagem: str | None = None, dados: dict | None = None) -> None:
    con.execute("UPDATE projetos SET estado=?, atualizado=? WHERE id=?", (estado, agora_iso(), projeto))
    # 29/12: o filme guardado que volta a andar (um ajuste pedido) reaparece na lista sozinho
    con.execute("UPDATE projetos SET dados=json_remove(dados, '$.guardado') WHERE id=? AND CASE WHEN json_valid(dados) THEN json_extract(dados, '$.guardado') END IS NOT NULL", (projeto,))
    emitir(con, projeto, "estado", estado=estado, mensagem=mensagem, dados=dados)


# ---------------- fila ----------------
def enfileirar(con, etapa: str, projeto: str, alvo: str | None = None, entrada: dict | None = None, prioridade: int = 5) -> str:
    """Idempotente por (etapa, projeto, alvo): re-enfileirar um job falho/feito o devolve a 'pendente'."""
    t = time.time()
    jid = uuid.uuid4().hex[:12]
    alvo = alvo or "-"
    con.execute(
        """INSERT INTO jobs (id, etapa, projeto, alvo, prioridade, entrada, criado, atualizado) VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT (etapa, projeto, alvo) DO UPDATE SET
             estado=CASE WHEN jobs.estado='rodando' THEN 'rodando' ELSE 'pendente' END,
             tentativas=CASE WHEN jobs.estado='rodando' THEN jobs.tentativas ELSE 0 END,
             entrada=excluded.entrada, erro=NULL, atualizado=excluded.atualizado""",
        (jid, etapa, projeto, alvo, prioridade, json.dumps(entrada or {}), t, t),
    )
    return con.execute("SELECT id FROM jobs WHERE etapa=? AND projeto=? AND alvo=?", (etapa, projeto, alvo)).fetchone()["id"]


ALUGUEL_S = 120.0   # curto: o worker renova numa thread enquanto a etapa roda; depois de kill -9 o job volta em ~2 min


def recolher_mortos(con) -> list[dict]:
    """Jobs 'rodando' com aluguel vencido e sem tentativa sobrando (o worker morreu de novo e de novo: OOM, reinício).

    Antes ficavam 'rodando' para sempre e o projeto travava calado. Agora viram 'falhou' com erro claro; quem chama
    (worker.rodar_um, numa transação só com pipeline.falha_definitiva) leva o projeto ao estado certo e emite o evento.
    Não abre transação: roda dentro da de quem chama.
    """
    t = time.time()
    linhas = [dict(r) for r in con.execute(
        "SELECT * FROM jobs WHERE estado='rodando' AND aluguel_ate < ? AND tentativas >= max_tentativas", (t,))]
    for r in linhas:
        erro = f"o worker morreu {r['tentativas']} vez(es) rodando esta etapa (falta de memória ou reinício da máquina)"
        con.execute("UPDATE jobs SET estado='falhou', erro=?, aluguel_ate=NULL, atualizado=? WHERE id=?", (erro, t, r["id"]))
        r["estado"], r["erro"] = "falhou", erro
        r["entrada"] = json.loads(r["entrada"] or "{}")
    return linhas


# 27/11: montagem também, uma por vez no servidor (qualquer projeto): duas montagens 4K juntas no Hobby (8 GB) são OOM
# provável (story.py enfileira várias versões; aparar, ajustar_cortes, aceite_c e dois projetos ao mesmo tempo)
UMA_POR_VEZ = ("entregas", "espelho", "montagem", "dropbox")   # dropbox: um Chromium de envio por vez


# 21/12: quantas tarefas (processos + threads) cada etapa pode abrir, com folga, medido no contêiner de produção (teto de 1000).
# A montagem se ajusta sozinha ao que sobra (montagem.teto_pids), até esta reserva.
RESERVA_TAREFAS = {"ingest": 90, "analise": 140, "catalogo": 120, "direcao": 60, "portao": 200, "montagem": 600, "master": 200, "qa": 300}
RESERVA_PADRAO, RESERVA_BASE = 40, 130          # base: site, API e os workers parados


def cabe_no_teto(etapa: str, rodando: Iterable[str], teto: int | None) -> bool:
    """Função pura: a etapa entra se a soma das reservas cabe no teto de tarefas do contêiner. Sozinha, entra sempre."""
    rodando = list(rodando)
    if not teto or not rodando:
        return True
    return RESERVA_BASE + sum(RESERVA_TAREFAS.get(e, RESERVA_PADRAO) for e in [etapa, *rodando]) <= int(teto)


def escolher_que_cabe(etapas: list[str], rodando: Iterable[str], teto: int | None) -> int | None:
    """Função pura: qual candidato (na ordem da fila) sai agora. O primeiro, se couber. Se não couber, um menor passa na frente só
    quando cabe agora E não atrasa o primeiro: quando o maior dos que rodam terminar, o primeiro ainda entra junto com ele."""
    if not etapas:
        return None
    rodando = list(rodando)
    if cabe_no_teto(etapas[0], rodando, teto):
        return 0
    custo = lambda e: RESERVA_TAREFAS.get(e, RESERVA_PADRAO)          # noqa: E731
    depois = sorted(rodando, key=custo)[:-1]
    for i, e in enumerate(etapas[1:], 1):
        if cabe_no_teto(e, rodando, teto) and cabe_no_teto(etapas[0], [*depois, e], teto):
            return i
    return None


def pegar(con, dono: str, etapas: Iterable[str] | None = None, aluguel_s: float = ALUGUEL_S,
          sem: Iterable[str] | None = None, teto_tarefas: int | None = None) -> dict | None:
    """Pega o próximo job disponível (pendente, ou rodando com aluguel vencido) de forma atômica.
    `etapas`: só estas; `sem`: todas menos estas (o worker da edição não pega o espelho quando há um worker só para ele)."""
    t = time.time()
    filtro, args = "", []
    if etapas:
        etapas = list(etapas)
        filtro = f" AND etapa IN ({','.join('?' * len(etapas))})"
        args = etapas
    if sem:
        sem = list(sem)
        filtro += f" AND etapa NOT IN ({','.join('?' * len(sem))})"
        args = [*args, *sem]
    con.execute("BEGIN IMMEDIATE")
    try:
        # 16/12 (onda 7): o portão do áudio (transcreve e mixa como a conferência) entra na mesma exclusividade.
        # 01/12: montagem e conferência do MESMO projeto nunca rodam juntas (dois workers): a conferência de uma versão quebrava
        # ("overlay indisponível", stems sem abrir, transcritor indisponível) enquanto outra versão do projeto montava.
        # etapas de fundo que sobem para o Cloudflare rodam UMA de cada vez (cada uma com a sua): duas entregas juntas
        # disputavam o índice e a versão mais nova da página; dois espelhos de GB prenderiam os dois workers
        r = con.execute(
            f"""SELECT * FROM jobs WHERE ((estado='pendente' AND (aluguel_ate IS NULL OR aluguel_ate < ?)) OR (estado='rodando' AND aluguel_ate < ?))
                AND tentativas < max_tentativas {filtro}
                AND NOT (etapa IN ({','.join('?' * len(UMA_POR_VEZ))}) AND EXISTS (
                    SELECT 1 FROM jobs j2 WHERE j2.etapa=jobs.etapa AND j2.id<>jobs.id AND j2.estado NOT IN ('feito','falhou') AND j2.aluguel_ate >= ?))
                AND NOT (etapa IN ('portao','montagem','qa') AND EXISTS (
                    SELECT 1 FROM jobs j3 WHERE j3.projeto=jobs.projeto AND j3.id<>jobs.id AND j3.etapa IN ('portao','montagem','qa')
                    AND j3.estado NOT IN ('feito','falhou') AND j3.aluguel_ate >= ?))
                ORDER BY prioridade, criado LIMIT 40""",
            [t, t, *args, *UMA_POR_VEZ, t, t],
        ).fetchall()
        if r and teto_tarefas:
            # quem ocupa lugar: todo job com processo vivo (aluguel em dia), também o cancelado ou pedido de novo cujo processo segue
            vivos = [x["etapa"] for x in con.execute("SELECT etapa FROM jobs WHERE estado NOT IN ('feito','falhou') AND aluguel_ate >= ? "
                                                     "AND COALESCE(dono,'') NOT IN ('','esperando-espaco')", (t,))]
            i = escolher_que_cabe([x["etapa"] for x in r], vivos, teto_tarefas)
            r = None if i is None else r[i]
        else:
            r = r[0] if r else None
        if r is None:
            con.execute("COMMIT")
            return None
        # 10/12: o dono gravado é o desta EXECUÇÃO (worker + marca única), não só o do worker: o /parar deixa o processo vivo, e o
        # enfileirar reaproveita a mesma linha (UNIQUE etapa/projeto/alvo). Só quem ainda é o dono da linha grava e encadeia.
        dono = f"{dono}|{uuid.uuid4().hex[:8]}"
        con.execute(
            "UPDATE jobs SET estado='rodando', dono=?, aluguel_ate=?, tentativas=tentativas+1, atualizado=? WHERE id=?",
            (dono, t + aluguel_s, t, r["id"]),
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    d = dict(r)
    d["entrada"] = json.loads(d["entrada"] or "{}")
    d["tentativas"] += 1
    d["dono"] = dono
    return d


def renovar(con, job_id: str, aluguel_s: float = ALUGUEL_S, dono: str | None = None) -> None:
    """Renova só o aluguel de quem ainda está rodando (não ressuscita job já concluído/falho).

    Com `dono` (a execução): renova enquanto a linha ainda for desta execução, MESMO cancelada ou devolvida à fila pelo
    enfileirar. É a presença do processo que segue vivo: `pegar` não entrega a mesma linha (nem outra montagem/conferência
    do projeto) enquanto ele não terminar, e quem termina solta a presença (`soltar`)."""
    if dono is None:
        con.execute("UPDATE jobs SET aluguel_ate=? WHERE id=? AND estado='rodando'", (time.time() + aluguel_s, job_id))
        return
    con.execute("UPDATE jobs SET aluguel_ate=? WHERE id=? AND dono=? AND estado NOT IN ('feito','falhou')",
                (time.time() + aluguel_s, job_id, dono))


def ainda_meu(con, job: dict) -> bool:
    """10/12: esta execução ainda é a dona do job? Falso se o /parar cancelou (o processo seguiu vivo), se o dono pediu de novo
    (enfileirar devolveu a linha a 'pendente' com outra entrada) ou se outro worker já a pegou. Job sem `dono` (montado à mão
    em teste ou ferramenta) cai na regra antiga: só o 'cancelado' tira a posse."""
    if not job.get("dono"):
        r = con.execute("SELECT estado FROM jobs WHERE id=?", (job["id"],)).fetchone()
        return r is not None and r["estado"] != "cancelado"
    r = con.execute("SELECT estado, dono FROM jobs WHERE id=?", (job["id"],)).fetchone()
    return r is not None and r["estado"] == "rodando" and r["dono"] == job["dono"]


def soltar(con, job: dict) -> None:
    """A execução que perdeu a posse terminou: tira a presença dela (aluguel) para a fila seguir sem esperar o aluguel vencer."""
    if job.get("dono"):
        con.execute("UPDATE jobs SET aluguel_ate=NULL WHERE id=? AND dono=? AND estado<>'rodando'", (job["id"], job["dono"]))


def concluir(con, job_id: str, saida: Any = None) -> None:
    con.execute("UPDATE jobs SET estado='feito', saida=?, aluguel_ate=NULL, atualizado=? WHERE id=?",
                (json.dumps(saida) if saida is not None else None, time.time(), job_id))


def falhar(con, job_id: str, erro: str) -> str:
    """Devolve à fila se ainda há tentativa; senão marca 'falhou'. Retorna o estado novo."""
    r = con.execute("SELECT tentativas, max_tentativas, estado FROM jobs WHERE id=?", (job_id,)).fetchone()
    if r is not None and r["estado"] == "cancelado":
        # 01/12 (v161 do Bastidor): job cancelado pelo /parar que quebrou no meio voltava à fila como 'pendente' e ressuscitava
        # uma linhagem fantasma ao lado da versão nova. Cancelado fica cancelado.
        return "cancelado"
    estado = "pendente" if r and r["tentativas"] < r["max_tentativas"] else "falhou"
    con.execute("UPDATE jobs SET estado=?, erro=?, aluguel_ate=NULL, atualizado=? WHERE id=?", (estado, erro[-4000:], time.time(), job_id))
    return estado


def jobs_do_projeto(con, projeto: str) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id, etapa, alvo, estado, tentativas, erro FROM jobs WHERE projeto=? ORDER BY criado", (projeto,))]
