"""Formato "podcast dentro do cinema" (referência estudada em 01/12, docs/referencias/formato-cinema-podcast-deepstory.md).

Direção: `estilo: "cinema"` troca a legenda para `legenda_cinema` (linha comum fina em caixa alta + frase-chave dourada, no
máximo uma a cada 3 s), deixa os planos de fala em 3 a 5 s com push-in lento (1,00 -> 1,06) e sem corte de escala; `serie` e
`tese_serie` (na direção ou no bloco) viram `chip_serie`. Sem nenhum desses campos o EDL é idêntico ao de antes.
"""
import copy
import json
import pathlib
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
SERIE, TESE = "mesa de negócios #012", "quem vende sem prova, vende no desconto"


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d=None):
    an, cat, loja = base
    return resolvedor.resolver(d or direcao(), cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())


def _js(x) -> str:
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


def _cinema(serie=True):
    d = direcao()
    d["estilo"] = "cinema"
    if serie:
        d["serie"], d["tese_serie"] = SERIE, TESE
    return d


def _da_fala(edl, v):
    """Planos que mostram a fala `v` (mesma fonte, no ponto da fala, cruzando o tempo dela). Cobertura tem efeito próprio."""
    return [p for p in edl["planos"] if p["fonte"] == v["fonte"] and min(p["t1"], v["t1"]) - max(p["t0"], v["t0"]) > 0.05
            and abs(p["s0"] - (v["s0"] + (p["t0"] - v["t0"]) * v["vel"])) < 0.02]


def _falas(edl):
    return [p for v in edl["voz"] for p in _da_fala(edl, v)]


# ---------------- retrocompatibilidade
def test_sem_estilo_os_caminhos_novos_ficam_inertes(base, monkeypatch):
    edl = _resolver(base)
    assert edl["legendas"]["modelo"] == "legenda"
    assert not any(m["modelo"] in ("chip_serie", "legenda_cinema") for m in edl["motion"])
    monkeypatch.setattr(resolvedor.Resolvedor, "_chip_serie", lambda self, *a: None)
    monkeypatch.setattr(resolvedor, "chaves_cinema", lambda *a: pytest.fail("chaves_cinema chamada sem estilo cinema"))
    assert _js(_resolver(base)) == _js(edl)
    # estilo cinético continua o mesmo (nada do cinema vaza para ele)
    d = direcao()
    d["estilo"] = "cinetico"
    cin = _resolver(base, d)
    assert cin["legendas"]["modelo"] == "legenda_cinetica" and not any(m["modelo"] == "chip_serie" for m in cin["motion"])


# ---------------- legenda cinema
def test_estilo_cinema_troca_o_modelo_e_espaca_as_chaves(base):
    d = _cinema(serie=False)
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    assert FX.problemas(edl) == []
    lg = edl["legendas"]
    assert lg["modelo"] == "legenda_cinema" and lg["y"] == pytest.approx(0.72)
    chaves = [w[0] for w in lg["palavras"] if w[3]]
    assert chaves, "a frase forte tem de virar frase-chave dourada"
    assert all(b - a >= resolvedor.CHAVE_CINEMA_INTERVALO - 1e-6 for a, b in zip(chaves, chaves[1:]))
    # as chaves do cinema são um subconjunto das da cinética (a mesma escolha, mais rara)
    cin = {w[0] for w in resolvedor.chaves_cineticas(lg["palavras"]) if w[3]}
    assert set(chaves) <= cin
    # texto e tempos iguais aos da legenda padrão (o QA de fala compara o mesmo)
    assert [w[:3] for w in lg["palavras"]] == [w[:3] for w in _resolver(base)["legendas"]["palavras"]]


def test_chaves_cinema_regras():
    pal = [[0.0, 0.4, "transforma", 0], [0.5, 0.9, "resultado", 0],              # 1a página: fica a mais comprida
           [2.0, 2.5, "crescimento", 0],                                       # 2a página (pausa), só 1,5 s depois: cai
           [3.6, 4.0, "atendimento", 0]]                                       # 3,6 s depois da 1a que ficou: fica
    out = resolvedor.chaves_cinema(pal)
    assert [w[2] for w in out if w[3]] == ["transforma", "atendimento"]
    assert all(w[3] == 0 for w in pal)                                         # não mexe na entrada


def test_overlay_cinema_uma_camada_por_pagina(base):
    edl = _resolver(base, _cinema())
    cam = OV.camadas_legenda(edl)
    assert cam and all(c["modelo"] == "legenda_cinema" for c in cam)
    assert "legenda_cinema" in OV.MODELOS_LEGENDA
    for c in cam:
        pal = c["props"]["palavras"]
        assert 1 <= len(pal) <= OV.CINEMA_POR_PAGINA and sum(1 for w in pal if w.get("chave")) <= 1
        assert c["props"]["porPagina"] == OV.CINEMA_POR_PAGINA and c["props"]["saida"] in ("corte", "fade")
        assert c["de"] <= pal[0]["i"] and c["ate"] >= pal[-1]["f"] - 1e-6          # a página inteira fica no ar enquanto é dita
        assert not all(OV._curta(w["p"]) for w in pal)
    assert all(a["ate"] <= b["de"] + 1e-6 for a, b in zip(cam, cam[1:]))           # nunca duas páginas no ar
    # emenda: corte quando a seguinte nasce logo depois; fade só com silêncio
    for a, b in zip(cam, cam[1:]):
        assert (a["props"]["saida"] == "corte") == (b["de"] - a["ate"] < OV.CINEMA_CORTE)
    # sobe acima do chip de série / de nome quando eles estão no ar
    series = [(m["de"], m["ate"]) for m in edl["motion"] if m["modelo"] == "chip_serie"]
    assert series
    for c in cam:
        if any(min(c["ate"], b) > max(c["de"], a) for a, b in series):
            assert c["props"]["base"] <= OV.CINEMA_BASE_SERIE
    cena = OV.cena_do_edl(edl)
    assert sum(1 for c in cena["camadas"] if c["modelo"] == "legenda_cinema") == len(cam)
    assert not any(c["modelo"] == "legenda" for c in cena["camadas"])


def test_paginas_cinema_equilibradas_sem_orfa():
    pal = [[0.0, 0.2, "a", 0], [0.2, 0.5, "gente", 0], [0.5, 0.7, "só", 0], [0.7, 1.2, "conquista", 1], [1.2, 1.5, "aquilo", 0],
           [1.5, 1.6, "que", 0], [1.6, 2.0, "serve.", 0]]
    assert [[w[2] for w in p] for p in OV.paginas_cinema(pal)] == [["a", "gente", "só", "conquista"], ["aquilo", "que", "serve."]]
    # a curta do fim da página passa para a seguinte
    pal = [[0.0, 0.3, "a", 0], [0.3, 0.6, "gente", 0], [0.6, 0.9, "trabalha", 0], [0.9, 1.0, "com", 0], [1.0, 1.5, "automação", 0],
           [1.5, 1.6, "e", 0], [1.6, 2.2, "inteligência", 0]]
    assert [[w[2] for w in p] for p in OV.paginas_cinema(pal)] == [["a", "gente", "trabalha"], ["com", "automação", "e", "inteligência"]]
    # quebra em pausa, pontuação final e 2a chave
    pal = [[0.0, 0.3, "um", 1], [0.35, 0.6, "dois.", 0], [0.65, 0.9, "tres", 1], [0.95, 1.2, "quatro", 1], [2.0, 2.3, "cinco", 0]]
    assert [[w[2] for w in p] for p in OV.paginas_cinema(pal)] == [["um", "dois."], ["tres"], ["quatro"], ["cinco"]]


def test_kit_e_motor_paginam_igual():
    """A mesma conta de página nos dois lados (lição de 01/12: regra de tempo da legenda no kit E no motor tem de ser a mesma)."""
    if not shutil.which("node"):
        pytest.skip("sem node")
    pal = [[0.0, 0.2, "a", 0], [0.2, 0.5, "gente", 0], [0.5, 0.7, "só", 0], [0.7, 1.2, "conquista", 1], [1.2, 1.5, "aquilo", 0],
           [1.5, 1.6, "que", 0], [1.6, 2.0, "serve.", 0], [2.1, 2.3, "e", 0], [2.3, 2.6, "isso", 0], [2.6, 2.7, "é", 0],
           [2.7, 3.0, "o", 0], [3.0, 3.3, "que", 0], [3.3, 3.6, "fica", 0], [3.6, 3.7, "na", 0], [3.7, 4.1, "cabeça", 0],
           [4.1, 4.2, "de", 0], [4.2, 4.6, "quem", 0], [4.6, 5.0, "compra", 1], [5.0, 5.3, "todo", 0], [5.3, 5.6, "dia", 1]]
    ws = [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in pal]
    js = (KIT / "kit" / "modelos" / "legenda_cinema.js").as_uri()
    prog = f"import {{ paginar }} from '{js}'; console.log(JSON.stringify(paginar({json.dumps(ws)}, {OV.CINEMA_POR_PAGINA}).map((p) => p.map((w) => w.t))));"
    r = subprocess.run(["node", "--input-type=module", "-e", prog], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [[w[2] for w in p] for p in OV.paginas_cinema(pal)]


def test_kit_e_motor_usam_as_mesmas_constantes():
    import re
    js = (KIT / "kit" / "modelos" / "legenda_cinema.js").read_text(encoding="utf-8")
    bloco = js.split("const CURTAS = new Set([")[1].split("]")[0]
    assert set(re.findall(r'"([^"]+)"', bloco)) == OV.CURTAS
    assert f"export const PAUSA = {OV.CINETICA_PAUSA};" in js and f"export const CORTE = {OV.CINEMA_CORTE};" in js
    assert f"const porPagina = p.porPagina ?? {OV.CINEMA_POR_PAGINA};" in js


def test_legenda_cinema_da_lugar_ao_cartao_e_ao_fecho(base):
    d = _cinema()
    d["blocos"][2]["tese"] = ["SEGUE", "A CASA"]
    edl = _resolver(base, d)
    cobre = [(m["de"], m["ate"]) for m in edl["motion"] if m["modelo"] in OV.COBRE_LEGENDA]
    assert any(m["modelo"] == "cartao_tipo" for m in edl["motion"])
    for c in OV.camadas_legenda(edl):
        for a, b in cobre:
            assert c["ate"] <= a + 1e-6 or c["de"] >= b - 1e-6, (c["id"], a, b)
            if abs(c["ate"] - a) < 1e-6:
                assert c["props"]["saida"] == "corte"                         # o cartão entra por cima: sai por corte
    assert len(edl["legendas"]["palavras"]) == len(_resolver(base)["legendas"]["palavras"])   # o QA continua com todas


# ---------------- planos
def test_planos_de_fala_com_push_in_lento_e_sem_corte_de_escala(base):
    edl = _resolver(base, _cinema())
    falas = _falas(edl)
    assert falas
    for p in falas:
        kf = p["enquadre"]
        assert kf[0][1] == pytest.approx(1.0) and kf[-1][1] == pytest.approx(resolvedor.PUSH_CINEMA), p["id"]
    # padrão sem estilo: o push continua o de antes (1,02) e o corte de escala entre frases também
    pad = _falas(_resolver(base))
    assert all(p["enquadre"][-1][1] == pytest.approx(p["enquadre"][0][1] * 1.02, abs=1e-3) for p in pad)


def test_frase_longa_vira_partes_de_cinema(base, monkeypatch):
    """Frase maior que PLANO_MAX_CINEMA vira partes de ~PLANO_ALVO_CINEMA sobre a mesma fala, sem salto de escala."""
    monkeypatch.setattr(resolvedor, "PLANO_MAX_CINEMA", 2.0)
    monkeypatch.setattr(resolvedor, "PLANO_ALVO_CINEMA", 1.5)
    edl = _resolver(base, _cinema(serie=False))
    longas = [v for v in edl["voz"] if v["t1"] - v["t0"] > 2.0]
    assert longas, "o caso de teste precisa de uma frase mais longa que o máximo"
    for v in longas:
        partes = _da_fala(edl, v)
        assert len(partes) >= 2
        assert all(p["enquadre"][0][1] == pytest.approx(1.0) for p in partes)          # nada do salto de 14% do cinético
        for p in partes:                                                              # a fonte continua no ponto certo
            assert p["s0"] == pytest.approx(v["s0"] + (p["t0"] - v["t0"]) * v["vel"], abs=2e-3)
    assert resolvedor.PLANO_MAX_CINETICO == 3.8                                       # o cinético não muda


def test_reenquadrar_longos_no_cinema_sem_salto():
    from motor.etapas.montagem import cortes
    p = {"id": "P18", "t0": 38.9, "t1": 46.1, "fonte": "C08", "s0": 33.6, "vel": 1.12, "enquadre": [[0, 1.0, 0.5, 0.4], [1, 1.06, 0.5, 0.4]]}
    out = cortes.reenquadrar_longos([p], cortes.PLANO_MAX_CINEMA, cortes.PLANO_ALVO_CINEMA, 1.0)
    assert len(out) == 2 and all(3.0 <= q["t1"] - q["t0"] <= 5.0 for q in out)
    assert all(q["enquadre"] == p["enquadre"] for q in out)                         # cada parte recomeça o push 1,00 -> 1,06
    assert abs(out[1]["s0"] - (33.6 + (out[1]["t0"] - 38.9) * 1.12)) < 1e-3
    assert cortes.reenquadrar_longos([dict(p, t1=43.8)], cortes.PLANO_MAX_CINEMA, cortes.PLANO_ALVO_CINEMA, 1.0) == [dict(p, t1=43.8)]
    assert (cortes.PLANO_MAX_CINEMA, cortes.PLANO_ALVO_CINEMA) == (resolvedor.PLANO_MAX_CINEMA, resolvedor.PLANO_ALVO_CINEMA)
    # o cinético continua com o salto de 14%
    cin = cortes.reenquadrar_longos([p])
    assert cin[1]["enquadre"][0][1] == pytest.approx(1.14)


# ---------------- chip de série
def test_chip_serie_da_direcao(base):
    d = _cinema()
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    ch = [m for m in edl["motion"] if m["modelo"] == "chip_serie"]
    assert ch and all(m["props"] == {"serie": SERIE, "tese": TESE} for m in ch)
    g = next(m for m in edl["motion"] if m["id"] == "gancho")
    fecho = next(m for m in edl["motion"] if m["id"] == "fecho")
    nomes = [m for m in edl["motion"] if m["modelo"] == "chip"]
    assert nomes, "o caso de teste precisa de chip de nome"
    for m in ch:
        assert m["de"] >= g["ate"] - 1e-6 and m["ate"] <= fecho["de"] + 1e-6
        assert m["ate"] - m["de"] >= resolvedor.CHIP_SERIE_MIN
        for n in nomes:                                                        # mesmo canto: nunca junto do chip de nome
            assert m["ate"] <= n["de"] - resolvedor.CHIP_SERIE_FOLGA + 1e-6 or m["de"] >= n["ate"] + resolvedor.CHIP_SERIE_FOLGA - 1e-6
    # blocos seguidos com a mesma série: UM chip atravessa a transição (não sai e volta)
    bl = edl["blocos"]
    assert any(m["de"] < bl[1]["t1"] and m["ate"] > bl[2]["t0"] for m in ch)
    assert sum(1 for s in edl["sfx"] if s["som"] == loja_sfx_chip(base) and any(abs(s["t"] - m["de"]) < 1e-3 for m in ch)) == len(ch)


def loja_sfx_chip(base):
    return base[2].modelo("evento-reel")["sfx"]["chip"]


def test_chip_serie_do_bloco_manda_sobre_a_direcao(base):
    d = _cinema()
    d["blocos"][2]["serie"] = "mesa de negócios #013"
    d["blocos"][2]["tese_serie"] = "outra tese"
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    ch = [m for m in edl["motion"] if m["modelo"] == "chip_serie"]
    b3 = edl["blocos"][2]
    assert [m["props"]["serie"] for m in ch if m["de"] >= b3["t0"] - 1e-6] == ["mesa de negócios #013"]
    assert all(m["props"]["serie"] == SERIE for m in ch if m["ate"] <= b3["t0"] + 1e-6)
    # só no bloco, sem série na direção
    d = _cinema(serie=False)
    d["blocos"][1]["serie"] = SERIE
    edl = _resolver(base, d)
    ch = [m for m in edl["motion"] if m["modelo"] == "chip_serie"]
    b2 = edl["blocos"][1]
    assert ch and all(b2["t0"] - 1e-3 <= m["de"] and m["ate"] <= b2["t1"] + 1e-3 for m in ch)
    assert all("tese" not in m["props"] for m in ch)


def test_chip_serie_nao_nasce_por_cima_do_cartao():
    r = resolvedor.Resolvedor.__new__(resolvedor.Resolvedor)
    r.m = {"gancho": {"dur": 2.0}, "sfx": {"chip": "chip"}}
    r.d = {"serie": SERIE, "blocos": [{"id": "B1"}, {"id": "B2"}]}
    L = {"blocos": [{"t0": 0.0, "t1": 6.0}, {"t0": 6.4, "t1": 12.0}], "fecho_t": 11.0}
    motion = [{"id": "chip_B2_0", "modelo": "chip", "de": 5.0, "ate": 7.0},
              {"id": "tese_B2", "modelo": "cartao_tipo", "de": 7.0, "ate": 9.2}]
    sfx = []
    r._chip_serie(L, motion, sfx)
    ch = [m for m in motion if m["modelo"] == "chip_serie"]
    # sem gancho com texto_tela: começa no bloco; sai antes do chip de nome; volta só quando o cartão sai
    assert [(m["de"], m["ate"]) for m in ch] == [(0.0, 4.85), (9.2, 11.0)]
    assert [s["t"] for s in sfx] == [0.0]


# ---------------- contrato
def test_schema_da_direcao_limita_os_campos_novos():
    d = _cinema()
    d["blocos"][1]["serie"], d["blocos"][1]["tese_serie"] = "mesa #2", "tese curta"
    assert validar.erros("direcao", d) == []
    for mexe in (lambda x: x.update(estilo="filme"),
                 lambda x: x.update(serie="x" * 33),
                 lambda x: x.update(serie=""),
                 lambda x: x.update(tese_serie="x" * 61),
                 lambda x: x["blocos"][1].update(serie="x" * 33),
                 lambda x: x["blocos"][1].update(tese_serie=7),
                 lambda x: x["blocos"][0].update(serie_extra=True)):
        dd = copy.deepcopy(d)
        mexe(dd)
        assert validar.erros("direcao", dd), dd


def test_player_do_kit_registra_os_modelos_e_a_fonte():
    js = (KIT / "kit" / "player.js").read_text(encoding="utf-8")
    linha = js.split("const modelos =")[1].split("\n")[0]
    for nome in ("legenda_cinema", "chip_serie"):
        assert f'import {nome} from "./modelos/{nome}.js";' in js and (KIT / "kit" / "modelos" / f"{nome}.js").exists()
        assert f" {nome}," in linha or f" {nome} }}" in linha
    css = (KIT / "kit" / "tokens.css").read_text(encoding="utf-8")
    for arq in ("Inter-Light.otf", "Inter-Regular.otf"):
        assert (KIT / "assets" / "fonts" / arq).exists() and arq in css
        assert arq in (KIT / "assets" / "fonts" / "FONTES.txt").read_text(encoding="utf-8")
    assert '"Inter Fino"' in css and "Inter Fino" in js
    # a família "Inter" continua só com 500 e 900 (nenhum modelo antigo troca de peso sem querer)
    assert not any('font-family: "Inter"; font-weight: ' + p in css for p in ("300", "400"))


def test_zona_segura_mede_legenda_cinema_e_chip_serie_como_texto(tmp_path):
    import numpy as np
    from motor.etapas.qa import zona_segura as ZS
    cv2 = pytest.importorskip("cv2")
    assert not {"legenda_cinema", "chip_serie"} & ZS.TELA_CHEIA
    W, H = 1080, 1920
    dentro = np.zeros((H, W, 4), np.uint8)
    dentro[1300:1350, 200:880, 3] = 255                        # linha de legenda dentro da zona
    dentro[1100:1400, 100:980, 3] = np.maximum(dentro[1100:1400, 100:980, 3], 66)   # véu (alfa 0,26): não conta
    fora = dentro.copy()
    fora[1500:1540, 200:880, 3] = 255                          # texto abaixo de y 1480
    for nome, q in (("dentro", dentro), ("fora", fora)):
        d = tmp_path / nome
        d.mkdir()
        for n in range(0, 30):
            cv2.imwrite(str(d / f"quadro_{n:05d}.png"), q)
    for modelo in ("legenda_cinema", "chip_serie"):
        C = type("C", (), {"overlay_dir": str(tmp_path / "dentro"), "W": W, "H": H, "FPS": 30,
                           "edl": {"duracao": 1.0, "motion": [{"id": "x", "modelo": modelo, "de": 0.0, "ate": 1.0}]},
                           "quadro": staticmethod(lambda t: None), "salvar_quadro": staticmethod(lambda q, n: n)})
        assert ZS.checar(C)["ok"], modelo
        C.overlay_dir = str(tmp_path / "fora")
        r = ZS.checar(C)
        assert not r["ok"] and r["valor"]["pior_px"] > 0, modelo


@pytest.mark.parametrize("cena", ["teste-legenda-cinema.json", "teste-legenda-cinema-claro.json"])
def test_kit_checar_cenas_de_cinema(cena):
    """Regras do kit (checar.cjs) nas cenas de prova: legenda clara, dentro da zona segura e sem colisão, quadro a quadro."""
    if not shutil.which("node"):
        pytest.skip("sem node")
    r = subprocess.run(["node", str(KIT / "ferramentas" / "checar.cjs"), str(KIT / "cenas" / cena)], capture_output=True, text=True,
                       timeout=300, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "cannot find" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "tudo dentro das regras" in r.stdout
    assert ".mk-lcn-k" in r.stdout and ".mk-chip-serie" in r.stdout
