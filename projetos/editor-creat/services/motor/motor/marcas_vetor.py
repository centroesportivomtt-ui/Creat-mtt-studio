"""Logo de cliente em VETOR (09/12/2026): regra do dono de 02/12 ("logo em vídeo só a partir do vetor, SVG/PDF, rasterizada no
tamanho final ou maior, com fundo transparente; nunca PNG pequeno ampliado").

Quatro peças, todas usadas por `motor/marcas.py`:

- `sanitizar_svg`: o SVG vem de fora (cliente, site, e-mail). Sai script, foreignObject, iframe/embed/object, atributo on*,
  href que não é âncora interna (#id), url() externo em atributo e em <style>, @import e SMIL que mexe em href. DOCTYPE e
  ENTITY são recusados antes do parser (XXE, bomba de entidades). SVG que só embrulha uma imagem raster (data:image/png) é
  recusado: é o "PNG pequeno ampliado" disfarçado de vetor.
- `pdf_para_svg`: pdftocairo -svg, depois mutool; sem conversor de vetor, rasteriza a página em 4096 px com fundo
  transparente e a logo segue pelo caminho do raster (vetorizada). PDF que só traz imagem também cai no raster.
- `vetorizar`: logo enviada só em PNG/JPG vira SVG, marcado `data-origem="vetorizado"`. potrace (por camada de cor) se o
  binário existir, vtracer se o pacote existir, e o traçador da casa em OpenCV (já é dependência do motor) como chão.
  Fundo chapado de JPG (a borda quase toda de uma cor) vira transparente.
- `rasterizar_svg`: o PNG que o fecho usa hoje sai DO VETOR, no lado de 2048 px (o maior uso na tela é 1080 px), pelo
  Chromium do kit (o mesmo navegador que desenha o overlay), com a rede bloqueada e o SVG dentro de <img> (modo seguro: nem
  script nem recurso externo, mesmo que algo escape da limpeza).
"""
from __future__ import annotations

import io
import pathlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
LIMITE_ELEMENTOS = 50_000
LADO_PDF = 4096
_PROIBIDOS = {"script", "foreignobject", "iframe", "embed", "object", "audio", "video", "canvas", "handler", "listener",
              "frame", "frameset", "applet", "base", "link", "meta"}
_SMIL = {"set", "animate", "animatetransform", "animatemotion", "animatecolor"}
_RE_URL_EXTERNO = re.compile(r"url\(\s*(?!['\"]?\s*#)[^)]*\)", re.I)
_RE_IMPORT = re.compile(r"@import[^;]*;?", re.I)
_RE_NUM = re.compile(r"^\s*([0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)\s*(px)?\s*$", re.I)

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


class ErroVetor(ValueError):
    """Recusa com status HTTP e frase para o dono (marcas.py converte em ErroImagem)."""

    def __init__(self, status: int, frase: str, codigo: str = ""):
        super().__init__(frase)
        self.status = status
        self.frase = frase
        self.codigo = codigo


def _local(nome: str) -> str:
    return nome.rsplit("}", 1)[-1].lower()


def _href_ok(v: str) -> bool:
    return v.strip().startswith("#")


# ---------------------------------------------------------------- limpeza
def sanitizar_svg(dados: bytes) -> tuple[bytes, float, float, dict]:
    """bytes de fora -> (svg limpo, largura, altura, relatório {removidos: n}). Imagem raster embutida: ErroVetor codigo
    "raster_embutido" (o PDF usa isso para cair no caminho do raster)."""
    if dados.startswith(b"\xef\xbb\xbf"):
        dados = dados[3:]
    cabeca = dados[:4096].lower()
    if b"<!doctype" in dados.lower() or b"<!entity" in cabeca or b"<!entity" in dados.lower():
        raise ErroVetor(422, "SVG com DOCTYPE ou ENTITY não é aceito: exporte o SVG de novo (Illustrator, Inkscape ou Figma)")
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ErroVetor(422, "não é um SVG válido") from e
    try:
        raiz = ET.fromstring(texto, parser=ET.XMLParser())
    except ET.ParseError as e:
        raise ErroVetor(422, "não é um SVG válido") from e
    if _local(raiz.tag) != "svg":
        raise ErroVetor(422, "não é um SVG válido")
    rel = {"removidos": 0}
    n = 0
    for el in raiz.iter():
        n += 1
        if n > LIMITE_ELEMENTOS:
            raise ErroVetor(422, "SVG complexo demais: mande a logo com menos elementos")
    _limpar(raiz, rel)
    w, h = _tamanho(raiz)
    if not any(_local(e.tag) not in ("svg", "defs", "title", "desc", "metadata", "style") for e in raiz.iter() if e is not raiz):
        raise ErroVetor(422, "o SVG não tem desenho nenhum depois da limpeza")
    limpo = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
    return limpo, w, h, rel


def _limpar(el, rel: dict) -> None:
    for filho in list(el):
        if not isinstance(filho.tag, str):           # comentário/instrução que algum parser deixou passar
            el.remove(filho)
            continue
        nome = _local(filho.tag)
        if nome in _PROIBIDOS:
            el.remove(filho)
            rel["removidos"] += 1
            continue
        if nome in _SMIL:
            alvo = (filho.get("attributeName") or "").lower()
            if "href" in alvo or alvo.startswith("on") or alvo in ("style", "src"):
                el.remove(filho)
                rel["removidos"] += 1
                continue
        if nome in ("image", "feimage"):
            href = filho.get("href") or filho.get(f"{{{XLINK_NS}}}href") or ""
            if href.strip().lower().startswith("data:image/") and nome == "image":
                raise ErroVetor(422, "o SVG embrulha uma imagem raster (PNG/JPG dentro do arquivo): mande o vetor de verdade, "
                                     "ou o PNG para o editor vetorizar", codigo="raster_embutido")
            if not _href_ok(href):
                el.remove(filho)
                rel["removidos"] += 1
                continue
        if nome == "style":
            t = filho.text or ""
            novo = _RE_URL_EXTERNO.sub("none", _RE_IMPORT.sub("", t))
            if novo != t:
                rel["removidos"] += 1
            filho.text = novo
        _limpar_atributos(filho, rel)
        _limpar(filho, rel)
    if el.tag and _local(el.tag) == "svg":
        _limpar_atributos(el, rel)


def _limpar_atributos(el, rel: dict) -> None:
    for k in list(el.attrib):
        nome, v = _local(k), el.attrib[k]
        ruim = (nome.startswith("on") or (nome == "href" and not _href_ok(v))
                or "javascript:" in v.lower().replace(" ", "") or (_RE_URL_EXTERNO.search(v) is not None))
        if nome == "style" and not ruim:
            novo = _RE_URL_EXTERNO.sub("none", _RE_IMPORT.sub("", v))
            if novo != v:
                el.attrib[k] = novo
                rel["removidos"] += 1
            continue
        if ruim:
            del el.attrib[k]
            rel["removidos"] += 1


def _tamanho(raiz) -> tuple[float, float]:
    vb = (raiz.get("viewBox") or "").replace(",", " ").split()
    if len(vb) == 4:
        try:
            w, h = float(vb[2]), float(vb[3])
            if w > 0 and h > 0:
                return w, h
        except ValueError:
            pass
    mw, mh = _RE_NUM.match(raiz.get("width") or ""), _RE_NUM.match(raiz.get("height") or "")
    if mw and mh and float(mw.group(1)) > 0 and float(mh.group(1)) > 0:
        return float(mw.group(1)), float(mh.group(1))
    raise ErroVetor(422, "SVG sem tamanho: exporte com viewBox (ou largura e altura em px)")


def tamanho_saida(w: float, h: float, lado: int) -> tuple[int, int]:
    r = lado / max(w, h)
    return max(1, round(w * r)), max(1, round(h * r))


# ---------------------------------------------------------------- PDF
def _rodar(cmd: list[str], cwd: pathlib.Path, timeout: int = 90) -> bool:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def pdf_para_svg(dados: bytes) -> tuple[bytes | None, bytes | None, str]:
    """PDF -> (svg bruto ou None, png 4096 com alfa ou None, ferramenta). Só a 1ª página. Nada de shell: lista de argumentos."""
    with tempfile.TemporaryDirectory(prefix="logo_pdf_") as d:
        pasta = pathlib.Path(d)
        (pasta / "in.pdf").write_bytes(dados)
        if shutil.which("pdftocairo") and _rodar(["pdftocairo", "-svg", "-f", "1", "-l", "1", "in.pdf", "out.svg"], pasta):
            if (pasta / "out.svg").is_file():
                return (pasta / "out.svg").read_bytes(), None, "pdftocairo"
        if shutil.which("mutool") and _rodar(["mutool", "convert", "-F", "svg", "-o", "out%d.svg", "in.pdf", "1"], pasta):
            for nome in ("out1.svg", "out.svg"):
                if (pasta / nome).is_file():
                    return (pasta / nome).read_bytes(), None, "mutool"
        png = pdf_para_png(pasta)
        if png is not None:
            return None, png[0], png[1]
    raise ErroVetor(415, "este servidor não tem conversor de PDF (pdftocairo ou mutool): mande a logo em SVG")


def pdf_para_png(pasta: pathlib.Path) -> tuple[bytes, str] | None:
    """Página 1 em 4096 px no lado maior, fundo transparente."""
    if shutil.which("pdftocairo") and _rodar(["pdftocairo", "-png", "-transp", "-singlefile", "-f", "1", "-l", "1",
                                              "-scale-to", str(LADO_PDF), "in.pdf", "pag"], pasta):
        if (pasta / "pag.png").is_file():
            return (pasta / "pag.png").read_bytes(), "pdftocairo-png"
    if shutil.which("mutool") and _rodar(["mutool", "draw", "-q", "-c", "rgba", "-w", str(LADO_PDF), "-h", str(LADO_PDF),
                                          "-o", "pag.png", "in.pdf", "1"], pasta):
        if (pasta / "pag.png").is_file():
            return (pasta / "pag.png").read_bytes(), "mutool-png"
    return None


# ---------------------------------------------------------------- vetorizar raster
def remover_fundo(rgba):
    """Raster sem alfa (JPG, PNG chapado) com fundo BRANCO (~90% da borda quase branca): o branco vira transparente na imagem
    toda, miolo das letras inclusive (logo sobre o vídeo não leva caixa). Fundo de outra cor fica: um selo que ocupa o
    quadro inteiro É a logo, não fundo. Devolve (imagem, removido?)."""
    import numpy as np
    a = np.asarray(rgba).copy()
    if a[..., 3].min() < 250:
        return rgba, False
    borda = np.concatenate([a[0, :, :3], a[-1, :, :3], a[:, 0, :3], a[:, -1, :3]]).astype(np.int32)
    cor = np.median(borda, axis=0)
    perto = np.sqrt(((borda - cor) ** 2).sum(axis=1)) < 30
    if perto.mean() < 0.9 or cor.min() < 220:
        return rgba, False
    dist = np.sqrt(((a[..., :3].astype(np.int32) - cor) ** 2).sum(axis=2))
    # borda suave: até 30 é fundo; de 30 a 90 o alfa sobe (o serrilhado antialias do JPG não vira contorno claro)
    alfa = np.clip((dist - 30.0) / 60.0, 0.0, 1.0) * 255
    if (alfa >= 128).mean() < 0.005:                  # quase nada sobra: não era fundo, era a logo clara
        return rgba, False
    a[..., 3] = alfa.astype(np.uint8)
    from PIL import Image
    return Image.fromarray(a, "RGBA"), True


def _camadas(rgba, max_cores: int = 8):
    """Quantiza a logo em poucas cores (logo é chapada). -> (rótulos HxW com -1 no transparente, [(cor_hex, n_px)])."""
    import cv2
    import numpy as np
    a = np.asarray(rgba)
    opaco = a[..., 3] >= 128
    rot = np.full(opaco.shape, -1, np.int32)
    if not opaco.any():
        return rot, []
    px = a[..., :3][opaco]
    lab = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    unicas = np.unique(px[: 200_000], axis=0)
    k = int(min(max_cores, len(unicas)))
    if k <= 1:
        rot[opaco] = 0
        return rot, [("#%02x%02x%02x" % tuple(int(x) for x in px.mean(axis=0)), int(opaco.sum()))]
    rng = np.random.default_rng(7)
    amostra = lab[rng.choice(len(lab), size=min(len(lab), 120_000), replace=False)]
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(7)
    _, _, centros = cv2.kmeans(amostra, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    # junta centros quase iguais (ΔE < 10) e some com cor de serrilhado (< 0,3% dos pixels opacos)
    vivos = list(range(len(centros)))
    for i in range(len(centros)):
        for j in range(i):
            if j in vivos and i in vivos and np.linalg.norm(centros[i] - centros[j]) < 10:
                vivos.remove(i)
    c = centros[vivos]
    lab_rot = _mais_perto(lab, c)
    cont = np.bincount(lab_rot, minlength=len(c))
    grandes = [i for i in range(len(c)) if cont[i] >= 0.003 * len(lab)] or [int(np.argmax(cont))]
    c = c[grandes]
    lab_rot = _mais_perto(lab, c)
    rot[opaco] = lab_rot
    cores = []
    for i in range(len(c)):
        sel = px[lab_rot == i]
        cores.append(("#%02x%02x%02x" % tuple(int(round(x)) for x in sel.mean(axis=0)), int(len(sel))))
    return rot, cores


def _mais_perto(lab, centros):
    """argmin por centro (sem a matriz N x K x 3: 4 milhões de pixels não viram 400 MB)."""
    import numpy as np
    melhor = np.full(len(lab), np.inf, np.float32)
    idx = np.zeros(len(lab), np.int32)
    for i, c in enumerate(centros):
        d = ((lab - c) ** 2).sum(axis=1)
        m = d < melhor
        melhor[m], idx[m] = d[m], i
    return idx


def _poligonos_opencv(rot, cores):
    """Contorno suave por camada: a máscara sobe 4x (2x acima de 1024 px) com interpolação, é limiarizada e engorda 1 px
    (sem fresta entre cores vizinhas); contornos com buraco (RETR_CCOMP) e simplificados a 0,35 px da imagem original."""
    import cv2
    import numpy as np
    h, w = rot.shape
    s = 4 if max(w, h) <= 1024 else 2
    camadas = []
    ordem = sorted(range(len(cores)), key=lambda i: -cores[i][1])
    for i in ordem:
        m = (rot == i).astype(np.uint8) * 255
        up = cv2.resize(m, (w * s, h * s), interpolation=cv2.INTER_LINEAR)
        up = cv2.GaussianBlur(up, (0, 0), s * 0.5)
        _, up = cv2.threshold(up, 127, 255, cv2.THRESH_BINARY)
        up = cv2.dilate(up, np.ones((3, 3), np.uint8), iterations=1)
        cont, _ = cv2.findContours(up, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        polis = []
        for c in cont:
            if cv2.contourArea(c) < 2 * s * s:
                continue
            ap = (cv2.approxPolyDP(c, 0.35 * s, True).reshape(-1, 2).astype(np.float64) + 0.5) / s
            # encosta na borda do quadro: a logo que ocupa o quadro inteiro sai opaca até o último pixel
            ap[:, 0] = np.where(ap[:, 0] <= 1.0 / s, 0.0, np.where(ap[:, 0] >= w - 1.0 / s, float(w), ap[:, 0]))
            ap[:, 1] = np.where(ap[:, 1] <= 1.0 / s, 0.0, np.where(ap[:, 1] >= h - 1.0 / s, float(h), ap[:, 1]))
            if len(ap) >= 3:
                polis.append(ap)
        if polis:
            camadas.append((cores[i][0], polis))
    return camadas


def _svg_de_poligonos(camadas, w: int, h: int, metodo: str) -> bytes:
    partes = [f'<svg xmlns="{SVG_NS}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" data-origem="vetorizado" data-metodo="{metodo}">']
    for cor, polis in camadas:
        d = " ".join("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in p) + " Z" for p in polis)
        partes.append(f'<path fill="{cor}" fill-rule="evenodd" d="{d}"/>')
    partes.append("</svg>")
    return "\n".join(partes).encode("utf-8")


def desenhar_poligonos(camadas, w: int, h: int, lado: int):
    """Rasteriza as camadas do traçador no lado pedido, com antialias e alfa (sem navegador). -> PIL RGBA."""
    import cv2
    import numpy as np
    from PIL import Image
    W, H = tamanho_saida(w, h, lado)
    r = W / w
    cor_acc = np.zeros((H, W, 3), np.float32)
    alfa_acc = np.zeros((H, W), np.float32)
    shift = 4
    for cor, polis in camadas:
        m = np.zeros((H, W), np.uint8)
        pts = [np.round(p * r * (1 << shift)).astype(np.int32) for p in polis]
        cv2.fillPoly(m, pts, 255, lineType=cv2.LINE_AA, shift=shift)
        a = m.astype(np.float32) / 255.0
        rgb = np.array([int(cor[i:i + 2], 16) for i in (1, 3, 5)], np.float32)
        cor_acc = cor_acc * (1 - a[..., None]) + rgb * a[..., None]
        alfa_acc = a + alfa_acc * (1 - a)
    # cor_acc está pré-multiplicada pelo alfa acumulado: volta para cor reta
    reta = np.where(alfa_acc[..., None] > 1e-4, cor_acc / np.maximum(alfa_acc[..., None], 1e-4), 0)
    out = np.dstack([np.clip(reta, 0, 255), alfa_acc * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def _potrace(rot, cores, w: int, h: int) -> bytes | None:
    """potrace por camada de cor (o binário traça 1 bit); cada camada entra num <svg> aninhado com o viewBox dela, então o
    sistema de coordenadas do potrace (pt, y invertido no <g>) se encaixa sem conta nossa."""
    if not shutil.which("potrace") or not cores:
        return None
    import numpy as np
    from PIL import Image
    partes = [f'<svg xmlns="{SVG_NS}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" data-origem="vetorizado" data-metodo="potrace">']
    with tempfile.TemporaryDirectory(prefix="logo_potrace_") as d:
        pasta = pathlib.Path(d)
        for i in sorted(range(len(cores)), key=lambda k: -cores[k][1]):
            m = (rot == i)
            Image.fromarray(np.where(m, 0, 255).astype(np.uint8), "L").convert("1").save(pasta / "c.pbm")
            if not _rodar(["potrace", "c.pbm", "-b", "svg", "--flat", "-t", "2", "-O", "0.2", "-C", cores[i][0], "-o", "c.svg"], pasta):
                return None
            filho = ET.fromstring((pasta / "c.svg").read_bytes().decode("utf-8"))
            vb = filho.get("viewBox") or f"0 0 {w} {h}"
            corpo = "".join(ET.tostring(e, encoding="unicode") for e in filho if _local(e.tag) != "metadata")
            partes.append(f'<svg x="0" y="0" width="{w}" height="{h}" viewBox="{vb}" preserveAspectRatio="none">{corpo}</svg>')
    partes.append("</svg>")
    return "".join(partes).encode("utf-8")


def _vtracer(rgba) -> bytes | None:
    try:
        import vtracer  # type: ignore[import-not-found]
    except ImportError:
        return None
    b = io.BytesIO()
    rgba.save(b, "PNG")
    txt = vtracer.convert_raw_image_to_svg(b.getvalue(), img_format="png", colormode="color", hierarchical="stacked",
                                           mode="spline", filter_speckle=4, color_precision=6, layer_difference=16)
    return txt.encode("utf-8") if txt else None


def vetorizar(rgba, *, rasterizador=None) -> dict:
    """PIL RGBA (já normalizada) -> {"svg", "png" (2048 px, do vetor), "metodo", "fundo_removido", "fidelidade", "cores"}.
    potrace e vtracer dependem do navegador do kit para virar PNG; se qualquer passo deles falhar, o traçador OpenCV assume."""
    from PIL import Image
    rgba, fundo = remover_fundo(rgba)
    w, h = rgba.size
    rot, cores = _camadas(rgba)
    if not cores:
        raise ErroVetor(422, "a imagem é toda transparente (ou toda fundo): não há logo para vetorizar")
    out = None
    for nome, fazer in (("potrace", lambda: _potrace(rot, cores, w, h)), ("vtracer", lambda: _vtracer(rgba))):
        try:
            bruto = fazer()
            if not bruto:
                continue
            svg, sw, sh, _ = sanitizar_svg(bruto)
            png = (rasterizador or rasterizar_svg)(svg, sw, sh, 2048)
            out = {"svg": _marcar(svg, nome), "png": png, "metodo": nome}
            break
        except Exception:  # noqa: BLE001 - ferramenta opcional; o chão é o OpenCV
            out = None
    if out is None:
        camadas = _poligonos_opencv(rot, cores)
        svg, _, _, _ = sanitizar_svg(_svg_de_poligonos(camadas, w, h, "opencv"))
        im = desenhar_poligonos(camadas, w, h, 2048)
        b = io.BytesIO()
        im.save(b, "PNG", optimize=True)
        out = {"svg": svg, "png": b.getvalue(), "metodo": "opencv"}
    out["fundo_removido"] = fundo
    out["cores"] = len(cores)
    with Image.open(io.BytesIO(out["png"])) as im:
        out["fidelidade"] = fidelidade(rgba, im.convert("RGBA"))
    return out


def _marcar(svg: bytes, metodo: str) -> bytes:
    raiz = ET.fromstring(svg.decode("utf-8"))
    raiz.set("data-origem", "vetorizado")
    raiz.set("data-metodo", metodo)
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


def fidelidade(original, desenhado) -> dict:
    """O vetor desenhado bate com a logo enviada? IoU do alfa e erro médio de cor (0-255) onde os dois são opacos."""
    import numpy as np
    from PIL import Image
    d = np.asarray(desenhado.resize(original.size, Image.Resampling.LANCZOS)).astype(np.float32)
    o = np.asarray(original).astype(np.float32)
    ao, ad = o[..., 3] >= 128, d[..., 3] >= 128
    uniao = (ao | ad).sum()
    iou = float((ao & ad).sum() / uniao) if uniao else 1.0
    ambos = ao & ad
    erro = float(np.abs(o[..., :3][ambos] - d[..., :3][ambos]).mean()) if ambos.any() else 255.0
    return {"iou": round(iou, 3), "erro_cor": round(erro, 1), "ok": iou >= 0.95 and erro <= 14}


# ---------------------------------------------------------------- SVG -> PNG (Chromium do kit)
_JS = r"""
const fs = require('fs');
const pw = require('./ferramentas/comum.cjs').playwright();
(async () => {
  const [svgArq, outArq, w, h] = process.argv.slice(1);
  const W = +w, H = +h;
  const b = await pw.chromium.launch();
  try {
    const ctx = await b.newContext({ viewport: { width: W, height: H }, offline: true });
    const pg = await ctx.newPage();
    await pg.route('**/*', (r) => r.abort());
    const src = 'data:image/svg+xml;base64,' + fs.readFileSync(svgArq).toString('base64');
    await pg.setContent('<html><body style="margin:0;background:transparent"><img id="l" style="display:block;width:' + W +
      'px;height:' + H + 'px" src="' + src + '"></body></html>');
    await pg.locator('#l').evaluate((i) => i.decode());
    await pg.screenshot({ path: outArq, omitBackground: true, clip: { x: 0, y: 0, width: W, height: H } });
  } finally { await b.close(); }
})().catch((e) => { console.error(String(e).slice(0, 300)); process.exit(1); });
"""


def rasterizar_svg(svg: bytes, w: float, h: float, lado: int = 2048) -> bytes:
    """SVG limpo -> PNG RGBA com `lado` px no lado maior, pelo Chromium do kit. Levanta ErroVetor(503) sem navegador."""
    from motor import config
    W, H = tamanho_saida(w, h, lado)
    if not shutil.which("node"):
        raise ErroVetor(503, "não consegui desenhar o SVG neste servidor (sem o navegador do kit); tente de novo mais tarde")
    with tempfile.TemporaryDirectory(prefix="logo_svg_") as d:
        pasta = pathlib.Path(d)
        (pasta / "l.svg").write_bytes(svg)
        try:
            r = subprocess.run(["node", "-e", _JS, str(pasta / "l.svg"), str(pasta / "l.png"), str(W), str(H)],
                               cwd=str(config.KIT), capture_output=True, text=True, timeout=90)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ErroVetor(503, "não consegui desenhar o SVG neste servidor (o navegador do kit não respondeu)") from e
        if r.returncode != 0 or not (pasta / "l.png").is_file():
            raise ErroVetor(503, "não consegui desenhar o SVG neste servidor (o navegador do kit falhou)")
        return (pasta / "l.png").read_bytes()
