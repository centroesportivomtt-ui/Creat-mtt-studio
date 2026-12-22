"""Preço na tela x preço na fala (09/12, portão de áudio do dono: "preço e moeda conferidos no áudio"), dentro da checagem fatos.
Transcritor falso: devolve a fala pedida, palavra a palavra; nada pago, nada de modelo."""
import types

import pytest

from motor import config
from motor.etapas.qa import fatos as Q


def _toks(frase: str, t0: float = 10.0):
    return [(w, t0 + i * 0.3) for i, w in enumerate(frase.split())]


@pytest.mark.parametrize("fala,valor", [
    ("por apenas R$ 9,99 hoje", 9.99),
    ("leva por R$9,99", 9.99),
    ("custa 9,99 no caixa", 9.99),
    ("sai por nove e noventa e nove", 9.99),
    ("sai por nove noventa e nove", 9.99),
    ("só dez reais", 10.0),
    ("só 10 reais", 10.0),
    ("um real", 1.0),
    ("nove reais e noventa e nove centavos", 9.99),
    ("cento e vinte reais", 120.0),
    ("R$ 1.299,90 à vista", 1299.90),
    ("mil e duzentos reais", 1200.0),
    ("noventa e nove centavos", 0.99),
])
def test_preco_falado(fala, valor):
    vs = [v for v, _ in Q.precos_falados(_toks(fala))]
    assert vs and abs(vs[0] - valor) < 0.005, (fala, vs)


@pytest.mark.parametrize("fala", ["há 30 anos na cidade", "são 3 dias de festa", "nove em cada dez clientes", "cem por cento natural"])
def test_numero_que_nao_e_preco_nao_vira_preco(fala):
    assert Q.precos_falados(_toks(fala)) == []


@pytest.mark.parametrize("fala", [
    "abre às 8 e 30", "abrimos às 18:30", "dia 10/12", "garrafa de 2,5 litros", "garrafa de 2,50 litros", "são 3 e 15",
    "das oito e trinta", "tem 15 20 pessoas", "abre 18h30", "50% de desconto", "2,50 por cento",
])
def test_hora_data_medida_e_quantidade_nao_viram_preco(fala):
    """09/12 (revisão): antes "18:30" virava R$ 18,30, "2,5 litros" R$ 2,50 e "3 e 15" R$ 3,15: aviso falso de preço diferente."""
    assert Q.precos_falados(_toks(fala)) == [], fala


@pytest.mark.parametrize("fala,valor", [
    ("custa 9,99 por quilo", 9.99), ("dez conto", 10.0), ("nove e noventa e nove reais", 9.99), ("custa nove noventa e nove", 9.99),
])
def test_preco_com_marca_de_dinheiro_continua_valendo(fala, valor):
    vs = [v for v, _ in Q.precos_falados(_toks(fala))]
    assert vs and abs(vs[0] - valor) < 0.005, (fala, vs)


def test_token_com_varias_virgulas_nao_derruba_a_conferencia():
    """09/12 (revisão): "1,2,3" (o transcritor juntou) levantava ValueError e a conferência de preço x fala do filme inteiro caía."""
    assert Q.precos_falados(_toks("vai 1,2,3 já e custa R$ 9,99")) == [(9.99, 11.5)]
    assert Q.precos_falados(_toks("1.2.34 1,234,56")) == []
    assert Q.preco_da_tela("R$ 1,2,3") is None


def test_hora_perto_do_cartao_nao_acusa_preco_diferente(tmp_path, dados, monkeypatch):
    cartao = [{"id": "m1", "modelo": "cartao", "de": 9.0, "ate": 12.0, "props": {"linhas": ["R$ 7,99"]}}]
    edl = _edl([[10.0, 10.3, "leva"]], cartao)
    for fala in ("abrimos às 18:30", "garrafa de 2,5 litros", "vai 1,2,3 já"):
        c = _conf(tmp_path, monkeypatch, edl, fala)
        assert c["ok"] and "PREÇO DIFERENTE" not in c["detalhe"] and "não conferido" not in c["detalhe"], (fala, c)


@pytest.mark.parametrize("tela,valor", [("R$ 9,99", 9.99), ("R$9,99", 9.99), ("10 reais", 10.0), ("R$ 1.299,90", 1299.9), ("275 ml", None)])
def test_preco_da_tela(tela, valor):
    assert Q.preco_da_tela(tela) == (pytest.approx(valor) if valor is not None else None)


def _edl(pal, motion=None):
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 30.0, "fontes": {}, "voz": [],
            "planos": [], "motion": motion or [], "legendas": {"palavras": pal}, "trilha": {"chave": None}, "sfx": [],
            "master": {"lufs": -14, "tp": -1.0},
            "qa": {"fatos": {"estado": "conferido", "conferido_em": "2026-12-09", "itens": [{"status": "confirmado", "dito": "R$ 9,99"}]}}}


def _conf(tmp_path, monkeypatch, edl, fala):
    from motor.etapas import qa

    def transcrever(self, nome, arq, **k):
        assert nome == "mix"
        ws = [[10.0 + i * 0.3, 10.25 + i * 0.3, w, 0.9] for i, w in enumerate(fala.split())]
        return {"segmentos": [{"texto": fala, "palavras": ws}] if ws else []}
    monkeypatch.setattr(qa.Conferencia, "transcrever", transcrever)
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), mix=tmp_path / "mix.wav", so=["fatos"])
    c = rel["checagens"][0]
    # 21/12: só o preço da LEGENDA diferente do falado segura (o conserto é sempre do editor); o resto de fatos é aviso
    assert rel["aprovado"] is not bool(c.get("bloqueia")), c
    return c


LEG = [[10.0, 10.3, "leva"], [10.3, 10.6, "por"], [10.6, 10.9, "R$"], [10.9, 11.4, "9,99"]]


def test_preco_igual_passa(tmp_path, dados, monkeypatch):
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por nove e noventa e nove")
    assert c["ok"], c["detalhe"]
    assert "1 preço(s) da tela conferido(s) com a fala" in c["detalhe"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "igual"


def test_preco_diferente_na_legenda_segura_e_o_editor_conserta_sozinho(tmp_path, dados, monkeypatch):
    """21/12 (batida de loja do Super Kal, filme 1): a legenda dizia «99 reais» num milho de R$ 2,99 e o filme foi entregue com o
    aviso. Na LEGENDA o preço diferente do falado segura, e o conserto grátis resolve sempre (junta o preço ou tira o número)."""
    from motor.etapas import conserto_local as CL
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por R$ 10")
    assert not c["ok"] and c["bloqueia"], c
    assert "PREÇO DIFERENTE NA FALA: a tela diz R$ 9,99 e a fala diz R$ 10,00 (10,0 s)" in c["detalhe"], c["detalhe"]
    edl = _edl(LEG)
    novo, feitos, restantes = CL.consertar(edl, {"aprovado": False, "checagens": [c]})
    assert restantes == [] and any("não bate com a fala e sai da legenda" in f for f in feitos)
    assert [w[2] for w in novo["legendas"]["palavras"]] == ["leva", "por"]                # o preço errado saiu; o resto fica
    c2 = _conf(tmp_path, monkeypatch, novo, "leva por R$ 10")
    assert c2["ok"], c2                                                                   # sem preço na legenda, nada a divergir


def test_preco_partido_na_legenda_e_juntado_em_vez_de_tirado(tmp_path, dados, monkeypatch):
    from motor.etapas import conserto_local as CL
    partida = [[10.0, 10.3, "Fugini"], [10.35, 10.6, "2"], [10.7, 11.0, "99"], [11.05, 11.4, "reais"]]
    c = _conf(tmp_path, monkeypatch, _edl(partida), "Fugini por R$ 2,99")
    assert c["bloqueia"] and "a tela diz 99 reais" in c["detalhe"], c["detalhe"]
    novo, feitos, restantes = CL.consertar(_edl(partida), {"aprovado": False, "checagens": [c]})
    assert restantes == [] and [w[2] for w in novo["legendas"]["palavras"]] == ["Fugini", "2,99", "reais"]
    assert _conf(tmp_path, monkeypatch, novo, "Fugini por R$ 2,99")["ok"]


def test_preco_diferente_no_cartao_continua_aviso(tmp_path, dados, monkeypatch):
    cartao = [{"id": "m1", "modelo": "cartao", "de": 9.0, "ate": 12.0, "props": {"linhas": ["R$ 9,99"]}}]
    c = _conf(tmp_path, monkeypatch, _edl([[10.0, 10.3, "leva"]], cartao), "leva por R$ 10")
    assert not c["ok"] and not c["bloqueia"], c


def test_preco_da_legenda_nao_ouvido_avisa_e_do_cartao_nao(tmp_path, dados, monkeypatch):
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por um precinho")
    assert not c["ok"] and "não ouvi na fala: R$ 9,99" in c["detalhe"], c["detalhe"]
    cartao = [{"id": "m1", "modelo": "cartao", "de": 9.0, "ate": 12.0, "props": {"linhas": ["R$ 9,99"]}}]
    c = _conf(tmp_path, monkeypatch, _edl([[10.0, 10.3, "leva"]], cartao), "leva hoje")
    assert c["ok"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "nao_ouvido", c


def test_sem_transcricao_nao_muda_o_resultado():
    edl = _edl(LEG)
    r = Q.checar(types.SimpleNamespace(edl=edl))
    assert r["ok"] is True and "preço x fala não conferido" in r["detalhe"], r


def test_sem_preco_na_tela_nao_ouve_nada(tmp_path, dados, monkeypatch):
    edl = _edl([[10.0, 10.3, "vem"], [10.3, 10.6, "comigo"]])
    edl["qa"]["fatos"] = {"estado": "sem_numeros"}
    from motor.etapas import qa
    monkeypatch.setattr(qa.Conferencia, "transcrever", lambda *a, **k: pytest.fail("não devia transcrever sem preço na tela"))
    c = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), so=["fatos"])["checagens"][0]
    assert c["ok"] and "preço" not in c["detalhe"], c


def test_conserto_do_preco_tira_so_o_preco_reprovado_e_deixa_os_outros(tmp_path, dados, monkeypatch):
    """Revisão de 22/12: a janela é a frase inteira; os outros preços e medidas da frase ficam."""
    from motor.etapas import conserto_local as CL
    pal = [[10.0, 10.2, "milho"], [10.25, 10.5, "R$ 2,99"], [10.55, 10.8, "feijão"], [10.85, 11.1, "R$ 4,50"], [11.15, 11.4, "275"], [11.45, 11.7, "ml"]]
    valor = {"precos_x_fala": {"legenda_diverge": [{"tela": "R$ 4,50", "onde": "legenda", "t": 10.0, "ate": 11.7, "fala": ["R$ 5,40"]}]}}
    edl = _edl([list(p) for p in pal])
    notas = CL.consertar_preco_legenda(edl, valor)
    assert len(notas) == 1 and [w[2] for w in edl["legendas"]["palavras"]] == ["milho", "R$ 2,99", "feijão", "275", "ml"]
    duas = _edl([[10.0, 10.2, "por"], [10.25, 10.5, "99"], [10.55, 10.8, "reais"], [10.85, 11.1, "ou"], [11.15, 11.4, "R$ 2,99"]])
    v2 = {"precos_x_fala": {"legenda_diverge": [{"tela": "99 reais", "onde": "legenda", "t": 10.0, "ate": 11.4, "fala": ["R$ 2,99"]}]}}
    CL.consertar_preco_legenda(duas, v2)
    assert [w[2] for w in duas["legendas"]["palavras"]] == ["por", "ou", "R$ 2,99"]


def test_preco_que_o_editor_corrigiu_na_tela_nao_segura_nem_e_apagado(tmp_path, dados, monkeypatch):
    """Revisão de 22/12: a verificação de fatos corrigiu a legenda para o valor certo (a fala disse o errado): fica aviso, como antes."""
    edl = _edl(LEG)
    edl["qa"]["fatos"]["trocas"] = [{"de": "R$ 10,00", "para": "R$ 9,99"}]
    c = _conf(tmp_path, monkeypatch, edl, "leva por R$ 10")
    assert not c["ok"] and not c["bloqueia"], c
    assert c["valor"]["precos_x_fala"]["legenda_diverge"] == []


# ---------------------------------------------------------------- 22/12: a segunda escuta, na gravação
def _edl_voz(pal):
    e = _edl(pal)
    e["voz"] = [{"id": "B1.0", "fonte": "C01", "s0": 17.2, "s1": 18.7, "t0": 10.0, "t1": 11.5, "texto": "R 49 00"}]
    return e


def _na_fonte(monkeypatch, texto, pedidos=None):
    from motor.etapas import qa

    def janela(self, fid, a, b):
        if pedidos is not None:
            pedidos.append((fid, round(a, 2), round(b, 2)))
        if texto is None:
            return None
        ws = [[0.2 + i * 0.3, 0.45 + i * 0.3, w, 0.9] for i, w in enumerate(texto.split())]
        return {"segmentos": [{"texto": texto, "palavras": ws}]}
    monkeypatch.setattr(qa.Conferencia, "transcrever_janela", janela)


LEG49 = [[10.0, 10.3, "Coca"], [10.6, 11.4, "R$ 49,00"], [12.0, 12.3, "Maggi"], [12.4, 12.9, "R$ 2,99"]]


def test_preco_da_legenda_que_ninguem_ouviu_segura_e_sai_da_legenda(tmp_path, dados, monkeypatch):
    """22/12 (batida de loja do Super Kal, filme 1 v10): a legenda mostrava «R$ 49,00» numa Coca-Cola de 49 centavos e a
    conferência só avisava «não ouvi na fala». Preço da legenda que nenhuma escuta confirma segura, e o conserto é grátis."""
    from motor.etapas import conserto_local as CL
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "leva por um precinho")
    assert not c["ok"] and c["bloqueia"] and "não ouvi na fala: R$ 9,99" in c["detalhe"], c
    novo, feitos, restantes = CL.consertar(_edl(LEG), {"aprovado": False, "checagens": [c]})
    assert restantes == [] and [w[2] for w in novo["legendas"]["palavras"]] == ["leva", "por"], (feitos, novo["legendas"])


def test_a_gravacao_confirma_o_preco_que_a_musica_escondeu(tmp_path, dados, monkeypatch):
    pedidos = []
    _na_fonte(monkeypatch, "tem um caldo Maggi hoje 2,99 e a Coca por R$ 49", pedidos)
    c = _conf(tmp_path, monkeypatch, _edl_voz(LEG49), "chega pra loja meu irmão")
    it = c["valor"]["precos_x_fala"]["itens"]
    assert c["ok"] and [i["status"] for i in it] == ["igual", "igual"] and all(i["confirmado_na_fonte"] for i in it), c
    assert pedidos and pedidos[0] == ("C01", 15.7, 19.5)            # a peça de voz com a folga (o nome do produto vem antes)


def test_a_gravacao_diz_outro_valor_o_preco_errado_sai_e_o_certo_fica(tmp_path, dados, monkeypatch):
    from motor.etapas import conserto_local as CL
    _na_fonte(monkeypatch, "tem um Coca-Cola 200ml 49 centavos tem um caldo Maggi hoje 2,99")
    c = _conf(tmp_path, monkeypatch, _edl_voz(LEG49), "chega pra loja meu irmão")
    it = {i["tela"]: i for i in c["valor"]["precos_x_fala"]["itens"]}
    assert c["bloqueia"] and it["R$ 49,00"]["status"] == "diferente" and it["R$ 49,00"]["fala"][0] == "R$ 0,49", c
    assert it["R$ 2,99"]["status"] == "igual"
    novo, feitos, restantes = CL.consertar(_edl_voz(LEG49), {"aprovado": False, "checagens": [c]})
    assert restantes == [] and [w[2] for w in novo["legendas"]["palavras"]] == ["Coca", "Maggi", "R$ 2,99"], (feitos, novo["legendas"])


def test_sem_a_gravacao_vale_a_escuta_do_filme(tmp_path, dados, monkeypatch):
    _na_fonte(monkeypatch, None)
    c = _conf(tmp_path, monkeypatch, _edl_voz(LEG), "leva por nove e noventa e nove")
    assert c["ok"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "igual"
    c = _conf(tmp_path, monkeypatch, _edl_voz(LEG), "leva por um precinho")
    assert c["bloqueia"] and c["valor"]["precos_x_fala"]["itens"][0]["status"] == "nao_ouvido"


# ---------------------------------------------------------------- 22/12 (revisão): não apagar preço certo, não ouvir minutos
def test_numeros_do_valor_ouvidos_sem_a_palavra_reais_ficam_so_no_aviso(tmp_path, dados, monkeypatch):
    """A régua do preço falado é conservadora («leva por 10» não conta como preço). Se a escuta ouviu os números do valor, a
    legenda não foi desmentida: aviso, sem segurar nem apagar."""
    leg10 = [[10.0, 10.3, "leva"], [10.3, 10.6, "por"], [10.6, 11.4, "R$ 10,00"]]
    c = _conf(tmp_path, monkeypatch, _edl(leg10), "leva por 10")
    it = c["valor"]["precos_x_fala"]["itens"][0]
    assert not c["bloqueia"] and it["status"] == "nao_ouvido" and it["numeros_ouvidos"] is True, c
    c = _conf(tmp_path, monkeypatch, _edl(LEG), "o milho dois e noventa e nove")       # ouviu 2 e 99; a legenda diz 9,99
    assert c["bloqueia"] and c["valor"]["precos_x_fala"]["itens"][0]["numeros_ouvidos"] is False


def test_dois_precos_na_mesma_frase_o_confirmado_nao_desmente_o_outro(tmp_path, dados, monkeypatch):
    _na_fonte(monkeypatch, "a Coca quarenta e nove tem o Maggi por 2,99")
    c = _conf(tmp_path, monkeypatch, _edl_voz(LEG49), "chega pra loja meu irmão")
    it = {i["tela"]: i for i in c["valor"]["precos_x_fala"]["itens"]}
    assert it["R$ 2,99"]["status"] == "igual" and it["R$ 49,00"]["status"] == "nao_ouvido" and it["R$ 49,00"]["numeros_ouvidos"]
    assert not c["bloqueia"], c


def test_janelas_da_gravacao_nao_juntam_pecas_distantes():
    voz = [{"fonte": "C01", "s0": 30.0, "s1": 33.0, "t0": 11.0, "t1": 13.0}, {"fonte": "C01", "s0": 250.0, "s1": 254.0, "t0": 13.0, "t1": 15.0},
           {"fonte": "C01", "s0": 33.2, "s1": 35.0, "t0": 15.0, "t1": 16.0}, {"fonte": "C02", "s0": 5.0, "s1": 6.0, "t0": 40.0, "t1": 41.0}]
    assert Q.janelas_na_fonte(voz, 11.0, 16.0) == [("C01", 28.5, 35.8), ("C01", 248.5, 254.8)]
    longa = [{"fonte": "C01", "s0": 10.0, "s1": 100.0, "t0": 0.0, "t1": 90.0}]
    (fid, a, b), = Q.janelas_na_fonte(longa, 0.0, 90.0)
    assert b - a <= Q.JANELA_FONTE_MAX + Q.FOLGA_FONTE_ANTES + Q.FOLGA_FONTE_DEPOIS + 1e-6


@pytest.mark.parametrize("pal, tela, fica", [
    ([[10.0, 10.3, "Coca"], [10.3, 10.6, "R$"], [10.6, 11.0, "49,00."]], "R$ 49,00", ["Coca"]),
    ([[10.0, 10.3, "custa"], [10.3, 10.8, "49,00"], [10.8, 11.2, "reais,"]], "49,00 reais", ["custa"]),
    ([[10.0, 10.3, "Coca"], [10.3, 11.0, "R$49,00!"]], "R$49,00", ["Coca"]),
    ([[10.0, 10.3, "Coca"], [10.3, 11.0, "R$ 49,00."]], "R$ 49,00", ["Coca"]),
])
def test_conserto_do_preco_acha_a_palavra_com_pontuacao(pal, tela, fica):
    from motor.etapas import conserto_local as CL
    edl = _edl(pal)
    valor = {"precos_x_fala": {"legenda_diverge": [{"tela": tela, "onde": "legenda", "t": 10.0, "ate": 11.5, "fala": [], "status": "nao_ouvido"}]}}
    notas = CL.consertar_preco_legenda(edl, valor)
    assert notas and [w[2] for w in edl["legendas"]["palavras"]] == fica, (notas, edl["legendas"]["palavras"])


def test_preco_reprovado_sem_palavra_na_legenda_nao_finge_conserto():
    from motor.etapas import conserto_local as CL
    edl = _edl([[10.0, 10.3, "leva"], [10.3, 10.6, "hoje"]])
    c = {"id": "fatos", "ok": False, "bloqueia": True,
         "valor": {"precos_x_fala": {"legenda_diverge": [{"tela": "R$ 9,99", "onde": "legenda", "t": 10.0, "ate": 11.0, "fala": [], "status": "nao_ouvido"}]}}}
    novo, feitos, restantes = CL.consertar(edl, {"aprovado": False, "checagens": [c]})
    assert "fatos" not in restantes                     # (segunda revisão) a palavra já não está na legenda: nada pendente
    edl = _edl([[10.0, 10.3, "leva"], [10.3, 10.9, "R$9.99"]])                         # está lá, num formato que o conserto não lê
    novo, feitos, restantes = CL.consertar(edl, {"aprovado": False, "checagens": [c]})
    assert "fatos" in restantes


def test_peca_de_voz_longa_a_gravacao_e_ouvida_em_volta_do_preco():
    """(segunda revisão) Numa peça de 60 s o preço falado aos 45 s ficava fora dos primeiros 30 s ouvidos e o preço certo era apagado."""
    voz = [{"fonte": "C01", "s0": 100.0, "s1": 160.0, "t0": 0.0, "t1": 60.0}]
    assert Q.janelas_na_fonte(voz, 45.0, 46.5) == [("C01", 143.5, 147.3)]


def test_preco_igual_noutro_ponto_do_filme_nao_absolve_o_errado(tmp_path, dados, monkeypatch):
    """(segunda revisão) «R$ 49,00» aos 10 s com a gravação dizendo 49 centavos reprova, mesmo que outra legenda do filme mostre
    «R$ 0,49»: só o preço da MESMA frase é vizinho."""
    leg = [[10.0, 10.3, "Coca"], [10.6, 11.4, "R$ 49,00"], [40.0, 40.3, "bala"], [40.4, 41.0, "R$ 0,49"]]
    edl = _edl_voz(leg)
    _na_fonte(monkeypatch, "tem um Coca-Cola 200ml 49 centavos")
    c = _conf(tmp_path, monkeypatch, edl, "chega pra loja meu irmão")
    it = {i["tela"]: i for i in c["valor"]["precos_x_fala"]["itens"]}
    assert c["bloqueia"] and it["R$ 49,00"]["status"] == "diferente", c


def test_preco_do_vizinho_dito_antes_na_mesma_frase_nao_desmente_este(tmp_path, dados, monkeypatch):
    """Batida de loja, filme 1 v11: «R$ 49,00» (14,7 s) e «R$ 2,99» (19,2 s) na mesma frase da legenda; a gravação só deu o
    «49 centavos». O da Coca reprova; o do caldo não foi desmentido por ele (é procurado em volta da palavra dele)."""
    leg = [[13.2, 13.4, "Coca"], [14.67, 15.73, "R$ 49,00"], [16.0, 16.3, "Chega"], [18.3, 18.8, "Maggi"], [19.2, 19.9, "R$ 2,99"]]
    edl = _edl(leg)
    edl["voz"] = [{"id": "B2", "fonte": "C01", "s0": 13.0, "s1": 20.2, "t0": 13.0, "t1": 20.2, "texto": "x"}]
    from motor.etapas import qa

    def janela(self, fid, a, b):                            # «49 centavos» dito aos 15,0 s da gravação; o resto sem número
        return {"segmentos": [{"texto": "49 centavos", "palavras": [[15.0 - a, 15.3 - a, "49", 0.9], [15.3 - a, 15.8 - a, "centavos", 0.9]]}]}
    monkeypatch.setattr(qa.Conferencia, "transcrever_janela", janela)
    c = _conf(tmp_path, monkeypatch, edl, "chega pra loja meu irmão")
    it = {i["tela"]: i for i in c["valor"]["precos_x_fala"]["itens"]}
    assert it["R$ 49,00"]["status"] == "diferente" and it["R$ 49,00"]["fala"] == ["R$ 0,49"]
    assert it["R$ 2,99"]["status"] == "nao_ouvido" and it["R$ 2,99"].get("fonte") == []
    assert Q.tempo_do_preco_na_legenda(edl, {"trecho": "R$ 2,99", "valor": 2.99, "de": 13.2, "ate": 19.9}) == (19.2, 19.9)
