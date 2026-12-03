"""Alinhamento forçado palavra por palavra (bloco 1, 03/12): o que o WhisperX faz, sem torch, sem whisperx.

O Whisper acerta o TEXTO, mas o tempo de cada palavra dele vem da atenção cruzada e erra a borda (começa cedo, termina tarde,
engole a pausa). O corte pelo som (`montagem/cortes.py`) e a legenda usam essas bordas. Aqui cada segmento da transcrição que
já existe (faster-whisper com `word_timestamps`) é realinhado por um modelo acústico CTC (wav2vec2), letra por letra:

- modelo: `jonatasgrosman/wav2vec2-large-xlsr-53-portuguese` (Apache-2.0; o mesmo que o WhisperX usa para "pt"), na exportação
  ONNX da onnx-community (Apache-2.0), variante q4 (MatMulNBits, 241 MB, ~530 MB residentes, roda no onnxruntime em CPU que a
  imagem já tem). O MMS_FA do torchaudio e o ONNX do ctc-forced-aligner NÃO servem: são CC-BY-NC (uso comercial proibido);
- baixado uma vez para `<dados>/modelos/alinhador` (revisão fixa do Hugging Face + sha256 de cada arquivo), como o DFN3.
  `EDITOR_ALINHADOR=<pasta com modelo.onnx e vocab.json>` usa outra pasta; `EDITOR_ALINHAR=0` desliga;
- por segmento: emissões (log-softmax, 20 ms por quadro) do áudio do segmento com folga de 0,3 s (sem invadir o vizinho),
  Viterbi CTC em numpy (estados com branco, como o `forced_align` do torchaudio), palavra = da primeira à última letra;
- letra fora do vocabulário do modelo é ignorada ("10", "R$"); palavra sem nenhuma letra alinhável fica com o tempo do Whisper,
  apertado entre as vizinhas alinhadas. Palavra com início OU fim a mais de 1,5 s do Whisper fica com o tempo do Whisper.
  Segmento com nota média das letras abaixo de `NOTA_MIN` (texto errado, outra língua, música) é recusado inteiro e conta em
  `segmentos_recusados`. Segmento que não cabe (mais letras que quadros) ou dá erro fica inteiro como estava.
- por que 1,5 s e não menos (medido em 03/12, espeak-ng + Whisper small, 3 sorteios): o Whisper erra a borda em até 0,87 s
  (engole a pausa antes da palavra) e o alinhado acerta em <= 0,12 s nessas mesmas palavras; com limite de 0,6 s essas
  correções seriam jogadas fora. Quem separa texto certo de errado é a nota do segmento, não a distância da borda.

Nada aqui grava ou fala com a rede, exceto `pasta()` (o download). Quem roda é o processo filho do ouvido fino
(`escuta_filho.py`, fase "alinhar"), com vigia de memória e de tempo; a junção e o cache ficam em `escuta.alinhar`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import time
import unicodedata
import urllib.request

import numpy as np

log = logging.getLogger(__name__)

ALGO = "alinha-2"                 # 2: recusa por nota do segmento e por QUALQUER borda longe (revisão 03/12)
MODELO_ID = "wav2vec2-xlsr53-pt-q4"
REPO = "onnx-community/wav2vec2-large-xlsr-53-portuguese-ONNX"
REVISAO = "6f425223d83cd1ad134c007798c47f2e122744fd"            # conferida em 03/12/2026 (licença apache-2.0 no cartão)
ARQUIVOS = {                                                     # nome local: (caminho no repositório, sha256, bytes)
    "modelo.onnx": ("onnx/model_q4.onnx", "deb83887f3ef7af9b9a103ae243fcca3cff6704f10738258128a4db62e780704", 241222402),
    "vocab.json": ("vocab.json", "c556e19617e216947d0a0a6f5b029ba4bf2cc54c005854e0960a1bf64bf0320b", 525),
}
SR = 16000
FOLGA_S = 0.3
MAX_JANELA_S = 30.0          # áudio mais longo que isto vai ao modelo em janelas (memória da atenção)
DESVIO_MAX_S = 1.5
# Nota média (log-prob da melhor emissão de cada letra no seu trecho) abaixo disto = o áudio não diz aquele texto. Medido em
# 03/12 com o modelo real: texto certo -0,41 a -3,2 (o pior: segmento com parte em "inglês" do Whisper, alinhado com 44 ms de
# erro); texto trocado -4,7 a -16,1; música no lugar da fala -7,9 a -18,8. -4,0 fica entre os dois grupos.
NOTA_MIN = -4.0
BRANCO, SEPARADOR = "<pad>", "|"
_TENTOU = 0.0


# ------------------------------------------------------------------ o modelo no disco
def desligado() -> bool:
    return os.environ.get("EDITOR_ALINHAR", "1").strip().lower() in ("0", "nao", "não", "false", "off")


def _pasta_padrao(cfg) -> pathlib.Path:
    env = os.environ.get("EDITOR_ALINHADOR", "").strip()
    if env:
        return pathlib.Path(env)
    if cfg is None:
        from motor import config
        cfg = config.carregar()
    return pathlib.Path(cfg.dados) / "modelos" / "alinhador"


def presente(p: pathlib.Path) -> bool:
    return all((p / n).is_file() for n in ARQUIVOS)


def pasta(cfg=None, *, baixar: bool = True) -> pathlib.Path | None:
    """Pasta com modelo.onnx e vocab.json, ou None (desligado, ausente, sem rede, sha256 que não confere). `baixar=False`:
    só olha o disco (o catálogo não espera 241 MB; quem baixa é o boot, `python -m motor.modelos`)."""
    global _TENTOU
    if desligado():
        return None
    p = _pasta_padrao(cfg)
    if presente(p):
        return p
    if (not baixar or os.environ.get("EDITOR_ALINHADOR", "").strip() or os.environ.get("EDITOR_MODELOS_BAIXAR", "1") != "1"
            or time.time() - _TENTOU < 600):
        return None
    _TENTOU = time.time()
    try:
        p.mkdir(parents=True, exist_ok=True)
        for nome, (rel, sha, tam) in ARQUIVOS.items():
            alvo = p / nome
            if alvo.is_file() and alvo.stat().st_size == tam and _sha(alvo) == sha:
                continue
            url = f"https://huggingface.co/{REPO}/resolve/{REVISAO}/{rel}"
            tmp = p / f".{nome}.{os.getpid()}.tmp"
            h = hashlib.sha256()
            n = 0
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "editor-motor/0.1"}), timeout=60) as r, \
                    open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    n += len(b)
                    if n > tam:
                        raise OSError(f"{nome} maior que o esperado")
                    h.update(b)
                    f.write(b)
            if n != tam or h.hexdigest() != sha:
                tmp.unlink(missing_ok=True)
                raise OSError(f"sha256 de {nome} não confere")
            os.replace(tmp, alvo)
        return p
    except Exception as e:  # noqa: BLE001 - sem rede ou disco: segue com os tempos do Whisper
        log.warning("alinhamento palavra por palavra indisponível (%s)", e)
        for t in p.glob(".*.tmp"):
            t.unlink(missing_ok=True)
        return None


def _sha(arq: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(arq, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ Viterbi CTC (numpy)
def viterbi(lp: np.ndarray, tokens: list[int], branco: int = 0) -> list[tuple[int, int]] | None:
    """Caminho CTC mais provável que emite exatamente `tokens` (com brancos entre eles e repetição separada por branco).
    lp: (T, V) log-probabilidades. Devolve [(quadro_ini, quadro_fim_exclusivo)] por token, ou None se não cabe."""
    T, N = int(lp.shape[0]), len(tokens)
    if N == 0:
        return []
    rep = sum(1 for a, b in zip(tokens, tokens[1:]) if a == b)
    if T < N + rep:
        return None
    S = 2 * N + 1
    ext = np.full(S, branco, dtype=np.int64)
    ext[1::2] = tokens
    pula = np.zeros(S, dtype=bool)                   # s <- s-2 permitido: letra, diferente da letra de duas posições antes
    pula[3::2] = np.asarray(tokens[1:]) != np.asarray(tokens[:-1])
    neg = -1e30
    alfa = np.full(S, neg)
    alfa[0] = lp[0, branco]
    alfa[1] = lp[0, ext[1]]
    volta = np.zeros((T, S), dtype=np.int8)
    e_ext = lp[:, ext]                               # (T, S)
    for t in range(1, T):
        c1 = np.concatenate(([neg], alfa[:-1]))
        c2 = np.where(pula, np.concatenate(([neg, neg], alfa[:-2])), neg)
        cand = np.stack([alfa, c1, c2])
        k = np.argmax(cand, axis=0)
        alfa = cand[k, np.arange(S)] + e_ext[t]
        volta[t] = k
    s = S - 1 if alfa[S - 1] >= alfa[S - 2] else S - 2
    if alfa[s] <= neg / 2:
        return None
    estados = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        estados[t] = s
        s -= int(volta[t, s])
    out = []
    for i in range(N):
        q = np.nonzero(estados == 2 * i + 1)[0]
        if not len(q):
            return None
        out.append((int(q[0]), int(q[-1]) + 1))
    return out


# ------------------------------------------------------------------ o alinhador
def _letras(palavra: str, vocab: dict) -> list[int]:
    out = []
    for c in unicodedata.normalize("NFC", str(palavra).lower()):
        if c in vocab:
            out.append(vocab[c])
            continue
        base = "".join(x for x in unicodedata.normalize("NFD", c) if unicodedata.category(x) != "Mn")
        if base and base in vocab:
            out.append(vocab[base])
    return [t for t in out if t not in (vocab.get(SEPARADOR), vocab.get(BRANCO))]


class Alinhador:
    def __init__(self, modelo: pathlib.Path | str, vocab: pathlib.Path | str, threads: int = 1):
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, int(threads))
        so.inter_op_num_threads = 1
        self.sessao = ort.InferenceSession(str(modelo), so, providers=["CPUExecutionProvider"])
        self.entrada = self.sessao.get_inputs()[0].name
        self.vocab = {k: int(v) for k, v in json.loads(pathlib.Path(vocab).read_text(encoding="utf-8")).items()}
        self.branco = self.vocab[BRANCO]
        self.sep = self.vocab.get(SEPARADOR)

    @classmethod
    def da_pasta(cls, p: pathlib.Path | str, threads: int = 1) -> "Alinhador":
        p = pathlib.Path(p)
        return cls(p / "modelo.onnx", p / "vocab.json", threads)

    def emissoes(self, audio: np.ndarray) -> np.ndarray:
        """(T, V) log-softmax; quadro de 20 ms. Normaliza média e variância como o feature extractor do modelo."""
        partes = []
        passo = int(MAX_JANELA_S * SR)
        for a in range(0, max(1, len(audio)), passo):
            x = np.asarray(audio[a:a + passo], dtype=np.float32)
            if len(x) < 400:                         # menos que um quadro: o modelo não aceita
                x = np.pad(x, (0, 400 - len(x)))
            x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
            lg = self.sessao.run(None, {self.entrada: x[None, :]})[0][0].astype(np.float64)
            lg -= lg.max(axis=1, keepdims=True)
            partes.append(lg - np.log(np.exp(lg).sum(axis=1, keepdims=True)))
        return np.concatenate(partes, axis=0)

    def alinhar_palavras(self, audio16: np.ndarray, palavras: list[list], ini: float, fim: float) -> tuple[list[list], int, float | None]:
        """Realinha `palavras` ([[s, e, texto, conf]]) dentro de [ini, fim] do áudio. Devolve (palavras, alinhadas, nota média
        das letras em log-prob) ou as palavras como estavam (alinhadas 0) quando não cabe ou a nota fica abaixo de NOTA_MIN
        (aí a nota volta junto, para quem chamou contar o segmento recusado)."""
        pal = [list(p) for p in palavras]
        a, b = max(0, int(round(ini * SR))), min(len(audio16), int(round(fim * SR)))
        if b - a < 800 or not pal:
            return pal, 0, None
        letras = [_letras(p[2], self.vocab) for p in pal]
        tokens, dono = [], []                        # dono[k] = índice da palavra do token k (None = separador)
        for i, ls in enumerate(letras):
            if not ls:
                continue
            if tokens and self.sep is not None:
                tokens.append(self.sep)
                dono.append(None)
            tokens += ls
            dono += [i] * len(ls)
        if not tokens:
            return pal, 0, None
        lp = self.emissoes(audio16[a:b])
        caminho = viterbi(lp, tokens, self.branco)
        if caminho is None:
            return pal, 0, None
        razao = (b - a) / SR / lp.shape[0]
        notas = [lp[q0:q1, tokens[k]].max() for k, (q0, q1) in enumerate(caminho) if dono[k] is not None]
        nota = float(np.mean(notas)) if notas else None
        if nota is not None and nota < NOTA_MIN:
            return pal, 0, nota                          # o áudio não diz este texto: o segmento inteiro fica com o Whisper
        novo: dict[int, list[float]] = {}
        for k, (q0, q1) in enumerate(caminho):
            i = dono[k]
            if i is None:
                continue
            s, e = ini + q0 * razao, ini + q1 * razao
            if i in novo:
                novo[i][1] = e
            else:
                novo[i] = [s, e]
        alinhadas = 0
        for i, (s, e) in novo.items():
            ws, we = float(pal[i][0]), float(pal[i][1])
            if abs(s - ws) > DESVIO_MAX_S or abs(e - we) > DESVIO_MAX_S:
                continue                                 # uma das bordas longe demais do Whisper: fica com o Whisper
            pal[i][0], pal[i][1] = round(s, 3), round(max(e, s + 0.02), 3)
            pal[i].append(True)                          # marca temporária: alinhada
            alinhadas += 1
        _apertar(pal)
        return [p[:4] for p in pal], alinhadas, nota


def _apertar(pal: list[list]) -> None:
    """Palavra sem alinhamento fica no tempo do Whisper, mas entre as vizinhas alinhadas (sem sobrepor nem inverter)."""
    n = len(pal)
    for i in range(n):
        if len(pal[i]) > 4:
            continue
        ant = next((pal[j][1] for j in range(i - 1, -1, -1) if len(pal[j]) > 4), None)
        prox = next((pal[j][0] for j in range(i + 1, n) if len(pal[j]) > 4), None)
        s, e = float(pal[i][0]), float(pal[i][1])
        if ant is not None:
            s = max(s, ant)
        if prox is not None:
            e = min(e, prox)
        if e <= s:
            lo = ant if ant is not None else s
            hi = prox if prox is not None else lo + 0.06
            s, e = lo, max(hi, lo + 0.02)
        pal[i][0], pal[i][1] = round(s, 3), round(e, 3)
    for i in range(1, n):                                # monotônico: nada começa antes de a anterior começar
        if pal[i][0] < pal[i - 1][0]:
            pal[i][0] = pal[i - 1][0]
        if pal[i][1] < pal[i][0]:
            pal[i][1] = pal[i][0]


def alinhar_segmentos(al: Alinhador, audio16: np.ndarray, segmentos: list[dict], dur: float | None = None) -> tuple[list[dict], dict]:
    """Cada segmento com `palavras` realinhadas (s/e do segmento = primeira e última palavra). Devolve (segmentos, números)."""
    dur = float(dur if dur is not None else len(audio16) / SR)
    out, tot, ali, segs_ok, recusados, notas = [], 0, 0, 0, 0, []
    for i, sg in enumerate(segmentos or []):
        pal = sg.get("palavras") or []
        tot += len(pal)
        if not pal:
            out.append(dict(sg))
            continue
        s0 = min(float(sg["s"]), float(pal[0][0]))
        e0 = max(float(sg["e"]), float(pal[-1][1]))
        ant = float(segmentos[i - 1]["e"]) if i > 0 else 0.0
        prox = float(segmentos[i + 1]["s"]) if i + 1 < len(segmentos) else dur
        ini = max(0.0, min(s0, max(ant, s0 - FOLGA_S)))
        fim = min(dur, max(e0, min(prox, e0 + FOLGA_S)))
        try:
            novas, k, nota = al.alinhar_palavras(audio16, pal, ini, fim)
        except Exception as e:  # noqa: BLE001 - um segmento ruim fica como estava
            log.warning("alinhamento: segmento %d ficou com o Whisper (%s: %s)", i, type(e).__name__, e)
            novas, k, nota = [list(p) for p in pal], 0, None
        ali += k
        if not k and nota is not None and nota < NOTA_MIN:
            recusados += 1
        if k:
            segs_ok += 1
            if nota is not None:
                notas.append(nota)
            out.append({**sg, "s": round(novas[0][0], 3), "e": round(max(novas[-1][1], novas[0][0]), 3), "palavras": novas})
        else:
            out.append({**sg, "palavras": novas})
    return out, {"palavras": tot, "alinhadas": ali, "segmentos": len(segmentos or []), "segmentos_alinhados": segs_ok,
                 "segmentos_recusados": recusados, "nota": round(float(np.mean(notas)), 3) if notas else None}
