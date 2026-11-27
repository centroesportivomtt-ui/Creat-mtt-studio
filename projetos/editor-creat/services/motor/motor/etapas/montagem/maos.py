"""Mão na frente da letra: só mãos e braços da pessoa passam por cima do texto da frente; o rosto nunca.

Provado no filme Black do Super Kal (27/11): o dono quer gesto e rosto livres. Texto atrás da pessoa inteira esconde a
legenda sob o tronco; texto por cima esconde o gesto. Aqui a legenda fica na frente do corpo e do rosto, e a mão que cruza
a frase passa por cima dela, com borda suave seguindo a máscara de pessoa.

Como: pele (YCrCb) dentro da máscara de pessoa, em 1/4 da resolução; a maior pele no alto da silhueta é o rosto e sai;
pedaços com menos de 25 px (na grade de 270 px) são ruído de borda e saem; o resto é mão/braço."""
from __future__ import annotations

import math

import numpy as np

AREA_MIN = 25          # px na grade de 270 de largura (mordida de 1 quadro no "2" do 27, revisão de 27/11)
REDUCAO = 4


def _cv2():
    import cv2
    return cv2


def pele_maos(bgr: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Máscara bool (em 1/4 da resolução) de mãos e braços: pele dentro da pessoa, sem o rosto e sem ruído."""
    cv2 = _cv2()
    H, W = a.shape[:2]
    w, h = max(1, W // REDUCAO), max(1, H // REDUCAO)
    peq = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA)
    ap = cv2.resize(a.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)
    pes = ap > 0.45
    if not pes.any():
        return np.zeros((h, w), bool)
    ycc = cv2.cvtColor(peq, cv2.COLOR_BGR2YCrCb)
    Y, Cr, Cb = ycc[..., 0], ycc[..., 1], ycc[..., 2]
    pele = pes & (Y > 55) & (Cr > 132) & (Cr < 180) & (Cb > 75) & (Cb < 132)
    pele = cv2.morphologyEx(pele.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(pele, 8)
    area_min = AREA_MIN * (w / 270.0) ** 2
    topo = int(np.argmax(pes.any(1)))
    rosto, validos = None, []
    for k in range(1, n):
        x, y, cw, ch, ar = st[k]
        if ar < area_min:
            continue
        validos.append(k)
        if y + ch / 2 < topo + 0.5 * h and cw > 18 * w / 270.0 and (rosto is None or ar > st[rosto][4]):
            rosto = k
    maos = np.isin(lab, [k for k in validos if k != rosto])
    return cv2.dilate(maos.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)


def peso_maos_caixa(bgr: np.ndarray, a: np.ndarray, forca: float = 1.0) -> tuple[int, int, np.ndarray] | None:
    """Peso 0..1 de onde a mão fica por cima do texto, só na caixa que muda: (y0, x0, peso da caixa), ou None sem mão.
    27/11 (velocidade do comp): a mão ocupa poucas centenas de px, mas a conta em float rodava nos 2 milhões do quadro.
    A caixa tem a margem do borrão (kernel do OpenCV vai a ~4 sigmas) e da ampliação, alinhada na grade de 1/4: dentro
    dela o resultado é o mesmo do quadro inteiro. Formato que não divide por 4 (1080x1350) desalinha a grade: fica o
    caminho do quadro inteiro."""
    cv2 = _cv2()
    H, W = a.shape[:2]
    if forca <= 0:
        return None
    m = pele_maos(bgr, a)
    if not m.any():
        return None
    sig = max(1.0, 4.0 * W / 1080.0)
    f = float(min(1.0, forca))
    if W % REDUCAO or H % REDUCAO:
        h = cv2.resize(m.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        h = cv2.GaussianBlur(h, (0, 0), sig) * a.astype(np.float32, copy=False)
        p = np.clip(h * 1.4, 0, 1) * f
        ys, xs = np.flatnonzero(p.any(1)), np.flatnonzero(p.any(0))
        if not len(ys):
            return None
        return int(ys[0]), int(xs[0]), p[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
    ys, xs = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    mc = int(math.ceil((math.ceil(4.0 * sig) + 2 + REDUCAO) / REDUCAO))     # margem em células de 1/4
    h, w = m.shape
    cy0, cy1 = max(0, int(ys[0]) - mc), min(h, int(ys[-1]) + 1 + mc)
    cx0, cx1 = max(0, int(xs[0]) - mc), min(w, int(xs[-1]) + 1 + mc)
    Y0, Y1, X0, X1 = cy0 * REDUCAO, cy1 * REDUCAO, cx0 * REDUCAO, cx1 * REDUCAO
    up = cv2.resize(m[cy0:cy1, cx0:cx1].astype(np.float32), (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_LINEAR)
    up = cv2.GaussianBlur(up, (0, 0), sig) * a[Y0:Y1, X0:X1].astype(np.float32, copy=False)
    p = np.clip(up * 1.4, 0, 1) * f
    if not p.any():
        return None
    return Y0, X0, p


def peso_maos(bgr: np.ndarray, a: np.ndarray, forca: float = 1.0) -> np.ndarray:
    """Peso 0..1 (H x W) de onde a mão fica por cima do texto: máscara ampliada, suavizada e recortada pela pessoa."""
    H, W = a.shape[:2]
    out = np.zeros((H, W), np.float32)
    c = peso_maos_caixa(bgr, a, forca)
    if c is not None:
        y0, x0, p = c
        out[y0:y0 + p.shape[0], x0:x0 + p.shape[1]] = p
    return out


def por_cima_caixa(com_texto: np.ndarray, sem_texto_caixa: np.ndarray, caixa: tuple[int, int, np.ndarray]) -> np.ndarray:
    """Mão (peso da caixa) por cima do texto, escrita no lugar em com_texto. sem_texto_caixa = o recorte da mesma caixa
    antes do texto. 27/11: mistura em uint8 nativa (cv2.blendLinear) só na caixa; de 33 para ~2 ms, até 1 nível de
    diferença por arredondamento; peso 0 e 1 continuam exatos."""
    y0, x0, p = caixa
    y1, x1 = y0 + p.shape[0], x0 + p.shape[1]
    com_texto[y0:y1, x0:x1] = _cv2().blendLinear(com_texto[y0:y1, x0:x1], sem_texto_caixa, 1.0 - p, p)
    return com_texto


def por_cima(com_texto: np.ndarray, sem_texto: np.ndarray, peso: np.ndarray) -> np.ndarray:
    """Devolve a imagem com o texto, mas com a mão (peso) por cima: sem_texto onde peso = 1 (escreve em com_texto)."""
    ys, xs = np.flatnonzero(peso.any(1)), np.flatnonzero(peso.any(0))
    if not len(ys):
        return com_texto
    y0, y1, x0, x1 = int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1
    return por_cima_caixa(com_texto, sem_texto[y0:y1, x0:x1], (y0, x0, np.ascontiguousarray(peso[y0:y1, x0:x1])))
