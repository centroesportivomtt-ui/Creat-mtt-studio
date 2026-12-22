"""22/12: a tarja com o nome de quem fala só fica no ar com a pessoa na tela, por tempo de ler (1,6 s), e o que não serve muda de
lugar antes de sair. Tudo sintético: nenhuma gravação de cliente, nenhuma rede."""
from __future__ import annotations

import copy
import types

import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import camadas as CAM
from motor.etapas import catalogo, resolvedor
from motor.memoria.loja import Loja


def _voz(fala, fonte, t0, t1, s0):
    return {"id": f"v{t0}", "fala": fala, "fonte": fonte, "s0": s0, "s1": s0 + t1 - t0, "t0": t0, "t1": t1, "vel": 1.0}


def _plano(fonte, t0, t1, s0, **k):
    return {"id": f"p{t0}", "fonte": fonte, "t0": t0, "t1": t1, "s0": s0, "vel": 1.0, **k}


def _tarja(de, ate, i="chip_B1_0", **props):
    return {"id": i, "modelo": "chip", "de": de, "ate": ate, "props": {"nome": "ANA", "cargo": "PADEIRA", **props}}


def _texto(de, ate, i="texto_B1_0"):
    return {"id": i, "modelo": "palavra_tela", "de": de, "ate": ate, "props": {"texto": "PÃO NA HORA"}, "ancora": {"na_palavra": "pão", "achou": True}}


def _edl(planos, voz, motion, **k):
    dur = max(p["t1"] for p in planos)
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "blocos": [{"id": "B1", "t0": 0.0, "t1": dur}], "planos": planos,
            "voz": voz, "motion": motion, "sfx": [{"t": m["de"], "som": "chip" if m["modelo"] == "chip" else "embaralha"} for m in motion], **k}


def _de(edl, i="chip_B1_0"):
    return next((m for m in edl["motion"] if m["id"] == i), None)


def _sons(edl, som="chip"):
    return [s["t"] for s in edl["sfx"] if s["som"] == som]


FORA = {"imagem de banco": {"fonte": "A1", "s0": 0.1, "origem": "apoio"},
        "produto da mesma gravação, em outro tempo": {"fonte": "C1", "s0": 40.0},
        "outra gravação": {"fonte": "C2", "s0": 3.0}}


@pytest.mark.parametrize("cobre", list(FORA))
def test_a_tarja_espera_a_pessoa_voltar_para_a_tela(cobre):
    """O defeito (a): 2,4 a 5,0 s com a imagem trocada de 2,8 a 4,5 s. Vai para o ponto seguinte da mesma fala, com o som."""
    f = dict(FORA[cobre])
    edl = _edl([_plano("C1", 0.0, 2.8, 1.0), {**_plano(f.pop("fonte"), 2.8, 4.5, f.pop("s0")), **f}, _plano("C1", 4.5, 9.0, 5.5)],
               [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(2.4, 5.0)])
    av = CAM.tarja_com_a_pessoa(edl)
    m = _de(edl)
    assert 4.5 <= m["de"] <= 4.7 and m["ate"] - m["de"] == pytest.approx(2.6, abs=1e-3)
    assert _sons(edl) == [m["de"]]
    assert len(av) == 1 and "não está na tela" in av[0]
    antes = copy.deepcopy(edl)
    assert CAM.tarja_com_a_pessoa(edl) == [] and edl == antes                # de novo: nada a mudar


def test_so_o_fim_sem_a_pessoa_encurta_a_tarja():
    edl = _edl([_plano("C1", 0.0, 4.4, 1.0), _plano("A1", 4.4, 9.0, 0.1, origem="apoio")], [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(2.4, 5.0)])
    av = CAM.tarja_com_a_pessoa(edl)
    assert (_de(edl)["de"], _de(edl)["ate"]) == (2.4, 4.4) and _sons(edl) == [2.4]
    assert len(av) == 1 and "sai 0,60 s antes" in av[0]


def test_vai_para_a_proxima_fala_da_mesma_pessoa():
    edl = _edl([_plano("A1", 0.0, 4.0, 0.1, origem="apoio"), _plano("C2", 4.0, 8.0, 2.0), _plano("C1", 8.0, 12.0, 20.0)],
               [_voz("F1", "C1", 0.0, 4.0, 1.0), _voz("F2", "C2", 4.0, 8.0, 2.0), _voz("F3", "C1", 8.0, 12.0, 20.0)], [_tarja(0.3, 2.9)])
    CAM.tarja_com_a_pessoa(edl)
    assert 8.0 <= _de(edl)["de"] <= 8.2 and _de(edl)["ate"] <= 12.0          # nunca na fala da outra pessoa (4 a 8 s)


def test_sem_lugar_sai_com_o_som_e_com_aviso():
    edl = _edl([_plano("A1", 0.0, 4.0, 0.1, origem="apoio"), _plano("C2", 4.0, 8.0, 2.0)],
               [_voz("F1", "C1", 0.0, 4.0, 1.0), _voz("F2", "C2", 4.0, 8.0, 2.0)], [_tarja(0.3, 2.9)])
    av = CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _sons(edl) == []
    assert len(av) == 1 and "chip_B1_0 «ANA» saiu" in av[0]


def _curta(texto_de=1.2, fim=5.0):
    """O defeito (b): a grade encurtou a tarja para não cruzar o texto que entra logo depois."""
    edl = _edl([_plano("C1", 0.0, fim, 1.0)], [_voz("F1", "C1", 0.0, fim, 1.0)], [_tarja(0.3, 2.9), _texto(texto_de, texto_de + 1.2)])
    CAM.arrumar(edl)
    assert _de(edl)["ate"] - _de(edl)["de"] < CAM.TARJA_MIN
    return edl


def test_tarja_curta_procura_outro_ponto_da_mesma_fala():
    edl = _curta()
    CAM.tarja_com_a_pessoa(edl)
    m, t = _de(edl), _de(edl, "texto_B1_0")
    assert t["de"] == 1.2 and m["de"] >= t["ate"] and m["ate"] - m["de"] == pytest.approx(CAM.TARJA_MIN) and not CAM.colisoes(edl)


def test_sem_outro_ponto_o_texto_que_cruza_espera_a_tarja():
    edl = _curta(fim=3.6)
    av = CAM.tarja_com_a_pessoa(edl)
    m, t = _de(edl), _de(edl, "texto_B1_0")
    assert m["de"] == 0.3 and m["ate"] - m["de"] == pytest.approx(CAM.TARJA_MIN)
    assert m["ate"] < t["de"] <= 1.2 + CAM.ESPERA_TEXTO and t["ate"] - t["de"] == pytest.approx(1.2)      # o texto inteiro, só depois
    assert _sons(edl, "embaralha") == [t["de"]] and _sons(edl) == [0.3]
    assert not CAM.colisoes(edl) and "texto_B1_0 espera" in av[0]


def test_o_texto_nao_espera_quando_bateria_em_outro_ou_sairia_do_bloco():
    edl = _curta(fim=3.6)
    edl["motion"].append(_texto(2.5, 3.5, "texto_B1_1"))                     # o de 1,2 s empurrado cruzaria este
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _de(edl, "texto_B1_0")["de"] == 1.2 and not CAM.colisoes(edl)
    edl = _curta(fim=3.0)                                                   # empurrado, acabaria depois do bloco
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _de(edl, "texto_B1_0")["de"] == 1.2


def test_lugar_novo_nao_cobre_rosto_medido():
    def filme():
        return _edl([_plano("A1", 0.0, 3.0, 0.1, origem="apoio"), _plano("C1", 3.0, 6.0, 4.0), _plano("C1", 6.0, 10.0, 7.0)],
                    [_voz("F1", "C1", 0.0, 10.0, 1.0)], [_tarja(0.3, 2.9)])
    embaixo, em_cima = [(0.3, 0.6, 0.7, 0.9)], [(0.3, 0.2, 0.7, 0.4)]        # a placa mora em y 0,67 a 0,77
    edl = filme()
    CAM.tarja_com_a_pessoa(edl, rostos=lambda t: embaixo if t < 6.0 else em_cima)
    assert 5.9 <= _de(edl)["de"] <= 6.3                                     # passa do plano em que o rosto está embaixo dela
    edl = filme()
    CAM.tarja_com_a_pessoa(edl, rostos=lambda t: embaixo)
    assert _de(edl) is None


def _duas_cameras():
    return _edl([_plano("A1", 0.0, 4.0, 0.1, origem="apoio"), _plano("C2", 4.0, 8.0, 2.0)],
                [_voz("F1", "C1", 0.0, 4.0, 1.0), _voz("F2", "C2", 4.0, 8.0, 2.0)], [_tarja(0.3, 2.9)])


def _quem(voz="A", aparece="A"):
    return {"falas": {"F1": voz, "F2": voz}, "clipes": {"F1": "C1", "F2": "C2"}, "cameras": {"C1": voz, "C2": aparece}}


def test_outra_gravacao_so_com_a_mesma_voz_e_a_pessoa_na_frente_da_camera():
    edl = _duas_cameras()
    CAM.tarja_com_a_pessoa(edl, quem=_quem())
    assert 4.0 <= _de(edl)["de"] <= 4.2
    for quem in (_quem(voz="B", aparece="B"),                               # «B» é qualquer outra voz: não prova que é a mesma pessoa
                 _quem(aparece="B")):                                       # ela só pergunta de trás da câmera: o rosto é de outro
        edl = _duas_cameras()
        CAM.tarja_com_a_pessoa(edl, quem=quem)
        assert _de(edl) is None


def test_tarja_boa_filme_sem_fala_e_credito_de_voz_ficam_como_estao():
    boa = _edl([_plano("C1", 0.0, 9.0, 1.0)], [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(2.4, 5.0)])
    sem_fala = _edl([_plano("C1", 0.0, 9.0, 1.0)], [], [_tarja(2.4, 3.0)])
    fora = _edl([_plano("C2", 0.0, 9.0, 30.0)], [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(2.4, 5.0, cargo="FORA DE QUADRO")])
    for edl in (boa, sem_fala, fora):
        antes = copy.deepcopy(edl)
        assert CAM.tarja_com_a_pessoa(edl) == [] and edl == antes
    _de(fora)["props"]["cargo"] = "PADEIRA"                                 # o mesmo filme com nome de quem devia aparecer: sai
    CAM.tarja_com_a_pessoa(fora)
    assert _de(fora) is None


def test_selo_de_serie_da_lugar_a_tarja_que_mudou():
    edl = _edl([_plano("A1", 0.0, 4.0, 0.1, origem="apoio"), _plano("C1", 4.0, 14.0, 5.0)], [_voz("F1", "C1", 0.0, 14.0, 1.0)], [_tarja(0.3, 2.9)])
    edl["motion"].append({"id": "serie_0", "modelo": "chip_serie", "de": 3.05, "ate": 14.0, "props": {"serie": "DIA 1"}})
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl)["de"] >= 4.0 and not CAM.colisoes(edl)
    assert [m["de"] for m in edl["motion"] if m["modelo"] == "chip_serie"] == [round(_de(edl)["ate"] + CAM.SERIE_FOLGA, 3)]


def _R(sobre="F1", **k):
    return types.SimpleNamespace(d={"blocos": [{"id": "B1", "chips": [{"nome": "ANA", "sobre": sobre}]}]}, cat={}, **k)


def test_tarja_que_a_grade_tirou_volta_com_o_som():
    """A grade tira a tarja que ficaria com menos de 0,6 s: o nome da pessoa não pode sumir se há lugar."""
    edl = _edl([_plano("C1", 0.0, 6.0, 1.0)], [_voz("F1", "C1", 0.0, 6.0, 1.0)], [_tarja(0.3, 2.9), _texto(0.7, 1.9)])
    so_grade = copy.deepcopy(edl)
    CAM.arrumar(so_grade)
    assert _de(so_grade) is None and _sons(so_grade) == []
    av = CAM.arrumar_com_tarjas(_R(), edl)
    m = _de(edl)
    assert m["de"] >= 1.9 and m["ate"] - m["de"] >= CAM.TARJA_MIN - 1e-6 and _sons(edl) == [m["de"]] and not CAM.colisoes(edl)
    assert not any("saiu" in a for a in av) and any("foi para" in a for a in av)      # o aviso velho da grade não vale mais


def test_sem_fala_apontada_a_tarja_nao_sai_do_filme():
    """A direção não disse de quem é o nome: procura lugar melhor, mas não some por um palpite."""
    def filme(fim):
        return _edl([_plano("A1", 0.0, 4.0, 0.1, origem="apoio"), _plano("C1", 4.0, fim, 5.0)], [_voz("F1", "C1", 0.0, fim, 1.0)], [_tarja(0.3, 2.9)])
    edl = filme(5.0)
    av = CAM.arrumar_com_tarjas(_R(None), edl)
    assert _de(edl)["de"] == 0.3 and any("não disse de qual fala" in a for a in av)
    edl = filme(9.0)
    CAM.arrumar_com_tarjas(_R(None), edl)
    assert 4.0 <= _de(edl)["de"] <= 4.2


def test_cartao_opaco_por_cima_leva_a_tarja_para_depois_dele():
    cartao = {"id": "numero_B1", "modelo": "cartao_numero", "de": 1.0, "ate": 1.9, "props": {"numero": "24"}}
    edl = _edl([_plano("C1", 0.0, 9.0, 1.0)], [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(0.3, 2.9), cartao])
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl)["de"] >= 1.9 and _de(edl)["ate"] - _de(edl)["de"] >= CAM.TARJA_MIN - 1e-6
    edl = _edl([_plano("C1", 0.0, 3.0, 1.0)], [_voz("F1", "C1", 0.0, 3.0, 1.0)], [_tarja(0.3, 2.9), cartao])
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl)["de"] == 0.3                                            # sem lugar melhor, fica: a pessoa está na tela


def test_vale_a_fala_que_a_direcao_apontou():
    """A tarja que espera o título sair pode cair na fala de outra pessoa: o nome é de quem a direção apontou."""
    edl = _edl([_plano("C1", 0.0, 2.0, 1.0), _plano("C2", 2.0, 6.0, 1.0), _plano("C1", 6.0, 10.0, 9.0)],
               [_voz("F1", "C1", 0.0, 2.0, 1.0), _voz("F2", "C2", 2.0, 6.0, 1.0), _voz("F3", "C1", 6.0, 10.0, 9.0)], [_tarja(2.4, 5.0)])
    CAM.arrumar_com_tarjas(_R("F1"), edl)
    assert _de(edl)["de"] >= 6.0


def _titulo(ate=2.3, y=0.42, de=0.0, **k):
    return {"id": "gancho", "modelo": "gancho", "de": de, "ate": ate, "props": {"linhas": ["NÃO É SÓ", "FILMAR."], "y": y}, **k}


@pytest.mark.parametrize("extra", [{}, {"y": 0.2}, {"atras": True}])
def test_a_tarja_nao_volta_para_dentro_do_titulo_do_gancho(extra):
    """A pessoa só aparece até 3,5 s e a imagem de banco cobre o resto da fala: a tarja de 2,4 s ia para 0,9 s, junto com o título
    (0 a 2,3 s), porque as caixas não se cruzam. Com fala seguinte, vai para ela; sem, sai com o som e com aviso."""
    def filme(fim_da_fala_seguinte):
        planos = [_plano("C1", 0.0, 3.5, 1.0), _plano("A1", 3.5, 9.0, 0.1, origem="apoio")]
        voz = [_voz("F1", "C1", 0.0, 9.0, 1.0)]
        if fim_da_fala_seguinte:
            planos.append(_plano("C1", 9.0, fim_da_fala_seguinte, 20.0))
            voz.append(_voz("F2", "C1", 9.0, fim_da_fala_seguinte, 20.0))
        return _edl(planos, voz, [_titulo(**extra), _tarja(2.4, 5.0)])
    edl = filme(13.0)
    CAM.tarja_com_a_pessoa(edl)
    assert 9.0 <= _de(edl)["de"] <= 9.2 and _de(edl, "gancho") == _titulo(**extra)
    edl = filme(None)
    av = CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _sons(edl) == [] and _de(edl, "gancho") == _titulo(**extra)
    assert len(av) == 1 and "chip_B1_0 «ANA» saiu" in av[0]


def test_a_tarja_pode_entrar_um_pouco_antes_se_for_depois_do_titulo():
    """Entrar antes continua valendo; o limite é 0,1 s depois de o título sair."""
    edl = _edl([_plano("C1", 0.0, 4.2, 1.0), _plano("A1", 4.2, 9.0, 0.1, origem="apoio")], [_voz("F1", "C1", 0.0, 9.0, 1.0)],
               [_titulo(), _tarja(3.0, 5.6)])
    CAM.tarja_com_a_pessoa(edl)
    m = _de(edl)
    assert 2.3 + CAM.FOLGA_GANCHO <= m["de"] < 3.0 and m["ate"] == 4.2 and m["ate"] - m["de"] >= CAM.TARJA_MIN


def test_o_texto_nao_espera_a_tarja_que_ficaria_junto_com_o_titulo():
    """O texto pode atrasar por causa da tarja, mas não para ela dividir a tela com o título, nem para ele mesmo cair num título."""
    def filme(tarja, texto, titulo, fim=3.6):
        return _edl([_plano("C1", 0.0, fim, 1.0)], [_voz("F1", "C1", 0.0, fim, 1.0)], [_tarja(tarja, tarja + 0.8), _texto(texto, texto + 1.0), titulo])
    edl = filme(0.3, 1.15, _titulo(ate=0.6))                                  # a tarja nasceria com o título ainda no ar
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _de(edl, "texto_B1_0")["de"] == 1.15
    edl = filme(0.3, 1.15, _titulo(de=2.7, ate=3.5, y=0.2))                   # o texto iria para 1,95 a 2,95 s, dentro do segundo título
    CAM.tarja_com_a_pessoa(edl)
    assert _de(edl) is None and _de(edl, "texto_B1_0")["de"] == 1.15
    for sai in (0.6, 1.1, 2.3):                                               # título já saiu (0,1 s antes): aí espera
        de = round(sai + 0.1, 3)
        edl = filme(de, round(de + 0.85, 3), _titulo(ate=sai), fim=de + 2.9)
        CAM.tarja_com_a_pessoa(edl)
        assert _de(edl)["de"] == de and _de(edl, "texto_B1_0")["de"] == pytest.approx(de + 1.65)


def test_no_resolvedor_a_tarja_nao_entra_junto_com_o_gancho():
    """Ponta a ponta: a 1a fala é longa e uma cobertura toma o resto do bloco. A tarja não volta para a abertura."""
    an = analise(falas=[(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo e a gente mostra o evento inteiro de perto agora"),
                        (12.0, "a gente trabalha com automação e inteligência"), (17.0, "hoje foi um dia incrível de evento"),
                        (22.0, "então sigam a create")])
    an["visao"]["momentos"] = [{"t0": 14.0, "t1": 21.0, "tipo": "torcida", "desc": "torcida grita", "nota": 4}]
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja, d = Loja(), direcao()
    d["blocos"][0]["falas"][0].update(de=None, ate=None)
    d["blocos"][0]["cobertura"] = [{"m": "M01.1", "sobre": "F01.1", "dur": 5.5, "efeito": "lento"}]
    d["blocos"][1]["cobertura"] = []
    edl = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    b1 = [p for p in edl["planos"] if p["bloco"] == "B1"]
    assert b1[0]["t1"] < 4.0 and b1[1]["s0"] > 13.0 and len(b1) == 2, "o caso precisa da cobertura até o fim do bloco"
    m, g = _de(edl), _de(edl, "gancho")
    assert g["ate"] > 2.0 and m["de"] >= b1[1]["t1"] and m["ate"] - m["de"] >= CAM.TARJA_MIN      # na próxima fala dele, longe do título


def test_o_resolvedor_aplica_a_regra_no_filme():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja, d = Loja(), direcao()
    d["blocos"][0]["cobertura"] = [{"m": "M01.1", "sobre": "F01.1", "dur": 1.2, "efeito": "punch"}]
    edl = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    cob = next(p for p in edl["planos"] if p["bloco"] == "B1" and p["s0"] > 13.0)
    assert cob["t0"] < 2.4 < cob["t1"], "o caso precisa da cobertura no ar quando a tarja entraria"
    m = _de(edl)
    assert m["de"] >= cob["t1"] and m["ate"] - m["de"] >= CAM.TARJA_MIN - 1e-6 and any(abs(t - m["de"]) < 1e-3 for t in _sons(edl))
    assert not any(p["s0"] > 13.0 and p["t0"] < m["ate"] - 0.04 and p["t1"] > m["de"] for p in edl["planos"] if p["bloco"] != "B3")
    assert any("chip_B1_0" in a and "foi para" in a for a in edl["origem"]["avisos"])


# ---------------------------------------------------------------- a placa é medida como o kit a desenha (o conferente barrou em 16:9)
def _deitado(**k):
    edl = _edl([_plano("C1", 0.0, 2.8, 1.0), _plano("A1", 2.8, 4.5, 0.1, origem="apoio"), _plano("C1", 4.5, 9.0, 5.5)],
               [_voz("F1", "C1", 0.0, 9.0, 1.0)], [_tarja(2.4, 5.0, nome="Marcos", cargo="creat.MTT", **k)])
    edl["formato"] = {"w": 1920, "h": 1080, "fps": 30}
    return edl


@pytest.mark.parametrize("rostos", [lambda t: [(0.42, 0.12, 0.56, 0.62)], None], ids=["rosto medido no centro", "ninguem mediu"])
def test_no_video_deitado_a_tarja_ao_lado_do_rosto_continua_no_filme(rostos):
    edl = _deitado()
    CAM.tarja_com_a_pessoa(edl, rostos=rostos)
    assert _de(edl) is not None and 4.5 <= _de(edl)["de"] <= 4.7


def test_no_video_deitado_o_rosto_em_cima_da_placa_ainda_conta():
    edl = _deitado()
    CAM.tarja_com_a_pessoa(edl, rostos=lambda t: [(0.10, 0.30, 0.25, 0.70)])
    assert _de(edl) is None


def test_a_placa_medida_tem_a_largura_do_desenho():
    """O alfa real da placa «Marcos / creat.MTT» no kit, em 1920x1080, vai de x 72 a 531."""
    x0, _, x1, _ = CAM._placa(_tarja(0, 2, nome="Marcos", cargo="creat.MTT"), 1920, 1080)
    assert x0 == 72 and 515 <= x1 <= 560
    assert CAM._placa(_tarja(0, 2, nome="NOME MUITO MUITO MUITO COMPRIDO MESMO"), 1080, 1920)[2] <= 1080


def test_a_grade_levou_a_tarja_para_longe_e_o_lugar_pedido_estava_livre():
    edl = _edl([_plano("C1", 0.0, 6.0, 1.0), _plano("A1", 6.0, 12.0, 0.1, origem="apoio")], [_voz("F1", "C1", 0.0, 6.0, 1.0)], [_tarja(9.0, 11.0)])
    CAM.tarja_com_a_pessoa(edl, [{"camada": edl["motion"][0], "de": 2.6, "ate": 5.2, "som": None}])
    assert _de(edl) is not None and 2.6 <= _de(edl)["de"] <= 2.8
