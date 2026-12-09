"""O que mudou de uma versão para a outra (09/12: o dono não sabia se o vídeo foi mesmo corrigido)."""
from motor.etapas import diferenca as D
from motor.etapas.direcao import marcar_pedido


def _edl(dur=40.0, voz=(), planos=10, trilha="biblioteca/trilhas/energia_01.mp3", palavras=True, motion=2, fx=1, faixas=None):
    tr = {"chave": trilha}
    if faixas:
        tr["faixas"] = [{"chave": c, "entra_em": 0, "s_de": 0} for c in faixas]
    return {"duracao": dur, "planos": [{"id": f"P{i}"} for i in range(planos)],
            "voz": [{"id": f"V{i}", "fonte": f, "s0": a, "s1": b, "t0": float(i), "t1": float(i) + 1, "texto": t}
                    for i, (f, a, b, t) in enumerate(voz)],
            "trilha": tr, "legendas": {"palavras": [[0, 1, "oi", 0]] if palavras else []},
            "motion": [{}] * motion, "fx": [{}] * fx}


FALAS = [("C01", 1.0, 4.0, "a gente chegou cedo"), ("C02", 10.0, 14.0, "aqui é o corredor do fundo"), ("C03", 2.0, 5.0, "bora")]


def test_sem_anterior_nada_a_dizer():
    assert D.mudancas(_edl(), None) == []


def test_igual_nao_inventa_mudanca():
    assert D.mudancas(_edl(voz=FALAS), _edl(voz=FALAS)) == []


def test_tirar_trecho_aparece_como_fala_que_saiu_e_duracao():
    antes = _edl(dur=42.0, voz=FALAS, planos=12)
    depois = _edl(dur=38.8, voz=[FALAS[0], FALAS[2]], planos=11)
    m = D.mudancas(depois, antes)
    assert m[0] == "Ficou 3,2 s mais curto (42 → 38,8 s)"
    assert m[1] == "Saiu a fala «aqui é o corredor do fundo»"
    assert "1 plano a menos (12 → 11)" in m
    assert not any(x.startswith("Entr") for x in m)


def test_trecho_mexido_um_pouco_continua_o_mesmo():
    """Ajuste fino de ponta (corte no vale) não é "fala nova": a parte em comum cobre mais da metade."""
    antes = _edl(voz=[("C01", 1.0, 4.0, "a gente chegou cedo")])
    depois = _edl(voz=[("C01", 1.2, 3.9, "a gente chegou cedo")])
    assert D.mudancas(depois, antes) == []


def test_fala_nova_sem_texto_vira_duracao_do_trecho():
    m = D.mudancas(_edl(voz=[("C09", 0.0, 2.5, None)]), _edl(voz=[]))
    assert m == ["Entrou a fala um trecho de 2,5 s"]


def test_varias_falas_resumidas():
    novas = [("C0%d" % i, 0.0, 2.0, f"fala {i}") for i in range(4)]
    assert D.mudancas(_edl(voz=novas), _edl(voz=[])) == ["Entraram 4 falas, entre elas «fala 0»"]
    assert D.mudancas(_edl(voz=novas[:2]), _edl(voz=[])) == ["Entraram 2 falas: «fala 0» e «fala 1»"]


def test_musica_legenda_grafismo_efeito():
    m = D.mudancas(_edl(trilha="biblioteca/trilhas/calma_03.mp3", palavras=False, motion=4, fx=0), _edl())
    assert m == ["Música trocada: «energia 01» → «calma 03»", "Legendas desligadas", "2 grafismos a mais (2 → 4)",
                 "1 efeito a menos (1 → 0)"]
    assert D.mudancas(_edl(trilha=None), _edl()) == ["A música saiu"]
    assert D.mudancas(_edl(), _edl(trilha=None)) == ["Entrou música: «energia 01»"]
    duas = _edl(faixas=["biblioteca/trilhas/energia_01.mp3", "biblioteca/trilhas/fecho.mp3"])
    assert D.mudancas(duas, _edl()) == ["Agora são 2 músicas (antes 1)"]


def test_limite_e_edl_incompleto():
    antes = _edl(dur=10, voz=[], planos=1, palavras=False, motion=0, fx=0)
    depois = _edl(dur=20, voz=[("C01", 0, 1, "x")], planos=5, trilha="t/outra.mp3", palavras=True, motion=3, fx=2)
    assert len(D.mudancas(depois, antes)) == 7
    assert len(D.mudancas(depois, antes, limite=3)) == 3
    assert D.mudancas({}, {"voz": None, "trilha": "lixo", "legendas": None}) == []
    r = D.resumir(_edl())
    assert D.resumir(r) is r and D.comparar(r, D.resumir(_edl(dur=45))) == ["Ficou 5 s mais curto (45 → 40 s)"]


def test_direcao_guarda_o_pedido_do_dono():
    o = {"versao": "v6", "cerebro": "gemini"}
    marcar_pedido(o, {"reprovacao": "  tira a parte do corredor ", "versao_anterior": "v5"})
    assert o["pedido"] == "tira a parte do corredor" and o["de"] == "v5"
    o = {"versao": "v7"}
    marcar_pedido(o, {"corrigir_qa": {"aprovado": False}, "versao_anterior": "v6"})
    assert o == {"versao": "v7", "de": "v6"}
    o = {"versao": "v1"}
    marcar_pedido(o, None)
    assert o == {"versao": "v1"}
