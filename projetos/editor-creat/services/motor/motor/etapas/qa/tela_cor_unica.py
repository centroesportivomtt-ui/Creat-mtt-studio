"""tela_cor_unica: no meio do filme, a tela nunca fica INTEIRA de uma cor só por mais de 0,3 s.

22/12, DEFEITO REAL (açougue v14): a transição gráfica «rabisco» deixou a tela inteira amarela de 27,13 a
27,90 s, sem filme e sem texto. A conferência passou: `quadros_pretos` só olha preto, e o olho de IA tinha sido avisado de que
transição gráfica é de propósito. Esta checagem é medida, sem IA e barata: o ffmpeg lê o filme uma vez em quadro reduzido
(72 px de largura) e, em cada quadro, olha a faixa entre o ponto mais escuro e o mais claro de cada canal (percentis 0,5 e
99,5). Faixa de até 14 níveis nos três canais = a tela é uma cor só (cartão com logo ou texto, plano escuro com detalhe e
qualquer imagem de verdade passam longe disso).

Não conta: (a) abertura ou fecho de até 0,5 s (a tela que nasce ou morre numa cor); (b) o preto de propósito do EDL (fade,
íris da aba71, máscara: as mesmas janelas de `quadros_pretos`); (c) o fundo do cartão de fecho antes de a logo entrar (até
0,5 s dentro de uma camada `fecho*`). Trecho na ponta do filme maior que 0,5 s não barra aqui (preto na ponta é assunto de
`quadros_pretos`), mas vai anotado no valor.

O conserto é local e de graça (conserto_local.consertar_tela_cor_unica): a camada de transição que cobre o trecho sai; a
transição do vídeo que já está por baixo do corte continua.
"""
from __future__ import annotations

import subprocess

import numpy as np

ID, BLOQUEIA = "tela_cor_unica", True
MAX_S = 0.3                # mais do que isto com a tela de uma cor só, no meio do filme, barra
BORDA_S = 0.5              # abertura, fecho e fundo do cartão de fecho: até isto não conta
FAIXA = 14                 # níveis (de 255) entre os percentis 0,5 e 99,5 de cada canal
LARGURA = 72               # o quadro reduzido (área): a régua é de tela inteira, não de detalhe
TOL_PONTA_S = 0.07         # o trecho «toca» a ponta do filme se começa ou acaba a até isto dela


def quadros_planos(pix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Função pura. `pix`: (n, h, w, 3) uint8. Devolve (plano[n] bool, cor[n, 3] mediana): o quadro é plano quando, nos três
    canais, a faixa entre os percentis 0,5 e 99,5 é de até `FAIXA` níveis."""
    n = pix.shape[0]
    flat = pix.reshape(n, -1, 3)
    lo, hi = np.percentile(flat, [0.5, 99.5], axis=1)
    plano = ((hi - lo) <= FAIXA).all(axis=-1)
    return plano, np.median(flat, axis=1)


def trechos_planos(plano, fps: float) -> list[tuple[float, float, int, int]]:
    """Função pura: os trechos seguidos de quadro plano, como (t0, t1, k0, k1) com t1 no fim do último quadro."""
    out, ini = [], None
    for k, f in enumerate(list(plano) + [False]):
        if f and ini is None:
            ini = k
        elif not f and ini is not None:
            out.append((ini / fps, k / fps, ini, k))
            ini = None
    return out


def _transicao_em(edl: dict, a: float, b: float) -> dict | None:
    """A camada de transição gráfica do EDL que mais cobre o trecho [a, b] (None se nenhuma)."""
    melhor, sobra = None, 0.0
    for m in edl.get("motion") or []:
        mod = str(m.get("modelo") or "")
        if mod != "transicao" and not mod.startswith("hf_tr_"):
            continue
        s = min(b, float(m.get("ate", 0))) - max(a, float(m.get("de", 0)))
        if s > sobra:
            melhor, sobra = m, s
    return melhor


def julgar(trechos: list[tuple[float, float, int, int]], cores, edl: dict, dur: float) -> dict:
    """Função pura: separa os trechos planos em `trechos` (barram), `bordas` (na ponta do filme, não barram) e ignora os de
    propósito (curtos, preto intencional do EDL, fundo do cartão de fecho)."""
    from motor.etapas.montagem.fx import janelas_escuras
    try:
        ok_jan = janelas_escuras(edl.get("fx", []) or [])
    except Exception:  # noqa: BLE001 - EDL sem fx legível: nenhuma janela de propósito
        ok_jan = []
    fechos = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if str(m.get("modelo", "")).startswith("fecho")]
    ruins, bordas = [], []
    for a, b, k0, k1 in trechos:
        d = b - a
        cor = "#%02x%02x%02x" % tuple(int(round(float(x))) for x in np.median(np.asarray(cores[k0:k1]), axis=0))
        na_ponta = a <= TOL_PONTA_S or b >= dur - TOL_PONTA_S
        if na_ponta:
            if d > BORDA_S:
                bordas.append({"t": [round(a, 2), round(b, 2)], "cor": cor})
            continue
        if d <= MAX_S + 1e-9:
            continue
        if any(a >= x - 0.05 and b <= y + 0.05 for x, y in ok_jan):
            continue                                       # preto de propósito (fade, íris): o mesmo critério de quadros_pretos
        if d <= BORDA_S + 1e-9 and any(a >= x - 0.05 and b <= y + 0.05 for x, y in fechos):
            continue                                       # o fundo do cartão de fecho antes de a logo entrar
        item = {"t": [round(a, 2), round(b, 2)], "cor": cor}
        tr = _transicao_em(edl, a, b)
        if tr is not None:
            item["camada"] = str(tr.get("id") or "")
            item["bloco"] = str((tr.get("props") or {}).get("hf") or (tr.get("props") or {}).get("tipo") or tr.get("modelo") or "")
        ruins.append(item)
    return {"trechos": ruins, "bordas": bordas}


def ler_reduzido(final, W: int, H: int) -> np.ndarray:
    """O filme inteiro em quadro reduzido (RGB), numa leitura só do arquivo."""
    w = LARGURA
    h = max(2, int(round(H * w / max(1, W) / 2)) * 2)
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-i", str(final), "-an", "-vf", f"scale={w}:{h}:flags=area",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    n = len(r.stdout) // (w * h * 3)
    return np.frombuffer(r.stdout[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)


LOTE = 300                 # quadros por leitura: o filme nunca fica inteiro na memória


def medir_reduzido(final, W: int, H: int) -> tuple[np.ndarray, np.ndarray]:
    """22/12 (conferência final: o filme inteiro na memória dava 330 MB em 3 min e 1 GB em 10): a mesma medida de `quadros_planos`
    lendo o ffmpeg em lotes de `LOTE` quadros. Devolve (plano[n], cor[n, 3]); só esses 4 números por quadro ficam guardados."""
    w = LARGURA
    h = max(2, int(round(H * w / max(1, W) / 2)) * 2)
    tam = w * h * 3
    planos, cores = [], []
    with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-i", str(final), "-an", "-vf", f"scale={w}:{h}:flags=area",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as pr:
        while True:
            buf = pr.stdout.read(tam * LOTE)
            n = len(buf) // tam
            if n:
                p, c = quadros_planos(np.frombuffer(buf[: n * tam], np.uint8).reshape(n, h, w, 3))
                planos.append(p)
                cores.append(c)
            if len(buf) < tam * LOTE:
                break
    if not planos:
        return np.zeros(0, bool), np.zeros((0, 3))
    return np.concatenate(planos), np.concatenate(cores)


def checar(c):
    plano, cores = medir_reduzido(c.final, c.W, c.H)
    if not len(plano):
        return {"ok": False, "detalhe": "não li os quadros do filme para medir a tela de uma cor só"}
    fps = float(c.FPS)
    dur = len(plano) / fps
    res = julgar(trechos_planos(plano, fps), cores, c.edl, dur)
    ruins = res["trechos"]
    evid = []
    for i, x in enumerate(ruins[:3]):
        q = c.quadro(sum(x["t"]) / 2)
        if q is not None:
            evid.append(c.salvar_quadro(q, f"cor_unica_{i}.jpg"))
    if ruins:
        det = (f"{len(ruins)} trecho(s) com a tela inteira de uma cor só por mais de {MAX_S:g} s: "
               + ", ".join(f"{x['t'][0]:.2f}-{x['t'][1]:.2f} s ({x['cor']}" + (f", transição {x['bloco']}" if x.get("bloco") else "") + ")"
                           for x in ruins[:5]) + ". Quem assiste vê uma tela vazia, sem o filme")
    else:
        det = f"a tela nunca fica inteira de uma cor só por mais de {MAX_S:g} s no meio do filme"
    val = {"trechos": ruins, "maior_s": round(max([x["t"][1] - x["t"][0] for x in ruins] or [0.0]), 2)}
    if res["bordas"]:
        val["bordas"] = res["bordas"]
    return {"ok": not ruins, "valor": val, "detalhe": det, "evidencia": evid}
