"""23/12: os três momentos em que o filme feito à mão ganhava do editor. O quadro 0 (rosto grande ou ação, título já pronto), a piada (a pergunta
na tela, o respiro e a resposta em letra gigante, um auge só) e o trecho sem fala borrado, que não fica. Material sintético."""
import copy

import numpy as np
import pytest
from b_sintetico import TRILHAS, analise, direcao

from test_onda3_trilha import trilhas  # noqa: F401

from conversa_util import app_conversa  # noqa: F401
from motor.etapas import resolvedor as R
from motor.etapas.montagem import efeitos as EF

PAR = {"par": "acougue_de_bairro"}
FALAS = [(2.0, "hoje eu trouxe o assado da casa para vocês"), (8.0, "e esse molho é o molho o quê?"), (13.0, "então segura sogra"), (19.0, "passa aqui na loja")]
F = {"de": None, "ate": None, "corrigir": None, "imagem": "falante"}
RESPOSTA = {"tipo": "texto_objeto", "texto": "SEGURA SOGRA", "sobre": "F01.3", "na_palavra": "segura sogra"}


def _serie(dur, borrado=()):
    t = [round(k * 0.5, 2) for k in range(int(dur * 2))]
    ruim = [any(a <= x < b for a, b in borrado) for x in t]
    return {"passo": 0.5, "t": t, "tremor": [30.0 if r else 1.0 for r in ruim], "pan_x": [800.0 if r else 5.0 for r in ruim], "pan_y": [0.0] * len(t),
            "nitidez": [0.1 if r else 0.9 for r in ruim], "nitidez_ref": 900.0}


def _clipe(aid, falas, rosto_h, *, dur=30.0, w=2160, h=3840, vazio_ate=0.0, cena=None):
    """Um clipe em pé com o rosto de altura `rosto_h` medido a cada 0,5 s (ninguém em cena até `vazio_ate`)."""
    a = analise(aid=aid, nome=f"20261118_10{aid[-1]}000.mov", falas=falas or [(0.0, "x")], dur=dur)
    if not falas:
        a["transcricao"]["segmentos"] = []
    a["midia"].update(w=w, h=h)
    ts = [k * 0.5 for k in range(int(dur * 2))]
    a["sinais"]["rostos"] = [{"t": t, "caixas": [[0.45, 0.42, rosto_h * h / w * 0.75, rosto_h]]} for t in ts if t >= vazio_ate]
    a["derivados"]["quadros_chave"] = [{"t": t, "chave": "k"} for t in ts]
    a["visao"]["momentos"] = [cena or {"t0": 20.0, "t1": 29.0, "tipo": "broll", "desc": "loja", "nota": 3}]
    return a


@pytest.fixture()
def resolver(dados):
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja

    def rodar(clipes, *, hoje=True, mov=None, piada=True, efeito=True, funcao="piada", humor=False, resposta=RESPOSTA, ultima="F01.4", ate=None, sem_convite=False, saida=None, **filme):
        cat, _ = catalogo.montar(clipes, {"texto": "reel"}, "p_t")
        d = copy.deepcopy(direcao())
        d.update(gancho={"texto_tela": ["ASSADO OU GRELHADO?", "A CASA RESOLVE"], "troca": {"risca": "NADA A VER", "para": "OUTRA"}}, duracao_alvo=14, vel_fala=1.0)
        d["blocos"] = [{"id": "B1", "funcao": "gancho", "intensidade": 4, "falas": [{"id": "F01.1", **F}], "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
                       {"id": "B2", "funcao": "climax", "intensidade": 5, "falas": [{"id": "F01.2", **F}, {"id": "F01.3", **F, "ate": ate}], "cobertura": [], "texto_tela": [],
                        "chips": [], "saida": "corte_batida", "efeitos": [copy.deepcopy(resposta)] if piada and efeito else []},
                       {"id": "B3", "funcao": "convite", "intensidade": 3, "falas": [{"id": ultima, **F}], "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"}]
        if sem_convite:
            d["blocos"].pop()
        d["blocos"][0]["saida"] = saida or "corte_batida"
        d["trilha"].update(drop_em=None, cala=[{"bloco": "B2", "palavra": "molho o quê"}] if piada else [])
        d["tipografia"] = dict(PAR)                      # o par existe desde 22/12: ele não diz que a direção é nova
        d.update(filme)
        for c in cat["clipes"]:
            for f in c["falas"]:
                if funcao and f["id"] == "F01.3":
                    f["funcao"] = funcao
            if humor:
                c["momentos"].append({"id": "M01.9", "t0": 12.5, "t1": 15.0, "tipo": "fala_evento", "nota": 4, "desc": "conta", "emocao": "AUGE: humor·energia 4·ri"})
        loja = Loja()
        return R.resolver(d, cat, clipes, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), movimentos=mov, cena_hoje=hoje)
    return rodar


def _altura(p, h):
    return h * p["enquadre"][0][1]


# ---------------------------------------------------------------- 1. o quadro 0
def test_plano_aberto_e_parado_vira_rosto_grande_no_quadro_zero(resolver):
    clipe = _clipe("a001", FALAS, 0.09)
    p = resolver([clipe])["planos"][0]
    antes = resolver([clipe], hoje=False)["planos"][0]
    assert _altura(antes, 0.09) < 0.11                                              # a direção guardada de filme antigo sai como era
    assert _altura(p, 0.09) >= 0.17 and p["fonte"] == "C01"
    # o rosto fica no terço de cima (a janela mostra o rosto acima do meio) e o recorte não passa do pixel da fonte 4K
    _, z, _, cy = p["enquadre"][0]
    assert 0.25 < (0.42 + 0.045 - (cy - 0.5 / z)) * z < 0.42 and z <= 2.3
    edl = resolver([clipe])
    assert edl["origem"]["abertura"]["como"] == "aproximou" and edl["origem"]["abertura"]["rosto"] == pytest.approx(0.09, abs=0.01)


def test_quem_ja_abre_com_rosto_grande_nao_muda(resolver):
    clipe = _clipe("a001", FALAS, 0.24)
    com, sem = resolver([clipe]), resolver([clipe], hoje=False)
    assert com["planos"][0]["enquadre"] == sem["planos"][0]["enquadre"] and com["origem"]["abertura"]["como"] == "ficou"


def test_sem_pixel_para_aproximar_entra_a_acao_do_material_sem_repetir_plano(resolver):
    fala = _clipe("a001", FALAS, 0.09, w=1080, h=1920)
    entra = _clipe("a002", None, 0.12, dur=8.0, w=1080, h=1920, vazio_ate=3.0)      # alguém aparece em cena aos 3 s, sem fala
    edl = resolver([fala, entra])
    p, q = edl["planos"][:2]
    assert p["fonte"] == "C02" and p["t0"] == 0.0 and 1.0 <= p["t1"] <= 1.7
    assert p["s0"] < 3.0 < p["s0"] + p["t1"], "a entrada em cena acontece dentro do plano de abertura"
    assert q["fonte"] == "C01" and q["s0"] - q["t0"] == pytest.approx(edl["voz"][0]["s0"] - edl["voz"][0]["t0"], abs=0.02)      # boca na voz
    assert edl["origem"]["abertura"]["como"] == "trocou"
    # o trecho em que alguém fala não serve (a boca não casaria com a voz do filme): sem outro, fica avisado
    fala2 = _clipe("a002", [(2.4, "um dois três quatro cinco seis sete oito nove dez onze doze")], 0.12, dur=8.0, w=1080, h=1920, vazio_ate=3.0)
    edl = resolver([fala, fala2])
    assert edl["planos"][0]["fonte"] == "C01" and any("abertura em plano aberto" in a for a in edl["origem"]["avisos"])


def test_o_produto_de_perto_sem_rosto_ja_prende_e_a_cena_vazia_nao(resolver):
    entra = _clipe("a002", None, 0.3, dur=8.0)
    for tipo, fonte in (("produto", "C01"), ("ambiente", "C02")):
        fala = _clipe("a001", FALAS, 0.12, vazio_ate=6.0, cena={"t0": 0.0, "t1": 6.0, "tipo": tipo, "desc": "peça na bancada", "nota": 3})
        assert resolver([fala, entra])["planos"][0]["fonte"] == fonte, tipo


def _medida(ruim_ate, *, nitidez=100.0, luz=50.0):
    """A câmera ainda acertava foco e luz até `ruim_ate` no clipe da fala; o resto (e os outros clipes) é bom."""
    return {"_rosto": lambda aid: [(k * 0.5, *((nitidez, luz) if aid == "a001" and k * 0.5 < ruim_ate else (500.0, 95.0))) for k in range(40)]}


def test_capa_mole_ganha_um_trecho_calado_e_nitido_por_cima_e_a_voz_nao_perde_nada(resolver):
    fala, calado = _clipe("a001", FALAS, 0.12), _clipe("a002", None, 0.24, dur=8.0)
    edl = resolver([fala, calado], mov=_medida(3.0))
    p, q = edl["planos"][:2]
    assert (p["fonte"], q["fonte"]) == ("C02", "C01") and p["t1"] == q["t0"] and q["s0"] == pytest.approx(3.0)      # volta no primeiro quadro bom
    v = edl["voz"][0]
    assert v["s0"] < 2.0 and q["s0"] - q["t0"] == pytest.approx(v["s0"] - v["t0"], abs=0.02)                        # a sílaba e a boca no lugar
    assert _altura(q, 0.12) >= 0.17 and "C02" in edl["origem"]["abertura"]["capa"]
    assert resolver([fala, calado], mov=_medida(3.0), hoje=False)["planos"][0]["fonte"] == "C01"                    # filme de antes sai como era
    assert resolver([fala, calado], mov=_medida(0.0))["planos"][0]["fonte"] == "C01"                                # capa boa: nada muda
    moles = {"_rosto": lambda aid: [(k * 0.5, *((100.0, 50.0) if k < (6 if aid == "a001" else 14) else (500.0, 95.0))) for k in range(40)]}
    assert resolver([fala, calado], mov=moles)["planos"][0]["fonte"] == "C01"                                       # o trecho calado também é mole: não serve


@pytest.mark.parametrize("medida", [{"nitidez": 100.0, "luz": 95.0}, {"nitidez": 500.0, "luz": 50.0}])
def test_capa_mole_sem_trecho_calado_parte_o_plano_e_nao_amplia_o_borrado(resolver, medida):
    edl = resolver([_clipe("a001", FALAS, 0.09)], mov=_medida(3.0, **medida))
    p, q = edl["planos"][:2]
    assert (p["fonte"], q["fonte"]) == ("C01", "C01") and q["s0"] == pytest.approx(3.0) and q["s0"] - q["t0"] == pytest.approx(p["s0"], abs=0.02)
    assert _altura(p, 0.09) < 0.12 and _altura(q, 0.09) >= 0.17                     # aberto enquanto está mole; aproxima no quadro bom
    assert edl["origem"]["abertura"]["escuro"] == p["id"]                           # a luz dele é decidida só por ele (luz_rosto)


def test_titulo_pronto_no_quadro_zero_em_linhas_curtas(resolver):
    g = next(m for m in resolver([_clipe("a001", FALAS, 0.2)])["motion"] if m["id"] == "gancho")
    assert g["de"] == 0.0 and g["props"]["modo"] == "quadro0"
    assert g["props"]["linhas"] == ["ASSADO OU", "*GRELHADO?*", "A CASA", "RESOLVE"]
    assert "troca" not in g["props"]                                                # riscava uma palavra que não está no título: só fazia barulho
    antigo = next(m for m in resolver([_clipe("a001", FALAS, 0.2)], hoje=False)["motion"] if m["id"] == "gancho")
    assert antigo["props"]["linhas"] == ["ASSADO OU GRELHADO?", "A CASA RESOLVE"] and "maximo" not in antigo["props"]


@pytest.mark.parametrize("entra, sai", [
    (["CARNE DE PRIMEIRA NA MESA"], ["CARNE", "DE PRIMEIRA", "NA MESA"]),
    (["TUDO PRONTO"], ["TUDO PRONTO"]),
    (["VOCÊ NUNCA VIU *UM CHURRASCO* ASSIM"], ["VOCÊ NUNCA VIU", "*UM CHURRASCO*", "ASSIM"]),
])
def test_quebra_do_titulo_nao_deixa_preposicao_solta(entra, sai):
    out = R.linhas_do_titulo(entra)
    assert out == sai or (len(out) <= 4 and " ".join(out) == entra[0])
    assert all(x.strip("*").split()[-1].lower() not in ("de", "na", "um", "do", "com") for x in out) and all(x.count("*") % 2 == 0 for x in out)


# ---------------------------------------------------------------- 2. a piada
def test_a_piada_tem_pergunta_respiro_e_resposta(resolver):
    clipe = _clipe("a001", FALAS, 0.12)
    edl = resolver([clipe])
    e = next(x for x in edl["efeitos"] if x["texto"] == "SEGURA SOGRA")
    f = edl["origem"]["piada"]
    assert f == {"efeito": e["id"], "figura": "coracao", "sobre": "MOLHO"}
    q = next(m for m in edl["motion"] if m["id"] == "pergunta_B2")
    ditas = {str(w[2]).lower(): float(w[0]) for w in edl["legendas"]["palavras"]}
    assert q["modelo"] == "palavra_tela" and q["props"]["texto"] == "MOLHO|O QUÊ?" and q["ate"] == e["de"]          # fica até a resposta
    it = next(i for i in edl["origem"]["itens_pedido"] if i.get("ref") == e["id"])
    assert "letra gigante" in it["verificar"] and "SEGURA SOGRA" in it["verificar"]      # o olho confere o que a tela mostra
    assert e["de"] == pytest.approx(ditas["segura"] - 0.1, abs=0.03) and q["de"] < ditas["quê"]
    fim = max(float(w[1]) for w in edl["legendas"]["palavras"] if str(w[2]).lower() == "sogra")
    assert e["ate"] - fim >= 1.1, "tempo de ler e rir"
    assert min(float(v["t0"]) for v in edl["voz"] if v["bloco"] == "B3") >= e["ate"] - 0.02
    # a imagem do riso é a continuação do mesmo take, e a câmera fecha na resposta com o rosto no alto
    p = next(x for x in edl["planos"] if x["id"] == e["plano"])
    assert p["fonte"] == "C01" and p["t1"] >= e["ate"] - 1e-3
    assert p["enquadre"][-1][1] > p["enquadre"][0][1] and p["enquadre"][-1][3] > 0.42
    assert any(x["som"] in ("drop", "impacto") and e["de"] < x["t"] < e["ate"] for x in edl["sfx"])


def test_a_piada_de_filme_antigo_sai_como_saia(resolver):
    edl = resolver([_clipe("a001", FALAS, 0.12)], hoje=False)
    assert "piada" not in edl["origem"] and not R.cena_de_hoje(edl) and not [m for m in edl["motion"] if m["id"].startswith("pergunta_")]
    assert edl["efeitos"][0]["destino"] == [0.5, 0.22] and "tamanho" not in edl["efeitos"][0]


def test_um_auge_so_e_ninguem_conta_a_piada_antes(resolver):
    lista = {"tipo": "lista_mao", "na_palavra": "assado", "itens": [{"texto": "Assado", "na_palavra": "assado"}, {"texto": "Molho", "na_palavra": "casa"},
                                                                    {"texto": "Segura sogra", "na_palavra": "vocês"}]}
    r = resolver([_clipe("a001", FALAS, 0.12)])
    # a lista pronta no EDL perde só o item que entrega a resposta; com menos de dois itens, sai
    res = object.__new__(R.Resolvedor)
    res.avisos = []
    m = {"id": "l", "modelo": "lista_mao", "de": 1.0, "ate": 3.0, "props": {"itens": [{"texto": x["texto"], "i": 1.0} for x in lista["itens"]]}}
    r["motion"].append(m)
    res._lista_nao_conta_a_piada(r)
    assert [i["texto"] for i in m["props"]["itens"]] == ["Assado", "Molho"] and "SEGURA SOGRA" in res.avisos[0]
    m["props"]["itens"] = [{"texto": "Molho"}, {"texto": "Segura sogra"}]
    res._lista_nao_conta_a_piada(r)
    assert m not in r["motion"]
    # os outros auges da direção descem
    res = object.__new__(R.Resolvedor)
    d = {"tipografia": PAR, "trilha": {"cala": [{"bloco": "B2", "palavra": "sogra"}]},
         "blocos": [{"id": "B1", "falas": [], "elementos": [{"tipo": "icone_linha", "o_que": "fogo", "auge": True}, {"tipo": "mascara_coracao"}]},
                    {"id": "B2", "intensidade": 5, "falas": [{"id": "F01.3"}], "efeitos": [dict(RESPOSTA)]}]}
    res.d, res.cena_hoje, res.ling, res.m, res.avisos = d, True, None, {}, []
    res.fala = {"F01.3": ({}, {"funcao": "piada"})}
    res._imagem_do_riso = lambda resolvidas: (2.0, 0.0)
    res._marcar_piada({("B2", 0): {"palavras": [[11.0, 11.3, "então", 0.9], [11.34, 11.6, "segura", 0.9], [11.7, 12.0, "sogra", 0.9]]}})
    assert res._piada["texto"] == "SEGURA SOGRA" and [x.get("auge") for x in res.d["blocos"][0]["elementos"]] == [None, None]
    assert res.d["blocos"][0]["elementos"][1]["tipo"] == "coracao" and d["blocos"][0]["elementos"][0]["auge"] is True      # a direção de quem chamou não muda


def test_direcao_que_esqueceu_o_efeito_ganha_a_resposta_da_leitura(resolver):
    clipe = _clipe("a001", FALAS, 0.12)
    edl = resolver([clipe], efeito=False, funcao="piada")                           # calou a música na piada e não pôs a resposta na tela
    assert [e["texto"] for e in edl["efeitos"]] == ["SEGURA SOGRA"] and edl["origem"]["piada"]["efeito"] == edl["efeitos"][0]["id"]
    assert not resolver([clipe], efeito=False, funcao=None).get("efeitos")                       # sem a leitura dizer que é piada, silêncio é só silêncio
    sem = resolver([clipe], piada=False, funcao="piada")                            # a leitura diz piada, a direção não marcou nada: não inventa
    assert "piada" not in sem["origem"]
    r = object.__new__(R.Resolvedor)
    ws = [[1.0, 1.2, "olha", .9], [1.2, 1.4, "só.", .9], [2.0, 2.2, "então", .9], [2.2, 2.4, "segura", .9], [2.4, 2.8, "sogra!", .9]]
    assert r._ultima_frase(ws) == "segura sogra"
    assert r._ultima_frase([[k, k + .2, w, .9] for k, w in enumerate("uma frase comprida demais para letra gigante".split())]) in ("", "gigante")


def _outra(texto):
    """A mesma conversa com outra resposta: [falas], efeito."""
    return [*FALAS[:2], (13.0, texto), FALAS[3]], {**RESPOSTA, "texto": texto.upper(), "na_palavra": texto}


@pytest.mark.parametrize("texto", ["nosso fundador faleceu", "dezenove reais", "deu positivo"])
def test_silencio_da_musica_sozinho_nao_e_piada(resolver, texto):
    falas, resp = _outra(texto)
    com, sem = (resolver([_clipe("a001", falas, 0.12)], funcao=None, resposta=resp, hoje=h) for h in (True, False))
    assert com["efeitos"] and "piada" not in com["origem"] and not [m for m in com["motion"] if m["id"].startswith("pergunta_")]
    # nenhum riso a mais; o filme de hoje só pode ficar menor (a espera da batida não deixa mais buraco entre duas falas)
    assert sem["duracao"] - 1.2 < com["duracao"] <= sem["duracao"] and [x["texto"] for x in com["efeitos"]] == [x["texto"] for x in sem["efeitos"]]


def test_momento_lido_como_humor_com_a_musica_calada_e_piada(resolver):
    clipe = _clipe("a001", FALAS, 0.12)
    assert resolver([clipe], funcao=None, humor=True)["origem"]["piada"]["sobre"] == "MOLHO"
    assert "piada" not in resolver([clipe], funcao=None, humor=True, trilha={**direcao()["trilha"], "cala": []})["origem"]


def test_linguagem_seria_nao_tem_piada(resolver):
    edl = resolver([_clipe("a001", FALAS, 0.12)], linguagem="comunicado_claro")
    assert edl["efeitos"] and "piada" not in edl["origem"] and not [m for m in edl["motion"] if m["id"].startswith("pergunta_")]


@pytest.mark.parametrize("pergunta, cartao, sobre", [
    ("e esse molho é o molho o quê?", "MOLHO|O QUÊ?", "MOLHO"), ("e o tempero é o quê?", "TEMPERO|É O QUÊ?", "TEMPERO"),
    ("a loja fica onde?", "LOJA FICA|ONDE?", "LOJA FICA"), ("e aí qual é o segredo?", "QUAL É O SEGREDO?", None),
    ("me conta onde fica a loja?", "CONTA|ONDE FICA A LOJA?", None)])
def test_a_resposta_so_completa_a_pergunta_que_acaba_no_interrogativo(resolver, pergunta, cartao, sobre):
    clipe = _clipe("a001", [FALAS[0], (8.0, pergunta), *FALAS[2:]], 0.12)
    edl = resolver([clipe], trilha={**direcao()["trilha"], "drop_em": None, "cala": [{"bloco": "B2"}]})
    q = next(m for m in edl["motion"] if m["id"] == "pergunta_B2")
    assert (q["props"]["texto"], edl["origem"]["piada"]["sobre"]) == (cartao, sobre)


def _mudo(edl, clipe):
    """Segundos em que um plano do clipe C01 mostra alguém falando sem essa voz no filme."""
    boca = 0.0
    for p in (x for x in edl["planos"][:-1] if x["fonte"] == "C01"):
        for w in (w for sg in clipe["transcricao"]["segmentos"] for w in sg["palavras"]):
            a, b = max(p["s0"], w[0]), min(p["s0"] + p["t1"] - p["t0"], w[1])
            t = p["t0"] + (a + b) / 2 - p["s0"]
            if b - a > 0.02 and not any(v["t0"] - 0.05 <= t <= v["t1"] + 0.05 and abs((v["s0"] - v["t0"]) - (p["s0"] - p["t0"])) < 0.05 for v in edl["voz"]):
                boca += b - a
    return round(boca, 2)


def _resposta(edl):
    e = next(x for x in edl["efeitos"] if x["id"] == edl["origem"]["piada"]["efeito"])
    fim = max(float(w[1]) for w in edl["legendas"]["palavras"] if e["de"] < float(w[0]) < e["ate"])
    return e, round(e["ate"] - fim, 2), next(p for p in edl["planos"] if p["id"] == e["plano"])


def test_quem_continua_falando_nao_aparece_mudo_no_riso(resolver, monkeypatch):
    """A voz da resposta acaba em ~13,9 s e a pessoa volta a falar em 14,2: o take seguinte entra mudo e a letra segue por cima."""
    clipe = _clipe("a001", [*FALAS[:3], (14.2, "e tem mais coisa boa aqui"), FALAS[3]], 0.12)
    monkeypatch.setattr(R.Resolvedor, "_reacao", lambda *a: None)
    edl = resolver([clipe], ate="segura sogra")
    e, riso, p = _resposta(edl)
    assert _mudo(edl, clipe) == 0.0 and riso >= 1.0
    assert p["t1"] < e["ate"] - 0.3 and any("por cima do plano seguinte" in a for a in edl["origem"]["avisos"])
    v = next(v for v in edl["voz"] if v["bloco"] == "B3")
    q = next(x for x in edl["planos"] if abs(x["t0"] - p["t1"]) < 0.02)
    assert q["s0"] - q["t0"] == pytest.approx(v["s0"] - v["t0"], abs=0.02) and e["ate"] <= v["t0"] + 0.02      # boca na voz, letra fora dela
    # a mesma continuação dita por quem está atrás da câmera: o take fica, como no filme feito à mão
    clipe["transcricao"]["ouvido"] = {"fora": [[14.1, 16.5]]}
    edl = resolver([clipe], ate="segura sogra")
    e, riso, p = _resposta(edl)
    assert riso >= 1.1 and p["t1"] >= e["ate"] - 0.02


def test_a_gravacao_que_acaba_na_resposta_nao_congela(resolver, monkeypatch):
    monkeypatch.setattr(R.Resolvedor, "_reacao", lambda *a: None)
    a = _clipe("a001", FALAS[:3], 0.12, dur=14.2, cena={"t0": 1.0, "t1": 1.9, "tipo": "broll", "desc": "loja", "nota": 3})

    def passa(edl):
        return max(p["s0"] + (p["t1"] - p["t0"]) - 14.2 for p in edl["planos"] if p["fonte"] == "C01")

    def tomada(antes):
        return _clipe("a002", [(antes, "passa aqui na loja")], 0.12, dur=12.0, cena={"t0": 9.0, "t1": 11.0, "tipo": "broll", "desc": "loja", "nota": 3})
    edl = resolver([a, tomada(6.0)], ultima="F02.1")                          # o take seguinte tem silêncio antes da voz: entra por baixo da letra
    assert passa(edl) <= 0.05 and _resposta(edl)[1] >= 1.0
    # sem silêncio em lugar nenhum não se inventa: a piada não alonga nada, e fica avisado
    edl, antes = (resolver([a, tomada(0.1)], ultima="F02.1", hoje=h) for h in (True, False))
    assert passa(edl) <= passa(antes) + 0.01 and any("só tem" in x for x in edl["origem"]["avisos"])


def test_sem_silencio_depois_da_resposta_entra_a_reacao_do_material(resolver):
    """O caso do filme real: a voz seguinte cola na resposta e quem vem depois também fala antes. O riso vai para um rosto calado num momento
    lido como humor, nunca para uma cena qualquer."""
    fala = _clipe("a001", [*FALAS[:3], (13.95, "segura sogra que tem mais"), (18.6, "ei"), FALAS[3]], 0.12, dur=21.0)
    fala["sinais"]["rostos"] = [r for r in fala["sinais"]["rostos"] if r["t"] < 16]
    for emocao, entra in (("AUGE: humor·energia 3·sorri", True), ("orgulho·energia 3·posa", False)):
        ri = _clipe("a002", None, 0.2, dur=5.0, cena={"t0": 0.5, "t1": 4.5, "tipo": "impacto", "desc": "colega", "nota": 4, "emocao": emocao})
        edl = resolver([fala, ri], ate="segura sogra")
        e, riso, p = _resposta(edl)
        q = next(x for x in edl["planos"] if abs(x["t0"] - p["t1"]) < 0.02)
        assert (q["fonte"] == "C02") == entra and ("por cima" not in str(edl["origem"]["avisos"]) or not entra)
        if entra:
            assert riso >= 1.0 and q["t1"] - q["t0"] >= 0.6 and q["t1"] >= e["ate"] - 0.02 and _mudo(edl, fala) == 0.0
            v = next(v for v in edl["voz"] if v["bloco"] == "B3")
            w = next(x for x in edl["planos"] if x["t0"] <= v["t0"] + 0.01 < x["t1"])
            assert w["s0"] - w["t0"] == pytest.approx(v["s0"] - v["t0"], abs=0.02)


def _so_sorri(desc="colega", emocao="AUGE: humor·energia 3·sorri", **cena):
    fala = _clipe("a001", [*FALAS[:3], (13.95, "segura sogra que tem mais"), (18.6, "ei"), FALAS[3]], 0.12, dur=21.0)
    fala["sinais"]["rostos"] = [r for r in fala["sinais"]["rostos"] if r["t"] < 16]
    return fala, _clipe("a002", None, 0.2, dur=5.0, cena={"t0": 0.5, "t1": 4.5, "tipo": "impacto", "desc": desc, "nota": 4, "emocao": emocao, **cena})


def test_medida_do_rosto_que_quebra_nao_para_o_filme(resolver):
    """23/12, no ar: a biblioteca de imagem do servidor não tinha uma função e a direção já paga parava no meio."""
    def quebra(aid):
        raise AttributeError("module 'cv2' has no attribute 'CascadeClassifier'")
    assert resolver([*_so_sorri()], mov={"_rosto": quebra})["planos"] == resolver([*_so_sorri()], mov={})["planos"]


def test_a_reacao_de_outra_pessoa_e_rosto_inteiro_de_olhos_abertos_e_sem_mostrar_a_marca(resolver):
    """23/12 (açougue, 52,3 s): o auge da piada cortava para o colega de olhos fechados, abrindo o jaleco para mostrar a camisa da loja."""
    olhos = lambda aberto: {"_rosto": lambda aid: [(k * 0.5, 500.0, 95.0, aberto or aid != "a002") for k in range(40)]}      # noqa: E731

    def reage(ri, **k):
        return any("o riso da piada segue" in a and "sobre C02" in a for a in resolver([_so_sorri()[0], ri], ate="segura sogra", **k)["origem"]["avisos"])
    assert reage(_so_sorri()[1]) and reage(_so_sorri()[1], mov=olhos(True))
    assert not reage(_so_sorri()[1], mov=olhos(False))
    assert not reage(_so_sorri("colega abre o casaco e revela a camisa com logo da loja")[1])
    assert not reage(_so_sorri(emocao="AUGE: humor·energia 3·olha")[1])               # humor na cena, mas ninguém diz que ela ri
    canto = _so_sorri()[1]
    for r in canto["sinais"]["rostos"]:
        r["caixas"][0][0] = 0.8                                                      # meio rosto fora do quadro
    assert not reage(canto)


@pytest.mark.parametrize("desc, segue", [("quem filma repete o nome e ele ri", True), ("conta a história e ri", False)])
def test_o_riso_fica_em_quem_contou_quando_a_voz_seguinte_e_de_quem_filma(resolver, desc, segue):
    fala, ri = _so_sorri()
    fala["visao"]["momentos"] = [{"t0": 12.0, "t1": 18.0, "tipo": "impacto", "desc": desc, "nota": 5, "emocao": "AUGE: humor·energia 4·sorriso aberto"}]
    edl = resolver([fala, ri], ate="segura sogra")
    e, riso, p = _resposta(edl)
    assert p["fonte"] == "C01" and riso >= 1.0 and (p["t1"] >= e["ate"] - 0.4) == segue
    if segue:                                                                       # e só enquanto o rosto está inteiro no quadro
        for r in fala["sinais"]["rostos"]:
            if r["t"] >= 14.0:
                r["caixas"][0][0] = 0.95
        assert _resposta(resolver([fala, ri], ate="segura sogra"))[2]["t1"] < e["ate"] - 0.3


def test_a_aproximacao_acompanha_o_rosto_que_anda_e_abre_quando_ele_nao_cabe():
    """23/12 (açougue, 40,4 a 41,9 s): zoom parado de 1,18 e a pessoa andando para a esquerda; meio rosto ficou fora por 1,5 s."""
    def plano(anda, kf=((0, 1.0, 0.6, 0.4), (0.1, 1.15, 0.6, 0.4), (1, 1.2, 0.6, 0.4)), w=0.16, x=0.55):
        r = _r({}, [])
        r.formato = {"w": 1080, "h": 1920}
        r.an["a1"]["sinais"]["rostos"] = [{"t": k * 0.5, "caixas": [[max(0.02, x - anda * k * 0.5), 0.3, w, 0.14]]} for k in range(20)]
        p = {"id": "P1", "fonte": "C01", "t0": 0.0, "t1": 3.0, "s0": 0.0, "vel": 1.0, "enquadre": [list(k) for k in kf]}
        antes = r._rosto_cortado("C01", 0.0, 3.0, p["enquadre"])
        r._rosto_inteiro({"planos": [p]})
        return antes, r._rosto_cortado("C01", 0.0, 3.0, p["enquadre"]), p["enquadre"], r.avisos
    antes, depois, kf, av = plano(0.14)
    assert antes > 0.03 and depois <= 0.005 and max(k[1] for k in kf) == 1.2 and "acompanha" in av[0]
    antes, depois, kf, av = plano(0.0, w=0.5, x=0.25)
    assert antes > depois and max(k[1] for k in kf) == 1.0 and "aberto" in av[0]
    assert plano(0.0)[2] == [[0, 1.0, 0.6, 0.4], [0.1, 1.15, 0.6, 0.4], [1, 1.2, 0.6, 0.4]]      # ninguém cortado: nada muda


def test_a_capa_foge_da_piscada(resolver):
    """23/12 (açougue): o trecho calado da capa abria nos quadros em que a pessoa piscava."""
    fala, calado = _clipe("a001", FALAS, 0.12), _clipe("a002", None, 0.24, dur=8.0)

    def capa(fechados):
        base = _medida(3.0)["_rosto"]
        return resolver([fala, calado], mov={"_rosto": lambda aid: [(*m, not (aid == "a002" and fechados(m[0]))) for m in base(aid)]})["planos"][0]["s0"]
    assert capa(lambda t: False) == pytest.approx(0.0) and capa(lambda t: t < 2.0) == pytest.approx(2.0)      # há outro quadro: olhos abertos primeiro
    assert capa(lambda t: True) == pytest.approx(0.3)                                                        # não há: começa depois da piscada


def test_os_olhos_da_capa_sao_medidos_no_quadro_guardado(tmp_path):
    import cv2
    from motor.etapas import direcao as DIR
    q = np.full((640, 360, 3), 90, np.uint8)
    cv2.imwrite(str(tmp_path / "q.jpg"), q)
    arm = type("A", (), {"caminho": lambda s, c: tmp_path / c, "caminho_local": lambda s, c: tmp_path / c, "provedor": None})()
    an = {"a": {"sinais": {"rostos": [{"t": 1.0, "caixas": [[0.3, 0.3, w, 0.2]]}]}, "derivados": {"quadros_chave": [{"t": 1.0, "chave": "q.jpg"}]}} for w in (0.3,)}
    [m] = DIR._rosto_medido(arm, an)("a")
    assert m[0] == 1.0 and m[3] is False                                             # rosto grande sem olho nenhum achado
    an["a"]["sinais"]["rostos"][0]["caixas"][0][2] = 0.08
    assert DIR._rosto_medido(arm, an)("a")[0][3] is None                             # pequeno demais para saber


def test_o_clarao_do_auge_nao_lava_o_quadro_que_ja_e_claro():
    from motor.etapas.montagem import fx as FX
    e = {"tipo": "bloom", "t": 0.0, "dur": 0.5, "forca": 0.7}
    claro, escuro = (np.full((400, 300, 3), v, np.uint8) for v in (205, 60))
    sobe = lambda q, x: float(FX.aplicar(q.copy(), 0.25, [x], []).mean()) - float(q.mean())      # noqa: E731
    novo = {**e, "params": {"claro": 0.3}}
    assert sobe(claro, novo) < 0.5 * sobe(claro, e) and sobe(escuro, novo) == sobe(escuro, e)


def test_reacao_de_quem_vem_andando_comeca_com_o_rosto_perto(resolver):
    """23/12 (açougue): a reação abria com a pessoa ainda longe, o rosto atrás da letra gigante. Parada, segue no melhor quadro."""
    fala = _clipe("a001", [*FALAS[:3], (13.95, "segura sogra que tem mais"), (18.6, "ei"), FALAS[3]], 0.12, dur=21.0)
    fala["sinais"]["rostos"] = [r for r in fala["sinais"]["rostos"] if r["t"] < 16]

    def comeco(anda):
        ri = _clipe("a002", None, 0.2, dur=5.0, cena={"t0": 0.5, "t1": 4.5, "tipo": "impacto", "desc": "colega", "nota": 4, "emocao": "AUGE: humor·energia 3·sorri"})
        for r in ri["sinais"]["rostos"] if anda else ():
            r["caixas"][0][2:] = [v * (0.7 + 0.4 * r["t"]) for v in r["caixas"][0][2:]]
            r["caixas"][0][0] = 0.5 - r["caixas"][0][2] / 2                           # no meio do quadro
        edl = resolver([fala, ri], ate="segura sogra")
        q = next(x for x in edl["planos"] if abs(x["t0"] - _resposta(edl)[2]["t1"]) < 0.02 and x["fonte"] == "C02")
        return q["s0"], q["s0"] + q["t1"] - q["t0"]
    assert comeco(True)[0] > comeco(False)[0] + 0.2 and comeco(True)[1] <= 5.0


def test_resposta_dita_duas_vezes_vale_a_ultima(resolver):
    clipe = _clipe("a001", [*FALAS[:2], (12.0, "tem segura sogra sim então segura sogra"), FALAS[3]], 0.12)
    e, riso, _ = _resposta(resolver([clipe]))
    ultima = [w for w in resolver([clipe])["legendas"]["palavras"] if str(w[2]).lower() == "segura"][-1]
    assert e["de"] == pytest.approx(ultima[0] - 0.1, abs=0.03) and riso >= 1.0


def test_a_resposta_que_fecha_o_filme_nao_passa_por_cima_do_fecho(resolver):
    clipe = _clipe("a001", FALAS, 0.12)
    edl = resolver([clipe], sem_convite=True)
    e, riso, _ = _resposta(edl)
    fecho = next(m for m in edl["motion"] if m["id"] == "fecho")
    assert e["ate"] <= fecho["de"] + 0.02 and riso >= 1.0
    clipe = _clipe("a001", [*FALAS[:3], (14.0, "e tem mais coisa boa aqui"), FALAS[3]], 0.12)
    edl = resolver([clipe], sem_convite=True, ate="segura sogra")       # e a pessoa continua: nada de riso prometido sem imagem
    assert any("só tem" in x for x in edl["origem"]["avisos"]) and _resposta(edl)[0]["ate"] <= next(m for m in edl["motion"] if m["id"] == "fecho")["de"] + 0.02


def test_so_a_direcao_nova_e_a_que_veio_dela_ganham_a_cena_de_hoje(monkeypatch):
    from motor.etapas import direcao as DIR
    from motor.memoria.loja import Loja
    visto = []
    monkeypatch.setattr(DIR, "resolver", lambda *a, **k: visto.append(k["cena_hoje"]) or {"origem": {}})
    kw = dict(catalogo={"projeto": "p", "clipes": []}, analises={}, loja=Loja(), pedido={}, trilhas=[])
    d = {**direcao(), "tipografia": dict(PAR)}
    for extra in ({"nova": True}, {"nova": True, "cena_hoje": False}, {}, {"cena_hoje": True}):
        DIR._resolver_uma(copy.deepcopy(d), **kw, **extra)
    assert visto == [True, False, False, True]
    assert R.cena_de_hoje({"origem": {"cena_hoje": True}}) and not R.cena_de_hoje({"tipografia": PAR, "origem": {}}) and not R.cena_de_hoje(None)


def test_troca_de_musica_e_ajuste_seguem_a_versao_de_onde_vieram(app_conversa, trilhas, monkeypatch):      # noqa: F811
    """No caminho inteiro (fila e etapa): a direção guardada das duas versões é a mesma e tem par tipográfico; quem decide é o EDL dela."""
    from test_onda3_trilha import _arm, _projeto_entregue

    from conversa_util import con
    from motor import banco, worker
    with app_conversa() as c:
        for marca in (False, True):
            pid = _projeto_entregue(c, {**direcao(), "tipografia": dict(PAR)})
            arm = _arm()
            v1 = arm.ler_json(f"saidas/{pid}/v1/edl.json")
            v1["origem"].pop("cena_hoje", None)
            if marca:
                v1["origem"]["cena_hoje"] = True
            arm.gravar_json(f"saidas/{pid}/v1/edl.json", v1)
            for k, entrada in enumerate(({"trocar_trilha": {"de": "v1", "trilha": "feira"}},
                                         {"reprovacao": "tira o texto da tela", "versao_anterior": "v1"}), 2):
                visto = []
                real = R.Resolvedor.__init__
                monkeypatch.setattr(R.Resolvedor, "__init__", lambda s, *a, _r=real, **kw: visto.append(kw.get("cena_hoje")) or _r(s, *a, **kw))
                q = con()
                try:
                    banco.enfileirar(q, "direcao", pid, entrada=entrada, prioridade=1)
                finally:
                    q.close()
                worker.main(["--ate-ocioso", "--etapas", "direcao"])
                monkeypatch.setattr(R.Resolvedor, "__init__", real)
                assert visto and set(visto) == {marca}, (marca, entrada, visto)


# ---------------------------------------------------------------- 6. o trecho morto
PARADO = [[0, 1.0, 0.5, 0.45], [1, 1.0, 0.5, 0.45]]


def _planos():
    return [{"_clipe": "C01", "fonte": "C01", "t0": 0.0, "t1": 2.0, "s0": 1.0, "vel": 1.0, "bloco": "B1", "_cob": True, "enquadre": PARADO},
            {"_clipe": "C01", "fonte": "C01", "t0": 2.0, "t1": 2.4, "s0": 7.0, "vel": 1.0, "bloco": "B1", "enquadre": PARADO},
            {"_clipe": "C02", "fonte": "C02", "t0": 2.4, "t1": 5.0, "s0": 6.0, "vel": 1.0, "bloco": "B2", "enquadre": PARADO},
            {"_clipe": "C02", "fonte": "C02", "t0": 5.0, "t1": 7.0, "s0": 9.0, "vel": 1.0, "bloco": "B2", "enquadre": PARADO}]


def _r(mov, ditas, falas={}):
    r = object.__new__(R.Resolvedor)
    r.avisos, r.mov = [], mov
    r.clipe = {c: {"id": c, "arquivo": f"a{i}"} for i, c in enumerate(("C01", "C02"), 1)}
    r.an = {a: {"midia": {"duracao": 30.0, "w": 1080, "h": 1920}, "derivados": {}, "sinais": {}} for a in ("a1", "a2")}
    r._palavras_filme = lambda L: ditas
    r.pal = lambda cid: falas.get(cid, [])
    return r


DITAS = [[0.2, 1.8, "um", "B1"], [2.5, 4.9, "dois", "B2"], [5.1, 6.9, "tres", "B2"]]


def test_sobra_sem_fala_e_borrada_sai_e_o_plano_seguinte_entra_mais_cedo():
    pl = _planos()
    r = _r({"a1": _serie(30, [(6.5, 8.0)]), "a2": _serie(30)}, DITAS)
    r._sem_trecho_morto(pl, None)
    assert [(p["fonte"], p["t0"], p["t1"]) for p in pl] == [("C01", 0.0, 2.0), ("C02", 2.0, 5.0), ("C02", 5.0, 7.0)]
    assert pl[1]["s0"] == pytest.approx(5.6), "a boca continua na voz: a fonte recua o mesmo tanto"
    assert any("trecho morto" in a and "borrado" in a for a in r.avisos)
    # quem segue também é borrado antes da fala: o plano de antes segura
    pl = _planos()
    _r({"a1": _serie(30, [(6.5, 8.0)]), "a2": _serie(30, [(5.0, 6.0)])}, DITAS)._sem_trecho_morto(pl, None)
    assert [(p["fonte"], p["t1"]) for p in pl][:2] == [("C01", 2.4), ("C02", 5.0)]


def test_cauda_borrada_depois_da_ultima_palavra_tambem_sai():
    pl = _planos()[1:]
    pl[0].update(t0=0.0, t1=2.4, s0=5.0)
    _r({"a1": _serie(30, [(6.5, 8.0)]), "a2": _serie(30)}, DITAS[:1] + DITAS[1:])._sem_trecho_morto(pl, None)
    assert pl[0]["t1"] == pytest.approx(1.88) and pl[1]["t0"] == pytest.approx(1.88) and pl[1]["s0"] == pytest.approx(6.0 - 0.52)


def test_a_imagem_que_cobre_a_fala_nao_comeca_na_camera_virando():
    pl = [dict(_planos()[0], s0=6.6), _planos()[2]]
    r = _r({"a1": _serie(30, [(6.5, 7.0)])}, DITAS)
    r._cobertura_sem_chicote(pl)
    assert pl[0]["s0"] == pytest.approx(7.0) and pl[1]["s0"] == 6.0                  # a fala não anda
    pl[0]["s0"] = 6.6
    r.an["a1"]["midia"]["duracao"] = 8.7                                            # a gravação acaba antes: fica como estava
    r._cobertura_sem_chicote(pl)
    assert pl[0]["s0"] == 6.6
    for dita, s0 in ((8.8, 6.6), (9.4, 7.0)):                                       # andar traria a boca dizendo o que o filme não toca
        pl[0]["s0"] = 6.6
        _r({"a1": _serie(30, [(6.5, 7.0)])}, DITAS, {"C01": [[dita, dita + 0.4, "outra", 0.9]]})._cobertura_sem_chicote(pl)
        assert pl[0]["s0"] == pytest.approx(s0), dita


def test_o_trecho_morto_nunca_e_coberto_por_boca_falando_sem_voz():
    mov = {"a1": _serie(30, [(6.5, 8.0)]), "a2": _serie(30)}
    fontes = lambda falas: (lambda pl: (_r(mov, DITAS, falas)._sem_trecho_morto(pl, None), [(p["fonte"], p["t1"]) for p in pl])[1])(_planos())      # noqa: E731
    frase = [5.5, 5.95, "outra", 0.9]                         # quem entra diria, mudo, uma frase que o filme não toca: o de antes segura
    assert fontes({"C02": [frase]})[:2] == [("C01", 2.4), ("C02", 5.0)]
    assert len(fontes({"C02": [frase], "C01": [[3.1, 3.5, "mais", 0.9]]})) == 4      # nenhum dos dois está calado: fica como estava


def test_pedaco_de_fala_de_um_olhar_nao_troca_de_escala():
    pl = _planos()[2:]
    pl[0].update(t0=0.0, t1=4.6, enquadre=[[0, 1.08, 0.5, 0.4], [1, 1.08, 0.5, 0.4]])
    pl.insert(1, dict(pl[0], t0=4.6, t1=5.0, s0=8.4, enquadre=[[0, 1.0, 0.6, 0.4], [1, 1.0, 0.6, 0.4]]))
    pl[2]["enquadre"] = [[0, 1.14, 0.5, 0.4], [1, 1.0, 0.5, 0.4]]
    _r({}, [[0.1, 4.9, "um", "B2"], DITAS[2]])._sem_trecho_morto(pl, None)
    assert [p["enquadre"][0][1] for p in pl] == [1.08, 1.14, 1.14] and pl[1]["enquadre"][0][2] == 0.6      # o rosto dele fica no centro dele


def test_lasca_de_arredondamento_nao_vira_plano():
    pl = _planos()
    pl[1].update(t0=2.0, t1=2.0004)
    pl[2].update(t0=2.0004)
    _r({}, DITAS)._sem_trecho_morto(pl, None)
    assert [p["t0"] for p in pl] == [0.0, 2.0, 5.0]


def test_o_que_tem_fala_o_riso_e_o_apoio_nao_sao_trecho_morto():
    mov = {"a1": _serie(30, [(6.5, 8.0)]), "a2": _serie(30)}
    pl = _planos()
    _r(mov, [*DITAS, [2.05, 2.35, "opa", "B1"]])._sem_trecho_morto(pl, None)
    assert len(pl) == 4
    r = _r(mov, DITAS)
    pl = _planos()
    r._sem_trecho_morto(pl, {"riso": (2.0, 3.0, False)})
    assert len(pl) == 4
    pl = _planos()
    pl[1]["_cob"] = True
    _r(mov, DITAS)._sem_trecho_morto(pl, None)
    assert len(pl) == 4


# ---------------------------------------------------------------- o desenho
W, H = 540, 960
EDL = {"tipografia": {"titulo": "bowlby"}, "origem": {"paleta_destaque": ["#FFD23F", "#C01020"]},
       "legendas": {"palavras": [[10.1, 10.4, "segura", 0], [10.5, 10.9, "sogra", 0]]}}
E_ = {"id": "ef_B2_0", "tipo": "texto_objeto", "de": 10.0, "ate": 12.2, "texto": "SEGURA SOGRA", "sentido": "sai", "ancora": "ponto", "ponto": [0.5, 0.4]}


def _armada(rosto, figura="coracao"):
    cores = EF.cores_da_piada(EDL)
    c = EF.compor_piada("SEGURA SOGRA", "MOLHO", "bowlby", cores, W, H, [rosto] if rosto else [])
    return {"comp": c, "dur": 2.2, "figura": figura, "tempos": EF.tempos_da_piada(EDL, E_, ["SEGURA", "SOGRA"]),
            "figuras": EF.espalhar_figuras(c, figura, cores, "bowlby", W, H, [rosto] if rosto else [], 7)}


@pytest.mark.parametrize("rosto", [None, (180, 200, 330, 420), (150, 560, 330, 800)])
def test_resposta_gigante_na_zona_segura_e_fora_do_rosto(rosto):
    pi = _armada(rosto)
    x0, y0, x1, y1 = pi["comp"]["caixa"]
    assert x0 >= 30 and x1 <= W - 58 and y0 >= 285 / 2 - 1 and y1 <= H - 220 + 1
    if rosto:
        assert y0 >= rosto[3] or y1 <= rosto[1], (pi["comp"]["caixa"], rosto)
    ult = pi["comp"]["itens"][-1]
    assert ult["txt"] == "SOGRA" and ult["w"] >= 0.55 * W                           # antes: 7,5% da altura, no alto
    assert max(i["px"] for i in pi["comp"]["itens"]) >= 1.3 * 0.075 * H
    assert abs((y0 + y1) / 2 - H / 2) < (0.3 * H if rosto else 0.08 * H)
    assert len(pi["figuras"]) >= 6
    if rosto:
        assert not [f for f in pi["figuras"] if rosto[0] < f["x"] < rosto[2] and rosto[1] < f["y"] < rosto[3]]


@pytest.mark.parametrize("texto", ["SEGURA SOGRA", "FOGE SOBRINHO", "TOMA PADRINHO"])
def test_nenhuma_linha_da_resposta_corta_o_pe_da_outra_e_a_graca_e_a_maior(texto):
    """23/12 (açougue, 52,2 s): giradas para lados opostos, o contorno da linha de baixo passava sobre o pé da de cima, e a última saía menor."""
    c = EF.compor_piada(texto, "MOLHO", "bowlby", EF.cores_da_piada(EDL), 1080, 1920, [(360, 400, 660, 840)])
    for a, b in zip(c["itens"], c["itens"][1:]):
        for x in (-1, 1):
            x *= min(a["w"], b["w"]) / 2 - max(a["fora"], b["fora"])
            tan = lambda i: x * np.tan(np.radians(i["giro"]))      # noqa: E731, B023
            assert b["y"] - b["h"] / 2 + tan(b) >= a["y"] + a["h"] / 2 - a["fora"] + tan(a), (a["txt"], b["txt"])
            assert b["y"] - b["h"] / 2 - tan(b) >= a["y"] + a["h"] / 2 - a["fora"] - tan(a), (a["txt"], b["txt"])
    assert c["itens"][-1]["px"] >= max(i["px"] for i in c["itens"][1:])


def test_o_master_4k_sorteia_os_mesmos_lugares():
    cores, rosto = EF.cores_da_piada(EDL), (360, 400, 660, 840)
    a = [EF.espalhar_figuras(EF.compor_piada("SEGURA SOGRA", None, "bowlby", cores, 1080 * k, 1920 * k, [tuple(v * k for v in rosto)]), "coracao", cores,
                             "bowlby", 1080 * k, 1920 * k, [tuple(v * k for v in rosto)], 7) for k in (1, 2)]
    assert len(a[0]) == len(a[1]) >= 6 and all(abs(2 * x["x"] - y["x"]) < 2 and abs(2 * x["y"] - y["y"]) < 2 for x, y in zip(*a))


def test_cada_palavra_bate_na_hora_em_que_e_dita_e_fica_para_ler():
    pi = _armada((180, 200, 330, 420))
    assert pi["tempos"] == [pytest.approx(0.05, abs=0.02), pytest.approx(0.45, abs=0.02)]
    fundo = np.full((H, W, 3), 90, np.uint8)
    itens = pi["comp"]["itens"]

    def mudou(t, it):
        q = EF.desenhar_piada(fundo.copy(), pi, t, (270, 300))
        a, b = int(it["y"] - it["h"] / 2), int(it["y"] + it["h"] / 2)
        return float((np.abs(q[a:b].astype(int) - 90).sum(2) > 60).mean())
    assert mudou(0.0, itens[0]) > 0.05, "o começo da frase já está na tela, vindo da pergunta"
    assert mudou(0.35, itens[2]) < 0.1 < mudou(0.9, itens[2])
    parado = [mudou(t, itens[2]) for t in (0.9, 1.3, 1.7, 2.05)]
    assert min(parado) > 0.2
    assert np.array_equal(EF.desenhar_piada(fundo.copy(), pi, 1.3, (270, 300)), EF.desenhar_piada(fundo.copy(), pi, 1.3, (270, 300)))


def test_a_composicao_so_usa_o_desenho_novo_com_a_marca_da_piada(tmp_path):
    arq = tmp_path / "p.bin"
    arq.write_bytes(b"x")
    quadro = np.full((H, W, 3), 90, np.uint8)
    edl = {**copy.deepcopy(EDL), "planos": [{"id": "P1", "t0": 9.0, "t1": 12.2}], "efeitos": [dict(E_, rastrear=False)]}

    def rodar(edl):
        ef = EF.Efeitos(edl, {"P1": {"arquivo": str(arq)}}, W, H, 30.0, lambda a, s: iter([quadro.copy() for _ in range(5)]))
        return ef.aplicar_textos(quadro.copy(), 345), ef.relatorio()[0]
    antigo, rel = rodar(edl)
    assert np.array_equal(antigo, EF.desenhar_texto_objeto(quadro.copy(), edl["efeitos"][0], 45 / 30.0, (270.0, 384.0))) and "piada" not in rel
    edl["origem"]["piada"] = {"efeito": "ef_B2_0", "sobre": "MOLHO", "figura": "tracos"}
    novo, rel = rodar(edl)
    assert rel["feito"] and rel["piada"]["corpo_px"] >= 90 and not np.array_equal(antigo, novo)
    assert (novo != 90).any(2).mean() > 3 * (antigo != 90).any(2).mean()


def test_a_resposta_segue_por_cima_do_corte_e_foge_do_rosto_dos_dois_planos(tmp_path, monkeypatch):
    for n in ("a", "b"):
        (tmp_path / n).write_bytes(b"x")
    cor = {str(tmp_path / "a"): 90, str(tmp_path / "b"): 140}
    monkeypatch.setattr(EF, "rostos_do_quadro", lambda q: [(180, 200, 150, 160)] if q[0, 0, 0] == 90 else [(180, 330, 150, 160)])
    edl = {**copy.deepcopy(EDL), "planos": [{"id": "P1", "t0": 9.0, "t1": 11.0}, {"id": "P2", "t0": 11.0, "t1": 14.0}], "efeitos": [dict(E_, plano="P1", rastrear=False)]}
    res = {"P1": {"arquivo": str(tmp_path / "a")}, "P2": {"arquivo": str(tmp_path / "b")}}
    for marca in (False, True):
        edl["origem"]["piada"] = {"efeito": "ef_B2_0", "sobre": None, "figura": "tracos"} if marca else {}
        ef = EF.Efeitos(edl, res, W, H, 30.0, lambda a, s: iter([np.full((H, W, 3), cor[a], np.uint8) for _ in range(5)]))
        q = ef.aplicar_textos(np.full((H, W, 3), 140, np.uint8), 345)              # 11,5 s: o plano seguinte já está no ar
        assert (q != 140).any() == marca
    assert ef.relatorio()[0]["piada"]["caixa"][1] * H >= 490, "embaixo do queixo mais baixo dos dois planos"


def test_linhas_e_figuras():
    assert EF.linhas_da_piada("segura sogra") == ["SEGURA", "SOGRA"] and EF.linhas_da_piada("não") == ["NÃO"]
    assert EF.linhas_da_piada("deus me livre") == ["DEUS", "ME LIVRE"] and len(EF.linhas_da_piada("a sogra pagou tudo no cartão dela")) <= 3
    for f in ("coracao", "moeda", "tracos"):
        r = EF.figura_rgba(f, 60, (255, 210, 63), EF.BRANCO, EF._fonte_piada("bowlby", 100))
        assert r.shape[2] == 4 and r[..., 3].max() == 255 and r[0, 0, 3] == 0


# ---------------------------------------------------------------- o texto do diretor
def test_as_regras_do_dono_chegam_ao_diretor_dentro_do_teto():
    from motor.cerebro import orcamento
    from motor.etapas import direcao as DIR
    from motor.memoria.loja import Loja
    sistema, _, _ = DIR.montar_prompt(Loja(), "", {"texto": "reel"})
    assert "gancho nos 2 primeiros segundos" in sistema and "a cronologia do dia fica coerente" in sistema and "quadro 0" in sistema
    assert orcamento.estimar_tokens(sistema) <= DIR.TETO_SISTEMA


def test_o_diretor_so_le_sobre_piada_quando_o_material_tem_uma():
    from motor.etapas import direcao as DIR
    from motor.etapas import leitura_fala as LF
    from motor.memoria.loja import Loja
    cat = f"{LF.LEGENDA}\nF01.2 8.0-9.0 vozA e.4 «é o molho o quê?»\nF01.3 11.0-12.0 vozA e.4 «segura sogra» » ♥riso·4 · piada"
    _, _, com = DIR.montar_prompt(Loja(), cat, {"texto": "reel"})
    _, _, sem = DIR.montar_prompt(Loja(), cat.replace(" · piada", ""), {"texto": "reel"})
    assert com == sem + "\n" + DIR.PIADA_TXT or DIR.PIADA_TXT in com and DIR.PIADA_TXT not in sem


def test_transicao_do_bloco_toca_no_corte_e_nao_antes_dele(resolver):
    """23/12 (açougue): o bloco seguinte anda até a batida; a transição tocava 0,15 s antes e o plano que saía voltava à tela."""
    def longe(hoje):
        edl = resolver([_clipe("a001", FALAS, 0.2)], hoje=hoje, piada=False, saida="chicote")
        t = next(f["t"] for f in edl["fx"] if f.get("nome") == "chicote")
        return min(abs(p["t0"] - t) for p in edl["planos"])
    assert longe(True) < 0.002 < 0.03 < longe(False)


def test_legenda_nao_escreve_por_cima_da_resposta_gigante():
    """23/12 (açougue): a palavra solta antes da resposta («ou ENTÃO segura sogra») segurava a página inteira no ar, em cima dela."""
    from motor.etapas.montagem import overlay as OV
    pal = [[9.0, 9.4, "tem", 0, 0], [9.4, 9.9, "molho", 0, 0], [10.0, 10.1, "então", 0, 2], [10.1, 10.4, "segura", 0, 0], [10.4, 11.0, "sogra", 0, 0], [12.5, 12.9, "gostou", 0, 2]]
    edl = {"origem": {"piada": {"efeito": "ef_B2_0"}}, "efeitos": [E_], "motion": [], "planos": [],
           "legendas": {"palavras": pal, "leitura": "2212"}}
    assert OV.ditas_na_tela(edl, pal) == {2, 3, 4}
    assert 2 not in OV.ditas_na_tela({**edl, "origem": {}}, pal)          # sem a piada marcada, a conta de sempre
