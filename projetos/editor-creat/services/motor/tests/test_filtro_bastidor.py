"""Bloco 3 (03/12): o filtro de bastidor com Gemini roda no CAMINHO PADRÃO e tem queda segura.

O "filtro" é a visão com Gemini pelo Vertex: assiste cada arquivo e dá nota de 1 a 5 a cada momento; o catálogo junta os de
nota <= 2 e o diretor monta com os fortes. O que se prova aqui, pela fila de verdade (ingest -> análise), sem rede:
- `EDITOR_VISAO` não definido (padrão "auto") + `EDITOR_VERTEX_KEY` => a análise usa o Gemini (antes o padrão era "local" e o
  filtro só rodava se alguém lembrasse da variável no Railway);
- sem a chave => heurística local, e o passo `analise.visao` diz qual rodou e por quê;
- Gemini fora do ar => heurística, `visao_queda.json` registra; a próxima análise refaz SÓ a visão (sem transcrever de novo),
  até TENTATIVAS_VISAO vezes.
Nenhum teste chama a API: `CerebroGemini._gerar` é trocado por uma resposta fixa ou por um erro."""
import json

import pytest

from motor import banco, config, importar, worker
from motor.cerebro import gemini_vertex as G
from motor.etapas import analise as AN
from motor.etapas import catalogo
from motor.ferramentas.aceite_a import gerar_sintetico
from motor.provedores import armazenamento_de

pytestmark = pytest.mark.filterwarnings("ignore")

MOMENTOS = [{"t0": 0.5, "t1": 2.5, "tipo": "fala_dono", "desc": "Marcos fala para a câmera no corredor do mercado", "nota": 5,
             "emocao": "AUGE: empolgação·energia 4·gesto grande"},
            {"t0": 3.0, "t1": 5.5, "tipo": "broll", "desc": "chão do corredor, câmera apontada para baixo", "nota": 1,
             "emocao": "neutro·energia 1·silêncio"}]


def _resposta():
    return json.dumps({"resumo": "Marcos no mercado", "pessoas": "Marcos", "camera": "estável", "serve_para": "fala base",
                       "momentos": MOMENTOS})


def _uso():
    return {"entrada": 9000, "saida": 1200, "custo_usd": 0.02, "modelo": "gemini-3.1-pro-preview"}


class _Gemini:
    """Troca CerebroGemini._gerar: conta as chamadas; `quebrado=True` simula a API fora do ar."""
    def __init__(self, monkeypatch):
        self.chamadas = 0
        self.quebrado = False
        self.lixo = False                     # responde (e cobra), mas sem JSON
        eu = self

        def gerar(self, sistema, partes, max_saida=0, json_saida=True, **_):
            eu.chamadas += 1
            if eu.quebrado:
                raise RuntimeError("Vertex HTTP 503: serviço indisponível")
            return ("não consegui ver o vídeo" if eu.lixo else _resposta()), _uso()
        monkeypatch.setattr(G.CerebroGemini, "_gerar", gerar)


@pytest.fixture()
def ambiente(dados, monkeypatch, tmp_path):
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "0")
    monkeypatch.delenv("EDITOR_VISAO", raising=False)          # o caminho padrão: ninguém configurou a visão
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    AN._CACHE.clear()
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p1','Bastidor',?,?,?)",
                (banco.agora_iso(), banco.agora_iso(), json.dumps({"tipo_video": "bastidor"})))
    arm = armazenamento_de(cfg)
    v = gerar_sintetico(tmp_path / "s.mov", tipo="silencio", w=640, h=360, dur=6)
    arm.gravar("entrada/p1/bastidor.mov", v)
    importar.registrar_arquivo(con, "p1", "bastidor.mov", "entrada/p1/bastidor.mov", v.stat().st_size)
    yield cfg, con, arm
    AN._CACHE.clear()


def _passo_visao(con) -> dict:
    fins = [e["dados"] for e in banco.eventos_desde(con, "p1", 0, 5000)
            if e["tipo"] == "passo" and e["dados"].get("chave") == "analise.visao" and e["dados"]["fase"] != "inicio"]
    assert fins, "o passo analise.visao não apareceu na mesa"
    return fins[-1]


def _analisar(con, *, de_novo: bool = False):
    if de_novo:
        banco.enfileirar(con, "analise", "p1", "a001")
        worker.main(["--ate-ocioso", "--etapas", "analise"])
    else:
        worker.main(["--ate-ocioso", "--etapas", "ingest,analise"])
    j = con.execute("SELECT estado, saida FROM jobs WHERE etapa='analise' AND alvo='a001' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert j["estado"] == "feito", j
    return json.loads(j["saida"] or "{}")


# ---------------- configuração ----------------
def test_visao_padrao_e_auto_e_escolhe_pela_chave(monkeypatch):
    monkeypatch.delenv("EDITOR_VISAO", raising=False)
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)
    c = config.Config()
    assert c.visao == "auto" and c.provedor_efetivo("visao") == "local"
    assert "sem EDITOR_VERTEX_KEY" in c.motivo_queda("visao")
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    c = config.Config()
    assert c.provedor_efetivo("visao") == "vertex" and c.motivo_queda("visao") is None
    # quem escolhe à mão continua mandando
    monkeypatch.setenv("EDITOR_VISAO", "local")
    assert config.Config().provedor_efetivo("visao") == "local" and config.Config().motivo_queda("visao") is None
    monkeypatch.setenv("EDITOR_VISAO", "VERTEX")
    assert config.Config().provedor_efetivo("visao") == "vertex"
    monkeypatch.delenv("EDITOR_VERTEX_KEY")
    c = config.Config()
    assert c.provedor_efetivo("visao") == "local" and c.motivo_queda("visao") == "vertex pedido sem EDITOR_VERTEX_KEY: usando local"


# ---------------- caminho padrão, pela fila ----------------
def test_caminho_padrao_com_chave_filtra_com_gemini(ambiente, monkeypatch):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    g = _Gemini(monkeypatch)
    _analisar(con)
    a = arm.ler_json("derivados/p1/a001/analise.json")
    assert a["visao"]["provedor"] == "vertex" and g.chamadas == 1        # 6 s de vídeo = um bloco, uma chamada
    notas = sorted(m["nota"] for m in a["visao"]["momentos"])
    assert notas == [1, 5]
    ps = _passo_visao(con)
    assert ps["ferramenta"] == "visão vertex"
    assert ps["numeros"]["visao_pedida"] == "auto" and ps["numeros"]["visao_rodou"] == "vertex"
    assert ps["numeros"]["fortes"] == 1 and ps["numeros"]["fracos"] == 1 and "heurística" not in ps.get("achado", "")
    assert not arm.existe("derivados/p1/a001/visao_queda.json")
    # o filtro chega ao catálogo: o forte aparece com a vibe; apertado, o fraco vira a linha agregada "n<=2"
    _, txt = catalogo.montar([a], {"texto": "bastidor do mercado", "tipo_video": "bastidor"}, "p1")
    # 22/12: o AUGE do Gemini precisa do som de testemunha; este vídeo é mudo, então ele vira «auge?» (tests/test_leitura_rica.py)
    assert "fala_dono n5 Marcos fala para a câmera no corredor do mercado ♥empolgação·energia 4·gesto grande auge?" in txt
    assert a["sinais"]["voz"]["chave"] == "derivados/p1/a001/voz.npy" and arm.existe("derivados/p1/a001/voz.npy")
    niveis = [catalogo.montar([a], {"texto": "bastidor"}, "p1", limite=lim)[1] for lim in (400, 300, 250, 200)]
    assert any("n<=2 ×1" in t and "n1 chão do corredor" not in t for t in niveis)


def test_sem_chave_cai_na_heuristica_e_a_mesa_diz_por_que(ambiente, monkeypatch):
    cfg, con, arm = ambiente
    g = _Gemini(monkeypatch)
    _analisar(con)
    a = arm.ler_json("derivados/p1/a001/analise.json")
    assert a["visao"]["provedor"] == "local" and g.chamadas == 0 and a["visao"]["momentos"]
    ps = _passo_visao(con)
    assert ps["ferramenta"] == "visão local" and ps["numeros"]["visao_rodou"] == "local"
    assert "filtro pela heurística local (auto sem EDITOR_VERTEX_KEY" in ps["achado"]


def test_vertex_pedido_sem_chave_tambem_avisa(ambiente, monkeypatch):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_VISAO", "vertex")
    _analisar(con)
    assert arm.ler_json("derivados/p1/a001/analise.json")["visao"]["provedor"] == "local"
    assert "vertex pedido sem EDITOR_VERTEX_KEY" in (_passo_visao(con).get("achado_detalhe") or _passo_visao(con)["achado"])


def test_gemini_fora_do_ar_cai_e_a_proxima_analise_refaz_so_a_visao(ambiente, monkeypatch):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    g = _Gemini(monkeypatch)
    g.quebrado = True
    _analisar(con)
    a = arm.ler_json("derivados/p1/a001/analise.json")
    assert a["visao"]["provedor"] == "local" and a["visao"]["momentos"]          # a leitura não parou
    q = arm.ler_json("derivados/p1/a001/visao_queda.json")
    assert q["tentativas"] == 1 and "503" in q["motivo"]
    ps = _passo_visao(con)
    assert ps["numeros"]["visao_rodou"] == "local" and "filtro pela heurística local (Gemini falhou" in ps["achado"]
    tr_antes = arm.caminho_local("derivados/p1/a001/transcricao.json").stat().st_mtime_ns

    g.quebrado = False                                                         # a API voltou
    saida = _analisar(con, de_novo=True)
    assert saida["pulado"] and saida.get("visao") is True
    a = arm.ler_json("derivados/p1/a001/analise.json")
    assert a["visao"]["provedor"] == "vertex" and sorted(m["nota"] for m in a["visao"]["momentos"]) == [1, 5]
    assert arm.caminho_local("derivados/p1/a001/transcricao.json").stat().st_mtime_ns == tr_antes   # não transcreveu de novo
    assert arm.ler_json("derivados/p1/a001/visao_queda.json")["motivo"] is None
    assert _passo_visao(con)["numeros"]["visao_rodou"] == "vertex"
    n = g.chamadas
    _analisar(con, de_novo=True)                                               # pronta e com Gemini: não chama mais
    assert g.chamadas == n


def test_gemini_que_nunca_volta_para_de_tentar_no_teto(ambiente, monkeypatch):
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    g = _Gemini(monkeypatch)
    g.quebrado = True
    _analisar(con)
    for _ in range(AN.TENTATIVAS_VISAO + 2):
        _analisar(con, de_novo=True)
    assert arm.ler_json("derivados/p1/a001/visao_queda.json")["tentativas"] == AN.TENTATIVAS_VISAO
    n = g.chamadas
    _analisar(con, de_novo=True)
    assert g.chamadas == n and arm.ler_json("derivados/p1/a001/analise.json")["visao"]["provedor"] == "local"


def test_resposta_ruim_cai_na_heuristica_e_o_gasto_vai_para_o_livro(ambiente, monkeypatch):
    """Gemini respondeu (e cobrou) mas sem JSON: heurística no lugar, queda registrada e o custo no livro (antes sumia)."""
    from motor.cerebro import gastos
    cfg, con, arm = ambiente
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    g = _Gemini(monkeypatch)
    g.lixo = True
    _analisar(con)
    assert arm.ler_json("derivados/p1/a001/analise.json")["visao"]["provedor"] == "local"
    assert arm.ler_json("derivados/p1/a001/visao_queda.json")["motivo"] == "Gemini não devolveu momentos"
    uso = arm.ler_json("derivados/p1/a001/uso_visao.json")
    assert g.chamadas == 2                                   # o bloco em vídeo e, na queda, os quadros parados
    assert uso["modo"] == "queda" and abs(uso["custo_usd"] - 0.02 * g.chamadas) < 1e-9
    assert any(d.get("projeto") == "p1" and abs(d.get("custo_usd", 0) - 0.04) < 1e-9 for d in gastos.ler(cfg))
    assert "Gemini não devolveu momentos" in (_passo_visao(con).get("achado_detalhe") or _passo_visao(con)["achado"])


def test_saude_mostra_o_filtro_e_a_queda(dados, monkeypatch):
    """/v1/saude (que o /api/saude do site repassa) diz qual visão roda e, sem Gemini, por quê. A rota é chamada direto
    (sem httpx nesta máquina, o TestClient não sobe)."""
    pytest.importorskip("fastapi")
    from motor.api.app import criar
    monkeypatch.setenv("MOTOR_TOKEN", "tok-teste")
    monkeypatch.delenv("EDITOR_VISAO", raising=False)
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)

    def saude():
        app = criar()
        return next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/v1/saude")()
    s = saude()
    assert s["provedores"]["visao"] == "local" and "sem EDITOR_VERTEX_KEY" in s["quedas"]["visao"]
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    s = saude()
    assert s["provedores"]["visao"] == "vertex" and "quedas" not in s
