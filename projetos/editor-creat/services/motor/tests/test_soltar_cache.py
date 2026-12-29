"""29/12: com a fila vazia o editor devolve o cache de arquivo; com trabalho, não mexe em nada."""
import ctypes
import hashlib
import mmap
import os
import time

import pytest

from motor import banco, config, soltar_cache


@pytest.fixture()
def con(dados, monkeypatch):
    monkeypatch.setattr(soltar_cache, "_E", {"olhou": -1e9, "resto_mb": 0.0, "ultimo_job": None})
    c = banco.conectar(config.carregar().banco)
    t = banco.agora_iso()
    c.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p1','teste',?,?,'{}')", (t, t))
    return c


def _job(con, estado, ha_s):
    t = time.time() - ha_s
    con.execute("INSERT OR REPLACE INTO jobs (id, etapa, projeto, alvo, estado, criado, atualizado) VALUES ('j1','qa','p1','v1',?,?,?)", (estado, t, t))


def _na_memoria(p) -> float:
    """Fração das páginas do arquivo que está na memória (mincore)."""
    tam = os.path.getsize(p)
    n = (tam + mmap.PAGESIZE - 1) // mmap.PAGESIZE
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
    fd = os.open(p, os.O_RDONLY)
    end = libc.mmap(None, tam, mmap.PROT_READ, mmap.MAP_SHARED, fd, 0)
    vec = (ctypes.c_ubyte * n)()
    assert libc.mincore(ctypes.c_void_p(end), ctypes.c_size_t(tam), vec) == 0
    libc.munmap(ctypes.c_void_p(end), ctypes.c_size_t(tam))
    os.close(fd)
    return sum(v & 1 for v in vec) / n


def test_solta_a_memoria_sem_mudar_o_arquivo(tmp_path):
    f = tmp_path / "filme.mp4"
    f.write_bytes(os.urandom(1 << 20) * 24)
    os.sync()
    antes = hashlib.sha256(f.read_bytes()).hexdigest()
    cheio = _na_memoria(f)
    (tmp_path / "link.mp4").symlink_to(f)
    r = soltar_cache.soltar([tmp_path])
    assert r == {"arquivos": 1, "parcial": False}
    if cheio > 0.9:                      # disco que não usa o cache do sistema não tem o que soltar
        assert _na_memoria(f) < 0.1
    assert hashlib.sha256(f.read_bytes()).hexdigest() == antes


@pytest.mark.parametrize("estado,ha_s,age", [("rodando", 9999, False), ("pendente", 9999, False), ("feito", 10, False), ("feito", 9999, True)])
def test_so_com_a_fila_parada(con, monkeypatch, estado, ha_s, age):
    _job(con, estado, ha_s)
    monkeypatch.setattr(soltar_cache, "cache_mb", lambda: 9000.0)
    monkeypatch.setattr(soltar_cache, "soltar", lambda r: {"arquivos": 3, "parcial": False})
    assert (soltar_cache.talvez(con, config.carregar()) is not None) is age


def test_nao_repete_a_volta_pelo_que_nao_sai(con, monkeypatch):
    _job(con, "feito", 9999)
    medidas = iter([5000.0, 800.0, 900.0, 1200.0, 100.0])
    monkeypatch.setattr(soltar_cache, "cache_mb", lambda: next(medidas))
    monkeypatch.setattr(soltar_cache, "OLHAR_S", 0.0)
    monkeypatch.setattr(soltar_cache, "soltar", lambda r: {"arquivos": 1, "parcial": False})
    cfg = config.carregar()
    assert soltar_cache.talvez(con, cfg)["depois_mb"] == 800
    assert soltar_cache.talvez(con, cfg) is None          # 900: só 100 MB a mais que o resto
    assert soltar_cache.talvez(con, cfg)["antes_mb"] == 1200


def test_sem_medida_uma_volta_por_leva_e_desligavel(con, monkeypatch):
    _job(con, "feito", 9999)
    monkeypatch.setattr(soltar_cache, "cache_mb", lambda: None)
    monkeypatch.setattr(soltar_cache, "OLHAR_S", 0.0)
    cfg = config.carregar()
    monkeypatch.setenv("EDITOR_SOLTAR_CACHE", "0")
    assert soltar_cache.talvez(con, cfg) is None
    monkeypatch.setenv("EDITOR_SOLTAR_CACHE", "1")
    assert soltar_cache.talvez(con, cfg) is not None
    assert soltar_cache.talvez(con, cfg) is None


def test_pastas_sem_repetir(con, monkeypatch):
    cfg = config.carregar()
    d = cfg.dados / "cache" / "planos"
    d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(d))
    ps = soltar_cache.pastas(cfg)
    assert d.resolve() not in ps and any(d.resolve().is_relative_to(p) for p in ps)
