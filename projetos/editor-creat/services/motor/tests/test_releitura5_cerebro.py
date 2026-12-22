"""16/12 (releitura, onda 5, frente do cérebro): caixa de ferramentas no prompt, memória contra repetição, júri do ULTRA por
critério e crítico adversarial que vê quadros-chave. Tudo com cérebro falso (nenhuma API paga)."""
import copy
import json
import sqlite3
import types

import pytest

from motor.cerebro import orcamento


# ------------------------------------------------------------------ dublês
class _Cerebro:
    """Cérebro falso: o diretor devolve a direção sintética (com `ajustes` por chamada) e o crítico devolve o que `revisar` mandar."""
    nome = "gemini"

    def __init__(self, ajustes=None, revisar=None):
        self.pedidos, self.sistemas, self.problemas_critico, self.kw_critico = [], [], [], {}
        self.ajustes = ajustes or {}
        self.revisar = revisar

    def dirigir(self, *, sistema, pedido_txt, **_):
        from b_sintetico import direcao
        self.pedidos.append(pedido_txt)
        self.sistemas.append(sistema)
        d = direcao()
        d["conceito"] = f"conceito {len(self.pedidos)}"
        # contrato de 16/12 (onda 4): direção nova ancora os grafismos na palavra (sem isso ela nem resolve de primeira)
        d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "a gente trabalha"}]
        d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
        aj = self.ajustes.get(len(self.pedidos))
        if aj:
            aj(d)
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, problemas, **kw):
        self.problemas_critico = list(problemas)
        self.kw_critico = kw
        d = copy.deepcopy(direcao)
        if self.revisar:
            self.revisar(d)
        return d, orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


class _CerebroComOlhos(_Cerebro):
    ve_imagens = True


def _rodar(pedido, cerebro=None, **kw):
    from b_sintetico import TRILHAS, analise
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = kw.pop("analise", None) or analise()
    cat, txt = catalogo.montar([an], pedido, "p_t")
    c = cerebro or _Cerebro()
    r = dirigir_e_resolver(cerebro=c, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=pedido, analises={an["arquivo"]["id"]: an},
                           trilhas=kw.pop("trilhas", TRILHAS), **kw)
    return c, r, cat, an


# ================================================================== (a) caixa de ferramentas
def test_prompt_do_diretor_traz_a_caixa_de_ferramentas_gerada_do_codigo(dados):
    from motor.etapas import linguagens as LING
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    sistema, _, _ = montar_prompt(Loja(), "", {"texto": "oferta do supermercado", "tipo_video": "anuncio"})
    assert "CAIXA DE FERRAMENTAS" in sistema and "{ferramentas}" not in sistema
    assert all(i in sistema for i in LING.ids())                       # toda linguagem existe no prompt (inteira ou numa linha)
    assert all(c in sistema for c in LING.CAMERAS)
    assert "### oferta_varejo" in sistema                                # a candidata do pedido vai inteira
    assert "Quando NÃO usar" in sistema


def test_caixa_so_promete_modelo_do_kit_que_existe(dados, monkeypatch):
    from motor.etapas import catalogo as CAT
    monkeypatch.setattr(CAT, "_modelos_kit", lambda: {"rotulo", "palavra_tela", "palavra_cores"})
    for resumir in (True, False):
        t = CAT.caixa_de_ferramentas({"texto": "reel"}, resumir=resumir)
        assert "carimbo (" not in t and "- carimbo:" not in t          # o grafismo descrito some (a lista da linguagem é dado dela)
        assert "rotulo (" in t or "- rotulo:" in t


def test_caixa_mede_o_tamanho_e_resume_por_linguagem(dados):
    from motor.etapas import catalogo as CAT
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    inteira = CAT.caixa_de_ferramentas({"texto": "reel"}, resumir=False)
    curta = CAT.caixa_de_ferramentas({"texto": "reel"})
    assert len(inteira) > CAT.CAIXA_MAX >= len(curta)                   # 16/12: inteira ~12,9 mil caracteres; resumida ~3,5 mil
    assert inteira.count("Quando NÃO usar") == 8 and curta.count("Quando NÃO usar") == 1
    sistema, _, _ = montar_prompt(Loja(), "", {"texto": "reel", "tipo_video": "bastidor"})
    assert orcamento.estimar_tokens(sistema) <= 6000                     # o teto do sistema (test_b_memoria) continua valendo


def test_acervo_entra_so_com_a_contagem_na_caixa_resumida(dados):
    from motor.etapas import catalogo as CAT
    acervo = "Trilhas (2):\n- t1: Um\n- t2: Dois\nFiltros de cor (LUT) (12):\n- l1: Quente"
    t = CAT.caixa_de_ferramentas({"texto": "reel"}, acervo_txt=acervo)
    assert "Trilhas (2)" in t and "Filtros de cor (LUT) (12)" in t and "- l1" not in t
    assert "não prometa" in t


def test_recurso_inexistente_vira_problema_por_codigo():
    from motor.etapas import catalogo as CAT
    d = {"linguagem": "neon", "conceito": "abertura em 3D com chroma", "fecho": {"tipo": "vinheta"},
         "legenda_estilo": {"familia": "comic"},
         "blocos": [{"id": "B1", "saida": "teletransporte", "grafismo": "neon", "camera": "drone", "cor": "marte",
                     "falas": [{"id": "F01.1", "camera": "voo"}]}],
         "trilha": {"id": "nao_tem"}}
    ps = CAT.recursos_inexistentes(d, trilhas=[{"id": "t_teste"}])
    txt = " | ".join(ps)
    for nome in ("neon", "3D", "chroma", "vinheta", "comic", "teletransporte", "drone", "marte", "voo", "nao_tem"):
        assert nome in txt, nome
    assert all(p.startswith("recurso inexistente: ") for p in ps)
    ok = {"linguagem": "bastidor_vivo", "conceito": "a fala vira prova", "blocos": [{"id": "B1", "saida": "whip", "camera": "parado"}]}
    assert CAT.recursos_inexistentes(ok, trilhas=[{"id": "t_teste"}]) == []


def test_conceito_com_recurso_inexistente_vai_ao_critico_e_some_quando_ele_reescreve(dados):
    c = _Cerebro(ajustes={1: lambda d: d.update(conceito="abertura em 3D girando o logo")},
                 revisar=lambda d: d.update(conceito="a fala vira prova na tela"))
    _, r, _, _ = _rodar({"texto": "reel"}, cerebro=c)
    assert any(p.startswith("recurso inexistente: o conceito promete 3D") for p in c.problemas_critico)
    assert r["critica"] == "aplicada" and not any("recurso inexistente" in a for a in r["avisos"])


# ================================================================== (b) memória contra repetição
def _edl_base(dados_):
    _, r, _, _ = _rodar({"texto": "reel"})
    return r["edl"]


def test_familias_do_edl_e_janela_de_3_do_cliente_e_5_no_geral():
    from motor.memoria import variedade as MEM
    edl = {"motion": [{"id": "gancho", "modelo": "gancho", "props": {"modo": "quadro0", "troca": {"de": "a"}}, "atras": True},
                      {"id": "fecho", "modelo": "cartao_tipo", "props": {"partes": ["x"]}}],
           "legendas": {"modelo": "legenda_cinetica"}, "trilha": {"chave": "trilhas/70-abas.wav"}, "planos": [{}]}
    assert MEM.familias(edl) == {"gancho": "gancho+quadro0+troca+atras", "fecho": "cartao_tipo+texto",
                                 "legenda": "legenda_cinetica", "trilha": "70-abas"}
    assert MEM.familias({"motion": [], "planos": [{}]})["fecho"] == "nenhum"

    def h(i, cli, g):
        return {"projeto": f"p{i}", "versao": "v1", "cliente": cli, "familias": {"gancho": g, "fecho": None, "legenda": None, "trilha": None}}
    hist = [h(0, "outro", "g0"), h(1, "kal", "g1"), h(2, "outro", "g2"), h(3, "outro", "g3"), h(4, "outro", "g4"),
            h(5, "outro", "g5"), h(6, "kal", "g6"), h(7, "kal", "g7"), h(8, "kal", "g8")]
    pr = MEM.proibidas("kal", hist)
    assert pr["gancho"] == ["g1", "g6", "g7", "g0", "g2"]       # 3 do cliente + os 5 mais novos no geral, teto 5 por campo
    assert "g8" not in pr["gancho"]                              # o 4o do cliente fica fora


def test_teto_por_campo_deixa_saida_e_manter_libera():
    from motor.memoria import variedade as MEM
    hist = [{"projeto": f"p{i}", "versao": "v1", "cliente": "c",
             "familias": {"gancho": None, "fecho": f"f{i}", "legenda": None, "trilha": f"t{i}"}} for i in range(5)]
    pr = MEM.proibidas("c", hist, n_trilhas=3)
    assert pr["fecho"] == ["f0", "f1"]                           # fecho tem poucas formas: no máximo 2 proibidas
    assert pr["trilha"] == ["t0", "t1"]                          # biblioteca de 3: sobra pelo menos uma
    assert "trilha" not in MEM.proibidas("c", hist, manter=["trilha"])


def test_pede_igual_ao_anterior_libera():
    from motor.memoria import variedade as MEM
    assert MEM.pede_igual("faz igual ao anterior, só troca o produto")
    assert MEM.pede_igual("mesmo padrão do último vídeo")
    assert not MEM.pede_igual("reel do evento, bem dinâmico")


def test_memoria_recusa_familia_repetida_e_devolve_ao_critico_com_as_proibidas(dados):
    from motor.etapas.qa import variedade as QAV
    from motor.memoria import variedade as MEM
    edl0 = _edl_base(dados)
    hist = [{"projeto": "p_outro", "versao": "v3", "cliente": QAV.cliente_do_edl(edl0), "entregue": True,
             "familias": MEM.familias(edl0)}]
    c, r, _, _ = _rodar({"texto": "reel"}, historico=hist)
    assert "MEMÓRIA CONTRA REPETIÇÃO" in c.pedidos[0]
    mem = [p for p in c.problemas_critico if p.startswith("memória: ")]
    assert mem and any("gancho" in p for p in mem) and all("proibidas:" in p for p in mem)
    # o crítico falso não variou: o filme segue (sem laço sem saída) e a repetição fica como aviso
    assert r["edl"] is not None and any(a.startswith("memória: ") for a in r["avisos"])
    assert r["memoria"].get("gancho")


def test_pedido_igual_ao_anterior_nao_recusa(dados):
    from motor.etapas.qa import variedade as QAV
    from motor.memoria import variedade as MEM
    edl0 = _edl_base(dados)
    hist = [{"projeto": "p_outro", "versao": "v3", "cliente": QAV.cliente_do_edl(edl0), "familias": MEM.familias(edl0)}]
    c, r, _, _ = _rodar({"texto": "reel igual ao anterior"}, historico=hist)
    assert not any(p.startswith("memória: ") for p in c.problemas_critico)
    assert "MEMÓRIA CONTRA REPETIÇÃO" not in c.pedidos[0] and r["memoria"] == {}


def test_critico_que_varia_a_forma_tira_a_recusa(dados):
    from motor.etapas.qa import variedade as QAV
    from motor.memoria import variedade as MEM
    edl0 = _edl_base(dados)
    hist = [{"projeto": "p_outro", "versao": "v3", "cliente": QAV.cliente_do_edl(edl0), "familias": MEM.familias(edl0)}]

    def variar(d):                                              # outra forma de gancho (sem a troca de palavra) e de fecho
        d["gancho"].pop("troca", None)
        d["gancho"]["atras_da_pessoa"] = True
        d["fecho"]["tipo"] = "texto"
        d["linguagem"] = "comunicado_claro"
    c, r, _, _ = _rodar({"texto": "reel"}, cerebro=_Cerebro(revisar=variar), historico=hist)
    assert any(p.startswith("memória: ") for p in c.problemas_critico)
    assert r["critica"] == "aplicada"
    assert not any(a.startswith(("memória: o filme repete a família de gancho", "memória: o filme repete a família de fecho")) for a in r["avisos"])


def test_carregar_le_edl_e_direcao_guardados_de_outros_projetos():
    from motor.memoria import variedade as MEM
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("CREATE TABLE projetos (id TEXT, criado TEXT, atualizado TEXT); CREATE TABLE versoes (id TEXT, projeto TEXT, estado TEXT);"
                      "INSERT INTO projetos VALUES ('p_atual','2026-12-16','2026-12-16'),('p_a','2026-12-10','2026-12-15'),('p_b','2026-12-01','2026-12-02');"
                      "INSERT INTO versoes VALUES ('v1','p_a','entregue'),('v2','p_a','montando'),('v1','p_b','montando');")
    edl = {"motion": [{"id": "gancho", "modelo": "gancho", "props": {}}], "legendas": {"modelo": "legenda"}, "trilha": {"chave": "x/t1.wav"},
           "planos": [{}], "origem": {"marca": {"slug": "kal"}}}
    guard = {"saidas/p_a/v1/edl.json": edl, "projetos/p_a/direcao_1.json": {"conceito": "c"}, "saidas/p_b/v1/edl.json": edl}

    class Arm:
        def ler_json(self, k):
            if k not in guard:
                raise FileNotFoundError(k)
            return guard[k]
    h = MEM.carregar(Arm(), con, "p_atual")
    assert [(x["projeto"], x["versao"], x["entregue"]) for x in h] == [("p_a", "v1", True), ("p_b", "v1", False)]
    assert h[0]["cliente"] == "kal" and h[0]["familias"]["trilha"] == "t1" and h[0]["direcao"] == {"conceito": "c"}
    assert MEM.carregar(Arm(), None, "p_atual") == []           # sem banco: sem memória, nunca quebra


def test_exemplos_por_semelhanca_e_diversidade_guardam_a_ideia_nao_a_receita():
    from motor.memoria import variedade as MEM
    casos = [{"id": "a", "tipo_video": "anuncio", "pedido": "oferta do supermercado carne", "conceito": "o preço bate na batida",
              "gancho": "CARNE HOJE", "estrutura": "gancho (whip) -> prova (impacto)"},
             {"id": "b", "tipo_video": "anuncio", "pedido": "oferta do supermercado frango", "conceito": "o preço bate na batida",
              "gancho": "FRANGO HOJE", "estrutura": "gancho (whip) -> prova (impacto)"},
             {"id": "c", "tipo_video": "anuncio", "pedido": "oferta do supermercado bebidas", "conceito": "a geladeira abre e revela a lista",
              "gancho": "GELOU", "estrutura": "gancho (flash)"}]
    esc = MEM.escolher_exemplos(casos, {"texto": "oferta do supermercado", "tipo_video": "anuncio"}, n=2)
    assert {e["id"] for e in esc} in ({"a", "c"}, {"b", "c"})   # os dois com a mesma ideia não entram juntos
    t = MEM.exemplos_para_prompt(casos, {"texto": "oferta do supermercado"})
    assert "ideia:" in t and "estrutura" not in t and "whip" not in t and "impacto" not in t


def test_prompt_do_diretor_nao_leva_mais_a_receita_de_transicoes_dos_casos(dados, monkeypatch):
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    loja = Loja()
    monkeypatch.setattr(loja, "casos", lambda tipo=None, n=2: [{"id": "x", "tipo_video": "evento", "pedido": "reel do evento",
                                                                "conceito": "a fala vira prova", "estrutura": "gancho (aba71) -> prova (whip)",
                                                                "nota_dono": "aprovado"}])
    sistema, _, _ = montar_prompt(loja, "", {"texto": "reel do evento"})
    assert "a fala vira prova" in sistema and "gancho (aba71) -> prova (whip)" not in sistema


# ================================================================== (c) júri do ULTRA
def test_notas_do_juri_por_criterio():
    from motor.etapas.direcao import CRITERIOS, notas_do_juri
    edl = {"duracao": 20.0, "planos": [{"t0": 0}, {"t0": 3}, {"t0": 6}, {"t0": 9}], "motion": [{"id": "fecho", "de": 18.0}], "fx": []}
    curto = notas_do_juri({"gancho": {"texto_tela": ["NÃO É SÓ", "FILMAR."], "troca": {"risca": "FILMAR"}}}, edl, [])
    longo = notas_do_juri({"gancho": {"texto_tela": ["ESSE É O VÍDEO QUE VAI MUDAR TUDO O QUE VOCÊ PENSA SOBRE A LOJA"]}}, edl, [])
    assert set(CRITERIOS) <= set(curto) and curto["gancho"] == 10 and longo["gancho"] < 5
    assert curto["retencao"] < 10                                # 9 s -> 18 s sem novidade
    ar = notas_do_juri({}, {**edl, "planos": [{"t0": t} for t in range(0, 18, 3)]}, [])
    assert ar["retencao"] == 10
    ped = {"cliente": "Super Kal", "obrigatorio": ["picanha"], "duracao_alvo": 20}
    sem = notas_do_juri({"gancho": {"texto_tela": ["HOJE"]}}, edl, [], pedido=ped)
    com = notas_do_juri({"gancho": {"texto_tela": ["PICANHA HOJE"]}, "fecho": {"arroba": "@creat.mtt"}}, edl, [], pedido=ped)
    assert com["aderencia"] > sem["aderencia"] and com["verdade"] < sem["verdade"]      # creat.MTT dentro da peça do cliente
    assert notas_do_juri({}, edl, ["de/ate não aparece"])["verdade"] < notas_do_juri({}, edl, [])["verdade"]


def test_ultra_escolhe_pelo_juri_e_nao_pelo_menor_numero_de_avisos(dados):
    # o diretor 1 (o de sempre ganhava o empate) traz um gancho de 13 palavras; os outros, o gancho curto com troca
    longo = lambda d: d["gancho"].update(texto_tela=["ESSE É O VÍDEO", "QUE VAI MUDAR", "TUDO O QUE", "VOCÊ PENSA HOJE"])  # noqa: E731
    c = _Cerebro(ajustes={1: longo})
    _, r, _, _ = _rodar({"texto": "reel", "modo": "ultra"}, cerebro=c)
    assert len(c.pedidos) == 3
    esc = next(j for j in r["juri"] if j["escolhido"])
    assert esc["diretor"] != 1 and r["direcao"]["conceito"] != "conceito 1"
    assert all(set(j["notas"]) >= {"gancho", "retencao", "aderencia", "novidade", "verdade", "total"} for j in r["juri"])
    assert esc["notas"]["total"] == max(j["notas"]["total"] for j in r["juri"] if j["resolveu"])


def test_juiz_do_cerebro_entra_na_nota_quando_existe(dados):
    class _ComJuiz(_Cerebro):
        def julgar(self, *, candidatos, criterios, **_):
            self.julgados = candidatos
            return [{k: (10 if c["i"] == 2 else 0) for k in criterios} for c in candidatos], orcamento.uso("gemini-4-carbon", entrada=10, saida=10, cerebro="gemini")
    c = _ComJuiz()
    _, r, _, _ = _rodar({"texto": "reel", "modo": "ultra"}, cerebro=c)
    esc = next(j for j in r["juri"] if j["escolhido"])
    assert esc["diretor"] == 3 and esc["por"] == "código e juiz"
    assert any(u.get("chamada") == "juri" for u in r["usos"]) and len(c.julgados) == 3


def test_modo_normal_tambem_devolve_a_nota(dados):
    _, r, _, _ = _rodar({"texto": "reel"})
    assert len(r["juri"]) == 1 and r["juri"][0]["escolhido"] and "total" in r["juri"][0]["notas"]


# ================================================================== (d) crítico que vê quadros-chave
def _analise_com_quadros():
    from b_sintetico import analise
    an = analise()
    an["derivados"]["quadros_chave"] = [{"t": float(t), "chave": f"derivados/p_t/q{t:03d}.jpg"} for t in range(0, 14, 1)]
    return an


def test_critico_com_olhos_recebe_de_3_a_6_quadros_chave(dados):
    an = _analise_com_quadros()
    lidos = []

    def ler(chave):
        lidos.append(chave)
        return b"\xff\xd8\xff\xd9" + chave.encode()
    c = _CerebroComOlhos()
    _, r, _, _ = _rodar({"texto": "reel"}, cerebro=c, analise=an, ler_quadro=ler)
    imgs = c.kw_critico.get("imagens") or []
    assert 3 <= len(imgs) <= 6 and len({i["dados"] for i in imgs}) == len(imgs)
    assert imgs[0]["papel"] == "gancho" and all(i["mime"] == "image/jpeg" for i in imgs)


def test_critico_sem_olhos_nao_recebe_imagens(dados):
    c = _Cerebro()
    _rodar({"texto": "reel"}, cerebro=c, analise=_analise_com_quadros(), ler_quadro=lambda k: b"x")
    assert "imagens" not in c.kw_critico


def test_quadros_chave_escolhe_gancho_auge_meio_e_fim():
    from motor.etapas import catalogo as CAT
    cat = {"clipes": [{"id": "C01", "arquivo": "a1"}]}
    an = {"a1": {"derivados": {"quadros_chave": [{"t": float(t), "chave": f"q{t}"} for t in range(0, 40)]}}}
    planos = [{"id": f"P{i}", "bloco": "B2" if i == 4 else "B1", "t0": i * 3.0, "t1": i * 3.0 + 3, "fonte": "C01", "s0": i * 3.0} for i in range(10)]
    qs = CAT.quadros_chave({"planos": planos, "trilha": {"drop_em": "B2"}}, cat, an)
    papeis = [q["papel"] for q in qs]
    assert 3 <= len(qs) <= 6 and papeis[0] == "gancho" and "auge" in papeis and papeis[-1] == "fim"
    assert CAT.quadros_chave({"planos": planos}, cat, {}) == []


def test_anthropic_poe_as_imagens_no_pedido_do_critico(monkeypatch):
    from motor.cerebro import anthropic_api as A
    c = A.CerebroAnthropic.__new__(A.CerebroAnthropic)
    c.cfg = types.SimpleNamespace(esforco_critico="medium", modelo_critico="", modelo_direcao="m", esforco_correcao="low")
    corpos = []
    monkeypatch.setattr(A.CerebroAnthropic, "_sem_gramatica", False)
    monkeypatch.setattr(c, "_chamar", lambda mod, esf, corpo, esq, mx: (corpos.append(corpo) or ("{}", {})))
    c.criticar(sistema="s", catalogo_txt="cat", direcao={}, pedido_txt="p", esquema={"type": "object"},
               imagens=[{"mime": "image/jpeg", "dados": b"\xff\xd8", "papel": "gancho", "t_filme": 0.0}])
    blocos = corpos[0]["messages"][0]["content"]
    img = [b for b in blocos if b.get("type") == "image"]
    assert len(img) == 1 and img[0]["source"]["media_type"] == "image/jpeg" and img[0]["source"]["data"] == "/9g="
    assert A.CerebroAnthropic.ve_imagens


def test_gemini_poe_as_imagens_no_pedido_do_critico(monkeypatch):
    from motor.cerebro import gemini_vertex as G
    c = G.CerebroGemini.__new__(G.CerebroGemini)
    caudas = []
    monkeypatch.setattr(G.CerebroGemini, "_direcao", lambda self, s, cat, cauda, esq, prazo_s=None, tempo_s=None: (caudas.append(cauda) or ({}, {})))
    c.criticar(sistema="s", catalogo_txt="cat", direcao={}, pedido_txt="p", esquema={"type": "object"},
               imagens=[{"mime": "image/png", "dados": b"\x89P", "papel": "auge", "t_filme": 4.0}])
    partes = [x for x in caudas[0] if isinstance(x, dict)]
    assert partes == [{"inlineData": {"mimeType": "image/png", "data": "iVA="}}] and G.CerebroGemini.ve_imagens


# ================================================================== compatibilidade (direção guardada re-resolve como foi entregue)
def test_direcao_nova_sai_com_a_linguagem_gravada(dados):
    _, r, _, _ = _rodar({"texto": "reel"})
    assert r["direcao"]["linguagem"] == "bastidor_vivo"
    assert (r["edl"].get("origem") or {}).get("linguagem", {}).get("id") == "bastidor_vivo"


def test_correcao_de_filme_antigo_sem_linguagem_continua_no_contrato_dele(dados):
    from b_sintetico import direcao
    ant = direcao()                                              # guardada antes de 16/12: sem `linguagem`
    _, r, _, _ = _rodar({"texto": "reel"}, correcao={"corrigir_qa": {"checagens": []}, "versao_anterior": "v1", "direcao_anterior": ant})
    assert "linguagem" not in r["direcao"]
    assert "linguagem" not in (r["edl"].get("origem") or {})


def test_dirigir_sem_memoria_nem_quadros_continua_como_antes(dados):
    c, r, _, _ = _rodar({"texto": "reel"})
    assert r["memoria"] == {} and "MEMÓRIA" not in c.pedidos[0] and "imagens" not in c.kw_critico
    assert r["edl"] is not None


# ================================================================== fechamento da onda 5 (16/12): achados do revisor
def _hist_do(edl):
    from motor.etapas.qa import variedade as QAV
    from motor.memoria import variedade as MEM
    return [{"projeto": "p_t", "versao": "v1", "cliente": QAV.cliente_do_edl(edl), "entregue": True, "familias": MEM.familias(edl)}]


def test_ajuste_pontual_nao_passa_pela_memoria_contra_repeticao(dados):
    """O filme entregue é o último da memória: no ajuste «troca a palavra», a memória mandava trocar gancho, fecho e legenda."""
    _, r0, _, _ = _rodar({"texto": "reel"})
    corr = {"reprovacao": "troca a palavra ABA por ABAS no texto", "versao_anterior": "v1", "direcao_anterior": r0["direcao"]}
    c, r, _, _ = _rodar({"texto": "reel"}, historico=_hist_do(r0["edl"]), correcao=corr)
    assert "MEMÓRIA CONTRA REPETIÇÃO" not in c.pedidos[0]
    assert not any(p.startswith("memória: ") for p in c.problemas_critico) and not any(a.startswith("memória: ") for a in r["avisos"])
    assert r["memoria"] == {}
    # recriação pedida pelo dono é filme novo: volta a variar
    rec = {"reprovacao": "refaz do zero, tudo diferente", "versao_anterior": "v1", "direcao_anterior": r0["direcao"]}
    c2, _r2, _, _ = _rodar({"texto": "reel"}, historico=_hist_do(r0["edl"]), correcao=rec)
    assert "MEMÓRIA CONTRA REPETIÇÃO" in c2.pedidos[0]


def test_correcao_herda_a_linguagem_do_filme_entregue(dados):
    _, r0, _, _ = _rodar({"texto": "reel"}, cerebro=_Cerebro(ajustes={1: lambda d: d.update(linguagem="oferta_varejo")}))
    assert r0["direcao"]["linguagem"] == "oferta_varejo"
    corr = {"reprovacao": "troca a palavra ABA por ABAS no texto", "versao_anterior": "v1", "direcao_anterior": r0["direcao"]}
    _, r, _, _ = _rodar({"texto": "reel"}, correcao=corr)                 # o diretor falso devolve sem `linguagem`
    assert r["direcao"]["linguagem"] == "oferta_varejo"                    # antes: bastidor_vivo (a padrão do modelo)


def test_quadro_do_auge_vem_do_drop_da_direcao(dados):
    from motor.etapas.direcao import imagens_do_critico
    an = _analise_com_quadros()
    c = _CerebroComOlhos()
    _, r, cat, _ = _rodar({"texto": "reel"}, cerebro=c, analise=an, ler_quadro=lambda k: b"\xff\xd8" + k.encode())
    drop = (r["direcao"].get("trilha") or {}).get("drop_em")
    assert drop and "drop_em" not in (r["edl"].get("trilha") or {})      # o EDL não guarda o drop
    assert any(p.get("bloco") == drop for p in r["edl"]["planos"])
    imgs = imagens_do_critico(r["edl"], cat, {an["arquivo"]["id"]: an}, lambda k: b"x" + k.encode(), r["direcao"])
    assert "auge" in [i["papel"] for i in imgs]
    assert "auge" in [i["papel"] for i in c.kw_critico.get("imagens") or []]


def test_sistema_do_diretor_tem_teto_em_tempo_de_execucao(dados, monkeypatch):
    from motor.etapas import direcao as D
    from motor.memoria.loja import Loja
    acervo = "\n".join([f"Trilhas (40):"] + [f"- t{i}: Trilha {i} [festa, energia] (bpm 120; clima alegre)" for i in range(8)]
                       + ["Filtros de cor (LUT) (12):", "Texturas (10):", "Estilos de legenda (9):", "B-roll (0): nenhum"])
    lj = Loja()
    base_regras = lj.regras_para_prompt
    for n in (3, 12):
        extra = "\n".join(f"- regra do dono {i}: " + "não faça isso de jeito nenhum " * 4 for i in range(n))
        monkeypatch.setattr(lj, "regras_para_prompt", lambda t, extra=extra: base_regras(t) + "\n" + extra)
        for ped in ({"texto": "reel", "tipo_video": "bastidor"}, {"texto": "oferta do mercado", "tipo_video": "anuncio"}):
            sistema, _, _ = D.montar_prompt(lj, "", ped, acervo_txt=acervo)
            assert extra in sistema                                       # a regra do dono nunca é cortada
            if n == 3:
                assert orcamento.estimar_tokens(sistema) <= 6000          # acervo de produção + 3 regras novas: cabe
            else:
                assert "cortados para caber" in sistema                   # passou: os cortes rodaram (caixa mínima e casos)


def test_juri_verdade_sem_falso_positivo_e_com_dona_pelo_pedido():
    from motor.etapas.direcao import notas_do_juri
    d = {"gancho": {"texto_tela": ["OFERTA"]}, "fecho": {"cta": "Siga", "arroba": "@supermercado.creative"}, "blocos": []}
    assert notas_do_juri(d, None, [], pedido={"cliente": "Super Kal"})["verdade"] == 10.0     # «creative» não é a casa
    d2 = {"gancho": {"texto_tela": ["OFERTA"]}, "fecho": {"cta": "SEGUE A creat.MTT"}, "blocos": []}
    assert notas_do_juri(d2, None, [], pedido={"texto": "Reel do Super Kal com as ofertas"})["verdade"] < 10.0
