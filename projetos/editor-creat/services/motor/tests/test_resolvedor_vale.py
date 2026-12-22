"""Corte no vale no resolvedor (01/12, Bastidor 27-11 v139 a v162: 11 a 24 peças reprovadas em `fala_cortada` em toda direção
nova, porque o corte caía no fim da palavra do Whisper e a voz seguia 150 a 450 ms). A PRIMEIRA montagem já sai certa: cada ponta
de peça vai para o vale de energia que passa na MESMA régua da conferência (`motor.etapas.audio_vales`, que chama
`audio_fala.corte_final_ok`/`corte_inicial_ok` e `qa.fala_cortada.medir_corte`/`reguas_do_fim`).

Áudio sintético (tests/vale_sintetico.py): palavras do Whisper que terminam 300 ms antes do fim do som, um "s" chiado no fim de
«lindos», duas falas vizinhas coladas («câmera | aqui»), uma fala que segue colada por 2 s. Depois de resolver, a conferência
`fala_cortada` de verdade roda sobre o EDL, com o áudio e a transcrição da fonte."""
from __future__ import annotations

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS

from motor import config
from motor.etapas import audio_vales as AV
from motor.etapas import resolvedor
from motor.etapas.qa import fala_cortada as FC
from motor.memoria.loja import Loja
from tests import vale_sintetico as VS


@pytest.fixture(scope="module")
def material(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("vale")
    an, wav = VS.montar(pasta)
    return {"pasta": pasta, "an": an, "wav": wav, "cat": VS.catalogo(an), "ouvido": AV.ouvido()}


def _resolver(m, blocos, ouvido=True):
    loja = Loja()
    return resolvedor.resolver(VS.direcao(blocos), m["cat"], [m["an"]], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(),
                               ouvido=m["ouvido"] if ouvido else None)


def _conferir(m, edl, tmp_path):
    from motor.etapas import qa
    from motor.etapas.montagem.comum import Fontes
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), evidencias=tmp_path / "qa", fontes=Fontes(edl), so=["fala_cortada"])
    return rel["checagens"][0]


def _env(m):
    return m["ouvido"](str(m["wav"]))


# ------------------------------------------------------------------ a régua é a mesma da conferência
def test_regua_da_cauda_no_envelope_bate_com_a_conferencia(material):
    """Régua 2 (cauda da última sílaba): no envelope inteiro (grade de 10 ms) dá o MESMO resultado que a conferência calcula no
    áudio, janela a janela, em todo o arquivo."""
    from motor.etapas.montagem.comum import ler_audio
    x = ler_audio(material["wav"], sr=FC.SR_FALA)
    env = _env(material)
    # 16/12 (onda 7): a conferência passa o piso da fonte inteira à régua 2 (fala_cortada.checar); o envelope também (piso_r2)
    pf = FC.piso_da_fonte(FC.envelope_db(np.asarray(x, np.float32), FC.SR_FALA))
    assert AV.piso_r2(env) == pytest.approx(pf, abs=1e-6)
    diferentes = [k for k in range(50, int(VS.DUR * 100) - 70)
                  if AV.medir_corte(env, k / 100) != FC.medir_fim(x, FC.SR_FALA, k / 100, pf)]
    assert diferentes == []


def test_corte_que_ja_passa_fica_onde_esta(material):
    env = _env(material)
    r = AV.ajustar_fim(env, 3.0)                    # meio da pausa depois de «lindos»
    assert r["como"] == "ok" and r["s"] == 3.0


# ------------------------------------------------------------------ o defeito, antes e depois
def test_sem_ouvido_o_corte_do_whisper_reprova(material, tmp_path, dados):
    """O defeito medido no Bastidor, reproduzido: sem o áudio, o corte fica no fim da palavra do Whisper e a conferência reprova."""
    edl = _resolver(material, [["F01.1"], ["F01.2"]], ouvido=False)
    c = _conferir(material, edl, tmp_path)
    assert not c["ok"] and set(c["valor"]["reprovadas"]) == {"B1.0.0", "B2.0.0"}, c["detalhe"]


def test_corta_no_vale_depois_do_chiado_e_a_conferencia_passa(material, tmp_path, dados):
    edl = _resolver(material, [["F01.1"], ["F01.2"]])
    voz = {v["id"]: v for v in edl["voz"]}
    # «lindos»: a vogal vai até 2,55 s e o "s" chiado até ~2,70 s; o Whisper dizia 2,25 s
    assert 2.70 <= voz["B1.0.0"]["s1"] <= 2.85, voz["B1.0.0"]
    # «receio»: a voz vai até 4,70 s; o Whisper dizia 4,40 s
    assert 4.72 <= voz["B2.0.0"]["s1"] <= 4.85, voz["B2.0.0"]
    assert not any(v.get("colada") for v in edl["voz"])
    assert edl["origem"]["cortes_vale"]["ajustados"] >= 2
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]
    assert validar.erros("edl", edl) == []


# ------------------------------------------------------------------ junção, extensão e colada
def test_falas_vizinhas_sem_pausa_viram_uma_peca(material, tmp_path, dados):
    """F01.3 («olha a câmera») e F01.4 («aqui ó») em sequência no mesmo bloco, 40 ms entre uma e outra na fonte: UMA peça, sem
    corte interno, com as palavras das duas na legenda."""
    edl = _resolver(material, [["F01.3", "F01.4"]])
    assert len(edl["voz"]) == 1, edl["voz"]
    v = edl["voz"][0]
    assert v["s0"] <= 5.60 and v["s1"] >= 8.05 and v["texto"].split()[-3:] == ["câmera", "aqui", "ó"]
    leg = [w[2] for w in edl["legendas"]["palavras"]]
    assert leg[-3:] == ["câmera", "aqui", "ó"]
    assert edl["origem"]["cortes_vale"]["juncoes"] == 1
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_palavra_seguinte_colada_estende_ate_a_pausa(material, tmp_path, dados):
    """Só F01.3: «câmera» tem «aqui» colada (40 ms) e a pausa vem 0,5 s depois: a peça leva «aqui» até a pausa, com aviso."""
    edl = _resolver(material, [["F01.3"]])
    v = edl["voz"][0]
    assert 7.49 <= v["s1"] < 7.70 and v["texto"].endswith("aqui"), v
    assert any("a frase segue até a pausa" in a for a in edl["origem"]["avisos"])
    assert edl["origem"]["cortes_vale"]["estendidos"] == 1
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_fala_colada_por_mais_de_1_2_s_vai_marcada(material, tmp_path, dados):
    """F01.5 («tudo certo») segue colada em «e depois mais» por 2 s: não há corte limpo a até 1,2 s. A peça vai com colada:true e
    aviso no EDL; a conferência continua reprovando só ela (a direção ou o jurado decide)."""
    edl = _resolver(material, [["F01.1"], ["F01.5"]])
    col = [v for v in edl["voz"] if v.get("colada")]
    assert [v["id"] for v in col] == ["B2.0.0"]
    assert any("F01.5" in a and "colada" in a for a in edl["origem"]["avisos"])
    assert validar.erros("edl", edl) == []
    c = _conferir(material, edl, tmp_path)
    assert c["valor"]["reprovadas"] == ["B2.0.0"], c["detalhe"]


# ------------------------------------------------------------------ cache da curva por fonte
def test_envelope_da_fonte_fica_em_cache(material, tmp_path, monkeypatch):
    from motor.etapas import armazem_b
    from motor.etapas.montagem import comum
    arm = armazem_b.Armazem(dados=tmp_path)
    chave = "derivados/p_t/a001/audio.wav"
    destino = arm.caminho(chave)
    destino.parent.mkdir(parents=True)
    destino.write_bytes(material["wav"].read_bytes())
    env = AV.ouvido(arm)(chave)
    assert arm.existe(AV.chave_cache(chave)) and AV.chave_cache(chave).startswith("derivados/p_t/a001/fala_env_")

    def sem_ffmpeg(*_a, **_k):
        raise AssertionError("o cache não foi usado")
    monkeypatch.setattr(comum, "ler_audio", sem_ffmpeg)
    env2 = AV.ouvido(arm)(chave)
    assert env2 is not None and env2["limiar"] == pytest.approx(env["limiar"])
    for k in ("db", "db_hf", "db_cheio"):
        assert np.allclose(env2[k], env[k], atol=1e-4)


def test_audio_que_nao_se_le_deixa_o_corte_antigo(material):
    assert AV.ouvido()("/nao/existe.wav") is None


def test_comeco_no_meio_da_palavra_volta_para_o_vale(material, tmp_path, dados):
    """Começo que cai dentro de «receio» (4,20 s; a palavra começa em 4,05 s depois de 100 ms de pausa): volta para antes da
    palavra, no vale, e passa na régua do começo da conferência."""
    from motor import audio_fala
    env = _env(material)
    assert not audio_fala.corte_inicial_ok(env, 4.20)[0]
    r = AV.ajustar_inicio(env, 4.20, pal=material["an"]["transcricao"]["segmentos"][1]["palavras"])
    assert r["como"] == "vale" and 3.95 <= r["s"] <= 4.05 and audio_fala.corte_inicial_ok(env, r["s"])[0], r


def test_comeco_colado_na_frase_corrida_passa_sem_estender(material, tmp_path, dados):
    """Só F01.4: «aqui» vem 40 ms depois de «câmera». A régua da conferência aceita o começo na frase corrida (a primeira fala
    não é um resto de palavra): o começo fica antes de «aqui», sem puxar «câmera», e a conferência passa."""
    edl = _resolver(material, [["F01.4"]])
    v = edl["voz"][0]
    assert 6.93 <= v["s0"] <= 6.99 and v["texto"].startswith("aqui"), v
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_pausa_no_meio_da_fala_tambem_corta_no_vale(material, tmp_path, dados):
    """F01.7: o aperto de pausa (0,5 s no meio da fala) também corta no vale: a 1a peça leva «primeiro» até o fim do som
    (13,30 s; o Whisper dizia 13,00 s) e a 2a começa antes de «segundo». As duas pontas internas passam na conferência."""
    edl = _resolver(material, [["F01.7"]])
    assert len(edl["voz"]) == 2, edl["voz"]
    a, b = edl["voz"]
    assert 13.32 <= a["s1"] <= 13.45 and a["texto"] == "primeiro" and b["s0"] <= 13.80 and b["texto"] == "segundo", (a, b)
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_extensao_nao_repete_palavra_de_outra_fala(material, tmp_path, dados):
    """F01.3 num bloco e F01.4 (que começa em «aqui», colada) no seguinte: a extensão de F01.3 não pode levar «aqui», que o
    bloco seguinte usa (a fala sairia repetida). A ponta fica no vale, marcada colada, com aviso; «aqui» sai uma vez só."""
    edl = _resolver(material, [["F01.3"], ["F01.4"]])
    a = edl["voz"][0]
    assert "aqui" not in a["texto"].split() and a["s1"] <= 6.99 and a.get("colada"), a
    assert [w[2] for w in edl["legendas"]["palavras"]].count("aqui") == 1
    assert any("F01.3" in x and "colada" in x for x in edl["origem"]["avisos"])


class _Assinador:
    """Assinatura de voz falsa (sem modelo): `iguais` diz se a peça e a fala colada são da mesma voz."""
    disponivel = True
    iguais = True

    def __init__(self, *_a, **_k):
        self.n = 0

    def assinar(self, x, sr, minimo=0.45):
        if len(x) < minimo * sr:
            return None
        self.n += 1
        return np.array([1.0, 0.0, 0.0] if self.iguais or self.n % 2 else [0.0, 1.0, 0.0], np.float32)


def _dialogo(material, monkeypatch, iguais: bool, blocos):
    from motor.etapas import falante
    monkeypatch.setattr(_Assinador, "iguais", iguais)
    monkeypatch.setattr(falante, "Assinador", _Assinador)
    loja = Loja()
    return resolvedor.resolver(VS.direcao(blocos), material["cat"], [material["an"]], loja.modelo("evento-reel"), TRILHAS,
                               vocabulario=loja.vocabulario(), ouvido=AV.ouvido(), vozes="varias")


def test_dialogo_outra_voz_nao_estende(material, monkeypatch):
    """vozes "varias" e a fala colada é de OUTRA voz (assinatura com cosseno 0): o fim fica antes de «aqui».
    16/12 (onda 7): o resolvedor conhece a régua do diálogo da conferência (audio_vales._vale_do_dialogo): o fim vai para o vale
    que a conferência aceita e a peça sai SEM colada (test_onda7_audio: a conferência de verdade aprova este mesmo corte)."""
    edl = _dialogo(material, monkeypatch, False, [["F01.3"]])
    v = edl["voz"][0]
    assert v["s1"] <= 6.99 and "aqui" not in v["texto"].split() and not v.get("colada"), v


def test_dialogo_mesma_pessoa_estende(material, monkeypatch, tmp_path, dados):
    """v173 item 2: no diálogo, a continuação da MESMA pessoa (assinatura igual, mesma altura de voz) deixa estender, como fora
    do diálogo, e a conferência passa."""
    edl = _dialogo(material, monkeypatch, True, [["F01.3"]])
    v = edl["voz"][0]
    assert 7.49 <= v["s1"] < 7.70 and v["texto"].endswith("aqui") and not v.get("colada"), v
    c = _conferir(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]



# ------------------------------------------------------------------ v173 (Bastidor 27-11, direção manual no servidor)
def test_v173_1_fim_nunca_passa_do_comeco_da_proxima_palavra(material, tmp_path, dados, monkeypatch):
    """F01.8 «... receio» com «bastidores» colada (20 ms) e um buraco de 60 ms DENTRO de «bastidores» (o vale mais fundo da janela).
    Sem extensão possível, o corte fica antes do começo de «bastidores» (16,92 s), nunca dentro dela; a régua 3 da conferência
    não acusa "dentro da palavra". (17/12, onda 10: com a raiz da fala colada a peça seguiria até a pausa real em 18,6 s, ver
    test_onda10_raiz_fala; aqui a raiz fica desligada para provar a guarda de antes.)"""
    from motor.etapas import raiz_fala as RZ
    for nome in ("estender_fim", "recuar_fim", "estender_inicio", "avancar_inicio"):
        monkeypatch.setattr(RZ, nome, lambda *a, **k: None)
    edl = _resolver(material, [["F01.8"]])
    v = edl["voz"][0]
    assert v["s1"] <= 16.92 and v["texto"].endswith("receio") and v.get("colada"), v
    c = _conferir(material, edl, tmp_path)
    assert "dentro da palavra" not in c["detalhe"], c["detalhe"]


def test_v173_3_cauda_curta_vai_ao_ponto_mais_baixo_com_fade(material, tmp_path, dados):
    """F01.10 «velho»: a voz vai até 20,00 s (o Whisper diz 19,70) e um murmúrio de outra pessoa entra em 20,08 s. Nenhum corte
    passa na régua 1; o corte vai para o ponto mais baixo logo depois da cauda (antes do murmúrio), a régua 2 (cauda) passa ali
    e a peça sai com fade de 60 ms."""
    from motor.etapas.qa import fala_cortada as FC
    edl = _resolver(material, [["F01.10"]])
    v = edl["voz"][0]
    assert 20.00 <= v["s1"] <= 20.08 and v.get("fade_fim") == pytest.approx(0.06), v
    m = AV.medir_corte(_env(material), v["s1"])
    assert FC.reguas_do_fim(v, v["s1"], m, None, None, None)[0] == [], m
    c = _conferir(material, edl, tmp_path)
    assert "sílaba continua" not in c["detalhe"], c["detalhe"]
    assert validar.erros("edl", edl) == []


def test_v173_4_comeco_fica_depois_do_vale(material, tmp_path, dados):
    """F01.12 «você» começa 70 ms depois de uma fala corrida de 2 s (sem pausa para voltar): o começo fica no FIM do vale, depois
    de a fala anterior acabar (23,00 s), nunca dentro dela."""
    edl = _resolver(material, [["F01.12"]])
    v = edl["voz"][0]
    assert 23.00 <= v["s0"] <= 23.07 and v["texto"] == "você" and v.get("colada"), v
    assert any("F01.12" in a and "depois do vale" in a for a in edl["origem"]["avisos"])
    # o corte não parte som nenhum; o que a conferência ainda aponta é o próprio áudio (pausa de 70 ms + 1a sílaba curta, o
    # "resto de palavra" de comeco_colado), que só some voltando até uma pausa de verdade: vai colada para a direção decidir
    c = _conferir(material, edl, tmp_path)
    assert "cai no meio de um som" not in c["detalhe"] and "70 ms depois de outra fala" in c["detalhe"], c["detalhe"]


def _env_com_pausa(antes_s, pausa_s, depois_s, voz=-10.0, sala=-38.0):
    import numpy as np
    n = lambda s: int(round(s / 0.01))                                                    # noqa: E731
    return np.array([voz] * n(antes_s) + [sala] * n(pausa_s) + [voz] * n(depois_s) + [sala] * n(0.5), np.float32), n(antes_s)


def test_corte_na_pausa_nao_corta_palavra_com_o_relogio_errado():
    """22/12 (batida, v17): a transcrição dizia que «então» começava 0,4 s antes; o corte estava no silêncio entre as palavras."""
    from motor.etapas.qa import fala_cortada as FC
    v = {"id": "B1"}
    env, i = _env_com_pausa(1.0, 0.18, 0.4)
    m = FC.medir_corte(env, i + 4)
    assert m["pausa_ms"] == 180
    assert FC.reguas_do_fim(v, 10.0, m, [[9.7, 10.44, "então,"]], None, None)[0] == []
    # a oclusão de um «t» (80 ms) continua sendo palavra cortada, e a voz ativa também
    env, i = _env_com_pausa(1.0, 0.08, 0.4)
    assert FC.reguas_do_fim(v, 10.0, FC.medir_corte(env, i + 4), [[9.7, 10.44, "então,"]], None, None)[0]
    env, i = _env_com_pausa(1.0, 0.30, 0.4)
    assert FC.reguas_do_fim(v, 10.0, FC.medir_corte(env, i - 10), [[9.7, 10.44, "então,"]], None, None)[0]
    # o preço falado com pausa («2 ... 99») só pode ser partido quando a peça seguinte o completa
    m = FC.medir_corte(env, i + 5)
    preco = [[9.7, 11.4, "2,99,"]]
    assert FC.reguas_do_fim(v, 10.0, m, preco, None, None)[0] and not FC.reguas_do_fim(v, 10.0, m, preco, None, None, True)[0]


def test_segue_no_filme_so_quando_a_seguinte_retoma_a_mesma_gravacao():
    from motor.etapas.qa import fala_cortada as FC
    a = {"id": "A", "fonte": "C1", "s0": 1.0, "s1": 2.0, "t0": 0.0, "t1": 1.0, "vel": 1.0}
    b = {"id": "B", "fonte": "C1", "s0": 2.16, "s1": 3.0, "t0": 1.0, "t1": 1.84, "vel": 1.0}
    assert FC.segue_no_filme([a, b], a)
    assert not FC.segue_no_filme([a, {**b, "s0": 2.9}], a) and not FC.segue_no_filme([a, {**b, "fonte": "C2"}], a)
    assert not FC.segue_no_filme([a, {**b, "t0": 1.3}], a) and not FC.segue_no_filme([a], a)
