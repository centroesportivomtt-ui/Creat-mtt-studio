"""fecho_logo (02/12/2026): a vinheta com a logo animada da creat.MTT é tratada como fecho em todo o motor:
logo conferida a 100%, fora da medida de zona segura (tela cheia), cobre a legenda e a evidência da logo sai depois do pouso."""
import pathlib

from motor.etapas import sem_fala as SF
from motor.etapas.montagem import overlay as OV
from motor.etapas.qa import logo_100 as L100
from motor.etapas.qa import olho_ia as OI
from motor.etapas.qa import zona_segura as ZS

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"


def test_modelo_existe_e_esta_registrado_no_kit():
    assert (KIT / "kit" / "modelos" / "fecho_logo.js").exists()
    assert "fecho_logo" in (KIT / "kit" / "player.js").read_text(encoding="utf-8")


def test_fecho_logo_e_tela_cheia_e_cobre_a_legenda():
    assert "fecho_logo" in ZS.TELA_CHEIA
    assert "fecho_logo" in OV.COBRE_LEGENDA
    pal = [[9.0, 9.3, "a", 0], [9.3, 9.8, "creat", 1], [9.8, 10.25, "entrega", 0]]
    fecho = {"id": "fecho", "modelo": "fecho_logo", "de": 10.656, "ate": 12.0}
    cam = OV.camadas_legenda({"duracao": 12.0, "motion": [fecho],
                              "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": pal}})
    assert cam and max(c["ate"] for c in cam) <= fecho["de"] + 1e-6


def test_logo_do_fecho_logo_conferida_sem_ampliar():
    C = type("C", (), {"edl": {"motion": [{"id": "fecho", "modelo": "fecho_logo", "de": 10.0, "ate": 13.6, "props": {"cta": ["SIGA"]}}]}})
    usos = L100._usos(C)
    assert usos and usos[0]["logo"] == L100.PADRAO_LOGO and usos[0]["tela"] == 780
    assert usos[0]["t"] >= 11.4                       # depois da batida: o .MTT já foi escrito


def test_evidencia_da_logo_depois_do_pouso():
    assert SF.pouso_logo({"fecho": {"modelo": "fecho_logo"}}) == 1.8
    assert SF.pouso_logo({"fecho": {"modelo": "fecho"}}) == 0.6
    edl = {"duracao": 13.6, "motion": [{"id": "fecho", "modelo": "fecho_logo", "de": 10.0, "ate": 13.6, "props": {"cta": ["SIGA"]}}]}
    pontos = OI.pontos_de_risco(edl)
    assert any("logo/fecho (fecho_logo)" in str(p.get("motivo")) for p in pontos), pontos
