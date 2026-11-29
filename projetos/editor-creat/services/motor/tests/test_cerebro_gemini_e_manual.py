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
    respostas = iter([_resposta('{"conceito": "um conceito comprido demais para o limite"}'), _resposta('```json\n{"conceito": "curto"}\n```')])
    chamadas = []
    monkeypatch.setattr(G.urllib.request, "urlopen", lambda rq, timeout=0: chamadas.append(rq) or next(respostas))
    d, uso = G.CerebroGemini().dirigir(sistema="s", catalogo_txt="cat", pedido_txt="p", esquema=ESQUEMA)
    assert d == {"conceito": "curto"} and uso["correcoes"] == 1 and uso["cerebro"] == "gemini" and uso["custo_usd"] > 0
    assert "key=AQ.teste" in chamadas[0].full_url and "gemini-3.1-pro-preview" in chamadas[0].full_url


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
