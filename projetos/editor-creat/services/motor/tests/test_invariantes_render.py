"""21/12 (varredura de 206 EDLs, pedido da produção): as invariantes do render num validador único antes da montagem."""
from motor.etapas.montagem import invariantes as INV


def _edl(planos, **extra):
    return {"duracao": 10.0, "planos": planos, "motion": [], "efeitos": [], "voz": [], **extra}


def test_pisca_preto_fecha_e_buraco_grande_fica():
    e = _edl([{"id": "A", "t0": 0.0, "t1": 4.0, "s0": 0}, {"id": "B", "t0": 4.019, "t1": 6.0, "s0": 0},
              {"id": "C", "t0": 8.0, "t1": 10.0, "s0": 0}])
    notas, probs = INV.consertar(e)
    assert e["planos"][0]["t1"] == 4.019 and e["planos"][1]["t1"] == 6.0 and not probs     # 19 ms fechado; 2 s de preto ficam


def test_plano_menor_que_quadro_camada_fora_e_rampa_congelada():
    e = _edl([{"id": "A", "t0": 0.0, "t1": 5.0, "s0": -0.06}, {"id": "B", "t0": 5.0, "t1": 5.02, "s0": 1},
              {"id": "C", "t0": 5.02, "t1": 10.0, "s0": 2, "rampa": [[0, 0.0], [0.5, 0.4], [1, 0.4]]}],
             motion=[{"id": "m1", "de": 7.09, "ate": 5.49}, {"id": "m2", "de": 9.5, "ate": 11.0}])
    INV.consertar(e)
    assert [p["id"] for p in e["planos"]] == ["A", "C"] and e["planos"][0]["s0"] == 0.0
    assert e["planos"][1]["rampa"] == [[0, 0.0], [0.5, 0.4], [1, 0.4]]                       # congelado é proposital
    assert [m["id"] for m in e["motion"]] == ["m2"] and e["motion"][0]["ate"] == 10.0


def test_idempotente_e_sem_plano_barra():
    e = _edl([{"id": "A", "t0": 0.0, "t1": 10.0, "s0": 0}])
    assert INV.consertar(e) == ([], [])
    assert INV.consertar(_edl([]))[1] == ["filme sem nenhum plano de imagem"]


def test_pool_travado_nao_segura_a_saida():
    import concurrent.futures as cf
    import threading
    import time
    from motor.etapas.montagem import _Pool
    trava = threading.Event()
    t0 = time.monotonic()
    try:
        with _Pool(max_workers=1) as ex:
            f = ex.submit(trava.wait, 30)
            try:
                f.result(timeout=0.2)
            except cf.TimeoutError:
                ex.travou = True
                raise RuntimeError("travou")
    except RuntimeError:
        pass
    assert time.monotonic() - t0 < 5
    trava.set()


def test_janela_nao_pinta_por_cima_da_cabeca(monkeypatch):
    # 21/12 (prova 16): a cena da loja ia por cima da testa e do cabelo
    import numpy as np
    from motor.etapas.montagem import efeitos as EF

    class Det:
        def setInputSize(self, s): pass
        def detect(self, img): return 1, np.array([[200.0, 300.0, 100.0, 120.0] + [0.0] * 11], np.float32)
    monkeypatch.setattr(EF, "_detector_rosto", lambda w, h: Det())
    obj = EF.Efeitos.__new__(EF.Efeitos)
    m = obj._cabeca(np.zeros((640, 480, 3), np.uint8))
    assert m is not None and m[330, 250] > 0.9 and m[600, 50] < 0.01 and m[250, 250] > 0.5   # rosto e cabelo acima
