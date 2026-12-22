"""Prova em quadro dos blocos HyperFrames (16/12/2026, onda 6). Ferramenta de bancada: roda a ponte com uma frase de amostra,
mede os quadros e grava provas.json. Só bloco com prova verde entra no filme (o motor lê provas.json).

    python hyperframes/provar.py                      # todos os blocos do registro
    python hyperframes/provar.py hf_leg_destaque ...  # só estes
    python hyperframes/provar.py --olhado hf_leg_destaque,hf_tr_flash   # marca os que um humano olhou em tamanho real

Medidas (sem opinião, só o que o quadro mostra):
- legenda: há texto em >= 85% dos quadros em que uma palavra está sendo dita; o desenho não encosta na borda da caixa da
  zona segura (encostar = cortado); o primeiro quadro, antes da 1a palavra, está vazio; e (16/12, onda 8) o bloco tem
  CONTRASTE PRÓPRIO: posto sobre branco e sobre preto, a tinta dele continua com pelo menos 4,5:1 entre o claro e o escuro
  (contorno, sombra dura ou placa atrás da letra). O bloco HyperFrames não troca de cor pelo fundo medido, como a legenda
  do kit faz; sem contraste próprio ele some num fundo claro. A prova antiga (sem `contraste_proprio`) continua valendo.
- transição: começa e termina limpa (< 3% de cobertura; a de "entrada coberta" começa cheia); o pico (cobertura máxima)
  passa de 35% do quadro; o pico vira `pico` (fração da duração) para o corte do vídeo cair ali. 22/12 (açougue v14: 0,8 s de
  tela amarela no rabisco, que tinha prova verde): mede também QUANTO TEMPO o quadro fica INTEIRO de uma cor só (`cheio_s`);
  passou de 0,25 s, a prova fica vermelha e o bloco sai do acervo (a transição esconde o corte, não o filme). `pico` passa a
  ser o MEIO do trecho cheio (ou do platô da cobertura máxima), não o primeiro quadro dele. `tapado_s` (filme escondido por
  qualquer desenho) fica anotado, sem barrar. A mesma régua está em services/motor/motor/etapas/montagem/cobertura.py.
  Transição que escreve o texto do filme (`requer_texto`/`usa_texto`) é provada com um texto de amostra e a tinta dela tem de
  ter contraste próprio (`contraste_texto` >= 4,5:1): texto de transição, quando existe, é legível.
Grava também uma folha com 6 quadros sobre fundo cinza em <tmp>/hf-provas/<bloco>.jpg para o olho humano.
Depende só de Pillow e numpy (os mesmos do motor). Nada pago, nada de rede no render.
"""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

AQUI = pathlib.Path(__file__).resolve().parent
REG = AQUI / "registro.json"
PROVAS = AQUI / "provas.json"
TMP = pathlib.Path(os.environ.get("HF_PROVAS_TMP") or (pathlib.Path(tempfile.gettempdir()) / "hf-provas"))
ZONA = {"topo": 285, "base": 440, "esquerda": 60, "direita": 120}
# frase de amostra sem marca de ninguém (nem da creat.MTT nem de cliente)
AMOSTRA = [("Hoje", 0.15, 0.42), ("tem", 0.42, 0.6), ("oferta", 0.6, 1.05, True), ("de", 1.05, 1.15), ("verdade,", 1.15, 1.6),
           ("corre", 1.85, 2.15), ("que", 2.15, 2.3), ("acaba", 2.3, 2.75, True), ("amanhã", 2.75, 3.2), ("cedo!", 3.2, 3.55)]
TEXTO_AMOSTRA = "HOJE TEM"   # 22/12: o texto de amostra da transição que escreve (sem marca de ninguém)
ENTRADA_COBERTA = ()   # vem do registro: `entrada_coberta` (corte seco para o bloco cheio, que depois limpa)


def _paginas(pal, por):
    out, a = [], 0
    for k in range(1, len(pal) + 1):
        if k == len(pal) or k - a >= por or pal[k]["i"] - pal[k - 1]["f"] > 0.45 or re.search(r"[.!?,]$", pal[k - 1]["p"]):
            out.append([a, k - 1])
            a = k
    return out


def pedido(bid: str, rec: dict, saida: pathlib.Path) -> dict:
    ped = {"bloco": bid, "formato": {"w": 1080, "h": 1920, "fps": 30}, "escala": 1, "zona": ZONA, "saida": str(saida), "workers": 1}
    if rec["tipo"] == "legenda":
        pal = [{"p": w[0], "i": w[1], "f": w[2], "chave": len(w) > 3} for w in AMOSTRA]
        ped.update(duracao=4.0, palavras=pal, paginas=_paginas(pal, int(rec.get("por_pagina") or 4)))
    else:
        # 22/12: bloco que desenha o texto do filme é provado COM texto (a parede de palavras passava com a palavra vazia: uma
        # tela branca e depois preta por 2 s, prova que não dizia nada do bloco que vai ao filme)
        ped.update(duracao=float(rec.get("duracao_padrao") or 1.2),
                   texto=rec.get("texto_padrao") or (TEXTO_AMOSTRA if rec.get("requer_texto") or rec.get("usa_texto") else ""))
    return ped


def rodar(ped: dict) -> dict:
    arq = pathlib.Path(ped["saida"]).with_suffix(".json")
    arq.write_text(json.dumps(ped, ensure_ascii=False))
    r = subprocess.run(["node", str(AQUI / "ponte.cjs"), str(arq)], capture_output=True, text=True, timeout=900)
    m = re.search(r"HFSTATS (\{.*\})", r.stdout)
    if r.returncode != 0 or not m:
        raise RuntimeError(f"ponte saiu com {r.returncode}: {(r.stderr or r.stdout)[-500:]}")
    return json.loads(m.group(1))


def _alfa(d: pathlib.Path, n: int) -> np.ndarray:
    return np.asarray(Image.open(d / f"quadro_{n:05d}.png").convert("RGBA"))[..., 3]


CONTRASTE_PROPRIO_MIN = 4.5


def _luminancia(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return lin @ np.array([0.2126, 0.7152, 0.0722])


def contraste_proprio(quadros: list[np.ndarray]) -> float | None:
    """16/12 (onda 8): o pior contraste do bloco consigo mesmo, em fundo branco e em fundo preto. Para cada quadro RGBA com
    tinta: compõe sobre o fundo, olha a caixa da tinta e mede a razão WCAG entre o claro (percentil 97) e o escuro (percentil
    3) lá dentro. Letra branca com contorno escuro dá ~21:1 nos dois fundos; letra branca sem nada atrás dá 1:1 no branco.
    Devolve a mediana dos quadros no pior fundo (None sem quadro com tinta)."""
    por_fundo: dict[int, list[float]] = {0: [], 255: []}
    for q in quadros:
        a = q[..., 3].astype(np.float64) / 255.0
        ys, xs = np.where(a > 16 / 255.0)
        if len(ys) < 50:
            continue
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        rgb, al = q[y0:y1, x0:x1, :3].astype(np.float64), a[y0:y1, x0:x1, None]
        for fundo in por_fundo:
            lum = _luminancia(rgb * al + fundo * (1 - al)).ravel()
            claro, escuro = np.percentile(lum, 97), np.percentile(lum, 3)
            por_fundo[fundo].append(float((claro + 0.05) / (escuro + 0.05)))
    if not por_fundo[0]:
        return None
    return round(min(float(np.median(v)) for v in por_fundo.values()), 2)


# 22/12: a régua de cobertura da transição. Os MESMOS números de motor/etapas/montagem/cobertura.py (o kit não importa o
# motor; tests/test_transicao_cobertura_2212.py confere que as duas medem igual).
COR_UNICA_MAX_S = 0.25     # quadro inteiro de uma cor só por mais do que isto: o bloco esconde o filme
QUADRO_CHEIO = 0.97
ALFA_TAPA = 235
TOL_COR = 28
PLATO = 0.01


def medir_quadro(q: np.ndarray) -> tuple[float, float, float]:
    """(cobertura, cor_unica, tapado) de um quadro RGBA: alfa médio; fração do quadro tapada por UMA cor (alfa >= 235 e cor a
    até 28 níveis da mediana dos pontos que tapam); fração do quadro que tapa o filme com qualquer desenho."""
    a = q[..., 3]
    cob = float(a.mean() / 255.0)
    tapa = a >= ALFA_TAPA
    if int(tapa.sum()) < 16:
        return cob, 0.0, 0.0
    rgb = q[..., :3].astype(np.int16)
    perto = (np.abs(rgb - np.median(rgb[tapa], axis=0)).max(axis=-1) <= TOL_COR) & tapa
    return cob, float(perto.sum() / a.size), float(tapa.sum() / a.size)


def _trechos(flags) -> list[tuple[int, int]]:
    out, ini = [], None
    for k, f in enumerate(list(flags) + [False]):
        if f and ini is None:
            ini = k
        elif not f and ini is not None:
            out.append((ini, k))
            ini = None
    return out


def _pico(cob: list[float], cheios: list[tuple[int, int]]) -> float:
    """O quadro em que o corte cai: o meio do maior trecho cheio; sem trecho cheio, o meio do platô da cobertura máxima."""
    if cheios:
        a, b = max(cheios, key=lambda t: t[1] - t[0])
        return (a + b - 1) / 2.0
    k = int(np.argmax(cob))
    a = b = k
    while a > 0 and cob[a - 1] >= cob[k] - PLATO:
        a -= 1
    while b + 1 < len(cob) and cob[b + 1] >= cob[k] - PLATO:
        b += 1
    return (a + b) / 2.0


def medir(bid: str, rec: dict, ped: dict, st: dict) -> dict:
    d = pathlib.Path(ped["saida"])
    n, fps = int(st["quadros"]), float(st["fps"])
    if rec["tipo"] == "legenda":
        falando, com_texto, borda, primeiro = 0, 0, 0, None
        for k in range(n):
            a = _alfa(d, k)
            tem = bool((a > 16).any())
            t = k / fps
            if k == 0:
                primeiro = tem
            if any(w["i"] + 0.06 <= t <= w["f"] for w in ped["palavras"]):
                falando += 1
                com_texto += tem
            if tem and ((a[:, :2] > 16).any() or (a[:, -2:] > 16).any() or (a[:2, :] > 16).any() or (a[-2:, :] > 16).any()):
                borda += 1
        cob = com_texto / max(1, falando)
        amostra = [np.asarray(Image.open(d / f"quadro_{k:05d}.png").convert("RGBA")) for k in range(0, n, max(1, n // 12))]
        cp = contraste_proprio(amostra)
        cp_ok = cp is None or cp >= CONTRASTE_PROPRIO_MIN
        ok = cob >= 0.85 and borda == 0 and not primeiro and cp_ok
        motivo = [] if ok else ([f"texto em só {cob:.0%} dos quadros falados"] if cob < 0.85 else []) + \
            ([f"encosta na borda da zona segura em {borda} quadros"] if borda else []) + (["desenha antes da 1a palavra"] if primeiro else []) + \
            ([f"sem contraste próprio em fundo claro ou escuro ({cp:g}:1)"] if not cp_ok else [])
        return {"ok": ok, "motivo": "; ".join(motivo), "texto_nos_quadros_falados": round(cob, 3), "quadros_na_borda": borda,
                **({"contraste_proprio": cp} if cp is not None else {})}
    med = [medir_quadro(np.asarray(Image.open(d / f"quadro_{k:05d}.png").convert("RGBA"))[::4, ::4]) for k in range(n)]
    curva = [m[0] for m in med]
    coberta = bool(rec.get("entrada_coberta"))
    ch = _trechos([m[1] >= QUADRO_CHEIO for m in med])
    cheio_s = max([b - a for a, b in ch] or [0]) / fps
    tapado_s = max([b - a for a, b in _trechos([m[2] >= QUADRO_CHEIO for m in med])] or [0]) / fps
    pk = 0.0 if coberta else _pico(curva, ch)
    ini_ok = curva[0] >= 0.35 if coberta else curva[0] < 0.03
    fim_ok = curva[-1] < 0.03
    cheio_ok = cheio_s <= COR_UNICA_MAX_S + 1e-9
    # texto de transição, quando existe, é legível: a tinta do bloco tem contraste próprio (a mesma medida das legendas)
    ct = None
    if rec.get("requer_texto") or rec.get("usa_texto"):
        ct = contraste_proprio([np.asarray(Image.open(d / f"quadro_{k:05d}.png").convert("RGBA")) for k in range(0, n, max(1, n // 12))])
    texto_ok = ct is None or ct >= CONTRASTE_PROPRIO_MIN
    ok = ini_ok and fim_ok and max(curva) >= 0.35 and cheio_ok and texto_ok
    motivo = [] if ok else (["início não está limpo" if not coberta else "não começa coberta"] if not ini_ok else []) + \
        (["não termina limpa"] if not fim_ok else []) + ([f"pico de só {max(curva):.0%}"] if max(curva) < 0.35 else []) + \
        ([f"quadro inteiro de uma cor só por {cheio_s:.2f} s (regra: até {COR_UNICA_MAX_S:g} s)"] if not cheio_ok else []) + \
        ([f"texto da transição sem contraste para ler ({ct:g}:1)"] if not texto_ok else [])
    return {"ok": ok, "motivo": "; ".join(motivo), "pico": round(pk / max(1, n - 1), 3), "cobertura_pico": round(max(curva), 3),
            "inicio": round(curva[0], 3), "fim": round(curva[-1], 3), "entrada_coberta": coberta,
            "cheio_s": round(cheio_s, 3), "tapado_s": round(tapado_s, 3), **({"contraste_texto": ct} if ct is not None else {})}


def folha(bid: str, ped: dict, st: dict) -> pathlib.Path:
    d = pathlib.Path(ped["saida"])
    n = int(st["quadros"])
    ks = [int(round(x * (n - 1))) for x in (0.1, 0.25, 0.4, 0.55, 0.7, 0.85)]
    W, H = 1080, 1920
    tela = Image.new("RGB", (W * 3 // 2, H * 2 // 2), (30, 30, 30))
    for j, k in enumerate(ks):
        bg = Image.new("RGBA", (W, H), (62, 84, 96, 255))
        q = Image.open(d / f"quadro_{k:05d}.png").convert("RGBA")
        bg.alpha_composite(q, (int(st["x"]), int(st["y"])))
        tela.paste(bg.convert("RGB").resize((W // 2, H // 2)), ((j % 3) * W // 2, (j // 3) * H // 2))
    out = TMP / f"{bid}.jpg"
    tela.save(out, quality=82)
    return out


def main(argv: list[str]) -> int:
    reg = json.loads(REG.read_text())["blocos"]
    provas = json.loads(PROVAS.read_text()) if PROVAS.exists() else {"blocos": {}}
    if argv[:1] == ["--olhado"]:
        for bid in argv[1].split(","):
            if bid in provas["blocos"]:
                provas["blocos"][bid]["olhado_em_quadro"] = datetime.date.today().isoformat()
        PROVAS.write_text(json.dumps(provas, ensure_ascii=False, indent=1) + "\n")
        return 0
    TMP.mkdir(parents=True, exist_ok=True)
    alvo = argv or list(reg)
    for bid in alvo:
        rec = reg[bid]
        saida = TMP / bid
        ped = pedido(bid, rec, saida)
        try:
            st = rodar(ped)
            med = medir(bid, rec, ped, st)
            med.update(quadros=st["quadros"], ms_quadro=st["ms_quadro"], captura=st.get("captura"), versao=st.get("versao"),
                       avisos=st.get("avisos") or [], folha=str(folha(bid, ped, st)))
        except Exception as e:  # noqa: BLE001 - bloco que não roda fica com prova vermelha e o motivo
            med = {"ok": False, "motivo": str(e)[:400]}
        anterior = provas["blocos"].get(bid) or {}
        med["data"] = datetime.date.today().isoformat()
        if anterior.get("olhado_em_quadro") and med.get("ok"):
            med["olhado_em_quadro"] = anterior["olhado_em_quadro"]
        provas["blocos"][bid] = med
        print(bid, "OK" if med["ok"] else "FALHOU", med.get("motivo") or "", med.get("ms_quadro") or "", flush=True)
    provas["hyperframes"] = json.loads(REG.read_text()).get("hyperframes")
    PROVAS.write_text(json.dumps(provas, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
