"""Efeitos sonoros variados (09/12): um som por transição, nunca o mesmo seguido, variando pelo tipo da transição."""
from __future__ import annotations

import copy
import json
import pathlib

import numpy as np
import pytest
import validar

from motor import sfx_variado as SV
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import trilha as TR
from motor.etapas.montagem.comum import SR, Fontes

EXEMPLO = pathlib.Path(__file__).resolve().parents[3] / "packages" / "schemas" / "exemplos" / "edl.json"

# 8 transições como o resolvedor marca: (fx, som do modelo, corte)
OITO = [("whip", "whip", 2.0), ("whip", "whip", 4.0), ("chicote", "whip", 6.0), ("flash", "risco", 8.0),
        ("whip", "whip", 10.0), ("fade", None, 12.0), ("impacto", "impacto", 14.0), ("mascara", "mascara", 16.0)]
AUGE = 10.0


def _sfx(trans=OITO):
    out = [{"t": 0.0, "som": "abre", "g": -6, "pan": 0}, {"t": 3.1, "som": "chip", "g": -10, "pan": 0}]
    for fx, som, corte in trans:
        out.append({"t": round(corte - (0.12 if fx == "whip" else 0), 3), "som": som or "cta", "g": -5, "pan": 0,
                    "_transicao": {"fx": fx, "corte": corte}})
    return out


def _trans(sfx):
    return sorted((c for c in sfx if c.get("transicao")), key=lambda c: c["t"])


def test_oito_transicoes_nao_repetem_seguido_e_variam_por_tipo():
    sfx = _sfx()
    reg = SV.variar(sfx, auges=[AUGE], semente="p_teste")
    tr = _trans(sfx)
    assert len(tr) == len(reg) == 8
    sons = [c["som"] for c in tr]
    assert all(a != b for a, b in zip(sons, sons[1:])), sons                       # nunca o mesmo seguido
    assert max(sons.count(s) for s in sons) <= SV.MAX_USOS                           # no máximo 2 vezes no filme
    tipos = [c["transicao"]["tipo"] for c in tr]
    assert tipos == ["whoosh", "whoosh", "whoosh", "corte_seco", "riser", "ambiencia", "impacto", "whoosh"]
    for c in tr:                                                                     # o som vem do banco do tipo (ou é o do modelo)
        t = c["transicao"]
        assert c["som"] in SV.BANCO[t["tipo"]] or c["som"] == t["de"]
    assert len(set(sons)) >= 6                                                       # variedade de verdade
    assert tr[0]["som"] == "whip"                                                   # a 1a fica com o som que o modelo pediu
    assert not any("_transicao" in c for c in sfx)                                   # a marca de trabalho não vaza para o EDL


def test_riser_termina_no_corte_do_auge_e_o_nivel_nunca_sobe():
    sfx = _sfx()
    SV.variar(sfx, auges=[AUGE], semente="p_teste")
    riser = next(c for c in sfx if (c.get("transicao") or {}).get("tipo") == "riser")
    assert riser["t"] == AUGE and riser["ancora"] == "fim" and riser["som"] in SV.BANCO["riser"]
    for c in _trans(sfx):
        assert c["g"] <= -5 and c["g"] <= SV.TETO_DB[c["transicao"]["tipo"]]


def test_mesma_edl_mesmo_resultado_e_projeto_muda_o_arranjo():
    a, b = _sfx(), _sfx()
    SV.variar(a, auges=[AUGE], semente="p_teste")
    SV.variar(b, auges=[AUGE], semente="p_teste")
    assert a == b
    arranjos = set()
    for p in ("p1", "p2", "p3", "p4", "p5", "p6"):
        x = _sfx()
        SV.variar(x, auges=[AUGE], semente=p)
        arranjos.add(tuple(c["som"] for c in _trans(x)))
    assert len(arranjos) > 1


def test_oito_whips_seguidos_rodam_o_banco_sem_repetir():
    sfx = _sfx([("whip", "whip", 2.0 + 2 * k) for k in range(8)])
    SV.variar(sfx, semente="p_whips")
    sons = [c["som"] for c in _trans(sfx)]
    assert all(a != b for a, b in zip(sons, sons[1:])) and max(sons.count(s) for s in sons) <= 2
    assert all(s in SV.BANCO["whoosh"] or s == "whip" for s in sons)


def test_modo_que_desliga_som_nao_traz_de_volta_pela_variacao():
    sfx = _sfx([("chicote", "whip", 2.0 + 2 * k) for k in range(6)])
    SV.variar(sfx, semente="p_serio", evitar={"abre", "chip", "embaralha", "impacto", "risco"})
    assert not {c["som"] for c in _trans(sfx)} & {"abre", "chip", "embaralha", "impacto", "risco"}


def test_som_igual_de_outro_evento_logo_ao_lado_nao_entra():
    sfx = [{"t": 1.95, "som": "whoosh_curto", "g": -10, "pan": 0},
           {"t": 1.88, "som": "whip", "g": -5, "pan": 0, "_transicao": {"fx": "whip", "corte": 2.0}},
           {"t": 3.88, "som": "whip", "g": -5, "pan": 0, "_transicao": {"fx": "whip", "corte": 4.0}},
           {"t": 3.9, "som": "whoosh_curto", "g": -10, "pan": 0}]
    SV.variar(sfx, semente="x")
    assert sfx[2]["som"] not in ("whip", "whoosh_curto")


def test_edl_com_o_registro_passa_no_contrato():
    edl = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    sfx = _sfx()
    SV.variar(sfx, auges=[AUGE], semente="p_teste")
    edl["sfx"] = sfx
    assert validar.erros("edl", edl) == []


def test_variacoes_sintetizadas_curtas_sem_estalo_e_no_nivel_do_kit():
    for nome in SV.VARIANTES:
        x = SV.sintetizar_variante(nome)
        assert x is not None and np.isfinite(x).all()
        assert abs(20 * np.log10(np.abs(x).max()) - SV.PICO_DB) < 0.1
        assert abs(x[0]) < 1e-3 and abs(x[-1]) < 1e-3                               # rampa nas pontas: nada de corte seco
    for nome in SV.BANCO["corte_seco"]:
        assert 0.03 <= len(SV.sintetizar_variante(nome)) / SR <= 0.15               # microsom de corte: 30 a 150 ms
    assert SV.sintetizar_variante("whip") is None                                   # nome de fora do banco: síntese antiga


def test_mix_com_as_transicoes_variadas_fica_sob_a_voz_e_abaixo_de_menos_1_dbtp(tmp_path):
    N = SR * 18
    t = np.arange(N) / SR
    rng = np.random.default_rng(7)
    voz = (0.25 * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t)) * ((t % 4) < 3)).astype(np.float32)
    voz += (0.01 * rng.standard_normal(N)).astype(np.float32)
    mus = (0.05 * rng.standard_normal((N, 2))).astype(np.float32)
    sfx = _sfx()
    SV.variar(sfx, auges=[AUGE], semente="p_teste")
    edl = {"duracao": N / SR, "formato": {"fps": 30}, "trilha": {"ganho_db": -16}, "master": {"lufs": -14, "tp": -1.0},
           "sfx": sfx, "planos": [], "fontes": {}, "tom_sala": None}
    fx, rel = TR.montar_sfx(edl, None)
    assert [x["som"] for x in rel["transicoes"]] == [c["som"] for c in _trans(sfx)]
    riser = next(x for x in rel["transicoes"] if x["tipo"] == "riser")
    fim = int(round((riser["t"] + 1 / 30) * SR))
    assert np.abs(fx[fim - int(0.05 * SR):fim]).max() > 10 * np.abs(fx[fim + 10:fim + int(0.05 * SR)]).max()   # termina NO corte
    r = MIX.mixar(edl, voz, mus, fx, Fontes(edl), tmp_path, codec=lambda z: z)
    assert r["true_peak_db"] <= -1.0
    assert r["voz_sobre_cama_db"] is not None and r["voz_sobre_cama_db"] >= 6.0


@pytest.fixture(scope="module")
def base():
    from b_sintetico import analise
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def test_resolvedor_registra_o_som_de_cada_transicao(base):
    from b_sintetico import TRILHAS, direcao
    from motor.etapas import resolvedor
    an, cat, loja = base
    m = loja.modelo("evento-reel")
    edl = resolvedor.resolver(direcao(), cat, [an], m, TRILHAS, vocabulario=loja.vocabulario())
    tr = _trans(edl["sfx"])
    assert tr, "a direção de teste tem transição com som"
    assert all(c["transicao"]["de"] and c["transicao"]["fx"] for c in tr)
    sons = [c["som"] for c in tr]
    assert all(a != b for a, b in zip(sons, sons[1:]))
    assert validar.erros("edl", edl) == []
    assert edl == resolvedor.resolver(direcao(), cat, [an], copy.deepcopy(m), TRILHAS, vocabulario=loja.vocabulario())
