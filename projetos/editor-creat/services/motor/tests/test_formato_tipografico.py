"""Formato "problema que é dom" (referência estudada em 01/12, docs/referencias/formato-criativo-demais-guilhermeleal.md).

Direção por bloco: `numero` {linha, numero} -> `cartao_numero`; `relogio` {hora, apoio} -> `cartao_relogio`; `contorno` ->
`palavra_contorno` (os três de tela cheia, no começo do bloco, em série); `palavra_tela` -> `palavra_tela` e `cores` ->
`palavra_cores` (por cima da cena, da 1a fala do bloco em diante); `pixelado: true` -> fx `pixelado` na saída do bloco, no
lugar da transição. Sem nenhum desses campos o EDL é idêntico ao de antes.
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
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import overlay as OV
from motor.memoria.loja import Loja

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"
MODELOS = ("cartao_numero", "cartao_relogio", "palavra_tela", "palavra_contorno", "palavra_cores")
MODOS = [None, "criativo", "ultra", "cinema", "ia", "clean", "serio", "fala"]


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d=None, modo=None):
    an, cat, loja = base
    m = loja.modelo("evento-reel") if modo is None else loja.modelo_com_modo("evento-reel", modo)
    return resolvedor.resolver(d or direcao(), cat, [an], m, TRILHAS, vocabulario=loja.vocabulario())


def _tipografica():
    d = direcao()
    d["estilo"] = "cinetico"
    d["blocos"][0]["numero"] = {"linha": "eu tenho", "numero": "40"}
    d["blocos"][0]["palavra_tela"] = "FALTA DE FOCO"
    d["blocos"][1]["relogio"] = {"hora": "03:00", "apoio": "às três da manhã"}
    d["blocos"][1]["cores"] = "criativa"
    d["blocos"][1]["pixelado"] = True
    d["blocos"][2]["contorno"] = "TDAH"
    return d


def _por_id(edl):
    return {m["id"]: m for m in edl["motion"]}


# ---------------- retrocompatibilidade
@pytest.mark.parametrize("modo", MODOS)
def test_sem_campos_o_caminho_novo_fica_inerte(base, modo, monkeypatch):
    edl = _resolver(base, modo=modo)
    assert not any(m["modelo"] in MODELOS for m in edl["motion"])
    assert not any(f["tipo"] == "pixelado" for f in edl["fx"])
    chamadas = []
    original = resolvedor.Resolvedor._formato_tipografico
    monkeypatch.setattr(resolvedor.Resolvedor, "_formato_tipografico", lambda self, *a: chamadas.append(1) or original(self, *a))
    assert _resolver(base, modo=modo) == edl and chamadas == [1]
    monkeypatch.setattr(resolvedor.Resolvedor, "_formato_tipografico", lambda self, *a: None)
    assert _resolver(base, modo=modo) == edl                  # sem os campos, o método não muda nada no EDL


# ---------------- direção -> EDL
def test_campos_geram_as_pecas_certas(base):
    d = _tipografica()
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == [] and FX.problemas(edl) == []
    bl = {b["id"]: b for b in edl["blocos"]}
    mo = _por_id(edl)
    g = mo["gancho"]
    ini_fala = {b: min(v["t0"] for v in edl["voz"] if v["bloco"] == b) for b in bl}

    n = mo["numero_B1"]
    assert n["modelo"] == "cartao_numero" and n["props"] == {"linha": "eu tenho", "numero": "40", "cor": "vermelho"}
    # tela cheia no começo do bloco, mas nunca junto com o título do gancho; 0,9 s (0,6 a 1,2 s no kit)
    assert n["de"] == pytest.approx(max(bl["B1"]["t0"], g["ate"]), abs=1e-3)
    assert n["ate"] - n["de"] == pytest.approx(resolvedor.TIPO_DUR["numero"], abs=2e-3)
    pt = mo["palavra_tela_B1"]
    assert pt["modelo"] == "palavra_tela" and pt["props"]["texto"] == "FALTA DE FOCO"
    assert pt["de"] == pytest.approx(max(n["ate"], ini_fala["B1"]), abs=1e-3) and pt["ate"] <= bl["B1"]["t1"] + 1e-6

    r = mo["relogio_B2"]
    assert r["modelo"] == "cartao_relogio" and r["props"] == {"hora": "03:00", "apoio": "às três da manhã"}
    assert r["de"] == pytest.approx(bl["B2"]["t0"], abs=1e-3) and r["ate"] - r["de"] == pytest.approx(1.2, abs=2e-3)
    c = mo["cores_B2"]
    assert c["modelo"] == "palavra_cores" and c["props"]["texto"] == "criativa"
    assert c["de"] >= r["ate"] - 1e-6 and c["de"] >= ini_fala["B2"] - 1e-6          # em série, nunca dois recursos juntos

    k = mo["contorno_B3"]
    assert k["modelo"] == "palavra_contorno" and k["props"] == {"texto": "TDAH"}
    assert k["de"] == pytest.approx(bl["B3"]["t0"], abs=1e-3) and k["ate"] <= bl["B3"]["t1"] + 1e-6

    # cada peça tem o seu som, no tempo dela; o relógio tem o tique quando os dígitos param (0,4 s)
    sons = {(round(s["t"], 3), s["som"]) for s in edl["sfx"]}
    assert (round(n["de"], 3), "impacto") in sons and (round(pt["de"], 3), "risco") in sons
    assert (round(r["de"], 3), "embaralha") in sons and (round(r["de"] + 0.4, 3), "risco") in sons
    assert (round(c["de"], 3), "chip") in sons and (round(k["de"], 3), "abre") in sons

    # nenhum par de recursos tipográficos no ar ao mesmo tempo (um recurso por frase)
    tipo = sorted((m for m in edl["motion"] if m["modelo"] in MODELOS), key=lambda m: m["de"])
    assert len(tipo) == 5 and all(a["ate"] <= b["de"] + 1e-6 for a, b in zip(tipo, tipo[1:]))


def test_pixelado_troca_a_transicao_de_saida(base):
    d = _tipografica()
    edl = _resolver(base, d)
    corte = next(b["t1"] for b in edl["blocos"] if b["id"] == "B2")
    px = [f for f in edl["fx"] if f["tipo"] == "pixelado"]
    assert px == [{"tipo": "pixelado", "t": round(corte, 3), "dur": resolvedor.PIXELADO_DUR, "tinta": resolvedor.PIXELADO_TINTA}]
    # B2 sai em aba71 no modelo: o fx dela, a camada transicao e o som saem; o glitch entra junto do corte
    assert not any(f["tipo"] == "aba71" and abs(f["t"] - corte) < 1e-3 for f in edl["fx"])
    assert "trans_B2" not in _por_id(edl)
    assert not any(s["som"] == "abre" and corte - 0.13 <= s["t"] <= corte + 1e-3 for s in edl["sfx"])
    assert any(s["som"] == "embaralha" and abs(s["t"] - (corte - 0.08)) < 1e-3 for s in edl["sfx"])
    # o bloco B1 não pediu pixelado: o whip dele continua
    assert any(f["tipo"] == "whip" for f in edl["fx"]) and "trans_B1" in _por_id(edl)
    # sem pixelado, a mesma direção mantém a aba71
    d["blocos"][1]["pixelado"] = False
    assert any(f["tipo"] == "aba71" for f in _resolver(base, d)["fx"])


def test_chip_que_nasceria_sob_o_cartao_entra_depois_dele(base):
    d = _tipografica()
    edl = _resolver(base, d)
    mo = _por_id(edl)
    chip, n = mo["chip_B1_0"], mo["numero_B1"]
    assert chip["de"] == pytest.approx(n["ate"] + 0.05, abs=1e-3)               # o nome de quem fala não se perde
    assert any(s["som"] == "chip" and abs(s["t"] - chip["de"]) < 1e-3 for s in edl["sfx"])
    assert any("chip_B1_0 entrou" in a for a in edl["origem"]["avisos"])
    # palavra por cima da cena com chip no ar sobe (não briga com a placa do chip no pé da zona)
    assert mo["palavra_tela_B1"]["props"]["y"] == resolvedor.TIPO_Y_CHIP


def test_cartao_nao_passa_da_tese_nem_cabe_onde_nao_ha_espaco(base):
    d = direcao()
    d["blocos"][1]["tese"] = ["NÃO É SORTE", "É MÉTODO"]           # B2: 4,5 a 8,58 s, tese nos últimos 2,2 s
    d["blocos"][1]["numero"] = {"numero": "3"}
    d["blocos"][1]["relogio"] = {"hora": "03:00"}
    d["blocos"][1]["contorno"] = "TDAH"
    d["blocos"][2]["tese"] = ["SEGUE", "A CASA"]                    # B3: a tese de 1,4 s deixa só 0,26 s no começo
    d["blocos"][2]["numero"] = {"numero": "7"}
    edl = _resolver(base, d)
    mo = _por_id(edl)
    tese = mo["tese_B2"]
    tela = [m for m in edl["motion"] if m["modelo"] in MODELOS]
    assert {m["id"] for m in tela} == {"numero_B2", "relogio_B2"}
    assert all(m["ate"] <= tese["de"] + 1e-6 for m in tela)
    assert mo["relogio_B2"]["ate"] == pytest.approx(tese["de"], abs=1e-3)          # encurtado até a tese, ainda >= 0,6 s
    assert mo["numero_B2"]["props"]["linha"] == "eu tenho"                       # linha padrão do formato
    # o que não cabe vira aviso, nunca peça de 2 quadros
    assert all(m["ate"] - m["de"] >= resolvedor.TIPO_MIN - 1e-6 for m in tela)
    av = " | ".join(edl["origem"]["avisos"])
    assert "contorno do bloco B2 ficou de fora" in av and "numero do bloco B3 ficou de fora" in av
    assert validar.erros("edl", edl) == []


def test_modo_que_desliga_os_sons_tambem_desliga_os_do_formato(base):
    edl = _resolver(base, _tipografica(), modo="serio")
    tipo = [m for m in edl["motion"] if m["modelo"] in MODELOS]
    assert tipo                                                                 # as peças ficam: o som é que sai
    sons = {s["som"] for s in edl["sfx"]}
    assert not sons & {"impacto", "embaralha", "risco", "abre", "chip"}


def test_legenda_cinetica_da_lugar_aos_recursos(base):
    edl = _resolver(base, _tipografica())
    pecas = [(m["de"], m["ate"]) for m in edl["motion"] if m["modelo"] in MODELOS]
    cam = OV.camadas_legenda(edl)
    for c in cam:
        for a, b in pecas:
            assert c["ate"] <= a + 1e-6 or c["de"] >= b - 1e-6, (c["id"], a, b)
    assert set(MODELOS) <= set(OV.COBRE_LEGENDA)
    assert len(edl["legendas"]["palavras"]) == len(_resolver(base)["legendas"]["palavras"])   # o QA de fala continua com todas


# ---------------- contrato
def test_schema_da_direcao_limita_os_campos_novos():
    d = _tipografica()
    assert validar.erros("direcao", d) == []
    for mexe in (lambda x: x["blocos"][0].update(numero={"linha": "eu tenho"}),
                 lambda x: x["blocos"][0].update(numero={"numero": "12345"}),
                 lambda x: x["blocos"][0].update(numero={"numero": "40", "cor": "azul"}),
                 lambda x: x["blocos"][0].update(numero={"numero": "40", "extra": 1}),
                 lambda x: x["blocos"][1].update(relogio={"hora": "tres"}),
                 lambda x: x["blocos"][1].update(relogio={"apoio": "às três"}),
                 lambda x: x["blocos"][2].update(contorno="X" * 11),
                 lambda x: x["blocos"][1].update(cores=""),
                 lambda x: x["blocos"][0].update(palavra_tela="P" * 23),
                 lambda x: x["blocos"][1].update(pixelado="sim")):
        dd = copy.deepcopy(d)
        mexe(dd)
        assert validar.erros("direcao", dd), dd


def test_player_do_kit_registra_os_modelos_novos():
    js = (KIT / "kit" / "player.js").read_text(encoding="utf-8")
    registro = re.search(r"Object\.assign\(modelos, \{([^}]*)\}\);", js)
    assert registro, "registro dos modelos do formato tipográfico no player.js"
    nomes = {x.strip() for x in registro.group(1).split(",")}
    for nome in MODELOS:
        assert f'import {nome} from "./modelos/{nome}.js";' in js and (KIT / "kit" / "modelos" / f"{nome}.js").exists()
        assert nome in nomes
    # todo modelo novo declara som e regras da casa (zona segura) no kit
    for nome in MODELOS:
        src = (KIT / "kit" / "modelos" / f"{nome}.js").read_text(encoding="utf-8")
        assert "ctx.cue(" in src and 'tipo: "seguro"' in src and 'tipo: "legenda-clara"' in src, nome


def test_zona_segura_trata_cartoes_como_tela_cheia_e_palavras_como_texto(tmp_path):
    import numpy as np
    from motor.etapas.qa import zona_segura as ZS
    cv2 = pytest.importorskip("cv2")
    assert {"cartao_numero", "cartao_relogio", "palavra_contorno"} <= ZS.TELA_CHEIA
    assert not {"palavra_tela", "palavra_cores"} & ZS.TELA_CHEIA
    W, H = 108, 192
    q = np.zeros((H, W, 4), np.uint8)
    q[:, :, 3] = 255
    q[20:30, :, 3] = 0                                       # cartão com um rasgo: alfa médio < CHEIO, caixa = quadro inteiro
    for n in range(0, 30):
        cv2.imwrite(str(tmp_path / f"quadro_{n:05d}.png"), q)
    for modelo, ok in (("cartao_numero", True), ("cartao_relogio", True), ("palavra_contorno", True), ("palavra_tela", False)):
        C = type("C", (), {"overlay_dir": str(tmp_path), "W": W, "H": H, "FPS": 30,
                           "edl": {"duracao": 1.0, "motion": [{"id": "x", "modelo": modelo, "de": 0.0, "ate": 1.0}]},
                           "quadro": staticmethod(lambda t: None), "salvar_quadro": staticmethod(lambda q, n: n)})
        assert ZS.checar(C)["ok"] is ok, modelo


def test_kit_checar_cena_tipografica():
    """Regras do kit (checar.cjs) na cena de prova: zona segura, legenda clara, parado e sem colisão, quadro a quadro."""
    if not shutil.which("node"):
        pytest.skip("sem node")
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(KIT / "cenas" / "teste-formato-tipografico.json")],
                       capture_output=True, text=True, timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout
    for cls in (".mk-cn-num", ".mk-cr-dig", ".mk-pt-linha", ".mk-pc-frente", ".mk-pcor-letra"):
        assert cls in r.stdout, cls
