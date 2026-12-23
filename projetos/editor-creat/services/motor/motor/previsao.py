"""A que horas o filme sai (23/12, telas do lápis): só pelo tempo medido nos filmes que este editor já entregou.

`projetos.dados["medidas"][versão].etapas` guarda quanto cada etapa levou, da entrada na fila ao fim (pipeline.fechar_relogio). Filme
novo se compara com filme novo; refeito (sem organizar o material de novo), com refeito. Com menos de 3 filmes medidos, na leitura
do material (depende do tamanho dele), parado ou passando do tempo que 8 em cada 10 levaram: sem previsão. Nunca um tempo padrão.
"""
from __future__ import annotations

import json
import math
import statistics
import time

ETAPAS = ("catalogo", "direcao", "portao", "montagem", "qa", "entrega")
ANDANDO = ("catalogando", "dirigindo", "montando", "conferindo")
AMOSTRAS_MIN, AMOSTRAS_MAX = 3, 12
PISO_S = 60.0


def _soma(etapas: dict | None) -> float:
    total = 0.0
    for e in ETAPAS:
        x = (etapas or {}).get(e)
        try:
            total += float((x or {}).get("s") or 0) if isinstance(x, dict) else 0.0
        except (TypeError, ValueError):
            continue
    return total


def falta(amostras: list[float], feito: float) -> float | None:
    """Segundos que faltam: a mediana; passou dela, o tempo de 8 em cada 10; passou desse também, não se sabe."""
    if len(amostras) < AMOSTRAS_MIN:
        return None
    ordem = sorted(amostras)
    p80 = ordem[min(len(ordem) - 1, math.ceil(0.8 * len(ordem)) - 1)]
    for alvo in (statistics.median(ordem), p80):
        if alvo - feito >= PISO_S:
            return alvo - feito
    return None


def amostras(con, novo: bool) -> list[float]:
    """Os tempos das últimas entregas (de qualquer projeto) do mesmo tipo: filme novo ou refeito."""
    medidas = []
    for r in con.execute("SELECT json_extract(dados, '$.medidas') m FROM projetos WHERE json_extract(dados, '$.medidas') IS NOT NULL "
                         "ORDER BY atualizado DESC LIMIT 60"):
        try:
            medidas += [m for m in json.loads(r["m"] or "{}").values() if isinstance(m, dict) and isinstance(m.get("etapas"), dict)]
        except (ValueError, AttributeError):
            continue
    iguais = sorted((m for m in medidas if ("catalogo" in m["etapas"]) == novo and _soma(m["etapas"]) > 0),
                    key=lambda m: str(m.get("entregue") or ""), reverse=True)
    return [_soma(m["etapas"]) for m in iguais[:AMOSTRAS_MAX]]


def do_projeto(con, pid: str, estado: str, dados: dict, agora: float | None = None) -> dict | None:
    """{"pronto_em", "falta_min", "amostras"} ou None quando não dá para dizer com verdade."""
    if estado not in ANDANDO:
        return None
    agora = float(agora if agora is not None else time.time())
    job = con.execute(f"SELECT etapa, atualizado FROM jobs WHERE projeto=? AND etapa IN ({','.join('?' * len(ETAPAS))}) "
                      "AND estado IN ('pendente','rodando') ORDER BY estado='rodando' DESC, atualizado DESC LIMIT 1", (pid, *ETAPAS)).fetchone()
    if job is None:
        return None
    r = dados.get("relogio") if isinstance(dados.get("relogio"), dict) else {}
    etapas = {} if r.get("fechado") else (r.get("etapas") or {})
    novo = "catalogo" in etapas or job["etapa"] == "catalogo"
    feito = _soma(etapas) + max(0.0, agora - float(job["atualizado"] or agora))
    lista = amostras(con, novo)
    s = falta(lista, feito)
    if s is None:
        return None
    return {"pronto_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(agora + s)), "falta_min": max(1, round(s / 60)), "amostras": len(lista)}
