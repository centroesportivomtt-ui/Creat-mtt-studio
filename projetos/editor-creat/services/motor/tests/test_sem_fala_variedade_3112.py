"""31/12/2026 (prova da praia, 15 clipes sem fala): o mesmo píer saiu em 5 dos 16 planos com clipes bons parados, o filme abriu 3 s num deck
vazio, e a primeira montagem se perdeu porque a direção fechou «nenhum» (o convite na fala) num filme sem fala."""
from __future__ import annotations

import copy
from collections import Counter

import pytest

from motor.etapas import resolvedor
from motor.memoria.loja import Loja
from test_sem_fala import DIRECAO, _analise


def _material(n=9, dur=8.0, outra_cena=0):
    clipes, an = [], []
    for k in range(1, n + 1):
        cid = f"C{k:02d}"
        a = _analise("C02", f"/x/{cid}.mp4", dur)
        a["arquivo"].update(id=f"a_{cid}", gravado_em=f"2026-07-{29 if k <= outra_cena else 30}T16:{k:02d}:00-03:00")
        an.append(a)
        vazio = k == n                                          # o último: lugar vazio, firme, com a melhor imagem
        clipes.append({"id": cid, "arquivo": f"a_{cid}", "nome": f"{cid}.mp4", "dur": dur, "ambientes": ["neutro"], "falas": [],
                       "movimento": {"nota": 1.0 if vazio else 0.7, "borrado_pct": 0.0, "nitidez_rel": 1.0},
                       "momentos": [{"id": f"M{k:02d}.1", "t0": 0.2, "t1": dur - 0.2, "tipo": "paisagem", "nota": 4,
                                     "desc": "deck vazio" if vazio else "mulher caminha", "emocao": f"neutro·energia {1 if vazio else 2}"}]})
    clipes[3]["momentos"][0].update(nota=5, emocao="AUGE: surpresa·energia 4", desc="ela vira e sorri para a câmera")
    return {"versao": "1", "projeto": "p_v", "orcamento": {"tokens_estimados": 1, "limite": 15000}, "clipes": clipes}, an


def _filme(cat, an, cob=None, hoje=True, **d):
    dr = copy.deepcopy(DIRECAO)
    dr.update(duracao_alvo=16, trilha={"id": "t", "clima": "lofi", "curva": [2, 5, 4], "drop_em": "B2"}, **d)
    for b in dr["blocos"]:
        b["cobertura"] = [{"m": m} for m in (cob or {}).get(b["id"], [])]
    return resolvedor.resolver(dr, cat, an, Loja().modelo("evento-reel"), [{"id": "t", "bpm": 120.0, "fase": 0.0, "dur": 60.0, "chave": "biblioteca/trilhas/x.wav"}],
                               cena_hoje=hoje, pedido={"texto": ""})


def _clipes(e):
    return [p["fonte"][:3] for p in sorted(e["planos"], key=lambda p: p["t0"])]


def test_clipe_bom_parado_entra_antes_de_o_mesmo_lugar_voltar():
    cat, an = _material()
    e = _filme(cat, an, {"B1": ["M09.1"], "B2": ["M09.1"], "B3": ["M09.1"]})        # a direção só pediu o deck
    c = _clipes(e)
    assert Counter(c).most_common(1)[0][1] <= 2 and len(set(c)) >= 8
    antes = _clipes(_filme(cat, an, {"B1": ["M09.1"], "B2": ["M09.1"], "B3": ["M09.1"]}, hoje=False))
    assert Counter(antes).most_common(1)[0][1] > 2                                  # o filme de antes re-resolve como foi entregue


def test_nenhum_trecho_se_repete_depois_das_trocas():
    cat, an = _material()
    e = _filme(cat, an, {"B2": ["M02.1", "M03.1"]})
    usos = sorted((p["fonte"], p["s0"], p["s0"] + p["t1"] - p["t0"]) for p in e["planos"])
    assert all(a[0] != b[0] or a[2] <= b[1] + 1e-3 for a, b in zip(usos, usos[1:]))
    assert all(0 <= p["s0"] and p["s0"] + p["t1"] - p["t0"] <= 8.0 for p in e["planos"])


def test_abre_no_momento_mais_forte_e_nao_no_lugar_vazio():
    cat, an = _material(dur=14.0)
    assert _clipes(_filme(cat, an))[0] == "C04"
    cat, an = _material()                                       # aqui o mais forte só cabe na virada: abre com outro momento com gente
    c = _clipes(_filme(cat, an))
    assert "C04" in c and c[0] != "C09"


def test_a_abertura_que_a_direcao_pediu_e_respeitada():
    cat, an = _material()
    assert _clipes(_filme(cat, an, {"B1": ["M06.1"]}))[0] == "C06"


def test_a_troca_fica_na_mesma_cena():
    """Praia no dia 30 e rua no dia 29: um plano da rua não entra no meio da praia só para variar."""
    cat, an = _material(outra_cena=3)
    c = _clipes(_filme(cat, an, {"B1": ["M06.1"], "B2": ["M05.1", "M06.1", "M07.1"], "B3": ["M08.1"]}))
    assert not {"C01", "C02", "C03"} & set(c)


@pytest.mark.parametrize("texto,tem", [("", True), ("faz sem logo no fim", False)])
def test_filme_sem_fala_nao_fecha_sem_ninguem_fazer_o_convite(texto, tem):
    cat, an = _material()
    d = copy.deepcopy(DIRECAO)
    d.update(duracao_alvo=16, linguagem="bastidor_vivo", trilha={"id": "t", "clima": "lofi", "curva": [2, 5, 4], "drop_em": "B2"})
    d["fecho"] = {**d["fecho"], "tipo": "nenhum"}
    e = resolvedor.resolver(d, cat, an, Loja().modelo("evento-reel"), [{"id": "t", "bpm": 120.0, "fase": 0.0, "dur": 60.0, "chave": "biblioteca/trilhas/x.wav"}],
                            cena_hoje=True, contrato_linguagem=True, pedido={"texto": texto})
    assert any(str(m["modelo"]).startswith("fecho") for m in e["motion"]) is tem
