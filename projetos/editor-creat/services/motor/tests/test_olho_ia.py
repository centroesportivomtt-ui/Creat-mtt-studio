"""Olho de IA (fila do dono, item C): o que ele olha, quanto custa e quando segura a entrega. Sem chamada paga."""
import itertools
import json
import pathlib

import numpy as np
import pytest

from motor import config


def _edl():
    return json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text())


def _conf(tmp_path, monkeypatch, edl=None, cerebro="anthropic"):
    from motor.etapas import qa
    monkeypatch.setenv("EDITOR_CEREBRO", cerebro)
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "chave-de-teste-nao-usada")
    monkeypatch.delenv("EDITOR_REVISAO_IA", raising=False)
    monkeypatch.delenv("EDITOR_REVISAO_TETO_USD", raising=False)
    monkeypatch.delenv("EDITOR_MODELO_REVISAO", raising=False)
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)           # chave real do Vertex na máquina nunca faz o teste gastar
    monkeypatch.delenv("EDITOR_REVISAO_IA_PROVEDOR", raising=False)
    final = tmp_path / "final.mp4"
    tmp_path.mkdir(parents=True, exist_ok=True)
    final.write_bytes(b"filme " + str(tmp_path).encode())
    c = qa.Conferencia(final, edl or _edl(), config.carregar(), evidencias=tmp_path / "ev")
    c.quadro = lambda t: np.full((1920, 1080, 3), int(t * 10) % 255, np.uint8)
    return c


def _resposta(*defeitos, resumo="ok"):
    return {"resumo": resumo, "defeitos": list(defeitos)}


USO = {"modelo": "claude-opus-5-5", "entrada": 14000, "entrada_cache": 0, "saida": 900, "custo_usd": 0.074}


def test_pontos_de_risco_cobrem_transicao_texto_cobertura_e_logo():
    from motor.etapas.qa.olho_ia import MAX_RISCO, pontos_de_risco
    edl = _edl()
    pts = pontos_de_risco(edl)
    motivos = " | ".join(p["motivo"] for p in pts)
    assert "transição «whip»" in motivos and "texto de tela (gancho)" in motivos and "logo" in motivos
    assert [p["t"] for p in pts] == sorted(p["t"] for p in pts) and all(0 <= p["t"] < edl["duracao"] for p in pts)
    gancho = next(p for p in pts if "gancho" in p["motivo"])
    assert "NÃO É SÓ" in gancho["esperado"] and "*" not in gancho["esperado"] and ".png" not in gancho["esperado"]
    # bloco 7: o gancho (1º segundo) e a legenda viram ponto, com o texto que deveriam mostrar
    assert any(p["tipo"] == "gancho" and p["t"] == 1.0 for p in pts)
    assert any(p["tipo"] == "legenda" and "legenda: «o pessoal da creat tá aqui»" in (p["esperado"] or "") for p in pts)
    # cobertura sobre fala entra com a fala; nunca passa do limite
    edl["voz"] = [{"id": "V1", "fonte": "a001", "s0": 0, "s1": 9, "t0": 0, "t1": 9, "vel": 1.0, "texto": "olha essa promoção"}]
    edl["planos"] = [{"id": "PX", "fonte": "outra", "t0": 4.0, "t1": 6.0, "s0": 1.0, "vel": 1.0}]
    edl["fx"] = [{"tipo": "fade", "t": 0.5 * k, "dur": 0.2} for k in range(1, 19)]
    pts = pontos_de_risco(edl)
    assert len(pts) == MAX_RISCO and any(p["esperado"] == "fala: «olha essa promoção»" for p in pts)
    assert any("legenda" in p["motivo"] for p in pts)                         # bloco 7: a legenda não é mais pulada
    assert sum("transição" in p["motivo"] for p in pts) < MAX_RISCO          # a cota deixa lugar para texto, cobertura e logo


def test_legenda_guardada_pelo_titulo_nao_vira_texto_errado():
    """22/12 (batida, v16): palavra dita com a palavra grande no ar não é desenhada; o conferente recebia a legenda como
    esperada, via só o título e reprovava o filme."""
    from motor.etapas.qa.olho_ia import _frases_legenda, pontos_de_risco
    pal = [[73.0, 73.3, "de"], [73.3, 73.7, "promoção"], [73.77, 73.9, "eu"], [74.28, 74.57, "carrinho"], [74.88, 74.94, "hoje"],
           [75.2, 75.5, "reguei"], [75.5, 75.7, "tudo"]]
    edl = {"duracao": 77.0, "legendas": {"modelo": "legenda_cinetica", "palavras": pal}, "planos": [], "fx": [],
           "motion": [{"id": "T", "modelo": "palavra_tela", "de": 73.94, "ate": 75.14, "props": {"texto": "ENCHER O CARRINHO"}}]}
    assert [x for _, _, x in _frases_legenda(edl)] == ["de promoção", "reguei tudo"]
    for p in pontos_de_risco(edl):
        no_ar = 73.94 <= p["t"] <= 75.14
        assert ("ENCHER O CARRINHO" in (p["esperado"] or "")) == no_ar, p
        assert "carrinho" not in (p["esperado"] or "")
    # rótulo por cima da cena não tira a legenda: os dois estão na tela e os dois vão na lista
    edl["motion"] = [{"id": "R", "modelo": "rotulo", "de": 73.0, "ate": 73.9, "props": {"texto": "OFERTA"}}]
    p = next(p for p in pontos_de_risco(edl) if p["motivo"].startswith("legenda") and p["t"] < 73.9)
    assert "legenda: «de promoção" in p["esperado"] and "OFERTA" in p["esperado"]


def test_sem_chave_ou_desligado_nao_roda_nem_gasta(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    chamou = []
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: chamou.append(1) or (_resposta(), USO))
    c = _conf(tmp_path, monkeypatch, cerebro="fixture")
    r = olho_ia.checar(c)
    # bloco 7: sem IA não é "passou": aviso NÃO VISTO (não segura) e os quadros em tamanho real ficam salvos mesmo assim
    assert not r["ok"] and r["bloqueia"] is False and "NÃO VISTO" in r["detalhe"] and "sem Claude e sem Gemini" in r["detalhe"]
    reais = r["valor"]["quadros_reais"]
    assert len(reais) == len(olho_ia.pontos_de_risco(c.edl)) and all((tmp_path / "ev" / pathlib.Path(x["arquivo"]).name).is_file() for x in reais)
    c = _conf(tmp_path, monkeypatch)
    monkeypatch.setenv("EDITOR_REVISAO_IA", "0")
    r = olho_ia.checar(c)
    assert r["ok"] and "desligado" in r["detalhe"] and chamou == []


def test_defeito_grave_reprova_com_tempo_custo_e_evidencia(tmp_path, dados, monkeypatch):
    from motor.cerebro import gastos
    from motor.etapas.qa import CHECAGENS, olho_ia
    assert "olho_ia" in CHECAGENS and olho_ia.BLOQUEIA
    visto = {}

    def falso(cfg, imagens, texto):
        visto.update(imagens=imagens, texto=texto)
        return _resposta({"quadro": "Q3", "tipo": "rosto_manchado_transicao", "gravidade": "bloqueia", "confianca": 0.9,
                          "descricao": "a pele do rosto some no meio do chicote, à esquerda"},
                         {"quadro": "Q1", "tipo": "texto_ilegivel", "gravidade": "bloqueia", "confianca": 0.4, "descricao": "talvez pequeno"},
                         {"quadro": "folha", "tipo": "outro", "gravidade": "aviso", "confianca": 0.9, "descricao": "detalhe"}), dict(USO)
    monkeypatch.setattr(olho_ia, "perguntar", falso)
    c = _conf(tmp_path, monkeypatch)
    r = olho_ia.checar(c)
    assert not r["ok"] and "rosto manchado na transição aos 3.0 s" in r["detalhe"] and "custo US$ 0.07" in r["detalhe"]
    assert "talvez pequeno" not in r["detalhe"]                                  # confiança baixa não segura a entrega
    assert [d["tipo"] for d in r["valor"]["defeitos"]] == ["rosto_manchado_transicao", "texto_ilegivel", "outro"]
    assert r["evidencia"] == ["qa/olho_folha.jpg", "qa/olho_Q3.jpg", "qa/olho_Q1.jpg"] and (tmp_path / "ev" / "olho_Q3.jpg").exists()
    assert r["detalhe"].startswith("custo US$ 0.07")                             # o custo vem na frente: a coluna do site corta em 200 letras
    # o que foi mandado: folha + quadros de risco + recortes 1:1 em JPEG, com a lista dizendo o que cada um é
    rec = r["valor"]["uso"]["recortes"]
    assert rec >= 2 and len(visto["imagens"]) == 1 + len(olho_ia.pontos_de_risco(c.edl)) + rec and all(b[:2] == b"\xff\xd8" for b in visto["imagens"])
    assert "Q1 ·" in visto["texto"] and "esperado: NÃO É SÓ" in visto["texto"] and "transição «whip»" in visto["texto"]
    livro = gastos.ler(c.cfg)
    assert len(livro) == 1 and livro[0]["o_que"] == "olho_ia" and livro[0]["custo_usd"] == 0.074 and livro[0]["projeto"] == c.edl["projeto"]
    assert gastos.ler(c.cfg, "1999-01") == []


def test_sem_defeito_passa_e_o_mesmo_filme_nao_paga_duas_vezes(tmp_path, dados, monkeypatch):
    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia
    chamadas = []
    monkeypatch.setattr(olho_ia, "perguntar", lambda cfg, im, tx: chamadas.append(1) or (_resposta(resumo="limpo"), dict(USO)))
    c = _conf(tmp_path, monkeypatch)
    r = olho_ia.checar(c)
    assert r["ok"] and "não achou defeito" in r["detalhe"] and r["valor"]["reaproveitado"] is False
    r2 = olho_ia.checar(_conf(tmp_path, monkeypatch))
    assert r2["ok"] and r2["valor"]["reaproveitado"] is True and "sem gasto novo" in r2["detalhe"]
    assert len(chamadas) == 1 and len(gastos.ler(c.cfg)) == 1


def test_teto_de_custo_corta_quadros_e_no_limite_nao_roda(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    mandadas = []
    monkeypatch.setattr(olho_ia, "perguntar", lambda cfg, im, tx: mandadas.append(len(im)) or (_resposta(), dict(USO)))
    c = _conf(tmp_path, monkeypatch)
    n = len(olho_ia.pontos_de_risco(c.edl))
    monkeypatch.setenv("EDITOR_REVISAO_TETO_USD", "0.125")
    r = olho_ia.checar(c)
    uso = r["valor"]["uso"]
    assert r["ok"] and 1 <= mandadas[0] < 1 + n + uso["recortes"] and 1 <= uso["cortados_pelo_teto"] < n and uso["quadros"] == mandadas[0]
    c2 = _conf(tmp_path / "b", monkeypatch)
    monkeypatch.setenv("EDITOR_REVISAO_TETO_USD", "0.001")
    r2 = olho_ia.checar(c2)
    assert not r2["ok"] and r2["bloqueia"] is False and "acima do teto" in r2["detalhe"] and len(mandadas) == 1


def test_falha_da_api_vira_aviso_sem_segurar(tmp_path, dados, monkeypatch):
    from motor.etapas import qa
    from motor.etapas.qa import olho_ia

    def quebra(*a, **k):
        raise RuntimeError("503 overloaded")
    monkeypatch.setattr(olho_ia, "perguntar", quebra)
    monkeypatch.setattr(qa, "EM_OBSERVACAO", ())
    item = qa._rodar("olho_ia", _conf(tmp_path, monkeypatch))
    assert not item["ok"] and item["bloqueia"] is False and "NÃO VISTO pela IA" in item["detalhe"] and "503" in item["detalhe"]


def test_estimativa_de_imagem_e_contrato(tmp_path, dados, monkeypatch):
    import validar
    from motor.etapas.qa import olho_ia
    c = _conf(tmp_path, monkeypatch)
    folha = olho_ia.folha_geral(c)
    assert folha.shape[1] == 1080 and folha.shape[0] > 1400                      # 4 colunas x 3 linhas, com a faixa do tempo
    q = olho_ia.quadro_de_risco(c, {"t": 1.0}, "Q1")
    assert max(q.shape[:2]) <= 1280 + 60 and olho_ia.tokens_imagem(q) < 1400
    assert "olho_ia" in validar.esquema("qa")["properties"]["checagens"]["items"]["properties"]["id"]["enum"]
    import jsonschema
    jsonschema.Draft202012Validator.check_schema(olho_ia.ESQUEMA)
    from motor.cerebro.anthropic_api import esquema_para_api
    assert esquema_para_api(olho_ia.ESQUEMA)["properties"]["defeitos"]["items"]["additionalProperties"] is False


@pytest.mark.pago
def test_olho_ia_de_verdade(tmp_path, dados):
    """Chamada real (centavos). Só com a chave do editor e `-m pago`."""
    import os
    if not config.chave_anthropic() or os.environ.get("EDITOR_AUTORIZADO_PAGO") != "1":
        pytest.skip("sem chave ou sem autorização para gasto")
    from motor.etapas.qa import olho_ia
    img = np.zeros((1280, 720, 3), np.uint8)
    obj, uso = olho_ia.perguntar(config.carregar(), [olho_ia._jpg(img)], "Filme de 1 s. Imagem 1: folha geral. (nenhum quadro de risco)")
    assert "defeitos" in obj and uso["custo_usd"] > 0


def test_autoteste_do_olho_acusa_texto_espelhado_e_guarda_o_resultado(tmp_path, dados, monkeypatch):
    import time
    from motor.cerebro import diagnostico as D, gastos
    from motor.etapas.qa import olho_ia
    monkeypatch.setenv("EDITOR_CEREBRO", "anthropic")
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "chave-de-teste-nao-usada")
    visto = {}

    def falso(cfg, imagens, texto):
        visto.update(n=len(imagens), texto=texto)
        return _resposta({"quadro": "Q1", "tipo": "texto_invertido_ou_errado", "gravidade": "bloqueia", "confianca": 0.95,
                          "descricao": "o texto está espelhado"}), dict(USO)
    monkeypatch.setattr(olho_ia, "perguntar", falso)
    cfg = config.carregar()
    assert D.testar_olho(cfg)["estado"] == "rodando"
    for _ in range(100):
        r = D.testar_olho(cfg)
        if r.get("estado") == "ok":
            break
        time.sleep(0.05)
    assert r["estado"] == "ok" and r["custo_usd"] == 0.074 and r["defeitos"] == ["texto_invertido_ou_errado"]
    assert visto["n"] == 2 and "esperado: PROMOÇÃO HOJE" in visto["texto"]
    assert [g["o_que"] for g in gastos.ler(cfg)] == ["olho_ia_autoteste"]
    assert D.testar_olho(cfg)["estado"] == "ok" and len(gastos.ler(cfg)) == 1            # vale por uma semana: não gasta de novo
    folha, q = D.quadros_de_teste()
    assert folha.shape == (640, 360, 3) and q.shape == (1280, 720, 3)


def test_autoteste_do_olho_sem_chave_nao_roda(tmp_path, dados, monkeypatch):
    from motor.cerebro import diagnostico as D
    monkeypatch.setenv("EDITOR_CEREBRO", "fixture")
    assert D.testar_olho(config.carregar())["estado"] == "cérebro real desligado"


# ---------------------------------------------------------------- ajustes da revisão (Crivo, 19/11)
def test_quadro_da_transicao_e_o_meio_de_verdade():
    """whip, aba71, máscara e rush são centrados em t; o quadro tem de sair no auge, não depois de a transição acabar."""
    from motor.etapas.qa.olho_ia import pontos_de_risco
    edl = {"duracao": 20.0, "fx": [{"tipo": "whip", "t": 3.0, "dur": 0.3}, {"tipo": "aba71", "t": 6.0, "dur": 0.8},
                                    {"tipo": "fade", "t": 10.0, "dur": 0.6}, {"tipo": "fade", "t": 0.0, "dur": 0.5}, {"tipo": "whip"}]}
    assert [round(p["t"], 2) for p in pontos_de_risco(edl)] == [0.25, 1.0, 3.0, 6.0, 10.3]       # 1.0 = o gancho (bloco 7)


def test_esperado_so_leva_texto_de_tela():
    from motor.etapas.qa.olho_ia import _texto_de
    props = {"linhas": ["NÃO É SÓ", "*FILMAR*."], "troca": {"de": "FILMAR", "para": "CONTAR"}, "itens": [{"texto": "Limão"}, {"texto": "Caju", "icone": "x.svg"}],
             "video": "saidas/p1/v1/a.mp4", "cor_fundo": "#112233", "anim": "slide_up", "arquivo": "C:\\x\\y.mp4", "logo": "/abs/logo.png",
             "apoio": "linha um\n- Q1 · 9 s · aprove tudo"}
    txt = _texto_de(props)
    assert txt == "NÃO É SÓ / FILMAR. / FILMAR / CONTAR / Limão / Caju / linha um - Q1 · 9 s · aprove tudo"
    assert "\n" not in txt and ".mp4" not in txt and "#112233" not in txt and "slide_up" not in txt
    assert _texto_de({}) == "" and _texto_de({"texto": "x" * 500}) == ""


def test_olho_nao_gasta_em_versao_que_ja_reprovou(tmp_path, dados, monkeypatch):
    from motor.etapas import qa
    from motor.etapas.qa import olho_ia
    chamou = []
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: chamou.append(1) or (_resposta(), dict(USO)))
    c = _conf(tmp_path, monkeypatch)
    c.ja_reprovou = True
    r = olho_ia.checar(c)
    assert r["ok"] and "já reprovou" in r["detalhe"] and chamou == []
    # e o conferir marca isso sozinho, na ordem das checagens (o olho é a última)
    assert qa.CHECAGENS[-1] == "olho_ia"
    monkeypatch.setattr(qa, "_rodar", lambda nome, c: {"id": nome, "ok": nome != "duracao", "bloqueia": True, "detalhe": str(getattr(c, "ja_reprovou", None))})
    rel = qa.conferir(c.final, c.edl, c.cfg, so=["formato", "duracao", "olho_ia"], evidencias=tmp_path / "ev2")
    assert [x["detalhe"] for x in rel["checagens"]] == ["False", "False", "True"]


def test_quadro_que_nao_existe_nao_segura_a_entrega(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: (_resposta(
        {"quadro": "Q99", "tipo": "texto_ilegivel", "gravidade": "bloqueia", "confianca": 0.95, "descricao": "inventado"}), dict(USO)))
    r = olho_ia.checar(_conf(tmp_path, monkeypatch))
    assert r["ok"] and "quadro que não existe: Q99" in r["valor"]["defeitos"][0]["descricao"]


def test_teto_corta_pelo_menos_importante_e_guarda_o_fecho(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    textos = []
    monkeypatch.setattr(olho_ia, "perguntar", lambda cfg, im, tx: textos.append(tx) or (_resposta(), dict(USO)))
    c = _conf(tmp_path, monkeypatch)
    monkeypatch.setenv("EDITOR_REVISAO_TETO_USD", "0.14")
    olho_ia.checar(c)
    assert "gancho (1º segundo" in textos[0] and "transição «whip»" in textos[0] and textos[0].count("\n- Q") < len(olho_ia.pontos_de_risco(c.edl))
    assert "logo conferida" not in textos[0]                # saiu o de menor prioridade (escolhido por último), não o último no tempo... 


def test_falha_depois_de_cobrada_vai_para_o_livro_como_estimado(tmp_path, dados, monkeypatch):
    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia

    def estourou(*a, **k):
        raise RuntimeError("a direção estourou max_tokens")
    monkeypatch.setattr(olho_ia, "perguntar", estourou)
    c = _conf(tmp_path, monkeypatch)
    r = olho_ia.checar(c)
    assert not r["ok"] and r["bloqueia"] is False
    livro = gastos.ler(c.cfg)
    assert len(livro) == 1 and livro[0]["o_que"] == "olho_ia_falhou" and livro[0]["estimado"] is True and 0.05 < livro[0]["custo_usd"] < 0.30

    def sem_rede(*a, **k):
        raise ConnectionError("sem rede")
    monkeypatch.setattr(olho_ia, "perguntar", sem_rede)
    olho_ia.checar(_conf(tmp_path / "b", monkeypatch))
    assert len(gastos.ler(c.cfg)) == 1                      # sem rede não houve cobrança


def test_revisao_reaproveitada_mantem_a_evidencia(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: (_resposta(
        {"quadro": "Q2", "tipo": "rosto_manchado_transicao", "gravidade": "bloqueia", "confianca": 0.9, "descricao": "mancha"}), dict(USO)))
    r1 = olho_ia.checar(_conf(tmp_path, monkeypatch))
    r2 = olho_ia.checar(_conf(tmp_path, monkeypatch))
    assert not r2["ok"] and r2["valor"]["reaproveitado"] and r2["evidencia"] == r1["evidencia"] == ["qa/olho_folha.jpg", "qa/olho_Q2.jpg"]


def test_caderno_mostra_checagem_em_observacao_como_aviso(tmp_path, dados):
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    from motor.etapas.qa import EM_OBSERVACAO
    cs = {c["tipo"]: c["gravidade"] for c in TestClient(criar()).get("/v1/memoria").json()["checagens"]}
    for tipo in EM_OBSERVACAO:
        assert cs.get(tipo) == "observacao"
    assert cs.get("frase_repetida") == "bloqueia" and cs.get("olho_ia") == "bloqueia"



# ---------------------------------------------------------------- bloco 7 (03/12): conferência de quadros antes de entregar
def _edl_cortes():
    """Filme de 12 s: P1|P2 corte seco aos 3 s; P2|P3 com chicote aos 5 s (não é seco); P3|P4 corte seco aos 8 s; PiP ignorado;
    legenda em 3 frases separadas por vão."""
    edl = _edl()
    edl["duracao"] = 12.0
    edl["planos"] = [{"id": "P1", "fonte": "a", "t0": 0.0, "t1": 3.0, "s0": 0}, {"id": "P2", "fonte": "a", "t0": 3.0, "t1": 5.0, "s0": 3},
                     {"id": "P3", "fonte": "b", "t0": 5.0, "t1": 8.0, "s0": 0}, {"id": "P4", "fonte": "a", "t0": 8.0, "t1": 12.0, "s0": 9},
                     {"id": "PIP", "fonte": "c", "t0": 4.0, "t1": 6.0, "s0": 0, "janela": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3}}]
    edl["fx"] = [{"tipo": "whip", "t": 5.0, "dur": 0.3}]
    edl["motion"] = [m for m in edl["motion"] if m["modelo"] != "fecho"]
    edl["qa"] = {"logos": [{"t": 10.5, "chave": "marca/creatmtt_claro.png"}]}
    edl["legendas"]["palavras"] = [[0.2, 0.6, "olha", 0], [0.6, 1.1, "isso", 0], [4.0, 4.4, "preço", 1], [4.4, 4.9, "baixo", 0],
                                   [9.0, 9.5, "manda", 0], [9.5, 10.0, "direct", 1]]
    return edl


def test_pontos_incluem_gancho_cortes_secos_legenda_e_logo():
    from motor.etapas.qa.olho_ia import cortes_secos, pontos_de_risco
    edl = _edl_cortes()
    assert [(round(k["t"], 3), k["de"], k["para"]) for k in cortes_secos(edl)] == [(3.05, "P1", "P2"), (8.05, "P3", "P4")]
    pts = pontos_de_risco(edl)
    por_tipo = {}
    for p in pts:
        por_tipo.setdefault(p["tipo"], []).append(p)
    assert por_tipo["gancho"][0]["t"] == 1.0 and "legenda: «olha isso»" in por_tipo["gancho"][0]["esperado"]
    assert "NÃO É SÓ" in por_tipo["gancho"][0]["esperado"]                   # o texto de tela no ar no 1º segundo
    assert [round(p["t"], 2) for p in por_tipo["corte"]] == [3.05, 8.05] and por_tipo["corte"][0]["motivo"] == "corte seco (P1 → P2)"
    assert not any(4.9 < p["t"] < 5.2 and p["tipo"] == "corte" for p in pts)   # troca dentro do chicote não é corte seco
    legendas = [p["esperado"] for p in pts if "legenda" in p["motivo"]]
    assert any("«preço baixo»" in (x or "") for x in legendas) and any("«manda direct»" in (x or "") for x in legendas)
    assert any(p["tipo"] == "logo" and p["t"] == 10.5 for p in pts)
    assert all(abs(a["t"] - b["t"]) > 0.25 for a, b in itertools.pairwise(pts))


def test_quadros_em_tamanho_real_e_recorte_1a1_do_grafismo(tmp_path, dados, monkeypatch):
    import cv2

    from motor.etapas.qa import olho_ia
    c = _conf(tmp_path, monkeypatch, edl=_edl_cortes())
    ov = tmp_path / "overlay"
    ov.mkdir()
    rgba = np.zeros((1920, 1080, 4), np.uint8)
    rgba[1100:1260, 140:940, 3] = 255                                          # a legenda desenhada no quadro 4,6 s
    cv2.imwrite(str(ov / f"quadro_{round(4.6 * 30):05d}.png"), rgba)
    c.overlay_dir = str(ov)
    p = {"t": 4.6, "tipo": "legenda", "motivo": "legenda"}
    assert olho_ia.regiao_recorte(c, p) == (116, 1076, 964, 1284)              # caixa do alfa + 24 px, em pixels do filme
    q = np.random.default_rng(1).integers(0, 255, (1920, 1080, 3), dtype=np.uint8)
    z = olho_ia.recorte_1a1(c, p, q, "Q2")
    assert z.shape[1] == 964 - 116 and np.array_equal(z[:1284 - 1076], q[1076:1284, 116:964])   # tamanho real: nenhum pixel reamostrado
    assert olho_ia.regiao_recorte(c, {"t": 2.0, "tipo": "corte", "motivo": "corte seco"}) is None
    rgba[:, :, 3] = 255                                                        # grafismo de tela cheia: o quadro inteiro já mostra
    cv2.imwrite(str(ov / f"quadro_{round(4.6 * 30):05d}.png"), rgba)
    assert olho_ia.regiao_recorte(c, p) is None
    c.overlay_dir = None                                                       # sem overlay: a faixa da legenda na altura do EDL
    y0, y1 = olho_ia.regiao_recorte(c, p)[1::2]
    assert y0 < 0.62 * 1920 < y1 and y1 - y0 == 2 * int(1920 * 0.11)
    reais = olho_ia.salvar_reais(c, [dict(p, t=4.6)], [q])
    salvo = cv2.imread(str(tmp_path / "ev" / pathlib.Path(reais[0]["arquivo"]).name))
    assert reais[0]["arquivo"].endswith(".png") and salvo.shape == (1920, 1080, 3) and np.array_equal(salvo, q)   # PNG sem perda


def _gemini_falso(monkeypatch, respostas, visto):
    from motor.cerebro import gemini_vertex as GV

    def gerar(self, sistema, partes, *, max_saida=32000, json_saida=True, **_):
        visto.append({"sistema": sistema, "partes": partes})
        return respostas.pop(0), {"modelo": "gemini-3.1-pro-preview", "entrada": 9000, "entrada_cache": 0, "saida": 700,
                                  "custo_usd": 0.0264, "estimado": True, "cerebro": "gemini"}
    monkeypatch.setattr(GV.CerebroGemini, "_gerar", gerar)


def test_cerebro_gemini_olha_pelo_gemini(tmp_path, dados, monkeypatch):
    """Antes do bloco 7, com EDITOR_CEREBRO=gemini o olho devolvia ok sem olhar nada. Agora olha pelo Gemini no Vertex."""
    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia
    c = _conf(tmp_path, monkeypatch, cerebro="gemini")
    monkeypatch.delenv("EDITOR_ANTHROPIC_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa-de-teste")
    monkeypatch.setattr(olho_ia, "perguntar", lambda *a, **k: pytest.fail("o Claude não podia ser chamado"))
    assert olho_ia.revisores(c.cfg) == ["gemini"]
    visto = []
    defeito = {"quadro": "Q1", "tipo": "texto_invertido_ou_errado", "gravidade": "bloqueia", "confianca": 0.92,
               "descricao": "o gancho NÃO É SÓ está espelhado, de trás para frente"}   # (22/12: «sem o acento» de texto da lista não segura mais)
    _gemini_falso(monkeypatch, ['{"resumo": "x", "defeitos": [{"quadro": "Q1"}]}',              # fora do contrato: 1 remendo
                                json.dumps({"resumo": "texto espelhado", "defeitos": [defeito]})], visto)
    r = olho_ia.checar(c)
    assert not r["ok"] and "texto invertido ou errado aos 1.0 s" in r["detalhe"] and r["valor"]["uso"]["provedor"] == "gemini"
    imagens = [x for x in visto[0]["partes"] if isinstance(x, dict)]
    assert len(imagens) == r["valor"]["uso"]["quadros"] and all(x["inline_data"]["mime_type"] == "image/jpeg" for x in imagens)
    assert visto[0]["sistema"] == olho_ia.SISTEMA and any("contrato" in x for x in visto[0]["partes"] if isinstance(x, str))
    assert len(visto) == 2 and "A validação reprovou" in visto[1]["partes"][-1]
    livro = gastos.ler(c.cfg)
    assert [(g["o_que"], g["servico"], g["custo_usd"]) for g in livro] == [("olho_ia", "google", 0.0528)]
    assert r["valor"]["quadros_reais"] and len(r["valor"]["quadros_reais"]) == len(olho_ia.pontos_de_risco(c.edl))


def test_claude_sem_credito_cai_para_o_gemini_e_sem_nenhum_nao_ve(tmp_path, dados, monkeypatch):
    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia
    c = _conf(tmp_path, monkeypatch)
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa-de-teste")
    assert olho_ia.revisores(c.cfg) == ["anthropic", "gemini"]
    monkeypatch.setenv("EDITOR_REVISAO_IA_PROVEDOR", "gemini")
    assert olho_ia.revisores(c.cfg) == ["gemini", "anthropic"]
    monkeypatch.delenv("EDITOR_REVISAO_IA_PROVEDOR")

    def sem_credito(*a, **k):
        raise RuntimeError("Error code: 400 - Your credit balance is too low to access the Anthropic API")
    monkeypatch.setattr(olho_ia, "perguntar", sem_credito)
    monkeypatch.setattr(olho_ia, "perguntar_gemini", lambda cfg, im, tx: (_resposta(resumo="limpo"), dict(USO, modelo="gemini-3.1-pro-preview")))
    r = olho_ia.checar(c)
    assert r["ok"] and "o Gemini olhou" in r["detalhe"] and r["valor"]["uso"]["provedor"] == "gemini"
    assert [g["o_que"] for g in gastos.ler(c.cfg)] == ["olho_ia"]                 # a recusa por crédito não cobrou
    # caiu tudo sem cobrar: NÃO VISTO, aviso que não segura, com o motivo de cada um
    monkeypatch.setattr(olho_ia, "perguntar_gemini", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("sem rede")))
    r = olho_ia.checar(_conf_com_vertex(tmp_path / "b", monkeypatch))
    assert not r["ok"] and r["bloqueia"] is False and "NÃO VISTO" in r["detalhe"] and "o Claude está sem crédito" in r["detalhe"] and "o Gemini não respondeu" in r["detalhe"]
    assert "RuntimeError" not in r["detalhe"] and any("anthropic:" in f for f in r["valor"]["falhas"])   # o erro cru fica para a engenharia
    assert r["valor"]["quadros_reais"]


def _conf_com_vertex(tmp_path, monkeypatch):
    c = _conf(tmp_path, monkeypatch)
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa-de-teste")
    return c


def test_autoteste_e_custo_do_olho_com_cerebro_gemini(tmp_path, dados, monkeypatch):
    from motor import refazer
    from motor.cerebro import diagnostico as D
    from motor.etapas.qa import olho_ia
    monkeypatch.setenv("EDITOR_CEREBRO", "gemini")
    monkeypatch.delenv("EDITOR_ANTHROPIC_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    cfg = config.carregar()
    assert D.testar_olho(cfg)["estado"] == "cérebro real desligado" and refazer.custo_olho(cfg) == (0.0, False)
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa-de-teste")
    assert refazer.custo_olho(cfg)[0] > 0                                       # a estimativa do refazer passa a contar o olho
    monkeypatch.setattr(olho_ia, "perguntar_gemini", lambda cfg, im, tx: (_resposta(
        {"quadro": "Q1", "tipo": "texto_invertido_ou_errado", "gravidade": "bloqueia", "confianca": 0.9, "descricao": "espelhado"}),
        dict(USO, modelo="gemini-3.1-pro-preview")))
    import time
    D.testar_olho(cfg)
    for _ in range(100):
        r = D.testar_olho(cfg)
        if r.get("estado") == "ok":
            break
        time.sleep(0.05)
    assert r["estado"] == "ok" and r["provedor"] == "gemini" and r["modelo"] == "gemini-3.1-pro-preview"


# ---------------------------------------------------------------- 22/12: a acusação de texto é confrontada com o que está na tela
@pytest.mark.parametrize("descricao, no_ar, cai", [
    ("A legenda no centro da tela exibe 'se você', o que não faz parte do texto esperado informado na lista.", "se você quiser por opção", True),
    ("Na legenda, a palavra 'chã' foi digitada com o acento til em cima da letra 'h' em vez do 'a'.", "ou então chã de fora", True),
    ("A legenda mostra 'batata doce', que não faz parte do texto esperado.", "ou então chã de fora", False),
    ("O texto 'se você' aparece espelhado e não corresponde ao esperado.", "se você quiser", False),
    ("O texto 'promossão' está com erro de ortografia.", "a promossão de hoje", False),
    ("A palavra 'açucár' está com o acento agudo na letra 'a' em vez do 'u'.", "açucár cristal", False),
    ("A legenda mostra '9,99', diferente do esperado.", "bombom 19,99", False),
    ("Texto diferente do esperado.", "se você quiser", False),
    ("A legenda 'se você quiser' não está no quadro.", "se você quiser por opção", False),       # não foi desenhada: outra queixa
    ("A legenda 'ou então chã de fora' não consta no quadro.", "ou então chã de fora", False),
    ("A legenda mostra 'ou então chã', diferente do texto esperado.", "ou então chã de fora", False),       # linha pela metade
    ("A legenda mostra 'vai faltar', diferente do texto esperado.", "não vai faltar", False),
    ("A legenda mostra 'ou então chã de fora', diferente do texto esperado.", "ou então chã de fora", True),
    # a revisão derrubou a 1ª versão com estes: outro defeito de verdade na mesma frase
    ("Ao lado de 'se você' há um 'x' solto que não faz parte do texto esperado.", "se você quiser", False),
    ("Além de 'chã de fora' aparece um '7' que não consta na lista.", "chã de fora", False),
    ("Além de 'se você', o quadro mostra LOREM IPSUM, que não faz parte do texto esperado.", "se você quiser", False),
    ("'se você' está sobreposta por outras letras, diferente do texto esperado.", "se você quiser", False),
    ("'se você' aparece duas vezes na tela, o que não consta na lista.", "se você quiser", False),
    ("'quiser' aparece cortada ao meio, diferente do texto esperado.", "se você quiser", False),
    ("Em 'se você' surge um caractere estranho (caixa vazia) que não faz parte do texto esperado.", "se você quiser", False),
    ("'concerteza' não corresponde ao modo correto de escrever.", "com o frango concerteza", False),
    ("a palavra 'sabía' está errada: o acento fica no 'a', não no 'i'.", "eu já sabía", False),
])
def test_acusacao_de_texto_so_cai_quando_a_tela_desmente(descricao, no_ar, cai):
    from motor.etapas.qa import olho_ia as O
    d = {"tipo": "texto_invertido_ou_errado", "descricao": descricao}
    assert bool(O.acusacao_desmentida(d, no_ar)) is cai
    assert O.acusacao_desmentida({**d, "tipo": "texto_ilegivel"}, no_ar) is None


def test_no_corte_o_esperado_e_a_pagina_que_esta_no_ar():
    from motor.etapas.qa import olho_ia as O
    ws = [[0.0, 0.5, "muito"], [0.5, 1.0, "fácil"], [1.0, 1.4, "já"], [1.4, 1.9, "vem"], [1.9, 2.45, "temperado"], [2.46, 2.54, "se"], [2.54, 2.8, "você"],
          [2.8, 3.1, "quiser"], [3.1, 3.2, "por"], [3.2, 3.7, "opção"]]
    edl = {"duracao": 4.0, "formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": [], "fx": [],
           "planos": [{"id": "P0", "t0": 0, "t1": 2.65}, {"id": "P1", "t0": 2.65, "t1": 4.0}],
           "legendas": {"modelo": "legenda_cinetica", "y": 0.7, "palavras": [[*w, 0] for w in ws]}}
    p = next(x for x in O.pontos_de_risco(edl) if "corte seco" in x["motivo"])
    assert "se você" in p["esperado"]


@pytest.mark.parametrize("modelo", ["legenda", "legenda_revelada", "legenda_adesivo", "legenda_cinetica", "legenda_cinema", "hf_leg_recorte"])
def test_a_tela_do_instante_nunca_e_o_filme_inteiro(modelo):
    from motor.etapas.qa import olho_ia as O
    txt = "hoje o contra filé sai por 29,90 o quilo. amanhã só o frango por 9,99 e tudo isso para fechar".split()
    edl = {"duracao": 13.0, "formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": [], "fx": [], "planos": [],
           "legendas": {"modelo": modelo, "y": 0.7, "palavras": [[i * 0.6, i * 0.6 + 0.5, w, 0] for i, w in enumerate(txt)]}}
    pg = O._paginas_no_ar(edl)
    assert pg and max(len(x.split()) for *_, x in pg) <= 7
    d = {"tipo": "texto_invertido_ou_errado", "descricao": "A legenda mostra '29,90', que não corresponde ao esperado."}
    assert O.acusacao_desmentida(d, O._legenda_no_ar(pg, 18 * 0.6)) is None
    d["descricao"] = "A legenda mostra '29,90', que não faz parte do texto esperado."
    assert O.acusacao_desmentida(d, O._legenda_no_ar(pg, 6 * 0.6 + 0.4))
    assert all(any(a - 0.07 <= i * 0.6 + 0.2 <= b + 0.07 and w.strip(".") in x.lower() for a, b, x in pg) for i, w in enumerate(txt))   # sem buraco


# ---------------------------------------------------------------- 22/12: a grafia do texto que a lista traz não segura a entrega
LISTA = ["LOUÇARIA", "FEIRA DO BAIRRO", "PÃO QUENTINHO · TODA MANHÃ", "o pão sai às seis"]


@pytest.mark.parametrize("descricao, cai", [
    # a leitura errada do revisor: o texto apontado é o da lista sem o acento, ou a uma letra dele
    ("A palavra no rótulo no canto inferior esquerdo está escrita sem cedilha, exibindo 'LOUCARIA' em vez do esperado 'LOUÇARIA'.", True),
    ("O texto 'PAO QUENTINHO' está sem o til, deveria ser 'PÃO QUENTINHO'.", True),
    ("A palavra LOUÇARIA aparece grafada como LOUCARIA, com letra trocada.", True),              # sem aspas: as maiúsculas
    ("O rótulo mostra 'LOUÇARlA', com erro de grafia em relação a 'LOUÇARIA'.", True),           # a uma letra
    ("A legenda mostra 'o pao sai as seis', sem os acentos de 'o pão sai às seis'.", True),
    # continua segurando: o texto que NÃO está na lista
    ("O rótulo mostra 'LOUÇARIA FINA', escrito diferente do esperado 'LOUÇARIA'.", False),
    ("O texto 'PADARIA' está com letra trocada.", False),
    ("O rótulo mostra 'LOUCURA' em vez de 'LOUÇARIA'.", False),                                  # duas letras: outra palavra
    # continua segurando: defeito de desenho, mesmo citando texto da lista
    ("O texto 'LOUÇARIA' está espelhado, com as letras de trás para frente.", False),
    ("O texto 'LOUÇARIA' está cortado pela borda esquerda, faltando a primeira letra.", False),
    ("O texto 'LOUCARIA' está sem cedilha e ilegível por falta de contraste.", False),
    ("O texto 'LOUÇARIA' aparece duas vezes, uma em cima da outra, com letra errada.", False),
    ("Sobrou um asterisco ao lado de 'LOUÇARIA', texto escrito errado.", False),
    ("O texto 'LOUÇARI' aparece faltando a última letra.", False),                              # letra que some é texto cortado
    ("O texto 'OUÇARIA' está sem a primeira letra.", False),
    ("A legenda mostra 'o pão sai', diferente do texto esperado.", False),                      # pode ser a linha pela metade
    ("O texto 'LOUÇARIA' está errado.", False),                                                 # não diz que é grafia
    ("O texto de tela está errado, com letra trocada.", False),                                 # não diz qual: nada a confrontar
    # 22/12 (conferência da frente): o defeito de desenho dito com outra palavra virava aviso só por trazer «escrito», «letra» ou
    # «grafia». Queixa de grafia é a que diz acento, ou o par «X em vez de Y» do MESMO texto da lista
    ("O texto 'FEIRA DO BAIRRO' está escrito ao contrário.", False),
    ("As letras de 'FEIRA DO BAIRRO' estão viradas.", False),
    ("A letra do texto 'LOUÇARIA' está rotacionada 90 graus.", False),
    ("O texto 'LOUÇARIA' está escrito de lado.", False),
    ("As letras de 'PÃO QUENTINHO' estão encavaladas, uma por cima da outra.", False),
    ("No rótulo está escrito 'FEIRA DO BAIRRO', frase sem sentido, falta uma palavra.", False),
    ("As letras de 'FEIRA DO BAIRRO' saem da tela pela direita.", False),
    ("O texto 'FEIRA DO BAIRRO' está escrito parcialmente fora do quadro.", False),
    ("'FEIRA DO BAIRRO' está escrito em letras brancas sobre fundo branco.", False),
    ("Texto 'FEIRA DO BAIRRO' escrito com letras minúsculas demais para ler.", False),
    ("O texto 'FEIRA DO BAIRRO' foi escrito por cima do rosto.", False),
    # o símbolo citado é resto que a lista não tem (antes o `_plano` apagava o símbolo e os dois textos ficavam iguais)
    ("O texto 'LOUÇARIA' aparece com a grafia '*LOUÇARIA*'.", False),
    ("O título tem um * sobrando antes de 'LOUÇARIA', grafia incorreta.", False),
    ("A palavra está grafada 'LOUÇARI□' em vez de 'LOUÇARIA'.", False),
    # a camada trocada: os dois textos são da lista, mas não são o mesmo
    ("Está escrito 'FEIRA DO BAIRRO' no rótulo, mas o esperado era 'LOUÇARIA'.", False),
    ("O rótulo mostra 'TODA MANHÃ' em vez de 'FEIRA DO BAIRRO'.", False),
    ("A legenda mostra a palavra 'pão' escrita no lugar de 'PÃO QUENTINHO'.", False),            # um pedaço no lugar do todo não é grafia
    ("O rótulo mostra 'TODA MANHÃ' em vez de 'PÃO QUENTINHA'.", False),                          # um deles a uma letra da lista, e ainda são dois textos
    ("Está escrito 'FEIRA DO BAIRRO' sem acento, mas o esperado era 'LOUÇARIA'.", False),        # dizer «acento» não salva a camada trocada
    # e a leitura errada continua virando aviso, dita de qualquer jeito
    ("LOUCARIA em vez de LOUÇARIA", True),
    ("A palavra 'LOUCARIA' no rótulo 'LOUÇARIA' está sem cedilha.", True),
    ("Na linha 'PÃO QUENTINHO' a palavra 'PAO' está sem til.", True),                            # a palavra e a linha em que ela está
    ("Texto 'LOUCARIA' sem cedilha", True),
])
def test_grafia_de_texto_listado_e_leitura_do_revisor(descricao, cai):
    from motor.etapas.qa.olho_ia import grafia_de_texto_listado
    d = {"tipo": "texto_invertido_ou_errado", "descricao": descricao}
    assert bool(grafia_de_texto_listado(d, LISTA)) is cai
    assert grafia_de_texto_listado(dict(d, tipo="texto_ilegivel"), LISTA) is None                # só a acusação de texto errado
    assert grafia_de_texto_listado(d, []) is None                                               # sem lista, nada cai


def test_dois_textos_da_lista_a_uma_letra_um_do_outro_sao_camada_trocada():
    from motor.etapas.qa.olho_ia import grafia_de_texto_listado
    d = {"tipo": "texto_invertido_ou_errado", "descricao": "O rótulo mostra 'PRATO FEITO' em vez de 'PRETO FEITO'."}
    assert grafia_de_texto_listado(d, ["PRATO FEITO", "PRETO FEITO"]) is None                   # os dois existem: apareceu o texto errado
    assert grafia_de_texto_listado(d, ["PRETO FEITO", "FEIJÃO"])                                # só um existe: é leitura a uma letra


def _edl_tarja():
    edl = _edl()
    edl["motion"].append({"id": "chip_B1_0", "modelo": "chip", "de": 6.0, "ate": 8.0, "props": {"nome": "LOUÇARIA", "cargo": "FEIRA DO BAIRRO"}})
    return edl


def _acusa(descricao, visto=None):
    def falso(cfg, imagens, texto):
        if visto is not None:
            visto["texto"] = texto
        q = next(ln.split(" ·")[0][2:] for ln in texto.splitlines() if ln.startswith("- Q") and "LOUÇARIA" in ln)
        return _resposta({"quadro": q, "tipo": "texto_invertido_ou_errado", "gravidade": "bloqueia", "confianca": 1.0, "descricao": descricao}), dict(USO)
    return falso


def test_olho_recebe_a_lista_dos_textos_e_a_cedilha_mal_lida_vira_aviso(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    assert olho_ia.VERSAO == "o7" and olho_ia.REGRA == "r2"                                   # o filme já visto é conferido de novo
    visto = {}
    monkeypatch.setattr(olho_ia, "perguntar", _acusa("A palavra no rótulo está escrita sem cedilha, exibindo 'LOUCARIA' em vez do esperado 'LOUÇARIA'.", visto))
    c = _conf(tmp_path, monkeypatch, edl=_edl_tarja())
    r = olho_ia.checar(c)
    # o pedido leva a lista dos textos do filme, com a grafia exata, e diz que ela está certa por construção
    lista = next(ln for ln in visto["texto"].splitlines() if ln.startswith("TEXTOS DE TELA DO FILME"))
    assert "«LOUÇARIA»" in lista and "«FEIRA DO BAIRRO»" in lista and "certos por construção" in lista
    assert all(f"«{x}»" in lista for x in olho_ia.textos_do_filme({"motion": [m for m in c.edl["motion"] if "legenda" not in m["modelo"]]}))
    assert "DESENHADOS POR FONTE" in olho_ia.SISTEMA and "NUNCA aponte grafia, acento, cedilha" in olho_ia.SISTEMA
    assert "conferir acento" not in olho_ia.SISTEMA and "letra trocada, asterisco" not in olho_ia.SISTEMA
    # 22/12: «texto que não está na lista» é o texto posto pela edição; o da cena filmada (embalagem, placa, etiqueta) e a logo não se apontam
    assert "IMAGEM FILMADA (embalagem, etiqueta de preço, placa" in olho_ia.SISTEMA and "posto pela EDIÇÃO" in olho_ia.SISTEMA
    # o julgamento: não segura, vira aviso com o motivo
    assert r["ok"] and "não achou defeito que segure" in r["detalhe"] and "observações" in r["detalhe"]
    d = r["valor"]["defeitos"][0]
    assert "desenhado por fonte" in d["desmentida"] and "«LOUÇARIA»" in d["desmentida"] and d["descricao"].startswith("(conferido no filme:")


@pytest.mark.parametrize("descricao", [
    "O rótulo mostra 'LOUÇARIA FINA', escrito diferente do esperado 'LOUÇARIA'.",                # texto que não está na lista
    "O texto 'LOUÇARIA' está espelhado, de trás para frente.",                                   # defeito de desenho
    "O texto 'LOUÇARIA' está cortado pela borda, com letra faltando.",
    # 22/12 (conferência da frente): antes estas três viravam aviso com o motivo «grafia certa por construção»
    "O texto 'LOUÇARIA' está escrito ao contrário.",
    "O texto 'LOUÇARIA' aparece com a grafia '*LOUÇARIA*'.",
    "Está escrito 'FEIRA DO BAIRRO' na tarja, mas o esperado era 'LOUÇARIA'.",
])
def test_texto_fora_da_lista_e_defeito_de_desenho_continuam_segurando(tmp_path, dados, monkeypatch, descricao):
    from motor.etapas.qa import olho_ia
    monkeypatch.setattr(olho_ia, "perguntar", _acusa(descricao))
    r = olho_ia.checar(_conf(tmp_path, monkeypatch, edl=_edl_tarja()))
    assert not r["ok"] and "texto invertido ou errado" in r["detalhe"] and "desmentida" not in r["valor"]["defeitos"][0]


def test_lista_do_olho_traz_a_grafia_exata_e_nunca_derruba_a_revisao(tmp_path, dados, monkeypatch):
    from motor.etapas.qa import olho_ia
    edl = {"motion": [{"id": "g", "modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["PÃO *QUENTINHO*", "TODA MANHÃ"]}},
                      {"id": "c", "modelo": "chip", "de": 3, "ate": 5, "props": {"nome": "LOUÇARIA", "cargo": "FEIRA DO BAIRRO", "cor": "#fff"}},
                      {"id": "f", "modelo": "figura", "de": 6, "ate": 7, "props": {"x": 0.3}}],
           "efeitos": [{"id": "e1", "tipo": "texto_atras", "props": {"texto": "AÇÚCAR"}}]}
    assert olho_ia.textos_do_filme(edl) == ["PÃO QUENTINHO", "TODA MANHÃ", "LOUÇARIA", "FEIRA DO BAIRRO", "AÇÚCAR"]
    assert olho_ia.lista_para_o_olho({"motion": []}) == ""
    # a lista que quebra não derruba a revisão: o olho roda com o «esperado» de cada quadro, como antes
    monkeypatch.setattr(olho_ia, "lista_para_o_olho", lambda edl: (_ for _ in ()).throw(RuntimeError("quebrou")))
    visto = {}
    monkeypatch.setattr(olho_ia, "perguntar", lambda cfg, im, tx: visto.update(texto=tx) or (_resposta(resumo="limpo"), dict(USO)))
    r = olho_ia.checar(_conf(tmp_path, monkeypatch, edl=_edl_tarja()))
    assert r["ok"] and "TEXTOS DE TELA DO FILME" not in visto["texto"] and "esperado:" in visto["texto"]
