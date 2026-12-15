"""Defeitos achados no teste do modo ULTRA no ar em 09/12 (projeto de teste do Super Kal) e os consertos."""
import copy
import json

import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, conserto_local, resolvedor
from motor.memoria.loja import Loja


def _edl(falante, d=None, **kw):
    an = analise(falante=falante)
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    return resolvedor.resolver(d or direcao(), cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def _chips(edl):
    return [m["props"]["nome"] for m in edl["motion"] if m["id"].startswith("chip_")]


def test_chip_da_equipe_so_com_a_pessoa_confirmada():
    """O diretor pôs "Ruan · creat.MTT" no representante do cliente. Nome de pessoa na tela é fato."""
    d = direcao()
    d["blocos"][0]["chips"] = [{"nome": "XANDE", "funcao": "creat.MTT"}, {"nome": "REPRESENTANTE", "funcao": "SUPER KAL"}]
    edl = _edl(None, copy.deepcopy(d))                       # ninguém identificado na voz, ninguém diz "Xande"
    assert _chips(edl) == ["REPRESENTANTE"]
    assert any("chip «XANDE» saiu" in a for a in edl["origem"]["avisos"])
    edl = _edl(None, copy.deepcopy(d), nomes_confirmados={"xande"})          # o dono citou no pedido
    assert _chips(edl) == ["Xande", "REPRESENTANTE"]


def test_chip_da_equipe_fica_com_voz_identificada_ou_nome_dito():
    assert _chips(_edl("MARCOS")) == ["Marcos"]              # voz identificada no catálogo
    d = direcao()
    d["blocos"][0]["chips"] = [{"nome": "RUAN", "funcao": "creat.MTT"}]
    assert _chips(_edl(None, copy.deepcopy(d))) == []        # a transcrição crua diz "voando", ninguém confirmou o Ruan
    from motor.etapas.resolvedor import Resolvedor
    r = Resolvedor.__new__(Resolvedor)
    r.nomes_confirmados = set()
    r.cat = {"clipes": [{"falas": [{"falante": None, "texto": "o Juan tá na filmagem"}], "momentos": []}]}
    assert r._equipe_confirmada() == {"RUAN"}                # nome dito na fala (o dono fala "Juan")
    r.cat = {"clipes": [{"falas": [], "momentos": [{"tipo": "xande montando o tripé"}]}]}
    assert r._equipe_confirmada() == {"XANDE"}               # momento do catálogo que cita a pessoa


# ---------------- conserto rápido da logo ----------------
def _qa_logo(*itens):
    return {"checagens": [{"id": "logo_100", "ok": False, "bloqueia": True, "valor": list(itens)}]}


def _edl_logo():
    return {"motion": [{"id": "fecho", "modelo": "fecho", "de": 10, "ate": 14,
                        "props": {"logo": "assets/marca/logo_creatMTT_studio_claro.svg", "logo_cliente": "marcas/super-kal/logo.png"}}],
            "qa": {"logos": [{"t": 11.0, "chave": "assets/marca/logo_creatMTT_studio_claro.svg"}, {"t": 11.0, "chave": "marcas/super-kal/logo.png"}]}}


def test_logo_png_de_versao_antiga_troca_pelo_vetor_sem_diretor():
    """A V3 do teste reprovou por `logo.png` e foi para o diretor (5 min e dinheiro) só por isso."""
    ruim = {"camada": "fecho", "logo": "logo.png", "vetor": False, "erro": "não é vetor"}
    pedidos = []
    novo, feitos, restantes = conserto_local.consertar(_edl_logo(), _qa_logo({"camada": "fecho", "logo": "x.svg", "vetor": True}, ruim),
                                                       vetor=lambda s: pedidos.append(s) or f"marcas/{s}/logo.svg")
    assert pedidos == ["super-kal"] and restantes == [] and feitos == ["logo de super-kal: o fecho passa a usar o vetor"]
    assert novo["motion"][0]["props"]["logo_cliente"] == "marcas/super-kal/logo.svg"
    assert [q["chave"] for q in novo["qa"]["logos"]] == ["assets/marca/logo_creatMTT_studio_claro.svg", "marcas/super-kal/logo.svg"]


def test_logo_sem_vetor_possivel_fica_e_vai_para_o_diretor():
    """15/12 (onda 3, "conserto nunca reduz camadas criativas"): antes a logo do cliente SAÍA do fecho para a conferência passar.
    Agora o conserto rápido não apaga: a logo fica e logo_100 volta como restante (o diretor ou o cadastro da marca resolve).
    O comportamento antigo continua existindo só pedido de propósito (consertar_logo(..., apagar=True))."""
    ruim = {"camada": "fecho", "logo": "logo.png", "vetor": False, "erro": "não é vetor"}
    for vetor in (lambda s: None, None, lambda s: 1 / 0):
        novo, feitos, restantes = conserto_local.consertar(_edl_logo(), _qa_logo(ruim), vetor=vetor)
        assert restantes == ["logo_100"] and feitos == []
        assert novo["motion"][0]["props"]["logo_cliente"] == "marcas/super-kal/logo.png" and len(novo["qa"]["logos"]) == 2
    edl = _edl_logo()
    assert "saiu do fecho" in conserto_local.consertar_logo(edl, None, apagar=True)[0] and "logo_cliente" not in edl["motion"][0]["props"]


def test_logo_com_outro_defeito_continua_indo_para_a_direcao():
    pequena = {"camada": "abre", "logo": "selo.png", "vetor": False, "erro": "ampliada 2,3x"}
    edl = _edl_logo()
    novo, feitos, restantes = conserto_local.consertar(edl, _qa_logo(pequena), vetor=lambda s: f"marcas/{s}/logo.svg")
    assert feitos == [] and restantes == ["logo_100"] and novo == edl


# ---------------- a tela diz quem dirigiu e o que mudou ----------------
def test_selo_usa_o_modelo_que_dirigiu_e_nao_o_formato_do_filme(tmp_path, monkeypatch):
    """A tela dizia "Anuncio Produto dirigiu": `origem.modelo` do EDL era o FORMATO do filme."""
    from motor.api import versoes as V

    class Arm:
        def __init__(self, arquivos):
            self.a = arquivos

        def ler_json(self, chave):
            if chave not in self.a:
                raise FileNotFoundError(chave)
            return self.a[chave]
    arm = Arm({"saidas/p/v1/edl.json": {"origem": {"cerebro": "gemini", "modelo": "anuncio-produto"}},
               "projetos/p/uso_1.json": {"cerebro": "gemini", "chamadas": [{"chamada": "diretor", "modelo": "gemini-4-neon"}]},
               "saidas/p/v2/edl.json": {"origem": {"cerebro": "gemini", "modelo": "anuncio-produto"}}})
    monkeypatch.setattr(V, "_leve", lambda a, chave, fazer: fazer(a.ler_json(chave)) if chave in a.a else None)
    vs = [{"id": "v1", "estado": "entregue", "criado": "2026-12-09T05:36:08Z"}, {"id": "v2", "estado": "entregue", "criado": "2026-12-09T05:37:00Z"}]
    V._origens(arm, "p", vs)
    assert vs[0]["origem"]["modelo"] == "gemini-4-neon" and "Anuncio" not in vs[0]["origem"]["quem"] and "dirigiu" in vs[0]["origem"]["quem"]
    assert vs[1]["origem"]["modelo"] is None and vs[1]["origem"]["quem"] == "Gemini dirigiu"     # sem registro de uso: só o cérebro


def test_linhagem_com_conserto_no_mesmo_segundo_da_reprovacao():
    """Os tempos do teste no ar: a V2 nasceu no MESMO segundo da reprovação da V1 e cada versão herdava a reprovação da avó."""
    import sqlite3
    from motor.api import versoes as V
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE eventos (id INTEGER PRIMARY KEY, projeto TEXT, ts TEXT, tipo TEXT, alvo TEXT, mensagem TEXT, dados TEXT)")
    fatos = [("2026-12-09T05:37:00Z", "v1", ["voz_externa", "cobertura_sintonia", "logo_100"]), ("2026-12-09T05:37:39Z", "v2", ["voz_externa", "logo_100"]),
             ("2026-12-09T06:19:28Z", "v3", ["logo_100"]), ("2026-12-09T06:25:05Z", "v4", ["voz_externa", "cobertura_sintonia"])]
    for ts, v, falhas in fatos:
        con.execute("INSERT INTO eventos (projeto, ts, tipo, alvo, mensagem, dados) VALUES ('p', ?, 'qa_reprovado', ?, '', ?)",
                    (ts, v, json.dumps({"checagens": [{"id": f, "ok": False} for f in falhas]})))
    vs = [{"id": f"v{i + 1}", "criado": c} for i, c in enumerate(["2026-12-09T05:36:08Z", "2026-12-09T05:37:00Z", "2026-12-09T06:18:39Z",
                                                                  "2026-12-09T06:24:23Z", "2026-12-09T06:25:05Z"])]
    lin = V._linhagem(con, "p", vs)
    assert {k: v["de"] for k, v in lin.items()} == {"v2": "v1", "v3": "v2", "v4": "v3", "v5": "v4"}
    assert lin["v4"]["conferencia"] == ["logo_100"] and lin["v5"]["conferencia"] == ["voz_externa", "cobertura_sintonia"]


@pytest.mark.parametrize("falhas, esperado", [
    (["gemini: a chamada falhou sem cobrar (RuntimeError: Gemini sem cota agora em nenhum modelo da fila: Gemini HTTP 429 (gemini-4-neon): {)",
      "anthropic: a chamada falhou sem cobrar (AuthenticationError: 401 invalid x-api-key (request_id: req_x))"],
     "o Gemini estava sem cota agora; o Claude está sem crédito ou sem chave válida"),
    (["gemini: custo previsto US$ 0.40 acima do teto de US$ 0.10 por versão (EDITOR_REVISAO_TETO_USD)"], "com o Gemini, o custo previsto fica acima do teto por versão"),
    ([], "ninguém respondeu"),
])
def test_olho_de_ia_fala_curto_com_o_dono(falhas, esperado):
    from motor.etapas.qa import olho_ia
    assert olho_ia._motivo_curto(falhas) == esperado


def test_faixa_de_correcao_usa_o_nome_que_o_dono_le():
    from motor.api.motivos_qa import TABELA, nome_curto
    from motor.etapas.qa import CHECAGENS
    assert nome_curto("voz_externa") == "voz de fora" and nome_curto("logo_100") == "logo" and nome_curto("nova_checagem") == "nova checagem"
    assert all("_" not in nome_curto(c) for c in CHECAGENS) and set(CHECAGENS) <= set(TABELA)


def test_versao_de_ajuste_direto_leva_selo_e_resumo(monkeypatch):
    from motor.api import versoes as V

    class Arm:
        a = {"saidas/p/v1/edl.json": {"origem": {"cerebro": "gemini"}},
             "saidas/p/v2/edl.json": {"origem": {"cerebro": "ajuste_direto", "direto": True, "de": "v1", "pedido": "abaixa a música",
                                                 "resumo": "Música 3 dB mais baixa", "mudancas": ["Música 3 dB mais baixa"]}}}
    monkeypatch.setattr(V, "_leve", lambda a, chave, fazer: fazer(a.a[chave]) if chave in a.a else None)
    vs = [{"id": "v1", "estado": "reprovada"}, {"id": "v2", "estado": "entregue"}]
    V._origens(Arm(), "p", vs)
    o = vs[1]["origem"]
    assert o["direto"] is True and o["resumo"] == "Música 3 dB mais baixa" and o["quem"] == "Ajuste direto, sem nova direção"
    assert o["mudancas"] == ["Música 3 dB mais baixa"] and "direto" not in vs[0]["origem"]


def _env_fala(trechos, dur=20.0, lim=-40.0):
    import numpy as np
    from motor import audio_fala as AF
    n = int(round(dur / AF.PASSO))
    db = np.full(n, -80.0)
    for a, b in trechos:
        db[int(round(a / AF.PASSO)):int(round(b / AF.PASSO))] = -20.0
    return {"db": db, "limiar": lim}


def test_comeco_em_fala_corrida_recua_ate_a_palavra_com_pausa_antes():
    """10/12 (ULTRA no ar): "...porque todo momento": corte em "todo", fala corrida, sem pausa perto. Antes: "nenhuma pausa
    achada" e o projeto caía no diretor. Agora o começo recua até "porque", que tem pausa antes."""
    from motor import audio_fala as AF
    from motor.etapas import conserto_local as CL
    env = _env_fala([(8.0, 11.0), (11.3, 14.5)])              # pausa de 300 ms antes de "porque"
    pal = [(11.3, 11.6), (11.6, 11.9), (11.9, 12.4), (12.4, 13.0)]   # porque / todo / momento / a empresa
    assert not AF.corte_inicial_ok(env, 11.6)[0]
    c = CL._varrer_inicio(env, 11.6, pal, None, 14.5)
    assert c is not None and 11.0 < c <= 11.3 and AF.corte_inicial_ok(env, c)[0]
    # a peça anterior da mesma câmera termina depois da pausa: não pode recuar para dentro dela
    assert CL._varrer_inicio(env, 11.6, pal, 11.4, 14.5) in (None,) or CL._varrer_inicio(env, 11.6, pal, 11.4, 14.5) > 11.4


def test_comeco_sem_nenhuma_pausa_por_perto_nao_inventa_corte():
    from motor.etapas import conserto_local as CL
    env = _env_fala([(0.0, 19.9)])                           # fala corrida do começo ao fim do arquivo, sem respiro
    pal = [(x / 2, x / 2 + 0.5) for x in range(0, 38)]
    assert CL._varrer_inicio(env, 9.0, pal, None, 18.0) is None
    env = _env_fala([(2.0, 18.0)])                           # o começo da frase (2,0 s) está a 7 s: recua até ele
    pal = [(x / 2, x / 2 + 0.5) for x in range(4, 36)]
    assert 1.8 <= CL._varrer_inicio(env, 9.0, pal, None, 18.0) <= 2.0


def test_direcao_parada_nao_grava_e_numero_tomado_passa_para_o_proximo():
    """10/12 (ULTRA no ar, v8): a direção cancelada pelo /parar gravou por cima do EDL que o dono tinha mandado na mesma v8."""
    import sqlite3
    from motor.etapas import direcao as D
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE jobs (id TEXT, estado TEXT)")
    con.execute("CREATE TABLE versoes (id TEXT, projeto TEXT)")
    con.execute("INSERT INTO jobs VALUES ('j1', 'rodando')")
    con.execute("INSERT INTO versoes VALUES ('v7', 'p'), ('v8', 'p')")       # a v8 chegou à mão enquanto a direção pensava

    class Arm:
        def existe(self, chave):
            return chave == "saidas/p/v9/edl.json"                          # e a pasta da v9 também já existe
    ctx = type("Ctx", (), {"con": con, "job": {"id": "j1"}})()
    assert D.antes_de_gravar(ctx, Arm(), "p", 8) == (10, "v10")
    assert D.antes_de_gravar(ctx, Arm(), "p", 11) == (11, "v11")
    con.execute("UPDATE jobs SET estado='cancelado' WHERE id='j1'")
    with pytest.raises(D.ErroDefinitivo, match="parado a pedido"):
        D.antes_de_gravar(ctx, Arm(), "p", 11)
