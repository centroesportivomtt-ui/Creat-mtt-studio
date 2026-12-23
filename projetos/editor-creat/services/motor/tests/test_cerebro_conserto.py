"""27/11 (item A3 do plano de velocidade): direção mais curta sem perder qualidade.
Contrato com os limites no modo texto, conserto local antes de chamar o modelo, remendo curto para texto longo,
esforços separados (direção, correção, crítico) e medição de cada chamada no uso. Tudo sem rede: o modelo é falso."""
import copy
import json
import types

import pytest

pytest.importorskip("anthropic")
pytest.importorskip("jsonschema")
import validar

from motor import config
from motor.cerebro import anthropic_api as A
from motor.cerebro import conserto
from motor.cerebro import gemini_vertex as G
from motor.etapas import passos

ESQ = validar.esquema("direcao")
CORPO = {"messages": [{"role": "user", "content": [{"type": "text", "text": "pedido"}]}]}
CATALOGO = "C01 a006 \"IMG\" 32.7s\n M01.2 1.5-2.7 fala n3\n F01.1 0-3 vozA «o pessoal daqui»\n"


def _direcao():
    with open(config.SCHEMAS / "exemplos" / "direcao.json", encoding="utf-8") as f:
        d = json.load(f)
    assert not validar.erros("direcao", d)
    return d


def _cerebro(**esforcos):
    import anthropic
    c = A.CerebroAnthropic.__new__(A.CerebroAnthropic)
    c._anthropic = anthropic
    c.cfg = types.SimpleNamespace(modelo_direcao="claude-opus-5-5", modelo_leve="claude-haiku-5-5",
                                  esforco_direcao=esforcos.get("direcao", "high"), esforco_correcao=esforcos.get("correcao", "low"),
                                  esforco_critico=esforcos.get("critico", "medium"))
    c._sem_gramatica = True              # na instância: não mexe no estado da classe
    return c


class Falso:
    """Modelo falso: devolve as respostas em ordem e guarda (esforço, max_tokens, com_contrato, último texto do pedido)."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.pedidos = []

    def __call__(self, cer, modelo, esforco, corpo, esquema, max_tokens, *, estrito):
        ultimo = corpo["messages"][-1]["content"][-1]["text"]
        self.pedidos.append({"esforco": esforco, "max_tokens": max_tokens, "contrato": esquema is not None, "texto": ultimo,
                             "corpo": corpo})
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r, {"modelo": modelo, "custo_usd": 0.01, "entrada": 100, "entrada_cache": 50, "cache_escrito": 7, "saida": 300,
                   "esforco": esforco, "s": 2.5}


def _ligar(monkeypatch, falso):
    monkeypatch.setattr(A.CerebroAnthropic, "_chamar_uma", lambda self, *a, **k: falso(self, *a, **k))


def _uso0():
    return {"modelo": "claude-opus-5-5", "custo_usd": 0.5, "entrada": 1000, "entrada_cache": 400, "cache_escrito": 900,
            "saida": 9000, "esforco": "high", "s": 70.0}


# ---------------------------------------------------------------- contrato
def test_contrato_texto_vai_com_os_limites():
    c = A.contrato_texto(ESQ)
    assert '"maxLength":40' in c and '"pattern"' in c and '"maxItems":14' in c and '"maximum":8' in c
    assert '"description"' not in c and '"$schema"' not in c and '"title"' not in c and '"default"' not in c
    # e o caminho estrito continua sem eles (a API não aceita)
    estrito = json.dumps(A.esquema_para_api(copy.deepcopy(ESQ)))
    assert '"maxLength"' not in estrito and '"pattern"' not in estrito


def test_contrato_texto_nao_apaga_campo_chamado_description():
    esq = {"type": "object", "properties": {"description": {"type": "string", "maxLength": 5, "description": "x"}}}
    assert json.loads(A.contrato_texto(esq)) == {"type": "object", "properties": {"description": {"type": "string", "maxLength": 5}}}


def test_frase_de_limites_bate_com_o_schema():
    """A frase em linguagem natural não pode divergir do contrato de verdade."""
    p = ESQ["properties"]
    b = p["blocos"]["items"]["properties"]
    f = b["falas"]["items"]["properties"]
    L = A.LIMITES_DIRECAO
    assert b["texto_tela"]["items"]["maxLength"] == 40 and p["fecho"]["properties"]["cta"]["maxLength"] == 40 and "40 caracteres" in L
    assert f["de"]["maxLength"] == 60 and f["ate"]["maxLength"] == 60 and "60 caracteres" in L
    assert p["blocos"]["maxItems"] == 14 and "14 blocos" in L
    assert b["texto_tela"]["maxItems"] == 4 and "4 textos de tela" in L
    assert b["chips"]["maxItems"] == 3 and b["sons"]["maxItems"] == 3 and "3 chips e 3 sons" in L
    cob = b["cobertura"]["items"]["properties"]["dur"]
    assert (cob["minimum"], cob["maximum"]) == (0.3, 8) and "entre 0.3 e 8" in L


def test_modo_texto_manda_o_contrato_com_limites(monkeypatch):
    """O pedido em modo texto leva o contrato com maxLength e pattern (montado em _chamar_uma)."""
    c = _cerebro()
    enviados = []

    class St:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            u = types.SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0)
            return types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="{}")], usage=u,
                                         model="claude-opus-5-5")

    def stream(**kw):
        enviados.append(kw)
        return St()

    c.cli = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream)))
    texto, uso = c._chamar_uma("claude-opus-5-5", "high", copy.deepcopy(CORPO), ESQ, 32000, estrito=False)
    ult = enviados[0]["messages"][-1]["content"][-1]["text"]
    assert '"maxLength":40' in ult and '"pattern"' in ult and "format" not in enviados[0]["output_config"]
    assert texto == "{}" and isinstance(uso["s"], float)


# ---------------------------------------------------------------- conserto local
def test_conserto_local_seguro_sem_chamada(monkeypatch):
    d = _direcao()
    d["blocos"][0]["id"] = "b1"                          # id minúsculo de bloco
    d["blocos"][1]["cobertura"][0]["m"] = "m01.2"        # momento minúsculo que existe no catálogo
    d["blocos"][1]["cobertura"][0]["dur"] = 9.5          # acima do máximo 8
    d["blocos"][0]["funcao"] = "Gancho"                  # enum com maiúscula
    d["blocos"][0]["intensidade"] = 7                    # acima de 5
    d["fecho"]["sobrando"] = "x"                         # chave extra
    f = Falso([])
    _ligar(monkeypatch, f)
    obj, uso = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0(), catalogo_txt=CATALOGO)
    assert f.pedidos == [] and uso["correcoes"] == 0 and not validar.erros("direcao", obj)
    assert obj["blocos"][0]["id"] == "B1" and obj["blocos"][1]["cobertura"][0]["m"] == "M01.2"
    assert obj["blocos"][1]["cobertura"][0]["dur"] == 8 and obj["blocos"][0]["funcao"] == "gancho" and obj["blocos"][0]["intensidade"] == 5
    assert "sobrando" not in obj["fecho"]
    assert [x["caminho"] for x in uso["detalhe"]] == ["principal", "local"] and len(uso["detalhe"][1]["consertos"]) == 6


def test_conserto_local_nao_inventa_id_nem_corta_texto(monkeypatch):
    """O outro sentido: id que não existe no catálogo, dígito faltando e texto longo continuam indo ao modelo."""
    d = _direcao()
    d["blocos"][1]["cobertura"][0]["m"] = "m09.9"        # maiúsculo casa o pattern, mas não existe no catálogo
    d["blocos"][0]["falas"][0]["id"] = "f1.1"            # F1.1 não casa ^F[0-9]{2,3}: completar dígito seria chutar outra fala
    feitos = conserto.consertar_local(d, ESQ, conserto.ids_conhecidos(CATALOGO, d))
    assert feitos == [] and d["blocos"][1]["cobertura"][0]["m"] == "m09.9" and d["blocos"][0]["falas"][0]["id"] == "f1.1"
    d2 = _direcao()
    d2["fecho"]["cta"] = "X" * 45
    assert conserto.consertar_local(d2, ESQ, None) == [] and d2["fecho"]["cta"] == "X" * 45


# ---------------------------------------------------------------- remendo curto
def test_texto_tela_longo_resolvido_com_um_remendo(monkeypatch):
    d = _direcao()
    d["gancho"]["texto_tela"][0] = "NÃO É SÓ FILMAR, É CONTAR A HISTÓRIA TODA"   # 41+ caracteres
    assert len(d["gancho"]["texto_tela"][0]) > 40
    f = Falso([json.dumps({"/gancho/texto_tela/0": "NÃO É SÓ FILMAR"})])
    _ligar(monkeypatch, f)
    obj, uso = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0(), catalogo_txt=CATALOGO)
    assert len(f.pedidos) == 1 and uso["correcoes"] == 1
    p = f.pedidos[0]
    assert p["esforco"] == "medium" and p["max_tokens"] == 4000 and not p["contrato"]   # texto de tela: medium, curto, sem contrato
    assert "/gancho/texto_tela/0" in p["texto"]
    assert obj["gancho"]["texto_tela"][0] == "NÃO É SÓ FILMAR" and not validar.erros("direcao", obj)
    obj.pop("gancho"), d.pop("gancho")
    assert obj == d                                          # o resto da direção fica intacto
    # o prefixo em cache (sistema + catálogo) continua o mesmo: o remendo só acrescenta no fim
    assert p["corpo"]["messages"][0] == CORPO["messages"][0]
    assert uso["detalhe"][-1]["caminho"] == "remendo" and uso["detalhe"][-1]["erros_depois"] == []


def test_remendo_de_riscos_vai_no_esforco_de_correcao(monkeypatch):
    d = _direcao()
    d["riscos"][0] = "r" * 230
    f = Falso([json.dumps({"/riscos/0": "conferir a palavra creat"})])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0(), esforco_correcao="low")
    assert f.pedidos[0]["esforco"] == "low" and obj["riscos"][0] == "conferir a palavra creat"


def test_remendo_ignora_caminho_que_nao_foi_pedido(monkeypatch):
    d = _direcao()
    d["fecho"]["cta"] = "MANDA NO DIRECT AGORA MESMO QUE A GENTE VAI"
    f = Falso([json.dumps({"/fecho/cta": "MANDA NO DIRECT.", "/conceito": "outro conceito"})])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert obj["fecho"]["cta"] == "MANDA NO DIRECT." and obj["conceito"] == d["conceito"]


def test_remendo_que_falha_cai_no_conserto_completo_em_medium(monkeypatch):
    d = _direcao()
    d["fecho"]["cta"] = "C" * 50
    bom = _direcao()
    f = Falso(["isto não é json", json.dumps(bom)])
    _ligar(monkeypatch, f)
    obj, uso = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert [p["esforco"] for p in f.pedidos] == ["medium", "medium"] and f.pedidos[1]["contrato"]
    assert f.pedidos[1]["max_tokens"] == 64000 and obj == bom and uso["correcoes"] == 2
    assert [x["caminho"] for x in uso["detalhe"]] == ["principal", "remendo", "completo"]


def test_remendo_que_estoura_max_tokens_nao_derruba_a_direcao(monkeypatch):
    d = _direcao()
    d["fecho"]["cta"] = "C" * 50
    estouro = A._Estourou("a direção estourou max_tokens", {"custo_usd": 0.02, "entrada": 10, "saida": 4000, "s": 30.0})
    f = Falso([estouro, json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    obj, uso = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert not validar.erros("direcao", obj) and uso["correcoes"] == 2
    assert abs(uso["custo_usd"] - (0.5 + 0.02 + 0.01)) < 1e-9      # o remendo cortado foi pago e entra na conta


# ---------------------------------------------------------------- conserto completo
def test_required_faltando_cai_no_conserto_completo_em_medium(monkeypatch):
    d = _direcao()
    del d["fecho"]
    f = Falso([json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert len(f.pedidos) == 1 and f.pedidos[0]["esforco"] == "medium" and f.pedidos[0]["contrato"]
    assert "fecho" in f.pedidos[0]["texto"] and not validar.erros("direcao", obj)


def test_ultima_tentativa_usa_o_esforco_da_direcao(monkeypatch):
    """Se a correção leve não resolve, a última vai no esforço da direção (não perde a direção já paga)."""
    d = _direcao()
    del d["fecho"]
    f = Falso([json.dumps(d), json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("claude-opus-5-5", "max", CORPO, ESQ, json.dumps(d), _uso0())
    assert [p["esforco"] for p in f.pedidos] == ["medium", "max"] and [p["max_tokens"] for p in f.pedidos] == [64000, 64000]
    assert not validar.erros("direcao", obj)


def test_correcao_nunca_passa_do_esforco_da_chamada(monkeypatch):
    """Crítico em low (se o dono quiser): a correção do meio não sobe para medium."""
    d = _direcao()
    del d["fecho"]
    f = Falso([json.dumps(d), json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    _cerebro()._conserta("claude-opus-5-5", "low", CORPO, ESQ, json.dumps(d), _uso0())
    assert [p["esforco"] for p in f.pedidos] == ["low", "low"]


def test_uma_tentativa_sem_remendo_como_antes(monkeypatch):
    """olho_ia chama com tentativas=1: sem remendo, uma correção completa no esforço dele (comportamento de antes)."""
    esq = {"type": "object", "required": ["t"], "properties": {"t": {"type": "string", "maxLength": 3}}}
    f = Falso(['{"t": "ok"}'])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("m", "medium", CORPO, esq, '{"t": "longo"}', {"custo_usd": 0.1, "saida": 5}, tentativas=1)
    assert obj == {"t": "ok"} and len(f.pedidos) == 1 and f.pedidos[0]["esforco"] == "medium" and f.pedidos[0]["contrato"]


def test_uso_final_soma_cache_e_guarda_detalhe(monkeypatch):
    d = _direcao()
    del d["fecho"]
    f = Falso([json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    _, uso = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert uso["entrada_cache"] == 450 and uso["cache_escrito"] == 907 and uso["entrada"] == 1100 and uso["saida"] == 9300
    assert uso["s"] == 72.5 and uso["esforco"] == "high"
    princ, comp = uso["detalhe"]
    assert princ["caminho"] == "principal" and princ["saida"] == 9000 and princ["s"] == 70.0 and princ["erros"]
    assert comp["caminho"] == "completo" and comp["esforco"] == "medium" and comp["saida"] == 300 and comp["erros_depois"] == []
    assert princ["cache_lido"] == 400 and comp["cache_lido"] == 50
    json.dumps(uso)                                     # vai para o uso_<n>.json


# ---------------------------------------------------------------- dirigir / criticar e esforços
def _resposta_valida(monkeypatch):
    f = Falso([json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    return f


@pytest.mark.parametrize("esf,teto", [("low", 32000), ("high", 64000), ("xhigh", 64000), ("max", 64000)])
def test_dirigir_no_esforco_configurado_com_teto_certo(monkeypatch, esf, teto):
    f = _resposta_valida(monkeypatch)
    c = _cerebro(direcao=esf)
    obj, uso = c.dirigir(sistema="s", catalogo_txt=CATALOGO, pedido_txt="p", esquema=ESQ)
    assert f.pedidos[0]["esforco"] == esf and f.pedidos[0]["max_tokens"] == teto
    assert any(A.LIMITES_DIRECAO == b.get("text") for b in f.pedidos[0]["corpo"]["messages"][0]["content"])
    assert uso["correcoes"] == 0 and not validar.erros("direcao", obj)


def test_criticar_usa_o_esforco_do_critico(monkeypatch):
    f = _resposta_valida(monkeypatch)
    c = _cerebro(critico="high")
    c.criticar(sistema="s", catalogo_txt=CATALOGO, direcao=_direcao(), pedido_txt="p", esquema=ESQ)
    assert f.pedidos[0]["esforco"] == "high"
    f2 = _resposta_valida(monkeypatch)
    _cerebro().criticar(sistema="s", catalogo_txt=CATALOGO, direcao=_direcao(), pedido_txt="p", esquema=ESQ)
    assert f2.pedidos[0]["esforco"] == "medium"          # padrão de hoje


def test_estouro_na_chamada_principal_continua_derrubando(monkeypatch):
    """21/12: tenta mais uma vez pensando menos; estourando de novo, cai, com o gasto das duas no erro (para o livro)."""
    u = {"custo_usd": 0.8, "saida": 64000}
    f = Falso([A._Estourou("a direção estourou max_tokens", dict(u)), A._Estourou("a direção estourou max_tokens", dict(u))])
    _ligar(monkeypatch, f)
    with pytest.raises(RuntimeError, match="max_tokens") as e:
        _cerebro().dirigir(sistema="s", catalogo_txt=CATALOGO, pedido_txt="p", esquema=ESQ)
    assert e.value.uso_pago["custo_usd"] == 1.6 and e.value.uso_pago["saida"] == 128000


def test_estouro_refaz_no_mesmo_cerebro_e_soma_o_gasto(monkeypatch):
    f = Falso([A._Estourou("a direção estourou max_tokens", {"custo_usd": 0.8, "saida": 64000}), json.dumps(_direcao())])
    _ligar(monkeypatch, f)
    obj, uso = _cerebro().dirigir(sistema="s", catalogo_txt=CATALOGO, pedido_txt="p", esquema=ESQ)
    assert not validar.erros("direcao", obj) and [p["esforco"] for p in f.pedidos] == ["high", "medium"]
    assert uso["estourou_antes"] and uso["custo_usd"] > 0.8


def test_esforcos_do_ambiente_validados(monkeypatch):
    for n in ("EDITOR_ESFORCO_DIRECAO", "EDITOR_ESFORCO_CORRECAO", "EDITOR_ESFORCO_CRITICO"):
        monkeypatch.delenv(n, raising=False)
    c = config.carregar()
    assert (c.esforco_direcao, c.esforco_correcao, c.esforco_critico) == ("high", "low", "medium")
    monkeypatch.setenv("EDITOR_ESFORCO_DIRECAO", "MAX")
    monkeypatch.setenv("EDITOR_ESFORCO_CORRECAO", "xhigh")
    monkeypatch.setenv("EDITOR_ESFORCO_CRITICO", "altissimo")
    c = config.carregar()
    assert (c.esforco_direcao, c.esforco_correcao, c.esforco_critico) == ("max", "xhigh", "medium")


def test_teto_saida():
    assert [A.teto_saida(e) for e in config.ESFORCOS] == [32000, 64000, 64000, 64000, 64000]


def test_mesa_mostra_xhigh_e_max():
    assert passos.Passo("x", esforco="max", falso=True).esforco == "max"
    assert passos.Passo("x", esforco="altissimo", falso=True).esforco is None
    p = passos.Passo("x", falso=True)
    p.somar({"custo_usd": 0.1, "esforco": "xhigh"})
    assert p.esforco == "xhigh"


# ---------------------------------------------------------------- 23/12: o mesmo conserto no Gemini
class _Gemini(G.CerebroGemini):
    """Gemini falso. `direcoes`: respostas das chamadas caras (a direção inteira); `remendos`: das curtas."""

    def __init__(self, direcoes, remendos=()):
        self.direcoes, self.remendos = list(direcoes), list(remendos)
        self.caras, self.curtas = [], []

    @staticmethod
    def _uso(custo):
        return {"modelo": "gemini-3.1-pro-preview", "custo_usd": custo, "entrada": 1000, "entrada_cache": 0, "cache_escrito": 0, "saida": 500}

    def _gerar_pensando(self, sistema, partes, **kw):
        self.caras.append(partes)
        return self.direcoes.pop(0), self._uso(0.35)

    def _gerar(self, sistema, partes, **kw):
        self.curtas.append(partes)
        r = self.remendos.pop(0)
        if isinstance(r, Exception):
            raise r
        return r, self._uso(0.02)

    def dirigir_isto(self):
        return self.dirigir(sistema="s", catalogo_txt=CATALOGO, pedido_txt="p", esquema=ESQ)


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def test_gemini_erro_pequeno_sai_de_graca():
    d = _direcao()
    certo = copy.deepcopy(d)
    d["campo_extra"] = "x"
    d["serie"] = None                                    # opcional vazio: o mesmo que não ter vindo
    d["blocos"][1]["cobertura"][0]["dur"] = 9.5
    d["conceito"] = "A vitrine abre sozinha. " + "e então " * 60
    g = _Gemini([_j(d)])
    obj, uso = g.dirigir_isto()
    assert len(g.caras) == 1 and g.curtas == [] and uso["correcoes"] == 0 and "erros_finais" not in uso
    assert not validar.erros("direcao", obj) and uso["custo_usd"] == 0.35 and len(uso["consertos"]) == 4
    assert 250 < len(obj["conceito"]) <= 300 and d["conceito"].startswith(obj["conceito"] + " ")       # termina em palavra inteira
    certo["blocos"][1]["cobertura"][0]["dur"] = 8
    certo["conceito"] = obj["conceito"]
    assert obj == certo                                  # o resto da direção intacto


def test_gemini_texto_do_filme_nunca_e_cortado_vira_um_remendo_curto():
    d = _direcao()
    longo = "NÃO É SÓ FILMAR, É CONTAR A HISTÓRIA TODA"
    d["gancho"]["texto_tela"][0] = longo
    d["blocos"][0]["texto_tela"] = [longo]               # aqui o contrato aceita texto ou objeto: dois erros no mesmo campo
    d["blocos"][0]["saida"] = "teletransporte"
    g = _Gemini([_j(d)], [_j({"/gancho/texto_tela/0": "NÃO É SÓ FILMAR", "/blocos/0/texto_tela/0": "É CONTAR", "/blocos/0/saida": "whip",
                              "/fecho/cta": "outro cta"})])
    obj, uso = g.dirigir_isto()
    assert len(g.caras) == 1 and len(g.curtas) == 1 and uso["correcoes"] == 1 and uso["custo_usd"] == 0.37
    assert not validar.erros("direcao", obj) and obj["fecho"] == d["fecho"]      # caminho não pedido não entra
    assert (obj["gancho"]["texto_tela"][0], obj["blocos"][0]["texto_tela"], obj["blocos"][0]["saida"]) == ("NÃO É SÓ FILMAR", ["É CONTAR"], "whip")
    pedido = g.curtas[0][-1]
    assert pedido.count("- /blocos/0/texto_tela/0:") == 1 and longo in pedido
    assert not any("CATÁLOGO" in p for p in g.curtas[0])                         # nada de fala ou momento em jogo: sem catálogo


def test_gemini_remendo_nao_aceita_id_que_nao_existe():
    d = _direcao()
    d["blocos"][1]["cobertura"][0]["m"] = "m1.2"
    g = _Gemini([_j(d), _j(_direcao())], [_j({"/blocos/1/cobertura/0/m": "M77.7"})])
    obj, uso = g.dirigir_isto()
    assert any(CATALOGO in p for p in g.curtas[0])                               # para escolher o id ele precisa do catálogo
    assert "M77.7" not in _j(obj) and len(g.caras) == 2 and not validar.erros("direcao", obj)
    g = _Gemini([_j(d)], [_j({"/blocos/1/cobertura/0/m": "M01.2"})])
    obj, uso = g.dirigir_isto()
    assert obj["blocos"][1]["cobertura"][0]["m"] == "M01.2" and uso["correcoes"] == 1


def test_gemini_valor_em_chave_de_nome_trocado_chega_ao_remendo():
    d = _direcao()
    d["fecho_do_filme"] = dict(d.pop("fecho"), cta="VEM PRA VITRINE")
    g = _Gemini([_j(d)], [_j({"/fecho": dict(_direcao()["fecho"], cta="VEM PRA VITRINE")})])
    obj, _ = g.dirigir_isto()
    assert any("fecho_do_filme" in p for p in g.curtas[0]) and "- /fecho: falta este campo" in g.curtas[0][-1]
    assert obj["fecho"]["cta"] == "VEM PRA VITRINE" and not validar.erros("direcao", obj)


@pytest.mark.parametrize("onde,errada,certa,valor", [
    ("bloco", "texto_na_tela", "texto_tela", ["TEXTO DO FILME"]),
    ("bloco", "texto", "texto_tela", ["TEXTO DO FILME"]),
    ("bloco", "palavra", "palavra_tela", None),
    ("bloco", "produto", "produtos", [{"nome": "Café", "na_palavra": "daqui"}]),
    ("bloco", "relogio_tela", "relogio", None),
    ("fecho", "arrobas", "arroba", "@creat.mtt"),
])
def test_gemini_campo_opcional_de_nome_trocado_nao_some_do_filme(onde, errada, certa, valor):
    """Nenhum erro acusa campo opcional que falta: apagar a chave tirava o conteúdo do filme sem ninguém saber."""
    d = _direcao()
    lugar = d["blocos"][0] if onde == "bloco" else d[onde]
    valor = valor or {"palavra_tela": "daqui", "relogio": {"hora": "20:30"}}[certa]
    lugar.pop(certa, None)
    certo = copy.deepcopy(d)
    lugar[errada] = valor
    (certo["blocos"][0] if onde == "bloco" else certo[onde])[certa] = valor
    assert not validar.erros("direcao", certo)
    g = _Gemini([_j(d)])
    obj, uso = g.dirigir_isto()
    assert obj == certo and len(g.caras) == 1 and g.curtas == [] and len(uso["consertos"]) == 1


def test_gemini_nome_trocado_com_valor_de_outro_formato_vai_ao_remendo():
    d = _direcao()
    d["blocos"][0].pop("texto_tela", None)
    d["blocos"][0]["texto_na_tela"] = "TEXTO DO FILME"   # o campo certo é uma lista
    g = _Gemini([_j(d)], [_j({"/blocos/0/texto_tela": ["TEXTO DO FILME"]})])
    obj, _ = g.dirigir_isto()
    assert "- /blocos/0/texto_tela:" in g.curtas[0][-1] and "TEXTO DO FILME" in g.curtas[0][-1]
    assert obj["blocos"][0]["texto_tela"] == ["TEXTO DO FILME"] and len(g.caras) == 1 and not validar.erros("direcao", obj)


def test_nome_trocado_nao_passa_por_cima_do_campo_certo_nem_muda_o_outro_cerebro():
    d = _direcao()
    d["blocos"][0].update(texto_tela=["O CERTO"], texto_na_tela=["OUTRO"])
    conserto.consertar_local(d, ESQ, None, amplo=True)
    assert d["blocos"][0]["texto_tela"] == ["O CERTO"] and "texto_na_tela" not in d["blocos"][0]
    d["blocos"][0]["texto_na_tela"] = d["blocos"][0].pop("texto_tela")
    conserto.consertar_local(d, ESQ, None)               # sem `amplo` a chave extra continua sendo apagada, como era
    assert not {"texto_tela", "texto_na_tela"} & set(d["blocos"][0])


def test_gemini_remendo_que_falha_refaz_uma_vez_com_a_resposta_inteira():
    d = _direcao()
    d["alem_do_pedido"] = ["n" * 190] * 5
    d["riscos"] = ["r" * 190] * 6
    d["itens_pedido"] = [{"descricao": "d" * 150, "verificar": "v" * 190} for _ in range(8)]
    base = d["blocos"][0]
    d["blocos"] = [dict(copy.deepcopy(base), id=f"B{i + 1}", sons=[{"desc": "s" * 59, "papel": "pontual", "busca": "b" * 59}] * 3) for i in range(14)]
    d["fecho"]["cta"] = "C" * 50 + "FIM"
    assert _j(d).index("CCC") > 12000                    # antes a resposta anterior ia cortada em 12 mil letras: o fim sumia
    estouro = G.EstouroGemini("x", uso=_Gemini._uso(0.03), nivel="LOW")
    g = _Gemini([_j(d), _j(_direcao())], [estouro])
    obj, uso = g.dirigir_isto()
    assert len(g.caras) == 2 and any(_j(d) in p for p in g.caras[1]) and not validar.erros("direcao", obj)
    assert uso["custo_usd"] == 0.73 and uso["correcoes"] == 2                    # o remendo que estourou foi pago: entra na conta


def test_gemini_no_maximo_um_remendo_e_uma_direcao_a_mais():
    d = _direcao()
    d["fecho"]["cta"] = "C" * 50
    g = _Gemini([_j(d)] * 3, ["{}"] * 3)
    _, uso = g.dirigir_isto()
    assert (len(g.caras), len(g.curtas)) == (2, 1) and uso["erros_finais"]
    d = _direcao()
    d.pop("blocos")                                      # a lista de blocos inteira não é erro pequeno
    g = _Gemini([_j(d), _j(_direcao())])
    assert not validar.erros("direcao", g.dirigir_isto()[0]) and g.curtas == []


def test_o_outro_cerebro_segue_sem_aparar_nota(monkeypatch):
    """O módulo é comum, mas aparar nota e tirar vazio é só do Gemini: aqui o conceito longo continua indo ao remendo."""
    d = _direcao()
    d["conceito"] = "c " * 200
    f = Falso([json.dumps({"/conceito": "curto"})])
    _ligar(monkeypatch, f)
    obj, _ = _cerebro()._conserta("claude-opus-5-5", "high", CORPO, ESQ, json.dumps(d), _uso0())
    assert len(f.pedidos) == 1 and obj["conceito"] == "curto"
