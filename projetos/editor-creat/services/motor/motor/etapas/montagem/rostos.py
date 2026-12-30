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
5. Empate: a posição mais perto da que a direção escolheu. Sem detector ou com erro: nada muda.
   23/12 (olhar de hoje): a legenda tem UMA altura no filme, a que cabe inteira na zona e em que menos planos precisam sair dela
   (com ou sem rosto); o plano que sai volta no corte. A tarja de nome sobe em vez de empurrar a legenda (`subir_chips`).
6. (16/12, onda 4) Altura estável: todo `y_trechos` (da direção, do conserto ou deste passo) é alinhado aos cortes. Cada
   plano tem UMA altura de legenda; a troca só acontece no corte (`alinhar_trechos`, conferido por `saltos_no_plano`).
7. (16/12, onda 4) Cor do destaque pelo contraste: o fundo de cada página (os mesmos quadros lidos para achar o rosto, no
   enquadramento do filme) decide a cor da palavra-chave dentro da paleta da peça, com razão WCAG >= 4,5 contra o fundo
   local; nenhuma cor da paleta chega lá: a melhor ganha contorno (preto ou branco, >= 4,5 contra a própria cor). Decisão
   em `origem.texto_rosto.destaque.trechos` [de, ate, cor, contorno]; na cinética também `legendas.corChave` (filme).

Marca: `edl.origem.texto_rosto` (algoritmo, o que mudou, cruzamentos previstos antes/depois e `marca` = impressão do texto e
dos planos DEPOIS do ajuste). Rodar de novo no mesmo EDL não faz nada; o master 4K remonta com a mesma decisão.
"""
from __future__ import annotations

import copy
import os
import pathlib
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas.montagem import formatos as FMT
from motor.etapas.montagem import lugar_texto as LT
from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.montagem.comum import hash_obj, interp_kf

ALGO = "tr8"                # 16/12: tr2 = altura alinhada aos cortes + cor do destaque pelo contraste; 22/12: tr3 = reserva na frente do título de trás; tr4 = aperto da legenda no plano em que a letra de leitura não cabe fora do rosto; tr5 = no aperto a letra menor é a última saída (um tamanho só no filme); tr6 = a legenda não fica colada no rótulo (respiro; se não há outro lugar, espera ele sair); tr7 = o título da abertura fica sozinho; tr8 = uma altura de legenda no filme, cor do texto de impacto medida, lista só no tamanho de leitura
TITULO_SOZINHO_MIN, TITULO_SOZINHO_MAX = 0.8, 3.5
ALGO_ANTES = "tr3"          # o passo de antes de 22/12: o filme antigo já encaixado por ele não é encaixado de novo (sai igual)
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
FILME_Y = (0.50, 0.76)     # 23/12: a altura única da legenda do filme fica nesta faixa (a do plano que precisa sair dela, na grade toda)
FORA_DO_LUGAR = 0.006      # a página que o kit empurra mais que isto (12 px: chip, título ou fim da zona) está noutra altura
GANHO_TRECHO = 0.02        # o plano só ganha altura própria se o cruzamento cai pelo menos isto
REDUZ = 8                  # 16/12: o fundo da legenda é medido num quadro de W/8 x H/8 (135 x 240 no 9:16)
CONTRASTE_MIN = 4.5        # 16/12: razão WCAG mínima do destaque contra o fundo local (o pedido do dono: nunca ilegível)
REGUA_DESTAQUE = "2026-12-21-contorno-com-folga"   # a regra de escolha de hoje (o conserto grátis remonta o filme montado com a antiga)
CONTORNO_MIN = 5.5         # 21/12: letra com contorno precisa ler contra o contorno com folga (a conferência pede 4,5 no quadro)
FUNDO_PCT = 20             # o fundo de uma página vale o percentil 20 da razão: 80% do fundo sob a letra passa
FOLGA_FUNDO = 12           # px em volta das caixas da página que também contam como fundo (a borda da letra)
MODELOS_PRONTOS = ("legenda", "legenda_revelada", "legenda_adesivo", "legenda_cinetica", "legenda_cinema")
# 22/12 (açougue v18, de 2,7 a 4,2 s): a legenda subiu para sair do rosto e parou 16 px abaixo do rótulo «CARNES SELECIONADAS»:
# dois textos empilhados na testa de quem fala. O rótulo só era obstáculo se a letra pisasse NELE. Agora, para a legenda, a placa
# do rótulo vale com um respiro de duas linhas de legenda acima e abaixo: a página dentro do respiro custa como página em cima
# da placa, e a altura do plano vai para baixo do rosto quando há lugar. Se nem assim sai (rosto fechado, chip embaixo), a
# página espera o rótulo sair (`coladas_no_rotulo`): um editor escolhe um dos dois textos.
RESPIRO_ROTULO = 200       # px no quadro de 1920 de altura
COLADA_MIN_S = 0.1         # página e rótulo juntos no ar por menos disto (a troca de um pelo outro) não contam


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


def rostos_no_quadro(p: dict, t: float, quadro, detector, W: int, H: int, janela_out: list | None = None) -> list[tuple[float, float, float, float]]:
    """Rostos (x0, y0, x1, y1) em px do FILME no instante t do plano `p`, a partir do quadro da fonte.
    16/12: `janela_out` recebe a janela do plano no quadro da fonte (px), a mesma que o filme mostra (o fundo da legenda)."""
    fh, fw = quadro.shape[:2]
    caixas = [b for b in detector.detectar(quadro) if b[2] > 0 and b[3] > 0]
    if not caixas:
        if janela_out is not None:
            janela_out.append(janela_plano(p, t, fw, fh, W, H))
        return []
    maior = max(caixas, key=lambda b: b[2] * b[3])
    x0, y0, ww, wh = janela_plano(p, t, fw, fh, W, H, rosto_cx=maior[0] + maior[2] / 2, rosto_cy=maior[1] + maior[3] / 2)
    if janela_out is not None:
        janela_out.append((x0, y0, ww, wh))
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


def _titulos_de_tras(edl: dict) -> list[dict]:
    """Os títulos que a direção (ou este passo) pôs ATRÁS da pessoa: gancho e efeito «texto_atras» (o mesmo modelo do kit)."""
    return [m for m in edl.get("motion") or [] if m.get("atras") and str(m.get("modelo", "")).startswith("gancho")
            and (m.get("props") or {}).get("linhas") and m.get("id")]


ESCALAS_RESERVA = (1.0, 0.85, 0.72, 0.6, 0.5)     # a letra de 50% ainda se lê no celular; menor que isso o título sai
RESPIRO_RESERVA = 8                                 # px a mais em volta da caixa prevista (brilho e sombra da letra)


def _caixa_ds(cx: tuple, d_px: float, s: float) -> tuple[float, float, float, float]:
    """A caixa `cx` escalada `s` em volta do centro dela e descida `d_px` (a conta de comp.posicionar_atras)."""
    mx, my = (cx[0] + cx[2]) / 2, (cx[1] + cx[3]) / 2
    w, h = (cx[2] - cx[0]) * s, (cx[3] - cx[1]) * s
    return (mx - w / 2, my - h / 2 + d_px, mx + w / 2, my + h / 2 + d_px)


def reserva_frente(m: dict, rostos: dict, obst: list, legendas: list, W: int, H: int) -> list[float] | None:
    """Função pura: [deslocamento (fração da altura), escala] que põe o título de trás NA FRENTE sem tocar em rosto, na zona
    segura e sem bater em rótulo, chip nem legenda. Ordem: o tamanho da direção primeiro (no lugar, abaixo do queixo, no pé da
    zona, acima da cabeça), depois cada escala menor. None = não há lugar: o título sai do filme em vez de tapar a pessoa.
    `legendas`: [(de, ate, caixas)] das páginas da legenda já na altura final."""
    de, ate = float(m["de"]), float(m["ate"])
    cx0 = TC.caixa_gancho(m.get("props") or {}, W, H)
    amostras = _rostos_entre(rostos, de, ate)
    rs = [r for _, lista in amostras for r in lista]
    leg = [r for a, b, caixas in legendas if a < ate and b > de for r in caixas]

    def serve(cx: tuple) -> bool:
        gorda = (cx[0] - RESPIRO_RESERVA, cx[1] - RESPIRO_RESERVA, cx[2] + RESPIRO_RESERVA, cx[3] + RESPIRO_RESERVA)
        if not _cabe(cx, de, ate, obst, H) or cx[0] < 0 or cx[2] > W:
            return False
        if any(custo_rosto([gorda], r, H) > EPS for r in rs):
            return False
        return not any(sobrepoe(gorda, r) > 0 for r in leg)

    if not rs:                                          # ninguém na tela naquele trecho: o lugar da direção serve
        return [0.0, 1.0]
    baixo = max(protegido(r, H)[3] for r in rs)
    cima = min(cabelo(r)[1] for r in rs)
    pe = H - TC.ZONA["base"] + TOL_ZONA - FOLGA_PREVISAO - 2
    for s in ESCALAS_RESERVA:
        base = _caixa_ds(cx0, 0.0, s)
        for d_px in (0.0, baixo + MARGEM_PX + RESPIRO_RESERVA - base[1], pe - base[3], cima - MARGEM_PX - RESPIRO_RESERVA - base[3]):
            if serve(_caixa_ds(cx0, d_px, s)):
                return [round(d_px / H, 4), s]
    return None


def reservas_frente(OV, edl: dict, rostos: dict, obst: list, W: int, H: int) -> dict:
    """{id do título de trás: [deslocamento, escala] ou None} (ver `reserva_frente`), com a legenda na altura que o passo deixou."""
    legendas = []
    if _legenda_do_overlay(edl):
        for pg in _paginas(OV, edl, W, H):
            y = float(pg["camada"]["props"].get("y", 0.62))
            legendas.append((pg["de"], pg["ate"], TC.posicionar(pg, y, H)))
    return {str(m["id"]): reserva_frente(m, rostos, obst, legendas, W, H) for m in _titulos_de_tras(edl)}


def legenda_toca_o_titulo(OV, edl: dict, g: dict, W: int, H: int) -> bool:
    """No desenho FINAL (a altura que este passo deixou), alguma página da legenda no ar junto com o título `g` cobre a caixa dele?"""
    de, ate = float(g["de"]), float(g["ate"])
    cx = TC.caixa_gancho(g.get("props") or {}, W, H)
    for pg in _paginas(OV, edl, W, H):
        if pg["de"] < ate and pg["ate"] > de:
            y = float(pg["camada"]["props"].get("y", 0.62))      # o overlay já aplicou legendas.y_trechos
            if any(sobrepoe(cx, r) > 0 for r in TC.posicionar(pg, y, H)):
                return True
    return False


def _legenda_do_overlay(edl: dict) -> bool:
    lg = edl.get("legendas") or {}
    return bool(lg.get("palavras")) and not any(m.get("modelo") in MODELOS_PRONTOS for m in edl.get("motion") or [])


def _obstaculos(edl: dict, W: int, H: int, respiro: float = 0.0) -> list[tuple[float, float, tuple]]:
    """`respiro` (px): quanto a placa do rótulo cresce para cima e para baixo (só na conta da legenda: `_obstaculos_legenda`)."""
    out = []
    for m in edl.get("motion") or []:
        if m.get("modelo") == "rotulo":
            cx = TC.caixa_rotulo(m.get("props") or {}, W)
            out.append((float(m["de"]), float(m["ate"]), (cx[0], cx[1] - respiro, cx[2], cx[3] + respiro) if respiro else cx))
        elif m.get("modelo") in ("chip", "chip_serie"):
            out.append((float(m["de"]), float(m["ate"]), TC.caixa_chip(m.get("props") or {}, W, H)))
        elif m.get("modelo") == "placar":
            # 22/12 (conserto da junção): a placa do contador também é obstáculo; a legenda mandada para o alto (y 0,30) entrava
            # 35 px por baixo dela
            try:
                out.append((float(m["de"]), float(m["ate"]), tuple(TC.caixa_placar(m.get("props") or {}, W, H))))
            except Exception:  # noqa: BLE001 - sem a caixa da placa o passo segue como antes
                pass
        elif m.get("modelo") == "quadro_pedido":            # 30/12: o elemento que o dono descreveu: a legenda sobe ou espera, nunca passa por cima
            cx = TC.caixa_quadro(m.get("props") or {}, W, H)
            out.append((float(m["de"]) - 0.05, float(m["ate"]) + 0.02, _caixa_do_quadro(cx, H)))
        elif m.get("modelo") == "produto_palavra":
            # 16/12 (pendência da onda 5b): o produto citado na fala também é obstáculo; sem isso este passo podia
            # levar a legenda ou o título do gancho para cima da imagem do produto
            from motor.etapas.camadas import caixa_produto
            cx = caixa_produto(m.get("props") or {}, W, H)
            if cx is not None:
                out.append((float(m["de"]), float(m["ate"]), cx))
    try:                                                     # 22/12: o lugar RESERVADO do cartão da janela (pedido do dono) também
        from motor.etapas.camadas import caixa_do_cartao
        for e in edl.get("efeitos") or []:
            cx = caixa_do_cartao(e, W, H)
            if cx is not None:
                out.append((float(e["de"]) - 0.1, float(e["ate"]) + 0.1, CaixaCartao(cx)))
    except Exception:  # noqa: BLE001 - sem a caixa do cartão o passo segue como antes
        pass
    return out


RESPIRO_QUADRO = 26        # folga (px) entre a legenda e o painel do elemento pedido


def encaixar_quadros(edl: dict, rostos: dict | None, W: int, H: int) -> list[dict]:
    """NO LUGAR, 30/12: o painel do elemento pedido fica embaixo do rosto; com o rosto baixo no quadro, vai para o alto, se lá ele cobre menos.
    O que o dono pediu nunca sai da tela por falta de lugar."""
    out = []
    for m in edl.get("motion") or []:
        if not isinstance(m, dict) or m.get("modelo") != "quadro_pedido":
            continue
        p = m["props"]
        baixo, alto = TC.y_do_quadro(p, H), TC.y_do_quadro(p, H, alto=True)
        rs = [protegido(r, H) for _, lista in _rostos_entre(rostos or {}, float(m["de"]), float(m["ate"])) for r in lista]
        custo = lambda y: sum(sobrepoe(TC.caixa_quadro({**p, "y": y}, W, H), r) for r in rs)                    # noqa: E731, B023
        y = min((baixo, alto), key=lambda y: (custo(y) > EPS, custo(y)))
        if abs(float(p.get("y") or 0) - y) > 1e-4:
            p["y"] = round(y, 4)
            out.append({"texto": "quadro", "id": m.get("id"), "y": p["y"], "como": "embaixo do rosto" if y == baixo else "no alto, acima do rosto"})
    return out


def _caixa_do_quadro(cx: tuple, H: int) -> "CaixaCartao":
    c = CaixaCartao((cx[0], cx[1] - RESPIRO_QUADRO * H / 1920, cx[2], cx[3] + RESPIRO_QUADRO * H / 1920))
    c.quadro = True
    return c


class CaixaCartao(tuple):
    """22/12 (conferência do açougue v17): a caixa do lugar reservado do cartão da janela. É obstáculo DURO para a legenda: rótulo e
    chip somam à conta do rosto (a legenda pode encostar neles para sair do rosto), o cartão pedido pelo dono não (`PESO_CARTAO`)."""

    quadro = False          # 30/12: True = o painel do elemento pedido (quadro_pedido)


PESO_CARTAO = 100.0        # a página que toca o cartão custa mais que qualquer rosto coberto: só fica ali se não houver outra altura
CARTAO_LEGENDA = "cartao_legenda"       # edl.origem[...] = os `y_trechos` que o conserto escreveu para tirar a legenda do cartão


def _cartoes_no_ar(obst: list) -> list[tuple[float, float, tuple]]:
    return [(a, b, o) for a, b, o in obst or [] if isinstance(o, CaixaCartao)]


def paginas_no_cartao(OV, edl: dict, obst: list, W: int, H: int, rostos: dict | None = None) -> list[tuple[float, float]]:
    """[de, ate] das páginas da legenda que, na altura final, ainda tocam o lugar reservado de um cartão no ar. 30/12, painel do elemento pedido
    (com `rostos`): a página que só escapou dele subindo para o rosto, ou descendo para fora da zona segura, também espera."""
    cart = _cartoes_no_ar(obst)
    if not cart:
        return []
    out = []
    for pg in _paginas(OV, edl, W, H):
        rects = TC.posicionar(pg, float(pg["camada"]["props"].get("y", 0.62)), H)
        juntos = [(a, b, o) for a, b, o in cart if a + (0.12 if o.quadro else 0.0) < pg["ate"] and b > pg["de"]]     # o painel entra em 0,3 s
        y = float(pg["camada"]["props"].get("y", 0.62))
        if any(sobrepoe(r, o) > 0 for _a, _b, o in juntos for r in rects) or (rostos is not None and any(o.quadro for *_, o in juntos) and (
                _fora_da_zona(pg, y, H, FMT.zona(W, H)) > 0 or _custo_pagina(pg, y, rostos, [], [], H) > APERTO_OK)):
            out.append((float(pg["de"]), float(pg["ate"])))
    return out


def _marca_do_cartao(edl: dict) -> list:
    """22/12: o lugar reservado do cartão da janela (e a altura que o conserto escreveu por ele) também decide o lugar da legenda.
    Filme sem cartão reservado: lista vazia, a marca de sempre (o filme antigo sai igual)."""
    cart = [[e.get("id"), e.get("de"), e.get("ate"), e.get("quad")] for e in edl.get("efeitos") or []
            if isinstance(e, dict) and e.get("tipo") == "janela_tela" and e.get("cartao") and e.get("quad")]
    return [["cartao", cart, (edl.get("origem") or {}).get(CARTAO_LEGENDA)]] if cart else []


def _obstaculos_legenda(edl: dict, W: int, H: int) -> list[tuple[float, float, tuple]]:
    """Os obstáculos como a LEGENDA os vê: o rótulo com o respiro (ver RESPIRO_ROTULO). Filme da régua de antes: sem respiro."""
    from motor.etapas.montagem import overlay as OV
    return _obstaculos(edl, W, H, respiro=0.0 if OV.regua_de_antes(edl) else RESPIRO_ROTULO * H / 1920.0)


def coladas_no_rotulo(OV, edl: dict, W: int, H: int, rostos: dict | None = None) -> list[dict]:
    """As páginas de legenda que, com a altura já decidida, não têm lugar com um rótulo no ar junto delas:
    - "colada": a página fica dentro do respiro do rótulo;
    - "sem lugar" (só com `rostos`): a página cruza o rosto e colada no rótulo cruzaria menos (o respiro não pode empurrar a
      letra para cima do rosto: a regra do dono vem antes).
    -> [{de, ate, rotulo: [de, ate], como, palavras: [início de cada palavra]}]. Filme da régua de antes: nenhuma."""
    if OV.regua_de_antes(edl):
        return []
    rot = _obstaculos({"motion": [m for m in edl.get("motion") or [] if m.get("modelo") == "rotulo"]}, W, H,
                      respiro=RESPIRO_ROTULO * H / 1920.0)
    out = []
    if not rot:
        return out
    for pg in _paginas(OV, edl, W, H):
        cam = pg["camada"]
        y_pg = float(cam["props"].get("y", 0.62))
        juntos = [(a, b, cx) for a, b, cx in rot if min(pg["ate"], b) - max(pg["de"], a) > COLADA_MIN_S]
        if not juntos:
            continue

        def colada(y: float, pg=pg, juntos=juntos) -> bool:
            rects = TC.posicionar(pg, y, H)
            return any(sobrepoe(x, cx) > 0 for x in rects for _a, _b, cx in juntos)

        como = "colada" if colada(y_pg) else None
        if como is None and rostos:
            c_pg = _custo_pagina(pg, y_pg, rostos, [], [], H)   # só o rosto
            if c_pg > APERTO_OK and any(colada(y) and _custo_pagina(pg, y, rostos, [], [], H) < c_pg - GANHO_TRECHO for y in GRADE_Y):
                como = "sem lugar"                              # colada no rótulo ela cobria menos rosto: o respiro custou rosto
        if como:
            ws = [float(w["i"]) for w in cam["props"].get("palavras") or [] if isinstance(w, dict) and "i" in w]
            out.append({"de": round(pg["de"], 3), "ate": round(pg["ate"], 3), "rotulo": [round(juntos[0][0], 3), round(juntos[0][1], 3)],
                        "como": como, "palavras": ws})
    return out


def marca(edl: dict, algo: str | None = None) -> str:
    """Impressão de tudo que decide a posição do texto (o que o passo lê e o que ele escreve). `algo`: com o passo de antes
    (`ALGO_ANTES`), a conta é a de antes de 22/12 (sem o aperto), para a marca gravada num filme antigo continuar valendo."""
    algo = algo or ALGO
    mot = [{k: m.get(k) for k in ("id", "modelo", "de", "ate", "props", "atras")} for m in edl.get("motion") or []
           if str(m.get("modelo", "")).startswith(("gancho", "rotulo", "chip", "legenda", "fecho", "cartao", "palavra", "produto", "quadro_pedido"))
           or m.get("modelo") in TC.ELEMENTOS]
    lg = edl.get("legendas") or {}
    pl = [{k: p.get(k) for k in ("fonte", "t0", "t1", "s0", "vel", "rampa", "enquadre", "seguir", "trajeto", "estab_zoom")}
          for p in edl.get("planos") or []]
    # 21/12 (revisão): a paleta do destaque e a régua da escolha também decidem a cor escrita. Sem elas na marca, o conserto que
    # só trocava a paleta (ou pedia a régua nova) remontava e o passo pulava («já encaixado»): o filme saía igual
    # 22/12: o filme em que a conferência reprovou o recorte da pessoa (`origem.sem_atras`) decide diferente (nada vai para trás)
    campos = ("modelo", "y", "y_trechos", "palavras") + (() if algo == ALGO_ANTES else ("aperto_trechos",))
    return hash_obj(algo, mot, {k: lg.get(k) for k in campos}, pl, edl.get("fontes"),
                    (edl.get("origem") or {}).get("paleta_destaque"), REGUA_DESTAQUE,
                    *(["sem_atras"] if (edl.get("origem") or {}).get("sem_atras") else []),
                    *_marca_do_cartao(edl))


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


def _so_elementos(edl: dict, fontes, cfg, detector, ler, W: int, H: int, threads: int, t_ini: float) -> dict | None:
    """22/12 (revisão): filme sem título nem legenda, mas com elemento na tela: o lugar dele também é conferido com o rosto medido.
    Antes o passo voltava daqui e a seta ou a foto ficavam no lugar que a análise supôs. None = nada a conferir (ou sem detector)."""
    from motor.etapas import elementos as ELEM
    tempos = ELEM.instantes(edl)
    if not tempos:
        return None
    detector = detector or _detector_padrao(cfg)
    if detector is None:
        return None
    rostos = _medir_rostos(edl, sorted(set(tempos)), ler or leitor_ffmpeg(fontes, edl), detector, W, H, threads)
    mud = encaixar_elementos(edl, rostos)
    rel = {"algo": ALGO, "amostras": len(rostos), "rostos": sum(1 for v in rostos.values() if v), "mudou": [], "resumo": None,
           "s": round(time.time() - t_ini, 2), **({"elementos": mud} if mud else {})}
    edl["origem"]["texto_rosto"] = {**rel, "marca": marca(edl)}
    return rel


def _voz(edl: dict) -> str:
    from motor.etapas.montagem.cortes import hash_voz
    try:
        return hash_voz(edl.get("voz") or [])
    except (KeyError, TypeError, ValueError):                 # voz incompleta: sem assinatura não há devolução
        return ""


def guardar_palavras_do_titulo(edl: dict, g: dict, todas: list, sai: set) -> None:
    """23/12: as palavras que esperaram o título sair ficam em `origem.palavras_do_titulo`, com a voz do momento."""
    dep = max(sai) + 1
    ja = (edl.get("origem") or {}).get("palavras_do_titulo") or {}
    antes = ja.get("palavras") or [] if ja.get("voz") == _voz(edl) else []     # (o título cresceu: as que já tinham saído continuam guardadas)
    edl.setdefault("origem", {})["palavras_do_titulo"] = {
        "de": round(float(g["de"]), 3), "ate": round(float(g["ate"]), 3), "voz": _voz(edl),
        "palavras": sorted([*antes, *(list(todas[k]) for k in sorted(sai))], key=lambda w: float(w[0])),
        "seguinte": list(todas[dep]) if dep < len(todas) else ja.get("seguinte") if antes else None}


TITULO_ESPERA_S = 0.6       # tela sem texto nenhum por menos que isto entre o título e o próximo texto: o título segura até ele


def esticar_titulo(OV, edl: dict, rostos: dict, H: int) -> list[dict]:
    """NO LUGAR, 23/12 (noite): o título saía, a fala dizia uma palavra que não segura página sozinha («algumas») e a tela ficava 0,4 s sem
    letra até o texto grande. O título que fica sozinho na tela, já no lugar dele, vai até o texto quando ali também não cobre rosto; a palavra
    solta espera com as outras (`guardar_palavras_do_titulo`)."""
    g = _gancho(edl)
    if g is None or not _legenda_do_overlay(edl):
        return []
    de, ate = float(g["de"]), float(g["ate"])
    prox = min((float(m["de"]) for m in edl.get("motion") or [] if isinstance(m, dict) and m is not g and OV.texto_e_fala(m) and float(m["de"]) >= ate), default=None)
    if prox is None or not 0.02 < prox - ate < TITULO_ESPERA_S or not TITULO_SOZINHO_MIN <= prox - de <= TITULO_SOZINHO_MAX:
        return []
    soltas = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if ate <= float(w[0]) < prox]
    if any(OV.S.tem_digito(w[2]) for w in soltas) or sum(1 for w in soltas if not OV.S.vazia(w[2])) > 1:
        return []                                             # sobra fala que faz página: a legenda a escreve
    if not _rostos_entre(rostos, ate, prox) or _custo_gancho({**g, "de": ate, "ate": prox}, rostos, H) > EPS:
        return []
    g["ate"] = round(prox, 3)
    return [{"texto": "gancho", "como": "segura até o próximo texto", "antes": round(ate, 3), "ate": g["ate"]}]


def devolver_palavras_do_titulo(edl: dict) -> int:
    """NO LUGAR, no começo da montagem (antes das réguas de número, preço proibido e texto dito, que julgam a palavra devolvida como
    qualquer outra): o título saiu do filme ou mudou de tempo -> as palavras que esperavam por ele voltam para a legenda, e o encaixe
    decide de novo. Com a fala mexida (outra voz) os tempos guardados não valem mais: nada volta. -> quantas voltaram."""
    o = edl.get("origem") or {}
    m = o.get("palavras_do_titulo")
    lg = edl.get("legendas")
    if not isinstance(m, dict) or not isinstance(lg, dict):
        return 0
    g = _gancho(edl)
    if g is not None and abs(float(g["de"]) - float(m["de"])) < 0.02 and abs(float(g["ate"]) - float(m["ate"])) < 0.02:
        return 0
    o.pop("palavras_do_titulo")
    if not m.get("voz") or m["voz"] != _voz(edl):
        return 0
    seg = m.get("seguinte")
    pal = [list(seg) if seg and abs(float(w[0]) - float(seg[0])) < 1e-3 and w[2] == seg[2] else w for w in lg.get("palavras") or []]
    tem = {round(float(w[0]), 3) for w in pal}
    volta = [w for w in m.get("palavras") or [] if round(float(w[0]), 3) not in tem]
    lg["palavras"] = sorted([*pal, *volta], key=lambda w: float(w[0]))
    return len(volta)


def encaixar(edl: dict, fontes, cfg=None, *, detector=None, ler=None, atras_possivel: bool | None = None,
             threads: int = 4) -> dict:
    """Ajusta o EDL NO LUGAR (gancho e legenda fora do rosto). Devolve o relatório (também gravado em origem.texto_rosto)."""
    t_ini = time.time()
    origem = edl.setdefault("origem", {})
    ant = origem.get("texto_rosto") or {}
    from motor.etapas.montagem import overlay as OV
    # 22/12 (conserto da junção): FILME ANTIGO SAI IGUAL. O filme resolvido e encaixado antes da régua de leitura fica marcado
    # (`legendas.leitura` = "antes": a quebra, a letra e a altura de antes) e, se nada do que decide o lugar do texto mudou
    # desde o encaixe dele, não é encaixado de novo só porque o passo ganhou versão (o açougue v14 remontado mudava de altura)
    antigo = OV.regua_de_antes(edl)
    if antigo and isinstance(edl.get("legendas"), dict) and not edl["legendas"].get("leitura"):
        edl["legendas"]["leitura"] = OV.LEITURA_ANTES
    elif OV.olhar_de_antes(edl):
        origem["olhar_legenda"] = OV.OLHAR_2212          # 23/12: o filme aprovado em 22/12 continua com a legenda que foi aprovada
    vale = (ALGO, ALGO_ANTES) if antigo else (ALGO, *OV.ALGOS_2212) if origem.get("olhar_legenda") == OV.OLHAR_2212 else (ALGO,)
    if ant.get("algo") in vale and ant.get("marca") and ant.get("marca") == marca(edl, ant.get("algo")):
        return {"pulado": True, "motivo": "já encaixado"}
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    if origem.get("sem_atras"):
        # 22/12: a conferência reprovou o recorte da pessoa neste filme. O primeiro título de trás vira título da frente e passa
        # pelo caminho de sempre (lugar livre fora do rosto, legenda em volta dele). (revisão) Só UM: este passo encaixa um
        # título da frente por filme; os outros continuam marcados de trás e a composição os põe na frente pela reserva
        if _gancho(edl) is None:
            for m in sorted(_titulos_de_tras(edl), key=lambda x: float(x.get("de") or 0))[:1]:
                m.pop("atras", None)
    g = _gancho(edl)
    tem_leg = _legenda_do_overlay(edl)
    de_tras = _titulos_de_tras(edl)
    if g is None and not tem_leg and not de_tras:
        decidir_impacto(edl, {}, W, H)                   # 23/12: sem quadro lido vale a cor da família
        return _so_elementos(edl, fontes, cfg, detector, ler, W, H, threads, t_ini) or {"pulado": True, "motivo": "sem texto para encaixar"}
    if detector is None:
        detector = _detector_padrao(cfg)
    if detector is None:
        # 16/12: sem detector a altura ainda fica estável no plano (alinhar não precisa de rosto); a cor fica como está
        alinhados = _alinhar_no_edl(edl, None, W, H) if tem_leg else None
        decidir_impacto(edl, {}, W, H)
        return {"pulado": True, "motivo": "sem detector de rosto no disco", **({"trechos_alinhados": alinhados} if alinhados is not None else {})}
    if ler is None:
        ler = leitor_ffmpeg(fontes, edl)
    if atras_possivel is None:
        atras_possivel = mascara_pessoa_no_disco(cfg)
    if origem.get("sem_atras"):                          # 22/12: a conferência reprovou o recorte neste filme: nada novo vai para trás
        atras_possivel = False

    # 1) instantes a amostrar: o título a cada 0,45 s; cada página da legenda no meio de cada plano que ela atravessa
    tempos: set[float] = set()
    if g is not None:
        a, b = float(g["de"]), float(g["ate"])
        t = a + 0.15
        while t < b - 0.05:
            tempos.add(round(t, 3))
            t += PASSO_GANCHO
    for m in edl.get("motion") or []:                    # 23/12: o lugar da tarja de nome e o fundo do texto de impacto
        if isinstance(m, dict) and m.get("modelo") in ("chip", "palavra_tela", "quadro_pedido"):
            t = float(m["de"]) + 0.1
            while t < float(m["ate"]):
                tempos.add(round(t, 3))
                t += PASSO_GANCHO
    for m in de_tras:                                    # 22/12: o título de trás também é medido (a reserva na frente dele)
        t = float(m["de"]) + 0.15
        while t < float(m["ate"]) - 0.05:
            tempos.add(round(t, 3))
            t += PASSO_GANCHO
    # (23/12: medidas sem a lista, que cala a legenda: se ela sair, as páginas dela voltam e precisam do rosto)
    paginas0 = _paginas(OV, {**edl, "motion": [m for m in edl.get("motion") or [] if m.get("modelo") != "lista_mao"]}, W, H) if tem_leg else []
    for pg in paginas0:
        for t in _amostras_pagina(edl, pg["de"], pg["ate"]):
            tempos.add(t)
        # 22/12 (conserto da junção; açougue: «super» gigante nasceu sobre a testa 0,4 s depois do instante medido): a página
        # também é medida no instante em que a palavra grande nasce
        for t in _nasce_a_grande(pg):
            tempos.add(t)
    from motor.etapas import elementos as ELEM            # 22/12: o rosto também é medido onde há elemento na tela
    tempos.update(ELEM.instantes(edl))
    novo = OV.tela_dita(edl)                             # 23/12 (noite): a palavra na tela sai de cima do queixo e da letra da cena
    if novo:
        tempos.update(LT.instantes(edl))
        if g is not None:                                # (e onde o título pode esperar o próximo texto: `esticar_titulo`)
            tempos.update(round(float(g["ate"]) + 0.1 * k, 3) for k in range(1, 6))
    letras: dict = {}
    fundos: dict = {}
    uma = not OV.olhar_de_antes(edl)                     # 23/12: o olhar de hoje (uma altura de legenda, texto de impacto medido)
    mud_rot: list = []
    if uma:
        for m in _rotulos(edl):
            tempos.update(round(float(m["de"]) + (float(m["ate"]) - float(m["de"])) * k / 5, 3) for k in range(5))
    rostos = _medir_rostos(edl, sorted(tempos), ler, detector, W, H, threads, fundos=fundos, **({"letras": letras, "ler_letra": set(LT.instantes(edl))} if novo else {}))
    if uma:
        rostos = sem_fantasma(edl, rostos)
        mud_rot = encaixar_quadros(edl, rostos, W, H) + tirar_rotulo_do_rosto(edl, rostos, W, H)
        if novo:
            mud_pt, av_pt = LT.por_no_lugar(edl, rostos, letras, W, H, EPS)
            mud_rot += mud_pt
            origem.setdefault("avisos", []).extend(a for a in av_pt if a not in origem["avisos"])
        _lista_no_piso(edl)                              # antes de decidir a legenda: ela só cala os itens da lista que se lê
    chips = subir_chips(edl, rostos, W, H) if uma and tem_leg else []
    if not any(rostos.values()) and not (uma and tem_leg):          # (23/12: sem rosto, a altura única do filme também é decidida)
        rel = {"algo": ALGO, "amostras": len(rostos), "rostos": 0, "mudou": mud_rot, "s": round(time.time() - t_ini, 2),
               "resumo": None}
        if tem_leg:                                      # 16/12: sem rosto, a altura e a cor do destaque ainda valem
            alinhados = _alinhar_no_edl(edl, None, W, H)
            if alinhados is not None:
                rel["trechos_alinhados"] = alinhados
            rel["destaque"] = decidir_destaque(edl, fundos, W, H)
            rel["saltos_no_plano"] = saltos_no_plano(edl, W, H)
        rel["impacto"] = decidir_impacto(edl, fundos, W, H)
        if _titulos_de_tras(edl):
            rel["reserva_frente"] = reservas_frente(OV, edl, rostos, _obstaculos(edl, W, H), W, H)
        mud_elem = encaixar_elementos(edl, rostos)       # 22/12: sem rosto, a legenda alinhada ainda pode ter ido para cima dele
        if mud_elem:
            rel["elementos"] = mud_elem
        origem["texto_rosto"] = {**rel, "marca": marca(edl)}
        return rel

    obst = _obstaculos(edl, W, H)
    antes = _cruzamentos(OV, edl, rostos, W, H)
    mudou, como_g = list(mud_rot), None
    # 22/12 (conferência do açougue v17: o conserto subiu a legenda para 0,44 para sair do cartão, este passo viu rosto ali, apagou o
    # trecho e a legenda voltou para cima do cartão): a altura que o conserto escreveu por causa do cartão (`origem.cartao_legenda`) é
    # provisória, medida sem rosto. Ela sai da conta e o plano é decidido de novo aqui, com o rosto e com o cartão como obstáculo duro
    do_cartao = [[round(float(v), 3) for v in x] for x in origem.get(CARTAO_LEGENDA) or [] if isinstance(x, list) and len(x) == 3]
    trechos_antigos = [tr for tr in ((edl.get("legendas") or {}).get("y_trechos") or [])
                       if list(tr) not in [list(x) for x in (ant.get("trechos_escritos") or [])]
                       and [round(float(v), 3) for v in tr] not in do_cartao]
    # 2) título do gancho (conta a legenda que divide a tela com ele)
    # 23/12 (o filme aprovado da produção): o título da abertura fica SOZINHO na tela. A legenda colada em cima dele (quatro linhas de
    # dois estilos) lia como amontoado. Título comprido (mais de 3,5 s) segue a regra de antes: só espera se tocar nele
    # O preço dito junto com o título não some da tela (biscoito: «a partir de 39 | centavos»): com número na fala, a regra de antes
    regua2 = int(origem.get("fala_regua") or 0) >= 2
    tit = g if g is not None else next((m for m in _titulos_de_tras(edl) if m.get("id") == "gancho"), None) if regua2 else None      # já de trás: a segunda volta
    ditas = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if tit is not None and float(tit["de"]) - 0.05 <= float(w[0]) < float(tit["ate"])]
    # 30/12 (prova real: «vamos falar de 5 por 2» com o título «ESCALA 5x2»): o número que o título já escreve não some da tela. Com a legenda
    # dividindo o lugar, o título que o dono pediu grande saía com 34 px
    no_titulo = set(re.findall(r"\d+", " ".join(str(x) for x in ((tit or {}).get("props") or {}).get("linhas") or [])))
    dinheiro = any(re.search(r"r\$|\d,\d{2}|^(?:reais|real|centavos?)\b", str(w[2]).lower()) for w in ditas)      # preço nunca espera o título
    numero_so_na_fala = dinheiro or any(not set(re.findall(r"\d+", str(w[2]))) <= no_titulo for w in ditas)
    sozinho = (tit is not None and uma and not numero_so_na_fala
               and TITULO_SOZINHO_MIN <= float(tit["ate"]) - float(tit["de"]) <= TITULO_SOZINHO_MAX)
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
            # (sozinho, a legenda espera ele sair: ela não empurra o título do lugar que a direção escolheu)
            c_l = _custo_legenda_no_gancho(OV, teste, gt, rostos, obst, W, H) if tem_leg and not (sozinho and not atras) else 0.0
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
        if novo and sozinho and not g.get("atras"):
            mudou += esticar_titulo(OV, edl, rostos, H)
    # 22/12: o título de trás pode ter de entrar na frente (a composição decide quadro a quadro). O lugar dele na frente é
    # escolhido já, sem a legenda, e a legenda é posta em volta desse lugar: os dois planos (atrás e na frente) cabem na tela
    obst_res = list(obst) + _extra_gancho(edl, W, H)       # (revisão) o título da frente também é obstáculo para a reserva
    obst_tit, com_lugar = list(obst), set()
    for m in _titulos_de_tras(edl):
        r0 = reserva_frente(m, rostos, obst_res, [], W, H)
        if r0 is not None:
            com_lugar.add(m.get("id"))
            obst_tit.append((float(m["de"]), float(m["ate"]), _caixa_ds(TC.caixa_gancho(m.get("props") or {}, W, H), r0[0] * H, r0[1])))
    # 22/12 (açougue v18): para a legenda o rótulo vale com respiro (a página não fica colada nele); o título segue com a placa
    obst_leg = _obstaculos_legenda(edl, W, H) + obst_tit[len(obst):]
    # 29/12 (abertura do açougue: «PRA VOCÊ QUE» escrito em cima de «RESOLVE»): o título de trás também é letra na tela. A legenda só
    # conhecia o lugar guardado para ele na frente, fugia dele e caía no título de verdade. Só no filme que nasceu com a régua 2 da fala
    if regua2:
        obst_leg = obst_leg + [(float(m["de"]), float(m["ate"]), TC.caixa_gancho(m.get("props") or {}, W, H)) for m in _titulos_de_tras(edl)]
    leg_orig = copy.deepcopy(edl.get("legendas")) if tem_leg else None

    def decidir_legenda() -> tuple[dict, dict, list]:
        """Passos 3 e 4 (altura do filme, altura própria dos planos, alinhamento aos cortes, cor do destaque). -> (relatório da
        altura, extras do relatório, entradas para `mudou`)."""
        # 3) legenda: y do filme + altura própria dos planos em que ainda cruza
        lg = edl["legendas"]
        y_antes = float(lg.get("y", 0.62 if lg.get("modelo") != "legenda_cinema" else 0.72))
        lg_t = dict(lg)
        lg_t["y_trechos"] = trechos_antigos
        lg_t.pop("aperto_trechos", None)                 # 22/12: o aperto é deste passo e é decidido de novo, do zero
        edl["legendas"] = lg_t
        paginas = _paginas(OV, edl, W, H)
        y_novo, escritos = _decidir_legenda(edl, paginas, rostos, obst_leg, y_antes, trechos_antigos, W, H)
        lg_t["y"] = y_novo
        if trechos_antigos or escritos:
            lg_t["y_trechos"] = trechos_antigos + escritos
        else:
            lg_t.pop("y_trechos", None)
        rel_y = {"y_antes": y_antes, "y": y_novo, "trechos": escritos}
        mud = [{"texto": "legenda", **rel_y}] if abs(y_novo - y_antes) > 1e-6 or escritos else []
        # 4) 16/12: altura estável (cada plano com uma altura, troca só no corte) e cor do destaque pelo fundo de cada página
        ex: dict = {}
        av_alt: list = []
        alinhados = _alinhar_no_edl(edl, rostos, W, H, obst=obst_leg, avisos=av_alt)
        if alinhados is not None:
            ex["trechos_alinhados"] = alinhados
        if av_alt:
            ex["avisos_altura"] = av_alt
        # 22/12 (segunda volta; açougue v10: com a letra no piso de leitura de 92 px a página de 5 palavras ficou mais alta e 4
        # páginas caíram na testa do açougueiro): onde a página do tamanho de leitura ainda cruza o rosto, o plano aperta
        apertos, y_ap = _apertar_legenda(OV, edl, rostos, obst_leg, trechos_antigos, W, H)
        if apertos:
            ex["aperto"] = apertos
            rel_y["trechos"] = list(rel_y["trechos"]) + y_ap
            mud.append({"texto": "legenda", "como": "apertou no plano", "trechos": apertos})
        ex["destaque"] = decidir_destaque(edl, fundos, W, H)
        ex["saltos_no_plano"] = saltos_no_plano(edl, W, H)
        return rel_y, ex, mud

    leg_rel, extra_rel, mud_leg = decidir_legenda() if tem_leg else (None, {}, [])
    # 22/12 (batida de loja, filme 1 v11): o título desceu para fora do rosto e a legenda do começo ficou sem lugar: no desenho
    # final ela cobria 69 px do título (2,8:1 de contraste) e o conserto cedeu a volta ao diretor pago. Se, DEPOIS de decidida a
    # altura, a legenda ainda toca o título que este passo moveu, ela espera o título sair (ele já diz o que a fala diz) e a
    # altura do resto do filme é decidida de novo, sem as palavras que saíram
    leg_titulo = None
    if tem_leg and tit is not None and ((sozinho and regua2 and tit.get("id") in com_lugar) or not tit.get("atras")) and (sozinho or (como_g is not None and legenda_toca_o_titulo(OV, edl, tit, W, H))):
        de_g, ate_g = float(tit["de"]), float(tit["ate"])
        todas = leg_orig.get("palavras") or []                # (22/12: a marca de fim de frase da palavra tirada passa para a seguinte)
        sai = {k for k, w in enumerate(todas) if de_g - 0.05 <= float(w[0]) < ate_g}
        if not OV.regua_de_antes(edl):                        # a unidade do número que saiu sai com ele («39 | centavos é o nosso»)
            while sai and max(sai) + 1 < len(todas) and OV.S.tem_digito(todas[max(sai)][2]) | (OV.S.nu(todas[max(sai)][2]) == "e" and OV.S.tem_digito(todas[max(sai) - 1][2])):
                k = max(sai) + 1
                if not (OV.S.tem_digito(todas[k][2]) or OV.S.nu(todas[k][2]) in OV._UNIDADE_DE_PRECO | {"e"}) or float(todas[k][0]) - float(todas[k - 1][1]) > 0.6:
                    break
                sai.add(k)
        fica = OV.S.sem_palavras(todas, sai)
        tiradas = len(todas) - len(fica)
        if tiradas:
            edl["legendas"] = {**leg_orig, "palavras": fica}
            guardar_palavras_do_titulo(edl, tit, todas, sai)
            leg_titulo = {"de": round(de_g, 3), "ate": round(ate_g, 3), "tiradas": tiradas}
            tem_leg = _legenda_do_overlay(edl)
            leg_rel, extra_rel, mud_leg = decidir_legenda() if tem_leg else (None, {}, [])
            mudou.append({"texto": "legenda", "como": "espera o título sair", **leg_titulo})
    # 22/12 (conferência do açougue v17): o cartão da janela pedido pelo dono vale mais que a legenda. Se, DEPOIS de decidida a altura
    # (subir, descer, menos palavras por página), uma página ainda toca o lugar reservado dele, ela espera o cartão sair: as palavras
    # daquelas páginas não são desenhadas e o resto do filme é decidido de novo sem elas
    leg_cartao = None
    if tem_leg and _cartoes_no_ar(obst):
        tocam = paginas_no_cartao(OV, edl, obst, W, H, rostos)
        todas = (edl.get("legendas") or {}).get("palavras") or []
        fora = {k for k, w in enumerate(todas) if any(a - 1e-3 <= float(w[0]) < b - 1e-3 for a, b in tocam)}
        if any(o.quadro for *_, o in _cartoes_no_ar(obst)):
            fora = OV.S.com_o_resto_da_negacao(todas, fora)
        if fora:
            base = dict(leg_orig, palavras=todas)             # as palavras de agora (o título pode já ter tirado as dele)
            edl["legendas"] = {**base, "palavras": OV.S.sem_palavras(todas, fora)}
            leg_cartao = {"de": round(min(a for a, _ in tocam), 3), "ate": round(max(b for _, b in tocam), 3), "tiradas": len(fora)}
            tem_leg = _legenda_do_overlay(edl)
            leg_rel, extra_rel, mud_leg = decidir_legenda() if tem_leg else (None, {}, [])
            mudou.append({"texto": "legenda", "como": "espera o cartão sair", **leg_cartao})
    # 22/12 (açougue v18): a página que, com a altura já decidida, ainda fica colada num rótulo, ou que só sairia do rosto
    # colando nele (rosto fechado, chip embaixo), espera o rótulo sair: as palavras dela não são desenhadas e o resto do filme
    # é decidido de novo. Como na espera do título, saem de `legendas.palavras` com a marca de fim de frase passando para a
    # palavra seguinte. No máximo duas voltas.
    leg_rotulo = []
    for _volta in range(2):
        if not tem_leg:
            break
        try:
            col = coladas_no_rotulo(OV, edl, W, H, rostos)
        except Exception:  # noqa: BLE001 - sem a medida da página a legenda fica onde foi decidida
            col = []
        if not col:
            break
        base = {**leg_orig, "palavras": edl["legendas"].get("palavras") or []}     # já sem as que esperam o título
        ts = [t for c in col for t in c["palavras"]]
        fora = {k for k, w in enumerate(base["palavras"]) if any(abs(float(w[0]) - t) < 2e-3 for t in ts)}
        if not fora:
            break
        edl["legendas"] = {**base, "palavras": OV.S.sem_palavras(base["palavras"], fora)}
        leg_rotulo += [{"de": c["de"], "ate": c["ate"], "rotulo": c["rotulo"], "como": c["como"]} for c in col]
        tem_leg = _legenda_do_overlay(edl)
        leg_rel, extra_rel, mud_leg = decidir_legenda() if tem_leg else (None, {}, [])
        mudou.append({"texto": "legenda", "como": "espera o rótulo sair", "paginas": [[c["de"], c["ate"]] for c in col], "tiradas": len(fora)})
    mudou += mud_leg
    # 22/12 (batida de loja do Super Kal, filme 1 v8 e v10: «10 OFERTAS SEM COLA EM 60S» em cima do rosto): o título de trás
    # que a composição não consegue deixar legível (ou cujo recorte a conferência reprovou) entra NA FRENTE. Antes entrava no
    # lugar de trás, que é em cima da pessoa. Agora este passo já deixa escrito para onde ele vai na frente, fora do rosto
    if _titulos_de_tras(edl):
        extra_rel["reserva_frente"] = reservas_frente(OV, edl, rostos, obst_res, W, H)
    # 22/12: com o rosto medido e a legenda na altura final, o elemento que ficou em cima muda de lugar ou sai (o texto manda)
    listas = sum(1 for m in edl.get("motion") or [] if m.get("modelo") == "lista_mao")
    mud_elem = encaixar_elementos(edl, rostos)
    if tem_leg and uma and sum(1 for m in edl.get("motion") or [] if m.get("modelo") == "lista_mao") < listas:
        edl["legendas"] = {**leg_orig, "palavras": edl["legendas"].get("palavras") or []}     # 23/12: a lista saiu, a legenda volta ali
        leg_rel, extra_rel, _mud = decidir_legenda()
    if mud_elem:
        extra_rel["elementos"] = mud_elem
    extra_rel["impacto"] = decidir_impacto(edl, fundos, W, H)
    if novo and tem_leg:
        try:
            avs = [f"fala sem letra na tela de {a:.1f} a {b:.1f} s: «{t}»".replace(".", ",", 2) for a, b, t in OV.fala_sem_letra(edl)]
            origem.setdefault("avisos", []).extend(x for x in avs if x not in origem["avisos"])
        except Exception:  # noqa: BLE001 - o aviso nunca derruba o encaixe
            pass
    depois = _cruzamentos(OV, edl, rostos, W, H)
    resumo = _resumo(como_g, leg_rel, mudou)
    rel = {"algo": ALGO, "detector": getattr(detector, "nome", "?"), "amostras": len(rostos),
           "rostos": sum(1 for v in rostos.values() if v), "mudou": mudou,
           "cruzamentos_previstos": {"antes": antes, "depois": depois},
           "trechos_escritos": (leg_rel or {}).get("trechos") or [], "s": round(time.time() - t_ini, 2), "resumo": resumo,
           **({"legenda_no_titulo": leg_titulo} if leg_titulo else {}), **({"legenda_no_rotulo": leg_rotulo} if leg_rotulo else {}),
           **({"legenda_no_cartao": leg_cartao} if leg_cartao else {}), **({"chips_no_alto": chips} if chips else {}), **extra_rel}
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
    ap = next((m for m in mudou if m.get("como") == "apertou no plano"), None)
    if ap:                                                 # 22/12: a letra de leitura não cabia fora do rosto naquele plano
        n = len(ap.get("trechos") or [])
        partes.append(f"legenda com menos palavras por página ou sem palavra grande em {n} plano{'s' if n > 1 else ''}")
    ct = next((m for m in mudou if m.get("como") == "espera o cartão sair"), None)
    if ct:                                                 # 22/12: nenhuma altura da legenda ficava fora do cartão da janela
        partes.append(f"legenda espera o cartão da janela sair ({ct.get('tiradas')} palavra{'s' if (ct.get('tiradas') or 0) > 1 else ''} fora da tela)")
    er = sum(len(m.get("paginas") or []) for m in mudou if m.get("como") == "espera o rótulo sair")
    if er:                                                 # 22/12: sem lugar fora do rosto e longe do rótulo
        partes.append(f"legenda espera o rótulo sair em {er} página{'s' if er > 1 else ''}")
    rt = sum(1 for m in mudou if m.get("texto") == "rotulo")
    if rt:
        partes.append(f"{rt} etiqueta{'s saíram' if rt > 1 else ' saiu'} de cima do rosto")
    return "Texto encaixado fora do rosto: " + ", ".join(partes)


def _paginas(OV, edl: dict, W: int, H: int) -> list[dict]:
    out = []
    for cam in OV.camadas_legenda(edl):
        for pg in TC.layout_legenda(cam, W, H):
            pg["camada"] = cam
            out.append(pg)
    return out


def _nasce_a_grande(pg: dict) -> list[float]:
    """Os instantes em que a palavra grande da página aparece (0,12 s depois de ela nascer, já no tamanho cheio)."""
    out = []
    for w in ((pg.get("camada") or {}).get("props") or {}).get("palavras") or []:
        try:
            if isinstance(w, dict) and w.get("chave") and float(pg["de"]) <= float(w["i"]) + 0.12 < float(pg["ate"]) - 0.03:
                out.append(round(float(w["i"]) + 0.12, 3))
        except (KeyError, TypeError, ValueError):
            continue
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


def fundo_no_filme(quadro, janela: tuple, W: int, H: int) -> np.ndarray | None:
    """16/12: o que o filme mostra naquele instante (a janela do plano no quadro da fonte), reduzido a W/REDUZ x H/REDUZ,
    para medir o fundo da legenda sem guardar o quadro inteiro. Sem a cor do plano (a grade muda pouco a luminância; a
    folga fica no limiar)."""
    import cv2
    fh, fw = quadro.shape[:2]
    x0, y0, ww, wh = janela
    a, b = max(0, int(round(x0))), min(fw, int(round(x0 + ww)))
    c, d = max(0, int(round(y0))), min(fh, int(round(y0 + wh)))
    if b - a < 4 or d - c < 4:
        return None
    return cv2.resize(quadro[c:d, a:b], (max(1, W // REDUZ), max(1, H // REDUZ)), interpolation=cv2.INTER_AREA)


def _medir_rostos(edl, tempos, ler, detector, W, H, threads, fundos: dict | None = None, letras: dict | None = None, ler_letra=()) -> dict[float, list]:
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
        jan: list = []
        try:
            out[t] = [] if q is None else rostos_no_quadro(p, t, q, detector, W, H, janela_out=jan)
        except Exception:  # noqa: BLE001
            out[t] = []
        if letras is not None and t in ler_letra and q is not None and jan:
            try:                                             # 23/12: a letra que a cena já mostra (nome na roupa, placa), no que o filme mostra
                x0, y0, ww, wh = (int(round(v)) for v in jan[0])
                letras[t] = LT.letra_na_cena(q[max(0, y0):y0 + wh, max(0, x0):x0 + ww], W, H)
            except Exception:  # noqa: BLE001 - sem essa medida a palavra só desvia do rosto
                pass
        if fundos is not None and q is not None and jan:
            try:
                f = fundo_no_filme(q, jan[0], W, H)
                if f is not None:
                    fundos[t] = f
            except Exception:  # noqa: BLE001 - sem o fundo naquele instante: a cor do destaque fica como está
                pass
    return out


def sem_fantasma(edl: dict, rostos: dict) -> dict:
    """23/12 (açougue, 18,5 s: o detector viu um rosto de 110 px na boca do moedor, num quadro só, e a legenda pulou de altura por
    ele). O rosto com menos de metade da altura do maior do plano só conta se aparece no mesmo lugar em outro instante do plano."""
    out = dict(rostos)
    for p in edl.get("planos") or []:
        ts = [t for t in rostos if float(p["t0"]) <= t < float(p["t1"]) and rostos[t]]
        if len(ts) < 2:
            continue
        maior = max(r[3] - r[1] for t in ts for r in rostos[t])
        for t in ts:
            out[t] = [r for r in rostos[t] if r[3] - r[1] >= 0.5 * maior or any(sobrepoe(r, o) > 0 for u in ts if u != t for o in rostos[u])]
    return out


CHIP_ALTO = 330            # px (o y do rótulo): o lugar da tarja de nome quando a legenda ocupa a faixa de baixo


def subir_chips(edl: dict, rostos: dict, W: int, H: int) -> list[str]:
    """NO LUGAR, 23/12 (açougue v23): a tarja de nome mora na faixa da legenda (y 1290 a 1480) e era por ela que a legenda subia, uma
    vez para o peito e outra para cima da cabeça. A tarja é que sai: vai para o alto à esquerda (ou logo abaixo do rótulo que
    divide a tela com ela) quando ali não há rosto nem outro texto. Sem lugar, fica, e a legenda desvia. -> ids que subiram"""
    out = []
    mot = [m for m in edl.get("motion") or [] if isinstance(m, dict)]
    for m in mot:
        p = m.get("props")
        if m.get("modelo") != "chip" or not isinstance(p, dict) or p.get("y") is not None:
            continue
        de, ate = float(m["de"]), float(m["ate"])
        outros = [(o.get("modelo"), cx) for o in mot if o is not m and min(ate, float(o["ate"])) - max(de, float(o["de"])) > 0.04
                  and (cx := TC.caixa_camada(o, W, H)) is not None]
        opaca = any(str(o.get("modelo")).startswith(("cartao", "fecho", "vitrine")) and float(o["de"]) < ate and float(o["ate"]) > de for o in mot)
        rs = [r for _, lista in _rostos_entre(rostos, de, ate) for r in lista]
        for y in () if opaca else [CHIP_ALTO * H / 1920, *(cx[3] + 24 for mod, cx in outros if mod == "rotulo")]:
            cx = TC.placa_do_chip({**p, "y": y}, W, H)
            if cx[3] <= H * 0.45 and not any(sobrepoe(cx, o) > 0 for _, o in outros) and all(custo_rosto([cx], r, H) <= EPS for r in rs):
                p["y"] = int(y)
                out.append(str(m.get("id")))
                break
    return out


def _rotulos(edl: dict) -> list[dict]:
    return [m for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "rotulo" and isinstance(m.get("props"), dict)]


ROTULO_MIN_S = 1.2         # menos que isto ninguém lê a etiqueta
ETIQUETA_NO_PEITO = (0.44, 0.48, 0.52)      # topo da etiqueta, em frações da altura: abaixo do queixo e acima da legenda


def tirar_rotulo_do_rosto(edl: dict, rostos: dict, W: int, H: int) -> list[dict]:
    """NO LUGAR, 23/12 (açougue): a pessoa chega perto da câmera e a etiqueta do alto fica em cima da boca, ou do boné, dela. Passa para a direita
    quando ali não há rosto nem outra peça; sem lugar, sai com o som dela: etiqueta colada no boné parece erro de montagem."""
    from motor.etapas import camadas as CAM
    out = []
    for m in _rotulos(edl):
        p, de, ate = m["props"], float(m["de"]), float(m["ate"])
        cx = TC.caixa_rotulo(p, W)
        rs = [(t, (a, r[1] - 0.4 * (r[3] - r[1]), b, c)) for t, lista in _rostos_entre(rostos, de, ate) for r in lista for a, _, b, c in (protegido(r, H),)]
        bate = min((t for t, r in rs if sobrepoe(cx, r) > 0), default=None)
        if bate is None:
            continue
        outros = [c for a, b, c in _obstaculos({**edl, "motion": [o for o in edl["motion"] if o is not m]}, W, H) if a < ate and b > de]
        x = cx[0] + W - TC.ZONA["direita"] - cx[2]
        if not any(sobrepoe(TC.caixa_rotulo({**p, "x": x}, W), r) > 0 for r in [r for _, r in rs] + outros):
            p["x"] = int(x)
            out.append({"texto": "rotulo", "como": "foi para a direita", "id": m.get("id")})
            continue
        desceu = m.get("id") in ((edl.get("origem") or {}).get("texto_desceu") or ())
        # 23/12 (noite): a etiqueta que era o texto grande da direção (`texto_tela.fala_do_texto`) pode ser a oferta ou a data: antes de sair, ela
        # procura lugar no peito da pessoa, entre o queixo e a legenda
        livre = next(((x2, y2) for y2 in (ETIQUETA_NO_PEITO if desceu else ()) for x2 in (cx[0], x)
                      if not any(sobrepoe(TC.caixa_rotulo({**p, "x": x2, "y": y2 * H}, W), r) > 0 for r in [r for _, r in rs] + outros)), None)
        if livre:
            p["x"], p["y"] = int(livre[0]), int(livre[1] * H)
            out.append({"texto": "rotulo", "como": "desceu para baixo do queixo", "id": m.get("id")})
            continue
        corte = max((float(q["t0"]) for q in edl.get("planos") or [] if float(q["t0"]) <= bate + 1e-3), default=0.0)
        if corte - de >= ROTULO_MIN_S:                         # o plano em que ela entrou tem espaço: sai no corte, antes do rosto
            m["ate"] = round(corte, 3)
            out.append({"texto": "rotulo", "como": "sai no corte, antes do rosto", "id": m.get("id")})
        else:
            CAM.tirar(edl, m)
            out.append({"texto": "rotulo", "como": "saiu: ficaria em cima do rosto", "id": m.get("id")})
            if desceu:
                av = f"o texto «{p.get('titulo')}» saiu da tela: o rosto ocupa todos os lugares dele, e a fala não diz isso"
                edl["origem"].setdefault("avisos", []).extend([av] if av not in edl["origem"].get("avisos", []) else [])
    return out


def _lista_no_piso(edl: dict) -> list[dict]:
    """As listas do filme, NO LUGAR com o corpo no piso da letra da legenda ou acima dele."""
    from motor.etapas.montagem import overlay as OV
    piso = round(OV.CINETICA_PISO_TAMANHO / TC.W_PADRAO, 4)
    listas = [m for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "lista_mao" and isinstance(m.get("props"), dict)]
    for m in listas:
        m["props"]["corpo"] = max(piso, float(m["props"].get("corpo") or 0))
    return listas


def encaixar_elementos(edl: dict, rostos: dict) -> list[dict]:
    """`elementos.encaixar_no_rosto` com a régua de leitura da lista (23/12, açougue v23: três itens a 56 px, ilegíveis no celular): a
    lista entra no piso da letra da legenda (overlay.CINETICA_PISO_TAMANHO) e, se só cabe menor que ele, não entra: a legenda diz."""
    from motor.etapas import camadas as CAM
    from motor.etapas import elementos as ELEM
    from motor.etapas.montagem import overlay as OV
    if not OV.olhar_de_antes(edl):
        _lista_no_piso(edl)
    return ELEM.encaixar_no_rosto(edl, rostos)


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


PISO_PAINEL = 58          # 30/12: o título com painel que o dono pediu «grande» nunca sai menor que isto (px)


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
    if atras_possivel and not p0.get("placa"):               # 30/12: o título com painel pedido pelo dono não vai para trás da pessoa
        out.append(("atras", {**p0, "y": Y_ATRAS}, True))
    if p0.get("placa") and len(p0.get("linhas") or []) > 1:   # 30/12: no painel encolhe só a linha maior: a primeira segue na largura toda
        for mx in (104, 94, 86):
            out += posicoes({**p0, "maximo": mx}, f"_menor{mx}")
    tams = TC.tamanho_gancho(p0, W)
    if tams:
        piso = PISO_PAINEL if p0.get("placa") else 34
        for f in (0.85, 0.72, 0.6):
            out += posicoes({**p0, "tamanho": max(piso, int(min(tams) * f))}, f"_menor{int(f * 100)}")
    return out


# ---------------------------------------------------------------- legenda
def _custo_pagina(pg: dict, y: float, rostos: dict, obst: list, extra: list, H: int, zona: dict | None = None) -> float:
    """Cruzamento médio da página com os rostos dos instantes dela + batida em rótulo/chip/título no ar junto."""
    rects = TC.posicionar(pg, y, H)
    amostras = _rostos_entre(rostos, pg["de"], pg["ate"])
    c = (sum(sum(custo_rosto(rects, r, H) for r in rs) for _, rs in amostras) / len(amostras)) if amostras else 0.0
    bate = 0.0
    for a, b, o in list(obst) + list(extra):
        if a < pg["ate"] and b > pg["de"]:
            toca = sum(sobrepoe(r, o) for r in rects)
            bate += toca + (PESO_CARTAO if toca > 0 and isinstance(o, CaixaCartao) else 0.0)      # 22/12: o cartão do dono não se cobre
            if isinstance(o, CaixaCartao) and o.quadro:        # 30/12: nem foge dele para baixo da zona segura (atrás dos botões do Reels)
                bate += PESO_CARTAO * _fora_da_zona(pg, y, H, zona)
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
            total += min(_custo_pagina(pg, y, rostos, obst, extra, H, FMT.zona(W, H)) for y in GRADE_Y)
    return total


def _meio(pg: dict, y: float, H: int) -> float:
    """O centro (fração da altura) em que o kit desenha o bloco da página pedida em `y`, já com as travas dele."""
    alt = pg["base"] - pg["topo"]
    return (min(max(H * y - alt / 2, pg["topoZ"]), pg["baseZ"] - alt) + alt / 2) / H


def _olhar_de_antes(edl: dict) -> bool:
    from motor.etapas.montagem import overlay as OV
    return OV.olhar_de_antes(edl)


def _plano_da_pagina(edl: dict, pg: dict) -> dict | None:
    melhor, dur = None, 0.0
    for p in edl.get("planos") or []:
        d = min(pg["ate"], float(p["t1"])) - max(pg["de"], float(p["t0"]))
        if d > dur + 1e-9:
            melhor, dur = p, d
    return melhor


PESO_ZONA = 0.5            # a página fora da zona segura vale meio rosto coberto: sai dali, mas não para cima do rosto


def _decidir_legenda(edl, paginas, rostos, obst, y_antes, trechos_fixos, W, H) -> tuple[float, list]:
    extra = _extra_gancho(edl, W, H)
    # páginas que já têm altura de um trecho que não é deste passo ficam fora da conta (a direção decidiu)
    livres = [pg for pg in paginas if not any(min(pg["ate"], tr[1]) - max(pg["de"], tr[0]) >= 0.5 * max(1e-6, pg["ate"] - pg["de"])
                                              for tr in trechos_fixos)]
    if not livres:
        return y_antes, []
    # 30/12 (prova real: a letra do pedido, Montserrat em 2 linhas, desceu para 0,75 e passou 54 px da zona segura em 108 quadros): a legenda
    # clássica e a de adesivo são desenhadas onde o motor manda; só a cinética e a de cinema o kit empurra para dentro da zona (`_meio`)
    presa = lambda pg: not _olhar_de_antes(edl) and str((pg.get("camada") or {}).get("modelo") or "") in ("legenda", "legenda_adesivo")      # noqa: E731
    zona = FMT.zona(W, H)                                  # a do formato: com a do 9:16, o quadrado e o 4:5 subiam a legenda para a boca
    vaza = {id(pg): {y: presa(pg) and _fora_da_zona(pg, y, H, zona) > 0 for y in GRADE_Y + [y_antes]} for pg in livres}
    tab = {id(pg): {y: _custo_pagina(pg, y, rostos, obst, extra, H, zona) + PESO_ZONA * vaza[id(pg)][y] for y in GRADE_Y + [y_antes]} for pg in livres}

    def soma(pgs, y):
        return sum(tab[id(pg)][y] for pg in pgs)

    # 23/12 (açougue v23: a legenda ia do peito ao balcão e para cima da cabeça, 31 trocas de altura em 53 páginas): no filme do olhar
    # de hoje a altura é UMA. Conta como sair dela tanto cobrir rosto ou outro texto quanto ser empurrada pelo kit (o chip no ar, o
    # fim da zona segura: a página de 3 linhas subia, a de 1 ficava). Vale a altura em que menos planos precisam sair; entre essas, a
    # mais perto da que a direção escolheu (o plano que sai ganha a altura dele logo abaixo)
    uma = not _olhar_de_antes(edl)
    # 30/12 (revisão): sair da zona segura reprova o filme, e contava igual a encostar no rosto: a página fora da zona (`vaza`) é decidida antes

    def sai(pg, y) -> bool:
        return tab[id(pg)][y] > APERTO_OK or abs(_meio(pg, y, H) - y) > FORA_DO_LUGAR

    def escolhe(pgs, ref):
        if uma:                                            # a mais perto da altura do filme que resolve o plano inteiro
            return min(GRADE_Y + [ref], key=lambda y: (sum(vaza[id(pg)][y] for pg in pgs), sum(1 for pg in pgs if sai(pg, y)), round(max(0.0, soma(pgs, y) - APERTO_OK), 3), abs(y - ref)))
        return min(GRADE_Y + [ref], key=lambda y: (round(soma(pgs, y), 3), abs(y - ref)))

    # 22/12 (batida de loja, filme 1 v11: a legenda do filme inteiro desceu de 0,63 para 0,72 por causa do título do começo e
    # saiu da zona segura aos 52 s): a altura do FILME é decidida pelas páginas sem título na tela; as do título ganham a
    # altura própria do plano delas, logo abaixo
    # (22/12, o mesmo para o cartão da janela: o trecho dele ganha a altura própria do plano, o filme não muda de altura por ele)
    so_la = list(extra) + _cartoes_no_ar(obst)
    sem_titulo = [pg for pg in livres if not any(a < pg["ate"] and b > pg["de"] for a, b, _cx in so_la)] or livres
    y_glob = escolhe(sem_titulo, y_antes)
    if uma:
        donos = {id(pg): (_plano_da_pagina(edl, pg) or {}).get("id") for pg in livres}
        y_glob = min([y for y in {*GRADE_Y, y_antes} if FILME_Y[0] <= y <= FILME_Y[1]] or [y_antes],
                     key=lambda y: (len({donos[id(pg)] for pg in sem_titulo if vaza[id(pg)][y]}), len({donos[id(pg)] for pg in sem_titulo if sai(pg, y)}), abs(y - y_antes), y))
    elif soma(sem_titulo, y_antes) <= soma(sem_titulo, y_glob) + EPS:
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
        if (not any(sai(pg, y_glob) for pg in pgs)) if uma else c0 <= EPS:
            continue
        y_loc = escolhe(pgs, y_glob)
        if soma(pgs, y_loc) < c0 - GANHO_TRECHO or (uma and sum(sai(pg, y_loc) for pg in pgs) < sum(sai(pg, y_glob) for pg in pgs)) or (
                sum(vaza[id(pg)][y_loc] for pg in pgs) < sum(vaza[id(pg)][y_glob] for pg in pgs)):
            t0, t1 = round(float(p["t0"]), 3), round(float(p["t1"]), 3)
            if escritos and abs(escritos[-1][1] - t0) < 1e-3 and abs(escritos[-1][2] - y_loc) < 0.015 and not any(
                    vaza[id(pg)][escritos[-1][2]] and not vaza[id(pg)][y_loc] for pg in pgs):      # 30/12: herdar a altura do vizinho não tira da zona segura
                escritos[-1][1] = t1                       # plano vizinho com a mesma altura: um trecho só
            else:
                escritos.append([t0, t1, y_loc])
    return round(y_glob, 3), escritos


# ---------------------------------------------------------------- 22/12 (segunda volta): a letra de leitura e o rosto
# O piso de leitura (overlay.piso_leitura_cinetica: letra comum de 92 px no lugar de 72) deixa a página mais alta: palavras que
# iam duas por linha passam a ir uma. No plano fechado ela deixa de caber entre o rosto e a zona segura (açougue v10: 4 páginas
# na testa). No plano em que a página no piso ainda cruza o rosto depois de escolhida a altura, este passo tenta, nesta ordem, e
# fica com a primeira que tira a página do rosto (ou a que mais tira):
#   1. menos palavras por página (4, 3, depois 2): o bloco fica mais baixo (só se nenhuma página do plano passar a ficar menos
#      de 0,6 s no ar por causa disso);
#   2. sem a palavra grande naquele plano (ela sai como palavra comum: é dela a maior parte da altura do bloco);
#   3. as duas coisas;
#   4. SÓ se nada disso tira a página do rosto: a letra do estilo naquele plano (o tamanho de antes do piso), e só se ela resolve
#      (nunca no plano em que o título do gancho está no ar).
# (conserto da junção) A segunda volta ia para a letra do estilo (72 px, o tamanho reprovado) logo depois de 4 e 3 palavras por
# página, e o filme saía com dois tamanhos, o pequeno logo na abertura. Agora a letra menor é a última saída, só onde a outra
# opção é texto no rosto: na batida e no açougue de verdade nenhum plano chega a ela (um tamanho só no filme).
# A decisão vai em `legendas.aperto_trechos` [[t0, t1, por página, tamanho, sem palavra grande]], do plano inteiro, e a altura do
# plano é escolhida de novo com a página apertada. Só a legenda cinética tem o piso que cria este aperto.
APERTOS = ((4, False), (3, False), (2, False), (0, True), (3, True), (2, True))      # (palavras por página; 0 = as do estilo, sem palavra grande?)
APERTOS_LETRA = (0, 3)                                     # a última saída: a letra do estilo, com as palavras do estilo ou com 3 por página
APERTO_OK = 0.02           # a página que toca menos de 2% do rosto protegido (borda do cabelo) não vale letra menor: fica como está


def _trocar_y_do_plano(trechos: list, t0: float, t1: float, y: float, y_filme: float) -> list:
    """`y_trechos` com o plano [t0, t1] na altura `y`: o que os outros trechos cobriam do plano sai (o resto deles fica)."""
    out = []
    for a, b, yy in trechos:
        if b <= t0 + 1e-3 or a >= t1 - 1e-3:
            out.append([a, b, yy])
            continue
        if t0 - a > 1e-3:
            out.append([a, round(t0, 3), yy])
        if b - t1 > 1e-3:
            out.append([round(t1, 3), b, yy])
    if abs(y - y_filme) > 1e-6:
        out.append([round(t0, 3), round(t1, 3), round(y, 3)])
    return sorted(out)


def _apertar_legenda(OV, edl: dict, rostos: dict, obst: list, trechos_fixos: list, W: int, H: int) -> tuple[list, list]:
    """Escreve `legendas.aperto_trechos` (e a altura do plano apertado) NO LUGAR. -> (apertos escritos, y_trechos escritos)."""
    lg = edl.get("legendas") or {}
    if lg.get("modelo") != "legenda_cinetica" or not edl.get("planos") or OV.regua_de_antes(edl):
        return [], []                                      # (filme antigo: sem piso de leitura não há o que apertar)
    est = OV.estilo_do_acervo(edl, "legenda_cinetica")
    por0 = OV._por_pagina(est, OV.CINETICA_POR_PAGINA)
    try:
        tam0 = float(est.get("tamanho") or 72)
    except (TypeError, ValueError):
        tam0 = 72.0
    piso = OV.CINETICA_PISO_ALTA if est.get("fonte") and est.get("caixa") == "alta" else OV.CINETICA_PISO_TAMANHO
    extra = _extra_gancho(edl, W, H)
    y_filme = float(lg.get("y", 0.62))

    def do_plano(e: dict, p: dict) -> tuple[list, int, int]:
        """As páginas do plano `p`, quantas delas piscam (menos que a leitura mínima no ar, até a página seguinte nascer) e
        quantas palavras o filme inteiro desenha."""
        todas = _paginas(OV, e, W, H)
        ordem = []                                         # as camadas (uma por página do filme), na ordem
        for pg in todas:
            if not ordem or ordem[-1] is not pg["camada"]:
                ordem.append(pg["camada"])
        fim = {id(c): (ordem[k + 1]["de"] if k + 1 < len(ordem) else c["ate"]) for k, c in enumerate(ordem)}
        pgs = [pg for pg in todas if (_plano_da_pagina(e, pg) or {}).get("id") == p["id"]]
        piscam = {id(pg["camada"]) for pg in pgs if fim[id(pg["camada"])] - pg["camada"]["de"] < OV.S.LEITURA_MIN - 1e-6}
        return pgs, len(piscam), sum(len(c["props"].get("palavras") or []) for c in ordem)

    def soma(pgs: list, y: float | None) -> float:
        return sum(_custo_pagina(pg, float(pg["camada"]["props"].get("y", 0.62)) if y is None else y, rostos, obst, extra, H, FMT.zona(W, H)) for pg in pgs)

    def no_miolo(pgs: list, y: float) -> float:
        """Quanto do miolo do rosto (olhos à boca) a pior página cobre: a régua da conferência (acima de 8% reprova)."""
        return max((cobertura(TC.posicionar(pg, y, H), miolo(r)) for pg in pgs
                    for _, rs in _rostos_entre(rostos, pg["de"], pg["ate"]) for r in rs), default=0.0)

    apertos, ys, antes_olhar = [], [], OV.olhar_de_antes(edl)
    for p in sorted(edl["planos"], key=lambda p: float(p["t0"])):
        pgs, piscam0, ditas0 = do_plano(edl, p)
        if not pgs:
            continue
        c0 = soma(pgs, None)
        if c0 <= APERTO_OK:
            continue
        t0, t1 = round(float(p["t0"]), 3), round(float(p["t1"]), 3)
        y_at = float(pgs[0]["camada"]["props"].get("y", 0.62))
        # altura que a direção (ou outro passo) decidiu para o plano não muda aqui: só o tamanho e as palavras por página
        fixa = any(min(t1, float(tr[1])) - max(t0, float(tr[0])) >= 0.5 * max(1e-6, t1 - t0) for tr in trechos_fixos)
        melhor = None
        tem_grande = any(w.get("chave") for pg in pgs for w in pg["camada"]["props"].get("palavras") or [] if isinstance(w, dict))
        vistos = set()
        opcoes = [(n, 0, sem) for n, sem in APERTOS]
        # a letra do estilo: só depois de tudo, e só vale se resolve. Nunca no plano do título do gancho: ali a página divide a
        # tela com o título, e a letra pequena logo na abertura foi o que a conferência barrou
        if tam0 < piso and not any(a < t1 and b > t0 for a, b, _cx in extra):
            opcoes += [(n, tam0, False) for n in APERTOS_LETRA]
        for n, tam, sem in opcoes:
            n = n if 0 < n < por0 else 0
            sem = 1 if sem and tem_grande else 0
            if (not n and not sem and not tam) or (n, tam, sem) in vistos:
                continue
            if tam and melhor is not None and melhor[5]:
                break                                      # já saiu do rosto sem mexer na letra
            vistos.add((n, tam, sem))
            teste = dict(edl)
            teste["legendas"] = {**lg, "aperto_trechos": [list(x) for x in lg.get("aperto_trechos") or []] + [[t0, t1, n, tam, sem]]}
            pgs_t, piscam, ditas = do_plano(teste, p)
            if not pgs_t or piscam > piscam0 or ditas < ditas0:
                continue                                   # menos palavras por página não pode fazer a legenda piscar nem perder palavra
            # (23/12: a altura mais perto da de agora que resolve, não a de menor custo do quadro inteiro: a legenda não pula por 1%)
            y_m = y_at if fixa else min(GRADE_Y + [y_at], key=lambda y: (round(max(0.0, soma(pgs_t, y) - (0.0 if antes_olhar else APERTO_OK)), 3), abs(y - y_at)))
            c = soma(pgs_t, y_m)
            limpo = c <= APERTO_OK or no_miolo(pgs_t, y_m) <= 0.08
            if tam and not limpo:
                continue                                   # letra menor que não tira a página do rosto: dois tamanhos por nada
            if melhor is None or c < melhor[0] - 1e-9:
                melhor = (c, n, sem, y_m, tam, limpo)
            if c <= APERTO_OK:
                break
        if melhor is None or melhor[0] >= c0 - GANHO_TRECHO:
            continue
        _, n, sem, y_m, tam, _limpo = melhor
        tam = int(tam) if float(tam).is_integer() else tam
        lg = {**lg, "aperto_trechos": [list(x) for x in lg.get("aperto_trechos") or []] + [[t0, t1, n, tam, sem] if sem else [t0, t1, n, tam]]}
        if abs(y_m - y_at) > 1e-6:
            lg["y_trechos"] = _trocar_y_do_plano([list(map(float, tr)) for tr in lg.get("y_trechos") or []], t0, t1, y_m, y_filme)
            if not lg["y_trechos"]:
                lg.pop("y_trechos")
            if abs(y_m - y_filme) > 1e-6:
                ys.append([t0, t1, round(y_m, 3)])
        edl["legendas"] = lg
        apertos.append(lg["aperto_trechos"][-1])
    return apertos, ys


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



# ---------------------------------------------------------------- 16/12 (onda 4): altura da legenda estável dentro do plano
# Antes: `y_trechos` vindos da direção ou do conserto podiam começar e acabar no meio de um plano, e a página seguinte, ainda
# no mesmo plano, pulava de altura (a régua da releitura: "altura da legenda fixa dentro do plano e trocada só no corte").
# Agora cada plano fica com UMA altura: a do trecho que melhor serve aquele plano inteiro (menos rosto coberto, sem sair da
# zona segura, sem bater em rótulo/chip/título; empate: o que cobre mais tempo do plano). As bordas viram os cortes.
def _fora_da_zona(pg: dict, y: float, H: int, zona: dict | None = None) -> float:
    """1.0 se a página pedida em `y` sai da zona segura. `zona`: a do formato do filme; sem ela vale a do 9:16."""
    z = zona or TC.ZONA
    rects = TC.posicionar(pg, y, H)
    if not rects:
        return 0.0
    topo, pe = min(r[1] for r in rects), max(r[3] for r in rects)
    return 1.0 if (topo < z["topo"] - TOL_ZONA or pe > H - z["base"] + TOL_ZONA) else 0.0


def alinhar_trechos(planos: list[dict], trechos: list, y_padrao: float, custo=None) -> list[list[float]]:
    """Função pura: `trechos` [t0, t1, y] em qualquer tempo -> trechos com as bordas nos cortes (um y por plano).
    `custo(plano, y)` (opcional) escolhe entre as alturas que tocam o plano; sem ele vale a que cobre mais tempo do plano.
    O plano que nenhum trecho toca fica no `y_padrao` (sem trecho). Planos vizinhos com a mesma altura viram um trecho só."""
    trs = [(float(a), float(b), float(y)) for a, b, y in trechos or [] if float(b) > float(a)]
    if not trs:
        return []
    out: list[list[float]] = []
    for p in sorted(planos or [], key=lambda p: float(p["t0"])):
        t0, t1 = float(p["t0"]), float(p["t1"])
        if t1 - t0 <= 1e-6:
            continue
        partes: dict[float, float] = {}
        donas: set[float] = set()
        cobre = 0.0
        for a, b, y in trs:
            ov = min(b, t1) - max(a, t0)
            if ov > 1e-6:
                partes[round(y, 4)] = partes.get(round(y, 4), 0.0) + ov
                cobre += ov
                # 16/12 (fechamento da onda 4, achado do revisor): o trecho é DECISÃO (direção, conserto ou o próprio encaixe
                # desviando de rosto; o custo daqui não vê estampa nem produto, que são o motivo dele). Ele é dono do plano
                # quando cobre metade do plano OU quando metade dele cai neste plano: assim um trecho curto no meio do plano
                # vira a altura do plano inteiro em vez de sumir calado, e só a sobra que vaza para o plano vizinho não manda lá.
                if ov >= 0.5 * (t1 - t0) - 1e-6 or ov >= 0.5 * (b - a) - 1e-6:
                    donas.add(round(y, 4))
        if not partes:
            continue
        resto = (t1 - t0) - cobre
        pad = round(y_padrao, 4)
        if donas:
            cands = sorted(donas, key=lambda y: -partes[y])
            if custo is not None:
                y = min(cands, key=lambda y: (round(float(custo(p, y)), 3), -partes[y]))
                # a altura padrão só desfaz a decisão quando é ESTRITAMENTE melhor (a decisão cobriria rosto ou sairia da zona)
                if resto > 1e-6 and pad not in donas and round(float(custo(p, pad)), 3) < round(float(custo(p, y)), 3) - 1e-3:
                    y = pad
            else:
                y = cands[0]
        else:
            if resto > 1e-6:
                partes[pad] = partes.get(pad, 0.0) + resto
            if custo is not None:
                y = min(partes, key=lambda y: (round(float(custo(p, y)), 3), -partes[y]))
            else:
                y = max(partes, key=lambda y: partes[y])
        if abs(y - y_padrao) < 1e-6:
            continue
        if out and abs(out[-1][1] - t0) < 1e-3 and abs(out[-1][2] - y) < 1e-6:
            out[-1][1] = round(t1, 3)
        else:
            out.append([round(t0, 3), round(t1, 3), round(y, 3)])
    return out


def trechos_do_chip(edl: dict, trs: list) -> list[list[float]]:
    """Os `y_trechos` cujas bordas são as de um chip no ar (até 0,06 s) e a altura acima da faixa dele: a legenda saindo de cima do
    chip (conserto_local.tirar_legenda_do_chip)."""
    chips = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if "chip" in str(m.get("modelo") or "")]
    return [list(map(float, tr)) for tr in trs
            if any(abs(float(tr[0]) - a) <= 0.06 and abs(float(tr[1]) - b) <= 0.06 for a, b in chips) and float(tr[2]) <= 0.5]


def _alinhar_no_edl(edl: dict, rostos: dict | None, W: int, H: int, obst: list | None = None, avisos: list | None = None) -> list | None:
    """Alinha `legendas.y_trechos` aos cortes NO LUGAR. Devolve os trechos novos (lista, pode ser vazia) ou None se nada mudou.
    16/12: trecho decidido que some no alinhamento (a altura padrão era estritamente melhor no plano) vira frase em `avisos`."""
    lg = edl.get("legendas") or {}
    trs = [list(map(float, tr)) for tr in lg.get("y_trechos") or []]
    if not trs or not edl.get("planos"):
        return None
    from motor.etapas.montagem import overlay as OV
    y_pad = float(lg.get("y", 0.62 if lg.get("modelo") != "legenda_cinema" else 0.72))
    por_plano: dict[str, list] = {}
    for pg in _paginas(OV, edl, W, H):
        p = _plano_da_pagina(edl, pg)
        if p is not None:
            por_plano.setdefault(p["id"], []).append(pg)
    obst = _obstaculos_legenda(edl, W, H) if obst is None else obst      # 22/12: o rótulo com respiro, como em `encaixar`
    extra = _extra_gancho(edl, W, H)
    zona = FMT.zona(W, H)

    def custo(p, y):
        return sum(_custo_pagina(pg, y, rostos or {}, obst, extra, H, zona) + _fora_da_zona(pg, y, H, zona) for pg in por_plano.get(p["id"]) or [])
    # 21/12 (prova 14, v41-v43): o trecho que tira a legenda de cima do chip (conserto_local.tirar_legenda_do_chip: as bordas são as
    # do chip) vale do jeito que está, por cima do alinhamento e na frente da lista (o overlay usa o primeiro trecho que cobre a
    # página). Alinhado ao plano ele sumia quando o plano era maior que o chip, e a legenda seguia em cima do chip a cada volta.
    fixos = trechos_do_chip(edl, trs)
    novos = alinhar_trechos(edl["planos"], [tr for tr in trs if tr not in fixos], y_pad, custo)
    novos = [[round(a, 3), round(b, 3), round(y, 3)] for a, b, y in fixos] + novos
    if [[round(x, 3) for x in tr] for tr in trs] == novos:
        return None
    if avisos is not None:
        for a, b, y in trs:
            if not any(abs(ny - y) < 1e-3 and na < b and a < nb for na, nb, ny in novos):
                avisos.append(f"altura {y:.2f} da legenda de {a:.2f} a {b:.2f} s saiu: no plano dela a altura padrão {y_pad:.2f} "
                              "cobre menos rosto ou fica dentro da zona segura")
    lg = dict(lg)
    if novos:
        lg["y_trechos"] = novos
    else:
        lg.pop("y_trechos", None)
    edl["legendas"] = lg
    return novos


def saltos_no_plano(edl: dict, W: int, H: int) -> list[dict]:
    """A régua: planos em que a legenda aparece em mais de uma altura (página que passa a maior parte no plano). Vazio = a
    altura só troca no corte."""
    from motor.etapas.montagem import overlay as OV
    por: dict[str, set] = {}
    for cam in OV.camadas_legenda(edl):
        y = round(float((cam.get("props") or {}).get("y", 0.62)), 3)
        for pg in TC.layout_legenda(cam, W, H):
            p = _plano_da_pagina(edl, pg)
            if p is not None:
                por.setdefault(p["id"], set()).add(y)
    return [{"plano": k, "alturas": sorted(v)} for k, v in por.items() if len(v) > 1]


# ---------------------------------------------------------------- 16/12 (onda 4): cor do destaque pelo contraste medido
# Antes: a cor da palavra-chave era fixa por modelo (vermelho na cinética, dourado no cinema) e só trocava depois do filme
# pronto, pelo conserto (legenda_contraste mediu 1,2 a 1,4:1 com chave vermelha em camisa bege e fachada rosa). Agora o fundo
# de cada página decide ANTES do render: a primeira cor da paleta da peça (a da direção primeiro) com razão WCAG >= 4,5 em 80%
# do fundo sob a página; nenhuma passa: a de maior razão, com contorno preto ou branco (toda cor tem >= 4,58:1 contra um dos
# dois), e o contorno vira o fundo imediato da letra. Nunca destaque ilegível.
CORES_CHAVE = {"vermelho": "#E5231B", "ambar": "#F5B84D", "dourado": "#D9B45A"}
PALETA_MODELO = {"legenda_cinetica": ("vermelho", "ambar"), "legenda_cinema": ("dourado", "vermelho"),
                 "legenda": ("ambar", "vermelho")}


def _rgb(hexa: str) -> np.ndarray:
    h = str(hexa).lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


def _lum(rgb: np.ndarray) -> np.ndarray:
    """Luminância relativa WCAG de cores RGB 0-255 (a mesma conta de qa/legenda_contraste.luminancia, vetorizada)."""
    c = np.asarray(rgb, np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lin @ np.array([0.2126, 0.7152, 0.0722])


def razao_wcag(cor_rgb, fundo_rgb) -> np.ndarray:
    lc, lf = _lum(np.asarray(cor_rgb, np.float64)), _lum(np.asarray(fundo_rgb, np.float64))
    return (np.maximum(lc, lf) + 0.05) / (np.minimum(lc, lf) + 0.05)


def paleta_destaque(edl: dict) -> list[tuple[str, str]]:
    """(nome, #hex) permitidos para a palavra-chave desta peça, a escolha da direção primeiro. `origem.paleta_destaque`
    (lista de #hex, a marca do cliente) substitui a paleta do modelo."""
    lg = edl.get("legendas") or {}
    propria = [c for c in ((edl.get("origem") or {}).get("paleta_destaque") or [])
               if isinstance(c, str) and len(c.lstrip("#")) == 6]
    if propria:
        return [(c.upper(), "#" + c.lstrip("#").upper()) for c in propria]
    nomes = list(PALETA_MODELO.get(lg.get("modelo") or "legenda", PALETA_MODELO["legenda"]))
    atual = lg.get("corChave")
    if atual in nomes:
        nomes.remove(atual)
        nomes.insert(0, atual)
    if not _olhar_de_antes(edl) and (lg.get("estilo") or {}).get("cor_de") != "direcao":      # 23/12: a que lê no contorno da linha primeiro
        nomes.sort(key=lambda n: float(razao_wcag(_rgb(CORES_CHAVE[n]), _rgb("#000000"))) < CONTORNO_MIN)
    return [(n, CORES_CHAVE[n]) for n in nomes]


def contorno_de(hx: str) -> tuple[str, float]:
    """O contorno que mais separa a cor (#000000 ou #FFFFFF) e a razão da cor contra ele."""
    lc = float(_lum(_rgb(hx)))
    preto, branco = (lc + 0.05) / 0.05, 1.05 / (lc + 0.05)
    return ("#000000", preto) if preto >= branco else ("#FFFFFF", branco)


def escolher_cor_destaque(fundo_bgr: np.ndarray, paleta: list[tuple[str, str]]) -> dict:
    """Função pura: `fundo_bgr` (N x 3, BGR 0-255) = os pixels do fundo sob a página. Devolve {nome, cor, razao, razoes,
    contorno, razao_contorno}: a primeira da paleta com razão >= CONTRASTE_MIN no percentil FUNDO_PCT; senão a de maior
    razão com contorno (#000000 ou #FFFFFF, o que der mais razão contra a própria cor)."""
    px = np.asarray(fundo_bgr, np.float64).reshape(-1, 3)[:, ::-1]
    razoes = {nome: float(np.percentile(razao_wcag(_rgb(hx), px), FUNDO_PCT)) for nome, hx in paleta}
    for nome, hx in paleta:
        if razoes[nome] >= CONTRASTE_MIN:
            return {"nome": nome, "cor": hx, "razao": round(razoes[nome], 2), "razoes": razoes, "contorno": None}
    # 21/12 (Super Kal do açougue: vermelho sobre a carne, com contorno preto, media 4,48:1 e segurava o filme sem conserto): com
    # contorno, quem lê é a letra contra o CONTORNO. Entre as cores da paleta que passam com folga contra o próprio contorno
    # (CONTORNO_MIN), vale a de maior razão no fundo; se nenhuma tem a folga, a de maior razão contra o contorno
    com_folga = [c for c in paleta if contorno_de(c[1])[1] >= CONTORNO_MIN]
    nome, hx = (max(com_folga, key=lambda c: razoes[c[0]]) if com_folga else max(paleta, key=lambda c: contorno_de(c[1])[1]))
    cont, rc = contorno_de(hx)
    return {"nome": nome, "cor": hx, "razao": round(razoes[nome], 2), "razoes": razoes, "contorno": cont, "razao_contorno": round(rc, 2)}


def _tem_chave(cam: dict, de: float, ate: float) -> bool:
    for w in (cam.get("props") or {}).get("palavras") or []:
        i = float(w.get("i", -1))
        if de - 1e-3 <= i < ate and (w.get("chave") or str(w.get("p", "")).startswith("*")):
            return True
    return False


def decidir_destaque(edl: dict, fundos: dict, W: int, H: int) -> dict:
    """A cor da palavra-chave de cada página pelo fundo medido (os quadros lidos para achar o rosto). Grava a decisão no
    relatório (`trechos` [de, ate, cor, contorno]: os modelos de legenda do kit leem como `destaqueTrechos`) e, na
    cinética, troca `legendas.corChave` do filme quando a outra cor passa em mais páginas (o campo que o overlay já leva)."""
    pal = paleta_destaque(edl)
    rel = {"paleta": [hx for _, hx in pal], "trechos": [], "medidas": [], "avisos": [], "regua": REGUA_DESTAQUE}
    if not fundos:
        rel["motivo"] = "sem quadros do fundo: a cor do destaque fica a da direção"
        return rel
    from motor.etapas.montagem import overlay as OV
    ts, uma = np.array(sorted(fundos)), not OV.olhar_de_antes(edl) and not OV.estilo_do_acervo(edl, str((edl.get("legendas") or {}).get("modelo"))).get("corContorno")
    fh, fw = next(iter(fundos.values())).shape[:2]
    sx, sy = fw / W, fh / H
    for cam in OV.camadas_legenda(edl):
        y = float((cam.get("props") or {}).get("y", 0.62))
        for pg in TC.layout_legenda(cam, W, H):
            de, ate = float(pg["de"]), float(pg["ate"])
            if not _tem_chave(cam, de, ate):
                continue
            rects = TC.posicionar(pg, y, H)
            if not rects:
                continue
            x0 = int(max(0, (min(r[0] for r in rects) - FOLGA_FUNDO) * sx))
            x1 = int(min(fw, (max(r[2] for r in rects) + FOLGA_FUNDO) * sx + 1))
            y0 = int(max(0, (min(r[1] for r in rects) - FOLGA_FUNDO) * sy))
            y1 = int(min(fh, (max(r[3] for r in rects) + FOLGA_FUNDO) * sy + 1))
            if x1 <= x0 or y1 <= y0:
                continue
            dentro = [t for t in ts if de - 1e-3 <= t <= ate + 1e-3]
            if not dentro and len(ts):                  # página curta sem amostra: o instante lido mais perto (até 0,5 s)
                t = float(ts[np.argmin(np.abs(ts - (de + ate) / 2))])
                dentro = [t] if abs(t - (de + ate) / 2) <= 0.5 + (ate - de) / 2 else []
            if not dentro:
                continue
            px = np.concatenate([fundos[float(t)][y0:y1, x0:x1].reshape(-1, 3) for t in dentro])
            esc = escolher_cor_destaque(px, pal)
            baixa = bool(esc["contorno"])                 # nenhuma cor da paleta chega ao mínimo no fundo
            if uma:                                       # 23/12: a cor com o contorno em que ela lê com folga (vermelho: branco, nunca preto)
                tintas = [(n, *_tinta_no_contorno(hx, "#000000")) for n, hx in sorted(pal, key=lambda c: c[0] != esc["nome"])]
                nome, cor, cont = next((x for x in tintas if separa_do_fundo(x[1], x[2], px) >= SEPARA_MIN), tintas[0])
                esc = {**esc, "nome": nome, "cor": cor, "razao": round(esc["razoes"][nome], 2), "contorno": cont if cont == "#FFFFFF" or esc["contorno"] else None,
                       "razao_contorno": round(float(razao_wcag(_rgb(cor), _rgb(cont))), 2)}
            rel["trechos"].append([round(de, 3), round(ate, 3), esc["cor"], esc["contorno"]])
            rel["medidas"].append({"de": round(de, 3), "ate": round(ate, 3), "nome": esc["nome"], "razao": esc["razao"],
                                   "razoes": {k: round(v, 2) for k, v in esc["razoes"].items()},
                                   **({"contorno": esc["contorno"], "razao_contorno": esc["razao_contorno"]} if esc["contorno"] else {})})
            if baixa:
                rel["avisos"].append(f"página de {de:.2f} a {ate:.2f} s: nenhuma cor da paleta chega a {CONTRASTE_MIN:g}:1 no fundo "
                                     f"(melhor {esc['nome']} {esc['razao']:.1f}:1); o destaque ganha contorno {esc['contorno']}")
    lg = edl.get("legendas") or {}
    if lg.get("modelo") == "legenda_cinetica" and rel["medidas"] and not (edl.get("origem") or {}).get("paleta_destaque"):
        passa = {n: sum(1 for m in rel["medidas"] if m["razoes"].get(n, 0.0) >= CONTRASTE_MIN) for n in ("vermelho", "ambar")}
        atual = lg.get("corChave") or "vermelho"
        melhor = max(passa, key=lambda n: (passa[n], n == atual))
        if passa[melhor] > passa[atual]:
            lg = dict(lg)
            lg["corChave"] = melhor
            edl["legendas"] = lg
            rel["cor_filme"] = {"antes": atual, "depois": melhor, "paginas_legiveis": passa}
    return rel


# ---------------------------------------------------------------- 23/12: a cor do texto de impacto (palavra_tela)
# Açougue v23: o nome do corte em vermelho com contorno preto em cima da carne e o nome da casa no jaleco branco, com a legenda do
# filme em amarelo. A cor vinha fixa da linguagem («vermelho» ou «creme»), sem olhar o fundo nem a legenda. Agora sai da família do
# filme (o destaque da legenda; se ele não lê ali, o branco), com o contorno da família, e a mesma para todos os textos de impacto do
# filme. Lê = a letra contra o contorno (CONTORNO_MIN: é o que barra o vermelho com contorno preto, 4,6:1) e a letra ou o contorno
# contra o que está atrás (SEPARA_MIN, a régua WCAG de figura: vermelho com contorno branco passa na roupa e não na carne). Cor que o dono ou a marca pediu em #hex fica; o contorno dela é que é escolhido.
SEPARA_MIN = 3.0
CONTORNO_FAMILIA = "#10223E"      # o azul-escuro dos elementos da casa, quando o estilo da legenda não traz o contorno dele


def _tinta_no_contorno(hx: str, escuro: str) -> tuple[str, str]:
    """(tinta, contorno) em que a cor lê com folga: o contorno escuro da família; senão, contorno branco com a cor escurecida no mesmo tom."""
    if float(razao_wcag(_rgb(hx), _rgb(escuro))) >= CONTORNO_MIN:
        return hx.upper(), escuro.upper()
    rgb = _rgb(hx)
    while float(razao_wcag(rgb, _rgb("#FFFFFF"))) < CONTORNO_MIN:
        rgb = rgb * 0.98
    return "#" + "".join(f"{int(v):02X}" for v in rgb), "#FFFFFF"


def separa_do_fundo(tinta: str, contorno: str, fundo_bgr: np.ndarray) -> float:
    """A razão WCAG que, em 80% do fundo, separa a palavra dele: a da letra ou a do contorno, a que for maior em cada ponto."""
    px = np.asarray(fundo_bgr, np.float64).reshape(-1, 3)[:, ::-1]
    fora = np.maximum(razao_wcag(_rgb(tinta), px), razao_wcag(_rgb(contorno), px))
    return float(np.percentile(fora, FUNDO_PCT))


def decidir_impacto(edl: dict, fundos: dict, W: int, H: int) -> list[dict]:
    """NO LUGAR: `props.cor` e `props.contorno` das `palavra_tela` do filme do olhar de hoje. -> [{id, cor, contorno, separa}]"""
    alvos = [m for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "palavra_tela" and isinstance(m.get("props"), dict)]
    if not alvos or _olhar_de_antes(edl):
        return []
    from motor.etapas.montagem import overlay as OV
    antes = {x.get("id"): x for x in ((edl.get("origem") or {}).get("texto_rosto") or {}).get("impacto") or [] if isinstance(x, dict)}
    lg = edl.get("legendas") or {}
    ct = str(OV.estilo_do_acervo(edl, str(lg.get("modelo") or "legenda")).get("corContorno") or "")
    escuro = ct if len(ct) == 7 and ct[0] == "#" and float(_lum(_rgb(ct))) < 0.1 else CONTORNO_FAMILIA
    familia = [_tinta_no_contorno(hx, escuro) for hx in (paleta_destaque(edl)[0][1], CORES_CHAVE["ambar"], "#FFFFFF")]

    def fundo(m: dict) -> np.ndarray | None:
        cx, (fh, fw) = TC.caixa_palavra_tela(m["props"], W, H), next(iter(fundos.values())).shape[:2]
        x0, x1 = (int(min(max(v, 0), W) * fw / W) for v in (cx[0] - FOLGA_FUNDO, cx[2] + FOLGA_FUNDO))
        y0, y1 = (int(min(max(v, 0), H) * fh / H) for v in (cx[1] - FOLGA_FUNDO, cx[3] + FOLGA_FUNDO))
        qs = [q[y0:y1, x0:x1].reshape(-1, 3) for t, q in fundos.items() if float(m["de"]) - 1e-3 <= t <= float(m["ate"])]
        return np.concatenate(qs) if qs and x1 > x0 and y1 > y0 else None

    atras = {id(m): fundo(m) if fundos else None for m in alvos}
    le = {c: [separa_do_fundo(*c, b) for b in atras.values() if b is not None] or [SEPARA_MIN] for c in familia}
    filme = next((c for c in familia if min(le[c]) >= SEPARA_MIN), max(familia, key=lambda c: min(le[c])))
    out = []
    for m in alvos:
        p, ja = m["props"], antes.get(m.get("id")) or {}
        pedida = str(ja["pedida"] if ja and p.get("cor") == ja.get("cor") else p.get("cor") or "")
        tinta, cont = _tinta_no_contorno(pedida, escuro) if len(pedida) == 7 and pedida[0] == "#" else filme
        p["cor"], p["contorno"] = tinta, cont
        b = atras[id(m)]
        out.append({"id": m.get("id"), "pedida": pedida, "cor": tinta, "contorno": cont,
                    "separa": round(separa_do_fundo(tinta, cont, b), 2) if b is not None else None})
    return out
