"""18/12 (prova 9): a rodada parava e perguntava ao dono com só o conceito e a imagem barrando. Antes de parar, UMA volta final
grátis: o conserto tira da conta o item que não cabe (núcleo à vista) e conserta a imagem; nunca o diretor pago."""
import pathlib

from motor import pipeline as PL


def _saida(*ids):
    return {"checagens": [{"id": i, "ok": False, "bloqueia": True} for i in ids]}


def test_volta_final_cabe_so_sem_fala_e_uma_vez_por_pedido():
    assert PL.volta_final_cabe({}, _saida("pedido_atendido", "estab_borda", "cor_medida"))
    assert not PL.volta_final_cabe({}, _saida("pedido_atendido", "fala_cortada"))
    assert not PL.volta_final_cabe({PL.VOLTA_FINAL: "v22"}, _saida("pedido_atendido"))
    assert not PL.volta_final_cabe({}, {"checagens": []})
    d = {PL.VOLTA_FINAL: "v22", "correcoes_auto": 3}
    PL._fechar_rodada(d)
    assert PL.VOLTA_FINAL not in d


def test_volta_final_nunca_chama_o_diretor_pago():
    src = (pathlib.Path(__file__).resolve().parents[1] / "motor/etapas/direcao.py").read_text()
    i = src.index('if correcao.get("volta_final"):\n            # 18/12 (prova 9): a volta final é só o conserto grátis')
    j = src.index("diretor_repetiria(arm, p, correcao)\n", i)      # 22/12: rodando de verdade em test_reencaixe_2212
    assert i < j and "return sem_versao(" in src[i:j]
    assert 'if seguidos >= teto and not correcao.get("volta_final")' in src


def test_volta_final_tira_o_item_que_ainda_falha():
    from motor.etapas import conserto_local as CL
    from test_onda11_pedido_atendido import _edl_base, _qa, _so_janela
    from test_prova7_pedido_desiste import _linhas
    edl = _so_janela(_edl_base())
    edl["origem"][CL.PEDIDO_AO_DIRETOR] = ["janela_tela", "texto_objeto", "texto_atras", "quadro"]   # o que a volta final grava
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": _linhas(edl)}))
    assert rest == [] and any("sai do filme" in f for f in feitos)


def test_na_volta_final_o_item_visto_pelo_olho_sai_em_vez_de_reforcar():
    from motor.etapas import conserto_local as CL
    from motor.etapas.qa import pedido_atendido as PA
    from test_onda11_pedido_atendido import _edl_base, _qa, _so_janela
    edl = _edl_base()
    edl["origem"]["itens_pedido"] = [edl["origem"]["itens_pedido"][1]]
    it = edl["origem"]["itens_pedido"][0]
    it.update(ref="ef_t", entrou=True, quando=[9.0, 11.0])
    edl["efeitos"].append({"id": "ef_t", "tipo": "texto_objeto", "de": 9.0, "ate": 11.0, "plano": "P3", "texto": "vira filme", "sentido": "sai"})
    olho = {"respostas": {"microfone": {"atendido": False, "confianca": 0.9, "justificativa": "título parado"}}}
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), olho)
    edl["origem"][CL.VOLTA_FINAL_ORIGEM] = True
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": linhas}))
    assert rest == [] and any("sai do filme" in f for f in feitos) and not any("reforçado" in f for f in feitos)
    assert any(r.startswith("NÚCLEO DO CONCEITO") for r in novo["qa"]["riscos"])


def test_depois_da_volta_final_a_palavra_duvidosa_ganha_a_volta_mecanica_uma_vez():
    # 19/12 (prova 12, v38): a volta final deixou só 2 palavras duvidosas na legenda e o editor parou para perguntar
    d = {PL.VOLTA_FINAL: "v37"}
    assert PL.volta_final_cabe(d, _saida("legenda_palavras"))
    assert not PL.volta_final_cabe(d, _saida("legenda_palavras", "estab_borda"))
    assert not PL.volta_final_cabe({PL.VOLTA_FINAL: "v37", PL.VOLTA_MECANICA: "v38"}, _saida("legenda_palavras"))


def test_na_volta_final_a_janela_torta_sai_e_vira_nucleo_fora_do_filme():
    # 21/12 (prova 16, v51): a janela desalinhada sobre a testa travava a volta final; agora sai com o aviso do núcleo
    from motor.etapas import conserto_local as CL
    from motor.etapas.qa import pedido_atendido as PA
    from test_onda11_pedido_atendido import _edl_base, _qa, _so_janela
    edl = _so_janela(_edl_base())
    olho = {"respostas": {"janela": {"atendido": False, "confianca": 0.92, "justificativa": "a cena sobrepõe a testa"}}}
    linhas = PA.julgar_itens(PA.conferir_itens_edl(edl), olho)
    edl["origem"][CL.VOLTA_FINAL_ORIGEM] = True
    novo, feitos, rest = CL.consertar(edl, _qa({"itens": [], "conceito": linhas}))
    assert rest == [] and not [e for e in novo["efeitos"] if e["id"] == "ef_B1_0"]
    assert any(r.startswith("NÚCLEO DO CONCEITO FORA DO FILME") for r in novo["qa"]["riscos"])
