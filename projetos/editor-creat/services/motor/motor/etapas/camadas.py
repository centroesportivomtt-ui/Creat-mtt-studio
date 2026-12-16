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
# o que só existe ancorado (contrato de 16/12): texto de tela, apoio/b-roll, zoom de impacto, efeito sonoro e palavra em tela
ANCORAVEIS = ("rotulo", "palavra_tela", "palavra_cores")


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
                  "cartao_relogio": ("embaralha",), "palavra_contorno": ("abre",)}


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
    familia = SOM_DA_FAMILIA.get(str(camada.get("modelo")), ())
    da_familia = [x for x in no_t if str(x.get("som") or "") in familia]
    if da_familia:
        s = da_familia[0]
    elif len(no_t) == 1:
        s = no_t[0]
    else:
        juntas = [m for m in edl.get("motion") or [] if _num(m.get("de")) is not None and abs(float(m["de"]) - de_antigo) < 1e-3]
        k = next((i for i, m in enumerate(juntas) if m is camada), 0)
        s = no_t[min(k, len(no_t) - 1)]
    if de_novo is None:
        sfx.remove(s)
    else:
        s["t"] = round(de_novo, 3)


def arrumar(edl: dict) -> list[str]:
    """Aplica a grade no EDL (no lugar) e devolve os avisos, em frase que o dono lê. Nesta ordem:
    1. recusa camada que termina antes de começar ou tem duração zero (sai do filme, com aviso);
    2. prende cada camada dentro do filme (de >= 0, ate <= duração) e recusa a que ficar sem tempo;
    3. rótulo dentro da janela do título do gancho entra 0,1 s depois dele sair (mesma duração; não cabe: sai);
    4. caixas de texto cruzadas no mesmo instante: a de antes sai 0,05 s antes da seguinte entrar (a que entra está na palavra
       dela); o título do gancho nunca é cortado (quem cede é a outra). Texto que fica com menos de 0,6 s no ar sai."""
    avisos: list[str] = []
    mot = edl.get("motion")
    if not isinstance(mot, list):
        return avisos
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
