"""Efeitos-assinatura (onda 11, frente A1): o "pulo do gato" da direção vira imagem de verdade.

Três efeitos que a direção pede por bloco (`blocos[].efeitos`) e a montagem executa:

  janela_tela   uma região do quadro (janela, monitor, parede clara) vira TELA com outro plano dentro. A região é um
                quadrilátero (dado pela direção ou achado sozinho: a maior área clara de quatro lados), rastreado ao longo do
                plano por fluxo óptico (Lucas-Kanade) e homografia (RANSAC); câmera parada (o caso comum) = quadrilátero fixo,
                sem tremor. A pessoa na frente da janela continua na frente (máscara de pessoa, quando o modelo existe).
  texto_objeto  palavras que SAEM de um ponto do quadro (o microfone: o que é dito vira título) ou ENTRAM nele (a concha do
                fone: o que é ouvido some lá dentro), com caminho curvo, escala e um pulso de luz no ponto. O ponto é rastreado
                (vizinhança de pontos LK, mediana); a âncora vem do rosto (YuNet: orelha esquerda/direita, boca) ou da direção.
  texto_atras   título atrás da pessoa: a camada do kit com `atras: true` (o recorte da onda 6). Não passa por aqui: o
                resolvedor põe a camada em `motion[]` e a composição já sabe escolher altura e escala legíveis.

  a piada       (23/12) o texto_objeto que o resolvedor marca em `origem.piada`: a resposta sai da boca e bate na tela em letra
                gigante, palavra a palavra na hora em que é dita, fora do rosto medido, treme de riso e solta a figura de humor
                (coração, moeda, traço de impacto). Um por filme; sem a marca, o texto_objeto é desenhado como sempre.

Contrato no EDL: `efeitos[]` (packages/schemas/edl.schema.json). Tudo aqui é função pura sobre quadros BGR (testável com
material sintético), mais a classe `Efeitos`, que a composição (comp.py) chama quadro a quadro. Efeito que não dá para fazer
(região não achada, plano sem arquivo) NUNCA derruba o filme: o quadro sai como gravado e o motivo fica no relatório
(`composicao.efeitos[]`), para a conferência "pedido atendido" julgar.
"""
from __future__ import annotations

import math
import os
import pathlib

import numpy as np

TIPOS = ("janela_tela", "texto_objeto")
ANCORAS = ("orelha_esq", "orelha_dir", "orelha", "boca", "ponto")
SENTIDOS = ("sai", "entra")
SUFIXO_JANELA = "~janela"
VERSAO = "ef1"

# rastreio
ESCALA_RASTREIO = 0.33        # o fluxo óptico roda num quadro a 1/3 (1080x1920 -> 360x640): rápido e estável
PARADO_PX = 0.12              # mediana do deslocamento abaixo disto (px no quadro reduzido) = câmera parada: nada anda
SIGMA_SUAVE = 1.5             # suavização gaussiana (quadros) do caminho rastreado: sem tremor de rastreio
MIN_PONTOS = 6
# janela automática
AREA_MIN, AREA_MAX = 0.03, 0.55   # fração do quadro
SAT_MIN = 90                      # saturação (0..255) a partir da qual a cor conta como "cor forte" (janela azul, tela acesa)
MATIZ_TOL = 10                    # meia largura (unidades de matiz do OpenCV, 0..180) de uma cor uniforme
MARGEM_TELA = 0.04                # a tela achada sozinha cresce isto (fração) a partir do centro: cobre a fresta do caixilho
REDETECTA_A_CADA = 3              # quadros entre uma nova detecção da janela e outra (correção do rastreio)
REDETECTA_IOU = 0.45              # a detecção só corrige quando concorda com o rastreio
REDETECTA_PUXA = 0.35             # fração do caminho até a detecção a cada correção (sem pulo)
ANG_BORDA = 25                    # graus: a borda reta que ajusta um lado da janela pode girar até isto (o lado achado pela cor
                                  # sai torto quando um canto está coberto)
# fallback das âncoras sem detector de rosto (fração do quadro 9:16 com a pessoa no centro)
ANCORA_PADRAO = {"orelha_esq": (0.36, 0.33), "orelha_dir": (0.64, 0.33), "orelha": (0.64, 0.33), "boca": (0.5, 0.47)}
DESTINO_PADRAO = {"sai": (0.5, 0.22), "entra": (0.5, 0.16)}


def _cv2():
    import cv2
    return cv2


def id_janela(eid: str) -> str:
    """Id do clipe que passa DENTRO da janela (renderizado como um plano comum pelo planos.py)."""
    return f"{eid}{SUFIXO_JANELA}"


CHAVES_CONTEUDO = ("fonte", "s0", "vel", "rampa", "enquadre", "estab", "cor", "balanco", "cor_cenas", "desfocar")


def plano_da_janela(e: dict) -> dict | None:
    """O conteúdo de uma janela_tela vira um plano comum (mesma cor, estabilização e cache dos planos), do tamanho do efeito
    no filme (de..ate). None para outro tipo ou sem conteúdo."""
    if not isinstance(e, dict) or e.get("tipo") != "janela_tela":
        return None
    c = e.get("conteudo")
    if not isinstance(c, dict) or not c.get("fonte"):
        return None
    q = {k: c[k] for k in CHAVES_CONTEUDO if k in c}
    q.setdefault("vel", 1.0)
    q.setdefault("s0", 0.0)
    return {**q, "id": id_janela(e["id"]), "t0": float(e["de"]), "t1": float(e["ate"])}


EFEITO_MIN_S = 0.5


def caber_no_filme(edl: dict) -> list[str]:
    """17/12 (prova 5, p_8edfdec0d1 v2): o conserto encurtou o filme (69,83 s) e o efeito ef_B08_0 ficou em 69,24..73,09: a
    montagem recusava o EDL inteiro ("fora do filme") e o projeto parava em erro. O efeito passa a CABER no filme antes de
    validar: o fim vira a duração; o que ficar com menos de EFEITO_MIN_S (ou começar depois do fim) sai. NO LUGAR. -> notas."""
    dur = float(edl.get("duracao") or 0)
    if dur <= 0 or not edl.get("efeitos"):
        return []
    notas, fica = [], []
    for e in edl.get("efeitos") or []:
        de, ate = max(0.0, float(e["de"])), min(float(e["ate"]), dur)
        if ate - de < EFEITO_MIN_S:
            notas.append(f"efeito {e.get('id')} saiu: ficava fora do filme depois do conserto ({float(e['de']):.2f}..{float(e['ate']):.2f} s, filme de {dur:.2f} s)")
            continue
        if (de, ate) != (float(e["de"]), float(e["ate"])):
            notas.append(f"efeito {e.get('id')} ajustado ao fim do filme ({de:.2f}..{ate:.2f} s)")
            e["de"], e["ate"] = round(de, 4), round(ate, 4)
        fica.append(e)
    edl["efeitos"] = fica
    return notas


def problemas(edl: dict) -> list[str]:
    """O que quebraria calado na composição: efeito fora do filme ou conteúdo com fonte que não está em `fontes`. Plano
    anfitrião que sumiu ou ficou mais curto (um conserto mexeu nos planos) NÃO é erro: a composição usa o plano que está no
    começo do efeito e corta o efeito no fim dele."""
    out = []
    planos = {p["id"]: p for p in edl.get("planos") or []}
    fontes = edl.get("fontes") or {}
    dur = float(edl.get("duracao") or 0)
    ids = set()
    for e in edl.get("efeitos") or []:
        eid = e.get("id")
        if eid in ids:
            out.append(f"efeito {eid}: id repetido")
        ids.add(eid)
        if not (0 <= float(e["de"]) < float(e["ate"]) <= dur + 1e-6):
            out.append(f"efeito {eid}: janela {e['de']}..{e['ate']} fora do filme (0..{dur:g})")
        if e.get("tipo") == "janela_tela":
            c = e.get("conteudo") or {}
            if c.get("fonte") and c["fonte"] not in fontes:
                out.append(f"efeito {eid}: conteúdo usa a fonte '{c['fonte']}' que não está em fontes")
    return out


# ---------------------------------------------------------------- geometria
def ordenar_quad(pts) -> np.ndarray:
    """4 pontos em qualquer ordem -> (sup-esq, sup-dir, inf-dir, inf-esq), float32 (4, 2)."""
    p = np.asarray(pts, np.float32).reshape(4, 2)
    s, d = p.sum(1), np.diff(p, axis=1).ravel()
    return np.array([p[np.argmin(s)], p[np.argmin(d)], p[np.argmax(s)], p[np.argmax(d)]], np.float32)


def quad_px(quad_norm, W: int, H: int) -> np.ndarray:
    return ordenar_quad(np.asarray(quad_norm, np.float32).reshape(4, 2) * np.array([W, H], np.float32))


def area_quad(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def quad_valido(q: np.ndarray, W: int, H: int) -> bool:
    """Convexo, com área de pelo menos 1% do quadro e sem canto absurdo (até meio quadro para fora)."""
    if q is None or not np.all(np.isfinite(q)):
        return False
    if area_quad(q) < 0.01 * W * H:
        return False
    if np.any(q[:, 0] < -0.5 * W) or np.any(q[:, 0] > 1.5 * W) or np.any(q[:, 1] < -0.5 * H) or np.any(q[:, 1] > 1.5 * H):
        return False
    cv2 = _cv2()
    return bool(cv2.isContourConvex(q.reshape(-1, 1, 2).astype(np.float32)))


def _mascaras_candidatas(peq: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """Máscaras (nome, uint8 0/255) das regiões de cor UNIFORME que podem ser janela/tela no quadro reduzido: a parte clara
    (luz de fora, parede clara, monitor branco) e, para cada matiz forte do quadro, a parte saturada daquela cor (céu azul
    pela janela, tela acesa colorida, vidro filmado). 18/12: a janela do filme 1 é um retângulo AZUL saturado (não é clara):
    o detector só de claridade não a achava."""
    cv2 = _cv2()
    lum = cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lim = max(float(np.percentile(lum, 82)), float(lum.mean() + 0.6 * lum.std()), 120.0)
    out = [("clara", (lum >= lim).astype(np.uint8) * 255)]
    hsv = cv2.cvtColor(peq, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0].astype(np.int32), hsv[..., 1], hsv[..., 2]
    sat = (s >= SAT_MIN) & (v >= 50)
    tot = float(peq.shape[0] * peq.shape[1])
    if sat.sum() < AREA_MIN * tot:
        return out
    hist = np.bincount(h[sat].ravel(), minlength=180).astype(np.float64)
    hist = np.convolve(np.concatenate([hist[-6:], hist, hist[:6]]), np.ones(7) / 7, "same")[6:-6]   # matiz é circular
    usados: list[int] = []
    for _ in range(3):                                   # até 3 cores fortes (a maior primeiro)
        pico = int(np.argmax(hist))
        if hist[pico] * 7 < AREA_MIN * tot * 0.5:
            break
        dist = np.minimum(np.abs(h - pico), 180 - np.abs(h - pico))
        out.append((f"cor_h{pico}", (sat & (dist <= MATIZ_TOL)).astype(np.uint8) * 255))
        usados.append(pico)
        for d in range(-MATIZ_TOL * 2, MATIZ_TOL * 2 + 1):
            hist[(pico + d) % 180] = 0
    return out


def _ajustar_por_bordas(cinza: np.ndarray, q: np.ndarray) -> tuple[np.ndarray, int]:
    """Tenta com bordas fortes e com bordas fracas (fundo fora de foco) e fica com a que pôs mais lados numa borda reta
    (empate: a de bordas fortes)."""
    a = _ajustar_por_bordas_lim(cinza, q, 40, 120)
    b = _ajustar_por_bordas_lim(cinza, q, 15, 45)
    return b if b[1] > a[1] else a


def _ajustar_por_bordas_lim(cinza: np.ndarray, q: np.ndarray, lo: int, hi: int) -> tuple[np.ndarray, int]:
    """Cada lado do quadrilátero achado pela COR vai para a borda reta de verdade mais próxima (segmento de Hough paralelo,
    perto e cobrindo boa parte do lado): a cor da janela tem buracos (um objeto escuro do lado de fora do vidro, um título
    por cima, a cabeça da pessoa), mas a borda do vidro/caixilho é uma reta inteira. Lado sem borda boa fica como estava.
    Devolve (quad, quantos lados foram ajustados)."""
    cv2 = _cv2()
    bordas = cv2.Canny(cv2.GaussianBlur(cinza, (3, 3), 0), lo, hi)
    lados = [float(np.linalg.norm(q[(i + 1) % 4] - q[i])) for i in range(4)]
    seg = cv2.HoughLinesP(bordas, 1, np.pi / 180, 18, minLineLength=max(8, int(0.2 * min(lados))), maxLineGap=4)
    if seg is None:
        return q, 0
    seg = seg.reshape(-1, 4).astype(np.float64)
    centro = q.mean(0).astype(np.float64)
    retas, ajust = [], 0
    for i in range(4):
        p0, p1 = q[i].astype(np.float64), q[(i + 1) % 4].astype(np.float64)
        d = p1 - p0
        L = float(np.linalg.norm(d)) or 1.0
        u = d / L
        n = np.array([-u[1], u[0]])
        if np.dot(centro - p0, n) > 0:
            n = -n                                       # normal para FORA da janela
        prof = min(lados[(i + 1) % 4], lados[(i + 3) % 4])   # a "altura" da janela vista deste lado
        melhor, nota_m = None, 0.0
        for x1, y1, x2, y2 in seg:
            a, b = np.array([x1, y1]), np.array([x2, y2])
            v = b - a
            lv = float(np.linalg.norm(v)) or 1.0
            if abs(float(np.dot(v / lv, u))) < math.cos(math.radians(ANG_BORDA)):
                continue
            dist = float(np.dot((a + b) / 2 - p0, n))      # + = para fora
            if not (-0.18 * prof <= dist <= 0.3 * prof):
                continue
            t = sorted([float(np.dot(a - p0, u)), float(np.dot(b - p0, u))])
            cobre = max(0.0, min(t[1], L) - max(t[0], 0.0))
            if cobre < 0.3 * L:
                continue
            nota = cobre / (1.0 + abs(dist) / max(2.0, 0.04 * prof))
            if nota > nota_m:
                melhor, nota_m = (a, v / lv), nota
        if melhor is None:
            retas.append((p0, u))
        else:
            retas.append(melhor)
            ajust += 1
    if not ajust:
        return q, 0
    novos = []
    for j in range(4):
        (a, da), (b, db) = retas[j - 1], retas[j]          # canto j = encontro do lado j-1 com o lado j
        M = np.array([da, -db]).T
        if abs(np.linalg.det(M)) < 1e-6:
            return q, 0
        t = np.linalg.solve(M, b - a)
        novos.append(a + t[0] * da)
    r = ordenar_quad(np.array(novos, np.float32))
    if not cv2.isContourConvex(r.reshape(-1, 1, 2)) or not (0.85 <= area_quad(r) / max(1.0, area_quad(q)) <= 1.45):
        return q, 0
    if float(np.max(np.linalg.norm(r - q, axis=1))) > 0.35 * max(lados):
        return q, 0
    return r, ajust


def _avaliar_regiao(c, peq_lab: np.ndarray, shape) -> tuple[float, np.ndarray | None, dict]:
    """Nota de um contorno como janela: área no intervalo, quadrilátero que ele enche (retangularidade), bordas RETAS (os
    pontos do contorno sem o entalhe da pessoa caem nos lados do quadrilátero), cor uniforme por dentro e lugar de FUNDO
    (não encosta em dois lados do quadro, como teto/chão/camiseta; não nasce no pé do quadro). 0 = não é janela."""
    cv2 = _cv2()
    hh, ww = shape
    tot = float(hh * ww)
    a = cv2.contourArea(c)
    if not (AREA_MIN * tot <= a <= AREA_MAX * tot):
        return 0.0, None, {}
    casco = cv2.convexHull(c)
    per = cv2.arcLength(casco, True)
    aprox = cv2.approxPolyDP(casco, 0.04 * per, True)
    q = aprox.reshape(4, 2).astype(np.float32) if len(aprox) == 4 else cv2.boxPoints(cv2.minAreaRect(casco)).astype(np.float32)
    q = ordenar_quad(q)
    aq = area_quad(q)
    retang = a / max(1.0, aq)
    if retang < 0.6 or not cv2.isContourConvex(q.reshape(-1, 1, 2)):
        return 0.0, None, {}
    # bordas retas: fração dos pontos do contorno a menos de 2,5% da diagonal de um lado do quadrilátero
    pts = c.reshape(-1, 2).astype(np.float32)
    tol = 0.025 * math.hypot(float(np.ptp(q[:, 0])), float(np.ptp(q[:, 1])))
    dmin = np.full(len(pts), np.inf)
    for i in range(4):
        p0, p1 = q[i], q[(i + 1) % 4]
        d = p1 - p0
        L2 = float(d @ d) or 1.0
        u = np.clip(((pts - p0) @ d) / L2, 0, 1)
        dmin = np.minimum(dmin, np.linalg.norm(pts - (p0 + u[:, None] * d), axis=1))
    reta = float((dmin <= tol).mean())
    if reta < 0.55:
        return 0.0, None, {}
    # lados do quadro tocados (2 px de folga no quadro reduzido)
    x, y, w, h = cv2.boundingRect(c)
    toca = int(x <= 2) + int(y <= 2) + int(x + w >= ww - 2) + int(y + h >= hh - 2)
    if toca >= 2 or y + h >= hh - 2:
        return 0.0, None, {}
    # uniformidade da cor por dentro (desvio no Lab da região)
    m = np.zeros((hh, ww), np.uint8)
    cv2.drawContours(m, [c], -1, 255, -1)
    m = cv2.erode(m, np.ones((3, 3), np.uint8))
    desvio = float(np.mean([cv2.meanStdDev(peq_lab[..., k], mask=m)[1][0][0] for k in range(3)])) if m.any() else 99.0
    unif = 1.0 / (1.0 + max(0.0, desvio - 6.0) / 10.0)
    cy = (y + h / 2) / hh
    fundo = 1.0 if cy < 0.55 else 0.6 if cy < 0.7 else 0.3
    nota = a * retang * reta * unif * fundo * (0.85 if toca else 1.0)
    return nota, q, {"retang": round(retang, 3), "reta": round(reta, 3), "desvio": round(desvio, 1), "fundo": fundo,
                     "area": round(a / tot, 4)}


def detectar_janela(img: np.ndarray, mascara_pessoa: np.ndarray | None = None, *, info: bool = False):
    """A janela/monitor/tela atrás da pessoa: a melhor região de cor UNIFORME (clara OU saturada, ex. o azul de uma janela)
    de quatro lados com bordas retas, entre 3% e 55% do quadro, no fundo. `mascara_pessoa` (0..1) tira a pessoa da busca (a
    pessoa na frente parte a janela em duas; o casco convexo junta). Devolve o quadrilátero em px (ordenado) ou None; com
    `info=True`, (quad, dict com a máscara vencedora e as medidas)."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    s = 0.25
    peq = cv2.resize(img, (max(8, int(W * s)), max(8, int(H * s))), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(peq, cv2.COLOR_BGR2LAB)
    pessoa = None
    if mascara_pessoa is not None:
        mp = cv2.resize(mascara_pessoa.astype(np.float32), (peq.shape[1], peq.shape[0]), interpolation=cv2.INTER_AREA)
        pessoa = (mp > 0.5).astype(np.uint8)
    k = np.ones((5, 5), np.uint8)
    # fechamento forte: a travessa/caixilho claro (ou o reflexo de uma barra no vidro) parte a janela em pedaços; ~3% da
    # largura junta os pedaços sem engolir a parede
    kf = max(5, round(0.03 * peq.shape[1]) | 1)
    melhor, nota_m, info_m = None, 0.0, {}
    for nome, msk0 in _mascaras_candidatas(peq):
        if pessoa is not None:
            # a pessoa na frente da janela conta como janela (fecha o buraco), desde que encoste na região
            viz = cv2.dilate(msk0, np.ones((7, 7), np.uint8))
            msk0 = np.where((pessoa > 0) & (viz > 0), 255, msk0).astype(np.uint8)
        for forte in (False, True):
            msk = cv2.morphologyEx(msk0, cv2.MORPH_CLOSE, np.ones((kf, kf), np.uint8) if forte else k, iterations=2)
            msk = cv2.morphologyEx(msk, cv2.MORPH_OPEN, k, iterations=1)
            cont, _ = cv2.findContours(msk, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cont:
                nota, q, med = _avaliar_regiao(c, lab, peq.shape[:2])
                if nota > nota_m:
                    melhor, nota_m, info_m = q, nota, {"mascara": nome + ("+junta" if forte else ""), **med}
    q = None
    if melhor is not None:
        melhor, nb = _ajustar_por_bordas(cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY), melhor)
        info_m["lados_na_borda"] = nb
        q = ordenar_quad(melhor / s)
        if not quad_valido(q, W, H):
            q, info_m = None, {**info_m, "invalido": True}
    return (q, info_m) if info else q


def iou_quads(a: np.ndarray, b: np.ndarray, W: int, H: int) -> float:
    """Interseção sobre união de dois quadriláteros (px), medida numa grade reduzida."""
    s = 0.25
    ma = mascara_quad(a * s, max(8, int(W * s)), max(8, int(H * s)), pena=0) > 0.5
    mb = mascara_quad(b * s, max(8, int(W * s)), max(8, int(H * s)), pena=0) > 0.5
    u = float((ma | mb).sum())
    return float((ma & mb).sum()) / u if u else 0.0


def detectar_janela_estavel(amostras: list[np.ndarray], *, iou_min: float = 0.6) -> tuple[np.ndarray | None, dict]:
    """A janela que FICA ao longo do plano: detecta em cada amostra (começo, meio, fim do trecho) e escolhe a detecção que
    mais concorda com as outras (IoU >= `iou_min`). Amostra em que nada foi achado (a pessoa passou na frente) não vota contra.
    Um achado só, sem nenhuma outra amostra que confirme e com outra que viu coisa diferente, é recusado (era luz passageira)."""
    if not amostras:
        return None, {"amostras": 0}
    H, W = amostras[0].shape[:2]
    achados = []
    for img in amostras:
        q, inf = detectar_janela(img, info=True)
        achados.append((q, inf))
    validos = [(i, q, inf) for i, (q, inf) in enumerate(achados) if q is not None]
    rel = {"amostras": len(amostras), "achadas": len(validos)}
    if not validos:
        return None, rel
    melhor, apoio_m = None, -1.0
    for i, q, inf in validos:
        ious = [iou_quads(q, q2, W, H) for j, q2, _ in validos if j != i]
        apoio = sum(1 for x in ious if x >= iou_min)
        contra = sum(1 for x in ious if x < iou_min)
        if ious and apoio == 0 and contra:
            continue
        nota = apoio - 0.5 * contra + (0.1 if i == 0 else 0.0)
        if nota > apoio_m:
            melhor, apoio_m = (i, q, inf, apoio, contra), nota
    if melhor is None:
        rel["decisao"] = "as amostras viram regiões diferentes (nenhuma estável)"
        return None, rel
    i, q, inf, apoio, contra = melhor
    rel.update(amostra=i, confirmada_por=apoio, discordam=contra, **{k: v for k, v in inf.items()})
    return q, rel


# ---------------------------------------------------------------- rastreio (Lucas-Kanade + homografia)
def _cinza_peq(img: np.ndarray, s: float) -> np.ndarray:
    cv2 = _cv2()
    H, W = img.shape[:2]
    return cv2.cvtColor(cv2.resize(img, (max(8, int(W * s)), max(8, int(H * s))), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2GRAY)


def _suavizar(arr: np.ndarray, sigma: float = SIGMA_SUAVE) -> np.ndarray:
    """Gaussiana de fase zero ao longo do eixo 0, borda segurada."""
    if len(arr) < 3 or sigma <= 0:
        return arr.copy()
    r = max(1, int(math.ceil(3 * sigma)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.concatenate([np.repeat(arr[:1], r, 0), arr, np.repeat(arr[-1:], r, 0)], 0)
    out = np.zeros_like(arr, dtype=np.float64)
    for j, w in enumerate(k):
        out += w * pad[j:j + len(arr)]
    return out.astype(arr.dtype)


def _pontos(cinza: np.ndarray, mask: np.ndarray | None) -> np.ndarray | None:
    cv2 = _cv2()
    p = cv2.goodFeaturesToTrack(cinza, maxCorners=160, qualityLevel=0.01, minDistance=5, mask=mask, blockSize=5)
    return p if p is not None and len(p) >= MIN_PONTOS else None


def _lk(a: np.ndarray, b: np.ndarray, p: np.ndarray):
    cv2 = _cv2()
    q, st, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, winSize=(21, 21), maxLevel=3,
                                        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    if q is None:
        return None, None
    ok = st.ravel() == 1
    return p[ok].reshape(-1, 2), q[ok].reshape(-1, 2)


def rastrear_quad(quadros, quad0: np.ndarray, *, escala: float = ESCALA_RASTREIO,
                  redetectar: bool = False, margem: float = 0.0) -> tuple[list[np.ndarray], dict]:
    """Caminho do quadrilátero `quad0` (px, no 1o quadro) ao longo de `quadros` (iterável de BGR). Passo a passo: pontos LK
    no anel em volta da região (a parede em volta anda com a janela; a pessoa na frente é rejeitada pelo RANSAC), homografia
    do quadro anterior para o atual, acumulada. Câmera parada (mediana < PARADO_PX) = o passo é a identidade, para o quadro
    fixo não tremer pelo ruído do rastreio. Passo sem pontos suficientes segura o anterior. No fim, suavização gaussiana.
    18/12: `redetectar` puxa o caminho para a janela achada de novo a cada REDETECTA_A_CADA quadros (parede lisa e fora de
    foco quase não tem ponto; os pontos caem na cabeça que mexe e o rastreio escorrega junto). Só puxa quando a detecção
    concorda com o rastreio (IoU), e só uma fração (sem pulo nem tremor). `margem`: a detecção nova cresce o mesmo que a
    região inicial cresceu (sem isto as correções encolhiam a tela de volta e a fresta do caixilho reaparecia).
    Devolve ([quad px por quadro], info)."""
    cv2 = _cv2()
    q0 = ordenar_quad(quad0).astype(np.float64)
    caminho = [q0.copy()]
    Hac = np.eye(3)
    ant = None
    info = {"quadros": 0, "parados": 0, "segurados": 0, "andou_px": 0.0}
    if redetectar:
        info["corrigidos"] = 0
    for i, fr in enumerate(quadros):
        c = _cinza_peq(fr, escala)
        if ant is None:
            ant = c
            info["quadros"] = 1
            continue
        info["quadros"] += 1
        atual = cv2.perspectiveTransform(q0.reshape(1, -1, 2), Hac).reshape(4, 2)
        mask = np.zeros_like(ant)
        sq = (atual * escala).astype(np.int32)
        folga = np.array([int(0.35 * (np.ptp(sq[:, 0]) + 8)), int(0.35 * (np.ptp(sq[:, 1]) + 8))])
        x0, y0 = np.maximum(sq.min(0) - folga, 0)
        x1, y1 = sq.max(0) + folga
        mask[y0:y1, x0:x1] = 255
        p = _pontos(ant, mask)
        passo = None
        if p is not None:
            a, b = _lk(ant, c, p)
            if a is not None and len(a) >= MIN_PONTOS:
                desl = np.median(np.linalg.norm(b - a, axis=1))
                if desl < PARADO_PX:
                    passo = np.eye(3)
                    info["parados"] += 1
                else:
                    Hs, inl = cv2.findHomography(a / escala, b / escala, cv2.RANSAC, 3.0)
                    if Hs is None or inl is None or int(inl.sum()) < MIN_PONTOS:
                        A, inl2 = cv2.estimateAffinePartial2D(a / escala, b / escala, method=cv2.RANSAC)
                        if A is not None:
                            Hs = np.vstack([A, [0, 0, 1]])
                    passo = Hs
        if passo is None:
            info["segurados"] += 1
            passo = np.eye(3)
        Hn = passo @ Hac
        novo = cv2.perspectiveTransform(q0.reshape(1, -1, 2), Hn).reshape(4, 2)
        H_, W_ = fr.shape[:2]
        if quad_valido(novo.astype(np.float32), W_, H_):
            Hac = Hn
        else:
            info["segurados"] += 1
        if redetectar and i % REDETECTA_A_CADA == 0:
            atual = cv2.perspectiveTransform(q0.reshape(1, -1, 2), Hac).reshape(4, 2)
            qd = detectar_janela(fr)
            if qd is not None and margem:
                cd = qd.mean(0)
                qd = (cd + (qd - cd) * (1.0 + margem)).astype(np.float32)
            if qd is not None and iou_quads(qd, atual.astype(np.float32), W_, H_) >= REDETECTA_IOU:
                alvo = atual + REDETECTA_PUXA * (qd.astype(np.float64) - atual)
                Hc = cv2.getPerspectiveTransform(q0.astype(np.float32), alvo.astype(np.float32)).astype(np.float64)
                if quad_valido(alvo.astype(np.float32), W_, H_):
                    Hac = Hc
                    info["corrigidos"] += 1
        caminho.append(cv2.perspectiveTransform(q0.reshape(1, -1, 2), Hac).reshape(4, 2))
        ant = c
    arr = _suavizar(np.asarray(caminho, np.float64))
    info["andou_px"] = round(float(np.abs(arr - arr[0]).max()), 2) if len(arr) else 0.0
    return [x.astype(np.float32) for x in arr], info


def rastrear_ponto(quadros, p0, *, raio_frac: float = 0.08, escala: float = ESCALA_RASTREIO) -> tuple[list[np.ndarray], dict]:
    """Caminho de um ponto (px) ao longo dos quadros: pontos LK num círculo em volta dele, deslocamento = mediana. Parado
    abaixo de PARADO_PX; sem pontos, segura. Suavizado no fim."""
    pt = np.asarray(p0, np.float64).reshape(2)
    caminho = [pt.copy()]
    ant = None
    info = {"quadros": 0, "parados": 0, "segurados": 0, "andou_px": 0.0}
    for fr in quadros:
        c = _cinza_peq(fr, escala)
        if ant is None:
            ant = c
            info["quadros"] = 1
            continue
        info["quadros"] += 1
        h, w = ant.shape
        r = max(6, int(raio_frac * max(h, w)))
        cx, cy = int(pt[0] * escala), int(pt[1] * escala)
        p = None
        for raio in (r, 2 * r):                         # vizinhança lisa demais: o dobro do raio antes de segurar
            mask = np.zeros_like(ant)
            _cv2().circle(mask, (cx, cy), raio, 255, -1)
            p = _pontos(ant, mask)
            if p is not None:
                break
        d = None
        if p is not None:
            a, b = _lk(ant, c, p)
            if a is not None and len(a) >= MIN_PONTOS:
                m = np.median(b - a, axis=0)
                if np.linalg.norm(m) < PARADO_PX:
                    d = np.zeros(2)
                    info["parados"] += 1
                else:
                    d = m / escala
        if d is None:
            info["segurados"] += 1
            d = np.zeros(2)
        H_, W_ = fr.shape[:2]
        pt = np.clip(pt + d, [0, 0], [W_ - 1, H_ - 1])
        caminho.append(pt.copy())
        ant = c
    arr = _suavizar(np.asarray(caminho, np.float64))
    info["andou_px"] = round(float(np.abs(arr - arr[0]).max()), 2) if len(arr) else 0.0
    return [x for x in arr], info


# ---------------------------------------------------------------- âncora pelo rosto
def _detector_rosto(W: int, H: int):
    """YuNet (o mesmo do reenquadre), se já está no disco. None sem modelo (o efeito usa a posição padrão e avisa)."""
    try:
        cv2 = _cv2()
        from types import SimpleNamespace
        from motor import config
        from motor.etapas.montagem import reframe as RF
        dados = pathlib.Path(os.environ.get("EDITOR_DADOS", str(config.RAIZ_REPO / "dados")))
        arq = RF.modelo_rostos(SimpleNamespace(dados=dados))
        if not arq:
            return None
        return cv2.FaceDetectorYN.create(arq, "", (W, H), 0.6, 0.3, 50)
    except Exception:  # noqa: BLE001 - sem detector: posição padrão
        return None


def ancora_do_rosto(face, ancora: str) -> tuple[float, float]:
    """Ponto da âncora a partir de uma linha do YuNet [x, y, w, h, olho_d(x,y), olho_e(x,y), nariz, boca_d, boca_e, nota].
    `orelha_esq`/`orelha_dir` = lado esquerdo/direito do QUADRO: o olho daquele lado empurrado para fora do rosto; `orelha` = a que
    aparece (pelo lado para onde o rosto vira);
    `boca` = um pouco abaixo do meio da boca (onde fica o microfone)."""
    x, y, w, h = (float(v) for v in face[:4])
    olhos = sorted([(float(face[4]), float(face[5])), (float(face[6]), float(face[7]))])
    bx = (float(face[10]) + float(face[12])) / 2
    by = (float(face[11]) + float(face[13])) / 2
    if ancora == "orelha":
        # 18/12: a orelha que APARECE (a concha do fone à vista): rosto virado para a esquerda do quadro (nariz à esquerda
        # do meio dos olhos) mostra a orelha da direita, e vice-versa; de frente, a da direita
        meio = (olhos[0][0] + olhos[1][0]) / 2
        ancora = "orelha_esq" if float(face[8]) > meio + 0.04 * w else "orelha_dir"
    if ancora == "orelha_esq":
        return (min(olhos[0][0], x + 0.15 * w) - 0.42 * w, olhos[0][1] + 0.12 * h)
    if ancora == "orelha_dir":
        return (max(olhos[1][0], x + 0.85 * w) + 0.42 * w, olhos[1][1] + 0.12 * h)
    return (bx, by + 0.22 * h)


def achar_ancora(img: np.ndarray, e: dict, detector=None) -> tuple[np.ndarray, str]:
    """(ponto px, decisão) da âncora de um texto_objeto no 1o quadro do efeito."""
    H, W = img.shape[:2]
    anc = e.get("ancora") or "ponto"
    if anc == "ponto" or e.get("ponto"):
        p = e.get("ponto") or [0.5, 0.5]
        return np.array([float(p[0]) * W, float(p[1]) * H]), "ponto da direção"
    if detector is not None:
        try:
            detector.setInputSize((W, H))
            _, faces = detector.detect(img)
        except Exception:  # noqa: BLE001
            faces = None
        if faces is not None and len(faces):
            f = max(faces, key=lambda r: float(r[2]) * float(r[3]))
            x, y = ancora_do_rosto(f, anc)
            return np.array([min(max(x, 0.0), W - 1.0), min(max(y, 0.0), H - 1.0)]), f"{anc} pelo rosto"
    x, y = ANCORA_PADRAO.get(anc, (0.5, 0.5))
    return np.array([x * W, y * H]), f"{anc} na posição padrão (sem rosto achado)"


# ---------------------------------------------------------------- desenho
def mascara_quad(q: np.ndarray, W: int, H: int, pena: float = 1.5) -> np.ndarray:
    """Máscara float 0..1 do quadrilátero (borda com antisserrilhado)."""
    cv2 = _cv2()
    m = np.zeros((H, W), np.uint8)
    cv2.fillConvexPoly(m, np.round(q * 8).astype(np.int32), 255, lineType=cv2.LINE_AA, shift=3)
    mf = m.astype(np.float32) / 255.0
    if pena > 0:
        mf = cv2.GaussianBlur(mf, (0, 0), pena)
    return mf


def aplicar_janela(img: np.ndarray, conteudo: np.ndarray, q: np.ndarray, *, brilho: float = 0.55,
                   reflexo: float = 0.12) -> tuple[np.ndarray, np.ndarray]:
    """O `conteudo` (BGR de qualquer tamanho) dentro do quadrilátero q (px) do `img`, com perspectiva. Tela de verdade:
    um halo de luz suave em volta (a tela acesa ilumina a parede, `brilho`) e um reflexo leve do vidro (`reflexo`: um pouco
    do que estava na janela continua por cima). Devolve (imagem, máscara 0..1 da tela)."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    h2, w2 = conteudo.shape[:2]
    src = np.array([[0, 0], [w2 - 1, 0], [w2 - 1, h2 - 1], [0, h2 - 1]], np.float32)
    # o conteúdo cobre a janela inteira (corta o excesso no centro, sem barra preta)
    lw = float(np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    lh = float(np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    if lw > 1 and lh > 1:
        alvo = lw / lh
        if w2 / h2 > alvo:
            cw = h2 * alvo
            x0 = (w2 - cw) / 2
            src = np.array([[x0, 0], [x0 + cw - 1, 0], [x0 + cw - 1, h2 - 1], [x0, h2 - 1]], np.float32)
        else:
            ch = w2 / alvo
            y0 = (h2 - ch) / 2
            src = np.array([[0, y0], [w2 - 1, y0], [w2 - 1, y0 + ch - 1], [0, y0 + ch - 1]], np.float32)
    M = cv2.getPerspectiveTransform(src, q.astype(np.float32))
    tela = cv2.warpPerspective(conteudo, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    m = mascara_quad(q, W, H)
    base = img.astype(np.float32)
    tf = tela.astype(np.float32)
    if reflexo > 0:
        tf = tf * (1 - reflexo) + base * reflexo
    out = base * (1 - m[..., None]) + tf * m[..., None]
    if brilho > 0:
        diag = math.hypot(lw, lh)
        halo = cv2.GaussianBlur(m, (0, 0), max(2.0, 0.08 * diag)) - m
        halo = np.clip(halo, 0, 1) * brilho
        cor = cv2.mean(tela, mask=(m > 0.5).astype(np.uint8))[:3]
        out = out + halo[..., None] * (np.array(cor, np.float32)[None, None, :] * 0.6 + 40.0)
    return np.clip(out, 0, 255).astype(np.uint8), m


# ---------------------------------------------------------------- o cartão: a janela quando a cena não tem tela
CARTAO_LARGURAS = (0.40, 0.35, 0.30, 0.26)     # fração da largura do quadro, da maior para a menor que couber
CARTAO_ASPECTO = 4 / 3                   # altura/largura: retrato, o vídeo de celular entra sem perder a pessoa
CARTAO_RESPIRO = 24                      # px (1080) entre o cartão e o rosto ou o texto
CARTAO_TOPO = 230                        # px (1920): é imagem, pode subir um pouco mais que o texto (a zona do texto começa em 285)
CARTAO_ROSTO_NOTA = 0.75
CARTAO_LADOS_ROSTO = (270, 360, 720)
CARTAO_GRADE = 270                       # células no lado menor do quadro
CARTAO_ENTRA_S, CARTAO_SAI_S = 0.30, 0.18
CARTAO_GIRO = 2.0                        # graus: pousa levemente torto para fora, como foto posta na mesa
SEM_CANTO = "não sobra canto livre para o cartão"


def rostos_do_quadro(img: np.ndarray, detector=None) -> list[tuple] | None:
    """Caixas (x, y, w, h em px do quadro) de todo rosto, procuradas em cópias reduzidas (lado menor 270, 360 e 720): no quadro cheio o
    YuNet perde o rosto grande da selfie (revisão 22/12: 14 de 40 com 650 px de largura, nenhum no master 4K). None = sem detector."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    out = []
    for lado in CARTAO_LADOS_ROSTO:
        k = min(W, H) / lado
        w, h = max(16, int(round(W / k))), max(16, int(round(H / k)))
        det = detector(w, h) if detector else _detector_rosto(w, h)
        if det is None:
            return None
        _, faces = det.detect(cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA))
        out += [tuple(float(v) * k for v in f[:4]) for f in (faces if faces is not None else []) if float(f[-1]) >= CARTAO_ROSTO_NOTA]
    return out


def lugar_do_cartao(amostras: list, ocupado: np.ndarray | None, W: int, H: int, detector=None) -> tuple[list[list[float]] | None, str]:
    """22/12 (açougue, «abrimos uma janela com o Prego erguendo a peça»: a cozinha não tem tela nenhuma e a ideia saía do filme). O
    canto livre onde o vídeo abre num cartão: longe de todo rosto visto nas `amostras` e de tudo o que as camadas do filme desenham
    no trecho (`ocupado`: máscara de qualquer tamanho do quadro inteiro, True = tem coisa ali). A conta é numa grade pequena, igual
    no filme e no master 4K. -> (os 4 cantos normalizados ou None, o porquê do None)."""
    cv2 = _cv2()
    if not amostras:
        return None, "o clipe do plano não leu"
    e = min(W, H) / CARTAO_GRADE                                 # px do quadro por célula da grade
    gw, gh = int(round(W / e)), int(round(H / e))
    cheio = np.zeros((gh, gw), np.uint8)
    if ocupado is not None:
        cheio |= (cv2.resize(ocupado.astype(np.float32), (gw, gh), interpolation=cv2.INTER_AREA) > 0.02).astype(np.uint8)
    for im in amostras:
        rostos = rostos_do_quadro(im, detector)
        if rostos is None:
            return None, "sem o detector de rosto não arrisco cobrir alguém"
        k = gw / im.shape[1]
        for x, y, w, h in rostos:                                # com cabelo, boné e queixo
            a, b, c, d = (int(round(v * k)) for v in (x - 0.3 * w, y - 0.6 * h, x + 1.3 * w, y + 1.2 * h))
            cheio[max(0, b):max(0, d), max(0, a):max(0, c)] = 1
    u = CARTAO_GRADE / 1080.0
    soma = cv2.integral(cheio)
    r = int(round(CARTAO_RESPIRO * u))
    em_pe = H > W * 1.5                                          # 9:16: os botões e o texto do aplicativo comem a direita e a base
    esq, dire, topo, base = (60, 120, CARTAO_TOPO, 440) if em_pe else (60, 60, 60, 60)
    x0, x1, y0, y1 = int(esq * u), gw - int(dire * u), int(topo * u), gh - int(base * u)
    for fr in CARTAO_LARGURAS:
        w = int(round(fr * CARTAO_GRADE))
        h = int(round(w * CARTAO_ASPECTO))
        livres = []
        for y in range(y0, y1 - h + 1, 5):
            for x in range(x0, x1 - w + 1, 5):
                a, b, c, d = max(0, x - r), max(0, y - r), min(gw, x + w + r), min(gh, y + h + r)
                if soma[d, c] - soma[b, c] - soma[d, a] + soma[b, a] == 0:
                    livres.append((min(x - x0, x1 - w - x) + 0.5 * (y - y0), y, x))    # colado na lateral, o mais alto que der
        if livres:
            _, y, x = min(livres)
            return [[round(a / gw, 4), round(b / gh, 4)] for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))], ""
    return None, SEM_CANTO


def aplicar_cartao(img: np.ndarray, conteudo: np.ndarray, q: np.ndarray, t: float, dur: float) -> np.ndarray:
    """O `conteudo` num cartão com moldura branca e sombra, NA FRENTE da cena, no retângulo q (px). `t` = segundos desde que abriu,
    `dur` = quanto fica: cresce e assenta em CARTAO_ENTRA_S, encolhe um pouco e some em CARTAO_SAI_S."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    x0, y0 = q.min(0)
    x1, y1 = q.max(0)
    w, h = max(8, int(round(x1 - x0))), max(8, int(round(y1 - y0)))
    ent = min(1.0, max(0.0, t / CARTAO_ENTRA_S))
    sai = min(1.0, max(0.0, (t - (dur - CARTAO_SAI_S)) / CARTAO_SAI_S))
    u = ent - 1.0
    esc = 0.72 + 0.28 * (1 + 2.2 * u ** 3 + 1.2 * u ** 2)                    # passa um fio e assenta
    esc *= 1.0 - 0.10 * sai
    alfa = min(1.0, ent * 4.0) * (1.0 - sai)
    if alfa <= 0:
        return img
    borda, raio = max(4, int(round(w * 0.026))), max(6, int(round(w * 0.05)))
    h2, w2 = conteudo.shape[:2]
    wi, hi = max(4, w - 2 * borda), max(4, h - 2 * borda)
    f = max(wi / w2, hi / h2)                                                 # cobre a moldura inteira, corta o excesso no centro
    c = cv2.resize(conteudo, (max(wi, int(round(w2 * f))), max(hi, int(round(h2 * f)))), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    cy, cx = (c.shape[0] - hi) // 2, (c.shape[1] - wi) // 2
    fora = np.zeros((h, w), np.uint8)
    cv2.rectangle(fora, (raio, 0), (w - raio - 1, h - 1), 255, -1)
    cv2.rectangle(fora, (0, raio), (w - 1, h - raio - 1), 255, -1)
    for a, b in ((raio, raio), (w - raio - 1, raio), (raio, h - raio - 1), (w - raio - 1, h - raio - 1)):
        cv2.circle(fora, (a, b), raio, 255, -1, cv2.LINE_AA)
    carta = np.full((h, w, 3), 248, np.uint8)
    carta[borda:borda + hi, borda:borda + wi] = c[cy:cy + hi, cx:cx + wi]
    ang = CARTAO_GIRO * (1.0 if (x0 + x1) / 2 < W / 2 else -1.0) * min(1.0, 0.3 + ent)
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, esc)
    M[0, 2] += (x0 + x1) / 2 - w / 2
    M[1, 2] += (y0 + y1) / 2 - h / 2
    pintada = cv2.warpAffine(carta, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    m = cv2.warpAffine(fora, M, (W, H), flags=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    sombra = cv2.GaussianBlur(m, (0, 0), max(2.0, 0.045 * w))
    desce = int(round(0.03 * h))
    sombra = np.vstack([np.zeros((desce, W), np.float32), sombra[:H - desce]]) if desce else sombra
    base = img.astype(np.float32) * (1.0 - 0.42 * alfa * sombra)[..., None]
    out = base * (1.0 - alfa * m)[..., None] + pintada * (alfa * m)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


_FONTE: dict = {}


def _fonte(tam: int):
    from PIL import ImageFont
    if tam not in _FONTE:
        try:
            from motor import config
            arq = config.KIT / "assets" / "fonts" / "Anton-Regular.ttf"
            _FONTE[tam] = ImageFont.truetype(str(arq), tam)
        except Exception:  # noqa: BLE001 - sem a fonte da casa: a padrão do PIL (o efeito não cai)
            _FONTE[tam] = ImageFont.load_default()
    return _FONTE[tam]


_PALAVRA: dict = {}


def palavra_rgba(txt: str, tam: int, cor=(255, 255, 255)) -> np.ndarray:
    """A palavra em RGBA (BGR + alfa), maiúscula, com sombra suave; guardada (o mesmo texto não é desenhado duas vezes)."""
    ch = (txt, tam, tuple(cor))
    if ch in _PALAVRA:
        return _PALAVRA[ch]
    from PIL import Image, ImageDraw, ImageFilter
    f = _fonte(tam)
    x0, y0, x1, y1 = f.getbbox(txt)
    pad = max(4, tam // 6)
    w, h = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    sombra = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sombra).text((pad - x0, pad - y0 + max(1, tam // 24)), txt, font=f, fill=170)
    sombra = sombra.filter(ImageFilter.GaussianBlur(max(1, tam // 14)))
    letra = Image.new("L", (w, h), 0)
    ImageDraw.Draw(letra).text((pad - x0, pad - y0), txt, font=f, fill=255)
    a_l = np.asarray(letra, np.float32) / 255
    a_s = np.asarray(sombra, np.float32) / 255
    alfa = np.clip(a_l + a_s * (1 - a_l), 0, 1)
    rgb = np.zeros((h, w, 3), np.float32)
    bgr = np.array(cor[::-1], np.float32)
    rgb[:] = bgr * (a_l / np.maximum(alfa, 1e-6))[..., None]
    out = np.dstack([np.clip(rgb, 0, 255), alfa * 255]).astype(np.uint8)
    _PALAVRA[ch] = out
    return out


def colar_rgba(img: np.ndarray, rgba: np.ndarray, cx: float, cy: float, escala: float, alfa: float) -> np.ndarray:
    """Cola `rgba` centrado em (cx, cy), na escala e opacidade dadas (recortado na borda do quadro)."""
    if escala <= 0.01 or alfa <= 0.003:
        return img
    cv2 = _cv2()
    h, w = rgba.shape[:2]
    nw, nh = max(1, int(round(w * escala))), max(1, int(round(h * escala)))
    r = cv2.resize(rgba, (nw, nh), interpolation=cv2.INTER_AREA if escala < 1 else cv2.INTER_LINEAR)
    H, W = img.shape[:2]
    x0, y0 = int(round(cx - nw / 2)), int(round(cy - nh / 2))
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + nw), min(H, y0 + nh)
    if xb <= xa or yb <= ya:
        return img
    pr = r[ya - y0:yb - y0, xa - x0:xb - x0]
    al = pr[..., 3:4].astype(np.float32) / 255 * float(alfa)
    reg = img[ya:yb, xa:xb].astype(np.float32)
    img[ya:yb, xa:xb] = np.clip(reg * (1 - al) + pr[..., :3].astype(np.float32) * al, 0, 255).astype(np.uint8)
    return img


def _suave(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _bezier(p0, p1, p2, u: float):
    return ((1 - u) ** 2) * p0 + 2 * (1 - u) * u * p1 + (u ** 2) * p2


ESPACO_TITULO = 0.3          # espaço entre palavras do título, em frações do tamanho da letra
REGUA_TITULO = "2026-12-21-espaco-entre-palavras"   # a regra do desenho de hoje (o conserto grátis remonta o filme montado com a antiga)


def layout_titulo(palavras: list[str], tam: int, W: int, destino) -> list[tuple[float, float]]:
    """Centros (px) das palavras do título em até 2 linhas, centradas no destino."""
    larg = [palavra_rgba(p.upper(), tam).shape[1] * 0.92 for p in palavras]
    # 21/12 (açougue do Super Kal, v10: o olho de IA leu «PEGAmarido»): as palavras da mesma linha ficavam coladas, sem o espaço
    # entre elas. Agora há um espaço de palavra (ESPACO_TITULO x o tamanho) entre vizinhas, contado na largura da linha
    esp = ESPACO_TITULO * tam
    linhas, atual, soma = [], [], 0.0
    lim = 0.86 * W
    for i, lw in enumerate(larg):
        if atual and soma + esp + lw > lim:
            linhas.append(atual)
            atual, soma = [], 0.0
        soma += (esp if atual else 0.0) + lw
        atual.append(i)
    if atual:
        linhas.append(atual)
    alt = tam * 1.12
    cx, cy = destino
    y_ini = cy - (len(linhas) - 1) * alt / 2
    out: list = [None] * len(palavras)
    for li, idx in enumerate(linhas):
        tot = sum(larg[i] for i in idx) + esp * (len(idx) - 1)
        x = cx - tot / 2
        for i in idx:
            out[i] = (x + larg[i] / 2, y_ini + li * alt)
            x += larg[i] + esp
    return out


def desenhar_texto_objeto(img: np.ndarray, e: dict, t: float, ponto) -> np.ndarray:
    """Quadro do texto_objeto no tempo t (s desde o começo do efeito), com o ponto rastreado (px).
    sai:   cada palavra nasce no ponto (pequena), voa num arco e cresce até o lugar dela no título; o título fica e some no fim.
    entra: as palavras aparecem no lugar delas e, uma a uma, voam num arco para dentro do ponto, encolhendo e sumindo.
    Um pulso de luz no ponto marca cada palavra que sai ou entra (o objeto "fala" ou "escuta")."""
    H, W = img.shape[:2]
    dur = max(0.3, float(e["ate"]) - float(e["de"]))
    palavras = [p for p in str(e.get("texto") or "").split() if p][:8]
    if not palavras:
        return img
    sentido = e.get("sentido") or "sai"
    tam = int(round(float(e.get("tamanho") or 0.075) * H))
    cor = tuple(int(c) for c in (e.get("cor") or (255, 255, 255)))[:3]
    d = e.get("destino") or DESTINO_PADRAO[sentido]
    destino = (float(d[0]) * W, float(d[1]) * H)
    slots = layout_titulo(palavras, tam, W, destino)
    P = np.asarray(ponto, np.float64)
    n = len(palavras)
    # 18/12 (prova 10: o olho via «GENTE surge no topo e sobe», nunca entrando no fone): a palavra que ENTRA voa mais devagar
    # (até 1,2 s) e direto para o ponto, curvando para o lado da orelha, nunca para cima e para fora do quadro
    voo = min(1.2, 0.6 * dur) if sentido == "entra" else min(0.7, 0.45 * dur)
    janela_voo = max(0.0, min(dur - voo - 0.73, 0.4 * dur))   # o título inteiro fica no ar pelo menos ~0,45 s antes de sumir
    passo = janela_voo / max(1, n - 1) if n > 1 else 0.0
    fim = 0.28
    pulsos = []
    for i, p in enumerate(palavras):
        S = np.asarray(slots[i], np.float64)
        rgba = palavra_rgba(p.upper(), tam, cor)
        t0 = 0.1 + i * passo
        if sentido == "entra":
            lado = 1.0 if P[0] >= W / 2 else -1.0
            meio = (P + S) / 2 + np.array([lado * 0.12 * W, 0.0]) + np.array([(i - (n - 1) / 2) * 0.03 * W, 0])
        else:
            meio = (P + S) / 2 + np.array([0.0, -0.18 * H * (1 if S[1] < P[1] else -1)]) + np.array([(i - (n - 1) / 2) * 0.03 * W, 0])
        if sentido == "sai":
            u = (t - t0) / voo
            if u < 0:
                continue
            v = _suave(u)
            pos = _bezier(P, meio, S, v)
            esc = 0.12 + 0.88 * v
            al = min(1.0, u * 4)
            if t > dur - fim:
                al *= max(0.0, (dur - t) / fim)
            if 0 <= t - t0 < 0.25:
                pulsos.append(1 - (t - t0) / 0.25)
        else:
            u = (t - t0 - 0.25) / voo
            if u >= 1:
                continue
            v = _suave(max(0.0, u))
            pos = _bezier(S, meio, P, v)
            esc = 1.0 - 0.75 * v                      # 18/12: chega ainda legível (25%) e some DENTRO do ponto
            al = min(1.0, max(0.0, t - i * 0.05) * 5) * (1 - _suave((u - 0.85) / 0.15) if u > 0.85 else 1.0)
            if 0.7 <= u < 1:
                pulsos.append(1 - (u - 0.7) / 0.3)
        img = colar_rgba(img, rgba, pos[0], pos[1], esc, al)
    if pulsos:
        img = pulso(img, P, max(pulsos), tam)
    return img


def pulso(img: np.ndarray, P, forca: float, tam: int) -> np.ndarray:
    """Anel de luz suave no ponto (o objeto acende quando a palavra passa)."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    r = int(tam * (0.5 + 0.7 * (1 - forca)))
    x, y = int(P[0]), int(P[1])
    x0, y0, x1, y1 = max(0, x - 2 * r), max(0, y - 2 * r), min(W, x + 2 * r), min(H, y + 2 * r)
    if x1 <= x0 or y1 <= y0:
        return img
    m = np.zeros((y1 - y0, x1 - x0), np.float32)
    cv2.circle(m, (x - x0, y - y0), max(2, r), 1.0, max(2, tam // 10), lineType=cv2.LINE_AA)
    m = cv2.GaussianBlur(m, (0, 0), max(1.5, tam / 12)) * (0.8 * forca)
    reg = img[y0:y1, x0:x1].astype(np.float32)
    img[y0:y1, x0:x1] = np.clip(reg + m[..., None] * 255, 0, 255).astype(np.uint8)
    return img


# ---------------------------------------------------------------- a piada (23/12)
# O filme aprovado feito à mão para na piada: a pergunta na tela, a resposta enorme no peito de quem conta e corações em volta. O do
# editor punha a resposta pequena no alto por 1 s. Aqui a resposta é o maior texto do filme.
AZUL = (16, 34, 62)                       # o contorno da casa para cor clara (#10223E)
BRANCO, AMARELO = (255, 255, 255), (253, 189, 2)
PIADA_ALT = 0.135                         # corpo máximo da letra (fração da altura); a largura útil costuma mandar antes
PIADA_SOBRE = 0.056                       # o começo da frase que a resposta completa («MOLHO» o quê? «SEGURA SOGRA»)
PIADA_VOO = 0.2                           # s da boca até o lugar
PIADA_FIGURAS = 14


def _rgb(hexa: str) -> tuple[int, int, int]:
    h = str(hexa).lstrip("#")
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))      # type: ignore[return-value]


def _e_clara(c) -> bool:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 140


def cores_da_piada(edl: dict) -> tuple[tuple, tuple | None]:
    """(cor clara, cor forte ou None) da peça: a paleta de destaque que a legenda já usa (a da marca, em peça de cliente)."""
    try:
        from motor.etapas.montagem import rostos as RO
        cs = [_rgb(h) for _, h in RO.paleta_destaque(edl)]
    except Exception:  # noqa: BLE001 - paleta ilegível: o amarelo da legenda
        cs = []
    clara = next((c for c in cs if _e_clara(c) and min(c) < 200), AMARELO)
    return clara, next((c for c in cs if not _e_clara(c) and max(c) > 90), None)


def _fonte_piada(ident: str | None, px: int):
    """A fonte de título do filme (corte de fontes.json) neste corpo; sem ela, a Anton."""
    from PIL import ImageFont
    from motor.etapas.montagem import texto_caixas as TC
    ch = (ident, px)
    if ch not in _FONTE:
        c = TC.cortes().get(ident or "")
        try:
            f = ImageFont.truetype(str(TC.FONTES / (c["arquivo"] if c else TC.ANTON)), px)
            if c and c.get("eixos"):
                f.set_variation_by_axes([min(mx, max(mn, c["peso"])) if tag == "wght" else min(mx, max(mn, px)) if tag == "opsz" else pad
                                         for tag, mn, pad, mx in c["eixos"]])
            _FONTE[ch] = f
        except Exception:  # noqa: BLE001 - fonte ausente: a de sempre deste módulo
            _FONTE[ch] = _fonte(px)
    return _FONTE[ch]


def adesivo_rgba(txt: str, fonte, px: int, cor, contornos: tuple) -> np.ndarray:
    """A palavra recortada como adesivo (BGR + alfa): `contornos` = ((espessura px, cor), ...) de dentro para fora, e sombra dura."""
    ch = ("adesivo", txt, id(fonte), px, tuple(cor), tuple(contornos))
    if ch in _PALAVRA:
        return _PALAVRA[ch]
    from PIL import Image, ImageDraw
    fora = sum(e for e, _ in contornos)
    x0, y0, x1, y1 = fonte.getbbox(txt)
    cai = max(2, px // 22)
    pad = fora + cai + 3
    im = Image.new("RGBA", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (0, 0, 0, 0))
    d, em = ImageDraw.Draw(im), (pad - x0, pad - y0)
    d.text((em[0], em[1] + cai), txt, font=fonte, fill=(*AZUL, 255), stroke_width=fora, stroke_fill=(*AZUL, 255))      # a sombra dura
    acum = fora
    for e, c in reversed(contornos):
        d.text(em, txt, font=fonte, fill=(*c, 255), stroke_width=acum, stroke_fill=(*c, 255))
        acum -= e
    d.text(em, txt, font=fonte, fill=(*cor, 255))
    out = np.asarray(im)[..., [2, 1, 0, 3]].copy()
    _PALAVRA[ch] = out
    return out


def figura_rgba(nome: str, tam: int, cor, contorno, fonte=None) -> np.ndarray:
    """A figura de humor (BGR + alfa) de `tam` px: o coração do acervo do kit, a moeda ou o traço de impacto (deitado, para fora)."""
    ch = ("figura", nome, tam, tuple(cor), tuple(contorno))
    if ch in _PALAVRA:
        return _PALAVRA[ch]
    from PIL import Image, ImageDraw
    cv2 = _cv2()
    k, esp = 3, max(3, tam // 9)
    L = (tam + 4 * esp) * k
    masc, c = Image.new("L", (L, L), 0), L / 2
    d = ImageDraw.Draw(masc)
    if nome == "coracao":
        from motor.etapas.montagem import texto_caixas as TC
        meia = [(c + x * tam * k, c + y * tam * k) for x, y in TC.metade_do_coracao()]
        d.polygon(meia + [(2 * c - x, y) for x, y in reversed(meia)], fill=255)
    elif nome == "moeda":
        d.ellipse((c - tam / 2 * k, c - tam / 2 * k, c + tam / 2 * k, c + tam / 2 * k), fill=255)
    else:
        d.rounded_rectangle((c - 0.45 * tam * k, c - 0.13 * tam * k, c + 0.45 * tam * k, c + 0.13 * tam * k), radius=0.13 * tam * k, fill=255)
    m = np.asarray(masc)
    tela = np.zeros((L, L, 4), np.uint8)
    for fora, tinta in ((int(1.6 * esp * k), AZUL), (esp * k, contorno), (0, cor)):       # de fora para dentro: azul fino, contorno, tinta
        q = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * fora + 1, 2 * fora + 1))) if fora else m
        tela[q > 127] = (*tinta, 255)
    im = Image.fromarray(tela, "RGBA")
    d = ImageDraw.Draw(im)
    if nome == "moeda":
        f = fonte.font_variant(size=int(tam * 0.62 * k)) if hasattr(fonte, "font_variant") else _fonte(int(tam * 0.62 * k))
        d.text((c, c), "$", font=f, fill=(*AZUL, 255), anchor="mm")
    out = np.asarray(im.resize((L // k, L // k), Image.LANCZOS))[..., [2, 1, 0, 3]].copy()
    _PALAVRA[ch] = out
    return out


def colar_girado(img: np.ndarray, rgba: np.ndarray, cx: float, cy: float, escala: float, graus: float, alfa: float) -> np.ndarray:
    """Cola `rgba` centrado em (cx, cy), com escala e giro (sem franja escura: a mistura é em alfa pré-multiplicado). NO LUGAR."""
    if escala <= 0.01 or alfa <= 0.003:
        return img
    cv2 = _cv2()
    h, w = rgba.shape[:2]
    H, W = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), -graus, escala)
    ca, sa = abs(M[0, 0]), abs(M[0, 1])
    nw, nh = int(math.ceil(h * sa + w * ca)) + 2, int(math.ceil(h * ca + w * sa)) + 2
    x0, y0 = int(math.floor(cx - nw / 2)), int(math.floor(cy - nh / 2))
    M[0, 2] += cx - x0 - w / 2
    M[1, 2] += cy - y0 - h / 2
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + nw), min(H, y0 + nh)
    if xb <= xa or yb <= ya:
        return img
    pre = rgba.astype(np.float32)
    pre[..., :3] *= pre[..., 3:4] / 255.0
    r = cv2.warpAffine(pre, M, (nw, nh), flags=cv2.INTER_AREA if escala < 0.7 else cv2.INTER_LINEAR)[ya - y0:yb - y0, xa - x0:xb - x0]
    reg = img[ya:yb, xa:xb].astype(np.float32)
    img[ya:yb, xa:xb] = np.clip(reg * (1 - r[..., 3:4] / 255.0 * alfa) + r[..., :3] * alfa, 0, 255).astype(np.uint8)
    return img


_CURTA = frozenset("a o as os um uma e de da do das dos em no na nos nas com sem por pra que me te se é ao à meu seu sua".split())


def linhas_da_piada(texto: str) -> list[str]:
    """A resposta em até 3 linhas, uma palavra forte por linha; palavra curta vai com a seguinte («ME LIVRE»)."""
    ps = str(texto or "").split()
    out: list[str] = []
    junta = ""
    for p in ps:
        junta = f"{junta} {p}".strip()
        if p.lower() not in _CURTA:
            out.append(junta)
            junta = ""
    if junta:
        out = [*out[:-1], f"{out[-1]} {junta}"] if out else [junta]
    while len(out) > 3:
        k = min(range(len(out) - 1), key=lambda i: len(out[i]) + len(out[i + 1]))
        out[k:k + 2] = [f"{out[k]} {out[k + 1]}"]
    return [x.upper() for x in out]


def compor_piada(texto: str, sobre: str | None, ident: str | None, cores: tuple, W: int, H: int, rostos: list) -> dict:
    """Onde e em que tamanho cada linha pousa. `rostos` = [(x0, y0, x1, y1) px] do trecho inteiro. A resposta ocupa a largura útil da
    zona segura e fica o mais perto do centro que o rosto deixa: embaixo do queixo ou, sem altura ali, acima da cabeça."""
    from motor.etapas.montagem import texto_caixas as TC
    k4 = W / 1080.0                                            # a conta é no quadro de 1080: o master 4K compõe igual, só maior
    W, H, rostos = 1080, H / k4, [tuple(float(v) / k4 for v in r) for r in rostos]
    z, ex, ey = TC.ZONA, W / TC.W_PADRAO, H / TC.H_PADRAO
    esq, dir_ = (z["esquerda"] + 16) * ex, W - (z["direita"] + 16) * ex
    topo, pe = z["topo"] * ey, H - z["base"] * ey
    clara, forte = cores
    linhas = linhas_da_piada(texto)
    itens = [{"txt": sobre.upper(), "teto": PIADA_SOBRE * H, "cor": BRANCO, "sobre": True}] if sobre else []
    for i, ln in enumerate(linhas):
        ult = i == len(linhas) - 1
        itens.append({"txt": ln, "teto": PIADA_ALT * H, "cor": (forte or clara) if ult else clara if forte else BRANCO, "sobre": False})
    faixas = [(topo, pe)]
    if rostos:
        cab, queixo = min(r[1] - 0.45 * (r[3] - r[1]) for r in rostos), max(r[3] + 0.06 * (r[3] - r[1]) for r in rostos)
        faixas = [(max(topo, queixo), pe), (topo, max(topo, min(pe, cab)))]

    def passo(a: dict, b: dict) -> float:
        """De meio a meio de duas linhas seguidas. Elas giram para lados opostos: a ponta que desce ganha o lugar dela, e o contorno da de
        baixo nunca passa por cima da letra de cima (23/12: o pé de TEMPERO saía cortado)."""
        ponta = min(a["w"], b["w"]) / 2 * math.sin(math.radians(abs(a["giro"] - b["giro"])))
        return (a["h"] + b["h"]) / 2 + ponta - (0 if a["sobre"] else 0.5 * min(a["fora"], b["fora"]))

    def montar(k: float) -> float:
        ultima = 1e9                                           # a última linha é a graça: nenhuma da resposta fica mais alta que ela
        for i, it in reversed(list(enumerate(itens))):
            f100 = _fonte_piada(ident, 100).getbbox(it["txt"])
            px = int(max(24, k * min(it["teto"], 100 * (dir_ - esq) * 0.93 / max(1, f100[2] - f100[0]))))
            px = ultima = min(px, ultima)
            claro = _e_clara(it["cor"])
            fino, grosso = max(3, round(px * 0.03)), max(5, round(px * (0.075 if claro else 0.06)))
            it["px"], it["contornos"] = px, ((grosso, AZUL),) if claro else ((grosso, BRANCO), (fino, AZUL))
            it["fora"] = grosso + (0 if claro else fino)
            it["rgba"] = None
            b = _fonte_piada(ident, px).getbbox(it["txt"])
            it["w"], it["h"] = b[2] - b[0] + 2 * it["fora"], b[3] - b[1] + 2 * it["fora"]
            it["giro"] = (-2.5, 2.0, -1.5)[i % 3] * (0.6 if it["w"] > 0.75 * (dir_ - esq) else 1.0)
        return (itens[0]["h"] + itens[-1]["h"]) / 2 + sum(passo(a, b) for a, b in zip(itens, itens[1:]))
    alt = montar(1.0)
    a, b = faixas[0]
    if b - a < 0.72 * alt and len(faixas) > 1 and faixas[1][1] - faixas[1][0] > b - a:
        a, b = faixas[1]
    if b - a < 0.35 * alt:                                     # rosto na tela inteira: a piada passa por cima do peito, no pé da zona
        a, b = pe - 0.6 * alt, pe
    k = 1.0
    for _ in range(4):                                         # o arredondamento da letra pede uma volta ou duas
        if alt <= b - a:
            break
        k *= (b - a) / alt * 0.995
        alt = montar(k)
    y = min(max(0.5 * H, a + alt / 2), b - alt / 2) - alt / 2
    cx = (esq + dir_) / 2
    for i, it in enumerate(itens):
        it["x"], it["y"] = cx, itens[i - 1]["y"] + passo(itens[i - 1], it) if i else y + it["h"] / 2
    caixa = (min(cx - it["w"] / 2 for it in itens), y, max(cx + it["w"] / 2 for it in itens), y + alt)
    for it in itens:
        it.update({c: it[c] * k4 for c in ("x", "y", "w", "h", "fora")}, px=round(it["px"] * k4), contornos=tuple((round(n * k4), c) for n, c in it["contornos"]))
        it["rgba"] = adesivo_rgba(it["txt"], _fonte_piada(ident, it["px"]), it["px"], it["cor"], it["contornos"])
    return {"itens": itens, "zona": tuple(v * k4 for v in (esq, topo, dir_, pe)), "caixa": tuple(v * k4 for v in caixa)}


def espalhar_figuras(comp: dict, figura: str, cores: tuple, ident, W: int, H: int, rostos: list, semente: int, livre: bool = False) -> list[dict]:
    """As figuras de humor em volta da resposta: fora das letras, do rosto e umas das outras, dentro da zona segura. A conta é no quadro de
    1080 de largura, com as caixas arredondadas: o master 4K sorteia os mesmos lugares. `livre` (23/12): a faixa do rosto fica vazia até o começo do
    peito; as figuras sobem devagar e a pessoa se mexe, e o coração solto embaixo do queixo ia parar na boca."""
    import random
    r = random.Random(semente)
    k = W / 1080.0
    arred = lambda q: tuple(8 * round(float(v) / k / 8) for v in q)      # noqa: E731
    comp = {"zona": arred(comp["zona"]), "caixa": arred(comp["caixa"]), "itens": [dict(zip("xywh", arred((i["x"], i["y"], i["w"], i["h"])))) for i in comp["itens"]]}
    rostos, W, H = [arred(q) for q in rostos], 1080, round(H / k)
    x0, y0, x1, y1 = comp["zona"]
    x0, y1 = x0 - 0.035 * W, y1 + 0.035 * H                    # enfeite pode encostar na borda da zona; a letra não
    clara, forte = cores
    cxb, cyb = (comp["caixa"][0] + comp["caixa"][2]) / 2, (comp["caixa"][1] + comp["caixa"][3]) / 2
    presas = [(it["x"] - it["w"] / 2, it["y"] - it["h"] / 2, it["x"] + it["w"] / 2, it["y"] + it["h"] / 2) for it in comp["itens"]]
    presas += [(q[0] - 0.1 * (q[2] - q[0]), q[1] - 0.45 * (q[3] - q[1]), q[2] + 0.1 * (q[2] - q[0]), q[3]) for q in rostos]
    if livre:
        presas += [(q[0] - 0.35 * (q[2] - q[0]), q[1] - 0.45 * (q[3] - q[1]), q[2] + 0.35 * (q[2] - q[0]), q[3] + 0.6 * (q[3] - q[1])) for q in rostos]
    perto = (max(y0, comp["caixa"][1] - 0.16 * H), min(y1, comp["caixa"][3] + 0.08 * H))
    out: list[dict] = []
    for _ in range(900):
        if len(out) >= PIADA_FIGURAS:
            break
        tam = W * (0.11 if len(out) < 4 else 0.08 if len(out) < 9 else 0.055)
        x, y = r.uniform(x0 + tam / 2, x1 - tam / 2), r.uniform(perto[0] + tam / 2, max(perto[0] + tam / 2, perto[1] - tam / 2))
        m = 0.3 * tam                                           # encosta na letra, sem tampar
        if any(a - m < x < c + m and b - m < y < d + m for a, b, c, d in presas) or any(math.hypot(x - q["x"], y - q["y"]) < 0.62 * (tam + q["tam"]) for q in out):
            continue
        cor = clara if len(out) % 2 or not forte else forte
        if figura == "moeda":
            cor = AMARELO
        ang = math.degrees(math.atan2(y - cyb, x - cxb)) if figura == "tracos" else r.uniform(-18, 18)
        out.append({"x": x, "y": y, "tam": tam, "giro": ang, "atraso": 0.05 * len(out), "fase": r.uniform(0, 6.28), "cor": cor})
    return [{**q, "x": q["x"] * k, "y": q["y"] * k, "tam": q["tam"] * k, "rgba": figura_rgba(figura, int(q["tam"] * k), q["cor"], BRANCO, _fonte_piada(ident, 100))}
            for q in out]


def tempos_da_piada(edl: dict, e: dict, linhas: list[str]) -> list[float]:
    """Quando cada linha bate na tela (s desde o começo do efeito): na primeira palavra dela, como foi dita; sem achar a fala, em fila."""
    import unicodedata

    def nu(x) -> str:
        return "".join(c for c in unicodedata.normalize("NFD", str(x).lower()) if c.isalnum())
    de, ate = float(e["de"]), float(e["ate"])
    pal = [(float(w[0]), nu(w[2])) for w in sorted((edl.get("legendas") or {}).get("palavras") or [], key=lambda w: w[0]) if de - 0.15 <= float(w[0]) < ate]
    out, k, ant = [], 0, 0.0
    for i, ln in enumerate(linhas):
        alvo = nu(ln.split()[0])
        j = next((j for j in range(k, len(pal)) if alvo and pal[j][1] and (pal[j][1].startswith(alvo) or alvo.startswith(pal[j][1]))), None)
        t = max(0.02, pal[j][0] - de - 0.05) if j is not None else (ant + 0.22 if i else 0.05)
        k = j + 1 if j is not None else k
        ant = min(max(t, ant + 0.12 if i else t), max(0.05, ate - de - 0.5))
        out.append(round(ant, 3))
    return out


def desenhar_piada(img: np.ndarray, pi: dict, t: float, ponto) -> np.ndarray:
    """Quadro da piada no tempo t (s desde o começo do efeito): cada linha sai da boca e bate no lugar com um repique; depois da última,
    o bloco treme de riso (amortecido) e as figuras pulam em volta e sobem devagar."""
    H, W = img.shape[:2]
    P = np.asarray(ponto, np.float64)
    fim = _suave((pi["dur"] - t) / 0.1) if t > pi["dur"] - 0.1 else 1.0
    riso = t - pi["tempos"][-1] - PIADA_VOO - 0.08
    for f in pi["figuras"]:
        u = (riso - f["atraso"]) / 0.22
        if u <= 0:
            continue
        esc = 1.0 + 0.35 * math.sin(math.pi * u) if u < 1 else 1.0 + 0.05 * math.sin(6.0 * riso + f["fase"])
        img = colar_girado(img, f["rgba"], f["x"] + 0.004 * W * math.sin(3 * riso + f["fase"]), f["y"] - 0.018 * H * (1 - math.exp(-1.2 * max(0.0, riso - f["atraso"]))),
                           esc * min(1.0, 0.3 + u), f["giro"] + (0 if pi["figura"] == "tracos" else 5 * math.sin(2.4 * riso + f["fase"])), min(1.0, 3 * u) * fim)
    k = 0
    for it in pi["comp"]["itens"]:
        if it["sobre"]:
            esc, pos, ang, al = 1.0, (it["x"], it["y"]), it["giro"], 1.0      # já estava na tela, na pergunta
        else:
            u = (t - pi["tempos"][k]) / PIADA_VOO
            k += 1
            if u <= 0:
                continue
            v = 1 - (1 - min(1.0, u)) ** 3
            pos = (P[0] + (it["x"] - P[0]) * v, P[1] + (it["y"] - P[1]) * v)
            q = (t - pi["tempos"][k - 1] - PIADA_VOO)
            esc = 0.2 + 0.94 * v if u < 1 else 1.0 + 0.14 * math.exp(-14 * q) * math.cos(22 * q)
            ang, al = it["giro"], min(1.0, 5 * u)
        if riso > 0 and not it["sobre"]:
            tr = math.exp(-1.5 * riso)
            ang += 2.2 * tr * math.sin(2 * math.pi * 5.0 * riso)
            pos = (pos[0], pos[1] - 0.006 * H * tr * abs(math.sin(math.pi * 5.0 * riso)))
        img = colar_girado(img, it["rgba"], pos[0], pos[1], esc, ang, al * fim)
    return img


# ---------------------------------------------------------------- a composição chama isto
def _encerrar(gen, rd) -> None:
    """Fecha o fluxo de quadros e o leitor (o gerador que nunca começou não roda o próprio finally)."""
    gen.close()
    if hasattr(rd, "close"):
        rd.close()


class Efeitos:
    """Os efeitos do EDL na composição. `ler(arq, pular_s)` devolve um iterador de quadros BGR do plano (o mesmo leitor da
    composição, com a mesma cor). Cada efeito é preparado uma vez (rastreio do trecho inteiro dele, a partir do 1o quadro
    do efeito), então o resultado é o mesmo em qualquer parte da composição em partes (o corte nunca cai dentro de um efeito)."""

    def __init__(self, edl: dict, planos_res: dict, W: int, H: int, FPS: float, ler):
        self.W, self.H, self.FPS = W, H, FPS
        self.ler = ler
        self.res = planos_res
        self.planos = {p["id"]: p for p in edl.get("planos") or []}
        self.lista = [e for e in (edl.get("efeitos") or []) if e.get("tipo") in TIPOS]
        self.edl = edl
        self.piada = (edl.get("origem") or {}).get("piada") or {}      # 23/12: qual texto_objeto é a resposta da piada (só filme novo)
        self.prep: dict = {}
        self.rel: dict = {}
        self._leitores: dict = {}
        self._detector = None
        self._det_tentado = False

    def __bool__(self) -> bool:
        return bool(self.lista)

    def k_janela(self, e: dict) -> tuple[int, int]:
        """[a, b) do efeito em quadros, cortado no fim do plano anfitrião (o efeito nunca vaza para o plano seguinte). A resposta da piada
        é a exceção: depois de pousar ela é da tela, não da cena, e segue por cima do corte até o tempo dela."""
        a, b = int(round(float(e["de"]) * self.FPS)), int(round(float(e["ate"]) * self.FPS))
        p = self._plano_de(e)
        if p is not None and e["id"] != self.piada.get("efeito"):
            b = min(b, int(round(p["t1"] * self.FPS)))
        return a, b

    def _plano_de(self, e: dict) -> dict | None:
        p = self.planos.get(e.get("plano"))
        if p is not None and p["t0"] - 1e-3 <= float(e["de"]) < p["t1"]:
            return p
        for q in sorted(self.planos.values(), key=lambda x: x["t0"]):
            if q["t0"] - 1e-3 <= float(e["de"]) < q["t1"]:
                return q
        return None

    def ativos(self, k: int) -> list[dict]:
        out = []
        for e in self.lista:
            a, b = self.k_janela(e)
            if a <= k < b:
                out.append(e)
        return out

    def tem_janela(self, k: int) -> bool:
        return any(e["tipo"] == "janela_tela" for e in self.ativos(k))

    def _anfitriao(self, e: dict, k: int):
        """(arquivo, quadro inicial do efeito DENTRO do clipe do plano)."""
        p = self._plano_de(e)
        if p is None:
            return None, 0
        arq = (self.res.get(p["id"]) or {}).get("arquivo")
        if not arq or not os.path.exists(arq):
            return None, 0
        return arq, k - int(round(p["t0"] * self.FPS))

    def _preparar(self, e: dict) -> dict | None:
        eid = e["id"]
        if eid in self.prep:
            return self.prep[eid]
        a, b = self.k_janela(e)
        rel = {"id": eid, "tipo": e["tipo"], "de": e["de"], "ate": e["ate"], "feito": False}
        self.rel[eid] = rel
        arq, off = self._anfitriao(e, a)
        if arq is None:
            rel["decisao"] = "sem o clipe do plano: o trecho entra como gravado"
            self.prep[eid] = None
            return None
        n = b - a
        # os quadros passam em FLUXO pelo rastreio (6 s de 1080x1920 guardados seriam ~1 GB): só o 1o fica na mão
        try:
            rd = self.ler(arq, (off - 0.5) / self.FPS if off > 0 else 0.0)
            primeiro = next(iter(rd), None)
        except Exception as ex:  # noqa: BLE001
            rel["decisao"] = f"leitura do plano falhou ({type(ex).__name__}): o trecho entra como gravado"
            self.prep[eid] = None
            return None
        if primeiro is None:
            if hasattr(rd, "close"):
                rd.close()
            rel["decisao"] = "plano sem quadros no trecho: entra como gravado"
            self.prep[eid] = None
            return None

        def fluxo():
            yield primeiro
            c = 1
            try:
                for q in rd:
                    if c >= n:
                        break
                    c += 1
                    yield q
            finally:
                if hasattr(rd, "close"):
                    rd.close()
        quadros = fluxo()
        prep: dict = {}
        if e["tipo"] == "janela_tela":
            if e.get("quad"):
                q0 = quad_px(e["quad"], self.W, self.H)
                origem = e.get("regiao_origem") or "região da direção"
                auto = bool(e.get("regiao_origem"))      # região da direção é o que ela pediu: o detector não a corrige
            elif e.get("sem_tela"):                      # 23/12: a visão não confirmou tela na cena (o detector inventava uma)
                q0, origem, auto = None, "", False
            else:
                # 18/12: a janela que FICA no plano (começo, meio e fim do trecho), clara ou de cor forte (o azul do filme 1)
                amostras = [primeiro] + self._amostras(arq, off, n)
                q0, det = detectar_janela_estavel(amostras)
                if q0 is not None:                       # cobre o caixilho: sem fresta da cor de antes na borda da tela
                    c0 = q0.mean(0)
                    q0 = (c0 + (q0 - c0) * (1.0 + MARGEM_TELA)).astype(np.float32)
                origem = "região achada sozinha (cor uniforme de quatro lados, bordas retas, estável no plano)"
                auto = True
                rel["deteccao"] = det
            arq_c = (self.res.get(id_janela(eid)) or {}).get("arquivo")
            falta = ("nenhuma janela/tela achada no quadro" + (f" e o cartão não coube ({e['sem_cartao']})" if e.get("sem_cartao") else "") if q0 is None or not quad_valido(q0, self.W, self.H)
                     else "sem o clipe do conteúdo da tela" if not arq_c or not os.path.exists(arq_c) else None)
            if falta:
                _encerrar(quadros, rd)
                rel["decisao"] = f"{falta}: o trecho entra como gravado"
                self.prep[eid] = None
                return None
            if e.get("rastrear", True) and not e.get("cartao"):      # o cartão é da tela, não da cena: não anda com a câmera
                caminho, inf = rastrear_quad(quadros, q0, redetectar=e.get("redetectar", auto),
                                             margem=MARGEM_TELA if not e.get("quad") else 0.0)
            else:
                _encerrar(quadros, rd)
                caminho, inf = [q0], {"quadros": 1, "parados": 0, "segurados": 0, "andou_px": 0.0}
            prep = {"caminho": caminho, "conteudo": arq_c}
            rel.update(regiao=origem, quad=[[round(float(x) / self.W, 4), round(float(y) / self.H, 4)] for x, y in q0],
                       rastreio=inf, feito=True, decisao="vídeo num cartão na frente da cena (não há tela no lugar)" if e.get("cartao")
                       else "tela dentro da janela", **({"cartao": True} if e.get("cartao") else {}))
        else:
            if self._detector is None and not self._det_tentado and (e.get("ancora") or "ponto") != "ponto":
                self._det_tentado = True
                self._detector = _detector_rosto(self.W, self.H)
            p0, dec = achar_ancora(primeiro, e, self._detector)
            if e.get("rastrear", True):
                caminho, inf = rastrear_ponto(quadros, p0)
            else:
                _encerrar(quadros, rd)
                caminho, inf = [p0], {"quadros": 1, "parados": 0, "segurados": 0, "andou_px": 0.0}
            prep = {"caminho": caminho}
            if self.piada.get("efeito") == eid and (e.get("sentido") or "sai") == "sai":
                try:
                    neste = min(n, int(round((float(self._plano_de(e)["t1"]) - float(e["de"])) * self.FPS)))      # o efeito passa do corte: a cabeça no fim DESTE plano
                    prep["piada"] = self._armar_piada(e, [primeiro, *self._amostras(arq, off, neste), *self._amostras_depois(e)], n)
                except Exception as ex:  # noqa: BLE001 - o desenho novo nunca derruba o filme: fica o título de sempre
                    rel["piada"] = f"não desenhada ({type(ex).__name__}): saiu o título de sempre"
            rel.update(ancora=dec, ponto=[round(float(p0[0]) / self.W, 4), round(float(p0[1]) / self.H, 4)],
                       rastreio=inf, feito=True, decisao=f"palavras {'saem do' if (e.get('sentido') or 'sai') == 'sai' else 'entram no'} ponto")
        if prep.get("piada"):
            c = prep["piada"]["comp"]["caixa"]
            rel.update(decisao=rel["decisao"] + " e batem na tela em letra gigante",
                       piada={"caixa": [round(c[0] / self.W, 3), round(c[1] / self.H, 3), round(c[2] / self.W, 3), round(c[3] / self.H, 3)],
                              "figuras": len(prep["piada"]["figuras"]), "corpo_px": max(i["px"] for i in prep["piada"]["comp"]["itens"])})
        rel["quadros"] = 0
        self.prep[eid] = prep
        return prep

    def _armar_piada(self, e: dict, amostras: list, n: int) -> dict:
        import hashlib
        ident = (self.edl.get("tipografia") or {}).get("titulo")
        caixas = [r for q in amostras for r in (rostos_do_quadro(q) or [])]
        maior = max((r[3] for r in caixas), default=0.0)       # só quem conta: o rosto pequeno do fundo não manda no lugar da piada
        rostos = [(x, y, x + w, y + h) for x, y, w, h in caixas if h >= 0.6 * maior]
        cores = cores_da_piada(self.edl)
        comp = compor_piada(e["texto"], self.piada.get("sobre"), ident, cores, self.W, self.H, rostos)
        from motor.etapas.montagem.comum import montagem_de_hoje
        fig = self.piada.get("figura")
        sem = int(hashlib.sha256(str(e["texto"]).encode()).hexdigest()[:7], 16)
        return {"comp": comp, "dur": n / self.FPS, "figura": fig, "tempos": tempos_da_piada(self.edl, e, [i["txt"] for i in comp["itens"] if not i["sobre"]]),
                "figuras": espalhar_figuras(comp, fig, cores, ident, self.W, self.H, rostos, sem, montagem_de_hoje(self.edl)) if fig else []}

    def _amostras(self, arq: str, off: int, n: int) -> list[np.ndarray]:
        """Quadros do meio e do fim do trecho do efeito (para a janela ser a que fica no plano, não um reflexo de passagem)."""
        out = []
        for j in (n // 2, max(0, n - 2)):
            if j <= 2:
                continue
            try:
                rd = self.ler(arq, (off + j - 0.5) / self.FPS)
                q = next(iter(rd), None)
                if hasattr(rd, "close"):
                    rd.close()
            except Exception:  # noqa: BLE001 - amostra que não lê não vota
                q = None
            if q is not None:
                out.append(q)
        return out

    def _amostras_depois(self, e: dict) -> list[np.ndarray]:
        """Quadros dos planos que passam por baixo da resposta depois do corte: a letra também não pode cair no rosto deles."""
        out, host = [], self._plano_de(e)
        for p in self.planos.values():
            arq = (self.res.get(p["id"]) or {}).get("arquivo")
            if p is not host and float(e["de"]) < p["t0"] < float(e["ate"]) - 1.0 / self.FPS and arq and os.path.exists(arq):
                try:
                    rd = self.ler(arq, 0.0)
                    q = next(iter(rd), None)
                    if hasattr(rd, "close"):
                        rd.close()
                except Exception:  # noqa: BLE001 - amostra que não lê não vota
                    q = None
                out += [q] if q is not None else []
                out += self._amostras(arq, 0, int(round((min(p["t1"], float(e["ate"])) - p["t0"]) * self.FPS)))
        return out

    def _conteudo(self, e: dict, j: int, arq: str):
        """Quadro j (dentro do efeito) do clipe do conteúdo, lido em sequência; salto reabre o leitor."""
        st = self._leitores.get(e["id"])
        if st is None or st["j"] != j:
            if st is not None and hasattr(st["rd"], "close"):
                st["rd"].close()
            st = {"rd": self.ler(arq, (j - 0.5) / self.FPS if j > 0 else 0.0), "j": j, "ult": None}
            self._leitores[e["id"]] = st
        q = next(st["rd"], None)
        if q is not None:
            st["ult"] = q
        st["j"] = j + 1
        return st["ult"]

    def _cabeca(self, img: np.ndarray) -> np.ndarray | None:
        """21/12 (prova 16, v49-v51: a cena da loja por cima da testa e do cabelo do Marcos): máscara 0..1 da cabeça e do
        cabelo de quem está no quadro (a caixa do rosto do YuNet crescida para cima e para os lados, borda suave). A janela
        nunca pinta por cima dela, com ou sem o modelo de recorte de pessoa (que às vezes deixa o cabelo de fora)."""
        cv2 = _cv2()
        H, W = img.shape[:2]
        s = 0.5 if W > 720 else 1.0
        w2, h2 = max(16, int(W * s)), max(16, int(H * s))
        if getattr(self, "_det_cabeca", None) is None:
            self._det_cabeca = _detector_rosto(w2, h2) or False
        det = self._det_cabeca
        if not det:
            return None
        try:
            det.setInputSize((w2, h2))
            _, faces = det.detect(cv2.resize(img, (w2, h2), interpolation=cv2.INTER_AREA) if s != 1.0 else img)
        except Exception:  # noqa: BLE001
            return None
        if faces is None or not len(faces):
            return None
        m = np.zeros((H, W), np.float32)
        for f in faces:
            x, y, w, h = (float(v) / s for v in f[:4])
            x0, x1 = int(max(0, x - 0.3 * w)), int(min(W, x + 1.3 * w))
            y0, y1 = int(max(0, y - 0.75 * h)), int(min(H, y + 1.25 * h))
            if x1 > x0 and y1 > y0:
                m[y0:y1, x0:x1] = 1.0
        return np.clip(cv2.GaussianBlur(m, (0, 0), max(2.0, 0.01 * W)), 0, 1)

    def aplicar_janelas(self, img: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray | None]:
        """As janelas ativas no quadro k. Devolve (imagem, máscara somada das telas ou None)."""
        orig = img
        mt = None
        for e in self.ativos(k):
            if e["tipo"] != "janela_tela" or e.get("cartao"):
                continue
            pr = self._preparar(e)
            if not pr:
                continue
            j = k - self.k_janela(e)[0]
            q = pr["caminho"][min(j, len(pr["caminho"]) - 1)]
            c = self._conteudo(e, j, pr["conteudo"])
            if c is None:
                continue
            img, m = aplicar_janela(img, c, q, brilho=float(e.get("brilho", 0.55)), reflexo=float(e.get("reflexo", 0.12)))
            mt = m if mt is None else np.maximum(mt, m)
            self.rel[e["id"]]["quadros"] += 1
        if mt is not None:
            hm = self._cabeca(orig)
            if hm is not None:                               # a cabeça volta para a frente da tela (o resto da janela fica)
                am = (hm * mt)[..., None]
                img = np.clip(img.astype(np.float32) * (1 - am) + orig.astype(np.float32) * am, 0, 255).astype(np.uint8)
                mt = mt * (1 - hm)
        return img, mt

    def aplicar_cartoes(self, img: np.ndarray, k: int) -> np.ndarray:
        """As janelas que viraram cartão (a cena não tem tela): na frente da cena, da pessoa, do desfoque do fundo e das transições;
        só o que se lê (palavras, legenda, tarja) passa por cima, e o lugar foi escolhido longe disso."""
        for e in self.ativos(k):
            if e["tipo"] != "janela_tela" or not e.get("cartao"):
                continue
            pr = self._preparar(e)
            if not pr:
                continue
            a, b = self.k_janela(e)
            c = self._conteudo(e, k - a, pr["conteudo"])
            if c is None:
                continue
            img = aplicar_cartao(img, c, pr["caminho"][0], (k - a) / self.FPS, (b - a) / self.FPS)
            self.rel[e["id"]]["quadros"] += 1
        return img

    def aplicar_textos(self, img: np.ndarray, k: int) -> np.ndarray:
        for e in self.ativos(k):
            if e["tipo"] != "texto_objeto":
                continue
            pr = self._preparar(e)
            if not pr:
                continue
            a = self.k_janela(e)[0]
            j = k - a
            p = pr["caminho"][min(j, len(pr["caminho"]) - 1)]
            img = desenhar_piada(img, pr["piada"], j / self.FPS, p) if pr.get("piada") else desenhar_texto_objeto(img, e, j / self.FPS, p)
            self.rel[e["id"]]["quadros"] += 1
        return img

    def fechar(self) -> None:
        for st in self._leitores.values():
            if hasattr(st["rd"], "close"):
                st["rd"].close()
        self._leitores.clear()

    def relatorio(self) -> list[dict]:
        out = []
        for e in self.lista:
            r = self.rel.get(e["id"])
            out.append(r if r is not None else {"id": e["id"], "tipo": e["tipo"], "de": e["de"], "ate": e["ate"],
                                                "feito": False, "decisao": "fora do trecho composto"})
        return out


def juntar_relatorios(rels: list[list[dict]]) -> list[dict]:
    """Composição em partes: cada efeito cai numa parte só; fica o relatório de quem o fez ("fora do trecho" sai) e os
    quadros somam."""
    por: dict = {}
    for lista in rels:
        for r in lista or []:
            fora = r.get("decisao") == "fora do trecho composto"
            atual = por.get(r["id"])
            if atual is None:
                por[r["id"]] = dict(r)
            elif not fora:
                q = int(atual.get("quadros") or 0) + int(r.get("quadros") or 0)
                if atual.get("decisao") == "fora do trecho composto" or (r.get("feito") and not atual.get("feito")):
                    por[r["id"]] = dict(r)
                por[r["id"]]["quadros"] = q
    return list(por.values())
