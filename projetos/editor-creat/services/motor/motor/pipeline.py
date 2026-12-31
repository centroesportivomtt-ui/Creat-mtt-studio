"""Encadeamento das etapas. Chamado pelo worker depois que um job termina bem.

Fluxo (ARQUITETURA.md §3):
  arquivo registrado -> ingest(arquivo) -> analise(arquivo)
  [todas as análises prontas + envio fechado + pedido] -> catalogo -> direcao -> montagem(versao) -> qa(versao)
  qa aprovado -> entrega(versao)      qa reprovado -> direcao de novo com o relatório (até 2 vezes) -> senão 'reprovado_qa'

16/12 (onda 7, ordem do dono: "sai a versão e depois olham os quadros para ver o defeito"): direcao -> PORTAO(versao) -> montagem.
O portão (etapas/prevoo.py) monta só o áudio e roda as checagens de áudio da conferência antes do render do vídeo. Toda versão
nascida de direção ou conserto é uma TENTATIVA INTERNA (projetos.dados["internas"]) até a conferência completa aprovar: a tela e a
lista de versões não a mostram; a tentativa que o portão ou a conferência seguram vira 'tentativa_reprovada' (histórico técnico em
projetos.dados["tentativas"]) e volta ao conserto com o motivo exato. No máximo MAX_TENTATIVAS_INTERNAS por pedido: no fim, o
projeto fica "precisa de você" com UMA frase do que falta (projetos.dados["precisa_de_voce"]), sem mostrar nem entregar a versão.
"""
from __future__ import annotations

import json

from motor import avisos_push, banco
from motor import serie as SERIE

MAX_TENTATIVAS_INTERNAS = 3            # 16/12 (onda 7): tentativas internas por pedido (a direção + 2 consertos), portão ou conferência
MAX_CORRECOES_AUTOMATICAS = MAX_TENTATIVAS_INTERNAS - 1     # compatível: o contador correcoes_auto conta as voltas depois da 1a
# 16/12 (onda 9, cota por custo): a barrada no PORTÃO (~20 s, só áudio, nada renderizado) não gasta a mesma cota de uma montagem.
# Por pedido: até MAX_TENTATIVAS_INTERNAS montagens (render + conferência completa; `correcoes_auto` conta as voltas depois de uma
# montagem reprovada, como sempre: refazer.py grava 2 para "parar na 1a reprovação" e continua valendo) e até MAX_TENTATIVAS_TOTAL
# tentativas no total, portão incluso (`barradas_portao` conta as voltas depois de uma barrada no portão). Super Kal 16/12: v14 e
# v15 barradas no portão gastaram 2 das 3 tentativas e a v16, a 1a montagem da rodada, já era a última.
MAX_TENTATIVAS_TOTAL = 6
VOLTA_FINAL = "volta_final_de"           # 18/12 (prova 9): dados[VOLTA_FINAL] = a tentativa que já ganhou a volta final grátis
VOLTA_MECANICA = "volta_mecanica_de"     # 19/12 (prova 12): dados[VOLTA_MECANICA] = a tentativa que ganhou a volta mecânica
# 19/12 (prova 12, v38): o que a volta final ainda deixa e o conserto resolve sem decidir nada (a palavra duvidosa SAI da legenda,
# a própria checagem diz isso). Parar e perguntar "tiro a palavra?" travou o filme por 2 palavras; a regra da produção é "uma frase
# a menos é melhor que um filme travado".
MECANICAS_FINAIS = frozenset({"legenda_palavras"})

# 19/12 (prova 12, pedido da produção: «a meta tem que ser garantida pelo sistema»): teto duro por filme. Depois da direção inicial
# o diretor pago volta no máximo MAX_VOLTAS_PAGAS vez(es); e com o filme em TETO_USD_FILME ou mais, nada pago a mais. No teto a
# correção vira a volta final grátis (o item do conceito que não cabe sai e fica nos riscos; imagem, legenda, cor e som de fundo
# são consertados no filme). O que ainda segurar depois dela para e pergunta, sem gastar. Versão reprovada nunca é entregue
# (regra do dono de 17/11, etapas/entrega.py).
VOLTAS_PAGAS = "voltas_pagas"            # dados[VOLTAS_PAGAS] = direções pagas de correção nesta rodada
MAX_VOLTAS_PAGAS = 1
TETO_USD_FILME = 4.0
# 22/12 (batida de loja, v16): a rodada em andamento nasceu de um filme ENTREGUE (conferir a legenda dele de novo). Só conserto grátis;
# sem versão nova, o projeto volta a «entregue» com o filme pronto, nunca a «precisa de você» nem a «erro».
DO_ENTREGUE = "conserto_do_entregue"     # dados[DO_ENTREGUE] = a versão pronta de onde a rodada saiu
MUDANCA = "mudanca_em_curso"             # 23/12: {id, de, itens, tirar_frases, em, pedidos_antes}: a mudança direta do dono que está sendo feita
FORA_DO_TETO = ("visao_leve", "conversa", "pauta", "ouvido")   # gastos do projeto que não são direção nem conserto do filme


def teto_do_filme(cfg, con, projeto: str, agora: float | None = None) -> str | None:
    """O motivo, numa frase, quando a correção não pode mais chamar o diretor pago; None quando pode."""
    import time as _t
    d = _dados(con, projeto)
    if d.get(DO_ENTREGUE):
        return "o filme pronto continua valendo; o conserto dele é só o grátis"
    if _cerebro_fixo(d):
        return None
    if int(d.get(VOLTAS_PAGAS) or 0) >= MAX_VOLTAS_PAGAS:
        return f"o diretor pago já voltou {MAX_VOLTAS_PAGAS} vez neste filme (teto por filme)"
    r = d.get(RELOGIO) if isinstance(d.get(RELOGIO), dict) else None
    if r and r.get("inicio") and not r.get("fechado"):
        try:
            m = custo_da_rodada(cfg, projeto, float(r["inicio"]), float(agora if agora is not None else _t.time()))
            # 21/12 (Super Kal do dia, 23 vídeos): a LEITURA do material (US$ 4,33) e a conversa não são o filme. Contadas, um material
            # grande nascia acima do teto e o primeiro conserto já era barrado.
            c = float(m["custo_usd"]) - sum(float(v or 0) for k, v in (m.get("por_tipo") or {}).items() if k in FORA_DO_TETO)
        except Exception:  # noqa: BLE001 - sem o livro de gastos, vale só o teto de voltas
            c = 0.0
        if c >= TETO_USD_FILME:
            return f"o filme já gastou US$ {c:.2f} (teto de US$ {TETO_USD_FILME:.0f} por filme)".replace(".", ",")
    return None


def contar_volta_paga(d: dict, job: dict, saida: dict) -> bool:
    """Depois da direção: a correção automática que saiu do diretor pago (custo > 0) conta no teto da rodada."""
    ent = job.get("entrada") if isinstance(job.get("entrada"), dict) else {}
    try:
        pago = float(saida.get("custo_usd") or 0) > 0
    except (TypeError, ValueError):
        pago = False
    if saida.get("versao") and not saida.get("sem_versao") and "corrigir_qa" in ent and pago:
        d[VOLTAS_PAGAS] = int(d.get(VOLTAS_PAGAS) or 0) + 1
        return True
    return False


def _so_na_fala(checagem: dict) -> bool:
    """O achado é numa fala (que pode sair do filme), não no som direto de um apoio (que tem regra fixa própria)?"""
    val = checagem.get("valor") if isinstance(checagem.get("valor"), dict) else {}
    ach = [a for a in val.get("achados") or [] if isinstance(a, dict)]
    return bool(ach) and all(a.get("tipo") == "voz" for a in ach) and not val.get("nao_verificados")


def volta_final_cabe(d: dict, saida: dict) -> bool:
    """A rodada ia parar: cabe UMA volta final grátis quando tudo que segura é imagem, legenda, cor, som de fundo ou o conceito do
    pedido (nada de fala) e esta rodada ainda não a teve. Depois dela, cabe mais UMA (a mecânica) só quando o que segura é
    conserto sem escolha (MECANICAS_FINAIS)."""
    from motor.etapas import conserto_local as CL
    barram = {c.get("id"): c for c in saida.get("checagens") or [] if isinstance(c, dict) and not c.get("ok") and c.get("bloqueia", True)}
    if not barram:
        return False
    # 21/12: fala com defeito também tem volta final: o trecho SAI (a mesma resposta que o editor recomendava e parava para perguntar)
    sem_fala = {k: v for k, v in barram.items() if not (k in CL.FALA_QUE_SAI and _so_na_fala(v))}
    if sem_fala and not CL.fala_travada(sem_fala):
        return False
    if not d.get(VOLTA_FINAL):
        return True
    return set(barram) <= MECANICAS_FINAIS and not d.get(VOLTA_MECANICA)
PORTAO_AUTO = "barradas_portao"        # projetos.dados[PORTAO_AUTO]: voltas da rodada que nasceram de uma barrada no portão
INTERNAS = "internas"                  # projetos.dados["internas"]: versões que ainda não passaram em tudo que bloqueia
ESTRATEGIAS = "estrategias"            # 17/12 (onda 10): projetos.dados["estrategias"][versao] = o caminho que a fez (saida.cerebro)


def _dados(con, projeto: str) -> dict:
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
    return json.loads(r["dados"]) if r else {}


ETAPAS_DE_ARQUIVO = ("ingest", "analise")
FUNDO = ("entregas", "espelho", "master", "dropbox")   # etapas de fundo: fora do encadeamento do filme (falha nunca põe o projeto em erro)
ESTADOS_FINAIS = ("entregue", "erro", "reprovado_qa")
# 10/12: o que o reinício não reabre sozinho. "parado" não é final (o dono volta com consertar, direção manual ou refazer),
# mas nada começa sozinho nele.
# 21/12: "esperando" = filme de uma série que só começa quando o anterior for entregue (motor/serie.py)
ESTADOS_PARADOS = ESTADOS_FINAIS + ("parado", SERIE.ESPERANDO)


def _cerebro_fixo(d: dict) -> bool:
    """A última direção veio de um cérebro fixture (não muda nada ao 'corrigir')."""
    return str(d.get("cerebro_ultimo", "")).startswith("fixture")


def pronto_para_dirigir(con, projeto: str) -> bool:
    """Envio fechado + pedido + todo arquivo lido. Arquivo que falhou de vez (vídeo corrompido) fica de fora com aviso,
    em vez de travar o projeto para sempre; precisa sobrar pelo menos um arquivo lido."""
    d = _dados(con, projeto)
    if not d.get("envio_fechado") or not d.get("pedido"):
        return False
    r = con.execute("""SELECT SUM(estado='analisado') lidos, SUM(estado NOT IN ('analisado','falhou')) pendentes
                       FROM arquivos WHERE projeto=?""", (projeto,)).fetchone()
    return (r["pendentes"] or 0) == 0 and (r["lidos"] or 0) > 0


def tentar_dirigir(con, projeto: str) -> bool:
    r = con.execute("SELECT estado FROM projetos WHERE id=?", (projeto,)).fetchone()
    if r is not None and r["estado"] == SERIE.ESPERANDO:
        return False                    # 21/12: nem o pedido regravado fura a fila da série
    if pronto_para_dirigir(con, projeto):
        banco.enfileirar(con, "catalogo", projeto, prioridade=3)
        banco.mudar_estado(con, projeto, "dirigindo", "Material lido. Ouvindo as falas de novo e montando o catálogo.")
        return True
    return False


def _superada(con, projeto: str, versao) -> bool:
    """01/12: versão que já tem outra MAIS NOVA no projeto não segue na esteira (nem conferência, nem conserto). Sem isto, uma
    versão antiga que terminava de montar depois abria uma segunda linha de conserto e disputava a fila com a atual."""
    import re
    if not versao or not re.match(r"^v[0-9]{1,4}\Z", str(versao)):
        return False
    n = int(str(versao)[1:])
    # só conta versão mais nova que está NA ESTEIRA agora (montando ou conferindo): remontar uma versão antiga a pedido do dono segue valendo
    ativas = [r["alvo"] for r in con.execute(
        "SELECT alvo FROM jobs WHERE projeto=? AND etapa IN ('portao','montagem','qa') AND estado IN ('pendente','rodando')", (projeto,))]
    if not any(re.match(r"^v[0-9]{1,4}\Z", str(a or "")) and int(str(a)[1:]) > n for a in ativas):
        return False
    banco.emitir(con, projeto, "etapa_progresso", etapa="montagem", alvo=versao,
                 mensagem=f"A {versao} foi deixada de lado: já existe uma versão mais nova.")
    return True


def depois(con, job: dict, saida: dict | None) -> None:
    etapa, projeto, alvo = job["etapa"], job["projeto"], job.get("alvo")
    saida = saida or {}
    if etapa not in FUNDO:              # 17/12 (onda 11): relógio do pedido (do primeiro job da rodada até a entrega)
        try:
            _mexer_dados(con, projeto, lambda d: (_relogio_novo_se_parado(d) if etapa == "catalogo" else None, marcar_relogio(d, job)))
        except Exception:  # noqa: BLE001, S110 - medir nunca derruba o encadeamento
            pass
    if etapa == "ingest":
        con.execute("UPDATE arquivos SET estado='ingerido' WHERE projeto=? AND id=?", (projeto, alvo))
        banco.enfileirar(con, "analise", projeto, alvo, prioridade=4)
    elif etapa == "analise":
        con.execute("UPDATE arquivos SET estado='analisado' WHERE projeto=? AND id=?", (projeto, alvo))
        from motor.etapas import espelho
        espelho.enfileirar(con, projeto, alvo)          # cópia no Cloudflare (desligada sem o "pode" do dono); não atrasa a edição
        tentar_dirigir(con, projeto)
    elif etapa == "catalogo":
        # 16/12: catálogo novo = pedido novo (primeira direção, pedido com ajustes de uma versão, "refazer do catálogo"): rodada nova
        _mexer_dados(con, projeto, lambda d: _rodada_nova(d, job))
        banco.enfileirar(con, "direcao", projeto, entrada=saida, prioridade=2)
    elif etapa == "direcao":
        versao = saida.get("versao") or "v1"
        if saida.get("cerebro"):
            d = _dados(con, projeto)
            d["cerebro_ultimo"] = saida["cerebro"]
            if saida.get("versao"):             # 17/12 (onda 10): de que caminho saiu cada tentativa (a trava de `reprovou` lê)
                est = d.get(ESTRATEGIAS) if isinstance(d.get(ESTRATEGIAS), dict) else {}
                est[str(saida["versao"])] = str(saida["cerebro"])
                d[ESTRATEGIAS] = dict(list(est.items())[-60:])
            con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        if saida.get("versao") and not saida.get("sem_versao"):
            _mexer_dados(con, projeto, lambda d: contar_volta_paga(d, job, saida))
        if saida.get("teto") and saida.get("sem_versao") and versao_interna(_dados(con, projeto), saida.get("de")):
            d = _dados(con, projeto)
            cq = saida.get("corrigir_qa") if isinstance(saida.get("corrigir_qa"), dict) else {}
            if volta_final_cabe(d, cq) and not _cerebro_fixo(d):
                # 19/12 (teto por filme): no lugar do diretor pago, a volta final grátis
                d[VOLTA_MECANICA if d.get(VOLTA_FINAL) else VOLTA_FINAL] = saida["de"]
                con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
                banco.enfileirar(con, "direcao", projeto, entrada={"corrigir_qa": cq, "versao_anterior": saida["de"], "volta_final": True},
                                 prioridade=1)
                banco.mudar_estado(con, projeto, "dirigindo", ("Sem repetir a direção" if saida.get("repetiu_ponto") else "Teto do filme: sem gastar mais")
                                    + ": consertando no próprio filme o que ainda segura.")
                return
        if saida.get("sem_versao") and voltar_ao_entregue(con, projeto, str(saida.get("motivo") or ""),
                                                          frase=saida.get("mensagem") if saida.get("estado_projeto") == "entregue" else
                                                          f"Nada montado: {saida.get('motivo')}. O filme pronto continua no ar, como estava."):
            return
        if saida.get("sem_versao") and versao_interna(_dados(con, projeto), saida.get("de")):
            # 16/12 (onda 7): a correção de uma tentativa interna não mudaria o filme: nada de "a V8 fica para você olhar" (a
            # tentativa tem defeito e não é mostrada). Para antes de gastar mais, com a frase do que falta da última tentativa.
            d = _dados(con, projeto)
            d.pop(PORTAO_AUTO, None)            # 16/12 (onda 9): a rodada parou; a próxima (do dono) começa com a cota inteira
            con.execute("UPDATE versoes SET estado='reprovada_qa' WHERE projeto=? AND id=? AND estado='tentativa_reprovada'", (projeto, saida["de"]))
            # 16/12 (fecho da onda 9): a frase de quando o editor PAROU (a regra fixa não vai ser aplicada sozinha: nada de «eu confiro
            # de novo sozinho» numa rodada que parou)
            lc = d.get("laco") or {}
            falta = lc.get("falta_parado") or lc.get("falta") or _falta_sem_checagem(saida)
            msg = f"Parei antes de gastar mais (a correção automática não mudaria o filme): {falta}"
            perg = lc.get("pergunta_parado") if isinstance(lc.get("pergunta_parado"), dict) else _pergunta_simples(falta)
            d["precisa_de_voce"] = {"frase": msg, "falta": falta, "versao_tecnica": saida["de"], "em": banco.agora_iso(),
                                    "motivo": str(saida.get("motivo") or "")[:300], "pergunta": perg}
            parar_relogio(d)
            con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
            banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"precisa_de_voce": True, "sem_versao": True})
            avisos_push.avisar(None, projeto, "precisa", estado="reprovado_qa", motivo=falta)
            return
        if saida.get("sem_versao"):
            # 15/12 (releitura): a direção não gerou versão (igual à anterior, ou a correção desfaria um pedido do dono): nada monta
            # e o projeto volta ao dono com o porquê
            est = saida.get("estado_projeto") if saida.get("estado_projeto") in ("entregue", "reprovado_qa") else "reprovado_qa"
            frase_sv = saida.get("mensagem") or _falta_sem_checagem(saida, visivel=True)
            if est == "reprovado_qa":
                # 17/12 (onda 11, vender sem medo): a parada leva a pergunta com opções curtas, como as outras
                def _pv(d, frase_sv=frase_sv):
                    d["precisa_de_voce"] = {"frase": frase_sv, "falta": frase_sv, "em": banco.agora_iso(),
                                            "versao_tecnica": saida.get("de"), "pergunta": _pergunta_simples(frase_sv)}
                    parar_relogio(d)
                _mexer_dados(con, projeto, _pv)
            banco.mudar_estado(con, projeto, est, frase_sv,
                               dados={"sem_versao": True, "de": saida.get("de"), "motivo": str(saida.get("motivo") or "")[:300]})
            if est == "reprovado_qa":
                avisos_push.avisar(None, projeto, "precisa", versao=saida.get("de"), estado=est, motivo=frase_sv)
            return
        # 16/12 (onda 7): toda versão de direção ou conserto nasce TENTATIVA INTERNA (some da tela até passar em tudo que bloqueia)
        marcar_interna(con, projeto, versao)
        from motor.etapas import prevoo
        if prevoo.portao_ligado() and prevoo.portao_registrado():
            banco.enfileirar(con, "portao", projeto, versao, prioridade=2)
            banco.mudar_estado(con, projeto, "montando", "Direção pronta. Conferindo o áudio antes de montar o vídeo.")
        else:
            banco.enfileirar(con, "montagem", projeto, versao, prioridade=2)
            banco.mudar_estado(con, projeto, "montando", "Direção pronta. Montando o filme.")
    elif etapa == "portao":
        if _superada(con, projeto, alvo):
            return
        if saida.get("aprovado"):
            banco.enfileirar(con, "montagem", projeto, alvo, prioridade=2)
            banco.mudar_estado(con, projeto, "montando", "Áudio conferido. Montando o vídeo.")
        else:
            reprovou(con, job, saida, onde="portao")
    elif etapa == "montagem":
        if _superada(con, projeto, alvo):
            return
        banco.enfileirar(con, "qa", projeto, alvo, prioridade=1)
        banco.mudar_estado(con, projeto, "conferindo", "Conferência automática (áudio, logo, legendas, zona segura).")
    elif etapa == "qa":
        if saida.get("aprovado"):
            liberar_interna(con, projeto, alvo)          # 16/12: passou em tudo que bloqueia: agora a versão aparece
            banco.enfileirar(con, "entrega", projeto, alvo, prioridade=1)
        else:
            reprovou(con, job, saida, onde="qa")
    elif etapa == "entrega":
        _mexer_dados(con, projeto, lambda d: fechar_relogio(d, projeto, alvo))      # 17/12 (onda 11): tempo e custo do filme
        banco.mudar_estado(con, projeto, "entregue", "Vídeo pronto.")
        try:
            SERIE.entregue(con, projeto, alvo)           # 21/12: o próximo filme da série só entra na direção (paga) agora
        except Exception:  # noqa: BLE001 - a entrega nunca cai por causa do próximo filme; a varredura do worker solta depois
            import logging
            logging.getLogger("motor.serie").exception("não soltei o próximo filme depois de %s", projeto)
        from motor.etapas.dropbox import pedido_do
        if pedido_do(_dados(con, projeto).get("dropbox")):     # 10/12: o filme cai sozinho na pasta do Dropbox do dono
            banco.enfileirar(con, "dropbox", projeto, alvo, prioridade=6)
        avisos_push.avisar(None, projeto, "pronta", versao=alvo, estado="entregue")             # aviso no celular do dono
        banco.emitir(con, projeto, "entregue", etapa="entrega", alvo=alvo, dados=saida)


# ------------------------------------------------------------------ 16/12 (onda 8): as ferramentas da onda 6 no fluxo
# Ordem do dono (16/12): "É para você usar tudo, é para dar um jeito, resolver". O que a onda 6 deixou "só por comando" passa a
# rodar sozinho. `apos_etapa` é chamado pelo worker logo depois de a etapa terminar bem, FORA da transação do banco e dentro do
# batimento do job (trabalho que demora não trava a fila nem deixa o job parecer morto). Nada aqui decide o caminho do filme:
# `depois` continua mandando no encadeamento. Qualquer falha vira registro no log e o filme segue (nunca levanta).
# - analise: índice de b-roll do projeto (SigLIP 2) feito na leitura do material, incremental (etapas/broll_frase.py);
# - direcao: o que o filme pediu e o servidor não tinha vai para a fila de geração com custo estimado e teto
#   (ferramentas/fila_geracao.pedidos_do_filme: b-roll por IA, música, voz), e os pontos sem lugar único no código (música do
#   acervo, câmera lenta) perguntam ao roteador e registram o uso e a sugestão (motor/ferramentas_registro.no_fluxo).
# O júri cego automático fica dentro da própria conferência (etapas/qa.juri_no_fim): ele precisa do relatório e do armazenamento.
GANCHOS_ONDA8 = ("analise", "direcao")
RE_CAMERA_LENTA = "câmera lenta de verdade precisa"


def ganchos_ligados() -> bool:
    import os
    return os.environ.get("EDITOR_GANCHOS_ONDA8", "1").strip() != "0"


def apos_etapa(ctx, etapa: str, saida: dict | None) -> dict:
    """Ganchos da onda 8, fora da transação. Devolve o que cada gancho fez (para o log e os testes). Nunca levanta."""
    feito: dict = {}
    if etapa == "direcao":
        _gancho_corte_pedido(ctx, saida or {})   # fora da chave dos ganchos da onda 8 e fora do `feito` (o fluxo não muda)
    if etapa not in GANCHOS_ONDA8 or not ganchos_ligados():
        return feito
    if getattr(getattr(ctx, "con", None), "in_transaction", False):
        return {"pulado": "a etapa deixou uma transação aberta: o gancho não segura a trava do banco"}
    import logging
    log = logging.getLogger("motor.pipeline")
    try:
        if etapa == "analise":
            feito["broll"] = _gancho_indice_broll(ctx)
        elif etapa == "direcao":
            feito.update(_gancho_depois_da_direcao(ctx, saida or {}))
    except Exception as e:  # noqa: BLE001 - gancho é a mais: a etapa já terminou bem e o filme segue
        log.warning("gancho da onda 8 depois de %s (%s) falhou: %s", etapa, getattr(ctx, "projeto", "?"), e)
        feito["erro"] = f"{type(e).__name__}: {str(e)[:160]}"
    # 16/12 (fecho da onda 8, achado do revisor): o worker não usa o retorno, então o registro é AQUI. Peça ausente (modelo
    # fora do volume, índice pulado) e o que a fila e o roteador anotaram ficam no log do servidor, uma linha por etapa.
    try:
        b = feito.get("broll") if isinstance(feito.get("broll"), dict) else None
        if b is not None and not b.get("feito"):
            log.info("gancho da onda 8 (%s, %s): índice de b-roll não rodou: %s", etapa, getattr(ctx, "projeto", "?"), b.get("motivo"))
        elif feito:
            log.info("gancho da onda 8 (%s, %s): %s", etapa, getattr(ctx, "projeto", "?"),
                     json.dumps({k: (v if k != "broll" else {x: v.get(x) for x in ("feito", "planos", "quadros", "segundos")})
                                 for k, v in feito.items()}, ensure_ascii=False, default=str)[:600])
    except Exception:  # noqa: BLE001, S110 - o registro nunca derruba o gancho
        pass
    return feito


def _gancho_corte_pedido(ctx, saida: dict) -> dict | None:
    """16/12 (corte pedido, rodada 4): a emenda que o dono pediu é marcada no EDL da versão nova logo depois da direção (e de todo
    conserto, que também é etapa "direcao"), fora da transação e dentro do batimento do job, ANTES de o `depois` enfileirar o
    portão ou a montagem (`cortes_pedidos`). Guarda própria: com transação aberta, não marca (a conferência reprova como hoje).
    Nunca levanta."""
    try:
        v = saida.get("versao")
        if not v or saida.get("sem_versao") or getattr(getattr(ctx, "con", None), "in_transaction", False):
            return None

        def avisar(frase):
            ctx.progresso(0.99, frase)
        return cortes_pedidos(ctx.con, ctx.projeto, v, arm=getattr(ctx, "armazenamento", None), cfg=getattr(ctx, "cfg", None),
                              na_transacao=False, avisar=avisar)
    except Exception as e:  # noqa: BLE001 - o gancho nunca derruba a etapa que já terminou bem
        print(f"[corte_pedido] gancho depois da direção falhou ({type(e).__name__}: {str(e)[:160]})", flush=True)
        return None


def _gancho_indice_broll(ctx) -> dict:
    """Índice de b-roll na leitura do material. Sem o modelo no volume: pula sem erro e registra o motivo."""
    from motor.etapas import armazem_b, broll_frase, passos
    arm = armazem_b.Armazem(ctx)
    try:
        from motor.etapas import broll_busca as BR
        tem = BR.disponivel(ctx.cfg)
    except Exception:  # noqa: BLE001
        tem = False
    if not tem:                                            # o caso de hoje no ar: nada roda, nada aparece na mesa, só o registro
        return {"feito": False, "motivo": "modelo de busca por imagem (SigLIP 2) fora do volume: o apoio por frase fica desligado"}
    # a chave é a da visão da análise (packages/schemas/equipe.json, de outro escritor, não tem linha própria para o índice)
    with passos.passo("analise.visao", ferramenta="SigLIP 2 (local, grátis): índice de imagens para o apoio por frase") as ps:
        rel = broll_frase.indexar_na_leitura(ctx.cfg, arm, ctx.projeto)
        if rel.get("feito"):
            ps.anotar(planos=rel.get("planos"), quadros=rel.get("quadros"))
            ps.achou(f"{rel.get('planos', 0)} planos do material prontos para a busca por frase"
                     + (f" ({rel.get('quadros')} quadros novos)" if rel.get("quadros") else " (nada novo para indexar)"))
        else:
            ps.achou("Índice de imagens não foi feito agora; a edição segue sem o apoio por frase.")
    return rel


def _gancho_depois_da_direcao(ctx, saida: dict) -> dict:
    """Fila de geração e roteador depois da direção (só anota: nada é gerado, nada é gasto, a montagem não espera)."""
    import pathlib
    feito: dict = {}
    arm, p, v = ctx.armazenamento, ctx.projeto, saida.get("versao")
    if arm is None or not v or saida.get("sem_versao") or not arm.existe(f"saidas/{p}/{v}/edl.json"):
        return feito
    edl = json.loads(pathlib.Path(arm.caminho_local(f"saidas/{p}/{v}/edl.json")).read_text(encoding="utf-8"))
    pedido = None
    try:
        pedido = _dados(ctx.con, p).get("pedido")
    except Exception:  # noqa: BLE001
        pedido = None
    from motor import ferramentas_registro as R
    from motor.ferramentas import fila_geracao as FG
    pedidos = FG.pedidos_do_filme(ctx.cfg, arm, p, v, edl, interna=True, pedido=pedido if isinstance(pedido, dict) else None)
    feito["fila"] = [x.get("id") for x in pedidos]
    roteador = {}
    trilha = (edl.get("trilha") or {}).get("chave")
    if trilha and not edl["trilha"].get("show"):           # música: a do acervo (grátis) é a que toca; conector melhor vira sugestão
        e = R.no_fluxo(ctx.cfg, "musica", 6.5, padrao="acervo_biblioteca", projeto=p, versao=v)
        R.usou(ctx.cfg, "acervo_biblioteca", projeto=p, versao=v, custo_usd=0.0, detalhe=f"trilha do acervo: {str(trilha)[-60:]}")
        roteador["musica"] = {"usar": e.get("usar"), "sugestao": e.get("sugestao"), "porque": e.get("porque")}
    if any(RE_CAMERA_LENTA in str(a) for a in (edl.get("origem") or {}).get("avisos") or []):
        e = R.no_fluxo(ctx.cfg, "camera_lenta", 4.0, padrao="mistura_quadros", projeto=p, versao=v)
        roteador["camera_lenta"] = {"usar": e.get("usar"), "sugestao": e.get("sugestao"), "porque": e.get("porque"),
                                    "avisos": (e.get("avisos") or [])[:2]}
    feito["roteador"] = roteador
    for fid, det in usos_do_filme(edl):
        R.registrar_uso(ctx.cfg, fid, projeto=p, versao=v, custo_usd=0.0, detalhe=det)
    return feito


def usos_do_filme(edl: dict) -> list[tuple[str, str]]:
    """31/12: as ferramentas do próprio servidor que este filme usa (o painel mostrava zero em grafismo, legenda, cor, efeitos e câmera
    lenta porque ninguém anotava). Só leitura do EDL: o que está nele é o que a montagem desenha."""
    from motor.etapas.montagem.planos import camera_lenta
    usos = []
    leg = str((edl.get("legendas") or {}).get("modelo") or "")
    hf = [m for m in edl.get("motion") or [] if str(m.get("modelo") or "").startswith("hf_") or (m.get("props") or {}).get("hf")]
    if hf:
        usos.append(("hyperframes", f"{len(hf)} transições ou títulos"))
    if leg.startswith("hf_leg_"):
        usos.append(("hyperframes_legenda", leg))
    elif leg and (edl["legendas"].get("palavras")):
        usos.append(("kit_legenda", leg))
    if any(not (str(m.get("modelo") or "").startswith("hf_")) for m in edl.get("motion") or []):
        usos.append(("kit_casa", "títulos e gráficos da casa"))
    if edl.get("sfx"):
        usos.append(("kit_sons_reais", f"{len(edl['sfx'])} efeitos"))
    planos = edl.get("planos") or []
    if planos:
        usos.append(("looks_casa", f"{len(planos)} planos"))
    lentos = sum(1 for x in planos if camera_lenta(x))
    if lentos:
        usos.append(("mistura_quadros", f"{lentos} planos em câmera lenta"))
    return usos


def reprovou(con, job: dict, saida: dict, *, onde: str) -> None:
    """O portão (onde="portao") ou a conferência completa (onde="qa") segurou a versão `alvo`.

    16/12 (onda 7): tentativa interna (projetos.dados["internas"]) que falha NÃO vira versão na tela: vira 'tentativa_reprovada'
    (o histórico técnico fica em projetos.dados["tentativas"] e em saidas/<p>/<v>/portao.json|qa.json) e volta ao conserto com o
    motivo exato. Cada volta conta nas MAX_TENTATIVAS_INTERNAS do pedido; o mesmo bloqueio no mesmo trecho da tentativa anterior
    conta como falha do conserto (laco["falhas_do_conserto"]) e o conserto troca de estratégia (conserto_local.ESCALADA). No
    teto, para ANTES de gastar mais: "precisa de você" com uma frase do que falta e do que o editor vai fazer.
    Versão antiga (de antes da onda 7, fora de "internas") segue o caminho de sempre: fica 'reprovada_qa' na tela."""
    projeto, alvo = job["projeto"], job.get("alvo")
    if _superada(con, projeto, alvo):
        return
    if saida.get("edl_externo"):
        _parar_externo(con, projeto, alvo, saida, onde=onde)
        return
    d = _dados(con, projeto)
    n = int(d.get("correcoes_auto", 0))
    nb = int(d.get(PORTAO_AUTO, 0) or 0)                # 16/12 (onda 9): voltas que nasceram de barrada no portão
    interna = alvo in (d.get(INTERNAS) or [])
    # 15/12 (releitura, item 16): teto real do laço. Cada volta automática (conserto rápido ou diretor) conta.
    laco = registrar_tentativa(d, alvo, saida, nova_rodada=n == 0 and nb == 0, onde=onde)
    repetida = laco.get("repetida") or []
    if _cerebro_fixo(d):
        n = MAX_CORRECOES_AUTOMATICAS   # fixture devolve a mesma direção: refazer gastaria 2 renders à toa
    from motor.api.motivos_qa import frase_do_que_falta, nome_curto
    falhou = ", ".join(nome_curto(c.get("id", "?")) for c in (saida.get("checagens") or []) if not c.get("ok"))[:120] or "conferência"
    # 16/12 (onda 7): a interna sem volta pela frente continua 'reprovada_qa' (escondida): é a base que a conversa e o
    # "Consertar" do dono usam para a próxima rodada. A que tem volta vira 'tentativa_reprovada' (só histórico técnico).
    # sem estratégia nova para nenhum alvo que barra (o portão leu a memória do conserto): para já, antes de gastar mais
    # 16/12 (onda 9): cota por custo (`cota_da_volta`). O que já é regra fixa do dono (apoio com conversa entra mudo) não para a rodada
    # para perguntar: a volta acontece (dentro do teto total) e o conserto resolve sozinho; fica anotado no laço.
    fixas = regras_fixas_que_barram(saida.get("checagens") or []) if interna else []
    so_fixa = bool(fixas) and len(fixas) == len([c for c in saida.get("checagens") or [] if not c.get("ok") and c.get("bloqueia", True)])
    if fixas:
        laco["regra_fixa"] = fixas
    # 16/12 (fecho da onda 9, achado do revisor): a regra fixa só ganha montagem a mais quando o conserto ainda não falhou nela (o
    # mesmo apoio no mesmo ponto da volta anterior = o conserto não conseguiu calar; mais um render seria igual) e nunca com o
    # cérebro fixture (a guarda de `_cerebro_fixo` vale para ela também).
    so_fixa = so_fixa and not (set(fixas) & set(repetida)) and not _cerebro_fixo(d)
    # 17/12 (onda 10, frente C; regra do dono: "não ter essas repetições"): a mesma checagem barrando no MESMO ponto em
    # MAX_MESMO_PONTO tentativas seguidas para a rodada. A 2a já teve de ser estratégia diferente (memória do conserto, tirar o
    # trecho, a trava do diretor em direcao._conserto_local); se nem ela resolveu, mais uma volta seria repetição.
    travou = travadas(laco) if interna else []
    if travou:
        laco["travou"] = travou
    # a barrada no portão só fica fora do teto de montagens na tentativa interna e com cérebro de verdade (o fixture devolve a mesma
    # direção: cada volta seria a mesma barrada)
    onde_cota = onde if interna and not _cerebro_fixo(d) else "qa"
    vai_voltar = (cota_da_volta(n, nb, onde=onde_cota, so_regra_fixa=so_fixa) and (interna or not repetida)
                  and not (interna and saida.get("sem_estrategia")) and not travou)
    # 16/12: a frase do dono, se a rodada parar aqui. Fecho da onda 9: a frase depende de o editor seguir ou parar (a regra fixa só
    # se promete quando a volta acontece); `falta_parado` é a de quando a rodada para depois (a direção sem versão nova)
    laco["falta"] = frase_do_que_falta(saida.get("checagens") or [], parou=not vai_voltar)
    laco["falta_parado"] = frase_do_que_falta(saida.get("checagens") or [], parou=True)
    laco["pergunta_parado"] = _pergunta(saida.get("checagens") or [])
    if interna:
        con.execute("UPDATE versoes SET estado=? WHERE projeto=? AND id=? AND estado IN ('montando','montada','reprovada_qa','aprovada_qa')",
                    ("tentativa_reprovada" if vai_voltar else "reprovada_qa", projeto, alvo))
    if vai_voltar:
        # 15/12: versão antiga (visível) com o mesmo ponto barrando duas vezes para já. 16/12: a interna segue (o conserto troca de
        # estratégia: ESCALADA), e o teto de tentativas segura.
        if onde == "portao" and interna:
            d[PORTAO_AUTO] = nb + 1              # 16/12 (onda 9): a barrada barata não gasta a cota das montagens
        else:
            d["correcoes_auto"] = n + 1
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        # 17/12 (onda 10): o que voltou no mesmo ponto vai junto; a direção não paga o mesmo caminho duas vezes (direcao._conserto_local)
        banco.enfileirar(con, "direcao", projeto, entrada={"corrigir_qa": saida, "versao_anterior": alvo,
                                                           **({"repetiu": repetida} if repetida and interna else {})}, prioridade=1)
        if interna:
            # nada de "V8 não passou" na mesa: a tentativa é interna (sem alvo, sem número de versão). O técnico (o que barrou, a
            # versão técnica) vai em dados.tecnico, para a engenharia; a mesa do site mostra só a frase.
            banco.emitir(con, projeto, "qa_reprovado", etapa=onde,
                         mensagem=f"Ajuste interno antes de mostrar ({falhou}). Nenhuma versão com defeito sai daqui.",
                         dados={"tentativa_interna": True, "onde": onde, "tentativa": n + nb + 1, "de": MAX_TENTATIVAS_TOTAL,
                                "montagens": n, "de_montagens": MAX_TENTATIVAS_INTERNAS, "repetiu": repetida,
                                **({"regra_fixa": fixas} if fixas else {}),
                                "tecnico": {"versao": alvo, "resumo": str(saida.get("resumo") or "")[:600],
                                            "checagens": [c.get("id") for c in saida.get("checagens") or []]}})
            # 17/12 (onda 10): nada de "tentativa 3 de 6" para o dono; o contador vai estruturado no evento acima
            banco.mudar_estado(con, projeto, "dirigindo", f"Ajustando sozinho antes de mostrar: {falhou}.")
        else:
            # 09/12 (teste no ar): a faixa dizia "voz_externa, logo_100". O dono lê o nome da conferência, não o código.
            banco.emitir(con, projeto, "qa_reprovado", etapa="qa", alvo=alvo,
                         mensagem=f"{str(alvo).upper()} não passou ({falhou}); corrigindo sozinho.", dados=saida)
            # 09/12 (dono: "não sei se está sendo corrigido"): a faixa do projeto diz que está corrigindo, não "conferindo"
            banco.mudar_estado(con, projeto, "dirigindo", f"Corrigindo sozinho a {str(alvo).upper()}: {falhou}.")   # 17/12: sem "tentativa N de M"
        return
    if interna and volta_final_cabe(d, saida) and not _cerebro_fixo(d):
        # 18/12 (prova 9; regra da produção "uma frase a menos é melhor que um filme travado"): antes de parar e perguntar, UMA volta
        # final só com o conserto grátis: o item do conceito que não cabe sai da conta (núcleo fica à vista nos riscos) e imagem,
        # legenda, cor e som de fundo são consertados no próprio filme. Nunca o diretor pago (direcao: volta_final).
        d[VOLTA_MECANICA if d.get(VOLTA_FINAL) else VOLTA_FINAL] = alvo
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        con.execute("UPDATE versoes SET estado='tentativa_reprovada' WHERE projeto=? AND id=? AND estado IN ('montando','montada','reprovada_qa','aprovada_qa')",
                    (projeto, alvo))
        banco.enfileirar(con, "direcao", projeto, entrada={"corrigir_qa": saida, "versao_anterior": alvo, "volta_final": True}, prioridade=1)
        banco.mudar_estado(con, projeto, "dirigindo", "Última volta, sem custo: consertando no próprio filme o que ainda segura.")
        return
    d.pop(PORTAO_AUTO, None)                    # 16/12 (onda 9): a rodada parou; a próxima começa com a cota inteira
    if interna and d.get(DO_ENTREGUE):          # 22/12: a tentativa fica escondida e o filme pronto continua
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        if voltar_ao_entregue(con, projeto, f"a versão consertada não passou na conferência ({falhou})"):
            return
    if interna:
        _precisa_de_voce(con, projeto, alvo, saida, d, laco)
        return
    melhor = melhor_tentativa(laco)
    d["melhor_versao"] = melhor
    if _cerebro_fixo(d):
        msg = "A conferência reprovou (cérebro fixture não corrige sozinho). Precisa de olho humano."
    else:
        porque = (f"a conferência barrou de novo no mesmo ponto ({', '.join(nome_curto(x) for x in repetida[:3])})" if repetida
                  else "o ajuste automático não resolveu em 2 voltas")
        msg = f"A conferência reprovou e {porque}. Precisa de olho humano."
    # 17/12 (onda 11, vender sem medo): "olho humano" sozinho é vago; a frase diz o que falta e o que o editor recomenda
    msg += f" O que falta: {laco['falta_parado']}"
    if melhor:
        barram = ", ".join(nome_curto_seguro(x) for x in melhor["barram"][:4]) or "nada"
        msg += f" A melhor versão é a {str(melhor['versao']).upper()} (segura só em: {barram}): ficou marcada para você."
    d["precisa_de_voce"] = {"frase": msg, "falta": laco["falta_parado"], "versao_tecnica": alvo, "em": banco.agora_iso(),
                            "pergunta": laco["pergunta_parado"]}
    parar_relogio(d)
    con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
    banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"melhor_versao": melhor} if melhor else None)
    avisos_push.avisar(None, projeto, "precisa", versao=(melhor or {}).get("versao") or alvo, estado="reprovado_qa",
                       motivo=laco["falta_parado"])     # aviso no celular do dono


# ------------------------------------------------------------------ 16/12: emenda pedida pelo dono
def cortes_pedidos(con, projeto: str, versao, arm=None, cfg=None, *, na_transacao: bool = True, avisar=None) -> dict | None:
    """16/12 (Super Kal p_89aa45e10e, v13: "cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo mundo'"): depois da direção e
    do conserto, antes do portão, a emenda que o dono pediu é marcada e aplicada no EDL da versão (`etapas.corte_pedido.marcar`),
    lendo e regravando saidas/<p>/<v>/edl.json pelo armazenamento. Os pedidos são os que valem agora (`textos_do_projeto`: abertos
    e o da rodada atual, de projetos.dados). Sem verbo de corte nesses pedidos e sem marca no EDL, nem importa a montagem.
    Quem chama: `apos_etapa` (o worker, depois da etapa "direcao", FORA da transação e dentro do batimento), antes de o `depois`
    enfileirar o portão ou a montagem: vale com o portão ligado, desligado ou não registrado. `na_transacao=True` (quem chamar de
    dentro de uma transação) põe teto na soma das fontes ouvidas (`corte_pedido.TETO_AUDIO_TRANSACAO_S`). `avisar(frase)` só é chamado quando
    há emenda pedida neste EDL (a mesa do portão não fala de emenda à toa). Qualquer falha só registra e APAGA a
    marca que estiver no EDL (ninguém fica com uma marca que o gancho não conferiu): a versão segue e a conferência julga."""
    chave = f"saidas/{projeto}/{versao}/edl.json"
    try:
        from motor.etapas import corte_pedido
        textos = corte_pedido.textos_do_projeto(_dados(con, projeto))
        if cfg is None:
            from motor import config
            cfg = config.carregar()
        if arm is None:
            from motor.provedores import armazenamento_de
            arm = armazenamento_de(cfg)
        if arm is None or not arm.existe(chave):
            return None
        edl = arm.ler_json(chave)
        if "cortes_pedidos" not in (edl.get("origem") or {}) and not corte_pedido.objetos_de_corte(textos):
            return None                           # nada a marcar e nada forjado a apagar: o EDL fica intocado (nem importa a montagem)
        from motor.etapas.montagem.comum import Fontes
        rel = corte_pedido.marcar(edl, textos, Fontes(edl, arm, cfg.dados), cfg,
                                  teto_audio_s=corte_pedido.TETO_AUDIO_TRANSACAO_S if na_transacao else None, avisar=avisar)
        if rel.get("mudou"):
            arm.gravar_json(chave, edl)
        if rel.get("marcadas") or rel.get("recusadas") or rel.get("removidas"):
            print(f"[corte_pedido] {projeto}/{versao}: {len(rel['marcadas'])} emenda(s) pedida(s) aplicada(s), "
                  f"{len(rel['recusadas'])} recusada(s), {rel['removidas']} marca(s) antiga(s) apagada(s); "
                  f"{rel.get('tempo_s')} s, {rel.get('audio_s')} s de áudio", flush=True)
        return rel
    except Exception as e:  # noqa: BLE001 - o gancho nunca derruba o fluxo: a versão segue e a conferência julga
        print(f"[corte_pedido] {projeto}/{versao}: não marcou ({type(e).__name__}: {str(e)[:160]})", flush=True)
        try:                                      # a marca que o gancho não conferiu sai do disco
            if arm is not None and arm.existe(chave):
                edl = arm.ler_json(chave)
                if "cortes_pedidos" in (edl.get("origem") or {}):
                    edl["origem"].pop("cortes_pedidos", None)
                    arm.gravar_json(chave, edl)
        except Exception as e2:  # noqa: BLE001 - a conferência ignora a marca sem pedido vivo do dono de qualquer jeito
            print(f"[corte_pedido] {projeto}/{versao}: marca não apagada ({type(e2).__name__})", flush=True)
        return None


# ------------------------------------------------------------------ 16/12 (onda 7): tentativa interna
def marcar_interna(con, projeto: str, versao) -> None:
    """A versão nasce tentativa interna: fica em projetos.dados["internas"] até a conferência completa aprovar."""
    if not versao:
        return

    def mexer(d):
        lst = [x for x in d.get(INTERNAS) or [] if x != versao] + [versao]
        d[INTERNAS] = lst[-200:]
        d.pop("precisa_de_voce", None)          # rodada andando: a pergunta antiga ao dono não vale mais
    _mexer_dados(con, projeto, mexer)


def liberar_interna(con, projeto: str, versao) -> None:
    """Passou em tudo que bloqueia: sai de "internas" (aparece na tela) e a rodada de tentativas fecha no histórico técnico."""
    def mexer(d):
        if versao in (d.get(INTERNAS) or []):
            d[INTERNAS] = [x for x in d[INTERNAS] if x != versao]
        tent = d.get("tentativas") if isinstance(d.get("tentativas"), list) else []
        tent.append({"versao": versao, "onde": "qa", "aprovada": True, "em": banco.agora_iso()})
        d["tentativas"] = tent[-60:]
        d.pop("precisa_de_voce", None)
        _fechar_rodada(d)                       # 16/12: versão aprovada fecha a rodada; o próximo pedido tem as 3 tentativas dele
        fixar_numeros(con, projeto, d)          # 17/12 (onda 10): a versão aparece com o número seguinte ao que o dono viu
    _mexer_dados(con, projeto, mexer)


def fixar_numeros(con, projeto: str, d: dict) -> dict[str, int]:
    """17/12 (onda 10, regra do dono: "não existe V26, V28"): grava em dados["numeros_mostrados"] o número que o dono vê de cada
    versão visível (sem buraco, sem contar tentativa interna). Versão já numerada nunca muda; a de antes da onda 10 entra pela
    posição entre as visíveis."""
    linhas = [dict(r) for r in con.execute("SELECT id, estado, criado FROM versoes WHERE projeto=?", (projeto,))]
    d[banco.NUMEROS] = banco.numeros_mostrados(d, linhas)
    return d[banco.NUMEROS]


def _fechar_rodada(d: dict) -> None:
    """16/12 (achado no ar, Super Kal v13): o teto de tentativas é POR PEDIDO. Sem isto, o pedido seguinte herdava o contador da
    rodada anterior (a v12 passou na 3a tentativa; o ajuste do dono parou na 1a falha dizendo "3 tentativas internas, nenhuma
    mostrada"). Zera o contador e o laço; o histórico técnico (dados["tentativas"]) fica."""
    d["correcoes_auto"] = 0
    d.pop(PORTAO_AUTO, None)                    # 16/12 (onda 9): as barradas no portão também são por pedido
    d.pop("laco", None)
    d.pop(VOLTA_FINAL, None)                    # 18/12 (prova 9): a volta final grátis é por pedido
    d.pop(VOLTA_MECANICA, None)
    d.pop(VOLTAS_PAGAS, None)                   # 19/12: o teto de voltas pagas é por pedido
    d.pop(DO_ENTREGUE, None)
    d.pop(MUDANCA, None)


def mudanca_viva(d: dict | None) -> dict | None:
    """23/12: a mudança direta que está rodando. Sem a marca da rodada (o dono parou, ou mandou outro pedido), a anotação é resto."""
    m = (d or {}).get(MUDANCA)
    return m if isinstance(m, dict) and m.get("de") and m["de"] == d.get(DO_ENTREGUE) else None


def _o_que_segurou(d: dict, motivo: str) -> str:
    """O que a conferência não deixou passar na última tentativa, com o nome que o dono lê ("" = não foi a conferência que parou)."""
    import re
    from motor.api.motivos_qa import nome_curto
    tent = [t for t in (d.get("laco") or {}).get("tentativas") or [] if isinstance(t, dict)]
    ids = [f.get("id") for f in (tent[-1].get("falhas") or []) if isinstance(f, dict) and f.get("id")] if tent else []
    if ids:
        return ", ".join(dict.fromkeys(nome_curto(i) for i in ids))[:120]
    m = re.search(r"não passou na conferência \(([^()]{2,120})\)", motivo or "")
    return m.group(1) if m else ""


def voltar_ao_entregue(con, projeto: str, motivo: str, *, frase: str | None = None) -> bool:
    """A rodada que nasceu de um filme pronto terminou sem versão nova: o projeto volta a «entregue», com o porquê. A tentativa fica no
    histórico técnico. False quando a rodada não nasceu de um filme pronto (ou ele não está mais entregue): segue o caminho de sempre."""
    import re
    d = _dados(con, projeto)
    de = d.get(DO_ENTREGUE)
    if not re.fullmatch(r"v[0-9]{1,4}", str(de or "")):
        return False
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (projeto, de)).fetchone()
    if r is None or r["estado"] != "entregue":
        return False
    parar_relogio(d)
    mudanca, segurou = mudanca_viva(d), _o_que_segurou(d, motivo)      # lidos antes: fechar a rodada apaga os dois
    _fechar_rodada(d)
    for k in ("precisa_de_voce", "melhor_versao"):
        d.pop(k, None)
    if mudanca:
        # 23/12: as mudanças que o dono fez na tela não viraram filme. O filme de antes vale, os pedidos dele voltam a ser os de antes
        # e a tela devolve as mudanças para ele tirar a que não coube
        falta = segurou or "o trabalho parou no meio"
        frase = (f"As mudanças não passaram na conferência ({falta}). O filme de antes continua valendo." if segurou else
                 "As mudanças não ficaram prontas: o trabalho parou no meio. O filme de antes continua valendo.")
        d["mudanca_falhou"] = {"id": mudanca.get("id"), "versao": de, "motivo": falta, "em": banco.agora_iso()}
        if isinstance(mudanca.get("pedidos_antes"), list):
            d["pedidos"] = mudanca["pedidos_antes"]
        else:
            d.pop("pedidos", None)
    con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
    for v in d.get(INTERNAS) or []:             # a tentativa vira histórico: o próximo pedido do dono parte do filme pronto, não dela
        if re.fullmatch(r"v[0-9]{1,4}", str(v)) and int(str(v)[1:]) > int(de[1:]):
            con.execute("UPDATE versoes SET estado='tentativa_reprovada' WHERE projeto=? AND id=? AND estado<>'entregue'", (projeto, v))
    banco.mudar_estado(con, projeto, "entregue", frase or "Tentei uma versão nova do filme pronto, mas ela não passou na conferência. "
                       "O filme pronto continua no ar, como estava.", dados={"sem_versao": True, "de": de, "motivo": (motivo or "")[:300]})
    if mudanca:
        avisos_push.avisar(None, projeto, "precisa", estado="entregue", motivo=frase)      # quem pediu e fechou o aplicativo precisa saber
    return True


def _relogio_novo_se_parado(d: dict) -> None:
    """19/12 (prova 13): pedido novo pelo catálogo depois de uma rodada que parou esperando o dono (relógio parado, sem entrega):
    o relógio recomeça. Sem isto o filme novo herdava o tempo e o custo da rodada parada (prova 13 leu US$ 11,11 e o teto travou
    a primeira correção). Roda ANTES de `marcar_relogio`, que transforma a parada em pausa."""
    r = d.get(RELOGIO) if isinstance(d.get(RELOGIO), dict) else None
    if r and not r.get("fechado") and r.get("parado_em"):
        d.pop(RELOGIO, None)


def _rodada_nova(d: dict, job: dict) -> None:
    """Pedido novo pelo catálogo: fecha a rodada (o relógio já recomeçou no topo de `depois`, se a anterior tinha parado)."""
    _fechar_rodada(d)


def _mexer_dados(con, projeto: str, mexer) -> dict:
    """Lê, muda e grava projetos.dados DENTRO da transação de quem chama (o `depois` roda na transação do worker; a
    banco.atualizar_dados abre a própria e não pode ser chamada daqui)."""
    d = _dados(con, projeto)
    mexer(d)
    con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
    return d


def cota_da_volta(n: int, nb: int, *, onde: str = "qa", so_regra_fixa: bool = False) -> bool:
    """16/12 (onda 9): cabe mais uma volta automática na cota do pedido? `n` = voltas depois de montagem reprovada
    (`correcoes_auto`), `nb` = voltas depois de barrada no portão (`barradas_portao`). Teto total: a próxima tentativa seria a
    (n + nb + 2)a, no máximo MAX_TENTATIVAS_TOTAL.
    Teto de montagens (até MAX_TENTATIVAS_INTERNAS por pedido): só a MONTAGEM reprovada (`onde` = "qa") o consome. Fecho da onda 9
    (achado do revisor): a barrada no portão não renderizou nada, então não pode gastar a vaga da montagem que ainda não aconteceu
    (Super Kal: v16 e v17 montadas e reprovadas, v18 barrada no portão: a 3a montagem prometida tem de acontecer na v19). Antes o
    teto de montagens valia também no portão e a rodada parava na v18 com 3 tentativas, como antes da onda 9.
    refazer.py (montar, conferir ou trocar a música de novo, "parar na 1a reprovação") grava n = 2 E esgota o teto total
    (`barradas_portao`), por isso continua parando também no portão.
    Regra fixa do dono sozinha (o conserto resolve sem decisão nova) ganha UMA montagem a mais, nunca passa do teto total (quem
    chama tira a regra fixa que já falhou no mesmo ponto e a do cérebro fixture)."""
    if n + nb + 2 > MAX_TENTATIVAS_TOTAL:
        return False
    if onde == "portao":
        return True
    return n < MAX_CORRECOES_AUTOMATICAS or (so_regra_fixa and n < MAX_CORRECOES_AUTOMATICAS + 1)


def regras_fixas_que_barram(checagens: list[dict]) -> list[str]:
    """As checagens que barram e se resolvem inteiras por regra fixa do dono (`motivos_qa.so_regra_fixa`, a mesma que o conserto
    aplica). Import leve: o pipeline não carrega o conserto (nem as etapas que ele puxa)."""
    from motor.api.motivos_qa import so_regra_fixa
    return [str(c.get("id")) for c in checagens or [] if isinstance(c, dict) and not c.get("ok") and c.get("bloqueia", True)
            and so_regra_fixa(c)]


def versao_interna(dados: dict, versao) -> bool:
    return versao in ((dados or {}).get(INTERNAS) or [])


def _precisa_de_voce(con, projeto: str, alvo, saida: dict, d: dict, laco: dict) -> None:
    """Teto de tentativas internas (ou cérebro fixture): para ANTES de gastar mais. O projeto fica 'reprovado_qa' ("precisa de
    você") com UMA frase do que falta e do que o editor vai fazer; a tentativa fica escondida ('reprovada_qa' em "internas": não
    toca, não baixa, não é entregue; é só a base da próxima rodada que o dono pedir) e nenhuma "melhor versão" é oferecida."""
    from motor.api.motivos_qa import frase_do_que_falta
    falta = frase_do_que_falta(saida.get("checagens") or [], parou=True)     # fecho da onda 9: o editor parou aqui
    n_tent = len([t for t in laco.get("tentativas") or [] if isinstance(t, dict)])
    # 17/12 (onda 10, regra do dono): a frase diz só o que falta; quantas tentativas internas houve é engenharia (vai em dados)
    msg = f"Parei antes de gastar mais: {falta}"
    d["precisa_de_voce"] = {"frase": msg, "falta": falta, "versao_tecnica": alvo, "em": banco.agora_iso(),
                            "barram": [c.get("id") for c in saida.get("checagens") or [] if not c.get("ok")],
                            "pergunta": _pergunta(saida.get("checagens") or [])}     # 17/12 (onda 11): opções curtas
    d.pop("melhor_versao", None)
    parar_relogio(d)
    con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
    banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"precisa_de_voce": True, "tentativas_internas": n_tent})
    avisos_push.avisar(None, projeto, "precisa", estado="reprovado_qa", motivo=falta)     # aviso no celular do dono, sem número de versão


# ------------------------------------------------------------------ 17/12 (onda 11, vender sem medo): pergunta e relógio
def _pergunta(checagens: list[dict], *, externo: bool = False) -> dict | None:
    """A pergunta com opções curtas de uma parada (`motivos_qa.pergunta_do_que_falta`). Nunca levanta (a frase segue sem ela)."""
    try:
        from motor.api.motivos_qa import pergunta_do_que_falta
        return pergunta_do_que_falta(checagens, parou=True, externo=externo)
    except Exception:  # noqa: BLE001
        return None


def _pergunta_simples(frase: str) -> dict | None:
    try:
        from motor.api.motivos_qa import pergunta_simples
        return pergunta_simples(frase)
    except Exception:  # noqa: BLE001
        return None


def _falta_sem_checagem(saida: dict, *, visivel: bool = False) -> str:
    """A frase de uma parada sem checagem para apontar (a direção não gerou versão nova). Diz o porquê (o motivo da direção, sem
    código) e o que o editor recomenda, nunca só «quer que eu tente outro?»."""
    motivo = str((saida or {}).get("motivo") or "").strip().splitlines()[0][:160] if (saida or {}).get("motivo") else ""
    porque = f" ({motivo})" if motivo else ""
    if visivel:
        return (f"A direção nova saiu igual à versão anterior{porque}, então nada foi montado. "
                "Recomendo eu tentar outro caminho; se preferir, diga na conversa o que mudar.")
    return (f"a correção automática daria o mesmo filme{porque}: recomendo eu tentar outro caminho "
            "(ou diga na conversa o que mudar)?")


RELOGIO = "relogio"           # projetos.dados["relogio"]: a rodada em medição (início, pausas, segundos por etapa)
MEDIDAS = "medidas"           # projetos.dados["medidas"][versao]: tempo de relógio e custo de cada versão entregue


def marcar_relogio(d: dict, job: dict, agora: float | None = None) -> dict:
    """Soma o tempo de relógio da etapa que terminou (da entrada na fila ao fim: inclui a espera, é o que o dono sente).
    A rodada começa no primeiro job depois da última entrega; o tempo parado esperando o dono (`parar_relogio`) vira pausa e
    não conta. Mexe em `d` no lugar."""
    import time as _t
    agora = float(agora if agora is not None else _t.time())
    try:
        t_ini = float(job.get("atualizado") or agora)
    except (TypeError, ValueError):
        t_ini = agora
    t_ini = min(t_ini, agora)
    r = d.get(RELOGIO) if isinstance(d.get(RELOGIO), dict) else None
    if not r or r.get("fechado"):
        r = {"inicio": t_ini, "pausa_s": 0.0, "etapas": {}}
    if r.get("parado_em"):
        r["pausa_s"] = round(float(r.get("pausa_s") or 0) + max(0.0, t_ini - float(r["parado_em"])), 2)
        r.pop("parado_em", None)
    r["inicio"] = min(float(r.get("inicio") or t_ini), t_ini)
    e = r.setdefault("etapas", {}).setdefault(str(job.get("etapa")), {"s": 0.0, "vezes": 0})
    e["s"] = round(float(e.get("s") or 0) + (agora - t_ini), 2)
    e["vezes"] = int(e.get("vezes") or 0) + 1
    r["ultimo"] = agora
    d[RELOGIO] = r
    return r


def parar_relogio(d: dict, agora: float | None = None) -> None:
    """A rodada parou esperando o dono (precisa de você, erro): o tempo até ele voltar não entra no tempo do filme."""
    import time as _t
    r = d.get(RELOGIO) if isinstance(d.get(RELOGIO), dict) else None
    if r and not r.get("fechado") and not r.get("parado_em"):
        r["parado_em"] = float(agora if agora is not None else _t.time())


def custo_da_rodada(cfg, projeto: str, inicio: float, fim: float) -> dict:
    """US$ gastos pelo editor neste projeto entre `inicio` e `fim` (livro cerebro/gastos.py). Gasto fora do editor (ElevenLabs,
    Higgsfield pelas sessões de trabalho) não entra: vai dito em `fora`."""
    import time as _t
    from motor.cerebro import gastos
    ini = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(inicio - 1))
    fi = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(fim + 1))
    linhas = [x for x in gastos.ler(cfg) if x.get("projeto") == projeto and ini <= str(x.get("quando") or "") <= fi]
    por: dict[str, float] = {}
    for x in linhas:
        por[str(x.get("o_que") or "?")] = round(por.get(str(x.get("o_que") or "?"), 0.0) + float(x.get("custo_usd") or 0), 5)
    return {"custo_usd": round(sum(por.values()), 4), "chamadas": len(linhas), "por_tipo": por,
            "estimado": any(x.get("estimado") for x in linhas),
            "fora": "ElevenLabs e Higgsfield usados fora do editor não entram nesta conta"}


def fechar_relogio(d: dict, projeto: str, versao, cfg=None, agora: float | None = None) -> dict | None:
    """A versão foi entregue: grava em dados["medidas"][versao] o tempo de relógio do pedido até a entrega (sem as pausas
    esperando o dono), o tempo por etapa e o custo da rodada. Fecha a rodada. Nunca levanta."""
    import time as _t
    try:
        agora = float(agora if agora is not None else _t.time())
        r = d.get(RELOGIO) if isinstance(d.get(RELOGIO), dict) else None
        if not r or r.get("fechado") or not versao:
            return None
        if r.get("parado_em"):
            r["pausa_s"] = round(float(r.get("pausa_s") or 0) + max(0.0, agora - float(r["parado_em"])), 2)
            r.pop("parado_em", None)
        inicio = float(r.get("inicio") or agora)
        total = max(0.0, agora - inicio - float(r.get("pausa_s") or 0))
        med = {"tempo_s": round(total, 1), "tempo_min": round(total / 60.0, 1), "pausa_s": round(float(r.get("pausa_s") or 0), 1),
               "etapas": {k: {"s": round(float(v.get("s") or 0), 1), "vezes": int(v.get("vezes") or 0)}
                          for k, v in (r.get("etapas") or {}).items()},
               "inicio": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(inicio)),
               "entregue": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(agora))}
        try:
            if cfg is None:
                from motor import config
                cfg = config.carregar()
            med.update(custo_da_rodada(cfg, projeto, inicio, agora))
        except Exception as e:  # noqa: BLE001 - sem o livro, o tempo vale sozinho
            med.update(custo_usd=None, custo_erro=f"{type(e).__name__}")
        m = d.get(MEDIDAS) if isinstance(d.get(MEDIDAS), dict) else {}
        m[str(versao)] = med
        d[MEDIDAS] = dict(list(m.items())[-60:])
        r["fechado"] = True
        d[RELOGIO] = r
        return med
    except Exception:  # noqa: BLE001
        return None


MESMO_PONTO_S = 1.0           # 15/12: a mesma checagem a menos de 1 s do ponto da volta anterior é "o mesmo ponto"
MAX_MESMO_PONTO = 3           # 17/12 (onda 10): a 3a tentativa seguida barrada no mesmo ponto para a rodada (2 estratégias falharam)


def travadas(laco: dict) -> list[str]:
    """17/12 (onda 10, frente C): as checagens que barraram no mesmo ponto em MAX_MESMO_PONTO tentativas seguidas desta rodada."""
    seg = (laco or {}).get("seguidas") if isinstance((laco or {}).get("seguidas"), dict) else {}
    return sorted(k for k, n in seg.items() if int(n or 0) >= MAX_MESMO_PONTO)


def _tempos(v, fundo: int = 0) -> list[float]:
    """Os tempos (s) que uma checagem aponta: todo campo "t" do valor (número, ou o início de [a, b]), em qualquer nível."""
    out: list[float] = []
    if fundo > 6:
        return out
    if isinstance(v, dict):
        for k, x in v.items():
            if k == "t" and isinstance(x, (int, float)) and not isinstance(x, bool):
                out.append(float(x))
            elif k == "t" and isinstance(x, list) and x and isinstance(x[0], (int, float)):
                out.append(float(x[0]))
            else:
                out += _tempos(x, fundo + 1)
    elif isinstance(v, list):
        for x in v[:200]:
            out += _tempos(x, fundo + 1)
    return out


def falhas_da_conferencia(saida: dict) -> list[dict]:
    """[{id, t: [tempos]}] das checagens que barraram a versão (a saída curta da conferência já traz só as que barram)."""
    out = []
    for c in (saida or {}).get("checagens") or []:
        if c.get("ok") or c.get("bloqueia") is False:
            continue
        out.append({"id": str(c.get("id") or "?"), "t": sorted({round(x, 2) for x in _tempos(c.get("valor"))})[:20]})
    return out


def mesmo_ponto(antes: list[dict], agora: list[dict]) -> list[str]:
    """Ids que barraram nas duas voltas seguidas no mesmo ponto: mesmo id e um tempo a menos de 1 s (ou os dois sem tempo)."""
    rep = []
    for f in agora:
        for g in antes:
            if f["id"] != g["id"]:
                continue
            if (not f["t"] and not g["t"]) or any(abs(a - b) < MESMO_PONTO_S for a in f["t"] for b in g["t"]):
                rep.append(f["id"])
                break
    return rep


def registrar_tentativa(d: dict, alvo, saida: dict, *, nova_rodada: bool, onde: str = "qa") -> dict:
    """15/12: guarda em projetos.dados["laco"] o que barrou cada versão desta rodada de correção (a rodada começa quando o
    contador está zerado: pedido do dono, consertar, direção manual). Marca em laco["repetida"] o que barrou no mesmo ponto
    da volta anterior. Mexe em `d` no lugar (quem chama grava).
    16/12 (onda 7): cada tentativa diz onde foi segurada (`onde`: "portao" ou "qa"); o mesmo bloqueio no mesmo ponto da tentativa
    anterior conta como falha do conserto (laco["falhas_do_conserto"]); e o histórico técnico de toda tentativa fica em
    projetos.dados["tentativas"] (as últimas 60, de todas as rodadas), para a engenharia."""
    laco = d.get("laco") if isinstance(d.get("laco"), dict) and not nova_rodada else {}
    tent = [t for t in laco.get("tentativas") or [] if isinstance(t, dict)]
    agora = falhas_da_conferencia(saida)
    rep = mesmo_ponto(tent[-1].get("falhas") or [], agora) if tent and tent[-1].get("versao") != alvo else []
    tent = [t for t in tent if t.get("versao") != alvo] + [{"versao": alvo, "falhas": agora, "onde": onde}]
    falhas_conserto = int(laco.get("falhas_do_conserto") or 0) + len(rep)
    # 17/12 (onda 10, frente C): quantas tentativas SEGUIDAS cada checagem barrou no mesmo ponto (a trava de `reprovou`)
    # Só conta a tentativa cujo caminho é conhecido (dados["estrategias"], gravado na direção): sem saber como ela foi feita, não
    # dá para dizer que repetiu a anterior (versão de antes da onda 10).
    seg_ant = laco.get("seguidas") if isinstance(laco.get("seguidas"), dict) else {}
    conhecida = bool((d.get(ESTRATEGIAS) or {}).get(str(alvo))) if isinstance(d.get(ESTRATEGIAS), dict) else False
    seguidas = {f["id"]: (int(seg_ant.get(f["id"]) or 0) + 1 if f["id"] in rep else 1) for f in agora} if conhecida else {}
    laco = {"tentativas": tent[-12:], "repetida": rep, "falhas_do_conserto": falhas_conserto, "seguidas": seguidas}
    d["laco"] = laco
    hist = d.get("tentativas") if isinstance(d.get("tentativas"), list) else []
    hist.append({"versao": alvo, "onde": onde, "barrou": [f["id"] for f in agora], "repetiu": rep, "nova_rodada": bool(nova_rodada)})
    d["tentativas"] = hist[-60:]
    return laco


def melhor_tentativa(laco: dict) -> dict | None:
    """A versão da rodada com menos checagens que barram (empate: a mais nova), com a lista do que ainda segura."""
    import re
    tent = [t for t in (laco or {}).get("tentativas") or [] if re.match(r"^v[0-9]{1,4}\Z", str(t.get("versao") or ""))]
    if not tent:
        return None
    m = min(tent, key=lambda t: (len(t.get("falhas") or []), -int(str(t["versao"])[1:])))
    return {"versao": m["versao"], "barram": [f["id"] for f in m.get("falhas") or []]}


def nome_curto_seguro(ident: str) -> str:
    try:
        from motor.api.motivos_qa import nome_curto
        return nome_curto(ident)
    except Exception:  # noqa: BLE001 - sem o nome curto, vai o código da checagem
        return str(ident)


def _parar_externo(con, projeto: str, alvo, saida: dict, onde: str = "qa") -> None:
    """02/12: a versão reprovada veio de um EDL mandado de fora (POST .../edl). Sem laço de conserto local (em 02/12 ele queimou
    10 montagens seguidas num EDL externo): para na 1a reprovação, a versão fica `reprovada_qa` (a conferência já gravou) e o
    projeto fica `reprovado_qa` com o motivo. Quem mandou o EDL conserta com o pré-voo e manda de novo."""
    falhas = [f"{c.get('id')}: {str(c.get('detalhe') or '')[:160]}" for c in saida.get("checagens") or []]
    motivo = " | ".join(falhas) or str(saida.get("resumo") or "reprovado")
    de = (saida.get("edl_externo") or {}).get("de")
    quem = "O portão do áudio segurou" if onde == "portao" else "A conferência reprovou"   # 16/12: o portão para antes do render
    if onde == "portao":                # a conferência não rodou (nada montado): a versão fica segurada como a da conferência
        con.execute("UPDATE versoes SET estado='reprovada_qa' WHERE projeto=? AND id=? AND estado IN ('montando','montada')", (projeto, alvo))
    d = _dados(con, projeto)
    if versao_interna(d, alvo):
        # 16/12 (onda 7, fecho): o EDL de fora nasce tentativa interna (api/direcao.versao_de_edl). Reprovado, fica ESCONDIDO
        # ('reprovada_qa' em "internas": não toca, não compara, não é entregue) e a mesa não leva número de versão; quem mandou
        # tem o número na resposta do POST e lê saidas/<p>/<v>/portao.json|qa.json.
        de_txt = f", a partir da {str(de).upper()}" if de and not versao_interna(d, de) else ""
        msg = (f"{quem} o EDL mandado de fora{de_txt}: {motivo[:600]}. Nenhuma versão com defeito foi mostrada; sem conserto "
               "automático: confira com o pré-voo e mande o EDL de novo.")
        falta = None
        try:
            from motor.api.motivos_qa import frase_do_que_falta
            falta = frase_do_que_falta(saida.get("checagens") or [], externo=True)   # fecho da onda 9: sem conserto automático
        except Exception:  # noqa: BLE001 - a frase é só para a tela
            pass
        d["precisa_de_voce"] = {"frase": msg, "falta": falta or msg, "versao_tecnica": alvo, "em": banco.agora_iso(), "edl_externo": True,
                                "pergunta": _pergunta(saida.get("checagens") or [], externo=True)}
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        banco.emitir(con, projeto, "qa_reprovado", etapa=onde, mensagem=msg,
                     dados={"tentativa_interna": True, "edl_externo": True, "tecnico": {"versao": alvo, "motivo": motivo[:1000]}})
        banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"motivo": motivo[:1000], "edl_externo": True, "precisa_de_voce": True})
        return
    msg = (f"{quem} a {str(alvo).upper()} (EDL mandado de fora" + (f", a partir da {str(de).upper()}" if de else "") +
           f"): {motivo[:600]}. Sem conserto automático: confira com o pré-voo e mande o EDL de novo.")
    banco.emitir(con, projeto, "qa_reprovado", etapa="qa", alvo=alvo, mensagem=msg, dados=saida)
    banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"versao": alvo, "motivo": motivo[:1000], "edl_externo": True})


MOTIVOS_TROCA = ("a música escolhida saiu da biblioteca", "a música nova não encaixou no filme", "pedido de troca de música inválido")


PRIORIDADE_MASTER = 9          # a última da fila: montagem (2), conferência (1), entrega (1) e entregas (6) passam na frente


def master_ligado() -> bool:
    """09/12: master 4K automático depois da aprovação. EDITOR_MASTER_4K=0 desliga."""
    import os
    return (os.environ.get("EDITOR_MASTER_4K") or "1").strip() != "0"


def enfileirar_master(con, arm, projeto: str, versao: str) -> dict | None:
    """09/12: o dono aprovou `versao`: o master 4K (a mesma EDL remontada das gravações originais em 2160x3840, etapa "master"
    em motor/etapas/montagem/master.py) entra na fila. Só com o EDL e o filme da versão guardados (sem eles não há o que
    remontar nem o áudio aprovado para copiar). Idempotente: aprovar de novo devolve o job a 'pendente' (é o "tentar de novo")."""
    if not master_ligado() or arm is None:
        return None
    base = f"saidas/{projeto}/{versao}"
    if not (arm.existe(f"{base}/edl.json") and arm.existe(f"{base}/final.mp4")):
        return None

    def mexer(d):
        m = d.setdefault("master_4k", {}).setdefault(versao, {})
        m.pop("motivo", None)
        m.update(estado="na_fila", em=banco.agora_iso())
    banco.atualizar_dados(con, projeto, mexer)
    banco.enfileirar(con, "master", projeto, versao, prioridade=PRIORIDADE_MASTER)
    return {"estado": "na_fila"}


def _volta_da_troca(con, job: dict, msg: str) -> bool:
    """Troca de música que falhou de vez (onda 3): a versão de origem continua entregue e intacta, então o projeto volta para
    'entregue' com a frase do motivo, em vez de ir a 'erro' (o dono não perde a tela do filme pronto por uma troca opcional).
    Só quando a versão de origem ainda existe e está entregue; senão segue o caminho de sempre ('erro')."""
    import re
    ent = job.get("entrada")
    if isinstance(ent, str):
        try:
            ent = json.loads(ent or "{}")
        except ValueError:
            ent = {}
    tt = (ent or {}).get("trocar_trilha") if isinstance(ent, dict) else None
    ce = ((ent or {}).get("consertar_entregue") or ((ent or {}).get("reencaixar") and ent.get("versao_anterior"))) if isinstance(ent, dict) else None
    if not isinstance(tt, dict) and not isinstance(ce, str):
        return False
    de = str(tt.get("de") or "") if isinstance(tt, dict) else ce
    if not re.match(r"^v[0-9]{1,3}\Z", de):
        return False
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (job["projeto"], de)).fetchone()
    if r is None or r["estado"] != "entregue":
        return False
    if isinstance(ce, str):
        frase = "Não consegui terminar a versão nova agora. O filme pronto continua no ar, como estava."
        if not voltar_ao_entregue(con, job["projeto"], msg, frase=frase):
            banco.mudar_estado(con, job["projeto"], "entregue", frase, dados={"detalhe": (msg or "")[:300]})
        return True
    base = (msg or "").split(":", 1)[0].strip()
    if base in MOTIVOS_TROCA or re.match(r"^a v[0-9]{1,3} não tem direção guardada\Z", base):
        motivo = base.replace(f"a {de} ", f"a {de.upper()} ")
    elif base.startswith("a direção da versão de origem ficou fora do schema"):
        motivo = f"a direção guardada da {de.upper()} não pôde ser reaproveitada"
    else:
        from motor.etapas import passos
        motivo = passos.causa(msg or "")
    frase = ("A troca de música não deu certo" + (f" ({motivo})" if motivo else "") +
             f". A {de.upper()} continua pronta e guardada; se quiser, peça outra música na conversa.")
    banco.mudar_estado(con, job["projeto"], "entregue", frase, dados={"detalhe": (msg or "")[:300]})
    return True


def falha_definitiva(con, job: dict, mensagem: str) -> None:
    """Job que não vai mais ser tentado. Arquivo: fica de fora (com aviso) e o projeto segue com o resto.
    Qualquer outra etapa: o projeto vai para 'erro' com a mensagem (o relógio do site para e o dono vê o motivo)."""
    from motor.etapas import passos
    etapa, projeto, alvo = job["etapa"], job["projeto"], job.get("alvo")
    msg = (mensagem or "").strip().splitlines()[-1][:300] if mensagem else "falhou"
    if etapa in FUNDO:                  # entregas/espelho: o filme e o original estão seguros no editor; o projeto não vai a "erro"
        from motor.backup import sem_segredo     # o detalhe técnico fica no log do servidor; o dono lê uma frase clara
        print(f"[{etapa}] {projeto}/{alvo}: {sem_segredo(msg)}", flush=True)
        if etapa == "master":           # 09/12: o filme aprovado continua pronto; a frase do motivo (disco, fonte) vai junto
            claro = msg if str(msg).startswith("Master 4K") else None
            banco.emitir(con, projeto, "aviso", alvo=None if alvo in (None, "-") else alvo,
                         mensagem=claro or f"O master 4K da {str(alvo).upper()} não saiu. O filme aprovado continua pronto.")
            return
        o_que = {"entregas": "O envio para a página de entregas", "dropbox": f"O envio da {str(alvo).upper()} ao Dropbox"}.get(
            etapa, "A cópia do material no Cloudflare")
        banco.emitir(con, projeto, "aviso", alvo=None if alvo in (None, "-") else alvo,
                     mensagem=f"{o_que} não deu certo agora. O material está seguro no editor.")
        return
    nums = passos.numeros_do_job(con, job)
    if etapa in ETAPAS_DE_ARQUIVO and alvo not in (None, "-"):
        con.execute("UPDATE arquivos SET estado='falhou' WHERE projeto=? AND id=?", (projeto, alvo))
        nome = con.execute("SELECT nome FROM arquivos WHERE projeto=? AND id=?", (projeto, alvo)).fetchone()
        # frase para o dono (o nome do arquivo pode aparecer para ele; ao Nimbus só chega como de_fora) e o técnico recolhido
        quem = f"O vídeo {nums['n']} ({nome['nome'] if nome else alvo})" if nums.get("n") else f"O arquivo {nome['nome'] if nome else alvo}"
        from motor import importar                            # aqui dentro: importar já puxa o banco, e a mesa não precisa dele no boot
        if str(msg).startswith(importar.MSG_SEM_ESPACO):      # o disco encheu: o vídeo não tem defeito, e o dono precisa saber
            resto = str(msg)[len(importar.MSG_SEM_ESPACO) + 2:]
            frase = f"Nada foi importado: faltou espaço no disco do editor. {resto[:1].upper()}{resto[1:]}"
        else:
            frase = f"{quem} não pôde ser lido e ficou de fora. O resto do material segue."
        banco.emitir(con, projeto, "aviso", etapa=etapa, alvo=alvo, mensagem=frase, dados={"detalhe": msg})
        r = con.execute("SELECT SUM(estado='analisado') lidos, SUM(estado NOT IN ('analisado','falhou')) pendentes "
                        "FROM arquivos WHERE projeto=?", (projeto,)).fetchone()
        if (r["pendentes"] or 0) == 0 and not (r["lidos"] or 0) and _dados(con, projeto).get("envio_fechado"):
            banco.mudar_estado(con, projeto, "erro", "Nenhum arquivo do envio pôde ser lido. Mande o material de novo.")
            avisos_push.avisar(None, projeto, "erro", motivo="nenhum arquivo do envio pôde ser lido", estado="erro")
        else:
            tentar_dirigir(con, projeto)
        return
    if etapa == "direcao" and _volta_da_troca(con, job, msg):
        return
    if etapa in ("montagem", "qa", "entrega") and alvo not in (None, "-"):
        con.execute("UPDATE versoes SET estado='erro' WHERE projeto=? AND id=? AND estado!='entregue'", (projeto, alvo))
    if voltar_ao_entregue(con, projeto, msg, frase="Tentei uma versão nova do filme pronto e o trabalho parou no meio. "
                          "O filme pronto continua no ar, como estava."):
        return
    frase = passos.frase_erro(etapa, n=nums.get("n"), versao=nums.get("versao"), e=msg, vai_tentar=False)
    from motor import disco                                   # 09/12: a causa (disco) e o conserto vão na frase do dono
    if str(msg).startswith(disco.MSG):
        base = passos.frase_erro(etapa, n=nums.get("n"), versao=nums.get("versao"), definitivo=True)[:-1]
        frase = f"{base}: {msg}. Libere espaço (apague versões antigas) e peça para refazer."
    try:
        _mexer_dados(con, projeto, parar_relogio)          # 17/12 (onda 11): a espera pelo dono não entra no tempo do filme
    except Exception:  # noqa: BLE001, S110
        pass
    banco.mudar_estado(con, projeto, "erro", frase, dados={"detalhe": msg})
    avisos_push.avisar(None, projeto, "erro", motivo=frase, estado="erro")                      # aviso no celular do dono


def reconciliar(con) -> int:
    """Roda no start do worker. Se a máquina caiu entre 'concluir' e 'depois' (antes da transação única), um projeto
    pode ter ficado parado com o último job 'feito' e nada na fila. Para cada projeto aberto e parado, reaplica o
    'depois' do job feito mais recente (idempotente: enfileirar não duplica; etapas pulam o que já têm).

    10/12 (p_03f1398673, v9 ressuscitada duas vezes): o dono parou o projeto e cada deploy reabria a esteira a partir da
    direção já descartada (montagem, conferência e conserto sozinhos, 6 vezes por subida, uma por worker). Agora:
    - projeto 'parado' não volta: o /parar promete que nada novo começa sozinho;
    - se o job mais recente do projeto foi cancelado (/parar ou reprovação do dono), não há o que reaplicar;
    - a checagem e o 'depois' rodam na MESMA transação: os outros workers que sobem juntos veem o job já na fila."""
    n = 0
    abertos = con.execute(f"SELECT id FROM projetos WHERE estado NOT IN ({','.join('?' * len(ESTADOS_PARADOS))})",
                          ESTADOS_PARADOS).fetchall()
    _ph = ",".join("?" * len(FUNDO))
    for p in abertos:
        pid = p["id"]
        con.execute("BEGIN IMMEDIATE")
        try:
            feito = _reaplicar_um(con, pid, _ph)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        n += feito
    return n


def _reaplicar_um(con, pid: str, _ph: str) -> int:
    est = con.execute("SELECT estado FROM projetos WHERE id=?", (pid,)).fetchone()
    if est is None or est["estado"] in ESTADOS_PARADOS:      # relido dentro da transação: outro worker pode ter mudado
        return 0
    ativo = con.execute(f"SELECT 1 FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando') AND etapa NOT IN ({_ph}) LIMIT 1",
                        (pid, *FUNDO)).fetchone()
    if ativo:
        return 0
    ultimo = con.execute(f"SELECT estado FROM jobs WHERE projeto=? AND etapa NOT IN ({_ph}) ORDER BY atualizado DESC, rowid DESC LIMIT 1",
                         (pid, *FUNDO)).fetchone()
    if ultimo is None or ultimo["estado"] != "feito":        # o último foi cancelado ou falhou: nada caiu entre concluir e depois
        return 0
    j = con.execute(f"SELECT * FROM jobs WHERE projeto=? AND estado='feito' AND etapa NOT IN ({_ph}) ORDER BY atualizado DESC, rowid DESC LIMIT 1",
                    (pid, *FUNDO)).fetchone()
    job = dict(j)
    job["entrada"] = json.loads(job["entrada"] or "{}")
    saida = json.loads(job["saida"]) if job.get("saida") else {}
    if job["etapa"] == "entrega" and est["estado"] == "dirigindo":
        return 0                    # o dono reprovou depois da entrega: a nova direção já foi pedida pela rota
    depois(con, job, saida)
    return 1
