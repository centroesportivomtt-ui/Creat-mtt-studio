"""zona_segura: todo texto do overlay fica dentro da zona segura do Reels (topo 285, base 440, direita 120, esquerda 60 px).

Mede o alfa REAL dos quadros do overlay (amostra a cada 3 quadros) nos instantes em que só há camadas de texto no ar
(legenda, chip, gancho, rótulo, selo...). Camadas de tela cheia (fecho, fundo, transição, HUD) ficam fora da medida.
22/12: elemento na tela entrando ou saindo e a máscara de coração têm desconto próprio (`_descontos`); pousado, o elemento é medido.
Tolerância de 16 px (sombra do texto e cantoneiras do chip, que o kit encosta no limite). Evidência: o quadro do pior caso com a zona desenhada.
Estilo cinema (01/12/2026): `legenda_cinema` e `chip_serie` são TEXTO e ficam fora de TELA_CHEIA, medidos como qualquer legenda.
O véu atrás da legenda (alfa <= 0,26) e o fundo translúcido do chip (alfa 0,66) ficam abaixo do limite de alfa da medida (> 200
de 255): só a letra conta.

15/12 (releitura, item 11): a zona é a do FORMATO do filme (montagem/formatos.py). No 9:16 é a mesma de sempre (285/440/120/60);
no 4:5, 1:1 e 16:9 é a de cada tela (o 4:5 também passa na aba Reels, e lá a interface cobre os últimos 155 px e a direita).
Antes, com a zona do Reels fixa em px, um 1080x1350 media o texto contra uma faixa feita para outro quadro.
Fora do 9:16 a conferência também mede o ROSTO (YuNet, 1 quadro por segundo do filme final): o reenquadre do formato tem de
deixar quem fala dentro da zona. Por ora isso só informa (valor `rosto`), não segura: a régua nova entra medida, sem alarme falso
(onda 3 da releitura).
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ID, BLOQUEIA = "zona_segura", True
REGUA = "2026-12-22-quadro-da-transicao"                                   # a medida mudou: relatório de antes é conferido de novo
ZONA = {"topo": 285, "base": 440, "direita": 120, "esquerda": 60}       # a do 9:16 (a de cada formato: zona_do_quadro)


def zona_do_quadro(W: int, H: int) -> dict:
    """15/12: a zona segura do formato do filme (9:16 = ZONA, sem mudança)."""
    from motor.etapas.montagem import formatos as FMT
    return FMT.zona(W, H)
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
# mascara_coracao (22/12/2026): o campo escuro toma 78% do quadro, abaixo do CHEIO, e a caixa do alfa virava o quadro inteiro:
# todo filme com ela reprovava. Não vai para TELA_CHEIA porque a legenda continua por cima: ali só conta o que não é o campo
# nem o traço do coração (`_descontos`).
CAMPO_CHEIO = {"mascara_coracao"}
TINTA_DIF = 64      # diferença de cor (0-255) que separa a letra do campo; a sombra preta da legenda sobre o azul-escuro fica abaixo
CHEIO = 0.95        # quadro com >= 95% do overlay opaco é tela cheia (preto inicial, cartão): não há texto "fora" a medir


def threads_png() -> int:
    """Threads da leitura dos PNG da conferência: EDITOR_QA_PNG_THREADS (padrão 6), nunca mais que os núcleos da cota."""
    from motor.etapas.montagem.comum import nucleos
    try:
        n = int(os.environ.get("EDITOR_QA_PNG_THREADS") or 6)
    except ValueError:
        n = 6
    return max(1, min(n, nucleos()))


def _descontos(ativos: list[dict], t: float, W: int, H: int) -> tuple | None:
    """22/12 (revisão): o que os elementos na tela põem no quadro e que não é texto fora do lugar. () = nada a descontar (todo
    filme sem elementos); None = quadro sem medida (a máscara abrindo ou fechando varre a tela toda).
    - elemento entrando ou saindo (as janelas do próprio kit, `texto_caixas.pousando`): ele atravessa a borda de propósito. Sai
      da medida só a faixa de altura dele; a legenda, embaixo, continua medida. Pousado, vale a zona como para qualquer texto;
    - máscara de coração: o campo escuro (pela cor) e o traço do coração (pela curva do kit)."""
    from motor.etapas.montagem import texto_caixas as TC
    out = []
    for m in ativos:
        if m["modelo"] in CAMPO_CHEIO:
            if TC.pousando(m, t):
                return None
            p = m.get("props") or {}
            h = str(p.get("campo") or "#10223E").lstrip("#")
            out.append(("campo", tuple(int(h[k:k + 2], 16) for k in (4, 2, 0)), round(W * float(p.get("x", 0.5))),
                        round(H * float(p.get("y", 0.36))), round(W * float(p.get("tamanho") or 0.92))))
        elif m["modelo"] in TC.ELEMENTOS and TC.pousando(m, t):
            c = TC.caixa_elemento(m, W, H)
            if c:
                folga = 40 + 0.35 * (c[3] - c[1])        # o pulo, o balanço e o giro de quem ainda não pousou
                topo = 0 if (m.get("props") or {}).get("entrada") == "queda" else c[1] - folga
                out.append(("faixa", max(0, int(topo)), max(0, int(c[3] + folga))))
    return tuple(out)


def _descontar(a, img, descontos: tuple):
    """Tira do alfa `a` (bool, no lugar) o que `_descontos` mandou."""
    import cv2
    from motor.etapas.montagem import texto_caixas as TC
    for d in descontos:
        if d[0] == "faixa":
            a[d[1]:d[2]] = False
            continue
        _, bgr, cx, cy, w = d
        a &= cv2.absdiff(img[:, :, :3], np.full_like(img[:, :, :3], bgr)).max(2) > TINTA_DIF
        meia = [(x * w, y * w) for x, y in TC.metade_do_coracao()]
        curva = np.int32([(cx + x, cy + y) for x, y in meia] + [(cx - x, cy + y) for x, y in reversed(meia)])
        traco = np.zeros(a.shape, np.uint8)
        cv2.polylines(traco, [curva], True, 1, max(3, int(0.21 * w)))      # o traço, o branco, a batida e o torto da mão (medido: até 0,083 da largura)
        a &= traco == 0
    return a


def caixa_png(p: str, descontos: tuple = ()):
    """Caixa (x0, y0, x1, y1) do alfa > 200 do PNG do kit; None sem alfa, sem texto ou tela cheia (>= CHEIO opaco).
    `descontos`: o que não conta como texto naquele quadro (elementos na tela: `_descontos`)."""
    import cv2
    o = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if o is None or o.ndim < 3 or o.shape[2] < 4:
        return None
    a = o[:, :, 3] > 200
    if descontos:
        a = _descontar(a, o, descontos)
    ys, xs = np.where(a.any(1))[0], np.where(a.any(0))[0]
    if a.mean() >= CHEIO:          # caixa = quadro inteiro sempre reprovaria: é grafismo de tela cheia
        ys = xs = []
    return None if len(ys) == 0 else (int(xs[0]), int(ys[0]), int(xs[-1]), int(ys[-1]))


def _no_quadro(m: dict, n: int, fps: float) -> bool:
    """A camada está desenhada no quadro `n`? O kit usa de <= t < ate; o bloco HyperFrames é colado do quadro round(de x fps) ao
    round(ate x fps) (`overlay._hf_colar`). 22/12 (p_484280532a v5): transição que começa em 26,41 s aparece já no quadro de 26,40 s;
    um quadro só dela, medido como texto, segurou o filme inteiro («1 quadro com texto fora da zona, 368 px»)."""
    de, ate, t = float(m["de"]), float(m["ate"]), n / fps
    return de <= t < ate or int(round(de * fps)) <= n < int(round(ate * fps))


def checar(c):
    import cv2
    d = c.overlay_dir
    if not d or not os.path.isdir(d):
        tem_texto = bool(c.edl.get("motion")) or bool((c.edl.get("legendas") or {}).get("palavras"))
        return {"ok": not tem_texto, "bloqueia": tem_texto, "detalhe": "overlay indisponível para medir" if tem_texto else "sem overlay (nada a conferir)"}
    mot = c.edl.get("motion", []) or []
    W, H = c.W, c.H
    Z = zona_do_quadro(W, H)
    x0, x1 = Z["esquerda"] - TOL, W - Z["direita"] + TOL
    y0, y1 = Z["topo"] - TOL, H - Z["base"] + TOL
    piores, medidos = [], 0
    # 02/12 (QA mais rápido, mesma medida): primeiro a lista dos quadros medidos (mesma amostra a cada 3, mesma regra de tela
    # cheia), depois a caixa de cada PNG (um por inode) em várias threads (imread e numpy soltam o GIL), e por fim a mesma
    # comparação, na mesma ordem. O resultado é o de antes, quadro a quadro (teste: test_qa_rapido.py).
    amostra = []
    for n in range(0, int(round(c.edl["duracao"] * c.FPS)), 3):
        t = n / c.FPS
        ativos = [m for m in mot if m["de"] <= t < m["ate"]]
        if any(m["modelo"] in TELA_CHEIA and _no_quadro(m, n, c.FPS) for m in mot):
            continue
        p = os.path.join(d, f"quadro_{n:05d}.png")
        if not os.path.exists(p):
            continue
        desc = _descontos(ativos, t, W, H)
        if desc is None:
            continue
        amostra.append((n, (os.stat(p).st_ino, desc), p))        # 22/12: a chave leva o desconto (sem elementos é sempre ())
    por_ino: dict = {}
    for _n, chave, p in amostra:
        por_ino.setdefault(chave, p)
    with ThreadPoolExecutor(max_workers=threads_png(), thread_name_prefix="qa-zona") as ex:
        cache = dict(zip(por_ino.keys(), ex.map(caixa_png, por_ino.values(), [k[1] for k in por_ino])))
    for n, chave, _p in amostra:
        bb = cache[chave]
        if bb is None:
            continue
        medidos += 1
        fora = max(x0 - bb[0], bb[2] - x1, y0 - bb[1], bb[3] - y1)
        if fora > 0:
            piores.append((fora, n, bb))
    rosto = _rosto_do_formato(c, W, H)
    # 15/12: fora do 9:16 o valor diz a zona usada e o rosto; no 9:16 o valor fica exatamente o de antes
    extra = {"zona": Z, **({"rosto": rosto} if rosto else {})} if Z != ZONA else {}
    if not piores:
        val = {"quadros_medidos": medidos, **extra}
        return {"ok": True, "valor": val, "detalhe": f"{medidos} quadros com texto medidos, tudo dentro da zona" + _frase_rosto(rosto)}
    piores.sort(reverse=True)
    fora, n, bb = piores[0]
    q = c.quadro(n / c.FPS)
    evid = []
    if q is not None:
        cv2.rectangle(q, (Z["esquerda"], Z["topo"]), (W - Z["direita"], H - Z["base"]), (0, 255, 0), 3)
        cv2.rectangle(q, bb[:2], bb[2:], (0, 0, 255), 3)
        evid.append(c.salvar_quadro(q, f"zona_{n:05d}.jpg"))
    return {"ok": False, "valor": {"quadros_fora": len(piores), "pior_px": int(fora), "pior_t": round(n / c.FPS, 2), "caixa": list(bb),
                                   **extra},
            "detalhe": f"{len(piores)} quadro(s) com texto fora da zona; pior {fora} px em {n / c.FPS:.2f} s" + _frase_rosto(rosto),
            "evidencia": evid}


# ---------------------------------------------------------------- rosto na zona (15/12, formato além do 9:16)
def janelas_tela_cheia(edl: dict) -> list[tuple[float, float]]:
    """(de, ate) das camadas de tela cheia (fecho, cartão, transição...): ali o rosto some ou fica desfocado de propósito."""
    return [(float(m["de"]), float(m["ate"])) for m in (edl or {}).get("motion") or [] if m.get("modelo") in TELA_CHEIA]


def rostos_no_quadro(det, q) -> list[list[float]]:
    """As caixas do detector (frações do quadro) medidas com 540 px de lado menor, sem amassar a proporção. O YuNet não vê rosto
    com mais de uns 650 px: no quadro cheio o close sumia. 23/12."""
    import cv2
    H, W = q.shape[:2]
    e = 540 / min(H, W)
    return det.detectar(cv2.resize(q, (round(W * e), round(H * e))))


def rostos_fora_da_zona(final, W: int, H: int, fps: float, duracao: float, modelo: str, passo_s: float = 1.0,
                        ler=None, pular: list | None = None) -> dict:
    """Um quadro por segundo do filme (no meio de cada segundo): o maior rosto (YuNet) cabe na zona segura do formato?
    `pular`: janelas (de, ate) fora da medida (tela cheia: `janelas_tela_cheia`). Devolve {amostras, com_rosto, fora,
    pior_px, tempos_fora, tempos_sem_rosto}. `ler(t) -> quadro BGR` troca a leitura (teste)."""
    import subprocess

    from motor.provedores.visao_local import DetectorRostos
    det = DetectorRostos(None, modelo=modelo)
    if det.yunet is None:
        raise RuntimeError("YuNet não carregou")
    Z = zona_do_quadro(W, H)

    def _ler(t):
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.3f}", "-i", str(final), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, timeout=60)
        if r.returncode != 0 or len(r.stdout) < W * H * 3:
            return None
        return np.frombuffer(r.stdout[: W * H * 3], np.uint8).reshape(H, W, 3)
    ler = ler or _ler
    tempos = [t for t in (round(passo_s * (k + 0.5), 3) for k in range(max(1, int(float(duracao) // passo_s))))
              if not any(a <= t < b for a, b in pular or [])]
    com, fora, pior, t_fora, sem = 0, 0, 0, [], []
    for t in tempos:
        q = ler(t)
        if q is None:
            continue
        rs = rostos_no_quadro(det, q)
        if not rs:
            sem.append(t)
            continue
        x, y, w, h = max(rs, key=lambda r: r[2] * r[3])[:4]
        bb = (x * W, y * H, (x + w) * W, (y + h) * H)
        com += 1
        d = max(Z["esquerda"] - bb[0], Z["topo"] - bb[1], bb[2] - (W - Z["direita"]), bb[3] - (H - Z["base"]))
        if d > TOL:
            fora += 1
            pior = max(pior, int(round(d)))
            t_fora.append(t)
    return {"amostras": len(tempos), "com_rosto": com, "fora": fora, "pior_px": pior, "tempos_fora": t_fora[:12],
            "tempos_sem_rosto": sem[:12]}


def _rosto_do_formato(c, W: int, H: int) -> dict | None:
    """Só fora do 9:16 e só com o YuNet no disco (a conferência nunca baixa modelo). Falha não derruba a checagem."""
    from motor.etapas.montagem import formatos as FMT
    if FMT.razao(W, H) in (None, FMT.PADRAO):
        return None
    try:
        from motor.etapas.montagem import reframe as RF
        modelo = RF.modelo_rostos(getattr(c, "cfg", None))
        if not modelo:
            return None
        return rostos_fora_da_zona(c.final, W, H, c.FPS, float(c.edl.get("duracao") or 0), modelo, pular=janelas_tela_cheia(c.edl))
    except Exception as e:  # noqa: BLE001 - a medida do rosto só informa
        return {"erro": f"{type(e).__name__}: {str(e)[:120]}"}


def _frase_rosto(rosto: dict | None) -> str:
    if not rosto or "amostras" not in rosto:
        return ""
    if not rosto["com_rosto"]:
        return f"; rosto: nenhum nas {rosto['amostras']} amostras"
    return (f"; rosto dentro da zona em {rosto['com_rosto'] - rosto['fora']} de {rosto['com_rosto']} amostras com rosto"
            + (f" (pior {rosto['pior_px']} px)" if rosto["fora"] else ""))
