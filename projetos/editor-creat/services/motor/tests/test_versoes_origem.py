"""GET /versoes diz de onde veio cada versão e o que mudou; o filme de uma versão reprovada dá para comparar na tela (09/12)."""
import json

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import config


def _arm():
    from motor.provedores import armazenamento_de
    return armazenamento_de(config.carregar())


def _gravar(arm, chave, dado):
    p = arm.caminho_local(chave)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(dado, bytes):
        p.write_bytes(dado)
    else:
        p.write_text(json.dumps(dado), encoding="utf-8")


def _edl(dur, voz, origem, trilha="biblioteca/trilhas/energia_01.mp3"):
    return {"versao": "1", "projeto": "x", "origem": origem, "duracao": dur, "planos": [{"id": "P1"}, {"id": "P2"}],
            "voz": [{"id": f"V{i}", "fonte": f, "s0": a, "s1": b, "t0": float(i), "t1": float(i) + 1, "texto": t}
                    for i, (f, a, b, t) in enumerate(voz)],
            "trilha": {"chave": trilha}, "legendas": {"palavras": [[0, 1, "oi", 0]]}, "motion": [], "fx": []}


FALAS = [("C01", 1.0, 4.0, "a gente chegou cedo"), ("C02", 10.0, 14.0, "aqui é o corredor do fundo")]


def test_versoes_trazem_origem_mudancas_e_quem_dirigiu(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "reprovada"), ("v2", "reprovada"), ("v3", "entregue"), ("v4", "montando")])
        k = con()
        try:
            k.execute("UPDATE versoes SET reprovacao=? WHERE projeto=? AND id='v1'", ("começa mais rápido", pid))
            k.execute("UPDATE versoes SET reprovacao=? WHERE projeto=? AND id='v2'", ("tira a parte do corredor", pid))
            for v, quando in (("v1", "2026-12-01T10:00:00Z"), ("v2", "2026-12-01T10:10:00Z"), ("v3", "2026-12-01T10:20:00Z"), ("v4", "2026-12-01T10:30:00Z")):
                k.execute("UPDATE versoes SET criado=? WHERE projeto=? AND id=?", (quando, pid, v))
            # o fato do banco: o dono reprovou a v1 com texto antes de a v2 nascer (é dele que sai a linhagem das versões antigas)
            k.execute("INSERT INTO eventos (projeto, ts, tipo, estado, mensagem) VALUES (?,?,?,?,?)",
                      (pid, "2026-12-01T10:05:00Z", "estado", "dirigindo", "Versão v1 reprovada (só neste projeto). Refazendo a direção."))
        finally:
            k.close()
        arm = _arm()
        # v1: primeira versão; v2: antiga (antes de 09/12, sem origem.de), nasceu do ajuste da v1 com o Claude
        _gravar(arm, f"saidas/{pid}/v1/edl.json", _edl(45.0, FALAS, {"cerebro": "gemini"}))
        _gravar(arm, f"saidas/{pid}/v2/edl.json", _edl(42.0, FALAS, {"cerebro": "anthropic"}))
        _gravar(arm, f"projetos/{pid}/uso_2.json", {"chamadas": [{"chamada": "critico", "modelo": "claude-sonnet-5-5"},
                                                                  {"modelo": "claude-opus-5-5"}]})
        # v3: responde ao ajuste da v2 (origem.pedido gravado pela direção)
        _gravar(arm, f"saidas/{pid}/v3/edl.json", _edl(38.8, FALAS[:1], {"cerebro": "gemini", "de": "v2", "pedido": "tira a parte do corredor"},
                                                        trilha="biblioteca/trilhas/calma_03.mp3"))
        _gravar(arm, f"projetos/{pid}/uso_3.json", {"chamadas": [{"modelo": "gemini-4-carbon"}]})
        # v4: conserto local copiou o EDL da v3 (com o pedido dela): o pedido não vale aqui, as mudanças são as do conserto
        _gravar(arm, f"saidas/{pid}/v4/edl.json", _edl(38.8, FALAS[:1], {
            "cerebro": "conserto_local", "de": "v2", "pedido": "tira a parte do corredor",
            "conserto_local": {"de": "v3", "feitos": ["legendas: sobem de 0,62 para 0,55 (texto fora da zona segura)"]}}))
        for v in ("v1", "v2", "v3", "v4"):
            _gravar(arm, f"saidas/{pid}/{v}/final.mp4", b"\x00" * 64)

        vs = {v["id"]: v for v in c.get(f"/v1/projetos/{pid}/versoes").json()["versoes"]}
        assert vs["v1"]["origem"] == {"de": None, "pedido": None, "cerebro": "gemini", "modelo": None, "quem": "Gemini dirigiu", "mudancas": []}
        o2 = vs["v2"]["origem"]
        assert o2["de"] == "v1" and o2["pedido"] == "começa mais rápido"            # pela ordem dos fatos: o ajuste da v1 veio antes de a v2 nascer
        assert o2["modelo"] == "claude-opus-5-5" and o2["quem"] == "Claude Opus 5.5 dirigiu"
        assert o2["mudancas"] == ["Ficou 3 s mais curto (45 → 42 s)"]
        o3 = vs["v3"]["origem"]
        assert o3["de"] == "v2" and o3["pedido"] == "tira a parte do corredor" and o3["quem"] == "Gemini 4 Carbon dirigiu"
        assert o3["mudancas"] == ["Ficou 3,2 s mais curto (42 → 38,8 s)", "Saiu a fala «aqui é o corredor do fundo»",
                                  "Música trocada: «energia 01» → «calma 03»"]
        o4 = vs["v4"]["origem"]
        # 17/12 (onda 10): `de_rotulo` é o número que o dono vê
        assert o4 == {"de": "v3", "de_rotulo": "V3", "pedido": None, "cerebro": "conserto_local", "modelo": None, "quem": "Conserto rápido, sem custo",
                      "mudancas": ["legendas: sobem de 0,62 para 0,55 (texto fora da zona segura)"]}
        # comparar: reprovada e entregue têm filme na tela; a que está montando, não
        assert vs["v2"]["comparar_video"] == f"/v1/projetos/{pid}/versoes/v2/comparar/video"
        assert vs["v3"]["comparar_video"] and vs["v4"]["comparar_video"] is None
        assert vs["v2"]["video"] is None and vs["v2"]["link"] is None                # a regra de não baixar continua


def test_video_para_comparar_so_na_tela(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, versoes=[("v1", "reprovada"), ("v2", "montando"), ("v3", "entregue")])
        arm = _arm()
        _gravar(arm, f"saidas/{pid}/v1/final.mp4", b"abcdefghij" * 10)
        _gravar(arm, f"saidas/{pid}/v2/final.mp4", b"x" * 10)
        r = c.get(f"/v1/projetos/{pid}/versoes/v1/comparar/video", headers={"range": "bytes=0-9"})
        assert r.status_code == 206 and r.content == b"abcdefghij"
        assert r.headers["cache-control"] == "no-store, private" and r.headers["content-disposition"] == "inline"
        assert c.head(f"/v1/projetos/{pid}/versoes/v1/comparar/video").headers["content-length"] == "100"
        assert c.get(f"/v1/projetos/{pid}/versoes/v2/comparar/video").status_code == 409     # sem filme para comparar ainda
        assert c.get(f"/v1/projetos/{pid}/versoes/v3/comparar/video").status_code == 410     # o arquivo não existe
        assert c.get(f"/v1/projetos/{pid}/versoes/v9/comparar/video").status_code == 404
        assert c.get(f"/v1/projetos/{pid}/versoes/v1.x/comparar/video").status_code in (404, 422)
        assert c.get(f"/v1/arquivos/saidas/{pid}/v1/final.mp4").status_code == 403           # o caminho do download segue fechado


def test_conserto_sem_mudanca_no_corte_diz_o_que_a_conferencia_pediu(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "reprovada_qa"), ("v2", "entregue")])
        k = con()
        try:
            for v, quando in (("v1", "2026-12-01T10:00:00Z"), ("v2", "2026-12-01T10:10:00Z")):
                k.execute("UPDATE versoes SET criado=? WHERE projeto=? AND id=?", (quando, pid, v))
            k.execute("INSERT INTO eventos (projeto, ts, tipo, alvo, mensagem, dados) VALUES (?,?,?,?,?,?)",
                      (pid, "2026-12-01T10:05:00Z", "qa_reprovado", "v1", "V1 não passou",
                       json.dumps({"checagens": [{"id": "lufs", "ok": False}, {"id": "formato", "ok": True}]})))
        finally:
            k.close()
        arm = _arm()
        _gravar(arm, f"saidas/{pid}/v1/edl.json", _edl(45.0, FALAS, {"cerebro": "gemini"}))
        _gravar(arm, f"saidas/{pid}/v2/edl.json", _edl(45.0, FALAS, {"cerebro": "conserto_local", "conserto_local": {"de": "v1", "feitos": []}}))
        vs = {v["id"]: v for v in c.get(f"/v1/projetos/{pid}/versoes").json()["versoes"]}
        assert vs["v2"]["origem"]["mudancas"] == ["Corrigiu o que a conferência apontou na V1: volume"]


def test_dois_marcos_da_mesma_versao_cada_versao_responde_ao_seu():
    """09/12 (revisão): a conferência reprova a V3 às 10:00 e o dono reprova a V3 às 10:05; nasce a V4 (resposta ao dono), a
    conferência reprova a V4 e nasce a V5. Antes: V4 'de V3' sem o pedido do dono e V5 'de V3' com o pedido (errado)."""
    import sqlite3
    from motor.api.versoes import _linhagem
    k = sqlite3.connect(":memory:")
    k.row_factory = sqlite3.Row
    k.execute("CREATE TABLE eventos (id INTEGER PRIMARY KEY, projeto TEXT, ts TEXT, tipo TEXT, alvo TEXT, mensagem TEXT, dados TEXT)")
    falha = json.dumps({"checagens": [{"id": "logo_100", "ok": False}]})
    for ts, tipo, alvo, msg, dados in (("2026-12-09T10:00:00Z", "qa_reprovado", "v3", "V3 não passou", falha),
                                       ("2026-12-09T10:05:00Z", "estado", None, "Versão v3 reprovada pelo dono", None),
                                       ("2026-12-09T10:10:00Z", "qa_reprovado", "v4", "V4 não passou", falha)):
        k.execute("INSERT INTO eventos (projeto, ts, tipo, alvo, mensagem, dados) VALUES ('p',?,?,?,?,?)", (ts, tipo, alvo, msg, dados))
    versoes = [{"id": "v3", "criado": "2026-12-09T09:59:00Z", "reprovacao": "tira a parte do corredor"},
               {"id": "v4", "criado": "2026-12-09T10:05:30Z"}, {"id": "v5", "criado": "2026-12-09T10:10:00Z"}]
    lin = _linhagem(k, "p", versoes)
    assert lin["v4"] == {"de": "v3", "pedido": "tira a parte do corredor", "conferencia": []}, lin
    assert lin["v5"] == {"de": "v4", "pedido": None, "conferencia": ["logo_100"]}, lin
    # empate de segundo: o pedido do dono vence a conferência
    k.execute("UPDATE eventos SET ts='2026-12-09T10:05:00Z' WHERE tipo='qa_reprovado' AND alvo='v3'")
    assert _linhagem(k, "p", versoes)["v4"]["pedido"] == "tira a parte do corredor"
