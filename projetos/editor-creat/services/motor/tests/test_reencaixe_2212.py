"""22/12 (p_484280532a v5): a direção paga trazia a piada e a janela, o encaixe de antes perdeu as duas, e o conserto só sabia pôr um
texto solto. A correção do resolvedor passa a valer também para a direção que já existe: encaixada de novo, de graça."""
import copy
import json

import pytest
from b_sintetico import TRILHAS, analise
from conversa_util import app_conversa, con, eventos, novo_projeto  # noqa: F401
from motor.etapas import direcao as DIR
from motor.etapas import resolvedor as RES
from test_conceito_no_filme_2212 import FALAS, base  # noqa: F401


@pytest.fixture()
def projeto(app_conversa, monkeypatch, tmp_path, base):  # noqa: F811
    from motor import banco, config, worker
    from motor.api.direcao import _armazem
    from motor.memoria.loja import Loja
    trilhas = tmp_path / "trilhas.json"
    trilhas.write_text(json.dumps(TRILHAS))
    monkeypatch.setenv("EDITOR_TRILHAS", str(trilhas))
    pagos = []
    import motor.provedores as P
    real = P.provedor
    monkeypatch.setattr(P, "provedor", lambda tipo, cfg=None: pagos.append(tipo) or (real(tipo, cfg) if cfg is not None else real(tipo)))
    c = app_conversa().__enter__()
    pid = novo_projeto(c, estado="dirigindo", versoes=[("v1", "reprovada_qa")])
    arm = _armazem(config.carregar())
    _, cat, _, d = base
    an = analise(falas=FALAS, projeto=pid)
    cat = {**cat, "projeto": pid}
    for b in d["blocos"]:
        for e in b.get("efeitos") or []:
            e["dur"] = max(1.5, float(e.get("dur") or 1.5))                     # a direção guardada já passou pelo schema
    d["itens_pedido"] = [{"id": "piada", "descricao": "PEGA MARIDO sai da boca", "efeito": "texto_objeto", "bloco": "B2"}]
    arm.gravar_json(f"projetos/{pid}/catalogo.json", cat)
    arm.gravar_texto(f"projetos/{pid}/catalogo.txt", "catalogo")
    arm.gravar_json(f"derivados/{pid}/{an['arquivo']['id']}/analise.json", an)
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel"})
    edl, prob = DIR._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert edl is not None, prob
    edl["projeto"] = pid
    # como o encaixe de antes deixava o filme
    edl["origem"].update({"versao": "v1", "cerebro": "gemini"})
    edl["origem"].pop("encaixe")
    edl["efeitos"] = []
    edl["origem"]["itens_pedido"][0].update(entrou=False, ref=None, quando=None, motivo="a fala onde ele acontece não está no filme")
    qa = {"aprovado": False, "checagens": [{"id": "pedido_atendido", "ok": False, "bloqueia": True, "detalhe": "x", "valor": {"conceito": [
        {"id": "piada", "descricao": "PEGA MARIDO sai da boca", "efeito": "texto_objeto", "estado": "nao_atendido", "motivo": "a fala onde ele acontece não está no filme"}]}}]}
    arm.gravar_json(f"projetos/{pid}/direcao_1.json", d)
    arm.gravar_json(f"projetos/{pid}/direcoes.json", {"por_entrada": {}, "ultima": 1})

    def rodar(edl_=edl, qa_=qa):
        arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl_)
        arm.gravar_json(f"saidas/{pid}/v1/qa.json", qa_)
        k = con()
        try:
            banco.enfileirar(k, "direcao", pid, entrada={"corrigir_qa": qa_, "versao_anterior": "v1"}, prioridade=1)
        finally:
            k.close()
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        return arm
    yield pid, rodar, pagos, edl, qa
    c.__exit__(None, None, None)


def test_a_direcao_ja_paga_e_encaixada_de_novo_e_a_piada_entra(projeto):
    from motor.cerebro import gastos
    from motor import config
    pid, rodar, pagos, antes, _ = projeto
    arm = rodar()
    assert "cerebro" not in pagos and not [x for x in gastos.ler(config.carregar()) if x.get("projeto") == pid]            # nem um centavo
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    o = v2["origem"]
    assert o["cerebro"] == "reencaixe" and o["de"] == "v1" and o["encaixe"] == RES.ENCAIXE and o["reencaixe"] == {"de": "v1", "correcao": False}
    pega = next(float(p[0]) for p in v2["legendas"]["palavras"] if "pega" in str(p[2]).lower())
    assert v2["efeitos"][0]["texto"] == "PEGA MARIDO" and v2["efeitos"][0]["de"] == pytest.approx(pega - 0.1, abs=0.06)
    assert DIR.itens_perdidos(antes) == ["piada"] and DIR.itens_perdidos(v2) == []
    assert [v["texto"] for v in v2["voz"]] == [v["texto"] for v in antes["voz"]]
    assert (v2.get("trilha") or {}).get("chave") == (antes.get("trilha") or {}).get("chave")                                   # a mesma música
    assert arm.ler_json(f"projetos/{pid}/uso_2.json")["total"]["custo_usd"] == 0
    msg = [e for e in eventos(pid, "etapa_progresso") if "encaixada de novo" in str(e.get("mensagem"))]
    assert msg and msg[0]["dados"]["reencaixe"]["faltavam"] == ["piada"]


def test_so_uma_vez_por_regua_e_so_quando_a_ideia_se_perdeu(projeto):
    _, _, _, edl, qa = projeto
    d = {"blocos": [{"id": "B1"}]}
    assert DIR.vale_reencaixar(edl, d, qa)
    com = lambda **k: {**edl, "origem": {**edl["origem"], **k}}                                       # noqa: E731
    assert not DIR.vale_reencaixar(com(encaixe=RES.ENCAIXE), d, qa)                                    # nasceu com a régua de hoje
    assert not DIR.vale_reencaixar(com(manual=True), d, qa) and not DIR.vale_reencaixar(com(cerebro="ajuste_direto"), d, qa)
    assert not DIR.vale_reencaixar(edl, d, {"checagens": [{"id": "zona_segura", "ok": False, "bloqueia": True}]})
    assert not DIR.vale_reencaixar(edl, None, qa) and not DIR.vale_reencaixar(com(itens_pedido=[]), d, qa)


def test_encaixe_que_nao_melhora_ou_quebra_deixa_o_caminho_de_sempre(projeto, monkeypatch):
    pid, rodar, pagos, _, _ = projeto
    monkeypatch.setattr(DIR, "_dirigir", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    arm = rodar()
    o = arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "conserto_local" and "cerebro" not in pagos                                # o conserto de graça assumiu
    assert any("sigo com o conserto" in str(e.get("mensagem")) for e in eventos(pid, "etapa_progresso"))
