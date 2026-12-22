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
                out.append({**p, "_metodo": info.get("estab_metodo"), "_jit": info.get("jit_depois"),
                            "_melhor": bool((info.get("estab_guarda") or {}).get("escolha"))})
        elif e == "sim":
            out.append({**p, "_metodo": None, "_jit": None})
        else:
            sem_registro += 1
    return out, sem_registro, {p["id"] for p in out}


def ids_sem_registro(c) -> list[str]:
    """17/12 (onda 12): os planos "auto" que vieram do cache sem registro de estabilização (não medidos). Vão no relatório para o
    conserto saber quais são (a montagem desta onda refaz e mede o clipe sem registro; ver montagem/planos.refazer_sem_registro)."""
    reg = ((getattr(c, "montagem", None) or {}).get("planos") or {})
    return [p["id"] for p in c.edl.get("planos") or [] if p.get("estab", "auto") == "auto" and "estab" not in (reg.get(p.get("id")) or {})]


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
    return fora + tremor_do_plano(p)


def tremor_do_plano(p) -> list[tuple[float, float]]:
    """As janelas (tempo do filme) do tremor de impacto do próprio plano (`p.tremor`), que não entram na medida."""
    t0, t1 = float(p["t0"]), float(p["t1"])
    fora = []
    for u, du, *_ in p.get("tremor") or []:
        a = t0 + float(u) * (t1 - t0)
        fora.append((a - 0.05, a + float(du) + 0.05))
    return fora


def _janela(c, p) -> tuple[float, float] | None:
    """O maior trecho limpo do plano (sem pontas e sem os excluídos), cortado em JANELA_MAX em torno do meio."""
    return janela_do_plano(p, c.FPS, _excluir(c, p))


def janela_do_plano(p, fps: float, fora: list) -> tuple[float, float] | None:
    """16/12 (fecho da onda 7): o trecho que a conferência mede, como função pura (a montagem mede a saída do plano no MESMO
    trecho: planos.medir_saida). `fora` = intervalos excluídos (tempo do filme)."""
    a, b = float(p["t0"]) + PONTA, float(p["t1"]) - PONTA
    livres = [(a, b)]
    for x, y in sorted(fora):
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
    livres = [(u, v) for u, v in livres if v - u >= 2.0 / fps]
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


# 16/12 (onda 7): a faixa PRETA do preenchimento é geométrica (a beira do quadro estabilizado: uma reta, inclinada se houver giro,
# e rasa: a folga do zoom da estabilização é de no máximo ~7% de cada lado, e a montagem recusa qualquer preenchimento). Objeto
# escuro de cena colado na beira (banco preto do carro, camisa preta) entra fundo no quadro e tem contorno torto. Super Kal v9:
# "borda preta na base" em P01 (2,9 s) e P02 (6,4 s) era o banco do carro: no quadro 10 da janela de P01 o preto ocupa 160 px
# da base (de 540) e a profundidade dele vai de 8 px a mais de 40 px (a metade das colunas passa de 40 px), contorno do encosto;
# o preenchimento nunca tem essa forma. Num quadro (53) o encosto fica reto, mas em diagonal: 73 px de fundo numa ponta e 8 na
# outra em 136 px (inclinação 0,48); a cunha do giro que sobra tem no máximo ~0,03. Antes contava como borda (a calibragem de 15/12 já tinha visto o banco do carro: 0 de 2).
# 16/12 (fecho da onda 7; revisão: "a régua da borda foi afrouxada além do caso do banco"): a 1a versão descartava a faixa
# INTEIRA quando um objeto escuro encostava no mesmo lado (o ajuste de UMA reta em todas as colunas), quando a faixa passava de
# 8% do lado ou quando a cunha passava de ~3°: banco + faixa reta de 6 px na esquerda inteira, faixa de 80 px na base e cunha de
# 4° deixavam de ser vistas. Agora a reta é ROBUSTA (RANSAC determinístico): conta como preenchimento o maior trecho CONTÍNUO de
# colunas que cai numa reta rasa e quase paralela à beira, se ele cobrir >= COBRE do lado; as colunas do objeto (fundas, de
# contorno torto, ou que passam do fim da janela medida) ficam fora da reta e não derrubam a faixa que existe ao lado delas.
# O banco sozinho (contorno de 8 a 40+ px, ou reto mas a 0,48 de inclinação) não tem 25% do lado numa reta: continua fora.
PRETO_FUNDO = 0.15       # fração do lado até onde se mede a profundidade do preto (a folga do zoom da estabilização é < 9%)
RETA_PX = 1.5            # desvio (px deste quadro) do contorno do preto para a reta: acima disso é contorno de objeto
INCLINA_MAX = 0.12       # inclinação máxima da reta (~7°): a cunha do giro que sobra; o encosto do banco em diagonal (0,48) passa disso
RANSAC_N = 240           # pares de colunas sorteados (semente fixa: a mesma resposta sempre)


def faixa_reta(prof: np.ndarray, fundo: int, preto: np.ndarray) -> tuple[int, int, int, float, float]:
    """(colunas na reta, primeira, última, inclinação, intercepto) da melhor reta rasa (inclinação <= INCLINA_MAX, o preto acabando
    antes do fim da janela `fundo`) no perfil de profundidade `prof` (uma coluna por posição ao longo do lado), contando só as
    colunas pretas (`preto`). Sem reta: (0, -1, -1, 0, 0)."""
    prof = np.asarray(prof, np.float64)
    x = np.arange(len(prof), dtype=np.float64)
    ok = np.asarray(preto, bool) & (prof < fundo * 0.9)    # a faixa acaba dentro da janela medida
    idx = np.flatnonzero(ok)
    if len(idx) < 2:
        return 0, -1, -1, 0.0, 0.0
    cands = [(0.0, float(np.median(prof[ok])))]
    a, b = np.polyfit(x[ok], prof[ok], 1)
    cands.append((float(a), float(b)))
    rng = np.random.default_rng(0)
    for _ in range(RANSAC_N):
        i, j = rng.choice(idx, 2, replace=False)
        a = (prof[j] - prof[i]) / (j - i)
        cands.append((float(a), float(prof[i] - a * i)))
    melhor = (0, -1, -1, 0.0, 0.0)
    for a, b in cands:
        if abs(a) > INCLINA_MAX:
            continue
        reta = a * x + b
        na = np.flatnonzero(ok & (np.abs(prof - reta) <= np.maximum(RETA_PX, 0.1 * np.abs(reta))))
        if len(na) > melhor[0]:
            melhor = (len(na), int(na[0]), int(na[-1]), a, b)
    return melhor


def preenchimento(s: np.ndarray, k: int) -> bool:
    """`s` (comprimento do LADO inteiro, profundidade medida), coluna 0 = a beira; `k` = profundidade mínima da faixa. True quando
    o preto tem a forma do preenchimento da estabilização: >= COBRE do lado numa reta rasa e quase paralela à beira
    (`faixa_reta`), e a reta ou atravessa o lado (o deslocamento: a faixa vai de canto a canto, mesmo com um objeto escuro no
    meio dela) ou afina até sumir no fim que fica dentro do lado (a cunha do giro). Faixa reta que acaba de repente no meio do
    lado, funda, é a beirada de um objeto (o encosto do banco, uma camisa preta)."""
    L = len(s)
    if L < 3:
        return True
    claro = s > PRETO
    prof = np.where(claro.any(1), claro.argmax(1), s.shape[1]).astype(np.float64)
    n, ini, fim, a, b = faixa_reta(prof, s.shape[1], prof >= k)
    if n < COBRE * L:
        return False
    if fim - ini + 1 >= 0.9 * L:
        return True
    rasa, canto = 3 * k, 0.02 * L

    def segue(i: int, passo: int) -> bool:
        """A faixa continua por baixo de um objeto escuro além desta ponta (as colunas seguintes são pretas e mais fundas que a
        reta): o banco escondendo o começo da faixa no canto."""
        viz = [c for c in range(i + passo, i + passo * 4, passo) if 0 <= c < L]
        return bool(viz) and all(prof[c] >= k and prof[c] > a * c + b + RETA_PX for c in viz)
    return ((ini <= canto or a * ini + b <= rasa or segue(ini, -1))
            and (fim >= L - 1 - canto or a * fim + b <= rasa or segue(fim, 1)))


def bordas(g: np.ndarray, k: int) -> dict | None:
    """Faixas de borda num quadro cinza: {lado: {"tipo": "preta"|"esticada", "cobre": fração}}. None = miolo escuro (não mede).
    k = profundidade mínima da faixa em px deste quadro."""
    h, w = g.shape
    if float(np.median(g[h // 4: 3 * h // 4, w // 4: 3 * w // 4])) < MIOLO_ESCURO:
        return None
    ke = 2 * k                                          # esticada: o dobro da profundidade (textura que cruza a borda engana menos)
    fundo_h, fundo_w = max(ke + 1, int(PRETO_FUNDO * h)), max(ke + 1, int(PRETO_FUNDO * w))
    lados = {"esquerda": g[:, :fundo_w], "direita": g[:, ::-1][:, :fundo_w], "topo": g[:fundo_h, :].T, "base": g[::-1, :][:fundo_h, :].T}
    out = {}
    for lado, s in lados.items():                       # s: (comprimento do lado, profundidade), coluna 0 = a borda
        s = s.astype(np.int16)
        preto = (s[:, :k] <= PRETO).all(1)
        n, i0 = _corrida(preto)
        if n >= COBRE * len(preto) and preenchimento(s, k):
            out[lado] = {"tipo": "preta", "cobre": round(n / len(preto), 2)}
            continue
        s = s[:, : ke + 1]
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


def ondulacao(passos: np.ndarray, fps: float, escala_px: float, meia_altura_px: float, marcas: list | None = None) -> dict | None:
    """Tremor residual (px na saída) e respiração de escala (px na borda) de um plano. None sem medida suficiente.
    `marcas` (22/12, a montagem comparando saídas do MESMO trecho): lista vazia recebe onde a gravação tem gesto; lista cheia impõe
    essas marcas, em vez de achar outras em cada saída (o gesto no limiar aparecia numa e sumia na outra, e a nota pulava)."""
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
    k1 = round(fps) | 1
    res_e = _residuo(cam[:, 2], k1)
    esc = float(np.sqrt(np.mean(res_e ** 2))) * meia_altura_px
    out = {"tremor_px": round(trem, 2), "escala_px": round(esc, 2), "medidos": int(ok.sum())}
    if marcas is not None and not marcas and trem <= ONDA_PX and esc <= ESCALA_PX:
        marcas += [np.zeros(len(p), bool), np.zeros(len(p), bool)]     # gravação já no limite: nada a descontar nas outras
    if marcas or trem > ONDA_PX or esc > ESCALA_PX:                    # 22/12: o que é gesto de quem grava, dito ao lado
        gx, ge = marcas or (gestos(p[:, :2] * escala_px, fps, GESTO_PX), gestos(p[:, 2:3], fps, GESTO_ESCALA))
        if marcas is not None and not marcas:
            marcas += [gx, ge]
        if gx.any() or ge.any():
            rx = _com_gesto(cam[:, :2], res, gx, k05, k05)
            re_ = _com_gesto(cam[:, 2:3], res_e[:, None], ge, k1, k05)
            out["gesto"] = {"tremor_px": round(float(np.sqrt(np.mean((rx ** 2).sum(1)))) * escala_px, 2),
                            "escala_px": round(float(np.sqrt(np.mean(re_ ** 2))) * meia_altura_px, 2),
                            "anda": int(gx.sum()), "aproxima": int(ge.sum())}
    return out


# 22/12 (filme do açougue, p_484280532a v3: P26 com 171 px de escala, P42 81 px, P15 35 px): a régua acima mede TODO movimento da
# câmera, também o que quem grava FEZ DE PROPÓSITO. Medido em gravação crua do mesmo tipo (celular no supermercado, sem
# estabilizar): aproximar de 1x para 2x em 12 quadros dá 197 px de «escala» e virar a câmera para outra pessoa dá 48 px de
# «tremor», com o caminho liso quadro a quadro. Nenhum estabilizador tira isso (nem deve: a panorâmica é da cena). As medidas de
# sempre ficam iguais; quando o plano tem um gesto desses, vai ao lado a mesma conta com o gesto descontado (`gesto`), e é ela que
# diz se o plano ondula. Gesto = numa janela de 0,3 s a câmera anda GESTO_PX (ou GESTO_ESCALA) quase só para um lado e FICA lá
# (a posição de meio segundo antes e depois muda pelo menos isso): balanço de mão volta, gesto não. Dentro do gesto o desvio é
# medido contra a curva suave dele (polinômio local de 3o grau), então o tremor DURANTE a panorâmica continua contando.
GESTO_PX = 40.0          # px na saída de 1080 andados em 0,3 s
GESTO_ESCALA = 0.05      # log da escala (5%) em 0,3 s
GESTO_COERENTE = 0.85    # quanto do movimento da janela vai para o mesmo lado (1 = tudo)
FUNDO_MEDIDO_MIN = 0.9   # parte dos quadros em que o fundo precisa ser seguido para a medida dele valer


def gestos(passos: np.ndarray, fps: float, minimo: float) -> np.ndarray:
    """Função pura: (n,) bool, os passos que fazem parte de um movimento proposital. `passos` = (n, d) na unidade de `minimo`."""
    p = np.asarray(passos, np.float64).reshape(len(passos), -1)
    n, w, meio = len(p), max(3, round(0.3 * fps)), max(3, round(0.5 * fps))
    fora = np.zeros(n, bool)
    if n < w + 2:
        return fora
    pos = np.vstack([np.zeros((1, p.shape[1])), np.cumsum(p, 0)])         # n + 1 posições
    tam = np.concatenate([[0.0], np.cumsum(np.linalg.norm(p, axis=1))])
    for i in range(0, n - w + 1):
        anda = float(np.linalg.norm(pos[i + w] - pos[i]))
        if anda < minimo or anda < GESTO_COERENTE * (tam[i + w] - tam[i]):
            continue
        antes, depois = pos[max(0, i - meio):i + 1].mean(0), pos[i + w:i + w + meio + 1].mean(0)
        if float(np.linalg.norm(depois - antes)) >= minimo:
            fora[i:i + w] = True
    return fora


def _curva(x: np.ndarray, k: int) -> np.ndarray:
    """Desvio de `x` para o polinômio local de 3o grau na janela de `k` quadros (a curva suave de um gesto)."""
    from scipy.signal import savgol_filter
    k = min(k, (len(x) - 1) // 2 * 2 + 1)
    return x - savgol_filter(x, k, 3, mode="interp") if k >= 5 else np.zeros_like(x)


def _com_gesto(cam: np.ndarray, res: np.ndarray, marca: np.ndarray, k: int, k_curva: int) -> np.ndarray:
    """O resíduo de sempre, trocado pelo desvio da curva do gesto onde ele alcança (a média móvel espalha o gesto por meia janela)."""
    if not marca.any():
        return res
    h = k // 2
    # 22/12 (p_484280532a v5, P03 e P42, 21 quadros): com a janela maior que o plano, o modo "same" devolve o tamanho da JANELA, e a
    # montagem caía. A conta inteira, recortada no tamanho do plano, é a mesma em plano comprido e certa em plano curto
    perto = np.convolve(marca.astype(float), np.ones(2 * h + 1))[h:h + len(marca)] > 0
    out = res.copy()
    for j in range(cam.shape[1]):
        out[perto, j] = _curva(cam[:, j], k_curva)[perto]
    return out


def passos_fundo(quadros: np.ndarray, livre: np.ndarray | None = None) -> np.ndarray:
    """O mesmo que `passos_afim`, seguindo o FUNDO (motor/etapas/rastro_fundo): gente grande em cena não puxa a medida."""
    import cv2

    from motor.etapas.rastro_fundo import RastroFundo
    out = np.full((max(0, len(quadros) - 1), 3), np.nan)
    if len(quadros) < 2:
        return out
    h, w = quadros[0].shape
    r = RastroFundo(cv2, w, h, livre=livre)
    for i in range(len(quadros) - 1):
        m = r.passo(np.ascontiguousarray(quadros[i]), np.ascontiguousarray(quadros[i + 1]))
        if m is not None:
            out[i] = (m[0], m[1], m[3])
    return out


def medir_ondulacao(g4: np.ndarray, livre: np.ndarray | None, zoom: np.ndarray, fps: float, meia_altura_px: float,
                    marcas: dict | None = None, passos: np.ndarray | None = None) -> dict | None:
    """A ondulação de um plano (quadros em 1/4 da resolução), a da conferência e a da montagem: a régua de sempre (`passos_afim`) e,
    em `fundo`, a mesma conta seguindo só o fundo. `zoom` = o zoom planejado do enquadre, descontado das duas.
    `marcas` = as marcas de gesto de cada leitura (ver `ondulacao`); `passos` = os de `passos_afim`, se quem chama já mediu."""
    escala = 1080.0 / g4.shape[2]

    def mede(passos, qual):
        if len(passos):
            passos[:, 2] -= zoom
        m = None if marcas is None else marcas.setdefault(qual, [])
        return ondulacao(passos, fps, escala_px=escala, meia_altura_px=meia_altura_px, marcas=m)
    on = mede(passos_afim(g4, livre) if passos is None else passos.copy(), "cheia")
    fundo = mede(passos_fundo(g4, livre), "fundo")
    if on is None:
        return fundo
    # parede lisa: o fundo se perde em muitos quadros e a conta dele não prova nada; fica a régua de sempre
    return {**on, "fundo": fundo} if fundo and fundo["medidos"] >= FUNDO_MEDIDO_MIN * (len(g4) - 1) else on


def que_vale(on: dict) -> dict:
    """A medida que diz se o plano ondula: a do fundo quando existe (a de sempre segue quem se mexe em cena), com o gesto de quem
    grava descontado."""
    x = on.get("fundo") or on
    return x.get("gesto") or x


def ondula(on: dict | None) -> bool:
    if not on:
        return False
    x = que_vale(on)
    return float(x.get("tremor_px") or 0) > ONDA_PX or float(x.get("escala_px") or 0) > ESCALA_PX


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
        return {"ok": True, "detalhe": "nenhum plano estabilizado: não se aplica" + nota_cache,
                **({"valor": {"planos": [], "sem_registro": ids_sem_registro(c)[:40]}} if sem_registro else {})}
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
        # 22/12: a montagem já mediu e escolheu a melhor saída deste plano? (o conserto não refaz o que não tem saída melhor)
        item["melhor_medida"] = bool(p.get("_melhor"))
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
        # o zoom do enquadre (push/punch) é planejado, não ondulação
        on = medir_ondulacao(g4, livre, zoom_planejado(p, a, len(g4), c.FPS), c.FPS, c.H / 2 * 1080.0 / c.W)
        if on is not None:
            item["ondulacao"] = on
            if ondula(on):                                             # 22/12: o gesto de quem grava não é ondulação
                ondas.append((a + (b - a) / 2, p["id"], que_vale(on)))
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
    return {"ok": ok, "valor": {"planos": val, "limiares": {"onda_px": ONDA_PX, "escala_px": ESCALA_PX, "borda_px": BORDA_PX},
                                **({"sem_registro": ids_sem_registro(c)[:40]} if sem_registro else {})},
            "detalhe": det + nota_cache, "evidencia": evid}
