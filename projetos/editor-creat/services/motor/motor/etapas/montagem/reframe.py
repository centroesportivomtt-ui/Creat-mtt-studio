"""REFRAME 9:16 SEGUINDO O ROSTO (03/12, bloco 6), para fonte horizontal.

Antes: o resolvedor dava a cada plano um centro ESTÁTICO (o rosto do quadro-chave mais perto de `s0`, ~1/s na análise). Quem
andava saía do quadro; quem estava parado ficava bem. Agora, no plano que o resolvedor marcou `seguir: "rosto"` e cuja fonte é
mais larga que a saída (9:16 x 1,05), o render do plano calcula uma TRAJETÓRIA da janela 9:16 ao longo do plano:

1. amostrar: uma leitura da fonte só no trecho do plano, a 8 quadros por segundo e no máximo 960 px de largura, com o YuNet
   (OpenCV, ONNX, CPU, Apache-2.0: o mesmo modelo da análise); cada amostra guarda os rostos, o histograma HSV da cena e o
   centro do que se mexe (para o plano sem rosto);
2. cortes: troca de cena da fonte = histograma de amostras vizinhas acima de CORTE_HIST (o mesmo da cor por cena, bloco 4);
   nas trocas que a análise viu (`cor_cenas`), o limiar cai a 60%. Cada cena tem a sua trajetória; na troca o enquadre muda
   SECO, junto com a imagem (o render acha o quadro exato do corte, como na cor por cena);
3. trilha: rostos ligados entre amostras pela distância; vale a trilha maior e mais contínua (perto do rosto que o
   resolvedor escolheu, se houver empate); buraco curto segura a última posição;
4. caminho: zona morta (a câmera só anda quando o rosto sai de ±12% da janela), teto de velocidade (meia janela por
   segundo, nos dois sentidos, para não atrasar), preso no rosto (nunca a mais de 0,20 a 0,38 janela dele: quem anda rápido não
   sai do quadro, revisão 2) e suavização gaussiana de fase zero: sem tremer, sem salto, sem anda-e-para;
5. sem rosto na cena: segue o assunto (centro do que se mexe, mais suave), e sem isso fica no centro que o resolvedor deu
   (como era antes). Sem o modelo YuNet no disco: nada muda (enquadre fixo de antes) e o relatório da montagem diz.

`trajeto` = [[s, cx, cy], ...]: s no tempo do clipe (o mesmo de `s0`), cx/cy fração da fonte (já girada). Dois pontos com o
mesmo `s` = corte seco. Entre os pontos, interpolação LINEAR (o smoothstep do `enquadre` anda e para a cada chave).

15/12 (releitura, item 11 "formato preso no vertical"): o mesmo reenquadre na VERTICAL. Com o formato no pedido, a fonte do
celular (9:16) vira 4:5, 1:1 ou 16:9: agora a fonte é mais ALTA que a saída e a janela precisa andar para cima e para baixo
(antes nada mudava e a janela ficava parada no centro que o resolvedor deu: quem se mexia saía do quadro ou da zona segura).
Mesmo caminho (zona morta, teto, preso no rosto, suavização), no eixo y e em alturas de janela; o rosto fica um pouco acima
do meio da janela (ROSTO_ACIMA), como no enquadramento de quem fala. Algoritmo próprio (`ALGO_Y`) na chave do cache: os planos
horizontais já em cache (ALGO) não mudam.
"""
from __future__ import annotations

import json
import math
import os
import pathlib
import time

import numpy as np

ALGO = "rf2"                 # muda quando a trajetória muda: entra na chave do cache do plano
HZ = 8.0                     # amostras por segundo de fonte
LARGURA_MAX = 960            # px da amostra (rosto de pessoa em plano aberto 4K ainda passa de 20 px)
FOLGA_S = 0.25               # amostra um pouco antes e depois do plano (borda da interpolação)
ROSTO_MIN = 0.018            # rosto menor que isto (fração da largura) é fundo, não assunto
ZONA_MORTA = 0.12            # fração da LARGURA DA JANELA: rosto dentro dela não mexe a câmera
ZONA_MORTA_ASSUNTO = 0.20
VEL_MAX = 0.50               # larguras de janela por segundo
PRENDE = 0.20                # a câmera nunca fica a mais disto (fração da janela) do rosto antes da suavização...
PRENDE_MAX = 0.38            # ...nem depois dela (trava dura: só morde com quem cruza o quadro em menos de 2 s)
SIGMA_S = 0.30               # suavização (s)
SIGMA_ASSUNTO_S = 0.60
BURACO_MAX_S = 1.0           # rosto some por até isto e volta na mesma trilha
COBERTURA_MIN = 0.25         # a trilha escolhida tem de aparecer em 25% da cena (e em 3 amostras), senão não é o assunto
CORTE_HIST = 0.35            # mesmo limiar de planos.CORTE_HIST (distância de Bhattacharyya HSV 16x8)
CORTE_HIST_DICA = 0.6        # nas trocas que a análise viu, o limiar cai a 60%
LARGA = 1.05                 # fonte mais larga que a saída por este fator: reenquadra
ALGO_Y = "rf2y"              # 15/12: reenquadre vertical (fonte mais alta que a saída: 9:16 -> 4:5, 1:1, 16:9)
ROSTO_ACIMA = 0.08           # 15/12: o centro da janela fica 8% da altura dela ABAIXO do rosto: o rosto a 42% da altura do quadro


def ativo() -> bool:
    """EDITOR_REFRAME=0 desliga (saída de emergência em produção: volta ao enquadre fixo de antes)."""
    return os.environ.get("EDITOR_REFRAME", "1") != "0"


def modelo_rostos(cfg=None) -> str | None:
    """Caminho do YuNet se já está no disco (nunca baixa aqui: o boot baixa, `python -m motor.modelos`).
    16/12 (onda 6, frente visão): EDITOR_YUNET apontando para um arquivo que não existe desligava o reenquadre em silêncio, mesmo
    com o modelo baixado no caminho padrão (o mesmo buraco do EDITOR_PESSOA). Agora avisa e procura no caminho padrão."""
    from motor.provedores.visao_local import YUNET_NOME
    env = os.environ.get("EDITOR_YUNET", "").strip()
    if env:
        if os.path.isfile(env):
            return env
        import logging
        logging.getLogger(__name__).warning("EDITOR_YUNET aponta para %s, que não existe: procuro o YuNet no caminho padrão", env)
    dados = getattr(cfg, "dados", None)
    if dados:
        p = pathlib.Path(dados) / "modelos" / YUNET_NOME
        if p.is_file():
            return str(p)
    return None


def larga(w: float, h: float, fmt: dict) -> bool:
    """Fonte mais larga que a saída (já com o giro aplicado): há folga lateral para a janela andar."""
    W, H = float(fmt.get("w", 1080)), float(fmt.get("h", 1920))
    return h > 0 and w / h > (W / H) * LARGA


def alta(w: float, h: float, fmt: dict) -> bool:
    """15/12: fonte mais ALTA que a saída (9:16 do celular para 4:5, 1:1 ou 16:9): há folga vertical para a janela andar.
    15/12 (revisão da onda 2): nunca num filme 9:16. Gravação de tela e celular de tela alta (1080x2340, 1170x2532, 720x1600)
    são mais altos que 9:16; com a janela andando na vertical, todo filme vertical com essas fontes mudava de enquadre e era
    renderizado de novo (o 9:16 tinha de sair igual a antes). O reenquadre vertical é só para os formatos novos do pedido."""
    W, H = float(fmt.get("w", 1080)), float(fmt.get("h", 1920))
    if H > 0 and abs((W / H) - 9 / 16) < 0.02 * (9 / 16):
        return False
    return h > 0 and w > 0 and (W / H) > (w / h) * LARGA


def eixo(w: float, h: float, fmt: dict) -> str | None:
    """'x' (fonte larga: anda de lado), 'y' (fonte alta: anda para cima e para baixo) ou None (mesma proporção)."""
    return "x" if larga(w, h, fmt) else "y" if alta(w, h, fmt) else None


def altura_janela(w: float, h: float, fmt: dict, zoom: float) -> float:
    """15/12: altura da janela do formato em fração da altura da fonte, no zoom dado (a mesma conta de planos.render_plano)."""
    W, H = float(fmt.get("w", 1080)), float(fmt.get("h", 1920))
    bh = w * H / W if w / h <= W / H else h
    return min(1.0, bh / max(1e-6, zoom) / h)


def largura_janela(w: float, h: float, fmt: dict, zoom: float) -> float:
    """Largura da janela 9:16 em fração da largura da fonte, no zoom dado (igual à conta de planos.render_plano)."""
    W, H = float(fmt.get("w", 1080)), float(fmt.get("h", 1920))
    bw = h * W / H if w / h > W / H else w
    return min(1.0, bw / max(1e-6, zoom) / w)


# ---------------------------------------------------------------- caminho (funções puras, testadas com detector falso)
def _preenche(v: list) -> np.ndarray | None:
    """Segura o último valor nos buracos; o começo sem valor pega o primeiro que existe. None se não há nenhum."""
    if all(x is None for x in v):
        return None
    out, ult = [], next(x for x in v if x is not None)
    for x in v:
        ult = x if x is not None else ult
        out.append(ult)
    return np.asarray(out, float)


def _gauss(x: np.ndarray, sigma_amostras: float) -> np.ndarray:
    """Suavização gaussiana de fase zero, borda segurada. Média de deslocados com peso >= 0: não aumenta a velocidade máxima."""
    if len(x) < 3 or sigma_amostras <= 0:
        return x.copy()
    r = max(1, int(math.ceil(3 * sigma_amostras)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_amostras) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(x, r, mode="edge"), k, mode="valid")


def _teto_vel(x: np.ndarray, passo: float, lo: np.ndarray | None = None, hi: np.ndarray | None = None) -> np.ndarray:
    """Teto de velocidade nos dois sentidos (média do limite para frente e para trás): a câmera começa a andar um pouco antes
    e termina um pouco depois, centrada no movimento, sem atraso. A média de duas curvas com o mesmo teto respeita o teto.

    `lo`/`hi` (revisão 2): faixa por amostra de que cada passada não sai (o rosto ± `prende`). Presa DENTRO de cada passada,
    a de ida não fica para trás do rosto rápido e a de volta não sai segundos antes dele (sem a faixa, quem cruzava o quadro
    deixava a câmera 0,2 janela adiantada por mais de 1 s antes de andar). Aí o teto cede ao rosto: rosto rápido, câmera rápida."""
    if len(x) < 2:
        return x.copy()
    lo = np.full(len(x), -np.inf) if lo is None else lo
    hi = np.full(len(x), np.inf) if hi is None else hi
    f, b = np.clip(x, lo, hi), np.clip(x, lo, hi)
    for i in range(1, len(x)):
        f[i] = min(max(f[i - 1] + np.clip(x[i] - f[i - 1], -passo, passo), lo[i]), hi[i])
    for i in range(len(x) - 2, -1, -1):
        b[i] = min(max(b[i + 1] + np.clip(x[i] - b[i + 1], -passo, passo), lo[i]), hi[i])
    return (f + b) / 2


def _zona_morta(x: np.ndarray, zona: float) -> np.ndarray:
    """Alvo da câmera: parado enquanto o assunto fica dentro da zona; quando sai, a câmera recentra nele."""
    if not len(x):
        return x.copy()
    c = float(np.median(x[: max(1, min(len(x), 4))]))
    out = np.empty_like(x)
    for i, v in enumerate(x):
        if abs(v - c) > zona:
            c = float(v)
        out[i] = c
    return out


def caminho(alvo: np.ndarray, janela_w: float, hz: float, zona: float = ZONA_MORTA, sigma_s: float = SIGMA_S,
            vel_max: float = VEL_MAX, prende: float | None = PRENDE) -> np.ndarray:
    """Alvo bruto (cx por amostra, fração da fonte) -> caminho da câmera: preso na fonte, zona morta, teto de velocidade,
    preso no assunto e suavização. A suavização vem por último e sozinha não passa do teto (pesos positivos).

    `prende` (revisão 2, 03/12): o teto de velocidade ida e volta sai antes e chega atrasado; com a pessoa atravessando o
    quadro a 0,25 da fonte por segundo a janela ficava a 0,69 janela do rosto (fora do quadro). Aqui o rosto manda: cada
    passada do teto fica a no máximo `prende` janela dele (rosto rápido = câmera rápida) e, depois da suavização, uma trava
    dura de PRENDE_MAX. Medido com rosto falso cruzando 0,7 da fonte: a 0,25/0,40/0,60 por segundo a maior distância ficou
    em 0,17/0,21/0,30 janela (era 0,47/0,70/0,87). Assunto (ruidoso) não usa (None)."""
    lo, hi = janela_w / 2, 1 - janela_w / 2
    if hi < lo:
        return np.full_like(np.asarray(alvo, float), 0.5)
    alvo = np.clip(alvo, lo, hi)
    x = _zona_morta(alvo, zona * janela_w)
    if prende is None:
        x = _teto_vel(x, vel_max * janela_w / hz)
    else:
        x = _teto_vel(x, vel_max * janela_w / hz, alvo - prende * janela_w, alvo + prende * janela_w)
    x = _gauss(x, sigma_s * hz)
    if prende is not None:
        x = np.clip(x, alvo - PRENDE_MAX * janela_w, alvo + PRENDE_MAX * janela_w)
    return np.clip(x, lo, hi)


def _tem_dica(t0: float, t1: float, dicas: list | None) -> bool:
    """Alguma troca que a análise viu ({s, de}) cai entre t0 e t1?"""
    for c in dicas or []:
        s, de = float(c["s"]), float(c.get("de", c["s"]))
        if t1 > de - 1e-3 and t0 < s + 1e-3:
            return True
    return False


def _cortes(amostras: list, dicas: list) -> list[int]:
    """Índices i em que começa uma cena nova (amostra i-1 -> i). `dicas`: trocas da análise ({s, de}) baixam o limiar."""
    out = []
    for i in range(1, len(amostras)):
        d = amostras[i].get("dist")
        if d is None:
            continue
        lim = CORTE_HIST * CORTE_HIST_DICA if _tem_dica(amostras[i - 1]["t"], amostras[i]["t"], dicas) else CORTE_HIST
        if d >= lim:
            out.append(i)
    # dois "cortes" colados (flash, quadro preto de 1 amostra) contam como um
    return [c for k, c in enumerate(out) if k == 0 or c - out[k - 1] > 1]


def _trilhas(amostras: list, aspecto: float, hz: float) -> list[dict]:
    """Liga os rostos de amostras vizinhas pela distância do centro (com a escala do rosto como porteira)."""
    trilhas: list[dict] = []
    buraco = max(1, int(round(BURACO_MAX_S * hz)))
    for i, a in enumerate(amostras):
        usadas = set()
        for r in sorted(a.get("rostos") or [], key=lambda r: -r[2] * r[3]):
            x, y, w, h = r[:4]
            if w < ROSTO_MIN:
                continue
            conf = float(r[4]) if len(r) > 4 else 1.0
            cx, cy = x + w / 2, y + h / 2
            melhor, dmin = None, None
            for k, t in enumerate(trilhas):
                if k in usadas or not (0 < i - t["ult"] <= buraco):
                    continue
                d = math.hypot(cx - t["x"], (cy - t["y"]) / max(1e-6, aspecto))
                if d <= max(1.5 * max(w, t["w"]), 0.08) and (dmin is None or d < dmin):
                    melhor, dmin = k, d
            if melhor is None:
                trilhas.append({"pts": {}, "ult": i, "x": cx, "y": cy, "w": w})
                melhor = len(trilhas) - 1
            t = trilhas[melhor]
            t["pts"][i] = (cx, cy, w * h * conf)
            t.update(ult=i, x=cx, y=cy, w=w)
            usadas.add(melhor)
    return trilhas


def trajeto(amostras: list, *, janela_w: float, cx0: float = 0.5, cy0: float = 0.45, aspecto: float = 16 / 9,
            dicas: list | None = None, hz: float = HZ, eixo: str = "x", janela_h: float = 1.0) -> tuple[list, dict]:
    """Função pura. `amostras` = [{t, rostos: [[x, y, w, h, conf]], dist (histograma contra a anterior), mov (cx do que se
    mexe ou None)}] em ordem de tempo; `janela_w` = largura da janela no menor zoom do plano (fração da fonte); (cx0, cy0) = o
    centro que o resolvedor deu (a queda sem rosto nem assunto, e o desempate entre rostos); `aspecto` = largura/altura da fonte.
    15/12: `eixo="y"` (fonte mais alta que a saída) anda na vertical, em alturas de janela (`janela_h`); sem rosto fica no
    centro que o resolvedor deu (o "assunto" é só horizontal).

    Devolve (trajeto [[s, cx, cy]], relatório {cenas: [{de, ate, segue}], cortes, amostras, com_rosto})."""
    if eixo == "y":
        return _trajeto_y(amostras, janela_w=janela_w, janela_h=janela_h, cx0=cx0, cy0=cy0, aspecto=aspecto, dicas=dicas, hz=hz)
    if not amostras:
        return [], {"cenas": [], "cortes": 0, "amostras": 0, "com_rosto": 0}
    cortes = _cortes(amostras, dicas or [])
    lim = [0, *cortes, len(amostras)]
    pts: list = []
    cenas = []
    for a, b in zip(lim, lim[1:]):
        seg = amostras[a:b]
        n = len(seg)
        trs = _trilhas(seg, aspecto, hz)
        segue, xs, cy = "centro", None, cy0
        if trs:
            def nota(t):
                mx = float(np.mean([p[0] for p in t["pts"].values()]))
                return sum(p[2] for p in t["pts"].values()) * (1 + 0.5 * max(0.0, 1 - abs(mx - cx0) / 0.25))
            t = max(trs, key=nota)
            if len(t["pts"]) >= min(3, n) and len(t["pts"]) >= COBERTURA_MIN * n:
                xs = _preenche([t["pts"][i][0] if i in t["pts"] else None for i in range(n)])
                cy = float(np.median([p[1] for p in t["pts"].values()]))
                segue = "rosto"
        if xs is None:
            mov = [s.get("mov") for s in seg]
            if sum(m is not None for m in mov) >= max(2, 0.5 * n):
                xs, segue = _preenche(mov), "assunto"
        if xs is None:
            cx = float(np.clip(cx0, janela_w / 2, 1 - janela_w / 2)) if janela_w < 1 else 0.5
            cam = np.full(n, cx)
        elif segue == "rosto":
            cam = caminho(xs, janela_w, hz)
        else:
            cam = caminho(xs, janela_w, hz, zona=ZONA_MORTA_ASSUNTO, sigma_s=SIGMA_ASSUNTO_S, prende=None)
        cy = round(float(np.clip(cy, 0.0, 1.0)), 4)
        for s, c in zip(seg, cam):
            pts.append([round(float(s["t"]), 4), round(float(c), 4), cy])
        if a > 0:                                           # corte seco: o último ponto da cena anterior se repete no meio
            ta, tb = amostras[a - 1]["t"], amostras[a]["t"]
            meio = round((ta + tb) / 2, 4)
            k = len(pts) - n                                # índice do 1o ponto desta cena
            ant = pts[k - 1]
            pts[k:k] = [[meio, ant[1], ant[2]], [meio, pts[k][1], pts[k][2]]]
        cenas.append({"de": round(float(seg[0]["t"]), 3), "ate": round(float(seg[-1]["t"]), 3), "segue": segue})
    com = sum(1 for a in amostras if a.get("rostos"))
    return pts, {"cenas": cenas, "cortes": len(cortes), "amostras": len(amostras), "com_rosto": com}


def _trajeto_y(amostras: list, *, janela_w: float, janela_h: float, cx0: float, cy0: float, aspecto: float,
               dicas: list | None, hz: float) -> tuple[list, dict]:
    """15/12: o `trajeto` no eixo vertical. Mesma escolha de trilha e mesmos cortes; o caminho (zona morta, teto, preso no
    rosto, suavização) roda sobre o y do rosto + ROSTO_ACIMA janela. O x fica no x mediano do rosto da cena (na fonte do
    celular para 4:5 a janela já tem a largura toda e o x nem anda)."""
    if not amostras:
        return [], {"cenas": [], "cortes": 0, "amostras": 0, "com_rosto": 0, "eixo": "y"}
    cortes = _cortes(amostras, dicas or [])
    lim = [0, *cortes, len(amostras)]
    pts: list = []
    cenas = []
    for a, b in zip(lim, lim[1:]):
        seg = amostras[a:b]
        n = len(seg)
        trs = _trilhas(seg, aspecto, hz)
        segue, ys, cx = "centro", None, cx0
        if trs:
            def nota(t):
                my = float(np.mean([p[1] for p in t["pts"].values()]))
                return sum(p[2] for p in t["pts"].values()) * (1 + 0.5 * max(0.0, 1 - abs(my - cy0) / 0.25))
            t = max(trs, key=nota)
            if len(t["pts"]) >= min(3, n) and len(t["pts"]) >= COBERTURA_MIN * n:
                ys = _preenche([t["pts"][i][1] + ROSTO_ACIMA * janela_h if i in t["pts"] else None for i in range(n)])
                cx = float(np.median([p[0] for p in t["pts"].values()]))
                segue = "rosto"
        if ys is None:
            cy = float(np.clip(cy0, janela_h / 2, 1 - janela_h / 2)) if janela_h < 1 else 0.5
            cam = np.full(n, cy)
        else:
            cam = caminho(ys, janela_h, hz)
        cx = round(float(np.clip(cx, janela_w / 2, 1 - janela_w / 2)) if janela_w < 1 else 0.5, 4)
        for s, c in zip(seg, cam):
            pts.append([round(float(s["t"]), 4), cx, round(float(c), 4)])
        if a > 0:                                           # corte seco, como no eixo x
            ta, tb = amostras[a - 1]["t"], amostras[a]["t"]
            meio = round((ta + tb) / 2, 4)
            k = len(pts) - n
            ant = pts[k - 1]
            pts[k:k] = [[meio, ant[1], ant[2]], [meio, pts[k][1], pts[k][2]]]
        cenas.append({"de": round(float(seg[0]["t"]), 3), "ate": round(float(seg[-1]["t"]), 3), "segue": segue})
    com = sum(1 for a in amostras if a.get("rostos"))
    return pts, {"cenas": cenas, "cortes": len(cortes), "amostras": len(amostras), "com_rosto": com, "eixo": "y"}


def posicoes(traj: list, ts) -> tuple[np.ndarray, np.ndarray]:
    """Função pura: (cx, cy) da janela em cada tempo `ts` (tempo do clipe). Linear entre pontos; no ponto repetido (corte) vale
    o de depois; fora do trajeto, segura a ponta."""
    ts = np.asarray(ts, float)
    if not traj:
        return np.full(len(ts), 0.5), np.full(len(ts), 0.45)
    s = np.array([p[0] for p in traj], float)
    cx = np.array([p[1] for p in traj], float)
    cy = np.array([p[2] for p in traj], float)
    j = np.clip(np.searchsorted(s, ts, side="right"), 1, len(s) - 1) if len(s) > 1 else np.zeros(len(ts), int)
    if len(s) == 1:
        return np.full(len(ts), cx[0]), np.full(len(ts), cy[0])
    a, b = j - 1, j
    den = s[b] - s[a]
    u = np.where(den > 1e-9, (ts - s[a]) / np.where(den > 1e-9, den, 1.0), 1.0)
    u = np.clip(u, 0.0, 1.0)
    return cx[a] + (cx[b] - cx[a]) * u, cy[a] + (cy[b] - cy[a]) * u


def cortes_do_trajeto(traj: list) -> list[dict]:
    """Os cortes secos do trajeto: {s, ta, tb, antes: (cx, cy), depois: (cx, cy)}. (ta, tb] = entre as amostras vizinhas,
    onde o render procura o quadro exato."""
    out = []
    for i in range(len(traj) - 1):
        if abs(traj[i + 1][0] - traj[i][0]) < 1e-9:
            s = traj[i][0]
            ta = traj[i - 1][0] if i > 0 else s - 0.5 / HZ
            tb = traj[i + 2][0] if i + 2 < len(traj) else s + 0.5 / HZ
            out.append({"s": s, "ta": ta, "tb": tb, "antes": tuple(traj[i][1:3]), "depois": tuple(traj[i + 1][1:3])})
    return out


def refinar(cxs: np.ndarray, cys: np.ndarray, ts, traj: list, dist, limiar: float = CORTE_HIST * 0.8,
            dicas: list | None = None) -> list[dict]:
    """O corte seco no quadro exato: entre as amostras vizinhas (ta, tb], o par de quadros do plano com maior `dist(k)`
    (histograma do quadro k-1 contra k). Passou do limiar: antes dele a janela da cena anterior, dele em diante a da nova.
    Não achou: fica no meio entre as amostras (erro de no máximo meia amostra). Altera cxs/cys no lugar.

    `dicas` (as mesmas trocas da análise que o `trajeto` usou): no corte que só foi visto pela dica (distância entre 0,21 e
    0,28), o limiar cai na mesma proporção do `_cortes`; antes ele não achava o quadro e até 2 quadros da cena nova saíam com
    a janela da anterior (revisão 2)."""
    ts = np.asarray(ts, float)
    rel = []
    for c in cortes_do_trajeto(traj):
        ks = [k for k in range(len(ts)) if c["ta"] < ts[k] <= c["tb"] + 1e-6]
        cands = [k for k in ks if k > 0 and ts[k - 1] < ts[k]]
        notas = {k: dist(k) for k in cands}
        if not notas:
            continue
        kc = max(notas, key=notas.get)
        lim = limiar * CORTE_HIST_DICA if _tem_dica(c["ta"], c["tb"], dicas) else limiar
        if notas[kc] < lim:
            rel.append({"s": c["s"], "quadro": None, "dist": round(float(notas[kc]), 3)})
            continue
        for k in ks:
            cxs[k], cys[k] = c["antes"] if k < kc else c["depois"]
        rel.append({"s": c["s"], "quadro": int(kc), "dist": round(float(notas[kc]), 3)})
    return rel


def salto_max(cxs, janela_w: float) -> float:
    """Maior deslocamento da janela entre quadros vizinhos, em fração da largura da janela (relatório e teste)."""
    cxs = np.asarray(cxs, float)
    return float(np.max(np.abs(np.diff(cxs))) / max(1e-9, janela_w)) if len(cxs) > 1 else 0.0


# ---------------------------------------------------------------- amostrar (ffmpeg + YuNet)
def movimento(cv2, ant: np.ndarray, atual: np.ndarray) -> float | None:
    """Centro horizontal (fração) do que se mexe entre duas amostras em cinza reduzido, DEPOIS de tirar o movimento da câmera
    (deslocamento global por correlação de fase): na mão, a câmera que anda fazia o fundo inteiro "se mexer" e o assunto virava
    ruído (medido no K4 real: centro pulando 0,3 a 0,5 da largura). Sem assunto claro (pouco, ou tudo se mexe): None."""
    a, b = ant.astype(np.float32), atual.astype(np.float32)
    (dx, dy), _ = cv2.phaseCorrelate(a, b)
    h, w = b.shape
    if abs(dx) > 0.25 * w or abs(dy) > 0.25 * h:
        return None
    alinhado = cv2.warpAffine(a, np.float32([[1, 0, dx], [0, 1, dy]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    m = int(math.ceil(max(abs(dx), abs(dy)))) + 2                 # a borda que entrou com o deslocamento não conta
    dif = np.abs(b - alinhado)[m:h - m, m:w - m] > 24
    dif = cv2.morphologyEx(dif.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    f = float(dif.mean()) if dif.size else 0.0
    if not 0.004 < f < 0.30:
        return None
    return round((float(np.nonzero(dif)[1].mean()) + m) / w, 4)

def _cache_amostras(pasta: pathlib.Path | None, chave: str):
    if pasta is None:
        return None, None
    arq = pasta / f"{chave}.json"
    try:
        return arq, json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return arq, None


def amostrar(arq: str, m, *, n0: int, s_ini: float, dur: float, giro: int, modelo: str, nice: int = 5,
             pasta_cache: pathlib.Path | None = None) -> list[dict]:
    """Lê a fonte do quadro `n0` (tempo do clipe `s_ini`) por `dur` segundos a HZ amostras/s e devolve as amostras de
    `trajeto`. Fica em cache (pasta_cache/<chave>.json): o render de outra versão do mesmo plano não decodifica o 4K de novo."""
    import cv2

    from motor.etapas.montagem.comum import hash_obj
    from motor.etapas.montagem.planos import entrada_vf, histograma_cena, ler
    from motor.provedores.visao_local import DetectorRostos
    st = os.stat(arq)
    n = max(1, int(math.ceil(dur * HZ)) + 1)
    chave = hash_obj(ALGO, "amostras", arq, st.st_size, int(st.st_mtime), int(n0), round(s_ini, 4), n, int(giro or 0), HZ,
                     LARGURA_MAX, os.path.basename(modelo))
    cache_arq, salvo = _cache_amostras(pasta_cache, chave)
    if isinstance(salvo, list):
        return salvo
    w = int(min(m.w, LARGURA_MAX)) // 2 * 2
    h = max(2, int(round(w * m.h / m.w)) // 2 * 2)
    vf = f"fps={HZ:g}:round=near,scale={w}:{h}:flags=area:{entrada_vf(m)}"
    if giro:
        vf = {90: "transpose=1", 270: "transpose=2", 180: "hflip,vflip"}[giro] + "," + vf
    det = DetectorRostos(None, modelo=modelo)
    if det.yunet is None:
        raise RuntimeError("YuNet não carregou")
    out, hist_ant, cinza_ant = [], None, None
    for j, fr in enumerate(ler(arq, m, n0, n, vf, w, h, 3, rapido=True, nice=nice)):
        hist = histograma_cena(cv2, fr)
        g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(fr, (160, max(2, int(160 * h / w))), interpolation=cv2.INTER_AREA),
                                          cv2.COLOR_BGR2GRAY), (5, 5), 0)
        mov = None
        dist = None
        if hist_ant is not None:
            dist = round(float(cv2.compareHist(hist_ant, hist, cv2.HISTCMP_BHATTACHARYYA)), 4)
            mov = movimento(cv2, cinza_ant, g) if dist < CORTE_HIST else None
        out.append({"t": round(s_ini + j / HZ, 4), "rostos": det.detectar(fr), "dist": dist, "mov": mov})
        hist_ant, cinza_ant = hist, g
    if cache_arq is not None and out:
        try:
            cache_arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_arq.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(out), encoding="utf-8")
            os.replace(tmp, cache_arq)
        except OSError:
            pass
    return out


def para_plano(p: dict, arq: str, m, ts: np.ndarray, offset: float, fmt: dict, kf: list, nice: int = 5,
               pasta_cache: pathlib.Path | None = None) -> tuple[list, dict]:
    """Trajetória do plano `p` (fonte `arq` com meta `m` já girada; `ts` = tempo do clipe de cada quadro do filme). Devolve
    (trajeto, relatório). Qualquer falha sobe: quem chama segura e fica com o enquadre fixo."""
    t0 = time.time()
    s_ini = max(0.0, float(np.min(ts)) - FOLGA_S)
    s_fim = float(np.max(ts)) + FOLGA_S
    inicio = offset + m.start
    n0 = max(0, int(math.floor((s_ini - inicio) * m.fps)))
    s_ini = inicio + n0 / m.fps                              # o tempo do clipe do 1o quadro lido
    am = amostrar(arq, m, n0=n0, s_ini=s_ini, dur=max(0.0, s_fim - s_ini), giro=int(p.get("giro") or 0), modelo=p["_rostos"],
                  nice=nice, pasta_cache=pasta_cache)
    zmin = min(k[1] for k in kf)
    jw = largura_janela(m.w, m.h, fmt, zmin)
    jh = altura_janela(m.w, m.h, fmt, zmin)
    ex = "y" if alta(m.w, m.h, fmt) else "x"               # 15/12: fonte alta (9:16 -> 4:5...) anda na vertical
    traj, rel = trajeto(am, janela_w=jw, cx0=float(kf[0][2]), cy0=float(kf[0][3]), aspecto=m.w / m.h,
                        dicas=p.get("cor_cenas"), eixo=ex, janela_h=jh)
    rel.update(algo=ALGO_Y if ex == "y" else ALGO, ms=round((time.time() - t0) * 1000), janela=round(jh if ex == "y" else jw, 4))
    return traj, rel


def limpar(pasta: pathlib.Path, manter: int = 2000) -> int:
    """O cache de amostras é pequeno (KB por plano), mas não cresce sem fim: ficam os `manter` mais recentes."""
    try:
        arqs = sorted(pasta.glob("*.json"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return 0
    sai = arqs[:max(0, len(arqs) - manter)]
    for a in sai:
        a.unlink(missing_ok=True)
    return len(sai)
