"""22/12: a mesma gravação em dois projetos ocupa o disco uma vez só, sem apagar nada e sem ligar um projeto ao outro."""
import json
import os
import time
import types

from motor import disco


def _cfg(tmp_path):
    return types.SimpleNamespace(dados=str(tmp_path))


def _grava(tmp_path, nome, corpo, idade=600):
    p = tmp_path / "armazenamento" / "entrada" / nome
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(corpo)
    t = time.time() - idade
    os.utime(p, (t, t))
    return p


def test_une_so_o_que_e_identico(tmp_path, monkeypatch):
    monkeypatch.setattr(disco, "IGUAIS_MIN", 1000)
    a = _grava(tmp_path, "p1/C01.mp4", b"a" * 5000)
    b = _grava(tmp_path, "p2/C09.mp4", b"a" * 5000)
    c = _grava(tmp_path, "p3/C01.mp4", b"b" * 5000)                      # mesmo tamanho, outro conteúdo
    d = _grava(tmp_path, "p4/C01.mp4", b"a" * 5000, idade=5)             # envio recente fica de fora
    r = disco.unir_iguais(_cfg(tmp_path))
    assert r == {"unidos": 1, "liberado": 5000, "parcial": False}
    assert a.stat().st_ino == b.stat().st_ino
    assert c.read_bytes() == b"b" * 5000 and c.stat().st_nlink == 1
    assert d.stat().st_nlink == 1
    assert disco.unir_iguais(_cfg(tmp_path))["unidos"] == 0              # segunda volta não tem o que fazer
    a.unlink()
    assert b.read_bytes() == b"a" * 5000                                # apagar um projeto não toca no outro
    assert not [x for x in (tmp_path / "armazenamento").rglob("*") if x.name.endswith(".igual")]


def test_sha_guardado_e_prazo(tmp_path, monkeypatch):
    monkeypatch.setattr(disco, "IGUAIS_MIN", 1000)
    _grava(tmp_path, "p1/a.mp4", b"a" * 5000)
    _grava(tmp_path, "p2/a.mp4", b"c" * 5000)
    assert disco.unir_iguais(_cfg(tmp_path), prazo_s=-1)["parcial"] is True
    disco.unir_iguais(_cfg(tmp_path))
    assert len(json.loads((tmp_path / "cache" / "iguais.json").read_text())) == 2
    monkeypatch.setattr(disco, "_sha", lambda p: 1 / 0)                  # nada mudou: não lê de novo
    assert disco.unir_iguais(_cfg(tmp_path))["parcial"] is False


def test_periodica_espera_a_fila(monkeypatch):
    class Con:
        def __init__(self, n):
            self.n = n

        def execute(self, *_):
            return types.SimpleNamespace(fetchone=lambda: (self.n,))
    monkeypatch.setattr(disco, "unir_iguais", lambda cfg: {"unidos": 0})
    assert disco.unir_iguais_parado(Con(1)) == {"adiado": True}
    assert disco.unir_iguais_parado(Con(0)) == {"unidos": 0}
