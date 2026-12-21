"""17/12 (onda 11, frente A2): o conceito do pedido item a item. A direção grava em origem.itens_pedido o que tem de aparecer; a
conferência pedido_atendido confere cada item no EDL e com o olho de IA (provedor falso aqui) e SEGURA o que falta; o conserto
local põe o efeito que falta antes de voltar ao diretor; o custo da visão vai para o livro de gastos com a versão."""
import copy
import json
import pathlib
from types import SimpleNamespace

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor import itens_pedido as IP
from motor.etapas import conserto_local as CL
from motor.etapas.qa import olho_ia
from motor.etapas.qa import pedido_atendido as PA


# ------------------------------------------------------------------ itens a partir da direção
def _rastro():
    return [
        {"bloco": "B1", "tipo": "janela_tela", "entrou": True, "de": 1.0, "ate": 5.0, "plano": "P1", "id": "ef_B1_0",
         "spec": {"tipo": "janela_tela", "momento": "M02.1", "dur": 4}},
        {"bloco": "B2", "tipo": "texto_objeto", "entrou": True, "de": 7.0, "ate": 9.6, "plano": "P3", "id": "ef_B2_0",
         "spec": {"tipo": "texto_objeto", "texto": "o que eu ouço", "sentido": "entra", "ancora": "orelha_dir"}},
        {"bloco": "B2", "tipo": "texto_atras", "entrou": False, "motivo": "o plano tem só 0,8 s a partir da palavra",
         "spec": {"tipo": "texto_atras", "texto": "a linha"}},
    ]


def test_itens_da_direcao_ligam_ao_efeito_e_o_resto_vira_item_sozinho():
    d = {"itens_pedido": [
        {"id": "janela_loja", "descricao": "a janela atrás do Marcos vira tela com a loja", "efeito": "janela_tela"},
        {"descricao": "palavras saem do microfone", "efeito": "texto_objeto", "bloco": "B9"},     # bloco errado: não liga
        {"descricao": "o Marcos olha para a câmera", "efeito": None},
    ]}
    itens = IP.itens_do_pedido(d, _rastro())
    por = {i["id"]: i for i in itens}
    j = por["janela_loja"]
    assert j["ref"] == "ef_B1_0" and j["quando"] == [1.0, 5.0] and j["entrou"] is True and j["spec"]["momento"] == "M02.1"
    mic = next(i for i in itens if i["descricao"].startswith("palavras saem"))
    assert mic["entrou"] is False and "não o pôs" in mic["motivo"]
    so = next(i for i in itens if i["descricao"].startswith("o Marcos olha"))
    assert so["efeito"] is None and so["ref"] is None
    # o texto_objeto e o texto_atras que nenhum item citou viram item sozinhos, com o motivo de quem ficou de fora
    auto = [i for i in itens if i["id"].startswith("efeito_")]
    assert {a["efeito"] for a in auto} == {"texto_objeto", "texto_atras"}
    fone = next(a for a in auto if a["efeito"] == "texto_objeto")
    assert "concha do fone" in fone["descricao"] and fone["ref"] == "ef_B2_0"
    atras = next(a for a in auto if a["efeito"] == "texto_atras")
    assert atras["entrou"] is False and "0,8 s" in atras["motivo"]
    assert len({i["id"] for i in itens}) == len(itens)


def test_direcao_com_itens_pedido_valida_no_esquema():
    d = copy.deepcopy(direcao())
    d["itens_pedido"] = [{"id": "janela", "descricao": "a janela vira tela", "efeito": "janela_tela", "bloco": "B1",
                          "verificar": "a loja passando na janela"}]
    assert validar.erros("direcao", d) == []
    d["itens_pedido"][0]["efeito"] = "holograma"
    assert validar.erros("direcao", d)


@pytest.fixture()
def base2():
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a1 = analise()
    a2 = analise(aid="a002", nome="20261118_110000.mov", falas=[(1.0, "olha só")], dur=20.0, falante="RUAN")
    a2["visao"]["momentos"] = [{"t0": 2.0, "t1": 12.0, "tipo": "loja", "desc": "loja cheia", "nota": 5}]
    cat, _ = catalogo.montar([a1, a2], {"texto": "reel"}, "p_t")
    return [a1, a2], cat, Loja()


def test_resolvedor_grava_itens_pedido_no_edl(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    clipe_b = next(c for c in cat["clipes"] if any(m["tipo"] == "loja" for m in c["momentos"]))
    mom = next(m["id"] for m in clipe_b["momentos"] if m["tipo"] == "loja")
    d = copy.deepcopy(direcao())
    d["blocos"][0]["efeitos"] = [{"tipo": "janela_tela", "momento": mom, "dur": 3.0},
                                 {"tipo": "texto_objeto", "texto": "a linha vira filme", "sentido": "sai", "ancora": "boca"}]
    d["itens_pedido"] = [{"id": "janela_loja", "descricao": "a janela atrás vira tela com a loja", "efeito": "janela_tela"}]
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert validar.erros("edl", edl) == []
    itens = edl["origem"]["itens_pedido"]
    j = next(i for i in itens if i["id"] == "janela_loja")
    ef = next(e for e in edl["efeitos"] if e["tipo"] == "janela_tela")
    assert j["ref"] == ef["id"] and j["quando"] == [ef["de"], ef["ate"]]
    assert any(i["efeito"] == "texto_objeto" and i["ref"] for i in itens)
    # na conferência pelo EDL (sem olho) tudo está no filme
    assert {x["estado"] for x in PA.conferir_itens_edl(edl)} == {"no_edl"}


# ------------------------------------------------------------------ conferência pelo EDL
def _edl_base():
    return {
        "projeto": "p_t", "duracao": 20.0,
        "voz": [{"id": "V1", "fala": "F01.1", "bloco": "B1", "fonte": "a", "t0": 0.0, "t1": 8.0},
                {"id": "V2", "fala": "F02.1", "bloco": "B2", "fonte": "a", "t0": 8.0, "t1": 16.0}],
        "planos": [{"id": "P1", "fonte": "a", "t0": 0.0, "t1": 8.0}, {"id": "P2", "fonte": "b", "t0": 8.0, "t1": 10.0},
                   {"id": "P3", "fonte": "a", "t0": 10.0, "t1": 16.0}],
        "motion": [{"id": "gancho", "modelo": "gancho_x", "de": 0.0, "ate": 2.0, "props": {"linhas": ["OI"]}}],
        "efeitos": [{"id": "ef_B1_0", "tipo": "janela_tela", "bloco": "B1", "de": 1.0, "ate": 5.0, "plano": "P1", "rastrear": True,
                     "conteudo": {"fonte": "b", "s0": 2.0}, "quad": None}],
        "origem": {"itens_pedido": [
            {"id": "janela", "descricao": "a janela vira tela com a loja", "efeito": "janela_tela", "bloco": "B1",
             "ref": "ef_B1_0", "quando": [1.0, 5.0], "entrou": True, "verificar": "a loja passando na janela"},
            {"id": "microfone", "descricao": "palavras saem do microfone", "efeito": "texto_objeto", "bloco": "B2",
             "ref": None, "quando": None, "entrou": False, "motivo": "nenhum plano com 1,2 s livres",
             "spec": {"tipo": "texto_objeto", "texto": "vira filme", "sentido": "sai", "ancora": "boca"}},
        ]},
    }


def test_edl_acusa_efeito_que_nao_entrou_e_o_que_a_montagem_nao_fez():
    edl = _edl_base()
    ls = {x["id"]: x for x in PA.conferir_itens_edl(edl)}
    assert ls["janela"]["estado"] == "no_edl"
    assert ls["microfone"]["estado"] == "nao_atendido" and "não entrou" in ls["microfone"]["motivo"]
    mont = {"composicao": {"efeitos": [{"id": "ef_B1_0", "tipo": "janela_tela", "feito": False, "decisao": "janela não achada"}]}}
    ls = {x["id"]: x for x in PA.conferir_itens_edl(edl, mont)}
    assert ls["janela"]["estado"] == "nao_atendido" and "janela não achada" in ls["janela"]["motivo"]
    e2 = copy.deepcopy(edl)
    e2["efeitos"] = []
    assert {x["id"]: x for x in PA.conferir_itens_edl(e2)}["janela"]["motivo"].startswith("o efeito sumiu")
    e3 = copy.deepcopy(edl)
    e3["efeitos"][0].update(de=12.0, ate=15.0)
    assert "fora do tempo" in {x["id"]: x for x in PA.conferir_itens_edl(e3)}["janela"]["motivo"]


# ------------------------------------------------------------------ conferência com o olho de IA (provedor falso)
class _Cfg:
    def __init__(self, dados):
        self.dados = str(dados)
        self.cerebro = "teste"
        self.modelo_direcao = "claude-teste"


def _conf(tmp_path, edl, montagem=None, ja_reprovou=False):
    final = tmp_path / "final.mp4"
    final.write_bytes(b"filme falso " + json.dumps(edl.get("origem"), sort_keys=True).encode())
    evid = tmp_path / "evid"
    evid.mkdir(exist_ok=True)
    salvos = []

    def salvar_quadro(img, nome):
        (evid / nome).write_bytes(b"x")
        salvos.append(nome)
        return nome
    return SimpleNamespace(edl=edl, cfg=_Cfg(tmp_path), final=final, contexto={"pedidos": [], "versao": "v7"}, montagem=montagem or {},
                           quadro=lambda t: np.full((1920, 1080, 3), 90, np.uint8), salvar_quadro=salvar_quadro,
                           ja_reprovou=ja_reprovou, evid=evid, _salvos=salvos)


@pytest.fixture()
def visao(monkeypatch):
    """Provedor de visão falso: responde o que o teste pôs em `respostas` e conta as chamadas."""
    estado = {"respostas": {}, "chamadas": 0, "imagens": 0, "texto": ""}

    def perguntar(prov, cfg, imagens, texto):
        estado["chamadas"] += 1
        estado["imagens"] = len(imagens)
        estado["texto"] = texto
        return ({"itens": [{"id": k, **v} for k, v in estado["respostas"].items()]},
                {"modelo": "claude-teste", "entrada": 4000, "saida": 300, "custo_usd": 0.021})
    monkeypatch.setattr(PA, "revisores_visao", lambda cfg: ["anthropic"])
    monkeypatch.setattr(PA, "perguntar_itens", perguntar)
    monkeypatch.setattr(olho_ia, "custo_previsto", lambda prov, modelo, entrada, saida=5000: 0.02)
    monkeypatch.delenv("EDITOR_REVISAO_IA", raising=False)
    monkeypatch.delenv("EDITOR_PEDIDO_OLHO", raising=False)
    return estado


def _so_janela(edl):
    edl["origem"]["itens_pedido"] = edl["origem"]["itens_pedido"][:1]
    return edl


def test_olho_confirma_o_item_e_o_gasto_vai_para_o_livro_com_a_versao(tmp_path, visao):
    edl = _so_janela(_edl_base())
    visao["respostas"] = {"janela": {"atendido": True, "confianca": 0.92, "justificativa": "a janela mostra a loja"}}
    r = PA.checar(_conf(tmp_path, edl))
    assert r["ok"] is True
    item = r["valor"]["conceito"][0]
    assert item["estado"] == "atendido" and item["por"] == "olho" and "loja" in item["justificativa"]
    assert visao["chamadas"] == 1 and visao["imagens"] == PA.QUADROS_POR_ITEM and "ITEM janela" in visao["texto"]
    linhas = [json.loads(x) for x in (tmp_path / "gastos.jsonl").read_text().splitlines()]
    assert linhas and linhas[-1]["o_que"] == "pedido_atendido_olho" and linhas[-1]["versao"] == "v7"
    assert linhas[-1]["custo_usd"] == pytest.approx(0.021) and linhas[-1]["projeto"] == "p_t"


def test_olho_diz_que_nao_aparece_e_segura_com_motivo_simples(tmp_path, visao):
    edl = _so_janela(_edl_base())
    visao["respostas"] = {"janela": {"atendido": False, "confianca": 0.85, "justificativa": "a janela continua branca, sem cena"}}
    c = _conf(tmp_path, edl)
    r = PA.checar(c)
    assert r["ok"] is False and r["bloqueia"] is True
    assert "NÃO atendido" in r["detalhe"] and "a janela vira tela" in r["detalhe"] and "continua branca" in r["detalhe"]
    assert r["evidencia"] and r["evidencia"][0].startswith("pedido_item_janela")


def test_olho_em_duvida_nao_segura(tmp_path, visao):
    edl = _so_janela(_edl_base())
    visao["respostas"] = {"janela": {"atendido": False, "confianca": 0.4, "justificativa": "talvez"}}
    r = PA.checar(_conf(tmp_path, edl))
    assert r["ok"] is False and r["bloqueia"] is False and r["valor"]["conceito"][0]["estado"] == "duvida"


def test_mesmo_filme_nao_paga_o_olho_duas_vezes(tmp_path, visao):
    edl = _so_janela(_edl_base())
    visao["respostas"] = {"janela": {"atendido": True, "confianca": 0.9, "justificativa": "ok"}}
    PA.checar(_conf(tmp_path, edl))
    r = PA.checar(_conf(tmp_path, edl))
    assert visao["chamadas"] == 1 and r["ok"] is True and r["valor"]["olho_conceito"]["reaproveitado"] is True


def test_item_que_falta_no_edl_segura_sem_gastar_e_sem_olho_fica_visto_no_edl(tmp_path, visao):
    edl = _edl_base()                                        # janela no EDL + microfone que não entrou
    visao["respostas"] = {"janela": {"atendido": True, "confianca": 0.9, "justificativa": "ok"}}
    r = PA.checar(_conf(tmp_path, edl))
    est = {x["id"]: x["estado"] for x in r["valor"]["conceito"]}
    assert est == {"janela": "atendido", "microfone": "nao_atendido"} and r["bloqueia"] is True
    assert "palavras saem do microfone" in r["detalhe"]
    # versão que já reprovou em outra checagem: não paga o olho; o item no EDL fica "visto no EDL" (não segura)
    visao["chamadas"] = 0
    r = PA.checar(_conf(tmp_path, _so_janela(_edl_base()), ja_reprovou=True))
    assert visao["chamadas"] == 0 and r["valor"]["conceito"][0]["estado"] == "visto_no_edl" and r["bloqueia"] is False


def test_sem_provedor_de_visao_o_item_nao_trava(tmp_path, monkeypatch):
    monkeypatch.setattr(PA, "revisores_visao", lambda cfg: [])
    r = PA.checar(_conf(tmp_path, _so_janela(_edl_base())))
    item = r["valor"]["conceito"][0]
    assert item["estado"] == "visto_no_edl" and "sem Claude e sem Gemini" in item["motivo"] and r["bloqueia"] is False


def test_falha_cobrada_do_provedor_registra_o_previsto(tmp_path, monkeypatch, visao):
    def quebra(prov, cfg, imagens, texto):
        raise RuntimeError("contrato inválido")
    monkeypatch.setattr(PA, "perguntar_itens", quebra)
    r = PA.checar(_conf(tmp_path, _so_janela(_edl_base())))
    assert r["valor"]["conceito"][0]["estado"] == "visto_no_edl"
    linhas = [json.loads(x) for x in (tmp_path / "gastos.jsonl").read_text().splitlines()]
    assert linhas[-1]["o_que"] == "pedido_atendido_olho_falhou" and linhas[-1]["estimado"] is True


def test_filme_sem_itens_pedido_nao_muda_a_conferencia(tmp_path, visao):
    edl = _edl_base()
    edl["origem"] = {}
    r = PA.checar(_conf(tmp_path, edl))
    assert r["ok"] is True and "conceito" not in r["valor"] and visao["chamadas"] == 0


# ------------------------------------------------------------------ conserto local
def _qa(valor):
    return {"checagens": [{"id": "pedido_atendido", "ok": False, "bloqueia": True, "valor": valor, "detalhe": "x"}]}


def test_conserto_poe_de_novo_o_efeito_que_ficou_de_fora():
    edl = _edl_base()
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), {"respostas": {}})
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": linhas}))
    assert rest == [] and any("posto de novo" in f for f in feitos)
    e = next(e for e in novo["efeitos"] if e["tipo"] == "texto_objeto")
    assert e["texto"] == "vira filme" and e["ancora"] == "boca" and e["plano"] in ("P1", "P3")
    assert e["ate"] - e["de"] >= CL.EFEITO_MIN_S
    it = next(i for i in novo["origem"]["itens_pedido"] if i["id"] == "microfone")
    assert it["ref"] == e["id"] and it["entrou"] is True
    assert {x["id"]: x["estado"] for x in PA.conferir_itens_edl(novo)}["microfone"] == "no_edl"
    assert edl["efeitos"][0]["id"] == "ef_B1_0" and len(edl["efeitos"]) == 1              # a entrada não muda


def test_conserto_reforca_uma_vez_o_que_o_olho_nao_viu_e_depois_cede_ao_diretor():
    edl = _so_janela(_edl_base())
    olho = {"respostas": {"janela": {"atendido": False, "confianca": 0.9, "justificativa": "não vejo a loja"}}}
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), olho)
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": linhas}))
    assert rest == [] and any("reforçado" in f for f in feitos)
    e = novo["efeitos"][0]
    assert e["brilho"] > 0.55 and e["ate"] > 5.0 and e["ate"] <= 8.0
    assert novo["origem"][CL.MEMORIA_PEDIDO] == {"ef_B1_0": 1}
    linhas2 = PA.julgar_itens(PA.conferir_itens_edl(novo), olho)
    novo2, feitos2, rest2 = CL.consertar(novo, _qa({"itens": [], "conceito": linhas2}))
    assert feitos2 == [] and rest2 == ["pedido_atendido"]
    assert "reforçado e o olho ainda não vê" in CL.DIAGNOSTICO["pedido_atendido"]


def test_conserto_nao_inventa_janela_e_itens_antigos_vao_ao_diretor():
    edl = _edl_base()
    edl["origem"]["itens_pedido"][1].update(efeito="janela_tela", spec={"tipo": "janela_tela", "momento": "M02.1"})
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), {"respostas": {}})
    _, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": linhas}))
    assert feitos == [] and rest == ["pedido_atendido"] and "diretor" in CL.DIAGNOSTICO["pedido_atendido"]
    velho = {"itens": [{"item": "sem_logo", "texto": "Sem logo", "estado": "nao_atendido"}], "conceito": []}
    _, feitos, rest = CL.consertar(_so_janela(_edl_base()), _qa(velho))
    assert rest == ["pedido_atendido"] and "Sem logo" in CL.DIAGNOSTICO["pedido_atendido"]


def test_tempos_do_item():
    assert PA.tempos_do_item({"quando": [2.0, 6.0]}, 20) == [3.6, 5.0]
    assert len(PA.tempos_do_item({"quando": None}, 20)) == 3
    assert pathlib.Path(PA.__file__).name == "pedido_atendido.py"


def test_item_sem_efeito_que_o_olho_nao_viu_fica_duvida_e_nao_segura():
    """Revisão da onda 11: item sem tempo marcado é olhado em 3 instantes soltos; "não vi" ali não prova que falta."""
    linhas = [{"id": "fachada", "descricao": "a fachada da loja aparece", "estado": "so_quadro", "quando": None}]
    olho = {"respostas": {"fachada": {"atendido": False, "confianca": 0.95, "justificativa": "não aparece"}}}
    y = PA.julgar_itens(linhas, olho)[0]
    assert y["estado"] == "duvida"


def test_efeito_fora_do_trecho_composto_nao_e_falha():
    edl = {"duracao": 10, "efeitos": [{"id": "ef_b1_0", "tipo": "texto_objeto", "de": 2.0, "ate": 4.0}],
           "origem": {"itens_pedido": [{"id": "i1", "descricao": "palavras saem", "efeito": "texto_objeto", "ref": "ef_b1_0",
                                        "quando": [2.0, 4.0], "entrou": True}]}}
    mont = {"composicao": {"efeitos": [{"id": "ef_b1_0", "feito": False, "decisao": "fora do trecho composto"}]}}
    assert PA.conferir_itens_edl(edl, mont)[0]["estado"] == "no_edl"


def test_item_reprovado_e_lido_3_vezes_e_vale_a_maioria(tmp_path, visao, monkeypatch):
    # 21/12 (prova 16): o olho deu 5/5, 2/5 e 3/5 com o mesmo EDL; o «não» passa por mais 2 leituras e vale a maioria
    edl = _so_janela(_edl_base())
    seq = iter([False, True, True])

    def perguntar(prov, cfg, imagens, texto):
        visao["chamadas"] += 1
        return ({"itens": [{"id": "janela", "atendido": next(seq), "confianca": 0.9, "justificativa": "x"}]},
                {"modelo": "m", "entrada": 1, "saida": 1, "custo_usd": 0.01})
    monkeypatch.setattr(PA, "perguntar_itens", perguntar)
    r = PA.checar(_conf(tmp_path, edl))
    assert visao["chamadas"] == 3 and r["valor"]["conceito"][0]["estado"] == "atendido"


def test_trecho_igual_herda_o_veredito_sem_chamar_o_olho(tmp_path, visao):
    edl = _so_janela(_edl_base())
    visao["respostas"] = {"janela": {"atendido": True, "confianca": 0.92, "justificativa": "a janela mostra a loja"}}
    PA.checar(_conf(tmp_path, edl))
    assert visao["chamadas"] == 1
    edl["origem"]["outra_coisa"] = 1                     # o filme final muda (outro arquivo), o trecho do item não
    edl["motion"][0]["props"]["linhas"] = ["OUTRO"]
    r = PA.checar(_conf(tmp_path, edl))
    assert visao["chamadas"] == 1 and r["valor"]["conceito"][0]["estado"] == "atendido"
    edl["efeitos"][0]["de"] = 1.5                        # o efeito mudou: o olho olha de novo
    edl["origem"]["itens_pedido"][0]["quando"] = [1.5, 5.0]
    PA.checar(_conf(tmp_path, edl))
    assert visao["chamadas"] == 2
