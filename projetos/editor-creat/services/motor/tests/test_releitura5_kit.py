"""Onda 5 (16/12/2026), frente do kit de grafismos e do acervo maior (docs/releitura-editor-2026-12-15.md, "Cada filme com a
sua cara").

Antes: o kit não tinha entrada de corte vertical, traço na palavra, número que corre por cima da cena nem produto do cliente na
palavra; a biblioteca não aceitava textura de papel, não tinha etiqueta nos tipos novos e não sabia listar por tipo para o prompt
do diretor; dois tetos errados recusavam estilo de legenda certo (chave da cinética de 330 px, largura da revelada em px); a
cinética pintava de vermelho qualquer corChave em #hex; e não havia acervo de filtros de cor, texturas nem estilos de legenda.
Estes testes falham no código antigo e passam no novo. Os de Chromium pulam sem node, Playwright ou o gsap instalado no kit."""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import zipfile

import numpy as np
import pytest
from motor import biblioteca as B
from motor import config

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"
NOVOS = ("corte_vertical", "marca_texto", "contador", "produto_palavra")
LIC = {"tipo": "propria", "fonte": "creat.MTT", "uso_comercial": True}


def _sem_chromium():
    if not shutil.which("node"):
        return "sem node"
    if not (KIT / "node_modules" / "gsap").exists():
        return "kit sem node_modules (npm ci --omit=dev em packages/kit)"
    return None


def _node(js: str, timeout: int = 180) -> dict:
    """Roda um trecho com a sessão do kit (ferramentas/comum.cjs) e devolve o JSON que ele imprime."""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=timeout, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def _avaliar(comp: dict, t: float, expr: str) -> dict:
    """Monta `comp` no player do kit, vai a `t` e avalia `expr` (corpo de função que devolve um objeto)."""
    js = f"""
const {{ abrir }} = require("./ferramentas/comum.cjs");
(async () => {{
  const s = await abrir({json.dumps(comp)}, {{ escala: 0.5 }});
  const r = await s.page.evaluate((t) => {{ window.__mk.seek(t); {expr} }}, {t});
  r.erros = s.erros;
  console.log(JSON.stringify(r));
  await s.fechar();
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    return _node(js)


def _comp(camadas, dur=4.0):
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "cor": "#0B0B0C", "camadas": camadas}


# ================================================================ (a) e (b): modelos novos registrados e com prova
def test_player_registra_os_quatro_modelos_novos():
    js = (KIT / "kit" / "player.js").read_text(encoding="utf-8")
    for m in NOVOS:
        assert (KIT / "kit" / "modelos" / f"{m}.js").exists(), m
        assert f'import {m} from "./modelos/{m}.js"' in js, m
    assert re.search(r"Object\.assign\(modelos, \{ corte_vertical, marca_texto, contador, produto_palavra \}\)", js)
    for m in NOVOS:
        assert (KIT / "cenas" / f"teste-{m.replace('_', '-')}.json").exists(), m


def test_blocos_de_fora_com_fonte_e_licenca_registradas_e_sem_remotion():
    lic = (KIT / "LICENCAS-blocos-de-fora.md").read_text(encoding="utf-8")
    readme = (KIT / "README.md").read_text(encoding="utf-8")
    for nome, url in (("corte_vertical", "21st.dev/@cnippet-dev/components/vertical-cut-reveal"),
                      ("marca_texto", "21st.dev/@uiable/components/text-highlight"),
                      ("contador", "21st.dev/@dillionverma/components/number-ticker")):
        src = (KIT / "kit" / "modelos" / f"{nome}.js").read_text(encoding="utf-8")
        assert url in src and url in lic and "MIT" in src, nome
        imports = "\n".join(ln for ln in src.splitlines() if ln.startswith("import "))
        assert not re.search(r"remotion|react|framer-motion", imports, re.I), nome      # só GSAP e as peças do kit
    assert lic.count("Permission is hereby granted") >= 3 and "Daniel Petho" in lic and "Magic UI" in lic
    assert "Blocos de fora (21st.dev)" in readme and "Remotion" in readme
    pkg = json.loads((KIT / "package.json").read_text(encoding="utf-8"))
    assert set(pkg["dependencies"]) == {"gsap", "three"}          # nenhuma dependência nova


def test_modelos_de_cliente_nao_mostram_a_creat():
    """Regra do dono: filme de cliente não mostra a creat.MTT. Nenhum texto, logo ou @ da casa no código dos modelos novos nem
    nos estilos de legenda (só comentário pode citar a regra)."""
    arquivos = [KIT / "kit" / "modelos" / f"{m}.js" for m in NOVOS] + [KIT / "kit" / "blocos_comum.js"]
    for arq in arquivos:
        codigo = "\n".join(ln.split("//")[0] for ln in arq.read_text(encoding="utf-8").splitlines())
        assert not re.search(r"creat\.?mtt|creat_mtt|@[a-z]|logo_|marca/|aba 71", codigo, re.I), arq.name
    for js in (KIT / "estilos" / "legendas").glob("*.json"):
        assert "creat" not in js.read_text(encoding="utf-8").lower(), js.name


@pytest.mark.parametrize("modelo,seletor", [("corte_vertical", ".mk-cv-u"), ("marca_texto", ".mk-mt-w"), ("contador", ".mk-ct-t"),
                                            ("produto_palavra", ".mk-pp-preco")])
def test_kit_checar_cena_de_prova_de_cada_modelo_novo(modelo, seletor):
    """(c) prova em quadros: zona segura, legenda clara, o que pousa fica parado e console limpo, quadro a quadro."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    cena = KIT / "cenas" / f"teste-{modelo.replace('_', '-')}.json"
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(cena)], capture_output=True, text=True, timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout and seletor in r.stdout
    assert "seguro" in r.stdout and "parado" in r.stdout and "legenda-clara" in r.stdout


def test_contador_corre_e_pousa_no_valor_exato_em_formato_brasileiro():
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    comp = _comp([{"id": "n", "modelo": "contador", "de": 0.2, "ate": 3.0,
                   "props": {"valor": 9.9, "inicio": 29.9, "casas": 2, "prefixo": "R$ ", "duracao": 1.0}}])
    meio = _avaliar(comp, 0.5, "return { t: document.querySelector('.mk-ct-t').textContent };")
    fim = _avaliar(comp, 1.5, "return { t: document.querySelector('.mk-ct-t').textContent };")
    assert fim["t"] == "R$ 9,90" and not fim["erros"]
    v = float(meio["t"].replace("R$", "").replace(".", "").replace(",", ".").strip())
    assert 9.9 < v < 29.9                                        # no meio da contagem, entre o início e o fim


def test_produto_palavra_fundo_transparente_sem_caixa_e_rotulo_inteiro(tmp_path):
    """(b) JPG de catálogo com fundo branco: o fundo vira alfa 0 por fora da garrafa (nada de retângulo), o rótulo creme encostado
    na borda do produto continua opaco (o recorte antigo por "branco >= 232" furava o rótulo) e o modo escolhido é "branco"."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    comp = _comp([{"id": "p", "modelo": "produto_palavra", "de": 0.2, "ate": 4.0,
                   "props": {"imagem": "assets/amostras/produto_garrafa_fundo_branco.jpg", "deriva": False, "brilho": False}}])
    modo = _avaliar(comp, 2.0, "return { modo: document.querySelector('.mk-pp-produto').dataset.recorte };")
    assert modo["modo"] == "branco" and not modo["erros"]
    arq = tmp_path / "p.json"
    arq.write_text(json.dumps(comp))
    r = subprocess.run(["node", str(KIT / "ferramentas" / "render.cjs"), str(arq), "--alfa", "png", "--quadros", "2", "--out", str(tmp_path / "q") + "/"],
                       capture_output=True, text=True, timeout=180, cwd=str(KIT))
    assert r.returncode == 0, r.stderr[-800:]
    from PIL import Image
    png = next((tmp_path / "q").glob("*.png"))
    a = np.asarray(Image.open(png).convert("RGBA"))
    assert a.shape[:2] == (1920, 1080)
    # caixa da imagem: escala min(0,62*1080/520, 0,36*1920/1000) = 0,6912 -> 359x691 centrada em (540, 768)
    esc = min(0.62 * 1080 / 520, 0.36 * 1920 / 1000)
    x0, y0 = 540 - 520 * esc / 2, 768 - 1000 * esc / 2
    px = lambda x, y: a[int(round(y0 + y * esc)), int(round(x0 + x * esc))]   # noqa: E731 - ponto da imagem original
    assert px(20, 150)[3] == 0                    # dentro da caixa da imagem, fora da garrafa: transparente (sem retângulo)
    assert px(480, 200)[3] == 0                   # ao lado do gargalo, longe da sombra
    assert px(150, 600)[3] > 240 and px(150, 600)[:3].min() > 200      # rótulo creme: opaco e claro
    assert px(110, 640)[3] > 240                  # rótulo encostado na borda do corpo: não vazou
    assert a[5, 5][3] == 0 and a[1900, 1075][3] == 0


def test_pagina_de_pdf_vira_png_para_o_produto(tmp_path):
    if not shutil.which("node"):
        pytest.skip("sem node")
    if not (shutil.which("pdftoppm") or pathlib.Path("/usr/local/bin/pdftoppm").exists()):
        pytest.skip("sem pdftoppm")
    # PDF mínimo escrito à mão: página 300x500 pt com um retângulo laranja (o produto) no meio
    conteudo = b"1 0.55 0.1 rg 80 120 140 260 re f"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 500] /Contents 4 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(conteudo) + conteudo + b"\nendstream"]
    pdf, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(pdf))
        pdf += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offs)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    (tmp_path / "c.pdf").write_bytes(pdf)
    out = tmp_path / "pg" / "p1.png"
    r = subprocess.run(["node", str(KIT / "ferramentas" / "pagina_pdf.cjs"), str(tmp_path / "c.pdf"), "--pagina", "1", "--out", str(out)],
                       capture_output=True, text=True, timeout=120, cwd=str(KIT))
    assert r.returncode == 0, r.stderr
    from PIL import Image
    im = Image.open(out).convert("RGB")
    assert max(im.size) == 2000 and im.size[1] > im.size[0]
    a = np.asarray(im)
    assert a[10, 10].min() > 240                                 # fundo branco da página (o modelo tira)
    assert a[im.size[1] // 2, im.size[0] // 2][0] > 200 and a[im.size[1] // 2, im.size[0] // 2][2] < 80   # o "produto" laranja


def test_legenda_cinetica_aceita_corchave_hex():
    """O estilo do acervo com chave ciano aparecia vermelho: qualquer corChave que não fosse "ambar" virava #E5231B."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    pal = [{"p": "o", "i": 0.2, "f": 0.3}, {"p": "*filme*", "i": 0.3, "f": 0.8}, {"p": "manda", "i": 0.8, "f": 1.2}]
    def chave(cor):
        comp = _comp([{"id": "l", "modelo": "legenda_cinetica", "de": 0, "ate": 2.0, "props": {"palavras": pal, "corChave": cor}}], 2.0)
        return _avaliar(comp, 1.0, "return { cor: getComputedStyle(document.querySelector('.mk-lc-k')).color };")["cor"]
    assert chave("#4FD1E8") == "rgb(79, 209, 232)"
    assert chave("ambar") == "rgb(245, 184, 77)" and chave(None) == "rgb(229, 35, 27)"


# ================================================================ biblioteca: papel, etiquetas, tetos e catálogo por tipo
def _png(p: pathlib.Path, w=1080, h=1920) -> pathlib.Path:
    from PIL import Image
    Image.new("RGB", (w, h), (230, 222, 205)).save(p)
    return p


def test_textura_de_papel_e_etiquetas_em_todo_tipo(tmp_path):
    f = B.conferir_ficha("textura", _png(tmp_path / "papel.png"), {"categoria": "papel", "etiquetas": ["Papel", " papel ", "Cartão  Creme"]})
    assert f["mistura"] == "multiply" and f["etiquetas"] == ["papel", "cartão creme"]
    cube = tmp_path / "x.cube"
    cube.write_text("LUT_3D_SIZE 2\n" + "\n".join(f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1)) + "\n")
    assert B.conferir_ficha("lut", cube, {"etiquetas": ["noite"]})["etiquetas"] == ["noite"]
    assert "etiquetas" not in B.conferir_ficha("lut", cube, {})                 # ficha antiga sem etiqueta continua valendo
    with pytest.raises(ValueError, match="etiquetas"):
        B.conferir_ficha("lut", cube, {"etiquetas": "noite"})
    # b-roll antigo com até 20 tags continua entrando (as 12 primeiras viram etiqueta)
    assert len(B.etiquetas_da_ficha({"tags": [f"t{i}" for i in range(20)]})) == B.ETIQUETAS_MAX


def test_tetos_das_props_de_legenda_batem_com_o_kit(tmp_path):
    def leg(d):
        p = tmp_path / "e.json"
        p.write_text(json.dumps(d))
        return B.conferir_legenda(p)
    assert leg({"modelo": "legenda_cinetica", "props": {"tamanhoChave": 330}})["props"]["tamanhoChave"] == 330   # padrão do kit
    assert leg({"modelo": "legenda_revelada", "props": {"largura": 760}})["props"]["largura"] == 760          # px, como o kit lê
    with pytest.raises(ValueError, match="entre 300 e 1000"):
        leg({"modelo": "legenda_revelada", "props": {"largura": 0.8}})


def test_estilos_de_legenda_do_kit_passam_na_conferencia_do_motor():
    estilos = sorted((config.KIT / "estilos" / "legendas").glob("*.json"))
    assert len(estilos) >= 8
    modelos = set()
    for js in estilos:
        d = json.loads(js.read_text(encoding="utf-8"))
        out = B.conferir_ficha("legenda", js, d["ficha"])
        assert out["etiquetas"] and out.get("clima") and B.ID_OK.match(js.stem), js.name
        modelos.add(out["modelo"])
    assert len(modelos) >= 5                                     # variedade de família, não 9 variações da mesma


def test_catalogo_por_tipo_para_o_prompt_do_diretor(dados, tmp_path):
    from motor.ferramentas import acervo_gerar as G
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    G.gerar(tmp_path, so={"luts", "legendas"}, tamanho_lut=3)
    raiz = tmp_path / "acervo"
    (raiz / "texturas").mkdir(exist_ok=True)
    _png(raiz / "texturas" / "papel-x.png")
    ind = json.loads((raiz / "indice.json").read_text(encoding="utf-8"))
    ind["texturas"] = [{"id": "papel-x", "titulo": "Papel X", "categoria": "papel", "arquivo": "texturas/papel-x.png",
                        "sha256": G._sha(raiz / "texturas" / "papel-x.png"), "licenca": LIC, "etiquetas": ["papel", "artesanal"]}]
    (raiz / "indice.json").write_text(json.dumps(ind, ensure_ascii=False))
    r = B.registrar_pacote(cfg, arm, raiz)
    assert not r["fora"], r["fora"]
    assert r["por_tipo"]["lut"] == 12 and r["por_tipo"]["legenda"] >= 8 and r["por_tipo"]["textura"] == 1

    cat = B.catalogo_por_tipo(cfg, arm)
    assert list(cat) == ["trilha", "lut", "textura", "legenda", "broll"]
    assert cat["trilha"] == [] and cat["broll"] == []
    quente = next(i for i in cat["lut"] if i["id"] == "cinema-quente")
    assert quente["etiquetas"][:2] == ["cinema", "quente"] and quente["clima"] == "cinematografico"
    assert cat["textura"][0] == {"id": "papel-x", "titulo": "Papel X", "etiquetas": ["papel", "artesanal"], "categoria": "papel",
                                 "mistura": "multiply", "midia": "imagem"}
    assert all("modelo" in i for i in cat["legenda"])
    assert list(B.catalogo_por_tipo(cfg, arm, "lut")) == ["lut"]
    with pytest.raises(ValueError, match="desconhecido"):
        B.catalogo_por_tipo(cfg, arm, ["filtro"])

    txt = B.texto_para_diretor(cfg, arm)
    assert "Trilhas: nenhum no acervo (não prometa)." in txt and "B-roll: nenhum no acervo" in txt
    assert "- cinema-quente: Cinema quente [cinema, quente, pele, fim de tarde] (clima cinematografico; intensidade 1.0)" in txt
    assert "Filtros de cor (LUT) (12):" in txt and "- papel-x: Papel X [papel, artesanal] (categoria papel; mistura multiply; midia imagem)" in txt

    # o que o dono tirou de uso não vai para o prompt; ficha antiga sem etiqueta sai com etiqueta vazia
    B.retirar(cfg, "lut", "noturno")
    itens = B.ler(cfg, "lut")
    for i in itens:
        if i["id"] == "pb-contrastado":
            i.pop("etiquetas", None)
    B._gravar(cfg, "lut", itens)
    luts = {i["id"]: i for i in B.catalogo_por_tipo(cfg, arm, "lut")["lut"]}
    assert "noturno" not in luts and luts["pb-contrastado"]["etiquetas"] == []


# ================================================================ (d) acervo gerado por código
def test_luts_geradas_sao_cube_validos_distintos_e_o_ffmpeg_aplica(tmp_path):
    from motor.ferramentas import acervo_gerar as G
    assert 8 <= len(G.LOOKS) <= 12
    cinzas = set()
    for ident in G.LOOKS:
        arq = tmp_path / f"{ident}.cube"
        arq.write_text(G.gerar_cube(ident, 9))
        assert B.conferir_lut(arq) == {"lut_dim": 3, "lut_tamanho": 9}
        assert G.gerar_cube(ident, 9) == arq.read_text()          # determinístico
        x = np.array([[0.5, 0.5, 0.5], [0.85, 0.62, 0.5]])
        cinzas.add(tuple(np.round(np.clip(G.LOOKS[ident][4](x), 0, 1) * 255).astype(int).ravel()))
    assert len(cinzas) == len(G.LOOKS)                            # nenhum look repete outro
    arq = tmp_path / "q.cube"
    arq.write_text(G.gerar_cube("pb-contrastado", 17))
    out = tmp_path / "q.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1",
                    "-vf", f"lut3d=file={arq}", str(out)], check=True)
    from PIL import Image
    a = np.asarray(Image.open(out).convert("RGB")).astype(int)
    assert np.abs(a[..., 0] - a[..., 1]).max() <= 3                # P&B de verdade depois do filtro


def test_texturas_1080x1920_com_categoria_e_mesmos_bytes(tmp_path):
    from motor.ferramentas import acervo_gerar as G
    assert len(G.TEXTURAS) + len(G.TEXTURAS_VIDEO) >= 10
    assert {c for _t, c, *_ in G.TEXTURAS.values()} >= {"grao", "poeira", "vazamento_luz", "papel", "arranhado", "bokeh"}
    for ident in ("papel-cartao", "vazamento-ambar", "grao-grosso"):
        titulo, cat, mistura, et, desc, fn = G.TEXTURAS[ident]
        a, b = tmp_path / f"{ident}-a.png", tmp_path / f"{ident}-b.png"
        G._png(fn(np.random.default_rng(7)), a)
        G._png(fn(np.random.default_rng(7)), b)
        assert a.read_bytes() == b.read_bytes()
        f = B.conferir_ficha("textura", a, {"categoria": cat, "mistura": mistura, "etiquetas": et, "descricao": desc})
        assert (f["largura"], f["altura"]) == (1080, 1920) and f["etiquetas"] == et


def test_pacote_gerado_confere_e_sobe_pelo_caminho_do_acervo(tmp_path):
    from motor.ferramentas import acervo_enviar as E
    from motor.ferramentas import acervo_gerar as G
    G.gerar(tmp_path, so={"luts", "legendas"}, tamanho_lut=3)
    assert G.conferir(tmp_path / "acervo") == []
    z = G.zipar(tmp_path / "acervo", tmp_path / "acervo.zip")
    conta, erros = E.conferir_local(z)
    assert not erros and conta["lut"] == 12 and conta["legenda"] >= 8
    with zipfile.ZipFile(z) as zz:
        ind = json.loads(zz.read("acervo/indice.json"))
    assert all(i["licenca"]["tipo"] == "propria" and i["etiquetas"] for i in ind["luts"] + ind["legendas"])


# ================================================================ fechamento da onda 5 (16/12): achados do revisor
def _opacidades(comp, t, seletor):
    return _avaliar(comp, t, f"""return {{ ops: [...document.querySelectorAll('{seletor}')].map((e) => {{
        let o = 1; for (let x = e; x && x.nodeType === 1; x = x.parentElement) o *= parseFloat(getComputedStyle(x).opacity);
        return o; }}) }};""")


def test_fecho_logo_curto_mostra_o_convite_completo_e_parado():
    """Fecho de 1,5 s (linguagem): antes a coreografia nunca encolhia abaixo de 2,8 s e o CTA só ficava completo em ~1,38 s."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    comp = _comp([{"id": "fecho", "modelo": "fecho_logo", "de": 0.0, "ate": 1.5, "props": {"cta": ["SEGUE O", "*PERFIL*"]}}], dur=1.5)
    r = _opacidades(comp, 0.85, '[data-id="fecho"] .mk-display')
    assert r["ops"] and min(r["ops"]) > 0.99 and not r["erros"]                          # completo com ~0,65 s para ler


def test_fecho_com_logo_do_cliente_curto_pousa_cedo():
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    comp = _comp([{"id": "fecho", "modelo": "fecho", "de": 0.0, "ate": 1.5,
                   "props": {"cta": ["MANDA NO", "*DIRECT*."], "logo_cliente": "assets/marca/logo_creatMTT_studio_claro.svg"}}], dur=1.5)
    r = _opacidades(comp, 0.6, '[data-id="fecho"] .mk-palavra')
    assert r["ops"] and min(r["ops"]) > 0.99 and not r["erros"]                          # antes a 3a palavra só chegava em 0,82 s (agora ~0,38 s)


def test_licenca_do_uiable_sem_o_copyright_de_outro_bloco():
    txt = (KIT / "LICENCAS-blocos-de-fora.md").read_text(encoding="utf-8")
    sec = txt.split("## uiable", 1)[1].split("\n## ", 1)[0]
    assert "uiable.com" in sec and "Petho" not in sec


def test_tags_antigas_de_lut_nao_viram_recusa_e_acervo_curto_no_prompt():
    assert B.etiquetas_da_ficha({"tags": "noite, papel"}) == ["noite", "papel"]          # antes: ValueError
    assert B.etiquetas_da_ficha({"tags": 7}) == []
    with pytest.raises(ValueError, match="até 40"):
        B.etiquetas_da_ficha({"etiquetas": "noite"})                                     # o campo novo segue conferido
    import inspect
    assert inspect.signature(B.texto_para_diretor).parameters["max_por_tipo"].default <= 10
