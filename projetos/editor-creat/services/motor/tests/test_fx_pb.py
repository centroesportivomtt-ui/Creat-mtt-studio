"""FX "pb": preto e branco na ênfase (tipografia cinética). Quadro colorido vira cinza dentro da janela, passa intacto
fora dela, forca mistura, entra e sai em 2 quadros sem piscar, e o schema do EDL aceita o tipo."""
import copy
import json

import numpy as np
import pytest

from motor import config
from motor.etapas.montagem import fx as FX

FPS = 30


def _colorido(h=64, w=36):
    """Quadro BGR com cores saturadas (vermelho, verde, azul, âmbar) e um degradê, como uint8."""
    img = np.zeros((h, w, 3), np.uint8)
    img[: h // 4] = (0x1B, 0x23, 0xE5)              # vermelho creat.MTT (#E5231B em BGR)
    img[h // 4: h // 2] = (40, 200, 60)
    img[h // 2: 3 * h // 4] = (220, 60, 30)
    img[3 * h // 4:] = (0x4D, 0xB8, 0xF5)           # âmbar #F5B84D
    img[:, : w // 3, 1] = np.linspace(0, 255, h, dtype=np.uint8)[:, None]
    return img


def _saturacao(img):
    i = img.astype(np.int16)
    return float(np.mean(i.max(axis=2) - i.min(axis=2)))


def _pb(t=1.0, dur=0.8, forca=None):
    e = {"tipo": "pb", "t": t, "dur": dur}
    if forca is not None:
        e["forca"] = forca
    return e


def test_dentro_da_janela_fica_cinza():
    img = _colorido()
    out = FX.aplicar(img.copy(), 1.4, [_pb()], [])
    assert out.shape == img.shape and out.dtype == np.uint8
    assert np.array_equal(out[..., 0], out[..., 1]) and np.array_equal(out[..., 1], out[..., 2])
    assert _saturacao(img) > 80 and _saturacao(out) == 0.0


def test_fora_da_janela_intacto():
    img = _colorido()
    e = _pb()
    for tt in (0.0, 0.99, 1.8, 2.5):                # antes, logo antes, fim exato (janela é [t, t+dur)), depois
        assert np.array_equal(FX.aplicar(img.copy(), tt, [e], []), img), tt


def test_forca_meia_mistura():
    img = _colorido()
    cheio = FX.aplicar(img.copy(), 1.4, [_pb()], [])
    meio = FX.aplicar(img.copy(), 1.4, [_pb(forca=0.5)], [])
    esperado = (img.astype(np.float32) * 0.5 + cheio.astype(np.float32) * 0.5)
    assert np.max(np.abs(meio.astype(np.float32) - esperado)) <= 1.0
    s0, s1 = _saturacao(img), _saturacao(meio)
    assert 0.4 * s0 < s1 < 0.6 * s0
    assert np.array_equal(FX.aplicar(img.copy(), 1.4, [_pb(forca=0.0)], []), img)   # forca 0 não mexe


def test_entra_e_sai_em_2_quadros_sem_piscar():
    e = _pb(t=1.0, dur=0.8)                         # 24 quadros a 30 fps: k = 30..53
    pesos = [FX.peso_pb(e, k / FPS) for k in range(28, 57)]
    dentro = [p for p in pesos if p > 0]
    assert len(dentro) == 24
    assert dentro[:3] == pytest.approx([1 / 3, 2 / 3, 1.0])
    assert dentro[-3:] == pytest.approx([1.0, 2 / 3, 1 / 3])
    assert all(p == pytest.approx(1.0) for p in dentro[2:-2])
    assert max(abs(a - b) for a, b in zip(pesos, pesos[1:])) <= 1 / 3 + 1e-9   # nenhum salto maior que um degrau


def test_contraste_curva_suave():
    cinza = np.zeros((4, 4, 3), np.uint8)
    lut = FX._lut_pb()
    assert lut[0] == 0 and lut[255] == 255 and lut[128] in (127, 128, 129)
    assert lut[64] < 64 and lut[192] > 192                  # S: sombras descem, luzes sobem
    assert np.all(np.diff(lut.astype(np.int16)) >= 0)       # monotônica: sem inversão de tom
    assert lut[64] > 40 and lut[192] < 215                  # leve, não estoura
    cinza[:] = 64
    out = FX.aplicar(cinza.copy(), 1.4, [_pb()], [])
    assert out[0, 0, 0] == lut[64]


def test_deterministico_e_padrao_de_duracao():
    img = _colorido()
    a = FX.aplicar(img.copy(), 1.05, [_pb()], [])
    b = FX.aplicar(img.copy(), 1.05, [_pb()], [])
    assert np.array_equal(a, b)
    e = {"tipo": "pb", "t": 2.0}
    assert FX.janela(e) == (2.0, 2.0 + FX.PADRAO_DUR["pb"])
    assert FX.janelas_escuras([e]) == []                    # pb não é janela escura
    assert FX.ativos([e], 2.1) and not FX.ativos([e], 1.9)


def test_problemas_forca_e_duracao():
    base = {"formato": {"fps": 30}, "planos": [], "motion": []}
    assert FX.problemas({**base, "fx": [_pb(forca=1.0)]}) == []
    pr = FX.problemas({**base, "fx": [_pb(forca=1.5)]})
    assert len(pr) == 1 and "forca" in pr[0]
    pr = FX.problemas({**base, "fx": [_pb(dur=0.1)]})
    assert len(pr) == 1 and "pisca" in pr[0]


def test_schema_do_edl_aceita_pb():
    from validar import erros
    esquema = json.loads((config.SCHEMAS / "edl.schema.json").read_text(encoding="utf-8"))
    assert "pb" in esquema["properties"]["fx"]["items"]["properties"]["tipo"]["enum"]
    exemplo = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text(encoding="utf-8"))
    assert erros("edl", exemplo) == []
    edl = copy.deepcopy(exemplo)
    edl["fx"] = list(edl.get("fx") or []) + [{"tipo": "pb", "t": 1.0, "dur": 0.8, "forca": 0.9}]
    assert erros("edl", edl) == []
    edl["fx"][-1]["tipo"] = "pretoebranco"
    assert erros("edl", edl) != []
