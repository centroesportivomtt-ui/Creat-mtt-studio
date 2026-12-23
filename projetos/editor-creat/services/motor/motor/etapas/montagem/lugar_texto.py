"""O LUGAR DA PALAVRA NA TELA (23/12, noite). A palavra grande mora no pé da zona segura e nada mais olhava o que havia atrás dela: «CARNES» no
queixo de quem chegava de cabeça baixa, e o nome da loja em cima do nome da loja bordado na camiseta, no gesto que era a prova da frase.
Aqui, com o rosto e a letra da cena medidos nos quadros do filme, cada palavra grande ganha o menor ajuste que a tira de cima deles: diminui um
pouco (o pé fica preso, o topo desce), desce, ou espera até 0,4 s. Sem jeito, fica onde está, com aviso.
`letra_na_cena` não lê: acha TRAÇO com cara de escrita (muitos traços finos, de uma cor, em fundo liso, numa faixa deitada). Erra para mais numa
estampa listrada, e o preço do engano é só uma letra 10% menor; por isso ela nunca reprova nem tira texto nenhum."""
from __future__ import annotations

import numpy as np

from motor.etapas.montagem import texto_caixas as TC

PASSO_S = 0.15              # de quanto em quanto tempo o filme é medido no começo da palavra na tela...
COMECO_S = 0.45             # ... até aqui; depois, a cada PASSO_DEPOIS_S
PASSO_DEPOIS_S = 0.35
QUEIXO = 0.06               # folga abaixo da caixa do rosto (o YuNet termina no queixo), em alturas de rosto
ALTURAS = (1.0, 0.9, 0.8)   # quanto a letra pode encolher
ALTURA_MIN = 0.036          # a maiúscula nunca abaixo disto (69 px): a da legenda tem 60
DESCE = (0.0, 0.03, 0.06, 0.09)   # e descer, em frações da altura (a zona segura prende o pé)
ESPERAS = (0.0, 0.1, 0.2, 0.3, 0.4)
PISOU = 0.1                 # fração da letra da cena coberta a partir da qual ela já não se lê


def instantes(edl: dict) -> list[float]:
    """Os instantes a medir em cada palavra na tela, contando a espera que ela ainda pode ganhar."""
    out = set()
    for m in _alvos(edl):
        t, fim = float(m["de"]) + 0.02, float(m["ate"]) + ESPERAS[-1]
        while t < fim:
            out.add(round(t, 3))
            t += PASSO_S if t < float(m["de"]) + COMECO_S else PASSO_DEPOIS_S
    return sorted(out)


def _alvos(edl: dict) -> list[dict]:
    return [m for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "palavra_tela" and isinstance(m.get("props"), dict)]


def letra_na_cena(quadro: np.ndarray, W: int, H: int) -> list[tuple[float, float, float, float]]:
    """[(x0, y0, x1, y1)] em px do filme das faixas com cara de escrita no quadro do filme (BGR, qualquer tamanho): nome na roupa, placa, rótulo."""
    import cv2
    h0, w0 = quadro.shape[:2]
    if h0 < 32 or w0 < 32:
        return []
    w = 540
    h = max(32, int(round(h0 * w / w0)))
    q = cv2.resize(quadro, (w, h), interpolation=cv2.INTER_AREA) if (w0, h0) != (w, h) else quadro
    g = cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)
    nucleo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    out = []
    for op in (cv2.MORPH_TOPHAT, cv2.MORPH_BLACKHAT):          # letra clara no escuro e escura no claro
        r = cv2.morphologyEx(g, op, nucleo)
        m = (r > 40).astype(np.uint8)
        junta = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
        n, _rot, st, _c = cv2.connectedComponentsWithStats(junta, 8)
        for x, y, cw, ch, _a in st[1:n]:
            if not (0.05 * w <= cw <= 0.6 * w and 8 <= ch <= 0.09 * w and cw >= 1.7 * ch):
                continue
            t = m[y:y + ch, x:x + cw] > 0
            cheio = float(t.mean())
            meio = t[ch // 4: max(ch // 4 + 1, ch - ch // 4)]
            trocas = float(np.median((np.diff(meio.astype(np.int8), axis=1) == 1).sum(axis=1)))
            if not 0.12 <= cheio <= 0.7 or trocas < 4:
                continue
            px = q[y:y + ch, x:x + cw].reshape(-1, 3).astype(np.float32)
            fora = cv2.dilate(t.astype(np.uint8), np.ones((3, 3), np.uint8)).reshape(-1) == 0
            if fora.sum() < 20 or float(px[fora].std(axis=0).mean()) > 26 or float(px[t.reshape(-1)].std(axis=0).mean()) > 45:
                continue                                      # fundo que não é liso: grade, cabelo, carne
            out.append((x / w * W, y / h * H, (x + cw) / w * W, (y + ch) / h * H))
    return out


# ---------------------------------------------------------------- a escolha
def queixo_livre(r: tuple) -> tuple[float, float, float, float]:
    """O rosto da testa ao queixo, com uma folga curta embaixo: a palavra grande não encosta nele. (O `protegido` da legenda tem folga maior;
    aqui o texto mora no pé da tela, e a folga maior encolheria letra que já lê limpa.)"""
    w, h = r[2] - r[0], r[3] - r[1]
    return (r[0] + 0.04 * w, r[1], r[2] - 0.04 * w, r[3] + QUEIXO * h)


def _coberto(linhas: list, r: tuple) -> float:
    area = max(1e-6, (r[2] - r[0]) * (r[3] - r[1]))
    return min(1.0, sum(max(0.0, min(a[2], r[2]) - max(a[0], r[0])) * max(0.0, min(a[3], r[3]) - max(a[1], r[1])) for a in linhas) / area)


def _pisa(props: dict, de: float, ate: float, rostos: dict, letras: dict, W: int, H: int) -> tuple[float, float]:
    """(quanto do pior rosto o texto cobre, a parte do tempo em que ele cobre letra da cena) entre de e ate."""
    linhas = TC.linhas_palavra_tela(props, W, H)
    ts = [t for t in rostos if de - 1e-3 <= t <= ate]
    pior = max((_coberto(linhas, queixo_livre(r)) for t in ts for r in rostos[t]), default=0.0)
    lidos = [t for t in letras if de - 1e-3 <= t <= ate]
    # parte do TEMPO: as amostras do começo são mais juntas
    peso = {t: (b - a) for a, t, b in zip([de, *lidos], lidos, [*lidos[1:], ate])} if lidos else {}
    junto = sum(peso[t] for t in lidos if any(_coberto(linhas, r) > PISOU for r in letras[t]))
    return pior, junto / max(1e-6, sum(peso.values())) if peso else 0.0


def por_no_lugar(edl: dict, rostos: dict, letras: dict, W: int, H: int, eps: float = 0.004) -> tuple[list[dict], list[str]]:
    """NO LUGAR: cada palavra na tela com o menor ajuste que a tira de cima do rosto e da letra da cena. -> (o que mudou, avisos)"""
    from motor.etapas import camadas as CAM
    from motor.etapas import texto_tela as TT
    letras = dict(sorted(letras.items()))
    mudou, avisos = [], []
    pl = sorted(edl.get("planos") or [], key=lambda x: float(x["t0"]))
    cortes = [float(y["t0"]) for x, y in zip(pl, pl[1:]) if x.get("fonte") != y.get("fonte")]
    for m in _alvos(edl):
        p, de, ate = m["props"], float(m["de"]), float(m["ate"])
        ref = dict(p)
        if not str(ref.get("contorno") or "").startswith("#"):
            ref["contorno"] = str(p.get("corContorno") or "#10223E")      # a cor é medida depois, mas o contorno grosso já conta no tamanho
        antes = _pisa(ref, de, ate, rostos, letras, W, H)
        if antes[0] <= eps and antes[1] == 0:
            continue
        alt0, y0, teto = TC.altura_palavra_tela(ref, W, H), float(p.get("y") or 0.7), TT.teto(edl, m)
        fixa = str(m.get("id") or "").startswith("pergunta_")              # a pergunta da piada tem a hora dela
        melhor = None
        for i, f in enumerate(ALTURAS):
            if i and alt0 * f < ALTURA_MIN:
                continue                                      # encaixado de novo, não encolhe em cima do que já encolheu
            for j, dy in enumerate(DESCE):
                cand = {**ref, **({"altura": round(alt0 * f, 4)} if i else {}), "y": round(y0 + dy, 4)}
                for s in ESPERAS if not fixa else ESPERAS[:1]:
                    a, b = de + s, max(ate, min(ate + s, teto))
                    if s:                                     # a espera nunca leva o letreiro para cima da cena seguinte
                        b = min([b] + [t0 - 0.034 for t0 in cortes if ate - 0.06 <= t0 < b])
                    if s and b - a < TT.MINIMO:
                        continue
                    rosto, letra = _pisa(cand, a, b, rostos, letras, W, H)
                    custo = (20.0 + 20.0 * rosto if rosto > eps else 0.0) + (0.5 + 4.0 * letra if letra else 0.0) + 0.5 * i + 0.1 * j + 3.0 * s
                    if melhor is None or custo < melhor[0] - 1e-9:
                        melhor = (custo, f, dy, s, a, b, rosto, letra)
        _c, f, dy, s, a, b, rosto, letra = melhor
        if rosto > eps:
            avisos.append(f"texto de tela «{str(p.get('texto')).replace('|', ' ')}»: nenhum lugar o tira de cima do rosto em {de:.1f} s".replace(".", ",", 1))
        if letra:
            avisos.append(f"texto de tela «{str(p.get('texto')).replace('|', ' ')}» ainda cobre letra que aparece na cena")
        if (f, dy, s) == (1.0, 0.0, 0.0):
            continue
        if f < 1:
            p["altura"] = round(alt0 * f, 4)
        if dy:
            p["y"] = round(y0 + dy, 4)
        if s:
            CAM._mover_som(edl, m, round(a, 3))
            m["de"], m["ate"] = round(a, 3), round(b, 3)
        mudou.append({"texto": "palavra_tela", "id": m.get("id"), "como": "saiu de cima do rosto" if antes[0] > eps else "saiu de cima da letra da cena",
                      **({"altura": p["altura"]} if f < 1 else {}), **({"y": p["y"]} if dy else {}), **({"espera": s} if s else {})})
    return mudou, avisos
