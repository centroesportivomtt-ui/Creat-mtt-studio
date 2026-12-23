"""23/12 (noite): A ABERTURA COM A ENTRADA EM CENA. No filme feito à mão o balcão está vazio e a pessoa SURGE de trás dele: é isso que prende. O
editor jogava fora esse pedaço (vem antes da primeira palavra), julgava a capa pelo rosto que ainda não estava lá e tapava o começo com outra
pessoa, calada, por cima da voz de quem abre. Aqui: se a gravação que abre o filme tem, até ATE_S antes da primeira palavra, alguém que não
estava na tela e aparece, o filme começa ali, na MESMA gravação, e a voz espera a entrada. Só no filme de hoje (`cena_hoje`)."""
from __future__ import annotations

import re

ATE_S = 1.5                          # quanto do filme pode passar antes da primeira palavra
MIN_S = 0.4                          # menos que isto a entrada nem se vê
ROSTO_MIN = 0.06                     # altura do rosto (fração do quadro) para ser quem fala, não gente passando ao fundo
SEGURA_S = 0.35                      # o quadro da entrada fica parado até a pessoa assentar
TITULO_S = 0.8                       # quanto o corte para perto espera o título do gancho sair da tela
_ENTRA = re.compile(r"\b(?:surg\w+|entra\w*|aparec\w+|levant\w+|pula\w*|salta\w*|cheg\w+)\b", re.I)


def achar(R, resolvidas: dict) -> dict | None:
    """{"clipe", "s": onde o filme começa na gravação, "leva": s de gravação até a voz, "entra": o quadro medido em que o rosto já está lá, "rosto"}.
    Um quadro vazio só pode ser o detector que piscou: aí a leitura do material tem de dizer que alguém entra."""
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
    dito = any(float(m["t0"]) < vb and float(m["t1"]) > va and (m.get("tipo") == "impacto" or _ENTRA.search(str(m.get("desc") or ""))) for m in c.get("momentos") or [])
    if not dito and not (i > 0 and ms[i - 1][1] is None):
        return None
    s = round(max(R._limites_da_fonte(cid, s0)[0], va, s0 - ATE_S), 3)
    if s0 - s < MIN_S or R._sem_voz(cid, s0 - 0.12, False) < s0 - 0.12 - s - 1e-6:      # alguém fala antes: a boca não casaria com nada
        return None
    return {"clipe": cid, "s": s, "leva": round(s0 - s, 3), "entra": vb, "rosto": ms[i + 1][1]}


def abrir(R, planos: list[dict], ent: dict) -> bool:
    """O plano que abre mostra a entrada num quadro só, parado na pessoa e no que está em volta dela; depois que ela assenta (e a câmera acerta foco e
    luz) segue o plano da fala. False: o primeiro plano não é o da entrada (uma cobertura ficou por cima)."""
    p = planos[0]
    if p.get("_clipe") != ent["clipe"] or p.get("_cob") or abs(float(p["s0"]) - ent["s"]) > 0.15 or any(p.get(k) for k in ("_cena_ref", "rampa", "janela", "cena")):
        return False
    cid, vel, cx = ent["clipe"], float(p.get("vel") or 1.0), ent["rosto"]
    fim = float(p["s0"]) + (float(p["t1"]) - float(p["t0"])) * vel
    fala = max(ent["s"] + ent["leva"], ent["entra"]) + SEGURA_S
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
