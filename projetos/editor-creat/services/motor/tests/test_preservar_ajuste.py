"""09/12: o ajuste do dono muda só o que ele pediu; o resto volta a ser o da direção anterior."""
from motor.etapas.direcao import preservar_no_ajuste

ANT = {"trilha": {"id": "T1"}, "estilo": {"cor": "quente"}, "letras": [{"t": "A"}], "fecho": {"cta": "x"}, "gancho": {"fala": 1},
       "vel_fala": 1.1, "blocos": [1, 2, 3]}
NOVA = {"trilha": {"id": "T9"}, "estilo": {"cor": "fria"}, "letras": [{"t": "B"}], "fecho": {"cta": "y"}, "gancho": {"fala": 2},
        "vel_fala": 1.2, "blocos": [1, 3]}


def test_corte_pontual_preserva_musica_estilo_letras_fecho_e_gancho():
    d = preservar_no_ajuste(NOVA, ANT, "tira a parte do corredor")
    assert d["blocos"] == [1, 3]
    for k in ("trilha", "estilo", "letras", "fecho", "gancho", "vel_fala"):
        assert d[k] == ANT[k]


def test_pedido_de_musica_deixa_a_musica_nova():
    d = preservar_no_ajuste(NOVA, ANT, "coloca uma música mais animada")
    assert d["trilha"] == {"id": "T9"} and d["estilo"] == ANT["estilo"]


def test_sem_pedido_nada_muda():
    assert preservar_no_ajuste(NOVA, ANT, None) is NOVA


def test_palavra_comum_nao_solta_campo_que_o_dono_nao_citou():
    """Revisão de 09/12: "excelente" casava "lent" (velocidade da fala) e "customizado" casava "tom" (estilo)."""
    d = preservar_no_ajuste(NOVA, ANT, "ficou excelente e customizado, só tira a parte do corredor")
    assert d["vel_fala"] == ANT["vel_fala"] and d["estilo"] == ANT["estilo"]
    assert preservar_no_ajuste(NOVA, ANT, "deixa a fala mais lenta")["vel_fala"] == NOVA["vel_fala"]
    assert preservar_no_ajuste(NOVA, ANT, "muda o tom da cor")["estilo"] == NOVA["estilo"]
