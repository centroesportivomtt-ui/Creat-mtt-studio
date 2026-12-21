"""03/12: o dono troca o cérebro na tela Sistema (Gemini ou Claude, e o modelo do Gemini) e o editor não depende do Claude:
a direção e o olho de IA seguem a escolha; sem a chave do Claude, o olho vai de Gemini."""
from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

from motor import config
from motor.cerebro import escolha, gemini_vertex


@pytest.fixture()
def chaves(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "falsa")
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "falsa")
    monkeypatch.delenv("EDITOR_VERTEX_MODELO", raising=False)
    monkeypatch.setattr(gemini_vertex.CerebroGemini, "_melhor", None)
    return config.carregar()


def test_sem_escolha_vale_o_servidor(chaves, monkeypatch):
    monkeypatch.setenv("EDITOR_CEREBRO", "gemini")
    assert escolha.ler(chaves)["origem"] == "servidor" and escolha.cerebro_efetivo(chaves) is None


def test_escolha_grava_e_vale_para_o_provedor(chaves):
    from motor.provedores import provedor
    escolha.gravar("gemini", "gemini-4-hydrogen", chaves)
    assert escolha.ler(chaves) == {"cerebro": "gemini", "modelo": "gemini-4-hydrogen", "origem": "tela"}
    c = provedor("cerebro", chaves)
    assert c.nome == "gemini" and c.modelo == "gemini-4-hydrogen" and c.fixo
    escolha.gravar("anthropic", "", chaves)
    assert escolha.modelo_gemini(chaves) == ""


def test_automatico_comeca_no_mais_forte_da_lista(chaves):
    escolha.gravar("gemini", "", chaves)
    g = gemini_vertex.CerebroGemini(chaves)
    assert not g.fixo and g.modelo == gemini_vertex.MODELOS[0] == "gemini-4-carbon"


def test_recusa_cerebro_sem_chave_e_modelo_desconhecido(chaves, monkeypatch):
    with pytest.raises(ValueError):
        escolha.gravar("gemini", "gemini-9-inventado", chaves)
    monkeypatch.delenv("EDITOR_ANTHROPIC_KEY")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValueError):
        escolha.gravar("anthropic", "", chaves)


def test_api_le_e_troca(chaves):
    from motor.api.app import criar
    cli = TestClient(criar())
    r = cli.get("/v1/cerebro/escolha").json()
    assert {c["id"] for c in r["cerebros"]} == {"gemini", "anthropic"} and any(m["id"] == "gemini-4-argon" for m in r["modelos_gemini"])
    r = cli.put("/v1/cerebro/escolha", json={"cerebro": "gemini", "modelo": "gemini-4-argon"})
    assert r.status_code == 200 and r.json()["modelo"] == "gemini-4-argon"
    assert cli.put("/v1/cerebro/escolha", json={"cerebro": "openai"}).status_code == 422


def test_olho_de_ia_vai_de_gemini_quando_escolhido(chaves, monkeypatch):
    """A escolha da tela põe o Gemini na frente dos revisores, e ele recebe as imagens inline."""
    from motor.etapas.qa import olho_ia
    escolha.gravar("gemini", "", chaves)
    assert olho_ia.revisores(chaves)[0] == "gemini"
    escolha.gravar("anthropic", "", chaves)
    assert olho_ia.revisores(chaves)[0] == "anthropic"
    vistos = {}

    def falso(self, sistema, partes, **k):
        vistos["imagens"] = sum(1 for p in partes if isinstance(p, dict) and ("inline_data" in p or "inlineData" in p))
        return json.dumps({"ok": True}), {"modelo": self.modelo, "entrada": 10, "saida": 5, "custo_usd": 0.001}
    monkeypatch.setattr(gemini_vertex.CerebroGemini, "_gerar", falso)
    monkeypatch.setattr(olho_ia, "ESQUEMA", {"type": "object", "required": ["ok"]})
    obj, uso = olho_ia.perguntar_gemini(chaves, [b"\xff\xd8jpg1", b"\xff\xd8jpg2"], "confira")
    assert obj["ok"] is True and vistos["imagens"] == 2


def test_olho_de_ia_sem_chave_do_claude_so_o_gemini_olha(chaves, monkeypatch):
    from motor.etapas.qa import olho_ia
    monkeypatch.delenv("EDITOR_ANTHROPIC_KEY")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert olho_ia.revisores(chaves) == ["gemini"]
    assert base64


def test_claude_fable_escolhido_vira_o_modelo_da_direcao(chaves):
    from motor.provedores import provedor
    escolha.gravar("anthropic", "claude-fable-5-2", chaves)
    c = provedor("cerebro", chaves)
    assert c.nome == "anthropic" and c.cfg.modelo_direcao == "claude-fable-5-2"


def test_modelo_que_sai_do_ar_passa_para_o_proximo_da_fila(chaves, monkeypatch):
    """04/12: o Argon guardado como 'o que funciona' deu 404 e a direção travou. Agora vai para o próximo da fila."""
    import io
    import urllib.error
    escolha.gravar("gemini", "", chaves)
    gemini_vertex.CerebroGemini._melhor = "gemini-4-argon"
    pedidos = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abrir(rq, timeout=None):
        m = rq.full_url.split("/models/")[1].split(":")[0]
        pedidos.append(m)
        if m in ("gemini-4-argon", "gemini-4-carbon"):
            raise urllib.error.HTTPError(rq.full_url, 404, "nao achou", {}, io.BytesIO(b"{}"))
        return _Resp(json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {}}).encode())
    monkeypatch.setattr(gemini_vertex.urllib.request, "urlopen", abrir)
    monkeypatch.setattr(gemini_vertex.time, "sleep", lambda s: None)
    g = gemini_vertex.CerebroGemini(chaves)
    texto, uso = g._gerar(None, ["oi"], json_saida=False)
    # 09/12 (revisão): o _melhor guardado não fura mais a fila; a fila manda e quem deu 404 sai dela por tempo
    assert texto == "ok" and pedidos[:2] == ["gemini-4-carbon", "gemini-4-argon"]
    assert uso["modelo"] not in ("gemini-4-argon", "gemini-4-carbon")
    assert gemini_vertex.CerebroGemini._melhor == uso["modelo"]
    pedidos.clear()
    gemini_vertex.CerebroGemini(chaves)._gerar(None, ["oi"], json_saida=False)
    assert pedidos == [uso["modelo"]]                     # os que deram 404 não custam chamada de novo enquanto durar o prazo


def test_modelo_especializado_nao_entra_na_fila_do_cerebro(tmp_path, monkeypatch):
    """09/12: 'gemini-3.5-transcribe' instalado pela aba Atualizações travava a direção (400 para JSON)."""
    from motor.cerebro import gemini_vertex as G
    assert not G.serve_de_cerebro("gemini-3.5-transcribe")
    assert not G.serve_de_cerebro("gemini-4-flash-lite")
    assert not G.serve_de_cerebro("gemini-3.5-flash-tts")
    assert G.serve_de_cerebro("gemini-4-carbon")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "modelos_extra.json").write_text('["gemini-3.5-transcribe", "gemini-5-pro"]')

    class Cfg:
        dados = str(tmp_path)
    fila = G.modelos(Cfg())
    assert "gemini-5-pro" in fila and "gemini-3.5-transcribe" not in fila


def test_modelo_que_recusa_o_pedido_passa_para_o_proximo(monkeypatch):
    import io
    import json
    import urllib.error
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", False, ("gemini-ruim", "gemini-4-carbon"), "gemini-ruim"
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append(rq.full_url)
        if "gemini-ruim" in rq.full_url:
            raise urllib.error.HTTPError(rq.full_url, 400, "x", {}, io.BytesIO(
                b'{"error":{"message":"Found unsupported response mime type"}}'))
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    t, u = g._gerar(None, ["oi"])
    assert u["modelo"] == "gemini-4-carbon" and len(vistos) == 2


def test_gemini_pendurado_desiste_depois_de_duas_falhas_de_rede(monkeypatch):
    """09/12: chamada que não responde não segura o projeto: 2 falhas de rede e o erro sobe (antes eram 11 tentativas de 15 min)."""
    import pytest
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", False, ("gemini-4-carbon", "gemini-4-argon"), "gemini-4-carbon"
    chamadas = []

    def abrir(rq, timeout=0):
        chamadas.append(timeout)
        raise TimeoutError("timed out")
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    with pytest.raises(RuntimeError, match="não respondeu"):
        g._gerar(None, ["oi"])
    assert len(chamadas) == G.MAX_FALHAS_REDE and chamadas[0] == G.TEMPO_CHAMADA_S


def _g_falso(monkeypatch, fila=("gemini-4-carbon", "gemini-4-argon")):
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    monkeypatch.setattr(G.CerebroGemini, "_descanso", {})
    monkeypatch.setattr(G.CerebroGemini, "_fora_do_ar", {}, raising=False)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", False, tuple(fila), fila[0]
    return G, g


def _erro_http(rq, codigo, corpo=b'{"error":{"message":"quota"}}'):
    import io
    import urllib.error
    return urllib.error.HTTPError(rq.full_url, codigo, "x", {}, io.BytesIO(corpo))


def _ok_http():
    import io
    import json
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode())


def _nome(rq):
    return rq.full_url.split("/models/")[-1].split(":")[0] if "/models/" in rq.full_url else rq.full_url.rsplit("/", 1)[-1].split(":")[0]


def test_modelo_sem_cota_passa_para_o_proximo_na_hora_e_descansa(monkeypatch):
    """09/12 (teste no ar): 429 é cota. Insistir 3 vezes em cada modelo gastava 3 min e a fila nunca chegava em quem tinha cota."""
    G, g = _g_falso(monkeypatch)
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append(_nome(rq))
        if "carbon" in rq.full_url:
            raise _erro_http(rq, 429)
        return _ok_http()
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    _, u = g._gerar(None, ["oi"])
    assert u["modelo"] == "gemini-4-argon" and vistos == ["gemini-4-carbon", "gemini-4-argon"]
    assert G.CerebroGemini._melhor == "gemini-4-argon" and "gemini-4-carbon" in G.CerebroGemini._descanso
    vistos.clear()                                         # a chamada seguinte (crítico, olho de IA) nem tenta o que descansa
    _, u = g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-argon"]


def test_fila_inteira_sem_cota_da_voltas_e_desiste_com_frase_clara(monkeypatch):
    import pytest
    G, g = _g_falso(monkeypatch, ("gemini-4-carbon", "gemini-4-argon", "gemini-3.5-flash"))
    vistos, esperas = [], []
    monkeypatch.setattr(G.time, "sleep", esperas.append)

    def abrir(rq, timeout=0):
        vistos.append(_nome(rq))
        raise _erro_http(rq, 429)
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    with pytest.raises(RuntimeError, match="sem cota"):
        g._gerar(None, ["oi"])
    assert len(vistos) == 3 * G.RODADAS_429 and set(vistos) == {"gemini-4-carbon", "gemini-4-argon", "gemini-3.5-flash"}
    assert sum(esperas) < 120                              # antes: ~210 s de espera e só 4 modelos tentados


def test_modelo_que_volta_da_cota_e_usado_de_novo(monkeypatch):
    G, g = _g_falso(monkeypatch)
    relogio = [1000.0]
    monkeypatch.setattr(G.time, "monotonic", lambda: relogio[0])
    G.CerebroGemini._descanso["gemini-4-carbon"] = relogio[0] + G.COOLDOWN_429_S
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append(_nome(rq))
        return _ok_http()
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-argon"]                    # carbon descansando: começa no seguinte
    assert G.CerebroGemini._melhor == "gemini-4-argon"
    # 09/12 (revisão): o _melhor NÃO é zerado na mão (era isso que escondia o defeito: o argon ficava na frente para sempre)
    relogio[0] += G.COOLDOWN_429_S + 1
    vistos.clear()
    g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-carbon"]                   # descanso acabou: o mais forte volta para a frente
    assert G.CerebroGemini._melhor == "gemini-4-carbon"


def test_modelo_fora_do_ar_sai_da_fila_por_tempo_e_volta(monkeypatch):
    """09/12 (revisão): 404 tira o modelo da frente por COOLDOWN_FORA_S; acabou o prazo, ele é tentado de novo (liberou?)."""
    G, g = _g_falso(monkeypatch)
    relogio = [1000.0]
    monkeypatch.setattr(G.time, "monotonic", lambda: relogio[0])
    vistos, libera = [], [False]

    def abrir(rq, timeout=0):
        vistos.append(_nome(rq))
        if "carbon" in rq.full_url and not libera[0]:
            raise _erro_http(rq, 404, b"{}")
        return _ok_http()
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-carbon", "gemini-4-argon"]
    vistos.clear()
    g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-argon"]                    # dentro do prazo: o 404 não custa chamada de novo
    relogio[0] += G.COOLDOWN_FORA_S + 1
    libera[0] = True
    vistos.clear()
    g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-carbon"]                   # o Google liberou o carbon: o editor volta a usar sozinho


def test_modelo_fixo_sem_cota_desiste_rapido_com_frase_clara(monkeypatch):
    """09/12 (revisão): com o modelo escolhido na tela Sistema, o 429 esperava o prazo inteiro (~10 min). Agora: poucas voltas."""
    import pytest
    G, g = _g_falso(monkeypatch, ("gemini-4-hydrogen",))
    g.fixo = True
    vistos, esperas = [], []
    monkeypatch.setattr(G.time, "sleep", esperas.append)

    def abrir(rq, timeout=0):
        vistos.append(_nome(rq))
        raise _erro_http(rq, 429)
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    with pytest.raises(RuntimeError, match="sem cota agora no modelo escolhido"):
        g._gerar(None, ["oi"])
    assert vistos == ["gemini-4-hydrogen"] * G.RODADAS_429 and sum(esperas) <= 60


def test_erro_5xx_tres_vezes_passa_para_o_proximo(monkeypatch):
    G, g = _g_falso(monkeypatch)
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append("carbon" if "carbon" in rq.full_url else "argon")
        if "carbon" in rq.full_url:
            raise _erro_http(rq, 503, b"{}")
        return _ok_http()
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    _, u = g._gerar(None, ["oi"])
    assert u["modelo"] == "gemini-4-argon" and vistos == ["carbon", "carbon", "carbon", "argon"]


def test_teto_da_chamada_inteira_vale_para_quem_e_opcional(monkeypatch):
    """Crítico e olho de IA passam um teto curto: a soma de tentativas e esperas não passa dele."""
    import pytest
    G, g = _g_falso(monkeypatch)
    relogio = [0.0]
    monkeypatch.setattr(G.time, "monotonic", lambda: relogio[0])
    monkeypatch.setattr(G.time, "sleep", lambda s: relogio.__setitem__(0, relogio[0] + s))
    tetos = []

    def abrir(rq, timeout=0):
        tetos.append(timeout)
        relogio[0] += 20
        raise _erro_http(rq, 503, b"{}")
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    with pytest.raises(RuntimeError, match="não respondeu"):
        g._gerar(None, ["oi"], prazo_s=60)
    assert relogio[0] <= 60 + 20 + G.ESPERA_MAX_S and max(tetos) <= 60


def test_chamada_pendurada_passa_para_o_proximo_modelo(monkeypatch):
    """Revisão de 09/12: o modelo que estoura o tempo sai da vez; o próximo da fila responde (antes repetia no mesmo e desistia)."""
    import io
    import json
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", False, ("gemini-4-carbon", "gemini-4-argon"), "gemini-4-carbon"
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append("carbon" if "carbon" in rq.full_url else "argon")
        if "carbon" in rq.full_url:
            raise TimeoutError("timed out")
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    _, u = g._gerar(None, ["oi"])
    assert u["modelo"] == "gemini-4-argon" and vistos == ["carbon", "argon"]


def test_queda_rapida_de_rede_tem_quatro_tentativas(monkeypatch):
    import io
    import json
    import urllib.error
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    esperas = []
    monkeypatch.setattr(G.time, "sleep", lambda s: esperas.append(s))
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", False, ("gemini-4-carbon",), "gemini-4-carbon"
    n = {"k": 0}

    def abrir(rq, timeout=0):
        n["k"] += 1
        if n["k"] < 3:
            raise urllib.error.URLError(ConnectionResetError("reset"))
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    _, u = g._gerar(None, ["oi"])
    assert n["k"] == 3 and esperas == [2, 4]


def test_testar_agora_confere_o_modelo_que_dirige_e_o_da_conversa(monkeypatch, tmp_path):
    """10/12: o teste do Claude usava o modelo leve e dizia "ok" mesmo se o modelo da direção (Fable) não estivesse liberado."""
    from motor import config
    from motor.api import direcao as D
    from motor.cerebro import escolha
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path))
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-ant-teste")
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    monkeypatch.setattr(escolha, "modelo_claude", lambda cfg=None: "claude-fable-5-2")
    pedidos = []

    class Msgs:
        def create(self, model, **k):
            pedidos.append(model)
            if model == "claude-fable-5-2":
                raise RuntimeError("404 model not found")
            return type("M", (), {"content": [type("B", (), {"text": "ok"})()]})()
    monkeypatch.setattr(config, "cliente_anthropic", lambda *a, **k: type("C", (), {"messages": Msgs()})())
    out = D.cerebro_teste()
    assert pedidos == ["claude-fable-5-2", config.carregar().modelo_conversa]
    assert out["claude"]["ok"] is False and "direcao" in out["claude"]["erro"] and out["claude"]["modelos"]["conversa"]["ok"]


def test_modelo_rapido_instalado_nao_passa_na_frente_dos_fortes(tmp_path):
    """21/12: o «gemini-omni-1.2-flash» da aba Atualizações ficou na frente do Carbon e dirigiu o filme do açougue."""
    from motor.cerebro import gemini_vertex as G
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "modelos_extra.json").write_text('["gemini-omni-1.2-flash", "gemini-5-pro", "gemini-4.5-flash"]')

    class Cfg:
        dados = str(tmp_path)
    fila = G.modelos(Cfg())
    # 21/12 (revisão): nenhum instalado passa na frente dos fortes conhecidos; o que não é da linha rápida vem antes do rápido
    k = G.MODELOS.index("gemini-3.8-flash")
    assert fila[:k] == G.MODELOS[:k] and fila[k] == "gemini-5-pro"
    assert fila.index("gemini-3.1-pro-preview") < fila.index("gemini-omni-1.2-flash") < fila.index("gemini-3.8-flash")
    assert fila.index("gemini-4.5-flash") < fila.index("gemini-3.8-flash") and len(set(fila)) == len(fila) == len(G.MODELOS) + 3
    assert G.ordenar_fila([]) == G.MODELOS


def test_modelo_escolhido_sem_cota_passa_a_vez_para_a_fila(monkeypatch):
    """21/12 (pedido do dono: "sem dar erro"): o modelo fixado na tela em 429 não derruba a direção; o mais forte que responde assume."""
    import io
    import json
    import urllib.error
    from motor.cerebro import gemini_vertex as G
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    monkeypatch.setattr(G.CerebroGemini, "_descanso", {})
    monkeypatch.setattr(G.CerebroGemini, "_fora_do_ar", {})
    g = G.CerebroGemini.__new__(G.CerebroGemini)
    g.chave, g.fixo, g._fila, g.modelo = "x", True, ("gemini-4-carbon", "gemini-4-argon", "gemini-3.1-pro-preview"), "gemini-4-carbon"
    vistos = []

    def abrir(rq, timeout=0):
        vistos.append(rq.full_url.split("/models/")[1].split(":")[0])
        if "3.1-pro" not in rq.full_url:
            raise urllib.error.HTTPError(rq.full_url, 429, "cota", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {}}).encode())
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    texto, uso = g._gerar(None, ["oi"], json_saida=False)
    assert texto == "ok" and uso["modelo"] == "gemini-3.1-pro-preview"
    assert vistos == ["gemini-4-carbon"] * G.RODADAS_429 + ["gemini-4-argon", "gemini-3.1-pro-preview"]
    assert g.fixo is True
    vistos.clear()
    assert g._gerar(None, ["oi"], json_saida=False)[1]["modelo"] == "gemini-3.1-pro-preview"
    assert vistos == ["gemini-3.1-pro-preview"]             # o Carbon e o Argon descansam: a fila começa em quem responde, sem espera
    monkeypatch.setattr(G.CerebroGemini, "_descanso", {})
    vistos.clear()
    g._gerar(None, ["oi"], json_saida=False)
    assert vistos[0] == "gemini-4-carbon"                   # passou o descanso: a escolha do dono é tentada de novo
    g._fila = ("gemini-4-carbon",)                          # sem ninguém na fila: o erro claro de sempre
    monkeypatch.setattr(G.CerebroGemini, "_descanso", {})
    import pytest
    with pytest.raises(RuntimeError, match="sem cota agora no modelo escolhido"):
        g._gerar(None, ["oi"], json_saida=False)
