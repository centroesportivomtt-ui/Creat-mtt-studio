"""23/12 (bancada): o conserto que quebra outra coisa era a maior classe de defeito do motor (32 de 148 correções). Aqui o Hypothesis
monta EDLs sintéticos parecidos com os do editor, sorteia sequências dos consertos que mexem no tempo do filme e cobra, depois de
cada passo, o que nunca pode mudar (`defeitos`). Achou, encolhe até o menor filme e a menor sequência que ainda falham.

Contra EDLs de verdade (nunca entram no repositório, que é público):
    EDITOR_BANCADA_EDLS=/pasta/com/edls python -m pytest -q tests/test_bancada_edl.py -k reais
"""
import collections
import copy
import glob
import hashlib
import json
import math
import os
import random
import tempfile

import pytest
from hypothesis import HealthCheck, configuration, given, settings
from hypothesis import strategies as st

import validar
from motor.etapas import conserto_local as CL
from motor.etapas.montagem import cortes as C
from motor.etapas.montagem.comum import interp_kf
from motor.etapas.montagem.planos import intervalo_fonte
from motor.etapas.qa import cobertura_sintonia as CS

configuration.set_hypothesis_home_dir(os.path.join(tempfile.gettempdir(), "hypothesis-bancada"))    # nada gravado no repositório
REAIS = os.environ.get("EDITOR_BANCADA_EDLS")
QUADRO = 1 / 30
SINC_ANTES, SINC_DEPOIS = 0.05, 0.10      # em sincronia até 0,05 s; acima de 0,10 s o olho vê a boca fora
FORA_MIN_S = 0.2                          # a boca só está fora da voz se passa disto seguido (é o MIN_SOBRA_S do conserto)
PASSO = 0.05


# ------------------------------------------------------------------ o que nunca pode mudar
def _fonte(x, t):
    return float(x["s0"]) + (t - float(x["t0"])) * float(x.get("vel", 1.0) or 1.0)


def _boca(edl):
    """{(peça de voz, instante da fonte dela em passos): desvio da imagem (s), ou None se quem está na tela não é a própria fala}.
    Pelo relógio da FONTE: vale mesmo que o filme encolha e que o plano seja partido ou mude de id."""
    out = {}
    for v in edl["voz"]:
        ps = [p for p in edl["planos"] if p["t0"] < v["t1"] and p["t1"] > v["t0"] and not p.get("rampa")
              and CS._base(p["fonte"]) == CS._base(v["fonte"])]
        for k in range(math.ceil((v["s0"] + 0.01) / PASSO), int((v["s1"] - 0.01) / PASSO) + 1):
            t = v["t0"] + (k * PASSO - v["s0"]) / float(v.get("vel", 1.0) or 1.0)
            p = next((q for q in ps if q["t0"] <= t < q["t1"]), None)
            out[v["id"], k] = abs(_fonte(p, t) - k * PASSO) if p else None
    return out


def _buracos(edl):
    """(maior buraco, maior sobreposição) entre planos seguidos."""
    pl = sorted((float(p["t0"]), float(p["t1"])) for p in edl["planos"])
    pares = [(0.0, 0.0), *pl, (float(edl["duracao"]), float(edl["duracao"]))]
    vaos = [b[0] - a[1] for a, b in zip(pares, pares[1:])]
    return max([0.0, *vaos]), max([0.0, *(-x for x in vaos)])


def _eventos(planos):
    """A hora, no filme, de cada flash e tremor dos planos."""
    return sorted((c, p["t0"] + e[0] * (p["t1"] - p["t0"])) for p in planos for c in ("flash", "tremor") for e in p.get(c) or [])


def _mudou_a_tela(antes, planos):
    """`planos` cortados de `antes` mostram a mesma coisa? Nas duas pontas de cada um, o plano e o fundo da cena estão no instante da
    fonte em que estavam (entre as pontas a rampa partida refaz a aceleração: `interp_kf` suaviza de chave a chave)."""
    def s(x, p, t):
        return interp_kf(x["rampa"], (t - p["t0"]) / (p["t1"] - p["t0"]))[0] if x.get("rampa") else _fonte({**x, "t0": p["t0"]}, t)
    out = []
    for q in planos:
        p = next(x for x in antes if x["t0"] <= (q["t0"] + q["t1"]) / 2 < x["t1"])
        pares = [(p, q)] + ([(p["cena"]["fundo"], q["cena"]["fundo"])] if (p.get("cena") or {}).get("fundo") else [])
        pulo = max(abs(s(x, p, t) - s(y, q, t)) for x, y in pares for t in (q["t0"], q["t1"]))
        if pulo > 0.01:
            out.append(f"{q['id']} mostra a fonte {pulo:.2f} s fora do lugar")
    ea, ed = _eventos(antes), _eventos(planos)
    if len(ea) != len(ed) or any(x[0] != y[0] or abs(x[1] - y[1]) > 0.01 for x, y in zip(ea, ed)):
        out.append(f"flash ou tremor repetido ou fora de hora: {len(ea)} -> {len(ed)}")
    return out


def _mostra_fala(p, edl):
    """O plano mostra a boca de alguma fala (mesma câmera, mesmo relógio)?"""
    def desvio(v):
        a, b = max(p["t0"], v["t0"]), min(p["t1"], v["t1"])
        return abs(_fonte(p, (a + b) / 2) - _fonte(v, (a + b) / 2)) if b - a > 0.04 else math.inf
    return not p.get("rampa") and any(CS._base(p["fonte"]) == CS._base(v["fonte"]) and desvio(v) < 0.26 for v in edl["voz"])


def _palavras(edl):
    """[(texto, (começo, fim) dela na fonte da peça em que caiu, ou None se está fora de toda fala)]."""
    out = []
    for w in (edl.get("legendas") or {}).get("palavras") or []:
        m = (float(w[0]) + float(w[1])) / 2
        v = min(edl["voz"], key=lambda x: max(float(x["t0"]) - m, m - float(x["t1"])), default=None)
        dentro = v is not None and v["t0"] - 0.15 <= m <= v["t1"] + 0.15
        out.append((str(w[2]), (_fonte(v, float(w[0])), _fonte(v, float(w[1]))) if dentro else None))
    return out


def _fora_do_filme(edl):
    D, out = float(edl["duracao"]) + 0.02, []

    def ve(nome, a, b):
        if a < -1e-3 or b > D or b < a:
            out.append(f"{nome} em {a:.2f}-{b:.2f} s")
    for lista, k0, k1 in (("motion", "de", "ate"), ("efeitos", "de", "ate"), ("sons_reais", "t0", "t1"), ("planos", "t0", "t1"),
                          ("voz", "t0", "t1"), ("blocos", "t0", "t1"), ("fx", "t", "t"), ("sfx", "t", "t")):
        for x in edl.get(lista) or []:
            ve(f"{lista} {x.get('id', '')}", float(x[k0]), float(x[k1]))
    leg = edl.get("legendas") or {}
    for campo in ("palavras", "y_trechos", "aperto_trechos", "vozes"):
        for w in leg.get(campo) or []:
            ve(f"legenda {campo}", float(w[0]), float(w[1]))
    return out


def retrato(edl):
    return {"boca": _boca(edl), "vaos": _buracos(edl), "palavras": _palavras(edl), "fora": len(_fora_do_filme(edl)),
            "fontes": {p["id"]: (*intervalo_fonte(p), float(p.get("vel", 1.0) or 1.0)) for p in edl["planos"]}}


def defeitos(antes, edl, *, mesma_fonte=True):
    """O que o conserto estragou: `antes` = `retrato` do filme antes dele. `mesma_fonte`: a operação não troca o trecho mostrado."""
    out, agora = [], _boca(edl)
    fora = pior = 0
    ultimo = None
    for (vid, k), d in sorted(agora.items(), key=lambda x: (x[0][0], x[0][1])):
        era = antes["boca"].get((vid, k))
        ruim = era is not None and era < SINC_ANTES and (d is None or d > SINC_DEPOIS)
        fora = (fora + 1 if ultimo == (vid, k - 1) else 1) if ruim else 0
        ultimo = (vid, k)
        pior = max(pior, fora)
    if pior * PASSO > FORA_MIN_S + 1e-6:
        out.append(f"boca fora da voz por {pior * PASSO:.2f} s")
    b, s = _buracos(edl)
    if b > antes["vaos"][0] + QUADRO:
        out.append(f"buraco de {b:.3f} s na imagem")
    if s > antes["vaos"][1] + QUADRO:
        out.append(f"plano por cima de plano por {s:.3f} s")
    ids = [p["id"] for p in edl["planos"]]
    if len(set(ids)) < len(ids):
        out.append("dois planos com o mesmo id")
    if mesma_fonte:
        for p in edl["planos"]:                              # a parte leva o id do plano de onde saiu, com «p<n>» no fim
            de = next((antes["fontes"][i] for i in sorted(antes["fontes"], key=len, reverse=True)
                       if p["id"] == i or p["id"].startswith(i + "p")), None)
            a, c = intervalo_fonte(p)
            if de is None or a < de[0] - 0.02 or c > de[1] + 0.02 or (not p.get("rampa") and abs(float(p.get("vel", 1.0) or 1.0) - de[2]) > 1e-6):
                out.append(f"{p['id']} mostra {a:.2f}-{c:.2f} s da fonte, fora do que o plano mostrava ({de})")
        pl = sorted(edl["planos"], key=lambda p: p["t0"])    # partir o take custa um salto na imagem: só vale entre duas falas
        for p, q in zip(pl, pl[1:]):
            if q["id"] not in antes["fontes"] and not (_mostra_fala(p, edl) and _mostra_fala(q, edl)):
                out.append(f"corte à toa em {q['t0']:.2f} s: {p['id']} ou {q['id']} não mostra fala nenhuma")
    soltas = collections.Counter(w for w, s in antes["palavras"] if s is None)
    eram = collections.defaultdict(list)
    for w, s in antes["palavras"]:
        if s is not None:
            eram[w].append(s)
    for w, s in _palavras(edl):
        if s is None:
            soltas[w] -= 1
            if soltas[w] < 0:
                out.append(f"legenda «{w}» sem fala embaixo")
        elif w not in soltas and not any(x[0] - 0.06 <= s[0] and s[1] <= x[1] + 0.06 for x in eram[w]):     # aparada, pode; andar, não
            out.append(f"legenda «{w}» no lugar errado da fala")
    f = _fora_do_filme(edl)
    if len(f) > antes["fora"]:
        out.append(f"fora do filme: {f[:3]}")
    planos = {p["id"]: p for p in edl["planos"]}
    for e in edl.get("efeitos") or []:
        p = planos.get(e.get("plano"))
        if p is None and e.get("plano") in antes["fontes"]:
            out.append(f"efeito {e['id']} aponta para o plano {e['plano']}, que não existe mais")
        elif p and not (p["t0"] - 0.03 <= e["de"] and e["ate"] <= p["t1"] + 0.03):
            out.append(f"efeito {e['id']} sai do plano {p['id']}")
    return out


# ------------------------------------------------------------------ os consertos sorteados
def _aparar(lado):
    def op(e, x, q):
        v = e["voz"][x % len(e["voz"])]
        CL.aparar_ponta(e, v["id"], lado, v["s0"] + q if lado == "s0" else v["s1"] - q)
    return op


def _tirar(e, x, q):
    v = e["voz"][x % len(e["voz"])]
    if CL.pode_tirar(e, v)[0]:
        CL.tirar_trecho(e, v)


def _pausa(e, x, q):
    """Um pedaço de pausa entre duas falas sai do filme (`_tirar_janela` sozinha: ninguém mexe na voz)."""
    vz = sorted(e["voz"], key=lambda v: v["t0"])
    vaos = [(a["t1"], b["t0"]) for a, b in zip(vz, vz[1:]) if b["t0"] - a["t1"] > 0.05]
    if vaos:
        a, b = vaos[x % len(vaos)]
        CL._tirar_janela(e, a, min(b, a + q))


def _partir(e, x, q):
    CL.partir_na_emenda(e, e["planos"][x % len(e["planos"])]["id"])


def _ressincronizar(e, x, q):
    CL.ressincronizar_cobertura(e, [e["planos"][x % len(e["planos"])]["id"]])


def _cobrir(e, x, q):
    CL.cobrir_buracos(e)


def _reenquadrar(e, x, q):
    e["planos"] = C.reenquadrar_longos(e["planos"], efeitos=e.get("efeitos"))


OPS = {"aparar_s0": _aparar("s0"), "aparar_s1": _aparar("s1"), "tirar_trecho": _tirar, "tirar_pausa": _pausa,
       "partir_na_emenda": _partir, "ressincronizar": _ressincronizar, "cobrir_buracos": _cobrir,
       "reenquadrar_longos": _reenquadrar}
TROCAM_A_FONTE = {"partir_na_emenda", "ressincronizar", "cobrir_buracos"}
MESMA_TELA = {"reenquadrar_longos"}         # corta de propósito, com salto de escala: o que passa na tela é o mesmo


def rodar(edl, ops):
    """Aplica cada (nome, qual, quanto) em `edl`. -> o primeiro defeito, com a operação que o causou, ou None."""
    r, contrato = retrato(edl), len(validar.erros("edl", edl))
    for nome, x, q in ops:
        antes = copy.deepcopy(edl["planos"]) if nome in MESMA_TELA else None
        OPS[nome](edl, x, q)
        d = defeitos(r, edl, mesma_fonte=nome not in TROCAM_A_FONTE | MESMA_TELA) + (_mudou_a_tela(antes, edl["planos"]) if antes else [])
        if d:
            return nome, x, q, d
        r = retrato(edl)
    erros = validar.erros("edl", edl)
    return (nome, x, q, [f"contrato: {erros[:2]}"]) if len(erros) > contrato else None


# ------------------------------------------------------------------ o filme sintético
ENQ = [[0, 1.0, 0.5, 0.4], [1, 1.06, 0.5, 0.42]]


@st.composite
def filmes(draw):
    """Um filme como os do editor: falas de uma câmera (coladas, com pausa, ou no mesmo take corrido), planos que mostram quem fala
    e que podem começar antes dela ou atravessar para a seguinte, apoio por cima do corte, câmera lenta e congelado (rampa), pessoa
    sobre outro fundo, e as camadas, sons, efeitos e legendas nos tempos do filme."""
    dec = lambda a, b: draw(st.integers(round(a * 100), round(b * 100))) / 100       # noqa: E731 - centésimos: o encolhimento fica legível
    vel = draw(st.sampled_from([1.0, 1.12]))
    t, s, voz, pal, blocos = dec(0, 0.4), 10.0, [], [], []
    for i in range(draw(st.integers(3, 7))):
        d = dec(0.8, 4.0)
        corrido = i > 0 and draw(st.booleans())                     # o mesmo take: a fonte anda junto com o filme na pausa
        vao = draw(st.sampled_from([0.0, 0.0, 0.12, 0.6])) if i else 0.0
        t, s = round(t + vao, 4), round(s + (vao * vel if corrido else dec(0.5, 6.0)), 4)
        v = {"id": f"B{i // 2 + 1}.{i}.0", "bloco": f"B{i // 2 + 1}", "fonte": "C01", "s0": s, "s1": round(s + d * vel, 4), "t0": t,
             "t1": round(t + d, 4), "vel": vel, "texto": f"fala {i}"}
        n = max(1, int(d / 0.4))
        pal += [[round(t + d * k / n, 3), round(t + d * (k + 0.9) / n, 3), f"w{i}x{k}", 0, 0] for k in range(n)]
        voz.append(v)
        t, s = v["t1"], v["s1"]
        if blocos and blocos[-1]["id"] == v["bloco"]:
            blocos[-1]["t1"] = t
        else:
            blocos.append({"id": v["bloco"], "funcao": "prova", "intensidade": 2, "t0": blocos[-1]["t1"] if blocos else 0.0, "t1": t})
    dur = round(t + dec(0, 1.0), 4)
    blocos[-1]["t1"] = dur
    # cortes de imagem: em cima do começo da fala, um pouco antes (a imagem entra primeiro), já dentro dela, ou nenhum (o plano
    # atravessa para a fala seguinte)
    cortes = [draw(st.sampled_from([0.0, 0.0, 0.4]))]                 # 0,4: a abertura sem imagem, que `cobrir_buracos` fecha
    for v in voz:
        c = draw(st.sampled_from([0.0, 0.0, -0.0004, -0.1, -0.35, -0.8, 0.3, None]))
        if c is not None and cortes[-1] + 0.25 < v["t0"] + c < dur - 0.25:
            cortes.append(round(v["t0"] + c, 4))
    planos, efeitos = [], []
    for i, (a, b) in enumerate(zip(cortes, [*cortes[1:], dur])):
        p = {"id": f"P{i:02d}", "bloco": "B1", "t0": a, "t1": b, "fonte": "C02", "s0": dec(0, 30), "vel": vel, "enquadre": ENQ, "estab": "auto",
             "seguir": "rosto", "cor": "neutro"}
        tipo = draw(st.sampled_from(["fala", "fala", "fala", "deslocada", "cena", "apoio", "lenta", "congela"]))
        if tipo in ("fala", "deslocada", "cena"):
            ali = [v for v in voz if min(b, v["t1"]) - max(a, v["t0"]) > 0.3]
            if ali:
                v = draw(st.sampled_from(ali))
                p.update(fonte="C01", s0=round(_fonte(v, a) + (0.6 if tipo == "deslocada" else 0.0), 4), trajeto=[[0, 0.5, 0.4], [60, 0.55, 0.4]])
            if tipo == "cena":
                p["cena"] = {"fundo": {"fonte": "C02", "s0": 5.0, "vel": 1.0, "enquadre": ENQ}}
        elif tipo != "apoio":
            s = p["s0"]
            p.update(vel=1.0, rampa=[[0, s], [0.4, round(s + 0.6 * (b - a), 3)], [1, round(s + (0.6 if tipo == "congela" else 0.9) * (b - a), 3)]])
        if draw(st.booleans()):
            p["flash"] = [[0.0, 0.12, 0.8]]
        planos.append(p)
        if b - a > 1.0 and draw(st.booleans()):
            efeitos.append({"id": f"E{i}", "tipo": "texto_objeto", "de": round(a + 0.1, 3), "ate": round(b - 0.1, 3), "plano": p["id"], "texto": "x"})
    meio = [(round(p["t0"], 3), round(p["t1"], 3)) for p in planos]
    return {
        "versao": "1", "projeto": "bancada", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "blocos": blocos,
        "fontes": {"C01": {"chave": "a.mp4"}, "C02": {"chave": "b.mp4"}}, "voz": voz, "planos": planos, "efeitos": efeitos,
        "motion": [{"id": f"M{i}", "modelo": "transicao" if i % 2 else "rotulo", "de": a, "ate": b, "props": {"corte": round((a + b) / 2, 3)}}
                   for i, (a, b) in enumerate(meio)],
        "fx": [{"tipo": "flash", "t": a, "dur": 0.2, "forca": 1.0} for a, _ in meio],
        "sfx": [{"t": a, "som": "clique", "g": -6, "pan": 0} for a, _ in meio],
        "legendas": {"modelo": "legenda", "y": 0.62, "palavras": pal, "y_trechos": [[a, b, 0.4] for a, b in meio[::2]],
                     "aperto_trechos": [[a, b, 2, 0] for a, b in meio[1::2]], "vozes": [[voz[0]["t0"], voz[0]["t1"]]]},
        "trilha": {"chave": None, "bpm": None, "emendas": [[0.0, 0.0, dur, 0.05]], "ganho_db": -14, "acorde_final": round(dur - 0.5, 3),
                   "cala": [[voz[1]["t0"], voz[1]["t1"]]]},
        "master": {},
    }


CONSERTOS = st.lists(st.tuples(st.sampled_from(sorted(OPS)), st.integers(0, 20), st.sampled_from([0.06, 0.13, 0.2, 0.4, 0.75, 1.3])),
                     min_size=1, max_size=5)


@settings(max_examples=500, derandomize=True, deadline=None, database=None, print_blob=False,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much])
@given(filmes(), CONSERTOS)
def test_nenhuma_sequencia_de_consertos_estraga_o_filme(edl, ops):
    assert validar.erros("edl", edl) == [] and _fora_do_filme(edl) == []
    assert rodar(edl, ops) is None


@pytest.mark.real
@pytest.mark.lento
@pytest.mark.skipif(not REAIS, reason="EDITOR_BANCADA_EDLS não aponta para uma pasta de EDLs")
def test_bancada_nos_edls_reais():
    """Os mesmos consertos e as mesmas regras em filmes de verdade: cada fala aparada nas duas pontas e sequências sorteadas
    (99 EDLs: uns 10 min)."""
    R, vistos, falhas, n = random.Random(71), set(), collections.defaultdict(list), 0
    for f in sorted(glob.glob(os.path.join(REAIS, "**", "*.json"), recursive=True)):
        with open(f, encoding="utf-8") as fh:
            e0 = json.load(fh)
        h = hashlib.md5(json.dumps(e0, sort_keys=True).encode()).hexdigest()
        if not isinstance(e0, dict) or not e0.get("voz") or not e0.get("planos") or h in vistos:
            continue
        vistos.add(h)
        seqs = [[(lado, i, 0.4)] for i in range(len(e0["voz"])) for lado in ("aparar_s0", "aparar_s1")]
        seqs += [[(R.choice(sorted(OPS)), R.randrange(100), R.uniform(0.05, 0.6)) for _ in range(R.randint(2, 5))] for _ in range(20)]
        for ops in seqs:
            n += 1
            r = rodar(copy.deepcopy(e0), ops)
            if r:
                falhas[r[0] + ": " + " ".join(r[3][0].split()[:3])].append((os.path.basename(f), ops, r[3]))
    print(f"\n{len(vistos)} EDLs, {n} sequências", {k: len(v) for k, v in falhas.items()})
    assert vistos and not falhas, {k: (len(v), v[0]) for k, v in falhas.items()}


# ------------------------------------------------------------------ os defeitos que a bancada achou, em um exemplo curto cada
def _filme(planos, voz, dur=8.0):
    return {"duracao": dur, "voz": voz, "planos": planos, "motion": [], "legendas": {"palavras": []}}


def test_plano_que_atravessa_de_uma_fala_para_a_outra_e_partido_no_aparo():
    """O plano mostra as duas falas do mesmo take. Tirar 0,4 s do começo da segunda deixava a boca dela 0,4 s atrás da voz."""
    p = {"id": "P0", "t0": 1.0, "t1": 6.0, "fonte": "C01", "s0": 9.0, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.4], [1, 1.1, 0.5, 0.4]],
         "seguir": "rosto", "trajeto": [[9.0, 0.5, 0.4], [14.0, 0.6, 0.4]], "flash": [[0.0, 0.12, 0.8]], "tremor": [[0.5, 0.2, 1.0]],
         "cena": {"fundo": {"fonte": "C02", "s0": 3.0, "vel": 1.0, "rampa": [[0, 3.0], [1, 8.0]]}}}
    e = _filme([p], [{"id": "U", "fonte": "C01", "s0": 9.0, "s1": 9.8, "t0": 1.0, "t1": 1.8},
                     {"id": "V", "fonte": "C01", "s0": 10.0, "s1": 14.0, "t0": 2.0, "t1": 6.0}])
    e["efeitos"] = [{"id": "E", "tipo": "texto_objeto", "de": 1.5, "ate": 5.0, "plano": "P0"}]
    assert CL.aparar_ponta(e, "V", "s0", 10.4) == 0.4
    a, b = e["planos"]
    assert (a["id"], a["t0"], a["t1"], a["s0"]) == ("P0", 1.0, 2.0, 9.0) and (b["t0"], b["t1"], b["s0"]) == (2.0, 5.6, 10.4)
    assert a["enquadre"][-1][1] < b["enquadre"][0][1] < b["enquadre"][-1][1] == 1.1          # o zoom segue de onde estava
    assert a["seguir"] == b["seguir"] == "rosto" and a["trajeto"] == b["trajeto"] == p["trajeto"]      # o trajeto é no relógio da fonte
    assert a["flash"] == [[0.0, 0.12, 0.8]] and b["flash"] == [] and a["tremor"] == [] and b["tremor"] == [[round(1.1 / 3.6, 4), 0.2, 1.0]]
    assert a["cena"]["fundo"]["s0"] == 3.0 and b["cena"]["fundo"]["s0"] == b["cena"]["fundo"]["rampa"][0][1] > a["cena"]["fundo"]["rampa"][-1][1]
    assert (e["efeitos"][0]["plano"], e["efeitos"][0]["de"], e["efeitos"][0]["ate"]) == (b["id"], 2.0, 4.6)


def test_plano_partido_no_aparo_e_depois_na_emenda_nao_repete_id():
    """Os dois consertos dão nome às partes: o segundo repetia o «P0p1» do primeiro, e o filme ficava com dois planos de mesmo id."""
    e = _filme([{"id": "P0", "t0": 0.0, "t1": 6.0, "fonte": "C01", "s0": 10.0}],
               [{"id": f"V{i}", "fonte": "C01", "s0": 10.0 + 2 * i, "s1": 12.0 + 2 * i, "t0": 2.0 * i, "t1": 2.0 * i + 2} for i in range(3)])
    CL.aparar_ponta(e, "V2", "s0", 14.4)
    assert [p["id"] for p in e["planos"]] == ["P0", "P0p1"]
    assert CL.partir_na_emenda(e, "P0")
    assert [(p["id"], p["t0"], p["s0"]) for p in e["planos"]] == [("P0p0", 0.0, 10.0), ("P0p2", 2.0, 12.0), ("P0p1", 4.0, 14.4)]


@pytest.mark.parametrize("t", [0.2, 1.0])
def test_plano_que_so_espera_a_fala_anda_inteiro_sem_corte(t):
    """A imagem entra `t` s antes da fala, calada. Partir ali criava um corte seco (na abertura do filme, um plano de 6 quadros)
    para salvar uma boca que não fala: basta o plano começar 0,4 s adiante na fonte."""
    e = _filme([{"id": "P0", "t0": 0.0, "t1": t + 6, "fonte": "C01", "s0": 10.0 - t, "vel": 1.0, "flash": [[0.0, 0.12, 0.8]]}],
               [{"id": "V", "fonte": "C01", "s0": 10.0, "s1": 16.0, "t0": t, "t1": t + 6}])
    CL.aparar_ponta(e, "V", "s0", 10.4)
    assert [(p["id"], p["t0"], p["t1"], p["s0"], p["flash"]) for p in e["planos"]] == [("P0", 0.0, t + 5.6, round(10.4 - t, 4), [[0.0, 0.12, 0.8]])]


def test_apoio_que_atravessa_o_aparo_continua_corrido():
    """Imagem de apoio não tem boca: partir ali seria um corte seco à toa no meio do take."""
    e = _filme([{"id": "P0", "t0": 1.0, "t1": 6.0, "fonte": "C02", "s0": 9.0}], [{"id": "V", "fonte": "C01", "s0": 10.0, "s1": 14.0, "t0": 2.0, "t1": 6.0}])
    CL.aparar_ponta(e, "V", "s0", 10.4)
    assert [(p["id"], p["t0"], p["t1"], p["s0"]) for p in e["planos"]] == [("P0", 1.0, 5.6, 9.0)]


def test_rampa_cortada_ao_meio_segue_nos_segundos_da_fonte():
    """A rampa é [u, segundo da fonte] (contrato e montagem). O corte lia como velocidade: [[0, 626], [1, 629]] virava 627x."""
    e = _filme([{"id": "P0", "t0": 1.0, "t1": 4.0, "fonte": "C02", "s0": 626.0, "vel": 1.0, "rampa": [[0, 626.0], [0.5, 628.0], [1, 629.0]]}],
               [{"id": "V", "fonte": "C01", "s0": 10.0, "s1": 14.0, "t0": 0.0, "t1": 4.0}])
    CL.aparar_ponta(e, "V", "s1", 13.0)
    p = e["planos"][0]
    assert (p["t0"], p["t1"], p["vel"], p["rampa"][0], p["rampa"][1]) == (1.0, 3.0, 1.0, [0.0, 626.0], [0.75, 628.0])
    assert 628.0 < p["rampa"][-1][1] < 629.0


def test_plano_longo_partido_no_estilo_cinetico_nao_repete_o_movimento():
    """A montagem corta o plano de 7 s em três. Cada parte levava a rampa inteira (o mesmo movimento passava três vezes), o fundo da
    cena voltava ao começo, o flash piscava em cada corte e o efeito ficava apontando para o plano que sumiu."""
    p = {"id": "P0", "t0": 0.0, "t1": 7.2, "fonte": "C02", "s0": 3.0, "vel": 1.0, "enquadre": ENQ, "flash": [[0.0, 0.12, 0.8]],
         "tremor": [[0.5, 0.2, 1.0]], "rampa": [[0, 3.0], [0.5, 9.0], [1, 10.0]],
         "cena": {"fundo": {"fonte": "C01", "s0": 40.0, "vel": 1.0, "enquadre": ENQ}}}
    e = _filme([p], [{"id": "V", "fonte": "C01", "s0": 10.0, "s1": 17.2, "t0": 0.0, "t1": 7.2, "vel": 1.0}], 7.2)
    e.update(legendas={"modelo": "legenda_cinetica", "palavras": []},
             efeitos=[{"id": "E", "tipo": "texto_objeto", "de": 2.6, "ate": 4.6, "plano": "P0", "texto": "x"}])
    vz = [{**v, "_s0": v["s0"], "_s1": v["s1"], "_nota": [], "_mexeu": set()} for v in e["voz"]]
    novo = C.aplicar(e, vz)[0]
    assert [q["id"] for q in novo["planos"]] == ["P0r0", "P0r1", "P0r2"] and _mudou_a_tela([p], novo["planos"]) == []
    assert [q["enquadre"][0][1] for q in novo["planos"]] == [1.0, 1.14, 1.0]        # o salto de escala do estilo continua
    assert (novo["efeitos"][0]["plano"], novo["efeitos"][0]["de"], novo["efeitos"][0]["ate"]) == ("P0r1", 2.6, 4.6)


@pytest.mark.parametrize("corte", [2.0, 2.0004, 2.0006])
def test_apoio_sobre_duas_falas_coladas_devolve_a_boca_das_duas(corte):
    """`consertar_cobertura` trocava só a primeira: a segunda, colada nela, ficava com a boca de outra câmera."""
    e = _filme([{"id": "P1", "fonte": "C02", "s0": 5.0, "vel": 1.0, "t0": 0.0, "t1": 4.0}],
               [{"id": "A", "fonte": "C01", "s0": 10.0, "s1": 10.0 + corte, "t0": 0.0, "t1": corte},
                {"id": "B", "fonte": "C01", "s0": 50.0, "s1": 54.0 - corte, "t0": corte, "t1": 4.0}], 4.0)
    CL.consertar_cobertura(e, ["P1"])
    assert len(e["planos"]) == 2 and all(x["sincronizado"] for x in CS.cruzamentos(e["planos"], e["voz"]))
    assert max(_buracos(e)) < 1e-3
