"""Transcrição na GPU (Ouvido GPU, Google Cloud Run com NVIDIA L4, `services/ouvido-gpu`). 02/12/2026.

large-v3 em float16 e beam 5 (qualidade máxima), no mesmo formato do provedor local. Liga com EDITOR_TRANSCRICAO=gpu,
OUVIDO_GPU_URL e OUVIDO_GPU_TOKEN (sem o token, `config.provedor_efetivo` cai no faster-whisper local).
Qualquer falha da GPU (rede, serviço frio demais, 5xx) volta para o faster-whisper local na mesma chamada: o editor nunca
para por causa dela. Custo: Google Cloud do dono (crédito de boas-vindas primeiro), só enquanto ouve.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import urllib.parse
import urllib.request

from motor.provedores.transcricao_fw import FasterWhisper

log = logging.getLogger("motor.ouvido_gpu")


class OuvidoGPU:
    nome = "gpu"
    concorrente = True      # o serviço atende um por vez (concurrency 1); as chamadas extras esperam a vez no Cloud Run
    aceita_lote = False

    def __init__(self, cfg, *, threads: int | None = None, trabalhadores: int = 1):
        self.cfg = cfg
        self.url = os.environ.get("OUVIDO_GPU_URL", "").rstrip("/")
        self.token = os.environ.get("OUVIDO_GPU_TOKEN", "")
        self.beam = int(os.environ.get("OUVIDO_GPU_BEAM", "5") or 5)
        self.tempo = float(os.environ.get("OUVIDO_GPU_TEMPO_S", "900") or 900)
        self._reserva = FasterWhisper(cfg, threads=threads, trabalhadores=trabalhadores)

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas: list[str] | None = None,
                    progresso=None, forcar_dicas: bool = False, no_repeat_ngram_size: int | None = None,
                    lote: bool = False) -> dict:
        try:
            if not (self.url and self.token):
                raise RuntimeError("OUVIDO_GPU_URL ou OUVIDO_GPU_TOKEN vazio")
            q = {"idioma": idioma, "palavras": int(bool(palavras)), "beam": self.beam}
            if forcar_dicas and dicas:
                q["prompt"] = ", ".join(dicas) + "."
            if no_repeat_ngram_size:
                q["no_repeat"] = int(no_repeat_ngram_size)
            req = urllib.request.Request(f"{self.url}/transcrever?{urllib.parse.urlencode(q)}",
                                         data=pathlib.Path(wav).read_bytes(), method="POST",
                                         headers={"Content-Type": "application/octet-stream", "X-Ouvido-Token": self.token})
            with urllib.request.urlopen(req, timeout=self.tempo) as r:
                out = json.loads(r.read())
            if progresso:
                progresso(1.0)
            out["provedor"] = "ouvido-gpu"
            return out
        except Exception as e:  # noqa: BLE001 - a GPU nunca derruba o editor
            log.warning("ouvido GPU falhou (%s); usando o faster-whisper local", e)
            return self._reserva.transcrever(wav, idioma=idioma, palavras=palavras, dicas=dicas, progresso=progresso,
                                             forcar_dicas=forcar_dicas, no_repeat_ngram_size=no_repeat_ngram_size,
                                             lote=lote)
