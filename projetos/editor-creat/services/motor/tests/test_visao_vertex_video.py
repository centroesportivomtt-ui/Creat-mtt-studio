"""Visão Vertex com VÍDEO E ÁUDIO (01/12): blocos de 2 a 5 min, proxy pelo ffmpeg, tempo do bloco -> tempo da fonte, resolução alta
nos closes e queda para os quadros. Nenhum teste chama a API: `CerebroGemini._gerar` é trocado por uma resposta fixa."""
import json
import shutil
import subprocess

import pytest
import validar
from b_sintetico import analise

from motor.cerebro import gemini_vertex as G
from motor.etapas import catalogo
from motor.provedores import visao_vertex as VV

FFMPEG = shutil.which("ffmpeg") is not None


def _resposta(momentos):
    return json.dumps({"resumo": "Marcos no supermercado", "pessoas": "Marcos", "camera": "estável, plano médio",
                       "serve_para": "fala base", "momentos": momentos})


def _uso(custo=0.02):
    return {"entrada": 20000, "saida": 3000, "custo_usd": custo, "modelo": "gemini-3.1-pro-preview"}


@pytest.fixture(scope="module")
def video_curto(tmp_path_factory):
    """300 s sintéticos (imagem de teste + tom) em 160x284 a 4 fps: vira 2 blocos de 150 s."""
    if not FFMPEG:
        pytest.skip("sem ffmpeg")
    p = tmp_path_factory.mktemp("vv") / "fonte.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x284:rate=4:duration=300",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=300", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "40",
                    "-c:a", "aac", "-b:a", "24k", "-shortest", str(p)], check=True)
    return p


def _ctx(video, dur=300.0, quadros=None, sinais=None):
    return {"midia": {"duracao": dur, "tem_video": True},
            "transcricao": {"segmentos": [{"s": 10.0, "e": 14.0, "texto": "esse shake é o melhor"},
                                          {"s": 160.0, "e": 165.0, "texto": "olha o sachê da Bold"}]},
            "sinais": sinais or {"rostos": [], "tremor": {"trechos": []}}, "picos": [], "quadros": quadros or [], "video": video}


# ---------------- peças puras ----------------
def test_visao_vertex_blocos_de_2_a_5_minutos():
    b = VV.blocos([(0.0, "a.mp4")], 600.0)
    assert len(b) == 3 and all(abs((t1 - t0) - 200) < 0.01 for t0, t1, _, _ in b) and b[-1][1] == 600.0
    assert len(VV.blocos([(0.0, "a.mp4")], 90.0)) == 1                       # curto: um bloco só
    for dur in (130, 299, 301, 1000, 2700):
        assert all(VV.BLOCO_MIN_S - 0.01 <= t1 - t0 <= VV.BLOCO_MAX_S + 0.01 for t0, t1, _, _ in VV.blocos([(0.0, "a")], float(dur)))
    # arquivo em trechos: bloco nunca atravessa dois arquivos e guarda o início do trecho
    t = VV.blocos([(0.0, "t1.mov"), (250.0, "t2.mov")], 400.0)
    assert [(x[2], x[3]) for x in t] == [("t1.mov", 0.0), ("t2.mov", 250.0)] and t[1][:2] == (250.0, 400.0)


def test_visao_vertex_tempo_do_bloco_vira_tempo_da_fonte():
    ms = [{"t0": 2, "t1": 5.5, "tipo": "produto"}, {"t0": "01:05", "t1": "1:10.5", "tipo": "fala_dono"}, {"t0": 140, "t1": 999, "tipo": "broll"}]
    out = VV.para_fonte(ms, 300.0, 450.0)
    assert [(m["t0"], m["t1"]) for m in out] == [(302.0, 305.5), (365.0, 370.5), (440.0, 450.0)]      # soma o offset e corta no fim do bloco
    # o modelo já devolveu tempo da fonte: não soma de novo
    abs_ = VV.para_fonte([{"t0": 310, "t1": 318}, {"t0": 400, "t1": 404}], 300.0, 450.0)
    assert [(m["t0"], m["t1"]) for m in abs_] == [(310.0, 318.0), (400.0, 404.0)]
    assert VV.para_fonte([{"t0": "x", "t1": 3}, "lixo"], 0.0, 100.0) == []


def test_visao_vertex_resolucao_alta_nos_closes(monkeypatch):
    monkeypatch.delenv("EDITOR_VISAO_RESOLUCAO", raising=False)
    close = {"rostos": [{"t": float(t), "caixas": [[0.3, 0.2, 0.4, 0.22, 0.9]]} for t in range(0, 60, 6)]}
    longe = {"rostos": [{"t": float(t), "caixas": [[0.4, 0.2, 0.1, 0.06, 0.9]]} for t in range(0, 60, 6)]}
    assert VV.resolucao(close, 0, 60) == VV.RES_ALTA and VV.resolucao(longe, 0, 60) == VV.RES_MEDIA
    assert VV.resolucao({}, 0, 60) == VV.RES_MEDIA
    assert VV.resolucao({"telas": [{"t0": 30, "t1": 40, "caixa": [0, 0, 1, 1]}]}, 0, 60) == VV.RES_ALTA
    monkeypatch.setenv("EDITOR_VISAO_RESOLUCAO", "alta")
    assert VV.resolucao(longe, 0, 60) == VV.RES_ALTA


def test_visao_vertex_fontes_video_com_e_sem_trechos(tmp_path):
    ing = {"arquivo": {"chave": "entrada/p/a.mov"}, "derivados": {}}
    assert VV.fontes_video(lambda k: tmp_path / k, ing) == [(0.0, tmp_path / "entrada/p/a.mov")]
    ing["derivados"]["trechos"] = [{"chave": "t/1.mov", "ini": 0}, {"chave": "t/2.mov", "ini": 250.5}]
    assert [x[0] for x in VV.fontes_video(lambda k: tmp_path / k, ing)] == [0.0, 250.5]


# ---------------- descrever com vídeo (API trocada por fixture) ----------------
def test_visao_vertex_manda_video_com_audio_e_soma_offset(monkeypatch, video_curto):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.delenv("EDITOR_VISAO_RESOLUCAO", raising=False)
    pedidos = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        pedidos.append((sistema, partes))
        return _resposta([{"t0": 10.0, "t1": 14.5, "tipo": "fala_dono", "desc": "Marcos fala para a câmera segurando shake",
                           "nota": 5, "emocao": "AUGE: empolgação·energia 5·ri alto e aponta o copo"}]), _uso()
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    close = {"rostos": [{"t": float(t), "caixas": [[0.3, 0.2, 0.4, 0.22, 0.9]]} for t in range(0, 150, 6)], "tremor": {"trechos": []}}
    v = VV.VisaoVertex(None)
    out = v.descrever(None, [], _ctx([(0.0, video_curto)], sinais=close))
    assert len(pedidos) == 2                                                       # 300 s = 2 blocos de 150 s
    sistema, partes = pedidos[0]
    assert sistema == VV.INSTRUCAO_VIDEO and isinstance(partes[0], dict)             # vídeo antes do texto
    assert partes[0]["inline_data"]["mime_type"] == "video/mp4" and len(partes[0]["inline_data"]["data"]) > 1000
    assert partes[0]["media_resolution"] == {"level": VV.RES_ALTA}                   # bloco 1 é close
    assert pedidos[1][1][0]["media_resolution"] == {"level": VV.RES_MEDIA}           # bloco 2 sem rosto
    assert " 10.0-14.0 esse shake" in partes[1] and " 10.0-15.0 olha o sachê" in pedidos[1][1][1]   # transcrição no relógio do bloco
    # o proxy tem áudio: o modelo OUVE a fala
    assert [(m["t0"], m["t1"]) for m in out["momentos"]] == [(10.0, 14.5), (160.0, 164.5)]
    assert out["provedor"] == "vertex" and out["momentos"][0]["emocao"].startswith("AUGE: empolgação·energia 5")
    assert v.ultimo_uso["modo"] == "video" and v.ultimo_uso["custo_usd"] == 0.04 and v.ultimo_uso["segundos_video"] == 300.0
    assert v.ultimo_uso["resolucoes"] == ["alta", "media"]


def test_visao_vertex_proxy_tem_audio_e_tamanho_pequeno(tmp_path, video_curto):
    p = VV.proxy(video_curto, 0.0, 20.0, 50.0, tmp_path / "b.mp4", 480)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(p)],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    assert {s["codec_type"] for s in d["streams"]} == {"video", "audio"} and abs(float(d["format"]["duration"]) - 30.0) < 0.6


def test_visao_vertex_400_na_resolucao_tenta_sem_ela(monkeypatch, video_curto):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    vistos = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        vistos.append("media_resolution" in partes[0])
        if "media_resolution" in partes[0]:
            raise RuntimeError("Gemini HTTP 400 (gemini-x): Invalid JSON payload, unknown name media_resolution")
        return _resposta([{"t0": 1, "t1": 4, "tipo": "broll", "desc": "gôndola", "nota": 3, "emocao": "neutro·energia 1·silêncio"}]), _uso()
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    v = VV.VisaoVertex(None)
    out = v.descrever(None, [], _ctx([(0.0, video_curto)], dur=120.0))
    assert vistos == [True, False] and out["momentos"][0]["t0"] == 1.0 and v.ultimo_uso["modo"] == "video"


def test_visao_vertex_bloco_que_falha_cai_nos_quadros(monkeypatch, video_curto, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    jpg = tmp_path / "q.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    quadros = [(float(t), jpg) for t in range(0, 300, 6)]
    chamadas = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        video = isinstance(partes[0], dict) and partes[0].get("inline_data", {}).get("mime_type") == "video/mp4"
        chamadas.append("video" if video else "quadros")
        if video and len([c for c in chamadas if c == "video"]) == 2:
            raise RuntimeError("Gemini HTTP 413: request too large")            # segundo bloco recusado
        t = 3.0 if video else 200.0                                                # quadros devolvem tempo do ARQUIVO
        return _resposta([{"t0": t, "t1": t + 4, "tipo": "produto", "desc": "sachê da Bold", "nota": 4, "emocao": "neutro·energia 2·mostra"}]), _uso(0.01)
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    v = VV.VisaoVertex(None)
    out = v.descrever(None, [], _ctx([(0.0, video_curto)], quadros=quadros))
    assert chamadas == ["video", "video", "quadros"]
    assert [m["t0"] for m in out["momentos"]] == [3.0, 200.0] and v.ultimo_uso["modo"] == "misto"
    assert v.ultimo_uso["blocos"] == ["video", "quadros"]


def test_visao_vertex_proxy_grande_demais_cai_nos_quadros(monkeypatch, video_curto, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setattr(VV, "LIMITE_BLOCO_MB", 0.0001)
    jpg = tmp_path / "q.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    sistemas = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        sistemas.append(sistema)
        return _resposta([{"t0": 30, "t1": 33, "tipo": "broll", "desc": "corredor", "nota": 3, "emocao": "neutro·energia 1·calmo"}]), _uso()
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    v = VV.VisaoVertex(None)
    out = v.descrever(None, [], _ctx([(0.0, video_curto)], dur=120.0, quadros=[(float(t), jpg) for t in range(0, 120, 6)]))
    assert sistemas == [VV.INSTRUCAO] and out["momentos"][0]["t0"] == 30.0 and v.ultimo_uso["modo"] == "quadros"


def test_visao_vertex_sem_video_usa_quadros_e_tudo_falhando_vira_heuristica(monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")

    def quebra(self, *a, **k):
        raise RuntimeError("Gemini não respondeu")
    monkeypatch.setattr(G.CerebroGemini, "_gerar", quebra)
    jpg = tmp_path / "q.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    a = analise(dur=30.0)
    a["sinais"]["cenas"][0]["luz"] = 0.5
    ctx = {"midia": a["midia"], "transcricao": a["transcricao"], "sinais": a["sinais"], "picos": [], "fala_pct": 0.5,
           "quadros": [(0.0, jpg)], "video": lambda: [(0.0, tmp_path / "nao_existe.mov")]}
    out = VV.VisaoVertex(None).descrever(None, [], ctx)
    assert out["provedor"] == "local"                                              # a leitura nunca para por causa da visão


def test_visao_vertex_saida_entra_no_schema_e_no_catalogo(monkeypatch, video_curto):
    """A análise com provedor 'vertex' passa no analise.schema.json e o catálogo mostra o momento no tempo da FONTE com a vibe."""
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setattr(G.CerebroGemini, "_gerar", lambda self, s, p, max_saida=0, json_saida=True, **_: (_resposta(
        [{"t0": 12.0, "t1": 16.0, "tipo": "produto", "desc": "Marcos ergue o shake Super Coffee para a câmera", "nota": 5,
          "emocao": "AUGE: orgulho·energia 4·sorri e aponta"}]), _uso()))
    a = analise(dur=300.0)
    a["visao"] = VV.VisaoVertex(None).descrever(None, [], _ctx([(0.0, video_curto)]))
    assert not validar.erros("analise", a)
    _, txt = catalogo.montar([a], {"texto": "reel"}, "p_t")
    # 22/12: AUGE pede dois sinais de acordo; esta análise não tem som medido, então o rótulo cai e o texto avisa «auge?»
    assert " M01.2 162-166 produto n5 Marcos ergue o shake Super Coffee para a câmera ♥orgulho·energia 4·sorri e aponta auge?" in txt
