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

# só o verbo: «cantor» e «cantora» dizem quem é, não que está cantando (o depoimento de uma cantora perdia a fala)
_CANTA = re.compile(r"\b(?:canta|cantam|cantou|cantando|refr[aã]o|dueto|solta a voz|retoma a m[uú]sica|repete (?:o )?verso"
                    r"|interpreta(?:ndo|m)? (?:a |o |uma |um )?(?:can[cç][aã]o|m[uú]sica|forr[oó]|refr[aã]o|sucesso|hino|samba|cl[aá]ssico)|vocalista (?:se )?apresenta)\b", re.I)
_GALO = re.compile(r"\b(?:galo|p[aá]ssaro|passarinho|aves?)\b", re.I)
_TOCA = re.compile(r"\b(?:banda|m[uú]sica ao vivo|ao vivo|solo|teclad\w+|sanfon\w+|viol[aã]o|guitarr\w+|bateria|percuss[aã]o|forr[oó]|arrocha|samba|pagode"
                   r"|instrumental|arranjo|voz e)\b", re.I)
_FALA = re.compile(r"\b(?:fal(?:a|am|ando|ou)|agradece\w*|discurs\w+|entrevist\w+|explic\w+|convers\w+|convid(?:a|am|ando|ou)|depoimento|cont(?:a|ando) (?:que|como|sobre|a hist)"
                   r"|responde\w*|apresenta (?:o|a|os|as|sua|seu)|pergunta\w*|diz(?:endo)?)\b", re.I)
# fala com a câmera ou com quem assiste ao vídeo: mesmo que a frase cite o canto («explica como canta»), o momento é de fala
_FALA_MESMO = re.compile(r"\b(?:fal(?:a|am|ando|ou) (?:que|sobre|d[aeo]s?)|diz(?:endo|em)? (?:que|como)|anunci\w+|relat\w+|coment\w+|narr\w+|locutor\w*|locu[cç][aã]o"
                         r"|cont(?:a|am|ando|ou) (?:que|como|sobre)|explic\w+|convid(?:a|am|ando|ou)|depoimento|entrevist\w+|discurs\w+|fal(?:a|am|ando) (?:para|pra|com|[aà]) (?:a )?c[aâ]mera)\b", re.I)
# conversa de fundo é ambiente, não é o assunto; e quando a leitura diz o que se OUVE e o que se ouve é fala, ninguém está cantando
_AO_FUNDO = re.compile(r"\b(?:convers\w+|falas?|falando|vozes|gente)\b[^.,;]{0,20}\b(?:ao|de) fundo\b", re.I)
# evento: alguém fala (ou atende, ou apresenta) com a banda cantando atrás: o assunto é quem fala
_FALA_ANTES = re.compile(r"\b(?:fal(?:a|am|ando|ou)|rep[oó]rter|apresentador\w*)\b.*\b(?:canta|cantam|cantou|cantando|refr[aã]o)\b"
                         r"|\b(?:canta|cantam|cantando) (?:ao|de) fundo\b", re.I)
_SOM_FALA = re.compile(r"^(?!.*(?:banda|m[uú]sica|cant|forr[oó]|teclad)).*\bfalando\b|^\W*(?:fala|voz (?:d[aeo]s? )?(?:falad\w+|apresentador\w*|locutor\w*|narrador\w*)|discurso|depoimento|entrevista|locu[cç][aã]o|narra[cç][aã]o)\b", re.I)
_MUSICA = r"(?:m[uú]sicas?|trilha(?: sonora)?)"
_QUER_MUSICA = re.compile(rf"\b(?:coloc\w+|coloqu\w+|bot\w+|p[oõ]e\w*|ponha|us[ae]\w*|quero|troc\w+|troqu\w+|mud\w+)\s+(?:(?:uma?|outra|a|nova)\s+)*{_MUSICA}\b"
                          rf"|\bm[uú]sica (?:de fundo|animada|calma|emocionante|instrumental)\b|\btrilha sonora\b|\b(?:outra|nova) {_MUSICA}\b", re.I)
_NAO_QUER_ANTES = re.compile(r"\b(?:n[aã]o|nem|nunca|jamais)\b", re.I)
_NAO_QUER = re.compile(r"\b(?:n[aã]o|nem|nunca|jamais|sem|tir\w+|remov\w+|retir\w+)\b", re.I)
# a música que já está na gravação: «usa a música do show», «quero a música original», «deixa o som dele»
_DO_SHOW = re.compile(r"\b(?:m[uú]sica|som|[aá]udio|voz|trilha)\s+(?:original|ao vivo|d(?:ele|ela|eles|elas)|d[oa]s? (?:show|banda|cantor\w*|v[ií]deo|grava\w+|pr[oó]pri\w+|palco|m[uú]sicos?)"
                      r"|que est[aá] tocando|tod[ao]\b|inteir[ao]|complet[ao]|do (?:come[cç]o|in[ií]cio|refr[aã]o)"
                      r"|que (?:ele|ela|eles|elas|a banda|o cantor|a cantora) (?:cant|toc|est)\w+)", re.I)
# o que vale mostrar enquanto a voz canta: quem toca, quem assiste, o lugar. O próprio cantor calado enquanto se ouve a voz dele parece erro
_OUTRA = re.compile(r"\b(?:teclad\w+|m[uú]sicos?|sanfoneir\w+|bateris\w+|guitarris\w+|violonis\w+|toca(?:ndo)?|solo|plateia|p[uú]blico|convidad\w+|casa(?:l|is)"
                    r"|dan[cç]arin\w+|m[aã]os|instrumentos?|decora\w+|fachada)\b", re.I)
PARTE_SHOW = 0.75            # parte do tempo lido em que alguém canta ou toca
PARTE_CANTO = 0.5            # e em que o catálogo diz que alguém canta
PARTE_FALA = 0.2             # mais que isto de fala: o filme é de fala, e show nenhum tira a voz dela (depoimento, convite e discurso contam em dobro;
#                              o agradecimento à plateia no fim da música cabe num show)
PESO_DONO = 1.5              # por segundo com quem é o assunto do filme cantando
MIN_S = 8.0                  # passagem mais curta que isto não sustenta um filme
PASSO_ANTES_S = {5: 3.0, 4: 3.6, 3: 4.2, 2: 4.8, 1: 4.8}      # o show entregue antes do ritmo novo não muda de corte num ajuste
PASSO_S = {5: 2.2, 4: 2.6, 3: 3.0, 2: 3.4, 1: 3.4}      # quanto dura cada enquadre pela energia do momento
ZOOM = (1.0, 1.16)
APOIO_S = (1.6, 2.4)         # imagem de quem não está cantando
APOIO_A_CADA_S = 8.0


def _txt(m: dict) -> str:
    return " ".join(str(m.get(k) or "") for k in ("desc", "acao", "som", "emocao"))


# troca o som do show por outro: «troca a música do show por outra», «tira o som original e põe uma animada», «no lugar da voz dele»
_TROCA_SHOW = re.compile(r"\b(?:troc\w+|troqu\w+|substitu\w+|tir\w+|remov\w+|retir\w+|no lugar d)\b.*", re.I)


def canta(m: dict) -> bool:
    t = _txt(m)
    return bool(_CANTA.search(t)) and not _GALO.search(t) and not _FALA_MESMO.search(t) and not _FALA_ANTES.search(str(m.get("desc") or "")) and not _SOM_FALA.search(str(m.get("som") or ""))


def fala(m: dict) -> bool:
    return bool(_FALA.search(_AO_FUNDO.sub(" ", _txt(m))) or _SOM_FALA.search(str(m.get("som") or "")))


def quer_outra_musica(texto: str) -> bool:
    """O dono pediu música que não é a do show? Frase por frase, a última que decide vale. «Não coloca música por cima da voz dele», «sem música
    de fundo» e «usa a música do show» pedem justamente o som da gravação."""
    outra = False
    for f in re.split(r"[.;!?,\n]+|\bmas\b", str(texto or "")):
        q, dele = _QUER_MUSICA.search(f), _DO_SHOW.search(f)
        if dele and (t := _TROCA_SHOW.search(f[:dele.end()])) and not _NAO_QUER_ANTES.search(f[:t.start()]) \
                and re.search(rf"\bpor (?:um|outr)\w*|\b(?:p[oõ]e|ponha|bot\w+|coloc\w+|coloqu\w+)\b[^.]*{_MUSICA}", f[dele.end():], re.I):
            outra = True
        elif dele or re.search(rf"\b(?:essa|esta|a pr[oó]pria) {_MUSICA}\b", f, re.I):
            outra = False
        elif q:
            outra = not _NAO_QUER.search(f[:q.end()])
    return outra


def cabe(R) -> bool:
    """Algum clipe do show tem som e duração para uma passagem contínua? Sem isso o filme segue o caminho de sempre."""
    alvo = float(R.d.get("duracao_alvo") or 0) or MIN_S
    return any(_duracao(R, R.clipe[cid]) >= min(MIN_S, alvo) for cid in R.show["clipes"] if cid in R.clipe)


def _duracao(R, c: dict) -> float:
    midia = (R.an.get(c["arquivo"]) or {}).get("midia") or {}
    if not midia.get("tem_audio", True) or not midia.get("tem_video", True):
        return 0.0
    return float(midia.get("duracao") or c["dur"]) - 0.15


def _energia(m: dict) -> int:
    r = re.search(r"energia (\d)", str(m.get("emocao") or ""))
    return int(r.group(1)) if r else int(m.get("nota") or 3)


def achar(cat: dict, pedido: dict | None = None) -> dict | None:
    """{"clipes": [ids]} quando o material é uma apresentação musical; None no resto. O dono que pede outra música é obedecido."""
    p = pedido or {}
    partes = [p.get("texto"), *(p.get("obrigatorio") or [] if isinstance(p.get("obrigatorio"), list) else [p.get("obrigatorio")])]
    aj = p.get("_ajustes_do_dono")
    partes += aj if isinstance(aj, (list, tuple)) else [aj]
    if quer_outra_musica(". ".join(str(x.get("texto") if isinstance(x, dict) else x) for x in partes if x)):
        return None
    total = toca = cantado = falado = 0.0
    clipes: dict[str, float] = {}
    for c in cat.get("clipes") or []:
        for m in c.get("momentos") or []:
            d = max(0.0, float(m["t1"]) - float(m["t0"]))
            total += d
            if canta(m):
                cantado += d
                clipes[c["id"]] = clipes.get(c["id"], 0.0) + d
            if canta(m) or (_TOCA.search(_txt(m)) and not fala(m)):
                toca += d
            elif fala(m):
                falado += d * (2 if _FALA_MESMO.search(_txt(m)) else 1)
    if total < MIN_S or toca < PARTE_SHOW * total or cantado < PARTE_CANTO * total or falado > PARTE_FALA * total:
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
        dur = _duracao(R, c)
        if dur < min(MIN_S, alvo):
            continue
        D = min(alvo, dur)
        ruins = SF._ruins(R, c)
        ms = c.get("momentos") or []
        for ini in sorted({0.0, *(float(m["t0"]) for m in ms), *(max(0.0, float(f["t0"]) - 0.2) for f in c.get("falas") or [])}):
            ini = round(min(ini, dur - D), 3)
            fim = ini + D
            s = sum(_sobra(ini, fim, float(m["t0"]), float(m["t1"])) * ((float(m.get("nota") or 3) + _energia(m)) / 2
                    - (0 if canta(m) else 1.5) + (PESO_DONO if dono and str(m.get("fala_de") or "").strip().lower() == dono else 0) - (2.5 if fala(m) else 0)) for m in ms) / D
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


def cortes(ms: list[dict], ini: float, D: float, ats: list[tuple[float, float]], passo: dict[int, float] | None = None) -> list[float]:
    """Função pura: os instantes de troca de enquadre no filme (sem 0 e D), pela energia do momento e no ataque mais forte por perto."""
    out, t = [], 0.0
    while True:
        m = next((m for m in ms if float(m["t0"]) <= ini + t < float(m["t1"])), None)
        p = (passo or PASSO_S).get(_energia(m) if m else 3, 3.0)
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
            if _CANTA.search(_txt(m)) or m.get("fala_de") or int(m.get("nota") or 0) < 3 or fala(m) \
                    or not _OUTRA.search(" ".join(str(m.get(k) or "") for k in ("desc", "acao"))):
                continue
            for w in SF._janelas_do_clipe(R, c, i, [m]):
                if c["id"] == passa["c"]["id"] and _sobra(w["a"], w["b"], passa["ini"], passa["fim"]) > 0:
                    continue
                if w["b"] - w["a"] >= APOIO_S[0]:
                    out.append({"cid": c["id"], "s0": w["a"], "s1": w["b"], "q": w["q"]})
    return sorted(out, key=lambda x: -x["q"])


def _dur_do_apoio(enquadre: float, tem: float) -> float | None:
    """Quanto o apoio ocupa do enquadre: ele inteiro quando é curto, ou uma parte que deixe pelo menos 1 s para voltar a quem canta (menos que
    isso lê como clarão). None: não cabe direito, fica para o próximo."""
    if APOIO_S[0] <= enquadre <= min(APOIO_S[1] + 0.2, tem):
        return enquadre
    return min(APOIO_S[1], tem, enquadre - 1.0) if min(tem, enquadre - 1.0) >= APOIO_S[0] else None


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
    antes = (getattr(R, "musica_anterior", None) or {}).get("show")
    ts = [0.0] + cortes(ms, ini, D, ats, PASSO_ANTES_S if antes and not antes.get("ritmo") else None) + [D]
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
        if apoios and a - ultimo_apoio >= APOIO_A_CADA_S and b < fecho_t and (dur := _dur_do_apoio(b - a, apoios[0]["s1"] - apoios[0]["s0"])):
            x = apoios.pop(0)                                                  # nunca na abertura nem no fecho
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
              "ganho_db": -14, "ducking": {"db": 0.0, "desce": 0.4, "sobe": 0.55}, "show": {"clipe": c["id"], "ini": ini, **({} if antes and not antes.get("ritmo") else {"ritmo": 2})}}
    R.avisos.append(f"show ao vivo: o som do filme é o da apresentação ({c['id']}, a partir de {ini:.1f} s), sem música do banco")
    return SF.montar_edl(R, L, planos, motion, [], [], trilha, {"modo": "show"})
