"""23/12 (noite): a ficha da prateleira diz tudo o que se vê no quadro, a foto só vira vídeo da MESMA coisa, e o vídeo de 24 ou 25 quadros toca sem
repetir quadro. Vídeos e fichas inventados, nenhum teste faz rede; a prateleira de verdade só é lida."""
from __future__ import annotations

import json
import subprocess

import numpy as np
import pytest
from test_apoio_completo_2312 import _item, _video, acervo  # noqa: F401
from test_prateleira import _isolado, _servico, casa, pequena  # noqa: F401

from motor.apoio_externo import completar as AC
from motor.apoio_externo import fonte, preparo
from motor.apoio_externo import prateleira as P

REDONDA, SAL_ROSA, SAL_NO_BIFE = "pr-video-carnes-na-grelha-redonda", "pr-video-tigela-de-sal-grosso-rosa", "pr-video-sal-caindo-no-bife-grelhado"


@pytest.fixture()
def de_verdade(_isolado):  # noqa: F811
    P._catalogo.cache_clear()
    yield P
    P._catalogo.cache_clear()


def _ids(**x):
    return [m["id"] for m in P.candidatos(x, projeto="p_t")]


# ================================================================ 1. a ficha
def test_a_comida_que_so_aparece_barra_a_imagem_e_nao_a_oferece(de_verdade):
    churrasco = _ids(busca="churrasco", palavra="churrasquinho", assunto=["churrasco", "carne"], da_vez=["churrasco"])
    assert churrasco and REDONDA not in churrasco                                    # linguiça em espiral e hambúrguer na fala do churrasco brasileiro
    assert REDONDA in _ids(busca="linguiça", palavra="linguiça")
    assert SAL_ROSA not in _ids(busca="sal grosso", palavra="sal grosso", assunto=["sal", "carne"], da_vez=["bife"])
    assert SAL_ROSA in _ids(busca="sal grosso", palavra="sal grosso")
    assert SAL_ROSA not in _ids(busca="macarrão", palavra="macarrão")               # o macarrão do fundo não responde por macarrão


@pytest.mark.parametrize("dito", ["sal de parrilla", "salzinho de parrilla"])
def test_sal_de_parrilla_pede_carne_na_imagem(de_verdade, dito):
    assert _ids(busca="sal grosso", palavra=dito) == [SAL_NO_BIFE]
    # já usada no filme: nenhuma outra entra, e fica quem fala
    assert P.candidatos({"busca": "sal grosso", "palavra": dito}, projeto="p_t", usados=[SAL_NO_BIFE]) == []


def test_a_exigencia_nova_nao_tira_a_imagem_do_filme_entregue(de_verdade):
    x = {"busca": "sal de parrilla", "palavra": "sal de parrilla"}
    assert P.responde(SAL_ROSA, x) == "" and P.responde(SAL_ROSA, x, hoje=True) != ""
    f = {"provedor": P.PROVEDOR, "ref": SAL_ROSA, "busca": "sal de parrilla"}
    assert fonte.nao_serve_mais(f, palavra="sal de parrilla") == "" and fonte.nao_serve_mais(f, palavra="sal de parrilla", hoje=True) != ""
    assert P.responde(REDONDA, {"busca": "carne", "palavra": "carne"}) == ""        # a ficha corrigida ganhou o que faltava sem perder o que respondia


def test_toda_ficha_da_casa_continua_inteira(de_verdade):
    d = json.loads(P.ARQ.read_text(encoding="utf-8"))
    assert len(P.catalogo()["itens"]) == len(d["itens"])
    for m in d["itens"]:
        assert not set(m.get("aparece") or []) & set(m["conceitos"]), m["id"]


# ================================================================ 2. a foto e o vídeo
def test_a_foto_so_da_lugar_ao_video_da_mesma_coisa(acervo, casa):  # noqa: F811
    d0 = json.loads(P.ARQ.read_text(encoding="utf-8"))
    d0["conceitos"].setdefault("batata_frita", {"nome": "batata frita", "pt": ["batata frita"], "en": ["fries"]})
    d0["itens"] = [_item("batata-foto", ["batata"]), _video("fritas", ["batata_frita"])]
    P.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    P._catalogo.cache_clear()
    s = _servico(casa)
    foto = s._na_prateleira({"busca": "batata", "palavra": "batata"}, set(), tipo="imagem")
    d = {"blocos": [{"id": "B1", "cobertura": [{"m": "M900.1", "busca": "batata", "na_palavra": "batatinha", "apoio": foto}]}]}
    assert AC.foto_vira_video(d, s) == [] and d["blocos"][0]["cobertura"][0]["apoio"] == foto
    assert "batata" not in AC.TAMBEM


# ================================================================ 3. a cadência
def _filmar(arq, fps, s=6, w=180, h=320):
    """Uma textura que anda o mesmo tanto a cada quadro: quadro repetido aparece como diferença zero. O relógio do arquivo é grosso
    (1/fps), como o dos vídeos do banco: conta arredondada nele repetia quadro."""
    fundo = np.kron(np.random.default_rng(7).integers(40, 200, (h // 20, w // 20), np.uint8), np.ones((20, 20), np.uint8))
    q = b"".join(np.roll(fundo, 5 * i, axis=1).tobytes() for i in range(int(s * fps)))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-video_track_timescale", str(fps), str(arq)], input=q, check=True)
    return arq


def _repetidos(arq):
    q = preparo._quadros(arq, 30, 4.0, lado=320)
    d = np.abs(np.diff(q.astype(np.int16), axis=0)).mean(axis=(1, 2))
    return len(q), int((d < 0.35 * np.median(d)).sum())


@pytest.mark.parametrize("fps", [24, 25])
def test_o_video_de_24_e_25_quadros_toca_sem_soluco(tmp_path, fps):
    v = _filmar(tmp_path / "v.mp4", fps)
    passo = preparo.corrida(v, 3.9)
    assert passo == pytest.approx(30 / fps)
    antes = preparo.clipe(v, tmp_path / "a.mp4", tipo="video", w=180, h=320, dur=3.9)
    hoje = preparo.clipe(v, tmp_path / "b.mp4", tipo="video", w=180, h=320, dur=3.9, ini=0.5, corrido=True)
    assert antes["dur"] == hoje["dur"] == 3.9
    assert _repetidos(tmp_path / "a.mp4")[1] >= 15 and _repetidos(tmp_path / "b.mp4") == (117, 0)


def test_origem_curta_ou_que_ja_serve_fica_como_era(tmp_path):
    assert preparo.corrida(_filmar(tmp_path / "curto.mp4", 25, s=4), 3.9) == 1.0      # não há imagem para 4,7 s
    assert preparo.corrida(_filmar(tmp_path / "trinta.mp4", 30), 3.9) == 1.0
    (tmp_path / "x.mp4").write_bytes(b"nada")
    assert preparo.corrida(tmp_path / "x.mp4", 3.9) == 1.0


def test_o_video_guardado_ganha_arquivo_novo_e_o_do_filme_entregue_fica(acervo, casa):  # noqa: F811
    s = _servico(casa)
    f = s._na_prateleira({"busca": "brasa", "palavra": "brasa"}, set(), tipo="video")
    assert f["corrido"] and s.corrida(f) is f
    velho = {k: v for k, v in f.items() if k != "corrido"}
    velho["id"] = s._fid({"provedor": f["provedor"], "tipo": "video", "id": f["ref"]}, antes=True)
    velho["chave"] = f["chave"].replace(f["id"], velho["id"])
    d = {"blocos": [{"id": "B1", "cobertura": [{"m": "M900.1", "busca": "brasa", "na_palavra": "brasa", "apoio": dict(velho, situacao=True)}]}]}
    AC.foto_vira_video(d, s)
    novo = d["blocos"][0]["cobertura"][0]["apoio"]
    assert novo["id"] == f["id"] != velho["id"] and novo["corrido"] and novo["situacao"] and s.conferir(novo)
    # o mesmo vídeo, com o nome de antes, já está no filme: não entra de novo com o nome novo
    assert s._na_prateleira({"busca": "brasa", "palavra": "brasa"}, {velho["id"]}, tipo="video") is None


def test_materializar_le_mais_da_origem_quando_corre(acervo, casa, monkeypatch, tmp_path):  # noqa: F811
    s, visto = _servico(casa), {}
    f = s._na_prateleira({"busca": "brasa", "palavra": "brasa"}, set(), tipo="video")
    v = _filmar(tmp_path / "v.mp4", 25, s=9)
    monkeypatch.setattr(s, "_baixar", lambda a, bruto, ref: bruto.write_bytes(v.read_bytes()))
    monkeypatch.setattr(preparo, "melhor_pedaco", lambda o, dur: visto.setdefault("le", dur) * 0)
    monkeypatch.setattr(preparo, "clipe", lambda o, alvo, **k: (visto.update(k), alvo.write_bytes(b"x")))
    monkeypatch.setattr(preparo, "luz", lambda *a, **k: None)
    monkeypatch.setattr(preparo, "parado", lambda *a: False)
    s.materializar(f)
    assert visto["le"] == pytest.approx(f["dur"] * 1.2) and visto["corrido"] is True
