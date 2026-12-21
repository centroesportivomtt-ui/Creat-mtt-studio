"""Transcrição local com faster-whisper (padrão). SEM VAD: o VAD Silero derrubou 5 de 6 falas gritadas ou
sobre música no material de 17/11 (pesquisa C). Para conter a alucinação típica do Whisper sem VAD:
- condition_on_previous_text=False (corta laços de repetição) e só temperatura 0 (o fallback dobrava o tempo em música);
- sem hotwords por padrão (em tom/música elas viram laço "marcos marcos marcos");
- os limiares nativos de no_speech/logprob/compressão continuam ligados;
- a etapa de análise ainda descarta segmentos sobre silêncio (energia) e frases-fantasma conhecidas.

Modelo: EDITOR_WHISPER_MODELO (small | medium | turbo | caminho), int8 em CPU, EDITOR_THREADS threads.
O modelo fica carregado no processo (worker) entre um arquivo e outro.

Em lote (01/12, só para quem pede `lote=True`, hoje a conferência, e só com EDITOR_WHISPER_LOTE ligado): o
`BatchedInferencePipeline` decodifica vários pedaços de até 29 s de uma vez. EDITOR_WHISPER_LOTE: vazio ou "0" = desligado
(padrão); "1" = lote de 8; número = tamanho do lote (2 a 32). Versão sem a classe (< 1.1): sempre o modo normal.
DESLIGADO POR PADRÃO porque muda o texto (medido em 01/12, small int8, 78 s de fala real com música: 168 de 180 palavras
iguais no mix, 100 de 345 no stem de ambiente normalizado) e quase não acelera áudio de 1 a 2 min (3 pedaços: -10% de tempo,
+700 MB de memória). O que acelera a conferência sem mudar o texto é transcrever os áudios juntos (`qa.Conferencia.antecipar`).
Como liga: sem VAD, igual ao modo normal: o áudio inteiro é coberto, cortado no ponto mais quieto (`cortes_por_energia`);
cada pedaço sai sem marcas de tempo (com elas o lote perde a última frase do pedaço) e vira frases pelas palavras
(`segmentar_palavras`); o pedaço que o modo normal pularia por silêncio (no_speech > 0,6 e logprob <= -1) sai também.
Um `BatchedInferencePipeline` novo por chamada (ele guarda `last_speech_timestamp`).
"""
from __future__ import annotations

import math
import os
import pathlib
import threading
import time

_MODELOS: dict = {}
_TRAVA = threading.Lock()
LOTE_PADRAO = 8
NO_SPEECH, LOGPROB = 0.6, -1.0          # os limiares do modo normal (TranscriptionOptions padrão do faster-whisper)


def tamanho_lote() -> int:
    """0 = transcrição normal, uma janela por vez. Senão, quantos pedaços de até 30 s vão juntos para o modelo."""
    v = (os.environ.get("EDITOR_WHISPER_LOTE") or "").strip().lower()
    if v in ("", "0", "nao", "não", "false", "off"):
        return 0
    try:
        import faster_whisper
    except ImportError:
        return 0
    if not hasattr(faster_whisper, "BatchedInferencePipeline"):     # versão antiga (< 1.1): modo normal
        return 0
    if v in ("1", "sim", "true", "on"):
        return LOTE_PADRAO
    try:
        return max(2, min(32, int(v)))
    except ValueError:
        return 0            # valor que não se entende não liga um modo que muda o texto


def cortes_por_energia(audio, sr: int = 16000, max_s: float = 29.0, busca_s: float = 9.0) -> list[dict]:
    """Pedaços contíguos [{start, end}] (segundos) que cobrem o áudio inteiro, cada um com até max_s, cortados no quadro
    de 50 ms mais quieto dos últimos busca_s de cada pedaço (para não partir palavra no meio). Nada fica de fora: não é VAD."""
    import numpy as np
    dur = len(audio) / sr
    if dur <= max_s:
        return [{"start": 0.0, "end": dur}]
    hop = int(0.05 * sr)
    n = len(audio) // hop
    rms = np.sqrt(np.mean(np.square(audio[: n * hop].reshape(n, hop).astype(np.float64)), axis=1) + 1e-12)
    suave = np.convolve(rms, np.ones(5) / 5, mode="same")          # 250 ms: corte no vale, não num zero entre sílabas
    cortes, pos = [], 0.0
    while dur - pos > max_s:
        i0, i1 = int((pos + max_s - busca_s) / 0.05), min(n, int((pos + max_s) / 0.05))
        k = i0 + int(np.argmin(suave[i0:i1])) if i1 > i0 else int((pos + max_s) / 0.05)
        fim = round(k * 0.05 + 0.025, 3)
        cortes.append({"start": round(pos, 3), "end": fim})
        pos = fim
    cortes.append({"start": round(pos, 3), "end": dur})
    return cortes

# Frases que o Whisper inventa em silêncio/música (pt). Comparação sem acento/pontuação.
FANTASMAS = (
    "legendas pela comunidade amara org", "legenda adriana zanotto", "obrigado por assistir",
    "inscreva se no canal", "se inscreva no canal", "legendado por", "transcricao e legendas",
    "e ai pessoal tudo bem", "tchau tchau",
)


def normalizar(txt: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", txt.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def eh_fantasma(txt: str) -> bool:
    n = normalizar(txt)
    return bool(n) and any(f in n for f in FANTASMAS) and len(n.split()) <= 10


def segmentar_palavras(palavras: list[list], pausa: float = 0.8, max_s: float = 12.0) -> list[dict]:
    """[[s, e, texto, conf, (falante)]...] -> segmentos do schema (quebra em pausa longa, pontuação final ou 12 s)."""
    segs, atual = [], []

    def fecha():
        if not atual:
            return
        fal = atual[0][4] if len(atual[0]) > 4 else None
        confs = [w[3] for w in atual if w[3] is not None]
        segs.append({"s": round(atual[0][0], 2), "e": round(atual[-1][1], 2),
                     "texto": " ".join(w[2] for w in atual).strip(), "falante": fal,
                     "conf": round(sum(confs) / len(confs), 2) if confs else None,
                     "palavras": [[round(w[0], 2), round(w[1], 2), w[2], round(w[3] if w[3] is not None else 0.0, 2)] for w in atual]})
        atual.clear()

    for w in palavras:
        if atual and (w[0] - atual[-1][1] > pausa or w[1] - atual[0][0] > max_s
                      or (len(w) > 4 and len(atual[-1]) > 4 and w[4] != atual[-1][4])):
            fecha()
        atual.append(w)
        if w[2][-1:] in ".?!":
            fecha()
    fecha()
    return segs


def ler_16k(wav: pathlib.Path, max_s: float | None = None):
    """PCM 16 kHz mono. max_s corta a leitura (a voz da conversa nunca carrega mais que isso na memória)."""
    import subprocess

    import numpy as np
    corte = ["-t", f"{float(max_s):.1f}"] if max_s else []
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), *corte, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def abrir_modelo(classe, nome: str, **k):
    """21/12: do disco quando o modelo já está nele, sem perguntar ao Hugging Face a cada abertura (cada job agora é um processo:
    a leitura não pode depender da internet nem do limite de pedidos deles). Só baixa na primeira vez."""
    try:
        return classe(nome, local_files_only=True, **k)
    except Exception:  # noqa: BLE001 - ainda não baixado (ou versão antiga sem o parâmetro): caminho normal
        return classe(nome, **k)


class FasterWhisper:
    nome = "faster-whisper"
    concorrente = True      # transcrever() pode ser chamado de várias threads (CTranslate2 com num_workers = trabalhadores)
    aceita_lote = True      # transcrever(lote=True)

    def __init__(self, cfg, *, threads: int | None = None, trabalhadores: int = 1):
        self.modelo = cfg.whisper_modelo
        self.threads = max(1, int(threads or cfg.threads))
        self.trabalhadores = max(1, int(trabalhadores))     # chamadas simultâneas de verdade (senão o CTranslate2 enfileira)
        self.beam = int(os.environ.get("EDITOR_WHISPER_BEAM", "1") or 1)
        # só temperatura 0: o fallback (0,2; 0,4...) dobra o tempo em música/tom e só produz lixo filtrado depois
        self.temperaturas = [float(x) for x in (os.environ.get("EDITOR_WHISPER_TEMPERATURAS", "0") or "0").split(",")]

    def _carregar(self):
        chave = (self.modelo, self.threads) if self.trabalhadores == 1 else (self.modelo, self.threads, self.trabalhadores)
        with _TRAVA:
            if chave not in _MODELOS:
                from faster_whisper import WhisperModel   # import pesado: só quando vai transcrever
                _MODELOS[chave] = abrir_modelo(WhisperModel, self.modelo, device="cpu", compute_type="int8", cpu_threads=self.threads,
                                               num_workers=self.trabalhadores)
            return _MODELOS[chave]

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas: list[str] | None = None,
                    progresso=None, forcar_dicas: bool = False, no_repeat_ngram_size: int | None = None,
                    lote: bool = False) -> dict:
        """forcar_dicas: passa as dicas como initial_prompt só nesta chamada (a voz do dono na conversa, áudio curto e
        sem música). no_repeat_ngram_size: segunda tentativa quando a primeira saiu em laço. Os padrões não mudam nada.
        lote: pede o modo em lote (EDITOR_WHISPER_LOTE decide se liga); com mais de uma temperatura fica no modo normal,
        porque o lote só usa a primeira."""
        m = self._carregar()
        audio = ler_16k(wav)   # PyAV desta máquina é incompatível com o decode_audio do faster-whisper: ffmpeg direto
        extra = {}
        if forcar_dicas and dicas:
            extra["initial_prompt"] = ", ".join(dicas) + "."
        if no_repeat_ngram_size:
            extra["no_repeat_ngram_size"] = int(no_repeat_ngram_size)
        # hotwords/initial_prompt induzem laço de alucinação em música/tom ("marcos marcos marcos", medido em 18/11):
        # desligados por padrão; nomes próprios são corrigidos na direção (`corrigir`).
        hotwords = " ".join(dicas) if dicas and os.environ.get("EDITOR_WHISPER_DICAS") == "1" else None
        n_lote = tamanho_lote() if lote and len(self.temperaturas) == 1 and len(audio) >= 1600 else 0
        if n_lote:
            from faster_whisper import BatchedInferencePipeline
            segs, info = BatchedInferencePipeline(model=m).transcribe(
                audio, language=idioma, task="transcribe", beam_size=self.beam, word_timestamps=palavras,
                vad_filter=False, clip_timestamps=cortes_por_energia(audio), without_timestamps=True,
                condition_on_previous_text=False, temperature=self.temperaturas[0], hotwords=hotwords,
                batch_size=n_lote, **extra,
            )
        else:
            segs, info = m.transcribe(
                audio, language=idioma, task="transcribe", beam_size=self.beam, word_timestamps=palavras,
                vad_filter=False, condition_on_previous_text=False, temperature=self.temperaturas,
                hotwords=hotwords, **extra,
            )
        out, ultimo = [], 0.0
        dur = float(info.duration or 0) or 1.0
        for s in segs:
            txt = (s.text or "").strip()
            if not txt:
                continue
            if n_lote and (s.no_speech_prob or 0) > NO_SPEECH and (s.avg_logprob if s.avg_logprob is not None else 0) <= LOGPROB:
                continue        # o modo normal pularia esta janela por silêncio; o lote não pula sozinho
            ws = [[round(w.start, 2), round(w.end, 2), w.word.strip(), round(float(w.probability), 2)]
                  for w in (s.words or []) if w.word.strip()]
            if n_lote and ws:       # um segmento por pedaço de 29 s: em frases, para o filtro de fantasma (<= 10 palavras) valer
                out += segmentar_palavras([w + [None] for w in ws])
            else:
                out.append({"s": round(s.start, 2), "e": round(s.end, 2), "texto": txt, "falante": None,
                            "conf": round(math.exp(s.avg_logprob), 2) if s.avg_logprob is not None else None,
                            "palavras": ws})
            if progresso and time.time() - ultimo > 5:
                ultimo = time.time()
                progresso(min(1.0, s.end / dur))
        r = {"provedor": "faster-whisper", "modelo": str(self.modelo), "idioma": idioma, "vad": False, "segmentos": out}
        if n_lote:
            r["lote"] = n_lote
        return r
