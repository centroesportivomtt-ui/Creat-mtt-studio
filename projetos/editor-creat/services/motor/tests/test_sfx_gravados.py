"""Banco de efeitos gravados (22/12): a lista curada, a escolha por papel, o pico no corte e a reserva. Sem rede."""
import io
import json
import types

import numpy as np
import pytest

from motor import sfx_gravados as G

SR = 48000


def _cfg(tmp_path):
    return types.SimpleNamespace(dados=str(tmp_path), sfx_banco=None, som="")


def _sopro(dur=0.6, pico=0.3):
    t = np.arange(int(dur * SR)) / SR
    env = np.exp(-((t - pico) / 0.05) ** 2)
    x = np.random.default_rng(7).standard_normal(len(t)) * env * 0.3
    return np.stack([x, x], 1).astype(np.float32)


def _por_no_cache(e, cfg, x):
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, x, SR, format="FLAC", subtype="PCM_16")
    return G._gravar(e, buf.getvalue(), cfg)


def test_lista_curada_e_so_metadado_e_cobre_todos_os_papeis():
    d = json.loads(G.LISTA.read_text())
    assert "GameAudioGDC" in d["licenca"]
    assert len(d["sons"]) >= 250
    ids = [e["id"] for e in d["sons"]]
    assert len(ids) == len(set(ids))
    for e in d["sons"]:
        assert 0 <= e["a"] <= e["p"] < e["b"] and e["b"] - e["a"] <= 4.01, e
        assert -40 <= e["g"] <= 24 and 0 <= e["e"] <= 1, e
    fam = G.lista()
    for papel, fams in G.PAPEIS.items():
        assert sum(len(fam.get(f) or []) for f in fams) >= 8, papel
    from motor.sons_reais import baixar as BX
    for e in d["sons"]:
        assert BX.url_permitida(G.ORIGEM + e["u"]) and len(e["m"]) == 32 and 0 < e["t"] <= G.ARQUIVO_MAX, e


def test_papel_vem_da_transicao_e_do_grafismo_que_entra_junto():
    mot = [{"modelo": "rotulo", "de": 5.0, "props": {"texto": "POR R$ 12,99"}}, {"modelo": "gancho", "de": 0.0, "props": {"texto": "10 ofertas"}},
           {"modelo": "chip", "de": 9.0, "props": {"nome": "Ana"}}, {"modelo": "fecho", "de": 20.0, "props": {}}]
    P = lambda **c: G.papel_do_item(c, mot)      # noqa: E731
    assert P(t=1.9, som="whoosh_curto", transicao={"tipo": "whoosh", "fx": "whip", "de": "x"}) == "troca_rapida"
    assert P(t=1.9, som="abre", transicao={"tipo": "whoosh", "fx": "mascara", "de": "x"}) == "troca_larga"
    assert P(t=1.9, som="riser_curto", ancora="fim", transicao={"tipo": "riser", "fx": "flash", "de": "x"}) == "subida"
    assert P(t=1.9, som="glitch_curto", transicao={"tipo": "corte_seco", "fx": "glitch", "de": "x"}) == "falha"
    assert P(t=5.0, som="chip") == "preco"
    assert P(t=0.0, som="impacto") == "titulo"
    assert P(t=9.0, som="chip") == "chip"
    assert P(t=20.0, som="cta") == "fecho"


def test_nunca_repete_gravacao_no_filme_e_e_deterministico():
    def filme():
        return [{"t": float(k), "som": "whoosh_curto", "g": -8, "transicao": {"tipo": "whoosh", "fx": "whip", "de": "whoosh_curto"}} for k in range(1, 15)]
    a, b, c = filme(), filme(), filme()
    ra = G.vestir(a, [], semente="p1")
    G.vestir(b, [], semente="p1")
    G.vestir(c, [], semente="p2")
    ids = [x["real"]["id"] for x in a]
    assert ra["vestidos"] == 14 and len(set(ids)) == 14
    assert ids == [x["real"]["id"] for x in b] and ids != [x["real"]["id"] for x in c]
    assert all(x["som"] == "whoosh_curto" for x in a)                 # a reserva continua no lugar


def test_clima_calmo_usa_gravacoes_mais_leves_que_a_pancada():
    def forca(clima):
        s = [{"t": float(k), "som": "impacto"} for k in range(12)]
        G.vestir(s, [], semente="x", clima=clima)
        return np.mean([G.por_id()[x["real"]["id"]]["e"] for x in s])
    assert forca("calmo") + 0.2 < forca("pancada")
    assert G.clima_do_filme({"clima": "emocional e calmo"}) == "calmo"
    assert G.clima_do_filme({}, [{"intensidade": 5}, {"intensidade": 4}]) == "pancada"


def test_desligado_volta_ao_kit(monkeypatch):
    monkeypatch.setenv("EDITOR_SFX_GRAVADOS", "0")
    s = [{"t": 1.0, "som": "impacto", "real": {"id": 1}}]
    assert G.vestir(s, [])["vestidos"] == 0 and "real" not in s[0]


def test_pico_da_gravacao_cai_no_corte_e_sem_cache_toca_a_reserva(tmp_path, monkeypatch):
    from motor.etapas.montagem import trilha as TR
    cfg = _cfg(tmp_path)
    e = {"id": 990001, "f": "whoosh_curto", "n": "sopro", "gr": "s", "a": 0.1, "p": 0.3, "b": 0.55, "g": 0.0, "e": 0.5}
    monkeypatch.setattr(G, "por_id", lambda: {990001: e})
    real = {"id": 990001, "familia": "whoosh_curto", "papel": "troca_rapida"}
    edl = {"duracao": 4.0, "formato": {"fps": 30}, "sfx": [
        {"t": 1.88, "som": "whoosh_curto", "g": 1, "real": real, "transicao": {"tipo": "whoosh", "fx": "whip", "de": "whoosh_curto"}}]}
    _, rel = TR.montar_sfx(edl, None, cfg)
    assert rel["gravados"] == 0 and rel["na_reserva"] == [990001] and rel["transicoes"][0]["origem"] == "kit"
    arq = _por_no_cache(e, cfg, _sopro())
    assert arq.parent == tmp_path / "cache" / "efeitos"
    fx, rel = TR.montar_sfx(edl, None, cfg)
    assert rel["gravados"] == 1 and rel["na_reserva"] == [] and rel["transicoes"][0]["origem"] == "gravado"
    env = np.convolve(np.abs(fx[:, 0]), np.ones(480) / 480, "same")
    assert abs(np.argmax(env) / SR - (2.0 + 1 / 30)) < 0.03            # whip pedido em 1,88: o corte é 2,00
    # som que começaria antes do filme: entra cortado, com rampa, sem estourar índice
    edl["sfx"] = [{"t": 0.0, "som": "impacto", "g": 1, "real": real}]
    fx, rel = TR.montar_sfx(edl, None, cfg)
    assert rel["gravados"] == 1 and abs(fx[0, 0]) < 1e-4 and np.abs(fx).max() > 0.01
    # riser: termina no corte
    edl["sfx"] = [{"t": 2.0, "som": "riser_curto", "g": 1, "real": real, "ancora": "fim"}]
    fx, _ = TR.montar_sfx(edl, None, cfg)
    assert np.abs(fx[int(2.05 * SR):]).max() == 0 and np.abs(fx[int(1.6 * SR):int(2.0 * SR)]).max() > 0.01


def test_corte_tem_rampa_teto_e_taxa_certa():
    e = {"a": 0.1, "p": 0.3, "b": 0.55, "g": 20.0}
    y = G.cortar(_sopro()[::1, :1] * 3, 44100, e)
    assert y.shape[1] == 2 and abs(y[0, 0]) < 1e-3 and abs(y[-1, 0]) < 1e-3 and np.abs(y).max() <= 0.5001


def test_preparar_sem_rede_nunca_levanta_e_diz_o_que_faltou(tmp_path, monkeypatch):
    from motor.sons_reais import baixar as BX
    monkeypatch.setattr(BX, "arquivo_inteiro", lambda *a, **k: (_ for _ in ()).throw(BX.Bloqueado("bloqueado por teste")))
    s = [{"t": float(k), "som": "impacto"} for k in range(3)]
    G.vestir(s, [], semente="z")
    r = G.preparar({"sfx": s}, _cfg(tmp_path))
    assert r["baixados"] == 0 and len(r["faltaram"]) == 3 and "bloqueado" in r["bloqueio"]


def test_podar_mantem_o_limite_e_tira_o_que_saiu_da_lista(tmp_path):
    cfg = _cfg(tmp_path)
    p = G.pasta(cfg)
    p.mkdir(parents=True)
    ids = list(G.por_id())[:3]
    for k, i in enumerate(ids):
        f = G._arquivo(G.por_id()[i], cfg)
        f.write_bytes(b"x" * 1000)
        import os
        os.utime(f, (1000 + k, 1000 + k))
    (p / "123_antigo.flac").write_bytes(b"x")
    assert G.podar(cfg, limite_mb=0.002) == 1
    assert not (p / "123_antigo.flac").exists() and not G._arquivo(G.por_id()[ids[0]], cfg).exists() and G._arquivo(G.por_id()[ids[2]], cfg).exists()


def test_edl_com_gravacao_respeita_o_contrato():
    import jsonschema

    from motor import config
    esq = json.loads((config.SCHEMAS / "edl.schema.json").read_text())
    edl = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text())
    G.vestir(edl["sfx"], edl["motion"], semente="contrato")
    assert edl["sfx"] and all(c.get("real") for c in edl["sfx"])
    jsonschema.validate(edl, esq)


@pytest.mark.parametrize("fx", ["whip", "mascara", "flash", "glitch", "fade", "impacto"])
def test_toda_transicao_tem_gravacao(fx):
    from motor import sfx_variado as V
    s = [{"t": 3.0, "som": "whoosh_curto", "g": -5, "pan": 0, "_transicao": {"fx": fx, "corte": 3.0}}]
    V.variar(s, semente="q")
    G.vestir(s, [], semente="q")
    assert s[0]["real"]["familia"] in G.PAPEIS[s[0]["real"]["papel"]]


def test_aquecimento_so_com_a_fila_vazia_e_um_processo_por_vez(dados, monkeypatch):
    import fcntl

    from motor import banco, config, worker
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    pediu = []
    monkeypatch.setattr(G, "aquecer", lambda c, n=0: pediu.append(n) or {"baixados": 1, "faltam": 0 if len(pediu) > 1 else 5})
    worker._aquecer_efeitos(cfg, pausa_s=0.0)
    assert pediu == [6, 6]                                              # parou quando a lista acabou
    with open(G.pasta(cfg) / ".aquecendo.lock", "w") as t:              # outro processo aquecendo: este nem começa
        fcntl.flock(t, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker._aquecer_efeitos(cfg, pausa_s=0.0)
    assert len(pediu) == 2
    con.execute("INSERT INTO jobs (id, etapa, projeto, alvo, estado, criado, atualizado) VALUES ('j1','montagem','p','v1','rodando',1,1)")
    con.commit()
    voltas = []

    class Parar:
        def wait(self, _s):
            voltas.append(1)
            return len(voltas) > 3
    worker._aquecer_efeitos(cfg, Parar(), pausa_s=0.0)
    assert len(pediu) == 2 and len(voltas) == 4                         # filme rodando: espera, não baixa


def _apoio(i, t0, t1, busca, **k):
    return {"id": f"PA{i}", "fonte": "x", "t0": t0, "t1": t1, "s0": 0, "vel": 1, "origem": "apoio", "reserva": {"busca": busca}, **k}


def test_conceito_sai_da_etiqueta_e_o_mais_especifico_ganha():
    C = G.conceito_de
    assert C("carne na brasa, churrasco em família") == "grelha"
    assert C("sal grosso caindo na picanha") == "sal"
    assert C("lenha virando brasa") == "brasa"
    assert C("família brindando na ceia") == "brinde"
    assert C(None, "hand slicing meat with a knife") == "faca"
    assert C("casal olhando o pôr do sol") is None                     # sem conceito: fica mudo, nunca um som qualquer
    assert C("escritório", "sala vazia") is None
    assert C("computador na mesa") == "teclado"


def test_imagem_de_apoio_ganha_o_som_do_que_mostra_e_ele_anda_com_o_plano():
    edl = {"projeto": "p", "fontes": {}, "sfx": [{"t": 1.0, "som": "impacto"}],
           "planos": [{"id": "P0", "t0": 0, "t1": 3}, _apoio(1, 3.0, 5.0, "picanha na brasa"), _apoio(2, 5.0, 6.5, "churrasco com amigos"),
                      _apoio(3, 9.0, 10.0, "brindando"), _apoio(4, 11.0, 12.0, "pessoa pensando"), _apoio(5, 13, 14, "churrasco", janela={"x": 0})]}
    assert G.vestir_apoios(edl) == 2
    f = [c for c in edl["sfx"] if (c.get("real") or {}).get("papel") == "foley"]
    assert [(c["t"], c["dur"]) for c in f] == [(3.0, 3.5), (9.0, 1.0)]       # dois planos de churrasco colados: um som só
    assert G.por_id()[f[0]["real"]["id"]]["c"] == "grelha" and f[0]["g"] < f[1]["g"] < -8
    antes = json.dumps(edl["sfx"], sort_keys=True)
    G.vestir_apoios(edl)
    assert json.dumps(edl["sfx"], sort_keys=True) == antes                      # montar de novo não acumula
    edl["planos"] = edl["planos"][:1]                                           # o conserto tirou o apoio: o som sai junto
    assert G.vestir_apoios(edl) == 0 and edl["sfx"] == [{"t": 1.0, "som": "impacto"}]


def test_filme_sem_apoio_de_fora_nao_muda():
    edl = {"projeto": "p", "sfx": [{"t": 1.0, "som": "impacto"}], "planos": [{"id": "P0", "t0": 0, "t1": 3, "cobertura": True}]}
    antes = json.dumps(edl)
    assert G.vestir_apoios(edl) == 0 and json.dumps(edl) == antes


def test_som_do_apoio_acaba_com_o_plano_e_sem_gravacao_fica_mudo(tmp_path, monkeypatch):
    from motor.etapas.montagem import trilha as TR
    cfg = _cfg(tmp_path)
    e = {"id": 990002, "f": "foley", "c": "grelha", "n": "grelha", "gr": "g", "a": 0.0, "p": 1.5, "b": 3.0, "g": 0.0, "e": 0.5}
    monkeypatch.setattr(G, "por_id", lambda: {990002: e})
    edl = {"duracao": 6.0, "formato": {"fps": 30}, "sfx": [{"t": 2.0, "som": "ar_sala", "g": 1, "dur": 1.0,
                                                            "real": {"id": 990002, "familia": "foley", "papel": "foley"}}]}
    fx, rel = TR.montar_sfx(edl, None, cfg)
    assert np.abs(fx).max() == 0 and rel["na_reserva"] == [990002]
    ruido = np.random.default_rng(1).standard_normal((SR * 3, 2)).astype(np.float32) * 0.1
    _por_no_cache(e, cfg, ruido)
    fx, rel = TR.montar_sfx(edl, None, cfg)
    ini, fim = int((2.0 + 1 / 30) * SR), int((3.0 + 1 / 30) * SR)
    assert rel["gravados"] == 1 and np.abs(fx[:ini - 10]).max() == 0 and np.abs(fx[fim + 10:]).max() == 0
    assert np.abs(fx[ini + SR // 4:fim - SR // 4]).mean() > 0.01               # começa no plano, não 1,5 s antes (o pico não manda aqui)


def test_rede_lenta_nao_cobra_a_espera_duas_vezes(tmp_path, monkeypatch):
    from motor.sons_reais import baixar as BX
    cfg = _cfg(tmp_path)
    tentou = []

    def lento(s, *a, **k):
        tentou.append(1)
        s.gasto = s.teto_s
        raise BX.Indisponivel("tempo esgotado")
    monkeypatch.setattr(BX, "arquivo_inteiro", lento)
    s = [{"t": float(k), "som": "impacto"} for k in range(3)]
    G.vestir(s, [], semente="z")
    G.preparar({"sfx": s}, cfg)
    n = len(tentou)
    r = G.preparar({"sfx": s}, cfg)                                    # a montagem, logo depois do portão
    assert n >= 1 and len(tentou) == n and len(r["faltaram"]) == 3


def test_montagem_que_tocou_a_reserva_e_refeita_quando_a_gravacao_chega(tmp_path, monkeypatch):
    from motor.etapas import montagem as M
    cfg = _cfg(tmp_path)
    e = {"id": 990003, "f": "impacto", "n": "x", "gr": "x", "a": 0.1, "p": 0.3, "b": 0.5, "g": 0.0, "e": 0.5}
    monkeypatch.setattr(G, "por_id", lambda: {990003: e})
    monkeypatch.setattr(M, "hash_obj", lambda *_: "h")
    monkeypatch.setattr(M.OV, "_versao_kit", lambda: "k")
    ant = {"edl_hash": "h", "versao": M.VERSAO, "kit": "k", "audio": {"sfx": {"na_reserva": [990003]}}}
    assert M.pode_reaproveitar(ant, {}, cfg) is True
    _por_no_cache(e, cfg, _sopro())
    assert M.pode_reaproveitar(ant, {}, cfg) is False
