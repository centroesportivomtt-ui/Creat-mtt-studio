"""Material sintético do corte no vale (01/12, resolvedor + audio_vales): voz = complexo harmônico com sílabas (o mesmo
`_voz` da conferência), pausas conhecidas, um "s" chiado (ruído 4-7 kHz) no fim de uma palavra e palavras do Whisper que
terminam 300 ms antes do fim real do som. Nada de material de cliente."""
from __future__ import annotations

import copy
import json
import pathlib

import numpy as np
import soundfile as sf

from b_sintetico import DIRECAO, analise
from tests.test_qa_fala import _voz

SR = 48000
CEDO = 0.30                 # o Whisper marca o fim da palavra 300 ms antes do fim do som


def chiado(dur: float, amp: float, sr: int = SR, seed: int = 5) -> np.ndarray:
    """O "s" do fim da palavra: ruído na banda de 4 a 7 kHz, com rampas de 15 ms."""
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(seed)
    y = sosfilt(butter(4, [4000, 7000], "bp", fs=sr, output="sos"), rng.standard_normal(int(dur * sr)))
    y = y / (np.abs(y).max() + 1e-9)
    r = int(0.015 * sr)
    y[:r] *= np.linspace(0, 1, r)
    y[-r:] *= np.linspace(1, 0, r)
    return (amp * y).astype(np.float32)


# (texto, início real, fim real da voz, chiado depois da voz em s[, quanto o Whisper marca cedo]). A última palavra de cada
# fala termina no Whisper CEDO antes do fim da VOGAL (o "s" não conta); as outras, 50 ms antes.
FALAS = [
    # F01.1: «olha que lindos» com o "s" chiado de 150 ms depois da vogal; pausa de 0,9 s depois
    [("olha", 1.00, 1.40, 0.0), ("que", 1.52, 1.85, 0.0), ("lindos", 1.97, 2.55, 0.15)],
    # F01.2: «sem receio» com a voz indo 300 ms além do fim do Whisper; pausa de 0,6 s depois
    [("sem", 3.60, 3.95, 0.0), ("receio", 4.05, 4.70, 0.0)],
    # F01.3 e F01.4: frases seguidas SEM pausa entre si (40 ms entre o fim da voz de «câmera» e o começo de «aqui»); 250 ms
    # de pausa entre «aqui» e «ó»
    [("olha", 5.60, 5.95, 0.0), ("a", 6.05, 6.25, 0.0), ("câmera", 6.35, 6.95, 0.0)],
    [("aqui", 6.99, 7.45, 0.0), ("ó", 7.70, 8.05, 0.0)],
    # F01.5: «tudo certo» e a fala segue colada, sem pausa, por 2 s (F01.6 é essa continuação)
    [("tudo", 9.20, 9.55, 0.0), ("certo", 9.60, 10.10, 0.0)],
    [("e", 10.12, 10.40, 0.0), ("depois", 10.40, 11.30, 0.0), ("mais", 11.30, 12.20, 0.0)],
    # F01.7: pausa de 0,5 s NO MEIO da fala (o aperto de pausa do resolvedor corta ali), com «primeiro» também 300 ms cedo
    [("primeiro", 12.80, 13.30, 0.0, CEDO), ("segundo", 13.80, 14.25, 0.0)],
    # v173 item 1 — F01.8 «fica com receio» e logo depois (20 ms) F01.9 «bastidores hoje», que a peça NÃO leva: «bastidores» tem
    # um buraco de 60 ms no meio (o vale mais fundo da janela), e a fala segue colada até 18,6 s (sem extensão possível)
    [("fica", 15.40, 15.80, 0.0), ("com", 15.90, 16.20, 0.0), ("receio", 16.30, 16.90, 0.0)],
    [("bastidores", 16.92, 17.05, 0.0), ("", 17.11, 17.80, 0.0), ("hoje", 17.80, 18.60, 0.0)],
    # v173 item 3 — F01.10 «velho»: a última sílaba vai 270 ms além do Whisper e um murmúrio de outra pessoa (RUIDOS) entra
    # 80 ms depois do fim da voz: nenhum corte passa na régua 1
    [("velho", 19.40, 20.00, 0.0)],
    # v173 item 4 — F01.11 fala corrida de 2 s e, 70 ms depois, F01.12 «você» com a 1a sílaba curta (oclusão de 70 ms)
    [("papo", 21.00, 22.00, 0.0), ("longo", 22.00, 23.00, 0.0)],
    [("você", 23.07, 23.25, 0.0), ("", 23.32, 23.60, 0.0)],
]
# som sem transcrição: (início, duração, f0, amplitude) — murmúrio de outra pessoa depois de «velho»
RUIDOS = [(20.08, 0.32, 120, 0.06)]
DUR = 24.5


def fonte(pasta: pathlib.Path, nome: str = "fonte.wav") -> pathlib.Path:
    rng = np.random.default_rng(7)
    x = (0.0005 * rng.standard_normal(int(DUR * SR))).astype(np.float32)
    for fala in FALAS:
        for _txt, a, b, ch, *_ in fala:
            v = _voz(b - a, 210, 0.3, SR)
            i = int(round(a * SR))
            x[i:i + len(v)] += v
            if ch:
                c = chiado(ch, 0.08)
                j = int(round(b * SR)) - int(0.01 * SR)
                x[j:j + len(c)] += c
    for a, d, f0, amp in RUIDOS:
        v = _voz(d, f0, amp, SR)
        i = int(round(a * SR))
        x[i:i + len(v)] += v
    p = pasta / nome
    sf.write(p, x, SR)
    return p


def montar(pasta: pathlib.Path) -> tuple[dict, pathlib.Path]:
    """Análise com as palavras do Whisper (fim CEDO antes do som) e o áudio da fonte; grava analise.json ao lado do áudio
    (a régua 3 da conferência lê a transcrição dali)."""
    wav = fonte(pasta)
    an = analise(falas=[(f[0][1], " ".join(w[0] for w in f if w[0])) for f in FALAS], dur=DUR)
    for seg, fala in zip(an["transcricao"]["segmentos"], FALAS):
        pal = []
        for k, w in enumerate(fala):
            fim = round(w[2] - (w[4] if len(w) > 4 else CEDO if k == len(fala) - 1 else 0.05), 2)
            if w[0]:
                pal.append([w[1], fim, w[0], 0.95])
            else:                                       # "" = o resto da palavra anterior (sílaba depois de uma oclusão)
                pal[-1][1] = fim
        seg["palavras"] = pal
        seg["s"], seg["e"] = seg["palavras"][0][0], seg["palavras"][-1][1]
    an["arquivo"]["chave"] = str(wav)
    an["derivados"]["audio_wav"] = str(wav)
    (pasta / "analise.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    return an, wav


def direcao(blocos: list[list[str]]) -> dict:
    """Direção mínima: um bloco por lista de falas (inteiras), sem cobertura nem chip."""
    d = copy.deepcopy(DIRECAO)
    d["duracao_alvo"] = 8
    d["gancho"] = {"texto_tela": []}
    base = d["blocos"][0]
    d["blocos"] = [dict(copy.deepcopy(base), id=f"B{i + 1}", chips=[], cobertura=[], texto_tela=[], saida="corte_batida",
                        falas=[{"id": f, "de": None, "ate": None, "corrigir": None, "imagem": "falante"} for f in falas])
                   for i, falas in enumerate(blocos)]
    d["trilha"]["drop_em"] = None
    return d


def catalogo(an: dict) -> dict:
    """Catálogo com UMA fala por grupo de FALAS (F01.1 a F01.6): o catálogo de verdade junta segmentos a menos de 0,8 s, e o
    caso real (F08.132 + F08.133) são ids vizinhos sem pausa entre si, que é o que a junção precisa provar."""
    from motor.etapas import catalogo as CAT
    cat, _ = CAT.montar([an], {"texto": "reel"}, "p_t")
    c = cat["clipes"][0]
    modelo = c["falas"][0]
    c["falas"] = [dict(modelo, id=f"F01.{k}", t0=s["s"], t1=s["e"], texto=s["texto"])
                  for k, s in enumerate(an["transcricao"]["segmentos"], 1)]
    return cat
