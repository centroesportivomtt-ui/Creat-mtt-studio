"""23/12 (noite): DE ONDE a cobertura muda do material tira a imagem. O diretor escolhe o momento; o pedaço dele era só o mais nítido, e no filme
real isso pôs na tela, por cima da fala de um, a boca do outro dizendo outra coisa, e o mesmo pedaço de gravação duas vezes, com 3 s entre um e
outro. Aqui, antes da escolha pela nitidez, saem do momento os trechos em que alguém do filme aparece falando e os que o filme já mostra. Sem
pedaço que sirva a cobertura não entra: fica quem fala, com aviso (errado é pior que nenhum). Só no filme de hoje (`cena_hoje`)."""
from __future__ import annotations

import math
import re

from motor import movimento as MV
from motor.etapas import produto_falado as PF

RESPIRO_S = 0.35                     # o vão até o bloco seguinte, com a espera da batida
MIN_S = 1.0                          # a cobertura encolhe até isto para caber no pedaço livre; menos não dá tempo de ver
MESMO_MOMENTO = 0.7                  # o take da fala mostra o momento pedido nesta parte da janela ou mais: a cobertura repetiria o que já se vê
ROSTO_GRANDE = 0.17                  # altura do rosto (fração do quadro) que faz do plano um retrato de quem aparece, não a ação dele
VOLTA_MIN_S = 0.6                    # quem fala volta por menos que isto entre duas imagens: pisca
FIM_S = 0.05                         # os últimos quadros da gravação não contam (`resolvedor.MARGEM_FIM_FONTE`)
REPETE_MAX_S = 0.25                  # sobra em comum que ainda se lê como emenda (a conferência acusa a partir de 0,3)
# a leitura diz que a pessoa do momento está falando («a banda se apresenta», «a placa indica», «paga a conta» não dizem)
_FALA = re.compile(r"\b(?:fala|falam|falando|diz|dizendo|explica|explicando|comenta|comentando|pergunta|perguntando|responde|respondendo|conversa|conversam|"
                   r"conversando|apresentador\w*|palestrante|rep[oó]rter|entrevist\w+)\b", re.I)
# a voz da gravação é do ambiente: o palco, a plateia, o locutor. Só isto livra um rosto grande com fala em cima de ser a boca de quem fala
_AMBIENTE = re.compile(r"\b(?:palco|show(?! d[eo])|banda|cantor\w*|canta\w*|plateia|aplau\w+|torcid\w+|multid[aã]o|locu[tç]\w+|narra\w+|dan[cç]\w+|desfil\w+|p[oó]dio)\b", re.I)
_TIPOS_AMBIENTE = ("torcida", "levantamento", "premiacao")


def boca(an: dict) -> list[tuple[float, float]]:
    """`produto_falado._boca_falando` palavra a palavra: a pausa no meio do segmento e a voz de trás da câmera (`ouvido.fora`) não são boca de ninguém."""
    tr = an.get("transcricao") or {}
    fora = (tr.get("ouvido") or {}).get("fora") or []
    falas: list[dict] = []
    for g in tr.get("segmentos") or []:
        if not isinstance(g, dict) or g.get("s") is None or g.get("e") is None:
            continue
        ws = [(float(w[0]), float(w[1])) for w in g.get("palavras") or [] if len(w) >= 2 and w[0] is not None and w[1] is not None] or [(float(g["s"]), float(g["e"]))]
        for a, b in ws:
            if any(x - 0.05 <= (a + b) / 2 <= y + 0.05 for x, y in fora):
                continue
            if falas and 0 <= a - falas[-1]["e"] < 0.6:
                falas[-1]["e"] = b
            else:
                falas.append({"s": a, "e": b})
    return PF._boca_falando({"sinais": an.get("sinais"), "transcricao": {"segmentos": falas}})


def voz_do_filme(R, c: dict, L: dict) -> bool:
    """Quem fala neste clipe também dá voz ao filme? Pela gravação, ou pela letra da voz (a mesma no projeto inteiro)."""
    if any((R.clipe.get(v["clipe"]) or {}).get("arquivo") == c["arquivo"] for v in L.get("voz") or []):
        return True
    letra = lambda f: str(f.get("voz") or "")      # noqa: E731
    do_filme = {letra(R.fala[v["fala"]][1]) for v in L.get("voz") or [] if v.get("fala") in R.fala} - {""}
    return bool(do_filme & {letra(f) for f in c.get("falas") or []})


def voz_do_ambiente(an: dict, m: dict) -> bool:
    """A voz da gravação não é da boca de quem se vê neste momento? Só com sinal positivo (o palco, a torcida, três rostos pequenos ou mais): rosto
    grande de frente com fala em cima é a boca de quem fala até prova em contrário, com qualquer verbo que a leitura use («mostra o vestido»)."""
    tipo, desc = str(m.get("tipo") or ""), str(m.get("desc") or "")
    if tipo.startswith("fala") or _FALA.search(desc):
        return False
    if tipo in _TIPOS_AMBIENTE or _AMBIENTE.search(desc):
        return True
    ns = sorted((sum(1 for q in r.get("caixas") or [] if len(q) >= 4), max((float(q[3]) for q in r.get("caixas") or [] if len(q) >= 4), default=0.0))
                for r in (an.get("sinais") or {}).get("rostos") or [] if isinstance(r, dict) and r.get("t") is not None and float(m["t0"]) <= float(r["t"]) <= float(m["t1"]))
    return bool(ns) and ns[len(ns) // 2][0] >= 3 and max(h for _, h in ns) < ROSTO_GRANDE


def rosto_grande(ms: list[tuple[float, list | None]]) -> list[tuple[float, float]]:
    """As faixas em que a gravação é um retrato, falando ou calado: cada quadro medido vale de um quadro antes a um depois. `ms`: `Resolvedor._rostos_medidos`."""
    ts = [t for t, _ in ms]
    difs = sorted(y - x for x, y in zip(ts, ts[1:]) if y - x > 1e-3)
    passo = min(2.0, max(0.2, difs[len(difs) // 2])) if difs else 1.0
    return [(t - passo, t + passo) for t, r in ms if r and r[3] >= ROSTO_GRANDE]


def mostrados(R, arquivo: str, planos: list[dict]) -> list[tuple[float, float]]:
    """Os trechos desta gravação que os planos já decididos mostram, com a folga de sempre dos dois lados."""
    out = []
    for p in planos:
        if (R.clipe.get(p.get("_clipe")) or {}).get("arquivo") != arquivo:
            continue
        s = [float(r[1]) for r in p.get("rampa") or []] or [float(p["s0"]), float(p["s0"]) + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel") or 1.0)]
        out.append((min(s) - PF.CENA_FOLGA_S, max(s) + PF.CENA_FOLGA_S))
    return out


def no_filme(R, planos: list[dict], menos: tuple, cid, a: float, b: float) -> bool:
    """[a, b] da gravação de `cid` já aparece noutro plano que não os de `menos`?"""
    arq = (R.clipe.get(cid) or {}).get("arquivo")
    vistos = mostrados(R, arq, [q for q in planos if not any(q is x for x in menos)]) if arq else []
    return comum(a, b, [(x + PF.CENA_FOLGA_S, y - PF.CENA_FOLGA_S) for x, y in vistos]) > 0.05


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


def proibido(R, c: dict, m: dict, L: dict, sobre: bool) -> list[tuple[float, float]]:
    """As faixas da gravação que não podem passar por cima de uma fala: a boca dizendo outra coisa e, quando quem se vê fala no filme, o rosto grande
    dele calado (a voz tocando e a boca fechada lê como som atrasado)."""
    dele = voz_do_filme(R, c, L)
    out = boca(R.an[c["arquivo"]]) if dele or not voz_do_ambiente(R.an[c["arquivo"]], m) else []
    return out + (rosto_grande(R._rostos_medidos(c["id"])) if sobre and dele else [])


def trecho(R, c: dict, m: dict, leva: float, lo: float, t0: float, t1: float, base: list[dict], cobertos: list[dict], L: dict, *, sobre: bool,
           encolhe: bool, eu: int = 0) -> tuple[float | None, float, str]:
    """(começo na fonte, quanto lê, motivo). Começo None: a cobertura não entra, e o motivo diz por quê. `lo`: onde o momento começa a servir;
    `sobre`: há quem fale por baixo (sem ninguém embaixo a cobertura não pode sumir: fica o menos ruim); `encolhe`: pode durar menos; `eu`: a chave
    dela em `L["reserva"]`."""
    if sobre and ja_mostra(R, c, m, t0, t1, base):
        return None, leva, "o take da fala já mostra isso, em sincronia"
    tudo = [(lo, float(m["t1"]))]
    vistos = mostrados(R, c["arquivo"], [*base, *cobertos])
    outras = [(a, b) for k, (arq, a, b) in (L.get("reserva") or {}).items() if k != eu and arq == c["arquivo"]]
    vistos += outras
    reac = (getattr(R, "_piada", None) or {}).get("reacao")
    if reac and (R.clipe.get(reac[0]) or {}).get("arquivo") == c["arquivo"]:
        vistos.append((reac[1] - PF.CENA_FOLGA_S, reac[1] + R.PIADA_RESPIRO + 0.8))
    bocas = proibido(R, c, m, L, sobre)
    if outras and (L["reserva"].get(eu) or ("",))[0] == c["arquivo"]:                       # várias imagens dividem o mesmo momento: cada uma no pedaço dela, senão as sobras não servem a ninguém
        _, a, b = L["reserva"][eu]
        s = _escolher(R, c["id"], [(a, b)], min(leva, b - a), R._borrado)
        if s is not None:
            return s, min(leva, b - a), ""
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


def no_take(R, c: dict, m: dict, t0: float, t1: float, base: list[dict]) -> dict | None:
    """O plano da própria fala, quando o momento pedido é esta mesma fala: o zoom de impacto em quem está falando é um corte de escala em sincronia,
    não outro pedaço da gravação."""
    for p in base:
        if float(p["t0"]) - 1e-6 <= t0 < float(p["t1"]) - 0.25 and p.get("_clipe") == c["id"] and not p.get("_cena_ref"):
            s = float(p["s0"]) + (t0 - float(p["t0"])) * float(p.get("vel") or 1.0)
            if str(m.get("tipo") or "").startswith("fala") or float(m["t0"]) - 0.1 <= s <= float(m["t1"]):
                return p
    return None


def reservar(R, cb: dict, d: float, resolvidas: dict, reserva: dict, *, ultima: bool, sozinha: bool) -> float | None:
    """Bloco de imagens SEM fala: ninguém por baixo para voltar à tela, então o tempo é que cede. Quanto a cobertura dura (o pedaço da gravação que
    ainda não tem dono fica guardado para ela em `reserva`), ou None: não sobra pedaço, ela sai e o resto do filme vem para a frente."""
    c, m = R.mom[cb["m"]]
    ef = cb.get("efeito")
    if c.get("_apoio") or ef in ("rampa", "congela", "janela"):
        return d
    vel = R._vel_real(c["id"], R.m.get("cobertura", {}).get("lento_vel", 0.5)) if ef == "lento" else 1.0
    donos = [(a - PF.CENA_FOLGA_S, b + RESPIRO_S + PF.CENA_FOLGA_S) for rf in resolvidas.values() if (R.clipe.get(rf["clipe"]) or {}).get("arquivo") == c["arquivo"] for a, b in rf["pecas"]]
    donos += [(a, b) for arq, a, b in reserva.values() if arq == c["arquivo"]]
    precisa = (d + (RESPIRO_S if ultima else 0.0)) * vel    # a última segura até o bloco seguinte
    ini = float(m["t0"]) + (0.15 if float(m["t1"]) - float(m["t0"]) > d * vel + 0.3 else 0.0)      # como em `_cob`: o começo do momento costuma ser um corte
    livres = sorted(PF._tirar([(ini, float(m["t1"]))], donos), key=lambda x: x[0] - x[1])
    quer = min(precisa, livres[0][1] - livres[0][0] if livres else 0.0)
    while quer >= (precisa if not donos else min(precisa, MIN_S * vel)) - 1e-6:
        for ruim in (R._borrado, lambda *x: _virando(R, *x)):
            # encostado no começo do pedaço, para o que sobra servir à imagem seguinte; só se ali não presta é que vale o mais nítido
            s = livres[0][0] if not ruim(c["id"], livres[0][0], livres[0][0] + min(0.5, quer)) else _escolher(R, c["id"], livres, quer, ruim)
            if s is not None:
                reserva[id(cb)] = (c["arquivo"], s, s + quer)
                if quer < precisa - 1e-6:
                    d = round(d - (precisa - quer) / vel, 3)
                    _avisar(R, f"cobertura {m['id']}: o material não tem mais nada desse momento que o filme já não mostre; ficou com {_br(d)} s")
                return d
        quer -= 0.1
    if not donos or sozinha:                                # fica como veio, e o que ela lê já é dela
        reserva[id(cb)] = (c["arquivo"], ini, ini + precisa)
        return d
    _avisar(R, f"cobertura {m['id']}: o material não tem mais nada desse momento que o filme já não mostre; ela sai e o filme encurta")
    return None


def _br(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _avisar(R, texto: str) -> None:
    if texto not in R.avisos:                               # a linha do tempo é refeita quando a fala acelera
        R.avisos.append(texto)


def no_ar(base: list[dict], cobertos: list[dict], fim: float) -> list[list]:
    """[[plano, t0, t1, s0]] como `Resolvedor._planos` põe no ar: a cobertura recorta quem fala, e cada plano segura até o próximo (é essa sobra, do fim
    da fala ao corte, que trazia de volta um trecho já mostrado)."""
    vel = lambda p: float(p.get("vel") or 1.0)      # noqa: E731
    ps = [[p, float(p["t0"]), float(p["t1"]), float(p["s0"])] for p in base]
    for c in sorted(cobertos, key=lambda p: p["t0"]):
        a, b, novos = float(c["t0"]), float(c["t1"]), []
        for x in ps:
            p, t0, t1, s0 = x
            if t1 <= a or t0 >= b or p.get("_cob"):
                novos.append(x)
                continue
            novos += [[p, t0, a, s0]] * (t0 < a) + [[p, b, t1, s0 + (b - t0) * vel(p)]] * (t1 > b)
        ps = sorted([*novos, [c, a, b, float(c["s0"])]], key=lambda x: x[1])
    out: list[list] = []
    for x in ps:
        if out and x[1] > out[-1][2]:
            out[-1][2] = x[1]
        elif out and x[1] < out[-1][2] - 1e-4:
            x = [x[0], out[-1][2], x[2], x[3]]
            if x[2] - x[1] < 0.05:
                continue
        out.append(list(x))
    if out:
        out[0][3], out[0][1] = max(0.0, out[0][3] - out[0][1] * vel(out[0][0])), 0.0
        out[-1][2] = max(out[-1][2], fim)
    return out


def uniao(faixas: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(faixas):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def comum(a: float, b: float, faixas: list[tuple[float, float]]) -> float:
    """Quanto de [a, b] cai dentro das faixas (que podem se cruzar)."""
    return (b - a) - sum(y - x for x, y in PF._tirar([(a, b)], faixas))


def mover(R, p: dict, s0: float) -> None:
    """A cobertura lê outro pedaço da gravação: refaz o que foi medido no pedaço de antes (como `Resolvedor._cabe_na_fonte`)."""
    cid, s1 = p["_clipe"], s0 + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel") or 1.0)
    p["s0"], p["fonte"] = round(s0, 4), R.fonte_de(cid, s0)
    if p.get("seguir") != "nao":
        cx, cy = R._enquadre(cid, s0, 1.0, 1.0)[0][2:4]
        p["enquadre"] = [[k[0], k[1], cx, cy, *k[4:]] for k in p.get("enquadre") or []] or p.get("enquadre")
    R._ctx_bloco = p.get("bloco")
    p["cor"], p["estab"], p["desfocar"] = R._cor(cid, s0), R._estab(cid, s0, s1), R._desfocar(cid, s0, s1)
    for campo, v in (("balanco", R._balanco(cid, s0)), ("cor_cenas", R._cor_cenas(cid, s0, s1))):
        p.pop(campo, None)
        if v:
            p[campo] = v
    R._ctx_bloco = None


def acertar(R, base: list[dict], cobertos: list[dict], L: dict) -> None:
    """Com todas as coberturas decididas, a conta de novo com a faixa que vai AO AR (`no_ar`): a cobertura que, esticada até o corte, repete um trecho do
    filme ou traz a boca de volta troca de pedaço, acaba antes (e quem fala volta por um tempo que se vê) ou sai. Mexe em `cobertos`."""
    for _ in range(4 * len(cobertos) + 1):
        ar = no_ar(base, cobertos, float(L["duracao"]))
        for (c, a, b, _), (p, x, y, _), (q, _, _, _) in zip(ar, ar[1:], ar[2:]):      # quem fala entre duas imagens: pisca. A primeira acaba antes
            falta = VOLTA_MIN_S - (y - x)
            if c.get("_livre") and not c["_livre"]["fixo"] and not c.get("rampa") and q.get("_cob") and not p.get("_cob") and 0.01 < falta <= b - a - MIN_S:
                c["t1"] = round(b - falta, 4)
        ar = no_ar(base, cobertos, float(L["duracao"]))
        c, a, b, s = ar[-1] if ar else ({}, 0, 0, 0)
        if c.get("_livre") and base and a < L["fecho_t"] < b - 0.01 and not c.get("rampa"):
            # a última imagem não tem gravação para o fecho inteiro: ela recuava para cima do que já passou. Por baixo do fecho segue quem fala
            if s + (b - a) * float(c.get("vel") or 1.0) > (R._fim_da_fonte(c["_clipe"], s) or 1e9) - FIM_S:
                base[-1]["t1"], c["t1"] = L["duracao"], L["fecho_t"]
                ar = no_ar(base, cobertos, float(L["duracao"]))
        if not any(_acertar_uma(R, ar, x, cobertos, L) for x in ar if x[0].get("_livre") and not x[0].get("rampa")):
            return


def _acertar_uma(R, ar: list[list], x: list, cobertos: list[dict], L: dict) -> bool:
    c, a, b, s = x
    b = min(b, max(a + 0.1, float(L["fecho_t"])))           # por baixo do fecho ninguém vê
    k, vel, clipe = c["_livre"], float(c.get("vel") or 1.0), R.clipe[c["_clipe"]]
    if k.get("fixo"):
        return False
    m, sobre, leva = k["m"], k["sobre"], (b - a) * vel
    vistos = mostrados(R, clipe["arquivo"], [dict(q, t0=t0, t1=t1, s0=s0) for q, t0, t1, s0 in ar if q is not c])
    justos = [(p + PF.CENA_FOLGA_S, q - PF.CENA_FOLGA_S) for p, q in vistos]
    bocas = proibido(R, clipe, m, L, sobre) if sobre else []
    if s + leva <= (R._fim_da_fonte(clipe["id"], s) or 1e9) - FIM_S and comum(s, s + leva, justos) <= 0.05 and comum(s, s + leva, bocas) <= REPETE_MAX_S:
        return False
    onde = f"cobertura {m['id']} ({c['bloco']}, {_br(a)} s): "
    # esticada até o corte seguinte: se encurtar, quem fala volta por um tempo que se vê
    teto = min(b - VOLTA_MIN_S, float(c["t1"]) - 0.2) if b > float(c["t1"]) + 0.01 else b
    for fora in (bocas + vistos, bocas + justos):
        livres = PF._tirar([(k["lo"], float(m["t1"]))], fora)
        maior = max((q - p for p, q in livres), default=0.0)
        for quer in [leva] + [min(maior, (teto - a) * vel)] * bool(sobre):
            if quer < min(MIN_S * vel, leva) - 1e-6 or quer > maior + 1e-6:
                continue
            for ruim in (R._borrado, lambda *y: _virando(R, *y)):
                novo = _escolher(R, clipe["id"], livres, quer, ruim)
                if novo is not None:
                    if quer < leva - 1e-6:
                        c["t1"] = round(a + quer / vel, 4)
                    mover(R, c, novo)
                    return True
    if sobre and comum(s, s + leva, bocas + justos) > REPETE_MAX_S:
        cobertos[:] = [q for q in cobertos if q is not c]
        _avisar(R, onde + "não entrou, até o corte ela traria de volta o que o filme já mostra, ou a pessoa falando outra coisa; fica quem fala")
        return True
    k["fixo"] = True
    if not sobre and comum(s, s + leva, justos) > REPETE_MAX_S:
        _avisar(R, onde + "mostra de novo um trecho que o filme já usa: o material não tem outro pedaço desse momento")
    return False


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
