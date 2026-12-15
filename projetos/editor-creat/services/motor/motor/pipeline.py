"""Encadeamento das etapas. Chamado pelo worker depois que um job termina bem.

Fluxo (ARQUITETURA.md §3):
  arquivo registrado -> ingest(arquivo) -> analise(arquivo)
  [todas as análises prontas + envio fechado + pedido] -> catalogo -> direcao -> montagem(versao) -> qa(versao)
  qa aprovado -> entrega(versao)      qa reprovado -> direcao de novo com o relatório (até 2 vezes) -> senão 'reprovado_qa'
"""
from __future__ import annotations

import json

from motor import avisos_push, banco

MAX_CORRECOES_AUTOMATICAS = 2


def _dados(con, projeto: str) -> dict:
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
    return json.loads(r["dados"]) if r else {}


ETAPAS_DE_ARQUIVO = ("ingest", "analise")
FUNDO = ("entregas", "espelho", "master", "dropbox")   # etapas de fundo: fora do encadeamento do filme (falha nunca põe o projeto em erro)
ESTADOS_FINAIS = ("entregue", "erro", "reprovado_qa")
# 10/12: o que o reinício não reabre sozinho. "parado" não é final (o dono volta com consertar, direção manual ou refazer),
# mas nada começa sozinho nele.
ESTADOS_PARADOS = ESTADOS_FINAIS + ("parado",)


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
        "SELECT alvo FROM jobs WHERE projeto=? AND etapa IN ('montagem','qa') AND estado IN ('pendente','rodando')", (projeto,))]
    if not any(re.match(r"^v[0-9]{1,4}\Z", str(a or "")) and int(str(a)[1:]) > n for a in ativas):
        return False
    banco.emitir(con, projeto, "etapa_progresso", etapa="montagem", alvo=versao,
                 mensagem=f"A {versao} foi deixada de lado: já existe uma versão mais nova.")
    return True


def depois(con, job: dict, saida: dict | None) -> None:
    etapa, projeto, alvo = job["etapa"], job["projeto"], job.get("alvo")
    saida = saida or {}
    if etapa == "ingest":
        con.execute("UPDATE arquivos SET estado='ingerido' WHERE projeto=? AND id=?", (projeto, alvo))
        banco.enfileirar(con, "analise", projeto, alvo, prioridade=4)
    elif etapa == "analise":
        con.execute("UPDATE arquivos SET estado='analisado' WHERE projeto=? AND id=?", (projeto, alvo))
        from motor.etapas import espelho
        espelho.enfileirar(con, projeto, alvo)          # cópia no Cloudflare (desligada sem o "pode" do dono); não atrasa a edição
        tentar_dirigir(con, projeto)
    elif etapa == "catalogo":
        banco.enfileirar(con, "direcao", projeto, entrada=saida, prioridade=2)
    elif etapa == "direcao":
        versao = saida.get("versao") or "v1"
        if saida.get("cerebro"):
            d = _dados(con, projeto)
            d["cerebro_ultimo"] = saida["cerebro"]
            con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
        if saida.get("sem_versao"):
            # 15/12 (releitura): a direção não gerou versão (igual à anterior, ou a correção desfaria um pedido do dono): nada monta
            # e o projeto volta ao dono com o porquê
            est = saida.get("estado_projeto") if saida.get("estado_projeto") in ("entregue", "reprovado_qa") else "reprovado_qa"
            banco.mudar_estado(con, projeto, est, saida.get("mensagem") or "A direção nova não mudou o filme; nada foi montado.",
                               dados={"sem_versao": True, "de": saida.get("de"), "motivo": str(saida.get("motivo") or "")[:300]})
            if est == "reprovado_qa":
                avisos_push.avisar(None, projeto, "precisa", versao=saida.get("de"), estado=est)
            return
        banco.enfileirar(con, "montagem", projeto, versao, prioridade=2)
        banco.mudar_estado(con, projeto, "montando", f"Direção pronta. Montando a versão {versao}.")
    elif etapa == "montagem":
        if _superada(con, projeto, alvo):
            return
        banco.enfileirar(con, "qa", projeto, alvo, prioridade=1)
        banco.mudar_estado(con, projeto, "conferindo", "Conferência automática (áudio, logo, legendas, zona segura).")
    elif etapa == "qa":
        if saida.get("aprovado"):
            banco.enfileirar(con, "entrega", projeto, alvo, prioridade=1)
        else:
            if _superada(con, projeto, alvo):
                return
            if saida.get("edl_externo"):
                _parar_externo(con, projeto, alvo, saida)
                return
            d = _dados(con, projeto)
            n = int(d.get("correcoes_auto", 0))
            # 15/12 (releitura, item 16): teto real do laço. Cada volta automática (conserto rápido ou diretor) conta nas 2, e a
            # mesma checagem barrando no mesmo ponto duas vezes seguidas para o laço já (mais uma volta daria o mesmo filme).
            laco = registrar_tentativa(d, alvo, saida, nova_rodada=n == 0)
            repetida = laco.get("repetida") or []
            if _cerebro_fixo(d):
                n = MAX_CORRECOES_AUTOMATICAS   # fixture devolve a mesma direção: refazer gastaria 2 renders à toa
            if n < MAX_CORRECOES_AUTOMATICAS and not repetida:
                d["correcoes_auto"] = n + 1
                con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
                banco.enfileirar(con, "direcao", projeto, entrada={"corrigir_qa": saida, "versao_anterior": alvo}, prioridade=1)
                # 09/12 (teste no ar): a faixa dizia "voz_externa, logo_100". O dono lê o nome da conferência, não o código.
                from motor.api.motivos_qa import nome_curto
                falhou = ", ".join(nome_curto(c.get("id", "?")) for c in (saida.get("checagens") or []) if not c.get("ok"))[:120] or "conferência"
                banco.emitir(con, projeto, "qa_reprovado", etapa="qa", alvo=alvo,
                             mensagem=f"{str(alvo).upper()} não passou ({falhou}); corrigindo sozinho.", dados=saida)
                # 09/12 (dono: "não sei se está sendo corrigido"): a faixa do projeto diz que está corrigindo, não "conferindo"
                banco.mudar_estado(con, projeto, "dirigindo", f"Corrigindo sozinho a {str(alvo).upper()} (tentativa {n + 1} de "
                                   f"{MAX_CORRECOES_AUTOMATICAS}): {falhou}.")
            else:
                melhor = melhor_tentativa(laco)
                d["melhor_versao"] = melhor
                con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), projeto))
                if _cerebro_fixo(d):
                    msg = "A conferência reprovou (cérebro fixture não corrige sozinho). Precisa de olho humano."
                else:
                    from motor.api.motivos_qa import nome_curto
                    porque = (f"a conferência barrou de novo no mesmo ponto ({', '.join(nome_curto(x) for x in repetida[:3])})" if repetida
                              else "o ajuste automático não resolveu em 2 voltas")
                    msg = f"A conferência reprovou e {porque}. Precisa de olho humano."
                if melhor:
                    barram = ", ".join(nome_curto_seguro(x) for x in melhor["barram"][:4]) or "nada"
                    msg += f" A melhor versão é a {str(melhor['versao']).upper()} (segura só em: {barram}): ficou marcada para você."
                banco.mudar_estado(con, projeto, "reprovado_qa", msg, dados={"melhor_versao": melhor} if melhor else None)
                avisos_push.avisar(None, projeto, "precisa", versao=(melhor or {}).get("versao") or alvo, estado="reprovado_qa")     # aviso no celular do dono
    elif etapa == "entrega":
        banco.mudar_estado(con, projeto, "entregue", "Vídeo pronto.")
        if (_dados(con, projeto).get("dropbox") or {}).get("pedido"):     # 10/12: o filme cai sozinho na pasta do Dropbox do dono
            banco.enfileirar(con, "dropbox", projeto, alvo, prioridade=6)
        avisos_push.avisar(None, projeto, "pronta", versao=alvo, estado="entregue")             # aviso no celular do dono
        banco.emitir(con, projeto, "entregue", etapa="entrega", alvo=alvo, dados=saida)


MESMO_PONTO_S = 1.0           # 15/12: a mesma checagem a menos de 1 s do ponto da volta anterior é "o mesmo ponto"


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


def registrar_tentativa(d: dict, alvo, saida: dict, *, nova_rodada: bool) -> dict:
    """15/12: guarda em projetos.dados["laco"] o que barrou cada versão desta rodada de correção (a rodada começa quando o
    contador está zerado: pedido do dono, consertar, direção manual). Marca em laco["repetida"] o que barrou no mesmo ponto
    da volta anterior. Mexe em `d` no lugar (quem chama grava)."""
    laco = d.get("laco") if isinstance(d.get("laco"), dict) and not nova_rodada else {}
    tent = [t for t in laco.get("tentativas") or [] if isinstance(t, dict)]
    agora = falhas_da_conferencia(saida)
    rep = mesmo_ponto(tent[-1].get("falhas") or [], agora) if tent and tent[-1].get("versao") != alvo else []
    tent = [t for t in tent if t.get("versao") != alvo] + [{"versao": alvo, "falhas": agora}]
    laco = {"tentativas": tent[-12:], "repetida": rep}
    d["laco"] = laco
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


def _parar_externo(con, projeto: str, alvo, saida: dict) -> None:
    """02/12: a versão reprovada veio de um EDL mandado de fora (POST .../edl). Sem laço de conserto local (em 02/12 ele queimou
    10 montagens seguidas num EDL externo): para na 1a reprovação, a versão fica `reprovada_qa` (a conferência já gravou) e o
    projeto fica `reprovado_qa` com o motivo. Quem mandou o EDL conserta com o pré-voo e manda de novo."""
    falhas = [f"{c.get('id')}: {str(c.get('detalhe') or '')[:160]}" for c in saida.get("checagens") or []]
    motivo = " | ".join(falhas) or str(saida.get("resumo") or "reprovado")
    de = (saida.get("edl_externo") or {}).get("de")
    msg = (f"A conferência reprovou a {str(alvo).upper()} (EDL mandado de fora" + (f", a partir da {str(de).upper()}" if de else "") +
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
    if not isinstance(tt, dict):
        return False
    de = str(tt.get("de") or "")
    if not re.match(r"^v[0-9]{1,3}\Z", de):
        return False
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (job["projeto"], de)).fetchone()
    if r is None or r["estado"] != "entregue":
        return False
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
    frase = passos.frase_erro(etapa, n=nums.get("n"), versao=nums.get("versao"), e=msg, vai_tentar=False)
    from motor import disco                                   # 09/12: a causa (disco) e o conserto vão na frase do dono
    if str(msg).startswith(disco.MSG):
        base = passos.frase_erro(etapa, n=nums.get("n"), versao=nums.get("versao"), definitivo=True)[:-1]
        frase = f"{base}: {msg}. Libere espaço (apague versões antigas) e peça para refazer."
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
