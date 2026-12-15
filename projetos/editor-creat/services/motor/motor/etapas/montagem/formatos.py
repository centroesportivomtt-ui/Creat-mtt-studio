"""FORMATOS: o tamanho do filme e a zona segura de cada formato (15/12, releitura, item 11 "formato preso no vertical").

Por que existe: até 15/12 o motor só montava 1080x1920. 108 de 108 EDLs saíram em 9:16, e o pedido «Manter 4:5» da v8 de
"marcos 71" virou só aviso (já era a lacuna 3 de 25/11). Agora o formato é campo do pedido (9:16, 4:5, 1:1, 16:9) e todo o
caminho lê daqui: o resolvedor (tamanho e altura da legenda), a montagem (reenquadre pelo rosto, texto fora do rosto) e a
conferência (formato e zona segura).

Funções puras, sem numpy nem ffmpeg: o leitor do pedido (motor/pedido.py) importa sem pesar.

Zona segura de cada formato, em px do quadro de saída (de onde vem cada número):
- 9:16 (1080x1920, Reels/TikTok/Shorts): a zona única da casa, a mesma do kit (nucleo.js) e das skills: topo 285, base 440
  (legenda do post e botões), direita 120 (coluna de botões), esquerda 60. NÃO muda: todo filme vertical sai igual a antes.
- 4:5 (1080x1350, feed): no feed nada cobre o vídeo, mas o mesmo arquivo também aparece na aba Reels, centrado numa tela
  1080x1920 (faixa preta de 285 px em cima e embaixo). Ali a interface de baixo (que começa em y 1480 da tela) cobre os
  últimos 155 px do vídeo, e a coluna de botões cobre 120 px à direita. Daí: base 160, direita 120, esquerda 60 e topo 60
  (o topo da tela fica sobre a faixa preta; 60 px é o respiro mínimo de borda).
- 1:1 (1080x1080): na aba Reels o quadrado fica entre y 420 e 1500 da tela: a interface de baixo cobre ~20 px e os botões
  cobrem a direita. Base 80 (com respiro), direita 120, esquerda 60, topo 60.
- 16:9 (1920x1080, YouTube e telas deitadas): área segura de título (5%: 96 px à direita, 54 px em cima) e a barra do
  player embaixo (~120 px). À esquerda, 60 px: o recuo do kit, que não muda de margem por formato (com 96 o texto que o kit
  encosta na margem viraria alarme falso).
Em todos os formatos a zona do kit em px (topo 285, base 440, direita 120, esquerda 60) fica DENTRO da zona do formato: o
texto que o kit posiciona sozinho nunca cai fora da zona medida pela conferência.
"""
from __future__ import annotations

import re

PADRAO = "9:16"
FPS = 30
# razão -> (largura, altura) da saída de entrega (o master 4K é o dobro: master.formato_master)
FORMATOS: dict[str, tuple[int, int]] = {"9:16": (1080, 1920), "4:5": (1080, 1350), "1:1": (1080, 1080), "16:9": (1920, 1080)}
ZONAS: dict[str, dict[str, int]] = {
    "9:16": {"topo": 285, "base": 440, "direita": 120, "esquerda": 60},
    "4:5": {"topo": 60, "base": 160, "direita": 120, "esquerda": 60},
    "1:1": {"topo": 60, "base": 80, "direita": 120, "esquerda": 60},
    "16:9": {"topo": 54, "base": 120, "direita": 96, "esquerda": 60},
}
NOMES = {"9:16": "vertical 9:16", "4:5": "feed 4:5", "1:1": "quadrado 1:1", "16:9": "horizontal 16:9"}
_RX = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*[:x/×]\s*(\d+(?:[.,]\d+)?)\s*$")


def razao(w, h) -> str | None:
    """'9:16', '4:5', '1:1' ou '16:9' pela proporção (tolerância de 2%); fora da tabela, None."""
    try:
        r = float(w) / float(h)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    for nome, (fw, fh) in FORMATOS.items():
        if abs(r - fw / fh) < 0.02 * (fw / fh):
            return nome
    return None


def normalizar(f) -> str | None:
    """Aceita '4:5', '4x5', '4/5', '1080x1350', {w, h} ou None. Devolve a razão da tabela ou None (formato que não existe)."""
    if f is None or f == "":
        return None
    if isinstance(f, dict):
        return razao(f.get("w"), f.get("h"))
    m = _RX.match(str(f))
    if not m:
        return None
    a, b = (float(x.replace(",", ".")) for x in m.groups())
    return razao(a, b)


def dimensoes(f=None, fps: float = FPS) -> dict:
    """{w, h, fps} da saída para o formato `f` (qualquer forma que `normalizar` aceita). Desconhecido ou vazio: 9:16."""
    w, h = FORMATOS[normalizar(f) or PADRAO]
    return {"w": w, "h": h, "fps": fps}


def zona(W, H) -> dict[str, int]:
    """Zona segura (topo, base, direita, esquerda em px) do quadro W x H, pela razão dele. Em px fixos, SEM escala pelo
    tamanho: o kit posiciona o texto pela zona dele em px fixos qualquer que seja o quadro (nucleo.js), e a conferência de
    sempre media assim (inclusive nos testes em 540x960). Razão fora da tabela: a do 9:16, como antes."""
    return dict(ZONAS[razao(W, H) or PADRAO])


def faixa(W, H) -> tuple[float, float]:
    """(y0, y1) da zona segura vertical em fração da altura."""
    z = zona(W, H)
    return z["topo"] / float(H), 1.0 - z["base"] / float(H)


def y_no_formato(y: float, W, H) -> float:
    """Altura (fração) de um texto pensado no 9:16 -> a MESMA posição relativa dentro da zona segura do formato W x H.
    A legenda a 0,62 do Reels fica a 76% da faixa segura (entre 285 e 1480 px); no 4:5 ela vai a 76% da faixa do 4:5
    (0,68), e não a 0,62 de um quadro mais baixo, onde encosta no queixo de quem fala. No 9:16, devolve o mesmo y."""
    if razao(W, H) in (None, PADRAO):
        return float(y)
    a0, a1 = faixa(*FORMATOS[PADRAO])
    b0, b1 = faixa(W, H)
    rel = (float(y) - a0) / (a1 - a0)
    return round(b0 + rel * (b1 - b0), 3)


def dentro(caixa, W, H, tol: float = 0.0) -> bool:
    """A caixa (x0, y0, x1, y1) em px cabe na zona segura do quadro W x H (com `tol` px de tolerância)?"""
    z = zona(W, H)
    x0, y0, x1, y1 = caixa
    return (x0 >= z["esquerda"] - tol and y0 >= z["topo"] - tol and x1 <= W - z["direita"] + tol and y1 <= H - z["base"] + tol)
