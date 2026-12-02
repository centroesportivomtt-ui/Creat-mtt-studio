"""Ouvido GPU (02/12): usa o serviço quando há URL e token; qualquer falha volta para o faster-whisper local."""
import io
import json
import types

from motor.provedores import transcricao_gpu as G


def _cfg():
    return types.SimpleNamespace(whisper_modelo="small", threads=1)


def test_usa_o_servico(monkeypatch, tmp_path):
    wav = tmp_path / "a.wav"; wav.write_bytes(b"RIFF")
    monkeypatch.setenv("OUVIDO_GPU_URL", "https://exemplo.run.app/"); monkeypatch.setenv("OUVIDO_GPU_TOKEN", "t")
    visto = {}

    def falso(req, timeout):
        visto["url"], visto["tok"] = req.full_url, req.get_header("X-ouvido-token")
        return io.BytesIO(json.dumps({"segmentos": [{"s": 0, "e": 1, "texto": "oi", "palavras": []}]}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", falso)
    r = G.OuvidoGPU(_cfg()).transcrever(wav)
    assert r["provedor"] == "ouvido-gpu" and r["segmentos"][0]["texto"] == "oi"
    assert visto["url"].startswith("https://exemplo.run.app/transcrever?") and visto["tok"] == "t"


def test_falha_volta_para_o_local(monkeypatch, tmp_path):
    wav = tmp_path / "a.wav"; wav.write_bytes(b"RIFF")
    monkeypatch.setenv("OUVIDO_GPU_URL", "https://exemplo.run.app"); monkeypatch.setenv("OUVIDO_GPU_TOKEN", "t")

    def quebra(req, timeout):
        raise OSError("rede")
    monkeypatch.setattr(G.urllib.request, "urlopen", quebra)
    p = G.OuvidoGPU(_cfg())
    monkeypatch.setattr(p._reserva, "transcrever", lambda wav, **k: {"provedor": "faster-whisper", "segmentos": []})
    assert p.transcrever(wav)["provedor"] == "faster-whisper"


def test_sem_token_o_editor_usa_o_local(monkeypatch):
    from motor.config import Config
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "gpu"); monkeypatch.delenv("OUVIDO_GPU_TOKEN", raising=False)
    assert Config().provedor_efetivo("transcricao") == "faster-whisper"
    monkeypatch.setenv("OUVIDO_GPU_TOKEN", "t")
    assert Config().provedor_efetivo("transcricao") == "gpu"


def test_runpod(monkeypatch, tmp_path):
    wav = tmp_path / "a.wav"
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", "-ar", "16000", str(wav)], check=True)
    monkeypatch.setenv("RUNPOD_ENDPOINT_ID", "e1"); monkeypatch.setenv("RUNPOD_API_KEY", "k")
    resp = {"status": "COMPLETED", "output": {"segments": [{"start": 0.0, "end": 1.0, "text": " oi tudo", "avg_logprob": -0.1}],
                                             "word_timestamps": [{"word": " oi", "start": 0.0, "end": 0.4},
                                                                 {"word": " tudo", "start": 0.5, "end": 0.9}]}}
    visto = {}

    def falso(req, timeout):
        visto["url"], visto["auth"] = req.full_url, req.get_header("Authorization")
        visto["corpo"] = json.loads(req.data)
        return io.BytesIO(json.dumps(resp).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", falso)
    r = G.OuvidoGPU(_cfg()).transcrever(wav)
    assert visto["url"] == "https://api.runpod.ai/v2/e1/runsync" and visto["auth"] == "Bearer k"
    assert visto["corpo"]["input"]["model"] == "large-v3" and visto["corpo"]["input"]["audio_base64"]
    assert r["segmentos"][0]["palavras"] == [[0.0, 0.4, "oi", 0.9], [0.5, 0.9, "tudo", 0.9]]
    from motor.config import Config
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "gpu"); monkeypatch.delenv("OUVIDO_GPU_TOKEN", raising=False)
    assert Config().provedor_efetivo("transcricao") == "gpu"
