"""22/12 (açougue v15 a v18): o cartão da janela pedido pelo dono vale mais que a legenda e o texto de tela do trecho dele. A montagem
diz onde ele cabe sem as camadas, o conserto reserva esse lugar no efeito e a legenda e o texto dão a vez; «o cartão não coube» por
causa deles nunca apaga o efeito. Tudo sintético."""
import copy

import numpy as np
import validar
from test_cartao_e_saidas_2212 import H, W, _camadas, _det, _edl, _px, sem_tela  # noqa: F401 - fixture

from motor.etapas import camadas as CAM
from motor.etapas import conserto_local as CL
from motor.etapas.montagem import efeitos as EFE
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import texto_caixas as TC

DIREITA = [[0.574, 0.52], [0.874, 0.52], [0.874, 0.745], [0.574, 0.745]]       # o único canto sem rosto do plano do açougue (v17)
CANTO = [[0.0556, 0.1187], [0.4556, 0.1187], [0.4556, 0.4188], [0.0556, 0.4188]]
NAO_COUBE = "a montagem não fez o efeito: nenhuma janela/tela achada no quadro e o cartão não coube ({}): o trecho entra como gravado"


def _filme(quad=None, motion=()):
    edl = _edl(motion)
    edl.update(versao="1", fontes={"C05": {"chave": "x/c05.mp4"}, "C03": {"chave": "x/c03.mp4"}}, voz=[], fx=[], sfx=[], trilha=None)
    edl["legendas"] = {"modelo": "legenda_cinetica", "y": 0.64, "palavras": [[0.6, 1.0, "pra", 0], [1.0, 1.3, "um", 0], [1.3, 1.9, "pós-ceia", 1], [1.9, 2.3, "eu", 0], [2.3, 2.6, "iria", 0]]}
    edl["origem"] = {"cerebro": "reencaixe", "de": "v5", "reencaixe": {"correcao": True},
                     "itens_pedido": [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "bloco": "B3", "ref": "j1", "entrou": True, "quando": [0.5, 2.5]}]}
    if quad:
        edl["efeitos"][0].update(quad=quad, cartao=True)
    return edl


def _linha(motivo):
    return [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "estado": "nao_atendido", "por": "edl", "motivo": motivo}]


def _legenda_bate(edl):
    cx = CAM.caixa_do_cartao(edl["efeitos"][0], W, H)
    lg = edl["legendas"]
    return any(CAM._cruza(tuple(r), cx) for cam in OV.camadas_legenda(edl) for pg in TC.layout_legenda(cam, W, H) if pg["de"] < 2.6 and pg["ate"] > 0.4
               for r in TC.posicionar(pg, float(cam["props"].get("y", lg["y"])), H))


def test_a_legenda_sobe_ou_desce_e_so_no_trecho_do_cartao():
    edl = _filme(DIREITA)
    assert _legenda_bate(edl)                                                # a legenda de hoje ocupa o lugar do cartão
    antes = copy.deepcopy(edl)
    notas = CAM.dar_lugar_ao_cartao(edl, edl["efeitos"][0])
    t0, t1, y = edl["legendas"]["y_trechos"][0]
    assert not _legenda_bate(edl) and any("legenda" in n and ("sobe" in n or "desce" in n) for n in notas)
    assert 0.30 <= y <= 0.80 and t0 <= 0.61 and t1 >= 2.5 and edl["legendas"]["y"] == 0.64 and edl["legendas"]["palavras"] == antes["legendas"]["palavras"]
    # cartão no canto de cima: a legenda não está no caminho e o filme fica igual
    alto = _filme(CANTO)
    igual = copy.deepcopy(alto)
    assert CAM.dar_lugar_ao_cartao(alto, alto["efeitos"][0]) == [] and alto == igual
    # efeito que não é cartão com lugar marcado: nada
    sem = _filme()
    assert CAM.dar_lugar_ao_cartao(sem, sem["efeitos"][0]) == [] and CAM.caixa_do_cartao(sem["efeitos"][0], W, H) is None


def test_o_texto_de_tela_espera_sai_antes_ou_sai():
    rot = lambda de, ate: {"id": "texto_B3_0", "modelo": "rotulo", "de": de, "ate": ate, "props": {"titulo": "CONTRAFILÉ", "x": 60, "y": 330}}  # noqa: E731
    espera = _filme(CANTO, [rot(2.0, 3.6)])                                 # nasce perto do fim do cartão: espera ele sair
    n = CAM.dar_lugar_ao_cartao(espera, espera["efeitos"][0])
    m = espera["motion"][0]
    assert m["de"] == 2.65 and m["ate"] == 4.0 and any("espera" in x for x in n)
    antes = _filme(CANTO, [rot(0.2, 2.4)])                                  # já lido quando o cartão entra: sai antes dele
    antes["efeitos"][0].update(de=1.5, ate=3.5)
    n = CAM.dar_lugar_ao_cartao(antes, antes["efeitos"][0])
    assert (antes["motion"][0]["de"], antes["motion"][0]["ate"]) == (0.2, 1.35) and any("sai antes" in x for x in n)
    meio = _filme(CANTO, [rot(0.4, 1.6)])                                   # nem dá para esperar nem acabou de ser lido: sai
    n = CAM.dar_lugar_ao_cartao(meio, meio["efeitos"][0])
    assert meio["motion"] == [] and any("sai" in x for x in n)
    fora = _filme(DIREITA, [rot(0.4, 1.6)])                                 # o rótulo do alto não cruza o cartão da direita: fica
    CAM.dar_lugar_ao_cartao(fora, fora["efeitos"][0])
    assert fora["motion"][0]["de"] == 0.4 and fora["motion"][0]["ate"] == 1.6


def test_a_montagem_diz_onde_o_cartao_cabe_sem_as_camadas(sem_tela, tmp_path, monkeypatch):
    edl = _edl()
    rel = sem_tela(edl, _camadas(tmp_path / "ov", [(0, 1100, W, 1400), (0, 200, W, 1000)]))       # legenda e texto tomam os cantos sem rosto
    assert not edl["efeitos"][0].get("cartao") and "canto livre" in rel[0]["sem_cartao"]
    dec = f"nenhuma janela/tela achada no quadro e o cartão não coube ({rel[0]['sem_cartao']})"[:160]      # o corte da conferência (pedido_atendido)
    m = CL._RE_CABE_EM.search(dec)
    x, y, lar = (float(v.replace(",", ".")) for v in m.groups())
    q = rel[0]["cartao_pede"]
    assert abs(q[0][0] - x) < 0.001 and abs(q[0][1] - y) < 0.001 and abs(q[1][0] - q[0][0] - lar) < 0.001
    # rosto no quadro todo: nem sem as camadas há canto, e a montagem não promete lugar
    monkeypatch.setattr(EFE, "_detector_rosto", _det((250, 380, 560, 640, 0.95)))
    edl = _edl()
    rel = sem_tela(edl, _camadas(tmp_path / "ov2", [(0, 1100, W, 1400)]))
    assert "cabe em" not in rel[0]["sem_cartao"] and "cartao_pede" not in rel[0]


def test_cartao_que_nao_coube_por_causa_da_legenda_ganha_o_lugar_e_nunca_sai_do_filme():
    edl = _filme()
    notas, falta = CL.consertar_itens_pedido(edl, _linha(NAO_COUBE.format("não sobra canto livre com as camadas; sem elas cabe em x 0,574 y 0,520 l 0,300")))
    e = edl["efeitos"][0]
    assert falta == [] and e["cartao"] is True and e["quad"][0] == [0.574, 0.52] and any("lugar reservado" in n and "legenda" in n for n in notas)
    assert (e["de"], e["ate"], e["plano"]) == (0.5, 2.5, "P1") and not _legenda_bate(edl)        # no mesmo trecho; a legenda deu a vez
    cx = _px(e["quad"])
    assert abs((cx[3] - cx[1]) / (cx[2] - cx[0]) - 4 / 3) < 0.02                                   # o cartão em pé de sempre
    assert not edl["origem"]["itens_pedido"][0].get("desistido")
    assert [x for x in validar.erros("edl", edl) if "efeitos" in x or "legendas" in x] == []       # o contrato aceita o lugar marcado


def test_medido_nos_quadros_da_fonte_quando_o_relatorio_e_de_antes(monkeypatch):
    """O relatório da v17 real só dizia «não sobra canto livre»: o conserto mede os rostos nos quadros da fonte."""
    monkeypatch.setattr(EFE, "_detector_rosto", _det((300, 420, 260, 430, 0.95)))                  # quem fala, no alto à esquerda
    monkeypatch.setattr(CL, "_quadro_da_fonte", lambda arq, s, p: np.zeros((960, 540, 3), np.uint8))
    fontes = type("F", (), {"video": lambda self, f: f"/nao/existe/{f}.mov"})()
    velho = NAO_COUBE.format("não sobra canto livre para o cartão")
    edl = _filme()
    notas, falta = CL.consertar_itens_pedido(edl, _linha(velho), fontes)
    assert falta == [] and edl["efeitos"][0]["cartao"] is True and len(edl["efeitos"][0]["quad"]) == 4 and any("lugar reservado" in n for n in notas)
    # a mesma queixa de novo: não reserva outra vez (uma por efeito) e segue o caminho de sempre
    notas, _ = CL.consertar_itens_pedido(edl, _linha(velho), fontes)
    assert not any("lugar reservado" in n for n in notas)
    # rosto no quadro todo: nem com a tela limpa há canto; aí vale a regra de antes (o diretor já tentou: sai com o aviso de núcleo)
    monkeypatch.setattr(EFE, "_detector_rosto", _det((100, 300, 880, 1200, 0.95)))
    cheio = _filme()
    notas, falta = CL.consertar_itens_pedido(cheio, _linha(velho), fontes)
    assert cheio["efeitos"] == [] and any("sai do filme" in n for n in notas)
    assert any(r.startswith("NÚCLEO DO CONCEITO FORA DO FILME") for r in cheio["qa"]["riscos"])


def test_a_janela_levada_para_outro_plano_volta_para_a_frase_dela(monkeypatch):
    monkeypatch.setattr(EFE, "_detector_rosto", _det())                                            # nenhum rosto: o canto de cima está livre
    monkeypatch.setattr(CL, "_quadro_da_fonte", lambda arq, s, p: np.zeros((960, 540, 3), np.uint8))
    fontes = type("F", (), {"video": lambda self, f: f"/nao/existe/{f}.mov"})()
    edl = _filme()
    edl["duracao"] = 8.0
    edl["planos"] = [{"id": "P1", "t0": 0.0, "t1": 4.0, "fonte": "C05", "s0": 36.0, "vel": 1.0}, {"id": "P2", "t0": 4.0, "t1": 8.0, "fonte": "C04", "s0": 3.0, "vel": 1.0}]
    it, e = edl["origem"]["itens_pedido"][0], edl["efeitos"][0]
    onde = CL.mudar_janela(edl, it, e, fontes, detectar=lambda am: (np.zeros((4, 2), np.float32), {}))        # o detector «vê» uma janela no P2
    assert onde and e["plano"] == "P2" and edl["origem"][CL.JANELA_VEIO] == {"j1": [0.5, 2.5, "P1"]}
    notas, falta = CL.consertar_itens_pedido(edl, _linha(NAO_COUBE.format("não sobra canto livre para o cartão")), fontes)
    assert falta == [] and (e["de"], e["ate"], e["plano"]) == (0.5, 2.5, "P1") and e["cartao"] is True and any("volta para a frase dela" in n for n in notas)
    assert it["quando"] == [0.5, 2.5] and it["plano"] == "P1"


def test_a_janela_que_o_olho_nao_ve_vira_cartao_marcado_antes_de_sair(monkeypatch):
    """Açougue v16: reforçada, sem outro plano, e o diretor já tinha tentado: saía do filme. Com as fontes, ganha o lugar marcado."""
    monkeypatch.setattr(EFE, "_detector_rosto", _det())
    monkeypatch.setattr(CL, "_quadro_da_fonte", lambda arq, s, p: np.zeros((960, 540, 3), np.uint8))
    monkeypatch.setattr(EFE, "detectar_janela_estavel", lambda q: (None, {}))
    fontes = type("F", (), {"video": lambda self, f: f"/nao/existe/{f}.mov"})()
    olho = [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "estado": "nao_atendido", "por": "olho", "justificativa": "não há janela"}]
    edl = _filme()
    edl["origem"][CL.MEMORIA_PEDIDO] = {"j1": CL.REFORCO_PEDIDO_MAX}                              # já foi reforçada
    notas, falta = CL.consertar_itens_pedido(edl, olho, fontes)
    assert falta == [] and edl["efeitos"][0]["cartao"] is True and edl["efeitos"][0]["quad"] and any("lugar reservado" in n for n in notas)
    sem = _filme()                                                                                 # sem as fontes não há como medir: a regra de antes
    sem["origem"][CL.MEMORIA_PEDIDO] = {"j1": CL.REFORCO_PEDIDO_MAX}
    notas, _ = CL.consertar_itens_pedido(sem, olho)
    assert sem["efeitos"] == [] and any("sai do filme" in n for n in notas)


def test_o_lugar_reservado_e_obstaculo_do_passo_do_rosto():
    from motor.etapas.montagem import rostos as RO
    edl = _filme(DIREITA)
    ob = RO._obstaculos(edl, W, H)
    assert len(ob) == 1 and ob[0][0] <= 0.5 and ob[0][1] >= 2.5 and ob[0][2] == CAM.caixa_do_cartao(edl["efeitos"][0], W, H)
    assert RO._obstaculos(_filme(), W, H) == []                                                    # janela sem lugar marcado: como antes


# ---------------------------------------------------------------- conferência de 22/12: o passo do rosto da pré-montagem
def _com_fonte(edl):
    """O filme do teste pronto para o passo do rosto (fonte e enquadre do plano; o detector e a leitura são falsos)."""
    edl["fontes"] = {"C05": {"chave": "/nao/existe.mov", "offset": 0.0}, "C03": {"chave": "/nao/existe2.mov", "offset": 0.0}}
    for p in edl["planos"]:
        p["enquadre"] = [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]
    return edl


def _passo_do_rosto(edl, rosto):
    from test_texto_fora_do_rosto import Detector, ler_vertical

    from motor.etapas.montagem import rostos as RO
    return RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=ler_vertical, atras_possivel=False)


def test_depois_do_passo_do_rosto_a_legenda_continua_fora_do_cartao():
    """Açougue v17 de verdade: o conserto subiu a legenda para sair do cartão, o passo do rosto viu rosto naquela altura, apagou o
    trecho e a legenda voltou para a altura do filme, em cima do cartão («pós-ceia» por cima do Prego)."""
    from motor.etapas.montagem import rostos as RO
    for rosto in ((0.30, 0.36, 0.30, 0.12), (0.30, 0.30, 0.30, 0.16)):      # o rosto de quem fala na altura para onde o conserto leva a legenda
        edl = _com_fonte(_filme(DIREITA))
        CAM.dar_lugar_ao_cartao(edl, edl["efeitos"][0])
        y_conserto = edl["legendas"]["y_trechos"][0]
        assert not _legenda_bate(edl) and edl["origem"][CAM.CARTAO_LEGENDA] == [y_conserto]       # a altura do conserto fica marcada: é provisória
        rel = _passo_do_rosto(edl, rosto)
        assert not rel.get("pulado") and not rel.get("erro")
        assert not _legenda_bate(edl), rosto                                 # depois do passo, nenhuma página do trecho toca o cartão
        assert rel["cruzamentos_previstos"]["depois"] == 0, rosto            # e a legenda também não fica no rosto (a altura é decidida com ele)
        assert not rel.get("legenda_no_cartao")                              # havia altura livre: nenhuma palavra precisou esperar
        assert [w[2] for w in edl["legendas"]["palavras"]] == ["pra", "um", "pós-ceia", "eu", "iria"]
        assert _passo_do_rosto(edl, rosto).get("pulado")                     # a segunda montagem não mexe de novo
        assert [x for x in validar.erros("edl", edl) if "efeitos" in x or "legendas" in x or "origem" in x] == []      # o contrato aceita a marca
    # o cartão que só o conserto reservou (legenda fora do caminho) também faz o passo rodar de novo: a marca muda com o lugar dele
    sem, com = _com_fonte(_filme()), _com_fonte(_filme(CANTO))
    assert RO.marca(sem) != RO.marca(com) and RO._marca_do_cartao(sem) == []


def test_a_altura_do_conserto_sem_a_marca_vale_como_decisao_e_nao_e_desfeita():
    """EDL consertado antes desta regra (sem `origem.cartao_legenda`): o trecho é tratado como decisão, e o cartão como obstáculo duro
    não deixa o alinhamento trocá-lo pela altura do filme, que cruza o cartão."""
    edl = _com_fonte(_filme(DIREITA))
    CAM.dar_lugar_ao_cartao(edl, edl["efeitos"][0])
    del edl["origem"][CAM.CARTAO_LEGENDA]
    rel = _passo_do_rosto(edl, (0.30, 0.36, 0.30, 0.12))
    assert not _legenda_bate(edl) and not rel.get("avisos_altura") and edl["legendas"]["y_trechos"][0][2] < 0.5      # o trecho fica
    assert len(edl["legendas"]["palavras"]) == 5 and not rel.get("legenda_no_cartao")             # e nenhuma palavra precisou esperar


def test_sem_altura_livre_a_legenda_espera_o_cartao_sair():
    """O cartão toma a faixa inteira da legenda: nenhuma altura serve. As palavras daquelas páginas esperam; o resto do filme fica."""
    edl = _com_fonte(_filme([[0.1, 0.2], [0.9, 0.2], [0.9, 0.8], [0.1, 0.8]]))
    edl["legendas"]["palavras"] += [[3.0, 3.3, "depois", 0, 1], [3.3, 3.7, "volta", 0]]
    assert any("não tem altura livre" in n for n in CAM.dar_lugar_ao_cartao(edl, edl["efeitos"][0])) and _legenda_bate(edl)
    rel = _passo_do_rosto(edl, (0.30, 0.02, 0.30, 0.10))
    assert not _legenda_bate(edl) and rel["legenda_no_cartao"]["tiradas"] == 5 and "espera o cartão da janela sair (5 palavras" in rel["resumo"]
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["depois", "volta"] and edl["efeitos"][0]["cartao"] is True      # o cartão fica


def test_filme_sem_cartao_reservado_o_passo_do_rosto_decide_como_antes():
    from motor.etapas.montagem import rostos as RO
    a, b = _com_fonte(_filme()), _com_fonte(_filme())
    b["origem"][CAM.CARTAO_LEGENDA] = [[0.6, 3.2, 0.4]]                      # marca velha sem trecho nem cartão: não muda nada
    ra, rb = _passo_do_rosto(a, (0.30, 0.50, 0.30, 0.16)), _passo_do_rosto(b, (0.30, 0.50, 0.30, 0.16))
    assert a["legendas"] == b["legendas"] and ra["mudou"] == rb["mudou"] and not RO._cartoes_no_ar(RO._obstaculos(a, W, H))


def test_sem_janela_veio_o_rastro_do_resolvedor_diz_o_plano_da_frase(monkeypatch):
    """Açougue v17 de verdade: a janela tinha mudado de plano ANTES de existir `janela_veio`, e o cartão era reservado no plano errado
    («pra um pós-ceia», não «contrafilé»). O plano em que a direção a pôs está em `origem.efeitos_assinatura`."""
    monkeypatch.setattr(EFE, "_detector_rosto", _det())
    monkeypatch.setattr(CL, "_quadro_da_fonte", lambda arq, s, p: np.zeros((960, 540, 3), np.uint8))
    fontes = type("F", (), {"video": lambda self, f: f"/nao/existe/{f}.mov"})()
    edl = _filme()
    edl["duracao"] = 8.0
    edl["planos"] = [{"id": "P1", "t0": 0.0, "t1": 4.0, "fonte": "C05", "s0": 36.0, "vel": 1.0}, {"id": "P2", "t0": 4.0, "t1": 5.6, "fonte": "C04", "s0": 3.0, "vel": 1.0},
                     {"id": "P3", "t0": 5.6, "t1": 8.0, "fonte": "C04", "s0": 9.0, "vel": 1.0}]
    it, e = edl["origem"]["itens_pedido"][0], edl["efeitos"][0]
    e.update(de=0.5, ate=2.0, plano="P1")                                    # o conserto antigo levou a janela para o P1, sem anotar de onde
    it.update(quando=[0.5, 2.0], plano="P1")
    edl["origem"]["efeitos_assinatura"] = [{"id": "j1", "bloco": "B3", "tipo": "janela_tela", "plano": "P2", "de": 9.0, "ate": 11.0, "spec": {"dur": 2.2}}]
    notas, falta = CL.consertar_itens_pedido(edl, _linha(NAO_COUBE.format("não sobra canto livre para o cartão")), fontes)
    assert falta == [] and (e["de"], e["ate"], e["plano"]) == (4.0, 5.6, "P2") and e["cartao"] is True      # o plano da frase, no tempo de HOJE
    assert any("volta para a frase dela (plano P2)" in n for n in notas) and it["plano"] == "P2"
    # rastro que aponta para um plano que não existe mais, ou para o plano de agora: o cartão é reservado onde a janela está
    for plano in ("P9", "P1"):
        outro = _filme()
        outro["origem"]["efeitos_assinatura"] = [{"id": "j1", "plano": plano, "spec": {"dur": 2.2}}]
        CL.consertar_itens_pedido(outro, _linha(NAO_COUBE.format("não sobra canto livre para o cartão")), fontes)
        assert (outro["efeitos"][0]["de"], outro["efeitos"][0]["ate"], outro["efeitos"][0]["plano"]) == (0.5, 2.5, "P1") and outro["efeitos"][0]["cartao"] is True


def test_o_olho_nao_viu_a_janela_vira_cartao_ja_na_primeira_volta(monkeypatch):
    """23/12 (açougue v19 e v20): reforçar a janela colada numa tela que não existe custava uma montagem inteira, e a volta seguinte
    ainda levava a janela para cima da foto de banco do churrasco (v21)."""
    monkeypatch.setattr(CL, "_lugar_do_cartao_sem_camadas", lambda *a, **k: CANTO)
    olho = [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "estado": "nao_atendido", "por": "olho",
             "justificativa": "não há janela", "motivo": "não aparece no filme"}]
    edl = _filme()
    plano = edl["efeitos"][0]["plano"]
    notas, falta = CL.consertar_itens_pedido(edl, olho, fontes=object())
    e = edl["efeitos"][0]
    assert not falta and e["quad"] == CANTO and e["cartao"] is True and e["plano"] == plano and "lugar reservado" in notas[0]
    # sem as fontes (não dá para medir o canto), segue o caminho de sempre: reforça
    sem = _filme()
    notas, _ = CL.consertar_itens_pedido(sem, olho, fontes=None)
    assert not sem["efeitos"][0].get("cartao") and "reforçado" in notas[0]


def test_a_janela_nunca_vai_para_cima_da_imagem_de_apoio():
    edl = _filme()
    e = edl["efeitos"][0]
    foto = {"id": "PF", "t0": 6.0, "t1": 9.0, "fonte": "A1", "s0": 0.0, "vel": 1.0, "origem": "apoio"}
    fala = {**foto, "id": "PG", "t0": 9.0, "t1": 12.0, "fonte": "C05", "origem": None}
    edl["planos"] = [p for p in edl["planos"] if p["id"] == e["plano"]] + [foto, fala]

    class F:
        def video(self, f):
            return f
    acha = lambda am: (np.zeros((4, 2)), {})  # noqa: E731
    onde = CL.mudar_janela(edl, {"quando": [e["de"], e["ate"]]}, e, F(), detectar=acha, ler=lambda *a: np.zeros((4, 4, 3), np.uint8))
    assert onde and e["plano"] == "PG"                          # a foto estava mais perto, mas não serve
