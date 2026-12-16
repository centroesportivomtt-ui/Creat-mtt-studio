"""16/12 (achado no ar, Super Kal v13): o teto de 3 tentativas internas é POR PEDIDO.

No ar: a v12 do Super Kal passou na 3a tentativa (v10 e v11 seguradas no portão). O dono pediu um ajuste; a v13 foi segurada no
portão e o editor parou NA HORA dizendo "3 tentativas internas, nenhuma mostrada", sem tentar o conserto: o contador
(dados.correcoes_auto) e o laço da rodada anterior não fechavam quando a versão era aprovada.
"""
from __future__ import annotations

from conversa_util import app_conversa, con  # noqa: F401
from motor import banco, config, pipeline, worker
from test_onda7_portao import FALA_B6, Esteira, _estado, _portao_falha, _projeto, _versoes


def test_versao_aprovada_fecha_a_rodada_e_o_pedido_seguinte_tem_as_3_tentativas(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    # pedido 1: duas tentativas seguradas no portão, a 3a passa (o caso real: v10, v11, v12)
    e = Esteira([_portao_falha(FALA_B6), _portao_falha(FALA_B6)])
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert est == "entregue" and _versoes(con)["v3"] == "entregue"
    assert d.get("correcoes_auto", 0) == 0 and "laco" not in d          # a aprovação fechou a rodada (antes: 2 e o laço velho)
    # pedido 2 (ajuste do dono): a 1a tentativa é segurada no portão; o editor tem de consertar sozinho, não parar
    e.portoes = [_portao_falha(FALA_B6)]
    banco.enfileirar(con, "direcao", "p1", entrada={"reprovacao": "cortar rapaziada"})
    n = 0
    while worker.rodar_um(con, cfg, None, "w") and n < 80:
        n += 1
    est, d = _estado(con)
    assert len(e.direcoes) == 5                                         # v4 (pedido) + v5 (conserto sozinho)
    assert e.direcoes[4][1]["versao_anterior"] == "v4" and "corrigir_qa" in e.direcoes[4][1]
    assert est == "entregue" and "precisa_de_voce" not in d
    assert _versoes(con) == {"v1": "tentativa_reprovada", "v2": "tentativa_reprovada", "v3": "entregue",
                             "v4": "tentativa_reprovada", "v5": "entregue"}


def test_catalogo_novo_abre_rodada_nova(dados):
    """Pedido novo que passa pelo catálogo (pedido com ajustes de uma versão, refazer do catálogo) não herda contador nem laço."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, correcoes_auto=2, laco={"tentativas": [{"versao": "v9", "falhas": [{"id": "fala_cortada", "t": [1.0]}], "onde": "portao"}]})
    pipeline.depois(con, {"etapa": "catalogo", "projeto": "p1", "alvo": None}, {})
    _, d = _estado(con)
    assert d["correcoes_auto"] == 0 and "laco" not in d
