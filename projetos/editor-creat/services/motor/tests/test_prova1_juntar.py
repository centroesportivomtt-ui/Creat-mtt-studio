"""Prova do filme 1 (17/12): juntar com a vizinha da mesma gravação e nunca tirar a frase-tese."""
from motor.etapas import conserto_local as CL


def _edl():
    return {"duracao": 60.0, "blocos": [{"id": "B4", "funcao": "prova"}],
            "voz": [{"id": "A", "fonte": "C03", "s0": 120.0, "s1": 122.0, "t0": 26.0, "t1": 27.8, "texto": "abre", "bloco": "B4"},
                    {"id": "B4.0.2", "fonte": "C03", "s0": 125.969, "s1": 126.58, "t0": 29.59, "t1": 30.15, "texto": "gestão", "bloco": "B4"},
                    {"id": "B4.0.3", "fonte": "C03", "s0": 127.27, "s1": 129.46, "t0": 30.15, "t1": 32.14, "texto": "A pessoa", "bloco": "B4"},
                    {"id": "Z", "fonte": "C01", "s0": 84.0, "s1": 86.0, "t0": 33.0, "t1": 35.0, "texto": "Quem não é visto não é vendido", "bloco": "B4"},
                    {"id": "F", "fonte": "C01", "s0": 90.0, "s1": 92.0, "t0": 36.0, "t1": 38.0, "texto": "fecho", "bloco": "B4"}],
            "motion": [{"id": "tese", "modelo": "rotulo", "de": 50.0, "ate": 52.0, "props": {"titulo": "QUEM NÃO É VISTO NÃO É VENDIDO"}}],
            "planos": []}


def test_juntar_com_a_vizinha_da_mesma_gravacao():
    e = _edl()
    v = next(x for x in e["voz"] if x["id"] == "B4.0.2")
    assert CL.vizinha_da_mesma_fonte(e, v, "s1") == 127.27
    w = next(x for x in e["voz"] if x["id"] == "B4.0.3")
    assert CL.vizinha_da_mesma_fonte(e, w, "s0") == 126.58


def test_vizinha_de_outra_fonte_ou_longe_nao_junta():
    e = _edl()
    z = next(x for x in e["voz"] if x["id"] == "Z")
    assert CL.vizinha_da_mesma_fonte(e, z, "s1") is None       # a seguinte é de 90 s: lacuna de 4 s
    a = next(x for x in e["voz"] if x["id"] == "A")
    assert CL.vizinha_da_mesma_fonte(e, a, "s1") is None       # não encosta no filme


def test_frase_tese_nunca_sai_sozinha():
    e = _edl()
    z = next(x for x in e["voz"] if x["id"] == "Z")
    ok, motivo = CL.pode_tirar(e, z)
    assert not ok and "mostra" in motivo


def test_fim_medido_pela_conferencia():
    e = _edl()
    e["voz"] = [x for x in e["voz"] if x["id"] != "B4.0.3"]
    v = next(x for x in e["voz"] if x["id"] == "B4.0.2")
    prob = {"onde": "fim", "motivo": "a fala continua depois do corte em 126.81 s, até 127.18 s (não é diálogo colado: a mesma pessoa continuando)"}
    assert CL.fim_medido(e, v, prob) == 127.3
    assert CL.fim_medido(e, v, dict(prob, motivo="a fala continua até 127.18 s (outra pessoa)")) is None
    assert CL.fim_medido(e, v, dict(prob, motivo="... até 129.9 s ... mesma pessoa continuando")) is None
