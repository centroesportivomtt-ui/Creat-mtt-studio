"""23/12 (noite), a prova dos nove da frente de imagem: a voz não espera por uma entrada que não aparece, o trecho repetido é medido com a faixa que vai
ao ar, o bloco sem fala encurta em vez de repetir, a boca é decidida pela medida (não pelo verbo), e ninguém calado cobre a própria voz.
Material inventado; nenhum teste faz rede."""
from __future__ import annotations

import collections
import copy
import random
import types

import numpy as np
import pytest
from test_abertura_piada_2312 import FALAS, F, _clipe, _serie, resolver  # noqa: F401
from test_imagem_certa_2312 import _blocos, _coberturas, _Conf, _filme, _outro, _p

from motor.apoio_externo import prateleira
from motor.etapas import cobertura_livre as COBL
from motor.etapas import conserto_local as CL
from motor.etapas.qa import cobertura_sintonia as CS

FIRME = {"a001": _serie(30), "a002": _serie(9)}


def _abre(edl):
    return (edl["origem"].get("abertura") or {}).get("como")


def _portao(edl, *analises):
    an = {}
    for k, a in enumerate(analises):
        an[f"C0{k + 1}"] = an[a["arquivo"]["id"]] = a
    return CS.checar_antes_do_render(_Conf(edl), an)


def _montagem(n, dur, **k):
    """Um bloco de `n` imagens do mesmo momento, sem ninguém falando."""
    return {"id": "BM", "funcao": "prova", "intensidade": 4, "falas": [], "texto_tela": [], "chips": [], "saida": "corte_batida",
            "cobertura": [{"m": "M02.1", "sobre": None, "dur": dur, "efeito": "nenhum", **k} for _ in range(n)]}


# ================================================================ 1. a entrada em cena
def test_a_voz_nao_espera_por_uma_entrada_que_nao_aparece(resolver):  # noqa: F811
    """A imagem cai na primeira palavra: a entrada some, e o filme abria mudo, com outra coisa na tela."""
    clipe, broll = _clipe("a001", FALAS, 0.12, vazio_ate=1.5), _outro(falando=False)
    assert _abre(resolver([clipe, broll], piada=False, mov=FIRME)) == "entrou"
    edl = resolver([clipe, broll], blocos=_blocos(B1=[{"m": "M02.1", "na_palavra": "hoje eu trouxe"}]), piada=False, mov=FIRME)
    assert _abre(edl) != "entrou" and edl["voz"][0]["t0"] == pytest.approx(0.2) and edl["planos"][0]["fonte"] == "C02"
    n = collections.Counter(edl["origem"]["avisos"])
    assert max(n.values()) == 1                                                          # a passada desfeita não deixa rastro
    # a imagem que vem depois não tira a entrada
    edl = resolver([clipe, broll], blocos=_blocos(B1=[{"m": "M02.1", "na_palavra": "vocês"}]), piada=False, mov=FIRME)
    assert _abre(edl) == "entrou" and edl["planos"][0]["fonte"] == "C01" and _coberturas(edl)


@pytest.mark.parametrize("ruim", ["chicote", "mao_na_lente", "sem_medida"])
def test_quem_liga_a_camera_nao_entra_em_cena(resolver, ruim):  # noqa: F811
    clipe, serie = _clipe("a001", FALAS, 0.2, vazio_ate=1.5), _serie(30, [(0.0, 1.5)] if ruim == "chicote" else [])
    if ruim == "mao_na_lente":                                                            # parada, sem nitidez nenhuma
        serie["nitidez"][:3] = [0.05] * 3
    edl = resolver([clipe], piada=False, mov=None if ruim == "sem_medida" else {"a001": serie})
    assert _abre(edl) != "entrou" and edl["voz"][0]["t0"] == pytest.approx(0.2)


def test_quem_se_afasta_da_lente_acabou_de_ligar_a_camera(resolver):  # noqa: F811
    clipe = _clipe("a001", FALAS, 0.12, vazio_ate=1.0)
    clipe["sinais"]["rostos"][0]["caixas"] = [[0.3, 0.2, 0.4, 0.35]]
    assert _abre(resolver([clipe], piada=False, mov=FIRME)) != "entrou"
    ajeita = _clipe("a001", FALAS, 0.12, vazio_ate=1.5, cena={"t0": 0.0, "t1": 3.0, "tipo": "outro", "desc": "homem ajusta o celular e aparece no balcão", "nota": 2})
    assert _abre(resolver([ajeita], piada=False, mov=FIRME)) != "entrou"


# ================================================================ 2. o trecho repetido, com a faixa que vai ao ar
def test_a_imagem_esticada_ate_o_corte_nao_repete(resolver):  # noqa: F811
    """Duas frases com o mesmo momento: a sobra até o corte seguinte trazia de volta 0,4 s do que a outra mostra, e o portão segurava o filme novo."""
    ans = [_clipe("a001", FALAS, 0.2), _outro(falando=False, desc="roupa na arara")]
    for dur in (2.0, 2.5, 3.0):
        edl = resolver(copy.deepcopy(ans), blocos=_blocos(B1=[{"m": "M02.1", "dur": dur}], B2=[{"m": "M02.1", "dur": dur}]), piada=False)
        assert len(_coberturas(edl)) == 2 and CS.repetidos(edl) == [] and _portao(edl, *ans)["ok"], dur


def test_filmes_sorteados_saem_sem_repetir_e_com_a_voz_no_lugar(resolver):  # noqa: F811
    """Fala contínua, rostos que somem, coberturas de todo tipo: nenhum filme novo sai com o que a própria conferência reprova."""
    rnd = random.Random(12)
    for n in range(90):
        t, falas = rnd.choice([0.3, 1.0, 2.0]), []
        for _ in range(4):
            q = rnd.randint(4, 11)
            falas.append((round(t, 2), " ".join(rnd.choice(["casa", "peca", "corte", "roupa", "festa"]) for _ in range(q))))
            t += q * 0.4 + rnd.choice([0.65, 0.8, 1.2, 2.5])
        a = _clipe("a001", falas, rnd.choice([0.1, 0.2, 0.3]), vazio_ate=rnd.choice([0, 0, 1.5]), dur=max(30.0, t + 3),
                   cena={"t0": rnd.choice([0.0, 3.0, 8.0]), "t1": rnd.choice([14.0, 20.0, 28.0]), "tipo": rnd.choice(["produto", "fala_dono"]), "desc": "peça na bancada", "nota": 4})
        b = _outro(falando=rnd.random() < 0.6, t1=rnd.choice([3.0, 5.0, 8.5]))
        for x, teto in ((a, 20), (b, 5)):
            ini = rnd.uniform(0.5, teto)
            x["sinais"]["rostos"] = [r for r in x["sinais"]["rostos"] if not ini < r["t"] < ini + 3]
        cob = {f"B{i}": [{"m": rnd.choice(["M02.1", "M02.1", "M01.1"]), "dur": rnd.choice([1.0, 1.6, 2.5, 4.0]), "efeito": rnd.choice(["nenhum", "nenhum", "punch", "lento"])}
                         for _ in range(rnd.choice([1, 1, 2]))] for i in range(1, 5) if rnd.random() < 0.6}
        blocos = _blocos(**cob)
        if rnd.random() < 0.3:
            blocos.insert(rnd.randint(1, 4), _montagem(rnd.randint(1, 3), rnd.choice([1.0, 2.0, 3.0])))
        borra = [(x := rnd.uniform(0, 5), x + 1.0)] if rnd.random() < 0.5 else []
        edl = resolver([a, b], blocos=blocos, piada=False, duracao_alvo=30, mov={"a001": _serie(40, borra), "a002": _serie(9, borra)})
        ps = edl["planos"]
        assert ps[0]["t0"] == 0 and all(abs(p["t1"] - q["t0"]) < 0.01 for p, q in zip(ps, ps[1:])), n
        assert [r for r in CS.repetidos(edl) if not r.get("sem_voz")] == [], n
        assert _portao(edl, a, b)["ok"], n
        assert edl["voz"][0]["t0"] == pytest.approx(0.2) or _abre(edl) == "entrou", n
        # nenhuma boca por cima da voz de outra fala
        em_sinc = {x["plano"] for x in CS.cruzamentos(ps, edl["voz"]) if x["sincronizado"]}
        for i, trechos in CS.coberturas(ps, edl["voz"]).items():
            p = next(p for p in ps if p["id"] == i)
            if i not in em_sinc:
                assert sum(COBL.comum(CS._src(p, x), CS._src(p, y), COBL.boca(a if p["fonte"] == "C01" else b)) for x, y in trechos) <= 0.3, (n, i)


# ================================================================ 3. o bloco sem fala
def test_bloco_sem_fala_encurta_em_vez_de_repetir(resolver):  # noqa: F811
    fala, broll = _clipe("a001", FALAS, 0.2), _outro(falando=False)
    blocos = [_blocos()[0], _montagem(4, 3.0), *_blocos()[1:]]
    antes, hoje = (resolver([fala, broll], blocos=copy.deepcopy(blocos), piada=False, duracao_alvo=26, hoje=h) for h in (False, True))
    assert len(_coberturas(antes)) == 4 and len(_coberturas(hoje)) == 3 and hoje["duracao"] < antes["duracao"] - 3
    assert CS.repetidos(hoje) == [] and _portao(hoje, fala, broll)["ok"]
    assert any("ela sai e o filme encurta" in a for a in hoje["origem"]["avisos"])
    # sem nada para mostrar além dela, a imagem fica: o bloco não some
    curto = resolver([fala, _outro(falando=False, t1=1.6)], blocos=[_blocos()[0], _montagem(2, 2.5), *_blocos()[1:]], piada=False)
    assert len(_coberturas(curto)) == 1


def test_repeticao_sem_fala_por_baixo_avisa_e_nao_prende_o_filme():
    edl = _filme(_p("A", 0, 2, 10.0), _p("B", 2, 4, 13.0), _p("C", 4, 6, 1.0, "C02"), _p("D", 6, 8, 1.5, "C02"))
    assert CS.repetidos(edl) == [{"id": "D", "de": "C", "s": 1.5, "sem_voz": True}]
    r = _portao(edl)
    assert r["ok"] and "AVISO: trecho repetido" in r["detalhe"] and r["valor"]["repetidos_sem_fala"]
    # um dos dois tem quem fale por baixo: é ele que sai, mesmo vindo antes
    edl = _filme(_p("A", 0, 2, 1.0, "C02"), _p("B", 2, 4, 13.0), _p("C", 4, 6, 1.5, "C02"))
    assert [x["id"] for x in CS.repetidos(edl)] == ["A"] and not _portao(edl)["ok"]


# ================================================================ 4. a boca pela medida
@pytest.mark.parametrize("tipo, desc, entra", [
    ("produto", "vendedora mostra o vestido azul da coleção", False),
    ("broll", "banda se apresenta no palco com o público cantando", True), ("broll", "banda toca no palco com o público cantando", True),
    ("torcida", "gente comemora", True), ("broll", "apresentador fala no palco para a câmera", False),
    ("broll", "apresentadora no palco mostra o prêmio", False), ("produto", "atendente mostra a peça ao público da loja", False)])
def test_rosto_grande_com_fala_em_cima_e_boca_com_qualquer_verbo(resolver, tipo, desc, entra):  # noqa: F811
    ans = [_clipe("a001", FALAS, 0.2), _outro(tipo=tipo, desc=desc)]
    edl = resolver(ans, blocos=_blocos(B2=[{"m": "M02.1"}]), piada=False)
    assert bool(_coberturas(edl)) == entra and entra != any("cobertura M02.1" in a for a in edl["origem"]["avisos"])


@pytest.mark.parametrize("desc", ["placa indica o preço na vitrine e clientes passam", "cliente paga a conta no balcão"])
def test_palavra_comum_nao_tira_a_imagem_sem_rosto_falando(resolver, desc):  # noqa: F811
    broll = _outro(tipo="broll", desc=desc)
    for r in broll["sinais"]["rostos"]:                                                   # gente ao fundo: ninguém fala para a câmera
        r["caixas"] = [[0.1, 0.4, 0.04, 0.04], [0.5, 0.4, 0.05, 0.05]]
    assert _coberturas(resolver([_clipe("a001", FALAS, 0.2), broll], blocos=_blocos(B2=[{"m": "M02.1"}]), piada=False))


def test_o_portao_avisa_da_boca_de_quem_nao_da_voz_ao_filme():
    a = _outro(desc="vendedora mostra o vestido azul")
    edl = _filme(_p("A", 0.0, 2.0, 2.0, "C02"), _p("B", 2.0, 4.0, 13.0))
    r = _portao(edl, _clipe("a001", FALAS, 0.2), a)
    assert r["ok"] and r["valor"]["boca_sem_som"] == {"A": 2.0} and "AVISO: alguém de frente" in r["detalhe"]
    a["visao"]["momentos"][0]["desc"] = "banda no palco"
    assert "boca_sem_som" not in _portao(edl, _clipe("a001", FALAS, 0.2), a)["valor"]
    assert "boca_sem_som" not in _portao({**edl, "origem": {}}, _clipe("a001", FALAS, 0.2), _outro())["valor"]


# ================================================================ 5. ninguém calado por cima da própria voz
def test_o_zoom_de_impacto_em_quem_fala_e_o_proprio_take_em_sincronia(resolver):  # noqa: F811
    fala = _clipe("a001", FALAS, 0.2, cena={"t0": 7.5, "t1": 12.5, "tipo": "fala_camera", "desc": "dono fala para a câmera", "nota": 5})
    edl = resolver([fala], blocos=_blocos(B2=[{"m": "M01.1", "efeito": "punch", "na_palavra": "molho"}]), piada=False)
    assert CS.coberturas(edl["planos"], edl["voz"]) == {} and _portao(edl, fala)["ok"]
    p = next(p for p in edl["planos"] if p["bloco"] == "B2" and p["enquadre"][-1][1] > 1.12)       # o zoom ficou, sobre a boca certa
    v = next(v for v in edl["voz"] if v["bloco"] == "B2")
    assert p["s0"] - p["t0"] == pytest.approx(v["s0"] - v["t0"], abs=0.02)


def test_o_rosto_calado_de_quem_fala_no_filme_nao_cobre_a_voz(resolver):  # noqa: F811
    outro = _clipe("a002", [(6.0, "eu sou o outro da loja")], 0.25, dur=12.0, cena={"t0": 0.0, "t1": 5.0, "tipo": "broll", "desc": "homem parado olha para a câmera", "nota": 4})
    blocos = _blocos(B2=[{"m": "M02.1"}])
    blocos[3]["falas"] = [{"id": "F02.1", **F}]
    ligar = lambda o: resolver([_clipe("a001", FALAS, 0.2), o], blocos=copy.deepcopy(blocos), piada=False)      # noqa: E731
    assert not [p for p in _coberturas(ligar(outro)) if p["bloco"] == "B2"]
    longe = _clipe("a002", [(6.0, "eu sou o outro da loja")], 0.08, dur=12.0, cena={"t0": 0.0, "t1": 5.0, "tipo": "broll", "desc": "homem corta a peça no balcão", "nota": 4})
    assert [p for p in _coberturas(ligar(longe)) if p["bloco"] == "B2"]                    # trabalhando, de corpo inteiro: é imagem, não retrato


def test_o_conserto_nao_troca_a_boca_pelo_rosto_calado_da_mesma_pessoa(monkeypatch):
    from motor.etapas.montagem import cortes
    from motor.etapas.qa import voz_externa as VE
    monkeypatch.setattr(VE, "_piso_fonte", lambda c, f: -60.0)
    monkeypatch.setattr(cortes, "palavras", lambda f, i: [])
    retrato = {"sinais": {"rostos": [{"t": k * 0.5, "caixas": [[0.3, 0.3, 0.4, 0.3]]} for k in range(60)]}}
    monkeypatch.setattr(CS, "analise_da_fonte", lambda f, fid, _c=None: retrato)
    ouvido = types.SimpleNamespace(fontes=object(), audio_fonte=lambda f, sr: (np.zeros(sr * 30, dtype=np.float32), 0.0))
    for hoje in (False, True):
        edl = _filme(_p("A", 0, 2, 20.0), _p("B", 2, 4, 13.0), hoje=hoje)
        r = CL.apoio_sem_fala(edl, "A", ouvido)
        assert bool(r[0]) != hoje, r


# ================================================================ 6. a imagem tirada não pisca
def test_a_imagem_que_sai_leva_junto_a_sobra_ate_o_corte():
    kf = {"enquadre": [[0, 1, .5, .5], [1, 1, .5, .5]]}
    voz = [{"id": "V1", "fonte": "C01", "s0": 10.0, "s1": 12.0, "t0": 0.0, "t1": 2.0, "vel": 1.0}, {"id": "V2", "fonte": "C01", "s0": 13.0, "s1": 14.4, "t0": 2.5, "t1": 3.9, "vel": 1.0}]
    monta = lambda hoje: _filme(_p("A", 0.0, 2.5, 1.0, "C02", **kf), _p("B", 2.5, 4.5, 1.6, "C02", **kf), _p("C", 4.5, 6.0, 20.0, **kf), voz=voz, hoje=hoje)      # noqa: E731
    edl = monta(True)
    CL.tirar_plano(edl, "B")
    assert [(p["fonte"], p["t0"], p["t1"]) for p in edl["planos"]] == [("C02", 0.0, 2.5), ("C01", 2.5, 4.5), ("C01", 4.5, 6.0)]
    antes = monta(False)
    CL.tirar_plano(antes, "B")
    assert [p["fonte"] for p in antes["planos"]] == ["C02", "C01", "C02", "C01"]           # o filme de antes conserta igual


# ================================================================ 7. a prateleira
def test_a_ficha_que_perdeu_um_conceito_segue_valendo_no_filme_entregue():
    m = next(m for m in prateleira.catalogo()["itens"].values() if m.get("era"))
    nome = prateleira.catalogo()["conceitos"][m["era"][0]]["nome"]
    for x in ({"busca": nome}, {"busca": nome, "palavra": nome}):
        assert prateleira.responde(m["id"], x) == "" and prateleira.responde(m["id"], x, hoje=True)
