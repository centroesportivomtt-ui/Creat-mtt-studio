"""Cobertura da transição gráfica (22/12): a transição existe para esconder o CORTE, nunca o filme.

Defeito medido no filme do açougue (v14): o bloco `hf_tr_rabisco` deixava a tela INTEIRA amarela de 27,13 a 27,90 s. O
arquivo do catálogo segura o fundo sólido por 0,5 s de propósito («janela do corte») e a prova do bloco só conferia começo
limpo, fim limpo e pico acima de 35%: ninguém media QUANTO TEMPO o quadro ficava cheio. A regra da casa agora é medida:

- nenhuma transição cobre o quadro inteiro com uma cor só por mais de 0,25 s (`COR_UNICA_MAX_S`);
- o pico da cobertura fica em cima do corte (desvio de até `PICO_FORA_S`).

Três lugares usam esta régua, com os mesmos números: a prova do bloco (packages/kit/hyperframes/provar.py, que não importa o
motor e por isso repete `medir_quadro`; o teste confere que as duas dão o mesmo), a trava da montagem (`travar_bloco`, chamada
por overlay._hf_preparar depois dos PNG do bloco e antes da colagem) e a conferência do filme pronto (qa/tela_cor_unica.py,
que mede o filme codificado e tem régua própria).

«Cor só»: o ponto do quadro tapa o filme (alfa >= 235) e a cor dele está a até 28 níveis da cor mediana dos pontos que tapam.
Quadro cheio: >= 97% dos pontos assim. Colagem de papel, parede de palavras e véu translúcido não entram: não são uma cor só.
"""
from __future__ import annotations

import pathlib

import numpy as np

COR_UNICA_MAX_S = 0.25     # a regra: quadro cheio de uma cor só por mais do que isto é filme escondido
ALVO_S = 0.2               # a camada encurtada fica com isto de quadro cheio (folga sob a regra)
QUADRO_CHEIO = 0.97        # fração do quadro
ALFA_TAPA = 235            # de 255: daqui para cima o filme não aparece por baixo
TOL_COR = 28               # níveis (de 255) em volta da cor mediana
PICO_FORA_S = 0.07         # até 2 quadros de desvio a camada não anda (filme antigo sai igual); a partir de 3, o pico vai ao corte
PLATO = 0.01               # cobertura a até isto do máximo conta como pico
PASSO = 4                  # mede 1 ponto a cada 4 (1080x1920 vira 270x480): a régua é de área, não de detalhe


class CoberturaDemais(RuntimeError):
    """A camada não cabe na regra nem encurtada: sai do filme (o corte fica com a transição do vídeo ou seco)."""


def medir_quadro(q: np.ndarray) -> tuple[float, float]:
    """(cobertura, cor_unica) de um quadro RGBA do bloco: alfa médio (0 a 1) e a fração do quadro tapada por UMA cor."""
    a = q[..., 3]
    cob = float(a.mean() / 255.0)
    tapa = a >= ALFA_TAPA
    if int(tapa.sum()) < 16:
        return cob, 0.0
    rgb = q[..., :3].astype(np.int16)
    med = np.median(rgb[tapa], axis=0)
    perto = (np.abs(rgb - med).max(axis=-1) <= TOL_COR) & tapa
    return cob, float(perto.sum() / a.size)


def curva(d: pathlib.Path, quadros: int) -> list[tuple[float, float]]:
    """`medir_quadro` de cada PNG do bloco (quadro que falta conta como vazio)."""
    from PIL import Image
    out = []
    for k in range(int(quadros)):
        arq = pathlib.Path(d) / f"quadro_{k:05d}.png"
        if not arq.exists():
            out.append((0.0, 0.0))
            continue
        out.append(medir_quadro(np.asarray(Image.open(arq).convert("RGBA"))[::PASSO, ::PASSO]))
    return out


def trechos(flags) -> list[tuple[int, int]]:
    """Função pura: os intervalos [a, b) de quadros seguidos com a marca ligada."""
    out, ini = [], None
    for k, f in enumerate(list(flags) + [False]):
        if f and ini is None:
            ini = k
        elif not f and ini is not None:
            out.append((ini, k))
            ini = None
    return out


def cheios(cur: list[tuple[float, float]]) -> list[tuple[int, int]]:
    return trechos(c >= QUADRO_CHEIO for _, c in cur)


def maior_cheio_s(cur: list[tuple[float, float]], fps: float) -> float:
    """O maior trecho com o quadro cheio de uma cor só, em segundos (0 se nunca enche)."""
    return max([b - a for a, b in cheios(cur)] or [0]) / float(fps)


def pico(cur: list[tuple[float, float]]) -> float:
    """O quadro (pode ser fração) em que a transição mais cobre: o meio do maior trecho cheio; sem trecho cheio, o meio do
    platô em volta da cobertura máxima. É ali que o corte do filme tem de cair."""
    ch = cheios(cur)
    if ch:
        a, b = max(ch, key=lambda t: t[1] - t[0])
        return (a + b - 1) / 2.0
    cob = [c for c, _ in cur]
    if not cob:
        return 0.0
    k = int(np.argmax(cob))
    a = b = k
    while a > 0 and cob[a - 1] >= cob[k] - PLATO:
        a -= 1
    while b + 1 < len(cob) and cob[b + 1] >= cob[k] - PLATO:
        b += 1
    return (a + b) / 2.0


def travar(cur: list[tuple[float, float]], fps: float, n0: int, corte_q: float | None = None, entrada_coberta: bool = False) -> dict:
    """Função pura: a trava de cobertura de UMA camada de transição. `cur`: a curva medida; `n0`: o quadro do filme em que o
    bloco começa; `corte_q`: o quadro do corte (None: não se sabe; o pico fica onde estava); `entrada_coberta`: o bloco começa
    cheio no corte e depois limpa (o corte é o começo).

    Devolve {"mapa": quadros do bloco que entram, em ordem (None = todos), "n0": onde o bloco começa agora, "acao": None |
    "encurtada" | "deslocada" | "encurtada e deslocada", "cheio_s": o maior trecho cheio antes, "cheio_depois_s", "desvio_s":
    quanto o pico estava longe do corte}. Camada dentro da regra e com o pico no corte: mapa None e o mesmo n0 (nada muda).
    Levanta CoberturaDemais se nem encurtada ela cabe."""
    fps = float(fps)
    cabe = int(COR_UNICA_MAX_S * fps + 1e-6)              # quadros cheios que cabem na regra (7 a 30 fps)
    alvo = max(1, int(ALVO_S * fps + 1e-6))
    mapa = list(range(len(cur)))
    antes = maior_cheio_s(cur, fps)
    pk0 = 0.0 if entrada_coberta else pico(cur)
    encurtou = False
    for a, b in reversed(cheios(cur)):
        if b - a > cabe:
            # sai o MEIO do trecho cheio (quadros iguais: ninguém vê o salto); a entrada e a saída do desenho ficam inteiras
            del mapa[a + (alvo + 1) // 2: b - alvo // 2]
            encurtou = True
    cur2 = [cur[k] for k in mapa]
    depois = maior_cheio_s(cur2, fps)
    if depois > COR_UNICA_MAX_S + 1e-9:
        raise CoberturaDemais(f"cobre o quadro inteiro com uma cor só por {depois:.2f} s mesmo encurtada (regra: até {COR_UNICA_MAX_S:g} s)")
    pk = 0.0 if entrada_coberta else pico(cur2)
    desvio = 0.0 if corte_q is None else (n0 + pk0 - float(corte_q)) / fps
    deslocou = corte_q is not None and abs(desvio) > PICO_FORA_S
    novo_n0 = int(n0)
    if corte_q is None:
        if encurtou:
            novo_n0 = int(round(n0 + pk0 - pk))           # sem saber o corte: o pico fica no mesmo instante do filme
    elif encurtou or deslocou:
        novo_n0 = int(round(float(corte_q) - pk))         # o pico vai para cima do corte
    acao = " e ".join(x for x, s in (("encurtada", encurtou), ("deslocada", deslocou)) if s) or None
    return {"mapa": mapa if encurtou else None, "n0": novo_n0, "acao": acao, "cheio_s": round(antes, 3),
            "cheio_depois_s": round(depois, 3), "desvio_s": round(desvio, 3)}


def travar_bloco(pronto: dict, camada: dict, rec: dict, fps: float) -> str | None:
    """A trava na montagem: mede os PNG do bloco de transição recém-renderizado e ajusta `pronto` (de, ate, mapa, trava) no
    lugar. Devolve o aviso para o relatório da montagem (None se nada mudou). Só levanta CoberturaDemais (a camada sai, quem
    chama põe a transição de sempre); qualquer outra falha da medida vira aviso e a camada segue como veio: o filme nunca cai
    por causa da trava."""
    cid = camada.get("id") or pronto.get("modelo")
    try:
        cur = curva(pathlib.Path(pronto["dir"]), int(pronto.get("quadros") or 0))
        n0 = int(round(float(pronto["de"]) * fps))
        corte = (camada.get("props") or {}).get("corte")
        coberta = bool(rec.get("entrada_coberta"))
        corte_q = float(corte) * fps if isinstance(corte, (int, float)) and not isinstance(corte, bool) else (float(n0) if coberta else None)
        r = travar(cur, fps, n0, corte_q, coberta)
    except CoberturaDemais:
        raise
    except Exception as e:  # noqa: BLE001 - sem medida a camada segue como sempre
        return f"{cid}: não deu para medir a cobertura da transição ({type(e).__name__}); ela entrou como veio"
    if not r["acao"]:
        return None
    n = len(r["mapa"]) if r["mapa"] else int(pronto.get("quadros") or 0)
    pronto["de"] = r["n0"] / fps
    pronto["ate"] = (r["n0"] + n) / fps
    if r["mapa"]:
        pronto["mapa"] = r["mapa"]
    pronto["trava"] = [r["n0"], r["mapa"]]                 # entra na chave do overlay: a colagem mudou
    partes = []
    if "encurtada" in r["acao"]:
        partes.append(f"cobria o quadro inteiro com uma cor só por {r['cheio_s']:.2f} s e foi encurtada para {r['cheio_depois_s']:.2f} s")
    if "deslocada" in r["acao"]:
        partes.append(f"o pico estava a {abs(r['desvio_s']):.2f} s do corte e foi para cima dele")
    return f"{cid}: transição «{pronto.get('modelo')}»: " + "; ".join(partes) + " (a transição esconde o corte, não o filme)"
