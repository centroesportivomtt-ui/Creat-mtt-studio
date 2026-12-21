"""03/12: aba Atualizações (pesquisa semanal com o Gemini, instala regra e modelo novo) e três logins (projeto com dono)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from motor import config, novidades
from motor.cerebro import gemini_vertex


def _resposta(itens):
    return "Aqui está:\n" + json.dumps({"novidades": itens}, ensure_ascii=False), {"modelo": "gemini-4-argon", "custo_usd": 0.05,
                                                                                  "entrada": 10, "saida": 10, "estimado": True}


def test_pesquisa_instala_regra_e_modelo_e_desfaz(dados, monkeypatch, tmp_path):
    import shutil
    mem = tmp_path / "memoria"                                # 09/12: nunca escreve na memória versionada do editor
    shutil.copytree(config.MEMORIA, mem)
    monkeypatch.setenv("EDITOR_MEMORIA", str(mem))
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "falsa")
    monkeypatch.setattr(gemini_vertex.CerebroGemini, "_melhor", None)
    chamadas, testes = [], []

    def falso(self, sistema, partes, **k):
        chamadas.append((self.modelo, k.get("ferramentas")))
        if k.get("ferramentas"):
            return _resposta([
                {"titulo": "Corte em J", "categoria": "edicao", "o_que_e": "o som entra antes da imagem", "ganho": "fluidez",
                 "custo": "grátis", "fonte": "https://ex.com/a", "data": "2026-12-01", "aplicacao": "regra",
                 "regra_texto": "Em troca de cena com fala, o som da próxima cena entra meio segundo antes da imagem."},
                {"titulo": "Gemini 4.5 Argon", "categoria": "cerebro", "o_que_e": "modelo novo", "ganho": "direção melhor",
                 "custo": "US$ 4/M", "fonte": "https://ex.com/b", "data": "2026-12-02", "aplicacao": "modelo",
                 "modelo_id": "gemini-4.5-argon"},
                {"titulo": "Upscale X", "categoria": "imagem", "o_que_e": "upscale", "ganho": "nitidez", "custo": "US$ 1",
                 "fonte": "https://ex.com/c", "data": "2026-12-02", "aplicacao": "construir"}])
        testes.append(k)
        return ('{"ok": true, "tipo": "evento"}' if k.get("json_saida") else "ok"), {"modelo": self.modelo, "custo_usd": 0.0}
    monkeypatch.setattr(gemini_vertex.CerebroGemini, "_gerar", falso)
    cfg = config.carregar()
    assert novidades.precisa_rodar(cfg)
    rel = novidades.rodar(cfg)
    assert chamadas[0][1] == [{"googleSearch": {}}]
    regra, modelo, construir = rel["novidades"]
    assert regra["instalado"].startswith("r_auto_") and modelo["instalado"] == "modelo" and construir["instalado"] is None
    from motor.memoria.loja import Loja
    assert any(r["id"] == regra["instalado"] for r in Loja().regras())
    # 21/12: instalado entra depois dos fortes conhecidos (nunca na frente) e o teste dá folga ao raciocínio, só no modelo novo
    fila = gemini_vertex.modelos(cfg)
    assert "gemini-4.5-argon" in fila and fila.index("gemini-4.5-argon") > fila.index("gemini-3.1-pro-preview")
    assert testes and testes[0]["max_saida"] >= 2048 and testes[0]["modelo"] == "gemini-4.5-argon" and testes[0]["pensar"] is True
    assert json.loads((cfg.dados / "config" / "modelos_extra.json").read_text()) == ["gemini-4.5-argon"]
    assert novidades.remover_modelo(cfg, "gemini-4.5-argon") and "gemini-4.5-argon" not in gemini_vertex.modelos(cfg)
    assert not novidades.remover_modelo(cfg, "gemini-4.5-argon")
    assert not novidades.precisa_rodar(cfg)
    assert novidades.desfazer_regra(regra["instalado"]) and not any(r["id"] == regra["instalado"] for r in Loja().regras())
    assert not novidades.desfazer_regra("r_retencao")                 # regra da casa não se desfaz por aqui


def test_projeto_tem_dono_e_lista_por_usuario(dados):
    from motor import banco
    from motor.api.app import criar
    banco.conectar(config.carregar().banco).close()
    cli = TestClient(criar())
    a = cli.post("/v1/projetos", json={"nome": "do Ruan"}, headers={"x-editor-usuario": "ruan"}).json()["id"]
    b = cli.post("/v1/projetos", json={"nome": "do Marcos"}, headers={"x-editor-usuario": "marcos"}).json()["id"]
    c = cli.post("/v1/projetos", json={"nome": "sem cabeçalho"}).json()["id"]
    ids = lambda u: {p["id"] for p in cli.get(f"/v1/projetos?usuario={u}").json()}    # noqa: E731
    assert ids("ruan") == {a} and ids("xande") == set() and ids("marcos") >= {a, b, c}
    dono = {p["id"]: p["usuario"] for p in cli.get("/v1/projetos?usuario=marcos").json()}
    assert dono[a] == "ruan" and dono[c] == "marcos"
