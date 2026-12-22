"""22/12: o transcritor inventa fala em som sem ninguém. Voz só com duas provas, e nada é banido por uma medição só.

As escutas abaixo são as que o transcritor escreveu nos sons do banco (id da gravação ao lado) em 22/12, e `fala` é o que o
detector de fala (Silero) mediu em cada um; os casos sem id são montados."""
import json

import numpy as np
import pytest
import soundfile as sf

from motor import sons_reais as SR
from motor.sons_reais import voz as VZ


def _tr(*frases, conf=0.8):
    return {"segmentos": [{"s": i, "e": i + 1, "texto": f, "palavras": [[i, i + 0.1, w, conf] for w in f.split()]} for i, f in enumerate(frases)]}


def _julgar(primeira, fala, segunda=(), conf=0.8):
    chamou = []

    def de_novo():
        chamou.append(1)
        return VZ.palavras_criveis(_tr(*segunda, conf=conf), 0.4, fala)
    return VZ.julgar(*VZ.palavras_criveis(_tr(*primeira, conf=conf), 0.4, fala), fala, de_novo), bool(chamou)


# (gravação, 1ª escuta, fala em segundos, 2ª escuta)
INVENTADAS = [
    ("rua 704", ["O que é isso?", "É o que é isso?", "É o que é isso?", "É o que é isso?"], 0.0, ["O que é isso?"]),
    ("pingos 2895", ["e aí e aí e aí e aí e aí e aí e aí"], 0.0, ["A gente vai fazer um bicho de gelo."] * 5),
    ("cozinha 2681", ["e o que é o que é o que é o que é o que é o que é o que é"], 0.0, ["Pense em um pão de pão de pão de pão de pão de pão de"]),
    ("notas de dinheiro 5569", ["Fizemos um vídeo de um vídeo de um vídeo de um vídeo de um vídeo"], 0.0, []),
    ("campainha 6042", ["Legendas pela comunidade de Amara.org"], 0.0, ["O que é o que é o que é o que é o que é"]),
    ("sineta 531", ["Legendas e Legendas por Paulo Montenegro"], 0.0, ["Legendas e Legendas por Paulo Montenegro"]),
    ("batida na porta 4243", ["Toc, toc, toc, toc."], 0.0, ["Toc, toc, toc."]),
    ("passos 851", ["FALA " * 40], 0.0, []),
    ("passos 4118", ["PAPA " * 40], 0.0, []),
    ("cachorro 3371", ["Bup! " * 40], 0.0, ["O que é isso?"] * 4),
    ("cachorro 3799", ["Há! Há! Há! Há!"], 0.0, []),
    ("caneta 1950", ["FALA " * 40], 0.1, []),
    ("pássaros 6773", ["E aí E aí E aí E aí E aí E aí"], 0.0, ["Ainda não tem nada para ver com a gente."]),
    ("buzina 7455", ["eeeeeeeeeeeeeeeeeeeeeeeeeee"], 0.0, []),
    ("fecho", ["Obrigado por assistir!", "Inscreva-se no canal"], 0.0, ["Obrigado por assistir!"]),
]


@pytest.mark.parametrize("nome,a,fala,b", INVENTADAS, ids=[x[0] for x in INVENTADAS])
def test_fala_inventada_nao_acusa_o_som(nome, a, fala, b):
    r, _ = _julgar(a, fala, b)
    assert r["veredito"] == "limpo" and r["palavras"] < VZ.PALAVRAS, r


@pytest.mark.parametrize("a,fala,b,motivo", [
    (["Next train to Portsmouth will arrive on platform two"], 4.2, [], "s de fala"),                         # aviso de estação
    (["Bonus points!"], 0.74, [], "s de fala"),                                                              # curtinho, mas é gente
    (["olha aqui o riacho"], 0.0, ["olha aqui o riacho"], "duas escutas"),                                    # grito que o Silero perde
    (["o que é isso o que é isso"], 3.0, ["vem cá menino olha isso aqui"], "segunda escuta"),                 # laço por cima de fala
])
def test_voz_de_verdade_continua_barrada(a, fala, b, motivo):
    r, _ = _julgar(a, fala, b)
    assert r["veredito"] == "voz" and r["palavras"] >= VZ.PALAVRAS and motivo in r["motivo"], r


# revisão de 22/12: com o Silero ouvindo fala, repetir não é laço e parecer fantasma não é fantasma
@pytest.mark.parametrize("a,fala,b", [
    (["Cacau em pó, gente!"] * 2, 1.66, ["Cacau em pó, gente! Cacau em pó, gente!"]),                          # medido com fala real repetida
    (["Fala guerreiro!"] * 3, 1.76, ["Fala guerreiro!"] * 3),
    (["olha a oferta olha a oferta olha a oferta"], 3.0, ["olha a oferta olha a oferta olha a oferta"]),       # pregoeiro
    (["é dez reais é dez reais é dez reais"], 3.0, ["é dez reais é dez reais"]),
    (["assista o vídeo da nossa loja e aproveite o desconto"], 3.0, []),
    (["se inscreva no sorteio de natal da nossa loja"], 3.0, []),
    (["gente o que é isso olha o preço desse arroz"], 3.0, []),
])
def test_repetir_ou_parecer_fantasma_com_fala_no_som_e_voz(a, fala, b):
    r, _ = _julgar(a, fala, b)
    assert r["veredito"] == "voz" and r["palavras"] >= VZ.PALAVRAS and r["texto"], r


@pytest.mark.parametrize("a,fala,b", [
    (["Legendas pela comunidade de Amara.org"], 2.0, ["Legendas pela comunidade de Amara.org"]),                # ninguém diz isto
    (["isso, o que é isso, o que é isso, o que é isso, o que é isso"], 0.48, ["o que é isso, o que é isso"]),   # festa 900014
    (["Cacau em pó, gente!"] * 2, 0.0, ["quente quente quente"]),                                               # sem fala, laço é laço
])
def test_burburinho_com_fantasma_continua_limpo(a, fala, b):
    assert _julgar(a, fala, b)[0]["veredito"] == "limpo"


def test_caco_de_fantasma_cortado_pela_confianca_nao_e_palavra():
    """Festa 900014: o Silero ouve 0,48 s no burburinho e a confiança apaga pedaços de "o que é isso?"."""
    ps = [("O", 0.16), ("que", 0.23), ("é", 0.5), ("isso?", 0.9)]
    tr = {"segmentos": [{"s": 0, "e": 1, "texto": "O que é isso?", "palavras": [[0, 0.1, w, c] for w, c in ps]}] * 3}
    assert VZ.palavras_criveis(tr, 0.4, 0.48)[1] == []


def test_uma_prova_so_nao_condena_nem_absolve():
    r, ouviu = _julgar(["vem comer pastel quentinho"], 0.0, ["aquele carro azul parou"])
    assert ouviu and r["veredito"] == "duvida" and r["palavras"] >= VZ.PALAVRAS                                # fora deste filme, sem banir
    r, ouviu = _julgar(["vem comer pastel quentinho"], 0.0, [])
    assert ouviu and r["veredito"] == "limpo"                                                                  # a frase não voltou
    r, ouviu = _julgar([], 6.0, [])
    assert ouviu and r["veredito"] == "limpo" and r["fala_s"] == 6.0                                           # burburinho sem palavra
    assert _julgar(["vento"], 0.0)[1] is False                                                                 # som quieto: uma escuta basta
    assert _julgar(["vem comer pastel quentinho"], None, ["vem comer pastel quentinho"])[0]["veredito"] == "voz"      # sem o Silero, a 2ª escuta prova


def test_laco_sai_e_a_frase_normal_fica():
    assert VZ.sem_laco("a b c d a b c d".split()) == [] and VZ.sem_laco("fala fala fala".split()) == []
    assert VZ.sem_laco("ainda fizemos um video de um video de um video".split()) == ["ainda", "fizemos"]
    for f in ("bom dia bom dia pessoal hoje tem picanha", "tem pao tem leite tem cafe", "muito muito bom"):
        assert len(VZ.sem_laco(f.split())) >= 3, f


def test_silero_nao_ouve_fala_em_ruido_nem_em_tom():
    pytest.importorskip("faster_whisper")
    t = np.arange(48000 * 3) / 48000
    ruido = np.random.default_rng(3).normal(0, 0.1, len(t)).astype(np.float32)
    for x in (ruido, (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)):
        s = VZ.fala_s(x, 48000)
        assert s is not None and s < VZ.FALA_MIN_S


class _Roteiro:
    """Transcritor que devolve as escutas combinadas, na ordem."""
    def __init__(self, *escutas):
        self.escutas, self.n = list(escutas), 0

    def transcrever(self, wav, **k):
        self.n += 1
        return self.escutas[min(self.n, len(self.escutas)) - 1]


def test_ouvir_voz_le_o_arquivo_e_diz_o_que_foi(tmp_path):
    p = tmp_path / "som.wav"
    sf.write(str(p), np.random.default_rng(1).normal(0, 0.05, 48000 * 2), 48000)
    t = _Roteiro(_tr("O que é isso?", "O que é isso?", "O que é isso?"))
    r = SR.ouvir_voz(p, t, tmp_path / "t")
    assert r["verificado"] and r["veredito"] == "limpo" and r["regra"] == VZ.REGRA and t.n == 1 and not list((tmp_path / "t").iterdir())
    t = _Roteiro(_tr("olha aqui o riacho"), _tr("olha aqui o riacho"))
    r = SR.ouvir_voz(p, t, tmp_path / "t")
    assert r["veredito"] == "voz" and r["palavras"] >= 3 and t.n == 2


# ---------------------------------------------------------------- nada é banido para sempre por uma medição só
def test_quarentena_vence_e_so_a_segunda_confirmacao_e_para_sempre(tmp_path, monkeypatch):
    agora = [1_000_000.0]
    monkeypatch.setattr(SR.time, "time", lambda: agora[0])
    SR.marcar_com_voz(tmp_path, [101], {101: "olha aqui"})
    SR.marcar_com_voz(tmp_path, [101])                                 # a preparação e o QA do mesmo filme contam como uma
    assert SR.ler_com_voz(tmp_path) == {101}
    agora[0] += SR.QUARENTENA_S + 1
    assert SR.ler_com_voz(tmp_path) == set()                           # voltou a poder ser ouvido
    SR.marcar_com_voz(tmp_path, [101])
    agora[0] += 400 * SR.QUARENTENA_S
    assert SR.ler_com_voz(tmp_path) == {101}                           # duas vezes, em escutas diferentes: para sempre


def test_duvida_e_som_que_nao_deu_para_ouvir_nunca_viram_banimento(tmp_path, monkeypatch):
    agora = SR.time.time()
    for semana in range(4):
        monkeypatch.setattr(SR.time, "time", lambda s=semana: agora + s * 8 * 86400)
        assert SR.ler_com_voz(tmp_path) == set()                       # a semana venceu e nada ficou preso
        SR.marcar_com_voz(tmp_path, [9], confirmada=False)
        assert SR.ler_com_voz(tmp_path) == {9}


def test_lista_antiga_de_uma_escuta_so_perde_o_efeito(tmp_path):
    (tmp_path / "com_voz.json").write_text(json.dumps({"ids": [101, 6042]}))
    assert SR.ler_com_voz(tmp_path) == set()
    SR.marcar_com_voz(tmp_path, [7])
    d = json.loads((tmp_path / "com_voz.json").read_text())
    assert d["ids"] == [7] and SR.ler_com_voz(tmp_path) == {7}


def test_uma_palavra_so_gritada_e_voz():
    """Revisão de 22/12: «promoção» quatro vezes, com fala medida, saía «limpo» porque a concordância pedia duas palavras diferentes."""
    for frase in ("promoção " * 4, "oferta " * 3, "é um real " * 3):
        assert _julgar([frase], 4.0, [frase])[0]["veredito"] == "voz", frase
        assert _julgar([frase], 0.0, [frase])[0]["veredito"] != "voz", frase             # sem fala no som, é invenção do transcritor
    assert not VZ.concorda(["promocao"] * 4, ["promocao"])
