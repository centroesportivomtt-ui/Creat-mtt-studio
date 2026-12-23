"""23/12: mudar o filme pronto pela tela, sem diretor e sem modelo de IA. A conta (pura), as rotas, a repetição, o conflito de versão,
a volta ao filme de antes quando a mudança não passa, o roteiro e a fita. Nada aqui fala com a rede."""
import copy
import json
import threading
import uuid

import pytest

import validar
from b_sintetico import TRILHAS, analise, direcao
from conversa_util import app_conversa, con, eventos, novo_projeto  # noqa: F401 (app_conversa é fixture)
from motor import pedido as PED
from motor import pipeline
from motor.etapas import ajuste_direto as AD
from motor.etapas import mudancas as M
from motor.etapas.montagem import cortes as C
from motor.etapas.montagem import invariantes
from motor.etapas.montagem import overlay as OV

ACERVO = [dict(TRILHAS[0], titulo="Teste", energia=3), {"id": "varejo-pulso", "titulo": "Varejo pulso", "chave": "biblioteca/trilhas/vp.wav", "bpm": 128.0,
          "energia": 5, "dur": 40.0, "fase": 0.1, "batidas": [0.1, 0.57], "tempos_fortes": [0.1]},
          {"id": "primeira-vez", "titulo": "Primeira vez", "chave": "biblioteca/trilhas/pv.wav", "bpm": 90.0, "energia": 2, "dur": 8.0, "fase": 0.0},
          {"id": "longe", "titulo": "Longe", "chave": "x.wav", "bpm": 90.0, "energia": 1, "dur": 60.0, "no_servidor": False}]


def _edl(d=None):
    from motor.etapas import catalogo
    from motor.etapas.direcao import _resolver_uma
    from motor.memoria.loja import Loja
    an = analise()
    cat, txt = catalogo.montar([an], {"texto": "reel"}, "p_t")
    e, prob = _resolver_uma(d or direcao(), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert e is not None, prob
    return e, cat, txt


@pytest.fixture()
def edl(dados):
    e, _, _ = _edl()
    e["duracao"], fecho = 17.2564, next(m for m in e["motion"] if m["id"] == "fecho")       # 3 s a mais para sobrar filme depois dos cortes
    fecho["ate"] = e["planos"][-1]["t1"] = 17.2564
    e["trilha"]["emendas"][0][2] = 17.256
    return e


def _ok(e, corpo):
    antes = copy.deepcopy(e)
    novo, itens, n = M.aplicar(e, corpo, ACERVO)
    assert e == antes                                                         # a entrada nunca muda
    assert validar.erros("edl", novo) == [] and invariantes.consertar(copy.deepcopy(novo))[1] == []
    for v in novo["voz"]:                                                     # a boca continua na voz
        assert (v["s1"] - v["s0"]) / v["vel"] == pytest.approx(v["t1"] - v["t0"], abs=0.02)
    return novo, itens, n


def _recusa(e, corpo, codigo, **extra):
    with pytest.raises(M.Recusa) as r:
        M.aplicar(e, corpo, ACERVO)
    assert r.value.codigo == codigo and r.value.frase and {k: r.value.extra.get(k) for k in extra} == extra
    return r.value


# ------------------------------------------------------------------ o que a tela recebe
def test_frases_respiros_e_encerramento(edl):
    fs = M.frases(edl)
    assert [(f["id"], f["leva"]) for f in fs] == [("B1.0.0", [0.2, 4.5]), ("B2.0.0", [4.5, 9.0]), ("B3.0.0", [9.0, 10.336])]
    assert fs[1]["texto"] == "A gente trabalha com automação e inteligência" and all(f["pode_tirar"] for f in fs)
    assert M.respiros(edl) == [[3.7, 4.5], [6.764, 9.0]] and M.fim_util(edl) == 10.656


def test_virgula_e_ponto_da_transcricao_aparecem_na_frase(edl):
    pal = edl["legendas"]["palavras"]
    pal[2:4] = [[*pal[2][:4], 1], [*pal[3][:4], 2]]                            # 5º campo = a pontuação ANTES da palavra
    assert M.frases(edl)[0]["texto"].startswith("O pessoal, da. Creat está")


def test_logo_no_meio_protege_so_a_hora_dela_e_filme_de_uma_frase_nao_risca(edl):
    edl["motion"].append({"id": "selo", "modelo": "chip", "de": 5.0, "ate": 6.0, "props": {"logo_cliente": "x.svg"}})
    fs = M.frases(edl)
    assert [f["pode_tirar"] for f in fs] == [True, False, True] and fs[1]["porque"] == "A logo aparece nesta hora."
    assert M.fim_util(edl) == 10.656
    _recusa(edl, {"tirar_frases": ["B2.0.0"]}, "logo_no_trecho")
    edl["voz"] = edl["voz"][:1]
    assert M.frases(edl)[0]["porque"] == "É a única fala do filme."


def test_opcoes_so_trazem_o_que_da_para_usar(edl):
    op = M.opcoes(edl, ACERVO, (), "p")
    assert op["musica"] == {"atual": {"trilha": "t_teste", "titulo": "Teste"}, "pode_tirar": True, "volumes": [-3, 3], "opcoes": [
        {"id": "animada", "trilha": "varejo-pulso", "titulo": "Varejo pulso"}, {"id": "calma", "trilha": "primeira-vez", "titulo": "Primeira vez"}]}
    assert M.opcoes(edl, ACERVO, ("varejo-pulso",), "p")["musica"]["opcoes"][0]["id"] == "calma"          # tocou há pouco: não volta
    assert op["velocidade"] == {"atual": 1.1, "opcoes": [1.0, 1.1, 1.2]} and op["legenda"]["lugar"] == "baixo"
    edl["origem"]["ajustes"] = {"trilha_db": AD.TRILHA_DB_MIN}
    edl["voz"][0]["vel"] = 1.2
    op = M.opcoes(edl, ACERVO, (), "p")
    assert op["musica"]["volumes"] == [3] and op["velocidade"]["opcoes"] == [1.0, 1.1]         # 1,2 levaria uma peça a 1,31
    edl["trilha"]["chave"] = None
    edl["legendas"]["palavras"] = []
    op = M.opcoes(edl, ACERVO, (), "p")
    assert op["musica"]["atual"] is None and op["musica"]["volumes"] == [] and not op["musica"]["pode_tirar"] and op["legenda"] is None


# ------------------------------------------------------------------ cada operação
def test_tirar_frase_leva_a_janela_e_o_resto_so_anda(edl):
    novo, itens, n = _ok(edl, {"tirar_frases": ["B2.0.0"]})
    assert itens == ["1 frase fora"] and n == 1 and novo["duracao"] == pytest.approx(17.2564 - 4.5, abs=1e-3)
    assert [v["id"] for v in novo["voz"]] == ["B1.0.0", "B3.0.0"]
    v0, v1 = edl["voz"][2], novo["voz"][1]
    assert {k: x for k, x in v1.items() if k not in ("t0", "t1")} == {k: x for k, x in v0.items() if k not in ("t0", "t1")}
    assert v1["t0"] == pytest.approx(v0["t0"] - 4.5) and "rotulo" not in {m["modelo"] for m in novo["motion"]}
    p0, p1 = edl["planos"][-1], next(p for p in novo["planos"] if p["id"] == "P05")
    assert {k: x for k, x in p1.items() if k not in ("t0", "t1")} == {k: x for k, x in p0.items() if k not in ("t0", "t1")}
    assert not any("automa" in w[2] for w in novo["legendas"]["palavras"])
    assert novo["trilha"]["emendas"] == [[0.0, 0.0, pytest.approx(novo["duracao"], abs=2e-3), 0.0]]


def test_tirar_trecho_no_respiro_e_a_conta_da_tela(edl):
    novo, itens, _ = _ok(edl, {"tirar_trechos": [[7.0, 8.5]], "velocidade": 1.2})
    assert itens == ["1 trecho fora", "Mais rápido"] and len(novo["voz"]) == 3
    assert novo["duracao"] == pytest.approx((17.2564 - 1.5) * 1.1 / 1.2, abs=0.01)


def test_trecho_encosta_na_voz_sem_aparar(edl):
    novo, *_ = _ok(edl, {"tirar_trechos": [[3.66, 4.54]]})                    # 0,04 s em cima das duas falas: dentro da folga
    assert [(v["s0"], v["s1"]) for v in novo["voz"]] == [(v["s0"], v["s1"]) for v in edl["voz"]]
    assert novo["voz"][1]["t0"] == pytest.approx(3.7, abs=1e-3)


def test_velocidade_acelera_tudo_junto(edl):
    novo, itens, _ = _ok(edl, {"velocidade": 1.0})
    k = 1.0 / 1.1
    assert itens == ["Mais devagar"] and novo["vel_fala"] == 1.0 and {v["vel"] for v in novo["voz"]} == {1.0}
    for a, b in zip(edl["planos"], novo["planos"]):
        assert b["t0"] == pytest.approx(a["t0"] / k, abs=1e-3) and b["vel"] == pytest.approx((a.get("vel") or 1) * k, abs=1e-3) and b["s0"] == a["s0"]
    for a, b in zip(edl["motion"], novo["motion"]):
        assert b["de"] == pytest.approx(a["de"] / k, abs=1e-3) and b["ate"] == pytest.approx(a["ate"] / k, abs=1e-3)
    assert novo["trilha"]["emendas"][0][2] == pytest.approx(novo["duracao"], abs=2e-3)          # a música não estica: toca mais


def test_so_o_volume_muda_so_o_volume(edl):
    novo, itens, _ = _ok(edl, {"volume_db": -3})
    assert itens == ["Música mais baixa"] and novo["trilha"].pop("ganho_db") == edl["trilha"].pop("ganho_db") - 3
    novo.pop("origem"), edl.pop("origem")
    assert novo == edl


def test_trocar_e_tirar_a_musica(edl):
    novo, itens, _ = _ok(edl, {"musica": {"trilha": "primeira-vez"}, "volume_db": 3})
    tr = novo["trilha"]
    assert itens == ["Música: Primeira vez", "Música mais alta"] and tr["chave"] == "biblioteca/trilhas/pv.wav" and tr["bpm"] == 90.0
    assert tr["ganho_db"] == edl["trilha"]["ganho_db"] + 3 and tr["ducking"] == edl["trilha"]["ducking"] and novo["origem"]["musica"]["id"] == "primeira-vez"
    volta = 3 * 4 * 60 / 90.0                                                 # 8 s de música: 3 compassos inteiros por volta
    assert [e[0] for e in tr["emendas"]] == pytest.approx([0.0, volta, 2 * volta], abs=2e-3)
    assert sum(e[2] - e[1] for e in tr["emendas"]) == pytest.approx(novo["duracao"], abs=0.01)
    sem, itens, _ = _ok(novo, {"musica": {"sem": True}})
    assert itens == ["Sem música"] and sem["trilha"]["chave"] is None and sem["origem"]["ajustes"] == {"sem_trilha": True}
    de_volta, itens, _ = _ok(sem, {"musica": {"trilha": "varejo-pulso"}})
    assert de_volta["trilha"]["batidas"] == [0.1, 0.57] and "ajustes" not in de_volta["origem"]
    _recusa(edl, {"musica": {"trilha": "longe"}}, "valor_fora", campo="musica")                 # não está no servidor
    _recusa(sem, {"volume_db": -3}, "valor_fora", campo="volume_db")


def test_corrigir_palavra_mexe_so_na_legenda(edl):
    novo, itens, n = _ok(edl, {"corrigir": [{"frase": "B1.0.0", "texto": "O pessoal da creat.MTT está aqui Ruan na filmagem capturando tudo"}]})
    assert itens == ["1 legenda corrigida"] and n == 1
    a, b = edl["legendas"]["palavras"], novo["legendas"]["palavras"]
    assert [w for w, x in zip(b, a) if w != x] == [[*a[3][:2], "creat.MTT", *a[3][3:]]]
    assert novo["origem"]["legenda_revisao"][-1]["para"] == "creat.MTT"
    sem = lambda e: {k: v for k, v in e.items() if k not in ("legendas", "origem")}             # noqa: E731
    assert sem(novo) == sem(edl)
    # três palavras viram uma, e uma vira três: o mesmo pedaço de tempo
    novo, *_ = _ok(edl, {"corrigir": [{"frase": "B3.0.0", "texto": "Sigam já a creat"}]})
    ws = [w for w in novo["legendas"]["palavras"] if w[0] >= 9.0]
    assert [w[2] for w in ws] == ["Sigam", "já", "a", "creat"] and ws[-1] == a[-1] and ws[0][0] == a[-4][0]
    _recusa(edl, {"corrigir": [{"frase": "B3.0.0", "texto": "Então sigam a creat"}]}, "nada_mudou")   # a maiúscula é só da tela
    _recusa(edl, {"corrigir": [{"frase": "B9.0.0", "texto": "x"}]}, "frase_nao_existe", frase_id="B9.0.0")


def test_legenda_lugar_tamanho_e_sem(edl):
    novo, itens, _ = _ok(edl, {"legenda": {"lugar": "cima", "tamanho": 1.2}})
    assert itens == ["Legenda em cima", "Legenda maior"] and novo["legendas"]["y"] == 0.27
    antes, depois = OV.camadas_legenda(edl), OV.camadas_legenda(novo)
    assert depois and {c["props"]["y"] for c in depois} == {0.27}
    assert all(d["props"]["tamanho"] > a["props"]["tamanho"] for a, d in zip(antes, depois))
    menor, itens, _ = _ok(edl, {"legenda": {"tamanho": 0.85}})
    assert itens == ["Legenda menor"] and all(c["props"]["tamanho"] >= OV.FLUXO_PISO_TAMANHO for c in OV.camadas_legenda(menor))
    sem, itens, _ = _ok(novo, {"legenda": {"lugar": "sem"}})
    assert itens == ["Sem legenda"] and OV.camadas_legenda(sem) == [] and sem["legendas"]["palavras"] == novo["legendas"]["palavras"]
    volta, *_ = _ok(sem, {"legenda": {"lugar": "baixo"}})
    assert volta["legendas"]["y"] == 0.62 and "oculta" not in volta["legendas"] and OV.camadas_legenda(volta)
    # a versão seguinte de outro caminho leva a escolha junto, mesmo quando o pedido novo fala de música
    outra = copy.deepcopy(edl)
    AD.herdar(outra, sem, "troca a música")
    assert outra["legendas"]["oculta"] is True and outra["origem"]["ajustes"]["legenda"]["lugar"] == "sem"
    outra = copy.deepcopy(edl)
    AD.herdar(outra, sem, "volta a legenda")
    assert "oculta" not in outra["legendas"]


@pytest.mark.parametrize("algo,marca", [("tr3", {"leitura": "antes"}), ("tr5", {})])
def test_mudar_a_legenda_de_filme_antigo_nao_muda_a_letra_dele(edl, algo, marca):
    edl["origem"]["texto_rosto"] = {"algo": algo}
    if marca:
        edl["legendas"].pop("leitura", None)                                   # filme de antes da marca: a prova é o registro do passo antigo
    novo, *_ = _ok(edl, {"legenda": {"lugar": "meio"}})
    assert OV.regua_de_antes(novo) == OV.regua_de_antes(edl) and OV.olhar_de_antes(novo) and "texto_rosto" not in novo["origem"]
    assert {k: novo["legendas"].get(k) for k in marca} == marca


def test_as_sete_juntas(edl):
    corpo = {"tirar_frases": ["B2.0.0"], "tirar_trechos": [[3.8, 4.4]], "corrigir": [{"frase": "B3.0.0", "texto": "Então sigam a creat.MTT"}],
             "musica": {"trilha": "varejo-pulso"}, "volume_db": -3, "legenda": {"lugar": "meio", "tamanho": 1.2}, "velocidade": 1.2}
    novo, itens, n = _ok(edl, corpo)
    assert n == 8 and itens == ["1 frase fora", "1 trecho fora", "1 legenda corrigida", "Música: Varejo pulso", "Música mais baixa",
                                "Legenda no meio", "Legenda maior", "Mais rápido"]
    assert novo["duracao"] == pytest.approx((17.2564 - 4.5 - 0.6) * 1.1 / 1.2, abs=0.01)
    o = novo["origem"]
    assert o["direto"] and o["manual"] and o["cerebro"] == "ajuste_direto" and o["mudancas"] == itens and o["vel_diretor"] == 1.2


def test_emenda_que_era_uma_fala_so_perde_a_marca_do_corte_e_a_outra_guarda(edl):
    edl["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(edl["voz"])}
    novo, *_ = _ok(edl, {"tirar_frases": ["B2.0.0"]})
    assert C.ja_ajustado(novo)
    edl["voz"][1]["s0"], edl["voz"][1]["s1"] = edl["voz"][0]["s1"] + 0.05, edl["voz"][0]["s1"] + 0.05 + 2.2636 * 1.1
    edl["origem"]["cortes_audio"]["voz"] = C.hash_voz(edl["voz"])
    novo, *_ = _ok(edl, {"tirar_frases": ["B2.0.0"]})
    assert "cortes_audio" not in novo["origem"]                                # a montagem e o portão ouvem a ponta que ficou


def test_recusas_da_conta(edl):
    _recusa(edl, {}, "nada_mudou")
    _recusa(edl, {"velocidade": 1.1, "legenda": {"lugar": "baixo", "tamanho": 1.0}}, "nada_mudou")
    _recusa(edl, {"tirar_frases": ["X"]}, "frase_nao_existe", frase_id="X")
    _recusa(edl, {"tirar_trechos": [[5.0, 6.0]]}, "corta_fala", trecho=[5.0, 6.0])
    _recusa(edl, {"tirar_trechos": [[10.4, 12.0]]}, "logo_no_trecho")
    _recusa(edl, {"tirar_trechos": [[7.0, 7.1]]}, "valor_fora", campo="tirar_trechos")
    _recusa(edl, {"velocidade": 1.15}, "valor_fora", campo="velocidade")
    r = _recusa(edl, {"tirar_frases": ["B1.0.0", "B2.0.0", "B3.0.0"]}, "curto_demais")
    assert r.frase == M.SEM_FALA
    edl["motion"][-1]["ate"] = edl["duracao"] = edl["planos"][-1]["t1"] = 12.0
    _recusa(edl, {"tirar_frases": ["B1.0.0", "B2.0.0"], "velocidade": 1.2}, "curto_demais")


# ------------------------------------------------------------------ as rotas
def _nada_pago(monkeypatch):
    """Qualquer chamada paga (cérebro ou rede) derruba o teste e fica anotada."""
    from motor import provedores
    from motor.cerebro import gemini_vertex
    chamadas = []
    de_verdade = provedores.provedor

    def provedor(nome, *a, **k):
        if nome == "cerebro":
            chamadas.append("cerebro")
            raise AssertionError("chamou o cérebro")
        return de_verdade(nome, *a, **k)

    def rede(req, *a, **k):
        chamadas.append(str(getattr(req, "full_url", req))[:80])
        raise OSError("sem rede no teste")
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-de-mentira")                # com chave na máquina, como no servidor: ninguém pode usá-la
    monkeypatch.setenv("EDITOR_ANTHROPIC_KEY", "chave-de-mentira")
    monkeypatch.setattr(provedores, "provedor", provedor)
    monkeypatch.setattr("urllib.request.urlopen", rede)
    monkeypatch.setattr(gemini_vertex.CerebroGemini, "__init__", lambda self, *a, **k: chamadas.append("gemini"))
    monkeypatch.setattr(AD, "ler_pedido", lambda *a, **k: chamadas.append("leitor"))
    return chamadas


@pytest.fixture()
def pronto(app_conversa, edl, monkeypatch, tmp_path):
    """Um filme entregue, com a edição, a direção e o catálogo guardados. -> (cliente HTTP, projeto, armazém, chamadas pagas)."""
    arq = tmp_path / "trilhas.json"
    arq.write_text(json.dumps(ACERVO))
    monkeypatch.setenv("EDITOR_TRILHAS", str(arq))
    chamadas = _nada_pago(monkeypatch)
    _, cat, txt = _edl()
    from motor import config
    from motor.api.direcao import _armazem
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")], dados={"envio_fechado": True, "pedido": {"texto": "reel"}, "nome_auto": True})
        arm = _armazem(config.carregar())
        arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
        arm.gravar_json(f"projetos/{pid}/direcao_1.json", direcao())
        arm.gravar_json(f"projetos/{pid}/direcoes.json", {"por_entrada": {}, "ultima": 1})
        arm.gravar_json(f"projetos/{pid}/catalogo.json", cat)
        arm.gravar_texto(f"projetos/{pid}/catalogo.txt", txt)
        yield c, pid, arm, chamadas


def _dados(pid):
    k = con()
    try:
        return json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"])
    finally:
        k.close()


def _sql(q, *a):
    k = con()
    try:
        return [dict(r) for r in k.execute(q, a).fetchall()]
    finally:
        k.close()


def _url(pid, v="v1"):
    return f"/v1/projetos/{pid}/versoes/{v}/mudar"


def _corpo(c, pid, v="v1", **mud):
    return {"id": str(uuid.uuid4()), "base": c.get(_url(pid, v)).json()["base"], **mud}


def _erro(r, status, codigo):
    assert r.status_code == status, r.text
    d = r.json()["detail"]
    assert d["codigo"] == codigo and d["frase"]
    return d


def test_ver_o_que_da_para_mudar(pronto):
    c, pid, *_ = pronto
    m = c.get(_url(pid)).json()
    assert m["pode"] and m["codigo"] is None and len(m["base"]) == 12 and [f["id"] for f in m["frases"]] == ["B1.0.0", "B2.0.0", "B3.0.0"]
    assert set(m["frases"][0]) == {"id", "inicio", "fim", "leva", "texto", "pode_tirar", "porque"}
    assert m["musica"]["opcoes"][0]["titulo"] == "Varejo pulso" and m["fita"] == {"url": f"/v1/projetos/{pid}/versoes/v1/fita", "quadros": 24}
    assert c.get(_url("p_nada")).status_code == 404 and c.get(_url(pid, "v9")).status_code == 404 and c.get(_url(pid, "v1%0A")).status_code == 404


def test_diz_quanto_custa_conferir_o_filme_novo(pronto, monkeypatch):
    from motor import config, refazer
    from motor.api import mudancas as R
    from motor.cerebro import gastos
    c, pid, *_ = pronto
    monkeypatch.setenv("EDITOR_REVISAO_IA", "0")
    assert c.get(_url(pid)).json()["custo"] is None                             # sem o olhar de IA não custa, e a tela não mostra nada
    monkeypatch.delenv("EDITOR_REVISAO_IA")
    monkeypatch.setattr("motor.etapas.qa.olho_ia.revisores", lambda cfg: ["gemini"])
    assert c.get(_url(pid)).json()["custo"] == {"usd": 0.3, "ate": True}        # sem histórico: o teto
    cfg = config.carregar()
    assert R._custo(cfg, {"pedidos": [{"estado": "atendido"}]}) == {"usd": 0.45, "ate": True}
    for usd in (0.02, 0.04):
        gastos.registrar(cfg, "olho_ia", {"modelo": "m", "custo_usd": usd}, projeto="p", versao="v1", servico="vertex")
    assert c.get(_url(pid)).json()["custo"] == {"usd": 0.03, "ate": False} == R._custo(cfg, {"pedidos": [{"estado": "revogado"}]})
    # 23/12, no ar: a tela prometeu US$ 0,14 e a conferência gastou US$ 0,31, porque 4 gravações nunca tinham sido ouvidas
    from motor.etapas import ouvido_cerebro as OC
    _, _, arm, _ = pronto
    edl = arm.ler_json(f"saidas/{pid}/v1/edl.json")
    fontes = sorted({v["fonte"] for v in edl["voz"]})
    fala = {"segmentos": [{"palavras": [[0.0, 0.3, "oi"]]}]}
    monkeypatch.setattr(OC, "_aid", lambda edl, fid: (pid, fid))
    assert c.get(_url(pid)).json()["custo"] == {"usd": 0.03, "ate": False}      # sem análise ninguém ouve
    for fid in fontes:
        arm.gravar_json(f"derivados/{pid}/{fid}/analise.json", {"transcricao": fala})
    assert c.get(_url(pid)).json()["custo"] == {"usd": round(0.03 + 0.06 * len(fontes), 3), "ate": True}
    for fid in fontes:
        arm.gravar_json(f"derivados/{pid}/{fid}/analise.json", {"transcricao": {**fala, "ouvido": {"algo": OC.ALGO}}})
    assert c.get(_url(pid)).json()["custo"] == {"usd": 0.03, "ate": False}
    monkeypatch.setattr(refazer, "custo_olho", lambda cfg: 1 / 0)
    assert c.get(_url(pid)).json()["custo"] is None and c.get(_url(pid)).json()["pode"] is True


def test_legenda_corrigida_nao_leva_marca_de_codigo(pronto):
    c, pid, *_ = pronto
    for t in ("ola </script><svg/onload=fetch(`//fora.invalid/x`)>", "menor < que", "seta ->"):
        d = _erro(c.post(_url(pid), json=_corpo(c, pid, corrigir=[{"frase": "B1.0.0", "texto": t}])), 422, "valor_fora")
        assert d["campo"] == "corrigir" and "< e >" in d["frase"]
    assert [v["id"] for v in _sql("SELECT id FROM versoes WHERE projeto=?", pid)] == ["v1"]


def test_o_mesmo_id_faz_uma_versao_so(pronto):
    c, pid, arm, chamadas = pronto
    corpo = _corpo(c, pid, tirar_frases=["B2.0.0"], velocidade=1.2)
    r1 = c.post(_url(pid), json=corpo)
    assert r1.status_code == 202, r1.text
    assert r1.json() | {"duracao_prevista": 0} == {"feito": True, "id": corpo["id"], "repetida": False, "mudancas": 2, "itens": ["1 frase fora", "Mais rápido"],
                                                   "duracao_prevista": 0, "estado": "montando"}
    r2 = c.post(_url(pid), json=corpo)                                          # com o trabalho na fila
    assert r2.status_code == 202 and r2.json() == {**r1.json(), "repetida": True}
    assert [v["id"] for v in _sql("SELECT id FROM versoes WHERE projeto=? ORDER BY id", pid)] == ["v1", "v2"]
    assert [(j["etapa"], j["alvo"]) for j in _sql("SELECT etapa, alvo FROM jobs WHERE projeto=?", pid)] == [("portao", "v2")]
    p = c.get(f"/v1/projetos/{pid}").json()
    assert p["estado"] == "montando" and [v["id"] for v in p["versoes"]] == ["v1"]          # a nova só aparece depois de passar
    em = p["dados"]["mudanca_em_curso"]
    assert em["itens"] == ["1 frase fora", "Mais rápido"] and em["tirar_frases"] == ["B2.0.0"] and "pedidos_antes" not in em and "mudancas_ids" not in p["dados"]
    novo, d2 = arm.ler_json(f"saidas/{pid}/v2/edl.json"), arm.ler_json(f"projetos/{pid}/direcao_2.json")
    assert novo["origem"]["de"] == "v1" and novo["duracao"] == pytest.approx(r1.json()["duracao_prevista"], abs=1e-3)
    assert d2["vel_fala"] == 1.2 and "F01.2" not in json.dumps(d2) and validar.erros("direcao", d2) == []
    assert arm.ler_json(f"projetos/{pid}/uso_2.json")["total"]["custo_usd"] == 0 and arm.ler_json(f"projetos/{pid}/direcoes.json")["ultima"] == 2
    assert _dados(pid)["pedidos"][-1]["texto"].startswith("Mais rápido. Fora do filme: «A gente trabalha")
    assert chamadas == []


def test_dois_toques_ao_mesmo_tempo(pronto):
    c, pid, *_ = pronto
    a, b = _corpo(c, pid, velocidade=1.2), _corpo(c, pid, velocidade=1.0)
    saida, prontos = [], threading.Barrier(4)

    def manda(x):
        prontos.wait()
        saida.append(c.post(_url(pid), json=x))
    ts = [threading.Thread(target=manda, args=(x,)) for x in (a, a, b, b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(r.status_code for r in saida) == [202, 202, 409, 409]
    assert sorted(r.json()["repetida"] for r in saida if r.status_code == 202) == [False, True]
    assert {r.json()["detail"]["codigo"] for r in saida if r.status_code == 409} == {"ocupado"}
    assert len(_sql("SELECT id FROM versoes WHERE projeto=?", pid)) == 2


def test_versao_velha_da_conflito(pronto):
    c, pid, arm, _ = pronto
    corpo = _corpo(c, pid, velocidade=1.2)
    _erro(c.post(_url(pid), json={**corpo, "base": "000000000000"}), 409, "base_mudou")
    edl = arm.ler_json(f"saidas/{pid}/v1/edl.json")
    arm.gravar_json(f"saidas/{pid}/v2/edl.json", dict(edl, trilha=dict(edl["trilha"], ganho_db=-20)))
    k = con()
    k.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v2', ?, 'entregue', '2026-12-23')", (pid,))
    k.close()
    assert _erro(c.post(_url(pid), json=corpo), 409, "base_mudou")["versao_atual"] == "v2"
    m = c.get(_url(pid)).json()
    assert m["pode"] is False and m["codigo"] == "base_mudou" and m["frases"] == [] and m["base"] is None
    assert len(_sql("SELECT id FROM versoes WHERE projeto=?", pid)) == 2 and _sql("SELECT id FROM jobs WHERE projeto=?", pid) == []


def test_filme_aprovado_nao_muda_e_a_mudanca_nasce_ao_lado(pronto):
    c, pid, arm, _ = pronto
    k = con()
    k.execute("UPDATE projetos SET dados=json_set(dados, '$.aprovadas', json('{\"v1\": {\"em\": \"2026-12-20T10:00:00Z\"}}')) WHERE id=?", (pid,))
    k.close()
    antes = arm.ler_json(f"saidas/{pid}/v1/edl.json")
    assert c.post(_url(pid), json=_corpo(c, pid, velocidade=1.2)).status_code == 202
    assert arm.ler_json(f"saidas/{pid}/v1/edl.json") == antes and list(_dados(pid)["aprovadas"]) == ["v1"]
    assert {v["id"]: v["estado"] for v in _sql("SELECT id, estado FROM versoes WHERE projeto=?", pid)} == {"v1": "entregue", "v2": "montando"}


def test_guardas_e_entrada_invalida(pronto, monkeypatch):
    c, pid, arm, _ = pronto
    corpo = _corpo(c, pid, velocidade=1.2)
    for ruim, campo in (({"id": "x"}, "id"), ({"surpresa": 1}, "surpresa"), ({"tirar_trechos": [[1]]}, "tirar_trechos"), ({"volume_db": -6}, "volume_db"),
                        ({"legenda": {"lugar": "lado"}}, "legenda"), ({"musica": {}}, "musica"), ({"musica": {"sem": True, "trilha": "t-x"}}, "musica"),
                        ({"velocidade": 9}, "velocidade"), ({"velocidade": "1e999"}, "velocidade"), ({"tirar_frases": ["a"] * 61}, "tirar_frases"),
                        ({"tirar_frases": ["B1.0.0", "B1.0.0"]}, "corpo"), ({"corrigir": [{"frase": "B1.0.0", "texto": "a" * 401}]}, "corrigir"),
                        ({"musica": {"trilha": "../../etc"}}, "musica")):
        assert _erro(c.post(_url(pid), json={**corpo, **ruim}), 422, "valor_fora")["campo"] == campo
    assert _erro(c.post(_url(pid), json=[1]), 422, "valor_fora")
    assert _erro(c.post(_url(pid), json={**corpo, "tirar_frases": ["../x"]}), 422, "frase_nao_existe")["frase_id"] == "../x"
    k = con()
    k.execute("INSERT INTO jobs (id, etapa, projeto, alvo, prioridade, entrada, criado, atualizado) VALUES ('j1','qa',?,'v1',1,'{}',1,1)", (pid,))
    _erro(c.post(_url(pid), json=corpo), 409, "ocupado")
    k.execute("DELETE FROM jobs")
    monkeypatch.setenv("EDITOR_MUDAR", "0")
    _erro(c.post(_url(pid), json=corpo), 409, "desligado")
    monkeypatch.delenv("EDITOR_MUDAR")
    monkeypatch.setattr(M, "aplicar", lambda *a: 1 / 0)
    d = _erro(c.post(_url(pid), json=corpo), 422, "nao_fecha")
    assert "Zero" not in json.dumps(d)                                         # o técnico fica no log
    arm.apagar(f"saidas/{pid}/v1/edl.json")
    _erro(c.post(_url(pid), json=corpo), 409, "sem_edicao")
    assert c.get(_url(pid)).json()["codigo"] == "sem_edicao"
    k.execute("UPDATE versoes SET estado='reprovada' WHERE projeto=?", (pid,))
    _erro(c.post(_url(pid), json=corpo), 409, "nao_entregue")
    k.close()
    assert len(_sql("SELECT id FROM versoes WHERE projeto=?", pid)) == 1 and "mudanca_em_curso" not in _dados(pid)


def test_falhou_ao_gravar_nao_deixa_nada(pronto, monkeypatch):
    c, pid, arm, _ = pronto
    from motor import banco
    corpo = _corpo(c, pid, velocidade=1.2)
    real = banco.enfileirar
    monkeypatch.setattr(banco, "enfileirar", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        c.post(_url(pid), json=corpo)
    assert not arm.existe(f"saidas/{pid}/v2/edl.json") and not arm.existe(f"projetos/{pid}/direcao_2.json")
    assert len(_sql("SELECT id FROM versoes WHERE projeto=?", pid)) == 1 and "mudancas_ids" not in _dados(pid)
    monkeypatch.setattr(banco, "enfileirar", real)
    assert c.post(_url(pid), json=corpo).json()["repetida"] is False


def _rodar(pid, etapas):
    """O worker de verdade, com as etapas de áudio e vídeo trocadas por respostas prontas e a direção (a correção) verdadeira."""
    from motor import config, worker
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    k = con()
    try:
        for _ in range(12):
            if not worker.rodar_um(k, cfg, armazenamento_de(cfg), "w1", etapas):
                break
    finally:
        k.close()


def _etapas(monkeypatch, **saidas):
    from motor import isolado
    from motor import etapas as E
    monkeypatch.setattr(isolado, "ligado", lambda: False)
    monkeypatch.setattr(pipeline, "ganchos_ligados", lambda: False)
    for nome, s in saidas.items():
        monkeypatch.setitem(E._REGISTRO, nome, lambda ctx, s=s: copy.deepcopy(s))


CORTADA = {"aprovado": False, "resumo": "fala cortada", "checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x", "valor": {"problemas": []}}]}


def test_mudanca_que_nao_passa_volta_ao_filme_de_antes_sem_gastar(pronto, monkeypatch):
    c, pid, _, chamadas = pronto
    from motor import avisos_push
    avisos = []
    monkeypatch.setattr(avisos_push, "avisar", lambda cfg, p, tipo, **k: avisos.append((tipo, k.get("motivo"))))
    _etapas(monkeypatch, portao=CORTADA)
    corpo = _corpo(c, pid, musica={"sem": True})
    assert c.post(_url(pid), json=corpo).status_code == 202 and _dados(pid)["pedidos"]
    _rodar(pid, ("portao", "direcao", "montagem", "qa", "entrega"))
    p = c.get(f"/v1/projetos/{pid}").json()
    assert p["estado"] == "entregue" and [v["id"] for v in p["versoes"]] == ["v1"]
    f = p["dados"]["mudanca_falhou"]
    assert (f["id"], f["versao"], f["motivo"]) == (corpo["id"], "v1", "fala cortada") and "mudanca_em_curso" not in p["dados"]
    frase = [e["mensagem"] for e in eventos(pid, "estado")][-1]
    assert frase == "As mudanças não passaram na conferência (fala cortada). O filme de antes continua valendo." and avisos == [("precisa", frase)]
    assert "pedidos" not in _dados(pid)                                        # «sem música» não vira regra de um filme que não saiu
    correcao = _sql("SELECT estado, entrada FROM jobs WHERE projeto=? AND etapa='direcao'", pid)
    assert len(correcao) == 1 and "corrigir_qa" in correcao[0]["entrada"]      # a correção rodou de verdade, e só a grátis
    assert chamadas == [] and not any("legenda" in (e["mensagem"] or "") for e in eventos(pid, "estado"))
    # dá para mudar de novo, e a tentativa que não passou não segura o filme nem o número
    assert c.post(_url(pid), json=_corpo(c, pid, velocidade=1.2)).status_code == 202
    assert "mudanca_falhou" not in _dados(pid)


@pytest.mark.parametrize("mudou", [True, False])
def test_correcao_da_mudanca_nao_paga_escuta_nem_troca_imagem(pronto, monkeypatch, mudou):
    """23/12: em projeto analisado antes de 22/12 a correção pagava as escutas às cegas que faltavam. Na mudança da tela, nenhuma; na
    correção de sempre, continua igual."""
    c, pid, *_ = pronto
    from motor.etapas import broll_frase as BF
    from motor.etapas import conserto_local as CL
    from motor.etapas import direcao as D
    from motor.etapas import ouvido_cerebro as OC
    escutas, apoios, consertou = [], [], []
    monkeypatch.setattr(OC, "cegas_que_faltam", lambda *a, **k: escutas.append(1) or 6)
    monkeypatch.setattr(BF, "apoio_de_fora", lambda *a, **k: apoios.append(1))
    de_verdade = CL.consertar
    monkeypatch.setattr(CL, "consertar", lambda *a, **k: consertou.append(1) or de_verdade(*a, **k))
    if not mudou:
        monkeypatch.setattr(D, "mudanca_direta", lambda *a: False)
    _etapas(monkeypatch, portao=CORTADA)
    assert c.post(_url(pid), json=_corpo(c, pid, musica={"sem": True})).status_code == 202
    _rodar(pid, ("portao", "direcao", "montagem", "qa", "entrega"))
    assert consertou and (bool(escutas), bool(apoios)) == (not mudou, not mudou)


def test_trabalho_que_para_no_meio_tambem_volta(pronto, monkeypatch):
    c, pid, *_ = pronto
    c.post(_url(pid), json=_corpo(c, pid, velocidade=1.2))
    k = con()
    job = dict(k.execute("SELECT * FROM jobs WHERE projeto=?", (pid,)).fetchone())
    k.execute("UPDATE jobs SET estado='falhou'")
    pipeline.falha_definitiva(k, job, "RuntimeError: ffmpeg saiu com 137")
    k.close()
    d, frase = _dados(pid), [e["mensagem"] for e in eventos(pid, "estado")][-1]
    assert d["mudanca_falhou"]["motivo"] == "o trabalho parou no meio" and "137" not in frase and "legenda" not in frase


def test_mudanca_que_passa_vira_o_filme(pronto, monkeypatch):
    c, pid, arm, chamadas = pronto
    ok = {"aprovado": True, "checagens": []}
    _etapas(monkeypatch, portao=ok, montagem={}, qa=ok, entrega={})
    corpo = _corpo(c, pid, legenda={"lugar": "cima"}, volume_db=-3)
    c.post(_url(pid), json=corpo)
    k = con()
    k.execute("UPDATE versoes SET estado='entregue' WHERE projeto=? AND id='v2'", (pid,))        # quem grava é a etapa de entrega
    k.close()
    _rodar(pid, ("portao", "direcao", "montagem", "qa", "entrega"))
    p = c.get(f"/v1/projetos/{pid}").json()
    assert p["estado"] == "entregue" and [v["id"] for v in p["versoes"]] == ["v1", "v2"] and "mudanca_em_curso" not in p["dados"]
    v2 = c.get(f"/v1/projetos/{pid}/versoes").json()["versoes"][-1]
    assert v2["origem"]["mudancas"] == ["Música mais baixa", "Legenda em cima"] and v2["origem"]["de"] == "v1"
    m = c.get(_url(pid, "v2")).json()
    assert m["legenda"]["lugar"] == "cima" and c.post(_url(pid), json=corpo).json()["repetida"] is True
    assert chamadas == []


def test_o_que_o_dono_escolhe_revoga_o_pedido_antigo(pronto):
    c, pid, arm, _ = pronto
    d = _dados(pid)
    PED.registrar(d, "fala natural e música mais baixa", PED.ler("deixa a fala natural e abaixa a música"), de="v1", antes={"ganho_db": -14, "vel_max": 1.0})
    k = con()
    k.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps(d), pid))
    k.close()
    c.post(_url(pid), json=_corpo(c, pid, velocidade=1.2, volume_db=3))
    velho, novo = _dados(pid)["pedidos"]
    assert velho["estado"] == "revogado" and {i["id"]: i["estado"] for i in novo["itens"]} == {"volume_musica_alto": "atendido", "fala_mais_rapida": "atendido"}
    assert "restricoes" not in arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]


# ------------------------------------------------------------------ roteiro, nome, quadros e fita
def test_roteiro_mostra_o_que_ficou_e_o_que_saiu(pronto):
    c, pid, arm, _ = pronto
    url = f"/v1/projetos/{pid}/roteiro"
    r = c.get(url).json()
    assert (r["fase"], r["lidas"], r["escolhidas"]) == ("escolhido", 4, 3)
    assert [(x["id"], x["fica"]) for x in r["linhas"]] == [("F01.1", True), ("F01.2", True), ("F01.3", False), ("F01.4", True)]
    c.post(_url(pid), json=_corpo(c, pid, tirar_frases=["B2.0.0"]))
    r = c.get(url).json()
    assert r["fase"] == "mudanca" and [x["fica"] for x in r["linhas"]] == [True, False, True] and r["escolhidas"] == 2
    k = con()
    k.execute("UPDATE projetos SET estado='dirigindo', dados='{}' WHERE id=?", (pid,))
    k.execute("UPDATE jobs SET etapa='direcao', alvo='-'")
    assert c.get(url).json()["fase"] == "lido" and {x["fica"] for x in c.get(url).json()["linhas"]} == {None}
    k.close()
    arm.apagar(f"projetos/{pid}/catalogo.json")
    assert c.get(url).json() == {"fase": "lendo", "lidas": 0, "escolhidas": 0, "linhas": []}
    assert c.get("/v1/projetos/p_nada/roteiro").status_code == 404


def test_nome_do_filme_e_quadros_do_material(pronto):
    c, pid, arm, _ = pronto
    k = con()
    k.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, estado, criado) VALUES ('a001', ?, 'x.mp4', 'entrada/x/a001.mp4', 1, 'analisado', '2026')", (pid,))
    k.close()
    p = c.get(f"/v1/projetos/{pid}").json()
    assert p["titulo"] and len(p["titulo"]) <= 41 and "*" not in p["titulo"] and p["previsao"] is None
    assert p["arquivos"][0]["duracao_s"] is None and p["arquivos"][0]["quadros"] == []
    arm.gravar_json(f"derivados/{pid}/a001/ingest.json", {"midia": {"duracao": 12.345}, "derivados": {"quadros_chave": [
        {"t": i, "chave": f"derivados/{pid}/a001/quadros/k{i:03d}.jpg"} for i in range(30)]}})
    a = c.get(f"/v1/projetos/{pid}").json()["arquivos"][0]
    assert a["duracao_s"] == 12.35 or a["duracao_s"] == 12.34
    assert len(a["quadros"]) == 6 and len(set(a["quadros"])) == 6
    lista = {x["id"]: x for x in c.get("/v1/projetos").json()}
    comum = c.post("/v1/projetos", json={"nome": "Com nome"}).json()
    assert lista[pid]["titulo"] == p["titulo"] and "nome_auto" not in lista[pid] and "nome_auto" not in comum["dados"]
    assert c.post("/v1/projetos", json={"nome": "Filme de 23/12", "nome_auto": True}).json()["dados"]["nome_auto"] is True


def test_armazenamento_fora_do_ar_nao_derruba_o_projeto(pronto, monkeypatch):
    from motor.etapas import armazem_b
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    c, pid, *_ = pronto
    k = con()
    k.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, estado, criado) VALUES ('a001', ?, 'x.mp4', 'entrada/x/a001.mp4', 1, 'analisado', '2026')", (pid,))
    k.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, estado, criado) VALUES ('a002', ?, 'y.mp4', 'entrada/x/a002.mp4', 1, 'recebido', '2026')", (pid,))
    k.close()
    perguntou = []

    class ForaDoAr(Exception):
        """como o ClientError do botocore: não é OSError nem ValueError"""

    def existe(self, chave):
        perguntou.append(chave)
        raise ForaDoAr("503")
    monkeypatch.setattr(ArmazenamentoLocal, "existe", existe)
    monkeypatch.setattr(armazem_b.Armazem, "existe", existe)
    p = c.get(f"/v1/projetos/{pid}")
    assert p.status_code == 200 and p.json()["titulo"] is None and [a["quadros"] for a in p.json()["arquivos"]] == [[], []]
    assert c.get("/v1/projetos").status_code == 200
    assert any("a001/ingest" in x for x in perguntou) and not any("a002" in x for x in perguntou)      # o que não foi lido nem se pergunta


def test_fita_que_falha_nao_e_refeita_a_cada_pedido(pronto, monkeypatch):
    import time
    from motor.api import mudancas as R
    c, pid, arm, _ = pronto
    url = f"/v1/projetos/{pid}/versoes/v1/fita"
    arm.gravar_texto(f"saidas/{pid}/v1/final.mp4", "isto não é um vídeo")
    vezes = []
    de_verdade = R.montar_fita
    monkeypatch.setattr(R, "montar_fita", lambda *a: (vezes.append(1), de_verdade(*a)))
    assert [c.get(url).status_code for _ in range(4)] == [404] * 4 and len(vezes) == 1
    monkeypatch.setattr(R, "FITA_FALHA_S", 0.0)
    assert c.get(url).status_code == 404 and len(vezes) == 2                     # passado o prazo, tenta de novo
    monkeypatch.setattr(R, "FITA_ESPERA_S", 0.05)
    with R._FITA_VEZ:                                                            # outra fita sendo feita: responde logo
        t = time.monotonic()
        assert c.get(url).status_code == 404 and time.monotonic() - t < 1.0 and len(vezes) == 2


def test_fita_de_24_quadros(pronto):
    import subprocess
    from PIL import Image
    import io
    c, pid, arm, _ = pronto
    url = f"/v1/projetos/{pid}/versoes/v1/fita"
    assert c.get(url).status_code == 404                                       # sem o vídeo: a tela usa blocos lisos
    alvo = arm.caminho(f"saidas/{pid}/v1/final.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=6", "-g", "15", "-pix_fmt", "yuv420p",
                    str(alvo)], check=True)
    r = c.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).size == (24 * 90, 160)
    k = con()
    k.execute("UPDATE versoes SET estado='reprovada' WHERE projeto=?", (pid,))
    k.close()
    _erro(c.get(url), 409, "nao_entregue")


# ------------------------------------------------------------------ a legenda escolhida e o pedido falado depois
@pytest.mark.parametrize("dito, cai", [
    ("tira a legenda", True), ("quero a legenda de volta", True), ("sobe a legenda", True), ("a legenda está muito pequena", True), ("sem legenda", True),
    ("a legenda tá cobrindo meu rosto", True), ("legenda maior, por favor", True), ("volta com a legenda", True),
    ("a legenda ficou com uma palavra errada", False), ("tem um erro na legenda no meio do vídeo", False), ("tira a palavra né da legenda", False),
    ("troca a música, a legenda está boa", False), ("tira a fala do meio e arruma a legenda", False), ("a música está mais alta que a voz", False)])
def test_so_pedido_sobre_o_lugar_da_legenda_derruba_a_escolha(edl, dito, cai):
    ant, _, _ = _ok(edl, {"legenda": {"lugar": "sem"}})
    novo = AD.herdar(copy.deepcopy(edl), ant, dito)
    assert bool(novo["legendas"].get("oculta")) is not cai
    assert ("legenda" in (novo["origem"].get("ajustes") or {})) is not cai


def test_pedido_falado_sobre_ter_legenda_manda_na_escolha_da_tela():
    from motor.etapas.ajuste_direto import fala_do_lugar_da_legenda as fala
    assert all(fala(t) for t in ("não precisa de legenda", "a legenda está atrapalhando", "não quero legenda nesse", "põe a legenda em cima"))
    assert not any(fala(t) for t in ("a legenda ficou com uma palavra errada", "troca a música", "não precisa de música"))
