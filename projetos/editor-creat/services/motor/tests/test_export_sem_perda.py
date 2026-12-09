"""Bloco 5 (03/12): export master sem recompressão de ponta a ponta.

O vídeo do filme passa por UMA codificação com perda (a final, H.264 para o Instagram). O que vem antes é sem perda:
- o clipe de cada plano no cache é UT Video em RGB planar (.mkv), bit a bit igual ao quadro que o render entregou, e é o
  que a composição lê (provado pelo md5 dos quadros: o que entrou no codificador do plano == o que a composição lê);
- o buffer do plano grande vai cru para um arquivo temporário (não mais JPEG);
- a junção das partes da composição e o pico conferido do mix só copiam o fluxo (`-c:v copy`).

A prova de ponta a ponta troca o `ffmpeg` do PATH por um registrador (que chama o ffmpeg de verdade): pega também o que roda
nos processos filhos (planos em pool, partes da composição) e conta, em todas as chamadas da montagem, quantos quadros foram
codificados com perda. Tem de dar exatamente o número de quadros do filme.
"""
import copy
import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import types

import numpy as np
import pytest

from motor.etapas.montagem import comp as C
from motor.etapas.montagem import planos as PL

W, H, FPS = 180, 320, 30
FFMPEG = shutil.which("ffmpeg")


# ---------------------------------------------------------------- material e ferramentas
def _fonte(arq: pathlib.Path, dur: float = 3.0, s: str = "640x360") -> str:
    """Fonte horizontal com movimento (o plano recorta 9:16, amplia e colore: nada de quadro liso que comprime fácil)."""
    subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={s}:r=30:d={dur}",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", str(arq)], check=True)
    return str(arq)


def _plano(**k) -> dict:
    p = {"id": "P1", "fonte": "a", "t0": 0.0, "t1": 1.0, "s0": 0.4, "vel": 1.0, "cor": "mesa", "estab": "nao",
         "enquadre": [[0, 1.1, 0.45, 0.5], [1, 1.25, 0.55, 0.5]]}
    p.update(k)
    return p


def _probe(arq, campos="codec_name,pix_fmt,profile,width,height") -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", f"stream={campos}", "-of", "json",
                          str(arq)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"][0]


def _md5_leitor(arq) -> tuple[str, int]:
    """md5 de todos os quadros como a COMPOSIÇÃO lê o clipe (o mesmo leitor e filtro de comp.py)."""
    h, n = hashlib.md5(), 0
    for q in C.leitor(str(arq), W, H):
        h.update(q.tobytes())
        n += 1
    return h.hexdigest(), n


class _Espiao:
    """Popen de verdade; no codificador do clipe do plano, guarda o md5 do que o render escreveu no stdin."""
    md5: dict = {}

    def __init__(self, real, cmd, **kw):
        self._p = real(cmd, **kw)
        self.stdin = self._p.stdin
        if True:
            hh = hashlib.md5()
            alvo = cmd[-1]
            _Espiao.md5[alvo] = hh
            orig = self._p.stdin

            class Tee:
                def write(self, b):
                    hh.update(b)
                    return orig.write(b)

                def close(self):
                    return orig.close()
            self.stdin = Tee()

    def __getattr__(self, k):
        return getattr(self._p, k)


def _espiar(monkeypatch):
    real = subprocess.Popen
    _Espiao.md5 = {}
    def popen(cmd, *a, **kw):
        cod = isinstance(cmd, list) and "-c:v" in cmd and "-i" in cmd and cmd[cmd.index("-i") + 1] == "-" \
            and str(cmd[-1]).endswith((".mkv", ".mp4"))
        return _Espiao(real, cmd, **kw) if cod else real(cmd, *a, **kw)
    monkeypatch.setattr(PL.subprocess, "Popen", popen)
    return _Espiao.md5


def _render(tmp_path, nome: str, p: dict, src: str, ext: str = ".mkv") -> tuple[dict, pathlib.Path]:
    saida = tmp_path / "cache" / f"{nome}{ext}"
    saida.parent.mkdir(exist_ok=True)
    info = PL.render_plano(p, src, 0.0, str(saida), {"w": W, "h": H, "fps": FPS}, nice=0)
    return info, saida


# ---------------------------------------------------------------- 1) o clipe do plano é sem perda, bit a bit
def test_clipe_do_plano_e_bit_a_bit_o_que_o_render_entregou(tmp_path, monkeypatch):
    src = _fonte(tmp_path / "a.mp4")
    md5 = _espiar(monkeypatch)
    info, saida = _render(tmp_path, "x", _plano(), src)
    assert info["intermediario"] == "utvideo" and info["buffer"] == "cru"
    v = _probe(saida)
    assert v["codec_name"] == "utvideo" and v["pix_fmt"] == "gbrp" and (v["width"], v["height"]) == (W, H)
    tmp = [k for k in md5 if k.startswith(str(saida))]
    assert len(tmp) == 1, md5
    lido, n = _md5_leitor(saida)
    assert n == 30
    assert lido == md5[tmp[0]].hexdigest(), "a composição lê exatamente os pixels que o plano renderizou"


def test_h264_antigo_perde_e_o_sem_perda_nao(tmp_path, monkeypatch):
    """Régua: o mesmo plano no intermediário de antes (H.264 crf 14) NÃO volta igual. Prova que o teste acima mede algo."""
    src = _fonte(tmp_path / "a.mp4")
    md5 = _espiar(monkeypatch)
    info, saida = _render(tmp_path, "y", _plano(), src, ext=".mp4")
    assert info["intermediario"] == "h264" and _probe(saida)["codec_name"] == "h264"
    tmp = [k for k in md5 if k.startswith(str(saida))]
    assert _md5_leitor(saida)[0] != md5[tmp[0]].hexdigest()


# ---------------------------------------------------------------- 2) buffer do plano grande: disco cru, igual ao da RAM
def test_buffer_em_disco_da_o_mesmo_plano_que_a_ram(tmp_path, monkeypatch):
    src = _fonte(tmp_path / "a.mp4")
    p = _plano(estab="sim")                                 # passa pela medição de tremor e pela estabilização também
    info_ram, a = _render(tmp_path, "ram", p, src)
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setenv("EDITOR_BUFFER_DIR", str(tmp_path))
    info_disco, b = _render(tmp_path, "disco", p, src)
    assert info_ram["buffer"] == "cru" and info_disco["buffer"] == "disco" and "aviso_buffer" not in info_disco
    assert _md5_leitor(a) == _md5_leitor(b), "buffer em disco é sem perda: o plano sai idêntico ao do buffer na RAM"
    assert not list(tmp_path.glob("plano_buf_*")), "o arquivo do buffer não fica no disco"


def test_sem_disco_para_o_buffer_cai_no_jpeg_e_avisa(tmp_path, monkeypatch):
    src = _fonte(tmp_path / "a.mp4")
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 10.0)
    info, saida = _render(tmp_path, "j", _plano(), src)
    assert info["buffer"] == "jpeg" and "sem disco para o buffer sem perda" in info["aviso_buffer"]
    assert _md5_leitor(saida)[1] == 30, "a queda continua entregando o plano"


def test_buffer_vidstab_em_disco(tmp_path, monkeypatch):
    """O vidstab devolve um buffer NOVO do mesmo tipo (disco), não uma lista na RAM."""
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setenv("EDITOR_BUFFER_DIR", str(tmp_path))
    b = PL.Buffer.escolher(10, 32, 16)
    assert b.modo == "disco"
    q = np.arange(16 * 32 * 3, dtype=np.uint8).reshape(16, 32, 3)
    b[7] = q
    b[3] = q[::-1].copy()
    novo = b.novo()
    novo[3] = b[3]
    assert novo.modo == "disco" and np.array_equal(novo[3], q[::-1]) and np.array_equal(b[7], q) and list(b) == [3, 7]
    b.fechar()
    novo.fechar()


def test_buffer_em_disco_divide_o_livre_pelos_planos_ao_mesmo_tempo(tmp_path, monkeypatch):
    """Revisão 03/12: com 3 planos em pool, cada filho conta só com 1/3 do que sobra acima da reserva."""
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setenv("EDITOR_BUFFER_DIR", str(tmp_path))
    monkeypatch.setenv("EDITOR_RESERVA_DISCO_MB", "100")
    bytes_mb = 2 * 100 * 1080 * 1920 * 3 / 1e6                  # 2x o buffer de 100 quadros 1080x1920: ~1244 MB
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 100 + bytes_mb * 2)   # cabe 2 buffers, não 3
    monkeypatch.setattr(PL, "_PARALELOS", 1)
    b = PL.Buffer.escolher(100, 1080, 1920)
    assert b.modo == "disco"
    b.fechar()
    monkeypatch.setattr(PL, "_PARALELOS", 3)
    b = PL.Buffer.escolher(100, 1080, 1920)
    assert b.modo == "jpeg" and "3 planos ao mesmo tempo" in b.motivo


def test_pool_de_planos_passa_o_paralelismo_ao_filho(monkeypatch):
    monkeypatch.setattr(PL, "_PARALELOS", 1)
    PL._filho_de_plano(4)
    assert PL._PARALELOS == 4
    PL._filho_de_plano()
    assert PL._PARALELOS == 1
    ex = PL._pool(2)
    try:
        assert ex._initargs == (2,)
    finally:
        ex.shutdown()


def test_disco_que_enche_no_meio_do_plano_vira_jpeg_e_segue(tmp_path, monkeypatch):
    """ENOSPC no pwrite: o que já estava no disco passa a JPEG, o arquivo fecha, o plano segue e o motivo vai ao relatório."""
    monkeypatch.setenv("EDITOR_PLANO_RAM_MB", "0.001")
    monkeypatch.setenv("EDITOR_BUFFER_DIR", str(tmp_path))
    b = PL.Buffer.escolher(10, 64, 48)
    assert b.modo == "disco"
    base = (np.indices((48, 64)).sum(0) * 2 % 256).astype(np.uint8)
    q = [np.stack([base, base[::-1], base[:, ::-1]], -1) for _ in range(3)]
    b[0], b[1] = q[0], q[1]
    real = os.pwrite

    def cheio(fd, data, pos):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(PL.os, "pwrite", cheio)
    b[2] = q[2]
    monkeypatch.setattr(PL.os, "pwrite", real)
    assert b.modo == "jpeg" and "encheu no meio do plano" in b.motivo and b._f is None
    assert list(b) == [0, 1, 2]
    for k in range(3):
        assert np.abs(b[k].astype(int) - q[k].astype(int)).mean() < 3.0      # JPEG q95 4:4:4: quase igual
    assert b.novo().modo == "jpeg" and "encheu" in b.novo().motivo
    b.fechar()


# ---------------------------------------------------------------- 3) escolha do intermediário e queda segura
def test_escolha_sem_perda_por_padrao_e_queda_sem_disco(tmp_path, monkeypatch):
    monkeypatch.delenv("EDITOR_INTERMEDIARIO", raising=False)
    fmt = {"w": 1080, "h": 1920, "fps": 30}
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 100_000.0)
    assert PL.escolher_intermediario(1800, fmt, tmp_path)["modo"] == PL.SEM_PERDA
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 2_000.0)  # 1800 quadros 1080x1920 sem perda ~ 5,6 GB: não cabe
    esc = PL.escolher_intermediario(1800, fmt, tmp_path)
    assert esc["modo"] == PL.H264 and "sem espaço" in esc["motivo"]
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 100_000.0)
    monkeypatch.setenv("EDITOR_INTERMEDIARIO", "h264")
    assert PL.escolher_intermediario(1800, fmt, tmp_path)["modo"] == PL.H264


def test_cache_h264_antigo_nao_serve_no_caminho_padrao(tmp_path):
    """Clipe .mp4 de antes do bloco 5 (com perda) é refeito sem perda; .mkv pronto serve até na queda H.264."""
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "abc.mp4").write_bytes(b"x")
    assert PL._destino(cache, "abc", PL.SEM_PERDA).suffix == ".mkv"
    assert PL._destino(cache, "abc", PL.H264).suffix == ".mp4"
    (cache / "abc.mkv").write_bytes(b"x")
    assert PL._destino(cache, "abc", PL.H264).suffix == ".mkv"


def test_limpar_cache_conta_mkv_e_tira_o_h264_antigo_primeiro(tmp_path):
    c = tmp_path / "c"
    c.mkdir()
    for nome, mb in (("a.mkv", 3), ("b.mp4", 1), ("b.antes.jpg", 0), ("c.mkv", 3)):
        (c / nome).write_bytes(b"\0" * int(mb * 1e6))
    PL.limpar_cache(c, 4)
    assert not (c / "b.mp4").exists() and not (c / "b.antes.jpg").exists()
    assert len(list(c.glob("*.mkv"))) == 1


def test_teto_do_cache_fora_do_volume(tmp_path, monkeypatch):
    from motor.etapas import montagem as M

    class U:
        total = 5_000_000_000
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: U)
    monkeypatch.delenv("EDITOR_CACHE_PLANOS_MB", raising=False)
    monkeypatch.delenv("EDITOR_CACHE_PLANOS_DIR", raising=False)
    assert M.limite_cache_planos_mb(tmp_path) == 750           # no volume: a regra de antes
    monkeypatch.setattr(M, "_mesmo_disco", lambda *_a: False)
    U.total = 100_000_000_000
    assert M.limite_cache_planos_mb(tmp_path, tmp_path / "efemero") == 20000
    monkeypatch.setenv("EDITOR_CACHE_PLANOS_DIR", str(tmp_path / "efemero"))
    assert PL.pasta_cache(tmp_path) == tmp_path / "efemero"


def test_relatorio_conta_as_codificacoes():
    from motor.etapas import montagem as M
    sem = {"P1": {"arquivo": "/c/a.mkv", "info": {"buffer": "cru"}}, "P2": {"arquivo": "/c/b.mkv", "info": None}}
    r = M.intermediario_planos({"intermediario": {"modo": "sem_perda"}}, sem)
    assert r["codificacoes_com_perda"] == 1 and r["codec"] == "utvideo" and "aviso" not in r
    misto = {**sem, "P3": {"arquivo": "/c/c.mp4", "info": {"buffer": "jpeg"}}}
    r = M.intermediario_planos({"intermediario": {"modo": "h264", "motivo": "disco"}}, misto)
    assert r["codificacoes_com_perda"] == 2 and r["codec"] == "misto" and "2 codificações" in r["aviso"]


# ---------------------------------------------------------------- 4) ponta a ponta: uma codificação com perda só
def _registrador(pasta: pathlib.Path) -> pathlib.Path:
    """`ffmpeg` falso no PATH: grava os argumentos de cada chamada (um arquivo por chamada, sem disputa entre processos) e
    executa o ffmpeg de verdade."""
    bin_ = pasta / "bin"
    log = pasta / "chamadas"
    bin_.mkdir()
    log.mkdir()
    f = bin_ / "ffmpeg"
    f.write_text(f'#!/bin/sh\nt=$(mktemp -p "{log}")\nfor a in "$@"; do printf "%s\\037" "$a" >> "$t"; done\nexec "{FFMPEG}" "$@"\n')
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return log


def _chamadas(log: pathlib.Path) -> list[list[str]]:
    return [x.read_text().split("\037")[:-1] for x in log.iterdir()]


@pytest.fixture()
def filme(tmp_path, dados):
    from b_sintetico import analise, direcao

    from motor.etapas import catalogo, resolvedor
    from motor.memoria.loja import Loja
    an = analise(dur=30.0)
    mp4 = tmp_path / "a001.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=30", "-f", "lavfi",
                    "-i", "sine=f=220:d=30:sample_rate=48000", "-shortest", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(mp4)], check=True)
    an["arquivo"]["chave"] = str(mp4)
    an["midia"].update(w=640, h=360)
    an["sinais"]["tremor"]["media_px"] = 0.5
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    from test_audio_ponta_a_ponta import _trilha               # a mesma música sintética do bloco 2
    edl = resolvedor.resolver(direcao(), cat, [an], loja.modelo("evento-reel"), [_trilha(tmp_path / "trilha.wav")],
                              vocabulario=loja.vocabulario())
    edl["formato"] = {**edl["formato"], "w": W, "h": H, "fps": FPS}
    return {"pasta": tmp_path, "edl": edl}


def test_ponta_a_ponta_uma_codificacao_com_perda(filme, monkeypatch):
    from motor.etapas import montagem
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.qa.formato import _faststart
    from motor.etapas.montagem.comum import Fontes, quadro
    pasta, edl = filme["pasta"], filme["edl"]
    monkeypatch.setattr(OV, "renderizar", lambda *a, **k: {"dir": None, "stats": {}})   # o kit (navegador) fica de fora
    monkeypatch.setenv("EDITOR_COMP_PARTES", "2")            # composição em 2 partes: a junção tem de ser cópia
    monkeypatch.setenv("EDITOR_CACHE_PARTES", "0")
    monkeypatch.delenv("EDITOR_INTERMEDIARIO", raising=False)
    log = _registrador(pasta)
    monkeypatch.setenv("PATH", f"{pasta / 'bin'}{os.pathsep}{os.environ['PATH']}")
    cfg = types.SimpleNamespace(dados=str(pasta / "dados"), nice=0, render_workers=1, threads=2, som=str(pasta / "sem_kit"))
    cache = pasta / "cache"
    rel = montagem.montar(copy.deepcopy(edl), pasta / "trab", Fontes(edl), cfg, cache_planos=cache)

    final = pathlib.Path(rel["final"])
    NF = quadro(edl["duracao"], FPS)
    chamadas = _chamadas(log)
    assert chamadas, "o registrador não viu o ffmpeg (PATH)"

    # (a) planos: todos sem perda, nenhum H.264 no cache
    arqs = [pathlib.Path(v["arquivo"]) for v in rel["planos"].values()]
    assert arqs and all(a.suffix == ".mkv" and a.parent == cache for a in arqs)
    for a in arqs:
        v = _probe(a)
        assert (v["codec_name"], v["pix_fmt"]) == ("utvideo", "gbrp")
    assert not list(cache.glob("*.mp4"))
    assert rel["intermediario"]["codificacoes_com_perda"] == 1 and rel["intermediario"]["codec"] == "utvideo"
    assert "aviso" not in rel["intermediario"]

    # (b) toda codificação com perda do vídeo é a do filme (partes em trab/), e soma exatamente os quadros do filme
    def codec_v(c):
        return c[c.index("-c:v") + 1] if "-c:v" in c else None
    com_perda = [c for c in chamadas if codec_v(c) not in (None, "copy", "utvideo") or "libx264" in c]
    assert com_perda, chamadas
    for c in com_perda:
        assert codec_v(c) == "libx264" and str(pasta / "trab") in c[-1] and str(cache) not in c[-1], c
        assert "-g" in c and c[c.index("-g") + 1] == str(2 * FPS)
    quadros_codificados = sum(round(float(c[c.index("-t") + 1]) * FPS) for c in com_perda)
    assert quadros_codificados == NF, f"{quadros_codificados} quadros codificados com perda para um filme de {NF}"
    partes = rel["composicao"].get("partes") or [None]
    assert len(com_perda) == len(partes) >= 2 and len({c[-1] for c in com_perda}) == len(com_perda), \
        "uma codificação por parte, nenhuma parte codificada duas vezes"

    # (c) o que escreve o filme depois disso só copia o vídeo
    for c in chamadas:
        if c[-1].endswith(".mp4") and str(pasta / "trab") in c[-1] and c not in com_perda and "-i" in c:
            assert codec_v(c) == "copy", c

    # (d) o arquivo de entrega continua no formato do Instagram (a mesma régua da conferência)
    v = _probe(final, "codec_name,profile,pix_fmt,width,height,r_frame_rate")
    assert (v["codec_name"], v["profile"], v["pix_fmt"], v["width"], v["height"]) == ("h264", "High", "yuv420p", W, H)
    assert v["r_frame_rate"] == "30/1" and _faststart(final)
    a = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name,sample_rate",
                                   "-of", "json", str(final)], capture_output=True, text=True, check=True).stdout)["streams"][0]
    assert (a["codec_name"], a["sample_rate"]) == ("aac", "48000")
    chaves = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries",
                             "frame=pts_time", "-of", "csv=p=0", str(final)], capture_output=True, text=True, check=True).stdout.split()
    t = sorted(float(x.strip(",")) for x in chaves if x.strip(","))
    assert t and t[0] < 0.05 and max(np.diff(t + [NF / FPS])) <= 2.0 + 1e-6, f"quadros-chave em {t}"
    n = int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(final)], capture_output=True, text=True,
                           check=True).stdout.strip())
    assert n == NF


def test_ponta_a_ponta_sem_disco_cai_no_h264_e_registra(filme, monkeypatch):
    from motor.etapas import montagem
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.montagem.comum import Fontes
    pasta, edl = filme["pasta"], filme["edl"]
    monkeypatch.setattr(OV, "renderizar", lambda *a, **k: {"dir": None, "stats": {}})
    monkeypatch.setenv("EDITOR_CACHE_PARTES", "0")
    monkeypatch.setattr(PL, "livre_mb", lambda _p: 1.0)
    cfg = types.SimpleNamespace(dados=str(pasta / "dados"), nice=0, render_workers=1, threads=2, som=str(pasta / "sem_kit"))
    rel = montagem.montar(copy.deepcopy(edl), pasta / "trab", Fontes(edl), cfg, cache_planos=pasta / "cache")
    im = rel["intermediario"]
    assert im["codec"] == "h264" and im["codificacoes_com_perda"] == 2 and "sem espaço" in im["aviso"]
    assert all(pathlib.Path(v["arquivo"]).suffix == ".mp4" for v in rel["planos"].values())
    assert pathlib.Path(rel["final"]).exists(), "a queda segue montando o filme como antes"
