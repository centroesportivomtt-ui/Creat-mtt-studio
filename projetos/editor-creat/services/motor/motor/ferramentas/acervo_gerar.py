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

Acervo grande (16/12/2026, decisão do dono: «preciso de um banco de dados bem grande… infinitas possibilidades»): as receitas
novas moram em `acervo_grande.json` (dados, ao lado deste arquivo) e entram com `conjunto="grande"` (padrão da linha de
comando): ~50 filtros de cor por família (cinema quente, teal-laranja suave e forte, filme tipo Kodak e Fuji por curva, P&B em 4
contrastes, noturno e neon, pastel, documentário, verão, varejo que não estoura vermelho, pele natural, institucional, evento),
cada um com família, força e uso nas etiquetas; ~40 texturas novas (grão em 5 tipos, poeira, arranhado, VHS, CRT, vazamentos em
várias cores e posições, flare, halação, vinheta, gradientes, bokeh, papéis), metade também em vídeo de 2 s em laço; e os
estilos de legenda novos, escritos como DADOS em `packages/kit/estilos/legendas` (`--estilos-kit`, com contraste medido no
Chromium do kit sobre fundo claro e escuro).

Prova de pele: todo filtro do conjunto grande (os 12 de base inclusive) é aplicado, pelo próprio .cube, a um gradiente de tons de
pele (escala Monk de 10 tons e 5 tons de foto, em sombra, meio-tom e luz); o que gira o matiz, satura, lava ou estoura canal na
pele fica FORA do pacote, com o motivo no relatório. O conjunto `base` (padrão da função `gerar`) continua com os 12 de sempre.

    python -m motor.ferramentas.acervo_gerar --saida /tmp/claude-0/acervo-grande            # grande: gera, prova, confere, zipa
    python -m motor.ferramentas.acervo_gerar --conjunto base --saida /tmp/claude-0/acervo-onda5   # só o lote da onda 5
    python -m motor.ferramentas.acervo_gerar --estilos-kit          # mede e grava os estilos de legenda novos no kit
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
DADOS_GRANDE = pathlib.Path(__file__).with_name("acervo_grande.json")
# 22/12 (tipografia variada): os 54 estilos de legenda com fonte própria e o assunto (serve / nao_serve) de TODO estilo do kit
DADOS_TIPOGRAFIA = pathlib.Path(__file__).with_name("acervo_tipografia.json")
DATA_TIPOGRAFIA = "2026-12-22"


def dados_grande() -> dict:
    return json.loads(DADOS_GRANDE.read_text(encoding="utf-8"))


# ================================================================ filtros de cor (.cube)
def dados_tipografia() -> dict:
    return json.loads(DADOS_TIPOGRAFIA.read_text(encoding="utf-8")) if DADOS_TIPOGRAFIA.exists() else {"legendas": [], "assuntos_antigos": {}}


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


# ---------------------------------------------------------------- cor perceptual (CIELAB D65) e receitas do acervo grande
_M_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
_M_RGB = np.linalg.inv(_M_XYZ)
_D65 = np.array([0.95047, 1.0, 1.08883])
_E, _K = 216 / 24389, 24389 / 27


def _linear(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _codificar(c: np.ndarray) -> np.ndarray:
    """linear -> sRGB sem cortar em cima (o que passa de 1 fica para o `_gamut` comprimir)."""
    c = np.maximum(c, 0.0)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB 0..1 -> CIELAB (L 0..100)."""
    xyz = _linear(rgb) @ _M_XYZ.T / _D65
    f = np.where(xyz > _E, np.cbrt(xyz), (_K * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def rgb_de_lab(x: np.ndarray) -> np.ndarray:
    fy = (x[..., 0] + 16) / 116
    f = np.stack([fy + x[..., 1] / 500, fy, fy - x[..., 2] / 200], -1)
    xyz = np.where(f ** 3 > _E, f ** 3, (116 * f - 16) / _K)
    xyz[..., 1] = np.where(x[..., 0] > _K * _E, fy ** 3, x[..., 0] / _K)
    return _codificar((xyz * _D65) @ _M_RGB.T)


def _vib(x: np.ndarray, v: float) -> np.ndarray:
    """Vibração: satura mais o que tem pouca cor e quase nada o que já é saturado."""
    s = x.max(-1, keepdims=True) - x.min(-1, keepdims=True)
    l = _lum(x)[..., None]
    return l + (x - l) * (1 + v * np.clip(1 - s / 0.5, 0, 1))


def _gamut(y: np.ndarray, joelho: float = 0.85) -> np.ndarray:
    """Cabe a cor no 0..1 sem chapar canal: a cor que usa mais que `joelho` da folga até o branco (1 - luz) perde saturação
    suavemente, e a luz e o matiz ficam. É o que faz o vermelho da oferta ficar vivo sem virar mancha lisa e a pele clara não
    estourar no canal vermelho (nem virar cinza: a folga é medida em relação à luz da própria cor)."""
    l = np.clip(_lum(y), 0.0, 1.0)[..., None]
    m = y.max(-1, keepdims=True)
    e, folga = m - l, np.maximum(1.0 - l, 1e-6)
    u = np.maximum(e, 0) / folga
    t = float(joelho)
    u2 = np.where(u > t, t + (0.95 - t) * np.tanh((u - t) / (0.95 - t)), u)
    k = np.where(e > 1e-6, u2 * folga / np.maximum(e, 1e-6), 1.0)
    y = l + (y - l) * np.clip(k, 0.0, 1.0)
    mn = y.min(-1, keepdims=True)
    k2 = np.where(mn < 0, l / np.maximum(l - mn, 1e-6), 1.0)
    return np.clip(l + (y - l) * np.clip(k2, 0.0, 1.0), 0.0, 1.0)


PELE_MATIZ = 68.0          # centro do matiz da pele em CIELAB (graus; 60 tons medidos vão de 49° a 89°): peso total até ±25°, some em ±48°


def _proteger_pele(x0: np.ndarray, y: np.ndarray, forca: float) -> np.ndarray:
    """Devolve à pele (cor original com matiz de pele) o matiz original e um croma dentro de 0,8 a 1,2 vez o original, na
    proporção de `forca`. A luz do look fica. Fora do matiz de pele, o look passa inteiro (teal continua teal)."""
    a, b = lab(np.clip(x0, 0, 1)), lab(np.clip(y, 0, 1))
    c0, c1 = np.hypot(a[..., 1], a[..., 2]), np.hypot(b[..., 1], b[..., 2])
    h0, h1 = np.arctan2(a[..., 2], a[..., 1]), np.arctan2(b[..., 2], b[..., 1])
    dist = np.abs(np.degrees((h0 - np.radians(PELE_MATIZ) + np.pi) % (2 * np.pi) - np.pi))
    w = np.clip(1 - (dist - 25) / 23, 0, 1) * np.clip((c0 - 3) / 3, 0, 1) * np.clip((75 - c0) / 20, 0, 1)
    w = w * np.clip((a[..., 0] - 8) / 8, 0, 1) * float(forca)
    dh = (h0 - h1 + np.pi) % (2 * np.pi) - np.pi
    h2 = h1 + w * dh
    c2 = c1 + w * (np.clip(c1, 0.8 * c0, 1.2 * c0) - c1)
    out = rgb_de_lab(np.stack([b[..., 0], c2 * np.cos(h2), c2 * np.sin(h2)], -1))
    return np.where(w[..., None] > 1e-4, out, y)


def receita(r: dict):
    """Função pura RGB -> RGB de uma receita do `acervo_grande.json` (níveis, gama, matriz de canais, P&B, curva em S, tinta
    de sombra e luz, saturação, vibração, cabe-no-gamut e proteção de pele, nesta ordem)."""
    def fn(x: np.ndarray) -> np.ndarray:
        x0 = np.asarray(x, dtype=float)
        y = _levantar(x0, r.get("preto", 0.0), r.get("branco", 1.0))
        if "gama" in r:
            y = _gama(y, r["gama"])
        if "matriz" in r:
            y = y @ np.array(r["matriz"], dtype=float).T
        if "pb" in r:
            p = np.array(r["pb"], dtype=float)
            y = np.repeat(((np.clip(y, 0, 1) * p).sum(-1) / p.sum())[..., None], 3, -1)
        if r.get("contraste"):
            y = _curva_s(np.clip(y, 0, 1), r["contraste"])
        if "sombra" in r or "luz" in r:
            y = _tingir(y, r.get("sombra", (0, 0, 0)), r.get("luz", (0, 0, 0)))
        if "sat" in r:
            y = _sat(y, r["sat"])
        if r.get("vib"):
            y = _vib(y, r["vib"])
        joelho = r.get("joelho", 0.85)
        y = _gamut(y, joelho)
        if r.get("pele"):
            y = _gamut(_proteger_pele(x0, y, r["pele"]), joelho)
        return np.clip(y, 0.0, 1.0)
    return fn


def _looks_grande() -> dict:
    """{id: (título, clima, etiquetas, descrição, função, meta)} das receitas novas, no mesmo formato de LOOKS (+ meta)."""
    d = dados_grande()
    out = {}
    for it in d["luts"]:
        meta = {k: it[k] for k in ("familia", "forca", "usos")}
        out[it["id"]] = (it["titulo"], it["clima"], it["etiquetas"], it["descricao"], receita(it["r"]), meta)
    return out


LOOKS_GRANDE = _looks_grande()


def funcao_do_look(ident: str):
    return LOOKS[ident][4] if ident in LOOKS else LOOKS_GRANDE[ident][4]


def gerar_cube(ident: str, n: int = 33) -> str:
    titulo, fn = (LOOKS[ident][0], LOOKS[ident][4]) if ident in LOOKS else (LOOKS_GRANDE[ident][0], LOOKS_GRANDE[ident][4])
    v = np.linspace(0.0, 1.0, n)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")          # .cube: vermelho varia mais rápido
    x = np.stack([r, g, b], -1).reshape(-1, 3)
    y = np.clip(fn(x), 0.0, 1.0)
    linhas = "\n".join(f"{a:.6f} {c:.6f} {d:.6f}" for a, c, d in y)
    return f'TITLE "{titulo}"\n# creat.MTT, gerado por código em {DATA} (acervo_gerar.py)\nLUT_3D_SIZE {n}\n{linhas}\n'


# ---------------------------------------------------------------- prova de pele (o .cube de verdade sobre tons de pele)
# Escala Monk (10 tons, Google/Ellis Monk, livre) + 5 tons de pele de foto, mais saturados; cada um em sombra (x0,55),
# meio-tom (x0,75), tom cheio e luz (15% para o branco): 60 amostras, do mais claro ao mais escuro.
PELE_HEX = ("#f6ede4", "#f3e7db", "#f7ead0", "#eadaba", "#d7bd96", "#a07e56", "#825c43", "#604134", "#3a312a", "#292420",
            "#ffdbac", "#f1c27d", "#e0ac69", "#c68642", "#8d5524")
# limites da prova (medidos em CIELAB): o que passar disso "estraga pele" e o filtro sai do pacote
PELE_LIMITES = {"dh_medio": 8.0, "dh_max": 14.0, "croma_mediana": (0.5, 1.3), "croma_min": 0.4, "croma_max": 1.45,
                "dL_medio": 12.0, "dL_max": 20.0, "pb_croma_max": 10.0}


def tons_de_pele() -> np.ndarray:
    base = np.array([[int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in PELE_HEX])
    return np.concatenate([base * 0.55, base * 0.75, base, base * 0.85 + 0.15], 0)


def ler_cube(texto: str) -> np.ndarray:
    """Tabela [azul][verde][vermelho][rgb] de um .cube 3D (o vermelho varia mais rápido no arquivo)."""
    n, vals = None, []
    for ln in texto.splitlines():
        p = ln.strip().split()
        if not p or p[0].startswith("#") or p[0] in ("TITLE", "DOMAIN_MIN", "DOMAIN_MAX"):
            continue
        if p[0] == "LUT_3D_SIZE":
            n = int(p[1])
            continue
        vals.append([float(v) for v in p[:3]])
    if not n or len(vals) != n ** 3:
        raise ValueError(".cube 3D incompleto")
    return np.array(vals).reshape(n, n, n, 3)


def aplicar_tabela(tab: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """Interpolação trilinear do .cube (o mesmo que o ffmpeg `lut3d` faz por padrão)."""
    n = tab.shape[0]
    p = np.clip(np.asarray(rgb, float), 0, 1) * (n - 1)
    i0 = np.clip(np.floor(p).astype(int), 0, n - 2)
    f = p - i0
    out = np.zeros(p.shape, float)
    for dr in (0, 1):
        for dg in (0, 1):
            for db in (0, 1):
                w = ((f[..., 0] if dr else 1 - f[..., 0]) * (f[..., 1] if dg else 1 - f[..., 1]) * (f[..., 2] if db else 1 - f[..., 2]))
                out += w[..., None] * tab[i0[..., 2] + db, i0[..., 1] + dg, i0[..., 0] + dr]
    return out


def medir_pele(tab: np.ndarray) -> dict:
    """Quanto o filtro mexe na pele: giro de matiz (graus), razão de croma, mudança de luz (L*) e canais que estouram."""
    x = tons_de_pele()
    y = aplicar_tabela(tab, x)
    a, b = lab(x), lab(y)
    c0, c1 = np.hypot(a[:, 1], a[:, 2]), np.hypot(b[:, 1], b[:, 2])
    h0, h1 = np.degrees(np.arctan2(a[:, 2], a[:, 1])), np.degrees(np.arctan2(b[:, 2], b[:, 1]))
    # pele quase cinza não tem matiz confiável: o giro médio conta a partir de croma 8 e o máximo a partir de croma 12
    com_cor, cor_firme = c0 >= 8, c0 >= 12
    dh_todos = np.abs((h1 - h0 + 180) % 360 - 180)
    dh = dh_todos[com_cor]
    dH = 2 * np.sqrt(c0 * c1) * np.sin(np.radians(dh_todos) / 2)      # diferença de matiz ΔH* (CIELAB), em unidades de cor
    razao = (c1 / np.maximum(c0, 1e-6))[com_cor]
    dl = np.abs(b[:, 0] - a[:, 0])
    # estouro = canal que bate no teto numa pele que não estava no teto e que continua com cor (não é só luz quase branca)
    estouro = int(((y >= 0.998).any(-1) & (x < 0.985).all(-1) & (y.min(-1) < 0.9)).sum())
    return {"dh_medio": round(float(dh.mean()), 2), "dh_max": round(float(dh_todos[cor_firme].max()), 2),
            "dH_max": round(float(dH[com_cor].max()), 2),
            "croma_mediana": round(float(np.median(razao)), 3), "croma_min": round(float(razao.min()), 3),
            "croma_max": round(float(razao.max()), 3), "croma_final_max": round(float(c1.max()), 2),
            "dL_medio": round(float(dl.mean()), 2), "dL_max": round(float(dl.max()), 2), "estouro": estouro, "amostras": int(len(x))}


def pele_ok(m: dict, familia: str) -> tuple[bool, str]:
    """(passa, motivo). P&B não tem matiz: só confere que é P&B de verdade, que não estoura e que não lava/afunda a pele."""
    L = PELE_LIMITES
    if m["estouro"]:
        return False, f"estoura canal em {m['estouro']} tons de pele"
    if m["dL_medio"] > L["dL_medio"] or m["dL_max"] > L["dL_max"]:
        return False, f"muda demais a luz da pele (L* médio {m['dL_medio']}, máximo {m['dL_max']})"
    if familia == "pb":
        if m["croma_final_max"] > L["pb_croma_max"]:
            return False, f"P&B com cor sobrando na pele (croma {m['croma_final_max']})"
        return True, "ok"
    if m["dh_medio"] > L["dh_medio"] or m["dh_max"] > L["dh_max"]:
        return False, f"gira o matiz da pele (médio {m['dh_medio']}°, máximo {m['dh_max']}°)"
    lo, hi = L["croma_mediana"]
    if not lo <= m["croma_mediana"] <= hi or m["croma_min"] < L["croma_min"] or m["croma_max"] > L["croma_max"]:
        return False, (f"satura ou lava a pele (croma {m['croma_min']} a {m['croma_max']} vezes, "
                       f"mediana {m['croma_mediana']})")
    return True, "ok"


def meta_do_look(ident: str) -> dict:
    """família, força e usos de qualquer look (base ou grande)."""
    if ident in LOOKS_GRANDE:
        return LOOKS_GRANDE[ident][5]
    return dados_grande()["base_meta"][ident]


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


def _arranhado(rng, n: int = 14, pontos: int = 120, escuro: bool = False) -> np.ndarray:
    import cv2
    a = np.zeros((H, W), np.float32)
    for _ in range(n):
        x = rng.uniform(0, W)
        y0, y1 = int(rng.uniform(0, H * 0.4)), int(rng.uniform(H * 0.5, H))
        pts = [(int(x + np.sin(t / 90) * rng.uniform(0, 3)), t) for t in range(y0, y1, 12)]
        cv2.polylines(a, [np.array(pts, np.int32)], False, float(rng.uniform(90, 200)), 1, cv2.LINE_AA)
    a = _borrar(a, 0.5) + _poeira(rng, pontos, 0)[..., 0] * 0.5
    if escuro:                                    # risco escuro sobre branco (multiplicar)
        a = 255 - np.clip(a, 0, 255) * 0.8
    return np.repeat(a[..., None], 3, -1)


def _vazamento(cores: list[tuple[tuple[float, float], float, tuple[int, int, int]]]) -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.zeros((H, W, 3), np.float32)
    for (cx, cy), raio, cor in cores:
        d = ((xx - cx * W) ** 2 + (yy - cy * H) ** 2) / (raio * W) ** 2
        a += np.exp(-d)[..., None] * np.array(cor, np.float32)
    return a


def _bokeh_circulos(rng, paleta=((255, 190, 110), (255, 140, 90), (120, 180, 255), (255, 230, 180)), n: int = 46,
                    rmin: int = 30, rmax: int = 110) -> list:
    out = []
    for _ in range(n):
        x, y, r = int(rng.integers(0, W)), int(rng.integers(0, H)), int(rng.integers(rmin, rmax))
        c = paleta[int(rng.integers(0, len(paleta)))]
        k = float(rng.uniform(0.25, 0.7))
        out.append((x, y, r, c, k))
    return out


def _bokeh_desenhar(circulos: list, borra: float, t: float | None = None, escala: int = 1) -> np.ndarray:
    """Desenha os círculos; com `t` (0..1 do laço), cada um passeia num círculo pequeno e pisca, com período de 1 laço."""
    import cv2
    a = np.zeros((H // escala, W // escala, 3), np.float32)
    for j, (x, y, r, c, k) in enumerate(circulos):
        if t is not None:
            fase = j * 2.399
            x = x + 22 * np.cos(2 * np.pi * t + fase)
            y = y + 30 * np.sin(2 * np.pi * t + fase)
            k = k * (0.8 + 0.2 * np.sin(4 * np.pi * t + fase))
        cv2.circle(a, (int(x // escala), int(y // escala)), max(1, int(r // escala)), tuple(float(v) * k for v in c), -1, cv2.LINE_AA)
    a = _borrar(a, borra / escala)
    return cv2.resize(a, (W, H), interpolation=cv2.INTER_CUBIC) if escala > 1 else a


def _bokeh(rng, paleta=((255, 190, 110), (255, 140, 90), (120, 180, 255), (255, 230, 180)), n: int = 46, rmin: int = 30,
           rmax: int = 110, borra: float = 9) -> np.ndarray:
    return _bokeh_desenhar(_bokeh_circulos(rng, paleta, n, rmin, rmax), borra)


def _papel(rng, base: tuple[int, int, int], fibra: float, mancha: float) -> np.ndarray:
    import cv2
    baixa = cv2.resize(rng.normal(0, 1, (24, 14)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    fib = _borrar(rng.normal(0, 1, (H, W)).astype(np.float32), 0.8)
    risco = cv2.resize(rng.normal(0, 1, (H // 16, W)).astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    v = baixa * mancha + fib * fibra + risco * fibra * 0.6
    return np.stack([base[0] + v, base[1] + v, base[2] + v * 1.1], -1)


# ---------------------------------------------------------------- geradores do acervo grande (parâmetros no JSON)
def _ruido_baixo(rng, gh: int, gw: int) -> np.ndarray:
    import cv2
    return cv2.resize(rng.normal(0, 1, (gh, gw)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)


def g_grao(rng, desvio, escala=1, borra=0.6, cor=0, tinta=(0, 0, 0)):
    a = _grao(rng, desvio, escala, borra)
    if cor:
        canais = [rng.normal(0, cor, (H, W)).astype(np.float32) for _ in range(3)]
        a = a + np.stack([_borrar(c, borra) if borra else c for c in canais], -1)
    return a + np.array(tinta, np.float32)


def g_poeira(rng, pontos, fios, escura=False):
    a = _poeira(rng, pontos, fios)
    return 255 - np.clip(a, 0, 255) * 0.85 if escura else a


def g_arranhado(rng, n=14, pontos=120, escuro=False):
    return _arranhado(rng, n, pontos, escuro)


def g_vhs_linhas(rng, periodo=4, forca=26, fase=0.0):
    """Linhas de varredura (cinza médio = neutro no overlay) + tremor de linha + uma barra de rolagem que desce 1 vez por laço."""
    yy = np.arange(H, dtype=np.float32)
    desloc = int(round(fase * periodo * 12)) % periodo
    escura = ((yy + desloc) % periodo) < periodo / 2
    linha = 128 + forca / 2 - forca * escura + rng.normal(0, 2.5, H).astype(np.float32)
    barra = 14 * np.exp(-(((yy - fase * H) % H - H / 2) / 90) ** 2)            # barra clara que rola
    a = (linha + barra)[:, None] + rng.normal(0, 3, (H, W)).astype(np.float32) * 0.6
    return np.repeat(a[..., None], 3, -1)


def g_vhs_ruido(rng, faixas=3, fase=0.0, semente_faixas=11):
    """Faixas de ruído de trilha (posição fixa por semente, descem 1 altura de quadro por laço) e riscos horizontais."""
    import cv2
    a = np.zeros((H, W), np.float32)
    r_f = np.random.default_rng(semente_faixas)
    for _ in range(faixas):
        yc, alt = r_f.uniform(0, H), r_f.uniform(26, 80)
        y0 = int((yc + fase * H) % H)
        for y in range(y0, min(H, y0 + int(alt))):
            dens = 1 - abs((y - y0) / alt - 0.5) * 2
            m = rng.uniform(0, 1, W) < 0.35 * dens + 0.05
            a[y, m] = rng.uniform(90, 255, int(m.sum()))
    for _ in range(int(rng.integers(6, 14))):                                  # riscos finos que falham
        y, x0 = int(rng.integers(0, H)), int(rng.integers(0, W))
        cv2.line(a, (x0, y), (min(W, x0 + int(rng.integers(60, 600))), y), float(rng.uniform(120, 230)), 1)
    a = cv2.GaussianBlur(a, (0, 0), sigmaX=1.6, sigmaY=0.4)
    return np.repeat(a[..., None], 3, -1)


def g_crt(rng, passo=3, forca=22):
    xx = np.arange(W)
    canal = (xx // passo) % 3
    a = np.full((H, W, 3), 128.0, np.float32)
    for c in range(3):
        a[:, canal == c, c] += forca
        a[:, canal != c, c] -= forca / 2
    a[np.arange(H) % (passo * 2) == 0] -= forca * 0.6                             # linha escura entre as fileiras
    return a


def g_vazamento(rng, luzes, fase=None, escala=1):
    """`luzes`: [[cx, cy], raio, [r, g, b]] em fração do quadro. Com `fase` (0..1 do laço), as luzes passeiam e respiram."""
    import cv2
    h, w = H // escala, W // escala
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.zeros((h, w, 3), np.float32)
    for j, ((cx, cy), raio, cor) in enumerate(luzes):
        k = 1.0
        if fase is not None:
            ang = 2 * np.pi * fase + j * 2.1
            cx, cy = cx + 0.06 * np.cos(ang), cy + 0.035 * np.sin(ang)
            raio, k = raio * (1 + 0.08 * np.sin(ang)), 0.8 + 0.2 * np.sin(ang + 1.3)
        d = ((xx - cx * w) ** 2 + (yy - cy * h) ** 2) / (raio * w) ** 2
        a += np.exp(-d)[..., None] * np.array(cor, np.float32) * k
    return cv2.resize(a, (W, H), interpolation=cv2.INTER_CUBIC) if escala > 1 else a


def g_prisma(rng, angulo=28, largura=0.42, forca=0.55, fase=None, escala=1):
    import cv2
    h, w = H // escala, W // escala
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.radians(angulo)
    u = ((xx - w / 2) * np.cos(t) + (yy - h / 2) * np.sin(t)) / (w * largura) + 0.5
    if fase is not None:
        u = u + 0.12 * np.sin(2 * np.pi * fase)
    env = np.exp(-((u - 0.5) / 0.32) ** 2)
    hue = np.clip(u, 0, 1)
    cor = np.stack([np.clip(np.abs(hue * 6 - 3) - 1, 0, 1), np.clip(2 - np.abs(hue * 6 - 2), 0, 1),
                    np.clip(2 - np.abs(hue * 6 - 4), 0, 1)], -1)
    a = cor * env[..., None] * 255 * forca
    return cv2.resize(a, (W, H), interpolation=cv2.INTER_CUBIC) if escala > 1 else a


def g_flare(rng, y=0.4, cor=(70, 150, 255), comprimento=1.2, fase=None, escala=1):
    import cv2
    h, w = H // escala, W // escala
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, k = 0.6 * w, 1.0
    if fase is not None:
        cx, k = cx + 0.12 * w * np.sin(2 * np.pi * fase), 0.85 + 0.15 * np.sin(4 * np.pi * fase)
    cy = y * h
    risco = np.exp(-((xx - cx) / (comprimento * w * 0.5)) ** 2) * np.exp(-((yy - cy) / (5 / escala)) ** 2)
    brilho = 0.35 * np.exp(-((xx - cx) / (0.32 * w)) ** 2) * np.exp(-((yy - cy) / (60 / escala)) ** 2)
    nucleo = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (36 / escala) ** 2))
    a = (risco + brilho)[..., None] * np.array(cor, np.float32) * k + nucleo[..., None] * 255 * 0.9 * k
    for j, f in enumerate((-0.6, -0.25, 0.4)):                                    # fantasmas da lente na mesma linha
        gx = cx + f * w * 0.6
        a += (0.12 * np.exp(-(((xx - gx) ** 2 + (yy - cy) ** 2) / (40 + 25 * j) ** 2 * escala ** 2)))[..., None] * np.array(cor, np.float32)
    return cv2.resize(a, (W, H), interpolation=cv2.INTER_CUBIC) if escala > 1 else a


def g_halacao(rng, cor=(255, 90, 40), n=5, fase=None, semente_pos=5, escala=1):
    """Fontes de luz quase brancas com halo vermelho largo em volta (a halação da película)."""
    import cv2
    h, w = H // escala, W // escala
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rp = np.random.default_rng(semente_pos)
    a = np.zeros((h, w, 3), np.float32)
    for j in range(n):
        cx, cy, r = rp.uniform(0.1, 0.9) * w, rp.uniform(0.08, 0.92) * h, rp.uniform(40, 110) / escala
        k = 1.0 if fase is None else 0.75 + 0.25 * np.sin(2 * np.pi * fase + j * 1.7)
        d2 = (xx - cx) ** 2 + (yy - cy) ** 2
        a += (np.exp(-d2 / (r * 0.35) ** 2) * 235 * k)[..., None]
        a += (np.exp(-d2 / (r * 1.6) ** 2) * 0.55 * k)[..., None] * np.array(cor, np.float32)
    return cv2.resize(a, (W, H), interpolation=cv2.INTER_CUBIC) if escala > 1 else a


def g_halacao_borda(rng, cor=(255, 50, 30), forca=0.35):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.minimum(np.minimum(xx, W - 1 - xx), np.minimum(yy, H - 1 - yy))
    return np.exp(-d / 110)[..., None] * np.array(cor, np.float32) * forca


def g_vinheta(rng, forca=0.4, r0=0.5, r1=1.2):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rn = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    s = np.clip((rn - r0) / (r1 - r0), 0, 1)
    v = 255 * (1 - forca * s * s * (3 - 2 * s)) + rng.normal(0, 0.8, (H, W)).astype(np.float32)   # leve pontilhado: sem faixa
    return np.repeat(v[..., None], 3, -1)


def g_gradiente(rng, cores, angulo=90):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = np.radians(angulo)
    ext = abs(W / 2 * np.cos(t)) + abs(H / 2 * np.sin(t))
    u = np.clip(((xx - W / 2) * np.cos(t) + (yy - H / 2) * np.sin(t)) / ext * 0.5 + 0.5, 0, 1)
    c = np.array(cores, np.float32)
    a = np.where((u < 0.5)[..., None], c[0] + (c[1] - c[0]) * (u * 2)[..., None], c[1] + (c[2] - c[1]) * (u * 2 - 1)[..., None])
    return a + rng.normal(0, 0.8, (H, W, 1)).astype(np.float32)


def g_bokeh(rng, paleta, n=40, rmin=30, rmax=110, borra=9):
    return _bokeh(rng, [tuple(c) for c in paleta], n, rmin, rmax, borra)


def g_papel(rng, base, fibra, mancha, vincos=0, aquarela=0, manchas=0):
    import cv2
    a = _papel(rng, tuple(base), fibra, mancha)
    if vincos:                                     # papel amassado: facetas com luz própria (cada dobra pega a luz de um jeito)
        h4, w4 = H // 4, W // 4                    # e vincos com lado escuro e lado claro
        sementes = np.stack([rng.uniform(0, w4, vincos * 3), rng.uniform(0, h4, vincos * 3)], -1)
        yy, xx = np.mgrid[0:h4, 0:w4].astype(np.float32)
        d = (xx[..., None] - sementes[:, 0]) ** 2 + (yy[..., None] - sementes[:, 1]) ** 2
        luz = rng.normal(0, 7, len(sementes)).astype(np.float32)
        faceta = cv2.resize(luz[np.argmin(d, -1)], (W, H), interpolation=cv2.INTER_NEAREST)
        v = _borrar(faceta, 2.2)
        for _ in range(vincos):
            p0 = (rng.uniform(-0.2, 1.2) * W, rng.uniform(-0.1, 1.1) * H)
            ang, pts = rng.uniform(0, np.pi), []
            for k in range(14):
                ang += rng.normal(0, 0.08)
                pts.append((int(p0[0] + np.cos(ang) * k * 110), int(p0[1] + np.sin(ang) * k * 110)))
            arr = np.array(pts, np.int32)
            linha = np.zeros((H, W), np.float32)
            cv2.polylines(linha, [arr], False, -float(rng.uniform(14, 26)), 2, cv2.LINE_AA)
            cv2.polylines(linha, [arr + np.array([3, 2], np.int32)], False, float(rng.uniform(8, 14)), 2, cv2.LINE_AA)
            v += _borrar(linha, 1.2)
        a = a + v[..., None]
    if aquarela:                                   # manchas de pigmento com borda mais escura
        m = 0.6 * _ruido_baixo(rng, 9, 5) + 0.4 * _ruido_baixo(rng, 30, 17)
        borda = np.abs(_borrar(m, 3) - _borrar(m, 9))
        a = a - (np.clip(m, 0, None) * aquarela * 0.5 + borda * aquarela * 3)[..., None] * np.array([0.5, 0.7, 0.3], np.float32)
    if manchas:                                    # manchas de tempo (marrom), algumas com anel
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        for _ in range(manchas):
            cx, cy, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(30, 160)
            d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r
            k = np.exp(-d ** 2) * rng.uniform(4, 12) + (np.exp(-((d - 1) / 0.08) ** 2) * rng.uniform(0, 8))
            a = a - k[..., None] * np.array([0.4, 1.0, 1.9], np.float32)
    return a


GERADORES = {"grao": g_grao, "poeira": g_poeira, "arranhado": g_arranhado, "vhs_linhas": g_vhs_linhas, "vhs_ruido": g_vhs_ruido,
             "crt": g_crt, "vazamento": g_vazamento, "prisma": g_prisma, "flare": g_flare, "halacao": g_halacao,
             "halacao_borda": g_halacao_borda, "vinheta": g_vinheta, "gradiente": g_gradiente, "bokeh": g_bokeh, "papel": g_papel}
# geradores que aceitam `fase` (0..1 do laço): o quadro 48 emenda no quadro 0 sem pulo
_COM_FASE = {"vazamento", "prisma", "flare", "halacao", "vhs_linhas", "vhs_ruido"}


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


def _video_quadros(quadros, arq: pathlib.Path, *, cor: bool, crf: int, fps: int = 24) -> None:
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24" if cor else "gray",
                          "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium",
                          "-crf", str(crf), "-g", str(fps), "-movflags", "+faststart", str(arq)], stdin=subprocess.PIPE)
    try:
        for q in quadros:
            q = np.clip(q, 0, 255).astype(np.uint8)
            p.stdin.write((q if cor else q[..., 0]).tobytes())
    finally:
        p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg falhou em {arq.name}")


def _textura_colorida(spec: dict) -> bool:
    g, p = spec["g"], spec["p"]
    if g == "grao":
        return bool(p.get("cor") or p.get("tinta"))
    return g not in ("poeira", "arranhado", "vhs_linhas", "vhs_ruido", "vinheta")


def gerar_video_grande(spec: dict, arq: pathlib.Path, semente: int, *, dur: float = 2.0, fps: int = 24) -> None:
    """Vídeo de 2 s (24 qps) em laço da textura `spec`: grão, poeira e arranhado sorteiam quadro a quadro (laço natural);
    luz, prisma, flare, halação, VHS e bokeh andam numa fase periódica (o último quadro emenda no primeiro)."""
    g, p, n = spec["g"], dict(spec["p"]), int(dur * fps)
    rng = np.random.default_rng(semente)
    circulos = _bokeh_circulos(rng, [tuple(c) for c in p["paleta"]], p.get("n", 40), p.get("rmin", 30), p.get("rmax", 110)) if g == "bokeh" else None

    def quadros():
        for i in range(n):
            fase = i / n
            if g == "grao":
                yield g_grao(rng, **p)
            elif g == "poeira":
                yield g_poeira(rng, max(8, p["pontos"] // 12), max(1, p["fios"] // 12), p.get("escura", False))
            elif g == "arranhado":
                yield g_arranhado(rng, max(3, p.get("n", 14) // 3), max(10, p.get("pontos", 120) // 4), p.get("escuro", False))
            elif g == "bokeh":
                yield _bokeh_desenhar(circulos, p.get("borra", 9), fase, escala=2)
            elif g in _COM_FASE:
                extra = {"escala": 4} if g in ("vazamento", "prisma", "flare", "halacao") else {}
                yield GERADORES[g](rng, **p, fase=fase, **extra)
            else:
                raise ValueError(f"textura {spec['id']} não tem versão em vídeo")
    _video_quadros(quadros(), arq, cor=_textura_colorida(spec), crf=27 if g == "grao" else 24, fps=fps)


# ================================================================ estilos de legenda: contraste medido no Chromium do kit
FUNDO_CLARO, FUNDO_ESCURO = "#F0F0F0", "#121212"
CONTRASTE_MIN = 4.5
ROTULO_FUNDO = {"qualquer": "qualquer fundo", "escuro": "fundo escuro", "claro": "fundo claro"}
METODO_CONTRASTE = ("razão WCAG entre a cor de cada palavra (comum e chave) e a mediana da luz no anel de 2 px em volta da "
                    "letra (onde ficam o contorno, a sombra e o véu do modelo), renderizado no kit sobre fundo liso; vale a pior "
                    "palavra")
_NOMES_COR = {"vermelho": "#E5231B", "ambar": "#F5B84D", "dourado": "#D9B45A"}
_PAL_MEDIDA = [{"p": "essa", "i": 0.1, "f": 0.4}, {"p": "oferta", "i": 0.4, "f": 0.7}, {"p": "*vale*", "i": 0.7, "f": 1.1},
               {"p": "muito", "i": 1.1, "f": 1.5}]


def cores_do_estilo(modelo: str, props: dict) -> dict:
    """{papel: cor} que o modelo pinta com estes props (lido dos modelos do kit em 16/12)."""
    nome = (lambda c, pad: _NOMES_COR.get(c, c) if isinstance(c, str) and (c in _NOMES_COR or c.startswith("#")) else pad)
    if props.get("fonte") and modelo in ("legenda", "legenda_adesivo", "legenda_cinetica", "legenda_cinema"):     # 22/12: cor e corChave do estilo
        pad = {"legenda": "#F5B84D", "legenda_adesivo": "#FFD23F", "legenda_cinetica": "#E5231B", "legenda_cinema": "#D9B45A"}[modelo]
        return {"comum": nome(props.get("cor"), "#FFFFFF"), "chave": nome(props.get("corChave"), pad)}
    if modelo == "legenda":
        return {"comum": "#FFFFFF", "chave": "#F5B84D"}
    if modelo == "legenda_adesivo":
        return {"comum": "#FFFFFF", "chave": "#FFD23F"}
    if modelo == "legenda_cinetica":
        return {"comum": "#FFFFFF", "chave": nome(props.get("corChave"), "#E5231B")}
    if modelo == "legenda_cinema":
        return {"comum": "#FFFFFF", "chave": nome(props.get("corChave"), "#D9B45A")}
    if modelo == "legenda_letra":
        return {"comum": props.get("cor", "#F4F1EA"), "chave": props.get("corChave", "#F5B84D")}
    if modelo == "legenda_revelada":
        return {"comum": props.get("cor", "#FFF6E6")}
    raise ValueError(f"modelo de legenda desconhecido: {modelo}")


def _dados_de_medida(modelo: str) -> dict:
    if modelo in ("legenda", "legenda_adesivo"):
        return {"palavras": [{"p": "ESSA", "i": 0.1, "f": 0.4}, {"p": "*VALE*", "i": 0.4, "f": 0.8}, {"p": "MUITO", "i": 0.8, "f": 1.4}]}
    if modelo == "legenda_revelada":
        return {"frases": [{"de": 0.1, "ate": 2.4, "texto": "essa oferta *vale* muito"}]}
    return {"palavras": _PAL_MEDIDA}


def contraste_wcag(c1, c2) -> float:
    l1, l2 = (float(_lum_rel(np.array(c, float))) for c in (c1, c2))
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _lum_rel(rgb255: np.ndarray) -> np.ndarray:
    l = _linear(rgb255 / 255.0)
    return 0.2126 * l[..., 0] + 0.7152 * l[..., 1] + 0.0722 * l[..., 2]


def _hex(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float)


def contraste_no_quadro(img: np.ndarray, cores: dict, fundo: str, tol: int = 14) -> dict:
    """{papel: razão} medida num quadro renderizado: máscara da cor da letra (fora do fundo liso), anel de 2 px fora dela (sem
    outras letras), razão WCAG entre a cor e a mediana da luz do anel. Cor igual à do fundo vale 0 (não se separa dele); papel
    sem letra suficiente no quadro fica None."""
    import cv2
    a = img.astype(np.float64)
    ker = (lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    longe_do_fundo = np.abs(a - _hex(fundo)).max(-1) > tol
    masks, out = {}, {}
    for papel, cor in cores.items():
        if np.abs(_hex(cor) - _hex(fundo)).max() <= tol:
            out[papel] = 0.0
            continue
        m = ((np.abs(a - _hex(cor)).max(-1) <= tol) & longe_do_fundo).astype(np.uint8)
        masks[papel] = cv2.erode(m, np.ones((2, 2), np.uint8))
    todas = np.zeros(a.shape[:2], np.uint8)
    for m in masks.values():
        todas |= m
    for papel, m in masks.items():
        if m.sum() < 150:
            out[papel] = None
            continue
        anel = (cv2.dilate(m, ker(3)) & ~cv2.dilate(m, ker(1)) & ~cv2.dilate(todas, ker(1))).astype(bool)
        if anel.sum() < 50:
            out[papel] = None
            continue
        lf, la = float(_lum_rel(_hex(cores[papel]))), float(np.median(_lum_rel(a[anel])))
        out[papel] = round((max(lf, la) + 0.05) / (min(lf, la) + 0.05), 2)
    return out


_JS_RENDER = r"""
const { abrir } = require("./ferramentas/comum.cjs");
const fs = require("fs");
(async () => {
  const jobs = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
  const out = [];
  for (const j of jobs) {
    const s = await abrir(j.comp, { escala: 1 });
    const arqs = [];
    for (const [k, t] of j.tempos.entries()) {
      const arq = `${j.base}-${k}.png`;
      fs.writeFileSync(arq, await s.tiro(t, { formato: "png" }));
      arqs.push(arq);
    }
    out.push({ id: j.id, arqs, erros: s.erros });
    await s.fechar();
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def medir_contraste_legendas(estilos: list[dict], pasta: pathlib.Path | None = None) -> dict:
    """Renderiza cada estilo ({id, modelo, props}) no kit sobre fundo claro e escuro e mede o contraste da pior palavra.
    Devolve {id: {"claro": razão, "escuro": razão, "cores": {...}, "erros": [...]}}. Precisa de node + Playwright."""
    import tempfile
    from PIL import Image
    from motor import config
    tmp = pathlib.Path(pasta or tempfile.mkdtemp(prefix="contraste-"))
    tmp.mkdir(parents=True, exist_ok=True)
    jobs = []
    for e in estilos:
        for fundo, cor in (("claro", FUNDO_CLARO), ("escuro", FUNDO_ESCURO)):
            comp = {"formato": {"w": W, "h": H, "fps": 30}, "duracao": 2.5, "cor": cor,
                    "camadas": [{"id": "l", "modelo": e["modelo"], "de": 0, "ate": 2.5, "props": {**e["props"], **_dados_de_medida(e["modelo"])}}]}
            jobs.append({"id": f"{e['id']}|{fundo}", "comp": comp, "tempos": [0.65, 1.25, 1.9], "base": str(tmp / f"{e['id']}-{fundo}")})
    jf = tmp / "jobs.json"
    jf.write_text(json.dumps(jobs), encoding="utf-8")
    r = subprocess.run(["node", "-e", _JS_RENDER, str(jf)], cwd=str(config.KIT), capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"render do kit falhou: {r.stderr[-800:]}")
    feitos = {o["id"]: o for o in json.loads(r.stdout.strip().splitlines()[-1])}
    out: dict = {}
    for e in estilos:
        cores = cores_do_estilo(e["modelo"], e["props"])
        res = {"cores": {}, "erros": []}
        for fundo, cor_fundo in (("claro", FUNDO_CLARO), ("escuro", FUNDO_ESCURO)):
            o = feitos[f"{e['id']}|{fundo}"]
            res["erros"] += o["erros"]
            por_papel: dict = {}
            for arq in o["arqs"]:
                for papel, v in contraste_no_quadro(np.asarray(Image.open(arq).convert("RGB")), cores, cor_fundo).items():
                    if v is not None:
                        por_papel[papel] = min(v, por_papel.get(papel, v))
            res["cores"][fundo] = por_papel
        # cor que não aparece em nenhum dos dois fundos é cor que este estilo não mostra (ex.: legenda de 1 palavra por página
        # nunca deixa a palavra branca: a única palavra é sempre a falada); cor que só some num fundo conta 0 nele
        vistas = set(res["cores"]["claro"]) | set(res["cores"]["escuro"])
        for fundo in ("claro", "escuro"):
            pp = res["cores"][fundo]
            res[fundo] = 0.0 if not vistas or any(p not in pp for p in vistas) else round(min(pp.values()), 2)
        res["cores_vistas"] = sorted(vistas)
        out[e["id"]] = res
    return out


def fundo_do_estilo(m: dict) -> str | None:
    claro, escuro = m["claro"] >= CONTRASTE_MIN, m["escuro"] >= CONTRASTE_MIN
    return "qualquer" if claro and escuro else "claro" if claro else "escuro" if escuro else None


def tipografia(modelo: str, props: dict, fontes: dict | None = None) -> dict:
    if props.get("fonte"):                         # 22/12: a ficha diz a família de cada voz, lida do manifesto do kit
        from motor.etapas.montagem.texto_caixas import cortes
        c, k = cortes()[props["fonte"]], cortes()[props.get("fonteChave") or props["fonte"]]
        baixa = "baixa" if modelo == "legenda_cinetica" else "alta"
        return {"familia": c["familia"], "arquivos": list(dict.fromkeys([c["arquivo"], k["arquivo"]])), "caixa": props.get("caixa") or baixa,
                "chave": k["familia"], "peso": c["peso"], "classe": k["classe"]}
    f = dict((fontes or dados_grande()["fontes_por_modelo"])[modelo])
    if modelo == "legenda_cinema":
        peso = int(props.get("peso", 400))
        f["arquivos"] = ["Inter-Light.otf" if peso == 300 else "Inter-Regular.otf"]
        f["peso"] = peso
    elif modelo == "legenda_cinetica":
        f["peso"] = 900
    else:
        f["peso"] = 400
    return f


def escrever_estilos_kit(medidas: dict | None = None, pasta: pathlib.Path | None = None) -> list[dict]:
    """Grava os estilos novos do `acervo_grande.json` como DADOS do kit (um .json por estilo, com ficha, tipografia e
    contraste medido). Estilo que não chega a 4,5:1 em nenhum dos dois fundos não é gravado. Nunca sobrescreve estilo que
    não foi gravado por aqui (os 9 da onda 5 ficam como estão)."""
    d = dados_grande()
    tip = dados_tipografia()
    novos = {e["id"] for e in tip["legendas"]}
    todos = d["legendas"] + tip["legendas"]
    pasta = pasta or pasta_estilos_kit()
    medidas = medidas or medir_contraste_legendas(todos)
    res = []
    for ident, ass in tip["assuntos_antigos"].items():      # 22/12: os da onda 5 (fora do acervo_grande.json) ganham só o assunto
        arq = pasta / f"{ident}.json"
        if arq.exists() and ident not in medidas:
            dd = json.loads(arq.read_text(encoding="utf-8"))
            dd["ficha"] = {**dd["ficha"], **ass}
            arq.write_text(json.dumps(dd, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for e in todos:
        if e["id"] not in medidas:
            continue
        m = medidas[e["id"]]
        arq = pasta / f"{e['id']}.json"
        if arq.exists() and "contraste" not in (json.loads(arq.read_text(encoding="utf-8")).get("ficha") or {}):
            raise ValueError(f"{arq.name} já existe e não é deste gerador; escolha outro id")
        fundo = fundo_do_estilo(m)
        if fundo is None:
            arq.unlink(missing_ok=True)
            res.append({"id": e["id"], "fora": f"contraste {m['claro']} no claro e {m['escuro']} no escuro (mínimo {CONTRASTE_MIN})"})
            continue
        ficha = {**e["ficha"], **tip["assuntos_antigos"].get(e["id"], {})}
        et = list(ficha["etiquetas"])
        if ROTULO_FUNDO[fundo] not in et:
            et.append(ROTULO_FUNDO[fundo])
        ficha.update({"etiquetas": et[:12], "fundo": fundo, "tipografia": tipografia(e["modelo"], e["props"], d["fontes_por_modelo"]),
                      "contraste": {"claro": m["claro"], "escuro": m["escuro"], "fundo_claro": FUNDO_CLARO, "fundo_escuro": FUNDO_ESCURO,
                                    "minimo": CONTRASTE_MIN, "medido_em": DATA_TIPOGRAFIA if e["id"] in novos else DATA, "metodo": METODO_CONTRASTE}})
        arq.write_text(json.dumps({"modelo": e["modelo"], "props": e["props"], "ficha": ficha}, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8")
        res.append({"id": e["id"], "fundo": fundo, "claro": m["claro"], "escuro": m["escuro"]})
    return res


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


def _etiquetas_lut(base: list[str], meta: dict, familias: dict) -> list[str]:
    out: list[str] = []
    for t in list(base) + [familias[meta["familia"]], meta["forca"], *meta["usos"]]:
        if t not in out:
            out.append(t)
    return out[:12]


def _descricao_video(desc: str) -> str:
    txt = f"Vídeo de 2 s em laço. {desc}"
    return txt if len(txt) <= 160 else txt[:157].rsplit(" ", 1)[0] + "…"


def gerar(saida: pathlib.Path, *, so: set[str] | None = None, tamanho_lut: int = 33, video: bool = True,
          conjunto: str = "base") -> dict:
    """Gera os arquivos e o `indice.json` em `saida/acervo/`. Devolve o índice. `conjunto="base"`: o lote da onda 5 (12 filtros,
    12 texturas); `conjunto="grande"`: base + acervo grande, com a prova de pele em todo filtro (o que estraga pele fica fora e vai
    para `relatorio`, que também sai em `saida/relatorio-acervo.json`)."""
    if conjunto not in ("base", "grande"):
        raise ValueError("conjunto deve ser base ou grande")
    grande = conjunto == "grande"
    d = dados_grande() if grande else {}
    raiz = saida / "acervo"
    if raiz.exists():
        shutil.rmtree(raiz)
    for pasta in ("luts", "texturas", "legendas"):
        (raiz / pasta).mkdir(parents=True, exist_ok=True)
    ind: dict = {"versao": 6 if grande else 5, "gerado_em": DATA, "origem": "motor/ferramentas/acervo_gerar.py",
                 "luts": [], "texturas": [], "legendas": []}
    rel: dict = {"conjunto": conjunto, "luts_fora": [], "pele": {}}
    quer = (lambda k: so is None or k in so)

    if quer("luts"):
        ids = list(LOOKS) + (list(LOOKS_GRANDE) if grande else [])
        for ident in ids:
            titulo, clima, et, desc = (LOOKS[ident][:4] if ident in LOOKS else LOOKS_GRANDE[ident][:4])
            texto = gerar_cube(ident, tamanho_lut)
            item = {"id": ident, "titulo": titulo, "arquivo": f"luts/{ident}.cube", "licenca": LIC, "clima": clima,
                    "etiquetas": et, "descricao": desc, "intensidade": 1.0}
            if grande:
                meta = meta_do_look(ident)
                m = medir_pele(ler_cube(texto if tamanho_lut >= 17 else gerar_cube(ident, 33)))
                ok, motivo = pele_ok(m, meta["familia"])
                rel["pele"][ident] = {**m, "passa": ok, "motivo": motivo}
                if not ok:
                    rel["luts_fora"].append({"id": ident, "motivo": motivo})
                    continue
                item.update({"etiquetas": _etiquetas_lut(et, meta, d["familias_lut"]), "intensidade": d["forca_intensidade"][meta["forca"]],
                             "ambiente": "uso: " + ", ".join(meta["usos"]), **meta, "pele": m})
            arq = raiz / "luts" / f"{ident}.cube"
            arq.write_text(texto, encoding="utf-8")
            item["sha256"] = _sha(arq)
            ind["luts"].append(item)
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
        if grande:
            for k, spec in enumerate(d["texturas"]):
                base = {"licenca": LIC, "categoria": spec["categoria"], "mistura": spec["mistura"]}
                arq = raiz / "texturas" / f"{spec['id']}.png"
                _png(GERADORES[spec["g"]](np.random.default_rng(2600 + k), **spec["p"]), arq)
                ind["texturas"].append({"id": spec["id"], "titulo": spec["titulo"], "arquivo": f"texturas/{arq.name}", "sha256": _sha(arq),
                                        **base, "etiquetas": spec["etiquetas"], "descricao": spec["descricao"]})
                if video and spec.get("video"):
                    vid = f"{spec['id']}-loop"
                    arq = raiz / "texturas" / f"{vid}.mp4"
                    gerar_video_grande(spec, arq, 7100 + k)
                    et = [e for e in spec["etiquetas"] if e not in ("movimento", "laco")][:10] + ["movimento", "laco"]
                    ind["texturas"].append({"id": vid, "titulo": f"{spec['titulo']} (vídeo)", "arquivo": f"texturas/{arq.name}",
                                            "sha256": _sha(arq), **base, "etiquetas": et, "descricao": _descricao_video(spec["descricao"])})
    if quer("legendas"):
        for js in sorted(pasta_estilos_kit().glob("*.json")):
            dd = json.loads(js.read_text(encoding="utf-8"))
            ficha = dd.get("ficha") or {}
            arq = raiz / "legendas" / js.name
            arq.write_text(json.dumps({"modelo": dd["modelo"], "props": dd["props"]}, ensure_ascii=False, indent=1), encoding="utf-8")
            item = {"id": js.stem, "titulo": ficha.get("titulo") or js.stem, "arquivo": f"legendas/{arq.name}",
                    "sha256": _sha(arq), "licenca": LIC, "clima": ficha.get("clima"),
                    "etiquetas": ficha.get("etiquetas") or [], "descricao": ficha.get("descricao")}
            if grande:
                item.update({k: ficha[k] for k in ("fundo", "tipografia", "contraste") if k in ficha})
            item.update({k: ficha[k] for k in ("serve", "nao_serve") if k in ficha})     # 22/12: em que assunto o estilo entra
            ind["legendas"].append(item)
    (raiz / "indice.json").write_text(json.dumps(ind, ensure_ascii=False, indent=1), encoding="utf-8")
    if grande:
        (saida / "relatorio-acervo.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
    ind["_relatorio"] = rel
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


def previa_luts(foto: pathlib.Path, ids: list[str], destino: pathlib.Path, tamanho: int = 33) -> pathlib.Path:
    """Folha de prova: a foto original e os filtros `ids` aplicados pelo .cube, com uma tira de tons de pele embaixo de cada
    um (antes em cima, depois embaixo)."""
    from PIL import Image, ImageDraw, ImageFont
    from motor import config
    img = np.asarray(Image.open(foto).convert("RGB")).astype(float) / 255
    h, w = img.shape[:2]
    pele = tons_de_pele()
    pele = pele[np.argsort(-lab(pele)[:, 0])]
    tiras = int(h * 0.14)
    folha = Image.new("RGB", ((w + 12) * (len(ids) + 1) + 12, h + tiras + 64), (18, 18, 18))
    try:
        fonte = ImageFont.truetype(str(config.KIT / "assets" / "fonts" / "static_InterMedium.ttf"), 22)
    except OSError:
        fonte = ImageFont.load_default()
    desenho = ImageDraw.Draw(folha)
    for j, ident in enumerate(["original", *ids]):
        if ident == "original":
            out, pp = img, pele
        else:
            tab = ler_cube(gerar_cube(ident, tamanho))
            out, pp = aplicar_tabela(tab, img), aplicar_tabela(tab, pele)
        x0 = 12 + j * (w + 12)
        folha.paste(Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)), (x0, 52))
        bw = w / len(pele)
        for k in range(len(pele)):
            for linha, cor in ((0, pele[k]), (1, pp[k])):
                desenho.rectangle([x0 + int(k * bw), 52 + h + 6 + linha * (tiras // 2), x0 + int((k + 1) * bw),
                                   52 + h + 6 + (linha + 1) * (tiras // 2) - 2], fill=tuple(int(v * 255) for v in np.clip(cor, 0, 1)))
        desenho.text((x0, 14), ident, fill=(240, 240, 240), font=fonte)
    destino.parent.mkdir(parents=True, exist_ok=True)
    folha.save(destino)
    return destino


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", default="/tmp/claude-0/acervo-grande")
    ap.add_argument("--conjunto", choices=("base", "grande"), default="grande")
    ap.add_argument("--so", default=None, help="luts,texturas,legendas")
    ap.add_argument("--tamanho", type=int, default=33, help="LUT_3D_SIZE (33)")
    ap.add_argument("--sem-video", action="store_true")
    ap.add_argument("--estilos-kit", action="store_true", help="mede o contraste e grava os estilos de legenda novos no kit, e sai")
    ap.add_argument("--previa", default=None, help="foto com pessoa: grava saida/previa-luts.png com 3 filtros e a tira de pele")
    ap.add_argument("--previa-luts", default="teal-laranja-blockbuster,filme-k-retrato,varejo-vibrante")
    a = ap.parse_args(argv)
    saida = pathlib.Path(a.saida)
    if a.estilos_kit:
        res = escrever_estilos_kit(pasta=None)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if a.previa:
        print(previa_luts(pathlib.Path(a.previa), a.previa_luts.split(","), saida / "previa-luts.png", a.tamanho))
        return 0
    ind = gerar(saida, so=set(a.so.split(",")) if a.so else None, tamanho_lut=a.tamanho, video=not a.sem_video, conjunto=a.conjunto)
    erros = conferir(saida / "acervo")
    if erros:
        print("problemas:\n  " + "\n  ".join(erros))
        return 1
    nome = "grande" if a.conjunto == "grande" else "onda5"
    z = zipar(saida / "acervo", saida / f"acervo-{nome}-{DATA}.zip")
    rel = ind["_relatorio"]
    print(json.dumps({"zip": str(z), "bytes": z.stat().st_size, "mb": round(z.stat().st_size / 1e6, 1),
                      "luts": len(ind["luts"]), "texturas": len(ind["texturas"]),
                      "texturas_video": sum(1 for t in ind["texturas"] if t["arquivo"].endswith(".mp4")),
                      "legendas": len(ind["legendas"]), "luts_fora_por_pele": rel["luts_fora"]}, ensure_ascii=False, indent=1))
    if z.stat().st_size > 300e6:
        print("ATENÇÃO: pacote acima de 300 MB")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
