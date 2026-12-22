"""21/12 (Super Kal do açougue, p_a670382674 v1): o portão segurou a v1 por quatro pontos e o conserto grátis não resolveu nenhum.
Três raízes: (1) o ajuste pelo som voltou o começo da primeira fala por cima de outra pessoa; (2) esse ajuste empurrou o primeiro
plano e abriu 1,39 s de preto; (3) o conserto recebia a edição de antes do ajuste e o preço falado saía partido em «34» e «99kg»."""
import copy

import pytest

from motor.etapas import conserto_local as CL
from motor.etapas.montagem import cortes as C
from motor.etapas.qa import legenda_palavras as LP
from motor.etapas.qa.quadros_pretos import buracos_sem_plano


def _edl():
    return {"duracao": 6.0, "origem": {"vozes": "varias"}, "legendas": {"modelo": "legenda", "palavras": [[0.2, 0.5, "Pega", 0], [2.0, 2.4, "Pra", 0]]},
            "voz": [{"id": "B1.0.0", "bloco": "B1", "fala": "F03.11", "fonte": "C03", "s0": 79.7, "s1": 81.33, "t0": 0.2, "t1": 1.83, "vel": 1.0, "texto": "Pega marido"},
                    {"id": "B1.1.0", "bloco": "B1", "fala": "F03.13", "fonte": "C03", "s0": 83.2, "s1": 86.5, "t0": 1.93, "t1": 5.23, "vel": 1.0, "texto": "Pra fazer"}],
            "blocos": [{"id": "B1", "t0": 0.0, "t1": 6.0}],
            "planos": [{"id": "P00", "t0": 0.0, "t1": 1.93, "fonte": "C03", "s0": 79.5, "vel": 1.0},
                       {"id": "P01", "t0": 1.93, "t1": 6.0, "fonte": "C03", "s0": 83.2, "vel": 1.0}],
            "motion": [{"id": "m1", "modelo": "x", "de": 0.0, "ate": 1.0, "props": {}}], "fx": [], "sfx": [{"t": 0.0}, {"t": 2.0}],
            "trilha": {"chave": "k", "faixas": [{"entra_em": 0.0}]}}


def _aplicar(edl, novos):
    vz = sorted(copy.deepcopy(edl["voz"]), key=lambda v: v["t0"])
    for v in vz:
        v["_s0"], v["_s1"], v["_nota"], v["_mexeu"] = novos.get(v["id"], v["s0"]), v["s1"], [], set()
    return C.aplicar(edl, vz)[0]


def test_abertura_nunca_fica_preta_quando_a_primeira_fala_volta():
    e = _edl()
    n = _aplicar(e, {"B1.0.0": 78.11})
    assert not buracos_sem_plano(n)
    p, v = n["planos"][0], n["voz"][0]
    assert p["t0"] == 0.0 and v["t0"] == 0.0
    assert p["s0"] == pytest.approx(v["s0"], abs=0.01)                       # boca e som continuam juntos
    assert n["motion"][0]["de"] == 0.0 and n["sfx"][0]["t"] == 0.0 and n["trilha"]["faixas"][0]["entra_em"] == 0.0
    assert n["sfx"][1]["t"] > 3.0 and n["legendas"]["palavras"][0][0] == pytest.approx(1.59, abs=0.02)   # a legenda anda com a fala


def test_plano_de_cobertura_na_abertura_estica_o_take_para_tras():
    e = _edl()
    e["planos"][0].update(fonte="C09", s0=10.0)
    n = _aplicar(e, {"B1.0.0": 78.11})
    assert n["planos"][0]["t0"] == 0.0 and n["planos"][0]["s0"] == pytest.approx(10.0 - 1.39, abs=0.02)
    e["planos"][0]["s0"] = 0.4
    assert _aplicar(e, {"B1.0.0": 78.11})["planos"][0]["s0"] == 0.0


def test_sem_mudanca_na_ponta_nada_anda():
    e = _edl()
    n = _aplicar(e, {})
    assert n["planos"] == e["planos"] and n["voz"][0]["t0"] == e["voz"][0]["t0"] and n["legendas"] == e["legendas"]


def test_ponta_medida_como_de_outra_pessoa_ja_nasce_firme():
    e = _edl()
    e["origem"]["cortes_vale"] = {"outras": [{"fala": "F03.11", "ponta": "inicio", "s": 79.6}, {"fala": "F03.13", "ponta": "fim", "s": 90.0}]}
    assert CL.pontas_firmes(e) == {"B1.0.0": {"s0": 79.7}}                   # a segunda está longe do corte medido: não vale
    CL.firmar_ponta(e, "B1.1.0", "s1", 86.5)
    assert CL.pontas_firmes(e) == {"B1.0.0": {"s0": 79.7}, "B1.1.0": {"s1": 86.5}}


def test_preparar_som_nao_leva_a_ponta_por_cima_da_outra_pessoa(monkeypatch):
    from motor.etapas.montagem import audio as AUDIO
    e = _edl()
    e["origem"]["cortes_vale"] = {"outras": [{"fala": "F03.11", "ponta": "inicio", "s": 79.6}]}
    pedidos = []

    def ajustar(edl, fontes, cfg=None, *, forcar=None, **k):
        pedidos.append(forcar)
        if not forcar:
            novo = _aplicar(edl, {"B1.0.0": 78.11})
            edl.clear()
            edl.update(novo)
        return {"mexidas": 1}
    monkeypatch.setattr(AUDIO.CORTES, "ajustar_edl", ajustar)
    AUDIO.preparar_som(e, None, None, sincronizar=lambda *a: None)
    assert e["voz"][0]["s0"] == 79.7 and pedidos == [None, {"B1.0.0": {"s0": 79.7}}]


def test_conserto_parte_da_edicao_que_o_portao_ouviu(monkeypatch):
    from motor.etapas.montagem import audio as AUDIO
    e = _edl()
    antes = copy.deepcopy(e)

    def som(edl, fontes, cfg=None, **k):
        edl["duracao"] = 7.39
    monkeypatch.setattr(AUDIO, "preparar_som", som)
    assert CL.como_o_portao_ouviu(e, object())["duracao"] == 7.39 and e == antes
    assert CL.como_o_portao_ouviu(e, None) is e
    e["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(e["voz"])}
    assert CL.como_o_portao_ouviu(e, object()) is e                          # já ajustada: a mesma


@pytest.mark.parametrize("pal,quer", [
    ([[1.0, 1.4, "por", 0.9], [1.5, 2.0, "34", 0.9], [2.0, 2.8, ",99kg", 0.63]], ["por", "34,99/kg"]),
    ([[1.0, 1.4, "leva", 0.9], [1.5, 2.0, "2", 0.9], [2.0, 2.8, ",5kg.", 0.7]], ["leva", "2,5kg"]),
    ([[1.5, 2.0, "R$34", 0.9], [2.0, 2.8, ",99", 0.7]], ["R$34,99"]),
    ([[1.5, 2.0, "34", 0.9], [2.0, 2.8, "99kg", 0.7]], ["34", "99kg"]),       # sem a vírgula da transcrição não adivinha aqui
    ([[1.5, 2.0, "34", 0.9], [4.0, 4.8, ",99kg", 0.7]], ["34", ",99kg"]),     # longe demais: não é o mesmo número
    ([[1.5, 2.0, "34", 0.9], [2.0, 2.2, ",e", 0.7]], ["34", ",e"]),
])
def test_numero_partido_vira_um_so(pal, quer):
    copia = copy.deepcopy(pal)
    r = LP.juntar_numeros(pal)
    assert [p[2] for p in r] == quer and pal == copia
    if len(r) < len(pal):
        assert r[-1][1] == pal[-1][1] and r[-1][3] == min(pal[-1][3], pal[-2][3])


def test_conserto_nunca_deixa_meio_preco_na_legenda():
    e = {"legendas": {"palavras": [[22.0, 22.2, "por", 0], [22.329, 22.921, "34", 1], [22.921, 23.763, "99kg", 0], [24.1, 24.3, "Para", 0]]}}
    n, notas = LP.corrigir_legenda(e, [{"i": 2, "t0": 22.92, "texto": "99kg", "forma": None}])
    assert [w[2] for w in n["legendas"]["palavras"]] == ["por", "34,99/kg", "Para"] and "um número só" in notas[0]
    assert n["legendas"]["palavras"][1][:2] == [22.329, 23.763]


def test_corte_da_transicao_anda_com_o_filme():
    e = _edl()
    e["motion"].append({"id": "trans_B1", "modelo": "transicao", "de": 4.0, "ate": 4.4, "props": {"tipo": "mascara", "corte": 4.2, "kit_de": 4.0, "kit_ate": 4.4}})
    m = _aplicar(e, {"B1.0.0": 78.11})["motion"][1]
    assert m["de"] < m["props"]["corte"] < m["ate"] and m["props"]["corte"] == pytest.approx(5.59, abs=0.02)
    assert m["props"]["kit_de"] == m["de"] and m["props"]["kit_ate"] == m["ate"]


def test_transicao_gravada_com_corte_fora_volta_para_o_corte_do_plano():
    e = {"planos": [{"t0": 0.0}, {"t0": 26.3}], "motion": [
        {"id": "a", "modelo": "transicao", "de": 26.06, "ate": 26.46, "props": {"corte": 27.6}},
        {"id": "b", "modelo": "transicao", "de": 10.0, "ate": 10.4, "props": {"corte": 12.0}},
        {"id": "c", "modelo": "transicao", "de": 5.0, "ate": 5.4, "props": {"corte": 5.1}},
        {"id": "d", "modelo": "rotulo", "de": 5.0, "ate": 5.4, "props": {"corte": 50}}]}
    assert C.acertar_transicoes(e) == ["a", "b"]
    assert [m["props"]["corte"] for m in e["motion"]] == [26.3, 10.2, 5.1, 50]


def test_nome_de_cor_nao_vira_texto_na_tela():
    from motor.etapas.resolvedor import nome_de_ajuste
    assert nome_de_ajuste("vermelho", ["eu indicaria contra filé"]) and nome_de_ajuste("Vermelha", []) and nome_de_ajuste("#FF2A00", [])
    assert not nome_de_ajuste("vermelho", ["o carro vermelho chegou"])
    assert not nome_de_ajuste("CARNE VERMELHA", []) and not nome_de_ajuste("PARRILLA", []) and not nome_de_ajuste("", []) and not nome_de_ajuste("71", [])


def test_a_mesma_fala_no_gancho_e_no_corpo_marca_so_a_ponta_medida():
    e = _edl()
    e["voz"].append({**e["voz"][1], "id": "B5.1.0", "fala": "F03.11", "s0": 78.2, "s1": 79.0, "t0": 5.3, "t1": 6.0})
    e["origem"]["cortes_vale"] = {"outras": [{"fala": "F03.11", "ponta": "inicio", "s": 79.6}]}
    assert CL.pontas_firmes(e) == {"B1.0.0": {"s0": 79.7}}


def test_contraste_nao_mede_a_palavra_grande_no_lugar_da_legenda():
    from types import SimpleNamespace as N
    from motor.etapas.qa import legenda_contraste as LC
    edl = {"legendas": {"y": 0.74, "palavras": [[6.5, 6.9, "mercado"]]},
           "motion": [{"id": "x", "modelo": "palavra_cores", "de": 6.26, "ate": 7.56}, {"id": "r", "modelo": "rotulo", "de": 9.0, "ate": 10.0}]}
    c = N(edl=edl, H=1920)
    assert LC._faixa(c, 7.27) == (-1, -1) and LC._faixa(c, 8.0) is None and LC._faixa(c, 9.5) != (-1, -1)


FONTE_C05 = [[46.75, 46.99, "contra", 0.79], [47.04, 47.31, "filé.", 0.98], [47.34, 47.57, "Contra", 0.9], [47.57, 47.76, "filé", 1.0], [47.76, 47.8, "é", 0.97],
             [55.14, 55.35, "Free", 0.27], [55.35, 55.61, "Boy,", 0.36], [55.61, 55.93, "a", 0.91], [55.93, 56.09, "linha", 0.78],
             [57.84, 58.09, "linha", 0.98], [58.58, 59.02, "top,", 0.83], [58.78, 59.1, "uma", 0.24], [59.38, 59.65, "linha", 0.97]]


def _t(pal):
    return [p[2] for p in pal]


def test_sobra_da_frase_vizinha_nao_vai_para_a_legenda():
    f = FONTE_C05
    assert _t(LP.sem_sobra_da_ponta(f[1:5], f)) == ["Contra", "filé", "é"]
    assert _t(LP.sem_sobra_da_ponta(f[6:9], f)) == ["a", "linha"]
    assert _t(LP.sem_sobra_da_ponta(f[9:12], f)) == ["linha", "top,"]
    assert _t(LP.sem_sobra_da_ponta(f[10:12], f)) == ["top,"]
    assert _t(LP.sem_sobra_da_ponta(f[5:7], f)) == ["Free", "Boy,"] and _t(LP.sem_sobra_da_ponta(f[6:7], f)) == ["Boy,"]   # nunca vazia
    g = [[1.0, 1.4, "acabou.", 0.9], [1.45, 1.8, "Então,", 0.9], [1.9, 2.1, "vem", 0.9], [2.1, 2.4, "cá", 0.9], [3.5, 3.9, "Depois", 0.9]]
    assert LP.sem_sobra_da_ponta(g[1:4], g) == g[1:4]                                   # começo de frase de verdade fica
    assert LP.sem_sobra_da_ponta(g[1:4], []) == g[1:4]


def test_limpar_sobras_na_legenda_gravada():
    e = {"voz": [{"id": "B4.2.0", "fonte": "C05", "s0": 55.35, "s1": 56.2, "t0": 32.36, "t1": 33.21, "vel": 1.0}],
         "legendas": {"palavras": [[20.0, 20.3, "Boy", 0], [32.36, 32.62, "Boy", 0], [32.62, 32.94, "a", 0], [32.94, 33.1, "linha", 0]]}}
    assert len(LP.limpar_sobras(e, {"C05": FONTE_C05})) == 1
    assert [w[:1] + w[2:3] for w in e["legendas"]["palavras"]] == [[20.0, "Boy"], [32.62, "a"], [32.94, "linha"]]
    assert LP.limpar_sobras(e, {"C05": FONTE_C05}) == []


def test_efeito_repetido_e_transicao_com_texto_cortado_saem():
    e = {"efeitos": [{"id": "a", "tipo": "texto_objeto", "texto": "PEGA MARIDO", "de": 0.1, "ate": 1.93}, {"id": "b", "tipo": "texto_objeto", "texto": "Pega Marido", "de": 0.1, "ate": 1.9},
                     {"id": "c", "tipo": "texto_objeto", "texto": "PEGA MARIDO", "de": 40.0, "ate": 42.0}],
         "origem": {"itens_pedido": [{"id": "i1", "ref": "a"}, {"id": "i2", "ref": "b"}]},
         "motion": [{"id": "t", "modelo": "palavra_tela", "de": 1, "ate": 2, "props": {"texto": "SÓ AQUI NO SMART SUPER KAL"}},
                    {"id": "h1", "modelo": "transicao", "de": 1, "ate": 2, "props": {"hf": "x", "texto": "SÓ AQUI NO SMART SUPER K"}},
                    {"id": "h2", "modelo": "transicao", "de": 1, "ate": 2, "props": {"hf": "x", "texto": "SÓ AQUI"}},
                    {"id": "h3", "modelo": "transicao", "de": 1, "ate": 2, "props": {"tipo": "whip"}}]}
    assert C.tirar_repetidos(e) == ["b", "h1"]
    assert [x["id"] for x in e["efeitos"]] == ["a", "c"] and [m["id"] for m in e["motion"]] == ["t", "h2", "h3"]
    assert C.tirar_repetidos(e) == [] and [i["id"] for i in e["origem"]["itens_pedido"]] == ["i1"]


def test_cifrao_fica_na_legenda():
    from motor.etapas.resolvedor import _limpa
    assert _limpa("R$") == "R$" and _limpa("R$,") == "R$" and _limpa("R$39,99.") == "R$ 39,99" and _limpa("r$ 5") == "R$ 5"
    assert _limpa("«Reais»,") == "Reais" and _limpa("R") == "R" and _limpa("39,99.") == "39,99"
    assert CL._palavra_limpa("R$,") == "R$" and CL._palavra_limpa("casa.") == "casa"


# ---------------------------------------------------------------- 21/12: preço inteiro na legenda (batida de loja, filme 1)
def test_preco_partido_e_r_solto_viram_o_preco_inteiro_na_legenda():
    from motor.etapas.qa import legenda_palavras as LP
    pal = [[9.4, 9.7, "hoje", 0], [14.67, 15.41, "R", 0], [15.41, 15.72, "49,00", 1], [16.0, 16.3, "Chega", 0],
           [19.2, 19.35, "R", 0], [19.35, 19.9, "2,99", 1], [34.0, 34.5, "Fugini", 0],
           [35.09, 35.32, "2", 1], [35.80, 36.83, "99", 0], [36.9, 37.2, "reais", 0]]
    out = LP.acertar_precos(pal)
    assert [p[2] for p in out] == ["hoje", "R$ 49,00", "Chega", "R$ 2,99", "Fugini", "2,99", "reais"]
    assert out[1][:2] == [14.67, 15.72] and out[5][3] == 1                # colados: o tempo cobre os dois pedaços
    assert out[5][:2] == [35.80, 36.83]                                   # separados por uma pausa: o tempo do pedaço final
    assert pal[1][2] == "R"                                                                       # a lista de entrada não muda
    e = {"legendas": {"palavras": [list(p) for p in pal]}}
    notas = LP.acertar_precos_no_edl(e)
    assert len(notas) == 3 and "R$ 49,00" in notas[0] and len(e["legendas"]["palavras"]) == 7
    assert LP.acertar_precos_no_edl(e) == []                                                      # de novo: nada a fazer


def test_numeros_que_nao_sao_preco_ficam_como_estao():
    from motor.etapas.qa import legenda_palavras as LP
    for pal in ([[1.0, 1.2, "10", 0], [1.3, 1.5, "30", 0], [1.6, 1.9, "pessoas", 0]],            # sem marca de preço nem centavos de etiqueta
                [[1.0, 1.2, "2", 0], [3.0, 3.2, "99", 0], [3.3, 3.6, "reais", 0]],                # longe no tempo
                [[1.0, 1.2, "R", 0], [3.0, 3.2, "49,00", 0]],                                     # «R» longe do preço
                [[1.0, 1.2, "em", 0], [1.3, 1.5, "2024", 0], [1.6, 1.8, "15", 0]],
                [[1.0, 1.3, "R$ 34,99/kg", 1]]):
        assert [p[2] for p in LP.acertar_precos(pal)] == [p[2] for p in pal], pal
    assert [p[2] for p in LP.acertar_precos([[1.0, 1.2, "12", 0], [1.25, 1.5, "99", 0]])] == ["12,99"]      # centavos de etiqueta


def test_preco_juntado_entre_duas_pecas_de_voz_cabe_numa_peca():
    """22/12 (batida de loja, filme 1): «2» no fim de uma peça e «99» no começo da outra; a palavra juntada ia de 35,1 a 36,8 s e a
    conferência legenda_x_fala a deu como «fora de qualquer fala». O tempo dela passa a caber numa peça só."""
    from motor.etapas.qa import legenda_palavras as LP
    voz = [{"t0": 32.2, "t1": 35.35}, {"t0": 35.75, "t1": 45.5}]
    pal = [[34.6, 34.9, "Fugini", 0], [35.0951, 35.3201, "2", 1], [35.8081, 36.832, "99", 0], [36.854, 37.11, "reais", 1]]
    out = LP.acertar_precos(pal, voz)
    assert [p[2] for p in out] == ["Fugini", "2,99", "reais"]
    t0, t1 = out[1][0], out[1][1]
    assert any(v["t0"] - 0.15 <= t0 and t1 <= v["t1"] + 0.15 for v in voz), (t0, t1)          # a regra da legenda_x_fala
    assert (t0, t1) == (35.8081, 36.832)                                                      # quando o preço termina de ser dito
    mesma = LP.acertar_precos([[10.0, 10.2, "R", 0], [10.2, 10.6, "49,00", 1]], [{"t0": 9.0, "t1": 12.0}])
    assert mesma[0][:3] == [10.0, 10.6, "R$ 49,00"]                                           # na mesma peça: o tempo dos dois
    sem_voz = LP.acertar_precos([[10.0, 10.2, "2", 0], [10.7, 11.0, "99", 0], [11.05, 11.3, "reais", 0]])
    assert sem_voz[0][:3] == [10.7, 11.0, "2,99"]
    e = {"voz": voz, "legendas": {"palavras": [list(p) for p in pal]}}
    LP.acertar_precos_no_edl(e)
    assert e["legendas"]["palavras"][1][:3] == [35.8081, 36.832, "2,99"]


def test_palavra_da_legenda_fora_de_qualquer_fala_tem_conserto_local():
    """22/12 (batida de loja, filme 1, v9): «2,99» ia de 35,1 a 36,8 s, do fim de uma fala ao começo da outra. A conferência de áudio
    barrou (legenda_x_fala) e a volta era uma direção nova inteira."""
    from motor.etapas import conserto_local as CL
    voz = [{"id": "V1", "fonte": "C01", "t0": 32.2, "t1": 35.35, "s0": 0.0, "s1": 3.15, "vel": 1.0},
           {"id": "V2", "fonte": "C01", "t0": 35.75, "t1": 45.5, "s0": 10.0, "s1": 19.75, "vel": 1.0}]
    pal = [[34.6, 34.9, "Fugini", 0], [35.0951, 36.832, "2,99", 1], [36.854, 37.11, "reais", 1], [50.0, 50.3, "perdida", 0]]
    edl = {"voz": voz, "legendas": {"palavras": [list(p) for p in pal]}, "planos": [], "motion": [], "origem": {}}
    notas = CL.encaixar_legenda_na_voz(edl)
    out = edl["legendas"]["palavras"]
    assert [p[2] for p in out] == ["Fugini", "2,99", "reais"] and len(notas) == 2                # a sem fala por baixo sai
    assert out[1][:2] == [35.75, 36.832]                                                         # na peça que mais a cobre
    assert all(any(v["t0"] - 0.15 <= w[0] and w[1] <= v["t1"] + 0.15 for v in voz) for w in out)  # a regra da conferência
    assert CL.encaixar_legenda_na_voz(edl) == []                                                 # de novo: nada a fazer
    qa = {"aprovado": False, "checagens": [{"id": "legenda_x_fala", "ok": False, "bloqueia": True,
                                            "valor": {"palavras_legenda": 4, "fora_da_voz": ["2,99"], "recall": 0.61}}]}
    edl2 = {"voz": voz, "legendas": {"palavras": [list(p) for p in pal[:3]]}, "planos": [], "motion": [], "origem": {}}
    novo, feitos, restantes = CL.consertar(edl2, qa)
    assert restantes == [] and any("passa a caber na fala dela" in f for f in feitos)
    qa3 = {"aprovado": False, "checagens": [{"id": "legenda_x_fala", "ok": False, "bloqueia": True, "valor": {"fora_da_voz": [], "recall": 0.2}}]}
    assert CL.consertar(edl2, qa3)[2] == ["legenda_x_fala"]                                      # outro motivo: não é deste conserto
