"""Elementos na tela (22/12/2026): emoji, seta, destaque, foto flutuante, adesivo e ícone de traço.

Antes: o editor só punha texto e cartão (diagnóstico do filme do açougue: «emoji, adesivo e seta: não existem»). Agora a direção
cita `blocos[].elementos` e motor/etapas/elementos.py põe a camada do kit na palavra dita, fora do rosto, da legenda e dos
textos, com limite de ritmo; o que não cabe vira aviso. Sem rede e sem API; os testes de Chromium pulam sem o kit instalado."""
import copy
import json
import pathlib
import re
import shutil
import subprocess
import sys
import types

import numpy as np
import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import camadas as CAM
from motor.etapas import catalogo, resolvedor
from motor.etapas import elementos as E
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import texto_caixas as TC
from motor.memoria.loja import Loja

REPO = pathlib.Path(__file__).resolve().parents[3]
KIT = REPO / "packages" / "kit"
GARRAFA = KIT / "assets" / "amostras" / "produto_garrafa.png"
sys.path.insert(0, str(REPO / "packages" / "schemas" / "py"))


# ---------------------------------------------------------------- filme sintético: 60 s, uma palavra «alvoNN» a cada segundo
def filme(dur=60.0, **mais):
    pal = [[float(t), t + 0.4, f"alvo{t:02d}", 0] for t in range(1, int(dur) - 2)]
    return {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "motion": [], "sfx": [], "origem": {},
            "blocos": [{"id": "B1", "t0": 0.0, "t1": dur}], "legendas": {"modelo": "legenda", "y": 0.7, "palavras": pal},
            "planos": [{"id": "P0", "t0": 0.0, "t1": dur, "fonte": "C01", "s0": 0.0}],
            "voz": [{"t0": 0.0, "t1": dur, "fonte": "C01"}], "fontes": {"C01": {"chave": "x.mov"}}, **mais}


def dire(*its):
    return {"blocos": [{"id": "B1", "elementos": list(its)}]}


def emoji(t, o_que="carne", tipo="icone_linha", **k):
    """Um elemento simples (figura desenhada) na palavra do segundo `t`."""
    return {"tipo": tipo, "o_que": o_que, "na_palavra": f"alvo{t:02d}", **k}


def elems(edl):
    return [m for m in edl["motion"] if m["modelo"] in E.TIPOS]


def frac(m):
    c = TC.caixa_elemento(m)
    return (c[0] / 1080, c[1] / 1920, c[2] / 1080, c[3] / 1920)


# ================================================================ palavra, som e âncora
def test_entra_na_palavra_dita_com_o_som_do_tipo():
    edl = filme()
    assert E.elementos_no_edl(dire(emoji(10), {"tipo": "foto_flutuante", "o_que": str(GARRAFA), "na_palavra": "alvo20", "lado": "direita"},
                                   {"tipo": "seta", "na_palavra": "alvo30", "ponto": [0.2, 0.58]}), edl, rostos=lambda t: []) == []
    a, b, c = elems(edl)
    assert [a["de"], b["de"], c["de"]] == [9.9, 19.9, 29.9]                       # palavra - 0,1 s
    assert a["ancora"] == {"na_palavra": "alvo10", "t_palavra": 10.0, "achou": True}
    assert a["props"]["imagem"] == "assets/elementos/icones/meat.svg"
    assert [(s["t"], s["som"]) for s in edl["sfx"]] == [(9.9, "risco"), (19.9, "whoosh_curto"), (29.9, "risco")]
    assert b["props"]["x"] > 0.5 and b["props"]["lado"] == "direita"              # entra pela borda do lado dela


def test_palavra_que_a_fala_nao_tem_sai_com_aviso_e_o_filme_fica_igual():
    edl = filme()
    antes = json.dumps(edl, sort_keys=True)
    av = E.elementos_no_edl(dire({"tipo": "emoji", "o_que": "carne", "na_palavra": "helicóptero"}), edl)
    assert json.dumps(edl, sort_keys=True) == antes
    assert len(av) == 1 and "não foi achada na fala" in av[0]


def test_direcao_sem_elementos_nao_muda_nada():
    edl = filme()
    antes = json.dumps(edl, sort_keys=True)
    assert E.elementos_no_edl({"blocos": [{"id": "B1"}, {"id": "B2", "elementos": []}]}, edl) == []
    assert json.dumps(edl, sort_keys=True) == antes and E.instantes(edl) == [] and E.encaixar_no_rosto(edl, {}) == []


# ================================================================ lugar: rosto, legenda, textos, zona segura
@pytest.mark.parametrize("rosto", [(0.35, 0.2, 0.62, 0.42), (0.1, 0.25, 0.4, 0.45), (0.55, 0.3, 0.85, 0.52)])
@pytest.mark.parametrize("item", [emoji(10, tamanho="grande"), {"tipo": "adesivo", "o_que": str(GARRAFA), "na_palavra": "alvo10"}, emoji(10, tipo="coracao"),
                                  {"tipo": "texto_balcao", "texto": "direto do balcão", "na_palavra": "alvo10"},
                                  {"tipo": "lista", "na_palavra": "alvo10", "itens": [{"texto": "picanha", "na_palavra": "alvo10"},
                                                                                      {"texto": "maçã de peito", "na_palavra": "alvo12"}]},
                                  {"tipo": "icone_linha", "o_que": "entrega", "na_palavra": "alvo10"},
                                  {"tipo": "foto_flutuante", "o_que": str(GARRAFA), "na_palavra": "alvo10", "tamanho": "pequeno"},
                                  {"tipo": "seta", "na_palavra": "alvo10", "ponto": [0.5, 0.6]}])
def test_nunca_cobre_rosto_legenda_nem_sai_da_zona_segura(rosto, item):
    edl = filme()
    avisos = E.elementos_no_edl(dire(item), edl, rostos=lambda t: [rosto])
    if item["tipo"] == "lista" and not elems(edl):                                # 23/12: sem espaço para a letra da legenda ela não entra
        assert "nenhum lugar livre" in avisos[-1] and edl["sfx"] == []
        return
    [m] = elems(edl)
    cabeca = E._cabeca((rosto[0] * 1080, rosto[1] * 1920, rosto[2] * 1080, rosto[3] * 1920), 1080, 1920)
    leg = CAM._faixa_legenda(edl, m["de"], m["ate"])
    for c in TC.caixas_elemento(m):
        assert CAM._cruza(c, cabeca) == 0
        assert c[3] / 1920 <= leg[0] + 1e-6 or c[1] / 1920 >= leg[1] - 1e-6
        assert c[0] >= 59 and c[1] >= 284 and c[2] <= 961 and c[3] <= 1481


def test_sem_rosto_medido_vale_a_zona_de_quem_fala():
    edl = filme()
    E.elementos_no_edl(dire(emoji(10)), edl, rostos=lambda t: None)               # a análise não mediu perto dali
    [m] = elems(edl)
    assert CAM._cruza(frac(m), CAM.ROSTO_PADRAO) == 0


def test_lado_pedido_e_encostado_em_quem_fala():
    rosto = (0.38, 0.22, 0.6, 0.4)
    for lado in ("esquerda", "direita"):
        edl = filme()
        E.elementos_no_edl(dire(emoji(10, lado=lado)), edl, rostos=lambda t: [rosto])
        c = frac(elems(edl)[0])
        assert (c[2] < rosto[0]) if lado == "esquerda" else (c[0] > rosto[2])
        assert c[1] < rosto[3] and c[3] > rosto[1]                                # na altura da cabeça, não solto no canto


def test_nao_bate_em_rotulo_chip_nem_titulo():
    rot = {"id": "r", "modelo": "rotulo", "de": 9.0, "ate": 12.0, "props": {"titulo": "AÇOUGUE SUPER", "x": 60, "y": 330}}
    gan = {"id": "gancho", "modelo": "gancho", "de": 19.0, "ate": 22.0, "props": {"linhas": ["CARNE DE", "PRIMEIRA"], "y": 0.3}}
    edl = filme(motion=[rot, gan])
    E.elementos_no_edl(dire(emoji(10, lado="esquerda"), emoji(20)), edl, rostos=lambda t: [])
    a, b = elems(edl)
    assert not TC.sobrepoe(TC.caixa_elemento(a), TC.caixa_rotulo(rot["props"]), tol=0)
    assert not TC.sobrepoe(TC.caixa_elemento(b), TC.caixa_gancho(gan["props"]), tol=0)
    assert CAM.colisoes(edl) == []                                                # a grade de camadas também conhece a caixa


def test_cartao_de_tela_cheia_e_efeito_assinatura_barram():
    edl = filme(motion=[{"id": "c", "modelo": "cartao_numero", "de": 9.5, "ate": 11, "props": {}}],
                efeitos=[{"id": "ef", "tipo": "texto_objeto", "de": 20.0, "ate": 22.0}])
    av = E.elementos_no_edl(dire(emoji(10), emoji(20), emoji(30)), edl, rostos=lambda t: [])
    assert [m["de"] for m in elems(edl)] == [29.9] and sum("ocupada" in a for a in av) == 2


# ================================================================ ritmo
def test_um_por_vez_com_tres_segundos_entre_um_e_outro():
    edl = filme()
    av = E.elementos_no_edl(dire(*(emoji(t, dur=4) for t in (10, 12, 13, 15))), edl, rostos=lambda t: [])
    ms = elems(edl)
    assert [m["de"] for m in ms] == [9.9, 14.9] and ms[0]["ate"] <= ms[1]["de"]
    assert sum("elemento anterior" in a for a in av) == 2


def test_no_maximo_dez_por_minuto_e_o_respiro_fica_por_igual():
    edl = filme()
    av = E.elementos_no_edl({"blocos": [{"id": "B1", "elementos": [emoji(t) for t in range(3, 57, 3)]}]}, edl, rostos=lambda t: [])
    des = [m["de"] for m in elems(edl)]
    assert len(des) == 10 and sum("passa de 10 elementos" in a for a in av) == 8
    assert des[0] < 10 and des[-1] > 45                                           # não corta o fim do filme inteiro
    curto = filme(dur=15.0)
    E.elementos_no_edl(dire(*(emoji(t) for t in (2, 6, 10))), curto, rostos=lambda t: [])
    assert len(elems(curto)) == 2


def test_seta_e_destaque_acabam_no_corte_e_tudo_acaba_antes_do_fecho():
    edl = filme(motion=[{"id": "fecho", "modelo": "fecho", "de": 56.5, "ate": 60.0, "props": {}}])
    edl["planos"] = [{"id": "P0", "t0": 0, "t1": 31.0, "fonte": "C01", "s0": 0}, {"id": "P1", "t0": 31.0, "t1": 60, "fonte": "C01", "s0": 31}]
    av = E.elementos_no_edl(dire({"tipo": "destaque", "o_que": "circulo", "na_palavra": "alvo30", "ponto": [0.4, 0.4], "dur": 3},
                                 emoji(56, dur=3)), edl, rostos=lambda t: [])
    [d] = elems(edl)
    assert d["ate"] == 31.0 and d["props"]["forma"] == "circulo"
    assert any("fecho" in a for a in av)


# ================================================================ o que é: acervo, linguagem séria, cor da marca, falhas
@pytest.mark.parametrize("q,ide", [("carne", "carne"), ("contra-filé", "carne"), ("Carnes", "carne"), ("promoções", "etiqueta"), ("🔥", "fogo"),
                                   ("família", "familia"), ("Ceia de Natal", "arvore_natal"), ("carinho", "coracao"), ("carrinho", "carrinho"),
                                   ("abracadabra", None)])
def test_palavra_em_portugues_acha_o_emoji(q, ide):
    assert E.achar_figura(q) == ide


def test_linguagem_seria_troca_emoji_por_icone_de_traco():
    edl = filme()
    av = E.elementos_no_edl(dire(emoji(10, "dinheiro", "emoji"), emoji(20, "gargalhada", "emoji")), edl, rostos=lambda t: [], seria=True, emoji_ok=True)
    [m] = elems(edl)
    assert m["modelo"] == "icone_linha" and m["props"]["imagem"].startswith("assets/elementos/icones/")
    assert any("ícone de traço" in a for a in av) and any("linguagem séria não usa emoji" in a and "saiu" in a for a in av)


def test_cor_da_marca_no_traco_e_branco_sem_marca_cadastrada():
    for cor, esperado in (("#0B8F3C", "#0B8F3C"), (None, "#FFFFFF")):
        edl = filme()
        E.elementos_no_edl(dire({"tipo": "seta", "na_palavra": "alvo10", "ponto": [0.5, 0.5]}), edl, rostos=lambda t: [], cor=cor, cliente=True)
        assert elems(edl)[0]["props"]["cor"] == esperado
        assert E.VERMELHO_CASA not in json.dumps(edl)                             # peça de cliente nunca leva o vermelho da casa


def test_recado_com_a_casa_nao_entra_em_peca_de_cliente():
    edl = filme()
    it = {"tipo": "foto_flutuante", "o_que": str(GARRAFA), "na_palavra": "alvo10", "texto": "by creat.MTT"}
    E.elementos_no_edl(dire(it), edl, rostos=lambda t: [], cliente=True)
    assert "texto" not in elems(edl)[0]["props"]


@pytest.mark.parametrize("item,motivo", [
    ({"tipo": "seta", "na_palavra": "alvo10"}, "sem `ponto`"),
    ({"tipo": "destaque", "o_que": "circulo", "na_palavra": "alvo10", "ponto": [0.5, 0.3]}, "rosto"),
    ({"tipo": "foto_flutuante", "o_que": "/nao/existe.png", "na_palavra": "alvo10"}, "não está no projeto"),
    ({"tipo": "foto_flutuante", "o_que": "M99.9", "na_palavra": "alvo10"}, "não existe no catálogo"),
    ({"tipo": "holograma", "o_que": "x", "na_palavra": "alvo10"}, "tipo que não existe"),
    ({"tipo": "coracao"}, "na_palavra"), ("torto", "")])
def test_falha_vira_aviso_e_os_outros_entram(item, motivo):
    edl = filme()
    av = E.elementos_no_edl(dire(item, emoji(20)), edl, rostos=lambda t: [(0.35, 0.2, 0.65, 0.42)])
    assert [m["modelo"] for m in elems(edl)] == ["icone_linha"] and len(av) == 1 and motivo in av[0] and "saiu" in av[0]


def test_foto_acha_o_momento_do_catalogo_pela_palavra():
    cat = {"clipes": [{"id": "C03", "momentos": [{"id": "M03.1", "tipo": "outro", "nota": 5, "desc": "cliente fala de contra filé"},
                                                 {"id": "M03.2", "tipo": "produto", "nota": 3, "desc": "Câmera mostra Contra Filé na bancada"}]}]}
    edl = filme()
    av = E.elementos_no_edl(dire({"tipo": "foto_flutuante", "o_que": "contra-filé", "na_palavra": "alvo10"}), edl, rostos=lambda t: [], catalogo=cat,
                            momento=lambda m: {"fonte": "C03", "t0": 8.0, "t1": 15.0} if m == "M03.2" else None)
    assert elems(edl)[0]["props"]["quadro"] == {"fonte": "C03", "t0": 8.0, "t1": 15.0} and "M03.2" in av[0]


# ================================================================ receita do filme do açougue (22/12): desenho, hierarquia, cores
def test_emoji_so_com_a_linguagem_que_pede_e_no_maximo_dois():
    its = (emoji(10, "amor", "emoji"), emoji(20, "fogo", "emoji"), emoji(30, "gargalhada", "emoji"), emoji(40, "peru", "adesivo"))
    edl = filme()
    av = E.elementos_no_edl(dire(*its), edl, rostos=lambda t: [])
    assert [m["modelo"] for m in elems(edl)][:2] == ["coracao", "icone_linha"]
    assert "emojis/" not in json.dumps(edl) and sum("não pede emoji" in a for a in av) == 4
    leve = filme()
    av = E.elementos_no_edl(dire(emoji(10, "amor", "emoji"), emoji(20, "fogo", "emoji"), emoji(30, "festa", "emoji")), leve, rostos=lambda t: [], emoji_ok=True)
    assert [m["modelo"] for m in elems(leve)] == ["emoji", "emoji"] and any("passa de 2 emojis" in a for a in av)


def _dois_blocos(a, b, **mais):
    d = {"blocos": [{"id": "B1", "intensidade": 3, "elementos": a}, {"id": "B2", "intensidade": 5, "elementos": b}], **mais}
    return d, filme(blocos=[{"id": "B1", "t0": 0.0, "t1": 30.0}, {"id": "B2", "t0": 30.0, "t1": 60.0}])


def test_um_grande_por_ideia_e_nenhum_onde_ja_ha_palavra_grande():
    d, edl = _dois_blocos([emoji(5, tamanho="grande"), emoji(15, tamanho="grande")], [emoji(40, tamanho="grande")])
    edl["motion"] = [{"id": "p", "modelo": "palavra_tela", "de": 50.0, "ate": 51.0, "props": {"texto": "MACIA"}}]
    av = E.elementos_no_edl(d, edl, rostos=lambda t: [])
    g, m = E.TAMANHOS["icone_linha"][2], E.TAMANHOS["icone_linha"][1]
    assert [x["props"]["tamanho"] for x in elems(edl)] == [g, m, m]
    assert sum("já tem um elemento grande" in a for a in av) == 2


def test_um_auge_so_no_bloco_mais_forte_com_a_cor_e_o_contorno_dele():
    pal = {"cor": "#FDBD02", "contorno": "#10223E", "auge": "#D61E28"}                      # as cores que o dono deu
    d, edl = _dois_blocos([emoji(5, tipo="coracao", auge=True)], [emoji(40, tipo="coracao", auge=True)], paleta_elementos=pal)
    av = E.elementos_no_edl(d, edl, rostos=lambda t: [], cor="#0B8F3C", cliente=True)
    a, b = elems(edl)
    assert (a["props"]["cor"], a["props"]["contorno"]) == ("#FDBD02", "#10223E")            # amarelo com azul-escuro
    assert (b["props"]["cor"], b["props"]["contorno"]) == ("#D61E28", "#FFFFFF")            # vermelho com branco só no auge
    assert b["props"]["tamanho"] > a["props"]["tamanho"] and sum("um auge gráfico só" in x for x in av) == 1


def test_quem_esta_perto_do_auge_cede_e_o_auge_fica():
    edl = filme()
    av = E.elementos_no_edl(dire(emoji(10), emoji(18), {"tipo": "mascara_coracao", "na_palavra": "alvo20"}, emoji(22)), edl,
                            rostos=lambda t: [(0.4, 0.25, 0.6, 0.4)])
    assert [m["modelo"] for m in elems(edl)] == ["icone_linha", "mascara_coracao"]
    assert sum("perto do auge" in a for a in av) == 2


def test_mascara_de_coracao_cerca_a_cabeca_e_segue_o_rosto_medido():
    rosto = (0.4, 0.25, 0.62, 0.42)
    edl = filme()
    assert E.elementos_no_edl(dire({"tipo": "mascara_coracao", "na_palavra": "alvo10"}), edl, rostos=lambda t: [rosto]) == []
    [m] = elems(edl)

    def cerca(p, r):
        w, cx, cy = p["tamanho"] * 1080, p["x"] * 1080, p["y"] * 1920
        c = E._cabeca((r[0] * 1080, r[1] * 1920, r[2] * 1080, r[3] * 1920), 1080, 1920)
        m, q = (c[0] + c[2]) / 2, 0.3 * (c[2] - c[0])
        for x, y in ((c[0], (c[1] + c[3]) / 2), (c[2], (c[1] + c[3]) / 2), (m - q, c[3]), (m + q, c[3])):      # têmporas e queixo
            t = np.linspace(0, 2 * np.pi, 400)                                    # a mesma curva do kit (elementos_comum.coracao)
            px = cx + w * np.sign(np.sin(t)) * np.abs(np.sin(t)) ** np.where(np.cos(t) < 0, 2, 2.5) / 2
            py = cy + 0.92 * w * (-(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)) / 29.5 - 0.07)
            import cv2
            assert cv2.pointPolygonTest(np.stack([px, py], 1).astype(np.float32), (float(x), float(y)), False) > 0
        assert cy - 0.22 * w <= c[1]                                              # a covinha não entra no cabelo
    cerca(m["props"], rosto)
    novo = (0.5, 0.35, 0.74, 0.54)
    px = tuple(v * k for v, k in zip(novo, (1080, 1920, 1080, 1920)))
    assert E.encaixar_no_rosto(edl, {t: [px] for t in E.instantes(edl)})[0]["como"] == "mudou de lugar"
    cerca(m["props"], novo)
    com_texto = filme(motion=[{"id": "p", "modelo": "palavra_tela", "de": 9.0, "ate": 12.0, "props": {"texto": "MACIA"}}])
    av = E.elementos_no_edl(dire({"tipo": "mascara_coracao", "na_palavra": "alvo10"}), com_texto, rostos=lambda t: [rosto])
    assert elems(com_texto) == [] and "há texto no ar" in av[0]


def test_lista_entra_item_a_item_na_palavra_e_so_com_o_que_foi_dito():
    edl = filme()
    its = [{"texto": "picanha", "na_palavra": "alvo10"}, {"texto": "maçã", "na_palavra": "alvo12"}, {"texto": "R$ 777", "na_palavra": "alvo13"},
           {"texto": "alcatra", "na_palavra": "helicóptero"}, {"texto": "fraldinha", "na_palavra": "alvo14"}]
    av = E.elementos_no_edl(dire({"tipo": "lista_mao", "na_palavra": "alvo10", "itens": its}), edl, rostos=lambda t: [])
    [m] = elems(edl)
    assert [(i["texto"], i["i"]) for i in m["props"]["itens"]] == [("picanha", 9.9), ("maçã", 11.9), ("fraldinha", 13.9)]
    assert [s["t"] for s in edl["sfx"]] == [9.9, 11.9, 13.9] and m["ate"] >= 13.9 + 1.5
    assert len(av) == 2 and "R$ 777" in av[0]                                      # preço que a fala não diz não vai para a tela
    tudo = (40.0, 300.0, 1040.0, 1300.0)
    E.encaixar_no_rosto(edl, {t: [tudo] for t in E.instantes(edl)})
    assert elems(edl) == [] and edl["sfx"] == []                                  # saiu com todos os riscos dela


def _enumera(frase, *itens):
    edl = filme()
    edl["legendas"]["palavras"] = [[10.0 + 0.5 * k, 10.4 + 0.5 * k, w, 0] for k, w in enumerate(frase.split())]
    av = E.elementos_no_edl(dire({"tipo": "lista", "na_palavra": itens[0], "itens": [{"texto": x} for x in itens]}), edl, rostos=lambda t: [])
    return elems(edl), av


def test_lista_nasce_na_letra_da_legenda():
    assert E.MINIMO["lista_mao"] == round(OV.CINETICA_PISO_TAMANHO / TC.W_PADRAO, 4)
    [m], _ = _enumera("tem picanha alcatra e fraldinha", "picanha", "alcatra", "fraldinha")
    assert OV.lista_se_le(m)


@pytest.mark.parametrize("frase, itens", [
    ("sem taxa, sem juros e sem entrada", ("taxa", "juros", "entrada")),
    ("aqui não tem fila nem demora", ("fila", "demora")),
    ("tem picanha alcatra não só fraldinha", ("picanha", "alcatra")),
])
def test_fala_negada_nao_vira_lista_com_marca_de_certo(frase, itens):
    ms, av = _enumera(frase, *itens)
    assert ms == [] and "a fala nega" in av[-1]
    assert len(_enumera("sem demora aqui você leva picanha alcatra, não perca", "picanha", "alcatra")[0]) == 1      # nega outra coisa: a lista fica
    assert len(_enumera("Não perca! Picanha, linguiça e carvão", "picanha", "linguiça")[0]) == 1             # a negação é da frase de antes
    assert len(_enumera("nada mais. Picanha, linguiça e carvão", "picanha", "linguiça")[0]) == 1


def test_a_lista_do_filme_de_antes_continua_na_letra_que_foi_aprovada():
    item = {"tipo": "lista", "na_palavra": "alvo10", "itens": [{"texto": "alvo10"}, {"texto": "alvo11"}]}
    corpo = {}
    for hoje in (True, False):
        edl = filme()
        E.elementos_no_edl(dire(item), edl, rostos=lambda t: [], cena_hoje=hoje)
        corpo[hoje] = elems(edl)[0]["props"]["corpo"]
    assert corpo[False] == E.LISTA_DE_ANTES[1] == 0.074 and corpo[True] == E.MINIMO["lista_mao"]


def test_texto_sai_de_tras_da_borda_apontada_e_desenha_a_borda_quando_ninguem_apontou():
    edl = filme()
    E.elementos_no_edl(dire({"tipo": "texto_balcao", "texto": "contra-filé macio", "na_palavra": "alvo10", "ponto": [0.5, 0.6]},
                            {"tipo": "texto_balcao", "texto": "picanha", "na_palavra": "alvo20"}), edl, rostos=lambda t: [(0.4, 0.2, 0.6, 0.35)])
    a, b = elems(edl)
    assert a["props"]["y"] == 0.6 and "borda" not in a["props"] and len(a["props"]["linhas"]) == 2
    assert b["props"]["borda"] is True and b["props"]["linhas"] == ["picanha"]


# ================================================================ rosto da análise e rosto medido na montagem
def test_rosto_da_analise_vai_para_a_tela_pela_janela_do_plano():
    edl = filme()
    edl["planos"][0]["enquadre"] = [[0, 2.0, 0.5, 0.25], [1, 2.0, 0.5, 0.25]]      # zoom 2x no quarto de cima
    r = E.rostos_da_analise(edl, lambda fid: (1080, 1920, [{"t": 10.0, "caixas": [[0.4, 0.2, 0.2, 0.1]]}, {"t": 40.0, "caixas": []}]))
    [c] = r(10.2)
    assert c == pytest.approx((0.3, 0.4, 0.7, 0.6), abs=1e-6)                      # a mesma conta de rostos.janela_plano
    assert r(20.0) is None and r(40.0) == []                                       # longe de medida: não sabe; medido vazio: sem rosto


def _montado(modelo_leg="legenda"):
    edl = filme()
    E.elementos_no_edl(dire(emoji(10, lado="esquerda")), edl, rostos=lambda t: [(0.45, 0.25, 0.7, 0.42)])
    return edl, elems(edl)[0]


def test_na_montagem_o_rosto_medido_manda_o_elemento_mudar_de_lugar():
    edl, m = _montado()
    antes = dict(m["props"])
    c = TC.caixa_elemento(m)
    em_cima = (c[0] + 20, c[1], c[2] + 60, c[3])                                    # a pessoa andou para cima do emoji
    assert E.encaixar_no_rosto(edl, {t: [em_cima] for t in E.instantes(edl)}) == [{"id": m["id"], "como": "mudou de lugar"}]
    assert m["props"]["x"] != antes["x"] and CAM._cruza(TC.caixa_elemento(m), E._cabeca(em_cima, 1080, 1920)) == 0
    assert E.encaixar_no_rosto(edl, {t: [em_cima] for t in E.instantes(edl)}) == []  # de novo: nada muda


def test_na_montagem_sem_lugar_sai_com_o_som_e_avisa():
    edl, m = _montado()
    assert len(edl["sfx"]) == 1
    tudo = (40.0, 300.0, 1040.0, 1300.0)
    assert E.encaixar_no_rosto(edl, {t: [tudo] for t in E.instantes(edl)}) == [{"id": m["id"], "como": "saiu"}]
    assert elems(edl) == [] and edl["sfx"] == [] and "saiu na montagem" in edl["origem"]["avisos"][0]


def test_passo_dos_rostos_mede_no_elemento_e_encaixa():
    """O passo de verdade (rostos.encaixar), com um detector que vê o rosto em cima do emoji."""
    edl, m = _montado()
    c = TC.caixa_elemento(m)
    cx = [c[0] / 1080, c[1] / 1920, (c[2] - c[0]) / 1080, (c[3] - c[1]) / 1920, 0.9]
    det = types.SimpleNamespace(nome="falso", detectar=lambda q: [cx])
    edl["planos"][0]["enquadre"] = [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]
    edl["legendas"]["palavras"] = edl["legendas"]["palavras"][:14]
    rel = RO.encaixar(edl, None, detector=det, ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    assert rel["elementos"][0]["id"] == m["id"]
    assert RO.encaixar(edl, None, detector=det, ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)["pulado"]


def test_cena_do_overlay_confere_a_imagem_e_tira_o_quadro_do_video(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    from motor.etapas.montagem.comum import Fontes
    vid = tmp_path / "c.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3:r=30", "-pix_fmt", "yuv420p", str(vid)], check=True)
    edl = filme()
    edl["fontes"] = {"C01": {"chave": str(vid)}}
    E.elementos_no_edl(dire({"tipo": "foto_flutuante", "o_que": "M01.1", "na_palavra": "alvo10"}, emoji(20),
                            {"tipo": "adesivo", "o_que": "entrada/p/sumiu.png", "na_palavra": "alvo30"}), edl, rostos=lambda t: [],
                       momento=lambda m: {"fonte": "C01", "t0": 0.5, "t1": 2.5})
    assert len(elems(edl)) == 3
    edl_antes = copy.deepcopy(edl["motion"])
    cena = OV.cena_do_edl(edl, Fontes(edl, dados=tmp_path))
    foto, emo = [c for c in cena["camadas"] if c["modelo"] in E.TIPOS]
    img = pathlib.Path(foto["props"]["imagem"].removeprefix("/@abs"))
    assert img.suffix == ".png" and img.stat().st_size > 1000 and "quadro" not in foto["props"]
    assert emo["props"]["imagem"] == "assets/elementos/icones/meat.svg"
    assert any("sumiu.png" in a and "saiu" in a for a in edl["origem"]["avisos"])
    assert edl["motion"] == edl_antes                                              # o EDL guardado não muda


# ================================================================ resolvedor, contrato e prompt
@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _edl(base, d):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())


def _dir(linguagem="bastidor_vivo", elementos=None):
    d = direcao()
    d["linguagem"] = linguagem
    d["vel_fala"] = 1.0
    d["blocos"][1]["texto_tela"] = []
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    if elementos:
        d["blocos"][1]["elementos"] = elementos
    return d


def test_resolvedor_liga_a_direcao_ao_edl_e_o_contrato_aceita(base):
    import validar
    its = [{"tipo": "emoji", "o_que": "robô", "na_palavra": "automação", "tamanho": "pequeno"}]
    d = _dir(elementos=its)
    assert [e for e in validar.erros("direcao", d) if "elementos" in e] == []
    ruim = _dir(elementos=[{**its[0], "tipo": "holograma"}])
    assert any("elementos" in e for e in validar.erros("direcao", ruim))
    edl = _edl(base, d)
    [m] = elems(edl)
    t = next(w for w in edl["legendas"]["palavras"] if w[2] == "automação")[0]
    assert m["de"] == pytest.approx(t - 0.1, abs=2e-3)
    assert m["modelo"] == "icone_linha" and m["props"]["imagem"].endswith("robot.svg")      # bastidor não pede emoji: vira desenho
    assert elems(_edl(base, _dir("vlog_leve", its)))[0]["modelo"] == "emoji"                # a linguagem leve pede
    assert validar.erros("edl", {k: edl[k] for k in edl}) == [] or not any("motion" in e or "sfx" in e for e in validar.erros("edl", edl))
    assert elems(_edl(base, _dir("cinema_documental", its)))[0]["modelo"] == "icone_linha"


def test_resolvedor_sem_elementos_sai_igual_e_erro_no_modulo_vira_aviso(base, monkeypatch):
    igual = _edl(base, _dir())

    def quebra(*a, **k):
        raise RuntimeError("bum")
    monkeypatch.setattr(E, "do_resolvedor", quebra)
    com_erro = _edl(base, _dir())
    assert any("elementos na tela ficaram de fora" in a for a in com_erro["origem"]["avisos"])
    for e in (igual, com_erro):
        e["origem"].pop("avisos")
        e["qa"].pop("riscos")                                                     # a mesma lista de avisos
    assert json.dumps(igual, sort_keys=True) == json.dumps(com_erro, sort_keys=True)     # o módulo não toca filme sem elementos


def test_edl_antigo_mantem_a_marca_do_encaixe_de_texto():
    edl = filme(motion=[{"id": "r", "modelo": "rotulo", "de": 1, "ate": 3, "props": {"titulo": "OI"}},
                        {"id": "t", "modelo": "transicao", "de": 4, "ate": 5, "props": {}}])
    so_rotulo = {**edl, "motion": edl["motion"][:1]}
    assert RO.marca(edl) == RO.marca(so_rotulo)                                   # o filtro de antes continua valendo
    com = {**edl, "motion": edl["motion"] + [{"id": "e", "modelo": "emoji", "de": 6, "ate": 8, "props": {"x": 0.3}}]}
    assert RO.marca(com) != RO.marca(edl)


def test_diretor_le_quando_usar_junto_do_acervo_e_o_texto_e_curto():
    from motor.cerebro import orcamento
    t = E.juntar_no_prompt("## CAIXA DE FERRAMENTAS, parte 2: acervo")
    assert t.startswith("## CAIXA") and t.endswith(E.ELEMENTOS_TXT) and E.juntar_no_prompt(None) is None
    assert orcamento.estimar_tokens(E.ELEMENTOS_TXT) <= 520
    for tipo in E.TIPOS:
        assert tipo in E.ELEMENTOS_TXT
    fonte = (REPO / "services/motor/motor/etapas/direcao.py").read_text(encoding="utf-8")
    assert "ELEM.juntar_no_prompt(acervo_nav_txt)" in fonte


# ================================================================ kit: acervo com licença, modelos e quadros
def test_acervo_tem_arquivo_indice_e_licenca():
    d = E.indice()
    assert len(d["emojis"]) >= 250 and len(d["icones"]) >= 150
    for tipo, its in d.items():
        no_disco = {f.name for f in (KIT / E.PASTA / tipo).glob("*.svg")}
        assert no_disco == {it["arquivo"] for it in its.values()}, tipo
        for i, it in its.items():
            assert it["palavras"], i
        for f in (KIT / E.PASTA / tipo).glob("*.svg"):
            txt = f.read_text(encoding="utf-8").replace("http://www.w3.org/", "")
            assert not re.search(r"<script|https?://|<foreignObject|\son\w+=", txt), f.name
    assert {it["fonte"] for it in d["emojis"].values()} == {"fluent", "noto"}
    lic = (KIT / E.PASTA / "LICENCAS.md").read_text(encoding="utf-8")
    assert all(x in lic for x in ("Microsoft Corporation", "Apache 2.0", "Paweł Kuna", "Permission is hereby granted"))


def _chromium():
    if not shutil.which("node"):
        pytest.skip("sem node")
    if not (KIT / "node_modules" / "gsap").exists():
        pytest.skip("kit sem node_modules")


def _node(args, timeout=240):
    r = subprocess.run(["node", *args], capture_output=True, text=True, timeout=timeout, cwd=str(KIT))
    if "playwright" in (r.stderr or "").lower() and "não encontrado" in (r.stderr or "").lower():
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stdout[-1200:] + r.stderr[-1200:]
    return r.stdout


@pytest.mark.parametrize("modelo", E.TIPOS)
def test_quadro_do_kit_desenha_dentro_da_caixa_prevista_e_e_deterministico(modelo, tmp_path):
    """A caixa que o motor usa para fugir do rosto é a do desenho de verdade: cada elemento da cena de prova, sozinho, pousado,
    tem o miolo do alfa dentro de `caixas_elemento`. E dois renders do mesmo quadro saem com os mesmos bytes."""
    from PIL import Image
    _chromium()
    cena = json.loads((KIT / "cenas" / f"teste-{modelo.replace('_', '-')}.json").read_text(encoding="utf-8"))
    if modelo == "mascara_coracao":
        pytest.skip("toma a tela inteira: não tem caixa")
    for n, c in enumerate(cena["camadas"][:2]):
        arq = tmp_path / f"c{n}.json"
        arq.write_text(json.dumps({**cena, "camadas": [c]}), encoding="utf-8")
        quadros = []
        for rod in ("a", "b") if n == 0 else ("a",):
            _node(["ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(tmp_path / f"{n}{rod}"), "--quadros",
                   "1.9" if rod == "a" else "0.3,1.9"])
            quadros.append((tmp_path / f"{n}{rod}" / "q_001.90.png").read_bytes())
        assert len(set(quadros)) == 1                                             # chegar ao quadro por outro caminho dá o mesmo
        a = np.asarray(Image.open(tmp_path / f"{n}a" / "q_001.90.png").convert("RGBA"))[..., 3]
        ys, xs = np.nonzero(a > 200)                                              # o desenho (a sombra é mais transparente)
        assert len(xs) > 1500
        fora = np.ones(len(xs), bool)
        for x0, y0, x1, y1 in TC.caixas_elemento(c):
            fora &= ~((xs >= x0 - 2) & (xs <= x1 + 2) & (ys >= y0 - 2) & (ys <= y1 + 2))
        assert fora.mean() < 0.002, (c["id"], fora.mean(), (xs.min(), ys.min(), xs.max(), ys.max()), TC.caixas_elemento(c))


def _alfa(tmp_path, camada, t="1.6"):
    from PIL import Image
    arq = tmp_path / "c.json"
    arq.write_text(json.dumps({"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 2.6, "camadas": [{"id": "a", "de": 0.1, "ate": 2.5, **camada}]}))
    _node(["ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(tmp_path / "q"), "--quadros", t])
    return np.asarray(Image.open(tmp_path / "q" / f"q_{float(t):06.2f}.png").convert("RGBA")).astype(int)


def test_figura_ampliada_nao_estoura_a_cor_nem_deixa_borda_pontilhada(tmp_path):
    """Erro real do filme do açougue: ampliada com interpolação cúbica, a cor passava de 0-255 e dava a volta, e a borda saía
    pontilhada. Figura chapada de 90 px ampliada: miolo na cor exata, contorno branco contínuo, alfa sem furo nem respingo."""
    import cv2
    from PIL import Image, ImageDraw
    _chromium()
    im = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([15, 15, 104, 104], fill=(253, 2, 250, 255))       # canais encostados em 0 e 255: onde o estouro aparece
    im.save(tmp_path / "f.png")
    q = _alfa(tmp_path, {"modelo": "adesivo", "props": {"imagem": str(tmp_path / "f.png"), "x": 0.5, "y": 0.4, "tamanho": 0.4, "brilho": False}})
    a = (q[..., 3] > 200).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(a)
    assert n == 2 and a.sum() > 40000                                             # um pedaço só, sem respingo
    cont, h = cv2.findContours(a, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    assert len(cont) == 1                                                         # e sem furo
    assert cv2.arcLength(cont[0], True) < 1.12 * cv2.arcLength(cv2.convexHull(cont[0]), True)      # borda lisa
    x, y, w, hh = st[1][:4]
    miolo = q[y + hh // 4:y + 3 * hh // 4, x + w // 4:x + 3 * w // 4, :3]
    assert np.abs(miolo - np.array([253, 2, 250])).max() <= 2
    cor = q[cv2.erode(a, np.ones((7, 7), np.uint8)) > 0][:, :3]                                                         # tudo é a cor, o branco ou a mistura dos dois
    k = (cor[:, 1] - 2) / 253
    assert np.abs(cor - (np.array([253, 2, 250]) + k[:, None] * np.array([2, 253, 5]))).max() <= 6


@pytest.mark.parametrize("modelo,props", [
    ("texto_balcao", {"linhas": ["ÇÁGIL gjpq", "ÉÇÃO já!"], "x": 0.46, "y": 0.5, "corpo": 0.15}),
    ("lista_mao", {"itens": [{"texto": "maçã gjpq", "i": 0.1}, {"texto": "ÁÉÇÃ peça", "i": 0.2}, {"texto": "ÉÁ gjÇ", "i": 0.3}], "x": 0.46, "y": 0.4, "corpo": 0.12})])
def test_linhas_de_titulo_nao_encavalam_nem_com_acento_descendente_e_contorno(modelo, props, tmp_path):
    """Erro real do filme do açougue: a altura da linha era a da letra, e o contorno de uma entrava na outra. Nenhum pedaço
    pintado (letra + contorno) pode ser mais alto que UMA linha: se duas se tocassem, viravam um pedaço só."""
    import cv2
    _chromium()
    px = props["corpo"] * 1080
    alt, passo, cont = TC.linha_pintada(px)
    assert alt > px and passo > alt                                               # o contorno está na conta
    for semente in (1, 4):
        a = (_alfa(tmp_path, {"modelo": modelo, "props": {**props, "semente": semente}})[..., 3] > 200).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(a)
        assert n >= 1 + len(props.get("linhas") or props.get("itens"))
        assert st[1:, cv2.CC_STAT_HEIGHT].max() <= alt * 1.12


@pytest.mark.parametrize("modelo", E.TIPOS)
def test_cena_de_prova_passa_no_checar(modelo):
    _chromium()
    assert "tudo dentro das regras" in _node(["ferramentas/checar.cjs", f"cenas/teste-{modelo.replace('_', '-')}.json"])


def test_modelos_novos_nao_mostram_a_creat_nem_usam_relogio():
    for m in (*E.TIPOS, "../elementos_comum"):
        codigo = "\n".join(ln.split("//")[0] for ln in (KIT / "kit" / "modelos" / f"{m}.js").read_text(encoding="utf-8").splitlines())
        assert not re.search(r"creat\.?mtt|aba 71|Math\.random|Date\.now|performance\.now|setTimeout|requestAnimationFrame", codigo, re.I), m


@pytest.mark.parametrize("modelo,tamanho", [("mascara_coracao", 0.6), ("mascara_coracao", 0.92), ("mascara_coracao", 1.3),
                                            ("coracao", 0.3), ("coracao", 0.5), ("coracao", 0.8)])
def test_quinas_do_coracao_saem_cheias_com_o_branco_so_por_fora(modelo, tamanho, tmp_path):
    """A ponta de baixo abria um triângulo branco e a reentrância de cima um miolo riscado (22/12, 2a fila da folha S3). Conta no
    quadro: fora da linha vermelha só existem o lado de fora e o miolo do coração (nenhum furo), e nas duas quinas o vermelho é
    contínuo por pelo menos a grossura do traço. Na máscara, também no meio do fechamento; em três sementes."""
    import cv2
    _chromium()
    mascara = modelo == "mascara_coracao"
    for semente in (1, 6, 49897262):
        props = {"x": 0.5, "y": 0.36 if mascara else 0.45, "tamanho": tamanho, "cor": "#D61E28", "contorno": "#FFFFFF", "semente": semente,
                 **({} if mascara else {"cheio": semente == 6})}
        for t in ("0.2333", "1.8") if mascara else ("1.8",):
            arq = tmp_path / "c.json"
            arq.write_text(json.dumps({"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 2.6,
                                       "camadas": [{"id": "a", "modelo": modelo, "de": 0.1, "ate": 2.5, "props": props}]}))
            _node(["ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(tmp_path / "q"), "--quadros", t])
            q = cv2.imread(str(tmp_path / "q" / f"q_{float(t):06.2f}.png"), cv2.IMREAD_UNCHANGED).astype(int)
            verm = ((q[..., 3] > 128) & (q[..., 2] > 150) & (q[..., 1] < 130) & (q[..., 0] < 130)).astype(np.uint8)
            n, rot, st, _ = cv2.connectedComponentsWithStats(1 - verm, connectivity=4)
            presos = [st[i, cv2.CC_STAT_AREA] for i in range(1, n) if st[i, 0] > 0 and st[i, 1] > 0
                      and st[i, 0] + st[i, 2] < 1080 and st[i, 1] + st[i, 3] < 1920]
            quem = (modelo, tamanho, semente, t, sorted(presos))
            assert sum(a > 2000 for a in presos) <= 1 and sum(a for a in presos if a <= 2000) == 0, quem      # só o miolo
            if props.get("cheio"):
                assert presos == [], quem                                         # coração cheio: nenhuma lasca branca dentro
            ys, xs = np.nonzero(verm)
            esp = (0.045 if mascara else 0.92 * 0.085) * tamanho * 1080
            meio = [int(xs[ys == ys.max()].mean())]                               # ponta de baixo
            col = np.nonzero(verm[:, meio[0]])[0][::-1]
            assert np.argmax(np.diff(col, append=-9) != -1) + 1 >= 0.8 * esp, ("ponta", *quem)
            cx = int((xs.min() + xs.max()) / 2)                                   # reentrância: o vermelho mais baixo, no meio, acima do centro
            faixa = verm[:int((ys.min() + ys.max()) / 2), cx - int(esp):cx + int(esp)]
            fy, fx = np.nonzero(faixa)
            col = np.nonzero(faixa[:, int(fx[fy == fy.max()].mean())])[0][::-1]
            assert np.argmax(np.diff(col, append=-9) != -1) + 1 >= 0.8 * esp, ("reentrância", *quem)


def test_ponto_do_catalogo_vira_ponto_da_tela():
    """22/12: o ponto do produto vem na escala da gravação; a tela mostra o recorte 9:16 dela."""
    from motor.etapas import elementos as E
    edl = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "planos": [{"id": "P", "fonte": "C01", "t0": 0, "t1": 4, "enquadre": [[0, 1.0, 0.7, 0.5], [1, 1.0, 0.7, 0.5]]}]}
    item = {"tipo": "seta", "ponto": [0.7, 0.4]}
    assert E._ponto_no_filme(item, edl, 1.0, lambda f: (1920, 1080))["ponto"] == [0.5, 0.4]          # horizontal: o centro do recorte
    assert E._ponto_no_filme(item, edl, 1.0, lambda f: (1080, 1920))["ponto"] == [0.7, 0.4]          # vertical sem zoom: igual
    edl["planos"][0]["enquadre"] = [[0, 2.0, 0.5, 0.5], [1, 2.0, 0.5, 0.5]]
    assert E._ponto_no_filme({"ponto": [0.6, 0.5]}, edl, 1.0, lambda f: (1080, 1920))["ponto"] == [0.7, 0.5]    # zoom 2x afasta do centro
    with pytest.raises(ValueError, match="não aparece"):
        E._ponto_no_filme({"ponto": [0.1, 0.5]}, edl, 1.0, lambda f: (1080, 1920))
    assert E._ponto_no_filme(item, edl, 1.0, None) is item and E._ponto_no_filme({"tipo": "coracao"}, edl, 1.0, lambda f: (1, 1)) == {"tipo": "coracao"}
