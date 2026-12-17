"""Onda 10, frente C (17/12): correção pontual sem rodada.

Regra do dono (17/12): "teve alguma correção, faz a correção pontual ali no ajuste, ou faz a troca e não ter essas repetições".
Caso real (p_03f1398673, «A linha que vira filme»): v26, v27 e v28 barradas no portão pelo MESMO motivo e no MESMO lugar (fala
colada em C03 ~126 s, «gestão»); o conserto cedeu ao diretor, o diretor devolveu o mesmo trecho, e só na 3a o editor perguntou
«tiro esse trecho?». As travas daqui:
1. conserto: a ponta sem saída local sai do filme NA MESMA VOLTA (tirar e emendar, qa.riscos) quando o roteiro fecha sem ela;
   a ponta que voltou não repete estratégia (vai direto a tirar);
2. pipeline: a mesma checagem no mesmo ponto em 3 tentativas seguidas para a rodada; e o diretor pago não refaz a tentativa
   que ele mesmo fez e voltou no mesmo ponto (direcao.diretor_repetiria);
3. ajuste do dono pontual (tirar/abaixar a música, fala mais rápida, «tira essa fala» no player) lido pela regra fixa, sem leitor
   pago nem diretor, aplicado no EDL da versão mostrada.
"""
from __future__ import annotations

import copy
import json

import pytest
from conversa_util import app_conversa  # noqa: F401 (fixture do `etapa`)
from test_ajuste_direto import base, etapa  # noqa: F401 (fixtures)
from test_onda7_portao import FALA_B6, _estado, _projeto

from motor import banco, config, pipeline
from motor.etapas import ajuste_direto as AD
from motor.etapas import conserto_local as CL
from motor.etapas import direcao as DIR


# ================================================================== 1. conserto: tirar na mesma volta
def _v(i, bloco, t0, t1):
    return {"id": i, "bloco": bloco, "fonte": "A", "s0": 10.0 + t0, "s1": 10.0 + t1, "t0": t0, "t1": t1, "vel": 1.0, "texto": f"fala {i}"}


def _edl() -> dict:
    """O filme do teste de `pode_tirar` (onda 8): V2 e V3 no meio, o roteiro fecha sem elas; V1 é o gancho."""
    return {"duracao": 20.0, "fontes": {"A": {}}, "origem": {},
            "blocos": [{"id": "B1", "funcao": "gancho", "t0": 0, "t1": 4}, {"id": "B2", "funcao": "prova", "t0": 4, "t1": 8},
                       {"id": "B3", "funcao": "emocao", "t0": 8, "t1": 12}, {"id": "B4", "funcao": "convite", "t0": 12, "t1": 20}],
            "voz": [_v("V1", "B1", 0.5, 3.5), _v("V2", "B2", 4.2, 7.4), _v("V3", "B3", 8.0, 11.5), _v("V4", "B4", 12.0, 14.0),
                    _v("V5", "B4", 14.5, 19.0)],
            "planos": [{"id": "P1", "fonte": "A", "t0": 0.0, "t1": 5.0, "s0": 10.5, "vel": 1.0},
                       {"id": "P2", "fonte": "A", "t0": 5.0, "t1": 7.6, "s0": 15.0, "vel": 1.0},
                       {"id": "P3", "fonte": "A", "t0": 7.6, "t1": 12.0, "s0": 30.0, "vel": 1.0},
                       {"id": "P4", "fonte": "A", "t0": 12.0, "t1": 20.0, "s0": 22.0, "vel": 1.0}],
            "motion": [], "fx": [], "sfx": [], "legendas": {"palavras": [[4.3, 4.8, "fala", 0], [8.1, 8.5, "fala", 0]]},
            "trilha": {"acorde_final": 18.8, "emendas": [[0.0, 0.0, 20.0, 0.0]]}}


def _fala_colada(vid: str, onde: str, s: float) -> dict:
    return {"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "fala colada sem pausa",
            "valor": {"problemas": [{"id": vid, "onde": onde, "fonte": "A", "s": s, "t": s - 10.0, "palavra": "gestão",
                                     "motivo": "a fala continua colada", "reguas": ["audio_fala"]}]}}


@pytest.fixture
def sem_saida_local(monkeypatch):
    """Nenhuma saída local acha ponto (como em C03 ~126 s): pausa, recuo limpo, estender até o fim de frase e outra tomada
    recusam. Conta quantas vezes cada uma foi chamada (a ponta que voltou não pode repeti-las)."""
    from motor.etapas.montagem import cortes as C
    chamadas = {"pausa": 0, "recuo": 0, "estender": 0, "tomada": 0}

    def pausa(*a, **k):
        chamadas["pausa"] += 1
        return {}, ["sem pausa que passe na régua"]

    def recuo(*a, **k):
        chamadas["recuo"] += 1
        return {}, []

    def estender(*a, **k):
        chamadas["estender"] += 1
        return {"recusa": "sem fim de frase limpo em 6 s"}

    def tomada(*a, **k):
        chamadas["tomada"] += 1
        return None
    monkeypatch.setattr(CL, "remedir", lambda *a, **k: {})
    monkeypatch.setattr(CL, "_Ouvido", lambda *a, **k: object())
    monkeypatch.setattr(CL, "envelopes_da_conferencia", lambda edl, fontes, cfg=None: ({"A": {}}, {"A": 0.0}))
    monkeypatch.setattr(C, "palavras", lambda fontes, fid: [])
    monkeypatch.setattr(CL, "forcar_cortes", lambda *a, **k: {})
    monkeypatch.setattr(CL, "validar_pela_conferencia", pausa)
    monkeypatch.setattr(CL, "recuar_limpo", recuo)
    monkeypatch.setattr(CL, "estender_limpo", estender)
    monkeypatch.setattr(CL, "outra_tomada", tomada)
    return chamadas


def test_ponta_sem_saida_local_sai_na_mesma_volta_sem_diretor_e_fica_nos_riscos(sem_saida_local):
    """v26 do caso real: as saídas locais falham. Antes o conserto devolvia o EDL intacto e cedia a volta ao diretor pago (que
    devolveu o mesmo trecho na v27). Agora a peça sai e o filme emenda na fala seguinte já nesta volta, com a retirada dita em
    qa.riscos e anotada na memória (a próxima volta não tenta de novo)."""
    edl = _edl()
    novo, feitos, rest = CL.consertar(edl, {"checagens": [_fala_colada("V2", "fim", 17.4)]}, fontes=object())
    assert rest == [] and "cede_ao_diretor" not in CL.DIAGNOSTICO
    assert len(feitos) == 1 and feitos[0].startswith("V2 («fala V2») saiu do filme")
    assert [x["id"] for x in novo["voz"]] == ["V1", "V3", "V4", "V5"] and novo["duracao"] < edl["duracao"]
    assert any(r.startswith("um trecho de fala saiu do filme no conserto («fala V2»") for r in novo["qa"]["riscos"])
    tentou = novo["origem"][CL.MEMORIA]["tentou"]["fala_cortada:A@17:fim"]
    assert tentou[-1] == CL.SAIDA_TIRAR and set(CL.SAIDAS_LOCAIS) - {"juntar_vizinha", "fim_medido"} <= set(tentou)       # todas as locais, depois tirar, numa volta só
    assert all(n == 1 for n in sem_saida_local.values())                             # cada saída local tentada UMA vez
    assert [x["id"] for x in edl["voz"]] == ["V1", "V2", "V3", "V4", "V5"]             # o EDL de entrada não muda


def test_ponta_que_o_roteiro_nao_dispensa_ainda_vai_ao_diretor_com_o_porque(sem_saida_local):
    """O gancho (1a fala) não sai sem o dono: sem saída local e sem poder tirar, o diretor ainda tem a vez (como antes), e o
    diagnóstico diz por que não deu para tirar."""
    edl = _edl()
    novo, feitos, rest = CL.consertar(edl, {"checagens": [_fala_colada("V1", "fim", 13.5)]}, fontes=object())
    assert feitos == [] and rest == ["fala_cortada"] and novo["voz"] == edl["voz"]
    assert "fala_cortada:A@13:fim" in CL.DIAGNOSTICO["cede_ao_diretor"]
    assert "não dá para tirar: é a primeira fala do filme (o gancho)" in CL.DIAGNOSTICO["fala_cortada_regua"]


def test_ponta_que_voltou_nao_repete_estrategia_e_vai_direto_a_tirar(sem_saida_local):
    """A mesma ponta voltou depois do conserto anterior (`repetidos`): nenhuma saída local é tentada de novo (repetir é proibido)
    e o diretor não é chamado: a próxima saída, tirar o trecho, entra nesta volta."""
    edl = _edl()
    a = "fala_cortada:A@17:fim"
    edl["origem"][CL.MEMORIA] = {"alvos": [a], "tentou": {a: ["pausa", "recuo_limpo"]}}
    novo, feitos, rest = CL.consertar(edl, {"checagens": [_fala_colada("V2", "fim", 17.4)]}, fontes=object())
    assert rest == [] and len(feitos) == 1 and "saiu do filme" in feitos[0]
    assert sem_saida_local == {"pausa": 0, "recuo": 0, "estender": 0, "tomada": 0}
    assert novo["origem"][CL.MEMORIA]["tentou"][a] == ["pausa", "recuo_limpo", CL.SAIDA_TIRAR]


# ================================================================== 2. pipeline: proibido repetir
def _reprovar(con, pid: str, alvo: str, checagens: list[dict], estrategia: str | None = "conserto_local"):
    con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (alvo, pid, "montando", banco.agora_iso()))
    if estrategia:                                  # o que `depois` grava quando a direção devolve a versão
        def mexer(d):
            d.setdefault(pipeline.ESTRATEGIAS, {})[alvo] = estrategia
        pipeline._mexer_dados(con, pid, mexer)
    pipeline.marcar_interna(con, pid, alvo)
    pipeline.reprovou(con, {"projeto": pid, "alvo": alvo}, {"aprovado": False, "portao": True, "checagens": checagens}, onde="portao")


def _jobs_direcao(con, pid: str) -> list[dict]:
    return [json.loads(r["entrada"] or "{}") for r in con.execute(
        "SELECT entrada FROM jobs WHERE projeto=? AND etapa='direcao' ORDER BY rowid", (pid,))]


def test_mesmo_ponto_em_tres_tentativas_seguidas_para_a_rodada(dados):
    """v26, v27, v28 barradas pelo MESMO motivo no MESMO lugar. A v27 (repetiu a v26) volta com `repetiu` para a direção não pagar
    o mesmo caminho; a v28 (3a seguida, a estratégia diferente também falhou) para a rodada e pergunta ao dono, mesmo com cota
    (6 tentativas) sobrando. Antes, cada repetição gastava mais um número de versão até o teto."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, "pr")
    _reprovar(con, "pr", "v26", [FALA_B6])
    assert _estado(con, "pr")[0] == "dirigindo" and "repetiu" not in _jobs_direcao(con, "pr")[-1]
    _reprovar(con, "pr", "v27", [FALA_B6], estrategia="gemini")
    assert _estado(con, "pr")[0] == "dirigindo" and _jobs_direcao(con, "pr")[-1]["repetiu"] == ["fala_cortada"]
    _reprovar(con, "pr", "v28", [FALA_B6], estrategia="conserto_local")
    est, d = _estado(con, "pr")
    assert est == "reprovado_qa" and d["precisa_de_voce"]["frase"].startswith("Parei antes de gastar mais: ")
    assert d["laco"]["travou"] == ["fala_cortada"] and d["laco"]["seguidas"] == {"fala_cortada": 3}
    assert _jobs_direcao(con, "pr")[-1]["versao_anterior"] == "v27"               # nenhuma volta depois da v28 enfileirada
    assert pipeline.cota_da_volta(0, 2, onde="portao") is True                     # parou pela trava, não pela cota


def test_ponto_diferente_ou_caminho_desconhecido_nao_trava(dados):
    """Outro ponto zera a sequência; tentativa sem caminho conhecido (versão de antes da onda 10) não conta."""
    d = {pipeline.ESTRATEGIAS: {"v1": "gemini", "v2": "conserto_local", "v3": "conserto_local"}}
    em = (lambda t: {"aprovado": False, "checagens": [{"id": "zona_segura", "ok": False, "valor": {"t": t}}]})
    pipeline.registrar_tentativa(d, "v1", em(10.0), nova_rodada=True)
    pipeline.registrar_tentativa(d, "v2", em(10.2), nova_rodada=False)
    lc = pipeline.registrar_tentativa(d, "v3", em(30.0), nova_rodada=False)
    assert lc["seguidas"] == {"zona_segura": 1} and pipeline.travadas(lc) == []
    d2 = {}
    for v in ("v1", "v2", "v3"):
        lc = pipeline.registrar_tentativa(d2, v, em(10.0), nova_rodada=v == "v1")
    assert lc["repetida"] == ["zona_segura"] and lc["seguidas"] == {} and pipeline.travadas(lc) == []


class _Arm:
    def __init__(self, edls: dict):
        self.edls = edls

    def ler_json(self, chave):
        if chave not in self.edls:
            raise FileNotFoundError(chave)
        return self.edls[chave]


def test_diretor_pago_nao_refaz_a_propria_tentativa_que_voltou_no_mesmo_ponto():
    """A v27 veio do diretor e voltou no mesmo ponto da v26: outra direção paga seria a mesma tentativa. Se a anterior veio do
    conserto local (ou do ajuste direto, ou de corte à mão), o diretor ainda pode ser a estratégia diferente."""
    arm = _Arm({"saidas/p/v27/edl.json": {"origem": {"cerebro": "gemini"}},
                "saidas/p/v28/edl.json": {"origem": {"cerebro": "conserto_local"}}})
    assert DIR.diretor_repetiria(arm, "p", {"corrigir_qa": {"aprovado": False}, "versao_anterior": "v27", "repetiu": ["fala_cortada"]})
    assert DIR.diretor_repetiria(arm, "p", {"corrigir_qa": {"aprovado": False}, "versao_anterior": "v28", "repetiu": ["fala_cortada"]}) == ""
    assert DIR.diretor_repetiria(arm, "p", {"corrigir_qa": {"aprovado": False}, "versao_anterior": "v27"}) == ""                 # não repetiu
    assert DIR.diretor_repetiria(arm, "p", {"reprovacao": "x", "versao_anterior": "v27", "repetiu": ["x"]}) == ""   # pedido do dono
    assert DIR.diretor_repetiria(arm, "p", {"corrigir_qa": {"aprovado": False}, "versao_anterior": "v99", "repetiu": ["x"]}) == ""   # sem o EDL


# ================================================================== 3. ajuste pontual do dono, sem custo
def _ler(b, pedido, t=None):
    return AD.ler_local(pedido, direcao_ant=b["d"], edl_ant=b["edl"], catalogo=b["cat"], t_player=t)


def test_leitor_local_le_so_o_pedido_pontual_inteiro(base):
    assert _ler(base, "tira a música")["ops"] == [{"op": "tirar_trilha"}]
    assert _ler(base, "Música mais baixa, por favor")["ops"] == [{"op": "trilha_volume", "db": -3}]
    assert _ler(base, "abaixa bem a trilha")["ops"] == [{"op": "trilha_volume", "db": -6}]
    assert _ler(base, "aumenta a música")["ops"] == [{"op": "trilha_volume", "db": 3}]
    assert _ler(base, "fala mais rápida")["ops"] == [{"op": "vel_fala", "passos": 1}]
    assert _ler(base, "música mais baixa e fala mais devagar")["ops"] == [{"op": "trilha_volume", "db": -3}, {"op": "vel_fala", "passos": -1}]
    r = _ler(base, "tira esse trecho", t=5.0)
    assert r["ops"] == [{"op": "remover_fala", "fala": "F01.2", "bloco": "B2"}] and r["confianca"] == 1.0 and r["direto"] is True
    assert AD.decidir(r) is None
    # dúvida: fica para o caminho de sempre
    assert _ler(base, "tira esse trecho") is None                                  # sem o player parado num ponto
    assert _ler(base, "tira a música e coloca o Ruan antes do Marcos") is None     # sobrou intenção
    assert _ler(base, "muda o começo") is None and _ler(base, "troca a música") is None
    assert _ler(base, "corrige «creit» para «creat»") is None                      # ditado entre aspas: leitor de sempre
    assert _ler(base, "tira a música e abaixa a música") is None                   # contraditório
    # revisão: «tira isso» com o player parado pode ser o texto, a logo ou o b-roll da tela: sem o substantivo, não tira a fala
    assert _ler(base, "tira isso", t=5.0) is None and _ler(base, "tira isso aqui", t=5.0) is None
    assert _ler(base, "não tira a música") is None                                 # negação sobra: leitor de sempre


def test_ajuste_pontual_do_dono_vai_direto_sem_leitor_pago_nem_diretor(etapa, monkeypatch):
    """«tira esse trecho» com o player na fala: aplicado no EDL da versão mostrada, sem o leitor pago (Gemini) e sem o diretor;
    vale também sem a chave do Gemini (antes, sem EDITOR_VERTEX_KEY, todo ajuste ia ao diretor pago)."""
    pid, rodar, diretor, leitor, _, _ = etapa
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    arm = rodar("tira esse trecho", t=5.0)
    assert diretor == [] and leitor == []
    o = arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]
    assert o["cerebro"] == "ajuste_direto" and o["de"] == "v1" and o["resumo"] == "Tirei a fala de 0:04 a 0:06"
    uso = arm.ler_json(f"projetos/{pid}/uso_2.json")
    assert uso["chamadas"] == [] and uso["total"]["custo_usd"] == 0.0
    assert uso["ajuste_direto"]["porque"].startswith("pedido pontual lido pela regra fixa")
    d2 = arm.ler_json(f"projetos/{pid}/direcao_2.json")
    assert [f["id"] for b in d2["blocos"] for f in b["falas"]] == ["F01.1", "F01.4"]


def test_pedido_que_a_regra_nao_le_segue_o_caminho_de_antes(etapa):
    """Pedido de criação: nada muda na regra fixa (o leitor pago e o diretor decidem, como antes)."""
    pid, rodar, diretor, leitor, estado, _ = etapa
    estado["leitura"] = {"direto": False, "confianca": 0.4, "ops": [], "porque": "pede outra ordem"}
    rodar("coloca o Ruan antes do Marcos", t=None)
    assert len(leitor) == 1 and diretor == [1]


def test_ajuste_local_que_nao_fecha_passa_ao_leitor_pago(etapa, monkeypatch):
    """A leitura local que não encaixa (aqui: o aplicador recusa) não perde o pedido: com a chave, o leitor de sempre tenta."""
    pid, rodar, diretor, leitor, _, _ = etapa
    real = AD.tentar
    vistos = []

    def tentar(**kw):
        vistos.append("local" if kw.get("ler") else "pago")
        if kw.get("ler"):
            raise AD.NaoDireto("o alvo não encaixou")
        return real(**kw)
    monkeypatch.setattr(AD, "tentar", tentar)
    rodar("tira esse trecho", t=5.0)
    assert vistos == ["local", "pago"] and len(leitor) == 1 and diretor == []
