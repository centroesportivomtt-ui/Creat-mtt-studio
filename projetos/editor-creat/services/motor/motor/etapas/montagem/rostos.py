"""ROSTOS: o texto sai de cima do rosto ANTES do render do overlay (regra do dono: "a letra nunca tapa o rosto de quem fala").

Roda na etapa de montagem depois dos cortes, da sincronia e da limpeza (o EDL já tem os planos finais) e antes do render.
Antes (até 09/12) a conferência `legenda_sobre_rosto` só AVISAVA depois do filme pronto (Super Kal v5: 5 cruzamentos, todos do
título do gancho, `gancho.y = 0.42` com o rosto no meio do quadro; a palavra-chave "centro" encostando no queixo).

Como decide (regra em 5 linhas):
1. Amostra poucos quadros da FONTE (ffmpeg, 540 px) nos instantes em que há texto no ar, já no enquadramento do plano
   (`enquadre` + zoom; fonte larga que segue o rosto: janela centrada no rosto), e acha os rostos com o YuNet da casa.
2. A caixa de cada texto vem da mesma conta de layout do kit (`texto_caixas`): título do gancho, páginas da legenda (com a
   palavra-chave e as palavras que ainda vão nascer), rótulo e chip.
3. Título do gancho: fica onde está se não cruza; senão desce para baixo do queixo (com margem), sobe para cima da cabeça,
   vai para trás da pessoa (só com o modelo de máscara no disco) ou, por último, encolhe; sempre na zona segura, sem bater
   em rótulo nem chip, e contando a legenda que divide a tela com ele.
4. Legenda: o `legendas.y` do filme é o que minimiza o cruzamento somado de todas as páginas; plano em que ele ainda cruza
   ganha um `legendas.y_trechos` [t0, t1, y] do plano inteiro (nunca por palavra: a legenda não pula a cada palavra).
5. Empate: a posição mais perto da que a direção escolheu. Sem rosto, sem detector ou com erro: nada muda.

Marca: `edl.origem.texto_rosto` (algoritmo, o que mudou, cruzamentos previstos antes/depois e `marca` = impressão do texto e
dos planos DEPOIS do ajuste). Rodar de novo no mesmo EDL não faz nada; o master 4K remonta com a mesma decisão.
"""
from __future__ import annotations

import copy
import os
import pathlib
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.montagem.comum import hash_obj, interp_kf

ALGO = "tr1"
EPS = 0.004                # cobertura abaixo disto é zero (borda de sombra)
PASSO_GANCHO = 0.45        # amostra do título a cada 0,45 s
MARGEM_PX = 10             # respiro entre o texto e o rosto, além da folga do rosto
TOL_ZONA = 16              # a tolerância da conferência zona_segura
FOLGA_PREVISAO = 8         # a caixa prevista erra poucos px (kerning, sombra): nunca encostar no limite da conferência
LADO_AMOSTRA = 960         # lado maior do quadro lido da fonte
Y_ATRAS = 0.30             # mesmo valor do resolvedor (título atrás da pessoa começa mais alto)
GRADE_Y = [round(0.30 + 0.01 * k, 2) for k in range(51)]      # centro da legenda: 0,30 a 0,80
PESO_MIOLO = 3.0           # o miolo do rosto (olhos à boca) pesa 4x o resto do rosto
PESO_CABELO = 0.3          # texto em cima do cabelo conta 30% do que contaria em cima do rosto
GANHO_TRECHO = 0.02        # o plano só ganha altura própria se o cruzamento cai pelo menos isto
MODELOS_PRONTOS = ("legenda", "legenda_revelada", "legenda_adesivo", "legenda_cinetica", "legenda_cinema")


# ---------------------------------------------------------------- rostos nos instantes do texto
def plano_em(edl: dict, t: float) -> dict | None:
    for p in edl.get("planos") or []:
        if float(p["t0"]) - 1e-6 <= t < float(p["t1"]):
            return p
    return None


def tempo_fonte(p: dict, t: float) -> float:
    u = (t - float(p["t0"])) / max(1e-6, float(p["t1"]) - float(p["t0"]))
    if p.get("rampa"):
        return float(interp_kf(p["rampa"], u)[0])
    return float(p.get("s0", 0.0)) + (t - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)


def _alta(fw, fh, W, H) -> bool:
    from motor.etapas.montagem import reframe as RF
    return RF.alta(fw, fh, {"w": W, "h": H})


def janela_plano(p: dict, t: float, fw: int, fh: int, W: int, H: int, rosto_cx: float | None = None,
                 rosto_cy: float | None = None) -> tuple[float, float, float, float]:
    """(x0, y0, ww, wh) da janela 9:16 do plano no quadro da fonte (px do quadro lido), a mesma conta de `render_plano`.
    Fonte mais larga que a saída com `seguir: rosto` (sem trajeto pronto): a janela vai para o rosto, como o reframe."""
    kf = p.get("enquadre") or [[0, 1.0, 0.5, 0.5], [1, 1.03, 0.5, 0.5]]
    kf = [k if len(k) == 4 else [k[0], k[1], 0.5, 0.5] for k in kf]
    u = (t - float(p["t0"])) / max(1e-6, float(p["t1"]) - float(p["t0"]))
    z, cx, cy = interp_kf(kf, u)
    if fw / fh > W / H:
        bh = float(fh); bw = bh * W / H
    else:
        bw = float(fw); bh = bw * H / W
    if p.get("trajeto"):
        try:
            from motor.etapas.montagem import reframe as RF
            xs, ys = RF.posicoes(p["trajeto"], [tempo_fonte(p, t)])
            cx, cy = float(xs[0]), float(ys[0])
        except Exception:  # noqa: BLE001 - sem o trajeto: o enquadre fixo
            pass
    elif p.get("seguir") == "rosto" and fw / fh > W / H + 0.02 and rosto_cx is not None:
        cx = rosto_cx
    elif p.get("seguir") == "rosto" and rosto_cy is not None and _alta(fw, fh, W, H):
        # 15/12 (item 11): fonte mais alta que a saída (9:16 num filme 4:5): a janela anda na vertical, como o reframe.
        # 15/12 (revisão): a mesma regra do reframe (RF.alta), que nunca vale num filme 9:16
        from motor.etapas.montagem import reframe as RF
        cy = rosto_cy + RF.ROSTO_ACIMA * min(1.0, bh / max(1e-6, z) / fh)
    z *= float(p.get("estab_zoom") or 1.0)
    ww, wh = bw / z, bh / z
    x = min(max(cx * fw, ww / 2), fw - ww / 2)
    y = min(max(cy * fh, wh / 2), fh - wh / 2)
    return x - ww / 2, y - wh / 2, ww, wh


def rostos_no_quadro(p: dict, t: float, quadro, detector, W: int, H: int) -> list[tuple[float, float, float, float]]:
    """Rostos (x0, y0, x1, y1) em px do FILME no instante t do plano `p`, a partir do quadro da fonte."""
    fh, fw = quadro.shape[:2]
    caixas = [b for b in detector.detectar(quadro) if b[2] > 0 and b[3] > 0]
    if not caixas:
        return []
    maior = max(caixas, key=lambda b: b[2] * b[3])
    x0, y0, ww, wh = janela_plano(p, t, fw, fh, W, H, rosto_cx=maior[0] + maior[2] / 2, rosto_cy=maior[1] + maior[3] / 2)
    out = []
    for bx, by, bw, bh, *_ in caixas:
        a = ((bx * fw - x0) / ww * W, (by * fh - y0) / wh * H, ((bx + bw) * fw - x0) / ww * W, ((by + bh) * fh - y0) / wh * H)
        cxr, cyr = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
        if not (0 <= cxr <= W and 0 <= cyr <= H):
            continue                                  # rosto fora do enquadramento do plano
        if (a[3] - a[1]) < 0.035 * H:                 # rosto pequeno ao fundo: a legenda não tem como fugir dele
            continue
        out.append(a)
    return out


def leitor_ffmpeg(fontes, edl: dict):
    """ler(fid, s) -> quadro BGR da fonte no tempo s (girado como o plano vê), lado maior 960 px."""
    from motor.etapas.montagem.comum import meta

    def ler(fid: str, s: float):
        import cv2
        arq = fontes.video(fid)
        m = meta(arq)
        f = LADO_AMOSTRA / max(m.w, m.h)
        w, h = int(round(m.w * f / 2) * 2), int(round(m.h * f / 2) * 2)
        s = min(max(0.0, s + fontes.offset(fid)), max(0.0, m.dur - 0.08))
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s:.3f}", "-i", str(arq), "-frames:v", "1", "-vf", f"scale={w}:{h}",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, timeout=30)
        if r.returncode != 0 or len(r.stdout) < w * h * 3:
            return None
        q = np.frombuffer(r.stdout[: w * h * 3], np.uint8).reshape(h, w, 3)
        g = fontes.giro(fid)
        if g:
            q = cv2.rotate(q, {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[g])
        return q
    return ler


# ---------------------------------------------------------------- cobertura
def protegido(r: tuple, H: int) -> tuple[float, float, float, float]:
    """A região que o texto não pode tocar: o rosto inteiro, da testa ao queixo, com respiro (mais embaixo, o queixo)."""
    w, h = r[2] - r[0], r[3] - r[1]
    return (r[0] - 0.08 * w, r[1] - 0.10 * h, r[2] + 0.08 * w, r[3] + max(0.15 * h, 20.0))


def cabelo(r: tuple) -> tuple[float, float, float, float]:
    """A faixa da cabeça acima da caixa do YuNet (que começa na testa): texto ali não tapa o rosto, mas encosta na cabeça.
    Pesa PESO_CABELO na conta: evitada quando há lugar, aceita quando é isso ou cobrir o rosto."""
    w, h = r[2] - r[0], r[3] - r[1]
    return (r[0] - 0.05 * w, r[1] - 0.32 * h, r[2] + 0.05 * w, r[1] - 0.10 * h)


def custo_rosto(rects: list, r: tuple, H: int) -> float:
    """Quanto o texto atrapalha este rosto: o rosto inteiro com respiro (1x), o miolo olhos-boca, que é o que a conferência
    mede (+PESO_MIOLO), e o cabelo (PESO_CABELO). Entre cobrir a testa e cobrir a boca, a conta sempre prefere a testa."""
    return (cobertura(rects, protegido(r, H)) + PESO_MIOLO * cobertura(rects, miolo(r))
            + PESO_CABELO * cobertura(rects, cabelo(r)))


def miolo(r: tuple) -> tuple[float, float, float, float]:
    """O miolo do rosto da régua `legenda_sobre_rosto` (olhos à boca)."""
    w, h = r[2] - r[0], r[3] - r[1]
    return (r[0] + 0.2 * w, r[1] + 0.25 * h, r[0] + 0.8 * w, r[1] + 0.85 * h)


def cobertura(rects: list, regiao: tuple) -> float:
    """Fração da região coberta pelas caixas de texto (soma das interseções, teto 1)."""
    ax = max(1e-6, (regiao[2] - regiao[0]) * (regiao[3] - regiao[1]))
    s = 0.0
    for x0, y0, x1, y1 in rects:
        iw = min(x1, regiao[2]) - max(x0, regiao[0])
        ih = min(y1, regiao[3]) - max(y0, regiao[1])
        if iw > 0 and ih > 0:
            s += iw * ih
    return min(1.0, s / ax)


def sobrepoe(a: tuple, b: tuple) -> float:
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    return (iw * ih) / max(1e-6, (a[2] - a[0]) * (a[3] - a[1])) if iw > 0 and ih > 0 else 0.0


# ---------------------------------------------------------------- o passo
def _gancho(edl: dict) -> dict | None:
    return next((m for m in edl.get("motion") or [] if str(m.get("modelo", "")).startswith("gancho") and not m.get("atras")
                 and (m.get("props") or {}).get("linhas")), None)


def _legenda_do_overlay(edl: dict) -> bool:
    lg = edl.get("legendas") or {}
    return bool(lg.get("palavras")) and not any(m.get("modelo") in MODELOS_PRONTOS for m in edl.get("motion") or [])


def _obstaculos(edl: dict, W: int, H: int) -> list[tuple[float, float, tuple]]:
    out = []
    for m in edl.get("motion") or []:
        if m.get("modelo") == "rotulo":
            out.append((float(m["de"]), float(m["ate"]), TC.caixa_rotulo(m.get("props") or {}, W)))
        elif m.get("modelo") in ("chip", "chip_serie"):
            out.append((float(m["de"]), float(m["ate"]), TC.caixa_chip(m.get("props") or {}, W, H)))
    return out


def marca(edl: dict) -> str:
    """Impressão de tudo que decide a posição do texto (o que o passo lê e o que ele escreve)."""
    mot = [{k: m.get(k) for k in ("id", "modelo", "de", "ate", "props", "atras")} for m in edl.get("motion") or []
           if str(m.get("modelo", "")).startswith(("gancho", "rotulo", "chip", "legenda", "fecho", "cartao", "palavra"))]
    lg = edl.get("legendas") or {}
    pl = [{k: p.get(k) for k in ("fonte", "t0", "t1", "s0", "vel", "rampa", "enquadre", "seguir", "trajeto", "estab_zoom")}
          for p in edl.get("planos") or []]
    return hash_obj(ALGO, mot, {k: lg.get(k) for k in ("modelo", "y", "y_trechos", "palavras")}, pl, edl.get("fontes"))


def mascara_pessoa_no_disco(cfg) -> bool:
    """O título atrás da pessoa só funciona com o modelo de máscara (sem ele a composição põe o texto na frente)."""
    from motor.etapas import pessoa as PESSOA
    env = os.environ.get("EDITOR_PESSOA", "").strip()
    if env:
        return pathlib.Path(env).is_file()
    dados = getattr(cfg, "dados", None)
    return bool(dados) and (pathlib.Path(dados) / "modelos" / PESSOA.MODELO_NOME).is_file()


def _detector_padrao(cfg):
    from motor.etapas.montagem import reframe as RF
    modelo = RF.modelo_rostos(cfg)                    # só o que já está no disco: este passo nunca baixa nada
    if not modelo:
        return None
    from motor.provedores.visao_local import DetectorRostos
    det = DetectorRostos(cfg, modelo=modelo)
    return det if det.nome != "nenhum" else None


def encaixar(edl: dict, fontes, cfg=None, *, detector=None, ler=None, atras_possivel: bool | None = None,
             threads: int = 4) -> dict:
    """Ajusta o EDL NO LUGAR (gancho e legenda fora do rosto). Devolve o relatório (também gravado em origem.texto_rosto)."""
    t_ini = time.time()
    origem = edl.setdefault("origem", {})
    ant = origem.get("texto_rosto") or {}
    if ant.get("algo") == ALGO and ant.get("marca") and ant.get("marca") == marca(edl):
        return {"pulado": True, "motivo": "já encaixado"}
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    g = _gancho(edl)
    tem_leg = _legenda_do_overlay(edl)
    if g is None and not tem_leg:
        return {"pulado": True, "motivo": "sem texto para encaixar"}
    if detector is None:
        detector = _detector_padrao(cfg)
    if detector is None:
        return {"pulado": True, "motivo": "sem detector de rosto no disco"}
    if ler is None:
        ler = leitor_ffmpeg(fontes, edl)
    if atras_possivel is None:
        atras_possivel = mascara_pessoa_no_disco(cfg)

    from motor.etapas.montagem import overlay as OV
    # 1) instantes a amostrar: o título a cada 0,45 s; cada página da legenda no meio de cada plano que ela atravessa
    tempos: set[float] = set()
    if g is not None:
        a, b = float(g["de"]), float(g["ate"])
        t = a + 0.15
        while t < b - 0.05:
            tempos.add(round(t, 3))
            t += PASSO_GANCHO
    paginas0 = _paginas(OV, edl, W, H) if tem_leg else []
    for pg in paginas0:
        for t in _amostras_pagina(edl, pg["de"], pg["ate"]):
            tempos.add(t)
    rostos = _medir_rostos(edl, sorted(tempos), ler, detector, W, H, threads)
    if not any(rostos.values()):
        rel = {"algo": ALGO, "amostras": len(rostos), "rostos": 0, "mudou": [], "s": round(time.time() - t_ini, 2),
               "resumo": None}
        origem["texto_rosto"] = {**rel, "marca": marca(edl)}
        return rel

    obst = _obstaculos(edl, W, H)
    antes = _cruzamentos(OV, edl, rostos, W, H)
    mudou, como_g = [], None
    trechos_antigos = [tr for tr in ((edl.get("legendas") or {}).get("y_trechos") or [])
                       if list(tr) not in [list(x) for x in (ant.get("trechos_escritos") or [])]]
    # 2) título do gancho (conta a legenda que divide a tela com ele)
    if g is not None:
        cands = _candidatos_gancho(g, rostos, obst, W, H, atras_possivel)
        melhor = None
        for ordem, (nome, props, atras) in enumerate(cands):
            teste = copy.deepcopy(edl)
            gt = _gancho(teste)
            gt["props"] = props
            if atras:
                gt["atras"] = True
            c_g = 0.0 if atras else _custo_gancho(gt, rostos, H)
            c_l = _custo_legenda_no_gancho(OV, teste, gt, rostos, obst, W, H) if tem_leg else 0.0
            nota = (c_g + c_l > EPS, round(c_g + c_l, 4), ordem)
            if melhor is None or nota < melhor[0]:
                melhor = (nota, nome, props, atras)
            if not nota[0]:
                break
        _, nome, props, atras = melhor
        if nome != "fica":
            y0 = float((g.get("props") or {}).get("y", TC.GANCHO_Y))
            g["props"] = props
            if atras:
                g["atras"] = True
            como_g = nome
            mudou.append({"texto": "gancho", "como": nome, "y_antes": y0, "y": props.get("y"),
                          **({"tamanho": props["tamanho"]} if props.get("tamanho") else {}), **({"atras": True} if atras else {})})
    # 3) legenda: y do filme + altura própria dos planos em que ainda cruza
    leg_rel = None
    if tem_leg:
        lg = edl["legendas"]
        y_antes = float(lg.get("y", 0.62 if lg.get("modelo") != "legenda_cinema" else 0.72))
        lg_t = dict(lg)
        lg_t["y_trechos"] = trechos_antigos
        edl["legendas"] = lg_t
        paginas = _paginas(OV, edl, W, H)
        y_novo, escritos = _decidir_legenda(edl, paginas, rostos, obst, y_antes, trechos_antigos, W, H)
        lg_t["y"] = y_novo
        if trechos_antigos or escritos:
            lg_t["y_trechos"] = trechos_antigos + escritos
        else:
            lg_t.pop("y_trechos", None)
        leg_rel = {"y_antes": y_antes, "y": y_novo, "trechos": escritos}
        if abs(y_novo - y_antes) > 1e-6 or escritos:
            mudou.append({"texto": "legenda", **leg_rel})
    depois = _cruzamentos(OV, edl, rostos, W, H)
    resumo = _resumo(como_g, leg_rel, mudou)
    rel = {"algo": ALGO, "detector": getattr(detector, "nome", "?"), "amostras": len(rostos),
           "rostos": sum(1 for v in rostos.values() if v), "mudou": mudou,
           "cruzamentos_previstos": {"antes": antes, "depois": depois},
           "trechos_escritos": (leg_rel or {}).get("trechos") or [], "s": round(time.time() - t_ini, 2), "resumo": resumo}
    origem["texto_rosto"] = {**rel, "marca": marca(edl)}
    return rel


def _resumo(como_g, leg, mudou) -> str | None:
    if not mudou:
        return "Texto já estava fora do rosto"
    partes = []
    if como_g:
        base = como_g.split("_")[0].split("-")[0]
        partes.append({"abaixo": "título desceu", "acima": "título subiu", "atras": "título foi para trás da pessoa"}.get(base, "título mudou")
                      + (" e encolheu" if "_menor" in como_g else ""))
    if leg and abs(leg["y"] - leg["y_antes"]) > 1e-6:
        partes.append("legenda " + ("subiu" if leg["y"] < leg["y_antes"] else "desceu"))
    if leg and leg["trechos"]:
        sobe = sum(1 for tr in leg["trechos"] if tr[2] < leg["y"])
        desce = len(leg["trechos"]) - sobe
        for n, verbo in ((sobe, "subiu"), (desce, "desceu")):
            if n:
                partes.append(f"legenda {verbo} em {n} plano{'s' if n > 1 else ''}")
    return "Texto encaixado fora do rosto: " + ", ".join(partes)


def _paginas(OV, edl: dict, W: int, H: int) -> list[dict]:
    out = []
    for cam in OV.camadas_legenda(edl):
        for pg in TC.layout_legenda(cam, W, H):
            pg["camada"] = cam
            out.append(pg)
    return out


def _amostras_pagina(edl: dict, de: float, ate: float) -> list[float]:
    out = []
    for p in edl.get("planos") or []:
        a, b = max(de, float(p["t0"])), min(ate, float(p["t1"]))
        if b - a < 0.08:
            continue
        if b - a > 2.0:
            out += [round(a + (b - a) * k / 4, 3) for k in (1, 2, 3)]
        elif b - a > 0.8:
            out += [round(a + (b - a) / 3, 3), round(a + 2 * (b - a) / 3, 3)]
        else:
            out.append(round((a + b) / 2, 3))
    return out


def _medir_rostos(edl, tempos, ler, detector, W, H, threads) -> dict[float, list]:
    pedidos = []
    for t in tempos:
        p = plano_em(edl, t)
        if p is not None and p.get("fonte") in (edl.get("fontes") or {}) and not p.get("janela") and not (p.get("cena") or {}).get("fundo"):
            pedidos.append((t, p))
    # detector por thread não é necessário: a detecção é rápida (540x960); o ffmpeg é o que custa e roda em paralelo
    with ThreadPoolExecutor(max_workers=max(1, threads)) as ex:
        lidos = list(ex.map(lambda tp: (tp[0], tp[1], _ler(ler, tp)), pedidos))
    out = {}
    for t, p, q in lidos:
        try:
            out[t] = [] if q is None else rostos_no_quadro(p, t, q, detector, W, H)
        except Exception:  # noqa: BLE001
            out[t] = []
    return out


def _ler(ler, tp):
    t, p = tp
    try:
        return ler(p["fonte"], tempo_fonte(p, t))
    except Exception:  # noqa: BLE001 - quadro ilegível: sem rosto naquele instante
        return None


def _rostos_entre(rostos: dict, a: float, b: float) -> list[tuple[float, list]]:
    return [(t, rs) for t, rs in rostos.items() if a - 1e-6 <= t <= b + 1e-6]


# ---------------------------------------------------------------- gancho
def _custo_gancho(g: dict, rostos: dict, H: int) -> float:
    cx = TC.caixa_gancho(g["props"], TC.W_PADRAO, H)
    amostras = _rostos_entre(rostos, float(g["de"]), float(g["ate"]))
    if not amostras:
        return 0.0
    c = sum(sum(custo_rosto([cx], r, H) for r in rs) for _, rs in amostras)
    return c / len(amostras)


def _cabe(caixa: tuple, de: float, ate: float, obst: list, H: int) -> bool:
    """Na zona segura (com a tolerância da conferência menos uma folga para o erro da previsão) e sem bater em rótulo/chip."""
    if caixa[1] < TC.ZONA["topo"] - TOL_ZONA + FOLGA_PREVISAO or caixa[3] > H - TC.ZONA["base"] + TOL_ZONA - FOLGA_PREVISAO:
        return False
    return not any(a < ate and b > de and sobrepoe(caixa, o) > 0 for a, b, o in obst)


def _candidatos_gancho(g: dict, rostos: dict, obst: list, W: int, H: int, atras_possivel: bool) -> list[tuple[str, dict, bool]]:
    """Na ordem de preferência: onde está (se não cruza), abaixo do queixo, acima da cabeça, atrás da pessoa, menor."""
    p0 = dict(g.get("props") or {})
    de, ate = float(g["de"]), float(g["ate"])
    rs = [r for _, lista in _rostos_entre(rostos, de, ate) for r in lista]
    out = [("fica", p0, False)]
    if not rs:
        return out
    prot = [protegido(r, H) for r in rs]
    baixo = max(p[3] for p in prot)
    cima = min(cabelo(r)[1] for r in rs)              # acima da cabeça = acima do cabelo, não só da testa

    def posicoes(props: dict, sufixo: str) -> list:
        res = []
        # abaixo do queixo: colado no queixo (com margem) ou no pé da zona segura (a legenda cabe entre o queixo e ele)
        y_abaixo = TC.y_gancho_para(props, topo=baixo + MARGEM_PX, W=W, H=H)
        y_pe = TC.y_gancho_para(props, pe=H - TC.ZONA["base"] + TOL_ZONA - FOLGA_PREVISAO - 2, W=W, H=H)
        y_acima = TC.y_gancho_para(props, pe=cima - MARGEM_PX, W=W, H=H)
        for nome, y in (("abaixo", y_abaixo), ("abaixo-pe", y_pe), ("acima", y_acima)):
            if nome == "abaixo-pe" and y_pe <= y_abaixo + 1e-3:
                continue
            pr = {**props, "y": round(y, 4)}
            cx = TC.caixa_gancho(pr, W, H)
            if _cabe(cx, de, ate, obst, H) and (nome == "acima" or cx[1] >= baixo) and (nome != "acima" or cx[3] <= cima):
                res.append((nome + sufixo, pr, False))
        return res

    out += posicoes(p0, "")
    if atras_possivel:
        out.append(("atras", {**p0, "y": Y_ATRAS}, True))
    tams = TC.tamanho_gancho(p0, W)
    if tams:
        for f in (0.85, 0.72, 0.6):
            out += posicoes({**p0, "tamanho": max(34, int(min(tams) * f))}, f"_menor{int(f * 100)}")
    return out


# ---------------------------------------------------------------- legenda
def _custo_pagina(pg: dict, y: float, rostos: dict, obst: list, extra: list, H: int) -> float:
    """Cruzamento médio da página com os rostos dos instantes dela + batida em rótulo/chip/título no ar junto."""
    rects = TC.posicionar(pg, y, H)
    amostras = _rostos_entre(rostos, pg["de"], pg["ate"])
    c = (sum(sum(custo_rosto(rects, r, H) for r in rs) for _, rs in amostras) / len(amostras)) if amostras else 0.0
    bate = 0.0
    for a, b, o in list(obst) + list(extra):
        if a < pg["ate"] and b > pg["de"]:
            bate += sum(sobrepoe(r, o) for r in rects)
    return c + bate


def _extra_gancho(edl: dict, W: int, H: int) -> list:
    g = _gancho(edl)
    return [(float(g["de"]), float(g["ate"]), TC.caixa_gancho(g["props"], W, H))] if g is not None else []


def _custo_legenda_no_gancho(OV, edl: dict, g: dict, rostos: dict, obst: list, W: int, H: int) -> float:
    de, ate = float(g["de"]), float(g["ate"])
    extra = [] if g.get("atras") else [(de, ate, TC.caixa_gancho(g["props"], W, H))]
    total = 0.0
    for pg in _paginas(OV, edl, W, H):
        if pg["de"] < ate and pg["ate"] > de:
            total += min(_custo_pagina(pg, y, rostos, obst, extra, H) for y in GRADE_Y)
    return total


def _plano_da_pagina(edl: dict, pg: dict) -> dict | None:
    melhor, dur = None, 0.0
    for p in edl.get("planos") or []:
        d = min(pg["ate"], float(p["t1"])) - max(pg["de"], float(p["t0"]))
        if d > dur + 1e-9:
            melhor, dur = p, d
    return melhor


def _decidir_legenda(edl, paginas, rostos, obst, y_antes, trechos_fixos, W, H) -> tuple[float, list]:
    extra = _extra_gancho(edl, W, H)
    # páginas que já têm altura de um trecho que não é deste passo ficam fora da conta (a direção decidiu)
    livres = [pg for pg in paginas if not any(min(pg["ate"], tr[1]) - max(pg["de"], tr[0]) >= 0.5 * max(1e-6, pg["ate"] - pg["de"])
                                              for tr in trechos_fixos)]
    if not livres:
        return y_antes, []
    tab = {id(pg): {y: _custo_pagina(pg, y, rostos, obst, extra, H) for y in GRADE_Y + [y_antes]} for pg in livres}

    def soma(pgs, y):
        return sum(tab[id(pg)][y] for pg in pgs)

    def escolhe(pgs, ref):
        return min(GRADE_Y + [ref], key=lambda y: (round(soma(pgs, y), 3), abs(y - ref)))

    y_glob = escolhe(livres, y_antes)
    if soma(livres, y_antes) <= soma(livres, y_glob) + EPS:
        y_glob = y_antes                                   # não cruza (ou não melhora): fica a altura da direção
    # planos em que o y do filme ainda cruza ganham altura própria (o plano inteiro: nada de pular por palavra)
    por_plano: dict[str, list] = {}
    for pg in livres:
        p = _plano_da_pagina(edl, pg)
        if p is not None:
            por_plano.setdefault(p["id"], []).append(pg)
    escritos = []
    for p in sorted(edl.get("planos") or [], key=lambda p: float(p["t0"])):
        pgs = por_plano.get(p["id"])
        if not pgs:
            continue
        c0 = soma(pgs, y_glob)
        if c0 <= EPS:
            continue
        y_loc = escolhe(pgs, y_glob)
        if soma(pgs, y_loc) < c0 - GANHO_TRECHO:
            t0, t1 = round(float(p["t0"]), 3), round(float(p["t1"]), 3)
            if escritos and abs(escritos[-1][1] - t0) < 1e-3 and abs(escritos[-1][2] - y_loc) < 0.015:
                escritos[-1][1] = t1                       # plano vizinho com a mesma altura: um trecho só
            else:
                escritos.append([t0, t1, y_loc])
    return round(y_glob, 3), escritos


# ---------------------------------------------------------------- relatório (a régua da conferência, prevista)
def _cruzamentos(OV, edl: dict, rostos: dict, W: int, H: int) -> int:
    """Instantes amostrados em que o texto previsto cobre mais de 8% do miolo do rosto (o limiar de legenda_sobre_rosto,
    aqui medido pela CAIXA do texto, que é maior que a letra: conta para cima)."""
    textos = []
    g = _gancho(edl)
    if g is not None:
        textos.append((float(g["de"]), float(g["ate"]), [TC.caixa_gancho(g["props"], W, H)]))
    if _legenda_do_overlay(edl):
        for pg in _paginas(OV, edl, W, H):
            y = float(pg["camada"]["props"].get("y", 0.62))      # o overlay já aplicou legendas.y_trechos
            textos.append((pg["de"], pg["ate"], TC.posicionar(pg, y, H)))
    n = 0
    for t, rs in rostos.items():
        rects = [r for a, b, rr in textos if a <= t < b for r in rr]
        if rects and any(cobertura(rects, miolo(r)) > 0.08 for r in rs):
            n += 1
    return n

