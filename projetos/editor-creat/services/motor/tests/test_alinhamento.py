"""Bloco 1 (03/12): alinhamento forçado palavra por palavra (wav2vec2 pt em ONNX, como o WhisperX) e termos fixos da casa.

Sem modelo (a suíte normal): Viterbi CTC com emissões sintéticas, alinhamento com emissões falsas, correção de termos com
várias palavras (com os tempos), a lista versionada, o passo sem modelo (transcrição igual, relatório "indisponível").

Com o modelo (`EDITOR_TESTE_ALINHADOR=<pasta com modelo.onnx e vocab.json>`; o boot baixa para <dados>/modelos/alinhador):
- `real`: o passo de ponta a ponta pelo processo filho, com áudio sintético (espeak-ng) e palavras com tempo errado de propósito;
- `lento`: a MEDIDA do ganho de borda: fala sintética com silêncios conhecidos, transcrita pelo faster-whisper `small` (o da
  análise), erro médio de início e fim do Whisper contra o do alinhado. `EDITOR_TESTE_ALINHADOR_FP32=<model.onnx fp32>` compara
  a variante q4 com a fp32 no mesmo material. Pula se faltar espeak-ng, o Whisper small no cache ou o modelo.
"""
from __future__ import annotations

import difflib
import io
import json
import os
import pathlib
import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf

from motor.etapas import alinhar as AL
from motor.etapas import escuta as ESC
from motor.etapas import termos as TM

SR = 16000


# ------------------------------------------------------------------ Viterbi
def _emissoes(seq: list[int], V: int = 8, forte: float = -0.05, fraco: float = -6.0) -> np.ndarray:
    lp = np.full((len(seq), V), fraco)
    for t, k in enumerate(seq):
        lp[t, k] = forte
    return lp


def test_viterbi_acha_os_quadros_de_cada_letra():
    # branco=0; tokens 3,4,4,5 (o 4 repetido exige branco no meio)
    seq = [0, 0, 3, 3, 0, 4, 0, 4, 4, 0, 0, 5, 0]
    r = AL.viterbi(_emissoes(seq), [3, 4, 4, 5], 0)
    assert r == [(2, 4), (5, 6), (7, 9), (11, 12)]


def test_viterbi_nao_cabe_devolve_none():
    assert AL.viterbi(_emissoes([0, 3, 0]), [3, 4, 4, 5], 0) is None      # 4 letras + 1 repetição em 3 quadros
    assert AL.viterbi(_emissoes([0, 3]), [], 0) == []


class _Falso(AL.Alinhador):
    """Alinhador com emissões montadas à mão: cada letra das palavras em `fala` ocupa 2 quadros a partir do início dado."""

    def __init__(self, fala: list[tuple[float, str]], vocab: dict):
        self.vocab, self.branco, self.sep = vocab, vocab["<pad>"], vocab["|"]
        self.fala = fala

    def emissoes(self, audio):
        T = len(audio) // 320
        seq = [self.branco] * T
        for t0, w in self.fala:
            q = int(round((t0 - self._ini) / 0.02))
            for c in AL._letras(w, self.vocab):
                for _ in range(2):
                    if 0 <= q < T:
                        seq[q] = c
                    q += 1
            if 0 <= q < T:
                seq[q] = self.sep
        return _emissoes(seq, V=len(self.vocab))

    def alinhar_palavras(self, audio16, palavras, ini, fim):
        self._ini = ini
        return super().alinhar_palavras(audio16, palavras, ini, fim)


def _vocab() -> dict:
    letras = "abcdefghijklmnopqrstuvwxyzáãçéêíóõú"
    return {"<pad>": 0, "<s>": 1, "</s>": 2, "<unk>": 3, "|": 4, **{c: 5 + i for i, c in enumerate(letras)}}


def test_alinhamento_corrige_borda_e_segura_palavra_sem_letra():
    # verdade: "oferta" em 1,20; "♪" (sem letra nenhuma, nem por extenso) entre as duas; "reais" em 2,00
    al = _Falso([(1.20, "oferta"), (2.00, "reais")], _vocab())
    audio = np.zeros(4 * SR, dtype=np.float32)
    whisper = [{"s": 0.9, "e": 2.6, "texto": "oferta ♪ reais", "palavras": [[0.90, 1.60, "oferta", 0.9], [1.6, 1.9, "♪", 0.8],
                                                                            [1.95, 2.60, "reais", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(al, audio, whisper, 4.0)
    p = segs[0]["palavras"]
    assert nums["alinhadas"] == 2 and nums["palavras"] == 3
    assert abs(p[0][0] - 1.20) <= 0.021 and abs(p[0][1] - (1.20 + 6 * 2 * 0.02)) <= 0.021     # oferta: 6 letras x 2 quadros
    assert abs(p[2][0] - 2.00) <= 0.021
    assert p[0][1] <= p[1][0] <= p[1][1] <= p[2][0]                    # "♪" ficou entre as vizinhas, sem sobrepor
    assert segs[0]["s"] == p[0][0] and segs[0]["e"] == p[2][1]
    assert [w[2] for w in p] == ["oferta", "♪", "reais"] and all(len(w) == 4 for w in p)


def test_alinhamento_longe_demais_fica_com_o_whisper():
    al = _Falso([(5.0, "casa")], _vocab())                                # o modelo "ouviu" a palavra 4 s depois do Whisper
    audio = np.zeros(7 * SR, dtype=np.float32)
    whisper = [{"s": 0.0, "e": 7.0, "texto": "casa", "palavras": [[0.5, 0.9, "casa", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(al, audio, whisper, 7.0)
    assert nums["alinhadas"] == 0 and segs[0]["palavras"] == [[0.5, 0.9, "casa", 0.9]]


def test_uma_borda_so_longe_demais_ja_fica_com_o_whisper():
    """Revisão 03/12: basta UMA borda a mais de 1,5 s (antes precisava das duas)."""
    al = _Falso([(1.0, "casa")], _vocab())                                # início bate; o Whisper esticou o fim 2 s
    audio = np.zeros(5 * SR, dtype=np.float32)
    whisper = [{"s": 0.0, "e": 5.0, "texto": "casa", "palavras": [[1.0, 3.4, "casa", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(al, audio, whisper, 5.0)
    assert nums["alinhadas"] == 0 and segs[0]["palavras"] == [[1.0, 3.4, "casa", 0.9]]


class _Fraco(_Falso):
    """As letras aparecem onde deviam, mas com log-prob baixa: o som não diz aquele texto (outra língua, música)."""

    def emissoes(self, audio):
        lp = super().emissoes(audio)
        return np.where(lp > -1.0, AL.NOTA_MIN - 1.0, lp)


def test_segmento_com_nota_baixa_e_recusado_inteiro_e_contado():
    whisper = [{"s": 0.9, "e": 2.6, "texto": "oferta reais", "palavras": [[0.90, 1.60, "oferta", 0.9], [1.95, 2.60, "reais", 0.9]]}]
    audio = np.zeros(4 * SR, dtype=np.float32)
    segs, nums = AL.alinhar_segmentos(_Fraco([(1.20, "oferta"), (2.00, "reais")], _vocab()), audio, whisper, 4.0)
    assert nums["alinhadas"] == 0 and nums["segmentos_recusados"] == 1 and nums["segmentos_alinhados"] == 0
    assert segs[0]["palavras"] == whisper[0]["palavras"] and segs[0]["s"] == 0.9
    # o mesmo texto com som "forte": alinha e não conta recusa
    segs, nums = AL.alinhar_segmentos(_Falso([(1.20, "oferta"), (2.00, "reais")], _vocab()), audio, whisper, 4.0)
    assert nums["alinhadas"] == 2 and nums["segmentos_recusados"] == 0


def test_hifen_e_apostrofo_do_vocabulario_real_entram_no_alinhamento():
    """Revisão 03/12, item 7: o vocabulário do wav2vec2 pt tem "-" e "'" (as emissões falsas acima não tinham). Palavra
    hifenizada e com apóstrofo alinham inteiras: o "-" e o "'" viram letras da palavra (não separador), e cada palavra fica com
    o seu trecho; a legenda continua com a grafia escrita."""
    base = _vocab()
    hifen, apos = len(base), len(base) + 1
    vocab = {**base, "-": hifen, "'": apos}
    assert AL._letras("guarda-chuva", vocab).count(hifen) == 1 and AL._letras("d'água", vocab).count(apos) == 1
    assert len(AL._letras("guarda-chuva", vocab)) == 12 and len(AL._letras("d'água", vocab)) == 6
    assert len(AL._letras("guarda-chuva", _vocab())) == 11                   # sem o "-" no vocabulário: some, não quebra
    fala = [(1.00, "guarda-chuva"), (1.60, "d'água"), (2.00, "novo")]
    whisper = [{"s": 0.9, "e": 2.4, "texto": "guarda-chuva d'água novo",
                "palavras": [[0.90, 1.55, "guarda-chuva", 0.9], [1.55, 1.95, "d'água", 0.8], [1.95, 2.40, "novo", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(_Falso(fala, vocab), np.zeros(3 * SR, dtype=np.float32), whisper, 3.0)
    p = segs[0]["palavras"]
    assert nums["alinhadas"] == 3 and nums["segmentos_recusados"] == 0
    assert [w[2] for w in p] == ["guarda-chuva", "d'água", "novo"]
    assert abs(p[0][0] - 1.00) <= 0.021 and abs(p[0][1] - (1.00 + 12 * 2 * 0.02)) <= 0.021    # 12 letras com o "-"
    assert abs(p[1][0] - 1.60) <= 0.021 and abs(p[1][1] - (1.60 + 6 * 2 * 0.02)) <= 0.021     # 6 letras com o "'"
    assert abs(p[2][0] - 2.00) <= 0.021
    assert p[0][1] <= p[1][0] <= p[1][1] <= p[2][0]


# ------------------------------------------------------------------ revisão 03/12: números por extenso e borda no vale
def test_por_extenso_dos_numeros_e_simbolos():
    from motor.etapas import por_extenso as PE
    casos = {"100%": "cem por cento", "1.250": "mil duzentos e cinquenta", "R$19,90": "dezenove reais e noventa",
             "R$1.250,00": "mil duzentos e cinquenta reais", "R$0,50": "cinquenta centavos", "R$1": "um real",
             "1.200": "mil e duzentos", "1.050": "mil e cinquenta", "101": "cento e um", "2.000.000": "dois milhões",
             "2,5%": "dois vírgula cinco por cento", "10h": "dez horas", "1h": "uma hora", "10h30": "dez e trinta",
             "2x": "duas vezes", "500ml": "quinhentos mililitros", "1º": "primeiro", "2ª": "segunda", "5G": "cinco G",
             "covid-19": "covid dezenove", "100%,": "cem por cento", "%": "por cento", "&": "e",
             "chocolate": "chocolate", "guarda-chuva": "guarda-chuva", "Kal,": "Kal,"}
    for escrito, falado in casos.items():
        assert PE.soletrar(escrito) == falado, (escrito, PE.soletrar(escrito))
    assert PE.inteiro(1999) == "mil novecentos e noventa e nove" and PE.inteiro(200, feminino=True) == "duzentas"
    # revisão 2: 16 dígitos (cartão, ID) dava IndexError e o segmento inteiro voltava ao tempo do Whisper sem aviso
    assert PE.soletrar("1234567890123456") == "um dois três quatro cinco seis sete oito nove zero um dois três quatro cinco seis"
    assert PE.inteiro(999_999_999_999).startswith("novecentos e noventa e nove bilhões")
    falados, junto = PE.soletrar_frase(["custa", "R$", "19,90", "hoje"])
    assert falados == ["custa", "", "dezenove reais e noventa", "hoje"] and junto == [False, True, False, False]


def test_numero_alinha_pelo_que_se_fala_e_o_tempo_volta_para_a_palavra_escrita():
    """Medido em 388 cortes reais: "é 100% chocolate" sem letra no "100%" jogava o "é" para dentro do "cento"."""
    fala = [(1.00, "é"), (1.20, "cem"), (1.34, "por"), (1.48, "cento"), (1.80, "chocolate")]
    whisper = [{"s": 0.9, "e": 2.4, "texto": "é 100% chocolate", "palavras": [[0.90, 1.10, "é", 0.9], [1.10, 1.70, "100%", 0.7],
                                                                             [1.70, 2.40, "chocolate", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(_Falso(fala, _vocab()), np.zeros(3 * SR, dtype=np.float32), whisper, 3.0)
    p = segs[0]["palavras"]
    assert nums["alinhadas"] == 3 and [w[2] for w in p] == ["é", "100%", "chocolate"]          # a legenda continua "100%"
    assert abs(p[0][0] - 1.00) <= 0.021 and p[0][1] <= 1.07                                    # o "é" no lugar dele
    assert abs(p[1][0] - 1.20) <= 0.021 and abs(p[1][1] - (1.48 + 5 * 2 * 0.02)) <= 0.021     # de "cem" ao fim de "cento"
    assert abs(p[2][0] - 1.80) <= 0.021


def test_reais_sozinho_fica_com_o_tempo_do_numero():
    fala = [(1.00, "custa"), (1.30, "dezenove"), (1.68, "reais"), (1.82, "e"), (1.88, "noventa")]
    whisper = [{"s": 0.9, "e": 2.4, "texto": "custa R$ 19,90", "palavras": [[0.9, 1.2, "custa", 0.9], [1.2, 1.3, "R$", 0.6],
                                                                          [1.3, 2.4, "19,90", 0.7]]}]
    segs, nums = AL.alinhar_segmentos(_Falso(fala, _vocab()), np.zeros(3 * SR, dtype=np.float32), whisper, 3.0)
    p = segs[0]["palavras"]
    assert nums["alinhadas"] == 2 and [w[2] for w in p] == ["custa", "R$", "19,90"]
    assert abs(p[2][0] - 1.30) <= 0.021 and abs(p[2][1] - (1.88 + 7 * 2 * 0.02)) <= 0.021
    assert p[1][:2] == p[2][:2]                                         # "R$" aparece junto com o número, não antes dele


def _som(trechos: list[tuple[float, float]], dur: float, vales: tuple[float, ...] = (), semente: int = 7) -> np.ndarray:
    """Ruído (fala de mentira) nos trechos, chão de -80 dB fora deles; cada `vale` é um mergulho de 30 dB em V (±40 ms)."""
    rng = np.random.default_rng(semente)
    t = np.arange(int(dur * SR)) / SR
    amp = np.full(len(t), 1e-4)
    for a, b in trechos:
        amp[(t >= a) & (t < b)] = 0.3
    for v in vales:
        perto = np.abs(t - v) < 0.04
        amp[perto] = np.minimum(amp[perto], 0.3 * np.maximum(0.03, np.abs(t[perto] - v) / 0.04))
    return (rng.standard_normal(len(t)) * amp).astype(np.float32)


def _db(audio, t, janela=0.010):
    a, b = int((t - janela / 2) * SR), int((t + janela / 2) * SR)
    return 10 * np.log10(float(np.mean(audio[a:b].astype(np.float64) ** 2)) + 1e-12)


def test_fronteira_entre_palavras_seguidas_e_o_vale_de_energia_e_nao_o_fim_do_pico():
    # "casa" soa de 1,00 a 1,50 e "bonita" de 1,50 a 1,95, sem pausa (vale em 1,50). Os picos do CTC ficam no começo do som
    # de cada letra: "casa" 1,00-1,16 e "bonita" 1,50-1,74. Antes: "casa" acabava em 1,16 e comia a vogal final.
    audio = _som([(1.00, 1.50), (1.50, 1.95)], 3.0, vales=(1.50,))
    whisper = [{"s": 0.95, "e": 2.1, "texto": "casa bonita", "palavras": [[0.95, 1.6, "casa", 0.9], [1.45, 2.1, "bonita", 0.9]]}]
    segs, nums = AL.alinhar_segmentos(_Falso([(1.00, "casa"), (1.50, "bonita")], _vocab()), audio, whisper, 3.0)
    p = segs[0]["palavras"]
    assert nums["alinhadas"] == 2
    assert abs(p[0][1] - 1.50) <= 0.010 and abs(p[1][0] - 1.50) <= 0.010, p            # a fronteira no vale
    assert abs(p[0][0] - 1.00) <= 0.010                                                # começo onde o som sobe
    assert abs(p[1][1] - 1.95) <= 0.015, p                                             # fim onde o som cai, não em 1,74
    pico = max(_db(audio, x) for x in np.arange(1.01, 1.49, 0.01))
    assert _db(audio, p[0][1]) <= pico - 9.9                                            # o corte no fundo do vale


def test_pausa_entre_palavras_continua_pausa_com_cada_borda_no_som():
    audio = _som([(1.00, 1.40), (1.90, 2.35)], 3.0)
    whisper = [{"s": 0.95, "e": 2.5, "texto": "casa bonita", "palavras": [[0.95, 1.7, "casa", 0.9], [1.7, 2.5, "bonita", 0.9]]}]
    segs, _ = AL.alinhar_segmentos(_Falso([(1.00, "casa"), (1.92, "bonita")], _vocab()), audio, whisper, 3.0)
    p = segs[0]["palavras"]
    assert abs(p[0][1] - 1.40) <= 0.010 and 1.88 <= p[1][0] <= 1.92, p                 # a vogal inteira e o ataque
    assert p[1][0] - p[0][1] >= 0.45                                                   # a pausa fica (o aperto usa)


def test_fronteira_por_energia_nao_encurta_e_sem_faixa_fica_o_ctc():
    picos = {0: [1.00, 1.16], 1: [1.50, 1.74]}
    assert AL.bordas_por_energia(np.zeros(3 * SR, dtype=np.float32), 0.7, 2.4, picos, 2) == picos      # silêncio digital
    audio = _som([(1.00, 1.10), (1.50, 1.60)], 3.0)                    # som que acaba ANTES do fim do pico do CTC
    b = AL.bordas_por_energia(audio, 0.7, 2.4, picos, 2)
    assert b[0][1] >= 1.16 and b[1][0] <= 1.50 and b[1][1] >= 1.74


def test_achado_diz_quantos_trechos_foram_recusados():
    rel = {"estado": "pronto", "alinhadas": 10, "palavras": 14, "modelo": AL.MODELO_ID, "recusados": 2, "trocas": 0}
    assert "2 trechos recusados" in ESC.achado_alinha(rel)
    assert "recusad" not in ESC.achado_alinha({**rel, "recusados": 0})


# ------------------------------------------------------------------ termos da casa
PEDIDOS = ["creat.MTT", "Creat Nuvem", "Cimerian", "Super Kal", "Grupo Super Kal", "Kal Temperos", "CT MTT", "Elite Drako Gym",
           "Brabus Lounge", "Xande", "Ruan", "Marcos"]


def test_lista_da_casa_tem_os_12_termos_e_vai_para_o_prompt():
    graf = [t["grafia"] for t in TM.carregar()]
    assert set(PEDIDOS) <= set(graf), set(PEDIDOS) - set(graf)
    assert set(PEDIDOS) <= set(TM.prompt())
    dicas = ESC.dicas_do_pedido({"texto": "Reel do Guerreiro"})
    assert dicas[0] == "Guerreiro"                                       # pedido primeiro
    for t in ("Elite Drako Gym", "Brabus Lounge", "Kal Temperos", "Cimerian"):
        assert t in dicas, dicas
    assert len(", ".join(dicas)) + 1 <= ESC.MAX_PROMPT


def test_vocabulario_aprendido_nao_perde_o_teto_para_os_termos_fixos():
    """Revisão 03/12: com muitas dicas de projeto, o que o dono corrigiu entra antes dos termos fixos da casa; o teto corta o
    fim da lista fixa."""
    projeto = [f"Produto Numero {k:02d}" for k in range(13)]           # 13 x 19 caracteres: sobra pouco do teto de 400
    vocab = [{"para": "Açaí do Zé"}, {"para": "Vila Matuto"}]
    dicas = ESC.dicas_do_pedido({"texto": "Reel"}, projeto, vocab)
    assert len(", ".join(dicas)) + 1 <= ESC.MAX_PROMPT
    assert {"Açaí do Zé", "Vila Matuto"} <= set(dicas), dicas
    assert not {"Elite Drako Gym", "Brabus Lounge"} <= set(dicas), "o teto devia ter cortado parte dos termos fixos"
    poucas = ESC.dicas_do_pedido({"texto": "Reel"}, ["Sisal"], vocab)
    assert poucas.index("Vila Matuto") < poucas.index("Elite Drako Gym")


def test_termo_de_varias_palavras_troca_uma_a_uma_e_guarda_os_tempos():
    pal = [[1.0, 1.2, "no", 0.9], [1.25, 1.6, "super", 0.8], [1.62, 1.9, "cal,", 0.3], [2.0, 2.3, "hoje", 0.9]]
    out, n = TM.corrigir_palavras(pal)
    assert n == 1
    assert out == [[1.0, 1.2, "no", 0.9], [1.25, 1.6, "Super", 0.8], [1.62, 1.9, "Kal,", 0.3], [2.0, 2.3, "hoje", 0.9]]
    assert TM.corrigir_palavras(out) == (out, 0)                         # idempotente


def test_termo_com_numero_diferente_de_palavras_junta_ou_divide_o_tempo():
    out, n = TM.corrigir_palavras([[0.5, 0.8, "a", 0.9], [1.0, 1.3, "Creat", 0.9], [1.3, 1.9, "emitetê.", 0.4]])
    assert n == 1 and out[1] == [1.0, 1.9, "creat.MTT.", 0.4] and len(out) == 2      # duas viram uma: do início ao fim
    out, n = TM.corrigir_palavras([[2.0, 2.8, "supercal", 0.6]])
    assert n == 1 and [w[2] for w in out] == ["Super", "Kal"]
    assert out[0][0] == 2.0 and out[1][1] == 2.8 and out[0][1] == out[1][0]          # dividido pelas letras (5 e 3)
    assert abs(out[0][1] - (2.0 + 0.8 * 5 / 8)) < 1e-3


def test_variante_mais_longa_primeiro_e_palavra_comum_sozinha_fica():
    out, _ = TM.corrigir_palavras([[0, 0.3, "Grupo", 0.9], [0.3, 0.6, "super", 0.9], [0.6, 0.9, "cal", 0.9]])
    assert [w[2] for w in out] == ["Grupo", "Super", "Kal"]
    out, n = TM.corrigir_palavras([[0, 0.3, "a", 0.9], [0.3, 0.6, "cal", 0.9], [0.6, 0.9, "virgem", 0.9]])
    assert n == 0 and [w[2] for w in out] == ["a", "cal", "virgem"]
    out, n = TM.corrigir_palavras([[0, 0.3, "o", 0.9], [0.3, 0.6, "Juan", 0.4], [0.6, 0.9, "chegou", 0.9]])
    assert n == 1 and out[1][2] == "Ruan"                                 # regra do dono: ele fala "Juan", escreve RUAN
    out, n = TM.corrigir_palavras([[0, 0.3, "Elite", 0.9], [0.3, 0.6, "Draco", 0.5], [0.6, 0.9, "Gym", 0.9]])
    assert n == 1 and [w[2] for w in out] == ["Elite", "Drako", "Gym"]


def _txt(frase: str, conf: float = 0.95) -> list[list]:
    return [[k * 0.3, k * 0.3 + 0.25, w, conf] for k, w in enumerate(frase.split())]


def test_termo_da_casa_nao_reescreve_nome_ou_palavra_legitima_pela_vizinha():
    """Revisão 03/12, item 9: "juan", "sumeria" e "cimeria" eram trocados em qualquer lugar. Agora a palavra vizinha da lista
    de exceções do termo desmente a troca, e só palavra inteira casa."""
    legitimos = ["o Juan Carlos chegou", "festa de San Juan hoje", "Don Juan", "a Suméria antiga", "a civilização suméria",
                 "Sumeria antiga", "a cultura sumeria", "a antiga Ciméria", "Juanito chegou", "a Sumerianita"]
    for frase in legitimos:
        out, n = TM.corrigir_palavras(_txt(frase))
        assert n == 0 and [w[2] for w in out] == frase.split(), (frase, out)
    da_casa = {"o Juan chegou": "o Ruan chegou", "fala Juan!": "fala Ruan!", "Juan, Xande e Marcos": "Ruan, Xande e Marcos",
               "a sumeria chegou": "a Cimerian chegou", "equipamento Cimeria novo": "equipamento Cimerian novo",
               "na Sumerian": "na Cimerian", "o JUAN gravou": "o Ruan gravou"}
    for frase, certo in da_casa.items():
        out, n = TM.corrigir_palavras(_txt(frase))
        assert n == 1 and " ".join(w[2] for w in out) == certo, (frase, out)
    # pontuação não engana a vizinha: "Juan, Carlos" ainda é "Juan Carlos" (a vírgula não separa nome de sobrenome na fala)
    assert TM.corrigir_palavras(_txt("Juan, Carlos"))[1] == 0
    # o contexto entra na versão da lista: mudou a exceção, a transcrição é corrigida de novo
    termos = TM.carregar()
    sem_ctx = [{**t, "contexto": {}} for t in termos]
    assert TM.corrigir_palavras(_txt("o Juan Carlos chegou"), sem_ctx)[1] == 1     # sem a exceção, trocaria (o defeito)
    assert any(t.get("contexto") for t in termos)


def test_segmento_refaz_o_texto_so_quando_troca():
    segs = [{"s": 0, "e": 1, "texto": "Na Brabos Lounge!", "palavras": [[0, .3, "Na", .9], [.3, .6, "Brabos", .5], [.6, 1, "Lounge!", .9]]},
            {"s": 2, "e": 3, "texto": "Tudo certo.", "palavras": [[2, 2.5, "Tudo", .9], [2.5, 3, "certo.", .9]]}]
    out, n = TM.corrigir_segmentos(segs)
    assert n == 1 and out[0]["texto"] == "Na Brabus Lounge!" and out[1] == segs[1]


def test_resolvedor_e_semear_usam_a_lista():
    from motor.etapas import resolvedor as R
    assert R.ortografia_da_casa("Ruam,") == "Ruan," and R.ortografia_da_casa("Sumerian") == "Cimerian"
    # revisão 03/12: "juan" depende da vizinha ("Juan Carlos"): a troca é só na transcrição (termos), não na legenda solta
    assert "juan" not in TM.ortografia() and R.ortografia_da_casa("Juan") == "Juan"
    assert {"creat mtt", "drako", "brabus", "lounge", "temperos"} <= R.NOMES_DA_CASA
    from motor.memoria import semear
    assert "termos" in semear.DO_CODIGO


def test_semear_copia_os_termos(tmp_path):
    from motor import config
    from motor.memoria import loja, semear
    semear.semear(config.MEMORIA, tmp_path / "vol")
    assert (tmp_path / "vol" / "termos" / "casa.json").is_file()
    assert {t["grafia"] for t in loja.Loja(tmp_path / "vol").termos()} >= set(PEDIDOS)


# ------------------------------------------------------------------ o passo, sem modelo
def _projeto(dados, audio: np.ndarray | None, segmentos: list[dict]):
    from b_sintetico import analise
    from motor import config
    from motor.provedores import armazenamento_de
    from motor.etapas import armazem_b
    cfg = config.carregar()
    prov = armazenamento_de(cfg)
    arm = armazem_b.Armazem(dados=cfg.dados, provedor=prov)
    an = analise("a001", "20261203_100000.mov", projeto="p", dur=round(len(audio) / SR, 2) if audio is not None else 30.0)
    an["transcricao"]["segmentos"] = segmentos
    if audio is not None:
        buf = io.BytesIO()
        sf.write(buf, audio, SR, format="WAV")
        prov.gravar("derivados/p/a001/audio.wav", io.BytesIO(buf.getvalue()))
        an["derivados"]["audio_wav"] = "derivados/p/a001/audio.wav"
    arm.gravar_json("derivados/p/a001/analise.json", an)
    return cfg, arm, arm.ler_json("derivados/p/a001/analise.json")


def test_sem_modelo_a_transcricao_fica_igual_e_o_relatorio_diz(dados, monkeypatch):
    monkeypatch.delenv("EDITOR_ALINHADOR", raising=False)
    segs = [{"s": 1.0, "e": 2.0, "texto": "hoje tem oferta", "falante": None, "conf": 0.9,
             "palavras": [[1.0, 1.3, "hoje", 0.9], [1.3, 1.5, "tem", 0.9], [1.5, 2.0, "oferta", 0.9]]}]
    cfg, arm, an = _projeto(dados, None, segs)
    antes = json.dumps(an, sort_keys=True)
    rel = ESC.alinhar(arm, "p", [an], cfg)
    assert rel["estado"] == "indisponivel" and rel["motivo"] == "indisponivel" and rel["alinhadas"] == 0
    assert "indisponível" in ESC.achado_alinha(rel)
    assert json.dumps(arm.ler_json("derivados/p/a001/analise.json"), sort_keys=True) == antes
    monkeypatch.setenv("EDITOR_ALINHAR", "0")
    assert ESC.alinhar(arm, "p", [an], cfg)["motivo"] == "desligado"


def test_sem_modelo_os_termos_da_casa_ainda_sao_corrigidos(dados):
    segs = [{"s": 1.0, "e": 2.0, "texto": "no super cal", "falante": None, "conf": 0.9,
             "palavras": [[1.0, 1.3, "no", 0.9], [1.3, 1.6, "super", 0.9], [1.6, 2.0, "cal", 0.4]]}]
    cfg, arm, an = _projeto(dados, None, segs)
    rel = ESC.alinhar(arm, "p", [an], cfg)
    tr = arm.ler_json("derivados/p/a001/analise.json")["transcricao"]
    assert rel["trocas"] == 1 and tr["segmentos"][0]["texto"] == "no Super Kal"
    assert tr["alinhamento"]["modelo"] is None and tr["alinhamento"]["trocas"] == 1
    assert [w[:2] for w in tr["segmentos"][0]["palavras"]] == [[1.0, 1.3], [1.3, 1.6], [1.6, 2.0]]
    assert "1 termo da casa corrigido" in ESC.achado_alinha(rel)
    assert ESC.alinhar(arm, "p", [arm.ler_json("derivados/p/a001/analise.json")], cfg)["ja"] == 1    # não refaz


def test_modelo_que_nao_carrega_cai_nos_tempos_do_whisper(dados, monkeypatch, tmp_path):
    pasta = tmp_path / "alinhador"
    pasta.mkdir()
    (pasta / "modelo.onnx").write_bytes(b"isto nao e um onnx")
    (pasta / "vocab.json").write_text("{}")
    monkeypatch.setenv("EDITOR_ALINHADOR", str(pasta))
    segs = [{"s": 0.2, "e": 0.8, "texto": "oi", "falante": None, "conf": 0.9, "palavras": [[0.2, 0.8, "oi", 0.9]]}]
    cfg, arm, an = _projeto(dados, np.zeros(SR, dtype=np.float32), segs)
    antes = arm.ler_json("derivados/p/a001/analise.json")["transcricao"]
    rel = ESC.alinhar(arm, "p", [an], cfg)
    assert rel["estado"] == "queda" and rel["motivo"] == "modelo" and "Whisper" in rel["frase"]
    assert arm.ler_json("derivados/p/a001/analise.json")["transcricao"] == antes


# ------------------------------------------------------------------ com o modelo de verdade
def _pasta_modelo() -> pathlib.Path:
    v = os.environ.get("EDITOR_TESTE_ALINHADOR", "").strip()
    if not v or not AL.presente(pathlib.Path(v)):
        pytest.skip("sem o modelo do alinhador (EDITOR_TESTE_ALINHADOR=<pasta com modelo.onnx e vocab.json>)")
    return pathlib.Path(v)


FRASES = ["o mercado abre cedo hoje com oferta de carne fresca e pão quente para toda a família",
          "a equipe do estúdio gravou o vídeo novo na loja do centro ontem à tarde",
          "quem chegar primeiro leva o desconto especial no caixa rápido"]


def _palavra(w: str, pasta: pathlib.Path) -> np.ndarray:
    from scipy.signal import resample_poly
    f = pasta / "w.wav"
    subprocess.run(["espeak-ng", "-v", "pt-br", "-s", "165", "-w", str(f), w], check=True, capture_output=True)
    x, sr = sf.read(f)
    x = x.mean(1) if x.ndim > 1 else x
    x = resample_poly(x, SR, sr) if sr != SR else x
    q = 80                                                            # 5 ms: borda real = primeiro e último quadro acima de -35 dB
    e = np.sqrt(np.array([np.mean(x[i * q:(i + 1) * q] ** 2) for i in range(len(x) // q)]) + 1e-12)
    on = np.nonzero(e > e.max() * 10 ** (-35 / 20))[0]
    return x[on[0] * q:(on[-1] + 1) * q]


def material_sintetico(pasta: pathlib.Path, seed: int = 0) -> tuple[np.ndarray, list[list]]:
    """Fala sintética com bordas conhecidas: cada palavra gerada sozinha, recortada no som, e colada com silêncios sorteados."""
    if not shutil.which("espeak-ng"):
        pytest.skip("sem espeak-ng")
    rng = np.random.default_rng(seed)
    partes, t, verdade = [np.zeros(int(0.5 * SR))], 0.5, []
    for fr in FRASES:
        for w in fr.split():
            y = _palavra(w, pasta)
            verdade.append([t, t + len(y) / SR, w])
            partes.append(y)
            t += len(y) / SR
            g = int(float(rng.choice([0.12, 0.18, 0.25, 0.35, 0.5])) * SR)
            partes.append(np.zeros(g))
            t += g / SR
        partes.append(np.zeros(int(0.8 * SR)))
        t += 0.8
    a = np.concatenate(partes)
    a = a / np.abs(a).max() * 0.5 + rng.normal(0, 10 ** (-55 / 20), len(a))
    return a.astype(np.float32), verdade


def erros_de_borda(pal: list[list], verdade: list[list]) -> dict:
    """Casa as palavras pelo texto (a transcrição pode errar algumas) e mede |início| e |fim| contra a verdade, em segundos."""
    a = [(TM.fichas(p[2]) or [""])[0] for p in pal]
    b = [TM.fichas(v[2])[0] for v in verdade]
    es, ee = [], []
    for bl in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks():
        for k in range(bl.size):
            es.append(abs(pal[bl.a + k][0] - verdade[bl.b + k][0]))
            ee.append(abs(pal[bl.a + k][1] - verdade[bl.b + k][1]))
    if not es:
        return {"n": 0}
    return {"n": len(es), "inicio_ms": round(1000 * float(np.mean(es)), 1), "fim_ms": round(1000 * float(np.mean(ee)), 1),
            "inicio_p90_ms": round(1000 * float(np.percentile(es, 90)), 1), "fim_p90_ms": round(1000 * float(np.percentile(ee, 90)), 1),
            "borda_ms": round(1000 * float(np.mean(es + ee)), 1)}


@pytest.mark.real
def test_passo_de_ponta_a_ponta_pelo_filho(dados, monkeypatch, tmp_path):
    pasta = _pasta_modelo()
    monkeypatch.setenv("EDITOR_ALINHADOR", str(pasta))
    audio, ver = material_sintetico(tmp_path)
    ver = ver[:16]                                                    # a primeira frase: o filho é o de verdade, rápido
    audio = audio[:int((ver[-1][1] + 0.6) * SR)]
    # "Whisper" de mentira com as bordas atrasadas 250 ms no início e adiantadas no fim (o erro típico medido abaixo)
    pal = [[round(s + 0.25, 2), round(e + 0.15, 2), w, 0.9] for s, e, w in ver]
    segs = [{"s": pal[0][0], "e": pal[-1][1], "texto": " ".join(w for _, _, w in ver), "falante": None, "conf": 0.9, "palavras": pal}]
    cfg, arm, an = _projeto(dados, audio, segs)
    cru = json.loads(json.dumps(an["transcricao"]))
    rel = ESC.alinhar(arm, "p", [an], cfg)
    assert rel["estado"] == "pronto" and rel["alinhadas"] >= 14, rel
    tr = arm.ler_json("derivados/p/a001/analise.json")["transcricao"]
    assert tr["alinhamento"]["modelo"] == AL.MODELO_ID and tr["alinhamento"]["alinhadas"] == rel["alinhadas"]
    antes, depois = erros_de_borda(pal, ver), erros_de_borda(tr["segmentos"][0]["palavras"], ver)
    print(f"\nponta a ponta: tempos errados {antes} -> alinhado {depois}")
    assert depois["inicio_ms"] < antes["inicio_ms"] / 2 and depois["borda_ms"] < antes["borda_ms"]
    assert arm.existe("derivados/p/a001/alinhamento.json")
    assert ESC.alinhar(arm, "p", [arm.ler_json("derivados/p/a001/analise.json")], cfg)["ja"] == 1
    # a escuta reaplicou a transcrição crua (mesma entrada): volta do cache, sem rodar o filho
    monkeypatch.setattr(ESC, "rodar_filho", lambda *a, **k: pytest.fail("não devia rodar o filho"))
    an2 = arm.ler_json("derivados/p/a001/analise.json")
    an2["transcricao"] = cru
    rel2 = ESC.alinhar(arm, "p", [an2], cfg)
    assert rel2["do_cache"] == 1 and rel2["alinhadas"] == rel["alinhadas"]


@pytest.mark.lento
def test_medida_do_ganho_de_borda_whisper_contra_alinhado(tmp_path):
    """A MEDIDA pedida no bloco 1: erro médio de borda (início e fim de palavra) do faster-whisper `small` com word_timestamps
    contra o do alinhamento forçado, na mesma fala com bordas conhecidas."""
    pasta = _pasta_modelo()
    try:
        from faster_whisper import WhisperModel
        m = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"sem o Whisper small no cache ({type(e).__name__})")
    audio, ver = material_sintetico(tmp_path)
    r, _ = m.transcribe(audio, language="pt", word_timestamps=True, vad_filter=False, beam_size=5,
                        condition_on_previous_text=False, temperature=0)
    segs = []
    for s in r:
        ws = [[round(w.start, 2), round(w.end, 2), w.word.strip(), round(float(w.probability), 2)] for w in (s.words or []) if w.word.strip()]
        if ws:
            segs.append({"s": s.start, "e": s.end, "texto": s.text.strip(), "palavras": ws})
    w_err = erros_de_borda([p for s in segs for p in s["palavras"]], ver)
    out, nums = AL.alinhar_segmentos(AL.Alinhador.da_pasta(pasta, 4), audio, segs)
    a_err = erros_de_borda([p for s in out for p in s["palavras"]], ver)
    print(f"\nWhisper small: {w_err}\nalinhado ({AL.MODELO_ID}): {a_err} {nums}")
    assert a_err["n"] == w_err["n"] >= 25
    assert a_err["inicio_ms"] <= w_err["inicio_ms"] and a_err["borda_ms"] <= w_err["borda_ms"]
    assert a_err["borda_ms"] <= 80.0                                   # medido em 03/12: 55 ms (Whisper: 203 ms)
    fp32 = os.environ.get("EDITOR_TESTE_ALINHADOR_FP32", "").strip()
    if fp32 and pathlib.Path(fp32).is_file():
        out32, _ = AL.alinhar_segmentos(AL.Alinhador(fp32, pasta / "vocab.json", 4), audio, segs)
        f_err = erros_de_borda([p for s in out32 for p in s["palavras"]], ver)
        print(f"alinhado fp32: {f_err}")
        assert abs(a_err["borda_ms"] - f_err["borda_ms"]) <= 10.0      # a variante q4 não perde precisão de borda


def test_download_confere_sha256_e_tamanho(tmp_path, monkeypatch):
    """O boot baixa da revisão fixa do Hugging Face; arquivo com sha256 errado não fica no disco (sem rede: urlopen falso)."""
    import hashlib
    bom = {"modelo.onnx": b"onnx-falso", "vocab.json": b'{"<pad>": 0}'}
    monkeypatch.setattr(AL, "ARQUIVOS", {n: (f"x/{n}", hashlib.sha256(b).hexdigest(), len(b)) for n, b in bom.items()})
    monkeypatch.setattr(AL, "_TENTOU", 0.0)
    pedidos = []

    def urlopen(req, timeout=None):
        pedidos.append(req.full_url)
        nome = req.full_url.rsplit("/", 1)[1]
        return io.BytesIO(servir[nome])
    monkeypatch.setattr(AL.urllib.request, "urlopen", urlopen)
    monkeypatch.delenv("EDITOR_ALINHADOR", raising=False)
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "1")
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path / "d"))
    from motor import config
    cfg = config.carregar()
    servir = {"modelo.onnx": b"onnx-adulterado", "vocab.json": bom["vocab.json"]}
    assert AL.pasta(cfg) is None and not (tmp_path / "d" / "modelos" / "alinhador" / "modelo.onnx").exists()
    assert not list((tmp_path / "d" / "modelos" / "alinhador").glob(".*.tmp"))
    assert AL.pasta(cfg, baixar=False) is None
    monkeypatch.setattr(AL, "_TENTOU", 0.0)
    servir = dict(bom)
    p = AL.pasta(cfg)
    assert p is not None and (p / "modelo.onnx").read_bytes() == bom["modelo.onnx"]
    assert all(f"/{AL.REPO}/resolve/{AL.REVISAO}/" in u for u in pedidos)
    monkeypatch.setenv("EDITOR_ALINHAR", "0")
    assert AL.pasta(cfg) is None
