"""CAMADAS: âncora na palavra e grade única de camadas (16/12/2026, releitura do editor, onda 4).

Por que existe (docs/releitura-editor-2026-12-15.md, onda 4): o grafismo entrava numa posição padrão do bloco ("começo do
bloco + 0,2 s + k x duração"), não na palavra que ele nomeia. Na academia, 6 de cerca de 10 máquinas citadas erravam a palavra
de 1,6 a 15 s, e os 108 EDLs do ar tinham 4 rótulos que terminavam antes de começar (o k-ésimo rótulo nascia depois do fim do
bloco). Este módulo é a régua dos dois lados:

1. Âncora. `achar(na_palavra, palavras)` acha as palavras exatas da fala na linha do tempo do filme (tempo da transcrição já
   levado para o filme pela montagem da voz) e devolve o início da palavra; quem posiciona usa início - 0,1 s (`ANTECIPA`:
   o olho precisa do grafismo um instante antes do ouvido). Nome próprio mal transcrito: o vocabulário confirmado do dono
   vale dos dois lados (a palavra da fala corrigida e a âncora trocada de volta para a grafia do reconhecimento) e a busca é
   aproximada. Palavra não achada: aviso, e o grafismo cai no começo da frase mais próxima (nunca numa posição inventada).
2. Grade. `arrumar(edl)` recusa camada que termina antes de começar (ou de duração zero), tira o rótulo da janela do título
   do gancho e desfaz a sobreposição de caixas de texto no mesmo instante (a caixa vem de montagem/texto_caixas.py, a mesma
   conta dos modelos do kit). `medir(edl)` conta o que está errado sem mexer: é a prova da onda e o aviso de EDL antigo.
A legenda saindo de baixo de cartão opaco fica no overlay (montagem/overlay.py), que desenha as páginas; aqui ela é medida.
"""
from __future__ import annotations

import difflib
import re

from motor.etapas.catalogo import norm, tokens

ANTECIPA = 0.1             # o grafismo nasce 0,1 s antes da palavra (pedido da onda 4: "palavra - 0,1 s")
PAUSA_FRASE = 0.45         # a mesma quebra de frase da legenda (overlay.CINETICA_PAUSA)
RAZAO_MIN = 0.6            # a mesma régua do `de`/`ate` das falas (resolvedor._resolver_fala)
RAZAO_MIN_UMA = 0.7        # âncora de UMA palavra: mais exigente (palavra curta parecida acharia outra)
EMPATE = 0.02              # razões tão próximas são empate: vence a mais perto da referência
FOLGA_GANCHO = 0.1         # o rótulo entra 0,1 s depois do título do gancho sair
TEXTO_MIN = 0.6            # texto que fica com menos que isto no ar não dá para ler: sai (aviso)
FOLGA_COLISAO = 0.05       # a camada de antes sai 0,05 s antes da seguinte entrar na mesma caixa
TOL_TEMPO = 1 / 30         # sobreposição de até 1 quadro não conta (arredondamento de tempos)
JUNTAS = 0.1               # duas camadas que nascem a menos disto uma da outra "nascem juntas" (a 2a espera a 1a sair)

# cartões opacos de tela cheia: a legenda e o texto não aparecem por baixo (overlay.COBRE_LEGENDA sem as palavras em tela,
# que não são opacas: lá elas SÃO a legenda daquele instante)
OPACAS = ("cartao_tipo", "cartao_numero", "cartao_relogio", "palavra_contorno", "fecho", "fecho2", "fecho_logo", "vitrine", "segue_perfil")
# o que só existe ancorado (contrato de 16/12): texto de tela, apoio/b-roll, zoom de impacto, efeito sonoro e palavra em tela.
# 16/12 (onda 5b): o produto citado na fala (`produto_palavra` do kit) também só existe na palavra que o nomeia
ANCORAVEIS = ("rotulo", "palavra_tela", "palavra_cores", "produto_palavra")


# ---------------------------------------------------------------- âncora
def _variantes_alvo(alvo: str, vocabulario: list[dict] | None) -> list[list[str]]:
    """A âncora como o diretor escreveu e, para cada termo confirmado do vocabulário (de -> para), a versão com a grafia
    do reconhecimento de voz: «Cimerian» também procura «sumerian» na transcrição crua."""
    out = [tokens(alvo)]
    a = norm(alvo)
    for v in vocabulario or []:
        de, para = norm(str(v.get("de") or "")), norm(str(v.get("para") or ""))
        if de and para and re.search(rf"(?<![a-z0-9]){re.escape(para)}(?![a-z0-9])", a):
            out.append(re.sub(rf"(?<![a-z0-9]){re.escape(para)}(?![a-z0-9])", de, a).split())
    return [t for k, t in enumerate(out) if t and t not in out[:k]]


def _fluxos(palavras: list[list], corrigir) -> list[tuple[list[str], list[int]]]:
    """Dois fluxos de tokens com o índice da palavra de origem: o cru (como a transcrição escreveu) e o corrigido (vocabulário
    e ortografia da casa, a mesma correção da legenda)."""
    fl = []
    for usar in (False, True):
        if usar and corrigir is None:
            continue
        toks, idx = [], []
        for i, p in enumerate(palavras):
            txt = corrigir(str(p[2])) if usar else str(p[2])
            for t in tokens(txt):
                toks.append(t)
                idx.append(i)
        fl.append((toks, idx))
    return fl


def inicio_da_frase(palavras: list[list], t: float) -> float | None:
    """Começo da frase (quebra em pausa > 0,45 s ou pontuação final) mais próxima de `t`: a frase em que `t` cai (a
    referência é o começo do bloco ou da fala, então é a frase que está sendo dita ali)."""
    if not palavras:
        return None
    inicios = [palavras[0][0]]
    for a, b in zip(palavras, palavras[1:]):
        if b[0] - a[1] > PAUSA_FRASE or re.search(r"[.!?]$", str(a[2]).strip()):
            inicios.append(b[0])
    antes = [x for x in inicios if x <= t + 1e-6]        # a frase em que `t` cai; antes da 1a frase, a 1a
    return float(antes[-1] if antes else inicios[0])


def _parecida(tok: str, alvos: list[list[str]]) -> bool:
    for alvo in alvos:
        for a in alvo:
            if tok == a or (len(a) >= 4 and difflib.SequenceMatcher(None, tok, a).ratio() >= RAZAO_MIN_UMA):
                return True
    return False


def _apara(escopo: list[list], i0: int, i1: int, alvos: list[list[str]], corrigir) -> tuple[int, int]:
    """A janela achada pode trazer uma palavra a mais na ponta («a Sumerian» para «máquina Cimerian»): o grafismo nasce na
    primeira palavra que de fato bate com a âncora, não na vizinha."""
    def bate(i):
        txts = [str(escopo[i][2])] + ([corrigir(str(escopo[i][2]))] if corrigir else [])
        return any(_parecida(t, alvos) for x in txts for t in tokens(x))
    while i0 < i1 and not bate(i0):
        i0 += 1
    while i1 > i0 and not bate(i1):
        i1 -= 1
    return i0, i1


def achar(na_palavra: str, palavras: list[list], *, perto: float = 0.0, janela: tuple[float, float] | None = None,
          vocabulario: list[dict] | None = None, corrigir=None) -> dict:
    """Acha `na_palavra` (as palavras exatas da fala) em `palavras` ([[t0, t1, texto, ...], ...] no tempo do filme).

    Procura dentro de `janela` (o bloco ou a fala) e, se não achar, no filme todo. Devolve
    {"achou", "t" (início da palavra achada, ou o começo da frase mais próxima de `perto`), "fim", "texto", "razao", "motivo"}.
    Empate de razão: vence a ocorrência mais perto de `perto` (a mesma palavra dita duas vezes no bloco)."""
    alvos = _variantes_alvo(na_palavra or "", vocabulario)
    pal = sorted((p for p in palavras if p and len(p) >= 3), key=lambda p: p[0])
    dentro = [p for p in pal if janela is None or (janela[0] - 1e-6 <= p[0] < janela[1] + 1e-6)]
    for escopo in ([dentro, pal] if janela is not None and len(dentro) < len(pal) else [pal]):
        melhor = None                                   # (razão, -distância, i0, i1)
        for toks, idx in _fluxos(escopo, corrigir):
            for alvo in alvos:
                n = len(alvo)
                alvo_s = " ".join(alvo)
                minimo = RAZAO_MIN_UMA if n == 1 else RAZAO_MIN
                for j in range(len(toks)):
                    for m in {n - 1, n, n + 1}:
                        if m <= 0 or j + m > len(toks):
                            continue
                        cand = " ".join(toks[j:j + m])
                        if n == 1 and len(alvo_s) < 4 and cand != alvo_s:
                            continue                    # palavra curta («dor», «sim»): só exata
                        r = difflib.SequenceMatcher(None, cand, alvo_s).ratio()
                        if r < minimo:
                            continue
                        i0, i1 = idx[j], idx[j + m - 1]
                        dist = abs(float(escopo[i0][0]) - perto)
                        chave = (r, -dist)
                        if melhor is None or r > melhor[0] + EMPATE or (abs(r - melhor[0]) <= EMPATE and -dist > melhor[1]):
                            melhor = (chave[0], chave[1], i0, i1)
        if melhor is not None:
            i0, i1 = _apara(escopo, melhor[2], melhor[3], alvos, corrigir)
            return {"achou": True, "t": round(float(escopo[i0][0]), 3), "fim": round(float(escopo[i1][1]), 3),
                    "texto": " ".join(str(p[2]) for p in escopo[i0:i1 + 1]), "razao": round(melhor[0], 3),
                    "motivo": None if escopo is dentro or janela is None else "achada fora do bloco"}
    base = dentro or pal
    t = inicio_da_frase(base, perto)
    return {"achou": False, "t": round(float(perto if t is None else t), 3), "fim": None, "texto": None, "razao": 0.0,
            "motivo": "palavra não achada na fala: começo da frase mais próxima"}


def instante(achado: dict) -> float:
    """Onde o grafismo nasce: 0,1 s antes da palavra achada (nunca antes do zero). Sem a palavra, no começo da frase."""
    return round(max(0.0, float(achado["t"]) - (ANTECIPA if achado.get("achou") else 0.0)), 3)


# ---------------------------------------------------------------- grade de camadas
def _fmt(edl: dict) -> tuple[int, int]:
    f = edl.get("formato") or {}
    return int(f.get("w") or 1080), int(f.get("h") or 1920)


def _caixa(m: dict, W: int, H: int):
    if m.get("modelo") == PRODUTO:                      # 16/12 (onda 5b): a família nova entra na grade com a caixa dela
        return caixa_produto(m.get("props") or {}, W, H)
    from motor.etapas.montagem import texto_caixas as TC
    return TC.caixa_camada(m, W, H)                     # o kit desenha no tamanho do formato da cena (W x H do EDL)


def _junto(a: dict, b: dict) -> float:
    return min(float(a["ate"]), float(b["ate"])) - max(float(a["de"]), float(b["de"]))


def invalidas(motion: list[dict]) -> list[dict]:
    """Camadas que terminam antes de começar ou têm duração zero (ou tempo que não é número)."""
    ruins = []
    for m in motion or []:
        try:
            if not float(m["ate"]) > float(m["de"]) + 1e-6:
                ruins.append(m)
        except (KeyError, TypeError, ValueError):
            ruins.append(m)
    return ruins


def colisoes(edl: dict) -> list[tuple[dict, dict]]:
    """Pares de camadas de texto (caixa medida) no ar ao mesmo tempo (mais de 1 quadro) com as caixas cruzadas. Camada atrás da
    pessoa só colide com outra atrás (a composição as separa da frente)."""
    W, H = _fmt(edl)
    cx = [(m, _caixa(m, W, H)) for m in edl.get("motion") or [] if m not in invalidas([m])]
    cx = [(m, c) for m, c in cx if c is not None]
    out = []
    for i, (a, ca) in enumerate(cx):
        for b, cb in cx[i + 1:]:
            if bool(a.get("atras")) != bool(b.get("atras")):
                continue
            from motor.etapas.montagem.texto_caixas import sobrepoe
            if _junto(a, b) > TOL_TEMPO and sobrepoe(ca, cb):
                out.append((a, b))
    return out


def legenda_sob_cartao(edl: dict) -> list[tuple[dict, dict]]:
    """Páginas da legenda (como o overlay as desenha) no ar por baixo de um cartão opaco de tela cheia."""
    from motor.etapas.montagem import overlay as OV
    mot = edl.get("motion") or []
    if any(m.get("modelo") in OV.MODELOS_LEGENDA for m in mot):
        pags = [m for m in mot if m.get("modelo") in OV.MODELOS_LEGENDA]
    else:
        try:
            pags = OV.camadas_legenda(edl)
        except Exception:  # noqa: BLE001 - legenda de EDL antigo que o overlay de hoje não lê: não entra na conta
            pags = []
    cartoes = [m for m in mot if m.get("modelo") in OPACAS and m not in invalidas([m])]
    return [(p, c) for p in pags for c in cartoes if _junto(p, c) > TOL_TEMPO]


def medir(edl: dict) -> dict:
    """A régua da onda 4, sem mexer no EDL: camadas negativas, de duração zero, caixas de texto sobrepostas, legenda sob
    cartão opaco, rótulo dentro da janela do gancho e grafismo sem âncora (EDL antigo)."""
    mot = edl.get("motion") or []
    neg = [m for m in mot if _num(m.get("ate")) is not None and _num(m.get("de")) is not None and _num(m["ate"]) < _num(m["de"]) - 1e-6]
    zero = [m for m in invalidas(mot) if m not in neg]
    ganchos = [m for m in mot if str(m.get("modelo", "")).startswith("gancho") and m not in invalidas([m])]
    no_gancho = [m for m in mot if m.get("modelo") == "rotulo" and m not in invalidas([m]) and any(_junto(m, g) > TOL_TEMPO for g in ganchos)]
    sem_ancora = [m for m in mot if m.get("modelo") in ANCORAVEIS and not (m.get("ancora") or {}).get("na_palavra")]
    return {"negativas": len(neg), "zero": len(zero), "sobrepostas": len(colisoes(edl)), "legenda_sob_cartao": len(legenda_sob_cartao(edl)),
            "rotulo_no_gancho": len(no_gancho), "sem_ancora": len(sem_ancora)}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _br(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


# 16/12 (fechamento da onda 4, achado do revisor): o som de cada família de camada, como o resolvedor o põe (modelo de vídeo:
# chip -> "chip", texto_tela -> "embaralha", drop -> "impacto"; palavra em tela -> "risco"; contorno -> "abre"). Duas camadas
# que nascem no mesmo instante (chip e rótulo) tinham o som trocado: a grade movia o primeiro som daquele t, não o da camada.
SOM_DA_FAMILIA = {"chip": ("chip",), "chip_serie": ("chip",), "rotulo": ("embaralha", "texto", "texto_tela"),
                  "palavra_tela": ("risco",), "palavra_cores": ("chip",), "cartao_numero": ("impacto", "drop"),
                  "cartao_relogio": ("embaralha",), "palavra_contorno": ("abre",),
                  # 22/12: elementos na tela (etapas/elementos.py)
                  "emoji": ("chip",), "adesivo": ("chip",), "seta": ("risco",), "destaque": ("risco",), "icone_linha": ("risco",),
                  "coracao": ("risco",), "lista_mao": ("risco",), "mascara_coracao": ("whoosh_curto",), "texto_balcao": ("whoosh_curto",),
                  "foto_flutuante": ("whoosh_curto",)}
# 16/12 (fechamento da 5b, achado do revisor): camada cujo som NÃO está no edl.sfx (o `produto_palavra` toca o próprio som
# pelo ctx.cue do kit). Quando a grade empurra ou tira o produto, nenhum som do motor anda junto; antes o único som do mesmo
# instante (o de um som ou cobertura ancorados na mesma palavra) era movido ou apagado com ele.
SEM_SOM_NO_SFX = ("produto_palavra", "placar")          # 22/12: o placar não tem som no edl.sfx


def _mover_som(edl: dict, camada: dict, de_novo: float | None) -> None:
    """O som que nasce com a camada (o resolvedor o põe no `de` dela) anda junto, ou sai com ela (de_novo None). Só um.
    Vários sons no mesmo instante: o da família da camada; sem nenhum da família, o de mesma ordem entre as camadas que
    nascem naquele instante (o resolvedor põe camada e som na mesma ordem)."""
    sfx = edl.get("sfx")
    de_antigo = _num(camada.get("de"))
    if not isinstance(sfx, list) or de_antigo is None:
        return
    no_t = [x for x in sfx if _num(x.get("t")) is not None and abs(float(x["t"]) - de_antigo) < 1e-3]
    if not no_t:
        return
    if str(camada.get("modelo")) in SEM_SOM_NO_SFX:
        return                                           # 16/12: o som dele é do kit; o do mesmo t é de outra camada
    familia = SOM_DA_FAMILIA.get(str(camada.get("modelo")), ())
    da_familia = [x for x in no_t if str(x.get("som") or "") in familia]
    if da_familia:
        s = da_familia[0]
    elif len(no_t) == 1:
        s = no_t[0]
    else:
        juntas = [m for m in edl.get("motion") or [] if _num(m.get("de")) is not None and abs(float(m["de"]) - de_antigo) < 1e-3
                  and str(m.get("modelo")) not in SEM_SOM_NO_SFX]
        k = next((i for i, m in enumerate(juntas) if m is camada), 0)
        s = no_t[min(k, len(no_t) - 1)]
    if de_novo is None:
        sfx.remove(s)
    else:
        s["t"] = round(de_novo, 3)


def tirar(edl: dict, camada: dict) -> None:
    """Tira a camada do filme com os sons dela. 22/12 (revisão): fora do encaixe do rosto (zona segura, número sem fonte) a camada
    saía sozinha e o som dela ficava tocando sem nada na tela. A lista tem um som por item, no instante em que cada um entra."""
    _mover_som(edl, camada, None)                        # antes de tirar: a ordem entre as que nascem juntas
    props = camada.get("props") if isinstance(camada.get("props"), dict) else {}
    if camada.get("modelo") == "lista_mao" and isinstance(edl.get("sfx"), list):
        for it in props.get("itens") or []:
            t = _num(it.get("i")) if isinstance(it, dict) else None
            if t is not None and t > float(camada["de"]) + 0.05:
                s = next((x for x in edl["sfx"] if x.get("som") in SOM_DA_FAMILIA["lista_mao"] and _num(x.get("t")) is not None
                          and abs(float(x["t"]) - t) < 1e-3), None)
                if s is not None:
                    edl["sfx"].remove(s)
    edl["motion"] = [x for x in edl.get("motion") or [] if x is not camada]


TEXTO_DITO = ("rotulo", "palavra_tela")
VIZINHA_S = 1.5              # texto até isto antes ou depois da palavra dele ainda é daquela fala
_SEM_PESO = frozenset(("so", "por", "apenas", "r", "de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "na", "no", "um", "uma", "pra", "para", "com", "hoje", "ja",
                       "aqui", "que", "ta", "ate"))


def textos_fora_da_hora(edl: dict) -> list[dict]:
    """22/12 (batida, v18): a etiqueta «MAÇÃ FUJI» entrou enquanto a fala dizia «tomate». A direção a prendeu em «uma sanfuge» (a
    transcrição errada de «maçã Fuji»); corrigida a legenda, a âncora não existia mais e a etiqueta caiu no começo do bloco. Texto sem
    âncora achada cujas palavras a fala diz, TODAS e juntas, em outro momento do MESMO bloco, e nenhuma delas perto do texto (revisão:
    «TOMATE R$ 7,99» em cima de «o tomate hoje na promoção a 7,99» fica, mesmo que o preço se repita no fim): [{"id", "texto", "de", "t"}] (t = início da palavra)."""
    pal = sorted(((edl.get("legendas") or {}).get("palavras") or []), key=lambda w: w[0])
    from motor.etapas.qa.legenda_palavras import fichas

    def raiz(f: str) -> str:
        return f[:-1] if len(f) > 3 and f.endswith("s") else f
    ditas = [(raiz(f), float(w[0]), float(w[1])) for w in pal for f in fichas(w[2])]
    out = []
    for m in edl.get("motion") or []:
        anc = m.get("ancora")
        if m.get("modelo") not in TEXTO_DITO or not isinstance(anc, dict) or anc.get("achou") or _num(m.get("de")) is None or _num(m.get("ate")) is None:
            continue
        pr = m.get("props") if isinstance(m.get("props"), dict) else {}
        texto = " ".join(str(x) for x in (pr.get("titulo"), pr.get("texto")) if x)
        alvo = [raiz(f) for f in fichas(texto) if f not in _SEM_PESO]
        if not alvo or not any(len(f) > 2 and not f.isdigit() for f in alvo):       # só número («2,99» é dito várias vezes) não diz de quem é
            continue
        de, ate = float(m["de"]), float(m["ate"])
        b = next((b for b in edl.get("blocos") or [] if _num(b.get("t0")) is not None and _num(b.get("t1")) is not None
                  and float(b["t0"]) - 0.1 <= de < float(b["t1"])), None)
        if b is None or any(f in alvo and not f.isdigit() and de - VIZINHA_S <= t <= ate + 0.3 for f, t, _ in ditas):
            continue
        vezes = []
        for i in range(len(ditas)):
            if not float(b["t0"]) - 0.1 <= ditas[i][1] < float(b["t1"]) + 0.1:
                continue
            jan = [d for d in ditas[i:i + len(alvo) + 2]]
            if ditas[i][0] in alvo and set(alvo) <= {d[0] for d in jan} and jan[-1][1] - jan[0][1] < 4.0:
                vezes.append(ditas[i][1])
        if vezes:
            out.append({"id": m.get("id"), "texto": texto[:60], "de": round(float(m["de"]), 3), "t": min(vezes, key=lambda t: abs(t - float(m["de"])))})
    return out


def por_na_hora(edl: dict) -> list[str]:
    """Leva cada texto fora da hora para a palavra dele, com o som; o que não couber no filme sai. No lugar; depois dela vale a grade."""
    avisos = []
    for x in textos_fora_da_hora(edl):
        m = next(k for k in edl["motion"] if k.get("id") == x["id"])
        novo, d = max(0.0, x["t"] - ANTECIPA), float(m["ate"]) - float(m["de"])
        ate = min(novo + d, _num(edl.get("duracao")) or novo + d)
        if ate - novo < TEXTO_MIN:
            tirar(edl, m)
            avisos.append(f"{x['id']} saiu: «{x['texto']}» é dito no fim do filme e não sobra tempo para ler")
            continue
        _mover_som(edl, m, novo)
        m["de"], m["ate"] = round(novo, 3), round(ate, 3)
        m["ancora"] = {**(m.get("ancora") or {}), "t_palavra": round(x["t"], 3), "achou": True}
        avisos.append(f"{x['id']} foi para {_br(novo)} s: «{x['texto']}» entrava enquanto a fala dizia outra coisa")
    return avisos


PLACAR = "placar"
PALAVRA_ENCOLHE = (1.0, 0.9, 0.8, 0.7, 0.6)      # até 60% do corpo: abaixo disso a palavra grande deixa de ser lida no celular


def _ceder_ao_placar(o: dict, placa, W: int, H: int) -> str | None:
    """22/12 (conferência barrou: em 1:1 um nome de 2 linhas cruzava a placa e a grade ENCURTAVA o contador, que sumia antes do 2º
    item): o placar fica a lista inteira e nunca cede. Quem cruza a placa desce (rótulo, palavra grande) ou encolhe (palavra grande);
    devolve o que fez, ou None quando não há jeito (quem chama tira a camada, com aviso). Mexe só nas props de `o`."""
    from motor.etapas.montagem import texto_caixas as TC
    pr = o.get("props")
    if not isinstance(pr, dict):
        return None
    antes = dict(pr)
    if o.get("modelo") == "rotulo":
        pr["y"] = round(placa[3] + 14)
        c = _caixa(o, W, H)
        if c is not None and c[3] <= H - TC.ZONA["base"] and not TC.sobrepoe(c, placa):
            return "desceu para baixo da placa"
    elif o.get("modelo") == "palavra_tela":
        y0, alt = float(pr.get("y") or 0.7), float(pr.get("altura") or 0.09)
        for k in PALAVRA_ENCOLHE:
            for y in dict.fromkeys(v for v in (y0, 0.8, 0.9, 1.0) if v >= y0):
                pr["y"] = round(y, 3)
                if k < 1.0:
                    pr["altura"] = round(alt * k, 4)
                c = _caixa(o, W, H)
                if c is not None and not TC.sobrepoe(c, placa):
                    return "desceu para baixo da placa" if k == 1.0 else f"encolheu para {round(k * 100)}% e ficou abaixo da placa"
    pr.clear()
    pr.update(antes)                                         # sem jeito: as props voltam como estavam
    return None


def arrumar(edl: dict) -> list[str]:
    """Aplica a grade no EDL (no lugar) e devolve os avisos, em frase que o dono lê. Nesta ordem:
    1. recusa camada que termina antes de começar ou tem duração zero (sai do filme, com aviso);
    2. prende cada camada dentro do filme (de >= 0, ate <= duração) e recusa a que ficar sem tempo;
    3. rótulo dentro da janela do título do gancho entra 0,1 s depois dele sair (mesma duração; não cabe: sai);
    4. caixas de texto cruzadas no mesmo instante: a de antes sai 0,05 s antes da seguinte entrar (a que entra está na palavra
       dela); o título do gancho nunca é cortado (quem cede é a outra). Texto que fica com menos de 0,6 s no ar sai.
       22/12: o placar (contador e relógio) também nunca é cortado: quem cruza a placa desce, encolhe ou sai (`_ceder_ao_placar`)."""
    avisos: list[str] = []
    mot = edl.get("motion")
    if not isinstance(mot, list):
        return avisos
    avisos += por_na_hora(edl)
    mot = edl["motion"]
    dur = _num(edl.get("duracao"))
    for m in invalidas(mot):
        mot.remove(m)
        if _num(m.get("de")) is not None:
            _mover_som(edl, m, None)        # o som de uma camada que não aparece também sai
        avisos.append(f"camada {m.get('id')} ({m.get('modelo')}) recusada: termina antes de começar ou não tem duração "
                      f"(de {m.get('de')} a {m.get('ate')})")
    for m in list(mot):
        de, ate = max(0.0, float(m["de"])), float(m["ate"])
        if dur is not None:
            ate = min(ate, dur)
        if ate <= de + 1e-6:
            _mover_som(edl, m, None)        # 16/12: a camada fora do filme leva o som dela junto
            mot.remove(m)
            avisos.append(f"camada {m.get('id')} ({m.get('modelo')}) recusada: fica fora do filme")
            continue
        if de != float(m["de"]) or ate != float(m["ate"]):    # só mexe no que saiu do filme (o resto fica com os tempos exatos)
            m["de"], m["ate"] = round(de, 4), round(ate, 4)
    ganchos = [m for m in mot if str(m.get("modelo", "")).startswith("gancho")]
    for m in [m for m in mot if m.get("modelo") == "rotulo"]:
        dentro = [g for g in ganchos if _junto(m, g) > TOL_TEMPO]
        if not dentro:
            continue
        novo = max(float(g["ate"]) for g in dentro) + FOLGA_GANCHO
        d = float(m["ate"]) - float(m["de"])
        ate = novo + d if dur is None else min(novo + d, dur)
        if ate - novo < TEXTO_MIN:
            _mover_som(edl, m, None)        # antes de tirar: a ordem entre as que nascem juntas
            mot.remove(m)
            avisos.append(f"{m.get('id')} saiu: cairia dentro do título do gancho e não sobra {_br(TEXTO_MIN)} s depois dele")
            continue
        avisos.append(f"{m.get('id')} entrou {_br(novo - float(m['de']))} s depois: respeita a janela do título do gancho")
        _mover_som(edl, m, novo)
        m["de"], m["ate"] = round(novo, 3), round(ate, 3)
    # 16/12 (fechamento da onda 4, achado do revisor): o limite era len(mot)+1 passadas, e cada empurrão em fila pode criar uma
    # colisão nova (4 chips que nascem juntos sobravam com 1 colisão, 6 com 4, sem aviso). Agora repete até não sobrar nenhuma,
    # com teto de N² passadas, e avisa se sobrar (nunca termina calado com caixa cruzada).
    teto = len(mot) ** 2 + 10
    for _ in range(teto):
        par = next(iter(colisoes(edl)), None)
        if par is None:
            break
        a, b = sorted(par, key=lambda x: (float(x["de"]), mot.index(x)))   # empate: a ordem do diretor (o 1o chip primeiro)
        pl = next((x for x in (a, b) if x.get("modelo") == PLACAR), None)
        if pl is not None:
            # 22/12 (conferência barrou): o placar nunca é encurtado nem empurrado (contador que some no meio da lista é pior que
            # nenhum). O título do gancho segue na frente (o placar entra quando ele sai, com o MESMO fim); qualquer outra camada
            # que cruze a placa desce, encolhe ou sai, com aviso. `produto_falado.conferir_placar` confere o resultado depois.
            o = b if pl is a else a
            if o.get("modelo") == PLACAR:
                break                                       # duas placas uma em cima da outra: sobra para o aviso do fim
            if str(o.get("modelo", "")).startswith("gancho"):
                novo = float(o["ate"]) + FOLGA_COLISAO
                if float(pl["ate"]) - novo < TEXTO_MIN:
                    mot.remove(pl)
                    avisos.append(f"{pl.get('id')} saiu: cruzaria a caixa do título do gancho o tempo todo")
                else:
                    avisos.append(f"{pl.get('id')} entrou {_br(novo - float(pl['de']))} s depois: cruzaria a caixa do título do gancho")
                    pl["de"] = round(novo, 3)
                continue
            W_, H_ = _fmt(edl)
            feito = _ceder_ao_placar(o, _caixa(pl, W_, H_), W_, H_)
            if feito:
                avisos.append(f"{o.get('id')} {feito}: cruzaria o placar, que fica a lista inteira")
            else:
                _mover_som(edl, o, None)                    # antes de tirar: a ordem entre as que nascem juntas
                mot.remove(o)
                avisos.append(f"{o.get('id')} saiu: a caixa dele cruza o placar, que fica a lista inteira, e não há lugar livre abaixo dele")
            continue
        if str(a.get("modelo", "")).startswith("gancho"):          # o título nunca é cortado: o outro espera ele sair
            if str(b.get("modelo", "")).startswith("gancho"):
                break
            novo = float(a["ate"]) + FOLGA_COLISAO
            d = float(b["ate"]) - float(b["de"])
            if (min(novo + d, dur) if dur is not None else novo + d) - novo < TEXTO_MIN:
                _mover_som(edl, b, None)        # antes de tirar: a ordem entre as que nascem juntas
                mot.remove(b)
                avisos.append(f"{b.get('id')} saiu: cruzaria a caixa do título do gancho")
            else:
                avisos.append(f"{b.get('id')} entrou {_br(novo - float(b['de']))} s depois: cruzaria a caixa do título do gancho")
                _mover_som(edl, b, novo)
                b["de"], b["ate"] = round(novo, 3), round(min(novo + d, dur) if dur is not None else novo + d, 3)
            continue
        fim = float(b["de"]) - FOLGA_COLISAO
        juntas = float(b["de"]) - float(a["de"]) < JUNTAS
        if juntas and not (b.get("ancora") or {}).get("achou"):
            # nascem juntas (dois chips no começo do bloco): sem palavra que prenda a de depois, ela espera a de antes sair.
            # Só quando nascem juntas: empurrar uma que nasce depois arrasta a fila inteira (rótulos da academia v14)
            novo = float(a["ate"]) + FOLGA_COLISAO
            d = float(b["ate"]) - float(b["de"])
            ate = novo + d if dur is None else min(novo + d, dur)
            if ate - novo < TEXTO_MIN:
                _mover_som(edl, b, None)        # antes de tirar: a ordem entre as que nascem juntas
                mot.remove(b)
                avisos.append(f"{b.get('id')} saiu: a caixa dele cruza a de {a.get('id')} e não sobra {_br(TEXTO_MIN)} s depois dela")
            else:
                avisos.append(f"{b.get('id')} entrou {_br(novo - float(b['de']))} s depois: a caixa dele cruzaria a de {a.get('id')}")
                _mover_som(edl, b, novo)
                b["de"], b["ate"] = round(novo, 4), round(ate, 4)
        elif fim - float(a["de"]) < TEXTO_MIN:
            _mover_som(edl, a, None)        # antes de tirar: a ordem entre as que nascem juntas
            mot.remove(a)
            na = " (que está na palavra)" if (b.get("ancora") or {}).get("achou") else ""
            avisos.append(f"{a.get('id')} saiu: a caixa dele cruza a de {b.get('id')}{na} e não sobra {_br(TEXTO_MIN)} s antes dela")
        else:
            avisos.append(f"{a.get('id')} sai {_br(float(a['ate']) - fim)} s antes: a caixa dele cruza a de {b.get('id')}")
            a["ate"] = round(fim, 3)
    sobra = colisoes(edl)
    if sobra:
        avisos.append(f"{len(sobra)} par(es) de caixas de texto ainda se cruzam depois da grade: "
                      + ", ".join(f"{a.get('id')} × {b.get('id')}" for a, b in sobra[:4]))
    mot.sort(key=lambda x: float(x["de"]))               # a ordem de sempre do resolvedor (por entrada), estável
    return avisos


# ---------------------------------------------------------------- tarja de nome (22/12/2026, filme do açougue v10)
# Por quê: a tarja com o nome de quem fala ficou no ar em cima de uma imagem de banco (vela e prato: nome sem pessoa), e a de outra
# pessoa sobrou com 0,81 s porque a grade a encurtou para não cruzar um texto (ninguém lê). A regra roda DEPOIS da grade:
# a tarja só fica enquanto o plano mostra a pessoa daquela fala, por 1,6 s ou mais. Sem isso, nesta ordem: outro ponto da mesma
# fala; o texto que a cruza espera (até 1 s); a próxima fala da mesma pessoa com espaço; e só então sai, com aviso.
# A tarja nunca entra junto com o título do gancho, mesmo sem cruzar a caixa dele: a abertura é do título (a mesma regra do
# resolvedor), e a tarja ali viraria obstáculo na hora de achar a altura do título (ele encolhia para caber).
# ---------------------------------------------------------------- 22/12: o cartão da janela pedido pelo dono
CARTAO_RESPIRO_PX = 24                                    # o mesmo respiro da montagem (efeitos.CARTAO_RESPIRO), em px de 1080
CEDEM_AO_CARTAO = ("rotulo", "palavra_tela", "palavra_cores")
ESPERA_CARTAO = 1.0                                       # quanto o texto de tela pode esperar o cartão sair (o mesmo da tarja)
CARTAO_LEGENDA = "cartao_legenda"                         # edl.origem[...]: os y_trechos escritos aqui (montagem/rostos.CARTAO_LEGENDA)
GRADE_Y_LEGENDA = [round(0.30 + 0.01 * k, 2) for k in range(51)]      # as alturas do passo do rosto (montagem/rostos.GRADE_Y)


def caixa_do_cartao(e: dict, W: int, H: int) -> tuple[float, float, float, float] | None:
    """A caixa (px) do lugar RESERVADO do cartão, com o respiro; None quando o efeito não é um cartão com lugar marcado."""
    q = e.get("quad") if isinstance(e, dict) else None
    if not isinstance(e, dict) or e.get("tipo") != "janela_tela" or not e.get("cartao") or not isinstance(q, list) or len(q) != 4:
        return None
    r = CARTAO_RESPIRO_PX * W / 1080.0
    xs, ys = [float(x) * W for x, _ in q], [float(y) * H for _, y in q]
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


def _cruza(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def dar_lugar_ao_cartao(edl: dict, e: dict) -> list[str]:
    """22/12 (açougue v17 e v18: a legenda ocupava o único canto sem rosto e o cartão do Prego saiu do filme): o cartão pedido pelo
    dono vale mais que a legenda e o texto de tela do trecho dele. Com o lugar do cartão já marcado no efeito (`quad` + `cartao`), o
    texto de tela que cruza a caixa ESPERA o cartão sair (até `ESPERA_CARTAO`), sai antes dele, ou sai do filme; a legenda das páginas
    daquele trecho SOBE ou DESCE para a altura livre mais perto da de agora (`legendas.y_trechos`), medida com as caixas do kit e sem
    sair da zona segura. Nada no caminho: nada muda. Mexe em `edl`. -> notas."""
    W, H = _fmt(edl)
    cx = caixa_do_cartao(e, W, H)
    if cx is None:
        return []
    de, ate = float(e["de"]) - 0.1, float(e["ate"]) + 0.1
    fim = float(edl.get("duracao") or 1e9)
    notas: list[str] = []
    for m in list(edl.get("motion") or []):
        if m.get("modelo") not in CEDEM_AO_CARTAO or float(m["de"]) >= ate or float(m["ate"]) <= de:
            continue
        try:
            c = _caixa(m, W, H)
        except Exception:  # noqa: BLE001 - camada que não se mede não é mexida
            c = None
        if c is None or not _cruza(tuple(c), cx):
            continue
        pr = m.get("props") or {}
        nome = str(pr.get("titulo") or pr.get("texto") or m.get("id"))[:40]
        dur, novo = float(m["ate"]) - float(m["de"]), round(float(e["ate"]) + 0.15, 3)
        if novo - float(m["de"]) <= ESPERA_CARTAO and novo + TEXTO_MIN <= fim:
            _mover_som(edl, m, novo)
            m["de"], m["ate"] = novo, round(min(novo + dur, fim), 3)
            notas.append(f"texto de tela «{nome}» espera o cartão sair (entra em {_br(novo)} s)")
        elif float(e["de"]) - 0.15 - float(m["de"]) >= TEXTO_MIN:
            m["ate"] = round(float(e["de"]) - 0.15, 3)
            notas.append(f"texto de tela «{nome}» sai antes do cartão entrar ({_br(m['ate'])} s)")
        else:
            tirar(edl, m)
            notas.append(f"texto de tela «{nome}» sai: não havia como esperar o cartão nem acabar antes dele")
    lg = edl.get("legendas") if isinstance(edl.get("legendas"), dict) else None
    if not lg or not lg.get("palavras"):
        return notas
    try:
        from motor.etapas.montagem import overlay as OV
        from motor.etapas.montagem import texto_caixas as TC

        def paginas():
            out = []
            for cam in OV.camadas_legenda(edl):
                for pg in TC.layout_legenda(cam, W, H):
                    if float(pg["de"]) < ate and float(pg["ate"]) > de:
                        out.append((pg, float((cam.get("props") or {}).get("y", lg.get("y", 0.62)))))
            return out

        def bate(pgs, y=None) -> bool:
            return any(_cruza(tuple(r), cx) for pg, y0 in pgs for r in TC.posicionar(pg, y0 if y is None else y, H))

        def na_zona(pgs, y) -> bool:
            rs = [r for pg, _ in pgs for r in TC.posicionar(pg, y, H)]
            return not rs or (min(r[1] for r in rs) >= TC.ZONA["topo"] - 16 and max(r[3] for r in rs) <= H - TC.ZONA["base"] + 16)
        pgs = paginas()
        if not pgs or not bate(pgs):
            return notas
        atual = pgs[0][1]
        livres = [y for y in GRADE_Y_LEGENDA if not bate(pgs, y) and na_zona(pgs, y)]
        if not livres:
            return notas + ["a legenda não tem altura livre fora do cartão neste trecho: fica onde está"]
        y = min(livres, key=lambda v: (abs(v - atual), v))
        a0, b0 = min(float(pg["de"]) for pg, _ in pgs), max(float(pg["ate"]) for pg, _ in pgs)
        antes = [list(t) for t in lg.get("y_trechos") or []]
        resto = []
        for t0, t1, yy in antes:                                 # o que já havia fica fora do trecho do cartão
            if t0 < a0 - 0.05:
                resto.append([t0, round(min(t1, a0), 3), yy])
            if t1 > b0 + 0.05:
                resto.append([round(max(t0, b0), 3), t1, yy])
        lg["y_trechos"] = [[round(a0, 3), round(b0, 3), y]] + [t for t in resto if t[1] - t[0] > 0.05]
        if bate(paginas()):                                      # o modelo desta legenda não troca de altura por trecho: como estava
            lg["y_trechos"] = antes
            if not antes:
                lg.pop("y_trechos", None)
            return notas + ["a legenda deste modelo não troca de altura por trecho: fica onde está"]
        # (conferência de 22/12) esta altura é PROVISÓRIA, medida só com a caixa do cartão: fica marcada, e o passo do rosto da
        # pré-montagem decide de novo a altura do plano, com o rosto e com o cartão como obstáculo duro (montagem/rostos.encaixar).
        # Sem a marca ele tratava o trecho como decisão da direção, via rosto ali, apagava e a legenda voltava para cima do cartão
        o = edl.setdefault("origem", {})
        vivos = [[round(float(v), 3) for v in t] for t in lg["y_trechos"]]
        o[CARTAO_LEGENDA] = [t for t in (o.get(CARTAO_LEGENDA) or []) if isinstance(t, list) and [round(float(v), 3) for v in t] in vivos
                             and t != lg["y_trechos"][0]] + [list(lg["y_trechos"][0])]
        notas.append(f"legenda {'sobe' if y < atual else 'desce'} de {_br(atual)} para {_br(y)} enquanto o cartão está na tela ({_br(a0)} a {_br(b0)} s)")
    except Exception as ex:  # noqa: BLE001 - a régua nova nunca derruba o conserto: a legenda fica onde está
        notas.append(f"a legenda não foi medida contra o cartão ({type(ex).__name__})")
    return notas


TARJA = "chip"
TARJA_MIN = 1.6            # menos que isto no ar ninguém lê nome e cargo
TARJA_ENTRA = 0.05         # num plano novo, a tarja entra logo depois do corte, nunca antes dele
TARJA_PASSO = 0.25         # de quanto em quanto se procura o lugar dentro da mesma fala
ESPERA_TEXTO = 1.0         # quanto o texto que cruza a tarja pode atrasar: mais que isto ele já é de outra frase
CEDEM_A_TARJA = ("rotulo", "palavra_tela", "palavra_cores")     # texto que pode esperar; título, cartão e produto não
SERIE_FOLGA, SERIE_MIN = 0.15, 1.5                              # o selo de série sai da frente (as medidas do resolvedor)
EFEITO_NA_TELA = ("texto_objeto", "texto_atras", "janela_tela")  # efeito que toma a tela: tarja nova não nasce com ele
OUTRA_VOZ = "B"            # o catálogo chama de B TODA voz que não é a principal: não diz que é a mesma pessoa em outra gravação


def _camera(fonte) -> str:
    from motor.etapas.qa.cobertura_sintonia import _base     # 'C04_1' e 'C04' são a mesma câmera
    return _base(str(fonte))


def _somar(faixas: list, folga: float = TOL_TEMPO) -> list[list[float]]:
    """Faixas em ordem, com as coladas (até `folga`) juntas numa só."""
    out: list[list[float]] = []
    for a, b in sorted(faixas):
        if out and a <= out[-1][1] + folga:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _tirar_faixas(faixas: list, fora: list) -> list[list[float]]:
    out = [[float(a), float(b)] for a, b in faixas]
    for x, y in fora:
        out = [q for a, b in out for q in ([a, min(b, x)], [max(a, y), b]) if q[1] - q[0] > 1e-6]
    return sorted(out)


def _e_a_pessoa(v: dict, dono: dict, quem: dict) -> bool:
    """A peça de voz `v` é da pessoa da tarja? A própria fala; a mesma câmera (se o catálogo não disser que a voz é outra); ou
    outra câmera em que a voz dela, reconhecida, é a de quem aparece (a voz de quem pergunta atrás da câmera não serve: o plano
    mostra a outra pessoa)."""
    falas, cameras = quem.get("falas") or {}, quem.get("cameras") or {}
    if dono.get("fala") is not None and v.get("fala") == dono["fala"]:
        return True
    eu, ele, cam = dono.get("voz"), falas.get(v.get("fala")), _camera(v.get("fonte"))
    if cam == dono["camera"]:
        return not (eu and ele) or eu == ele
    return bool(eu and eu != OUTRA_VOZ and ele == eu and cameras.get(cam) == eu and cameras.get(dono["camera"]) == eu)


def _dono_da_tarja(edl: dict, de: float, sobre, quem: dict) -> dict | None:
    """De quem é a tarja: {"fala", "camera", "voz"}. Vale a fala que a direção apontou (`sobre`); sem ela, a que soa quando a tarja
    entra. Fala apontada que não está no filme (saiu, ou foi juntada na peça de antes): a câmera e a voz dela no catálogo."""
    voz = sorted(edl.get("voz") or [], key=lambda v: float(v["t0"]))
    falas, clipes = quem.get("falas") or {}, quem.get("clipes") or {}
    v = next((v for v in voz if sobre is not None and v.get("fala") == sobre), None)
    if v is None and sobre in clipes:
        return {"fala": None, "camera": _camera(clipes[sobre]), "voz": falas.get(sobre)}
    if v is None:
        v = next((v for v in voz if float(v["t1"]) > de), voz[-1] if voz else None)
    return {"fala": v.get("fala"), "camera": _camera(v.get("fonte")), "voz": falas.get(v.get("fala"))} if v else None


def _pessoa_em_quadro(edl: dict, cameras: set) -> list[list[float]]:
    """Faixas do filme em que o plano no ar é o da câmera de quem fala, no tempo da própria fala. Imagem de banco, plano de outra
    câmera e trecho da mesma câmera em outro tempo (cobertura: o produto na mão) ficam de fora."""
    from motor.etapas.qa.cobertura_sintonia import CRUZAMENTO_MIN_S, SINC_TOL_S, _src, de_banco
    vistas = []
    for p in edl.get("planos") or []:
        if de_banco(p) or p.get("rampa") or _camera(p.get("fonte")) not in cameras:
            continue
        a, b = float(p["t0"]), float(p["t1"])
        fora, casa = [], False
        for v in edl.get("voz") or []:
            x, y = max(a, float(v["t0"])), min(b, float(v["t1"]))
            if y - x < CRUZAMENTO_MIN_S:
                continue
            if _camera(v.get("fonte")) == _camera(p["fonte"]) and all(abs(_src(p, t) - _src(v, t)) < SINC_TOL_S for t in (x, y)):
                casa = True
            else:
                fora.append((x, y))
        if casa:
            vistas += _tirar_faixas([(a, b)], fora)
    return _somar(vistas)


def _cartoes(edl: dict) -> list[tuple[float, float]]:
    """Os cartões opacos de tela cheia: por baixo deles ninguém lê a tarja."""
    return [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if m.get("modelo") in OPACAS and not invalidas([m])]


def _titulos(edl: dict) -> list[dict]:
    """O título do gancho (e o que usa o mesmo modelo), na frente ou atrás da pessoa."""
    return [m for m in edl.get("motion") or [] if str(m.get("modelo", "")).startswith("gancho") and not invalidas([m])]


def _ocupam_a_tarja(edl: dict, tarja: dict) -> list[tuple[float, float, dict | None]]:
    """O que não divide a tela com a tarja: o título do gancho (o tempo todo dele, onde quer que esteja), camada com a caixa cruzada
    na dela (o selo de série não conta: ele dá lugar) e efeito que toma a tela. [(de, ate, camada ou None)]."""
    from motor.etapas.montagem.texto_caixas import sobrepoe
    W, H = _fmt(edl)
    titulos = _titulos(edl)
    # quem usa a lista soma FOLGA_COLISAO de cada lado: aqui entra só o que falta para a folga do gancho
    cx, out = _caixa(tarja, W, H), [(float(g["de"]), float(g["ate"]) + FOLGA_GANCHO - FOLGA_COLISAO, g) for g in titulos]
    for m in edl.get("motion") or []:
        if m is tarja or any(m is g for g in titulos) or m.get("modelo") == "chip_serie" or bool(m.get("atras")) != bool(tarja.get("atras")) or invalidas([m]):
            continue
        cm = _caixa(m, W, H)
        if cx is not None and cm is not None and sobrepoe(cx, cm):
            out.append((float(m["de"]), float(m["ate"]), m))
    for e in edl.get("efeitos") or []:
        if e.get("tipo") in EFEITO_NA_TELA and _num(e.get("de")) is not None and _num(e.get("ate")) is not None:
            out.append((float(e["de"]), float(e["ate"]), None))
    return out


# a mesma conta do chip.js: margem 84, respiros 26 + 40, selo 92 + 26, nome em Anton até 74 px, cargo em Inter 27 px, cantoneiras 12 px
CHIP_MARGEM, CHIP_RESPIRO, CHIP_SELO, CHIP_CANTOS = 84.0, 66.0, 118.0, 12.0
ROSTO_DEITADO = (0.38, 0.10, 0.62, 0.55)     # quadro deitado, ninguém mediu: quem fala ocupa bem menos da largura que no vertical


def _placa(tarja: dict, W: int, H: int):
    """A caixa da tarja como o kit a DESENHA. A da grade vai até a margem direita (texto contra texto, conservadora); contra um rosto
    ela mente: em 16:9 a placa acaba perto de x 530 e a caixa larga vai a 1800, então todo lugar parecia cobrir o rosto."""
    from motor.etapas.montagem import texto_caixas as TC
    c = _caixa(tarja, W, H)
    if c is None:
        return None
    p = tarja.get("props") if isinstance(tarja.get("props"), dict) else {}
    x = _num(p.get("x"))
    x = CHIP_MARGEM if x is None else x
    nome = str(p.get("nome") or "").upper() + ("." if p.get("ponto") is not False else "")
    cargo = str(p.get("cargo") or "")
    cru = bool(p.get("cargoCru"))
    texto = max(TC.largura(nome, TC.ANTON, 74), TC.largura(cargo if cru else cargo.upper(), TC.INTER, 27, 0.10 if cru else 0.16))
    fim = x + CHIP_RESPIRO + (CHIP_SELO if p.get("aba") is not False else 0.0) + texto + CHIP_CANTOS
    return (max(c[0], x - CHIP_CANTOS), c[1], min(c[2], fim), c[3])


def _tapa_rosto(edl: dict, camada: dict, de: float, ate: float, rostos) -> bool:
    """A caixa da camada, no ar de `de` a `ate`, pega um rosto? O medido (`rostos(t)`) e, onde ninguém mediu, a zona padrão."""
    W, H = _fmt(edl)
    c = _placa(camada, W, H) if camada.get("modelo") == TARJA else _caixa(camada, W, H)
    if c is None:
        return False
    padrao = ROSTO_DEITADO if W > H else ROSTO_PADRAO
    n = max(2, int((ate - de) / 0.5) + 1)
    for k in range(n + 1):
        t = min(max(de + 0.05, de + (ate - de) * k / n), ate - 0.05)
        rs = rostos(t) if rostos is not None else None
        if rs is None:
            rs = [padrao] if _fala_em_quadro(edl, t) else []
        if any(_cruza(c, (r[0] * W, r[1] * H, r[2] * W, r[3] * H)) > 0 for r in rs):
            return True
    return False


def _lugar_da_tarja(edl: dict, tarja: dict, pecas: list, vistas: list, desde: float, dur: float, rostos) -> tuple[float, float] | None:
    """O primeiro (de, ate) a partir de `desde` em que cabe a tarja: nasce dentro de uma das `pecas` de voz, com a pessoa em quadro
    e a tela livre o tempo todo, por 1,6 s ou mais (até `dur`). Se só couber entrando um pouco antes, entra antes."""
    livres = _tirar_faixas(vistas, _cartoes(edl) + [(a - FOLGA_COLISAO, b + FOLGA_COLISAO) for a, b, _ in _ocupam_a_tarja(edl, tarja)])
    for recuo in (0.0, dur):
        cabem = []
        for a, b in livres:
            for v in pecas:
                de = max(a + TARJA_ENTRA, float(v["t0"]), desde if not recuo else min(desde, b - recuo))
                while de < float(v["t1"]) and b - de >= TARJA_MIN - 1e-6:      # em cima de um rosto: tenta um pouco depois
                    ate = min(de + dur, b)
                    if ate > desde and not _tapa_rosto(edl, tarja, de, ate, rostos):
                        cabem.append((round(de, 3), round(ate, 3)))
                        break
                    de += TARJA_PASSO
        if cabem:
            return min(cabem)
    return None


def _texto_espera(edl: dict, tarja: dict, de: float, vistas: list, rostos) -> dict | None:
    """O único texto que corta a tarja nascida em `de` pode esperar ela completar 1,6 s? Só até 1 s, sem sair do bloco dele, sem
    bater em outra camada, sem entrar num título e sem cair num rosto. -> a camada, já no tempo novo (com o som), ou None (nada mudou)."""
    ate = de + TARJA_MIN
    if not any(a - TOL_TEMPO <= de and ate <= b + TOL_TEMPO for a, b in _tirar_faixas(vistas, _cartoes(edl))) or _tapa_rosto(edl, tarja, de, ate, rostos):
        return None
    no_meio = [(a, m) for a, b, m in _ocupam_a_tarja(edl, tarja) if a - FOLGA_COLISAO < ate and b + FOLGA_COLISAO > de + 1e-6]
    if len(no_meio) != 1 or no_meio[0][1] is None or no_meio[0][1].get("modelo") not in CEDEM_A_TARJA:
        return None
    m = no_meio[0][1]
    t0, t1 = float(m["de"]), float(m["ate"])
    novo = round(ate + FOLGA_COLISAO, 3)
    fim = round(novo + t1 - t0, 3)
    bloco = next((b for b in edl.get("blocos") or [] if _num(b.get("t0")) is not None and _num(b.get("t1")) is not None
                  and float(b["t0"]) - ANTECIPA <= t0 < float(b["t1"])), None)
    limite = min(x for x in (float(bloco["t1"]) if bloco else None, _num(edl.get("duracao")), 1e9) if x is not None)
    if t0 < de or not 0 < novo - t0 <= ESPERA_TEXTO or fim > limite + 1e-6:
        return None
    antes = [(a.get("id"), b.get("id")) for a, b in colisoes(edl)]
    m["de"], m["ate"] = novo, fim
    if any(m in par and (par[0].get("id"), par[1].get("id")) not in antes and tarja not in par for par in colisoes(edl)) \
            or any(a < fim and b > novo for a, b in _cartoes(edl) + [(float(g["de"]), float(g["ate"])) for g in _titulos(edl)]) or _tapa_rosto(edl, m, novo, fim, rostos):
        m["de"], m["ate"] = t0, t1
        return None
    m["de"], m["ate"] = t0, t1                          # o som é achado pelo tempo antigo
    _mover_som(edl, m, novo)
    m["de"], m["ate"] = novo, fim
    return m


def _serie_da_lugar(edl: dict, de: float, ate: float) -> None:
    """O selo de série mora no canto da tarja: sai da frente dela e volta depois (pedaço curto não volta), como no resolvedor."""
    for m in [m for m in edl["motion"] if m.get("modelo") == "chip_serie" and _junto(m, {"de": de, "ate": ate}) > -SERIE_FOLGA]:
        pedacos = [q for q in _tirar_faixas([(float(m["de"]), float(m["ate"]))], [(de - SERIE_FOLGA, ate + SERIE_FOLGA)]) if q[1] - q[0] >= SERIE_MIN]
        if not pedacos:
            tirar(edl, m)
            continue
        if abs(pedacos[0][0] - float(m["de"])) > 1e-6:
            _mover_som(edl, m, pedacos[0][0])
        for k, (a, b) in enumerate(pedacos[1:], 1):
            edl["motion"].append({**m, "id": f"{m.get('id')}_{k}", "de": round(a, 3), "ate": round(b, 3)})
        m["de"], m["ate"] = round(pedacos[0][0], 3), round(pedacos[0][1], 3)


def tarja_com_a_pessoa(edl: dict, pedidas: list[dict] | None = None, *, sobre: dict | None = None, quem: dict | None = None, rostos=None) -> list[str]:
    """A regra da tarja de nome, no EDL já arrumado pela grade (no lugar); devolve os avisos.

    `pedidas`: as tarjas como estavam ANTES da grade, [{"camada", "de", "ate", "som"}]: dizem a duração inteira e trazem de volta a que a
    grade tirou por falta de espaço. `sobre`: {id da tarja: fala que a direção apontou}; tarja fora dele não tem dono certo: muda para
    um lugar melhor, mas não sai do filme por isso. `quem`: o que o catálogo sabe de quem fala,
    {"falas": {fala: voz}, "clipes": {fala: câmera}, "cameras": {câmera: voz de quem aparece}}; sem ele, a mesma pessoa é a mesma
    câmera. `rostos(t)`: rostos medidos (fração da tela) ou None. Filme sem fala ou sem planos: nada muda. O crédito de voz
    «fora de quadro» não é nome de quem aparece: fica só com o tempo mínimo de leitura."""
    mot, voz = edl.get("motion"), edl.get("voz") or []
    if not isinstance(mot, list) or not voz or not edl.get("planos"):
        return []
    quem, avisos = quem or {}, []
    if pedidas is None:
        pedidas = [{"camada": m, "de": m["de"], "ate": m["ate"], "som": None} for m in mot if m.get("modelo") == TARJA and not invalidas([m])]
    for x in pedidas:
        m, de0, dur = x["camada"], float(x["de"]), float(x["ate"]) - float(x["de"])
        no_ar = any(k is m for k in edl["motion"])
        props = m.get("props") if isinstance(m.get("props"), dict) else {}
        nome = f"{m.get('id')} «{props.get('nome') or ''}»"
        dono = _dono_da_tarja(edl, de0, (sobre or {}).get(m.get("id")), quem)
        pecas = sorted((v for v in voz if _e_a_pessoa(v, dono, quem)), key=lambda v: float(v["t0"]))
        if re.search(r"fora de quadro|\boff\b", f"{props.get('nome') or ''} {props.get('cargo') or ''}", re.I):
            vistas = _somar([(float(v["t0"]), float(v["t1"])) for v in pecas], PAUSA_FRASE)
        else:
            vistas = _pessoa_em_quadro(edl, {_camera(v.get("fonte")) for v in pecas})
        de = float(m["de"]) if no_ar else de0
        aqui = next((b for a, b in vistas if a - TOL_TEMPO <= de < b), None)
        fim = None if aqui is None else min(float(m["ate"]), aqui)
        serve = no_ar and fim is not None and fim - de >= TARJA_MIN - 2e-3        # os tempos do EDL são de milésimo
        coberta = serve and any(a < de + TARJA_MIN - 2e-3 and b > de for a, b in _cartoes(edl))     # um cartão entra por cima
        if coberta:
            motivo = "um cartão a cobre antes de dar para ler"
        elif aqui is None or (no_ar and aqui < float(m["ate"]) - TOL_TEMPO):
            motivo = "a pessoa não está na tela ali"
        else:
            motivo = f"ficaria menos de {_br(TARJA_MIN)} s no ar, e ninguém lê"
        dur = max(dur, TARJA_MIN)
        # a fala da tarja, da peça em que ela entraria em diante (a mesma fala pode estar em dois blocos)
        i = next((k for k, v in enumerate(pecas) if float(v["t1"]) > de), len(pecas))
        dela = [v for v in pecas[i:] if v.get("fala") == pecas[i].get("fala")]
        novo, esperou = None, None
        if not serve or coberta:
            novo = _lugar_da_tarja(edl, m, dela, vistas, de, dur, rostos)
        if novo is None and not serve:
            esperou = _texto_espera(edl, m, de, vistas, rostos)
            novo = (de, round(de + TARJA_MIN, 3)) if esperou is not None else None
        if novo is None and (not serve or coberta):
            novo = _lugar_da_tarja(edl, m, [v for v in pecas[i:] if v not in dela], vistas, de, dur, rostos)
        if novo is None and not serve and de0 < de - TOL_TEMPO:      # a grade a levou para longe: o lugar pedido pode estar livre
            novo = _lugar_da_tarja(edl, m, [v for v in pecas if float(v["t1"]) > de0], vistas, de0, dur, rostos)
        if novo is None and serve:                       # fica onde está, só enquanto a pessoa aparece
            if float(m["ate"]) - fim > TOL_TEMPO:
                avisos.append(f"{nome} sai {_br(float(m['ate']) - fim)} s antes: o plano deixa de mostrar a pessoa")
                m["ate"] = round(fim, 3)
            continue
        if novo is None and no_ar and sobre is not None and m.get("id") not in sobre and float(m["ate"]) - de >= TARJA_MIN - 2e-3:
            avisos.append(f"{nome} ficou onde estava: a direção não disse de qual fala ela é, e não há lugar melhor")
            continue
        if novo is None:
            if no_ar:
                tirar(edl, m)
            avisos.append(f"{nome} saiu: {motivo}, e não há outra fala dela com a pessoa na tela e espaço livre")
            continue
        if no_ar:
            _mover_som(edl, m, novo[0])
        else:                                            # a grade a tirou com o som: os dois voltam
            edl["motion"].append(m)
            if x.get("som") and isinstance(edl.get("sfx"), list):
                edl["sfx"].append({**x["som"], "t": round(novo[0], 3)})
        m["de"], m["ate"] = round(novo[0], 3), round(novo[1], 3)
        _serie_da_lugar(edl, *novo)
        avisos.append(f"{nome} fica {_br(novo[1] - novo[0])} s no ar e {esperou.get('id')} espera ela sair (entra em {_br(float(esperou['de']))} s): "
                      f"{motivo}" if esperou is not None else f"{nome} foi para {_br(novo[0])} s: {motivo}")
    edl["motion"].sort(key=lambda k: float(k["de"]))
    return avisos


def _quem_fala(cat: dict) -> dict:
    """O `quem` da regra da tarja, do catálogo: a voz e a câmera de cada fala e, por câmera, a voz que mais fala nela (quem aparece)."""
    falas, clipes, cameras = {}, {}, {}
    for c in (cat or {}).get("clipes") or []:
        tempo: dict[str, float] = {}
        for f in c.get("falas") or []:
            r = str(f.get("falante") or f.get("voz") or "").strip()
            clipes[f.get("id")] = c.get("id")
            if r:
                falas[f.get("id")] = r
                tempo[r] = tempo.get(r, 0.0) + max(0.0, float(f.get("t1") or 0) - float(f.get("t0") or 0))
        if tempo:
            cameras[_camera(c.get("id"))] = max(tempo, key=tempo.get)
    return {"falas": falas, "clipes": clipes, "cameras": cameras}


def _imagem_e_nome(R, edl: dict) -> list[str]:
    """23/12, antes da grade, com o que só o resolvedor sabe: a imagem de apoio sai com a palavra dela (`broll_frase.sair_com_a_palavra`)
    e o nome do produto só fica em cima do produto certo (`produto_falado.nome_no_produto_certo`)."""
    from motor.etapas import broll_frase, produto_falado
    mom, clipe, an = (getattr(R, k, None) or {} for k in ("mom", "clipe", "an"))
    avisos: list[str] = []
    try:
        ditas = {}
        for a in getattr(R, "_ancoras", None) or []:
            q = re.match(r"apoio de fora (M\d+\.\d+) ", str(a.get("quem") or ""))
            if q and a.get("achou") and q[1] in mom:
                ditas[mom[q[1]][0]["id"]] = a.get("ouvida") or a.get("na_palavra")
        avisos += broll_frase.sair_com_a_palavra(edl, ditas)
        avisos += produto_falado.nome_no_produto_certo(edl, lambda f: an.get((clipe.get(_camera(f)) or {}).get("arquivo")))
    except Exception as ex:  # noqa: BLE001 - régua de imagem e de texto nunca derruba a resolução
        avisos.append(f"a régua da imagem de apoio e do nome do produto não rodou ({type(ex).__name__}: {str(ex)[:80]})")
    return avisos


def arrumar_com_tarjas(R, edl: dict) -> list[str]:
    """A chamada única do resolvedor: a grade (`arrumar`) e, depois dela, a regra da tarja de nome com o que ele sabe (a fala que a
    direção apontou, o catálogo e os rostos da análise). O aviso da grade sobre a tarja que a regra mudou depois sai: não vale mais."""
    pedidas = []
    for m in edl.get("motion") or []:
        if m.get("modelo") == TARJA and not invalidas([m]):
            som = next((s for s in edl.get("sfx") or [] if s.get("som") in SOM_DA_FAMILIA[TARJA] and _num(s.get("t")) is not None
                        and abs(float(s["t"]) - float(m["de"])) < 1e-3), None)
            pedidas.append({"camada": m, "de": m["de"], "ate": m["ate"], "som": dict(som) if som else None})
    avisos = _imagem_e_nome(R, edl) + arrumar(edl)
    if not pedidas:
        return avisos
    d = R.d if isinstance(getattr(R, "d", None), dict) else {}
    trocadas = getattr(R, "_usadas_por", None) or {}
    sobre = {f"chip_{b.get('id')}_{k}": trocadas.get(ch.get("sobre"), ch.get("sobre")) for b in d.get("blocos") or []
             for k, ch in enumerate(b.get("chips") or []) if ch.get("sobre")}

    def da_fonte(fid):
        try:
            a = R.an[R.clipe[_camera(fid)]["arquivo"]]
            w, h = int(a["midia"].get("w") or 0), int(a["midia"].get("h") or 0)
            medidos = (a.get("sinais") or {}).get("rostos") or []
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        return (w, h, medidos) if w and h and medidos else None
    from motor.etapas.elementos import rostos_da_analise
    try:
        novos = tarja_com_a_pessoa(edl, pedidas, sobre=sobre, quem=_quem_fala(getattr(R, "cat", None) or {}), rostos=rostos_da_analise(edl, da_fonte))
    except Exception as ex:  # noqa: BLE001 - a tarja nunca derruba a resolução
        return avisos + [f"tarja de nome sem a conferência da pessoa na tela (erro: {str(ex)[:80]})"]
    mudaram = {a.split(" ")[0] for a in novos if "» foi para" in a or "» fica " in a or "» saiu" in a}     # nas outras vale o que a grade disse
    return [a for a in avisos if not (a.split(" ")[0] in mudaram and re.match(r"\S+ (saiu|sai|entrou)\b", a))] + novos


# ---------------------------------------------------------------- produto citado na fala (16/12/2026, onda 5b)
# Por quê (diagnóstico da onda 5, "grafismo de produto citado na fala"): até aqui o produto do cliente só aparecia no fecho
# (vitrine) ou num apoio de vídeo. O kit ganhou `produto_palavra` (packages/kit/kit/modelos/produto_palavra.js: a imagem do
# cliente recortada, fundo transparente, sem caixa, com nome e preço opcionais); aqui ele entra pela âncora que já existe
# (início da palavra - 0,1 s), na grade de camadas (a caixa dele conta nas colisões) e fora da zona de rosto.
# Contrato da direção (campo `produtos` do bloco; ligar no schema e no resolvedor):
#   "produtos": [{"imagem": "<arquivo do projeto: logo, foto do produto, página de PDF>", "na_palavra": "suco de laranja",
#                 "nome": "Suco de Laranja 1 L", "preco": "R$ 9,90", "entrada": "pop" | "queda" | "giro" | "lateral",
#                 "pagina": 3 (só PDF)}]
# Regras: sem âncora não entra (nunca posição padrão); palavra não achada: aviso e sai (produto mostrado enquanto a pessoa
# fala de outra coisa engana quem assiste); imagem que não está no projeto: aviso e sai; quem fala em quadro: o produto vai
# para o lado do rosto, sem nome e preço (o kit desenha o texto no centro, que é onde o rosto está); nenhum lugar livre do
# rosto: aviso e sai. A montagem confere de novo a imagem no disco (montagem/overlay.py) antes do render.
PRODUTO = "produto_palavra"
PRODUTO_DUR = 1.8          # no ar: o pop (0,75 s), o reflexo e o nome lidos, sem virar papel de parede
PRODUTO_MAX = 3            # por bloco
ENTRADAS_PRODUTO = ("pop", "queda", "giro", "lateral")
TXT_NOME_PX, TXT_PRECO_PX = 74, 150          # as do modelo do kit (Anton), para a caixa contar o texto embaixo do produto
FOLGA_LEGENDA = 0.065      # meia altura da faixa da legenda em fração da tela (página de 3 palavras a 94 px, com respiro)
# rosto de quem fala em quadro no 9:16 (fração da tela): sem detector, a zona que o enquadre automático (seguir rosto) deixa
# para o rosto, da testa ao queixo, com margem. Quem tem o detector passa `rostos(t)` e vale o rosto medido.
ROSTO_PADRAO = (0.28, 0.13, 0.72, 0.50)


def _zona_frac(W: int, H: int) -> tuple[float, float, float, float]:
    from motor.etapas.montagem.texto_caixas import ZONA
    return (ZONA["esquerda"] / W, ZONA["topo"] / H, 1 - ZONA["direita"] / W, 1 - ZONA["base"] / H)


def caixa_produto(props: dict, W: int = 1080, H: int = 1920) -> tuple[float, float, float, float] | None:
    """Caixa (px) do produto no quadro: a caixa máxima do modelo (x, y, largura, altura em fração) mais o nome e o preço,
    que o kit põe embaixo, no centro da faixa. É a caixa que a grade usa para não cruzar com rótulo, chip ou título."""
    try:
        x, y = float(props.get("x", 0.5)) * W, float(props.get("y", 0.4)) * H
        w, h = float(props.get("largura", 0.62)) * W, float(props.get("altura", 0.36)) * H
    except (TypeError, ValueError):
        return None
    x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    alt_txt = (TXT_NOME_PX * 1.22 if props.get("nome") else 0) + (TXT_PRECO_PX * 1.22 if props.get("preco") else 0)
    if alt_txt:
        zx0, _, zx1, _ = _zona_frac(W, H)
        x0, x1 = min(x0, zx0 * W), max(x1, zx1 * W)             # o texto ocupa a faixa inteira
        y1 = y1 + 0.02 * H + alt_txt
    return (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))


def _area(r) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _cruza(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _fala_em_quadro(edl: dict, t: float) -> bool:
    """Quem fala está em quadro em `t`: o plano no ar é da mesma fonte da voz que soa (plano de fala, não apoio)."""
    plano = next((p for p in edl.get("planos") or [] if float(p["t0"]) - 1e-6 <= t < float(p["t1"]) - 1e-6), None)
    voz = next((v for v in edl.get("voz") or [] if float(v["t0"]) - 1e-6 <= t < float(v["t1"]) - 1e-6), None)
    return bool(plano and voz and str(plano.get("fonte")) == str(voz.get("fonte")))


def _rostos_no_trecho(edl: dict, de: float, ate: float, rostos) -> list[tuple]:
    """Rostos (fração da tela) no ar entre `de` e `ate`: os medidos (`rostos(t)`) ou, sem detector, a zona padrão quando
    quem fala está em quadro."""
    out = []
    for t in (de + 0.05, (de + ate) / 2, max(de, ate - 0.05)):
        if rostos is not None:
            out += [tuple(map(float, r)) for r in (rostos(t) or [])]
        elif _fala_em_quadro(edl, t):
            out.append(ROSTO_PADRAO)
    return list(dict.fromkeys(out))


FOLGA_CINETICA = 0.115     # sem medir: meia altura de uma página cinética com palavra-chave (0,21 H medidos) e respiro


def _faixa_legenda(edl: dict, de: float, ate: float) -> tuple[float, float] | None:
    """Faixa vertical (fração da tela) que a legenda ocupa entre `de` e `ate`.
    16/12 (fechamento da 5b, achado do revisor): a folga fixa de 0,065 era a meia altura da legenda simples de 3 palavras. A
    `legenda_cinetica` (y 0,74 no resolvedor) tem página de ~0,21 H com a palavra-chave grande, e o produto ficava ~58 px por
    cima dela; a `legenda_cinema` nasce em 0,72, não 0,62. Agora a faixa sai da caixa real das páginas no ar
    (texto_caixas.layout_cinetica / layout_bloco + posicionar, as mesmas que o passo dos rostos usa)."""
    leg = edl.get("legendas") or {}
    if not leg.get("palavras"):
        return None
    modelo = str(leg.get("modelo") or "legenda")
    y = float(leg.get("y", 0.72 if modelo == "legenda_cinema" else (0.74 if modelo == "legenda_cinetica" else 0.62)))
    for a, b, yy in leg.get("y_trechos") or []:
        if float(a) < ate and float(b) > de:
            y = float(yy)
    if modelo not in ("legenda_cinetica", "legenda_cinema"):
        return (y - FOLGA_LEGENDA, y + FOLGA_LEGENDA)
    W, H = _fmt(edl)
    try:
        from motor.etapas.montagem import texto_caixas as TC
        ws = [{"p": str(p[2]), "i": float(p[0]), "f": float(p[1]), "chave": bool(p[3]) if len(p) > 3 else False}
              for p in leg.get("palavras") or [] if p and len(p) >= 3]
        if modelo == "legenda_cinetica":
            pags = []
            # 22/12: estilo com fonte própria tem outra largura e altura; o de sempre mede como sempre
            est = (leg.get("acervo") or {}).get("props") if isinstance(leg.get("acervo"), dict) else None
            for pg in TC.layout_cinetica({**(est if isinstance(est, dict) and est.get("fonte") else {}), "palavras": ws}, W, H):
                fim = min(pg["prox"], pg["f"] + 1.2) if pg["prox"] is not None else pg["f"] + 1.2
                if pg["i"] < ate and fim > de:
                    pags.append(pg)
        else:
            perto = [w for w in ws if w["i"] < ate + 1.5 and w["f"] > de - 1.5] or ws
            pags = TC.layout_bloco({"palavras": perto}, modelo, W, H)
        caixas = [c for pg in pags for c in TC.posicionar(pg, y, H)]
        if caixas:
            return (min(c[1] for c in caixas) / H - 0.01, max(c[3] for c in caixas) / H + 0.01)
    except Exception:  # noqa: BLE001 - medida que falha cai na folga larga (nunca põe o produto em cima da legenda)
        pass
    f = FOLGA_CINETICA if modelo == "legenda_cinetica" else FOLGA_LEGENDA * 1.6
    return (y - f, y + f)


def _candidatos_produto(com_texto: bool, legenda, W: int, H: int) -> list[tuple[str, dict]]:
    """Lugares do produto, do maior para o menor: centro (acima da legenda), lado esquerdo e lado direito do rosto."""
    zx0, zy0, zx1, zy1 = _zona_frac(W, H)
    teto = (legenda[0] if legenda else zy1) - 0.01
    out = []
    alt_txt = ((TXT_NOME_PX * 1.22 + TXT_PRECO_PX * 1.22) / H + 0.02) if com_texto else 0.0
    h = min(0.36, teto - zy0 - 0.01 - alt_txt)
    if h >= 0.14:
        out.append(("centro", {"x": 0.5, "y": round(zy0 + 0.01 + h / 2, 3), "largura": 0.62, "altura": round(h, 3)}))
    lado_h = min(0.30, teto - zy0 - 0.02)
    if lado_h >= 0.14:
        cy = round(zy0 + 0.02 + lado_h / 2 + 0.06, 3) if teto - zy0 - 0.02 - lado_h >= 0.06 else round(zy0 + 0.02 + lado_h / 2, 3)
        esq = (zx0 + 0.01, ROSTO_PADRAO[0] - 0.01)
        dir_ = (ROSTO_PADRAO[2] + 0.01, zx1 - 0.01)
        for nome, (a, b) in (("esquerda", esq), ("direita", dir_)):
            if b - a >= 0.14:
                out.append((nome, {"x": round((a + b) / 2, 3), "y": cy, "largura": round(b - a, 3), "altura": round(lado_h, 3)}))
    return out


def produtos_na_palavra(direcao: dict, edl: dict, *, existe=None, rostos=None, vocabulario: list[dict] | None = None,
                        corrigir=None) -> list[str]:
    """Põe no EDL (no lugar) o produto citado na fala de cada bloco da direção (`bloco.produtos`) e devolve os avisos.

    `existe(imagem) -> str | None`: a chave/caminho da imagem no projeto, ou None se não está lá (sem `existe`: caminho
    absoluto ou do kit precisa existir no disco; chave do armazenamento passa e a montagem confere). `rostos(t)`: rostos
    medidos [(x0, y0, x1, y1) em fração da tela]; sem ele, a zona padrão quando quem fala está em quadro.
    Direção sem `produtos` (toda direção de antes de 16/12): nada muda. Chamar ANTES de `arrumar`, que aplica a grade."""
    import os
    avisos: list[str] = []
    blocos_d = [b for b in direcao.get("blocos") or [] if b.get("produtos")]
    if not blocos_d:
        return avisos
    mot = edl.setdefault("motion", [])
    W, H = _fmt(edl)
    pal = sorted((list(p) for p in (edl.get("legendas") or {}).get("palavras") or [] if p and len(p) >= 3), key=lambda p: float(p[0]))
    janelas = {b.get("id"): (float(b["t0"]), float(b["t1"])) for b in edl.get("blocos") or [] if "t0" in b and "t1" in b}
    fecho = next((m for m in mot if m.get("id") == "fecho"), None)
    fim = min(float(edl.get("duracao") or 1e9), float(fecho["de"]) if fecho else 1e9)
    from motor import config

    def no_disco(img: str) -> str | None:
        if re.match(r"^(https?:|data:)", img):
            return img
        if img.startswith(("assets/", "kit/")):
            return img if (config.KIT / img).is_file() else None
        if img.startswith("/@abs/"):
            return img if os.path.isfile(img[len("/@abs"):]) else None
        if img.startswith("/"):
            return img if os.path.isfile(img) else None
        return img                                       # chave do armazenamento: a montagem confere (overlay)

    for b in blocos_d:
        bid = b.get("id")
        jan = janelas.get(bid)
        # 22/12: produto falado SEM imagem ({nome, na_palavra, preco}) vira texto na palavra em etapas/produto_falado.py; aqui, só os com imagem
        com_imagem = [x for x in b.get("produtos") or [] if not (isinstance(x, dict) and not str(x.get("imagem") or "").strip() and str(x.get("nome") or "").strip())]
        for k, item in enumerate(com_imagem[:PRODUTO_MAX + 1]):
            quem = f"produto «{(item or {}).get('nome') or (item or {}).get('imagem')}» ({bid})"
            if k >= PRODUTO_MAX:
                avisos.append(f"bloco {bid}: mais de {PRODUTO_MAX} produtos citados; os de depois ficaram de fora")
                break
            if not isinstance(item, dict) or not str(item.get("imagem") or "").strip():
                avisos.append(f"{quem}: sem imagem; o produto saiu")
                continue
            img = str(item["imagem"]).strip()
            chave = existe(img) if existe is not None else no_disco(img)
            if not chave:
                avisos.append(f"{quem}: a imagem «{img}» não está no projeto; o produto saiu (o filme segue sem ele)")
                continue
            na = str(item.get("na_palavra") or "").strip()
            if not na:
                avisos.append(f"{quem}: sem na_palavra; produto só entra na palavra que o nomeia e saiu")
                continue
            if not pal:
                avisos.append(f"{quem}: filme sem fala; não há palavra onde o produto entrar e ele saiu")
                continue
            a = achar(na, pal, perto=jan[0] if jan else 0.0, janela=jan, vocabulario=vocabulario, corrigir=corrigir)
            if not a["achou"]:
                avisos.append(f"{quem}: «{na}» não foi achada na fala; o produto saiu (nunca entra fora da palavra)")
                continue
            de = instante(a)
            ate = min(de + PRODUTO_DUR, fim - 0.05)
            if ate - de < TEXTO_MIN:
                avisos.append(f"{quem}: «{na}» cai em cima do fecho; o produto saiu")
                continue
            com_texto = bool(item.get("nome") or item.get("preco"))
            leg = _faixa_legenda(edl, de, ate)
            rost = _rostos_no_trecho(edl, de, ate, rostos)
            vivos = [(m, _caixa(m, W, H)) for m in mot if m not in invalidas([m]) and _junto(m, {"de": de, "ate": ate}) > TOL_TEMPO]
            escolhido = None
            for tentativa_texto in ((True, False) if com_texto else (False,)):
                for nome_lugar, pos in _candidatos_produto(tentativa_texto, leg, W, H):
                    props_t = {**pos, **({"nome": item.get("nome"), "preco": item.get("preco")} if tentativa_texto else {})}
                    cx = caixa_produto({k2: v for k2, v in props_t.items() if v is not None}, W, H)
                    cf = (cx[0] / W, cx[1] / H, cx[2] / W, cx[3] / H)
                    if any(_cruza(cf, r) > 0.0 for r in rost):
                        continue                         # nunca em cima do rosto de quem fala
                    if leg and min(cf[3], leg[1]) - max(cf[1], leg[0]) > 0.0:
                        continue                         # nem em cima da legenda
                    if any(c is not None and _cruza(cx, c) > 0 for _, c in vivos):
                        continue                         # nem em cima de um texto que já está no ar
                    escolhido = (nome_lugar, props_t, tentativa_texto)
                    break
                if escolhido:
                    break
            if escolhido is None:
                avisos.append(f"{quem}: nenhum lugar livre do rosto, da legenda e dos textos no ar em {_br(de)} s; o produto saiu")
                continue
            nome_lugar, props_t, ficou_texto = escolhido
            if com_texto and not ficou_texto:
                avisos.append(f"{quem}: nome e preço ficaram de fora: com eles o produto não cabia livre do rosto, da legenda e dos "
                              f"textos no ar (foi só a imagem, {nome_lugar})")
            # a entrada "lateral" do kit vem da direita e atravessa a tela: produto à esquerda do rosto entra no lugar (pop)
            entrada = item.get("entrada") if item.get("entrada") in ENTRADAS_PRODUTO else ("lateral" if nome_lugar == "direita" else "pop")
            if entrada == "lateral" and nome_lugar == "esquerda":
                entrada = "pop"
            props = {"imagem": chave, **{k2: v for k2, v in props_t.items() if v is not None}, "entrada": entrada,
                     "recorte": "auto", "sombra": True, "brilho": True, "deriva": True}
            if item.get("pagina") is not None:
                props["pagina"] = item["pagina"]
            mot.append({"id": f"produto_{bid}_{k}", "modelo": PRODUTO, "de": round(de, 3), "ate": round(ate, 3), "props": props,
                        "ancora": {"na_palavra": na, "t_palavra": a["t"], "achou": True}})
    mot.sort(key=lambda x: float(x["de"]))
    return avisos
