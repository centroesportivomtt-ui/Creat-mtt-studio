"""Preços e modos do estudo de 01/12/2026: Fable 5.2 no orçamento, modo rápido do Claude e tabela do Gemini (sem rede)."""
import datetime
import types

import pytest

anthropic = pytest.importorskip("anthropic")
try:
    import httpx
except ModuleNotFoundError:      # versões novas do SDK usam httpx2
    import httpx2 as httpx

from motor.cerebro import anthropic_api as A
from motor.cerebro import gemini_vertex as G
from motor.cerebro import orcamento


# ---------- orçamento
def test_orcamento_fable_5_2_tem_preco_proprio():
    assert orcamento.PRECOS["claude-fable-5-2"] == (8.00, 40.00, 0.20, 10.00, 16.00)
    # 1 M de entrada + 1 M de saída: 48 (antes caía no Opus 5.5 e registrava 24, metade do gasto)
    assert orcamento.custo_usd("claude-fable-5-2", 1_000_000, 1_000_000) == 48.0
    assert orcamento.custo_usd("claude-fable-5-2", 0, 0, cache_lido=1_000_000, cache_escrito=1_000_000, cache_escrito_1h=1_000_000) == 26.2


def test_orcamento_modo_rapido_custa_o_dobro():
    normal = orcamento.uso("claude-opus-5-5", entrada=1000, saida=500)
    rapido = orcamento.uso("claude-opus-5-5", entrada=1000, saida=500, speed="fast")
    assert rapido["custo_usd"] == pytest.approx(2 * normal["custo_usd"]) and rapido["speed"] == "fast" and "speed" not in normal
    assert orcamento.custo_usd("claude-opus-5-5", 1_000_000, 1_000_000, speed="fast") == 48.0      # 8 + 40 (página: US$ 8/40)
    assert orcamento.custo_usd("claude-fable-5-2", 1_000_000, 1_000_000, speed="fast") == 96.0     # 16 + 80
    assert orcamento.custo_usd("claude-opus-5-5", 1000, 0, speed="standard") == orcamento.custo_usd("claude-opus-5-5", 1000, 0)


# ---------- anthropic: speed "fast"
class _St:
    def __init__(self, speed=None):
        self.speed = speed

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        u = types.SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0, cache_creation_input_tokens=0,
                                  speed=self.speed)
        return types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="{}")], usage=u,
                                     model="claude-opus-5-5")


def _cerebro(monkeypatch, valor, respostas):
    if valor is None:
        monkeypatch.delenv("EDITOR_ANTHROPIC_SPEED", raising=False)
    else:
        monkeypatch.setenv("EDITOR_ANTHROPIC_SPEED", valor)
    c = A.CerebroAnthropic.__new__(A.CerebroAnthropic)
    c._anthropic = anthropic
    c.cfg = types.SimpleNamespace(modelo_direcao="claude-opus-5-5", modelo_leve="claude-haiku-5-5")
    c.speed = A.velocidade()
    enviados = []

    def stream(**kw):
        enviados.append(kw)
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    api = types.SimpleNamespace(stream=stream)
    c.cli = types.SimpleNamespace(beta=types.SimpleNamespace(messages=api), messages=api)
    return c, enviados


CORPO = {"system": [{"type": "text", "text": "s"}], "messages": [{"role": "user", "content": [{"type": "text", "text": "p"}]}]}


def test_anthropic_speed_fast_vai_no_topo_e_custa_o_dobro(monkeypatch):
    c, env = _cerebro(monkeypatch, "fast", [_St("fast")])
    _, uso = c._chamar_uma("claude-opus-5-5", "high", CORPO, None, 4000, estrito=False)
    assert env[0]["speed"] == "fast" and env[0]["fallbacks"] == "default"
    assert uso["speed"] == "fast" and uso["custo_usd"] == orcamento.custo_usd("claude-opus-5-5", 1000, 500, speed="fast")


def test_anthropic_speed_so_nos_modelos_que_aceitam(monkeypatch):
    c, env = _cerebro(monkeypatch, "fast", [_St(), _St()])
    c._chamar_uma("claude-haiku-5-5", "low", CORPO, None, 4000, estrito=False)       # leve: Haiku não tem modo rápido
    c._chamar_uma("claude-opus-5", "high", CORPO, None, 4000, estrito=False)         # Opus 5 só em prévia com beta: fica de fora
    assert all("speed" not in kw for kw in env)


@pytest.mark.parametrize("valor", [None, "", "standard", "rapido"])
def test_anthropic_sem_fast_nao_manda_speed(monkeypatch, valor):
    c, env = _cerebro(monkeypatch, valor, [_St()])
    _, uso = c._chamar_uma("claude-opus-5-5", "high", CORPO, None, 4000, estrito=False)
    assert "speed" not in env[0] and "speed" not in uso


def test_anthropic_fast_sem_limite_refaz_em_velocidade_normal(monkeypatch):
    rq = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    erro = anthropic.RateLimitError("fast mode rate limit", response=httpx.Response(429, request=rq), body=None)
    c, env = _cerebro(monkeypatch, "fast", [erro, _St("standard")])
    _, uso = c._chamar_uma("claude-fable-5-2", "high", CORPO, None, 4000, estrito=False)
    assert env[0]["speed"] == "fast" and "speed" not in env[1] and "speed" not in uso


def test_anthropic_429_sem_fast_sobe(monkeypatch):
    rq = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    erro = anthropic.RateLimitError("limite", response=httpx.Response(429, request=rq), body=None)
    c, env = _cerebro(monkeypatch, None, [erro])
    with pytest.raises(anthropic.RateLimitError):
        c._chamar_uma("claude-opus-5-5", "high", CORPO, None, 4000, estrito=False)
    assert len(env) == 1


# ---------- gemini
def test_gemini_precos_do_estudo_e_virada_de_2027():
    assert G.precos("gemini-3.8-flash", datetime.date(2026, 12, 31)) == (0.75, 3.75)
    assert G.precos("gemini-3.8-flash", datetime.date(2027, 1, 1)) == (1.50, 7.50)
    assert G.precos("gemini-4-argon") == (4.00, 20.00)
    assert G.precos("modelo-que-nao-existe") == G.PRECO_DESCONHECIDO == max(G.PRECOS_GEMINI.values())


def test_gemini_lista_sem_ids_inexistentes():
    for fora in ("gemini-4-pro", "gemini-3.8-pro", "gemini-3.5-pro"):
        assert fora not in G.MODELOS and fora not in G.PRECOS_GEMINI
    # 03/12: o mais forte primeiro (Carbon, liberação pedida ao Google; 404 hoje = passa para o Argon na mesma chamada)
    assert G.MODELOS[:2] == ("gemini-4-carbon", "gemini-4-argon") and "gemini-3.1-pro-preview" in G.MODELOS
    assert all(m in G.PRECOS_GEMINI for m in G.MODELOS)                 # todo modelo da cascata tem preço na tabela


def test_gemini_uso_cobra_pela_data(monkeypatch):
    import io
    import json

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setenv("EDITOR_VERTEX_MODELO", "gemini-3.8-flash")
    corpo = {"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 1_000_000, "candidatesTokenCount": 1_000_000}}
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: _Resp(json.dumps(corpo).encode()))
    monkeypatch.setattr(G, "_hoje", lambda: datetime.date(2026, 12, 31))
    _, uso = G.CerebroGemini()._gerar(None, ["oi"], json_saida=False)
    assert uso["custo_usd"] == 4.5                                       # 0,75 + 3,75 até 31/12/2026
    monkeypatch.setattr(G, "_hoje", lambda: datetime.date(2027, 1, 2))
    _, uso = G.CerebroGemini()._gerar(None, ["oi"], json_saida=False)
    assert uso["custo_usd"] == 9.0                                       # 1,50 + 7,50 a partir de 01/01/2027
