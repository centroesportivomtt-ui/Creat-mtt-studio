"""Onda 6 (16/12/2026), frente HyperFrames no kit: ponte motor -> HyperFrames (heygen-com/hyperframes 0.10.46, Apache-2.0).

O que se prova aqui, sem rede, sem gasto e sem carregar modelo:
- a legenda num estilo HyperFrames sai da cena do kit e vira blocos `hf_leg_*` com as páginas da casa, parando em cada cartão;
- bloco sem prova verde, HyperFrames ausente ou render que falha cai para o modelo do kit (legenda) ou corte seco (transição),
  com aviso no filme; nunca quebra;
- os quadros do bloco são colados por cima dos PNG do kit na posição certa, sem estragar quadro repetido (link físico);
- peça de cliente nunca leva texto da creat.MTT para dentro de um bloco;
- a ponte adapta o arquivo do catálogo (palavras, fontes locais, GSAP local, nada de http) sem precisar do binário;
- a lista de blocos por linguagem só devolve bloco provado, e a transição põe o pico medido no corte;
- EDL sem bloco hf_ monta a mesma cena de antes (nenhuma chave nova): filme antigo remontado sai igual.
Os testes que falham no código antigo: todos os que usam `hf_*` (o código antigo mandava `hf_leg_*` para o Chromium do kit como
modelo desconhecido, e as funções novas não existiam). O render de verdade só roda com o HyperFrames no disco (HYPERFRAMES_BIN).
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from motor.etapas import linguagens as LG
from motor.etapas.montagem import overlay as OV

KIT = OV.KIT
HF = KIT / "hyperframes"


def _edl(modelo="hf_leg_destaque", motion=None, dur=6.0):
    pal = [[0.2, 0.5, "Hoje", 0], [0.5, 0.7, "tem", 0], [0.7, 1.1, "oferta", 1], [1.1, 1.2, "de", 0], [1.2, 1.7, "verdade.", 0],
           [2.4, 2.7, "corre", 0], [2.7, 2.85, "que", 0], [2.85, 3.3, "acaba", 1], [3.3, 3.7, "amanhã", 0], [4.6, 5.0, "tchau!", 0]]
    return {"projeto": "t-hf", "duracao": dur, "formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": motion or [],
            "legendas": {"modelo": modelo, "palavras": pal}}


# ================================================================== compatibilidade
def test_edl_antigo_cena_sem_chave_nova():
    cena = OV.cena_do_edl(_edl("legenda_cinetica"))
    assert set(cena) == {"nome", "formato", "duracao", "cor", "camadas"}
    assert all(c["modelo"] == "legenda_cinetica" for c in cena["camadas"])


# ================================================================== legenda HyperFrames
def test_legenda_hf_sai_do_kit_e_vira_blocos():
    cena = OV.cena_do_edl(_edl())
    assert not [c for c in cena["camadas"] if str(c["modelo"]).startswith("hf_")]      # nada hf_ vai ao Chromium do kit
    hf = cena["hyperframes"]
    assert hf and all(c["modelo"] == "hf_leg_destaque" for c in hf)
    todas = [w["p"] for c in hf for w in c["props"]["palavras"]]
    assert todas == ["Hoje", "tem", "oferta", "de", "verdade.", "corre", "que", "acaba", "amanhã", "tchau!"]
    for c in hf:                                                    # páginas: índices locais, cobrindo todas as palavras
        pags = c["props"]["paginas"]
        assert pags[0][0] == 0 and pags[-1][1] == len(c["props"]["palavras"]) - 1
        assert all(b - a + 1 <= 3 for a, b in pags)                 # por_pagina do estilo (destaque = 3)
    chave = [w for c in hf for w in c["props"]["palavras"] if w.get("chave")]
    assert [w["p"] for w in chave] == ["oferta", "acaba"]


def test_legenda_hf_para_no_cartao_opaco():
    cartao = {"id": "c1", "modelo": "cartao_tipo", "de": 2.3, "ate": 3.9, "props": {"texto": "x"}}
    cena = OV.cena_do_edl(_edl(motion=[cartao]))
    hf = cena["hyperframes"]
    assert len(hf) == 2                                             # um trecho antes do cartão, outro depois
    assert hf[0]["ate"] <= 2.3 + 1e-6
    ditas = [w["p"] for c in hf for w in c["props"]["palavras"]]
    assert "corre" not in ditas and "acaba" not in ditas and "tchau!" in ditas


def test_legenda_hf_sem_prova_cai_para_o_kit():
    cena = OV.cena_do_edl(_edl("hf_leg_editorial"))                 # editorial: prova vermelha (encosta na borda)
    assert "hyperframes" not in cena
    assert cena["camadas"] and all(c["modelo"] == "legenda_cinema" for c in cena["camadas"])


def test_hyperframes_ausente_legenda_cai_para_o_kit_com_aviso(monkeypatch, tmp_path):
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: "HyperFrames não está nesta máquina")
    edl = _edl()
    cena = OV.cena_do_edl(edl)
    cena2, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert prontos == [] and "hyperframes" not in cena2
    assert cena2["camadas"] and all(c["modelo"] == "legenda_cinetica" for c in cena2["camadas"])
    assert any("não está nesta máquina" in a and "legenda_cinetica" in a for a in avisos)


def test_ponte_sem_binario_sai_com_3(tmp_path):
    if pathlib.Path("/opt/hyperframes/node_modules/hyperframes").exists() or shutil.which("node") is None:
        pytest.skip("HyperFrames instalado na imagem (ou sem node)")
    env = {k: v for k, v in os.environ.items() if k not in ("HYPERFRAMES_BIN", "NODE_PATH")}
    r = subprocess.run(["node", str(HF / "ponte.cjs"), "--ver"], capture_output=True, text=True, env=env, cwd=str(KIT))
    if (KIT / "node_modules" / "hyperframes").exists():
        assert r.returncode == 0
    else:
        assert r.returncode == 3 and "HF_AUSENTE" in r.stderr


def test_transicao_que_falha_vira_corte_seco(monkeypatch, tmp_path):
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: "HyperFrames não está nesta máquina")
    tr = {"id": "t1", "modelo": "hf_tr_flash", "de": 1.0, "ate": 2.0, "props": {}}
    edl = _edl("legenda_cinetica", motion=[tr])
    cena = OV.cena_do_edl(edl)
    assert [c["modelo"] for c in cena["hyperframes"]] == ["hf_tr_flash"]
    cena2, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert prontos == [] and not [c for c in cena2["camadas"] if c["modelo"] == "hf_tr_flash"]
    assert any("corte seco" in a for a in avisos)


def test_peca_de_cliente_nao_leva_creat_para_o_bloco(monkeypatch):
    from motor import marca as MARCA
    monkeypatch.setattr(MARCA, "dona_do_edl", lambda edl: MARCA.CLIENTE)
    m = {"id": "t", "modelo": "hf_tr_parede", "de": 1.0, "ate": 3.4, "props": {"texto": "creat.MTT"}}
    ped = OV._hf_pedido(_edl(), m, 1.0, 3)
    assert ped["texto"] == "" and ped["duracao"] == 2.4 and ped["workers"] == 2
    assert ped["zona"] == {"topo": 285, "base": 440, "esquerda": 60, "direita": 120}


# ================================================================== colagem dos quadros
def _png(p, cor=None, caixa=None, tam=(1080, 1920)):
    im = Image.new("RGBA", tam, (0, 0, 0, 0))
    if cor:
        x0, y0, x1, y1 = caixa
        im.paste(Image.new("RGBA", (x1 - x0, y1 - y0), cor), (x0, y0))
    im.save(p)


def test_colar_quadros_na_posicao_sem_estragar_link_fisico(tmp_path):
    d = tmp_path / "kit"
    d.mkdir()
    _png(d / "quadro_00000.png", (0, 255, 0, 255), (0, 0, 10, 10))
    for n in range(1, 6):                                           # quadros 1..5 repetidos: o mesmo inode (como o kit faz)
        os.link(d / "quadro_00000.png", d / f"quadro_{n:05d}.png")
    b = tmp_path / "bloco"
    b.mkdir()
    for k in range(3):
        _png(b / f"quadro_{k:05d}.png", (255, 0, 0, 255), (5, 5, 15, 15), tam=(100, 100))
    pronto = {"dir": str(b), "de": 2 / 30, "ate": 5 / 30, "quadros": 3, "x": 60, "y": 285, "modelo": "hf_leg_destaque"}
    cena = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6 / 30, "camadas": []}
    assert OV._hf_colar(d, [pronto], cena, 1.0, None) == 3
    for n in range(6):
        a = np.asarray(Image.open(d / f"quadro_{n:05d}.png"))
        assert tuple(a[2, 2]) == (0, 255, 0, 255)                    # o quadro do kit continua por baixo
        tem = tuple(a[285 + 8, 60 + 8]) == (255, 0, 0, 255)
        assert tem == (2 <= n < 5), n
    assert os.stat(d / "quadro_00000.png").st_ino == os.stat(d / "quadro_00005.png").st_ino   # os de fora seguem ligados


def test_transicao_fica_por_cima_da_legenda(tmp_path):
    d = tmp_path / "kit"
    d.mkdir()
    blocos = []
    for nome, cor in (("hf_tr_grade", (0, 0, 255, 255)), ("hf_leg_destaque", (255, 0, 0, 255))):   # transição vem antes na lista
        b = tmp_path / nome
        b.mkdir()
        _png(b / "quadro_00000.png", cor, (0, 0, 40, 40), tam=(100, 100))
        blocos.append({"dir": str(b), "de": 0.0, "ate": 1 / 30, "quadros": 1, "x": 0, "y": 0, "modelo": nome})
    cena = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 1 / 30, "camadas": []}
    OV._hf_colar(d, blocos, cena, 1.0, None)
    assert tuple(np.asarray(Image.open(d / "quadro_00000.png"))[10, 10]) == (0, 0, 255, 255)


def test_renderizar_so_com_bloco_hf_cria_os_quadros(monkeypatch, tmp_path):
    b = tmp_path / "bloco"
    b.mkdir()
    for k in range(4):
        _png(b / f"quadro_{k:05d}.png", (255, 255, 255, 200), (0, 0, 50, 50), tam=(1080, 1920))
    pronto = {"dir": str(b), "de": 0.0, "ate": 4 / 30, "quadros": 4, "x": 0, "y": 0, "modelo": "hf_tr_veu"}
    monkeypatch.setattr(OV, "_hf_preparar", lambda edl, cena, base, e, w: ({k: v for k, v in cena.items() if k != "hyperframes"}, [pronto], []))
    edl = {"projeto": "t", "duracao": 0.5, "formato": {"w": 1080, "h": 1920, "fps": 30}, "legendas": {},
           "motion": [{"id": "t1", "modelo": "hf_tr_veu", "de": 0.0, "ate": 0.3, "props": {}}]}
    res = OV.renderizar(edl, None, tmp_path / "ov", workers=1)
    assert res["stats"]["hyperframes"]["quadros_colados"] == 4
    assert sorted(p.name for p in pathlib.Path(res["dir"]).glob("quadro_*.png")) == [f"quadro_{n:05d}.png" for n in range(4)]


# ================================================================== a ponte (sem o binário)
def test_ponte_adapta_o_arquivo_sem_rede(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("sem node")
    ped = {"bloco": "hf_leg_destaque", "formato": {"w": 1080, "h": 1920, "fps": 30}, "escala": 1, "duracao": 2.0,
           "palavras": [{"p": "Promoção", "i": 0.1, "f": 0.5}, {"p": "relâmpago", "i": 0.5, "f": 1.0, "chave": True}],
           "paginas": [[0, 1]], "zona": {"topo": 285, "base": 440, "esquerda": 60, "direita": 120}, "saida": str(tmp_path / "s")}
    arq = tmp_path / "p.json"
    arq.write_text(json.dumps(ped, ensure_ascii=False))
    r = subprocess.run(["node", str(HF / "ponte.cjs"), "--montar", str(arq)], capture_output=True, text=True, cwd=str(KIT))
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout.split("HFPROJ ", 1)[1])
    try:
        html = (pathlib.Path(info["dir"]) / "index.html").read_text()
        assert info["caixa"] == {"x": 60, "y": 285, "w": 900, "h": 1194}
        assert "Promoção" in html and "relâmpago" in html and "HyperFrames" not in html
        assert "https://" not in html.split("<body>", 1)[0] or "fonts.googleapis" not in html
        assert 'src="gsap.min.js"' in html and '@font-face{font-family:"Montserrat"' in html
        assert 'data-width="900"' in html and 'data-height="1194"' in html and 'data-duration="2.000"' in html
        assert (pathlib.Path(info["dir"]) / "fonts" / "Montserrat-VF.ttf").exists()
    finally:
        shutil.rmtree(info["dir"], ignore_errors=True)


def test_texto_de_legenda_nunca_vira_codigo_na_pagina(tmp_path):
    """23/12: a palavra da legenda vai para dentro de um <script>. Ela não pode fechar a marca, em nenhum estilo do registro."""
    if shutil.which("node") is None:
        pytest.skip("sem node")
    mau = "</script><svg/onload=fetch(`//fora.invalid/x`)>"
    legendas = [b for b, rec in json.loads((HF / "registro.json").read_text())["blocos"].items() if rec["tipo"] == "legenda"]
    for bloco in legendas:
        ped = {"bloco": bloco, "formato": {"w": 1080, "h": 1920, "fps": 30}, "escala": 1, "duracao": 2.0,
               "palavras": [{"p": "Olá", "i": 0.1, "f": 0.5}, {"p": mau, "i": 0.5, "f": 1.0, "chave": True}],
               "paginas": [[0, 1]], "zona": {"topo": 285, "base": 440, "esquerda": 60, "direita": 120}, "saida": str(tmp_path / "s")}
        arq = tmp_path / "p.json"
        arq.write_text(json.dumps(ped, ensure_ascii=False))
        r = subprocess.run(["node", str(HF / "ponte.cjs"), "--montar", str(arq)], capture_output=True, text=True, cwd=str(KIT))
        assert r.returncode == 0, (bloco, r.stderr)
        pasta = pathlib.Path(json.loads(r.stdout.split("HFPROJ ", 1)[1])["dir"])
        try:
            html = (pasta / "index.html").read_text()
            assert "<svg/onload" not in html and "</script><svg" not in html, bloco
            assert "\\u003c/script>" in html and "Olá" in html, bloco
        finally:
            shutil.rmtree(pasta, ignore_errors=True)


# ================================================================== registro, provas e linguagens
def test_registro_e_provas_coerentes():
    reg = json.loads((HF / "registro.json").read_text())
    prv = json.loads((HF / "provas.json").read_text())["blocos"]
    assert reg["hyperframes"] == "0.10.46"
    for bid, rec in reg["blocos"].items():
        assert (HF / "fontes" / rec["fonte"]).exists(), bid
        assert rec["tipo"] in ("legenda", "transicao", "titulo")
    ok = OV.hf_blocos()
    assert len([b for b in ok.values() if b["tipo"] == "legenda"]) >= 11
    assert len([b for b in ok.values() if b["tipo"] == "transicao"]) >= 8
    assert all(prv[b].get("folha") and prv[b].get("data") for b in ok)
    assert len([b for b in ok if prv[b].get("olhado_em_quadro")]) >= 2       # quadros olhados em tamanho real
    assert "hf_tr_cortina" not in ok and "hf_leg_editorial" not in ok


def test_linguagens_so_listam_bloco_provado():
    ok = OV.hf_blocos()
    reg = json.loads((HF / "registro.json").read_text())["blocos"]
    for lid in LG.ids():
        assert lid in LG.HYPERFRAMES_POR_LINGUAGEM
        for grupo in LG.HYPERFRAMES_POR_LINGUAGEM[lid].values():
            assert all(b in reg for b in grupo)
        h = LG.hyperframes_da_linguagem(lid)
        assert all(b in ok for b in h["legendas"] + h["transicoes"])
        assert h["transicoes"], lid                                   # toda linguagem tem ao menos uma transição provada
    assert LG.hyperframes_da_linguagem("nao_existe") == {"legendas": [], "transicoes": []}


def test_transicao_poe_o_pico_no_corte():
    ok = OV.hf_blocos("transicao")
    c = LG.camada_transicao_hf("hf_tr_flash", 5.0)
    pico, dur = ok["hf_tr_flash"]["prova"]["pico"], ok["hf_tr_flash"]["duracao_padrao"]
    assert c["modelo"] == "hf_tr_flash" and abs(c["de"] + pico * dur - 5.0) < 1e-3 and abs(c["ate"] - c["de"] - dur) < 1e-3
    assert LG.camada_transicao_hf("hf_tr_parede", 5.0, texto="PROMOÇÃO")["de"] == 5.0   # entrada coberta: começa no corte
    assert LG.camada_transicao_hf("hf_tr_parede", 5.0) is None              # 16/12 (fechamento): sem texto do filme, não inventa
    assert LG.camada_transicao_hf("hf_tr_cortina", 5.0) is None              # sem prova
    assert LG.camada_transicao_hf("hf_tr_parede", 5.0, lid="cinema_documental") is None   # fora da linguagem


# ================================================================== render de verdade (só com o HyperFrames no disco)
def test_render_real_de_um_bloco(tmp_path):
    bin_ = os.environ.get("HYPERFRAMES_BIN") or "/opt/hyperframes/node_modules/hyperframes/bin/hyperframes.mjs"
    if not pathlib.Path(bin_).exists():
        pytest.skip("HyperFrames não está nesta máquina")
    m = {"id": "t", "modelo": "hf_tr_veu", "de": 1.0, "ate": 1.5, "props": {}}
    r = OV._hf_render(OV._hf_pedido(_edl(), m, 1.0, 1), tmp_path)
    assert r["quadros"] == 15 and (r["x"], r["y"], r["w"], r["h"]) == (0, 0, 1080, 1920)
    a = np.asarray(Image.open(pathlib.Path(r["dir"]) / "quadro_00006.png"))
    assert a.shape == (1920, 1080, 4) and a[..., 3].max() > 100 and a[0, 0, 3] < 255
