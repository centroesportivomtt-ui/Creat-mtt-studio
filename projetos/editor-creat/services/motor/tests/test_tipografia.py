"""Tipografia variada (22/12/2026): fontes do kit, estilos de legenda com fonte própria, sorteio pelo assunto e par tipográfico.

O caso de origem: o filme do açougue do Super Kal saiu com «cinetica-lima-treino» (academia) e todo texto de tela em Anton.
Sem rede. O que precisa do navegador (medida contra o render) está em test_tipografia_medida.py.
"""
import copy
import json
import pathlib
import types

import pytest
import validar

from motor import biblioteca as B
from motor import config
from motor.etapas import direcao as D
from motor.etapas import tipografia as T
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import texto_caixas as TC
from motor.ferramentas import acervo_gerar as G
from motor.ferramentas import fontes_kit as F

ESTILOS = config.KIT / "estilos" / "legendas"
ACOUGUE = {"texto": "Reel do açougue do Super Kal: churrasco, peru Sadia a R$ 34,99 o kg, sal de parrilla. Feliz Natal!", "cliente": "Super Kal",
           "tipo_video": "anuncio", "ambiente": "loja"}
ACADEMIA = {"texto": "Treino de perna na academia, desafio de 30 dias", "ambiente": "academia"}


@pytest.fixture(scope="module")
def nav():
    """Os estilos do kit como o servidor os tem depois do pacote enviado (sem os assuntos na ficha: vêm do kit pelo id)."""
    itens = []
    for js in sorted(ESTILOS.glob("*.json")):
        d = json.loads(js.read_text(encoding="utf-8"))
        itens.append(B.ficha_navegavel("legenda", {"id": js.stem, "titulo": js.stem, "clima": d["ficha"].get("clima"), "modelo": d["modelo"],
                                                   "props": d["props"], "etiquetas": d["ficha"].get("etiquetas")}))
    return {"legenda": itens, "lut": [], "textura": []}


# ---------------------------------------------------------------- fontes
def test_fontes_conferidas_licenca_glifos_e_tamanho():
    assert F.conferir() == []
    c = TC.cortes()
    novas = {v["familia"] for v in c.values() if not v.get("da_casa")}
    assert 28 <= len(novas) <= 36
    assert {v["classe"] for v in c.values() if not v.get("da_casa")} == set(F.CLASSES)
    assert all(v["origem"].startswith(("ofl/", "apache/")) and len(v["sha256"]) == 64 for v in c.values() if not v.get("da_casa"))


def test_conferencia_de_glifo_acusa_fonte_sem_acento():
    b = (F.pasta_fontes() / "BebasNeue-Regular.ttf").read_bytes()
    assert F.faltam(b, "ção R$ 34,99 %") == ""
    assert F.faltam(b, "ç漢") == "漢"


# ---------------------------------------------------------------- estilos
def test_estilos_novos_usam_fontes_diferentes_de_verdade_e_leem():
    novos = {e["id"]: e for e in G.dados_tipografia()["legendas"]}
    assert 40 <= len(novos) <= 60
    familias, combinacoes = set(), set()
    for ident, e in novos.items():
        d = json.loads((ESTILOS / f"{ident}.json").read_text(encoding="utf-8"))
        assert d["props"] == e["props"] and d["modelo"] in B.LEGENDA_NO_FILME
        ficha, pr = d["ficha"], d["props"]
        assert ficha["fundo"] == "qualquer" and min(ficha["contraste"]["claro"], ficha["contraste"]["escuro"]) >= 4.5, ident
        assert ficha["serve"] and ficha["nao_serve"] and not set(ficha["serve"]) & set(ficha["nao_serve"]), ident
        familias |= {pr["fonte"], pr.get("fonteChave", pr["fonte"])}
        combinacoes.add((d["modelo"], pr["fonte"], pr.get("fonteChave")))
        # a cor da chave contra o contorno do próprio estilo, com a folga que o kit pede (4,8): a tinta nunca é trocada no render
        assert G.contraste_wcag(G._hex(pr["corChave"]), G._hex(pr["corContorno"])) >= 4.8, ident
        assert G.contraste_wcag(G._hex(pr.get("cor", "#FFFFFF")), G._hex(pr["corContorno"])) >= 4.8, ident
    assert len(combinacoes) == len(novos)                       # nenhum estilo é só a troca de cor de outro
    assert len(familias & {k for k, v in TC.cortes().items() if not v.get("da_casa")}) >= 30


def test_todo_estilo_do_kit_tem_assunto():
    for js in ESTILOS.glob("*.json"):
        f = json.loads(js.read_text(encoding="utf-8"))["ficha"]
        assert f.get("serve") and set(f["serve"]) <= set(B.ASSUNTOS), js.stem
        assert isinstance(f.get("nao_serve"), list), js.stem


def test_estilo_com_campo_de_fonte_e_conferido(tmp_path):
    def confere(**props):
        a = tmp_path / "e.json"
        a.write_text(json.dumps({"modelo": "legenda", "props": props}), encoding="utf-8")
        return B.conferir_legenda(a)
    assert confere(fonte="lilita", tamanho=110, contorno=0.1, corContorno="#10223E")["props"]["fonte"] == "lilita"
    for ruim in ({"fonte": "comic_sans"}, {"contorno": 0.1}, {"fonte": "lilita", "inclinar": 30}, {"fonte": "lilita", "caixa": "torta"}):
        with pytest.raises(ValueError):
            confere(**ruim)


# ---------------------------------------------------------------- assunto e sorteio
def test_assunto_do_filme():
    assert T.assuntos_do_filme(ACOUGUE)[:2] in (["comida", "varejo"], ["varejo", "comida"]) and "esporte" not in T.assuntos_do_filme(ACOUGUE)
    assert T.assuntos_do_filme(ACADEMIA)[0] == "esporte"
    assert T.assuntos_do_filme({"texto": "Vídeo da clínica: agende sua consulta com a dentista"})[0] == "servico"
    assert T.assuntos_do_filme({"texto": "bastidor da gravação, dia a dia", "tipo_video": "bastidor"})[0] == "bastidor"
    assert T.assuntos_do_filme({"texto": "faz um vídeo bonito"}) == []
    assert T.assuntos_do_filme({}, cliente="super-kal") == ["varejo", "comida"]            # só o cliente já basta


def test_estilo_de_academia_nunca_cai_em_acougue(nav):
    """O defeito real: personalidade cinetica e clima energetico davam o estilo de treino."""
    ass, academia = T.assuntos_do_filme(ACOUGUE), set()
    por_id = {i["id"]: i for i in nav["legenda"]}
    for pedido in ({"personalidade": p, "clima": c} for p in ("cinetica", "classica", "adesivo", "cinema") for c in ("energetico", "varejo", None)):
        for k in range(40):
            f, como, _ = B.escolher_do_acervo(nav, "legenda", pedido, semente=f"p{k}", assuntos=ass)
            assert f is not None and como in ("familia", "parente")
            assert not set(por_id[f["id"]]["nao_serve"]) & set(ass) and ass[0] in por_id[f["id"]]["serve"], (pedido, f["id"])
            academia.add(f["id"])
    assert len(academia) >= 20                                    # e ainda assim varia
    f, como, motivo = B.escolher_do_acervo(nav, "legenda", {"id": "cinetica-lima-treino"}, semente="x", assuntos=ass)
    assert como == "parente" and "não serve" in motivo and "comida" in f["serve"]
    # na academia ele continua valendo
    ids = {B.escolher_do_acervo(nav, "legenda", {"personalidade": "cinetica"}, semente=f"p{k}", assuntos=T.assuntos_do_filme(ACADEMIA))[0]["id"]
           for k in range(60)}
    assert "cinetica-lima-treino" in ids and all("esporte" in por_id[i]["serve"] for i in ids)


def test_sem_assunto_vai_no_versatil_e_sem_o_campo_e_a_regra_de_antes(nav):
    por_id = {i["id"]: i for i in nav["legenda"]}
    for k in range(40):
        f, _, _ = B.escolher_do_acervo(nav, "legenda", {"personalidade": "cinetica"}, semente=f"p{k}", assuntos=[])
        assert len(por_id[f["id"]]["serve"]) >= 3
    antes = {"legenda": [{**i, "serve": [], "nao_serve": []} for i in nav["legenda"]]}
    for k in range(10):
        a = B.escolher_do_acervo(nav, "legenda", {"personalidade": "cinema", "clima": "emocional"}, semente=f"p{k}")
        assert a == (por_id[a[0]["id"]], "familia", "")
        assert a[0]["id"] == B.escolher_do_acervo(antes, "legenda", {"personalidade": "cinema", "clima": "emocional"}, semente=f"p{k}")[0]["id"]


def test_direcao_filtra_a_legenda_e_a_escrita_a_mao_respeita_o_id(nav):
    ass = T.assuntos_do_filme(ACOUGUE)
    d = {"acervo": {"legenda": {"personalidade": "cinetica", "clima": "energetico"}}}
    D.escolher_acervo(d, nav=nav, semente="p_a670382674", assuntos=ass)
    ident = d["acervo"]["legenda"]["id"]
    assert "comida" in next(i for i in nav["legenda"] if i["id"] == ident)["serve"]
    mao = {"acervo": {"legenda": {"id": "cinetica-lima-treino"}}}
    D.escolher_acervo(mao, nav=nav, semente="p", assuntos=ass, respeitar_id=True)
    assert mao["acervo"]["legenda"]["id"] == "cinetica-lima-treino"
    # correção de filme entregue que traz o mesmo id: não troca
    guardada = {"acervo": {"legenda": {"id": "cinetica-lima-treino"}}}
    D.escolher_acervo(guardada, nav=nav, semente="p", assuntos=ass, anterior=copy.deepcopy(guardada))
    assert guardada["acervo"]["legenda"]["id"] == "cinetica-lima-treino"


# ---------------------------------------------------------------- par tipográfico
def test_pares_prontos():
    ps = T.pares()
    assert 12 <= len(ps) <= 16
    c = TC.cortes()
    for k, v in ps.items():
        assert len(v["motivo"]) > 60 and v["serve"] and not set(v["serve"]) & set(v["nao_serve"]), k
        assert not c[v["preco"]].get("numeros_antigos"), f"{k}: algarismo que desce da linha não serve para preço"
        assert v["titulo"] != v["apoio"], k
    assert ps["humor_de_balcao"]["titulo"] == ps["humor_de_balcao"]["preco"] == "lilita"        # a referência aprovada pelo dono
    for a in B.ASSUNTOS:
        assert any(a in v["serve"] for v in ps.values()), a


def test_acougue_de_verdade_nao_repete_o_erro_do_filme(nav):
    """O pedido real do filme (cinetica + energetico) no projeto real: o estilo que entra serve a comida, e o preço muda de letra."""
    d = {"acervo": {"legenda": {"personalidade": "cinetica", "clima": "energetico"}}}
    ass = T.assuntos_do_filme({"cliente": "Super Kal"}, nome_projeto="Açougue Super Kal")
    rastro = D.escolher_acervo(d, nav=nav, semente="p_a670382674", assuntos=ass)
    assert d["acervo"]["legenda"]["id"] != "cinetica-lima-treino" and rastro[0]["como"] == "familia"
    T.par_na_direcao(d, ass, semente="p_a670382674")
    edl = _edl()
    T.aplicar_no_edl(d, edl)
    fontes = {m["id"]: m["props"].get("fonte") for m in edl["motion"]}
    assert fontes["g"] and fontes["r"] and fontes["p"] and len({fontes["g"], fontes["r"], fontes["p"]}) >= 2


def test_par_escolhido_pelo_assunto_sem_repetir_e_estavel():
    ass = T.assuntos_do_filme(ACOUGUE)
    ids = {T.escolher_par(ass, semente=f"p{k}")[0] for k in range(80)}
    assert "treino_pesado" not in ids and len(ids) >= 4 and all(ass[0] in T.pares()[i]["serve"] for i in ids)
    um = T.escolher_par(ass, semente="p1")[0]
    assert T.escolher_par(ass, semente="p1")[0] == um and T.escolher_par(ass, semente="p1", evitar=[um])[0] != um
    novo, motivo = T.escolher_par(ass, semente="p1", pedido="treino_pesado")
    assert novo != "treino_pesado" and "não serve" in motivo
    assert T.escolher_par([], semente="p1") == (None, "")


def test_correcao_nao_troca_a_letra_do_filme_entregue():
    d = {}
    T.par_na_direcao(d, ["comida"], semente="p", anterior={"blocos": []})
    assert d == {}                                                # filme entregue sem par continua sem
    T.par_na_direcao(d, ["comida"], semente="p", anterior={"tipografia": {"par": "mesa_posta"}})
    assert d == {"tipografia": {"par": "mesa_posta"}}


def _edl():
    return {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 12.0, "origem": {}, "legendas": {"palavras": []},
            "motion": [{"id": "g", "modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["PEGA", "*MARIDO*"]}},
                       {"id": "r", "modelo": "rotulo", "de": 2, "ate": 4, "props": {"titulo": "PERU SADIA TEMPERADO", "sub": "açougue"}},
                       {"id": "p", "modelo": "palavra_tela", "de": 4, "ate": 6, "props": {"texto": "R$ 34,99 O KG"}},
                       {"id": "e", "modelo": "palavra_tela", "de": 6, "ate": 8, "props": {"texto": "MACIA"}},
                       {"id": "c", "modelo": "cartao_numero", "de": 8, "ate": 9, "props": {"numero": "10"}}]}


def test_cada_funcao_do_texto_ganha_a_sua_familia():
    edl = _edl()
    T.aplicar_no_edl({"tipografia": {"par": "acougue_de_bairro"}}, edl)
    fonte = {m["id"]: m["props"].get("fonte") for m in edl["motion"]}
    assert fonte == {"g": "bowlby", "r": "barlow_cond_black", "p": "marcador", "e": "bowlby", "c": None}
    assert edl["tipografia"]["par"] == "acougue_de_bairro" and edl["motion"][1]["props"]["fonteApoio"] == "barlow_cond_black"
    sub = validar.esquema("edl")["properties"]["tipografia"]
    import jsonschema
    jsonschema.validate(edl["tipografia"], sub)


def test_sem_o_campo_o_edl_e_a_medida_nao_mudam():
    edl = _edl()
    antes = copy.deepcopy(edl)
    assert T.aplicar_no_edl({}, edl) == [] and edl == antes
    assert T.aplicar_no_edl({"tipografia": {"par": "nao_existe"}}, edl) and edl["motion"] == antes["motion"]
    # as medidas de sempre (Anton, Inter), guardadas do código de antes de 22/12
    assert [round(x, 2) for x in TC.caixa_camada(antes["motion"][3])] == [round(x, 2) for x in TC.caixa_palavra_tela({"texto": "MACIA"})]
    assert TC.caixa_rotulo({"titulo": "PERU SADIA TEMPERADO", "fonte": "corte_que_nao_existe"}) == TC.caixa_rotulo({"titulo": "PERU SADIA TEMPERADO"})


def test_direcao_com_par_passa_no_schema():
    from b_sintetico import direcao
    d = direcao()
    assert not validar.erros("direcao", {**d, "tipografia": {"par": "humor_de_balcao"}})
    assert validar.erros("direcao", {**d, "tipografia": {"familia": "x"}})


# ---------------------------------------------------------------- o caminho até o overlay
def _edl_legenda(ident: str, **leg):
    d = json.loads((ESTILOS / f"{ident}.json").read_text(encoding="utf-8"))
    pal = [[0.2 + k * 0.4, 0.55 + k * 0.4, t, e] for k, (t, e) in enumerate(
        [("Pega", 0), ("marido", 0), ("especial", 1), ("Isso", 0), ("funciona", 0), ("churrasco", 1)])]
    props = {k: v for k, v in d["props"].items() if k != "y"}
    return {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6.0, "motion": [],
            "legendas": {"modelo": d["modelo"], "y": 0.62, "palavras": pal, "acervo": {"id": ident, "modelo": d["modelo"], "props": props}, **leg}}


def test_duas_vozes_e_uma_palavra_do_auge():
    """A referência aprovada: a fala de trás da câmera em azul-claro e o vermelho só na palavra do auge."""
    edl = _edl_legenda("classica-lilita-balcao", vozes=[[1.35, 2.2]])
    edl["blocos"] = [{"id": "A", "t0": 0, "t1": 1.2, "funcao": "virada", "intensidade": 4}, {"id": "B", "t0": 1.2, "t1": 3, "funcao": "climax", "intensidade": 5}]
    ws = [(w["p"], w.get("voz"), w.get("auge")) for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"]]
    assert ws == [("Pega", None, None), ("marido", None, None), ("*especial*", None, None), ("Isso", 2, None), ("funciona", 2, None),
                  ("*churrasco*", None, True)]
    for c in OV.camadas_legenda(edl):                             # a página nunca mistura as duas vozes
        assert len({w.get("voz") for w in c["props"]["palavras"]}) == 1
    # estilo sem essas cores: as palavras saem como sempre
    outro = _edl_legenda("classica-bebas-aviso", vozes=[[1.35, 2.2]])
    outro["blocos"] = edl["blocos"]
    assert not any("voz" in w or "auge" in w for c in OV.camadas_legenda(outro) for w in c["props"]["palavras"])


def test_estilo_com_fonte_guarda_a_cor_dele(nav, monkeypatch):
    """A cor da chave é a do estilo em todas as páginas (antes caía no âmbar ou no vermelho da casa conforme o fundo)."""
    edl = _edl_legenda("classica-bebas-aviso")
    edl["legendas"].pop("acervo")
    d = {"acervo": {"legenda": {"id": "classica-lilita-balcao", "personalidade": "classica"}}}
    D.aplicar_no_edl(d, edl, nav=nav)
    assert edl["legendas"]["acervo"]["props"]["fonte"] == "lilita" and edl["origem"]["paleta_destaque"] == ["#FDBD02"]


def test_linhas_nao_se_encavalam_com_o_contorno():
    """Erro real nosso: o til de uma linha entrava no contorno da outra. A distância entre linhas já conta contorno e sombra."""
    for ident in ("classica-lilita-balcao", "classica-alfa-mercearia", "adesivo-titan-docinho", "classica-tinta-papel"):
        d = json.loads((ESTILOS / f"{ident}.json").read_text(encoding="utf-8"))
        ws = [{"p": "Jaqueline", "i": 0.1, "f": 0.3}, {"p": "ÃÇÃO", "i": 0.3, "f": 0.6}, {"p": "ÔNIBUS,", "i": 0.6, "f": 0.9}]
        pg = TC.layout_fluxo({**d["props"], "palavras": ws, "inclinar": 0, "tamanho": 150}, d["modelo"])[0]
        px, F = pg["px"], d["props"]["fonte"]
        traco = TC.traco_estilo(px, d["props"]) / 2 if d["modelo"] == "legenda" else d["props"]["contorno"] * px / 2
        cx = str(d["props"].get("caixa") or "alta")
        linhas = sorted(pg["rects"], key=lambda r: r[1])
        assert len({round(r[1]) for r in linhas}) >= 2, ident
        lh = linhas[0][3] - linhas[0][1]
        sobe = TC.cortes()[F]["sobe"]
        for w, r in zip(ws, pg["rects"]):                         # a tinta com o contorno fica dentro da caixa da própria linha
            acima, abaixo = TC._tinta(TC._na_caixa(w["p"], cx), F, px)
            base = r[1] + px * ((lh / px - 1.2) / 2 + sobe)
            assert base - acima - traco >= r[1] - 0.5 and base + abaixo + traco <= r[3] + 0.5, (ident, w["p"])


def test_medida_usa_a_fonte_do_estilo():
    """Antes toda legenda era medida como Inter Black: numa condensada a caixa saía larga demais, numa larga saía curta."""
    ws = [{"p": "churrasquinho", "i": 0.1, "f": 0.6, "chave": True}]
    larg = {f: (lambda r: r[2] - r[0])(TC.layout_cinetica({"palavras": ws, "fonte": f, "tamanhoChave": 100})[0]["rects"][0]) for f in
            ("league_gothic", "unbounded")}
    assert larg["unbounded"] > 1.6 * larg["league_gothic"]
    velho = TC.layout_cinetica({"palavras": ws, "tamanhoChave": 100})
    assert velho == TC.layout_cinetica({"palavras": ws, "tamanhoChave": 100, "caixa": "alta", "balanco": 0})      # sem `fonte`, ignorados


def test_diretor_ve_os_pares_dentro_do_teto(nav):
    from motor.cerebro import orcamento
    txt = D.acervo_para_prompt(nav, hf=False)
    assert "tipografia" in txt and "humor_de_balcao" in txt and orcamento.estimar_tokens(txt) <= D.ACERVO_TETO_TOKENS


def test_pares_dos_ultimos_filmes_nao_se_repetem():
    h = [{"projeto": "a", "versao": 1, "cliente": "super-kal", "direcao": {"tipografia": {"par": "feira_livre"}}},
         {"projeto": "b", "versao": 1, "cliente": "super-kal", "direcao": {}}]
    assert D.pares_usados(h, {"cliente": "Super Kal"}, None) == ["feira_livre"]
    assert D.pares_usados(h, {"cliente": "Super Kal", "texto": "igual ao anterior"}, None) == []


# ---------------- revisão de 22/12
def test_correcao_nunca_troca_a_letra_sem_o_dono_pedir():
    for anterior, espera in (({"tipografia": {"par": "mesa_posta"}}, {"par": "mesa_posta"}), ({"blocos": []}, None), ({}, None)):
        d = {"tipografia": {"par": "humor_de_balcao"}}                    # o diretor escreveu outro par num ajuste que não falou de letra
        T.par_na_direcao(d, ["comida"], semente="p", anterior=anterior)
        assert d.get("tipografia") == espera
    d = {}
    T.par_na_direcao(d, ["comida"], semente="p", anterior={"tipografia": {"par": "mesa_posta"}}, mudar=True)
    assert d["tipografia"]["par"] != "mesa_posta"
    assert T.pediu_letra("troca essa fonte, tá feia") and T.pediu_letra("Letra maior") and not T.pediu_letra("troca a palavra peru por frango")


def test_titulo_de_todo_par_sai_grande():
    from motor.etapas.montagem import texto_caixas as TC
    for ident, par in T.pares().items():
        assert min(TC.tamanho_gancho({"linhas": ["PROMOÇÃO DE HOJE"], "fonte": par["titulo"]})) >= 70, ident


def test_peca_da_casa_fica_na_letra_da_marca():
    from motor.etapas import direcao as D
    d = {"tipografia": {"par": "humor_de_balcao"}, "gancho": {"linhas": ["OFERTA"]}}
    D._par_na_direcao(d, {"texto": "vídeo da creat.MTT sobre promoção no açougue"}, None, semente="p")
    casa = D._cliente_do_pedido({"texto": "vídeo da creat.MTT sobre promoção no açougue"}, None)
    from motor import marca
    assert (casa == marca.SLUG_CASA) == ("tipografia" not in d)
