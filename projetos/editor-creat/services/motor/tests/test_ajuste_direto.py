"""09/12: ajuste direto. Pedido simples do dono vira operações na direção da versão anterior, sem o diretor; na dúvida, o
diretor assume como antes e o pedido nunca se perde. Nada aqui fala com a rede: o leitor é simulado."""
import copy
import json

import pytest

from b_sintetico import TRILHAS, analise, direcao
from conversa_util import app_conversa, con, eventos, novo_projeto  # noqa: F401 (app_conversa é fixture)
from motor.cerebro import orcamento
from motor.etapas import ajuste_direto as AD

USO = {"modelo": "gemini-3.8-flash", "entrada": 900, "saida": 120, "custo_usd": 0.00113, "estimado": True, "cerebro": "gemini",
       "chamada": "ajuste_direto"}


def _material(pedido=None):
    from motor.etapas import catalogo
    an = analise()
    cat, txt = catalogo.montar([an], pedido or {"texto": "reel"}, "p_t")
    return an, cat, txt


def _resolvedor(an, cat, chamadas=None):
    from motor.etapas.direcao import _resolver_uma
    from motor.memoria.loja import Loja

    def resolver(d):
        if chamadas is not None:
            chamadas.append(copy.deepcopy(d))
        return _resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"}, trilhas=TRILHAS)
    return resolver


@pytest.fixture()
def base(dados):
    an, cat, _ = _material()
    resolver = _resolvedor(an, cat)
    d = direcao()
    edl, prob = resolver(d)
    assert edl is not None, prob
    return {"an": an, "cat": cat, "d": d, "edl": edl, "resolver": resolver}


def _leitor(*ops, direto=True, confianca=0.95, guardar=None):
    def ler(pedido, resumo):
        if guardar is not None:
            guardar.append(resumo)
        return {"direto": direto, "confianca": confianca, "ops": list(ops), "porque": "pedido pontual"}, dict(USO)
    return ler


def _tentar(b, pedido, *ops, t=None, ler=None, **kw):
    return AD.tentar(pedido=pedido, direcao_ant=b["d"], edl_ant=b["edl"], catalogo=b["cat"], resolver=kw.pop("resolver", b["resolver"]),
                     t_player=t, versao_ant="v1", ler=ler or _leitor(*ops), **kw)


def _falas(edl):
    return [(v["bloco"], v["fala"]) for v in sorted(edl["voz"], key=lambda v: v["t0"])]


# ---------------- cada operação: direção antes e depois ----------------
def test_tirar_fala_pelo_instante_tira_so_ela_e_a_cobertura_dela(base):
    r = _tentar(base, "tira esse trecho", {"op": "remover_fala", "fala": "F01.2", "bloco": "B2"}, t=5.0)
    b2_antes = next(b for b in base["d"]["blocos"] if b["id"] == "B2")
    b2 = next(b for b in r["direcao"]["blocos"] if b["id"] == "B2")
    assert b2["falas"] == [] and b2["cobertura"] == [c for c in b2_antes["cobertura"] if c["sobre"] != "F01.2"]
    outros = lambda d: [b for b in d["blocos"] if b["id"] != "B2"]          # noqa: E731
    assert outros(r["direcao"]) == outros(base["d"])                          # o resto da direção é a mesma
    assert {k: v for k, v in r["direcao"].items() if k != "blocos"} == {k: v for k, v in base["d"].items() if k != "blocos"}
    assert _falas(r["edl"]) == [("B1", "F01.1"), ("B3", "F01.4")]
    assert r["edl"]["duracao"] < base["edl"]["duracao"]
    assert r["itens"] == ["Tirei a fala de 0:04 a 0:06"] and r["usos"] == [USO]


def test_tirar_a_ultima_fala_leva_o_bloco_vazio_e_a_curva_dele(base):
    r = _tentar(base, "tira a última fala", {"op": "remover_fala", "fala": "F01.4"})
    assert [b["id"] for b in r["direcao"]["blocos"]] == ["B1", "B2"]
    assert r["direcao"]["trilha"]["curva"] == [4, 5] and r["direcao"]["trilha"]["drop_em"] == "B2"
    assert _falas(r["edl"]) == [("B1", "F01.1"), ("B2", "F01.2")]


def test_tirar_fala_do_bloco_onde_a_musica_explode_vai_ao_diretor(base):
    d = base["d"]
    d["blocos"][1]["cobertura"] = []                                          # B2 fica vazio sem a fala
    with pytest.raises(AD.NaoDireto, match="explode"):
        _tentar(base, "tira essa fala", {"op": "remover_fala", "fala": "F01.2"}, t=5.0)


def test_musica_mais_baixa_e_o_mesmo_filme_com_a_trilha_mais_baixa(base):
    chamadas = []
    r = _tentar(base, "abaixa a música", {"op": "trilha_volume", "db": -3}, resolver=_resolvedor(base["an"], base["cat"], chamadas))
    assert chamadas == []                                                     # nem o resolvedor roda: o filme é o EDL anterior
    assert r["direcao"] == base["d"]
    assert r["edl"]["trilha"]["ganho_db"] == base["edl"]["trilha"]["ganho_db"] - 3
    assert r["edl"]["origem"]["ajustes"] == {"trilha_db": -3}
    sem = lambda e: {k: v for k, v in e.items() if k not in ("trilha", "origem")}   # noqa: E731
    assert sem(r["edl"]) == sem(base["edl"])
    assert r["itens"] == ["Música 3 dB mais baixa"]
    # a versão seguinte, ajustada de novo, acumula (o EDL carrega o que já foi pedido) e a do diretor herda
    b2 = dict(base, edl=r["edl"])
    r2 = _tentar(b2, "mais baixa ainda", {"op": "trilha_volume", "db": -3})
    assert r2["edl"]["trilha"]["ganho_db"] == base["edl"]["trilha"]["ganho_db"] - 6 and r2["edl"]["origem"]["ajustes"] == {"trilha_db": -6}
    novo = copy.deepcopy(base["edl"])
    AD.herdar(novo, r2["edl"], "tira a fala do começo")
    assert novo["trilha"]["ganho_db"] == base["edl"]["trilha"]["ganho_db"] - 6
    novo = copy.deepcopy(base["edl"])
    AD.herdar(novo, r2["edl"], "troca a música por uma mais calma")     # o pedido novo fala de música: decide a direção nova
    assert novo["trilha"]["ganho_db"] == base["edl"]["trilha"]["ganho_db"] and "ajustes" not in novo["origem"]


def test_volume_no_limite_vai_ao_diretor(base):
    base["edl"]["origem"]["ajustes"] = {"trilha_db": -12}
    with pytest.raises(AD.NaoDireto, match="limite"):
        _tentar(base, "abaixa a música", {"op": "trilha_volume", "db": -3})


def test_tirar_a_musica_so_com_pedido_explicito(base):
    r = _tentar(base, "tira a música, deixa só a voz", {"op": "tirar_trilha"})
    assert r["edl"]["trilha"]["chave"] is None and r["edl"]["origem"]["ajustes"] == {"sem_trilha": True}
    assert r["itens"] == ["Tirei a música"]
    with pytest.raises(AD.NaoDireto, match="explícito"):
        _tentar(base, "o som está estranho", {"op": "tirar_trilha"})


def test_velocidade_da_fala_um_passo(base):
    r = _tentar(base, "fala um pouco mais rápida", {"op": "vel_fala", "passos": 1})
    assert r["direcao"]["vel_fala"] == 1.15 and r["edl"]["vel_fala"] == 1.15
    assert r["edl"]["duracao"] < base["edl"]["duracao"]
    assert r["itens"] == ["Fala mais rápida (1,10x para 1,15x)"]


def test_velocidade_acima_do_teto_vai_ao_diretor(base):
    with pytest.raises(AD.NaoDireto, match="limite"):
        _tentar(dict(base, d=dict(base["d"], vel_fala=1.25)), "mais rápida", {"op": "vel_fala", "passos": 1})


def test_corrigir_palavra_da_legenda(base):
    r = _tentar(base, "na legenda é inteligência artificial", {"op": "corrigir_palavra", "fala": "F01.2", "de": "inteligência",
                                                                 "para": "inteligência artificial"})
    f = r["direcao"]["blocos"][1]["falas"][0]
    assert f["corrigir"] == [{"de": "inteligência", "para": "inteligência artificial"}]
    assert any(w[2] == "artificial" for w in r["edl"]["legendas"]["palavras"])
    assert "artificial" not in json.dumps(base["edl"]["legendas"])
    with pytest.raises(AD.NaoDireto, match="transcrição"):
        _tentar(base, "corrige", {"op": "corrigir_palavra", "fala": "F01.2", "de": "robótica", "para": "robôs"})


def test_gancho_e_convite_so_com_o_texto_que_o_dono_ditou(base):
    r = _tentar(base, 'troca o texto do gancho para "NÃO É SÓ GRAVAR"', {"op": "gancho_texto", "linhas": ["NÃO É SÓ", "GRAVAR"]})
    assert r["direcao"]["gancho"] == {"texto_tela": ["NÃO É SÓ", "GRAVAR"], "troca": None}   # FILMAR saiu: o risco não tem onde cair
    g = next(m for m in r["edl"]["motion"] if m["id"] == "gancho")
    assert g["props"]["linhas"] == ["NÃO É SÓ", "GRAVAR"]
    with pytest.raises(AD.NaoDireto, match="ditado"):
        _tentar(base, "troca o texto do gancho", {"op": "gancho_texto", "linhas": ["O MELHOR DO ANO"]})   # o leitor inventou
    r = _tentar(base, "o convite do fim vira: segue a creat agora", {"op": "fecho_cta", "cta": "SEGUE A CREAT AGORA"})
    assert r["direcao"]["fecho"]["cta"] == "SEGUE A CREAT AGORA" and r["itens"] == ["Convite do fim: «SEGUE A CREAT AGORA»"]
    assert r["direcao"]["blocos"] == base["d"]["blocos"]


def test_tirar_transicao_som_e_zoom(base):
    r = _tentar(base, "tira essa transição", {"op": "tirar_transicao", "bloco": "B1"}, t=4.0)
    assert r["direcao"]["blocos"][0]["saida"] == "corte_batida"
    assert not [x for x in r["edl"]["fx"] if x["tipo"] == "whip"] and [x for x in base["edl"]["fx"] if x["tipo"] == "whip"]
    r = _tentar(base, "tira o zoom daqui", {"op": "tirar_zoom", "bloco": "B2", "m": "M01.1"}, t=5.5)
    assert [c["efeito"] for c in r["direcao"]["blocos"][1]["cobertura"]] == ["nenhum", "lento"]
    with pytest.raises(AD.NaoDireto, match="não tem push"):
        _tentar(base, "tira o zoom", {"op": "tirar_zoom", "bloco": "B1"})
    # som real e push: só o aplicador (o som real do banco baixa arquivo; o teste não fala com a rede)
    d = copy.deepcopy(base["d"])
    d["blocos"][1]["sons"] = [{"desc": "torcida gritando", "papel": "pontual"}, {"desc": "salão vazio", "papel": "ambiente"}]
    d["blocos"][0]["push"] = 1.08
    ap = AD.aplicar(d, [{"op": "tirar_som", "bloco": "B2", "som": "Torcida gritando"}, {"op": "tirar_zoom", "bloco": "B1"}],
                    edl_ant=base["edl"], catalogo=base["cat"], pedido="tira o som da torcida e o zoom do começo")
    assert ap.direcao["blocos"][1]["sons"] == [{"desc": "salão vazio", "papel": "ambiente"}] and ap.direcao["blocos"][0]["push"] == 1.0
    with pytest.raises(AD.NaoDireto, match="não está no bloco"):
        AD.aplicar(d, [{"op": "tirar_som", "bloco": "B2", "som": "buzina"}], edl_ant=base["edl"], catalogo=base["cat"], pedido="x")


# ---------------- na dúvida, o diretor ----------------
def test_pedido_de_gosto_nem_chama_o_leitor(base):
    lidos = []
    for pedido in ("deixa mais dinâmico", "muda o começo todo", "troca a música", "melhora o final", "deixa mais emocionante"):
        with pytest.raises(AD.NaoDireto, match="gosto"):
            _tentar(base, pedido, ler=lambda p, r: lidos.append(p))
    assert lidos == []
    assert not AD.vago('tira a fala "o melhor dia"')                       # o que vem entre aspas é ditado, não conta


def test_leitor_em_duvida_vai_ao_diretor_e_o_gasto_fica(base):
    with pytest.raises(AD.NaoDireto) as e:
        _tentar(base, "ajusta aquela parte", ler=_leitor({"op": "remover_fala", "fala": "F01.2"}, confianca=0.6))
    assert "confiança 0.60" in e.value.motivo and e.value.usos == [USO]
    with pytest.raises(AD.NaoDireto, match="não é ajuste simples"):
        _tentar(base, "coloca o Ruan falando antes", ler=_leitor(direto=False))
    with pytest.raises(AD.NaoDireto, match="fora do formato"):
        _tentar(base, "tira", ler=_leitor({"op": "apagar_tudo"}))
    with pytest.raises(AD.NaoDireto, match="não está na direção"):
        _tentar(base, "tira a fala", {"op": "remover_fala", "fala": "F09.9"})
    with pytest.raises(AD.NaoDireto, match="operações"):
        _tentar(base, "várias coisas", *[{"op": "trilha_volume", "db": -1}] * 5)


def test_leitor_que_falha_ou_demora_vai_ao_diretor_com_o_que_gastou(base):
    def falha_paga(p, r):
        raise AD.FalhaLeitor("o leitor devolveu algo que não é JSON", dict(USO))

    def pendurado(p, r):
        raise TimeoutError("timed out")
    with pytest.raises(AD.NaoDireto) as e:
        _tentar(base, "tira essa fala", ler=falha_paga)
    assert e.value.usos == [USO] and "JSON" in e.value.motivo
    gravados = []
    with pytest.raises(AD.NaoDireto) as e:
        _tentar(base, "tira essa fala", ler=pendurado, ao_usar=gravados.append)
    assert e.value.usos == [] and gravados == [] and "TimeoutError" in e.value.motivo


def test_chamada_ao_gemini_tem_teto_e_uma_troca_de_modelo(monkeypatch):
    import urllib.error
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa")
    tentados, relogio = [], [1000.0]

    def urlopen(rq, timeout):                      # cada tentativa pendura até o tempo dela acabar
        tentados.append((rq.full_url.split("/models/")[1].split(":")[0], timeout))
        relogio[0] += timeout
        raise urllib.error.URLError(TimeoutError("timed out"))
    monkeypatch.setattr(AD.time, "monotonic", lambda: relogio[0])
    monkeypatch.setattr(AD.urllib.request, "urlopen", urlopen)
    with pytest.raises(AD.FalhaLeitor, match="não respondeu"):
        AD._chamar("pedido")
    assert [m for m, _ in tentados] == list(AD.MODELOS) and tentados[0][1] <= AD.TEMPO_1A_S
    assert sum(t for _, t in tentados) <= AD.TEMPO_MAX_S + 0.5

    class Resp:
        def __init__(self, d):
            self.d = d

        def read(self):
            return json.dumps(self.d).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    leitura = {"direto": True, "confianca": 0.9, "ops": [{"op": "trilha_volume", "db": -3}], "porque": "volume"}
    monkeypatch.setattr(AD.urllib.request, "urlopen", lambda rq, timeout: Resp({
        "candidates": [{"content": {"parts": [{"text": json.dumps(leitura)}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 50, "thoughtsTokenCount": 150}}))
    obj, uso = AD.ler_pedido("abaixa a música", "DIREÇÃO ATUAL: ...")
    assert obj == leitura and uso["modelo"] == "gemini-3.8-flash" and uso["saida"] == 200 and uso["custo_usd"] > 0


def test_direcao_fora_do_contrato_vai_ao_diretor_sem_resolver(base):
    chamadas = []
    d = copy.deepcopy(base["d"])
    d["gancho"]["texto_tela"] = ["UM TEXTO DE GANCHO COMPRIDO DEMAIS PARA O CONTRATO"]
    with pytest.raises(AD.NaoDireto, match="contrato"):
        _tentar(dict(base, d=d), "mais rápida", {"op": "vel_fala", "passos": 1}, resolver=_resolvedor(base["an"], base["cat"], chamadas))
    assert chamadas == []


def test_resolvedor_que_muda_o_que_nao_foi_pedido_vai_ao_diretor(base):
    """A conferência do resultado: se o filme novo perde uma fala que o pedido não tocou, o diretor assume."""
    real = base["resolver"]

    def perde_fala(d):
        edl, p = real(d)
        if edl and d.get("vel_fala") == 1.15:                                # só na direção ajustada
            edl["voz"] = [v for v in edl["voz"] if v["fala"] != "F01.4"]
        return edl, p
    with pytest.raises(AD.NaoDireto, match="mesmas falas"):
        _tentar(base, "mais rápida", {"op": "vel_fala", "passos": 1}, resolver=perde_fala)


def test_duracao_fora_da_faixa_vai_ao_diretor():
    assert AD.faixa_duracao(57, 60, 60) is None
    assert "mudaria" in AD.faixa_duracao(40, 60, 60)
    assert "alvo" in AD.faixa_duracao(14, 16, 30)                 # 14 s num alvo de 30: longe e pior que antes
    assert AD.faixa_duracao(14.5, 15, 30) is None                 # já estava longe do alvo e não piorou: cabe
    assert "ficaria" in AD.faixa_duracao(4, 6, 10)


# ---------------- instante do player na linha do tempo da versão ----------------
def test_instante_do_player_usa_o_edl_da_versao(base):
    edl = base["edl"]
    assert AD.instante(base["d"], edl, base["cat"], 5.0)["fala"] == "F01.2"
    # a montagem empurrou o filme 1,5 s (EDL gravado depois da montagem): o mesmo 4,6 s agora é a fala F01.1
    montado = copy.deepcopy(edl)
    for k in ("voz", "planos", "blocos"):
        for x in montado[k]:
            x["t0"], x["t1"] = x["t0"] + 1.5, x["t1"] + 1.5
    assert AD.instante(base["d"], edl, base["cat"], 4.6)["fala"] == "F01.2"
    assert AD.instante(base["d"], montado, base["cat"], 4.6)["fala"] == "F01.1"
    i = AD.instante(base["d"], edl, base["cat"], 5.5)
    assert i["cobertura"] == {"m": "M01.1", "efeito": "punch"} and i["bloco_imagem"] == "B2"
    assert AD.instante(base["d"], edl, base["cat"], 4.1).get("transicao_do_bloco") == "B1"
    resumos = []
    _tentar(dict(base, edl=montado), "tira esse trecho aqui", t=4.6,
            ler=_leitor({"op": "remover_fala", "fala": "F01.1"}, guardar=resumos), resolver=base["resolver"])
    assert "INSTANTE DO PLAYER: 0:04; na fala F01.1 do bloco B1" in resumos[0]
    assert "fala F01.2 0:06-0:08" in resumos[0]                    # os tempos que o leitor vê são os do filme montado
    assert "(transcrição: «o pessoal da creit" in resumos[0]
    assert "palavras na tela em volta desse ponto: «" in resumos[0] and "capturando tudo" in resumos[0]
    # a montagem juntou a fala seguinte na peça da anterior: o leitor sabe que ela está no filme, colada
    d = copy.deepcopy(base["d"])
    d["blocos"][0]["falas"].append({"id": "F01.3"})
    assert "fala F01.3 (no filme, colada na fala F01.1)" in AD.resumir(d, edl, base["cat"])


# ---------------- chave e credencial ----------------
def test_chave_desligada_e_sem_credencial_nao_aplica(dados, monkeypatch):
    from motor import config
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "x")
    monkeypatch.delenv("EDITOR_AJUSTE_DIRETO", raising=False)
    cfg = config.carregar()
    assert cfg.ajuste_direto is True and AD.aplicavel(cfg, "gemini") == (True, "")
    assert AD.aplicavel(cfg, "sessao")[0] is False and AD.aplicavel(cfg, "anthropic")[0] is False
    monkeypatch.setenv("EDITOR_AJUSTE_DIRETO", "0")
    assert AD.aplicavel(config.carregar(), "gemini")[0] is False
    monkeypatch.setenv("EDITOR_AJUSTE_DIRETO", "1")
    monkeypatch.delenv("EDITOR_VERTEX_KEY")
    assert AD.aplicavel(config.carregar(), "gemini") == (False, "sem EDITOR_VERTEX_KEY")


# ---------------- a etapa de direção inteira (banco, armazém, worker), leitor simulado ----------------


class _CerebroFalso:
    nome = "gemini"

    def dirigir(self, **_):
        d = direcao()
        d["conceito"] = "do diretor"
        # 15/12 (releitura): versão igual à anterior não monta mais. O diretor de teste muda o gancho, como um diretor de
        # verdade que atende o pedido (antes devolvia a direção da V1 e a "versão nova" era a mesma)
        d["gancho"] = dict(d.get("gancho") or {}, texto_tela=["DO DIRETOR"])
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, **_):
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


@pytest.fixture()
def etapa(app_conversa, monkeypatch, tmp_path):
    """Projeto com a V1 pronta (direção, EDL montado) e um pedido de ajuste na fila. Devolve (pid, rodar, diretor, leitor)."""
    from motor import banco, config, worker
    from motor.api.direcao import _armazem
    from motor.etapas import direcao as DIR
    trilhas = tmp_path / "trilhas.json"
    trilhas.write_text(json.dumps(TRILHAS))
    monkeypatch.setenv("EDITOR_TRILHAS", str(trilhas))
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-falsa")
    diretor, leitor = [], []
    real = DIR._dirigir
    monkeypatch.setattr(DIR, "_dirigir", lambda cerebro, *a, **k: diretor.append(1) or real(_CerebroFalso(), *a, **k))
    estado = {"leitura": {"direto": True, "confianca": 0.95, "ops": [{"op": "remover_fala", "fala": "F01.2"}], "porque": "uma fala"}}

    def chamar(texto, **_):
        leitor.append(texto)
        return json.dumps(estado["leitura"]), dict(USO)
    monkeypatch.setattr(AD, "_chamar", chamar)
    c = app_conversa().__enter__()
    pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")])
    cfg = config.carregar()
    arm = _armazem(cfg)
    an, cat, txt = _material()
    an["arquivo"]["projeto"] = pid
    cat["projeto"] = pid
    arm.gravar_json(f"projetos/{pid}/catalogo.json", cat)
    arm.gravar_texto(f"projetos/{pid}/catalogo.txt", txt)
    arm.gravar_json(f"derivados/{pid}/{an['arquivo']['id']}/analise.json", an)
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel"})
    d = direcao()
    edl, prob = DIR._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=__import__("motor.memoria.loja", fromlist=["Loja"]).Loja(),
                                  pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert edl is not None, prob
    edl["projeto"] = pid
    edl["origem"].update({"versao": "v1", "cerebro": "gemini"})
    arm.gravar_json(f"projetos/{pid}/direcao_1.json", d)
    arm.gravar_json(f"projetos/{pid}/direcoes.json", {"por_entrada": {}, "ultima": 1})
    arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)

    def rodar(pedido="tira esse trecho", t=5.0):
        k = con()
        try:
            entrada = {"reprovacao": pedido, "versao_anterior": "v1", **({"t_player": t} if t is not None else {})}
            banco.enfileirar(k, "direcao", pid, entrada=entrada, prioridade=1)
        finally:
            k.close()
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
        return arm
    yield pid, rodar, diretor, leitor, estado, cfg
    c.__exit__(None, None, None)


def test_etapa_ajuste_direto_nao_chama_o_diretor(etapa, monkeypatch):
    from motor.cerebro import gastos
    pid, rodar, diretor, leitor, _, cfg = etapa
    monkeypatch.setattr(AD, "ler_local", lambda *a, **k: None)     # 17/12 (onda 10): este teste é do leitor pago (Gemini)
    arm = rodar()
    assert diretor == [] and len(leitor) == 1
    assert "INSTANTE DO PLAYER: 0:05; na fala F01.2 do bloco B2" in leitor[0] and "tira esse trecho" in leitor[0]
    o = arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "ajuste_direto" and o["direto"] is True and o["de"] == "v1" and o["pedido"] == "tira esse trecho"
    assert o["resumo"] == "Tirei a fala de 0:04 a 0:06" and o["mudancas"] == ["Tirei a fala de 0:04 a 0:06"] and o["t_player"] == 5.0
    d2 = arm.ler_json(f"projetos/{pid}/direcao_2.json")
    assert [f["id"] for b in d2["blocos"] for f in b["falas"]] == ["F01.1", "F01.4"]
    uso = arm.ler_json(f"projetos/{pid}/uso_2.json")
    assert uso["cerebro"] == "ajuste_direto" and uso["chamadas"] == [USO] and uso["total"]["custo_usd"] == USO["custo_usd"]
    livro = [x for x in gastos.ler(cfg) if x.get("projeto") == pid]
    assert [x["ref"] for x in livro] == [f"projetos/{pid}/uso_2.json#0"] and livro[0]["servico"] == "google"
    msgs = [e["mensagem"] for e in eventos(pid, "etapa_progresso") if e.get("mensagem")]
    assert "Ajuste direto: Tirei a fala de 0:04 a 0:06" in msgs and AD.TEXTO_DIRETOR not in msgs
    assert all(len(m) <= 110 for m in msgs if m.startswith("Ajuste direto"))
    k = con()
    try:
        # 16/12 (onda 7): a versão do ajuste vai ao portão do áudio antes do render (e é tentativa interna até passar)
        assert [r["etapa"] for r in k.execute("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", (pid,))] == ["portao"]
        assert k.execute("SELECT estado FROM versoes WHERE projeto=? AND id='v2'", (pid,)).fetchone()["estado"] == "montando"
    finally:
        k.close()


def test_etapa_ajuste_ambiguo_cai_no_diretor_sem_perder_o_pedido(etapa):
    pid, rodar, diretor, leitor, estado, cfg = etapa
    estado["leitura"] = {"direto": False, "confianca": 0.4, "ops": [], "porque": "pede outra ordem"}
    arm = rodar("coloca o Ruan antes do Marcos", t=None)
    assert len(leitor) == 1 and diretor == [1]
    o = arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "fixture" and "direto" not in o and o["pedido"] == "coloca o Ruan antes do Marcos" and o["de"] == "v1"
    uso = arm.ler_json(f"projetos/{pid}/uso_2.json")
    assert uso["chamadas"][0] == USO and [c["chamada"] for c in uso["chamadas"][1:]] == ["diretor", "critico"]
    assert AD.TEXTO_DIRETOR in [e["mensagem"] for e in eventos(pid, "etapa_progresso")]
    from motor.cerebro import gastos                         # o livro e o uso_<n>.json apontam a mesma chamada (sem contar duas vezes)
    refs = [x["ref"] for x in gastos.ler(cfg) if x.get("projeto") == pid]
    assert refs == [f"projetos/{pid}/uso_2.json#{i}" for i in range(3)]


def test_etapa_com_a_chave_desligada_e_o_caminho_de_antes(etapa, monkeypatch):
    pid, rodar, diretor, leitor, _, _ = etapa
    monkeypatch.setenv("EDITOR_AJUSTE_DIRETO", "0")
    arm = rodar()
    assert leitor == [] and diretor == [1]
    assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] == "fixture"     # o cérebro do servidor (teste)
    assert AD.TEXTO_DIRETOR not in [e["mensagem"] for e in eventos(pid, "etapa_progresso")]


def test_etapa_musica_mais_baixa_e_a_versao_do_diretor_herda(etapa):
    pid, rodar, diretor, leitor, estado, _ = etapa
    estado["leitura"] = {"direto": True, "confianca": 0.9, "ops": [{"op": "trilha_volume", "db": -4}], "porque": "volume"}
    arm = rodar("abaixa a música uns 4 dB", t=None)
    v1, v2 = arm.ler_json(f"saidas/{pid}/v1/edl.json"), arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert diretor == [] and v2["trilha"]["ganho_db"] == v1["trilha"]["ganho_db"] - 4 and v2["voz"] == v1["voz"]
    assert v2["origem"]["resumo"] == "Música 4 dB mais baixa"
    # um ajuste seguinte que vai ao diretor (a partir da V2) mantém a música mais baixa
    k = con()
    try:
        k.execute("UPDATE versoes SET estado='entregue' WHERE projeto=? AND id='v2'", (pid,))
        k.execute("UPDATE jobs SET estado='cancelado' WHERE projeto=? AND estado='pendente'", (pid,))
        from motor import banco, worker
        banco.enfileirar(k, "direcao", pid, entrada={"reprovacao": "muda a ordem dos blocos", "versao_anterior": "v2"}, prioridade=1)
    finally:
        k.close()
    assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
    v3 = arm.ler_json(f"saidas/{pid}/v3/edl.json")
    assert diretor == [1] and v3["trilha"]["ganho_db"] == v1["trilha"]["ganho_db"] - 4 and v3["origem"]["ajustes"] == {"trilha_db": -4}


# ---------------- a conversa leva o ponto do player até o pedido ----------------
def test_conversa_leva_o_tempo_do_player_ate_a_fila(app_conversa):
    from conversa_util import esperar_fim, ferramenta, mandar, texto
    from motor.conversa import falso, ferramentas
    assert not ferramentas.validar("propor_ajuste", {"versao": "v1", "o_que_mudar": "tira esse trecho", "tempo_s": 12.3})
    assert ferramentas.validar("propor_ajuste", {"versao": "v1", "o_que_mudar": "tira", "tempo_s": -1})
    assert ferramentas.opcionais({"properties": {}}) == 0
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")])
        falso.instalar([ferramenta("propor_ajuste", {"versao": "v1", "o_que_mudar": "Tirar a fala de 0:12", "tempo_s": 12.34},
                                   id_="toolu_t"), texto("ok")])
        mandar(c, pid, "tira esse trecho aqui")
        esperar_fim(pid, 1)
        conf = [e["dados"] for e in eventos(pid, "confirmacao")][0]
        assert conf["tempo_s"] == 12.34                          # achado 8: as casas decimais vão de ponta a ponta
        r = c.post(f"/v1/projetos/{pid}/conversa/confirmar", json={"tool_use_id": "toolu_t", "sim": True,
                                                                   "entrada_hash": conf["entrada_hash"], "so_neste_projeto": True})
        assert r.status_code == 200
        k = con()
        try:
            job = k.execute("SELECT entrada FROM jobs WHERE projeto=? AND etapa='direcao'", (pid,)).fetchone()
        finally:
            k.close()
        # 15/12: a entrada leva também o pedido da lista viva e o estado da versão antes do ajuste (se nada mudar, ela volta a ele)
        assert json.loads(job["entrada"]) == {"reprovacao": "Tirar a fala de 0:12", "versao_anterior": "v1", "t_player": 12.34,
                                              "pedido_id": "pd1", "estado_antes": "entregue"}


def test_etapa_com_defeito_no_ajuste_direto_cai_no_diretor(etapa, monkeypatch):
    """Qualquer falha inesperada do caminho direto (defeito, arquivo estranho) leva o pedido ao diretor; nunca perde o pedido."""
    pid, rodar, diretor, leitor, _, _ = etapa

    def quebra(*a, **k):
        raise KeyError("blocos")
    monkeypatch.setattr(AD, "aplicar", quebra)
    arm = rodar()
    assert len(leitor) == 1 and diretor == [1]
    assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["pedido"] == "tira esse trecho"
    assert arm.ler_json(f"projetos/{pid}/uso_2.json")["chamadas"][0] == USO
