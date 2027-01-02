#!/usr/bin/env python3
"""Portao de conferencia de video da casa.

Uso:
  python3 -I -B conferir.py VIDEO --saida PASTA [--legendas L.json] [--falas F.json]
                            [--revisao R.json] [--sem-fala] [--fios 4]

Devolve, na PASTA (sempre fora do repositorio):
  ficha.json        o resultado, com o sha256 do arquivo conferido
  ficha.html        a mesma ficha para ler, com as folhas
  folha-planos.jpg  um quadro por plano
  folha-maos-N.jpg  "print parado": todo plano com mao visivel, mais o quadro 0
  folha-avisos.jpg  os quadros apontados pela maquina

Saida do processo: 0 PASSOU, 1 NAO PASSOU, 2 PENDENTE (falta verificar algo), 3 erro de uso.
Regra: o que nao deu para verificar vira "nao_verificado". Nunca vira aprovacao.

Formatos aceitos:
  legendas: [{"inicio": 1.2, "fim": 2.8, "texto": "..."}, ...]   (segundos)
  falas:    [{"quem": "...", "inicio": 1.2, "fim": 2.8, "texto": "..."}, ...]   (tempos opcionais)
  revisao:  {"sha256": "...", "itens": {"gestos": {"ok": true, "quem": "...", "nota": "..."}, ...}}
"""
import argparse, difflib, hashlib, html, json, os, re, subprocess, sys, threading, time, unicodedata
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError as e:  # sem isto nao ha conferencia nenhuma
    print(f"falta biblioteca obrigatoria: {e.name}", file=sys.stderr)
    sys.exit(3)

# ------------------------------------------------------------------ limites
L = dict(
    solto_min=3.0, solto_razao=0.55,      # quadro solto: difere dos dois vizinhos, que se parecem
    corte_min=11.0, corte_razao=2.5,
    parado=0.12, parado_quadros=3,        # quadros iguais em sequencia
    picado_min=0.12, picado_max=0.70,     # fracao de quadros repetidos em 1 s com movimento
    preto=10, branco=245,
    plano_texto_s=0.8,
    margem=0.05,                          # 96 px em 1920
    contraste=4.5,
    letra_em_pele=0.10, letra_em_rosto=0.04,
    pele_dE_plano=13.0, pele_dE_corte=24.0,
    borrado=0.33, borrado_quadros=3, sem_foco=0.55,
    halo_forca=14.0, halo_fracao=0.45, halo_quente=3.8,
    lufs=(-16.0, -12.5), pico=-1.0,
    buraco_db=-50.0, buraco_s=0.35,
    fala_salto_db=5.0, fala_cobertura=0.75, legenda_igual=0.72,
)

HUMANOS = {
    "nada_esquecido": "Portao 1: cada fala e cada pedido do dono tem um quadro no filme (lista lado a lado).",
    "quadros_antes_do_render": "Portao 2: um quadro em tamanho real de cada plano, olhado antes de renderizar.",
    "recorte_e_lugar": "Portao 3: ninguem com cara de recorte sobre cenario (bruto x final lado a lado); luz, sombra e foco do lugar; sem membro a mais nem pessoa repetida.",
    "som_de_ouvido": "Portao 3: ouvido inteiro em fone e em celular; efeito gravado, musica com licenca, fim de palavra inteiro.",
    "linguagem_unica": "Portao 3: uma familia de letra (a segunda so com motivo escrito) e uma linguagem visual do comeco ao fim.",
    "gestos": "Portao 4: folha 'print parado' olhada mao por mao, com o quadro 0; nenhum plano comeca na preparacao do gesto.",
    "ma_interpretacao": "Portao 4: numero + frase, palavra cortada, duplo sentido, agradecimento sem dizer a quem.",
    "seguranca_e_terceiros": "Portao 4: cinto, capacete, placa, telefone, nome, QR code e rosto de terceiros.",
    "verdade": "Portao 4: nenhuma afirmacao sem registro.",
    "banca_cega": "Portao 5: alguem que nao editou viu o filme sem explicacao e disse o que entendeu; regua.md aplicada.",
    "ia_com_som": "Portao 6: IA que assiste com som, as cegas; queixa conferida no quadro; versao contra versao so as cegas, nas duas ordens.",
}


def roda(cmd, **k):
    # sem stdin: o ffmpeg le teclado, e uma letra "q" perdida encerrava a leitura no meio sem avisar
    return subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, **k)


def sem_acento(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9 ]+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).split()


class Incompleto(Exception):
    """A leitura parou no meio. Conferir meio filme e dizer 'ok' seria o pior erro deste portao."""


class Ficha:
    def __init__(self):
        self.itens, self.ordem = {}, []

    def abre(self, nome, estado="ok", **medida):
        self.itens[nome] = {"estado": estado, "achados": [], "medida": medida}
        self.ordem.append(nome)
        return self.itens[nome]

    def acha(self, nome, grav, texto, q=None, ate=None):
        """grav: 'reprova' ou 'aviso'. q e ate: quadros."""
        it = self.itens[nome]
        a = {"gravidade": grav, "texto": texto}
        if q is not None:
            a["quadro"] = int(q)
        if ate is not None:
            a["ate"] = int(ate)
        it["achados"].append(a)
        if grav == "reprova" or it["estado"] == "reprova":
            it["estado"] = "reprova"
        elif it["estado"] == "ok":
            it["estado"] = "aviso"

    def nao(self, nome, motivo):
        if nome not in self.itens:
            self.abre(nome)
        self.itens[nome]["estado"] = "nao_verificado"
        self.itens[nome]["motivo"] = motivo


# ------------------------------------------------------------------ formato
def formato(v, F):
    r = roda(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(v)], text=True)
    if r.returncode:
        print("ffprobe nao leu o arquivo: " + r.stderr[-300:], file=sys.stderr)
        sys.exit(3)
    d = json.loads(r.stdout)
    vs = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    au = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    if not vs:
        print("arquivo sem video", file=sys.stderr)
        sys.exit(3)
    def fr(x):
        a, b = x.split("/")
        return float(a) / float(b) if float(b) else 0.0
    fps, med = fr(vs["r_frame_rate"]), fr(vs["avg_frame_rate"])
    W, H, dur = vs["width"], vs["height"], float(d["format"]["duration"])
    F.abre("formato", largura=W, altura=H, fps=round(med, 3), duracao=round(dur, 2), codec=vs["codec_name"],
           pix_fmt=vs.get("pix_fmt"), cor=vs.get("color_space"), mbps=round(int(d["format"].get("bit_rate", 0)) / 1e6, 1))
    if min(W, H) < 1080:
        F.acha("formato", "reprova", f"menor que 1080 no lado curto: {W}x{H}")
    if abs(fps - med) > 0.02:
        F.acha("formato", "aviso", f"taxa variavel: {fps:.2f} x media {med:.2f}")
    if vs.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        F.acha("formato", "aviso", f"{vs.get('pix_fmt')} pode nao tocar em celular")
    if vs.get("color_space") != "bt709":
        F.acha("formato", "aviso", f"cor sem etiqueta bt709 ({vs.get('color_space')})")
    sar = vs.get("sample_aspect_ratio", "1:1")
    if sar not in ("1:1", "0:1"):
        F.acha("formato", "aviso", f"pixel nao quadrado ({sar})")
    if not au:
        F.acha("formato", "reprova", "arquivo sem audio")
    elif vs.get("duration") and au.get("duration") and abs(float(vs["duration"]) - float(au["duration"])) > 0.12:
        F.acha("formato", "aviso", f"video {float(vs['duration']):.2f} s e audio {float(au['duration']):.2f} s")
    return W, H, med or fps, float(vs.get("duration") or dur), bool(au)


# ------------------------------------------------------------------ passada 1: todos os quadros, pequenos
def passada(v, W, H, fios):
    w = 640 if W >= H else 360
    h = int(round(w * H / W / 2)) * 2
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", str(fios), "-i", str(v), "-map", "0:v:0", "-vf",
                          f"scale={w}:{h}:flags=area", "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "bgr24", "-"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE)
    T = 20
    gh, gw = h // T, w // T
    mini, nit, luz, d1, d2 = [], [], [], [], []
    while True:
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3:
            break
        f = np.frombuffer(b, np.uint8).reshape(h, w, 3)
        m = cv2.resize(f, (w // 4, h // 4), interpolation=cv2.INTER_AREA).astype(np.int16)
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        lap = np.abs(cv2.Laplacian(g, cv2.CV_16S, ksize=1)).astype(np.float32)
        nit.append(cv2.resize(lap[:gh * T, :gw * T], (gw, gh), interpolation=cv2.INTER_AREA).astype(np.float16))
        luz.append((float(g.mean()), float(g.std())))
        d1.append(float(np.abs(m - mini[-1]).mean()) if mini else 0.0)
        d2.append(float(np.abs(m - mini[-2]).mean()) if len(mini) > 1 else 0.0)
        mini.append(m)
        if len(mini) > 2:
            mini.pop(0)
    if p.wait():
        raise Incompleto(f"ffmpeg parou no quadro {len(d1)} (codigo {p.returncode})")
    return np.array(d1), np.array(d2), np.array(luz), np.array(nit), (gw, gh)


def cortes(d1):
    N, c = len(d1), []
    for i in range(1, N):
        viz = [d1[j] for j in (i - 2, i - 1, i + 1, i + 2) if 0 < j < N]
        if d1[i] > L["corte_min"] and d1[i] > L["corte_razao"] * (np.median(viz) + 0.5):
            if c and i - c[-1] < 2:
                continue
            c.append(i)
    return c


def quadros(d1, d2, luz, fps, F):
    N = len(d1)
    F.abre("quadro_solto")
    soltos = []
    for i in range(1, N - 1):
        m = min(d1[i], d1[i + 1])
        if m > L["solto_min"] and d2[i + 1] < L["solto_razao"] * m:
            soltos.append(i)
            F.acha("quadro_solto", "reprova", f"quadro diferente dos dois vizinhos ({d1[i]:.1f}/{d1[i+1]:.1f}, "
                   f"vizinhos entre si {d2[i+1]:.1f})", i)
    F.abre("quadro_repetido")
    i = 1
    while i < N:
        j = i
        while j < N and d1[j] < L["parado"]:
            j += 1
        if j - i >= L["parado_quadros"]:
            s = (j - i) / fps
            # cartela final parada de proposito nao reprova
            F.acha("quadro_repetido", "aviso" if j >= N - 2 or s > 1.2 else "reprova",
                   f"imagem congelada por {j - i} quadros ({s:.2f} s)", i, j - 1)
        i = max(j, i + 1)
    jan = int(round(fps))
    # repetido e relativo ao movimento em volta: a compressao nunca devolve dois quadros identicos
    volta = np.array([np.median(d1[max(1, k - 7):k + 8]) for k in range(N)])
    rep = d1 < np.maximum(L["parado"], 0.22 * volta)
    ult = -jan
    for a in range(1, max(2, N - jan), max(1, jan // 3)):
        r, d = rep[a:a + jan], d1[a:a + jan]
        corrida = max((len(x) for x in "".join("1" if q else "0" for q in r).split("0")), default=0)
        fr = float(r.mean())
        if L["picado_min"] <= fr <= L["picado_max"] and corrida < 3 and np.median(d[~r]) > 0.6 and a - ult >= jan:
            F.acha("quadro_repetido", "reprova", f"camera lenta picada: {fr*100:.0f}% de quadros repetidos", a, a + jan - 1)
            ult = a
    F.abre("preto_ou_branco")
    for nome, mask in (("preto", luz[:, 0] < L["preto"]), ("branco", luz[:, 0] > L["branco"])):
        i = 0
        while i < N:
            j = i
            while j < N and mask[j]:
                j += 1
            if j > i:
                ponta = i == 0 or j >= N
                F.acha("preto_ou_branco", "aviso" if ponta else "reprova",
                       f"{j - i} quadro(s) {nome}(s)" + (" na ponta" if ponta else " no meio do filme"), i, j - 1)
            i = max(j, i + 1)
    if luz[0, 0] < 25:
        F.acha("preto_ou_branco", "aviso", "o quadro 0 e escuro: ele vira a capa automatica", 0)
    return soltos


# ------------------------------------------------------------------ passada 2: quadros escolhidos, grandes
def escolhe(planos, fps, teto, legendas):
    """O meio de cada legenda; inicio, meio e fim de cada plano; um por segundo; o teto corta os do miolo primeiro."""
    fim = planos[-1][1]
    forte = {0} | {min(fim, int((q["inicio"] + q["fim"]) / 2 * fps)) for q in legendas or []}
    fraco = set()
    for a, b in planos:
        forte.add((a + b) // 2)
        if b - a > 0.5 * fps:
            fraco.update((min(a + 3, b), max(b - 3, a)))
        fraco.update(range(a + int(fps * 0.5), b, int(fps)))
    fraco = sorted(fraco - forte)
    sobra = max(0, teto - len(forte))
    if len(fraco) > sobra:
        fraco = [fraco[int(i)] for i in np.linspace(0, len(fraco) - 1, sobra)] if sobra else []
    return sorted(forte | set(fraco))


def grandes(v, ns, W, H, fios):
    w = 1280 if W >= H else 720
    h = int(round(w * H / W / 2)) * 2
    expr = "+".join(f"eq(n,{n})" for n in ns)
    filtro = f"select='{expr}',scale={w}:{h}:flags=area"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", str(fios), "-i", str(v), "-map", "0:v:0", "-vf", filtro,
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE)
    for k, n in enumerate(ns):
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3:
            p.wait()
            raise Incompleto(f"so li {k} de {len(ns)} quadros grandes (codigo {p.returncode})")
        yield n, np.frombuffer(b, np.uint8).reshape(h, w, 3)
    p.stdout.close()
    p.wait()


def quadro_em(v, n, W, H, fps, fios):
    """Um quadro so, com salto direto: mais barato que decodificar o filme de novo."""
    w = 1280 if W >= H else 720
    h = int(round(w * H / W / 2)) * 2
    b = roda(["ffmpeg", "-v", "error", "-threads", str(fios), "-ss", f"{max(0, (n - 0.4) / fps):.4f}", "-i", str(v), "-map", "0:v:0",
              "-frames:v", "1", "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]).stdout
    return np.frombuffer(b, np.uint8).reshape(h, w, 3) if len(b) == w * h * 3 else None


class Gente:
    """Recorte de pessoa (u2net_human_seg, se estiver na maquina). Rosto e mao saem de pele dentro do recorte:
    e aproximado, e a ficha diz isso."""
    def __init__(self, fios):
        self.s = None
        self.motivo = ""
        alvo = Path(os.environ.get("CONFERIR_PESSOA", Path.home() / ".u2net/u2net_human_seg.onnx"))
        try:
            import onnxruntime as ort
            if not alvo.is_file():
                raise FileNotFoundError(f"modelo de pessoa ausente ({alvo.name})")
            o = ort.SessionOptions()
            o.intra_op_num_threads = fios
            self.s = ort.InferenceSession(str(alvo), o, providers=["CPUExecutionProvider"])
            self.ent = self.s.get_inputs()[0].name
        except Exception as e:
            self.motivo = str(e)[:160]

    def mascara(self, f):
        h, w = f.shape[:2]
        x = cv2.resize(f, (320, 320), interpolation=cv2.INTER_AREA)[..., ::-1].astype(np.float32)
        x /= max(float(x.max()), 1.0)
        x = ((x - [.485, .456, .406]) / [.229, .224, .225]).transpose(2, 0, 1)[None].astype(np.float32)
        m = self.s.run(None, {self.ent: x})[0][0, 0]
        if m.max() < 0.35:                                 # nao normalizar quadro sem gente
            return np.zeros((h, w), bool)
        m = (m - m.min()) / (m.max() - m.min() + 1e-6)
        return cv2.resize(m, (w, h)) > 0.5

    def partes(self, f, M):
        """Devolve (rostos, maos): listas de (x, y, w, h, pele, area); o rosto leva no fim a mancha de pele inteira."""
        y = cv2.cvtColor(f, cv2.COLOR_BGR2YCrCb).astype(np.int16)
        nuc = cv2.erode(M.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        pele = (y[..., 1] > 136) & (y[..., 1] < 182) & (y[..., 2] > 78) & (y[..., 2] < 128) & (y[..., 0] > 45) & nuc
        if pele.sum() > 400:                               # roupa escura e quente nao e pele
            pele &= y[..., 0] > 0.50 * np.percentile(y[..., 0][pele], 92)
        pele = cv2.morphologyEx(pele.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        pele = cv2.morphologyEx(pele, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        H, W = M.shape
        rostos, maos = [], []
        np_, lab, st, _ = cv2.connectedComponentsWithStats(M.astype(np.uint8))
        ns, ls, ss, cs = cv2.connectedComponentsWithStats(pele)
        for p in range(1, np_):
            px, py, pw, ph, pa = st[p]
            if pa < 0.004 * W * H:
                continue
            meus = [k for k in range(1, ns) if ss[k][4] > 0.0006 * W * H and lab[int(cs[k][1]), int(cs[k][0])] == p]
            # cabecas: picos do contorno de cima (uma pessoa por pico)
            usados = set()
            for k in sorted(meus, key=lambda k: ss[k][1]):
                x, yy, w, h, a = ss[k]
                # rosto emendado em pescoco, braco ou camisa cor de pele: a largura vale so no alto da mancha
                lin = (ls[yy:yy + h, x:x + w] == k)
                wt = max(8, int(0.35 * w))
                for _ in range(3):
                    wt = max(8, int(lin[:wt].sum(axis=1).max()))
                cols = np.where(lin[:wt].any(axis=0))[0]
                x, w = x + int(cols[0]), int(cols[-1] - cols[0] + 1)
                topo = np.argmax(M[:, x:x + w].any(axis=1))
                alto = yy - topo < 0.55 * max(w, h) + 0.02 * H
                if alto and a > 0.0015 * W * H and 0.35 < w / max(h, 1) < 1.8 and not any(
                        abs(x + w / 2 - (r[0] + r[2] / 2)) < max(w, r[2]) * 0.6 for r in rostos):
                    hh = min(h, int(1.15 * w))             # o pescoco nao conta
                    oval = np.zeros(M.shape, np.uint8)
                    cv2.ellipse(oval, (int(x + w / 2), int(yy + hh / 2)), (int(w / 2), int(hh / 2)), 0, 0, 360, 1, -1)
                    pesc = np.zeros(M.shape, bool)         # pescoco por posicao: tatuagem e sombra nao tem cor de pele
                    pesc[yy:yy + int(1.45 * hh), x:x + w] = True
                    rostos.append((x, yy, w, hh, (ls == k) & (oval > 0), oval > 0,
                                   # fecha os furos: a propria letra em cima da pele abre um buraco na mancha
                                   (cv2.morphologyEx((ls == k).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((45, 45), np.uint8)) > 0) | (pesc & M)))
                    usados.add(k)
            for k in meus:
                if k not in usados:
                    x, yy, w, h, a = ss[k]
                    if yy > py + 0.18 * ph or not rostos:
                        m = ls == k
                        maos.append((x, yy, w, h, m, m))
        return rostos, maos


def linhas_de_texto(f):
    """Linhas de letra clara sobre fundo mais escuro. Devolve [(x, y, w, h, n_letras, mascara, recorte)]."""
    H, W = f.shape[:2]
    lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB)
    lum = lab[..., 0]
    k = max(15, int(min(H, W) * 0.030)) | 1
    th = cv2.morphologyEx(lum, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    b = ((th > 34) & (lum > 120)).astype(np.uint8)
    n, l, s, _ = cv2.connectedComponentsWithStats(b)
    hmin, hmax = 0.009 * min(H, W), 0.12 * min(H, W)
    c = [(int(s[i][0]), int(s[i][1]), int(s[i][2]), int(s[i][3]), i) for i in range(1, n)
         if hmin <= s[i][3] <= hmax and s[i][2] <= 3.2 * s[i][3] and s[i][4] > 0.14 * s[i][2] * s[i][3] and s[i][4] >= 10]
    if len(c) > 2500:
        return []
    c.sort()
    grupos = []
    for a in c:
        melhor = None
        for g in grupos:
            u, alt, base = g[0]
            gap = a[0] - (u[0] + u[2])
            if -0.5 * alt < gap < 1.1 * alt and abs(a[1] + a[3] - base) < 0.42 * alt and 0.35 < a[3] / alt < 2.6:
                if melhor is None or gap < melhor[0]:
                    melhor = (gap, g)
        if melhor:
            g = melhor[1]
            g.append(a)
            ult = g[-6:] if len(g) > 6 else g[1:]
            g[0] = (a, sum(q[3] for q in ult) / len(ult), sum(q[1] + q[3] for q in ult) / len(ult))
        else:
            grupos.append([(a, a[3], a[1] + a[3]), a])       # posicao 0: ultima letra, altura e base medias
    r = []
    for g in (g[1:] for g in grupos):
        if len(g) < 6:
            continue
        alt = np.median([q[3] for q in g])
        bases = np.array([q[1] + q[3] for q in g])
        x0, y0 = min(q[0] for q in g), min(q[1] for q in g)
        x1, y1 = max(q[0] + q[2] for q in g), max(q[1] + q[3] for q in g)
        if x1 - x0 < 4 * alt or (np.abs(bases - np.median(bases)) < 0.13 * alt + 1).mean() < 0.60:
            continue
        # so o recorte em volta da linha: varrer o quadro inteiro por linha custava metade do tempo
        rec = (slice(max(0, y0 - 12), y1 + 12), slice(max(0, x0 - 12), x1 + 12))
        m = np.isin(l[rec], [q[4] for q in g])
        if lum[rec][m].std() > 42:
            continue
        # lampada e ponto de luz em fila: todos redondos, cheios e do mesmo tamanho
        larg = np.array([q[2] for q in g], float)
        cheio = np.array([s[q[4]][4] / (q[2] * q[3]) for q in g])
        altu = np.array([q[3] for q in g], float)
        iguais = larg.std() / larg.mean() < 0.22 and altu.std() / altu.mean() < 0.13
        if np.median(cheio) > (0.62 if iguais else 0.80) or np.median(lum[rec][m]) < 132:
            continue
        r.append((x0, y0, x1 - x0, y1 - y0, len(g), m, rec))
    return r


def _rel(bgr):
    c = bgr.astype(np.float32) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.0722 * c[..., 0] + 0.7152 * c[..., 1] + 0.2126 * c[..., 2]


def contraste(f, m):
    """Contraste da letra contra o que esta colado nela, no quarto pior da linha."""
    anel = cv2.dilate(m.astype(np.uint8), np.ones((11, 11), np.uint8)) > 0
    perto = cv2.dilate(m.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    fundo = anel & ~perto
    xs = np.where(m.any(axis=0))[0]
    if not len(xs) or not fundo.any():
        return None
    R = _rel(f)
    v = []
    for a in np.array_split(np.arange(xs[0], xs[-1] + 1), 8):
        ma, fa = m[:, a], fundo[:, a]
        if ma.sum() > 15 and fa.sum() > 15:
            x, z = np.percentile(R[:, a][ma], 75), np.median(R[:, a][fa])
            v.append((max(x, z) + .05) / (min(x, z) + .05))
    return float(np.percentile(v, 25)) if v else None


def nitidez(f, r):
    """Nitidez do rosto com o tamanho igualado, para comparar perto com longe."""
    x, y, w, h = r[:4]
    c = cv2.cvtColor(f[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
    c = cv2.resize(c, (96, max(8, int(96 * h / w))), interpolation=cv2.INTER_AREA).astype(np.float32)
    return float(np.abs(cv2.Laplacian(c, cv2.CV_32F)).mean() / (c.std() + 4))


def halo(f, M):
    """Fracao do contorno com um anel mais claro ou mais quente que o de dentro E o de fora."""
    lab = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2LAB), (3, 3), 0).astype(np.float32)
    H, W = M.shape
    D = cv2.distanceTransform(M.astype(np.uint8), cv2.DIST_L2, 5) - cv2.distanceTransform((~M).astype(np.uint8), cv2.DIST_L2, 5)
    gx, gy = cv2.Sobel(D, cv2.CV_32F, 1, 0, ksize=5), cv2.Sobel(D, cv2.CV_32F, 0, 1, ksize=5)
    cs, _ = cv2.findContours(M.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = [p[0] for c in cs if len(c) > 200 for p in c[::4] if 25 < p[0][0] < W - 25 and 25 < p[0][1] < H - 25]
    if len(pts) < 60:
        return None
    P = np.array(pts)
    nx, ny = gx[P[:, 1], P[:, 0]], gy[P[:, 1], P[:, 0]]
    q = np.hypot(nx, ny) + 1e-6
    nx, ny = nx / q, ny / q                                  # aponta para dentro
    t = np.arange(-20, 21)
    X = np.clip(P[:, 0, None] + nx[:, None] * t, 0, W - 1).astype(np.float32)
    Y = np.clip(P[:, 1, None] + ny[:, None] * t, 0, H - 1).astype(np.float32)
    pf = cv2.remap(lab, X, Y, cv2.INTER_LINEAR)               # pontos x 41 x 3
    def forca(ch):
        s = pf[..., ch]
        return s[:, 9:32].max(1) - np.maximum(np.median(s[:, :6], 1), np.median(s[:, -6:], 1))
    quente, claro = forca(2), forca(0)
    ok = (quente > L["halo_forca"] * 0.7) | (claro > L["halo_forca"] * 2)
    return float(ok.mean()), float(np.median(quente)), float(np.median(claro))


# ------------------------------------------------------------------ som
def som(v, F, tem):
    if not tem:
        F.nao("som", "arquivo sem audio")
        return None
    r = roda(["ffmpeg", "-hide_banner", "-nostats", "-i", str(v), "-map", "0:a:0", "-af",
              f"ebur128=peak=true,silencedetect=n={L['buraco_db']}dB:d={L['buraco_s']}", "-f", "null", "-"], text=True)
    if r.returncode:
        raise Incompleto(f"ffmpeg nao leu o som ate o fim (codigo {r.returncode})")
    fim = r.stderr.split("Summary:")[-1]
    def pega(rx, t):
        m = re.search(rx, t)
        return float(m.group(1)) if m else None
    I, TP, LRA = pega(r"I:\s+(-?[\d.]+) LUFS", fim), pega(r"Peak:\s+(-?[\d.]+) dBFS", fim), pega(r"LRA:\s+(-?[\d.]+)", fim)
    F.itens["som"]["medida"].update(lufs=I, pico_dbtp=TP, lra=LRA)
    if I is None:
        F.nao("som", "ffmpeg nao devolveu o loudness")
    elif not L["lufs"][0] <= I <= L["lufs"][1]:
        F.acha("som", "reprova", f"loudness {I} LUFS (esperado entre {L['lufs'][0]} e {L['lufs'][1]})")
    if TP is not None and TP > L["pico"]:
        F.acha("som", "reprova", f"pico {TP} dBTP (limite {L['pico']})")
    p = roda(["ffmpeg", "-v", "error", "-i", str(v), "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])
    if p.returncode:
        raise Incompleto(f"ffmpeg nao extraiu o som (codigo {p.returncode})")
    a = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    dur = len(a) / 16000
    ini = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    fins = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)] + [dur]
    for x, y in zip(ini, fins):
        if x > 0.2 and y < dur - 0.2:
            F.acha("som", "reprova", f"buraco de som de {y - x:.2f} s em {x:.2f} s")
    # estalo: salto de amostra muito maior que a vizinhanca
    d = np.abs(np.diff(a))
    if len(d) > 16000:
        loc = np.sqrt(cv2.blur((d ** 2).reshape(-1, 1), (1, 801)).ravel()) + 1e-4
        e = np.where((d > 0.30) & (d > 14 * loc))[0]
        vistos = []
        for i in e:
            if not vistos or i - vistos[-1] > 1600:
                vistos.append(int(i))
        for i in vistos[:8]:
            F.acha("som", "aviso", f"possivel estalo em {i / 16000:.2f} s")
    return a


def fala(a, falas, legendas, F, fios, pular):
    if pular or a is None:
        for n in ("fala_esquecida", "transcricao_x_legenda", "nivel_da_fala"):
            F.nao(n, "transcricao desligada" if pular else "sem audio")
        return None
    try:
        from faster_whisper import WhisperModel
        m = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=fios, local_files_only=True)
        segs, _ = m.transcribe(a, language="pt", word_timestamps=True, beam_size=2, vad_filter=True,
                               condition_on_previous_text=False)
        W = [(w.word.strip(), w.start, w.end, w.probability) for s in segs for w in s.words]
    except Exception as e:
        for n in ("fala_esquecida", "transcricao_x_legenda", "nivel_da_fala"):
            F.nao(n, "faster-whisper ou modelo small ausente: " + str(e)[:120])
        return None
    F.itens["fala_esquecida"]["medida"]["palavras_ouvidas"] = len(W)
    toks = [(t, w[1], w[2]) for w in W for t in sem_acento(w[0])]
    so = [t[0] for t in toks]

    def cobre(texto, ini=None, fim=None, folga=1.0):
        alvo = sem_acento(texto)
        if ini is None:
            jan = so
        else:
            jan = [t[0] for t in toks if t[2] > ini - folga and t[1] < fim + folga]
        if not alvo:
            return 1.0
        sm = difflib.SequenceMatcher(None, alvo, jan, autojunk=False)
        certo = sum(b.size for b in sm.get_matching_blocks())
        # palavra parecida vale: o modelo pequeno erra nome proprio e sotaque
        ja = {i for b in sm.get_matching_blocks() for i in range(b.a, b.a + b.size)}
        certo += sum(0.8 for i, w in enumerate(alvo) if i not in ja and len(w) > 3
                     and difflib.get_close_matches(w, jan, 1, 0.72))
        return min(1.0, certo / len(alvo))

    if falas is None:
        F.nao("fala_esquecida", "sem roteiro de falas (--falas)")
    else:
        for q in falas:
            c = cobre(q["texto"], q.get("inicio"), q.get("fim"))
            if c < L["fala_cobertura"]:
                F.acha("fala_esquecida", "reprova" if c < 0.45 else "aviso",
                       f"{q.get('quem', '?')}: ouvi {c*100:.0f}% de \"{q['texto'][:70]}\"",
                       *( [q["inicio"] * F.fps] if q.get("inicio") is not None else []))
    if legendas is None:
        F.nao("transcricao_x_legenda", "sem legendas (--legendas)")
    else:
        for q in legendas:
            if q.get("fala") is False:
                continue
            c = cobre(q["texto"], q["inicio"], q["fim"], 0.45)
            if c < L["legenda_igual"]:
                F.acha("transcricao_x_legenda", "reprova" if c < 0.4 else "aviso",
                       f"legenda \"{q['texto'][:60]}\" bate {c*100:.0f}% com o que se ouve", q["inicio"] * F.fps)
    # nivel por frase ouvida (com musica junto e aproximado)
    frases, at = [], []
    for w in W:
        if at and w[1] - at[-1][2] > 0.45:
            frases.append(at)
            at = []
        at.append(w)
    if at:
        frases.append(at)
    nv = []
    for f in frases:
        x = a[int(f[0][1] * 16000):int(f[-1][2] * 16000)]
        if len(x) > 6400 and len(f) >= 3:
            q = np.sqrt((x[:len(x) // 800 * 800].reshape(-1, 800) ** 2).mean(1))
            nv.append((f[0][1], 20 * np.log10(np.percentile(q, 75) + 1e-6), " ".join(w[0] for w in f)[:40]))
    F.itens["nivel_da_fala"]["medida"]["frases"] = len(nv)
    for p, q in zip(nv, nv[1:]):
        if abs(q[1] - p[1]) > L["fala_salto_db"]:
            F.acha("nivel_da_fala", "aviso", f"salto de {q[1]-p[1]:+.1f} dB entre \"{p[2]}\" e \"{q[2]}\"", q[0] * F.fps)
    if len(nv) < 2:
        F.nao("nivel_da_fala", "menos de duas frases para comparar")
    return W


# ------------------------------------------------------------------ imagem
def imagem(v, W, H, fps, planos, nit, grade, legendas, F, fios, teto):
    nomes = ("legenda_margem", "legenda_contraste", "legenda_sobre_gente", "legenda_visivel", "plano_curto_com_texto",
             "cor_da_pele", "rosto_borrado", "rosto_sem_foco", "halo_de_recorte", "qr_code")
    for n in nomes:
        F.abre(n)
    ns = escolhe(planos, fps, teto, legendas)
    g = Gente(fios)
    if g.s is None:
        for n in ("legenda_sobre_gente", "cor_da_pele", "rosto_borrado", "rosto_sem_foco", "halo_de_recorte"):
            F.nao(n, g.motivo)
    plano_de = np.zeros(planos[-1][1] + 1, int)
    for i, (a, b) in enumerate(planos):
        plano_de[a:b + 1] = i
    qr = cv2.QRCodeDetector()
    vistos, mini, maos_q, caixas, contr, marg = [], {}, [], {}, {}, []
    ja = set()

    def uma(nome, chave, *r, **k):                           # um achado por plano e tipo, nao um por quadro
        if (nome, chave) not in ja:
            ja.add((nome, chave))
            F.acha(nome, *r, **k)

    for n, f in grandes(v, ns, W, H, fios):
        h, w = f.shape[:2]
        pl = int(plano_de[n])
        mini[n] = cv2.resize(f, (480, int(480 * h / w)), interpolation=cv2.INTER_AREA)
        M, rostos, maos = None, [], []
        if g.s is not None:
            M = g.mascara(f)
            if M.any():
                rostos, maos = g.partes(f, M)
        t = n / fps
        lg = [q for q in (legendas or []) if q["inicio"] + 0.25 <= t <= q["fim"] - 0.2]
        linhas = [(q, contraste(f[q[6]], q[5])) for q in linhas_de_texto(f)]
        linhas = [(q, c) for q, c in linhas if c is not None and c >= 1.4]   # menos que isso nao e letra clara
        if lg and sum(q[4] for q, _ in linhas) < 0.2 * sum(len("".join(sem_acento(q["texto"]))) for q in lg):
            uma("legenda_visivel", lg[0]["texto"], "aviso",
                f"nao encontrei a legenda \"{lg[0]['texto'][:50]}\": apagada, escondida ou fora do quadro", n)
        caixas[n] = [(x, y, lw, lh, nl) for (x, y, lw, lh, nl, _, _), _ in linhas]
        for (x, y, lw, lh, nl, m, rec), c in linhas:
            if nl < 9 or lh < 0.018 * min(h, w) or y + lh / 2 < 0.45 * h:
                continue                                     # texto miudo ou no alto costuma ser da cena
            contr.setdefault((pl, round(y / (0.06 * h))), []).append((c, n, (x, y, lw, lh)))
            fx, fy = min(x, w - x - lw) / w, min(y, h - y - lh) / h
            if (0.001 < fx < L["margem"] * 0.97) or (0.001 < fy < L["margem"] * 0.97):
                marg.append((min(fx * W if fx < L["margem"] else 1e9, fy * H if fy < L["margem"] else 1e9), n))
            if M is not None:
                tot = max(m.sum(), 1)
                for quem, lista, lim in (("rosto", rostos, L["letra_em_rosto"]), ("mao, pescoco ou braco", maos + [(0, 0, 0, 0, None, r[6]) for r in rostos], L["letra_em_pele"])):
                    fr = max([(m & cv2.dilate(r[5][rec].astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)).sum() / tot
                              for r in lista], default=0)
                    if fr > lim:
                        uma("legenda_sobre_gente", (pl, quem), "reprova" if quem == "rosto" and fr > 0.3 else "aviso",
                            f"{fr*100:.0f}% das letras em cima de {quem}", n)
        ok, _ = qr.detect(f)
        if ok:
            try:
                txt, _, _ = qr.detectAndDecode(f)
            except cv2.error:
                txt = ""
            if txt:
                uma("qr_code", pl, "reprova", "QR code legivel: confira para onde ele leva e se pode aparecer", n)
        info = dict(n=n, pl=pl, rostos=[], maos=len(maos), halo=None)
        if M is not None and M.any():
            lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB).astype(np.float32)
            for (rx, ry, rw, rh, rm, _, _) in rostos:
                if rm.sum() > 400:
                    c = np.median(lab[rm], axis=0)
                    info["rostos"].append(dict(nit=nitidez(f, (rx, ry, rw, rh)), cx=(rx + rw / 2) / w, cy=(ry + rh / 2) / h, w=rw / w, h=rh / h,
                                               lab=[c[0] * 100 / 255, c[1] - 128, c[2] - 128]))
            if M.mean() > 0.02:
                info["halo"] = halo(f, M)
        if maos or n == 0:
            maos_q.append((n, mini[n], [(x / w, y / h, a / w, b / h) for x, y, a, b, _, _ in maos]))
        vistos.append(info)

    # a letra que aparece e some apaga no comeco e no fim: vale o melhor quadro da linha
    for (pl, _), q in sorted(contr.items()):
        c, n, cx = max(q)
        if c < L["contraste"]:
            # legenda fica parada na tela; luz, andaime e tela filmada andam ou somem poucos quadros depois
            a, b = planos[pl]
            parada = False
            for z in {max(a, n - 6), min(b, n + 6)} - {n}:
                f = quadro_em(v, z, W, H, fps, fios)
                for l in linhas_de_texto(f) if f is not None else []:
                    if abs(l[1] - cx[1]) < 5 and abs(l[1] + l[3] - cx[1] - cx[3]) < 8 and abs(l[0] - cx[0]) < 0.25 * cx[2]:
                        parada = True
                        c = max(c, contraste(f[l[6]], l[5]) or 0)
            if not parada or c >= L["contraste"]:
                continue
            # so reprova com a lista de legendas dizendo que ali tem texto: grade e luz da cena enganam o detector
            certa = any(q["inicio"] <= n / fps <= q["fim"] for q in legendas or [])
            F.acha("legenda_contraste", "reprova" if c < 3 and certa else "aviso", f"contraste {c:.1f}:1 no pior trecho da linha", n)
    if marg:
        px, n = min(marg)
        ps = sorted({int(plano_de[q]) + 1 for _, q in marg})
        F.acha("legenda_margem", "aviso", f"texto perto da borda em {len(ps)} plano(s); pior {px:.0f} px (minimo "
               f"{L['margem']*W:.0f} dos lados, {L['margem']*H:.0f} em cima e embaixo). Planos: {', '.join(map(str, ps[:20]))}", n)
    # plano curto com texto que so existe nele (legenda que atravessa o corte nao conta)
    ordem = sorted(caixas)
    for i, (a, b) in enumerate(planos):
        s = (b - a + 1) / fps
        meus = [n for n in ordem if a <= n <= b]
        if s >= L["plano_texto_s"] or not meus:
            continue
        fora = [c for n in ([q for q in ordem if q < a][-2:] + [q for q in ordem if q > b][:2]) for c in caixas[n]]
        so_aqui = lambda c: not any(abs(c[1] - d[1]) < 8 and abs((c[0] + c[2] / 2) - (d[0] + d[2] / 2)) < 40 for d in fora)
        letras = max(sum(c[4] for c in caixas[n] if so_aqui(c)) for n in meus)
        if letras >= 12:
            F.acha("plano_curto_com_texto", "reprova" if s < 0.4 else "aviso", f"{letras} letras num plano de {s:.2f} s", a, b)
    for q in legendas or []:
        s, k = q["fim"] - q["inicio"], len(q["texto"])
        if s < 0.5 or k / max(s, .01) > 27:
            F.acha("plano_curto_com_texto", "aviso", f"legenda \"{q['texto'][:40]}\" dura {s:.2f} s ({k/max(s,.01):.0f} letras/s)",
                   q["inicio"] * fps)
    if g.s is None:
        return vistos, mini, maos_q

    F.itens["cor_da_pele"]["medida"]["nota"] = "sem reconhecimento de pessoa: entre planos, pode ser outra pessoa"
    for p, q in zip(vistos, vistos[1:]):
        mesmo = p["pl"] == q["pl"]
        for r in q["rostos"]:
            par = [s for s in p["rostos"] if abs(s["cx"] - r["cx"]) < 0.10 and abs(s["cy"] - r["cy"]) < 0.14
                   and 0.7 < s["w"] / r["w"] < 1.4] if mesmo else p["rostos"][:1] if len(p["rostos"]) == len(q["rostos"]) == 1 else []
            for s in par[:1]:
                dE = float(np.linalg.norm(np.array(s["lab"]) - np.array(r["lab"])))
                if dE > (L["pele_dE_plano"] if mesmo else L["pele_dE_corte"]):
                    uma("cor_da_pele", (p["pl"], q["pl"]), "aviso", f"pele muda {dE:.0f} (dE) "
                        + ("dentro do mesmo plano" if mesmo else f"no corte, desde o quadro {p['n']}"), q["n"])
    # rosto borrado: nitidez dos ladrilhos do rosto contra o resto do mesmo plano
    gw, gh = grade
    cand = []
    for i, (a, b) in enumerate(planos):
        am = [x for x in vistos if x["pl"] == i and x["rostos"]]
        if not am or b - a < 5:
            continue
        serie = np.zeros(b - a + 1)
        for k in range(a, b + 1):
            x = min(am, key=lambda z: abs(z["n"] - k))
            r = max(x["rostos"], key=lambda z: z["w"])
            x0, x1 = int((r["cx"] - r["w"] / 2) * gw), int(np.ceil((r["cx"] + r["w"] / 2) * gw))
            y0, y1 = int((r["cy"] - r["h"] / 2) * gh), int(np.ceil((r["cy"] + r["h"] / 2) * gh))
            bl = nit[k, max(0, y0):max(y1, y0 + 1), max(0, x0):max(x1, x0 + 1)]
            serie[k - a] = float(bl.mean()) if bl.size else 0
        ref = np.percentile(serie, 75)
        if ref < 0.8:
            continue
        ruim = serie < L["borrado"] * ref
        k = 0
        while k < len(ruim):
            j = k
            while j < len(ruim) and ruim[j]:
                j += 1
            if j - k >= L["borrado_quadros"]:
                cand.append((a + k, a + j - 1, a + k + int(np.argmin(serie[k:j])), am))
            k = max(j, k + 1)
    # o ladrilho so suspeita (o rosto pode ter saido dali): olha o quadro suspeito e mede o rosto de verdade
    ver = {n: f for n, f in ((q[2], quadro_em(v, q[2], W, H, fps, fios)) for q in cand) if f is not None}
    F.itens["rosto_borrado"]["medida"]["suspeitas"] = len(cand)
    for a, b, n, am in cand:
        if n not in ver:
            continue
        M = g.mascara(ver[n])
        rs = g.partes(ver[n], M)[0] if M.any() else []
        rs = [(r, nitidez(ver[n], r)) for r in rs if r[2] > 0.045 * ver[n].shape[1]]
        ref = max(r["nit"] for z in am for r in z["rostos"])
        if not rs:                                           # borrao forte apaga ate o rosto para o detector
            F.acha("rosto_borrado", "aviso", f"por {b-a+1} quadros o rosto do plano some ou vira borrao: olhe", n, b)
            mini[n] = cv2.resize(ver[n], (480, int(480 * H / W)), interpolation=cv2.INTER_AREA)
        elif ref > 0:
            fr = max(q for _, q in rs) / ref
            if fr < 0.5:
                F.acha("rosto_borrado", "reprova" if b - a > 4 else "aviso",
                       f"rosto borrado por uns {b-a+1} quadros ({fr*100:.0f}% da nitidez do melhor quadro do plano)", n, b)
                mini[n] = cv2.resize(ver[n], (480, int(480 * H / W)), interpolation=cv2.INTER_AREA)
    # plano inteiro com o rosto mole: compara o melhor rosto do plano com o normal do filme
    melhor = {}
    for x in vistos:
        for r in x["rostos"]:
            if r["w"] > 0.07:
                melhor[x["pl"]] = max(melhor.get(x["pl"], (0, 0)), (r["nit"], x["n"]))
    if len(melhor) >= 4:
        meio = float(np.median([q for q, _ in melhor.values()]))
        for q, n in melhor.values():
            if q < L["sem_foco"] * meio:
                F.acha("rosto_sem_foco", "aviso", f"o melhor rosto do plano tem {q/meio*100:.0f}% da nitidez normal do filme", n)
    else:
        F.nao("rosto_sem_foco", "menos de quatro planos com rosto grande para comparar")
    por = {}
    for x in vistos:
        if x["halo"]:
            por.setdefault(x["pl"], []).append((x["halo"][0], x["n"], x["halo"]))
    for pl, hs in por.items():
        m = float(np.median([q[0] for q in hs]))
        F.itens["halo_de_recorte"]["medida"][f"plano {pl+1} (q{planos[pl][0]})"] = [round(float(np.median([q[2][k] for q in hs])), 2) for k in range(3)]
        calor = float(np.median([q[2][1] for q in hs]))
        if m > L["halo_fracao"] or calor > L["halo_quente"]:
            pior = max(hs)
            F.acha("halo_de_recorte", "aviso", f"cara de recorte: anel claro ou quente em {m*100:.0f}% do contorno (calor {calor:.1f})", pior[1])
    return vistos, mini, maos_q


# ------------------------------------------------------------------ folhas e ficha
def folha(itens, arq, col=5):
    if not itens:
        return None
    w = 480
    h = max(i[1].shape[0] for i in itens)
    lin = []
    for k in range(0, len(itens), col):
        fx = []
        for rot, im, cxs in itens[k:k + col]:
            t = np.zeros((h + 26, w, 3), np.uint8)
            t[26:26 + im.shape[0]] = im
            for (x, y, a, b) in cxs:
                cv2.rectangle(t, (int(x * w), 26 + int(y * im.shape[0])), (int((x + a) * w), 26 + int((y + b) * im.shape[0])), (80, 220, 255), 1)
            cv2.putText(t, rot, (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
            fx.append(t)
        fx += [np.zeros_like(fx[0])] * (col - len(fx))
        lin.append(np.hstack(fx))
    cv2.imwrite(str(arq), np.vstack(lin), [cv2.IMWRITE_JPEG_QUALITY, 84])
    return arq.name


def pagina(d, arq):
    e = html.escape
    cor = {"ok": "#2b7a3d", "aviso": "#9a6700", "reprova": "#b42318", "nao_verificado": "#555"}
    o = [f"<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width'>"
         f"<title>Ficha de conferencia</title><style>body{{font:16px/1.45 system-ui;max-width:1100px;margin:24px auto;padding:0 16px}}"
         f"img{{max-width:100%}}h2{{margin:22px 0 4px;font-size:18px}}li{{margin:2px 0}}</style>"
         f"<h1>{e(d['resultado'])}</h1><p>{e(d['arquivo'])}<br>sha256 {d['sha256'][:16]}… · {d['segundos_de_conferencia']} s de conferencia</p>"]
    for n, it in d["maquina"].items():
        o.append(f"<h2 style='color:{cor[it['estado']]}'>{e(n.replace('_', ' '))}: {e(it['estado'].replace('_', ' '))}</h2>")
        if it.get("motivo"):
            o.append(f"<p>{e(it['motivo'])}</p>")
        if it["achados"]:
            o.append("<ul>" + "".join(f"<li>{'quadro ' + str(a['quadro']) + (' a ' + str(a['ate']) if 'ate' in a else '') + ': ' if 'quadro' in a else ''}"
                                      f"{e(a['texto'])} ({a['gravidade']})</li>" for a in it["achados"]) + "</ul>")
    o.append("<h1>Olho humano ou agente</h1><ul>" + "".join(
        f"<li><b>{e(k.replace('_', ' '))}</b>: {e(x['estado'])}. {e(x['o_que'])}</li>" for k, x in d["olho"].items()) + "</ul>")
    o += [f"<h2>{e(x)}</h2><img src='{e(x)}' alt=''>" for x in d["folhas"]]
    arq.write_text("".join(o), encoding="utf-8")


def repetidas(legendas, F):
    """A mesma palavra forte em legendas vizinhas: soa repetido e le repetido."""
    F.abre("palavra_repetida")
    if legendas is None:
        F.nao("palavra_repetida", "sem legendas (--legendas)")
        return
    for p, q in zip(legendas, legendas[1:]):
        if q["inicio"] - p["fim"] < 1.0:
            for w in sorted({w for w in sem_acento(p["texto"]) if len(w) > 4} & set(sem_acento(q["texto"]))):
                F.acha("palavra_repetida", "aviso", f"\"{w}\" em duas legendas seguidas", q["inicio"] * F.fps)


def le_lista(p, quem):
    d = json.loads(Path(p).read_text(encoding="utf-8"))
    if not isinstance(d, list) or not all(isinstance(x, dict) and isinstance(x.get("texto"), str) for x in d):
        print(f"{quem}: esperado uma lista de objetos com 'texto'", file=sys.stderr)
        sys.exit(3)
    if quem == "legendas" and not all("inicio" in x and "fim" in x for x in d):
        print("legendas: cada item precisa de inicio e fim em segundos", file=sys.stderr)
        sys.exit(3)
    return d


def main():
    ap = argparse.ArgumentParser(description="Portao de conferencia de video")
    ap.add_argument("video", type=Path)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--legendas")
    ap.add_argument("--falas")
    ap.add_argument("--revisao")
    ap.add_argument("--sem-fala", action="store_true", help="pula a transcricao (fica nao verificado)")
    ap.add_argument("--fios", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--quadros", type=int, default=110, help="teto de quadros olhados em tamanho grande")
    o = ap.parse_args()
    t0 = time.time()
    if not o.video.is_file():
        print("video nao encontrado", file=sys.stderr)
        return 3
    saida = o.saida.resolve()
    if any((p / ".git").exists() for p in (saida, *saida.parents)):
        print("a saida tem quadros e falas do video: escolha uma pasta fora do repositorio", file=sys.stderr)
        return 3
    saida.mkdir(parents=True, exist_ok=True)
    for velha in ("ficha.json", "ficha.html"):               # ficha de rodada antiga nao pode sobrar
        (saida / velha).unlink(missing_ok=True)
    legendas = le_lista(o.legendas, "legendas") if o.legendas else None
    falas = le_lista(o.falas, "falas") if o.falas else None
    cv2.setNumThreads(max(1, o.fios // 2))
    F = Ficha()
    W, H, fps, durv, tem = formato(o.video, F)
    F.fps = fps
    for n in ("som", "fala_esquecida", "transcricao_x_legenda", "nivel_da_fala"):
        F.abre(n)
    def ouvir():
        try:
            fala(som(o.video, F, tem), falas, legendas, F, max(1, o.fios // 2), o.sem_fala)
        except Exception as e:                               # erro no som nunca vira aprovacao
            for n in ("som", "fala_esquecida", "transcricao_x_legenda", "nivel_da_fala"):
                F.nao(n, "a conferencia de som falhou: " + str(e)[:120])
    fio = threading.Thread(target=ouvir)
    fio.start()
    d1, d2, luz, nit, grade = passada(o.video, W, H, o.fios)
    F.itens["formato"]["medida"]["quadros_lidos"] = len(d1)
    if abs(len(d1) - durv * fps) > max(3, 0.01 * durv * fps):
        raise Incompleto(f"li {len(d1)} quadros e o arquivo promete {durv * fps:.0f}")
    t1 = time.time()
    soltos = quadros(d1, d2, luz, fps, F)
    cs = [c for c in cortes(d1) if c not in soltos and c - 1 not in soltos]
    planos = [(a, b - 1) for a, b in zip([0] + cs, cs + [len(d1)])]
    for a, b in planos:
        if 1 <= b - a + 1 < 0.22 * fps and len(planos) > 1:
            F.itens["quadro_solto"]["medida"].setdefault("planos_relampago", []).append([a, b])
            F.acha("quadro_solto", "aviso", f"plano de {b-a+1} quadros: o olho nao le", a, b)
    vistos, mini, maos_q = imagem(o.video, W, H, fps, planos, nit, grade, legendas, F, o.fios, o.quadros)
    repetidas(legendas, F)
    t2 = time.time()
    fio.join()
    t3 = time.time()

    folhas = []
    meio = {}
    for x in vistos:
        a_, b_ = planos[x["pl"]]
        if x["pl"] not in meio or abs(x["n"] - (a_ + b_) / 2) < abs(meio[x["pl"]] - (a_ + b_) / 2):
            meio[x["pl"]] = x["n"]
    folhas.append(folha([(f"{n}  plano {p+1}  {(planos[p][1]-planos[p][0]+1)/fps:.1f}s", mini[n], []) for p, n in sorted(meio.items())],
                        saida / "folha-planos.jpg"))
    for k in range(0, len(maos_q), 40):
        folhas.append(folha([(f"{n}" + ("  CAPA" if n == 0 else ""), im, cx) for n, im, cx in maos_q[k:k + 40]],
                            saida / f"folha-maos-{k // 40 + 1}.jpg"))
    av, usados = [], set()
    for nome in F.ordem:
        for z in F.itens[nome]["achados"]:
            if "quadro" in z and mini:
                n = min(mini, key=lambda q: abs(q - z["quadro"]))
                if (n, nome) not in usados and len(av) < 60:
                    usados.add((n, nome))
                    av.append((f"{z['quadro']} {nome}"[:44], mini[n], []))
    folhas.append(folha(av, saida / "folha-avisos.jpg"))
    folhas = [x for x in folhas if x]

    sha = hashlib.sha256()
    with open(o.video, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            sha.update(b)
    sha = sha.hexdigest()
    rev = json.loads(Path(o.revisao).read_text(encoding="utf-8")) if o.revisao else {}
    vale = rev.get("sha256") == sha                          # revisao de outro arquivo nao serve
    olho = {}
    for k, q in HUMANOS.items():
        r = (rev.get("itens") or {}).get(k) if vale else None
        est = "pendente"
        if isinstance(r, dict) and r.get("quem") and r.get("ok") in (True, False):
            est = "ok" if r["ok"] else "reprova"
        olho[k] = {"estado": est, "o_que": q, **({"quem": r["quem"], "nota": r.get("nota", "")} if est != "pendente" else {})}
    est = [i["estado"] for i in F.itens.values()]
    eo = [x["estado"] for x in olho.values()]
    res = ("NAO PASSOU" if "reprova" in est + eo else "PENDENTE" if "nao_verificado" in est or "pendente" in eo else "PASSOU")
    d = {"resultado": res, "arquivo": o.video.name, "sha256": sha, "quadros": len(d1), "cortes": cs,
         "segundos_de_conferencia": round(time.time() - t0, 1),
         "tempos": {"todos_os_quadros": round(t1 - t0, 1), "imagem": round(t2 - t1, 1), "espera_do_som": round(t3 - t2, 1)},
         "quadros_olhados": len(vistos), "maquina": {n: F.itens[n] for n in F.ordem}, "olho": olho, "folhas": folhas}
    if o.revisao and not vale:
        d["aviso_revisao"] = "a revisao e de outro arquivo (sha256 diferente) e foi ignorada"
    (saida / "ficha.json").write_text(json.dumps(d, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    pagina(d, saida / "ficha.html")
    print(f"{res}  {o.video.name}  ({d['segundos_de_conferencia']} s)")
    for n in F.ordem:
        it = F.itens[n]
        print(f"  {it['estado']:15} {n}" + (f"  [{len(it['achados'])}]" if it["achados"] else "")
              + (f"  ({it['motivo']})" if it.get("motivo") else ""))
    print(f"  olho: {eo.count('ok')} ok, {eo.count('reprova')} reprova, {eo.count('pendente')} pendente")
    print(f"  {saida / 'ficha.html'}")
    return {"PASSOU": 0, "NAO PASSOU": 1, "PENDENTE": 2}[res]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Incompleto as e:
        print(f"CONFERENCIA INTERROMPIDA, sem ficha: {e}. Rode de novo.", file=sys.stderr)
        sys.exit(3)
