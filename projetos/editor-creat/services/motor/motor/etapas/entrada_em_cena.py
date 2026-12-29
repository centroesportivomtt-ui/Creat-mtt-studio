"""23/12 (noite): A ABERTURA COM A ENTRADA EM CENA. No filme feito à mão o balcão está vazio e a pessoa SURGE de trás dele: é isso que prende. O
editor jogava fora esse pedaço (vem antes da primeira palavra), julgava a capa pelo rosto que ainda não estava lá e tapava o começo com outra
pessoa, calada, por cima da voz de quem abre. Aqui: se a gravação que abre o filme tem, até ATE_S antes da primeira palavra, alguém que não
estava na tela e aparece, o filme começa ali, na MESMA gravação, e a voz espera a entrada. Só no filme de hoje (`cena_hoje`)."""
from __future__ import annotations

import copy
import re

from motor import movimento as MV

ATE_S = 1.5                          # quanto do filme pode passar antes da primeira palavra
MIN_S = 0.4                          # menos que isto a entrada nem se vê
ROSTO_MIN = 0.06                     # altura do rosto (fração do quadro) para ser quem fala, não gente passando ao fundo
RECUA = 1.3                          # o rosto que nasce tanto maior que na fala está se afastando da lente
SEGURA_S = 0.35                      # o quadro da entrada fica parado até a pessoa assentar
TITULO_S = 0.8                       # quanto o corte para perto espera o título do gancho sair da tela
# surgir, sem objeto: «entrada da loja», «levanta a peça» e «chega o rosto perto» não são ninguém entrando em cena
_SURGE = re.compile(r"\b(?:surg(?:e|em|iu|indo)|aparec(?:e|em|eu|endo)|(?:entra|entram|entrou|entrando) (?:em cena|n[oa] (?:quadro|cena|imagem|tela))|(?:pula|salta) d[eo])\b", re.I)
# 29/12: só no filme que nasceu com as pontas da fala medidas (`fala_limpa`, régua 2); no de antes, a abertura mudaria no ajuste
_LEVANTA = re.compile(r"\b(?:(?:se )?levant(?:a|am|ou|ando)(?:-se)? (?:de|por)|(?:sai|saem|saiu|saindo) de) (?:tr[aá]s|detr[aá]s|baixo)\b", re.I)
# quem liga a própria câmera e se ajeita também «aparece» no quadro: isso é sobra de gravação
_LIGA = re.compile(r"\b(?:lig\w+|ajust\w+|posicion\w+|ajeit\w+|apoi\w+) (?:a|o|seu) (?:c[aâ]mera|celular|telefone|trip[eé])\b|\bse afast\w+", re.I)


def achar(R, resolvidas: dict) -> dict | None:
    """{"clipe", "s": onde o filme começa na gravação, "leva": s de gravação até a voz, "entra": o quadro medido em que o rosto já está lá, "rosto"}.
    Só vale com a prova de que ninguém estava ali: nenhum rosto medido antes, e dois quadros vazios (ou o primeiro da gravação, com a leitura do material
    dizendo que alguém surge). O pedaço tem de ser imagem que se mostra: sem medida da câmera, borrado, escuro ou virando, fica a abertura de antes."""
    blocos = R.d.get("blocos") or []
    fd = ((blocos[0] if blocos else {}).get("falas") or [None])[0]
    rf = resolvidas.get((blocos[0]["id"], 0)) if fd else None
    if not rf or not rf.get("pecas") or fd.get("fundo_de") or fd.get("imagem") == "cobertura":
        return None
    cid, s0 = rf["clipe"], float(rf["pecas"][0][0])
    c = R.clipe.get(cid) or {}
    ms = R._rostos_medidos(cid)
    i = next((i for i in range(len(ms) - 2, -1, -1) if ms[i][1] is None and ms[i + 1][1] and ms[i + 1][0] <= s0 + 0.6), None)
    if c.get("_apoio") or i is None or ms[i + 1][1][3] < ROSTO_MIN or ms[i][0] < s0 - ATE_S:
        return None
    va, vb = ms[i][0], ms[i + 1][0]
    ditos = [str(m.get("desc") or "") for m in c.get("momentos") or [] if float(m["t0"]) < vb and float(m["t1"]) > va]
    trava = getattr(R, "fala_antes", None)
    novo = trava is None or bool(trava.get("pontas"))
    if any(r for _, r in ms[:i]) or any(_LIGA.search(x) for x in ditos) or (i == 0 and not any(_SURGE.search(x) or (novo and _LEVANTA.search(x)) for x in ditos)):
        return None
    depois = R._rosto_perto(cid, max(s0, vb) + 0.5)[1]
    if depois and ms[i + 1][1][3] > RECUA * depois[3]:                             # nasce colado na lente e se afasta: acabou de ligar a câmera
        return None
    s = round(max(R._limites_da_fonte(cid, s0)[0], va, s0 - ATE_S), 3)
    if s0 - s < MIN_S or R._sem_voz(cid, s0 - 0.12, False) < s0 - 0.12 - s - 1e-6:      # alguém fala antes: a boca não casaria com nada
        return None
    if not _limpo(R, cid, s, max(s + 0.1, vb - 0.1)):
        return None
    return {"clipe": cid, "s": s, "leva": round(s0 - s, 3), "entra": vb, "rosto": ms[i + 1][1]}


_MEDIDAS = ("_rostos_memo", "_capa_memo", "_olhos_memo")    # o que foi lido da gravação não muda: não se mede duas vezes


def _limpo(R, cid: str, a: float, b: float) -> bool:
    """A câmera já está no lugar e vendo a cena em [a, b]? A mão na lente e o quadro escuro não têm nitidez nenhuma, parada ou não."""
    serie = R._serie(cid)
    if not serie or not serie.get("nitidez") or R._borrado(cid, a, b):
        return False
    return all(serie["nitidez"][i] >= 0.75 * MV.NITIDEZ_BORRADO for i in MV._indices(serie, a, b) if i < len(serie["nitidez"]))


def planos(R, L: dict, refazer) -> tuple[dict, list[dict]]:
    """`Resolvedor._planos` com a garantia da espera: se a entrada não ficou no primeiro plano (uma imagem por cima, a fala curta demais), a voz não
    espera por nada, e a linha do tempo é refeita sem ela. O que a primeira passada anotou é desfeito."""
    if not getattr(R, "_entrada", None):
        return L, R._planos(L)
    antes = {k: (v, copy.copy(v) if isinstance(v, (list, dict, set)) else None) for k, v in R.__dict__.items()}
    out = R._planos(L)
    if (getattr(R, "_abre", None) or {}).get("como") == "entrou":
        return L, out
    for k in [k for k in R.__dict__ if k not in antes and k not in _MEDIDAS]:
        del R.__dict__[k]
    for k, (v, copia) in antes.items():
        if k in _MEDIDAS:
            continue
        R.__dict__[k] = v
        if isinstance(v, list) and (len(v) != len(copia) or any(x is not y for x, y in zip(v, copia))):
            v[:] = copia
        elif isinstance(v, set) and v != copia:
            v &= copia
            v |= copia
        elif isinstance(v, dict) and (len(v) != len(copia) or any(copia.get(c) is not x for c, x in v.items())):
            v.clear()                                           # só o que a passada mudou: análises e medidas são de todo mundo
            v.update(copia)
    R._sem_entrada = True
    L = refazer()
    return L, R._planos(L)


def abrir(R, planos: list[dict], ent: dict) -> bool:
    """O plano que abre mostra a entrada num quadro só, parado na pessoa e no que está em volta dela; depois que ela assenta (e a câmera acerta foco e
    luz) segue o plano da fala. False: o primeiro plano não é o da entrada (uma cobertura ficou por cima, ou corta antes de a pessoa assentar)."""
    p = planos[0]
    if p.get("_clipe") != ent["clipe"] or p.get("_cob") or abs(float(p["s0"]) - ent["s"]) > 0.15 or any(p.get(k) for k in ("_cena_ref", "rampa", "janela", "cena")):
        return False
    cid, vel, cx = ent["clipe"], float(p.get("vel") or 1.0), ent["rosto"]
    fim = float(p["s0"]) + (float(p["t1"]) - float(p["t0"])) * vel
    fala = max(ent["s"] + ent["leva"], ent["entra"]) + SEGURA_S
    if fim < fala - 1e-6:
        return False
    bom = R._quadro_bom(cid, fala, fim)
    corte = fala if bom is None else max(fala, bom)
    # o rosto grande com o título ainda no ar não deixa lugar para a legenda (ela subia para a testa): o corte espera o título sair
    sai = float(R.m["gancho"]["dur"]) if (R.d.get("gancho") or {}).get("texto_tela") else 0.0
    com_titulo = float(p["s0"]) + (sai - float(p["t0"])) * vel
    if corte < com_titulo <= min(corte + TITULO_S * vel, fim - R.MORTO_PISCA * vel):
        corte = com_titulo
    teto = min(R.ABRE_ZOOM, R.ABRE_AMPLIA / max(1e-6, R._ampliacao(cid) or 1.0))
    z = min(teto / 1.04, R.LONGE_ZOOM) if cx[3] < R.ROSTO_LONGE else 1.0
    z = max(1.0, z)
    q = lambda k: [round(k, 3), *(round(min(1 - 0.5 / k, max(0.5 / k, v)), 3) for v in (cx[0] + cx[2] / 2, cx[1] + cx[3] / 2 + 0.05))]      # noqa: E731
    kf = [[0, *q(z)], [1, *q(z * 1.04)]]
    if corte - float(p["s0"]) >= 0.6 * vel and fim - corte >= R.MORTO_PISCA * vel:
        abre = dict(p, t1=round(float(p["t0"]) + (corte - float(p["s0"])) / vel, 4), enquadre=kf)
        p["s0"], p["t0"] = round(corte, 4), abre["t1"]
        planos.insert(0, abre)
        de_perto = R._aproximar_no_rosto(cid, p["s0"], fim - corte)      # de longe ela surge; no corte seguinte ela fala de perto
        if de_perto:
            p["enquadre"] = de_perto
    else:
        p["enquadre"] = kf
    R._abre = {"como": "entrou", "entra_em": round((ent["entra"] - ent["s"]) / vel, 2), **({"escuro": "P00"} if bom is None or bom > fala + 1e-6 else {})}
    return True
