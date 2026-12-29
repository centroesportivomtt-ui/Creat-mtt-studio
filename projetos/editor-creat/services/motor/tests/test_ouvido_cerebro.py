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
                                 ("200 ml", [200.0]), ("sem número", []), ("nove e noventa e nove", [9.99]),
                                 ("quarenta e nove centavos", [0.49]), ("vinte e nove reais", [29.0]), ("1.000", [1000.0]), ("nove reais", [9.0]), ("2 99 reais", [2.99]), ("20 reais", [20.0]), ("10 30 reais", [10.0, 30.0])])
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


def so_a_escuta(perguntar):
    """22/12: a segunda escuta às cegas das palavras em disputa é outra chamada, com outro formato (tests/test_texto_dito_2212.py):
    fica fora da conta dos testes da escuta principal."""
    return lambda instr, partes, esquema: {"audios": []} if instr is OC.INSTRUCAO_CEGA else perguntar(instr, partes, esquema)


def test_passo_inteiro_grava_e_nao_paga_de_novo(projeto):
    arm, an = projeto
    n = []
    r = OC.ouvir(arm, "p1", [an], None, dicas=["Bombom Garoto"], perguntar=so_a_escuta(lambda *a: (n.append(1), resposta(*a))[1]))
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
    assert LO.velhas(edl, {"C01": an["transcricao"]["ouvido"]}, {"C01": [w for x in an["transcricao"]["segmentos"] for w in x["palavras"]]}) == []


def test_troca_leve_nao_segura_filme():
    ouv = {"C01": {"trocas": [{"s": 8.0, "e": 8.3, "de": "para", "para": "pra"}]}}
    edl = {"voz": [{"id": "B1", "fonte": "C01", "s0": 8, "s1": 9, "t0": 0, "t1": 1}], "legendas": {"palavras": [[0, 0.3, "para", 0]]}}
    assert LO.velhas(edl, ouv, {}) == []


def test_palavra_grande_que_nao_vende():
    assert not any(LP.pode_destacar(x) for x in ("sem", "quatro", "reais", "Na", "é"))
    assert all(LP.pode_destacar(x) for x in ("9,99", "Garoto", "promoção", "R$ 2,99", "tomate"))


# ---------------- revisão de 22/12
def test_palavra_repetida_tirada_nao_acusa_a_que_ficou():
    s = seg(0, 2, "hoje tem picanha picanha no açougue")
    n, trocas, _ = OC.juntar(s, "hoje tem picanha no açougue", 95)
    assert trocas and txt(n) == "hoje tem picanha no açougue"
    voz = [{"id": "B1", "fonte": "C01", "s0": 0, "s1": 2, "t0": 0, "t1": 2}]
    edl = {"voz": voz, "legendas": {"palavras": [[*w[:3], 0] for w in n["palavras"]]}}
    ouv, pp = {"C01": {"trocas": trocas}}, {"C01": n["palavras"]}
    assert LO.velhas(edl, ouv, pp) == []
    velha = {"voz": voz, "legendas": {"palavras": [[*w[:3], 0] for w in s["palavras"]]}}
    LO.refazer(velha, {"B1"}, pp)
    assert LO.velhas(velha, ouv, pp) == [] and [w[2] for w in velha["legendas"]["palavras"]].count("picanha") == 1


def test_peca_que_ficou_sem_fala_perde_a_palavra_errada():
    voz = [{"id": "B1", "fonte": "C01", "s0": 0, "s1": 2, "t0": 0, "t1": 2}]
    edl = {"voz": voz, "legendas": {"palavras": [[0.2, 0.9, "sonduria", 1]]}}
    ouv, pp = {"C01": {"trocas": [{"s": 0.2, "e": 0.9, "de": "sonduria", "para": ""}]}}, {"C01": [[9, 9.5, "outra", 0.9]]}
    assert LO.velhas(edl, ouv, pp)
    assert LO.refazer(edl, {"B1"}, pp) and edl["legendas"]["palavras"] == [] and LO.velhas(edl, ouv, pp) == []


def test_numero_por_extenso_nao_se_perde():
    n, _, duv = OC.juntar(seg(0, 2, "leva nove reais hoje"), "leva 9 reais hoje", 95, confirmar=lambda a, b: None)
    assert txt(n) == "leva 9 reais hoje" and not duv
    n, _, duv = OC.juntar(seg(0, 2, "tem alguns sabores"), "tem 12 sabores", 95, confirmar=lambda a, b: None)
    assert txt(n) == "tem alguns sabores" and duv


def test_porcentagem_nao_e_real_e_milhar_nao_e_um():
    chamou = []
    OC.juntar(seg(0, 2, "desconto de 50% hoje"), "desconto de 50 reais hoje", 95, confirmar=lambda a, b: chamou.append(1))
    OC.juntar(seg(0, 2, "são 1 pontos hoje"), "são 1.000 pontos hoje", 95, confirmar=lambda a, b: chamou.append(1))
    assert len(chamou) == 2


def test_numero_sozinho_ou_ouvido_mal_so_com_prova():
    n, _, duv = OC.juntar(seg(0, 1, "R 49 00"), "49 centavos", 95, confirmar=lambda a, b: [])
    assert n["palavras"] == [] and duv
    n, _, duv = OC.juntar(seg(0, 2, "por 12,99 aqui"), "por 13 aqui", 30, confirmar=lambda a, b: [])
    assert txt(n) == "por aqui" and duv
    n, _, _ = OC.juntar(seg(0, 2, "por 12,99 aqui"), "por 13 aqui", 30, confirmar=lambda a, b: [12.99])
    assert txt(n) == "por 12,99 aqui"


def test_bloco_que_falhou_e_refeito_uma_vez_e_so_ele(projeto, monkeypatch):
    arm, an = projeto
    an["transcricao"]["segmentos"].append(seg(120, 123, "outro trecho lá longe"))
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    falha, chamadas = [True], []

    def perguntar(instr, partes, esquema):
        chamadas.append(partes[1])
        if "lá longe" in partes[1]:
            if falha[0]:
                raise RuntimeError("429")
            return {"trechos": [{"n": 1, "texto": "outro texto lá longe", "certeza": 95}]}
        return resposta(instr, partes, esquema)
    OC.ouvir(arm, "p1", [an], None, perguntar=so_a_escuta(perguntar))
    assert len(chamadas) == 2 and not OC.feito(an["transcricao"]) and not OC.completo(an["transcricao"])
    falha[0] = False
    OC.ouvir(arm, "p1", [an], None, perguntar=so_a_escuta(perguntar))
    assert len(chamadas) == 3 and OC.completo(an["transcricao"])
    assert "outro texto lá longe" in [s["texto"] for s in an["transcricao"]["segmentos"]]
    assert any(t["de"] == "Sonduria" for t in an["transcricao"]["ouvido"]["trocas"])      # o que já tinha sido ouvido continua


def test_falha_total_nao_e_paga_a_cada_conferencia(projeto):
    arm, an = projeto
    n = []

    def cai(*a):
        n.append(1)
        raise RuntimeError("429")
    for _ in range(6):
        OC.ouvir(arm, "p1", [an], None, perguntar=cai)
    assert len(n) == OC.TENTATIVAS_MAX


def test_filme_antigo_alinhado_nao_perde_o_segundo_ouvido(projeto):
    from motor.etapas import escuta
    arm, an = projeto
    crua = json.loads(json.dumps(an["transcricao"]))
    an["transcricao"]["alinhamento"] = {"modelo": None, "algo": "x", "termos": "y", "cru": escuta.hash_cru(crua)}
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    OC.ouvir(arm, "p1", [an], None, perguntar=resposta)
    assert an["transcricao"]["ouvido"]["entrada"] == escuta.hash_cru(crua)


def test_analise_trocada_enquanto_ouvia_fica_a_nova(projeto):
    arm, an = projeto

    def perguntar(*a):
        nova = {**an, "transcricao": {**an["transcricao"], "segmentos": [seg(0, 1, "leitura nova")]}}
        arm.gravar_json("derivados/p1/a001/analise.json", nova)
        return resposta(*a)
    OC.ouvir(arm, "p1", [an], None, perguntar=perguntar)
    assert arm.ler_json("derivados/p1/a001/analise.json")["transcricao"]["segmentos"][0]["texto"] == "leitura nova"


def test_plano_b_da_palavra_grande_nao_pega_numero_por_extenso():
    from motor.etapas.resolvedor import chaves_cineticas
    for frase in ("só sessenta reais", "leve quatro quilos", "por cinquenta centavos"):
        ws = [[i * 0.3, i * 0.3 + 0.28, w, 0] for i, w in enumerate(frase.split())]
        assert not any(w[3] for w in chaves_cineticas(ws))


# ---------------- 22/12: o bloco inteiro em fila
def bloco(segs, textos, confirmar=None):
    rs = [None if t is None else {"texto": t[0], "certeza": t[1]} if isinstance(t, tuple) else {"texto": t, "certeza": 95} for t in textos]
    novos, trocas, duv = OC.juntar_bloco(segs, rs, confirmar)
    for n in novos:
        ts = [w[0] for w in n["palavras"]]
        assert ts == sorted(ts) and all(w[1] > w[0] for w in n["palavras"])
        assert n["texto"] == " ".join(w[2] for w in n["palavras"])
    return novos, trocas, duv


def test_palavra_que_mudou_de_trecho_nao_sai_duas_vezes():
    segs = [seg(0, 2, "está na ação do dia tem um"), seg(2.2, 3.4, "Coca Cola gelada")]
    novos, _, _ = bloco(segs, ["está na ação do dia tem uma Coca Cola gelada", ""])
    assert " ".join(n["texto"] for n in novos) == "está na ação do dia tem uma Coca Cola gelada"
    novos, _, _ = bloco(segs, ["está na ação do dia", "tem uma Coca Cola gelada"])
    assert " ".join(n["texto"] for n in novos) == "está na ação do dia tem uma Coca Cola gelada"


def test_preco_partido_na_emenda_e_um_numero_so():
    segs = [seg(33, 35, "milho verde Fugini 2"), seg(35.7, 37, "99 reais chega")]
    novos, _, duv = bloco(segs, ["milho verde Fugini, 2,99.", "Chega"], lambda a, b: None)
    todas = [w for n in novos for w in n["palavras"]]
    assert [w[2] for w in todas] == ["milho", "verde", "Fugini,", "2,99.", "Chega"] and not duv
    preco = next(w for w in todas if "2,99" in w[2])
    assert preco[1] - preco[0] < 1.0 and preco[0] >= 35.7                                 # fica onde o preço termina de ser dito


def test_trecho_sem_resposta_ou_incerto_fica_e_o_resto_melhora():
    segs = [seg(0, 1, "temos bom bom garoto"), seg(1.2, 2.2, "vem pra loja"), seg(2.4, 3.4, "tá na sonduria hoje")]
    novos, trocas, _ = bloco(segs, ["temos Bombom Garoto", None, ("tá na lojinha hoje", 0.93)])
    assert [n["texto"] for n in novos] == ["temos Bombom Garoto", "vem pra loja", "tá na lojinha hoje"]
    assert novos[1] is segs[1] and len(trocas) == 2
    novos, _, duv = bloco(segs, ["temos Bombom Garoto", ("qualquer coisa", 20), "tá na lojinha hoje"])
    assert novos[1]["texto"] == "vem pra loja" and duv


def test_numero_de_trecho_sem_resposta_pede_a_escuta_as_cegas_uma_vez():
    n = []
    novos, trocas, duv = bloco([seg(0, 2, "por 7,99 hoje")], [None], lambda a, b: n.append(1) or [])
    assert len(n) == 1 and novos[0]["texto"] == "por hoje" and duv and trocas[0]["de"] == "7,99"


def test_palavra_nova_no_comeco_do_trecho_nao_estica_a_anterior():
    segs = [seg(0, 1, "vem pra loja"), seg(5, 6, "maçã fuji doce")]
    novos, _, _ = bloco(segs, ["vem pra loja", "Tem uma maçã fuji doce"])
    assert novos[0]["palavras"][-1][1] <= 1.01 and novos[1]["texto"] == "Tem uma maçã fuji doce"


def test_titulo_com_o_preco_dito_em_centavos_fica():
    from motor.etapas import numero_sem_fonte as NSF
    edl = {"voz": [{"texto": "tem uma Coca-Cola 200 ml, 49 centavos"}], "motion": [{"id": "t", "modelo": "palavra_tela", "de": 0, "ate": 1, "props": {"texto": "SÓ R$ 0,49"}}]}
    NSF.aplicar(edl)
    assert edl["motion"] and edl["motion"][0]["props"]["texto"] == "SÓ R$ 0,49"
    edl["voz"][0]["texto"] = "tem uma Coca-Cola 200 ml"
    NSF.aplicar(edl)
    assert not edl["motion"]


def test_exame_do_preco_confia_no_segundo_ouvido(projeto, monkeypatch):
    from motor.etapas.qa import fatos
    arm, an = projeto
    an["transcricao"]["segmentos"] = [seg(8.0, 10.0, "por 10 reais hoje aqui")]
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    fontes = types.SimpleNamespace(audio=lambda fid: arm.raiz / "derivados/p1/a001/audio.wav")
    edl = {"voz": [{"id": "B1", "fonte": "C01", "s0": 8, "s1": 10, "t0": 0, "t1": 2, "vel": 1}]}
    c = types.SimpleNamespace(edl=edl, fontes=fontes)
    assert not fatos.ouvido_confirma(c, 10.0, 0, 2)                # ninguém ouviu ainda: vale a escuta de sempre
    OC.ouvir(arm, "p1", [an], None, perguntar=lambda *a: {"trechos": [{"n": 1, "texto": "por 10 reais hoje aqui", "certeza": 95}]})
    assert fatos.ouvido_confirma(c, 10.0, 0, 2) and not fatos.ouvido_confirma(c, 12.0, 0, 2)


def test_reais_so_fica_grande_junto_do_numero():
    pal = [[0, 0.3, "9,99", 1], [0.35, 0.6, "reais", 1], [2, 2.3, "reais", 1], [3, 3.2, "sem", 1], [3.3, 3.6, "tomate", 1]]
    LP.podar_destaques(pal)
    assert [w[3] for w in pal] == [1, 1, 0, 0, 1]


def test_legenda_refeita_tem_uma_palavra_grande_por_pagina():
    leg = {"modelo": "legenda_cinetica", "palavras": [[0, 0.3, "Bombom", 1], [0.32, 0.6, "Garoto", 1], [0.62, 0.9, "9,99", 1]]}
    LO._escolha_do_resolvedor({"legendas": leg}, [(0.0, 1.0)])     # 22/12: a mesma escolha do resolvedor
    assert [w[2] for w in leg["palavras"] if w[3]] == ["9,99"]


def test_sinal_do_numero_fica_na_legenda():
    from motor.etapas.conserto_local import _palavra_limpa
    from motor.etapas.resolvedor import _limpa
    for f in (_limpa, _palavra_limpa):
        assert [f(x) for x in ("50%,", "2ª", "10º.", "9,99,", "R$ 9,99.", "viu?")] == ["50%", "2ª", "10º", "9,99", "R$ 9,99", "viu"]


# ---------------- 22/12, segunda revisão
def junto(novos):
    return " ".join(n["texto"] for n in novos if n["texto"])


def test_vizinho_incerto_nao_faz_sumir_nem_dobrar_palavra():
    segs = [seg(0, 1, "leva o"), seg(1.2, 2.4, "queijo minas hoje")]
    novos, _, _ = bloco(segs, [("leva o queijo", 30), "minas hoje"])
    assert junto(novos) == "leva o queijo minas hoje"
    segs = [seg(0, 1, "temos o"), seg(1.2, 2.4, "bom garoto")]
    novos, _, _ = bloco(segs, ["temos o Bombom Garoto", ""])
    assert junto(novos) == "temos o Bombom Garoto"
    segs = [seg(0, 1, "temos o"), seg(1.2, 3.4, "bom garoto e é bom demais")]
    novos, _, _ = bloco(segs, ["temos o Bombom Garoto", ("hum", 10)])
    assert junto(novos) == "temos o Bombom Garoto e é bom demais"


def test_pontuacao_no_meio_do_preco_nao_o_apaga():
    novos, _, duv = bloco([seg(0, 2, "por 2 49 hoje")], ["por 2, 49. Hoje!"], lambda a, b: None)
    assert "49" in junto(novos) and not duv


def test_preco_por_extenso_tambem_pede_duas_escutas():
    novos, _, duv = bloco([seg(0, 2, "leva por nove reais hoje")], ["leva por quatro reais hoje"], lambda a, b: [7.0])
    assert junto(novos) == "leva por hoje" and duv                  # ninguém concordou: o preço não fica no texto
    novos, _, duv = bloco([seg(0, 2, "leva por nove reais hoje")], ["leva por quatro reais hoje"], lambda a, b: [4.0])
    assert junto(novos) == "leva por quatro reais hoje" and not duv
    novos, _, _ = bloco([seg(0, 2, "são dois sabores bons")], ["são três sabores bons"], lambda a, b: [])
    assert junto(novos) == "são dois sabores bons"                  # contagem não é preço: na dúvida fica a transcrição


@pytest.mark.parametrize("tela,certo", [("49", "4,99"), ("9", "9,99"), ("799", "7,99"), ("49,00", "49 centavos")])
def test_preco_errado_na_legenda_e_acusado_e_consertado(tela, certo):
    s = seg(0, 2, f"apenas {tela} hoje")
    n, trocas, _ = OC.juntar(s, f"apenas {certo} hoje", 95, confirmar=lambda a, b: OC.valores(certo))
    voz = [{"id": "B1", "fonte": "C01", "s0": 0, "s1": 2, "t0": 0, "t1": 2}]
    edl = {"voz": voz, "legendas": {"palavras": [[*w[:3], 0] for w in s["palavras"]]}}
    ouv, pp = {"C01": {"trocas": trocas}}, {"C01": n["palavras"]}
    assert [x["peca"] for x in LO.velhas(edl, ouv, pp)] == ["B1"]
    LO.refazer(edl, {"B1"}, pp)
    assert LO.velhas(edl, ouv, pp) == [] and OC.valores(" ".join(w[2] for w in edl["legendas"]["palavras"])) == OC.valores(certo)


def test_bloco_pendente_e_ouvido_mesmo_com_o_comeco_do_trecho_mexido(projeto):
    arm, an = projeto
    an["transcricao"]["segmentos"].append(seg(120, 123, "outro trecho lá longe"))
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    falha, n = [True], []

    def perguntar(instr, partes, esquema):
        n.append(1)
        if "lá longe" in partes[1]:
            if falha[0]:
                raise RuntimeError("429")
            return {"trechos": [{"n": 1, "texto": "outro texto lá longe", "certeza": 95}]}
        return resposta(instr, partes, esquema)
    OC.ouvir(arm, "p1", [an], None, perguntar=so_a_escuta(perguntar))
    assert an["transcricao"]["ouvido"]["pendentes"] == [[120.0, 123.0]]
    an["transcricao"]["segmentos"][-1]["s"] = 120.45                # o alinhamento encolhe o trecho
    arm.gravar_json("derivados/p1/a001/analise.json", an)
    falha[0] = False
    OC.ouvir(arm, "p1", [an], None, perguntar=so_a_escuta(perguntar))
    assert len(n) == 3 and OC.completo(an["transcricao"]) and an["transcricao"]["segmentos"][-1]["texto"] == "outro texto lá longe"


def test_propriedades_sorteadas():
    import random
    rnd = random.Random(7)
    voc = ("temos hoje loja o a de tomate maçã fuji queijo minas Garoto Bombom picanha carne arroz feijão leite café barato promoção vem pra "
           "quilo oferta 9,99 2,49 12,90 49 reais centavos dois nove").split()
    for caso in range(1500):
        segs, t = [], 0.0
        for _ in range(rnd.randint(1, 4)):
            k = rnd.randint(1, 7)
            segs.append(seg(round(t, 2), round(t + 0.35 * k, 2), " ".join(rnd.choice(voc) for _ in range(k)), rnd.choice((0.3, 0.9))))
            t += 0.35 * k + rnd.random()
        igual, _, _ = bloco(segs, [x["texto"] for x in segs], lambda a, b: None)
        assert junto(igual) == junto(segs), caso                                       # resposta igual ao rascunho: nada some nem dobra
        ponto, _, _ = bloco(segs, [x["texto"].replace(" ", ", ", 1) + "." for x in segs], lambda a, b: None)
        limpa = lambda x: [w.strip(".,") for w in x.split()]                            # noqa: E731
        assert limpa(junto(ponto)) == limpa(junto(segs)), caso
        rs = [rnd.choice((None, "", x["texto"], " ".join(rnd.choice(voc) for _ in range(rnd.randint(1, 8))),
                          (x["texto"], rnd.choice((0, 30, 0.95, 99))))) for x in segs]
        novos, trocas, duv = bloco(segs, rs, lambda a, b: rnd.choice(([], None, [9.99], [49.0])))
        ts = [w[0] for n in novos for w in n["palavras"]]
        assert ts == sorted(ts), caso
        for n in novos:
            assert all(n["s"] - 1e-6 <= w[0] and w[1] <= n["e"] + 0.03 for w in n["palavras"]), caso
        # filme antigo com a legenda velha: acusa, refaz e não acusa mais (sem laço)
        voz = [{"id": f"B{i}", "fonte": "C01", "s0": x["s"], "s1": x["e"], "t0": x["s"], "t1": x["e"]} for i, x in enumerate(segs)]
        edl = {"voz": voz, "legendas": {"palavras": [[*w[:3], 0] for x in segs for w in x["palavras"]]}}
        ouv, pp = {"C01": {"trocas": trocas}}, {"C01": [w for n in novos for w in n["palavras"]]}
        ids = {x["peca"] for x in LO.velhas(edl, ouv, pp)}
        LO.refazer(edl, ids, pp)
        assert not {x["peca"] for x in LO.velhas(edl, ouv, pp)} & ids, (caso, ids)


def test_entradas_tortas_nunca_levantam():
    for r in ({}, {"texto": None, "certeza": None}, {"texto": 3, "certeza": "alta"}, {"texto": "ok", "certeza": "95"}, {"n": 1}):
        OC.juntar_bloco([seg(0, 1, "vem pra loja")], [r])
    OC.juntar_bloco([{"s": 0, "e": 1, "texto": "", "palavras": []}], [{"texto": "vem", "certeza": 90}])
    OC.juntar_bloco([{"s": 0, "e": 1, "texto": "vem", "palavras": [[0, 1, "vem", None]]}], [{"texto": "vem", "certeza": 90}])
    OC.juntar_bloco([], [])


class _GeminiQuePendura:
    def __init__(self, falhas):
        self.falhas, self.pedidos = falhas, []

    def _gerar(self, instr, partes, **kw):
        self.pedidos.append(kw)
        if len(self.pedidos) <= self.falhas:
            raise RuntimeError("Gemini não respondeu em 170 s: The read operation timed out")
        return '{"trechos": []}', {"modelo": "m", "custo_usd": 0.01}


def _boca(g, gastos):
    from motor.etapas import ouvido_cerebro as OC
    b = OC.Gemini.__new__(OC.Gemini)
    b.g, b.registrar = g, gastos.append
    return b


def test_escuta_pensa_menos_e_deixa_o_modelo_seguinte_assumir():
    """22/12 (batida, no ar): uma chamada só, no raciocínio máximo, gastou os 150 s e nenhuma gravação foi ouvida."""
    from motor.etapas import ouvido_cerebro as OC
    g, gastos = _GeminiQuePendura(1), []
    assert _boca(g, gastos)("i", ["p"], OC.ESQUEMA) == {"trechos": []} and len(gastos) == 1
    assert [k["rebaixar"] for k in g.pedidos] == list(OC.NIVEIS_DA_ESCUTA) and min(k["rebaixar"] for k in g.pedidos) >= 1
    assert all(2 * k["tempo_s"] <= k["prazo_s"] for k in g.pedidos)                  # no prazo de uma volta cabem duas chamadas
    with pytest.raises(RuntimeError):
        _boca(_GeminiQuePendura(9), [])("i", ["p"], OC.ESQUEMA)


def test_teto_por_chamada_passa_a_vez_ao_modelo_seguinte(monkeypatch):
    import io
    import urllib.request
    from motor.cerebro import gemini_vertex as G
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g._fila, g.fixo, g.modelo = "k", ("lento", "outro"), False, "lento"
    vistos = []

    def abre(rq, timeout):
        vistos.append((rq.full_url.rsplit("/", 1)[-1].split(":")[0], timeout))
        if len(vistos) == 1:
            raise TimeoutError("The read operation timed out")
        return io.BytesIO(b'{"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}')
    monkeypatch.setattr(urllib.request, "urlopen", abre)
    monkeypatch.setattr(G.CerebroGemini, "_descanso", {})
    monkeypatch.setattr(G.CerebroGemini, "_fora_do_ar", {})
    t, uso = g._gerar("s", ["p"], prazo_s=170, tempo_s=80, pensar=True, rebaixar=1)
    assert t == "{}" and uso["modelo"] == "outro" and [v[0] for v in vistos] == ["lento", "outro"] and max(v[1] for v in vistos) <= 80


def test_preco_confirmado_volta_a_legenda_que_estava_muda():
    """22/12 (batida): «49 centavos» da Coca ficou sem legenda por dúvida; o Gemini ouviu, e o conserto devolve."""
    pp = {"C01": [[1.0, 1.4, "Coca-Cola", 0.85], [1.5, 2.3, "49", 0.85], [2.3, 2.7, "centavos,", 0.85], [3.0, 3.4, "chega", 0.99]]}
    ouv = {"C01": {"trocas": [{"s": 1.5, "e": 2.7, "de": "R $49 ,00.", "para": "49 centavos,"}]}}
    edl = {"voz": [{"id": "B1", "fonte": "C01", "s0": 1.45, "s1": 2.8, "t0": 0.0, "t1": 1.35, "vel": 1.0, "texto": "x"},
                   {"id": "B2", "fonte": "C01", "s0": 2.95, "s1": 3.5, "t0": 1.35, "t1": 1.9, "vel": 1.0, "texto": "chega"}],
           "legendas": {"palavras": [[1.4, 1.8, "chega", 0]]}}
    assert LO.velhas(edl, ouv, pp) == [] and [x["peca"] for x in LO.mudas(edl, ouv, pp)] == ["B1"]
    LO.refazer(edl, {"B1"}, pp)
    assert OC.valores(" ".join(w[2] for w in edl["legendas"]["palavras"])) == OC.valores("49 centavos") and LO.mudas(edl, ouv, pp) == []


def test_a_grafia_que_a_legenda_acerta_nao_e_erro_da_transcricao():
    """29/12: a legenda escreve «parrilha» e «bota»; o ouvido escreveu «parrilla» e «botar». O filme inteiro ficou segurado por isso."""
    def edl(palavra, hoje=True):
        return {"origem": {"montagem_hoje": True, "tela_dita": True} if hoje else {}, "voz": [{"id": "B1", "fonte": "C01", "s0": 0.0, "s1": 3.0, "t0": 0.0, "t1": 3.0}],
                "legendas": {"palavras": [[0.2, 0.6, "sal", 0], [1.0, 1.5, palavra, 0]]}}
    for escrita, dita in (("parrilha", "parrilla"), ("bota", "botar"), ("pouquinho", "poucozinho")):
        pp = {"C01": [[0.2, 0.6, "sal", 0.9], [1.0, 1.5, dita, 0.9]]}
        ouv = {"C01": {"trocas": [{"s": 1.0, "e": 1.5, "de": escrita + ",", "para": dita + ","}]}}
        assert LO.velhas(edl(escrita), ouv, pp) == [], escrita
        assert LO.velhas(edl(escrita, hoje=False), ouv, pp)      # o filme de antes segue a régua dele
    pp, ouv = {"C01": [[1.0, 1.5, "sanduíche", 0.9]]}, {"C01": {"trocas": [{"s": 1.0, "e": 1.5, "de": "sonduria", "para": "sanduíche"}]}}
    assert LO.velhas(edl("sonduria"), ouv, pp)                 # o erro de verdade continua acusado
