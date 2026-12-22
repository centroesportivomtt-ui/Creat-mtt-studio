"""Tem voz neste som? Duas provas, nunca uma (22/12).

O transcritor local inventa fala em som que não tem ninguém: em passo escreve "fala fala fala", em chuva "o que é isso? é o que é
isso?", numa campainha "legendas pela comunidade de Amara.org". Com a régua antiga (3 palavras numa escuta só) uma gravação boa
ia para a lista negra para sempre. Medido em 22/12 com 40 sons sem ninguém que ela acusou: o detector de fala (Silero, que já vem
com o transcritor) não ouviu fala em nenhum, e a segunda escuta trocou de frase.

O que conta como voz:
- PALAVRAS: as que sobram depois de tirar a confiança baixa, a frase-fantasma conhecida e o laço (a mesma frase se repetindo).
  Com fala no som, a frase parecida com fantasma é gente ("assista o vídeo da nossa loja"), e a frase repetida que as duas
  escutas leem igual também (o pregoeiro: "Cacau em pó, gente! Cacau em pó, gente!");
- FALA: segundos em que o Silero ouve fala humana (não entende palavra; também ouve torcida e bebê).
Voz confirmada = duas provas: palavras críveis com a fala do Silero (duas bastam), ou três palavras que uma segunda escuta (outra
janela, outro volume) repete. Fala gritada ou sobre música, que o Silero às vezes perde, cai na segunda escuta. Uma prova só vira
"duvida": o som não entra neste filme e não é banido. Fala que ninguém entende (burburinho de loja) não é palavra: passa, e o
relatório diz (`fala_s`).
"""
from __future__ import annotations

import re

import numpy as np

REGRA = 3                          # versão da régua: o que foi julgado por outra é ouvido de novo
PALAVRAS = 3                       # a mesma régua do tom_sala_sem_voz
PALAVRAS_COM_FALA = 2             # com fala ouvida pelo Silero, duas palavras já são alguém falando ("bonus points!")
FALA_MIN_S = 0.35                  # Silero: menos que isto é estalo parecido com sílaba (o maior falso medido foi 0,1 s)
FALA_FORTE_S = 1.0                 # fala clara que o transcritor não leu: pede a segunda escuta
VAD_CORTE = 0.5
# o que o transcritor escreve quando não há ninguém (sem acento nem pontuação). Vale quando o Silero também não ouviu fala.
FANTASMAS = re.compile(
    r"amara ?org|\blegendas?\b|legendad[oa]|transcricao e|obrigad[oa] por (?:assistir|ver)|inscreva se|se inscreva|deixe (?:o )?seu like|ative o sininho|"
    r"ate o proximo video|(?:no|um|o|neste|nesse) (?:proximo )?video\b|o que e(?: que e)? isso|^(?:e )?(?:e )?ai(?: (?:pessoal|gente|galera))?$|tchau tchau|musica de fundo|"
    r"thanks for watching|subscribe|subtitles")


# ninguém diz isto em voz alta: é fantasma até com fala no som
FANTASMAS_SEMPRE = re.compile(r"amara ?org|legendas? (?:e legendas? )?(?:pela comunidade|por \w+)|subtitles by")


def normalizar(t: str) -> str:
    from motor.provedores.transcricao_fw import normalizar as n
    return n(t)


def sem_laco(ps: list[str]) -> list[str]:
    """As palavras fora de qualquer laço: a mesma frase de 1 a 12 palavras repetida (3 vezes; 2 bastam para frase de 3 palavras
    ou mais) cobrindo boa parte do texto. "ainda fizemos um vídeo de um vídeo de um vídeo" sobra "ainda fizemos"."""
    n = len(ps)
    melhor = (0, 0, 0)                                              # (tamanho, início, fim)
    for p in range(1, min(12, n // 2) + 1):
        i = 0
        while i + p < n:
            j = i
            while j + p < n and ps[j] == ps[j + p]:
                j += 1
            tam = j - i + p
            if j > i and tam >= (3 * p if p < 3 else 2 * p) and tam > melhor[0]:
                melhor = (tam, i, i + tam)
            i = max(j, i + 1)
    if not melhor[0] or melhor[0] < 3:
        return ps
    return sem_laco(ps[: melhor[1]] + ps[melhor[2]:]) if melhor[0] < n else []


def _uma_so(p: str) -> bool:
    """"aaaaaaa", "eeeeee", "hahaha": som, não palavra."""
    return bool(re.search(r"(.)\1{3,}", p)) or (len(p) >= 4 and len(set(p)) <= 2)


def palavras_criveis(tr: dict | None, conf_min: float, fala: float | None = None) -> tuple[list[str], list[str]]:
    """(todas as palavras com confiança, as que sobram sem fantasma e sem laço). `fala`: segundos que o Silero ouviu. Sem fala, o
    trecho com frase-fantasma cai inteiro; com fala, cai só a frase e o resto conta ("se inscreva" no sorteio da nossa loja). Trecho
    que é só fantasma ("o que é isso?") cai sempre: a confiança corta palavra do meio e o caco pareceria fala."""
    ouviu = fala is not None and fala >= FALA_MIN_S
    todas, boas = [], []
    for s in (tr or {}).get("segmentos") or []:
        ws = [(normalizar(str(w[2])), w[3] if len(w) > 3 and w[3] is not None else 1.0) for w in s.get("palavras") or []]
        ps = [x for w, c in ws if w and c >= conf_min for x in w.split()]
        todas += ps
        texto = normalizar(s.get("texto") or "")
        so_fantasma = not [p for p in FANTASMAS.sub(" ", texto).split() if len(p) >= 3 and p not in ("que", "isso")]
        if FANTASMAS_SEMPRE.search(texto) or (FANTASMAS.search(texto) and (so_fantasma or not ouviu)):
            continue
        boas += [p for p in FANTASMAS.sub(" ", " ".join(ps)).split() if not _uma_so(p)]
    return todas, sem_laco(boas)


def fala_s(x: np.ndarray, sr: int) -> float | None:
    """Segundos de fala que o Silero ouve (None = sem o detector). `x` mono já no nível de escuta."""
    from scipy.signal import resample_poly
    y = resample_poly(x, 16000, sr) if sr != 16000 else x
    try:
        from faster_whisper.vad import get_vad_model
        y = np.asarray(y, dtype=np.float32)
        y = np.pad(y, (0, (-len(y)) % 512))
        p = np.asarray(get_vad_model()(y)).ravel()
    except Exception:  # noqa: BLE001 - versão sem o modelo: fica só a segunda escuta
        return None
    return round(float((p >= VAD_CORTE).sum()) * 512 / 16000, 2)


def segunda_janela(x: np.ndarray, sr: int) -> np.ndarray:
    """Outra escuta do mesmo som: metade do volume, com um silêncio na frente e, no som longo, sem o começo. Fala de verdade
    continua a mesma; palavra inventada muda."""
    if len(x) > 8 * sr:
        x = x[int(0.35 * len(x)):]
    return np.concatenate([np.zeros(int(0.7 * sr), dtype=np.float32), 0.5 * x]).astype(np.float32)


def concorda(a: list[str], b: list[str]) -> bool:
    """A segunda escuta repete a primeira? Duas palavras de conteúdo (3+ letras) em comum, ou uma só gritada três vezes ou mais nas
    duas escutas («promoção, promoção, promoção»: revisão de 22/12)."""
    com = {p for p in a if len(p) >= 3} & {p for p in b if len(p) >= 3}
    return len(com) >= 2 or any(a.count(p) >= 3 and b.count(p) >= 3 for p in com)


def julgar(todas: list[str], boas: list[str], fala: float | None, ouvir_de_novo) -> dict:
    """{"veredito": "limpo" | "duvida" | "voz", "palavras", "texto", "fala_s", "motivo"}. `ouvir_de_novo()` -> (todas, boas) da
    segunda janela, só chamado quando decide."""
    ouviu = fala is not None and fala >= FALA_MIN_S
    r = {"veredito": "limpo", "palavras": 0, "texto": "", "fala_s": fala}
    if len(boas) >= (PALAVRAS_COM_FALA if ouviu else 10 ** 9):
        return {**r, "veredito": "voz", "palavras": max(PALAVRAS, len(boas)), "texto": " ".join(boas), "motivo": f"palavras e {fala} s de fala"}
    if len(boas) < PALAVRAS and not (fala is not None and fala >= FALA_FORTE_S):
        if len(todas) >= PALAVRAS:
            r["motivo"] = "o transcritor inventou (frase repetida ou fantasma, sem fala no som)"
        return {**r, "palavras": len(boas), "texto": " ".join(boas)}
    todas2, boas2 = ouvir_de_novo()
    if len(boas) >= PALAVRAS:                                       # palavras sem fala: a segunda escuta decide
        if len(boas2) >= PALAVRAS and concorda(boas, boas2):
            return {**r, "veredito": "voz", "palavras": len(boas), "texto": " ".join(boas), "motivo": "as duas escutas leram as mesmas palavras"}
        if len(boas2) < PALAVRAS:
            return {**r, "motivo": "a segunda escuta não achou palavra e não há fala no som", "ouviu_uma_vez": " ".join(boas)[:80]}
        return {**r, "veredito": "duvida", "palavras": len(boas), "texto": " ".join(boas), "motivo": "as escutas leram coisas diferentes, sem fala no som"}
    if len(boas2) >= PALAVRAS:                                      # fala clara que só a segunda escuta leu
        return {**r, "veredito": "voz", "palavras": len(boas2), "texto": " ".join(boas2), "motivo": f"{fala} s de fala e palavras na segunda escuta"}
    if len(todas) >= PALAVRAS and concorda(todas, todas2) and not FANTASMAS_SEMPRE.search(" ".join(todas)):      # repetida, mas dita: o pregoeiro
        return {**r, "veredito": "voz", "palavras": len(todas), "texto": " ".join(todas), "motivo": f"{fala} s de fala e a mesma frase nas duas escutas"}
    return {**r, "motivo": f"{fala} s de fala sem palavra que se entenda"}
