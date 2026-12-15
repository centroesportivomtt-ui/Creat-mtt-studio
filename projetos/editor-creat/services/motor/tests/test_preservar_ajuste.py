"""09/12: o ajuste do dono muda só o que ele pediu.
15/12 (releitura, item 1): mudou o contrato. Antes, o que o texto não citava por uma lista de palavras era copiado da direção
anterior, e «do zero, tudo diferente» voltava com o mesmo gancho, fecho e música. Agora só volta o que o dono protegeu de
propósito ("mantém a música") ou o que um pedido já atendido mudou (campos=); recriação não protege nada.
15/12 (revisão da onda 1, fechamento): o ajuste pontual protege o que o pedido não toca (música, legenda, letras, fecho e
velocidade; o gancho não, o trecho cortado pode ser o dele), e a recriação respeita o «mantém» explícito do dono."""
from motor.etapas.direcao import preservar_no_ajuste

ANT = {"trilha": {"id": "T1"}, "estilo": {"cor": "quente"}, "letras": [{"t": "A"}], "fecho": {"cta": "x"}, "gancho": {"fala": 1},
       "vel_fala": 1.1, "blocos": [1, 2, 3]}
NOVA = {"trilha": {"id": "T9"}, "estilo": {"cor": "fria"}, "letras": [{"t": "B"}], "fecho": {"cta": "y"}, "gancho": {"fala": 2},
        "vel_fala": 1.2, "blocos": [1, 3]}


def test_corte_pontual_protege_o_que_o_pedido_nao_toca():
    """15/12 (revisão): sem garantia nenhuma, «tira a parte do corredor» no diretor voltava com outra música, legenda e fecho.
    Agora volta igual o que o pedido não toca; o gancho e os blocos ficam com a direção nova."""
    d = preservar_no_ajuste(NOVA, ANT, "tira a parte do corredor")
    assert {k: d[k] for k in ("trilha", "estilo", "letras", "fecho", "vel_fala")} == {k: ANT[k] for k in ("trilha", "estilo", "letras", "fecho", "vel_fala")}
    assert d["gancho"] == NOVA["gancho"] and d["blocos"] == NOVA["blocos"]


def test_pontual_que_cita_a_legenda_nao_protege_a_legenda():
    d = preservar_no_ajuste(NOVA, ANT, "corrige a legenda aos 0:12")
    assert d["estilo"] == NOVA["estilo"] and d["letras"] == NOVA["letras"] and d["trilha"] == ANT["trilha"] and d["fecho"] == ANT["fecho"]


def test_pedido_que_manda_manter_a_musica_copia_so_a_musica():
    d = preservar_no_ajuste(NOVA, ANT, "tira a parte do corredor e mantém a música")
    assert d["trilha"] == ANT["trilha"] and d["gancho"] == NOVA["gancho"]


def test_sem_pedido_nada_muda():
    assert preservar_no_ajuste(NOVA, ANT, None) is NOVA


def test_recriacao_copia_so_o_que_o_dono_mandou_manter():
    """15/12 (revisão): «do zero, mas mantém a música» volta só com a música; sem «mantém», recriação não copia nada."""
    d = preservar_no_ajuste(NOVA, ANT, "quero um criativo do zero, tudo diferente, mas mantém a música")
    assert d == dict(NOVA, trilha=ANT["trilha"])
    assert preservar_no_ajuste(NOVA, ANT, "quero um criativo do zero, tudo diferente") == NOVA


def test_deixa_a_musica_mais_baixa_e_pedido_de_mudanca_e_nao_protege_a_musica():
    """Achado da revisão: «deixa a música mais baixa» virava manter=trilha e a trilha da anterior voltava (o pedido sumia)."""
    nova, ant = {"trilha": {"id": "T1", "ganho_db": -20}}, {"trilha": {"id": "T1", "ganho_db": -12}}
    assert preservar_no_ajuste(nova, ant, "deixa a música mais baixa")["trilha"]["ganho_db"] == -20


def test_nao_muda_a_musica_so_abaixa_o_volume_protege_a_musica_com_o_volume_novo():
    nova, ant = {"trilha": {"id": "T9", "ganho_db": -20}}, {"trilha": {"id": "T1", "ganho_db": -12}}
    assert preservar_no_ajuste(nova, ant, "não muda a música, só abaixa o volume")["trilha"] == {"id": "T1", "ganho_db": -20}


def test_campos_de_pedido_atendido_voltam():
    d = preservar_no_ajuste(NOVA, ANT, None, campos=["trilha", "fecho"])
    assert d["trilha"] == ANT["trilha"] and d["fecho"] == ANT["fecho"] and d["gancho"] == NOVA["gancho"]
