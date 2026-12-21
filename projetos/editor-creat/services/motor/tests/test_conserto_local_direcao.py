"""A direção escolhe o conserto local quando a conferência reprova (28/11): sem cérebro, sem custo, só o que falhou."""
import json
import pathlib

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import banco, config, worker
from motor.etapas.qa import cobertura_sintonia as CS

DADOS = pathlib.Path(__file__).parent / "dados"


def _dado(nome: str):
    """Dado real da V12 (Bastidores, 21 vídeos). Fica fora do git (dados/ no .gitignore): num checkout limpo o teste pula,
    com o motivo, em vez de quebrar com FileNotFoundError (revisão 03/12)."""
    import pytest
    f = DADOS / nome
    if not f.is_file():
        pytest.skip(f"sem tests/dados/{nome}: dado real da V12 fora do git (.gitignore dados/); roda onde o arquivo existe")
    return json.loads(f.read_text(encoding="utf-8"))


def _arm():
    from motor.api.direcao import _armazem
    return _armazem(config.carregar())


def _sql(q, *a):
    k = con()
    try:
        return [dict(r) for r in k.execute(q, a)]
    finally:
        k.close()


def _projeto_reprovado(c, so=("cobertura_sintonia",), seguidos=0):
    pid = novo_projeto(c, estado="dirigindo", versoes=[("v1", "reprovada_qa")])
    edl = _dado("bastidor21_v12_edl.json")
    qa = _dado("bastidor21_v12_qa.json")
    qa["checagens"] = [x for x in qa["checagens"] if x["id"] in so]
    edl["projeto"] = pid
    edl["origem"]["versao"] = "v1"
    if seguidos:
        edl["origem"]["conserto_local"] = {"seguidos": seguidos}
    arm = _arm()
    arm.gravar_json(f"projetos/{pid}/catalogo.json", {"projeto": pid, "clipes": []})
    arm.gravar_texto(f"projetos/{pid}/catalogo.txt", "catalogo")
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel"})
    arm.gravar_json(f"projetos/{pid}/direcao_1.json", {"conceito": "x", "blocos": []})
    arm.gravar_json(f"projetos/{pid}/direcoes.json", {"por_entrada": {}, "ultima": 1})
    arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
    k = con()
    banco.enfileirar(k, "direcao", pid, entrada={"corrigir_qa": qa, "versao_anterior": "v1"})
    k.close()
    return pid, edl


def test_reprovacao_de_cobertura_vira_versao_nova_sem_chamar_o_cerebro(app_conversa, monkeypatch):
    import motor.provedores as P
    chamadas = []
    real = P.provedor
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg=None: chamadas.append(tipo) or (real(tipo, cfg) if cfg is not None else real(tipo)))
    with app_conversa() as c:
        pid, edl = _projeto_reprovado(c)
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        assert "cerebro" not in chamadas
        arm = _arm()
        v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
        assert v2["origem"]["cerebro"] == "conserto_local" and v2["origem"]["conserto_local"]["seguidos"] == 1
        # 15/12 (onda 3): o apoio FICA (o conserto rápido não troca pelo plano de quem fala); o que não ressincroniza vai como restante
        assert {p["id"] for p in v2["planos"]} == {p["id"] for p in edl["planos"]}
        assert "cobertura_sintonia" in v2["origem"]["conserto_local"]["restantes"] or \
            not CS.coberturas(v2["planos"], v2["voz"]).keys() & {"P00", "P17", "P25", "P34", "P35", "P37", "P38", "P42"}
        assert v2["voz"] == edl["voz"] and v2["duracao"] == edl["duracao"]
        assert arm.ler_json(f"projetos/{pid}/uso_2.json")["total"]["custo_usd"] == 0
        assert arm.ler_json(f"projetos/{pid}/direcao_2.json") == arm.ler_json(f"projetos/{pid}/direcao_1.json")
        assert arm.ler_json(f"projetos/{pid}/direcoes.json")["ultima"] == 2
        assert {r["id"]: r["estado"] for r in _sql("SELECT id, estado FROM versoes WHERE projeto=?", pid)}["v2"] == "montando"
        assert [j["etapa"] for j in _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == ["montagem"]


def test_conserto_seguido_duas_vezes_deixa_a_direcao_normal_assumir(app_conversa, monkeypatch):
    import motor.provedores as P
    chamadas = []
    real = P.provedor
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg=None: chamadas.append(tipo) or (real(tipo, cfg) if cfg is not None else real(tipo)))
    with app_conversa() as c:
        pid, _ = _projeto_reprovado(c, seguidos=8)
        worker.main(["--ate-ocioso", "--etapas", "direcao"])
        assert "cerebro" in chamadas, "com 2 consertos seguidos o diretor assume (cai em erro no cérebro de teste, e tudo bem)"
        assert not _arm().existe(f"saidas/{pid}/v2/edl.json") or _arm().ler_json(f"saidas/{pid}/v2/edl.json")["origem"].get("cerebro") != "conserto_local"


def test_rota_consertar_enfileira_a_direcao_com_o_relatorio_da_conferencia(app_conversa):
    with app_conversa() as c:
        pid, _ = _projeto_reprovado(c)
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        k.close()
        qa = _dado("bastidor21_v12_qa.json")
        _arm().gravar_json(f"saidas/{pid}/v1/qa.json", qa)
        assert c.post(f"/v1/projetos/{pid}/versoes/v9/consertar").status_code == 404          # versão que não existe
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and r.json() == {"consertando": True, "versao": "v1"}
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/consertar").status_code == 409          # já está trabalhando
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        assert _arm().ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] == "conserto_local"


def test_rota_edl_cria_versao_nova_e_vai_direto_para_a_montagem(app_conversa):
    """29/11: o EDL consertado fora (mesma régua da conferência) entra como versão nova, sem diretor nem crédito."""
    with app_conversa() as c:
        pid, edl = _projeto_reprovado(c)
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        k.close()
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/edl", json={"edl": {"x": 1}}).status_code == 422
        assert c.post(f"/v1/projetos/{pid}/versoes/v7/edl", json={"edl": edl}).status_code == 404
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/edl", json={"edl": edl})
        assert r.status_code == 202 and r.json() == {"versao": "v2", "de": "v1"}
        arm = _arm()
        assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["voz"] == edl["voz"]
        assert arm.ler_json(f"projetos/{pid}/uso_2.json")["total"]["custo_usd"] == 0
        assert [j["etapa"] for j in _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == ["montagem"]
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/edl", json={"edl": edl}).status_code == 409   # já está montando


def test_relatorio_do_portao_de_regua_antiga_e_conferido_de_novo_antes_do_conserto(app_conversa, monkeypatch):
    """21/12 (açougue): a tentativa segurada por uma régua antiga é ouvida de novo; o conserto age no relatório de hoje."""
    from motor.etapas import conserto_local as CL
    from motor.etapas import direcao as DIR
    from motor.etapas import prevoo
    vistos, ouvidas = [], []
    rel = {"aprovado": False, "checagens": [{"id": "quadros_pretos", "ok": False, "bloqueia": True, "detalhe": "de hoje"}], "notas": [], "tempo_s": 1}
    monkeypatch.setattr(prevoo, "portao", lambda edl, *a, **k: ouvidas.append(1) or rel)
    monkeypatch.setattr(CL, "como_o_portao_ouviu", lambda edl, *a: edl)

    def consertar(edl, qa, **k):
        import copy
        vistos.append([x["detalhe"] for x in qa["checagens"]])
        n = copy.deepcopy(edl)
        n["duracao"] = round(n["duracao"] - 0.001, 4)
        return n, ["preto coberto"], []
    monkeypatch.setattr(CL, "consertar", consertar)
    with app_conversa() as c:
        pid, edl = _projeto_reprovado(c)
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        k.execute("UPDATE versoes SET estado='tentativa_reprovada' WHERE projeto=?", (pid,))
        k.commit()
        k.close()
        arm = _arm()
        antiga = {**_dado("bastidor21_v12_qa.json"), "portao": True, "regua": "2026-12-16-onda8"}
        arm.gravar_json(f"saidas/{pid}/v1/qa.json", antiga)
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/consertar").status_code == 202
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        assert ouvidas == [1] and vistos == [["de hoje"]]
        assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["conserto_local"]["feitos"] == ["preto coberto"]
        # relatório da régua de hoje: não ouve de novo
        assert DIR._portao_de_hoje(None, {}, {"portao": True, "regua": prevoo._regua()}, None)[1] is False


def test_tentativa_que_passa_na_regua_de_hoje_segue_para_a_montagem(app_conversa, monkeypatch):
    from motor.etapas import conserto_local as CL
    from motor.etapas import direcao as DIR
    from motor.etapas import prevoo
    monkeypatch.setattr(prevoo, "portao", lambda edl, *a, **k: {"aprovado": True, "checagens": [], "notas": [], "tempo_s": 1})
    monkeypatch.setattr(CL, "como_o_portao_ouviu", lambda edl, *a: edl)
    monkeypatch.setattr(CL, "consertar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("nada a consertar")))
    with app_conversa() as c:
        pid, edl = _projeto_reprovado(c)
        arm = _arm()
        qa = {**_dado("bastidor21_v12_qa.json"), "portao": True, "regua": "antiga"}
        arm.gravar_json(f"saidas/{pid}/v1/qa.json", qa)
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
        assert v2["origem"]["conserto_local"]["feitos"] == [DIR.PASSOU_HOJE] and v2["voz"] == edl["voz"]
