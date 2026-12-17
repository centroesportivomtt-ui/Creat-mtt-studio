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
ANCORAS = ("orelha_esq", "orelha_dir", "boca", "ponto")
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
# fallback das âncoras sem detector de rosto (fração do quadro 9:16 com a pessoa no centro)
ANCORA_PADRAO = {"orelha_esq": (0.36, 0.33), "orelha_dir": (0.64, 0.33), "boca": (0.5, 0.47)}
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


def detectar_janela(img: np.ndarray, mascara_pessoa: np.ndarray | None = None) -> np.ndarray | None:
    """A janela/monitor atrás da pessoa: a maior região clara (luz de fora) de quatro lados, entre 3% e 55% do quadro.
    `mascara_pessoa` (0..1) tira a pessoa da busca (a pessoa na frente parte a janela em duas; o casco convexo junta).
    Devolve o quadrilátero em px (ordenado) ou None."""
    cv2 = _cv2()
    H, W = img.shape[:2]
    s = 0.25
    peq = cv2.resize(img, (max(8, int(W * s)), max(8, int(H * s))), interpolation=cv2.INTER_AREA)
    lum = cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lim = max(float(np.percentile(lum, 82)), float(lum.mean() + 0.6 * lum.std()), 120.0)
    clara = (lum >= lim).astype(np.uint8) * 255
    if mascara_pessoa is not None:
        mp = cv2.resize(mascara_pessoa.astype(np.float32), (peq.shape[1], peq.shape[0]), interpolation=cv2.INTER_AREA)
        pessoa = (mp > 0.5).astype(np.uint8)
        # a pessoa na frente da janela conta como janela (fecha o buraco), desde que encoste na região clara
        viz = cv2.dilate(clara, np.ones((7, 7), np.uint8))
        clara = np.where((pessoa > 0) & (viz > 0), 255, clara).astype(np.uint8)
    k = np.ones((5, 5), np.uint8)
    clara = cv2.morphologyEx(clara, cv2.MORPH_CLOSE, k, iterations=2)
    clara = cv2.morphologyEx(clara, cv2.MORPH_OPEN, k, iterations=1)
    cont, _ = cv2.findContours(clara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_tot = float(peq.shape[0] * peq.shape[1])
    melhor, nota_m = None, 0.0
    for c in cont:
        a = cv2.contourArea(c)
        if not (AREA_MIN * area_tot <= a <= AREA_MAX * area_tot):
            continue
        casco = cv2.convexHull(c)
        per = cv2.arcLength(casco, True)
        aprox = cv2.approxPolyDP(casco, 0.04 * per, True)
        if len(aprox) == 4:
            q = aprox.reshape(4, 2).astype(np.float32)
        else:
            q = cv2.boxPoints(cv2.minAreaRect(casco)).astype(np.float32)
        retang = a / max(1.0, area_quad(q))         # quanto o contorno enche o quadrilátero (janela = ~1)
        if retang < 0.6:
            continue
        nota = a * retang
        if nota > nota_m:
            melhor, nota_m = q, nota
    if melhor is None:
        return None
    q = ordenar_quad(melhor / s)
    return q if quad_valido(q, W, H) else None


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


def rastrear_quad(quadros, quad0: np.ndarray, *, escala: float = ESCALA_RASTREIO) -> tuple[list[np.ndarray], dict]:
    """Caminho do quadrilátero `quad0` (px, no 1o quadro) ao longo de `quadros` (iterável de BGR). Passo a passo: pontos LK
    no anel em volta da região (a parede em volta anda com a janela; a pessoa na frente é rejeitada pelo RANSAC), homografia
    do quadro anterior para o atual, acumulada. Câmera parada (mediana < PARADO_PX) = o passo é a identidade, para o quadro
    fixo não tremer pelo ruído do rastreio. Passo sem pontos suficientes segura o anterior. No fim, suavização gaussiana.
    Devolve ([quad px por quadro], info)."""
    cv2 = _cv2()
    q0 = ordenar_quad(quad0).astype(np.float64)
    caminho = [q0.copy()]
    Hac = np.eye(3)
    ant = None
    info = {"quadros": 0, "parados": 0, "segurados": 0, "andou_px": 0.0}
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
    `orelha_esq`/`orelha_dir` = lado esquerdo/direito do QUADRO: o olho daquele lado empurrado para fora do rosto;
    `boca` = um pouco abaixo do meio da boca (onde fica o microfone)."""
    x, y, w, h = (float(v) for v in face[:4])
    olhos = sorted([(float(face[4]), float(face[5])), (float(face[6]), float(face[7]))])
    bx = (float(face[10]) + float(face[12])) / 2
    by = (float(face[11]) + float(face[13])) / 2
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


def layout_titulo(palavras: list[str], tam: int, W: int, destino) -> list[tuple[float, float]]:
    """Centros (px) das palavras do título em até 2 linhas, centradas no destino."""
    larg = [palavra_rgba(p.upper(), tam).shape[1] * 0.92 for p in palavras]
    linhas, atual, soma = [], [], 0.0
    lim = 0.86 * W
    for i, lw in enumerate(larg):
        if atual and soma + lw > lim:
            linhas.append(atual)
            atual, soma = [], 0.0
        atual.append(i)
        soma += lw
    if atual:
        linhas.append(atual)
    alt = tam * 1.12
    cx, cy = destino
    y_ini = cy - (len(linhas) - 1) * alt / 2
    out: list = [None] * len(palavras)
    for li, idx in enumerate(linhas):
        tot = sum(larg[i] for i in idx)
        x = cx - tot / 2
        for i in idx:
            out[i] = (x + larg[i] / 2, y_ini + li * alt)
            x += larg[i]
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
    voo = min(0.7, 0.45 * dur)                       # tempo de voo de cada palavra
    janela_voo = max(0.0, min(dur - voo - 0.73, 0.4 * dur))   # o título inteiro fica no ar pelo menos ~0,45 s antes de sumir
    passo = janela_voo / max(1, n - 1) if n > 1 else 0.0
    fim = 0.28
    pulsos = []
    for i, p in enumerate(palavras):
        S = np.asarray(slots[i], np.float64)
        rgba = palavra_rgba(p.upper(), tam, cor)
        t0 = 0.1 + i * passo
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
            esc = 1.0 - 0.9 * v
            al = min(1.0, max(0.0, t - i * 0.05) * 5) * (1 - _suave((u - 0.7) / 0.3) if u > 0.7 else 1.0)
            if 0.85 <= u < 1:
                pulsos.append(1 - (u - 0.85) / 0.15)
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
        self.prep: dict = {}
        self.rel: dict = {}
        self._leitores: dict = {}
        self._detector = None
        self._det_tentado = False

    def __bool__(self) -> bool:
        return bool(self.lista)

    def k_janela(self, e: dict) -> tuple[int, int]:
        """[a, b) do efeito em quadros, cortado no fim do plano anfitrião (o efeito nunca vaza para o plano seguinte)."""
        a, b = int(round(float(e["de"]) * self.FPS)), int(round(float(e["ate"]) * self.FPS))
        p = self._plano_de(e)
        if p is not None:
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
                origem = "região da direção"
            else:
                q0 = detectar_janela(primeiro)
                origem = "região achada sozinha (a área clara de quatro lados)"
            arq_c = (self.res.get(id_janela(eid)) or {}).get("arquivo")
            falta = ("nenhuma janela/tela achada no quadro" if q0 is None or not quad_valido(q0, self.W, self.H)
                     else "sem o clipe do conteúdo da tela" if not arq_c or not os.path.exists(arq_c) else None)
            if falta:
                _encerrar(quadros, rd)
                rel["decisao"] = f"{falta}: o trecho entra como gravado"
                self.prep[eid] = None
                return None
            if e.get("rastrear", True):
                caminho, inf = rastrear_quad(quadros, q0)
            else:
                _encerrar(quadros, rd)
                caminho, inf = [q0], {"quadros": 1, "parados": 0, "segurados": 0, "andou_px": 0.0}
            prep = {"caminho": caminho, "conteudo": arq_c}
            rel.update(regiao=origem, quad=[[round(float(x) / self.W, 4), round(float(y) / self.H, 4)] for x, y in q0],
                       rastreio=inf, feito=True, decisao="tela dentro da janela")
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
            rel.update(ancora=dec, ponto=[round(float(p0[0]) / self.W, 4), round(float(p0[1]) / self.H, 4)],
                       rastreio=inf, feito=True, decisao=f"palavras {'saem do' if (e.get('sentido') or 'sai') == 'sai' else 'entram no'} ponto")
        rel["quadros"] = 0
        self.prep[eid] = prep
        return prep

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

    def aplicar_janelas(self, img: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray | None]:
        """As janelas ativas no quadro k. Devolve (imagem, máscara somada das telas ou None)."""
        mt = None
        for e in self.ativos(k):
            if e["tipo"] != "janela_tela":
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
        return img, mt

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
            img = desenhar_texto_objeto(img, e, j / self.FPS, p)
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
