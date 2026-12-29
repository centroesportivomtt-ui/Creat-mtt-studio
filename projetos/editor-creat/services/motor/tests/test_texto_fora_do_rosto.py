"""09/12: o texto sai de cima do rosto ANTES do render (passo `rostos` da montagem) e o fundo do fecho fica desfocado.

Sintéticos, sem rede e sem navegador: o detector de rosto e a leitura de quadro são falsos (rosto numa posição conhecida
na fonte), a caixa do texto vem da conta de layout do kit (`texto_caixas`, que só lê as fontes do kit).
"""
import copy
import types

import numpy as np
import pytest

from motor.etapas import montagem as MONT
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import texto_caixas as TC

W, H = 1080, 1920


class Detector:
    """Devolve sempre o mesmo rosto (x, y, w, h normalizados no quadro da fonte)."""
    nome = "falso"

    def __init__(self, caixas):
        self.caixas = caixas

    def detectar(self, bgr):
        return [list(c) + [0.9] for c in self.caixas]


class Quebrado:
    nome = "quebrado"

    def detectar(self, bgr):
        raise RuntimeError("modelo corrompido")


def ler_vertical(fid, s):
    return np.zeros((960, 540, 3), np.uint8)          # fonte vertical 9:16: a janela do plano é o quadro inteiro


def edl_base(y_leg=0.74):
    pal = [[0.25, 0.41, "vamos", 0], [0.41, 0.62, "fazer", 0], [0.62, 0.68, "a", 0], [0.66, 0.98, "magia", 0],
           [0.98, 1.48, "acontecer", 1], [3.0, 3.3, "lá", 0], [3.3, 3.5, "do", 0], [3.5, 4.0, "centro", 1]]
    return {
        "versao": "1", "projeto": "p_teste", "formato": {"w": W, "h": H, "fps": 30}, "duracao": 6.0,
        "fontes": {"C01": {"chave": "/nao/existe.mov", "offset": 0.0}},
        "planos": [{"id": "P00", "t0": 0.0, "t1": 6.0, "fonte": "C01", "s0": 0.0, "vel": 1.0,
                    "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}],
        "motion": [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3,
                    "props": {"sobrelinha": "// creat.MTT", "linhas": ["A MAGIA VAI ACONTECER"], "y": 0.42}},
                   {"id": "rot", "modelo": "rotulo", "de": 0.4, "ate": 2.6, "props": {"titulo": "SUPER KAL", "x": 60, "y": 330}}],
        "legendas": {"modelo": "legenda_cinetica", "y": y_leg, "palavras": pal},
    }


ROSTO_MEIO = (0.32, 0.28, 0.36, 0.20)       # no filme: x 346..734, y 538..922 (o título em y 0,42 passa na boca)


def _prot(rosto_norm):
    x, y, w, h = rosto_norm
    return RO.protegido((x * W, y * H, (x + w) * W, (y + h) * H), H)


def test_rosto_no_meio_o_titulo_sai_de_cima_e_fica_na_zona():
    edl = edl_base()
    antes = TC.caixa_gancho(edl["motion"][0]["props"])
    assert RO.cobertura([antes], _prot(ROSTO_MEIO)) > 0.1            # o defeito do Super Kal v5, reproduzido
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    g = edl["motion"][0]
    cx = TC.caixa_gancho(g["props"])
    assert RO.cobertura([cx], _prot(ROSTO_MEIO)) == 0.0
    assert cx[1] >= TC.ZONA["topo"] - RO.TOL_ZONA and cx[3] <= H - TC.ZONA["base"] + RO.TOL_ZONA
    assert any(m["texto"] == "gancho" for m in rel["mudou"])
    assert rel["cruzamentos_previstos"]["depois"] < rel["cruzamentos_previstos"]["antes"]
    assert rel["cruzamentos_previstos"]["depois"] == 0
    assert edl["origem"]["texto_rosto"]["algo"] == RO.ALGO and rel["resumo"].startswith("Texto encaixado fora do rosto")
    # o rótulo no topo não é atropelado pelo título
    rot = TC.caixa_rotulo(edl["motion"][1]["props"])
    assert RO.sobrepoe(cx, rot) == 0.0


def test_legenda_tambem_sai_do_rosto_e_fica_na_zona():
    edl = edl_base()
    RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    prot = _prot(ROSTO_MEIO)
    for cam in OV.camadas_legenda(edl):
        for pg in TC.layout_legenda(cam):
            rects = TC.posicionar(pg, cam["props"]["y"])
            assert RO.cobertura(rects, prot) <= RO.EPS, (cam["id"], cam["props"])
            assert min(r[1] for r in rects) >= TC.ZONA["topo"] - RO.TOL_ZONA
            assert max(r[3] for r in rects) <= H - TC.ZONA["base"] + RO.TOL_ZONA
            # e a legenda não bate no título que divide a tela com ela
            g = next(m for m in edl["motion"] if m["modelo"] == "gancho")
            if pg["de"] < g["ate"]:
                assert all(RO.sobrepoe(r, TC.caixa_gancho(g["props"])) == 0.0 for r in rects)


def alturas(edl) -> list[float]:
    """As alturas (centro do bloco, fração da tela) em que o kit desenha a legenda, já com as travas dele."""
    return sorted({round(RO._meio(pg, float(cam["props"]["y"]), H), 2) for cam in OV.camadas_legenda(edl) for pg in TC.layout_legenda(cam)})


def test_sem_rosto_nada_muda():
    edl = edl_base()
    ref = copy.deepcopy(edl)
    rel = RO.encaixar(edl, None, None, detector=Detector([]), ler=ler_vertical, atras_possivel=False)
    assert rel["rostos"] == 0 and edl["motion"] == ref["motion"]
    # 23/12: sem rosto a altura única do filme também é decidida (a da direção caía no fim da zona: 1 linha embaixo, 3 linhas em cima)
    assert not edl["legendas"].get("y_trechos") and alturas(edl) == [edl["legendas"]["y"]]


def test_rosto_fora_do_caminho_do_texto_nada_muda():
    edl = edl_base(y_leg=0.74)
    ref = copy.deepcopy(edl)
    rosto_alto = (0.36, 0.155, 0.28, 0.075)       # rosto pequeno lá em cima (entre o rótulo e o título)
    RO.encaixar(edl, None, None, detector=Detector([rosto_alto]), ler=ler_vertical, atras_possivel=False)
    assert edl["motion"] == ref["motion"]
    assert abs(edl["legendas"]["y"] - ref["legendas"]["y"]) <= 0.08 and not edl["legendas"].get("y_trechos") and alturas(edl) == [edl["legendas"]["y"]]


def test_detector_quebrado_nao_muda_nada():
    edl = edl_base()
    ref = copy.deepcopy(edl)
    rel = RO.encaixar(edl, None, None, detector=Quebrado(), ler=ler_vertical, atras_possivel=False)
    assert rel["rostos"] == 0 and edl["motion"] == ref["motion"] and alturas(edl) == [edl["legendas"]["y"]]     # como o filme sem rosto


def test_erro_no_passo_nao_derruba_a_montagem(monkeypatch):
    edl = edl_base()
    ref = copy.deepcopy(edl)

    def explode(*a, **k):
        raise MemoryError("sem memória")
    monkeypatch.setattr(MONT.ROSTOS, "encaixar", explode)
    rel = MONT.encaixar_texto(edl, None, types.SimpleNamespace(dados="/nao/existe"))
    assert "MemoryError" in rel["erro"]
    assert edl["motion"] == ref["motion"] and edl["legendas"] == ref["legendas"]


def test_sem_detector_no_disco_nada_muda(monkeypatch, tmp_path):
    monkeypatch.delenv("EDITOR_YUNET", raising=False)
    edl = edl_base()
    ref = copy.deepcopy(edl)
    rel = RO.encaixar(edl, None, types.SimpleNamespace(dados=str(tmp_path)), ler=ler_vertical)
    assert rel.get("pulado") and "detector" in rel["motivo"]
    assert edl["motion"] == ref["motion"] and edl["legendas"] == ref["legendas"]


def test_segunda_rodada_no_mesmo_edl_nao_mexe():
    edl = edl_base()
    RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    depois = copy.deepcopy(edl)
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert rel.get("pulado")
    assert edl == depois


def test_sem_lugar_livre_vai_para_tras_da_pessoa_com_a_mascara():
    """Rosto enorme (selfie colado): nem embaixo nem em cima cabe; com o modelo de máscara o título vai para trás dela."""
    edl = edl_base()
    edl.pop("legendas")
    enorme = (0.05, 0.12, 0.9, 0.62)
    RO.encaixar(edl, None, None, detector=Detector([enorme]), ler=ler_vertical, atras_possivel=True)
    g = edl["motion"][0]
    assert g.get("atras") is True and g["props"]["y"] == RO.Y_ATRAS


# ---------------------------------------------------------------- 22/12: o título de trás que tem de entrar na frente
def _edl_tras(legenda=True):
    edl = edl_base()
    edl["motion"] = [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "atras": True,
                      "props": {"sobrelinha": None, "linhas": ["10 OFERTAS", "SEM COLA", "EM 60S"], "y": RO.Y_ATRAS, "cantos": True}}]
    if not legenda:
        edl.pop("legendas")
    return edl


ROSTO_ALTO = (0.30, 0.20, 0.40, 0.22)       # no filme: x 324..756, y 384..806 (o título de trás em y 0,30 fica em cima dele)


def _caixa_na_frente(edl, reserva):
    return RO._caixa_ds(TC.caixa_gancho(edl["motion"][0]["props"]), reserva[0] * H, reserva[1])


def test_titulo_de_tras_ganha_um_lugar_na_frente_fora_do_rosto():
    """Batida de loja do Super Kal, filme 1 (v8 e v10): a composição não conseguiu deixar o título legível atrás da pessoa e ele
    entrou na frente NO LUGAR DE TRÁS, em cima do rosto. O passo do rosto agora deixa escrito para onde ele vai na frente."""
    edl = _edl_tras()
    assert RO.cobertura([TC.caixa_gancho(edl["motion"][0]["props"])], _prot(ROSTO_ALTO)) > 0.3      # no lugar de trás: no rosto
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
    assert edl["motion"][0]["atras"] is True                         # continua de trás: quem decide quadro a quadro é a composição
    res = rel["reserva_frente"]["gancho"]
    assert res is not None and edl["origem"]["texto_rosto"]["reserva_frente"] == rel["reserva_frente"]
    cx = _caixa_na_frente(edl, res)
    assert RO.cobertura([cx], _prot(ROSTO_ALTO)) == 0.0 and cx[1] >= _prot(ROSTO_ALTO)[3]            # abaixo do queixo
    assert cx[1] >= TC.ZONA["topo"] - RO.TOL_ZONA and cx[3] <= H - TC.ZONA["base"] + RO.TOL_ZONA and cx[0] >= 0 and cx[2] <= W
    # a legenda fica FORA do lugar reservado (os dois planos, atrás e na frente, cabem na tela)
    from motor.etapas.montagem import overlay as OVL
    for pg in RO._paginas(OVL, edl, W, H):
        if pg["de"] < 2.3:
            y = float(pg["camada"]["props"].get("y", 0.62))
            assert all(RO.sobrepoe(cx, r) == 0 for r in TC.posicionar(pg, y, H)), (cx, TC.posicionar(pg, y, H))


def test_sem_rosto_o_titulo_de_tras_fica_no_lugar_da_direcao():
    edl = _edl_tras()
    rel = RO.encaixar(edl, None, None, detector=Detector([]), ler=ler_vertical, atras_possivel=True)
    assert rel["reserva_frente"] == {"gancho": [0.0, 1.0]}


def test_rosto_que_toma_a_tela_nao_ha_lugar_e_o_titulo_sai():
    edl = _edl_tras(legenda=False)
    rel = RO.encaixar(edl, None, None, detector=Detector([(0.02, 0.10, 0.96, 0.70)]), ler=ler_vertical, atras_possivel=True)
    assert rel["reserva_frente"] == {"gancho": None}
    from motor.etapas.montagem import comp as COMP
    assert COMP.lugar_na_frente(edl, 0.0, 2.3) is None               # a composição não desenha o título (em vez de tapar o rosto)


def test_filme_sem_recorte_o_titulo_vira_titulo_da_frente_pelo_caminho_de_sempre():
    """A conferência reprovou o recorte (`origem.sem_atras`, posto pelo conserto grátis): o título de trás vira título da frente,
    fora do rosto, e NÃO volta para trás mesmo com o modelo de máscara no disco (era o vai e volta da v7 à v10)."""
    edl = _edl_tras()
    edl["origem"] = {"sem_atras": True}
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
    g = edl["motion"][0]
    assert "atras" not in g and "reserva_frente" not in rel
    assert RO.cobertura([TC.caixa_gancho(g["props"])], _prot(ROSTO_ALTO)) == 0.0
    assert any(m["texto"] == "gancho" for m in rel["mudou"])
    depois = copy.deepcopy(edl)
    assert RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True).get("pulado")
    assert edl == depois


def test_filme_sem_recorte_com_dois_titulos_o_segundo_nao_fica_solto_no_rosto():
    """(revisão) Este passo encaixa UM título da frente. Com o gancho da frente no filme, o título de trás de um efeito continua
    marcado de trás e ganha reserva fora do rosto (a composição o desenha na frente por ela), em vez de virar frente em y 0,30."""
    edl = edl_base()
    edl["motion"].append({"id": "ef_b1_0", "modelo": "gancho", "de": 3.0, "ate": 5.0, "atras": True,
                          "props": {"sobrelinha": None, "linhas": ["SEM COLA"], "y": RO.Y_ATRAS}})
    edl["origem"] = {"sem_atras": True}
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
    ef = edl["motion"][-1]
    assert ef["atras"] is True and "atras" not in edl["motion"][0]
    res = rel["reserva_frente"]["ef_b1_0"]
    assert res is not None
    cx = RO._caixa_ds(TC.caixa_gancho(ef["props"]), res[0] * H, res[1])
    assert RO.cobertura([cx], _prot(ROSTO_ALTO)) == 0.0
    from motor.etapas.montagem import comp as COMP
    assert COMP.lugar_na_frente(edl, 3.0, 5.0) == (res[0], res[1])


def test_legenda_que_toca_o_titulo_espera_ele_sair():
    """Batida de loja, filme 1 v11 (reconstituído): título em 923-1321 px e a legenda do começo em 1252-1480, 69 px por cima dele."""
    edl = _edl_tras()
    g = edl["motion"][0]
    g.pop("atras")
    g["props"].update(y=0.5844, tamanho=121)
    edl["legendas"].update(y=0.72, modelo="legenda_adesivo")        # a adesivo não se afasta sozinha do título (a cinética sim)
    assert RO.legenda_toca_o_titulo(OV, edl, g, W, H)
    g["props"]["y"] = 0.2                                           # título lá em cima: não toca
    assert not RO.legenda_toca_o_titulo(OV, edl, g, W, H)


def test_no_encaixe_a_legenda_que_ainda_toca_o_titulo_movido_espera_e_o_filme_fica_como_estava():
    edl = _edl_tras()
    edl["origem"] = {"sem_atras": True}
    edl["legendas"].update(y=0.63, modelo="legenda_adesivo")
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
    g = edl["motion"][0]
    assert RO.cobertura([TC.caixa_gancho(g["props"])], _prot(ROSTO_ALTO)) == 0.0
    if rel.get("legenda_no_titulo"):                                # tocava: as palavras ditas com o título na tela saíram
        assert rel["legenda_no_titulo"]["tiradas"] == 5 and [w[2] for w in edl["legendas"]["palavras"]] == ["lá", "do", "centro"]
    assert not RO.legenda_toca_o_titulo(OV, edl, g, W, H)           # de um jeito ou de outro, no fim não toca
    depois = copy.deepcopy(edl)
    assert RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True).get("pulado")
    assert edl == depois


def test_legenda_que_cabe_com_o_titulo_fica():
    edl = edl_base()                                                # título de uma linha: sobra lugar para a legenda
    edl["motion"][0]["ate"] = 4.2                                   # título comprido (o curto fica sozinho: teste abaixo)
    antes = [w[2] for w in edl["legendas"]["palavras"]]
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert "legenda_no_titulo" not in rel and [w[2] for w in edl["legendas"]["palavras"]] == antes


def test_legenda_que_ja_nao_tinha_lugar_sem_o_titulo_nao_sai_por_causa_dele():
    """(revisão) Selfie colado: a legenda não tem altura «de custo zero» com ou sem o título. A culpa não é dele: nada sai."""
    edl = edl_base()
    edl["motion"] = edl["motion"][:1]
    edl["motion"][0]["ate"] = 4.2
    antes = [w[2] for w in edl["legendas"]["palavras"]]
    rel = RO.encaixar(edl, None, None, detector=Detector([(0.2, 0.15, 0.6, 0.45)]), ler=ler_vertical, atras_possivel=False)
    assert "legenda_no_titulo" not in rel and [w[2] for w in edl["legendas"]["palavras"]] == antes


def test_titulo_da_abertura_fica_sozinho_na_tela():
    """23/12 (o filme aprovado da produção): com lugar de sobra ou não, a legenda espera o título curto da abertura sair; o resto do
    filme continua legendado. Título de trás da pessoa e filme da régua de antes: como sempre."""
    edl = edl_base()
    rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert rel["legenda_no_titulo"] == {"de": 0.0, "ate": 2.3, "tiradas": 5}
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["lá", "do", "centro"]
    velho = edl_base()
    velho["legendas"]["leitura"] = "antes"
    rel = RO.encaixar(velho, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert "legenda_no_titulo" not in rel and len(velho["legendas"]["palavras"]) == 8
    # filme aprovado em 22/12 (passo tr4/tr5): o conserto pontual o encaixa de novo e o título continua acompanhado, hoje e na volta seguinte
    ontem = edl_base()
    ontem["origem"] = {"texto_rosto": {"algo": "tr5", "marca": "outra"}}
    rel = RO.encaixar(ontem, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert "legenda_no_titulo" not in rel and len(ontem["legendas"]["palavras"]) == 8
    assert ontem["origem"]["texto_rosto"]["algo"] == RO.ALGO and OV.olhar_de_antes(ontem)
    # e, sem nada mudado desde o encaixe dele, não é encaixado de novo
    igual = edl_base()
    igual["origem"] = {"texto_rosto": {"algo": "tr5"}}
    igual["origem"]["texto_rosto"]["marca"] = RO.marca(igual, "tr5")
    assert RO.encaixar(igual, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False).get("pulado")


def test_titulo_tirado_do_filme_devolve_a_legenda_dele():
    """23/12: com o título sozinho na tela, tirar o título deixava os primeiros segundos sem título e sem legenda."""
    ler = dict(detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    antes = [w[2] for w in edl_base()["legendas"]["palavras"]]
    edl = edl_base()
    edl["voz"] = [{"id": "V1", "t0": 0.0, "t1": 6.0, "fonte": "C01", "s0": 0.0, "s1": 6.0}]
    RO.encaixar(edl, None, None, **ler)
    assert len(edl["legendas"]["palavras"]) == 3 and RO.devolver_palavras_do_titulo(edl) == 0      # o título está lá: nada volta
    edl["legendas"]["y"] = 0.7                                       # outro conserto no meio não perde a memória
    RO.encaixar(edl, None, None, **ler)
    mexido = copy.deepcopy(edl)
    edl["motion"] = [m for m in edl["motion"] if m["id"] != "gancho"]
    assert RO.devolver_palavras_do_titulo(edl) == 5 and [w[2] for w in edl["legendas"]["palavras"]] == antes
    assert edl["legendas"]["palavras"] == [list(w) for w in edl_base()["legendas"]["palavras"]] and RO.devolver_palavras_do_titulo(edl) == 0
    # a fala mudou de lugar: os tempos guardados não valem, nada volta
    mexido["motion"] = [m for m in mexido["motion"] if m["id"] != "gancho"]
    mexido["voz"][0]["s0"] = 1.0
    assert RO.devolver_palavras_do_titulo(mexido) == 0 and len(mexido["legendas"]["palavras"]) == 3


def test_preco_dito_com_o_titulo_nao_some_nem_sai_cortado():
    """23/12 (biscoito): «a partir de 39 | centavos»: com o título sozinho o número sumia e a legenda voltava em «centavos é o nosso»."""
    fala = [[0.25, 0.6, "a", 0], [0.6, 1.0, "partir", 0], [1.0, 1.4, "de", 0], [1.9, 2.25, "39", 0], [2.35, 2.9, "centavos", 0], [3.2, 3.5, "é", 0], [3.5, 4.0, "nosso", 1]]
    edl = edl_base()
    edl["legendas"]["palavras"] = copy.deepcopy(fala)
    RO.encaixar(edl, None, None, detector=Detector([ROSTO_MEIO]), ler=ler_vertical, atras_possivel=False)
    assert [w[2] for w in edl["legendas"]["palavras"]] == [w[2] for w in fala]
    # quando a legenda toca o título e tem de esperar, a unidade sai junto com o número dela
    edl = _edl_tras()
    edl["origem"] = {"sem_atras": True}
    edl["legendas"].update(y=0.63, modelo="legenda_adesivo", palavras=copy.deepcopy(fala))
    toca = RO.legenda_toca_o_titulo
    RO.legenda_toca_o_titulo = lambda *a: True
    try:
        rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
    finally:
        RO.legenda_toca_o_titulo = toca
    assert rel["legenda_no_titulo"]["tiradas"] == 5 and [w[2] for w in edl["legendas"]["palavras"]] == ["é", "nosso"]


def test_marca_muda_quando_o_filme_fica_sem_recorte():
    edl = _edl_tras()
    a = RO.marca(edl)
    edl["origem"] = {"sem_atras": True}
    assert RO.marca(edl) != a


def test_lugar_na_frente_da_composicao():
    from motor.etapas.montagem import comp as COMP
    edl = _edl_tras()
    assert COMP.lugar_na_frente(edl, 0.0, 2.3) == (0.0, 1.0)                      # EDL de antes (sem reserva escrita): como sempre foi
    edl["origem"] = {"texto_rosto": {"reserva_frente": {"gancho": [0.21, 0.72]}}}
    assert COMP.lugar_na_frente(edl, 0.0, 2.3) == (0.21, 0.72)
    assert COMP.lugar_na_frente(edl, 30.0, 32.0) == (0.0, 1.0)                    # janela sem título de trás conhecido
    edl["origem"]["texto_rosto"]["reserva_frente"] = {"outro": [0.1, 1.0]}
    assert COMP.lugar_na_frente(edl, 0.0, 2.3) == (0.0, 1.0)                      # o título desta janela não tem reserva escrita


def test_janela_do_plano_fonte_vertical_e_zoom():
    p = {"t0": 0.0, "t1": 2.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 2.0, 0.5, 0.5]]}
    assert RO.janela_plano(p, 0.0, 540, 960, W, H) == pytest.approx((0, 0, 540, 960))
    x0, y0, ww, wh = RO.janela_plano(p, 2.0, 540, 960, W, H)
    assert (ww, wh) == pytest.approx((270, 480)) and (x0, y0) == pytest.approx((135, 240))
    # rosto no meio da fonte com zoom 2: no filme ele fica duas vezes maior, ainda centrado
    rs = RO.rostos_no_quadro(p, 2.0, np.zeros((960, 540, 3), np.uint8), Detector([(0.45, 0.45, 0.1, 0.1)]), W, H)
    assert rs and rs[0][2] - rs[0][0] == pytest.approx(0.1 * 2 * W, rel=1e-3)


def test_caixa_do_gancho_bate_com_o_quadro_real():
    """Conferido no filme do Super Kal v5 (q_0.4.jpg): cantoneiras de y 715 a 905, texto de x 85 a 925."""
    x0, y0, x1, y1 = TC.caixa_gancho({"sobrelinha": "// creat.MTT", "linhas": ["A MAGIA VAI ACONTECER"], "y": 0.42})
    assert abs(y0 - 715) <= 12 and abs(y1 - 905) <= 12
    assert abs((x1 - TC.GANCHO_FOLGA) - 925) <= 30


def test_limite_do_gancho_na_legenda_igual_ao_de_antes_na_altura_padrao():
    padrao = {"modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["X"], "y": 0.42}}
    assert OV.limite_gancho(padrao) == ("topo", OV.CINETICA_TOPO_GANCHO)
    assert OV.limite_gancho(None) == ("topo", OV.CINETICA_TOPO_GANCHO)
    baixo = {"modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["A MAGIA VAI ACONTECER"], "y": 0.728}}
    lado, v = OV.limite_gancho(baixo)
    assert lado == "base" and v * H < TC.caixa_gancho(baixo["props"])[1]
    alto = {"modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["A MAGIA VAI ACONTECER"], "y": 0.25}}
    lado, v = OV.limite_gancho(alto)
    assert lado == "topo" and v * H > TC.caixa_gancho(alto["props"])[3]


# ---------------------------------------------------------------- fundo do fecho
def _textura():
    rng = np.random.default_rng(7)
    return rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8)


def test_fecho_desfoca_so_na_janela_do_fecho_e_entra_aos_poucos():
    edl = {"duracao": 14.0, "motion": [{"id": "fecho", "modelo": "fecho", "de": 10.0, "ate": 14.0, "props": {}}]}
    ef = FX.efeitos_fecho(edl)
    assert ef == [{"tipo": "fundo_fecho", "t": 10.0, "dur": 4.0, "entrada": FX.FECHO_ENTRADA, "forca": 1.0}]
    img = _textura()
    assert np.array_equal(FX.aplicar(img.copy(), 9.9, ef, []), img)          # antes do fecho: intacto
    assert np.array_equal(FX.aplicar(img.copy(), 10.0, ef, []), img)         # no primeiro quadro: ainda nítido
    meio = FX.aplicar(img.copy(), 10.2, ef, [])
    cheio = FX.aplicar(img.copy(), 11.0, ef, [])
    s0, s1, s2 = img.astype(float).std(), meio.astype(float).std(), cheio.astype(float).std()
    assert s0 > s1 > s2 and s2 < 0.1 * s0                                     # progressivo e forte
    assert np.array_equal(FX.aplicar(img.copy(), 14.0, ef, []), img)         # depois do fecho: intacto


def test_fecho_de_fundo_opaco_nao_ganha_desfoque():
    mot = [{"id": "f2", "modelo": "fecho2", "de": 5.0, "ate": 8.0, "props": {}},
           {"id": "f2b", "modelo": "fecho2", "de": 9.0, "ate": 10.0, "props": {"fundo": False}},
           {"id": "fl", "modelo": "fecho_logo", "de": 11.0, "ate": 15.0, "props": {}},
           {"id": "v", "modelo": "vitrine", "de": 16.0, "ate": 18.0, "props": {}}]
    ef = FX.efeitos_fecho({"duracao": 20.0, "motion": mot})
    assert [(e["t"], e["dur"]) for e in ef] == [(9.0, 1.0), (11.0, FX.FECHO_LOGO_ENTRADA)]


def test_fecho_entra_na_chave_das_partes_da_composicao():
    """A parte que contém o fecho muda de chave (o cache de partes não devolve o filme antigo sem desfoque)."""
    from motor.etapas.montagem import comp as COMP
    edl = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0,
           "planos": [{"id": "P0", "t0": 0.0, "t1": 4.0, "fonte": "C01"}], "fx": [], "motion": []}
    sem = COMP.chaves_partes(edl, {}, None, None, [(0, 120)], crf=17, threads=2)
    edl["motion"] = [{"id": "fecho", "modelo": "fecho", "de": 2.0, "ate": 4.0, "props": {}}]
    com = COMP.chaves_partes(edl, {}, None, None, [(0, 120)], crf=17, threads=2)
    assert sem != com


def test_titulo_de_tras_da_abertura_tambem_fica_sozinho_no_filme_novo():
    """29/12: a legenda da abertura («pra você que») foi escrita em cima do título que estava atrás da pessoa."""
    def filme(regua):
        edl = _edl_tras()
        edl["origem"] = {"fala_regua": regua} if regua else {}
        rel = RO.encaixar(edl, None, None, detector=Detector([ROSTO_ALTO]), ler=ler_vertical, atras_possivel=True)
        assert edl["motion"][0]["atras"] is True
        return edl, rel
    edl, rel = filme(2)
    assert rel["legenda_no_titulo"]["tiradas"] == 5 and [w[2] for w in edl["legendas"]["palavras"]] == ["lá", "do", "centro"]
    for regua in (0, 1):                                            # filme que já existe: como era
        edl, rel = filme(regua)
        assert "legenda_no_titulo" not in rel and len(edl["legendas"]["palavras"]) == 8
