"""Ouvido GPU da creat.MTT: transcrição faster-whisper large-v3 em GPU NVIDIA L4 (Google Cloud Run, escala a zero).

O editor (Railway, só CPU) manda o WAV e recebe o mesmo formato do provedor local `transcricao_fw`
(segmentos com palavras [s, e, palavra, conf]). Mesmas regras do local: sem VAD, condition_on_previous_text=False,
temperatura 0, sem hotwords por padrão. Na GPU: float16 e beam 5 (qualidade máxima; na CPU o editor usa beam 1).

Segurança: cabeçalho X-Ouvido-Token igual à variável OUVIDO_TOKEN (vinda do Secret Manager). Sem token configurado,
o serviço recusa tudo.
"""
from __future__ import annotations

import hmac
import math
import os
import subprocess
import tempfile
import threading
import time

import numpy as np
from fastapi import FastAPI, Header, HTTPException, Request

MODELO = os.environ.get("OUVIDO_MODELO", "large-v3")
app = FastAPI()
_trava = threading.Lock()
_modelo = None


def modelo():
    global _modelo
    with _trava:
        if _modelo is None:
            from faster_whisper import WhisperModel
            _modelo = WhisperModel(os.environ.get("OUVIDO_CAMINHO_MODELO", MODELO), device="cuda", compute_type="float16")
        return _modelo


def ler_16k(caminho: str) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", caminho, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def conferir(token: str | None):
    esperado = os.environ.get("OUVIDO_TOKEN", "")
    if not esperado or not token or not hmac.compare_digest(esperado, token):
        raise HTTPException(status_code=401, detail="token inválido")


@app.get("/saude")
def saude():
    return {"ok": True, "modelo": MODELO, "carregado": _modelo is not None}


@app.post("/transcrever")
async def transcrever(request: Request, idioma: str = "pt", palavras: int = 1, beam: int = 5,
                      prompt: str | None = None, no_repeat: int = 0,
                      x_ouvido_token: str | None = Header(default=None)):
    conferir(x_ouvido_token)
    corpo = await request.body()
    if not corpo:
        raise HTTPException(status_code=400, detail="sem áudio")
    t0 = time.time()
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        f.write(corpo)
        f.flush()
        audio = ler_16k(f.name)
    extra = {}
    if prompt:
        extra["initial_prompt"] = prompt
    if no_repeat:
        extra["no_repeat_ngram_size"] = int(no_repeat)
    segs, info = modelo().transcribe(audio, language=idioma, task="transcribe", beam_size=max(1, min(10, beam)),
                                     word_timestamps=bool(palavras), vad_filter=False, condition_on_previous_text=False,
                                     temperature=[0.0], **extra)
    out = []
    for s in segs:
        txt = (s.text or "").strip()
        if not txt:
            continue
        ws = [[round(w.start, 2), round(w.end, 2), w.word.strip(), round(float(w.probability), 2)]
              for w in (s.words or []) if w.word.strip()]
        out.append({"s": round(s.start, 2), "e": round(s.end, 2), "texto": txt, "falante": None,
                    "conf": round(math.exp(s.avg_logprob), 2) if s.avg_logprob is not None else None, "palavras": ws})
    return {"provedor": "ouvido-gpu", "modelo": MODELO, "idioma": idioma, "vad": False, "segmentos": out,
            "gpu_s": round(time.time() - t0, 2), "audio_s": round(len(audio) / 16000, 2)}
