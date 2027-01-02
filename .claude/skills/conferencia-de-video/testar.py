#!/usr/bin/env python3
"""Teste negativo do portao: fabrica clipes com defeito plantado e confere se ele reprova cada um.

  python3 -I -B testar.py --pasta PASTA_FORA_DO_REPOSITORIO

Nenhum clipe entra no repositorio: eles sao desenhados aqui, com formas e letras, sem pessoa real.
O clipe "limpo" tem de sair sem nenhum apontamento nas checagens testadas (alarme falso conta como falha).
"""
import argparse, json, subprocess, sys
from pathlib import Path

import cv2
import numpy as np

AQUI = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30


def cena(i, tom=0):
    """Fundo que anda devagar, para nao contar como imagem parada."""
    y, x = np.mgrid[0:H // 8, 0:W // 8].astype(np.float32)
    f = np.stack([70 + 30 * np.sin((x + 2.2 * i) / 19 + tom), 60 + 28 * np.sin((y + 1.4 * i) / 13 + tom),
                  62 + 26 * np.sin((x + y + 1.9 * i) / 23 + 2 * tom)], -1)
    return cv2.resize(np.clip(f, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)


def letra(f, texto, y, x=500, cor=(245, 245, 245)):
    cv2.putText(f, texto, (x, y), cv2.FONT_HERSHEY_DUPLEX, 1.7, cor, 3, cv2.LINE_AA)
    return f


def grava(arq, quadros, som="ok"):
    n = len(quadros)
    d = n / FPS
    amp = "0.32*sin(2*PI*220*t)*(0.75+0.25*sin(2*PI*0.7*t))"
    if som == "buraco":
        amp += "*if(between(t,1.2,2.0),0,1)"
    if som == "baixo":
        amp = amp.replace("0.32", "0.02")
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", f"aevalsrc='{amp}':s=48000:d={d}", "-c:v", "libx264", "-preset",
                          "ultrafast", "-crf", "20", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-pix_fmt", "yuv420p",
                          "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                          "-c:a", "aac", "-shortest", str(arq)], stdin=subprocess.PIPE)
    for q in quadros:
        p.stdin.write(q.tobytes())
    p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg falhou ao gravar " + arq.name)


def base(n=120, corte=60, texto="legenda de teste bem legivel"):
    return [letra(cena(i, 0 if i < corte else 2), texto, 900) for i in range(n)]


def clipes():
    yield "limpo", base(), "ok", None
    q = base()
    q[30] = cv2.flip(q[30], 1)
    yield "quadro-solto", q, "ok", "quadro_solto"
    q = base()
    for i in range(20, 50, 4):
        q[i] = q[i - 1]
    yield "camera-lenta-picada", q, "ok", "quadro_repetido"
    q = base()
    q[75] = q[76] = np.zeros_like(q[0])
    yield "preto-no-meio", q, "ok", "preto_ou_branco"
    q = [letra(cena(i, 0 if i < 60 else 2), "texto cinza sobre cinza", 900, cor=(138, 138, 138)) for i in range(120)]
    yield "contraste-baixo", q, "ok", "legenda_contraste"
    q = [letra(cena(i, 0 if i < 60 else 2), "legenda colada na borda", 1068, x=14) for i in range(120)]
    yield "margem-estourada", q, "ok", "legenda_margem"
    q = [cena(i, 0 if i < 60 else 2 if i < 69 else 4) for i in range(120)]
    for i in range(60, 69):
        letra(q[i], "ninguem consegue ler isto aqui", 600)
    yield "texto-relampago", q, "ok", "plano_curto_com_texto"
    yield "buraco-de-som", base(), "buraco", "som"
    yield "som-baixo", base(), "baixo", "som"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pasta", type=Path, required=True)
    ap.add_argument("--fios", default="2")
    o = ap.parse_args()
    pasta = o.pasta.resolve()
    if any((p / ".git").exists() for p in (pasta, *pasta.parents)):
        sys.exit("escolha uma pasta fora do repositorio")
    pasta.mkdir(parents=True, exist_ok=True)
    falhou = 0
    testadas = {"quadro_solto", "quadro_repetido", "preto_ou_branco", "legenda_contraste", "legenda_margem",
                "plano_curto_com_texto", "som", "qr_code", "rosto_borrado", "halo_de_recorte"}
    for nome, quadros, som, espera in clipes():
        arq = pasta / f"{nome}.mp4"
        grava(arq, quadros, som)
        r = subprocess.run([sys.executable, "-I", "-B", str(AQUI / "conferir.py"), str(arq), "--saida", str(pasta / nome),
                            "--sem-fala", "--fios", o.fios, "--quadros", "8"], capture_output=True, text=True)
        if r.returncode not in (0, 1, 2):
            print(f"FALHOU  {nome}: o portao quebrou\n{r.stderr[-800:]}")
            falhou += 1
            continue
        d = json.loads((pasta / nome / "ficha.json").read_text(encoding="utf-8"))
        pegou = {k for k, i in d["maquina"].items() if k in testadas and i["achados"]}
        bom = espera in pegou if espera else not pegou
        bom = bom and d["resultado"] != "PASSOU"             # sem olho humano e sem transcricao, nunca passa
        resto = pegou - {espera}
        print(f"{'ok     ' if bom else 'FALHOU '} {nome:22} esperado: {espera or 'nada'}; apontou: {', '.join(sorted(pegou)) or 'nada'}"
              + (f"  (a mais: {', '.join(sorted(resto))})" if espera and resto else ""))
        falhou += not bom
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
