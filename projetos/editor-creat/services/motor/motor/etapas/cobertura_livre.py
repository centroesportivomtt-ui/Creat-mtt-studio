"""23/12 (noite): DE ONDE a cobertura muda do material tira a imagem. O diretor escolhe o momento; o pedaço dele era só o mais nítido, e no filme
real isso pôs na tela, por cima da fala de um, a boca do outro dizendo outra coisa, e o mesmo pedaço de gravação duas vezes, com 3 s entre um e
outro. Aqui, antes da escolha pela nitidez, saem do momento os trechos em que alguém do filme aparece falando e os que o filme já mostra. Sem
pedaço que sirva a cobertura não entra: fica quem fala, com aviso (errado é pior que nenhum). Só no filme de hoje (`cena_hoje`)."""
from __future__ import annotations

import math
import re

from motor import movimento as MV
from motor.etapas import produto_falado as PF

MIN_S = 1.0                          # a cobertura encolhe até isto para caber no pedaço livre; menos não dá tempo de ver
MESMO_MOMENTO = 0.7                  # o take da fala mostra o momento pedido nesta parte da janela ou mais: a cobertura repetiria o que já se vê
# a leitura diz que a pessoa do momento está falando
_FALA = re.compile(r"\b(?:fala|falam|falando|diz|dizendo|explica|explicando|apresenta|apresentando|cita|citando|comenta|comentando|pergunta|perguntando|responde|"
                   r"respondendo|conversa|conversam|conversando|recomenda|indica|conta|contando)\b", re.I)


def boca(an: dict) -> list[tuple[float, float]]:
    """`produto_falado._boca_falando` palavra a palavra: a pausa no meio do segmento e a voz de trás da câmera (`ouvido.fora`) não são boca de ninguém."""
    tr = an.get("transcricao") or {}
    fora = (tr.get("ouvido") or {}).get("fora") or []
    falas: list[dict] = []
    for g in tr.get("segmentos") or []:
        if not isinstance(g, dict) or g.get("s") is None or g.get("e") is None:
            continue
        ws = [(float(w[0]), float(w[1])) for w in g.get("palavras") or [] if len(w) >= 2] or [(float(g["s"]), float(g["e"]))]
        for a, b in ws:
            if any(x - 0.05 <= (a + b) / 2 <= y + 0.05 for x, y in fora):
                continue
            if falas and 0 <= a - falas[-1]["e"] < 0.6:
                falas[-1]["e"] = b
            else:
                falas.append({"s": a, "e": b})
    return PF._boca_falando({"sinais": an.get("sinais"), "transcricao": {"segmentos": falas}})


def fala_no_filme(R, c: dict, m: dict, L: dict) -> bool:
    """Quem aparece neste clipe é gente que fala neste filme (ou fala para a câmera no próprio momento)? O público, o atleta e o prêmio com o
    locutor ao fundo não são: ali a voz da gravação não sai da boca de quem se vê, e a imagem segue valendo."""
    if any(str(x.get("tipo") or "").startswith("fala") or _FALA.search(str(x.get("desc") or "")) for x in [*(c.get("momentos") or []), m]):
        return True
    if any((R.clipe.get(v["clipe"]) or {}).get("arquivo") == c["arquivo"] for v in L.get("voz") or []):
        return True
    letra = lambda f: str(f.get("voz") or "")      # noqa: E731
    do_filme = {letra(R.fala[v["fala"]][1]) for v in L.get("voz") or [] if v.get("fala") in R.fala} - {""}
    return bool(do_filme & {letra(f) for f in c.get("falas") or []})


def mostrados(R, arquivo: str, planos: list[dict]) -> list[tuple[float, float]]:
    """Os trechos desta gravação que os planos já decididos mostram, com a folga de sempre dos dois lados."""
    out = []
    for p in planos:
        if (R.clipe.get(p.get("_clipe")) or {}).get("arquivo") != arquivo:
            continue
        s = [float(r[1]) for r in p.get("rampa") or []] or [float(p["s0"]), float(p["s0"]) + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel") or 1.0)]
        out.append((min(s) - PF.CENA_FOLGA_S, max(s) + PF.CENA_FOLGA_S))
    return out


def ja_mostra(R, c: dict, m: dict, t0: float, t1: float, base: list[dict]) -> bool:
    """O take da própria fala já mostra este momento ali, sem rosto nenhum (é a peça, a mão, o balcão)? Então ele é a imagem certa, em sincronia."""
    dentro = 0.0
    for p in base:
        a, b = max(t0, float(p["t0"])), min(t1, float(p["t1"]))
        if b <= a or (R.clipe.get(p.get("_clipe")) or {}).get("arquivo") != c["arquivo"]:
            continue
        vel = float(p.get("vel") or 1.0)
        s0, s1 = float(p["s0"]) + (a - float(p["t0"])) * vel, float(p["s0"]) + (b - float(p["t0"])) * vel
        x, y = max(s0, float(m["t0"])), min(s1, float(m["t1"]))
        ms = [r for t, r in R._rostos_medidos(c["id"]) if x - 0.4 <= t <= y + 0.4]
        if y > x and ms and not any(ms):
            dentro += (y - x) / vel
    return dentro >= MESMO_MOMENTO * (t1 - t0)


def _virando(R, cid: str, a: float, b: float) -> bool:
    """A câmera ainda vira em [a, b] e a imagem é um borrão. Mão tremendo no close do produto não é isso (`Resolvedor._borrado` conta as duas)."""
    serie = R._serie(cid)
    if not serie:
        return False
    sel = [i for i in MV._indices(serie, a, b) if i < min(len(serie.get("nitidez") or []), len(serie.get("pan_x") or []))]
    pan = [math.hypot(serie["pan_x"][i], serie["pan_y"][i]) for i in sel]
    return any(p > MV.PAN_CHICOTE / 2 or (p > MV.PAN_MIN and serie["nitidez"][i] < 0.75 * MV.NITIDEZ_BORRADO) for i, p in zip(sel, pan))


def _escolher(R, cid: str, faixas: list[tuple[float, float]], leva: float, ruim) -> float | None:
    """O começo do pedaço mais nítido e firme entre as faixas, sem abrir num trecho `ruim(cid, a, b)`. None: em nenhuma."""
    serie, escala, melhor = R._serie(cid), R._escala_tremor(cid, 1.0), None
    for a, b in faixas:
        if b - a < leva - 1e-6:
            continue
        s, nota = a, 0.0
        if serie:
            s, _, nota = MV.melhor_trecho(serie, leva, a, b, escala=escala)
            s = min(max(s, a), b - leva)
        limpo = lambda x: not ruim(cid, x, x + min(0.5, leva))      # noqa: E731
        if not limpo(s):
            s = next((x for x in sorted((a + k / 10 for k in range(int((b - leva - a) * 10 + 1e-6) + 1)), key=lambda x, s=s: abs(x - s)) if limpo(x)), None)
        if s is not None and (melhor is None or nota > melhor[0] + 1e-6):
            melhor = (nota, s)
    return melhor[1] if melhor else None


def trecho(R, c: dict, m: dict, leva: float, lo: float, t0: float, t1: float, base: list[dict], cobertos: list[dict], L: dict, *, sobre: bool,
           encolhe: bool) -> tuple[float | None, float, str]:
    """(começo na fonte, quanto lê, motivo). Começo None: a cobertura não entra, e o motivo diz por quê. `lo`: onde o momento começa a servir;
    `sobre`: há quem fale por baixo (sem ninguém embaixo a cobertura não pode sumir: fica o menos ruim); `encolhe`: pode durar menos."""
    if sobre and ja_mostra(R, c, m, t0, t1, base):
        return None, leva, "o take da fala já mostra isso, em sincronia"
    tudo = [(lo, float(m["t1"]))]
    vistos = mostrados(R, c["arquivo"], [*base, *cobertos])
    reac = (getattr(R, "_piada", None) or {}).get("reacao")
    if reac and (R.clipe.get(reac[0]) or {}).get("arquivo") == c["arquivo"]:
        vistos.append((reac[1] - PF.CENA_FOLGA_S, reac[1] + R.PIADA_RESPIRO + 0.8))
    bocas = boca(R.an[c["arquivo"]]) if fala_no_filme(R, c, m, L) else []
    motivo = "não sobra pedaço sem a pessoa falando outra coisa, ou que o filme já não mostre"
    for fora in [bocas + vistos] if sobre else [bocas + vistos, vistos, []]:
        livres = PF._tirar(tudo, fora)
        maior = max((b - a for a, b in livres), default=0.0)
        for ruim in (R._borrado, lambda *x: _virando(R, *x)):  # firme desde o começo; senão, tremida; nunca com a câmera ainda virando
            quer = min(leva, maior)
            while quer >= (min(MIN_S, leva) if encolhe else leva) - 1e-6:                 # curta e limpa vale mais que comprida e borrada
                s = _escolher(R, c["id"], livres, quer, ruim)
                if s is not None:
                    return s, quer, ""
                motivo, quer = "a gravação só tem ali a câmera virando", quer - 0.1
    return None, leva, motivo


def fim_da_frase(R, cb: dict, t0: float, t1: float, L: dict) -> float:
    """A cobertura presa numa palavra já dita não segue em cima da frase seguinte («… chã de fora.» | «E pra você»): acaba no corte entre as duas."""
    from motor.etapas import camadas as CAM
    from motor.etapas import texto_dito as TD
    na = str(cb.get("na_palavra") or "").strip()
    pal = R._palavras_filme(L)
    if not na or not pal:
        return t1
    a = CAM.achar(na, pal, perto=t0, janela=(t0 - 0.5, t1 + 0.5), vocabulario=R.voc)
    if not a.get("achou"):
        return t1
    k = min(range(len(pal)), key=lambda i: abs(pal[i][0] - float(a["t"])))
    dita = pal[min(len(pal) - 1, k + max(1, len(na.split())) - 1)][1]
    for v in L.get("voz") or []:
        w = next((w for w in pal if w[0] >= float(v["t0"]) - 0.05), None)
        if max(dita - 0.05, t0 + MIN_S) <= float(v["t0"]) < t1 - 0.05 and w is not None and TD.abre_oracao(w[2]):
            return float(v["t0"])
    return t1
