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
    assert usos and usos[0]["logo"] == L100.PADRAO_LOGO and usos[0]["tela"] == 800
    assert usos[0]["t"] >= 12.0                       # MTT escrito (1,65 s) e STUDIO pousado (~2,0 s)


def test_evidencia_da_logo_depois_do_pouso():
    assert SF.pouso_logo({"fecho": {"modelo": "fecho_logo"}}) == 2.2
    assert SF.pouso_logo({"fecho": {"modelo": "fecho"}}) == 0.6
    edl = {"duracao": 13.6, "motion": [{"id": "fecho", "modelo": "fecho_logo", "de": 10.0, "ate": 13.6, "props": {"cta": ["SIGA"]}}]}
    pontos = OI.pontos_de_risco(edl)
    assert any("logo/fecho (fecho_logo)" in str(p.get("motivo")) for p in pontos), pontos


class _Ctx:
    """Contexto mínimo do QA: sem vídeo (quadro None), só o EDL."""
    fontes = None

    def __init__(self, motion, logos=()):
        self.edl = {"motion": motion, "qa": {"logos": list(logos)}}

    def quadro(self, t):
        return None


def test_padrao_da_casa_e_o_vetor_oficial_e_o_kit_usa_o_mesmo():
    """A marca padrão é o vetor OFICIAL (creat.MTT STUDIO). A versão não oficial vetorizada por engano (02/12) não existe
    mais em SVG, e nenhum modelo do kit tem logo_creatMTT_claro/escuro (PNG ou SVG antigo) como padrão."""
    assert L100.PADRAO_LOGO == "assets/marca/logo_creatMTT_studio_claro.svg" and (KIT / L100.PADRAO_LOGO).is_file()
    assert (KIT / "assets" / "marca" / "logo_creatMTT_studio_escuro.svg").is_file()
    for velho in ("logo_creatMTT_claro.svg", "logo_creatMTT_escuro.svg"):
        assert not (KIT / "assets" / "marca" / velho).exists(), velho
    marca = (KIT / "kit" / "marca.js").read_text(encoding="utf-8")
    assert f'MARCA_CLARA = "{L100.PADRAO_LOGO}"' in marca and 'MARCA_ESCURA = "assets/marca/logo_creatMTT_studio_escuro.svg"' in marca
    for m in ("fecho_logo.js", "fecho.js", "fecho2.js", "selo.js", "cartao_tipo.js"):
        js = (KIT / "kit" / "modelos" / m).read_text(encoding="utf-8")
        assert "logo_creatMTT_claro" not in js and "logo_creatMTT_escuro" not in js, m
        assert "MARCA_CLARA" in js or "MARCA_ESCURA" in js, m          # o padrão vem do marca.js (vetor oficial)
    svg = (KIT / L100.PADRAO_LOGO).read_text(encoding="utf-8")
    for g in ('id="creat"', 'id="ponto"', 'id="mtt"', 'id="studio"', 'id="guia"', 'id="g-0" data-largura='):
        assert g in svg, g                                               # a estrutura que o fecho_logo lê


def test_fecho_logo_com_o_padrao_novo_passa():
    r = L100.checar(_Ctx([{"id": "fecho", "modelo": "fecho_logo", "de": 10.0, "ate": 13.6, "props": {"cta": ["SIGA"]}}],
                         [{"t": 11.8, "chave": L100.PADRAO_LOGO}]))
    assert r["ok"] and len(r["valor"]) == 1 and r["valor"][0]["vetor"], r


def test_logo_png_reprova_com_a_regra_e_o_conserto():
    png = "assets/marca/logo_creatMTT_claro.png"
    r = L100.checar(_Ctx([{"id": "fecho", "modelo": "fecho_logo", "de": 10.0, "ate": 13.6, "props": {"logo": png, "larguraLogo": 600}}]))
    assert not r["ok"] and r["valor"][0]["erro"] == "não é vetor"
    assert "02/12/2026" in r["detalhe"] and "SVG" in r["detalhe"]
    assert "ponha o SVG da marca em assets/marca ou nas marcas do projeto e aponte a camada para ele" in r["detalhe"]
    assert "logo_creatMTT_studio_claro.svg" in r["detalhe"]   # o vetor oficial da casa é apontado na mensagem


def test_logo_do_cliente_em_png_reprova_e_mascote_nao():
    r = L100.checar(_Ctx([{"id": "fecho", "modelo": "fecho", "de": 0, "ate": 3, "props": {"logo_cliente": "assets/marca/logo_creatMTT_escuro.png"}}]))
    assert not r["ok"] and any(v.get("erro") == "não é vetor" for v in r["valor"])
    usos = L100._usos(_Ctx([{"id": "m", "modelo": "rotulo", "de": 0, "ate": 3, "props": {"src": "marcas/x/mascote/placa.png"}}]))
    assert usos and usos[0]["vetor_obrigatorio"] is False
