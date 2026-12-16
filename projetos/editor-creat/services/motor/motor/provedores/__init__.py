"""Fábrica de provedores. Cada frente implementa os seus módulos; aqui só se escolhe pelo nome efetivo."""
from __future__ import annotations

import importlib

# tipo -> nome efetivo -> "modulo:Classe"
MAPA = {
    "armazenamento": {"local": "motor.provedores.armazenamento_local:ArmazenamentoLocal",
                      "r2": "motor.provedores.armazenamento_r2:ArmazenamentoR2"},
    "transcricao": {"faster-whisper": "motor.provedores.transcricao_fw:FasterWhisper",
                    "parakeet": "motor.provedores.transcricao_parakeet:Parakeet",
                    # 16/12 (onda 6): Whisper com o Parakeet (onnx-asr) de segunda opinião; sem o Parakeet, é o Whisper de sempre
                    "faster-whisper+parakeet": "motor.provedores.segunda_opiniao:WhisperComSegundaOpiniao",
                    # 16/12 (fechamento): sem onnx-asr ou sem o modelo, cai para o faster-whisper (nunca quebra a análise)
                    "parakeet-onnx": "motor.provedores.segunda_opiniao:parakeet_ou_whisper",
                    "scribe": "motor.provedores.transcricao_scribe:Scribe"},
    "visao": {"local": "motor.provedores.visao_local:VisaoLocal",
              "claude-leve": "motor.provedores.visao_claude:VisaoClaude",
              "gemini": "motor.provedores.visao_gemini:VisaoGemini",
              "vertex": "motor.provedores.visao_vertex:VisaoVertex"},
    "cerebro": {"fixture": "motor.cerebro.fixture:CerebroFixture",
                "anthropic": "motor.cerebro.anthropic_api:CerebroAnthropic",
                "gemini": "motor.cerebro.gemini_vertex:CerebroGemini",
                "sessao": "motor.cerebro.sessao:CerebroSessao"},
    "render": {"cpu": "motor.provedores.render_cpu:RenderCPU",
               "modal": "motor.provedores.render_modal:RenderModal"},
    "publicacao": {"nenhuma": "motor.provedores.publicacao:Nenhuma",
                   "metricool": "motor.provedores.publicacao:Metricool",
                   "meta": "motor.provedores.publicacao:Meta"},
}


def provedor(tipo: str, cfg):
    if tipo == "cerebro":                                # 03/12: o dono troca o cérebro na tela Sistema (cerebro/escolha.py)
        from motor.cerebro import escolha
        tela = escolha.cerebro_efetivo(cfg)
        import dataclasses
        if tela and tela != getattr(cfg, "cerebro", None):
            cfg = dataclasses.replace(cfg, cerebro=tela)
        mc = escolha.modelo_claude(cfg)
        if tela == "anthropic" and mc:
            cfg = dataclasses.replace(cfg, modelo_direcao=mc)
    nome = cfg.provedor_efetivo(tipo)
    mod, cls = MAPA[tipo][nome].split(":")
    return getattr(importlib.import_module(mod), cls)(cfg)


def armazenamento_de(cfg):
    """Armazenamento ainda não implementado (frente A em andamento) -> None; etapas que precisam dele falham com aviso."""
    try:
        return provedor("armazenamento", cfg)
    except ModuleNotFoundError:
        return None
