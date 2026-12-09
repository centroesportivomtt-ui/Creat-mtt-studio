"""09/12: o kit que cai com 3 workers é refeito uma vez com 1, e o erro mostra a causa (não só 'worker 1 saiu com 1')."""
import re

import pytest

from motor.etapas.montagem import overlay as OV


def test_causa_do_kit_pega_a_linha_util():
    err = "Error: page.evaluate: Target closed\n    at x (a.js:1)\nNode.js v24\nError: worker 1 saiu com 1:\n    at y"
    assert OV._causa_kit(err) == "Error: page.evaluate: Target closed"


def test_kit_que_cai_refaz_com_um_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(OV, "cena_do_edl", lambda edl, f, a: {"camadas": [1]})
    chamadas = []

    def falso(cmd):
        chamadas.append(cmd[cmd.index("--workers") + 1])
        if len(chamadas) == 1:
            raise RuntimeError("overlay do kit falhou (1)")
        return None, re.search(r"MKSTATS (\{.*\})", 'MKSTATS {"quadros": 3}')
    monkeypatch.setattr(OV, "_rodar_kit", falso)
    r = OV.renderizar({}, None, tmp_path, workers=3, nice=0)
    assert chamadas == ["3", "1"] and r["stats"]["quadros"] == 3


def test_kit_com_um_worker_nao_refaz(tmp_path, monkeypatch):
    monkeypatch.setattr(OV, "cena_do_edl", lambda edl, f, a: {"camadas": [1]})
    monkeypatch.setattr(OV, "_rodar_kit", lambda cmd: (_ for _ in ()).throw(RuntimeError("caiu")))
    with pytest.raises(RuntimeError):
        OV.renderizar({}, None, tmp_path, workers=1, nice=0)
