"""Bloco 2 (03/12): limpeza de voz (DFN3), -14 LUFS e ducking da música LIGADOS DE PONTA A PONTA no caminho padrão.

O caminho é o de produção, sem atalho: análise -> resolvedor (EDL padrão) -> montagem.montar (voz, trilha, mix, planos,
composição e pico conferido no filme). Só o kit de motion (navegador) fica de fora, como em test_sem_fala.

Material sintético gerado aqui: uma "fala" (vogais harmônicas de 140 Hz, uma por palavra da transcrição) com chiado de fundo
constante entre as sílabas, e uma música de volume constante. Assim dá para medir, no stem e no filme:
- a limpeza: o chiado entre as sílabas cai em relação à sílaba (a IA falsa é um portão de ruído; o caso `real` usa o DFN3);
- o ducking: a música sob a fala fica abaixo da música sem fala;
- o master: o filme sai em -14 LUFS (±0,5) com pico real abaixo de -1 dBTP.
"""
import copy
import json
import os
import pathlib
import subprocess
import types

import numpy as np
import pytest
from b_sintetico import analise, direcao

from motor import musica
from motor.etapas import catalogo, passos, resolvedor
from motor.memoria.loja import Loja

SR = 48000
DUR = 30.0
CHIADO = 0.006           # ~ -44 dBFS RMS: fundo de sala/ventilador entre as sílabas


def _fala_wav(arq: pathlib.Path, an: dict) -> np.ndarray:
    """Uma vogal harmônica por palavra (0,06..0,24 s da palavra) e chiado branco constante em tudo."""
    rng = np.random.default_rng(7)
    t = np.arange(int(DUR * SR)) / SR
    vog = sum((0.8 ** k) * np.sin(2 * np.pi * 140.0 * k * t) for k in range(1, 9)).astype(np.float32)
    env = np.zeros_like(t, dtype=np.float32)
    for s in an["transcricao"]["segmentos"]:
        for w0, _w1, _txt, _c in s["palavras"]:
            a, b = int((w0 + 0.06) * SR), int((w0 + 0.24) * SR)
            env[a:b] = np.hanning(b - a).astype(np.float32) ** 0.3
    x = (0.12 * env * vog + CHIADO * rng.standard_normal(len(t))).astype(np.float32)
    import soundfile as sf
    sf.write(arq, x, SR)
    return x


def _trilha(arq: pathlib.Path) -> dict:
    """Música de volume constante (acorde com pulso a 120 bpm): qualquer queda sob a fala é o ducking."""
    import soundfile as sf
    t = np.arange(int(60.0 * SR)) / SR
    pulso = 0.6 + 0.4 * np.exp(-6 * (t % 0.5))
    nota = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 261.63, 329.63)) / 3
    x = (0.2 * pulso * nota).astype(np.float32)
    sf.write(arq, np.stack([x, x], 1), SR)
    return {"id": "t_teste", "clima": "energia", "bpm": 120.0, "fase": 0.0, "dur": 60.0, "chave": str(arq), **musica.mapa(x, SR, bpm=120.0, fase=0.0)}


@pytest.fixture()
def filme(tmp_path, dados):
    """EDL do resolvedor (caminho padrão) sobre a fala sintética, pronto para montar. `dados`: nada baixa da internet."""
    an = analise(dur=DUR)
    wav = tmp_path / "fala.wav"
    _fala_wav(wav, an)
    mp4 = tmp_path / "a001.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s=180x320:r=30:d={DUR}", "-i", str(wav),
                    "-shortest", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-b:a", "192k",
                    str(mp4)], check=True)
    an["arquivo"]["chave"] = str(mp4)
    an["derivados"]["audio_wav"] = str(wav)
    an["sinais"]["tremor"]["media_px"] = 0.5                     # fonte parada: o teste mede o som, não a estabilização
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    edl = resolvedor.resolver(direcao(), cat, [an], loja.modelo("evento-reel"), [_trilha(tmp_path / "trilha.wav")],
                              vocabulario=loja.vocabulario())
    edl["formato"] = {**edl["formato"], "w": 180, "h": 320, "fps": 30}
    return {"pasta": tmp_path, "edl": edl, "wav": wav}


class PortaoDeRuido:
    """IA falsa com cara de limpeza: zera o que fica abaixo de -30 dBFS em janelas de 10 ms (o chiado), deixa a sílaba."""
    disponivel = True

    def __init__(self):
        self.chamadas = []

    def enhance(self, x):
        from scipy.ndimage import uniform_filter1d
        x = np.asarray(x, np.float32)
        self.chamadas.append(len(x))
        j = 480
        n = len(x) // j * j
        rms = np.sqrt(np.mean(x[:n].reshape(-1, j) ** 2, 1) + 1e-12)
        g = np.repeat((rms > 10 ** (-30 / 20)).astype(np.float32), j)
        g = np.concatenate([g, np.full(len(x) - n, g[-1] if len(g) else 1.0, np.float32)])
        return (x * uniform_filter1d(g, 240)).astype(np.float32)


def _gravar_passos(monkeypatch) -> list:
    """Os passos da mesa ao vivo, fora de job (lá eles não são emitidos): guarda cada um para o teste ler o que diria."""
    vistos = []
    original = passos.inicio

    def inicio(chave, **k):
        p = original(chave, **k)
        p.ferramenta = p.ferramenta or k.get("ferramenta")
        vistos.append(p)
        return p
    monkeypatch.setattr(passos, "inicio", inicio)
    return vistos


def _montar(filme, monkeypatch, limpador):
    from motor.etapas import montagem
    from motor.etapas.montagem import overlay as OV
    from motor.etapas.montagem import voz as VZ
    from motor.etapas.montagem.comum import Fontes
    monkeypatch.setattr(OV, "renderizar", lambda *a, **k: {"dir": None, "stats": {}})   # o kit (navegador) não entra no teste
    if limpador is not None:
        monkeypatch.setattr(VZ, "limpador", lambda cfg: limpador)
    vistos = _gravar_passos(monkeypatch)
    pasta = filme["pasta"]
    cfg = types.SimpleNamespace(dados=str(pasta / "dados"), nice=0, render_workers=1, threads=2, som=str(pasta / "sem_kit"))
    rel = montagem.montar(copy.deepcopy(filme["edl"]), pasta / "trab", Fontes(filme["edl"]), cfg, cache_planos=pasta / "cache")
    return rel, {p.chave: p for p in vistos}


def _db(x) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12))


def _faixa_dinamica(x: np.ndarray, trechos) -> float:
    """p90 - p10 do nível em janelas de 20 ms dentro dos trechos (sílaba contra o chiado entre as sílabas), em dB."""
    j = int(0.02 * SR)
    niv = []
    for a, b in trechos:
        seg = x[int(a * SR):int(b * SR)]
        n = len(seg) // j * j
        if n:
            niv.extend(10 * np.log10(np.mean(seg[:n].reshape(-1, j) ** 2, 1) + 1e-14))
    niv = np.array(niv)
    return float(np.percentile(niv, 90) - np.percentile(niv, 10))


def _musica_sob_fala_e_sem(trilha: np.ndarray, edl: dict) -> tuple[float, float]:
    """(nível da música durante a fala, nível da música longe de qualquer fala) no stem da trilha, em dB."""
    m = trilha.mean(1) if trilha.ndim == 2 else trilha
    fala = np.zeros(len(m), bool)
    perto = np.zeros(len(m), bool)
    for v in edl["voz"]:
        fala[int((v["t0"] + 0.5) * SR):max(int((v["t0"] + 0.5) * SR), int((v["t1"] - 0.2) * SR))] = True
        perto[max(0, int((v["t0"] - 1.2) * SR)):int((v["t1"] + 1.5) * SR)] = True
    fecho = int(float(edl["duracao"] - 1.0) * SR)                     # o acorde final/fade do fim não conta como "sem fala"
    livre = ~perto
    livre[fecho:] = False
    assert fala.sum() > SR and livre.sum() > SR // 2, "material sem trecho de fala ou sem trecho livre para medir"
    return _db(m[fala]), _db(m[livre])


def _lufs_do_filme(final: str) -> tuple[float, float]:
    import pyloudnorm as pyln
    from motor.etapas.montagem import mix as MIX
    a = MIX.audio_do_video(final)
    return float(pyln.Meter(SR).integrated_loudness(a.astype(np.float64))), float(MIX.true_peak_db(a))


def test_resolvedor_liga_limpeza_ducking_e_master_por_padrao(filme):
    """O EDL que o resolvedor escreve (sem ninguém pedir) já traz a limpeza por IA automática em TODA peça de voz, o ducking
    da música e o master em -14 LUFS / -1 dBTP."""
    edl = filme["edl"]
    assert edl["voz"], "a direção sintética tem fala: o EDL precisa de peças de voz"
    for v in edl["voz"]:
        assert v["limpeza"]["auto"] is True and 0 < v["limpeza"]["mistura"] <= 1, v
    duck = edl["trilha"]["ducking"]
    assert float(duck["db"]) >= 8 and duck["desce"] > 0 and duck["sobe"] > 0
    assert edl["master"]["lufs"] == -14 and edl["master"]["tp"] <= -1.0
    assert edl["trilha"]["chave"], "a trilha precisa entrar no filme"


def test_ponta_a_ponta_limpa_toda_fala_abaixa_a_musica_e_sai_em_menos_14(filme, monkeypatch):
    ia = PortaoDeRuido()
    rel, vistos = _montar(filme, monkeypatch, ia)
    edl = filme["edl"]
    au = rel["audio"]
    n = len(edl["voz"])
    # 1) a IA passou em TODA peça de voz, a mistura automática entrou (sem medidor no teste: a mistura de reserva 0,8)
    assert len(ia.chamadas) == n
    assert au["limpeza_ia"] == {"limpas": n, "total": n} and rel["avisos_voz"] == []
    assert all(r["limpeza_ia"] is True and r["mistura"] == pytest.approx(0.8) for r in au["voz"])
    # 2) o que a IA limpou chegou ao stem da voz: o chiado entre as sílabas caiu em relação à sílaba
    import soundfile as sf
    fonte, _ = sf.read(filme["wav"], dtype="float32")
    voz, _ = sf.read(rel["stems"]["voz"], dtype="float32")
    voz = voz.mean(1) if voz.ndim == 2 else voz
    antes = _faixa_dinamica(fonte, [(v["s0"] + 0.06, v["s1"] - 0.06) for v in edl["voz"]])
    depois = _faixa_dinamica(voz, [(v["t0"] + 0.06, v["t1"] - 0.06) for v in edl["voz"]])
    print(f"\nfaixa sílaba/chiado: fonte {antes:.1f} dB -> voz do filme {depois:.1f} dB")
    assert depois >= antes + 6.0
    # 3) ducking: a música sob a fala fica abaixo dela mesma sem fala, e a fala fica acima da música
    trilha, _ = sf.read(rel["stems"]["trilha"], dtype="float32")
    sob, livre = _musica_sob_fala_e_sem(trilha, edl)
    print(f"música sob a fala {sob:.1f} dB, sem fala {livre:.1f} dB (ducking {livre - sob:.1f} dB); "
          f"fala sobre a cama {au['voz_sobre_cama_db']} dB")
    assert livre - sob >= 6.0
    assert au["voz_sobre_cama_db"] is not None and au["voz_sobre_cama_db"] >= 6.0
    # 4) master: -14 LUFS (±0,5) e pico real abaixo de -1 dBTP no mix E no áudio de dentro do filme (depois do AAC)
    assert abs(au["lufs"] - (-14.0)) <= 0.5 and au["true_peak_db"] <= -1.0
    lf, tp = _lufs_do_filme(rel["final"])
    print(f"filme: {lf:.2f} LUFS, pico real {tp:.2f} dBTP")
    assert abs(lf - (-14.0)) <= 0.5 and tp <= -1.0                       # o contrato (master.tp), não -0,9 (revisão 03/12)
    # 5) a mesa ao vivo conta a verdade: DeepFilterNet3 nas n peças
    ps = vistos["montagem.voz"]
    assert "DeepFilterNet3" in ps.ferramenta and ps.numeros.get("limpeza_ia") == n and "sem_limpeza" not in ps.numeros
    assert "sem limpeza" not in (ps.achado or "")
    assert json.loads((filme["pasta"] / "trab" / "montagem.json").read_text())["audio"]["limpeza_ia"] == {"limpas": n, "total": n}


def test_sem_modelo_o_filme_sai_igual_e_o_relatorio_diz(filme, monkeypatch):
    """Modelo DFN3 ausente (download do boot falhou): o filme sai (fala nivelada, ducking e -14 LUFS continuam) e o passo,
    o relatório e o aviso dizem que a voz foi SEM a limpeza por IA (antes o passo dizia "DeepFilterNet3" de qualquer jeito)."""
    class Sem:
        disponivel = False
    rel, vistos = _montar(filme, monkeypatch, Sem())
    n = len(filme["edl"]["voz"])
    au = rel["audio"]
    assert au["limpeza_ia"] == {"limpas": 0, "total": n}
    assert rel["avisos_voz"] and "sem limpeza por IA" in rel["avisos_voz"][0] and f"{n} de {n}" in rel["avisos_voz"][0]
    ps = vistos["montagem.voz"]
    assert "DeepFilterNet3" not in ps.ferramenta and "indisponível" in ps.ferramenta
    assert ps.numeros.get("sem_limpeza") == n and "sem limpeza por IA" in ps.achado
    assert abs(au["lufs"] - (-14.0)) <= 0.5 and au["voz_sobre_cama_db"] >= 6.0      # o resto da cadeia não depende do modelo


def test_render_sem_limpeza_e_refeito_quando_o_modelo_chega(tmp_path, monkeypatch):
    """Filme montado antes de o DFN3 baixar no boot não é reaproveitado para sempre: com o modelo no disco, monta de novo.
    Sem o modelo, reaproveita (refazer daria o mesmo filme). Render com a voz limpa continua reaproveitado."""
    from motor.etapas import montagem
    from motor.etapas.montagem import comum
    from motor.etapas.montagem import dfn3
    edl = {"duracao": 1.0, "voz": [{"id": "V1"}]}
    base = {"edl_hash": comum.hash_obj(edl), "versao": montagem.VERSAO, "kit": montagem.OV._versao_kit()}
    sem_ia = {**base, "audio": {"voz": [{"id": "V1", "limpeza_ia": False}, {"id": "V2", "limpeza_ia": False}]}}
    com_ia = {**base, "audio": {"voz": [{"id": "V1", "limpeza_ia": True}]}}
    cfg = types.SimpleNamespace(dados=str(tmp_path / "dados"))
    monkeypatch.delenv("EDITOR_DFN3", raising=False)
    assert not dfn3.presente(cfg)
    assert montagem.pode_reaproveitar(sem_ia, edl, cfg) and montagem.pode_reaproveitar(com_ia, edl, cfg)
    pasta = tmp_path / "dados" / "modelos" / "dfn3"
    pasta.mkdir(parents=True)
    for nome in dfn3.ARQUIVOS:
        (pasta / nome).write_bytes(b"x")
    assert dfn3.presente(cfg)
    assert not montagem.pode_reaproveitar(sem_ia, edl, cfg)               # o modelo chegou: monta de novo, agora limpa
    assert montagem.pode_reaproveitar(com_ia, edl, cfg)
    assert montagem.pode_reaproveitar({**base}, edl, cfg)                  # filme sem fala (ou relatório antigo sem voz): igual
    assert not montagem.pode_reaproveitar({**com_ia, "versao": "m0"}, edl, cfg)   # as regras de antes continuam valendo
    # revisão 03/12: ONNX no disco que não carrega (aqui, arquivos "x") deixa a marca, e o filme sem limpeza volta a ser
    # reaproveitado (antes, refazia a cada pedido e saía sempre igual, sem limpeza)
    assert not dfn3.Limpador(cfg).disponivel
    assert (pasta / dfn3.MARCA_FALHA).is_file() and not dfn3.utilizavel(cfg) and dfn3.presente(cfg)
    assert montagem.pode_reaproveitar(sem_ia, edl, cfg)
    import time as _t
    _t.sleep(0.01)
    (pasta / "enc.onnx").write_bytes(b"xy")                                 # arquivo novo (outro download): tenta de novo
    assert dfn3.utilizavel(cfg) and not montagem.pode_reaproveitar(sem_ia, edl, cfg)
    dfn3._marcar_falha(pasta, False)                                        # carregou: a marca some
    assert not (pasta / dfn3.MARCA_FALHA).exists()


def _pasta_dfn3_falsa(tmp_path, monkeypatch, sha_bate: bool):
    """Os 3 ONNX com bytes "x" (o onnxruntime recusa). `sha_bate`: a lista de sha256 aponta para esses bytes (arquivo íntegro
    que não carrega, ex.: versão do onnxruntime) em vez do export oficial (arquivo corrompido)."""
    import hashlib
    from motor.etapas.montagem import dfn3
    monkeypatch.delenv("EDITOR_DFN3", raising=False)
    if sha_bate:
        monkeypatch.setattr(dfn3, "ARQUIVOS", {n: hashlib.sha256(b"x").hexdigest() for n in dfn3.ARQUIVOS})
    pasta = tmp_path / "dados" / "modelos" / "dfn3"
    pasta.mkdir(parents=True)
    for nome in dfn3.ARQUIVOS:
        (pasta / nome).write_bytes(b"x")
    return types.SimpleNamespace(dados=str(tmp_path / "dados")), pasta


@pytest.mark.parametrize("erro", [MemoryError("std::bad_alloc"), OSError(5, "Input/output error"), TimeoutError("timed out"),
                                  RuntimeError("onnxruntime: Failed to allocate memory for requested buffer")])
def test_falha_transitoria_nao_marca_o_modelo_e_o_filme_sem_limpeza_e_refeito(tmp_path, monkeypatch, erro):
    """Revisão 03/12, item 9: memória, E/S ou tempo esgotado ao carregar o DFN3 NÃO marcam o modelo como inutilizável (antes,
    uma falha só marcava, e o filme sem limpeza ficava reaproveitado até o EDL mudar). Tenta de novo na próxima montagem."""
    import onnxruntime as ort
    from motor.etapas import montagem
    from motor.etapas.montagem import comum, dfn3
    cfg, pasta = _pasta_dfn3_falsa(tmp_path, monkeypatch, sha_bate=False)      # nem o sha decide: transitória vem antes

    def explode(*a, **k):
        raise erro
    monkeypatch.setattr(ort, "InferenceSession", explode)
    for _ in range(dfn3.FALHAS_MAX + 2):
        assert not dfn3.Limpador(cfg).disponivel
    assert not (pasta / dfn3.MARCA_FALHA).exists() and dfn3.utilizavel(cfg)
    edl = {"duracao": 1.0, "voz": [{"id": "V1"}]}
    sem_ia = {"edl_hash": comum.hash_obj(edl), "versao": montagem.VERSAO, "kit": montagem.OV._versao_kit(),
              "audio": {"voz": [{"id": "V1", "limpeza_ia": False}]}}
    assert not montagem.pode_reaproveitar(sem_ia, edl, cfg)                  # montado sem limpeza por acaso: monta de novo


def test_falha_deterministica_so_marca_depois_de_n_seguidas_e_corrompido_marca_de_uma_vez(tmp_path, monkeypatch):
    from motor.etapas import montagem
    from motor.etapas.montagem import comum, dfn3
    edl = {"duracao": 1.0, "voz": [{"id": "V1"}]}
    sem_ia = {"edl_hash": comum.hash_obj(edl), "versao": montagem.VERSAO, "kit": montagem.OV._versao_kit(),
              "audio": {"voz": [{"id": "V1", "limpeza_ia": False}]}}
    # arquivo íntegro (sha confere) que o onnxruntime recusa: N-1 falhas ainda tentam de novo, a N-ésima marca
    cfg, pasta = _pasta_dfn3_falsa(tmp_path / "a", monkeypatch, sha_bate=True)
    for k in range(1, dfn3.FALHAS_MAX):
        assert not dfn3.Limpador(cfg).disponivel
        assert dfn3._ler_marca(pasta)[1] == k and dfn3.utilizavel(cfg), k
        assert not montagem.pode_reaproveitar(sem_ia, edl, cfg)
    # uma falha transitória no meio não soma na contagem
    import onnxruntime as ort
    real = ort.InferenceSession
    monkeypatch.setattr(ort, "InferenceSession", lambda *a, **k: (_ for _ in ()).throw(MemoryError("bad_alloc")))
    assert not dfn3.Limpador(cfg).disponivel and dfn3._ler_marca(pasta)[1] == dfn3.FALHAS_MAX - 1
    monkeypatch.setattr(ort, "InferenceSession", real)
    assert not dfn3.Limpador(cfg).disponivel
    assert not dfn3.utilizavel(cfg) and montagem.pode_reaproveitar(sem_ia, edl, cfg)   # refazer daria o mesmo filme
    # um carregamento bom apaga a marca
    dfn3._marcar_falha(pasta, False)
    assert dfn3.utilizavel(cfg) and not (pasta / dfn3.MARCA_FALHA).exists()
    # sha256 errado (corrompido): marca de uma vez
    monkeypatch.undo()
    cfg, pasta = _pasta_dfn3_falsa(tmp_path / "b", monkeypatch, sha_bate=False)
    assert not dfn3.Limpador(cfg).disponivel and not dfn3.utilizavel(cfg)
    # marca no formato antigo (só a assinatura): continua definitiva
    (pasta / dfn3.MARCA_FALHA).write_text(dfn3._assinatura(pasta), encoding="utf-8")
    assert not dfn3.utilizavel(cfg)
    assert dfn3.transitoria(OSError(5, "E/S")) and not dfn3.transitoria(FileNotFoundError(2, "x"))
    assert not dfn3.transitoria(RuntimeError("[ONNXRuntimeError] : 7 : INVALID_PROTOBUF : Load model failed"))


def test_musica_volta_nas_pausas_e_desce_de_novo_quando_a_fala_volta(tmp_path):
    """Revisão 03/12, item 7: fala, pausa longa (6 s) e fala de novo. No stem da trilha, a música na pausa sobe pelo menos
    6 dB em relação ao trecho sob a fala e desce de novo (>= 6 dB) quando a fala volta."""
    from motor.etapas.montagem import mix as MIX
    from motor.etapas.montagem.comum import Fontes
    import soundfile as sf
    dur = 15.0
    N = int(dur * SR)
    t = np.arange(N) / SR
    silabas = (np.sin(2 * np.pi * 4 * t) > -0.3)                            # 4 sílabas/s com respiro curto entre elas
    fala = ((t >= 1.0) & (t < 4.0)) | ((t >= 10.0) & (t < 13.0))
    voz = (0.25 * np.sin(2 * np.pi * 160 * t) * silabas * fala).astype(np.float32)
    nota = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 261.63, 329.63)) / 3
    mus = np.stack([0.2 * nota] * 2, 1).astype(np.float32)                   # volume constante: toda variação é ducking
    edl = {"duracao": dur, "trilha": {"ganho_db": -16, "ducking": {"db": 10.0, "desce": 0.4, "sobe": 0.55}},
           "master": {"lufs": -14, "tp": -1.0}, "sfx": [], "planos": [], "fontes": {}, "tom_sala": None}
    r = MIX.mixar(edl, voz, mus, np.zeros((N, 2), np.float32), Fontes(edl), tmp_path, codec=lambda z: z)
    tr, _ = sf.read(r["stems"]["trilha"], dtype="float32")
    m = tr.mean(1)

    def nivel(a, b):
        return _db(m[int(a * SR):int(b * SR)])
    sob1, pausa, sob2 = nivel(1.8, 3.8), nivel(5.5, 9.3), nivel(10.8, 12.8)
    print(f"\nmúsica: sob a fala {sob1:.1f} dB, na pausa {pausa:.1f} dB, sob a fala de novo {sob2:.1f} dB")
    assert pausa - sob1 >= 6.0, (sob1, pausa)
    assert pausa - sob2 >= 6.0, (pausa, sob2)


def _modelos_reais() -> pathlib.Path | None:
    env = os.environ.get("EDITOR_DFN3", "").strip()
    if env and all((pathlib.Path(env) / n).is_file() for n in ("enc.onnx", "erb_dec.onnx", "df_dec.onnx")):
        return pathlib.Path(env)
    return None


@pytest.mark.real
@pytest.mark.skipif(_modelos_reais() is None, reason="modelo real só com EDITOR_DFN3 apontando a pasta dos ONNX")
def test_ponta_a_ponta_com_o_dfn3_de_verdade(filme, monkeypatch, tmp_path):
    """O mesmo filme com o DeepFilterNet3 real (ONNX, CPU). O medidor DNSMOS fica de fora DE PROPÓSITO: na vogal sintética ele
    (com razão) não vê ganho e manteria o original (mistura 0), o que não provaria nada; sem ele vale a mistura de reserva 0,8 e
    o que se mede é o chiado que a IA real tirou chegando ao stem e ao filme."""
    from motor.etapas.montagem import voz as VZ
    monkeypatch.setattr(VZ, "_LIMPADOR", None)
    monkeypatch.setenv("EDITOR_DNSMOS", str(tmp_path / "sem_medidor.onnx"))
    rel, vistos = _montar(filme, monkeypatch, None)
    n = len(filme["edl"]["voz"])
    au = rel["audio"]
    assert au["limpeza_ia"] == {"limpas": n, "total": n}
    assert "DeepFilterNet3" in vistos["montagem.voz"].ferramenta
    assert all(r["mistura"] == pytest.approx(0.8) for r in au["voz"])
    import soundfile as sf
    fonte, _ = sf.read(filme["wav"], dtype="float32")
    voz, _ = sf.read(rel["stems"]["voz"], dtype="float32")
    antes = _faixa_dinamica(fonte, [(v["s0"] + 0.06, v["s1"] - 0.06) for v in filme["edl"]["voz"]])
    depois = _faixa_dinamica(voz.mean(1) if voz.ndim == 2 else voz, [(v["t0"] + 0.06, v["t1"] - 0.06) for v in filme["edl"]["voz"]])
    lf, tp = _lufs_do_filme(rel["final"])
    print(f"\nDFN3 real: faixa sílaba/chiado {antes:.1f} -> {depois:.1f} dB, filme {lf:.2f} LUFS, {tp:.2f} dBTP")
    assert depois >= antes + 3.0
    assert abs(lf - (-14.0)) <= 0.5 and tp <= -1.0
