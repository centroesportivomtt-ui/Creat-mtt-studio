"""Formato "vida em jogo" (referência estudada em 01/12, docs/referencias/formato-vida-em-jogo-matcreates.md) e a chave letra por letra.

Direção por bloco: `rota` {pontos?, atual, progresso?, hora?} -> peça `minimapa` no canto de cima à direita durante o bloco
(fora do título do gancho, dos cartões opacos de tela cheia e da frente do texto_tela longo; blocos colados viram um mapa só).
Direção geral: `letras: true` (estilo cinetico) -> `legendas.letras` no EDL -> prop `letras` em cada página da legenda_cinetica.
Sem os campos, o EDL é idêntico ao de antes.
"""
import copy
import pathlib
import re
import shutil
import subprocess

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.etapas.montagem import overlay as OV
from motor.memoria.loja import Loja

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"
MODOS = [None, "criativo", "ultra", "cinema", "ia", "clean", "serio", "fala"]
PONTOS = ["RIACHÃO", "COITÉ", "VALENTE"]


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d=None, modo=None):
    an, cat, loja = base
    m = loja.modelo("evento-reel") if modo is None else loja.modelo_com_modo("evento-reel", modo)
    return resolvedor.resolver(d or direcao(), cat, [an], m, TRILHAS, vocabulario=loja.vocabulario())


def _com_rota():
    d = direcao()
    d["blocos"][0]["rota"] = {"pontos": PONTOS, "atual": 0, "progresso": 0.8, "hora": "09:12"}
    d["blocos"][1]["rota"] = {"atual": 1, "progresso": 0.4, "hora": "11:41"}          # herda os pontos do B1
    return d


def _mapas(edl):
    return sorted((m for m in edl["motion"] if m["modelo"] == "minimapa"), key=lambda m: m["de"])


# ---------------- retrocompatibilidade
@pytest.mark.parametrize("modo", MODOS)
def test_sem_rota_o_caminho_novo_fica_inerte(base, modo, monkeypatch):
    edl = _resolver(base, modo=modo)
    assert not _mapas(edl) and "letras" not in edl["legendas"]
    chamadas = []
    original = resolvedor.Resolvedor._minimapa
    monkeypatch.setattr(resolvedor.Resolvedor, "_minimapa", lambda self, *a: chamadas.append(1) or original(self, *a))
    assert _resolver(base, modo=modo) == edl and chamadas == [1]
    monkeypatch.setattr(resolvedor.Resolvedor, "_minimapa", lambda self, *a: None)
    assert _resolver(base, modo=modo) == edl


# ---------------- direção -> EDL
def test_rota_vira_minimapa_no_bloco(base):
    d = _com_rota()
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    bl = {b["id"]: b for b in edl["blocos"]}
    g = next(m for m in edl["motion"] if m["id"] == "gancho")
    mapas = _mapas(edl)
    assert [m["props"]["atual"] for m in mapas] == [0, 1]
    a, b = mapas
    # B1: depois do título do gancho, até o fim do bloco; B2 herda os pontos e emenda no B1 (um mapa só no ar)
    assert a["de"] == pytest.approx(max(bl["B1"]["t0"], g["ate"]), abs=1e-3)
    assert a["props"] == {"pontos": PONTOS, "atual": 0, "progresso": 0.8, "hora": "09:12", "saida": False}
    # o B1 segura o vão da transição até o B2 nascer: nenhum quadro sem mapa entre os dois blocos
    assert a["ate"] == pytest.approx(bl["B2"]["t0"], abs=1e-3) and b["de"] == a["ate"] and b["ate"] <= bl["B2"]["t1"] + 1e-3
    assert b["props"]["pontos"] == PONTOS and b["props"]["entrada"] is False and "saida" not in b["props"]
    assert b["props"]["anterior"] == {"atual": 0, "progresso": 0.8} and b["props"]["hora"] == "11:41"
    # um som só, na entrada do mapa (a emenda não faz barulho)
    sons = [s for s in edl["sfx"] if s["som"] == "chip" and s["g"] == -16]
    assert [round(s["t"], 3) for s in sons] == [a["de"]]
    assert all(m["ate"] <= edl["duracao"] and m["ate"] <= next(x for x in edl["motion"] if x["id"] == "fecho")["de"] + 1e-6 for m in mapas)


def test_mapa_sai_durante_o_cartao_da_tese(base):
    d = _com_rota()
    d["blocos"][1]["tese"] = ["NÃO É SORTE", "É MÉTODO"]
    edl = _resolver(base, d)
    tese = next(m for m in edl["motion"] if m["id"] == "tese_B2")
    mapas = _mapas(edl)
    assert mapas and all(m["ate"] <= tese["de"] + 1e-6 or m["de"] >= tese["ate"] - 1e-6 for m in mapas)
    assert validar.erros("edl", edl) == []


def test_mapa_sai_da_frente_do_texto_tela_longo(base):
    d = _com_rota()
    d["blocos"][1]["rota"]["pontos"] = PONTOS
    edl = _resolver(base, d)
    curto = next(m for m in edl["motion"] if m["id"] == "texto_B2_0")              # "ABA 01": longe do canto, o mapa fica
    assert any(m["de"] <= curto["de"] and curto["ate"] <= m["ate"] for m in _mapas(edl))
    # 22/12: era «... HOJE»; «hoje» ninguém diz neste filme e agora sai da tela (texto_dito). O teste é do tamanho do texto
    d["blocos"][1]["texto_tela"] = ["SUPER KAL LOTADO EM COITÉ AGORA"]          # chega perto do canto do mapa
    edl = _resolver(base, d)
    longo = next(m for m in edl["motion"] if m["id"] == "texto_B2_0")
    for m in _mapas(edl):
        assert m["ate"] <= longo["de"] - resolvedor.MAPA_FOLGA + 1e-6 or m["de"] >= longo["ate"] + resolvedor.MAPA_FOLGA - 1e-6, m


def test_rota_sem_pontos_vira_aviso(base):
    d = direcao()
    d["blocos"][1]["rota"] = {"atual": 1}
    edl = _resolver(base, d)
    assert not _mapas(edl)
    assert any("rota do bloco B2 ficou de fora" in a for a in edl["origem"]["avisos"])
    d["blocos"][1]["rota"] = {"pontos": PONTOS, "atual": 3}                        # índice fora: fica no último, com aviso
    edl = _resolver(base, d)
    assert [m["props"]["atual"] for m in _mapas(edl)] == [2]
    assert any("ponto 3 não existe" in a for a in edl["origem"]["avisos"])


def test_letras_chega_na_legenda_cinetica(base):
    d = direcao()
    d["estilo"] = "cinetico"
    d["letras"] = True
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert edl["legendas"]["modelo"] == "legenda_cinetica" and edl["legendas"]["letras"] is True
    assert validar.erros("edl", edl) == []
    cam = OV.camadas_legenda(edl)
    assert cam and all(c["props"].get("letras") is True for c in cam if c["modelo"] == "legenda_cinetica")
    # sem letras, as páginas não levam a prop (o soco de sempre)
    d["letras"] = False
    assert not any("letras" in c["props"] for c in OV.camadas_legenda(_resolver(base, d)))
    # letras fora do cinético: fica de fora, com aviso
    d = direcao()
    d["letras"] = True
    edl = _resolver(base, d)
    assert "letras" not in edl["legendas"] and any("letras ficou de fora" in a for a in edl["origem"]["avisos"])


# ---------------- contrato
def test_schema_da_direcao_limita_rota_e_letras():
    d = _com_rota()
    assert validar.erros("direcao", d) == []
    for mexe in (lambda x: x["blocos"][0]["rota"].update(pontos=["A", "B"]),
                 lambda x: x["blocos"][0]["rota"].update(pontos=["A", "B", "C", "D", "E"]),
                 lambda x: x["blocos"][0]["rota"].update(pontos=["RIACHÃO", "X" * 11, "VALENTE"]),
                 lambda x: x["blocos"][0]["rota"].update(progresso=1.5),
                 lambda x: x["blocos"][0]["rota"].update(atual=-1),
                 lambda x: x["blocos"][0]["rota"].update(hora="tres"),
                 lambda x: x["blocos"][0]["rota"].update(extra=1),
                 lambda x: x["blocos"][1]["rota"].pop("atual"),
                 lambda x: x.update(letras="sim")):
        dd = copy.deepcopy(d)
        mexe(dd)
        assert validar.erros("direcao", dd), dd


def test_schema_do_edl_aceita_letras_e_recusa_lixo(base):
    edl = _resolver(base)
    edl["legendas"]["letras"] = True
    assert validar.erros("edl", edl) == []
    edl["legendas"]["letras"] = "sim"
    assert validar.erros("edl", edl)


def test_player_do_kit_registra_o_minimapa():
    js = (KIT / "kit" / "player.js").read_text(encoding="utf-8")
    assert 'import minimapa from "./modelos/minimapa.js";' in js
    nomes = {x.strip() for g in re.findall(r"Object\.assign\(modelos, \{([^}]*)\}\);", js) for x in g.split(",")}
    assert "minimapa" in nomes
    src = (KIT / "kit" / "modelos" / "minimapa.js").read_text(encoding="utf-8")
    assert "ctx.cue(" in src and 'tipo: "seguro"' in src and 'tipo: "legenda-clara"' in src and 'tipo: "parado"' in src
    # a chave letra por letra usa o SplitText da casa (ctx.dividir), 1 letra por quadro e sem filtro de borrão
    lc = (KIT / "kit" / "modelos" / "legenda_cinetica.js").read_text(encoding="utf-8")
    assert "p.letras" in lc and "ctx.dividir(" in lc and "scale: 1.3" in lc
    assert "export default async function legenda_cinetica" in lc


def test_zona_segura_mede_o_minimapa_como_texto():
    from motor.etapas.qa import zona_segura as ZS
    assert "minimapa" not in ZS.TELA_CHEIA


def test_kit_checar_cena_minimapa():
    """Regras do kit (checar.cjs) na cena de prova: mapa e chave letra por letra dentro da zona, hora legível, mapa parado,
    sem colidir com o HUD, quadro a quadro."""
    if not shutil.which("node"):
        pytest.skip("sem node")
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(KIT / "cenas" / "teste-minimapa.json")],
                       capture_output=True, text=True, timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout
    for cls in (".mk-minimapa", ".mk-minimapa-hora", ".mk-lc-k", '"colisoes":0'):
        assert cls in r.stdout, cls
