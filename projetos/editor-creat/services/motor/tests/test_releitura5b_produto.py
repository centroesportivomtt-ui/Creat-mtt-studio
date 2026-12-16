"""Releitura do editor, onda 5b (16/12/2026), frente «produto citado animado na palavra e punch do filme sem fala».

(a) O `produto_palavra` do kit entra pela palavra que nomeia o produto: a direção cita uma imagem do cliente (logo, foto do
    produto, página de PDF) no bloco (`produtos: [{imagem, na_palavra, nome, preco}]`), motor/etapas/camadas.produtos_na_palavra
    põe a camada no início da palavra - 0,1 s, fora do rosto de quem fala, da legenda e dos textos no ar, e a grade de camadas
    passa a conhecer a caixa dela. A montagem (montagem/overlay.produtos_na_cena) confere a imagem no disco antes do render:
    ausente é aviso e a camada sai; PDF vira PNG; fundo transparente sempre; caixa dentro da zona segura.
(b) Filme sem fala no contrato da linguagem: o punch (aproximação de impacto) só no plano forte do AUGE MARCADO e só se a
    linguagem usa punch; nada de alternância automática de escala. Achado do revisor da onda 5 (sem_fala.py sobrescrevia o
    enquadre do plano forte com 1,00 -> 1,15 em qualquer linguagem e fora do AUGE marcado).

Cada teste de mudança falha no código de antes e passa no novo; os de compatibilidade guardam o filme de hoje (direção sem
`linguagem` e sem `produtos`). Sem rede e sem API.
"""
import copy
import json
import pathlib
import shutil
import subprocess

import pytest
from b_sintetico import TRILHAS, analise, direcao
from test_sem_fala import DIRECAO, material  # noqa: F401 - fixture do filme sem fala (3 clipes e trilha de 120 bpm)
from test_sem_fala import _resolver as _resolver_sf

from motor.etapas import camadas as CAM
from motor.etapas import catalogo, resolvedor
from motor.etapas import linguagens as LING
from motor.memoria.loja import Loja

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"
GARRAFA = KIT / "assets" / "amostras" / "produto_garrafa.png"


# ================================================================ (b) punch do filme sem fala
def _forte(edl, bloco="B2"):
    b = next(x for x in edl["blocos"] if x["id"] == bloco)
    return next(p for p in edl["planos"] if abs(p["t0"] - b["t0"]) < 1e-6)


def test_sem_fala_linguagem_sobria_nao_aproxima_o_plano_forte(material):
    """comunicado_claro não usa punch: o plano forte fica na câmera da linguagem (antes: 1,00 -> 1,15 sobrescrito)."""
    d = copy.deepcopy(DIRECAO)
    d["linguagem"] = "comunicado_claro"
    edl = _resolver_sf(material, d)
    movs = [LING.movimento(p["enquadre"]) for p in edl["planos"]]
    assert LING.movimento(_forte(edl)["enquadre"]) not in ("punch", "aproximar")
    assert set(movs) <= {"parado", "afastar"}                       # só o que a curva da linguagem tem
    assert _forte(edl).get("flash")                                  # a virada da música continua marcada


def test_sem_fala_auge_nao_marcado_nao_tem_punch(material):
    """Sem drop_em e sem bloco de função de auge, o 'auge' do corte é só o bloco mais intenso: não é o AUGE marcado e o plano
    forte não ganha aproximação de impacto, mesmo numa linguagem que usa punch (antes: punch de 1,15 nele)."""
    d = copy.deepcopy(DIRECAO)
    d["linguagem"] = "bastidor_vivo"
    d["trilha"]["drop_em"] = None
    d["blocos"][1]["funcao"] = "prova"                               # B2 segue o mais intenso, mas não é auge marcado
    edl = _resolver_sf(material, d)
    assert edl["origem"]["musica"]["bloco_auge"] == "B2"
    movs = [LING.movimento(p["enquadre"]) for p in edl["planos"]]
    assert LING.movimento(_forte(edl)["enquadre"]) not in ("punch", "aproximar")
    assert "punch" not in movs


def test_sem_fala_auge_marcado_tem_um_punch_so_no_plano_forte(material):
    d = copy.deepcopy(DIRECAO)
    d["linguagem"] = "bastidor_vivo"                                 # punch_no_auge; B2 é o drop_em
    edl = _resolver_sf(material, d)
    movs = [LING.movimento(p["enquadre"]) for p in edl["planos"]]
    assert LING.movimento(_forte(edl)["enquadre"]) == "punch"        # o punch da linguagem (antes: 1,00 -> 1,15, aproximar)
    assert movs.count("punch") == 1
    assert all(p["bloco"] == "B2" for p, m in zip(edl["planos"], movs) if m == "punch")


def test_sem_fala_no_contrato_novo_so_tem_enquadres_da_linguagem(material):
    """Nenhum plano com escala fora dos enquadres da linguagem. 16/12 (fechamento da 5b, achado do revisor): no código antigo
    este teste falha pelo punch fixo 1,00 -> 1,15 do plano forte (fora dos zooms da linguagem); a alternância de escala entre
    planos já não acontecia no contrato5, porque R._plano usa a curva da linguagem e ignora o `zoom`."""
    d = copy.deepcopy(DIRECAO)
    d["linguagem"] = "cinema_documental"
    edl = _resolver_sf(material, d)
    validos = {LING.ZOOM_ABERTO, LING.ZOOM_FECHADO, LING.AFASTAR_DE, LING.DERIVA_ZOOM, LING.EIXO_B_ZOOM} | {z for _, z in LING.PUNCH}
    for p in edl["planos"]:
        assert all(round(k[1], 3) in {round(v, 3) for v in validos} for k in p["enquadre"]), (p["id"], p["enquadre"])


def test_sem_fala_sem_linguagem_fica_igual_ao_de_hoje(material):
    """Compatibilidade: direção guardada sem `linguagem` re-resolve como foi entregue (punch 1,00 -> 1,15 no plano forte e
    a alternância de escala do modelo entre planos vizinhos)."""
    edl = _resolver_sf(material)
    f = _forte(edl)
    assert [k[1] for k in f["enquadre"]] == [1.0, 1.15] and f.get("flash")
    zs = [p["enquadre"][0][1] for p in sorted(edl["planos"], key=lambda p: p["t0"]) if p is not f]
    assert 1.0 in zs and any(z > 1.0 for z in zs)                    # a alternância antiga continua no contrato antigo


# ================================================================ (a) produto citado na fala
@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _edl(base, d):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())


def _dir(linguagem="oferta_varejo"):
    d = direcao()
    d["linguagem"] = linguagem
    d["vel_fala"] = 1.0
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    return d


def _produtos(edl):
    return [m for m in edl["motion"] if m["modelo"] == "produto_palavra"]


def _palavra(edl, txt):
    return next(w for w in edl["legendas"]["palavras"] if w[2] == txt)


def test_produto_entra_na_palavra_que_o_nomeia_fora_do_rosto(base):
    d = _dir()
    edl = _edl(base, d)
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "automação", "nome": "Suco 1 L", "preco": "R$ 9,90"}]
    avisos = CAM.produtos_na_palavra(d, edl)
    [pp] = _produtos(edl)
    assert pp["de"] == pytest.approx(_palavra(edl, "automação")[0] - 0.1, abs=1e-3)       # palavra - 0,1 s
    assert pp["ancora"] == {"na_palavra": "automação", "t_palavra": _palavra(edl, "automação")[0], "achou": True}
    assert pp["ate"] - pp["de"] == pytest.approx(CAM.PRODUTO_DUR)
    pr = pp["props"]
    assert pr["imagem"] == str(GARRAFA) and pr["recorte"] == "auto" and "caixa" not in pr and "fundo" not in pr
    # quem fala está em quadro (plano da mesma fonte da voz): o produto vai para o lado, nunca em cima do rosto, e sem o
    # nome e o preço (o kit desenha o texto no centro, onde o rosto está)
    caixa = CAM.caixa_produto(pr)
    r = CAM.ROSTO_PADRAO
    assert caixa[2] / 1080 <= r[0] or caixa[0] / 1080 >= r[2]
    assert "nome" not in pr and "preco" not in pr and any("nome e preço ficaram de fora" in a for a in avisos)
    assert pr["entrada"] != "lateral"                                # a lateral viria da direita atravessando o rosto
    leg_y = edl["legendas"]["y"]
    assert caixa[3] / 1920 <= leg_y - CAM.FOLGA_LEGENDA + 1e-6         # nem em cima da legenda


def test_produto_sem_rosto_em_quadro_vai_ao_centro_com_nome_e_preco(base):
    d = _dir()
    d["blocos"][1]["texto_tela"] = []                                # nenhum rótulo no ar junto com o produto
    edl = _edl(base, d)
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "automação", "nome": "Suco 1 L", "preco": "R$ 9,90",
                                   "entrada": "queda"}]
    assert CAM.produtos_na_palavra(d, edl, rostos=lambda t: []) == []      # detector não viu rosto (apoio, produto na mesa)
    [pp] = _produtos(edl)
    pr = pp["props"]
    assert pr["x"] == 0.5 and pr["nome"] == "Suco 1 L" and pr["preco"] == "R$ 9,90" and pr["entrada"] == "queda"
    caixa = CAM.caixa_produto(pr)
    zx0, zy0, zx1, zy1 = CAM._zona_frac(1080, 1920)
    assert caixa[1] >= zy0 * 1920 - 1 and caixa[3] / 1920 <= edl["legendas"]["y"] - CAM.FOLGA_LEGENDA + 1e-6
    # rosto medido no centro: o centro não serve e o produto vai para o lado
    edl2 = _edl(base, d)
    avisos = CAM.produtos_na_palavra(d, edl2, rostos=lambda t: [(0.35, 0.2, 0.65, 0.45)])
    assert _produtos(edl2)[0]["props"]["x"] != 0.5 and any("nome e preço ficaram de fora" in a for a in avisos)


def test_imagem_ausente_vira_aviso_e_o_filme_segue_igual(base):
    d = _dir()
    edl = _edl(base, d)
    antes = json.dumps(edl, sort_keys=True)
    d["blocos"][1]["produtos"] = [{"imagem": "/nao/existe/logo.png", "na_palavra": "automação"}]
    avisos = CAM.produtos_na_palavra(d, edl)
    assert json.dumps(edl, sort_keys=True) == antes
    assert any("não está no projeto" in a and "o filme segue sem ele" in a for a in avisos)
    # quem conhece os arquivos do projeto passa `existe`: o nome citado vira a chave do armazenamento
    CAM.produtos_na_palavra(d, edl, existe=lambda img: "entrada/p_t/logo.png" if img.endswith("logo.png") else None)
    assert _produtos(edl)[0]["props"]["imagem"] == "entrada/p_t/logo.png"


def test_produto_sem_ancora_ou_com_palavra_que_nao_foi_dita_sai(base):
    d = _dir()
    edl = _edl(base, d)
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "refrigerante gelado"}, {"imagem": str(GARRAFA)}]
    avisos = CAM.produtos_na_palavra(d, edl)
    assert _produtos(edl) == []
    assert any("não foi achada na fala" in a for a in avisos) and any("sem na_palavra" in a for a in avisos)


def test_direcao_sem_produtos_nao_muda_nada(base):
    d = _dir()
    edl = _edl(base, d)
    antes = json.dumps(edl, sort_keys=True)
    assert CAM.produtos_na_palavra(d, edl) == [] and json.dumps(edl, sort_keys=True) == antes


def test_grade_de_camadas_conhece_a_caixa_do_produto():
    """Produto e rótulo no ar juntos com as caixas cruzadas: a grade vê a colisão (antes o produto não tinha caixa e a
    grade deixava os dois um em cima do outro) e resolve como resolve texto com texto."""
    edl = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 10.0, "sfx": [],
           "motion": [{"id": "texto_B2_0", "modelo": "rotulo", "de": 2.0, "ate": 4.2, "props": {"titulo": "OFERTA", "x": 60, "y": 520}},
                      {"id": "produto_B2_0", "modelo": "produto_palavra", "de": 3.0, "ate": 4.8,
                       "props": {"imagem": str(GARRAFA), "x": 0.5, "y": 0.37, "largura": 0.62, "altura": 0.3},
                       "ancora": {"na_palavra": "suco", "t_palavra": 3.1, "achou": True}}]}
    assert CAM.caixa_produto(edl["motion"][1]["props"]) is not None
    assert len(CAM.colisoes(edl)) == 1
    CAM.arrumar(edl)
    assert CAM.colisoes(edl) == []
    pp = next(m for m in edl["motion"] if m["modelo"] == "produto_palavra")
    assert pp["de"] == 3.0                                           # o produto está na palavra: quem cede é o rótulo
    assert "produto_palavra" in CAM.ANCORAVEIS
    sem = copy.deepcopy(edl)
    next(m for m in sem["motion"] if m["modelo"] == "produto_palavra").pop("ancora")
    assert CAM.medir(sem)["sem_ancora"] == CAM.medir(edl)["sem_ancora"] + 1      # produto sem âncora conta na régua


def test_produto_nunca_entra_no_filme_sem_fala(material):
    d = copy.deepcopy(DIRECAO)
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "suco"}]
    edl = _resolver_sf(material, copy.deepcopy(DIRECAO))
    avisos = CAM.produtos_na_palavra(d, edl)
    assert _produtos(edl) == [] and any("filme sem fala" in a for a in avisos)


# ---------------------------------------------------------------- entrada no overlay (montagem)
def _edl_ov(props, de=1.0, ate=2.8):
    return {"projeto": "p_t", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6.0, "origem": {"avisos": []},
            "legendas": {"modelo": "legenda", "y": 0.62, "palavras": []},
            "motion": [{"id": "produto_B1_0", "modelo": "produto_palavra", "de": de, "ate": ate, "props": props,
                        "ancora": {"na_palavra": "suco", "t_palavra": 1.1, "achou": True}}]}


def test_overlay_tira_o_produto_sem_imagem_com_aviso():
    from motor.etapas.montagem import overlay as OV
    edl = _edl_ov({"imagem": "/nao/existe/produto.png"})
    cena = OV.cena_do_edl(edl)
    assert not any(c["modelo"] == "produto_palavra" for c in cena["camadas"])
    assert any("produto_B1_0" in a and "não está no projeto" in a for a in edl["origem"]["avisos"])
    OV.cena_do_edl(edl)
    assert sum("produto_B1_0" in a for a in edl["origem"]["avisos"]) == 1     # chamar de novo não repete o aviso


def test_overlay_prepara_o_produto_transparente_e_dentro_da_zona():
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.montagem.texto_caixas import ZONA
    edl = _edl_ov({"imagem": "assets/amostras/produto_garrafa_fundo_branco.jpg", "recorte": "nenhum", "x": 0.95, "y": 0.1,
                   "largura": 1.3, "altura": 0.5})
    original = copy.deepcopy(edl)
    [c] = [c for c in OV.cena_do_edl(edl)["camadas"] if c["modelo"] == "produto_palavra"]
    p = c["props"]
    assert p["imagem"].startswith("/@abs/") and p["imagem"].endswith("produto_garrafa_fundo_branco.jpg")
    assert p["recorte"] == "auto" and "ancora" not in c                       # fundo sai sempre; o kit não vê a âncora
    x0, x1 = (p["x"] - p["largura"] / 2) * 1080, (p["x"] + p["largura"] / 2) * 1080
    y0, y1 = (p["y"] - p["altura"] / 2) * 1920, (p["y"] + p["altura"] / 2) * 1920
    assert x0 >= ZONA["esquerda"] - 1 and x1 <= 1080 - ZONA["direita"] + 1 and y0 >= ZONA["topo"] - 1 and y1 <= 1920 - ZONA["base"] + 1
    assert edl["motion"] == original["motion"]                                # o EDL não muda: só a cena


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="sem pdftoppm")
def test_overlay_pagina_de_pdf_vira_png(tmp_path):
    from PIL import Image

    from motor.etapas.montagem import overlay as OV
    pdf = tmp_path / "encarte.pdf"
    paginas = [Image.new("RGB", (400, 600), c) for c in ("white", (250, 200, 40))]
    paginas[0].save(pdf, save_all=True, append_images=paginas[1:])
    edl = _edl_ov({"imagem": str(pdf), "pagina": 2})
    [c] = [c for c in OV.cena_do_edl(edl)["camadas"] if c["modelo"] == "produto_palavra"]
    png = pathlib.Path(c["props"]["imagem"][len("/@abs"):])
    assert png.suffix == ".png" and png.is_file() and "pagina" not in c["props"]
    assert Image.open(png).convert("RGB").getpixel((5, 5))[2] < 100       # é a 2a página (amarela), não a 1a
    edl2 = _edl_ov({"imagem": str(pdf), "pagina": 9})
    assert not [c for c in OV.cena_do_edl(edl2)["camadas"] if c["modelo"] == "produto_palavra"]
    assert any("página 9" in a for a in edl2["origem"]["avisos"])


def test_kit_desenha_o_produto_que_saiu_do_contrato(base, tmp_path):
    """Prova em quadros: a cena que o overlay monta do EDL com o produto na palavra passa no checar.cjs do kit (zona segura,
    console limpo)."""
    if not shutil.which("node") or not (KIT / "node_modules" / "gsap").exists():
        pytest.skip("kit sem node ou sem node_modules")
    from motor.etapas.montagem import overlay as OV
    d = _dir()
    edl = _edl(base, d)
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "automação"}]
    CAM.produtos_na_palavra(d, edl)
    CAM.arrumar(edl)
    cena = OV.cena_do_edl({**edl, "motion": _produtos(edl), "legendas": {**edl["legendas"], "palavras": []}})
    arq = tmp_path / "cena.json"
    arq.write_text(json.dumps(cena), encoding="utf-8")
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(arq)], capture_output=True, text=True, timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout


# ---------------------------------------------------------------- prompt do diretor (16/12, onda 5b)
def test_prompt_do_diretor_ensina_o_produto_na_palavra():
    """A caixa de ferramentas gerada (catalogo.caixa_de_ferramentas) não cobre o produto citado: a linha dele está no prompt
    do diretor, com o contrato (imagem do projeto + na_palavra) e sem inventar arquivo nem preço; o sistema montado a leva e
    segue dentro do teto de fichas."""
    from motor.cerebro import orcamento, prompts_texto
    from motor.etapas import direcao as DIR
    txt = prompts_texto("diretor")
    linha = next((ln for ln in txt.splitlines() if "produto_palavra" in ln), "")
    assert '"produtos"' in linha and '"na_palavra"' in linha and '"imagem"' in linha
    assert "Nunca invente arquivo nem preço" in linha and "filme sem fala não leva" in linha
    sistema, _, _ = DIR.montar_prompt(Loja(), "", {"texto": "anúncio do suco de laranja do mercado", "tipo_video": "anuncio"})
    assert "produto_palavra" in sistema
    assert orcamento.estimar_tokens(sistema) <= 6000


# ---------------------------------------------------------------- fechamento da 5b (16/12): achados do revisor
def test_contrato_aceita_o_produto_e_o_resolvedor_liga_a_camada(base):
    """O prompt pede `blocos[].produtos`: o schema da direção aceita o campo (antes: additionalProperties recusava, remendo pago
    no Gemini e produto apagado em silêncio no Anthropic) e o resolvedor põe o produto na palavra sozinho, antes da grade."""
    import validar
    d = _dir()
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "automação", "nome": "Suco 1 L", "preco": "R$ 9,90"}]
    assert validar.erros("direcao", d) == []
    r = resolvedor.Resolvedor(d, base[1], {base[0]["arquivo"]["id"]: base[0]}, base[2].modelo("evento-reel"), TRILHAS,
                              vocabulario=base[2].vocabulario())
    edl = r.resolver()
    [pp] = _produtos(edl)
    assert pp["ancora"]["achou"] and pp["de"] == pytest.approx(_palavra(edl, "automação")[0] - 0.1, abs=1e-3)
    assert validar.erros("edl", edl) == []
    # imagem que não está no projeto: aviso no resolvedor e o filme segue sem ela
    d2 = _dir()
    d2["blocos"][1]["produtos"] = [{"imagem": "/nao/existe/logo.png", "na_palavra": "automação"}]
    r2 = resolvedor.Resolvedor(d2, base[1], {base[0]["arquivo"]["id"]: base[0]}, base[2].modelo("evento-reel"), TRILHAS,
                               vocabulario=base[2].vocabulario())
    assert _produtos(r2.resolver()) == [] and any("não está no projeto" in a for a in r2.avisos)


def test_produto_nao_fica_por_cima_da_legenda_cinetica(base):
    """Legenda cinética (y 0,74, página de ~0,21 H com a palavra-chave grande): o pé do produto fica acima do topo REAL da
    página no ar. Com a folga fixa de 0,065 o produto ficava ~58 px por cima da palavra-chave."""
    from motor.etapas.montagem import texto_caixas as TC
    d = _dir()
    d["blocos"][1]["texto_tela"] = []
    edl = _edl(base, d)
    edl["legendas"] = {**edl["legendas"], "modelo": "legenda_cinetica", "y": 0.74, "y_trechos": []}
    edl["legendas"]["palavras"] = [list(w[:3]) + [1 if w[2] == "automação" else 0] for w in edl["legendas"]["palavras"]]
    d["blocos"][1]["produtos"] = [{"imagem": str(GARRAFA), "na_palavra": "automação", "nome": "Suco 1 L", "preco": "R$ 9,90"}]
    CAM.produtos_na_palavra(d, edl, rostos=lambda t: [])
    [pp] = _produtos(edl)
    cx = CAM.caixa_produto(pp["props"])
    ws = [{"p": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in edl["legendas"]["palavras"]]
    no_ar = [pg for pg in TC.layout_cinetica({"palavras": ws}) if pg["i"] < pp["ate"]
             and (min(pg["prox"], pg["f"] + 1.2) if pg["prox"] is not None else pg["f"] + 1.2) > pp["de"]]
    assert no_ar
    topo = min(c[1] for pg in no_ar for c in TC.posicionar(pg, 0.74))
    assert cx[3] <= topo, (cx, topo)


def test_grade_que_move_o_produto_nao_leva_o_som_de_outra_camada():
    """O produto toca o próprio som pelo kit (ctx.cue), não pelo edl.sfx. Quando a grade o tira, o único som do mesmo
    instante (de um som ancorado na mesma palavra) fica; antes ele era apagado junto."""
    edl = {"sfx": [{"t": 3.0, "som": "whoosh"}],
           "motion": [{"id": "produto_B2_0", "modelo": "produto_palavra", "de": 3.0, "ate": 4.8, "props": {}}]}
    CAM._mover_som(edl, edl["motion"][0], None)
    assert edl["sfx"] == [{"t": 3.0, "som": "whoosh"}]
    CAM._mover_som(edl, edl["motion"][0], 3.4)
    assert edl["sfx"][0]["t"] == 3.0



def test_produto_e_obstaculo_no_passo_dos_rostos():
    """16/12 (pendência da 5b): o passo dos rostos conta o produto como obstáculo e a marca muda com ele."""
    from motor.etapas.montagem import rostos as R
    edl = {"motion": [{"id": "p1", "modelo": "produto_palavra", "de": 1.0, "ate": 3.0,
                       "props": {"x": 0.5, "y": 0.4, "largura": 0.6, "altura": 0.3}}]}
    obst = R._obstaculos(edl, 1080, 1920)
    assert len(obst) == 1 and obst[0][0] == 1.0 and obst[0][1] == 3.0
    x0, y0, x1, y1 = obst[0][2]
    assert x0 < 540 < x1 and y0 < 768 < y1
    sem = R.marca({"motion": []})
    assert R.marca(edl) != sem
