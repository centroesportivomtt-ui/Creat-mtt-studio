"""voz_natural (09/12, regra do dono de 11/11): o fundo por baixo da fala é constante, sem liga-desliga e sem bombear. Aviso.
Stems sintéticos: palavras (ruído modulado) sobre um piso de ruído controlado; as palavras da legenda dão as pausas."""
import itertools

import numpy as np
import pytest

from motor import config

SR = 48000
PECAS = [("V1", 0.5, 4.0), ("V2", 4.6, 8.0), ("V3", 8.6, 12.0)]


def _db(x):
    return 10 ** (x / 20)


def _palavras():
    """Palavras de 0,35 s com pausas que alternam 0,3 e 0,6 s dentro de cada peça."""
    out = []
    for _, a, b in PECAS:
        t, k = a + 0.1, 0
        while t + 0.35 <= b - 0.1:
            out.append([round(t, 3), round(t + 0.35, 3), f"p{len(out)}", 0])
            t += 0.35 + (0.3 if k % 2 == 0 else 0.6)
            k += 1
    return out


def _stems(tmp_path, piso=(-55, -55, -55), vao=None, bomba=0.0):
    """voz: piso de ruído por peça + palavras; ambiente: o piso dos vãos (vao dB; None = igual ao da peça vizinha)."""
    import soundfile as sf
    rng = np.random.default_rng(7)
    n = int(13.0 * SR)
    voz = np.zeros(n, np.float32)
    amb = np.zeros(n, np.float32)
    pal = _palavras()
    for (_, a, b), p in zip(PECAS, piso):
        i, j = int(a * SR), int(b * SR)
        g = np.full(j - i, _db(p))
        if bomba:                                          # o ganho volta durante a pausa (compressor bombeando)
            t = np.arange(i, j) / SR
            for w, nxt in itertools.pairwise(pal):
                if a <= w[1] and nxt[0] <= b:
                    m = (t >= w[1]) & (t < nxt[0])
                    g[m] = _db(p + bomba * np.clip((t[m] - w[1]) / max(0.05, nxt[0] - w[1]), 0, 1))
        voz[i:j] += (rng.standard_normal(j - i) * g).astype(np.float32)
    for w in pal:                                          # palavra = ruído de banda larga com envelope de sílaba, -20 dB
        i, j = int(w[0] * SR), int(w[1] * SR)
        env = np.sin(np.linspace(0, np.pi, j - i)) ** 0.5
        voz[i:j] += (rng.standard_normal(j - i) * _db(-20) * env).astype(np.float32)
    nivel_vao = vao if vao is not None else piso[0]
    amb[:] = (rng.standard_normal(n) * _db(nivel_vao)).astype(np.float32)
    for _, a, b in PECAS:                                  # o ambiente só preenche os vãos (dentro da peça, o piso é o da voz)
        amb[int(a * SR):int(b * SR)] = 0
    sf.write(tmp_path / "voz.wav", voz, SR)
    sf.write(tmp_path / "amb.wav", amb, SR)
    return {"voz": str(tmp_path / "voz.wav"), "ambiente": str(tmp_path / "amb.wav")}


def _edl(voz=True, legenda=True):
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 13.0, "fontes": {},
            "voz": [{"id": i, "fonte": "a", "s0": a, "s1": b, "t0": a, "t1": b} for i, a, b in PECAS] if voz else [],
            "planos": [], "motion": [], "legendas": {"palavras": _palavras() if legenda else []}, "trilha": {"chave": None},
            "sfx": [], "master": {"lufs": -14, "tp": -1.0}}


def _rodar(tmp_path, edl, stems):
    from motor.etapas import qa
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), stems=stems, so=["voz_natural"])
    assert rel["aprovado"], "voz_natural é aviso: nunca reprova a versão"
    return rel["checagens"][0]


@pytest.mark.parametrize("legenda", [True, False])
def test_fundo_constante_passa(tmp_path, dados, legenda):
    c = _rodar(tmp_path, _edl(legenda=legenda), _stems(tmp_path))
    assert c["ok"] and not c["bloqueia"] and "constante" in c["detalhe"], c["detalhe"]
    assert c["valor"]["origem"] == "stems" and all(abs(p["piso_db"] + 55) < 6 for p in c["valor"]["pecas"]), c["valor"]["pecas"]


def test_fundo_muda_entre_trechos_avisa(tmp_path, dados):
    c = _rodar(tmp_path, _edl(), _stems(tmp_path, piso=(-55, -38, -55), vao=-46))
    assert not c["ok"] and not c["bloqueia"] and "muda de nível" in c["detalhe"], c["detalhe"]
    assert [s["t"] for s in c["valor"]["saltos"]] == [4.6, 8.6], c["valor"]["saltos"]


def test_ruido_some_entre_trechos_avisa(tmp_path, dados):
    c = _rodar(tmp_path, _edl(), _stems(tmp_path, piso=(-45, -45, -45), vao=-70))
    assert not c["ok"] and "some entre os trechos" in c["detalhe"], c["detalhe"]
    assert len(c["valor"]["buracos"]) == 2


def test_silencio_digital_avisa(tmp_path, dados):
    stems = _stems(tmp_path, piso=(-50, -50, -50))
    import soundfile as sf
    amb, _ = sf.read(stems["ambiente"])
    sf.write(stems["ambiente"], np.zeros_like(amb), SR)     # vão sem nada: zero digital
    c = _rodar(tmp_path, _edl(), stems)
    assert not c["ok"] and "silêncio digital" in c["detalhe"], c["detalhe"]


def test_bombeamento_avisa(tmp_path, dados):
    c = _rodar(tmp_path, _edl(), _stems(tmp_path, bomba=15.0))
    assert not c["ok"] and "bombeando" in c["detalhe"], c["detalhe"]
    assert c["valor"]["subida_mediana_db"] > 4.0


def test_sem_fala_nao_se_aplica(tmp_path, dados):
    c = _rodar(tmp_path, _edl(voz=False), {})
    assert c["ok"] and "não se aplica" in c["detalhe"], c


def test_sem_stem_e_sem_audio_nao_mede(tmp_path, dados):
    """Sem o stem de voz e sem filme legível: não inventa resultado."""
    c = _rodar(tmp_path, _edl(), {})
    assert c["ok"] and "não medido" in c["detalhe"], c


@pytest.mark.parametrize("nome", ["estab_borda", "voz_natural", "legenda_contraste", "logo_animada"])
def test_conferencia_nova_so_avisa_mesmo_quebrando(tmp_path, dados, monkeypatch, nome):
    """As quatro de 09/12 avisam e não seguram a entrega: nem reprovando, nem quebrando. Sem reprovação bloqueante, a saída do QA
    não leva a checagem (é a lista que o pipeline usa para a correção automática) e a versão fica aprovada (nada de qa_reprovado)."""
    import importlib

    from motor.etapas import qa
    mod = importlib.import_module(f"motor.etapas.qa.{nome}")
    assert nome in qa.CHECAGENS and mod.BLOQUEIA is False and qa.CHECAGENS[-1] == "olho_ia"
    for falso in (lambda c: {"ok": False, "detalhe": "defeito"}, lambda c: 1 / 0):
        monkeypatch.setattr(mod, "checar", falso)
        rel = qa.conferir(tmp_path / "final.mp4", _edl(), config.carregar(), so=[nome])
        item = rel["checagens"][0]
        assert rel["aprovado"] and not item["ok"] and not item["bloqueia"], item
        assert "reprovado" not in qa.resumo(rel)
