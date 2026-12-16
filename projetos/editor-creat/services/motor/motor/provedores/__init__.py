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


# 16/12 (onda 8, ordem do dono: "é para usar tudo"): a transcrição pergunta ao roteador (motor/ferramentas_registro.no_fluxo).
# id do registro -> nome do provedor. O Whisper continua o ouvido principal (nota 8,0 medida); o Parakeet só entra como
# TESTEMUNHA no trecho com música (uso "trecho_com_musica", nota 8,5 medida) quando o onnx-asr e o modelo estão no volume.
ID_TRANSCRICAO = {"faster_whisper": "faster-whisper", "scribe_api": "scribe"}
REGISTRO_DE = {"faster-whisper": ("faster_whisper",), "faster-whisper+parakeet": ("faster_whisper", "parakeet_tdt"),
               "parakeet-onnx": ("parakeet_tdt",), "parakeet": ("parakeet_tdt",), "scribe": ("scribe_api",)}
PISO_TRANSCRICAO = 8.0


def transcricao_no_fluxo(cfg) -> tuple[str, dict]:
    """(nome do provedor de transcrição, decisão). Sem ferramenta nova disponível, ou com o roteador desligado, o nome é o de
    sempre (`cfg.provedor_efetivo`). O que o dono fixou em EDITOR_TRANSCRICAO (qualquer valor diferente do padrão) manda.
    Nunca levanta."""
    antes = cfg.provedor_efetivo("transcricao")
    dec = {"antes": antes, "nome": antes, "porque": "o de sempre", "testemunha": False}
    try:
        if getattr(cfg, "transcricao", "faster-whisper") != "faster-whisper":
            dec["porque"] = "fixado pelo dono em EDITOR_TRANSCRICAO"
            return antes, dec
        from motor import ferramentas_registro as R
        if not R.ligado():
            dec["porque"] = "roteador desligado (EDITOR_ROTEADOR=0)"
            return antes, dec
        e = R.no_fluxo(cfg, "transcricao", PISO_TRANSCRICAO, padrao="faster_whisper")
        nome = ID_TRANSCRICAO.get(e.get("usar"), antes)
        dec.update(porque=e.get("porque") or dec["porque"], escolha=e.get("usar"), avisos=e.get("avisos") or [])
        if nome == "faster-whisper":
            t = R.no_fluxo(cfg, "transcricao", PISO_TRANSCRICAO, padrao="faster_whisper", uso="trecho_com_musica")
            if t.get("usar") == "parakeet_tdt":
                nome = "faster-whisper+parakeet"
                dec.update(testemunha=True, porque_testemunha=t.get("porque"))
        if nome not in MAPA["transcricao"]:
            nome = antes
        dec["nome"] = nome
        return nome, dec
    except Exception as ex:  # noqa: BLE001 - o roteador nunca derruba a análise: fica o provedor de sempre
        dec["erro"] = f"{type(ex).__name__}: {str(ex)[:120]}"
        return antes, dec


def provedor(tipo: str, cfg, nome: str | None = None):
    """`nome` (16/12, onda 8): o nome efetivo já decidido por quem chama (a transcrição pelo roteador); sem ele, o de sempre."""
    if tipo == "cerebro":                                # 03/12: o dono troca o cérebro na tela Sistema (cerebro/escolha.py)
        from motor.cerebro import escolha
        tela = escolha.cerebro_efetivo(cfg)
        import dataclasses
        if tela and tela != getattr(cfg, "cerebro", None):
            cfg = dataclasses.replace(cfg, cerebro=tela)
        mc = escolha.modelo_claude(cfg)
        if tela == "anthropic" and mc:
            cfg = dataclasses.replace(cfg, modelo_direcao=mc)
    nome = nome if nome in MAPA[tipo] else cfg.provedor_efetivo(tipo)
    mod, cls = MAPA[tipo][nome].split(":")
    return getattr(importlib.import_module(mod), cls)(cfg)


def armazenamento_de(cfg):
    """Armazenamento ainda não implementado (frente A em andamento) -> None; etapas que precisam dele falham com aviso."""
    try:
        return provedor("armazenamento", cfg)
    except ModuleNotFoundError:
        return None
