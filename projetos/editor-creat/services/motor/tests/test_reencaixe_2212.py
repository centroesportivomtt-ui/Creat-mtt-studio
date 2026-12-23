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
    # o que foi mexido direto no EDL (conserto, música trocada, conserto da produção) não pode voltar atrás
    for c in ("conserto_local", "sem_cerebro", "edl_externo", "reencaixe", None):
        assert not DIR.vale_reencaixar(com(cerebro=c), d, qa)
    assert not DIR.vale_reencaixar(com(conserto_externo={"de": "v0"}), d, qa)
    assert not DIR.vale_reencaixar(edl, d, {"checagens": [{"id": "zona_segura", "ok": False, "bloqueia": True}]})
    assert not DIR.vale_reencaixar(edl, None, qa) and not DIR.vale_reencaixar(com(itens_pedido=[]), d, qa)


@pytest.fixture()
def pela_equipe(projeto, app_conversa, monkeypatch):  # noqa: F811
    """A rota da equipe sobre a v1, já consertada à mão, sem ideia perdida (o caminho automático não a encaixaria)."""
    from motor import banco, config, worker
    from motor.api.direcao import _armazem
    pid, _, pagos, edl, qa = projeto
    c = app_conversa()
    arm = _armazem(config.carregar())
    e = copy.deepcopy(edl)
    e["origem"].update({"cerebro": "conserto_local", "de": "v0", "conserto_externo": {"de": "v0"}, "itens_pedido": []})

    def rodar(estado="reprovada_qa", dados=None, **origem):
        arm.gravar_json(f"saidas/{pid}/v1/edl.json", {**e, "origem": {**e["origem"], **origem}})
        arm.gravar_json(f"saidas/{pid}/v1/qa.json", qa)
        k = con()
        try:
            k.execute("UPDATE versoes SET estado=? WHERE projeto=? AND id='v1'", (estado, pid))
            k.execute("UPDATE projetos SET estado=? WHERE id=?", ("entregue" if estado == "entregue" else "reprovado_qa", pid))
            if dados is not None:
                banco.atualizar_dados(k, pid, lambda d: d.update(dados))
        finally:
            k.close()
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/reencaixar")
        if r.status_code == 202:
            assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        return r, arm.ler_json(f"saidas/{pid}/v2/edl.json") if arm.existe(f"saidas/{pid}/v2/edl.json") else None
    from motor.etapas import ouvido_cerebro
    monkeypatch.setattr(ouvido_cerebro, "cegas_que_faltam", lambda *a, **k: pagos.append("ouvido"))
    yield pid, rodar, pagos


@pytest.mark.parametrize("estado", ["reprovada_qa", "entregue"])
def test_a_equipe_pede_e_a_direcao_guardada_ganha_as_regras_de_hoje_de_graca(pela_equipe, estado):
    from motor import config
    from motor.cerebro import gastos
    pid, rodar, pagos = pela_equipe
    r, v2 = rodar(estado)
    assert r.status_code == 202 and v2["origem"]["cerebro"] == "reencaixe" and v2["origem"]["encaixe"] == RES.ENCAIXE
    assert v2["origem"]["cena_hoje"] is True                                                           # a abertura e a piada novas
    assert "cerebro" not in pagos and "ouvido" not in pagos and not [x for x in gastos.ler(config.carregar()) if x.get("projeto") == pid]
    k = con()
    try:
        assert k.execute("SELECT estado FROM versoes WHERE projeto=? AND id='v1'", (pid,)).fetchone()["estado"] == estado      # a de partida fica como está
    finally:
        k.close()


def test_reencaixe_pedido_nao_toca_versao_aprovada_nem_troca_a_cena_de_quem_ja_aprovou(pela_equipe):
    pid, rodar, _ = pela_equipe
    assert rodar(dados={"aprovadas": {"v1": {}}})[0].status_code == 409
    r, v2 = rodar(dados={"aprovadas": {"v0": {}}})                                                      # outra foi aprovada: a abertura e a piada ficam as dela
    assert r.status_code == 202 and "cena_hoje" not in v2["origem"]


def test_reencaixe_pedido_recusa_o_que_ja_esta_na_regua_ou_foi_escrito_a_mao(pela_equipe):
    _, rodar, _ = pela_equipe
    assert rodar(encaixe=RES.ENCAIXE)[0].status_code == 409 and rodar(manual=True)[0].status_code == 409


def test_reencaixe_pedido_que_quebra_devolve_o_filme_pronto_sem_o_diretor(pela_equipe, monkeypatch):
    pid, rodar, pagos = pela_equipe
    monkeypatch.setattr(DIR, "_dirigir", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    r, v2 = rodar("entregue")
    k = con()
    try:
        est = k.execute("SELECT estado FROM projetos WHERE id=?", (pid,)).fetchone()["estado"]
        frases = [x["mensagem"] for x in k.execute("SELECT mensagem FROM eventos WHERE projeto=?", (pid,))]
    finally:
        k.close()
    assert r.status_code == 202 and v2 is None and "cerebro" not in pagos and est == "entregue"
    # a frase diz o que aconteceu: nada foi conferido, ninguém mexeu na legenda, e a conferência da versão nova pode ser paga
    assert any("Nada montado: encaixar de novo" in str(f) and "continua no ar" in str(f) for f in frases)
    assert not any(x in str(f) for f in frases for x in ("legenda do filme pronto", "sem custo"))


@pytest.mark.parametrize("mudou", [True, False])
def test_reencaixe_de_versao_antiga_respeita_o_filme_pronto_mais_novo(pela_equipe, monkeypatch, mudou):
    """23/12: encaixar a v1 com a v2 já pronta deixava de fora o que o dono mudou na tela; e, se quebrasse, o projeto não voltava à v2."""
    from motor import config
    from motor.api.direcao import _armazem
    pid, rodar, pagos = pela_equipe
    _armazem(config.carregar()).gravar_json(f"saidas/{pid}/v2/edl.json", {"origem": {"mudancas": ["Sem legenda"]} if mudou else {}})
    k = con()
    try:
        k.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v2', ?, 'entregue', '2026-12-23T00:00:00Z')", (pid,))
    finally:
        k.close()
    monkeypatch.setattr(DIR, "_dirigir", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    r, _ = rodar()
    assert r.status_code == (409 if mudou else 202) and "cerebro" not in pagos
    if mudou:
        assert "mudanças feitas na tela" in r.json()["detail"]
        return
    k = con()
    try:
        assert k.execute("SELECT estado FROM projetos WHERE id=?", (pid,)).fetchone()["estado"] == "entregue"
    finally:
        k.close()


def test_encaixe_que_nao_melhora_ou_quebra_deixa_o_caminho_de_sempre(projeto, monkeypatch):
    pid, rodar, pagos, _, _ = projeto
    monkeypatch.setattr(DIR, "_dirigir", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    arm = rodar()
    o = arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "conserto_local" and "cerebro" not in pagos                                # o conserto de graça assumiu
    assert any("sigo com o conserto" in str(e.get("mensagem")) for e in eventos(pid, "etapa_progresso"))


def test_filme_ja_consertado_guarda_os_consertos(projeto):
    pid, rodar, _, edl, _ = projeto
    e = copy.deepcopy(edl)
    e["origem"].update({"cerebro": "conserto_local", "de": "v0"})
    next(w for w in e["legendas"]["palavras"] if "tempero" in str(w[2]).lower())[2] = "TEMPERÃO"
    v2 = rodar(e).ler_json(f"saidas/{pid}/v2/edl.json")
    assert v2["origem"]["cerebro"] == "conserto_local" and any(w[2] == "TEMPERÃO" for w in v2["legendas"]["palavras"])


def test_pedido_que_seria_desfeito_segue_para_o_conserto(projeto, monkeypatch):
    from motor import pedido as PED
    pid, rodar, _, _, _ = projeto
    monkeypatch.setattr(PED, "desfeitos", lambda vivos, novo: [{"texto": "tira o @"}] if (novo.get("origem") or {}).get("encaixe") else [])
    assert rodar().ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] == "conserto_local"
    assert any("desfaria um pedido seu" in str(e.get("mensagem")) for e in eventos(pid, "etapa_progresso"))


def _voz(i, fala, t0, t1, bloco="B2"):
    return {"id": i, "bloco": bloco, "fala": fala, "fonte": "A", "s0": 100 + t0, "s1": 100 + t1, "t0": t0, "t1": t1, "vel": 1.0, "texto": i}


def _encaixar(projeto, monkeypatch, voz_nova, voz_antiga, itens=None, antes=None, correcao=None, reprovaveis=()):
    """`_reencaixar` com o filme encaixado de novo já na mão: só as decisões de aceitar, tirar e recusar."""
    import types

    import validar
    from motor import config
    pid, _, _, edl, qa = projeto
    novo = {"duracao": 20.0, "voz": voz_nova, "planos": [], "motion": [], "efeitos": [{"id": "ef", "tipo": "texto_objeto", "de": 13, "ate": 15}],
            "blocos": [{"id": b, "funcao": "contexto", "intensidade": 2, "t0": 0, "t1": 20} for b in ("B1", "B2", "B3", "B4")],
            "legendas": {"palavras": []}, "sfx": [], "trilha": {}, "qa": {},
            "origem": {"itens_pedido": itens or [{"id": "piada", "efeito": "texto_objeto", "ref": "ef", "entrou": True, "quando": [13, 15]}],
                       "cortes_vale": {"reprovaveis": [dict(x) for x in reprovaveis]}}}
    antigo = copy.deepcopy(edl)
    antigo["voz"] = voz_antiga
    if antes:
        antigo["origem"]["itens_pedido"], antigo["efeitos"] = antes
    monkeypatch.setattr(DIR, "_dirigir", lambda *a, **k: {"edl": copy.deepcopy(novo), "direcao": {}})
    monkeypatch.setattr(DIR, "ler_analises", lambda *a: {})
    monkeypatch.setattr(validar, "validar", lambda *a: None)
    k = con()
    try:
        return DIR._reencaixar(types.SimpleNamespace(projeto=pid, con=k, cfg=config.carregar()), types.SimpleNamespace(ler_json=lambda *a, **k: qa),
                               {"direcao_anterior": {"blocos": [1]}, "versao_anterior": "v1", "corrigir_qa": qa, **(correcao or {})},
                               catalogo={}, cat_txt="", pedido={}, edl_ant=antigo)
    finally:
        k.close()


def test_sai_a_peca_colada_e_nao_a_boa_da_mesma_fala(projeto, monkeypatch):
    fixas = [_voz("V1", "F1", 0, 3, "B1"), _voz("V3", "F3", 7, 12, "B3"), _voz("V4", "F4", 12, 20, "B4")]
    nova = sorted(fixas + [_voz("V2a", "F2", 3, 5), _voz("V2b", "F2", 5, 7)], key=lambda v: v["t0"])
    r = _encaixar(projeto, monkeypatch, nova, fixas, reprovaveis=[{"fala": "F2", "ponta": "fim", "fonte": "A", "s": 107.0}])
    assert [v["id"] for v in r["edl"]["voz"]] == ["V1", "V2a", "V3", "V4"] and r["edl"]["origem"]["cortes_vale"]["reprovaveis"] == []


def test_com_a_fala_travada_uma_fala_volta_mas_nenhuma_sai(projeto, monkeypatch):
    a, b, c = _voz("V1", "F1", 0, 3, "B1"), _voz("V2", "F2", 3, 7), _voz("V3", "F3", 7, 20, "B3")
    assert _encaixar(projeto, monkeypatch, [a, b, c], [a, c], correcao={"fala_travada": True}) is not None
    assert _encaixar(projeto, monkeypatch, [a, b], [a, c], correcao={"fala_travada": True}) is None
    assert _encaixar(projeto, monkeypatch, [a, dict(c, t0=3, t1=5), dict(b, t0=5)], [a, b, c], correcao={"fala_travada": True}) is None


def test_ideia_que_ja_estava_no_filme_nao_sai_para_duas_entrarem(projeto, monkeypatch):
    voz = [_voz("V1", "F1", 0, 20, "B1")]
    fora = lambda i: {"id": i, "efeito": "texto_objeto", "entrou": False, "ref": None, "motivo": "x"}                      # noqa: E731
    dentro = lambda i, ref: {"id": i, "efeito": "texto_objeto", "entrou": True, "ref": ref, "quando": [13, 15]}             # noqa: E731
    antes = ([dentro("a", "e0"), fora("b"), fora("c")], [{"id": "e0", "tipo": "texto_objeto", "de": 13, "ate": 15}])
    assert _encaixar(projeto, monkeypatch, voz, voz, itens=[fora("a"), dentro("b", "ef"), dentro("c", "ef")], antes=antes) is None
    assert _encaixar(projeto, monkeypatch, voz, voz, itens=[dentro("a", "ef"), dentro("b", "ef"), fora("c")], antes=antes) is not None


def test_a_regra_fixa_da_linhagem_vale_no_encaixe_novo(projeto, monkeypatch):
    from motor.etapas import conserto_local as CL
    pid, rodar, _, edl, _ = projeto
    vistos = []
    monkeypatch.setattr(CL, "regra_fixa_no_edl", lambda e, qa: vistos.append(e["origem"].get("encaixe")) or ["P02 entra mudo"])
    o = rodar(edl).ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "reencaixe" and o["regra_fixa"] == ["P02 entra mudo"] and set(vistos) == {RES.ENCAIXE}


def test_trecho_que_a_linhagem_tirou_nao_vira_ideia_anunciada(projeto):
    """Revisão de 22/12: a herança tirava a fala da piada DEPOIS do aceite: a mensagem dizia que a ideia entrou e o filme saía sem ela."""
    from motor import config
    from motor.api.direcao import _armazem
    from motor.etapas import conserto_local as CL
    pid, rodar, _, edl, _ = projeto
    a = _armazem(config.carregar())
    d, e = a.ler_json(f"projetos/{pid}/direcao_1.json"), copy.deepcopy(edl)
    for x in (d, e):
        for i, b in enumerate(x["blocos"]):
            b["intensidade"] = 5 if i == 0 else 2                 # o auge é outro bloco: a fala da piada pode sair
    a.gravar_json(f"projetos/{pid}/direcao_1.json", d)
    v = next(x for x in e["voz"] if x["fala"] == "F01.3")
    CL.registrar_tirado(e, v)
    CL.tirar_trecho(e, v)
    rodar(e)
    assert not any("entraram" in str(m.get("mensagem")) for m in eventos(pid, "etapa_progresso"))
    if a.existe(f"saidas/{pid}/v2/edl.json"):
        assert a.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] != "reencaixe"


def test_a_fala_e_comparada_pelo_audio_e_nao_pelo_nome():
    def v(f, a, b, t=None):
        return {"id": f"{f}{a}", "fonte": "A", "fala": f, "texto": f, "s0": a, "s1": b, "t0": a if t is None else t, "t1": b if t is None else t + b - a}
    f1, f2, f3 = v("F1", 0, 3), v("F2", 3, 5), v("F3", 6, 9)
    sai = lambda novo, ant: DIR.fala_que_sairia({"voz": novo}, {"voz": ant})                                              # noqa: E731
    assert sai([v("F1", 0, 5), f3], [f1, f2, f3]) == ""                                                                   # juntou na vizinha
    assert sai([f1, f2, f3], [f1, v("F2", 3, 4), v("F2", 4.5, 5), f3]) == ""                                              # estava partida
    assert sai([f1, v("F2", 3.1, 4.9), f3], [f1, f2, f3]) == ""                                                           # só a ponta andou
    assert sai([f1, f3], [f1, f2, f3]) == "F2"
    assert sai([f1, v("F2", 3, 4), f3], [f1, f2, f3]) == "F2"                                                             # perdeu metade
    assert sai([f1, v("F3", 6, 9, 3), v("F2", 3, 5, 6)], [f1, f2, f3]) == "F3"                                            # trocou de lugar
    assert sai([v("F3", 6, 9, 0), v("F1", 0, 3, 3), v("F3", 6, 9, 6)], [v("F1", 0, 3, 0), v("F3", 6, 9, 3)]) == ""        # gancho repetido


def test_filme_mexido_no_lugar_nao_e_refeito_do_zero(projeto, monkeypatch):
    from motor import config
    from motor.api.direcao import _armazem
    from motor.ferramentas import aparar as AP
    pid, rodar, _, edl, _ = projeto
    a = _armazem(config.carregar())
    import io

    import soundfile as sf
    som = io.BytesIO()
    sf.write(som, [0.0] * 8000 * 40, 8000, format="WAV")
    a.gravar_bytes(f"projetos/{pid}/m.wav", som.getvalue())
    edl = {**edl, "trilha": {**edl["trilha"], "chave": f"projetos/{pid}/m.wav"}}
    a.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
    v = next(x for x in edl["voz"] if x["fala"] == "F01.2")
    assert AP.main([pid, "v1", str(v["t0"]), str(v["t1"]), "--trilha", "manter"]) == 0
    e = a.ler_json(f"saidas/{pid}/v1/edl.json")
    assert not DIR.vale_reencaixar(e, {"blocos": [1]}, projeto[4]) and DIR.vale_reencaixar(edl, {"blocos": [1]}, projeto[4])


def test_a_palavra_revisada_da_legenda_continua(projeto, monkeypatch):
    from motor.etapas.montagem import cortes as C
    from motor.etapas.resolvedor import palavras_do_arquivo
    pid, rodar, pagos, edl, _ = projeto
    monkeypatch.setattr(C, "palavras", lambda fontes, fid: palavras_do_arquivo(analise(falas=FALAS, projeto=pid)))        # sem o áudio no disco
    e = copy.deepcopy(edl)
    w = next(w for w in e["legendas"]["palavras"] if "tempero" in str(w[2]).lower())
    v = next(x for x in e["voz"] if x["t0"] <= w[0] < x["t1"])
    e["origem"]["legenda_revisao"] = [{"fonte": v["fonte"], "s": round(v["s0"] + (w[0] - v["t0"]) * v.get("vel", 1.0), 2), "de": str(w[2]), "para": "TEMPERÃO"}]
    w[2] = "TEMPERÃO"
    v2 = rodar(e).ler_json(f"saidas/{pid}/v2/edl.json")
    assert v2["origem"]["cerebro"] == "reencaixe" and "cerebro" not in pagos
    assert any("temperão" in str(x[2]).lower() for x in v2["legendas"]["palavras"])


def test_o_mesmo_pedido_nao_devolve_o_conserto_de_antes(projeto, monkeypatch):
    """p_484280532a: a v5 já tinha sido consertada (v6, com a régua antiga). O mesmo pedido encaixa de novo; repetido, devolve o encaixe."""
    pid, rodar, _, _, _ = projeto
    from motor.etapas import conserto_local as CL
    with monkeypatch.context() as m:                              # como era antes desta régua: só o conserto
        m.setattr(CL, "REGUA_CONSERTO", "antes")
        m.setattr(DIR, "vale_reencaixar", lambda *a, **k: False)
        arm = rodar()
    assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] == "conserto_local"
    rodar()
    assert arm.ler_json(f"saidas/{pid}/v3/edl.json")["origem"]["cerebro"] == "reencaixe"
    rodar()                                                       # o mesmo trabalho de novo (retomada): nenhuma versão a mais
    assert not arm.existe(f"saidas/{pid}/v4/edl.json")


def test_volta_final_nao_encaixa_nem_chama_o_diretor(projeto, monkeypatch):
    """A volta final é só o conserto grátis: sem conserto possível, para. Nem o encaixe da direção nem o diretor pago entram."""
    from motor import banco, config, worker
    from motor.api.direcao import _armazem
    pid, _, pagos, edl, qa = projeto
    arm = _armazem(config.carregar())
    arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
    arm.gravar_json(f"saidas/{pid}/v1/qa.json", qa)
    monkeypatch.setattr(DIR, "_conserto_local", lambda *a, **k: None)
    k = con()
    try:
        banco.enfileirar(k, "direcao", pid, entrada={"corrigir_qa": qa, "versao_anterior": "v1", "volta_final": True}, prioridade=1)
    finally:
        k.close()
    assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
    assert "cerebro" not in pagos and not arm.existe(f"saidas/{pid}/v2/edl.json")
    assert not any("encaix" in str(e.get("mensagem")) for e in eventos(pid, "etapa_progresso"))


def test_consertar_a_janela_sem_tela_monta_o_cartao_sem_o_diretor(projeto):
    """p_484280532a v8 pelo worker: só a janela barrava. Nasce versão nova com a janela ainda no filme, sem chamar ninguém pago."""
    pid, rodar, pagos, edl, qa = projeto
    e, q = copy.deepcopy(edl), copy.deepcopy(qa)
    p = e["planos"][1]
    de, ate = round(p["t0"] + 0.05, 3), round(min(p["t1"], p["t0"] + 2.0) - 0.05, 3)
    e["efeitos"] = [{"id": "ef_jan", "tipo": "janela_tela", "bloco": "B2", "de": de, "ate": ate, "plano": p["id"], "rastrear": True, "quad": None,
                     "conteudo": {k: p[k] for k in ("fonte", "s0", "vel", "enquadre") if k in p}}]
    e["origem"].update({"cerebro": "reencaixe", "de": "v0", "reencaixe": {"de": "v0", "correcao": True}, "encaixe": RES.ENCAIXE})
    e["origem"]["itens_pedido"] = [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "bloco": "B2", "ref": "ef_jan", "entrou": True,
                                    "quando": [de, ate], "plano": p["id"], "spec": {}}]
    q["checagens"][0]["valor"] = {"conceito": [{"id": "jan", "descricao": "janela com o Prego", "efeito": "janela_tela", "ref": "ef_jan", "estado": "nao_atendido",
                                                "motivo": "a montagem não fez o efeito: nenhuma janela/tela achada no quadro: o trecho entra como gravado"}]}
    arm = rodar(e, q)
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert "cerebro" not in pagos and v2["origem"]["cerebro"] == "conserto_local" and [x["id"] for x in v2["efeitos"]] == ["ef_jan"]
    assert not v2["origem"]["itens_pedido"][0].get("desistido")
    rodar(e, q)                                                    # a mesma correção de novo: nenhuma versão a mais
    assert not arm.existe(f"saidas/{pid}/v3/edl.json")
