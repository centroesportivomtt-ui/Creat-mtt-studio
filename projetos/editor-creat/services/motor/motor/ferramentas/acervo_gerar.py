"""Gerador do acervo visual da onda 5 (16/12/2026): filtros de cor (.cube), texturas e estilos de legenda, feitos por código.

Por quê (decisão do dono de 15/12: «preciso de um banco de dados bem grande pra tudo: músicas, filtros, texturas, legendas,
b-rolls»; releitura do editor, onda 5: «dois filmes de nichos diferentes não dividem cor nem legenda»): a biblioteca do ar só
tinha trilhas. Este gerador faz, de graça e sem licença de terceiros (licença `propria`), o primeiro lote dos outros tipos:

- 12 filtros de cor .cube 33³ (cinema quente, cinema frio, teal-laranja suave, P&B contrastado, filme desbotado, noturno,
  verão vivo, matte pastel, sépia memória, neon urbano, bleach bypass, hora dourada), cada um função pura de RGB;
- 10 texturas 1080x1920 em PNG (grão fino, médio e grosso, poeira, arranhado, dois vazamentos de luz, bokeh, dois papéis)
  e 2 em vídeo de 2 s (grão vivo e poeira viva), com semente fixa: o mesmo comando gera os mesmos bytes;
- os estilos de legenda que moram no kit (`packages/kit/estilos/legendas/*.json`, dados do kit).

Tudo sai num pacote no formato que `acervo_enviar` sobe pelo site (zip com `indice.json`, sha256 e licença por item) e que
`biblioteca.registrar_pacote` registra com tipo e etiquetas. Este script NÃO sobe nada ao ar.

    python -m motor.ferramentas.acervo_gerar --saida /tmp/claude-0/acervo-onda5            # gera, confere e zipa
    python -m motor.ferramentas.acervo_gerar --saida /tmp/x --so luts,legendas --tamanho 17  # parte, LUT menor (teste)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import zipfile

import numpy as np

W, H = 1080, 1920
LIC = {"tipo": "propria", "fonte": "creat.MTT (gerado por código: motor/ferramentas/acervo_gerar.py)", "uso_comercial": True}
DATA = "2026-12-16"


# ================================================================ filtros de cor (.cube)
def _lum(x: np.ndarray) -> np.ndarray:
    return 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]


def _sat(x: np.ndarray, s: float) -> np.ndarray:
    l = _lum(x)[..., None]
    return l + (x - l) * s


def _curva_s(x: np.ndarray, a: float) -> np.ndarray:
    """a > 0 aumenta o contraste (S), a < 0 achata (matte). a = 0 não mexe."""
    s = 3 * x ** 2 - 2 * x ** 3
    return x + a * (s - x)


def _tingir(x: np.ndarray, sombra=(0, 0, 0), luz=(0, 0, 0)) -> np.ndarray:
    l = _lum(x)[..., None]
    return x + (1 - l) ** 2 * np.array(sombra) + l ** 2 * np.array(luz)


def _levantar(x: np.ndarray, preto: float = 0.0, branco: float = 1.0) -> np.ndarray:
    return preto + x * (branco - preto)


def _gama(x: np.ndarray, g) -> np.ndarray:
    return np.clip(x, 0, 1) ** (1 / np.array(g, dtype=float))


def _pb(x: np.ndarray) -> np.ndarray:
    return np.repeat(_lum(x)[..., None], 3, axis=-1)


LOOKS = {
    "cinema-quente": ("Cinema quente", "cinematografico", ["cinema", "quente", "pele", "fim de tarde"],
                      "Sombra âmbar, luz dourada e contraste em S: pele bonita, cara de filme.",
                      lambda x: _sat(_tingir(_curva_s(x, 0.35), (0.03, 0.012, -0.02), (0.035, 0.015, -0.03)), 1.05)),
    "cinema-frio": ("Cinema frio", "cinematografico", ["cinema", "frio", "tecnologia", "tensao"],
                    "Azul nas sombras, branco levemente ciano, cor contida: suspense, tecnologia, inverno.",
                    lambda x: _sat(_tingir(_curva_s(x, 0.3), (-0.02, 0.0, 0.04), (-0.015, 0.01, 0.02)), 0.88)),
    "teal-laranja-suave": ("Teal e laranja suave", "cinematografico", ["teal", "laranja", "blockbuster", "pele"],
                           "O teal-laranja de cinema pela metade: sombra verde-azulada, pele quente, sem exagero.",
                           lambda x: _sat(_tingir(_curva_s(x, 0.25), (-0.035, 0.012, 0.03), (0.04, 0.012, -0.035)), 1.02)),
    "pb-contrastado": ("P&B contrastado", "cinematografico", ["preto e branco", "drama", "retrato", "moda"],
                       "Preto e branco de contraste forte, preto denso e branco limpo.",
                       lambda x: _curva_s(_gama(_pb(x), 0.95), 0.6)),
    "filme-desbotado": ("Filme desbotado", "lofi", ["filme", "vintage", "nostalgia", "bastidor"],
                        "Preto levantado, branco abaixado, cor cansada com verde na sombra: película antiga.",
                        lambda x: _levantar(_sat(_tingir(x, (0.0, 0.02, 0.005), (0.02, 0.01, -0.01)), 0.72), 0.08, 0.93)),
    "noturno": ("Noturno", "cinematografico", ["noite", "azul", "misterio", "cidade"],
                "Noite americana: mais escuro, azulado e com pouca cor.",
                lambda x: _sat(_tingir(_gama(x, 0.85), (-0.01, 0.0, 0.05), (-0.02, 0.0, 0.03)), 0.65)),
    "verao-vivo": ("Verão vivo", "tropical", ["verao", "praia", "vivo", "varejo"],
                   "Cor cheia e quente, contraste leve: praia, festa, oferta de verão.",
                   lambda x: _sat(_tingir(_curva_s(x, 0.18), (0.01, 0.005, -0.01), (0.03, 0.012, -0.02)), 1.25)),
    "matte-pastel": ("Matte pastel", "lofi", ["pastel", "matte", "moda", "delicado"],
                     "Contraste baixo, preto lavado e luz rosada: moda, confeitaria, beleza.",
                     lambda x: _sat(_tingir(_levantar(_curva_s(x, -0.15), 0.07, 0.97), (0.01, 0.0, 0.02), (0.02, 0.0, 0.01)), 0.82)),
    "sepia-memoria": ("Sépia memória", "emocional", ["sepia", "memoria", "historia", "familia"],
                      "Tom sépia de foto antiga, com um pouco da cor original por baixo.",
                      lambda x: 0.85 * np.stack([_lum(x) * 1.07 + 0.03, _lum(x) * 0.94 + 0.015, _lum(x) * 0.72], -1) + 0.15 * x),
    "neon-urbano": ("Neon urbano", "urbano", ["neon", "noite", "urbano", "moda"],
                    "Sombra magenta e luz ciano, cor saturada: cidade à noite, moda, música.",
                    lambda x: _sat(_tingir(_curva_s(x, 0.3), (0.035, -0.01, 0.045), (-0.03, 0.02, 0.035)), 1.15)),
    "bleach-bypass": ("Bleach bypass", "cinematografico", ["bleach", "duro", "guerra", "esporte"],
                      "Metade da cor, contraste duro e prata: esporte, ação, garra.",
                      lambda x: _curva_s(0.5 * x + 0.5 * _pb(x), 0.5)),
    "hora-dourada": ("Hora dourada", "emocional", ["dourado", "por do sol", "casamento", "acolhedor"],
                     "Luz de fim de tarde: alto dourado forte, sombra morna, cor viva.",
                     lambda x: _sat(_tingir(_curva_s(x, 0.15), (0.02, 0.008, -0.015), (0.06, 0.03, -0.045)), 1.1)),
}


def gerar_cube(ident: str, n: int = 33) -> str:
    titulo, _clima, _et, _desc, fn = LOOKS[ident]
    v = np.linspace(0.0, 1.0, n)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")          # .cube: vermelho varia mais rápido
    x = np.stack([r, g, b], -1).reshape(-1, 3)
    y = np.clip(fn(x), 0.0, 1.0)
    linhas = "\n".join(f"{a:.6f} {c:.6f} {d:.6f}" for a, c, d in y)
    return f'TITLE "{titulo}"\n# creat.MTT, gerado por código em {DATA} (acervo_gerar.py)\nLUT_3D_SIZE {n}\n{linhas}\n'


# ================================================================ texturas (PNG 1080x1920 e vídeo curto)
def _png(arr: np.ndarray, arq: pathlib.Path) -> None:
    from PIL import Image
    a = np.clip(arr, 0, 255).astype(np.uint8)
    Image.fromarray(a, "RGB" if a.ndim == 3 else "L").convert("RGB").save(arq, optimize=True)


def _borrar(a: np.ndarray, s: float) -> np.ndarray:
    import cv2
    return cv2.GaussianBlur(a.astype(np.float32), (0, 0), s)


def _grao(rng, desvio: float, escala: int = 1, borra: float = 0.6) -> np.ndarray:
    import cv2
    h, w = H // escala, W // escala
    n = rng.normal(0, desvio, (h, w)).astype(np.float32)
    if escala > 1:
        n = cv2.resize(n, (W, H), interpolation=cv2.INTER_CUBIC)
        n += rng.normal(0, desvio * 0.35, (H, W)).astype(np.float32)
    n = _borrar(n, borra) if borra else n
    g = 128 + n
    return np.repeat(g[..., None], 3, -1)


def _poeira(rng, n_pontos: int, n_fios: int) -> np.ndarray:
    import cv2
    a = np.zeros((H, W), np.float32)
    for _ in range(n_pontos):
        x, y = int(rng.integers(0, W)), int(rng.integers(0, H))
        cv2.circle(a, (x, y), int(rng.integers(1, 4)), float(rng.uniform(120, 255)), -1, cv2.LINE_AA)
    for _ in range(n_fios):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        ang, pts = rng.uniform(0, np.pi * 2), []
        for _k in range(int(rng.integers(8, 20))):
            ang += rng.normal(0, 0.35)
            x, y = x + np.cos(ang) * 6, y + np.sin(ang) * 6
            pts.append((int(x), int(y)))
        cv2.polylines(a, [np.array(pts, np.int32)], False, float(rng.uniform(140, 230)), 1, cv2.LINE_AA)
    a = _borrar(a, 0.7)
    return np.repeat(a[..., None], 3, -1)


def _arranhado(rng) -> np.ndarray:
    import cv2
    a = np.zeros((H, W), np.float32)
    for _ in range(14):
        x = rng.uniform(0, W)
        y0, y1 = int(rng.uniform(0, H * 0.4)), int(rng.uniform(H * 0.5, H))
        pts = [(int(x + np.sin(t / 90) * rng.uniform(0, 3)), t) for t in range(y0, y1, 12)]
        cv2.polylines(a, [np.array(pts, np.int32)], False, float(rng.uniform(90, 200)), 1, cv2.LINE_AA)
    a = _borrar(a, 0.5) + _poeira(rng, 120, 0)[..., 0] * 0.5
    return np.repeat(a[..., None], 3, -1)


def _vazamento(cores: list[tuple[tuple[float, float], float, tuple[int, int, int]]]) -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.zeros((H, W, 3), np.float32)
    for (cx, cy), raio, cor in cores:
        d = ((xx - cx * W) ** 2 + (yy - cy * H) ** 2) / (raio * W) ** 2
        a += np.exp(-d)[..., None] * np.array(cor, np.float32)
    return a


def _bokeh(rng) -> np.ndarray:
    import cv2
    a = np.zeros((H, W, 3), np.float32)
    paleta = [(255, 190, 110), (255, 140, 90), (120, 180, 255), (255, 230, 180)]
    for _ in range(46):
        x, y, r = int(rng.integers(0, W)), int(rng.integers(0, H)), int(rng.integers(30, 110))
        c = paleta[int(rng.integers(0, len(paleta)))]
        k = float(rng.uniform(0.25, 0.7))
        cv2.circle(a, (x, y), r, tuple(float(v) * k for v in c), -1, cv2.LINE_AA)
    return _borrar(a, 9)


def _papel(rng, base: tuple[int, int, int], fibra: float, mancha: float) -> np.ndarray:
    import cv2
    baixa = cv2.resize(rng.normal(0, 1, (24, 14)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    fib = _borrar(rng.normal(0, 1, (H, W)).astype(np.float32), 0.8)
    risco = cv2.resize(rng.normal(0, 1, (H // 16, W)).astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    v = baixa * mancha + fib * fibra + risco * fibra * 0.6
    return np.stack([base[0] + v, base[1] + v, base[2] + v * 1.1], -1)


TEXTURAS = {
    # id: (título, categoria, mistura, etiquetas, descrição, gerador(rng))
    "grao-fino": ("Grão fino", "grao", "overlay", ["grao", "filme", "sutil", "digital"], "Grão fino de película, quase invisível: tira o plástico do digital.",
                  lambda r: _grao(r, 12, 1, 0.5)),
    "grao-medio": ("Grão médio 35 mm", "grao", "overlay", ["grao", "35mm", "cinema"], "Grão de 35 mm bem presente: cara de cinema sem sujar.",
                   lambda r: _grao(r, 22, 1, 0.7)),
    "grao-grosso": ("Grão grosso 16 mm", "grao", "overlay", ["grao", "16mm", "vintage", "documentario"], "Grão grosso de 16 mm em duas escalas: documentário, memória.",
                    lambda r: _grao(r, 26, 3, 0.4)),
    "poeira-leve": ("Poeira leve", "poeira", "screen", ["poeira", "filme", "vintage"], "Pontos e fios de poeira de projetor, espalhados.",
                    lambda r: _poeira(r, 260, 16)),
    "arranhado-filme": ("Arranhado de filme", "arranhado", "screen", ["arranhado", "vintage", "filme antigo"], "Riscos verticais finos e poeira: rolo de filme gasto.",
                        _arranhado),
    "vazamento-ambar": ("Vazamento de luz âmbar", "vazamento_luz", "screen", ["luz", "quente", "transicao", "ambar"], "Luz âmbar vazando pela direita, larga e suave.",
                        lambda r: _vazamento([((1.05, 0.35), 0.55, (255, 150, 50)), ((0.9, 0.6), 0.35, (255, 90, 30)), ((1.1, 0.15), 0.3, (255, 210, 120))])),
    "vazamento-rosa": ("Vazamento de luz rosa", "vazamento_luz", "screen", ["luz", "rosa", "moda", "sonho"], "Luz rosa e laranja entrando pelo canto de cima.",
                       lambda r: _vazamento([((-0.05, 0.05), 0.6, (255, 70, 140)), ((0.2, -0.05), 0.4, (255, 150, 70))])),
    "bokeh-noite": ("Bokeh de noite", "bokeh", "screen", ["bokeh", "noite", "festa", "luzes"], "Círculos de luz desfocados, quentes e frios: noite, festa, vitrine.",
                    _bokeh),
    "papel-cartao": ("Papel cartão", "papel", "multiply", ["papel", "cartao", "artesanal", "textura"], "Papel cartão creme com fibra e mancha leve.",
                     lambda r: _papel(r, (238, 230, 214), 6, 7)),
    "papel-jornal": ("Papel jornal", "papel", "multiply", ["papel", "jornal", "noticia", "vintage"], "Papel jornal acinzentado, fibra fina: notícia, comunicado, colagem.",
                     lambda r: _papel(r, (222, 216, 202), 9, 5)),
}
TEXTURAS_VIDEO = {
    "grao-vivo": ("Grão vivo", "grao", "overlay", ["grao", "movimento", "filme", "cinema"], "Grão de película que mexe quadro a quadro (2 s em laço, 24 qps)."),
    "poeira-viva": ("Poeira viva", "poeira", "screen", ["poeira", "movimento", "vintage"], "Poeira e fios que piscam quadro a quadro (2 s em laço, 24 qps)."),
}


def _ffmpeg(*a: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True)


def gerar_video_textura(ident: str, arq: pathlib.Path, *, dur: float = 2.0, fps: int = 24) -> None:
    if ident == "grao-vivo":
        # ruído temporal do próprio ffmpeg sobre cinza médio (semente fixa: mesmos bytes a cada geração)
        _ffmpeg("-f", "lavfi", "-i", f"color=c=0x808080:s={W}x{H}:r={fps}", "-t", str(dur),
                "-vf", "noise=c0s=28:c0f=t+u:all_seed=71,gblur=sigma=0.5,format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "26", "-g", str(fps), "-movflags", "+faststart", str(arq))
        return
    rng = np.random.default_rng(71)
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}",
                          "-r", str(fps), "-i", "-", "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
                          "-g", str(fps), "-movflags", "+faststart", str(arq)], stdin=subprocess.PIPE)
    for _ in range(int(dur * fps)):
        q = _poeira(rng, 40, 2)[..., 0]
        p.stdin.write(np.clip(q, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg falhou na poeira viva")


# ================================================================ pacote
def _sha(arq: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(arq, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def pasta_estilos_kit() -> pathlib.Path:
    from motor import config
    return config.KIT / "estilos" / "legendas"


def gerar(saida: pathlib.Path, *, so: set[str] | None = None, tamanho_lut: int = 33, video: bool = True) -> dict:
    """Gera os arquivos e o `indice.json` em `saida/acervo/`. Devolve o índice."""
    raiz = saida / "acervo"
    if raiz.exists():
        shutil.rmtree(raiz)
    for d in ("luts", "texturas", "legendas"):
        (raiz / d).mkdir(parents=True, exist_ok=True)
    ind: dict = {"versao": 5, "gerado_em": DATA, "origem": "motor/ferramentas/acervo_gerar.py", "luts": [], "texturas": [], "legendas": []}
    quer = (lambda k: so is None or k in so)

    if quer("luts"):
        for ident, (titulo, clima, et, desc, _fn) in LOOKS.items():
            arq = raiz / "luts" / f"{ident}.cube"
            arq.write_text(gerar_cube(ident, tamanho_lut), encoding="utf-8")
            ind["luts"].append({"id": ident, "titulo": titulo, "arquivo": f"luts/{arq.name}", "sha256": _sha(arq), "licenca": LIC,
                                "clima": clima, "etiquetas": et, "descricao": desc, "intensidade": 1.0})
    if quer("texturas"):
        for k, (ident, (titulo, cat, mistura, et, desc, fn)) in enumerate(TEXTURAS.items()):
            arq = raiz / "texturas" / f"{ident}.png"
            _png(fn(np.random.default_rng(1600 + k)), arq)
            ind["texturas"].append({"id": ident, "titulo": titulo, "arquivo": f"texturas/{arq.name}", "sha256": _sha(arq), "licenca": LIC,
                                    "categoria": cat, "mistura": mistura, "etiquetas": et, "descricao": desc})
        if video:
            for ident, (titulo, cat, mistura, et, desc) in TEXTURAS_VIDEO.items():
                arq = raiz / "texturas" / f"{ident}.mp4"
                gerar_video_textura(ident, arq)
                ind["texturas"].append({"id": ident, "titulo": titulo, "arquivo": f"texturas/{arq.name}", "sha256": _sha(arq), "licenca": LIC,
                                        "categoria": cat, "mistura": mistura, "etiquetas": et, "descricao": desc})
    if quer("legendas"):
        for js in sorted(pasta_estilos_kit().glob("*.json")):
            d = json.loads(js.read_text(encoding="utf-8"))
            ficha = d.get("ficha") or {}
            arq = raiz / "legendas" / js.name
            arq.write_text(json.dumps({"modelo": d["modelo"], "props": d["props"]}, ensure_ascii=False, indent=1), encoding="utf-8")
            ind["legendas"].append({"id": js.stem, "titulo": ficha.get("titulo") or js.stem, "arquivo": f"legendas/{arq.name}",
                                    "sha256": _sha(arq), "licenca": LIC, "clima": ficha.get("clima"),
                                    "etiquetas": ficha.get("etiquetas") or [], "descricao": ficha.get("descricao")})
    (raiz / "indice.json").write_text(json.dumps(ind, ensure_ascii=False, indent=1), encoding="utf-8")
    return ind


def conferir(raiz: pathlib.Path) -> list[str]:
    """As mesmas regras do registro no motor (ficha, medidas do arquivo e licença), sem gravar nada. Lista de problemas."""
    from motor import biblioteca as B
    prontos, erros = B.conferir_pacote(raiz)
    for it in prontos:
        try:
            B.conferir_ficha(it["tipo"], it["arquivo"], it["ficha"])
        except ValueError as e:
            erros.append(f"{it['tipo']} {it['id']}: {e}")
    return erros


def zipar(raiz: pathlib.Path, destino: pathlib.Path) -> pathlib.Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w") as z:
        for p in sorted(raiz.rglob("*")):
            if p.is_file():
                comp = zipfile.ZIP_STORED if p.suffix.lower() in (".png", ".mp4") else zipfile.ZIP_DEFLATED
                z.write(p, f"acervo/{p.relative_to(raiz).as_posix()}", compress_type=comp)
    return destino


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", default="/tmp/claude-0/acervo-onda5")
    ap.add_argument("--so", default=None, help="luts,texturas,legendas")
    ap.add_argument("--tamanho", type=int, default=33, help="LUT_3D_SIZE (33)")
    ap.add_argument("--sem-video", action="store_true")
    a = ap.parse_args(argv)
    saida = pathlib.Path(a.saida)
    ind = gerar(saida, so=set(a.so.split(",")) if a.so else None, tamanho_lut=a.tamanho, video=not a.sem_video)
    erros = conferir(saida / "acervo")
    if erros:
        print("problemas:\n  " + "\n  ".join(erros))
        return 1
    z = zipar(saida / "acervo", saida / f"acervo-onda5-{DATA}.zip")
    print(json.dumps({"zip": str(z), "bytes": z.stat().st_size, "mb": round(z.stat().st_size / 1e6, 1),
                      "luts": len(ind["luts"]), "texturas": len(ind["texturas"]), "legendas": len(ind["legendas"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
