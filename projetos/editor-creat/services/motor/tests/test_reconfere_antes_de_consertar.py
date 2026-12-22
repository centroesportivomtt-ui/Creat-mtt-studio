"""22/12 (batida, v16): reprovada por alarme falso do conferente; a régua foi corrigida, mas «consertar» partia do relatório velho,
não achava o que mexer e o filme ficava parado pedindo o dono. Agora confere de novo primeiro."""
import json
import pathlib
import types

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import config


def _sql(q, *a):
    k = con()
    try:
        return [dict(r) for r in k.execute(q, a).fetchall()]
    finally:
        k.close()


def _reprovado(c):
    from motor.api.direcao import _armazem
    from motor.etapas import qa as QA
    pid = novo_projeto(c)
    arm = _armazem(config.carregar())
    edl = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text())
    base = f"saidas/{pid}/v1"
    arm.gravar_json(f"{base}/edl.json", edl)
    arm.gravar_json(f"{base}/qa.json", {"aprovado": False, "checagens": [{"id": i, "ok": True} for i in QA.CHECAGENS]})
    arm.gravar_json(f"{base}/montagem.json", {})
    for nome, corpo in (("final.mp4", b"x"), ("qa.sha256", b"ab"), ("qa.chave", QA.chave_conferencia("ab", edl).encode())):
        f = pathlib.Path(arm.caminho(f"{base}/{nome}"))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(corpo)
    k = con()
    k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
    k.execute("INSERT OR REPLACE INTO versoes (projeto, id, estado, criado) VALUES (?, 'v1', 'reprovada_qa', 1)", (pid,))
    d = json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"] or "{}")
    d.update(correcoes_auto=2, barradas_portao=9, precisa_de_voce={"frase": "?"})
    k.execute("UPDATE projetos SET estado='reprovado_qa', dados=? WHERE id=?", (json.dumps(d), pid))
    k.close()
    return pid


def test_regua_nova_confere_de_novo_a_mesma_versao(app_conversa, monkeypatch):
    from motor.etapas.qa import olho_ia
    with app_conversa() as c:
        pid = _reprovado(c)
        monkeypatch.setattr(olho_ia, "VERSAO", "o-nova")
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and r.json()["reconferindo"] is True
        assert [(j["etapa"], j["alvo"]) for j in _sql("SELECT etapa, alvo FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == [("qa", "v1")]
        d = json.loads(_sql("SELECT dados FROM projetos WHERE id=?", pid)[0]["dados"])
        # reprovando de novo, o conserto grátis segue sozinho
        assert d["correcoes_auto"] == 0 and "barradas_portao" not in d and "precisa_de_voce" not in d
        assert _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]["estado"] == "conferindo"


def test_mesma_regua_e_o_conserto_de_sempre(app_conversa):
    with app_conversa() as c:
        pid = _reprovado(c)
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and "reconferindo" not in r.json()
        assert [j["etapa"] for j in _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == ["direcao"]


def _entregue(c):
    pid = _reprovado(c)
    k = con()
    k.execute("UPDATE versoes SET estado='entregue' WHERE projeto=?", (pid,))
    k.execute("UPDATE projetos SET estado='entregue' WHERE id=?", (pid,))
    k.close()
    return pid


def _estados(pid):
    return _sql("SELECT estado FROM versoes WHERE projeto=? AND id='v1'", pid)[0]["estado"], _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]["estado"]


def test_versao_entregue_com_regua_nova_e_conferida_sem_sair_do_ar(app_conversa, monkeypatch):
    """22/12 (batida, v16): entregue com «sonduria» na legenda. A versão pronta não muda de estado em momento nenhum."""
    from motor.etapas.qa import olho_ia
    with app_conversa() as c:
        pid = _entregue(c)
        monkeypatch.setattr(olho_ia, "VERSAO", "o-nova")
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and r.json()["entregue"] is True
        j = _sql("SELECT etapa, entrada FROM jobs WHERE projeto=? AND estado='pendente'", pid)
        ent = json.loads(j[0]["entrada"])
        assert [x["etapa"] for x in j] == ["direcao"] and ent.pop("rodada") and ent == {"consertar_entregue": "v1", "versao_anterior": "v1"}
        assert _estados(pid) == ("entregue", "dirigindo")
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/consertar").status_code == 409          # clique duplo
        # a conferência que quebra de vez devolve o projeto a «entregue»: o dono nunca perde o filme pronto
        from motor import pipeline
        k = con()
        job = dict(k.execute("SELECT * FROM jobs WHERE projeto=? AND etapa='direcao'", (pid,)).fetchone())
        pipeline.falha_definitiva(k, job, "RuntimeError: caiu no meio")
        k.close()
        assert _estados(pid) == ("entregue", "entregue")


def test_versao_entregue_sem_regua_nova_e_recusada(app_conversa):
    with app_conversa() as c:
        pid = _entregue(c)
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 409 and "nada mudou" in r.json()["detail"]
        assert _estados(pid) == ("entregue", "entregue") and not _sql("SELECT 1 FROM jobs WHERE projeto=?", pid)


def _ctx(pid):
    from motor.api.direcao import _armazem
    cfg = config.carregar()
    k = con()
    return types.SimpleNamespace(projeto=pid, cfg=cfg, con=k, job={"entrada": {}}, alvo=None, progresso=lambda *a, **kw: None), _armazem(cfg), k


def test_legenda_certa_volta_a_entregue_e_errada_vira_versao_nova(app_conversa, monkeypatch):
    from motor import pipeline
    from motor.etapas import direcao as D
    from motor.etapas.qa import legenda_palavras as LP
    with app_conversa() as c:
        pid = _entregue(c)
        ctx, arm, k = _ctx(pid)
        cor = {"consertar_entregue": "v1", "versao_anterior": "v1", "pedidos": []}
        # sem ouvir a gravação inteira, ninguém diz ao dono que a legenda está certa
        for valor in (None, {"ouvido": {}}, {"ouvido": {"fontes": 0, "ouvidas": 0}}, {"ouvido": {"fontes": 3, "ouvidas": 2}}):
            monkeypatch.setattr(LP, "checar", lambda c, valor=valor: {"ok": True, "valor": valor})
            saida = D.consertar_entregue(ctx, arm, {"por_entrada": {}, "ultima": 1}, "ch", cor)
            assert saida["sem_versao"] and saida["estado_projeto"] == "entregue" and "Não consegui ouvir" in saida["mensagem"]
        monkeypatch.setattr(LP, "checar", lambda c: {"ok": True, "valor": {"ouvido": {"fontes": 3, "ouvidas": 3}}})
        saida = D.consertar_entregue(ctx, arm, {"por_entrada": {}, "ultima": 1}, "ch", cor)
        assert saida["sem_versao"] and saida["estado_projeto"] == "entregue" and "a legenda está certa" in saida["mensagem"]
        k.execute("UPDATE projetos SET estado='dirigindo' WHERE id=?", (pid,))
        pipeline.depois(k, {"etapa": "direcao", "projeto": pid, "alvo": "-", "entrada": {}}, saida)
        assert _estados(pid) == ("entregue", "entregue")
        visto = {}

        def conserta(edl, qa, **kw):
            visto["qa"] = qa
            novo = json.loads(json.dumps(edl))
            novo["legendas"]["palavras"][0][2] = "Certa"
            return novo, ["legenda refeita"], []
        from motor.etapas import conserto_local
        monkeypatch.setattr(conserto_local, "consertar", conserta)
        monkeypatch.setattr(LP, "checar", lambda c: {"ok": False, "detalhe": "x", "valor": {"pecas": [{"peca": "B1"}]}})
        arm.gravar_json(f"projetos/{pid}/direcao_1.json", {})
        saida = D.consertar_entregue(ctx, arm, {"por_entrada": {}, "ultima": 1}, "ch", cor)
        assert [x["id"] for x in visto["qa"]["checagens"]] == ["legenda_palavras"]             # o relatório de agora, não o aprovado guardado
        assert saida["versao"] == "v2" and _estados(pid)[0] == "entregue"
        assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["legendas"]["palavras"][0][2] == "Certa"
        # sem conserto grátis: nada monta e o filme continua
        monkeypatch.setattr(conserto_local, "consertar", lambda *a, **kw: (a[0], [], ["legenda_palavras"]))
        saida = D.consertar_entregue(ctx, arm, {"por_entrada": {}, "ultima": 2}, "ch2", cor)
        assert saida["sem_versao"] and saida["estado_projeto"] == "entregue"
        k.close()


def _rodada_com_v2(c, monkeypatch, estado_v2="montando"):
    """O filme pronto (v1) sendo consertado: a v2 nasceu do conserto grátis e está na esteira, escondida."""
    from motor.etapas.qa import olho_ia
    pid = _entregue(c)
    monkeypatch.setattr(olho_ia, "VERSAO", f"o-{pid}")
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/consertar").status_code == 202
    k = con()
    k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
    k.execute("INSERT INTO versoes (projeto, id, estado, criado) VALUES (?, 'v2', ?, 2)", (pid, estado_v2))
    d = json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"])
    d["internas"] = ["v2"]
    k.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
    return pid, k


def _barra(cid="fala_cortada"):
    return {"aprovado": False, "resumo": "x", "checagens": [{"id": cid, "ok": False, "bloqueia": True, "detalhe": "x", "valor": {}}]}


def _dados(pid):
    return json.loads(_sql("SELECT dados FROM projetos WHERE id=?", pid)[0]["dados"])


def test_conserto_do_filme_pronto_que_nao_passa_volta_ao_filme_pronto(app_conversa, monkeypatch):
    """22/12 (revisão): a v2 reprovada chamava o diretor pago e, parando, o projeto ficava em «precisa de você» com o filme pronto no ar."""
    from motor import pipeline
    from motor.conversa import acoes
    with app_conversa() as c:
        pid, k = _rodada_com_v2(c, monkeypatch, "montada")
        cfg = config.carregar()
        assert "grátis" in pipeline.teto_do_filme(cfg, k, pid)                # nenhum diretor pago nesta rodada
        d = _dados(pid)
        d["correcoes_auto"], d["volta_final_de"], d["volta_mecanica_de"] = 9, "v2", "v2"          # as voltas grátis já foram usadas
        k.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
        pipeline.reprovou(k, {"etapa": "qa", "projeto": pid, "alvo": "v2"}, _barra(), onde="qa")
        assert _estados(pid) == ("entregue", "entregue") and not _sql("SELECT 1 FROM jobs WHERE projeto=?", pid)
        d = _dados(pid)
        assert "precisa_de_voce" not in d and pipeline.DO_ENTREGUE not in d
        assert _sql("SELECT estado FROM versoes WHERE projeto=? AND id='v2'", pid)[0]["estado"] == "tentativa_reprovada"
        # o dono continua mandando no filme pronto: ajuste na conversa e conferir de novo valem para a v1, não para a escondida
        assert acoes.guarda_ajuste(k, pid, "v1") is None and acoes.atual(acoes.versoes(k, pid)) == "v1"
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and _dados(pid)[pipeline.DO_ENTREGUE] == "v1"
        k.close()


def test_conserto_do_filme_pronto_que_quebra_no_meio_volta_ao_filme_pronto(app_conversa, monkeypatch):
    from motor import pipeline
    for etapa, alvo in (("montagem", "v2"), ("qa", "v2"), ("portao", "v2"), ("direcao", "-")):
        with app_conversa() as c:
            pid, k = _rodada_com_v2(c, monkeypatch)
            pipeline.falha_definitiva(k, {"id": 1, "etapa": etapa, "projeto": pid, "alvo": alvo, "entrada": {"corrigir_qa": {}}}, "RuntimeError: caiu")
            assert _estados(pid) == ("entregue", "entregue"), etapa
            assert pipeline.DO_ENTREGUE not in _dados(pid)
            k.close()


def test_correcao_sem_saida_gratis_nao_chama_o_diretor(app_conversa, monkeypatch):
    from motor import pipeline
    from motor.etapas import direcao as D
    with app_conversa() as c:
        pid, k = _rodada_com_v2(c, monkeypatch, "tentativa_reprovada")
        ctx, arm, k2 = _ctx(pid)
        arm.gravar_json(f"projetos/{pid}/catalogo.json", {"fontes": []})
        p = pathlib.Path(arm.caminho(f"projetos/{pid}/catalogo.json")).parent / "catalogo.txt"
        p.write_text("x", encoding="utf-8")
        edl = arm.ler_json(f"saidas/{pid}/v1/edl.json")
        arm.gravar_json(f"saidas/{pid}/v2/edl.json", edl)
        arm.gravar_json(f"projetos/{pid}/direcao_2.json", {})
        ctx.job = {"entrada": {"corrigir_qa": _barra(), "versao_anterior": "v2"}}

        def nunca(*a, **kw):
            raise AssertionError("chamou o diretor pago")
        monkeypatch.setattr(D, "_conserto_local", lambda *a, **kw: None)
        monkeypatch.setattr(D, "com_reserva", nunca)
        monkeypatch.setattr(D, "parar_sem_logo", lambda *a, **kw: None)
        monkeypatch.setattr(D, "diretor_repetiria", lambda *a, **kw: None)
        monkeypatch.setattr(D, "_direcao_protegida", lambda *a, **kw: False)
        saida = D.rodar(ctx)
        assert saida["sem_versao"] and saida["teto"]
        pipeline.depois(k, {"etapa": "direcao", "projeto": pid, "alvo": "-", "entrada": ctx.job["entrada"]}, saida)
        est = _estados(pid)
        assert est[0] == "entregue"
        fila = _sql("SELECT entrada FROM jobs WHERE projeto=? AND estado='pendente'", pid)
        assert est[1] == "entregue" or (fila and json.loads(fila[0]["entrada"]).get("volta_final"))      # no máximo a volta final, que é grátis
        k.close()
        k2.close()


def test_pedido_novo_do_dono_libera_o_diretor(app_conversa, monkeypatch):
    from motor import pipeline
    with app_conversa() as c:
        pid, k = _rodada_com_v2(c, monkeypatch, "tentativa_reprovada")
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "troca a palavra do meio"})
        assert r.status_code == 200, r.text
        assert pipeline.DO_ENTREGUE not in _dados(pid)
        k.close()
    with app_conversa() as c:
        pid, k = _rodada_com_v2(c, monkeypatch)
        assert c.post(f"/v1/projetos/{pid}/parar").status_code == 200
        assert pipeline.DO_ENTREGUE not in _dados(pid)
        k.close()


def test_situacao_conta_so_a_gravacao_ouvida_por_inteiro(tmp_path):
    from motor.etapas import legenda_ouvido as LO
    from motor.etapas.ouvido_cerebro import ALGO
    fala = [{"s": 0, "e": 1, "texto": "oi", "palavras": [[0, 1, "oi"]]}]
    casos = {"F1": {"segmentos": fala, "ouvido": {"algo": ALGO, "falhas": 0}}, "F2": {"segmentos": fala, "ouvido": {"algo": ALGO, "falhas": 1, "tentativas": 9}},
             "F3": {"segmentos": fala}, "F4": {"segmentos": []}}
    for f, tr in casos.items():
        (tmp_path / f).mkdir()
        (tmp_path / f / "analise.json").write_text(json.dumps({"transcricao": tr}))
    fontes = types.SimpleNamespace(audio=lambda f: tmp_path / f / "audio.wav")
    assert LO.situacao({"voz": [{"fonte": f} for f in ("F1", "F1", "F2", "F3", "F4", "F5")]}, fontes) == {"fontes": 4, "ouvidas": 1}
    assert LO.situacao({"voz": [{"fonte": "F1"}]}, fontes) == {"fontes": 1, "ouvidas": 1}
