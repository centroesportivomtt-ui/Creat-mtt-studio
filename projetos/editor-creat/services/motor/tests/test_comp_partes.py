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
    monkeypatch.setattr(C, "_recursos_agora", lambda: {"nucleos": 4, "mem_livre_gb": None, "pids_livres": None})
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


# ---------------------------------------------------------------- 02/12: quantas partes (regra explícita)
def test_regra_de_partes():
    assert C.regra_partes(163, 24, 20.0, 800)[0] == 8                  # produção (v238): 24 vCPU, 163 s
    assert C.regra_partes(120, 24, 20.0, 800)[0] == 8                  # 2 min
    assert C.regra_partes(163, 8, 6.0, 800)[0] == 2                    # Hobby: 8 vCPU / 8 GB
    assert C.regra_partes(20, 24, 20.0, 800)[0] == 1                   # filme curto: um processo, como antes
    assert C.regra_partes(45, 24, 20.0, 800)[0] == 3                   # 15 s por parte, no mínimo
    assert C.regra_partes(163, 24, 4.0, 800)[0] == 2                   # pouca memória livre segura
    n, conta = C.regra_partes(163, 24, 20.0, 400)                      # poucos pids livres seguram (folga de 200, 40 por parte)
    assert n == 5 and conta["tetos"]["pids"] == 5
    assert C.regra_partes(163, 24, 20.0, 150)[0] == 1
    assert C.regra_partes(163, 64, None, None)[0] == 10                # sem cgroup legível: cpu e duração
    assert C.regra_partes(600, 96, 200.0, 5000)[0] == C.PARTES_MAX
    assert C.regra_partes(163, 24, 20.0, 400, manual=12)[0] == 5       # manual não passa do teto de pids
    assert C.regra_partes(10, 4, None, None, manual=4)[0] == 4         # manual troca os tetos de cpu e duração


def test_compor_sem_partes_usa_a_regra(tmp_path, monkeypatch):
    monkeypatch.delenv("EDITOR_COMP_PARTES", raising=False)
    monkeypatch.setattr(C, "_recursos_agora", lambda: {"nucleos": 9, "mem_livre_gb": None, "pids_livres": None})
    monkeypatch.setattr(C, "SEG_POR_PARTE", 1.0)                       # filme de 4 s vira 3 partes (cpu 9 / 3)
    edl, res, mix = _material(tmp_path)
    r = C.compor(edl, res, None, mix, tmp_path / "f.mp4", nice=0)
    assert len(r["partes"]) == 3 and r["partes_regra"]["partes"] == 3 and r["partes_regra"]["tetos"]["cpu"] == 3


# ---------------------------------------------------------------- 02/12: reuso de partes na reedição
def _overlay_png(d, n, mudar=()):
    import cv2
    d.mkdir(parents=True, exist_ok=True)
    for k in range(n):
        o = np.zeros((H, W, 4), np.uint8)
        y = int(0.62 * H) + (20 if k in mudar else 0)
        o[y - 8:y + 8, 40:140] = (255, 255, 255, 230)
        cv2.imwrite(str(d / f"quadro_{k:05d}.png"), o)


def _quadros(arq):
    b = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True, check=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, H, W)


def test_reedicao_recodifica_so_a_parte_que_mudou(tmp_path):
    from motor.etapas.qa import Conferencia
    from motor.etapas.qa import sincronia as SINC
    edl, res, mix = _material(tmp_path, n=6)
    cache = tmp_path / "cache_partes"
    ov1, ov2 = tmp_path / "ov1", tmp_path / "ov2"
    _overlay_png(ov1, 6 * FPS)
    _overlay_png(ov2, 6 * FPS, mudar=range(130, 140))                 # a reedição: a legenda muda só aos 4,3-4,7 s
    kw = {"partes": 3, "nice": 0, "threads": 3, "cache_partes": cache}
    r1 = C.compor(edl, res, str(ov1), mix, tmp_path / "v1.mp4", **kw)
    assert [p["reaproveitada"] for p in r1["partes"]] == [False, False, False] and len(list(cache.glob("*.mp4"))) == 3
    r1b = C.compor(edl, res, str(ov1), mix, tmp_path / "v1b.mp4", **kw)   # mesmo EDL: nada recodifica
    assert r1b["partes_reaproveitadas"] == 3 and r1b["pessoa"] == r1["pessoa"] and r1b["quadros"] == r1["quadros"]
    assert np.array_equal(_quadros(tmp_path / "v1.mp4"), _quadros(tmp_path / "v1b.mp4"))
    r2 = C.compor(edl, res, str(ov2), mix, tmp_path / "v2.mp4", **kw)
    mudou = [p for p in r2["partes"] if not p["reaproveitada"]]
    assert len(mudou) == 1 and mudou[0]["de"] <= 130 / FPS and mudou[0]["ate"] >= 140 / FPS
    # o filme com 2 partes guardadas é o MESMO filme composto do zero (quadro a quadro, mesmos PTS, mesmo formato)
    r3 = C.compor(edl, res, str(ov2), mix, tmp_path / "v2_zero.mp4", partes=3, nice=0, threads=3)
    assert r3["quadros"] == r2["quadros"]
    _mesmo_filme(tmp_path / "v2.mp4", tmp_path / "v2_zero.mp4")
    assert np.array_equal(_quadros(tmp_path / "v2.mp4"), _quadros(tmp_path / "v2_zero.mp4"))
    # áudio contínuo na emenda: a sincronia do QA passa e o áudio é o mesmo do filme composto do zero
    c = Conferencia(tmp_path / "v2.mp4", edl, None, mix=mix, evidencias=tmp_path / "qa")
    s = SINC.checar(c)
    assert s["ok"] and s["valor"]["desvio_ms"] == 0, s
    c0 = Conferencia(tmp_path / "v2_zero.mp4", edl, None, mix=mix, evidencias=tmp_path / "qa0")
    assert np.array_equal(c.audio_final(), c0.audio_final())


def test_parte_guardada_que_destoa_e_recodificada(tmp_path):
    edl, res, mix = _material(tmp_path, n=6)
    cache = tmp_path / "cache_partes"
    kw = {"partes": 3, "nice": 0, "threads": 3, "cache_partes": cache}
    r1 = C.compor(edl, res, None, mix, tmp_path / "v1.mp4", **kw)
    # troca o arquivo guardado da parte do meio por um com outro SPS (outro perfil), com o mesmo nº de quadros
    chave = C.chaves_partes(edl, res, None, None, [(round(p["de"] * FPS), round(p["ate"] * FPS)) for p in r1["partes"]],
                            crf=17, threads=r1["threads_parte"])[1]
    q = r1["partes"][1]["quadros"]
    arq = cache / f"{chave}.mp4"
    arq.unlink()
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}", "-frames:v", str(q),
                    "-c:v", "libx264", "-profile:v", "baseline", "-pix_fmt", "yuv420p", str(arq)], check=True)
    r2 = C.compor(edl, res, None, mix, tmp_path / "v2.mp4", **kw)
    assert [p["reaproveitada"] for p in r2["partes"]] == [True, False, True]
    _mesmo_filme(tmp_path / "v1.mp4", tmp_path / "v2.mp4")


def test_chave_da_parte_muda_com_o_que_muda_os_pixels(tmp_path):
    edl, res, mix = _material(tmp_path, n=6)
    tr = [(0, 60), (60, 120), (120, 180)]
    base = C.chaves_partes(edl, res, None, None, tr, crf=17, threads=2)
    assert base == C.chaves_partes(edl, res, None, None, tr, crf=17, threads=2) and len(set(base)) == 3
    assert C.chaves_partes(edl, res, None, None, tr, crf=18, threads=2) != base                     # encode
    e2 = json.loads(json.dumps(edl))
    e2["planos"][5]["cor"] = "quente"           # plano do último trecho (e vizinho do trecho do meio, pelo salto na emenda)
    k2 = C.chaves_partes(e2, res, None, None, tr, crf=17, threads=2)
    assert k2[0] == base[0] and k2[2] != base[2]
    e3 = json.loads(json.dumps(edl))
    e3["fx"].append({"tipo": "flash", "t": 1.5})                                                  # FX no 1o trecho
    assert C.chaves_partes(e3, res, None, None, tr, crf=17, threads=2)[1:] == base[1:]
    assert C.chaves_partes(e3, res, None, None, tr, crf=17, threads=2)[0] != base[0]
    # recortador sem assinatura: não guarda (não há como saber se a máscara mudou)
    assert C.chaves_partes(edl, res, None, None, tr, crf=17, threads=2, recortador=RecortadorRetangulo()) == [None] * 3


def test_limpar_cache_partes(tmp_path):
    import time
    cache = tmp_path / "c"
    cache.mkdir()
    for i in range(4):
        (cache / f"k{i}.mp4").write_bytes(b"x" * 1_000_000)
        (cache / f"k{i}.json").write_text("{}")
        os.utime(cache / f"k{i}.mp4", (time.time() - 100 + i, time.time() - 100 + i))
    assert C.limpar_cache_partes(cache, 2) == 2_000_000
    assert sorted(p.name for p in cache.iterdir()) == ["k2.json", "k2.mp4", "k3.json", "k3.mp4"]


def test_orcamento_de_pids_entre_planos_e_chromium():
    from motor.etapas.montagem import PIDS_FOLGA_MONTAGEM, PIDS_NAVEGADOR, PIDS_PLANO, teto_pids
    assert teto_pids(6, 6, 0, 850)[:2] == (6, 6)                       # reedição (planos no cache): o overlay fica com tudo
    pl, ov, conta = teto_pids(6, 6, 30, 850)                           # a frio: 6 planos + 4 navegadores cabem
    assert (pl, ov) == (6, 4) and 6 * PIDS_PLANO + 4 * PIDS_NAVEGADOR <= 850 - PIDS_FOLGA_MONTAGEM
    pl, ov, _ = teto_pids(6, 6, 30, 500)                               # aperto: os planos cedem para o overlay ter 2
    assert (pl, ov) == (2, 2) and pl * PIDS_PLANO + ov * PIDS_NAVEGADOR <= 500 - PIDS_FOLGA_MONTAGEM
    assert teto_pids(6, 6, 2, 850)[:2] == (6, 6)                       # só 2 planos a fazer: contam 2, não 6
    assert teto_pids(3, 3, None, None) == (3, 3, None)                 # sem cgroup: nada muda


def test_grade_de_trechos_nao_depende_dos_processos(tmp_path):
    assert C.n_trechos(163, 8) == C.n_trechos(163, 2) == C.n_trechos(163, 4) == 16      # produção: 16 trechos de ~10 s
    assert C.n_trechos(120, 8) == 16 and C.n_trechos(60, 2) == 8 and C.n_trechos(300, 8) == 32
    assert C.n_trechos(4, 3) == 3                                                         # filme curto: um trecho por processo
    # mesmo filme com 2 e depois 3 processos (a memória livre mudou entre as versões): os cortes são os mesmos e tudo é reusado
    edl, res, mix = _material(tmp_path, n=8, dur=3.0)
    cache = tmp_path / "cache_partes"
    r2 = C.compor(edl, res, None, mix, tmp_path / "a.mp4", partes=2, nice=0, threads=3, cache_partes=cache)
    r3 = C.compor(edl, res, None, mix, tmp_path / "b.mp4", partes=3, nice=0, threads=3, cache_partes=cache)
    assert len(r2["partes"]) == len(r3["partes"]) == 8 and r2["processos"] == 2 and r3["processos"] == 3
    assert r3["partes_reaproveitadas"] == 8
    assert np.array_equal(_quadros(tmp_path / "a.mp4"), _quadros(tmp_path / "b.mp4"))


def test_memoria_livre_nao_conta_o_page_cache(monkeypatch):
    from motor.etapas.montagem import comum as CM
    # 20 GB "usados" segundo o mem_anon, mas 18 GB disso é vídeo no page cache (active_file): livre de verdade = 22 GB
    monkeypatch.setattr(CM, "ler_cgroup", lambda *a, **k: {"mem_max": 24e9, "mem_anon": 20e9, "mem_sem_cache": 2e9, "pids": 300,
                                                          "pids_max": 1000})
    monkeypatch.setattr(CM, "nucleos", lambda *a, **k: 24)
    r = C._recursos_agora()
    assert r == {"nucleos": 24, "mem_livre_gb": 22.0, "pids_livres": 700}
    assert C.regra_partes(163, r["nucleos"], r["mem_livre_gb"], r["pids_livres"])[0] == 8
