"""29/12: guardar um filme tira ele da lista sem apagar nada; devolver põe de volta; o filme que volta a andar reaparece sozinho."""
import json

import pytest

from conversa_util import app_conversa, con  # noqa: F401
from motor import banco


@pytest.fixture
def cli(app_conversa):  # noqa: F811
    app = app_conversa()
    k = con()
    try:
        for pid, usuario in (("p_a000000001", None), ("p_a000000002", "ruan")):
            t = banco.agora_iso()
            k.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES (?,?,?,?,?,?)",
                      (pid, f"Filme {pid[-1]}", "entregue", t, t, json.dumps({"aprovadas": {}, **({"usuario": usuario} if usuario else {})})))
    finally:
        k.close()
    with app as c:
        yield c


def _ids(c, **p):
    r = c.get("/v1/projetos", params=p)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


def test_guardar_e_devolver(cli):
    antes = _ids(cli)
    assert cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": True}).json() == {"guardado": True}
    assert _ids(cli) == antes - {"p_a000000001"} and _ids(cli, guardados=1) == {"p_a000000001"}
    assert cli.get("/v1/projetos/p_a000000001").status_code == 200                       # o filme continua inteiro
    assert _ids(cli, usuario="ruan") == {"p_a000000002"} and _ids(cli, usuario="ruan", guardados=1) == set()
    cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": False})
    assert _ids(cli) == antes and _ids(cli, guardados=1) == set()


def test_nao_mexe_na_data_nem_no_estado(cli):
    ler = lambda: next(x for x in cli.get("/v1/projetos").json() if x["id"] == "p_a000000001")  # noqa: E731
    a = ler()
    for g in (True, True, False):
        cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": g})
    assert ler() == a


def test_o_que_volta_a_andar_reaparece(cli):
    cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": True})
    k = con()
    try:
        banco.mudar_estado(k, "p_a000000001", "montando", "remontando")
    finally:
        k.close()
    assert "p_a000000001" in _ids(cli)


def test_trabalho_de_fundo_nao_segura(cli):
    k = con()
    try:
        for e in ("master", "entregas", "dropbox", "espelho"):
            banco.enfileirar(k, e, "p_a000000001", "v1")
    finally:
        k.close()
    assert cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": True}).status_code == 200


def test_em_edicao_nao_guarda_e_desconhecido_404(cli):
    k = con()
    try:
        banco.enfileirar(k, "montagem", "p_a000000001", "v1")
    finally:
        k.close()
    assert cli.post("/v1/projetos/p_a000000001/guardar", json={"guardado": True}).status_code == 409
    assert "p_a000000001" in _ids(cli)
    assert cli.post("/v1/projetos/p_ffffffffff/guardar", json={"guardado": True}).status_code == 404
