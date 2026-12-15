"""Onda 2 da releitura (15/12), frente da marca (C1, itens críticos 3 e 4): perfil de marca por peça.

Decisão do dono (15/12): em filme de CLIENTE a creat.MTT não aparece dentro da peça (nem logo, nem @creat.mtt, nem
"// creat.MTT", nem chip ou cargo da casa); o crédito vai no texto do post. Sem logo vetorial do cliente, o editor não
inventa: fecho sem logo e aviso na mesa pedindo o arquivo.

Cada teste daqui falha no código de antes de 15/12 (o perfil não existia: o resolvedor punha a casa em todo filme e a única
regra de marca da conferência exigia o @ da creat no fecho) e passa no novo.
"""
import copy

import validar
from b_sintetico import TRILHAS, analise, direcao

from motor import marca as MARCA
from motor.etapas import catalogo, resolvedor
from motor.etapas.qa import marca_da_peca, regra_memoria
from motor.memoria.loja import Loja, avaliar

PEDIDO_SUPER_KAL = {"texto": "Reel do Grupo Super Kal (supermercado) com as 4 gravações de hoje (15/12). Modo ULTRA: o dono pede "
                             "edição sempre num modo criativo diferente e inovador, que vire diferencial dentro de um vídeo normal.",
                    "tipo_video": "auto", "modo": "ultra"}


def _existe(cadastradas: dict[str, str | None]):
    """Consulta de marca como a da direção: existe(slug) e .chave_logo(slug) -> vetor (None = sem como vetorizar)."""
    def existe(s):
        return s in cadastradas

    existe.chave_logo = lambda s: cadastradas.get(s)
    return existe


def _resolver(d=None, an=None, **kw):
    an = an or analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    return resolvedor.resolver(d or direcao(), cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def _camada(edl, ident):
    return next((m for m in edl["motion"] if m["id"] == ident), None)


# ------------------------------------------------------------------ (a) de quem é a peça
def test_de_quem_e_a_peca():
    assert MARCA.perfil_da_peca()["dona"] == "creat"                                     # sem nada: a casa (como sempre)
    p = MARCA.perfil_da_peca(pedido=PEDIDO_SUPER_KAL)                                    # o pedido real do Super Kal (sem campo cliente)
    assert (p["dona"], p["slug"], p["nome"]) == ("cliente", "super-kal", "Super Kal")
    assert MARCA.perfil_da_peca(cliente="super_kal")["slug"] == "super-kal"             # o cliente escolhido no site
    # a logo do Super Kal no ar é quadrada (2048x2048): no fecho ela não desce até o convite
    quadrada = MARCA.perfil_da_peca(cliente="super-kal", cadastradas=[{"slug": "super-kal", "nome": "Super Kal", "medidas": {"w": 2048, "h": 2048}}])
    assert quadrada["largura_logo"] == 380
    assert MARCA.perfil_da_peca(pedido={"texto": "reel"}, nome_projeto="Super Kal 15-12 (ultra)")["dona"] == "cliente"
    # o pedido diz que é da casa: vence o nome do cliente citado
    assert MARCA.perfil_da_peca(pedido={"texto": "bastidor da creat gravando no Super Kal"})["dona"] == "creat"
    assert MARCA.perfil_da_peca(cliente="creat-mtt")["dona"] == "creat" and MARCA.perfil_da_peca(cliente="marcos")["dona"] == "creat"
    # marca cadastrada no armazenamento (marcas/<slug>) citada no pedido
    cad = [{"slug": "moto-center", "nome": "Moto Center"}]
    p = MARCA.perfil_da_peca(pedido={"texto": "comunicado da Moto Center para os clientes"}, cadastradas=cad)
    assert (p["dona"], p["slug"], p["nome"]) == ("cliente", "moto-center", "Moto Center")
    # quem chama sem o pedido (a direção de hoje só passa o cliente): vale o que a direção põe na tela
    d = direcao()
    d["gancho"]["texto_tela"] = ["GENTE DO SUPER KAL"]
    assert MARCA.perfil_da_peca(direcao=d)["dona"] == "cliente"
    assert MARCA.perfil_da_peca(direcao=direcao())["dona"] == "creat"


# ------------------------------------------------------------------ (b) peça da casa continua igual
def test_peca_da_casa_continua_com_a_marca_da_casa():
    edl = _resolver()
    assert validar.erros("edl", edl) == []
    assert edl["origem"]["marca"]["dona"] == "creat"
    assert _camada(edl, "gancho")["props"]["sobrelinha"] == "// creat.MTT"
    fe = _camada(edl, "fecho")
    assert fe["modelo"] == "fecho" and fe["props"]["arroba"] == "@creat.mtt" and fe["props"]["logo"] == MARCA.LOGO_CASA
    assert marca_da_peca.conferir_edl(edl)["ok"]


# ------------------------------------------------------------------ (b) e (e) peça de cliente com vetor: zero creat
def test_peca_de_cliente_com_logo_vetorial_sem_creat_nenhuma():
    edl = _resolver(cliente="Super Kal", marca_existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    assert validar.erros("edl", edl) == []
    assert edl["origem"]["marca"]["dona"] == "cliente" and edl["origem"]["marca"]["slug"] == "super-kal"
    assert MARCA.ocorrencias_da_casa(edl)["tela"] == []
    assert "sobrelinha" not in _camada(edl, "gancho")["props"] or not _camada(edl, "gancho")["props"]["sobrelinha"]
    assert not any(m["modelo"] == "chip" and m["props"].get("nome") == "Marcos" for m in edl["motion"])     # chip da equipe saiu
    assert any("chip «MARCOS» saiu" in a for a in edl["origem"]["avisos"])
    assert not any(f["tipo"] == "aba71" for f in edl["fx"])                                     # B2 pedia aba71: vira máscara
    fe = _camada(edl, "fecho")
    assert fe["modelo"] == "fecho" and fe["props"]["logo"] == "marcas/super-kal/logo.svg"
    assert "logo_cliente" not in fe["props"] and "@creat" not in str(fe["props"])
    assert [q["chave"] for q in edl["qa"]["logos"]] == ["marcas/super-kal/logo.svg"]
    r = marca_da_peca.conferir_edl(edl)
    assert r["ok"] and r["valor"]["tela"] == 0, r
    assert r["valor"]["fala"] >= 1                         # o Marcos diz "creit/creat" na fala: aviso, nunca apaga o que foi dito


def test_chip_de_terceiro_em_peca_de_cliente_leva_o_cargo_do_cliente_e_sem_monograma():
    d = direcao()
    d["blocos"][1]["chips"] = [{"nome": "GERENTE", "funcao": "creat.MTT", "sobre": "F01.2"}]
    edl = _resolver(d, cliente="Super Kal", marca_existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    ch = next(m for m in edl["motion"] if m["modelo"] == "chip")
    assert ch["props"]["cargo"] == "Super Kal" and ch["props"]["aba"] is False


# ------------------------------------------------------------------ (d) cliente sem vetor: não inventa, avisa
def test_peca_de_cliente_sem_logo_vetorial_fecha_sem_logo_e_avisa():
    edl = _resolver(cliente="Super Kal", marca_existe=_existe({}))
    assert validar.erros("edl", edl) == []
    fe = _camada(edl, "fecho")
    assert fe["modelo"] == "cartao_tipo" and "assinatura" not in fe["props"]            # cartão só de texto: o fecho sem logo seria a da creat
    assert not any(str(v).find("creat") >= 0 for v in fe["props"].values())
    assert edl["qa"]["logos"] == []
    assert any(a.startswith(MARCA.AVISO_SEM_LOGO) for a in edl["origem"]["avisos"])
    assert any(a.startswith(MARCA.AVISO_SEM_LOGO) for a in edl["qa"]["riscos"])
    r = marca_da_peca.conferir_edl(edl)
    # 15/12 (revisão da onda 2; decisão do dono: «o editor para e pede o arquivo»): sem vetor, a conferência segura
    assert not r["ok"] and r["aviso"].startswith(MARCA.AVISO_SEM_LOGO)
    # cadastrada só em PNG, sem vetor possível: a frase de 09/12 abre o aviso (a logo_100 já a leva à mesa)
    from motor.marcas import AVISO_SO_PNG
    so_png = _resolver(cliente="Super Kal", marca_existe=_existe({"super-kal": None}))
    aviso = next(a for a in so_png["origem"]["avisos"] if MARCA.AVISO_SEM_LOGO in a)
    assert aviso.startswith(AVISO_SO_PNG) and marca_da_peca.conferir_edl(so_png)["aviso"] == aviso


def test_cta_que_so_falava_da_casa_vira_o_nome_do_cliente():
    edl = _resolver(cliente="Super Kal", marca_existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    assert _camada(edl, "fecho")["props"]["cta"] == ["*SUPER KAL*"]          # a direção de teste fecha com «SEGUE A creat.MTT»


# ------------------------------------------------------------------ (b) destaque da legenda com as palavras do cliente
def test_destaque_da_legenda_com_nome_do_cliente_e_preco():
    an = analise(falas=[(1.0, "a promoção do super kal hoje é 9,99 reais o quilo"), (6.0, "vem que a qualidade é a nossa energia"),
                        (11.0, "corre que acaba logo meu povo"), (22.0, "então vem pro super kal")])
    d = direcao()
    d["blocos"][0]["falas"] = [{"id": "F01.1", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}]
    d["blocos"][2]["falas"] = [{"id": "F01.4", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}]
    d["blocos"][0]["chips"] = []
    edl = _resolver(d, an, cliente="Super Kal", marca_existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    dest = {w[2].lower().strip(".,") for w in edl["legendas"]["palavras"] if w[3]}
    assert {"super", "kal", "9,99", "reais"} <= dest, dest
    assert not dest & {"qualidade", "energia"}                     # palavras da casa não destacam na peça do cliente
    casa = _resolver(d, an)
    dest_casa = {w[2].lower().strip(".,") for w in casa["legendas"]["palavras"] if w[3]}
    assert "energia" in dest_casa and "9,99" not in dest_casa      # na peça da casa, como sempre


# ------------------------------------------------------------------ (c) regras e checagens da casa só em peça da casa
def test_regras_da_casa_so_em_peca_da_casa():
    loja = Loja()
    ids_cliente = {r["id"] for r in loja.regras(None, marca="cliente")}
    ids_casa = {r["id"] for r in loja.regras(None, marca="creat")}
    for r in ("r_marca", "r_alem", "r_chips_equipe", "r_fala_base", "r_aba71"):
        assert r in ids_casa and r not in ids_cliente, r
    assert "r_peca_cliente" in ids_cliente and "r_peca_cliente" not in ids_casa
    assert "r_retencao" in ids_cliente and "r_retencao" in ids_casa              # as universais valem nas duas
    txt = loja.regras_para_prompt("evento")                                      # o prompt marca cada uma pela dona
    assert "SÓ EM PEÇA DA creat.MTT: A marca se escreve creat.MTT" in txt and "SÓ EM PEÇA DE CLIENTE: Peça de cliente" in txt
    assert "SÓ EM PEÇA" not in loja.regras_para_prompt("evento", marca="cliente")


def test_arroba_da_casa_nao_e_exigido_em_peca_de_cliente():
    loja = Loja()
    arroba = next(c for c in loja.checagens() if c["id"] == "c_arroba_fecho")
    edl = _resolver(cliente="Super Kal", marca_existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    r = avaliar(arroba, edl)
    assert r["ok"] and r["detalhe"].startswith("dispensada: peça de cliente")
    casa = _resolver()
    casa_sem = copy.deepcopy(casa)
    _camada(casa_sem, "fecho")["props"]["arroba"] = None
    _camada(casa_sem, "fecho")["props"]["apoio"] = None
    assert not avaliar(arroba, casa_sem)["ok"]                                   # na peça da casa, continua valendo


# ------------------------------------------------------------------ (e) prova com o EDL real do Super Kal (v7, no ar em 15/12)
def _super_kal_v7():
    """As camadas de marca do EDL real de p_89aa45e10e/v7 (lido do ar em 15/12, só leitura), sem a fala do cliente."""
    return {
        "versao": "1", "projeto": "p_89aa45e10e", "duracao": 52.0,
        "origem": {"modelo": "evento-reel", "avisos": []},
        "motion": [
            {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3,
             "props": {"sobrelinha": "// creat.MTT", "linhas": ["GENTE DO SUPER KAL"], "y": 0.3,
                       "troca": {"de": "GENTE", "para": "PATRIMÔNIO", "em": 0.62, "dur": 0.36}}},
            {"id": "chip_B1_0", "modelo": "chip", "de": 2.4, "ate": 5.0, "props": {"nome": "Marcos", "cargo": "creat.MTT"}},
            {"id": "texto_B4_0", "modelo": "rotulo", "de": 20.0, "ate": 22.2, "props": {"titulo": "NA PORTA DO SUPER KAL", "x": 60, "y": 330}},
            {"id": "trans_B10", "modelo": "transicao", "de": 44.8, "ate": 45.8, "props": {"tipo": "aba71", "corte": 45.3}},
            {"id": "fecho", "modelo": "fecho", "de": 47.7, "ate": 52.0,
             "props": {"cta": ["VEM PRO", "*SUPER KAL*"], "apoio": "Aqui gente é patrimônio. · @creat.mtt", "arroba": "@creat.mtt",
                       "logo": "assets/marca/logo_creatMTT_studio_claro.svg"}},
        ],
        "fx": [{"tipo": "aba71", "t": 45.3, "dur": 1.0, "forca": 1.1}],
        "sfx": [{"t": 2.4, "som": "chip", "g": -10, "pan": 0}],
        "legendas": {"modelo": "legenda_cinetica", "y": 0.74, "palavras": [[1.0, 1.3, "pessoal", 0], [1.3, 1.6, "do", 0], [1.6, 1.9, "Super", 0],
                                                                         [1.9, 2.2, "Kal", 0]]},
        "qa": {"logos": [{"t": 48.3551, "chave": "assets/marca/logo_creatMTT_studio_claro.svg"}], "riscos": []},
    }


def test_edl_real_do_super_kal_v7_reprova_e_passa_depois_do_perfil():
    edl = _super_kal_v7()
    assert MARCA.dona_do_edl(edl) == "cliente"              # EDL de antes de 15/12: a dona sai dos textos de tela
    antes = marca_da_peca.conferir_edl(edl)
    assert not antes["ok"] and antes["valor"]["tela"] >= 7, antes
    loja = Loja()
    c_peca = next(c for c in loja.checagens() if c["id"] == "c_marca_da_peca")
    assert not avaliar(c_peca, edl)["ok"]
    perfil = MARCA.perfil_da_peca(pedido=PEDIDO_SUPER_KAL, existe=_existe({"super-kal": "marcas/super-kal/logo.svg"}))
    avisos = MARCA.aplicar_no_edl(edl, perfil)
    depois = marca_da_peca.conferir_edl(edl)
    assert depois["ok"] and depois["valor"]["tela"] == 0, depois
    assert avaliar(c_peca, edl)["ok"]
    assert _camada(edl, "chip_B1_0") is None and not any(s["som"] == "chip" for s in edl["sfx"])
    assert _camada(edl, "fecho")["props"] == {"cta": ["VEM PRO", "*SUPER KAL*"], "apoio": "Aqui gente é patrimônio.",
                                               "logo": "marcas/super-kal/logo.svg", "larguraLogo": 440, "veu": True}
    assert edl["qa"]["logos"] == [{"t": 48.3, "chave": "marcas/super-kal/logo.svg"}]
    assert _camada(edl, "texto_B4_0")["props"]["titulo"] == "NA PORTA DO SUPER KAL"           # texto do cliente fica
    assert any("aba71 virou máscara" in a for a in avisos)
    de_novo = copy.deepcopy(edl)                                                              # reaplicar não muda nada (idempotente)
    MARCA.aplicar_no_edl(de_novo, perfil)
    assert de_novo["motion"] == edl["motion"] and de_novo["qa"]["logos"] == edl["qa"]["logos"]


def test_regra_memoria_segura_a_peca_de_cliente_com_a_creat_dentro():
    class C:
        edl = _super_kal_v7()
    r = regra_memoria.checar(C())
    assert not r["ok"] and "c_marca_da_peca" in r["valor"]["falhas"]
    assert "c_arroba_fecho" not in r["valor"]["falhas"]       # o @ da casa não é exigido no filme do cliente


def test_prompts_explicam_de_quem_e_a_peca():
    from motor.cerebro import prompts_texto
    dire, crit = prompts_texto("diretor"), prompts_texto("critico")
    assert "De quem é a peça" in dire and "SÓ EM PEÇA DA creat.MTT" in dire and "aba71 (só em peça da creat.MTT)" in dire
    assert "Peça de CLIENTE: a creat.MTT não aparece" in crit and "vende a creat.MTT sem inventar" not in crit


# ------------------------------------------------------------------ o caminho do filme sem fala (sem_fala.py monta as logos sozinho)
def test_filme_sem_fala_de_cliente_sem_vetor_nao_leva_chave_vazia_nem_creat(tmp_path):
    from test_sem_fala import CORES, _analise, _catalogo, _clipe, _trilha_wav
    from test_sem_fala import DIRECAO as D_SF
    clipes = {cid: _clipe(tmp_path, cid) for cid in CORES}
    an = [_analise(cid, str(arq)) for cid, arq in clipes.items()]
    loja = Loja()
    edl = resolvedor.resolver(copy.deepcopy(D_SF), _catalogo(), an, loja.modelo("evento-reel"), [_trilha_wav(tmp_path / "t.wav")],
                              cliente="Super Kal", marca_existe=_existe({}))
    assert validar.erros("edl", edl) == []
    assert edl["qa"]["logos"] == [] and _camada(edl, "fecho")["modelo"] == "cartao_tipo"
    assert MARCA.ocorrencias_da_casa(edl)["tela"] == []
