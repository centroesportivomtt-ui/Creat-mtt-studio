"""22/12 (filme real, v10): o tempo dos efeitos-assinatura. O texto saía da boca 1,2 s antes de ser dito, a mesma frase aparecia
grande 3 s antes dele (a piada contada duas vezes, e a 1a sem graça), e a janela mostrava o começo parado de um momento de 8 s cuja ação
só acontecia depois, por 1,3 s. Material sintético."""
import copy

import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import resolvedor as R

FALAS = [(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"), (6.0, "é o segredo o quê"),
         (9.0, "tem a conversa da casa ou então vira filme"), (22.0, "então sigam a create")]
F = {"de": None, "ate": None, "corrigir": None, "imagem": "falante"}
PIADA = {"tipo": "texto_objeto", "texto": "VIRA FILME", "sobre": "F01.3", "na_palavra": "então vira filme", "dur": 2.2}


@pytest.fixture()
def resolver(dados):
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a, loja = analise(falas=FALAS), Loja()
    cat, _ = catalogo.montar([a], {"texto": "reel"}, "p_t")

    def rodar(efeitos, movimentos=None, b3=None, filme=None, **bloco):
        d = copy.deepcopy(direcao())
        d["blocos"][1].update(falas=[{"id": "F01.2", **F}, {"id": "F01.3", **F}], cobertura=[], texto_tela=[], efeitos=efeitos, **bloco)
        d["blocos"][2]["falas"] = [{"id": "F01.4", **F}]
        d["blocos"][2].update(b3 or {})
        d.update(filme or {})
        return R.resolver(d, cat, [a], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), movimentos=movimentos)
    return rodar


def _dita(edl, w):
    return next(float(p[0]) for p in edl["legendas"]["palavras"] if w in str(p[2]).lower())


# ---------------------------------------------------------------- (a) o texto espera a palavra dele
def test_o_texto_sai_da_boca_na_palavra_e_encurta_em_vez_de_adiantar(resolver):
    edl = resolver([copy.deepcopy(PIADA)])
    e = edl["efeitos"][0]
    vira = _dita(edl, "vira")
    assert vira - 0.11 <= e["de"] <= vira + 0.02, (e["de"], vira)                   # nem no «então», nem antes para caber a duração
    p = next(x for x in edl["planos"] if x["id"] == e["plano"])
    assert e["ate"] <= p["t1"] + 1e-3 and 0.9 <= e["ate"] - e["de"] < 2.2
    assert not any("deslocado para trás" in a for a in edl["origem"]["avisos"])


def _r(**extra):
    r = object.__new__(R.Resolvedor)
    r.voc, r.avisos, r.mov, r.m = [], [], {}, {"sfx": {"texto_tela": "chip"}}
    r.clipe = {"C01": {"id": "C01", "arquivo": "a1"}}
    r.an = {"a1": {"midia": {"duracao": 60.0}, "derivados": {}, "sinais": {}}}
    r.__dict__.update(extra)
    return r


def _p(i, t0, t1, s0, fonte="C01", bloco="B1", **k):
    return {"id": i, "t0": t0, "t1": t1, "s0": s0, "vel": 1.0, "fonte": fonte, "bloco": bloco, **k}


def test_sem_lugar_no_plano_usa_o_mesmo_take_e_nunca_volta_no_tempo():
    # o corte de escala sobre a mesma fala anda para depois do efeito; o som e a boca continuam juntos
    pl = [_p("P1", 0.0, 5.0, 10.0), _p("P2", 5.0, 9.0, 15.0)]
    p, de, ate, aj = _r()._host_na_palavra(4.5, "C01", pl, 2.6, "B1", 20.0)
    assert p["id"] == "P1" and de == 4.5 and ate - de == pytest.approx(1.2) and "mesmo take" in aj
    assert pl[0]["t1"] == pl[1]["t0"] == pytest.approx(5.7) and pl[1]["s0"] == pytest.approx(15.7)
    # sobraria um plano que pisca: entra inteiro
    pl = [_p("P1", 0.0, 5.0, 10.0), _p("P2", 5.0, 6.0, 15.0)]
    _r()._host_na_palavra(4.5, "C01", pl, 2.6, "B1", 20.0)
    assert [(x["id"], x["t1"]) for x in pl] == [("P1", 6.0)]
    # a palavra nasce no corte: o plano que entra, sem mexer em nada
    pl = [_p("P1", 0.0, 5.0, 10.0), _p("P2", 5.0, 9.0, 15.0)]
    p, de, _, _ = _r()._host_na_palavra(4.9, "C01", pl, 2.0, "B1", 20.0)
    assert p["id"] == "P2" and de == 5.0 and pl[0]["t1"] == 5.0
    # um apoio no meio: a continuação da gravação, pouco depois da palavra
    pl = [_p("P1", 0.0, 5.0, 10.0), _p("P2", 5.0, 5.8, 3.0, fonte="C02"), _p("P3", 5.8, 9.0, 15.8)]
    p, de, _, aj = _r()._host_na_palavra(4.6, "C01", pl, 2.0, "B1", 20.0)
    assert p["id"] == "P3" and de == 5.8 and "continuação" in aj
    # nada serve: fica de fora, dizendo por quê (o plano de antes tem espaço de sobra e não é usado)
    p, motivo, _, _ = _r()._host_na_palavra(4.6, "C01", pl[:2], 2.0, "B1", 5.8)
    assert p is None and "antes da palavra ele não entra" in motivo


# ---------------------------------------------------------------- (b) o efeito é o único auge
def test_a_frase_do_efeito_nao_aparece_grande_antes_dele(resolver):
    com = resolver([copy.deepcopy(PIADA)], palavra_tela="VIRA FILME!", na_palavra={"palavra_tela": "segredo"})
    sem = resolver([copy.deepcopy(PIADA)])
    assert not [m for m in com["motion"] if m["modelo"] == "palavra_tela"] and len(com["sfx"]) == len(sem["sfx"])          # o som sai junto
    assert any("palavra_tela_B2" in a and "só aparece nele" in a for a in com["origem"]["avisos"])
    outra = resolver([copy.deepcopy(PIADA)], palavra_tela="SEGREDO", na_palavra={"palavra_tela": "segredo"})
    assert [m["props"]["texto"] for m in outra["motion"] if m["modelo"] == "palavra_tela"] == ["SEGREDO"]


def test_vale_para_o_titulo_atras_e_so_ate_o_fim_do_efeito():
    r = _r()
    cam = lambda i, mod, de, **pr: {"id": i, "modelo": mod, "de": de, "ate": de + 1.2, "props": pr}      # noqa: E731
    atras = {**cam("ef_B1_0", "gancho", 6.0, linhas=["É O", "VIRA FILME"]), "atras": True}
    motion = [cam("gancho", "gancho", 0.0, linhas=["VIRA", "FILME"]), cam("texto_B1_0", "rotulo", 3.0, titulo="Vira filme"), atras,
              cam("texto_B1_1", "palavra_tela", 6.5, texto="O VIRA FILME"), cam("texto_B2_0", "palavra_tela", 9.0, texto="VIRA FILME"),
              cam("chip_B1_0", "chip", 2.0, nome="VIRA FILME")]
    sfx = [{"t": 3.0, "som": "chip"}, {"t": 6.5, "som": "chip"}, {"t": 9.0, "som": "chip"}, {"t": 6.5, "som": "whoosh"}]
    r._so_o_efeito_diz([], motion, sfx)
    assert [m["id"] for m in motion] == ["gancho", "ef_B1_0", "texto_B2_0", "chip_B1_0"]
    assert [(x["t"], x["som"]) for x in sfx] == [(9.0, "chip"), (6.5, "whoosh")]
    assert any("gancho" in a for a in r.avisos)


def test_o_fecho_de_texto_com_o_cta_dito_na_ultima_fala_continua(resolver):
    """O convite sai da boca na última fala e o cartão do fecho repete o mesmo CTA com o efeito ainda no ar: o filme não perde o fecho."""
    cta = {"tipo": "texto_objeto", "texto": "SIGAM A CREATE", "sobre": "F01.4", "na_palavra": "sigam a create"}
    filme = {"linguagem": "oferta_varejo", "fecho": {"cta": "SIGAM A CREATE", "apoio": None, "arroba": None, "logo_cliente": None, "tipo": "texto"}}

    def rodar(*efeitos):
        edl = resolver([], b3={"efeitos": [copy.deepcopy(x) for x in efeitos]}, filme=filme)
        return edl, next((m for m in edl["motion"] if m["id"] == "fecho"), None)
    sem, f_sem = rodar()
    com, f_com = rodar(cta)
    e = com["efeitos"][0]
    assert f_com is not None and f_com["modelo"] == "cartao_tipo" and f_com["props"] == f_sem["props"]
    assert f_com["de"] < e["ate"], (f_com["de"], e["ate"])                            # é o caso do defeito: o fecho entra com o efeito no ar
    no_fecho = lambda edl: [x["som"] for x in edl["sfx"] if x["t"] >= f_sem["de"]]      # noqa: E731
    assert no_fecho(sem) and [s for s in no_fecho(sem) if s not in no_fecho(com)] == []      # com o som do cta
    assert not any(a.startswith("fecho (") for a in com["origem"]["avisos"])


def test_o_cartao_da_tese_com_a_frase_do_efeito_continua_saindo():
    """A proteção é só do fecho: o mesmo modelo de cartão, no meio do filme e antes do efeito, sai com o som dele."""
    r = _r(m={"sfx": {"impacto": "impacto", "cta": "impacto"}})
    cartao = lambda i, de: {"id": i, "modelo": "cartao_tipo", "de": de, "ate": de + 2.0, "props": {"partes": ["VIRA", "*FILME*"]}}      # noqa: E731
    motion, sfx = [cartao("tese_B1", 2.0), cartao("fecho", 6.0)], [{"t": 2.4, "som": "impacto"}, {"t": 6.3, "som": "impacto"}]
    r._so_o_efeito_diz([{"id": "ef", "tipo": "texto_objeto", "texto": "VIRA FILME", "de": 5.0, "ate": 7.0}], motion, sfx)
    assert [m["id"] for m in motion] == ["fecho"] and [x["t"] for x in sfx] == [6.3]


# ---------------------------------------------------------------- (c) a janela mostra a ação, com tempo de ver
def _serie(picos, n=60, falhas=0.0):
    s = {"passo": 0.5, "falhas": falhas, "t": [i * 0.5 for i in range(n)], "tremor": [1.0] * n, "pan_x": [10.0] * n, "pan_y": [0.0] * n,
         "nitidez": [1.0] * n}
    for t, (pan, tremor) in picos.items():
        s["pan_y"][int(t * 2)], s["tremor"][int(t * 2)] = pan, tremor
    return s


def test_a_janela_abre_onde_a_imagem_mexe():
    m = {"t0": 0.0, "t1": 8.0}
    r = _r(mov={"a1": _serie({5.0: (90.0, 3.0)})})
    s = r._trecho_do_momento("C01", m, 1.8)
    assert s < 5.0 and s + 1.8 > 6.0, s                                               # a ação começa e se completa dentro dela
    # chicote e tranco de câmera não são ação: vale o segundo pico, fora deles
    r.mov = {"a1": _serie({6.0: (2000.0, 30.0), 2.0: (90.0, 3.0)})}
    s = r._trecho_do_momento("C01", m, 1.8)
    assert s < 2.0 and 2.5 < s + 1.8 <= 6.0, s
    # sem série, série que não mediu, ou nada que se destaque: o meio; e o momento que cabe inteiro começa no começo
    for mov in ({}, {"a1": _serie({5.0: (90.0, 3.0)}, falhas=0.9)}, {"a1": _serie({})}):
        r.mov = mov
        assert r._trecho_do_momento("C01", m, 2.0) == pytest.approx(3.0)
    assert r._trecho_do_momento("C01", {"t0": 4.0, "t1": 6.0}, 1.8) == 4.0


def test_no_filme_a_janela_usa_o_trecho_e_pelo_menos_1_8_s(resolver):
    ef = {"tipo": "janela_tela", "momento": "M01.1", "sobre": "F01.3", "dur": 1.5}
    edl = resolver([ef], movimentos={"a001": _serie({17.0: (90.0, 3.0)})})                    # o momento vai de 14 a 20 s
    e = edl["efeitos"][0]
    assert not any("pouco para ver" in x for x in edl["origem"]["avisos"])                   # já nasce com o tempo, sem precisar do socorro
    assert e["ate"] - e["de"] >= 1.8 - 1e-3 and 15.5 < e["conteudo"]["s0"] < 17.0
    assert resolver([ef])["efeitos"][0]["conteudo"]["s0"] == pytest.approx(14 + (6 - (e["ate"] - e["de"])) / 2, abs=0.01)


def _edl(planos, voz, de, ate):
    return {"planos": planos, "voz": voz, "motion": [], "fontes": {"C01": {}}, "blocos": [{"id": "B1", "t0": 0.0, "t1": 10.0}],
            "origem": {"itens_pedido": [{"id": "j", "ref": "ef", "quando": [de, ate], "plano": "P1"}]},
            "efeitos": [{"id": "ef", "tipo": "janela_tela", "de": de, "ate": ate, "plano": "P1", "conteudo": {"momento": "M01.1", "fonte": "C01", "s0": 0.0}}]}


def _v(t0, t1, fala="F1"):
    return {"id": fala, "fala": fala, "bloco": "B1", "fonte": "C01", "t0": t0, "t1": t1, "s0": t0, "s1": t1, "vel": 1.0}


def test_janela_que_os_cortes_encurtaram_procura_o_tempo_que_falta():
    def rodar(edl):
        r = _r(mom={"M01.1": ({"id": "C01"}, {"t0": 20.0, "t1": 28.0})}, _enquadre=lambda *a: [], _cor=lambda *a: None)
        r._janelas_no_minimo(edl)
        e = edl["efeitos"][0]
        assert edl["origem"]["itens_pedido"][0]["quando"] == [e["de"], e["ate"]]
        return e["plano"], e["de"], e["ate"], r
    # o próprio plano tem espaço
    p, de, ate, r = rodar(_edl([_p("P1", 0.0, 4.0, 0.0)], [_v(0.0, 4.0)], 3.0, 4.0))
    assert (p, de, ate) == ("P1", 2.2, 4.0) and "pouco para ver" in r.avisos[0]
    # a sequência do mesmo take: o corte anda
    edl = _edl([_p("P1", 0.0, 1.3, 0.0), _p("P2", 1.3, 4.0, 1.3)], [_v(0.0, 4.0)], 0.0, 1.3)
    assert rodar(edl)[:3] == ("P1", 0.0, 1.8) and edl["planos"][1]["s0"] == pytest.approx(1.8)
    # a imagem da mesma gravação segue na pausa depois da fala, sem passar por cima da fala seguinte
    edl = _edl([_p("P1", 0.0, 1.3, 5.0), _p("P2", 1.3, 2.5, 1.3), _p("P3", 2.5, 6.0, 2.5)], [_v(0.0, 1.3), _v(1.7, 6.0, "F2")], 0.0, 1.3)
    assert rodar(edl)[:3] == ("P1", 0.0, 1.7) and edl["planos"][1]["t0"] == pytest.approx(1.7)
    # outro plano da mesma fala
    edl = _edl([_p("P1", 0.0, 1.3, 30.0), _p("P2", 1.3, 4.0, 1.3)], [_v(0.0, 4.0)], 0.0, 1.3)
    assert rodar(edl)[:3] == ("P2", 1.3, 3.1)
    # sem espaço em lugar nenhum: fica como está, sem mexer nos planos
    edl = _edl([_p("P1", 0.0, 1.3, 30.0), _p("P2", 1.3, 2.4, 1.3)], [_v(0.0, 2.4)], 0.0, 1.3)
    assert rodar(edl)[:3] == ("P1", 0.0, 1.3) and len(edl["planos"]) == 2


def test_a_procura_roda_depois_da_regua_que_corta_a_fala(resolver, monkeypatch):
    def corta(self, edl):                                    # o que a régua do portão fez com a janela da v10
        edl["efeitos"][0]["ate"] = edl["efeitos"][0]["de"] + 1.3
    monkeypatch.setattr(R.Resolvedor, "_regua_do_portao", corta)
    e = resolver([{"tipo": "janela_tela", "momento": "M01.1", "sobre": "F01.3", "dur": 2.0}])["efeitos"][0]
    assert e["ate"] - e["de"] == pytest.approx(1.8, abs=1e-3)


def test_a_direcao_ja_paga_e_encaixada_de_novo():
    assert R.ENCAIXE != "2026-12-22-fala-junta"
