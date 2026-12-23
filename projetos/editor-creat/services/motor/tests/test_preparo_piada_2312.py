"""23/12: o preparo da piada anda (`etapas/preparo_piada.py`). Entre o pedido que levanta o assunto e a pergunta da piada saem as frases que não trazem
nada; na dúvida, ficam. Nada de material de cliente: as frases imitam o jeito de falar, o produto é inventado."""
import numpy as np
import pytest
import soundfile as sf
from test_fala_limpa_2312 import ABRE, FIM, SR, _clipe, _dito, _legenda, _resolver, _vozes

from motor.etapas import audio_vales as AV
from motor.etapas import fala_limpa as FL
from motor.etapas.qa import fala_cortada as FC
from tests.test_qa_fala import _voz

ANTES = (4.0, "temos o assado pra churrasco.")
PEDE = "então conta o molho pra gente."
ENROLA = ("o molho aqui é o básico.", "nós temos tudo aqui na loja.", "aqui nós temos molho pra churrasco.")
LISTA, SOBRA, PERGUNTA, RESPOSTA = "salzinho ou mostarda ou molho segura sogra /", "nós temos tudo aqui na loja também.", "é o molho o quê?", "| então segura sogra."
GRACA = [{"tipo": "texto_objeto", "texto": "SEGURA SOGRA", "sobre": "F01.4", "na_palavra": "então segura sogra", "sentido": "sai"}]


def _filme(meio=ENROLA, sobra=SOBRA, *, pede=PEDE, lista=LISTA, bloco=None, piada=True, mexer=None, falas=None, sep="/", pergunta=PERGUNTA, **kw):
    """`sep`: o respiro entre as frases do preparo; «» é fala corrida, em que só o som diz onde cortar."""
    falas = falas or [ABRE, ANTES, (7.0, f" {sep} ".join([pede, *meio])), (18.0, " ".join(x for x in (lista, sobra and f"{sobra} {sep}", pergunta, RESPOSTA) if x)), *FIM]
    a = _clipe("a001", falas, **{k: kw.pop(k) for k in ("pasta",) if k in kw})
    a["visao"]["momentos"].append({"t0": 17.0, "t1": 29.5, "tipo": "humor", "desc": "conta rindo", "nota": 4, "emocao": "humor·energia 4·ri"})

    def ajeita(cat, d):
        d["trilha"]["cala"] = [{"bloco": "B3", "palavra": "molho o quê"}] if piada else []
        if mexer:
            mexer(cat, d)
    return _resolver([a], [("gancho", ["F01.1"], {}), ("prova", ["F01.2"], {}), ("climax", ["F01.3", "F01.4"], {"efeitos": [dict(e) for e in GRACA] if piada else [], **(bloco or {})}),
                           ("convite", ["F01.5", "F01.6"], {})], mexer=ajeita, **kw)


def _preparo(edl) -> float:
    ws = [w for v in edl["voz"] if v["bloco"] == "B3" for w in edl["legendas"]["palavras"] if v["t0"] - 0.01 <= w[0] < v["t1"]]
    ts = [FL._t(w) for w in ws]
    return ws[next(k for k in range(len(ts)) if ts[k:k + 4] == ["e", "o", "molho", "o"])][0] - ws[0][0]


def _saiu(edl) -> list[str]:
    return [x["texto"] for x in (edl["origem"].get("fala_limpa") or {}).get("tirados") or [] if x["regra"] == "preparo"]


# ---------------------------------------------------------------- o que sai
def test_frase_que_so_repete_o_assunto_sai_de_antes_da_pergunta(dados):
    antes, hoje = _filme(hoje=False), _filme()
    assert _preparo(antes) > 11 and _preparo(hoje) <= 5.5       # 15 palavras de 0,34 s que ninguém pode tirar
    assert "conta o molho pra gente salzinho ou mostarda ou molho segura sogra é o molho o quê então segura sogra" in _dito(hoje).replace("?", "")
    assert "básico" not in _legenda(hoje) and "tudo aqui" not in _legenda(hoje) and "básico" in _dito(antes)
    assert _saiu(hoje) == [" ".join(ENROLA), SOBRA]


def test_sem_ponto_na_transcricao_a_maiuscula_e_o_respiro_separam(dados):
    edl = _filme(("O molho aqui é o básico", "Nós temos tudo aqui na loja,", "aqui nós temos molho pra churrasco"), "nós temos tudo aqui na loja também", pede="Então conta o molho pra gente", pergunta="É o molho o quê?")
    assert "pra gente salzinho ou mostarda ou molho segura sogra é o molho o quê" in _dito(edl) and _preparo(edl) <= 5.5


def test_preparo_que_ja_cabe_nao_muda(dados):
    edl = _filme((ENROLA[0],), "", lista="mostarda ou segura sogra /")
    assert _preparo(edl) <= 5.0 and _saiu(edl) == [ENROLA[0]]
    edl = _filme((), "nós temos tudo aqui.", pede="conta o molho.", lista="mostarda ou segura sogra /")
    assert _preparo(edl) <= 5.0 and _saiu(edl) == [] and "nós temos tudo aqui é o molho" in _dito(edl)
    # e para de tirar assim que cabe: a frase curta do fim fica
    edl = _filme(ENROLA, "nós temos tudo aqui.", pede="conta o molho.", lista="mostarda ou segura sogra /")
    assert _saiu(edl) == [" ".join(ENROLA)] and "nós temos tudo aqui é o molho" in _dito(edl)


def test_imagem_e_texto_presos_ao_que_saiu_saem_junto(dados):
    bloco = {"cobertura": [{"m": "M01.1", "sobre": "F01.3", "dur": 1.5, "efeito": "nenhum", "na_palavra": "tudo aqui na loja aqui"}],
             "texto_tela": [{"texto": "MOLHO DE CHURRASCO", "na_palavra": "molho pra churrasco"}, {"texto": "SALZINHO", "na_palavra": "salzinho"}]}
    edl = _filme(bloco=bloco)
    tela = " ".join(str(m["props"]) for m in edl["motion"]).upper()
    assert _saiu(edl) and "MOLHO DE CHURRASCO" not in tela and "SALZINHO" in tela
    assert any("«MOLHO DE CHURRASCO» saiu com a frase" in a for a in edl["origem"]["avisos"]) and any("imagem(ns) de apoio saíram" in a for a in edl["origem"]["avisos"])


# ---------------------------------------------------------------- o que fica
@pytest.mark.parametrize("frase", ["o molho aqui custa nove reais.", "nós temos geleia aqui na loja.", "o molho aqui não tem na loja.", "vem pra loja levar o molho.", "o preço aqui na loja é bom.",
                                   "o molho aqui sai na hora.", "nós temos tudo aqui na loja?"])
def test_frase_que_informa_ou_que_segura_a_seguinte_fica(dados, frase):
    edl = _filme((ENROLA[0], frase))
    assert frase.rstrip(".?") in _dito(edl).replace("?", ""), frase


def test_resposta_nao_fica_sem_pergunta(dados):
    edl = _filme(pede="que molho você põe no churrasco gente?")
    assert ENROLA[0].rstrip(".") in _dito(edl) and "tudo aqui na loja aqui" not in _dito(edl)


def test_a_frase_que_fica_nunca_comeca_apoiada_na_que_saiu(dados):
    edl = _filme((ENROLA[0], ENROLA[1]), "", lista="mas ele vai com mostarda ou molho segura sogra /")
    assert _saiu(edl) == [ENROLA[0]] and "tudo aqui na loja mas ele vai com" in _dito(edl)


def test_outra_pessoa_ou_voz_sem_medida_nao_sai(dados):
    for quem in ({"F01_3": "B"}, {"F01_3": None}):
        edl = _filme(ENROLA[:1], mexer=_vozes(**quem))
        assert "é o básico" in _dito(edl) and any("a piada demora" in a for a in edl["origem"]["avisos"]), quem


def test_quem_pede_de_tras_da_camera_nao_segura_o_preparo(dados):
    """O pedido é de quem filma (o segundo ouvido marcou): a enrolação de quem responde sai do mesmo jeito, e o pedido fica."""
    falas = [ABRE, ANTES, (7.0, f"{PEDE} / {' / '.join(ENROLA)}"), (18.0, f"{LISTA} {SOBRA} / {PERGUNTA} {RESPOSTA}"), *FIM]
    a = _clipe("a001", falas)
    fim = a["transcricao"]["segmentos"][2]["palavras"][5][1]
    a["transcricao"]["ouvido"] = {"fora": [[6.95, fim]]}
    edl = _do_clipe(a, ouvido=None)
    assert "conta o molho pra gente salzinho" in _dito(edl) and _saiu(edl) == [" ".join(ENROLA), SOBRA]


def test_item_da_lista_grafismo_e_texto_do_dono_seguram(dados):
    lista = {"elementos": [{"tipo": "lista", "na_palavra": "molho aqui", "itens": [{"texto": "Molho", "na_palavra": "é o básico"}, {"texto": "Mostarda", "na_palavra": "mostarda"}]}]}
    assert "é o básico" in _dito(_filme(bloco=lista))
    texto = {"texto_tela": [{"texto": "MOLHO DA CASA", "na_palavra": "o básico"}]}
    assert "é o básico" not in _dito(_filme(bloco=texto))
    edl = _filme(bloco=texto, pedido={"texto": "escreve Molho da casa quando ele falar"})
    assert "é o básico" in _dito(edl)
    assert "é o básico" in _dito(_filme(pedido={"texto": "x", "obrigatorio": ["é o básico"]}))


def test_sem_piada_nada_sai(dados):
    assert _saiu(_filme(piada=False)) == [] and "é o básico" in _dito(_filme(piada=False))


# ---------------------------------------------------------------- o filme que já existe
def test_a_fala_do_filme_que_ja_existe_nao_muda(dados):
    voz = lambda e: [(v["fala"], v["s0"], v["s1"], v["texto"]) for v in e["voz"]]      # noqa: E731
    hoje = _filme()
    assert voz(_filme(**FL.do_filme(hoje)["fala"])) == voz(hoje) and _saiu(_filme(**FL.do_filme(hoje)["fala"])) == _saiu(hoje)
    # limpo antes de esta regra existir: a fala fica como estava, com quem dirige ou sem
    for sem in (False, True):
        edl = _filme(fala_hoje=True, fala_antes={"tirados": []}, sem_diretor=sem)
        assert _saiu(edl) == [] and "é o básico" in _dito(edl) and "tudo aqui na loja também" in _dito(edl)
    assert _saiu(_filme(sem_diretor=True)) == _saiu(hoje), "a direção guardada encaixada de novo também anda"


# ---------------------------------------------------------------- o som da emenda
def _colado(pasta, *, cheio=False):
    """O jeito real: «gente» e o «o» da frase seguinte numa vogal só, o fundo vem depois do «o». `cheio`: sem fundo nenhum entre as palavras."""
    falas = [ABRE, ANTES, (7.0, " ".join([PEDE, *ENROLA])), (18.0, " ".join([LISTA, SOBRA, PERGUNTA, RESPOSTA])), *FIM]
    a = _clipe("a001", falas, pasta=pasta)
    ws = a["transcricao"]["segmentos"][2]["palavras"]
    k = next(k for k, w in enumerate(ws) if w[2] == "gente.") + 1
    ws[k][:2] = [ws[k - 1][1], round(ws[k - 1][1] + 0.08, 2)]
    for w in ws[k + 1:]:
        w[:2] = [round(w[0] - 0.24, 2), round(w[1] - 0.24, 2)]
    a["transcricao"]["segmentos"][2]["e"] = ws[-1][1]
    x = (0.0005 * np.random.default_rng(3).standard_normal(40 * SR)).astype(np.float32)
    for seg in a["transcricao"]["segmentos"]:
        partes = [(float(w[0]), float(w[1])) for w in seg["palavras"]]
        if seg is a["transcricao"]["segmentos"][2]:
            partes = [(partes[0][0], partes[-1][1])] if cheio else [*partes[:k - 1], (partes[k - 1][0], partes[k][1]), *partes[k + 1:]]
        for p, q in partes:
            v = _voz(q - p, 180, 0.3, SR, silabas=False)
            x[int(p * SR):int(p * SR) + len(v)] += v
    sf.write(pasta / "a001.wav", x, SR)
    return a


def _do_clipe(a, **kw):
    a["visao"]["momentos"].append({"t0": 17.0, "t1": 29.5, "tipo": "humor", "desc": "conta rindo", "nota": 4, "emocao": "humor·energia 4·ri"})
    return _resolver([a], [("gancho", ["F01.1"], {}), ("prova", ["F01.2"], {}), ("climax", ["F01.3", "F01.4"], {"efeitos": [dict(e) for e in GRACA]}), ("convite", ["F01.5", "F01.6"], {})],
                     mexer=lambda cat, d: d["trilha"].update(cala=[{"bloco": "B3", "palavra": "molho o quê"}]), **{"ouvido": AV.ouvido(), **kw})


def test_corte_na_fala_corrida_a_conferencia_ouve_e_aceita(dados, tmp_path):
    a = _colado(tmp_path)
    edl = _do_clipe(a)
    import validar
    assert validar.erros("edl", edl) == [] and _saiu(edl) == [" ".join(ENROLA), SOBRA] and _preparo(edl) <= 5.5
    v = next(v for v in edl["voz"] if v["fala"] == "F01.3")
    assert v["texto"].endswith("pra gente") and " o salzinho" not in _legenda(edl) and v["corte_vale"] == {"fim": v["s1"]}, "o artigo colado não vira palavra solta"
    env = {v["fonte"]: AV.ouvido()(str(tmp_path / "a001.wav"))}
    do_bloco = {v["id"] for v in edl["voz"] if v["bloco"] == "B3"}
    assert not [p for p in FC.conferir_pecas(edl["voz"], env) if p["id"] in do_bloco] and not (edl["origem"].get("cortes_vale") or {}).get("reprovaveis")


def test_sem_corte_limpo_a_frase_fica(dados, tmp_path):
    edl = _do_clipe(_colado(tmp_path, cheio=True))
    assert "pra gente o molho aqui é o básico nós temos tudo aqui" in _dito(edl) and any("a piada demora" in x for x in edl["origem"]["avisos"])


def _env(db) -> dict:
    return {"db": np.array(db, float), "limiar": -27.0}


def test_comeco_colado_so_vale_onde_a_palavra_arranca():
    sobe = [-16.0] * 30 + [-20, -24, -25] + [-10.0] * 30            # «também | é o molho»: fundo raso e a palavra que entra logo
    assert FC.vale_do_ataque(_env(sobe), 0.32) and not FC.vale_entre_palavras(_env(sobe), 0.32)
    v = {"corte_vale": {"inicio": 0.32, "fim": 0.32}}
    assert FC._vale_marcado(_env(sobe), v, "inicio", 0.32, 0.0) and not FC._vale_marcado(_env(sobe), v, "fim", 0.32, 0.0)
    assert not FC._vale_marcado(_env(sobe), {}, "inicio", 0.32, 0.0)
    assert not FC.vale_do_ataque(_env(sobe), 0.20) and not FC.vale_do_ataque(_env([-16.0] * 63), 0.32)
    desce = [-10.0] * 30 + [-20, -24, -25] + [-24.0] * 30           # o som não volta: não é começo de palavra
    assert not FC.vale_do_ataque(_env(desce), 0.32)


def test_artigo_colado_na_ultima_palavra_some_com_ela():
    rf = {"engole": [(5.0, 5.08)], "palavras": [[4.7, 5.0, "gente", 0.9], [5.0, 5.08, "O", 0.9]], "buracos": []}
    assert [w[2] for w in FL.sem_buracos(rf)] == ["gente"] and FL.engolida(rf, rf["palavras"][1]) and not FL.engolida({}, rf["palavras"][1])
