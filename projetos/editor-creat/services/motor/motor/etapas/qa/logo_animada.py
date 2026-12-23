"""logo_animada (aviso, não bloqueia): a logo entra animada, nunca surge inteira e fica parada.

Regra do dono (02/12/2026): "a logo entra SEMPRE animada ... nunca parada". logo_100 confere o arquivo (vetor) e salva o quadro a
100%; esta confere o MOVIMENTO da entrada.

Onde: cada camada com logo que logo_100 acha (`_usos`: fecho, fecho2, fecho_logo, `logo`/`logo_cliente`/`logo_parceiro`), da
entrada da camada até o pouso dela (+0,3 s). Região da logo pelo desenho do kit (fecho_logo: centro em y_logo, largura
larguraLogo; fecho2: topo 815 px; fecho: 30% da altura, ou o topo com a logo do cliente); outra camada: o quadro inteiro.
Quadros: os PNG do overlay (só as camadas do kit, sem o vídeo por baixo), em cinza pré-multiplicado pelo alfa, a 1/4 da
resolução; sem overlay, o filme final.
Medida: L = pixels da região que mudam forte (> 40 de 255) entre o quadro de ANTES da camada e o pouso (onde a logo está).
d_i = mudança média em L de um quadro para o seguinte. A entrada é animada quando a mudança se espalha por >= 4 quadros
(> 4% da mudança total cada) e nenhum quadro sozinho leva >= 85% dela; ou, se ela surge de uma vez, quando continua se mexendo
depois (respira) em metade ou mais dos quadros seguintes. Logo que aparece num quadro só e fica parada: aviso.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ID, BLOQUEIA = "logo_animada", False
FORTE = 40.0             # mudança (0-255) que marca o pixel da logo
PARTE = 0.04             # fração da mudança total que conta como "movimento" num quadro
QUADROS_MIN = 4          # quadros com movimento para a entrada contar como animada
SALTO_MAX = 0.85         # um quadro só com >= 85% da mudança = surgiu de uma vez
DEPOIS = 0.3             # segundos lidos depois do pouso
L_MIN = 60               # pixels (a 1/4) de logo para valer a medida


def _caixa(m: dict, W: int, H: int) -> tuple[int, int, int, int] | None:
    """(x0, y0, x1, y1) da logo na saída, pelo desenho do kit (coordenadas de 1080x1920 escaladas). None = quadro inteiro."""
    p = m.get("props") or {}
    sx, sy = W / 1080.0, H / 1920.0
    mod = m.get("modelo")
    if mod == "fecho_logo":
        w = min(float(p.get("larguraLogo") or 800), 900.0)
        cy = 1920 * float(p.get("y_logo", 0.40))
        caixa = (540 - 0.55 * w, cy - 0.30 * w, 540 + 0.55 * w, cy + 0.30 * w)
    elif mod == "fecho2":
        w = float(p.get("larguraLogo") or 800)
        caixa = (540 - 0.55 * w, 815 - 0.10 * w, 540 + 0.55 * w, 815 + 0.40 * w)
    elif mod == "fecho":
        if p.get("logo_cliente"):
            hc = float(p.get("alturaCliente") or (340 if p.get("logo_parceiro") else 430))
            cy = 285 + 20 + hc / 2
            caixa = (40, cy - 0.6 * hc, 1040, cy + 0.6 * hc)
        else:
            w = float(p.get("larguraLogo") or 620)
            cy, meia = 1920 * float(p.get("yLogo") or 0.30), min(0.35 * w, 0.5 * float(p.get("alturaLogo") or 1e9))
            caixa = (540 - 0.55 * w, cy - meia, 540 + 0.55 * w, cy + meia)
    else:
        return None
    x0, y0, x1, y1 = caixa
    return (max(0, int(x0 * sx)), max(0, int(y0 * sy)), min(W, int(x1 * sx)), min(H, int(y1 * sy)))


def _png_cinza(p: str, w: int, h: int):
    import cv2
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED) if os.path.exists(p) else None
    if o is None:
        return None
    if o.ndim == 3 and o.shape[2] == 4:
        g = cv2.cvtColor(o[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) * (o[:, :, 3].astype(np.float32) / 255.0)
    else:
        g = cv2.cvtColor(o[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32) if o.ndim == 3 else o.astype(np.float32)
    return cv2.resize(g, (w, h), interpolation=cv2.INTER_AREA)


def quadros_camada(c, n0: int, n1: int, w: int, h: int) -> tuple[np.ndarray, str]:
    """Quadros n0..n1 (inclusive) em cinza w x h: do overlay quando há, senão do filme final."""
    d = getattr(c, "overlay_dir", None)
    if d and os.path.isdir(d):
        caminhos = [os.path.join(d, f"quadro_{n:05d}.png") for n in range(n0, n1 + 1)]
        por_ino: dict = {}
        chaves = []
        for p in caminhos:
            k = os.stat(p).st_ino if os.path.exists(p) else p
            chaves.append(k)
            por_ino.setdefault(k, p)
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="qa-logo") as ex:
            lidos = dict(zip(por_ino.keys(), ex.map(lambda p: _png_cinza(p, w, h), por_ino.values())))
        fs = [lidos[k] for k in chaves]
        if sum(f is not None for f in fs) >= 0.8 * len(fs):
            ult = next((f for f in fs if f is not None), np.zeros((h, w), np.float32))
            out = []
            for f in fs:                                  # quadro que falta repete o anterior (não inventa movimento)
                ult = f if f is not None else ult
                out.append(ult)
            return np.stack(out), "overlay"
    from motor.etapas.qa.estab_borda import ler_cinza
    # meio quadro antes: o -ss do ffmpeg pega o 1o quadro com tempo >= o pedido, e n0/FPS arredondado a 3 casas pularia o n0
    q = ler_cinza(c.final, (n0 - 0.5) / c.FPS, (n1 - n0 + 1) / c.FPS, w, h).astype(np.float32)
    return q[: n1 - n0 + 1], "filme"


def medir_entrada(qs: np.ndarray, i_pouso: int, caixa=None) -> dict | None:
    """Mede a entrada da logo numa pilha de quadros cinza (o 0 é de ANTES da camada). None = não achou a logo."""
    if len(qs) < 3:
        return None
    i_pouso = max(1, min(i_pouso, len(qs) - 1))
    reg = np.zeros(qs.shape[1:], bool)
    if caixa is None:
        reg[:] = True
    else:
        x0, y0, x1, y1 = caixa
        reg[y0:y1, x0:x1] = True
    L = (np.abs(qs[i_pouso] - qs[0]) > FORTE) & reg
    if L.sum() < L_MIN:
        return None
    total = float(np.abs(qs[i_pouso] - qs[0])[L].mean())
    d = np.array([float(np.abs(qs[i] - qs[i - 1])[L].mean()) for i in range(1, len(qs))])
    ate = d[:i_pouso]
    soma = float(ate.sum()) or 1e-9
    mov = int((ate > PARTE * total).sum())
    salto = float(ate.max() / soma)
    depois = d[i_pouso:]
    i_surge = int(np.argmax(ate))
    resto = d[i_surge + 1:]
    respira = bool(len(resto) >= 3 and (resto > 0.01 * total).mean() >= 0.5)
    animada = (mov >= QUADROS_MIN and salto < SALTO_MAX) or respira
    return {"animada": animada, "quadros_em_movimento": mov, "maior_salto": round(salto, 2), "respira_depois": respira,
            "mudanca_total": round(total, 1), "pixels_logo": int(L.sum()), "depois_do_pouso": round(float(depois.mean()), 2) if len(depois) else None}


def checar(c):
    from motor.etapas.qa import logo_100
    motion = {m["id"]: m for m in c.edl.get("motion") or [] if m.get("id")}
    usos = {}
    for u in logo_100._usos(c):
        if u.get("camada") in motion and u["camada"] not in usos:
            usos[u["camada"]] = u
    if not usos:
        return {"ok": True, "detalhe": "nenhuma logo em camada do filme: não se aplica"}
    w4, h4 = max(2, c.W // 4), max(2, c.H // 4)
    val, paradas, sem_medida = [], [], []
    for cid, u in usos.items():
        m = motion[cid]
        de, ate = float(m["de"]), float(m["ate"])
        n0 = max(0, round(de * c.FPS) - 1)                   # o quadro de ANTES da camada: logo que já nasce pronta aparece
        n_p = round(float(u["t"]) * c.FPS)
        n1 = min(round(ate * c.FPS) - 1, n_p + round(DEPOIS * c.FPS))
        if n1 - n0 < 3:
            sem_medida.append(cid)
            continue
        qs, origem = quadros_camada(c, n0, n1, w4, h4)
        cx = _caixa(m, c.W, c.H)
        cx4 = None if cx is None else (cx[0] // 4, cx[1] // 4, max(cx[0] // 4 + 1, cx[2] // 4), max(cx[1] // 4 + 1, cx[3] // 4))
        r = medir_entrada(qs, n_p - n0, cx4)
        if r is None and cx4 is not None:
            r = medir_entrada(qs, n_p - n0, None)                 # o desenho mudou: procura no quadro inteiro
        if r is None:
            sem_medida.append(cid)
            continue
        item = {"camada": cid, "modelo": m.get("modelo"), "de": round(de, 2), "origem": origem, **r}
        val.append(item)
        if not r["animada"]:
            paradas.append(item)
    evid = []
    for it in paradas[:2]:
        q = c.quadro(float(it["de"]) + 0.5)
        if q is not None:
            evid.append(c.salvar_quadro(q, f"logo_parada_{it['camada']}.jpg"))
    nota = f"; {len(sem_medida)} camada(s) sem logo visível para medir ({', '.join(sem_medida[:3])})" if sem_medida else ""
    if paradas:
        return {"ok": False, "valor": val, "evidencia": evid,
                "detalhe": "logo entra parada (surge inteira de uma vez e não se mexe) em "
                           + ", ".join(f"{p['camada']} ({p['de']:.1f} s)".replace(".", ",") for p in paradas[:4])
                           + ": regra do dono de 02/12, a logo entra sempre animada" + nota}
    if not val:
        return {"ok": True, "valor": val, "detalhe": "não achei a logo nos quadros da entrada (não medido)" + nota}
    return {"ok": True, "valor": val,
            "detalhe": f"{len(val)} logo(s) com entrada animada (" + ", ".join(f"{v['quadros_em_movimento']} quadros em movimento" for v in val[:3]) + ")" + nota}
