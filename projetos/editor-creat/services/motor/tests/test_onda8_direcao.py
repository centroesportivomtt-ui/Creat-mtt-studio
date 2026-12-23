"""Onda 8 (16/12/2026), frente «o que o diretor enxerga e pode escolher».

Ordens do dono: «é para usar tudo», «preciso ter um banco de dados bem grande pra ter infinitas possibilidades», «as edições são
sempre no mesmo padrão», «versão com defeito não deve sair de forma nenhuma».

(a) acervo navegável: o diretor vê o acervo INTEIRO do servidor por família (filtros com as forças, texturas por categoria,
    legendas por personalidade, trilhas por clima e bpm) dentro de 1 500 tokens, escolhe família + intenção e o motor sorteia
    dentro dela, fora do que os últimos filmes usaram; o que não existe cai no parente mais próximo, com registro;
(b) categorias novas de textura (vhs, crt, vinheta, gradiente, halacao) e a ficha que não perde família, força, usos e prova
    de pele (nem no pacote reenviado com o mesmo arquivo);
(c) o filtro padrão da linguagem aponta para a versão com a pele protegida; os 9 reprovados não saem por caminho automático;
(d) HyperFrames: só bloco com prova, por função; entra no EDL como camada do kit com a queda embutida; sem a ponte (Node
    velho, HyperFrames fora da máquina) fica o do kit e registra;
(e) apoio por frase: `busca` no lugar de `m` na cobertura.

Cada teste de mudança falha no código de antes (as funções, os campos do schema e o metadado não existiam) e passa no novo. Os
de compatibilidade guardam o que não pode mudar: direção e EDL antigos saem iguais. Sem rede e sem API.
"""
import copy
import hashlib
import json
import pathlib
import subprocess
import types

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor import biblioteca as B
from motor import config
from motor.cerebro import orcamento
from motor.etapas import catalogo, resolvedor
from motor.etapas import direcao as D
from motor.etapas import linguagens as LING
from motor.etapas.montagem import overlay as OV
from motor.memoria.loja import Loja

LIC = {"tipo": "propria", "fonte": "creat.MTT", "uso_comercial": True}
CASO_REAL = pathlib.Path("/tmp/claude-0/onda7")
# a cena do overlay dos EDLs reais do Super Kal, medida no código de ANTES da onda 8 (sha256 do JSON com chaves ordenadas)
# 22/12 (conserto da junção): voltaram os valores medidos no código de ANTES. A legenda pelo sentido e o piso de leitura tinham
# mudado a legenda desses filmes já montados (os hashes foram trocados na frente da legenda); agora o filme encaixado pelo passo
# do rosto antigo sai igual (overlay.regua_de_antes) e a cena inteira volta a bater com a de antes, byte a byte.
CENA_ANTES = {1: "e111c478b5158671", 5: "a3cb7eef44a75753", 8: "430bb79a565a79c9", 9: "846a7129b8ff1fa1"}
REPROVADOS = ("cinema-quente", "cinema-frio", "teal-laranja-suave", "noturno", "verao-vivo", "sepia-memoria", "neon-urbano",
              "bleach-bypass", "hora-dourada")


# ---------------------------------------------------------------- auxiliares
def _biblioteca(dados: pathlib.Path, *, grande: bool = True, trilhas: bool = True) -> dict:
    """A biblioteca do servidor com as fichas como o motor de ANTES gravava (sem família, força, usos nem prova de pele):
    os 12 filtros e 12 texturas de base e, com `grande`, o pacote novo; os estilos de legenda são os do kit."""
    from motor.ferramentas import acervo_gerar as G
    bib = dados / "biblioteca"
    bib.mkdir(parents=True, exist_ok=True)
    d = G.dados_grande()

    def item(tipo, ident, pasta, ext, **campos):
        return {"id": ident, "tipo": tipo, "titulo": ident, "chave": f"biblioteca/{pasta}/{ident}{ext}", "ativo": True,
                "licenca": dict(LIC, origem="propria"), **campos}
    luts = [item("lut", i, "luts", ".cube", clima=G.LOOKS[i][1], intensidade=1.0) for i in G.LOOKS]
    tex = [item("textura", i, "texturas", ".png", categoria=v[1], mistura=v[2], midia="imagem") for i, v in G.TEXTURAS.items()]
    tex += [item("textura", i, "texturas", ".mp4", categoria=v[1], mistura=v[2], midia="video") for i, v in G.TEXTURAS_VIDEO.items()]
    if grande:
        luts += [item("lut", x["id"], "luts", ".cube", clima=x["clima"], intensidade=0.9) for x in d["luts"]]
        for x in d["texturas"]:
            tex.append(item("textura", x["id"], "texturas", ".png", categoria=x["categoria"], mistura=x["mistura"], midia="imagem"))
            if x.get("video"):
                tex.append(item("textura", x["id"] + "-loop", "texturas", ".mp4", categoria=x["categoria"], mistura=x["mistura"], midia="video"))
    novos = {x["id"] for x in d["legendas"] + G.dados_tipografia()["legendas"]}      # 22/12: os de fonte própria também vieram depois
    leg = []
    for js in sorted((config.KIT / "estilos" / "legendas").glob("*.json")):
        if grande or js.stem not in novos:
            e = json.loads(js.read_text(encoding="utf-8"))
            leg.append(item("legenda", js.stem, "legendas", ".json", modelo=e["modelo"], props=e["props"], clima=(e.get("ficha") or {}).get("clima")))
    tri = [{"id": f"t-{c}-{k}", "tipo": "trilha", "titulo": f"{c} {k}", "clima": c, "bpm": 90.0 + 8 * k + 3 * n, "energia": 2 + k,
            "chave": f"biblioteca/trilhas/t-{c}-{k}.wav", "ativo": True, "licenca": LIC}
           for n, c in enumerate(("varejo", "energetico", "emocional", "corporativo")) for k in range(3)] if trilhas else []
    for nome, itens in (("luts", luts), ("texturas", tex), ("legendas", leg), ("trilhas", tri)):
        (bib / f"{nome}.json").write_text(json.dumps(itens, ensure_ascii=False), encoding="utf-8")
    return B.acervo_navegavel(types.SimpleNamespace(dados=dados))


_HF_LER_REAL = OV._hf_ler


@pytest.fixture(autouse=True)
def hf_com_medida(monkeypatch):
    """16/12 (fecho da onda 8): bloco de legenda HyperFrames só é oferecido e aceito com o contraste próprio MEDIDO na prova.
    As provas de hoje não têm a medida (vem quando `provar.py` rodar no servidor); aqui os blocos de legenda com prova verde
    ganham uma medida boa, para os testes do fluxo. O teste da medida usa a leitura real (`_HF_LER_REAL`)."""
    def ler():
        reg, prv = _HF_LER_REAL()
        return reg, {k: ({**v, "contraste_proprio": 9.0} if k.startswith("hf_leg_") and v.get("ok") else v) for k, v in prv.items()}
    monkeypatch.setattr(OV, "_hf_ler", ler)


@pytest.fixture()
def nav(dados):
    return _biblioteca(dados, grande=True)


@pytest.fixture()
def nav_hoje(dados):
    return _biblioteca(dados, grande=False)


class _Cerebro:
    """Diretor de mentira: devolve a direção sintética com o ajuste do teste; o crítico devolve igual."""
    nome = "gemini"
    ve_imagens = False

    def __init__(self, ajuste=None):
        self.ajuste = ajuste
        self.pedidos, self.catalogos, self.sistemas = [], [], []

    def dirigir(self, *, sistema, catalogo_txt, pedido_txt, **_):
        self.pedidos.append(pedido_txt)
        self.catalogos.append(catalogo_txt)
        self.sistemas.append(sistema)
        d = direcao()
        d["vel_fala"] = 1.0
        d["linguagem"] = "bastidor_vivo"
        d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "a gente trabalha"}]
        d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
        if self.ajuste:
            self.ajuste(d)
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, **_):
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


def _rodar(pedido, ajuste=None, **kw):
    an = analise()
    cat, txt = catalogo.montar([an], pedido, "p_t")
    c = _Cerebro(ajuste)
    kw.setdefault("hf_estado", lambda: "HyperFrames não está nesta máquina")
    r = D.dirigir_e_resolver(cerebro=c, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=pedido, analises={an["arquivo"]["id"]: an},
                             trilhas=TRILHAS, **kw)
    return c, r, cat, an


def _edl_de_fala(modelo="legenda_cinetica", motion=None, dur=8.0, blocos=None):
    pal = [[0.5 + 0.4 * k, 0.8 + 0.4 * k, w, 1 if w == "oferta" else 0] for k, w in enumerate(
        "hoje tem oferta boa no mercado para toda a familia".split())]
    return {"versao": "1", "projeto": "p_t", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "fontes": {}, "voz": [],
            "planos": [], "motion": motion or [], "legendas": {"modelo": modelo, "y": 0.62, "palavras": pal},
            "trilha": {"chave": None}, "sfx": [], "master": {}, "fx": [{"tipo": "gl", "t": 4.0, "dur": 0.3, "forca": 1.0, "nome": "chicote"}],
            "blocos": blocos or [{"id": "B1", "funcao": "gancho", "intensidade": 3, "t0": 0.0, "t1": 4.0},
                                 {"id": "B2", "funcao": "prova", "intensidade": 3, "t0": 4.0, "t1": dur}], "origem": {}}


# ================================================================ (a) o acervo inteiro, por família, dentro do teto
def test_diretor_enxerga_o_acervo_inteiro_por_familia_dentro_do_teto(nav):
    assert {k: len(v) for k, v in nav.items()} == {"lut": 70, "textura": 79, "legenda": 94, "trilha": 12}   # 22/12: 40 + 54 com fonte própria
    txt = D.acervo_para_prompt(nav, apoio=True)
    assert orcamento.estimar_tokens(txt) <= D.ACERVO_TETO_TOKENS == 1500
    from motor.ferramentas import acervo_gerar as G
    for fam in G.dados_grande()["familias_lut"]:                       # as 16 famílias, cada uma com as forças que tem
        assert f"- {fam}: " in txt, fam
    assert "- cinema-quente: suave 1, media 6, forte 1" in txt
    for cat in ("grao", "poeira", "vazamento_luz", "bokeh", "papel", "arranhado", "vhs", "crt", "vinheta", "gradiente", "halacao"):
        assert f"{cat} " in txt.split("Textura (79)")[1].split("\n")[0], cat
    linha_leg = next(l for l in txt.splitlines() if l.startswith("Legenda ("))
    assert all(p in linha_leg for p in ("adesivo 16", "cinema 18", "cinetica 23", "classica 22")) and "letra" not in linha_leg
    linha_tri = next(l for l in txt.splitlines() if l.startswith("Trilhas (12)"))
    assert "varejo 3 (90-106 bpm)" in linha_tri and "energetico 3" in linha_tri
    assert "cinema-quente-pele" not in txt and "quente-suave" not in txt   # nenhum id de filtro: o diretor escolhe a família


def test_bloco_do_acervo_vai_no_catalogo_e_a_caixa_para_de_dizer_que_nao_entra(nav, dados):
    bloco = D.acervo_para_prompt(nav, apoio=False)
    velho = B.texto_para_diretor(types.SimpleNamespace(dados=dados), max_por_tipo=8)
    ped = {"texto": "reel da loja", "tipo_video": "bastidor"}
    sis_antes, cat_antes, ped_antes = D.montar_prompt(Loja(), "C01 a001 ...", ped, acervo_txt=velho)
    sis, cat, ped_txt = D.montar_prompt(Loja(), "C01 a001 ...", ped, acervo_nav=bloco)
    assert "ainda não entram pela direção" in sis_antes and "ainda não entram pela direção" not in sis
    assert "## CAIXA DE FERRAMENTAS, parte 2: ACERVO DO SERVIDOR" in cat and cat.startswith("C01 a001 ...") and "ACERVO DO SERVIDOR" not in sis
    antes = orcamento.estimar_tokens(sis_antes + cat_antes + ped_antes)
    depois = orcamento.estimar_tokens(sis + cat + ped_txt)
    assert 0 < depois - antes <= 1500                                    # o acervo inteiro custa no máximo +1 500 tokens
    assert orcamento.estimar_tokens(sis) <= orcamento.estimar_tokens(sis_antes)   # o sistema não cresce (não tinha folga)


def test_bloco_do_acervo_encolhe_em_degraus_ate_caber(nav):
    cheio = D.acervo_para_prompt(nav, apoio=True)
    curto = D.acervo_para_prompt(nav, apoio=True, teto=900)
    assert orcamento.estimar_tokens(curto) < orcamento.estimar_tokens(cheio) and "- cinema-quente: " in curto
    assert "hf_leg_destaque" in curto and "Apoio por frase" in curto     # corta nome e detalhe, nunca o que o diretor escolhe
    assert D.acervo_para_prompt({}, apoio=False).startswith("## CAIXA DE FERRAMENTAS, parte 2\nHyperFrames")   # acervo vazio: só o que há


def test_familia_sorteia_dentro_dela_varia_por_projeto_e_evita_os_ultimos_filmes(nav):
    fam = {i["id"] for i in nav["lut"] if i["familia"] == "cinema-quente"}
    saidas = {B.escolher_do_acervo(nav, "lut", {"familia": "cinema-quente"}, semente=f"p{k}")[0]["id"] for k in range(24)}
    assert saidas <= fam and len(saidas) >= 4                            # dentro da família, e cada projeto tira um diferente
    f, como, motivo = B.escolher_do_acervo(nav, "lut", {"familia": "cinema-quente", "forca": "suave"}, semente="p1")
    assert (f["id"], como, motivo) == ("quente-suave", "familia", "")
    media = sorted(i["id"] for i in nav["lut"] if i["familia"] == "cinema-quente" and i["forca"] == "media" and i["pele"] is not False)
    usados = []
    for _ in media:                                                      # cada filme novo evita o que os anteriores usaram
        f, _c, _m = B.escolher_do_acervo(nav, "lut", {"familia": "cinema-quente", "forca": "media"}, semente="p1", evitar=usados)
        usados.append(f["id"])
    assert sorted(usados) == media and len(set(usados)) == len(media)
    f2, _c, _m = B.escolher_do_acervo(nav, "lut", {"familia": "cinema-quente", "forca": "media"}, semente="p1", evitar=usados)
    assert f2["id"] in media                                             # todos usados: repete um da família, nunca quebra
    t, como, _ = B.escolher_do_acervo(nav, "textura", {"categoria": "vinheta"}, semente="x")
    assert t["categoria"] == "vinheta" and como == "familia"
    l, como, _ = B.escolher_do_acervo(nav, "legenda", {"personalidade": "cinetica", "clima": "energetico"}, semente="x")
    assert l["personalidade"] == "cinetica" and l["clima"] == "energetico" and l["provado"] and como == "familia"


def test_escolha_que_nao_existe_no_servidor_cai_no_parente_e_registra(nav, nav_hoje):
    # id do pacote novo pedido num servidor que só tem os 12 de base: o da mesma família, com o motivo
    f, como, motivo = B.escolher_do_acervo(nav_hoje, "lut", {"id": "quente-suave"})
    assert (f["id"], como) == ("cinema-quente", "parente") and "não está no acervo do servidor" in motivo
    # categoria nova que o servidor de hoje não tem: a categoria de onde ela saiu
    t, como, motivo = B.escolher_do_acervo(nav_hoje, "textura", {"categoria": "vhs"}, semente="x")
    assert t["categoria"] == "arranhado" and como == "parente" and "parente mais próxima" in motivo
    # família que não existe e sem nada parecido: nada entra (vale o padrão da linguagem), sem levantar
    for pedido in ({"familia": "marte"}, {"familia": "varejo-vibrante", "forca": "forte", "uso": "varejo"}):
        f, como, motivo = B.escolher_do_acervo(nav_hoje, "lut", pedido)
        assert f is None and como == "nenhum" and "padrão da linguagem" in motivo
    # preto e branco nunca é parente de filtro colorido (nem o contrário)
    sem_varejo = {**nav, "lut": [i for i in nav["lut"] if i["familia"] != "varejo-vibrante"]}
    f, como, _ = B.escolher_do_acervo(sem_varejo, "lut", {"familia": "varejo-vibrante", "forca": "forte", "uso": "varejo"}, semente="s")
    assert como == "parente" and f["familia"] != "pb" and "varejo" in f["usos"]
    assert B.escolher_do_acervo({}, "lut", {"familia": "pb"})[:2] == (None, "nenhum")          # biblioteca vazia: não quebra
    # legenda: só estilo com contraste medido em qualquer fundo; sem ele, fica a legenda da linguagem
    assert B.escolher_do_acervo(nav_hoje, "legenda", {"personalidade": "cinetica"})[0] is None
    l, como, motivo = B.escolher_do_acervo(nav, "legenda", {"id": "cinetica-lima"}, semente="x")
    assert l["id"] != "cinetica-lima" and l["provado"] and como == "parente" and "contraste" in motivo


def test_direcao_por_familia_resolve_grava_o_id_e_a_guardada_sai_igual(nav, dados):
    def ajuste(d):
        d["acervo"] = {"lut": {"familia": "teal-laranja-suave", "forca": "suave", "intensidade": 0.4}, "textura": {"categoria": "vinheta"}}
        d["blocos"][1]["acervo"] = {"lut": {"familia": "pb", "forca": "forte"}}
    ped = {"texto": "reel do evento", "tipo_video": "evento"}
    assert validar.erros("direcao", (lambda d: (ajuste(d), d)[1])(direcao())) == []      # família sem id é direção válida
    c, r, cat, an = _rodar(ped, ajuste, acervo=nav)
    d, edl = r["direcao"], r["edl"]
    fichas = {i["id"]: i for i in nav["lut"]}
    lut = edl["acervo"]["lut"]
    assert fichas[lut["id"]]["familia"] == "teal-laranja-suave" and fichas[lut["id"]]["pele"] is True and lut["intensidade"] == 0.4
    assert d["acervo"]["lut"]["id"] == lut["id"] and d["acervo"]["lut"]["familia"] == "teal-laranja-suave"   # gravado na direção
    assert {i["id"]: i for i in nav["textura"]}[edl["acervo"]["textura"]["id"]]["categoria"] == "vinheta"
    assert fichas[edl["acervo"]["blocos"]["B2"]["lut"]["id"]]["familia"] == "pb"
    escolhas = edl["origem"]["acervo_onda8"]["escolhas"]
    assert {(x["tipo"], x["onde"], x["como"]) for x in escolhas} == {("lut", "filme", "familia"), ("textura", "filme", "familia"),
                                                                     ("lut", "bloco B2", "familia")}
    assert validar.erros("edl", edl) == [] and validar.erros("direcao", d) == []
    assert "ACERVO DO SERVIDOR" in c.catalogos[0] and "- teal-laranja-suave: " in c.catalogos[0]
    # a direção guardada re-resolve igual ao filme entregue, mesmo com outro sorteio possível
    edl2, prob = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido=ped, trilhas=TRILHAS)
    assert prob == [] and edl2["acervo"] == edl["acervo"]


def test_memoria_evita_o_item_dos_ultimos_filmes_e_avisa_o_diretor(nav):
    def ajuste(d):
        d["acervo"] = {"lut": {"familia": "pastel"}}
    ped = {"texto": "reel do evento", "tipo_video": "evento"}
    pasteis = sorted(i["id"] for i in nav["lut"] if i["familia"] == "pastel")
    assert len(pasteis) == 4
    hist = [{"projeto": f"p{k}", "versao": "v1", "cliente": "creat", "entregue": True, "familias": {},
             "direcao": {"acervo": {"lut": {"id": i}}}} for k, i in enumerate(pasteis[:3])]
    c, r, _cat, _an = _rodar(ped, ajuste, acervo=nav, historico=hist)
    assert r["edl"]["acervo"]["lut"]["id"] == pasteis[3]                 # o único que os 3 últimos filmes não usaram
    assert "ACERVO DOS ÚLTIMOS FILMES" in c.pedidos[0] and f"{pasteis[0]} (pastel)" in c.pedidos[0]
    assert D.acervo_usado(hist, ped, None)["lut"] == pasteis[:3]
    # correção pontual de um filme entregue e «igual ao anterior» não evitam nada (o que foi atendido fica)
    assert D.acervo_usado(hist, ped, {"reprovacao": "troca a palavra ABA por ABAS", "versao_anterior": "v1"})["lut"] == []
    assert D.acervo_usado(hist, {"texto": "igual ao anterior"}, None)["lut"] == []


def test_padrao_da_linguagem_ja_usado_vira_outro_da_mesma_familia_e_forca(nav):
    ped = {"texto": "bastidor da creat", "tipo_video": "bastidor"}
    _c, r0, _cat, _an = _rodar(ped, acervo=nav)
    pad = r0["edl"]["acervo"]["lut"]
    assert pad["id"] == "cinema-quente-pele" and pad["de"] == "linguagem"   # 1o filme: o padrão da linguagem, com a pele protegida
    hist = [{"projeto": "p0", "versao": "v1", "cliente": "creat", "entregue": True, "familias": {}, "direcao": r0["direcao"]}]
    _c, r1, _cat, _an = _rodar(ped, acervo=nav, historico=hist)
    lut = r1["edl"]["acervo"]["lut"]
    f = {i["id"]: i for i in nav["lut"]}[lut["id"]]
    assert lut["id"] != pad["id"] and (f["familia"], f["forca"]) == ("cinema-quente", "media") and f["pele"] is True
    assert lut["intensidade"] == pad["intensidade"]                      # a força da linguagem fica; muda o filtro
    assert any("foi usado nos últimos filmes" in a for a in r1["edl"]["origem"]["avisos"])


def test_correcao_pontual_fica_com_o_item_do_filme_entregue(nav):
    d = direcao()
    d["linguagem"] = "bastidor_vivo"
    d["acervo"] = {"lut": {"familia": "noturno-neon", "forca": "forte"}}
    ant = {"acervo": {"lut": {"id": "neon-roxo", "familia": "noturno-neon", "forca": "forte"}}}
    r = D.escolher_acervo(d, nav=nav, semente="outro", anterior=ant)
    assert d["acervo"]["lut"]["id"] == "neon-roxo" and r[0]["como"] == "herdado"
    d2 = {"linguagem": "bastidor_vivo", "acervo": {"lut": {"familia": "pb"}}}       # outra família: sorteia de novo
    D.escolher_acervo(d2, nav=nav, semente="outro", anterior=ant)
    assert {i["id"]: i for i in nav["lut"]}[d2["acervo"]["lut"]["id"]]["familia"] == "pb"
    d3 = {"acervo": {"lut": {"familia": "pb"}}}
    assert D.escolher_acervo(d3, nav=None) == [] and "id" not in d3["acervo"]["lut"]  # sem biblioteca: a direção segue como veio


def test_cara_protegida_pelo_dono_leva_o_acervo_e_familia_sem_biblioteca_nao_fica_na_direcao(nav):
    ant = {"estilo": "cinetico", "trilha": {"id": "t"}, "acervo": {"lut": {"id": "quente-suave"}, "legenda": {"id": "cinetica-lima-treino"}}}
    nova = {"estilo": "cinema", "trilha": {"id": "u"}, "acervo": {"lut": {"id": "pb-forte"}}}
    # «mantém a legenda» / «a cor está boa» / ajuste pontual que não toca na cara: filtro, textura e estilo de legenda voltam
    out = D.preservar_no_ajuste(nova, ant, None, campos=["estilo"])
    assert out["acervo"] == ant["acervo"] and out["estilo"] == "cinetico" and out["trilha"] == {"id": "u"}
    assert "acervo" not in D.preservar_no_ajuste(nova, {"estilo": "cinetico"}, None, campos=["estilo"])   # o filme anterior não tinha: sai
    assert D.preservar_no_ajuste(nova, ant, None, campos=["trilha"])["acervo"] == nova["acervo"]          # só a música protegida: o acervo é o novo
    assert D.preservar_no_ajuste({"x": 1}, {"y": 2}, None, campos=["estilo"]) == {"x": 1}                 # sem acervo em nenhum: como antes
    # biblioteca ilegível na hora de dirigir: a família sem id sai da direção e o filme resolve com o padrão da linguagem
    def ajuste(d):
        d["acervo"] = {"lut": {"familia": "pb", "forca": "forte"}, "legenda": {"personalidade": "cinetica"}}
        d["blocos"][1]["acervo"] = {"textura": {"categoria": "vhs"}}
    _c, r, _cat, _an = _rodar({"texto": "reel do evento", "tipo_video": "evento"}, ajuste, acervo=None)
    d = r["direcao"]
    assert "legenda" not in d["acervo"] and d["acervo"]["lut"].get("id") and "familia" not in d["acervo"]["lut"]
    assert d["blocos"][1]["acervo"] == {} and validar.erros("edl", r["edl"]) == []


# ================================================================ (b) categorias de textura e ficha que não perde metadado
def test_categorias_novas_de_textura_e_todo_item_do_pacote_tem_categoria(nav, tmp_path):
    for c, mistura in (("vhs", "overlay"), ("crt", "overlay"), ("vinheta", "multiply"), ("gradiente", "soft_light"), ("halacao", "screen")):
        assert B.CATEGORIAS_TEXTURA[c] == mistura
    antigas = {"grao": "overlay", "poeira": "screen", "vazamento_luz": "screen", "arranhado": "screen", "bokeh": "screen", "papel": "multiply"}
    assert all(B.CATEGORIAS_TEXTURA[k] == v for k, v in antigas.items())               # as de antes não mudam
    cat = {i["id"]: i["categoria"] for i in nav["textura"]}
    assert len(cat) == 79 and all(c in B.CATEGORIAS_TEXTURA for c in cat.values())
    assert (cat["vhs-linhas"], cat["vhs-ruido-loop"], cat["crt-fosforo"], cat["vinheta-suave"], cat["gradiente-rosa-roxo"],
            cat["halacao-quente"], cat["halacao-quente-loop"], cat["grao-fino"]) == ("vhs", "vhs", "crt", "vinheta", "gradiente",
                                                                                      "halacao", "halacao", "grao")
    # a ficha de um pacote pode declarar a categoria nova; e o pacote de antes (que dizia a categoria-mãe) entra com a nova
    assert B.completar_pelo_pacote("textura", "vinheta-media", {"categoria": "vazamento_luz"})["categoria"] == "vinheta"
    assert B.completar_pelo_pacote("textura", "vazamento-azul", {"categoria": "vazamento_luz"})["categoria"] == "vazamento_luz"
    png = tmp_path / "v.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=720x1280", "-frames:v", "1", str(png)], check=True)
    f = B.conferir_ficha("textura", png, {"categoria": "vinheta"})
    assert (f["categoria"], f["mistura"]) == ("vinheta", "multiply")


def _pacote_de_filtro(pasta: pathlib.Path, ficha: dict) -> pathlib.Path:
    from motor.ferramentas import acervo_gerar as G
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "quente-suave.cube"
    arq.write_text(G.gerar_cube("quente-suave", 9), encoding="utf-8")
    ind = {"versao": 6, "luts": [{"id": "quente-suave", "titulo": "Quente suave", "arquivo": arq.name, "licenca": LIC, "clima": "cinematografico",
                                  "sha256": hashlib.sha256(arq.read_bytes()).hexdigest(), **ficha}]}
    (pasta / "indice.json").write_text(json.dumps(ind, ensure_ascii=False), encoding="utf-8")
    return pasta


def test_ficha_do_filtro_guarda_familia_forca_usos_e_prova_de_pele(dados, tmp_path):
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    pele = {"dh_medio": 1.2, "dh_max": 3.4, "croma_min": 0.92, "croma_max": 1.08, "estouro": 0}
    r = B.registrar_pacote(cfg, arm, _pacote_de_filtro(tmp_path / "p1", {"familia": "cinema-quente", "forca": "suave",
                                                                         "usos": ["institucional", "bastidor"], "pele": pele}))
    assert r["novos"] == ["lut quente-suave"] and r["fora"] == []
    i = B.ler(cfg, "lut")[0]
    assert (i["familia"], i["forca"], i["usos"]) == ("cinema-quente", "suave", ["institucional", "bastidor"])
    assert i["pele"]["passa"] is True and i["pele"]["dh_max"] == 3.4
    f = B.ficha_navegavel("lut", i)
    assert (f["familia"], f["forca"], f["pele"]) == ("cinema-quente", "suave", True)


def test_pacote_reenviado_com_o_mesmo_arquivo_atualiza_so_a_ficha(dados, tmp_path, monkeypatch):
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    # 1) subiu com a ficha de antes (sem família): é como o servidor ficou com o motor antigo
    B.registrar_pacote(cfg, arm, _pacote_de_filtro(tmp_path / "p1", {}))
    antes = B.ler(cfg, "lut")[0]
    for k in ("familia", "forca", "usos", "pele"):                       # o motor de antes jogava isso fora
        antes.pop(k, None)
    B._gravar(cfg, "lut", [antes])
    # mesmo sem o campo na ficha, a navegação acha a família pelo id (metadado do pacote grande)
    assert B.ficha_navegavel("lut", antes)["familia"] == "cinema-quente" and B.ficha_navegavel("lut", antes)["pele"] is True
    # 2) o pacote novo, MESMO arquivo: o item continua "igual", o arquivo não é regravado e a ficha ganha o metadado
    gravou = []
    real = arm.gravar
    monkeypatch.setattr(arm, "gravar", lambda *a, **k: (gravou.append(a), real(*a, **k))[1], raising=False)
    r = B.registrar_pacote(cfg, arm, _pacote_de_filtro(tmp_path / "p2", {"familia": "cinema-quente", "forca": "suave",
                                                                         "usos": ["evento"], "pele": {"dh_max": 2.0}}))
    assert r["iguais"] == ["lut quente-suave"] and r["metadados"] == ["lut quente-suave"] and r["atualizados"] == [] and gravou == []
    depois = B.ler(cfg, "lut")[0]
    assert (depois["familia"], depois["forca"], depois["usos"], depois["pele"]["passa"]) == ("cinema-quente", "suave", ["evento"], True)
    assert depois["chave"] == antes["chave"] and depois["sha256_origem"] == antes["sha256_origem"]
    # 3) de novo, igual: nada muda (e um pacote antigo sem os campos não apaga o que já está)
    assert B.registrar_pacote(cfg, arm, _pacote_de_filtro(tmp_path / "p3", {"familia": "cinema-quente", "forca": "suave",
                                                                            "usos": ["evento"], "pele": {"dh_max": 2.0}}))["metadados"] == []
    assert B.registrar_pacote(cfg, arm, _pacote_de_filtro(tmp_path / "p4", {}))["metadados"] == []
    assert B.ler(cfg, "lut")[0]["usos"] == ["evento"]


# ================================================================ (c) filtro com a pele protegida
def test_padrao_da_linguagem_aponta_para_a_versao_com_pele_protegida(dados):
    lg = LING.obter("bastidor_vivo")
    assert LING.ACERVO_PADRAO["bastidor_vivo"]["lut"]["id"] == "cinema-quente"
    assert LING.acervo_padrao(lg, existe={"cinema-quente", "cinema-quente-pele"})["lut"] == {"id": "cinema-quente-pele", "intensidade": 0.35}
    assert LING.acervo_padrao(lg, existe={"cinema-quente"})["lut"]["id"] == "cinema-quente"       # queda: o id de antes
    assert LING.acervo_padrao(lg, existe={"cinema-quente", "cinema-quente-pele"}, pessoa=False)["lut"]["id"] == "cinema-quente"
    assert LING.acervo_padrao(LING.obter("comunicado_claro"), existe={"cinema-quente-pele"})["lut"] is None
    # os que não têm gêmea `-pele` apontam para o mais parecido que passou na prova
    assert LING.acervo_padrao(LING.obter("institucional_premium"), existe={"teal-laranja-suave", "teal-laranja-limpo"})["lut"]["id"] == "teal-laranja-limpo"
    assert LING.acervo_padrao(LING.obter("treino_energia"), existe={"bleach-bypass", "doc-cinza-urbano"})["lut"]["id"] == "doc-cinza-urbano"
    # sem `existe`, lê a biblioteca do servidor (a mesma pasta que o resolvedor lê)
    assert LING.acervo_padrao(lg)["lut"]["id"] == "cinema-quente"       # servidor vazio: o de antes
    _biblioteca(dados, grande=True)
    assert LING.acervo_padrao(lg)["lut"]["id"] == "cinema-quente-pele"


def test_resolvedor_poe_o_filtro_protegido_do_padrao_e_cai_no_antigo_sem_ele(dados):
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()

    def nova():
        d = direcao()
        d.update(linguagem="bastidor_vivo", vel_fala=1.0)
        d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}]
        d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
        return d

    def resolver(d):
        return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), exigir_ancora=True)
    _biblioteca(dados, grande=False)                                     # o servidor de hoje: só os 12 de base
    assert resolver(nova())["acervo"]["lut"]["id"] == "cinema-quente"
    _biblioteca(dados, grande=True)                                      # o pacote subiu: entra a versão com a pele protegida
    d = nova()
    edl = resolver(d)
    assert edl["acervo"]["lut"]["id"] == "cinema-quente-pele" and edl["acervo"]["lut"]["de"] == "linguagem"
    assert d["acervo"]["lut"]["id"] == "cinema-quente-pele"              # gravado na direção: a guardada re-resolve igual
    # direção já entregue com o id antigo gravado continua com ele (o filme não muda sozinho na remontagem)
    velha = nova()
    velha["acervo"] = {"lut": {"id": "cinema-quente", "intensidade": 0.35}, "textura": {"id": "nenhum"}}
    assert resolvedor.resolver(velha, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())["acervo"]["lut"]["id"] == "cinema-quente"


def test_os_nove_reprovados_nao_saem_por_caminho_automatico_com_pessoa_em_cena(nav, nav_hoje):
    assert set(LING.luts_reprovados_na_pele()) == set(REPROVADOS)
    fichas = {i["id"]: i for i in nav["lut"]}
    assert all(fichas[r]["pele"] is False for r in REPROVADOS) and sum(1 for i in nav["lut"] if i["pele"] is True) == 61
    for r in REPROVADOS:
        fam = fichas[r]["familia"]
        tem_outro = any(i["familia"] == fam and i["pele"] is True for i in nav["lut"])
        sorteados = {B.escolher_do_acervo(nav, "lut", {"familia": fam, "forca": fichas[r]["forca"]}, semente=f"p{k}")[0]["id"] for k in range(40)}
        assert (r not in sorteados) == tem_outro, (r, sorteados)        # só a sépia (família sem outro) continua saindo
        f, como, motivo = B.escolher_do_acervo(nav, "lut", {"id": r})    # pedido pelo nome com pessoa em cena: entra o protegido
        if tem_outro:
            assert f["id"] != r and f["pele"] is True and como == "protegido" and "prova de pele" in motivo, r
        else:
            assert (r, f["id"], como) == ("sepia-memoria", "sepia-memoria", "id")
        assert B.escolher_do_acervo(nav, "lut", {"id": r}, pessoa=False)[0]["id"] == r           # sem pessoa em cena: o pedido vale
        padrao = [l for l, a in LING.ACERVO_PADRAO.items() if (a.get("lut") or {}).get("id") == r]
        for l in padrao:                                                 # padrão de linguagem: nunca o reprovado, havendo o protegido
            assert LING.acervo_padrao(LING.obter(l), existe=set(fichas))["lut"]["id"] != r, (l, r)
    assert fichas["cinema-quente-pele"]["familia"] == "cinema-quente" and B.escolher_do_acervo(nav, "lut", {"id": "noturno"})[0]["id"] == "noturno-pele"
    # servidor de hoje (sem as protegidas): o reprovado fica (não há alternativa), com o motivo registrado
    f, como, motivo = B.escolher_do_acervo(nav_hoje, "lut", {"id": "cinema-quente"})
    assert (f["id"], como) == ("cinema-quente", "id") and "não tem versão protegida" in motivo
    assert D.pessoa_no_material({"clipes": [{"pessoas": "", "falas": [], "momentos": [{"tipo": "broll"}]}]}) is False
    assert D.pessoa_no_material({"clipes": [{"pessoas": "", "falas": [{"id": "F01.1"}], "momentos": []}]}) is True
    assert D.pessoa_no_material(None) is True                            # na dúvida, protege a pele


# ================================================================ (d) HyperFrames: só com prova, por função, com queda
def test_diretor_ve_so_blocos_hf_com_prova_agrupados_por_funcao(monkeypatch):
    por = LING.hyperframes_por_funcao()
    assert set(por) == {"legenda", "transicao"}
    ids = {b["id"] for bs in por.values() for b in bs}
    assert "hf_leg_destaque" in ids and "hf_tr_flash" in ids
    assert not ids & {"hf_leg_editorial", "hf_leg_camadas", "hf_leg_particulas", "hf_leg_textura", "hf_tr_cortina"}   # prova vermelha
    txt = LING.texto_hyperframes()
    assert txt.splitlines()[0].startswith("- legenda, `acervo.legenda`") and txt.splitlines()[1].startswith("- transição, `saida_hf`")
    assert "hf_leg_editorial" not in txt and "hf_tr_parede parede de palavras que inverte e limpa (pede `texto_tela` no bloco)" in txt
    assert "bastidor_vivo: leg recorte, destaque, pilula · tra flash, rabisco, colagem" in txt
    assert {b["id"] for b in LING.hyperframes_por_funcao("cinema_documental")["legenda"]} == {"hf_leg_peso"}
    assert LING.hf_aceito("hf_tr_flash", "bastidor_vivo", "transicao") and not LING.hf_aceito("hf_tr_flash", "cinema_documental", "transicao")
    # bloco que perde a prova some do prompt sozinho; função nova (título) aparece quando ganha prova
    reg, prv = OV._hf_ler()
    prv2 = {k: ({**v, "ok": False} if k == "hf_tr_flash" else v) for k, v in prv.items()}
    reg2 = {**reg, "hf_tit_cartaz": {"tipo": "titulo", "nome": "Cartaz"}}
    monkeypatch.setattr(OV, "_hf_ler", lambda: (reg2, {**prv2, "hf_tit_cartaz": {"ok": True}}))
    assert "hf_tr_flash" not in LING.texto_hyperframes() and "- título, " in LING.texto_hyperframes()


def test_transicao_hf_entra_como_camada_do_kit_com_a_queda_embutida(monkeypatch, tmp_path):
    from motor.etapas.qa import zona_segura as ZS
    kit = {"id": "trans_B1", "modelo": "transicao", "de": 3.85, "ate": 4.15, "props": {"tipo": "whip", "corte": 4.0}}
    edl = _edl_de_fala(motion=[copy.deepcopy(kit)])
    d = {"linguagem": "bastidor_vivo", "blocos": [{"id": "B1", "saida_hf": "hf_tr_flash"}, {"id": "B2", "saida_hf": "hf_tr_flash"}]}
    assert validar.erros("direcao", {**direcao(), "blocos": [{**direcao()["blocos"][0], "saida_hf": "hf_tr_flash"}] + direcao()["blocos"][1:]}) == []
    avisos = D.aplicar_no_edl(d, edl, hf_estado=lambda: None)
    cam = next(m for m in edl["motion"] if (m.get("props") or {}).get("hf"))
    assert cam["modelo"] == "transicao" and cam["id"] == "trans_B1" and cam["props"]["hf"] == "hf_tr_flash" and cam["props"]["tipo"] == "whip"
    assert cam["de"] < 4.0 < cam["ate"] and len(edl["motion"]) == 1 and validar.erros("edl", edl) == []
    assert cam["modelo"] in ZS.TELA_CHEIA                               # a conferência a trata como a transição de sempre
    assert any("B2" in a and "último bloco" in a for a in avisos)        # sem corte de saída: não entra, com aviso
    assert edl["origem"]["acervo_onda8"]["transicoes"] == [{"bloco": "B1", "hf": "hf_tr_flash", "corte": 4.0}]
    # o overlay tira a camada do Chromium do kit e a manda para a ponte, com a do kit de reserva
    cena = OV.cena_do_edl(edl)
    assert not [c for c in cena["camadas"] if c["modelo"] == "transicao"]
    hf = cena["hyperframes"][0]
    assert hf["modelo"] == "hf_tr_flash" and hf["props"]["reserva"]["props"] == {"tipo": "whip", "corte": 4.0}
    # a ponte não está (Node velho, HyperFrames fora da máquina, tempo esgotado): volta a camada do kit, a montagem segue
    for motivo in ("Node 20.11.0 abaixo do mínimo do HyperFrames (22.19.0)", "HyperFrames não está nesta máquina"):
        monkeypatch.setattr(OV, "_hf_disponivel", lambda motivo=motivo: motivo)
        cena2, prontos, av = OV._hf_preparar(edl, OV.cena_do_edl(edl), tmp_path, 1.0, 2)
        volta = [c for c in cena2["camadas"] if c["modelo"] == "transicao"]
        assert prontos == [] and len(volta) == 1 and volta[0]["props"] == {"tipo": "whip", "corte": 4.0}
        assert motivo in av[0] and "ficou a de sempre (transicao)" in av[0]
    # corte que só tem a transição do vídeo (shader): a camada HyperFrames some e a do vídeo continua, com o nome no aviso
    edl3 = _edl_de_fala()
    D.aplicar_no_edl({"linguagem": "bastidor_vivo", "blocos": [{"id": "B1", "saida_hf": "hf_tr_rabisco"}]}, edl3, hf_estado=lambda: None)
    cena3, prontos, av = OV._hf_preparar(edl3, OV.cena_do_edl(edl3), tmp_path, 1.0, 2)
    assert prontos == [] and cena3["camadas"] == [] or all(c["modelo"] != "transicao" for c in cena3["camadas"])
    assert "ficou a de sempre (chicote)" in av[0]


def test_bloco_hf_sem_prova_fora_da_linguagem_ou_demais_fica_no_kit(tmp_path):
    blocos = [{"id": f"B{k}", "funcao": "prova", "intensidade": 3, "t0": 2.0 * (k - 1), "t1": 2.0 * k} for k in range(1, 7)]
    edl = _edl_de_fala(dur=12.0, blocos=blocos)
    antes = copy.deepcopy(edl["motion"])
    d = {"linguagem": "bastidor_vivo", "blocos": [{"id": "B1", "saida_hf": "hf_tr_cortina"},     # prova vermelha
                                                  {"id": "B2", "saida_hf": "hf_tr_veu"},         # de outra linguagem
                                                  {"id": "B9", "saida_hf": "hf_tr_flash"}]}      # bloco que não está no filme
    av = D.aplicar_no_edl(d, edl, hf_estado=lambda: None)
    assert edl["motion"] == antes and len(av) == 3 and all("ficou a transição de sempre" in a for a in av)
    assert av == [a for a in edl["origem"]["avisos"]]
    d = {"linguagem": "bastidor_vivo", "blocos": [{"id": f"B{k}", "saida_hf": "hf_tr_flash"} for k in range(1, 6)]}
    av = D.aplicar_no_edl(d, edl, hf_estado=lambda: None)
    assert len([m for m in edl["motion"] if (m.get("props") or {}).get("hf")]) == LING.HF_TRANSICOES_MAX == 3
    assert sum("já tem 3 transições HyperFrames" in a for a in av) == 2
    # bloco que pede o texto do filme só entra com `texto_tela` no bloco (não se inventa palavra)
    e2 = _edl_de_fala()
    av = D.aplicar_no_edl({"linguagem": "oferta_varejo", "blocos": [{"id": "B1", "saida_hf": "hf_tr_parede"}]}, e2, hf_estado=lambda: None)
    assert not e2["motion"] and "texto_tela" in av[0]
    D.aplicar_no_edl({"linguagem": "oferta_varejo", "blocos": [{"id": "B1", "saida_hf": "hf_tr_parede",
                                                                 "texto_tela": [{"texto": "OFERTA", "na_palavra": "oferta"}]}]}, e2, hf_estado=lambda: None)
    assert e2["motion"][0]["props"]["hf"] == "hf_tr_parede" and e2["motion"][0]["props"]["texto"] == "OFERTA"


def test_hyperframes_fora_da_maquina_o_filme_ja_nasce_com_o_do_kit(nav):
    def ajuste(d):
        d["acervo"] = {"legenda": {"id": "hf_leg_destaque"}}
        d["blocos"][0]["saida_hf"] = "hf_tr_flash"
    ped = {"texto": "reel do evento", "tipo_video": "evento"}
    _c, sem, _cat, _an = _rodar(ped, acervo=nav)
    _c, r, _cat, _an = _rodar(ped, ajuste, acervo=nav, hf_estado=lambda: "Node 20.11.0 abaixo do mínimo do HyperFrames (22.19.0)")
    edl = r["edl"]
    assert edl["legendas"]["modelo"] == sem["edl"]["legendas"]["modelo"] and not str(edl["legendas"]["modelo"]).startswith("hf_")
    assert not [m for m in edl["motion"] if (m.get("props") or {}).get("hf")] and "hyperframes" not in OV.cena_do_edl(edl)
    av = edl["origem"]["avisos"]
    assert any("legenda HyperFrames «hf_leg_destaque» não entrou (Node 20.11.0" in a for a in av)
    assert any("transição HyperFrames «hf_tr_flash» não entrou" in a for a in av)
    assert "HyperFrames" not in _c.catalogos[0] and "hf_leg_" not in _c.catalogos[0]     # fora da máquina: nem é oferecido
    # fecho da onda 8: o que não entrou sai da direção guardada (ela vale como o filme entregue)
    assert "legenda" not in (r["direcao"].get("acervo") or {}) and not any(b.get("saida_hf") for b in r["direcao"]["blocos"])
    # com a ponte na máquina os dois entram, e o EDL continua válido
    _c, r2, _cat, _an = _rodar(ped, ajuste, acervo=nav, hf_estado=lambda: None)
    assert "hf_leg_destaque" in _c.catalogos[0] and "`saida_hf` no bloco" in _c.catalogos[0]
    assert r2["edl"]["legendas"]["modelo"] == "hf_leg_destaque" and validar.erros("edl", r2["edl"]) == []
    assert [m["props"]["hf"] for m in r2["edl"]["motion"] if (m.get("props") or {}).get("hf")] == ["hf_tr_flash"]
    assert [c["modelo"] for c in OV.cena_do_edl(r2["edl"])["hyperframes"] if c["modelo"].startswith("hf_leg_")]
    # a conferência reprovou a legenda da versão anterior: a correção não insiste no bloco HyperFrames de legenda
    qa = {"checagens": [{"id": "legenda_contraste", "ok": False, "bloqueia": False, "detalhe": "2,1:1"}]}
    assert D._qa_reprovou_legenda({"corrigir_qa": qa}) and not D._qa_reprovou_legenda({"corrigir_qa": {"checagens": [{"id": "pico", "ok": False}]}})
    e3 = _edl_de_fala()
    av = D.aplicar_no_edl({"linguagem": "bastidor_vivo", "acervo": {"legenda": {"id": "hf_leg_destaque"}}}, e3, hf_estado=lambda: None, sem_hf=True)
    assert e3["legendas"]["modelo"] == "legenda_cinetica" and "conferência reprovou" in av[0]
    # bloco de legenda sem prova ou de outra linguagem: fica a do kit
    for bloco, ling in (("hf_leg_editorial", "bastidor_vivo"), ("hf_leg_matriz", "bastidor_vivo")):
        e4 = _edl_de_fala()
        D.aplicar_no_edl({"linguagem": ling, "acervo": {"legenda": {"id": bloco}}}, e4, hf_estado=lambda: None)
        assert e4["legendas"]["modelo"] == "legenda_cinetica"


def test_ponte_confere_o_node_e_o_overlay_trata_node_velho_como_queda(monkeypatch):
    ponte = OV.HF_DIR / "ponte.cjs"
    js = ("const p=require(process.argv[1]);console.log(JSON.stringify([p.nodeMinimo(),p.nodeServe('22.18.9'),p.nodeServe('22.19.0'),"
          "p.nodeServe('v24.1.0'),p.nodeServe('20.11.0'),p.versaoMenor('22.9.0','22.19.0'),p.SAIDA_NODE_VELHO]))")
    r = subprocess.run(["node", "-e", js, str(ponte)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == ["22.19.0", False, True, True, False, True, 7]
    falso = types.SimpleNamespace(returncode=0, stderr="", stdout='HFVER {"bin":"x","versao":"0.10.46","fixada":"0.10.46","confere":true,'
                                                                 '"node":"20.11.0","node_minimo":"22.19.0","node_ok":false}')
    monkeypatch.setattr(OV.subprocess, "run", lambda *a, **k: falso)
    assert OV._hf_disponivel() == "Node 20.11.0 abaixo do mínimo do HyperFrames (22.19.0)"
    monkeypatch.setattr(OV.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=7, stderr="HF_NODE_VELHO: Node 20.11.0 < 22.19.0", stdout=""))
    assert "Node abaixo do mínimo" in OV._hf_disponivel()
    falso.stdout = falso.stdout.replace('"node_ok":false', '"node_ok":true')
    monkeypatch.setattr(OV.subprocess, "run", lambda *a, **k: falso)
    assert OV._hf_disponivel() is None
    # `hf_estado` guarda a resposta por 5 min e nunca levanta
    OV._HF_ESTADO.clear()
    chamadas = []
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: chamadas.append(1) or "fora")
    assert OV.hf_estado(agora=1000.0) == "fora" and OV.hf_estado(agora=1100.0) == "fora" and len(chamadas) == 1
    assert OV.hf_estado(agora=1000.0 + OV.HF_ESTADO_S + 1) == "fora" and len(chamadas) == 2
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: (_ for _ in ()).throw(OSError("sem node")))
    OV._HF_ESTADO.clear()
    assert "OSError" in OV.hf_estado(agora=5000.0)
    OV._HF_ESTADO.clear()


def test_prova_do_bloco_de_legenda_mede_contraste_proprio_e_o_motor_respeita(monkeypatch):
    import importlib.util

    import numpy as np
    spec = importlib.util.spec_from_file_location("provar_hf", OV.HF_DIR / "provar.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)

    def quadro(letra, contorno=None, placa=None):
        q = np.zeros((200, 600, 4), np.uint8)
        if placa:
            q[40:160, 40:560] = (*placa, 255)
        for x in range(100, 500, 40):                                      # "letras": barras com vão entre elas
            if contorno:
                q[70:130, x - 4:x + 24] = (*contorno, 255)
            q[78:122, x:x + 20] = (*letra, 255)
        return q
    assert P.contraste_proprio([quadro((255, 255, 255))]) < 1.5            # letra branca sem nada atrás some no fundo branco
    assert P.contraste_proprio([quadro((94, 227, 240))]) < 2.0             # neon ciano sem contorno: idem
    assert P.contraste_proprio([quadro((255, 255, 255), contorno=(20, 14, 12))]) > 15
    assert P.contraste_proprio([quadro((255, 255, 255), placa=(229, 35, 27))]) >= P.CONTRASTE_PROPRIO_MIN == 4.5
    assert P.contraste_proprio([np.zeros((10, 10, 4), np.uint8)]) is None
    # prova nova que mediu um bloco de legenda sem contraste próprio: ele some do prompt e não entra em filme
    reg, prv = _HF_LER_REAL()
    monkeypatch.setattr(OV, "_hf_ler", _HF_LER_REAL)
    # fecho da onda 8: prova SEM a medida (as 11 de hoje) não vale para legenda: o bloco não é oferecido nem aceito;
    # a transição não depende dessa medida e continua
    assert "contraste_proprio" not in prv["hf_leg_destaque"] and not LING.hf_aceito("hf_leg_destaque", "bastidor_vivo", "legenda")
    assert "legenda" not in LING.hyperframes_por_funcao() and LING.hf_aceito("hf_tr_flash", "bastidor_vivo", "transicao")
    assert "hf_leg_" not in LING.texto_hyperframes() and "hf_tr_flash" in LING.texto_hyperframes()
    prv2 = {**prv, "hf_leg_destaque": {**prv["hf_leg_destaque"], "contraste_proprio": 1.4},
            "hf_leg_pilula": {**prv["hf_leg_pilula"], "contraste_proprio": 9.8}}
    monkeypatch.setattr(OV, "_hf_ler", lambda: (reg, prv2))
    assert not LING.hf_aceito("hf_leg_destaque", "bastidor_vivo", "legenda") and LING.hf_aceito("hf_leg_pilula", "bastidor_vivo", "legenda")
    assert "hf_leg_destaque" not in LING.texto_hyperframes().split("- transição")[0]
    edl = _edl_de_fala()
    av = D.aplicar_no_edl({"linguagem": "bastidor_vivo", "acervo": {"legenda": {"id": "hf_leg_destaque"}}}, edl, hf_estado=lambda: None)
    assert edl["legendas"]["modelo"] == "legenda_cinetica" and "sem prova em quadro" in av[0]


# ================================================================ os 40 estilos de legenda entram no filme, com as conferências
def test_estilo_de_legenda_do_acervo_entra_no_edl_no_overlay_e_na_medida_de_contraste(nav):
    from motor.etapas.montagem import rostos as RO
    from motor.etapas.montagem import texto_caixas as TC
    edl = _edl_de_fala("legenda")
    d = {"linguagem": "bastidor_vivo", "acervo": {"legenda": {"id": "cinetica-lima-treino", "personalidade": "cinetica"}}}
    assert validar.erros("direcao", {**direcao(), "acervo": {"legenda": {"personalidade": "cinetica", "clima": "energetico"}}}) == []
    assert D.aplicar_no_edl(d, edl, nav=nav) == []
    lg = edl["legendas"]
    assert lg["modelo"] == "legenda_cinetica" and lg["acervo"]["id"] == "cinetica-lima-treino" and lg["acervo"]["de"] == "familia"
    assert lg["acervo"]["props"] == {"corChave": "#C6F432", "tamanho": 72, "tamanhoChave": 340, "chaveLargura": 0.66, "porPagina": 4}
    assert validar.erros("edl", edl) == []
    cams = OV.camadas_legenda(edl)
    assert cams and all(c["modelo"] == "legenda_cinetica" for c in cams)
    p = cams[0]["props"]
    # 22/12: a letra comum do estilo (72 px) sobe para o piso de leitura (overlay.CINETICA_PISO_TAMANHO); o resto é o do estilo
    assert (p["tamanho"], p["tamanhoChave"], p["corChave"], p["porPagina"]) == (92, 340, "#C6F432", 4)
    assert max(len(c["props"]["palavras"]) for c in cams) <= 4            # as páginas seguem o estilo (eram 5)
    assert all(TC.layout_legenda(c, 1080, 1920) for c in cams)            # a régua de texto mede o que vai ser desenhado
    # a cor da chave do estilo entra na medida de contraste da montagem, seguida das cores da casa
    assert edl["origem"]["paleta_destaque"] == ["#C6F432", "#F5B84D", "#E5231B"]
    assert [hx for _n, hx in RO.paleta_destaque(edl)][0] == "#C6F432"
    # com o título do gancho no ar a página não leva palavra grande (22/12, conserto da junção: antes a chave só encolhia)...
    e2 = _edl_de_fala("legenda", motion=[{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.0, "props": {"linhas": ["OI"]}}])
    D.aplicar_no_edl(d, e2, nav=nav)
    assert not any(w.get("chave") for w in OV.camadas_legenda(e2)[0]["props"]["palavras"])
    # ...e no filme antigo (encaixado pelo passo do rosto de antes) a chave encolhe como sempre
    e2["origem"] = {**(e2.get("origem") or {}), "texto_rosto": {"algo": "tr3"}}
    assert OV.camadas_legenda(e2)[0]["props"]["tamanhoChave"] == OV.CINETICA_CHAVE_GANCHO
    # estilo de adesivo: uma palavra por página, tamanho e largura dele; a altura só dentro da faixa segura
    e3 = _edl_de_fala("legenda")
    D.aplicar_no_edl({"acervo": {"legenda": {"id": "adesivo-oferta-gigante"}}}, e3, nav=nav)
    c3 = OV.camadas_legenda(e3)
    assert e3["legendas"]["modelo"] == "legenda_adesivo" and e3["legendas"]["y"] == 0.58 and e3["legendas"]["acervo"]["de"] == "direcao"
    assert c3[0]["modelo"] == "legenda_adesivo" and (c3[0]["props"]["tamanho"], c3[0]["props"]["largura"], c3[0]["props"]["porPagina"]) == (128, 0.84, 1)
    assert all(w["quebra"] for c in c3 for w in c["props"]["palavras"][1:])
    e4 = _edl_de_fala("legenda")
    D.aplicar_no_edl({"acervo": {"legenda": {"id": "adesivo-alto-compacto"}}}, e4, nav=nav)      # estilo "no alto" (y 0,30)
    assert e4["legendas"]["y"] == 0.62 and e4["legendas"]["acervo"]["props"]["tamanho"] == 88   # fica na altura do filme
    assert all(c["props"]["y"] == 0.62 for c in OV.camadas_legenda(e4))


def test_estilo_sem_prova_sumido_ou_de_modelo_nao_paginado_fica_a_legenda_da_linguagem(nav):
    for pid, trecho in (("cinetica-lima", "sem contraste medido"), ("letra-lima-academia", "não é paginado"), ("nao-existe", "não está no acervo")):
        edl = _edl_de_fala("legenda")
        antes = copy.deepcopy(edl["legendas"])
        av = D.aplicar_no_edl({"acervo": {"legenda": {"id": pid}}}, edl, nav=nav)
        assert edl["legendas"] == antes and trecho in av[0] and "ficou a legenda da linguagem" in av[0], pid
    # filme do formato que já traz a legenda pronta (revelação) não troca de legenda
    edl = _edl_de_fala("legenda", motion=[{"id": "rev", "modelo": "legenda_revelada", "de": 0.0, "ate": 3.0, "props": {"frases": []}}])
    av = D.aplicar_no_edl({"acervo": {"legenda": {"id": "cinetica-lima-treino"}}}, edl, nav=nav)
    assert "acervo" not in edl["legendas"] and "já traz a legenda do formato" in av[0]
    # estilo de OUTRO modelo que não o da legenda do EDL é ignorado pelo overlay (EDL mexido à mão não mistura estilos)
    e2 = _edl_de_fala("legenda_cinema")
    e2["legendas"]["acervo"] = {"id": "x", "modelo": "legenda_cinetica", "props": {"tamanho": 200}}
    # 19/12 (prova 11): a legenda_cinema tem o piso de leitura (60 px), nunca o 200 de outro modelo
    assert OV.estilo_do_acervo(e2, "legenda_cinema") == {} and OV.camadas_legenda(e2)[0]["props"]["tamanho"] == OV.CINEMA_PISO_TAMANHO


def test_direcao_escolhe_legenda_por_personalidade_e_o_filme_resolve(nav):
    def ajuste(d):
        d["acervo"] = {"legenda": {"personalidade": "adesivo", "clima": "varejo"}}
    c, r, cat, an = _rodar({"texto": "oferta do mercado", "tipo_video": "anuncio"}, ajuste, acervo=nav)
    d, edl = r["direcao"], r["edl"]
    pid = d["acervo"]["legenda"]["id"]
    f = {i["id"]: i for i in nav["legenda"]}[pid]
    assert f["personalidade"] == "adesivo" and f["provado"] and edl["legendas"]["modelo"] == "legenda_adesivo"
    assert edl["legendas"]["acervo"]["id"] == pid and validar.erros("edl", edl) == [] and validar.erros("direcao", d) == []
    assert "Legenda (79 estilos com contraste medido)" in c.catalogos[0]
    # a direção guardada re-resolve com o mesmo estilo (ajuste direto, troca de música)
    edl2, _ = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(),
                              pedido={"texto": "oferta do mercado", "tipo_video": "anuncio"}, trilhas=TRILHAS, acervo_nav=nav)
    assert edl2["legendas"]["acervo"] == edl["legendas"]["acervo"] and edl2["legendas"]["modelo"] == "legenda_adesivo"


# ================================================================ (e) apoio por frase
def test_apoio_por_frase_vira_o_momento_do_catalogo_que_cobre_o_achado():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [{"busca": "salão vazio", "sobre": "F01.2", "dur": 1.0, "na_palavra": "automação"},
                                   {"m": "M01.1", "sobre": None, "dur": 1.5, "efeito": "lento"}]
    assert validar.erros("direcao", d) == []                               # `busca` sem `m` é direção válida
    pedidas = []

    def buscar(frases):
        pedidas.append(list(frases))
        return {"salão vazio": [{"origem": "acervo", "clipe": "x", "t0": 0, "t1": 2, "nota": 0.9},     # acervo não é do catálogo
                                {"origem": "projeto", "clipe": "a001", "t0": 26.0, "t1": 28.5, "tq": 27.0, "nota": 0.31}]}
    r = D.apoio_por_frase(d, cat, buscar)
    item = d["blocos"][1]["cobertura"][0]
    assert pedidas == [["salão vazio"]] and item["m"] == "M01.2" and item["busca"] == "salão vazio"   # M01.2 = 25-29 s (salão vazio)
    assert r == [{"bloco": "B2", "busca": "salão vazio", "m": "M01.2", "clipe": "a001", "fonte": "C01", "t0": 26.0, "t1": 28.5,
                  "nota": 0.31, "motivo": ""}]                           # fecho: o passo é o de etapas/broll_frase (traz a fonte)
    assert validar.erros("direcao", d) == [] and D.apoio_por_frase(d, cat, buscar) == [] and len(pedidas) == 1   # a guardada não busca de novo
    # o momento já usado na direção fica para trás quando o achado cruza dois
    d2 = direcao()
    d2["blocos"][1]["cobertura"] = [{"m": "M01.1", "sobre": None, "dur": 1.0}, {"busca": "torcida", "sobre": None, "dur": 1.0}]
    D.apoio_por_frase(d2, cat, lambda fs: {"torcida": [{"origem": "projeto", "clipe": "a001", "t0": 19.0, "t1": 26.0, "tq": 22.0, "nota": 0.2}]})
    assert d2["blocos"][1]["cobertura"][1]["m"] == "M01.2"


def test_apoio_sem_achado_sem_buscador_ou_com_erro_sai_com_aviso_e_o_filme_resolve(nav):
    def ajuste(d):
        d["blocos"][1]["cobertura"].append({"busca": "drone sobre a cidade", "sobre": None, "dur": 1.2})
    ped = {"texto": "reel do evento", "tipo_video": "evento"}
    for buscar, trecho in ((lambda fs: {}, "nenhuma imagem do material serve"), (None, "não está disponível nesta máquina"),
                           (lambda fs: (_ for _ in ()).throw(MemoryError("sem memória")), "falhou (MemoryError)")):
        c, r, _cat, _an = _rodar(ped, ajuste, acervo=nav, buscar_broll=buscar)
        cob = r["direcao"]["blocos"][1]["cobertura"]
        assert all(x.get("m") for x in cob) and not any(x.get("busca") for x in cob)       # o item saiu; os outros ficaram
        assert any("drone sobre a cidade" in a and trecho in a and "o bloco segue" in a for a in r["edl"]["origem"]["avisos"]), trecho
        assert ("Apoio por frase" in c.catalogos[0]) == callable(buscar)                 # o prompt só oferece o que funciona
    # com achado: o plano de apoio entra no filme e o rastro fica no EDL
    def ajuste2(d):
        d["blocos"][1]["cobertura"] = [{"busca": "salão vazio", "sobre": "F01.2", "dur": 1.0, "na_palavra": "automação"}]
    achado = {"salão vazio": [{"origem": "projeto", "clipe": "a001", "t0": 25.5, "t1": 28.0, "tq": 26.5, "nota": 0.4}]}
    _c, r, _cat, _an = _rodar(ped, ajuste2, acervo=nav, buscar_broll=lambda fs: achado)
    assert r["direcao"]["blocos"][1]["cobertura"][0]["m"] == "M01.2"
    assert r["edl"]["origem"]["broll_busca"][0]["m"] == "M01.2" and r["edl"]["origem"]["broll_busca"][0]["busca"] == "salão vazio"
    assert any(25.0 <= float(p.get("s0", -1)) <= 29.0 for p in r["edl"]["planos"])       # o trecho achado está no filme
    assert validar.erros("edl", r["edl"]) == []


# ================================================================ compatibilidade: nada antigo muda
def test_direcao_antiga_resolve_igual_e_sem_rastro_da_onda8(dados):
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    d = direcao()
    assert validar.erros("direcao", d) == []
    direto = resolvedor.resolver(copy.deepcopy(d), cat, [an], loja.modelo_com_modo("evento-reel", None), TRILHAS, vocabulario=loja.vocabulario(),
                                 projeto=cat["projeto"], pedido={"texto": "reel"}, nomes_confirmados=D.nomes_no_pedido({"texto": "reel"}))
    pela_etapa, prob = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises=[an], loja=loja, pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert prob == []
    for k in ("planos", "voz", "motion", "legendas", "fx", "sfx", "trilha", "duracao"):
        assert pela_etapa[k] == direto[k], k
    assert "acervo_onda8" not in pela_etapa["origem"] and "broll_busca" not in pela_etapa["origem"] and "acervo" not in pela_etapa
    assert D.aplicar_no_edl(d, copy.deepcopy(direto)) == [] and D.apoio_por_frase(copy.deepcopy(d), cat) == []


def test_legenda_sem_estilo_do_acervo_sai_como_antes():
    for modelo, chaves, por in (("legenda_cinetica", {"palavras", "y", "porPagina", "tamanho", "reta", "semSolta", "corChave"}, 5), ("legenda_cinema", {"palavras", "y", "porPagina", "saida", "tamanho", "peso", "espaco", "veu", "semSolta"}, 6),   # 19/12: piso de leitura; 23/12: a linha sem artigo sozinho
                                ("legenda", {"palavras", "y", "porPagina", "tamanho", "largura", "semSolta"}, 3)):   # 22/12: a cinética também tem piso
        edl = _edl_de_fala(modelo)
        cams = OV.camadas_legenda(edl)
        assert cams and all(set(c["props"]) == chaves and c["props"]["porPagina"] == por for c in cams), modelo
        assert OV.estilo_do_acervo(edl, modelo) == {}
    cams = OV.camadas_legenda(_edl_de_fala("legenda"))
    assert cams[0]["props"]["tamanho"] == 94 and cams[0]["props"]["largura"] == 0.72
    assert [w["quebra"] for w in cams[0]["props"]["palavras"]][:4] == [False, False, False, True]
    # camada `transicao` do kit sem `props.hf` passa como veio (nenhuma chave nova na cena)
    kit = {"id": "trans_B1", "modelo": "transicao", "de": 3.85, "ate": 4.15, "props": {"tipo": "whip", "corte": 4.0}}
    cena = OV.cena_do_edl(_edl_de_fala(motion=[copy.deepcopy(kit)]))
    assert "hyperframes" not in cena and kit in cena["camadas"]


@pytest.mark.skipif(not (CASO_REAL / "edl_v9.json").is_file(), reason="caso real do Super Kal (onda 7) não está nesta máquina")
def test_edl_real_do_super_kal_continua_valendo_sem_mudanca():
    for n in range(1, 10):
        edl = json.loads((CASO_REAL / f"edl_v{n}.json").read_text(encoding="utf-8"))
        assert validar.erros("edl", edl) == [], n                         # o schema novo aceita todo EDL antigo
        antes = copy.deepcopy(edl)
        cena = OV.cena_do_edl(edl)
        assert edl == antes and "hyperframes" not in cena, n
        if n in CENA_ANTES:                                               # a cena do overlay é a MESMA do código de antes
            assert hashlib.sha256(json.dumps(cena, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16] == CENA_ANTES[n], n
        assert OV.estilo_do_acervo(edl, edl["legendas"].get("modelo", "legenda")) == {}
        # a direção de antes (sem os campos da onda 8) não muda o EDL em nada
        assert D.aplicar_no_edl({"linguagem": "bastidor_vivo", "acervo": {"lut": {"id": "cinema-quente"}}, "blocos": [{"id": "B1"}]}, edl) == []
        assert edl == antes, n
    v9 = json.loads((CASO_REAL / "edl_v9.json").read_text(encoding="utf-8"))
    assert v9["acervo"]["lut"] == {"id": "cinema-quente", "chave": "biblioteca/luts/cinema-quente.cube", "intensidade": 0.35, "de": "linguagem"}
    # campos novos do EDL são opcionais e conferidos
    v9["legendas"]["acervo"] = {"id": "cinetica-lima-treino", "modelo": "legenda_cinetica", "props": {"tamanho": 72}, "de": "familia"}
    v9["trilha"]["batidas"] = [0.5, 1.0, 1.5]
    v9["trilha"]["tempos_fortes"] = [0.5]
    assert validar.erros("edl", v9) == []
    v9["legendas"]["acervo"]["de"] = "chute"
    assert validar.erros("edl", v9)
