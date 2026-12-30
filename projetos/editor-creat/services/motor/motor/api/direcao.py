"""Rotas da frente B: pedido do dono (texto ou áudio) e reprovação de versão (vira regra + checagem + nova direção).

Sob /v1 e atrás do token do motor (api/app.py). Entrada validada na borda (pydantic); erros em pt-BR.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from motor import banco, config, pipeline
from motor import pedido as PED
from motor.etapas import armazem_b
from motor.memoria.loja import Loja

rotas = APIRouter(tags=["direcao"])
TipoVideo = Literal["auto", "evento", "empresa", "daily_vlog", "anuncio", "depoimento", "bastidor"]
Modo = Literal["auto", "criativo", "ultra", "cinema", "ia", "clean", "serio", "fala"]
Destino = Literal["reels", "stories", "tiktok", "shorts", "feed", "youtube"]


@contextmanager
def _con():
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        yield cfg, con
    finally:
        con.close()


def _projeto(con, pid: str) -> dict:
    r = con.execute("SELECT * FROM projetos WHERE id=?", (pid,)).fetchone()
    if r is None:
        raise HTTPException(404, "projeto não encontrado")
    d = dict(r)
    d["dados"] = json.loads(d["dados"] or "{}")
    return d


def _armazem(cfg):
    from motor.provedores import armazenamento_de
    return armazem_b.Armazem(dados=cfg.dados, provedor=armazenamento_de(cfg))


class PedidoEntrada(BaseModel):
    texto: Optional[str] = Field(None, max_length=4000)
    audio_chave: Optional[str] = Field(None, max_length=500)
    tipo_video: TipoVideo = "auto"
    modo: Modo = "auto"
    ambiente: Literal["auto", "loja", "rua_dia", "rua_noite", "academia", "palco", "neutro"] = "auto"
    vozes: Literal["auto", "uma", "varias"] = "auto"
    duracao_alvo: Optional[float] = Field(None, ge=5, le=600)
    destino: list[Destino] = Field(default_factory=lambda: ["reels"], max_length=6)
    formato: Literal["9:16", "1:1", "4:5", "16:9"] = "9:16"
    # para qual cliente é o filme (onda 4, D48): mesmo slug das entregas e das marcas ("Super Kal" e "super_kal" -> "super-kal").
    # Com logo cadastrada em marcas/<slug>/logo.png, o fecho assina com ela sem o diretor precisar lembrar.
    cliente: Optional[str] = Field(None, max_length=80)
    obrigatorio: list[str] = Field(default_factory=list, max_length=20)
    proibido: list[str] = Field(default_factory=list, max_length=20)
    ajustes_de: Optional[str] = Field(None, pattern=r"^v[0-9]{1,3}$")

    @field_validator("obrigatorio", "proibido")
    @classmethod
    def _itens(cls, v):
        if any(len(x) > 200 for x in v):
            raise ValueError("cada item tem no máximo 200 caracteres")
        return [x.strip() for x in v if x.strip()]

    @field_validator("cliente")
    @classmethod
    def _cliente(cls, v):
        if v is None or not v.strip():
            return None
        from motor import marcas
        s = marcas.slug(v)
        if s is None:
            raise ValueError("nome de cliente inválido")
        return s

    @model_validator(mode="after")
    def _um_dos_dois(self):
        if not (self.texto and self.texto.strip()) and not self.audio_chave:
            raise ValueError("mande o pedido em texto ou a chave do áudio gravado")
        if self.audio_chave and (self.audio_chave.startswith("/") or ".." in self.audio_chave):
            raise ValueError("chave de áudio inválida")
        return self


class Reprovacao(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=1000)
    # 15/12 (decisão do dono, releitura item 2): "Pedir ajuste" vale só para este filme. Regra da casa (para TODOS os filmes) só
    # quando o dono marca de propósito; antes vinha marcado e cada reprovação virava regra global (8 regras no ar).
    vira_regra: bool = False       # True: além de refazer, grava regra, checagem e vocabulário da casa
    # 09/12 (ajuste direto): o ponto do player quando o dono diz "aqui"/"esse trecho", em segundos no filme DESTA versão
    t_player: Optional[float] = Field(None, ge=0, le=6 * 3600)


def _transcrever_pedido(cfg, arm, chave: str) -> str:
    from motor.provedores import provedor
    try:
        tr = provedor("transcricao", cfg)
    except ModuleNotFoundError as e:
        raise HTTPException(503, "transcrição do áudio ainda não está disponível neste motor; mande o pedido em texto") from e
    if not arm.existe(chave):
        raise HTTPException(404, "áudio do pedido não encontrado no armazenamento")
    r = tr.transcrever(arm.caminho(chave), idioma="pt", palavras=False, dicas=["creat.MTT", "Ruan", "Xande", "Marcos"])
    return " ".join(s["texto"].strip() for s in r.get("segmentos", [])).strip()


@rotas.get("/projetos/{pid}/pedido")
def ler_pedido_gravado(pid: str):
    """19/12 (prova 13): o pedido gravado do projeto, inteiro (dados.pedido guarda só 200 caracteres), para repetir o mesmo
    pedido sem mudar nada."""
    with _con() as (cfg, con):
        _projeto(con, pid)
        arm = _armazem(cfg)
        try:
            return arm.ler_json(f"projetos/{pid}/pedido.json")
        except FileNotFoundError:
            raise HTTPException(404, "o projeto ainda não tem pedido") from None


@rotas.post("/projetos/{pid}/pedido", status_code=201)
def gravar_pedido(pid: str, corpo: PedidoEntrada):
    import validar
    with _con() as (cfg, con):
        proj = _projeto(con, pid)
        # o tipo escolhido em "Novo projeto" vale quando o pedido não diz outro (o formulário do pedido não manda tipo)
        tipo = corpo.tipo_video
        if tipo == "auto" and (proj.get("tipo_video") or "auto") != "auto":
            tipo = proj["tipo_video"]
        arm = _armazem(cfg)
        texto = (corpo.texto or "").strip()
        if corpo.audio_chave and not texto:
            texto = _transcrever_pedido(cfg, arm, corpo.audio_chave)
            if not texto:
                raise HTTPException(422, "não deu para entender o áudio do pedido; grave de novo ou mande em texto")
        pedido = {"versao": "1", "projeto": pid, "texto": texto, "audio": corpo.audio_chave, "tipo_video": tipo, "modo": corpo.modo, "ambiente": corpo.ambiente, "vozes": corpo.vozes, "cliente": corpo.cliente,
                  "destino": corpo.destino, "formato": corpo.formato, "duracao_alvo": corpo.duracao_alvo, "obrigatorio": corpo.obrigatorio,
                  "proibido": corpo.proibido, "referencias": [], "ajustes_de": corpo.ajustes_de, "criado_em": banco.agora_iso()}
        from motor import serie
        pedido = serie.no_pedido(pedido, proj["dados"].get("serie"))      # 21/12: filme de uma série continua sendo só o filme dele
        if pedido.get("serie") and corpo.duracao_alvo is None:
            # 21/12 (revisão): «faz um vídeo curtinho» regravado num filme da série vale mais que a duração que a pauta deu
            from motor.etapas import duracao_pedida
            palavra = duracao_pedida.por_palavra(texto)
            if palavra and not duracao_pedida.em_numero(pedido) and texto != (arm.pedido(pid) or {}).get("texto"):
                pedido["duracao_alvo"] = palavra
        erros = validar.erros("pedido", pedido)
        if erros:
            raise HTTPException(422, "pedido inválido: " + "; ".join(erros[:3]))
        arm.gravar_json(f"projetos/{pid}/pedido.json", pedido)
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()
        dados = json.loads(r["dados"] or "{}")
        dados["pedido"] = {"texto": texto[:200], "tipo_video": tipo, "modo": corpo.modo, **({"cliente": corpo.cliente} if corpo.cliente else {})}
        dados.pop("precisa_de_voce", None)   # 18/12 (prova 8): pedido novo, a pergunta da rodada anterior não vale mais
        dados.pop("volta_final_de", None)
        dados.pop("volta_mecanica_de", None)
        dados.pop("voltas_pagas", None)
        dados.pop(pipeline.DO_ENTREGUE, None)
        # 15/12 (releitura, onda 1): o pedido do começo também é lido; o que ele restringe (sem @, fala natural) entra na lista
        # viva e o que o editor ainda não faz (formato 4:5, 3D) é dito agora, antes da direção
        leitura = ler_pedido(cfg, texto, formato=corpo.formato, inicial=True)
        # no pedido do começo só valem as restrições (não há versão anterior para "música diferente" ou "gancho novo")
        leitura = dict(leitura, itens=[i for i in leitura["itens"] if i["tipo"] == "restricao"],
                       avisos=[a for a in leitura["avisos"] if a != PED.AVISO_VAGO])
        if leitura["itens"]:
            PED.registrar(dados, texto, leitura, de=None, antes=None, em=banco.agora_iso())
            if pedido.get("serie"):
                dados["pedidos"] = PED.sem_telas_do_tema(dados["pedidos"])
        con.execute("UPDATE projetos SET dados=?, atualizado=? WHERE id=?", (json.dumps(dados), banco.agora_iso(), pid))
        banco.emitir(con, pid, "estado", mensagem="Pedido recebido.", dados={"pedido": texto[:200]})
        if leitura.get("itens") or leitura.get("avisos"):
            avisar_leitura(con, pid, leitura)
        dirigindo = pipeline.tentar_dirigir(con, pid)
        return {"pedido": pedido, "dirigindo": dirigindo}


def _retirar_das_entregas(con, pid: str, versao: str) -> dict | None:
    """Versão reprovada que estava (ou ia) na página de entregas do Cloudflare sai de lá (etapa de fundo, sem esperar a rede).
    15/12 (revisão da onda 1): devolve como a entrega estava antes (None se nada saiu), para a direção desfazer a retirada
    quando a rodada termina sem versão nova ("Nada montado": o filme entregue continua sendo o entregue)."""
    import copy
    from motor import entregas_r2
    if not entregas_r2.ligado():
        return None
    marcou = {}

    def mexer(d):
        e = (d.get("entregas") or {}).get(versao)
        if e and e.get("estado") in ("no_ar", "pendente", "enviando"):
            marcou["antes"] = copy.deepcopy(e)
            e.update(estado="retirando", acao="retirar", proxima=None, proxima_ts=None)
    banco.atualizar_dados(con, pid, mexer)
    if marcou:
        banco.enfileirar(con, "entregas", pid, versao, entrada={"acao": "retirar"}, prioridade=6)
    return marcou.get("antes")


@rotas.post("/projetos/{pid}/versoes/{versao}/consertar", status_code=202)
def consertar_versao(pid: str, versao: str):
    """28/11: "Consertar só o que falhou". A versão mais nova que a conferência segurou volta para a direção com o relatório da
    conferência: o editor conserta só o ponto reprovado no EDL dela (sem refazer a direção) e monta a versão seguinte. O que não
    tem conserto local cai na direção normal, como sempre."""
    import re
    if not re.fullmatch(r"v[0-9]{1,3}", versao):
        raise HTTPException(422, "versão inválida")
    with _con() as (cfg, con):
        _projeto(con, pid)
        # 29/11: qualquer versão segurada pela conferência (não só a mais nova): a V28 tinha menos erro que a V29 e era dela
        # que o conserto devia partir
        v = con.execute("SELECT id, estado FROM versoes WHERE projeto=? AND id=?", (pid, versao)).fetchone()
        if v is None:
            raise HTTPException(404, "versão não encontrada")
        if v["estado"] == "entregue":
            return _consertar_entregue(cfg, con, pid, versao)
        # 21/12 (Super Kal do açougue): a tentativa que o portão segurou também serve de partida. A v1 era a melhor direção e só
        # tinha defeito que se conserta de graça; a volta paga refez o filme inteiro, mais fraco
        if v["estado"] not in ("reprovada_qa", "tentativa_reprovada"):
            raise HTTPException(409, f"a {versao} não está segurada pela conferência (está {v['estado']})")
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('direcao','portao','montagem','qa','entrega') AND estado IN ('pendente','rodando') LIMIT 1",
                       (pid,)).fetchone():
            raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar")
        # 22/12 (batida de loja, v16): a régua da conferência mudou depois da reprovação (o defeito era alarme falso do conferente).
        # Consertar partia de um relatório velho, não achava o que mexer e o filme ficava parado. Confere de novo primeiro; o que
        # continuar reprovado segue para o conserto grátis sozinho.
        from motor import refazer as RF
        try:
            RF.executar(cfg, pid, "conferencia", versao=versao, segue_consertando=True)
            return {"consertando": True, "reconferindo": True, "versao": versao}
        except RF.Recusa:                                   # nada mudou na conferência (ou a tentativa não tem filme): o conserto de sempre
            if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando') LIMIT 1", (pid,)).fetchone():
                raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar") from None     # clique duplo
        try:
            qa = _armazem(cfg).ler_json(f"saidas/{pid}/{versao}/qa.json")
        except FileNotFoundError:
            raise HTTPException(404, "a conferência desta versão não foi guardada") from None
        d = _projeto(con, pid)["dados"]
        d["correcoes_auto"] = 0
        d.pop("barradas_portao", None)   # 16/12 (fecho da onda 9): a cota do portão também é por pedido
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
        banco.enfileirar(con, "direcao", pid, entrada={"corrigir_qa": qa, "versao_anterior": versao}, prioridade=1)
        banco.mudar_estado(con, pid, "dirigindo", f"Consertando só o que a conferência reprovou na {versao.upper()}.")
        return {"consertando": True, "versao": versao}


def _consertar_entregue(cfg, con, pid: str, versao: str) -> dict:
    """22/12 (batida de loja, v16: entregue com «sonduria» na legenda, que o exame antigo não via): o exame ganhou régua nova DEPOIS da entrega.
    A versão entregue não muda de estado em momento nenhum (o link do cliente e o download continuam); a legenda dela é conferida de novo pela
    gravação e, achando erro, nasce uma versão nova pelo conserto grátis (etapas/direcao.consertar_entregue). Sem régua nova, recusa."""
    from motor import refazer as RF
    # a tentativa escondida que não passou (v17) não conta: o filme pronto continua sendo o mais novo que o dono tem
    p = RF.entregue_pode(con, pid, versao)
    if p:
        raise HTTPException(409, p)
    if not RF._chave_mudou(RF._arm(cfg), pid, versao):
        raise HTTPException(409, f"a {versao} foi entregue e nada mudou na conferência desde então")
    if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('catalogo','direcao','portao','montagem','qa','entrega') AND estado IN "
                   "('pendente','rodando') LIMIT 1", (pid,)).fetchone():
        raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar")
    RF._gravar_dados(con, pid, lambda d: RF._do_entregue(d, versao))
    # `rodada`: cada pedido é um pedido novo (sem ela, o segundo clique devolvia a tentativa anterior, já reprovada)
    banco.enfileirar(con, "direcao", pid, entrada={"consertar_entregue": versao, "versao_anterior": versao, "rodada": banco.agora_iso()},
                     prioridade=1)
    banco.mudar_estado(con, pid, "dirigindo", "Conferindo a legenda de novo pela gravação. O filme pronto continua no ar.")
    return {"consertando": True, "entregue": True, "versao": versao}


@rotas.post("/projetos/{pid}/versoes/{versao}/reencaixar", status_code=202)
def reencaixar_versao(pid: str, versao: str):
    """23/12: a equipe pede a MESMA direção (já paga) encaixada com as regras de hoje. Nunca chama o diretor e não mexe em versão aprovada; se
    a conferência reprovar o resultado, o editor para e espera. A versão de partida fica como está."""
    from motor import refazer as RF
    from motor.conversa import acoes
    if not RF.RE_V.fullmatch(versao):
        raise HTTPException(422, "versão inválida")
    with _con() as (cfg, con):
        _projeto(con, pid)
        v = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, versao)).fetchone()
        if v is None:
            raise HTTPException(404, "versão não encontrada")
        if versao in (acoes._dados(con, pid).get("aprovadas") or {}) or v["estado"] not in ("entregue", "reprovada_qa", "tentativa_reprovada"):
            raise HTTPException(409, f"a {versao} já foi aprovada ou não está pronta (está {v['estado']})")
        f = RF.fila_ocupada(con, pid)
        if f:
            raise HTTPException(409, RF._frase_fila(f))
        arm = _armazem(cfg)
        from motor.etapas import direcao as DIR
        n = versao[1:]
        try:
            edl, d = arm.ler_json(f"saidas/{pid}/{versao}/edl.json"), arm.ler_json(f"projetos/{pid}/direcao_{n}.json")
        except FileNotFoundError:
            raise HTTPException(404, f"a {versao} não tem a direção guardada") from None
        if not DIR.vale_reencaixar(edl, d, None, pedido_da_equipe=True):
            raise HTTPException(409, f"a {versao} já está com as regras de hoje, ou foi escrita à mão")
        prontas = [r["id"] for r in con.execute("SELECT id FROM versoes WHERE projeto=? AND estado='entregue' ORDER BY CAST(substr(id, 2) AS INTEGER) DESC", (pid,))]
        for q in prontas:                                       # a direção da versão antiga não tem o que o dono mudou na tela depois dela
            if int(q[1:]) > int(n) and ((RF._json(arm, f"saidas/{pid}/{q}/edl.json") or {}).get("origem") or {}).get("mudancas"):
                raise HTTPException(409, f"a {q} tem mudanças feitas na tela, e encaixar a {versao} deixaria elas de fora")
        pronta = versao if v["estado"] == "entregue" else next(iter(prontas), None)      # se não der em filme novo, o projeto volta para este
        RF._gravar_dados(con, pid, (lambda x: RF._do_entregue(x, pronta)) if pronta else RF._sem_correcao_auto)
        banco.enfileirar(con, "direcao", pid, entrada={"reencaixar": True, "versao_anterior": versao, "rodada": banco.agora_iso()}, prioridade=1)
        banco.mudar_estado(con, pid, "dirigindo", f"Encaixando de novo a direção da {versao.upper()} com as regras de hoje, sem nova direção.")
        return {"reencaixando": True, "versao": versao}


class EscolhaCerebro(BaseModel):
    cerebro: Literal["gemini", "anthropic"]
    modelo: str = ""


@rotas.get("/cerebro/escolha")
def cerebro_escolha():
    """03/12: o cérebro que dirige o editor (tela Sistema) e as opções que o servidor tem chave para usar."""
    from motor.cerebro import escolha
    return {**escolha.ler(), **escolha.opcoes(), **_efetivo()}


def _efetivo() -> dict:
    """09/12 (tela Sistema): quem dirige AGORA de verdade. No automático do Gemini, o modelo que respondeu por último
    (o mais forte que a conta alcançou) ou, antes da primeira chamada, o primeiro da fila; e o cérebro da conversa."""
    from motor.cerebro import escolha, gemini_vertex
    cfg = config.carregar()
    cer = escolha.cerebro_efetivo(cfg) or cfg.provedor_efetivo("cerebro")
    if cer == "gemini":
        mod = escolha.modelo_gemini(cfg) or gemini_vertex.CerebroGemini._melhor or gemini_vertex.modelos(cfg)[0]
    else:
        mod = escolha.modelo_claude(cfg) or cfg.modelo_direcao
    try:
        conv = escolha.cerebro_conversa(cfg)
    except Exception:  # noqa: BLE001
        conv = None
    return {"efetivo": {"cerebro": cer, "modelo": mod, "nome": escolha.nome_modelo(mod), "conversa": conv,
                        "modelo_conversa": cfg.modelo_conversa, "nome_conversa": escolha.nome_modelo(cfg.modelo_conversa)}}


@rotas.put("/cerebro/escolha")
def cerebro_escolher(corpo: EscolhaCerebro):
    from motor.cerebro import escolha, gemini_vertex
    try:
        atual = escolha.gravar(corpo.cerebro, corpo.modelo)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    gemini_vertex.CerebroGemini._melhor = None            # a próxima chamada procura de novo o mais forte (ou usa o fixado)
    return {**atual, **escolha.opcoes(), **_efetivo()}


@rotas.get("/atualizacoes")
def atualizacoes():
    """03/12: a pesquisa semanal de novidades (aba Atualizações)."""
    from motor import novidades
    cfg = config.carregar()
    import os
    return {**novidades.ultima(cfg), "ligada": os.environ.get("EDITOR_NOVIDADES", "1").strip() != "0"}


@rotas.post("/atualizacoes/buscar")
def atualizacoes_buscar():
    """Roda a pesquisa agora (em segundo plano); a aba mostra quando terminar."""
    import threading
    from motor import novidades
    cfg = config.carregar()
    threading.Thread(target=lambda: novidades.rodar(cfg), daemon=True, name="novidades-agora").start()
    return {"buscando": True}


@rotas.post("/atualizacoes/modelo/{mid}/remover")
def atualizacoes_remover_modelo(mid: str):
    """21/12: tira da fila do cérebro um modelo que a aba Atualizações instalou."""
    from motor import novidades
    if not novidades.remover_modelo(config.carregar(), mid):
        raise HTTPException(404, "esse modelo não está na lista dos instalados pela aba")
    return {"removido": mid}


@rotas.post("/atualizacoes/{ident}/desfazer")
def atualizacoes_desfazer(ident: str):
    from motor import novidades
    if not novidades.desfazer_regra(ident):
        raise HTTPException(404, "essa regra não existe mais")
    return {"desfeita": ident}


@rotas.get("/cerebro/teste")
def cerebro_teste():
    """29/11: pergunta curta a cada cérebro, de dentro do editor, para ver qual responde (e o erro real de quem não responde)."""
    import os
    import time as _t
    out = {"cerebro_configurado": config.carregar().cerebro, "gemini": None, "claude": None}
    from motor.cerebro import gemini_vertex
    if gemini_vertex.disponivel():
        t0 = _t.monotonic()
        try:
            texto, uso = gemini_vertex.CerebroGemini()._gerar(None, ["Responda só: ok"], max_saida=1024, json_saida=False, prazo_s=45)   # 10/12: com 40 o modelo que pensa estourava o limite e o teste dava falha falsa
            out["gemini"] = {"ok": True, "resposta": texto.strip()[:40], "s": round(_t.monotonic() - t0, 1)}
        except Exception as e:  # noqa: BLE001 - o erro é o que interessa
            out["gemini"] = {"ok": False, "erro": f"{type(e).__name__}: {str(e)[:400]}"}
    else:
        out["gemini"] = {"ok": False, "erro": "sem EDITOR_VERTEX_KEY"}
    if os.environ.get("EDITOR_ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY"):
        try:
            # 10/12: testa os modelos que de fato trabalham (o que dirige e o da conversa), não o leve; um centavo cada
            from motor.cerebro import escolha as _esc
            cfg_ = config.carregar()
            cli = config.cliente_anthropic()
            alvo = {"direcao": _esc.modelo_claude(cfg_) or cfg_.modelo_direcao}
            if not str(cfg_.modelo_conversa).startswith("gemini-"):
                alvo["conversa"] = cfg_.modelo_conversa
            modelos = {}
            for papel, mod in alvo.items():
                t0 = _t.monotonic()
                try:
                    m = cli.messages.create(model=mod, max_tokens=16, messages=[{"role": "user", "content": "Responda só: ok"}])
                    modelos[papel] = {"modelo": mod, "ok": True, "s": round(_t.monotonic() - t0, 1)}
                except Exception as e:  # noqa: BLE001 - o erro é o que interessa
                    modelos[papel] = {"modelo": mod, "ok": False, "erro": f"{type(e).__name__}: {str(e)[:200]}"}
            ok = all(x["ok"] for x in modelos.values())
            out["claude"] = {"ok": ok, "resposta": "ok" if ok else None, "modelos": modelos,
                             **({} if ok else {"erro": "; ".join(f"{p}: {x['erro']}" for p, x in modelos.items() if not x["ok"])})}
        except Exception as e:  # noqa: BLE001
            out["claude"] = {"ok": False, "erro": f"{type(e).__name__}: {str(e)[:300]}"}
    return out


@rotas.post("/projetos/{pid}/revisao", status_code=202)
def revisao(pid: str, corpo: dict | None = None):
    """30/11: o editor passa a ENXERGAR o material: refaz só a visão (descrição do que aparece em cada cena, Gemini pelo Vertex) de
    todos os arquivos do projeto, sem transcrever de novo, e refaz o catálogo (que dispara a direção). Custo: centavos do crédito do Google."""
    import threading
    with _con() as (cfg, con):
        _projeto(con, pid)
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('catalogo','direcao','portao','montagem','qa','entrega','analise','ingest') AND estado IN ('pendente','rodando') LIMIT 1", (pid,)).fetchone():
            raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar (ou use /parar)")
        from motor.cerebro import gemini_vertex
        if not gemini_vertex.disponivel():
            raise HTTPException(503, "sem EDITOR_VERTEX_KEY: a visão com Gemini não está ligada")
        banco.mudar_estado(con, pid, "analisando", "Olhando o material de novo (visão com Gemini).")
    threading.Thread(target=_revisar_visao, args=(pid, bool((corpo or {}).get("forcar"))), daemon=True).start()
    return {"revisando": True}


def _revisar_visao(pid: str, forcar: bool = False) -> None:
    """forcar (01/12): refaz a visão de TODOS os arquivos, mesmo os já vistos pelo Gemini (prompt novo com emoção por momento)."""
    from motor.provedores.visao_vertex import VisaoVertex, fontes_video
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        arm = _armazem(cfg)
        vis = VisaoVertex(cfg)
        chaves = sorted(k for k in arm.listar(f"derivados/{pid}/") if k.endswith("/analise.json"))
        so = (_projeto(con, pid)["dados"].get("serie") or {}).get("arquivos")
        if so:                              # 21/12: num filme da série, só os vídeos dele são vistos (e pagos) de novo
            chaves = [k for k in chaves if k.split("/")[-2] in so]
        for i, k in enumerate(chaves, 1):
            try:
                a = arm.ler_json(k)
                if not forcar and (a.get("visao") or {}).get("provedor") == "vertex":
                    continue
                base = k.rsplit("/", 1)[0]
                ing = arm.ler_json(f"{base}/ingest.json")
                quadros = [(q["t"], arm.caminho(q["chave"])) for q in ing["derivados"].get("quadros_chave") or []]
                ctx = {"midia": a["midia"], "transcricao": a["transcricao"], "sinais": a["sinais"],
                       "picos": (a["sinais"].get("energia") or {}).get("picos", []), "fala_pct": (a["sinais"].get("energia") or {}).get("fala_pct", 0), "quadros": quadros,
                       "video": lambda ing=ing: fontes_video(arm.caminho, ing)}       # 01/12: assiste o vídeo com áudio
                v = vis.descrever(None, [], ctx)
                if v and v.get("provedor") == "vertex":
                    a["visao"] = v
                    wav = ing["derivados"].get("audio_wav")
                    if "voz" not in a["sinais"] and wav:       # 22/12: a testemunha da emoção, a mesma medida da análise (nunca levanta)
                        from motor.etapas.analise import altura_da_voz
                        voz = altura_da_voz(arm, base, arm.caminho(wav))
                        if voz:
                            a["sinais"]["voz"] = voz
                    arm.gravar_json(k, a)
                banco.emitir(con, pid, "etapa_progresso", etapa="analise", mensagem=f"Visão com Gemini: {i}/{len(chaves)} arquivos ({len((v or {}).get('momentos', []))} momentos).")
            except Exception as e:  # noqa: BLE001 - um arquivo que falha não derruba os outros
                banco.emitir(con, pid, "etapa_progresso", etapa="analise", mensagem=f"Visão: {k.split('/')[-2]} ficou como estava ({type(e).__name__}).")
        banco.enfileirar(con, "catalogo", pid, prioridade=3)
        banco.mudar_estado(con, pid, "catalogando", "Visão pronta: refazendo o catálogo e a direção.")
    except Exception as e:  # noqa: BLE001
        banco.emitir(con, pid, "etapa_erro", etapa="analise", mensagem=f"A revisão da visão parou ({type(e).__name__}: {str(e)[:160]}).")
    finally:
        con.close()


@rotas.post("/projetos/{pid}/parar")
def parar(pid: str):
    """29/11: pare de editar. Cancela o que está na fila ou rodando deste projeto (a versão em andamento fica como está); nada novo
    começa sozinho depois. Para voltar: consertar, direção manual ou refazer."""
    import time as _t
    with _con() as (cfg, con):
        _projeto(con, pid)
        cur = con.execute("UPDATE jobs SET estado='cancelado', erro='parado pelo dono', atualizado=? WHERE projeto=? AND estado IN ('pendente','rodando')",
                          (_t.time(), pid))
        pipeline._mexer_dados(con, pid, lambda d: d.pop(pipeline.DO_ENTREGUE, None))        # 22/12: a rodada acabou aqui
        banco.mudar_estado(con, pid, "parado", "Edição parada.")
        return {"parado": True, "cancelados": cur.rowcount}


@rotas.post("/projetos/{pid}/pedidos/{pedido_id}/revogar")
def revogar_pedido(pid: str, pedido_id: str):
    """19/12 (prova 12): tira um pedido da lista viva sem apagar o histórico (estado 'revogado': a direção, o conserto e a
    conferência deixam de cobrá-lo). Só com o projeto parado (nada na fila nem rodando dele)."""
    import re as _re
    if not _re.fullmatch(r"pd[0-9]{1,4}", pedido_id):
        raise HTTPException(422, "pedido inválido")
    with _con() as (cfg, con):
        d = _projeto(con, pid)["dados"]
        ocupado = con.execute("SELECT COUNT(*) FROM jobs WHERE projeto=? AND estado IN ('pendente','rodando')", (pid,)).fetchone()[0]
        if ocupado:
            raise HTTPException(409, "o projeto está trabalhando agora: revogue com ele parado")
        lista = d.get("pedidos") if isinstance(d.get("pedidos"), list) else []
        alvo = next((x for x in lista if isinstance(x, dict) and x.get("id") == pedido_id), None)
        if alvo is None:
            raise HTTPException(404, "pedido não encontrado")
        alvo["estado"] = "revogado"
        alvo["revogado_em"] = banco.agora_iso()
        for it in alvo.get("itens") or []:
            if isinstance(it, dict):
                it["estado"] = "revogado"
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
        return {"revogado": pedido_id, "vivos": [x.get("id") for x in PED.vivos(d)]}


@rotas.get("/projetos/{pid}/catalogo")
def ler_catalogo(pid: str):
    """29/11: o catálogo do projeto (o que o diretor lê: falas F.., momentos M.., trechos por fonte) para quem escreve a direção."""
    with _con() as (cfg, con):
        _projeto(con, pid)
        arm = _armazem(cfg)
        try:
            return {"texto": arm.caminho(f"projetos/{pid}/catalogo.txt").read_text(encoding="utf-8"), "catalogo": arm.ler_json(f"projetos/{pid}/catalogo.json")}
        except FileNotFoundError:
            raise HTTPException(404, "o catálogo ainda não foi montado") from None


@rotas.post("/projetos/{pid}/direcao-manual", status_code=202)
def direcao_manual(pid: str, corpo: dict):
    """29/11: direção escrita por uma pessoa (ou pela sessão do Claude) no lugar do diretor: o resolvedor do editor monta o EDL e a
    montagem segue, sem chamar o cérebro e sem crédito de API. {"direcao": {...schema direcao...}, "giro": {"C07": 270}}."""
    import validar
    d = (corpo or {}).get("direcao")
    if not isinstance(d, dict):
        raise HTTPException(422, "mande {\"direcao\": {...}}")
    erros = validar.erros("direcao", d)
    if erros:
        raise HTTPException(422, f"direção fora do schema: {erros[:4]}")
    giro = {str(k): int(v) for k, v in ((corpo or {}).get("giro") or {}).items() if int(v) in (0, 90, 180, 270)}
    with _con() as (cfg, con):
        _projeto(con, pid)
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('direcao','portao','montagem','qa','entrega') AND estado IN ('pendente','rodando') LIMIT 1",
                       (pid,)).fetchone():
            raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar")
        dd = _projeto(con, pid)["dados"]
        dd["correcoes_auto"] = 0
        dd.pop("barradas_portao", None)   # 16/12 (fecho da onda 9): a cota do portão também é por pedido
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(dd), pid))
        banco.enfileirar(con, "direcao", pid, entrada={"direcao_manual": d, "giro": giro, "nonce": __import__("uuid").uuid4().hex}, prioridade=1)
        banco.mudar_estado(con, pid, "dirigindo", "Direção manual recebida: montando o filme com ela.")
        return {"dirigindo": True}


@rotas.post("/projetos/{pid}/versoes/{versao}/edl", status_code=202)
def versao_de_edl(pid: str, versao: str, corpo: dict):
    """29/11: conserto feito fora (com a mesma régua da conferência, nas fontes do projeto) entra como versão nova e vai direto para
    a montagem, sem diretor e sem crédito de API. `versao` é a versão de onde o EDL saiu (a direção dela é copiada)."""
    import copy
    import re
    import validar
    from motor import banco as B
    if not re.fullmatch(r"v[0-9]{1,3}", versao):
        raise HTTPException(422, "versão inválida")
    edl = (corpo or {}).get("edl")
    if not isinstance(edl, dict):
        raise HTTPException(422, "mande {\"edl\": {...}}")
    erros = validar.erros("edl", edl)
    if erros:
        raise HTTPException(422, f"EDL inválido: {erros[:3]}")
    with _con() as (cfg, con):
        _projeto(con, pid)
        if con.execute("SELECT 1 FROM versoes WHERE projeto=? AND id=?", (pid, versao)).fetchone() is None:
            raise HTTPException(404, "versão não encontrada")
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('direcao','portao','montagem','qa','entrega') AND estado IN ('pendente','rodando') LIMIT 1",
                       (pid,)).fetchone():
            raise HTTPException(409, "o editor ainda está trabalhando neste projeto; espere terminar")
        arm = _armazem(cfg)
        indice = arm.ler_json(f"projetos/{pid}/direcoes.json", padrao={"por_entrada": {}, "ultima": 0})
        from motor.etapas.direcao import maior_versao
        n = max(int(indice.get("ultima", 0)), maior_versao(con, pid)) + 1
        v = f"v{n}"
        try:
            d_ant = arm.ler_json(f"projetos/{pid}/direcao_{versao[1:]}.json")
        except FileNotFoundError:
            raise HTTPException(404, "a direção desta versão não foi guardada") from None
        edl = copy.deepcopy(edl)
        edl.setdefault("origem", {}).update({"versao": v, "cerebro": "conserto_local", "conserto_externo": {"de": versao}})
        arm.gravar_json(f"projetos/{pid}/direcao_{n}.json", d_ant)
        arm.gravar_json(f"projetos/{pid}/uso_{n}.json", {"versao": v, "chamadas": [], "total": {"entrada": 0, "saida": 0, "custo_usd": 0.0},
                                                          "cerebro": "conserto_local"})
        arm.gravar_json(f"saidas/{pid}/{v}/edl.json", edl)
        indice["ultima"] = n
        arm.gravar_json(f"projetos/{pid}/direcoes.json", indice)
        con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, pid, "montando", B.agora_iso()))
        d = _projeto(con, pid)["dados"]
        d["correcoes_auto"] = 0
        d.pop("barradas_portao", None)   # 16/12 (fecho da onda 9): a cota do portão também é por pedido
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
        # 16/12 (onda 7, fecho; revisão: "continua existindo um caminho em que uma versão sai com bloqueio e aparece na tela"): o
        # EDL mandado de fora também nasce TENTATIVA INTERNA (some da tela até a conferência completa aprovar) e passa pelo portão
        # do áudio antes do render, como toda versão de direção ou conserto. Reprovou: _parar_externo para na 1a vez (sem laço)
        # e a tentativa fica escondida; quem mandou lê saidas/<p>/<v>/portao.json|qa.json (a resposta leva o número).
        from motor import pipeline
        from motor.etapas import prevoo
        pipeline.marcar_interna(con, pid, v)
        portao = prevoo.portao_ligado() and prevoo.portao_registrado()
        B.enfileirar(con, "portao" if portao else "montagem", pid, v, prioridade=1)
        B.mudar_estado(con, pid, "montando", "Conserto recebido (EDL de fora): " + ("conferindo o áudio antes de montar o vídeo."
                                                                                   if portao else "montando o filme."))

        return {"versao": v, "de": versao, "tentativa_interna": True}


def _fontes_seguras(cfg, edl: dict) -> None:
    """O pré-voo lê os arquivos que o EDL aponta: nada fora do armazenamento do editor (sem «..»; caminho absoluto só dentro
    da pasta de dados do motor)."""
    import pathlib
    raiz = pathlib.Path(cfg.dados).resolve()
    for fid, f in (edl.get("fontes") or {}).items():
        for campo in ("chave", "audio"):
            c = (f or {}).get(campo)
            if not c:
                continue
            if ".." in pathlib.PurePosixPath(str(c)).parts:
                raise HTTPException(422, f"fonte {fid}: {campo} com «..» não é aceita")
            if str(c).startswith("/") and not pathlib.Path(c).resolve().is_relative_to(raiz):
                raise HTTPException(422, f"fonte {fid}: {campo} fora do armazenamento do editor")


@rotas.post("/projetos/{pid}/prevoo")
def prevoo(pid: str, corpo: dict):
    """02/12: pré-voo do EDL SEM render (segundos, não 10 a 15 min de montagem). Mesmo corpo do POST .../edl ({"edl": {...}}).
    Devolve o que a montagem mexeria e o que a conferência reprovaria antes de montar: cortes de voz (com o ponto que a montagem
    escolheria), linha do tempo (planos, voz, duração, motion e tempos das props) e legenda. Não cria versão nem job."""
    import validar
    from motor.etapas import prevoo as PV
    from motor.etapas.montagem.comum import Fontes
    edl = (corpo or {}).get("edl")
    if not isinstance(edl, dict):
        raise HTTPException(422, "mande {\"edl\": {...}}")
    erros = validar.erros("edl", edl)
    if erros:
        raise HTTPException(422, f"EDL inválido: {erros[:3]}")
    with _con() as (cfg, con):
        _projeto(con, pid)
    _fontes_seguras(cfg, edl)
    arm = _armazem(cfg)

    return PV.conferir(edl, Fontes(edl, arm, cfg.dados), cfg)


class LegendaPost(BaseModel):
    texto: str = Field(..., max_length=2200)

    @field_validator("texto")
    @classmethod
    def _texto(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("a legenda do post não pode ficar vazia")
        return v


@rotas.put("/projetos/{pid}/versoes/{versao}/legenda-post")
def trocar_legenda_post(pid: str, versao: str, corpo: LegendaPost):
    """02/12: o diretor manda a legenda do post pronta para uma versão JÁ entregue (a entrega gerava sempre gancho + CTA).
    Grava no entrega.json da versão e, com ela no ar na página de entregas, na legenda da pasta (mesmo caminho do envio)."""
    import re
    from motor.etapas import entregas as ENT
    if not re.fullmatch(r"v[0-9]{1,3}", versao):
        raise HTTPException(422, "versão inválida")
    with _con() as (cfg, con):
        _projeto(con, pid)
        v = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, versao)).fetchone()
        if v is None:
            raise HTTPException(404, "versão não encontrada")
        if v["estado"] != "entregue":
            raise HTTPException(409, f"a {versao} não foi entregue (está {v['estado']}): para a próxima entrega, mande post.legenda no EDL")
        arm = _armazem(cfg)
        if not arm.existe(f"saidas/{pid}/{versao}/entrega.json"):
            raise HTTPException(404, "a entrega desta versão não foi guardada")
        return ENT.trocar_legenda_post(con, arm, pid, versao, corpo.texto)


@rotas.post("/projetos/{pid}/versoes/{versao}/reprovar")
def reprovar(pid: str, versao: str, corpo: Reprovacao):
    with _con() as (cfg, con):
        _projeto(con, pid)
        v = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, versao)).fetchone()
        if v is None:
            raise HTTPException(404, "versão não encontrada")
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa='direcao' AND estado='rodando'", (pid,)).fetchone():
            raise HTTPException(409, "a direção já está refazendo este projeto; espere a nova versão")
        if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND alvo=? AND etapa IN ('portao','montagem','qa','entrega') AND estado='rodando'",
                       (pid, versao)).fetchone():
            raise HTTPException(409, f"a versão {versao} está sendo montada/conferida agora; reprove quando ela terminar")
        # o que ainda estava na fila para esta versão não roda mais (senão a versão reprovada seria entregue depois)
        con.execute("UPDATE jobs SET estado='cancelado', erro='versão reprovada pelo dono', atualizado=? "
                    "WHERE projeto=? AND alvo=? AND etapa IN ('portao','montagem','qa','entrega') AND estado='pendente'",
                    (__import__("time").time(), pid, versao))
        cerebro = None
        try:
            from motor.provedores import provedor
            cerebro = provedor("cerebro", cfg)
        except Exception:  # noqa: BLE001 - sem cérebro, a heurística da loja resolve
            cerebro = None
        # 09/12: pedido preso a um ponto do vídeo ("tira esse trecho", com o instante do player) é deste filme; nunca vira
        # regra da casa (e não gasta a chamada que escreve a regra).
        vira_regra = bool(corpo.vira_regra) and corpo.t_player is None
        if vira_regra:
            r = Loja().registrar_reprovacao(pid, versao, corpo.motivo, cerebro=cerebro)
        else:
            r = {"regra": None, "checagem": None, "vocabulario": []}
        if r.get("uso"):                                   # a nota virou regra pelo Haiku: o gasto vai ao livro
            from motor.cerebro import gastos
            gastos.registrar(cfg, "regra", r["uso"], projeto=pid, versao=versao)
        con.execute("UPDATE versoes SET estado='reprovada', reprovacao=? WHERE projeto=? AND id=?", (corpo.motivo, pid, versao))
        from motor import cliente as _cliente
        # 15/12 (revisão da onda 1): guarda quais links fecharam e como a entrega estava; se a direção terminar sem versão nova
        # ("Nada montado"), a etapa de direção reabre esses links e devolve o filme à página (motor/etapas/direcao.sem_versao)
        _cliente.preparar(con)
        links = [r["id"] for r in con.execute("SELECT id FROM links_cliente WHERE projeto=? AND versao=? AND revogado IS NULL", (pid, versao))]
        _cliente.revogar_versao(con, pid, versao)          # link do cliente desta versão fecha (de vez, se vier versão nova)
        entrega_antes = _retirar_das_entregas(con, pid, versao)
        # 15/12 (releitura, onda 1): o leitor do pedido classifica (pontual, revisão, recriação), quebra em itens conferíveis e
        # diz ANTES de rodar o que o editor ainda não faz; o pedido entra na lista viva do projeto (projetos.dados.pedidos)
        leitura = ler_pedido(cfg, corpo.motivo, t_player=corpo.t_player)
        antes = None
        try:
            antes = PED.assinatura(_armazem(cfg).ler_json(f"saidas/{pid}/{versao}/edl.json"))
        except Exception:  # noqa: BLE001 - sem o EDL da versão, os itens relativos (música diferente) ficam sem conferência
            antes = None
        d = _projeto(con, pid)["dados"]
        d["correcoes_auto"] = 0            # nova rodada pedida pelo dono: o auto-ajuste do QA volta a ter as 2 tentativas
        d.pop("barradas_portao", None)     # 16/12 (fecho da onda 9): a cota do portão também é por pedido
        d.pop("precisa_de_voce", None)     # 18/12 (prova 7): respondida a pergunta, a tela não mostra mais "precisa de você"
        d.pop("volta_final_de", None)      # 18/12 (prova 9): pedido novo, a volta final grátis volta a valer
        d.pop("volta_mecanica_de", None)
        d.pop("voltas_pagas", None)
        d.pop(pipeline.DO_ENTREGUE, None)  # 22/12: pedido novo do dono: o diretor pode voltar
        novo = PED.registrar(d, corpo.motivo, leitura, de=versao, antes=antes, em=banco.agora_iso())
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
        avisar_leitura(con, pid, leitura, versao=versao)
        entrada = {"reprovacao": corpo.motivo, "versao_anterior": versao, "pedido_id": novo["id"], "estado_antes": v["estado"]}
        if links or entrega_antes:
            entrada["desfazer"] = {"links": links, "entrega": entrega_antes}
        if corpo.t_player is not None:
            entrada["t_player"] = round(float(corpo.t_player), 2)
        banco.enfileirar(con, "direcao", pid, entrada=entrada, prioridade=1)
        banco.mudar_estado(con, pid, "dirigindo", f"Versão {versao} reprovada: virou regra da casa. Refazendo a direção." if vira_regra
                           else f"Ajuste da {versao} pedido (só neste projeto). Refazendo a direção.")
        return {"regra": r["regra"], "checagem": r["checagem"], "vocabulario": r["vocabulario"], "nova_direcao": True, "leitura": leitura}


def ler_pedido(cfg, texto: str, *, t_player=None, formato: str | None = None, inicial: bool = False) -> dict:
    """15/12: a leitura do pedido (motor/pedido.py), com quantas músicas a biblioteca tem (uma só: trocar a música vira aviso)."""
    try:
        n = len(armazem_b.trilhas(cfg))
    except Exception:  # noqa: BLE001 - sem a biblioteca, sem o aviso de música
        n = None
    return PED.ler(texto, t_player=t_player, n_trilhas=n, formato=formato, inicial=inicial)


def avisar_leitura(con, pid: str, leitura: dict, *, versao: str | None = None) -> None:
    """15/12: o que o leitor entendeu vai para a mesa antes de rodar; o que o editor ainda não faz vai como aviso, sem travar."""
    banco.emitir(con, pid, "etapa_progresso", etapa="direcao", alvo=versao, mensagem=PED.resumo(leitura),
                 dados={"pedido_lido": {k: leitura.get(k) for k in ("classe", "itens", "manter", "avisos", "vago")}})
    for a in leitura.get("avisos") or []:
        banco.emitir(con, pid, "aviso", etapa="direcao", alvo=versao, mensagem=a)


@rotas.get("/memoria")
def memoria():
    loja = Loja()
    from motor.etapas import cor as COR
    from motor.etapas.direcao import MODOS
    from motor.etapas.qa import EM_OBSERVACAO
    # onda 3 (R19): cada item ganha, opcionais, apagavel, de_onde (com o nome do projeto, se ele ainda existe) e ao_apagar;
    # o vocabulário ganha id. O resto igual
    cad = loja.itens_caderno()
    pids = {i["de_onde"]["projeto"] for t in cad.values() for i in t if i.get("de_onde")}
    nomes = {}
    if pids:
        with _con() as (_cfg, con):
            q = ",".join("?" * len(pids))
            nomes = {r["id"]: r["nome"] for r in con.execute(f"SELECT id, nome FROM projetos WHERE id IN ({q})", tuple(pids))}
    for t in cad.values():
        for i in t:
            if i.get("de_onde") and i["de_onde"]["projeto"] in nomes:
                i["de_onde"]["nome"] = nomes[i["de_onde"]["projeto"]]
    checagens = [dict(c, gravidade="observacao") if c.get("tipo") in EM_OBSERVACAO and c.get("gravidade") == "bloqueia" else c
                 for c in cad["checagens"]]          # o Caderno diz a verdade: checagem em observação ainda só avisa
    return {"regras": cad["regras"], "checagens": checagens, "vocabulario": cad["vocabulario"], "modelos": loja.nomes_modelos(),
            "modos": [m for m in (loja.modo(n) for n in MODOS) if m],
            "looks": COR.catalogo(),
            "raiz_isolada": bool(os.environ.get("EDITOR_MEMORIA"))}


@rotas.post("/projetos/{pid}/limpar-versoes")
def limpar_versoes_rota(pid: str, corpo: dict):
    """01/12: apaga todas as versões do projeto menos as de `manter` (arquivos, página de entregas e linhas do banco).
    {"manter": ["v138"], "simular": true} só conta o que sairia."""
    from motor import apagar
    with _con() as (cfg, _):
        try:
            return apagar.limpar_versoes(cfg, pid, list((corpo or {}).get("manter") or []), simular=bool((corpo or {}).get("simular")))
        except apagar.Recusa as e:
            raise HTTPException(e.status, e.frase) from None
