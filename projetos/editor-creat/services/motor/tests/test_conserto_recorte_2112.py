"""21/12 (batida de loja do Super Kal, filme 1 v7): o olho de IA reprovou o recorte da pessoa (título atrás dela e fundo tratado) e a
volta era uma direção nova inteira. O conserto grátis tira do ponto reprovado o que depende da máscara."""
import copy

from motor.etapas import conserto_local as CL


def _plano(pid, t0, t1, s0, fundo=True, fonte="C02"):
    p = {"id": pid, "t0": t0, "t1": t1, "fonte": fonte, "s0": s0, "vel": 1.0, "pessoa": {"pele": 0.5}}
    if fundo:
        p["fundo"] = {"destaque": 0.6}
    return p


def _edl():
    return {"planos": [_plano("P00", 0.0, 2.6, 0.2, fonte="C01"), _plano("P10", 20.0, 27.0, 5.0, fonte="C01"),
                       _plano("P42", 71.1, 73.6, 53.6), _plano("P43", 73.6, 73.9, 56.1), _plano("P44", 73.9, 75.8, 56.4, fundo=False)],
            "motion": [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "atras": True, "props": {"linhas": ["10 OFERTAS"]}},
                       {"id": "trans_B3", "modelo": "transicao", "de": 26.965, "ate": 27.365, "props": {"tipo": "mascara"}},
                       {"id": "trans_B2", "modelo": "transicao", "de": 20.357, "ate": 20.617, "props": {"tipo": "whip"}}],
            "fx": [{"tipo": "bloom", "t": 0.2, "dur": 0.5}, {"tipo": "whip", "t": 20.487, "dur": 0.26}, {"tipo": "mascara", "t": 27.165, "dur": 0.4}]}


def _defeito(t, tipo="rosto_manchado_transicao"):
    return {"quadro": "Q", "t": t, "tipo": tipo, "gravidade": "bloqueia", "confianca": 1.0, "descricao": "recorte falhou"}


def test_titulo_atras_passa_para_a_frente_e_o_fundo_sai_do_take_inteiro():
    edl = _edl()
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0), _defeito(73.99)]})
    assert motivo is None and len(notas) == 3 and all(CL.nota_de_imagem(n) for n in notas)
    # 22/12: o título não troca só de camada (o passo do rosto o devolvia para trás): o FILME fica sem texto atrás da pessoa
    assert edl["origem"]["sem_atras"] is True and edl["motion"][0]["atras"] is True
    pl = {p["id"]: p for p in edl["planos"]}
    assert "fundo" not in pl["P00"] and "fundo" not in pl["P42"] and "fundo" not in pl["P43"]     # P42 e P43 são o mesmo take colado
    assert pl["P10"]["fundo"] == {"destaque": 0.6}                                               # quem não foi reprovado fica
    assert all(p["pessoa"] == {"pele": 0.5} for p in edl["planos"])                              # pele não é deste conserto
    assert len(edl["fx"]) == 3 and len(edl["motion"]) == 3                                       # nenhuma transição mexida


def test_transicao_com_mascara_vira_corte_seco():
    edl = _edl()
    edl["planos"][1].pop("fundo")
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(27.17)]})
    assert motivo is None and "corte seco" in notas[0]
    assert [f["tipo"] for f in edl["fx"]] == ["bloom", "whip"]
    assert [m["id"] for m in edl["motion"]] == ["gancho", "trans_B2"]


def test_defeito_sem_nada_que_dependa_da_mascara_vai_ao_diretor():
    edl = _edl()
    antes = copy.deepcopy(edl)
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(50.0), _defeito(10.0, "texto_ilegivel")]})
    assert notas == [] and "2 defeito(s)" in motivo and edl == antes
    assert CL.consertar_recorte(edl, {})[1]


def test_segunda_volta_no_mesmo_ponto_nao_finge_conserto():
    edl = _edl()
    CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0)]})
    edl["motion"][0].pop("atras")                                                      # a montagem pôs o título na frente
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0)]})          # já está na frente e sem fundo: nada a tirar
    assert notas == [] and motivo


def test_texto_sobre_o_rosto_primeiro_sai_de_tras_e_se_insistir_sai_do_filme():
    """22/12 (filme 1 v10: «SEM COLA cobrindo os olhos do apresentador», dois quadros do mesmo título). Primeira volta: o filme
    fica sem texto atrás da pessoa (a montagem acha lugar na frente, fora do rosto). Se a conferência AINDA vê o título no rosto,
    ele sai. Nunca vai ao diretor por isso."""
    edl = _edl()
    antes_fx, antes_planos = copy.deepcopy(edl["fx"]), copy.deepcopy(edl["planos"])
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0, "texto_sobre_rosto"), _defeito(1.25, "texto_sobre_rosto")]})
    assert motivo is None and len(notas) == 1 and "entra na frente, fora do rosto" in notas[0] and CL.nota_de_imagem(notas[0])
    assert edl["origem"]["sem_atras"] is True and [m["id"] for m in edl["motion"]][0] == "gancho"   # os dois quadros: um conserto só
    assert edl["fx"] == antes_fx and edl["planos"] == antes_planos                    # texto no rosto não mexe em efeito nem em fundo
    edl["motion"][0].pop("atras")                                                      # a montagem pôs na frente
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0, "texto_sobre_rosto")]})
    assert motivo is None and "sai do filme" in notas[0] and [m["id"] for m in edl["motion"]] == ["trans_B3", "trans_B2"]
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0, "texto_sobre_rosto")]})   # nada mais a tirar: diretor
    assert notas == [] and motivo


def test_dois_quadros_do_mesmo_titulo_na_segunda_volta_sao_um_conserto_so():
    """(revisão de 22/12) Na segunda volta o título já está na frente e a conferência o reprova em DOIS quadros. O primeiro defeito
    tira o título; o segundo é o mesmo título, não «sem conserto local» (isso jogava a volta inteira para o diretor pago)."""
    edl = _edl()
    edl["origem"] = {"sem_atras": True}
    edl["motion"][0].pop("atras")
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0, "texto_sobre_rosto"), _defeito(1.25, "texto_sobre_rosto")]})
    assert motivo is None and len(notas) == 1 and "sai do filme" in notas[0], (notas, motivo)
    assert [m["id"] for m in edl["motion"]] == ["trans_B3", "trans_B2"]


def test_texto_sobre_o_rosto_que_e_da_legenda_nao_tira_o_titulo():
    """(revisão) O olho de IA usa «texto sobre o rosto» também para a legenda. Título inocente no ar não sai do filme nem de trás."""
    for atras in (True, False):
        edl = _edl()
        if not atras:
            edl["motion"][0].pop("atras")
        antes = copy.deepcopy(edl)
        d = {**_defeito(1.2, "texto_sobre_rosto"), "descricao": "A legenda amarela cobre a boca do apresentador."}
        notas, motivo = CL.consertar_recorte(edl, {"defeitos": [d]})
        assert notas == [] and motivo and edl == antes
    edl = _edl()                                                                       # a descrição cita o título: é ele
    d = {**_defeito(1.0, "texto_sobre_rosto"), "descricao": "As palavras '10 OFERTAS' do texto de tela cobrem os olhos; a legenda está livre."}
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [d]})
    assert motivo is None and edl["origem"]["sem_atras"] is True


def test_pedido_de_titulo_atras_deixa_de_cobrar_quando_o_recorte_falha():
    """(revisão) Com o título na frente, o item «título atrás da pessoa» do pedido virava «o efeito sumiu» e o conserto punha OUTRO
    título de trás a cada volta. O item sai da conta com o motivo dito, e a conferência acha o título pelo id."""
    from motor.etapas.qa import pedido_atendido as PA
    edl = _edl()
    edl["origem"] = {"itens_pedido": [{"id": "i1", "descricao": "título atrás da pessoa", "efeito": "texto_atras", "ref": "gancho", "entrou": True}]}
    CL.consertar_recorte(edl, {"defeitos": [_defeito(1.0)]})
    it = edl["origem"]["itens_pedido"][0]
    assert "recorte da pessoa falhou" in it["desistido"]
    assert PA.conferir_itens_edl(edl)[0]["estado"] == "desistido"
    edl["motion"][0].pop("atras")                                                      # a montagem pôs na frente
    assert PA._efeito_no_edl(edl, {"efeito": "texto_atras", "ref": "gancho"})["id"] == "gancho"


def test_titulo_que_sai_leva_junto_o_item_do_pedido_e_nao_responde_por_defeito_alheio():
    """(segunda revisão) O título removido marca o item «título atrás da pessoa» como desistido (senão o conserto do pedido punha
    outro título a cada volta). E ele só responde pelos «texto sobre o rosto» que o acusam: a legenda no rosto, na mesma janela,
    continua sem conserto local (não vira conserto total de mentira)."""
    edl = _edl()
    edl["origem"] = {"sem_atras": True, "itens_pedido": [{"id": "i1", "efeito": "texto_atras", "ref": "gancho", "entrou": True}]}
    edl["motion"][0].pop("atras")
    da_legenda = {**_defeito(1.5, "texto_sobre_rosto"), "descricao": "A legenda amarela cobre a boca do apresentador."}
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(0.5, "texto_sobre_rosto"), da_legenda]})
    assert len(notas) == 1 and "sai do filme" in notas[0] and motivo and "1 defeito(s)" in motivo
    assert "saiu" in edl["origem"]["itens_pedido"][0]["desistido"]
    assert not CL._titulo_e_o_culpado({"props": {"linhas": ["OFERTAS PARA VOCÊ"]}}, {"descricao": "A legenda cobre a boca, para quem assiste"})
    assert not CL._titulo_e_o_culpado({"props": {"linhas": ["SEM COLA"]}}, {"descricao": "A palavra COLA da legenda cobre a boca"})
    assert not CL._titulo_e_o_culpado({"props": {"linhas": ["SEM COLA"]}}, {"descricao": "O subtítulo em destaque cobre o queixo"})
    assert CL._titulo_e_o_culpado({"props": {"linhas": ["SEM COLA"]}}, {"descricao": "As palavras 'SEM COLA' cobrem os olhos; a legenda está livre"})
    assert CL._titulo_e_o_culpado({"props": {"linhas": ["SEM COLA"]}}, {"descricao": "O texto de tela grande centralizado cobre o rosto"})


def test_o_conserto_inteiro_resolve_o_olho_de_ia_sem_diretor():
    edl = {**_edl(), "voz": [], "legendas": {"palavras": []}, "origem": {}, "duracao": 75.8, "formato": {"w": 1080, "h": 1920, "fps": 30}}
    qa = {"aprovado": False, "checagens": [{"id": "olho_ia", "ok": False, "bloqueia": True, "valor": {"defeitos": [_defeito(1.0), _defeito(73.99)]}}]}
    novo, feitos, restantes = CL.consertar(edl, qa)
    assert restantes == [] and any(CL.NOTA_RECORTE in f for f in feitos)
    assert novo["origem"]["sem_atras"] is True and "sem_atras" not in edl["origem"]             # o EDL de entrada não muda
    qa2 = {"aprovado": False, "checagens": [{"id": "olho_ia", "ok": False, "bloqueia": True, "valor": {"defeitos": [_defeito(40.0, "texto_ilegivel")]}}]}
    assert CL.consertar(edl, qa2)[2] == ["olho_ia"]


def test_titulo_do_efeito_colado_remonta_uma_vez():
    """21/12 (açougue, v10): o olho de IA leu «PEGAmarido» no título do efeito. A montagem de hoje põe o espaço: montar de novo."""
    import inspect

    from motor.etapas import direcao as D
    from motor.etapas.montagem import efeitos as EF
    edl = {**_edl(), "efeitos": [{"id": "ef_B1_0", "tipo": "texto_objeto", "de": 0.1, "ate": 1.93, "texto": "PEGA MARIDO"}], "origem": {}}
    def1 = _defeito(1.0, "texto_invertido_ou_errado")
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [def1]})
    assert motivo is None and CL.NOTA_TITULO_EFEITO in notas[0] and CL.nota_de_imagem(notas[0])
    assert edl["origem"]["titulo_efeito"] == EF.REGUA_TITULO
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [def1]})                 # reprovou de novo depois de remontar: vai ao diretor
    assert notas == [] and motivo
    fora = {**_edl(), "efeitos": [{"id": "e", "tipo": "texto_objeto", "de": 10.0, "ate": 12.0, "texto": "PEGA MARIDO"}], "origem": {}}
    assert CL.consertar_recorte(fora, {"defeitos": [def1]})[0] == []                # outro texto errado, fora do efeito
    uma = {**_edl(), "efeitos": [{"id": "e", "tipo": "texto_objeto", "de": 0.1, "ate": 1.9, "texto": "MARIDO"}], "origem": {}}
    assert CL.consertar_recorte(uma, {"defeitos": [def1]})[0] == []                 # uma palavra só não tem espaço para faltar
    assert "NOTA_TITULO_EFEITO" in inspect.getsource(D._conserto_local)


def test_todo_efeito_na_janela_do_rosto_manchado_sai_e_os_de_fora_ficam():
    """22/12 (açougue): v11 «fantasma duplo no rosto» aos 52,6 s num `match`; v12 o mesmo aos 53,25 s, no `bloom` com `impacto`."""
    fx = [{"tipo": "match", "t": 52.5392, "dur": 0.2}, {"tipo": "bloom", "t": 53.0012, "dur": 0.5}, {"tipo": "impacto", "t": 53.0012, "dur": 0.2},
          {"tipo": "gl", "nome": "chicote", "t": 5.49, "dur": 0.3}, {"tipo": "fundo_fecho", "t": 53.2, "dur": 1.0}]
    edl = {"planos": [_plano("P34", 51.36, 53.0, 25.0, fundo=False), _plano("P35", 53.0, 54.76, 26.1, fundo=False)], "motion": [],
           "fx": [dict(f) for f in fx]}
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(52.6392)]})
    assert motivo is None and "«match», que sai (corte seco)" in notas[0] and CL.nota_de_imagem(notas[0])
    assert [f["tipo"] for f in edl["fx"]] == ["bloom", "impacto", "gl", "fundo_fecho"]          # só o do ponto
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(53.2512)]})
    assert motivo is None and len(notas) == 2
    assert [f["tipo"] for f in edl["fx"]] == ["gl", "fundo_fecho"]                              # bloom e impacto saem; longe e fecho ficam
    notas, motivo = CL.consertar_recorte(edl, {"defeitos": [_defeito(53.2512)]})                # de novo no mesmo ponto: nada a tirar
    assert notas == [] and motivo


def test_legenda_encostada_no_titulo_sai_enquanto_ele_esta_na_tela():
    """Batida de loja, filme 1 v11: «Você tem 60 segundos» 2,8:1 «com gancho na faixa». O conserto dizia «pede contorno» e cedia
    a volta ao diretor pago. A legenda espera o título sair, de graça."""
    edl = {**_edl(), "voz": [], "origem": {}, "duracao": 75.8, "formato": {"w": 1080, "h": 1920, "fps": 30},
           "legendas": {"modelo": "legenda_cinetica", "y": 0.72,
                        "palavras": [[0.27, 0.41, "Você", 0], [0.41, 0.6, "tem", 0], [0.6, 1.2, "60", 1], [2.5, 2.9, "irmão", 0]]}}
    edl["motion"][0].pop("atras")
    edl["motion"][0]["props"] = {"linhas": ["10 OFERTAS", "SEM COLA", "EM 60S"], "y": 0.5844, "tamanho": 121}   # o título da v11
    valor = {"amostras": 14, "minimo": 4.5, "baixas": [{"t": 0.33, "razao": 2.82, "letra": [255, 255, 255], "fundo": [159, 153, 147],
                                                         "texto": "Você tem 60 segundos", "junto": ["gancho"]}]}
    notas, motivo = CL.ajustar_contraste(edl, valor)
    assert motivo is None and len(notas) == 1 and "legenda sai de cima do título" in notas[0] and CL.nota_de_imagem(notas[0])
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["irmão"]
    notas, motivo = CL.ajustar_contraste(edl, valor)                 # (revisão) nada mais a tirar: a amostra NÃO some sem conserto
    assert notas == [] and motivo
    longe = {**_edl(), "voz": [], "origem": {}, "duracao": 75.8, "formato": {"w": 1080, "h": 1920, "fps": 30},
             "legendas": {"modelo": "legenda_cinetica", "y": 0.74, "palavras": [[0.27, 0.41, "Você", 0], [0.41, 0.6, "tem", 0]]}}
    longe["motion"][0].pop("atras")
    longe["motion"][0]["props"] = {"linhas": ["10 OFERTAS"], "y": 0.2}                 # título lá em cima: a faixa da legenda não o toca
    antes = copy.deepcopy(longe["legendas"]["palavras"])
    CL.ajustar_contraste(longe, valor)
    assert longe["legendas"]["palavras"] == antes                                       # legenda inocente do título fica
