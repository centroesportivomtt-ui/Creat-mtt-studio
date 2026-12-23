"""legenda_sobre_rosto (aviso, não bloqueia): legenda cobrindo o miolo do rosto (olhos à boca). V2/py/qa_rosto.py com o
detector da frente A (YuNet; Haar se configurado). Amostra 2 por segundo só onde há legenda.

02/12 (QA mais rápido, a MESMA medida): a amostra, o limiar (8% do miolo coberto), o detector e a ordem dos achados são os
de antes. Mudou só o caminho: os PNG do kit são lidos em várias threads, os quadros do filme saem de UMA leitura do arquivo
(`Conferencia.quadros_em`, conferida byte a byte contra o seek de sempre) e a detecção roda em threads com um detector por
thread. Se a leitura em lote divergir do seek, tudo é refeito pelo caminho antigo (`_medir_em_serie`). Teste que compara o
antigo e o novo no mesmo vídeo: tests/test_qa_rapido.py.
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas.qa.zona_segura import rostos_no_quadro

# 15/12 (onda 3): só avisa até a calibragem no gabarito (ver docs/releitura-editor-2026-12-15.md, onda 3). Para segurar a entrega,
# troque BLOQUEIO_LIGADO para True (uma linha; o conserto rápido já tem o conserto: conserto_local.afastar_legenda_do_rosto).
# Calibrado em 15/12 nos casos reais: 2 de 2 quadros de evidência mostram a letra sobre o rosto (Super Kal v5 34,0 s, "música"
# na testa; A LINHA v19 60,2 s, frase sobre olhos e nariz): precisão 2/2 na amostra, pequena demais para ligar o bloqueio.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "legenda_sobre_rosto", BLOQUEIO_LIGADO
LIMIAR = 0.08
LIMIAR_QUEIXO = 0.25        # da boca ao queixo é uma faixa curta: a ponta de uma letra não conta


def _amostra(c, leg) -> list[tuple[float, str]]:
    """(t, png) das amostras: de 0,5 em 0,5 s (mesma soma em ponto flutuante de sempre) onde há legenda e o PNG existe."""
    out = []
    t = leg[0][0]
    fim = leg[-1][1]
    while t <= fim:
        if any(w[0] - 0.05 <= t <= w[1] + 0.3 for w in leg):
            n = int(round(t * c.FPS))
            p = os.path.join(c.overlay_dir, f"quadro_{n:05d}.png")
            if os.path.exists(p):
                out.append((t, p))
        t += 0.5
    return out


def _alfa(p: str):
    """Máscara do alfa > 128 do PNG (empacotada em bits: 260 kB por quadro 1080x1920) ou None se o PNG não é RGBA."""
    import cv2
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if o is None or o.ndim != 3 or o.shape[2] != 4:
        return None
    return (np.packbits(o[:, :, 3] > 128, axis=None), o.shape[:2])


def _texto_grande_em(edl: dict, t: float) -> str | None:
    """O id da palavra na tela no ar em t, no filme novo (`overlay.tela_dita`): ela também não pode encostar no queixo."""
    from motor.etapas.montagem.overlay import tela_dita
    if not tela_dita(edl):
        return None
    return next((str(m.get("id")) for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") == "palavra_tela"
                 and float(m["de"]) <= t < float(m["ate"])), None)


def _achados_no_quadro(det, q, a, c, t) -> list[dict]:
    out = []
    grande = _texto_grande_em(getattr(c, "edl", None) or {}, t)
    for x, y, w, h, _ in rostos_no_quadro(det, q):
        x0, x1 = int((x + w * 0.2) * c.W), int((x + w * 0.8) * c.W)
        y0, y1 = int((y + h * 0.25) * c.H), int((y + h * 0.85) * c.H)
        cob = a[max(0, y0):y1, max(0, x0):x1].mean() if (x1 > x0 and y1 > y0) else 0
        if cob > LIMIAR:
            # 15/12: a caixa do rosto (fração da altura) vai junto: o conserto rápido decide para onde a legenda sai
            out.append({"t": round(t, 2), "cobertura": round(float(cob), 2), "rosto": [round(float(y), 3), round(float(y + h), 3)]})
        elif grande:
            # 23/12 (noite): «CARNES» no queixo de quem fala passava com zero cruzamentos: o miolo acaba na boca. Sem a caixa do rosto de
            # propósito: o conserto rápido muda a altura da LEGENDA, e quem está em cima é a palavra na tela (`montagem/lugar_texto.py`)
            qx = a[max(0, y1):max(0, int((y + h) * c.H)), max(0, x0):x1]
            if qx.size and qx.mean() > LIMIAR_QUEIXO:
                out.append({"t": round(t, 2), "cobertura": round(float(qx.mean()), 2), "texto": grande, "onde": "queixo"})
    return out


def _medir_em_serie(c, det, amostra) -> tuple[list, int]:
    """O caminho de antes, amostra a amostra (um seek por quadro). Referência do teste e reserva do lote."""
    import cv2
    achados, amostras = [], 0
    for t, p in amostra:
        o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        q = c.quadro(t) if o is not None and o.ndim == 3 and o.shape[2] == 4 else None
        if q is not None:
            amostras += 1
            achados += _achados_no_quadro(det, q, o[:, :, 3] > 128, c, t)
    return achados, amostras


def threads_qa() -> int:
    """EDITOR_QA_IMAGEM_THREADS (padrão 4), nunca mais que os núcleos da cota."""
    from motor.etapas.montagem.comum import nucleos
    try:
        n = int(os.environ.get("EDITOR_QA_IMAGEM_THREADS") or 4)
    except ValueError:
        n = 4
    return max(1, min(n, nucleos()))


def _medir_em_lote(c, det, amostra) -> tuple[list, int]:
    from motor.etapas.qa import LoteDivergiu  # noqa: F401 - quem chama trata
    from motor.provedores.visao_local import DetectorRostos
    nth = threads_qa()
    with ThreadPoolExecutor(max_workers=nth, thread_name_prefix="qa-rosto-png") as ex:
        alfas = list(ex.map(_alfa, [p for _, p in amostra]))
    validas = [(t, al) for (t, _), al in zip(amostra, alfas) if al is not None]
    local = threading.local()

    def detector():
        if not hasattr(local, "det"):
            local.det = DetectorRostos(c.cfg)
        return local.det

    def medir(t, q, al):
        if q is None:
            return None
        bits, forma = al
        a = np.unpackbits(bits, count=forma[0] * forma[1]).reshape(forma).astype(bool)
        return _achados_no_quadro(detector(), q, a, c, t)

    futs = []
    with ThreadPoolExecutor(max_workers=nth, thread_name_prefix="qa-rosto") as ex:
        vez = iter(validas)
        for t, q in c.quadros_em([t for t, _ in validas], threads=nth):
            _, al = next(vez)
            futs.append(ex.submit(medir, t, q, al))
            if len(futs) - sum(1 for f in futs if f.done()) > 2 * nth:   # memória: no máximo ~2 quadros por thread no ar
                futs[-2 * nth].result()
        res = [f.result() for f in futs]
    achados = [x for r in res if r for x in r]
    return achados, sum(1 for r in res if r is not None)


def checar(c):
    leg = c.palavras_legenda()
    if not leg or not c.overlay_dir:
        return {"ok": True, "detalhe": "sem legenda ou sem overlay"}
    try:
        from motor.provedores.visao_local import DetectorRostos
        det = DetectorRostos(c.cfg)
    except Exception as e:  # noqa: BLE001
        return {"ok": True, "detalhe": f"detector de rosto indisponível ({e})"}
    if det.nome == "nenhum":
        return {"ok": True, "detalhe": "detector de rosto indisponível (NÃO VERIFICADO)"}
    amostra = _amostra(c, leg)
    from motor.etapas.qa import LoteDivergiu
    if os.environ.get("EDITOR_QA_ROSTO_LOTE", "1") == "0" or not hasattr(c, "quadros_em"):
        achados, amostras = _medir_em_serie(c, det, amostra)
    else:
        try:
            achados, amostras = _medir_em_lote(c, det, amostra)
        except LoteDivergiu:
            achados, amostras = _medir_em_serie(c, det, amostra)
    evid = []
    if achados:
        q = c.quadro(achados[0]["t"])
        if q is not None:
            evid.append(c.salvar_quadro(q, f"rosto_{achados[0]['t']:.1f}.jpg"))
    return {"ok": not achados, "valor": achados[:10], "evidencia": evid,
            "detalhe": f"{len(achados)} cruzamento(s) legenda x rosto em {amostras} amostras ({det.nome})"}
