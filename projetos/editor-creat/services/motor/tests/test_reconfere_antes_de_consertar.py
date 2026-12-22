"""22/12 (batida, v16): reprovada por alarme falso do conferente; a régua foi corrigida, mas «consertar» partia do relatório velho,
não achava o que mexer e o filme ficava parado pedindo o dono. Agora confere de novo primeiro."""
import json
import pathlib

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


def test_versao_entregue_com_regua_nova_volta_ao_exame(app_conversa, monkeypatch):
    """22/12 (batida, v16): entregue com «sonduria» na legenda; o exame novo ouve a gravação e o conserto é grátis."""
    from motor import refazer as RF
    from motor.etapas.qa import olho_ia
    with app_conversa() as c:
        pid = _entregue(c)
        monkeypatch.setattr(olho_ia, "VERSAO", "o-nova")
        k = con()
        assert RF.porque(config.carregar(), k, pid, "conferencia", versao="v1")          # a tela não oferece isso em todo filme pronto
        k.close()
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 202 and r.json()["reconferindo"] is True
        assert [(j["etapa"], j["alvo"]) for j in _sql("SELECT etapa, alvo FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == [("qa", "v1")]
        assert _sql("SELECT estado FROM versoes WHERE projeto=?", pid)[0]["estado"] == "montada"


def test_versao_entregue_sem_regua_nova_e_recusada(app_conversa):
    with app_conversa() as c:
        pid = _entregue(c)
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/consertar")
        assert r.status_code == 409 and "nada mudou" in r.json()["detail"]
        assert _sql("SELECT estado FROM versoes WHERE projeto=?", pid)[0]["estado"] == "entregue"
        assert not _sql("SELECT 1 FROM jobs WHERE projeto=?", pid)
