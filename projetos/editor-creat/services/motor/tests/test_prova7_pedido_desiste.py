"""18/12 (prova 7, p_8edfdec0d1 v7->v8->v9): item do conceito sem saída local cedia a volta inteira ao diretor, os consertos de
imagem ficavam para depois e o diretor refazia o filme com os mesmos defeitos: laço pago sem fim. O diretor tenta o item uma vez;
voltando a falhar, o item sai da conta (não segura) e o conserto de imagem segue no próprio filme."""
import copy

from test_onda11_pedido_atendido import _edl_base, _qa, _so_janela

from motor.etapas import conserto_local as CL
from motor.etapas.qa import pedido_atendido as PA

MONT_SEM_JANELA = {"composicao": {"efeitos": [{"id": "ef_B1_0", "tipo": "janela_tela", "feito": False,
                                               "decisao": "nenhuma janela/tela achada no quadro"}]}}


def _linhas(edl, mont=MONT_SEM_JANELA):
    return PA.julgar_itens(PA.conferir_itens_edl(edl, mont), {"respostas": {}})


def test_sem_o_diretor_ter_tentado_o_item_ainda_cede_a_volta():
    edl = _so_janela(_edl_base())
    _, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert feitos == [] and rest == ["pedido_atendido"]


def test_o_diretor_ja_tentou_o_item_sai_do_filme_e_nao_segura_mais():
    edl = _so_janela(_edl_base())
    edl["origem"][CL.PEDIDO_AO_DIRETOR] = ["janela_tela"]
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert rest == [] and any("sai do filme" in f and "diretor já tentou" in f for f in feitos)
    assert all(e["id"] != "ef_B1_0" for e in novo.get("efeitos") or [])          # o efeito que a montagem não fez sai
    it = next(i for i in novo["origem"]["itens_pedido"] if i["id"] == "janela")
    assert it["desistido"]
    ls = {x["id"]: x for x in PA.julgar_itens(PA.conferir_itens_edl(novo), {"respostas": {}})}
    assert ls["janela"]["estado"] == "desistido" and ls["janela"]["motivo"].startswith("sai do filme")
    assert edl["efeitos"][0]["id"] == "ef_B1_0"                                    # a entrada não muda


def test_item_desistido_nao_vai_ao_olho_nem_segura(tmp_path):
    edl = _so_janela(_edl_base())
    edl["origem"]["itens_pedido"][0]["desistido"] = "nenhuma janela no quadro"
    cl = PA.conferir_itens_edl(edl)
    assert [x["estado"] for x in cl] == ["desistido"]
    jl = PA.julgar_itens(cl, {"respostas": {"janela": {"atendido": False, "confianca": 0.95, "justificativa": "x"}}})
    assert jl[0]["estado"] == "desistido"


def test_a_heranca_do_diretor_anota_o_item_que_barrava_e_soma_a_linhagem():
    edl_ant = _so_janela(_edl_base())
    edl_ant["origem"][CL.PEDIDO_AO_DIRETOR] = ["texto_objeto"]
    qa = _qa({"itens": [], "conceito": _linhas(edl_ant)})
    novo = copy.deepcopy(_edl_base())
    CL.herdar_memoria(novo, edl_ant, qa)
    assert novo["origem"][CL.PEDIDO_AO_DIRETOR] == ["janela_tela", "texto_objeto"]
    assert CL.MEMORIA not in novo["origem"]                    # o item do conceito não esgota a memória nem para o dono


def test_imagem_segue_no_mesmo_conserto_quando_o_item_sai():
    """Antes: «falhas de imagem ficam para a volta em que a versão sair» e a volta ia ao diretor. Agora o conserto do item
    resolve o pedido e as falhas de imagem entram na mesma volta."""
    edl = _so_janela(_edl_base())
    edl["origem"][CL.PEDIDO_AO_DIRETOR] = ["janela_tela"]
    qa = _qa({"itens": [], "conceito": _linhas(edl)})
    qa["checagens"].append({"id": "cor_medida", "ok": False, "bloqueia": True, "detalhe": "P1 pálido",
                            "valor": [{"plano": "P1", "sat_fonte": 0.41, "sat_filme": 0.38}]})
    _, feitos, rest = CL.consertar(edl, qa)
    assert "pedido_atendido" not in rest
    assert "falhas de imagem e som de fundo ficam para a volta" not in str(CL.DIAGNOSTICO.get("avisos") or "")


def test_versao_que_ja_e_correcao_do_diretor_conta_como_tentativa():
    """Linhagem gravada antes da anotação (a prova 7 no ar): a versão nasceu do diretor pago corrigindo outra (origem.de)."""
    edl = _so_janela(_edl_base())
    edl["origem"].update(de="v9", cerebro="gemini")
    _, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert rest == [] and any("sai do filme" in f for f in feitos)
    edl["origem"].update(cerebro="conserto_local")             # conserto em cadeia sem a anotação: ainda cede uma vez
    _, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert rest == ["pedido_atendido"]
