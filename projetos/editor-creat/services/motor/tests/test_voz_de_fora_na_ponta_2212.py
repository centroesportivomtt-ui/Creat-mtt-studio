"""22/12 (filme do açougue, p_484280532a v1): a peça B2.1.0 («... temos aqui no Smart Super Kal») terminava com 0,22 s de murmúrio de
outra pessoa (C02 11,09-11,31 s, 14 dB abaixo, 168 Hz contra 217 Hz). `voz_externa` barrou a versão, o conserto local não tinha saída
e o diretor pago refez o filme. Agora a voz de fora que está inteira na ponta sai aparando a peça até a palavra, de graça.

Som fabricado com o gerador de voz do diálogo (harmônicos + consoantes, sem modelo e sem rede); a conferência de verdade
(`qa.conferir`: voz_externa e fala_cortada) reprova antes e aprova depois."""
import copy
import json

import numpy as np
import pytest

import sintetico_dialogo as S
from motor import config
from motor.etapas import conserto_local as CL
from test_onda4_dialogo import _AssinadorPorTom

SR = 16000
FALAS = [(1.0, "temos aqui um peru especial"), (4.0, "para a ceia de natal temos aqui no super kal"), (9.5, "leva para casa hoje mesmo")]


@pytest.fixture(autouse=True)
def _sem_modelo(monkeypatch):
    from motor.etapas import falante, qa
    monkeypatch.setattr(falante, "Assinador", _AssinadorPorTom)

    def ouvir(self, *a, **k):                                # o transcritor falso ouve no som final as palavras da legenda
        pal = [[w[0], w[1], w[2], 0.9] for w in self.edl["legendas"]["palavras"]]
        return {"segmentos": [{"s": 0.0, "e": 99.0, "texto": " ".join(w[2] for w in pal), "palavras": pal}]}
    monkeypatch.setattr(qa.Conferencia, "transcrever", ouvir)


def _fonte(pasta, murmurios, transcritos=(), tom=168.0):
    """Uma gravação com as três falas (F0 217 Hz) e os murmúrios [(início, duração)] no `tom`, 14 dB abaixo."""
    import soundfile as sf
    rng = np.random.default_rng(5)
    x = np.zeros(13 * SR, np.float32)
    segs = []
    for s0, texto in FALAS:
        v = S.voz(rng, S.dur_turno(texto) - 0.04, 217.0)
        x[int(s0 * SR):int(s0 * SR) + len(v)] += 0.3 * v
        p = S.palavras(texto, s0)
        segs.append({"s": p[0][0], "e": p[-1][1], "texto": texto, "falante": None, "conf": 0.9, "palavras": p})
    for s0, dur in murmurios:
        t = np.arange(int(dur * SR)) / SR
        h = sum(np.sin(2 * np.pi * tom * k * t * (1 + 0.01 * np.sin(9 * t))) / k for k in range(1, 18))
        env = np.minimum(1.0, np.minimum(t, dur - t) / 0.02)
        x[int(s0 * SR):int(s0 * SR) + len(t)] += (0.3 * 10 ** (-14 / 20) * h / np.abs(h).max() * env).astype(np.float32)
    for w in transcritos:
        segs.append({"s": w[0], "e": w[1], "texto": w[2], "falante": None, "conf": 0.6, "palavras": [list(w)]})
    x = x + 0.0012 * np.random.default_rng(8).standard_normal(len(x)).astype(np.float32)
    d = pasta / "C02"
    d.mkdir(parents=True, exist_ok=True)
    sf.write(str(d / "audio.wav"), x, SR, subtype="PCM_16")
    (d / "analise.json").write_text(json.dumps({"transcricao": {"segmentos": sorted(segs, key=lambda s: s["s"])}}), encoding="utf-8")
    return {"C02": {"chave": str(d / "nao_existe.mp4"), "audio": str(d / "audio.wav")}}


def _edl(fontes, s0, s1, modo):
    """Três peças coladas no filme; a do meio (V2) vai de `s0` a `s1` na fonte. Legenda, planos, câmera de apoio e som ancorados."""
    cortes = [("V1", 0.9, 2.95, FALAS[0]), ("V2", s0, s1, FALAS[1]), ("V3", 9.4, 11.35, FALAS[2])]
    voz, planos, leg, t = [], [], [], 0.0
    for i, (vid, a, b, (f0, texto)) in enumerate(cortes):
        voz.append({"id": vid, "bloco": f"B{i}", "fala": f"F{i}", "fonte": "C02", "s0": a, "s1": b, "t0": round(t, 4), "t1": round(t + b - a, 4),
                    "vel": 1.0, "texto": texto})
        planos.append({"id": f"P{i}", "fonte": "C02", "s0": a, "t0": round(t, 4), "t1": round(t + b - a, 4), "vel": 1.0})
        leg += [[round(t + w[0] - a, 3), round(t + w[1] - a, 3), w[2], 0] for w in S.palavras(texto, f0)]
        t = round(t + b - a, 4)
    v3 = voz[2]["t0"]
    return {"versao": "1", "projeto": "p", "formato": {"w": 270, "h": 480, "fps": 30}, "duracao": t, "fontes": fontes, "voz": voz, "planos": planos,
            "blocos": [{"id": f"B{i}", "funcao": "contexto", "t0": v["t0"], "t1": v["t1"]} for i, v in enumerate(voz)],
            "motion": [{"id": "chip", "modelo": "chip", "de": round(v3 + 0.5, 3), "ate": round(v3 + 1.5, 3), "props": {}}],
            "legendas": {"palavras": leg}, "trilha": {"chave": None}, "sfx": [{"t": round(v3 + 0.5, 3), "som": "abre"}],
            "master": {"lufs": -14, "tp": -1.0}, "origem": {"vozes": modo}, "qa": {}}


def _conferir(tmp_path, edl):
    from motor.etapas import qa
    from motor.etapas.montagem.comum import Fontes
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), evidencias=tmp_path / "qa", fontes=Fontes(edl), so=["voz_externa", "fala_cortada"])
    return rel, {x["id"]: x for x in rel["checagens"]}


def _consertar(edl, rel):
    from motor.etapas.montagem.comum import Fontes
    return CL.consertar(edl, rel, fontes=Fontes(edl), cfg=config.carregar())


FIM_FALA = 4.0 + S.dur_turno(FALAS[1][1]) - 0.04             # onde «kal» acaba


@pytest.mark.parametrize("modo", ["varias", "uma"])
@pytest.mark.parametrize("vao,tom", [(0.16, 168.0), (0.06, 158.0), (0.06, 280.0)])      # com pausa e quase colado na última palavra
def test_murmurio_no_fim_sai_sem_diretor(tmp_path, dados, modo, vao, tom):
    fontes = _fonte(tmp_path, [(FIM_FALA + vao, 0.26)], tom=tom)
    edl = _edl(fontes, 3.9, round(FIM_FALA + vao + 0.33, 2), modo)
    rel, c = _conferir(tmp_path, edl)
    ach = c["voz_externa"]["valor"]["achados"]
    assert not c["voz_externa"]["ok"] and [a["id"] for a in ach] == ["V2"], c["voz_externa"]["detalhe"]
    intacto = copy.deepcopy(edl)
    novo, feitos, restantes = _consertar(edl, rel)
    assert edl == intacto
    assert restantes == [] and len([f for f in feitos if "só na ponta" in f]) == 1, (feitos, restantes, CL.DIAGNOSTICO)
    v, antes = novo["voz"][1], edl["voz"][1]
    assert v["s0"] == antes["s0"] and FIM_FALA - 0.05 <= v["s1"] < antes["s1"] - 0.1      # a palavra fica, o murmúrio sai
    # nenhuma palavra da legenda sai e tudo que vem depois anda junto
    d = antes["s1"] - v["s1"]
    assert [w[2] for w in novo["legendas"]["palavras"]] == [w[2] for w in edl["legendas"]["palavras"]]
    assert novo["duracao"] == pytest.approx(edl["duracao"] - d, abs=2e-3)
    assert novo["voz"][2]["t0"] == pytest.approx(v["t1"], abs=2e-3)
    for a, b in ((novo["sfx"][0]["t"], edl["sfx"][0]["t"]), (novo["motion"][0]["de"], edl["motion"][0]["de"]),
                 (novo["legendas"]["palavras"][-1][0], edl["legendas"]["palavras"][-1][0]), (novo["planos"][2]["t0"], edl["planos"][2]["t0"])):
        assert a == pytest.approx(b - d, abs=2e-3)
    assert novo["planos"][1]["t1"] == pytest.approx(novo["planos"][2]["t0"], abs=1e-3)     # sem buraco na imagem
    # e a conferência de verdade, no filme novo, aprova as duas: a voz de fora saiu e a fala não ficou cortada
    rel2, c2 = _conferir(tmp_path, novo)
    assert c2["voz_externa"]["ok"], c2["voz_externa"]["detalhe"]
    assert c2["fala_cortada"]["ok"], c2["fala_cortada"]["detalhe"]
    # o ajuste dos cortes pelo som (portão e montagem) não devolve a ponta para cima do murmúrio
    from motor.etapas.montagem.comum import Fontes
    ouvido = CL.como_o_portao_ouviu(novo, Fontes(novo), config.carregar())
    assert ouvido["voz"][1]["s1"] == pytest.approx(v["s1"], abs=0.021)
    _, c3 = _conferir(tmp_path, ouvido)
    assert c3["voz_externa"]["ok"] and c3["fala_cortada"]["ok"], (c3["voz_externa"]["detalhe"], c3["fala_cortada"]["detalhe"])


def test_murmurio_colado_na_palavra_sai_pela_regua_do_dialogo(tmp_path, dados):
    """Sem pausa nenhuma (30 ms) num filme de uma voz só: o que soa depois do corte é o murmúrio. A marca da ponta firme faz a
    conferência MEDIR que é outra pessoa (altura da voz) com o corte no vale, em vez de reprovar «a fala continua depois do corte»."""
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.03, 0.26)], tom=120.0)
    edl = _edl(fontes, 3.9, round(FIM_FALA + 0.36, 2), "uma")
    rel, c = _conferir(tmp_path, edl)
    assert [a["id"] for a in c["voz_externa"]["valor"]["achados"]] == ["V2"], c["voz_externa"]["detalhe"]
    novo, feitos, restantes = _consertar(edl, rel)
    assert restantes == [] and feitos and novo["voz"][1]["s1"] >= FIM_FALA - 0.05, (feitos, restantes, CL.DIAGNOSTICO)
    _, c2 = _conferir(tmp_path, novo)
    assert c2["voz_externa"]["ok"] and c2["fala_cortada"]["ok"], c2["fala_cortada"]["detalhe"]
    assert "colada em outra pessoa" in c2["fala_cortada"]["detalhe"]
    for x in novo["origem"]["pontas_firmes"]:                # sem a marca, a mesma ponta reprova: a régua de sempre não mudou
        x.pop("voz_de_fora")
    _, c3 = _conferir(tmp_path, novo)
    assert not c3["fala_cortada"]["ok"]


def test_murmurio_no_comeco_tambem(tmp_path, dados):
    fontes = _fonte(tmp_path, [(3.45, 0.26)])
    edl = _edl(fontes, 3.4, FIM_FALA + 0.12, "varias")
    rel, c = _conferir(tmp_path, edl)
    assert [a["id"] for a in c["voz_externa"]["valor"]["achados"]] == ["V2"], c["voz_externa"]["detalhe"]
    novo, feitos, restantes = _consertar(edl, rel)
    v = novo["voz"][1]
    assert restantes == [] and any("começo da fala aparado" in f for f in feitos), (feitos, restantes, CL.DIAGNOSTICO)
    assert 3.7 <= v["s0"] <= 4.04 and v["s1"] == edl["voz"][1]["s1"]
    p = novo["planos"][1]
    assert abs((p["s0"] - p["t0"]) - (v["s0"] - v["t0"])) < 0.02                            # a boca continua na voz
    assert [w[2] for w in novo["legendas"]["palavras"]] == [w[2] for w in edl["legendas"]["palavras"]]
    _, c2 = _conferir(tmp_path, novo)
    assert c2["voz_externa"]["ok"] and c2["fala_cortada"]["ok"], (c2["voz_externa"]["detalhe"], c2["fala_cortada"]["detalhe"])


def _sem_saida(edl, rel):
    novo, feitos, restantes = _consertar(edl, rel)
    assert "voz_externa" in restantes and not feitos, (feitos, restantes)
    assert novo["voz"] == edl["voz"] and novo["duracao"] == edl["duracao"]
    return CL.DIAGNOSTICO.get("voz_externa", "")


def _so_o_volume(tmp_path, edl, rel):
    """O conserto baixa o volume do pedaço: nada mais do filme muda, e a conferência de verdade aprova."""
    intacto = copy.deepcopy(edl)
    novo, feitos, restantes = _consertar(edl, rel)
    assert edl == intacto and restantes == [] and any("volume baixado" in f for f in feitos), (feitos, restantes, CL.DIAGNOSTICO)
    sem = [{k: x for k, x in v.items() if k != "abafa"} for v in novo["voz"]]
    assert sem == edl["voz"] and novo["duracao"] == edl["duracao"] and novo["legendas"] == edl["legendas"] and novo["planos"] == edl["planos"]
    _, c = _conferir(tmp_path, novo)
    assert c["voz_externa"]["ok"] and c["fala_cortada"]["ok"], (c["voz_externa"]["detalhe"], c["fala_cortada"]["detalhe"])
    return novo


def test_murmurio_em_cima_do_fim_da_palavra_baixa_o_volume(tmp_path, dados):
    """p_484280532a v4: a transcrição fecha «kal» 8 centésimos depois de o murmúrio começar; nenhum corte passa nas réguas e o
    diretor pago refazia o filme. O volume só desse pedaço desce."""
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.03, 0.26)], tom=158.0)
    arq = tmp_path / "C02" / "analise.json"
    d = json.loads(arq.read_text(encoding="utf-8"))
    d["transcricao"]["segmentos"][1]["palavras"][-1][1] = round(FIM_FALA + 0.11, 2)
    arq.write_text(json.dumps(d), encoding="utf-8")
    edl = _edl(fontes, 3.9, round(FIM_FALA + 0.36, 2), "varias")
    rel = _achado(edl, [round(FIM_FALA + 0.03, 2), round(FIM_FALA + 0.29, 2)])
    novo = _so_o_volume(tmp_path, edl, rel)
    a, b, db = novo["voz"][1]["abafa"][0]
    assert (a, b) == (round(FIM_FALA + 0.03, 2), round(FIM_FALA + 0.29, 2)) and db < 0
    # a mesma volta com uma fala cortada em outra peça: os dois consertos saem juntos (o EDL sem `pontas_firmes` dava KeyError)
    rel["checagens"].append({"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x",
                             "valor": {"problemas": [{"id": "V3", "onde": "fim", "motivo": "fim com som forte"}]}})
    novo2, feitos2, restantes2 = _consertar(edl, rel)
    assert restantes2 == [] and novo2["voz"][1]["abafa"] == [[a, b, db]] and len(feitos2) >= 2, (feitos2, restantes2)


def test_a_montagem_toca_o_que_a_conferencia_ouve():
    """`abafo.aplicar`: só o pedaço desce, em rampa, no tempo da fonte; o resto da fala sai igual, amostra por amostra."""
    from motor.etapas import abafo
    x = np.ones(2 * SR, np.float32)
    y = abafo.aplicar(x, SR, 10.0, [[11.0, 11.3, -20.0]])
    assert abafo.aplicar(x, SR, 10.0, None) is x
    assert np.array_equal(y[:int(0.95 * SR)], x[:int(0.95 * SR)]) and np.array_equal(y[int(1.35 * SR):], x[int(1.35 * SR):])
    assert np.allclose(y[int(1.01 * SR):int(1.29 * SR)], 0.1, atol=1e-3) and np.abs(np.diff(y)).max() < 0.01


def test_volume_baixado_segue_a_peca_que_se_junta(tmp_path, dados):
    """O ajuste dos cortes pelo som junta peças vizinhas da mesma fonte: o volume baixado da segunda não se perde."""
    from motor.etapas.montagem import cortes as C
    base = {"bloco": "B0", "fala": "F", "fonte": "C02", "vel": 1.0, "ganho_db": 0, "_mexeu": [], "_nota": []}
    vz = [{**base, "id": "V1", "s0": 1.0, "s1": 2.0, "t0": 0.0, "t1": 1.0, "_s0": 1.0, "_s1": 2.0, "texto": "a"},
          {**base, "id": "V2", "s0": 2.0, "s1": 3.0, "t0": 1.0, "t1": 2.0, "_s0": 2.0, "_s1": 3.0, "texto": "b", "abafa": [[2.8, 3.0, -14.0]]}]
    edl = {"voz": [{k: v for k, v in p.items() if not k.startswith("_")} for p in vz], "planos": [], "duracao": 2.0, "blocos": [], "legendas": {}, "fontes": {}}
    novo, _, _ = C.aplicar(edl, vz, juntar_tudo=True)
    assert len(novo["voz"]) == 1 and novo["voz"][0]["abafa"] == [[2.8, 3.0, -14.0]]


def test_conversa_comprida_ou_alta_nao_se_abafa(tmp_path, dados):
    """Volume baixado é para murmúrio: conversa de mais de 0,6 s, ou quase tão alta quanto a fala, vai ao diretor."""
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.03, 0.8)], tom=158.0)
    arq = tmp_path / "C02" / "analise.json"
    d = json.loads(arq.read_text(encoding="utf-8"))
    d["transcricao"]["segmentos"][1]["palavras"][-1][1] = round(FIM_FALA + 0.11, 2)
    arq.write_text(json.dumps(d), encoding="utf-8")
    edl = _edl(fontes, 3.9, round(FIM_FALA + 0.9, 2), "varias")
    v, refs = edl["voz"][1], (217.0, {"C02": -16.0})
    from motor.etapas.montagem.comum import Fontes
    ouvido = CL._Ouvido(edl, Fontes(edl), config.carregar())
    a = {"id": "V2", "regua": "nivel_tom"}
    assert "comprida demais" in CL.abafar_voz_de_fora(v, {**a, "s": [FIM_FALA + 0.03, FIM_FALA + 0.83]}, [], ouvido, refs)["porque"]
    assert "em cima de uma palavra" in CL.abafar_voz_de_fora(v, {**a, "s": [4.3, 4.6]}, [], ouvido, refs)["porque"]


def test_murmurio_no_meio_da_fala_baixa_o_volume(tmp_path, dados, monkeypatch):
    """A pausa entre «natal» e «temos» tem a voz de fora: aparar ali tiraria fala; o volume da pausa desce."""
    monkeypatch.setitem(globals(), "FALAS", [FALAS[0], (4.0, "para a ceia de natal"), (6.4, "temos aqui no super kal")])
    fontes = _fonte(tmp_path, [(5.9, 0.28)])
    edl = _edl(fontes, 3.9, 5.8, "varias")
    edl["voz"][1].update(s1=8.2, t1=round(edl["voz"][1]["t0"] + 4.3, 4), texto="para a ceia de natal temos aqui no super kal")
    edl["voz"] = edl["voz"][:2]
    rel, c = _conferir(tmp_path, edl)
    assert [a["id"] for a in c["voz_externa"]["valor"]["achados"]] == ["V2"], c["voz_externa"]["detalhe"]
    _so_o_volume(tmp_path, edl, rel)
    # a transcrição pulou uma palavra do texto ali: pode ser a fala, ninguém mexe
    edl["voz"][1]["texto"] = "para a ceia de natal mesmo temos aqui no super kal"
    assert "não ouviu" in _sem_saida(edl, rel)


def _achado(edl, s, **k):
    a = {"id": "V2", "tipo": "voz", "fonte": "C02", "regua": "nivel_tom", "t": [0, 0], "s": s, "motivo": "longe do microfone", "medida": "", **k}
    from motor.etapas import audio_vales as AV
    return {"regua": AV.REGUA_AUDIO, "checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True, "valor": {"achados": [a]}}]}


def test_nunca_corta_palavra_da_fala(tmp_path, dados):
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.16, 0.26)], transcritos=[[round(FIM_FALA + 0.16, 2), round(FIM_FALA + 0.42, 2), "né", 0.6]])
    trecho = [round(FIM_FALA + 0.16, 2), round(FIM_FALA + 0.42, 2)]
    s1 = round(FIM_FALA + 0.5, 2)
    # «né» está no texto da peça: é palavra da fala, não murmúrio
    edl = _edl(fontes, 3.9, s1, "uma")
    edl["voz"][1]["texto"] += " né"
    _sem_saida(edl, _achado(edl, trecho))
    # a transcrição não ouviu a última palavra do texto: não dá para saber onde ela acaba
    edl = _edl(_fonte(tmp_path / "b", [(FIM_FALA + 0.16, 0.26)]), 3.9, s1, "uma")
    edl["voz"][1]["texto"] += " maravilhoso"
    assert "não está na transcrição" in _sem_saida(edl, _achado(edl, trecho))
    # palavra na legenda em cima do trecho: idem
    edl = _edl(fontes, 3.9, s1, "uma")
    t = edl["voz"][1]["t0"] + trecho[0] - 3.9
    edl["legendas"]["palavras"].append([round(t, 3), round(t + 0.2, 3), "né", 0])
    assert "a legenda tem" in _sem_saida(edl, _achado(edl, trecho))
    # com «né» fora do texto e da legenda, a palavra é de outra pessoa e sai
    edl = _edl(fontes, 3.9, s1, "uma")
    novo, feitos, restantes = _consertar(edl, _achado(edl, trecho))
    assert restantes == [] and novo["voz"][1]["s1"] < trecho[0] + 0.02 and feitos


def test_peca_inteira_de_outra_voz_sem_transcricao_ou_sem_fontes_segue_como_antes(tmp_path, dados):
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.16, 0.26)])
    s1 = round(FIM_FALA + 0.5, 2)
    edl = _edl(fontes, 3.9, s1, "uma")
    assert "peça inteira" in _sem_saida(edl, _achado(edl, [3.9, s1], regua="assinatura")) or "voz_externa" not in CL.DIAGNOSTICO
    rel = _achado(edl, [round(FIM_FALA + 0.16, 2), round(FIM_FALA + 0.42, 2)])
    novo, feitos, restantes = CL.consertar(edl, rel)                                           # sem as fontes
    assert restantes == ["voz_externa"] and not feitos
    (tmp_path / "C02" / "analise.json").unlink()
    assert "sem a transcrição" in _sem_saida(edl, rel)


def test_dois_achados_um_na_ponta_e_outro_no_meio_cede_a_volta_inteira(tmp_path, dados):
    """Conserto parcial não vira versão (onda 9): sobrou voz de fora no meio, a volta é do diretor e o EDL volta como entrou."""
    fontes = _fonte(tmp_path, [(FIM_FALA + 0.16, 0.26)])
    edl = _edl(fontes, 3.9, round(FIM_FALA + 0.5, 2), "uma")
    rel = _achado(edl, [round(FIM_FALA + 0.16, 2), round(FIM_FALA + 0.42, 2)])
    rel["checagens"][0]["valor"]["achados"].append({**rel["checagens"][0]["valor"]["achados"][0], "s": [5.0, 5.3]})
    _sem_saida(edl, rel)


def test_a_marca_da_ponta_nao_afrouxa_a_conferencia(tmp_path, dados):
    """`voz_de_fora` só abre a régua do diálogo para AQUELA ponta: a mesma pessoa continuando, ou o corte no meio da palavra, com a
    marca, seguem reprovando; e sem a marca nada muda."""
    fontes = _fonte(tmp_path, [])
    for s1 in (6.0, FIM_FALA - 0.25):
        edl = _edl(fontes, 3.9, round(s1, 2), "uma")
        _, sem = _conferir(tmp_path, edl)
        edl["origem"]["pontas_firmes"] = [{"id": "V2", "ponta": "s1", "s": round(s1, 2), "voz_de_fora": True}]
        _, com = _conferir(tmp_path, edl)
        assert not sem["fala_cortada"]["ok"] and not com["fala_cortada"]["ok"], (s1, com["fala_cortada"]["detalhe"])
