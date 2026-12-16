"""16/12 (achado no ar, Super Kal v22): a moldura de cartão do kit desenha a assinatura da creat.MTT (monograma, «creat.MTT»
e ®) no rodapé sempre que `assinatura` não é false. Em peça de cliente isso passou pela conferência (a prop não estava no
EDL) e só foi visto nos quadros. Agora a trava de marca desliga a assinatura e a conferência conta o padrão do kit."""
from __future__ import annotations

import copy
import json
import pathlib

import pytest

from motor import marca as MARCA
from motor.etapas.qa import marca_da_peca

REAL = pathlib.Path("/tmp/claude-0/sk/v22/edl.json")
PERFIL = {"dona": MARCA.CLIENTE, "slug": "super-kal", "nome": "Super Kal", "por": "teste", "logo": "marcas/super-kal/logo.svg"}


def _edl(*motion):
    return {"origem": {"marca": {"dona": MARCA.CLIENTE, "nome": "Super Kal"}}, "motion": list(motion), "legendas": {"palavras": []}}


def test_moldura_sem_assinatura_false_conta_como_casa_em_peca_de_cliente():
    edl = _edl({"id": "moldura_B4", "modelo": "moldura_cartao", "de": 30.0, "ate": 32.4, "props": {"x": 0.07}})
    r = marca_da_peca.conferir_edl(edl)
    assert r["ok"] is False and "moldura de cartão" in r["detalhe"]


def test_trava_desliga_a_assinatura_da_moldura_e_a_conferencia_passa():
    edl = _edl({"id": "moldura_B4", "modelo": "moldura_cartao", "de": 30.0, "ate": 32.4, "props": {"x": 0.07}})
    MARCA.aplicar_no_edl(edl, PERFIL)
    assert edl["motion"][0]["props"]["assinatura"] is False
    assert marca_da_peca.conferir_edl(edl)["ok"] is True


def test_moldura_em_peca_da_casa_continua_com_a_assinatura():
    edl = {"origem": {"marca": {"dona": MARCA.CASA}}, "motion": [{"id": "m", "modelo": "moldura_cartao", "props": {}}]}
    MARCA.aplicar_no_edl(edl, {"dona": MARCA.CASA})
    assert "assinatura" not in edl["motion"][0]["props"]
    assert marca_da_peca.conferir_edl(edl)["ok"] is True


def test_papel_de_cliente_troca_a_aba_71_e_tira_assinatura_e_arroba_padrao():
    edl = _edl({"id": "p", "modelo": "papel", "props": {"modo": "cartao", "assinatura": {"de": 3.0}, "arroba": {"de": 4.0}}})
    assert marca_da_peca.conferir_edl(copy.deepcopy(edl))["ok"] is False
    MARCA.aplicar_no_edl(edl, PERFIL)
    p = edl["motion"][0]["props"]
    assert p["aba"] == "Super Kal" and "assinatura" not in p and "arroba" not in p
    assert marca_da_peca.conferir_edl(edl)["ok"] is True


def test_edl_real_da_v22_e_segurado_e_a_trava_resolve():
    if not REAL.exists():
        pytest.skip("sem o EDL real da v22 nesta máquina")
    edl = json.loads(REAL.read_text(encoding="utf-8"))
    r = marca_da_peca.conferir_edl(copy.deepcopy(edl))
    assert r["ok"] is False and r["valor"]["onde"] == ["moldura_B4", "moldura_B5"]
    MARCA.aplicar_no_edl(edl, PERFIL)
    assert marca_da_peca.conferir_edl(edl)["ok"] is True


class _C:
    def __init__(self, edl):
        self.edl = edl


def test_regra_memoria_segura_a_marca_da_casa_mesmo_sem_a_regra_na_memoria(monkeypatch):
    """No ar a conferência da v22 rodou 5 regras da memória e nenhuma era a da marca: a checagem própria nem estava na lista."""
    from motor.etapas.qa import regra_memoria as RM
    from motor.memoria import loja as L

    class Vazia:
        def avaliar_edl(self, edl):
            return []

        def checagens_da_peca(self, edl):
            return []
    monkeypatch.setattr(L, "Loja", Vazia)
    edl = _edl({"id": "moldura_B4", "modelo": "moldura_cartao", "de": 30.0, "ate": 32.4, "props": {}})
    r = RM.checar(_C(edl))
    assert r["ok"] is False and r["valor"]["falhas"] == ["c_marca_da_peca"]

    class Quebrada:
        def __init__(self):
            raise RuntimeError("sem banco")
    monkeypatch.setattr(L, "Loja", Quebrada)
    assert RM.checar(_C(edl))["ok"] is False
    edl_ok = copy.deepcopy(edl)
    MARCA.aplicar_no_edl(edl_ok, PERFIL)
    monkeypatch.setattr(L, "Loja", Vazia)
    assert RM.checar(_C(edl_ok))["ok"] is True
