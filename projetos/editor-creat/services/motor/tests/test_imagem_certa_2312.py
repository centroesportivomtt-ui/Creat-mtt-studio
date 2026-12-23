"""23/12 (noite): a cobertura muda nunca mostra boca dizendo outra coisa, nenhum trecho da gravação aparece duas vezes, a imagem não começa borrada, a
câmera não dá tranco e o filme abre com a entrada em cena. E a conferência segura a boca trocada e o trecho repetido, venham de onde vierem.
Material inventado; nenhum teste faz rede."""
from __future__ import annotations

import copy
import types

import numpy as np
import pytest
from b_sintetico import analise
from test_abertura_piada_2312 import FALAS, F, _clipe, _serie, resolver  # noqa: F401
from test_ritmo_som_2312 import _edl, _r

from motor.apoio_externo import completar as AC
from motor.etapas import cobertura_livre as COBL
from motor.etapas import conserto_local as CL
from motor.etapas import entrada_em_cena as ENTRA
from motor.etapas import produto_falado as PF
from motor.etapas import resolvedor as R
from motor.etapas.qa import cobertura_sintonia as CS


def _blocos(**cob):
    """Um bloco por fala; `B1=[...]` põe coberturas no bloco."""
    return [{"id": f"B{i}", "funcao": "contexto", "intensidade": 3, "falas": [{"id": f"F01.{i}", **F}], "texto_tela": [], "chips": [], "saida": "corte_batida",
             "cobertura": [{"sobre": f"F01.{i}", "dur": 1.6, "efeito": "nenhum", **c} for c in cob.get(f"B{i}", [])]} for i in range(1, 5)]


def _outro(falando=True, rosto_ate=9.0, **momento):
    """A gravação de outra pessoa do filme: segura o produto e fala sem parar."""
    a = _clipe("a002", [(0.5, " ".join(["olha"] * 24))] if falando else [], 0.2, dur=9.0, cena={"t0": 0.0, "t1": 8.5, "tipo": "produto", "desc": "pessoa mostra a peça grande", "nota": 4, **momento})
    a["sinais"]["rostos"] = [r for r in a["sinais"]["rostos"] if r["t"] <= rosto_ate]
    return a


def _coberturas(edl):
    return [p for p in edl["planos"] if p["fonte"] != "C01"]


def _faixas(edl):
    return [(p["fonte"], p["s0"], p["s0"] + (p["t1"] - p["t0"]) * p["vel"]) for p in edl["planos"]]


def _comum(edl):
    fs = _faixas(edl)
    return max([min(b, y) - max(a, x) for i, (f, a, b) in enumerate(fs) for g, x, y in fs[i + 1:] if f == g] or [0.0])


# ================================================================ 1. a boca e o trecho repetido, na escolha
def test_cobertura_nunca_mostra_a_boca_dizendo_outra_coisa(resolver):  # noqa: F811
    fala, blocos = _clipe("a001", FALAS, 0.2), _blocos(B2=[{"m": "M02.1"}])
    ligar = {"piada": False}
    edl = resolver([fala, _outro(desc="pessoa fala da peça grande")], blocos=copy.deepcopy(blocos), **ligar)
    assert _coberturas(edl) == [] and any("cobertura M02.1" in a and "fica quem fala" in a for a in edl["origem"]["avisos"])
    assert _coberturas(resolver([fala, _outro(desc="pessoa fala da peça grande")], blocos=copy.deepcopy(blocos), hoje=False, **ligar))      # o de antes sai igual
    # a pessoa sai do quadro aos 4 s e fica a peça: a cobertura usa só esse pedaço
    [p] = _coberturas(resolver([fala, _outro(rosto_ate=4.0, desc="pessoa fala da peça grande")], blocos=copy.deepcopy(blocos), **ligar))
    assert p["s0"] >= 4.5 and p["s0"] + p["t1"] - p["t0"] <= 8.5 + 0.01
    # menos pedaço livre que o pedido: a imagem sai antes, em vez de trazer a boca
    [p] = _coberturas(resolver([fala, _outro(rosto_ate=6.5, desc="pessoa fala da peça grande")], blocos=copy.deepcopy(blocos), **ligar))
    assert p["s0"] >= 7.0 - 1e-6 and 1.0 <= p["t1"] - p["t0"] <= 1.51


def test_a_voz_de_quem_nao_esta_no_filme_nao_tira_a_imagem(resolver):  # noqa: F811
    """O atleta comemorando com o locutor ao fundo: rosto e fala juntos, mas a boca não é a da voz."""
    atleta = _outro(tipo="torcida", desc="torcida vibra com a medalha")
    assert len(_coberturas(resolver([_clipe("a001", FALAS, 0.2), atleta], blocos=_blocos(B2=[{"m": "M02.1"}]), piada=False))) == 1


def test_a_voz_de_tras_da_camera_nao_e_boca_de_ninguem():
    a = _outro()
    assert COBL.boca(a) and COBL.boca({**a, "transcricao": {**a["transcricao"], "ouvido": {"fora": [[0.0, 9.0]]}}}) == []


def test_nenhum_trecho_da_gravacao_aparece_duas_vezes(resolver):  # noqa: F811
    fala, broll = _clipe("a001", FALAS, 0.2), _outro(falando=False)
    blocos = _blocos(B2=[{"m": "M02.1"}], B3=[{"m": "M02.1"}])
    antes, hoje = (resolver([fala, broll], blocos=copy.deepcopy(blocos), piada=False, hoje=h) for h in (False, True))
    assert _comum(antes) > 1.0 and len(_coberturas(hoje)) == 2 and _comum(hoje) < 0.01


def test_o_take_da_fala_que_ja_mostra_a_coisa_fica(resolver):  # noqa: F811
    """A câmera já desceu para a peça no meio da fala: cobrir com outro pedaço do mesmo momento tirava a imagem certa e voltava no tempo."""
    fala = _clipe("a001", FALAS, 0.2, cena={"t0": 2.9, "t1": 7.5, "tipo": "produto", "desc": "peça na bancada", "nota": 5})
    fala["sinais"]["rostos"] = [r for r in fala["sinais"]["rostos"] if not 2.5 < r["t"] < 7.8]
    edl = resolver([fala], blocos=_blocos(B1=[{"m": "M01.1", "na_palavra": "o assado"}]), piada=False)
    assert any("já mostra isso, em sincronia" in a for a in edl["origem"]["avisos"]) and _comum(edl) < 0.01


def test_cobertura_nao_comeca_com_a_camera_virando(resolver):  # noqa: F811
    fala, blocos = _clipe("a001", FALAS, 0.2), _blocos(B2=[{"m": "M02.1"}])
    broll = lambda ate: _outro(falando=False, t1=ate)      # noqa: E731
    mov = {"a001": _serie(30), "a002": _serie(9, [(0.0, 3.0)])}
    [p] = _coberturas(resolver([fala, broll(6.0)], blocos=copy.deepcopy(blocos), piada=False, mov=mov))
    assert p["s0"] >= 3.0
    edl = resolver([fala, broll(2.5)], blocos=copy.deepcopy(blocos), piada=False, mov=mov)      # só há o borrão: a cobertura sai
    assert _coberturas(edl) == [] and any("a câmera virando" in a for a in edl["origem"]["avisos"])


def test_a_cobertura_acaba_onde_comeca_a_frase_seguinte():
    pal = [[0.0, 0.4, "de"], [0.4, 0.9, "picanha"], [0.9, 1.6, "maturada"], [1.7, 1.8, "e"], [1.8, 2.0, "pra"], [2.0, 2.4, "você"]]
    r = types.SimpleNamespace(_palavras_filme=lambda L: pal, voc=[])
    L = {"voz": [{"t0": 0.0, "t1": 1.65}, {"t0": 1.68, "t1": 2.5}]}
    fim = lambda na, t1=2.3: COBL.fim_da_frase(r, {"na_palavra": na}, 0.3, t1, L)      # noqa: E731
    assert fim("picanha maturada") == 1.68 and fim(None) == 2.3 and fim("picanha maturada", 1.6) == 1.6
    assert fim("pra você") == 2.3                                                       # a palavra dela é da frase seguinte
    pal[3][2] = "nobre"                                                                # a voz emenda o nome: não é outra frase
    assert fim("picanha maturada") == 2.3


# ================================================================ 2. a conferência segura, venha de onde vier
VOZ = [{"id": "V1", "fonte": "C01", "s0": 10.0, "s1": 12.0, "t0": 0.0, "t1": 2.0, "vel": 1.0}, {"id": "V2", "fonte": "C01", "s0": 13.0, "s1": 15.0, "t0": 2.0, "t1": 4.0, "vel": 1.0}]


def _p(pid, t0, t1, s0, fonte="C01", **k):
    return {"id": pid, "t0": t0, "t1": t1, "s0": s0, "fonte": fonte, "vel": 1.0, **k}


def _filme(*planos, hoje=True, voz=VOZ, **k):
    return {"planos": list(planos), "voz": copy.deepcopy(voz), "origem": {"montagem_hoje": True} if hoje else {}, **k}


def test_trecho_repetido_e_achado_e_o_da_fala_fica():
    rep = lambda *p, **k: [(r["id"], r["de"]) for r in CS.repetidos(_filme(*p, **k))]      # noqa: E731
    assert rep(_p("A", 0, 2, 10.0), _p("B", 2, 4, 10.4)) == [("B", "A")]
    assert rep(_p("B", 0, 2, 13.2), _p("A", 2, 4, 13.0)) == [("B", "A")]              # o mudo vem antes: é ele que sai
    assert rep(_p("A", 0, 1, 1.0, "C02"), _p("B", 1, 2, 1.2, "C02_1")) == [("B", "A")]      # dois mudos: o segundo
    assert rep(_p("A", 0, 2, 10.0), _p("B", 2, 4, 13.0)) == []
    assert rep(_p("A", 0, 1, 10.0), _p("B", 1, 2, 11.0)) == []                          # o mesmo take, partido
    assert rep(_p("A", 0, 2, 10.0), _p("B", 2, 4, 10.4, rampa=[[0, 1], [1, 2]])) == []      # repetição pedida
    dita = [*VOZ, {**VOZ[0], "id": "V3", "t0": 4.0, "t1": 6.0}]
    assert rep(_p("A", 0, 2, 10.0), _p("B", 4, 6, 10.0), voz=dita) == []                # a fala inteira de novo é escolha do diretor
    assert rep(_p("A", 0, 2, 10.0), _p("B", 4, 6, 10.0), motion=[{"id": "fecho", "de": 4.0}]) == []      # por baixo do fecho
    assert rep(_p("A", 0, 2, 10.0), _p("B", 2, 4, 10.4), voz=[]) == []                  # sem fala: a régua é a do filme sem fala


class _Conf:
    W, H, fontes = 1080, 1920, None

    def __init__(self, edl):
        self.edl = edl


@pytest.mark.parametrize("anotado", [{}, {"cobertura": {"olhar": "produto", "assunto": "a peça que a fala cita"}}])
def test_o_portao_segura_o_trecho_repetido_so_no_filme_de_hoje(anotado):
    planos = [_p("A", 0, 2, 10.0), _p("B", 2, 4, 10.4, **anotado)]
    r = CS.checar_antes_do_render(_Conf(_filme(*planos)), {})
    assert not r["ok"] and r["valor"]["reprovados"] == ["B"] and "já aparece no plano A (1,6 s iguais)" in r["detalhe"]
    assert "B" not in CS.checar_antes_do_render(_Conf(_filme(*planos, hoje=False)), {})["valor"]["reprovados"]


def test_o_conserto_tira_o_trecho_repetido_e_volta_quem_fala():
    edl = _filme(_p("A", 0, 2, 10.0, enquadre=[[0, 1, .5, .5], [1, 1, .5, .5]]), _p("B", 2, 4, 10.4, "C01", enquadre=[[0, 1, .5, .5], [1, 1, .5, .5]]))
    notas, sem, _ = CL.consertar_sintonia(edl, ["B"])
    assert notas and not sem and CS.repetidos(edl) == [] and [round(p["s0"], 2) for p in edl["planos"]] == [10.0, 13.0]


def _ouvir(monkeypatch, assinatura=True, fora=()):
    """`c02` fala com a voz 2 e `c01` com a voz 1; a gravação C09 é de uma voz que o filme não usa."""
    from motor import audio_fala
    from motor.etapas.qa import voz_externa as VE
    onda = {"C01": 0.1, "C02": 0.2, "C09": 0.3}
    monkeypatch.setattr(VE, "_piso_fonte", lambda c, f: -60.0)
    monkeypatch.setattr(VE, "_trecho", lambda x, sr, a, b: x[:sr])
    monkeypatch.setattr(VE, "voz_continua", lambda *a: [(0.0, 0.8)])
    monkeypatch.setattr(audio_fala, "f0_serie", lambda s, sr: (np.zeros(3), np.zeros(3), np.zeros(3)))
    ass = types.SimpleNamespace(disponivel=assinatura, assinar=lambda x, sr: np.eye(4)[round(float(x[0]) * 10)])
    monkeypatch.setattr(VE, "_assinador", lambda c: ass)
    monkeypatch.setattr(CS, "analise_da_fonte", lambda f, fid, _c=None: {"transcricao": {"ouvido": {"fora": list(fora)}}})
    from motor.etapas import falante
    monkeypatch.setattr(falante, "tom_hz", lambda x, sr: {1: 120.0, 2: 200.0, 3: 300.0}[round(float(x[0]) * 10)])

    def conf(edl):
        c = _Conf(edl)
        c.fontes, c.audio_fonte = object(), lambda f, sr: (np.full(sr * 2, onda[CS._base(f)]), 0.0)
        return c
    return conf


@pytest.mark.parametrize("assinatura", [True, False])
def test_outra_pessoa_do_filme_falando_por_cima_da_voz_segura(monkeypatch, assinatura):
    voz = [*VOZ, {"id": "V3", "fonte": "C02", "s0": 1.0, "s1": 3.0, "t0": 4.0, "t1": 6.0, "vel": 1.0}]
    conf, p = _ouvir(monkeypatch, assinatura), _p("B", 0.0, 2.0, 7.0, "C02")
    olha = lambda p, **k: CS.fala_na_tela(conf(_filme(p, voz=voz, **k)), p, [(voz[0], 0.0, 2.0)])      # noqa: E731
    r = olha(p)
    assert r["fala"] and "outra pessoa do filme" in r["motivo"]
    assert not olha(p, hoje=False)["fala"]                                              # filme de antes: a régua de antes
    assert not olha(_p("B", 0.0, 2.0, 7.0, "C09"))["fala"]                              # a voz de quem não fala no filme (o locutor do evento)
    assert not CS.fala_na_tela(_ouvir(monkeypatch, assinatura, fora=[(6.0, 10.0)])(_filme(p, voz=voz)), p, [(voz[0], 0.0, 2.0)])["fala"]      # quem filma


def test_a_boca_de_outra_fala_da_mesma_gravacao_segura():
    p = _p("B", 0.0, 2.0, 13.0)                                                         # por cima de V1, a imagem de quem diz V2
    assert CS.fala_na_tela(_Conf(_filme(p)), p, [(VOZ[0], 0.0, 2.0)])["fala"]
    assert CS.fala_na_tela(_Conf(_filme(p, hoje=False)), p, [(VOZ[0], 0.0, 2.0)]) is None


# ================================================================ 3. a câmera e o produto que vem para a palavra
def test_a_aproximacao_nao_da_dois_trancos():
    r, e = _r(), _edl([0.0, 3.0, 6.0, 12.0], [(3.35, "costela", 1), (10.0, "linguiça", 1)])
    r._camera_viva(e)
    a, b, c = e["planos"]
    assert e["origem"]["camera"]["fechou_na_palavra"] == [3.35, 10.0]
    assert len(b["enquadre"]) == 2 and b["enquadre"][0][1] > 1.7                        # a palavra logo depois do corte: já entra fechado
    zs = [k[1] for k in c["enquadre"]]
    assert len(zs) == 4 and zs[2] / zs[1] <= R.Resolvedor.SOCO_MAX + 0.01               # com tempo de plano aberto, o salto cabe no olho
    r, e = _r(rosto=(0.42, 0.2, 0.08, 0.10)), _edl([0.0, 5.0], [(2.0, "costela", 1)])
    r._camera_viva(e)
    zs = [k[1] for k in e["planos"][0]["enquadre"]]
    assert 1.5 < zs[2] / zs[1] <= R.Resolvedor.SOCO_MAX + 0.01


def test_o_produto_vem_inteiro_para_a_palavra_quando_esticar_traria_a_boca():
    planos = [_p("P1", 0.0, 3.2, 5.0), _p("P2", 3.2, 4.8, 3.0, "C02"), _p("P3", 4.8, 7.0, 9.8, enquadre=[[0, 1.8, .4, .4], [1, 1.9, .4, .4]])]
    edl = {"planos": planos, "voz": [{"id": "V1", "fonte": "C01", "t0": 0.0, "t1": 7.0, "s0": 5.0, "s1": 12.0, "vel": 1.0}], "fx": [{"tipo": "gl", "t": 3.2}, {"tipo": "gl", "t": 4.8}],
           "motion": [{"id": "r", "modelo": "rotulo", "de": 2.0, "ate": 4.0, "props": {"titulo": "PICANHA"}}]}
    an = {"midia": {"w": 1080, "h": 1920, "duracao": 4.7}, "visao": {"momentos": [{"t0": 1.0, "t1": 4.6, "tipo": "produto", "desc": "Close na embalagem da Picanha"}]},
          "sinais": {"rostos": [{"t": 1.0, "caixas": [[.4, .3, .2, .2]]}, {"t": 2.0, "caixas": [[.4, .3, .2, .2]]}]}, "transcricao": {"segmentos": [{"s": 0.0, "e": 4.0}]}}
    [_] = PF.adiantar_produto(edl, lambda f: an if f == "C02" else None)
    a, b, c = edl["planos"]
    assert (a["t1"], b["t0"], b["t1"], b["s0"], c["t0"]) == (2.0, 2.0, 3.6, 3.0, 3.6) and c["s0"] == pytest.approx(8.6)      # quem fala volta em sincronia
    assert [x["t"] for x in edl["fx"]] == [2.0, 3.6] and c["enquadre"][0][1] == 1.0      # e aberto: o quadro de perto foi medido em outro pedaço


def test_carne_logo_depois_do_nome_da_peca_e_essa_peca():
    im = object.__new__(AC._Imagens)
    im.PF = PF
    im.cenas = [{"desc": "Peça de Contra Filé, carne na bancada", "t0": 0.0, "t1": 3.0, "tipo": "produto", "nota": 5}]
    x = {"nomes": set(), "conceito": "carne", "peca": PF._nomes_de_produto("chã de fora que é uma carne")}
    assert x["peca"] and im.do_material(x) is None
    assert im.do_material({**x, "peca": set()}) and im.do_material({**x, "peca": PF._nomes_de_produto("contrafilé")})


# ================================================================ 4. a entrada em cena
def test_o_filme_abre_com_a_pessoa_entrando_em_cena(resolver):  # noqa: F811
    clipe = _clipe("a001", FALAS, 0.12, vazio_ate=1.5)
    edl = resolver([clipe], piada=False, mov={"a001": _serie(30)})
    p, q, v = edl["planos"][0], edl["planos"][1], edl["voz"][0]
    assert edl["origem"]["abertura"]["como"] == "entrou" and p["fonte"] == "C01" and p["s0"] == pytest.approx(1.0, abs=0.02)      # o último quadro vazio
    assert 0.4 < v["t0"] < R.Resolvedor.ABRE_TROCA_S + 0.1 and v["t0"] - v["s0"] == pytest.approx(p["t0"] - p["s0"], abs=0.02)      # a voz espera, a boca casa
    assert q["fonte"] == "C01" and q["s0"] - q["t0"] == pytest.approx(p["s0"] - p["t0"], abs=0.02) and p["t1"] > v["t0"]
    assert q["enquadre"][0][1] > p["enquadre"][-1][1] * 1.1                              # e no corte seguinte ela está perto
    antes = resolver([clipe], piada=False, hoje=False)
    assert antes["voz"][0]["t0"] == pytest.approx(0.2) and "abertura" not in antes["origem"]


def test_o_corte_para_perto_espera_o_titulo_sair():
    def corte(titulo_s, com_titulo=True):
        r = types.SimpleNamespace(d={"gancho": {"texto_tela": ["OFERTA"] if com_titulo else []}}, m={"gancho": {"dur": titulo_s}}, ABRE_ZOOM=1.9, ABRE_AMPLIA=2.0, LONGE_ZOOM=1.45, ROSTO_LONGE=0.12,
                                  MORTO_PISCA=0.5, _quadro_bom=lambda *a: None, _ampliacao=lambda c: 1.0, _aproximar_no_rosto=lambda *a: [[0, 1.8, .5, .4], [1, 1.8, .5, .4]])
        planos = [{"id": "P1", "_clipe": "C01", "s0": 1.0, "t0": 0.0, "t1": 4.0, "enquadre": [[0, 1, .5, .5], [1, 1, .5, .5]]}]
        assert ENTRA.abrir(r, planos, {"clipe": "C01", "s": 1.0, "leva": 1.0, "entra": 2.0, "rosto": (.4, .4, .08, .1)})
        assert planos[1]["s0"] - planos[1]["t0"] == pytest.approx(1.0)                   # a boca continua casada
        return planos[1]["t0"]
    seco = corte(2.0, com_titulo=False)
    assert seco < 1.5 and corte(2.0) == pytest.approx(2.0)                               # rosto grande e título não dividem a tela: a legenda ia para a testa
    assert corte(3.5) == seco and corte(1.0) == seco                                     # título longo não prende o plano aberto


def test_so_ha_entrada_quando_alguem_entra_mesmo(resolver):  # noqa: F811
    como = lambda c, **k: (resolver([c], piada=False, mov={"a001": _serie(30)}, **k)["origem"].get("abertura") or {}).get("como")      # noqa: E731
    assert como(_clipe("a001", FALAS, 0.12)) != "entrou"
    # um quadro vazio só é o detector que piscou, a não ser que seja o primeiro da gravação e a leitura diga que alguém surge
    def so_um(desc, t=0.0, falas=FALAS):
        c = _clipe("a001", falas, 0.12, cena={"t0": 0.0, "t1": 3.0, "tipo": "outro", "desc": desc, "nota": 3})
        c["sinais"]["rostos"] = [r for r in c["sinais"]["rostos"] if r["t"] != t]
        return c
    cedo = [(1.0, FALAS[0][1]), *FALAS[1:]]
    assert como(so_um("pessoa parada no balcão", falas=cedo)) != "entrou" and como(so_um("pessoa surge de trás do balcão", falas=cedo)) == "entrou"
    # quem já estava na tela não entra em cena, diga a leitura o que disser
    for desc in ("pessoa na entrada da loja", "pessoa levanta a peça e mostra", "pessoa chega o rosto perto", "pessoa surge de trás do balcão"):
        assert como(so_um(desc, 0.5)) != "entrou", desc
    # quem filma dá o comando antes da entrada: a imagem não passa por cima dele
    c = _clipe("a001", [(1.2, "vai"), *FALAS], 0.12, vazio_ate=1.5)
    assert como(c, blocos=None or [{**b, "falas": [{"id": f"F01.{i + 2}", **F}], "cobertura": []} for i, b in enumerate(_blocos()[:3])]) != "entrou"


def test_o_rosto_calado_de_um_nao_abre_por_cima_da_voz_do_outro():
    r = object.__new__(R.Resolvedor)
    r.clipe = {"C01": {"falas": [{"voz": "a"}]}, "C02": {"falas": [{"voz": "b"}]}, "C03": {"falas": []}, "C04": {"falas": [{"voz": "b"}, {"voz": "a"}]}}
    assert r._outra_pessoa("C02", "C01") and not r._outra_pessoa("C03", "C01") and not r._outra_pessoa("C04", "C01")


def test_analise_sem_rosto_nem_palavra_nao_derruba_nada():
    a = analise()
    a["sinais"]["rostos"] = []
    a["transcricao"]["segmentos"] = []
    assert COBL.boca(a) == [] and COBL.boca({}) == []
