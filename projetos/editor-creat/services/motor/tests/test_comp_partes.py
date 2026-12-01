"""Composição em partes (01/12, EDITOR_COMP_PARTES): a linha do tempo dividida em trechos compostos em processos separados e
juntados pelo concat do ffmpeg tem de sair com o MESMO número de quadros, os MESMOS PTS e a mesma duração do filme composto
num processo só; a imagem só difere pelo grão (ruído temporal do encode) e pela codificação (média < 1 nível)."""
import json
import os
import pickle
import subprocess

import numpy as np
import pytest

from motor.etapas.montagem import comp as C

W, H, FPS = 180, 320, 30


# ---------------------------------------------------------------- recortadores que vão (ou não) para outro processo
class RecortadorRetangulo:
    """'Pessoa' = retângulo central, igual em todo quadro (sem memória: o corte não muda a máscara)."""
    disponivel = True

    def novo_plano(self):
        pass

    def alfa(self, bgr):
        h, w = bgr.shape[:2]
        a = np.zeros((h, w), np.float32)
        a[int(0.25 * h):, int(0.38 * w):int(0.62 * w)] = 1.0
        return a


class RecortadorPreso(RecortadorRetangulo):
    """Não vai para outro processo (como uma sessão de modelo sem __reduce__)."""

    def __init__(self):
        self.trava = lambda: None


def _quebra_fora_do_pai(pid_pai):
    if os.getpid() != pid_pai:
        raise RuntimeError("parte caiu no filho (simulado)")
    return RecortadorRetangulo()


class RecortadorQueCaiNoFilho(RecortadorRetangulo):
    """Vai para o filho, mas quebra lá (como uma parte morta pelo OOM): a parte tem de ser refeita no processo principal."""

    def __reduce__(self):
        return (_quebra_fora_do_pai, (os.getpid(),))


# ---------------------------------------------------------------- material
def _plano(arq, i, dur=1.0):
    """Degradê que anda (conteúdo liso, como um plano de verdade), com tom diferente por plano."""
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"gradients=s={W}x{H}:r={FPS}:d={dur}:speed=0.03:seed={i + 1}", "-pix_fmt", "yuv420p", str(arq)], check=True)
    return str(arq)


def _material(tmp_path, n=4, dur=1.0):
    planos, res = [], {}
    for i in range(n):
        planos.append({"id": f"P{i}", "t0": i * dur, "t1": (i + 1) * dur})
        res[f"P{i}"] = {"arquivo": _plano(tmp_path / f"p{i}.mp4", i, dur)}
    mix = tmp_path / "mix.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:d={n * dur}", "-ar", "48000",
                    "-ac", "2", str(mix)], check=True)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": n * dur, "planos": planos,
           "fx": [{"tipo": "whip", "t": 1.0}, {"tipo": "gagueira", "t": 2.5}]}
    return edl, res, str(mix)


def _pts(arq):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts", "-of", "csv=p=0", str(arq)],
                         capture_output=True, text=True, check=True).stdout.split()
    return sorted(int(x) for x in out)


def _info(arq):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_name,profile,pix_fmt,nb_frames,duration,time_base,r_frame_rate,start_time,color_space,"
                        "color_primaries,color_transfer,color_range,sample_rate:format=duration", "-of", "json", str(arq)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def _amostra(arq, cada=7):
    """Alguns quadros decodificados (1 a cada `cada`), em cinza."""
    b = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-vf", f"select='not(mod(n\\,{cada}))'", "-vsync", "0",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, H, W).astype(np.int16)


def _mesmo_filme(a, b):
    assert _pts(a) == _pts(b)                                         # mesmos quadros nos mesmos instantes
    ia, ib = _info(a), _info(b)
    assert ia == ib                                                   # codec, perfil, bt709, duração, nº de quadros, áudio
    qa, qb = _amostra(a), _amostra(b)
    assert qa.shape == qb.shape and len(qa) > 3
    dif = float(np.abs(qa - qb).mean())
    assert dif < 1.0, dif
    return dif


# ---------------------------------------------------------------- variável e cortes
def test_partes_padrao_e_variavel(monkeypatch):
    monkeypatch.delenv("EDITOR_COMP_PARTES", raising=False)
    assert C.partes_comp() == 1
    for v, n in (("4", 4), ("1", 1), ("0", 1), ("abc", 1), ("99", C.PARTES_MAX)):
        monkeypatch.setenv("EDITOR_COMP_PARTES", v)
        assert C.partes_comp() == n


def test_cortes_fogem_do_fx_do_buraco_e_da_mascara(tmp_path):
    arq = _plano(tmp_path / "x.mp4", 0, 0.2)
    planos = [{"id": "A", "t0": 0.0, "t1": 2.0}, {"id": "B", "t0": 2.0, "t1": 4.0}, {"id": "C", "t0": 4.0, "t1": 6.0},
              {"id": "D", "t0": 6.5, "t1": 9.0}]                       # buraco de 6,0 a 6,5 antes do D
    res = {p["id"]: {"arquivo": arq} for p in planos}
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 9.0, "planos": planos, "fx": []}
    # alvos 90 e 180: nenhuma fronteira perto (60 e 120 a 30 quadros); 180 cai no buraco e 195 começa depois dele, então
    # o corte vai para o último quadro do C (179), que é lido do próprio plano
    assert C.escolher_cortes(edl, res, 0, 270, 3) == [90, 179]
    assert C.escolher_cortes(edl, res, 0, 240, 2) == [120]           # fronteira de plano no alvo: ela
    # whip em 3,0 s (quadro 90): o corte foge da janela dele com folga
    edl["fx"] = [{"tipo": "whip", "t": 3.0}]
    cortes = C.escolher_cortes(edl, res, 0, 270, 3)
    jan = C.FX.janela(edl["fx"][0])
    assert len(cortes) == 2 and all(not (jan[0] * FPS - C.FOLGA_FX - 1 <= c <= jan[1] * FPS + C.FOLGA_FX + 1) for c in cortes)
    # gagueira olha 2 quadros para trás: também não corta logo antes dela
    edl["fx"] = [{"tipo": "gagueira", "t": 4.0, "dur": 0.4}]
    assert all(not (120 - C.FOLGA_FX <= c <= 132 + C.FOLGA_FX) for c in C.escolher_cortes(edl, res, 0, 240, 2))
    # máscara: no meio de um plano que usa a máscara não corta (ela tem memória entre quadros); na fronteira, sim
    edl["fx"] = []
    um = [{"id": "A", "t0": 0.0, "t1": 9.0, "fundo": {"desfoque": 0.5}}]
    e1 = {**edl, "planos": um}
    assert C.escolher_cortes(e1, {"A": {"arquivo": arq}}, 0, 270, 3, mascara=True) == []
    assert len(C.escolher_cortes(e1, {"A": {"arquivo": arq}}, 0, 270, 3, mascara=False)) == 2
    # texto de trás: o corte que partiria uma janela dele é vetado
    presentes = lambda ks: [k for k in ks if 100 <= k < 140]          # noqa: E731
    cortes = C.escolher_cortes({**edl, "planos": [{"id": "A", "t0": 0.0, "t1": 9.0}]}, {"A": {"arquivo": arq}}, 0, 270, 3,
                               mascara=True, atras_presentes=presentes)
    assert all(not (100 < c < 140) for c in cortes)
    # filme curto ou N=1: não divide
    assert C.escolher_cortes(edl, res, 0, 40, 3) == [] and C.escolher_cortes(edl, res, 0, 270, 1) == []


# ---------------------------------------------------------------- o filme em partes é o mesmo filme
def test_partes_iguais_ao_filme_inteiro(tmp_path):
    edl, res, mix = _material(tmp_path)
    r1 = C.compor(edl, res, None, mix, tmp_path / "f1.mp4", partes=1, nice=0, threads=3)
    r3 = C.compor(edl, res, None, mix, tmp_path / "f3.mp4", partes=3, nice=0, threads=3)
    assert "partes" not in r1
    assert len(r3["partes"]) == 3 and r3["quadros"] == r1["quadros"] == 4 * FPS
    assert sum(p["quadros"] for p in r3["partes"]) == r1["quadros"]
    assert r3["partes"][0]["de"] == 0.0 and r3["partes"][-1]["ate"] == pytest.approx(4.0)
    assert r3["threads_parte"] == max(2, 3 // 3 + 1)
    assert not (tmp_path / "f3.partes").exists()                      # as partes não ficam no disco
    _mesmo_filme(tmp_path / "f1.mp4", tmp_path / "f3.mp4")


def test_partes_com_mascara_e_janela(tmp_path):
    edl, res, mix = _material(tmp_path)
    for p in edl["planos"]:
        p["fundo"] = {"desfoque": 0.6, "destaque": 0.5}
    kw = {"nice": 0, "threads": 3, "janela": (0.5, 4.0)}
    r1 = C.compor(edl, res, None, mix, tmp_path / "j1.mp4", partes=1, recortador=RecortadorRetangulo(), **kw)
    r2 = C.compor(edl, res, None, mix, tmp_path / "j2.mp4", partes=2, recortador=RecortadorRetangulo(), **kw)
    assert len(r2["partes"]) == 2 and r2["quadros"] == r1["quadros"] == round(3.5 * FPS)
    assert r2["pessoa"]["desfoque_quadros"] == r1["pessoa"]["desfoque_quadros"] == r1["quadros"]
    assert r2["janela"] == r1["janela"]
    _mesmo_filme(tmp_path / "j1.mp4", tmp_path / "j2.mp4")


def test_recortador_que_nao_vai_para_outro_processo_compoe_num_so(tmp_path):
    edl, res, mix = _material(tmp_path, n=3)
    r = C.compor(edl, res, None, mix, tmp_path / "f.mp4", partes=3, nice=0, recortador=RecortadorPreso())
    assert "partes" not in r and r["quadros"] == 3 * FPS


def test_parte_que_cai_no_filho_refaz_no_processo_principal(tmp_path):
    edl, res, mix = _material(tmp_path, n=3)
    for p in edl["planos"]:
        p["fundo"] = {"desfoque": 0.6}
    r = C.compor(edl, res, None, mix, tmp_path / "f.mp4", partes=2, nice=0, recortador=RecortadorQueCaiNoFilho())
    assert r["partes"] and all(p["refeita"] for p in r["partes"]) and r["quadros"] == 3 * FPS
    assert r["pessoa"]["desfoque_quadros"] == 3 * FPS


def test_recortador_do_motor_vai_para_outro_processo(dados):
    """Sem modelo (o teste não baixa), o Recortador vai e volta pelo pickle como 'carregue de novo', sem a sessão."""
    import types

    from motor.etapas import pessoa as PESSOA
    rec = PESSOA.Recortador(types.SimpleNamespace(dados=str(dados)))
    de_novo = pickle.loads(pickle.dumps(rec))
    assert isinstance(de_novo, PESSOA.Recortador) and de_novo._dados == str(dados) and not de_novo.disponivel
