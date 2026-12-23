"""ELEMENTOS NA TELA: emoji, seta, destaque desenhado, foto flutuante, adesivo e ícone de traço (22/12/2026).

Por que existe: o editor só punha texto e cartão na tela. Editor humano aponta o produto, circula o preço, cola a figura do que
está sendo dito e mostra a foto ao lado de quem fala (diagnóstico do filme do açougue, 22/12: «emoji, adesivo e seta: não
existem»). O kit ganhou seis modelos (packages/kit/kit/modelos: emoji, seta, destaque, foto_flutuante, adesivo, icone_linha);
este módulo é quem decide o instante, o lugar e o que não cabe.

Contrato da direção (campo `elementos` do bloco, packages/schemas/direcao.schema.json):
  {"tipo": "emoji", "o_que": "carne", "na_palavra": "contra-filé", "lado": "direita", "ponto": [0.4, 0.6], "dur": 1.6,
   "tamanho": "medio", "texto": "olha essa peça", "moldura": "polaroid"}
- `o_que`: emoji e ícone, uma palavra em português (índice em packages/kit/assets/elementos/indice.json) ou o id; destaque,
  circulo | sublinhado | risco; foto, um momento M.. do catálogo (vira quadro parado do vídeo) ou imagem do projeto; adesivo,
  imagem do projeto (com transparência ou fundo branco) ou palavra de emoji.
Regras (cada uma tem teste):
1. Só entra na palavra dita (início - 0,1 s, a âncora de `camadas`). Palavra que a fala não tem: aviso e sai.
2. Fica na zona segura, fora do rosto (as mesmas caixas do encaixe de texto: `rostos.janela_plano`, `protegido` e `cabelo`),
   da legenda e de todo texto no ar (`texto_caixas`, a mesma grade de `camadas`). Não coube no tamanho pedido: encolhe até o
   mínimo legível; não coube nem assim: aviso e sai.
3. Um por vez, com 3 s ou mais entre um e outro, e no máximo 10 a cada 60 s (os mais apertados saem primeiro).
4. Seta e destaque apontam para um ponto do quadro: acabam no corte do plano.
5. Emoji com muita parcimônia: só nas linguagens de COM_EMOJI e no máximo 2 por filme. Nas outras vira desenho riscado à mão (coração
   ou o ícone de traço da mesma palavra); linguagem séria também não usa adesivo de figura.
6. Peça de cliente usa a cor da marca cadastrada; sem cor cadastrada, branco (nunca o vermelho da casa). `paleta_elementos` da
   direção (as cores que o dono deu para o filme) vence, menos o vermelho da casa em peça de cliente. Todo traço tem contorno: azul-escuro na cor clara, branco na escura.
7. Hierarquia (receita do filme do açougue aprovada pelo dono, 22/12): no máximo UM elemento grande por bloco, e nenhum quando o
   bloco já tem palavra em tela ou cartão; UM auge gráfico no filme (`auge: true` ou a máscara de coração), maior, na cor do auge
   com contorno branco (azul-escuro se a cor for clara). Cliente sem cor cadastrada: o auge sai na cor de destaque da linguagem, ou em
   branco; vermelho só na creat.MTT, na cor do cliente ou nas cores que o dono deu. Marcou dois: fica o do bloco mais forte.
Falhou: vira aviso e o filme segue. Direção sem `elementos` (toda direção de antes de 22/12): nada muda.
Na montagem, `encaixar_no_rosto` confere o lugar com o rosto MEDIDO no quadro e com a legenda na altura final (o texto manda;
o elemento muda de lugar ou sai) e `preparar_na_cena` confere o arquivo e tira o quadro parado do vídeo.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import os
import pathlib
import re
import subprocess
import tempfile

from motor import config
from motor.etapas import camadas as CAM
from motor.etapas.catalogo import norm, tokens
from motor.etapas.montagem import texto_caixas as TC

PASTA = "assets/elementos"
TIPOS = TC.ELEMENTOS
APELIDOS = {"circulo": ("destaque", "circulo"), "sublinhado": ("destaque", "sublinhado"), "risco": ("destaque", "risco"),
            "foto": ("foto_flutuante", None), "lista": ("lista_mao", None), "icone": ("icone_linha", None), "sticker": ("adesivo", None)}
FORMAS = ("circulo", "sublinhado", "risco")
MOLDURAS = ("polaroid", "papel", "cartao", "adesivo", "coracao")
DUR = {"emoji": 1.5, "seta": 1.9, "destaque": 1.8, "foto_flutuante": 2.6, "adesivo": 1.9, "icone_linha": 1.9,
       "coracao": 1.7, "mascara_coracao": 2.2, "texto_balcao": 2.2, "lista_mao": 3.0}
DUR_MIN, DUR_MAX = 0.9, 4.0
ESPACO_MIN = 3.0           # s entre o começo de um elemento e o do seguinte
POR_60S = 10
TAMANHOS = {"emoji": (0.17, 0.24, 0.33), "adesivo": (0.24, 0.33, 0.45), "icone_linha": (0.16, 0.21, 0.28),
            "foto_flutuante": (0.29, 0.37, 0.47), "destaque": (0.24, 0.34, 0.48), "seta": (0.18, 0.25, 0.33),
            "coracao": (0.18, 0.26, 0.36), "mascara_coracao": (0.92, 0.92, 0.92), "texto_balcao": (0.09, 0.115, 0.15),
            "lista_mao": (0.0852, 0.0852, 0.09)}
MINIMO = {"emoji": 0.13, "adesivo": 0.17, "icone_linha": 0.12, "foto_flutuante": 0.23, "coracao": 0.13, "texto_balcao": 0.062,
          "lista_mao": 0.0852}     # menor que isto não se lê no celular (a lista: a letra da legenda, overlay.CINETICA_PISO_TAMANHO)
LISTA_DE_ANTES, LISTA_DE_ANTES_MIN = (0.062, 0.074, 0.09), 0.052      # a lista de filme anterior a 23/12 (resolvedor.cena_de_hoje): sai como foi aprovada
ESCALAS = (1.0, 0.88, 0.76, 0.66, 0.56)
SERIAS = ("comunicado_claro", "cinema_documental", "institucional_premium")
MODOS_SERIOS = ("serio", "clean")


def filme_que_vende(d: dict | None) -> bool:
    """O filme é anúncio? O tipo que o diretor marcou, ou o modelo de anúncio de produto (com o pedido em «auto» o diretor chama o açougue de
    bastidor e ainda assim usa o modelo de anúncio). Depoimento e evento nunca são."""
    d = d or {}
    return d.get("tipo_video") == "anuncio" or (d.get("modelo") == "anuncio-produto" and d.get("tipo_video") not in ("depoimento", "evento"))


SOM = {"emoji": ("chip", -13), "adesivo": ("chip", -12), "seta": ("risco", -11), "destaque": ("risco", -11),
       "icone_linha": ("risco", -13), "foto_flutuante": ("whoosh_curto", -11), "coracao": ("risco", -12),
       "mascara_coracao": ("whoosh_curto", -9), "texto_balcao": ("whoosh_curto", -12), "lista_mao": ("risco", -13)}
VERMELHO_CASA = "#E5231B"
COM_EMOJI = ("vlog_leve",)                                # a linguagem que pede emoji (humor, conversa com amigo)
EMOJI_MAX = 2
CORACOES = ("coracao", "apaixonado", "carinhoso", "maos_coracao", "beijo", "casal")     # figuras que viram coração desenhado
COM_IMAGEM = ("emoji", "adesivo", "icone_linha", "foto_flutuante")
CAMPO = {"foto_flutuante": "largura", "texto_balcao": "corpo", "lista_mao": "corpo"}      # os outros: "tamanho"
GRANDES = ("palavra_tela", "palavra_cores", "palavra_contorno", "cartao_tipo", "cartao_numero", "cartao_relogio", "produto_palavra")
TINTA = "#10223E"                                         # azul-escuro do contorno (receita do açougue)
TEXTO_MAX, ITEM_MAX = 22, 18                              # letras do recado e do item da lista: o que se lê de relance
RESPIRO = 14               # px livres em volta do elemento
PASSO = 24                 # px da grade em que o lugar é procurado
ROSTO_PERTO_S = 1.6        # a análise mede o rosto em quadros soltos: vale o mais perto até esta distância
# grafismo que não ocupa um lugar: o elemento pode nascer junto (a transição só corta o fim dele)
SEM_LUGAR = ("hud", "transicao", "fundo", "moldura_cartao", "revelacao")
EFEITO_DE_TEXTO = ("texto_objeto", "texto_atras", "janela_tela")

# O texto do diretor (entra no fim do catálogo, junto do bloco do acervo). Curto de propósito: o editor confere o resto.
def ligado() -> bool:
    return os.environ.get("EDITOR_ELEMENTOS", "1").strip() != "0"


ELEMENTOS_TXT = (
    "Elementos na tela (`elementos` no bloco, opcional): desenho feito à mão PARA ESTE FILME, que reforça a ideia da frase; nunca pacote "
    "de adesivo. Cada um com motivo e `na_palavra` (as palavras exatas da fala): `{\"tipo\": \"icone_linha\", \"o_que\": \"entrega\", "
    "\"na_palavra\": \"em casa\"}`. Tipos: coracao (carinho, casal, paixão); icone_linha (`o_que` = uma palavra em português: carne, fogo, "
    "dinheiro, relógio); lista_mao (`itens`: [{texto, na_palavra}], 2 a 5): a fala enumera cortes, produtos ou passos; texto_balcao "
    "(`texto` até 22 letras; `ponto` = borda do balcão): sobe de trás do balcão; foto_flutuante (`o_que` = M.. do catálogo ou imagem do "
    "projeto; `moldura`: polaroid, papel, cartao, adesivo, coracao; `texto` = legendinha): a fala cita um produto que a pessoa em quadro não "
    "mostra; adesivo (imagem do projeto); seta e destaque (`o_que`: circulo, sublinhado, risco) só com `ponto` [x, y] em fração do quadro "
    "(0,0 = alto à esquerda) de algo que o catálogo diz onde está; emoji só em linguagem leve, até 2. Hierarquia: no máximo UM `tamanho` "
    "grande por ideia, e UM auge no filme inteiro (`auge`: true, ou mascara_coracao em volta de quem fala), no momento mais forte. "
    "Filme leve de comércio, comida ou humor costuma pedir de 1 a 3, e a piada é o lugar natural do auge. Um por vez, a cada 3 a 6 s só nos trechos que pedem; frase que já tem texto de tela ou apoio não precisa. Assunto sério: "
    "icone_linha ou nada. Cor: a da marca; `paleta_elementos` só com as cores que o pedido der.")


def juntar_no_prompt(bloco: str | None) -> str | None:
    """O bloco do acervo com o texto dos elementos no fim. Sem o bloco (motor sem acervo): fica como estava."""
    return f"{bloco.rstrip()}\n{ELEMENTOS_TXT}" if bloco and ligado() else bloco


def _caber(texto, letras: int) -> str:
    """O texto em até `letras`, sem cortar palavra no meio nem parar em «de», «com», «o». 22/12 (revisão): quem encurta é o editor; texto
    comprido não pode virar volta paga do diretor. Uma palavra só que passe da conta não entra ("")."""
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    if len(t) <= letras:
        return t
    ps = t[:letras + 1].split(" ")[:-1]
    while ps and ps[-1].lower().strip(".,;:!?-–—") in TC.CURTAS | {""}:
        ps.pop()
    return " ".join(ps).rstrip(" ,;:-–—")


# ---------------------------------------------------------------- índice em português
@functools.lru_cache(maxsize=1)
def indice() -> dict:
    d = json.loads((config.KIT / PASTA / "indice.json").read_text(encoding="utf-8"))
    return {"emojis": d["emojis"], "icones": d["icones"]}


def _raiz(t: str) -> str:
    """Singular aproximado («carnes» -> «carne», «promoções» -> «promocao», «cartões» -> «cartao»)."""
    if len(t) > 4 and t.endswith("oes"):
        return t[:-3] + "ao"
    if len(t) > 4 and t.endswith("ais"):
        return t[:-2] + "l"
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


@functools.lru_cache(maxsize=2)
def _busca(tipo: str) -> tuple[dict, dict]:
    """(frase normalizada -> id, palavra isolada -> id). A primeira do índice vence: cada palavra aponta para uma figura só."""
    frases, soltas = {}, {}
    for i, it in indice()[tipo].items():
        frases.setdefault(" ".join(_raiz(t) for t in tokens(i.replace("_", " ").replace("-", " "))), i)
    for i, it in indice()[tipo].items():
        for p in it["palavras"]:
            ts = [_raiz(t) for t in tokens(p)]
            if ts:
                frases[" ".join(ts)] = frases.get(" ".join(ts), i)
                if len(ts) == 1 and len(ts[0]) >= 4:
                    soltas.setdefault(ts[0], i)
    return frases, soltas


def achar_figura(o_que: str, tipo: str = "emojis") -> str | None:
    """Id da figura para uma palavra em português (ou o id, ou o próprio emoji). None = o acervo não tem."""
    import difflib
    cru = str(o_que or "").strip()
    its = indice()[tipo]
    if cru in its:
        return cru
    puro = cru.replace("\ufe0f", "")
    if tipo == "emojis" and puro:
        for i, it in its.items():
            if puro == it["emoji"].replace("\ufe0f", ""):
                return i
    frases, soltas = _busca(tipo)
    ts = [_raiz(t) for t in tokens(cru)]
    if not ts:
        return None
    for n in range(len(ts), 0, -1):                      # a frase inteira, depois os pedaços dela, do maior para o menor
        for a in range(len(ts) - n + 1):
            f = " ".join(ts[a:a + n])
            if (n > 1 or n == len(ts)) and f in frases:
                return frases[f]
    for t in sorted(ts, key=len, reverse=True):
        if t in soltas:
            return soltas[t]
    if len(ts) == 1 and len(ts[0]) >= 5:                 # um erro de grafia («carinho» NÃO vira «carrinho»: 0,9 de semelhança)
        perto = difflib.get_close_matches(ts[0], list(frases), n=1, cutoff=0.92)
        return frases[perto[0]] if perto else None
    return None


def caminho_figura(i: str, tipo: str = "emojis") -> str:
    return f"{PASTA}/{tipo}/{indice()[tipo][i]['arquivo']}"


def _eh_arquivo(s: str) -> bool:
    return bool(re.search(r"\.(png|jpe?g|webp|svg|pdf)$", s, re.I)) or s.startswith(("/", "assets/", "entrada/", "marcas/", "biblioteca/"))


# ---------------------------------------------------------------- rosto pela análise do material
def rostos_da_analise(edl: dict, rostos_da_fonte):
    """`rostos(t)` para a resolução, antes de qualquer quadro ser aberto: o rosto que a análise mediu na fonte, levado para a
    tela pela MESMA janela que o encaixe de texto usa (`rostos.janela_plano`). `rostos_da_fonte(fid) -> (w, h, [{t, caixas}])`
    ou None. Devolve a lista de caixas (fração da tela) ou None quando a análise não mediu perto daquele instante."""
    from motor.etapas.montagem import rostos as RO
    W, H = CAM._fmt(edl)

    def rostos(t: float):
        p = RO.plano_em(edl, t)
        dado = rostos_da_fonte(p.get("fonte")) if p else None
        if not dado:
            return None
        fw, fh, medidos = dado
        s = RO.tempo_fonte(p, t)
        perto = sorted((m for m in medidos if abs(float(m["t"]) - s) <= ROSTO_PERTO_S), key=lambda m: abs(float(m["t"]) - s))[:2]
        if not perto:
            return None
        out = []
        for m in perto:
            cs = [c for c in m.get("caixas") or [] if c[2] > 0 and c[3] > 0]
            if not cs:
                continue
            maior = max(cs, key=lambda c: c[2] * c[3])
            x0, y0, ww, wh = RO.janela_plano(p, t, fw, fh, W, H, rosto_cx=maior[0] + maior[2] / 2, rosto_cy=maior[1] + maior[3] / 2)
            for c in cs:
                r = ((c[0] * fw - x0) / ww, (c[1] * fh - y0) / wh, ((c[0] + c[2]) * fw - x0) / ww, ((c[1] + c[3]) * fh - y0) / wh)
                if 0 <= (r[0] + r[2]) / 2 <= 1 and 0 <= (r[1] + r[3]) / 2 <= 1 and r[3] - r[1] >= 0.035:
                    out.append(r)
        return out
    return rostos


def _cabeca(r, W: int, H: int) -> tuple:
    """Rosto (px) com o respiro e o cabelo do encaixe de texto: nem a testa nem o queixo ficam debaixo do elemento."""
    from motor.etapas.montagem import rostos as RO
    a, b = RO.protegido(r, H), RO.cabelo(r)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


# ---------------------------------------------------------------- o que já ocupa a tela
def _amostras(de: float, ate: float) -> list[float]:
    """Instantes em que o rosto conta: começo, fim e a cada 0,8 s no meio (a lista fica vários segundos e a pessoa anda)."""
    n = max(2, math.ceil((ate - de) / 0.8))
    return [round(min(max(de + 0.05, de + (ate - de) * k / n), ate - 0.05), 3) for k in range(n + 1)]


class _Tela:
    """O que está no ar entre `de` e `ate`: rostos, legenda e textos, em px. `cheia`: um cartão ou efeito toma a tela."""

    def __init__(self, edl: dict, de: float, ate: float, rostos, ignorar=()):
        self.W, self.H = W, H = CAM._fmt(edl)
        z = TC.ZONA
        self.zona = (z["esquerda"], z["topo"], W - z["direita"], H - z["base"])
        self.cheia = None
        self.fixas: list[tuple] = []                     # legenda e textos
        self.rostos: list[tuple] = []
        self.textos = 0                                  # textos no ar, fora a legenda (a máscara de coração não divide a tela)
        for t in _amostras(de, ate):
            med = rostos(t) if rostos is not None else None
            if med is None:                              # ninguém mediu perto dali: a zona padrão, se quem fala está em quadro
                if CAM._fala_em_quadro(edl, t):
                    r = CAM.ROSTO_PADRAO
                    self.rostos.append((r[0] * W, r[1] * H, r[2] * W, r[3] * H))
            else:
                self.rostos += [_cabeca((r[0] * W, r[1] * H, r[2] * W, r[3] * H), W, H) for r in med]
        self.rostos = list(dict.fromkeys(self.rostos))
        leg = CAM._faixa_legenda(edl, de, ate)
        if leg:
            self.fixas.append((0.0, leg[0] * H, float(W), leg[1] * H))
        for m in edl.get("motion") or []:
            if any(m is x for x in ignorar) or CAM.invalidas([m]) or CAM._junto(m, {"de": de, "ate": ate}) <= CAM.TOL_TEMPO:
                continue
            mod = str(m.get("modelo") or "")
            if mod in SEM_LUGAR or mod.startswith("hf_tr_"):
                continue
            if mod in TIPOS:
                self.cheia = "outro elemento"            # um por vez
                continue
            if mod.startswith(("legenda", "hf_leg_")):   # legenda que o próprio modelo de vídeo desenha: faixa larga
                y = float((m.get("props") or {}).get("y") or 0.7)
                self.fixas.append((0.0, (y - CAM.FOLGA_CINETICA) * H, float(W), (y + CAM.FOLGA_CINETICA) * H))
                continue
            cx = None if mod in CAM.OPACAS else CAM._caixa(m, W, H)
            if cx is None:
                self.cheia = mod
            else:
                self.fixas.append(tuple(cx))
                self.textos += 1
        for e in edl.get("efeitos") or []:
            if e.get("tipo") in EFEITO_DE_TEXTO and e.get("de") is not None and CAM._junto(e, {"de": de, "ate": ate}) > CAM.TOL_TEMPO:
                self.cheia = str(e["tipo"])

    def livre(self, caixas) -> bool:
        z = self.zona
        for c in caixas:
            if c[0] < z[0] - 1 or c[1] < z[1] - 1 or c[2] > z[2] + 1 or c[3] > z[3] + 1:
                return False
            g = (c[0] - RESPIRO, c[1] - RESPIRO, c[2] + RESPIRO, c[3] + RESPIRO)
            if any(CAM._cruza(g, o) > 0 for o in self.fixas) or any(CAM._cruza(c, r) > 0 for r in self.rostos):
                return False
        return True


def _clara(hexa: str) -> bool:
    """Cor clara (branco, amarelo): o contorno branco sumiria nela."""
    r, g, b = (int(hexa.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b > 165


def _camada(modelo: str, props: dict) -> dict:
    return {"modelo": modelo, "props": props}


def _lugar_figura(tela: _Tela, modelo: str, props: dict, campo: str, lado: str | None, evitar: str | None) -> dict | None:
    """{x, y, campo: tamanho} do melhor lugar livre: encostado no rosto (na altura dele), do lado pedido; sem rosto, no terço de
    cima. Encolher custa menos que ir parar longe da cabeça de quem fala, e mais que uns centímetros de distância."""
    W, H = tela.W, tela.H
    z = tela.zona
    base = float(props[campo])
    r = max(tela.rostos, key=CAM._area) if tela.rostos else None
    melhor, minimo = None, LISTA_DE_ANTES_MIN if modelo == "lista_mao" and base < MINIMO[modelo] else MINIMO[modelo]
    for esc in ESCALAS:
        tam = max(minimo, base * esc)
        p0 = {**props, campo: round(tam, 4), "x": 0.0, "y": 0.0}
        cx = TC.caixa_elemento(_camada(modelo, p0), W, H)
        mw, mh, ox, oy = (cx[2] - cx[0]) / 2, (cx[3] - cx[1]) / 2, (cx[0] + cx[2]) / 2, (cx[1] + cx[3]) / 2
        y = z[1] + mh
        while y <= z[3] - mh:
            x = z[0] + mw
            while x <= z[2] - mw:
                if tela.livre([(x - mw, y - mh, x + mw, y + mh)]):
                    meio = (r[0] + r[2]) / 2 if r else W / 2
                    onde = "esquerda" if x < meio else "direita"
                    if r:
                        ax = r[0] - mw - 26 if onde == "esquerda" else r[2] + mw + 26
                        ay = (r[1] + r[3]) / 2 - 0.12 * (r[3] - r[1])
                    else:
                        ax, ay = {"esquerda": 0.30 * W, "direita": 0.64 * W}.get(lado or "", 0.48 * W), 0.36 * H
                    nota = abs(x - ax) / W + 1.3 * abs(y - ay) / H + (0.8 if lado in ("esquerda", "direita") and onde != lado else 0.0)
                    nota += (0.12 if lado is None and onde == evitar else 0.0) + 0.9 * (1 - esc)
                    if melhor is None or nota < melhor[0] - 1e-9:
                        melhor = (nota, x - ox, y - oy, tam)
                x += PASSO
            y += PASSO
        if tam <= minimo + 1e-9:
            break
    return {"x": round(melhor[1] / W, 4), "y": round(melhor[2] / H, 4), campo: round(melhor[3], 4)} if melhor else None


def _lugar_balcao(tela: _Tela, props: dict, ponto) -> dict | None:
    """O texto apoiado na borda que a direção apontou: só o tamanho e o centro cedem, a borda não anda."""
    for esc in ESCALAS:
        p = {**props, "corpo": round(max(MINIMO["texto_balcao"], float(props["corpo"]) * esc), 4), "y": round(float(ponto[1]), 4)}
        c = TC.caixa_elemento(_camada("texto_balcao", {**p, "x": 0.0}), tela.W, tela.H)
        meia = (c[2] - c[0]) / 2
        if 2 * meia > tela.zona[2] - tela.zona[0]:
            continue
        x = min(max(float(ponto[0]) * tela.W, tela.zona[0] + meia), tela.zona[2] - meia)
        if tela.livre([(x - meia, c[1], x + meia, c[3])]):
            return {"x": round(x / tela.W, 4), "y": p["y"], "corpo": p["corpo"]}
    return None


def _coracao_cerca(w: float, cx: float, cy: float, c, folga: float = 0.88) -> bool:
    """A cabeça `c` (px) cabe no coração do kit (elementos_comum.coracao) de largura `w`? `folga`: o traço e o torto da mão."""
    curva = TC.metade_do_coracao()
    # a cabeça é oval: os lados contam até o meio e o queixo com 60% da largura
    for y, meia in ((c[1] + 0.3 * (c[3] - c[1]), 0.5), ((c[1] + c[3]) / 2, 0.5), (c[3], 0.3)):
        larg = max([x for (x, v), (_, v2) in zip(curva, curva[1:]) if min(v, v2) <= (y - cy) / w <= max(v, v2)] or [0.0]) * w * folga
        if larg < abs((c[0] + c[2]) / 2 - cx) + meia * (c[2] - c[0]):
            return False
    return True


def _lugar_mascara(tela: _Tela, ponto=None) -> dict | None:
    """O coração em volta do rosto: largo o bastante para a cabeça inteira, com a covinha (e o traço dela) acima do cabelo. A covinha fica 0,22 da
    largura acima do centro (elementos_comum.coracao)."""
    W, H = tela.W, tela.H
    if tela.textos:
        return None
    if tela.rostos:
        r = max(tela.rostos, key=CAM._area)
        cx, w = (r[0] + r[2]) / 2, 0.92 * W
        while w < 2.0 * W and not _coracao_cerca(w, cx, r[1] - 24 + 0.19 * w, r):
            w += 0.03 * W
        return {"x": round(cx / W, 4), "y": round((r[1] - 24 + 0.19 * w) / H, 4), "tamanho": round(w / W, 4)}
    return {"x": round(ponto[0], 4), "y": round(ponto[1], 4), "tamanho": 0.92} if ponto else None


def _lugar_seta(tela: _Tela, props: dict, lado: str | None) -> dict | None:
    """De onde a seta sai para apontar o ponto: a direção mais livre, de preferência na diagonal de cima e do lado pedido."""
    for comp in (1.0, 0.82, 0.66):
        op = []
        for g in range(0, 360, 15):
            p = {**props, "angulo": g, "comprimento": round(float(props["comprimento"]) * comp, 4)}
            if not tela.livre(TC.caixas_elemento(_camada("seta", p), tela.W, tela.H)):
                continue
            nota = min(abs(g - 235), abs(g - 305)) / 180
            vem = "esquerda" if math.cos(math.radians(g)) < 0 else "direita"
            op.append((nota + (0.6 if lado in ("esquerda", "direita") and vem != lado else 0), g, p))
        if op:
            p = min(op, key=lambda x: (x[0], x[1]))[2]
            return {"angulo": p["angulo"], "comprimento": p["comprimento"]}
    return None


# ---------------------------------------------------------------- da direção para o EDL
def _semente(*partes) -> int:
    return int(hashlib.sha256("|".join(map(str, partes)).encode()).hexdigest()[:7], 16)


def _momento_por_palavra(catalogo: dict | None, o_que: str) -> str | None:
    """O momento do catálogo que mostra `o_que` («contra-filé» -> o M.. cuja descrição cita contra filé), produto primeiro."""
    alvo = {_raiz(t) for t in tokens(o_que) if len(t) >= 4}
    if not alvo:
        return None
    op = []
    for c in (catalogo or {}).get("clipes") or []:
        for m in c.get("momentos") or []:
            tem = alvo & {_raiz(t) for t in tokens(str(m.get("desc") or ""))}
            if len(tem) == len(alvo):
                op.append((m.get("tipo") != "produto", -float(m.get("nota") or 0), str(m["id"])))
    return min(op)[2] if op else None


def _resolver_arte(item: dict, modelo: str, seria: bool, momento, catalogo, existe, emoji_ok: bool) -> tuple[str, dict, str | None]:
    """(modelo final, props da arte, aviso). Levanta ValueError com o motivo quando não há arte."""
    q = str(item.get("o_que") or "").strip()
    if modelo == "destaque":
        f = norm(q).replace(" ", "")
        return modelo, {"forma": f if f in FORMAS else "circulo"}, None
    if modelo in ("seta", "coracao", "mascara_coracao", "lista_mao"):
        return modelo, {}, None
    if modelo == "texto_balcao":
        txt = _caber(item.get("texto") or q, TEXTO_MAX)
        if not txt:
            raise ValueError("sem `texto`")
        ps = txt.split()                                  # duas linhas quando a frase é comprida: letra maior, a mesma largura
        cortes = [[" ".join(ps[:k]), " ".join(ps[k:])] for k in range(1, len(ps))] if len(txt) > 12 else []
        return modelo, {"linhas": min(cortes, key=lambda x: max(map(len, x))) if cortes else [txt]}, None
    if not q:
        raise ValueError("sem `o_que`")
    if modelo == "foto_flutuante":
        mid = q if re.fullmatch(r"M\d+\.\d+", q) else None
        if mid is None and _eh_arquivo(q):
            img = existe(q)
            if not img:
                raise ValueError(f"a imagem «{q[:60]}» não está no projeto")
            return modelo, {"imagem": img}, None
        aviso = None
        if mid is None:
            mid = _momento_por_palavra(catalogo, q)
            if mid is None:
                raise ValueError(f"nenhum momento do catálogo mostra «{q[:40]}»")
            aviso = f"«{q[:40]}» virou a foto do momento {mid}"
        quadro = momento(mid) if momento else None
        if not quadro:
            raise ValueError(f"o momento {mid} não existe no catálogo")
        return modelo, {"quadro": quadro}, aviso
    if modelo == "adesivo" and _eh_arquivo(q):
        img = existe(q)
        if not img:
            raise ValueError(f"a imagem «{q[:60]}» não está no projeto")
        return modelo, {"imagem": img}, None
    if modelo in ("emoji", "adesivo") and not seria:
        i = achar_figura(q, "emojis")
        if i and not emoji_ok:                            # a figura pronta vira desenho do filme
            if i.startswith(CORACOES):
                return "coracao", {}, "a linguagem do filme não pede emoji; entrou o coração desenhado"
            k = achar_figura(q, "icones") or next((x for x in (achar_figura(p, "icones") for p in indice()["emojis"][i]["palavras"]) if x), None)
            if k:
                return "icone_linha", {"imagem": caminho_figura(k, "icones")}, "a linguagem do filme não pede emoji; entrou o desenho à mão"
            raise ValueError(f"a linguagem do filme não pede emoji e não há desenho para «{q[:40]}»")
        if i:
            return modelo, {"imagem": caminho_figura(i, "emojis")}, None
        i = achar_figura(q, "icones")
        if i:
            return "icone_linha", {"imagem": caminho_figura(i, "icones")}, f"o acervo não tem emoji de «{q[:40]}»; entrou o ícone"
        raise ValueError(f"o acervo não tem figura para «{q[:40]}»")
    i = achar_figura(q, "icones")
    if i:
        return "icone_linha", {"imagem": caminho_figura(i, "icones")}, (
            "linguagem séria não usa emoji; entrou o ícone de traço" if modelo != "icone_linha" else None)
    if modelo == "icone_linha" and not seria and emoji_ok:
        i = achar_figura(q, "emojis")
        if i:
            return "emoji", {"imagem": caminho_figura(i, "emojis")}, f"o acervo não tem ícone de «{q[:40]}»; entrou o emoji"
    raise ValueError(f"o acervo não tem ícone para «{q[:40]}»" + (" e linguagem séria não usa emoji" if seria and modelo != "icone_linha" else ""))


def imagem_permitida(img, projeto: str, fontes=None) -> str | None:
    """O caminho da imagem, se ela é do kit (`assets/...`) ou do armazenamento DESTE projeto; None para todo o resto. 22/12 (revisão):
    `o_que` vem do diretor, e um caminho qualquer do servidor (o material de outro cliente, um segredo) ia parar na tela.
    Caminho absoluto (`/...` ou `/@abs/...`) só dentro dessas mesmas pastas. Endereço da internet não entra."""
    from motor.provedores.armazenamento_local import ChaveInvalida, validar_chave
    img = str(img or "").strip()
    projeto = projeto if re.fullmatch(r"[\w-]+", projeto or "") else None
    do_kit = (config.KIT / "assets").resolve()
    if img.startswith("/"):
        cru = pathlib.Path(img.removeprefix("/@abs"))
        if ".." in cru.parts or not cru.is_absolute():
            return None
        arm = getattr(fontes, "arm", None)
        raizes = [r for r in (getattr(arm, "raiz", None), getattr(arm, "cache", None),
                              fontes.dados / "armazenamento" if getattr(fontes, "dados", None) else None) if r]
        pastas = [do_kit] + [(pathlib.Path(r) / a / projeto).resolve() for r in raizes for a in ("entrada", "derivados") if projeto]
        p = cru.resolve()                                # o atalho (link) vale pelo lugar para onde aponta
        return img if p.is_file() and any(p.is_relative_to(x) for x in pastas) else None
    try:
        validar_chave(img)
    except ChaveInvalida:                                # vazio, «..», barra invertida, caractere de controle
        return None
    if img.startswith("assets/"):
        p = (config.KIT / img).resolve()
        return img if p.is_file() and p.is_relative_to(do_kit) else None
    # chave do armazenamento: se o arquivo existe quem confere é a montagem (preparar_na_cena)
    return img if projeto and img.startswith((f"entrada/{projeto}/", f"derivados/{projeto}/")) else None


def _rarear(cands: list[dict], teto: int) -> list[dict]:
    """Até `teto`: sai um de cada vez, sempre o que está no menor vão entre os vizinhos (o respiro fica por igual no filme inteiro)."""
    fica = list(cands)
    while len(fica) > teto:
        vao = [fica[k + 1]["de"] - fica[k - 1]["de"] if 0 < k < len(fica) - 1 else 1e9 for k in range(len(fica))]
        vao = [2e9 if c.get("auge") else v for c, v in zip(fica, vao)]            # o auge nunca é quem sai
        fica.pop(min(range(len(fica)), key=lambda k: (vao[k], k)))
    return fica


def _sem_grande_demais(cands: list[dict], direcao: dict, edl: dict, janelas: dict) -> list[str]:
    """Hierarquia: um auge no filme, um grande por bloco, nenhum grande onde já há palavra em tela, cartão ou efeito de texto."""
    avisos = []
    forca = {b.get("id"): float(b.get("intensidade") or 0) for b in direcao.get("blocos") or []}
    drop = (direcao.get("trilha") or {}).get("drop_em") if isinstance(direcao.get("trilha"), dict) else None
    auges = [c for c in cands if c["modelo"] == "mascara_coracao" or c["item"].get("auge") is True]
    if auges:
        fica = max(auges, key=lambda c: (c["bid"] == drop, forca.get(c["bid"], 0), c["modelo"] == "mascara_coracao", -c["de"]))
        fica["auge"] = True
        for c in auges:
            if c is not fica:
                if c["modelo"] == "mascara_coracao":
                    c["modelo"] = "coracao"
                avisos.append(f"{c['quem']}: o filme tem um auge gráfico só, e ele ficou no bloco {fica['bid']}; este entrou em tamanho médio")
                c["medio"] = True
    for bid in dict.fromkeys(c["bid"] for c in cands):
        do_bloco = [c for c in cands if c["bid"] == bid]
        a, b = janelas.get(bid, (-1.0, -1.0))
        cheio = any(m.get("modelo") in GRANDES and a <= float(m.get("de") or 0) < b for m in edl.get("motion") or []) or any(
            e.get("tipo") in EFEITO_DE_TEXTO and a <= float(e.get("de") or -9) < b for e in edl.get("efeitos") or [])
        tem = any(c.get("auge") for c in do_bloco)
        for c in do_bloco:
            if c.get("auge") or c.get("medio") or c["item"].get("tamanho") != "grande":
                continue
            if tem or cheio:
                c["medio"] = True
                avisos.append(f"{c['quem']}: o bloco já tem um elemento grande; este entrou em tamanho médio")
            tem = True
    return avisos


def _itens(item: dict, pal, jan, de: float, vocabulario, corrigir, cliente: bool) -> tuple[list[dict], list[str]]:
    """Itens da lista, cada um na palavra dele, em ordem. Item que a fala não diz sai; número que a fala não diz também (preço na
    tela só com a fala por trás)."""
    from motor.etapas.montagem.overlay import _NEGA
    from motor.marca import _tem_casa
    dito = {n for p in pal for n in re.findall(r"\d+", str(p[2]))}
    out, av, t = [], [], de
    for it in (item.get("itens") or [])[:5]:
        txt = _caber((it or {}).get("texto"), ITEM_MAX)
        a = CAM.achar(str(it.get("na_palavra") or txt), pal, perto=t, janela=jan, vocabulario=vocabulario, corrigir=corrigir)
        if not txt or not a["achou"] or CAM.instante(a) < t - 0.05 or a["t"] - t > 6:
            av.append(f"o item «{txt}» não está na fala, na ordem; ficou fora da lista")
        elif not set(re.findall(r"\d+", txt)) <= dito or (cliente and _tem_casa(txt)):
            av.append(f"o item «{txt}» tem número ou nome que não podia ir para a tela; ficou fora da lista")
        else:
            t = CAM.instante(a)
            i = next((k for k, p in enumerate(pal) if float(p[0]) >= a["t"] - 0.02), 0)
            f = next((k for k, p in enumerate(pal) if float(p[0]) >= float(a["fim"]) - 0.02), len(pal))
            f += str(pal[f - 1][2]).strip()[-1:] not in tuple(".,;:!?…")
            solta = lambda k: k < 0 or str(pal[k][2]).strip()[-1:] in tuple(".,;:!?…") or float(pal[k + 1][0]) - float(pal[k][1]) > 0.35      # noqa: E731
            ini = i if solta(i - 1) else i - 1 if solta(i - 2) else i - 2             # a negação de outra frase («Não perca! Picanha…») não conta
            if any(w in _NEGA for p in pal[ini:f] for w in CAM.tokens(str(p[2]))):      # «sem taxa, sem juros», «sal grosso não»: a lista tem marca de certo
                raise ValueError(f"a fala nega «{txt}»; em lista com marca de certo ela diria o contrário")
            out.append({"texto": txt, "i": round(t, 3)})
    if len(out) < 2:
        raise ValueError("a lista precisa de 2 itens ditos na fala, em ordem")
    return out, av


def elementos_no_edl(direcao: dict, edl: dict, *, rostos=None, momento=None, catalogo: dict | None = None, existe=None,
                     vocabulario: list[dict] | None = None, corrigir=None, cor: str | None = None, seria: bool = False,
                     cliente: bool = False, semente: str = "", emoji_ok: bool = False, medida=None, destaque: str | None = None, cena_hoje: bool = True) -> list[str]:
    """Põe no EDL (no lugar) os elementos de `blocos[].elementos` e devolve os avisos. Chamar DEPOIS de `camadas.arrumar`:
    os textos já estão no lugar e no tempo finais, e o elemento é quem se ajusta.

    `rostos(t)`: caixas em fração da tela, [] se não há rosto, None se ninguém mediu (vale a zona padrão de quem fala).
    `momento(M..)`: {"fonte", "t0", "t1"} do material. `cor`: a da marca (None = branco). `seria`: linguagem ou modo sério.
    `emoji_ok`: a linguagem do filme pede emoji (senão vira desenho à mão).
    `destaque`: a cor de destaque da linguagem, para o auge de quem não tem cor cadastrada.
    `cena_hoje`: False no ajuste de filme anterior a 23/12 (a lista fica na letra de antes).
    `medida(fonte)`: (largura, altura) do quadro da gravação em pé, para levar o `ponto` do catálogo ao recorte do filme."""
    avisos: list[str] = []
    blocos = [b for b in direcao.get("blocos") or [] if b.get("elementos")]
    if not blocos:
        return avisos
    existe = existe or (lambda i: imagem_permitida(i, str(edl.get("projeto") or "")))
    mot = edl.setdefault("motion", [])
    pal = sorted((list(p) for p in (edl.get("legendas") or {}).get("palavras") or [] if p and len(p) >= 3), key=lambda p: float(p[0]))
    janelas = {b.get("id"): (float(b["t0"]), float(b["t1"])) for b in edl.get("blocos") or [] if "t0" in b and "t1" in b}
    dur_filme = float(edl.get("duracao") or 0)
    fecho = next((m for m in mot if m.get("id") == "fecho"), None)
    fim = min(dur_filme or 1e9, float(fecho["de"]) if fecho else 1e9)
    pf = direcao.get("paleta_elementos") if isinstance(direcao.get("paleta_elementos"), dict) else {}
    hexa = {k: v for k, v in pf.items() if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(v))}
    tinta = {"cor": hexa.get("cor") or cor or "#FFFFFF", "contorno": hexa.get("contorno")}
    if cliente and str(cor or "").upper() != VERMELHO_CASA:       # o vermelho da casa só numa marca que seja dessa cor
        hexa = {k: v for k, v in hexa.items() if v.upper() != VERMELHO_CASA}
        destaque = None if str(destaque or "").upper() == VERMELHO_CASA else destaque
    do_auge = hexa.get("auge") or cor or destaque or "#FFFFFF"
    tinta_auge = {"cor": do_auge, "contorno": TINTA if _clara(do_auge) else "#FFFFFF"}

    # 1) o quê e quando
    cands: list[dict] = []
    for b in blocos:
        bid = b.get("id")
        for k, item in enumerate(b.get("elementos") or []):
            quem = f"elemento {k + 1} do bloco {bid}"
            try:
                tipo, forma = APELIDOS.get(str(item.get("tipo")), (item.get("tipo"), None))
                quem = f"{tipo} «{item.get('o_que') or forma or ''}» ({bid})"
                if tipo not in TIPOS:
                    raise ValueError("tipo que não existe")
                na = str(item.get("na_palavra") or "").strip()
                if not na:
                    raise ValueError("sem `na_palavra`; elemento só entra na palavra que ele ilustra")
                if not pal:
                    raise ValueError("filme sem fala; não há palavra onde entrar")
                jan = janelas.get(bid)
                a = CAM.achar(na, pal, perto=jan[0] if jan else 0.0, janela=jan, vocabulario=vocabulario, corrigir=corrigir)
                if not a["achou"]:
                    raise ValueError(f"«{na}» não foi achada na fala")
                modelo, props, av = _resolver_arte({**item, "o_que": item.get("o_que") or forma}, tipo, seria, momento, catalogo, existe, emoji_ok)
                if av:
                    avisos.append(f"{quem}: {av}")
                if modelo == "lista_mao":
                    props["itens"], avs = _itens(item, pal, jan, CAM.instante(a), vocabulario, corrigir, cliente)
                    avisos += [f"{quem}: {x}" for x in avs]
                cands.append({"quem": quem, "bid": bid, "k": k, "item": item, "modelo": modelo, "props": props, "de": CAM.instante(a),
                              "ancora": {"na_palavra": na, "t_palavra": a["t"], "achou": True}})
            except (ValueError, AttributeError, TypeError) as ex:
                avisos.append(f"{quem}: {ex}; saiu (o filme segue sem ele)")
    cands.sort(key=lambda c: c["de"])
    for c in [c for c in cands if c["modelo"] == "emoji"][EMOJI_MAX:]:
        cands.remove(c)
        avisos.append(f"{c['quem']}: passa de {EMOJI_MAX} emojis no filme; saiu")
    avisos += _sem_grande_demais(cands, direcao, edl, janelas)
    auge = next((c for c in cands if c.get("auge")), None)
    for c in [c for c in cands if auge and c is not auge and abs(c["de"] - auge["de"]) < ESPACO_MIN]:
        cands.remove(c)                                  # o auge precisa de respiro: quem está perto dele é que cede
        avisos.append(f"{c['quem']}: cai perto do auge gráfico do filme; saiu")
    teto = max(1, int(dur_filme / 60 * POR_60S + 0.01)) if dur_filme else POR_60S
    fica = _rarear(cands, teto)
    for c in cands:
        if not any(c is x for x in fica):
            avisos.append(f"{c['quem']}: passa de {teto} elementos neste filme; saiu")

    # 2) onde
    ultimo_de, ultimo_fim, lado_ant = -1e9, -1e9, None
    for n, c in enumerate(fica):
        try:
            de = c["de"]
            if de - ultimo_de < ESPACO_MIN - 1e-6 or de < ultimo_fim:
                raise ValueError(f"a menos de {CAM._br(ESPACO_MIN)[:-1]} s do elemento anterior")
            c["item"] = _ponto_no_filme(c["item"], edl, de, medida)
            camada, av = _por(c, edl, de, fim, rostos=rostos, tinta=tinta_auge if c.get("auge") else tinta, cliente=cliente, evitar=lado_ant, cena_hoje=cena_hoje,
                              semente=semente, n=n)
        except (ValueError, TypeError, KeyError) as ex:
            avisos.append(f"{c['quem']}: {ex}; saiu")
            continue
        if av:
            avisos.append(f"{c['quem']}: {av}")
        mot.append(camada)
        som, g = SOM[camada["modelo"]]
        pan = round(max(-0.35, min(0.35, (float(camada["props"]["x"]) - 0.5) * 0.7)), 2)
        for t in [camada["de"]] + [i["i"] for i in camada["props"].get("itens") or [] if i["i"] > camada["de"] + 0.05]:
            edl.setdefault("sfx", []).append({"t": t, "som": som, "g": g, "pan": pan})      # a lista risca a cada item
        ultimo_de, ultimo_fim = camada["de"], camada["ate"]
        lado_ant = "esquerda" if camada["props"]["x"] < 0.5 else "direita"
    mot.sort(key=lambda x: float(x["de"]))
    if isinstance(edl.get("sfx"), list):
        edl["sfx"].sort(key=lambda x: float(x.get("t") or 0))
    return avisos


def _janela(edl: dict, modelo: str, de: float, pedida, fim: float, ultimo: float | None = None) -> float:
    """O fim do elemento: a duração pedida, sem passar do fecho, da transição seguinte nem (quando aponta para algo do quadro) do
    corte. As figuras acabam no corte quando já ficaram o bastante: sair junto com o plano é o que o olho espera."""
    from motor.etapas.montagem import rostos as RO
    try:
        d = float(pedida)
    except (TypeError, ValueError):
        d = DUR[modelo]
    ate = min(de + max(DUR_MIN, min(DUR_MAX, d)) if ultimo is None else ultimo + 1.7, fim - 0.05)
    for m in edl.get("motion") or []:
        if str(m.get("modelo") or "") == "transicao" or str(m.get("modelo") or "").startswith("hf_tr_"):
            if de < float(m["de"]) < ate:
                ate = float(m["de"])
    p = RO.plano_em(edl, de)
    if p is not None and de < float(p["t1"]) < ate and (
            modelo in ("seta", "destaque", "texto_balcao", "mascara_coracao") or (ultimo is None and float(p["t1"]) - de >= 1.1)):
        ate = float(p["t1"])
    return round(ate, 3)


def _ponto_no_filme(item: dict, edl: dict, t: float, medida) -> dict:
    """O `ponto` vem do catálogo, em fração do quadro da GRAVAÇÃO; a tela mostra só o recorte do plano (9:16, com zoom). Sem esta
    conta a seta de uma gravação horizontal apontava para o lado do produto. Ponto fora do recorte: o produto não está na tela."""
    pt = item.get("ponto")
    if medida is None or not (isinstance(pt, (list, tuple)) and len(pt) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pt)):
        return item
    from motor.etapas.montagem import rostos as RO
    p = RO.plano_em(edl, t)
    wh = medida(p.get("fonte")) if p and not p.get("janela") else None
    if not wh:
        return item
    W, H = CAM._fmt(edl)
    x0, y0, ww, hh = RO.janela_plano(p, t, int(wh[0]), int(wh[1]), W, H)
    x, y = (float(pt[0]) * wh[0] - x0) / ww, (float(pt[1]) * wh[1] - y0) / hh
    if not (-0.02 <= x <= 1.02 and -0.02 <= y <= 1.02):
        raise ValueError("o ponto não aparece no enquadramento deste plano")
    return {**item, "ponto": [round(min(1.0, max(0.0, x)), 4), round(min(1.0, max(0.0, y)), 4)]}


def _por(c: dict, edl: dict, de: float, fim: float, *, rostos, tinta, cliente, evitar, semente, n, cena_hoje=True) -> tuple[dict, str | None]:
    item, modelo = c["item"], c["modelo"]
    itens = c["props"].get("itens")
    ate = _janela(edl, modelo, de, item.get("dur"), fim, itens[-1]["i"] if itens else None)
    if itens and ate - itens[-1]["i"] < 0.7:
        raise ValueError("o último item da lista não tem tempo de ser lido")
    if ate - de < DUR_MIN - 0.15:
        raise ValueError("não sobra tempo antes do corte, da transição ou do fecho")
    tela = _Tela(edl, de, ate, rostos)
    if tela.cheia:
        raise ValueError(f"a tela está ocupada ({tela.cheia})")
    W, H = tela.W, tela.H
    lado = item.get("lado") if item.get("lado") in ("esquerda", "direita") else None
    pedido = "grande" if c.get("auge") else "medio" if c.get("medio") else str(item.get("tamanho"))
    tam = (TAMANHOS[modelo] if cena_hoje or modelo != "lista_mao" else LISTA_DE_ANTES)[{"pequeno": 0, "grande": 2}.get(pedido, 1)] * (1.12 if c.get("auge") and modelo in ("coracao", "seta", "destaque") else 1)
    sem = _semente(semente, c["bid"], c["k"], modelo)
    props = {**c["props"], "semente": sem}
    if modelo not in ("emoji", "adesivo"):
        props.update({k: v for k, v in tinta.items() if v})
    texto = _caber(item.get("texto"), TEXTO_MAX)
    if texto and cliente:
        from motor.marca import _tem_casa
        texto = "" if _tem_casa(texto) else texto
    aviso = None
    pt = item.get("ponto")
    pt = pt if isinstance(pt, (list, tuple)) and len(pt) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in pt) else None
    if modelo == "mascara_coracao":
        onde = _lugar_mascara(tela, pt)
        if onde is None:
            raise ValueError("há texto no ar ou não há rosto para o coração cercar")
        props.update(onde, campo=TINTA)
    elif modelo in ("seta", "destaque"):
        if pt is None:
            raise ValueError("sem `ponto` [x, y] do quadro; não aponta para o vazio")
        z = tela.zona
        if modelo == "seta":
            # alvo na faixa dos botões do aplicativo: a ponta para na borda da zona segura, na mesma direção
            ax, ay = min(max(pt[0] * W, z[0] + 60), z[2] - 60), min(max(pt[1] * H, z[1] + 60), z[3] - 60)
            props.update(x=round(ax / W, 4), y=round(ay / H, 4), comprimento=tam)
            # duas em cada cinco setas dão um laço (se couber): o traço varia de filme para filme
            estilos = ("laco", "curva") if sem % 5 < 2 and tam * W >= 240 and not texto else ("curva",)
            onde = None
            for props["estilo"] in estilos:
                onde = onde or _lugar_seta(tela, {**props, **({"texto": texto} if texto else {})}, lado)
                if onde:
                    break
            if onde and texto:
                props["texto"] = texto
            elif texto:
                onde = _lugar_seta(tela, props, lado)
                aviso = "o recado da seta não coube; ficou só a seta" if onde else None
            if onde is None:
                raise ValueError("nenhuma direção livre do rosto, da legenda e dos textos para apontar aquele ponto")
            props.update(onde)
        else:
            alt = {"circulo": 0.62, "sublinhado": 0.12, "risco": 0.12}[props["forma"]] * tam * W / H
            props.update(x=round(float(pt[0]), 4), y=round(float(pt[1]), 4), largura=tam, altura=round(alt, 4))
            for esc in ESCALAS:
                teste = {**props, "largura": round(tam * esc, 4), "altura": round(alt * esc, 4)}
                if tela.livre(TC.caixas_elemento(_camada(modelo, teste), W, H)):
                    props = teste
                    break
            else:
                raise ValueError("o ponto está no rosto, na legenda, num texto ou fora da zona segura")
    else:
        campo = CAMPO.get(modelo, "tamanho")
        props[campo] = tam
        if modelo == "foto_flutuante":
            ling = str(((edl.get("origem") or {}).get("linguagem") or {}).get("id") or "")
            padrao = "cartao" if ling in SERIAS + ("oferta_varejo", "tech_preciso") else MOLDURAS[sem % 2]
            props["moldura"] = item.get("moldura") if item.get("moldura") in MOLDURAS else padrao
            if texto and props["moldura"] != "adesivo":
                props["texto"] = texto
        if modelo == "coracao":
            props["quantos"] = 1 if c.get("auge") else 1 + sem % 3
        if modelo == "texto_balcao" and pt is None:
            props["borda"] = True                        # ninguém disse onde está o balcão: a borda vem desenhada junto
        if modelo == "emoji":
            props["entrada"] = ("pulo", "pulo", "queda", "pulo", "giro")[n % 5]
        onde = _lugar_balcao(tela, props, pt) if modelo == "texto_balcao" and pt else _lugar_figura(tela, modelo, props, campo, lado, evitar)
        if onde is None:
            raise ValueError("nenhum lugar livre do rosto, da legenda e dos textos")
        if lado and (onde["x"] < 0.5) != (lado == "esquerda"):
            aviso = f"o lado {lado} estava ocupado; foi para o outro"
        props.update(onde)
        if modelo == "foto_flutuante":
            props["lado"] = "esquerda" if onde["x"] < 0.5 else "direita"     # entra pela borda mais perto, sem atravessar o rosto
    return {"id": f"elem_{c['bid']}_{c['k']}", "modelo": modelo, "de": round(de, 3), "ate": ate, "props": props, "ancora": c["ancora"]}, aviso


def do_resolvedor(R, edl: dict) -> list[str]:
    """A chamada única do resolvedor: tira dele o que `elementos_no_edl` precisa (momentos, fontes, rostos da análise, marca,
    linguagem e vocabulário)."""
    d = R.d if isinstance(R.d, dict) else {}
    if not ligado() or not any(b.get("elementos") for b in d.get("blocos") or []):
        return []
    from motor.etapas.resolvedor import aplicar_vocabulario, ortografia_da_casa
    voc = getattr(R, "voc", None) or []

    def analise_da_fonte(fid):
        a = R.an[R.clipe[str(fid).partition("_")[0]]["arquivo"]]
        m = a.get("midia") or {}
        w, h = int(m.get("w") or 0), int(m.get("h") or 0)
        medidos = (a.get("sinais") or {}).get("rostos") or []
        return (w, h, medidos) if w and h and medidos else None

    def medida(fid):
        try:
            m = R.an[R.clipe[str(fid).partition("_")[0]]["arquivo"]].get("midia") or {}
            w, h = int(m.get("w") or 0), int(m.get("h") or 0)
        except (KeyError, TypeError, ValueError):
            return None
        return (w, h) if w and h else None

    def momento(mid):
        if mid not in R.mom:
            return None
        cl, m = R.mom[mid]
        t0, t1 = float(m["t0"]), float(m["t1"])
        fid = R.fonte_de(cl["id"], (t0 + t1) / 2)
        if fid not in (edl.get("fontes") or {}):          # clipe que o filme não usava: a montagem precisa achar o arquivo dele
            edl.setdefault("fontes", {}).update(R._fontes({fid}))
        return {"fonte": fid, "t0": round(t0, 3), "t1": round(t1, 3)}

    cliente = R._cliente()
    perfil = R.perfil or {}
    if cliente:
        cor = perfil.get("cor") if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(perfil.get("cor") or "")) else None
    else:
        cor = VERMELHO_CASA
    ling = str((R.ling or {}).get("id") or "")
    dest = str(((R.ling or {}).get("paleta") or {}).get("destaque") or "")
    return elementos_no_edl(d, edl, rostos=rostos_da_analise(edl, analise_da_fonte), momento=momento, catalogo=R.cat, vocabulario=voc,
                            corrigir=lambda t: ortografia_da_casa(aplicar_vocabulario(t, voc)), cor=cor, cliente=cliente,
                            seria=ling in SERIAS or str(R.m.get("modo") or "") in MODOS_SERIOS, semente=str(R.projeto),
                            emoji_ok=ling in COM_EMOJI, medida=medida, cena_hoje=getattr(R, "cena_hoje", True),
                            destaque=dest if re.fullmatch(r"#[0-9A-Fa-f]{6}", dest) else None,
                            existe=lambda i: imagem_permitida(i, str(R.projeto)))


# ---------------------------------------------------------------- na montagem
def instantes(edl: dict) -> list[float]:
    """Quando medir o rosto por causa dos elementos (o passo `rostos` soma aos instantes da legenda)."""
    out = []
    for m in edl.get("motion") or []:
        if m.get("modelo") in TIPOS and not CAM.invalidas([m]):
            out += _amostras(float(m["de"]), float(m["ate"]))
    return out


def encaixar_no_rosto(edl: dict, medidos: dict[float, list]) -> list[dict]:
    """Confere cada elemento contra o rosto MEDIDO no quadro (px do filme) e a legenda na altura final. Quem ficou em cima muda
    de lugar; sem lugar, sai com o som dele. Devolve o que mudou; os avisos vão para `origem.avisos`."""
    camadas = [m for m in edl.get("motion") or [] if m.get("modelo") in TIPOS and not CAM.invalidas([m])]
    if not camadas:
        return []
    W, H = CAM._fmt(edl)
    tempos = sorted(medidos)

    def rostos(t):
        perto = [x for x in tempos if abs(x - t) <= 0.35]
        return [(r[0] / W, r[1] / H, r[2] / W, r[3] / H) for x in perto for r in medidos[x]] if perto else None
    mudou = []
    for m in camadas:
        tela = _Tela(edl, float(m["de"]), float(m["ate"]), rostos, ignorar=(m,))
        props = m.get("props") or {}
        onde, mod = None, m["modelo"]
        if mod == "mascara_coracao" and not tela.cheia:  # o coração acompanha o rosto medido
            onde = _lugar_mascara(tela, [props.get("x", 0.5), props.get("y", 0.36)])
            if onde and all(abs(float(onde[k]) - float(props.get(k, 9))) <= 0.02 for k in onde):
                continue
        elif tela.livre(TC.caixas_elemento(m, W, H)) and not tela.cheia:
            continue
        if tela.cheia or mod == "mascara_coracao":
            pass
        elif mod == "texto_balcao" and not props.get("borda"):
            onde = _lugar_balcao(tela, props, [props["x"], props["y"]])
        elif mod == "seta":
            onde = _lugar_seta(tela, props, None)
            if onde is None and props.get("texto"):
                onde = _lugar_seta(tela, {k: v for k, v in props.items() if k != "texto"}, None)
                if onde:
                    props.pop("texto")
        elif mod != "destaque":
            onde = _lugar_figura(tela, mod, props, CAMPO.get(mod, "tamanho"),
                                 "esquerda" if float(props.get("x", 0.5)) < 0.5 else "direita", None)
        if onde:
            props.update(onde)
            if mod == "foto_flutuante":
                props["lado"] = "esquerda" if onde["x"] < 0.5 else "direita"
            mudou.append({"id": m.get("id"), "como": "mudou de lugar"})
        else:
            CAM.tirar(edl, m)                            # com o som dele (a lista tem um por item)
            mudou.append({"id": m.get("id"), "como": "saiu"})
            avs = edl.setdefault("origem", {}).setdefault("avisos", [])
            avs.append(f"{m.get('id')} ({mod}) saiu na montagem: em {CAM._br(float(m['de']))} s ele cobriria o rosto, a legenda ou um texto")
    return mudou


def _quadro_parado(quadro: dict, fontes) -> pathlib.Path | None:
    """O quadro mais nítido do momento, em Rec.709, como PNG em cache (chave: arquivo, trecho e giro). None = não saiu."""
    import cv2

    from motor.etapas import cor as CR
    from motor.etapas.montagem.comum import meta
    fid, t0, t1 = quadro["fonte"], float(quadro["t0"]), float(quadro["t1"])
    arq = fontes.video(fid)
    giro = fontes.giro(fid)
    ch = hashlib.sha256(json.dumps([fontes.assinatura(fid), t0, t1, giro, "q1"]).encode()).hexdigest()[:20]
    dest = pathlib.Path(tempfile.gettempdir()) / "editor-elementos" / f"{ch}.png"
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    m = meta(arq)
    f709 = CR.filtro_para_709(CR.cor_da_fonte(arq), m.faixa)
    vf = ",".join(x for x in (f709, "scale='min(1440,iw)':-2:flags=lanczos") if x)
    melhor = None
    for u in (0.3, 0.5, 0.7):
        s = min(max(0.0, t0 + (t1 - t0) * u + fontes.offset(fid)), max(0.0, m.dur - 0.08))
        tmp = dest.with_suffix(f".{int(u * 10)}.png")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s:.3f}", "-i", str(arq), "-frames:v", "1", "-vf", vf, str(tmp)],
                           capture_output=True, timeout=60)
        q = cv2.imread(str(tmp)) if r.returncode == 0 and tmp.is_file() else None
        tmp.unlink(missing_ok=True)
        if q is None:
            continue
        nit = float(cv2.Laplacian(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        if melhor is None or nit > melhor[0]:
            melhor = (nit, q)
    if melhor is None:
        return None
    q = melhor[1]
    if giro:
        q = cv2.rotate(q, {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[giro])
    cv2.imwrite(str(dest), q)
    return dest if dest.is_file() else None


def preparar_na_cena(motion: list[dict], fontes, edl: dict) -> list[str]:
    """Antes do render (no lugar): a imagem de cada elemento existe no disco e o momento do material vira foto. O que falta sai
    com aviso; as outras camadas passam como vieram."""
    from motor.etapas.montagem import overlay as OV
    avisos: list[str] = []
    for m in list(motion):
        if m.get("modelo") not in COM_IMAGEM:
            continue
        props = dict(m.get("props") or {})
        try:
            if props.get("quadro"):
                local = _quadro_parado(props.pop("quadro"), fontes)
                if local is None:
                    raise ValueError("o quadro do vídeo não saiu")
                props.setdefault("foco", [0.5, 0.56])     # na loja o produto fica na altura das mãos, abaixo do centro
            else:
                img = imagem_permitida(props.get("imagem"), str(edl.get("projeto") or ""), fontes)
                local = OV._imagem_produto(img, fontes) if img else None
                if local is None:
                    raise ValueError(f"a imagem «{str(props.get('imagem') or '-')[:80]}» não está no projeto")
                if isinstance(local, pathlib.Path) and local.suffix.lower() == ".pdf":
                    local = OV._pagina_pdf(local, 1)
                    if local is None:
                        raise ValueError("a página do PDF não virou imagem")
            if not str(props.get("imagem") or "").startswith("assets/"):
                props["imagem"] = str(local.resolve()) if isinstance(local, pathlib.Path) else local
            m["props"] = props
        except Exception as ex:  # noqa: BLE001 - elemento nunca derruba o render
            motion.remove(m)
            avisos.append(f"{m.get('id')} ({m.get('modelo')}): {str(ex)[:120]}; saiu (o filme segue sem ele)")
    return avisos
