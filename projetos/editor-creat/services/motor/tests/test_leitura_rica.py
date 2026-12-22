"""Leitura rica da cena e da fala (22/12): resposta do Gemini inteira, com campo faltando e quebrada; voz medida em áudio sintético de
altura e volume conhecidos; AUGE só com duas testemunhas; quadros por segundo dentro do teto de custo; tamanho do catálogo; e o projeto
antigo saindo igual. Nenhum teste chama a API."""
import copy
import hashlib
import json
import random
import shutil
import subprocess

import leitura_exemplo as EX
import numpy as np
import pytest
import soundfile as sf
import validar
from b_sintetico import analise

from motor.biblioteca import CLIMAS_CANONICOS
from motor.cerebro import gemini_vertex as G
from motor.cerebro.orcamento import estimar_tokens
from motor.etapas import analise as AN
from motor.etapas import catalogo
from motor.etapas import leitura_fala as LF
from motor.provedores import visao_rica as R
from motor.provedores import visao_vertex as VV

ALTA, MEDIA = VV.RES_ALTA, VV.RES_MEDIA
SR = 48000


# ================================================================ apoio dos testes
def voz(partes, sr=SR):
    """[(segundos, altura Hz ou 0, volume em dB)] -> som com harmônicos (como voz) e chão de ruído bem baixo."""
    rng, out = np.random.default_rng(3), []
    for dur, hz, db in partes:
        t = np.arange(int(dur * sr)) / sr
        x = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 9)) if hz else np.zeros(len(t))
        if hz:
            x = x / np.sqrt(np.mean(x ** 2)) * 10 ** (db / 20)
        out.append(x + rng.normal(0, 1e-4, len(t)))
    return np.concatenate(out).astype(np.float32)


def visao_de(resp, segs, dur=60.0):
    """A visão como o leitor Vertex a grava, a partir de uma resposta (dict ou texto cru)."""
    d, _ = R.ler_resposta(resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False))
    d["momentos"] = [R.completar_momento(m) for m in VV.para_fonte(d["momentos"], 0.0, dur)]
    d["falas"] = R.falas_ricas(d.get("falas"), segs, 0.0, dur, VV.para_fonte)
    d["_t"] = dur
    return VV.VisaoVertex._normalizar({k: d.get(k, "") for k in ("resumo", "pessoas", "camera", "serve_para")} | {"momentos": d["momentos"]}, [d], dur)


def projeto(tmp_path, resp=None, partes=None, aid="a001", dur=60.0):
    """Análise com leitura rica e as séries de som gravadas em disco, como a etapa de análise deixa."""
    segs = EX.segmentos()
    a = analise(aid=aid, nome=f"{aid}.mov", dur=dur)
    a["transcricao"]["segmentos"] = segs
    a["visao"] = visao_de(resp or EX.resposta(), segs, dur)
    if partes is not None:
        wav = tmp_path / f"{aid}.wav"
        sf.write(wav, voz(partes), SR)
        for nome, s, passo in (("energia", AN.energia(wav), AN.PASSO_ENERGIA), ("voz", LF.serie_voz(wav), LF.PASSO_VOZ)):
            np.save(tmp_path / f"{aid}_{nome}.npy", s)
            a["sinais"][nome] = {"passo": passo, "chave": str(tmp_path / f"{aid}_{nome}.npy")}
    assert validar.erros("analise", a) == []
    return a


# fala 1 (1,0 a 4,0 s) alta e aguda; as outras três no normal da voz; brasa (36 a 43 s) sem som forte
NORMAL = [(1.0, 0, 0), (3.0, 175, -14), (9.0, 0, 0), (4.0, 120, -24), (10.5, 0, 0), (1.8, 120, -24), (15.2, 0, 0), (3.9, 120, -24), (11.6, 0, 0)]
PLANA = [(d, 120 if hz else 0, -24 if hz else 0) for d, hz, _ in NORMAL]


# ================================================================ 1. a resposta do Gemini
def test_resposta_inteira_vira_campos_no_tempo_da_fonte_e_no_schema(tmp_path):
    a = projeto(tmp_path)
    m = a["visao"]["momentos"][2]
    assert (m["produto"], m["aparece"], m["texto_tela"], m["fala_de"], m["mira"]) == ("picanha", True, "PICANHA R$ 59,90 kg", "Marcos", [0.72, 0.31])
    assert a["visao"]["momentos"][1]["apoio"] == 3 and a["visao"]["momentos"][1]["som"] == "faca na tábua" and a["visao"]["momentos"][0]["papel"] == "gancho"
    f = a["visao"]["falas"][0]
    seg = a["transcricao"]["segmentos"][0]
    assert (f["t0"], f["t1"]) == (seg["s"], seg["e"])            # o número da transcrição vale mais que o segundo do modelo
    assert f["funcao"] == "prova" and f["apoio"][0] == {"pt": "picanha cortada na tábua", "en": "slicing picanha on board", "em": 8.0}
    assert a["visao"]["leitura"] == R.VERSAO_LEITURA and a["visao"]["musica"]["bpm"] == 108


def test_bloco_do_meio_do_arquivo_soma_o_inicio_nas_falas_e_no_apoio():
    segs = [{"s": 5.0, "e": 7.0, "texto": "fora"}, {"s": 170.0, "e": 173.0, "texto": "dentro"}]
    fs = R.falas_ricas([{"n": 2, "ideia": "x", "apoio": [{"pt": "faca", "em": 30.0}]}, {"t0": 40, "t1": 43, "ideia": "sem número"},
                        {"n": 1, "t0": 50, "t1": 52, "ideia": "número de outro bloco"}, {"ideia": "sem tempo nenhum"}, "lixo"], segs, 150.0, 300.0, VV.para_fonte)
    assert [(f["t0"], f["t1"]) for f in fs] == [(170.0, 173.0), (190.0, 193.0), (200.0, 202.0)]
    assert fs[0]["apoio"][0]["em"] == 180.0


def test_campo_faltando_ou_torto_nao_derruba_a_leitura(tmp_path):
    resp = {"momentos": [{"t0": 1, "t1": 4}, {"t0": 5, "t1": 8, "tipo": "produto", "desc": "sachê", "nota": "4", "produto": "nenhum", "aparece": True,
                          "mira": {"x": 620, "y": 400}, "apoio": 9, "papel": "Reação", "texto_tela": ""},
                         {"t0": 9, "t1": 12, "tipo": "broll", "nota": None, "mira": [1, 2], "aparece": "sim", "produto": "copo", "som": None}],
            "falas": [{"n": "9-12", "ideia": "número que não existe"}, {"n": 1, "funcao": "discurso", "apoio": ["mão na massa", {"en": "só inglês"}]}]}
    a = projeto(tmp_path, resp)
    m0, m1, m2 = a["visao"]["momentos"]
    assert (m0["tipo"], m0["nota"]) == ("outro", 3) and m1["nota"] == 4
    assert "produto" not in m1 and "aparece" not in m1 and "apoio" not in m1 and "texto_tela" not in m1      # nada inventado
    assert m1["mira"] == [0.62, 0.4] and m1["papel"] == "reacao"                                          # escala 0-1000 do Gemini e acento
    assert m2["aparece"] is True and "mira" not in m2 and "som" not in m2
    assert len(a["visao"]["falas"]) == 1 and "funcao" not in a["visao"]["falas"][0]
    assert a["visao"]["falas"][0]["apoio"] == [{"pt": "mão na massa"}]
    cat, _ = catalogo.montar([a], {"texto": "reel"}, "p_t")
    assert validar.erros("catalogo", cat) == []


def test_json_quebrado_aproveita_o_que_veio_inteiro():
    t = EX.texto()
    d, consertada = R.ler_resposta(t[: t.index('"n":"3"') + 40])                    # saída cortada no meio da 3a fala
    assert consertada and len(d["momentos"]) == 8 and len(d["falas"]) == 2 and d["resumo"].startswith("Marcos")
    d, consertada = R.ler_resposta(t[: t.index("balcão refrigerado")])               # cortada no meio do 4o momento
    assert consertada and len(d["momentos"]) == 3 and d["falas"] == []
    d, consertada = R.ler_resposta(t.replace('"nota":4,', '"nota":4 "x",', 1))         # um item torto no meio: só ele se perde
    assert consertada and len(d["momentos"]) == 7 and len(d["falas"]) == 4
    assert R.ler_resposta(t) == (EX.resposta(), False) and R.ler_resposta("```json\n" + t + "\n```")[1] is False
    assert R.ler_resposta("desculpe, não consigo") == (None, False) and R.ler_resposta('{"momentos":[{"t0":') == (None, False)


def test_lixo_aleatorio_nunca_sai_do_schema(tmp_path):
    rng = random.Random(7)
    lixo = [None, "", "nenhum", -1, 3.7, 1e12, float("nan"), True, "AUGE", [], {}, ["a", 2], {"x": "a"}, {"x": 0.2, "y": 1.02}, "x " * 200, "linha\nnova"]
    for _ in range(60):
        r = copy.deepcopy(EX.resposta())
        for it in r["momentos"] + r["falas"]:
            for k in rng.sample(sorted(it), 3):
                if k not in ("t0", "t1"):
                    it[k] = rng.choice(lixo)
        r["musica"] = rng.choice(lixo + [{"genero": 3, "bpm": "rápido"}])
        cat, txt = catalogo.montar([projeto(tmp_path, r)], {"texto": "reel"}, "p_t")
        assert validar.erros("catalogo", cat) == []
        assert all(x[:1] in "# CMF" for x in txt.strip().split("\n"))                 # texto do material não abre linha nova


# ================================================================ 2. a chamada: um passe só, quadros por segundo e custo
@pytest.fixture(scope="module")
def mexido(tmp_path_factory):
    """240 s a 8 fps: 120 s de imagem parada e 120 s de ruído (tudo muda) = um bloco calmo e um com ação."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("sem ffmpeg")
    p = tmp_path_factory.mktemp("rica") / "f.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=96x160:r=8:d=120", "-f", "lavfi", "-i",
                    "mandelbrot=s=96x160:r=8:end_scale=0.0001,trim=duration=120,setpts=PTS-STARTPTS,hue=h=n*40:s=2,geq=lum='mod(lum(X,Y)+N*60,255)':cb=128:cr=128",
                    "-filter_complex", "[0:v]format=yuv420p,setsar=1[a];[1:v]format=yuv420p,setsar=1[b];[a][b]concat=n=2:v=1", "-c:v", "libx264", "-preset", "ultrafast",
                    "-crf", "35", str(p)], check=True)
    return p


def _ctx(video, dur):
    return {"midia": {"duracao": dur, "tem_video": True}, "transcricao": {"segmentos": EX.segmentos()}, "sinais": {"rostos": [], "tremor": {"trechos": []}},
            "picos": [], "quadros": [], "video": [(0.0, video)]}


def test_um_passe_por_bloco_e_mais_quadros_so_onde_ha_acao(monkeypatch, mexido):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setattr(VV, "BLOCO_ALVO_S", 120.0)
    pedidos = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        pedidos.append((sistema, partes, max_saida))
        return EX.texto(), {"entrada": 1, "saida": 1, "custo_usd": 0.01, "modelo": "gemini-3.1-pro-preview"}
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    v = VV.VisaoVertex(None)
    out = v.descrever(None, [], _ctx(mexido, 240.0))
    assert len(pedidos) == 2                                                  # dois blocos, duas chamadas: nenhum passe pago a mais
    assert "video_metadata" not in pedidos[0][1][0]                           # bloco parado: o pedido de sempre (1 quadro/s)
    fps = pedidos[1][1][0]["video_metadata"]["fps"]
    assert 2.0 < fps <= VV.PROXY_FPS and v.ultimo_uso["fps"] == [1.0, fps]     # a sobra do bloco parado foi para o bloco com ação
    assert "#1 1.0-" in pedidos[0][1][1] and '"apoio"' in pedidos[0][0] and pedidos[0][2] == VV.SAIDA_VIDEO
    assert len(out["falas"]) == 4 + 4 and out["momentos"][-1]["t0"] == 172.0


def test_modelo_que_recusa_os_quadros_por_segundo_tenta_sem_eles(monkeypatch, mexido):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    vistos = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        vistos.append(("media_resolution" in partes[0], "video_metadata" in partes[0]))
        if "video_metadata" in partes[0]:
            raise RuntimeError("Gemini HTTP 400 (x): video_metadata.fps is not supported")
        return EX.texto(), {"entrada": 1, "saida": 1, "custo_usd": 0.01, "modelo": "x"}
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    monkeypatch.setattr(R, "acao", lambda *a, **k: 1.0)
    v = VV.VisaoVertex(None)
    v.descrever(None, [], _ctx(mexido, 100.0))
    assert vistos == [(True, True), (True, False)] and v.ultimo_uso["fps"] == [1.0] and v.ultimo_uso["modo"] == "video"


def test_custo_por_minuto_nunca_passa_de_1_6x():
    """A conta em dólar nas tabelas do 3.1 Pro (1:6) e do Gemini 4 Argon (1:5), com blocos sorteados."""
    rng = random.Random(1)

    def usd(res, fps, rica, pe, ps):
        ent = 60 * ((R.FICHAS_QUADRO[res] + R.FICHAS_CARIMBO) * fps + R.FICHAS_AUDIO_S) + (R.SISTEMA_RICO if rica else 0)
        return (ent * pe + (R.SAIDA_HOJE + (R.SAIDA_RICA if rica else 0)) * ps) / 1e6
    for _ in range(300):
        bl = [(rng.uniform(20, 300), rng.choice([ALTA, MEDIA]), rng.random()) for _ in range(rng.randint(1, 12))]
        fps = R.planejar_fps(bl)
        assert all(1.0 <= f <= 4.0 for f in fps)
        assert all(d * ((R.FICHAS_QUADRO[r] + 5) * f + 32) < 200_000 for (d, r, _), f in zip(bl, fps) if f > 1)   # abaixo da faixa que dobra
        for modelo in ("gemini-3.1-pro-preview", "gemini-4-argon"):
            pe, ps = G.PRECOS_GEMINI[modelo]
            antes = sum(d / 60 * usd(r, 1, False, pe, ps) for d, r, _ in bl)
            depois = sum(d / 60 * usd(r, f, True, pe, ps) for (d, r, _), f in zip(bl, fps))
            assert depois <= 1.6 * antes + 1e-9
    assert R.planejar_fps([(180, MEDIA, 0.0)]) == [1.0] and R.planejar_fps([(180, MEDIA, 0), (180, MEDIA, 1), (180, MEDIA, 0)]) == [1.0, 4.0, 1.0]
    assert estimar_tokens(EX.texto()) - estimar_tokens(EX.texto(False)) < R.SAIDA_RICA      # o exemplo de 1 min cabe na conta
    assert estimar_tokens(R.PEDIDO_RICO) / 2 < R.SISTEMA_RICO                             # bloco mais curto do arquivo dividido: 2 min


# ================================================================ 3. a voz medida e a emoção com testemunhas
def test_altura_e_volume_medidos_batem_com_o_som_conhecido(tmp_path):
    wav = tmp_path / "v.wav"
    sf.write(wav, voz([(35.0, 110, -24), (2.0, 0, 0), (3.0, 220, -14)]), SR)          # passa da emenda dos blocos de 30 s
    f0 = LF.serie_voz(wav)
    som = LF.Som(f0, AN.energia(wav), AN.PASSO_ENERGIA)
    assert abs(len(f0) - 40.0 / LF.PASSO_VOZ) <= 2
    assert abs(np.median(som.altos(1, 34)) - 110) < 2 and abs(np.median(som.altos(37.5, 39.5)) - 220) < 4
    assert (som.altos(29.5, 30.5) > 100).all() and len(som.altos(29.5, 30.5)) >= 38   # sem buraco na emenda
    assert not len(som.altos(35.2, 36.8)) and not len(som.volumes(35.2, 36.8))        # silêncio não tem voz
    base = LF.base_de([(som, 0.0, 34.0, [])])
    m = LF.medir(som, 37.2, 39.8, [], base)
    assert abs(m["db"] - 10) < 0.6 and "st" not in m                                   # 12 semitons: outra pessoa, não emoção
    base["hz"] = 175.0
    assert abs(LF.medir(som, 37.2, 39.8, [], base)["st"] - 4.0) < 0.3


def test_ritmo_em_silabas_por_segundo():
    pal = [[0.0, 0.4, "picanha", 1], [0.4, 0.8, "barata", 1], [2.0, 2.4, "demais", 1], [2.4, 2.8, "hoje", 1]]     # a pausa de 1,2 s não conta
    assert abs(LF.ritmo(pal) - 10 / 1.6) < 0.01 and LF.ritmo(pal[:3]) is None


@pytest.mark.parametrize("medida,forte,confirmado,conf,sinais", [
    (None, None, False, "baixa", ["leitura"]),                                                # nada medido
    ({"ritmo": 0.4}, None, False, "baixa", ["leitura", "ritmo"]),                              # o ritmo não serve de conferência
    (None, False, False, "baixa", ["leitura"]),                                                # sem fala e sem som forte
    ({"db": 1.0, "st": 0.5}, None, False, "baixa", ["leitura"]),                              # voz no normal
    ({"db": -4.0, "st": 1.0}, None, False, "baixa", ["leitura"]),                             # a voz desceu
    ({"db": 4.0, "st": 0.5}, None, True, "media", ["leitura", "energia"]),
    ({"db": 4.0, "st": 2.5}, None, True, "alta", ["leitura", "energia", "altura"]),
    (None, True, True, "media", ["leitura", "som"]),
    ({"db": 1.0, "ritmo": 0.4}, None, False, "baixa", ["leitura", "ritmo"]),                  # o ritmo sozinho não confirma
    ({"st": 2.5, "ritmo": 0.2}, None, True, "alta", ["leitura", "altura", "ritmo"]),
    ({"db": 4.0}, True, True, "media", ["leitura", "energia"]),                               # volume e som forte são o mesmo sinal
])
def test_auge_so_com_dois_sinais_de_acordo(medida, forte, confirmado, conf, sinais):
    emo, a = LF.conferir_auge("AUGE: humor·energia 5·ri alto", medida, forte)
    conferido = forte is not None or bool({"db", "st"} & set(medida or {}))
    assert a == {"confirmado": confirmado, "conferido": conferido, "confianca": conf, "sinais": sinais}
    # sem som para conferir o AUGE fica (confiança baixa); conferido e não confirmado, sai
    assert emo == ("AUGE: " if confirmado or not conferido else "") + "humor·energia 5·ri alto"
    assert LF.conferir_auge("humor·energia 5·ri alto", medida, forte) == ("humor·energia 5·ri alto", None)   # o som sozinho não cria AUGE


def test_confianca_da_energia_lida():
    sobe, normal, desce = {"db": 5, "st": 3, "ritmo": 0.0}, {"db": 0.5, "st": 0.2, "ritmo": 0.02}, {"db": -5, "st": -3}
    assert LF.confianca(5, sobe) == "alta" and LF.confianca(3, normal) == "alta" and LF.confianca(1, desce) == "alta"
    assert LF.confianca(5, desce) == "baixa" and LF.confianca(1, sobe) == "baixa" and LF.confianca(5, normal) == "baixa"
    assert LF.confianca(5, {"db": 5, "st": 0}) == "media" and LF.confianca(4, None) is None


def test_auge_no_catalogo_segue_o_som_do_arquivo(tmp_path):
    """O mesmo JSON do Gemini, dois áudios: com a voz subindo o AUGE fica; com a voz plana ele cai. Só o som muda."""
    com, txt = catalogo.montar([projeto(tmp_path, partes=NORMAL)], {"texto": "reel"}, "p_t")
    sem, txt2 = catalogo.montar([projeto(tmp_path, partes=PLANA, aid="a002")], {"texto": "reel"}, "p_t")
    m, m2 = com["clipes"][0]["momentos"][0], sem["clipes"][0]["momentos"][0]
    assert m["auge"]["confirmado"] and {"energia", "altura"} <= set(m["auge"]["sinais"]) and m["emocao"].startswith("AUGE: empolgação")
    assert not m2["auge"]["confirmado"] and m2["emocao"].startswith("empolgação·energia 5")
    brasa = com["clipes"][0]["momentos"][5]                                                   # sem fala e sem som forte: cai também
    assert not brasa["auge"]["confirmado"] and txt.count("♥AUGE:") == 1 and txt.count("auge?") == 2 and "♥AUGE:" not in txt2     # legenda + brasa
    f, f2 = com["clipes"][0]["falas"][0], sem["clipes"][0]["falas"][0]
    assert f["medida"]["nivel"] >= 4 and f["confianca"] == "alta" and f2["medida"]["nivel"] == 3 and f2["confianca"] == "baixa"
    assert abs(f["medida"]["db"] - 10) < 1.5 and abs(f["medida"]["st"] - 12 * np.log2(175 / 120)) < 0.5
    assert validar.erros("catalogo", com) == [] and validar.erros("catalogo", sem) == []


def test_som_forte_confirma_auge_sem_fala(tmp_path):
    partes = list(NORMAL)
    partes[6:7] = [(7.4, 0, 0), (1.0, 300, -8), (6.8, 0, 0)]                                   # um estouro no meio da brasa
    cat, _ = catalogo.montar([projeto(tmp_path, partes=partes)], {"texto": "reel"}, "p_t")
    assert cat["clipes"][0]["momentos"][5]["auge"] == {"confirmado": True, "conferido": True, "confianca": "media", "sinais": ["leitura", "som"]}


# ================================================================ 4. a fala para a edição
def test_fala_leva_ideia_enfase_funcao_e_apoio_que_existe_ou_falta(tmp_path):
    cat, txt = catalogo.montar([projeto(tmp_path, partes=NORMAL)], {"texto": "reel"}, "p_t")
    f = cat["clipes"][0]["falas"]
    assert (f[0]["ideia"], f[0]["enfase"], f[0]["funcao"]) == ("a picanha está linda", "picanha", "prova")
    assert f[0]["enfase_t"] == 1.76                                                           # o começo da palavra, na transcrição
    assert f[0]["apoio_sugerido"] == [{"pt": "picanha cortada na tábua", "en": "slicing picanha on board", "no_material": True, "m": "M01.2"},
                                     {"pt": "gordura da picanha de perto", "en": "picanha fat cap close-up", "no_material": True, "m": "M01.2"}]
    assert f[2]["virada"].startswith("de seriedade") and f[2]["funcao"] == "piada"
    assert f[2]["apoio_sugerido"][0]["no_material"] is False                                    # o carvão só é FALADO: não conta como imagem
    assert f[2]["apoio_sugerido"][1]["m"] == "M01.6"
    assert f[1]["apoio_sugerido"][0]["m"] == "M01.3"                                          # a placa de preço está legível ao lado dele
    assert f[1]["apoio_sugerido"][1] == {"pt": "balança pesando a carne", "en": "butcher scale weighing meat", "no_material": False}
    linha = next(x for x in txt.split("\n") if x.startswith(" F01.3"))
    assert "ênf=carvão" in linha and "piada" in linha and "saco de carvão na prateleira (falta)" in linha and "picanha chiando na brasa (M01.6)" in linha


def test_apoio_e_achado_em_outro_clipe_do_projeto(tmp_path):
    so_fala = {**EX.resposta(), "momentos": [EX.MOMENTOS[0]]}
    outro = {"momentos": [{"t0": 2, "t1": 8, "tipo": "broll", "desc": "saco de carvão empilhado na prateleira", "nota": 4, "apoio": 3}]}
    cat, _ = catalogo.montar([projeto(tmp_path, so_fala), projeto(tmp_path, outro, aid="a002")], {"texto": "reel"}, "p_t")
    assert cat["clipes"][0]["falas"][2]["apoio_sugerido"][0] == {"pt": "saco de carvão na prateleira", "en": "charcoal bag on shelf", "no_material": True, "m": "M02.1"}


def test_enfase_que_nao_foi_dita_cai_na_palavra_que_a_voz_destaca(tmp_path):
    wav = tmp_path / "e.wav"
    sf.write(wav, voz([(1.0, 120, -26), (0.5, 160, -12), (1.5, 120, -26)]), SR)
    som = LF.Som(LF.serie_voz(wav), AN.energia(wav), AN.PASSO_ENERGIA)
    pal = [[0.0, 0.5, "nossa", 1], [0.5, 1.0, "carne", 1], [1.0, 1.5, "fresquinha,", 1], [1.5, 2.2, "chegou", 1], [2.2, 3.0, "agora", 1]]
    assert LF.palavra_de_enfase("Chegou", pal, som) == ("chegou", 1.5)                           # o Gemini manda quando a palavra existe
    assert LF.palavra_de_enfase("promoção", pal, som) == ("fresquinha", 1.0)                     # inventada: vale a medida
    assert LF.palavra_de_enfase("promoção", pal, None) is None                                 # sem medida, não chuta


# ================================================================ 5. música
def test_musica_sugerida_em_uma_frase_com_curva(tmp_path):
    cat, txt = catalogo.montar([projeto(tmp_path, partes=NORMAL)], {"texto": "reel"}, "p_t")
    ms = cat["musica_sugerida"]
    assert ms["genero"] == "pagode instrumental" and ms["bpm"] == 108 and ms["clima"] in CLIMAS_CANONICOS
    assert ms["sobe_em"] == "M01.1" and "108 bpm" in ms["frase"] and "sobe em M01.1" in ms["frase"] and ms["frase"] in txt
    assert 1 < len(ms["curva"]) <= LF.PONTOS_CURVA and ms["curva"][0]["de"] == "M01.1" and ms["curva"][0]["energia"] == 4
    sem = {k: v for k, v in EX.resposta().items() if k != "musica"}
    ms = catalogo.montar([projeto(tmp_path, sem)], {"texto": "reel"}, "p_t")[0]["musica_sugerida"]
    assert ms["genero"] and 60 <= ms["bpm"] <= 140                                            # sem a sugestão do Gemini, sai da emoção
    assert all(v[0] in CLIMAS_CANONICOS for v in LF.CLIMA_DO_ESTADO.values())


# ================================================================ 6. tamanho do catálogo e projeto antigo
def grande(tmp_path, rica=True, n=30):
    out = []
    for i in range(n):
        a = projeto(tmp_path, aid=f"a{i:03d}")
        if not rica:
            a["visao"] = {k: v for k, v in a["visao"].items() if k not in ("leitura", "falas", "musica")}
            a["visao"]["momentos"] = [{k: v for k, v in m.items() if k not in LF.MOMENTO_CAMPOS} for m in a["visao"]["momentos"]]
        out.append(a)
    return out


def test_catalogo_grande_respeita_o_teto_e_as_falas_perdem_pouco(tmp_path):
    velho, novo = grande(tmp_path, False), grande(tmp_path)
    inteiro_v = catalogo.montar(velho, {"texto": "reel"}, "p_t", limite=10 ** 6)[0]["orcamento"]["tokens_estimados"]
    inteiro_n = catalogo.montar(novo, {"texto": "reel"}, "p_t", limite=10 ** 6)[0]["orcamento"]["tokens_estimados"]
    assert inteiro_n > inteiro_v
    for limite in (inteiro_n, 20000, 15000, 12000, 9000, 7000):
        v, tv = catalogo.montar(velho, {"texto": "reel"}, "p_t", limite=limite)
        c, t = catalogo.montar(novo, {"texto": "reel"}, "p_t", limite=limite)
        print(limite, v["orcamento"]["tokens_estimados"], c["orcamento"]["tokens_estimados"], len(v["orcamento"]["cortes"]), c["orcamento"]["cortes"])
        base = [x for x in c["orcamento"]["cortes"] if x not in LF.RICOS]
        assert len(base) <= len(v["orcamento"]["cortes"]) + 2                                  # nunca custa mais de 2 níveis às falas
        if LF.RICOS[0] in c["orcamento"]["cortes"]:
            assert len(t) <= len(tv) and base == v["orcamento"]["cortes"]                       # não coube: igual a sem ela
        if v["orcamento"]["tokens_estimados"] <= limite:
            assert c["orcamento"]["tokens_estimados"] <= limite                                # se cabia antes, cabe agora
        assert c["clipes"][0]["momentos"][1]["produto"] == "picanha"                           # o JSON das máquinas guarda sempre tudo
        assert validar.erros("catalogo", c) == []
    _, t0 = catalogo.montar(novo, {"texto": "reel"}, "p_t", limite=3000)                        # aperto máximo: o texto do tamanho de sempre
    _, t1 = catalogo.montar(velho, {"texto": "reel"}, "p_t", limite=3000)
    assert "leitura:" not in t0 and len(t0) <= len(t1)


def test_projeto_antigo_sai_igual_letra_por_letra():
    """Os hashes foram tirados do catalogo.py de antes desta mudança (commit 3ffb6cd), com as mesmas entradas."""
    longa = " ".join(f"palavra{i}" for i in range(40))
    muitos = [analise(aid=f"a{i:03d}", nome=f"2026111810{i:04d}.mov", falante="F1", falas=[(1.0 + k * 13, longa) for k in range(2)], dur=40) for i in range(30)]
    for an, limite, h in (([analise()], 15000, "a5ec866d36ed0c61"), (muitos, 15000, "64c35cf97c86a856"), (muitos, 4000, "9ac300958071da1f"),
                          (muitos, 1500, "a62835489b24d7f2")):
        cat, txt = catalogo.montar(an, {"texto": "reel"}, "p_t", limite=limite)
        assert hashlib.sha256(txt.encode()).hexdigest()[:16] == h
        assert "musica_sugerida" not in cat and set(cat["clipes"][0]["falas"][0]) == {"id", "t0", "t1", "falante", "texto", "truncado", "energia"}
    assert catalogo.chave_entrada(muitos, {}, [], "v") == catalogo.chave_entrada(muitos, {}, [], "v", leitura="")      # o cache antigo vale


def test_leitura_que_quebra_nao_derruba_o_catalogo(tmp_path, monkeypatch):
    monkeypatch.setattr(LF, "enriquecer", lambda *a, **k: 1 / 0)
    cat, txt = catalogo.montar([projeto(tmp_path)], {"texto": "reel"}, "p_t")
    assert validar.erros("catalogo", cat) == [] and " F01.1 " in txt and " M01.1 " in txt
