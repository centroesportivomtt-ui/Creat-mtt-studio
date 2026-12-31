"""SHOW AO VIVO (31/12/2026, prova do cantor na formatura): quando o material é uma apresentação musical, o som do filme é o do show.

Por que existe: o vídeo de um cantor saiu com a voz dele mudada por uma música do banco. O catálogo tinha lido certo («canta no microfone»,
«som banda de forró»), mas o filme sem fala é cortado em cima de uma trilha da biblioteca, e a apresentação virava imagem muda.

Aqui a melhor passagem contínua da apresentação vira a trilha do filme:
1. `achar`: o material é show? Quase todo o tempo filmado é de alguém cantando ou tocando, e o dono não pediu outra música.
2. a passagem: o trecho contínuo de um clipe só com os momentos mais fortes, sem tremor, começando no começo de um momento ou de um verso.
3. a imagem anda junto com o som (a boca casa com a voz): o mesmo clipe no mesmo tempo, com troca de enquadre no ataque da música. Entra imagem de outro
   momento só quando ela não mostra ninguém cantando (o tecladista, a plateia, o telão).
4. sem efeito sonoro, sem transição e sem automação de volume por cima da música de quem está tocando.
"""
from __future__ import annotations

import math
import re

_CANTA = re.compile(r"\b(?:cant(?:a|am|ou|ando|or|ora|ores|oras)|refr[aã]o|dueto)\b", re.I)
_GALO = re.compile(r"\b(?:galo|p[aá]ssaro|passarinho|aves?)\b", re.I)
_TOCA = re.compile(r"\b(?:banda|m[uú]sica ao vivo|ao vivo|solo|teclad\w+|sanfon\w+|viol[aã]o|guitarr\w+|bateria|percuss[aã]o|forr[oó]|arrocha|samba|pagode"
                   r"|instrumental|arranjo|voz e)\b", re.I)
_FALA = re.compile(r"\b(?:fala com|agradece|discurs\w+|entrevist\w+|explica|conversa)\b", re.I)
_QUER_MUSICA = re.compile(r"\b(?:coloc\w+|coloqu\w+|bot\w+|p[oõ]e\w*|ponha|us[ae]\w*|quero|troc\w+)\s+(?:uma?\s+|outra\s+|a\s+)?(?:m[uú]sica|trilha)\b"
                          r"|\bm[uú]sica (?:de fundo|animada|calma|emocionante|instrumental)\b|\btrilha sonora\b", re.I)
_CANTANDO = re.compile(r"\b(?:canta|cantam|cantando|cantou|refr[aã]o|dueto)\b", re.I)      # o verbo: «cantora aguarda no palco» não está cantando
# o que vale mostrar enquanto a voz canta: quem toca, quem assiste, o lugar. O próprio cantor calado enquanto se ouve a voz dele parece erro
_OUTRA = re.compile(r"\b(?:teclad\w+|m[uú]sicos?|sanfoneir\w+|bateris\w+|guitarris\w+|violonis\w+|toca(?:ndo)?|solo|plateia|p[uú]blico|convidad\w+|casa(?:l|is)"
                    r"|dan[cç]arin\w+|m[aã]os|instrumentos?|decora\w+|fachada)\b", re.I)
PARTE_SHOW = 0.75            # parte do tempo lido em que alguém canta ou toca
PARTE_CANTO = 0.5            # e em que o catálogo diz que alguém canta
PESO_DONO = 1.5              # por segundo com quem é o assunto do filme cantando
MIN_S = 8.0                  # passagem mais curta que isto não sustenta um filme
PASSO_S = {5: 3.0, 4: 3.6, 3: 4.2, 2: 4.8, 1: 4.8}      # quanto dura cada enquadre pela energia do momento
ZOOM = (1.0, 1.16)
APOIO_S = (1.6, 2.4)         # imagem de quem não está cantando
APOIO_A_CADA_S = 8.0


def _txt(m: dict) -> str:
    return " ".join(str(m.get(k) or "") for k in ("desc", "acao", "som", "emocao"))


def canta(m: dict) -> bool:
    t = _txt(m)
    return bool(_CANTA.search(t)) and not _GALO.search(t)


def _energia(m: dict) -> int:
    r = re.search(r"energia (\d)", str(m.get("emocao") or ""))
    return int(r.group(1)) if r else int(m.get("nota") or 3)


def achar(cat: dict, pedido: dict | None = None) -> dict | None:
    """{"clipes": [ids]} quando o material é uma apresentação musical; None no resto. O dono que pede outra música é obedecido."""
    if _QUER_MUSICA.search(" ".join(str((pedido or {}).get(k) or "") for k in ("texto", "obrigatorio"))):
        return None
    total = toca = cantado = 0.0
    clipes: dict[str, float] = {}
    for c in cat.get("clipes") or []:
        for m in c.get("momentos") or []:
            d = max(0.0, float(m["t1"]) - float(m["t0"]))
            total += d
            if canta(m):
                cantado += d
                clipes[c["id"]] = clipes.get(c["id"], 0.0) + d
            if canta(m) or _TOCA.search(_txt(m)):
                toca += d
    if total < MIN_S or toca < PARTE_SHOW * total or cantado < PARTE_CANTO * total:
        return None
    return {"clipes": sorted(clipes, key=lambda k: -clipes[k])}


def principal(cat: dict) -> str | None:
    """Quem mais canta no material inteiro (`fala_de` do catálogo): o filme é dele, e a passagem escolhida é a em que ele canta."""
    t: dict[str, float] = {}
    for c in cat.get("clipes") or []:
        for m in c.get("momentos") or []:
            if m.get("fala_de") and canta(m):
                q = str(m["fala_de"]).strip().lower()
                t[q] = t.get(q, 0.0) + float(m["t1"]) - float(m["t0"])
    return max(t, key=t.get) if t else None


def _sobra(a: float, b: float, x: float, y: float) -> float:
    return max(0.0, min(b, y) - max(a, x))


def passagem(R, alvo: float) -> dict | None:
    """O melhor trecho contínuo: {"c": clipe, "ini", "fim"}. Vale nota e energia por segundo; tremor forte, fala com a plateia e filme mais curto que
    o pedido descontam."""
    from motor.etapas import sem_fala as SF
    melhor, dono = None, principal(R.cat)
    for cid in R.show["clipes"]:
        c = R.clipe[cid]
        midia = R.an[c["arquivo"]]["midia"]
        dur = float(midia.get("duracao") or c["dur"]) - 0.15
        if not midia.get("tem_audio", True) or not midia.get("tem_video", True) or dur < min(MIN_S, alvo):
            continue
        D = min(alvo, dur)
        ruins = SF._ruins(R, c)
        ms = c.get("momentos") or []
        for ini in sorted({0.0, *(float(m["t0"]) for m in ms), *(max(0.0, float(f["t0"]) - 0.2) for f in c.get("falas") or [])}):
            ini = round(min(ini, dur - D), 3)
            fim = ini + D
            s = sum(_sobra(ini, fim, float(m["t0"]), float(m["t1"])) * ((float(m.get("nota") or 3) + _energia(m)) / 2
                    - (0 if canta(m) else 1.5) + (PESO_DONO if dono and str(m.get("fala_de") or "").strip().lower() == dono else 0) - (2.5 if _FALA.search(_txt(m)) else 0)) for m in ms) / D
            s -= 3.0 * sum(_sobra(ini, fim, a, b) for a, b in ruins) / D + 2.0 * (1 - D / alvo)
            if melhor is None or s > melhor[0] + 1e-6:
                melhor = (s, {"c": c, "ini": ini, "fim": round(fim, 3)})
    return melhor[1] if melhor else None


def _ataques(R, c: dict, ini: float, fim: float) -> list[tuple[float, float]]:
    """[(instante no filme, força)] das entradas de som da passagem (bumbo, palma, começo de verso). O celular na plateia mistura voz e banda e o
    andamento quase nunca se deixa medir (prova do cantor: nenhum dos três clipes); o ataque, sim. Vazio: o corte fica na conta do tempo."""
    try:
        import numpy as np
        x, sr = R.ouvido.audio(R.an[c["arquivo"]]["derivados"]["audio_wav"]), 16000
        t = np.asarray(x[int(ini * sr):int(fim * sr)], np.float32)
        h, w = 160, 512
        q = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(t, w)[::h] * np.hanning(w), axis=1))
        lg = np.log1p(50 * q)
        fl = np.maximum(0, np.diff(lg, axis=0, prepend=lg[:1])).sum(1)
        fl -= np.convolve(fl, np.ones(41) / 41, "same")
        pico = np.flatnonzero((fl[1:-1] >= fl[:-2]) & (fl[1:-1] > fl[2:]) & (fl[1:-1] > fl.std())) + 1
        return [(round((int(k) * h + w / 2) / sr, 3), float(fl[k])) for k in pico]
    except Exception:  # noqa: BLE001 - sem medida o filme sai igual, só não casa o corte com o ataque
        return []


def _no_ataque(t: float, ats: list[tuple[float, float]], folga: float = 0.4) -> float:
    perto = [a for a in ats if abs(a[0] - t) <= folga]
    return max(perto, key=lambda a: a[1])[0] if perto else t


def cortes(ms: list[dict], ini: float, D: float, ats: list[tuple[float, float]]) -> list[float]:
    """Função pura: os instantes de troca de enquadre no filme (sem 0 e D), pela energia do momento e no ataque mais forte por perto."""
    out, t = [], 0.0
    while True:
        m = next((m for m in ms if float(m["t0"]) <= ini + t < float(m["t1"])), None)
        p = PASSO_S.get(_energia(m) if m else 3, 4.2)
        prox = _no_ataque(t + p, ats)
        if prox > D - 1.5:
            return out
        out.append(round(prox, 4))
        t = prox


def _apoios(R, passa: dict) -> list[dict]:
    """Momentos sem ninguém cantando, fora da passagem escolhida, do melhor para o pior: {"cid", "s0", "s1"}."""
    from motor.etapas import sem_fala as SF
    out = []
    for i, c in enumerate(R.cat["clipes"]):
        for m in c.get("momentos") or []:
            if _CANTANDO.search(_txt(m)) or m.get("fala_de") or int(m.get("nota") or 0) < 3 or _FALA.search(_txt(m)) \
                    or not _OUTRA.search(" ".join(str(m.get(k) or "") for k in ("desc", "acao"))):
                continue
            for w in SF._janelas_do_clipe(R, c, i, [m]):
                if c["id"] == passa["c"]["id"] and _sobra(w["a"], w["b"], passa["ini"], passa["fim"]) > 0:
                    continue
                if w["b"] - w["a"] >= APOIO_S[0]:
                    out.append({"cid": c["id"], "s0": w["a"], "s1": w["b"], "q": w["q"]})
    return sorted(out, key=lambda x: -x["q"])


def resolver(R) -> dict:
    from motor.etapas import sem_fala as SF
    from motor.etapas.resolvedor import ErroResolucao
    d = R.d
    alvo = float(d["duracao_alvo"])
    passa = passagem(R, alvo)
    if passa is None:
        raise ErroResolucao(["show ao vivo: nenhum clipe com som tem uma passagem contínua que sirva"])
    c, ini = passa["c"], passa["ini"]
    D = round(math.floor((passa["fim"] - ini) * 30) / 30, 4)
    if D < alvo - 0.5:
        R.avisos.append(f"show ao vivo: a maior passagem contínua tem {D:.0f} s (o alvo era {alvo:.0f} s); o filme fica do tamanho dela")
    ats = _ataques(R, c, ini, ini + D)
    n = len(d["blocos"])
    ms = c.get("momentos") or []
    ts = [0.0] + cortes(ms, ini, D, ats) + [D]
    # os blocos repartem o filme por igual; a borda de cada um é o corte mais perto (sem corte sobrando, a divisão exata)
    bordas = [0.0]
    for k in range(1, n):
        livres = [x for x in ts[1:-1] if x > bordas[-1] + 1e-6]
        bordas.append(min(livres, key=lambda x: abs(x - D * k / n)) if len(livres) >= n - k else round(bordas[-1] + (D - bordas[-1]) / (n - k + 1), 4))
    bordas.append(D)
    blocos = [{"id": b["id"], "funcao": b["funcao"], "intensidade": b["intensidade"], "t0": bordas[i], "t1": bordas[i + 1]} for i, b in enumerate(d["blocos"])]
    ts = sorted({*ts, *bordas})
    fecho_dur = float(R.m["fecho"]["dur"])
    fecho_t = round(max(blocos[-1]["t0"], D - fecho_dur), 4)
    apoios, ultimo_apoio, planos = _apoios(R, passa), 0.0, []

    def bloco(t):
        return next((b["id"] for b in blocos if b["t0"] - 1e-6 <= t < b["t1"] - 1e-6), blocos[-1]["id"])

    for a, b in zip(ts, ts[1:]):
        if apoios and a - ultimo_apoio >= APOIO_A_CADA_S and b < fecho_t:      # nunca na abertura nem no fecho
            x = apoios.pop(0)
            dur = min(APOIO_S[1], x["s1"] - x["s0"], b - a)
            if b - a - dur < 1.0:
                dur = b - a if b - a <= x["s1"] - x["s0"] else max(APOIO_S[0], b - a - 1.0)
            s0 = x["s0"] + (x["s1"] - x["s0"] - dur) / 2       # o meio do momento: nas pontas ainda há alguém acabando de cantar
            planos.append(R._plano("P", bloco(a), a, a + dur, x["cid"], s0))
            a, ultimo_apoio = round(a + dur, 4), a + dur
            if b - a < 0.05:
                continue
        z = ZOOM[sum(p["_clipe"] == c["id"] for p in planos) % 2]              # aberto, fechado: a troca se lê como corte
        cx, cy = R._enquadre(c["id"], ini + a, 1.0, 1.0)[0][2:4]
        planos.append(R._plano("P", bloco(a), a, b, c["id"], ini + a, kf=[[0, z, cx, cy], [1, z, cx, cy]]))      # o tempo do som: a boca casa com a voz
    if hasattr(R, "_qualidade_planos"):
        R._qualidade_planos(planos)
    R._ampliados = {}
    for i, p in enumerate(planos):
        p["id"] = f"P{i:02d}"
        p.pop("_clipe", None)
        if (amp := p.pop("_amp", 1.0)) > 1.0 + 1e-3:
            R._ampliados[p["id"]] = amp
    L = {"blocos": blocos, "voz": [], "cobs": [], "janelas": {}, "fecho_t": fecho_t, "duracao": D}
    motion, _fx, _sfx = R._motion(L)
    motion = [m for m in motion if m.get("modelo") != "transicao"]
    trilha = {"chave": R.an[c["arquivo"]]["arquivo"]["chave"], "bpm": None, "fase": 0.0, "emendas": [[0.0, ini, round(ini + D, 4), 0.05]],
              "ganho_db": -14, "ducking": {"db": 0.0, "desce": 0.4, "sobe": 0.55}, "show": {"clipe": c["id"], "ini": ini}}
    R.avisos.append(f"show ao vivo: o som do filme é o da apresentação ({c['id']}, a partir de {ini:.1f} s), sem música do banco")
    return SF.montar_edl(R, L, planos, motion, [], [], trilha, {"modo": "show"})
