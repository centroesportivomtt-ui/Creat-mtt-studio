"""cobertura_sintonia: quando a fala passa por cima de outro take, a imagem conversa com a fala (revisão do dono 19/11:
"take por cima da fala não pode mostrar o falante olhando para outro lado"; entrava take em que a apresentadora olhava para
outro lado, distraída, ou sorria para a câmera, enquanto a voz dela seguia).

Integração de 19/11 (duas sessões fizeram a mesma checagem: `cobertura_desconectada` e `cobertura_sintonia`): uma checagem
só, com o id que o site e a memória já usavam (`cobertura_sintonia`), que junta o que os dois lados detectavam.

"Cobertura" = trecho do filme (>= 0,08 s) com fala em que o plano na tela NÃO é o take sincronizado daquela fala. Sincronizado
= mesma CÂMERA (trechos 'c3_0', 'c3_1' do mesmo clipe são a mesma câmera, no mesmo relógio de fonte), plano sem rampa de tempo,
e tempos de fonte a menos de 0,25 s no começo, no meio E no fim do cruzamento (com `vel` diferente a diferença cresce para as
pontas). Janela/PiP também entra: a pessoa na janela também está na tela.
Para cada plano de cobertura, amostra quadros do FINAL (~0,4 s, no mínimo 2) e roda o detector de rosto da frente A (o mesmo
de legenda_sobre_rosto). A pessoa está na tela quando: rosto com altura >= 5% do quadro em >= 30% das amostras, OU em 2
amostras seguidas (a pessoa que entra só no fim de um plano longo), OU rosto em PRIMEIRO PLANO (>= 30% da largura do quadro: close; o plano médio entra pelas outras pistas)
na maioria das amostras. Pessoa na tela exige `plano.cobertura: {olhar: produto|camera|acao, assunto}` posta por quem dirigiu
e OLHOU o take; sem ela, ou com assunto vazio, reprova. olhar 'camera' = rosto falando para a câmera fora do take da fala (boca
fora de sincronia): reprova sempre. Sem detector, com cobertura para conferir: NÃO VERIFICADO, reprova. "Fora do assunto" é
semântica: fica com a revisão por IA (olho do Claude) e com o `assunto` anotado.

Diálogo com duas câmeras (onda 4, D47, só com `edl.origem.vozes == "varias"`): também é sincronizado o plano de OUTRA câmera
cujo atraso em relação à câmera da voz a conferência MEDE de novo pelo som (`sincronia_cameras.offset`, via `c.sincronia`; o
`edl.origem.sincronia` da montagem não é usado) e cujo tempo de fonte fica a menos de 0,10 s do tempo da voz + atraso no começo,
no meio e no fim do cruzamento. Sincronizado não é cobertura e não pede rosto. Em "uma" e no automático nada muda.

A decisão é pura (`cruzamentos`, `coberturas`, `decidir`, com `deltas` = {(fonte da voz, fonte do plano): atraso}) e o detector
é injetável (`checar(c, detector=)`, `c._rostos` ou `_detector`), para teste.

15/12 (releitura do editor, onda 3): apoio com gente volta a valer. Medido em produção: 39 reprovações por esta checagem, 34
falsas, porque qualquer rosto na cobertura sem a anotação `plano.cobertura` reprovava e o diretor não tem como escrever a
anotação. Agora, rosto na tela sem anotação só reprova quando QUEM FALA aparece falando outra coisa (`fala_na_tela`, medido no
som do próprio take mostrado):
- o take é da mesma câmera e mostra o MESMO trecho de fonte da fala, deslocado (a boca da própria fala fora de sincronia:
  Super Kal v1, P09 0,83 s atrás da própria voz) -> reprova;
- no take mostrado há voz contínua (VE.voz_continua, >= 0,4 s acima do piso + 6 dB) com a MESMA voz da peça que toca por cima
  (assinatura CAM++ >= falante.LIMIAR; sem assinatura, altura da voz a menos de 20%) -> reprova: a pessoa que se ouve está na
  tela falando outra frase;
- no take mostrado ninguém fala, ou fala outra voz -> não reprova: é apoio com outra pessoa (ou a pessoa ouvindo);
- sem as fontes, ou sem como medir: a régua antiga (rosto sem anotação reprova), para não passar calado.
A anotação que já existe continua valendo (olhar produto/acao com assunto aprova; olhar camera reprova).
Limite conhecido: com um microfone só gravando as duas pessoas, a voz de quem está atrás da câmera aparece no take de quem
está na frente; se essa for a voz da peça, a checagem reprova o take de quem ouve (o olho de IA vê esses pontos).

22/12 (apoio de fora do projeto): o plano `origem: "apoio"` (imagem de banco, muda) não é take de ninguém da peça: rosto nele não
é boca fora de sincronia, então ele não entra na régua. O que se olha nele é outra coisa, e só avisa (`apoio_sobre_oferta`):
imagem de banco sobre fala de preço ou oferta passa por ser o produto anunciado.

23/12 (noite; o filme do açougue saiu com a boca de um açougueiro na voz do outro e com o mesmo pedaço de gravação duas vezes): no filme montado do
jeito de hoje (`montagem_de_hoje`), venha da direção ou da mão, reprovam também: o take em que se vê alguém dizendo QUALQUER fala que o filme usa
daquela gravação (não só a que toca ali); o take em que fala outra pessoa DO filme (a voz de quem não fala no filme, o locutor de um evento, segue
valendo); e o trecho de gravação que já apareceu noutro plano (`repetidos`). Filme de antes: a régua de sempre."""
from __future__ import annotations

import math
import os

ID, BLOQUEIA = "cobertura_sintonia", True
SINC_TOL_S = 0.25
SINC_CAMERAS_TOL_S = 0.10      # outra câmera: a boca precisa bater mais justo que no mesmo relógio (o atraso foi medido)
PASSO_AMOSTRA = 0.4
MIN_AMOSTRAS = 2
ROSTO_ALTURA_MIN = 0.05
FRACAO_ROSTO_MIN = 0.30
SEGUIDAS_ROSTO_MIN = 2         # amostras seguidas com rosto: a fração sozinha deixava passar quem aparece só no fim do plano
ROSTO_MIN = 0.30               # largura do rosto / largura do quadro: rosto em primeiro plano (0,20 pegava b-roll comum; revisão de 19/11)
CRUZAMENTO_MIN_S = 0.08        # encostar 1-2 quadros na emenda não é cobertura
OLHARES = ("produto", "camera", "acao")
MESMO_TRECHO_MIN = 0.5         # 15/12: fração do take mostrado que cai dentro do trecho de fonte da própria fala


def _base(fid: str) -> str:
    """'c3_1' (trecho 1 do clipe c3) e 'c3' são a mesma câmera (o resolvedor parte o clipe em trechos com o mesmo relógio s)."""
    cabeca, _, rabo = str(fid).rpartition("_")
    return cabeca if cabeca and rabo.isdigit() else str(fid)


def _src(x: dict, t: float) -> float:
    return float(x["s0"]) + (t - float(x["t0"])) * float(x.get("vel", 1.0) or 1.0)


def cruzamentos(planos: list[dict], vozes: list[dict], deltas: dict | None = None) -> list[dict]:
    """Cada par plano x peça de voz que se cruza no filme: {"plano", "voz", "a", "b", "sincronizado", "camera"?}.

    `deltas` (diálogo, medido pela conferência): {(fonte da voz, fonte do plano): delta} com tempo de fonte do plano = tempo de
    fonte da voz + delta. Com ele, o plano de outra câmera em sincronia (< SINC_CAMERAS_TOL_S nas três pontas) também é
    sincronizado ("camera": "outra")."""
    deltas = deltas or {}
    out = []
    for p in planos:
        for v in vozes:
            a, b = max(float(p["t0"]), float(v["t0"])), min(float(p["t1"]), float(v["t1"]))
            if b - a < CRUZAMENTO_MIN_S:
                continue
            ts = (a, (a + b) / 2, b)
            sinc = (not p.get("rampa") and _base(p["fonte"]) == _base(v["fonte"])
                    and all(abs(_src(p, t) - _src(v, t)) < SINC_TOL_S for t in ts))
            item = {"plano": p["id"], "voz": v["id"], "a": round(a, 3), "b": round(b, 3), "sincronizado": bool(sinc)}
            d = deltas.get((v["fonte"], p["fonte"]))
            if not sinc and d is not None and not p.get("rampa") and _base(p["fonte"]) != _base(v["fonte"]):
                if all(abs(_src(p, t) - (_src(v, t) + float(d))) < SINC_CAMERAS_TOL_S for t in ts):
                    item["sincronizado"], item["camera"] = True, "outra"
            out.append(item)
    return out


def de_banco(p: dict) -> bool:
    """22/12: o plano é apoio de fora do projeto (motor/apoio_externo)?"""
    return p.get("origem") == "apoio"


def apoio_sobre_oferta(edl: dict) -> list[str]:
    """Avisos (nunca seguram o filme): plano de banco enquanto a fala diz preço, oferta ou promoção. Vale a palavra dita DEBAIXO
    do plano (legenda por palavra); sem a legenda, o texto da peça de voz inteira."""
    from motor.apoio_externo.regras import fala_de_oferta
    planos = [p for p in edl.get("planos") or [] if de_banco(p)]
    if not planos:
        return []
    pal = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) >= 3]
    out = []
    for p in planos:
        a, b = float(p["t0"]), float(p["t1"])
        if pal:
            dito = " ".join(str(w[2]) for w in pal if float(w[0]) < b and float(w[1]) > a)
        else:
            dito = " ".join(str(v.get("texto") or "") for v in edl.get("voz") or [] if float(v["t0"]) < b and float(v["t1"]) > a)
        if fala_de_oferta(dito):
            out.append(f"{p['id']}: imagem de banco sobre fala de preço ou oferta («{dito[:60]}»): ali o certo é o produto de verdade")
    return out


def coberturas(planos: list[dict], vozes: list[dict], deltas: dict | None = None) -> dict[str, list[tuple[float, float]]]:
    """Planos de cobertura (dedup por id) -> trechos do filme em que cobrem fala que não é deles. Apoio de banco fica fora."""
    out: dict[str, list] = {}
    planos = [p for p in planos if not de_banco(p)]
    for x in cruzamentos(planos, vozes, deltas):
        if not x["sincronizado"]:
            out.setdefault(x["plano"], []).append((x["a"], x["b"]))
    return out


SOBRE_MIN = 0.5                # s de fala por baixo para o olho de IA olhar a cobertura


def coberturas_do_edl(edl: dict) -> list[dict]:
    """Para o olho de IA (olho_ia.pontos_de_risco): cada plano que cobre fala que não é dele, por >= SOBRE_MIN s, fora janela/PiP
    -> [{plano, t0, t1, voz, texto}] com o trecho de sobreposição (a régua de sincronia é a mesma de `cruzamentos`)."""
    planos = [p for p in edl.get("planos", []) or [] if not p.get("janela")]
    voz = edl.get("voz", []) or []
    texto = {v["id"]: str(v.get("texto") or "") for v in voz}
    banco = {p["id"] for p in planos if de_banco(p)}
    return [{"plano": x["plano"], "t0": x["a"], "t1": x["b"], "voz": x["voz"], "texto": texto.get(x["voz"], ""),
             **({"apoio": True} if x["plano"] in banco else {})}
            for x in cruzamentos(planos, voz) if not x["sincronizado"] and x["b"] - x["a"] >= SOBRE_MIN]


def tempos_amostra(trechos: list[tuple[float, float]], passo: float = PASSO_AMOSTRA, minimo: int = MIN_AMOSTRAS) -> list[float]:
    """Instantes no meio de fatias de ~`passo` s de cada trecho; ao todo pelo menos `minimo`."""
    total = sum(b - a for a, b in trechos)
    if total <= 0:
        return []
    ts = []
    for a, b in trechos:
        n = max(1, math.ceil((b - a) / passo))
        if total < minimo * passo:                      # trecho curto: as amostras mínimas se dividem pela duração
            n = max(n, math.ceil(minimo * (b - a) / total))
        ts += [round(a + (i + 0.5) * (b - a) / n, 3) for i in range(n)]
    return ts


def decidir(planos: list[dict], vozes: list[dict], fracao_rosto: dict[str, float | None],
            seguidas: dict[str, int] | None = None, primeiro_plano: dict[str, float | None] | None = None,
            deltas: dict | None = None, fala_tela: dict[str, dict | None] | None = None) -> list[dict]:
    """Função pura: planos, vozes, a fração de quadros com rosto de cada plano de cobertura, (opcional) a maior sequência de
    amostras seguidas com rosto e (opcional) a largura do maior rosto quando ele está em primeiro plano (>= ROSTO_MIN) na
    maioria das amostras -> reprovações. A pessoa está na tela se fração >= FRACAO_ROSTO_MIN OU seguidas >= SEGUIDAS_ROSTO_MIN
    OU primeiro_plano medido.

    Cada reprovação: {"id", "motivo", "fracao" (ou None), "olhar" (ou None), "trechos", "primeiro_plano"}.
    `fracao_rosto[id]` None = não medido.

    15/12: `fala_tela` ({id: {"fala": bool, "motivo"} ou None}, de `fala_na_tela`) decide o rosto sem anotação: fala True =
    quem fala aparece falando outra coisa (reprova); False = apoio com pessoa que não fala por cima (aprova); id ausente ou
    None = não medido, vale a régua antiga (rosto sem anotação reprova)."""
    seguidas = seguidas or {}
    fala_tela = fala_tela or {}
    primeiro_plano = primeiro_plano or {}
    pid = {p["id"]: p for p in planos}
    out = []
    for i, trechos in coberturas(planos, vozes, deltas).items():
        cob = pid[i].get("cobertura") or {}
        olhar = cob.get("olhar")
        fr = fracao_rosto.get(i)
        pp = primeiro_plano.get(i)
        base = {"id": i, "fracao": None if fr is None else round(float(fr), 2), "olhar": olhar, "trechos": trechos,
                "primeiro_plano": None if pp is None else round(float(pp), 2)}
        na_tela = fr is not None and (fr >= FRACAO_ROSTO_MIN or int(seguidas.get(i) or 0) >= SEGUIDAS_ROSTO_MIN or pp is not None)
        if olhar == "camera":
            out.append({**base, "motivo": "rosto falando para a câmera fora do take da fala (boca fora de sincronia)"})
        elif fr is None:
            out.append({**base, "motivo": "NÃO VERIFICADO: rosto não medido neste plano"})
        elif na_tela and (olhar not in OLHARES or not str(cob.get("assunto") or "").strip()):
            ft = fala_tela.get(i)
            if ft is not None and not ft.get("fala"):
                continue                                  # 15/12: apoio com pessoa que não fala por cima: vale
            if ft is not None:
                out.append({**base, "motivo": f"quem fala aparece falando outra coisa (boca fora de sincronia): {ft.get('motivo')}"})
                continue
            onde = f"rosto em primeiro plano ({pp:.0%} da largura) fora de sincronia" if pp is not None else "a pessoa na tela"
            out.append({**base, "motivo": f"cobertura com {onde} sem conferência de sintonia"})
    return out


def mesmo_trecho(p: dict, v: dict, a: float, b: float) -> bool:
    """Função pura (15/12): no cruzamento [a, b], o take mostrado é da mesma câmera da fala e mostra (em pelo menos
    MESMO_TRECHO_MIN do tempo) o trecho de fonte da própria peça de voz, deslocado: a boca da própria fala fora de sincronia."""
    if p.get("rampa") or _base(p["fonte"]) != _base(v["fonte"]):
        return False
    s0, s1 = sorted((_src(p, a), _src(p, b)))
    if s1 - s0 <= 1e-6:
        return False
    dentro = max(0.0, min(s1, float(v["s1"])) - max(s0, float(v["s0"])))
    return dentro >= MESMO_TRECHO_MIN * (s1 - s0)


REPETIDO_MIN_S = 0.3           # menos que isto em comum é a emenda de dois planos vizinhos


def repetidos(edl: dict) -> list[dict]:
    """23/12: o mesmo trecho da mesma gravação em dois planos -> [{"id": o que sobra, "de": o outro, "s"}]. Repetição pedida (rampa, congela, janela), o
    que passa por baixo do fecho e a fala que o diretor repetiu inteira (os dois planos em sincronia com a voz deles) não contam. O plano da fala
    nunca é o que sobra; entre dois mudos, é o que tem fala por baixo (ali quem fala pode voltar) e, se não, o segundo. `sem_voz`: ninguém fala por
    baixo do que sobra. Filme sem fala tem a régua dele."""
    vozes = edl.get("voz") or []
    if not vozes:
        return []
    fecho = min((float(m["de"]) for m in edl.get("motion") or [] if m.get("id") == "fecho" and m.get("de") is not None), default=1e9)
    planos = sorted((p for p in edl.get("planos") or [] if not p.get("rampa") and not p.get("janela") and not p.get("cena") and float(p["t0"]) < fecho), key=lambda p: float(p["t0"]))
    cruz = cruzamentos(planos, vozes)
    da_fala, com_voz = {x["plano"] for x in cruz if x["sincronizado"]}, {x["plano"] for x in cruz}
    faixa = lambda p: (float(p["s0"]), _src(p, min(float(p["t1"]), fecho)))      # noqa: E731
    out, fora = [], set()
    for i, p in enumerate(planos):
        for q in planos[i + 1:]:
            if p["id"] in fora or q["id"] in fora or _base(p["fonte"]) != _base(q["fonte"]) or {p["id"], q["id"]} <= da_fala:
                continue
            (a, b), (x, y) = faixa(p), faixa(q)
            comum = min(b, y) - max(a, x)
            if comum > REPETIDO_MIN_S:
                sobra, outro = (p, q) if q["id"] in da_fala or (p["id"] in com_voz - da_fala and q["id"] not in com_voz) else (q, p)
                fora.add(sobra["id"])
                out.append({"id": sobra["id"], "de": outro["id"], "s": round(comum, 2), **({} if sobra["id"] in com_voz else {"sem_voz": True})})
    return out


def _reprovar_repetidos(edl: dict, reprov: list[dict]) -> list[dict]:
    """As reprovações com as dos trechos repetidos, sem dizer duas vezes o mesmo plano. Só no filme de hoje. O repetido sem fala por baixo não segura:
    não há quem ponha no lugar, e o filme ficava preso (sai em `_avisos_de_hoje`)."""
    from motor.etapas.montagem.comum import montagem_de_hoje
    if not montagem_de_hoje(edl):
        return reprov
    pid, ja = {p["id"]: p for p in edl.get("planos") or []}, {r["id"] for r in reprov}
    return reprov + [{"id": r["id"], "fracao": None, "olhar": None, "primeiro_plano": None, "repetido": r["de"],
                      "trechos": [(round(float(pid[r["id"]]["t0"]), 3), round(float(pid[r["id"]]["t1"]), 3))],
                      "motivo": f"o mesmo trecho da gravação já aparece no plano {r['de']} ({r['s']:.1f} s iguais)".replace(".", ",")}
                     for r in repetidos(edl) if r["id"] not in ja and not r.get("sem_voz")]


BOCA_AVISA_S = 0.5             # rosto grande falando por mais que isto, por cima da voz de outra pessoa


def _avisos_de_hoje(edl: dict, cob: dict, an, fora=()) -> dict:
    """23/12: o que a conferência viu e não segura, no filme de hoje: {"repetidos_sem_fala": [...], "boca_sem_som": {plano: s}}. A segunda é a boca de
    quem não dá voz a nenhuma fala do filme (a vendedora por cima da voz do dono): a medida do som não a acusa, porque a voz não é de ninguém daqui.
    `cob`: {plano com rosto na tela e sem anotação de quem olhou: trechos}; `an(fonte)` -> análise. Medida que falha não derruba a conferência."""
    from motor.etapas import cobertura_livre as COBL
    from motor.etapas import produto_falado as PF
    from motor.etapas.montagem.comum import montagem_de_hoje
    if not montagem_de_hoje(edl):
        return {}
    out, bocas = {}, {}
    rep = [f"{r['id']} (de {r['de']}, {r['s']:.1f} s)".replace(".", ",") for r in repetidos(edl) if r.get("sem_voz")]
    for p in edl.get("planos") or []:
        if p["id"] not in cob or p["id"] in fora or p.get("rampa"):
            continue
        try:
            a = an(p["fonte"]) or {}
            ambiente = [(float(m["t0"]), float(m["t1"])) for m in (a.get("visao") or {}).get("momentos") or [] if COBL.voz_do_ambiente(a, m)]
            falando = PF._tirar(COBL.uniao(COBL.boca(a)), ambiente)
            s = sum(COBL.comum(_src(p, i), _src(p, j), falando) for i, j in cob[p["id"]])
        except Exception:  # noqa: BLE001 - análise incompleta: sem aviso
            continue
        if s > BOCA_AVISA_S:
            bocas[p["id"]] = round(s, 2)
    return {**({"repetidos_sem_fala": rep} if rep else {}), **({"boca_sem_som": bocas} if bocas else {})}


def _dizer(av: dict) -> list[str]:
    """Os avisos de `_avisos_de_hoje` em frase."""
    return [*(["AVISO: trecho repetido em imagem sem fala por baixo: " + ", ".join(av["repetidos_sem_fala"])] if av.get("repetidos_sem_fala") else []),
            *(["AVISO: alguém de frente aparece falando por cima da voz de outro: " + ", ".join(f"{i} ({s:.1f} s)".replace(".", ",") for i, s in av["boca_sem_som"].items())]
              if av.get("boca_sem_som") else [])]


def _cos(a, b) -> float | None:
    import numpy as np
    if a is None or b is None:
        return None
    a, b = np.asarray(a, np.float64).ravel(), np.asarray(b, np.float64).ravel()
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    return None if na < 1e-9 or nb < 1e-9 else float(a @ b / (na * nb))


def com_rosto_na_tela(cruz: list[tuple[dict, float, float]], vistos: list[float] | None) -> list[tuple[dict, float, float]]:
    """Função pura (23/12): os cruzamentos só no tempo em que o rosto aparece (a amostra e um passo para cada lado). O take que começa
    em quem segura o produto e desce para o produto era reprovado pela fala dita DEPOIS, com o rosto já fora do quadro."""
    janelas: list[list[float]] = []
    for t in sorted(vistos or []):
        if janelas and t - PASSO_AMOSTRA <= janelas[-1][1] + 1e-6:
            janelas[-1][1] = t + PASSO_AMOSTRA
        else:
            janelas.append([t - PASSO_AMOSTRA, t + PASSO_AMOSTRA])
    return [(v, max(a, j0), min(b, j1)) for v, a, b in cruz for j0, j1 in janelas if min(b, j1) - max(a, j0) >= CRUZAMENTO_MIN_S]


def _de_quem_fala_no_filme(c, p: dict, v: dict, voz_tela, sr: int, s0: float, s1: float) -> str | None:
    """23/12: a voz ouvida no take é de outra pessoa DO filme? -> o id de uma fala dela, ou None (é de fora do filme, ou de quem está atrás da câmera).
    Com a assinatura, compara com uma fala de cada gravação do filme; sem ela, vale a gravação que também dá voz ao filme."""
    from motor.etapas import falante as F
    from motor.etapas.qa import voz_externa as VE
    fora = (((analise_da_fonte(c.fontes, p["fonte"]) or {}).get("transcricao") or {}).get("ouvido") or {}).get("fora") or []
    if sum(max(0.0, min(s1, float(b)) - max(s0, float(a))) for a, b in fora) > 0.5 * (s1 - s0):
        return None
    por_fonte: dict[str, dict] = {}
    for u in c.edl.get("voz") or []:
        b = _base(u["fonte"])
        if b not in por_fonte or float(u["s1"]) - float(u["s0"]) > float(por_fonte[b]["s1"]) - float(por_fonte[b]["s0"]):
            por_fonte[b] = u
    ass = VE._assinador(c)
    dela = ass.assinar(voz_tela, sr) if getattr(ass, "disponivel", False) else None
    if dela is None:
        u = por_fonte.get(_base(p["fonte"]))
        return u["id"] if u else None
    for u in por_fonte.values():
        x, off = c.audio_fonte(u["fonte"], sr)
        cs = _cos(dela, ass.assinar(VE._trecho(x, sr, float(u["s0"]) - off, float(u["s1"]) - off), sr))
        if cs is not None and cs >= F.LIMIAR:
            return u["id"]
    return None


def fala_na_tela(c, p: dict, cruz: list[tuple[dict, float, float]]) -> dict | None:
    """15/12: quem fala aparece falando outra coisa no take `p`? `cruz` = [(peça de voz, a, b)] cruzamentos fora de sincronia.
    -> {"fala": bool, "motivo"} ou None (não medido: sem as fontes, áudio que não se lê, voz no take sem como identificar)."""
    import numpy as np

    from motor import audio_fala
    from motor.etapas import falante as F
    from motor.etapas.qa import voz_externa as VE
    for v, a, b in cruz:
        if mesmo_trecho(p, v, a, b):
            return {"fala": True, "motivo": f"o take mostra o trecho da própria fala {v['id']} deslocado "
                                            f"({_src(p, a) - _src(v, a):+.2f} s)".replace(".", ",")}
    from motor.etapas.montagem.comum import montagem_de_hoje
    hoje = montagem_de_hoje(getattr(c, "edl", None))
    for v, a, b in cruz if hoje else ():
        u = next((u for u in c.edl.get("voz") or [] if u["id"] != v["id"] and mesmo_trecho(p, u, a, b)), None)
        if u is not None:
            return {"fala": True, "motivo": f"a pessoa aparece dizendo a fala {u['id']} por cima da fala {v['id']}"}
    if getattr(c, "fontes", None) is None:
        return None
    sr = VE.SR_FALA
    try:
        x, off = c.audio_fonte(p["fonte"], sr)
        piso = VE._piso_fonte(c, p["fonte"])
    except Exception:  # noqa: BLE001 - sem ouvir o take: não medido (vale a régua antiga)
        return None
    outras = []
    for v, a, b in cruz:
        s0, s1 = sorted((_src(p, a), _src(p, b)))
        seg = VE._trecho(x, sr, s0 - off, s1 - off)
        ts, f, lv = audio_fala.f0_serie(seg, sr)
        pis = min(piso, float(np.percentile(lv, 10))) if len(lv) else piso
        trechos = VE.voz_continua(ts, f, lv, pis)
        if not trechos:
            continue                                      # ninguém fala no take neste cruzamento
        voz_tela = np.concatenate([seg[int(ta * sr):int(tb * sr)] for ta, tb in trechos])
        try:
            xv, offv = c.audio_fonte(v["fonte"], sr)
            ref = VE._trecho(xv, sr, float(v["s0"]) - offv, float(v["s1"]) - offv)
        except Exception:  # noqa: BLE001
            return None
        mesma, como = None, ""
        try:
            ass = VE._assinador(c)
            if getattr(ass, "disponivel", False):
                cs = _cos(ass.assinar(voz_tela, sr), ass.assinar(ref, sr))
                if cs is not None:
                    mesma, como = cs >= F.LIMIAR, f"assinatura {cs:.2f}"
        except Exception:  # noqa: BLE001 - sem assinatura, tenta a altura da voz
            mesma = None
        if mesma is None:
            t1, t2 = F.tom_hz(voz_tela, sr), F.tom_hz(ref, sr)
            if t1 and t2:
                mesma, como = abs(t1 / t2 - 1.0) < VE.TOM_LONGE, f"altura da voz {t1:.0f} x {t2:.0f} Hz"
        if mesma is None:
            return None
        dur = sum(tb - ta for ta, tb in trechos)
        if mesma:
            return {"fala": True, "motivo": f"a voz de {v['id']} fala no take mostrado ({dur:.1f} s, {como})".replace(".", ",")}
        if hoje:
            try:
                u = _de_quem_fala_no_filme(c, p, v, voz_tela, sr, s0, s1)
            except Exception:  # noqa: BLE001 - não deu para saber de quem é: vale a régua antiga
                return None
            if u:
                return {"fala": True, "motivo": f"outra pessoa do filme (a voz de {u}) aparece falando por cima de {v['id']} ({dur:.1f} s)".replace(".", ",")}
        outras.append(f"outra voz fala no take ({como})")
    return {"fala": False, "motivo": "; ".join(outras) or "ninguém fala no take mostrado"}


def _detector(c):
    """O detector de rosto da frente A (YuNet; Haar se configurado), em cache na conferência. None se não há nenhum."""
    d = getattr(c, "_rostos", None)
    if d is None:
        try:
            from motor.provedores.visao_local import DetectorRostos
            d = DetectorRostos(c.cfg)
        except Exception:  # noqa: BLE001
            return None
        c._rostos = d
    return None if getattr(d, "nome", "nenhum") == "nenhum" else d


def sequencia_max(ts: list[float], com_rosto: list[bool], passo: float = PASSO_AMOSTRA) -> int:
    """Função pura: maior número de amostras seguidas com rosto. Amostras a mais de 2 x `passo` uma da outra (trechos separados
    do mesmo plano) não contam como seguidas."""
    melhor, run, ant = 0, 0, None
    for t, r in zip(ts, com_rosto):
        run = (run + 1 if ant is not None and t - ant <= 2 * passo + 1e-6 else 1) if r else 0
        ant = t if r else None
        melhor = max(melhor, run)
    return melhor


def medir_rosto(c, det, ts: list[float]) -> dict:
    """Nos quadros do final em `ts`: "fracao" com rosto de altura >= 5% do quadro (None se nenhum quadro se leu), "quadro"
    (t, imagem) de maior rosto (evidência), "seguidas" (maior sequência de amostras seguidas com rosto; quadro que não se lê
    quebra a sequência), "larguras" (largura do maior rosto por quadro lido) e "primeiro_plano" (a maior largura, quando a
    maioria dos quadros lidos tem rosto >= ROSTO_MIN da largura; senão None)."""
    import cv2
    com, lidos, melhor = 0, 0, (0.0, None, None)
    tt, marcas, larguras = [], [], []
    for t in ts:
        q = c.quadro(t)
        if q is None:
            tt.append(t)
            marcas.append(False)
            continue
        lidos += 1
        img = cv2.resize(q, (max(1, c.W // 2), max(1, c.H // 2)))
        caixas = det.detectar(img)
        h = max([r[3] for r in caixas] or [0.0])
        w = max([r[2] for r in caixas] or [0.0])
        larguras.append(round(float(w), 3))
        if h >= ROSTO_ALTURA_MIN:
            com += 1
        tt.append(t)
        marcas.append(h >= ROSTO_ALTURA_MIN)
        if melhor[2] is None or h > melhor[0]:
            melhor = (h, t, q)
    if not lidos:
        return {"fracao": None, "quadro": None, "seguidas": 0, "larguras": [], "primeiro_plano": None}
    grandes = [w for w in larguras if w >= ROSTO_MIN]
    return {"fracao": com / lidos, "quadro": (melhor[1], melhor[2]), "seguidas": sequencia_max(tt, marcas), "larguras": larguras, "vistos": [t for t, r in zip(tt, marcas) if r],
            "primeiro_plano": max(grandes) if len(grandes) * 2 > len(larguras) else None}


def _caixas_em(c, det, ts: list[float]) -> dict:
    """{t: caixas do detector (ou None se o quadro não se lê)} para os instantes de `ts`, com os quadros de UMA leitura do
    final (`Conferencia.quadros_em`, conferida byte a byte contra o seek). Mesma conta de `medir_rosto` (meia resolução)."""
    import cv2
    out = {}
    for t, q in c.quadros_em(sorted(set(ts))):
        out[t] = None if q is None else det.detectar(cv2.resize(q, (max(1, c.W // 2), max(1, c.H // 2))))
    return out


def medir_rosto_de(caixas_t: dict, ts: list[float]) -> dict:
    """`medir_rosto` sobre as caixas já detectadas (`_caixas_em`): o mesmo laço, na ordem de `ts`, com as mesmas contas. O
    quadro da evidência volta como (t, None): quem precisa lê esse quadro com o seek de sempre."""
    com, lidos, melhor = 0, 0, (0.0, None, False)
    tt, marcas, larguras = [], [], []
    for t in ts:
        caixas = caixas_t.get(t)
        if caixas is None:
            tt.append(t)
            marcas.append(False)
            continue
        lidos += 1
        h = max([r[3] for r in caixas] or [0.0])
        w = max([r[2] for r in caixas] or [0.0])
        larguras.append(round(float(w), 3))
        if h >= ROSTO_ALTURA_MIN:
            com += 1
        tt.append(t)
        marcas.append(h >= ROSTO_ALTURA_MIN)
        if not melhor[2] or h > melhor[0]:
            melhor = (h, t, True)
    if not lidos:
        return {"fracao": None, "quadro": None, "seguidas": 0, "larguras": [], "primeiro_plano": None}
    grandes = [w for w in larguras if w >= ROSTO_MIN]
    return {"fracao": com / lidos, "quadro": (melhor[1], None), "seguidas": sequencia_max(tt, marcas), "larguras": larguras, "vistos": [t for t, r in zip(tt, marcas) if r],
            "primeiro_plano": max(grandes) if len(grandes) * 2 > len(larguras) else None}


def deltas_medidos(c, planos: list[dict], vozes: list[dict]) -> dict:
    """Diálogo (`varias`) com as fontes: o atraso de cada par (câmera da voz, outra câmera) que se cruza no filme, MEDIDO pela
    conferência no áudio. Fora do diálogo ou sem as fontes: {} (nada muda)."""
    if str((c.edl.get("origem") or {}).get("vozes") or "auto") != "varias" or getattr(c, "fontes", None) is None:
        return {}
    out = {}
    for x in cruzamentos([p for p in planos if not de_banco(p)], vozes):
        if x["sincronizado"]:
            continue
        p = next(q for q in planos if q["id"] == x["plano"])
        v = next(q for q in vozes if q["id"] == x["voz"])
        if _base(p["fonte"]) == _base(v["fonte"]) or (v["fonte"], p["fonte"]) in out:
            continue
        m = c.sincronia(v["fonte"], p["fonte"])
        if m is not None:
            out[(v["fonte"], p["fonte"])] = m["delta"]
    return out


# ================================================================== 16/12 (onda 9): a mesma régua ANTES do render (portão)
# Super Kal, filme do Léo (p_89aa45e10e): a v16 foi segurada por esta checagem só DEPOIS do render inteiro (P24 e P38: o take mostra
# a própria fala deslocada, +0,39 s e -0,62 s; P31: a voz de B5.0.1 fala no take mostrado, altura 188 x 178 Hz), e a v17 de novo.
# Quase tudo da régua se mede sem o filme pronto: os cruzamentos e o `mesmo_trecho` são só EDL; a voz no take (`fala_na_tela`) é
# medida no áudio da FONTE; o atraso entre as câmeras do diálogo (`deltas_medidos`) também. Só o rosto vinha dos quadros do filme:
# aqui ele vem dos quadros-chave da análise da fonte (`analise.sinais.rostos`, o mesmo detector YuNet), no tempo de fonte de cada
# amostra, com o zoom do enquadre e o tamanho da janela/PiP. Medido na v16: a mesma decisão de pessoa na tela da conferência nos
# 11 planos de cobertura (P01, P06, P11 fora; P13, P20, P24, P31, P35, P38, P40 dentro; P17 fica abaixo pela análise, e não fala).
# O portão segura SÓ o que a conferência reprovaria com certeza: quem fala aparece falando outra coisa (pessoa na tela pela
# análise) e o take com o olhar "camera" anotado. O resto (rosto sem anotação e sem como medir a fala; e, desde o fecho da onda
# 9, também o take da própria fala deslocada quando a análise não tem o rosto daquele trecho: `nao_verificados`) fica para a
# conferência completa, que vê o filme pronto. O rosto só conta quando cai no pedaço da fonte que aparece no filme
# (`janela_visivel`).
ROSTO_KF_MAX_S = 0.6           # amostra sem quadro-chave da análise a menos disto (tempo de fonte) não conta como lida


def analise_da_fonte(fontes, fid: str, _cache: dict | None = None) -> dict | None:
    """A analise.json ao lado do áudio da fonte (onde `montagem.cortes.palavras` também lê). None quando não há."""
    import json
    import pathlib
    try:
        arq = pathlib.Path(fontes.audio(fid)).parent / "analise.json"
    except Exception:  # noqa: BLE001 - fonte que não se resolve: sem análise
        return None
    if _cache is not None and str(arq) in _cache:
        return _cache[str(arq)]
    try:
        a = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None
    except (OSError, ValueError):
        a = None
    if _cache is not None:
        _cache[str(arq)] = a
    return a


def escala_no_filme(p: dict, t: float, midia: dict | None, W: int, H: int) -> tuple[float, float]:
    """(fator da altura, fator da largura): quanto uma medida normalizada da FONTE vale no quadro do filme no instante `t`. O
    quadro da fonte cobre o 9:16 (a dimensão que sobra é cortada), o `enquadre` [[u, zoom, cx, cy]] aproxima, e a janela/PiP
    mostra o plano no tamanho dela (cobrindo a caixa da janela)."""
    from motor.etapas.montagem.comum import interp_kf
    a_f = W / max(1, H)
    ws, hs = (midia or {}).get("w"), (midia or {}).get("h")
    a_s = (float(ws) / float(hs)) if ws and hs else a_f
    dur = max(1e-6, float(p["t1"]) - float(p["t0"]))
    kf = p.get("enquadre") or []
    z = float(interp_kf(kf, max(0.0, min(1.0, (t - float(p["t0"])) / dur)))[0]) if kf else 1.0
    j = p.get("janela") or None
    jw, jh = (float(j["w"]), float(j["h"])) if isinstance(j, dict) and j.get("w") and j.get("h") else (1.0, 1.0)
    # a fonte cobre a caixa (jw x jh do quadro; tela cheia = 1 x 1): o lado que sobra é cortado
    return z * max(jw * a_f / a_s, jh), z * max(jw, jh * a_s / a_f)


def janela_visivel(p: dict, t: float, fh: float, fw: float) -> tuple[float, float, float, float] | None:
    """16/12 (fecho da onda 9, achado do revisor): o pedaço da FONTE (normalizado, centro cx, cy e tamanho vw x vh) que aparece no
    quadro do filme no instante `t`: o recorte para o 9:16 e o zoom do enquadre (`escala_no_filme`: fh, fw) em volta do centro do
    enquadre [u, zoom, cx, cy] ou do `trajeto` [[s, cx, cy]] (tempo da fonte). None = não dá para saber pelo EDL (o enquadre
    automático `seguir: rosto` sem trajeto segue o rosto: o rosto está na janela)."""
    from motor.etapas.montagem.comum import interp_kf
    if p.get("seguir") == "rosto" and not p.get("trajeto"):
        return None
    j = p.get("janela") or None
    jw, jh = (float(j["w"]), float(j["h"])) if isinstance(j, dict) and j.get("w") and j.get("h") else (1.0, 1.0)
    vw, vh = min(1.0, jw / max(1e-6, fw)), min(1.0, jh / max(1e-6, fh))
    cx, cy = 0.5, 0.5
    kf = p.get("enquadre") or []
    if kf and len(kf[0]) >= 4:
        dur = max(1e-6, float(p["t1"]) - float(p["t0"]))
        v = interp_kf(kf, max(0.0, min(1.0, (t - float(p["t0"])) / dur)))
        cx, cy = float(v[1]), float(v[2])
    tr = [x for x in p.get("trajeto") or [] if isinstance(x, (list, tuple)) and len(x) >= 3]
    if tr:
        s = _src(p, t)
        tr = sorted(tr, key=lambda x: float(x[0]))
        if s <= float(tr[0][0]):
            cx, cy = float(tr[0][1]), float(tr[0][2])
        elif s >= float(tr[-1][0]):
            cx, cy = float(tr[-1][1]), float(tr[-1][2])
        else:
            for a, b in zip(tr, tr[1:]):
                if float(a[0]) <= s <= float(b[0]):
                    x = (s - float(a[0])) / max(1e-9, float(b[0]) - float(a[0]))
                    cx, cy = float(a[1]) + (float(b[1]) - float(a[1])) * x, float(a[2]) + (float(b[2]) - float(a[2])) * x
                    break
    cx = min(max(cx, vw / 2), 1 - vw / 2)                 # a janela não sai da fonte (a montagem prende do mesmo jeito)
    cy = min(max(cy, vh / 2), 1 - vh / 2)
    return cx, cy, vw, vh


def rosto_pela_analise(p: dict, ts: list[float], analise: dict | None, W: int, H: int) -> dict:
    """A medida de `medir_rosto` (fração com rosto >= ROSTO_ALTURA_MIN, seguidas, larguras, primeiro plano) com as caixas dos
    quadros-chave da análise da fonte em vez dos quadros do filme. Amostra sem quadro-chave a até ROSTO_KF_MAX_S não é lida."""
    vazio = {"fracao": None, "quadro": None, "seguidas": 0, "larguras": [], "primeiro_plano": None}
    if not analise:
        return vazio
    kts = sorted(float(q["t"]) for q in ((analise.get("derivados") or {}).get("quadros_chave") or []) if q.get("t") is not None)
    ros = [(float(r["t"]), r.get("caixas") or []) for r in ((analise.get("sinais") or {}).get("rostos") or []) if r.get("t") is not None]
    if not kts and ros:
        kts = sorted({t for t, _ in ros})
    if not kts:
        return vazio
    com, lidos, tt, marcas, larguras = 0, 0, [], [], []
    for t in ts:
        s = _src(p, t)
        k = min(kts, key=lambda x: abs(x - s))
        tt.append(t)
        if abs(k - s) > ROSTO_KF_MAX_S:
            marcas.append(False)
            continue
        caixas = next((cx for tk, cx in ros if abs(tk - k) < 0.02), [])
        fh, fw = escala_no_filme(p, t, analise.get("midia"), W, H)
        # fecho da onda 9: só conta o rosto que CAI no pedaço da fonte que aparece no filme (recorte 9:16 + zoom + centro do
        # enquadre); antes um rosto fora do recorte (fonte deitada) contava como pessoa na tela e o portão segurava à toa
        vis = janela_visivel(p, t, fh, fw)
        if vis is not None:
            vcx, vcy, vw, vh = vis
            caixas = [r for r in caixas if len(r) >= 4 and abs(float(r[0]) + float(r[2]) / 2 - vcx) <= vw / 2
                      and abs(float(r[1]) + float(r[3]) / 2 - vcy) <= vh / 2]
        h = max([float(r[3]) for r in caixas if len(r) >= 4] or [0.0]) * fh
        w = max([float(r[2]) for r in caixas if len(r) >= 4] or [0.0]) * fw
        lidos += 1
        larguras.append(round(w, 3))
        com += h >= ROSTO_ALTURA_MIN
        marcas.append(h >= ROSTO_ALTURA_MIN)
    if not lidos:
        return vazio
    grandes = [w for w in larguras if w >= ROSTO_MIN]
    return {"fracao": com / lidos, "quadro": None, "seguidas": sequencia_max(tt, marcas), "larguras": larguras, "vistos": [t for t, r in zip(tt, marcas) if r],
            "primeiro_plano": max(grandes) if len(grandes) * 2 > len(larguras) else None}


def checar_antes_do_render(c, analises: dict | None = None) -> dict:
    """A régua de `checar` sem o filme pronto (portão). `analises` = {câmera (base da fonte): analise} injetável; sem ela, lê a
    analise.json de cada fonte (`c.fontes`). Devolve o item no formato de `checar` (valor com `reprovados`, que o conserto usa),
    com `antes_do_render: True`. Segura só o que a conferência reprovaria com certeza (ver o bloco acima)."""
    planos, vozes = c.edl.get("planos") or [], c.edl.get("voz") or []
    deltas = deltas_medidos(c, planos, vozes)
    cob = coberturas(planos, vozes, deltas)
    outra = sorted({x["plano"] for x in cruzamentos(planos, vozes, deltas) if x.get("camera") == "outra"})
    if not cob and not _reprovar_repetidos(c.edl, []):
        av = _avisos_de_hoje(c.edl, {}, None)
        return {"ok": True, "valor": {"antes_do_render": True, "reprovados": [], "sincronizados_outra_camera": outra, **av},
                "detalhe": "; ".join(["antes do render: nenhuma cobertura (todo trecho com fala mostra o take da fala)", *_dizer(av)])}
    pid = {p["id"]: p for p in planos}
    cache: dict = {}

    def an(fid):
        if analises is not None:
            return analises.get(_base(fid)) or analises.get(fid)
        return analise_da_fonte(c.fontes, fid, cache) if getattr(c, "fontes", None) is not None else None
    medir = [i for i in cob if (pid[i].get("cobertura") or {}).get("olhar") != "camera"]
    med = {i: rosto_pela_analise(pid[i], tempos_amostra(cob[i]), an(pid[i]["fonte"]), c.W, c.H) for i in medir}
    fracao = {i: m["fracao"] for i, m in med.items()}
    seguidas = {i: m["seguidas"] for i, m in med.items()}
    primeiro = {i: m["primeiro_plano"] for i, m in med.items()}
    vid = {v["id"]: v for v in vozes}
    fala_tela: dict = {}
    for i in medir:
        cob_i = pid[i].get("cobertura") or {}
        f_i = fracao.get(i)
        na_tela = f_i is not None and (f_i >= FRACAO_ROSTO_MIN or int(seguidas.get(i) or 0) >= SEGUIDAS_ROSTO_MIN or primeiro.get(i) is not None)
        if not na_tela or (cob_i.get("olhar") in OLHARES and str(cob_i.get("assunto") or "").strip()):
            continue
        cruz = com_rosto_na_tela([(vid[x["voz"]], x["a"], x["b"]) for x in cruzamentos([pid[i]], vozes, deltas) if not x["sincronizado"]], med[i].get("vistos"))
        try:
            fala_tela[i] = fala_na_tela(c, pid[i], cruz)
        except Exception:  # noqa: BLE001 - medida que quebra: fica para a conferência completa
            fala_tela[i] = None
    segura, nao_verif = [], []
    for r in decidir(planos, vozes, fracao, seguidas, primeiro, deltas, fala_tela):
        if r["olhar"] == "camera" or str(r["motivo"]).startswith("quem fala aparece falando outra coisa"):
            segura.append(r)
        elif r["fracao"] is None:
            # fecho da onda 9 (achado do revisor): sem o rosto pela análise o portão NÃO segura. A conferência completa mede o rosto
            # no filme e pode aprovar (rosto fora da tela); segurar aqui gastava uma tentativa barata a cada volta num ponto que a
            # conferência deixaria passar (o mesmo padrão de tentativas gastas no portão do incidente). Fica anotado.
            cruz = [x for x in cruzamentos([pid[r["id"]]], vozes, deltas) if not x["sincronizado"]]
            x = next((x for x in cruz if mesmo_trecho(pid[r["id"]], vid[x["voz"]], x["a"], x["b"])), None)
            if x is not None:
                v = vid[x["voz"]]
                d = _src(pid[r["id"]], x["a"]) - _src(v, x["a"])           # o deslocamento do MESMO cruzamento da voz (nit)
                nao_verif.append({"id": r["id"], "motivo": (f"o take mostra o trecho da própria fala {v['id']} deslocado ({d:+.2f} s), "
                                                            f"mas o rosto não foi medido antes do render: a conferência julga").replace(".", ",")})
    segura = _reprovar_repetidos(c.edl, segura)
    linhas = [f"{r['id']} ({', '.join(f'{a:.2f}-{b:.2f} s' for a, b in r['trechos'])}"
              + (f", rosto em {r['fracao']:.0%} das amostras pela análise" if r["fracao"] is not None else "") + f"): {r['motivo']}"
              for r in segura]
    av = _avisos_de_hoje(c.edl, {i: cob[i] for i in fala_tela}, an, {r["id"] for r in segura})
    d = [f"antes do render: {len(cob)} plano(s) de cobertura sobre fala; rosto pela análise das fontes em {sum(1 for i in medir if fracao.get(i) is not None)}", *_dizer(av)]
    if linhas:
        d.append(f"{len(segura)} reprovado(s): " + "; ".join(linhas))
    return {"ok": not segura,
            "valor": {"antes_do_render": True, "reprovados": [r["id"] for r in segura], "sincronizados_outra_camera": outra,
                      "coberturas": {i: {"trechos": cob[i], "fracao_rosto": None if fracao.get(i) is None else round(fracao[i], 2),
                                         "seguidas": seguidas.get(i), "rosto_largura": (med.get(i) or {}).get("larguras"),
                                         "primeiro_plano": primeiro.get(i), "rosto_por": "analise"} for i in cob},
                      "fala_na_tela": {i: ft for i, ft in fala_tela.items() if ft is not None},
                      **({"nao_verificados": nao_verif} if nao_verif else {}), **av},
            "detalhe": "; ".join(d)}


def checar(c, detector=None):
    planos, vozes = c.edl.get("planos") or [], c.edl.get("voz") or []
    deltas = deltas_medidos(c, planos, vozes)
    cob = coberturas(planos, vozes, deltas)
    outra = sorted({x["plano"] for x in cruzamentos(planos, vozes, deltas) if x.get("camera") == "outra"})
    sinc_txt = (f"; {len(outra)} plano(s) da outra câmera em sincronia pelo som: " + ", ".join(outra)) if outra else ""
    # 22/12: o apoio de banco não entra na régua da boca; sobre preço ou oferta, avisa
    oferta = apoio_sobre_oferta(c.edl)
    n_banco = sum(1 for p in planos if de_banco(p))
    if n_banco:
        sinc_txt += f"; {n_banco} plano(s) de imagem de banco (sem boca para conferir)" + ("; AVISO: " + "; ".join(oferta) if oferta else "")
    if not cob and not _reprovar_repetidos(c.edl, []):
        av = _avisos_de_hoje(c.edl, {}, None)
        sinc_txt += "".join("; " + x for x in _dizer(av))
        val = {**({"sincronizados_outra_camera": outra} if outra else {}), **({"apoio_sobre_oferta": oferta} if oferta else {}), **av}
        return {"ok": True, "valor": val or None,
                "detalhe": f"nenhuma cobertura: {len(planos)} plano(s), todo trecho com fala mostra o take da fala (ou nenhuma imagem por cima de fala)" + sinc_txt}
    pid = {p["id"]: p for p in planos}
    medir = [i for i in cob if (pid[i].get("cobertura") or {}).get("olhar") != "camera"]
    det = detector
    if medir and det is None:
        det = _detector(c)
        if det is None:
            return {"ok": False, "bloqueia": True, "valor": {"coberturas": sorted(cob)},
                    "detalhe": f"NÃO VERIFICADO: detector de rosto indisponível; {len(cob)} plano(s) de cobertura sem conferir se a pessoa está na tela"}
    # 02/12 (QA mais rápido, mesma medida): os quadros de todos os planos saem de uma leitura só do final, em vez de um seek
    # por amostra; se a leitura em lote divergir do seek (ou o objeto não a tiver), o caminho de antes, plano a plano.
    amostras = {i: tempos_amostra(cob[i]) for i in medir}
    med = None
    if hasattr(c, "quadros_em") and os.environ.get("EDITOR_QA_ROSTO_LOTE", "1") != "0":
        from motor.etapas.qa import LoteDivergiu
        try:
            caixas_t = _caixas_em(c, det, [t for ts in amostras.values() for t in ts])
            med = {i: medir_rosto_de(caixas_t, amostras[i]) for i in medir}
        except LoteDivergiu:
            med = None
    if med is None:
        med = {i: medir_rosto(c, det, amostras[i]) for i in medir}
    fracao = {i: m["fracao"] for i, m in med.items()}
    seguidas = {i: m["seguidas"] for i, m in med.items()}
    primeiro = {i: m["primeiro_plano"] for i, m in med.items()}
    # 15/12: rosto na tela sem anotação: quem aparece é quem fala, falando outra coisa? (medido no som do take)
    vid = {v["id"]: v for v in vozes}
    fala_tela: dict = {}
    for i in medir:
        cob_i = pid[i].get("cobertura") or {}
        f_i = fracao.get(i)
        na_tela = f_i is not None and (f_i >= FRACAO_ROSTO_MIN or int(seguidas.get(i) or 0) >= SEGUIDAS_ROSTO_MIN or primeiro.get(i) is not None)
        if not na_tela or (cob_i.get("olhar") in OLHARES and str(cob_i.get("assunto") or "").strip()):
            continue
        cruz = com_rosto_na_tela([(vid[x["voz"]], x["a"], x["b"]) for x in cruzamentos([pid[i]], vozes, deltas) if not x["sincronizado"]], med[i].get("vistos"))
        try:
            fala_tela[i] = fala_na_tela(c, pid[i], cruz)
        except Exception:  # noqa: BLE001 - medida que quebra: régua antiga (não passa calado)
            fala_tela[i] = None
    reprov = _reprovar_repetidos(c.edl, decidir(planos, vozes, fracao, seguidas, primeiro, deltas, fala_tela))
    evid = []
    for r in reprov:
        t, q = (med.get(r["id"]) or {}).get("quadro") or (None, None)
        if q is None and t is not None:                  # medida em lote: o quadro do maior rosto, lido com o seek de sempre
            q = c.quadro(t)
        if q is None:
            t = round((r["trechos"][0][0] + r["trechos"][0][1]) / 2, 2)
            q = c.quadro(t)
        if q is not None:
            evid.append(c.salvar_quadro(q, f"cobertura_{r['id']}_{t:.1f}.jpg"))
    linhas = [f"{r['id']} ({', '.join(f'{a:.2f}-{b:.2f} s' for a, b in r['trechos'])}"
              + (f", rosto em {r['fracao']:.0%} dos quadros" if r["fracao"] is not None else "")
              + (f", {seguidas[r['id']]} amostras seguidas" if seguidas.get(r["id"], 0) >= SEGUIDAS_ROSTO_MIN else "")
              + f"): {r['motivo']}" for r in reprov]
    nome = getattr(det, "nome", "detector") if det is not None else "sem detector"
    av = _avisos_de_hoje(c.edl, {i: cob[i] for i in fala_tela}, lambda fid: analise_da_fonte(c.fontes, fid), {r["id"] for r in reprov})
    d = [f"{len(cob)} plano(s) de cobertura sobre fala; rosto medido em {len(medir)} ({nome})" + sinc_txt, *_dizer(av)]
    if linhas:
        d.append(f"{len(reprov)} reprovado(s): " + "; ".join(linhas))
    apoio = [i for i, ft in fala_tela.items() if ft is not None and not ft.get("fala") and i not in {r["id"] for r in reprov}]
    if apoio:
        d.append("apoio com pessoa que não fala por cima: " + ", ".join(f"{i} ({fala_tela[i]['motivo']})" for i in apoio))
    anotados = [i for i in cob if pid[i].get("cobertura") and i not in {r['id'] for r in reprov}]
    if anotados:
        d.append("com conferência de sintonia: " + ", ".join(f"{i} ({pid[i]['cobertura'].get('olhar')}: {str(pid[i]['cobertura'].get('assunto', ''))[:50]})"
                                                          for i in anotados))
    return {"ok": not reprov, "evidencia": evid,
            "valor": {"coberturas": {i: {"trechos": cob[i], "fracao_rosto": None if fracao.get(i) is None else round(fracao[i], 2),
                                         "seguidas": seguidas.get(i), "rosto_largura": (med.get(i) or {}).get("larguras"),
                                         "primeiro_plano": primeiro.get(i)} for i in cob},
                      "reprovados": [r["id"] for r in reprov], "sincronizados_outra_camera": outra,
                      **({"apoio_sobre_oferta": oferta} if oferta else {}), **av,
                      "fala_na_tela": {i: ft for i, ft in fala_tela.items() if ft is not None}},
            "detalhe": "; ".join(d)}
