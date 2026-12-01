"""ElevenLabs Scribe (PAGO). Desligado sem ELEVENLABS_API_KEY (config.provedor_efetivo cai no faster-whisper).
Ligar só com autorização do dono: cada chamada é cobrada por hora de áudio (com keyterms, +20%). Antes do primeiro áudio de
cliente, o opt-out "Data use" da conta ElevenLabs precisa estar clicado (docs/stack-ferramentas-2026.md, 01/12/2026).

API: POST https://api.elevenlabs.io/v1/speech-to-text (multipart: file, model_id, language_code, timestamps_granularity=word,
diarize=true, tag_audio_events=false, keyterms repetido). Modelo: EDITOR_SCRIBE_MODELO, padrão `scribe_v3` (o mais preciso
para áudio gravado; `scribe_v3_live` é o de tempo real). Conferido em 01/12/2026 em
https://elevenlabs.io/docs/api-reference/speech-to-text/convert e https://elevenlabs.io/docs/capabilities/speech-to-text
(changelog: Scribe v3 lançado em novembro de 2026; a troca do v2 é só o model_id).

Resposta usada: words[] com text, start, end, type (word | spacing | audio_event), speaker_id (speaker_0, speaker_1... até 32)
e logprob (<= 0); language_code no topo. Saída no formato do faster-whisper: segmentos com palavras [s, e, palavra, conf]
(o que `qa.Conferencia.palavras` e o `vozes.dividir` leem) e `falante` por segmento.

QUEM FALA (frente A): o speaker_id do Scribe vira `falante` "F1", "F2"... em ordem de TEMPO DE FALA no arquivo: F1 é quem
mais fala (a voz principal daquele arquivo, o equivalente da voz "A" de `etapas/vozes.py`). O segmento quebra na troca de
falante (`segmentar_palavras`). A voz A/B do catálogo continua vindo de `vozes.rotular` (assinatura CAM++ entre arquivos);
o rótulo F1/F2 do Scribe vale dentro do arquivo, porque o speaker_0 de um arquivo não é o speaker_0 do outro.

Variáveis: ELEVENLABS_API_KEY (obrigatória), EDITOR_SCRIBE_MODELO (scribe_v3), EDITOR_SCRIBE_KEYTERMS (1 = manda as dicas da
casa e do projeto como keyterms, padrão; 0 = não manda e não paga os 20%).
"""
from __future__ import annotations

import json
import logging
import math
import os
import pathlib
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid

from motor.provedores.transcricao_fw import segmentar_palavras

log = logging.getLogger("motor.scribe")

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODELO_PADRAO = "scribe_v3"
# keyterms: até 1000 aceitos, mas acima de 100 cada pedido paga no mínimo 20 s; cada termo com até 50 caracteres e 5 palavras,
# sem < > { } [ ] \ (documentação de 01/12/2026). A casa manda no máximo 99.
KEYTERMS_MAX = 99
KEYTERM_CARACTERES = 50
KEYTERM_PALAVRAS = 5
_PROIBIDOS = set("<>{}[]\\")
CONF_SEM_LOGPROB = 0.9
_IDIOMA_CURTO = {"por": "pt", "eng": "en", "spa": "es"}


def _multipart(campos: list[tuple[str, str]], arquivo: pathlib.Path) -> tuple[bytes, str]:
    """campos: pares (nome, valor); o mesmo nome pode repetir (keyterms)."""
    limite = uuid.uuid4().hex
    partes = []
    for k, v in campos:
        partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="audio.m4a"\r\nContent-Type: audio/mp4\r\n\r\n'.encode())
    partes.append(arquivo.read_bytes())
    partes.append(f"\r\n--{limite}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={limite}"


def keyterms(dicas) -> list[str]:
    """Dicas (nomes da casa e do projeto) -> keyterms válidos para o Scribe: sem repetição (ignora maiúscula), sem
    caractere proibido, até 50 caracteres e 5 palavras cada, no máximo KEYTERMS_MAX. O que não cabe fica de fora."""
    out, vistos = [], set()
    for d in dicas or []:
        t = " ".join(str(d).split())
        if not t or len(t) > KEYTERM_CARACTERES or len(t.split()) > KEYTERM_PALAVRAS or _PROIBIDOS & set(t):
            continue
        if t.lower() in vistos:
            continue
        vistos.add(t.lower())
        out.append(t)
        if len(out) >= KEYTERMS_MAX:
            break
    return out


def _conf(lp) -> float:
    if not isinstance(lp, (int, float)) or isinstance(lp, bool) or math.isnan(lp):
        return CONF_SEM_LOGPROB
    return round(max(0.0, min(1.0, math.exp(min(0.0, float(lp))))), 2)


def rotulos_falantes(palavras: list[dict]) -> dict[str, str]:
    """speaker_id -> "F1", "F2"... por tempo de fala (maior primeiro; empate: quem fala antes). F1 = quem mais fala."""
    tempo: dict[str, float] = {}
    primeiro: dict[str, float] = {}
    for w in palavras:
        sid = w.get("speaker_id")
        if not sid:
            continue
        tempo[sid] = tempo.get(sid, 0.0) + max(0.0, float(w["end"]) - float(w["start"]))
        primeiro.setdefault(sid, float(w["start"]))
    ordem = sorted(tempo, key=lambda s: (-round(tempo[s], 3), primeiro[s]))
    return {sid: f"F{i + 1}" for i, sid in enumerate(ordem)}


def converter_resposta(r: dict, idioma: str, modelo: str) -> dict:
    """Resposta do Scribe -> transcrição no formato da frente A (schema analise.transcricao)."""
    validas = []
    for w in r.get("words") or []:
        if not isinstance(w, dict) or w.get("type", "word") != "word" or not str(w.get("text", "")).strip():
            continue                                   # spacing e audio_event não são fala
        if not isinstance(w.get("start"), (int, float)) or not isinstance(w.get("end"), (int, float)):
            continue                                   # start/end podem vir nulos: palavra sem tempo não vira legenda
        validas.append(w)
    rot = rotulos_falantes(validas)
    ws = [[float(w["start"]), float(max(w["start"], w["end"])), str(w["text"]).strip(), _conf(w.get("logprob")),
           rot.get(w.get("speaker_id"))] for w in validas]
    ws.sort(key=lambda x: (x[0], x[1]))
    detectado = str(r.get("language_code") or "").strip().lower()
    idioma_final = _IDIOMA_CURTO.get(detectado, detectado if len(detectado) == 2 else idioma)
    return {"provedor": "scribe", "modelo": modelo, "idioma": idioma_final, "vad": False, "segmentos": segmentar_palavras(ws)}


class Scribe:
    nome = "scribe"

    def __init__(self, cfg=None):
        self.chave = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not self.chave:
            raise RuntimeError("Scribe desligado: falta ELEVENLABS_API_KEY (transcrição paga; sem ela o motor usa o faster-whisper)")
        self.modelo = os.environ.get("EDITOR_SCRIBE_MODELO", "").strip() or MODELO_PADRAO
        self.usar_keyterms = os.environ.get("EDITOR_SCRIBE_KEYTERMS", "1").strip().lower() not in ("0", "nao", "não", "false", "off")
        log.warning("Scribe LIGADO (%s): transcrição PAGA na ElevenLabs, cobrada por hora de áudio%s", self.modelo,
                    " (+20% com keyterms)" if self.usar_keyterms else "")

    def campos(self, idioma: str, dicas=None) -> list[tuple[str, str]]:
        c = [("model_id", self.modelo), ("language_code", {"pt": "por"}.get(idioma, idioma)),
             ("timestamps_granularity", "word"), ("diarize", "true"), ("tag_audio_events", "false")]
        if self.usar_keyterms:
            c += [("keyterms", t) for t in keyterms(dicas)]
        return c

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas=None, progresso=None, **_extra) -> dict:
        with tempfile.TemporaryDirectory() as td:
            m4a = pathlib.Path(td) / "a.m4a"   # AAC 64k mono: ~30x menor que o WAV
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-ac", "1", "-ar", "16000", "-c:a", "aac", "-b:a", "64k", str(m4a)], check=True)
            corpo, tipo = _multipart(self.campos(idioma, dicas), m4a)
        req = urllib.request.Request(URL, data=corpo, method="POST", headers={"xi-api-key": self.chave, "Content-Type": tipo})
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                r = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:300]
            dica = {401: "chave inválida ou revogada", 402: "sem saldo na conta", 422: "pedido recusado (campo ou áudio)",
                    429: "limite de uso ou de concorrência"}.get(e.code, "erro do serviço")
            raise RuntimeError(f"Scribe HTTP {e.code} ({dica}): {detalhe}") from None
        if progresso:
            progresso(1.0)
        return converter_resposta(r, idioma, self.modelo)
