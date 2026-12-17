"""APOIO POR FRASE NO FLUXO (16/12, onda 8): o b-roll por frase da onda 6 deixa de ser "só por comando".

Ordem do dono (16/12): "É para você usar tudo, é para dar um jeito, resolver". A onda 6 construiu o índice de imagens
(etapas/broll_busca.py, SigLIP 2) e a busca por frase, mas o índice só nascia dentro da etapa do catálogo e ninguém trocava
a frase por um plano do filme. Aqui ficam os dois ganchos que faltavam:

1. `indexar_na_leitura`: o índice do projeto é feito NA LEITURA DO MATERIAL (depois de cada análise, motor/pipeline.apos_etapa,
   fora da transação do worker), incremental: clipe que não mudou reaproveita os vetores. Sem o modelo no volume, sem memória
   livre ou com EDITOR_BROLL_NA_LEITURA=0: pula sem erro e devolve o motivo (o catálogo continua indexando como antes).

2. `apoio_por_frase(d, catalogo, buscar)`: o passo que roda ANTES DO RESOLVEDOR (o resolvedor exige `m`, um momento do
   catálogo). Cada cobertura da direção pedida por FRASE (`busca`, sem `m`) recebe fonte e intervalo do material do próprio
   projeto: o `m` do momento do catálogo que cobre o melhor plano achado. Regras (nenhuma versão com defeito sai, onda 7):
   - NOTA MÍNIMA MEDIDA (`broll_busca.NOTA_APOIO`): achado abaixo dela não entra. Medido em 16/12 no filme real do Super Kal
     (26 quadros-chave, 20 frases): toda frase de coisa que NÃO está no filme ficou em até 0,0018; as que estão e acertaram
     de forma clara ficaram entre 0,11 e 0,94. O piso de 0,10 fica 50x acima do maior ausente;
   - NUNCA MOMENTO DE FALA (fecho da onda 8): momento `fala_*` do catálogo não vira imagem de apoio automática (a boca
     apareceria mexendo fora de sincronia com a voz, e nenhuma conferência mede isso ainda);
   - NUNCA REPETE: momento já usado em qualquer lugar da direção (cobertura, `fundo_de`, outro apoio por frase desta mesma
     passada) não serve, nem momento do mesmo clipe que cruza mais da metade de um já usado;
   - NUNCA INVENTA: sem achado bom, o item SAI da cobertura e o motivo volta no rastro (a direção põe em `origem.avisos`
     e devolve ao crítico na mesma rodada). O bloco segue com a cobertura que tem;
   - acervo de b-roll: o resolvedor só aceita momento do catálogo do projeto, então achado do ACERVO não entra no filme por
     aqui; fica no rastro (`acervo`) como sugestão registrada, para quem ligar a fonte de fora do projeto.
   O que saiu sem imagem vira pedido na fila de geração (b-roll por IA), sem travar nada (ferramentas/fila_geracao).

`buscador(arm, ctx)` devolve `buscar(frases) -> {frase: [achados]}` no contrato que a direção usa (direcao.buscar_broll),
já com a nota mínima aplicada, e None quando não há modelo nesta máquina. `apoio_por_frase` tem a mesma assinatura e o mesmo
rastro de `direcao.apoio_por_frase` ([{bloco, busca, m, clipe, t0, t1, nota, motivo}]): quem dirige troca uma chamada pela
outra sem mudar mais nada. Tudo aqui é local e custa US$ 0; cada indexação e cada busca são registradas pelo broll_busca.
"""
from __future__ import annotations

import contextlib
import logging
import os
import pathlib
import re
import time

log = logging.getLogger("motor.broll_frase")

RE_MOMENTO = re.compile(r"^M[0-9]{2,3}\.[0-9]+$")
CRUZA_MAX = 0.5               # momento que cruza mais que isto de um já usado (mesmo clipe) conta como repetido
FOLGA_QUADRO_S = 1.5          # sem momento que cruze o plano achado: o que contém o quadro achado, com esta folga
ARQ_RASTRO = "projetos/{p}/broll_frase.json"


def nota_apoio() -> float:
    """A nota mínima do apoio por frase (EDITOR_BROLL_NOTA_APOIO troca; inválido vale a medida)."""
    from motor.etapas import broll_busca as BR
    try:
        return float(os.environ.get("EDITOR_BROLL_NOTA_APOIO", "") or BR.NOTA_APOIO)
    except ValueError:
        return BR.NOTA_APOIO


# ================================================================ 1. o índice na leitura do material
@contextlib.contextmanager
def _trava_do_projeto(cfg, projeto: str, espera_s: float = 600.0):
    """Um indexador por projeto nesta máquina: duas análises terminando juntas não gravam o índice uma por cima da outra."""
    arq = pathlib.Path(cfg.dados) / "tmp" / "broll" / f"{projeto}.lock"
    fh = None
    try:
        import fcntl
        arq.parent.mkdir(parents=True, exist_ok=True)
        fh = open(arq, "w")  # noqa: SIM115 - fica aberto enquanto a trava vale
        fim = time.time() + espera_s
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= fim:
                    raise TimeoutError("outro indexador de b-roll ocupou o projeto") from None
                time.sleep(0.5)
        yield
    finally:
        if fh is not None:
            with contextlib.suppress(Exception):
                fh.close()


def _analises(arm, projeto: str) -> list[dict]:
    out = []
    for k in sorted(arm.listar(f"derivados/{projeto}/")):
        if k.endswith("/analise.json"):
            try:
                out.append(arm.ler_json(k))
            except Exception:  # noqa: BLE001, S112 - análise ilegível fica fora do índice
                continue
    return out


ESPERA_TRAVA_S = 20.0          # fecho da onda 8: outro indexador no projeto? a análise não fica presa atrás dele (era 600 s)


def indexar_na_leitura(cfg, arm, projeto: str, *, analises: list[dict] | None = None, progresso=None, vetorizador=None,
                       espera_s: float | None = None) -> dict:
    """Índice de b-roll do projeto feito na leitura do material. `arm` = etapas/armazem_b.Armazem (ou equivalente com
    `caminho`, `listar`, `ler_json`, `gravar_bytes`, `gravar_json`). Devolve {"feito": bool, "motivo": texto, ...relatório}.
    Nunca levanta: sem modelo, sem memória, sem análise ou com qualquer erro, `feito` é False e o motivo diz por quê."""
    t0 = time.time()
    try:
        from motor.etapas import broll_busca as BR
        if os.environ.get("EDITOR_BROLL_NA_LEITURA", "1") == "0":
            return {"feito": False, "motivo": "índice na leitura desligado (EDITOR_BROLL_NA_LEITURA=0)"}
        if vetorizador is None and not BR.disponivel(cfg):
            return {"feito": False, "motivo": "modelo de busca por imagem (SigLIP 2) fora do volume: o apoio por frase fica desligado"}
        ans = analises if analises is not None else _analises(arm, projeto)
        if not ans:
            return {"feito": False, "motivo": "nenhuma análise pronta ainda"}
        try:
            with _trava_do_projeto(cfg, projeto, ESPERA_TRAVA_S if espera_s is None else float(espera_s)):
                rel = BR.indexar_projeto(cfg, arm, projeto, ans, vetorizador=vetorizador, progresso=progresso)
        except TimeoutError:
            # o índice é incremental: quem está com a trava (ou a próxima análise, ou a etapa do catálogo) cobre este clipe
            return {"feito": False, "motivo": "outro indexador de b-roll está com o projeto; este clipe entra na próxima passada",
                    "segundos": round(time.time() - t0, 2)}
        return {"feito": True, "motivo": "", **rel, "segundos": round(time.time() - t0, 2)}
    except Exception as e:  # noqa: BLE001 - o índice é a mais: a leitura do material nunca cai por causa dele
        log.warning("índice de b-roll de %s não foi feito (%s: %s)", projeto, type(e).__name__, e)
        return {"feito": False, "motivo": f"{type(e).__name__}: {str(e)[:200]}", "segundos": round(time.time() - t0, 2)}


# ================================================================ 2. apoio por frase, antes do resolvedor
# 17/12 (frente de tempo): cada busca nova sobe um processo filho com o SigLIP (segundos a dezenas de segundos). No ULTRA a
# mesma frase era buscada pelo resolvedor de cada diretor, do crítico e da direção seguinte do mesmo projeto. A resposta crua
# (antes da nota mínima, que é aplicada sempre na saída) fica na memória do processo por MEMO_TTL_S.
MEMO_TTL_S = 3600
MEMO_MAX = 2000
_MEMO: dict = {}


def _guardar_memo(chave, achados: list) -> None:
    if len(_MEMO) >= MEMO_MAX:
        for k in sorted(_MEMO, key=lambda k: _MEMO[k][0])[: MEMO_MAX // 4]:
            del _MEMO[k]
    _MEMO[chave] = (time.monotonic(), [dict(h) for h in achados if isinstance(h, dict)])


def _assin_indices(arm, p: str, acervo: bool, BR) -> tuple:
    """Revisão 17/12: assinatura dos índices que a busca lê (vetores do projeto e, com `acervo`, do acervo). Fonte nova
    indexada ou acervo que cresceu mudam o arquivo de vetores, a chave da memória muda e a frase é buscada de novo (antes a
    memória de 1 h devolvia a busca velha, sem os planos da fonte nova)."""
    prov = getattr(arm, "provedor", None)
    out = []
    for pref in [BR.prefixo_projeto(p)] + ([BR.CHAVE_ACERVO] if acervo else []):
        k = f"{pref}/vetores.npy"
        try:
            if prov is not None and getattr(prov, "s3", None) is not None:
                out.append((k, int(prov.tamanho(k))))
            else:
                st = arm.caminho(k).stat()
                out.append((k, int(st.st_size), int(st.st_mtime_ns)))
        except Exception:  # noqa: BLE001 - índice ainda não existe (ou não leu): vale como «ausente»
            out.append((k, None))
    return tuple(out)


def buscador(arm, ctx, *, acervo: bool = True, vetorizador=None):
    """`buscar(frases) -> {frase: [achados]}` para o apoio por frase, ou None sem o modelo nesta máquina. Achado abaixo da
    nota mínima do apoio não volta. Frase que a etapa do catálogo já buscou (projetos/<p>/broll.json) não roda o modelo de
    novo; frase nova busca no material do projeto e, com `acervo`, no acervo de b-roll. Erro levanta para quem chama."""
    from motor.etapas import broll_busca as BR
    cfg, p = ctx.cfg, ctx.projeto
    try:
        if vetorizador is None and not BR.disponivel(cfg):
            return None
    except Exception:  # noqa: BLE001
        return None

    def buscar(frases: list[str]) -> dict:
        frases = [f for f in dict.fromkeys(str(x).strip() for x in frases) if f]
        piso = nota_apoio()
        try:
            feito = (arm.ler_json(f"projetos/{p}/broll.json", padrao={}) or {}).get("achados") or {}
        except Exception:  # noqa: BLE001
            feito = {}
        out = {f: list(feito[f]) for f in frases if isinstance(feito.get(f), list) and feito[f]}
        agora = time.monotonic()
        assin = _assin_indices(arm, p, acervo, BR) if vetorizador is None and [f for f in frases if f not in out] else None
        for f in frases:                    # 17/12: frase já buscada neste projeto (outro diretor, o crítico, a direção anterior)
            ent = _MEMO.get((p, acervo, assin, f)) if f not in out and assin is not None else None
            if ent and agora - ent[0] < MEMO_TTL_S:
                out[f] = [dict(h) for h in ent[1]]
        novas = [f for f in frases if f not in out]
        if novas:
            achou = BR.buscar(cfg, arm, novas, projeto=p, acervo=acervo, vetorizador=vetorizador)
            out.update(achou)
            if vetorizador is None and assin is not None:   # vetorizador de fora (testes, bancada) não entra na memória
                for f in novas:
                    if isinstance(achou.get(f), list):
                        _guardar_memo((p, acervo, assin, f), achou[f])
        return {f: [h for h in out.get(f) or [] if isinstance(h, dict) and float(h.get("nota") or 0.0) >= piso] for f in frases}
    return buscar


def momentos_usados(d: dict) -> set[str]:
    """Todo momento do catálogo (M03.2) citado em qualquer lugar da direção: cobertura, `fundo_de`, planos, transições."""
    usados: set[str] = set()

    def andar(x):
        if isinstance(x, dict):
            for v in x.values():
                andar(v)
        elif isinstance(x, list):
            for v in x:
                andar(v)
        elif isinstance(x, str) and RE_MOMENTO.match(x):
            usados.add(x)
    andar(d if isinstance(d, dict) else {})
    return usados


def _indice_momentos(catalogo: dict) -> tuple[dict, dict]:
    """({arquivo: clipe}, {id do momento: (arquivo, t0, t1)})."""
    por_arq, por_id = {}, {}
    for c in (catalogo or {}).get("clipes") or []:
        if not isinstance(c, dict):
            continue
        por_arq[c.get("arquivo")] = c
        for m in c.get("momentos") or []:
            try:
                por_id[m["id"]] = (c.get("arquivo"), float(m.get("t0", 0)), float(m.get("t1", 0)))
            except (KeyError, TypeError, ValueError):
                continue
    return por_arq, por_id


def _repete(arquivo, a: float, b: float, usados: set, por_id: dict) -> bool:
    """O trecho [a, b] do arquivo cruza mais que CRUZA_MAX de um momento já usado do mesmo clipe?"""
    dur = max(1e-6, b - a)
    for mid in usados:
        arq, ua, ub = por_id.get(mid, (None, 0.0, 0.0))
        if arq != arquivo:
            continue
        if (min(b, ub) - max(a, ua)) / min(dur, max(1e-6, ub - ua)) > CRUZA_MAX:
            return True
    return False


def momento_do_achado(catalogo: dict, achados: list, usados: set, *, piso: float | None = None) -> tuple[dict | None, dict | None, str]:
    """(momento do catálogo, achado, motivo se não achou). Só material do projeto, só achado com nota >= piso, e nunca um
    momento já usado (nem um que cruza um usado). O melhor achado vem primeiro; dentro dele, o momento que mais cobre o plano."""
    piso = nota_apoio() if piso is None else float(piso)
    por_arq, por_id = _indice_momentos(catalogo)
    viu_fraco = viu_repetido = viu_fora = viu_fala = False
    for h in sorted((x for x in achados or [] if isinstance(x, dict)), key=lambda x: -float(x.get("nota") or 0.0)):
        if h.get("origem", "projeto") != "projeto":
            continue
        try:
            nota = float(h.get("nota") or 0.0)
            t0, t1 = float(h["t0"]), float(h["t1"])
            tq = h.get("tq")
            tq = float(tq[0] if isinstance(tq, (list, tuple)) and tq else (tq if tq is not None else (t0 + t1) / 2))
        except (KeyError, TypeError, ValueError):
            continue
        if nota < piso:
            viu_fraco = True
            continue
        clipe = por_arq.get(h.get("clipe"))
        if not clipe:
            viu_fora = True
            continue
        melhor = None
        for m in clipe.get("momentos") or []:
            try:
                a, b = float(m.get("t0", 0)), float(m.get("t1", 0))
            except (TypeError, ValueError):
                continue
            cruza = min(t1, b) - max(t0, a)
            perto = 0.0 if a <= tq <= b else -min(abs(tq - a), abs(tq - b))
            if cruza <= 0 and perto < -FOLGA_QUADRO_S:
                continue
            if str(m.get("tipo") or "").startswith("fala"):
                # 16/12 (fecho da onda 8, achado do revisor): momento de FALA não serve de imagem de apoio escolhida sem
                # ninguém ver. Sobre a voz de outra fala a boca aparece mexendo fora de sincronia, e nenhuma conferência
                # mede isso ainda. O diretor continua podendo pedir o momento pelo `m`, vendo a descrição dele.
                viu_fala = True
                continue
            if m.get("id") in usados or _repete(h.get("clipe"), a, b, usados, por_id):
                viu_repetido = True
                continue
            chave = (cruza > 0, round(max(cruza, 0.0), 3), perto)
            if melhor is None or chave > melhor[0]:
                melhor = (chave, m)
        if melhor is not None:
            return melhor[1], h, ""
        if not viu_repetido and not viu_fala:
            viu_fora = True
    if viu_repetido:
        return None, None, "a imagem que serve já está em outro ponto do filme (plano não se repete)"
    if viu_fala:
        return None, None, "a imagem que serve é um momento de fala (a boca apareceria fora de sincronia com a voz)"
    if viu_fraco:
        return None, None, f"nenhuma imagem do material serve (a melhor ficou abaixo da nota mínima {piso:.2f})".replace(".", ",")
    if viu_fora:
        return None, None, "nenhuma imagem do material serve (o plano achado não está em nenhum momento do catálogo)"
    return None, None, "nenhuma imagem do material serve"


def _do_acervo(achados: list, piso: float) -> dict | None:
    for h in sorted((x for x in achados or [] if isinstance(x, dict) and x.get("origem") == "acervo"), key=lambda x: -float(x.get("nota") or 0.0)):
        if float(h.get("nota") or 0.0) >= piso:
            return {"id": h.get("clipe"), "t0": h.get("t0"), "t1": h.get("t1"), "nota": h.get("nota")}
    return None


def apoio_por_frase(d: dict, catalogo: dict | None, buscar=None, *, piso: float | None = None) -> list[dict]:
    """Cada cobertura com `busca` e sem `m` ganha o `m` do momento do catálogo que cobre o melhor plano achado (fonte e
    intervalo ficam no rastro: clipe do catálogo, t0, t1 e nota). A `busca` fica no item. Sem achado bom, sem buscador
    (modelo ausente) ou com erro na busca: o item SAI da cobertura e o motivo volta no rastro. Muda `d` no lugar.
    Devolve o rastro [{bloco, busca, m, clipe, fonte, t0, t1, nota, motivo, acervo?}] (mesmo formato da direção)."""
    rastro: list[dict] = []
    if not isinstance(d, dict):
        return rastro
    pend = [(b, c) for b in d.get("blocos") or [] if isinstance(b, dict)
            for c in b.get("cobertura") or [] if isinstance(c, dict) and not c.get("m")]
    if not pend:
        return rastro
    piso = nota_apoio() if piso is None else float(piso)
    frases = list(dict.fromkeys(f for _, c in pend for f in [str(c.get("busca") or "").strip()] if f))
    achados: dict = {}
    falha = "" if callable(buscar) else "a busca por imagem não está disponível nesta máquina"
    if frases and callable(buscar):
        try:
            achados = buscar(frases) or {}
        except Exception as e:  # noqa: BLE001 - modelo ausente, memória, tempo: o apoio por frase sai, o filme segue
            falha = f"a busca por imagem falhou ({type(e).__name__})"
    usados = momentos_usados(d)
    arq_de = {c.get("arquivo"): c.get("id") for c in (catalogo or {}).get("clipes") or [] if isinstance(c, dict)}
    for b, c in pend:
        frase = str(c.get("busca") or "").strip()
        if not frase:
            b["cobertura"] = [x for x in b["cobertura"] if x is not c]
            rastro.append({"bloco": b.get("id"), "busca": None, "m": None,
                           "motivo": f"cobertura sem `m` e sem `busca` no bloco {b.get('id')}: o item saiu"})
            continue
        m, h, porque = (None, None, falha) if falha else momento_do_achado(catalogo or {}, achados.get(frase) or [], usados, piso=piso)
        if m is not None:
            c["m"] = m["id"]
            usados.add(m["id"])
            rastro.append({"bloco": b.get("id"), "busca": frase, "m": m["id"], "clipe": h.get("clipe"), "fonte": arq_de.get(h.get("clipe")),
                           "t0": h.get("t0"), "t1": h.get("t1"), "nota": h.get("nota"), "motivo": ""})
            continue
        b["cobertura"] = [x for x in b["cobertura"] if x is not c]
        item = {"bloco": b.get("id"), "busca": frase, "m": None,
                "motivo": f"apoio por frase «{frase}» no bloco {b.get('id')}: {porque or 'nenhuma imagem do material serve'}; o item saiu e o bloco segue"}
        ac = _do_acervo(achados.get(frase) or [], piso)
        if ac:
            item["acervo"] = ac
            item["motivo"] += f" (o acervo de b-roll tem imagem para a frase, {ac['id']}: sugestão registrada)"
        rastro.append(item)
    return rastro


def passo(arm, ctx, d: dict, catalogo: dict | None, *, buscar=None, versao: str | None = None, interna: bool = True) -> list[dict]:
    """O passo inteiro, para quem dirige: buscador desta máquina, `apoio_por_frase`, o rastro gravado em
    projetos/<p>/broll_frase.json e o que saiu sem imagem na fila de geração (b-roll por IA, só anotado). Nunca levanta:
    em qualquer falha a direção fica como `apoio_por_frase` a deixou (item sem imagem fora, com aviso)."""
    rastro: list[dict] = []
    try:
        fn = buscar if buscar is not None else buscador(arm, ctx)
        rastro = apoio_por_frase(d, catalogo, fn)
    except Exception as e:  # noqa: BLE001
        log.warning("apoio por frase de %s não rodou (%s)", getattr(ctx, "projeto", "?"), e)
        with contextlib.suppress(Exception):
            rastro = apoio_por_frase(d, catalogo, None)
    if not rastro:
        return rastro
    p = getattr(ctx, "projeto", None)
    with contextlib.suppress(Exception):
        arm.gravar_json(ARQ_RASTRO.format(p=p), {"quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                                  "nota_minima": nota_apoio(), "itens": rastro})
    sem = [x for x in rastro if x.get("busca") and not x.get("m")]
    if sem:
        with contextlib.suppress(Exception):
            from motor.ferramentas import fila_geracao as FG
            prov = getattr(arm, "provedor", None) or arm
            FG.pedidos_do_filme(ctx.cfg, prov, p, versao, {"origem": {"broll_busca": sem}, "trilha": {"chave": "-"}}, interna=interna)
    return rastro
