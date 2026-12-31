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


def test_o_conserto_automatico_continua_na_regra_de_hoje():
    """O conserto lê a marca do EDL anterior: sem ela o show voltava a ter música do banco e a praia voltava a repetir o píer."""
    from test_show_ao_vivo_3112 import SHOW_CAT, _cat, _resolver
    v1 = _resolver(_cat(SHOW_CAT))
    v2 = _resolver(_cat(SHOW_CAT), cena_hoje=resolvedor.cena_de_hoje(v1), musica_anterior=v1["trilha"])
    assert v1["trilha"]["show"] == v2["trilha"]["show"] and v2["trilha"]["chave"] == v1["trilha"]["chave"]
    sem_marca = _resolver(_cat(SHOW_CAT), cena_hoje=False, musica_anterior=v1["trilha"])       # EDL de show feito antes da marca
    assert sem_marca["trilha"].get("show")
    cat, an = _material()
    e = _filme(cat, an)
    assert resolvedor.cena_de_hoje(e) and e["origem"]["montagem_hoje"]
    assert not resolvedor.cena_de_hoje(_filme(cat, an, hoje=False))


def _musica_com_intro(intro_db, dur=60.0, ate=14.0):
    import numpy as np
    sr = 48000
    t = np.arange(int(dur * sr)) / sr
    x = 0.3 * np.sin(2 * np.pi * 220 * t).astype(np.float32)
    x[t < ate] *= 10 ** (intro_db / 20)
    return np.stack([x, x], 1)


def test_filme_sem_fala_nao_abre_mudo():
    from motor.etapas.montagem import trilha as TR
    n = TR.pular_intro_muda(_musica_com_intro(-35), [0.0, 2.0, 27.0, 0.05], 60.0)
    assert n[0] == 0.0 and (n[1] - 2.0) % 4.0 == 0 and 14.0 <= n[1] <= 18.0 and n[2] - n[1] == pytest.approx(25.0)      # compasso inteiro
    assert TR.pular_intro_muda(_musica_com_intro(-8), [0.0, 2.0, 27.0, 0.05], 60.0) is None                             # intro que se ouve fica
    assert TR.pular_intro_muda(_musica_com_intro(-35, dur=28.0), [0.0, 2.0, 27.0, 0.05], 60.0) is None                   # não há para onde andar


@pytest.mark.parametrize("extra,anda", [({}, True), ({"voz": [{"id": "v", "t0": 1.0, "t1": 2.0}]}, False)])
def test_a_intro_so_e_pulada_onde_nao_ha_voz(tmp_path, extra, anda):
    import soundfile as sf
    from motor.etapas.montagem import trilha as TR
    arq = tmp_path / "m.wav"
    sf.write(arq, _musica_com_intro(-35), 48000)
    edl = {"duracao": 20.0, "origem": {"cena_hoje": True, "montagem_hoje": True}, "blocos": [], "trilha": {"chave": "x", "bpm": 60.0, "emendas": [[0.0, 0.0, 20.0, 0.0]]}, **extra}
    x, rel = TR.montar_trilha(edl, arq)
    assert ("intro_pulada_s" in rel["auge"]) is anda
    assert bool(abs(x[:48000]).max() > 0.1) is anda


def test_sequencia_pedida_pelo_diretor_no_mesmo_clipe_fica():
    cat, an = _material(dur=14.0)
    c = cat["clipes"][0]
    c["momentos"] = [{"id": f"M01.{k + 1}", "t0": 0.2 + 4.4 * k, "t1": 4.4 + 4.4 * k, "tipo": "acao", "nota": 4, "desc": d, "emocao": "alegria·energia 3"}
                     for k, d in enumerate(("corre", "pula", "cai na água"))]
    e = _filme(cat, an, {"B2": ["M01.1", "M01.2", "M01.3"]})
    meios = [p["s0"] + (p["t1"] - p["t0"]) / 2 for p in e["planos"] if p["fonte"].startswith("C01") and p["bloco"] == "B2"]
    assert all(any(m["t0"] <= x <= m["t1"] for x in meios) for m in c["momentos"])


@pytest.mark.parametrize("texto,sem", [("não coloca a logo no final", True), ("tira o fecho", True), ("tira a logo do final", True), ("não quero encerramento", True),
                                       ("faz sem logo", True), ("coloca a logo no fim", False), ("vídeo de praia", False), ("não precisa correr, quero a logo", False)])
def test_jeitos_de_pedir_sem_logo(texto, sem):
    import types
    assert resolvedor.Resolvedor._dono_sem_fecho(types.SimpleNamespace(_pedido_fecho=texto)) is sem


def test_a_abertura_nao_para_num_plano_so():
    cat, an = _material(dur=14.0)
    e = _filme(cat, an)
    assert all(p["t1"] - p["t0"] <= 2.5 + 1e-6 for p in e["planos"] if p["t0"] < 6.0)
    assert any(p["t1"] - p["t0"] > 2.5 for p in _filme(cat, an, hoje=False)["planos"] if p["t0"] < 6.0)


def test_dois_planos_seguidos_do_mesmo_clipe_nunca_voltam_no_tempo():
    for n in (2, 3, 5, 9):
        cat, an = _material(n=max(n, 4), dur=14.0)
        ps = sorted(_filme(cat, an)["planos"], key=lambda p: p["t0"])
        pares = [(a, b) for a, b in zip(ps, ps[1:]) if a["fonte"] == b["fonte"] and abs((a["t1"] - a["t0"]) - (b["t1"] - b["t0"])) < 1e-3]
        assert all(b["s0"] >= a["s0"] for a, b in pares[:1])


def _checa_arroba(e):
    from motor.memoria import loja
    c = {"id": "c_arroba_fecho", "executor": "edl", "tipo": "fecho_contem", "params": {"texto": "@creat.mtt"}, "gravidade": "bloqueia"}
    return loja.avaliar(c, e)["ok"]


@pytest.mark.parametrize("tipo", ["texto", "logo"])
@pytest.mark.parametrize("texto,tem", [("", True), ("faz sem o @ no fim", False)])
def test_a_direcao_que_esquece_o_arroba_nao_perde_a_montagem(tipo, texto, tem):
    cat, an = _material()
    d = copy.deepcopy(DIRECAO)
    d.update(duracao_alvo=16, linguagem="bastidor_vivo", trilha={"id": "t", "clima": "lofi", "curva": [2, 5, 4], "drop_em": "B2"})
    d["fecho"] = {"cta": "SINTA A VIBE", "apoio": "NA SUA FESTA", "arroba": None, "logo_cliente": None, "tipo": tipo}
    e = resolvedor.resolver(d, cat, an, Loja().modelo("evento-reel"), [{"id": "t", "bpm": 120.0, "fase": 0.0, "dur": 60.0, "chave": "biblioteca/trilhas/x.wav"}],
                            cena_hoje=True, contrato_linguagem=True, pedido={"texto": texto})
    f = [m for m in e["motion"] if m.get("id") == "fecho"]
    assert len(f) == 1 and ("@creat.mtt" in str(f[0]["props"])) is tem
    assert _checa_arroba(e) is tem


@pytest.mark.parametrize("texto,sem", [("sem o nosso @", True), ("não precisa do @", True), ("não quero que apareça o @", True), ("apaga o @", True),
                                       ("tira o nosso arroba", True), ("vídeo de praia", False), ("coloca o @ no fim", False)])
def test_o_pedido_de_tirar_o_arroba_e_lido_igual_a_conferencia(texto, sem):
    import types
    assert resolvedor.Resolvedor._dono_sem_arroba(types.SimpleNamespace(_pedido_fecho=texto)) is sem
