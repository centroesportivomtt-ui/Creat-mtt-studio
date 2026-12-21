"""Revisão da legenda pelo cérebro (21/12, filme do supermercado com áudio de loja): palavra ouvida errado COM certeza
(«Iperio», «gacha») que a régua de confiança não pega. Sem rede: cérebro falso com o método `leve`."""
import copy
import types

import pytest

from motor.etapas import conserto_local as CL
from motor.etapas import revisao_legenda as RL
from motor.etapas.qa import legenda_palavras as LP


def _edl():
    # V1 «Iperio é o seguinte» (C01 10..13 s -> filme 0..3 s); V2 «você gacha menos de 4 reais» (C01 20..24 s -> filme 3..7 s)
    v1 = [("Iperio", 0.1, 0.6), ("é", 0.6, 0.8), ("o", 0.8, 1.0), ("seguinte", 1.0, 1.6)]
    v2 = [("você", 3.1, 3.4), ("gacha", 3.4, 3.8), ("menos", 3.8, 4.2), ("de", 4.2, 4.3), ("4", 4.3, 4.6), ("reais", 4.6, 5.0)]
    pal = [[a, b, t, 1 if t == "Iperio" else 0] for t, a, b in v1 + v2]
    return {
        "versao": "2", "duracao": 7.0,
        "origem": {"marca": {"nome": "Super Kal", "slug": "super-kal"}, "avisos": []},
        "voz": [{"id": "V1", "fonte": "C01", "s0": 10.0, "s1": 13.0, "t0": 0.0, "t1": 3.0, "vel": 1.0, "texto": "Iperio é o seguinte"},
                {"id": "V2", "fonte": "C01", "s0": 20.0, "s1": 24.0, "t0": 3.0, "t1": 7.0, "vel": 1.0,
                 "texto": "você gacha menos de 4 reais"}],
        "motion": [{"id": "m1", "props": {"titulo": "Cerveja Império", "preco": "4,99"}}],
        "legendas": {"palavras": pal},
    }


def _fonte(edl, conf=0.93):
    """As palavras da análise da C01 (tempo da fonte), todas com confiança ALTA: a régua de confiança não pega nada."""
    out = []
    for w in edl["legendas"]["palavras"]:
        v = next(v for v in edl["voz"] if v["t0"] <= (w[0] + w[1]) / 2 <= v["t1"])
        out.append([round(v["s0"] + w[0] - v["t0"], 3), round(v["s0"] + w[1] - v["t0"], 3), w[2], conf])
    return {"C01": out}


def _textos(edl):
    return [w[2] for w in edl["legendas"]["palavras"]]


class CerebroFalso:
    nome = "gemini"

    def __init__(self, trocas=None, falha=None):
        self.trocas, self.falha, self.chamadas = trocas or [], falha, []

    def leve(self, *, tarefa, texto, esquema=None):
        self.chamadas.append({"tarefa": tarefa, "texto": texto, "esquema": esquema})
        if self.falha:
            raise self.falha
        return {"trocas": copy.deepcopy(self.trocas)}, {"custo_usd": 0.0004, "modelo": "gemini-falso", "entrada": 900, "saida": 40}


BOAS = [{"peca": "V1", "i": 0, "de": "Iperio", "para": "Império"}, {"peca": "V2", "i": 1, "de": "gacha", "para": "gasta"}]


def _rodar(edl, cer, tmp_path=None, **kw):
    pp = _fonte(edl)
    perg = (lambda i, t, e: cer.leve(tarefa=i, texto=t, esquema=e)[0]) if cer else None
    return RL.revisar(edl, pp, perguntar=perg, contexto=RL.contexto_do_edl(edl, kw.get("pedido")),
                      cache_dir=(tmp_path / "cache") if tmp_path else None)


def test_iperio_vira_imperio_e_gacha_vira_gasta(tmp_path):
    edl = _edl()
    tempos = [(w[0], w[1], w[3]) for w in edl["legendas"]["palavras"]]
    cer = CerebroFalso(BOAS)
    rel = _rodar(edl, cer, tmp_path)
    assert rel["estado"] == "revisada"
    assert _textos(edl) == ["Império", "é", "o", "seguinte", "você", "gasta", "menos", "de", "4", "reais"]
    assert [(w[0], w[1], w[3]) for w in edl["legendas"]["palavras"]] == tempos          # tempo e destaque não mudam
    reg = edl["origem"]["legenda_revisao"]
    assert [(r["de"], r["para"]) for r in reg] == [("Iperio", "Império"), ("gacha", "gasta")]
    assert reg[0]["t"] == 0.1 and reg[0]["fonte"] == "C01" and reg[0]["s"] == 10.1
    assert "legenda: «Iperio» virou «Império» (revisão do texto)" in edl["qa"]["riscos"]
    # o cérebro leu o contexto: a marca, a grafia da tela e as palavras numeradas
    txt = cer.chamadas[0]["texto"]
    assert "Super Kal" in txt and "Cerveja Império" in txt and "V1: 0:Iperio(0,93)" in txt
    assert "número, preço e medida não se tocam" in cer.chamadas[0]["tarefa"].lower()


def test_imperio_so_com_a_grafia_do_contexto():
    edl = _edl()
    edl["motion"] = []                                  # sem «Império» em lugar nenhum do contexto
    rel = _rodar(edl, CerebroFalso([BOAS[0]]))
    assert _textos(edl)[0] == "Iperio"
    assert rel["recusadas"] and "nem nome do projeto" in rel["recusadas"][0]["motivo"]
    # com a grafia no pedido do dono, passa
    edl2 = _edl()
    edl2["motion"] = []
    _rodar(edl2, CerebroFalso([BOAS[0]]), pedido={"texto": "anúncio da cerveja Império a 4,99"})
    assert _textos(edl2)[0] == "Império"


def test_preco_e_numero_intocados():
    edl = _edl()
    trocas = [{"peca": "V2", "i": 4, "de": "4", "para": "5"}, {"peca": "V2", "i": 5, "de": "reais", "para": "real"}]
    rel = _rodar(edl, CerebroFalso(trocas))
    assert _textos(edl)[-2:] == ["4", "reais"]
    assert rel["estado"] == "sem_mudanca" and len(rel["recusadas"]) == 2
    assert all("número" in r["motivo"] for r in rel["recusadas"])
    rel_t = _rodar(edl, CerebroFalso([{"peca": "V2", "i": 4, "de": "4", "para": ""}]))      # nem tirar o número
    assert _textos(edl)[-2:] == ["4", "reais"] and "número" in rel_t["recusadas"][0]["motivo"]
    # nem escrever número no lugar de palavra
    edl2 = _edl()
    rel2 = _rodar(edl2, CerebroFalso([{"peca": "V1", "i": 3, "de": "seguinte", "para": "7"}]))
    assert _textos(edl2)[3] == "seguinte" and rel2["recusadas"]


def test_troca_sem_semelhanca_recusada():
    edl = _edl()
    rel = _rodar(edl, CerebroFalso([{"peca": "V2", "i": 1, "de": "gacha", "para": "compra"}]))
    assert _textos(edl)[5] == "gacha"
    assert "não soa como" in rel["recusadas"][0]["motivo"]


def test_de_tem_de_ser_a_palavra_daquele_indice():
    edl = _edl()
    rel = _rodar(edl, CerebroFalso([{"peca": "V2", "i": 2, "de": "gacha", "para": "gasta"},
                                    {"peca": "V9", "i": 0, "de": "x", "para": "y"}]))
    assert _textos(edl)[5] == "gacha" and len(rel["recusadas"]) == 2


def test_resposta_que_mexe_em_mais_de_20_por_cento_e_descartada():
    edl = _edl()                                        # 10 palavras: teto de 2
    trocas = BOAS + [{"peca": "V1", "i": 3, "de": "seguinte", "para": "seguinte!"}]
    rel = _rodar(edl, CerebroFalso(trocas))
    assert rel["estado"] == "descartada"
    assert _textos(edl)[0] == "Iperio" and _textos(edl)[5] == "gacha"
    assert any("descartada" in a for a in edl["origem"]["avisos"])
    assert "legenda_revisao" not in edl["origem"]


def test_tirar_palavra_sem_sentido_mas_nunca_esvaziar_a_peca():
    edl = _edl()
    rel = _rodar(edl, CerebroFalso([{"peca": "V2", "i": 1, "de": "gacha", "para": ""}]))
    assert "gacha" not in _textos(edl) and len(_textos(edl)) == 9
    assert edl["origem"]["legenda_revisao"][0]["para"] == ""
    assert any("«gacha» saiu" in r for r in edl["qa"]["riscos"]) and rel["estado"] == "revisada"
    # peça de uma palavra só: tirar a única palavra é recusado
    edl2 = _edl()
    edl2["voz"].append({"id": "V3", "fonte": "C01", "s0": 30.0, "s1": 31.0, "t0": 7.0, "t1": 8.0, "vel": 1.0, "texto": "rota"})
    edl2["legendas"]["palavras"].append([7.1, 7.6, "rota", 0])
    pp = _fonte(edl2)
    rel2 = RL.revisar(edl2, pp, perguntar=lambda i, t, e: {"trocas": [{"peca": "V3", "i": 0, "de": "rota", "para": ""}]},
                      contexto=RL.contexto_do_edl(edl2))
    assert "rota" in _textos(edl2) and "sem legenda" in rel2["recusadas"][0]["motivo"]


def test_cerebro_que_falha_deixa_a_legenda_igual():
    edl = _edl()
    antes = copy.deepcopy(edl["legendas"])
    rel = _rodar(edl, CerebroFalso(falha=RuntimeError("cota do Gemini")))
    assert rel["estado"] == "falhou" and edl["legendas"] == antes
    assert any("não rodou" in a and "RuntimeError" in a for a in edl["origem"]["avisos"])
    # resposta fora do contrato: também fica igual
    edl2 = _edl()
    RL.revisar(edl2, _fonte(edl2), perguntar=lambda i, t, e: "não sei", contexto=RL.contexto_do_edl(edl2))
    assert edl2["legendas"] == antes and any("fora do contrato" in a for a in edl2["origem"]["avisos"])


def test_cache_evita_a_segunda_chamada_mesmo_com_as_pecas_renumeradas(tmp_path):
    cer = CerebroFalso(BOAS)
    e1 = _edl()
    _rodar(e1, cer, tmp_path)
    e2 = _edl()
    for v, novo in zip(e2["voz"], ("V7", "V8")):          # a versão seguinte renumerou as peças; as falas são as mesmas
        v["id"] = novo
    rel = _rodar(e2, cer, tmp_path)
    assert len(cer.chamadas) == 1 and rel["do_cache"]
    assert _textos(e2) == _textos(e1)
    # outra fala: outra chave, outra chamada
    e3 = _edl()
    e3["legendas"]["palavras"][3][2] = "seguinte,"
    _rodar(e3, cer, tmp_path)
    assert len(cer.chamadas) == 2


def test_a_conferencia_nao_desfaz_a_revisao():
    edl = _edl()
    pp = _fonte(edl)
    assert LP.problemas(edl, pp) == []                  # a régua de confiança não pega «Iperio» (0,93): é o defeito de hoje
    _rodar(edl, CerebroFalso(BOAS))
    mp = {x["texto"]: x for x in LP.mapear(edl, pp)}
    assert mp["Império"]["conf"] is None and mp["gasta"]["conf"] is None    # não casa mais com a análise (_par)
    assert LP.julgar("Império", None)[1] == "não veio da transcrição (vocabulário ou diretor)"
    assert LP.problemas(edl, pp) == []
    novo, notas = LP.corrigir_legenda(edl, LP.problemas(edl, pp))
    assert _textos(novo) == _textos(edl) and notas == []
    # nem com a segunda transcrição ouvindo «Iperio» com certeza no mesmo ponto
    seg = lambda fid, a, b: [[10.1, 10.6, "Iperio", 0.9]]  # noqa: E731
    assert LP.problemas(edl, pp, segunda=seg) == []


def test_conserto_que_refaz_a_legenda_da_peca_nao_traz_o_erro_de_volta():
    edl = _edl()
    pp = _fonte(edl)
    _rodar(edl, CerebroFalso(BOAS + []))
    # o conserto moveu o filme (a peça começa 0,5 s depois) e refaz a legenda da V1 a partir das palavras da fonte
    for w in edl["legendas"]["palavras"]:
        w[0], w[1] = round(w[0] + 0.5, 3), round(w[1] + 0.5, 3)
    v1 = edl["voz"][0]
    v1.update(t0=0.5, t1=3.5)
    fonte_v1 = [w for w in pp["C01"] if 10.0 <= w[0] < 13.0]
    CL._legenda_da_peca(edl, v1, fonte_v1, trocar=True, lex=LP.corpus(pp))
    assert "Iperio" not in _textos(edl) and _textos(edl).count("Império") == 1
    # palavra tirada pela revisão também não volta
    edl2 = _edl()
    pp2 = _fonte(edl2)
    _rodar(edl2, CerebroFalso([{"peca": "V2", "i": 1, "de": "gacha", "para": ""}]))
    fonte_v2 = [w for w in pp2["C01"] if 20.0 <= w[0] < 24.0]
    CL._legenda_da_peca(edl2, edl2["voz"][1], fonte_v2, trocar=True, lex=LP.corpus(pp2))
    assert "gacha" not in _textos(edl2) and "menos" in _textos(edl2)


def _ctx(tmp_path):
    return types.SimpleNamespace(cfg=types.SimpleNamespace(dados=tmp_path / "dados"), projeto="p_teste")


def test_no_edl_registra_o_gasto_e_usa_o_cache_do_disco(tmp_path, monkeypatch):
    from motor.cerebro import gastos
    livro = []
    monkeypatch.setattr(gastos, "registrar", lambda cfg, o_que, uso, **kw: livro.append((o_que, uso, kw)) or True)
    cer = CerebroFalso(BOAS)
    e1 = _edl()
    rel = RL.no_edl(_ctx(tmp_path), e1, palavras_por_fonte=_fonte(e1), cerebro=cer, versao="v3")
    assert rel["estado"] == "revisada" and _textos(e1)[0] == "Império"
    assert livro and livro[0][0] == "legenda_revisao" and livro[0][2]["servico"] == "google" and livro[0][2]["versao"] == "v3"
    assert list((tmp_path / "dados" / "cache" / "legenda_revisao").glob("*.json"))
    e2 = _edl()
    RL.no_edl(_ctx(tmp_path), e2, palavras_por_fonte=_fonte(e2), cerebro=cer, versao="v4")
    assert len(cer.chamadas) == 1 and len(livro) == 1 and _textos(e2)[0] == "Império"


def test_no_edl_cerebro_fixture_nao_pergunta_e_fontes_que_quebram_nao_derrubam(tmp_path):
    fix = CerebroFalso(BOAS)
    fix.nome = "fixture"
    e = _edl()
    antes = copy.deepcopy(e)
    RL.no_edl(_ctx(tmp_path), e, palavras_por_fonte=_fonte(e), cerebro=fix)
    assert fix.chamadas == [] and e == antes

    def quebra():
        raise OSError("sem disco")
    e2 = _edl()
    rel = RL.no_edl(_ctx(tmp_path), e2, fontes=quebra, cerebro=CerebroFalso(BOAS))
    assert rel["estado"] == "falhou" and _textos(e2)[0] == "Iperio"
    assert any("revisão da legenda" in a for a in e2["origem"]["avisos"])


def test_chave_de_desligar(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_LEGENDA_REVISAO", "0")
    cer = CerebroFalso(BOAS)
    e = _edl()
    assert RL.no_edl(_ctx(tmp_path), e, palavras_por_fonte=_fonte(e), cerebro=cer)["estado"] == "desligada"
    assert cer.chamadas == [] and _textos(e)[0] == "Iperio"


@pytest.mark.parametrize("de,para,passa", [("Iperio", "Império", True), ("gacha", "gasta", True),
                                           ("rota", "embora", False), ("Iperio,", "Império", True)])
def test_semelhanca_da_regua(de, para, passa):
    nomes = {"imperio"}
    assert (RL.julgar_troca(de, de, para, lex={}, nomes=nomes) is None) is passa


def test_troca_de_musica_herda_a_revisao_sem_chamar_o_cerebro(tmp_path):
    """A troca de música resolve as mesmas falas de novo (o tempo do filme pode andar até a batida): as trocas da versão de origem
    valem por fonte + tempo da fonte + palavra, sem cérebro (cerebro=False) e sem custo."""
    ant = _edl()
    _rodar(ant, CerebroFalso(BOAS))
    novo = _edl()
    for w in novo["legendas"]["palavras"]:                 # os cortes andaram 0,25 s
        w[0], w[1] = round(w[0] + 0.25, 3), round(w[1] + 0.25, 3)
    for v in novo["voz"]:
        v["t0"], v["t1"] = v["t0"] + 0.25, v["t1"] + 0.25
    cer = CerebroFalso(BOAS)
    rel = RL.no_edl(_ctx(tmp_path), novo, palavras_por_fonte=_fonte(_edl()), cerebro=False, edl_ant=ant)
    assert cer.chamadas == [] and rel["estado"] == "revisada"
    assert _textos(novo) == _textos(ant)
    assert [r["t"] for r in novo["origem"]["legenda_revisao"]] == [0.35, 3.65]
