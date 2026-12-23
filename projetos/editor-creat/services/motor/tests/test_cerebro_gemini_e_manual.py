"""Cérebro reserva Gemini, direção manual e giro de fonte deitada (29/11)."""
import io
import json

import pytest

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor.cerebro import gemini_vertex as G


class _Resp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _resposta(texto, entrada=100, saida=50):
    return _Resp(json.dumps({"candidates": [{"content": {"parts": [{"text": texto}]}, "finishReason": "STOP"}],
                             "usageMetadata": {"promptTokenCount": entrada, "candidatesTokenCount": saida}}).encode())


ESQUEMA = {"type": "object", "required": ["conceito"], "additionalProperties": False,
           "properties": {"conceito": {"type": "string", "maxLength": 20}}}


def test_gemini_dirige_valida_e_remenda(monkeypatch):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.delenv("EDITOR_VERTEX_MODELO", raising=False)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    respostas = iter([_resposta('{"cta": "uma chamada comprida demais para o limite"}'), _resposta('```json\n{"/cta": "curto"}\n```')])
    esquema = {"type": "object", "required": ["cta"], "additionalProperties": False, "properties": {"cta": {"type": "string", "maxLength": 20}}}
    chamadas = []
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: chamadas.append(rq) or next(respostas))
    d, uso = G.CerebroGemini().dirigir(sistema="s", catalogo_txt="cat", pedido_txt="p", esquema=esquema)
    assert d == {"cta": "curto"} and uso["correcoes"] == 1 and uso["cerebro"] == "gemini" and uso["custo_usd"] > 0
    # 21/12: a chave vai só no cabeçalho (nunca na URL, que pode aparecer em log de erro)
    assert chamadas[0].get_header("X-goog-api-key") == "AQ.teste" and "AQ.teste" not in chamadas[0].full_url
    assert G.MODELOS[0] in chamadas[0].full_url


def test_gemini_sem_chave_nao_liga(monkeypatch):
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    assert not G.disponivel()
    with pytest.raises(RuntimeError):
        G.CerebroGemini()


def test_gemini_tenta_de_novo_em_429(monkeypatch):
    import urllib.error
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    seq = iter([urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b"{}")), _resposta('{"conceito": "ok"}')])

    def abrir(rq, timeout=0):
        r = next(seq)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    assert G.CerebroGemini().dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema=ESQUEMA)[0] == {"conceito": "ok"}


def test_fonte_gira_so_quando_pedido():
    from motor.etapas.montagem.comum import Fontes
    f = Fontes({"fontes": {"C07": {"chave": "/x.mov", "rotacao": 270}, "C08": {"chave": "/y.mov", "rotacao": 0}, "C09": {"chave": "/z.mov", "rotacao": 45}}})
    assert (f.giro("C07"), f.giro("C08"), f.giro("C09"), f.giro("C99")) == (270, 0, 0, 0)


def test_rota_direcao_manual_valida_e_enfileira(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="reprovado_qa", versoes=[("v1", "reprovada_qa")])
        assert c.post(f"/v1/projetos/{pid}/direcao-manual", json={"x": 1}).status_code == 422
        assert c.post(f"/v1/projetos/{pid}/direcao-manual", json={"direcao": {"conceito": "x"}}).status_code == 422
        assert c.get(f"/v1/projetos/{pid}/catalogo").status_code == 404


def test_giro_remapeia_o_enquadre_da_fonte_deitada():
    from motor.etapas.direcao import girar_enquadres
    edl = {"planos": [{"id": "P1", "fonte": "C07", "enquadre": [[0, 1.0, 0.625, 0.295], [1, 1.02, 0.625, 0.295]]},
                      {"id": "P2", "fonte": "C08", "enquadre": [[0, 1.0, 0.5, 0.5]]}]}
    girar_enquadres(edl, "C07", 270)
    assert edl["planos"][0]["enquadre"][0] == [0, 1.0, 0.295, 0.375]     # Marcos: de cima da imagem deitada para a esquerda da girada
    assert edl["planos"][1]["enquadre"] == [[0, 1.0, 0.5, 0.5]]


def test_outro_cerebro_vai_nos_dois_sentidos(monkeypatch):
    from motor.etapas.direcao import _outro_cerebro

    class Fake:
        def __init__(self, nome):
            self.nome = nome
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    monkeypatch.delenv("EDITOR_ANTHROPIC_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert _outro_cerebro(Fake("anthropic"), None) is None and _outro_cerebro(Fake("gemini"), None) is None
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.x")
    assert _outro_cerebro(Fake("anthropic"), None).nome == "gemini"
    assert _outro_cerebro(Fake("gemini"), None) is None                  # sem chave do Claude, o Gemini não tem para onde cair
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "sk-x")
    assert _outro_cerebro(Fake("gemini"), None).nome == "anthropic"
    assert _outro_cerebro(Fake("fixture"), None) is None


def test_maior_versao_olha_a_tabela(app_conversa):
    from motor.etapas.direcao import maior_versao
    with app_conversa() as c:
        pid = novo_projeto(c, estado="reprovado_qa", versoes=[("v1", "reprovada_qa"), ("v7", "reprovada_qa"), ("v12", "entregue")])
        k = con()
        try:
            assert maior_versao(k, pid) == 12 and maior_versao(k, "p_nenhum") == 0
        finally:
            k.close()


def test_direcao_protegida_so_para_linhagem_manual(app_conversa):
    from motor.api.direcao import _armazem
    from motor.etapas.direcao import _direcao_protegida
    from motor import config
    with app_conversa() as c:
        arm = _armazem(config.carregar())
        arm.gravar_json("saidas/p_x/v3/edl.json", {"origem": {"cerebro": "direcao_manual"}})
        arm.gravar_json("saidas/p_x/v4/edl.json", {"origem": {"cerebro": "anthropic"}})
        assert _direcao_protegida(arm, "p_x", "v3") and not _direcao_protegida(arm, "p_x", "v4") and not _direcao_protegida(arm, "p_x", "v9")


def test_rota_parar_cancela_a_fila(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="montando", versoes=[("v1", "montando")])
        r = c.post(f"/v1/projetos/{pid}/parar")
        assert r.status_code == 200 and r.json()["parado"] is True


def test_gemini_cai_para_o_proximo_modelo_quando_a_conta_nao_libera(monkeypatch):
    import urllib.error
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.delenv("EDITOR_VERTEX_MODELO", raising=False)
    monkeypatch.setattr(G.CerebroGemini, "_melhor", None)
    libera = "gemini-3.1-pro-preview"
    chamadas = []

    def abrir(rq, timeout=0):
        chamadas.append(rq.full_url)
        if libera not in rq.full_url:
            raise urllib.error.HTTPError(rq.full_url, 404, "nf", {}, io.BytesIO(b"{}"))
        return _resposta('{"conceito": "ok"}')
    monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
    g = G.CerebroGemini()
    assert g.dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema=ESQUEMA)[0] == {"conceito": "ok"}
    assert g.modelo == libera and G.CerebroGemini._melhor == libera
    n = len(chamadas)
    G.CerebroGemini().dirigir(sistema="s", catalogo_txt="c", pedido_txt="p", esquema=ESQUEMA)
    assert len(chamadas) == n + 1                      # da segunda vez vai direto no modelo que respondeu


def test_gemini_modelo_fixo_por_variavel(monkeypatch):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setenv("EDITOR_VERTEX_MODELO", "gemini-3.5-flash")
    assert G.CerebroGemini().modelo == "gemini-3.5-flash"


def test_nomes_da_casa_ficam_na_legenda_mesmo_com_confianca_baixa():
    from motor.etapas import resolvedor as R
    assert {"xande", "ruan", "drako", "kal", "e", "t"} <= R.NOMES_DA_CASA
    assert R.norm("Xande,") in R.NOMES_DA_CASA and R.norm("Drako") in R.NOMES_DA_CASA


def test_visao_vertex_junta_janelas_e_normaliza(monkeypatch, tmp_path):
    from motor.provedores import visao_vertex as VV
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    jpg = tmp_path / "q.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    quadros = [(float(t), jpg) for t in range(0, 800, 6)]
    chamadas = []

    def falso(self, sistema, partes, max_saida=0, json_saida=True):
        chamadas.append(len([p for p in partes if isinstance(p, dict)]))
        return json.dumps({"resumo": "carro", "pessoas": "dois", "camera": "tremida", "serve_para": "fala",
                           "momentos": [{"t0": 1, "t1": 4, "tipo": "produto", "desc": "Xande bebe shake de chocolate no carro", "nota": 5, "emocao": ""}]}), {"entrada": 10, "saida": 5, "custo_usd": 0.01, "modelo": "m"}
    monkeypatch.setattr(G.CerebroGemini, "_gerar", falso)
    v = VV.VisaoVertex(None)
    ctx = {"midia": {"duracao": 800.0}, "transcricao": {"segmentos": [{"s": 1.0, "e": 3.0, "texto": "oi"}]}, "sinais": {}, "picos": [], "quadros": quadros}
    out = v.descrever(None, [], ctx)
    assert len(chamadas) == 3 and out["provedor"] == "vertex" and len(out["momentos"]) == 3        # 800 s = 3 janelas de 6 min
    assert out["momentos"][0]["desc"].startswith("Xande bebe shake") and v.ultimo_uso["custo_usd"] == 0.03


def test_ortografia_da_casa_corrige_cimerian():
    from motor.etapas.resolvedor import ortografia_da_casa
    assert ortografia_da_casa("Sumerian") == "Cimerian"
    assert ortografia_da_casa("Cimeria,") == "Cimerian,"
    assert ortografia_da_casa("treino") == "treino"
