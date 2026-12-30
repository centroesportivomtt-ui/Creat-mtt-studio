"""Etapa 'direcao' (frente B): catálogo + pedido + memória (+ relatório do QA / reprovação do dono) -> direção -> EDL.

Fluxo por versão (ARQUITETURA.md §3, §7):
  1. prompt = sistema (diretor.md + regras + modelos + casos) | catálogo (prefixo em cache) | pedido (+ correções)
  2. diretor (cérebro) -> direção validada no schema e no orçamento (<= 4k tokens)
  3. resolvedor -> EDL; os problemas e avisos dele vão para o crítico (2a chamada, mesmo prefixo em cache)
  4. crítico -> direção revisada; resolve de novo (se piorar, fica a primeira que resolveu)
  5. grava projetos/<p>/direcao_<n>.json, uso_<n>.json e saidas/<p>/v<n>/edl.json; registra a versão no banco
Idempotente: a mesma entrada (catálogo + pedido + correção) devolve a versão já feita, sem chamar o cérebro de novo.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time

from motor import audio_fala
from motor import banco
from motor import pedido as PED
from motor import serie as SERIE
from motor.apoio_externo import completar as AC
from motor.cerebro import orcamento, prompts_texto
from motor.etapas import ErroDefinitivo, armazem_b, etapa, passos
from motor.etapas import audio_vales
from motor.etapas import duracao_pedida as DPED
from motor.etapas import elementos as ELEM
from motor.etapas import fala_limpa as FL
from motor.etapas import historia as HIST
from motor.etapas.resolvedor import ErroResolucao, cena_de_hoje, resolver, tem_ancora
from motor.memoria import variedade as MEM
from motor.memoria.loja import Loja

log = logging.getLogger("motor.direcao")


# ---------------------------------------------------------------- tempo da direção (17/12, frente de tempo)
# Medido nas provas do filme 1 (p_03f1398673, ULTRA de 90 s): 22, 22 e 37 min do pedido à primeira montagem, quase tudo na
# direção. O tempo de cada sub-etapa fica gravado em uso_<n>.json («tempos») e no EDL (origem.tempos_direcao), para a medida
# de tempo da onda 11 ler onde o minuto foi. Nunca derruba nada: é só relógio.
class Relogio:
    """Soma segundos por sub-etapa (`medir(nome)` pode repetir: soma e conta). `dados()` devolve {nome: s, nome_n: vezes}."""

    def __init__(self):
        self.t0 = time.monotonic()
        self.s: dict[str, float] = {}
        self.n: dict[str, int] = {}

    def somar(self, nome: str, s: float) -> None:
        self.s[nome] = self.s.get(nome, 0.0) + max(0.0, float(s or 0.0))
        self.n[nome] = self.n.get(nome, 0) + 1

    def medir(self, nome: str):
        import contextlib

        @contextlib.contextmanager
        def _cm():
            t = time.monotonic()
            try:
                yield
            finally:
                self.somar(nome, time.monotonic() - t)
        return _cm()

    def dados(self) -> dict:
        out = {k: round(v, 2) for k, v in self.s.items()}
        out.update({f"{k}_n": v for k, v in self.n.items() if v > 1})
        out["total"] = round(time.monotonic() - self.t0, 2)
        return out


def _env_float(nome: str, padrao: float) -> float:
    import os
    try:
        return float(os.environ.get(nome, "") or padrao)
    except ValueError:
        return padrao


def dirigir_em_paralelo(cerebro) -> bool:
    """17/12: no ULTRA os 3 diretores pensam AO MESMO TEMPO quando o cérebro aguenta chamadas simultâneas (Claude e Gemini
    marcam `paralelo = True`). Mesmo modelo, mesmo esforço, mesmo prompt: só o relógio muda (antes: um depois do outro,
    ~3x o tempo de um diretor). EDITOR_ULTRA_PARALELO=0 volta ao sequencial sem deploy."""
    import os
    return bool(getattr(cerebro, "paralelo", False)) and os.environ.get("EDITOR_ULTRA_PARALELO", "1") != "0"


def _chamar_diretor(cer, kw: dict, atraso: float, **chamada):
    """Roda numa thread do ULTRA: espera `atraso` (o prefixo do diretor 1 entra no cache antes; o rival do mesmo modelo lê o
    cache em vez de escrevê-lo de novo) e chama o cérebro. Devolve (direção, uso)."""
    if atraso > 0:
        time.sleep(atraso)
    return cer.dirigir(**chamada, **kw)


def _abandonar_rivais(futuros: dict, ao_usar, base: int) -> None:
    """O diretor 1 falhou com os rivais já no ar: o que eles gastarem ainda entra no livro quando terminarem (nunca some)."""
    if not ao_usar:
        return
    for k, (_cer, fut) in enumerate(futuros.values()):
        def cb(f, idx=base + k):
            try:
                e = f.exception()
                u = getattr(e, "uso_pago", None) if e is not None else (f.result() or (None, None))[1]
                if isinstance(u, dict):
                    ao_usar(dict(u, chamada="diretor", abandonado=True), idx)
            except Exception:  # noqa: BLE001 - livro é janela; nunca levanta numa thread solta
                pass
        fut.add_done_callback(cb)
        _ABANDONADOS.append(fut)


_ABANDONADOS: list = []


def esperar_abandonados(prazo_s: float = 600.0) -> None:
    """21/12: o processo do job espera as chamadas já pagas dos rivais terminarem: o gasto delas entra no livro antes de ele sair."""
    from concurrent.futures import wait
    if _ABANDONADOS:
        wait(_ABANDONADOS, timeout=prazo_s)
        _ABANDONADOS.clear()


def critico_agrega(avisos: list, *, ultra: bool) -> bool:
    """17/12: o crítico (uma chamada inteira do modelo forte, 3 a 6 min) roda SEMPRE por padrão, como antes. Revisão
    adversarial de 17/12: ele não conserta só os problemas do resolvedor; confere também de quem é a peça, retenção, pedido
    e os quadros-chave (prompts/critico.md, itens 2 a 5). Dispensá-lo numa direção «sem aviso» baixava a qualidade. Só com
    EDITOR_CRITICO=quando_precisa ele fica restrito a quando há problema, aviso, pendência ou ideia de diretor rival."""
    import os
    if os.environ.get("EDITOR_CRITICO", "").strip().lower() != "quando_precisa":
        return True
    return bool(ultra or avisos)


# Modos de edição (estilo): o mesmo material pode virar filmes bem diferentes. O dono escolhe no pedido; "auto" deixa o diretor decidir.
MODOS = {
    "criativo": "criativo: ritmo vivo, tipografia cinética, transições motivadas pela fala, humor e surpresa na medida",
    "ultra": "ultra criação: o máximo de invenção (motion pesado, personagens e mascotes da marca, efeitos de impacto, som casado); interpretar além do pedido",
    "cinema": "cinema: transições cinematográficas, cor por LUT e por ambiente, trilha com curva emocional, poucos textos e bem compostos",
    "ia": "com IA: cenas geradas por IA entram junto do material humano para mostrar o que a câmera não pegou; toda cena gerada é rotulada como conceito",
    "clean": "clean: limpo e neutro, cortes secos e precisos, legenda discreta, sem efeitos chamativos, muito respiro",
    "serio": "sério: institucional e sóbrio, sem mascote, sem gíria, sem efeito de impacto; marca e dados com clareza",
    "fala": "fala e apresentação: a fala é o filme; cortes só para tirar pausa e erro, legenda fiel, apoio visual apenas quando esclarece",
}


def _referencias_txt() -> str:
    """Estudos de caso colados pelo dono (links de Reels etc.), medidos pelo editor: ritmo e gancho de referência."""
    try:
        from motor import referencias
        t = referencias.para_prompt()
    except Exception:  # noqa: BLE001
        return ""
    return ("\n- ESTUDOS DE CASO do dono (inspire-se no ritmo e no gancho, sem copiar):\n" + t) if t else ""


def _casos_txt(loja, pedido: dict | None, tipo: str) -> str:
    """16/12 (onda 5): os casos aprovados escolhidos por semelhança com o pedido e diversidade entre si, só com a IDEIA
    (memoria/variedade.exemplos_para_prompt); a «estrutura» com as saídas de cada bloco (a receita de transições que fazia o
    filme novo copiar o velho) não vai mais. Loja sem `casos` (dublê antigo): o texto de antes."""
    try:
        return MEM.exemplos_para_prompt(loja.casos(None, n=1000), pedido)
    except Exception:  # noqa: BLE001
        return loja.casos_para_prompt(tipo) if hasattr(loja, "casos_para_prompt") else ""


# 23/12: vai no PEDIDO, só no filme em que a leitura do material achou uma piada (a fala sai marcada no catálogo). Um filme real tinha a
# piada certa e a direção a espalhou: a resposta na lista escrita, a pergunta sem texto, dois efeitos disputando
PIADA_TXT = ("PIADA (o catálogo marca a fala «piada»): é o auge do filme, uma só. No mesmo bloco, a fala com a PERGUNTA («o molho o quê?») e a fala "
             "com a RESPOSTA, sem nada depois dela nesse bloco. Se logo depois, na mesma gravação, vem a pergunta que explica a graça («serve pra quê?») e o que "
             "ele responde, ela ABRE o bloco seguinte; `efeitos`: {\"tipo\": \"texto_objeto\", \"texto\": só a resposta, 1 a 3 palavras, \"sobre\": a fala "
             "dela, \"na_palavra\": como foi dita}; `trilha.cala` com a palavra da pergunta. O editor escreve a pergunta, segura o riso, põe a "
             "resposta em letra gigante e escolhe a figura de humor: não repita a resposta em texto de tela, lista, elemento nem no gancho, "
             "não cubra o rosto de quem conta e não marque outro `auge`.")
_TEM_PIADA = re.compile(r"^.*\bF\d{2,3}\.\d+.*(?:·|[^\w«]) ?piada(?: ·.*)?$", re.M)      # só na linha de uma FALA (a legenda do catálogo cita a palavra)

TETO_SISTEMA = 5600          # 16/12: fichas do sistema do diretor (o teste guarda 6 000; a folga é para a regra nova do dono)


def montar_prompt(loja: Loja, catalogo_txt: str, pedido: dict, *, correcao: dict | None = None, acervo_txt: str | None = None,
                  memoria_txt: str | None = None, acervo_nav: str | None = None) -> tuple[str, str, str]:
    """Devolve (sistema, catalogo_txt, pedido_txt). O sistema muda por tipo de vídeo e pelo TEXTO do pedido (a linguagem
    candidata vai inteira e os casos são escolhidos por semelhança, 16/12): o cache do prefixo vale dentro de um filme
    (diretor, rivais e crítico usam o mesmo sistema), não entre filmes. O catálogo vem depois; o pedido por último.
    16/12 (onda 5): o sistema leva a CAIXA DE FERRAMENTAS gerada do código (etapas/catalogo.caixa_de_ferramentas: linguagens,
    modelos do kit, câmeras e acervo), a mesma para Claude e Gemini; a memória contra repetição (`memoria_txt`, famílias
    proibidas dos últimos filmes) vai no pedido, que muda a cada filme e não quebra o cache do prefixo."""
    from motor.etapas import catalogo as CAT
    if acervo_nav:
        # 16/12 (onda 8): o acervo inteiro por família (acervo_para_prompt) vai no FIM DO CATÁLOGO: mesmo prefixo em cache para
        # diretor, rivais e crítico, e fora do sistema, que não tem folga. A caixa de ferramentas deixa de levar a contagem
        # por tipo com o «filtros, texturas e legendas não entram pela direção: não prometa», que agora é falso.
        acervo_txt = None
        catalogo_txt = (catalogo_txt.rstrip() + "\n\n" if catalogo_txt.strip() else "") + acervo_nav.strip() + "\n"
    tipo = (pedido or {}).get("tipo_video") or "auto"
    base = prompts_texto("diretor").replace("{regras}", loja.regras_para_prompt(tipo)).replace("{modelos}", loja.modelos_para_prompt())
    casos = (_casos_txt(loja, pedido, tipo) or "- nenhum ainda") + _referencias_txt()
    sistema = base.replace("{ferramentas}", CAT.caixa_de_ferramentas(pedido, acervo_txt=acervo_txt)).replace("{casos}", casos)
    # 16/12 (fechamento da onda 5, achado do revisor): teto do sistema em tempo de execução. O acervo da biblioteca entra em
    # produção e as regras do dono crescem a cada reprovação; sem teto, o prompt crescia sem controle e passava das 6 000
    # fichas. Ordem do corte: caixa mínima (candidata inteira, as outras só pelo nome) e depois os casos aprovados. As regras
    # do dono nunca são cortadas (passou do teto só com elas: segue inteiro, é a regra que vale).
    if orcamento.estimar_tokens(sistema) > TETO_SISTEMA:
        sistema = base.replace("{ferramentas}", CAT.caixa_de_ferramentas(pedido, acervo_txt=acervo_txt, minima=True)).replace("{casos}", casos)
    if orcamento.estimar_tokens(sistema) > TETO_SISTEMA:
        sistema = base.replace("{ferramentas}", CAT.caixa_de_ferramentas(pedido, acervo_txt=acervo_txt, minima=True)).replace(
            "{casos}", "- (cortados para caber no teto do prompt)")
    p = pedido or {}
    linhas = [f"PEDIDO: {p.get('texto', '').strip()}"]
    for campo, rotulo in (("tipo_video", "tipo"), ("duracao_alvo", "duração alvo (s)"), ("destino", "destino"), ("formato", "formato"),
                          ("cliente", "cliente"), ("obrigatorio", "obrigatório"), ("proibido", "proibido")):
        v = p.get(campo)
        if v not in (None, "", [], "auto"):
            linhas.append(f"{rotulo}: {', '.join(map(str, v)) if isinstance(v, list) else v}")
    if p.get("duracao_alvo"):
        linhas.append(DPED.linha_do_prompt(float(p["duracao_alvo"])))
    linhas += SERIE.para_prompt(p)                        # 21/12: este projeto é um dos filmes de um pedido só (motor/serie.py)
    # 22/12 (batida: 10 produtos falados e nenhum na tela): o contrato do produto sem imagem e do placar vai no PEDIDO, e só no filme que
    # tem preço na fala ou é lista/desafio. O sistema está no teto (TETO_SISTEMA): uma linha a mais ali cortava os casos aprovados.
    from motor.etapas import produto_falado as _PF
    linhas += _PF.para_prompt(catalogo_txt, p)
    if _TEM_PIADA.search(catalogo_txt or ""):
        linhas.append(PIADA_TXT)
    modo = MODOS.get(p.get("modo") or "auto")
    if modo:
        linhas.append(f"modo de edição: {modo}")
        receita = loja.modo(p.get("modo")) if hasattr(loja, "modo") else None
        if receita and receita.get("sem_transicoes"):
            linhas.append("neste modo NÃO use as saídas: " + ", ".join(receita["sem_transicoes"]) + " (use corte_batida, match, fade ou as que restarem)")
    if correcao:
        leitura = leitura_do_ajuste(correcao)
        classe = (leitura or {}).get("classe")
        v_ant = correcao.get("versao_anterior")
        if correcao.get("reprovacao"):
            # 15/12 (releitura, item 1): o pedido manda. Saiu o «mantenha IGUAL todo o resto»: com ele, «do zero, tudo diferente»
            # devolvia o mesmo gancho, o mesmo fecho e a mesma música. O que fica igual é só o que o dono protegeu (leitura.manter).
            if classe == "recriacao":
                linhas.append(f"O DONO PEDIU UMA RECRIAÇÃO a partir da versão {v_ant}: «{correcao['reprovacao']}». A versão anterior foi "
                              "recusada inteira: dirija do zero, com conceito, gancho, trilha, família de legenda e transições novos. "
                              "Não use a direção anterior como base.")
            elif classe == "pontual":
                linhas.append(f"O DONO PEDIU UM AJUSTE PONTUAL na versão {v_ant}: «{correcao['reprovacao']}». O pedido manda: faça "
                              "exatamente o que ele pede, item por item, e a versão nova tem de mostrar a mudança. A direção anterior "
                              "serve de base para o que o pedido não toca.")
            else:
                linhas.append(f"O DONO PEDIU UMA REVISÃO da versão {v_ant}: «{correcao['reprovacao']}». O pedido manda: tudo o que ele "
                              "pede tem de mudar de verdade no filme, e a versão nova não pode sair igual à anterior. O que o pedido não "
                              "cita pode mudar se isso servir ao pedido.")
            its = [i for i in (leitura or {}).get("itens") or [] if i.get("possivel", True)]
            if its:
                linhas.append("ITENS DO PEDIDO (cada um é conferido no filme montado): " + "; ".join(i["texto"] for i in its) + ".")
            if (leitura or {}).get("manter"):          # 15/12 (revisão): vale também na recriação («do zero, mas mantém a música»)
                linhas.append("O DONO PEDIU PARA MANTER (vem igual da versão anterior): " + ", ".join(leitura["manter"]) + ".")
            if (leitura or {}).get("avisos"):
                linhas.append("O EDITOR AINDA NÃO FAZ (o dono já foi avisado; não prometa isso no conceito): " + " ".join(leitura["avisos"]))
            if correcao.get("t_player") is not None:
                # 09/12 (achado 2): o ponto que o dono apontou no player não se perde quando o ajuste cai no diretor
                ponto = correcao.get("ponto_player") or _mmss_player(correcao["t_player"])
                linhas.append(f"O DONO APONTOU O PONTO {ponto} do player da versão {correcao.get('versao_anterior')} "
                              "(tempo do filme dessa versão): o ajuste é NESSE ponto.")
        if correcao.get("corrigir_qa"):
            qa = correcao["corrigir_qa"]
            falhas = [c for c in qa.get("checagens", []) if not c.get("ok", True)] if isinstance(qa, dict) else []
            # 09/12 (achado 11): aviso (bloqueia falso) não segura a entrega; não entra como "reprovou"
            barram = [c for c in falhas if c.get("bloqueia", True)]
            avisos = [c for c in falhas if not c.get("bloqueia", True)]

            def _txt(cs):
                return "; ".join(f"{c.get('nome') or c.get('id')}: {c.get('detalhe', '')}" for c in cs)
            if barram or not avisos:
                resumo = _txt(barram) or json.dumps(qa, ensure_ascii=False)[:800]
                linhas.append(f"A CONFERÊNCIA AUTOMÁTICA reprovou a versão {correcao.get('versao_anterior')}: {resumo}. Corrija na direção.")
            if avisos:
                linhas.append(f"A conferência também AVISOU (não segura a entrega; não mude a direção só por causa disto): {_txt(avisos)}.")
            if correcao.get("fala_travada"):
                # 17/12 (onda 12): o que barrou é só imagem, legenda, cor ou som de fundo; as falas são as da direção anterior
                linhas.append("A FALA ESTÁ TRAVADA: o que barrou é só imagem, legenda, cor ou som de fundo. Repita EXATAMENTE as mesmas "
                              "falas de cada bloco da direção anterior (id, de, ate) e a mesma vel_fala; mude só a imagem e o texto na "
                              "tela. O editor recoloca as falas da direção anterior se vierem diferentes.")
        vivos_txt = PED.para_prompt(correcao.get("pedidos") or [])
        if vivos_txt:
            # 15/12 (releitura, item 3): a correção automática e o diretor de um pedido novo veem o que o dono já pediu neste projeto
            linhas.append("PEDIDOS DO DONO NESTE PROJETO (o que já foi atendido não pode voltar atrás):\n" + vivos_txt)
        if correcao.get("direcao_anterior"):
            d_txt = json.dumps(correcao["direcao_anterior"], ensure_ascii=False, separators=(",", ":"))
            if classe == "recriacao":
                # 15/12: em recriação a direção anterior não vai como base; vai só o que NÃO pode se repetir
                linhas.append("NÃO REPITA da versão recusada: " + PED.nao_repita(correcao["direcao_anterior"], (leitura or {}).get("manter")) + ".")
            elif correcao.get("reprovacao") and classe == "pontual":
                linhas.append("DIREÇÃO ANTERIOR (base; o pedido manda): " + d_txt)
            elif correcao.get("reprovacao"):
                linhas.append("DIREÇÃO ANTERIOR (referência, não molde; o pedido manda e o que ele pede tem de mudar): " + d_txt)
            else:
                linhas.append("DIREÇÃO ANTERIOR (corrija o que a conferência apontou; o que o dono pediu e foi atendido fica): " + d_txt)
    if memoria_txt:
        linhas.append(memoria_txt)
    return sistema, catalogo_txt, "\n".join(linhas)


def leitura_do_ajuste(correcao: dict | None) -> dict | None:
    """15/12: a leitura do pedido do dono (motor/pedido.py) que veio na correção, ou lida aqui do texto. None sem pedido do dono."""
    c = correcao or {}
    if isinstance(c.get("leitura"), dict):
        return c["leitura"]
    if isinstance(c.get("reprovacao"), str) and c["reprovacao"].strip():
        return PED.sem_telas(PED.ler(c["reprovacao"], t_player=c.get("t_player")))
    return None


def musica_do_filme(correcao: dict | None, edl_ant: dict | None) -> dict | None:
    """22/12 (revisão do banco de músicas): a música que o conserto ou o ajuste tem de manter (edl.trilha da versão anterior, com as
    `faixas`), ou None quando o dono pediu outra ou pediu o filme do zero. Vale com ou sem `trilha.id` na direção: o id pode ser de
    uma que o motor já tinha trocado, e o conserto grátis da conferência saía com outra música sem ninguém pedir."""
    tr = (edl_ant or {}).get("trilha")
    if not isinstance(tr, dict) or not tr.get("chave"):
        return None
    l = leitura_do_ajuste(correcao)
    if l:
        ids = {str(i.get("id")) for i in l.get("itens") or [] if isinstance(i, dict)}
        if "trilha_diferente" in ids:
            return None
        if "trilha" not in (l.get("manter") or []):
            if l.get("classe") == "recriacao":
                return None
            if not any(i.startswith("volume_musica") for i in ids) and PED.fala_da_musica((correcao or {}).get("reprovacao")):
                return None                                      # «quero uma música mais animada»: decide o diretor
    return tr


def _mmss_player(t) -> str:
    """m:ss TRUNCADO, como o player mostra ao dono, com os segundos exatos ao lado."""
    t = max(0.0, float(t))
    return f"{int(t) // 60}:{int(t) % 60:02d} ({t:.2f} s)"


def ponto_do_player(correcao: dict, edl_ant: dict | None, catalogo: dict) -> str:
    """'m:ss (12.48 s); na fala F02.1 do bloco B2 («...»); ...' na linha do tempo da versão anterior; sem o EDL, só o tempo."""
    from motor.etapas import ajuste_direto as AD
    t = float(correcao["t_player"])
    d_ant = correcao.get("direcao_anterior")
    if isinstance(edl_ant, dict) and isinstance(d_ant, dict):
        try:
            desc = AD.descrever_instante(d_ant, edl_ant, catalogo, t)
            return _mmss_player(t) + desc[len(AD._mmss(t)):]
        except Exception:  # noqa: BLE001 - EDL estranho: o diretor recebe ao menos o tempo
            pass
    return _mmss_player(t)


def consertos_da_linhagem(ler, projeto: str, edl_ant: dict | None) -> list[str]:
    """Ids das checagens que a conferência consertou SÓ no EDL (conserto local) na linhagem da versão anterior: segue
    origem.conserto_local.de de versão em versão e soma o que já veio marcado (origem.consertos_da_conferencia).
    `ler(chave)` lê um JSON do armazém. Algo ilegível entra como ajuste_direto.LINHAGEM_ILEGIVEL (o ajuste direto recusa)."""
    import re
    from motor.etapas import ajuste_direto as AD
    from motor.etapas import conserto_local
    ids: set = set()
    edl, vistos = edl_ant if isinstance(edl_ant, dict) else {}, set()
    while True:
        o = edl.get("origem") or {}
        ids |= {str(x) for x in o.get("consertos_da_conferencia") or []}
        cl = o.get("conserto_local")
        if not isinstance(cl, dict):
            break
        de = str(cl.get("de") or "")
        if not re.fullmatch(r"v[0-9]{1,3}", de) or de in vistos or len(vistos) >= 60:
            ids.add(AD.LINHAGEM_ILEGIVEL)
            break
        vistos.add(de)
        try:
            qa = ler(f"saidas/{projeto}/{de}/qa.json")
            edl = ler(f"saidas/{projeto}/{de}/edl.json")
        except Exception:  # noqa: BLE001 - sem ler, não dá para levar o conserto: o ajuste vai ao diretor
            ids.add(AD.LINHAGEM_ILEGIVEL)
            break
        if not isinstance(qa, dict) or not isinstance(edl, dict):
            ids.add(AD.LINHAGEM_ILEGIVEL)
            break
        ids |= set(conserto_local.checagens_que_barram(qa)) - {str(x) for x in cl.get("restantes") or []}
    return sorted(ids)


def _hash(*partes) -> str:
    return hashlib.sha256(json.dumps(partes, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _energias(arm: armazem_b.Armazem, analises: dict) -> dict:
    import numpy as np
    en = {"_passo": {}}
    for aid, a in analises.items():
        e = a["sinais"].get("energia") or {}
        if e.get("chave") and e["chave"].endswith(".npy"):
            try:
                en[aid] = np.load(arm.caminho(e["chave"]))
                en["_passo"][aid] = e.get("passo", 0.02)
            except (OSError, ValueError):
                pass
    return en


def _movimentos(arm: armazem_b.Armazem, analises: dict) -> dict:
    """Série de movimento de cada arquivo (motor/movimento.py) para o resolvedor escolher o trecho mais nítido e firme e
    decidir a estabilização. Opcional: sem a série, o resolvedor segue com o tremor dos quadros-chave."""
    out = {}
    for aid, a in analises.items():
        chave = (a["sinais"].get("movimento") or {}).get("chave")
        if chave:
            try:
                out[aid] = arm.ler_json(chave)
            except (OSError, ValueError):
                pass
    out["_rosto"] = _rosto_medido(arm, analises)
    return out


def _rosto_medido(arm: armazem_b.Armazem, analises: dict):
    """23/12: `medir(arquivo)` -> [(t, nitidez, luz, olhos abertos)] do maior rosto em cada quadro-chave já guardado pela análise. O começo do
    clipe em que a câmera ainda acertava foco e luz não vira capa (`Resolvedor._capa`), nem a piscada. `olhos`: os dois achados pelo detector do
    próprio OpenCV; None em rosto pequeno demais para saber. Só o arquivo perguntado é lido; sem os quadros, lista vazia."""
    ler = _ler_quadro(arm)

    def medir(aid: str) -> list[tuple]:
        import cv2
        import numpy as np
        a, out = analises.get(aid) or {}, []
        rostos = {round(float(r["t"]), 1): r["caixas"] for r in (a.get("sinais") or {}).get("rostos") or [] if r.get("caixas")}
        for q in (a.get("derivados") or {}).get("quadros_chave") or []:
            cs, b = rostos.get(round(float(q["t"]), 1)), ler(str(q.get("chave") or ""))
            g = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_GRAYSCALE) if cs and b else None
            if g is None:
                continue
            x, y, w, h = max(cs, key=lambda c: c[2] * c[3])[:4]
            m = g[int(max(0, y) * g.shape[0]):int((y + h) * g.shape[0]) + 1, int(max(0, x) * g.shape[1]):int((x + w) * g.shape[1]) + 1]
            if min(m.shape) >= 8:
                olhos = None
                if m.shape[1] >= 40:
                    g2 = cv2.equalizeHist(cv2.resize(m, (200, int(200 * m.shape[0] / m.shape[1])), interpolation=cv2.INTER_CUBIC))
                    g2 = g2[int(0.12 * g2.shape[0]):int(0.58 * g2.shape[0])]
                    olho = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml")
                    olhos = len(olho.detectMultiScale(g2, 1.05, 4, minSize=(26, 26), maxSize=(80, 80))) >= 2
                m = cv2.resize(m, (48, 48), interpolation=cv2.INTER_AREA)
                out.append((float(q["t"]), float(cv2.Laplacian(m, cv2.CV_64F).var()), float(m.mean()), olhos))
        return out
    return medir


def ouvinte(arm: armazem_b.Armazem, analises: dict):
    """A régua física da conferência para o tom de sala (onda 4, D45), do lado de quem escolhe: `ouvir(arquivo_id, s0, s1)`
    devolve os trechos [(a, b)] (tempo do arquivo) com voz contínua, com a mesma conta de `qa/tom_sala_sem_voz.conversa_na_origem`
    (`audio_fala.f0_serie` + `voz_externa.voz_continua`, piso = o menor entre o do arquivo e o do trecho). Arquivo sem áudio
    levanta (o trecho é recusado: a conferência também não o ouviria)."""
    import numpy as np
    from motor import audio_fala
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.qa import voz_externa as VE
    memo: dict = {}

    def audio(aid: str):
        if aid not in memo:
            chave = ((analises.get(aid) or {}).get("derivados") or {}).get("audio_wav")
            if not chave:
                raise FileNotFoundError(f"{aid} sem áudio")
            x = ler_audio(arm.caminho(chave), sr=VE.SR_FALA)
            _, _, lv = audio_fala.f0_serie(x, VE.SR_FALA)
            memo[aid] = (x, float(np.percentile(lv, 10)) if len(lv) else -90.0)
        return memo[aid]

    def ouvir(aid: str, s0: float, s1: float) -> list[tuple[float, float]]:
        x, piso = audio(aid)
        t, f, lv = audio_fala.f0_serie(VE._trecho(x, VE.SR_FALA, s0, s1), VE.SR_FALA)
        if len(lv):
            piso = min(piso, float(np.percentile(lv, 10)))
        return [(round(s0 + a, 2), round(s0 + b, 2)) for a, b in VE.voz_continua(t, f, lv, piso)]
    return ouvir


def marca_existe(arm: armazem_b.Armazem):
    """`existe(slug)`: a logo do cliente está cadastrada em `marcas/<slug>/logo.png` (frente SITE+API grava; aqui só lê)."""
    def existe(slug: str) -> bool:
        try:
            return bool(slug) and arm.existe(f"marcas/{slug}/logo.png")
        except Exception:  # noqa: BLE001 - armazenamento que não responde: sem logo, nunca uma chave quebrada
            return False

    def chave_logo(slug: str) -> str | None:
        """09/12: o fecho usa o VETOR (logo.svg); logo só em PNG é vetorizada aqui, uma vez. None: sem como vetorizar."""
        from motor import marcas
        return marcas.garantir_vetor(arm.provedor, slug) if arm.provedor is not None else None
    existe.chave_logo = chave_logo

    def listar() -> list[dict]:
        """15/12 (onda 2, marca): as marcas cadastradas (nome e medidas da logo). O perfil da peça acha o cliente citado no
        pedido ou no nome do projeto por elas e põe a logo no fecho com a largura certa (a do Super Kal é quadrada)."""
        from motor import marcas
        try:
            return marcas.listar(arm.provedor) if arm.provedor is not None else []
        except Exception:  # noqa: BLE001 - sem a lista, valem só os clientes fixos da página de entregas
            return []

    def ficha(slug: str) -> dict | None:
        """15/12 (onda 2, marca): marcas/<slug>/marca.json (nome e medidas da logo) para o perfil da peça."""
        from motor import marcas
        try:
            return marcas.ler(arm.provedor, slug) if arm.provedor is not None else None
        except Exception:  # noqa: BLE001
            return None
    existe.listar = listar
    existe.ficha = ficha
    return existe


def anotar_trilha(cfg, p: str, v: str, edl: dict) -> None:
    """15/12 (onda 2, música): toda versão gravada vai ao livro de uso das trilhas (motor/biblioteca.py), com a dona da peça
    (origem.marca.slug; casa = creat-mtt). Sem isso o livro ficava vazio e a regra «não repetir a trilha dos 3 últimos filmes
    do mesmo cliente» nunca agia. Falha aqui nunca derruba a versão."""
    try:
        from motor import biblioteca
        from motor.marca import SLUG_CASA
        cliente = ((edl.get("origem") or {}).get("marca") or {}).get("slug") or SLUG_CASA
        biblioteca.anotar_uso_do_edl(cfg, cliente=cliente, projeto=p, versao=v, edl=edl, trilhas=armazem_b.trilhas(cfg))
    except Exception:  # noqa: BLE001, S110 - o livro é ajuda para não repetir; a versão vale sem ele
        pass


def nome_do_projeto(con, p: str) -> str | None:
    """15/12 (onda 2, marca): o nome que o dono deu ao projeto («Super Kal 15-12 (ultra)») entra na conta de quem é a peça."""
    try:
        r = con.execute("SELECT nome FROM projetos WHERE id=?", (p,)).fetchone()
        return (r["nome"] if r else None) or None
    except Exception:  # noqa: BLE001 - sem o nome, a dona sai do pedido
        return None


def pedido_para_resolver(pedido: dict | None, vivos: list[dict] | None, reprovacao: str | None = None) -> dict:
    """15/12 (revisão da onda 2, item 11): o pedido que TODO caminho que resolve recebe (diretor, ajuste direto, troca de
    música, direção manual), com o formato da peça já decidido num ponto só: o pedido vivo mais novo de formato manda; sem ele,
    o do formulário (PED.formato_da_peca). Antes a troca de música e o ajuste direto liam só o formulário e voltavam para 9:16
    o filme que estava em 4:5 a pedido. O formato só entra quando difere do 9:16 de sempre ou o formulário já tinha um (o
    pedido dos filmes verticais fica igual). O `pedido` original continua na chave e em `marca_das_entradas`."""
    from motor.etapas.montagem import formatos as FMT
    base = dict(pedido or {})
    f = PED.formato_da_peca(base, vivos)
    if f != FMT.PADRAO or base.get("formato"):
        base["formato"] = f
    # 22/12: o que o dono escreveu depois do pedido (ajustes vivos e o desta rodada) também é fonte do texto de tela: palavra que
    # ele pediu não é «afirmação que ninguém disse» (`etapas/texto_dito.py`). Chave própria: o prompt e as chaves de cache não a leem.
    ditos = [str(x.get("texto")) for x in vivos or [] if isinstance(x, dict) and x.get("texto")] + ([str(reprovacao)] if reprovacao else [])
    if ditos:
        base["_ajustes_do_dono"] = ditos
    telas = PED.telas_vivas(vivos)                          # 30/12: os elementos gráficos que ele descreveu; o resolvedor põe cada um
    if telas:
        base["_telas"] = telas
    chaves = PED.chaves_vivas(vivos)     # e as palavras que ele mandou destacar na legenda
    if chaves:
        base["_chaves"] = chaves
    leg = PED.legenda_viva(vivos, base.get("texto"))         # e quantas palavras por bloco, com que letra
    if leg:
        base["_legenda"] = leg
    if not base.get("duracao_alvo") or isinstance(base.get("serie"), dict):
        # 21/12: o alvo escrito no texto («1 minuto», «vídeos grandes») chega ao prompt, ao júri e à conferência como se fosse o campo. Ajuste
        # do dono que fala de duração vale mais que o pedido do começo e que a duração que a série deu ao filme.
        # 21/12 (revisão): ajuste de ANTES deste pedido não manda nele («ficou curto demais» do filme velho apagava os 90 s da série).
        desde = str(base.get("criado_em") or "")
        ajustes = [reprovacao] + [p.get("texto") for p in reversed(vivos or []) if p.get("de") and (not desde or not p.get("em") or str(p["em"]) >= desde)]
        alvo = DPED.alvo_do_pedido(base, [str(t) for t in ajustes if t])
        if alvo or base.get("duracao_alvo"):
            base["duracao_alvo"] = alvo
    return base


def parar_sem_logo(pedido: dict | None, nome_projeto: str | None, existe) -> None:
    """15/12 (revisão da onda 2; decisão do dono: «sem logo vetorial do cliente, o editor para e pede o arquivo»). Peça de
    cliente cuja marca não tem SVG/PDF (nem PNG que dê para vetorizar) não monta: a rodada para ANTES do diretor (nenhum custo)
    com o pedido do arquivo. Antes o fecho virava cartão de texto e a peça seguia para aprovar sem a logo do cliente."""
    from motor import marca as MARCA
    perfil = MARCA.perfil_da_peca(cliente=(pedido or {}).get("cliente"), pedido=pedido or {}, nome_projeto=nome_projeto,
                                  existe=existe)
    if perfil.get("dona") == MARCA.CLIENTE and not perfil.get("logo"):
        raise ErroDefinitivo(perfil.get("aviso") or f"{MARCA.AVISO_SEM_LOGO} de {perfil.get('nome')}: mande a logo em SVG ou PDF")


def _ferramenta_cerebro(cerebro) -> str:
    nome = getattr(cerebro, "nome", "?")
    return {"anthropic": "Claude (Messages API, JSON estrito, cache do catálogo)", "fixture": "cérebro fixture (direção gravada, sem chamar a API)",
            "sessao": "sessão do Claude Code (por arquivo)"}.get(nome, f"cérebro {nome}")


def _modelo_do_uso(u: dict) -> str | None:
    return "fixture" if u.get("cerebro") == "fixture" else u.get("modelo")


def _encaixe(ps, edl: dict | None, problemas: list, direcao: dict) -> None:
    """Números e achado do resolvedor em palavras do dono: duração, blocos, planos e onde a música explode."""
    if edl is None:
        ps.anotar(resultado="não encaixou").achou("Não encaixou: " + "; ".join(str(x) for x in problemas[:2]))
        return
    blocos = len({pl.get("bloco") for pl in edl.get("planos", []) if pl.get("bloco")}) or len(direcao.get("blocos") or [])
    ps.anotar(dur=round(float(edl.get("duracao") or 0)), blocos=blocos, planos=len(edl.get("planos") or []), falas=len(edl.get("voz") or []))
    drop = (direcao.get("trilha") or {}).get("drop_em")
    t_drop = min((float(pl["t0"]) for pl in edl.get("planos", []) if drop and pl.get("bloco") == drop and isinstance(pl.get("t0"), (int, float))), default=None)
    txt = f"{float(edl.get('duracao') or 0):.0f} s em {blocos} blocos e {len(edl.get('planos') or [])} planos, {len(edl.get('voz') or [])} trechos de fala"
    if t_drop is not None:
        ps.anotar(drop_s=round(t_drop))
        txt += f"; a música explode aos {int(t_drop) // 60}:{int(t_drop) % 60:02d}"
    ps.achou(txt)


# 16/12 (onda 4 da releitura, frente de ritmo): fala a 1,0 por padrão. Antes a direção sem `vel_fala` saía a 1,1x (o resolvedor
# usa `vel_fala or 1.1`) e ainda subia até 1,2x para caber no alvo: 91 de 108 EDLs do ar saíram acelerados e o dono escreveu
# «Vídeo todo acelerado, fora de tempo» (comunicado da loja de motos v5). Agora:
# - direção sem `vel_fala` resolve a 1,0 (o número que o diretor escreve continua sendo decisão e vale como está);
# - acelerar para caber no tempo nunca é decisão: se o resolvedor acelerou ("para caber no alvo"), resolve de novo na velocidade
#   decidida e o EDL ganha o aviso «não cabe: corte fala» (vai ao crítico e à conferência); quem corta é o diretor;
# - o EDL guarda `origem.vel_padrao` e, quando o diretor decidiu, `origem.vel_diretor` (lido por qa/taxa_fala).
# O conserto de raiz é no resolvedor (`vel_fala or 1.1` e a subida até 1,2x); esta camada some sozinha quando ele parar de acelerar.
PADRAO_VEL_FALA = 1.0
_PARA_CABER = re.compile(r"fala acelerada de [\d.,]+x para ([\d.,]+)x para caber no alvo de ([\d.,]+) s")
_FORA_DO_ALVO = re.compile(r"fora de ±10% do alvo")


def vel_decidida(d: dict) -> float | None:
    """A velocidade que o diretor escreveu (`vel_fala` > 0), ou None."""
    try:
        v = float(d.get("vel_fala")) if d.get("vel_fala") is not None else None
    except (TypeError, ValueError):
        return None
    return v if v and v > 0 else None


def com_padrao_de_velocidade(d: dict) -> dict:
    """Função pura: a direção que vai ao resolvedor. Sem `vel_fala` decidida, vai a 1,0 (cópia; a direção guardada não muda)."""
    if vel_decidida(d) is not None:
        return d
    return {**d, "vel_fala": PADRAO_VEL_FALA}


def alvo_sem_acelerar(edl: dict, vel: float) -> float | None:
    """Função pura: o alvo de duração que faz o resolvedor NÃO acelerar (ele acelera quando passa de +10% do alvo), a partir do
    EDL acelerado: a fala a `vel` dura (soma das peças x vel aplicada / vel) e o resto do filme não muda."""
    va = float((edl.get("origem") or {}).get("vel_aplicada") or edl.get("vel_fala") or vel)
    fala = sum(float(v["t1"]) - float(v["t0"]) for v in edl.get("voz") or [])
    if fala <= 0 or va <= vel + 1e-3:
        return None
    dur_vel = float(edl["duracao"]) - fala + fala * va / vel
    return round(dur_vel / 1.10 * 1.03 + 1.0, 1)          # 3% e 1 s de folga: a grade de batidas mexe a duração um pouco


def sem_acelerar_para_caber(d: dict, resolver_fn) -> tuple[dict | None, list]:
    """Resolve `d` (já com o padrão de velocidade) e, se o resolvedor acelerou para caber no alvo, resolve de novo sem acelerar
    e troca o aviso por «a fala a X não cabe no alvo: corte fala». `resolver_fn(d) -> (edl, problemas)`."""
    edl, prob = resolver_fn(d)
    if not isinstance(edl, dict):
        return edl, prob
    o = edl.setdefault("origem", {})
    vel = vel_decidida(d) or PADRAO_VEL_FALA
    o["vel_padrao"] = PADRAO_VEL_FALA
    caber = next((m for a in o.get("avisos") or [] for m in [_PARA_CABER.search(str(a))] if m), None)
    if caber is None:
        return edl, prob
    alvo = float(caber.group(2).replace(",", "."))
    novo_alvo = alvo_sem_acelerar(edl, vel)
    if novo_alvo is None:
        return edl, prob
    edl2, prob2 = resolver_fn({**d, "duracao_alvo": max(novo_alvo, float(d.get("duracao_alvo") or 0))})
    if not isinstance(edl2, dict) or any(_PARA_CABER.search(str(a)) for a in (edl2.get("origem") or {}).get("avisos") or []):
        return edl, prob                                    # não deu para resolver sem acelerar: fica o de antes (taxa_fala avisa)
    o2 = edl2.setdefault("origem", {})
    sobra = float(edl2["duracao"]) - alvo
    aviso = (f"a fala a {vel:.2f}x não cabe no alvo de {alvo:.0f} s ({float(edl2['duracao']):.1f} s, {sobra:+.1f} s): para caber, "
             "corte fala; a fala não é acelerada para caber no tempo")
    for lista in (o2.get("avisos"), (edl2.get("qa") or {}).get("riscos")):
        if isinstance(lista, list):
            lista[:] = [a for a in lista if not _FORA_DO_ALVO.search(str(a))] + ([aviso] if aviso not in lista else [])
    o2["vel_padrao"] = PADRAO_VEL_FALA
    return edl2, prob2


# ================================================================ onda 8 (16/12/2026): o diretor enxerga e escolhe o acervo inteiro
# Ordens do dono: «é para usar tudo», «preciso ter um banco de dados bem grande pra ter infinitas possibilidades», «as edições
# são sempre no mesmo padrão», «versão com defeito não deve sair de forma nenhuma».
# - O prompt leva o acervo do servidor resumido por família (motor/biblioteca.texto_navegavel), os blocos HyperFrames com prova
#   por função (linguagens.texto_hyperframes) e o apoio por frase, no fim do CATÁLOGO (prefixo em cache), não no sistema (que
#   não tem folga). Teto: ACERVO_TETO_TOKENS.
# - Antes do resolvedor (`escolher_acervo`, `apoio_por_frase`): família vira id sorteado fora do que os últimos filmes
#   usaram; id que o servidor não tem vira o parente mais próximo; filtro reprovado na prova de pele vira o protegido; `busca`
#   vira `m`. O que foi escolhido fica GRAVADO na direção (como a linguagem e a velocidade): a guardada re-resolve igual.
# - Depois do resolvedor (`aplicar_no_edl`): o estilo de legenda do acervo e os blocos HyperFrames entram no EDL, só o que
#   tem prova e só se o HyperFrames está na máquina; senão fica o do kit e o aviso registra. Nada disso pula conferência:
#   o EDL final é o que o portão, a montagem (texto fora do rosto, cor do destaque medida no fundo) e a conferência leem.
ACERVO_TETO_TOKENS = 1500
LEGENDA_Y_FAIXA = (0.55, 0.72)        # altura que o estilo do acervo pode pedir: a faixa da legenda da casa (abaixo do título
#                                       do gancho, acima do chip); estilo "no alto" ou "no centro" fica na altura do filme
# O título diz «CAIXA DE FERRAMENTAS»: o sistema manda prometer só o que a caixa tem, e este bloco é parte dela (o texto do
# sistema, cerebro/prompts/diretor.md, não ganhou uma palavra: medido em 16/12, sobravam 11 tokens até o teto, e passar dele
# corta os casos aprovados).
ACERVO_CAB = ("## CAIXA DE FERRAMENTAS, parte 2: ACERVO DO SERVIDOR (o que existe agora; tudo opcional, sem o campo vale o da "
              "linguagem). Escolha FAMÍLIA + intenção, nunca um id que você não vê: o editor sorteia um item dela, não repete o "
              "dos últimos filmes deste cliente e, se a família faltar, usa a parente mais próxima e avisa.")
# 22/12: o apoio de fora do projeto (motor/apoio_externo). Este texto entra quando o servidor busca de fora e o pedido não proíbe; senão
# vale o de baixo, que é o de antes. 22/12 (revisão): só promete o que o servidor tem. Com banco com chave vai a meta de cobertura; sem ele, a
# frase sem imagem no material fica com a gravação, e ninguém escreve cobertura contando com o que não vem. A IA só aparece se está ligada.
APOIO_META_TXT = "Uso: 35% a 50% do filme coberto quando a fala dá motivo, 0,7 a 3 s cada, sem repetir imagem. "
APOIO_SEM_BANCO_TXT = ("Neste servidor o banco de fora é pequeno e quase nunca tem a cena: conte com o `m`. Frase sem imagem fica com a gravação, sem "
                       "meta de cobertura; 0,7 a 3 s cada, sem repetir imagem. ")
# 22/12: com a prateleira da casa (apoio_externo/prateleira.py, funciona sem chave) há imagem pronta para estas palavras: o diretor vê os nomes
APOIO_PRATELEIRA_TXT = ("PRATELEIRA DA CASA (vídeo e foto reais prontos, sem depender de banco): {nomes}. A fala nomeou uma destas coisas e nenhum M.. a mostra? Peça "
                        "o apoio com esse nome em `busca`: é para usar. {resto}")
APOIO_PRATELEIRA_RESTO_TXT = ("O que não está na lista quase nunca aparece: conte com o `m`. Comida ou produto: uma imagem a cada 5 a 6 s, "
                              "1,2 a 3 s cada, sem repetir. ")
APOIO_IA_TXT = "Se nenhum banco tiver a cena, o editor pode gerar uma imagem; `origem_ok`: \"banco\" impede. "
APOIO_TXT = ("Apoio de fala: palavra concreta pede imagem. Disse «batatinha», entra batata; disse «brasa», entra brasa. Primeiro o M.. do "
             "catálogo que mostra isso (`m`). Sem ele, `busca` no lugar de `m`: {\"busca\": \"carne na grelha\", \"busca_en\": \"meat grill\", "
             "\"sobre\": \"F02.1\", \"na_palavra\": \"churrasco\", \"dur\": 2}. O editor procura no material e depois em banco de vídeo real com "
             "licença, e põe a imagem NA palavra (termine `na_palavra` na palavra da coisa), com zoom lento. De fora só quando nenhum M.. mostra "
             # 22/12 (açougue v14: «fazer sua ceia» com busca de clima trouxe uma mesa com velas por cima de «carnes selecionadas»)
             "a coisa. `busca` = a COISA dita nessa palavra, como cena que se filma (disse «ceia»: comida na mesa; nunca o clima, nem enfeite); "
             "`busca_en` = 2 a 4 palavras; com `m`, `busca_en` é a reserva se o take falhar; `origem_ok`: \"material\" (só o gravado). {uso}O rosto "
             "volta na piada, na reação, no auge, no preço e na chamada: nada por cima deles. O que o cliente vende (com nome ou preço), a "
             "loja, a equipe, a marca e o preço são sempre a gravação real (`m`); de fora só a SITUAÇÃO da fala (churrasco em família, casal "
             "na cozinha, trânsito, criança correndo, mãos cozinhando). Nunca imagem genérica para evitar tédio nem que contradiga a fala. Se o pedido proíbe cena de fora, só `m`.")
APOIO_MATERIAL_TXT = ("Apoio por frase: quando nenhum M.. do catálogo mostra o que a fala pede, a cobertura leva `busca` no lugar de `m`: "
             "{\"busca\": \"mão pegando fruta na gôndola\", \"sobre\": \"F02.1\", \"na_palavra\": \"fruta\", \"dur\": 2}. Frase curta e "
             "concreta do que a câmera gravou (objeto, ação, lugar); o editor acha a imagem no próprio material e, sem achado, tira "
             "o item e avisa. Com um M.. que serve, use `m`; nunca `busca` para o que não foi gravado.")
_USO_POR_TIPO = (("varejo", ("anuncio", "anúncio", "oferta", "produto", "varejo", "encarte", "promo")),
                 ("evento", ("evento", "festa", "show", "inaugura")),
                 ("institucional", ("institucional", "empresa", "comunicado", "depoimento")),
                 ("bastidor", ("bastidor", "vlog", "daily", "making")))


def texto_do_apoio(banco: bool, ia: bool, prateleira: str = "") -> str:
    uso = APOIO_META_TXT if banco else APOIO_SEM_BANCO_TXT
    if prateleira:
        uso = APOIO_PRATELEIRA_TXT.replace("{nomes}", prateleira).replace("{resto}", APOIO_META_TXT if banco else APOIO_PRATELEIRA_RESTO_TXT)
    return APOIO_TXT.replace("{uso}", uso + (APOIO_IA_TXT if banco and ia else ""))


def acervo_para_prompt(nav: dict | None, *, teto: int = ACERVO_TETO_TOKENS, apoio: bool = False, hf: bool = True, fora: bool = False,
                         banco: bool = False, ia: bool = False, prateleira: str = "") -> str:
    """O bloco do acervo para o fim do catálogo. Corta em degraus até caber no teto: nomes dos blocos HyperFrames, usos e
    climas, lista por linguagem. Acervo vazio e sem HyperFrames: só o apoio por frase (se houver) ou texto vazio.
    `hf=False`: o HyperFrames não está nesta máquina; os blocos nem são oferecidos (o diretor só vê o que pode sair).
    `apoio`: há busca por imagem nesta máquina; sem ela o apoio por frase não é oferecido. `fora` (22/12): e ela alcança banco de fora;
    `banco`: um com chave (sem ele, a meta de cobertura não vai); `ia`: imagem gerada ligada no servidor; `prateleira`: os nomes do que a
    casa tem pronto (Apoio.da_prateleira). A lista tem o orçamento dela e não tira espaço do acervo."""
    from motor import biblioteca as BIB
    from motor.etapas import linguagens as LING

    def montar(usos: bool, nomes: bool, lings: bool) -> str:
        corpo = BIB.texto_navegavel(nav, usos=usos)
        try:
            thf = LING.texto_hyperframes(linguagens=lings, nomes=nomes) if hf else ""
        except Exception:  # noqa: BLE001 - registro do kit ilegível: o prompt vai sem HyperFrames
            thf = ""
        partes = [ACERVO_CAB, corpo] if corpo else []
        if corpo and nomes:                                # 22/12: os pares tipográficos (degrau curto: o editor escolhe sozinho)
            from motor.etapas import tipografia as TIP
            partes += [x for x in (TIP.texto_para_prompt(),) if x]
        if thf:
            partes.append(("" if corpo else "## CAIXA DE FERRAMENTAS, parte 2\n")
                          + "HyperFrames (blocos animados com prova em quadro; se não renderizar, fica o do kit):\n" + thf)
        if apoio:
            partes.append(("" if corpo or thf else "## CAIXA DE FERRAMENTAS, parte 2\n") + (texto_do_apoio(banco, ia, prateleira) if fora else APOIO_MATERIAL_TXT))
        return "\n".join(partes)
    txt = ""
    if apoio and fora and prateleira:
        teto += max(0, orcamento.estimar_tokens(texto_do_apoio(banco, ia, prateleira)) - orcamento.estimar_tokens(texto_do_apoio(banco, ia)))
    for degrau in ((True, True, True), (True, False, True), (False, False, True), (False, False, False)):
        txt = montar(*degrau)
        if orcamento.estimar_tokens(txt) <= teto:
            break
    return txt


def _uso_do_pedido(pedido: dict | None) -> str | None:
    p = pedido or {}
    alvo = " ".join(str(p.get(k) or "") for k in ("tipo_video", "modo")).lower()
    return next((uso for uso, chaves in _USO_POR_TIPO if any(c in alvo for c in chaves)), None)


def _cliente_do_pedido(pedido: dict | None, nome_projeto: str | None) -> str:
    try:
        from motor import marca as MARCA
        _dona, slug, _por = MARCA.dona_pelo_pedido(cliente=(pedido or {}).get("cliente"), pedido=pedido or {}, nome_projeto=nome_projeto)
        return slug or MARCA.SLUG_CASA
    except Exception:  # noqa: BLE001
        return "creat"


def _direcoes_recentes(historico: list | None, pedido: dict | None, correcao: dict | None, nome_projeto: str | None = None) -> list[dict]:
    """As direções dos últimos filmes que este não deve repetir (a regra de `acervo_usado`, também do par tipográfico)."""
    p, c = pedido or {}, correcao or {}
    recriacao = (leitura_do_ajuste(c) or {}).get("classe") == "recriacao"
    if (c and not recriacao) or MEM.pede_igual(p.get("texto"), p.get("transcricao"), c.get("reprovacao")):
        return []
    fontes = [c["direcao_anterior"]] if recriacao and isinstance(c.get("direcao_anterior"), dict) else []
    return fontes + [h["direcao"] for h in MEM.janela(_cliente_do_pedido(p, nome_projeto), historico or []) if isinstance(h.get("direcao"), dict)]


def pares_usados(historico: list | None, pedido: dict | None, correcao: dict | None, nome_projeto: str | None = None) -> list[str]:
    """22/12: os pares tipográficos dos últimos filmes (o sorteio evita repetir)."""
    pares = [(d.get("tipografia") or {}).get("par") for d in _direcoes_recentes(historico, pedido, correcao, nome_projeto)
             if isinstance(d.get("tipografia"), dict)]
    return list(dict.fromkeys(str(x) for x in pares if x))


def acervo_usado(historico: list | None, pedido: dict | None, correcao: dict | None, nome_projeto: str | None = None) -> dict[str, list[str]]:
    """{lut, textura, legenda} -> ids que os últimos filmes usaram (a mesma janela da memória contra repetição: 3 do cliente e
    5 no geral), lidos da direção guardada de cada um. Recriação pedida pelo dono: o filme recusado deste projeto também conta.
    Correção de um filme entregue (ajuste pontual, conserto) e «igual ao anterior» não evitam nada."""
    out: dict[str, list[str]] = {"lut": [], "textura": [], "legenda": []}
    for d in _direcoes_recentes(historico, pedido, correcao, nome_projeto):
        ac = d.get("acervo") if isinstance(d.get("acervo"), dict) else {}
        for t in out:
            i = ac[t].get("id") if isinstance(ac.get(t), dict) else None
            if i and i != "nenhum" and str(i) not in out[t]:
                out[t].append(str(i))
    return out


def texto_acervo_usado(usado: dict | None, nav: dict | None) -> str:
    """Uma linha para o pedido do diretor: o que os últimos filmes usaram do acervo, com a família, para ele pedir outra."""
    if not usado or not any(usado.values()):
        return ""
    fichas = {t: {i["id"]: i for i in (nav or {}).get(t) or []} for t in ("lut", "textura", "legenda")}
    campo = {"lut": ("filtro", "familia"), "textura": ("textura", "categoria"), "legenda": ("legenda", "personalidade")}
    partes = []
    for t, (nome, fam) in campo.items():
        its = [f"{i} ({fichas[t][i][fam]})" if i in fichas[t] else str(i) for i in (usado.get(t) or [])[:3]]
        if its:
            partes.append(f"{nome} " + ", ".join(its))
    return ("ACERVO DOS ÚLTIMOS FILMES (o editor não repete o item; para mudar a cara do filme, peça outra família): "
            + " | ".join(partes) + ".") if partes else ""


def pessoa_no_material(catalogo: dict | None) -> bool:
    """Há pessoa em cena? Pelo catálogo: clipe com pessoas, com fala ou com momento de fala. Na dúvida, sim (protege a pele)."""
    clipes = (catalogo or {}).get("clipes")
    if not isinstance(clipes, list) or not clipes:
        return True
    return any(c.get("pessoas") or c.get("falas") or any(str(m.get("tipo") or "").startswith("fala") for m in c.get("momentos") or [])
               for c in clipes if isinstance(c, dict))


def escolher_acervo(d: dict, *, nav: dict | None, usado: dict | None = None, semente: str = "", pessoa: bool = True,
                    anterior: dict | None = None, uso: str | None = None, assuntos: list | None = None,
                    respeitar_id: bool = False) -> list[dict]:
    """A escolha do diretor (família, categoria, personalidade, ou um id) vira o item do servidor, NA direção (que é a
    guardada). Devolve o rastro [{tipo, onde, pedido, entrou, como, motivo}] (`motivo` não vazio vira aviso do filme).
    - sem `nav` (biblioteca ilegível): nada muda, a direção segue como veio;
    - `anterior`: a direção da versão anterior numa correção que não é recriação; a mesma família pedida de novo fica com o
      item que já estava no filme (ajuste pontual não troca o filtro);
    - `assuntos` (22/12, tipografia.assuntos_do_filme): a legenda só sai entre os estilos que servem ao assunto do filme, e um id
      que não serve é trocado; com `respeitar_id` (direção escrita à mão) o id pedido pelo nome fica;
    - filme sem escolha de filtro: se o padrão da linguagem foi usado nos últimos filmes (`usado`), entra outro da MESMA
      família e força (a cara da linguagem fica, o filme não sai igual ao anterior)."""
    from motor import biblioteca as BIB
    from motor.etapas import linguagens as LING
    rastro: list[dict] = []
    if not isinstance(d, dict) or not isinstance(nav, dict):
        return rastro
    usado = usado or {}
    ant = anterior.get("acervo") if isinstance(anterior, dict) and isinstance(anterior.get("acervo"), dict) else {}
    campo = {"lut": "familia", "textura": "categoria", "legenda": "personalidade"}
    fichas = {t: {i["id"]: i for i in nav.get(t) or []} for t in campo}

    def um(tipo: str, dono: dict, onde: str, herda: dict | None) -> None:
        ped = dono.get(tipo)
        if not isinstance(ped, dict):
            return
        pid = str(ped.get("id") or "")
        if pid == "nenhum" or (tipo == "legenda" and pid.startswith("hf_leg_")):
            return
        quer = ped.get(campo[tipo])
        if not pid and not quer:
            return
        original = {k: ped[k] for k in ("id", "familia", "forca", "categoria", "personalidade", "clima") if ped.get(k)}
        if pid and isinstance(herda, dict) and str(herda.get("id") or "") == pid:
            # 16/12 (fecho da onda 8, achado do revisor): correção que não é recriação e traz o MESMO id da versão entregue
            # (o padrão da linguagem gravado desde a onda 5b, ex. «cinema-quente» do Super Kal v8/v9): fica como está. Antes o
            # sorteio trocava pela gêmea protegida (ou por outra família) num ajuste que não pediu cor, e a troca de música e o
            # ajuste direto mantinham o antigo: o mesmo filme saía com duas cores conforme o caminho.
            return
        if not pid and isinstance(herda, dict) and herda.get("id") in fichas[tipo] and (
                herda.get(campo[tipo]) == quer or fichas[tipo][herda["id"]].get(campo[tipo]) == quer):
            ped["id"] = herda["id"]                       # a mesma família numa correção: o item do filme entregue fica
            rastro.append({"tipo": tipo, "onde": onde, "pedido": original, "entrou": herda["id"], "como": "herdado", "motivo": ""})
            return
        ficha, como, motivo = BIB.escolher_do_acervo(nav, tipo, {**ped, **({"uso": uso} if uso else {})}, evitar=usado.get(tipo),
                                                     semente=f"{semente}|{onde}|{tipo}", pessoa=pessoa,
                                                     assuntos=None if tipo != "legenda" or (respeitar_id and pid) else assuntos)
        if ficha is None:
            if not pid or tipo == "legenda":
                dono.pop(tipo, None)                      # nada serve: vale o padrão da linguagem (o resolvedor decide)
            if motivo:
                rastro.append({"tipo": tipo, "onde": onde, "pedido": original, "entrou": None, "como": como, "motivo": motivo})
            return
        if como != "id" or not pid:
            ped["id"] = ficha["id"]
            rastro.append({"tipo": tipo, "onde": onde, "pedido": original, "entrou": ficha["id"], "como": como, "motivo": motivo})

    filme = d.get("acervo") if isinstance(d.get("acervo"), dict) else None
    if filme is not None:
        for t in campo:
            um(t, filme, "filme", ant.get(t) if isinstance(ant.get(t), dict) else None)
    ant_blocos = {b.get("id"): b.get("acervo") for b in (anterior or {}).get("blocos") or []
                  if isinstance(b, dict) and isinstance(b.get("acervo"), dict)} if isinstance(anterior, dict) else {}
    for b in d.get("blocos") or []:
        if isinstance(b, dict) and isinstance(b.get("acervo"), dict):
            for t in ("lut", "textura"):
                um(t, b["acervo"], f"bloco {b.get('id')}", (ant_blocos.get(b.get("id")) or {}).get(t))
    # o padrão da linguagem que os últimos filmes já usaram: outro da mesma família e força
    lg = LING.obter(d.get("linguagem")) if d.get("linguagem") else None
    if lg and not isinstance((d.get("acervo") or {}).get("lut"), dict) and not ant and usado.get("lut"):
        try:
            pad = (LING.acervo_padrao(lg, existe=set(fichas["lut"]), pessoa=pessoa) or {}).get("lut")
        except Exception:  # noqa: BLE001
            pad = None
        if pad and pad["id"] in fichas["lut"] and pad["id"] in usado["lut"]:
            base = fichas["lut"][pad["id"]]
            ficha, _como, _m = BIB.escolher_do_acervo(nav, "lut", {"familia": base["familia"], "forca": base["forca"]},
                                                      evitar=usado["lut"], semente=f"{semente}|padrao|lut", pessoa=pessoa)
            if ficha and ficha["id"] != pad["id"] and ficha["id"] not in usado["lut"]:
                if not isinstance(d.get("acervo"), dict):
                    d["acervo"] = {}
                d["acervo"]["lut"] = {"id": ficha["id"], "intensidade": pad["intensidade"]}
                rastro.append({"tipo": "lut", "onde": "filme", "pedido": {"padrao": pad["id"]}, "entrou": ficha["id"], "como": "variado",
                               "motivo": f"o filtro padrão da linguagem («{pad['id']}») foi usado nos últimos filmes deste cliente; "
                                         f"entrou «{ficha['id']}», da mesma família ({base['familia']})"})
    return rastro


def _assuntos(d: dict | None, pedido: dict | None, nome_projeto: str | None) -> list[str]:
    from motor.etapas import tipografia as TIP
    return TIP.assuntos_do_filme(pedido, cliente=_cliente_do_pedido(pedido, nome_projeto), nome_projeto=nome_projeto, direcao=d)


def _pediu_letra(texto) -> bool:
    from motor.etapas.tipografia import pediu_letra
    return pediu_letra(texto)


def _par_na_direcao(d: dict, pedido: dict | None, nome_projeto: str | None, *, evitar=(), semente: str = "", anterior: dict | None = None,
                    mudar: bool = False, rastro: list | None = None) -> None:
    """22/12: escolhe o par tipográfico na direção (etapas/tipografia.py). Erro aqui nunca derruba a direção: fica a letra de sempre.
    Peça da própria casa fica na letra da marca dela (Anton): o par é para dar cara ao filme do cliente."""
    try:
        from motor import marca as MARCA
        from motor.etapas import tipografia as TIP
        if anterior is None and _cliente_do_pedido(pedido, nome_projeto) == MARCA.SLUG_CASA:
            d.pop("tipografia", None)
            return
        for a in TIP.par_na_direcao(d, _assuntos(d, pedido, nome_projeto), evitar=evitar, semente=semente, anterior=anterior, mudar=mudar):
            if rastro is not None:
                rastro.append({"tipo": "tipografia", "onde": "filme", "pedido": None, "entrou": (d.get("tipografia") or {}).get("par"),
                               "como": "parente", "motivo": a})
    except Exception as e:  # noqa: BLE001
        log.warning("o par tipográfico não entrou (%s: %s)", type(e).__name__, e)
        d.pop("tipografia", None)


def _sem_familia_solta(d: dict) -> list[str]:
    """Escolha do acervo SEM id que chegou até o resolvedor (família, categoria ou personalidade que ninguém sorteou, ou o
    objeto vazio) sai da direção, para valer o padrão da linguagem e ele ficar gravado: a direção guardada nunca re-resolve
    diferente do filme entregue. Fecho da onda 8 (achado do revisor): devolve um aviso por escolha que saiu (antes sumia em
    silêncio na direção manual e na guardada editada, que não passam pelo sorteio do diretor)."""
    avisos: list[str] = []
    if not isinstance(d, dict):
        return avisos
    campo = {"lut": "familia", "textura": "categoria", "legenda": "personalidade"}
    donos = [("filme", d.get("acervo"))] + [(f"bloco {b.get('id')}", b.get("acervo")) for b in d.get("blocos") or [] if isinstance(b, dict)]
    for onde, dono in donos:
        if not isinstance(dono, dict):
            continue
        for t in campo:
            if isinstance(dono.get(t), dict) and not dono[t].get("id"):
                quer = dono[t].get(campo[t])
                dono.pop(t)
                avisos.append(f"acervo ({onde}): a escolha por {campo[t]} «{quer}» não foi sorteada nesta passada (acervo do servidor "
                              "fora de alcance); ficou o padrão da linguagem" if quer else
                              f"acervo ({onde}): `{t}` veio sem id e sem {campo[t]}; ficou o padrão da linguagem")
    if isinstance(d.get("acervo"), dict) and not d["acervo"]:
        d.pop("acervo")
    return avisos


def apoio_por_frase(d: dict, catalogo: dict | None, buscar=None) -> list[dict]:
    """Apoio por FRASE (contrato de 16/12): cada cobertura com `busca` e sem `m` ganha o `m` do momento do catálogo que
    cobre o trecho achado pela busca por imagem (`buscar(frases) -> {frase: [achados]}`). A `busca` fica no item, como
    rastro. Item sem `m` que não achou nada (ou sem buscador, modelo ausente, erro) SAI da cobertura: o resolvedor exige
    `m`, e o bloco segue com a cobertura que tem. Devolve o rastro [{bloco, busca, m, clipe, fonte, t0, t1, nota, motivo}].
    16/12 (fecho da onda 8, achado dos dois revisores): há UM passo só, o de etapas/broll_frase (nota mínima medida de 0,10
    também no que vem do cache do catálogo, nunca repete plano já usado no filme, nunca usa momento de fala como imagem).
    A cópia mais fraca que morava aqui (aceitava nota a partir de 0,02 e repetia o fundo do bloco) saiu."""
    from motor.etapas import broll_frase as BF
    return BF.apoio_por_frase(d, catalogo, buscar)


def _legendas_do_servidor() -> dict | None:
    """As fichas navegáveis dos estilos de legenda do servidor, pela mesma pasta de dados que o resolvedor lê. None se a
    biblioteca não abre (o estilo pedido vira aviso e fica a legenda da linguagem)."""
    try:
        import pathlib
        import types

        from motor import biblioteca as BIB
        from motor import config as CONFIG
        cfg = types.SimpleNamespace(dados=pathlib.Path(CONFIG._env("EDITOR_DADOS", str(CONFIG.RAIZ_REPO / "dados"))))
        return BIB.acervo_navegavel(cfg, None, ("legenda",))
    except Exception:  # noqa: BLE001
        return None


def aplicar_no_edl(d: dict, edl: dict, *, nav: dict | None = None, hf_estado=None, sem_hf: bool = False) -> list[str]:
    """O que a direção escolheu e o resolvedor ainda não lê entra no EDL (no lugar): o estilo de legenda do acervo
    (`acervo.legenda.id`: props de estilo em `legendas.acervo`, o modelo e, dentro da faixa segura, a altura), a legenda
    HyperFrames (`hf_leg_*` em `legendas.modelo`) e a transição HyperFrames de cada bloco (`saida_hf`: camada `transicao`
    com `props.hf`, a do kit de reserva). Só entra o que tem prova e é da linguagem; HyperFrames fora da máquina
    (`hf_estado()` devolve o motivo), estilo sem contraste medido ou item que sumiu do servidor: fica o do kit e o aviso
    registra. `sem_hf`: a conferência reprovou a legenda da versão anterior; nenhum bloco HyperFrames de legenda entra.
    Direção sem esses campos: o EDL não muda um byte. Devolve os avisos (também gravados em origem.avisos).
    Fecho da onda 8: bloco HyperFrames que NÃO entrou (legenda ou transição) sai de `d`, que é a direção guardada: ela passa a
    valer como o filme entregue e a re-resolução sem diretor não muda de legenda nem ganha transição por causa da máquina."""
    from motor.etapas import linguagens as LING
    avisos: list[str] = []
    if not isinstance(d, dict) or not isinstance(edl, dict):
        return avisos
    ac = d.get("acervo") if isinstance(d.get("acervo"), dict) else {}
    leg = ac.get("legenda") if isinstance(ac.get("legenda"), dict) else None
    pid = str((leg or {}).get("id") or "")
    trans = [(b.get("id"), str(b["saida_hf"]), b) for b in d.get("blocos") or [] if isinstance(b, dict) and b.get("saida_hf")]
    if not pid and not trans:
        return avisos
    lid = d.get("linguagem")
    origem = edl.setdefault("origem", {})
    rastro: dict = {}
    estado = None
    if pid.startswith("hf_leg_") or trans:
        try:
            from motor.etapas.montagem import overlay as OV
            estado = (hf_estado or OV.hf_estado)()
        except Exception as e:  # noqa: BLE001
            estado = f"HyperFrames indisponível ({type(e).__name__})"
    lg = edl.get("legendas") if isinstance(edl.get("legendas"), dict) else None
    tem_legenda_propria = any(str(m.get("modelo") or "").startswith("legenda") for m in edl.get("motion") or [])
    if pid and lg is not None and lg.get("palavras") and not tem_legenda_propria:
        if pid.startswith("hf_leg_"):
            motivo = (estado or ("a conferência reprovou a legenda da versão anterior" if sem_hf else None)
                      or (None if LING.hf_aceito(pid, lid, "legenda") else f"sem prova em quadro ou fora da linguagem {lid}"))
            if motivo:
                avisos.append(f"legenda HyperFrames «{pid}» não entrou ({motivo}); ficou a legenda da linguagem ({lg.get('modelo', 'legenda')})")
                rastro["legenda"] = {"pedido": pid, "entrou": None, "motivo": motivo}
                # 16/12 (fecho da onda 8, achado do revisor): o pedido que não entrou SAI da direção, que é a guardada. Antes
                # ele ficava lá e a re-resolução sem diretor (troca de música, ajuste direto) trazia o bloco de volta quando
                # o HyperFrames aparecia na máquina, ou devolvia a legenda que a conferência tinha reprovado.
                ac.pop("legenda", None)
                if not ac:
                    d.pop("acervo", None)
            else:
                lg["modelo"] = pid
                lg.pop("letras", None)
                lg.pop("acervo", None)
                rastro["legenda"] = {"pedido": pid, "entrou": pid, "de": "direcao"}
        else:
            if nav is None:
                nav = _legendas_do_servidor()
            item = next((i for i in (nav or {}).get("legenda") or [] if i.get("id") == pid), None)
            motivo = ("não está no acervo do servidor" if item is None else
                      "o modelo não é paginado pelo editor" if not item.get("no_filme") else
                      "sem contraste medido em qualquer fundo" if not item.get("provado") else None)
            if motivo:
                avisos.append(f"estilo de legenda «{pid}» não entrou ({motivo}); ficou a legenda da linguagem ({lg.get('modelo', 'legenda')})")
                rastro["legenda"] = {"pedido": pid, "entrou": None, "motivo": motivo}
            else:
                props = dict(item.get("props") or {})
                y = props.pop("y", None)
                lg["modelo"] = item["modelo"]
                if isinstance(y, (int, float)) and not isinstance(y, bool) and LEGENDA_Y_FAIXA[0] <= float(y) <= LEGENDA_Y_FAIXA[1]:
                    lg["y"] = float(y)
                if item["modelo"] != "legenda_cinetica":
                    lg.pop("letras", None)
                elif props.pop("letras", None) is True:
                    lg["letras"] = True
                lg["acervo"] = {"id": pid, "modelo": item["modelo"], "props": props,
                                "de": "direcao" if (leg or {}).get("personalidade") is None else "familia"}
                cor = props.get("corChave")
                if isinstance(cor, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", cor) and not origem.get("paleta_destaque"):
                    # a cor da chave do estilo entra na MEDIDA de contraste da montagem (rostos.decidir_destaque): primeiro
                    # ela; se não ler no fundo real da página, o âmbar e o vermelho da casa, e por fim o contorno
                    # 22/12: estilo com fonte própria tem o contorno dele e a cor já lê nele (contraste medido na ficha): a
                    # paleta é só a cor dele, senão uma página saía âmbar e a seguinte vermelha no mesmo filme
                    origem["paleta_destaque"] = [cor.upper()] if props.get("fonte") else [cor.upper(), "#F5B84D", "#E5231B"]
                rastro["legenda"] = {"pedido": pid, "entrou": pid, "modelo": item["modelo"], "de": lg["acervo"]["de"]}
        if isinstance(origem.get("legenda_do_dono"), dict):       # 30/12: o estilo do diretor vale até onde não contraria o que o dono pediu da legenda
            from motor import legenda_pedida as LEG
            LEG.aplicar(edl, origem["legenda_do_dono"])
    elif pid:
        avisos.append(f"estilo de legenda «{pid}» não entrou (o filme não tem legenda de fala ou já traz a legenda do formato)")
        if pid.startswith("hf_leg_"):
            ac.pop("legenda", None)                        # idem: bloco HyperFrames que não entrou não fica na guardada
            if not ac:
                d.pop("acervo", None)
    # ---- transições HyperFrames por bloco
    if trans:
        blocos = {b.get("id"): b for b in edl.get("blocos") or [] if isinstance(b, dict)}
        motion = edl.setdefault("motion", [])
        postas = []
        familia: tuple[str, str] | None = None             # 22/12: (família, bloco) da 1a transição gráfica que entrou
        for bid, bloco_hf, b in trans:
            bl = blocos.get(bid)
            motivo = None
            if familia and LING.familia_transicao(bloco_hf) != familia[0]:
                # 22/12 (açougue v14: rabisco, colagem e flash no mesmo filme, «cara de montagem por máquina»): o filme usa UMA
                # família de transição gráfica. A direção que mistura fica com a primeira que entrou, e a guardada acompanha.
                avisos.append(f"bloco {bid}: transição gráfica «{bloco_hf}» trocada por «{familia[1]}» (o filme usa uma família só "
                              f"de transição gráfica; a primeira escolhida foi «{familia[1]}»)")
                bloco_hf = familia[1]
                b["saida_hf"] = bloco_hf
            if estado:
                motivo = estado
            elif bl is None or bl.get("t1") is None:
                motivo = "o bloco não tem plano no filme"
            elif len(postas) >= LING.HF_TRANSICOES_MAX:
                motivo = f"o filme já tem {LING.HF_TRANSICOES_MAX} transições HyperFrames"
            cam = None
            if motivo is None:
                corte = float(bl["t1"])
                if corte >= float(edl.get("duracao") or 0) - 0.3:
                    motivo = "é o último bloco (não há corte de saída)"
                else:
                    kit = next((m for m in motion if m.get("modelo") == "transicao" and not (m.get("props") or {}).get("hf")
                                and abs(float((m.get("props") or {}).get("corte", (float(m["de"]) + float(m["ate"])) / 2)) - corte) < 0.06), None)
                    fx = next((f.get("nome") or f.get("tipo") for f in edl.get("fx") or []
                               if isinstance(f, dict) and abs(float(f.get("t", -9)) - corte) < 0.06), None)
                    tt = next((str(x.get("texto") if isinstance(x, dict) else x).strip() for x in b.get("texto_tela") or []
                               if (x.get("texto") if isinstance(x, dict) else x)), None)
                    cam = LING.transicao_hf_no_edl(bloco_hf, corte, lid, texto=tt if tt and len(tt) <= 24 else None, n=len(postas) + 1, kit=kit, fx=fx)
                    if cam is None:
                        motivo = "sem prova em quadro, fora da linguagem ou pede um `texto_tela` que o bloco não tem"
            if cam is None:
                avisos.append(f"bloco {bid}: transição HyperFrames «{bloco_hf}» não entrou ({motivo}); ficou a transição de sempre")
                b.pop("saida_hf", None)                    # fecho da onda 8: o que não entrou não fica na direção guardada
                continue
            cam["ate"] = round(min(float(cam["ate"]), float(edl.get("duracao") or cam["ate"])), 3)
            if kit is not None:
                motion[motion.index(kit)] = cam            # a do kit vira a reserva, dentro da mesma camada
            else:
                motion.append(cam)
            postas.append({"bloco": bid, "hf": bloco_hf, "corte": round(corte, 3)})
            familia = familia or (LING.familia_transicao(bloco_hf), bloco_hf)
        if postas:
            rastro["transicoes"] = postas
    if avisos:
        av = origem.setdefault("avisos", [])
        av.extend(a for a in avisos if a not in av)
    if rastro:
        origem["acervo_onda8"] = {**(origem.get("acervo_onda8") or {}), **rastro}
    return avisos


def _qa_reprovou_legenda(correcao: dict | None) -> bool:
    """A conferência da versão anterior reprovou (ou avisou) algo da LEGENDA (contraste, zona, texto sobre rosto)? Então a
    correção não insiste num bloco HyperFrames de legenda (ele não troca de cor pelo fundo medido): volta a do kit."""
    qa = (correcao or {}).get("corrigir_qa")
    if not isinstance(qa, dict):
        return False
    return any(not c.get("ok", True) and re.search(r"legenda|contraste|zona_segura|texto_rosto", str(c.get("id") or c.get("nome") or ""))
               for c in qa.get("checagens") or [] if isinstance(c, dict))


def _resolver_uma(d: dict, *, catalogo: dict, analises, loja: Loja, pedido: dict | None, trilhas: list[dict], energias: dict | None = None,
                  movimentos: dict | None = None, vocabulario: list | None = None,
                  ferramenta: str = "resolvedor do editor (encaixe por palavra e batida)", ouvinte=None,
                  marca_existe=None, ouvido=None, nome_projeto: str | None = None,
                  trilha_do_dono: bool = False, nova: bool = False, exigir_ancora: bool | None = None,
                  buscar_broll=None, acervo_nav: dict | None = None, hf_estado=None, sem_hf: bool = False,
                  musica_anterior: dict | None = None, manter_musica: bool | None = None, cena_hoje: bool | None = None,
                  sem_diretor: bool = False, fala: dict | None = None) -> tuple[dict | None, list]:
    """Uma passada do resolvedor (direção -> EDL) dentro do passo da mesa. Devolve (edl, []) ou (None, problemas).
    Usada pela direção de sempre (dirigir_e_resolver) e pela troca de música sem cérebro (onda 3, _trocar_trilha).
    15/12 (onda 2): o pedido inteiro e o nome do projeto vão ao resolvedor (de quem é a peça, formato pedido).
    16/12 (fechamento da onda 4): `nova=True` só para a direção recém-escrita pelo diretor (ou crítico): grafismo sem âncora
    vira problema devolvido ao crítico (exigir_ancora) e a fala sem `vel_fala` vai a 1,0. Direção guardada (ajuste direto,
    troca de música, conserto local) re-resolve como foi entregue: sem âncora é aviso e a velocidade é a de sempre, para o
    filme não mudar inteiro (cortes, legenda, grafismos) num pedido pontual.
    22/12: `musica_anterior` = edl.trilha da versão de onde este filme veio (`musica_do_filme`): toca a mesma. `manter_musica`
    None: direção guardada fica com a música que o livro diz que o projeto toca.
    23/12: `cena_hoje` = a versão de onde este filme veio já tinha a abertura e a piada de hoje (`resolvedor.cena_de_hoje`). None: só a nova.
    `sem_diretor` e `fala`: o que `fala_limpa.do_filme` leva do filme de antes, para a fala dele não mudar."""
    voc = loja.vocabulario() if vocabulario is None else vocabulario
    modelo = loja.modelo_com_modo(d.get("modelo") or "evento-reel", (pedido or {}).get("modo"))
    # 16/12 (onda 8): apoio por frase. `busca` vira `m` antes do resolvedor (que exige `m`); cobertura sem `m` que não achou
    # imagem sai com aviso. Vale para toda direção que passa aqui (a guardada já vem com `m`: nada muda).
    rastro_apoio = apoio_por_frase(d, catalogo, buscar_broll)
    fora, trocas, completa = getattr(buscar_broll, "fora", None), [], False
    if nova and cena_hoje is not False:             # 23/12: o filme de hoje chega na cobertura do aprovado (AC.completar)
        try:
            completa = AC.serve_para(d, fora)
            trocas = AC.foto_vira_video(d, fora, catalogo) if completa else []
        except Exception as e:  # noqa: BLE001 - o vídeo no lugar da foto é a mais: a direção segue com o apoio que tem
            log.warning("a foto do apoio não virou vídeo (%s: %s)", type(e).__name__, e)
    soltas = _sem_familia_solta(d)                  # fecho da onda 8: escolha do acervo sem id que ninguém sorteou sai, com aviso
    # 16/12 (fechamento da onda 6, achado do revisor): o corte no vale ouve com o Silero só na direção NOVA, e o EDL leva a marca
    # (origem.ouvido_onda6) para a montagem e a conferência ouvirem igual. Direção guardada re-resolve por volume, como foi entregue.
    vad_nova = bool(nova) and ouvido is not None and hasattr(ouvido, "vad") and audio_fala.vad_ligado()
    if ouvido is not None and hasattr(ouvido, "vad"):
        ouvido.vad = vad_nova
    decidida = vel_decidida(d)                      # 16/12 (onda 4): o que o diretor escreveu, antes do padrão de 1,0
    exigir = nova if exigir_ancora is None else bool(exigir_ancora)

    def uma(dd):
        try:
            return resolver(dd, catalogo, analises, modelo, trilhas, vocabulario=voc, energias=energias, movimentos=movimentos,
                            projeto=catalogo["projeto"],
                            ambiente=(pedido or {}).get("ambiente"), vozes=(pedido or {}).get("vozes"), ouvinte=ouvinte,
                            marca_existe=marca_existe, cliente=(pedido or {}).get("cliente"), ouvido=ouvido,
                            nomes_confirmados=nomes_no_pedido(pedido), pedido=pedido or {}, nome_projeto=nome_projeto,
                            trilha_do_dono=trilha_do_dono, exigir_ancora=exigir, musica_anterior=musica_anterior,
                            manter_musica=manter_musica, cena_hoje=nova if cena_hoje is None else cena_hoje, sem_diretor=sem_diretor, **(fala or {})), []
        except ErroResolucao as e:
            return None, e.problemas

    with passos.passo("direcao.resolvedor", ferramenta=ferramenta) as pr:
        # direção do contrato de 16/12: a nova, a guardada com a fala a 1,0 gravada, ou a guardada com alguma âncora na palavra
        # (âncora só existe desde 16/12; cobre a direção nova em que o diretor decidiu acelerar)
        contrato_novo = nova or (decidida is not None and decidida <= PADRAO_VEL_FALA + 1e-3) or tem_ancora(d)
        def encaixar():
            if nova:
                return sem_acelerar_para_caber(com_padrao_de_velocidade(d), uma)
            if contrato_novo:
                return sem_acelerar_para_caber(d, uma)  # direção guardada do contrato de 16/12 (fala a 1,0): mesma conta da entrega
            return uma(d)                               # guardada antes de 16/12: re-resolve como foi entregue (compatível)
        r = encaixar()
        if completa and isinstance(r[0], dict):
            antes = [(b, list(b.get("cobertura") or [])) for b in d["blocos"]]
            try:
                edl, mais = AC.completar(d, r[0], lambda: encaixar()[0], catalogo=catalogo, analises=analises, fora=fora)
                r, rastro_apoio = (edl, []), [*rastro_apoio, *mais]
                edl["origem"]["avisos"].extend(trocas)
                AC.registrar(edl)
            except Exception as e:  # noqa: BLE001 - o apoio a mais nunca derruba a direção: o filme segue com o que tinha
                log.warning("o apoio não foi completado (%s: %s)", type(e).__name__, e)
                for b, cob in antes:
                    b["cobertura"] = cob
        if isinstance(r[0], dict) and contrato_novo:
            # a montagem só casa a virada no auge e automatiza o volume da música no EDL deste contrato (trilha.contrato_onda4)
            r[0].setdefault("origem", {})["ritmo_onda4"] = True
        if isinstance(r[0], dict) and vad_nova:
            r[0].setdefault("origem", {})["ouvido_onda6"] = True     # audio_fala.contrato_onda6
        if isinstance(r[0], dict) and nova:
            # 16/12 (fecho da onda 7): a estabilização nova (janela com folga, escala, medida da saída) só no EDL novo
            r[0].setdefault("origem", {})["estab_onda7"] = True      # montagem/planos.contrato_estab7
            r[0]["origem"]["estab_medida"] = True                    # 22/12: segue o fundo e fica a melhor saída medida (versao_estab)

        if isinstance(r[0], dict) and decidida is not None and decidida > PADRAO_VEL_FALA + 1e-3:
            r[0].setdefault("origem", {})["vel_diretor"] = decidida     # decisão do diretor: qa/taxa_fala libera até ela
        if isinstance(r[0], dict):
            # 16/12 (onda 8): o que a direção escolheu e o resolvedor ainda não lê (estilo de legenda do acervo, blocos
            # HyperFrames) entra no EDL aqui, para a direção guardada re-resolver igual ao filme entregue; e o rastro do
            # apoio por frase fica em origem.broll_busca. Direção sem esses campos: o EDL sai como saía.
            try:
                aplicar_no_edl(d, r[0], nav=acervo_nav, hf_estado=hf_estado, sem_hf=sem_hf)
                if isinstance(d.get("tipografia"), dict):            # 22/12: a letra de cada função do texto (título, apoio, preço)
                    from motor.etapas import tipografia as TIP
                    TIP.aplicar_no_edl(d, r[0])
                # 22/12: o texto que a transição HyperFrames copia do bloco passa pela MESMA régua do resolvedor (só o dito vai
                # para a tela; `etapas/texto_dito.py`). Antes «CHÃ DE FORA · LOMBO» saía do rótulo e voltava na transição.
                from motor.etapas import texto_dito as TD
                TD.aplicar(r[0], pedido or {}, conhecidas=[str(nome_projeto or "")], vocabulario=voc)
            except Exception as e:  # noqa: BLE001 - a escolha a mais nunca derruba a resolução: fica o do kit, com aviso
                # fecho da onda 8: só o tipo do erro vai ao aviso (a tela mostra origem.avisos; a mensagem crua de um
                # FileNotFoundError levava caminho interno do servidor), o detalhe fica no log
                log.warning("acervo e HyperFrames da direção não entraram (%s: %s)", type(e).__name__, e)
                r[0].setdefault("origem", {}).setdefault("avisos", []).append(
                    f"acervo e HyperFrames da direção não entraram ({type(e).__name__}); ficou o do kit")
            if soltas:
                av = r[0].setdefault("origem", {}).setdefault("avisos", [])
                av.extend(x for x in soltas if x not in av)
            buscas = [{"bloco": b.get("id"), "busca": c["busca"], "m": c.get("m")} for b in d.get("blocos") or [] if isinstance(b, dict)
                      for c in b.get("cobertura") or [] if isinstance(c, dict) and c.get("busca")]
            if buscas or rastro_apoio:
                o8 = r[0].setdefault("origem", {})
                o8["broll_busca"] = [x for x in rastro_apoio if x.get("m")] or buscas
                av = o8.setdefault("avisos", [])
                av.extend(x["motivo"] for x in rastro_apoio if x.get("motivo") and x["motivo"] not in av)
        _encaixe(pr, r[0], r[1], d)
        return r


# 15/12 (releitura): o que volta da direção anterior depois do diretor e do crítico é só o que foi protegido (preservar_no_ajuste
# e proteger, abaixo); a cópia de 09/12 por lista de palavras saiu.
ANGULOS_ULTRA = (
    "\nÂNGULO DESTE DIRETOR: retenção. Gancho nos 2 primeiros segundos, nada de ar morto, cada trecho puxa o seguinte, final com convite claro.",
    "\nÂNGULO DESTE DIRETOR: cinema. O pulo do gato visual (transição motivada, tipografia cinética, cor por cena, zoom no AUGE) que faz perguntar \"como fizeram isso?\".",
    "\nÂNGULO DESTE DIRETOR: verdade e emoção. A história pelo conflito e pela fala mais forte, emoção real, nada inventado.",
)

CAMPOS_PRESERVAVEIS = ("trilha", "estilo", "letras", "fecho", "vel_fala", "gancho")


def preservar_no_ajuste(nova, anterior, pedido_ajuste: str | None = None, *, campos=None, volume=False):
    """Devolve a direção nova com os campos PROTEGIDOS copiados da anterior (função pura).

    15/12 (releitura, item 1): até aqui copiava tudo o que o texto do dono não citava por uma lista de palavras, e «do zero,
    tudo diferente» voltava com o mesmo gancho, fecho e música. Agora só volta o que alguém protegeu de propósito:
    - o que o pedido do dono manda manter ("mantém a música", "o gancho está bom": motor/pedido.py, leitura.manter);
    - `campos`: o que um pedido anterior já mudou e foi atendido (a correção automática não desfaz).
    Pedido de recriação não protege nada além do que o dono mandou manter nele («do zero, mas mantém a música», revisão de 15/12).
    No ajuste pontual, `leitura.manter` já traz também o que o pedido não toca (motor/pedido.py, manter_auto).
    15/12 (revisão): a trilha protegida volta da anterior, mas o VOLUME pedido no mesmo texto fica o da nova («não muda a
    música, só abaixa o volume»)."""
    import copy
    if not (isinstance(nova, dict) and isinstance(anterior, dict)):
        return nova
    proteger = list(campos or [])
    volume = bool(volume)
    if pedido_ajuste:
        leitura = PED.sem_telas(PED.ler(pedido_ajuste))
        proteger += [c for c in leitura["manter"] if c not in proteger]
        volume = volume or any(str(i.get("id", "")).startswith("volume_musica") for i in leitura["itens"])
    # 16/12 (onda 8): a cara protegida («mantém a legenda», «a cor está boa», ou o ajuste pontual que não toca nela) inclui o
    # que a direção escolheu no acervo: filtro, textura e estilo de legenda voltam da versão anterior (sem o campo lá, saem).
    cara = "estilo" in proteger and (isinstance(anterior.get("acervo"), dict) or isinstance(nova.get("acervo"), dict))
    proteger = [c for c in proteger if c in CAMPOS_PRESERVAVEIS and c in anterior]
    if not proteger and not cara:
        return nova
    out = copy.deepcopy(nova)
    if cara:
        if isinstance(anterior.get("acervo"), dict):
            out["acervo"] = copy.deepcopy(anterior["acervo"])
        else:
            out.pop("acervo", None)
    for campo in proteger:
        out[campo] = copy.deepcopy(anterior[campo])
        if campo == "trilha" and volume and isinstance(out[campo], dict) and isinstance(nova.get("trilha"), dict):
            for k in ("ganho_db", "volume"):
                if k in nova["trilha"]:
                    out[campo][k] = copy.deepcopy(nova["trilha"][k])
    return out


def proteger(d, correcao: dict | None):
    """15/12: o que volta da direção anterior depois do diretor e do crítico. Recriação: só o «manter» dela. Pedido do dono: só o que ele mandou
    manter. Correção automática da conferência: também o que um pedido do dono já mudou e foi atendido (não desfaz o pedido)."""
    c = correcao or {}
    ant = c.get("direcao_anterior")
    if not isinstance(ant, dict) or not isinstance(d, dict):
        return d
    leitura = leitura_do_ajuste(c)
    campos = list((leitura or {}).get("manter") or [])        # recriação: só o que o dono mandou manter nela (revisão de 15/12)
    if c.get("corrigir_qa"):
        campos += [x for x in PED.campos_atendidos(c.get("pedidos") or []) if x not in campos]
    volume = any(str(i.get("id", "")).startswith("volume_musica") for i in (leitura or {}).get("itens") or [])
    return preservar_no_ajuste(d, ant, None, campos=campos, volume=volume) if campos else d


def cerebro_rival(cerebro, cfg, i: int):
    """10/12 (dono: "faça o que é melhor"): no ULTRA os três diretores não pensam com a mesma cabeça. Com o Claude dirigindo:
    o diretor 2 (cinema) usa EDITOR_MODELO_RIVAL (Opus 5.5) e o diretor 3 (verdade e emoção) usa o Gemini, outra família de
    modelo e crédito do Google. Sem Gemini, ou com outro cérebro, todos usam o cérebro principal. Devolve (cérebro, kwargs)."""
    if getattr(cerebro, "nome", "") != "anthropic":
        return cerebro, {}
    if i >= 3:
        try:
            from motor.cerebro import gemini_vertex
            if gemini_vertex.disponivel():
                return gemini_vertex.CerebroGemini(cfg), {}
        except Exception:  # noqa: BLE001 - sem Gemini, o rival usa o Claude
            pass
    mod = getattr(cfg, "modelo_rival", "") if cfg is not None else ""
    return cerebro, ({"modelo": mod} if mod else {})


def nomes_no_pedido(pedido: dict | None) -> set:
    """Quem da equipe o dono citou no pedido (texto ou áudio transcrito): vale como confirmação para o chip com o nome."""
    from motor.etapas.catalogo import tokens
    ditas = set(tokens(" ".join(str((pedido or {}).get(k) or "") for k in ("texto", "transcricao", "pedido"))))
    return {n for n, ap in {"MARCOS": {"marcos"}, "RUAN": {"ruan", "juan"}, "XANDE": {"xande", "alexandre"}}.items() if ap & ditas}


# ================================================================ JÚRI, MEMÓRIA E OLHOS DO CRÍTICO (16/12, releitura, onda 5)
# Por quê: até 15/12 os 3 diretores do ULTRA eram ordenados por «resolveu / menos problemas / menos avisos»: ganhava a direção
# mais conservadora, não a melhor. O júri dá nota por CRITÉRIO (gancho, retenção, aderência ao pedido, novidade frente à
# memória, verdade), calculada por código onde dá e, se o cérebro tem um juiz (`julgar`), também pelo juiz; o aviso técnico do
# resolvedor só desempata. A memória (memoria/variedade.py) recusa a família de gancho, fecho, legenda e trilha dos últimos
# filmes; a recusa e o recurso inexistente (etapas/catalogo.recursos_inexistentes) viram problemas do crítico. O crítico vê
# 3 a 6 quadros-chave reais quando o cérebro enxerga imagem (`ve_imagens`).
CRITERIOS = ("gancho", "retencao", "aderencia", "novidade", "verdade")
QUADROS_MIN, QUADROS_MAX = 3, 6


def _mime(chave: str) -> str:
    c = str(chave).lower()
    return "image/png" if c.endswith(".png") else "image/webp" if c.endswith(".webp") else "image/jpeg"


def imagens_do_critico(edl: dict | None, catalogo: dict | None, analises: dict | None, ler_quadro, direcao: dict | None = None) -> list[dict]:
    """Os quadros-chave (miniaturas já existentes da análise) que o crítico vê: [{mime, dados, papel, t_filme}]. Quadro que
    não lê fica de fora; sem leitor ou sem quadros, lista vazia (o crítico segue só com o texto)."""
    if ler_quadro is None or not edl:
        return []
    from motor.etapas import catalogo as CAT
    out = []
    # 16/12 (fechamento da onda 5, achado do revisor): o AUGE (trilha.drop_em) só existe na DIREÇÃO; o EDL resolvido não o
    # guarda (edl.trilha não tem o campo). Sem passar a direção, o quadro do AUGE prometido ao crítico nunca era escolhido.
    drop = ((direcao or {}).get("trilha") or {}).get("drop_em") if isinstance(direcao, dict) else None
    for q in CAT.quadros_chave(edl, catalogo, analises, n_min=QUADROS_MIN, n_max=QUADROS_MAX, drop_em=drop):
        try:
            dados = ler_quadro(q["chave"])
        except Exception:  # noqa: BLE001, S112 - miniatura sumiu do disco: o crítico vê as outras
            continue
        if dados:
            out.append({"mime": _mime(q["chave"]), "dados": dados, "papel": q["papel"], "t_filme": q.get("t_filme")})
    return out


def _palavras(s) -> list[str]:
    return [w for w in re.split(r"\s+", str(s or "").strip()) if w]


def _texto_direcao(d: dict) -> str:
    from motor.etapas.catalogo import norm
    return norm(json.dumps(d or {}, ensure_ascii=False))


def notas_do_juri(d: dict | None, edl: dict | None, problemas: list | None, *, pedido: dict | None = None,
                  proib: dict | None = None, pendencias: list | None = None) -> dict:
    """Função pura: nota 0..10 por critério e a média. Por código:
    - gancho: texto de tela curto (até 5 palavras vale 10), troca de palavra ou título atrás da pessoa somam;
    - retenção: maior intervalo sem novidade (corte, grafismo, transição) até o fecho: até 4 s vale 10, cada segundo a mais tira 2;
    - aderência: obrigatórios do pedido citados na direção, proibidos ausentes, duração dentro de 10% do alvo;
    - novidade: famílias que fogem da memória (memoria/variedade.novidade);
    - verdade: problemas do resolvedor (palavra que não está no catálogo, id inventado), recurso inexistente e a creat.MTT
      dentro de peça de cliente."""
    d = d or {}
    p = pedido or {}
    n = {}
    g = d.get("gancho") or {}
    pal = _palavras(" ".join(map(str, g.get("texto_tela") or [])))
    base = 0 if not pal else 10 if len(pal) <= 5 else 8 if len(pal) <= 7 else 5 if len(pal) <= 10 else 3
    n["gancho"] = float(min(10, base + (1 if pal and ((g.get("troca") or {}).get("risca") or g.get("atras_da_pessoa")) else 0)))
    if edl:
        dur = float(edl.get("duracao") or 0)
        fe = next((m for m in edl.get("motion") or [] if m.get("id") == "fecho"), None)
        fim = float(fe["de"]) if fe else dur
        ts = sorted({0.0, fim} | {round(float(x.get("t0", 0)), 2) for x in edl.get("planos") or []}
                    | {round(float(m.get("de", 0)), 2) for m in edl.get("motion") or [] if not str(m.get("modelo", "")).startswith("legenda")}
                    | {round(float(x.get("t", 0)), 2) for x in edl.get("fx") or [] if x.get("t") is not None})
        ts = [t for t in ts if t <= fim + 1e-6]
        gap = max((b - a for a, b in zip(ts, ts[1:])), default=fim)
        n["retencao"] = round(max(0.0, 10.0 - 2.0 * max(0.0, gap - 4.0)), 1)
    else:
        n["retencao"] = 0.0
    txt = _texto_direcao(d)
    from motor.etapas.catalogo import tokens
    obr = [o for o in (p.get("obrigatorio") or []) if str(o).strip()]
    achou = sum(1 for o in obr if all(t in txt for t in tokens(str(o)) if len(t) > 3) and any(len(t) > 3 for t in tokens(str(o))))
    ader = 10.0 * (achou / len(obr)) if obr else 10.0
    ader -= 3.0 * sum(1 for o in (p.get("proibido") or []) if tokens(str(o)) and " ".join(tokens(str(o))) in txt)
    alvo = p.get("duracao_alvo") or d.get("duracao_alvo")
    if edl and alvo:
        try:
            if abs(float(edl.get("duracao") or 0) - float(alvo)) / float(alvo) > 0.10:
                ader -= 2.0
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    n["aderencia"] = round(max(0.0, min(10.0, ader)), 1)
    n["novidade"] = MEM.novidade(edl, proib or {}) if edl else 5.0
    inex = [x for x in (pendencias or []) if str(x).startswith("recurso inexistente")]
    ver = 10.0 - 2.0 * len(problemas or []) - 2.0 * len(inex)
    # 16/12 (fechamento da onda 5, achado do revisor): a peça é de cliente também quando a dona vem do pedido (marca.
    # dona_pelo_pedido: «Reel do Super Kal» sem o campo cliente), e a marca da casa é procurada pela regra da marca (RE_CASA),
    # não pela substring «creat» (que tirava 4 pontos de «creative», «creatina»).
    from motor import marca as MARCA
    try:
        de_cliente = MARCA.dona_pelo_pedido(cliente=p.get("cliente"), pedido=p)[0] == MARCA.CLIENTE if p else False
    except Exception:  # noqa: BLE001 - sem leitura da dona, vale o campo cliente
        de_cliente = bool(p.get("cliente"))
    if de_cliente:
        tela = " ".join(map(str, [g.get("texto_tela"), (d.get("fecho") or {}).get("cta"), (d.get("fecho") or {}).get("arroba"),
                                  (d.get("fecho") or {}).get("apoio")]
                            + [b.get("texto_tela") for b in d.get("blocos") or []] + [b.get("chips") for b in d.get("blocos") or []]))
        if MARCA._tem_casa(tela):
            ver -= 4.0
    n["verdade"] = round(max(0.0, min(10.0, ver)), 1)
    n["total"] = round(sum(n[c] for c in CRITERIOS) / len(CRITERIOS), 2)
    return n


def julgar_candidatos(cands: list, *, cerebro=None, pedido: dict | None = None, proib: dict | None = None, pend=None,
                      usos: list | None = None, ao_usar=None) -> list[dict]:
    """Nota de cada candidato (direção, edl, problemas). Se o cérebro tem `julgar(candidatos=..., criterios=...)`, o juiz
    também dá nota (0..10 por critério) e cada critério vira a média das duas; juiz que falha não muda nada. Devolve, na
    ordem dos candidatos, {notas, por, avisos}."""
    out = []
    for d_, e_, p_ in cands:
        out.append({"notas": notas_do_juri(d_, e_, p_, pedido=pedido, proib=proib, pendencias=pend(d_, e_) if pend else None),
                    "por": "código", "avisos": len((e_ or {}).get("origem", {}).get("avisos") or [])})
    if cerebro is not None and hasattr(cerebro, "julgar") and len(cands) > 1:
        try:
            resumo = [{"i": i, "conceito": d_.get("conceito"), "linguagem": d_.get("linguagem"), "gancho": d_.get("gancho"),
                       "resolveu": e_ is not None, "notas_do_codigo": out[i]["notas"]} for i, (d_, e_, _p) in enumerate(cands)]
            notas_j, u = cerebro.julgar(candidatos=resumo, criterios=list(CRITERIOS), pedido=pedido or {})
            if isinstance(u, dict) and usos is not None:
                usos.append(dict(u, chamada="juri"))
                if ao_usar:
                    ao_usar(usos[-1], len(usos) - 1)
            for i, nj in enumerate(notas_j or []):
                if i >= len(out) or not isinstance(nj, dict):
                    continue
                for c in CRITERIOS:
                    try:
                        v = max(0.0, min(10.0, float(nj[c])))
                    except (KeyError, TypeError, ValueError):
                        continue
                    out[i]["notas"][c] = round((out[i]["notas"][c] + v) / 2, 2)
                out[i]["notas"]["total"] = round(sum(out[i]["notas"][c] for c in CRITERIOS) / len(CRITERIOS), 2)
                out[i]["por"] = "código e juiz"
        except Exception:  # noqa: BLE001 - o juiz é opinião a mais; sem ele, vale a nota do código
            pass
    return out


def _cliente_edl(edl: dict) -> str:
    from motor.etapas.qa import variedade as QAV
    return QAV.cliente_do_edl(edl)


def memoria_da_peca(historico: list | None, pedido: dict | None, correcao: dict | None, n_trilhas: int | None,
                    nome_projeto: str | None = None, cliente: str | None = None) -> dict[str, list[str]]:
    """As famílias proibidas para esta peça. «Igual ao anterior» no pedido (ou no ajuste) libera; o que o dono mandou manter
    não conta. Sem `cliente` (antes do EDL), a dona vem do pedido (motor/marca.dona_pelo_pedido)."""
    if not historico:
        return {}
    p = pedido or {}
    c = correcao or {}
    if c and (leitura_do_ajuste(c) or {}).get("classe") != "recriacao":
        # 16/12 (fechamento da onda 5, achado do revisor): correção de um filme já entregue (ajuste pontual, conserto do QA)
        # não passa pela memória contra repetição. O filme entregue é o "último" da memória: comparar contra ele mandava o
        # diretor e o crítico trocarem gancho, fecho e legenda num pedido «troca a palavra ABA por ABAS», contra a regra de
        # que o que o dono pediu e foi atendido fica. Só a recriação pedida pelo dono (filme novo) volta a variar.
        return {}
    if MEM.pede_igual(p.get("texto"), p.get("transcricao"), c.get("reprovacao")):
        return {}
    if cliente is None:
        try:
            from motor import marca as MARCA
            _dona, slug, _por = MARCA.dona_pelo_pedido(cliente=p.get("cliente"), pedido=p, nome_projeto=nome_projeto)
            cliente = slug or MARCA.SLUG_CASA
        except Exception:  # noqa: BLE001
            cliente = "creat"
    manter = (leitura_do_ajuste(c) or {}).get("manter") or []
    return MEM.proibidas(cliente, historico, manter=manter, n_trilhas=n_trilhas)


def dirigir_e_resolver(*, cerebro, loja: Loja, catalogo: dict, catalogo_txt: str, pedido: dict, analises: dict, trilhas: list[dict],
                       energias: dict | None = None, correcao: dict | None = None, criticar: bool = True, cfg=None,
                       movimentos: dict | None = None, ao_usar=None, ouvinte=None, marca_existe=None, ouvido=None,
                       nome_projeto: str | None = None, historico: list | None = None, ler_quadro=None,
                       acervo_txt: str | None = None, acervo: dict | None = None, buscar_broll=None, hf_estado=None) -> dict:
    """Núcleo testável sem banco: devolve {direcao, edl, usos, prompt_tokens, direcao_tokens, avisos, critica, juri, memoria}.
    Mesa ao vivo: diretor, resolvedor e crítico viram passos (sem job, não emitem nada). `ao_usar(uso, i)` é chamado logo
    depois de cada chamada ao cérebro, para o gasto entrar no livro (e no passo certo) na hora.
    16/12 (onda 5): `historico` (memoria/variedade.carregar) liga a memória contra repetição; `ler_quadro(chave) -> bytes`
    deixa o crítico ver os quadros-chave quando o cérebro enxerga imagem; `acervo_txt` entra na caixa de ferramentas.
    16/12 (onda 8): `acervo` (biblioteca.acervo_navegavel) liga o acervo inteiro por família no prompt e a escolha por
    família com sorteio fora do que os últimos filmes usaram; `buscar_broll(frases)` liga o apoio por frase; `hf_estado()`
    diz se o HyperFrames está na máquina (padrão: overlay.hf_estado). Sem eles, tudo como antes."""
    import validar
    from motor.etapas import catalogo as CAT
    from motor.etapas import linguagens as LING
    rel = Relogio()
    esquema = validar.esquema("direcao")
    n_trilhas = len(trilhas) if trilhas is not None else None
    proib = memoria_da_peca(historico, pedido, correcao, n_trilhas, nome_projeto)
    # 16/12 (onda 8): o que os últimos filmes usaram do acervo (mesma janela da memória) e o bloco navegável do acervo
    usado = acervo_usado(historico, pedido, correcao, nome_projeto) if isinstance(acervo, dict) else {}
    memoria_txt = "\n".join(x for x in (MEM.texto_proibidas(proib), texto_acervo_usado(usado, acervo)) if x)
    acervo_nav_txt = None
    if isinstance(acervo, dict):
        try:                                               # o HyperFrames está nesta máquina? (resposta guardada por 5 min)
            from motor.etapas.montagem import overlay as _OV
            hf_ok = (hf_estado or _OV.hf_estado)() is None
        except Exception:  # noqa: BLE001
            hf_ok = False
        try:
            fora = getattr(buscar_broll, "fora", None)
            acervo_nav_txt = acervo_para_prompt(acervo, apoio=callable(buscar_broll), hf=hf_ok, fora=fora is not None,
                                                banco=fora is not None and fora.tem_banco(), ia=fora is not None and fora.tem_ia(),
                                                prateleira=fora.da_prateleira() if fora is not None else "") or None
            acervo_nav_txt = ELEM.juntar_no_prompt(acervo_nav_txt)      # 22/12: elementos na tela (emoji, seta, foto, ícone)
        except Exception as e:  # noqa: BLE001 - fecho da onda 8: ficha torta no acervo nunca derruba a direção
            log.warning("o bloco do acervo não entrou no prompt (%s: %s)", type(e).__name__, e)
            acervo, usado, acervo_nav_txt = None, {}, None   # sem o bloco o diretor não vê família: vale o padrão da linguagem
    with rel.medir("prompt"):
        sistema, cat_txt, pedido_txt = montar_prompt(loja, catalogo_txt, pedido, correcao=correcao, acervo_txt=acervo_txt,
                                                     memoria_txt=memoria_txt, acervo_nav=acervo_nav_txt)
    prompt_tokens = orcamento.estimar_tokens(sistema + cat_txt + pedido_txt)
    usos = []
    # 15/12 (releitura): recriação pedida pelo dono num projeto ULTRA volta a ter os 3 diretores (antes nenhum ajuste tinha)
    ultra = (pedido or {}).get("modo") == "ultra" and (not correcao or (leitura_do_ajuste(correcao) or {}).get("classe") == "recriacao")
    # cérebro "sessao" (direção escrita por uma pessoa ou por outra conversa): um pedido só; rival deixaria pedido órfão
    angulos_rivais = ANGULOS_ULTRA[1:] if ultra and getattr(cerebro, "nome", "") != "sessao" else ()
    maximo = getattr(cfg, "orcamento_saida", 4000)
    futuros: dict = {}
    pool = None
    t_diretores = time.monotonic()
    if angulos_rivais and dirigir_em_paralelo(cerebro):
        # 17/12: os rivais saem JUNTO com o diretor 1 (antes: depois dele, um de cada vez). O rival do mesmo modelo espera
        # alguns segundos para o prefixo (sistema + catálogo) do diretor 1 já estar no cache e ser lido, não escrito de novo.
        from concurrent.futures import ThreadPoolExecutor
        pool = ThreadPoolExecutor(max_workers=len(angulos_rivais), thread_name_prefix="diretor_rival")
        escalonar = _env_float("EDITOR_ULTRA_ESCALONAR_S", 8.0)
        for i, ang in enumerate(angulos_rivais, start=2):
            try:
                cer_i, kw_i = cerebro_rival(cerebro, cfg, i)
                mesmo_prefixo = cer_i is cerebro and kw_i.get("modelo", getattr(cfg, "modelo_direcao", None)) == getattr(cfg, "modelo_direcao", None)
                futuros[i] = (cer_i, pool.submit(_chamar_diretor, cer_i, kw_i, escalonar if mesmo_prefixo else 0.0, sistema=sistema,
                                                 catalogo_txt=cat_txt, pedido_txt=pedido_txt + ang, esquema=esquema, maximo_saida=maximo))
            except Exception as e:  # noqa: BLE001 - rival que nem sai do lugar fica para o caminho sequencial abaixo
                log.warning("diretor %d não saiu em paralelo (%s: %s)", i, type(e).__name__, e)
        pool.shutdown(wait=False)
    try:
        with passos.passo("direcao.diretor", ferramenta=_ferramenta_cerebro(cerebro)) as ps:
            t_d = time.monotonic()
            direcao, u = cerebro.dirigir(sistema=sistema, catalogo_txt=cat_txt, pedido_txt=pedido_txt + (ANGULOS_ULTRA[0] if ultra else ""),
                                         esquema=esquema, maximo_saida=maximo)
            rel.somar("diretor_1", time.monotonic() - t_d)
            usos.append(dict(u, chamada="diretor"))
            direcao = proteger(direcao, correcao)
            ps.modelo = ps.modelo or _modelo_do_uso(u)
            if ao_usar:
                ao_usar(usos[-1], len(usos) - 1)
            ps.anotar(blocos=len(direcao.get("blocos") or []) if isinstance(direcao, dict) else 0)
            if isinstance(direcao, dict) and direcao.get("conceito"):
                ps.achou(f"Conceito: {direcao['conceito']}")
    except BaseException:
        _abandonar_rivais(futuros, ao_usar, len(usos))
        raise
    if not ultra:
        rel.somar("diretores", time.monotonic() - t_diretores)
    if isinstance(direcao, dict) and isinstance(direcao.get("riscos"), list):
        # 27/11 (V10/V11 dos Bastidores): o diretor mandou riscos a mais e a direção inteira (já paga) morria. Riscos são notas:
        # ficam os 6 primeiros, cada um com até 200 caracteres. O resto do contrato continua exigido como sempre.
        direcao["riscos"] = [str(r)[:200] for r in direcao["riscos"]][:6]
    erros = validar.erros("direcao", direcao)
    if erros:
        _abandonar_rivais(futuros, ao_usar, len(usos))
        raise ErroDefinitivo("direção fora do schema: " + "; ".join(erros[:5]))
    voc = loja.vocabulario()

    def tentar(d, exigir: bool = True):
        # 17/12 (onda 12): fala travada (só imagem, legenda, cor ou som de fundo barraram a tentativa anterior): as falas e a
        # velocidade voltam às da direção anterior ANTES de resolver; o resolvedor resolve as mesmas peças de voz
        trav = []
        if (correcao or {}).get("fala_travada") and isinstance(d, dict) and isinstance(_ant, dict):
            from motor.etapas import conserto_local as _CL
            trav = _CL.travar_falas(d, _ant)
        # 23/12: na direção guardada ninguém volta ao texto: a piada ganha aqui a continuação dela (na nova, o crítico recebe o ponto em `pend`)
        historia = HIST.trazer(d, catalogo, analises) if sem_diretor and hist_hoje and isinstance(d, dict) else []
        # 16/12 (fechamento da onda 4): direção recém-escrita. A fala sem `vel_fala` decidida fica gravada a 1,0 NA direção (que é
        # a guardada): o ajuste direto («fala mais devagar») e a troca de música leem a velocidade dali, e o filme re-resolvido
        # sai igual ao entregue. Grafismo sem âncora é problema para o crítico corrigir (exigir).
        if isinstance(d, dict) and vel_decidida(d) is None:
            d["vel_fala"] = PADRAO_VEL_FALA
        if alvo_dono and isinstance(d, dict) and abs(float(d.get("duracao_alvo") or 0) - alvo_dono) > 0.1 * alvo_dono:
            d["duracao_alvo"] = alvo_dono        # 21/12: o alvo é do dono; o diretor não troca 90 s por 36 s calado
        if isinstance(d, dict) and not d.get("linguagem") and ling_herdada:
            # 16/12 (fechamento da onda 5, achado do revisor): correção de filme que JÁ está no contrato das linguagens e o
            # diretor devolveu sem o campo (opcional no schema): herda a linguagem da direção entregue. Antes caía na padrão
            # do modelo e um ajuste pontual trocava a cara inteira do filme (tipografia, paleta, transições, câmera, fecho).
            d["linguagem"] = ling_herdada
        if isinstance(d, dict) and not d.get("linguagem") and forcar_ling:
            # 16/12 (onda 5): direção nova sem linguagem recebe a padrão do modelo/modo e ela fica GRAVADA na direção (como a
            # velocidade acima): o contrato aberto vale para todo filme novo e a direção guardada re-resolve como foi entregue
            d["linguagem"] = LING.padrao_para(d.get("modelo"), (pedido or {}).get("modo"), d.get("estilo"))
        # 16/12 (onda 8): família, categoria e personalidade viram o item do servidor ANTES de resolver, gravados na direção
        rastro = []                                           # (biblioteca ilegível: `_resolver_uma` tira a família sem id e avisa)
        if isinstance(d, dict) and isinstance(acervo, dict):
            try:
                rastro = escolher_acervo(d, nav=acervo, usado=usado, semente=str(catalogo.get("projeto") or ""), pessoa=pessoa,
                                         anterior=_ant if isinstance(_ant, dict) and not recriacao else None, uso=_uso_do_pedido(pedido),
                                         assuntos=_assuntos(d, pedido, nome_projeto))
            except Exception as e:  # noqa: BLE001 - a escolha no acervo nunca derruba a direção: vale o padrão da linguagem
                rastro = [{"tipo": "acervo", "onde": "filme", "pedido": None, "entrou": None, "como": "nenhum",
                           "motivo": f"a escolha no acervo falhou ({type(e).__name__}); ficou o padrão da linguagem"}]
            # 22/12: o par tipográfico do filme (título, apoio e preço), pelo assunto; fica gravado na direção
            _par_na_direcao(d, pedido, nome_projeto, evitar=pares_usados(historico, pedido, correcao, nome_projeto),
                            semente=str(catalogo.get("projeto") or ""),
                            anterior=(_ant if isinstance(_ant, dict) else {}) if correcao and not recriacao else None,
                            mudar=_pediu_letra((correcao or {}).get("reprovacao")), rastro=rastro)
            if rastro:
                rastros.append((d, rastro))
        t_res = time.monotonic()
        r = _resolver_uma(d, catalogo=catalogo, analises=analises, loja=loja, pedido=pedido, trilhas=trilhas, energias=energias,
                          movimentos=movimentos, vocabulario=voc, ouvinte=ouvinte, marca_existe=marca_existe, ouvido=ouvido,
                          nome_projeto=nome_projeto, nova=True, exigir_ancora=exigir, buscar_broll=buscar_broll,
                          acervo_nav=acervo, hf_estado=hf_estado, sem_hf=sem_hf, manter_musica=False,
                          musica_anterior=(correcao or {}).get("musica_anterior"), cena_hoje=(correcao or {}).get("cena_hoje"), **fala_ant)
        if isinstance(r[0], dict) and historia:
            r[0].setdefault("origem", {}).setdefault("avisos", []).extend(historia)
        rel.somar("resolvedor", time.monotonic() - t_res)
        feito = [x for dd, rs in rastros if dd is d for x in rs]
        if isinstance(r[0], dict) and (correcao or {}).get("fala_travada"):
            r[0].setdefault("origem", {})["fala_travada"] = {"direcao": True, "notas": trav}
        if isinstance(r[0], dict) and feito:
            o8 = r[0].setdefault("origem", {})
            o8["acervo_onda8"] = {**(o8.get("acervo_onda8") or {}), "escolhas": feito}
            av = o8.setdefault("avisos", [])
            av.extend(f"acervo ({x['onde']}): {x['motivo']}" for x in feito if x.get("motivo") and f"acervo ({x['onde']}): {x['motivo']}" not in av)
        return r

    # 21/12: em filme novo (primeira direção ou recriação) a duração pedida é regra; no conserto de um filme, vale a da direção dele
    alvo_dono = float((pedido or {}).get("duracao_alvo") or 0) if not correcao or (leitura_do_ajuste(correcao) or {}).get("classe") == "recriacao" else 0.0
    sem_diretor = not getattr(cerebro, "critica", True)               # 23/12: a direção guardada só é encaixada de novo (DirecaoGuardada)
    # 23/12: correção de um filme: a limpeza da fala vale se ele já nasceu com ela; com a fala travada, ela sai exatamente como estava
    do_ant, travada = (correcao or {}).get("fala_do_filme") or {}, bool((correcao or {}).get("fala_travada"))
    fala_ant = {"sem_diretor": sem_diretor or (travada and bool(do_ant.get("sem_diretor"))),
                "fala": {k: v for k, v in (do_ant.get("fala") or {}).items() if k == "fala_hoje" or travada}}
    # filme de antes, já aprovado, sai como era
    hist_hoje = (correcao or {}).get("cena_hoje") is not False and fala_ant["fala"].get("fala_hoje") is not False and not travada
    rastros: list = []
    pessoa = pessoa_no_material(catalogo)
    recriacao = (leitura_do_ajuste(correcao) or {}).get("classe") == "recriacao"
    sem_hf = _qa_reprovou_legenda(correcao)
    # 16/12 (onda 5): a correção de um filme entregue ANTES das linguagens (direção anterior sem `linguagem`) continua no
    # contrato dele: o diretor que devolve a mesma direção devolve o mesmo filme (versão igual não monta) e o ajuste não troca
    # a cara inteira. Recriação pedida pelo dono e filme novo entram no contrato das linguagens.
    _ant = (correcao or {}).get("direcao_anterior")
    forcar_ling = not (isinstance(_ant, dict) and not _ant.get("linguagem")
                       and (leitura_do_ajuste(correcao) or {}).get("classe") != "recriacao")
    ling_herdada = (_ant.get("linguagem") if isinstance(_ant, dict) and _ant.get("linguagem")
                    and (leitura_do_ajuste(correcao) or {}).get("classe") != "recriacao" else None)

    def pend(d, e) -> list[str]:
        """16/12 (onda 5): o que o crítico precisa consertar além dos problemas do resolvedor: nome de recurso que não existe
        e a família repetida dos últimos filmes (a recusa da memória, com as proibidas). Nunca segura o filme sozinho."""
        out = CAT.recursos_inexistentes(d, trilhas, (pedido or {}).get("modo"))
        if hist_hoje and not sem_diretor and isinstance(d, dict):
            out += HIST.pontos(d, catalogo)               # 23/12: a piada que ficou sem a continuação dela
        if e is not None and historico:
            pr = memoria_da_peca(historico, pedido, correcao, n_trilhas, nome_projeto, cliente=_cliente_edl(e)) or {}
            out += MEM.conferir(e, pr)
        return out

    try:
        edl, problemas = tentar(direcao)
    except BaseException:
        _abandonar_rivais(futuros, ao_usar, len(usos))    # revisão 17/12: o resolvedor caiu com os rivais no ar: o gasto deles não some
        raise
    rivais: list = []
    juri: list = []
    if ultra:
        # 09/12 (barra ULTRA no editor): mais 2 diretores com outros ângulos; fica a direção que resolve com menos problemas e
        # menos avisos, e as outras vão ao crítico como ideias para enxertar
        cands = [(direcao, edl, problemas)]
        for i, ang in enumerate(angulos_rivais, start=2):
            try:
                if i in futuros:                                # 17/12: já está pensando desde o início (paralelo)
                    cer_i, fut = futuros[i]
                else:
                    cer_i, kw_i = cerebro_rival(cerebro, cfg, i)
                    fut = None
                with passos.passo("direcao.diretor", ferramenta=_ferramenta_cerebro(cer_i)) as px:
                    t_r = time.monotonic()
                    if fut is not None:
                        d2, u3 = fut.result()
                        rel.somar("espera_rivais", time.monotonic() - t_r)
                    else:
                        d2, u3 = cer_i.dirigir(sistema=sistema, catalogo_txt=cat_txt, pedido_txt=pedido_txt + ang, esquema=esquema,
                                               maximo_saida=maximo, **kw_i)
                    rel.somar(f"diretor_{i}", float(u3.get("s") or 0.0) if fut is not None and isinstance(u3, dict) and u3.get("s")
                              else time.monotonic() - t_r)
                    usos.append(dict(u3, chamada="diretor"))
                    if ao_usar:
                        ao_usar(usos[-1], len(usos) - 1)
                    px.modelo = px.modelo or _modelo_do_uso(u3)
                    if isinstance(d2, dict) and isinstance(d2.get("riscos"), list):
                        d2["riscos"] = [str(r)[:200] for r in d2["riscos"]][:6]
                    if validar.erros("direcao", d2):
                        px.achou(f"Diretor {i}: direção fora do contrato, descartada")
                        continue
                    e2, p2 = tentar(d2)
                    px.achou(f"Diretor {i}: {'resolveu' if e2 else 'não resolveu'}" + (f", conceito {d2.get('conceito')}" if d2.get("conceito") else ""))
                    cands.append((d2, e2, p2))
            except Exception as e:  # noqa: BLE001 - um rival que falha nunca derruba a direção principal
                pago = getattr(e, "uso_pago", None)
                if isinstance(pago, dict):                      # o que o rival gastou antes de falhar entra no livro
                    usos.append(dict(pago, chamada="diretor"))
                    if ao_usar:
                        ao_usar(usos[-1], len(usos) - 1)
                continue
        rel.somar("diretores", time.monotonic() - t_diretores)
        # 16/12 (onda 5): o júri por critério escolhe (gancho, retenção, aderência, novidade, verdade); quem resolve vem
        # antes de quem não resolve, e o aviso técnico do resolvedor só desempata (antes ele decidia junto com os problemas)
        with rel.medir("juri"):
            notas = julgar_candidatos(cands, cerebro=cerebro, pedido=pedido, proib=proib, pend=pend, usos=usos, ao_usar=ao_usar)
        ordem = sorted(range(len(cands)), key=lambda i: (cands[i][1] is not None, notas[i]["notas"]["total"], -notas[i]["avisos"]),
                       reverse=True)
        juri = [dict(notas[i], diretor=i + 1, conceito=(cands[i][0] or {}).get("conceito"), resolveu=cands[i][1] is not None,
                     escolhido=(k == 0)) for k, i in enumerate(ordem)]
        cands = [cands[i] for i in ordem]
        direcao, edl, problemas = cands[0]
        rivais = [c[0] for c in cands[1:]]
        passos.achou("Júri: " + " | ".join(f"diretor {j['diretor']} {j['notas']['total']:.1f}" + (" (escolhido)" if j["escolhido"] else "")
                                           for j in juri))
    critica = "não rodou"
    criticar = criticar and getattr(cerebro, "critica", True)          # 22/12: a direção guardada só é encaixada de novo
    rev_so_ancora = None                    # 16/12: revisão do crítico que só não resolveu por âncora (fica para o último recurso)
    avisos = []
    if criticar:
        avisos = list(problemas or (edl["origem"]["avisos"] if edl else []))
        curto = DPED.aviso_ao_critico(edl, alvo_dono)
        if curto:                                                         # 21/12: primeiro ponto do crítico: a duração que o dono pediu
            avisos.insert(0, curto)
        avisos += [x for x in pend(direcao, edl) if x not in avisos]      # 16/12: recurso inexistente e recusa da memória
        for k, r in enumerate(rivais[:2], start=1):   # modo ultra: as ideias dos outros diretores entram como pontos a considerar
            avisos.append(f"ideia do diretor rival {k} (enxerte se melhorar o filme): conceito «{r.get('conceito')}», gancho "
                          f"{json.dumps(r.get('gancho'), ensure_ascii=False)[:300]}")
        if edl is not None and not critico_agrega(avisos, ultra=bool(rivais)):
            # 17/12: a direção resolveu sem nenhum ponto para olhar: a segunda volta do modelo forte não teria o que mudar
            criticar = False
            critica = "não precisou (a direção resolveu sem nenhum ponto para olhar)"
            passos.achou("Crítico dispensado: a direção resolveu sem problema, aviso ou pendência")
    if criticar:
        with passos.passo("direcao.critico", ferramenta=_ferramenta_cerebro(cerebro), avisos=len(avisos)) as pc:
            try:
                kw_img = {}
                if getattr(cerebro, "ve_imagens", False):
                    # 16/12 (onda 5): o crítico adversarial vê 3 a 6 quadros-chave reais (miniaturas da análise) do filme proposto
                    imgs = imagens_do_critico(edl, catalogo, analises, ler_quadro, direcao)
                    if imgs:
                        kw_img["imagens"] = imgs
                        pc.anotar(quadros=len(imgs))
                with rel.medir("critico"):
                    revisada, u2 = cerebro.criticar(sistema=sistema, catalogo_txt=cat_txt, direcao=direcao, pedido_txt=pedido_txt,
                                                    esquema=esquema, problemas=avisos, **kw_img)
            except Exception as e:  # noqa: BLE001
                from motor.cerebro.sessao import AguardandoDiretor
                pago = getattr(e, "uso_pago", None)             # revisão de 09/12: chamada cobrada antes da falha entra no livro
                if isinstance(pago, dict):
                    usos.append(dict(pago, chamada="critico"))
                    pc.modelo = pc.modelo or _modelo_do_uso(pago)
                    if ao_usar:
                        ao_usar(usos[-1], len(usos) - 1)
                        e.uso_no_livro = True              # 21/12: quem pega a exceção lá em cima não registra de novo
                so_ancora = edl is None and bool(problemas) and all(str(x).startswith("âncora: ") for x in problemas)
                if isinstance(e, AguardandoDiretor) or (edl is None and not so_ancora):
                    raise                                      # sem direção que resolva, o crítico era a única saída
                # 16/12 (bateria da onda 4): direção que só não resolveu por âncora segue para o último recurso abaixo
                # (grafismos na posição padrão + aviso), igual a quando o crítico responde e também não ancora
                # 09/12: o crítico é a segunda olhada, não o filme. Se ele não responde, a direção que já resolveu segue
                # (antes a falha dele derrubava a direção inteira, já paga, e o projeto parava)
                pc.anotar(resultado="não rodou")
                pc.achou(f"O crítico não respondeu; segue a direção do diretor | {type(e).__name__}: {str(e)[:300]}")
                revisada, u2 = direcao, None
            revisada = proteger(revisada, correcao)
            if u2 is not None:
                usos.append(dict(u2, chamada="critico"))
                pc.modelo = pc.modelo or _modelo_do_uso(u2)
                if ao_usar:
                    ao_usar(usos[-1], len(usos) - 1)
            if u2 is None:
                pass
            elif revisada != direcao and not validar.erros("direcao", revisada):
                pc.anotar(resultado="mudou a direção")
                pc.achou(f"Mexeu na direção ({len(avisos)} ponto{'s' if len(avisos) != 1 else ''} para olhar)")
            else:
                pc.anotar(resultado="sem mudança")
                pc.achou(f"Manteve a direção ({len(avisos)} ponto{'s' if len(avisos) != 1 else ''} conferido{'s' if len(avisos) != 1 else ''})"
                         if avisos else "Manteve a direção")
        if u2 is None:
            critica = "não rodou (o crítico não respondeu)"
        elif revisada != direcao and not validar.erros("direcao", revisada):
            edl2, prob2 = tentar(revisada)
            if edl2 is not None:
                direcao, edl, problemas, critica = revisada, edl2, [], "aplicada"
            else:
                critica = "descartada (não resolveu: " + "; ".join(prob2[:3]) + ")"
                if prob2 and all(str(x).startswith("âncora: ") for x in prob2):
                    rev_so_ancora = revisada
        else:
            critica = "sem mudança"
    if edl is None and problemas and all(str(x).startswith("âncora: ") for x in problemas):
        # 16/12 (fechamento da onda 4): a direção (já paga) que o crítico não conseguiu ancorar não morre: resolve com os
        # grafismos sem âncora na posição padrão e o aviso diz quantos (a conferência e o dono veem). Erro de outro tipo segue erro.
        if rev_so_ancora is not None:          # a revisão do crítico (que mexeu no resto) vale mais que a direção de antes dela
            direcao = rev_so_ancora
        edl, problemas2 = tentar(direcao, exigir=False)
        if edl is not None:
            aviso = f"direção sem âncora em {len(problemas)} grafismo(s) mesmo depois do crítico: ficaram na posição padrão do bloco"
            edl.setdefault("origem", {}).setdefault("avisos", []).append(aviso)
            critica = critica + " | " + aviso
        else:
            problemas = problemas2
    if edl is None:
        raise ErroDefinitivo("a direção não resolveu: " + "; ".join(problemas[:6]))
    sobra = pend(direcao, edl)
    if sobra:
        # 16/12 (onda 5): o que o crítico não conseguiu variar ou trocar segue como aviso (a conferência e o dono veem); a
        # memória nunca prende o filme num laço sem saída
        av = edl.setdefault("origem", {}).setdefault("avisos", [])
        av.extend(x for x in sobra if x not in av)
    if not juri:
        juri = [{"notas": notas_do_juri(direcao, edl, problemas, pedido=pedido, proib=proib, pendencias=sobra), "por": "código",
                 "avisos": len(edl["origem"].get("avisos") or []), "diretor": 1, "conceito": direcao.get("conceito"),
                 "resolveu": True, "escolhido": True}]
    validar.validar("edl", edl)
    return {"direcao": direcao, "edl": edl, "usos": usos, "prompt_tokens": prompt_tokens, "direcao_tokens": orcamento.tokens_json(direcao),
            "avisos": edl["origem"]["avisos"], "critica": critica, "juri": juri, "memoria": proib, "tempos": rel.dados()}


def _historico(arm, ctx) -> list:
    """16/12 (onda 5): os últimos filmes guardados de outros projetos, para a memória contra repetição (nunca levanta)."""
    try:
        return MEM.carregar(arm, ctx.con, ctx.projeto)
    except Exception:  # noqa: BLE001
        return []


def _ler_quadro(arm):
    """16/12 (onda 5): lê a miniatura de um quadro-chave da análise (o crítico vê o filme proposto)."""
    def ler(chave: str) -> bytes | None:
        try:
            return arm.caminho(chave).read_bytes()
        except Exception:  # noqa: BLE001
            return None
    return ler


def _acervo_txt(ctx) -> str | None:
    """16/12 (onda 5): o acervo por tipo da biblioteca (motor/biblioteca.texto_para_diretor), curto, para a caixa de ferramentas."""
    try:
        from motor import biblioteca
        return biblioteca.texto_para_diretor(ctx.cfg, max_por_tipo=8)
    except Exception:  # noqa: BLE001 - sem biblioteca, a caixa vai sem o acervo (as trilhas já estão no catálogo)
        return None


def _acervo_nav(ctx) -> dict | None:
    """16/12 (onda 8): o acervo do servidor em fichas navegáveis (motor/biblioteca.acervo_navegavel). None se a biblioteca não
    abre: a direção segue sem o bloco do acervo e sem a escolha por família (o padrão da linguagem, como antes)."""
    try:
        from motor import biblioteca
        return biblioteca.acervo_navegavel(ctx.cfg)
    except Exception:  # noqa: BLE001
        return None


def _buscador_broll(arm, ctx, pedido: dict | None = None, correcao: dict | None = None):
    """16/12 (onda 8): `buscar(frases) -> {frase: [achados]}` para o apoio por frase, ou None sem o modelo de busca por imagem
    nesta máquina (o prompt nem oferece `busca`). Fecho da onda 8: é o buscador de etapas/broll_frase, que aplica a nota
    mínima medida também à frase que a etapa do catálogo já buscou (projetos/<p>/broll.json guarda achado a partir de 0,02).
    EDITOR_BROLL=0 desliga o apoio por frase no ar sem novo deploy (broll_busca.motor). Nunca levanta aqui; erro na busca
    levanta para quem chama (que tira o item e avisa)."""
    try:
        from motor.etapas import broll_frase as BF
        # 22/12: com o apoio de fora do projeto junto (None quando desligado, sem o modelo ou proibido pelo dono)
        return BF.buscador(arm, ctx, fora=BF.apoio_de_fora(arm, ctx, pedido=pedido, recado=_recado_do_ajuste(correcao)))
    except Exception:  # noqa: BLE001
        return None


def _dirigir(cerebro, loja, catalogo, cat_txt, pedido, analises, arm, ctx, correcao, ao_usar=None, nome_projeto=None):
    t0 = time.monotonic()
    nav = _acervo_nav(ctx)
    pre = _preparo_do_projeto(arm, ctx.projeto, analises)          # 17/12: energia e movimento lidos uma vez por projeto
    insumos = dict(trilhas=armazem_b.trilhas(ctx.cfg), energias=pre["energias"], movimentos=pre["movimentos"],
                   ouvinte=ouvinte(arm, analises), marca_existe=marca_existe(arm), ouvido=audio_vales.ouvido(arm, ctx.cfg),
                   historico=_historico(arm, ctx), ler_quadro=_ler_quadro(arm),
                   acervo_txt=None if nav is not None else _acervo_txt(ctx), acervo=nav,
                   buscar_broll=_buscador_broll(arm, ctx, pedido, correcao))
    t_ins = time.monotonic() - t0
    r = dirigir_e_resolver(cerebro=cerebro, loja=loja, catalogo=catalogo, catalogo_txt=cat_txt, pedido=pedido, analises=analises,
                           correcao=correcao, cfg=ctx.cfg, ao_usar=ao_usar, nome_projeto=nome_projeto, **insumos)
    r.setdefault("tempos", {})["insumos"] = round(t_ins, 2)
    t_ap = time.monotonic()
    if _materializar_apoio(insumos["buscar_broll"], arm, r["direcao"], r["edl"]):          # 22/12: só o que ficou no filme é baixado
        r["avisos"] = r["edl"]["origem"]["avisos"]
    r["tempos"]["apoio_externo"] = round(time.monotonic() - t_ap, 2)
    return r


def _recado_do_ajuste(correcao: dict | None) -> str:
    """O texto que o dono escreveu nos ajustes («não use imagem de banco» vale para o apoio de fora)."""
    c = correcao or {}
    return " . ".join(str(x) for x in [None if c.get("corrigir_qa") else c.get("reprovacao"), *[(i or {}).get("texto") for i in c.get("pedidos") or [] if isinstance(i, dict)]] if x)


def _materializar_apoio(buscar, arm, direcao: dict, edl: dict) -> list[str]:
    """22/12: baixa o apoio de fora do filme escolhido. O que não vier sai do EDL e da direção com aviso (broll_frase)."""
    import validar
    from motor.etapas import broll_frase as BF
    avisos = BF.materializar_apoio(getattr(buscar, "fora", None), direcao, edl)
    if avisos:
        passos.achou("; ".join(avisos)[:300])
        validar.validar("edl", edl)
    return avisos


# 17/12 (frente de tempo): o que não muda entre direções do mesmo projeto fica na memória do processo. A chave é a lista das
# análises com o tamanho de cada arquivo (análise refeita muda o tamanho e invalida); vale por PREPARO_TTL_S.
PREPARO_TTL_S = 1800
_PREPARO: dict = {}


def _assinatura_analises(arm, projeto: str, chaves: list[str]) -> tuple | None:
    """(raiz, projeto, ((chave, tamanho/mtime), ...)) ou None quando algum arquivo não deu assinatura (aí não há cache: ler
    de novo é o seguro). R2: tamanho (o mesmo critério do cache de disco do provedor); disco local: tamanho e mtime."""
    out = []
    prov = getattr(arm, "provedor", None)
    for k in sorted(chaves):
        try:
            if prov is not None and getattr(prov, "s3", None) is not None:
                tam = (int(prov.tamanho(k)),)
            else:
                try:
                    st = arm.caminho(k).stat()
                    tam = (int(st.st_size), int(st.st_mtime_ns))
                except FileNotFoundError:           # disco local: ausente é resposta certa (o leitor também não acha)
                    tam = ("ausente",)
        except Exception:  # noqa: BLE001 - sem assinatura não há cache
            return None
        out.append((k, tam))
    return (str(getattr(arm, "raiz", id(arm))), projeto, tuple(out))


def ler_analises(arm, projeto: str) -> dict:
    """{arquivo_id: análise} do projeto, do cache do processo quando as análises não mudaram (mesma lista, mesmos tamanhos)."""
    chaves = [k for k in arm.listar(f"derivados/{projeto}/") if k.endswith("/analise.json")]
    assin = _assinatura_analises(arm, projeto, chaves)
    ent = _PREPARO.get(("analises", assin)) if assin is not None else None
    if ent and time.monotonic() - ent["t"] < PREPARO_TTL_S:
        import copy
        return copy.deepcopy(ent["v"])          # quem chama pode anotar na análise: o cache fica intacto
    analises = {}
    for k in chaves:
        a = arm.ler_json(k)
        analises[a["arquivo"]["id"]] = a
    import copy
    if assin is not None:
        _guardar_preparo(("analises", assin), copy.deepcopy(analises))
    return analises


def _guardar_preparo(chave, valor) -> None:
    try:
        if len(_PREPARO) > 16:                # poucos projetos ao mesmo tempo: o mais velho sai
            del _PREPARO[min(_PREPARO, key=lambda k: _PREPARO[k]["t"])]
    except (KeyError, ValueError, RuntimeError):  # outra thread mexeu junto: só não poda desta vez
        pass
    _PREPARO[chave] = {"t": time.monotonic(), "v": valor}


def _preparo_do_projeto(arm, projeto: str, analises: dict) -> dict:
    """energias (séries .npy) e movimentos (JSON) do projeto, lidos uma vez e reusados nas direções seguintes.
    Revisão 17/12: a chave leva o TAMANHO de cada arquivo de sinal (análise refeita regrava a série no mesmo caminho: só o
    nome não invalidava) e quem recebe ganha uma cópia (o resolvedor nunca altera o que fica guardado)."""
    import copy
    chaves = sorted({c for a in analises.values() for c in (((a.get("sinais") or {}).get("energia") or {}).get("chave"),
                                                           ((a.get("sinais") or {}).get("movimento") or {}).get("chave")) if c})
    assin = _assinatura_analises(arm, projeto, chaves)
    k = ("preparo", tuple(sorted(analises)), assin)
    ent = _PREPARO.get(k) if assin is not None else None
    if ent and time.monotonic() - ent["t"] < PREPARO_TTL_S:
        return copy.deepcopy(ent["v"])
    v = {"energias": _energias(arm, analises), "movimentos": _movimentos(arm, analises)}
    if assin is not None:
        _guardar_preparo(k, copy.deepcopy(v))
    return v


def mudanca_direta(con, projeto: str) -> bool:
    """23/12: a correção que está rodando é de uma mudança que o dono fez na tela (`pipeline.mudanca_viva`)?"""
    from motor import pipeline
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
    return pipeline.mudanca_viva(json.loads((r["dados"] if r else None) or "{}")) is not None


def escuta_as_cegas_que_falta(ctx, arm, p: str) -> int:
    """22/12: palavra em que os dois ouvidos discordam só sobe para texto de tela com a segunda escuta às cegas igual
    (`etapas/texto_dito.py`). O passo do catálogo já faz essa escuta; o projeto analisado antes disto, que volta à direção sem passar
    pelo catálogo, ganha aqui (trechos de segundos, uma vez por projeto, no livro de gastos em «ouvido»). Só nos caminhos que
    dirigem: a troca de música e o conserto da entrega prometem não chamar o cérebro e ficam com o que a análise já tem. Nunca
    derruba a direção: sem a escuta a palavra disputada fica fora da tela, como manda a régua. -> chamadas feitas."""
    try:
        from motor.etapas import ouvido_cerebro as _OC
        return int(_OC.cegas_que_faltam(arm, p, ler_analises(arm, p), ctx.cfg) or 0)
    except Exception as e:  # noqa: BLE001
        log.warning("escuta às cegas antes da direção não rodou: %s: %s", type(e).__name__, str(e)[:160])
        return 0


@etapa("direcao")
def rodar(ctx) -> dict:
    from motor.provedores import provedor
    t_etapa = time.monotonic()
    arm = armazem_b.Armazem(ctx)
    p = ctx.projeto
    try:
        catalogo = arm.ler_json(f"projetos/{p}/catalogo.json")
        cat_txt = arm.caminho(f"projetos/{p}/catalogo.txt").read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise ErroDefinitivo("catálogo ainda não foi montado") from e
    pedido = arm.pedido(p) or {"versao": "1", "projeto": p, "texto": ""}
    entrada = ctx.job.get("entrada") or {}
    # 21/12 (prova 17): volta_final entra na correção (antes ficava de fora e a volta final grátis caía no teto do diretor pago)
    correcao = {k: entrada[k] for k in ("corrigir_qa", "reprovacao", "versao_anterior", "trocar_trilha", "t_player", "repetiu",
                                         "volta_final", "consertar_entregue", "reencaixar", "rodada") if k in entrada} or None
    indice = arm.ler_json(f"projetos/{p}/direcoes.json", padrao={"por_entrada": {}, "ultima": 0})
    indice["ultima"] = max(int(indice.get("ultima", 0)), maior_versao(ctx.con, p))   # 29/11: nunca reaproveita o número de uma versão que existe
    chave = _hash(orcamento.estimar_tokens(cat_txt), armazem_b_hash(cat_txt), pedido, correcao)
    if entrada.get("direcao_manual"):
        chave = _hash(chave, entrada.get("nonce") or "")      # cada envio manual é único: nunca devolve a versão de um envio antigo
    if (correcao or {}).get("corrigir_qa"):
        from motor.etapas import conserto_local as _CL0
        from motor.etapas import resolvedor as _RES
        chave = _hash(chave, _RES.ENCAIXE, _CL0.REGUA_CONSERTO)   # 22/12: o mesmo pedido, com a régua nova, não devolve o conserto de antes
    feito = indice["por_entrada"].get(chave)
    if feito and arm.existe(f"saidas/{p}/{feito}/edl.json"):
        return {"versao": feito, "reaproveitada": True, "cerebro": "sem_cerebro" if (correcao or {}).get("trocar_trilha") else ctx.cfg.cerebro}
    # 15/12 (releitura, itens 1 e 3): a lista viva dos pedidos do projeto vai em toda rodada (correção automática, conserto
    # rápido, pedido novo). 15/12 (revisão da onda 2): lida ANTES de qualquer caminho que resolve, para o formato da peça e
    # o perfil de marca valerem também na troca de música e no ajuste direto. A chave já foi calculada com o pedido original.
    vivos = pedidos_vivos(ctx.con, p)
    nome = nome_do_projeto(ctx.con, p)
    pedido_res = pedido_para_resolver(pedido, vivos, (correcao or {}).get("reprovacao"))
    parar_sem_logo(pedido_res, nome, marca_existe(arm))     # decisão do dono (15/12): peça de cliente sem vetor não monta
    if correcao and correcao.get("trocar_trilha"):          # onda 3 (D25): troca só a música, sem chamar o cérebro
        return _trocar_trilha(ctx, arm, indice, chave, correcao, catalogo=catalogo, pedido=pedido_res, nome_projeto=nome)
    if correcao and correcao.get("consertar_entregue"):     # 22/12: régua nova depois da entrega; nunca chama o diretor
        return consertar_entregue(ctx, arm, indice, chave, {**correcao, "pedidos": vivos})
    pedido_da_equipe = bool((correcao or {}).get("reencaixar"))      # 23/12: a mesma direção com as regras de hoje; nunca gasta
    if correcao is not None and mudanca_direta(ctx.con, p):
        correcao["mudanca"] = True                          # 23/12: o que o dono mudou na tela promete não gastar com direção nem trocar imagem
    elif not pedido_da_equipe:
        escuta_as_cegas_que_falta(ctx, arm, p)              # depois dos dois caminhos de cima, que prometem não gastar com o cérebro
    edl_ant = None
    if correcao and correcao.get("versao_anterior"):
        n_ant = int(str(correcao["versao_anterior"]).lstrip("v") or 0)
        try:
            correcao["direcao_anterior"] = arm.ler_json(f"projetos/{p}/direcao_{n_ant}.json")
        except FileNotFoundError:
            pass
        try:                                     # 09/12: o EDL montado da versão anterior (linha do tempo do player, ajustes de música)
            edl_ant = arm.ler_json(f"saidas/{p}/v{n_ant}/edl.json")
        except (FileNotFoundError, ValueError):
            edl_ant = None
        if correcao.get("t_player") is not None and correcao.get("reprovacao"):
            # o ponto em texto (m:ss e o que está ali) para o diretor, caso o ajuste não seja direto; a chave já foi calculada
            correcao["ponto_player"] = ponto_do_player(correcao, edl_ant, catalogo)
    # o pedido do dono é lido (classe e itens) antes de dirigir (a lista viva já foi lida acima)
    if correcao is not None:
        if vivos:
            correcao["pedidos"] = vivos
        if correcao.get("reprovacao"):
            try:                                 # 15/12 (revisão): com quantas músicas a biblioteca tem (uma só: trocar não é possível)
                n_trilhas = len(armazem_b.trilhas(ctx.cfg))
            except Exception:  # noqa: BLE001 - sem a biblioteca, o item de música fica como possível
                n_trilhas = None
            correcao["leitura"] = PED.sem_telas(PED.ler(correcao["reprovacao"], t_player=correcao.get("t_player"), n_trilhas=n_trilhas))
        correcao["musica_anterior"] = musica_do_filme(correcao, edl_ant)
    classe = (leitura_do_ajuste(correcao) or {}).get("classe")
    if edl_ant is not None and classe != "recriacao":       # 23/12: correção de filme de antes não troca a abertura nem a piada dele
        correcao["cena_hoje"] = cena_de_hoje(edl_ant)
        correcao["fala_do_filme"] = FL.do_filme(edl_ant)
    reencaixada = None                                        # 22/12: a direção já paga, encaixada de novo com a régua de hoje
    if pedido_da_equipe:
        reencaixada = _reencaixar(ctx, arm, correcao, catalogo=catalogo, cat_txt=cat_txt, pedido=pedido_res, edl_ant=edl_ant, nome_projeto=nome)
        if reencaixada is None:
            return sem_versao(ctx, p, correcao, "encaixar de novo a direção desta versão não deu num filme melhor", DirecaoGuardada.nome)
    elif correcao and correcao.get("corrigir_qa") and correcao.get("versao_anterior"):
        # 17/12 (onda 12): só imagem, legenda, cor ou som de fundo barraram: nenhuma volta troca a lista de voz (o conserto local
        # age sem diretor; se o diretor for inevitável, ele recebe a fala travada). Lida do relatório completo da versão.
        if fala_travada_da_correcao(arm, p, correcao):
            correcao["fala_travada"] = True
        protegida = _direcao_protegida(arm, p, correcao["versao_anterior"])
        if not protegida and not correcao.get("volta_final"):
            reencaixada = _reencaixar(ctx, arm, correcao, catalogo=catalogo, cat_txt=cat_txt, pedido=pedido_res, edl_ant=edl_ant, nome_projeto=nome)
        feito_local = None if reencaixada else _conserto_local(ctx, arm, indice, chave, correcao, teto=MAX_CONSERTOS_MANUAL if protegida else MAX_CONSERTOS_SEGUIDOS)
        if feito_local is not None:                                           # 28/11: só o ponto que falhou, sem refazer a direção
            return feito_local
        if correcao.get("volta_final"):
            # 18/12 (prova 9): a volta final é só o conserto grátis (tira o item que não cabe, conserta imagem); nunca o diretor pago
            return sem_versao(ctx, p, correcao, "a volta final do conserto não achou o que consertar sozinho", "conserto_local")
        if protegida and not reencaixada:
            raise ErroDefinitivo("o conserto local não achou mais o que consertar sozinho; o corte escrito à mão foi preservado "
                                 "(não chamo o diretor para não trocar o filme): a versão fica segurada para olhar")
        repetido = "" if reencaixada else diretor_repetiria(arm, p, correcao)
        if repetido:
            # 17/12 (onda 10, frente C; regra do dono: "não ter essas repetições"): o diretor pago já fez a tentativa anterior e ela
            # voltou a barrar no MESMO ponto, e o conserto local não tem saída nova. Outra direção paga seria a mesma tentativa
            # (p_03f1398673: v27 devolveu o trecho da v26). Nada monta; o pipeline para e pergunta ao dono numa frase.
            # 30/12 (comunicado real): parava aqui e perguntava «tiro esse trecho?» sem passar pela volta final grátis, que faz isso sozinha
            r = sem_versao(ctx, p, correcao, f"o diretor já tentou {repetido} e voltou no mesmo ponto; repetir daria o mesmo filme", "conserto_local")
            r["teto"], r["repetiu_ponto"] = True, True
            r["corrigir_qa"] = correcao.get("corrigir_qa")
            return r
        from motor import pipeline as _PL
        teto = None if reencaixada else _PL.teto_do_filme(ctx.cfg, ctx.con, p)
        if teto:
            # 19/12 (prova 12, teto por filme): nada de diretor pago a mais; o pipeline troca pela volta final grátis ou para
            r = sem_versao(ctx, p, correcao, teto, "conserto_local")
            r["teto"] = True
            r["corrigir_qa"] = correcao.get("corrigir_qa")
            return r
    if (ctx.job.get("entrada") or {}).get("direcao_manual"):
        return _direcao_manual(ctx, arm, indice, chave, catalogo, pedido_res, ctx.job["entrada"], nome_projeto=nome)
    from motor.cerebro import edl_fixo
    if ctx.cfg.cerebro == "fixture" and edl_fixo.ativo():
        return _dirigir_com_edl_fixo(ctx, arm, indice, chave, correcao)
    loja = Loja()
    t_leitura = time.monotonic()
    analises = ler_analises(arm, p)                        # 17/12: do cache do processo quando nada mudou
    t_leitura = time.monotonic() - t_leitura
    if reencaixada is None:
        ctx.progresso(0.1, "Direção: o diretor está lendo o catálogo.")
    cerebro = provedor("cerebro", ctx.cfg) if reencaixada is None else DirecaoGuardada({})
    from motor.cerebro.sessao import AguardandoDiretor
    from motor.cerebro import gastos
    n = int(indice.get("ultima", 0)) + 1
    v = f"v{n}"

    usos_leitor: list = []      # 09/12: a leitura do ajuste direto que caiu no diretor vem antes no uso_<n>.json (refs #0..)

    def ao_usar(u, i):   # cada chamada vai ao livro logo depois de feita (mesma linha e mesma ref de antes): o custo aparece no passo
        i += len(usos_leitor)                          # a leitura do ajuste direto ocupa as primeiras posições do uso_<n>.json
        gastos.registrar(ctx.cfg, "critico" if u.get("chamada") == "critico" else "direcao", u, projeto=p, versao=v, ref=f"projetos/{p}/uso_{n}.json#{i}")
    if correcao and correcao.get("reprovacao") and not correcao.get("corrigir_qa") and classe != "recriacao":
        # 09/12: ajuste simples do dono vai direto na direção anterior, sem o diretor (motor/etapas/ajuste_direto.py)
        # 15/12: recriação nunca vai por aqui (o ajuste direto parte da direção anterior inteira)
        feito, usos_leitor = _ajuste_direto(ctx, arm, indice, chave, correcao, catalogo=catalogo, pedido=pedido_res, analises=analises,
                                            loja=loja, cerebro=cerebro, n=n, v=v, edl_ant=edl_ant, nome_projeto=nome)
        if feito is not None:
            return feito
    nomes_cer = {"gemini": "Gemini", "anthropic": "Claude"}

    def _trocar(de, para, e):
        msg = f"O {nomes_cer.get(de.nome, de.nome)} não respondeu; o {nomes_cer.get(para.nome, para.nome)} assume a direção."
        tecnico = f"{passos.causa(e) or type(e).__name__}: {str(e)[:400]}"
        passos.achou(msg + " | " + tecnico)
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem=msg, dados={"detalhe": tecnico})

    def _perdido(uso, marca):                  # 21/12: a direção paga que se perdeu também entra no livro
        gastos.registrar(ctx.cfg, "direcao", uso, projeto=p, versao=v, ref=f"projetos/{p}/uso_{n}.json#{marca}")
    try:
        r, cerebro = (reencaixada, cerebro) if reencaixada is not None else com_reserva(cerebro, ctx.cfg, lambda c: _dirigir(c, loja, catalogo, cat_txt, pedido_res, analises, arm, ctx, correcao,
                                                                      ao_usar=ao_usar, nome_projeto=nome),
                                 ao_trocar=_trocar, ao_perder=_perdido)
    except AguardandoDiretor as e:
        raise ErroDefinitivo(str(e)) from e
    if reencaixada is None and edl_ant is not None and classe != "recriacao":
        # 09/12: volume (ou ausência) da música pedido antes continua, a não ser que o pedido novo fale de música.
        # 15/12: recriação não herda nada da versão recusada.
        from motor.etapas import ajuste_direto
        ajuste_direto.herdar(r["edl"], edl_ant, (correcao or {}).get("reprovacao"))
    aplicar_restricoes(r["edl"], vivos, r["direcao"])
    if correcao and correcao.get("corrigir_qa"):
        # 15/12 (releitura, item 3; "marcos 71" v8 -> v9 devolveu o @ que o dono tirou): a correção automática não desfaz pedido atendido
        desf = PED.desfeitos(vivos, r["edl"])
        if desf:
            return sem_versao(ctx, p, correcao, "a correção automática desfaria o que você pediu (" + ", ".join(
                str(i.get("texto")) for i in desf[:3]) + ")", cerebro.nome)
    r["edl"].setdefault("origem", {})["entradas"] = marca_das_entradas(pedido, loja, cat_txt)
    if correcao and correcao.get("corrigir_qa") and edl_ant is not None:
        from motor.etapas import conserto_local as _CL
        if reencaixada is None:                                # no encaixe da mesma direção, já foi feito antes do aceite
            _herdar_fala_da_linhagem(arm, p, r["edl"], edl_ant, correcao, ctx.cfg)
        if reencaixada is None and correcao.get("fala_travada") and _CL.sequencia_de_falas(r["edl"]) != _CL.sequencia_de_falas(edl_ant):
            return sem_versao(ctx, p, correcao, "a direção nova trocaria a fala, e o que barrou era só imagem, legenda, cor ou som de "
                              "fundo (a fala já resolvida fica)", cerebro.nome)
    if reencaixada is None and edl_ant is not None and igual_ao_anterior(r["edl"], edl_ant, r["direcao"], (correcao or {}).get("direcao_anterior")):
        # 15/12 (releitura, item 1; comunicado da loja de motos, v5 = v4): versão igual à anterior não monta
        return sem_versao(ctx, p, correcao, f"a direção nova saiu igual à {str(correcao.get('versao_anterior')).upper()}", cerebro.nome)
    if edl_ant is not None and correcao and correcao.get("reprovacao") and not correcao.get("corrigir_qa"):
        # 15/12 (revisão da onda 1; diagnóstico: "item pedido sem mudança não monta"): o filme pode não ser igual e ainda assim
        # deixar o pedido de fora (outro conceito com o mesmo gancho e a fala a 1,1x). O que tem campo no EDL (música fora,
        # volume) é aplicado aqui sem diretor; item conferível que continua sem atender não monta e volta ao dono com o porquê.
        faltam = atender_o_que_da(r["edl"], leitura_do_ajuste(correcao) or {}, edl_ant)
        if faltam:
            return sem_versao(ctx, p, correcao, "o diretor não fez o que você pediu (" + ", ".join(str(i.get("texto")) for i in faltam[:3])
                              + ")", cerebro.nome)
    n, v = antes_de_gravar(ctx, arm, p, n)          # 10/12: parada a pedido não grava; número tomado por outro caminho troca
    r["edl"]["origem"].update({"versao": v, "cerebro": cerebro.nome, "critica": r["critica"]})
    marcar_pedido(r["edl"]["origem"], correcao)
    if reencaixada is not None:
        _herdar_do_encaixe(r["edl"], edl_ant)
    elif correcao and correcao.get("corrigir_qa") and edl_ant is not None:
        # 16/12 (onda 7, fecho; revisão: "a memória só sobrevive em cadeia de conserto_local"): a memória de tentativa atravessa
        # o diretor pago, com o passo dele anotado nos alvos que barravam (conserto_local.herdar_memoria). Se ele devolver o mesmo
        # trecho, a próxima volta fica sem estratégia e o pipeline para e pergunta ao dono em vez de pagar outra direção.
        from motor.etapas import conserto_local
        try:
            qa_ant = arm.ler_json(f"saidas/{p}/{correcao['versao_anterior']}/qa.json")
        except (FileNotFoundError, ValueError, KeyError):
            qa_ant = correcao.get("corrigir_qa")
        conserto_local.herdar_memoria(r["edl"], edl_ant, qa_ant if isinstance(qa_ant, dict) else None)
        # 16/12 (fecho da onda 9): a regra fixa do dono (apoio com conversa entra mudo) atravessa o diretor pelo TRECHO DA FONTE
        # medido na tentativa anterior (o portão grava portao.json; a conferência, qa.json): a direção nova renumera os planos e o
        # conserto que cedeu a volta devolveu o EDL sem o mudo
        rel_fixa = qa_ant if isinstance(qa_ant, dict) else None
        if not any(c.get("id") in conserto_local.REGRAS_FIXAS for c in (rel_fixa or {}).get("checagens") or [] if isinstance(c, dict)):
            try:
                rel_fixa = arm.ler_json(f"saidas/{p}/{correcao['versao_anterior']}/portao.json")
            except (FileNotFoundError, ValueError, KeyError):
                rel_fixa = correcao.get("corrigir_qa") if isinstance(correcao.get("corrigir_qa"), dict) else rel_fixa
        notas_fixa = conserto_local.regra_fixa_no_edl(r["edl"], rel_fixa)
        if notas_fixa:
            r["edl"]["origem"]["regra_fixa"] = notas_fixa
    if usos_leitor:
        r["usos"] = usos_leitor + r["usos"]
    tempos = dict(r.get("tempos") or {}, leitura_analises=round(t_leitura, 2), etapa=round(time.monotonic() - t_etapa, 2))
    r["edl"]["origem"]["tempos_direcao"] = tempos     # 17/12: onde foi cada minuto da direção (medida de tempo da onda 11)
    DPED.marcar(r["edl"], pedido_res, r.get("direcao"))     # 19/12 (prova 11): pedido 90 s e filme 61 s não passa calado
    if reencaixada is not None:                       # sem cérebro: o cache e as palavras já revisadas na versão de origem
        _revisar_legenda(ctx, arm, r["edl"], pedido_res, v, cerebro=False, herdar_de=f"saidas/{p}/{correcao['versao_anterior']}/edl.json")
    else:
        _revisar_legenda(ctx, arm, r["edl"], pedido_res, v, cerebro)
    arm.gravar_json(f"projetos/{p}/direcao_{n}.json", r["direcao"])
    passos.emitir_decisao(v, r["direcao"], r["critica"])
    total = orcamento.somar(r["usos"])
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": r["usos"], "total": total, "prompt_tokens_estimados": r["prompt_tokens"],
                                                    "direcao_tokens_estimados": r["direcao_tokens"], "checagens_edl": loja.avaliar_edl(r["edl"]),
                                                    "juri": r.get("juri"), "memoria": r.get("memoria"), "tempos": tempos})
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", r["edl"])
    anotar_trilha(ctx.cfg, p, v, r["edl"])          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    passos.anotar(versao=v, dur=round(float(r["edl"]["duracao"])), falas=len(r["edl"]["voz"]))
    passos.achou(f"{v.upper()} dirigida: {r['edl']['duracao']:.0f} s, {len(r['edl']['voz'])} trechos de fala | crítica {r['critica']}")
    indice["por_entrada"][chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0,
                 mensagem=f"Direção pronta ({r['edl']['duracao']:.0f} s, {len(r['edl']['voz'])} trechos de fala). Custo: US$ {total['custo_usd']:.2f}.",
                 dados={"tokens": total, "avisos": r["avisos"][:5]})
    marcar_pedidos(ctx, p, r["edl"], v)
    return {"versao": v, "duracao": r["edl"]["duracao"], "tokens_saida": total["saida"], "custo_usd": total["custo_usd"], "cerebro": cerebro.nome}


def pedidos_vivos(con, p: str) -> list[dict]:
    """15/12: a lista viva dos pedidos do dono neste projeto (projetos.dados["pedidos"], sem os revogados)."""
    try:
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        return PED.vivos(json.loads((r["dados"] if r else None) or "{}"))
    except Exception:  # noqa: BLE001 - sem a lista, a direção segue como antes (nunca derruba a rodada)
        return []


def aplicar_restricoes(edl: dict, vivos: list[dict], direcao: dict | None = None) -> list[str]:
    """15/12: o que o dono restringiu (sem @, fala natural...) vale em toda versão nova, de qualquer caminho. O que dá para
    reaplicar sem diretor é reaplicado no EDL (e na direção guardada, se vier); a lista vai em origem.restricoes (a conferência
    da memória lê: o @ da creat deixa de ser exigido contra pedido do dono)."""
    rest = [i for p in vivos or [] for i in p.get("itens") or [] if i.get("tipo") == "restricao" and i.get("estado") != "revogado"]
    feitos = PED.reaplicar(edl, rest) if rest else []
    if rest and direcao is not None:
        PED.reaplicar_direcao(direcao, rest)
    ids = PED.restricoes(vivos or [])
    if ids:
        edl.setdefault("origem", {})["restricoes"] = ids
    else:
        (edl.get("origem") or {}).pop("restricoes", None)
    return feitos


def _mexer_dados(con, p: str, mexer) -> None:
    if getattr(con, "in_transaction", False):          # já dentro de uma transação: lê e grava nela
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        d = json.loads((r["dados"] if r else None) or "{}")
        mexer(d)
        con.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), p))
    else:
        banco.atualizar_dados(con, p, mexer)


def marcar_pedidos(ctx, p: str, edl: dict, v: str) -> list[dict]:
    """15/12 (releitura, onda 1): depois da versão nova, cada item vivo da lista do projeto vira atendido ou aberto pelo EDL, e
    a mesa diz o resultado ("2 de 3 itens do seu pedido atendidos; em aberto: ..."). Nunca derruba a direção."""
    res: list = []
    try:
        _mexer_dados(ctx.con, p, lambda d: res.extend(PED.marcar(d, edl, v)))
    except Exception:  # noqa: BLE001 - a lista é conforto: sem ela, a versão segue
        return []
    if res:
        ok = [x for x in res if x["atendido"]]
        aberto = [str(x["texto"]) for x in res if not x["atendido"]]
        msg = f"Pedido conferido na {v.upper()}: {len(ok)} de {len(res)} item(ns) atendido(s)" + (f"; em aberto: {', '.join(aberto[:4])}" if aberto else "") + "."
        try:
            banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, mensagem=msg, dados={"pedido_conferido": res[:20]})
        except Exception:  # noqa: BLE001 - o relato nunca derruba a versão
            pass
    return res


# o que não muda o filme: texto de rastreio da direção (o conceito e os riscos não aparecem na tela)
_SO_TEXTO = ("conceito", "riscos", "alem_do_pedido", "tese_serie", "itens_pedido")   # 17/12: itens_pedido só muda a conferência


def igual_ao_anterior(edl: dict, edl_ant: dict, d_nova: dict | None = None, d_ant: dict | None = None) -> bool:
    """15/12 (releitura, item 1): a versão nova é a anterior de novo? EDL igual fora a origem; ou a mesma direção (fora o texto de
    rastreio) com a mesma música, o mesmo volume, os mesmos ajustes e o mesmo fecho. A segunda conta existe porque a montagem
    acerta o EDL gravado (junta peças de voz): o EDL recém-resolvido de uma direção igual não bate byte a byte com o montado."""
    if not (isinstance(edl, dict) and isinstance(edl_ant, dict)):
        return False
    if {k: x for k, x in edl.items() if k != "origem"} == {k: x for k, x in edl_ant.items() if k != "origem"}:
        return True
    if not (isinstance(d_nova, dict) and isinstance(d_ant, dict)):
        return False
    if {k: x for k, x in d_nova.items() if k not in _SO_TEXTO} != {k: x for k, x in d_ant.items() if k not in _SO_TEXTO}:
        return False

    o, o_ant = edl.get("origem") or {}, edl_ant.get("origem") or {}
    # 15/12 (revisão): o que muda o EDL por fora da direção também conta. As vozes (pedido.json, trocadas pela conversa) estão
    # na origem desde sempre; a marca das entradas (vocabulário, catálogo, pedido) só nas versões novas: conta quando as duas têm
    if o.get("vozes") != o_ant.get("vozes"):
        return False
    if o.get("entradas") and o_ant.get("entradas") and o["entradas"] != o_ant["entradas"]:
        return False

    def marca(e):
        tr = e.get("trilha") or {}
        return (tr.get("chave"), tr.get("ganho_db"), (e.get("origem") or {}).get("ajustes") or {},
                [m.get("props") for m in e.get("motion") or [] if str(m.get("modelo") or "").startswith("fecho")])
    return marca(edl) == marca(edl_ant)


PASSO_VOLUME_DB = 4.0          # 15/12: "música mais baixa/alta" que o diretor não fez vai 4 dB além da versão do pedido


def atender_o_que_da(edl: dict, leitura: dict, edl_ant: dict) -> list[dict]:
    """15/12 (revisão da onda 1): confere cada item possível do pedido no EDL novo, contra a versão do pedido. O que o diretor
    não fez e tem campo no EDL (tirar a música, música mais baixa ou mais alta) é aplicado aqui, no lugar, como o ajuste direto
    faz (origem.ajustes, que as versões seguintes herdam). Devolve os itens que continuam sem atender (vazio = monta).
    Gancho novo só é conferido quando a versão do pedido tinha gancho na tela (sem ele não há com o que comparar)."""
    from motor.etapas import ajuste_direto as AD
    antes = PED.assinatura(edl_ant) or {}
    faltam = []
    for i in (leitura or {}).get("itens") or []:
        if not i.get("possivel", True) or (i.get("id") == "gancho_novo" and not antes.get("gancho")):
            continue
        if PED.atende(i, edl, antes) is not False:
            continue
        cur = AD._ajustes(edl)
        tr = edl.get("trilha") or {}
        if i["id"] == "sem_musica":
            AD.aplicar_no_edl(edl, dict(cur, sem_trilha=True), base=cur)
        elif i["id"] in ("volume_musica_baixo", "volume_musica_alto") and tr.get("chave") and not cur.get("sem_trilha"):
            alvo = float(antes.get("ganho_db") or -14) + (PASSO_VOLUME_DB if i["id"] == "volume_musica_alto" else -PASSO_VOLUME_DB)
            extra = alvo - float(tr.get("ganho_db", -14) or 0)
            AD.aplicar_no_edl(edl, dict(cur, trilha_db=round(float(cur.get("trilha_db") or 0) + extra, 2)), base=cur)
        if PED.atende(i, edl, antes) is False:
            faltam.append(i)
    return faltam


def marca_das_entradas(pedido: dict | None, loja, cat_txt: str) -> str:
    """15/12 (revisão da onda 1): o que muda o EDL por fora da direção (pedido.json: vozes, ambiente, modo, cliente; o
    vocabulário da casa; o catálogo). Vai em origem.entradas; `igual_ao_anterior` compara, para a troca de vozes pela conversa
    ou a palavra nova do vocabulário com a direção igual não virar "Nada montado" falso."""
    try:
        voc = loja.vocabulario() if loja is not None else []
    except Exception:  # noqa: BLE001 - sem ler o vocabulário, a marca fica sem ele (na dúvida, a versão monta)
        voc = None
    return _hash(pedido or {}, voc, armazem_b_hash(cat_txt or ""))


def _interna(ctx, p: str, v) -> bool:
    """16/12 (onda 7, fecho): `v` é tentativa interna do editor (projetos.dados["internas"]): a mesa do dono não leva o número."""
    try:
        from motor import pipeline
        r = ctx.con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        return pipeline.versao_interna(json.loads((r["dados"] if r else None) or "{}"), str(v or ""))
    except Exception:  # noqa: BLE001 - na dúvida, a mensagem sai como sempre (o banco.emitir ainda esconde o número)
        return False


def _rotulo(ctx, p: str, n_ant, prep: str = "a") -> str:
    """"a V8" para versão que o dono vê; "a tentativa anterior" para tentativa interna (16/12, onda 7)."""
    if _interna(ctx, p, f"v{n_ant}"):
        return {"a": "a tentativa anterior", "na": "na tentativa anterior"}.get(prep, "a tentativa anterior")
    return f"{prep} V{n_ant}"


def sem_versao(ctx, p: str, correcao: dict | None, motivo: str, cerebro_nome: str | None) -> dict:
    """15/12: a rodada termina SEM versão (nada monta) e volta ao dono com o porquê. Pedido do dono: a versão anterior volta ao
    estado que tinha antes da reprovação (o dono pode pedir de novo sobre ela). A etapa seguinte é decidida no pipeline."""
    import re
    c = correcao or {}
    v_ant = str(c.get("versao_anterior") or "")
    ent = (getattr(ctx, "job", None) or {}).get("entrada")
    estado_antes = ent.get("estado_antes") if isinstance(ent, dict) else None
    dono = bool(c.get("reprovacao")) and not c.get("corrigir_qa")
    if dono and re.fullmatch(r"v[0-9]{1,3}", v_ant) and estado_antes in ("entregue", "reprovada_qa", "aprovada_qa", "erro"):
        ctx.con.execute("UPDATE versoes SET estado=? WHERE projeto=? AND id=? AND estado='reprovada'", (estado_antes, p, v_ant))
        if estado_antes == "entregue":
            desfazer_reprovacao(ctx.con, p, v_ant, ent.get("desfazer") if isinstance(ent, dict) else None)
    if dono:
        msg = (f"Nada montado: {motivo}. A {v_ant.upper()} continua como estava. Diga o que mudar (gancho, música, legenda, um "
               "trecho) ou peça «do zero» para um filme novo.")
        est = "entregue" if estado_antes == "entregue" else "reprovado_qa"
    elif _interna(ctx, p, v_ant):
        # 16/12 (onda 7, fecho): a anterior é tentativa interna (tem defeito e não é mostrada): nada de "a V8 fica para você
        # olhar". O pipeline para antes de gastar mais e pergunta ao dono numa frase (pipeline.depois, sem_versao interna).
        msg = f"Nada montado: {motivo}."
        est = "reprovado_qa"
    else:
        msg = f"Nada montado: {motivo}. A {v_ant.upper()} fica para você olhar."
        est = "reprovado_qa"
    passos.achou(msg)
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v_ant or None, progresso=1.0, mensagem=msg,
                 dados={"sem_versao": True, "motivo": motivo})
    return {"versao": None, "sem_versao": True, "de": v_ant or None, "motivo": motivo, "estado_projeto": est, "mensagem": msg,
            "cerebro": cerebro_nome}


def desfazer_reprovacao(con, p: str, v: str, desfazer: dict | None) -> None:
    """15/12 (revisão da onda 1): a reprovação fechou o link do cliente e tirou o filme da página de entregas; a rodada terminou
    sem versão nova, então a versão volta a ser a entregue DE VERDADE: os links que a reprovação fechou reabrem e a entrega volta
    (retirada ainda na fila: cancelada e o estado de antes volta; já feita: o envio entra na fila de novo). Nunca derruba."""
    d = desfazer if isinstance(desfazer, dict) else {}
    try:
        ids = [str(x) for x in d.get("links") or [] if x]
        if ids:
            con.execute(f"UPDATE links_cliente SET revogado=NULL WHERE projeto=? AND versao=? AND id IN ({','.join('?' * len(ids))})",
                        (p, v, *ids))
    except Exception:  # noqa: BLE001 - sem a tabela de links, segue
        pass
    antes = d.get("entrega")
    if not isinstance(antes, dict):
        return
    try:
        cancelou = con.execute("UPDATE jobs SET estado='cancelado', erro='reprovação desfeita (nada montado)', atualizado=? "
                               "WHERE projeto=? AND alvo=? AND etapa='entregas' AND estado='pendente'", (time.time(), p, v)).rowcount

        def mexer(dd):
            e = dd.setdefault("entregas", {}).setdefault(v, {})
            if cancelou:                     # a retirada nem rodou: a página continua como estava
                e.clear()
                e.update(antes)
            else:                            # a retirada já rodou (ou está rodando): o filme sobe de novo
                e.update(estado="pendente", acao="enviar", proxima=None, proxima_ts=None)
        _mexer_dados(con, p, mexer)
        if not cancelou or antes.get("estado") != "no_ar":     # o envio que ia acontecer (ou a volta à página) entra na fila
            banco.enfileirar(con, "entregas", p, v, entrada={"acao": "enviar"}, prioridade=6)
    except Exception:  # noqa: BLE001 - a entrega é conforto: o estado da versão já voltou
        pass


def marcar_pedido(origem: dict, correcao: dict | None) -> None:
    """09/12 ("não sei se o vídeo foi mesmo corrigido"): a versão nova guarda de qual veio e, quando nasce do ajuste pedido
    pelo dono, o texto dele. A tela mostra "V6 responde a: «...»" e compara com a anterior."""
    c = correcao or {}
    if c.get("versao_anterior"):
        origem["de"] = str(c["versao_anterior"])
    if isinstance(c.get("reprovacao"), str) and c["reprovacao"].strip():
        origem["pedido"] = c["reprovacao"].strip()[:500]


def _ajuste_direto(ctx, arm, indice: dict, chave: str, correcao: dict, *, catalogo: dict, pedido: dict, analises: dict, loja: Loja,
                   cerebro, n: int, v: str, edl_ant: dict | None, nome_projeto: str | None = None) -> tuple[dict | None, list]:
    """09/12 (dono: "corrigir demora e não sei se mexe só no que pedi"): o pedido simples vira operações na direção da versão
    anterior, sem diretor nem crítico (motor/etapas/ajuste_direto.py). Devolve (saída da etapa, []) quando fez; (None, usos
    pagos da leitura) quando o diretor assume, em silêncio para o dono: só a linha "Esse ajuste precisa do diretor"."""
    from motor.cerebro import gastos
    from motor.etapas import ajuste_direto as AD
    vale, _ = AD.aplicavel(ctx.cfg, getattr(cerebro, "nome", None))
    d_ant = correcao.get("direcao_anterior")
    if not isinstance(d_ant, dict) or not isinstance(edl_ant, dict):
        return None, []
    # 17/12 (onda 10, frente C): o pedido pontual que a regra fixa lê inteiro vai direto, sem leitor pago e sem a chave do Gemini
    try:
        local = AD.ler_local(correcao["reprovacao"], direcao_ant=d_ant, edl_ant=edl_ant, catalogo=catalogo,
                             t_player=correcao.get("t_player")) if getattr(ctx.cfg, "ajuste_direto", True) else None
    except Exception:  # noqa: BLE001 - a leitura local que quebra só devolve o pedido ao caminho de sempre
        local = None
    if not vale and local is None:
        return None, []
    p = ctx.projeto
    usos: list = []

    def gastou(u):              # a leitura vai ao livro na hora (mesma ref que o uso_<n>.json vai ter: as primeiras chamadas)
        usos.append(u)
        gastos.registrar(ctx.cfg, "direcao", u, projeto=p, versao=v, servico="google", ref=f"projetos/{p}/uso_{n}.json#{len(usos) - 1}")
    ctx.progresso(0.15, "Lendo o pedido de ajuste.")
    try:
        ouv, ouvido, existe = ouvinte(arm, analises), audio_vales.ouvido(arm, ctx.cfg), marca_existe(arm)
        energias, movimentos, trilhas, voc = _energias(arm, analises), _movimentos(arm, analises), armazem_b.trilhas(ctx.cfg), loja.vocabulario()

        def resolver(d):
            return _resolver_uma(d, catalogo=catalogo, analises=analises, loja=loja, pedido=pedido, trilhas=trilhas, energias=energias,
                                 movimentos=movimentos, vocabulario=voc, ouvinte=ouv, marca_existe=existe, ouvido=ouvido,
                                 ferramenta="resolvedor do editor (ajuste direto, sem nova direção)", nome_projeto=nome_projeto,
                                 musica_anterior=musica_do_filme(correcao, edl_ant), cena_hoje=cena_de_hoje(edl_ant), **FL.do_filme(edl_ant))
        consertos = consertos_da_linhagem(arm.ler_json, p, edl_ant)
        kw = dict(pedido=correcao["reprovacao"], direcao_ant=d_ant, edl_ant=edl_ant, catalogo=catalogo, resolver=resolver,
                  t_player=correcao.get("t_player"), versao_ant=str(correcao.get("versao_anterior") or ""), ao_usar=gastou,
                  consertos=consertos, vetor=getattr(existe, "chave_logo", None))
        r = None
        if local is not None:
            try:
                r = AD.tentar(**kw, ler=lambda _p, _r: (local, None))
            except Exception:  # noqa: BLE001 - a leitura local que não fecha passa ao leitor de sempre (quando há); sem ele, ao diretor
                if not vale:
                    raise
        if r is None:
            r = AD.tentar(**kw)
    except Exception as e:  # noqa: BLE001 - NaoDireto ou qualquer falha aqui: o pedido segue para o diretor, nunca se perde
        motivo = e.motivo if isinstance(e, AD.NaoDireto) else f"{type(e).__name__}: {str(e)[:300]}"
        try:
            passos.achou(f"{AD.TEXTO_DIRETOR} | {motivo}")
        except Exception:  # noqa: BLE001 - o relato nunca derruba a queda para o diretor
            pass
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem=AD.TEXTO_DIRETOR, dados={"detalhe": motivo[:400]})
        return None, usos
    edl, origem_ant = r["edl"], (edl_ant.get("origem") or {})
    n, v = antes_de_gravar(ctx, arm, p, n)          # 10/12: parada a pedido não grava; número tomado troca
    edl.setdefault("origem", {}).update({"versao": v, "cerebro": "ajuste_direto", "critica": AD.CRITICA, "direto": True,
                                         "resumo": r["resumo"][:500], "mudancas": r["itens"][:12]})
    if origem_ant.get("manual") or origem_ant.get("cerebro") == "direcao_manual":
        edl["origem"]["manual"] = True             # a linhagem do corte escrito à mão continua protegida do diretor
    if correcao.get("t_player") is not None:
        edl["origem"]["t_player"] = round(float(correcao["t_player"]), 2)
    marcar_pedido(edl["origem"], correcao)
    aplicar_restricoes(edl, correcao.get("pedidos") or [], r["direcao"])        # 15/12: o que o dono restringiu vale aqui também
    _revisar_legenda(ctx, arm, edl, pedido, v)
    total = orcamento.somar(usos) if usos else {"entrada": 0, "saida": 0, "custo_usd": 0.0}
    arm.gravar_json(f"projetos/{p}/direcao_{n}.json", r["direcao"])
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": usos, "total": total, "cerebro": "ajuste_direto",
                                                    "ajuste_direto": {"ops": r["leitura"].get("ops"), "confianca": r["leitura"].get("confianca"),
                                                                      "porque": r["leitura"].get("porque")}})
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", edl)
    anotar_trilha(ctx.cfg, p, v, edl)          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    passos.emitir_decisao(v, r["direcao"], AD.CRITICA)
    linha = AD.linha_do_fio(r["resumo"])
    passos.anotar(versao=v, dur=round(float(edl["duracao"])), falas=len(edl["voz"]))
    passos.achou(linha)
    indice["por_entrada"][chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0, mensagem=linha,
                 dados={"ajuste_direto": r["itens"][:12], "tokens": total})
    marcar_pedidos(ctx, p, edl, v)
    return {"versao": v, "duracao": edl["duracao"], "tokens_saida": total["saida"], "custo_usd": total["custo_usd"],
            "cerebro": "ajuste_direto"}, []


# custo zero: o editor conserta sozinho até 8 vezes seguidas (30/11); depois o diretor assume. 15/12: cada conserto conta nas 2 voltas
# automáticas do pipeline (MAX_CORRECOES_AUTOMATICAS); as 8 só valem somando os "Consertar" que o dono toca
MAX_CONSERTOS_SEGUIDOS = 8
MAX_CONSERTOS_MANUAL = 8      # corte escrito à mão (29/11): só conserto local, quantas vezes precisar; o diretor nunca troca o filme


CEREBROS_SEM_DIRETOR = ("conserto_local", "ajuste_direto", "direcao_manual", "edl_externo", "reencaixe")
# 22/12 (revisão): só o filme que saiu inteiro da direção é encaixado de novo. O encaixe refaz o EDL do zero, e o que o conserto, o
# ajuste do dono, a troca de música ou a produção mexeram direto no EDL (legenda corrigida, grafismo tirado) voltaria atrás
CEREBROS_DA_DIRECAO = ("gemini", "anthropic", "sessao", "fixture")


# ================================================================== 22/12: a direção já paga, encaixada de novo
class DirecaoGuardada:
    """Um «cérebro» que devolve a direção que já existe: o mesmo caminho da direção nova (acervo, música, apoio, resolvedor), sem
    chamar modelo nenhum e sem crítico."""
    nome, critica, ve_imagens = "reencaixe", False, False

    def __init__(self, direcao: dict):
        self.direcao = direcao

    def dirigir(self, **_):
        import copy
        return copy.deepcopy(self.direcao), {"modelo": "nenhum", "entrada": 0, "saida": 0, "custo_usd": 0.0}


def itens_perdidos(edl: dict | None) -> list[str]:
    """Os efeitos do conceito que a direção escreveu e o filme não tem: não entraram, sumiram ou o conserto desistiu deles. O que o editor
    deixou de fora de propósito (`de_proposito`) não é perda: contado como perda, ele impedia o reencaixe grátis do próprio filme."""
    from motor.etapas.qa import pedido_atendido as PA
    from motor.itens_pedido import TIPOS_EFEITO
    return [str(i.get("id")) for i in PA.itens_pedido(edl or {}) if i.get("efeito") in TIPOS_EFEITO and not i.get("de_proposito")
            and (i.get("entrou") is False or i.get("desistido") or PA._efeito_no_edl(edl, i) is None)]


def vale_reencaixar(edl_ant: dict | None, d_ant: dict | None, qa: dict | None, *, pedido_da_equipe: bool = False) -> bool:
    """O filme barrou por ideia que a direção escreveu e o encaixe de antes perdeu? Uma vez por régua (`resolvedor.ENCAIXE`).
    23/12: quando a equipe pede (rota `reencaixar`), basta a régua ser outra e a direção não ser escrita à mão: ela sabe que o que foi
    mexido direto no EDL é refeito."""
    from motor.etapas import conserto_local
    from motor.etapas import resolvedor as RES
    o = (edl_ant or {}).get("origem") or {}
    if not isinstance(d_ant, dict) or not d_ant.get("blocos") or o.get("manual") or o.get("encaixe") == RES.ENCAIXE:
        return False
    if pedido_da_equipe:
        return True
    if str(o.get("cerebro") or "") not in CEREBROS_DA_DIRECAO or o.get("editado_no_lugar") or conserto_local.veio_de_fora(edl_ant):
        return False
    return "pedido_atendido" in conserto_local.checagens_que_barram(qa or {}) and bool(itens_perdidos(edl_ant))


def _reencaixar(ctx, arm, correcao: dict, *, catalogo: dict, cat_txt: str, pedido: dict, edl_ant: dict | None, nome_projeto=None) -> dict | None:
    """p_484280532a v5: a direção de US$ 0,73 trazia a piada e a janela, o encaixe perdeu as duas e o conserto só sabia pôr um texto
    solto. Correção do resolvedor vale também para a direção que já está paga: o filme é encaixado de novo, de graça. Só fica quando
    menos ideias se perdem; senão (ou em qualquer falha) None, e o caminho de sempre assume. -> o mesmo dict de `dirigir_e_resolver`."""
    from motor.etapas import conserto_local as CL
    p, d_ant = ctx.projeto, correcao.get("direcao_anterior")
    try:
        pedido_da_equipe = bool(correcao.get("reencaixar"))
        if not vale_reencaixar(edl_ant, d_ant, _qa_da_versao(arm, p, correcao), pedido_da_equipe=pedido_da_equipe):
            return None
        # 23/12: a abertura e a piada de hoje entram, a não ser que o dono já tenha aprovado um filme deste projeto com as de antes
        livre, do_ant = not _tem_aprovada(ctx.con, p), FL.do_filme(edl_ant)
        if not correcao.get("fala_travada"):                  # o que barrou foi só imagem: a fala do filme de antes fica igual
            do_ant = {"fala": {"fala_hoje": livre or do_ant["fala"]["fala_hoje"]}}
        correcao = {**correcao, "cena_hoje": cena_de_hoje(edl_ant) or livre, "fala_do_filme": do_ant}
        r = _dirigir(DirecaoGuardada(d_ant), Loja(), catalogo, cat_txt, pedido, ler_analises(arm, p), arm, ctx, correcao, nome_projeto=nome_projeto)
        # a fala que o encaixe de antes tirava por estar colada (e que hoje espera o diretor, por causa da janela) sai como saía: esta
        # volta é grátis e não abre outra direção paga
        antes = {(v.get("fonte"), v.get("fala"), v.get("bloco")) for v in edl_ant.get("voz") or []}
        cv = (r["edl"].get("origem") or {}).get("cortes_vale") or {}
        for x in list(cv.get("reprovaveis") or []):
            v = next((q for q in r["edl"]["voz"] if q.get("fala") == x.get("fala") and q.get("fonte") == x.get("fonte")
                      and abs(float(q["s1" if x.get("ponta") == "fim" else "s0"]) - float(x.get("s") or 0)) < 0.06      # a peça acusada
                      and (q.get("fonte"), q.get("fala"), q.get("bloco")) not in antes), None)
            if v is not None and CL.pode_tirar(r["edl"], v, diretor_ja=True)[0]:
                CL.tirar_trecho(r["edl"], v)
                cv["reprovaveis"] = [y for y in cv["reprovaveis"] if y is not x]
        # tudo o que a direção nova herda da linhagem entra AQUI, antes de medir: o filme aceito é o filme que vai ser gravado (sem
        # isto a herança tirava depois a ideia que a mensagem dizia ter entrado)
        from motor.etapas import ajuste_direto
        ajuste_direto.herdar(r["edl"], edl_ant, None)
        aplicar_restricoes(r["edl"], correcao.get("pedidos") or [], r["direcao"])
        _herdar_fala_da_linhagem(arm, p, r["edl"], edl_ant, correcao, ctx.cfg)
        # a regra fixa do dono (apoio com conversa entra mudo) medida nesta versão e na que ela corrigiu
        notas_fixa = _regra_fixa_da_linhagem(arm, p, r["edl"], edl_ant, correcao)
        if notas_fixa:
            r["edl"]["origem"]["regra_fixa"] = notas_fixa
        import validar
        validar.validar("edl", r["edl"])
        eram, sao = itens_perdidos(edl_ant), itens_perdidos(r["edl"])
        nao = _encaixe_desfaz(r, edl_ant, correcao)
    except Exception as e:  # noqa: BLE001 - o encaixe grátis nunca derruba a correção: o conserto de sempre assume
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem="Tentei encaixar de novo a direção que já existe e não deu; sigo com o conserto.",
                     dados={"detalhe": f"{type(e).__name__}: {str(e)[:400]}"})
        return None
    fica = not nao and (set(sao) < set(eram) or (pedido_da_equipe and set(sao) <= set(eram)))      # nenhuma ideia que já estava no filme sai para outra entrar
    por = {str(i.get("id")): i for i in (r["edl"].get("origem") or {}).get("itens_pedido") or [] if isinstance(i, dict)}
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao",
                 mensagem=("A direção que já existe foi encaixada de novo, sem custo" + (f": {len(eram) - len(sao)} ideia(s) que faltavam entraram."
                                                                                         if len(sao) < len(eram) else ", com as regras de hoje.")) if fica
                 else "Encaixar de novo a direção que já existe " + (nao or "não traria as ideias que faltam") + "; sigo com o conserto.",
                 dados={"reencaixe": {"faltavam": eram, "faltam": {k: str((por.get(k) or {}).get("motivo") or (por.get(k) or {}).get("desistido") or "")[:200] for k in sao},
                                      "entraram": [{"id": k, "quando": i.get("quando")} for k, i in por.items() if i.get("entrou") and k not in sao]}})
    return r if fica else None


def _tem_aprovada(con, p: str) -> bool:
    from motor.conversa import acoes
    try:
        return bool(acoes._dados(con, p).get("aprovadas"))
    except Exception:  # noqa: BLE001 - sem saber, o filme fica como era
        return True


def _herdar_fala_da_linhagem(arm, p: str, edl: dict, edl_ant: dict, correcao: dict, cfg) -> None:
    # 17/12 (onda 12, filme 1 v37: a direção nova voltou ao corte em «gestão» que o conserto tinha juntado): as pontas de voz
    # consertadas e os trechos tirados na linhagem valem também na direção nova do mesmo pedido
    from motor.etapas import conserto_local as _CL
    try:
        notas_fala = _CL.herdar_consertos_de_fala(edl, edl_ant, _fontes_da_direcao(arm, edl, cfg), cfg,
                                                  evitar=_CL.pontas_acusadas(_qa_da_versao(arm, p, correcao)))
    except Exception as e:  # noqa: BLE001 - a herança nunca derruba a direção: o portão mede a fala
        notas_fala = [f"os consertos de fala da linhagem não foram reaplicados ({type(e).__name__}: {str(e)[:120]})"]
    if notas_fala:
        edl["origem"]["consertos_de_fala"] = notas_fala[:12]
    if (edl_ant.get("origem") or {}).get("sem_atras"):
        # 22/12 (revisão): o recorte da pessoa reprovado na linhagem vale também na direção nova (senão o título voltava
        # para trás e a conferência reprovava o mesmo recorte: o vai e volta da v7 à v10 da batida de loja)
        edl["origem"]["sem_atras"] = True


def _regra_fixa_da_linhagem(arm, p: str, edl: dict, edl_ant: dict, correcao: dict) -> list[str]:
    from motor.etapas import conserto_local as CL
    notas: list[str] = []
    for ver in (correcao.get("versao_anterior"), ((edl_ant or {}).get("origem") or {}).get("de")):
        for arq in ("portao.json", "qa.json") if ver else ():
            try:
                rel = arm.ler_json(f"saidas/{p}/{ver}/{arq}")
            except Exception:  # noqa: BLE001 - relatório que não existe ou não se lê: a conferência mede de novo
                continue
            notas += [n for n in CL.regra_fixa_no_edl(edl, rel if isinstance(rel, dict) else None) if n not in notas]
    return notas


FALA_QUE_SAI_S = 0.25        # áudio de uma peça que pode faltar no encaixe novo (a ponta andou); mais que isso é palavra


def fala_que_sairia(novo: dict, ant: dict) -> str:
    """O texto da primeira fala do filme de antes que o novo não tem mais, ou que trocou de lugar ("" = estão todas, na ordem). Pelo
    ÁUDIO da fonte (s0 a s1), não pelo nome: a mesma fala pode vir junta à vizinha ou partida em duas. O que a limpeza da fala tirou de propósito
    (`origem.fala_limpa`: resmungo, frase repetida) não é fala perdida."""
    limpos = [(x.get("fonte"), float(x["s0"]), float(x["s1"])) for x in (((novo or {}).get("origem") or {}).get("fala_limpa") or {}).get("tirados") or []]
    pecas = [(v.get("fonte"), float(v["s0"]), float(v["s1"]), float(v["t0"]), float(v["t1"])) for v in (novo or {}).get("voz") or []]
    ult = -1.0
    for v in sorted((ant or {}).get("voz") or [], key=lambda x: float(x.get("t0") or 0)):
        a, b = float(v["s0"]), float(v["s1"])
        toca = sorted((max(a, s0), min(b, s1)) for f, s0, s1 in [*(p[:3] for p in pecas), *((f, x - 0.15, y + 0.15) for f, x, y in limpos)]
                      if f == v.get("fonte") and min(b, s1) > max(a, s0))
        coberto, fim = 0.0, a
        for x, y in toca:
            coberto += max(0.0, y - max(x, fim))
            fim = max(fim, y)
        # onde o maior pedaço dela está no filme novo, sem voltar atrás da fala anterior
        onde = [t0 + (max(a, s0) - s0) * (t1 - t0) / max(1e-6, s1 - s0) for f, s0, s1, t0, t1 in pecas
                if f == v.get("fonte") and min(b, s1) - max(a, s0) > min(FALA_QUE_SAI_S, 0.5 * (b - a))]
        if not onde and any(f == v.get("fonte") and min(b, y) - max(a, x) > 0.5 * (b - a) for f, x, y in limpos):
            continue
        onde = [x for x in onde if x > ult - 0.05]
        if b - a - coberto > min(FALA_QUE_SAI_S, 0.5 * (b - a)) or not onde:
            return str(v.get("texto") or v.get("fala") or "fala")
        ult = min(onde)
    return ""


def _encaixe_desfaz(r: dict, edl_ant: dict, correcao: dict) -> str:
    """O que o filme encaixado de novo (já com as heranças) tiraria do que estava resolvido ("" = nada). Antes a recusa vinha depois do
    aceite e a rodada parava em vez de seguir com o conserto."""
    if PED.desfeitos(correcao.get("pedidos") or [], r["edl"]):
        return "desfaria um pedido seu"
    # só imagem, legenda ou ideia barraram: a fala perdida pode voltar, mas nenhuma das que já estavam no filme sai nem troca de lugar
    if correcao.get("fala_travada") and fala_que_sairia(r["edl"], edl_ant):
        return "tiraria uma fala que já estava no filme"
    return ""


def _herdar_do_encaixe(edl: dict, edl_ant: dict | None) -> None:
    """A direção é a mesma: o que a linhagem já sabia (o que o diretor tentou, a memória das tentativas) continua valendo."""
    from motor.etapas import conserto_local as CL
    o, a = edl.setdefault("origem", {}), (edl_ant or {}).get("origem") or {}
    o["reencaixe"] = {"de": o.get("de"), "correcao": bool(a.get("de")) and a.get("cerebro") not in (None, *CEREBROS_SEM_DIRETOR)
                      or bool((a.get("reencaixe") or {}).get("correcao"))}
    for k in (CL.MEMORIA, CL.PEDIDO_AO_DIRETOR):
        if a.get(k) and not o.get(k):
            o[k] = a[k]


def diretor_repetiria(arm, projeto: str, correcao: dict | None) -> str:
    """17/12 (onda 10, frente C): a trava contra pagar o diretor duas vezes pelo mesmo defeito. Devolve o que se repetiria (texto
    curto) quando a versão anterior veio do DIRETOR (origem.cerebro fora de CEREBROS_SEM_DIRETOR) e o pipeline marcou que ela
    voltou a barrar no mesmo ponto da tentativa de antes (`correcao["repetiu"]`, pipeline.reprovou); senão ""."""
    rep = [str(x) for x in (correcao or {}).get("repetiu") or [] if x]
    if not rep or not (correcao or {}).get("corrigir_qa"):
        return ""
    try:
        o = arm.ler_json(f"saidas/{projeto}/{correcao['versao_anterior']}/edl.json").get("origem") or {}
    except Exception:  # noqa: BLE001 - sem ler a versão anterior, segue como antes (o teto do pipeline segura)
        return ""
    if o.get("manual") or str(o.get("cerebro") or "") in CEREBROS_SEM_DIRETOR or not o.get("cerebro"):
        return ""
    try:
        from motor.api.motivos_qa import nome_curto
        return ", ".join(nome_curto(x) for x in rep[:3])
    except Exception:  # noqa: BLE001 - o nome curto é só para a frase
        return ", ".join(rep[:3])


def fala_travada_da_correcao(arm, projeto: str, correcao: dict) -> bool:
    """17/12 (onda 12): o relatório completo da versão anterior (qa.json; sem ele, o resumo do job) só barra por imagem, legenda,
    cor ou som de fundo? (conserto_local.fala_travada)"""
    from motor.etapas import conserto_local
    return conserto_local.fala_travada_do_relatorio(_qa_da_versao(arm, projeto, correcao))


def _qa_da_versao(arm, projeto: str, correcao: dict) -> dict:
    """O relatório completo da versão anterior (qa.json); sem ele, o resumo do job."""
    qa = correcao.get("corrigir_qa") if isinstance(correcao.get("corrigir_qa"), dict) else {}
    try:
        qa = arm.ler_json(f"saidas/{projeto}/{correcao['versao_anterior']}/qa.json")
    except Exception:  # noqa: BLE001 - sem o relatório completo, vale o resumo do job
        pass
    return qa if isinstance(qa, dict) else {}


def _fontes_da_direcao(arm, edl: dict, cfg):
    """As fontes do EDL pelo armazém da direção (o mesmo arranjo do conserto local)."""
    from motor.etapas.montagem.comum import Fontes

    return Fontes(edl, arm, cfg.dados)


def _revisar_legenda(ctx, arm, edl: dict, pedido, versao: str, cerebro=None, herdar_de: str | None = None) -> None:
    """21/12: a revisão da legenda pelo cérebro (etapas/revisao_legenda.py) antes de gravar a versão. Nunca derruba a direção.
    `cerebro=False` + `herdar_de` (troca de música): sem cérebro, valem o cache e as trocas da versão de origem."""
    from motor.etapas import revisao_legenda
    try:
        ant = arm.ler_json(herdar_de) if herdar_de else None
    except (FileNotFoundError, ValueError):
        ant = None
    revisao_legenda.no_edl(ctx, edl, fontes=lambda: _fontes_da_direcao(arm, edl, ctx.cfg), pedido=pedido, cerebro=cerebro, versao=versao,
                           edl_ant=ant)


def _direcao_protegida(arm, projeto: str, versao_anterior) -> bool:
    """A versão anterior nasceu de direção manual (ou de conserto local dela): o diretor não pode refazer o filme."""
    try:
        n = int(str(versao_anterior).lstrip("v"))
        o = arm.ler_json(f"saidas/{projeto}/v{n}/edl.json").get("origem", {})
        return bool(o.get("manual") or o.get("cerebro") == "direcao_manual")
    except Exception:  # noqa: BLE001 - sem ler a versão, segue como sempre
        return False


PASSOU_HOJE = "conferido de novo com a régua de hoje: o que segurava não segura mais"


def _portao_de_hoje(ctx, edl: dict, qa: dict, fontes) -> tuple[dict, bool]:
    """21/12 (Super Kal do açougue): o relatório do portão guardado pode ser de uma régua antiga, com os tempos e as pontas que ela
    calculava. Consertar por ele procura o defeito no lugar errado («as palavras do relatório não estão mais na legenda») e para o
    filme. Relatório de outra régua: o portão ouve de novo, de graça, e o conserto parte do que ele diz hoje. -> (relatório, refeito?)."""
    import pathlib
    import shutil
    from motor.etapas import prevoo
    if qa.get("regua") == prevoo._regua() or not prevoo.portao_ligado():
        return qa, False
    trabalho = pathlib.Path(ctx.cfg.dados) / "tmp" / "portao" / ctx.projeto / "de_hoje"
    try:
        rel = prevoo.portao(edl, fontes, ctx.cfg, trabalho, contexto_qa={"projeto": ctx.projeto})
        return prevoo.relatorio_portao(ctx.projeto, str(qa.get("versao") or ""), rel), True
    except Exception as e:  # noqa: BLE001 - sem ouvir de novo vale o relatório guardado, como antes
        banco.emitir(ctx.con, ctx.projeto, "etapa_progresso", etapa="direcao", mensagem="Não consegui conferir de novo; sigo com a conferência guardada.",
                     dados={"detalhe": f"{type(e).__name__}: {str(e)[:300]}"})
        return qa, False
    finally:
        shutil.rmtree(trabalho, ignore_errors=True)


def consertar_entregue(ctx, arm, indice: dict, chave: str, correcao: dict) -> dict:
    """22/12: um filme ENTREGUE antes de o exame ganhar o segundo ouvido. A versão dele não muda de estado: aqui a legenda é conferida de novo
    pela gravação (o Gemini ouve o que ainda não ouviu) e, achando erro, o conserto grátis faz uma versão nova, que segue o caminho inteiro
    (portão, montagem, conferência, entrega). Legenda certa, ou erro sem conserto grátis: nada monta e o projeto volta a «entregue»."""
    import re
    from types import SimpleNamespace
    from motor.etapas import audio_vales
    from motor.etapas.montagem.comum import Fontes
    from motor.etapas.qa import legenda_palavras as LP
    p, de = ctx.projeto, str(correcao.get("consertar_entregue") or "")
    if not re.fullmatch(r"v[0-9]{1,3}", de):
        raise ErroDefinitivo("conserto de versão entregue sem a versão")

    def fica(motivo: str, msg: str) -> dict:
        passos.achou(msg)
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=de, progresso=1.0, mensagem=msg, dados={"sem_versao": True, "motivo": motivo})
        return {"versao": None, "sem_versao": True, "de": de, "motivo": motivo, "estado_projeto": "entregue", "mensagem": msg, "cerebro": "conserto_local"}
    try:
        edl = arm.ler_json(f"saidas/{p}/{de}/edl.json")
    except FileNotFoundError as e:
        raise ErroDefinitivo(f"a {de} não tem a edição guardada") from e

    ctx.progresso(0.1, "Ouvindo a gravação de novo para conferir a legenda.")
    rel = LP.checar(SimpleNamespace(edl=edl, fontes=Fontes(edl, arm, ctx.cfg.dados), cfg=ctx.cfg,
                                    contexto={"pedidos": correcao.get("pedidos") or []}))
    sit = (rel.get("valor") or {}).get("ouvido") if isinstance(rel.get("valor"), dict) else None
    if rel.get("ok") and not (sit and sit.get("fontes") and sit.get("ouvidas") == sit.get("fontes")):
        # 22/12 (revisão): sem ouvir a gravação inteira ninguém pode dizer ao dono que a legenda está certa
        return fica("o segundo ouvido não ouviu a gravação inteira", "Não consegui ouvir a gravação inteira agora, então não dá para garantir a "
                    "legenda. O filme pronto continua como estava; peça de novo daqui a pouco.")
    if rel.get("ok"):
        return fica("a legenda confere com a gravação", "Conferi de novo o filme pronto pela gravação: a legenda está certa. Nada mudou.")
    qa = {"aprovado": False, "regua": audio_vales.REGUA_AUDIO,
          "checagens": [{"id": LP.ID, "ok": False, "bloqueia": True, "detalhe": rel.get("detalhe"), "valor": rel.get("valor")}]}
    feito = _conserto_local(ctx, arm, indice, chave, {**correcao, "versao_anterior": de, "qa_de_agora": qa}, teto=MAX_CONSERTOS_MANUAL)
    if feito is None:
        return fica("o conserto grátis não resolveu a legenda", "Achei diferença entre a legenda e a gravação, mas o conserto grátis não resolveu. "
                    "O filme pronto continua como estava; peça a troca da palavra na conversa.")
    return feito


def _conserto_local(ctx, arm, indice: dict, chave: str, correcao: dict, teto: int = MAX_CONSERTOS_SEGUIDOS) -> dict | None:
    """Pedido do Marcos (28/11): a conferência reprovou, então conserta SÓ o que falhou no EDL da versão anterior e monta a
    seguinte, sem chamar o diretor (a direção inteira de novo custa 2,5 a 4 min e dinheiro, e o que estava certo podia mudar).
    None = não há conserto local (ou ele já foi tentado duas vezes seguidas): a direção normal assume, como antes."""
    import copy
    import re
    import validar
    from motor.etapas import conserto_local
    from motor.etapas.montagem.comum import Fontes
    p = ctx.projeto
    m = re.fullmatch(r"v([0-9]{1,3})", str(correcao.get("versao_anterior") or ""))
    if not m:
        return None
    n_ant = int(m.group(1))
    try:
        edl_ant = arm.ler_json(f"saidas/{p}/v{n_ant}/edl.json")
        d_ant = arm.ler_json(f"projetos/{p}/direcao_{n_ant}.json")
    except FileNotFoundError:
        return None
    qa = correcao.get("qa_de_agora") or correcao.get("corrigir_qa") or {}
    if not correcao.get("qa_de_agora"):                     # 22/12: filme entregue medido agora: o relatório guardado (aprovado) não vale
        try:                                                # 29/11: o relatório COMPLETO da versão (a saída do job vem resumida)
            qa = arm.ler_json(f"saidas/{p}/v{n_ant}/qa.json")
        except FileNotFoundError:
            if not qa.get("checagens"):
                return None
    seguidos = 0 if correcao.get("qa_de_agora") else int((edl_ant.get("origem", {}).get("conserto_local") or {}).get("seguidos", 0))
    if seguidos >= teto and not correcao.get("volta_final"):
        return None
    try:
        # 09/12 (teste no ar): logo só em PNG numa versão antiga troca pelo vetor aqui, sem chamar o diretor
        if correcao.get("volta_final"):          # 18/12 (prova 9): o item do conceito que ainda falha sai da conta nesta volta
            edl_ant = copy.deepcopy(edl_ant)
            o_ = edl_ant.setdefault("origem", {})
            o_[conserto_local.PEDIDO_AO_DIRETOR] = sorted(set(o_.get(conserto_local.PEDIDO_AO_DIRETOR) or [])
                                                      | {"janela_tela", "texto_objeto", "texto_atras", "quadro"})
            o_[conserto_local.VOLTA_FINAL_ORIGEM] = True
            seguidos = 0
        fontes = Fontes(edl_ant, arm, ctx.cfg.dados)
        reconferida = False
        if qa.get("portao"):                    # o relatório é do filme já com os cortes pelo som: o conserto parte dele
            qa, reconferida = _portao_de_hoje(ctx, edl_ant, qa, fontes)
            edl_ant = conserto_local.como_o_portao_ouviu(edl_ant, fontes, ctx.cfg)
        if reconferida and qa.get("aprovado"):
            novo, feitos, restantes = copy.deepcopy(edl_ant), [PASSOU_HOJE], []
        else:
            from motor.etapas import broll_frase as BF
            novo, feitos, restantes = conserto_local.consertar(edl_ant, qa, fontes=fontes, cfg=ctx.cfg,
                                                               vetor=getattr(marca_existe(arm), "chave_logo", None),
                                                               apoio=None if correcao.get("mudanca") else
                                                               BF.apoio_de_fora(arm, ctx, recado=_recado_do_ajuste(correcao)),
                                                               olhar=BF.juiz_de_recorte(ctx.cfg, fontes, formato=edl_ant.get("formato")))
    except Exception as e:  # noqa: BLE001 - conserto local nunca derruba a correção: a direção normal assume
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem="O conserto rápido não deu certo; o diretor assume.",
                     dados={"detalhe": f"{type(e).__name__}: {str(e)[:400]}"})
        return None
    (novo.get("origem") or {}).pop(conserto_local.VOLTA_FINAL_ORIGEM, None)
    if not feitos:
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem=f"O conserto rápido não resolve {_rotulo(ctx, p, n_ant)}; o diretor assume.",
                     dados={"detalhe": f"restantes: {', '.join(restantes) or 'nenhum'}; {conserto_local.DIAGNOSTICO or 'sem diagnóstico'}"})
        return None
    # 15/12 (releitura, item 3): o conserto rápido não desfaz o que o dono pediu e já foi atendido ("marcos 71": o @ voltou).
    # O que dá para reaplicar (o @ fora do fecho) é reaplicado; o resto recusa o conserto e o diretor assume com a lista.
    vivos = correcao.get("pedidos") or []
    feitos = list(feitos) + aplicar_restricoes(novo, vivos)
    desf = PED.desfeitos(vivos, novo)
    if desf:
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem=f"O conserto rápido desfaria o seu pedido ({_rotulo(ctx, p, n_ant)}); o diretor assume.",
                     dados={"detalhe": "desfaria: " + ", ".join(str(i.get("texto")) for i in desf[:4])})
        return None
    # 15/12 (p_03f1398673, v14→v15→v16): o conserto "fez" algo mas o filme saiu IGUAL e a conferência reprovou o mesmo corte três
    # vezes, cada volta uma montagem inteira. EDL igual ao anterior (fora a origem) não vira versão: o diretor assume.
    # Exceção: o pico real do codec, que pede de propósito a mesma EDL montada de novo (o teto de seguidos segura a repetição).
    so_remontar = PASSOU_HOJE in feitos or any(str(f).startswith("pico real") or conserto_local.NOTA_MEDIR_ESTAB in str(f)
                                                 or conserto_local.NOTA_COR_DESTAQUE in str(f)
                                                 or conserto_local.NOTA_TITULO_EFEITO in str(f)
                                                 or conserto_local.NOTA_CARTAO in str(f) or conserto_local.NOTA_NOME in str(f)
                                                 or conserto_local.NOTA_RECORTE in str(f) for f in feitos)   # 17/12: medir de novo; 21/12: cor do destaque; 22/12: sem texto atrás (só a origem muda)
    if not so_remontar and {k: x for k, x in novo.items() if k != "origem"} == {k: x for k, x in edl_ant.items() if k != "origem"}:
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem=f"O conserto rápido não mudaria nada ({_rotulo(ctx, p, n_ant)}); o diretor assume.",
                     dados={"detalhe": f"feitos sem efeito: {'; '.join(feitos)[:400]}"})
        return None
    n, v = antes_de_gravar(ctx, arm, p, int(indice.get("ultima", 0)) + 1)     # parada a pedido não grava; número tomado troca
    if edl_ant.get("origem", {}).get("manual") or edl_ant.get("origem", {}).get("cerebro") == "direcao_manual":
        novo["origem"]["manual"] = True                      # a linhagem do corte manual continua protegida do diretor
    for k in ("pedido", "direto", "resumo", "mudancas", "t_player", "consertos_reaplicados"):   # 09/12: o pedido (e o ajuste direto) era da versão anterior;
        novo["origem"].pop(k, None)                                     # esta responde à conferência
    novo["origem"].update({"versao": v, "cerebro": "conserto_local", "de": f"v{n_ant}",
                           "conserto_local": {"de": f"v{n_ant}", "feitos": feitos[:30], "restantes": restantes, "seguidos": seguidos + 1}})
    feitos += conserto_local.caber_no_schema(novo)          # 21/12 (prova 17): o 13º efeito derrubava o conserto inteiro
    erros = validar.erros("edl", novo)
    if erros:
        # nunca mais calado: o porquê vai para a mesa da engenharia (antes o diretor pago assumia sem ninguém saber)
        banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", mensagem="O conserto rápido gerou um EDL fora do contrato; o diretor assume.",
                     dados={"detalhe": "; ".join(str(x)[:200] for x in erros[:3])})
        return None
    arm.gravar_json(f"projetos/{p}/direcao_{n}.json", copy.deepcopy(d_ant))
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": [], "total": {"entrada": 0, "saida": 0, "custo_usd": 0.0},
                                                    "cerebro": "conserto_local"})
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", novo)
    anotar_trilha(ctx.cfg, p, v, novo)          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    indice["por_entrada"][chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    # 16/12 (onda 7, fecho): toda versão nova é tentativa interna até a conferência completa aprovar: a mesa não leva o número
    resumo = (f"Conserto rápido do que falhou {_rotulo(ctx, p, n_ant, 'na')} ({len(feitos)} ajuste(s))" if _interna(ctx, p, f"v{n_ant}")
              else f"V{n}: conserto rápido do que falhou na V{n_ant} ({len(feitos)} ajuste(s))")
    detalhe = resumo + (f"; sem conserto local: {', '.join(restantes)}" if restantes else "")
    if conserto_local.DIAGNOSTICO:
        detalhe += " (" + "; ".join(f"{k}: {v}" for k, v in conserto_local.DIAGNOSTICO.items()) + ")"
    try:
        passos.achou(detalhe)
    except Exception:  # noqa: BLE001 - o relato nunca derruba o conserto
        pass
    # 15/12 (releitura, item 16): o conserto rápido CONTA nas 2 voltas automáticas do pipeline. Antes ele devolvia o contador e
    # o laço não tinha teto de verdade (32 versões no filme das 3 lojas, 19 em "A LINHA").
    marcar_pedidos(ctx, p, novo, v)
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0, mensagem=f"{resumo}. Sem custo.",
                 dados={"conserto_local": feitos[:30], "restantes": restantes, "detalhe": detalhe})
    return {"versao": v, "duracao": novo["duracao"], "tokens_saida": 0, "custo_usd": 0.0, "cerebro": "conserto_local"}


def girar_enquadres(edl: dict, fid: str, g: int) -> None:
    """Os enquadres [t, zoom, cx, cy] do resolvedor nascem da imagem como ela é lida (de lado). Com o giro da fonte, o ponto (cx, cy)
    vai para o mesmo lugar da imagem girada: 90 horário (x,y)->(1-y,x); 270 (anti-horário) (x,y)->(y,1-x); 180 (1-x,1-y)."""
    mapa = {90: lambda x, y: (1 - y, x), 270: lambda x, y: (y, 1 - x), 180: lambda x, y: (1 - x, 1 - y)}.get(g)
    if mapa is None:
        return
    for p in edl.get("planos") or []:
        if p.get("fonte") != fid or not p.get("enquadre"):
            continue
        novos = []
        for k in p["enquadre"]:
            cx, cy = (k[2], k[3]) if len(k) >= 4 else (0.5, 0.5)
            nx, ny = mapa(float(cx), float(cy))
            novos.append([k[0], k[1], round(nx, 4), round(ny, 4)])
        p["enquadre"] = novos


def com_reserva(cerebro, cfg, fazer, *, ao_trocar=None, ao_perder=None):
    """`fazer(cerebro)` e, se falhar, o outro cérebro (Claude <-> Gemini) assume: crédito acabado, serviço fora, direção fora do
    contrato. Devolve (resultado, cérebro que fez).
    21/12 (o editor rodando só com o Gemini e o Claude sem crédito): o Claude que responde "sem crédito" fica marcado
    (escolha.marcar_claude_sem_credito) e não é tentado de novo; se a reserva também falha, o erro que sobe é o do PRIMEIRO
    cérebro (antes o dono era mandado recarregar o Claude quando o problema era do Gemini). Falha que se repete igual vira
    ErroDefinitivo (_definitivo). O gasto que se perdeu vai para `ao_perder(uso, marca)`."""
    from motor.cerebro import escolha
    from motor.cerebro.sessao import AguardandoDiretor
    try:
        return fazer(cerebro), cerebro
    except AguardandoDiretor:
        raise
    except Exception as e:  # noqa: BLE001
        if ao_perder and isinstance(getattr(e, "uso_pago", None), dict) and not getattr(e, "uso_no_livro", False):
            ao_perder(e.uso_pago, "perdida")
        if getattr(cerebro, "nome", "") == "anthropic":
            escolha.marcar_se_sem_credito(e)
        outro = _outro_cerebro(cerebro, cfg)
        if outro is None:
            d = _definitivo(e)
            if d is e:
                raise
            raise d from e
        if ao_trocar:
            ao_trocar(cerebro, outro, e)
        try:
            return fazer(outro), outro
        except AguardandoDiretor:
            raise
        except Exception as e2:  # noqa: BLE001 - a reserva também falhou: o dono vê a causa do primeiro
            if outro.nome == "anthropic":
                escolha.marcar_se_sem_credito(e2)
            nome = {"gemini": "Gemini", "anthropic": "Claude"}.get(outro.nome, outro.nome)
            passos.achou(f"A reserva ({nome}) também falhou: {passos.causa(e2) or type(e2).__name__}: {str(e2)[:300]}")
            if ao_perder and isinstance(getattr(e2, "uso_pago", None), dict) and not getattr(e2, "uso_no_livro", False):
                ao_perder(e2.uso_pago, "perdida2")
            raise _definitivo(e) from e2


def _definitivo(e: Exception) -> Exception:
    """21/12: falha que se repete igual (o Gemini estourou a saída de novo depois de refazer um nível abaixo) vira ErroDefinitivo:
    o worker não paga outra direção igual. O resto sobe como veio (a fila repete o que é passageiro)."""
    if isinstance(e, ErroDefinitivo) or not getattr(e, "definitivo", False):
        return e
    novo = ErroDefinitivo(str(e))
    if isinstance(getattr(e, "uso_pago", None), dict):
        novo.uso_pago = e.uso_pago
    return novo


def _outro_cerebro(atual, cfg):
    """Claude <-> Gemini: o que não está em uso, se tiver chave. Nunca o mesmo duas vezes.
    21/12: o Claude que respondeu "sem crédito" há pouco (escolha.claude_sem_credito) não é reserva: tentar de novo só troca o
    erro verdadeiro do Gemini pelo de crédito."""
    import os
    from motor.cerebro import escolha, gemini_vertex
    try:
        if atual.nome == "anthropic" and gemini_vertex.disponivel():
            return gemini_vertex.CerebroGemini(cfg)
        if atual.nome == "gemini" and escolha.claude_sem_credito():
            return None
        if atual.nome == "gemini" and (os.environ.get("EDITOR_ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY")):
            from motor.cerebro.anthropic_api import CerebroAnthropic
            return CerebroAnthropic(cfg)
    except Exception:  # noqa: BLE001 - sem o outro, o erro do primeiro é o que vale
        return None
    return None


def antes_de_gravar(ctx, arm, p: str, n: int) -> tuple[int, str]:
    """10/12 (projeto ULTRA no ar, v8): a direção leva minutos, e nesse tempo o dono pode parar o projeto ou mandar um EDL à mão.
    A direção parada continuava e, no fim, gravava direcao_8/edl.json POR CIMA da v8 que o dono tinha mandado (o vídeo era de um
    EDL e a conferência lia outro). Antes de gravar qualquer arquivo de versão: job cancelado não grava nada; número de versão
    que outro caminho já usou (tabela de versões ou pasta da versão) passa para o próximo livre."""
    job = getattr(ctx, "job", None) or {}
    if job.get("id"):
        if not banco.ainda_meu(ctx.con, job):      # 10/12: cancelada, ou a mesma linha já é outro pedido do dono
            raise ErroDefinitivo("parado a pedido: esta direção foi descartada sem gravar versão")
    while (ctx.con.execute("SELECT 1 FROM versoes WHERE projeto=? AND id=?", (p, f"v{n}")).fetchone() is not None
           or arm.existe(f"saidas/{p}/v{n}/edl.json")):
        n = max(n, maior_versao(ctx.con, p)) + 1
    return n, f"v{n}"


def maior_versao(con, projeto: str) -> int:
    """Maior número entre as versões do projeto (v1, v2...). 29/11: a direção manual numerou v1 por ler um índice vazio e escreveu
    por cima de uma versão antiga; a tabela de versões é a verdade."""
    n = 0
    for r in con.execute("SELECT id FROM versoes WHERE projeto=?", (projeto,)).fetchall():
        d = str(r["id"] if hasattr(r, "keys") else r[0]).lstrip("v")
        if d.isdigit():
            n = max(n, int(d))
    return n


def _direcao_manual(ctx, arm, indice: dict, chave: str, catalogo: dict, pedido: dict, entrada: dict, nome_projeto: str | None = None) -> dict:
    """29/11: a direção escrita por uma pessoa (ou por uma sessão do Claude fora do editor) entra no lugar do diretor: o mesmo
    resolvedor transforma a direção em EDL (legenda por palavra, enquadre, cor, gráficos, efeitos), sem chamar o cérebro e sem
    gastar crédito de API. `giro` {"C07": 270} corrige fonte gravada com a imagem de lado (vai em edl.fontes[...].rotacao)."""
    import copy
    import validar
    d = copy.deepcopy(entrada["direcao_manual"])
    erros = validar.erros("direcao", d)
    if erros:
        raise ErroDefinitivo("direção fora do schema: " + "; ".join(erros[:5]))
    p = ctx.projeto
    analises = {}
    for k in arm.listar(f"derivados/{p}/"):
        if k.endswith("/analise.json"):
            a = arm.ler_json(k)
            analises[a["arquivo"]["id"]] = a
    loja = Loja()
    ctx.progresso(0.2, "Direção manual: resolvendo falas, planos e legendas.")
    # 16/12 (fecho da onda 8, achado do revisor): a direção escrita à mão também pode escolher por família e pedir apoio por
    # frase (o schema aceita); antes isso só era sorteado e buscado no caminho do diretor e aqui sumia em silêncio
    nav, rastro_manual = _acervo_nav(ctx), []
    if isinstance(nav, dict):
        try:
            rastro_manual = escolher_acervo(d, nav=nav, semente=str(catalogo.get("projeto") or p), pessoa=pessoa_no_material(catalogo),
                                            uso=_uso_do_pedido(pedido), assuntos=_assuntos(d, pedido, nome_projeto), respeitar_id=True)
        except Exception as e:  # noqa: BLE001 - a escolha no acervo nunca derruba a direção
            log.warning("direção manual: a escolha no acervo falhou (%s: %s)", type(e).__name__, e)
    edl, problemas = _resolver_uma(d, catalogo=catalogo, analises=analises, loja=loja, pedido=pedido, trilhas=armazem_b.trilhas(ctx.cfg),
                                   energias=_energias(arm, analises), movimentos=_movimentos(arm, analises), vocabulario=loja.vocabulario(),
                                   ouvinte=ouvinte(arm, analises), marca_existe=marca_existe(arm), ouvido=audio_vales.ouvido(arm, ctx.cfg),
                                   ferramenta="direção manual (resolvedor do editor)", nome_projeto=nome_projeto,
                                   buscar_broll=(buscar := _buscador_broll(arm, ctx, pedido)), acervo_nav=nav,
                                   manter_musica=False)          # escrita à mão: a música é a que a pessoa pediu
    if edl is None:
        raise ErroDefinitivo("a direção não resolveu: " + "; ".join(str(x) for x in problemas[:8]))
    _materializar_apoio(buscar, arm, d, edl)
    if rastro_manual:
        o8 = edl.setdefault("origem", {})
        o8["acervo_onda8"] = {**(o8.get("acervo_onda8") or {}), "escolhas": rastro_manual}
        av = o8.setdefault("avisos", [])
        av.extend(f"acervo ({x['onde']}): {x['motivo']}" for x in rastro_manual if x.get("motivo") and f"acervo ({x['onde']}): {x['motivo']}" not in av)
    for fid, g in (entrada.get("giro") or {}).items():
        if fid in edl.get("fontes", {}) and int(g) in (0, 90, 180, 270):
            edl["fontes"][fid]["rotacao"] = int(g)
            girar_enquadres(edl, fid, int(g))
    validar.validar("edl", edl)
    n = int(indice.get("ultima", 0)) + 1
    v = f"v{n}"
    edl["origem"].update({"versao": v, "cerebro": "direcao_manual", "manual": True})
    _revisar_legenda(ctx, arm, edl, pedido, v)
    arm.gravar_json(f"projetos/{p}/direcao_{n}.json", d)
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": [], "total": {"entrada": 0, "saida": 0, "custo_usd": 0.0},
                                                    "cerebro": "direcao_manual"})
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", edl)
    anotar_trilha(ctx.cfg, p, v, edl)          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    passos.achou(f"{v.upper()}: {edl['duracao']:.0f} s, {len(edl['voz'])} trechos de fala (direção manual)")
    indice["por_entrada"][chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0,
                 mensagem=f"Direção manual pronta ({edl['duracao']:.0f} s, {len(edl['voz'])} trechos de fala). Custo: US$ 0,00.",
                 dados={"avisos": edl["origem"].get("avisos", [])[:5]})
    return {"versao": v, "duracao": edl["duracao"], "tokens_saida": 0, "custo_usd": 0.0, "cerebro": "direcao_manual"}


def _trocar_trilha(ctx, arm, indice: dict, chave: str, correcao: dict, *, catalogo: dict, pedido: dict,
                   nome_projeto: str | None = None) -> dict:
    """Troca de música sem cérebro (onda 3, seção 5): copia a direção da versão de origem, troca trilha.id e roda SÓ o
    resolvedor. Mesmos blocos e falas; os cortes andam até uma batida (a grade é da música) e a duração pode mudar. A versão
    de origem não é tocada (continua entregue e aprovável). Custo da direção: US$ 0."""
    import copy
    import re
    import validar
    p = ctx.projeto
    tt = correcao.get("trocar_trilha") or {}
    de, tid = str(tt.get("de") or ""), str(tt.get("trilha") or "")
    m = re.fullmatch(r"v([0-9]{1,3})", de)
    if not m or not re.fullmatch(r"[a-z0-9_-]{2,41}", tid):
        raise ErroDefinitivo("pedido de troca de música inválido")
    try:
        d_ant = arm.ler_json(f"projetos/{p}/direcao_{int(m.group(1))}.json")
    except FileNotFoundError as e:
        raise ErroDefinitivo(f"a {de} não tem direção guardada") from e
    d = copy.deepcopy(d_ant)
    tr = d.setdefault("trilha", {"clima": "energia"})
    tr["id"] = tid
    tr.pop("ids", None)
    tr.pop("troca_em", None)
    erros = validar.erros("direcao", d)
    if erros:
        raise ErroDefinitivo("a direção da versão de origem ficou fora do schema: " + "; ".join(erros[:3]))
    trilhas = armazem_b.trilhas(ctx.cfg)
    if not any(t.get("id") == tid for t in trilhas):
        raise ErroDefinitivo("a música escolhida saiu da biblioteca")
    escolhida = next(t for t in trilhas if t.get("id") == tid)
    if escolhida.get("no_servidor") is False:               # 22/12: o dono escolheu pelo nome; se não vier, diz, nunca troca por outra
        from motor import acervo_musicas
        _, av_musica = acervo_musicas.garantir(escolhida, trilhas, lambda _lista: (None, []), cfg=ctx.cfg)
        if av_musica:
            raise ErroDefinitivo(av_musica[0].split("; ")[0] + ". Tente de novo em alguns minutos ou escolha outra")
    analises = {}
    for k in arm.listar(f"derivados/{p}/"):
        if k.endswith("/analise.json"):
            a = arm.ler_json(k)
            analises[a["arquivo"]["id"]] = a
    ctx.progresso(0.2, f"Trocando a música da {de}, sem nova direção.")
    loja = Loja()
    edl_ant = arm.ler_json(f"saidas/{p}/{de}/edl.json", padrao={})
    edl, problemas = _resolver_uma(d, catalogo=catalogo, analises=analises, loja=loja, pedido=pedido, trilhas=trilhas,
                                   energias=_energias(arm, analises), movimentos=_movimentos(arm, analises),
                                   ferramenta="resolvedor do editor (troca de música, sem nova direção)",
                                   ouvinte=ouvinte(arm, analises), marca_existe=marca_existe(arm), ouvido=audio_vales.ouvido(arm, ctx.cfg),
                                   nome_projeto=nome_projeto, trilha_do_dono=True, cena_hoje=cena_de_hoje(edl_ant), **FL.do_filme(edl_ant))   # 15/12: o dono escolheu esta pelo nome
    if edl is None:
        raise ErroDefinitivo("a música nova não encaixou no filme: " + "; ".join(str(x) for x in problemas[:3]))
    try:                        # 09/12: o volume que o dono pediu antes vale também para a música nova
        from motor.etapas import ajuste_direto
        ajuste_direto.herdar(edl, edl_ant, None, so_volume=True)
    except (FileNotFoundError, ValueError):
        pass
    validar.validar("edl", edl)
    n = int(indice.get("ultima", 0)) + 1
    v = f"v{n}"
    edl["origem"].update({"versao": v, "cerebro": "sem_cerebro", "critica": "troca de música, sem crítica", "trocou_trilha_de": de})
    _revisar_legenda(ctx, arm, edl, pedido, v, cerebro=False, herdar_de=f"saidas/{p}/{de}/edl.json")
    arm.gravar_json(f"projetos/{p}/direcao_{n}.json", d)
    passos.emitir_decisao(v, d, f"troca de música da {de}, sem nova direção")
    total = {"entrada": 0, "saida": 0, "custo_usd": 0.0}
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": [], "total": total, "cerebro": "sem_cerebro",
                                                    "troca_de_trilha": {"de": de, "trilha": tid}})
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", edl)
    anotar_trilha(ctx.cfg, p, v, edl)          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    passos.anotar(versao=v, dur=round(float(edl["duracao"])), falas=len(edl["voz"]))
    passos.achou(f"{v.upper()}: música trocada, {edl['duracao']:.0f} s, {len(edl['voz'])} trechos de fala; sem nova direção")
    indice.setdefault("por_entrada", {})[chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0,
                 mensagem=f"Música trocada ({edl['duracao']:.0f} s). Custo da direção: US$ 0,00.", dados={"tokens": total})   # 16/12: sem o número (tentativa interna até passar)
    return {"versao": v, "duracao": edl["duracao"], "tokens_saida": 0, "custo_usd": 0.0, "cerebro": "sem_cerebro"}


def _dirigir_com_edl_fixo(ctx, arm, indice, chave, correcao) -> dict:
    """Fixture de EDL (EDITOR_CEREBRO_EDL): a 'resposta do cérebro' é um EDL pronto. Zero token. Correção automática do
    QA não existe aqui (o EDL é fixo): reprovação vai direto para o dono."""
    import os
    from motor.cerebro import edl_fixo
    p = ctx.projeto
    if correcao and correcao.get("corrigir_qa"):
        raise ErroDefinitivo("cérebro fixture (EDL fixo) não corrige sozinho o que o QA reprovou")
    edl = edl_fixo.carregar(edl_fixo.ativo())
    ate = os.environ.get("EDITOR_CEREBRO_EDL_ATE", "").strip()
    if ate:
        edl = edl_fixo.corte_curto(edl, float(ate))
    arquivos = [dict(r) for r in ctx.con.execute("SELECT nome, chave FROM arquivos WHERE projeto=? AND estado='analisado'", (p,))]
    edl, trocadas = edl_fixo.para_o_projeto(edl, p, arquivos)
    import validar
    erros = validar.erros("edl", edl)
    if erros:
        raise ErroDefinitivo("EDL fixo fora do schema: " + "; ".join(erros[:3]))
    n = int(indice.get("ultima", 0)) + 1
    v = f"v{n}"
    edl["origem"].update({"versao": v, "cerebro": "fixture-edl", "fontes_do_envio": trocadas})
    marcar_pedido(edl["origem"], correcao)
    arm.gravar_json(f"saidas/{p}/{v}/edl.json", edl)
    anotar_trilha(ctx.cfg, p, v, edl)          # 15/12 (onda 2): o livro de uso das trilhas (não repetir)
    arm.gravar_json(f"projetos/{p}/uso_{n}.json", {"versao": v, "chamadas": [], "total": {"entrada": 0, "saida": 0, "custo_usd": 0.0},
                                                    "cerebro": "fixture-edl"})
    indice["por_entrada"][chave] = v
    indice["ultima"] = n
    arm.gravar_json(f"projetos/{p}/direcoes.json", indice)
    ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, p, "montando", banco.agora_iso()))
    banco.emitir(ctx.con, p, "etapa_progresso", etapa="direcao", alvo=v, progresso=1.0,
                 mensagem=f"Direção pronta (EDL fixo, {edl['duracao']:.0f} s, {len(edl['voz'])} trechos de fala; {len(trocadas)} fonte(s) do envio). Custo: US$ 0,00.")
    return {"versao": v, "duracao": edl["duracao"], "tokens_saida": 0, "custo_usd": 0.0, "fontes_do_envio": trocadas, "cerebro": "fixture-edl"}


def armazem_b_hash(txt: str) -> str:
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]
