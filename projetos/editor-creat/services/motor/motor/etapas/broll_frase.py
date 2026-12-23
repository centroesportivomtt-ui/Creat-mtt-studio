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
     aqui; fica no rastro (`acervo`) como sugestão registrada;
   - 22/12, DE FORA DO PROJETO (motor/apoio_externo): a frase que o material não ilustra é procurada em banco de imagem com
     licença comercial. O achado do material continua vencendo. O de fora vira `apoio` (a ficha: de onde veio, licença, medidas)
     ao lado de um `m` reservado (M900.1...), que o resolvedor monta como fonte `origem: "apoio"`. O arquivo só é baixado no
     fim, por `materializar_apoio`, para o que ficou no filme (os diretores rivais do ULTRA não baixam nada).
   O que saiu sem imagem vira pedido na fila de geração (b-roll por IA), sem travar nada (ferramentas/fila_geracao).

`buscador(arm, ctx)` devolve `buscar(frases) -> {frase: [achados]}` no contrato que a direção usa (direcao.buscar_broll),
já com a nota mínima aplicada, e None quando não há modelo nesta máquina. `apoio_por_frase` tem a mesma assinatura e o mesmo
rastro de `direcao.apoio_por_frase` ([{bloco, busca, m, clipe, t0, t1, nota, motivo}]): quem dirige troca uma chamada pela
outra sem mudar mais nada. Tudo aqui é local e custa US$ 0; cada indexação e cada busca são registradas pelo broll_busca.
"""
from __future__ import annotations

import contextlib
import json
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


def apoio_de_fora(arm, ctx, *, pedido: dict | None = None, recado: str | None = None, vetorizador=None):
    """22/12: o serviço de apoio de fora do projeto (motor/apoio_externo.servico.Apoio), ou None: desligado, sem o SigLIP nesta
    máquina (sem ele ninguém confere se a imagem é a da frase) ou proibido pelo pedido do dono. Nunca levanta."""
    try:
        from motor import apoio_externo as AE
        from motor.apoio_externo.servico import Apoio
        from motor.etapas import broll_busca as BR
        if not AE.ligado() or (vetorizador is None and not BR.disponivel(ctx.cfg)):
            return None
        if pedido is None and hasattr(arm, "pedido"):
            pedido = arm.pedido(ctx.projeto)
        a = Apoio(ctx.cfg, arm, ctx.projeto, pedido=pedido, recado=recado, vetorizador=vetorizador)
        porque = a.proibido()
        if porque:
            log.info("apoio de fora não roda em %s: %s", ctx.projeto, porque)
            return None
        return a
    except Exception as e:  # noqa: BLE001 - o apoio é a mais: a direção segue só com o material
        log.warning("apoio de fora indisponível (%s: %s)", type(e).__name__, e)
        return None


# 22/12: o recorte que tira o rosto do quadro mostra produto e mãos, ou só um tronco sem cabeça? Medido com o SigLIP 2 do servidor em 48
# recortes de 8 quadros reais do açougue: a diferença entre a melhor semelhança de MOSTRA e a de NAO_MOSTRA põe em cima (0,021 a 0,038)
# carne, peru e mãos na bancada, e embaixo (-0,014 a -0,068) jaleco, barriga e calça. O piso é conserto_local.REENQUADRE_NOTA_MIN.
MOSTRA = ("close-up of hands holding a product", "close-up of raw meat", "close-up of food on a counter", "a product on a table")
NAO_MOSTRA = ("a person's torso with the head cropped out", "a white shirt", "close-up of clothes", "an empty floor")


def juiz_de_recorte(cfg, fontes, *, formato: dict | None = None, vetorizador=None):
    """`olhar(plano, [(zoom, cx, cy)]) -> [nota]` para `conserto_local.reenquadrar_sem_boca`, ou None sem o modelo nesta máquina."""
    from motor.etapas import broll_busca as BR
    try:
        if vetorizador is None and not BR.disponivel(cfg):
            return None
    except Exception:  # noqa: BLE001
        return None

    def olhar(p: dict, janelas: list) -> list[float]:
        import tempfile

        import cv2
        import numpy as np
        meio = float(p["s0"]) + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0) / 2 - fontes.offset(p["fonte"])
        q = BR.ler_quadros(str(fontes.video(p["fonte"])), [meio], lado=1440)[0]
        if q is None:
            raise ValueError("o quadro da fonte não se lê")
        h, w = q.shape[:2]
        r = float((formato or {}).get("w", 1080)) / float((formato or {}).get("h", 1920))
        bw, bh = (w, w / r) if w / h <= r else (h * r, h)
        with tempfile.TemporaryDirectory(prefix="recorte_") as tmp:
            arqs = []
            for k, (z, cx, cy) in enumerate(janelas):
                x0, y0 = max(0, int(cx * w - bw / z / 2)), max(0, int(cy * h - bh / z / 2))
                arqs.append(f"{tmp}/{k}.jpg")
                cv2.imwrite(arqs[-1], q[y0:y0 + max(8, int(bh / z)), x0:x0 + max(8, int(bw / z))])
            vz = vetorizador or BR.Vetorizador(cfg)
            textos = [*MOSTRA, *NAO_MOSTRA]
            vi, vt = vz._rodar(arqs, textos) if hasattr(vz, "_rodar") else (vz.imagens(arqs), vz.textos(textos))
        s = np.asarray(vt) @ np.asarray(vi).T
        return [float(x) for x in s[:len(MOSTRA)].max(axis=0) - s[len(MOSTRA):].max(axis=0)]
    return olhar


def buscador(arm, ctx, *, acervo: bool = True, vetorizador=None, fora=None):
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
    buscar.fora = fora                      # 22/12: o apoio de fora vai junto com a busca do material (quem dirige passa um só)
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


def _produtos_do_bloco(b: dict) -> list[str]:
    return [f"{p.get('nome') or ''} {p.get('na_palavra') or ''}" for p in b.get("produtos") or [] if isinstance(p, dict)]


def _limpar_apoio(d: dict, catalogo: dict | None, fora) -> list[dict]:
    """22/12: a ficha do apoio de fora é do editor. A que não confere (o modelo copiou pela metade, é de outro projeto, o
    arquivo sumiu) sai, e a frase volta a ser procurada; `m` reservado sem ficha também sai.
    22/12 (açougue v15: a direção já paga trazia a mesa com velas presa a «ceia», e a prateleira de hoje não responde «ceia» com ela):
    a ficha inteira que a prateleira de HOJE não escolheria para a busca NÃO ENTRA, e a frase não é procurada de novo: o item sai da
    cobertura e fica quem fala (o pedido da produção; procurar de novo punha outra imagem no mesmo lugar, o rótulo de outra coisa saía
    da tela outra vez e o encaixe grátis podia ir à rede atrás de banco de fora). -> os itens do rastro, com o porquê."""
    from motor.apoio_externo import fonte as AF
    recusadas: list[dict] = []
    for b in d.get("blocos") or []:
        saem: list = []
        for c in (b.get("cobertura") or []) if isinstance(b, dict) else []:
            if not isinstance(c, dict):
                continue
            reservado = bool(AF.RE_M.match(str(c.get("m") or "")))
            f = c.get("apoio")
            if f is not None:
                # vale a ficha GUARDADA pelo editor, inteira: medida, licença, autor e página nunca vêm do texto do modelo
                boa = None if not reservado else (fora.conferir(f) if fora is not None else (f if AF.valida(f) else None))
                porque = AF.nao_serve_mais(boa, palavra=c.get("na_palavra"), produtos=_produtos_do_bloco(b)) if boa is not None else ""
                if porque:
                    busca = str(c.get("busca") or boa.get("busca") or "")[:40]
                    recusadas.append({"bloco": b.get("id"), "busca": busca or None, "m": None,
                                      "motivo": f"apoio de fora «{busca}» no bloco {b.get('id')}: a imagem guardada "
                                                f"({boa.get('ref') or boa.get('id')}) não entra de novo ({porque}); fica quem fala"})
                    saem.append(c)
                    continue
                if boa is None:
                    c.pop("apoio")
                else:
                    c["apoio"] = boa
            if reservado and "apoio" not in c:
                c.pop("m")
            if not c.get("m") and not c.get("busca") and c.get("busca_en"):
                c["busca"] = c["busca_en"]
        if saem:
            b["cobertura"] = [x for x in b["cobertura"] if not any(x is y for y in saem)]
    return recusadas


def _fala_de(catalogo: dict | None, fid) -> str:
    return next((str(f.get("texto") or "") for c in (catalogo or {}).get("clipes") or [] if isinstance(c, dict)
                 for f in c.get("falas") or [] if isinstance(f, dict) and f.get("id") == fid), "") if fid else ""


def apoio_por_frase(d: dict, catalogo: dict | None, buscar=None, *, piso: float | None = None, fora=None) -> list[dict]:
    """Cada cobertura com `busca` e sem `m` ganha o `m` do momento do catálogo que cobre o melhor plano achado (fonte e
    intervalo ficam no rastro: clipe do catálogo, t0, t1 e nota). A `busca` fica no item. Sem achado bom, sem buscador
    (modelo ausente) ou com erro na busca: o item SAI da cobertura e o motivo volta no rastro. Muda `d` no lugar.
    Devolve o rastro [{bloco, busca, m, clipe, fonte, t0, t1, nota, motivo, acervo?, apoio?}] (mesmo formato da direção).
    22/12: o que o material não mostra é procurado de fora (`fora`, ou `buscar.fora`); achado de fora entra com `apoio`."""
    rastro: list[dict] = []
    if not isinstance(d, dict):
        return rastro
    fora = fora if fora is not None else getattr(buscar, "fora", None)
    rastro += _limpar_apoio(d, catalogo, fora) or []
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
    sem: list[tuple[dict, dict, dict]] = []                       # 22/12: (bloco, cobertura, item do rastro) sem imagem no material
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
        sem.append((b, c, item))
    if sem and fora is not None:
        _buscar_fora(d, catalogo, sem, fora)
    return rastro


def _buscar_fora(d: dict, catalogo: dict | None, sem: list, fora) -> None:
    """22/12: a frase sem imagem no material vira apoio de banco. O item volta para o lugar dele na cobertura."""
    from motor.apoio_externo import fonte as AF
    usados = {str(c["apoio"].get("id")) for b in d.get("blocos") or [] if isinstance(b, dict) for c in b.get("cobertura") or []
              if isinstance(c, dict) and isinstance(c.get("apoio"), dict)}
    try:
        res = fora.achar([{"busca": c.get("busca"), "busca_en": c.get("busca_en"), "origem_ok": c.get("origem_ok"),
                           "palavra": c.get("na_palavra"), "fala": _fala_de(catalogo, c.get("sobre")),
                           "produtos": [f"{p.get('nome') or ''} {p.get('na_palavra') or ''}" for p in b.get("produtos") or [] if isinstance(p, dict)]}
                          for b, c, _ in sem], usados)
    except Exception as e:  # noqa: BLE001 - o serviço já não levanta; se levantar, o filme segue como antes de 22/12
        log.warning("apoio de fora não rodou (%s: %s)", type(e).__name__, e)
        return
    ms = momentos_usados(d)
    for (b, c, item), (f, motivo) in zip(sem, res):
        if f is None:
            if motivo:
                item["motivo"] += f"; de fora: {motivo}"
            continue
        c["m"], c["apoio"] = AF.m_livre(ms), f
        ms.add(c["m"])
        b["cobertura"].append(c)
        por_texto = f.get("escolha") == "texto"
        item.update({"m": c["m"], "fonte": AF.fonte_id(f), "t0": 0.0, "t1": f["dur"], "nota": f.get("nota"),
                     "motivo": f"apoio de fora «{str(c.get('busca'))[:60]}»: escolhido pelo título do banco (o modelo que confere a imagem estava "
                               "ocupado ou sem memória); vale olhar" if por_texto else "",
                     "apoio": {"id": f["id"], "provedor": f["provedor"], "licenca": f["licenca"], "pagina": f.get("pagina")}})
        item.pop("acervo", None)


# ================================================================ 3. o apoio de fora no EDL (22/12)
APOIO_A_CADA_S, APOIO_ABRE_S, APOIO_LONGE_S, PALAVRAS_POR_S = 6.0, 6.0, 2.5, 2.8      # o aprovado mostra um apoio a cada 8 a 9 s; o começo é de quem fala


def oferecer_apoio(d: dict, catalogo: dict | None, fora) -> list[dict]:
    """23/12 (açougue: 4 imagens em 72 s, e nenhuma de comida nos 22 s da abertura; o aprovado mostra 10): onde a direção nova deixa a fala
    correr sem imagem, a coisa que ela nomeia ganha a da prateleira da casa. Só a prateleira: sem banco de fora e sem imagem paga. Muda `d` no
    lugar; -> rastro no formato de `apoio_por_frase`."""
    from motor.apoio_externo import fonte as AF
    from motor.apoio_externo import prateleira, regras
    from motor.etapas.elementos import SERIAS
    from motor.etapas.produto_falado import _nomes_de_produto
    blocos = [b for b in d.get("blocos") or [] if isinstance(b, dict)]
    ja = [c for b in blocos for c in b.get("cobertura") or [] if isinstance(c, dict)]
    if fora is None or fora.proibido() or d.get("linguagem") in SERIAS or not (d.get("tipo_video") == "anuncio" or any(c.get("apoio") for c in ja)):
        return []
    textos = {f["id"]: str(f.get("texto") or "") for c in (catalogo or {}).get("clipes") or [] for f in c.get("falas") or []}
    limpo = lambda t: [regras.norm(w).strip(".,;:!?…") for w in str(t or "").split()]      # noqa: E731

    def acha(ws: list, frase, i0: int = 0) -> int | None:
        fr = limpo(frase)
        return next((i for i in range(i0, len(ws) - len(fr) + 1) if ws[i:i + len(fr)] == fr), None) if fr else None
    # a linha do tempo estimada pelas palavras: (bloco, fala, palavras ditas, começo) e onde já há imagem, efeito ou o nome do produto
    linha, cheios, t = [], [], 0.0
    for b in blocos:
        for fd in b.get("falas") or []:
            ws = textos.get(fd.get("id"), "").split()
            ini = acha(limpo(" ".join(ws)), fd.get("de")) or 0
            fim = acha(limpo(" ".join(ws)), fd.get("ate"), ini)
            ws = ws[ini:fim + len(limpo(fd.get("ate"))) if fim is not None else None]
            linha.append((b, fd, ws, t))
            for c in [*(b.get("cobertura") or []), *(b.get("efeitos") or [])]:
                if isinstance(c, dict) and c.get("sobre") == fd.get("id"):
                    cheios.append((t + (acha(limpo(" ".join(ws)), c.get("na_palavra")) or 0) / PALAVRAS_POR_S, bool(c.get("apoio"))))
            cheios += [(t + k / PALAVRAS_POR_S, False) for x in b.get("texto_tela") or [] if isinstance(x, dict) and _nomes_de_produto(str(x.get("texto") or ""))
                       for k in [acha(limpo(" ".join(ws)), x.get("na_palavra"))] if k is not None]
            t += len(ws) / PALAVRAS_POR_S
    vistos = {str(c["apoio"].get("id")) for c in ja if isinstance(c.get("apoio"), dict)}
    ditas = {x for c in ja for x in prateleira.conceitos_de(f"{c.get('busca') or ''} {c.get('na_palavra') or ''}")}
    ms, rastro = momentos_usados(d), []
    for b, fd, ws, t0 in linha[:-1]:                           # a última fala é a despedida: fica com quem fala
        if fd.get("imagem") == "cobertura" or fd.get("fundo_de") or regras.fala_de_oferta(" ".join(ws)):
            continue
        produtos = [f"{p.get('nome') or ''} {p.get('na_palavra') or ''}" for p in b.get("produtos") or [] if isinstance(p, dict)]
        k = 0
        while k < len(ws):
            n = next((n for n in (3, 2, 1) if k + n <= len(ws) and (regras.nome_composto(ws[k:k + n]) if n > 1 else regras.coisa_concreta(ws[k]))), 0)
            frase, t = " ".join(ws[k:k + n]).strip(".,;:!?…"), t0 + k / PALAVRAS_POR_S
            k += max(1, n)
            if not n or t < APOIO_ABRE_S or any(abs(t - x) < (APOIO_A_CADA_S if apoio else APOIO_LONGE_S) for x, apoio in cheios):
                continue
            x = prateleira.busca_na_fala(frase)
            cs = set(prateleira.conceitos_de(x["busca"])) if x else set()
            if not x or cs & ditas or regras.so_a_gravacao(f"{x['busca']} {x['busca_en']}", fora.pedido, produtos):
                continue
            f = fora._na_prateleira({**x, "palavra": frase, "fala": " ".join(ws), "produtos": produtos}, vistos)
            if f is None:
                continue
            c = {"m": AF.m_livre(ms), "apoio": f, "sobre": fd["id"], "dur": 1.6, "efeito": "nenhum", "na_palavra": frase, **x}
            b.setdefault("cobertura", []).append(c)
            ms.add(c["m"])
            vistos.add(str(f["id"]))
            ditas |= cs
            cheios.append((t, True))
            rastro.append({"bloco": b.get("id"), "busca": x["busca"], "m": c["m"], "fonte": AF.fonte_id(f), "t0": 0.0, "t1": f["dur"], "nota": f.get("nota"),
                           "motivo": f"imagem da casa oferecida em «{frase}» ({b.get('id')}): a fala corria sem imagem de apoio",
                           "apoio": {"id": f["id"], "provedor": f["provedor"], "licenca": f["licenca"], "pagina": f.get("pagina")}})
    return rastro


def _tirar_do_filme(edl: dict, fid: str, motivo: str) -> list[str]:
    """O arquivo de fora não veio: a tela volta para quem fala no trecho dele; sem ninguém falando ali, o plano vizinho segue."""
    from motor.etapas import conserto_local as CL
    fora = [p["id"] for p in edl.get("planos") or [] if p.get("fonte") == fid]
    for pid in fora:
        CL.tirar_plano(edl, pid)
    planos = edl["planos"] = sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))
    for p in [p for p in planos if p.get("fonte") == fid]:          # as pontas sem fala (ou o plano sem ninguém falando por baixo)
        i = planos.index(p)
        if i > 0 and planos[i - 1].get("fonte") != fid:
            planos[i - 1]["t1"] = p["t1"]
        elif i + 1 < len(planos):
            nx = planos[i + 1]
            nx["s0"] = round(max(0.0, float(nx["s0"]) - (float(nx["t0"]) - float(p["t0"])) * float(nx.get("vel", 1.0) or 1.0)), 4)
            nx["t0"] = p["t0"]
        else:
            continue
        del planos[i]
    if not any(p.get("fonte") == fid for p in planos):
        (edl.get("fontes") or {}).pop(fid, None)
    return [f"apoio de fora no plano {pid} não entrou ({motivo}); a tela segue com quem fala" for pid in fora]


TEXTO_DE_TELA_S = 2.2        # o tempo do rótulo nos modelos de vídeo (memoria/modelos/*.json, texto_tela.dur)


def _devolver_texto(edl: dict, t0s: list[float]) -> list[str]:
    """O texto de tela que saiu mais cedo para a imagem entrar (`resolvedor._texto_cede_ao_apoio`) volta inteiro: o `ate` gravado em
    `origem.texto_cedeu` ou, no filme de antes de 22/12, o tempo do rótulo. Nunca passa por cima do texto seguinte da mesma caixa."""
    from motor.etapas import camadas as CAM
    cedeu = {str(x.get("id")): x for x in (edl.get("origem") or {}).get("texto_cedeu") or [] if isinstance(x, dict)}
    notas = []
    for c in edl.get("motion") or []:
        if not str(c.get("id") or "").startswith("texto_") or not any(abs(float(c["ate"]) - t) < 0.002 for t in t0s):
            continue
        antes = float(c["ate"])
        ate = float((cedeu.get(str(c["id"])) or {}).get("ate") or 0.0) or (float(c["de"]) + TEXTO_DE_TELA_S if c.get("modelo") == "rotulo" else 0.0)
        if ate <= antes + 0.05:
            continue
        ja = {(id(x), id(y)) for x, y in CAM.colisoes(edl)}
        c["ate"] = round(min(ate, float(edl.get("duracao") or ate)), 3)
        for x, y in CAM.colisoes(edl):                           # o texto seguinte da mesma caixa manda: este acaba antes dele
            if (id(x), id(y)) not in ja and c in (x, y):
                outro = y if x is c else x
                c["ate"] = round(max(antes, min(float(c["ate"]), float(outro["de"]) - CAM.FOLGA_COLISAO)), 3)
        if c["ate"] > antes + 0.05:
            pr = c.get("props") or {}
            notas.append(f"texto de tela «{pr.get('titulo') or pr.get('texto') or c['id']}» volta inteiro ({antes:.2f} -> {c['ate']:.2f} s)".replace(".", ","))
    return notas


def apoio_que_nao_serve(edl: dict | None) -> list[str]:
    """22/12 (açougue v16 a v18: o conserto local mexe no EDL de antes e a mesma foto seguia no filme): a imagem da prateleira da casa
    que a prateleira de HOJE não escolheria para a busca do plano sai do EDL; a tela volta para quem fala e o texto de tela que tinha
    saído para ela entrar volta inteiro. EDL sem apoio da prateleira, ou com tudo em ordem: nada muda. Nunca levanta. -> notas."""
    from motor.apoio_externo import fonte as AF
    from motor.apoio_externo import prateleira
    notas: list[str] = []
    try:
        if not isinstance(edl, dict) or not prateleira.ligada():
            return notas
        for fid, f in list((edl.get("fontes") or {}).items()):
            lic = (f or {}).get("licenca") or {}
            if (f or {}).get("origem") != AF.ORIGEM or not str(lic.get("fonte") or "").startswith(prateleira.PROVEDOR):
                continue
            planos = [p for p in edl.get("planos") or [] if p.get("fonte") == fid]
            et = next((p["etiqueta"] for p in planos if isinstance(p.get("etiqueta"), dict)), None)
            if not planos or not et:
                continue                                         # sem a busca do plano não dá para perguntar: fica como está
            porque = prateleira.responde(lic.get("id"), {"busca": et.get("pt"), "busca_en": et.get("en")})
            if not porque:
                continue
            t0s = [float(p["t0"]) for p in planos]
            notas += _tirar_do_filme(edl, fid, f"a imagem guardada de «{str(et.get('pt'))[:40]}» não entra de novo: {porque}")
            notas += _devolver_texto(edl, t0s)
        if notas:
            registrar_apoio(edl)
    except Exception as e:  # noqa: BLE001 - a varredura nova nunca derruba o conserto
        log.warning("a conferência do apoio guardado não rodou (%s: %s)", type(e).__name__, e)
    return notas


def registrar_apoio(edl: dict) -> None:
    """origem.apoio_externo: a lista do que veio de fora, plano a plano, com a licença (o relatório de licenças do filme)."""
    itens = []
    for p in edl.get("planos") or []:
        f = (edl.get("fontes") or {}).get(p.get("fonte")) or {}
        if f.get("origem") == "apoio":
            lic = f.get("licenca") or {}
            itens.append({"plano": p["id"], "t0": p["t0"], "t1": p["t1"], "fonte": p["fonte"], "banco": lic.get("fonte"), "id": lic.get("id"),
                          "autor": lic.get("autor"), "pagina": lic.get("pagina"), "licenca": lic.get("nome"), "licenca_url": lic.get("url")})
    org = edl.setdefault("origem", {})
    if itens:
        org["apoio_externo"] = itens
    else:
        org.pop("apoio_externo", None)


def _trocar_ficha(d: dict | None, edl: dict, f: dict, nova: dict) -> None:
    """O arquivo de fora `f` dá lugar a `nova` (a mesma frase, os mesmos planos): fonte, recorte e cobertura."""
    from motor.apoio_externo import fonte as AF
    velho, fid = AF.fonte_id(f), AF.fonte_id(nova)
    edl["fontes"].pop(velho, None)
    edl["fontes"][fid] = AF.fonte_edl(nova)
    for k, p in enumerate(q for q in edl.get("planos") or [] if q.get("origem") == AF.ORIGEM):
        if p.get("fonte") == velho:
            p["fonte"] = fid
            p["enquadre"] = AF.camera(k, *AF.foco(nova))
    for b in (d or {}).get("blocos") or []:
        for c in b.get("cobertura") or []:
            if isinstance(c.get("apoio"), dict) and AF.fonte_id(c["apoio"]) == velho:
                c["apoio"] = nova


def materializar_apoio(fora, d: dict | None, edl: dict | None) -> list[str]:
    """Baixa e prepara SÓ os arquivos de fora que ficaram no filme escolhido. O que não vier sai do EDL e da direção, com
    aviso; o filme nunca para por isso. Devolve os avisos. EDL sem apoio de fora: nada muda."""
    from motor.apoio_externo import fonte as AF
    if not isinstance(edl, dict) or not any((f or {}).get("origem") == AF.ORIGEM for f in (edl.get("fontes") or {}).values()):
        return []
    fichas = {AF.fonte_id(c["apoio"]): c["apoio"] for b in (d or {}).get("blocos") or [] for c in b.get("cobertura") or []
              if isinstance(c.get("apoio"), dict)}
    avisos: list[str] = []
    for fid in [k for k, f in edl["fontes"].items() if (f or {}).get("origem") == AF.ORIGEM]:
        f = fichas.get(fid)
        try:
            if f is None or fora is None:
                raise RuntimeError("o serviço de apoio não está disponível")
            try:
                fora.materializar(f)
            except Exception:  # noqa: BLE001 - a da prateleira tem irmãs em outro site: uma troca antes de desistir
                nova = fora.outra(f, {x["id"] for x in fichas.values()}) if hasattr(fora, "outra") else None
                if nova is None:
                    raise
                fora.materializar(nova)
                _trocar_ficha(d, edl, f, nova)
                fichas[AF.fonte_id(nova)] = nova
        except Exception as e:  # noqa: BLE001 - rede, cota, arquivo ruim: vira aviso
            avisos += _tirar_do_filme(edl, fid, str(e)[:160])
            for b in (d or {}).get("blocos") or []:
                b["cobertura"] = [c for c in b.get("cobertura") or [] if not (isinstance(c.get("apoio"), dict) and AF.fonte_id(c["apoio"]) == fid)]
    registrar_apoio(edl)
    if avisos:
        av = edl.setdefault("origem", {}).setdefault("avisos", [])
        av.extend(a for a in avisos if a not in av)
    return avisos


def limpar_apoio_substituido(con, arm, p: str, v: str) -> int:
    """O apoio de fora que só versões substituídas usavam sai do armazenamento (o registro .json, de 1 KB, fica: com ele o arquivo volta,
    `garantir_apoio`). Fica o que a versão que vai montar, as entregues, as aprovadas e as que têm trabalho na fila citam, e também o
    que versão nenhuma citou ainda (pode ser de uma direção em curso). EDL que não se lê entre as que ficam: não apaga nada. -> bytes."""
    pref = f"projetos/{p}/apoio/"
    arqs = [k for k in arm.listar(pref) if str(k).endswith(".mp4")]
    if not arqs:
        return 0
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
    aprovadas = set((json.loads(r["dados"] or "{}").get("aprovadas") or {}) if r else ())
    na_fila = {x["alvo"] for x in con.execute("SELECT alvo FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando')", (p,)).fetchall()}
    usa, larga = set(), set()
    for li in con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (p,)).fetchall():
        fica = li["id"] == v or li["estado"] == "entregue" or li["id"] in aprovadas or li["id"] in na_fila
        chave = f"saidas/{p}/{li['id']}/edl.json"
        if not arm.existe(chave):
            continue
        try:
            edl = json.loads(pathlib.Path(arm.caminho_local(chave)).read_text(encoding="utf-8"))
            citadas = {str(f.get("chave")) for f in (edl.get("fontes") or {}).values() if isinstance(f, dict)}
        except (OSError, ValueError, AttributeError):
            if fica:
                return 0
            continue
        (usa if fica else larga).update(citadas)
    apagado = 0
    for k in arqs:
        if k in larga - usa:
            n = arm.tamanho(k)
            arm.apagar(k)
            apagado += n
    return apagado


def garantir_apoio(arm, ctx, edl: dict) -> list[str]:
    """Antes da montagem: arquivo de fora que saiu do disco (versão antiga retomada depois da limpeza) baixa de novo pela ficha guardada
    ao lado dele. Sem ficha, sem rede ou sem espaço: o plano sai e quem fala volta, com aviso. EDL sem apoio de fora: nada muda."""
    from motor.apoio_externo import fonte as AF
    avisos: list[str] = []
    for fid, f in list((edl.get("fontes") or {}).items()):
        chave = str((f or {}).get("chave") or "")
        if (f or {}).get("origem") != AF.ORIGEM or arm.existe(chave):
            continue
        try:
            if not AF.RE_CHAVE.match(chave):
                raise RuntimeError("endereço fora da pasta do apoio")
            from motor.apoio_externo.servico import Apoio
            from motor.etapas.armazem_b import Armazem
            a = Armazem(dados=ctx.cfg.dados, provedor=arm)
            Apoio(ctx.cfg, a, chave.split("/")[1]).materializar((a.ler_json(chave[:-4] + ".json", padrao={}) or {}).get("ficha"))
        except Exception as e:  # noqa: BLE001 - um apoio a menos nunca para o filme
            avisos += _tirar_do_filme(edl, fid, str(e)[:160])
    if avisos:
        registrar_apoio(edl)
        av = edl.setdefault("origem", {}).setdefault("avisos", [])
        av.extend(a for a in avisos if a not in av)
    return avisos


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
