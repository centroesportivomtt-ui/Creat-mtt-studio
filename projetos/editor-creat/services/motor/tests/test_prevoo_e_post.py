"""02/12: pré-voo do EDL sem render, parada na 1a reprovação de EDL mandado de fora e legenda do post do diretor.

Medido em 02/12: uma reedição levou mais de 2 horas (cada tentativa = montagem completa de 10 a 15 min no Railway) porque a
conferência reprovava o que dava para saber antes de montar, e o conserto local queimou 10 montagens seguidas num EDL externo.
Áudio sintético (o mesmo gerador dos testes da onda 4); nada de material de cliente."""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib

import pytest

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import banco, config, pipeline, worker
from motor.etapas import entrega as ENTREGA
from motor.etapas import prevoo as PV
from motor.etapas.montagem import cortes as C
from motor.etapas.montagem.comum import Fontes
from tests.test_onda4_cortes import _edl, _fonte, _voz2

EXEMPLO = pathlib.Path(__file__).resolve().parents[3] / "packages" / "schemas" / "exemplos" / "edl.json"


def _sql(q, *a):
    k = con()
    try:
        return [dict(r) for r in k.execute(q, a)]
    finally:
        k.close()


@pytest.fixture()
def pausa_curta(tmp_path):
    """Palavra 1,0-1,6 s; a seguinte começa 160 ms depois; outra frase em 3,0 s. V1 corta no meio da palavra (fim reprovado)."""
    return _fonte(tmp_path, [(1.0, 0.6), (1.76, 0.5), (3.0, 0.6)])


# ------------------------------------------------------------------ A: cortes
def test_prevoo_lista_o_corte_e_o_ponto_que_a_montagem_escolheria(pausa_curta):
    edl = _edl(pausa_curta, _voz2())
    r = PV.conferir(copy.deepcopy(edl), Fontes(edl))
    assert [(x["id"], x["ponta"]) for x in r["cortes"]] == [("V1", "fim")]
    it = r["cortes"][0]
    assert it["motivo"] and it["fonte"] == "A" and it["s"] == pytest.approx(1.45)
    montado = copy.deepcopy(edl)                              # a montagem de verdade, com o mesmo EDL
    assert C.ajustar_edl(montado, Fontes(montado))["estado"] == "ajustado"
    assert it["montagem"]["s1"] == pytest.approx(montado["voz"][0]["s1"], abs=1e-3)
    assert it["montagem"]["anda_s"] > 0
    assert r["montagem_mexe_nos_cortes"] is True
    assert r["reacomoda"]["duracao_depois"] == pytest.approx(montado["duracao"], abs=1e-3)
    assert r["ok"] is False and r["nao_verificado"] == []


def test_prevoo_ignora_corte_confirmado_e_avisa_a_marca(pausa_curta):
    edl = _edl(pausa_curta, _voz2())
    edl["qa"]["cortes_confirmados"] = ["V1"]
    r = PV.conferir(edl, Fontes(edl))
    assert r["cortes"] == [] and r["cortes_confirmados_ignorados"] == [{"id": "V1", "ponta": "fim"}]
    edl2 = _edl(pausa_curta, _voz2())                          # marca de cortes já ajustados com esta mesma voz: a montagem não mexe
    edl2["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(edl2["voz"])}
    r2 = PV.conferir(edl2, Fontes(edl2))
    assert r2["montagem_mexe_nos_cortes"] is False and "NÃO mexe" in r2["cortes"][0]["nota"] and r2["reacomoda"] is None


def test_prevoo_fonte_ilegivel_vira_nao_verificado_sem_quebrar(pausa_curta, tmp_path):
    edl = _edl(pausa_curta, _voz2())
    edl["fontes"]["B"] = {"chave": str(tmp_path / "sumiu.wav"), "audio": str(tmp_path / "sumiu.wav"), "offset": 0.0}
    edl["voz"].append({"id": "V3", "fonte": "B", "s0": 0.0, "s1": 0.4, "t0": 1.4, "t1": 1.8, "vel": 1.0})
    r = PV.conferir(edl, Fontes(edl))
    assert [x["fonte"] for x in r["nao_verificado"]] == ["B"] and r["ok"] is False
    assert [x["id"] for x in r["cortes"]] == ["V1"]              # a fonte que dá para ouvir continua conferida
    assert r["reacomoda"] is None                               # simulação parcial não é dada como certa


# ------------------------------------------------------------------ A: linha do tempo e legenda
def _edl_tempo() -> dict:
    return {"duracao": 10.0, "fontes": {"A": {"chave": "x"}},
            "planos": [{"id": "P1", "fonte": "A", "t0": 0.0, "t1": 4.0, "s0": 0}, {"id": "P2", "fonte": "A", "t0": 4.0, "t1": 10.0, "s0": 0}],
            "voz": [{"id": "V1", "fonte": "A", "s0": 0, "s1": 2, "t0": 0.5, "t1": 2.5}, {"id": "V2", "fonte": "A", "s0": 5, "s1": 7, "t0": 3.0, "t1": 5.0}],
            "motion": [], "legendas": {"palavras": []}}


def test_linha_do_tempo_limpa_nao_acusa_nada():
    e = _edl_tempo()
    assert PV.conferir_linha_do_tempo(e) == []
    f = pathlib.Path(__file__).parent / "dados" / "bastidor21_v12_edl.json"
    if not f.is_file():                                  # dado real fora do git (dados/ no .gitignore): o sintético já passou
        pytest.skip("sem tests/dados/bastidor21_v12_edl.json: dado real da V12 fora do git; roda onde o arquivo existe")
    real = json.loads(f.read_text(encoding="utf-8"))
    assert PV.conferir_linha_do_tempo(real) == [] and PV.conferir_legenda(real)["n_fora_da_voz"] == 0   # filme real entregue


def test_linha_do_tempo_acha_buraco_sobreposicao_duracao_e_voz_sobreposta():
    e = _edl_tempo()
    e["planos"] = [{"id": "P1", "fonte": "A", "t0": 0.0, "t1": 3.5, "s0": 0}, {"id": "P2", "fonte": "A", "t0": 4.0, "t1": 7.0, "s0": 0},
                   {"id": "P3", "fonte": "A", "t0": 6.5, "t1": 9.0, "s0": 0},
                   {"id": "J1", "fonte": "A", "t0": 1.0, "t1": 2.0, "s0": 0, "janela": {"x": 0.1}}]      # janela (PiP) pode sobrepor
    e["voz"][1]["t0"] = 2.2
    tipos = {(p["tipo"], p.get("id")) for p in PV.conferir_linha_do_tempo(e)}
    assert ("buraco", "P1/P2") in tipos and ("planos_sobrepostos", "P2/P3") in tipos
    assert ("duracao", None) in tipos and ("voz_sobreposta", "V2") in tipos
    assert not any("J1" in str(i) for _, i in tipos)


def test_props_com_tempo_absoluto_fora_da_camada():
    e = _edl_tempo()
    e["motion"] = [
        {"id": "seg", "modelo": "segue_perfil", "de": 2.0, "ate": 7.0, "props": {"letras": [[20.0, "c"], [20.4, "r"], [3.0, "e"]], "toque": 4.6, "segue": 5.6}},
        {"id": "tese", "modelo": "cartao_tipo", "de": 6.0, "ate": 9.0, "props": {"partes": ["A", "B"], "tempos": [6.0, 6.4]}},
        {"id": "leg", "modelo": "legenda_cinetica", "de": 1.0, "ate": 2.0, "props": {"letras": True, "t_pico": 9.9}},
        {"id": "fora", "modelo": "chip", "de": 9.0, "ate": 11.0, "props": {}},
    ]
    probs = PV.conferir_linha_do_tempo(e)
    pf = {p["id"]: p for p in probs if p["tipo"] == "props_fora"}
    assert set(pf) == {"seg", "leg"}                            # letras booleano não é tempo; tempos do cartão estão dentro
    assert pf["seg"]["props"] == ["letras[0]", "letras[1]"] and pf["seg"]["pior"]["fora_s"] == pytest.approx(13.4)
    assert pf["leg"]["props"] == ["t_pico"]
    assert [p["id"] for p in probs if p["tipo"] == "motion_fora"] == ["fora"]


def test_legenda_fora_da_voz_e_sob_camada_que_cobre():
    e = _edl_tempo()
    e["legendas"]["palavras"] = [[0.6, 0.9, "oi", 0], [2.6, 2.9, "solta", 0], [3.2, 3.5, "tudo", 1]]
    e["motion"] = [{"id": "tese", "modelo": "cartao_tipo", "de": 3.0, "ate": 4.0, "props": {}}]
    leg = PV.conferir_legenda(e)
    assert [w["texto"] for w in leg["fora_da_voz"]] == ["solta"] and leg["n_fora_da_voz"] == 1
    assert leg["sob_camada"] == [{"camada": "tese", "modelo": "cartao_tipo", "de": 3.0, "ate": 4.0, "n": 1, "palavras": "tudo"}]


def test_montagem_reacomoda_tambem_os_tempos_absolutos_das_props(pausa_curta):
    """A causa de «letras 18 s fora da camada»: quando o filme se reacomoda, de/ate andavam e as props com tempo absoluto não."""
    edl = _edl(pausa_curta, _voz2())
    edl["motion"] = [{"id": "seg", "modelo": "segue_perfil", "de": 1.0, "ate": 1.9,
                      "props": {"letras": [[1.2, "c"], [1.5, "r"]], "toque": 1.6, "segue": 1.8, "t_x": [1.7], "x": 0.5}}]
    C.ajustar_edl(edl, Fontes(edl))
    m = edl["motion"][0]
    delta = m["de"] - 1.0
    assert delta > 0.05                                          # o fim do V1 andou e a camada depois dele foi junto
    assert [l[0] for l in m["props"]["letras"]] == pytest.approx([1.2 + delta, 1.5 + delta], abs=1e-3)
    assert m["props"]["toque"] == pytest.approx(1.6 + delta, abs=1e-3) and m["props"]["t_x"][0] == pytest.approx(1.7 + delta, abs=1e-3)
    assert m["props"]["x"] == 0.5
    assert not [p for p in PV.conferir_linha_do_tempo(edl) if p["tipo"] == "props_fora"]


# ------------------------------------------------------------------ A: rota
def _edl_valido(dados: pathlib.Path, pausa: pathlib.Path) -> dict:
    e = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    alvo = dados / "fonte_teste.wav"
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(pausa.read_bytes())
    e["fontes"]["a001"].update(chave=str(alvo), audio=str(alvo), rotacao=0)
    e["voz"][0].update(s0=0.95, s1=1.45, t0=0.0, t1=round(0.5 / 1.1, 4))
    return e


def test_rota_prevoo_responde_sem_criar_versao_nem_job(app_conversa, dados, pausa_curta):
    with app_conversa() as c:
        pid = novo_projeto(c)
        edl = _edl_valido(dados, pausa_curta)
        antes_jobs = _sql("SELECT id FROM jobs WHERE projeto=?", pid)
        r = c.post(f"/v1/projetos/{pid}/prevoo", json={"edl": edl})
        assert r.status_code == 200, r.text
        b = r.json()
        assert set(b) >= {"ok", "cortes", "linha_do_tempo", "legenda", "nao_verificado"} and b["ok"] is False
        assert [x["id"] for x in b["cortes"]] == ["V1"]
        assert {p["tipo"] for p in b["linha_do_tempo"]} >= {"duracao"}          # o exemplo acaba os planos em 6 s com duracao 10
        assert _sql("SELECT id FROM versoes WHERE projeto=?", pid) == [] and _sql("SELECT id FROM jobs WHERE projeto=?", pid) == antes_jobs
        assert c.post(f"/v1/projetos/{pid}/prevoo", json={"edl": {"x": 1}}).status_code == 422
        assert c.post("/v1/projetos/nao-existe/prevoo", json={"edl": edl}).status_code == 404
        ruim = copy.deepcopy(edl)
        ruim["fontes"]["a001"]["audio"] = "derivados/../../segredo.wav"
        assert c.post(f"/v1/projetos/{pid}/prevoo", json={"edl": ruim}).status_code == 422
        ruim["fontes"]["a001"]["audio"] = "/etc/hostname"
        assert c.post(f"/v1/projetos/{pid}/prevoo", json={"edl": ruim}).status_code == 422


# ------------------------------------------------------------------ B: EDL de fora para na 1a reprovação
def _job_qa(pid, alvo="v2"):
    return {"etapa": "qa", "projeto": pid, "alvo": alvo}


SAIDA_REPROVADA = {"aprovado": False, "resumo": "reprovado — fala_cortada: V3 corta no meio",
                   "checagens": [{"id": "fala_cortada", "ok": False, "detalhe": "V3 corta no meio da palavra «gente»"}]}


def test_qa_reprovado_de_edl_externo_nao_entra_no_conserto(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="conferindo", versoes=[("v1", "reprovada_qa"), ("v2", "reprovada_qa")])
        k = con()
        try:
            pipeline.depois(k, _job_qa(pid), {**SAIDA_REPROVADA, "edl_externo": {"de": "v1"}})
        finally:
            k.close()
        assert _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid) == []
        p = _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]
        assert p["estado"] == "reprovado_qa"
        ev = [e for e in _sql("SELECT tipo, mensagem FROM eventos WHERE projeto=?", pid) if e["tipo"] == "estado"][-1]
        assert "V2" in ev["mensagem"] and "fala_cortada" in ev["mensagem"] and "pré-voo" in ev["mensagem"]


def test_qa_reprovado_do_editor_continua_corrigindo_sozinho(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="conferindo", versoes=[("v2", "reprovada_qa")])
        k = con()
        try:
            pipeline.depois(k, _job_qa(pid), dict(SAIDA_REPROVADA))
        finally:
            k.close()
        assert [j["etapa"] for j in _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == ["direcao"]


def test_edl_externo_reprovado_pela_conferencia_para_sem_montar_de_novo(app_conversa):
    """De ponta a ponta: POST .../edl cria a V2; a conferência (reaproveitada, sem render) reprova; nada entra na fila."""
    from motor.etapas.qa import CHECAGENS, chave_conferencia
    from tests.test_conserto_local_direcao import _arm, _projeto_reprovado
    with app_conversa() as c:
        pid, edl = _projeto_reprovado(c)
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        k.close()
        assert c.post(f"/v1/projetos/{pid}/versoes/v1/edl", json={"edl": edl}).json()["versao"] == "v2"
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))           # sem montar: a conferência reaproveita o relatório
        k.close()
        arm = _arm()
        base = f"saidas/{pid}/v2"
        edl2 = arm.ler_json(f"{base}/edl.json")
        assert edl2["origem"]["conserto_externo"] == {"de": "v1"}
        arm.gravar_bytes(f"{base}/final.mp4", b"filme")
        arm.gravar_json(f"{base}/montagem.json", {})
        sha = hashlib.sha256(b"filme").hexdigest()
        qa = {"versao": "1", "projeto": pid, "video": f"{base}/final.mp4", "aprovado": False, "tempo_s": 1.0,
              "checagens": [{"id": n, "ok": n != "fala_cortada", "bloqueia": True, "detalhe": "V3 corta no meio" if n == "fala_cortada" else ""}
                            for n in CHECAGENS]}
        arm.gravar_json(f"{base}/qa.json", qa)
        arm.gravar_texto(f"{base}/qa.sha256", sha)
        arm.gravar_texto(f"{base}/qa.chave", chave_conferencia(sha, edl2))
        k = con()
        banco.enfileirar(k, "qa", pid, "v2", prioridade=1)
        k.close()
        assert worker.main(["--ate-ocioso", "--etapas", "qa"]) == 0
        assert _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid) == []
        assert _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]["estado"] == "reprovado_qa"
        assert {r["id"]: r["estado"] for r in _sql("SELECT id, estado FROM versoes WHERE projeto=?", pid)}["v2"] == "reprovada_qa"


# ------------------------------------------------------------------ C: legenda do post do diretor
def test_legenda_do_post_vem_do_edl_quando_o_diretor_manda():
    import validar
    e = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    gerada = ENTREGA.legenda_post(e)
    assert "@creat.mtt" in gerada
    e["post"] = {"legenda": "  Bastidor de verdade.\n\nChama no direct: @creat.mtt  "}
    assert validar.erros("edl", e) == []
    assert ENTREGA.legenda_post(e) == "Bastidor de verdade.\n\nChama no direct: @creat.mtt"
    e["post"] = {"legenda": "   "}
    assert ENTREGA.legenda_post(e) == gerada                       # vazia: volta para a gerada
    e["post"] = {"legenda": "x", "outra": 1}
    assert validar.erros("edl", e)                                 # o schema continua fechado
    e.pop("post")
    e["post_legenda"] = "x"
    assert validar.erros("edl", e)                                 # raiz com additionalProperties false


def _entregue(pid, v="v1", legenda="Gancho\n\n@creat.mtt"):
    from tests.test_conserto_local_direcao import _arm
    arm = _arm()
    arm.gravar_json(f"saidas/{pid}/{v}/entrega.json", {"versao": v, "sha256": "abc", "legenda_post": legenda})
    return arm


def test_rota_legenda_post_troca_a_de_versao_entregue(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue"), ("v2", "reprovada_qa")])
        arm = _entregue(pid)
        url = f"/v1/projetos/{pid}/versoes/v1/legenda-post"
        assert c.put(url, json={"texto": "   "}).status_code == 422
        assert c.put(url, json={"texto": "x" * 2201}).status_code == 422
        assert c.put(f"/v1/projetos/{pid}/versoes/v9/legenda-post", json={"texto": "oi"}).status_code == 404
        assert c.put(f"/v1/projetos/{pid}/versoes/v2/legenda-post", json={"texto": "oi"}).status_code == 409
        r = c.put(url, json={"texto": "Legenda do diretor @creat.mtt"})
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["gravou"] == [f"saidas/{pid}/v1/entrega.json"] and b["pagina"]["estado"] == "desligada"
        ent = arm.ler_json(f"saidas/{pid}/v1/entrega.json")
        assert ent["legenda_post"] == "Legenda do diretor @creat.mtt" and ent["legenda_post_anterior"] == "Gancho\n\n@creat.mtt"
        assert ent["sha256"] == "abc"                                  # o resto da entrega não muda


def test_rota_legenda_post_atualiza_a_pagina_de_entregas_e_respeita_a_do_chat(app_conversa, monkeypatch):
    from motor import entregas_r2 as R
    from motor.etapas import entregas as E
    from s3_falso import S3Falso
    s3 = S3Falso()
    for n, v in (("R2_ACCOUNT_ID", "conta"), ("R2_ACCESS_KEY_ID", "id"), ("R2_SECRET_ACCESS_KEY", "segredo"),
                 ("R2_ENTREGAS_BUCKET", "teste"), ("R2_ENTREGAS_PUBLICO", "https://pub-teste.r2.dev")):
        monkeypatch.setenv(n, v)
    monkeypatch.setattr(E, "_s3", lambda: s3)
    monkeypatch.setattr(R, "cliente_s3", lambda: s3)
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")])
        _entregue(pid)
        pasta = "super-kal/2026-12-02-teste/"
        k = con()
        banco.atualizar_dados(k, pid, lambda d: (d.setdefault("entregas", {}).__setitem__("v1", {"estado": "no_ar", "pasta": pasta}),
                                                 d.setdefault("entregas_legenda", {}).__setitem__(pasta.rstrip("/"), "Gancho\n\n@creat.mtt")))
        k.close()
        s3.put_object(Bucket="teste", Key=R.META, Body=json.dumps({pasta.rstrip("/"): {"legenda": "Gancho\n\n@creat.mtt"}}).encode())
        r = c.put(f"/v1/projetos/{pid}/versoes/v1/legenda-post", json={"texto": "Nova do diretor"}).json()
        assert r["pagina"] == {"estado": "atualizada", "pasta": pasta} and len(r["gravou"]) == 2
        assert json.loads(s3.obj[("teste", R.META)]["corpo"])[pasta.rstrip("/")] == {"legenda": "Nova do diretor"}
        k = con()
        assert json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"])["entregas_legenda"][pasta.rstrip("/")] == "Nova do diretor"
        k.close()
        # o dono registrou outra legenda pelo chat: o editor não passa por cima
        s3.put_object(Bucket="teste", Key=R.META, Body=json.dumps({pasta.rstrip("/"): {"legenda": "do chat"}}).encode())
        r = c.put(f"/v1/projetos/{pid}/versoes/v1/legenda-post", json={"texto": "Outra do diretor"}).json()
        assert r["pagina"]["estado"] == "mantida"
        assert json.loads(s3.obj[("teste", R.META)]["corpo"])[pasta.rstrip("/")] == {"legenda": "do chat"}


def test_post_de_filme_de_cliente_nao_leva_a_nossa_marca():
    """22/12 (batida do Super Kal): a legenda do post terminava com @creat.mtt."""
    from motor.etapas.entrega import legenda_post
    edl = {"motion": [{"modelo": "gancho", "props": {"linhas": ["10 OFERTAS"]}}, {"modelo": "fecho", "props": {"cta": ["VEM PRO", "*SUPER KAL!*"]}}],
           "origem": {"marca": {"dona": "cliente", "slug": "super-kal", "arroba": None}}}
    assert legenda_post(edl) == "10 ofertas\n\nVem pro super kal!"
    edl["origem"]["marca"]["arroba"] = "@superkal"
    assert legenda_post(edl).endswith("@superkal")
    edl["post"] = {"legenda": "Só hoje no Super Kal!\n\n@creat.mtt #creatmtt #ofertas"}
    assert legenda_post(edl) == "Só hoje no Super Kal!\n\n#ofertas"
    edl["origem"]["marca"] = {"dona": "casa"}
    assert "@creat.mtt" in legenda_post(edl)
    assert "@creat.mtt" in legenda_post({"motion": edl["motion"]})
