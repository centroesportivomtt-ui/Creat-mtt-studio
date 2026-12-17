"""09/12: revisão independente do ajuste direto e do instante do player (achados 2, 3, 4, 5, 6, 7, 8 e 11). Um teste (ou
grupo) por achado; cada um falha no código de antes e passa no de agora. Nada fala com a rede: o leitor é simulado."""
import copy
import json

import pytest

from conversa_util import app_conversa, con, eventos, novo_projeto  # noqa: F401 (app_conversa é fixture)
from motor.etapas import ajuste_direto as AD
from test_ajuste_direto import _leitor, _tentar, base, etapa  # noqa: F401 (base e etapa são fixtures)


# ---------------- achado 2: o ponto do player chega ao diretor ----------------
def test_achado2_ponto_do_player_vai_no_prompt_do_diretor(base, dados):
    from motor.etapas import direcao as DIR
    from motor.memoria.loja import Loja
    corr = {"reprovacao": "tira esse trecho", "versao_anterior": "v1", "t_player": 5.3, "direcao_anterior": base["d"]}
    ponto = DIR.ponto_do_player(corr, base["edl"], base["cat"])
    assert ponto.startswith("0:05 (5.30 s); na fala F01.2 do bloco B2")
    corr["ponto_player"] = ponto
    _, _, txt = DIR.montar_prompt(Loja(), "", {"texto": "reel"}, correcao=corr)
    assert "O DONO APONTOU O PONTO 0:05 (5.30 s); na fala F01.2 do bloco B2" in txt and "da versão v1" in txt
    # sem o EDL da versão, o diretor recebe ao menos o tempo (m:ss truncado, como o player mostra)
    _, _, txt = DIR.montar_prompt(Loja(), "", {"texto": "reel"}, correcao={"reprovacao": "tira", "versao_anterior": "v1",
                                                                           "t_player": 59.99})
    assert "O DONO APONTOU O PONTO 0:59 (59.99 s)" in txt


def test_achado2_ajuste_que_cai_no_diretor_leva_o_ponto(etapa, monkeypatch):
    from motor.etapas import direcao as DIR
    pid, rodar, diretor, leitor, estado, _ = etapa
    estado["leitura"] = {"direto": False, "confianca": 0.4, "ops": [], "porque": "não sei qual trecho"}
    monkeypatch.setattr(AD, "ler_local", lambda *a, **k: None)     # 17/12 (onda 10): o caminho do leitor pago que cai no diretor
    prompts = []
    real = DIR.montar_prompt
    monkeypatch.setattr(DIR, "montar_prompt", lambda *a, **k: (lambda r: prompts.append(r[2]) or r)(real(*a, **k)))
    rodar("tira esse trecho", t=5.3)
    assert diretor == [1] and prompts
    assert "O DONO APONTOU O PONTO 0:05 (5.30 s); na fala F01.2 do bloco B2" in prompts[0]


# ---------------- achado 3: consertos da conferência que moram só no EDL ----------------
def _com_consertos(b):
    edl = copy.deepcopy(b["edl"])
    edl["legendas"]["y"] = 0.56                                     # zona segura: a legenda subiu duas vezes
    edl["tom_sala"] = dict(edl["tom_sala"], s0=30.0, s1=36.0)       # tom de sala trocado (o anterior tinha fala)
    return dict(b, edl=edl)


def test_achado3_ajuste_que_resolve_de_novo_leva_os_consertos_do_filme(base):
    b = _com_consertos(base)
    r = _tentar(b, "fala mais rápida", {"op": "vel_fala", "passos": 1}, consertos=["tom_sala_sem_voz", "zona_segura"])
    assert r["edl"]["legendas"]["y"] == 0.56 and r["edl"]["tom_sala"] == b["edl"]["tom_sala"]
    assert r["edl"]["origem"]["consertos_da_conferencia"] == ["tom_sala_sem_voz", "zona_segura"]
    assert r["edl"]["origem"]["consertos_reaplicados"]
    assert r["itens"] == ["Fala mais rápida (1,10x para 1,15x)"]          # o dono vê só o que pediu
    # só a música: o EDL é copiado (consertos junto) e a marca da linhagem continua para o próximo ajuste
    r = _tentar(b, "música mais baixa", {"op": "trilha_volume", "db": -3}, consertos=["zona_segura"])
    assert r["edl"]["legendas"]["y"] == 0.56 and r["edl"]["origem"]["consertos_da_conferencia"] == ["zona_segura"]


def test_achado3_conserto_preso_a_trecho_ou_linhagem_ilegivel_vai_ao_diretor(base):
    b = _com_consertos(base)
    with pytest.raises(AD.NaoDireto, match="preso a trecho"):
        _tentar(b, "fala mais rápida", {"op": "vel_fala", "passos": 1}, consertos=["voz_externa", "zona_segura"])
    with pytest.raises(AD.NaoDireto, match="não consegui ler"):
        _tentar(b, "fala mais rápida", {"op": "vel_fala", "passos": 1}, consertos=[AD.LINHAGEM_ILEGIVEL])
    # só a música não resolve de novo: o conserto preso a trecho viaja na cópia do EDL
    r = _tentar(b, "música mais baixa", {"op": "trilha_volume", "db": -3}, consertos=["voz_externa"])
    assert r["edl"]["origem"]["consertos_da_conferencia"] == ["voz_externa"]


def test_achado3_consertos_da_linhagem_segue_a_cadeia():
    from motor.etapas.direcao import consertos_da_linhagem

    def qa(*ids):
        return {"checagens": [{"id": i, "ok": False, "bloqueia": True} for i in ids] + [{"id": "estab_borda", "ok": False, "bloqueia": False}]}
    loja = {"saidas/p/v3/qa.json": qa("zona_segura", "fala_cortada"),
            "saidas/p/v3/edl.json": {"origem": {"conserto_local": {"de": "v2", "restantes": []}}},
            "saidas/p/v2/qa.json": qa("tom_sala_sem_voz"),
            "saidas/p/v2/edl.json": {"origem": {"consertos_da_conferencia": ["logo_100"]}}}

    def ler(k):
        if k not in loja:
            raise FileNotFoundError(k)
        return copy.deepcopy(loja[k])
    v4 = {"origem": {"conserto_local": {"de": "v3", "restantes": ["fala_cortada"]}}}
    assert consertos_da_linhagem(ler, "p", v4) == ["logo_100", "tom_sala_sem_voz", "zona_segura"]
    assert consertos_da_linhagem(ler, "p", {"origem": {"cerebro": "gemini"}}) == []
    assert consertos_da_linhagem(ler, "p", {"origem": {"conserto_local": {"de": "v9"}}}) == [AD.LINHAGEM_ILEGIVEL]


def test_achado3_etapa_com_conserto_preso_a_trecho_vai_ao_diretor(etapa):
    from motor.api.direcao import _armazem
    pid, rodar, diretor, leitor, _, cfg = etapa
    arm = _armazem(cfg)
    edl = arm.ler_json(f"saidas/{pid}/v1/edl.json")
    edl["origem"]["conserto_local"] = {"de": "v9", "feitos": ["som direto silenciado em P02"], "restantes": [], "seguidos": 1}
    arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
    arm.gravar_json(f"saidas/{pid}/v9/edl.json", {"origem": {"cerebro": "gemini"}})
    arm.gravar_json(f"saidas/{pid}/v9/qa.json", {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True}]})
    rodar()
    assert len(leitor) == 1 and diretor == [1]
    detalhes = [(e.get("dados") or {}).get("detalhe", "") for e in eventos(pid, "etapa_progresso") if e.get("mensagem") == AD.TEXTO_DIRETOR]
    assert any("preso a trecho" in d for d in detalhes)


# ---------------- achado 4: o chip de nome sai com a fala ----------------
def _bloco_com_duas_falas(b):
    d = copy.deepcopy(b["d"])
    d["blocos"][0]["falas"].append({"id": "F01.3"})
    return d


def test_achado4_chip_preso_a_fala_tirada_sai_ou_vai_para_outra_fala_da_pessoa(base):
    d = _bloco_com_duas_falas(base)
    op = [{"op": "remover_fala", "fala": "F01.1", "bloco": "B1"}]
    # a mesma pessoa (MARCOS) ainda fala no bloco: o chip passa para a fala dela
    ap = AD.aplicar(d, op, edl_ant=base["edl"], catalogo=base["cat"], pedido="tira esse trecho", t_player=1.0)
    assert ap.direcao["blocos"][0]["chips"] == [{"nome": "MARCOS", "funcao": "creat.MTT", "sobre": "F01.3"}]
    # quem sobrou no bloco é outra pessoa: o chip sai (antes ficava com sobre=None, no começo do bloco, sobre quem sobrou)
    cat = copy.deepcopy(base["cat"])
    next(f for c in cat["clipes"] for f in c["falas"] if f["id"] == "F01.3")["falante"] = "RUAN"
    ap = AD.aplicar(d, op, edl_ant=base["edl"], catalogo=cat, pedido="tira esse trecho", t_player=1.0)
    assert ap.direcao["blocos"][0]["chips"] == []


# ---------------- achado 5: o que o leitor devolve é conferido contra o pedido do dono ----------------
def test_achado5_palavra_nova_da_legenda_so_se_o_dono_ditou(base):
    with pytest.raises(AD.NaoDireto, match="ditada"):
        _tentar(base, "corrige a legenda dessa fala", {"op": "corrigir_palavra", "fala": "F01.2", "de": "inteligência",
                                                       "para": "garantia de lucro"})


@pytest.mark.parametrize("pedido,fala,t,vale", [
    ("música um pouco mais baixa", "F01.2", None, False),        # o leitor errou feio: nada no pedido aponta a fala
    ("tira essa fala", "F01.2", None, False),                    # "essa" sem o ponto do player
    ("tira esse trecho", "F01.2", 5.0, True),                    # o ponto do player cai na fala
    ("tira esse trecho", "F01.2", 1.0, False),                   # o ponto do player cai em outra fala
    ('tira a parte "capturando tudo"', "F01.1", None, True),     # citação entre aspas
    ("tira onde ele fala automação e inteligência", "F01.2", None, True),   # três palavras seguidas da fala
    ("tira a última fala", "F01.4", None, True),
    ("tira a última fala", "F01.2", None, False),
    ("tira a primeira fala", "F01.1", None, True),
])
def test_achado5_fala_a_tirar_tem_de_ser_apontada_pelo_dono(base, pedido, fala, t, vale):
    bloco = next(b["id"] for b in base["d"]["blocos"] if any(f["id"] == fala for f in b["falas"]))
    assert AD.alvo_apontado(fala, bloco, direcao_ant=base["d"], edl_ant=base["edl"], catalogo=base["cat"], pedido=pedido,
                            t_player=t) is vale
    if not vale:
        with pytest.raises(AD.NaoDireto, match="apontada"):
            _tentar(base, pedido, {"op": "remover_fala", "fala": fala}, t=t)


# ---------------- achado 6: o tempo_s só vale para a versão aberta no player ----------------
def _ajuste_pela_conversa(c, pid, contexto, versao, tid):
    from conversa_util import esperar_fim, ferramenta, mandar, texto
    from motor.conversa import falso
    falso.instalar([ferramenta("propor_ajuste", {"versao": versao, "o_que_mudar": "Tirar a fala daqui", "tempo_s": 12.48}, id_=tid),
                    texto("ok")])
    mandar(c, pid, "tira aqui", contexto=contexto)
    esperar_fim(pid, len(eventos(pid, "fala_dono")))
    return [e["dados"] for e in eventos(pid, "confirmacao") if e["dados"].get("tool_use_id") == tid][0]


def test_achado6_ponto_de_outra_versao_nao_vai_para_o_ajuste(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue"), ("v2", "entregue")])
        # o dono assiste à V1 para comparar e aponta 0:12; o ajuste tem de ser da V2 (a mais nova)
        conf = _ajuste_pela_conversa(c, pid, {"tela": "player", "versao": "v1", "t_player": 12.48}, "v2", "toolu_a")
        assert "tempo_s" not in conf and "era da v1" in conf["atencao"] and conf["vira_regra"] is False
        r = c.post(f"/v1/projetos/{pid}/conversa/confirmar", json={"tool_use_id": "toolu_a", "sim": True, "entrada_hash": conf["entrada_hash"]})
        assert r.status_code == 200
        k = con()
        try:
            job = k.execute("SELECT entrada FROM jobs WHERE projeto=? AND etapa='direcao'", (pid,)).fetchone()
        finally:
            k.close()
        assert "t_player" not in json.loads(job["entrada"])


def test_achado6_ponto_da_mesma_versao_continua(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue"), ("v2", "entregue")])
        conf = _ajuste_pela_conversa(c, pid, {"tela": "player", "versao": "v2", "t_player": 12.48}, "v2", "toolu_b")
        assert conf["tempo_s"] == 12.48 and "atencao" not in conf


# ---------------- achado 7: bloco vazio com cartão próprio não some em silêncio ----------------
def test_achado7_bloco_vazio_com_cartao_proprio_vai_ao_diretor(base):
    d = copy.deepcopy(base["d"])
    d["blocos"][2]["tese"] = ["CRIATIVIDADE", "É SOLUÇÃO"]
    with pytest.raises(AD.NaoDireto, match="o que o bloco mostra"):
        _tentar(dict(base, d=d), "tira a última fala", {"op": "remover_fala", "fala": "F01.4"})
    r = _tentar(base, "tira a última fala", {"op": "remover_fala", "fala": "F01.4"})     # sem cartão: o bloco sai como antes
    assert [b["id"] for b in r["direcao"]["blocos"]] == ["B1", "B2"]


# ---------------- achado 8: o instante com as casas decimais, m:ss truncado ----------------
def test_achado8_linha_da_tela_tem_os_segundos_exatos_e_o_mmss_do_player():
    from motor.conversa import acoes
    from motor.conversa.laco import _renderizar
    assert _renderizar("tira aqui", {"versao": "v1", "t_player": 12.48}) == "[versão aberta: v1 · t_player: 0:12 = 12.48 s]\ntira aqui"
    assert _renderizar("x", {"t_player": 59.99}) == "[t_player: 0:59 = 59.99 s]\nx"          # o player mostra 0:59, não 1:00
    assert _renderizar("x", {"t_player": 12}) == "[t_player: 0:12 = 12 s]\nx"
    assert acoes._mmss(12.6) == "0:12" and AD._mmss(12.6) == "0:12"


def test_achado8_borda_entre_falas_com_o_segundo_exato(base):
    """Com o segundo inteiro, o ponto perto da borda caía na fala vizinha; com as casas decimais, na fala apontada."""
    edl = copy.deepcopy(base["edl"])
    for v in edl["voz"]:
        if v["fala"] == "F01.1":
            v["t0"], v["t1"] = 11.0, 12.4
        elif v["fala"] == "F01.2":
            v["t0"], v["t1"] = 12.42, 13.5
    assert AD.instante(base["d"], edl, base["cat"], 12.48)["fala"] == "F01.2"
    assert AD.instante(base["d"], edl, base["cat"], round(12.48))["fala"] == "F01.1"   # o que o arredondamento fazia


# ---------------- achado 11: aviso da conferência não entra como "reprovou" ----------------
def test_achado11_conserto_manual_separa_reprovou_de_avisou(dados):
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    qa = {"checagens": [{"id": "frase_repetida", "ok": False, "bloqueia": True, "detalhe": "frase dita duas vezes"},
                        {"id": "estab_borda", "ok": False, "bloqueia": False, "detalhe": "ondulando em 2 plano(s)"},
                        {"id": "duracao", "ok": True, "bloqueia": True}]}
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao={"corrigir_qa": qa, "versao_anterior": "v3"})
    reprovou = next(x for x in txt.splitlines() if "reprovou" in x)
    assert "frase_repetida" in reprovou and "estab_borda" not in reprovou
    avisou = next(x for x in txt.splitlines() if "AVISOU" in x)
    assert "estab_borda" in avisou and "não segura a entrega" in avisou
    # a saída do job (já filtrada, sem o campo "bloqueia") continua valendo como reprovação
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao={"corrigir_qa": {"checagens": [{"id": "x", "ok": False}]},
                                                                       "versao_anterior": "v3"})
    assert "reprovou a versão v3: x" in txt and "AVISOU" not in txt
