"""22/12: as gravações CC0 que completam o banco. O repositório é público: entra só o metadado, com a prova da licença por arquivo."""
import json
import pathlib
import re

from b_sons_reais import sem_internet  # noqa: F401 - fixture

from motor import sons_reais as SR
from motor.etapas import entrega
from motor.sons_reais import baixar as BX
from motor.sons_reais import conceitos as CO
from motor.sons_reais import indice as IX

ARQ = pathlib.Path(IX.__file__).with_name(IX.CC0)


def test_cada_arquivo_tem_licenca_autor_pagina_e_impressao_digital():
    d = json.loads(ARQ.read_text(encoding="utf-8"))
    assert d["licenca"] == "CC0 1.0" and d["conferido_em"]
    for item, f in d["itens"].items():
        assert f["licenca_url"] == "https://creativecommons.org/publicdomain/zero/1.0/" and f["autor"] and f["pagina"] == f"https://archive.org/details/{item}"
    ids = [s["id"] for s in d["sons"]]
    assert len(ids) == len(set(ids)) and min(ids) == 900001                          # longe dos ids da Sonniss
    for s in d["sons"]:
        assert s["item"] in d["itens"] and s["pacote"] == "CC0" and s["dur_s"] > 0 and s["tam_wav"] > 0, s["id"]
        assert re.fullmatch(r"[0-9a-f]{64}", s["sha256"]) and re.fullmatch(r"[0-9a-f]{32}", s["md5_wav"]), s["id"]
        assert s["url_wav"].startswith(f"https://archive.org/download/{s['item']}/") and BX.url_permitida(s["url_wav"]), s["id"]


def test_nenhum_audio_no_repositorio():
    assert not [p for p in ARQ.parent.rglob("*") if p.suffix.lower() in (".wav", ".flac", ".mp3", ".ogg", ".m4a")]


def test_toda_gravacao_dos_conceitos_existe_e_a_ficha_acompanha():
    usados = {i for i in CO.ids() if i >= 900001}
    com_ficha = {i for i in usados if IX.ficha_cc0(i)}
    assert usados and usados == com_ficha and IX.ficha_cc0(101) is None and IX.sha256_cc0(101) is None
    assert all(len(IX.sha256_cc0(i)) == 64 for i in usados)


def test_licenca_de_cada_som_chega_na_entrega(tmp_path):
    cc = SR._resumo({"id": "R01", "desc": "ovo", "papel": "pontual", "t0": 0, "t1": 1}, {"id_banco": 900021}, 0, "cache", {}, None)
    so = SR._resumo({"id": "R02", "desc": "porta", "papel": "pontual", "t0": 0, "t1": 1}, {"id_banco": 677}, 0, "cache", {}, None)
    (tmp_path / "montagem.json").write_text(json.dumps({"sons_reais": {"licenca": SR.LICENCA, "itens": [cc, so]}}), encoding="utf-8")

    class Arm:
        def existe(self, k):
            return True

        def caminho_local(self, k):
            return tmp_path / "montagem.json"
    a, b = entrega.licencas(Arm(), "saidas/p/v1")
    assert a["licenca"] == "CC0 1.0" and a["autor"] and a["pagina"].startswith("https://archive.org/details/")
    assert b["licenca"] == SR.LICENCA["nome"] and "autor" not in b
