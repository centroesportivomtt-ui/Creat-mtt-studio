"""A LETRA DO FILME (23/12): uma letra só, escolhida uma vez, com peso e contraste; a página com sentido; a palavra na hora em que é dita.

Loja, produtos e falas inventados. O que estas provas seguram: o filme de anúncio de varejo sai com a letra de encarte em todo texto; evento,
depoimento e filme já encaixado não mudam; nome nunca partido; a caixa prevista em Python é a que o Chromium desenha com os campos novos.
"""
import copy
import json

import pytest

from motor.etapas import tipografia as T
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import sentido as S
from motor.etapas.montagem import texto_caixas as TC

W, H = 1080, 1920
LOJA = {"dona": "cliente", "slug": "boa-feira", "nome": "Mercado Boa Feira"}


def _fala(txt: str, t0=0.0, passo=0.3, dita=0.26):
    return [[round(t0 + k * passo, 3), round(t0 + k * passo + dita, 3), t, 0, 0] for k, t in enumerate(txt.split())]


def _edl(pal, *, modelo="anuncio-produto", ling="oferta_varejo", motion=(), cena_hoje=True, leg=None, **origem):
    dur = pal[-1][1] + 1.0
    return {"projeto": "p", "formato": {"w": W, "h": H, "fps": 30}, "duracao": dur, "fontes": {}, "planos": [], "voz": [],
            "origem": {"modelo": modelo, "linguagem": {"id": ling}, "marca": dict(LOJA), "legenda_nomes": ["boa", "feira"], "conceito": "oferta de carne e churrasco no mercado",
                       **({"cena_hoje": True, "montagem_hoje": True} if cena_hoje else {}), **origem},
            "motion": copy.deepcopy(list(motion)), "tipografia": {"par": "x", "titulo": "bowlby", "apoio": "baloo", "preco": "marcador"},
            "legendas": {"modelo": "legenda_cinetica", "y": 0.67, "leitura": "2212", "palavras": pal, **(leg or {})}}


def _textos():
    return [{"id": "g", "modelo": "gancho", "de": 0, "ate": 0.1, "props": {"linhas": ["CARNE BOA?", "*AQUI TEM*"], "fonte": "bowlby"}},
            {"id": "r", "modelo": "rotulo", "de": 0, "ate": 0.1, "props": {"titulo": "CORTE DO DIA", "x": 60, "y": 330, "fonte": "barlow_cond_black"}},
            {"id": "t", "modelo": "palavra_tela", "de": 0, "ate": 0.1, "props": {"texto": "MOLHO|QUAL?", "cor": "vermelho", "fonte": "bowlby"}}]


def _paginas(edl) -> list[str]:
    return [" ".join(w["p"] for w in c["props"]["palavras"]) for c in OV.camadas_legenda(edl)]


# ---------------------------------------------------------------- a escolha
def test_o_anuncio_de_varejo_sai_com_uma_letra_so_e_a_segunda_volta_nao_muda_nada():
    edl = _edl(_fala("temos carne fresca pra churrasco"), motion=_textos())
    OV.arrumar_palavras(edl)
    le = OV.letra(edl)
    assert le and le["encarte"] and le["fonte"] == "lilita"
    assert {m["props"]["fonte"] for m in edl["motion"]} == {le["fonte"]} == {edl["tipografia"][k] for k in ("titulo", "apoio", "preco")}
    p = OV.camadas_legenda(edl)[0]["props"]
    assert p["fonte"] == le["fonte"] and p["inteira"] and not any(w.get("chave") for w in p["palavras"])
    # a maiúscula do aprovado: 60 px, a que vende 71; contorno de 9 a 10 px para fora da letra
    cap = TC.cortes()["lilita"]["maiuscula"]
    assert round(p["tamanho"] * cap) == 60 and round(p["tamanho"] * p["escalaCor"] * cap) in (70, 71)
    assert 9 <= TC.traco_estilo(p["tamanho"], p) / 2 <= 10
    antes = json.dumps(edl, sort_keys=True)
    OV.arrumar_palavras(edl)
    assert json.dumps(edl, sort_keys=True) == antes


def test_filme_sem_a_marca_de_hoje_ou_ja_encaixado_nao_muda_de_letra():
    pal = _fala("temos carne fresca pra churrasco")
    for e in (_edl(copy.deepcopy(pal), cena_hoje=False, motion=_textos()), _edl(copy.deepcopy(pal), motion=_textos(), texto_rosto={"algo": "tr8"}),
              _edl(copy.deepcopy(pal), motion=_textos(), texto_rosto={"algo": "tr5"})):
        antes = json.dumps(e, sort_keys=True)
        assert T.vestir(e) is None and json.dumps(e, sort_keys=True) == antes and OV.letra(e) is None
        assert not any("inteira" in c["props"] for c in OV.camadas_legenda(e))


@pytest.mark.parametrize("modelo, ling, legenda", [("evento-reel", "bastidor_vivo", "legenda"), ("evento-reel", "cinema_documental", "legenda_cinema"),
                                                   ("empresa-institucional", "comunicado_claro", "legenda"), ("anuncio-produto", "treino_energia", "legenda_cinetica")])
def test_evento_depoimento_e_recado_do_mercado_nao_ganham_cara_de_encarte(modelo, ling, legenda):
    edl = _edl(_fala("temos carne fresca pra churrasco no mercado"), modelo=modelo, ling=ling, motion=_textos(), leg={"modelo": legenda})
    OV.arrumar_palavras(edl)
    le = OV.letra(edl)
    assert not T.e_encarte(edl) and not (le or {}).get("encarte") and "lilita" not in json.dumps(edl)
    assert edl["legendas"]["modelo"] == legenda
    if legenda == "legenda_cinema":
        assert OV.camadas_legenda(edl)[0]["props"]["fonte"] == le["fonte"] and "fonteChave" not in OV.camadas_legenda(edl)[0]["props"]      # a frase-chave segue em serifa


def test_todo_estilo_do_acervo_sai_com_peso_e_contraste():
    """Qualquer estilo que o motor escolha por clima: contorno de 6 px ou mais para fora e cor que lê nele (4,5:1)."""
    vistos = 0
    for arq in sorted((TC.config.KIT / "estilos" / "legendas").glob("*.json")):
        d = json.loads(arq.read_text(encoding="utf-8"))
        if d["modelo"] not in T.FONTE_DO_MODELO:
            continue
        for modelo in ("anuncio-produto", "evento-reel"):
            edl = _edl(_fala("temos carne fresca pra churrasco"), modelo=modelo, ling="bastidor_vivo",
                       leg={"modelo": d["modelo"], "acervo": {"id": arq.stem, "modelo": d["modelo"], "props": {k: v for k, v in d["props"].items() if k != "y"}}})
            le = T.vestir(edl)
            p = edl["legendas"]["acervo"]["props"]
            fora = TC.traco_estilo(p["tamanho"], p) / 2 if edl["legendas"]["modelo"] != "legenda_adesivo" and p.get("tamanho") else 6
            assert fora >= 6 and p["fonte"] in TC.cortes(), (arq.stem, modelo, fora)
            for cor in (le["cor"], le["corChave"]):
                cor = RO.CORES_CHAVE.get(cor, cor)
                assert float(RO.razao_wcag(RO._rgb(cor), RO._rgb(le["corContorno"]))) >= 4.5, (arq.stem, cor, le["corContorno"])
            vistos += 1
    assert vistos > 60


def test_a_linha_que_carrega_a_ideia_leva_a_cor():
    assert T.realce_da_tela("MOLHO|QUAL?") == {"texto": "MOLHO|QUAL?", "realce": 1}
    assert T.realce_da_tela("CARNE FRESQUINHA")["realce"] == 0
    assert T.realce_da_tela("SAL DE ERVAS") == {"realce": "tudo"} == T.realce_da_tela("CHURRASCO")
    partes = T.realce_da_tela("DIRETO PRO FORNO")["texto"].split("|")
    assert len(partes) == 2 and not any(S.solta(x) for x in partes) and not S.solta(partes[0].split()[-1])


# ---------------------------------------------------------------- a página
def test_nome_da_loja_e_do_produto_nunca_em_duas_paginas():
    edl = _edl(_fala("você só encontra essa carne boa no Mercado Boa Feira e leva também a costela Ribeirão pra sua casa hoje mesmo"))
    OV.arrumar_palavras(edl)
    pags = _paginas(edl)
    assert any("Mercado Boa Feira" in x for x in pags) and any("costela Ribeirão" in x for x in pags)
    assert " ".join(pags) == " ".join(w[2] for w in edl["legendas"]["palavras"])          # nada some, nada muda de ordem
    assert all(2 <= len(x.split()) <= 6 for x in pags), pags
    cor = [w["p"] for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"] if w.get("cor")]
    assert {"Mercado", "Boa", "Feira", "costela", "Ribeirão"} <= set(cor) and "no" not in cor


def test_a_frase_nao_e_cortada_onde_as_palavras_andam_juntas():
    pags = [" ".join(w[2] for w in g) for g in S.paginas_de_fala(_fala("aqui tem as melhores opções da cidade e uma carne muito boa pra grelhar O molho aqui é simples Nós temos tudo"))]
    junto = " | ".join(pags)
    for partido in ("melhores | opções", "muito | boa", "as | melhores", "uma | carne", "é | simples"):
        assert partido not in junto, junto
    assert any(x.startswith("O molho") for x in pags) and any(x.startswith("Nós temos") for x in pags), junto
    # a pausa e o fim de frase mandam; a palavra que é a fala inteira fica
    assert [[w[2] for w in g] for g in S.paginas_de_fala(_fala("bom dia") + _fala("sucesso", 3.0))] == [["bom", "dia"], ["sucesso"]]
    assert S.paginas_de_fala([]) == []


def test_menos_palavras_no_plano_apertado_e_a_quebra_do_cartao():
    pal = _fala("temos carne fresca pra churrasco com molho da casa")
    assert max(len(g) for g in S.paginas_de_fala(pal, por_de=lambda t: 2)) == 2
    assert len(S.paginas_de_fala(pal, quebras={4})[0]) <= 4
    assert any(sum(len(x) for x in S.paginas_de_fala(pal, quebras={4})[:n]) == 4 for n in range(1, 4))


def test_a_palavra_aparece_quando_e_dita():
    edl = _edl(_fala("temos carne fresca pra churrasco com molho da casa", passo=0.42, dita=0.36))
    OV.arrumar_palavras(edl)
    dito = {w[2]: (w[0], w[1]) for w in edl["legendas"]["palavras"]}
    fim = 0.0
    for c in OV.camadas_legenda(edl):
        ws = c["props"]["palavras"]
        assert c["de"] >= fim - 1e-6
        fim = c["ate"]
        assert len(ws) == 1 or ws[1]["i"] <= ws[0]["i"] + 1e-6 or ws[1]["i"] - ws[0]["i"] > 0.3       # a página abre com duas, ou a pausa separa
        for k, w in enumerate(ws):
            a, b = dito[w["p"]]
            assert a - OV.ABRE_ADIANTA - 1e-6 <= w["i"] <= min(b, a + OV.ABRE_ESPERA) + 1e-6, (w, a, b)
            assert k < 2 or w["i"] == round(a, 3)


@pytest.mark.parametrize("campo", ["vozes", "dialogo"])
def test_quem_fala_de_tras_da_camera_e_a_segunda_pessoa_tem_o_tom_dele(campo):
    pal = _fala("lança o molho pra gente") + _fala("o molho aqui é simples", 1.6)
    edl = _edl(pal, leg={campo: [[0.0, 1.55]]})
    OV.arrumar_palavras(edl)
    cs = OV.camadas_legenda(edl)
    for c in cs:
        v = {w.get("voz") for w in c["props"]["palavras"]}
        assert len(v) == 1 and (v == {2}) == (c["de"] < 1.5)
    assert cs[0]["props"]["corVoz2"] == "#BCE2FF"


# ---------------------------------------------------------------- a medida é a do navegador
def test_a_caixa_prevista_e_a_desenhada_com_a_letra_do_filme():
    from test_tipografia_medida import ERRO_MAX, _comp, _kit, _uniao
    edl = _edl(_fala("leva essa carne boa no Mercado Boa Feira e a costela pra você"), motion=_textos())
    OV.arrumar_palavras(edl)
    for k, m in enumerate(edl["motion"]):
        m["de"], m["ate"] = 6.0 + 1.5 * k, 7.4 + 1.5 * k
    RO.decidir_impacto(edl, {}, W, H)
    leg = OV.camadas_legenda({**edl, "duracao": 20.0, "motion": []})
    sel = {"gancho": ".mk-palavra", "rotulo": ".mk-chip", "palavra_tela": ".mk-pt-linha"}
    tempos = [[round(c["ate"] - 0.05, 3), f'[data-id="{c["id"]}"] .mk-leg'] for c in leg] + [[m["de"] + 0.9, f'[data-id="{m["id"]}"] {sel[m["modelo"]]}'] for m in edl["motion"]]
    out = _kit({"comp": _comp([*leg, *edl["motion"]], 20), "tempos": tempos})
    for c, q in zip(leg, out["quadros"]):
        (pg,), r = TC.layout_legenda(c), _uniao(q)
        p = _uniao(TC.posicionar(pg, c["props"]["y"]))
        assert len(q) == len(pg["rects"]) and abs((p[2] - p[0]) / (r[2] - r[0]) - 1) <= ERRO_MAX and abs(p[1] - r[1]) <= 6 and abs(p[3] - r[3]) <= 6, (p, r)
        assert r[0] >= TC.ZONA["esquerda"] and r[2] <= W - TC.ZONA["direita"]
    for m, q in zip(edl["motion"], out["quadros"][len(leg):]):
        r, p, folga = _uniao(q), TC.caixa_camada(m), 2 * TC.GANCHO_FOLGA if m["modelo"] == "gancho" else 0
        assert abs((p[2] - p[0] - folga) / (r[2] - r[0]) - 1) <= ERRO_MAX, (m["id"], p, r)
        assert abs((p[0] + p[2]) / 2 - (r[0] + r[2]) / 2) <= 6, (m["id"], p, r)


def test_a_conferencia_de_contraste_le_a_letra_e_nao_o_contorno_grosso():
    """Contorno de 9 px: as duas tintas a menos de 12 px uma da outra, e a régua não media nada, ou media o contorno contra a cena escura."""
    import numpy as np

    from motor.etapas.qa import legenda_contraste as LC
    ov, q = np.zeros((400, 900, 4), np.uint8), np.full((400, 900, 3), 30, np.uint8)
    for k, bgr in enumerate([(255, 255, 255), (2, 189, 253)] * 3):
        x = 60 + 130 * k
        ov[151:249, x - 9:x + 33] = (62, 34, 16, 255)
        ov[160:240, x:x + 24] = (*bgr, 255)
    q[ov[..., 3] > 0] = ov[..., :3][ov[..., 3] > 0]
    m = LC.contraste_no_quadro(ov, q)
    assert m and m["letra"] == [253, 189, 2] and m["fundo"] == [16, 34, 62] and m["razao"] > 9


def test_peca_de_cliente_sem_logo_leva_o_nome_dele_e_nunca_a_marca_da_casa():
    fecho = {"id": "f", "modelo": "fecho", "de": 3.0, "ate": 5.0, "props": {"cta": ["PASSE", "*NA LOJA*"]}}
    edl = {**_edl(_fala("temos carne fresca"), motion=[fecho]), "duracao": 5.0}
    c = next(x for x in OV.cena_do_edl(edl)["camadas"] if x["id"] == "f")
    assert c["props"]["casa"] is False and c["props"]["nome"] == LOJA["nome"]
    casa = copy.deepcopy(edl)
    casa["origem"]["marca"] = {"dona": "creat"}
    assert "casa" not in next(x for x in OV.cena_do_edl(casa)["camadas"] if x["id"] == "f")["props"]
    from test_tipografia_medida import _comp, _kit
    out = _kit({"comp": _comp([c], 5), "tempos": [[4.5, '[data-id="f"] img'], [4.5, '[data-id="f"] .mk-display']]})
    assert out["quadros"][0] == [] and len(out["quadros"][1]) >= 2          # nenhuma imagem; o nome e o convite escritos


def test_a_linha_entra_inteira_e_nunca_torta():
    """Palavra por palavra, o lugar das que faltavam ficava vazio e a linha aparecia encostada na esquerda («FAZER / SUA ____»)."""
    from test_tipografia_medida import _comp, _kit
    edl = _edl(_fala("vai fazer sua sopa com a costela e também um molho verde bem simples", passo=0.45, dita=0.4))
    OV.arrumar_palavras(edl)
    leg = OV.camadas_legenda({**edl, "duracao": 20.0, "motion": []})
    tempos = [[round(w["i"] + 0.3, 3), f'[data-id="{c["id"]}"] .mk-leg'] for c in leg for w in c["props"]["palavras"] if w["i"] + 0.3 < c["ate"]]
    out, fora = _kit({"comp": _comp(leg, 20), "tempos": tempos}), []
    meio = (TC.ZONA["esquerda"] + W - TC.ZONA["direita"]) / 2
    for (t, _), q in zip(tempos, out["quadros"]):
        linhas: dict = {}
        for r in q:
            linhas.setdefault(round((r[1] + r[3]) / 2 / 20), []).append(r)
        fora += [(t, round((min(r[0] for r in rs) + max(r[2] for r in rs)) / 2 - meio)) for rs in linhas.values()]
    assert len(fora) > 6 and all(abs(d) <= 14 for _, d in fora), fora


def test_a_coisa_seguinte_nao_e_a_marca_da_anterior_e_a_pausa_tirada_separa():
    pal = _fala("tem tempero pra churrasco Salzinho grosso ou molho")
    assert 4 not in OV.nomes_inteiros(_edl(pal), pal)                                                       # «churrasco Salzinho» não é um nome só
    pal = [[0.0, 0.3, "top", 0, 0], [0.7, 1.0, "jogou", 0, 0], [1.0, 1.5, "temperou", 0, 0]]
    edl = _edl(pal)
    edl["voz"] = [{"id": "a", "fonte": "C01", "t0": 0.0, "t1": 0.4, "s0": 5.0, "s1": 5.4}, {"id": "b", "fonte": "C01", "t0": 0.6, "t1": 1.6, "s0": 5.85, "s1": 6.85}]
    OV.arrumar_palavras(edl)
    assert [0.6, 2] in OV.marcas_de_sentido(edl)
    edl["origem"].pop("letra")                                                                              # o filme de antes: a mesma pausa não marcava
    assert [0.6, 2] not in OV.marcas_de_sentido(edl)


def test_a_palavrinha_gaguejada_e_escrita_uma_vez_e_a_enfase_fica():
    edl = _edl(_fala("essa é uma opção boa aí aí muito muito boa", passo=0.35, dita=0.3))
    OV.arrumar_palavras(edl)
    dito = " ".join(_paginas(edl)).lower().split()
    assert dito.count("aí") == 1 and dito.count("muito") == 2
    assert sum(w[2] == "aí" for w in edl["legendas"]["palavras"]) == 2                                      # a conferência da fala ainda vê as duas


def test_no_fecho_do_anuncio_a_linha_de_apoio_fica_no_eixo_do_convite():
    fecho = {"id": "f", "modelo": "fecho", "de": 3.0, "ate": 6.2, "props": {"cta": ["PASSE", "*NA LOJA*"], "apoio": "Da salada ao assado de domingo", "vende": True, "y": 0.65, "icone": False}}
    edl = {**_edl(_fala("temos carne fresca"), motion=[fecho]), "duracao": 6.2}
    OV.arrumar_palavras(edl)
    c = next(x for x in OV.cena_do_edl(edl)["camadas"] if x["id"] == "f")
    from test_tipografia_medida import _comp, _kit
    ap, cta = _kit({"comp": _comp([c], 7), "tempos": [[5.8, '[data-id="f"] .mk-apoio'], [5.8, '[data-id="f"] .mk-display .mk-palavra']]})["quadros"]
    assert len(ap) == 1 and abs((ap[0][0] + ap[0][2]) / 2 - W / 2) <= 1 and ap[0][0] >= TC.ZONA["esquerda"] and ap[0][2] <= W - TC.ZONA["direita"]
    assert ap[0][3] - ap[0][1] < 80 and cta                                                                 # uma linha só, sem quebrar


# ================================================================ quem pergunta atrás da câmera tem a cor dele
def _peca(i, t0, t1, fala, fonte):
    return {"id": f"v{i}", "fonte": fonte, "fala": fala, "s0": t0, "s1": t1, "t0": t0, "t1": t1}


def _dita(i, t0, t1, voz):
    return {"id": i, "t0": t0, "t1": t1, "voz": voz}


def test_so_quem_pergunta_muda_de_cor_e_os_dois_apresentadores_ficam_iguais():
    from motor.etapas.legenda_ouvido import segunda_voz
    falas = {"C1": [_dita("a", 0, 10, "A"), _dita("p", 10, 12, "B")], "C2": [_dita("b", 0, 9, "B"), _dita("q", 9, 11, "A"), _dita("r", 11, 12, None)]}
    voz = [_peca(0, 0, 6, "a", "C1"), _peca(1, 6, 8, "p", "C1"), _peca(2, 8, 14, "b", "C2"), _peca(3, 14, 15, "q", "C2"), _peca(4, 15, 16, "q", "C2"),
           _peca(5, 16, 17, "r", "C2")]
    assert segunda_voz(voz, falas) == [[6, 8], [14, 16]]


def test_dois_na_mesma_cena_ou_sem_assinatura_de_voz_uma_cor_so():
    from motor.etapas.legenda_ouvido import segunda_voz
    voz = [_peca(0, 0, 5, "a", "C1"), _peca(1, 5, 9, "b", "C1")]
    assert segunda_voz(voz, {"C1": [_dita("a", 0, 5, "A"), _dita("b", 5, 9, "B")]}) == []
    assert segunda_voz(voz, {"C1": [_dita("a", 0, 5, None), _dita("b", 5, 9, None)]}) == [] and segunda_voz(voz, {}) == [] and segunda_voz([], {}) == []


def test_a_marca_da_segunda_voz_anda_com_o_tempo_do_filme():
    from motor.etapas import mudancas
    import inspect
    from motor.etapas import conserto_local
    from motor.etapas.montagem import cortes
    from motor.ferramentas import aparar
    from motor.cerebro import edl_fixo
    for m in (mudancas, conserto_local, cortes, aparar, edl_fixo):
        assert '"dialogo"' in inspect.getsource(m), m.__name__
