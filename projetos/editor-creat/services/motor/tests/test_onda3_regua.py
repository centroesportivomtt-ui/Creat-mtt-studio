"""Onda 3 da releitura do editor (15/12, docs/releitura-editor-2026-12-15.md): a conferência a favor do filme.

Calibrado no caso real do Super Kal 15-12 (p_89aa45e10e), 7 versões seguradas por:
- frase_repetida «"oi oi oi" 72x no mix»: o Whisper em laço sobre música; a contagem não cabe no tempo e a forma de onda não se
  repete (0,22 entre as ocorrências; uma janela colada de novo dá 1,00);
- legenda_x_fala 21% a 37%: o mix inteiro transcrito errado; por janela das peças de voz, 61% (a legenda estava certa);
- quadros_pretos 0,00-0,83 s: defeito REAL (voz falando sobre preto; o 1o plano começa em 0,84 s no EDL);
- cobertura_sintonia: só o take da própria fala deslocado é defeito; apoio com pessoa que não fala passa.
Cada teste falha no código de antes de 15/12 e passa no novo (conferido com git stash). Sem modelo: transcritor falso e som
sintético.
"""
from __future__ import annotations

import copy
import pathlib
import re
import subprocess

import numpy as np
import pytest

from motor import config

SR = 16000


# ------------------------------------------------------------------ material sintético
def _fala_sintetica(dur: float, seed: int) -> np.ndarray:
    """Ruído com sílabas (envelope a 4 Hz) que NÃO se repete (cada semente, um som)."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * SR)) / SR
    return (0.1 * rng.normal(0, 1, len(t)) * (0.15 + 0.85 * np.abs(np.sin(2 * np.pi * 4 * t)))).astype(np.float32)


def _wav(tmp_path, x: np.ndarray, nome: str) -> pathlib.Path:
    import soundfile as sf
    arq = tmp_path / nome
    sf.write(str(arq), x, SR)
    return arq


def _com_laco(dur: float, periodo: float = 0.9) -> np.ndarray:
    """A mesma janela de `periodo` s tocada de novo a cada volta: o laço de voz de verdade."""
    trecho = _fala_sintetica(periodo, 3)
    return np.tile(trecho, int(np.ceil(dur / periodo)))[: int(dur * SR)]


def _tr(pal: list[list]) -> dict:
    return {"segmentos": [{"s": 0.0, "e": 99.0, "texto": " ".join(w[2] for w in pal), "palavras": pal}] if pal else []}


def _palavras(texto: str, passo: float = 0.3, t0: float = 0.0) -> list[list]:
    return [[round(t0 + i * passo, 3), round(t0 + i * passo + passo * 0.83, 3), w, 0.9] for i, w in enumerate(texto.split())]


def _edl(**kw) -> dict:
    e = {"versao": "1", "projeto": "p", "formato": {"w": 270, "h": 480, "fps": 30}, "duracao": 3.0, "fontes": {}, "voz": [],
         "planos": [], "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}}
    e.update(kw)
    return e


def _conferir(tmp_path, edl, so, monkeypatch, textos: dict, **kw):
    from motor.etapas import qa

    def falso(self, nome, arq, **_k):
        if callable(textos.get("_janela")) and nome.startswith("voz_janela:"):
            return textos["_janela"](nome)
        v = textos.get(nome, "")
        return _tr(v if isinstance(v, list) else _palavras(v))
    monkeypatch.setattr(qa.Conferencia, "transcrever", falso)
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), evidencias=tmp_path / "qa", so=so, **kw)
    return rel, {x["id"]: x for x in rel["checagens"]}


# ================================================================== a) frase_repetida: o som decide
FRASE = "vai competir agora"


def test_a_repeticao_impossivel_e_alucinacao_e_nao_barra(tmp_path, dados, monkeypatch):
    """O caso do Super Kal: 72 "oi oi oi" num trecho de 6 s (o Whisper em laço sobre música). Antes: reprovava (contagem)."""
    mix = _wav(tmp_path, _fala_sintetica(8.0, 1), "mix.wav")
    oi = [[round(i * 0.08, 3), round(i * 0.08 + 0.06, 3), "oi", 0.9] for i in range(74)]          # 74 palavras em 6 s
    edl = _edl(duracao=8.0, voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 6, "t0": 0, "t1": 6, "texto": "já cheguei falando aqui"}])
    rel, c = _conferir(tmp_path, edl, ["frase_repetida"], monkeypatch, {"mix": oi}, mix=mix)
    d = c["frase_repetida"]["detalhe"]
    assert rel["aprovado"], d
    assert "alucinação da transcrição" in d and "palavras/s" in d and "oi oi oi" in d


def test_a_frase_repetida_sem_laco_no_som_nao_barra(tmp_path, dados, monkeypatch):
    """A mesma contagem que antes reprovava ("vai competir agora" 3x, roteiro 0x), sobre som que não se repete: passa."""
    mix = _wav(tmp_path, _fala_sintetica(3.0, 2), "mix.wav")
    edl = _edl(voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 1, "t0": 0, "t1": 1, "texto": "pessoal que vai competir aqui"}])
    rel, c = _conferir(tmp_path, edl, ["frase_repetida"], monkeypatch, {"mix": " ".join([FRASE] * 3)}, mix=mix)
    d = c["frase_repetida"]["detalhe"]
    assert rel["aprovado"], d
    assert "não se confirma no som" in d and c["frase_repetida"]["valor"]["descartados"][0]["semelhanca"] < 0.5


def test_a_laco_de_verdade_continua_barrando(tmp_path, dados, monkeypatch):
    """O mesmo texto sobre o laço de verdade (a mesma janela tocada de novo): reprova, com a prova do som no detalhe."""
    mix = _wav(tmp_path, _com_laco(3.0), "mix.wav")
    edl = _edl(voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 1, "t0": 0, "t1": 1, "texto": "pessoal que vai competir aqui"}])
    rel, c = _conferir(tmp_path, edl, ["frase_repetida"], monkeypatch, {"mix": " ".join([FRASE] * 3)}, mix=mix)
    d = c["frase_repetida"]["detalhe"]
    assert not rel["aprovado"] and "laço de voz confirmado no som" in d and "forma de onda" in d, d


def test_a_mix_e_ouvido_no_barramento_da_fala_e_nao_na_musica(tmp_path, dados, monkeypatch):
    """Música tem compasso repetido de propósito: com os stems de fala, o mix é conferido neles (aqui sem laço), não na trilha."""
    mix = _wav(tmp_path, _com_laco(3.0), "mix.wav")                     # o mix "em laço" por causa da música
    voz = _wav(tmp_path, _fala_sintetica(3.0, 5), "voz.wav")             # a fala não se repete
    edl = _edl(voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 1, "t0": 0, "t1": 1, "texto": "pessoal que vai competir aqui"}])
    rel, c = _conferir(tmp_path, edl, ["frase_repetida"], monkeypatch, {"mix": " ".join([FRASE] * 3)}, mix=mix, stems={"voz": str(voz)})
    assert rel["aprovado"] and "ocorrências em voz," in c["frase_repetida"]["detalhe"], c["frase_repetida"]["detalhe"]


def test_a_provas_puras():
    from motor.etapas.qa import frase_repetida as FR
    x = _fala_sintetica(1.0, 9)
    assert FR.correlacao_max(x[:4000], np.concatenate([np.zeros(1000, np.float32), x[:6000]])) > 0.99    # a mesma janela
    assert FR.correlacao_max(x[:4000], _fala_sintetica(1.0, 10)) < 0.3                                   # outro som
    assert FR.tem_silaba(x, SR) and not FR.tem_silaba(0.1 * np.sin(2 * np.pi * 440 * np.arange(SR) / SR), SR)   # zumbido não é fala
    assert FR.impossivel([(0.0, 0.85), (0.9, 1.75), (1.8, 2.65)], 3, [i * 0.3 for i in range(9)], 3.0) is None
    assert "palavras/s" in FR.impossivel([(i * 0.08, i * 0.08 + 0.2) for i in range(72)], 3, [i * 0.08 for i in range(74)], 56.0)
    # estrutura: a mesma janela da fonte em duas peças de voz é laço; a mesma peça sincronizada com o som direto não é
    v1 = {"id": "V1", "fonte": "C1", "s0": 10.0, "s1": 12.0, "t0": 0.0, "t1": 2.0}
    v2 = {"id": "V2", "fonte": "C1", "s0": 10.5, "s1": 11.5, "t0": 5.0, "t1": 6.0}
    assert FR.janelas_repetidas({"voz": [v1, v2]}) and FR.janelas_repetidas({"voz": [v1, {**v2, "fonte": "C2"}]}) == []
    p_sinc = {"id": "P1", "fonte": "C1", "s0": 10.0, "t0": 0.0, "t1": 2.0, "som_direto_db": -20}
    assert FR.janelas_repetidas({"voz": [v1], "planos": [p_sinc]}) == []


# ================================================================== b) legenda_x_fala: a régua é a voz
def _leg_kal():
    texto = "estamos indo para aquela loja agora meu irmão processo começa agora dessa loja reestruturar"
    return [[round(0.5 + i * 0.35, 3), round(0.5 + i * 0.35 + 0.3, 3), w] for i, w in enumerate(texto.split())]


def _janela_ouve(leg, trocar: bool = False):
    def ouvir(nome):
        a = float(re.search(r":([\d.]+)-([\d.]+)$", nome).group(1))
        ws = [[w[0] - a, w[1] - a, ("banana" if trocar else w[2]), 0.9] for w in leg]
        return _tr([w for w in ws if w[0] >= -0.05])
    return ouvir


def test_b_musica_que_atrapalha_o_mix_nao_reprova_se_a_legenda_bate_com_a_voz(tmp_path, dados, monkeypatch):
    """Super Kal v6: 27% no mix (o Whisper em laço na música) e a legenda certa. Antes: reprovava."""
    leg = _leg_kal()
    voz = _wav(tmp_path, _fala_sintetica(6.0, 4), "voz.wav")
    edl = _edl(duracao=6.0, voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 5.5, "t0": 0.4, "t1": 5.9}],
               legendas={"palavras": [w + [0] for w in leg]})
    mix_lixo = [[round(i * 0.08, 3), round(i * 0.08 + 0.06, 3), "o", 0.9] for i in range(60)]
    rel, c = _conferir(tmp_path, edl, ["legenda_x_fala"], monkeypatch, {"mix": mix_lixo, "_janela": _janela_ouve(leg)},
                       mix=voz, stems={"voz": str(voz)})
    d = c["legenda_x_fala"]["detalhe"]
    assert rel["aprovado"], d
    assert "ouvidas no mix (0%)" in d and "na voz (stem voz)" in d and "a música atrapalha" in d
    assert c["legenda_x_fala"]["valor"]["recall_voz"] == 1.0


def test_b_legenda_que_nao_bate_com_a_voz_continua_reprovando(tmp_path, dados, monkeypatch):
    leg = _leg_kal()
    voz = _wav(tmp_path, _fala_sintetica(6.0, 4), "voz.wav")
    edl = _edl(duracao=6.0, voz=[{"id": "V1", "fonte": "a", "s0": 0, "s1": 5.5, "t0": 0.4, "t1": 5.9}],
               legendas={"palavras": [w + [0] for w in leg]})
    rel, c = _conferir(tmp_path, edl, ["legenda_x_fala"], monkeypatch, {"mix": "o o o", "_janela": _janela_ouve(leg, trocar=True)},
                       mix=voz, stems={"voz": str(voz)})
    assert not rel["aprovado"] and "também não bate" in c["legenda_x_fala"]["detalhe"]


def test_b_janelas_da_voz_puras():
    from motor.etapas.qa.legenda_x_fala import janelas_da_voz
    vz = [{"t0": 0.0, "t1": 2.0}, {"t0": 2.4, "t1": 4.0}, {"t0": 10.0, "t1": 11.0}]
    assert janelas_da_voz(vz, 12.0) == [(0.0, 4.3), (9.7, 11.3)]


# ================================================================== c) quadros_pretos: defeito real de montagem
def _edl_kal_preto() -> dict:
    """O começo do Super Kal 15-12 v6 (EDL real, recortado): a voz em 0 s, o 1o plano (sincronizado com ela) só em 0,8446 s."""
    voz = [{"id": "B1.0.0", "fonte": "C04", "s0": 59.8, "s1": 66.34, "t0": 0.0, "t1": 5.8393, "vel": 1.12}]
    planos = [{"id": "P00r0", "fonte": "C04", "s0": 60.746, "t0": 0.8446, "t1": 3.6069, "vel": 1.12},
              {"id": "P00r1", "fonte": "C04", "s0": 63.8397, "t0": 3.6069, "t1": 6.3691, "vel": 1.12}]
    return _edl(duracao=6.3691, voz=voz, planos=planos, formato={"w": 270, "h": 480, "fps": 30})


def test_c_buraco_sem_plano_e_achado_e_coberto_sem_tirar_nada():
    from motor.etapas import conserto_local as K
    from motor.etapas.qa import cobertura_sintonia as CS
    from motor.etapas.qa import quadros_pretos as QP
    edl = _edl_kal_preto()
    assert QP.buracos_sem_plano(edl) == [(0.0, 0.845)]
    qa = {"checagens": [{"id": "quadros_pretos", "ok": False, "bloqueia": True, "valor": [[0.0, 0.83]]}]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert restantes == [] and feitos and "cobre o preto" in feitos[0]
    assert QP.buracos_sem_plano(novo) == [] and len(novo["planos"]) == 2
    p0 = novo["planos"][0]
    assert p0["t0"] == 0.0 and abs(p0["s0"] - 59.8) < 1e-3                                # o take anda junto: continua sincronizado
    assert all(x["sincronizado"] for x in CS.cruzamentos([p0], novo["voz"]))
    assert novo["voz"] == edl["voz"]


def test_c_quadros_pretos_diz_que_e_buraco_sem_plano(tmp_path, dados):
    from motor.etapas.qa import conferir
    f = tmp_path / "f.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=3", "-f", "lavfi", "-i",
                    "sine=f=300:d=3", "-vf", "drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='lt(t,0.8446)'",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(f)], check=True)
    edl = _edl_kal_preto()
    edl["duracao"] = 3.0
    c = conferir(f, edl, config.carregar(), evidencias=tmp_path / "qa", so=["quadros_pretos"])["checagens"][0]
    assert not c["ok"] and c["bloqueia"] and "buraco sem plano no EDL com a voz falando por baixo" in c["detalhe"], c["detalhe"]
    assert c["valor"]["sem_plano"][0]["voz_por_baixo"]


# ================================================================== d) cobertura_sintonia: só quem fala, falando outra coisa
def test_d_decidir_com_a_medida_de_quem_fala():
    from motor.etapas.qa import cobertura_sintonia as CS
    voz = [{"id": "V1", "fonte": "A", "s0": 10.0, "s1": 14.0, "t0": 0.0, "t1": 4.0}]
    planos = [{"id": "P1", "fonte": "B", "s0": 3.0, "t0": 0.0, "t1": 4.0}]
    fr, sg = {"P1": 1.0}, {"P1": 5}
    assert [r["id"] for r in CS.decidir(planos, voz, fr, sg)] == ["P1"]                                     # régua antiga (sem medida)
    assert CS.decidir(planos, voz, fr, sg, fala_tela={"P1": {"fala": False, "motivo": "ninguém fala no take"}}) == []
    r = CS.decidir(planos, voz, fr, sg, fala_tela={"P1": {"fala": True, "motivo": "a voz de V1 fala no take"}})
    assert r and "quem fala aparece falando outra coisa" in r[0]["motivo"]
    anot = [{**planos[0], "cobertura": {"olhar": "produto", "assunto": "a gôndola"}}]
    assert CS.decidir(anot, voz, fr, sg, fala_tela={"P1": {"fala": True, "motivo": "x"}}) == []                # a anotação vale
    assert CS.decidir([{**planos[0], "cobertura": {"olhar": "camera", "assunto": "x"}}], voz, fr, sg) != []    # camera: reprova
    # o take da própria fala deslocado (Super Kal v1, P09: 0,83 s atrás da voz)
    p9 = {"id": "P09", "fonte": "C03", "s0": 12.45, "t0": 18.1627, "t1": 19.8065, "vel": 1.0}
    v4 = {"id": "B4.0.0", "fonte": "C03", "s0": 12.35, "s1": 15.01, "t0": 17.3315, "t1": 19.7065, "vel": 1.12}
    assert CS.mesmo_trecho(p9, v4, 18.1627, 19.7065) and not CS.mesmo_trecho({**p9, "fonte": "C01"}, v4, 18.1627, 19.7065)


@pytest.fixture(scope="module")
def material(tmp_path_factory):
    import sintetico_dialogo as S
    return S.escrever(tmp_path_factory.mktemp("onda3_dialogo"))


class _SemAssinatura:
    disponivel = False

    def __init__(self, *_a, **_k):
        pass


def _conf_dialogo(tmp_path, material, edl):
    from motor.etapas import qa
    from motor.etapas.montagem.comum import Fontes
    return qa.Conferencia(tmp_path / "final.mp4", edl, config.carregar(), evidencias=tmp_path / "qa", fontes=Fontes(edl))


def test_d_quem_aparece_falando_e_medido_no_som_do_take(tmp_path, dados, material, monkeypatch):
    """Duas pessoas (A ~125 Hz, B ~235 Hz), duas câmeras. Por cima da fala de A (câmera A, 10,6-14,0 s):
    - take da câmera B com B falando (6,2 s + atraso): outra voz no take -> apoio vale;
    - take da câmera A com A falando outra frase (2,0-5,0 s): a voz de quem fala no take -> reprova."""
    import sintetico_dialogo as S

    from motor.etapas import falante
    from motor.etapas.qa import cobertura_sintonia as CS
    monkeypatch.setattr(falante, "Assinador", _SemAssinatura)                      # sem modelo: a altura da voz decide
    voz = {"id": "VA", "fonte": "camA", "s0": 10.6, "s1": 14.0, "t0": 0.0, "t1": 3.4, "vel": 1.0}
    edl = {"versao": "1", "projeto": "p", "formato": {"w": 270, "h": 480, "fps": 30}, "duracao": 3.4, "fontes": material["fontes"],
           "voz": [voz], "planos": [], "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [],
           "master": {"lufs": -14, "tp": -1.0}, "origem": {"vozes": "varias"}}
    c = _conf_dialogo(tmp_path, material, edl)
    outra = {"id": "PB", "fonte": "camB", "s0": 6.3 + S.ATRASO_B, "t0": 0.0, "t1": 3.2, "vel": 1.0}
    ft = CS.fala_na_tela(c, outra, [(voz, 0.0, 3.2)])
    assert ft is not None and ft["fala"] is False and "outra voz" in ft["motivo"], ft
    mesma = {"id": "PA", "fonte": "camA", "s0": 2.0, "t0": 0.0, "t1": 3.2, "vel": 1.0}
    ft = CS.fala_na_tela(c, mesma, [(voz, 0.0, 3.2)])
    assert ft is not None and ft["fala"] is True and "fala no take" in ft["motivo"], ft
    calado = {"id": "PM", "fonte": "camA", "s0": 40.0, "t0": 0.0, "t1": 2.0, "vel": 1.0}                 # trecho sem diálogo
    ft = CS.fala_na_tela(c, calado, [(voz, 0.0, 2.0)])
    assert ft is not None and ft["fala"] is False


# ================================================================== e) regras do dono: constante por checagem, conserto
@pytest.mark.parametrize("mod", ["estab_borda", "voz_natural", "legenda_contraste", "legenda_sobre_rosto", "cor_medida"])
def test_e_regras_do_dono_avisam_com_constante_para_ligar(mod):
    import importlib
    m = importlib.import_module(f"motor.etapas.qa.{mod}")
    assert m.BLOQUEIO_LIGADO is False and m.BLOQUEIA is m.BLOQUEIO_LIGADO


def _edl_leg(modelo="legenda_cinetica", **kw):
    voz = [{"id": "V1", "fonte": "A", "s0": 0.0, "s1": 6.0, "t0": 0.0, "t1": 6.0, "vel": 1.0}]
    planos = [{"id": "P1", "fonte": "A", "s0": 0.0, "t0": 0.0, "t1": 3.0, "vel": 1.0},
              {"id": "P2", "fonte": "A", "s0": 3.0, "t0": 3.0, "t1": 6.0, "vel": 1.0}]
    return _edl(duracao=6.0, voz=voz, planos=planos, legendas={"modelo": modelo, "y": 0.62, "palavras": [[0.1, 0.4, "oi", 0]]}, **kw)


def _qa_com_avisos(*avisos):
    trava = {"id": "true_peak", "ok": False, "bloqueia": True, "detalhe": "+0,3 dBTP"}           # algo reprovou: o conserto roda
    return {"checagens": [trava, *avisos]}


def test_e_legenda_sai_de_cima_do_rosto_so_no_plano_do_cruzamento():
    from motor.etapas import conserto_local as K
    edl = _edl_leg()
    rosto = {"id": "legenda_sobre_rosto", "ok": False, "bloqueia": False,
             "valor": [{"t": 4.0, "cobertura": 0.14, "rosto": [0.30, 0.50]}, {"t": 4.5, "cobertura": 0.1, "rosto": [0.31, 0.50]}]}
    novo, feitos, restantes = K.consertar(edl, _qa_com_avisos(rosto))
    # 15/12 (revisão): y é o centro do bloco; o topo do bloco (y - 0,12) fica abaixo do queixo (0,50) com folga de 0,02
    assert novo["legendas"]["y_trechos"] == [[3.0, 6.0, 0.64]] and novo["legendas"]["y"] == 0.62
    assert any("sai de cima do rosto no plano P2" in f for f in feitos) and restantes == []
    assert novo["planos"] == edl["planos"] and novo["legendas"]["palavras"] == edl["legendas"]["palavras"]
    alto = {**rosto, "valor": [{"t": 1.0, "cobertura": 0.2, "rosto": [0.45, 0.62]}]}                  # sem lugar embaixo: sobe
    novo, _, _ = K.consertar(_edl_leg(), _qa_com_avisos(alto))
    assert novo["legendas"]["y_trechos"] == [[0.0, 3.0, 0.31]]               # base do bloco (0,31 + 0,12) acima da testa
    novo, feitos, _ = K.consertar(_edl_leg("legenda"), _qa_com_avisos(rosto))                       # legenda simples: não tem altura por trecho
    assert "y_trechos" not in novo["legendas"] and "legenda_sobre_rosto" in K.DIAGNOSTICO


def test_e_contraste_troca_a_cor_da_chave_e_pede_contorno(monkeypatch):
    """Super Kal v6: a palavra-chave vermelha (229,35,27) sobre fundo claro (camisa bege) mede 1,2 a 1,9:1."""
    from motor.etapas import conserto_local as K
    baixas = [{"t": 12.3, "razao": 1.23, "letra": [229, 35, 27], "fundo": [161, 124, 115]},
              {"t": 18.9, "razao": 1.74, "letra": [229, 35, 27], "fundo": [180, 154, 149]},
              {"t": 15.8, "razao": 2.65, "letra": [255, 255, 255], "fundo": [159, 160, 148]}]
    aviso = {"id": "legenda_contraste", "ok": False, "bloqueia": False, "valor": {"baixas": baixas}}
    novo, feitos, _ = K.consertar(_edl_leg(), _qa_com_avisos(aviso))
    assert novo["legendas"]["corChave"] == "ambar" and any("passa de vermelho para ambar" in f for f in feitos)
    assert "contorno" in K.DIAGNOSTICO["legenda_contraste"] and "contorno" not in novo["legendas"]      # o contrato ainda não tem
    monkeypatch.setattr(K, "_schema_legenda_aceita", lambda campo: campo == "contorno")
    novo, feitos, _ = K.consertar(_edl_leg(), _qa_com_avisos(aviso))
    assert novo["legendas"]["contorno"] is True and any("contorno escuro" in f for f in feitos)


# ================================================================== f) o conserto nunca reduz camadas criativas
def test_f_apoio_com_gente_nao_vira_plano_de_quem_fala():
    from motor.etapas import conserto_local as K
    voz = [{"id": "V1", "fonte": "A", "s0": 10.0, "s1": 14.0, "t0": 0.0, "t1": 4.0, "vel": 1.0}]
    planos = [{"id": "PA", "fonte": "A", "s0": 10.0, "t0": 0.0, "t1": 1.0, "vel": 1.0},
              {"id": "PB", "fonte": "B", "s0": 3.0, "t0": 1.0, "t1": 4.0, "vel": 1.0}]                 # apoio de outra câmera
    edl = _edl(duracao=4.0, voz=voz, planos=planos)
    qa = {"checagens": [{"id": "cobertura_sintonia", "ok": False, "bloqueia": True, "valor": {"reprovados": ["PB"]}}]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert novo["planos"] == edl["planos"] and feitos == [] and restantes == ["cobertura_sintonia"]
    assert "não troca o apoio" in K.DIAGNOSTICO["cobertura_sintonia"]


def test_f_take_da_propria_fala_deslocado_volta_para_a_sincronia_no_lugar():
    """Super Kal v1, P09: o take da própria fala 0,83 s atrás e a 1,0x contra a voz a 1,12x. O plano fica (mesmo id e fonte)."""
    from motor.etapas import conserto_local as K
    from motor.etapas.qa import cobertura_sintonia as CS
    v4 = {"id": "B4.0.0", "fonte": "C03", "s0": 12.35, "s1": 15.01, "t0": 17.3315, "t1": 19.7065, "vel": 1.12}
    p9 = {"id": "P09", "fonte": "C03", "s0": 12.45, "t0": 18.1627, "t1": 19.7065, "vel": 1.0}
    edl = _edl(duracao=20.0, voz=[v4], planos=[{"id": "P08", "fonte": "C03", "s0": 12.35, "t0": 17.3315, "t1": 18.1627, "vel": 1.12}, p9])
    qa = {"checagens": [{"id": "cobertura_sintonia", "ok": False, "bloqueia": True, "valor": {"reprovados": ["P09"]}}]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert [p["id"] for p in novo["planos"]] == ["P08", "P09"] and novo["planos"][1]["fonte"] == "C03"
    assert restantes == [] and "volta para a sincronia" in feitos[0] and not CS.coberturas(novo["planos"], novo["voz"])


def test_f_conversa_de_fundo_no_apoio_entra_mudo_pela_regra_fixa():
    """15/12 a conversa de fundo ia ao diretor (o som do lugar não era silenciado na 1a vez). 16/12 (onda 9): regra fixa do dono,
    "apoio com conversa entra mudo", já na 1a volta e sem decisão nova: o som direto do apoio sai (a imagem fica), nada sobra para o
    diretor, e outro plano com som direto que não foi achado fica como estava."""
    from motor.etapas import conserto_local as K
    edl = _edl(duracao=4.0, planos=[{"id": "P1", "fonte": "B", "s0": 3.0, "t0": 0.0, "t1": 2.0, "vel": 1.0, "som_direto_db": -20},
                                    {"id": "P2", "fonte": "B", "s0": 9.0, "t0": 2.0, "t1": 4.0, "vel": 1.0, "som_direto_db": -20}])
    qa = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True, "valor": {"achados": [{"id": "P1", "tipo": "som_direto"}]}}]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert novo["planos"][0]["som_direto_db"] is None and novo["planos"][1]["som_direto_db"] == -20
    assert restantes == [] and len(feitos) == 1 and "apoio P1 entra mudo" in feitos[0] and "regra do dono" in feitos[0]
    assert edl["planos"][0]["som_direto_db"] == -20                  # o EDL de entrada não muda


def test_f_o_edl_de_entrada_nao_muda():
    from motor.etapas import conserto_local as K
    edl = _edl_kal_preto()
    antes = copy.deepcopy(edl)
    K.consertar(edl, {"checagens": [{"id": "quadros_pretos", "ok": False, "bloqueia": True}]})
    assert edl == antes


# ================================================================== fechamento da onda (revisão de 15/12)
def test_rev_legenda_nunca_sobe_em_direcao_ao_rosto_e_o_bloco_sai_do_queixo():
    """Achado da revisão: y 0,62 com rosto de 0,30 a 0,50 ia para 0,60 (subia e o bloco de 2 linhas grandes ficava no queixo)."""
    from motor.etapas import conserto_local as K
    edl = _edl_leg()
    notas, _ = K.afastar_legenda_do_rosto(edl, [{"t": 4.0, "rosto": [0.30, 0.50]}])
    y = edl["legendas"]["y_trechos"][0][2]
    assert notas and y > 0.62 and y - K.MEIA_BLOCO["legenda_cinetica"] >= 0.50
    # rosto que não cabe embaixo: sobe, e a base do bloco fica acima da testa
    edl = _edl_leg()
    K.afastar_legenda_do_rosto(edl, [{"t": 4.0, "rosto": [0.45, 0.62]}])
    y = edl["legendas"]["y_trechos"][0][2]
    assert y < 0.62 and y + K.MEIA_BLOCO["legenda_cinetica"] <= 0.45
    # já fora do rosto pela conta do bloco: não mexe
    edl = _edl_leg()
    notas, motivo = K.afastar_legenda_do_rosto(edl, [{"t": 4.0, "rosto": [0.10, 0.30]}])
    assert notas == [] and "y_trechos" not in edl["legendas"] and motivo


def test_rev_aviso_sozinho_nao_vira_versao_quando_nada_que_barra_foi_consertado():
    """Achado da revisão: frase_repetida barrando (sem conserto local) + avisos de rosto e contraste davam feitos não vazios,
    e a versão nova saía com a mesma reprovação (uma volta e um número de versão gastos)."""
    from motor.etapas import conserto_local as K
    edl = _edl_leg()
    rosto = {"id": "legenda_sobre_rosto", "ok": False, "bloqueia": False, "valor": [{"t": 4.0, "rosto": [0.30, 0.50]}]}
    contraste = {"id": "legenda_contraste", "ok": False, "bloqueia": False,
                 "valor": {"baixas": [{"t": 1.0, "razao": 1.2, "letra": [229, 35, 27], "fundo": [90, 30, 30]}]}}
    qa = {"checagens": [{"id": "frase_repetida", "ok": False, "bloqueia": True}, rosto, contraste]}
    novo, feitos, restantes = K.consertar(edl, qa)
    assert feitos == [] and restantes == ["frase_repetida"] and novo["legendas"] == edl["legendas"]
    assert "avisos" in K.DIAGNOSTICO


def test_rev_take_que_atravessa_corte_na_voz_nao_troca_uma_sincronia_por_outra():
    """Achado da revisão: P1 (fonte a, s0 10, 0-6 s) sobre V1 (s0 10, 0-3 s, sincronizado) e V2 (s0 14, 3-6 s, fora). A 1a volta
    levava s0 para 11 e tirava V1 de sincronia; a 2a voltava para 10. Vai e volta até o teto de 8 consertos."""
    from motor.etapas import conserto_local as K
    voz = [{"id": "V1", "fonte": "a", "s0": 10.0, "s1": 13.0, "t0": 0.0, "t1": 3.0, "vel": 1.0},
           {"id": "V2", "fonte": "a", "s0": 14.0, "s1": 17.0, "t0": 3.0, "t1": 6.0, "vel": 1.0}]
    planos = [{"id": "P1", "fonte": "a", "s0": 10.0, "t0": 0.0, "t1": 6.0, "vel": 1.0}]
    edl = _edl(duracao=6.0, voz=voz, planos=planos)
    antes = copy.deepcopy(edl)
    notas, sem = K.ressincronizar_cobertura(edl, ["P1"])
    assert notas == [] and sem == ["P1"] and edl["planos"] == antes["planos"]
