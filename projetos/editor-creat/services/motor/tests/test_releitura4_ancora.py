"""Releitura do editor, onda 4 (16/12/2026): âncora na palavra e grade única de camadas.

Especificação: docs/releitura-editor-2026-12-15.md, "Onda 4". Texto de tela, apoio, zoom de impacto, efeito sonoro e palavra
em tela levam `na_palavra` (as palavras exatas da fala); o resolvedor os põe no início da palavra - 0,1 s. Sem âncora em direção
nova é erro devolvido ao diretor; palavra não achada é aviso e cai no começo da frase mais próxima; nome próprio usa o
vocabulário confirmado e a busca aproximada. A grade recusa camada que termina antes de começar (ou de duração zero), tira o
rótulo da janela do gancho, desfaz caixa de texto sobreposta e a legenda sai de baixo do cartão opaco.
"""
import copy

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import camadas as CAM
from motor.etapas import catalogo, resolvedor
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import texto_caixas as TC
from motor.memoria.loja import Loja


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d, **kw):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=kw.pop("vocabulario", loja.vocabulario()), **kw)


def _t_palavra(edl, palavra):
    """Início da palavra no tempo do filme, pela legenda (a mesma régua que o dono vê)."""
    return next(w[0] for w in edl["legendas"]["palavras"] if resolvedor.norm(w[2]) == resolvedor.norm(palavra))


def _por_id(edl):
    return {m["id"]: m for m in edl["motion"]}


def _nova():
    """A direção sintética no contrato de 16/12: o rótulo e o punch do B2 ancorados."""
    d = direcao()
    d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "a gente trabalha"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
    return d


# ---------------------------------------------------------------- contrato
def test_schema_aceita_o_contrato_novo_e_o_antigo():
    d = direcao()
    assert validar.erros("direcao", d) == []                                  # texto_tela string: direção guardada de antes
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    d["blocos"][1]["palavra_tela"] = "IA"
    d["blocos"][1]["na_palavra"] = {"palavra_tela": "inteligência"}
    assert validar.erros("direcao", d) == []
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO"}]                   # objeto sem âncora não passa no contrato
    assert validar.erros("direcao", d)


def test_edl_antigo_sem_ancora_continua_valido_e_o_novo_tambem():
    edl = {"versao": "1"}
    camada = {"id": "texto_B1_0", "modelo": "rotulo", "de": 1.0, "ate": 3.0, "props": {"titulo": "X"}}
    sch = validar.esquema("edl")["properties"]["motion"]["items"]
    from jsonschema import Draft202012Validator
    assert not list(Draft202012Validator(sch).iter_errors(camada))
    assert not list(Draft202012Validator(sch).iter_errors({**camada, "ancora": {"na_palavra": "x", "t_palavra": 1.1, "achou": True}}))
    assert edl  # campo novo é opcional na leitura


# ---------------------------------------------------------------- âncora no resolvedor
def test_texto_de_tela_entra_na_palavra_menos_0_1(base):
    d = direcao()
    d["blocos"][1]["texto_tela"] = [{"texto": "INTELIGÊNCIA", "na_palavra": "inteligência"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    r = _por_id(edl)["texto_B2_0"]
    assert r["props"]["titulo"] == "INTELIGÊNCIA"
    assert abs(r["de"] - (_t_palavra(edl, "inteligência") - 0.1)) < 0.02
    assert r["ancora"] == {"na_palavra": "inteligência", "t_palavra": pytest.approx(_t_palavra(edl, "inteligência"), abs=0.02), "achou": True}
    assert any(abs(s["t"] - r["de"]) < 1e-3 for s in edl["sfx"])               # o som do rótulo nasce com ele
    assert any(a["quem"].startswith("texto de tela") for a in edl["origem"]["ancoras"])


def test_direcao_nova_sem_ancora_volta_ao_diretor(base):
    # 16/12 (fechamento): o modo estrito é só de quem chama com a direção recém-escrita (exigir_ancora=True); sem o parâmetro
    # (direção guardada: ajuste direto, troca de música), a mesma falta é aviso
    d = direcao()
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}, "SEM ÂNCORA"]
    edl = _resolver(base, copy.deepcopy(d))
    assert any("sem âncora" in a for a in edl["origem"]["avisos"])
    with pytest.raises(resolvedor.ErroResolucao) as e:
        _resolver(base, d, exigir_ancora=True)
    msg = " ".join(e.value.problemas)
    assert "SEM ÂNCORA" in msg and "na_palavra" in msg
    assert "zoom de impacto" in msg                                         # o punch sobre F01.2 também ficou sem âncora
    with pytest.raises(resolvedor.ErroResolucao):                           # quem chama com a direção nova pode exigir
        _resolver(base, direcao(), exigir_ancora=True)


def test_direcao_antiga_sem_ancora_resolve_com_aviso(base):
    edl = _resolver(base, direcao())
    assert validar.erros("edl", edl) == []
    assert any("contrato de antes de 16/12" in a for a in edl["origem"]["avisos"])
    assert "ancoras" not in edl["origem"]


def test_palavra_nao_achada_avisa_e_cai_no_comeco_da_frase(base):
    d = direcao()
    d["blocos"][1]["texto_tela"] = [{"texto": "XYZ", "na_palavra": "palavra que ninguém disse"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
    edl = _resolver(base, d)
    r = _por_id(edl)["texto_B2_0"]
    assert r["ancora"]["achou"] is False and r["ancora"]["t_palavra"] is None
    assert abs(r["de"] - _t_palavra(edl, "a")) < 0.02 or abs(r["de"] - min(v["t0"] for v in edl["voz"] if v["bloco"] == "B2")) < 0.1
    assert any("não foi achada na fala" in a for a in edl["origem"]["avisos"])


def test_punch_e_apoio_entram_na_palavra(base):
    d = _nova()
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    edl = _resolver(base, d)
    t = _t_palavra(edl, "inteligência") - 0.1
    cob = [p for p in edl["planos"] if p["bloco"] == "B2" and abs(p["t0"] - t) < 0.02]
    assert cob, [(p["id"], p["t0"]) for p in edl["planos"]]
    assert cob[0]["enquadre"][-1][1] == pytest.approx(1.15)                 # é o plano do zoom de impacto


def test_som_pontual_empresta_a_ancora_para_a_cobertura(base):
    d = _nova()
    del d["blocos"][1]["cobertura"][0]["na_palavra"]
    d["blocos"][1]["sons"] = [{"desc": "torcida", "busca": "crowd cheer", "papel": "pontual", "m": "M01.1", "na_palavra": "inteligência"}]
    d["blocos"][1]["sons"][0]["desc"] = "batida de porta"
    assert validar.erros("direcao", d) == []
    assert resolvedor.ancoras_que_faltam(d) == []                            # a cobertura do mesmo M herda a do som
    edl = _resolver(base, d)
    t = _t_palavra(edl, "inteligência") - 0.1
    assert any(p["bloco"] == "B2" and abs(p["t0"] - t) < 0.02 for p in edl["planos"])


def test_palavra_em_tela_do_bloco_na_palavra(base):
    d = _nova()
    d["blocos"][1]["palavra_tela"] = "IA"
    d["blocos"][1]["na_palavra"] = {"palavra_tela": "inteligência"}
    edl = _resolver(base, d)
    pt = _por_id(edl)["palavra_tela_B2"]
    assert abs(pt["de"] - (_t_palavra(edl, "inteligência") - 0.1)) < 0.02
    assert pt["ancora"]["achou"] is True


# ---------------------------------------------------------------- busca (nome próprio, vocabulário, aproximada)
PAL = [[0.0, 0.3, "eu"], [0.34, 0.6, "uso"], [0.64, 1.0, "a"], [1.04, 1.5, "Sumerian"], [2.4, 2.7, "todo"], [2.74, 3.0, "dia."],
       [3.04, 3.3, "a"], [3.4, 3.8, "creit"], [3.84, 4.2, "filmou"]]


def test_nome_proprio_pelo_vocabulario_confirmado():
    voc = [{"de": "sumerian", "para": "Cimerian"}]
    a = CAM.achar("máquina Cimerian", PAL, vocabulario=voc)
    assert a["achou"] and a["t"] == pytest.approx(1.04)
    assert CAM.instante(a) == pytest.approx(0.94)
    corr = lambda t: resolvedor.aplicar_vocabulario(t, voc)  # noqa: E731
    assert CAM.achar("Cimerian", PAL, corrigir=corr)["t"] == pytest.approx(1.04)


def test_nome_mal_transcrito_pela_busca_aproximada():
    a = CAM.achar("creat", PAL)                                             # o reconhecimento escreveu «creit»
    assert a["achou"] and a["t"] == pytest.approx(3.4)


def test_palavra_curta_so_exata_e_empate_vai_para_a_mais_perto():
    assert not CAM.achar("uma", PAL)["achou"]                               # «uma» não vira «a»
    a = CAM.achar("a", PAL, perto=3.0)
    assert a["achou"] and a["t"] == pytest.approx(3.04)


def test_nao_achada_cai_no_comeco_da_frase_mais_proxima():
    a = CAM.achar("palavra inexistente aqui", PAL, perto=2.9)
    assert not a["achou"] and a["t"] == pytest.approx(2.4)                  # pausa de 0,9 s antes de «todo»: a frase de 2,9 s
    a = CAM.achar("palavra inexistente aqui", PAL, perto=3.5)
    assert a["t"] == pytest.approx(3.04)                                    # «dia.» fecha a frase anterior
    assert CAM.instante(a) == pytest.approx(3.04)                           # sem a palavra, sem antecipar


# ---------------------------------------------------------------- grade de camadas
def _edl(motion, dur=20.0, sfx=None, legendas=None):
    return {"duracao": dur, "formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": motion, "sfx": sfx or [],
            "legendas": legendas or {"palavras": []}}


def _rot(i, de, ate, titulo="TEXTO", y=330):
    return {"id": i, "modelo": "rotulo", "de": de, "ate": ate, "props": {"titulo": titulo, "x": 60, "y": y}}


def test_grade_recusa_camada_negativa_e_de_duracao_zero():
    edl = _edl([_rot("a", 7.093, 5.485), _rot("b", 4.0, 4.0), _rot("c", 10.0, 12.0)], sfx=[{"t": 7.093, "som": "x"}, {"t": 10.0, "som": "y"}])
    antes = CAM.medir(edl)
    assert antes["negativas"] == 1 and antes["zero"] == 1
    avisos = CAM.arrumar(edl)
    assert [m["id"] for m in edl["motion"]] == ["c"]
    assert [s["som"] for s in edl["sfx"]] == ["y"]                          # o som da camada recusada sai junto
    assert sum("recusada" in a for a in avisos) == 2
    assert CAM.medir(edl)["negativas"] == 0 and CAM.medir(edl)["zero"] == 0


def test_grade_rotulo_respeita_a_janela_do_gancho():
    g = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["QUAL A SUA", "MAIOR DOR?"], "y": 0.3}}
    edl = _edl([g, _rot("texto_B1_0", 0.4, 2.6)], sfx=[{"t": 0.4, "som": "risco"}])
    assert CAM.medir(edl)["rotulo_no_gancho"] == 1
    CAM.arrumar(edl)
    r = next(m for m in edl["motion"] if m["id"] == "texto_B1_0")
    assert r["de"] == pytest.approx(2.4) and r["ate"] == pytest.approx(4.6)
    assert edl["sfx"][0]["t"] == pytest.approx(2.4)
    assert CAM.medir(edl)["rotulo_no_gancho"] == 0 and g["ate"] == 2.3       # o título nunca é cortado


def test_grade_desfaz_caixa_sobreposta_no_mesmo_instante():
    edl = _edl([_rot("r1", 5.0, 7.2), _rot("r2", 6.0, 8.2), _rot("r3", 20.0 - 3, 19.5, y=900)])
    assert CAM.medir(edl)["sobrepostas"] == 1
    avisos = CAM.arrumar(edl)
    r1 = next(m for m in edl["motion"] if m["id"] == "r1")
    assert r1["ate"] == pytest.approx(5.95)                                 # a de antes sai antes da seguinte entrar
    assert CAM.medir(edl)["sobrepostas"] == 0 and any("cruza" in a for a in avisos)
    anc = {"na_palavra": "x", "t_palavra": 5.4, "achou": True}
    edl = _edl([_rot("r1", 5.0, 7.2), {**_rot("r2", 5.3, 7.5), "ancora": anc}])    # r2 está na palavra; r1 ficaria < 0,6 s: sai
    CAM.arrumar(edl)
    assert [m["id"] for m in edl["motion"]] == ["r2"]
    chip = lambda i: {"id": i, "modelo": "chip", "de": 2.4, "ate": 5.0, "props": {"nome": i}}   # noqa: E731
    edl = _edl([chip("Xande"), chip("REPRESENTANTE")])                     # nascem juntas e sem palavra: a 2a espera a 1a
    CAM.arrumar(edl)
    assert [(m["id"], m["de"]) for m in edl["motion"]] == [("Xande", 2.4), ("REPRESENTANTE", pytest.approx(5.05))]
    assert CAM.medir(edl)["sobrepostas"] == 0


def test_grade_caixas_em_alturas_diferentes_nao_colidem():
    edl = _edl([_rot("r1", 5.0, 7.2, y=330), _rot("r2", 6.0, 8.2, y=900)])
    assert CAM.colisoes(edl) == []


def test_resolvedor_passa_pela_grade(base, monkeypatch):
    chamadas = []
    original = CAM.arrumar
    monkeypatch.setattr(CAM, "arrumar", lambda e: chamadas.append(1) or original(e))
    edl = _resolver(base, direcao())
    assert chamadas == [1] and CAM.medir(edl)["negativas"] == 0 and CAM.medir(edl)["sobrepostas"] == 0


def test_resolvedor_texto_padrao_que_nasceria_depois_do_bloco_e_recusado(base):
    d = direcao()
    d["blocos"][1]["texto_tela"] = ["UM", "DOIS", "TRÊS", "QUATRO"]          # contrato antigo: o 4o nasceria depois do bloco
    edl = _resolver(base, d)
    assert all(m["ate"] > m["de"] for m in edl["motion"])


# ---------------------------------------------------------------- legenda sai de baixo do cartão opaco (overlay)
def test_legenda_padrao_sai_de_baixo_do_cartao_opaco():
    pal = [[8.068 + 0.3 * k, 8.068 + 0.3 * k + 0.25, w, 0] for k, w in enumerate("eram três da manhã e eu ainda estava lá".split())]
    edl = _edl([{"id": "relogio_B2", "modelo": "cartao_relogio", "de": 8.4, "ate": 9.2, "props": {"hora": "03:00"}}],
               legendas={"modelo": "legenda", "palavras": pal})
    assert CAM.medir(edl)["legenda_sob_cartao"] == 0
    pags = OV.camadas_legenda(edl)
    assert pags and all(p["ate"] <= 8.4 + 1e-6 or p["de"] >= 9.2 - 1e-6 for p in pags)
    assert any(p["de"] >= 9.2 - 1e-6 for p in pags)                         # a fala depois do cartão volta a ser legendada


# ---------------------------------------------------------------- caixas novas (texto_caixas)
def test_caixas_da_palavra_na_tela_cores_e_minimapa_dentro_da_zona():
    for m in ({"modelo": "palavra_tela", "props": {"texto": "FALTA DE FOCO"}}, {"modelo": "palavra_cores", "props": {"texto": "criativa"}},
              {"modelo": "minimapa", "props": {}}, {"modelo": "chip_serie", "props": {}}):
        x0, y0, x1, y1 = TC.caixa_camada(m)
        assert TC.ZONA["esquerda"] - 1 <= x0 < x1 <= 1080 - TC.ZONA["direita"] + 1
        assert TC.ZONA["topo"] - 1 <= y0 < y1 <= 1920 - TC.ZONA["base"] + 1
    assert TC.caixa_camada({"modelo": "transicao", "props": {}}) is None
    pt = TC.caixa_camada({"modelo": "palavra_tela", "props": {"texto": "GENTE", "y": 0.56}})
    assert pt[1] < 0.56 * 1920 < pt[3]


def test_overlay_nao_manda_o_rastro_da_ancora_ao_kit():
    edl = _edl([{**_rot("r", 1.0, 3.0), "ancora": {"na_palavra": "x", "t_palavra": 1.1, "achou": True}}])
    cena = OV.cena_do_edl(copy.deepcopy(edl))
    assert all("ancora" not in c for c in cena["camadas"])


# ---------------------------------------------------------------- fechamento da onda 4 (achados do revisor, 16/12)
def test_ancora_achada_fora_do_bloco_nao_derruba_a_peca_nem_a_vizinha(base):
    """«sigam a create» só é dita no B3: a palavra em tela do B2 fica no lugar livre do B2 (aviso), e as cores, com a âncora
    certa dentro do B2, entram na palavra delas. Antes as duas sumiam."""
    d = _nova()
    d["blocos"][1]["palavra_tela"] = "IA"
    d["blocos"][1]["cores"] = "FOCO"
    d["blocos"][1]["na_palavra"] = {"palavra_tela": "sigam a create", "cores": "inteligência"}
    edl = _resolver(base, d)
    b2 = next(b for b in edl["blocos"] if b["id"] == "B2")
    ids = _por_id(edl)
    assert "palavra_tela_B2" in ids and "cores_B2" in ids
    assert b2["t0"] - 1e-3 <= ids["palavra_tela_B2"]["de"] < b2["t1"]
    assert ids["palavra_tela_B2"]["ancora"]["achou"] is False
    assert abs(ids["cores_B2"]["de"] - (_t_palavra(edl, "inteligência") - 0.1)) < 0.05
    assert any("só aparece fora do bloco" in a for a in edl["origem"]["avisos"])


def test_tirar_o_som_que_ancorava_a_cobertura_nao_trava_a_direcao_guardada(base):
    """Ajuste direto «tira o som»: a cobertura que herdava a âncora do som fica sem âncora; na direção guardada isso é aviso."""
    d = direcao()
    d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "trabalha"}]
    d["blocos"][1]["sons"] = [{"desc": "torcida", "busca": "crowd cheer", "papel": "pontual", "m": "M01.1", "na_palavra": "inteligência"}]
    _resolver(base, copy.deepcopy(d))
    d["blocos"][1].pop("sons")
    edl = _resolver(base, d)
    assert any("sem âncora" in a for a in edl["origem"]["avisos"])


def test_dirigir_passa_exigir_ancora_so_na_direcao_nova(monkeypatch):
    from motor.etapas import direcao as D
    vistos = []
    monkeypatch.setattr(D, "resolver", lambda dd, *a, **k: vistos.append(k.get("exigir_ancora")) or {"origem": {}, "vel_fala": dd.get("vel_fala")})
    loja = type("L", (), {"vocabulario": staticmethod(list), "modelo_com_modo": staticmethod(lambda m, modo: {"id": m})})()
    D._resolver_uma({"duracao_alvo": 30}, catalogo={"projeto": "p"}, analises={}, loja=loja, pedido={}, trilhas=[], nova=True)
    D._resolver_uma({"duracao_alvo": 30}, catalogo={"projeto": "p"}, analises={}, loja=loja, pedido={}, trilhas=[])
    assert vistos == [True, False]


def test_som_da_camada_certa_quando_duas_nascem_juntas():
    edl = {"duracao": 30, "formato": {"w": 1080, "h": 1920}, "motion": [
        {"id": "gancho", "modelo": "gancho", "de": 0, "ate": 2.3, "props": {"linhas": ["TESTE"]}},
        {"id": "chip_B1_0", "modelo": "chip", "de": 1.0, "ate": 3.0, "props": {}},
        {"id": "texto_B1_0", "modelo": "rotulo", "de": 1.0, "ate": 3.0, "props": {"titulo": "X"}}],
        "sfx": [{"t": 1.0, "som": "chip"}, {"t": 1.0, "som": "embaralha"}]}
    CAM.arrumar(edl)
    rot = _por_id(edl)["texto_B1_0"]
    assert rot["de"] > 2.3
    assert {"t": 1.0, "som": "chip"} in edl["sfx"] and {"t": rot["de"], "som": "embaralha"} in edl["sfx"]


@pytest.mark.parametrize("n", [4, 6])
def test_grade_desfaz_fila_longa_de_caixas_que_nascem_juntas(n):
    edl = {"duracao": 60, "formato": {"w": 1080, "h": 1920}, "sfx": [],
           "motion": [{"id": f"chip_{i}", "modelo": "chip", "de": 1.0, "ate": 3.0, "props": {}} for i in range(n)]}
    CAM.arrumar(edl)
    assert CAM.colisoes(edl) == [] and len(edl["motion"]) == n


def test_marca_le_so_o_texto_do_item_ancorado():
    from motor import marca
    t = marca._titulos_da_tela({"blocos": [{"texto_tela": [{"texto": "PROMO DO DIA", "na_palavra": "a creat filmou"}, "OFERTA"]}]})
    assert "PROMO DO DIA" in t and "OFERTA" in t and "creat" not in t and "na_palavra" not in t


class _Cerebro:
    """Diretor e crítico falsos: devolvem a direção sintética (sem âncora) e a contam."""
    nome = "fixture"

    def __init__(self, d):
        self.d, self.chamadas = d, []

    def dirigir(self, **_):
        self.chamadas.append("diretor")
        return copy.deepcopy(self.d), {"entrada": 1, "saida": 1}

    def criticar(self, *, direcao, **_):
        self.chamadas.append("critico")
        d = copy.deepcopy(direcao)
        d["conceito"] = "revisado"
        return d, {"entrada": 1, "saida": 1}


def _dirigir(base, d, monkeypatch):
    from motor.etapas import direcao as D
    an, cat, loja = base
    vistos = []
    real = D.resolver

    def espia(dd, *a, **k):
        vistos.append(k.get("exigir_ancora"))
        return real(dd, *a, **k)
    monkeypatch.setattr(D, "resolver", espia)
    cer = _Cerebro(d)
    r = D.dirigir_e_resolver(cerebro=cer, loja=loja, catalogo=cat, catalogo_txt=catalogo.texto(cat) if hasattr(catalogo, "texto") else "",
                             pedido={"texto": "reel"}, analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS)
    return r, vistos, cer


def test_direcao_nova_sem_ancora_volta_ao_critico_e_nao_morre(base, monkeypatch):
    """Direção nova sem âncora: o diretor volta por âncora ao crítico (exigir_ancora=True); se a revisão ainda não ancora, a
    revisão entra com os grafismos na posição padrão e o aviso diz quantos (a direção, já paga, não morre)."""
    d = direcao()
    d.pop("vel_fala", None)                                                 # o diretor não escreveu a velocidade
    r, vistos, cer = _dirigir(base, d, monkeypatch)
    assert cer.chamadas == ["diretor", "critico"]
    assert vistos == [True, True, False]
    assert r["direcao"]["conceito"] == "revisado" and r["direcao"]["vel_fala"] == 1.0     # a velocidade fica gravada na direção
    assert any("sem âncora em 2 grafismo" in a for a in r["edl"]["origem"]["avisos"])


def test_direcao_nova_ancorada_resolve_de_primeira(base, monkeypatch):
    r, vistos, _ = _dirigir(base, _nova(), monkeypatch)
    assert vistos[0] is True and r["edl"]["origem"].get("ritmo_onda4") is True
    assert not any("sem âncora" in a for a in r["edl"]["origem"]["avisos"])


def test_efeito_sonoro_sem_palavra_nao_derruba_a_direcao():
    """22/12 (açougue): uma das três direções foi descartada só porque «tapa firme na peça de carne» não dizia a palavra. O som cai no
    ataque da imagem dele."""
    d = {"blocos": [{"id": "B1", "falas": [{"id": "F01.1"}], "cobertura": [], "sons": [{"desc": "tapa na carne", "busca": "meat slap", "papel": "pontual", "m": "M01.5"}]}]}
    assert resolvedor.ancoras_que_faltam(d) == []
    d["blocos"][0]["texto_tela"] = ["SÓ HOJE"]
    assert len(resolvedor.ancoras_que_faltam(d)) == 1                            # o texto de tela continua pedindo a palavra
