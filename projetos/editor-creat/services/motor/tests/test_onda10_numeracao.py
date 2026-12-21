"""17/12 (onda 10, regra do dono): "teve alguma correção, faz a correção pontual ali no ajuste, ou faz a troca e não ter essas
repetições de V1, V2, V3, V4, V5, V6, V8, V9, V26, V28, não existe isso".

O dono vê só as versões que passaram, numeradas sem buraco (V1, V2...) na ordem em que apareceram. O id técnico (vN: pasta,
banco, jobs) continua contando cada tentativa interna, mas nunca chega a ele: API do projeto e das versões, mesa ao vivo,
"precisa de você", aviso no celular, nome do arquivo no Dropbox e na página de entregas, ficha da conversa.

Caso real: "A linha que vira filme" (p_03f1398673). Visíveis até a v19; v20 a v28 foram tentativas internas (v26, v27 e v28
barradas no portão pela mesma fala colada); a próxima versão mostrada sairia "V29". Com a onda 10 ela sai com o número seguinte
ao que o dono viu."""
from __future__ import annotations

import json
import sqlite3

import pytest

from motor import banco, config, pipeline

PID = "p_03f1398673"


def _con():
    return banco.conectar(config.carregar().banco)


def _linhas(visiveis, internas, extra=()):
    out = [{"id": v, "estado": "reprovada", "criado": f"2026-12-17T10:{int(v[1:]):02d}:00Z"} for v in visiveis]
    out += [{"id": v, "estado": "tentativa_reprovada", "criado": f"2026-12-17T10:{int(v[1:]):02d}:00Z"} for v in internas]
    out += list(extra)
    return out


INTERNAS = [f"v{n}" for n in range(20, 29)]


# ---------------------------------------------------------------- o número (função pura)
def test_caso_real_proxima_mostrada_e_v20_nao_v29():
    vis = [f"v{n}" for n in range(1, 20)]
    linhas = _linhas(vis, INTERNAS, [{"id": "v29", "estado": "entregue", "criado": "2026-12-17T11:00:00Z"}])
    num = banco.numeros_mostrados({"internas": []}, linhas)
    assert num["v29"] == 20 and banco.rotulo(num, "v29") == "V20"
    assert [num[v] for v in vis] == list(range(1, 20))        # as que o dono já viu não mudam
    assert not set(INTERNAS) & set(num)                        # tentativa interna não ganha número


def test_visiveis_v16_a_v19_numeracao_sem_buraco():
    """Só v16..v19 visíveis (o resto nunca apareceu) + internas v20..v28: a próxima é a seguinte às visíveis, sem buraco."""
    linhas = _linhas(["v16", "v17", "v18", "v19"], INTERNAS, [{"id": "v29", "estado": "entregue", "criado": "2026-12-17T11:00:00Z"}])
    num = banco.numeros_mostrados({}, linhas)
    assert [num[v] for v in ("v16", "v17", "v18", "v19", "v29")] == [1, 2, 3, 4, 5]
    assert max(num.values()) == len(num)                       # sem buraco


def test_interna_pela_lista_do_projeto_tambem_fica_de_fora():
    linhas = [{"id": "v1", "estado": "entregue", "criado": "a"}, {"id": "v2", "estado": "montando", "criado": "b"},
              {"id": "v3", "estado": "entregue", "criado": "c"}]
    num = banco.numeros_mostrados({"internas": ["v2"]}, linhas)
    assert num == {"v1": 1, "v3": 2}


def test_numero_gravado_nunca_muda_e_o_novo_continua_do_maior():
    """Versão vista não muda de número nem se outra some do banco; a nova pega o seguinte ao maior já visto."""
    dados = {banco.NUMEROS: {"v1": 1, "v5": 2, "v9": 3}}
    linhas = [{"id": "v5", "estado": "reprovada", "criado": "b"}, {"id": "v9", "estado": "entregue", "criado": "c"},
              {"id": "v12", "estado": "entregue", "criado": "d"}]           # a v1 foi apagada
    assert banco.numeros_mostrados(dados, linhas) == {"v5": 2, "v9": 3, "v12": 4}


def test_texto_tecnico_vira_numero_do_dono_e_interna_some():
    num = {"v19": 19, "v29": 20}
    internas = {"v27"}
    assert banco._sem_numero("A V29 foi enviada ao Dropbox.", internas, num) == "A V20 foi enviada ao Dropbox."
    assert banco._sem_numero("versão v29 pronta, veio da v19", internas, num) == "versão v20 pronta, veio da v19"
    assert banco._sem_numero("A V27 não passou", internas, num) == "A tentativa interna não passou"
    assert banco.para_o_dono("Corrigindo sozinho a V29: fala cortada.", set(), num) == "Corrigindo sozinho a V20: fala cortada."
    assert banco.para_o_dono("sem número", set(), num) == "sem número"
    assert banco.para_o_dono(None, set(), num) is None


# ---------------------------------------------------------------- no banco: liberar grava o número
def _semear(con, *, visiveis, internas, nova=None, dados=None):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, tipo_video, criado, atualizado, dados) VALUES (?,?,?,?,?,?,?)",
                (PID, "A linha que vira filme", "conferindo", None, t, t,
                 json.dumps({"internas": list(internas) + ([nova] if nova else []), **(dados or {})})))
    for v in visiveis:
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, PID, "reprovada", f"2026-12-17T10:{int(v[1:]):02d}:00Z"))
    for v in internas:
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)",
                    (v, PID, "tentativa_reprovada", f"2026-12-17T10:{int(v[1:]):02d}:00Z"))
    if nova:
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (nova, PID, "aprovada_qa", "2026-12-17T11:00:00Z"))


def _dados(con):
    return json.loads(con.execute("SELECT dados FROM projetos WHERE id=?", (PID,)).fetchone()["dados"])


def test_liberar_interna_grava_o_numero_seguinte_ao_que_o_dono_viu(dados):
    con = _con()
    try:
        _semear(con, visiveis=[f"v{n}" for n in range(16, 20)], internas=INTERNAS, nova="v29")
        assert banco.rotulo_do_projeto(con, PID, "v29") is None           # ainda interna: nenhum número para o dono
        pipeline.liberar_interna(con, PID, "v29")
        d = _dados(con)
        assert d[banco.NUMEROS] == {"v16": 1, "v17": 2, "v18": 3, "v19": 4, "v29": 5}
        assert banco.rotulo_do_projeto(con, PID, "v29") == "V5"
        # a próxima rodada: mais 3 internas e a v33 passa -> V6 (a v29 não muda)
        for v in ("v30", "v31", "v32"):
            con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, PID, "tentativa_reprovada", f"2026-12-17T12:{v[1:]}:00Z"))
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v33',?,'aprovada_qa','2026-12-17T13:00:00Z')", (PID,))
        pipeline.marcar_interna(con, PID, "v33")
        pipeline.liberar_interna(con, PID, "v33")
        assert _dados(con)[banco.NUMEROS]["v33"] == 6 and _dados(con)[banco.NUMEROS]["v29"] == 5
    finally:
        con.close()


def test_eventos_saem_com_o_numero_do_dono(dados):
    con = _con()
    try:
        _semear(con, visiveis=[f"v{n}" for n in range(1, 20)], internas=INTERNAS, nova="v29")
        pipeline.liberar_interna(con, PID, "v29")
        banco.emitir(con, PID, "aviso", alvo="v29", mensagem="A V29 foi enviada ao Dropbox (A linha - versao 20.mp4).")
        banco.emitir(con, PID, "estado", mensagem="Corrigindo sozinho a V29: fala cortada.")
        evs = banco.eventos_desde(con, PID, 0)
        envio = next(e for e in evs if e["tipo"] == "aviso")
        assert envio["mensagem"].startswith("A V20 foi enviada") and envio["numero_mostrado"] == 20
        assert envio["alvo"] == "v29"                               # técnico: o site abre a versão por ele
        validar = pytest.importorskip("validar")
        assert all(validar.erros("evento", e) == [] for e in evs)   # `numero_mostrado` está no contrato do evento
        assert any(e["mensagem"] == "Corrigindo sozinho a V20: fala cortada." for e in evs)
        gravado = con.execute("SELECT mensagem FROM eventos WHERE tipo='aviso' AND projeto=?", (PID,)).fetchone()["mensagem"]
        assert "V29" in gravado                                     # o banco guarda o técnico: a troca é só na leitura (nunca duas vezes)
    finally:
        con.close()


def test_precisa_de_voce_nao_conta_tentativas_internas(dados):
    con = _con()
    try:
        _semear(con, visiveis=["v19"], internas=["v26", "v27"], nova=None)
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v28',?,'reprovada_qa','2026-12-17T11:00:00Z')", (PID,))
        d = _dados(con)
        d["internas"].append("v28")
        laco = {"tentativas": [{"versao": "v26"}, {"versao": "v27"}, {"versao": "v28"}]}
        saida = {"checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "B6 corta «gestão»",
                                "valor": {"problemas": [{"id": "B6", "onde": "fim", "fonte": "C03", "s": 126.0, "palavra": "gestão"}]}}]}
        pipeline._precisa_de_voce(con, PID, "v28", saida, d, laco)
        pv = _dados(con)["precisa_de_voce"]
        assert pv["frase"].startswith("Parei antes de gastar mais: ")
        assert "tentativa" not in pv["frase"] and "v28" not in pv["frase"].lower()
        assert pv["versao_tecnica"] == "v28"
    finally:
        con.close()


# ---------------------------------------------------------------- API
@pytest.fixture()
def cli(dados, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    monkeypatch.setenv("MOTOR_TOKEN", "tok-onda10")
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    c = TestClient(criar())
    c.headers.update({"Authorization": "Bearer tok-onda10"})
    return c


def test_api_projeto_e_versoes_mostram_v20_e_nunca_v29(cli):
    con = _con()
    try:
        _semear(con, visiveis=[f"v{n}" for n in range(16, 20)], internas=INTERNAS, nova="v29",
                dados={"usuario": "marcos"})
        con.execute("UPDATE versoes SET estado='entregue' WHERE projeto=? AND id='v29'", (PID,))
        pipeline.liberar_interna(con, PID, "v29")
        banco.enfileirar(con, "dropbox", PID, "v29")
        con.execute("UPDATE jobs SET estado='falhou', erro='a V29 não tem filme final' WHERE projeto=? AND alvo='v29'", (PID,))
    finally:
        con.close()
    p = cli.get(f"/v1/projetos/{PID}").json()
    nums = {v["id"]: (v["numero_mostrado"], v["rotulo"]) for v in p["versoes"]}
    assert nums == {"v16": (1, "V1"), "v17": (2, "V2"), "v18": (3, "V3"), "v19": (4, "V4"), "v29": (5, "V5")}
    assert all(t["id"] in INTERNAS for t in p["tentativas_tecnicas"])
    job = next(j for j in p["jobs"] if j["etapa"] == "dropbox")
    assert job["erro"] == "a V5 não tem filme final"
    lista = cli.get(f"/v1/projetos/{PID}/versoes").json()["versoes"]
    assert [(v["id"], v["numero_mostrado"], v["rotulo"]) for v in lista][-1] == ("v29", 5, "V5")
    assert not any(v["id"] in INTERNAS for v in lista)


# ---------------------------------------------------------------- entrega, aviso, conversa, tela
def test_dropbox_e_aviso_levam_o_numero_do_dono(dados):
    from motor import avisos_push
    from motor.etapas.dropbox import nomes
    # 17/12 (onda 11): padrão da casa "Empresa - nome do vídeo - V<n>" (o número do dono continua)
    assert nomes({}, "A linha que vira filme", "v29", 5) == ("creat.MTT - A linha que vira filme - filme final ajustado 4.mp4",
                                                              "creat.MTT - A linha que vira filme - filme final ajustado 4 capa.jpg")
    con = _con()
    try:
        _semear(con, visiveis=["v19"], internas=INTERNAS, nova="v29")
        pipeline.liberar_interna(con, PID, "v29")
    finally:
        con.close()
    cfg = config.carregar()
    assert avisos_push._rotulo(cfg, PID, "v29") == "V2"
    assert avisos_push._rotulo(cfg, PID, "v27") is None              # tentativa interna: o aviso sai sem número
    assert avisos_push.montar("pronta", PID, "A linha", "V2")["corpo"] == "A linha · V2"


def test_conversa_e_tela_falam_pelo_numero_do_dono(dados):
    from motor.api._tela import Visiveis
    from motor.conversa import laco
    con = _con()
    try:
        _semear(con, visiveis=["v19"], internas=INTERNAS, nova="v29")
        pipeline.liberar_interna(con, PID, "v29")
        vis = Visiveis(con)
        assert vis.rotulo(PID, "v29") == "V2" and vis.rotulo(PID, "v27") is None
        assert vis.texto(PID, "trilha nova na V29; a V27 tinha a fala colada") == "trilha nova na V2; a tentativa interna tinha a fala colada"
    finally:
        con.close()
    cfg = config.carregar()
    rot = laco._rotulo_aberta(cfg, PID, {"versao": "v29"})
    assert rot == "V2"
    assert laco._renderizar("tira aqui", {"versao": "v29", "versao_rotulo": rot}) == "[versão aberta: V2 (id v29)]\ntira aqui"
    assert laco._renderizar("tira aqui", {"versao": "v1"}) == "[versão aberta: v1]\ntira aqui"     # sem número: como antes


def test_banco_ilegivel_nao_derruba_a_leitura():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    assert banco.numeros_do_projeto(con, PID) == {}
    assert banco.rotulo_do_projeto(con, PID, "v29") is None
