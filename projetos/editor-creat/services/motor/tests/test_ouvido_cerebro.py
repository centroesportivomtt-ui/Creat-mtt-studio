"""22/12: o segundo ouvido (o Gemini escuta a gravação). Os erros são os do filme 1 da batida de loja, v16, aprovado com eles."""
import json
import types

import pytest

from motor.etapas import legenda_ouvido as LO, ouvido_cerebro as OC
from motor.etapas.qa import legenda_palavras as LP


def seg(s, e, palavras, conf=0.9):
    ws = palavras.split()
    p = (e - s) / len(ws)
    return {"s": s, "e": e, "texto": palavras, "palavras": [[round(s + i * p, 3), round(s + (i + 1) * p, 3), w, conf] for i, w in enumerate(ws)]}


def txt(x):
    return " ".join(w[2] for w in x["palavras"])


@pytest.mark.parametrize("a,b", [("9 99", [9.99]), ("9,99", [9.99]), ("9 reais e 99 centavos", [9.99]), ("49 centavos", [0.49]),
                                 ("R$ 12,99", [12.99]), ("R 2 99", [2.99]), ("10 reais", [10.0]), ("60 segundos e 10 preços", [60.0, 10.0]),
                                 ("200 ml", [200.0]), ("sem número", [])])
def test_valores_na_mesma_medida(a, b):
    assert OC.valores(a) == b


def test_nome_de_produto_volta_e_o_tempo_fica():
    s = seg(8.0, 10.0, "Temos bom bom garoto hoje")
    n, trocas, duv = OC.juntar(s, "Temos Bombom Garoto hoje", 95)
    assert txt(n) == "Temos Bombom Garoto hoje" and not duv
    assert n["palavras"][0][:2] == s["palavras"][0][:2] and n["palavras"][-1][:2] == s["palavras"][-1][:2]
    assert n["palavras"][0][3] >= 0.9 and [(t["de"], t["para"]) for t in trocas] == [("bom bom", "Bombom")]
    assert all(a[1] <= b[0] + 1e-6 or a[0] <= b[0] for a, b in zip(n["palavras"], n["palavras"][1:]))


def test_palavra_que_nao_existe():
    n, trocas, _ = OC.juntar(seg(0, 2, "tá na Sonduria também"), "tá na sua lojinha também", 90)
    assert txt(n) == "tá na sua lojinha também"
    assert trocas[0]["de"] == "Sonduria" and trocas[0]["para"] == "sua lojinha"


def test_preco_so_com_duas_escutas_iguais():
    s = seg(14, 16, "R 49 00")
    n, _, duv = OC.juntar(s, "49 centavos", 95, confirmar=lambda a, b: [0.49])
    assert txt(n) == "49 centavos" and not duv and min(w[3] for w in n["palavras"]) >= 0.5
    n, _, duv = OC.juntar(seg(14, 17, "o ovo está por R 49 00 aqui"), "o ovo está por 49 centavos aqui", 95, confirmar=lambda a, b: [4.99])
    assert duv and txt(n) == "o ovo está por aqui"                 # número em dúvida não fica no texto da fala
    n, _, duv = OC.juntar(seg(0, 2, "por 9 99 hoje"), "por 9,99 hoje", 95, confirmar=lambda a, b: 1 / 0)
    assert txt(n) == "por 9,99 hoje" and not duv                  # as duas escutas já deram o mesmo valor: nem pergunta


def test_numero_que_so_a_transcricao_ouviu():
    n, _, duv = OC.juntar(seg(0, 2, "tomate hoje na nossa 799"), "tomate hoje na nossa loja", 95, confirmar=lambda a, b: [])
    assert "799" not in txt(n) and duv
    n, _, duv = OC.juntar(seg(0, 2, "tomate hoje na nossa 7,99"), "tomate hoje na nossa", 95, confirmar=lambda a, b: [7.99])
    assert "7,99" in txt(n) and not duv


def test_guardas_contra_invencao():
    s = seg(0, 2, "então chega pra cá", 0.95)
    assert OC.juntar(s, "o rato roeu a roupa", 95)[0] is s         # não lembra em nada
    assert OC.juntar(s, "então chega pra cá", 30)[0] is s          # pouca certeza
    assert OC.juntar(s, " ".join(["palavra"] * 40), 99)[0] is s    # mais palavras do que cabem no tempo
    assert OC.juntar(s, "", 99) == (s, [], [])


def test_palavra_nova_entra_sem_vao():
    s = seg(0, 1.6, "tem um Coca chega")
    n, trocas, _ = OC.juntar(s, "tem um Coca Cola 200 ml chega", 95, confirmar=lambda a, b: [200.0])
    assert txt(n) == "tem um Coca Cola 200 ml chega"
    t = [w[0] for w in n["palavras"]]
    assert t == sorted(t) and all(w[1] > w[0] for w in n["palavras"])


class Arm:
    def __init__(self, raiz):
        self.raiz = raiz

    def caminho(self, k):
        return self.raiz / k

    def existe(self, k):
        return (self.raiz / k).exists()

    def ler_json(self, k, padrao=None):
        return json.loads((self.raiz / k).read_text()) if self.existe(k) else padrao

    def gravar_json(self, k, o):
        (self.raiz / k).parent.mkdir(parents=True, exist_ok=True)
        (self.raiz / k).write_text(json.dumps(o))


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    from motor.etapas import analise
    monkeypatch.setattr(analise, "validar_analise", lambda o: None)
    monkeypatch.setattr(OC, "recorte", lambda w, a, b: b"mp3")
    monkeypatch.setattr(OC.ouvir_transcricao, "__defaults__", (None, "", lambda w, a, b: b"mp3"))
    arm = Arm(tmp_path)
    tr = {"provedor": "faster-whisper", "modelo": "turbo+trechos", "idioma": "pt", "segmentos": [
        seg(8.0, 10.0, "Temos bom bom garoto hoje"), seg(20.0, 23.0, "tá na Sonduria também"), seg(26.0, 27.0, "tá bom quatro")]}
    an = {"arquivo": {"id": "a001"}, "derivados": {"audio_wav": "derivados/p1/a001/audio.wav"}, "transcricao": tr}
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    (tmp_path / "derivados/p1/a001/audio.wav").write_bytes(b"x")
    return arm, an


def resposta(instr, partes, esquema):
    assert partes[0]["inline_data"]["mime_type"] == "audio/mp3" and "#1" in partes[1]
    return {"trechos": [{"n": 1, "texto": "Temos Bombom Garoto hoje", "certeza": 95}, {"n": 2, "texto": "tá na sua lojinha também", "certeza": 90},
                        {"n": 3, "texto": "tá bom quatro", "certeza": 90, "fora": ["quatro"]}, {"n": 9, "texto": "lixo", "certeza": 99}]}


def test_passo_inteiro_grava_e_nao_paga_de_novo(projeto):
    arm, an = projeto
    n = []
    r = OC.ouvir(arm, "p1", [an], None, dicas=["Bombom Garoto"], perguntar=lambda *a: (n.append(1), resposta(*a))[1])
    assert r["estado"] == "pronto" and r["feitos"] == 1 and len(n) == 1
    ouv = arm.ler_json("derivados/p1/a001/analise.json")["transcricao"]["ouvido"]
    assert ouv["algo"] == OC.ALGO and ouv["fora"] and any(t["de"] == "Sonduria" for t in ouv["trocas"])
    assert OC.ouvir(arm, "p1", [an], None, perguntar=lambda *a: 1 / 0)["do_cache"] == 1
    velho = {**an, "transcricao": arm.ler_json("derivados/p1/a001/ouvido_cerebro.json")["entrada"]}
    assert OC.ouvir(arm, "p1", [velho], None, dicas=["Bombom Garoto"], perguntar=lambda *a: 1 / 0)["do_cache"] == 1


def test_falha_nao_derruba(projeto):
    arm, an = projeto
    antes = json.dumps(an, sort_keys=True)
    r = OC.ouvir(arm, "p1", [an], None, perguntar=lambda *a: 1 / 0)
    assert r["estado"] == "queda" and r["frase"] and json.dumps(an, sort_keys=True) == antes


def test_a_escuta_nao_desfaz_o_segundo_ouvido(projeto, monkeypatch):
    from motor.etapas import analise, escuta
    arm, an = projeto
    crua = json.loads(json.dumps(an["transcricao"]))
    OC.ouvir(arm, "p1", [an], None, perguntar=resposta)
    from motor.etapas import alinhar as AL, termos as TM
    an["transcricao"]["alinhamento"] = {"modelo": "m", "algo": AL.ALGO, "termos": TM.versao(), "cru": "outro"}
    monkeypatch.setattr(analise, "filtrar_transcricao", lambda tr, db: tr)
    mudou, _ = escuta.aplicar(arm, "p1", "a001", an, crua, "m")
    assert mudou is False and OC.feito(an["transcricao"])


def edl_v16():
    return {"projeto": "p1", "fontes": {"C01": {"audio": "derivados/p1/a001/audio.wav"}}, "origem": {},
            "voz": [{"id": "B1", "fonte": "C01", "s0": 7.9, "s1": 10.1, "t0": 0.0, "t1": 2.0, "vel": 1.1, "texto": "Temos bom garoto hoje"},
                    {"id": "B2", "fonte": "C01", "s0": 19.9, "s1": 23.1, "t0": 2.0, "t1": 4.91, "vel": 1.1, "texto": "tá na Sonduria também"},
                    {"id": "B3", "fonte": "C01", "s0": 25.9, "s1": 27.1, "t0": 4.91, "t1": 6.0, "vel": 1.1, "texto": "tá bom quatro"}],
            "legendas": {"palavras": [[0.1, 0.4, "Temos", 0], [0.8, 1.1, "bom", 0], [1.2, 1.5, "garoto", 1], [1.6, 1.9, "hoje", 0],
                                      [2.1, 2.7, "tá", 0], [2.8, 3.4, "na", 0], [3.5, 4.1, "sonduria", 1], [4.2, 4.8, "também", 0],
                                      [5.0, 5.2, "tá", 0], [5.3, 5.5, "bom", 0], [5.6, 5.9, "quatro", 1]]}}


def test_conferencia_acusa_e_o_conserto_refaz_de_graca(projeto, monkeypatch):
    arm, an = projeto
    monkeypatch.setattr(OC, "Gemini", lambda cfg, reg=None: resposta)
    OC.ouvir(arm, "p1", [an], None, perguntar=resposta)
    fontes = types.SimpleNamespace(audio=lambda fid: arm.raiz / "derivados/p1/a001/audio.wav")
    edl = edl_v16()
    c = types.SimpleNamespace(edl=edl, fontes=fontes, cfg=None)
    monkeypatch.setattr(OC, "garantir", lambda *a, **k: {})
    r = LP.checar(c)
    assert r["ok"] is False and [x["peca"] for x in r["valor"]["pecas"]] == ["B1", "B2"] and "sua lojinha" in r["detalhe"]
    notas = LO.refazer(edl, {"B1", "B2"}, LP.palavras_das_fontes(edl, fontes))
    tela = [w[2] for w in edl["legendas"]["palavras"]]
    assert "sonduria" not in [t.lower() for t in tela] and "Bombom" in tela and "lojinha" in tela and len(notas) == 2
    assert LP.checar(types.SimpleNamespace(edl=edl, fontes=fontes, cfg=None))["ok"] is True   # sem laço
    grandes = [w[2] for w in edl["legendas"]["palavras"] if w[3]]
    assert "quatro" not in grandes and len(grandes) == 2
    assert LO.vozes_de_fora(edl["voz"], {"C01": an["transcricao"]["ouvido"]["fora"]})[0][0] > 5.0


def test_legenda_corrigida_a_mao_nao_e_acusada(projeto):
    arm, an = projeto
    OC.ouvir(arm, "p1", [an], None, perguntar=resposta)
    edl = edl_v16()
    edl["legendas"]["palavras"][6][2] = "lojinha"
    edl["legendas"]["palavras"][1:3] = [[0.8, 1.5, "Bombom Garoto", 1]]
    assert LO.velhas(edl, {"C01": an["transcricao"]["ouvido"]}) == []


def test_troca_leve_nao_segura_filme():
    ouv = {"C01": {"trocas": [{"s": 8.0, "e": 8.3, "de": "para", "para": "pra"}]}}
    edl = {"voz": [{"id": "B1", "fonte": "C01", "s0": 8, "s1": 9, "t0": 0, "t1": 1}], "legendas": {"palavras": [[0, 0.3, "para", 0]]}}
    assert LO.velhas(edl, ouv) == []


def test_palavra_grande_que_nao_vende():
    assert not any(LP.pode_destacar(x) for x in ("sem", "quatro", "reais", "Na", "é"))
    assert all(LP.pode_destacar(x) for x in ("9,99", "Garoto", "promoção", "R$ 2,99", "tomate"))
