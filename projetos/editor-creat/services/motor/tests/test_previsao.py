"""23/12: a hora em que o filme sai só aparece quando há tempo medido para dizer; nunca um tempo padrão."""
import json
import time

from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import previsao as P


def test_falta_pela_mediana_depois_pelo_80_e_depois_cala():
    assert P.falta([600, 600], 0) is None                                      # 2 filmes não bastam
    assert P.falta([600, 700, 1200], 100) == 600
    assert P.falta([600, 700, 1200], 680) == 520                               # passou da mediana: o tempo de 8 em cada 10
    assert P.falta([600, 700, 1200], 1150) is None                             # passou disso também: não se sabe


def _medida(s, *, novo=True, em="2026-12-20T10:00:00Z"):
    return {"entregue": em, "etapas": {**({"catalogo": {"s": 60}} if novo else {}), "montagem": {"s": s - (60 if novo else 0)}, "ingest": {"s": 9999}}}


def _job(pid, etapa, ha_s, estado="rodando"):
    k = con()
    t = time.time() - ha_s
    k.execute("DELETE FROM jobs")
    k.execute("INSERT INTO jobs (id, etapa, projeto, alvo, prioridade, entrada, estado, criado, atualizado) VALUES ('j',?,?,'-',1,'{}',?,?,?)", (etapa, pid, estado, t, t))
    k.close()


def test_projeto_mostra_a_hora_so_com_tres_filmes_do_mesmo_tipo(app_conversa):
    with app_conversa() as c:
        novo_projeto(c, dados={"medidas": {"v1": _medida(600), "v2": _medida(900), "v3": _medida(300, novo=False)}})
        pid = novo_projeto(c, estado="dirigindo")
        _job(pid, "catalogo", 120)
        ver = lambda: c.get(f"/v1/projetos/{pid}").json()["previsao"]          # noqa: E731
        assert ver() is None
        novo_projeto(c, dados={"medidas": {"v1": _medida(660), "v9": {"etapas": "quebrado"}, "v8": None}})
        p = ver()
        assert p["amostras"] == 3 and p["falta_min"] == 9                      # mediana 660 s menos os 120 s que já rodaram
        quando = time.mktime(time.strptime(p["pronto_em"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
        assert abs(quando - time.time() - 540) < 5
        _job(pid, "montagem", 10)                                              # refeito: só há 1 filme refeito medido
        assert ver() is None
        k = con()
        for estado in ("lendo", "parado", "reprovado_qa", "erro", "entregue"):
            k.execute("UPDATE projetos SET estado=? WHERE id=?", (estado, pid))
            _job(pid, "catalogo", 120)
            assert ver() is None, estado
        k.execute("UPDATE projetos SET estado='montando', dados=? WHERE id=?", (json.dumps({"relogio": {"etapas": {"catalogo": {"s": 200}, "direcao": {"s": 100}}}}), pid))
        _job(pid, "montagem", 0)
        assert ver()["falta_min"] == 6                                         # 660 - 300 já medidos nesta rodada
        k.execute("DELETE FROM jobs")
        k.close()
        assert ver() is None                                                   # ninguém trabalhando
