"""Raiz da fala sem pausa (17/12, onda 10, frente B): a ponta de peça de voz que cai em fala colada é resolvida ANTES de montar.

Por que existe (p_03f1398673, «A linha que vira filme», v26 a v28): o diretor terminou uma peça em C03 ~126 s («gestão») com a
fala continuando colada, sem pausa. O resolvedor estendia no máximo 1,2 s (`audio_vales.ESTENDER_MAX`), não achava pausa,
marcava a ponta `colada` e a versão seguia para o portão, que barrava. O conserto tentou 3 vezes (3 números de versão gastos) e só
então perguntou ao dono «tiro esse trecho?». Regra do dono (17/12): defeito conhecido se resolve na raiz, sem rodadas.

Remédios, em ordem, todos com a MESMA régua da conferência (`audio_vales.fim_passa` / `inicio_passa`, as funções do QA):
1. estender até a próxima pausa real, se o acréscimo for curto (`ESTENDER_MAX_S`, configurável no ritmo do modelo como
   `raiz_estender_max`), sem entrar em palavra de outra fala da direção e, no diálogo, só com a mesma pessoa;
2. senão recuar até a pausa anterior, perdendo no máximo UMA palavra (a peça fica com pelo menos `PECA_MIN_S`);
3. senão (no resolvedor, depois de o EDL existir) tirar a peça e emendar na fala seguinte (`conserto_local.pode_tirar` +
   `tirar_trecho`), registrando em qa.riscos.
Nenhum desses passos gasta tentativa nem pergunta ao dono. Este módulo só tem as buscas 1 e 2 (funções puras sobre o envelope);
o passo 3 mora no resolvedor (`Resolvedor._raiz_tirar`), que reaproveita as funções do conserto.

Só vale para a fala que CONTINUA (a próxima palavra transcrita colada na ponta): murmúrio sem transcrição e fala alheia seguem
pelas regras de antes (fade da cauda, régua do diálogo, portão)."""
from __future__ import annotations

from motor.etapas import audio_vales as AV

ESTENDER_MAX_S = 2.0        # passo 1: a fala anda no máximo isto além do corte (o `ajustar_fim` já tentou até 1,2 s)
PECA_MIN_S = 0.4            # passo 2: a peça recuada fica com pelo menos isto
COLADA_S = AV.FORA          # a próxima palavra começa a até isto da ponta: a fala continua colada (é o caso desta raiz)

# Revisão da onda 10 (regra do dono: perder a palavra só "se o texto continua fazendo sentido"): a fala nunca termina pendurada
# numa palavra que pede continuação («muda a | gestão» viraria «muda a»). Nesses casos o passo 2 não vale e cai no passo 3 (tirar a
# peça) ou no portão. No começo, só sai a palavra de ligação ou muleta (perder «Gestão» de «Gestão é tudo» tira o sentido).
PENDENTES = frozenset("""a o as os um uma uns umas de da do das dos em na no nas nos num numa pra pro pras pros para por pela pelo
    pelas pelos com sem ao aos e ou mas nem que se nossa nosso nossas nossos minha meu minhas meus sua seu suas seus essa esse esta
    este essas esses estas estes aquela aquele isso isto me te lhe nos vos como quando porque pois entre sobre ate muito mais menos
    tao bem mesmo ja nao so tipo""".split())
DESCARTAVEIS_INICIO = frozenset("e entao ai ne tipo bom olha ah eh hum assim mas tambem".split())


def _palavra(w) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(w or "").lower())
    return "".join(c for c in t if c.isalnum())


def fecha_sentido(fica_ultima) -> bool:
    """A fala pode terminar nesta palavra (não é artigo, preposição, conjunção... que pede continuação)?"""
    return bool(_palavra(fica_ultima)) and _palavra(fica_ultima) not in PENDENTES


def continua_colada(prox: float | None, corte: float) -> bool:
    """A palavra transcrita seguinte (`prox`, tempo do arquivo) começa colada no corte? (fim: prox depois do corte; começo: o
    fim da palavra anterior antes do corte — quem chama passa a distância já com o sinal certo.)"""
    return prox is not None and abs(prox - corte) <= COLADA_S


def estender_fim(env: dict, x: float, pal: list, off: float, prox: float, teto: float | None, limite: float = ESTENDER_MAX_S,
                 estender=True) -> dict | None:
    """Passo 1 do fim: o primeiro ponto da grade DEPOIS do começo da próxima palavra (`prox`, tempo do arquivo; a peça leva a
    palavra inteira) que passa nas réguas da conferência, até `x + limite` e nunca depois de `teto` (outra fala da direção,
    fim do áudio). `estender`: True/False ou função (lado, x, s) -> bool (diálogo: só a mesma pessoa). -> {"s", "nota"} ou None."""
    dur = len(env["db"]) * AV.PASSO
    hi = min(x + limite, dur - AV.PASSO, teto if teto is not None else 1e9)
    if hi <= prox:
        return None
    s = AV._procurar(lambda t: AV.fim_passa(env, t, pal, off)[0], prox, prox, hi, "fim")
    if s is None or s <= prox or not AV._quer_estender(estender, "fim", x, s):
        return None
    return {"s": s, "nota": f"fala colada sem pausa: a peça segue até a próxima pausa real, +{s - x:.2f} s (raiz, antes de montar)"}


def recuar_fim(env: dict, pal: list, off: float, idx: list[int], ini_peca: float) -> dict | None:
    """Passo 2 do fim: a peça perde a ÚLTIMA palavra e termina na pausa entre ela e a anterior, se algum ponto ali passa nas
    réguas da conferência (sem entrar na penúltima) e a peça fica com PECA_MIN_S ou mais. `idx`: as palavras da peça (índices
    de `pal`, tempo da fonte); `ini_peca` em tempo do arquivo. -> {"s", "nota", "palavra"} ou None."""
    if len(idx) < 2:
        return None
    pen, ult = pal[idx[-2]], pal[idx[-1]]
    if not fecha_sentido(pen[2]):
        return None                           # «muda a | gestão»: sem a última, a fala ficaria pendurada
    lo = max(float(pen[1]) - off - AV.PALAVRA_DENTRO, ini_peca + PECA_MIN_S)
    hi = float(ult[0]) - off + 0.02
    if hi < lo:
        return None
    s = AV._procurar(lambda t: AV.fim_passa(env, t, pal, off)[0], hi, lo, hi, "fim")
    if s is None:
        return None
    return {"s": s, "palavra": str(ult[2]),
            "nota": f"fala colada sem pausa depois de «{ult[2]}»: a peça termina na pausa antes dela (raiz, antes de montar)"}


def estender_inicio(env: dict, x: float, pal: list, off: float, ant: float, piso: float | None, limite: float = ESTENDER_MAX_S,
                    estender=True) -> dict | None:
    """Passo 1 do começo (espelho de `estender_fim`): o primeiro ponto ANTES do fim da palavra anterior (`ant`, tempo do arquivo;
    a peça leva a palavra inteira) que passa na régua do começo, até `x - limite` e nunca antes de `piso`. -> {"s", "nota"} ou None."""
    lo = max(x - limite, 0.0, piso if piso is not None else 0.0)
    if lo >= ant:
        return None
    s = AV._procurar(lambda t: not AV._dentro_de_palavra(pal, t + off) and AV.inicio_passa(env, t)[0], ant, lo, ant, "inicio")
    if s is None or s >= ant or not AV._quer_estender(estender, "inicio", x, s):
        return None
    return {"s": s, "nota": f"fala colada sem pausa antes da peça: ela começa na pausa real anterior, -{x - s:.2f} s (raiz, antes de montar)"}


def avancar_inicio(env: dict, pal: list, off: float, idx: list[int], fim_peca: float) -> dict | None:
    """Passo 2 do começo: a peça perde a PRIMEIRA palavra e começa na pausa entre ela e a seguinte. -> {"s", "nota", "palavra"} ou None."""
    if len(idx) < 2:
        return None
    pri, seg = pal[idx[0]], pal[idx[1]]
    if _palavra(pri[2]) not in DESCARTAVEIS_INICIO:
        return None                           # só sai a ligação/muleta do começo; palavra de conteúdo leva o sentido junto
    lo = float(pri[1]) - off - 0.02
    hi = min(float(seg[0]) - off + AV.PALAVRA_DENTRO, fim_peca - PECA_MIN_S)
    if hi < lo:
        return None
    s = AV._procurar(lambda t: not AV._dentro_de_palavra(pal, t + off) and AV.inicio_passa(env, t)[0], lo, lo, hi, "inicio")
    if s is None:
        return None
    return {"s": s, "palavra": str(pri[2]),
            "nota": f"fala colada sem pausa antes de «{pri[2]}»: a peça começa na pausa depois dela (raiz, antes de montar)"}
