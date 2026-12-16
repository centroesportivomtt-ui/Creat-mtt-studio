"""LINGUAGENS de vídeo (16/12, releitura do editor, onda 5 «cada filme com a sua cara»).

Por quê: até 15/12 os "modelos de vídeo" (memoria/modelos/*.json) eram quatro variações do mesmo filme: o mesmo gancho, o mesmo
fecho de 3,6 s, a mesma legenda, a mesma trilha e o zoom alternando 1,00/1,12 a cada frase com um push de 1,02 em todo plano. O
diagnóstico de 15/12 mediu ~100% de semelhança de assinatura entre filmes de nichos diferentes e 0 plano afastando. Uma
LINGUAGEM é um sistema fechado: tipografia, paleta, cor da imagem (look de etapas/cor_looks.json), grafismos do kit
permitidos, banco de transições curado (só as que existem no motor: os apelidos do modelo e shaders vendorizados do
gl-transitions), curva de câmera, densidade de texto, mixagem e fecho próprios (no máximo 2 s, com movimento).

Registro único consultável por código: `todas()`, `obter(id)`, `ids()`, `texto_para_prompt(id=None)` (o mesmo texto para
Claude e Gemini: o diretor só promete o que existe) e as funções de validação que o resolvedor usa (fora da lista = aviso e cai
no padrão da linguagem; nunca quebra). Os dados ficam em linguagens.json ao lado.

Compatibilidade: direção guardada SEM `linguagem` re-resolve como foi entregue (o resolvedor só liga o contrato novo quando a
direção declara a linguagem ou quem chama pede `contrato_linguagem=True`).
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

ARQ = Path(__file__).with_name("linguagens.json")

# 16/12: o que a câmera pode fazer por momento (contrato aberto). "aproximar" só existe quando o diretor pôs `push` no bloco
# (decisão dele, não padrão); "punch_auge" só vale no bloco do AUGE marcado (trilha.drop_em ou função de auge).
CAMERAS = ("parado", "afastar", "punch_auge", "deriva", "troca_eixo")
FECHOS = ("logo", "texto", "nenhum")
FECHO_MAX_S = 2.0                     # regra do dono (onda 4/5): fecho de no máximo 2 s, com movimento
FECHO_NENHUM_CAUDA = 0.3              # sem fecho: só um respiro depois da última fala
FUNCOES_AUGE = ("climax", "clímax", "virada", "auge", "drop", "pico")
# a transição que é corte seco (não tem efeito): repetir corte não é "transição igual duas vezes seguidas"
CORTE_SECO = "corte_batida"
# transições com a marca da casa (Aba 71): nunca em peça de cliente (decisão do dono, 15/12)
TRANSICOES_DA_CASA = ("aba71",)
# grafismos que desenham o texto de tela do bloco (props adaptadas no resolvedor); os outros do kit têm contrato próprio
TEXTO_TELA_MODELOS = ("rotulo", "palavra_tela", "palavra_cores", "carimbo")
LEGENDA_FAMILIA_ESTILO = {"inter": "padrao", "inter_cinetica": "cinetico", "inter_serifa": "cinema"}
LEGENDA_CORES = ("vermelho", "ambar")
MUSICA_DB = (-26.0, -8.0)             # volume da música que o contrato aceita (dB da trilha antes do ducking)
VEL_TRECHO = (1.0, 1.25)              # velocidade por trecho de fala (onda 4: fala a 1,0; acelerar só por decisão, trecho a trecho)

# câmera em quadros-chave do EDL ([u, zoom, cx, cy], u = 0..1 no plano; a montagem interpola com smoothstep)
ZOOM_ABERTO = 1.0
ZOOM_FECHADO = 1.12                   # o "parado fechado": só quando o plano anterior é do MESMO take com o mesmo enquadre
AFASTAR_DE = 1.14                     # afastar: 1,14 -> 1,00 ao longo do plano (abre a cena)
DERIVA_ZOOM = 1.08                    # deriva lateral precisa de folga: a janela anda dentro da fonte
DERIVA_DX = 0.03
PUNCH = ((0.0, 1.0), (0.10, 1.14), (1.0, 1.18))
EIXO_B_ZOOM = 1.16                    # troca de eixo: a 2a metade do plano reenquadra fechado e do outro lado
EIXO_B_DX = 0.04
EIXO_MIN_S = 1.6                      # plano mais curto que isto não troca de eixo (vira parado)


# 16/12 (onda 5b, «o acervo novo entra no filme»): filtro de cor (LUT .cube) e textura do acervo que cada linguagem usa quando a
# direção não escolhe. Só entra se o item EXISTE na biblioteca do servidor (o resolvedor confere; sem o item, o filme sai sem
# ele, como hoje). Intensidade do filtro baixa de propósito (ele vem por cima da cor por ambiente, que já é a correção) e
# opacidade da textura de 4 a 12% (grão que se sente e não se vê). `None` = a linguagem não usa (comunicado: imagem limpa).
# Um campo `acervo` na própria linguagem (linguagens.json) vence esta tabela.
LUT_INTENSIDADE = (0.05, 1.0)
LUT_INTENSIDADE_PADRAO = 0.45
TEXTURA_OPACIDADE = (0.04, 0.12)
TEXTURA_OPACIDADE_PADRAO = 0.06
ACERVO_PADRAO: dict[str, dict] = {
    "bastidor_vivo": {"lut": {"id": "cinema-quente", "intensidade": 0.35}, "textura": {"id": "grao-fino", "opacidade": 0.06}},
    "comunicado_claro": {"lut": None, "textura": None},
    "oferta_varejo": {"lut": {"id": "verao-vivo", "intensidade": 0.4}, "textura": None},
    "treino_energia": {"lut": {"id": "bleach-bypass", "intensidade": 0.35}, "textura": {"id": "grao-medio", "opacidade": 0.07}},
    "cinema_documental": {"lut": {"id": "cinema-quente", "intensidade": 0.5}, "textura": {"id": "grao-medio", "opacidade": 0.08}},
    "tech_preciso": {"lut": {"id": "cinema-frio", "intensidade": 0.35}, "textura": None},
    "vlog_leve": {"lut": {"id": "matte-pastel", "intensidade": 0.3}, "textura": {"id": "grao-fino", "opacidade": 0.05}},
    "institucional_premium": {"lut": {"id": "teal-laranja-suave", "intensidade": 0.3}, "textura": {"id": "grao-fino", "opacidade": 0.04}},
}


def acervo_padrao(lg: dict | None) -> dict:
    """{"lut": {id, intensidade} | None, "textura": {id, opacidade} | None} da linguagem (cópia; sem linguagem: {}).
    Intensidade e opacidade já dentro das faixas (LUT_INTENSIDADE, TEXTURA_OPACIDADE)."""
    if not lg:
        return {}
    base = lg.get("acervo") if isinstance(lg.get("acervo"), dict) else ACERVO_PADRAO.get(str(lg.get("id") or ""), {})
    out: dict = {}
    lut = base.get("lut")
    if isinstance(lut, dict) and lut.get("id"):
        out["lut"] = {"id": str(lut["id"]), "intensidade": min(LUT_INTENSIDADE[1], max(
            LUT_INTENSIDADE[0], float(lut.get("intensidade", LUT_INTENSIDADE_PADRAO))))}
    else:
        out["lut"] = None
    tx = base.get("textura")
    if isinstance(tx, dict) and tx.get("id"):
        out["textura"] = {"id": str(tx["id"]), "opacidade": min(TEXTURA_OPACIDADE[1], max(
            TEXTURA_OPACIDADE[0], float(tx.get("opacidade", TEXTURA_OPACIDADE_PADRAO))))}
    else:
        out["textura"] = None
    return out


# 16/12 (onda 6, HyperFrames no kit): estilos de legenda e transições HyperFrames que cada linguagem aceita. A lista é a
# intenção; o que vale no filme é a interseção com os blocos de prova verde do kit (packages/kit/hyperframes/provas.json),
# então bloco que perdeu a prova some daqui sozinho. Nenhum bloco tem marca da creat.MTT (servem para filme de cliente).
HYPERFRAMES_POR_LINGUAGEM: dict[str, dict[str, tuple[str, ...]]] = {
    "bastidor_vivo": {"legendas": ("hf_leg_destaque", "hf_leg_pilula", "hf_leg_recorte"),
                      "transicoes": ("hf_tr_rabisco", "hf_tr_flash", "hf_tr_colagem")},
    "comunicado_claro": {"legendas": ("hf_leg_peso", "hf_leg_recorte"), "transicoes": ("hf_tr_veu", "hf_tr_mergulho", "hf_tr_grade")},
    "oferta_varejo": {"legendas": ("hf_leg_destaque", "hf_leg_degrade", "hf_leg_impacto", "hf_leg_emoji"),
                      "transicoes": ("hf_tr_flash", "hf_tr_parede", "hf_tr_grade")},
    "treino_energia": {"legendas": ("hf_leg_impacto", "hf_leg_glitch", "hf_leg_neon_acento"),
                       "transicoes": ("hf_tr_grade", "hf_tr_parede", "hf_tr_flash")},
    "cinema_documental": {"legendas": ("hf_leg_peso",), "transicoes": ("hf_tr_luz", "hf_tr_mergulho", "hf_tr_veu")},
    "tech_preciso": {"legendas": ("hf_leg_matriz", "hf_leg_glitch", "hf_leg_neon"), "transicoes": ("hf_tr_grade", "hf_tr_mergulho")},
    "vlog_leve": {"legendas": ("hf_leg_pilula", "hf_leg_emoji", "hf_leg_degrade"), "transicoes": ("hf_tr_colagem", "hf_tr_rabisco", "hf_tr_luz")},
    "institucional_premium": {"legendas": ("hf_leg_peso", "hf_leg_recorte"), "transicoes": ("hf_tr_luz", "hf_tr_veu", "hf_tr_mergulho")},
}


def hyperframes_da_linguagem(lid: str | None) -> dict[str, list[str]]:
    """{"legendas": [...], "transicoes": [...]}: os blocos HyperFrames da linguagem que têm prova verde AGORA no kit."""
    from motor.etapas.montagem.overlay import hf_blocos   # import tardio: a montagem só carrega quando alguém pergunta
    quer = HYPERFRAMES_POR_LINGUAGEM.get(str(lid or "")) or {}
    leg, tr = hf_blocos("legenda"), hf_blocos("transicao")
    return {"legendas": [b for b in quer.get("legendas", ()) if b in leg], "transicoes": [b for b in quer.get("transicoes", ()) if b in tr]}


def camada_transicao_hf(bloco: str, corte: float, lid: str | None = None, texto: str | None = None, n: int = 1,
                        reserva: dict | None = None) -> dict | None:
    """A camada de motion de uma transição HyperFrames que passa pelo corte em `corte` (s): o pico medido na prova (o quadro
    mais coberto) cai no corte; a de entrada coberta começa no corte. None se o bloco não tem prova ou (com `lid`) não é da
    linguagem: quem chama mantém a transição de sempre.
    16/12 (fechamento da onda 6, achados do revisor): bloco que pede o texto do filme (`requer_texto`, a parede de palavras)
    sem `texto` também devolve None (nada de palavra inventada). `reserva`: a camada do kit que estaria ali; se o render do
    HyperFrames falhar, ela volta no lugar (overlay._hf_preparar), em vez de o corte ficar seco."""
    from motor.etapas.montagem.overlay import hf_blocos
    rec = hf_blocos("transicao").get(bloco)
    if not rec or (lid and bloco not in hyperframes_da_linguagem(lid)["transicoes"]):
        return None
    if rec.get("requer_texto") and not str(texto or "").strip():
        return None
    dur = float(rec.get("duracao_padrao") or 1.0)
    pico = 0.0 if rec.get("entrada_coberta") else float((rec.get("prova") or {}).get("pico") or 0.5)
    de = max(0.0, float(corte) - pico * dur)
    props = {"texto": texto} if texto else {}
    if isinstance(reserva, dict) and reserva.get("modelo"):
        props["reserva"] = dict(reserva)                 # dentro de props: o schema da camada não aceita chave nova
    return {"id": f"hftr{n}", "modelo": bloco, "de": round(de, 3), "ate": round(de + dur, 3), "props": props}


@lru_cache(maxsize=1)
def _dados() -> dict:
    return json.loads(ARQ.read_text(encoding="utf-8"))


def todas() -> dict[str, dict]:
    """id -> linguagem (cópia: quem chama pode mexer sem estragar o registro)."""
    return copy.deepcopy(_dados()["linguagens"])


def ids() -> list[str]:
    return list(_dados()["linguagens"])


def obter(lid: str | None) -> dict | None:
    lg = _dados()["linguagens"].get(str(lid or ""))
    return {**copy.deepcopy(lg), "id": str(lid)} if lg else None


def padrao_para(modelo: str | None = None, modo: str | None = None, estilo: str | None = None) -> str:
    """A linguagem que combina com o modelo de vídeo e o modo de edição de antes (para a direção nova que não declarou)."""
    d = _dados()
    if estilo == "cinema":
        return "cinema_documental"
    if modo and modo in d.get("padrao_por_modo", {}):
        return d["padrao_por_modo"][modo]
    return d.get("padrao_por_modelo", {}).get(str(modelo or ""), "bastidor_vivo")


def da_direcao(direcao: dict, *, forcar: bool | None = None, modelo: str | None = None, modo: str | None = None) -> tuple[dict | None, list[str]]:
    """(linguagem, avisos) da direção. Direção que declara `linguagem` liga o contrato novo; id desconhecido vira aviso e o
    padrão do modelo. Sem o campo: None (direção guardada, re-resolve como foi entregue), a não ser que quem chama force
    (`forcar=True`: direção recém-escrita), e aí vale o padrão do modelo/modo. `forcar=False` desliga sempre."""
    avisos: list[str] = []
    if forcar is False:
        return None, avisos
    pedida = direcao.get("linguagem")
    if pedida:
        lg = obter(pedida)
        if lg:
            return lg, avisos
        pad = padrao_para(modelo or direcao.get("modelo"), modo, direcao.get("estilo"))
        avisos.append(f"linguagem «{pedida}» não existe ({', '.join(ids())}): entrou {pad}, a padrão do modelo")
        return obter(pad), avisos
    if forcar:
        return obter(padrao_para(modelo or direcao.get("modelo"), modo, direcao.get("estilo"))), avisos
    return None, avisos


# ---------------------------------------------------------------- validação (fora da lista = aviso e padrão da linguagem)
def bloco_e_auge(direcao: dict, bloco: dict) -> bool:
    """O AUGE marcado: o bloco do drop da trilha; sem drop, o de função de auge (clímax, virada)."""
    drop = (direcao.get("trilha") or {}).get("drop_em")
    if drop:
        return bloco.get("id") == drop
    return str(bloco.get("funcao") or "").lower() in FUNCOES_AUGE


def transicoes_validas(lg: dict, disponiveis, cliente: bool = False) -> list[str]:
    """O banco da linguagem filtrado pelo que existe AGORA no motor (`disponiveis(nome) -> bool`) e pela dona da peça."""
    out = []
    for t in lg.get("transicoes") or []:
        if cliente and t in TRANSICOES_DA_CASA:
            continue
        if t == CORTE_SECO or disponiveis(t):
            out.append(t)
    return out or [CORTE_SECO]


def escolher_transicao(pedida: str | None, banco: list[str], anterior: str | None, quem: str) -> tuple[str, str | None]:
    """A transição do bloco: a pedida se está no banco; senão a padrão (1a do banco) com aviso. Igual à anterior (fora o
    corte seco): a próxima do banco, com aviso. Devolve (nome, aviso ou None)."""
    aviso = None
    t = pedida
    if t not in banco:
        t = next((x for x in banco if x != anterior or x == CORTE_SECO), banco[0])
        if pedida:
            aviso = f"{quem}: transição «{pedida}» fora da linguagem; entrou «{t}»"
    if t == anterior and t != CORTE_SECO:
        i = banco.index(t)
        prox = next((banco[(i + k) % len(banco)] for k in range(1, len(banco) + 1) if banco[(i + k) % len(banco)] != anterior), t)
        if prox != t:
            aviso = f"{quem}: transição «{t}» repetiria a do bloco anterior; entrou «{prox}»"
            t = prox
    return t, aviso


def escolher_grafismo(pedido: str | None, lg: dict, anterior: str | None, quem: str) -> tuple[str, str | None]:
    """O modelo do kit que desenha o texto de tela: o pedido se a linguagem permite; senão o padrão dela, com aviso. Igual ao
    texto de tela anterior: o próximo da lista (nenhum grafismo igual duas vezes seguidas)."""
    lista = [m for m in (lg.get("texto_tela") or []) if m in TEXTO_TELA_MODELOS] or ["rotulo"]
    aviso = None
    g = pedido
    if g not in lista:
        if pedido:
            aviso = f"{quem}: grafismo «{pedido}» fora da linguagem; entrou «{lista[0]}»"
        g = lista[0]
    if g == anterior and len(lista) > 1:
        i = lista.index(g)
        novo = lista[(i + 1) % len(lista)]
        if pedido:
            aviso = f"{quem}: grafismo «{g}» repetiria o anterior; entrou «{novo}»"
        g = novo
    return g, aviso


def cor_valida(look: str | None, lg: dict, existe) -> str | None:
    """Look do bloco aceito pela linguagem e existente na biblioteca de cor (`existe(look)`), senão None."""
    return look if look and look in (lg.get("cor") or {}).get("permitidos", []) and existe(look) else None


def legenda_estilo(lg: dict, pedido: dict | None, estilo_direcao: str | None) -> tuple[dict, list[str]]:
    """Família, cor e peso da legenda validados contra a linguagem. A família escolhe o modelo do kit de verdade
    (inter = legenda, inter_cinetica = legenda_cinetica, inter_serifa = legenda_cinema); a cor vira `corChave`; o peso fica
    gravado em `legendas.estilo` (o overlay de hoje não o desenha: pendência da frente do kit)."""
    lgd = lg.get("legenda") or {}
    pedido = pedido or {}
    avisos = []
    fam = pedido.get("familia")
    if estilo_direcao and not fam:
        fam = next((f for f, e in LEGENDA_FAMILIA_ESTILO.items() if e == estilo_direcao), None)
    if fam not in (lgd.get("familias") or []):
        if pedido.get("familia") or estilo_direcao:
            avisos.append(f"legenda: família «{pedido.get('familia') or estilo_direcao}» fora da linguagem {lg.get('id')}; entrou "
                          f"«{lgd.get('familia', 'inter')}»")
        fam = lgd.get("familia", "inter")
    cor = pedido.get("cor")
    if cor not in (lgd.get("cores") or LEGENDA_CORES):
        if cor:
            avisos.append(f"legenda: cor «{cor}» fora da linguagem; entrou «{lgd.get('cor', 'vermelho')}»")
        cor = lgd.get("cor", "vermelho")
    peso = pedido.get("peso")
    if peso not in (lgd.get("pesos") or ["regular", "forte"]):
        if peso:
            avisos.append(f"legenda: peso «{peso}» fora da linguagem; entrou «{lgd.get('peso', 'forte')}»")
        peso = lgd.get("peso", "forte")
    return {"familia": fam, "estilo": LEGENDA_FAMILIA_ESTILO.get(fam, "padrao"), "cor": cor, "peso": peso}, avisos


def musica(lg: dict, trilha: dict | None) -> tuple[float, dict, list[str]]:
    """(ganho_db, ducking, avisos): o volume pedido na direção (`trilha.volume_db`, dentro de MUSICA_DB) ou o da linguagem."""
    mix = lg.get("mix") or {}
    duck = dict(mix.get("ducking") or {"db": 10, "desce": 0.4, "sobe": 0.55})
    ganho = float(mix.get("musica_db", -14))
    avisos = []
    tr = trilha or {}
    if tr.get("volume_db") is not None:
        v = float(tr["volume_db"])
        # 16/12 (fechamento da onda 5, achado do revisor): o schema aceita -30 a -6 (direção válida não pode morrer por isso),
        # o motor mistura de -26 a -8. Fora da faixa do motor: o valor MAIS PRÓXIMO, com aviso (antes o pedido era descartado
        # em silêncio pelo da linguagem, e -28 virava -14)
        ganho = min(MUSICA_DB[1], max(MUSICA_DB[0], v))
        if ganho != v:
            avisos.append(f"música: volume {v:g} dB fora de {MUSICA_DB[0]:g} a {MUSICA_DB[1]:g}; ficou {ganho:g} dB")
    if tr.get("ducking_db") is not None:
        duck["db"] = max(0.0, min(18.0, float(tr["ducking_db"])))
    return ganho, duck, avisos


def fecho(lg: dict, fe: dict | None) -> tuple[str, str, float, list[str]]:
    """(tipo, modelo, dur, avisos): o fecho pedido (logo, só texto ou nenhum) ou o da linguagem, sempre <= 2 s."""
    f = lg.get("fecho") or {}
    tipo = (fe or {}).get("tipo") or f.get("tipo", "logo")
    avisos = []
    if tipo not in FECHOS:
        avisos.append(f"fecho «{tipo}» não existe ({', '.join(FECHOS)}); ficou o da linguagem ({f.get('tipo', 'logo')})")
        tipo = f.get("tipo", "logo")
    if tipo == "logo":
        modelo = f.get("modelo") if f.get("tipo") == "logo" else "fecho_logo"
    elif tipo == "texto":
        modelo = "cartao_tipo"
    else:
        modelo = ""
    dur = min(FECHO_MAX_S, float(f.get("dur", FECHO_MAX_S))) if tipo != "nenhum" else FECHO_NENHUM_CAUDA
    return tipo, modelo or "fecho_logo", round(dur, 3), avisos


def velocidade_trecho(v, quem: str) -> tuple[float | None, str | None]:
    """Velocidade de um trecho de fala decidida pelo diretor (1,0 a 1,25). Fora da faixa: aviso e o valor mais próximo."""
    if v is None:
        return None, None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None, f"{quem}: velocidade «{v}» inválida; ficou a do filme"
    y = min(VEL_TRECHO[1], max(VEL_TRECHO[0], x))
    return y, (f"{quem}: velocidade {x:g} fora de {VEL_TRECHO[0]:g} a {VEL_TRECHO[1]:g}; ficou {y:g}" if abs(y - x) > 1e-9 else None)


# ---------------------------------------------------------------- câmera
def enquadre(tipo: str, cx: float, cy: float, lado: int = 1) -> list[list[float]]:
    """Quadros-chave do EDL para a câmera do momento. `lado` (±1) é o sentido da deriva e o lado da troca de eixo."""
    r = lambda x: round(float(x), 3)   # noqa: E731
    if tipo == "afastar":
        return [[0, AFASTAR_DE, r(cx), r(cy)], [1, ZOOM_ABERTO, r(cx), r(cy)]]
    if tipo == "deriva":
        return [[0, DERIVA_ZOOM, r(cx - lado * DERIVA_DX), r(cy)], [1, DERIVA_ZOOM, r(cx + lado * DERIVA_DX), r(cy)]]
    if tipo == "punch_auge":
        return [[u, z, r(cx), r(cy)] for u, z in PUNCH]
    if tipo == "eixo_b":
        x = r(min(0.95, max(0.05, cx + lado * EIXO_B_DX)))
        return [[0, EIXO_B_ZOOM, x, r(cy)], [1, EIXO_B_ZOOM, x, r(cy)]]
    if tipo == "parado_fechado":
        return [[0, ZOOM_FECHADO, r(cx), r(cy)], [1, ZOOM_FECHADO, r(cx), r(cy)]]
    return [[0, ZOOM_ABERTO, r(cx), r(cy)], [1, ZOOM_ABERTO, r(cx), r(cy)]]   # parado (e eixo_a)


def movimento(kf) -> str:
    """Classifica o enquadre de um plano: parado, afastar, aproximar, punch ou deriva (a régua da prova da onda 5)."""
    kf = [k for k in (kf or []) if isinstance(k, (list, tuple)) and len(k) >= 2]
    if len(kf) < 2:
        return "parado"
    z = [float(k[1]) for k in kf]
    x = [float(k[2]) if len(k) > 2 else 0.5 for k in kf]
    if max(x) - min(x) > 0.01:
        return "deriva"
    if max(z) - min(z) < 0.005:
        return "parado"
    if z[-1] < z[0] - 0.005:
        return "afastar"
    if len(kf) > 2 and float(kf[1][0]) <= 0.2 and z[1] - z[0] > 0.08:
        return "punch"
    return "aproximar"


# ---------------------------------------------------------------- texto para o prompt (Claude e Gemini, o mesmo)
def _linha_lista(xs) -> str:
    return ", ".join(str(x) for x in xs)


def texto_de(lid: str) -> str:
    """O texto de UMA linguagem para o prompt do diretor: o que ela é, quando usar e não usar, e o que existe nela."""
    lg = obter(lid)
    if not lg:
        return ""
    t = lg["tipografia"]
    pal = lg["paleta"]
    cam = lg["camera"]
    fe = lg["fecho"]
    mix = lg["mix"]
    leg = lg["legenda"]
    return "\n".join([
        f"### {lid} — {lg['nome']}",
        f"- Quando usar: {lg['quando_usar']}",
        f"- Quando NÃO usar: {lg['quando_nao_usar']}",
        f"- Pulo do gato: {lg['pulo_do_gato']}",
        f"- Tipografia: título {t['titulo']['familia']} {t['titulo']['peso']}; legenda {leg['familia']} ({leg['estilo']}); apoio "
        f"{t['apoio']['familia']} {t['apoio']['peso']}. Legenda aceita famílias {_linha_lista(leg['familias'])}, cores "
        f"{_linha_lista(leg['cores'])}, pesos {_linha_lista(leg['pesos'])}.",
        f"- Paleta: {_linha_lista(f'{k} {v}' for k, v in pal.items())}. Cor da imagem: {lg['cor']['padrao']} (blocos podem usar "
        f"{_linha_lista(lg['cor']['permitidos'])}).",
        f"- Grafismos do kit permitidos: {_linha_lista(lg['grafismos'])}. Texto de tela do bloco (`grafismo`): "
        f"{_linha_lista(lg['texto_tela'])}.",
        f"- Transições (`saida`, só estas): {_linha_lista(lg['transicoes'])}.",
        f"- Câmera: curva {' > '.join(cam['curva'])}; punch {'só no AUGE marcado' if cam.get('punch_no_auge') else 'não usa'}.",
        f"- Densidade de texto: até {lg['densidade']['texto_por_bloco']} por bloco ({lg['densidade']['nota']}).",
        f"- Mixagem: música {mix['musica_db']} dB, ducking {mix['ducking']['db']} dB sob a fala. Climas de trilha: "
        f"{_linha_lista(lg['trilha']['climas'])}.",
        f"- Fecho: {fe['tipo']} ({fe['modelo']}), {fe['dur']:g} s, com movimento.",
    ])


def texto_para_prompt(lid: str | None = None) -> str:
    """O texto para o prompt (uma linguagem, ou todas com o contrato aberto). Outras frentes leem daqui: o diretor só promete
    o que existe, e o crítico reprova conceito que depende de recurso fora da linguagem."""
    if lid:
        return texto_de(lid)
    cab = ("## Linguagens de vídeo (escolha UMA em `linguagem`; cada filme com a sua cara)\n"
           "Contrato aberto, tudo opcional, validado contra a linguagem (fora da lista vira aviso e o padrão dela): por bloco `cor` "
           "(look), `grafismo` (texto de tela), `saida` (transição do banco), `camera` (parado, afastar, punch_auge, deriva, "
           "troca_eixo); por fala `camera` e `vel` (1,0 a 1,25, só por decisão); `legenda_estilo` {familia, cor, peso}; "
           "`trilha.volume_db` e `trilha.ducking_db`; `fecho.tipo` (logo, texto ou nenhum; sempre até 2 s, com movimento). "
           "Sem câmera decidida vale a curva da linguagem (com planos parados e afastando); punch só no AUGE marcado "
           "(trilha.drop_em). Nenhuma transição, grafismo ou som igual duas vezes seguidas: o editor troca pela próxima e avisa.")
    return "\n\n".join([cab] + [texto_de(i) for i in ids()])
