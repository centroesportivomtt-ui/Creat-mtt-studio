"""17/12 (frente de tempo da direção): filme 1 (p_03f1398673, ULTRA de 90 s) levou 22, 22 e 37 min na etapa direção.
O ganho vem de não repetir trabalho, paralelizar e cachear, com o MESMO modelo decidindo:
- os 3 diretores do ULTRA pensam ao mesmo tempo (cérebro que marca `paralelo`), o rival do mesmo modelo escalonado para ler o cache;
- o crítico roda sempre por padrão (revisão 17/12: ele confere peça, retenção, pedido e quadros, não só avisos);
  EDITOR_CRITICO=quando_precisa restringe a quando há o que olhar;
- análises, energia e movimento do projeto, a busca de b-roll por frase e o «existe» do acervo no R2 ficam em cache;
- o tempo de cada sub-etapa fica gravado (uso_<n>.json «tempos» e EDL origem.tempos_direcao).
Tudo com cérebro falso (nenhuma API paga)."""
import copy
import json
import threading
import time

import pytest
from b_sintetico import TRILHAS, analise, direcao
from conversa_util import app_conversa, con, novo_projeto  # noqa: F401

from motor.cerebro import orcamento


class _Cerebro:
    nome = "gemini"

    def __init__(self, espera=0.0, paralelo=False, falhar_primeiro=False):
        self.espera, self.paralelo, self.falhar_primeiro = espera, paralelo, falhar_primeiro
        self.inicios, self.trava = [], threading.Lock()
        self.criticou = 0

    def dirigir(self, *, pedido_txt, **_):
        with self.trava:
            self.inicios.append((time.monotonic(), pedido_txt))
        time.sleep(self.espera)
        if self.falhar_primeiro and "retenção" in pedido_txt:
            raise RuntimeError("diretor 1 caiu")
        d = direcao()
        d["conceito"] = "retencao" if "retenção" in pedido_txt else "cinema" if "cinema" in pedido_txt else "verdade" if "verdade" in pedido_txt else "normal"
        d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "a gente trabalha"}]
        d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
        u = orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")
        u["s"] = self.espera
        return d, u

    def criticar(self, *, direcao, problemas, **_):
        self.criticou += 1
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


def _rodar(pedido, cerebro, **kw):
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = analise()
    cat, txt = catalogo.montar([an], pedido, "p_t")
    return dirigir_e_resolver(cerebro=cerebro, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=pedido,
                              analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS, **kw)


# ------------------------------------------------------------------ diretores do ULTRA em paralelo
def test_ultra_paralelo_roda_os_tres_diretores_ao_mesmo_tempo_e_guarda_a_ordem(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_ULTRA_ESCALONAR_S", "0")
    seq = _Cerebro(espera=0.8)
    t = time.monotonic()
    r_seq = _rodar({"texto": "reel", "modo": "ultra"}, seq)
    dur_seq = time.monotonic() - t
    par = _Cerebro(espera=0.8, paralelo=True)
    t = time.monotonic()
    r_par = _rodar({"texto": "reel", "modo": "ultra"}, par)
    dur_par = time.monotonic() - t
    assert len(par.inicios) == 3 and max(i[0] for i in par.inicios) - min(i[0] for i in par.inicios) < 0.6   # saíram juntos
    assert dur_par < dur_seq - 1.0                                     # 3 x 0,8 s viraram ~0,8 s
    # a ordem dos usos e do júri continua diretor 1, 2, 3 (o livro e as refs uso_<n>.json#i não mudam)
    assert [u["chamada"] for u in r_par["usos"]][:3] == ["diretor"] * 3
    assert sorted(j["diretor"] for j in r_par["juri"]) == [1, 2, 3]
    assert {j["conceito"] for j in r_par["juri"]} == {"retencao", "cinema", "verdade"}
    assert {j["conceito"] for j in r_seq["juri"]} == {j["conceito"] for j in r_par["juri"]}


def test_rival_do_mesmo_modelo_sai_escalonado_para_ler_o_cache(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_ULTRA_ESCALONAR_S", "0.3")
    c = _Cerebro(espera=0.05, paralelo=True)
    _rodar({"texto": "reel", "modo": "ultra"}, c)
    t1 = next(t for t, p in c.inicios if "retenção" in p)
    t2 = next(t for t, p in c.inicios if "cinema" in p)
    assert t2 - t1 >= 0.25


def test_sem_paralelo_ou_desligado_continua_sequencial(dados, monkeypatch):
    from motor.etapas import direcao as D
    assert not D.dirigir_em_paralelo(_Cerebro())
    assert D.dirigir_em_paralelo(_Cerebro(paralelo=True))
    monkeypatch.setenv("EDITOR_ULTRA_PARALELO", "0")
    assert not D.dirigir_em_paralelo(_Cerebro(paralelo=True))


def test_diretor_1_que_cai_nao_perde_o_gasto_dos_rivais_ja_no_ar(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_ULTRA_ESCALONAR_S", "0")
    vistos, trava = [], threading.Lock()

    def ao_usar(u, i):
        with trava:
            vistos.append(u)
    c = _Cerebro(espera=0.1, paralelo=True, falhar_primeiro=True)
    with pytest.raises(RuntimeError):
        _rodar({"texto": "reel", "modo": "ultra"}, c, ao_usar=ao_usar)
    fim = time.monotonic() + 3
    while len(vistos) < 2 and time.monotonic() < fim:
        time.sleep(0.02)
    assert len(vistos) == 2 and all(u.get("abandonado") and u["chamada"] == "diretor" for u in vistos)


def test_resolvedor_que_cai_com_rivais_no_ar_nao_perde_o_gasto_deles(dados, monkeypatch):
    """Revisão 17/12: o diretor 1 respondeu, mas o resolvedor dele levantou; os rivais já estavam pensando."""
    from motor.etapas import direcao as D
    monkeypatch.setenv("EDITOR_ULTRA_ESCALONAR_S", "0")
    vistos, trava = [], threading.Lock()

    def ao_usar(u, i):
        with trava:
            vistos.append(u)

    def quebra(*a, **k):
        raise RuntimeError("resolvedor caiu")
    monkeypatch.setattr(D, "_resolver_uma", quebra)
    c = _Cerebro(espera=0.2, paralelo=True)
    with pytest.raises(RuntimeError):
        _rodar({"texto": "reel", "modo": "ultra"}, c, ao_usar=ao_usar)
    fim = time.monotonic() + 3
    while sum(1 for u in vistos if u.get("abandonado")) < 2 and time.monotonic() < fim:
        time.sleep(0.02)
    assert sum(1 for u in vistos if u.get("abandonado")) == 2


# ------------------------------------------------------------------ crítico só quando agrega
def test_critico_agrega_regra(monkeypatch):
    from motor.etapas import direcao as D
    monkeypatch.delenv("EDITOR_CRITICO", raising=False)
    assert D.critico_agrega([], ultra=False)                    # padrão: o crítico roda sempre (qualidade não cai)
    monkeypatch.setenv("EDITOR_CRITICO", "quando_precisa")
    assert not D.critico_agrega([], ultra=False)
    assert D.critico_agrega(["âncora: x"], ultra=False)
    assert D.critico_agrega([], ultra=True)


def test_por_padrao_o_critico_roda_mesmo_sem_aviso(dados, monkeypatch):
    monkeypatch.delenv("EDITOR_CRITICO", raising=False)
    c = _Cerebro()
    r = _rodar({"texto": "reel"}, c)
    assert c.criticou == 1 and not r["critica"].startswith("não precisou")


def test_direcao_limpa_dispensa_o_critico_e_diz_por_que(dados, monkeypatch):
    from motor.etapas import direcao as D
    monkeypatch.setattr(D, "critico_agrega", lambda avisos, ultra: False)
    c = _Cerebro()
    r = _rodar({"texto": "reel"}, c)
    assert c.criticou == 0 and r["critica"].startswith("não precisou")
    assert [u["chamada"] for u in r["usos"]] == ["diretor"]


def test_com_ponto_para_olhar_o_critico_roda(dados, monkeypatch):
    from motor.etapas import direcao as D
    monkeypatch.setattr(D, "critico_agrega", lambda avisos, ultra: True)
    c = _Cerebro()
    _rodar({"texto": "reel"}, c)
    assert c.criticou == 1


# ------------------------------------------------------------------ registro de tempo
def test_dirigir_e_resolver_devolve_o_tempo_de_cada_sub_etapa(dados, monkeypatch):
    monkeypatch.setenv("EDITOR_ULTRA_ESCALONAR_S", "0")
    r = _rodar({"texto": "reel", "modo": "ultra"}, _Cerebro(espera=0.05, paralelo=True))
    t = r["tempos"]
    assert {"prompt", "diretor_1", "diretor_2", "diretor_3", "diretores", "resolvedor", "juri", "critico", "total"} <= set(t)
    assert t["resolvedor_n"] >= 3 and t["total"] >= t["diretores"] > 0
    r1 = _rodar({"texto": "reel"}, _Cerebro())
    assert {"prompt", "diretor_1", "diretores", "resolvedor", "total"} <= set(r1["tempos"])


def test_relogio_soma_e_conta():
    from motor.etapas.direcao import Relogio
    rel = Relogio()
    rel.somar("a", 1.0)
    rel.somar("a", 0.5)
    with rel.medir("b"):
        pass
    d = rel.dados()
    assert d["a"] == 1.5 and d["a_n"] == 2 and "b" in d and "b_n" not in d and "total" in d


@pytest.fixture()
def projeto(app_conversa, monkeypatch, tmp_path):  # noqa: F811
    from motor import config
    from motor.api.direcao import _armazem
    from motor.etapas import catalogo
    from motor.etapas import direcao as DIR
    trilhas = tmp_path / "trilhas.json"
    trilhas.write_text(json.dumps(TRILHAS))
    monkeypatch.setenv("EDITOR_TRILHAS", str(trilhas))
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    cer = _Cerebro()
    real = DIR._dirigir
    monkeypatch.setattr(DIR, "_dirigir", lambda cerebro, *a, **k: real(cer, *a, **k))
    c = app_conversa().__enter__()
    pid = novo_projeto(c, estado="dirigindo")
    arm = _armazem(config.carregar())
    an = analise()
    an["arquivo"]["projeto"] = pid
    cat, txt = catalogo.montar([an], {"texto": "reel"}, pid)
    arm.gravar_json(f"projetos/{pid}/catalogo.json", cat)
    arm.gravar_texto(f"projetos/{pid}/catalogo.txt", txt)
    arm.gravar_json(f"derivados/{pid}/{an['arquivo']['id']}/analise.json", an)
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel"})
    yield c, pid, arm
    c.__exit__(None, None, None)


def test_etapa_grava_os_tempos_na_versao(projeto):
    from motor import banco
    from motor import worker
    c, pid, arm = projeto
    k = con()
    try:
        banco.enfileirar(k, "direcao", pid, None)
        k.commit()
    finally:
        k.close()
    assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
    uso = arm.ler_json(f"projetos/{pid}/uso_1.json")
    edl = arm.ler_json(f"saidas/{pid}/v1/edl.json")
    assert uso["tempos"] == edl["origem"]["tempos_direcao"]
    assert {"insumos", "leitura_analises", "etapa", "diretor_1", "resolvedor", "total"} <= set(uso["tempos"])
    assert uso["tempos"]["etapa"] >= uso["tempos"]["total"]


# ------------------------------------------------------------------ caches
def test_analises_do_projeto_vem_do_cache_ate_a_analise_mudar(tmp_path, monkeypatch):
    from motor.etapas import armazem_b
    from motor.etapas import direcao as D
    monkeypatch.setattr(D, "_PREPARO", {})
    arm = armazem_b.Armazem(dados=tmp_path)
    an = analise()
    arm.gravar_json(f"derivados/p_c/{an['arquivo']['id']}/analise.json", an)
    lidos = []
    real = arm.ler_json
    monkeypatch.setattr(arm, "ler_json", lambda k, padrao=None: (lidos.append(k), real(k, padrao))[1])
    a1 = D.ler_analises(arm, "p_c")
    a2 = D.ler_analises(arm, "p_c")
    assert len(lidos) == 1 and a1 == a2
    a2[an["arquivo"]["id"]]["anotado"] = True                     # quem chama anota: o cache não muda
    assert "anotado" not in D.ler_analises(arm, "p_c")[an["arquivo"]["id"]]
    an["arquivo"]["nome"] = (an["arquivo"].get("nome") or "") + "_refeita"   # análise refeita: outro tamanho
    arm.gravar_json(f"derivados/p_c/{an['arquivo']['id']}/analise.json", an)
    D.ler_analises(arm, "p_c")
    assert len(lidos) == 2


def test_preparo_de_energia_e_movimento_e_lido_uma_vez(tmp_path, monkeypatch):
    from motor.etapas import armazem_b
    from motor.etapas import direcao as D
    monkeypatch.setattr(D, "_PREPARO", {})
    n = {"e": 0, "m": 0}
    monkeypatch.setattr(D, "_energias", lambda arm, an: (n.__setitem__("e", n["e"] + 1), {"_passo": {}})[1])
    monkeypatch.setattr(D, "_movimentos", lambda arm, an: (n.__setitem__("m", n["m"] + 1), {})[1])
    arm = armazem_b.Armazem(dados=tmp_path)
    an = analise()
    D._preparo_do_projeto(arm, "p_c", {an["arquivo"]["id"]: an})
    D._preparo_do_projeto(arm, "p_c", {an["arquivo"]["id"]: an})
    assert n == {"e": 1, "m": 1}
    D._preparo_do_projeto(arm, "p_outro", {an["arquivo"]["id"]: an})
    assert n == {"e": 2, "m": 2}


def test_preparo_relido_quando_a_serie_de_energia_e_regravada(tmp_path, monkeypatch):
    """Revisão 17/12: análise refeita regrava energia.npy NO MESMO caminho; só o nome na chave servia a série velha."""
    import numpy as np
    from motor.etapas import armazem_b
    from motor.etapas import direcao as D
    monkeypatch.setattr(D, "_PREPARO", {})
    arm = armazem_b.Armazem(dados=tmp_path)
    an = copy.deepcopy(analise())
    aid = an["arquivo"]["id"]
    ch = f"derivados/p_e/{aid}/energia.npy"
    an.setdefault("sinais", {})["energia"] = {"chave": ch, "passo": 0.02}
    an["sinais"].pop("movimento", None)
    arm.caminho(ch).parent.mkdir(parents=True, exist_ok=True)
    np.save(arm.caminho(ch), np.zeros(10, np.float32))
    e1 = D._preparo_do_projeto(arm, "p_e", {aid: an})["energias"][aid]
    e1[:] = 7                                                     # quem recebe mexe: o guardado não muda
    assert float(D._preparo_do_projeto(arm, "p_e", {aid: an})["energias"][aid].max()) == 0.0
    np.save(arm.caminho(ch), np.ones(20, np.float32))             # análise refeita
    assert len(D._preparo_do_projeto(arm, "p_e", {aid: an})["energias"][aid]) == 20


def test_busca_de_broll_por_frase_nao_roda_o_modelo_de_novo(tmp_path, monkeypatch):
    import types
    from motor.etapas import armazem_b
    from motor.etapas import broll_busca as BR
    from motor.etapas import broll_frase as BF
    monkeypatch.setattr(BF, "_MEMO", {})
    monkeypatch.setattr(BR, "disponivel", lambda cfg: True)
    chamadas = []

    def buscar(cfg, arm, frases, **kw):
        chamadas.append(list(frases))
        return {f: [{"clipe": "c1", "t0": 0, "t1": 1, "nota": 0.9, "origem": "projeto"}] for f in frases}
    monkeypatch.setattr(BR, "buscar", buscar)
    arm = armazem_b.Armazem(dados=tmp_path)
    ctx = types.SimpleNamespace(cfg=types.SimpleNamespace(dados=tmp_path), projeto="p_b")
    b1 = BF.buscador(arm, ctx)
    r1 = b1(["mão no volante", "fachada da loja"])
    r2 = b1(["mão no volante"])
    b2 = BF.buscador(arm, ctx)                                   # a direção seguinte do mesmo projeto
    r3 = b2(["fachada da loja", "cliente sorrindo"])
    assert chamadas == [["mão no volante", "fachada da loja"], ["cliente sorrindo"]]
    assert r1["mão no volante"] == r2["mão no volante"] and r3["fachada da loja"]
    r2["mão no volante"][0]["nota"] = 0.0                       # quem recebe mexe: a memória não muda
    assert b1(["mão no volante"])["mão no volante"]
    outro = BF.buscador(arm, types.SimpleNamespace(cfg=ctx.cfg, projeto="p_outro"))
    outro(["mão no volante"])
    assert chamadas[-1] == ["mão no volante"]                   # outro projeto, outro material: busca de novo
    n = len(chamadas)
    vet = arm.caminho(f"{BR.prefixo_projeto('p_b')}/vetores.npy")   # fonte nova indexada: o índice do projeto mudou
    vet.parent.mkdir(parents=True, exist_ok=True)
    vet.write_bytes(b"x" * 64)
    BF.buscador(arm, ctx)(["mão no volante"])
    assert len(chamadas) == n + 1 and chamadas[-1] == ["mão no volante"]   # revisão 17/12: nunca a busca velha
    BF.buscador(arm, ctx)(["mão no volante"])
    assert len(chamadas) == n + 1                               # e o índice novo volta a ser memorizado


def test_existe_do_acervo_no_r2_guarda_so_o_sim(monkeypatch):
    from motor import biblioteca as B
    monkeypatch.setattr(B, "_EXISTE", {})

    class _R2:
        s3, bucket = object(), "b"

        def __init__(self):
            self.n, self.tem = 0, {"a.wav"}

        def existe(self, k):
            self.n += 1
            return k in self.tem
    arm = _R2()
    assert B._audio_ok(arm, {"chave": "a.wav"}) and B._audio_ok(arm, {"chave": "a.wav"}) and arm.n == 1
    assert not B._audio_ok(arm, {"chave": "b.wav"}) and not B._audio_ok(arm, {"chave": "b.wav"}) and arm.n == 3
    arm.tem.add("b.wav")                                         # acabou de subir: entra na hora
    assert B._audio_ok(arm, {"chave": "b.wav"})

    class _Local:
        def __init__(self):
            self.n = 0

        def existe(self, k):
            self.n += 1
            return True
    loc = _Local()
    B._audio_ok(loc, {"chave": "a.wav"})
    B._audio_ok(loc, {"chave": "a.wav"})
    assert loc.n == 2                                            # disco local: sem cache (stat é barato e sempre fresco)
