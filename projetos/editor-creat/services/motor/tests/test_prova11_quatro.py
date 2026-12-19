"""19/12 (prova 11, diretor de produção): duração calada, legenda fina, etiqueta virando título e «GENTE» no ouvido de quem
não usa fone."""
from types import SimpleNamespace

from motor.etapas import conserto_local as CL
from motor.etapas import credito_selo as CS
from motor.etapas import duracao_pedida as DP
from motor.etapas.montagem import overlay as OV


# 1) duração
def test_duracao_do_pedido_pelo_campo_e_pelo_texto():
    assert DP.do_pedido({"duracao_alvo": 90}) == 90
    assert DP.do_pedido({"texto": "Não muda: 1:30, cliente só pela voz"}) == 90
    assert DP.do_pedido({"texto": "um filme de 60 segundos"}) == 60
    assert DP.do_pedido({"texto": "sem tempo"}, {"duracao_alvo": 45}) == 45


def test_filme_longe_do_pedido_vira_risco_e_aviso():
    edl = {"duracao": 61.5, "qa": {"riscos": ["fala F03.25: «gestão» saiu do filme antes de montar"]}}
    f = DP.marcar(edl, {"texto": "1:30"})
    assert f and f.startswith(DP.PREFIXO) and "90 s" in f and "61 s" in f and "saíram" in f
    assert edl["origem"]["duracao_pedida"] == 90 and edl["qa"]["riscos"][-1] == f
    r = DP.checar(SimpleNamespace(edl=edl))
    assert r["ok"] is False and r["bloqueia"] is False and "90 s" in r["detalhe"]
    perto = {"duracao": 86.0}
    assert DP.marcar(perto, {"texto": "1:30"}) is None and not perto.get("qa", {}).get("riscos")


# 2) legenda
def test_legenda_cinema_nunca_fina_pequena_ou_espacada():
    p = OV.piso_leitura_cinema({"tamanho": 42, "peso": 400, "espaco": "0.2em", "veu": False})
    assert p["tamanho"] >= 60 and p["peso"] >= 700 and p["espaco"] == "0.05em" and p["veu"] is True
    assert OV.piso_leitura_cinema({"tamanho": 80, "peso": 800, "espaco": "0.02em"})["tamanho"] == 80


def test_contraste_abaixo_de_3_segura():
    from motor.etapas.qa import legenda_contraste as LC
    assert LC.MINIMO_BLOQUEIO == 3.0


# 3) etiqueta de crédito
def test_etiqueta_de_credito_vira_selo_pequeno():
    edl = {"motion": [{"id": "t", "modelo": "palavra_tela", "de": 8.4, "ate": 9.6, "props": {"texto": "CLIENTE · FORA DE QUADRO", "cor": "vermelho"}},
                      {"id": "g", "modelo": "palavra_tela", "de": 1, "ate": 2, "props": {"texto": "TRAGO ENERGIA"}},
                      {"id": "m", "modelo": "palavra_tela", "de": 3, "ate": 4, "props": {"texto": "O CAMINHO PRO SIM"}}]}
    notas = CS.aplicar(edl)
    assert len(notas) == 1
    assert edl["motion"][0]["modelo"] == "chip" and edl["motion"][0]["props"] == {"nome": "Cliente", "cargo": "FORA DE QUADRO"}
    assert edl["motion"][1]["modelo"] == "palavra_tela" and edl["motion"][2]["modelo"] == "palavra_tela"


# 4) a palavra do fone na câmera de quem usa o fone
def _edl_fone():
    return {"duracao": 60.0,
            "planos": [{"id": "P00", "fonte": "C01", "t0": 0.0, "t1": 2.0}, {"id": "P01", "fonte": "C01", "t0": 2.0, "t1": 4.7},
                       {"id": "P02", "fonte": "C04", "t0": 4.7, "t1": 7.2}, {"id": "P20", "fonte": "C04", "t0": 33.0, "t1": 35.5},
                       {"id": "P23", "fonte": "C04", "t0": 38.0, "t1": 44.8}],
            "voz": [{"id": "V1", "fonte": "C01", "fala": "F01.9", "bloco": "B1", "t0": 0.0, "t1": 4.7}],
            "blocos": [{"id": "B1", "t0": 0.2, "t1": 6.5}],
            "efeitos": [{"id": "ef_B5_0", "tipo": "janela_tela", "de": 33.0, "ate": 35.4, "plano": "P20"},
                        {"id": "ef_B6_1", "tipo": "texto_objeto", "de": 41.4, "ate": 44.0, "plano": "P23", "ancora": "boca", "texto": "TRAGO ENERGIA"},
                        {"id": "ef_B1_c0", "tipo": "texto_objeto", "de": 1.97, "ate": 4.57, "plano": "P01", "ancora": "orelha", "texto": "GENTE", "sentido": "entra"}],
            "origem": {"itens_pedido": [{"id": "fone", "descricao": "palavras entram na concha do fone: «GENTE» (bloco B1)", "efeito": "texto_objeto",
                                         "bloco": "B1", "ref": "ef_B1_c0", "quando": [1.97, 4.57], "entrou": True,
                                         "spec": {"tipo": "texto_objeto", "sobre": "F01.9", "texto": "GENTE", "sentido": "entra", "ancora": "orelha"}}]}}


def test_fonte_do_fone_e_a_dos_outros_efeitos_e_microfone_nao_e_fone():
    edl = _edl_fone()
    assert CL.fonte_do_fone(edl, sem="ef_B1_c0") == "C04"
    assert not CL.e_do_fone({"descricao": "palavras saem do microfone e viram título", "spec": {"ancora": "boca"}})
    assert CL.e_do_fone(edl["origem"]["itens_pedido"][0])


def test_palavra_do_fone_vai_para_a_camera_do_fone():
    from motor.etapas.qa import pedido_atendido as PA
    edl = _edl_fone()
    olho = {"respostas": {"fone": {"atendido": False, "confianca": 0.9, "justificativa": "o homem não usa fone"}}}
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), olho)
    novo, feitos, rest = CL.consertar(edl, {"checagens": [{"id": "pedido_atendido", "ok": False, "bloqueia": True,
                                                          "valor": {"itens": [], "conceito": linhas}, "detalhe": "x"}]})
    e = next(x for x in novo["efeitos"] if x["id"] == "ef_B1_c0")
    assert e["plano"] == "P02" and any("câmera de quem usa o fone" in f for f in feitos)


# prova 12: o fecho sem logo (cartão de texto) ganha a logo da marca da peça sem diretor
def _edl_fecho():
    return {"duracao": 87.5, "motion": [{"id": "fecho", "modelo": "cartao_tipo", "de": 85.7, "ate": 87.5,
                                          "props": {"partes": ["Tá na linha?", "*Chama a creat.MTT.*", "@creat.mtt"], "cor": "vermelho"}}],
            "origem": {"marca": {"dona": "creat", "nome": "creat.MTT", "logo": "assets/marca/logo_creatMTT_studio_claro.svg", "arroba": "@creat.mtt"}}}


def test_fecho_de_texto_vira_fecho_com_logo_e_arroba():
    from motor import pedido as PED
    edl = _edl_fecho()
    notas = CL.logo_no_fecho(edl)
    f = edl["motion"][0]
    assert notas and f["modelo"] == "fecho_logo" and f["props"]["logo"].endswith(".svg") and f["props"]["arroba"] == "@creat.mtt"
    assert f["props"]["cta"] == ["TÁ NA LINHA?", "*CHAMA A CREAT.MTT.*"]
    assert PED.atende({"id": "com_logo"}, edl) is True
    assert CL.logo_no_fecho(edl) == []                          # já está certo: não mexe de novo


def test_peca_sem_logo_vetor_nao_ganha_logo_inventada():
    edl = _edl_fecho()
    edl["origem"]["marca"]["logo"] = "marcas/x/logo.png"
    assert CL.logo_no_fecho(edl) == []


def test_conserto_resolve_regra_do_arroba_e_pedido_da_logo_sem_diretor():
    edl = _edl_fecho()
    qa = {"checagens": [
        {"id": "regra_memoria", "ok": False, "bloqueia": True, "valor": {"falhas": ["c_arroba_fecho"]}, "detalhe": "x"},
        {"id": "pedido_atendido", "ok": False, "bloqueia": True, "detalhe": "x",
         "valor": {"itens": [{"item": "com_logo", "texto": "Voltar a logo", "estado": "nao_atendido"}], "conceito": []}}]}
    novo, feitos, rest = CL.consertar(edl, qa)
    assert rest == [] and any("logo animada" in f for f in feitos) and novo["motion"][0]["modelo"] == "fecho_logo"
