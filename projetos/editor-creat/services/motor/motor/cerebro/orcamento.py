"""Orçamento de tokens e custo por chamada (ARQUITETURA.md §7).

Estimativa sem rede: len(texto)/3.5 (pt-BR). Com chave, o cérebro anthropic confirma com messages.count_tokens.
Preços (US$ por milhão de tokens, tabela de 03/11/2026 da skill claude-api): leitura de cache cobrada à parte.
Modo rápido (`speed: "fast"`, EDITOR_ANTHROPIC_SPEED): a mesma chamada custa FATOR_RAPIDO vezes a tabela (Opus 5.5 a US$ 8/40
e Fable 5.2 a US$ 16/80 por milhão, skill claude-api, conferida em 01/12/2026). Aplicar o fator também ao cache é
suposição da casa (a página só dá entrada e saída): o livro de gastos erra para cima, nunca para baixo.
"""
from __future__ import annotations

import json
import math

CARACTERES_POR_TOKEN = 3.5
PRECOS = {  # modelo: (entrada, saida, leitura_cache, escrita_cache_5min, escrita_cache_1h)
    # escrita de 1 h = 2x a entrada (skill claude-api, prompt-caching); Opus 5 e Haiku 5.5 calculados pelo multiplicador
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00, 8.00),
    "claude-opus-5": (5.00, 25.00, 0.50, 6.25, 10.00),       # fallback do servidor pode responder com ele
    "claude-opus-4-8": (5.00, 25.00, 0.50, 6.25, 10.00),     # outro alvo do fallback do servidor (skill claude-api)
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50, 4.00),
    # Fable 5.2 (estudo da casa de 01/12/2026 e skill claude-api): US$ 8 / 40, cache lido 0,20; escrita 5 min 1,25x e 1 h 2x.
    # Sem esta linha o PRECOS.get caía no preço do Opus 5.5 e o livro registrava metade do gasto.
    "claude-fable-5-2": (8.00, 40.00, 0.20, 10.00, 16.00),
}
FATOR_RAPIDO = 2.0        # speed "fast": 2x a tabela padrão (Opus 5.5 e Fable 5.2)
LIMITE_PROMPT = 22000     # sistema + memória + catálogo + pedido (aceite B)
LIMITE_DIRECAO = 4000     # direção serializada


def estimar_tokens(texto: str) -> int:
    return int(math.ceil(len(texto) / CARACTERES_POR_TOKEN))


def tokens_json(obj) -> int:
    return estimar_tokens(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def _linha_gemini(modelo: str) -> tuple:
    """Gemini (conversa e direção pelo Vertex, 09/12): o preço vem de gemini_vertex.precos (tabela paga, com a troca datada do
    3.8 Flash). O Vertex não cobra escrita de cache; a leitura de cache implícito vai pelo preço CHEIO da entrada (o desconto
    não foi conferido: o livro erra para cima, nunca para baixo)."""
    from motor.cerebro import gemini_vertex
    pe, ps = gemini_vertex.precos(modelo)
    return (pe, ps, pe, pe, pe)


def registrar_gemini() -> None:
    """Põe as linhas do Gemini em PRECOS (o teto da conversa e a conta escrita dos passos leem a tabela direto)."""
    try:
        from motor.cerebro import gemini_vertex
        for m in gemini_vertex.PRECOS_GEMINI:
            PRECOS.setdefault(m, _linha_gemini(m))
    except (ImportError, AttributeError):        # gemini_vertex ainda carregando (import circular): fica para a próxima chamada
        pass


def precos_modelo(modelo: str) -> tuple:
    """(entrada, saída, leitura de cache, escrita 5 min, escrita 1 h) em US$ por milhão. Fora da tabela: o preço do Opus 5.5."""
    if str(modelo or "").startswith("gemini-"):
        registrar_gemini()
        return _linha_gemini(modelo)
    return PRECOS.get(modelo, PRECOS["claude-opus-5-5"])


def custo_usd(modelo: str, entrada: int, saida: int, cache_lido: int = 0, cache_escrito: int = 0, cache_escrito_1h: int = 0,
              speed: str | None = None) -> float:
    """cache_escrito: tokens gravados no cache de 5 min; cache_escrito_1h: gravados no de 1 h (cobrados à parte).
    speed="fast": modo rápido, FATOR_RAPIDO vezes a tabela."""
    pe, ps, pc, pw, pw1 = precos_modelo(modelo)
    fator = FATOR_RAPIDO if speed == "fast" else 1.0
    return round(fator * (entrada * pe + saida * ps + cache_lido * pc + cache_escrito * pw + cache_escrito_1h * pw1) / 1e6, 5)


def uso(modelo: str, *, entrada: int, saida: int, cache_lido: int = 0, cache_escrito: int = 0, estimado: bool = False,
        cache_escrito_1h: int = 0, speed: str | None = None, **extra) -> dict:
    d = {"modelo": modelo, "entrada": entrada, "entrada_cache": cache_lido, "cache_escrito": cache_escrito, "saida": saida,
         "custo_usd": custo_usd(modelo, entrada, saida, cache_lido, cache_escrito, cache_escrito_1h, speed=speed), "estimado": estimado}
    if cache_escrito_1h:
        d["cache_escrito_1h"] = cache_escrito_1h
    if speed == "fast":
        d["speed"] = "fast"
    d.update(extra)
    return d


def somar(usos: list[dict]) -> dict:
    tot = {"entrada": 0, "entrada_cache": 0, "cache_escrito": 0, "saida": 0, "custo_usd": 0.0, "chamadas": len(usos)}
    for u in usos:
        for k in ("entrada", "entrada_cache", "cache_escrito", "saida"):
            tot[k] += int(u.get(k, 0) or 0)
        tot["custo_usd"] = round(tot["custo_usd"] + float(u.get("custo_usd", 0) or 0), 5)
    return tot


registrar_gemini()
