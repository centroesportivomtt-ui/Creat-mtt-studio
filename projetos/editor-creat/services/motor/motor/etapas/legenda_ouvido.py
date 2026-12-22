"""22/12: a legenda de um filme que nasceu ANTES do segundo ouvido (etapas/ouvido_cerebro.py) comparada com o que ele ouviu.

`velhas(edl, ouvidos)` acha a palavra que o segundo ouvido corrigiu e que a legenda ainda mostra errada («sonduria», «temos bom
garoto»). Só olha o que ELE trocou, no tempo da fonte: palavra corrigida à mão, legenda reescrita pelo diretor e filme novo (que já
nasce do texto certo) nunca são acusados. Troca que só muda o jeito de falar (para/pra, está/tá) não segura filme nenhum.
`refazer(edl, ids, pp)` escreve de novo a legenda das peças acusadas a partir das palavras corrigidas, sem mexer na fala, no corte
nem na imagem: é conserto de graça."""
from __future__ import annotations

from motor.etapas.qa import legenda_palavras as LP

FOLGA_S = 0.3


def _junta(txts) -> str:
    return "".join("".join(f for f in LP.fichas(t) if f != "r") for t in txts)


def _leve(txt) -> bool:
    """Só palavra comum ou de fala, sem número: não vale segurar o filme."""
    fs = LP.fichas(txt)
    return not any(ch.isdigit() for ch in str(txt)) and all(f in LP.COMUNS or f in LP.FALA_ORAL or f in LP.SEM_DESTAQUE for f in fs)


def ouvidos(edl: dict, fontes) -> dict:
    """{fonte: transcricao.ouvido} das gravações da voz (analise.json ao lado do áudio)."""
    import json
    import pathlib
    out = {}
    for fid in sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}):
        try:
            arq = pathlib.Path(fontes.audio(fid)).parent / "analise.json"
            ouv = json.loads(arq.read_text(encoding="utf-8"))["transcricao"].get("ouvido")
        except Exception:  # noqa: BLE001 - clipe pronto ou sem análise
            ouv = None
        if isinstance(ouv, dict):
            out[fid] = ouv
    return out


def vozes_de_fora(voz: list[dict], fora_por_fonte: dict) -> list[list[float]]:
    """[[t0, t1]] no tempo do filme do que foi dito por quem está fora da câmera (`legendas.vozes`: o estilo pode dar outra cor)."""
    out = []
    for v in voz or []:
        vel, s0, s1, t0 = float(v.get("vel", 1.0) or 1.0), float(v["s0"]), float(v["s1"]), float(v["t0"])
        for a, b in fora_por_fonte.get(v.get("fonte")) or []:
            a, b = max(float(a), s0), min(float(b), s1)
            if b - a >= 0.08:
                out.append([round(t0 + (a - s0) / vel, 3), round(t0 + (b - s0) / vel, 3)])
    return sorted(out)


def presente(v: dict, w, pp: dict | None) -> bool:
    """A palavra da legenda está na transcrição de HOJE, no mesmo tempo da fonte: não é erro, mesmo que uma igual tenha saído ao lado."""
    if not pp:
        return False
    m = (float(w[0]) + float(w[1])) / 2
    s = float(v["s0"]) + (m - float(v["t0"])) * float(v.get("vel", 1.0) or 1.0)
    pal = pp.get(v.get("fonte")) or []
    if LP._par(pal, s, w[2]) is not None:
        return True
    if not any(ch.isdigit() for ch in str(w[2])):
        return False
    alvo = _junta([w[2]])                                       # o número que a legenda juntou («49» + «centavos», «9» + «99»)
    return bool(alvo) and alvo in _junta([p[2] for p in pal if abs((float(p[0]) + float(p[1])) / 2 - s) < 0.5])


def velhas(edl: dict, ouv: dict, pp: dict | None = None) -> list[dict]:
    """[{peca, t0, de, para}]: o que a legenda ainda mostra do jeito que a transcrição errou. `pp`: as palavras de hoje das fontes."""
    pal = (edl.get("legendas") or {}).get("palavras") or []
    out = []
    for v in edl.get("voz") or []:
        vel, s0, s1, t0 = float(v.get("vel", 1.0) or 1.0), float(v["s0"]), float(v["s1"]), float(v["t0"])
        for tr in (ouv.get(v.get("fonte")) or {}).get("trocas") or []:
            a, b = float(tr["s"]), float(tr.get("e") or tr["s"])
            de, para = str(tr.get("de") or ""), str(tr.get("para") or "")
            if not de or b < s0 or a > s1 or (_leve(de) and _leve(para)):
                continue
            fa, fb = t0 + (a - s0) / vel - FOLGA_S, t0 + (b - s0) / vel + FOLGA_S
            perto = [w for w in pal if fa <= (float(w[0]) + float(w[1])) / 2 <= fb
                     and float(v["t0"]) - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= float(v["t1"]) + 0.05]
            perto = [w for w in perto if not presente(v, w, pp)]
            if not perto:
                continue
            tela, certo = _junta(w[2] for w in perto), _junta(para.split())
            if certo and certo in tela:
                continue
            erradas = {_junta([x]) for x in de.split()} - {_junta([x]) for x in para.split()} - {""}
            if (_junta(de.split()) and _junta(de.split()) in tela) or any(_junta([w[2]]) in erradas for w in perto):
                out.append({"peca": v["id"], "t0": round(float(perto[0][0]), 2), "de": de, "para": para})
    return out


def _destacar(antes: list, novas: list) -> None:
    """A palavra grande continua no mesmo ponto do filme quando ainda vale; a que não vende nada perde o destaque. No lugar."""
    for w in antes:
        if len(w) < 4 or not w[3]:
            continue
        m = (float(w[0]) + float(w[1])) / 2
        cand = [n for n in novas if LP.pode_destacar(n[2]) and abs((float(n[0]) + float(n[1])) / 2 - m) < 0.6]
        if cand:
            igual = [n for n in cand if LP.fichas(n[2]) == LP.fichas(w[2])]
            max(igual or cand, key=lambda n: (any(c.isdigit() for c in n[2]), len(n[2])))[3] = 1


def _uma_por_pagina(leg: dict) -> None:
    """Legenda cinética e de cinema: a página nova não pode sair com duas palavras gigantes. A mesma escolha do resolvedor. No lugar."""
    if leg.get("modelo") not in ("legenda_cinetica", "legenda_cinema"):
        return
    from motor.etapas.montagem.overlay import paginas_cineticas
    pal = leg["palavras"]
    for pag in paginas_cineticas(pal, por_chave=False):
        grandes = [w for w in pag if len(w) > 3 and w[3] and LP.pode_destacar(w[2])]
        if len(grandes) > 1:
            fica = max(grandes, key=lambda w: (any(c.isdigit() for c in str(w[2])), len(str(w[2]))))
            for w in grandes:
                if w is not fica:
                    w[3] = 0


def refazer(edl: dict, ids, pp: dict) -> list[str]:
    """NO LUGAR: a legenda e o texto das peças `ids` a partir das palavras corrigidas das fontes. -> notas."""
    from motor.etapas import conserto_local as CL
    leg = edl.get("legendas") or {}
    if not isinstance(leg.get("palavras"), list):
        return []
    lex, notas = LP.corpus(pp), []
    for v in edl.get("voz") or []:
        if v.get("id") not in ids:
            continue
        a, b = float(v["s0"]) - 0.03, float(v["s1"]) + 0.03
        fala = [w for w in pp.get(v.get("fonte")) or [] if a <= (float(w[0]) + float(w[1])) / 2 <= b]

        def dentro(w, v=v):
            return float(v["t0"]) - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= float(v["t1"]) + 0.05

        def tirar_erradas(v=v, dentro=dentro):                  # sem palavra nova para pôr: a errada sai, a certa fica
            fica = [w for w in leg["palavras"] if not dentro(w) or presente(v, w, pp)]
            if len(fica) < len(leg["palavras"]):
                notas.append(f"legenda em {float(v['t0']):.1f} s: a palavra que não foi dita saiu (o Gemini ouviu a gravação)".replace(".", ",", 1))
                leg["palavras"] = fica
        if not fala:
            tirar_erradas()
            continue
        antes = [list(w) for w in leg["palavras"] if dentro(w)]
        CL._legenda_da_peca(edl, v, fala, trocar=True, lex=lex)
        novas = [w for w in leg["palavras"] if dentro(w)]
        if not novas:
            leg["palavras"] = sorted([w for w in leg["palavras"] if not dentro(w)] + antes, key=lambda w: float(w[0]))
            tirar_erradas()
            continue
        for w in novas:
            w += [0] * (4 - len(w))
        _destacar(antes, novas)
        v["texto"] = " ".join(str(w[2]) for w in fala)
        x, y = " ".join(str(w[2]) for w in antes), " ".join(str(w[2]) for w in novas)
        if x != y:
            notas.append(f"legenda em {float(v['t0']):.1f} s: «{x[:120]}» virou «{y[:120]}» (o Gemini ouviu a gravação)".replace(".", ",", 1))
    if notas:
        LP.acertar_precos_no_edl(edl)
        _uma_por_pagina(leg)
        LP.podar_destaques(leg["palavras"])
    return notas
