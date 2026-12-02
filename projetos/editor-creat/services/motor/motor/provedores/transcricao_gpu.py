"""Transcrição na GPU. 02/12/2026. Duas rotas, a primeira configurada vale:
1. RunPod Serverless (worker oficial runpod-workers/worker-faster_whisper, MIT): RUNPOD_ENDPOINT_ID + RUNPOD_API_KEY.
   O áudio vai em Opus 48 kb/s (cabe no limite de 10 MB do RunPod para ~25 min de fala) e volta com palavras.
2. Ouvido GPU próprio (Google Cloud Run L4, `services/ouvido-gpu`): OUVIDO_GPU_URL + OUVIDO_GPU_TOKEN (cota do Google
   negada em 02/12 para conta nova; fica pronto para quando liberar).

large-v3 em float16 e beam 5 (qualidade máxima), no mesmo formato do provedor local. Liga com EDITOR_TRANSCRICAO=gpu,
OUVIDO_GPU_URL e OUVIDO_GPU_TOKEN (sem o token, `config.provedor_efetivo` cai no faster-whisper local).
Qualquer falha da GPU (rede, serviço frio demais, 5xx) volta para o faster-whisper local na mesma chamada: o editor nunca
para por causa dela. Custo: Google Cloud do dono (crédito de boas-vindas primeiro), só enquanto ouve.
"""
from __future__ import annotations

import base64
import json
import subprocess
import time
import logging
import math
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
        self.rp_id = os.environ.get("RUNPOD_ENDPOINT_ID", "")
        self.rp_chave = os.environ.get("RUNPOD_API_KEY", "")
        self.modelo = os.environ.get("OUVIDO_GPU_MODELO", "large-v3")
        self._reserva = FasterWhisper(cfg, threads=threads, trabalhadores=trabalhadores)

    def _runpod(self, wav, idioma, palavras, prompt, progresso) -> dict:
        opus = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "48000",
                               "-c:a", "libopus", "-b:a", "48k", "-f", "ogg", "-"], capture_output=True, check=True).stdout
        corpo = {"input": {"audio_base64": base64.b64encode(opus).decode(), "model": self.modelo, "language": idioma,
                           "word_timestamps": bool(palavras), "beam_size": self.beam, "temperature": 0,
                           "temperature_increment_on_fallback": None, "condition_on_previous_text": False,
                           "enable_vad": False, "initial_prompt": prompt}}
        cab = {"Content-Type": "application/json", "Authorization": f"Bearer {self.rp_chave}"}
        base = f"https://api.runpod.ai/v2/{self.rp_id}"
        req = urllib.request.Request(f"{base}/runsync", data=json.dumps(corpo).encode(), headers=cab, method="POST")
        with urllib.request.urlopen(req, timeout=120) as r:
            j = json.loads(r.read())
        fim = time.time() + self.tempo
        while j.get("status") in ("IN_QUEUE", "IN_PROGRESS") and time.time() < fim:
            time.sleep(3)
            with urllib.request.urlopen(urllib.request.Request(f"{base}/status/{j['id']}", headers=cab), timeout=60) as r:
                j = json.loads(r.read())
        if j.get("status") != "COMPLETED":
            raise RuntimeError(f"RunPod: {j.get('status')} {str(j.get('error') or '')[:200]}")
        o = j.get("output") or {}
        if o.get("error"):
            raise RuntimeError(f"RunPod: {o['error']}")
        ws = [[round(w["start"], 2), round(w["end"], 2), (w.get("word") or "").strip(), None]
              for w in (o.get("word_timestamps") or []) if (w.get("word") or "").strip()]
        out = []
        for s in o.get("segments") or []:
            txt = (s.get("text") or "").strip()
            if not txt:
                continue
            a, b = float(s["start"]), float(s["end"])
            lp = s.get("avg_logprob")
            conf = round(math.exp(lp), 2) if lp is not None else 0.9
            # o worker não manda a confiança por palavra: cada palavra herda a do segmento (o resolvedor usa float(w[3]))
            out.append({"s": round(a, 2), "e": round(b, 2), "texto": txt, "falante": None, "conf": conf,
                        "palavras": [[w[0], w[1], w[2], conf] for w in ws if a - 0.01 <= w[0] < b + 0.01]})
        if progresso:
            progresso(1.0)
        return {"provedor": "ouvido-gpu-runpod", "modelo": self.modelo, "idioma": idioma, "vad": False, "segmentos": out}

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas: list[str] | None = None,
                    progresso=None, forcar_dicas: bool = False, no_repeat_ngram_size: int | None = None,
                    lote: bool = False) -> dict:
        try:
            if self.rp_id and self.rp_chave:
                return self._runpod(wav, idioma, palavras, ", ".join(dicas) + "." if forcar_dicas and dicas else None,
                                    progresso)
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
