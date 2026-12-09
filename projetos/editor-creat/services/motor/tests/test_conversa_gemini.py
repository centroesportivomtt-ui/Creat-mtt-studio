"""09/12/2026: a conversa roda no Gemini (Vertex) por baixo do SDK oficial da Anthropic (motor/conversa/gemini.py).

Sem rede e sem chave real: o Vertex é um servidor falso (httpx2.MockTransport) que confere o pedido como a API conferiria:
chave só no cabeçalho, functionCall de Gemini 3 sem thoughtSignature dá 400 e o número de functionResponse bate com o de
functionCall. O laço de verdade (laco.py) roda inteiro pelo app, como nos testes do cérebro falso.
"""
import asyncio
import json
from collections import deque

import pytest

import httpx2

from conversa_util import con, conferir_eventos_da_conversa, esperar_fim, eventos, mandar, novo_projeto, preparar_ambiente
from motor import config
from motor.cerebro import escolha, orcamento
from motor.conversa import gemini, preferencia, repo

CHAVE = "chave-vertex-de-teste"


class VertexFalso:
    """Roteiro: um passo por chamada que respondeu 200. Passo = lista de pedaços (GenerateContentResponse) ou
    {"erro": status, "mensagem": str}. `fora` = modelos que dão 404."""

    def __init__(self, roteiro, fora=("gemini-4-carbon",)):
        self.roteiro = deque(roteiro)
        self.fora = set(fora)
        self.pedidos: list[dict] = []        # {"modelo", "url", "corpo"}

    @staticmethod
    def conferir(corpo: dict) -> str | None:
        anterior = None
        for i, c in enumerate(corpo["contents"]):
            if not c.get("parts"):
                return f"contents[{i}].parts vazio"
            chamadas = [p for p in c["parts"] if "functionCall" in p]
            if c["role"] == "model" and chamadas and not chamadas[0].get("thoughtSignature"):
                return f"Function call is missing a thought_signature in functionCall parts (contents[{i}])"
            respostas = [p for p in c["parts"] if "functionResponse" in p]
            if anterior is not None and len(respostas) != anterior:
                return "the number of function response parts must equal the number of function call parts"
            anterior = len(chamadas) if c["role"] == "model" and chamadas else None
        return None

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.headers.get("x-goog-api-key") == CHAVE
        assert CHAVE not in str(request.url) and "key=" not in str(request.url)
        assert request.url.params.get("alt") == "sse"
        modelo = request.url.path.rsplit("/", 1)[-1].split(":")[0]
        corpo = json.loads(request.content)
        self.pedidos.append({"modelo": modelo, "url": str(request.url), "corpo": corpo})
        if modelo in self.fora:
            return httpx2.Response(404, json={"error": {"code": 404, "message": f"model {modelo} not found", "status": "NOT_FOUND"}})
        erro = self.conferir(corpo)
        if erro:
            return httpx2.Response(400, json={"error": {"code": 400, "message": erro, "status": "INVALID_ARGUMENT"}})
        passo = self.roteiro.popleft()
        if isinstance(passo, dict) and passo.get("erro"):
            return httpx2.Response(passo["erro"], json={"error": {"code": passo["erro"], "message": passo.get("mensagem", "falha")}})
        sse = "".join(f"data: {json.dumps(p)}\r\n\r\n" for p in passo)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=sse.encode())


USO = {"promptTokenCount": 12000, "cachedContentTokenCount": 8000, "candidatesTokenCount": 40, "thoughtsTokenCount": 60,
       "totalTokenCount": 12100}


def resposta_texto(*pedacos: str, pensamento: str | None = None) -> list[dict]:
    out = []
    if pensamento:
        out.append({"candidates": [{"content": {"role": "model", "parts": [{"text": pensamento, "thought": True}]}}]})
    for t in pedacos:
        out.append({"candidates": [{"content": {"role": "model", "parts": [{"text": t}]}}]})
    out.append({"candidates": [{"content": {"role": "model", "parts": [{"text": ""}]}, "finishReason": "STOP"}], "usageMetadata": USO})
    return out


def resposta_ferramenta(nome: str, args: dict, assinatura: str, antes: str | None = None) -> list[dict]:
    out = []
    if antes:
        out.append({"candidates": [{"content": {"role": "model", "parts": [{"text": antes}]}}]})
    out.append({"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": nome, "args": args},
                                                                       "thoughtSignature": assinatura}]},
                                "finishReason": "STOP"}], "usageMetadata": USO})
    return out


@pytest.fixture()
def app_gemini(dados, tmp_path, monkeypatch):
    """App com a conversa no Gemini: sem chave do Claude, com EDITOR_VERTEX_KEY de teste e o Vertex falso."""
    pytest.importorskip("fastapi")
    preparar_ambiente(dados, tmp_path, monkeypatch, cerebro="anthropic")
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.delenv("EDITOR_VERTEX_MODELO", raising=False)
    monkeypatch.setattr(gemini.TransporteGemini, "_melhor", None)
    escolha.limpar_claude_sem_credito()
    estado = {}

    def instalar(roteiro, **kw):
        estado["v"] = VertexFalso(roteiro, **kw)
        monkeypatch.setattr(gemini, "cliente_vertex", lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(estado["v"])))
        return estado["v"]

    def criar():
        from fastapi.testclient import TestClient
        from motor.api.app import criar as _criar
        return TestClient(_criar())
    return instalar, criar


def _assistentes(pid):
    k = con()
    try:
        cap = repo.capitulo_atual(k, pid)
        return [ln["conteudo"] for ln in repo.linhas(k, pid, cap["capitulo"]) if ln["papel"] == "assistant"]
    finally:
        k.close()


def test_sem_chave_do_claude_a_conversa_escolhe_o_gemini(app_gemini):
    cfg = config.carregar()
    assert escolha.cerebro_conversa(cfg) == "gemini"
    assert cfg.modelo_conversa.startswith("gemini-")
    assert preferencia.no_servidor(cfg) == (True, None)
    cli = config.cliente_anthropic_async(cfg)
    assert str(cli.base_url).startswith("http://gemini.local")


def test_turno_de_texto_no_gemini(app_gemini):
    instalar, criar = app_gemini
    v = instalar([resposta_texto("Entendi: oi. ", "Tudo certo por aqui.", pensamento="olhando o pedido")])
    with criar() as c:
        pid = novo_projeto(c)
        mandar(c, pid, "oi")
        fim = esperar_fim(pid)[0]["dados"]
        assert fim["stop"] == "end_turn", fim
        assert [e["dados"]["texto"] for e in eventos(pid, "fala_editor")] == ["Entendi: oi. Tudo certo por aqui."]
        conferir_eventos_da_conversa(pid)
    # o 404 do primeiro da fila passou ao próximo; a mesma chamada, com a tradução certa
    assert [p["modelo"] for p in v.pedidos] == ["gemini-4-carbon", "gemini-4-argon"]
    # o resumo do pensamento fica marcado como do Gemini (o Claude nunca recebe este capítulo) e não volta ao Vertex
    assert _assistentes(pid)[0][0] == {"type": "thinking", "thinking": "olhando o pedido", "signature": "gsig1:"}
    g = v.pedidos[-1]["corpo"]
    assert "Nimbus" in g["systemInstruction"]["parts"][0]["text"]
    assert g["contents"][-1]["role"] == "user" and g["contents"][-1]["parts"][-1]["text"].endswith("oi")
    assert g["generationConfig"]["maxOutputTokens"] == 8000
    assert g["generationConfig"]["thinkingConfig"] == {"includeThoughts": True, "thinkingLevel": "MEDIUM"}
    decl = {d["name"]: d for d in g["tools"][0]["functionDeclarations"]}
    assert "ver_projeto" in decl and "parameters" not in decl["ver_projeto"]          # objeto sem propriedades vai sem parâmetros
    bruto = json.dumps(g["tools"])
    assert "strict" not in bruto and "additionalProperties" not in bruto and "$schema" not in bruto and "cache_control" not in json.dumps(g)
    assert decl["propor_pedido"]["parameters"]["properties"]["formato"] == {"enum": ["9:16", "1:1", "4:5", "16:9"], "type": "STRING"} \
        or decl["propor_pedido"]["parameters"]["properties"]["formato"]["enum"] == ["9:16", "1:1", "4:5", "16:9"]
    # livro: o modelo que respondeu, com o preço do Gemini (não o do Opus)
    linhas = [json.loads(x) for x in (config.carregar().dados / "gastos.jsonl").read_text().splitlines()]
    assert len(linhas) == 1 and linhas[0]["o_que"] == "conversa"
    esperado = orcamento.custo_usd("gemini-4-argon", 4000, 100, cache_lido=8000)
    assert linhas[0]["custo_usd"] == pytest.approx(esperado) and esperado == pytest.approx((12000 * 4.0 + 100 * 20.0) / 1e6)


def test_ferramenta_e_resultado_com_a_assinatura_de_volta(app_gemini):
    instalar, criar = app_gemini
    v = instalar([resposta_ferramenta("ver_projeto", {}, "SIG_A", antes="Vou olhar o projeto."),
                  resposta_ferramenta("ver_regras", {}, "SIG_B"),
                  resposta_texto("O projeto está recebendo material.")], fora=())
    with criar() as c:
        pid = novo_projeto(c)
        mandar(c, pid, "como está?")
        fim = esperar_fim(pid)[0]["dados"]
        assert fim["stop"] == "end_turn", fim
        fer = eventos(pid, "ferramenta")
        assert [(e["dados"]["nome"], e["dados"]["fase"]) for e in fer] == [("ver_projeto", "inicio"), ("ver_projeto", "fim"),
                                                                           ("ver_regras", "inicio"), ("ver_regras", "fim")]
        assert all(len(e["dados"]["tool_use_id"]) <= 80 for e in fer)
        conferir_eventos_da_conversa(pid)
        guardados = _assistentes(pid)
    # a assinatura ficou no histórico gravado: bloco thinking com "gsig1:" logo antes do tool_use
    tipos = [b["type"] for b in guardados[0]]
    assert tipos == ["text", "thinking", "tool_use"] and guardados[0][1]["signature"] == "gsig1:SIG_A"
    assert len(v.pedidos) == 3
    # segundo passo: a functionCall volta com a assinatura e o functionResponse tem o nome certo
    g2 = v.pedidos[1]["corpo"]["contents"]
    modelo = [c for c in g2 if c["role"] == "model"][-1]
    chamada = [p for p in modelo["parts"] if "functionCall" in p][0]
    assert chamada["functionCall"] == {"name": "ver_projeto", "args": {}} and chamada["thoughtSignature"] == "SIG_A"
    resp = g2[-1]["parts"][0]["functionResponse"]
    assert resp["name"] == "ver_projeto" and resp["response"]["estado"] == "recebendo"
    # terceiro passo: as duas assinaturas, cada uma na sua chamada
    g3 = v.pedidos[2]["corpo"]["contents"]
    sigs = [p["thoughtSignature"] for c in g3 if c["role"] == "model" for p in c["parts"] if "functionCall" in p]
    assert sigs == ["SIG_A", "SIG_B"]


def test_historico_antigo_sem_assinatura_usa_o_valor_de_pular():
    corpo = {"messages": [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "x", "signature": "assinatura-do-claude"},
                                          {"type": "tool_use", "id": "toolu_1", "name": "ver_projeto", "input": {}},
                                          {"type": "tool_use", "id": "toolu_2", "name": "ver_regras", "input": {"tipo": "regra"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{\"estado\":\"ok\"}"},
                                     {"type": "tool_result", "tool_use_id": "toolu_2", "content": "falhou", "is_error": True}]},
        {"role": "assistant", "content": []},                       # resposta vazia guardada: não vira content
        {"role": "user", "content": [{"type": "text", "text": "e agora?"}]}],
        "system": [{"type": "text", "text": "sistema", "cache_control": {"type": "ephemeral"}}],
        "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}, "max_tokens": 100}
    g = gemini.traduzir_pedido(corpo)
    modelo = g["contents"][1]
    assert modelo["role"] == "model" and len(modelo["parts"]) == 2           # o pensamento do Claude não vai
    assert modelo["parts"][0]["thoughtSignature"] == gemini.SEM_ASSINATURA and "thoughtSignature" not in modelo["parts"][1]
    respostas = g["contents"][2]["parts"]
    assert respostas[0]["functionResponse"] == {"name": "ver_projeto", "response": {"estado": "ok"}}
    assert respostas[1]["functionResponse"] == {"name": "ver_regras", "response": {"error": "falhou"}}
    assert respostas[2] == {"text": "e agora?"} and len(g["contents"]) == 3   # os dois user seguidos viraram um só
    assert g["systemInstruction"] == {"parts": [{"text": "sistema"}]}
    assert g["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "HIGH"


def test_erro_do_vertex_vira_turno_fim_com_o_nome_do_gemini(app_gemini):
    instalar, criar = app_gemini
    instalar([{"erro": 400, "mensagem": "pedido inválido de teste"}], fora=())
    with criar() as c:
        pid = novo_projeto(c)
        mandar(c, pid, "oi")
        fim = esperar_fim(pid)[0]["dados"]
    assert fim["stop"] == "erro" and fim["detalhe"].startswith("o Gemini recusou")


def test_claude_sem_credito_passa_para_o_gemini(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", CHAVE)
    monkeypatch.setattr(gemini.TransporteGemini, "_melhor", None)
    escolha.limpar_claude_sem_credito()
    v = VertexFalso([resposta_texto("Respondi pelo Gemini.")], fora=())
    chamadas_claude = []

    def claude(request):
        chamadas_claude.append(1)
        return httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                                                     "message": "Your credit balance is too low to access the Anthropic API."}})

    async def rodar():
        import anthropic
        transp = gemini.TransporteGemini(None, chave=CHAVE, fila=("gemini-4-argon",), fixo="",
                                         cliente=httpx2.AsyncClient(transport=httpx2.MockTransport(v)))
        http = gemini.ClienteClaudeComReserva(None, transporte=transp, transport=httpx2.MockTransport(claude))
        cli = anthropic.AsyncAnthropic(api_key="sk-teste", base_url="https://api.anthropic.com", http_client=http, max_retries=0)
        try:
            for _ in range(2):
                async with cli.beta.messages.stream(model="claude-opus-5-5", max_tokens=100,
                                                    messages=[{"role": "user", "content": "oi"}]) as st:
                    msg = await st.get_final_message()
                assert msg.content[0].text == "Respondi pelo Gemini." and msg.model == "gemini-4-argon"
        finally:
            await cli.close()

    v.roteiro.append(resposta_texto("Respondi pelo Gemini."))
    asyncio.run(rodar())
    assert chamadas_claude == [1]                          # a segunda já foi direto ao Gemini
    assert escolha.claude_sem_credito()
    cfg = config.carregar()
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-teste")
    assert escolha.cerebro_conversa(cfg) == "gemini"
    escolha.limpar_claude_sem_credito()
    assert escolha.cerebro_conversa(cfg) == "anthropic"


def test_orcamento_conhece_o_gemini():
    assert orcamento.PRECOS["gemini-4-argon"][:2] == (4.00, 20.00)
    assert orcamento.custo_usd("gemini-4-hydrogen", 1_000_000, 1_000_000) == pytest.approx(9.0)
    assert orcamento.custo_usd("gemini-4-hydrogen", 1_000_000, 0) < orcamento.custo_usd("claude-opus-5-5", 1_000_000, 1)
