"""30/12: o grafismo que o dono descreve no pedido vai para a tela, na palavra certa, e a conferência cobra (prova: comunicado de loja)."""
import copy

import pytest

from motor import pedido as PED
from motor import telas_pedidas as T
from motor.etapas import tipografia as TI
from motor.etapas.montagem import rostos as R
from motor.etapas.montagem import texto_caixas as TC

PEDIDO = """Edite o vídeo anexo (formato vertical 9:16) para a Loja Azul.
1. CORTE:
- Faça um corte seco (jump cut) removendo pausas e conversas de bastidores (ex: falas sobre "fazer card agora de tarde", "né guerreiro").
  1) Gancho (00:00-00:05): "Vamos falar de 5x2! Novos horários na Loja Azul."
2. RITMO:
- Aplique zoom a cada corte de frase para manter o ritmo acelerado e disfarçar os cortes.
- Efeitos sonoros (SFX): sons de "pop" e "whoosh" na entrada dos elementos gráficos e textos.
3. MOTION GRAPHICS:
- [Gancho]: Insira um título animado grande no topo/centro: "AVISO IMPORTANTE: ESCALA 5x2" com fundo preto translúcido e destaque em amarelo.
- [Domingos e Feriados]: Exiba um motion graphic de ícone de calendário com um "X" vermelho e a tag "FECHADO: DOMINGOS E FERIADOS".
- [Novo Horário]: Crie um card animado comparativo na tela mostrando: "SÁBADO: DE 15h ➔ AGORA ATÉ 18h24" com ícone de relógio pulsando.
- [Descanso da Equipe]: Elemento visual sutil (ícone de coração ou aperto de mão) reforçando a valorização dos colaboradores.
- [CTA Final]: Barra animada no terço inferior com os ícones do Instagram, TikTok, YouTube e Facebook + "@lojaazul" (ou texto "Siga a Loja Azul").
4. LEGENDAS:
- Legendas dinâmicas (2 a 4 palavras por bloco), centralizadas.
- Destaques automáticos (em amarelo) nas palavras-chave: "5x2", "NOVOS HORÁRIOS", "DOMINGOS E FERIADOS", "SÁBADO", "18h24", "DESCANSO"."""

FALA = [(2.7, "falar"), (2.9, "5"), (3.1, "por"), (3.3, "2"), (4.2, "novos"), (4.5, "horários"), (6.0, "sábado"), (10.0, "feriados"), (10.4, "não"), (10.7, "vamos"),
        (11.0, "abrir"), (15.0, "domingos"), (15.5, "também"), (16.0, "né"), (20.0, "para"), (20.2, "o"), (20.4, "sábado"), (21.0, "até"), (21.3, "6"), (21.6, "horas"),
        (21.9, "e"), (22.1, "24"), (26.0, "nosso"), (26.3, "funcionário"), (26.8, "descansando"), (27.4, "mais"), (28.0, "descanso"), (32.0, "siga"), (32.4, "Instagram"),
        (33.0, "YouTube"), (33.5, "Facebook"), (35.0, "gente")]


def _edl(**k):
    e = {"formato": {"w": 1080, "h": 1920}, "duracao": 40.0, "origem": {"cena_hoje": True}, "sfx": [], "efeitos": [],
         "planos": [{"id": "P0", "fonte": "C1", "t0": 0.0, "t1": 38.0, "s0": 0.0, "vel": 1.0, "enquadre": [[0, 1, 0.5, 0.5], [1, 1, 0.5, 0.5]]}],
         "legendas": {"modelo": "legenda", "y": 0.62, "palavras": [[t, t + 0.3, w, 0, 0] for t, w in FALA]},
         "motion": [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "atras": True, "props": {"linhas": ["*AVISO*"], "y": 0.3, "troca": {"de": "a", "para": "b"}}},
                    {"id": "fecho", "modelo": "fecho", "de": 38.0, "ate": 40.0, "props": {"cta": ["SIGA"], "arroba": "@lojaazul"}}]}
    e.update(k)
    return e


def test_le_os_cinco_elementos_e_nada_mais():
    its = T.ler(PEDIDO)
    assert [i["tipo"] for i in its] == ["titulo", "calendario", "relogio", "coracao", "redes"]
    assert its[0]["texto"] == "AVISO IMPORTANTE: ESCALA 5x2" and its[0]["placa"]
    assert its[3]["texto"] == "DESCANSO DA EQUIPE"                     # sem aspas: o rótulo da seção
    assert its[4]["redes"] == ["instagram", "tiktok", "youtube", "facebook"] and its[4]["texto"] == "@lojaazul"


@pytest.mark.parametrize("texto", ["", "Corta as pausas e deixa dinâmico", 'ele fala "bom dia" no começo', 'legenda em amarelo na palavra "preço"',
                                   'sem título, e nada de "OFERTA" na tela', "coloca um coração quando ele fala amor", 'não coloca o selo "NOVIDADE"',
                                   "faz um vídeo com a barra de chocolate", 'a placa da loja diz "ABERTO", mostra ela',
                                   'no vídeo tem um cartaz escrito "PROMOÇÃO"', 'no fecho escreve "SIGA A LOJA"', 'coloca o preço "R$ 9,99" na tela'])
def test_conversa_comum_nao_vira_grafismo(texto):
    assert T.ler(texto, True) == [] and T.ler(texto, False) == []


@pytest.mark.parametrize("texto", ['tira o texto "PROMOÇÃO"', 'o texto na tela está "SAL DE ERVA", o certo é "SAL DE ERVAS"', 'está escrito "Loja Asul", corrige para "Loja Azul"',
                                   'troca o texto "SAL" por "SAL GROSSO" na tela', 'aquele "PROMOÇÃO" na tela ficou feio', 'o título "OFERTA" ficou ótimo',
                                   'na tela apareceu "R$ 9,90", tira isso', 'escreve certo "Loja Azul"', 'tá escrito "picanha" mas é "fraldinha"',
                                   'o título está errado: "OFERTA IMPORTNTE"', 'não gostei do selo "novo"', 'corrige o letreiro que diz "PROMOSSÃO"',
                                   'o título mostra "Sabado" sem o acento', 'por que o título "PROMOÇÃO" sumiu?', 'o título "OFERTAS" aparece cortado',
                                   'no card aparece "picanha", é fraldinha', 'o card "DOMINGOS" some rápido, precisa ficar mais tempo', 'o card "X10" entra cedo',
                                   'o selo "velho" pode sair', 'deixa o título "OFERTA" maior'])
def test_queixa_de_filme_pronto_nao_cria_painel(texto):
    assert T.ler(texto, inicial=False) == []


@pytest.mark.parametrize("texto,tipo,escrito", [
    ('coloca esse texto na tela: "ABERTO HOJE"', "aviso", "ABERTO HOJE"), ('coloca um card "SEMANA AZUL" para essa semana', "aviso", "SEMANA AZUL"),
    ('põe um selo "ÚLTIMOS DIAS" porque tá acabando', "aviso", "ÚLTIMOS DIAS"), ('coloca um cartão "ENTREGA HOJE", mas discreto', "aviso", "ENTREGA HOJE"),
    ('insere um calendário "FECHADO: DOMINGO", a loja está fechada', "calendario", "FECHADO: DOMINGO"), ('manda um texto na tela "VEM PRA LOJA"', "aviso", "VEM PRA LOJA"),
    ('muda o título para "SEMANA DA CARNE"', "titulo", "SEMANA DA CARNE")])
def test_ordem_do_dono_vale_no_ajuste(texto, tipo, escrito):
    assert [(i["tipo"], i["texto"]) for i in T.ler(texto, inicial=False)] == [(tipo, escrito)]


def test_pedido_do_comeco_numa_linha_so():
    t = ('Vídeo da loja, mas sem exagero, para essa semana que a loja está cheia: título "SEMANA AZUL" bem grande, um calendário com a tag "ATÉ SEXTA", '
         'um cartão com "SÁBADO: DE 15h -> AGORA ATÉ 18h" e no final uma barra com instagram e tiktok, o vídeo que saiu antes ficou lento')
    assert [i["tipo"] for i in T.ler(t)] == ["titulo", "calendario", "relogio", "redes"]


@pytest.mark.parametrize("texto,tipos", [
    ('Quero o título "OFERTA DO DIA" e o calendário "FECHADO DOMINGO"', ["titulo", "calendario"]),
    ('Quero o título "OFERTA DO DIA" e a barra com instagram e tiktok "@loja"', ["titulo", "redes"]),
    ('Quero um título "OFERTA DO DIA" e calendário "FECHADO DOMINGO"', ["titulo", "calendario"]),
    ('Quero um card "ENTREGA HOJE", com ícone de caminhão', ["aviso"])])
def test_cada_texto_fica_com_o_elemento_dele(texto, tipos):
    its = T.ler(texto)
    assert [i["tipo"] for i in its] == tipos and its[0]["texto"] in ("OFERTA DO DIA", "ENTREGA HOJE") and all(i["texto"] != "OFERTA DO DIA" for i in its[1:])


@pytest.mark.parametrize("texto", ['faz o título "OFERTAS" durar mais', 'bota o título "OFERTAS" embaixo', 'coloca o título "OFERTAS" em vermelho', 'quero o selo "NOVO" piscando'])
def test_ajuste_que_cita_o_que_ja_esta_na_tela(texto):
    d = {}
    t = 'Título: "OFERTAS DE NATAL LOJA AZUL"\nColoca um selo "NOVO" na tela'
    PED.registrar(d, t, PED.ler(t, inicial=True), de=None, antes=None)
    PED.registrar(d, texto, PED.ler(texto), de="v1", antes={"gancho": "OFERTAS DE / *NATAL*"})
    assert [v["texto"] for v in PED.telas_vivas(d["pedidos"])] == ["OFERTAS DE NATAL LOJA AZUL", "NOVO"]
    t = 'muda o título para "OFERTAS"'
    PED.registrar(d, t, PED.ler(t), de="v1", antes=None)
    assert "OFERTAS" in [v["texto"] for v in PED.telas_vivas(d["pedidos"])] and len(PED.telas_vivas(d["pedidos"])) == 2


def test_a_releitura_nao_cobra_tela_do_diretor_e_a_conta_e_por_palavra_inteira():
    le = PED.sem_telas(PED.ler('bota o título "OFERTA" embaixo'))
    assert not [i for i in le["itens"] if i["campo"] in ("tela", "chaves")]
    t = [{"tipo": "titulo", "texto": "OFERTAS DE NATAL"}]
    assert not T.ja_no_filme({"tipo": "titulo", "texto": "OFERTA"}, t) and T.ja_no_filme({"tipo": "titulo", "texto": "de natal"}, t)
    assert not T.ja_no_filme({"tipo": "calendario", "texto": "NATAL"}, t) and T.ja_no_filme({"tipo": "titulo", "texto": "OFERTAS"}, [], "OFERTAS DE / *NATAL*")


def test_serie_nao_leva_o_titulo_de_um_filme_para_o_outro():
    d = {}
    PED.registrar(d, PEDIDO, PED.ler(PEDIDO, inicial=True), de=None, antes=None)
    assert [v["tipo"] for v in PED.telas_vivas(PED.sem_telas_do_tema(d["pedidos"]))] == ["redes"]


def test_destaca_tambem_soma():
    d = {}
    for t, ini in ((PEDIDO, True), ('destaca também "carne", "frango", "linguiça"', False)):
        PED.registrar(d, t, PED.ler(t, inicial=ini), de=None, antes=None)
    assert PED.chaves_vivas(d["pedidos"])[0] == "5x2" and PED.chaves_vivas(d["pedidos"])[-1] == "linguiça"


def test_dois_elementos_na_mesma_frase():
    its = T.ler('Quero um título "OFERTA DO DIA" e no final uma barra com instagram e whatsapp.')
    assert [(i["tipo"], i["texto"]) for i in its] == [("titulo", "OFERTA DO DIA"), ("redes", "")]


def test_lista_por_virgula_nao_mistura_os_textos():
    its = T.ler('Quero um título "OFERTA DO DIA", um calendário "FECHADO DOMINGO" e uma barra com instagram e whatsapp')
    assert [(i["tipo"], i["texto"]) for i in its] == [("titulo", "OFERTA DO DIA"), ("calendario", "FECHADO DOMINGO"), ("redes", "")]


def test_relogio_sem_seta_e_filme_curto_nao_prendem_a_entrega():
    v = T.ler('coloca um relógio com o texto "Aberto até 18h"')
    e = _edl()
    T.no_edl(e, v)
    assert v[0]["tipo"] == "relogio" and T.presente(e, v[0])
    c = _edl(duracao=9.0)
    c["motion"][-1].update(de=7.2, ate=9.0)
    av = T.no_edl(c, T.ler(PEDIDO))
    r = [PED.atende(i, c) for i in PED.ler(PEDIDO, inicial=True)["itens"] if i["campo"] == "tela"]
    assert False not in r and None in r and any("ficou de fora" in a for a in av)


def test_projeto_de_antes_sai_igual():
    velho = [{"id": "pd1", "texto": PEDIDO, "estado": "atendido", "itens": [{"id": "formato", "campo": "formato", "tipo": "restricao", "valor": "9:16"}]}]
    assert PED.telas_vivas(velho) == [] and PED.chaves_vivas(velho) == []


def test_ordem_simples_do_dono():
    um = lambda t: [(i["tipo"], i["texto"]) for i in T.ler(t)]                  # noqa: E731
    assert um('Escreva na tela "Sábado até 18h24" quando ele falar do horário') == [("aviso", "Sábado até 18h24")]
    assert um('põe um cartão com o endereço "Rua A, 10"') == [("aviso", "Rua A, 10")]
    assert [i["texto"] for i in T.ler('muda o título "OFERTA" para "PROMOÇÃO"', inicial=False)] == ["PROMOÇÃO"]
    assert um('Título: "5x2 CHEGOU"') == [("titulo", "5x2 CHEGOU")]


def test_ritmo_acelerado_nao_e_queixa():
    ids = lambda t: [i["id"] for i in PED.ler(t)["itens"]]                      # noqa: E731
    assert "fala_natural" not in ids(PEDIDO) and "fala_natural" not in ids("quero um vídeo com ritmo acelerado")
    for q in ("o vídeo ficou muito acelerado", "a fala está acelerada", "voz acelerada demais", "não quero acelerado", "ficou rápido demais", "sem acelerar"):
        assert "fala_natural" in ids(q), q


def test_cada_elemento_entra_na_palavra_dele():
    e = _edl()
    assert T.no_edl(e, T.ler(PEDIDO)) == []
    q = {m["props"]["tipo"]: m for m in e["motion"] if m["modelo"] == T.MODELO}
    assert q["calendario"]["de"] == pytest.approx(9.9) and q["calendario"]["props"]["sobre"] == "FECHADO"
    assert 20.2 < q["relogio"]["de"] < 20.5                             # o «sábado» do horário, não o do começo
    assert q["relogio"]["props"]["horas"] == [15, 18.4] and q["relogio"]["props"]["antes"] == "DE 15h" and q["relogio"]["props"]["agora"] == "AGORA ATÉ 18h24"
    assert 26 < q["coracao"]["de"] < 27.5 and 31.8 < q["redes"]["de"] < 32.5
    g = e["motion"][0]
    assert g["props"]["linhas"] == ["AVISO IMPORTANTE", "*ESCALA 5x2*"] and g["props"]["placa"] and "atras" not in g and "troca" not in g["props"]
    assert e["motion"][-1]["id"] == "fecho" and len([s for s in e["sfx"] if s["som"] == "chip"]) == 4
    ord_ = sorted(q.values(), key=lambda m: m["de"])
    assert all(a["ate"] < b["de"] for a, b in zip(ord_, ord_[1:])) and all(m["ate"] - m["de"] >= T.MIN_S - 0.31 for m in ord_)
    for m in ord_:
        x0, y0, x1, y1 = TC.caixa_camada(m)
        assert x0 >= TC.ZONA["esquerda"] and x1 <= 1080 - TC.ZONA["direita"] and y1 <= 1920 - TC.ZONA["base"]
    antes = copy.deepcopy(e["motion"])
    T.no_edl(e, T.ler(PEDIDO))
    assert e["motion"] == antes                                         # segunda passada não duplica


def test_o_que_a_direcao_escreveu_igual_sai_e_o_resto_fica():
    e = _edl()
    e["motion"][1:1] = [{"id": "r1", "modelo": "rotulo", "de": 14.0, "ate": 16.0, "props": {"titulo": "FECHADO DOMINGOS/FERIADOS", "x": 60, "y": 330}},
                        {"id": "r2", "modelo": "rotulo", "de": 4.0, "ate": 5.5, "props": {"titulo": "LOJA CENTRO", "x": 60, "y": 330}}]
    T.no_edl(e, T.ler(PEDIDO))
    ids = [m["id"] for m in e["motion"]]
    assert "r1" not in ids and "r2" in ids


def test_a_fala_nao_diz_e_mesmo_assim_aparece():
    e = _edl(legendas={"modelo": "legenda", "palavras": [[5.0, 5.4, "oi", 0, 0]]})
    av = T.no_edl(e, T.ler(PEDIDO))
    assert len([m for m in e["motion"] if m["modelo"] == T.MODELO]) == 4 and len(av) == 4


def test_a_conferencia_cobra_e_o_dono_pode_tirar():
    lei = PED.ler(PEDIDO, inicial=True)
    dados = {}
    PED.registrar(dados, PEDIDO, lei, de=None, antes=None)
    e = _edl()
    r = {x["item"]: x["atendido"] for x in PED.marcar(dados, e, "v1")}
    assert [r[f"tela_{k}"] for k in range(1, 6)] == [False] * 5            # o filme de antes, que passou «2 de 2», agora é cobrado
    T.no_edl(e, PED.telas_vivas(PED.vivos(dados)))
    assert all(x["atendido"] for x in PED.marcar(dados, e, "v2") if x["item"].startswith("tela_"))
    assert not any(x.startswith("tela") for x in PED.restricoes(PED.vivos(dados)))
    PED.registrar(dados, "tira o calendário", PED.ler("tira o calendário"), de="v2", antes=None)
    assert [v["tipo"] for v in PED.telas_vivas(PED.vivos(dados))] == ["titulo", "relogio", "coracao", "redes"]
    t = 'muda o título para "LOJA NOVA"'
    PED.registrar(dados, t, PED.ler(t), de="v3", antes=None)
    assert [v["texto"] for v in PED.telas_vivas(PED.vivos(dados)) if v["tipo"] == "titulo"] == ["LOJA NOVA"]      # o antigo não fica cobrando


def test_so_as_palavras_do_dono_levam_cor():
    ch = T.palavras_chave(PEDIDO)
    assert ch[:2] == ["5x2", "NOVOS HORÁRIOS"] and len(ch) == 6
    assert T.palavras_chave('destaca a palavra "preço"') == []
    e = _edl()
    e["legendas"]["palavras"][13][3] = 1                                # «né», marcado pela casa
    n = T.destacar(e, ch)
    marc = [w[2] for w in e["legendas"]["palavras"] if w[3]]
    assert n == len(marc) and "né" not in marc and "descansando" not in marc
    assert marc == ["5", "por", "2", "novos", "horários", "sábado", "feriados", "domingos", "sábado", "6", "horas", "e", "24", "descanso"]
    TI.vestir(e)
    if e["legendas"].get("acervo") and e["legendas"]["modelo"] == "legenda":
        assert e["legendas"]["acervo"]["props"]["corFala"] != e["legendas"]["acervo"]["props"]["corChave"]


def test_legenda_nunca_sobe_no_rosto_nem_desce_da_zona_por_causa_do_painel():
    q = {"id": "q", "modelo": T.MODELO, "de": 5.0, "ate": 8.0, "props": {"tipo": "relogio", "y": TC.y_do_quadro({"tipo": "relogio"})}}
    ob = R._obstaculos({"motion": [q]}, 1080, 1920)
    assert len(ob) == 1 and isinstance(ob[0][2], R.CaixaCartao) and ob[0][2].quadro
    # rosto baixo no quadro: o painel vai para o alto, nunca some
    e = {"motion": [q]}
    R.encaixar_quadros(e, {5.5: [(300, 1150, 700, 1450)]}, 1080, 1920)
    assert TC.caixa_quadro(q["props"])[1] == pytest.approx(TC.ZONA["topo"] + 6, abs=2)
    R.encaixar_quadros(e, {5.5: [(300, 400, 700, 900)]}, 1080, 1920)
    assert TC.caixa_quadro(q["props"])[3] == pytest.approx(1920 - TC.ZONA["base"] - 6, abs=2)


def test_o_desenho_e_a_conta_do_motor_batem():
    import re

    from motor import config
    js = (config.KIT / "kit" / "modelos" / "quadro_pedido.js").read_text(encoding="utf-8")
    alt = {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", js[js.index("export const ALTURA"):js.index("};", js.index("export const ALTURA"))])}
    assert alt == TC.QUADRO_ALTURA and set(T.DUR) == set(alt)
    for r in T.REDES:
        assert (config.KIT / "assets" / "elementos" / "icones" / f"brand-{r}.svg").is_file()
