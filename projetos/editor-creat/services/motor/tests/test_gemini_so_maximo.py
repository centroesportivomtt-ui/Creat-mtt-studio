"""21/12/2026: o editor roda SÓ com o Gemini (o crédito do Claude na API acabou), no nível máximo de raciocínio, sem dar erro.

Cada teste cobre um achado da revisão independente (achados_gemini.json) ou o item do raciocínio máximo. Nada vai à rede: o
Vertex é simulado (urllib.request.urlopen na direção, httpx2.MockTransport na conversa)."""
from __future__ import annotations

import asyncio
import io
import json
import threading
import types
import urllib.error

import httpx2
import pytest

from motor.cerebro import escolha, gastos
from motor.cerebro import gemini_vertex as G
from motor.conversa import gemini as CG

CHAVE = "chave-vertex-de-teste"


# ---------------------------------------------------------------- simulação do Vertex (direção, urllib)
def _ok(texto="{}", fim="STOP", entrada=100, saida=50, pensou=0):
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": texto}]}, "finishReason": fim}],
                                  "usageMetadata": {"promptTokenCount": entrada, "candidatesTokenCount": saida,
                                                    "thoughtsTokenCount": pensou}}).encode())


def _http(rq, codigo, msg="falha"):
    return urllib.error.HTTPError(rq.full_url, codigo, "x", {}, io.BytesIO(json.dumps({"error": {"message": msg}}).encode()))


def _nome(rq):
    return rq.full_url.split("/models/")[-1].split(":")[0]


def _cerebro(monkeypatch, fila=("gemini-4-carbon", "gemini-4-argon", "gemini-3.1-pro-preview"), fixo=False):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = CHAVE, fixo, tuple(fila), fila[0]
    return g


def _corpo(rq) -> dict:
    return json.loads(rq.data)


# ---------------------------------------------------------------- item principal: raciocínio no máximo de cada modelo
@pytest.mark.parametrize("modelo,nivel", [("gemini-3.1-pro-preview", "HIGH"), ("gemini-4-carbon", "HIGH"), ("gemini-4-argon", "HIGH"),
                                          ("gemini-4-neon", "XHIGH"), ("gemini-4-hydrogen", "XHIGH"), ("gemini-omni-1.2-flash", None),
                                          ("gemini-3.8-flash", None)])
def test_direcao_pede_o_raciocinio_maximo_de_cada_modelo_e_64000_de_saida(monkeypatch, modelo, nivel):
    g = _cerebro(monkeypatch, fila=(modelo,))
    pedidos = []
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: pedidos.append(rq) or _ok('{"conceito": "x"}'))
    d, uso = g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    gc = _corpo(pedidos[0])["generationConfig"]
    assert gc["maxOutputTokens"] == G.SAIDA_DIRECAO == 64000
    assert gc.get("thinkingConfig") == ({"thinkingLevel": nivel} if nivel else None)
    assert uso.get("pensar") == nivel


def test_critico_e_pauta_tambem_pensam_no_maximo(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-4-neon",))
    pedidos = []
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: pedidos.append(rq) or _ok('{"a": 1}'))
    monkeypatch.setattr("motor.cerebro.prompts_texto", lambda nome: "critique")
    g.criticar(sistema="s", catalogo_txt="c", direcao={"a": 1}, pedido_txt="p", esquema={"type": "object"})
    g.leve(tarefa="pauta", texto="t", esquema={"type": "object"})
    assert [_corpo(rq)["generationConfig"]["thinkingConfig"]["thinkingLevel"] for rq in pedidos] == ["XHIGH", "XHIGH"]
    assert _corpo(pedidos[0])["generationConfig"]["maxOutputTokens"] == 64000


@pytest.mark.parametrize("valor,neon,pro", [("max", "XHIGH", "HIGH"), ("alto", "HIGH", "HIGH"), ("medio", "MEDIUM", "MEDIUM"),
                                            ("padrao", None, None)])
def test_variavel_do_servidor_baixa_o_nivel_sem_deploy(monkeypatch, valor, neon, pro):
    monkeypatch.setenv("EDITOR_GEMINI_PENSAR", valor)
    assert G.nivel_pensar("gemini-4-neon") == neon and G.nivel_pensar("gemini-3.1-pro-preview") == pro
    assert G.nivel_pensar("gemini-omni-1.2-flash") is None


def test_400_citando_thinking_refaz_a_mesma_chamada_sem_o_campo_e_lembra(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-4-argon", "gemini-3.1-pro-preview"))
    pedidos = []

    def abrir(rq, timeout=0):
        pedidos.append(rq)
        if "thinkingConfig" in _corpo(rq)["generationConfig"]:
            raise _http(rq, 400, "Invalid value at 'generation_config.thinking_config.thinking_level'")
        return _ok('{"conceito": "x"}')
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    d, uso = g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    assert [_nome(rq) for rq in pedidos] == ["gemini-4-argon", "gemini-4-argon"]          # o mesmo modelo, não o próximo
    assert "thinkingConfig" not in _corpo(pedidos[1])["generationConfig"] and uso["modelo"] == "gemini-4-argon"
    assert "gemini-4-argon" in G.CerebroGemini._sem_pensar and "gemini-4-argon" not in G.CerebroGemini._fora_do_ar
    pedidos.clear()
    g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    assert len(pedidos) == 1 and "thinkingConfig" not in _corpo(pedidos[0])["generationConfig"]   # já vai sem o campo


def test_max_tokens_refaz_um_nivel_abaixo_e_soma_as_duas_chamadas(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-4-neon",))
    niveis = []

    def abrir(rq, timeout=0):
        nv = _corpo(rq)["generationConfig"]["thinkingConfig"]["thinkingLevel"]
        niveis.append(nv)
        return _ok("", fim="MAX_TOKENS", saida=10, pensou=63990) if nv == "XHIGH" else _ok('{"conceito": "x"}', saida=900, pensou=20000)
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    d, uso = g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    assert d == {"conceito": "x"} and niveis == ["XHIGH", "HIGH"]
    p_in, p_out = G.precos("gemini-4-neon")
    esperado = round((100 * p_in + 64000 * p_out) / 1e6, 5) + round((100 * p_in + 20900 * p_out) / 1e6, 5)
    assert uso["custo_usd"] == pytest.approx(esperado) and uso["saida"] == 64000 + 20900


def test_max_tokens_de_novo_sobe_com_o_gasto_das_duas_na_excecao(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-3.1-pro-preview",))
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: _ok("", fim="MAX_TOKENS", saida=10, pensou=63990))
    with pytest.raises(G.EstouroGemini) as e:
        g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    p_in, p_out = G.precos("gemini-3.1-pro-preview")
    assert e.value.uso_pago["custo_usd"] == pytest.approx(2 * round((100 * p_in + 64000 * p_out) / 1e6, 5))
    assert e.value.definitivo is True
    from motor.etapas import ErroDefinitivo
    from motor.etapas.direcao import _definitivo
    d = _definitivo(e.value)
    assert isinstance(d, ErroDefinitivo) and d.uso_pago == e.value.uso_pago   # o worker não paga outra direção igual


def test_conversa_leva_o_nivel_por_modelo_e_lembra_quem_recusa(monkeypatch):
    corpo = {"messages": [{"role": "user", "content": "oi"}], "thinking": {"type": "adaptive"}, "output_config": {"effort": "max"}}
    g = CG.traduzir_pedido(corpo)
    assert g["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "XHIGH"
    para = CG.TransporteGemini._corpo_para
    assert para(g, "gemini-4-neon", "XHIGH")["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "XHIGH"
    assert para(g, "gemini-3.1-pro-preview", "XHIGH")["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "HIGH"
    assert "thinkingLevel" not in para(g, "gemini-omni-1.2-flash", "XHIGH")["generationConfig"]["thinkingConfig"]
    assert para(g, "gemini-4-argon", "MEDIUM")["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "MEDIUM"
    vistos = []

    async def vertex(request):
        m = request.url.path.rsplit("/", 1)[-1].split(":")[0]
        tc = json.loads(request.content)["generationConfig"]["thinkingConfig"]
        vistos.append((m, tc.get("thinkingLevel")))
        if tc.get("thinkingLevel"):
            return httpx2.Response(400, json={"error": {"message": "thinking_level is not valid for this model"}})
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse_ok())
    st = _conversar(monkeypatch, vertex, fila=("gemini-4-neon",), corpo=corpo)
    assert st == 200 and vistos == [("gemini-4-neon", "XHIGH"), ("gemini-4-neon", None)]
    assert "gemini-4-neon" in G.CerebroGemini._sem_pensar


# ---------------------------------------------------------------- achado 1: conversa só com Gemini e 429
def _sse_ok():
    p = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
         "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}}
    return f"data: {json.dumps(p)}\r\n\r\n".encode()


def _conversar(monkeypatch, vertex, *, fila, fixo="", corpo=None) -> int:
    monkeypatch.setattr(CG.TransporteGemini, "_melhor", None)
    corpo = corpo or {"messages": [{"role": "user", "content": "oi"}], "max_tokens": 100}

    async def rodar():
        t = CG.TransporteGemini(None, chave=CHAVE, fila=fila, fixo=fixo, cliente=httpx2.AsyncClient(transport=httpx2.MockTransport(vertex)))
        try:
            r = await t.handle_async_request(httpx2.Request("POST", "http://gemini.local/v1/messages", content=json.dumps(corpo).encode()))
            await r.aread()
            return r.status_code
        finally:
            await t.aclose()
    return asyncio.run(rodar())


def test_conversa_429_e_5xx_passam_ao_proximo_e_o_descanso_e_o_mesmo_da_direcao(monkeypatch):
    vistos = []

    async def vertex(request):
        m = request.url.path.rsplit("/", 1)[-1].split(":")[0]
        vistos.append(m)
        if m == "gemini-4-carbon":
            return httpx2.Response(429, json={"error": {"message": "Resource exhausted"}})
        if m == "gemini-4-argon":
            return httpx2.Response(503, json={"error": {"message": "overloaded"}})
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse_ok())
    fila = ("gemini-4-carbon", "gemini-4-argon", "gemini-3.1-pro-preview")
    assert _conversar(monkeypatch, vertex, fila=fila) == 200
    assert vistos == list(fila)
    assert "gemini-4-carbon" in G.CerebroGemini._descanso                 # a direção também pula o carbon agora
    vistos.clear()
    assert _conversar(monkeypatch, vertex, fila=fila) == 200
    assert vistos == ["gemini-4-argon", "gemini-3.1-pro-preview"]          # o carbon descansa: nem é tentado
    # e o processo não fica preso no último que respondeu: acabou o descanso, o mais forte volta para a frente
    G.CerebroGemini._descanso.clear()
    t = CG.TransporteGemini(None, chave=CHAVE, fila=fila, fixo="", cliente=httpx2.AsyncClient())
    monkeypatch.setattr(CG.TransporteGemini, "_melhor", "gemini-3.1-pro-preview")
    assert t.candidatos()[0] == "gemini-4-carbon"


def test_conversa_com_modelo_fixo_sem_cota_a_fila_assume(monkeypatch):
    vistos = []

    async def vertex(request):
        m = request.url.path.rsplit("/", 1)[-1].split(":")[0]
        vistos.append(m)
        if m == "gemini-4-neon":
            return httpx2.Response(429, json={"error": {"message": "Resource exhausted"}})
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse_ok())
    assert _conversar(monkeypatch, vertex, fila=("gemini-4-carbon", "gemini-3.1-pro-preview"), fixo="gemini-4-neon") == 200
    assert vistos[0] == "gemini-4-neon" and vistos[-1] in ("gemini-4-carbon", "gemini-3.1-pro-preview")


# ---------------------------------------------------------------- achado 3: prazo do crítico
def test_critico_tem_prazo_proprio_maior_que_o_do_olho(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-3.1-pro-preview",))
    prazos = []

    def gerar(self, sistema, partes, **k):
        prazos.append(k.get("prazo_s"))
        return '{"a": 1}', {"modelo": "gemini-3.1-pro-preview", "custo_usd": 0.01, "entrada": 1, "saida": 1}
    monkeypatch.setattr(G.CerebroGemini, "_gerar", gerar)
    monkeypatch.setattr("motor.cerebro.prompts_texto", lambda nome: "critique")
    g.criticar(sistema="s", catalogo_txt="c", direcao={"a": 1}, pedido_txt="p", esquema={"type": "object"})
    assert prazos == [G.PRAZO_CRITICO_S] and G.PRAZO_CRITICO_S >= 420 > G.PRAZO_OPCIONAL_S
    # 22/12 (p_484280532a): o 1º modelo pendurou quase o prazo todo e o 2º ficou com 60 s. Sobra tempo de verdade para o 2º
    assert G.PRAZO_CRITICO_S - G.TEMPO_CRITICO_S >= 360


def test_modelo_que_pendura_o_seguinte_assume_um_nivel_abaixo(monkeypatch):
    import io
    import json as J
    g = _cerebro(monkeypatch, fila=("gemini-4-carbon", "gemini-4-hydrogen"))
    vistos = []

    def urlopen(rq, timeout=None):
        m = rq.full_url.rsplit("/", 1)[-1].split(":")[0]
        vistos.append((m, J.loads(rq.data)["generationConfig"].get("thinkingConfig"), timeout))
        if m == "gemini-4-carbon":
            raise TimeoutError("The read operation timed out")
        return io.BytesIO(J.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}], "usageMetadata": {}}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", urlopen)
    g._gerar("s", ["p"], pensar=True, prazo_s=G.PRAZO_CRITICO_S, tempo_s=G.TEMPO_CRITICO_S)
    assert [(m, p["thinkingLevel"]) for m, p, _ in vistos] == [("gemini-4-carbon", "HIGH"), ("gemini-4-hydrogen", "HIGH")]
    assert vistos[0][2] <= G.TEMPO_CRITICO_S + 1


# ---------------------------------------------------------------- achado 4: instância dividida entre os 3 diretores do ULTRA
def test_instancia_dividida_marca_o_descanso_e_o_preco_do_modelo_certo(monkeypatch):
    g = _cerebro(monkeypatch)
    G.CerebroGemini._descanso.clear()

    def abrir(rq, timeout=0):
        m = _nome(rq)
        if m == "gemini-4-carbon":
            g.modelo = "gemini-3.1-pro-preview"            # outra thread (um rival) escreveu na mesma instância nesse meio-tempo
            raise _http(rq, 429, "Resource exhausted")
        return _ok("{}")
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    _, uso = g._gerar(None, ["oi"])
    assert "gemini-4-carbon" in G.CerebroGemini._descanso and "gemini-3.1-pro-preview" not in G.CerebroGemini._descanso
    assert uso["modelo"] == "gemini-4-argon"


def test_tres_threads_na_mesma_instancia_cada_uma_com_seu_modelo(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-4-carbon", "gemini-3.1-pro-preview"))
    barreira = threading.Barrier(3)

    def abrir(rq, timeout=0):
        if _nome(rq) == "gemini-4-carbon":
            barreira.wait(timeout=5)                       # as três esperam juntas no carbon antes do 429
            raise _http(rq, 429, "Resource exhausted")
        return _ok("{}")
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    usos = []
    ts = [threading.Thread(target=lambda: usos.append(g._gerar(None, ["oi"])[1])) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert [u["modelo"] for u in usos] == ["gemini-3.1-pro-preview"] * 3
    assert set(G.CerebroGemini._descanso) == {"gemini-4-carbon"}


# ---------------------------------------------------------------- achados 5 e 8: reserva no Claude sem crédito
class _CerebroFalso:
    def __init__(self, nome, erro=None):
        self.nome, self.erro, self.chamadas = nome, erro, 0

    def fazer(self):
        self.chamadas += 1
        if self.erro:
            raise self.erro
        return {"ok": self.nome}


class _SemCredito(Exception):
    status_code = 400

    def __str__(self):
        return "Error code: 400 - {'error': {'message': 'Your credit balance is too low to access the Anthropic API.'}}"


def test_gemini_falha_e_o_claude_sem_credito_o_erro_mostrado_e_o_do_gemini(monkeypatch):
    from motor.etapas import direcao as D
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-teste")
    erro_gemini = RuntimeError("Gemini sem cota agora em nenhum modelo da fila: HTTP 429")
    gem, claude = _CerebroFalso("gemini", erro_gemini), _CerebroFalso("anthropic", _SemCredito())
    monkeypatch.setattr(D, "_outro_cerebro", lambda atual, cfg: None if escolha.claude_sem_credito() else claude)
    perdidos = []
    with pytest.raises(RuntimeError) as e:
        D.com_reserva(gem, None, lambda c: c.fazer(), ao_perder=lambda u, m: perdidos.append(m))
    assert e.value is erro_gemini and "429" in str(e.value) and "credit" not in str(e.value)
    assert escolha.claude_sem_credito() and claude.chamadas == 1
    with pytest.raises(RuntimeError) as e:                   # a próxima chamada nem tenta o Claude
        D.com_reserva(gem, None, lambda c: c.fazer())
    assert e.value is erro_gemini and claude.chamadas == 1
    assert D._outro_cerebro(types.SimpleNamespace(nome="gemini"), None) is None


def test_reserva_que_responde_continua_valendo(monkeypatch):
    from motor.etapas import direcao as D
    gem, claude = _CerebroFalso("gemini", RuntimeError("fora")), _CerebroFalso("anthropic")
    monkeypatch.setattr(D, "_outro_cerebro", lambda atual, cfg: claude)
    trocas = []
    r, quem = D.com_reserva(gem, None, lambda c: c.fazer(), ao_trocar=lambda de, para, e: trocas.append((de.nome, para.nome)))
    assert r == {"ok": "anthropic"} and quem is claude and trocas == [("gemini", "anthropic")]


def test_pauta_da_serie_mostra_o_erro_do_gemini_e_nao_repete_o_claude(monkeypatch, tmp_path):
    from motor import serie
    from motor.etapas import direcao as D
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-teste")
    monkeypatch.setattr(gastos, "registrar", lambda *a, **k: True)

    class Leve:
        def __init__(self, nome, erro):
            self.nome, self.erro, self.n = nome, erro, 0

        def leve(self, **k):
            self.n += 1
            raise self.erro
    estouro = G.EstouroGemini("o Gemini estourou o limite de saída", uso={"modelo": "gemini-3.1-pro-preview", "custo_usd": 0.5}, nivel="LOW")
    gem, claude = Leve("gemini", estouro), Leve("anthropic", _SemCredito())
    monkeypatch.setattr("motor.provedores.provedor", lambda tipo, cfg=None: gem)
    monkeypatch.setattr(D, "_outro_cerebro", lambda atual, cfg: None if escolha.claude_sem_credito() else claude)
    perguntar = serie._perguntador(types.SimpleNamespace(cfg=types.SimpleNamespace(dados=str(tmp_path))), "p1")
    with pytest.raises(Exception) as e:
        perguntar("pauta", "t", {"type": "object"})
    assert "estourou" in str(e.value) and "credit" not in str(e.value).lower()
    with pytest.raises(Exception):
        perguntar("pauta", "t", {"type": "object"})
    assert claude.n == 1 and gem.n == 2


# ---------------------------------------------------------------- achado 7: verificação de fatos com o Gemini
class _CfgFatos:
    def __init__(self, dados, cerebro):
        self.dados, self._c, self.modelo_direcao, self.cerebro = str(dados), cerebro, "claude-opus-5-5", cerebro

    def provedor_efetivo(self, nome):
        return self._c


def _edl_fatos():
    pal = [[10.0, 10.3, "Amstel"], [10.3, 10.6, "Ultra"], [11.0, 11.4, "269"], [11.4, 11.6, "ml"]]
    return {"projeto": "p1", "legendas": {"palavras": pal}, "motion": [], "planos": [], "voz": []}


def test_fatos_com_gemini_confere_com_a_busca_do_google_e_registra_como_google(monkeypatch, tmp_path):
    from motor.etapas import fatos as F
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.delenv("EDITOR_VERTEX_MODELO", raising=False)
    livro, pedidos = [], []
    monkeypatch.setattr(gastos, "registrar", lambda cfg, o_que, uso, **k: livro.append((o_que, k.get("servico"), uso)) or True)
    resposta = {"itens": [{"id": "F1", "status": "corrigido", "dito": "269 ml", "correto": "275 ml", "produto": "Amstel Ultra long neck",
                           "fonte_url": "https://www.amstel.com.br/ultra", "fonte_tipo": "fabricante", "observacao": ""}]}

    def abrir(rq, timeout=0):
        pedidos.append(json.loads(rq.data))
        d = {"candidates": [{"content": {"parts": [{"text": "Conferido:\n" + json.dumps(resposta)}]}, "finishReason": "STOP",
                             "groundingMetadata": {"webSearchQueries": ["amstel ultra long neck ml"]}}],
             "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 200}}
        return io.BytesIO(json.dumps(d).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    edl = _edl_fatos()
    rel = F.revisar(edl, _CfgFatos(tmp_path, "gemini"), contexto="Amstel Ultra")
    assert rel["estado"] == "conferido" and edl["legendas"]["palavras"][2][2] == "275"
    assert pedidos[0]["tools"] == [{"googleSearch": {}}] and "responseMimeType" not in pedidos[0]["generationConfig"]
    assert livro and livro[0][0] == "fatos" and livro[0][1] == "google" and livro[0][2]["buscas"] == 1
    assert "Gemini" in F.rotulo(_CfgFatos(tmp_path, "gemini"))


def test_fatos_claude_sem_credito_passa_para_o_gemini_e_sem_nenhum_o_motivo_e_verdadeiro(monkeypatch, tmp_path):
    from motor.etapas import fatos as F
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.setattr(gastos, "registrar", lambda *a, **k: True)

    def claude(*a):
        raise _SemCredito()
    feitos = []
    monkeypatch.setattr(F, "perguntar", claude)
    monkeypatch.setattr(F, "perguntar_gemini", lambda cfg, alegs, c, q: feitos.append(1) or ({"itens": []}, {"modelo": "gemini-3.1-pro-preview"}))
    F.revisar(_edl_fatos(), _CfgFatos(tmp_path, "anthropic"), contexto="c")
    assert feitos == [1] and escolha.claude_sem_credito()
    assert F.provedores(_CfgFatos(tmp_path, "anthropic")) == ["gemini"]          # a próxima versão nem tenta o Claude
    monkeypatch.delenv("EDITOR_VERTEX_KEY")
    rel = F.revisar(_edl_fatos(), _CfgFatos(tmp_path / "b", "anthropic"), contexto="c")
    assert rel["estado"] == "nao_conferido" and "sem chave do cérebro" not in rel["motivo"] and "sem crédito" in rel["motivo"]


# ---------------------------------------------------------------- achado 9: livro de gastos
def test_gasto_do_gemini_entra_no_livro_como_google(tmp_path):
    cfg = types.SimpleNamespace(dados=str(tmp_path))
    gastos.registrar(cfg, "direcao", {"modelo": "gemini-3.1-pro-preview", "cerebro": "gemini", "custo_usd": 0.2, "estimado": True})
    gastos.registrar(cfg, "pauta", {"modelo": "gemini-4-argon", "custo_usd": 0.1})
    gastos.registrar(cfg, "conversa", {"modelo": "claude-opus-5-5", "custo_usd": 0.3})
    gastos.registrar(cfg, "olho_ia", {"modelo": "x", "custo_usd": 0.1}, servico="google")
    assert [d["servico"] for d in gastos.ler(cfg)] == ["google", "google", "anthropic", "google"]


# ---------------------------------------------------------------- achado 10: conversa com o servidor em gemini
def test_conversa_vai_direto_ao_gemini_quando_o_servidor_esta_em_gemini(monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-teste")
    monkeypatch.delenv("EDITOR_CONVERSA_CEREBRO", raising=False)
    monkeypatch.delenv("EDITOR_MODELO_CONVERSA", raising=False)
    cfg = types.SimpleNamespace(dados=str(tmp_path), conversa_cerebro="anthropic", cerebro="gemini")
    assert escolha.cerebro_conversa(cfg) == "gemini"
    assert escolha.cerebro_conversa(types.SimpleNamespace(dados=str(tmp_path), conversa_cerebro="anthropic", cerebro="anthropic")) == "anthropic"
    escolha.gravar("anthropic", "", cfg)                    # a tela escolheu o Claude: a tela manda
    assert escolha.cerebro_conversa(cfg) == "anthropic"


def test_olho_de_ia_nao_tenta_o_claude_marcado_sem_credito(monkeypatch, tmp_path):
    from motor.etapas.qa import olho_ia
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-teste")
    monkeypatch.delenv("EDITOR_REVISAO_IA_PROVEDOR", raising=False)
    cfg = types.SimpleNamespace(dados=str(tmp_path), cerebro="anthropic", provedor_efetivo=lambda n: "anthropic")
    assert olho_ia.revisores(cfg) == ["anthropic", "gemini"]
    escolha.marcar_claude_sem_credito()
    assert olho_ia.revisores(cfg) == ["gemini"]


# ---------------------------------------------------------------- 21/12: o prazo é da direção inteira (remendos incluídos)
def test_prazo_da_direcao_vale_para_a_operacao_inteira(monkeypatch):
    """Batida de loja do Super Kal: a direção de correção passou de 12 minutos. Cada remendo ganhava o prazo inteiro de novo."""
    g = _cerebro(monkeypatch, fila=("gemini-3.1-pro-preview",))
    relogio = [1000.0]
    monkeypatch.setattr(G.time, "monotonic", lambda: relogio[0])
    prazos, chamadas = [], []
    gerar = G.CerebroGemini._gerar

    def espia(self, sistema, partes, **kw):
        prazos.append(round(float(kw.get("prazo_s") or 0)))
        return gerar(self, sistema, partes, **kw)
    monkeypatch.setattr(G.CerebroGemini, "_gerar", espia)

    def abrir(rq, timeout=0):
        chamadas.append(1)
        relogio[0] += 400.0                                   # cada resposta leva 400 s
        return _ok('{"conceito": ', saida=900, pensou=20000)         # JSON quebrado: não cabe no remendo curto, a direção volta inteira
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    esquema = {"type": "object", "properties": {"conceito": {"type": "string"}}, "required": ["conceito"]}
    d, uso = g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema=esquema)
    # 900 s de teto: a 1ª chamada (400 s) e um remendo com os 500 s que sobraram (mais 400 s); o 2º remendo não cabe (sobram 100 s... e menos que isso depois)
    assert prazos[0] == G.PRAZO_DIRECAO_S and prazos[1] == G.PRAZO_DIRECAO_S - 400
    assert len(chamadas) <= 3 and all(p <= G.PRAZO_DIRECAO_S for p in prazos)
    assert sum(1 for _ in chamadas) * 400 <= G.PRAZO_DIRECAO_S + 400      # nunca três prazos inteiros
    assert uso.get("erros_finais") and uso["correcoes"] == len(chamadas) - 1


def test_refazer_um_nivel_abaixo_so_com_o_que_sobrou_do_prazo(monkeypatch):
    g = _cerebro(monkeypatch, fila=("gemini-4-neon",))
    relogio = [0.0]
    monkeypatch.setattr(G.time, "monotonic", lambda: relogio[0])

    def abrir(rq, timeout=0):
        relogio[0] += 850.0                                   # a 1ª chamada comeu quase o prazo todo e estourou a saída
        return _ok("", fim="MAX_TOKENS", saida=10, pensou=63990)
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    with pytest.raises(G.EstouroGemini):
        g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema={"type": "object"})
    assert relogio[0] == 850.0                                # não refez: sobravam 50 s (< RESTO_MIN_S)
