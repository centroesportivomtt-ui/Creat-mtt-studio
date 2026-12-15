"""estab_borda (aviso, não bloqueia): plano estabilizado sem borda preta e sem ondular.

Regra do dono (11/11/2026): vídeo tremido é estabilizado e depois se confere "que não ficou ondulando nem com borda preta".
Até aqui a montagem só media o tremor que sobrava (`jit_depois`); ninguém olhava o filme final.

Quais planos: os que a montagem diz que estabilizou (montagem.json `planos[id].estab`) e, sem esse registro, os que o EDL manda
estabilizar (`estab: "sim"`). Plano "auto" que veio do cache (a montagem não regravou a medida) não é medido; o detalhe diz quantos.

Como mede, por plano: UMA leitura do ffmpeg do trecho do filme final, em cinza a meia resolução, no máximo 2,5 s do miolo do plano, até 10 planos (os mais longos)
(sem 0,2 s de cada ponta, sem as janelas de transição/efeito do EDL, sem camada de tela cheia e sem o tremor de impacto do plano).
(a) borda: em cada lado, a faixa colada na borda que é PRETA (<= 8 de 255) ou ESTICADA (a mesma cor repetida para dentro com
    textura ao longo da borda: o que o BORDER_REPLICATE do LK deixa). Conta quando cobre >= 25% do lado com >= 4 px na saída, num
    quadro cujo miolo NÃO é escuro (mediana >= 40: cena escura de verdade não é medida) e em >= 2 quadros do plano. Se o plano
    vizinho NÃO estabilizado tem a mesma faixa no mesmo lado, ela é da fonte (tarja da gravação) e não conta.
(b) ondulação: movimento global quadro a quadro (cantos + LK + afim parcial RANSAC, a régua de montagem/planos.py) com o texto do
    overlay mascarado. Tremor residual = desvio do caminho para a média móvel de 0,5 s, em px na saída (a mesma régua do
    `jit_depois`); respiração de escala = log da escala acumulada contra a média móvel de 1 s, em px na borda do quadro.

Limiares (CHUTE inicial, calibrar em filme real): ONDA_PX 2,0 (a montagem estabiliza a partir de 1,5 px) e ESCALA_PX 3,0.

09/12 (revisão): o movimento PLANEJADO do plano não é ondulação. O zoom do `enquadre` (push 1,02, punch 1,0 -> 1,15, com o
smoothstep da montagem) é descontado quadro a quadro da escala medida antes da régua; e a média móvel usa reflexão ímpar nas
pontas, que mantém rampa (pan ou zoom constante) como rampa: antes o "edge" deixava resíduo nas pontas de janela curta e um
plano punch de 1 a 2 s sem tremor nenhum dava "ondulando".
"""
from __future__ import annotations

import math
import os
import subprocess

import numpy as np

# 15/12 (onda 3): só avisa. Calibragem nos casos reais (quadros do filme entregue e evidências do ar):
# - borda: 1 de 8 confirmada. Super Kal v6, 0 de 2 (banco preto do carro); academia p_2455ef3278 v14, 0 de 5 (camisa preta e teto
#   escuro na beira do quadro); A LINHA p_03f1398673 v19 P26 aos 56,6 s, 1 de 1 (faixa esticada de verdade na esquerda). 12,5%;
# - ondulação: não comprovada. Na academia v14 a mesma janela mede de 1 a 42 px conforme a região do quadro (prancheta e braços
#   em movimento na frente da câmera puxam o LK); a régua mede movimento de quem está em cena junto com o tremor.
# Não segura a entrega. O conserto existe: a montagem confere a própria estabilização (montagem/planos.guarda_lk e a guarda do
# vidstab: nunca borda, sem respirar) e o conserto rápido manda o plano acusado pelo LK guardado (conserto_local.reestabilizar).
# Para segurar, troque BLOQUEIO_LIGADO para True depois de a régua acertar >= 90% num gabarito.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "estab_borda", BLOQUEIO_LIGADO
PRETO = 8                # cinza (0-255) até onde o pixel é o preto do preenchimento (vinheta de cena média fica acima)
MIOLO_ESCURO = 40        # mediana do miolo abaixo disso: cena escura, a borda não se mede
BORDA_PX = 4             # profundidade mínima da faixa, em px na saída 1080
COBRE = 0.25             # fração do lado coberta pela faixa (corrida contínua)
QUADROS_BORDA = 2        # quadros do plano com a faixa
ONDA_PX = 2.0            # tremor residual (px na saída) acima disso = ondulando
ESCALA_PX = 3.0          # respiração de escala (px na borda) acima disso = ondulando
JANELA_MAX = 2.5         # segundos lidos por plano
PONTA = 0.2              # segundos fora de cada ponta do plano (transição)
MAX_PLANOS = 10          # custo: no máximo tantos planos (os mais longos)


def _planos_estab(c) -> tuple[list[dict], int, set]:
    """(planos estabilizados, quantos "auto" sem registro da montagem, ids de TODOS os estabilizados)."""
    reg = ((getattr(c, "montagem", None) or {}).get("planos") or {})
    out, sem_registro = [], 0
    for p in c.edl.get("planos") or []:
        e = p.get("estab", "auto")
        if e == "nao":
            continue
        info = reg.get(p.get("id")) or {}
        if "estab" in info:
            if info.get("estab"):
                out.append({**p, "_metodo": info.get("estab_metodo"), "_jit": info.get("jit_depois")})
        elif e == "sim":
            out.append({**p, "_metodo": None, "_jit": None})
        else:
            sem_registro += 1
    return out, sem_registro, {p["id"] for p in out}


def _excluir(c, p) -> list[tuple[float, float]]:
    """Intervalos (tempo do filme) que não entram na medida: efeitos do EDL, tela cheia e tremor de impacto do plano."""
    from motor.etapas.montagem import fx as FX
    from motor.etapas.qa.zona_segura import TELA_CHEIA
    fora = []
    for e in c.edl.get("fx") or []:
        try:
            a, b = FX.janela(e)
            fora.append((float(a) - 0.05, float(b) + 0.05))
        except Exception:  # noqa: BLE001 - efeito sem janela calculável: fica fora só o instante dele
            t = float(e.get("t", 0))
            fora.append((t - 0.3, t + 0.3))
    fora += [(float(m["de"]), float(m["ate"])) for m in c.edl.get("motion") or [] if m.get("modelo") in TELA_CHEIA]
    t0, t1 = float(p["t0"]), float(p["t1"])
    for u, du, *_ in p.get("tremor") or []:
        a = t0 + float(u) * (t1 - t0)
        fora.append((a - 0.05, a + float(du) + 0.05))
    return fora


def _janela(c, p) -> tuple[float, float] | None:
    """O maior trecho limpo do plano (sem pontas e sem os excluídos), cortado em JANELA_MAX em torno do meio."""
    a, b = float(p["t0"]) + PONTA, float(p["t1"]) - PONTA
    livres = [(a, b)]
    for x, y in sorted(_excluir(c, p)):
        nov = []
        for u, v in livres:
            if y <= u or x >= v:
                nov.append((u, v))
                continue
            if x > u:
                nov.append((u, x))
            if y < v:
                nov.append((y, v))
        livres = nov
    livres = [(u, v) for u, v in livres if v - u >= 2.0 / c.FPS]
    if not livres:
        return None
    u, v = max(livres, key=lambda j: j[1] - j[0])
    if v - u > JANELA_MAX:
        m = (u + v) / 2
        u, v = m - JANELA_MAX / 2, m + JANELA_MAX / 2
    return u, v


def ler_cinza(arq, a: float, dur: float, w: int, h: int) -> np.ndarray:
    """Quadros [a, a+dur) do vídeo, em cinza w x h (uma leitura do ffmpeg). Forma (n, h, w), uint8."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, a):.3f}", "-t", f"{max(0.01, dur):.3f}", "-i", str(arq),
                        "-an", "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=False)
    n = len(r.stdout) // (w * h)
    return np.frombuffer(r.stdout[: n * w * h], np.uint8).reshape(n, h, w)


# ---------------------------------------------------------------- (a) borda
def _corrida(b: np.ndarray) -> tuple[int, int]:
    """(tamanho, início) da maior corrida de True."""
    if not b.any():
        return 0, 0
    d = np.diff(np.concatenate(([0], b.astype(np.int8), [0])))
    ini, fim = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    j = int(np.argmax(fim - ini))
    return int(fim[j] - ini[j]), int(ini[j])


def bordas(g: np.ndarray, k: int) -> dict | None:
    """Faixas de borda num quadro cinza: {lado: {"tipo": "preta"|"esticada", "cobre": fração}}. None = miolo escuro (não mede).
    k = profundidade mínima da faixa em px deste quadro."""
    h, w = g.shape
    if float(np.median(g[h // 4: 3 * h // 4, w // 4: 3 * w // 4])) < MIOLO_ESCURO:
        return None
    ke = 2 * k                                          # esticada: o dobro da profundidade (textura que cruza a borda engana menos)
    lados = {"esquerda": g[:, : ke + 1], "direita": g[:, ::-1][:, : ke + 1], "topo": g[: ke + 1, :].T, "base": g[::-1, :][: ke + 1, :].T}
    out = {}
    for lado, s in lados.items():                       # s: (comprimento do lado, profundidade k+1), coluna 0 = a borda
        s = s.astype(np.int16)
        preto = (s[:, :k] <= PRETO).all(1)
        n, _ = _corrida(preto)
        if n >= COBRE * len(preto):
            out[lado] = {"tipo": "preta", "cobre": round(n / len(preto), 2)}
            continue
        # esticada: a mesma cor repetida para dentro (diferença <= 2 em toda a profundidade) com textura AO LONGO da borda
        const = (np.abs(np.diff(s[:, : ke + 1], axis=1)).max(1) <= 2) & ~preto
        n, i0 = _corrida(const)
        if n >= COBRE * len(const):
            ao_longo = np.abs(np.diff(s[i0:i0 + n, 0])).mean() if n > 2 else 0.0
            if ao_longo >= 2.5:
                out[lado] = {"tipo": "esticada", "cobre": round(n / len(const), 2)}
    return out


def _bordas_do_plano(quadros: np.ndarray, k: int) -> tuple[dict, int]:
    """{lado: [(i, tipo), ...]} dos quadros com faixa, e quantos quadros foram medidos (miolo não escuro)."""
    achou: dict = {}
    medidos = 0
    for i, g in enumerate(quadros):
        b = bordas(g, k)
        if b is None:
            continue
        medidos += 1
        for lado, x in b.items():
            achou.setdefault(lado, []).append((i, x["tipo"]))
    return achou, medidos


# ---------------------------------------------------------------- (b) ondulação
def _mascara_overlay(c, a: float, b: float, w: int, h: int) -> np.ndarray | None:
    """Onde o overlay (texto, chip) tem tinta em 3 quadros do trecho, dilatado: os cantos dali não contam (texto parado)."""
    d = getattr(c, "overlay_dir", None)
    if not d or not os.path.isdir(d):
        return None
    import cv2
    m = np.zeros((h, w), bool)
    for t in (a, (a + b) / 2, b):
        p = os.path.join(d, f"quadro_{round(t * c.FPS):05d}.png")
        o = cv2.imread(p, cv2.IMREAD_UNCHANGED) if os.path.exists(p) else None
        if o is not None and o.ndim == 3 and o.shape[2] == 4:
            m |= cv2.resize((o[:, :, 3] > 40).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
    if not m.any():
        return None
    return cv2.dilate(m.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0


def passos_afim(quadros: np.ndarray, livre: np.ndarray | None = None) -> np.ndarray:
    """(n-1, 3): dx, dy (px destes quadros, no centro) e log da escala de cada quadro para o seguinte. NaN = sem medida."""
    import cv2
    out = np.full((max(0, len(quadros) - 1), 3), np.nan)
    if len(quadros) < 2:
        return out
    h, w = quadros[0].shape
    mask = None if livre is None else (~livre).astype(np.uint8) * 255
    for i in range(len(quadros) - 1):
        a, b = quadros[i], quadros[i + 1]
        pts = cv2.goodFeaturesToTrack(a, 400, 0.006, 8, mask=mask)
        if pts is None or len(pts) < 12:
            continue
        q, st, _ = cv2.calcOpticalFlowPyrLK(a, b, pts, None)
        ok = st.ravel() == 1
        if ok.sum() < 8:
            continue
        M, _ = cv2.estimateAffinePartial2D(pts[ok], q[ok], method=cv2.RANSAC, ransacReprojThreshold=1.0)
        if M is None:
            continue
        ctr = M @ np.array([w / 2, h / 2, 1.0])
        out[i] = (ctr[0] - w / 2, ctr[1] - h / 2, math.log(max(1e-6, math.hypot(M[0, 0], M[1, 0]))))
    return out


def _residuo(x: np.ndarray, k: int) -> np.ndarray:
    k = max(3, min(k, len(x) // 2 * 2 - 1))
    ker = np.ones(k) / k
    if len(x) <= k // 2:                                  # curto demais para refletir: sem medida de resíduo
        return np.zeros_like(x)
    # reflexão ímpar: uma rampa (pan ou zoom planejado e constante) continua rampa nas pontas e o resíduo dela fica ~0
    return x - np.convolve(np.pad(x, (k // 2, k // 2), mode="reflect", reflect_type="odd"), ker, "valid")


def zoom_planejado(p: dict, a: float, n: int, fps: float) -> np.ndarray:
    """(n-1,): log da escala PLANEJADA de cada quadro para o seguinte, pelo `enquadre` do plano (a mesma interpolação da
    montagem). Quadro i do trecho lido = tempo a + i/fps do filme. Sem enquadre: o padrão da montagem (push 1,03)."""
    from motor.etapas.montagem.comum import interp_kf
    kf = p.get("enquadre") or [[0, 1.0, 0.5, 0.5], [1, 1.03, 0.5, 0.5]]
    t0, t1 = float(p["t0"]), float(p["t1"])
    dur = max(1e-6, t1 - t0)
    z = np.array([max(1e-6, float(interp_kf(kf, min(1.0, max(0.0, (a + i / fps - t0) / dur)))[0])) for i in range(max(0, n))])
    return np.diff(np.log(z)) if n >= 2 else np.zeros(0)


def ondulacao(passos: np.ndarray, fps: float, escala_px: float, meia_altura_px: float) -> dict | None:
    """Tremor residual (px na saída) e respiração de escala (px na borda) de um plano. None sem medida suficiente."""
    ok = ~np.isnan(passos).any(1)
    if ok.sum() < max(10, 0.6 * len(passos)):
        return None
    p = np.where(ok[:, None], passos, 0.0)
    salto = np.hypot(p[:, 0], p[:, 1]) * escala_px > 0.12 * 1080       # corte/varrida não é tremor (mesma régua da montagem)
    p[salto] = 0.0
    cam = np.cumsum(p, 0)
    k05 = round(0.5 * fps) | 1
    res = np.stack([_residuo(cam[:, j], k05) for j in range(2)], 1)
    trem = float(np.sqrt(np.mean(res[:, 0] ** 2 + res[:, 1] ** 2))) * escala_px
    esc = float(np.sqrt(np.mean(_residuo(cam[:, 2], round(fps) | 1) ** 2))) * meia_altura_px
    return {"tremor_px": round(trem, 2), "escala_px": round(esc, 2), "medidos": int(ok.sum())}


# ---------------------------------------------------------------- checagem
def _vizinhos(c, p, estab_ids: set) -> list[dict]:
    pl = sorted(c.edl.get("planos") or [], key=lambda x: float(x["t0"]))
    i = next((j for j, x in enumerate(pl) if x["id"] == p["id"]), None)
    if i is None:
        return []
    return [pl[j] for j in (i - 1, i + 1) if 0 <= j < len(pl) and pl[j]["id"] not in estab_ids]


def _faixa_da_fonte(c, p, lados: set, estab_ids: set, w2: int, h2: int, k: int) -> set:
    """Lados em que o vizinho NÃO estabilizado também tem a faixa (em metade ou mais dos quadros medidos)."""
    da_fonte = set()
    for v in _vizinhos(c, p, estab_ids):
        j = _janela(c, v)
        if j is None:
            continue
        a, b = j
        m = (a + b) / 2
        qs = ler_cinza(c.final, max(a, m - 0.5), min(1.0, b - a), w2, h2)[::5]
        ach, med = _bordas_do_plano(qs, k)
        for lado in lados:
            if med and len(ach.get(lado, [])) >= max(1, med / 2):
                da_fonte.add(lado)
    return da_fonte


def checar(c):
    planos, sem_registro, estab_ids = _planos_estab(c)
    nota_cache = f"; {sem_registro} plano(s) vindo(s) do cache sem registro de estabilização (não medidos)" if sem_registro else ""
    if not planos:
        return {"ok": True, "detalhe": "nenhum plano estabilizado: não se aplica" + nota_cache}
    planos = sorted(planos, key=lambda p: float(p["t1"]) - float(p["t0"]), reverse=True)[:MAX_PLANOS]
    w2, h2 = max(2, c.W // 2 // 2 * 2), max(2, c.H // 2 // 2 * 2)
    k = max(2, math.ceil(BORDA_PX * w2 / 1080.0))
    bordas_ruins, ondas, medidos, val = [], [], 0, []
    for p in sorted(planos, key=lambda p: float(p["t0"])):
        j = _janela(c, p)
        if j is None:
            val.append({"plano": p["id"], "medido": False, "motivo": "sem trecho limpo (transição ou efeito o plano todo)"})
            continue
        a, b = j
        qs = ler_cinza(c.final, a, b - a, w2, h2)
        if len(qs) == 0:
            val.append({"plano": p["id"], "medido": False, "motivo": "não li os quadros"})
            continue
        medidos += 1
        # jit_depois da montagem (medido no plano, antes do overlay) ao lado do nosso: é o par que calibra ONDA_PX em filme real
        item = {"plano": p["id"], "t": [round(a, 2), round(b, 2)], "metodo": p.get("_metodo"), "jit_depois_montagem": p.get("_jit")}
        ach, med = _bordas_do_plano(qs, k)
        lados = {lado for lado, xs in ach.items() if len(xs) >= QUADROS_BORDA}
        if lados:
            fonte = _faixa_da_fonte(c, p, lados, estab_ids, w2, h2, k)
            if fonte:
                item["faixa_da_fonte"] = sorted(fonte)
            lados -= fonte
        if lados:
            primeiro = min(i for lado in lados for i, _ in ach[lado])
            t_ev = a + primeiro / c.FPS
            tipos = sorted({tp for lado in lados for _, tp in ach[lado]})
            item["borda"] = {"lados": sorted(lados), "tipo": tipos, "quadros": max(len(ach[lado]) for lado in lados), "t": round(t_ev, 2)}
            bordas_ruins.append((t_ev, p["id"], sorted(lados), tipos))
        item["quadros_borda_medidos"] = med
        # ondulação, em 1/4 da resolução (cantos e LK em 270x480 bastam para movimento global)
        g4 = qs[:, ::2, ::2]
        livre = _mascara_overlay(c, a, b, g4.shape[2], g4.shape[1])
        # px medidos em 1/4 -> px de uma saída de 1080 de largura (a régua de jit_depois)
        passos = passos_afim(g4, livre)
        if len(passos):
            passos[:, 2] -= zoom_planejado(p, a, len(g4), c.FPS)   # o zoom do enquadre (push/punch) é planejado, não ondulação
        on = ondulacao(passos, c.FPS, escala_px=1080.0 / g4.shape[2], meia_altura_px=c.H / 2 * 1080.0 / c.W)
        if on is not None:
            item["ondulacao"] = on
            if on["tremor_px"] > ONDA_PX or on["escala_px"] > ESCALA_PX:
                ondas.append((a + (b - a) / 2, p["id"], on))
        val.append(item)
    evid = []
    if bordas_ruins:
        t_ev, pid, lados, _ = bordas_ruins[0]
        q = c.quadro(t_ev)
        if q is not None:
            import cv2
            H, W = q.shape[:2]
            esp = max(6, W // 90)
            for lado in lados:
                x0, y0, x1, y1 = {"esquerda": (0, 0, esp, H), "direita": (W - esp, 0, W, H),
                                  "topo": (0, 0, W, esp), "base": (0, H - esp, W, H)}[lado]
                cv2.rectangle(q, (x0, y0), (x1 - 1, y1 - 1), (0, 0, 255), 3)
            evid.append(c.salvar_quadro(q, f"estab_borda_{pid}.jpg"))
    if ondas:
        t_ev, pid, _ = max(ondas, key=lambda x: max(x[2]["tremor_px"] / ONDA_PX, x[2]["escala_px"] / ESCALA_PX))
        q = c.quadro(t_ev)
        if q is not None:
            evid.append(c.salvar_quadro(q, f"estab_onda_{pid}.jpg"))
    partes = []
    if bordas_ruins:
        partes.append(f"borda {'/'.join(sorted({t for *_, ts in bordas_ruins for t in ts}))} em {len(bordas_ruins)} plano(s): "
                      + ", ".join(f"{t:.1f} s".replace(".", ",") for t, *_ in bordas_ruins[:5]))
    if ondas:
        partes.append(f"ondulando em {len(ondas)} plano(s): "
                      + ", ".join(f"{t:.1f} s ({max(o['tremor_px'], o['escala_px']):.1f} px)".replace(".", ",") for t, _, o in ondas[:5]))
    ok = not partes
    det = "; ".join(partes) if partes else f"{medidos} plano(s) estabilizado(s) conferido(s): sem borda e sem ondular"
    return {"ok": ok, "valor": {"planos": val, "limiares": {"onda_px": ONDA_PX, "escala_px": ESCALA_PX, "borda_px": BORDA_PX}},
            "detalhe": det + nota_cache, "evidencia": evid}
