"""21/12 (pedido da produção, depois das provas 13 a 15: «cada prova acha 1 caso de borda novo, a 30 min por caso»). Um validador
único das invariantes do render, rodado antes de toda montagem: conserta o que tem conserto sem decidir nada e devolve o que
sobra. `consertar(edl)` -> (notas dos consertos, problemas que ficaram).

Invariantes (todas de tempo e de estrutura; nenhuma muda o filme além do mínimo):
- plano: t1 > t0, vel > 0, s0 >= 0, duração >= PLANO_MINIMO_S (menor sai e o vizinho cobre), rampa com keyframes em 0..1 e vel > 0;
- trilha de planos: buraco de até BURACO_MAX_S (pisca preto de 1 a 7 quadros) fecha com o anterior esticando, e sobreposição de
  até SOBRE_MAX_S (arredondamento) encolhe o anterior. Buraco maior é tela preta ou camada de tela cheia de propósito, e
  sobreposição maior é plano por cima de outro: ficam (varredura de 21/12 em 206 EDLs: Super Kal começa 0,85 s no preto com o
  gancho, p_aa0beb1a6e põe P03r0 dentro de P03r1). Plano que começa depois do fim sai, o que passa do fim é aparado;
- camadas (motion), efeitos, sfx e fx: ate > de, dentro de [0, duração] (aparadas; a que some sai);
- voz: t0 < t1, s0 < s1, dentro do filme;
- legenda: palavras com t0 <= t1, dentro do filme, em ordem; y_trechos com t0 < t1 e y em 0..1."""
from __future__ import annotations

PLANO_MINIMO_S = 1.5 / 30.0
TOL = 1.0 / 30.0
BURACO_MAX_S = 0.25
SOBRE_MAX_S = 0.1


def _f(x, padrao=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return padrao


def _rampa_ok(r) -> bool:
    if not isinstance(r, list) or not r:
        return False
    try:
        us = [float(k[0]) for k in r]
        vs = [float(k[1]) for k in r]
    except (TypeError, ValueError, IndexError):
        return False
    return all(0.0 <= u <= 1.0 for u in us) and us == sorted(us) and all(v >= 0 for v in vs)   # 0 = congelado (proposital)


def consertar(edl: dict) -> tuple[list[str], list[str]]:
    notas, probs = [], []
    dur = _f(edl.get("duracao"))
    if dur <= 0:
        return notas, ["filme sem duração"]
    # --- planos
    pl = []
    for p in sorted(edl.get("planos") or [], key=lambda p: _f(p.get("t0"))):
        if _f(p.get("vel", 1.0), 1.0) <= 0:
            p["vel"] = 1.0
            notas.append(f"{p.get('id')}: velocidade {p.get('vel')} inválida vira 1,0")
        if _f(p.get("s0")) < 0:
            notas.append(f"{p.get('id')}: começo na fonte negativo ({p.get('s0')}) vira 0")
            p["s0"] = 0.0
        if p.get("rampa") is not None and not _rampa_ok(p.get("rampa")):
            notas.append(f"{p.get('id')}: rampa inválida sai (velocidade constante)")
            p.pop("rampa", None)
        if _f(p.get("t0")) >= dur - 1e-6:
            notas.append(f"{p.get('id')}: começa depois do fim do filme e sai")
            continue
        if _f(p.get("t1")) > dur + 1e-6:
            notas.append(f"{p.get('id')}: passava do fim do filme ({_f(p.get('t1')):.3f} > {dur:.3f}) e foi aparado")
            p["t1"] = round(dur, 4)
        if _f(p.get("t1")) <= _f(p.get("t0")):
            notas.append(f"{p.get('id')}: plano sem duração sai")
            continue
        pl.append(p)
    # buracos e sobreposições
    for a, b in zip(pl, pl[1:]):
        fa, ib = _f(a["t1"]), _f(b["t0"])
        if 1e-4 < ib - fa <= BURACO_MAX_S:
            notas.append(f"{a.get('id')}->{b.get('id')}: buraco de {(ib - fa) * 1000:.0f} ms fechado (o anterior estica)")
            a["t1"] = b["t0"]
        elif 1e-4 < fa - ib <= SOBRE_MAX_S:
            notas.append(f"{a.get('id')}->{b.get('id')}: sobreposição de {(fa - ib) * 1000:.0f} ms (o anterior encolhe)")
            a["t1"] = b["t0"]
    pl = [p for p in pl if _f(p["t1"]) - _f(p["t0"]) > 1e-6]
    if pl and 1e-4 < _f(pl[0]["t0"]) <= BURACO_MAX_S:
        notas.append(f"{pl[0].get('id')}: o filme começava sem imagem ({_f(pl[0]['t0']) * 1000:.0f} ms); o primeiro plano começa em 0")
        pl[0]["s0"] = round(max(0.0, _f(pl[0].get("s0")) - _f(pl[0]["t0"]) * _f(pl[0].get("vel", 1.0), 1.0)), 4)
        pl[0]["t0"] = 0.0
    if pl and 1e-4 < dur - _f(pl[-1]["t1"]) <= BURACO_MAX_S:
        notas.append(f"{pl[-1].get('id')}: o filme acabava sem imagem ({(dur - _f(pl[-1]['t1'])) * 1000:.0f} ms); o último estica")
        pl[-1]["t1"] = round(dur, 4)
    # menores que um quadro e meio
    fica = []
    for i, p in enumerate(pl):
        d = _f(p["t1"]) - _f(p["t0"])
        if d >= PLANO_MINIMO_S or len(pl) == 1:
            fica.append(p)
            continue
        if fica:
            fica[-1]["t1"] = p["t1"]
        elif i + 1 < len(pl):
            nx = pl[i + 1]
            nx["s0"] = round(max(0.0, _f(nx.get("s0")) - d * _f(nx.get("vel", 1.0), 1.0)), 4)
            nx["t0"] = p["t0"]
        notas.append(f"{p.get('id')} ({d * 1000:.0f} ms, menos de um quadro) saiu; o vizinho cobre o tempo dele")
    if "planos" in edl:
        edl["planos"] = fica
    if not fica:
        probs.append("filme sem nenhum plano de imagem")
    # --- camadas com de/ate
    for lista in ("motion", "efeitos", "fx", "sfx"):
        if not isinstance(edl.get(lista), list):
            continue
        out = []
        for m in edl[lista]:
            if not isinstance(m, dict) or "de" not in m:
                out.append(m)
                continue
            de, ate = _f(m.get("de")), _f(m.get("ate"), _f(m.get("de")))
            if "ate" not in m:
                if de < 0 or de > dur:
                    notas.append(f"{lista} {m.get('id')}: em {de:.2f} s, fora do filme, saiu")
                    continue
                out.append(m)
                continue
            de2, ate2 = max(0.0, de), min(dur, ate)
            if ate2 - de2 <= 0.04:
                notas.append(f"{lista} {m.get('id')}: {de:.2f}-{ate:.2f} s fora do filme ou sem duração, saiu")
                continue
            if (de2, ate2) != (de, ate):
                notas.append(f"{lista} {m.get('id')}: {de:.2f}-{ate:.2f} s aparado para caber no filme")
                m["de"], m["ate"] = round(de2, 4), round(ate2, 4)
            out.append(m)
        edl[lista] = out
    # --- voz
    for v in edl.get("voz") or []:
        if _f(v.get("t1")) <= _f(v.get("t0")):
            probs.append(f"voz {v.get('id')}: t1 <= t0")
        if "s1" in v and "s0" in v and _f(v.get("s1")) <= _f(v.get("s0")):
            probs.append(f"voz {v.get('id')}: s1 <= s0 na fonte")
        if _f(v.get("t0")) < -1e-3 or _f(v.get("t1")) > dur + TOL:
            probs.append(f"voz {v.get('id')}: fora do filme ({_f(v.get('t0')):.2f}-{_f(v.get('t1')):.2f} de {dur:.2f})")
    # --- legenda
    lg = edl.get("legendas") if isinstance(edl.get("legendas"), dict) else None
    if lg:
        pal = [w for w in lg.get("palavras") or [] if isinstance(w, dict)]
        boas = [w for w in pal if _f(w.get("t1"), _f(w.get("t0"))) >= _f(w.get("t0")) and -1e-3 <= _f(w.get("t0")) <= dur + TOL]
        if len(boas) != len(pal):
            notas.append(f"legenda: {len(pal) - len(boas)} palavra(s) fora do filme ou com tempo invertido saíram")
            lg["palavras"] = boas
        if [ _f(w.get("t0")) for w in boas] != sorted(_f(w.get("t0")) for w in boas):
            lg["palavras"] = sorted(boas, key=lambda w: _f(w.get("t0")))
            notas.append("legenda: palavras em ordem do tempo")
        trs = lg.get("y_trechos")
        if isinstance(trs, list):
            ok = [t for t in trs if isinstance(t, list) and len(t) == 3 and _f(t[1]) > _f(t[0]) and 0.0 <= _f(t[2]) <= 1.0]
            if len(ok) != len(trs):
                notas.append(f"legenda: {len(trs) - len(ok)} altura(s) inválida(s) saíram")
                lg["y_trechos"] = ok
    return notas, probs
