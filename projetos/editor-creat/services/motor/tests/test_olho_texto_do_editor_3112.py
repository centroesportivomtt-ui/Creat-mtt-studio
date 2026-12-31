"""31/12/2026: a revisão por IA parou um filme pronto porque não reconheceu o @ que o próprio editor escreveu no fecho de texto."""
import pytest

from motor.etapas.qa import olho_ia as O

EDL = {"duracao": 20.0, "formato": {"w": 1080, "h": 1920, "fps": 30}, "planos": [], "voz": [], "fx": [], "legendas": {"palavras": []}, "qa": {}, "motion": [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["*ENERGIA* PURA", "AO VIVO"]}},
                  {"id": "fecho", "modelo": "cartao_tipo", "de": 18.2, "ate": 20.0, "props": {"partes": ["SUA", "*FESTA INESQUECÍVEL*", "@creat.mtt"], "cor": "vermelho",
                                                                                            "logo": "assets/marca/logo.svg"}}]}


def _d(desc, tipo="texto_invertido_ou_errado"):
    return {"tipo": tipo, "descricao": desc}


def test_o_arroba_do_fecho_entra_na_lista():
    assert "@creat.mtt" in O.textos_do_filme(EDL) and "@creat.mtt" in O.lista_para_o_olho(EDL)
    assert any("@creat.mtt" in (p["esperado"] or "") for p in O.pontos_de_risco(EDL) if p["t"] > 18.2)


@pytest.mark.parametrize("desc", [
    "O texto '@CREAT.MTT' inserido pela edição no centro da tela não está na lista de textos aprovados.",
    "O texto '@CREAT.MTT' na tela não consta nos textos esperados ou na lista de textos do filme.",
    "O texto «SUA FESTA INESQUECÍVEL» não faz parte dos textos do filme.",
])
def test_texto_que_o_editor_escreveu_nao_segura_o_filme(desc):
    assert O.texto_do_proprio_editor(_d(desc), EDL, 19.3)


@pytest.mark.parametrize("desc,t", [
    ("O texto 'OFERTA RELÂMPAGO' não está na lista de textos aprovados.", 19.3),                      # intruso de verdade
    ("O texto '@CREAT.MTT' não está na lista de textos aprovados.", 1.0),                              # certo, mas em outro instante
    ("O texto '@CREAT.MTT' está cortado pela borda e não consta na lista de textos.", 19.3),           # defeito de desenho
    ("O texto '@CREAT.MTT' aparece espelhado e não está na lista de textos.", 19.3),
    ("O texto 'logo.svg' não está na lista de textos aprovados.", 19.3),                               # caminho de arquivo na tela é defeito
    ("Um texto estranho não está na lista de textos aprovados.", 19.3),                                # não diz qual
    ("O texto '@CREAT.MTT' aparece em dobro, o que não está previsto nos textos.", 19.3),
    ("O texto '@CREAT.MTT' não aparece no cartão, apesar de estar na lista.", 19.3),
    ("O texto '@CREAT.MTT' não corresponde ao texto falado.", 19.3),
    ("O texto '@CREAT.MTT' e o texto 'XYZW' não estão na lista de textos.", 19.3),
])
def test_defeito_de_verdade_continua_segurando(desc, t):
    assert O.texto_do_proprio_editor(_d(desc), EDL, t) is None
    assert O.texto_do_proprio_editor(_d(desc, "quadro_quebrado"), EDL, t) is None
