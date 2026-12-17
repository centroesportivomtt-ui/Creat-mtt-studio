"""Onda 10, frente B (17/12): a raiz da fala sem pausa, resolvida antes de montar.

Caso real (p_03f1398673, «A linha que vira filme», v26 a v28): o diretor terminou uma peça em C03 ~126 s («gestão») com a fala
continuando colada. A versão nascia, o portão barrava e o conserto gastava 3 tentativas para chegar em «tiro esse trecho?».
Aqui o mesmo defeito, em material sintético (nada de cliente), sai resolvido do resolvedor: 1) estende até a pausa real curta;
2) senão perde uma palavra; 3) senão a peça sai e o filme emenda (qa.riscos). Nenhuma tentativa, nenhuma pergunta ao dono."""
from __future__ import annotations

import copy
import json
import pathlib

import numpy as np
import pytest
import soundfile as sf
import validar
from b_sintetico import DIRECAO, TRILHAS, analise

from motor import config
from motor.etapas import audio_vales as AV
from motor.etapas import raiz_fala as RZ
from motor.etapas import resolvedor
from motor.memoria.loja import Loja
from tests.test_qa_fala import _voz

SR = 48000
CEDO = 0.05                 # o Whisper marca o fim de cada palavra 50 ms antes do fim do som
DUR = 146.0
# (texto, início, fim real da voz[, quanto o Whisper marca cedo]). Palavras com 0 a 20 ms entre si = fala colada (sem vale); 0,35 s
# ou mais = pausa real. «gestão» termina no Whisper 0,40 s antes do som (como no real): a palavra colada seguinte não entra na fala.
FALAS = [
    # F01.1 gancho, limpo
    [("isso", 100.00, 100.40), ("aqui", 100.55, 101.00), ("é", 101.15, 101.35), ("a", 101.50, 101.65), ("creat", 101.80, 102.40)],
    # F01.2 apoio, limpo
    [("tudo", 104.00, 104.40), ("começa", 104.55, 105.20), ("aqui", 105.35, 105.90)],
    # F01.3 (passo 1): «a nossa gestão» e a fala SEGUE colada por 1,6 s («de pessoas mudou», F01.4, que a direção não usa); depois
    # a pausa real. O `ajustar_fim` só anda 1,2 s: antes a ponta ficava colada e a versão barrava no portão.
    [("a", 110.00, 110.20), ("nossa", 110.35, 110.80), ("gestão", 110.95, 111.40, 0.40)],
    [("de", 111.42, 111.60), ("pessoas", 111.60, 112.30), ("mudou", 112.30, 113.00)],
    # F01.5 (passo 2, peça de uma palavra): «o resultado | gestão», pausa de 0,35 s ANTES de «gestão» (o aperto de pausa do
    # resolvedor parte a fala ali), e a fala segue colada por 3,2 s (F01.6)
    [("o", 117.00, 117.15), ("resultado", 117.20, 117.90), ("gestão", 118.25, 118.70, 0.40)],
    [("que", 118.72, 119.00), ("a", 119.00, 119.20), ("gente", 119.20, 119.80), ("faz", 119.80, 120.60), ("todo", 120.60, 121.20),
     ("dia", 121.20, 121.90)],
    # F01.7 (passo 3, o caso C03 126 s): «muda a gestão» sem pausa entre as palavras e a fala segue colada por 3,2 s (F01.8)
    [("muda", 125.70, 126.10), ("a", 126.10, 126.20), ("gestão", 126.20, 126.70, 0.40)],
    [("de", 126.72, 126.90), ("tudo", 126.90, 127.50), ("que", 127.50, 127.90), ("a", 127.90, 128.10), ("gente", 128.10, 128.80),
     ("faz", 128.80, 129.90)],
    # F01.9 fecho, limpo
    [("sigam", 133.00, 133.50), ("a", 133.65, 133.80), ("creat", 133.95, 134.60)],
    # F01.10 (passo 2, dentro da peça): «o lucro | gestão», pausa curta de 0,22 s (a fala NÃO se parte) e a fala segue colada por
    # 3,2 s (F01.11)
    [("o", 137.00, 137.15), ("lucro", 137.20, 137.78), ("gestão", 138.00, 138.45, 0.40)],
    [("que", 138.47, 138.80), ("a", 138.80, 139.00), ("gente", 139.00, 139.70), ("vende", 139.70, 141.70)],
]


def _montar(pasta: pathlib.Path) -> tuple[dict, pathlib.Path]:
    rng = np.random.default_rng(7)
    x = (0.0005 * rng.standard_normal(int(DUR * SR))).astype(np.float32)
    for fala in FALAS:
        for _txt, a, b, *_ in fala:
            v = _voz(b - a, 210, 0.3, SR)
            i = int(round(a * SR))
            x[i:i + len(v)] += v
    wav = pasta / "c03.wav"
    sf.write(wav, x, SR)
    an = analise(falas=[(f[0][1], " ".join(w[0] for w in f)) for f in FALAS], dur=DUR)
    for seg, fala in zip(an["transcricao"]["segmentos"], FALAS):
        seg["palavras"] = [[w[1], round(w[2] - (w[3] if len(w) > 3 else CEDO), 2), w[0], 0.95] for w in fala]
        seg["s"], seg["e"] = seg["palavras"][0][0], seg["palavras"][-1][1]
    an["arquivo"]["chave"] = str(wav)
    an["derivados"]["audio_wav"] = str(wav)
    (pasta / "analise.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    return an, wav


def _catalogo(an: dict) -> dict:
    from motor.etapas import catalogo as CAT
    cat, _ = CAT.montar([an], {"texto": "reel"}, "p_t")
    c = cat["clipes"][0]
    modelo = c["falas"][0]
    c["falas"] = [dict(modelo, id=f"F01.{k}", t0=s["s"], t1=s["e"], texto=s["texto"])
                  for k, s in enumerate(an["transcricao"]["segmentos"], 1)]
    return cat


def _direcao(falas: list[str]) -> dict:
    """Um bloco por fala: o primeiro é o gancho, o último o convite, os do meio são prova (o roteiro dispensa)."""
    d = copy.deepcopy(DIRECAO)
    d["duracao_alvo"] = 10
    d["gancho"] = {"texto_tela": []}
    base = d["blocos"][0]
    n = len(falas)
    d["blocos"] = [dict(copy.deepcopy(base), id=f"B{i + 1}", chips=[], cobertura=[], texto_tela=[], saida="corte_batida",
                        funcao="gancho" if i == 0 else ("convite" if i == n - 1 else "prova"), intensidade=3,
                        falas=[{"id": f, "de": None, "ate": None, "corrigir": None, "imagem": "falante"}])
                   for i, f in enumerate(falas)]
    d["trilha"]["drop_em"] = None
    return d


@pytest.fixture(scope="module")
def material(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("raiz")
    an, wav = _montar(pasta)
    return {"an": an, "wav": wav, "cat": _catalogo(an), "ouvido": AV.ouvido()}


def _resolver(m, falas):
    loja = Loja()
    return resolvedor.resolver(_direcao(falas), m["cat"], [m["an"]], loja.modelo("evento-reel"), TRILHAS,
                               vocabulario=loja.vocabulario(), ouvido=m["ouvido"])


def _conferir(edl, tmp_path):
    from motor.etapas import qa
    from motor.etapas.montagem.comum import Fontes
    rel = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), evidencias=tmp_path / "qa", fontes=Fontes(edl), so=["fala_cortada"])
    return rel["checagens"][0]


def _peca(edl, fala):
    return next((v for v in edl["voz"] if v["fala"] == fala), None)


def _reprovaveis(edl):
    return (edl["origem"].get("cortes_vale") or {}).get("reprovaveis") or []


# ---------------------------------------------------------------- passo 1: estende até a pausa real curta
def test_passo1_fala_colada_estende_ate_a_pausa_real(material, tmp_path, dados):
    """F01.3 «a nossa gestão» segue colada em «de pessoas mudou» por 1,6 s (mais que os 1,2 s do `ajustar_fim`): a peça vai até a
    pausa real (113,0 s), leva a frase inteira e a conferência passa. Nada colado, nada para o portão segurar."""
    edl = _resolver(material, ["F01.1", "F01.3", "F01.9"])
    v = _peca(edl, "F01.3")
    assert 113.0 <= v["s1"] < 113.4 and v["texto"].endswith("mudou") and not v.get("colada"), v
    assert not _reprovaveis(edl)
    assert edl["origem"]["cortes_vale"].get("raiz") == 1
    assert any("F01.3" in a and "próxima pausa real" in a for a in edl["origem"]["avisos"])
    assert validar.erros("edl", edl) == []
    c = _conferir(edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_passo1_tem_limite_configuravel(material, monkeypatch):
    """O acréscimo curto é configurável (`raiz_estender_max` no ritmo do modelo; padrão raiz_fala.ESTENDER_MAX_S): com 1,2 s a
    pausa de F01.3 fica longe demais e o passo 1 não estende (cai no passo 2, que corta antes de «gestão» se houver pausa)."""
    env = material["ouvido"](str(material["wav"]))
    pal = material["an"]["transcricao"]["segmentos"][2]["palavras"] + material["an"]["transcricao"]["segmentos"][3]["palavras"]
    assert RZ.estender_fim(env, 111.44, pal, 0.0, 111.42, None, limite=2.0) is not None
    assert RZ.estender_fim(env, 111.44, pal, 0.0, 111.42, None, limite=1.2) is None


# ---------------------------------------------------------------- passo 2: perde uma palavra e corta na pausa
def test_passo2_sem_pausa_perto_recua_uma_palavra(material, tmp_path, dados):
    """F01.5 «o resultado | gestão» segue colada por 3,2 s (sem pausa até 2 s): a peça perde «gestão» e termina na pausa de 0,35 s
    antes dela. O texto e a legenda não levam a palavra tirada; a conferência passa."""
    edl = _resolver(material, ["F01.1", "F01.5", "F01.9"])
    v = _peca(edl, "F01.5")
    assert 117.85 <= v["s1"] <= 118.27 and v["texto"].endswith("resultado") and "gestão" not in v["texto"], v
    assert not v.get("colada") and not _reprovaveis(edl)
    assert any("F01.5" in a and "«gestão»" in a and "raiz" in a for a in edl["origem"]["avisos"])
    assert not edl["origem"]["cortes_vale"].get("tirados_raiz")
    palavras = [w[2] for w in edl["legendas"].get("palavras") or []]
    assert not any("gest" in str(p).lower() for p in palavras), palavras
    c = _conferir(edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_passo2_recua_dentro_da_peca(material, tmp_path, dados):
    """F01.10 «o lucro | gestão» (0,22 s de pausa, a fala é uma peça só) segue colada por 3,2 s: a peça perde «gestão» e termina na
    pausa, sem entrar em «lucro». A função pura e o resolvedor dão o mesmo corte; a conferência passa."""
    edl = _resolver(material, ["F01.1", "F01.10", "F01.9"])
    v = _peca(edl, "F01.10")
    assert 137.75 <= v["s1"] <= 138.02 and v["texto"].endswith("lucro"), v
    assert not v.get("colada") and not _reprovaveis(edl) and edl["origem"]["cortes_vale"].get("raiz") == 1
    assert any("F01.10" in a and "pausa antes dela" in a for a in edl["origem"]["avisos"])
    c = _conferir(edl, tmp_path)
    assert c["ok"], c["detalhe"]


# ---------------------------------------------------------------- passo 3: o caso C03 126 s, a peça sai e o filme emenda
def test_passo3_gestao_c03_126s_sai_do_filme_antes_de_montar(material, tmp_path, dados):
    """F01.7 «muda a gestão» (126,7 s) cola em «de tudo que a gente faz» por 3,2 s e não tem pausa entre as próprias palavras: sem
    extensão curta nem palavra a perder. Antes: colada, portão, 3 tentativas e a pergunta ao dono. Agora a peça sai do filme no
    resolvedor (pode_tirar + tirar_trecho), o filme emenda na fala seguinte e qa.riscos registra. Nada vai para o portão segurar."""
    edl = _resolver(material, ["F01.1", "F01.2", "F01.7", "F01.9"])
    assert _peca(edl, "F01.7") is None
    assert [v["fala"] for v in sorted(edl["voz"], key=lambda v: v["t0"])] == ["F01.1", "F01.2", "F01.9"]
    assert not _reprovaveis(edl)
    tirados = edl["origem"]["cortes_vale"].get("tirados_raiz") or []
    assert [t["fala"] for t in tirados] == ["F01.7"] and tirados[0]["ponta"] == "fim"
    assert any("F01.7" in r and "saiu do filme antes de montar" in r for r in edl["qa"]["riscos"])
    voz = sorted(edl["voz"], key=lambda v: v["t0"])
    assert all(b["t0"] >= a["t1"] - 1e-3 for a, b in zip(voz, voz[1:]))           # emendou, sem voz por cima
    assert validar.erros("edl", edl) == []
    c = _conferir(edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_passo3_fecho_nao_sai_sozinho_e_segue_para_o_portao(material, dados):
    """A mesma ponta colada no FECHO (última fala) não sai sem o dono: o roteiro não fecha sem ela. Fica colada e reprovável como
    antes (o portão segura), com o motivo da raiz anotado."""
    edl = _resolver(material, ["F01.1", "F01.2", "F01.9", "F01.7"])
    v = _peca(edl, "F01.7")
    assert v is not None and v.get("colada")
    rep = _reprovaveis(edl)
    assert rep and rep[0]["fala"] == "F01.7" and "última fala" in rep[0].get("raiz", ""), rep
    assert not edl["origem"]["cortes_vale"].get("tirados_raiz")


def test_raiz_nao_mexe_quando_a_fala_seguinte_e_da_direcao(material, dados):
    """A continuação colada que a própria direção usa (F01.3 + F01.4 no mesmo bloco) é caso da junção, não da raiz: as duas viram
    uma peça contínua, sem extensão nem palavra perdida."""
    d = _direcao(["F01.1", "F01.3", "F01.9"])
    d["blocos"][1]["falas"].append({"id": "F01.4", "de": None, "ate": None, "corrigir": None, "imagem": "falante"})
    loja = Loja()
    edl = resolvedor.resolver(d, material["cat"], [material["an"]], loja.modelo("evento-reel"), TRILHAS,
                              vocabulario=loja.vocabulario(), ouvido=material["ouvido"])
    v = _peca(edl, "F01.3")
    assert v is not None and "gestão" in v["texto"] and v["texto"].endswith("mudou"), v
    assert not edl["origem"]["cortes_vale"].get("raiz")


def test_perder_palavra_so_quando_o_texto_continua_fazendo_sentido():
    """Revisão (regra do dono: perder a palavra só "se o texto continua fazendo sentido"): «muda a | gestão» nunca vira «muda a»;
    no começo só sai a ligação ou muleta («e», «então», «tipo»), nunca a palavra que leva o sentido."""
    from motor.etapas import raiz_fala as RZ
    assert not RZ.fecha_sentido("a") and not RZ.fecha_sentido("de") and not RZ.fecha_sentido("Nossa,")
    assert RZ.fecha_sentido("resultado") and RZ.fecha_sentido("lucro") and RZ.fecha_sentido("Mudou.")
    pal = [(10.0, 10.4, "muda"), (10.4, 10.5, "a"), (10.8, 11.2, "gestão")]
    assert RZ.recuar_fim({"db": [0.0] * 2000}, pal, 0.0, [0, 1, 2], 10.0) is None
    pal = [(10.0, 10.4, "Gestão"), (10.7, 10.9, "é"), (10.9, 11.3, "tudo")]
    assert RZ.avancar_inicio({"db": [0.0] * 2000}, pal, 0.0, [0, 1, 2], 11.3) is None
