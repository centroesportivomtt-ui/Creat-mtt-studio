"""22/12: a legenda de um filme que nasceu ANTES do segundo ouvido (etapas/ouvido_cerebro.py) comparada com o que ele ouviu.

`velhas(edl, ouvidos)` acha a palavra que o segundo ouvido corrigiu e que a legenda ainda mostra errada («sonduria», «temos bom
garoto»). Só olha o que ELE trocou, no tempo da fonte: palavra corrigida à mão, legenda reescrita pelo diretor e filme novo (que já
nasce do texto certo) nunca são acusados. Troca que só muda o jeito de falar (para/pra, está/tá) não segura filme nenhum.
`refazer(edl, ids, pp)` escreve de novo a legenda das peças acusadas a partir das palavras corrigidas, sem mexer na fala, no corte
nem na imagem: é conserto de graça."""
from __future__ import annotations

from motor.etapas.qa import legenda_palavras as LP

FOLGA_S = 0.3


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


def situacao(edl: dict, fontes) -> dict:
    """{"fontes": gravações com fala na voz do filme, "ouvidas": as que o segundo ouvido ouviu POR INTEIRO}. Só dá para dizer que a legenda
    está certa quando as duas contas batem."""
    import json
    import pathlib
    from motor.etapas.ouvido_cerebro import completo
    n = m = 0
    for fid in sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}):
        try:
            tr = json.loads((pathlib.Path(fontes.audio(fid)).parent / "analise.json").read_text(encoding="utf-8"))["transcricao"]
        except Exception:  # noqa: BLE001 - clipe pronto ou sem análise: ninguém ouviu
            tr = None
        if isinstance(tr, dict) and not any(s.get("palavras") for s in tr.get("segmentos") or []):
            continue                                            # gravação sem fala transcrita: não há o que ouvir
        n, m = n + 1, m + int(completo(tr))
    return {"fontes": n, "ouvidas": m}


DONO_DA_GRAVACAO = 0.65                                    # quem fala pelo menos isto do que se diz na gravação é quem ela filma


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


def segunda_voz(voz: list[dict], falas: dict[str, list[dict]]) -> list[list[float]]:
    """[[t0, t1]] do que é dito por quem NÃO é a pessoa filmada (`legendas.dialogo`: a legenda dela ganha outra cor, como no filme aprovado, em que
    os dois açougueiros têm a cor comum e só quem pergunta tem a outra). `falas`: {gravação: [falas do catálogo, com `voz` A ou B]}. A pessoa
    filmada é a que fala a maior parte da gravação; sem uma maioria clara (dois na mesma cena) ou sem assinatura de voz, uma cor só."""
    dono: dict[str, str | None] = {}
    quem: dict[str, str | None] = {}
    for cid, fs in (falas or {}).items():
        tempo = {"A": 0.0, "B": 0.0}
        for f in fs or []:
            quem[f["id"]] = f.get("voz")
            if f.get("voz") in tempo:
                tempo[f["voz"]] += float(f["t1"]) - float(f["t0"])
        g = max(tempo, key=tempo.get)
        dono[cid] = g if tempo[g] > 0 and tempo[g] >= DONO_DA_GRAVACAO * sum(tempo.values()) else None
    out: list[list[float]] = []
    antes = False
    for v in sorted(voz or [], key=lambda v: float(v["t0"])):
        q, d = quem.get(v.get("fala")), dono.get(v.get("fonte"))
        dela = bool(q and d and q != d)
        t0, t1 = round(float(v["t0"]), 3), round(float(v["t1"]), 3)
        if dela and antes:
            out[-1][1] = max(out[-1][1], t1)
        elif dela:
            out.append([t0, t1])
        antes = dela
    return out


def _meio(w) -> float:
    return (float(w[0]) + float(w[1])) / 2


def _da_peca(v: dict, pal: list) -> list:
    return [w for w in pal or [] if float(v["t0"]) - 0.05 <= _meio(w) <= float(v["t1"]) + 0.05]


def sem_apoio(v: dict, pal: list, pp: dict) -> list[dict]:
    """As palavras da legenda da peça que a transcrição de HOJE não tem naquele ponto da gravação: [{"w": [palavras], "k", "s", "e"}] (tempo da
    fonte). O número é comparado pelo VALOR («49» não é «4,99», «9» não é «9,99», «9 99» é «9,99»); a palavra, pelo texto."""
    from motor.etapas.ouvido_cerebro import atomos, valores
    vel, s0, t0 = float(v.get("vel", 1.0) or 1.0), float(v["s0"]), float(v["t0"])
    fonte = pp.get(v.get("fonte")) or []
    out = []
    for x in atomos([[float(w[0]), float(w[1]), str(w[2]), w] for w in sorted(_da_peca(v, pal), key=lambda w: float(w[0]))]):
        a, b = s0 + (x["w"][0][0] - t0) * vel, s0 + (x["w"][-1][1] - t0) * vel
        if x["k"].startswith("#"):
            perto = [p for p in fonte if float(p[1]) > a - 0.6 and float(p[0]) < b + 0.6]
            ditos = {val for y in atomos([[float(p[0]), float(p[1]), str(p[2])] for p in perto]) if y["k"].startswith("#")
                     for val in valores(" ".join(q[2] for q in y["w"]))}
            tela = valores(" ".join(q[2] for q in x["w"]))
            ok = bool(tela) and all(val in ditos for val in tela)
        else:
            ok = LP._par(fonte, (a + b) / 2, x["w"][0][2]) is not None
        if not ok:
            out.append({"w": [q[3] for q in x["w"]], "k": x["k"], "s": a, "e": b})
    return out


def velhas(edl: dict, ouv: dict, pp: dict) -> list[dict]:
    """[{peca, t0, de, para}]: o que a legenda ainda mostra do jeito que a transcrição errou. `pp`: as palavras de hoje das fontes. Só acusa
    a palavra que (1) a transcrição de hoje não tem naquele ponto e (2) é a que o segundo ouvido trocou ali."""
    from motor.etapas.ouvido_cerebro import atomos
    pal = (edl.get("legendas") or {}).get("palavras") or []
    out = []
    for v in edl.get("voz") or []:
        trocas = [t for t in (ouv.get(v.get("fonte")) or {}).get("trocas") or [] if t.get("de") and not (_leve(t["de"]) and _leve(t.get("para")))]
        if not trocas:
            continue
        soltas = sem_apoio(v, pal, pp)
        for t in trocas:
            a, b = float(t["s"]) - FOLGA_S, float(t.get("e") or t["s"]) + FOLGA_S
            ditas = [[0.0, 0.0, x] for x in str(t["de"]).split()]
            chaves = {x["k"] for x in atomos(ditas)} | {atomos([x])[0]["k"] for x in ditas}
            x = next((x for x in soltas if x["k"] in chaves and x["e"] > a and x["s"] < b), None)
            if x is not None:
                out.append({"peca": v["id"], "t0": round(float(x["w"][0][0]), 2), "de": str(t["de"]), "para": str(t.get("para") or "")})
    return out


def mudas(edl: dict, ouv: dict, pp: dict) -> list[dict]:
    """Peça falada que ficou SEM legenda porque o número era dúvida, e o segundo ouvido confirmou o número («49 centavos» da Coca, batida de
    22/12). Nunca segura filme sozinha (legenda tirada de propósito é escolha): só vai junto quando a legenda já vai ser refeita."""
    from motor.etapas.ouvido_cerebro import valores
    pal = (edl.get("legendas") or {}).get("palavras") or []
    out = []
    for v in edl.get("voz") or []:
        s0, s1 = float(v["s0"]), float(v["s1"])
        fala = [w for w in pp.get(v.get("fonte")) or [] if s0 <= _meio(w) <= s1]
        if _da_peca(v, pal) or not valores(" ".join(str(w[2]) for w in fala)):
            continue
        t = next((t for t in (ouv.get(v.get("fonte")) or {}).get("trocas") or [] if valores(str(t.get("para") or "")) and s0 <= float(t["s"]) + 0.2 and float(t["s"]) < s1), None)
        if t:
            out.append({"peca": v["id"], "t0": round(float(v["t0"]), 2), "de": "sem legenda", "para": " ".join(str(w[2]) for w in fala)[:80]})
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


def _escolha_do_resolvedor(edl: dict, refeitas: list) -> None:
    """22/12 (segunda volta): nas peças refeitas (`refeitas`: [(t0, t1)] no filme) a palavra grande é escolhida como o resolvedor
    escolhe (`resolvedor.valor_do_edl`: as páginas do overlay, com a pontuação presa às palavras e as palavras por página do
    estilo; em peça de cliente só palavra com valor; nunca palavra fraca nem contagem solta). Antes este conserto usava só
    `pode_destacar` em páginas de 5 sem pontuação, e «chega» ou «melhor» podiam voltar a ser a palavra gigante. No lugar; o resto
    do filme fica como está."""
    from motor.etapas import resolvedor as R
    leg = edl.get("legendas") or {}
    pal = leg.get("palavras") or []
    if not pal or not refeitas:
        return
    valor = R.valor_do_edl(edl)
    if leg.get("modelo") in ("legenda_cinetica", "legenda_cinema"):
        escolhe = R.chaves_cineticas if leg.get("modelo") == "legenda_cinetica" else R.chaves_cinema
        nova = escolhe(pal, **valor)                          # devolve na mesma ordem de `pal`
    else:
        nova = [list(w) for w in pal]
        R.sem_valor_fora(nova, valor["marcas"], valor["fortes"], valor["vozes"])
    for w, n in zip(pal, nova):
        if len(w) > 3 and any(a - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= b + 0.05 for a, b in refeitas):
            w[3] = n[3] if len(n) > 3 else 0


def refazer(edl: dict, ids, pp: dict) -> list[str]:
    """NO LUGAR: a legenda e o texto das peças `ids` a partir das palavras corrigidas das fontes. -> notas."""
    from motor.etapas import conserto_local as CL
    leg = edl.get("legendas") or {}
    if not isinstance(leg.get("palavras"), list):
        return []
    lex, notas, refeitas = LP.corpus(pp), [], []
    for v in edl.get("voz") or []:
        if v.get("id") not in ids:
            continue
        a, b = float(v["s0"]) - 0.03, float(v["s1"]) + 0.03
        fala = [w for w in pp.get(v.get("fonte")) or [] if a <= (float(w[0]) + float(w[1])) / 2 <= b]

        def dentro(w, v=v):
            return float(v["t0"]) - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= float(v["t1"]) + 0.05

        def tirar_erradas(v=v):                                 # sem palavra nova para pôr: a errada sai, a certa fica
            erradas = [id(w) for x in sem_apoio(v, leg["palavras"], pp) for w in x["w"]]
            from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
            fica = sem_palavras(leg["palavras"], {k for k, w in enumerate(leg["palavras"]) if id(w) in erradas})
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
        refeitas.append((float(v["t0"]), float(v["t1"])))
        v["texto"] = " ".join(str(w[2]) for w in fala)
        x, y = " ".join(str(w[2]) for w in antes), " ".join(str(w[2]) for w in novas)
        if x != y:
            notas.append(f"legenda em {float(v['t0']):.1f} s: «{x[:120]}» virou «{y[:120]}» (o Gemini ouviu a gravação)".replace(".", ",", 1))
    if notas:
        LP.acertar_precos_no_edl(edl)
        _escolha_do_resolvedor(edl, refeitas)
        LP.podar_destaques(leg["palavras"])
    return notas
