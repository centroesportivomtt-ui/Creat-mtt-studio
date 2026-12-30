"""Motivos da conferência em frases do dono (onda 4, D51): uma tabela só, para a tela da versão segurada e, depois, a conversa.

`frase(checagem, duracao)` recebe o item do qa.json ({id, ok, bloqueia, detalhe, valor}) e devolve
{"id", "titulo", "frase", "quando"}. `quando` são os instantes NO FILME (segundos) que a própria checagem já grava no `valor`
(chaves "t", "pior_t", ou o par "t0"/"t1" de um trecho do filme); checagem que não grava tempo devolve None.
Tempo de FONTE ("s", "s0", "s1") nunca entra: ele não serve para levar o player ao ponto.
"""
from __future__ import annotations

TABELA: dict[str, tuple[str, str]] = {
    "fala_cortada": ("Fala cortada", "Uma fala foi cortada antes de terminar"),
    "voz_externa": ("Voz de fora", "Dá para ouvir a voz de alguém que não devia estar no filme"),
    "cobertura_sintonia": ("Boca fora de sincronia", "Aparece alguém falando fora de sincronia com a voz"),
    "frase_repetida": ("Frase em laço", "Uma frase se repete no fundo, como em laço"),
    "tom_sala_sem_voz": ("Fundo com conversa", "O som de fundo tem gente conversando"),
    "legenda_x_fala": ("Legenda diferente da fala", "A legenda não bate com o que foi dito"),
    "formato": ("Formato do arquivo", "O arquivo final não saiu no formato de entrega (tamanho, quadros por segundo ou codificação)"),
    "duracao": ("Duração", "O filme saiu com uma duração diferente da montada"),
    "sincronia": ("Som e imagem", "O som e a imagem do filme terminam em tempos diferentes"),
    "lufs": ("Volume", "O volume geral do filme está fora do padrão das redes"),
    "true_peak": ("Som estourando", "O som passa do pico e pode estourar no celular"),
    "quadros_pretos": ("Tela preta", "Aparece tela preta no meio do filme"),
    "zona_segura": ("Texto na borda", "Um texto fica embaixo dos botões do Instagram, fora da área segura"),
    "logo_100": ("Logo", "A logo não veio do vetor (SVG) ou não aparece inteira e nítida"),
    "legenda_sobre_rosto": ("Legenda no rosto", "A legenda cobre o rosto de quem fala"),
    "telas_desfocadas": ("Tela sem desfoque", "Uma tela que devia estar desfocada aparece legível"),
    "regra_memoria": ("Regra da casa", "Uma regra que você ensinou ao editor não foi seguida"),
    "cor_medida": ("Cor", "A cor de algum plano saiu do padrão (pele ou luz)"),
    "fatos": ("Número na tela", "Um preço ou número na tela não foi conferido ou não bate com a fala"),
    # 22/12: a mesma conferência também segura texto de tela que ninguém disse (`chave_da_tabela`); aí o motivo não é número
    "fatos:texto": ("Texto que ninguém disse", "Um texto na tela afirma o que ninguém disse na fala nem está no seu pedido"),
    "estab_borda": ("Estabilização", "Um plano estabilizado ficou com borda preta ou ondulando"),
    "voz_natural": ("Fundo da voz", "O ruído de fundo da fala liga e desliga entre os trechos ou bombeia nas pausas"),
    "legenda_contraste": ("Legenda apagada", "A letra da legenda tem pouco contraste com o fundo e fica difícil de ler"),
    "logo_animada": ("Logo parada", "A logo surge inteira de uma vez e fica parada, sem animação de entrada"),
    "sons_reais": ("Efeito sonoro", "Um efeito sonoro do banco tem voz ou não entrou como pedido"),
    # 15/12 (onda 3): as 4 conferências novas, ligadas no schema no fechamento da onda
    "pedido_atendido": ("Seu pedido", "Um item do que você pediu não está no filme"),
    "retencao": ("Ar morto", "Um trecho fica parado e sem fala, sem nada novo para o olho ou o ouvido"),
    "variedade": ("Mesmice", "O filme repete a música, o gancho ou o fecho dos últimos filmes"),
    "duracao_pedida": ("Duração", "O filme ficou longe da duração que você pediu"),
    "taxa_fala": ("Fala acelerada", "A fala foi acelerada além de 1,1x sem decisão da direção"),
    # 16/12 (onda 9): regra nova da produção, "nenhuma legenda com palavra que não exista; sem certeza da transcrição, a palavra sai"
    "legenda_palavras": ("Palavra duvidosa na legenda", "A legenda tem palavra que não existe ou que a transcrição não ouviu com certeza"),
    # 22/12 (açougue v14): a transição gráfica cobriu o filme com uma cor só
    "tela_cor_unica": ("Tela de uma cor só", "A tela fica de uma cor só, sem o filme aparecer"),
    "olho_ia": ("Olho de IA", "A revisão por IA achou um defeito que segura a entrega"),
}

def chave_da_tabela(c: dict | None) -> str:
    """A linha da TABELA (e das ACOES) desta checagem. É o id dela, menos em `fatos` quando o que segura é texto de tela que ninguém
    disse e não um preço da legenda (22/12: o dono lia «Número na tela» num filme barrado por «OFERTAS IMBATÍVEIS HOJE»)."""
    cid = str((c or {}).get("id") or "conferencia")
    val = (c or {}).get("valor") if isinstance((c or {}).get("valor"), dict) else {}
    td, pf = val.get("texto_nao_dito"), val.get("precos_x_fala")
    if cid == "fatos" and isinstance(td, dict) and td.get("notas") and not (isinstance(pf, dict) and pf.get("legenda_diverge")):
        return "fatos:texto"
    return cid


def nome_curto(cid: str) -> str:
    """O nome da conferência como o dono lê na faixa do projeto ("voz de fora", "logo"), nunca o código ("voz_externa")."""
    t = TABELA.get(str(cid))
    return (t[0][0].lower() + t[0][1:]) if t else str(cid).replace("_", " ")


MAX_QUANDO = 6


def _tempos(valor, out: list[float], prof: int = 0) -> None:
    if prof > 6 or len(out) >= 40:
        return
    if isinstance(valor, dict):
        for k in ("t", "pior_t"):
            x = valor.get(k)
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                out.append(float(x))
            elif isinstance(x, (list, tuple)) and x and isinstance(x[0], (int, float)) and not isinstance(x[0], bool):
                out.append(float(x[0]))
        if isinstance(valor.get("t0"), (int, float)) and isinstance(valor.get("t1"), (int, float)):
            out.append(float(valor["t0"]))
        for k, v in valor.items():
            if k not in ("t", "pior_t", "t0", "t1", "s", "s0", "s1") and isinstance(v, (dict, list)):
                _tempos(v, out, prof + 1)
    elif isinstance(valor, list):
        for v in valor[:60]:
            if isinstance(v, (dict, list)):
                _tempos(v, out, prof + 1)


def quando(valor, duracao: float | None = None) -> list[float] | None:
    """Instantes no filme (até 6, em ordem, sem repetir o mesmo segundo); None quando a checagem não grava tempo."""
    achados: list[float] = []
    if isinstance(valor, dict) and isinstance(valor.get("defeitos"), list):
        # 30/12: a revisão por IA guarda também todos os pontos que ela só olhou; o dono lia «em 1 s» com o defeito aos 22 e aos 52 s
        graves = [d for d in valor["defeitos"] if isinstance(d, dict) and d.get("gravidade") == "bloqueia" and not d.get("desmentida")]
        valor = graves or valor["defeitos"]
    _tempos(valor, achados)
    lim = (float(duracao) + 0.5) if isinstance(duracao, (int, float)) and duracao > 0 else None
    out: list[float] = []
    for t in sorted(achados):
        if t < 0 or (lim is not None and t > lim):
            continue
        t = round(t, 1)
        if not out or t - out[-1] >= 1.0:
            out.append(t)
        if len(out) >= MAX_QUANDO:
            break
    return out or None


def frase(checagem: dict, duracao: float | None = None) -> dict:
    cid = str(checagem.get("id") or "conferencia")
    titulo, texto = TABELA.get(chave_da_tabela(checagem), ("Conferência técnica", f"Uma conferência técnica não passou ({cid})"))
    return {"id": cid, "titulo": titulo, "frase": texto, "quando": quando(checagem.get("valor"), duracao)}


def motivos(qa: dict | None, duracao: float | None = None) -> list[dict]:
    """Só o que SEGURA a entrega (falhou e bloqueia), na ordem da conferência."""
    if not isinstance(qa, dict):
        return []
    return [frase(c, duracao) for c in qa.get("checagens") or [] if isinstance(c, dict) and not c.get("ok") and c.get("bloqueia", True)]


# ------------------------------------------------------------------ 16/12 (onda 7): "precisa de você" numa frase só
def _s(x) -> str:
    """Segundos para a frase do dono: 44,46 -> "44 s"."""
    try:
        return f"{int(float(x))} s"
    except (TypeError, ValueError):
        return "?"


# 16/12 (onda 9): regras fixas do dono que o editor aplica sozinho, sem perguntar. Mora aqui (módulo leve, sem dependências) porque
# três lugares leem: o conserto (etapas/conserto_local, que aplica), o pipeline (a volta não para para perguntar) e esta frase.
REGRAS_FIXAS = {
    # checagem: (tipo do achado, o que o editor faz sozinho, a regra do dono em uma frase)
    "voz_externa": ("som_direto", "mutar_apoio", "apoio com conversa no som direto entra mudo"),
}


def so_regra_fixa(checagem: dict) -> bool:
    """A checagem que barra se resolve inteira por regra fixa do dono (sem decisão nova)? Hoje: voz_externa só com achados de som
    direto de apoio (sem voz de fora dentro da fala e sem «não verificado»)."""
    cid = str((checagem or {}).get("id") or "")
    regra = REGRAS_FIXAS.get(cid)
    val = (checagem or {}).get("valor")
    if not regra or not isinstance(val, dict):
        return False
    ach = [a for a in val.get("achados") or [] if isinstance(a, dict)]
    return bool(ach) and all(a.get("tipo") == regra[0] for a in ach) and not val.get("nao_verificados")


def _frase_regra_fixa(c: dict, extra: str, *, parou: bool = False, externo: bool = False) -> str:
    """A frase do que o editor faz sozinho pela regra fixa do dono (sem pergunta sobre a regra).
    16/12 (fecho da onda 9, achado do revisor): «eu confiro de novo sozinho» só quando a volta acontece. Com o editor PARADO (teto
    total, sem estratégia nova, a direção sem versão nova) a frase diz que parou e pergunta só se pode gastar mais uma montagem;
    no EDL mandado de fora (sem conserto automático) diz o que mudar no EDL."""
    val = c.get("valor") if isinstance(c.get("valor"), dict) else {}
    ach = [x for x in val.get("achados") or [] if isinstance(x, dict)]
    planos = sorted({str(x.get("id")) for x in ach})
    t = next((x.get("t") for x in ach if x.get("t") is not None), None)
    quando_ = f" em {_s(t[0] if isinstance(t, list) and t else t)}" if t is not None else ""
    um = len(planos) == 1
    base = (f"o som do lugar no apoio {', '.join(planos[:3])}{quando_} tem conversa de fundo: pela sua regra (apoio com conversa "
            f"entra mudo), {'esse apoio entra mudo' if um else 'esses apoios entram mudos'}")
    if externo:
        return f"{base}: mande o EDL de novo com o som direto {'dele' if um else 'deles'} desligado{extra}"
    if parou:
        return f"{base}, mas parei antes de gastar mais tentativas: monto de novo com {'ele mudo' if um else 'eles mudos'}{extra}?"
    return f"{base} e eu confiro de novo sozinho{extra}"


def frase_do_que_falta(checagens: list[dict], *, parou: bool = False, externo: bool = False) -> str:
    """UMA frase do que ainda segura a tentativa e do que o editor vai fazer se o dono disser sim (a pergunta fecha a frase).
    Usa o `valor` que a própria checagem grava (portão ou conferência). Ex.: «o trecho C03 44 s não tem pausa para cortar
    "muito" sem cortar a fala: tiro esse trecho?». Ordem: a primeira checagem que segura, na ordem da conferência."""
    seguram = [c for c in checagens or [] if isinstance(c, dict) and not c.get("ok") and c.get("bloqueia", True)]
    if not seguram:
        return "a conferência ainda segura o filme: quer que eu tente outro caminho?"
    # 16/12 (onda 9): o que já é regra fixa do dono (REGRAS_FIXAS, acima: apoio com conversa no som direto entra mudo) nunca
    # vira pergunta (v19: «deixo esse apoio mudo?», e isso já era regra dele). A frase fala do primeiro ponto que pede decisão; se
    # só sobra regra fixa, diz o que o editor faz sozinho, sem pergunta.
    c = next((x for x in seguram if not so_regra_fixa(x)), None)
    extra = f" (e mais {len(seguram) - 1} ponto{'s' if len(seguram) > 2 else ''})" if len(seguram) > 1 else ""
    if c is None:
        return _frase_regra_fixa(seguram[0], extra, parou=parou, externo=externo)
    cid, val = str(c.get("id") or ""), c.get("valor") if isinstance(c.get("valor"), dict) else {}
    if cid == "fala_cortada":
        pr = next((x for x in val.get("problemas") or [] if isinstance(x, dict)), None)
        if pr:
            onde = f"o trecho {pr.get('fonte', '?')} {_s(pr.get('s'))}"
            if pr.get("onde") == "inicio":
                return f"{onde} começa colado em outra fala, antes de «{pr.get('palavra', '?')}»: tiro esse trecho{extra}?"
            return f"{onde} não tem pausa para cortar «{pr.get('palavra', '?')}» sem cortar a fala: tiro esse trecho{extra}?"
    if cid == "voz_externa":
        # 16/12 (onda 9): o som direto do apoio é regra fixa (entra mudo sozinho); a pergunta é só sobre a voz de fora DENTRO da fala
        ach = [x for x in val.get("achados") or [] if isinstance(x, dict) and x.get("tipo") != "som_direto"]
        if ach:
            return f"tem uma voz de fora dentro da fala em {_s((ach[0].get('t') or [None])[0] if isinstance(ach[0].get('t'), list) else ach[0].get('t'))}: tiro esse trecho{extra}?"
    if cid == "tom_sala_sem_voz":
        return f"o som de fundo da sala ainda soa como gente falando: tiro esse fundo e deixo só o ruído do lugar{extra}?"
    if cid == "quadros_pretos":
        sp = val.get("sem_plano") if isinstance(val, dict) else None
        if sp and isinstance(sp, list) and isinstance(sp[0], dict) and isinstance(sp[0].get("t"), list):
            a, b = sp[0]["t"][:2]
            return f"fica tela preta de {a:.1f} a {b:.1f} s sem imagem para cobrir: estico o plano vizinho{extra}?".replace(".", ",", 2)
    if cid == "legenda_x_fala":
        return f"a legenda não bate com o que foi dito: refaço a legenda pela fala{extra}?"
    if cid == "pedido_atendido":
        it = next((x for x in val.get("itens") or [] if isinstance(x, dict) and x.get("estado") == "nao_atendido"), None)
        if it:
            return f"o item «{str(it.get('texto') or it.get('item') or '?')[:80]}» do seu pedido não está no filme: refaço a versão para cumprir esse item{extra}?"
    # 17/12 (onda 11, vender sem medo): nada de «quer que eu tente outro caminho?» genérico. A frase diz O QUE aparece no filme (a
    # frase da TABELA), ONDE (o primeiro instante que a checagem gravou) e O QUE o editor recomenda fazer (ACOES).
    return f"{_o_que(chave_da_tabela(c))}{_onde(c)}: {acao_recomendada(chave_da_tabela(c))}{extra}?"


# ------------------------------------------------------------------ 17/12 (onda 11): pergunta com opções curtas
# Ordem do dono ("vender e usar sem medo"): toda parada que pede o dono diz o que falta, o que o editor recomenda e dá botões curtos.
# checagem: (o que o editor faz se o dono disser sim, rótulo curto do botão)
ACOES: dict[str, tuple[str, str]] = {
    "fala_cortada": ("tiro esse trecho", "Tire esse trecho"),
    "voz_externa": ("tiro esse trecho", "Tire esse trecho"),
    "cobertura_sintonia": ("tiro o apoio que fica fora de sincronia", "Tire esse apoio"),
    "frase_repetida": ("tiro a frase que se repete", "Tire a repetição"),
    "tom_sala_sem_voz": ("tiro esse fundo e deixo só o ruído do lugar", "Tire o fundo"),
    "legenda_x_fala": ("refaço a legenda pela fala", "Refaça a legenda"),
    "formato": ("gero o arquivo de novo no formato de entrega", "Gere de novo"),
    "duracao": ("monto o arquivo de novo com a duração certa", "Monte de novo"),
    "sincronia": ("monto o arquivo de novo com som e imagem juntos", "Monte de novo"),
    "lufs": ("ajusto o volume geral para o padrão das redes", "Ajuste o volume"),
    "true_peak": ("baixo o pico do som", "Baixe o pico"),
    "quadros_pretos": ("cubro a tela preta com o plano vizinho", "Cubra a tela preta"),
    "zona_segura": ("subo o texto para dentro da área segura", "Suba o texto"),
    "logo_100": ("troco a logo pelo vetor (SVG) inteiro e nítido", "Troque a logo"),
    "legenda_sobre_rosto": ("mudo a legenda de lugar para não cobrir o rosto", "Mude a legenda"),
    "telas_desfocadas": ("desfoco essa tela", "Desfoque a tela"),
    "regra_memoria": ("aplico a regra que você ensinou", "Aplique a regra"),
    "cor_medida": ("acerto a cor desse plano", "Acerte a cor"),
    "fatos": ("tiro esse número da tela até ser conferido", "Tire o número"),
    "fatos:texto": ("tiro esse texto da tela", "Tire o texto"),
    "estab_borda": ("refaço a estabilização com um corte um pouco maior", "Refaça a estabilização"),
    "voz_natural": ("deixo o fundo da voz constante entre os trechos", "Acerte o fundo"),
    "legenda_contraste": ("reforço o contraste da legenda", "Reforce a legenda"),
    "logo_animada": ("ponho a logo com animação de entrada", "Anime a logo"),
    "sons_reais": ("troco esse efeito sonoro por outro do banco", "Troque o efeito"),
    "pedido_atendido": ("refaço a versão para cumprir esse item", "Refaça com o item"),
    "retencao": ("corto o trecho parado", "Corte o trecho parado"),
    "variedade": ("troco o que está repetido dos últimos filmes", "Troque o repetido"),
    "duracao_pedida": ("refaço buscando mais material para chegar na duração pedida", "Refaça no tempo pedido"),
    "taxa_fala": ("volto a fala para a velocidade natural", "Volte a velocidade"),
    "legenda_palavras": ("tiro a palavra duvidosa da legenda", "Tire a palavra"),
    "tela_cor_unica": ("tiro ou encurto a transição que cobre a tela", "Tire a transição"),
    "olho_ia": ("corrijo o defeito que a revisão achou", "Corrija o defeito"),
}
ACAO_PADRAO = ("refaço esse ponto por outro caminho", "Refaça esse ponto")
OPCAO_OUTRO = {"id": "outro_caminho", "rotulo": "Tente outro caminho"}
OPCAO_EU = {"id": "eu_olho", "rotulo": "Eu olho e decido"}


def acao_recomendada(cid: str) -> str:
    return ACOES.get(str(cid), ACAO_PADRAO)[0]


def _o_que(cid: str) -> str:
    """O que aparece no filme, em minúscula ("um texto fica embaixo dos botões..."); checagem sem nome: o nome do código."""
    t = TABELA.get(str(cid))
    if not t:
        return f"a conferência «{str(cid).replace('_', ' ')}» ainda segura o filme"
    return t[1][0].lower() + t[1][1:]


def _onde(c: dict) -> str:
    q = quando((c or {}).get("valor"))
    return f" (em {_s(q[0])})" if q else ""


def pergunta_do_que_falta(checagens: list[dict], *, parou: bool = True, externo: bool = False) -> dict:
    """17/12 (onda 11): a pergunta inteira de uma parada: {"frase", "opcoes": [{id, rotulo}], "recomendo": id, "checagem"}.
    `frase` é a mesma de `frase_do_que_falta` (o que falta + o que o editor recomenda); as opções são curtas, a primeira é a
    recomendada. EDL mandado de fora: sem conserto automático, a única opção é mandar o EDL corrigido."""
    seguram = [c for c in checagens or [] if isinstance(c, dict) and not c.get("ok") and c.get("bloqueia", True)]
    frase_ = frase_do_que_falta(checagens, parou=parou, externo=externo)
    if externo:
        return _para_tela({"frase": frase_, "opcoes": [{"id": "mandar_edl", "rotulo": "Mando o EDL corrigido"}], "recomendo": "mandar_edl",
                           "checagem": str((seguram[0] if seguram else {}).get("id") or "") or None})
    c = next((x for x in seguram if not so_regra_fixa(x)), None)
    if c is None and seguram:                       # só regra fixa do dono: o sim é aplicar a regra
        sim = {"id": "sim", "rotulo": "Monte com o apoio mudo"}
        cid = str(seguram[0].get("id") or "")
    elif c is None:
        sim = {"id": "sim", "rotulo": "Tente outro caminho"}
        return _para_tela({"frase": frase_, "opcoes": [sim, OPCAO_EU], "recomendo": "sim", "checagem": None})
    else:
        cid = str(c.get("id") or "")
        sim = {"id": "sim", "rotulo": ACOES.get(chave_da_tabela(c), ACAO_PADRAO)[1]}
    p = _para_tela({"frase": frase_, "opcoes": [sim, OPCAO_OUTRO, OPCAO_EU], "recomendo": "sim", "checagem": cid or None})
    if c is not None and cid == "pedido_atendido":
        # 18/12 (prova 7): «Refaça com o item.» fazia a conversa perguntar QUAL item antes do cartão (3 toques). O botão já
        # leva o pedido inteiro, com os itens que faltaram pelo nome.
        val = c.get("valor") if isinstance(c.get("valor"), dict) else {}
        faltam = [str(y.get("descricao") or y.get("texto") or "").strip()
                  for y in list(val.get("conceito") or []) + list(val.get("itens") or [])
                  if isinstance(y, dict) and y.get("estado") == "nao_atendido"]
        faltam = [x for x in faltam if x][:6]
        if faltam:
            p["texto_sim"] = ("Refaça cumprindo os itens do pedido que faltaram: " + "; ".join(f"«{x[:140]}»" for x in faltam)
                              + ". O resto fica como está.")
    return p


def pergunta_simples(frase_: str, rotulo_sim: str = "Tente outro caminho") -> dict:
    """Parada sem checagem para apontar (a direção não gerou versão nova, cérebro fixture): a frase do motivo e as opções curtas."""
    return _para_tela({"frase": frase_, "opcoes": [{"id": "sim", "rotulo": rotulo_sim}, OPCAO_EU], "recomendo": "sim", "checagem": None})


def _para_tela(p: dict) -> dict:
    """Revisão da onda 11: a tela nova (apps/web, ProjetoNovo) já lê `precisa_de_voce.pergunta.pergunta` (o texto) e
    `.sim` (o rótulo do botão que responde na conversa). Sem estas duas chaves a pergunta com opções nunca aparecia e o botão
    ficava no genérico «Pode tentar outro caminho»."""
    p["pergunta"] = p.get("frase")
    rec = next((o for o in p.get("opcoes") or [] if o.get("id") == p.get("recomendo")), None)
    if rec and rec.get("id") != "mandar_edl":
        p["sim"] = rec.get("rotulo")
    return p
