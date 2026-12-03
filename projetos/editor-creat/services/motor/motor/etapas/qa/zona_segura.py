"""zona_segura: todo texto do overlay fica dentro da zona segura do Reels (topo 285, base 440, direita 120, esquerda 60 px).

Mede o alfa REAL dos quadros do overlay (amostra a cada 3 quadros) nos instantes em que só há camadas de texto no ar
(legenda, chip, gancho, rótulo, selo...). Camadas de tela cheia (fecho, fundo, transição, HUD) ficam fora da medida.
Tolerância de 16 px (sombra do texto e cantoneiras do chip, que o kit encosta no limite). Evidência: o quadro do pior caso com a zona desenhada.
Estilo cinema (01/12/2026): `legenda_cinema` e `chip_serie` são TEXTO e ficam fora de TELA_CHEIA, medidos como qualquer legenda.
O véu atrás da legenda (alfa <= 0,26) e o fundo translúcido do chip (alfa 0,66) ficam abaixo do limite de alfa da medida (> 200
de 255): só a letra conta.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ID, BLOQUEIA = "zona_segura", True
ZONA = {"topo": 285, "base": 440, "direita": 120, "esquerda": 60}
# cartao_tipo (placa creme opaca) e moldura_cartao (placa creme com janela, alfa médio ~0,47, abaixo do CHEIO) são
# grafismo de tela cheia: medidos como texto, toda moldura reprovava o filme (53 de ~60 quadros "fora", 01/12/2026).
# O texto deles tem a regra "seguro" própria no kit (checar.cjs).
TELA_CHEIA = {"fecho", "fecho2", "vitrine", "fundo", "transicao", "hud", "abas", "heroi", "camadas", "pilha", "stats", "papel",
              "cartao_tipo", "moldura_cartao"}
# formato "problema que é dom" (01/12/2026): cartão de número, cartão de relógio e contorno empilhado são placas opacas de
# tela cheia (o texto deles tem "seguro" no kit). palavra_tela e palavra_cores ficam POR CIMA DA CENA: são texto, medidos aqui.
TELA_CHEIA |= {"cartao_numero", "cartao_relogio", "palavra_contorno"}
# fecho_logo (02/12/2026): véu de tela cheia com a logo animada; o CTA dele tem "seguro" próprio no kit (checar.cjs)
TELA_CHEIA |= {"fecho_logo"}
# minimapa da rota (01/12/2026) é TEXTO (nomes, hora): fica fora de TELA_CHEIA e é medido aqui; o fundo dele tem alfa 0,74 (< 200/255).
TOL = 16
CHEIO = 0.95        # quadro com >= 95% do overlay opaco é tela cheia (preto inicial, cartão): não há texto "fora" a medir


def threads_png() -> int:
    """Threads da leitura dos PNG da conferência: EDITOR_QA_PNG_THREADS (padrão 6), nunca mais que os núcleos da cota."""
    from motor.etapas.montagem.comum import nucleos
    try:
        n = int(os.environ.get("EDITOR_QA_PNG_THREADS") or 6)
    except ValueError:
        n = 6
    return max(1, min(n, nucleos()))


def caixa_png(p: str):
    """Caixa (x0, y0, x1, y1) do alfa > 200 do PNG do kit; None sem alfa, sem texto ou tela cheia (>= CHEIO opaco)."""
    import cv2
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if o is None or o.ndim < 3 or o.shape[2] < 4:
        return None
    a = o[:, :, 3] > 200
    ys, xs = np.where(a.any(1))[0], np.where(a.any(0))[0]
    if a.mean() >= CHEIO:          # caixa = quadro inteiro sempre reprovaria: é grafismo de tela cheia
        ys = xs = []
    return None if len(ys) == 0 else (int(xs[0]), int(ys[0]), int(xs[-1]), int(ys[-1]))


def checar(c):
    import cv2
    d = c.overlay_dir
    if not d or not os.path.isdir(d):
        tem_texto = bool(c.edl.get("motion")) or bool((c.edl.get("legendas") or {}).get("palavras"))
        return {"ok": not tem_texto, "bloqueia": tem_texto, "detalhe": "overlay indisponível para medir" if tem_texto else "sem overlay (nada a conferir)"}
    mot = c.edl.get("motion", []) or []
    W, H = c.W, c.H
    x0, x1 = ZONA["esquerda"] - TOL, W - ZONA["direita"] + TOL
    y0, y1 = ZONA["topo"] - TOL, H - ZONA["base"] + TOL
    piores, medidos = [], 0
    # 02/12 (QA mais rápido, mesma medida): primeiro a lista dos quadros medidos (mesma amostra a cada 3, mesma regra de tela
    # cheia), depois a caixa de cada PNG (um por inode) em várias threads (imread e numpy soltam o GIL), e por fim a mesma
    # comparação, na mesma ordem. O resultado é o de antes, quadro a quadro (teste: test_qa_rapido.py).
    amostra = []
    for n in range(0, int(round(c.edl["duracao"] * c.FPS)), 3):
        t = n / c.FPS
        ativos = [m for m in mot if m["de"] <= t < m["ate"]]
        if any(m["modelo"] in TELA_CHEIA for m in ativos):
            continue
        p = os.path.join(d, f"quadro_{n:05d}.png")
        if not os.path.exists(p):
            continue
        amostra.append((n, os.stat(p).st_ino, p))
    por_ino: dict = {}
    for _n, ino, p in amostra:
        por_ino.setdefault(ino, p)
    with ThreadPoolExecutor(max_workers=threads_png(), thread_name_prefix="qa-zona") as ex:
        cache = dict(zip(por_ino.keys(), ex.map(caixa_png, por_ino.values())))
    for n, ino, _p in amostra:
        bb = cache[ino]
        if bb is None:
            continue
        medidos += 1
        fora = max(x0 - bb[0], bb[2] - x1, y0 - bb[1], bb[3] - y1)
        if fora > 0:
            piores.append((fora, n, bb))
    if not piores:
        return {"ok": True, "valor": {"quadros_medidos": medidos}, "detalhe": f"{medidos} quadros com texto medidos, tudo dentro da zona"}
    piores.sort(reverse=True)
    fora, n, bb = piores[0]
    q = c.quadro(n / c.FPS)
    evid = []
    if q is not None:
        cv2.rectangle(q, (ZONA["esquerda"], ZONA["topo"]), (W - ZONA["direita"], H - ZONA["base"]), (0, 255, 0), 3)
        cv2.rectangle(q, bb[:2], bb[2:], (0, 0, 255), 3)
        evid.append(c.salvar_quadro(q, f"zona_{n:05d}.jpg"))
    return {"ok": False, "valor": {"quadros_fora": len(piores), "pior_px": int(fora), "pior_t": round(n / c.FPS, 2), "caixa": list(bb)},
            "detalhe": f"{len(piores)} quadro(s) com texto fora da zona; pior {fora} px em {n / c.FPS:.2f} s", "evidencia": evid}
