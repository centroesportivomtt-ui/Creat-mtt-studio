"""Volume baixado num pedaço da fala (`voz[].abafa` = [[a, b, dB]], tempo da FONTE).

22/12 (filme do açougue, p_484280532a v4, C02 11,09-11,31 s): outra pessoa murmura em cima do fim de «Kal», 16 dB abaixo da fala. Não
há vale para cortar entre a palavra e o murmúrio, e a direção inteira era refeita (paga) por 0,2 s. Um editor de som baixa o volume
desse pedaço e pronto. A montagem e a conferência usam ESTA função: o que a conferência ouve é o que toca no filme."""
from __future__ import annotations

import numpy as np

RAMPA_S = 0.04               # descida antes do pedaço e subida depois: sem estalo e sem degrau


def aplicar(x: np.ndarray, sr: int, inicio: float, trechos) -> np.ndarray:
    """`x` (mono, começa em `inicio` s da fonte) com os trechos baixados. Sem trecho: o próprio `x`, sem copiar."""
    if not trechos or not len(x):
        return x
    t = inicio + np.arange(len(x)) / sr
    db = np.zeros(len(x))
    for a, b, d in trechos:
        db = np.minimum(db, np.interp(t, [a - RAMPA_S, a, b, b + RAMPA_S], [0.0, float(d), float(d), 0.0]))
    return (np.asarray(x) * 10 ** (db / 20)).astype(np.float32)
