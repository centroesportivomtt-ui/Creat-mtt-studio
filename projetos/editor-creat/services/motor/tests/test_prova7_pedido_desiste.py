"""18/12 (prova 7, p_8edfdec0d1 v7->v8->v9): item do conceito sem saída local cedia a volta inteira ao diretor, os consertos de
imagem ficavam para depois e o diretor refazia o filme com os mesmos defeitos: laço pago sem fim. O diretor tenta o item uma vez;
voltando a falhar, o item sai da conta (não segura) e o conserto de imagem segue no próprio filme."""
import copy

from test_onda11_pedido_atendido import _edl_base, _qa, _so_janela

from motor.etapas import conserto_local as CL
from motor.etapas.qa import pedido_atendido as PA

MONT_SEM_JANELA = {"composicao": {"efeitos": [{"id": "ef_B1_0", "tipo": "janela_tela", "feito": False,
                                               "decisao": "nenhuma janela/tela achada no quadro e o cartão não coube (não sobra canto livre para o cartão)"}]}}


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


# ------------------------------------------------------------------ decisão da produção: o núcleo não sai calado
class _FontesFalsas:
    def video(self, fid):
        return f"/falso/{fid}.mp4"


def _det_so_em(fonte_com_janela):
    import numpy as np

    def detectar(amostras):
        return (np.zeros((4, 2)), {}) if all(a == fonte_com_janela for a in amostras) else (None, {})

    def ler(arq, s, p):
        return p["fonte"]
    return detectar, ler


def test_janela_sem_janela_no_plano_vai_para_o_plano_onde_a_janela_aparece():
    edl = _so_janela(_edl_base())
    det, ler = _det_so_em("a")
    e = edl["efeitos"][0]
    e["plano"] = "P2"                                          # o diretor pôs a janela num plano da fonte b (sem janela)
    it = edl["origem"]["itens_pedido"][0]
    onde = CL.mudar_janela(edl, it, e, _FontesFalsas(), detectar=det, ler=ler)
    assert onde and e["plano"] in ("P1", "P3") and e["quad"] is None
    assert it["quando"] == [e["de"], e["ate"]] and e["ate"] - e["de"] >= CL.JANELA_DUR_MIN - 1e-6


def test_sem_plano_com_janela_nao_muda():
    edl = _so_janela(_edl_base())
    det, ler = _det_so_em("zzz")
    assert CL.mudar_janela(edl, edl["origem"]["itens_pedido"][0], edl["efeitos"][0], _FontesFalsas(), detectar=det, ler=ler) is None
    assert CL.mudar_janela(edl, edl["origem"]["itens_pedido"][0], edl["efeitos"][0], None) is None


def test_janela_desistida_vira_risco_de_nucleo_a_vista():
    edl = _so_janela(_edl_base())
    edl["origem"][CL.PEDIDO_AO_DIRETOR] = ["janela_tela"]
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert rest == []
    assert any(r.startswith("NÚCLEO DO CONCEITO FORA DO FILME") for r in novo["qa"]["riscos"])
    assert novo["origem"]["itens_pedido"][0]["nucleo"] is True


def test_texto_do_nucleo_so_e_nucleo_quando_todos_os_textos_sairam():
    edl = _edl_base()
    its = edl["origem"]["itens_pedido"]
    its[1]["desistido"] = "sem plano"
    its.append({"id": "t2", "descricao": "título atrás", "efeito": "texto_atras"})
    assert CL.marcar_nucleo(edl) == []
    its[2]["desistido"] = "sem plano"
    assert len(CL.marcar_nucleo(edl)) == 2


def test_pergunta_do_item_que_falta_leva_o_pedido_inteiro_no_botao():
    from motor.api import motivos_qa as MQ
    ch = [{"id": "pedido_atendido", "ok": False, "bloqueia": True, "detalhe": "x",
           "valor": {"itens": [], "conceito": [{"id": "j", "estado": "nao_atendido", "descricao": "a janela vira tela"},
                                               {"id": "k", "estado": "atendido", "descricao": "ok"}]}}]
    p = MQ.pergunta_do_que_falta(ch)
    assert "«a janela vira tela»" in p["texto_sim"] and "«ok»" not in p["texto_sim"]


def test_pedir_ajuste_apaga_a_pergunta_antiga():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("motor/api/direcao.py").read_text()
    assert 'd.pop("precisa_de_voce", None)' in src


def test_efeito_um_segundo_depois_do_pedido_nao_barra_mas_outra_frase_barra():
    """Nota do diretor de produção (prova 8): o tempo pedido é intenção, não sincronia de lábio (folga de 1,5 s)."""
    edl = _so_janela(_edl_base())
    edl["efeitos"][0].update(de=5.9, ate=7.3)                  # pedido 1-5 s; o efeito começa 0,9 s depois do fim pedido
    assert PA.conferir_itens_edl(edl)[0]["estado"] == "no_edl"
    edl["efeitos"][0].update(de=7.0, ate=8.0)                  # 2 s depois: outra frase
    assert "fora do tempo" in PA.conferir_itens_edl(edl)[0]["motivo"]


def test_olho_ve_o_texto_do_fone_durante_o_voo():
    """18/12 (prova 9): aos 40% e 75% a palavra já tinha pousado (ou entrado no fone): o olho via «legenda estática»."""
    sai = PA.tempos_do_item({"efeito": "texto_objeto", "sentido": "sai", "quando": [39.0, 41.4]}, 90)
    entra = PA.tempos_do_item({"efeito": "texto_objeto", "sentido": "entra", "quando": [0.2, 2.8]}, 90)
    assert len(sai) == 3 and sai[0] < 39.0 + 0.8 and sai[1] < 39.0 + 0.8
    assert len(entra) == 3 and all(0.2 + 0.35 <= t <= 0.2 + 1.55 for t in entra)
    assert PA.tempos_do_item({"efeito": "janela_tela", "quando": [10.0, 14.0]}, 90) == [11.6, 13.0]


def test_palavra_que_entra_vai_direto_ao_fone_sem_subir_para_fora(monkeypatch):
    """18/12 (prova 10): o arco subia acima do título e a palavra «sumia para cima»; agora ela desce para o ponto e chega legível."""
    import numpy as np
    from motor.etapas.montagem import efeitos as EFE
    pos = []
    monkeypatch.setattr(EFE, "colar_rgba", lambda img, rgba, x, y, esc, al: pos.append((x, y, esc, al)) or img)
    monkeypatch.setattr(EFE, "pulso", lambda img, P, f, tam: img)
    img = np.zeros((1920, 1080, 3), np.uint8)
    e = {"de": 0.0, "ate": 2.6, "texto": "GENTE", "sentido": "entra", "destino": [0.5, 0.16]}
    P = (800.0, 700.0)                                          # a orelha à direita, abaixo do título
    for k in range(27):
        EFE.desenhar_texto_objeto(img, e, k * 0.1, P)
    assert pos and min(y for _, y, _, _ in pos) >= 0.16 * 1920 - 5       # nunca acima do título
    perto = [p for p in pos if abs(p[0] - P[0]) < 120 and abs(p[1] - P[1]) < 120]
    assert perto and max(esc for _, _, esc, al in perto if al > 0.2) >= 0.25   # chega ao fone ainda legível
