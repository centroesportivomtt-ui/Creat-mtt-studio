"""Logo de cliente em vetor (09/12/2026): SVG e PDF aceitos e limpos, raster vetorizado, logo_100 aceita o vetorizado.

Regra do dono de 02/12: logo em vídeo só a partir do vetor, rasterizada no tamanho final ou maior, com fundo transparente.
"""
import io
import json
import shutil
import subprocess

import pytest
from PIL import Image, ImageDraw

from motor import config, marcas, marcas_vetor as V
from motor.etapas.qa import logo_100

SVG_MAU = b"""<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 100" onload="alert(1)">
  <style>@import url(https://mal.example/x.css); .a{fill:url(https://mal.example/p.svg#g)} .b{fill:url('#g')}</style>
  <defs><linearGradient id="g"><stop offset="0" stop-color="#f00"/></linearGradient></defs>
  <script>alert(2)</script>
  <foreignObject width="10" height="10"><div xmlns="http://www.w3.org/1999/xhtml">oi</div></foreignObject>
  <a href="javascript:alert(3)"><rect x="0" y="0" width="90" height="90" fill="url(#g)" onclick="alert(4)"/></a>
  <use xlink:href="https://mal.example/s.svg#x"/>
  <use href="#c"/>
  <circle id="c" cx="150" cy="50" r="40" fill="#1030a0" style="fill:url(https://mal.example/f)"/>
  <set attributeName="href" to="javascript:alert(5)"/>
</svg>"""


def _navegador_ok() -> bool:
    if not shutil.which("node"):
        return False
    r = subprocess.run(["node", "-e", "const p=require('./ferramentas/comum.cjs').playwright(); console.log(p.chromium ? 'ok' : '')"],
                       cwd=str(config.KIT), capture_output=True, text=True, timeout=60)
    return r.stdout.strip() == "ok"


NAVEGADOR = _navegador_ok()
precisa_navegador = pytest.mark.skipif(not NAVEGADOR, reason="sem o Chromium do kit nesta máquina")


def _jpeg_logo() -> bytes:
    im = Image.new("RGB", (1200, 600), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((50, 50, 550, 550), fill=(200, 20, 30))
    d.ellipse((200, 200, 400, 400), fill=(255, 255, 255))           # miolo do "O": tem de virar transparente
    d.rectangle((650, 150, 1150, 450), fill=(20, 40, 160))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return b.getvalue()


def _pdf_vetor() -> bytes:
    """PDF de uma página com dois retângulos em operadores de caminho (vetor de verdade), xref calculado."""
    corpo = b"1 0 0 rg 10 10 80 80 re f 0 0 1 rg 110 10 80 80 re f"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Contents 4 0 R>>",
            b"<</Length %d>>stream\n" % len(corpo) + corpo + b"\nendstream"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


@pytest.fixture()
def cli(dados, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.delenv("MOTOR_TOKEN", raising=False)
    from motor.api.app import criar
    return TestClient(criar())


def _arm():
    from motor.provedores import armazenamento_de
    return armazenamento_de(config.carregar())


# ---------------------------------------------------------------- limpeza do SVG
def test_svg_de_fora_sai_sem_script_foreignobject_href_externo_e_url_externa():
    limpo, w, h, rel = V.sanitizar_svg(SVG_MAU)
    t = limpo.decode()
    assert (w, h) == (200, 100) and rel["removidos"] >= 8
    for ruim in ("script", "foreignObject", "onload", "onclick", "javascript", "mal.example", "@import", "<set"):
        assert ruim not in t, ruim
    assert 'href="#c"' in t and "url(#g)" in t and "url('#g')" in t and "<circle" in t     # o que é interno fica


@pytest.mark.parametrize("corpo,frase", [
    (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x "a">]><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">&x;</svg>',
     "SVG com DOCTYPE ou ENTITY"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><image href="data:image/png;base64,iVBORw0KGgo="/></svg>',
     "o SVG embrulha uma imagem raster"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="1" height="1"/></svg>', "SVG sem tamanho"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><script>x</script></svg>', "o SVG não tem desenho"),
    (b"<html><svg", "não é um SVG válido"),
])
def test_svg_recusado_com_frase_do_dono(corpo, frase):
    with pytest.raises(V.ErroVetor) as e:
        V.sanitizar_svg(corpo)
    assert e.value.status == 422 and e.value.frase.startswith(frase)


@precisa_navegador
def test_api_svg_grava_vetor_limpo_e_png_2048_do_vetor(cli, dados):
    r = cli.post("/v1/marcas/super-kal/logo", content=SVG_MAU, headers={"content-type": "image/svg+xml"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["vetor"], j["w"], j["h"], j["alfa"]) == ("svg", 2048, 1024, True)
    base = dados / "armazenamento" / "marcas" / "super-kal"
    assert b"script" not in (base / "logo.svg").read_bytes() and not (base / "logo_original.png").exists()
    ficha = json.loads((base / "marca.json").read_text())["logo"]
    assert ficha["png_do_vetor"] and ficha["vetor"]["origem"] == "svg" and len(ficha["vetor"]["sha256"]) == 64
    g = cli.get("/v1/marcas/super-kal/logo/svg")
    assert g.status_code == 200 and g.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in g.headers["content-security-policy"] and g.headers["x-content-type-options"] == "nosniff"
    im = Image.open(io.BytesIO(cli.get("/v1/marcas/super-kal/logo").content))
    assert im.size == (2048, 1024) and im.getpixel((1536, 512))[3] == 255 and im.getpixel((5, 1015))[3] == 0
    assert cli.get("/v1/marcas").json()["marcas"][0]["medidas"]["vetor"] == "svg"


def test_api_jpeg_e_vetorizado_com_fundo_transparente(cli, dados):
    r = cli.post("/v1/marcas/Super Kal/logo", content=_jpeg_logo(), headers={"content-type": "image/jpeg"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["vetor"] == "vetorizado" and j["alfa"] is True and (j["w"], j["h"]) == (2048, 1024) and "aviso" not in j
    base = dados / "armazenamento" / "marcas" / "super-kal"
    svg = (base / "logo.svg").read_text()
    assert 'data-origem="vetorizado"' in svg and "<path" in svg
    assert (base / "logo_original.png").is_file()
    ficha = json.loads((base / "marca.json").read_text())["logo"]
    assert ficha["vetor"]["fundo_removido"] and ficha["vetor"]["fidelidade"]["ok"], ficha
    im = Image.open(base / "logo.png")
    assert im.getpixel((5, 5))[3] == 0                         # fundo branco do JPG saiu
    assert im.getpixel((512, 512))[3] == 0                     # miolo do "O" também (logo sobre vídeo não leva caixa)
    assert im.getpixel((512, 200))[:3] == pytest.approx((200, 20, 30), abs=6) and im.getpixel((512, 200))[3] == 255
    assert cli.post("/v1/marcas/super-kal/logo/apagar").status_code == 200
    assert not (base / "logo.svg").exists() and not (base / "logo_original.png").exists()


def test_fundo_colorido_que_ocupa_o_quadro_e_a_logo_nao_fundo():
    """Selo verde de ponta a ponta: não é fundo branco, fica opaco até o último pixel (sem borda semitransparente)."""
    r = V.vetorizar(Image.new("RGBA", (1000, 500), (0, 160, 60, 255)))
    im = Image.open(io.BytesIO(r["png"]))
    assert not r["fundo_removido"] and im.size == (2048, 1024) and im.getchannel("A").getextrema() == (255, 255)


@pytest.mark.skipif(not shutil.which("pdftocairo"), reason="sem pdftocairo nesta máquina")
def test_pdf_vetor_vira_svg_e_pdf_so_imagem_vira_vetorizado(monkeypatch):
    if NAVEGADOR:
        pr = marcas.preparar_logo(_pdf_vetor(), "application/pdf")
        assert pr["vetor"]["origem"] == "pdf" and pr["vetor"]["metodo"] == "pdftocairo" and b"<path" in pr["svg"]
    b = io.BytesIO()                                            # PDF que só embrulha uma foto: não é vetor, vira vetorizado
    Image.open(io.BytesIO(_jpeg_logo())).save(b, "PDF")
    pr = marcas.preparar_logo(b.getvalue(), "application/pdf")
    assert pr["vetor"]["origem"] == "vetorizado" and pr["vetor"]["pdf"].startswith("pdftocairo") and pr["original"]


def test_pdf_sem_conversor_no_servidor_diz_o_que_fazer(monkeypatch):
    monkeypatch.setattr(V.shutil, "which", lambda _n: None)
    with pytest.raises(marcas.ErroImagem) as e:
        marcas.preparar_logo(_pdf_vetor(), "application/pdf")
    assert e.value.status == 415 and "mande a logo em SVG" in e.value.frase


def test_tipo_errado_e_pdf_falso():
    with pytest.raises(marcas.ErroImagem) as e:
        marcas.preparar_logo(b"<svg", "image/gif")
    assert e.value.status == 415 and e.value.frase == marcas.FRASE_TIPO_LOGO
    with pytest.raises(marcas.ErroImagem) as e:
        marcas.preparar_logo(b"<html>", "application/pdf")
    assert e.value.status == 422


# ---------------------------------------------------------------- conferência
class _Fontes:
    def __init__(self, arm):
        self.arm = arm

    def arquivo_qualquer(self, k):
        return self.arm.caminho_local(k)


class _C:
    def __init__(self, arm):
        self.fontes = _Fontes(arm)
        self.edl = {"motion": [{"id": "fe", "modelo": "fecho_logo", "de": 0.2, "ate": 3.0,
                                "props": {"logo_cliente": "marcas/super-kal/logo.png", "alturaCliente": 430}}]}


def test_logo_100_aceita_o_vetorizado_e_reprova_png_sem_ficha_ou_trocado(dados):
    arm = _arm()
    marcas.gravar_logo(arm, "super-kal", _jpeg_logo(), "image/jpeg")
    c = _C(arm)
    r = logo_100.checar(c)
    cli = [x for x in r["valor"] if x["logo"] == "logo.png"]
    assert r["ok"], r["detalhe"]
    assert cli[0]["vetor"] and cli[0]["origem"] == "vetorizado" and cli[0]["ampliacao"] <= 1.0
    assert "vetorizado a partir do PNG" in r["detalhe"]
    # PNG trocado à mão depois do cadastro (sha256 não bate com a ficha): volta a ser raster e reprova
    Image.new("RGBA", (600, 300), (1, 2, 3, 255)).save(arm.caminho_local("marcas/super-kal/logo.png"))
    r = logo_100.checar(c)
    assert not r["ok"] and "não vetor" in r["detalhe"]
    # logo antiga (só PNG, sem logo.svg nem ficha de vetor): reprova como antes
    arm.apagar("marcas/super-kal/logo.svg")
    assert not logo_100.checar(c)["ok"]


# ---------------------------------------------------------------- caso real (09/12): Super Kal com logo.png antiga no volume
def _logo_antiga(arm, slug="super-kal"):
    """Como estava no volume antes de 09/12: logo.png normalizado e ficha sem vetor; nenhum logo.svg."""
    png, w, h, alfa = marcas.validar_imagem(_jpeg_logo(), "image/jpeg")
    arm.gravar_bytes(f"marcas/{slug}/logo.png", png)
    arm.gravar_json(f"marcas/{slug}/marca.json", {"slug": slug, "nome": "Super Kal", "mascote": {},
                                                  "logo": {"sha256": "x", "w": w, "h": h, "alfa": alfa, "enviado_em": "2026-11-27T10:00:00Z"}})


def _resolver_com_marca(tmp_path, existe):
    from test_onda4_tom_sala import TRILHAS, Loja, _material, catalogo, direcao, resolvedor
    a, b = _material(tmp_path, a_com_equipe=False)
    cat, _ = catalogo.montar([a, b], {"texto": "reel"}, "p_t")
    return resolvedor.resolver(direcao(), cat, [a, b], Loja().modelo("evento-reel"), TRILHAS, marca_existe=existe, cliente="Super Kal")


def test_logo_png_antiga_vira_svg_no_uso_e_a_conferencia_passa(tmp_path, dados):
    from motor.etapas import armazem_b
    from motor.etapas import direcao as DIR
    arm = _arm()
    _logo_antiga(arm)
    # antes: EDL com logo_cliente PNG reprova (o caso do ar)
    c = _C(arm)
    assert not logo_100.checar(c)["ok"]
    existe = DIR.marca_existe(armazem_b.Armazem(dados=dados, provedor=arm))
    edl = _resolver_com_marca(tmp_path, existe)
    fecho = next(m for m in edl["motion"] if m["modelo"] == "fecho")["props"]
    # 15/12 (onda 2, decisão do dono): em peça de cliente a logo vetorial dele é a do fecho (props.logo), sem a creat ao lado
    assert fecho["logo"] == "marcas/super-kal/logo.svg" and "logo_cliente" not in fecho
    assert any(lg["chave"] == "marcas/super-kal/logo.svg" for lg in edl["qa"]["logos"])
    base = dados / "armazenamento" / "marcas" / "super-kal"
    assert 'data-origem="vetorizado"' in (base / "logo.svg").read_text() and (base / "logo_original.png").is_file()
    sha = (base / "logo.svg").read_bytes()
    assert marcas.garantir_vetor(arm, "super-kal") == "marcas/super-kal/logo.svg" and (base / "logo.svg").read_bytes() == sha  # idempotente
    c.edl = {"motion": [m for m in edl["motion"] if m["modelo"] == "fecho"], "qa": {"logos": [], "riscos": edl["qa"]["riscos"]}}
    r = logo_100.checar(c)
    assert r["ok"] and "vetorizado a partir do PNG" in r["detalhe"], r["detalhe"]
    # o EDL antigo (logo.png) também passa agora: o PNG foi redesenhado do vetor e a ficha confere
    assert logo_100.checar(_C(arm))["ok"]


def test_sem_vetor_possivel_o_fecho_sai_sem_a_logo_e_a_conferencia_so_avisa(tmp_path, dados, monkeypatch):
    from motor.etapas import armazem_b
    from motor.etapas import direcao as DIR
    arm = _arm()
    _logo_antiga(arm)

    def quebra(_png):
        raise RuntimeError("sem ferramenta")
    monkeypatch.setattr(marcas, "_do_raster", quebra)
    edl = _resolver_com_marca(tmp_path, DIR.marca_existe(armazem_b.Armazem(dados=dados, provedor=arm)))
    # 15/12 (onda 2): sem vetor, o fecho do cliente vira cartão só de texto (o `fecho` sem logo desenharia a da creat); a
    # direção para antes de montar e pede o arquivo (direcao.parar_sem_logo, em test_onda2_fechamento.py)
    camada = next(m for m in edl["motion"] if m["id"] == "fecho")
    fecho = camada["props"]
    assert camada["modelo"] == "cartao_tipo"
    assert "logo_cliente" not in fecho and all("marcas/" not in lg["chave"] for lg in edl["qa"]["logos"])
    assert any(x.startswith(marcas.AVISO_SO_PNG) for x in edl["origem"]["avisos"])
    c = _C(arm)
    c.edl = {"motion": [m for m in edl["motion"] if m["modelo"] == "fecho"], "qa": edl["qa"], "origem": edl["origem"]}
    r = logo_100.checar(c)
    assert r["ok"] and r["aviso"].startswith(marcas.AVISO_SO_PNG) and "mande o SVG" in r["detalhe"]


# ---------------------------------------------------------------- revisão de segurança 09/12: ReDoS, memória, 500 em vez de 422
def _rapido(fn, teto=1.0):
    import time
    t = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t
    assert dt < teto, f"{dt:.2f}s"
    return out


def test_url_sem_fecho_com_muitos_espacos_e_style_de_1mb_nao_travam():
    """Antes: `url(` + espaços sem `)` era quadrático na regex (40 KB = 3,6 s segurando o GIL)."""
    atributo = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><rect width="9" height="9" style="x:url(' + \
        b" " * 200_000 + b'"/></svg>'
    limpo, *_ = _rapido(lambda: V.sanitizar_svg(atributo))
    assert b"url(" not in limpo and b"<rect" in limpo                     # atributo acima de 64 KB sai inteiro
    bloco = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><style>.a{fill:url(' + b" " * 1_000_000 + \
        b'</style><rect width="9" height="9"/></svg>'
    limpo, *_ = _rapido(lambda: V.sanitizar_svg(bloco))
    assert b"<style" not in limpo and b"<rect" in limpo
    # abaixo do teto de 64 KB a varredura em si também é linear (o teto é defesa extra, não o conserto)
    for v in ("x:url(" + " " * 60_000, "url(" * 15_000, "x:url(#" + "a" * 60_000):
        novo, mudou = _rapido(lambda v=v: V._trocar_urls_externos(v), 0.2)
        assert mudou and "url(" not in novo
    assert V._trocar_urls_externos("fill:url( '#g' ) ; stroke:URL(https://mal/x)") == ("fill:url( '#g' ) ; stroke:none", True)


def test_svg_de_muitos_elementos_e_recusado_durante_a_leitura_sem_subir_a_arvore():
    import tracemalloc
    corpo = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">' + b"<g/>" * 500_000 + b"</svg>"   # 2 MB
    corpo = corpo[: V.LIMITE_SVG_ENTRADA - 6] + b"</svg>"
    tracemalloc.start()
    try:
        with pytest.raises(V.ErroVetor) as e:
            _rapido(lambda: V.sanitizar_svg(corpo))
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert e.value.status == 422 and "complexo demais" in e.value.frase
    assert pico < 60 * 1024 * 1024, pico
    with pytest.raises(marcas.ErroImagem) as e:                         # 8 MB de <g/>: nem chega ao parser
        _rapido(lambda: marcas.preparar_logo(b'<svg xmlns="http://www.w3.org/2000/svg">' + b"<g/>" * 2_000_000, "image/svg+xml"))
    assert e.value.status == 413 and e.value.frase == V.FRASE_SVG_GRANDE


def test_pdf_que_gera_svg_acima_de_8mb_cai_no_raster(tmp_path, monkeypatch):
    def rodar(cmd, cwd, timeout=90):
        (cwd / "out.svg").write_bytes(b"<svg/>" + b" " * (V.LIMITE_SVG_PDF + 1))
        return True
    monkeypatch.setattr(V, "_rodar", rodar)
    monkeypatch.setattr(V.shutil, "which", lambda n: "/bin/" + n if n == "pdftocairo" else None)
    monkeypatch.setattr(V, "pdf_para_png", lambda pasta: (b"PNG", "pdftocairo-png"))
    assert V.pdf_para_svg(_pdf_vetor()) == (None, b"PNG", "pdftocairo-png")


@pytest.mark.parametrize("corpo,frase", [
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">' + b"<g>" * 5000 + b'<rect width="1" height="1"/>' +
     b"</g>" * 5000 + b"</svg>", "SVG com grupos dentro de grupos"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 inf inf"><rect width="1" height="1"/></svg>', "SVG sem tamanho"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 nan 1"><rect width="1" height="1"/></svg>', "SVG sem tamanho"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" width="1e999" height="1e999"><rect width="1" height="1"/></svg>',
     "SVG sem tamanho"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1e300 1e300"><rect width="1" height="1"/></svg>',
     "SVG com tamanho fora do normal"),
])
def test_svg_hostil_vira_422_com_frase_nunca_500(corpo, frase):
    with pytest.raises(marcas.ErroImagem) as e:
        marcas.preparar_logo(corpo, "image/svg+xml")
    assert e.value.status == 422 and e.value.frase.startswith(frase), e.value.frase
    with pytest.raises(V.ErroVetor):
        V.tamanho_saida(float("inf"), float("inf"), 2048)


def test_erro_inesperado_do_svg_vira_422(monkeypatch):
    def estoura(*_a, **_k):
        raise RecursionError("maximum recursion depth exceeded")
    monkeypatch.setattr(V, "sanitizar_svg", estoura)
    with pytest.raises(marcas.ErroImagem) as e:
        marcas.preparar_logo(SVG_MAU, "image/svg+xml")
    assert e.value.status == 422 and "exporte de novo" in e.value.frase


def test_api_svg_hostil_e_422_e_svg_servido_sem_executar(cli, dados):
    r = cli.post("/v1/marcas/super-kal/logo", content=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 inf inf">'
                 b'<rect width="1" height="1"/></svg>', headers={"content-type": "image/svg+xml"})
    assert r.status_code == 422 and "SVG sem tamanho" in r.json()["detail"]
    _arm().gravar_bytes(marcas.chave_logo_svg("super-kal"), V.sanitizar_svg(SVG_MAU)[0])
    g = cli.get("/v1/marcas/super-kal/logo/svg")
    assert g.status_code == 200 and g.headers["content-type"].startswith("image/svg+xml")
    assert g.headers["content-security-policy"] == "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    assert g.headers["x-content-type-options"] == "nosniff" and g.headers["content-disposition"].startswith("inline")
    assert b"script" not in g.content
