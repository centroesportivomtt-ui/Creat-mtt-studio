"""Trilha original por IA (Lyria): pedido montado da direção, rotas por credencial, resposta das 3 APIs, registro `gerada_ia`.
Sem rede: o transporte (`_post`) é trocado por respostas gravadas no formato da documentação (01/12/2026)."""
import base64
import io
import json
import urllib.error

import numpy as np
import pytest

from motor import biblioteca as B
from motor import config
from motor.provedores import musica_lyria as L

VARS = ("EDITOR_VERTEX_PROJETO", "EDITOR_VERTEX_TOKEN", "GEMINI_API_KEY", "EDITOR_VERTEX_KEY")


@pytest.fixture(autouse=True)
def _sem_credencial(monkeypatch):
    for n in VARS:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(L, "_tem_google_auth", lambda: False)
    monkeypatch.setattr(L.time, "sleep", lambda s: None)


def _wav_batida(bpm=110.0, dur=20.0, sr=48000) -> bytes:
    import soundfile as sf
    x = np.zeros(int(dur * sr), np.float32)
    t = np.arange(int(0.05 * sr)) / sr
    clique = (np.sin(2 * np.pi * 110 * t) * np.exp(-t * 60)).astype(np.float32)
    k = 0.2
    while k + 0.05 < dur:
        i = int(k * sr)
        x[i:i + len(clique)] += clique
        k += 60.0 / bpm
    x += 0.05 * np.sin(2 * np.pi * 220 * np.arange(len(x)) / sr).astype(np.float32)
    b = io.BytesIO()
    sf.write(b, np.stack([x, x], 1), sr, format="WAV")
    return b.getvalue()


def _http(code, msg="erro"):
    return urllib.error.HTTPError("https://x", code, msg, {}, io.BytesIO(json.dumps({"error": {"message": msg}}).encode()))


def test_prompt_sai_da_direcao_com_bpm_duracao_e_curva():
    p = L.montar_prompt("energia e emoção", 118, 45, [2, 3, 3, 5, 4])
    assert "45-second instrumental track at 118 BPM" in p and "no vocals" in p
    assert "energetic" in p and "cinematic, emotional" in p                 # dois climas reconhecidos
    assert "[0:00 - 0:09] intro. Intensity: 4/10." in p
    assert "[0:09 - 0:27] build. Intensity: 6/10." in p                      # blocos 2 e 3 (mesma energia) viram uma parte
    assert "[0:27 - 0:36] climax, the drop hits here. Intensity: 10/10." in p
    assert "[0:45] clean final hit" in p
    simples = L.montar_prompt("clima-inventado", None, 30, None, estrutura=False)
    assert "mood: clima-inventado" in simples and "BPM" not in simples and "[" not in simples


def test_sem_credencial_nao_chama_nada(monkeypatch):
    monkeypatch.setattr(L, "_post", lambda *a, **k: pytest.fail("chamou a rede sem credencial"))
    assert L.rotas_disponiveis() == []
    with pytest.raises(L.SemRota):
        L.MusicaLyria()
    assert L.estimar()["custo_usd"] == 0.0


def test_rota_vertex_interactions_pro(monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_PROJETO", "proj-teste")
    monkeypatch.setenv("EDITOR_VERTEX_TOKEN", "ya29.falso")
    chamadas = []

    def post(url, corpo, cab):
        chamadas.append((url, corpo, cab))
        mp3 = b"ID3" + b"\x00" * 5000
        return {"id": "i1", "status": "completed", "object": "interaction", "model": L.MODELO_PRO,
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": "letra"},
                                                               {"type": "audio", "mime_type": "audio/mpeg", "data": base64.b64encode(mp3).decode()}]}]}
    monkeypatch.setattr(L, "_post", post)
    assert L.rotas_disponiveis() == ["vertex"] and L.estimar()["custo_usd"] == 0.08
    g = L.MusicaLyria().gerar("energia", 120, 30, [3, 5], destino_dir=tmp_path)
    url, corpo, cab = chamadas[0]
    assert url == "https://aiplatform.googleapis.com/v1/projects/proj-teste/locations/global/interactions"
    assert corpo["model"] == "lyria-3-pro-preview" and "120 BPM" in corpo["input"][0]["content"][0]["text"]
    assert cab == {"Authorization": "Bearer ya29.falso"}
    assert g["modelo"] == "lyria-3-pro-preview" and g["rota"] == "vertex" and g["arquivo"].endswith(".mp3") and g["custo_usd"] == 0.08


def test_rota_expressa_cai_no_lyria2_e_a_chave_vai_no_cabecalho(monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.falsa")
    urls = []

    def post(url, corpo, cab):
        urls.append(url)
        assert "key=" not in url and cab["x-goog-api-key"] == "AQ.falsa"      # nunca na URL
        if url.endswith(":generateContent"):
            raise _http(400, "model does not support generateContent")
        assert corpo["instances"][0]["prompt"].startswith("Create a 30-second") and "[" not in corpo["instances"][0]["prompt"]
        return {"predictions": [{"audioContent": base64.b64encode(_wav_batida(dur=4)).decode(), "mimeType": "audio/wav"}]}
    monkeypatch.setattr(L, "_post", post)
    g = L.MusicaLyria().gerar("calmo", 90, 60, [1, 2], destino_dir=tmp_path)
    assert [u.rsplit("/", 1)[1] for u in urls] == ["lyria-3-pro-preview:generateContent", "lyria-002:predict"]
    assert g["modelo"] == "lyria-002" and g["custo_usd"] == 0.06 and g["arquivo"].endswith(".wav")


def test_chave_recusada_nao_insiste_e_erro_junta_os_motivos(monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.falsa")
    monkeypatch.setenv("GEMINI_API_KEY", "g.falsa")
    urls = []

    def post(url, corpo, cab):
        urls.append(url)
        raise _http(401 if "aiplatform" in url else 403, "API key not valid")
    monkeypatch.setattr(L, "_post", post)
    with pytest.raises(RuntimeError, match="gemini_api: HTTP 403.*expressa: HTTP 401"):
        L.MusicaLyria().gerar("energia", 120, 30, destino_dir=tmp_path)
    assert len(urls) == 2                                          # 401 na expressa não tenta o lyria-002


def test_erro_passageiro_tenta_de_novo(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "g.falsa")
    n = {"i": 0}

    def post(url, corpo, cab):
        n["i"] += 1
        if n["i"] == 1:
            raise _http(503, "ocupado")
        assert cab["Api-Revision"] and corpo["model"] == "lyria-3.5"
        return {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": base64.b64encode(b"\x00" * 3000).decode(),
                                                                "mime_type": "audio/wav"}]}]}
    monkeypatch.setattr(L, "_post", post)
    g = L.MusicaLyria().gerar("luxo", 100, 40, destino_dir=tmp_path)
    assert n["i"] == 2 and g["rota"] == "gemini_api"


def test_gerar_e_registrar_entra_na_biblioteca_como_gerada_ia(monkeypatch, tmp_path, dados):
    from motor.provedores import armazenamento_de
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.falsa")

    def post(url, corpo, cab):
        if url.endswith(":generateContent"):
            raise _http(404, "not found")
        return {"predictions": [{"audioContent": base64.b64encode(_wav_batida(bpm=110, dur=20)).decode(), "mimeType": "audio/wav"}]}
    monkeypatch.setattr(L, "_post", post)
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    item = L.gerar_e_registrar(cfg, arm, clima="energia", bpm=110, duracao_s=20, curva=[2, 4], projeto="p1")
    assert item["licenca"]["tipo"] == "gerada_ia" and B.problema_licenca(item["licenca"]) is None
    assert "lyria-002" in item["licenca"]["fonte"] and item["licenca"]["termos_url"].startswith("https://")
    assert item["geracao"]["modelo"] == "lyria-002" and item["geracao"]["custo_usd"] == 0.06 and item["geracao"]["bpm_alvo"] == 110
    assert item["bpm"] == pytest.approx(110, rel=0.03) and item["clima"] == "energia" and arm.existe(item["chave"])
    ok, fora = B.trilhas_validas(cfg, arm)
    assert [t["id"] for t in ok] == [item["id"]] and not fora
    assert B.listar(cfg, arm)["trilhas"][0]["geracao"]["rota"] == "expressa"
    from motor.cerebro import gastos
    linhas = gastos.ler(cfg)
    assert linhas and linhas[-1]["o_que"] == "musica_ia" and linhas[-1]["custo_usd"] == 0.06 and linhas[-1]["servico"] == "google"


def test_rota_da_api_gera_em_segundo_plano_e_recusa_sem_credencial(monkeypatch, dados):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOTOR_TOKEN", "tok-teste")
    from motor.api.app import criar
    from motor.api import biblioteca as BAPI
    monkeypatch.setattr(BAPI, "_ANDAMENTO", {})            # 22/12: a fila em andamento é do processo; outro teste deixava «Trilha boa» nela
    cli = TestClient(criar())
    cli.headers.update({"Authorization": "Bearer tok-teste"})
    corpo = {"clima": "energia", "bpm": 110, "duracao_s": 20, "curva": [2, 4]}
    r = cli.post("/v1/biblioteca/gerar", json=corpo)
    assert r.status_code == 503 and "credencial" in r.json()["detail"]
    assert cli.post("/v1/biblioteca/gerar", json={**corpo, "curva": [9]}).status_code == 422
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.falsa")

    def post(url, c, cab):
        if url.endswith(":generateContent"):
            raise _http(404, "not found")
        return {"predictions": [{"audioContent": base64.b64encode(_wav_batida(dur=12)).decode(), "mimeType": "audio/wav"}]}
    monkeypatch.setattr(L, "_post", post)
    import threading
    feitos = []
    orig = threading.Thread

    class Sincrono(orig):
        def start(self):
            self.run()
            feitos.append(1)
    monkeypatch.setattr(threading, "Thread", Sincrono)
    r = cli.post("/v1/biblioteca/gerar", json=corpo)
    assert r.status_code == 202 and r.json()["estimativa"]["rota"] == "expressa" and feitos
    lista = cli.get("/v1/biblioteca").json()
    assert lista["trilhas"][0]["licenca"]["tipo"] == "gerada_ia" and lista["trilhas"][0]["pode_tocar"] and not lista["andamento"]


def test_musica_por_ia_tem_teto_por_dia(monkeypatch, dados):
    """23/12: a rota paga foi aberta no site. Com o teto do dia batido, nada é gerado (nem cobrado); no dia seguinte volta."""
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOTOR_TOKEN", "tok-teste")
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.falsa")
    monkeypatch.setenv("EDITOR_MUSICA_IA_DIA", "2")
    from motor import config
    from motor.api import biblioteca as BAPI
    from motor.api.app import criar
    from motor.cerebro import gastos
    monkeypatch.setattr(BAPI, "_ANDAMENTO", {})
    pedidos = []
    monkeypatch.setattr(BAPI, "_gerar", lambda corpo, rid: pedidos.append(rid))
    cli = TestClient(criar())
    cli.headers.update({"Authorization": "Bearer tok-teste"})
    corpo = {"clima": "forró", "bpm": 110, "duracao_s": 60}
    gastos.registrar(config.carregar(), "musica_ia", {"custo_usd": 0.08, "modelo": "x"}, servico="google", quando="2020-01-01T10:00:00Z")
    gastos.registrar(config.carregar(), "musica_ia", {"custo_usd": 0.08, "modelo": "x"}, servico="google")
    assert cli.post("/v1/biblioteca/gerar", json=corpo).status_code == 202      # 1 no livro de hoje + esta
    r = cli.post("/v1/biblioteca/gerar", json=corpo)
    assert r.status_code == 429 and "limite do dia" in r.json()["detail"] and len(pedidos) <= 1


def test_ritmo_brasileiro_chega_descrito_ao_gerador():
    for clima, sinal in (("forró", "accordion"), ("piseiro", "keyboard"), ("arrocha", "Bahia"), ("samba", "cavaquinho")):
        assert sinal in L.descrever_clima(clima)


def test_audio_vem_no_campo_da_api_de_verdade():
    """23/12: o lyria-002 responde em `bytesBase64Encoded` (a documentação diz `audioContent`); 4 faixas pagas se perderam."""
    som = _wav_batida(dur=2)
    for campo in ("audioContent", "bytesBase64Encoded"):
        assert L._audio_de({"predictions": [{campo: base64.b64encode(som).decode(), "mimeType": "audio/wav"}]}) == (som, "audio/wav")
    assert L._audio_de({"predictions": [{"bytesBase64Encoded": "aGk=", "mimeType": "image/png"}]}) is None
