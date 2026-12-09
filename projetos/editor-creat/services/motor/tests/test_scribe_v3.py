"""Scribe v3 (ElevenLabs, PAGO) com resposta gravada: nenhuma chamada de rede (01/12/2026)."""
import io
import json
import pathlib

import jsonschema
import pytest

from motor.etapas import vozes
from motor.etapas.qa import Conferencia
from motor.provedores import transcricao_scribe as S

AQUI = pathlib.Path(__file__).resolve().parent
RESPOSTA = json.loads((AQUI / "dados" / "scribe_v3_resposta.json").read_text())
SCHEMA = json.loads((AQUI.parents[2] / "packages" / "schemas" / "analise.schema.json").read_text())


def _tr():
    return S.converter_resposta(RESPOSTA, "pt", "scribe_v3")


def test_scribe_converte_no_formato_da_frente_a():
    tr = _tr()
    jsonschema.Draft202012Validator(SCHEMA["properties"]["transcricao"]).validate(tr)
    assert tr["provedor"] == "scribe" and tr["modelo"] == "scribe_v3" and tr["idioma"] == "pt" and tr["vad"] is False
    assert [s["texto"] for s in tr["segmentos"]] == ["Oi, gente!", "Bora pra Creat?", "Bora sim, Marcos, vamos gravar agora com a equipe toda."]
    for s in tr["segmentos"]:
        for w in s["palavras"]:
            assert len(w) == 4 and isinstance(w[2], str) and 0.0 <= w[3] <= 1.0 and w[0] <= w[1]
    todas = [w[2] for s in tr["segmentos"] for w in s["palavras"]]
    assert "(risos)" not in todas and " " not in todas and "eco" not in todas      # audio_event, spacing e palavra sem tempo


def test_scribe_quem_mais_fala_vira_f1():
    tr = _tr()
    # speaker_1 fala ~3,5 s e speaker_0 ~1,5 s: F1 é a voz principal do arquivo, mesmo falando depois
    assert [s["falante"] for s in tr["segmentos"]] == ["F2", "F2", "F1"]
    assert S.rotulos_falantes([{"speaker_id": "speaker_0", "start": 0, "end": 1}, {"speaker_id": "speaker_1", "start": 1, "end": 2}]) == \
        {"speaker_0": "F1", "speaker_1": "F2"}                                       # empate: quem fala antes


def test_scribe_confianca_vem_do_logprob():
    tr = _tr()
    conf = {w[2]: w[3] for s in tr["segmentos"] for w in s["palavras"]}
    assert conf["Marcos,"] == 0.99 and conf["Creat?"] == 0.08                     # exp(-0,01) e exp(-2,5)
    assert S._conf(None) == S.CONF_SEM_LOGPROB and S._conf(0.5) == 1.0


def test_scribe_alimenta_conferencia_e_vozes():
    tr = _tr()
    pal = Conferencia.palavras(tr)
    assert all(len(w) == 4 for w in pal) and [w[2] for w in pal][:2] == ["oi", "gente"]
    assert len(Conferencia.palavras(tr, conf_min=0.5)) == len(pal) - 1            # "Creat?" (0,08) sai da conferência exigente
    pedacos = vozes.dividir(tr["segmentos"][2])
    assert pedacos and all(p["falante"] == "F1" for p in pedacos)                # o rótulo de quem fala segue nos pedaços


def test_scribe_desligado_sem_chave(monkeypatch):
    from motor import config
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "scribe")
    with pytest.raises(RuntimeError, match="ELEVENLABS_API_KEY"):
        S.Scribe()
    assert config.Config().provedor_efetivo("transcricao") == "faster-whisper"


def test_scribe_keyterms_validos():
    dicas = ["creat.MTT", "Creat", "creat", "Marcos", "", "x" * 51, "um dois tres quatro cinco seis", "a[b]", *[f"t{i}" for i in range(200)]]
    k = S.keyterms(dicas)
    assert k[:3] == ["creat.MTT", "Creat", "Marcos"] and len(k) == S.KEYTERMS_MAX
    assert all(len(t) <= 50 and len(t.split()) <= 5 and not (set(t) & set("<>{}[]\\")) for t in k)


def _scribe(monkeypatch, **env):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "xi-teste")
    monkeypatch.delenv("EDITOR_SCRIBE_MODELO", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(S.subprocess, "run", lambda cmd, check=True: pathlib.Path(cmd[-1]).write_bytes(b"aac-falso"))
    return S.Scribe()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_scribe_v3_por_padrao_e_pedido_certo(monkeypatch, tmp_path):
    sc = _scribe(monkeypatch)
    assert sc.modelo == "scribe_v3"
    pedidos = []
    monkeypatch.setattr(S.urllib.request, "urlopen", lambda rq, timeout=0: pedidos.append(rq) or _Resp(json.dumps(RESPOSTA).encode()))
    progresso = []
    tr = sc.transcrever(tmp_path / "a.wav", idioma="pt", dicas=["creat.MTT", "Xande"], progresso=progresso.append)
    rq = pedidos[0]
    corpo = rq.data.decode("utf-8", "replace")
    assert rq.full_url == S.URL and rq.get_header("Xi-api-key") == "xi-teste"
    for campo, valor in (("model_id", "scribe_v3"), ("language_code", "por"), ("diarize", "true"), ("timestamps_granularity", "word"),
                         ("keyterms", "creat.MTT"), ("keyterms", "Xande")):
        assert f'name="{campo}"\r\n\r\n{valor}\r\n' in corpo
    assert "aac-falso" in corpo and progresso == [1.0] and tr["segmentos"][-1]["falante"] == "F1"


def test_scribe_sem_keyterms_e_modelo_por_variavel(monkeypatch):
    sc = _scribe(monkeypatch, EDITOR_SCRIBE_KEYTERMS="0", EDITOR_SCRIBE_MODELO="scribe_v2")
    campos = dict(sc.campos("pt", ["creat.MTT"]))
    assert campos["model_id"] == "scribe_v2" and "keyterms" not in campos


def test_scribe_erro_http_explica_sem_vazar_chave(monkeypatch, tmp_path):
    import urllib.error
    sc = _scribe(monkeypatch)

    def abrir(rq, timeout=0):
        raise urllib.error.HTTPError(rq.full_url, 402, "pay", {}, io.BytesIO(b'{"detail":"quota_exceeded"}'))
    monkeypatch.setattr(S.urllib.request, "urlopen", abrir)
    with pytest.raises(RuntimeError, match="402 \\(sem saldo") as e:
        sc.transcrever(tmp_path / "a.wav")
    assert "xi-teste" not in str(e.value)
