"""A conversa no Gemini (Google Vertex, modo expresso, chave EDITOR_VERTEX_KEY) por baixo do SDK oficial da Anthropic.

Pedido de 09/12/2026: o crédito do Claude acabou e a conversa parava em todo turno. Mesmo padrão do cérebro falso
(motor/conversa/falso.py): o laço continua chamando `cli.beta.messages.stream(...)` do AsyncAnthropic; só o transporte HTTP
muda. Este transporte recebe o corpo da Messages API, traduz para o `:streamGenerateContent?alt=sse` do Vertex e devolve o
stream no formato de eventos da Anthropic (message_start, content_block_*, message_delta, message_stop). Assim laco.py, as
ferramentas e o histórico gravado não mudam.

Tradução:
- system -> systemInstruction; tools -> functionDeclarations (esquema limpo: sem strict, additionalProperties, $schema);
- tool_use/tool_result -> functionCall/functionResponse (o nome da resposta vem do tool_use_id no histórico);
- effort -> thinkingConfig.thinkingLevel; cache_control, betas, fallbacks e citações são ignorados;
- finishReason -> stop_reason; usageMetadata -> usage.

Assinatura de pensamento (Gemini 3+): a thoughtSignature que vem com a functionCall PRECISA voltar no histórico, senão o
segundo passo de ferramenta dá 400. Ela vira um bloco `thinking` vazio com `signature = "gsig1:<assinatura>"` logo antes do
tool_use (o resumo do pensamento vira thinking com signature "gsig1:", sem assinatura: marca que o capítulo é do Gemini e
nunca vai ao Claude) (o laço grava o model_dump exato de cada bloco, então ela sobrevive ao histórico; o id do tool_use não serve: a
rota de confirmação aceita no máximo 80 caracteres). Histórico sem assinatura (capítulo que começou no Claude) leva
"skip_thought_signature_validator" na primeira functionCall de cada passo, como a documentação do Vertex manda.

A chave vai só no cabeçalho x-goog-api-key, nunca na URL, e nunca aparece em log ou erro.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import secrets
import time

import anthropic
import httpx2

from motor.cerebro import escolha, gemini_vertex, orcamento

log = logging.getLogger("motor.conversa.gemini")

BASE = gemini_vertex.BASE
HOST = "gemini.local"                         # base_url de mentira do SDK (nada sai para este host)
PREFIXO_SIG = "gsig1:"
SEM_ASSINATURA = "skip_thought_signature_validator"
# effort da Messages API -> thinkingLevel pedido; cada modelo recebe no máximo o que aceita (gemini_vertex.limitar_nivel, 21/12)
NIVEL = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "XHIGH", "max": "XHIGH"}
RECUSA = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "LANGUAGE"}
TIPOS_ERRO = {400: "invalid_request_error", 401: "authentication_error", 403: "permission_error", 404: "not_found_error",
              413: "request_too_large", 429: "rate_limit_error", 529: "overloaded_error"}
CAMPOS_SCHEMA = ("description", "title", "required", "nullable", "minItems", "maxItems", "minimum", "maximum")

orcamento.registrar_gemini()                  # o pré-voo do teto acha o preço do Gemini na tabela


# ---------------- tradução do pedido (Anthropic -> Vertex) ----------------
def limpar_esquema(s):
    """JSON Schema da ferramenta -> Schema do Vertex (subconjunto OpenAPI). Fica só o que o Vertex aceita; tipo em maiúscula,
    lista de tipos com "null" vira nullable, enum só de texto."""
    if isinstance(s, list):
        return [limpar_esquema(x) for x in s]
    if not isinstance(s, dict):
        return s
    out: dict = {}
    t = s.get("type")
    if isinstance(t, list):
        tipos = [x for x in t if x != "null"]
        if len(tipos) < len(t):
            out["nullable"] = True
        t = tipos[0] if tipos else None
    enum = s.get("enum")
    if "const" in s:
        enum = [s["const"]]
    if enum is not None:
        if None in enum:
            out["nullable"] = True
        enum = [x for x in enum if x is not None]
        if all(isinstance(x, str) for x in enum) and (t in (None, "string")):
            out["enum"], t = enum, "string"
    if t:
        out["type"] = str(t).upper()
    for k, v in s.items():
        if k == "properties" and isinstance(v, dict):
            out["properties"] = {n: limpar_esquema(x) for n, x in v.items()}
        elif k == "items":
            out["items"] = limpar_esquema(v)
        elif k == "anyOf" and isinstance(v, list):
            out["anyOf"] = [limpar_esquema(x) for x in v]
        elif k in CAMPOS_SCHEMA:
            out[k] = v
    if "required" in out and isinstance(out.get("properties"), dict):
        out["required"] = [r for r in out["required"] if r in out["properties"]]
    return out


def _declaracoes(tools: list) -> list[dict]:
    out = []
    for t in tools or []:
        if not isinstance(t, dict) or not t.get("name") or "input_schema" not in t:
            continue                                     # ferramenta de servidor da Anthropic: não existe no Vertex
        d = {"name": t["name"], "description": str(t.get("description") or "")}
        esq = limpar_esquema(t.get("input_schema") or {})
        if esq.get("properties"):                        # objeto sem propriedades: o Vertex recusa; vai sem parâmetros
            d["parameters"] = esq
        out.append(d)
    return out


def _blocos(conteudo) -> list[dict]:
    if isinstance(conteudo, str):
        return [{"type": "text", "text": conteudo}]
    return [b for b in (conteudo or []) if isinstance(b, dict)]


def _resposta_ferramenta(b: dict) -> dict:
    """tool_result -> response (objeto) do functionResponse."""
    c = b.get("content")
    if isinstance(c, list):
        c = "\n".join(str(x.get("text", "")) for x in c if isinstance(x, dict) and x.get("type") == "text")
    valor = c
    if isinstance(c, str):
        try:
            valor = json.loads(c)
        except ValueError:
            valor = c
    if b.get("is_error"):
        return {"error": valor}
    return valor if isinstance(valor, dict) else {"output": valor}


def _partes_modelo(blocos: list[dict], nomes: dict) -> list[dict]:
    partes: list[dict] = []
    sig: str | None = None
    tem_sig = any(b.get("type") == "thinking" and len(str(b.get("signature") or "")) > len(PREFIXO_SIG)
                  and str(b.get("signature")).startswith(PREFIXO_SIG) for b in blocos)
    primeira = True
    for b in blocos:
        tp = b.get("type")
        if tp == "thinking":                           # pensamento do Claude não vai; a assinatura do Gemini vai na chamada seguinte
            s = str(b.get("signature") or "")
            if s.startswith(PREFIXO_SIG):
                sig = s[len(PREFIXO_SIG):]
        elif tp == "text":
            if str(b.get("text") or ""):
                partes.append({"text": b["text"]})
        elif tp == "tool_use":
            nomes[b.get("id")] = b.get("name")
            p = {"functionCall": {"name": b.get("name"), "args": b.get("input") or {}}}
            if sig:
                p["thoughtSignature"], sig = sig, None
            elif primeira and not tem_sig:
                p["thoughtSignature"] = SEM_ASSINATURA
            primeira = False
            partes.append(p)
    return partes


def _partes_user(blocos: list[dict], nomes: dict) -> list[dict]:
    respostas, outros = [], []
    for b in blocos:
        tp = b.get("type")
        if tp == "tool_result":
            respostas.append({"functionResponse": {"name": nomes.get(b.get("tool_use_id")) or "ferramenta",
                                                   "response": _resposta_ferramenta(b)}})
        elif tp == "text" and str(b.get("text") or "").strip():
            outros.append({"text": b["text"]})
    return respostas + outros


def traduzir_pedido(corpo: dict) -> dict:
    """Corpo da Messages API -> corpo do generateContent do Vertex."""
    nomes: dict = {}
    contents: list[dict] = []
    for m in corpo.get("messages") or []:
        papel = "model" if m.get("role") == "assistant" else "user"
        blocos = _blocos(m.get("content"))
        partes = _partes_modelo(blocos, nomes) if papel == "model" else _partes_user(blocos, nomes)
        if not partes:
            continue                                   # resposta vazia guardada: o Vertex recusa content sem parts
        if contents and contents[-1]["role"] == papel:
            contents[-1]["parts"].extend(partes)
        else:
            contents.append({"role": papel, "parts": partes})
    g: dict = {"contents": contents, "generationConfig": {"maxOutputTokens": int(corpo.get("max_tokens") or 8000)}}
    sistema = corpo.get("system")
    if isinstance(sistema, list):
        sistema = "\n\n".join(str(b.get("text", "")) for b in sistema if isinstance(b, dict) and b.get("type") == "text")
    if sistema:
        g["systemInstruction"] = {"parts": [{"text": str(sistema)}]}
    decl = _declaracoes(corpo.get("tools") or [])
    if decl:
        g["tools"] = [{"functionDeclarations": decl}]
        escolha_ferr = (corpo.get("tool_choice") or {}).get("type")
        modo = {"any": "ANY", "tool": "ANY", "none": "NONE"}.get(escolha_ferr)
        if modo:
            fc: dict = {"mode": modo}
            if escolha_ferr == "tool" and corpo["tool_choice"].get("name"):
                fc["allowedFunctionNames"] = [corpo["tool_choice"]["name"]]
            g["toolConfig"] = {"functionCallingConfig": fc}
    pensar = corpo.get("thinking") or {}
    if pensar.get("type") in ("adaptive", "enabled"):
        tc: dict = {"includeThoughts": pensar.get("display") != "omitted"}
        nivel = NIVEL.get(str((corpo.get("output_config") or {}).get("effort") or "").lower())
        if nivel:
            tc["thinkingLevel"] = nivel
        g["generationConfig"]["thinkingConfig"] = tc
    return g


# ---------------- tradução da resposta (SSE do Vertex -> eventos da Anthropic) ----------------
def _ev(nome: str, dados: dict) -> bytes:
    return f"event: {nome}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n".encode()


class Tradutor:
    """Recebe os pedaços (GenerateContentResponse) do stream do Vertex e devolve os eventos SSE da Anthropic."""

    def __init__(self, modelo: str):
        self.modelo = modelo
        self.i = -1
        self.aberto: str | None = None
        self.assinado = False                     # o bloco thinking aberto já recebeu signature_delta
        self.comecou = False
        self.chamou = False
        self.motivo: str | None = None
        self.meta: dict = {}

    def _uso(self, final: bool) -> dict:
        m = self.meta
        prompt = int(m.get("promptTokenCount", 0) or 0) + int(m.get("toolUsePromptTokenCount", 0) or 0)
        cache = int(m.get("cachedContentTokenCount", 0) or 0)
        saida = int(m.get("candidatesTokenCount", 0) or 0) + int(m.get("thoughtsTokenCount", 0) or 0)
        return {"input_tokens": max(0, prompt - cache), "cache_read_input_tokens": cache, "cache_creation_input_tokens": 0,
                "output_tokens": saida if final else 1}

    def _fechar(self) -> list[bytes]:
        if self.aberto is None:
            return []
        out = []
        if self.aberto == "thinking" and not self.assinado:      # resumo do pensamento: marcado como do Gemini (nunca vai ao Claude)
            out.append(self._delta({"type": "signature_delta", "signature": PREFIXO_SIG}))
        self.aberto = None
        out.append(_ev("content_block_stop", {"type": "content_block_stop", "index": self.i}))
        return out

    def _abrir(self, bloco: dict) -> list[bytes]:
        out = self._fechar()
        self.i += 1
        self.aberto = bloco["type"]
        self.assinado = False
        out.append(_ev("content_block_start", {"type": "content_block_start", "index": self.i, "content_block": bloco}))
        return out

    def _delta(self, delta: dict) -> bytes:
        return _ev("content_block_delta", {"type": "content_block_delta", "index": self.i, "delta": delta})

    def pedaco(self, d: dict) -> list[bytes]:
        out: list[bytes] = []
        if d.get("usageMetadata"):
            self.meta = d["usageMetadata"]
        if not self.comecou:
            self.comecou = True
            msg = {"id": "msg_" + secrets.token_hex(12), "type": "message", "role": "assistant", "model": self.modelo,
                   "content": [], "stop_reason": None, "stop_sequence": None, "usage": self._uso(False)}
            out.append(_ev("message_start", {"type": "message_start", "message": msg}))
        cand = (d.get("candidates") or [{}])[0] or {}
        for p in (cand.get("content") or {}).get("parts") or []:
            if not isinstance(p, dict):
                continue
            if "functionCall" in p:
                fc = p["functionCall"] or {}
                self.chamou = True
                if p.get("thoughtSignature"):
                    out += self._abrir({"type": "thinking", "thinking": "", "signature": ""})
                    out.append(self._delta({"type": "signature_delta", "signature": PREFIXO_SIG + str(p["thoughtSignature"])}))
                    self.assinado = True
                    out += self._fechar()
                out += self._abrir({"type": "tool_use", "id": "toolu_g" + secrets.token_hex(10), "name": str(fc.get("name") or ""),
                                    "input": {}})
                out.append(self._delta({"type": "input_json_delta", "partial_json": json.dumps(fc.get("args") or {}, ensure_ascii=False)}))
                out += self._fechar()
            elif p.get("thought"):
                if p.get("text"):
                    if self.aberto != "thinking":
                        out += self._abrir({"type": "thinking", "thinking": "", "signature": ""})
                    out.append(self._delta({"type": "thinking_delta", "thinking": p["text"]}))
            elif p.get("text"):
                if self.aberto != "text":
                    out += self._abrir({"type": "text", "text": ""})
                out.append(self._delta({"type": "text_delta", "text": p["text"]}))
        if cand.get("finishReason"):
            self.motivo = str(cand["finishReason"])
        if (d.get("promptFeedback") or {}).get("blockReason"):
            self.motivo = "SAFETY"
        return out

    def fim(self) -> list[bytes]:
        if not self.motivo:
            raise httpx2.ReadError("o stream do Gemini terminou sem finishReason")
        out = self._fechar()
        if self.chamou:
            stop = "tool_use"
        elif self.motivo == "MAX_TOKENS":
            stop = "max_tokens"
        elif self.motivo in RECUSA:
            stop = "refusal"
        else:
            stop = "end_turn"
        out.append(_ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                         "usage": self._uso(True)}))
        out.append(_ev("message_stop", {"type": "message_stop"}))
        return out


class _Fluxo(httpx2.AsyncByteStream):
    def __init__(self, resp: httpx2.Response, modelo: str):
        self.resp, self.modelo = resp, modelo

    async def __aiter__(self):
        t = Tradutor(self.modelo)
        try:
            async for linha in self.resp.aiter_lines():
                if not linha.startswith("data:"):
                    continue
                dado = linha[5:].strip()
                if not dado or dado == "[DONE]":
                    continue
                try:
                    d = json.loads(dado)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("error"):
                    err = d["error"] if isinstance(d["error"], dict) else {"message": str(d["error"])}
                    yield _ev("error", {"type": "error", "error": {"type": "api_error", "message": str(err.get("message", ""))[:300]}})
                    return
                for b in t.pedaco(d if isinstance(d, dict) else {}):
                    yield b
            for b in t.fim():
                yield b
        finally:
            await self.resp.aclose()

    async def aclose(self):
        await self.resp.aclose()


# ---------------- o transporte ----------------
def _erro(status: int, mensagem: str) -> httpx2.Response:
    tipo = TIPOS_ERRO.get(status, "api_error" if status >= 500 else "invalid_request_error")
    return httpx2.Response(status, headers={"x-cerebro": "gemini"},
                           json={"type": "error", "error": {"type": tipo, "message": mensagem[:500]}})


def _mensagem_vertex(texto: str) -> str:
    try:
        d = json.loads(texto)
        d = d[0] if isinstance(d, list) and d else d
        return str(((d or {}).get("error") or {}).get("message") or texto)
    except (ValueError, AttributeError):
        return texto


def cliente_vertex() -> httpx2.AsyncClient:
    """Cliente HTTP de saída para o Vertex (respeita o proxy do ambiente). Os testes trocam esta função por um servidor falso."""
    return httpx2.AsyncClient(timeout=httpx2.Timeout(600.0, connect=20.0))


class TransporteGemini(httpx2.AsyncBaseTransport):
    """Servidor da Messages API que responde com o Gemini. A fila de modelos é a do cérebro (gemini_vertex.modelos), do mais forte
    ao mais fraco, e o descanso é o MESMO da direção (CerebroGemini._descanso e _fora_do_ar): o que está morto para um está para
    o outro. 404, 400 "unsupported", 429 e 5xx passam ao próximo (21/12: antes 429 e 5xx derrubavam o turno no primeiro da fila,
    e o processo ficava preso no último modelo que tinha respondido). Modelo fixo vai primeiro; sem resposta dele, a fila assume."""

    _melhor: str | None = None                 # informativo: o último que respondeu (a ordem é sempre a da fila)

    def __init__(self, cfg=None, *, chave: str | None = None, fila=None, fixo: str | None = None, cliente=None):
        self.chave = (os.environ.get("EDITOR_VERTEX_KEY", "") if chave is None else chave).strip()
        self.fixo = escolha.modelo_conversa_gemini(cfg) if fixo is None else fixo
        self.fila = tuple(fila) if fila else gemini_vertex.modelos(cfg)
        self._http = cliente or cliente_vertex()

    def candidatos(self) -> list[str]:
        G = gemini_vertex.CerebroGemini
        agora = time.monotonic()
        fila = list(self.fila)
        base = [m for m in fila if G._fora_do_ar.get(m, 0.0) <= agora] or fila
        vivos = [m for m in base if G._descanso.get(m, 0.0) <= agora]
        ordem = vivos + sorted((m for m in base if m not in vivos), key=lambda m: G._descanso.get(m, 0.0))
        if not self.fixo:
            return ordem
        resto = [m for m in ordem if m != self.fixo]
        return resto + [self.fixo] if G._descanso.get(self.fixo, 0.0) > agora and resto else [self.fixo] + resto

    @staticmethod
    def _corpo_para(g: dict, modelo: str, pedido: str | None) -> dict:
        """O corpo deste modelo: o nível de raciocínio pedido, sem passar do que ele aceita (fora da tabela: sem o campo)."""
        tc = g["generationConfig"].get("thinkingConfig")
        if tc is None:
            return g
        nivel = gemini_vertex.limitar_nivel(modelo, pedido)
        if tc.get("thinkingLevel") == nivel or (nivel is None and "thinkingLevel" not in tc):
            return g
        g = copy.deepcopy(g)
        if nivel:
            g["generationConfig"]["thinkingConfig"]["thinkingLevel"] = nivel
        else:
            g["generationConfig"]["thinkingConfig"].pop("thinkingLevel", None)
        return g

    async def _abrir(self, modelo: str, g: dict) -> httpx2.Response:
        req = self._http.build_request("POST", f"{BASE}{modelo}:streamGenerateContent", params={"alt": "sse"},
                                       headers={"x-goog-api-key": self.chave, "content-type": "application/json"},
                                       content=json.dumps(g, ensure_ascii=False).encode())
        return await self._http.send(req, stream=True)

    def _limpo(self, texto: str) -> str:
        return texto.replace(self.chave, "***") if self.chave else texto

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if not request.url.path.rstrip("/").endswith("/v1/messages"):
            return _erro(404, "o tradutor do Gemini só atende /v1/messages")
        if not self.chave:
            return _erro(401, "falta EDITOR_VERTEX_KEY no servidor")
        try:
            corpo = json.loads(await request.aread())
        except ValueError:
            return _erro(400, "corpo inválido")
        g0 = traduzir_pedido(corpo)
        pedido = (g0["generationConfig"].get("thinkingConfig") or {}).get("thinkingLevel")
        G = gemini_vertex.CerebroGemini
        ultimo: tuple[int, str] | None = None
        for modelo in self.candidatos():
            for _ in range(2):
                g = self._corpo_para(g0, modelo, pedido)
                resp = await self._abrir(modelo, g)
                if resp.status_code == 200:
                    if not self.fixo:
                        type(self)._melhor = modelo
                    G._descanso.pop(modelo, None)
                    G._fora_do_ar.pop(modelo, None)
                    return httpx2.Response(200, headers={"content-type": "text/event-stream", "x-cerebro": "gemini"},
                                           stream=_Fluxo(resp, modelo))
                texto = self._limpo((await resp.aread()).decode(errors="replace"))
                await resp.aclose()
                baixo = texto.lower()
                tc = g["generationConfig"].get("thinkingConfig") or {}
                if resp.status_code == 400 and "thinking" in baixo and "thinkingLevel" in tc:
                    G._sem_pensar.add(modelo)            # o modelo não aceita este nível: vai sem nível (o padrão dele), e fica lembrado
                    continue
                break
            ultimo = (resp.status_code, texto)
            st = resp.status_code
            fora = st == 404 or (st == 400 and ("unsupported" in baixo or "not supported" in baixo))
            if fora or st == 429 or st in (500, 502, 503, 504):
                agora = time.monotonic()
                if st == 429:
                    G._descanso[modelo] = agora + gemini_vertex.COOLDOWN_429_S
                elif fora and modelo != self.fixo:
                    G._fora_do_ar[modelo] = agora + gemini_vertex.COOLDOWN_FORA_S
                log.info("conversa no Gemini: %s indisponível (HTTP %s); tentando o próximo", modelo, st)
                if type(self)._melhor == modelo:
                    type(self)._melhor = None
                continue
            break
        if ultimo is None:
            return _erro(503, "nenhum modelo Gemini na fila")
        st, texto = ultimo
        log.warning("conversa no Gemini: HTTP %s", st)
        return _erro(st, "Gemini: " + _mensagem_vertex(texto))

    async def aclose(self) -> None:
        await self._http.aclose()


def cliente(cfg=None, *, transporte: httpx2.AsyncBaseTransport | None = None):
    """AsyncAnthropic que conversa com o Gemini (o laço não sabe a diferença)."""
    http = httpx2.AsyncClient(transport=transporte or TransporteGemini(cfg), timeout=httpx2.Timeout(600.0, connect=20.0))
    return anthropic.AsyncAnthropic(api_key="gemini", base_url=f"http://{HOST}", http_client=http, max_retries=2)


# ---------------- Claude com reserva no Gemini ----------------
def sem_credito(status: int, texto: str) -> bool:
    """A resposta do Claude é de falta de crédito (402, ou 400/403 com a mensagem de saldo/cobrança)?"""
    return escolha.sem_credito(status, texto)


class ClienteClaudeComReserva(anthropic.DefaultAsyncHttpxClient):
    """Cliente HTTP do Claude que, se a Anthropic responder "sem crédito", refaz a MESMA chamada no Gemini e marca o processo
    (escolha.marcar_claude_sem_credito): as próximas vão direto ao Gemini. Capítulo que já tem pensamento do Gemini fica no
    Gemini (a assinatura dele não vale no Claude)."""

    def __init__(self, cfg=None, *, transporte: httpx2.AsyncBaseTransport | None = None, **kw):
        super().__init__(**kw)
        self._cfg = cfg
        self._gem = transporte

    def _gemini(self) -> httpx2.AsyncBaseTransport:
        if self._gem is None:
            self._gem = TransporteGemini(self._cfg)
        return self._gem

    async def _pelo_gemini(self, request: httpx2.Request) -> httpx2.Response:
        resp = await self._gemini().handle_async_request(request)
        resp.request = request
        return resp

    async def send(self, request: httpx2.Request, **kw) -> httpx2.Response:
        try:
            bruto = request.content or b""
        except httpx2.RequestNotRead:
            bruto = b""
        if escolha.claude_sem_credito() or PREFIXO_SIG.encode() in bruto:
            return await self._pelo_gemini(request)
        resp = await super().send(request, **kw)
        if resp.status_code in (400, 402, 403):
            corpo = await resp.aread()
            if sem_credito(resp.status_code, corpo.decode(errors="replace")):
                await resp.aclose()
                escolha.marcar_claude_sem_credito()
                log.warning("conversa: o Claude respondeu sem crédito (HTTP %s); a conversa passa para o Gemini", resp.status_code)
                return await self._pelo_gemini(request)
        return resp

    async def aclose(self) -> None:
        if self._gem is not None:
            try:
                await self._gem.aclose()
            except Exception:  # noqa: BLE001
                pass
        await super().aclose()
