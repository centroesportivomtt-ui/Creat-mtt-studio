"""22/12 (batida de loja reprovada pela produção; açougue v10): a legenda quebra pelo sentido, só destaca palavra com valor, lê no
celular e não fica no ar em cima do plano de outra pessoa.

O que a produção apontou e o que cada grupo de teste prova (tudo com fala sintética):
  - páginas «lá né», «é tenho», «ml 49», «e de» -> a página nunca fica só com palavra vazia, o número não se separa da unidade nem
    o artigo do substantivo, e a frase quebra onde a transcrição pôs ponto e vírgula (a pontuação presa à palavra, 5º campo);
  - a mesma conta no kit (kit/sentido.js) e no motor (montagem/sentido.py): as MESMAS páginas, e a página que o motor manda o kit
    não parte de novo;
  - destaque em «estudando», «chega», «melhor» e contagem («quatro», «seis») gigante -> só palavra com valor vira a palavra grande;
  - legenda pequena -> piso de leitura da letra comum;
  - «marido» 0,1 s no ar depois do corte para outra pessoa -> a página termina no corte.
Segunda volta (o conferente barrou a primeira; cada grupo novo prova um defeito dele):
  - a pontuação andava pelo relógio e o corte pelo som a deixava para trás -> presa à palavra, anda com ela (grupo 6);
  - a letra de leitura punha a página no rosto e passava da faixa do 1:1 e do 16:9 -> o piso cede onde não cabe (grupo 7);
  - a frase curta piscava (0,17 s no ar) -> leitura mínima da página (grupo 8);
  - regras sem teste que falhe sem elas -> um caso por regra (grupo 9)."""
import copy
import json
import pathlib
import random
import shutil
import subprocess

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import texto_caixas as TC
from motor.memoria.loja import Loja

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"


def _fala(txt: str, t0: float = 0.0, passo: float = 0.3, dur: float = 0.25) -> list[list]:
    """«palavra palavra | palavra*»: palavras em sequência; «|» é uma pausa de 1 s; «*» no fim marca a chave."""
    out, t = [], t0
    for p in txt.split():
        if p == "|":
            t += 1.0
            continue
        chave = p.endswith("*")
        out.append([round(t, 3), round(t + dur, 3), p.rstrip("*"), 1 if chave else 0])
        t += passo
    return out


def _marcas(pal: list, txt: str) -> list[list]:
    """As marcas que o resolvedor gravaria: `txt` é a mesma fala COM pontuação; a marca cai no tempo da palavra seguinte."""
    brutas = [p for p in txt.split() if p != "|"]
    assert len(brutas) == len(pal)
    return [[pal[k + 1][0], resolvedor._forca_da_pontuacao(b)] for k, b in enumerate(brutas[:-1]) if resolvedor._forca_da_pontuacao(b)]


def _dita(bruto: str, t0: float = 0.0, passo: float = 0.3, dur: float = 0.25) -> list[list]:
    """A fala como a transcrição entrega (com pontuação) -> as palavras como o resolvedor grava na legenda: o texto limpo e, no 5º
    campo, a pontuação que vinha ANTES da palavra (1 = vírgula, 2 = fim de frase). «|» é uma pausa de 1 s; «*» no fim marca a chave."""
    out, t, pend = [], t0, 0
    for p in bruto.split():
        if p == "|":
            t += 1.0
            continue
        chave, p = "*" in p, p.replace("*", "")
        out.append([round(t, 3), round(t + dur, 3), resolvedor._limpa(p), 1 if chave else 0, pend if out else 0])
        pend = resolvedor._forca_da_pontuacao(p)
        t += passo
    return out


def _textos(pags) -> list[str]:
    return [" ".join(str(w[2]) for w in p) for p in pags]


def _edl(pal, motion=(), **mais):
    lg = {"modelo": "legenda_cinetica", "y": 0.62, "palavras": pal, **mais.pop("legendas", {})}
    return {"duracao": 40.0, "motion": list(motion), "legendas": lg, **mais}


def _paginas_do_filme(edl) -> list[str]:
    return [" ".join(w["p"].strip("*~") for w in c["props"]["palavras"]) for c in OV.camadas_legenda(edl)]


# ------------------------------------------------------------------ 1. quebra de página pelo sentido
def test_numero_nunca_se_separa_da_unidade_nem_o_artigo_do_substantivo():
    # a fala da feira (sintética), sem pontuação nenhuma: a página antiga enchia 5 e partia «200 | ml 49 | centavos»
    pal = _fala("é tenho refrigerante 200 ml 49 centavos vem para a banca meu amigo")
    pags = _textos(OV.paginas_cineticas(pal))
    junto = " | ".join(pags)
    assert "200 ml" in junto and "49 centavos" in junto and "ml 49" not in junto and "a banca" in junto and "meu amigo" in junto
    assert all(len(p.split()) <= 5 for p in pags)
    # «R$» com o número e «dois por um» inteiros
    pags = _textos(OV.paginas_cineticas(_fala("hoje a cesta completa sai por R$ 2,99 e leve dois por um na feira")))
    junto = " | ".join(pags)
    assert "R$ 2,99" in junto and "dois por um" in junto


def test_pagina_nunca_fica_so_com_palavra_vazia():
    # «então vamos lá né» fica inteiro; «né» e «lá» andam com a palavra de antes, nunca abrem página
    pal = _fala("Então vamos lá né Então pessoal chega para a banca que hoje as ofertas está assim viu")
    pags = _textos(OV.paginas_cineticas(pal))
    assert pags[0] == "Então vamos lá né"
    assert not any(all(OV.S.vazia(w) for w in p.split()) for p in pags), pags
    assert not any(p.split()[0].lower() in ("né", "lá", "viu") for p in pags), pags
    # «é de» não sobra numa página: o «de» anda com «arrasar»
    pags = _textos(OV.paginas_cineticas(_fala("essa oferta da banca hoje é de arrasar")))
    assert not any(p.endswith(" de") or p.endswith(" é") for p in pags), pags
    # no filme: nenhuma camada só com palavra vazia, e a sobra vazia entre duas pausas não é desenhada
    cams = OV.camadas_legenda(_edl(_fala("vem para a banca | é | de | banana prata hoje")))
    for c in cams:
        assert not all(OV.S.vazia(w["p"]) for w in c["props"]["palavras"]), c
    assert "banana" in " ".join(_paginas_do_filme(_edl(_fala("vem para a banca | é | de | banana prata hoje"))))


def test_numero_de_dois_algarismos_nao_e_palavra_curta():
    """«49» tem 2 letras e é o preço: contava como artigo, colava na unidade de trás («ml 49») e a página só dele não era desenhada."""
    assert not OV._curta("49") and not TC._curta("49") and OV._curta("de") and not OV._curta("7,99")
    cams = OV.camadas_legenda(_edl(_fala("leve por | 49 | centavos")))
    assert "49" in " ".join(_paginas_do_filme(_edl(_fala("leve por | 49 | centavos")))) and cams
    # a unidade do kit: «ml» não cola no número seguinte, «é» não cola no «de» que já cola em «arrasar», «lá» não cola em «né»
    props = {"palavras": [{"p": w[2], "i": w[0], "f": w[1]} for w in _fala("suco 200 ml 49 centavos")], "porPagina": 5}
    assert [w["t"] for p in TC.paginas_cineticas_kit(props) for w in p] == ["suco", "200", "ml", "49", "centavos"]
    props = {"palavras": [{"p": w[2], "i": w[0], "f": w[1]} for w in _fala("isso é de arrasar")], "porPagina": 5}
    assert [w["t"] for p in TC.paginas_cineticas_kit(props) for w in p] == ["isso", "é", "de arrasar"]
    props = {"palavras": [{"p": w[2], "i": w[0], "f": w[1]} for w in _fala("vamos lá né gente")], "porPagina": 5}
    assert [w["t"] for p in TC.paginas_cineticas_kit(props) for w in p] == ["vamos", "lá", "né", "gente"]


def test_a_pontuacao_da_transcricao_decide_a_quebra():
    bruto = "Então vamos lá, né? Então, pessoal, chega pra banca que hoje as ofertas tá assim, viu? Temos queijo Minas hoje, 9,99, tá na oferta do dia."
    pal = _fala(bruto.replace(",", " ").replace("?", " ").replace(".", " ").replace(" 9 99 ", " 9,99 "))
    marcas = _marcas(pal, bruto)
    pags = _textos(OV.paginas_cineticas(pal, marcas=marcas))
    assert pags[0] == "Então vamos lá né"                       # a frase acaba no «?»: «Então pessoal» não entra nela
    assert "Temos queijo Minas hoje 9,99" in pags                # o preço fica com o produto (palavra sozinha entre vírgulas)
    assert "tá na oferta do dia" in pags
    assert not any(p.startswith("viu") or p.startswith("né") for p in pags), pags
    # sem as marcas (EDL antigo) a frase não tem onde acabar e a página junta duas frases: é o que as marcas tiram
    bruto = "sem a cola. Já foi, meu amigo."
    pal = _fala("sem a cola Já foi meu amigo")
    assert _textos(OV.paginas_cineticas(pal)) == ["sem a cola Já foi", "meu amigo"]
    assert _textos(OV.paginas_cineticas(pal, marcas=_marcas(pal, bruto))) == ["sem a cola", "Já foi meu amigo"]
    # a pausa de quem procura a palavra depois de artigo não é fim de frase: «tem um ... queijo» fica junto
    pal = [[0.0, 0.2, "Tem", 0], [0.25, 0.4, "um", 0], [0.95, 1.3, "queijo", 0], [1.35, 1.6, "hoje", 0]]
    assert _textos(OV.paginas_cineticas(pal)) == ["Tem um queijo hoje"]
    pal[2][0] = 1.6                                             # pausa de 1,2 s: aí é outra frase
    pal[2][1], pal[3][0], pal[3][1] = 1.9, 1.95, 2.2
    assert _textos(OV.paginas_cineticas(pal)) == ["Tem um", "queijo hoje"]


def test_o_e_de_quem_procura_a_palavra_nao_e_desenhado():
    pal = _dita("tá na oferta do dia, é, tenho suco de uva")
    edl = _edl(pal)
    assert " ".join(_paginas_do_filme(edl)).split() == "tá na oferta do dia tenho suco de uva".split()
    assert len(edl["legendas"]["palavras"]) == 10                 # continua na lista do que foi dito (o QA confere a fala)
    # sem vírgula dos dois lados é o verbo: fica
    assert "é" in " ".join(_paginas_do_filme(_edl(_fala("isso é de arrasar")))).split()


def test_o_resolvedor_prende_a_pontuacao_a_palavra_e_o_edl_valida():
    an = analise()
    seg = an["transcricao"]["segmentos"]
    # a análise sintética não tem pontuação: põe vírgula e ponto em duas palavras, como a transcrição de verdade
    seg[0]["palavras"][1][2] += ","                               # «pessoal,»
    seg[0]["palavras"][5][2] += "."                               # «aqui.»
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    for estilo in ("cinetico", "cinema", None):
        d = direcao()
        if estilo:
            d["estilo"] = estilo
        edl = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
        assert validar.erros("edl", edl) == []
        pal = edl["legendas"]["palavras"]
        assert "frases" not in edl["legendas"] and all(len(w) == 5 for w in pal) and {w[4] for w in pal} == {0, 1, 2}, estilo
        # a marca mora na palavra que vem DEPOIS da pontuação, e é o que a quebra de página lê
        antes = {w[4]: pal[k - 1][2] for k, w in enumerate(pal) if w[4]}
        assert antes == {1: "pessoal", 2: "aqui"}, estilo
        assert OV.S.marcas_das_palavras(pal) == [[w[0], w[4]] for w in pal if w[4]]
        assert not any(str(w[2]).endswith((",", ".")) for w in pal)                              # a tela continua sem pontuação
        # o contrato aceita o aperto por plano que o passo do rosto escreve, e não tem mais a lista de marcas pelo relógio
        assert validar.erros("edl", {**edl, "legendas": {**edl["legendas"], "aperto_trechos": [[0.0, 2.0, 3, 72]]}}) == []
        assert validar.erros("edl", {**edl, "legendas": {**edl["legendas"], "frases": [[1.0, 2]]}}) != []
    # sem pontuação na transcrição a palavra fica com os 4 campos de sempre (EDL igual ao de antes)
    an2 = analise()
    cat2, _ = catalogo.montar([an2], {"texto": "reel"}, "p_t")
    edl2 = resolvedor.resolver(direcao(), cat2, [an2], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert all(len(w) == 4 for w in edl2["legendas"]["palavras"])


def test_legenda_padrao_quebra_a_linha_pelo_sentido():
    """A legenda padrão partia a linha a cada 3 palavras contadas: «tenho suco 200» e «ml por 49»."""
    pal = _fala("tenho suco 200 ml por 49 centavos")
    edl = {"duracao": 20.0, "motion": [], "legendas": {"modelo": "legenda", "y": 0.62, "palavras": pal}}
    (c,) = OV.camadas_legenda(edl)
    linhas, atual = [], []
    for w in c["props"]["palavras"]:
        if w["quebra"] and atual:
            linhas.append(" ".join(atual))
            atual = []
        atual.append(w["p"])
    linhas.append(" ".join(atual))
    assert "200 ml" in " | ".join(linhas) and "49 centavos" in " | ".join(linhas) and all(len(x.split()) <= 3 for x in linhas), linhas


# ------------------------------------------------------------------ 2. kit e motor: as mesmas páginas
VOCAB = ("a o de da do em na no que pra e é né lá aí viu tá não meu essa um uma por com R$ 2,99 49 200 10 ml kg centavos reais litro Então "
         "Temos Super Feira banana maçã queijo oferta promoção hoje gente chega banca dois três quatro por cento arrasar experimenta "
         "vamos pessoal também milho pipoca marca dia ação loja irmão assim Docinho Minas vinho melhor estudando apenas placa").split()


def _aleatorias(seed: int, n: int) -> tuple[list, list]:
    r = random.Random(seed)
    pal, marcas, t = [], [], 0.0
    for k in range(n):
        txt = r.choice(VOCAB)
        if r.random() < 0.06:
            txt += r.choice(",.?")
        dur = r.choice((0.06, 0.12, 0.2, 0.31))
        pal.append([round(t, 3), round(t + dur, 3), txt, 1 if r.random() < 0.12 else 0])
        t += dur + r.choice((0.0, 0.01, 0.05, 0.2, 0.5, 0.7, 1.3) if r.random() < 0.25 else (0.0, 0.02))
        if k and r.random() < 0.15:
            marcas.append([pal[-1][0], r.choice((1, 1, 2, 3))])
    return pal, marcas


def _node(prog: str, pasta: pathlib.Path):
    if not shutil.which("node"):
        pytest.skip("sem node")
    arq = pasta / "prova.mjs"                                   # em arquivo: a lista de casos não cabe na linha de comando
    arq.write_text(prog, encoding="utf-8")
    r = subprocess.run(["node", str(arq)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_kit_e_motor_dao_as_mesmas_paginas(tmp_path):
    S = OV.S
    casos = [(_fala("é tenho refrigerante 200 ml 49 centavos vem para a banca meu amigo"), [], 5, True),
             (_fala("Então vamos lá né Então pessoal chega para a banca que hoje as ofertas está assim viu"), [], 5, True),
             (_fala("um* dois tres* quatro o cinco* seis"), [], 5, True),
             (_fala("nós fazemos vídeo todo e entregamos"), [], 5, False)]
    for seed in range(60):
        pal, marcas = _aleatorias(seed, 40 + seed % 30)
        casos.append((pal, marcas, (1, 2, 3, 4, 5, 6)[seed % 6], seed % 3 != 0))
    entrada = [{"ws": [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in pal], "marcas": m, "por": por, "porChave": pc}
               for pal, m, por, pc in casos]
    js = (KIT / "kit" / "sentido.js").as_uri()
    prog = (f"import * as S from '{js}'; const casos = {json.dumps(entrada)};"
            "console.log(JSON.stringify({ faixas: casos.map((c) => S.faixas(c.ws, c.por, { porChave: c.porChave, marcas: c.marcas })),"
            " colas: casos.map((c) => S.colas(c.ws)), limites: casos.map((c) => S.limites(c.ws, c.marcas)),"
            " vazias: casos.map((c) => c.ws.map((w) => S.vazia(w.t))),"
            " listas: { VAZIAS: [...S.VAZIAS], LIGA_FRENTE: [...S.LIGA_FRENTE], LIGA_TRAS: [...S.LIGA_TRAS], UNIDADES: [...S.UNIDADES], EXTENSO: [...S.EXTENSO] },"
            " PAUSA: S.PAUSA, PAUSA_LIGADA: S.PAUSA_LIGADA }));")
    kit = _node(prog, tmp_path)
    for k, (pal, m, por, pc) in enumerate(casos):
        assert kit["faixas"][k] == S.faixas(pal, por, pc, m), k
        assert kit["colas"][k] == S.colas(pal), k
        assert kit["limites"][k] == S.limites([S._v(w) for w in pal], m), k
        assert kit["vazias"][k] == [S.vazia(w[2]) for w in pal], k
    for nome in ("VAZIAS", "LIGA_FRENTE", "LIGA_TRAS", "UNIDADES", "EXTENSO"):
        assert set(kit["listas"][nome]) == set(getattr(S, nome)), nome
    assert set(kit["listas"]["VAZIAS"]) == OV.CURTAS == TC.CURTAS       # as curtas de sempre (legenda_cinetica.js, overlay, espelho)
    assert kit["PAUSA"] == S.PAUSA == OV.CINETICA_PAUSA and kit["PAUSA_LIGADA"] == S.PAUSA_LIGADA


def test_o_kit_nao_parte_de_novo_a_pagina_que_o_motor_manda(tmp_path):
    """O motor manda uma camada por página; o kit pagina de novo o que recebe (sem as marcas): tem de dar a mesma página, inteira."""
    S = OV.S
    paginas = []
    for seed in range(40):
        pal, marcas = _aleatorias(100 + seed, 50)
        por = (3, 4, 5, 6)[seed % 4]
        paginas += [(p, por) for p in OV.paginas_cineticas(pal, por, marcas=marcas)]
    entrada = [{"ws": [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in p], "por": por} for p, por in paginas]
    js = (KIT / "kit" / "sentido.js").as_uri()
    kit = _node(f"import * as S from '{js}'; console.log(JSON.stringify({json.dumps(entrada)}.map((c) => S.faixas(c.ws, c.por))));", tmp_path)
    assert all(f == [[0, len(p)]] for f, (p, _) in zip(kit, paginas))
    assert all(S.faixas(p, por) == [[0, len(p)]] for p, por in paginas)
    # e o espelho das caixas (texto_caixas) lê a camada como uma página só
    for p, por in paginas[:60]:
        if all(S.vazia(w[2]) for w in p):
            continue
        props = {"palavras": [{"p": OV._texto_cinetico(str(w[2])), "i": w[0], "f": w[1], **({"chave": True} if w[3] else {})} for w in p], "porPagina": por}
        assert len(TC.paginas_cineticas_kit(props)) == 1, p


def test_o_modelo_do_kit_chama_a_mesma_conta():
    js = (KIT / "kit" / "modelos" / "legenda_cinetica.js").read_text(encoding="utf-8")
    assert 'import { paginar, colas, vazia, linhas as quebrarLinhas } from "../sentido.js";' in js and "paginar(cruas.map(" in js and "colas(pag, COLA)" in js
    cin = (KIT / "kit" / "modelos" / "legenda_cinema.js").read_text(encoding="utf-8")
    assert 'import { gruda, linhas as quebrarLinhas } from "../sentido.js";' in cin and "gruda(fr, lim, 0, fr.length)" in cin


def test_cinema_nao_separa_numero_da_unidade_e_o_kit_pagina_igual(tmp_path):
    pal = _fala("hoje temos aqui suco novo 200 ml por 49 centavos agora")          # 11 palavras: 6 + 5, e a 6a é «200»
    pags = _textos(OV.paginas_cinema(pal))
    assert pags == ["hoje temos aqui suco novo", "200 ml por 49 centavos agora"]     # antes: «... suco novo 200» e «ml por 49 ...»
    ws = [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in pal]
    js = (KIT / "kit" / "modelos" / "legenda_cinema.js").as_uri()
    kit = _node(f"import {{ paginar }} from '{js}'; console.log(JSON.stringify(paginar({json.dumps(ws)}, 6).map((p) => p.map((w) => w.t).join(' '))));", tmp_path)
    assert kit == pags


# ------------------------------------------------------------------ 3. palavra de destaque só com valor
def test_palavra_fraca_nao_vira_a_palavra_grande():
    # a página antiga dava a chave à palavra mais comprida: «estudando», «melhor»; e «chega» vinha marcada pelo perfil
    # peça da casa: continua valendo a palavra comprida, mas nunca a fraca (antes: «estudando», «transforma», «melhor», «chega»)
    out = resolvedor.chaves_cineticas(_fala("que não tá estudando | a gente transforma porque vende | o melhor vinho | então chega* pra cá"))
    assert [w[2] for w in out if w[3]] == ["transforma"]
    # peça de cliente: só palavra com valor
    pal = _fala("que não tá estudando | o melhor vinho | então chega* pra cá | essa promoção* é de arrasar hoje")
    out = resolvedor.chaves_cineticas(pal, so_valor=True)
    assert [w[2] for w in out if w[3]] == ["promoção"]
    assert resolvedor.palavra_fraca("estudando") and resolvedor.palavra_fraca("Chega") and resolvedor.palavra_fraca("melhor")
    assert resolvedor.palavra_fraca("rapidamente") and not resolvedor.palavra_fraca("semente") and not resolvedor.palavra_fraca("Fernando")
    assert not resolvedor.palavra_fraca("melhor", fortes=frozenset(("melhor", "preco")))      # nome da marca nunca é fraco


def test_preco_marca_e_nome_proprio_ganham_a_chave():
    # preço ganha de «promoção» (antes ganhava a de mais LETRAS e o preço, com zero letra, perdia sempre)
    for mais in ({}, {"so_valor": True}):
        out = resolvedor.chaves_cineticas(_fala("tá na promoção* a 7,99*"), **mais)
        assert [w[2] for w in out if w[3]] == ["7,99"]
    # nome próprio no meio da frase (marca que o perfil não conhece) ganha do número de medida
    out = resolvedor.chaves_cineticas(_fala("tenho suco Tropicana 200 ml"), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["Tropicana"]
    # maiúscula que só abre a frase não é nome próprio; o verbo do convite vale
    bruto = "Vinho bom. Experimenta que vocês vão gostar."
    pal = _fala("Vinho bom Experimenta que vocês vão gostar")
    out = resolvedor.chaves_cineticas(pal, marcas=_marcas(pal, bruto), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["Experimenta"]
    # «49 centavos» é preço mesmo sem vírgula
    out = resolvedor.chaves_cineticas(_fala("leve por 49 centavos"), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["49"]
    # filme de cliente sem nenhuma palavra de valor não fica sem palavra grande nenhuma: volta a valer a comprida
    out = resolvedor.chaves_cineticas(_fala("a gente transforma porque vende"), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["transforma"]


def test_contagem_solta_nunca_e_destaque():
    S = OV.S
    bruto = "apenas 12,99, tá bom? Quatro! Temos milho de pipoca, 2,99 da marca Boa. Seis! Tá na oferta do dia."
    pal = _fala("apenas 12,99 tá bom Quatro Temos milho de pipoca 2,99 da marca Boa Seis Tá na oferta do dia")
    marcas = _marcas(pal, bruto)
    soltas = [pal[i][2] for i in range(len(pal)) if S.contagem_solta(pal, i, marcas)]
    assert soltas == ["Quatro", "Seis"]
    assert [pal[i][2] for i in range(len(pal)) if S.contagem_solta(pal, i)] == ["Quatro", "Seis"]     # sem as marcas: maiúscula e o que vem depois
    # número de oferta, de quantidade e de preço NÃO é contagem
    for txt in ("leve dois por um hoje", "são seis unidades na caixa", "tem quatro opções de carne", "custa 4 reais só", "pague 2 leve 3"):
        p = _fala(txt)
        assert not any(S.contagem_solta(p, i) for i in range(len(p))), txt
    # dita por quem filma (legendas.vozes): contagem mesmo em algarismo e marcada pelo perfil
    p = _fala("tá bom | 7* | tem banana")
    assert S.contagem_solta(p, 2, (), [[p[2][0] - 0.1, p[2][1] + 0.1]])
    for i, w in enumerate(pal):
        if w[2] in ("Quatro", "Seis"):
            w[3] = 1                                                # o perfil marcou (número é «preço»)
    out = resolvedor.chaves_cineticas(pal, marcas=marcas, so_valor=True)
    assert not any(w[3] for w in out if w[2] in ("Quatro", "Seis")) and {w[2] for w in out if w[3]} >= {"12,99", "2,99"}
    resolvedor.sem_valor_fora(pal, marcas)
    assert not any(w[3] for w in pal if w[2] in ("Quatro", "Seis"))


def test_resolvedor_nao_destaca_gerundio():
    """De ponta a ponta, no estilo cinético: «capturando» era a palavra grande da página (a mais comprida); gerúndio nunca é."""
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    d = direcao()
    d["estilo"] = "cinetico"
    casa = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert "capturando" not in [w[2] for w in casa["legendas"]["palavras"] if w[3]]            # gerúndio: nunca
    assert any(w[3] for w in casa["legendas"]["palavras"])


# ------------------------------------------------------------------ 4. tamanho que lê no celular
def test_piso_de_leitura_da_letra_comum():
    pal = _fala("a gente transforma* porque vende")
    (c,) = OV.camadas_legenda(_edl(pal))
    assert c["props"]["tamanho"] == OV.CINETICA_PISO_TAMANHO == 92            # era 72 (o padrão do kit): 37 px de corpo de letra
    # estilo do acervo pequeno (70 px) sobe para o piso; estilo maior que o piso fica como é
    ac = {"id": "x", "modelo": "legenda_cinetica", "props": {"tamanho": 70, "tamanhoChave": 310}}
    (c,) = OV.camadas_legenda(_edl(pal, legendas={"acervo": ac}))
    assert c["props"]["tamanho"] == 92 and c["props"]["tamanhoChave"] == 310
    ac["props"]["tamanho"] = 104
    (c,) = OV.camadas_legenda(_edl(pal, legendas={"acervo": ac}))
    assert c["props"]["tamanho"] == 104
    # palavra comprida demais para o piso: desce só o que precisa para caber na zona segura (e nunca abaixo do estilo)
    longa = _fala("ficou extraordinariamente bonito")              # 942 px a 100 px de corpo: a 92 px passaria da largura útil
    cams = OV.camadas_legenda(_edl(longa))
    c = next(x for x in cams if any("extraordinariamente" in w["p"] for w in x["props"]["palavras"]))
    assert 56 <= c["props"]["tamanho"] < 92 and c["props"].get("reta") is True      # 23/12: em caixa alta desce até caber
    larg = min(1080 * 0.78, (1080 - TC.ZONA["direita"] - 14) - (TC.ZONA["esquerda"] + 14))
    assert TC.largura_maior_cinetica(c["props"]) * c["props"]["tamanho"] / 100 <= larg + 1
    # com o título do gancho no ar a página também tem a letra de leitura (segunda volta: ela ficava no tamanho velho e o filme
    # saía com dois tamanhos, o menor justo na abertura); a faixa dela é menor ali, e o piso só cede se a página não couber
    for atras in (False, True):
        g = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 1.0, "atras": atras, "props": {"linhas": ["A FEIRA"], "y": 0.42}}
        cams = OV.camadas_legenda(_edl(_fala("vem pra banca | que hoje tem oferta", passo=0.2, dur=0.15), [g]))
        assert [c["props"]["tamanho"] for c in cams] == [92] * len(cams) and cams[0]["de"] < 1.0, atras
        for c in cams:
            assert all(pg["base"] - pg["topo"] <= pg["baseZ"] - pg["topoZ"] for pg in TC.layout_cinetica(c["props"])), atras
    # a legenda padrão e a adesivo também têm piso
    for modelo in ("legenda", "legenda_adesivo"):
        edl = {"duracao": 20.0, "motion": [], "legendas": {"modelo": modelo, "y": 0.62, "tamanho": 60, "palavras": _fala("vem pra banca hoje")}}
        assert all(x["props"]["tamanho"] >= OV.FLUXO_PISO_TAMANHO for x in OV.camadas_legenda(edl))
    # a página com o piso continua dentro da zona segura (a conta de caixas do motor)
    for pag in TC.layout_cinetica(OV.camadas_legenda(_edl(_fala("é tenho refrigerante 200 ml")))[0]["props"]):
        for x0, _, x1, _ in pag["rects"]:
            assert x0 >= TC.ZONA["esquerda"] and x1 <= 1080 - TC.ZONA["direita"]


# ------------------------------------------------------------------ 5. a página termina no corte para outra pessoa
def _filme_de_duas_pessoas(apoio=False):
    # A fala «... então pega banana» na gravação A até 3,56 s; corte em 3,65 s para a gravação B, que fala «eu indicaria você»
    pal = [[2.0, 2.3, "ou", 0], [2.3, 2.6, "então", 0], [2.66, 2.92, "pega", 0], [2.92, 3.44, "banana", 1],
           [3.75, 3.99, "eu", 0], [3.99, 4.5, "indicaria", 1], [4.5, 4.75, "você", 0]]
    voz = [{"id": "B1.0", "t0": 2.0, "t1": 3.56, "fonte": "A", "s0": 10.0, "s1": 11.56, "vel": 1.0},
           {"id": "B2.0", "t0": 3.65, "t1": 5.0, "fonte": "B", "s0": 4.0, "s1": 5.35, "vel": 1.0}]
    planos = [{"id": "P0", "t0": 0.0, "t1": 3.65, "fonte": "A"}, {"id": "P1", "t0": 3.65, "t1": 8.0, "fonte": "B", **({"origem": "apoio"} if apoio else {})}]
    return _edl(pal, voz=voz, planos=planos, fontes={"A": {"chave": "a.mp4"}, "B": {"chave": "b.mp4", **({"origem": "apoio"} if apoio else {})}})


def test_pagina_termina_no_corte_para_outra_pessoa():
    edl = _filme_de_duas_pessoas()
    cams = OV.camadas_legenda(edl)
    banana = next(c for c in cams if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert banana["ate"] == pytest.approx(3.65)                 # antes: 3,69 s (0,04 s antes da página seguinte), em cima do plano de B
    # e a página nunca mistura as duas gravações («banana eu» numa página só)
    for c in cams:
        quem = {"A" if w["i"] < 3.65 else "B" for w in c["props"]["palavras"]}
        assert len(quem) == 1, c
    # sem a outra pessoa (a mesma gravação segue), a página fica o tempo de sempre
    edl1 = _filme_de_duas_pessoas()
    edl1["planos"][1]["fonte"] = "A"
    edl1["voz"][1].update(fonte="A", s0=11.65, s1=13.0)
    c1 = next(c for c in OV.camadas_legenda(edl1) if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert c1["ate"] > 3.65
    # corte para imagem de apoio: a fala é de quem falou, a legenda não sai por isso
    c2 = next(c for c in OV.camadas_legenda(_filme_de_duas_pessoas(apoio=True)) if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert c2["ate"] > 3.65
    # a última palavra que passa do corte fica até acabar de ser dita, sem sobra
    edl3 = _filme_de_duas_pessoas()
    edl3["planos"][0]["t1"] = edl3["planos"][1]["t0"] = 3.3
    c3 = next(c for c in OV.camadas_legenda(edl3) if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert c3["ate"] == pytest.approx(3.46)
    # as outras legendas seguem a mesma regra
    for modelo in ("legenda_cinema", "legenda"):
        e = _filme_de_duas_pessoas()
        e["legendas"]["modelo"] = modelo
        c = next(c for c in OV.camadas_legenda(e) if any(w["p"].strip("*") == "banana" for w in c["props"]["palavras"]))
        assert c["ate"] <= 3.65 + 1e-6, modelo
        assert not any(w["i"] > 3.65 for w in c["props"]["palavras"]), modelo


def test_marcas_de_sentido_vem_da_voz_do_filme():
    edl = _filme_de_duas_pessoas()
    assert OV.marcas_de_sentido(edl) == [[3.65, 3]]              # outra gravação: página nova
    edl["voz"][1].update(fonte="A", s0=11.6)                      # a mesma gravação, colada: nada
    assert OV.marcas_de_sentido(edl) == []
    edl["voz"][1].update(s0=30.0)                                 # a mesma gravação retomada longe: frase nova
    assert OV.marcas_de_sentido(edl) == [[3.65, 2]]
    # a pontuação presa às palavras (5º campo) entra pelo tempo de AGORA de cada palavra; palavra de 4 campos não tem marca
    pal = [[0.5, 0.7, "banca", 0, 0], [1.0, 1.2, "hoje", 0, 1], [1.5, 1.7, "tem", 0], [2.0, 2.2, "Chega", 0, 2]]
    assert OV.marcas_de_sentido({"legendas": {"palavras": pal}}) == [[1.0, 1], [2.0, 2]]
    pal[3][0], pal[3][1] = 2.4, 2.6
    assert OV.marcas_de_sentido({"legendas": {"palavras": pal}}) == [[1.0, 1], [2.4, 2]]
    assert OV.cortes_para_outra({"planos": [{"t0": 0, "fonte": "A"}, {"t0": 2, "fonte": "A"}, {"t0": 4, "fonte": "B"}]}) == [(4.0, "B")]


# ================================================================== SEGUNDA VOLTA (o que o conferente barrou)
def _paginas_e_tempos(edl) -> list[tuple[str, float]]:
    """(texto da página, quanto ela fica no ar até a seguinte nascer) das camadas de legenda do filme."""
    cams = OV.camadas_legenda(edl)
    return [(" ".join(w["p"].strip("*~") for w in c["props"]["palavras"]),
             round((cams[k + 1]["de"] if k + 1 < len(cams) else c["ate"]) - c["de"], 3)) for k, c in enumerate(cams)]


# ------------------------------------------------------------------ 6. a pontuação presa à palavra anda com ela
def _filme_falado(pal, dur=9.0, **leg):
    """EDL mínimo com duas peças de voz da mesma gravação; a 1ª não tem palavra nenhuma: é a ponta dela que o corte pelo som mexe."""
    return {"versao": "1", "projeto": "p", "duracao": dur, "formato": {"w": 1080, "h": 1920, "fps": 30},
            "fontes": {"A": {"chave": "/nao/existe.wav", "audio": "/nao/existe.wav", "offset": 0.0}},
            "voz": [{"id": "V1", "fonte": "A", "s0": 1.0, "s1": 1.5, "t0": 0.0, "t1": 0.5, "vel": 1.0, "texto": "um"},
                    {"id": "V2", "fonte": "A", "s0": 3.0, "s1": 11.0, "t0": 0.5, "t1": 8.5, "vel": 1.0, "texto": "dois"}],
            "planos": [{"id": "P1", "fonte": "A", "s0": 1.0, "t0": 0.0, "t1": dur, "vel": 1.0}],
            "blocos": [{"id": "B1", "t0": 0.0, "t1": dur}], "motion": [], "fx": [], "sfx": [],
            "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": pal, **leg}, "trilha": {"chave": None},
            "qa": {"logos": []}, "origem": {}}


def _corte_pelo_som(edl, delta):
    """`cortes.aplicar` com a ponta da 1ª peça de voz mexida em `delta` s (o resto do filme anda junto pelo mapa de tempo)."""
    from motor.etapas.montagem import cortes as C
    vz = [dict(v, _s0=v["s0"], _s1=v["s1"] + (delta if v["id"] == "V1" else 0.0), _nota=[], _mexeu={"fim"} if v["id"] == "V1" else set())
          for v in edl["voz"]]
    novo, _, _ = C.aplicar(edl, vz)
    return novo


FALA_DA_BANCA = "vem pra banca. Hoje tem oferta, viu? Chega mais."
PAGINAS_DA_BANCA = ["vem pra banca", "Hoje tem oferta viu", "Chega mais"]


def test_a_pontuacao_anda_com_a_palavra_quando_o_corte_pelo_som_mexe_no_tempo():
    """A marca morava numa lista pelo relógio (`legendas.frases`): o corte pelo som andava as palavras 0,2 a 0,5 s, a marca ficava no
    tempo velho e a frase voltava a quebrar no meio («vem pra | banca Hoje tem oferta | viu Chega mais»)."""
    for modelo in ("legenda_cinetica", "legenda_cinema", "legenda"):
        edl = _filme_falado(_dita(FALA_DA_BANCA, t0=0.6))
        edl["legendas"]["modelo"] = modelo
        antes = _paginas_do_filme(edl)
        if modelo == "legenda_cinetica":
            assert antes == PAGINAS_DA_BANCA
        for delta in (0.22, -0.30, 0.45):
            novo = _corte_pelo_som(edl, delta)
            anda = novo["legendas"]["palavras"][0][0] - edl["legendas"]["palavras"][0][0]
            assert abs(anda) > 0.15, (delta, anda)                    # as palavras andaram de verdade
            assert [w[2:] for w in novo["legendas"]["palavras"]] == [w[2:] for w in edl["legendas"]["palavras"]]
            assert _paginas_do_filme(novo) == antes, (modelo, delta)
    # o que ainda é guardado pelo relógio na legenda vai pelo mesmo mapa das palavras: a voz de trás e o aperto por plano
    pal = _dita("tá bom sete tá na feira hoje", t0=0.6)
    edl = _filme_falado(pal, vozes=[[pal[2][0] - 0.02, pal[2][1] + 0.02]], aperto_trechos=[[1.0, 3.0, 3, 0]])
    novo = _corte_pelo_som(edl, 0.45)
    w, anda = novo["legendas"]["palavras"][2], novo["legendas"]["palavras"][0][0] - pal[0][0]
    (a, b), = novo["legendas"]["vozes"]
    assert anda > 0.4 and a <= w[0] < b and a == pytest.approx(pal[2][0] - 0.02 + anda, abs=2e-3) and b == pytest.approx(pal[2][1] + 0.02 + anda, abs=2e-3)
    assert novo["legendas"]["aperto_trechos"] == [[pytest.approx(1.0 + anda, abs=2e-3), pytest.approx(3.0 + anda, abs=2e-3), 3, 0]]


def test_quem_mexe_no_tempo_da_legenda_leva_a_pontuacao_a_voz_de_tras_e_o_aperto():
    """Os outros passos que reescrevem o tempo: janela tirada pelo conserto, aparar e o corte curto do EDL fixo."""
    from motor.cerebro import edl_fixo
    from motor.etapas import conserto_local as CL
    from motor.ferramentas import aparar

    def filme():
        pal = _dita(FALA_DA_BANCA + " | E leva dois, três, quatro hoje.", t0=0.6)
        return _filme_falado(pal, vozes=[[pal[-3][0] - 0.02, pal[-3][1]]], aperto_trechos=[[4.0, 6.0, 3, 0]]), pal

    # janela de 0,1 a 0,4 s tirada (antes das palavras): tudo anda 0,3 s para trás, junto
    edl, pal = filme()
    antes = _paginas_do_filme(edl)
    CL._tirar_janela(edl, 0.1, 0.4)
    assert edl["legendas"]["palavras"][0][0] == pytest.approx(0.3) and _paginas_do_filme(edl) == antes
    assert edl["legendas"]["vozes"] == [[pytest.approx(pal[-3][0] - 0.32, abs=2e-3), pytest.approx(pal[-3][1] - 0.3, abs=2e-3)]]
    assert edl["legendas"]["aperto_trechos"] == [[pytest.approx(3.7), pytest.approx(5.7), 3, 0]]
    # aparar: a mesma coisa
    edl, pal = filme()
    edl["voz"], edl["planos"] = [dict(edl["voz"][1], t0=0.5)], [dict(edl["planos"][0], t0=0.5)]
    aparar.aparar(edl, 0.1, 0.4)
    assert edl["legendas"]["palavras"][0][0] == pytest.approx(0.3) and _paginas_do_filme(edl) == antes
    assert edl["legendas"]["vozes"][0][0] == pytest.approx(pal[-3][0] - 0.32, abs=2e-3)
    assert edl["legendas"]["aperto_trechos"] == [[pytest.approx(3.7), pytest.approx(5.7), 3, 0]]
    # corte curto: o começo fica, a cauda anda para trás com as marcas dela
    edl, pal = filme()
    t_cauda = pal[-6][0] - 0.3                                       # a cauda começa na pausa, antes de «E leva dois...»
    curto = edl_fixo.corte_curto(edl, 3.0, cauda=t_cauda)
    d = 3.0 - t_cauda
    cauda = [w for w in curto["legendas"]["palavras"] if w[0] >= 3.0]
    assert [w[2:] for w in cauda] == [w[2:] for w in pal[-6:]] and cauda[0][0] == pytest.approx(pal[-6][0] + d, abs=2e-3)
    assert curto["legendas"]["vozes"] == [[pytest.approx(pal[-3][0] - 0.02 + d, abs=2e-3), pytest.approx(pal[-3][1] + d, abs=2e-3)]]
    assert curto["legendas"]["aperto_trechos"] == [[pytest.approx(4.0 + d, abs=2e-3), pytest.approx(6.0 + d, abs=2e-3), 3, 0]]


def test_a_troca_de_voz_fica_presa_a_palavra_e_a_pagina_nao_mistura_as_duas_pessoas():
    S = OV.S
    pal = _dita("leva banana prata sete tem laranja lima hoje", t0=0.6)       # fala corrida, sem pausa: só a voz separa
    assert _textos(OV.paginas_cineticas(pal)) == ["leva banana prata sete tem", "laranja lima hoje"]
    S.prender_troca_de_voz(pal, [[pal[3][0] - 0.02, pal[3][1]]])               # «sete» é de quem filma
    assert [w[4] for w in pal] == [0, 0, 0, 3, 3, 0, 0, 0]
    edl = _edl(pal)
    assert _paginas_do_filme(edl) == ["leva banana prata", "sete", "tem laranja lima hoje"]
    for w in pal:                                                              # o tempo anda: a marca vai junto, sem lista nenhuma
        w[0], w[1] = round(w[0] + 0.37, 3), round(w[1] + 0.37, 3)
    assert _paginas_do_filme(edl) == ["leva banana prata", "sete", "tem laranja lima hoje"]
    # «R» + preço juntados depois: a pontuação que vinha antes do «R» continua no preço inteiro
    from motor.etapas.qa import legenda_palavras as LP
    junto = LP.acertar_precos([[0.0, 0.2, "banana", 0, 0], [0.3, 0.4, "R", 0, 2], [0.42, 0.8, "49,00", 0, 0]])
    assert [w[2:] for w in junto] == [["banana", 0, 0], ["R$ 49,00", 0, 2]]


def test_o_conserto_que_refaz_a_fala_da_peca_regrava_a_pontuacao():
    from motor.etapas import conserto_local as CL
    pal = _dita("vem pra banca. Hoje tem ofreta, viu? Chega mais.", t0=0.6)
    edl = _filme_falado(pal)
    edl["voz"] = [{"id": "V2", "fonte": "A", "s0": 3.0, "s1": 5.9, "t0": 0.5, "t1": 3.4, "vel": 1.0}]
    # a fala corrigida da peça, no tempo da fonte (s = t + 2,5), com a pontuação da transcrição nova
    fonte = [[w[0] + 2.5, w[1] + 2.5, t, 0.95] for w, t in zip(pal, "vem pra banca. Hoje tem oferta, viu? Chega mais.".split())]
    CL._legenda_da_peca(edl, edl["voz"][0], fonte, trocar=True)
    novas = edl["legendas"]["palavras"]
    assert [w[2] for w in novas] == "vem pra banca Hoje tem oferta viu Chega mais".split()
    assert [w[4] for w in novas] == [0, 0, 0, 2, 0, 0, 1, 2, 0]
    assert _paginas_do_filme(edl) == PAGINAS_DA_BANCA
    # legenda antiga (palavras de 4 campos) continua com 4 campos: nada de marca inventada
    velho = _filme_falado([w[:4] for w in pal])
    velho["voz"] = edl["voz"]
    CL._legenda_da_peca(velho, velho["voz"][0], fonte, trocar=True)
    assert all(len(w) == 4 for w in velho["legendas"]["palavras"])


# ------------------------------------------------------------------ 7. a letra de leitura cabe na faixa e fora do rosto
def test_piso_de_leitura_cede_onde_a_pagina_nao_cabe_na_faixa_do_formato():
    """No 1:1 e no 16:9 a faixa em que o kit desenha a cinética tem 315 px: a página de 5 palavras a 92 px tinha 346 e o kit
    recortava o alto do texto. No 9:16 a mesma página cabe e fica em 92."""
    pal = _fala("banana fresquinha selecionada chegou agora")
    tam = {}
    for w, h in ((1080, 1920), (1080, 1080), (1920, 1080), (1080, 1350)):
        (c,) = OV.camadas_legenda({**_edl(pal), "formato": {"w": w, "h": h, "fps": 30}})
        tam[(w, h)] = c["props"]["tamanho"]
        for pg in TC.layout_cinetica(c["props"], w, h):
            assert pg["base"] - pg["topo"] <= pg["baseZ"] - pg["topoZ"] + 0.5, (w, h, tam)
    # 23/12: em linha reta (sem o degrau) o bloco é mais baixo; o 16:9 passou a caber no piso, o 1:1 ainda cede
    assert tam[(1080, 1920)] == 92 and 72 <= tam[(1080, 1080)] < 92 and 72 <= tam[(1920, 1080)] <= 92, tam
    # a página que já não cabia com a letra do estilo (palavra gigante no 1:1) fica como era: o piso não piora
    (c,) = OV.camadas_legenda({**_edl(_fala("essa promoção* é de arrasar")), "formato": {"w": 1080, "h": 1080, "fps": 30}})
    assert 72 <= c["props"].get("tamanho", 72) < 92             # 23/12: sem o degrau o bloco é mais baixo e a letra sobe um pouco
    # direto na função: sem a altura (H) a conta antiga deixava 92
    props = {"palavras": [{"p": w[2], "i": w[0], "f": w[1]} for w in pal], "porPagina": 5}
    assert OV.piso_leitura_cinetica(dict(props), 1080)["tamanho"] == 92
    assert OV.piso_leitura_cinetica(dict(props), 1080, 1080)["tamanho"] < 92


def _filme_com_rosto(txt="banana fresquinha selecionada chegou agora"):
    pal = _fala(txt, t0=0.3, passo=0.34, dur=0.3)
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6.0,
            "fontes": {"C01": {"chave": "/nao/existe.mov", "offset": 0.0}},
            "planos": [{"id": "P00", "t0": 0.0, "t1": 6.0, "fonte": "C01", "s0": 0.0, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}],
            "motion": [], "legendas": {"modelo": "legenda_cinetica", "y": 0.74, "palavras": pal}}


def test_letra_de_leitura_nao_poe_a_pagina_em_cima_do_rosto(monkeypatch):
    """Açougue v10: com a letra a 92 px a página de 5 palavras ficou mais alta e 4 páginas caíram na testa do açougueiro, onde a
    72 px o texto ficava no peito. Rosto falso (detector de teste) em que a 72 px há lugar e a 92 px não: os cruzamentos previstos
    não podem subir. O passo do rosto aperta o plano (menos palavras por página e, se preciso, a letra do estilo)."""
    import numpy as np
    from test_texto_fora_do_rosto import Detector

    from motor.etapas.montagem import rostos as RO
    rosto = (0.2, 0.18, 0.6, 0.5)                                   # no filme: da testa ao queixo de 346 a 1306 px

    def encaixado():
        edl = _filme_com_rosto()
        rel = RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
        return edl, rel

    with monkeypatch.context() as m:                                # a letra do estilo (o filme de antes do piso): há lugar
        m.setattr(OV, "CINETICA_PISO_TAMANHO", 72)
        edl72, rel72 = encaixado()
    assert rel72["cruzamentos_previstos"]["depois"] == 0 and "aperto_trechos" not in edl72["legendas"]
    with monkeypatch.context() as m:                                # o piso sem o aperto (a primeira volta): a página cai no rosto
        m.setattr(RO, "_apertar_legenda", lambda *a, **k: ([], []))
        _, rel_sem = encaixado()
    assert rel_sem["cruzamentos_previstos"]["depois"] > 0
    edl, rel = encaixado()
    assert rel["cruzamentos_previstos"]["depois"] == 0
    (t0, t1, por, tam), = edl["legendas"]["aperto_trechos"]
    assert (t0, t1) == (0.0, 6.0) and (0 < por < 5 or tam == 72)     # o plano inteiro (a letra só muda no corte)
    assert rel["aperto"] == edl["legendas"]["aperto_trechos"] and "plano" in rel["resumo"]
    cams = OV.camadas_legenda(edl)
    assert max(len(c["props"]["palavras"]) for c in cams) <= (por or 5)
    assert " ".join(w["p"] for c in cams for w in c["props"]["palavras"]) == "banana fresquinha selecionada chegou agora"
    x, y, w, h = rosto
    miolo = RO.miolo((x * 1080, y * 1920, (x + w) * 1080, (y + h) * 1920))
    for c in cams:
        for pg in TC.layout_legenda(c):
            assert RO.cobertura(TC.posicionar(pg, c["props"]["y"]), miolo) <= 0.08, c["props"]
    # rodar de novo com o filme já encaixado não muda nada (a marca do passo inclui o aperto)
    assert RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False).get("pulado")
    # ...e quem mexe no aperto por fora faz o passo decidir de novo
    edl["legendas"].pop("aperto_trechos")
    de_novo = RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    assert not de_novo.get("pulado") and edl["legendas"]["aperto_trechos"] == [[t0, t1, por, tam]]
    # sem rosto no caminho ninguém aperta: a letra fica no piso e a página com as palavras do estilo
    livre, _ = (lambda e: (e, RO.encaixar(e, None, None, detector=Detector([(0.4, 0.1, 0.2, 0.1)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8),
                                          atras_possivel=False)))(_filme_com_rosto())
    assert "aperto_trechos" not in livre["legendas"] and [c["props"]["tamanho"] for c in OV.camadas_legenda(livre)] == [92]


def test_aperto_do_plano_nao_faz_a_legenda_piscar():
    """Menos palavras por página só vale se nenhuma página do plano passar a ficar menos de 0,6 s no ar: com a fala rápida, 3 por
    página dariam uma página de 0,45 s; o passo fica com outra saída (4 por página ou a letra do estilo)."""
    import numpy as np
    from test_texto_fora_do_rosto import Detector

    from motor.etapas.montagem import rostos as RO
    edl = _filme_com_rosto()
    edl["legendas"]["palavras"] = _fala("banana fresquinha selecionada chegou agora", t0=0.3, passo=0.15, dur=0.13)
    rel = RO.encaixar(edl, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    (_, _, por, tam), = edl["legendas"]["aperto_trechos"]
    assert por != 3 and rel["cruzamentos_previstos"]["depois"] == 0, edl["legendas"]["aperto_trechos"]
    assert all(d >= 0.6 for _, d in _paginas_e_tempos(edl)[:-1]), _paginas_e_tempos(edl)


def test_aperto_do_plano_vale_so_no_trecho_dele():
    pal = _fala("banana fresquinha selecionada chegou agora | vem pra banca que hoje")
    edl = _edl(pal, legendas={"aperto_trechos": [[0.0, 2.0, 3, 72]]})
    cams = OV.camadas_legenda(edl)
    dentro, fora = [c for c in cams if c["ate"] <= 2.2], [c for c in cams if c["de"] > 2.2]
    # (conserto da junção) a página de 1 ou 2 palavras cabe sempre: fica no piso, mesmo no trecho de letra menor
    assert [(len(c["props"]["palavras"]), c["props"].get("tamanho", 72)) for c in dentro] == [(3, 72), (2, 92)]
    assert [len(c["props"]["palavras"]) for c in fora] == [5] and fora[0]["props"]["tamanho"] == 92
    # a quebra apertada é a do filme inteiro, pelo sentido: a frase de 5 vira 2 + 3 («você» não sobra sozinho, 0,2 s no ar, como
    # sobrava no açougue quando a página pronta era cortada em 3 + 1 + 1)
    rapida = _dita("no mercado da praça você. Vai encontrar as melhores ofertas.", passo=0.2, dur=0.18)
    assert _paginas_do_filme(_edl(rapida, legendas={"aperto_trechos": [[0.0, 9.0, 3, 0]]})) == [
        "no mercado", "da praça você", "Vai encontrar", "as melhores ofertas"]
    # e a página só é apertada quando COMEÇA no trecho («Vai» começa em 1,7 s)
    calma = _dita("no mercado da praça você. Vai encontrar as melhores ofertas.", passo=0.34, dur=0.3)
    assert _paginas_do_filme(_edl(calma, legendas={"aperto_trechos": [[1.6, 9.0, 3, 0]]})) == [
        "no mercado da praça você", "Vai encontrar", "as melhores ofertas"]
    # 0 = nada: as palavras do estilo, a letra no piso
    edl = _edl(pal, legendas={"aperto_trechos": [[0.0, 2.0, 0, 0]]})
    assert [(len(c["props"]["palavras"]), c["props"]["tamanho"]) for c in OV.camadas_legenda(edl)] == [(5, 92), (5, 92)]
    esquema = json.loads((KIT.parent / "schemas" / "edl.schema.json").read_text(encoding="utf-8"))["properties"]["legendas"]["properties"]
    assert "aperto_trechos" in esquema and "frases" not in esquema and esquema["palavras"]["items"]["maxItems"] == 5


def test_quebra_pelo_sentido_nao_tira_a_legenda_padrao_da_zona_segura():
    """Estilo de letra grande (138 px): a quebra pelo sentido juntava numa página três palavras compridas que antes ficavam em duas
    e o bloco descia de 1457 para 1546 px (a zona segura acaba em 1480). Ali vale a quebra contada de antes."""
    est = json.loads((KIT / "estilos" / "legendas" / "classica-caveat-diario.json").read_text(encoding="utf-8"))
    props = dict(est["props"])
    y = props.pop("y", 0.62)
    pal = _fala("ficou extraordinariamente bonito o churrasquinho brasileiro selecionadíssimo")
    edl = {"duracao": 20.0, "motion": [], "legendas": {"modelo": est["modelo"], "y": y, "palavras": pal,
                                                       "acervo": {"id": "classica-caveat-diario", "modelo": est["modelo"], "props": props}}}
    for c in OV.camadas_legenda(edl):
        for pg in TC.layout_legenda(c):
            assert max(r[3] for r in TC.posicionar(pg, c["props"]["y"])) <= 1920 - TC.ZONA["base"] + 16
    # a fala comum continua quebrando pelo sentido (o número não se separa da unidade)
    edl["legendas"]["palavras"] = _fala("tenho suco 200 ml por 49 centavos hoje")
    (c,) = OV.camadas_legenda(edl)
    assert [w["p"] for w in c["props"]["palavras"] if w["quebra"]] == ["por"]


# ------------------------------------------------------------------ 8. leitura mínima: a página não pisca
def _no_ar(pags) -> list[float]:
    """Quanto cada página fica no ar: do começo até a seguinte nascer (ou 0,45 s depois da última palavra)."""
    return [round(min(pags[k + 1][0][0] if k + 1 < len(pags) else 1e9, p[-1][1] + 0.45) - p[0][0], 3) for k, p in enumerate(pags)]


def test_pagina_fica_no_ar_o_tempo_de_ler():
    """A pontuação como quebra obrigatória fazia a legenda piscar: «Então gente» 0,17 s (5 quadros), «Vinho» 0,40 s, «de um litro»
    0,30 s. Fala corrida, palavras de 0,1 a 0,2 s."""
    S = OV.S
    pal = _dita("Vinho. Serrano, viu, gente? É, de um litro.", passo=0.2, dur=0.18)
    pags = OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))
    assert _textos(pags) == ["Vinho Serrano viu gente", "É de um litro"]          # «Vinho.» sozinho ficava 0,2 s
    assert min(_no_ar(pags)) >= S.LEITURA_MIN
    # a frase de abertura curta puxa a seguinte; a que começa em «né»/«viu» e a última do bloco juntam na de antes
    pal = _dita("Então, gente. Chega pra banca. Viu? Tá bom.", passo=0.15, dur=0.13)
    pags = OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))
    assert _textos(pags) == ["Então gente Chega pra banca", "Viu Tá bom"] and min(_no_ar(pags)) >= S.LEITURA_MIN
    # a mais curta junta primeiro: «Vinho.» vai com o nome dele, não com a pergunta de trás
    pal = _dita("O que tem hoje? Vinho. Serrano, viu, gente?", passo=0.17, dur=0.15)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))) == ["O que tem hoje", "Vinho Serrano viu gente"]
    # com tempo para ler, a pontuação continua mandando: cada frase na página dela
    pal = _dita("Vinho bom. Serrano, viu, gente? É de um litro.", passo=0.34, dur=0.3)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))) == ["Vinho bom", "Serrano viu gente", "É de um litro"]
    # nunca atravessa limite duro: pausa, outra gravação (força 3), nem junta duas palavras-chave numa página
    pal = _dita("Vinho. | Serrano, viu, gente?", passo=0.2, dur=0.18)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal)))[0] == "Vinho"
    pal = _dita("Vinho. Serrano, viu, gente?", passo=0.2, dur=0.18)
    pal[1][4] = 3
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal)))[0] == "Vinho"
    pal = _dita("Vinho*. Serrano*, viu, gente?", passo=0.2, dur=0.18)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal)))[0] == "Vinho"
    # a página não passa de `por_pagina` para juntar
    pal = _dita("Vinho. Serrano, viu, gente, chega mais?", passo=0.2, dur=0.18)
    assert all(len(p) <= 5 for p in OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal)))


def test_a_vizinha_cede_uma_palavra_para_a_pagina_que_pisca():
    """Sem vaga para juntar (as duas frases passam de 5 palavras), a página que ficaria menos de 0,6 s no ar recebe uma ou duas
    palavras da vizinha, num ponto que não separa o que anda junto."""
    S = OV.S
    pal = _dita("Então, gente. Chega logo pra banca que hoje tem.", passo=0.2, dur=0.18)      # «Então gente»: 0,4 s até a seguinte
    pags = OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))
    assert _textos(pags) == ["Então gente Chega", "logo pra banca", "que hoje tem"] and min(_no_ar(pags)) >= S.LEITURA_MIN
    # cede quantas faltam para a página deixar de piscar (duas aqui, três com a fala mais rápida), nunca mais que isso
    pal = _dita("Olha. Banana prata madura boa hoje.", passo=0.2, dur=0.18)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))) == ["Olha Banana prata", "madura boa hoje"]
    pal = _dita("Olha. Banana prata madura boa hoje.", passo=0.15, dur=0.13)
    assert _textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))) == ["Olha Banana prata madura", "boa hoje"]
    # não cede no meio do que anda junto («200 ml» fica inteiro): passa as duas ou nenhuma
    pal = _dita("Olha. 200 ml por 49 centavos hoje aqui viu.", passo=0.2, dur=0.18)
    junto = " | ".join(_textos(OV.paginas_cineticas(pal, marcas=S.marcas_das_palavras(pal))))
    assert "200 ml" in junto and "49 centavos" in junto


def test_leitura_minima_um_caso_por_regra():
    S = OV.S

    def paginas(bruto, passo, por=5):
        pal = _dita(bruto, passo=passo, dur=passo - 0.02)
        return _textos(OV.paginas_cineticas(pal, por, marcas=S.marcas_das_palavras(pal)))

    # «Viu?» depois do ponto não abre página: vai com a frase de antes mesmo com tempo de sobra para ler
    assert paginas("Banca boa. Viu?", 0.3, 3) == ["Banca boa Viu"]
    assert paginas("Banca boa. Hoje?", 0.3, 3) == ["Banca boa", "Hoje"]              # palavra qualquer fica na página dela
    # a vizinha não cede no meio do que anda junto: «é boa» fica inteiro, e a página curta fica como está
    assert paginas("A oferta é boa.", 0.2, 3) == ["A oferta", "é boa"]
    # duas chaves nunca juntam numa página (a segunda chave abriria página de novo, num lugar pior: «Banca | boa Viu»)
    assert paginas("Banca* boa. Viu*?", 0.12, 4) == ["Banca boa", "Viu"]
    # a frase curta puxa a de depois; pendurar na de trás custa mais
    assert paginas("O que tem hoje? Vinho. Serrano, viu, gente?", 0.17) == ["O que tem hoje", "Vinho Serrano viu gente"]
    # nunca passa das palavras por página para juntar
    assert all(len(p.split()) <= 3 for p in paginas("Vinho. Serrano, viu, gente? Chega.", 0.15, 3))
    # com tempo para ler cada frase fica na página dela; com a fala rápida «Olha.» junta na de depois; e sem pontuação presa
    # (EDL antigo, 4 campos) a página é a de sempre, cheia até 5
    assert paginas("Olha. Hoje tem banana. Chega.", 0.7) == ["Olha", "Hoje tem banana", "Chega"]
    assert paginas("Olha. Hoje tem banana. Chega.", 0.2) == ["Olha Hoje tem banana", "Chega"]
    antigo = [w[:4] for w in _dita("Olha. Hoje tem banana. Chega.", passo=0.2, dur=0.18)]
    assert _textos(OV.paginas_cineticas(antigo)) == ["Olha Hoje tem banana Chega"]


def test_leitura_minima_nas_legendas_cinema_e_padrao():
    pal = _dita("Vinho. Serrano, viu, gente? É, de um litro.", passo=0.2, dur=0.18)
    marcas = OV.S.marcas_das_palavras(pal)
    assert _textos(OV.paginas_cinema(pal, 6, marcas)) == ["Vinho Serrano viu gente", "É de um litro"]
    assert min(_no_ar(OV.paginas_cinema(pal, 6, marcas))) >= 0.6
    for modelo in ("legenda_cinema", "legenda"):
        edl = _edl(pal)
        edl["legendas"]["modelo"] = modelo
        assert all(d >= 0.6 for _, d in _paginas_e_tempos(edl)[:-1]), (modelo, _paginas_e_tempos(edl))
    # com tempo para ler cada frase fica na página dela (cinema), e a segunda palavra-chave continua separando
    lenta = _dita("Vinho bom. Serrano, viu, gente?", passo=0.4, dur=0.3)
    assert _textos(OV.paginas_cinema(lenta, 6, OV.S.marcas_das_palavras(lenta))) == ["Vinho bom", "Serrano viu gente"]
    duas = _dita("Vinho*. Serrano*, viu, gente?", passo=0.2, dur=0.18)
    assert _textos(OV.paginas_cinema(duas, 6, OV.S.marcas_das_palavras(duas)))[0] == "Vinho"


def test_legenda_padrao_nunca_tem_duas_paginas_no_ar():
    """Com fim de frase e fala sem pausa, a página de uma frase acabava 0,02 s depois da última palavra e a seguinte nascia 0,05 s
    antes da primeira: duas camadas no ar por 0,07 s."""
    pal = _dita("Hoje tem banana prata na banca. Chega mais perto pessoal amigo.", passo=0.3, dur=0.3)
    edl = _edl(pal)
    edl["legendas"]["modelo"] = "legenda"
    cams = OV.camadas_legenda(edl)
    assert len(cams) == 2 and cams[1]["de"] >= cams[0]["ate"]


def test_kit_e_motor_dao_as_mesmas_paginas_na_leitura_minima(tmp_path):
    S = OV.S
    casos = [(_dita(b, passo=p, dur=p - 0.02), por) for b, p, por in (
        ("Vinho. Serrano, viu, gente? É, de um litro.", 0.2, 5), ("Então, gente. Chega pra banca. Viu? Tá bom.", 0.15, 5),
        ("O que tem hoje? Vinho. Serrano, viu, gente?", 0.17, 5), ("Então, gente. Chega logo pra banca que hoje tem.", 0.2, 5),
        ("Olha. 200 ml por 49 centavos hoje aqui viu.", 0.2, 5), ("Vinho*. Serrano*, viu, gente?", 0.2, 5),
        ("Já que é a oferta do dia, vamos lá. O que tem hoje? Suco.", 0.11, 5), ("Olha. Bom. Né? Vem. Já.", 0.12, 3))]
    r = random.Random(7)
    for seed in range(120):                                       # fala rápida com muita pontuação: onde a leitura mínima trabalha
        pal, t = [], 0.0
        for k in range(30 + seed % 25):
            dur = r.choice((0.06, 0.1, 0.14, 0.2))
            pal.append([round(t, 3), round(t + dur, 3), r.choice(VOCAB), 1 if r.random() < 0.1 else 0, r.choice((0, 0, 0, 1, 2, 2, 3)) if k else 0])
            t += dur + (r.choice((0.5, 0.9)) if r.random() < 0.08 else 0.01)
        casos.append((pal, (2, 3, 4, 5, 6)[seed % 5]))
    entrada = [{"ws": [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in pal], "marcas": S.marcas_das_palavras(pal), "por": por}
               for pal, por in casos]
    js = (KIT / "kit" / "sentido.js").as_uri()
    kit = _node(f"import * as S from '{js}'; const casos = {json.dumps(entrada)};"
                "console.log(JSON.stringify({ faixas: casos.map((c) => S.faixas(c.ws, c.por, { marcas: c.marcas })),"
                " semChave: casos.map((c) => S.faixas(c.ws, c.por, { porChave: false, marcas: c.marcas })),"
                " limites: casos.map((c) => S.limites(c.ws, c.marcas)), MIN: [S.LEITURA_MIN, S.LEITURA_PALAVRA, S.LEITURA_SOBRA] }));", tmp_path)
    juntou = 0
    for k, (pal, por) in enumerate(casos):
        m = S.marcas_das_palavras(pal)
        assert kit["faixas"][k] == S.faixas(pal, por, True, m), k
        assert kit["semChave"][k] == S.faixas(pal, por, False, m), k
        L = S.limites([S._v(w) for w in pal], m)
        assert kit["limites"][k] == L, k
        juntou += sum(1 for a, b in S.faixas(pal, por, False, m) if any(L[i] == 2 for i in range(a + 1, b)))
    assert juntou > 50                                             # a prova passa mesmo pela regra nova
    assert kit["MIN"] == [S.LEITURA_MIN, S.LEITURA_PALAVRA, S.LEITURA_SOBRA]
    # e o kit não parte de novo a página juntada que o motor manda (ele não recebe as marcas)
    paginas = [(p, por) for pal, por in casos for p in OV.paginas_cineticas(pal, por, marcas=S.marcas_das_palavras(pal))]
    entrada = [{"ws": [{"t": w[2], "i": w[0], "f": w[1], "chave": bool(w[3])} for w in p], "por": por} for p, por in paginas]
    kit = _node(f"import * as S from '{js}'; console.log(JSON.stringify({json.dumps(entrada)}.map((c) => S.faixas(c.ws, c.por))));", tmp_path)
    assert all(f == [[0, len(p)]] for f, (p, _) in zip(kit, paginas))


# ------------------------------------------------------------------ 9. um caso por regra (cada um falha sem a regra dele)
def test_regra_rs_com_o_numero_e_dois_por_um():
    # «R$» é a 5ª palavra: sem a regra a página enchia e o cifrão ficava de um lado e o preço do outro
    assert _textos(OV.paginas_cineticas(_fala("hoje a cesta sai R$ 2,99 na feira"))) == ["hoje a cesta sai", "R$ 2,99 na feira"]
    assert OV.S.gruda([OV.S._v(w) for w in _fala("sai R$ 2,99")], 2, 0, 3) == 2
    # «dois» é a 5ª palavra: «dois por um» não se parte
    assert _textos(OV.paginas_cineticas(_fala("hoje na banca leve dois por um viu"))) == ["hoje na banca leve", "dois por um viu"]
    ws = [OV.S._v(w) for w in _fala("leve dois por um")]
    assert OV.S.gruda(ws, 2, 0, 4) == 2 and OV.S.gruda([OV.S._v(w) for w in _fala("leve dois por aqui")], 2, 0, 4) == 0


def test_regra_o_corte_evita_pagina_so_de_palavra_vazia_e_palavra_orfa():
    """O corte da frase longa prefere outro ponto a deixar uma página só de palavra vazia, antes ou depois dele (essa página não é
    desenhada e as palavras sumiriam da tela), e a deixar uma palavra órfã na página seguinte."""
    S = OV.S
    so_vazias = lambda pags: [p for p in pags if all(S.vazia(w) for w in p.split())]     # noqa: E731
    pags = _textos(OV.paginas_cineticas(_fala("banana madura é", passo=0.4, dur=0.3), 2))   # encher (2 + 1) deixava «é» sozinho
    assert pags == ["banana", "madura é"] and not so_vazias(pags)
    pags = _textos(OV.paginas_cineticas(_fala("e já vamos chegar", passo=0.4, dur=0.3), 3))  # «e já» não abre a frase sozinho
    assert pags == ["e já vamos", "chegar"] and not so_vazias(pags)
    assert _textos(OV.paginas_cineticas(_fala("Hoje tem banana prata", passo=0.4, dur=0.3), 3)) == ["Hoje tem", "banana prata"]


def test_regra_contagem_solta_vizinhos_e_voz_de_tras():
    """Cada vizinho de preço ou de quantidade desmente a contagem mesmo na voz de trás; e a voz de trás faz contagem do número que,
    pelo texto, não seria (minúscula, fala corrida)."""
    S = OV.S

    def na_voz(txt, palavra):
        p = _fala(txt)
        i = next(k for k, w in enumerate(p) if w[2] == palavra)
        return S.contagem_solta(p, i, (), [[p[0][0] - 0.1, p[-1][1] + 0.1]]), S.contagem_solta(p, i)

    assert na_voz("tá bom sete tá na feira", "sete") == (True, False)        # a voz de trás decide (sem ela: minúscula, corrida)
    assert na_voz("custa 4 reais só", "4")[0] is False                        # unidade de preço DEPOIS
    assert na_voz("são seis unidades na caixa", "seis")[0] is False           # unidade DEPOIS
    assert na_voz("olha dois por um hoje", "dois")[0] is False                # «por» DEPOIS (número de oferta)
    assert na_voz("olha 4 99 só", "4")[0] is False                            # outro número DEPOIS
    assert na_voz("olha lá tem quatro", "quatro")[0] is False                 # «tem» ANTES
    assert na_voz("hoje pague 2", "2")[0] is False                            # «pague» ANTES
    assert na_voz("só por seis", "seis")[0] is False                          # «por» ANTES
    assert na_voz("faltam três ofertas irmão", "três")[0] is False            # nome logo DEPOIS: quantidade
    # pelas marcas: frase de uma palavra só é contagem; o mesmo número dentro da frase não é
    solta = _dita("tá bom. Seis! Tá na oferta.")
    assert S.contagem_solta(solta, 2, S.marcas_das_palavras(solta)) and not S.contagem_solta(solta, 3, S.marcas_das_palavras(solta))
    dentro = _dita("tá bom, seis tá na oferta.")
    assert not S.contagem_solta(dentro, 2, S.marcas_das_palavras(dentro))
    # número que responde a pergunta e número repetido em seguida como preço não são contagem
    resp = _dita("Quanto custa? Cinco. Tá barato.")
    assert not S.contagem_solta(resp, 2, S.marcas_das_palavras(resp))
    rep = _dita("Vinte. Vinte reais só.")
    assert not S.contagem_solta(rep, 0, S.marcas_das_palavras(rep))
    conta = _dita("Tá bom. Cinco. Tá barato.")
    assert S.contagem_solta(conta, 2, S.marcas_das_palavras(conta))


def test_gancho_do_contador_exige_a_ordem_da_contagem():
    S = OV.S
    pal = _dita("apenas 12,99, tá bom? Quatro! Temos milho de pipoca, 2,99 da marca Boa. Seis! Tá na oferta do dia. Sete! Chega mais.")
    m = S.marcas_das_palavras(pal)
    assert [pal[i][2] for i in S.sequencia_de_contagem(pal, m)] == ["Quatro", "Seis", "Sete"]
    um = _dita("Quanto leva? | Tá bom. Cinco. Tá barato hoje.")
    assert S.contagem_solta(um, 4, S.marcas_das_palavras(um)) and S.sequencia_de_contagem(um, S.marcas_das_palavras(um)) == []
    fora = _dita("Tá bom. Seis! Chega mais. Quatro! Vem pra cá. Sete!")           # «quatro» depois de «seis» não é a contagem subindo
    assert [fora[i][2] for i in S.sequencia_de_contagem(fora, S.marcas_das_palavras(fora))] == ["Seis", "Sete"]
    assert S.valor_de_contar("quatro") == 4 and S.valor_de_contar("7") == 7 and S.valor_de_contar("2,99") is None


def test_a_contagem_do_filme_vira_contador_ou_sai_da_legenda():
    """Regra 3 da produção («contagem como fala solta: vira contador ou sai»): os números da contagem (soltos e subindo) não são
    desenhados na legenda, em nenhum estilo; continuam em `legendas.palavras` para o contador e para o QA. Antes: «Boa Seis»,
    «tá bom Quatro» e, na primeira volta, uma página só de «Quatro» que piscava 0,3 s."""
    fala = "apenas 12,99, tá bom? Quatro! Temos milho de pipoca, 2,99 da marca Boa. Seis! Tá na oferta do dia. Sete! Chega mais."
    for modelo in ("legenda_cinetica", "legenda_cinema", "legenda"):
        edl = _edl(_dita(fala, passo=0.25, dur=0.22))
        edl["legendas"]["modelo"] = modelo
        na_tela = " ".join(_paginas_do_filme(edl)).split()
        assert not {"Quatro", "Seis", "Sete"} & set(na_tela) and {"12,99", "2,99", "milho", "Chega"} <= set(na_tela), modelo
        assert sum(1 for w in edl["legendas"]["palavras"] if w[2] in ("Quatro", "Seis", "Sete")) == 3
    paginas = _paginas_do_filme(_edl(_dita(fala, passo=0.25, dur=0.22)))
    assert "2,99 da marca Boa" in paginas and "Tá na oferta do dia" in paginas, paginas
    # um número solto que não faz sequência não é a contagem do filme: fica na tela
    um = _edl(_dita("Tá bom. Cinco. Tá barato hoje.", passo=0.4, dur=0.3))
    assert "Cinco" in " ".join(_paginas_do_filme(um)).split()


def test_regra_fim_no_corte_nao_encurta_quando_o_corte_volta_para_quem_fala():
    """A fala de A por cima da imagem de B, e o corte VOLTA para A: a página é de quem está na tela agora e fica o tempo dela."""
    pal = [[2.0, 2.3, "ou", 0], [2.3, 2.6, "então", 0], [2.66, 2.92, "pega", 0], [2.92, 3.44, "banana", 1], [4.2, 4.5, "madura", 0]]
    voz = [{"id": "B1.0", "t0": 2.0, "t1": 5.0, "fonte": "A", "s0": 10.0, "s1": 13.0, "vel": 1.0}]
    planos = [{"id": "P0", "t0": 0.0, "t1": 3.65, "fonte": "B"}, {"id": "P1", "t0": 3.65, "t1": 8.0, "fonte": "A"}]
    edl = _edl(pal, voz=voz, planos=planos, fontes={"A": {"chave": "a.mp4"}, "B": {"chave": "b.mp4"}})
    banana = next(c for c in OV.camadas_legenda(edl) if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert banana["ate"] > 3.9                                    # sem a condição a página saía em 3,65 s
    planos[1]["fonte"] = "C"                                      # o corte vai para uma terceira gravação: aí a página sai no corte
    edl = _edl(pal, voz=voz, planos=planos, fontes={"A": {"chave": "a.mp4"}, "B": {"chave": "b.mp4"}, "C": {"chave": "c.mp4"}})
    banana = next(c for c in OV.camadas_legenda(edl) if any(w["p"] == "banana" for w in c["props"]["palavras"]))
    assert banana["ate"] == pytest.approx(3.65)


def test_regra_verbo_do_convite_vale_quando_o_filme_tem_outra_palavra_de_valor():
    # o filme tem preço noutra página (o resgate do filme sem nenhuma chave não entra): na página do convite a chave é o verbo
    out = resolvedor.chaves_cineticas(_fala("tá na promoção a 7,99 | Experimenta que vocês vão gostar"), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["7,99", "Experimenta"]
    out = resolvedor.chaves_cineticas(_fala("tá na promoção a 7,99 | Encontramos que vocês vão gostar"), so_valor=True)
    assert [w[2] for w in out if w[3]] == ["7,99"]                 # verbo qualquer, comprido, não vale em peça de cliente


CLIENTE = {"dona": "cliente", "slug": "mercado-x", "nome": "Mercado X", "logo": None, "cor": "vermelho", "destaque": ["melhor", "chega", "sete"],
           "destaque_preco": True}


def _resolver_falas(falas, estilo, perfil=None, fora=None):
    """Resolve de ponta a ponta com a fala sintética `falas` no segmento do meio (a direção sintética o usa inteiro)."""
    an = analise(falas=[(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"), (6.0, falas),
                        (11.0, "hoje foi um dia incrível de evento"), (22.0, "então sigam a create")])
    if fora:
        an["transcricao"]["ouvido"] = {"fora": fora}
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    d = direcao()
    if estilo:
        d["estilo"] = estilo
    kw = {"perfil": perfil} if perfil else {}
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def _grandes(edl) -> list[str]:
    return [w[2] for w in edl["legendas"]["palavras"] if len(w) > 3 and w[3]]


def test_resolvedor_em_peca_de_cliente_so_destaca_palavra_com_valor():
    """De ponta a ponta, com perfil de cliente: a palavra comprida sem valor («trabalha», «automação») não vira a palavra grande; o
    preço vira. Na peça da casa a comprida continua valendo."""
    fala = "a gente trabalha com automação por 7,99 hoje"
    for estilo in ("cinetico", "cinema"):
        cliente = _grandes(_resolver_falas(fala, estilo, CLIENTE))
        assert "7,99" in cliente and not {"trabalha", "automação", "filmagem"} & set(cliente), (estilo, cliente)
    casa = _grandes(_resolver_falas(fala, "cinetico"))
    assert {"trabalha", "automação", "filmagem"} & set(casa), casa


def test_resolvedor_produto_que_a_direcao_deu_e_palavra_de_valor():
    """Em peça de cliente o produto do dia, que o perfil não conhece, ficava sem palavra grande («Tenho ovo branco»). O produto que a
    direção deu no bloco (`produtos[].na_palavra`) e que foi dito vira palavra marcada; o que não foi dito não inventa nada."""
    fala = "a gente trabalha com tomate maduro por 7,99 hoje"
    an = analise(falas=[(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"), (6.0, fala),
                        (11.0, "hoje foi um dia incrível de evento"), (22.0, "então sigam a create")])
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()

    def grandes(produtos):
        d = direcao()
        d["estilo"] = "cinetico"
        if produtos:
            d["blocos"][1]["produtos"] = produtos
        return _grandes(resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), perfil=CLIENTE))

    assert "tomate" not in grandes(None)
    com = grandes([{"imagem": "tomate.png", "na_palavra": "tomate maduro"}])
    assert "tomate" in com or "maduro" in com, com
    assert "7,99" in com                                            # o preço continua sendo a palavra grande da página dele
    assert "abacaxi" not in grandes([{"imagem": "abacaxi.png", "na_palavra": "abacaxi"}])       # não foi dito: nada aparece


def test_resolvedor_tira_o_destaque_da_contagem_dita_pela_voz_de_tras():
    """«7» marcado pelo perfil (número é preço), dito em fala corrida: só a voz de trás (`ouvido.fora` da análise) diz que é
    contagem de quem filma. Nos três estilos de legenda ele perde o destaque e a página não o mistura com quem aparece."""
    fala = "tá bom 7 temos banana prata hoje"                      # «7»: 3ª palavra do segmento, de 6,68 a 6,98 s na fonte
    for estilo in ("cinetico", "cinema", None):
        sem = _resolver_falas(fala, estilo, CLIENTE)
        assert "7" in _grandes(sem), estilo                        # sem a voz de trás, o número marcado pelo perfil (preço) fica
        com = _resolver_falas(fala, estilo, CLIENTE, fora=[[6.6, 7.0]])
        assert com["legendas"]["vozes"] and "7" not in _grandes(com), estilo
        pal = com["legendas"]["palavras"]
        i = next(k for k, w in enumerate(pal) if w[2] == "7")
        assert pal[i][4] == 3 and pal[i + 1][4] == 3, estilo       # a troca de voz presa às palavras: página nova dos dois lados
        if estilo == "cinetico":
            assert "7" in _paginas_do_filme(com)                   # numa página só dele


def test_resolvedor_legenda_padrao_nao_destaca_palavra_fraca_do_perfil():
    """O bordão do perfil («chega», «melhor») marcado palavra por palavra não vira destaque na legenda padrão."""
    edl = _resolver_falas("o melhor vinho chega hoje por 7,99", None, CLIENTE)
    grandes = _grandes(edl)
    assert edl["legendas"]["modelo"] not in ("legenda_cinetica", "legenda_cinema")
    assert "7,99" in grandes and not {"melhor", "chega"} & set(grandes), grandes


def test_escolha_da_palavra_grande_le_o_filme_uma_vez(monkeypatch):
    """`contagem_solta` refazia as palavras e os limites do filme a cada palavra consultada (2.400 palavras: de 0,01 s para 7,6 s)."""
    S = OV.S
    pal = _dita(" ".join(["Hoje tem banana prata, viu? Quatro! Leva dois por 7,99."] * 40))
    n = {"limites": 0}
    de_verdade = S.limites

    def conta(*a, **k):
        n["limites"] += 1
        return de_verdade(*a, **k)

    monkeypatch.setattr(S, "limites", conta)
    out = resolvedor.chaves_cineticas(pal, marcas=S.marcas_das_palavras(pal), so_valor=True)
    assert n["limites"] <= 4 and sum(1 for w in out if w[3]) >= 40       # antes: uma vez por palavra (mais de 400 aqui)
    n["limites"] = 0
    resolvedor.sem_valor_fora(pal, S.marcas_das_palavras(pal))
    OV.marcas_de_sentido({"legendas": {"palavras": pal}})
    assert n["limites"] <= 4


def test_legenda_refeita_pelo_segundo_ouvido_escolhe_a_palavra_grande_como_o_resolvedor():
    """O conserto do segundo ouvido escolhia a palavra grande só com `pode_destacar`, em páginas de 5 sem pontuação: «chega» e
    «melhor» podiam voltar a ser a palavra gigante. Agora é a mesma escolha do resolvedor, com as marcas presas às palavras."""
    from motor.etapas import legenda_ouvido as LO
    def refeita(marca):
        pal = _dita("o melhor abacaxi, chega hoje. Leva por 7,99, viu?", t0=0.6)
        for w in pal:
            w[3] = 1 if w[2] in ("melhor", "chega", "7,99") else 0  # como o conserto antigo deixava: três «grandes»
        edl = _filme_falado(pal)
        edl["origem"] = {"marca": marca} if marca else {}
        LO._escolha_do_resolvedor(edl, [(0.5, 8.5)])
        return edl

    edl = refeita({"dona": "cliente", "nome": "Mercado X"})
    assert _grandes(edl) == ["7,99"]                               # peça de cliente: só palavra com valor
    assert _grandes(refeita(None)) == ["abacaxi", "7,99"]          # peça da casa: a comprida que não é fraca também vale
    valor = resolvedor.valor_do_edl(edl)
    assert valor["so_valor"] and valor["fortes"] == frozenset(("mercado", "x")) and valor["por_pagina"] == 5
    assert valor["marcas"] == OV.marcas_de_sentido(edl)
    # as palavras por página do estilo do acervo entram na escolha (a página de 3 tem a chave dela)
    edl["legendas"]["acervo"] = {"id": "x", "modelo": "legenda_cinetica", "props": {"porPagina": 3}}
    assert resolvedor.valor_do_edl(edl)["por_pagina"] == 3
    longo = _fala("banana 2,99 maçã 3,99 pera 4,99 uva 5,99")
    cinco = [w[2] for w in resolvedor.chaves_cineticas(longo, so_valor=True) if w[3]]
    tres = [w[2] for w in resolvedor.chaves_cineticas(longo, so_valor=True, por_pagina=3) if w[3]]
    assert len(tres) > len(cinco) >= 1, (cinco, tres)
    # fora das peças refeitas nada muda
    pal2 = _dita("o melhor vinho, chega hoje. | Leva por 7,99, viu?", t0=0.6)
    for w in pal2:
        w[3] = 1 if w[2] in ("melhor", "7,99") else 0
    edl2 = _filme_falado(pal2)
    edl2["origem"] = {"marca": {"dona": "cliente", "nome": "Mercado X"}}
    LO._escolha_do_resolvedor(edl2, [(pal2[5][0] - 0.1, 8.5)])
    assert _grandes(edl2) == ["melhor", "7,99"]


# ------------------------------------------------------------------ 10. conserto da junção das três frentes (22/12)
def _cartao(i, de, ate, texto, na_palavra=None, prefixo="oferta"):
    return {"id": f"{prefixo}_B1_{i}", "modelo": "palavra_tela", "de": de, "ate": ate, "props": {"texto": texto, "cor": "vermelho"},
            "ancora": {"na_palavra": na_palavra or texto, "t_palavra": de + 0.1, "achou": True}}


def _grandes_na_tela(edl) -> list[str]:
    # (23/12: o artigo que ficaria sozinho em cima da palavra grande entra nela: «e 99»)
    return [w["p"].strip("*~").split()[-1] for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"] if w.get("chave") or w["p"].startswith("*")]


@pytest.mark.parametrize("modelo", ["legenda_cinetica", "legenda"])
def test_um_estilo_so_para_preco_e_produto(modelo):
    """Regra 5 da produção. Com o apoio de fala no filme (camadas oferta_/preco_), a legenda não faz um segundo estilo de preço nem
    de nome de produto: o «10» gigante de «por 10 reais» saía 4 s depois do «R$ 10,99» do cartão, e «milho» âmbar 0,6 s antes do
    «MILHO» vermelho."""
    pal = _dita("Temos goiaba* de mesa. | Leva por 10* reais* e 99* centavos*, viu? | E a pitanga* tá madura.", t0=0.5)
    t_goiaba = pal[1][0]
    cartoes = [_cartao(0, 20.0, 21.4, "GOIABA", "goiaba de mesa"), _cartao(0, 21.5, 22.9, "R$ 10,99", prefixo="preco")]
    com = _edl(pal, motion=cartoes, legendas={"modelo": modelo})
    sem = _edl(pal, legendas={"modelo": modelo})
    assert _grandes_na_tela(com) == ["pitanga"]                    # o produto sem cartão continua grande; preço, número e «goiaba» não
    assert {"goiaba", "10", "99", "pitanga"} <= set(_grandes_na_tela(sem))      # filme sem apoio de fala: como sempre
    assert [w[2] for w in pal if w[3]] == ["goiaba", "10", "reais", "99", "centavos", "pitanga"] and pal[1][0] == t_goiaba   # o EDL não muda
    assert OV.sem_destaque_de_oferta(sem, pal) is pal


def test_sobra_da_frase_partida_pelo_cartao_nao_vira_pagina():
    """A camada de nome/preço tira da legenda as palavras que caem debaixo dela; o resto da frase virava página solta («É» 0,21 s,
    «Tem», «apenas», «do horti») ou colava na frase seguinte («um litro o melhor vinho»)."""
    pal = _dita("Tem o suco de uva, apenas 9,99, tá bom? É, de um litro. O melhor suco, é, o suco da serra. "
                "Leva a goiaba madura, tá na oferta do dia, viu?", t0=1.0)
    def t(palavra, vez=0):                                          # quando começa a `vez`-ésima «palavra» da fala
        return [w[0] for w in pal if w[2] == palavra][vez]

    cartoes = [_cartao(0, t("o") - 0.1, t("apenas") - 0.26, "SUCO DE UVA", "suco de uva"),               # cobre «o suco de uva»
               _cartao(0, t("9,99") - 0.1, t("tá") - 0.26, "R$ 9,99", prefixo="preco"),                   # cobre «9,99»
               _cartao(1, t("É") - 0.1, t("um") - 0.26, "UVA", "uva"),                                    # cobre «É de»
               _cartao(2, t("a") - 0.1, t("tá", 1) - 0.26, "GOIABA", "goiaba madura")]                    # cobre «a goiaba madura»
    for modelo in ("legenda_cinetica", "legenda", "legenda_cinema"):
        pags = _paginas_do_filme(_edl(pal, motion=cartoes, legendas={"modelo": modelo}))
        junto = " | ".join(pags)
        for sobra in ("Tem", "apenas", "tá bom", "um litro", "Leva"):
            assert sobra not in junto, (modelo, pags)
        # o pedaço que ainda diz alguma coisa fica, e nada mais: a fala desenhada é só esta
        assert " ".join(pags) == "O melhor suco é o suco da serra tá na oferta do dia viu", (modelo, pags)
    # sem cartão nenhum a frase sai inteira; e as palavras continuam todas no EDL
    assert "Tem o suco de uva" in " ".join(_paginas_do_filme(_edl(pal))) and len(pal) == 31, len(pal)
    # a conta, direto: menos de 3 palavras ou menos de 2 com conteúdo sai; «né» não abre e o artigo não fecha o pedaço que fica
    fala = _dita("chega na banca do seu Zé, né, que hoje a laranja doce tá de graça, viu?")
    k = {w[2]: n for n, w in enumerate(fala)}
    sob = lambda a, b: [(fala[a][0] - 0.1, fala[b][1])]                                    # noqa: E731
    marcas = OV.S.marcas_das_palavras(fala)
    assert _textos([OV.fora_do_cartao(fala, sob(k["seu"], k["Zé"]), marcas)]) == ["chega na banca que hoje a laranja doce tá de graça viu"]
    assert _textos([OV.fora_do_cartao(fala, sob(k["seu"], k["Zé"]), marcas, sobras=False)]) == ["chega na banca né que hoje a laranja doce tá de graça viu"]
    assert _textos([OV.fora_do_cartao(fala, sob(k["na"], k["doce"]), marcas)]) == [""]      # «chega» e «tá de graça viu»: não dizem nada sozinhos
    curta = _dita("goiaba madura, leva hoje a caixa fechada")                              # duas palavras, as duas com conteúdo: ainda é sobra
    assert OV.fora_do_cartao(curta, [(curta[2][0] + 0.2, curta[-1][1])], OV.S.marcas_das_palavras(curta)) == []
    assert _textos([OV.fora_do_cartao(curta, [(curta[3][0] + 0.2, curta[-1][1])], OV.S.marcas_das_palavras(curta))]) == ["goiaba madura leva"]


def test_hesitacao_sai_e_o_verbo_fica():
    """«O melhor vinho, é, o vinho da serra» perdia o verbo («o melhor vinho / o vinho da serra»); e o «É.» que a transcrição deixou
    sozinho ficava 0,2 s na tela na legenda padrão."""
    def frase(bruto):
        p = _dita(bruto)
        return " ".join(w[2] for w in OV.sem_hesitacao(p, OV.S.marcas_das_palavras(p)))

    assert frase("O melhor suco, é, o suco da serra.") == "O melhor suco é o suco da serra"          # verbo: fica
    assert frase("tá na oferta do dia, é, tenho suco de uva.") == "tá na oferta do dia tenho suco de uva"   # quem procura a palavra: sai
    assert frase("Temos caqui de, é, caqui de mesa.") == "Temos caqui de caqui de mesa"
    assert frase("É, de um litro.") == "É de um litro"                                               # «é de um litro»: verbo
    assert frase("que é a doce, crocante. É. Muito boa.") == "que é a doce crocante Muito boa"      # o «É.» sozinho sai
    assert frase("é chega pra hoje") == "é chega pra hoje"                                           # sem pontuação em volta ninguém mexe
    # na legenda padrão, página só de palavra vazia ou de hesitação não é desenhada (a cinética já não desenhava)
    pal = _dita("chega pra banca | é | que hoje tem caqui")
    assert _paginas_do_filme(_edl(pal, legendas={"modelo": "legenda"})) == ["chega pra banca", "que hoje tem caqui"]


def test_quem_tira_palavra_passa_a_marca_de_fim_de_frase_para_a_seguinte():
    """A marca de fim de frase mora na PRIMEIRA palavra da frase. Tirando essa palavra (duvidosa, preço proibido, segunda escuta), a
    marca ia embora e a página juntava duas frases: «chega pra loja tenho | suco hoje Então vem»."""
    S = OV.S
    pal = _dita("chega pra loja. Lombo tenho suco hoje. Então vem")
    k = next(n for n, w in enumerate(pal) if w[2] == "Lombo")
    sem = S.sem_palavras(pal, {k})
    assert [w[2] for w in sem] == [w[2] for w in pal if w[2] != "Lombo"] and sem[k][2] == "tenho" and sem[k][4] == 2
    assert pal[k + 1][4] == 0 and len(pal) == 9                                    # lista nova: a de entrada não muda
    for modelo in ("legenda_cinetica", "legenda"):
        antes = _paginas_do_filme(_edl(pal, legendas={"modelo": modelo}))
        depois = _paginas_do_filme(_edl(sem, legendas={"modelo": modelo}))
        assert depois == [p for p in (" ".join(x for x in a.split() if x != "Lombo") for a in antes) if p], (modelo, antes, depois)
    # vale a maior marca das tiradas em sequência; a palavra de 4 campos que herda ganha o 5º; sem marca nada muda
    assert [w[4] for w in S.sem_palavras(_dita("um, dois. três quatro"), {1, 2})] == [0, 2]
    quatro = [[0.0, 0.2, "a", 0, 0], [0.3, 0.5, "b", 0, 2], [0.6, 0.8, "c", 0]]
    assert S.sem_palavras(quatro, {1}) == [[0.0, 0.2, "a", 0, 0], [0.6, 0.8, "c", 0, 2]] and quatro[2] == [0.6, 0.8, "c", 0]
    assert S.sem_palavras(_fala("a b c"), {1}) == [w for n, w in enumerate(_fala("a b c")) if n != 1]
    # os passos que tiram palavra depois do resolvedor usam a função: o preço proibido...
    from motor.etapas import conserto_local as CL
    from motor.etapas import preco_proibido as PP
    edl = _filme_falado(_dita("tá na ação. 9,99 leva o suco de uva", t0=1.0))
    assert PP.aplicar(edl, {"texto": "sem preço na tela"}) and [(w[2], w[4]) for w in edl["legendas"]["palavras"]][2:4] == [("ação", 0), ("leva", 2)]
    # ...e a palavra que não cabe em nenhuma fala
    edl = _filme_falado(_dita("tá na ação. Olha leva o suco", t0=1.0))
    edl["legendas"]["palavras"][3][0], edl["legendas"]["palavras"][3][1] = 30.0, 30.2      # «Olha» fora de qualquer peça de voz
    assert CL.encaixar_legenda_na_voz(edl) and [(w[2], w[4]) for w in edl["legendas"]["palavras"]][2:4] == [("ação", 0), ("leva", 2)]


def test_filme_antigo_sai_igual():
    """O filme resolvido e montado antes da régua de leitura (sem `legendas.leitura`, encaixado pelo passo do rosto antigo) fica
    com a legenda de antes quando é remontado: a quebra contada, a letra do estilo, sem aperto. O açougue v14 remontado saía com
    55 páginas no lugar de 49 e a letra de 70 para 92 px, sem ninguém olhar."""
    import numpy as np
    from test_texto_fora_do_rosto import Detector

    from motor.etapas.montagem import rostos as RO
    pal = _fala("é tenho refrigerante 200 ml 49 centavos vem para a banca meu amigo")
    antigo = {**_edl(pal, legendas={"aperto_trechos": [[0.0, 9.0, 3, 0]]}), "origem": {"texto_rosto": {"algo": "tr3"}}}
    assert OV.regua_de_antes(antigo) and not OV.regua_de_antes(_edl(pal))
    cams = OV.camadas_legenda(antigo)
    # a quebra contada de antes, com o defeito dela («ml 49»): é o filme que foi aprovado assim
    assert [" ".join(w["p"] for w in c["props"]["palavras"]) for c in cams] == ["é tenho refrigerante 200", "ml 49 centavos vem para", "a banca meu amigo"]
    assert all("tamanho" not in c["props"] for c in cams)                     # a letra do estilo (72 px do kit), sem piso
    assert _paginas_do_filme(antigo) == _textos(OV._paginas_contadas(pal))
    # a marca manda: o resolvedor grava "2212" e o filme novo tem a régua nova mesmo depois de encaixado; "antes" segura o antigo
    novo = {**antigo, "legendas": {**antigo["legendas"], "leitura": OV.LEITURA_NOVA}}
    assert not OV.regua_de_antes(novo) and all(c["props"]["tamanho"] == 92 for c in OV.camadas_legenda(novo))
    assert "200 ml" in " | ".join(_paginas_do_filme(novo)) and max(len(c["props"]["palavras"]) for c in OV.camadas_legenda(novo)) <= 3
    assert OV.regua_de_antes({"legendas": {"palavras": pal, "leitura": "antes"}, "origem": {"texto_rosto": {"algo": RO.ALGO}}})
    esquema = json.loads((KIT.parent / "schemas" / "edl.schema.json").read_text(encoding="utf-8"))["properties"]["legendas"]["properties"]
    assert esquema["leitura"]["enum"] == ["2212", "antes"]
    # a padrão de antes: linha a cada 3 palavras contadas, sem piso
    padrao = {**_edl(pal, legendas={"modelo": "legenda", "tamanho": 60}), "origem": {"texto_rosto": {"algo": "tr2"}}}
    c = OV.camadas_legenda(padrao)[0]
    assert c["props"]["tamanho"] == 60 and [k for k, w in enumerate(c["props"]["palavras"]) if w["quebra"]] == [3, 6, 9, 12]
    # o passo do rosto: o filme antigo com a marca do passo de antes ainda válida não é encaixado de novo (a altura fica) e ganha a
    # marca "antes"; a impressão de antes é a de antes (sem o aperto na conta)
    filme = _filme_com_rosto()
    filme["origem"] = {"texto_rosto": {"algo": "tr3", "marca": RO.marca(filme, "tr3")}}
    assert RO.marca(filme, "tr3") != RO.marca(filme)
    rel = RO.encaixar(filme, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    assert rel == {"pulado": True, "motivo": "já encaixado"} and filme["legendas"]["leitura"] == "antes" and filme["legendas"]["y"] == 0.74
    # mexeram no filme (agora com palavra grande, que cruza o rosto): o passo roda, sem apertar (a régua de antes não tem piso nem
    # aperto) e o filme continua com a régua de antes
    filme["legendas"]["palavras"] = _fala("banana fresquinha selecionada* chegou agora", t0=0.3, passo=0.34, dur=0.3)
    rel = RO.encaixar(filme, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    assert not rel.get("pulado") and "aperto_trechos" not in filme["legendas"] and OV.regua_de_antes(filme)
    cams = OV.camadas_legenda(filme)
    assert all("tamanho" not in c["props"] for c in cams) and [w["p"] for c in cams for w in c["props"]["palavras"] if w.get("chave")] == ["selecionada"]


def test_o_resolvedor_grava_a_regua_de_leitura():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    loja = Loja()
    for estilo in ("cinetico", "cinema", None):
        d = direcao()
        if estilo:
            d["estilo"] = estilo
        edl = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
        assert validar.erros("edl", edl) == []
        assert edl["legendas"]["leitura"] == OV.LEITURA_NOVA == "2212" and not OV.regua_de_antes(edl), estilo
        assert validar.erros("edl", {**edl, "legendas": {**edl["legendas"], "leitura": "antes", "aperto_trechos": [[0.0, 2.0, 3, 0, 1]]}}) == []
        assert validar.erros("edl", {**edl, "legendas": {**edl["legendas"], "leitura": "amanhã"}})
        # nem depois de encaixado por um passo do rosto de qualquer versão: a marca manda
        assert not OV.regua_de_antes({**edl, "origem": {"texto_rosto": {"algo": "tr3"}}})


def test_um_tamanho_so_no_filme_o_aperto_tira_a_palavra_grande_antes_de_encolher_a_letra():
    """A segunda volta mandava a letra do estilo (72 px, o tamanho reprovado) logo depois de 4 e 3 palavras por página: o filme saía
    com dois tamanhos, o pequeno na abertura. Agora o plano apertado leva menos palavras e, se preciso, sai sem a palavra grande;
    a letra menor é a última saída, só onde a outra opção é texto no rosto."""
    import numpy as np
    from test_texto_fora_do_rosto import Detector

    from motor.etapas.montagem import rostos as RO
    edl = _filme_com_rosto("banana fresquinha selecionada* chegou agora")
    rel = RO.encaixar(edl, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
    (t0, t1, por, tam, sem), = edl["legendas"]["aperto_trechos"]
    assert (t0, t1, tam, sem) == (0.0, 6.0, 0, 1) and rel["cruzamentos_previstos"]["depois"] == 0 and "sem palavra grande" in rel["resumo"]
    cams = OV.camadas_legenda(edl)
    assert {c["props"]["tamanho"] for c in cams} == {92} and not any(w.get("chave") for c in cams for w in c["props"]["palavras"])
    assert " ".join(w["p"] for c in cams for w in c["props"]["palavras"]) == "banana fresquinha selecionada chegou agora"
    esquema = json.loads((KIT.parent / "schemas" / "edl.schema.json").read_text(encoding="utf-8"))["properties"]["legendas"]["properties"]
    assert (esquema["aperto_trechos"]["items"]["minItems"], esquema["aperto_trechos"]["items"]["maxItems"]) == (4, 5)
    # a letra menor é a ÚLTIMA saída: se menos palavras por página já tira a página do miolo do rosto (a régua da conferência), a
    # letra do estilo nem é tentada, mesmo que ela cobrisse um pouco menos
    with pytest.MonkeyPatch.context() as m:
        m.setattr(RO, "APERTO_OK", -1.0)                             # nenhuma saída «zera» o custo: decide a régua do miolo
        lento = _filme_com_rosto()
        RO.encaixar(lento, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
        assert [x[3] for x in lento["legendas"]["aperto_trechos"]] == [0] and {c["props"]["tamanho"] for c in OV.camadas_legenda(lento)} == {92}
    # ...e nunca no plano em que o título do gancho está no ar (a letra pequena logo na abertura foi o que a conferência barrou)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(RO, "APERTOS", ())                                 # só sobra a letra do estilo
        so_letra, com_titulo = _filme_com_rosto(), _filme_com_rosto()
        com_titulo["motion"] = [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.0, "props": {"linhas": ["OI"], "y": 0.85}}]
        for e in (so_letra, com_titulo):
            RO.encaixar(e, None, None, detector=Detector([(0.2, 0.18, 0.6, 0.5)]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
        assert [x[3] for x in so_letra["legendas"]["aperto_trechos"]] == [72]
        assert not any(x[3] for x in com_titulo["legendas"].get("aperto_trechos") or [])
    # o 5º campo vale só no trecho dele; fora, a palavra grande continua
    pal = _fala("banana fresquinha selecionada* chegou | vem pra banca* que hoje")
    cams = OV.camadas_legenda(_edl(pal, legendas={"aperto_trechos": [[0.0, 2.0, 0, 0, 1]]}))
    assert [[w["p"] for w in c["props"]["palavras"] if w.get("chave")] for c in cams] == [[], ["banca"]]
    assert OV.aperto_do_trecho({"aperto_trechos": [[0.0, 2.0, 3, 0, 1]]}, 0.5, 1.5) == (3, 0.0, True)
    assert OV.aperto_do_trecho({"aperto_trechos": [[0.0, 2.0, 3, 72]]}, 0.5, 1.5) == (3, 72.0, False)
    # o aperto de um plano não parte a primeira página do plano seguinte (ela nasce 0,15 s antes do corte: «Por | 10 reais»)
    pal = _dita("muito boa. | Por 10 reais e 99 centavos", t0=1.0)
    corte = pal[2][0] + 0.15
    pags = _paginas_do_filme(_edl(pal, legendas={"aperto_trechos": [[0.0, corte, 2, 0]]}))
    assert pags[0] == "muito boa" and pags[1].startswith("Por 10 reais"), pags
    # e o passo mede a página também no instante em que a palavra grande nasce
    pg = {"de": 1.0, "ate": 3.0, "camada": {"props": {"palavras": [{"p": "a", "i": 1.0, "f": 1.2}, {"p": "banana", "i": 2.4, "f": 2.8, "chave": True}]}}}
    assert RO._nasce_a_grande(pg) == [2.52]


def test_com_o_titulo_do_gancho_no_ar_a_pagina_nao_leva_palavra_grande_nem_sobra_palavra_sozinha():
    """Abertura da batida: legenda, número gigante «60» e título de três linhas empilhados; e «preços» sozinho 0,42 s depois de o
    título sair (a página virava ali)."""
    pal = _fala("você tem 60* segundinhos pra passar 10* preços sem cola", t0=0.25, passo=0.26, dur=0.22)
    gancho = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": pal[7][0] - 0.02}        # o título sai logo antes de «preços»
    cams = OV.camadas_legenda(_edl(pal, motion=[gancho]))
    no_titulo = [c for c in cams if c["de"] < gancho["ate"]]
    assert no_titulo and not any(w.get("chave") for c in no_titulo for w in c["props"]["palavras"])
    assert all("tamanhoChave" not in c["props"] and c["props"]["tamanho"] == 92 for c in no_titulo)
    assert min(len(c["props"]["palavras"]) for c in cams) >= 2, _paginas_do_filme(_edl(pal, motion=[gancho]))
    # sem título a palavra grande volta
    assert _grandes_na_tela(_edl(pal)) == ["60", "10"]
    # a página que tem 2 palavras e tempo de leitura dos dois lados ainda vira quando o título sai (a de depois volta à altura normal)
    calma = _fala("você tem vinte segundinhos pra passar dez preços", t0=0.25, passo=0.5, dur=0.4)
    g2 = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": calma[2][0] - 0.1}
    viradas = OV.camadas_legenda({**_edl(calma[:5], motion=[g2])})
    assert [len(c["props"]["palavras"]) for c in viradas] == [2, 3] and "topo" in viradas[0]["props"] and "topo" not in viradas[1]["props"]
    # a página que nasce com o título já saindo (até 0,25 s juntos) espera ele sair e vai na altura normal: presa à faixa do título
    # ela ficava 1 s acima dele, em cima do rosto, com o título já fora da tela
    duas = _fala("chega pra banca | que hoje tem caqui")
    g3 = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": duas[3][0] + 0.1}
    a, b = OV.camadas_legenda(_edl(duas, motion=[g3]))
    assert "topo" in a["props"] and b["de"] == g3["ate"] and "topo" not in b["props"] and "base" not in b["props"]


def test_quem_cede_palavras_nao_fica_com_uma_palavra_so(tmp_path):
    """«Tá na ação do dia | também»: a página curta recebia «do dia» da vizinha e deixava «também» sozinho, 0,30 s no ar (o cartão
    do produto entrava logo depois)."""
    tempos = [(1.73, 1.85), (1.86, 1.91), (1.92, 2.11), (2.12, 2.32), (2.33, 2.47), (2.48, 2.76)]
    pal = [[a, b, t, 0] for (a, b), t in zip(tempos, "tá na ação do dia também".split())]
    pags = _textos(OV.paginas_cineticas(pal))
    assert pags == ["tá na ação", "do dia também"], pags
    # o kit faz a mesma conta (a camada que o motor manda não é partida de outro jeito)
    ws = [{"t": w[2], "i": w[0], "f": w[1], "chave": False} for w in pal]
    js = (KIT / "kit" / "sentido.js").as_uri()
    assert _node(f"import * as S from '{js}'; console.log(JSON.stringify(S.faixas({json.dumps(ws)}, 5)));", tmp_path) == OV.S.faixas(pal, 5) == [[0, 3], [3, 6]]


def test_a_placa_do_contador_e_obstaculo_para_o_passo_do_rosto():
    from motor.etapas.montagem import rostos as RO
    placar = {"id": "placar", "modelo": "placar", "de": 3.0, "ate": 60.0, "props": {"total": 10, "mostra": "contador"}}
    (de, ate, caixa), = RO._obstaculos({"motion": [placar]}, 1080, 1920)
    assert (de, ate) == (3.0, 60.0) and tuple(caixa) == tuple(TC.caixa_placar(placar["props"], 1080, 1920))


def test_filme_antigo_com_legenda_cinema_mantem_a_paginacao_de_antes():
    """22/12 (conferência final): 7 EDLs reais já montados, com legenda cinema, mudavam de página ao remontar («trabalhando E aí /
    eu que» virava «trabalhando E / aí eu que»). Com a prova de filme antigo vale a conta de antes; filme novo usa a de hoje."""
    from motor.etapas.montagem import overlay as OV
    ditas = ["sempre", "reais", "hoje", "na", "lá", "de", "aí", "boa", "E"]
    pal = [[round(0.25 * k, 2), round(0.25 * k + 0.2, 2), w, 0] for k, w in enumerate(ditas)]
    edl = {"duracao": 6.0, "projeto": "p", "formato": {"w": 1080, "h": 1920}, "motion": [],
           "legendas": {"modelo": "legenda_cinema", "palavras": pal}, "origem": {"texto_rosto": {"algo": "tr2"}}}
    por = OV._por_pagina(OV.estilo_do_acervo(edl, "legenda_cinema"), OV.CINEMA_POR_PAGINA)
    antes = [[w[2] for w in g] for g in OV.paginas_cinema(pal, por, None, nova=False)]
    assert antes == [["sempre", "reais", "hoje", "na"], ["lá", "de", "aí", "boa", "E"]]
    assert antes != [[w[2] for w in g] for g in OV.paginas_cinema(pal, por, None)]            # a régua de hoje quebra em outro lugar
    assert OV.regua_de_antes(edl)
    pags = [[w["p"] for w in c["props"]["palavras"]] for c in OV.camadas_legenda(edl) if c["modelo"] == "legenda_cinema"]
    assert pags == antes                                                                       # o filme já montado sai como saía


def test_a_fala_de_uma_palavra_so_fica_e_a_sobra_vazia_ao_lado_do_cartao_sai():
    """22/12 (bateria): «Oi», que é a fala inteira, sumia da legenda padrão junto com a sobra («é» ao lado do cartão)."""
    from motor.etapas.montagem import overlay as OV

    def legendas(pal, motion=()):
        edl = {"duracao": 6.0, "projeto": "p", "legendas": {"palavras": pal}, "motion": list(motion)}
        return [[w["p"] if isinstance(w, dict) else w for w in (c["props"].get("palavras") or [])] for c in OV.cena_do_edl(edl, atras=False)["camadas"]
                if c["modelo"] == "legenda"]
    assert len(legendas([[0.1, 0.4, "oi", 0]])) == 1                                             # a fala inteira
    assert len(legendas([[0.1, 0.4, "oi", 0], [1.6, 1.9, "carne", 0], [1.95, 2.3, "boa", 0]])) == 2    # isolada por pausa: fica
    cartao = [{"id": "preco_B1_0", "modelo": "palavra_tela", "de": 1.0, "ate": 2.2, "props": {"texto": "R$ 9,99"}}]
    com = legendas([[0.55, 0.75, "é", 0], [1.0, 1.4, "nove", 0], [1.45, 1.9, "noventa", 0], [3.2, 3.6, "carne", 0], [3.65, 4.0, "boa", 0]], cartao)
    assert len(com) == 1                                                                         # o «é» colado no preço coberto não é desenhado
    sobre = legendas([[0.5, 1.01, "cerveja.", 0], [1.0, 1.2, "e", 0], [3.2, 3.6, "carne", 0], [3.65, 4.0, "boa", 0]])
    assert ["e"] not in [[str(w).lower() for w in g] for g in sobre]                             # tempos sobrepostos: a sobra não volta


# ------------------------------------------------------------------ 10. a legenda não repete o rótulo que está na tela
# 22/12 (açougue v18, de 2,7 a 4,2 s): quem fala diz «carnes selecionadas»; o rótulo «CARNES SELECIONADAS» e a página «carnes
# selecionadas» ficavam um em cima do outro, 16 px de vão, na testa de quem fala. No filme aprovado o texto de apoio É a legenda
# daquela palavra. Tudo aqui com fala sintética.
MODELOS_DE_LEGENDA = ["legenda", "legenda_adesivo", "legenda_cinetica", "legenda_cinema"]


def _rotulo(titulo, de, ate, **props):
    return {"id": "texto_B1_0", "modelo": "rotulo", "de": de, "ate": ate, "props": {"titulo": titulo, "x": 60, "y": 330, "tam": 56, **props}}


def _no_ar_em(edl, t) -> str:
    """O que a legenda mostra no instante t (as palavras da página no ar que já nasceram ou vão nascer nela)."""
    return " ".join(w["p"].strip("*~").lower() for c in OV.camadas_legenda(edl) if c["de"] <= t < c["ate"] for w in c["props"]["palavras"])


@pytest.mark.parametrize("modelo", MODELOS_DE_LEGENDA)
def test_a_palavra_que_o_rotulo_escreve_nao_se_repete_na_legenda(modelo):
    pal = _fala("hoje chegou na banca muita | laranja doce pra você fazer seu suco | amanhã tem laranja de novo", t0=0.3)
    k = {w[2]: w for w in pal}
    t_lar = pal[5][0]                                               # a primeira «laranja» (a segunda é dita com o rótulo já fora)
    rot = _rotulo("LARANJA DOCE", t_lar - 0.1, t_lar + 1.6)
    com = _edl(pal, [rot], legendas={"modelo": modelo})
    sem = _edl(pal, [], legendas={"modelo": modelo})
    todas = " ".join(_paginas_do_filme(com)).lower()
    # as duas palavras do rótulo não são desenhadas enquanto ele está no ar; o resto da fala segue inteiro
    assert "doce" not in todas and todas.count("laranja") == 1 and "doce" in " ".join(_paginas_do_filme(sem)).lower()
    for t in (t_lar + 0.05, k["doce"][0] + 0.1):
        assert "laranja" not in _no_ar_em(com, t) and "doce" not in _no_ar_em(com, t), (modelo, t, _no_ar_em(com, t))
    assert "pra você fazer seu suco" in todas and "hoje chegou na banca muita" in todas.replace(" | ", " ")
    assert "laranja" in _no_ar_em(com, pal[-3][0] + 0.1)            # dita depois de o rótulo sair: é da legenda
    # o rótulo que diz OUTRA coisa não tira nada, nem o que só tem a preposição em comum
    for titulo in ("OFERTA DA SEMANA", "SUCO DE UVA · DE CASA"):
        outro = _edl(_fala("hoje tem laranja de primeira pra você", t0=0.3), [_rotulo(titulo, 0.0, 4.0)], legendas={"modelo": modelo})
        assert " ".join(_paginas_do_filme(outro)).lower().replace("*", "") == "hoje tem laranja de primeira pra você", titulo
    # a placa do produto que só tem UMA palavra em comum com a frase não é a legenda dela (batida: «BISCOITO MINI»)
    placa = _edl(_fala("é biscoito bom não é biscoito ruim", t0=0.3), [_rotulo("BISCOITO MINI", 0.0, 4.0)], legendas={"modelo": modelo})
    assert " ".join(_paginas_do_filme(placa)).lower().replace("*", "") == "é biscoito bom não é biscoito ruim"
    # acento e caixa não separam a palavra dita da escrita; a preposição do próprio rótulo sai junto («chã DE fora»)
    cha = _edl(_fala("temos também aqui o chã de fora que é o coxão duro", t0=0.3), [_rotulo("CHA DE FORA · LOMBO", 1.4, 3.6)], legendas={"modelo": modelo})
    assert " | ".join(_paginas_do_filme(cha)).lower().replace(" | ", " ") == "temos também aqui que é o coxão duro"
    # 23/12: o que fica da frase não se sustenta («tem», «hoje» sozinhos)? Então nada sai: a regra de sobra do cartão não vale
    # para o rótulo (ela apagava o resto da frase) e a palavra repetida é o defeito menor
    sobra = _edl(_fala("tem laranja doce hoje | e a banana chegou madura agora", t0=0.3), [_rotulo("LARANJA DOCE", 0.5, 2.2)], legendas={"modelo": modelo})
    assert " ".join(_paginas_do_filme(sobra)).lower() == "tem laranja doce hoje e a banana chegou madura agora"
    # filme antigo (resolvido e montado antes): sai igual, com a palavra repetida como foi aprovado
    antigo = {**com, "origem": {"texto_rosto": {"algo": "tr3"}}}
    assert OV.regua_de_antes(antigo) and "doce" in " ".join(_paginas_do_filme(antigo)).lower()
    assert _paginas_do_filme(antigo) == _paginas_do_filme({**sem, "origem": {"texto_rosto": {"algo": "tr3"}}})


def _ditas(fala, *rotulos, **k) -> str:
    """As palavras que `ditas_na_tela` tira desta fala, em ordem, numa frase só."""
    pal = fala if isinstance(fala, list) else _fala(fala, t0=1.0)
    return " ".join(pal[i][2] for i in sorted(OV.ditas_na_tela({"motion": list(rotulos)}, pal, **k)))


def test_ditas_na_tela_um_caso_por_regra():
    R = lambda titulo, de=0.0, ate=20.0, **p: _rotulo(titulo, de, ate, **p)   # noqa: E731, N806
    # a fala diz o texto em sequência: sai a sequência (a palavra vazia do meio pode ser outra) e o resto da frase fica
    assert _ditas("aqui nós tem tempero pra churrasco e sal grosso", R("TEMPERO DE CHURRASCO")) == "tempero pra churrasco"
    # o artigo colado na sequência sai junto; o «é» e o «que» ficam com a frase («a mídia dele é | SÓ NO BOCA A BOCA»)
    assert _ditas("temos também aqui o chã de fora que é o coxão duro", R("CHÃ DE FORA · LOMBO")) == "o chã de fora"
    assert _ditas("a mídia dele é boca a boca mesmo viu gente", R("SÓ NO BOCA A BOCA")) == "boca a boca"
    # a palavra vazia do próprio texto na ponta sai com ele («Eu» ficava pendurado na página de antes)
    assert _ditas("esperando que alguma coisa Eu vou lá e crio trago energia do espaço", R("EU VOU LÁ E CRIO")) == "Eu vou lá e crio"
    # paráfrase: as palavras do texto ditas com outra no meio, ou repetidas em volta, não são o texto
    assert _ditas("trinta centavos não é prazo de garantia não | aqui no prazo de garantia meu amigo", R("NÃO É GARANTIA")) == ""
    assert _ditas("a carne daqui é sempre macia | ela chega fresca todo dia cedo", R("CARNE FRESCA")) == ""
    assert _ditas("o sal de parrilla de hoje é do bom", R("SAL DE NA BRASA")) == "" and _ditas("o sal de hoje é do bom", R("DE HOJE EM DIANTE O PRA")) == ""
    # o rótulo de uma palavra é placa: tirar a palavra dele do meio da fala deixa um buraco na frase
    assert _ditas("claro nós temos uma variedade de opções aqui no balcão", R("VARIEDADE")) == ""
    assert _ditas("ou você chega ali conversa entrega e pronto meu amigo", R("CHEGA · CONVERSA · ENTREGA")) == ""
    assert _ditas("todo dia ele se comunica se mostra pra você ver", R("SE COMUNICA · SE MOSTRA")) == "se comunica se mostra"   # as partes juntas, ditas em sequência
    # nome partido: o nome próprio que a fala diz maior, com ou sem maiúscula; o adjetivo de antes; o complemento de depois
    assert _ditas("e aqui você só encontra aqui ó no Grande Mercado Bom", R("SÓ NO MERCADO BOM")) == ""
    assert _ditas("e aqui você só encontra aqui ó no grande mercado bom", R("SÓ NO MERCADO BOM")) == ""
    assert _ditas("vem conhecer hoje Grande Mercado Bom aqui do lado", R("MERCADO BOM")) == ""
    assert _ditas("vem conhecer hoje grande mercado bom aqui do lado", R("MERCADO BOM")) == "mercado bom"   # sem maiúscula não é nome
    assert _ditas("vem ver o Mercado Bom Atacado aqui do lado", R("MERCADO BOM")) == ""
    assert _ditas("hoje tem uma boa carne fresca pra você levar", R("CARNE FRESCA")) == ""
    assert _ditas("hoje tem carne fresca do dia pra você", R("CARNE FRESCA")) == "" and _ditas("hoje tem carne fresca pra você", R("CARNE FRESCA")) == "carne fresca"
    # o que fica da frase tem de se sustentar (2 palavras, 1 com conteúdo), senão nada sai; o pedaço distante fica inteiro
    assert _ditas("tem laranja doce hoje", R("LARANJA DOCE")) == "" and _ditas("hoje a laranja doce chegou cedo aqui", R("LARANJA DOCE")) == ""
    assert _ditas("hoje tem laranja doce aqui", R("LARANJA DOCE")) == "" and _ditas("hoje tem laranja doce aqui embaixo", R("LARANJA DOCE")) == "laranja doce"
    assert _ditas("39 centavos laranja doce pra você levar", R("LARANJA DOCE")) == "laranja doce"
    # hífen e pontuação não separam a fala do texto; acento e caixa também não
    assert _ditas("hoje tem pós-ceia, gostoso aqui pra você", R("PÓS-CEIA GOSTOSO")) == "pós-ceia, gostoso"
    assert _ditas("hoje tem pos ceia gostoso aqui pra você", R("Pós-Ceia Gostoso")) == "pos ceia gostoso"
    # a janela: dita com o rótulo no ar, até 0,25 s antes de ele entrar, e com ele ainda 0,25 s no ar depois da última palavra
    pal = _fala("hoje tem carne fresca pra você", t0=1.0)
    t_carne, t_fresca = pal[2][0], pal[3][0]
    assert _ditas(pal, R("CARNE FRESCA", t_carne + 0.2)) == "carne fresca" and _ditas(pal, R("CARNE FRESCA", t_carne + 0.3)) == ""
    assert _ditas(pal, R("CARNE FRESCA", 0.0, t_fresca + 0.3)) == "carne fresca" and _ditas(pal, R("CARNE FRESCA", 0.0, t_fresca + 0.2)) == ""
    # o campo `sub` também é texto de tela; o chip não é; a camada torta não derruba
    assert _ditas("o nosso açougueiro é o João da Silva que corta tudo", R("JOÃO DA SILVA", sub="açougueiro")) == "o João da Silva"
    assert _ditas("o prêmio de hoje é o sal de parrilla que chegou", R("OFERTA", sub="sal de parrilla")) == "o sal de parrilla"
    assert _ditas(pal, {"id": "c", "modelo": "chip", "de": 0.0, "ate": 9.0, "props": {"nome": "CARNE FRESCA"}}) == ""
    assert _ditas(pal, {"modelo": "rotulo", "props": None}, _rotulo(None, 0.0, 9.0), {"modelo": "rotulo", "de": "x", "ate": 9, "props": {"titulo": ["a"]}}, "torto", None) == ""
    # a palavra que o cartão já tirou vale como fim de frase (o que fica ao lado dela tem de se sustentar)
    assert _ditas(pal, R("CARNE FRESCA"), fora={4, 5}) == "carne fresca" and _ditas(pal, R("CARNE FRESCA"), fora={0}) == ""
    # fora_do_cartao é a de sempre (a regra do rótulo não passa por ela)
    assert OV.fora_do_cartao(pal, []) is pal and OV.fora_da_tela({"motion": []}, pal, [])[0] is pal


@pytest.mark.parametrize("modelo", MODELOS_DE_LEGENDA)
def test_o_rotulo_que_e_parafrase_ou_nome_maior_nao_desmonta_a_legenda(modelo):
    """23/12 (conferência da primeira volta, três filmes reais; aqui com fala sintética nos mesmos tempos relativos): a regra
    casava palavra solta dentro da janela do rótulo e depois aplicava a sobra da frase inteira. «NÃO É VALIDADE» sobre «39
    centavos não é data de validade não, aqui na data de validade» deixava só «aqui na data» e apagava o preço; «SÓ NO SUPER
    KAL» partia o nome da loja; «EU VOU LÁ E CRIO» deixava o «Eu» pendurado na página de antes."""
    def filme(pal, *rot, dur=40.0):
        com, sem = ({**_edl(pal, m, legendas={"modelo": modelo}), "duracao": dur} for m in (list(rot), []))
        return " ".join(_paginas_do_filme(com)).replace("*", ""), _paginas_do_filme(com), _paginas_do_filme(sem)

    # 1) paráfrase com as palavras repetidas em volta: a legenda sai igual à do filme sem rótulo, com o preço
    pal = [[5.5, 6.2, "29", 0], [6.2, 6.47, "centavos", 1], [6.47, 6.58, "não", 0], [6.58, 6.64, "é", 0], [6.61, 6.84, "prazo", 0],
           [6.84, 6.9, "de", 0], [6.88, 7.25, "garantia", 1], [7.25, 7.45, "não", 0], [7.87, 8.0, "aqui", 0], [8.0, 8.11, "no", 0],
           [8.11, 8.31, "prazo", 0], [8.31, 8.37, "de", 0], [8.36, 8.83, "garantia", 1], [8.83, 8.91, "meu", 0], [8.91, 9.09, "amigo", 0]]
    txt, com, sem = filme(pal, _rotulo("NÃO É GARANTIA", 6.51, 8.71))
    assert com == sem and "29 centavos" in txt and txt.count("garantia") == 2
    # 2) o nome da loja dito maior que o rótulo não é partido («aqui ó no Grande» sozinho)
    pal = _fala("e aqui você só encontra aqui ó", t0=67.0) + _fala("no Grande Mercado* Bom", t0=69.44)
    txt, com, sem = filme(pal, _rotulo("SÓ NO MERCADO BOM", 69.46, 70.8), dur=72.0)
    assert com == sem and "Grande Mercado Bom" in txt
    # 3) a frase do rótulo sai inteira, com o «Eu» dela; a página de antes fecha em «coisa» e a de depois começa em «trago»
    pal = _fala("atrás esperando que se alguma coisa", t0=71.5, passo=0.33) + _fala("Eu vou lá e faço trago energia do espaço", t0=73.52, passo=0.2, dur=0.15)
    txt, com, sem = filme(pal, _rotulo("EU VOU LÁ E FAÇO", 73.42, 75.62), dur=80.0)
    assert txt == "atrás esperando que se alguma coisa trago energia do espaço" and not any(p.endswith("Eu") for p in com)
    assert any(p.endswith("coisa") for p in com) and any(p.startswith("trago") for p in com)
    # 4) duas palavras do rótulo em frases diferentes e rótulo de uma palavra: a legenda sai igual
    pal = _fala("a carne daqui é sempre macia |", t0=2.0) + _fala("ela chega fresca todo dia cedo", t0=4.6)
    assert filme(pal, _rotulo("CARNE FRESCA", 1.8, 7.0))[1] == filme(pal)[2]
    pal = _fala("claro nós temos uma variedade de opções aqui no balcão do mercado mas", t0=6.5, passo=0.33)
    txt, com, sem = filme(pal, _rotulo("VARIEDADE", 7.3, 9.5))
    assert com == sem and not any(p.startswith("de opções") and "variedade" not in txt for p in com)


def test_no_plano_apertado_a_pagina_fecha_na_marca_de_frase():
    """23/12 (açougue v18 com o respiro do rótulo, de 3,5 a 5,9 s): o aperto do plano (4 palavras por página) cortou «pra você
    fazer | sua ceia» e a leitura mínima, por 0,01 s, foi buscar o «aqui» da frase seguinte: «sua ceia aqui | no Smart Super
    Kal». A página que o aperto encurtou e fica meio segundo no ar fecha na marca. Fala sintética com os mesmos vãos."""
    pal = [[1.0, 1.15, "pra", 0, 0], [1.16, 1.36, "você", 0, 0], [1.4, 1.58, "levar", 0, 0], [1.62, 1.78, "seu", 0, 0], [1.86, 2.09, "suco", 0, 0],
           [2.21, 2.42, "aqui", 0, 1], [2.42, 2.53, "na", 0, 0], [2.56, 2.78, "Feira", 0, 0], [2.84, 3.05, "Boa", 1, 0], [3.07, 3.34, "Vista", 0, 0]]
    S = OV.S                                                          # noqa: N806
    marcas = S.marcas_das_palavras(pal)
    textos = lambda pags: [" ".join(w[2] for w in g) for g in pags]   # noqa: E731
    aperto = lambda t: 4 if 0.15 <= t < 1.41 else 0                   # noqa: E731 - o plano apertado acaba em 1,66 s
    assert textos(S.paginar(pal, 5, marcas=marcas)) == ["pra você levar seu suco", "aqui na Feira Boa Vista"]
    assert textos(S.paginar(pal, 5, marcas=marcas, por_de=aperto)) == ["pra você levar", "seu suco", "aqui na Feira Boa Vista"]
    # pelo caminho do filme (a camada de cada página), com o aperto que o passo do rosto escreve
    edl = _edl(pal, legendas={"aperto_trechos": [[0.2, 1.66, 4, 0]]})
    assert _paginas_do_filme(edl) == ["pra você levar", "seu suco", "aqui na Feira Boa Vista"]
    # a que ficaria menos de meio segundo no ar pisca de verdade: aí vale a regra de sempre (pega a palavra que falta)
    curta = [list(w) for w in pal]
    curta[4][1], curta[5][0] = 1.98, 2.05                              # «seu suco» só 0,43 s até «aqui» nascer
    assert textos(S.paginar(curta, 5, marcas=S.marcas_das_palavras(curta), por_de=aperto)) == ["pra você levar", "seu suco aqui", "na Feira Boa Vista"]
    # sem marca entre as duas (fala corrida) e fora do plano apertado nada muda
    lisa = [[*w[:4], 0] for w in pal]
    assert textos(S.paginar(lisa, 5, por_de=aperto)) == textos(S.paginar([[*w[:4], 0] for w in pal], 5, por_de=aperto))
    # filme com aperto NOUTRO plano: a página que o aperto não encurtou segue a regra de sempre (aqui, 4 por página no filme)
    longe = lambda t: 2 if 20.0 <= t < 21.0 else 0                    # noqa: E731
    solta = [[*w[:3], 0, w[4]] for w in pal[:9]]
    assert textos(S.paginar(solta, 4, marcas=marcas, por_de=longe)) == textos(S.paginar(solta, 4, marcas=marcas)) == ["pra você levar", "seu suco aqui", "na Feira Boa"]


@pytest.mark.parametrize("modelo", MODELOS_DE_LEGENDA)
def test_a_pagina_da_a_vez_ao_rotulo_quando_a_palavra_dele_e_dita(modelo):
    """A página de antes ficava os 0,6 s de sobra por cima da palavra que o rótulo já mostra (açougue v18: «que tá procurando
    algumas» ainda no ar, dentro do plano fechado seguinte). Ela sai 0,04 s antes de a palavra ser dita, e a última palavra dela
    fica pelo menos 0,25 s."""
    pal = _fala("hoje chegou na banca", t0=0.3) + _fala("laranja doce pra você fazer seu suco", t0=1.9)
    fim_banca, t_lar = pal[3][1], pal[4][0]
    assert 0.25 < t_lar - fim_banca < 0.6
    rot = _rotulo("LARANJA DOCE", t_lar - 0.1, t_lar + 1.6)
    pag = lambda edl: next(c for c in OV.camadas_legenda(edl) if c["props"]["palavras"][-1]["p"] == "banca")   # noqa: E731
    if modelo in ("legenda", "legenda_adesivo"):                    # a página corrida já sai 0,25 s depois da última palavra dela
        assert pag(_edl(pal, [rot], legendas={"modelo": modelo}))["ate"] == pytest.approx(fim_banca + OV.CINETICA_JUSTA, abs=2e-3)
        return
    assert pag(_edl(pal, [rot], legendas={"modelo": modelo}))["ate"] == pytest.approx(t_lar - 0.04, abs=2e-3)
    # o rótulo que diz outra coisa não encurta a página de ninguém
    outro = _edl(pal, [_rotulo("OFERTA DA SEMANA", t_lar - 0.1, t_lar + 1.6)], legendas={"modelo": modelo})
    assert [(c["de"], c["ate"]) for c in OV.camadas_legenda(outro)] == [(c["de"], c["ate"]) for c in OV.camadas_legenda(_edl(pal, [], legendas={"modelo": modelo}))]
    # palavra do rótulo colada na última da página: a última ainda fica 0,25 s
    junto = _fala("hoje chegou na banca laranja doce pra você fazer seu suco", t0=0.3)
    c = pag(_edl(junto, [_rotulo("LARANJA DOCE", junto[4][0] - 0.1, junto[4][0] + 1.6)], legendas={"modelo": modelo}))
    assert c["ate"] == pytest.approx(junto[3][1] + OV.CINETICA_JUSTA, abs=2e-3)


def test_quem_confere_sabe_quais_palavras_o_rotulo_escreve():
    """`tempos_ditos_na_tela`: os começos das palavras que só o texto de tela mostra, iguais aos que o filme tira."""
    pal = _fala("hoje chegou na banca muita | laranja doce pra você fazer seu suco", t0=0.3)
    rot = _rotulo("LARANJA DOCE", pal[5][0] - 0.1, pal[5][0] + 1.6)
    for modelo in MODELOS_DE_LEGENDA:
        edl = _edl(pal, [rot], legendas={"modelo": modelo})
        desenhadas = {w["i"] for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"]}
        assert OV.tempos_ditos_na_tela(edl) == {pal[5][0], pal[6][0]} == {round(w[0], 3) for w in pal} - desenhadas
    assert OV.tempos_ditos_na_tela(_edl(pal, [])) == set() == OV.tempos_ditos_na_tela({**_edl(pal, [rot]), "origem": {"texto_rosto": {"algo": "tr3"}}})
    assert OV.tempos_ditos_na_tela({}) == set() == OV.tempos_ditos_na_tela({"legendas": {"palavras": [["x"]]}, "motion": [rot]})
    # a palavra que o cartão já cobre não é contada duas vezes
    cartao = {"id": "c", "modelo": sorted(OV.COBRE_LEGENDA)[0], "de": pal[5][0] - 0.1, "ate": pal[6][1] + 0.1, "props": {}}
    assert OV.tempos_ditos_na_tela(_edl(pal, [rot, cartao])) == set()


def test_o_olho_nao_espera_na_legenda_a_palavra_que_so_o_rotulo_mostra():
    """23/12 (açougue v18 com a regra do rótulo, 45,45 s): o olho recebia «esperado: legenda: aqui nós tem tempero pra churrasco»
    num instante em que só o rótulo estava na tela (a legenda já não repete a palavra dele) e reprovaria o filme."""
    from motor.etapas.qa import olho_ia as O
    pal = _fala("hoje chegou na banca muita | laranja doce pra você fazer seu suco | amanhã tem mais", t0=0.3)
    t_lar, t_doce = pal[5][0], pal[6][0]
    edl = {**_edl(pal, [_rotulo("LARANJA DOCE", t_lar - 0.1, t_lar + 1.6)]), "duracao": 9.0}
    frases = O._frases_legenda(edl)
    assert "laranja" not in " ".join(x for _, _, x in frases) and any(x.startswith("pra você") for _, _, x in frases)
    assert "laranja doce" in " ".join(x for _, _, x in O._frases_legenda({**edl, "motion": []}))
    paginas = O._paginas_no_ar(edl)
    for p in O.pontos_de_risco(edl):                                # nenhum ponto espera legenda onde não há página no ar
        if "legenda:" in (p.get("esperado") or ""):
            assert "laranja" not in p["esperado"] and (p["tipo"] != "legenda" or O._legenda_no_ar(paginas, p["t"])), p
    assert not O._legenda_no_ar(paginas, t_doce + 0.1)             # ali só o rótulo: e nenhuma frase de legenda cobre o instante
    assert not any(a - 0.05 <= t_doce + 0.1 <= b + 0.3 for a, b, _ in frases)
    # filme antigo: a legenda repete a palavra e o olho continua esperando por ela
    assert "laranja doce" in " ".join(x for _, _, x in O._frases_legenda({**edl, "origem": {"texto_rosto": {"algo": "tr3"}}}))


def test_a_legenda_hyperframes_tambem_nao_repete_o_rotulo():
    pal = _fala("hoje chegou na banca muita | laranja doce pra você fazer seu suco", t0=0.3)
    edl = _edl(pal, [_rotulo("LARANJA DOCE", pal[5][0] - 0.1, pal[5][0] + 1.6)])
    texto = lambda e: " ".join(w["p"] for c in OV.camadas_legenda_hf(e, e["legendas"]["palavras"], "hf_leg_teste", {"por_pagina": 4}) for w in c["props"]["palavras"])   # noqa: E731
    assert texto(edl) == "hoje chegou na banca muita pra você fazer seu suco"
    assert "laranja doce" in texto({**edl, "motion": []}) and "laranja doce" in texto({**edl, "origem": {"texto_rosto": {"algo": "tr3"}}})


def _filme_com_rotulo_no_alto(rosto):
    """Rosto que só deixa a legenda livre no alto do quadro, e um rótulo lá enquanto a primeira frase é dita."""
    pal = _fala("banana madura chegou", t0=0.4, passo=0.4, dur=0.35) + _fala("vem buscar a sua", t0=4.2, passo=0.4, dur=0.35)
    edl = _filme_com_rosto()
    edl["legendas"]["palavras"] = pal
    edl["motion"] = [_rotulo("OFERTA DA SEMANA", 0.2, 3.0)]
    return edl


def test_a_legenda_nao_fica_colada_no_rotulo_nem_vai_para_o_rosto_por_causa_dele(monkeypatch):
    """A legenda sobe para sair do rosto e há um rótulo lá: sem a regra ela para dentro do respiro dele (os dois textos
    empilhados). Com a regra: ou acha lugar fora do rosto e longe do rótulo, ou espera o rótulo sair. Nunca colada, e o respiro
    nunca empurra a letra para cima do rosto."""
    import numpy as np
    from test_texto_fora_do_rosto import Detector

    from motor.etapas.montagem import rostos as RO
    rosto = (0.2, 0.44, 0.6, 0.3)                                   # da testa (845 px) ao queixo (1421 px): sem lugar embaixo, livre no alto
    W, H = 1080, 1920

    def encaixado():
        edl = _filme_com_rotulo_no_alto(rosto)
        rel = RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False)
        return edl, rel

    def medida(edl):
        """(páginas coladas no rótulo, páginas em cima do rosto com o rótulo no ar), pela régua de verdade (respiro de 200 px)."""
        caixa = TC.caixa_rotulo(edl["motion"][0]["props"], W)
        zona = (caixa[0], caixa[1] - 200, caixa[2], caixa[3] + 200)
        x, y, w, h = rosto
        r = (x * W, y * H, (x + w) * W, (y + h) * H)
        coladas, no_rosto = [], []
        for c in OV.camadas_legenda(edl):
            if not (c["de"] < 3.0 and c["ate"] > 0.2):
                continue
            for pg in TC.layout_legenda(c, W, H):
                rects = TC.posicionar(pg, c["props"]["y"], H)
                if any(RO.sobrepoe(q, zona) > 0 for q in rects):
                    coladas.append(c["id"])
                if RO.custo_rosto(rects, r, H) > RO.APERTO_OK:
                    no_rosto.append(c["id"])
        return coladas, no_rosto

    with monkeypatch.context() as m:                                # sem a regra (o passo de antes): a página para colada no rótulo
        m.setattr(RO, "RESPIRO_ROTULO", 0)
        antes, rel_antes = encaixado()
    assert medida(antes)[0] and "banana madura chegou" in " ".join(_paginas_do_filme(antes))
    assert not any(x.get("como") == "espera o rótulo sair" for x in rel_antes["mudou"])
    edl, rel = encaixado()
    assert medida(edl) == ([], [])                                  # nem colada, nem no rosto
    espera = [x for x in rel["mudou"] if x.get("como") == "espera o rótulo sair"]
    paginas = " | ".join(_paginas_do_filme(edl))
    # neste rosto não há lugar: longe do rótulo a página cobria a testa. Ela esperou (as palavras dela saem, o resto fica)
    assert "banana" not in paginas and espera[0]["tiradas"] == 3 and espera[0]["paginas"] == [[0.4, 2.15]]
    assert rel["legenda_no_rotulo"] == [{"de": 0.4, "ate": 2.15, "rotulo": [0.2, 3.0], "como": "sem lugar"}] and "espera o rótulo sair em 1 página" in rel["resumo"]
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["vem", "buscar", "a", "sua"]
    assert paginas == "vem buscar a sua"                            # a frase dita depois de o rótulo sair é desenhada
    assert RO.encaixar(edl, None, None, detector=Detector([rosto]), ler=lambda fid, s: np.zeros((960, 540, 3), np.uint8), atras_possivel=False).get("pulado")
    # filme da régua de antes: o rótulo vale só a placa (sem respiro) e nenhuma página espera
    velho = _filme_com_rotulo_no_alto(rosto)
    velho["legendas"]["leitura"] = "antes"
    assert RO._obstaculos_legenda(velho, W, H) == RO._obstaculos(velho, W, H) and RO.coladas_no_rotulo(OV, velho, W, H) == []
    # a página colada de verdade (o filme encaixado sem a regra): na régua de hoje é achada; no filme antigo, nunca (ele não perde palavra)
    assert [c["como"] for c in RO.coladas_no_rotulo(OV, antes, W, H)] == ["colada"]
    assert RO.coladas_no_rotulo(OV, {**antes, "legendas": {**antes["legendas"], "leitura": "antes"}}, W, H) == []
    # o passo novo tem nome novo (o filme encaixado pelo tr5 é encaixado de novo) e o alinhamento sem obstáculos pede os da legenda
    assert rel["algo"] == RO.ALGO == "tr8" and RO.ALGO not in OV.ALGOS_DE_ANTES
    pedidos = []
    with monkeypatch.context() as m:
        m.setattr(RO, "_obstaculos_legenda", lambda e, w, h: pedidos.append(1) or [])
        m.setattr(RO, "_obstaculos", lambda *a, **k: pytest.fail("o alinhamento da legenda usou a placa sem respiro"))
        RO._alinhar_no_edl({**antes, "legendas": {**antes["legendas"], "y_trechos": [[0.0, 3.0, 0.3]]}}, None, W, H)
    assert pedidos == [1]
    (_, _, com), (_, _, sem) = RO._obstaculos_legenda(edl, W, H)[0], RO._obstaculos(edl, W, H)[0]
    assert (com[0], com[2]) == (sem[0], sem[2]) and com[1] == sem[1] - 200 and com[3] == sem[3] + 200


def test_legenda_animada_da_regua_de_hoje_sai_em_linha_reta_e_caixa_alta():
    """23/12 (açougue v18 contra o filme aprovado): a produção reprovou a legenda «minúscula» e, a 92 px, o degrau da segunda palavra
    lia como desalinho. Filme de hoje: `reta` (caixa alta, sem degrau). Estilo com caixa própria manda; filme antigo sai como saía."""
    pal = _fala("o chã de fora chegou")
    (c,) = OV.camadas_legenda(_edl(pal))
    assert c["props"].get("reta") is True
    escritas = [w["t"] for pg in TC.paginas_cineticas_kit(c["props"]) for w in pg]
    assert escritas and all(t == t.upper() for t in escritas)

    def desalinhadas(props) -> int:                           # pares de palavras da mesma linha em alturas diferentes
        n = 0
        for pg in TC.layout_cinetica(props):
            rs = pg["rects"]
            for a in range(len(rs)):
                for b in range(a + 1, len(rs)):
                    comum = min(rs[a][3], rs[b][3]) - max(rs[a][1], rs[b][1])
                    if comum > 0.5 * (rs[a][3] - rs[a][1]) and abs(rs[a][1] - rs[b][1]) > 1.0:
                        n += 1
        return n
    assert desalinhadas(c["props"]) == 0
    sem = dict(c["props"]); sem.pop("reta")
    assert desalinhadas(sem) > 0                              # sem `reta`: o degrau de antes
    assert all(w["t"] == w["t"].lower() for pg in TC.paginas_cineticas_kit(sem) for w in pg)
    ac = {"id": "x", "modelo": "legenda_cinetica", "props": {"fonte": "anton", "caixa": "natural"}}
    (c2,) = OV.camadas_legenda(_edl(pal, legendas={"acervo": ac}))
    assert "reta" not in c2["props"]                           # o estilo com caixa própria continua mandando
    antigo = _edl(pal); antigo["origem"] = {"texto_rosto": {"algo": "tr2"}}
    assert all("reta" not in x["props"] for x in OV.camadas_legenda(antigo))


def _cores(edl):
    return [[p["p"] for p in c["props"]["palavras"] if p.get("cor")] for c in OV.camadas_legenda(edl)]


def test_a_palavra_que_vende_sai_na_cor_no_mesmo_tamanho():
    """23/12, a régua do filme aprovado da produção («DA CEIA DO NATAL», «NO SMART SUPER KAL»): uma coisa por página, a que se vende;
    nome composto e marca inteiros; página sem nada concreto fica branca; o tamanho e o lugar das palavras não mudam."""
    assert _cores(_edl(_fala("botar uma batatinha do lado"))) == [["batatinha"]]
    assert _cores(_edl(_fala("que é o coxão duro"))) == [["coxão", "duro"]]
    assert _cores(_edl(_fala("você vai encontrar aqui"))) == [[]]
    casa = _edl(_fala("no Smart Super Kal"))
    casa["origem"] = {**(casa.get("origem") or {}), "marca": {"nome": "Super Kal"}, "legenda_nomes": ["super", "kal"]}
    casa["motion"] = [*(casa.get("motion") or []), {"id": "chip", "modelo": "chip", "de": 20.0, "ate": 21.0, "props": {"nome": "Ruan", "cargo": "Smart Super Kal"}}]
    assert _cores(casa) == [["Smart", "Super", "Kal"]]
    # filme com nome + preço na tela: um estilo só para produto, a legenda não pinta nada
    oferta = _edl(_fala("botar uma batatinha do lado"))
    oferta["motion"] = [*(oferta.get("motion") or []), {"id": "oferta_1", "modelo": "rotulo", "de": 20.0, "ate": 21.0, "props": {"titulo": "BATATA"}}]
    assert _cores(oferta) == [[]]
    antigo = _edl(_fala("botar uma batatinha do lado")); antigo["origem"] = {"texto_rosto": {"algo": "tr2"}}
    assert not any(x for x in _cores(antigo))
    # o filme aprovado em 22/12 (tr4/tr5) sai no master como foi aprovado: em escada, sem cor; a marca vale depois do encaixe novo
    for o in ({"texto_rosto": {"algo": "tr5"}}, {"olhar_legenda": "2212", "texto_rosto": {"algo": "tr7"}}):
        ontem = _edl(_fala("botar uma batatinha do lado")); ontem["origem"] = o
        (c,) = OV.camadas_legenda(ontem)
        assert "reta" not in c["props"] and not any("cor" in p for p in c["props"]["palavras"])
    assert _cores(_edl(_fala("um abraço pra você"))) == [[]]         # gesto tem foto na prateleira, mas não se vende
    (c,) = OV.camadas_legenda(_edl(_fala("botar uma batatinha do lado")))
    sem = {**c["props"], "palavras": [{k: v for k, v in p.items() if k != "cor"} for p in c["props"]["palavras"]]}
    assert [pg["rects"] for pg in TC.layout_cinetica(c["props"])] == [pg["rects"] for pg in TC.layout_cinetica(sem)]


def test_palavra_repetida_no_mesmo_instante_e_nome_partido_entre_paginas():
    """23/12 (açougue v22, os tempos reais): «É UMA É OPÇÃO» e «OU TEMPERO PEGA | MARIDO NÓS TEM TUDO»."""
    pal = [[1.842, 1.902, "É", 0, 2], [1.864, 1.924, "uma", 0, 1], [1.864, 1.924, "É", 0, 0], [1.986, 2.386, "opção", 0, 1], [2.386, 2.666, "massa", 0, 0]]
    edl = _edl(pal)
    assert OV.arrumar_palavras(edl) and [w[2] for w in edl["legendas"]["palavras"]] == ["É", "uma", "opção", "massa"]
    assert OV.arrumar_palavras(edl) == []                      # a segunda montagem não mexe
    dito = _edl([[4.0, 4.1, "gente", 0, 0], [4.1, 4.2, "que", 0, 0], [4.26, 4.32, "tem", 0, 0], [4.26, 4.4, "que", 0, 0], [4.45, 4.8, "falar", 0, 0]])
    assert OV.arrumar_palavras(dito) == [] and len(dito["legendas"]["palavras"]) == 5       # «que tem que falar»: tempos reais, fala de verdade
    certo = _edl(_fala("é bom é barato"))
    assert OV.arrumar_palavras(certo) == [] and len(certo["legendas"]["palavras"]) == 4      # repetição dita de verdade fica
    pal = [[1.978, 2.114, "ou", 0, 1], [2.114, 2.511, "tempero", 0, 0], [2.526, 2.732, "pega", 0, 0], [2.732, 3.179, "marido", 0, 0], [3.369, 3.481, "nós", 0, 1],
           [3.521, 3.637, "tem", 0, 0], [3.642, 3.803, "tudo", 0, 0], [3.803, 3.923, "aqui", 0, 0]]
    # (no filme o passo do rosto apertou a página para 3 palavras neste plano)
    juntas = lambda e: any({"pega", "marido"} <= {w[2].lower() for w in pg} for pg in OV.S.paginar(e["legendas"]["palavras"], 3, marcas=OV.S.marcas_das_palavras(e["legendas"]["palavras"])))   # noqa: E731
    edl = _edl(copy.deepcopy(pal))
    assert not juntas(edl)                                     # sem a regra: partido
    edl["motion"] = [*(edl.get("motion") or []), {"id": "l", "modelo": "lista_mao", "de": 9.0, "ate": 10.0, "props": {"itens": [{"texto": "Sal grosso", "i": 9.0}, {"texto": "Pega marido", "i": 9.2}]}}]
    OV.arrumar_palavras(edl)
    assert juntas(edl)
    antigo = _edl(copy.deepcopy(pal)); antigo["origem"] = {"texto_rosto": {"algo": "tr5"}}
    assert OV.arrumar_palavras(antigo) == []


def test_linhas_da_legenda_reta_ficam_centradas():
    """23/12: as linhas saíam jogadas para os lados. Com `reta`, todas têm o mesmo meio: o da faixa livre dos botões do Reels."""
    (c,) = OV.camadas_legenda(_edl(_fala("você vai encontrar as melhores")))

    def meios(props):
        linhas = {}
        for pg in TC.layout_cinetica(props):
            for r in pg["rects"]:
                linhas.setdefault(round(r[1]), []).append(r)
        assert len(linhas) >= 2
        return [(min(r[0] for r in rs) + max(r[2] for r in rs)) / 2 for rs in linhas.values()]
    meio = (TC.ZONA["esquerda"] + 1080 - TC.ZONA["direita"]) / 2
    assert all(abs(m - meio) < 1 for m in meios(c["props"]))
    assert any(abs(m - meio) > 10 for m in meios({k: v for k, v in c["props"].items() if k != "reta"}))


def test_a_palavra_que_sai_da_boca_nao_repete_na_legenda():
    """23/12 (açougue, «PEGA MARIDO»): o efeito texto_objeto escreve as palavras; a legenda não as escreve de novo enquanto ele está no ar."""
    pal = _fala("ou então pega marido eu indicaria")
    i = [w[2] for w in pal].index("pega")
    edl = _edl(pal)
    ef = {"id": "e1", "tipo": "texto_objeto", "texto": "PEGA MARIDO", "de": pal[i][0] - 0.1, "ate": pal[i + 1][1] + 0.3}
    escritas = lambda e: " ".join(p["p"] for c in OV.camadas_legenda(e) for p in c["props"]["palavras"])   # noqa: E731
    assert "pega marido" in escritas(edl)
    assert "pega" not in escritas({**edl, "efeitos": [ef]}) and "marido" not in escritas({**edl, "efeitos": [ef]})
    # o texto que ENTRA na cabeça some antes de ser dito: a legenda continua escrevendo
    assert "pega marido" in escritas({**edl, "efeitos": [{**ef, "sentido": "entra"}]})


def test_palavra_comprida_cabe_na_zona_em_todo_estilo_cinetico():
    """23/12: a letra nunca descia abaixo da do estilo: «no estabelecimento» na Vitrine (Syne 58 px) começava em x = 7 e, com palavra
    comprida, 7 dos 25 estilos saíam da zona (60 a 960). Filme do olhar de hoje: encolhe até caber; filme aprovado antes: igual."""
    frases = ("carne de primeira no estabelecimento | o comprometimento com os supermercadistas | desenvolvimento e profissionalização | "
              "pra você que é microempreendedor individual | aproveita o descongestionamento do estacionamento")
    fichas = [json.loads(a.read_text(encoding="utf-8")) for a in sorted((KIT / "estilos" / "legendas").glob("*.json"))]
    estilos = [f["props"] for f in fichas if f["modelo"] == "legenda_cinetica"]
    assert len(estilos) >= 25

    def fora(edl) -> list[float]:
        xs = [r for c in OV.camadas_legenda(edl) for pg in TC.layout_cinetica(c["props"]) for r in pg["rects"]]
        return [r[0] for r in xs if r[0] < TC.ZONA["esquerda"] or r[2] > 1080 - TC.ZONA["direita"]]
    saem = 0
    for props in estilos:
        edl = _edl(_fala(frases), legendas={"acervo": {"id": "x", "modelo": "legenda_cinetica", "props": props}})
        assert not fora(edl), props
        antigo = {**edl, "origem": {"texto_rosto": {"algo": "tr5"}}}
        assert all(c["props"].get("tamanho", 72) >= props["tamanho"] for c in OV.camadas_legenda(antigo))     # a letra aprovada
        saem += bool(fora(antigo))
    assert saem >= 5                                          # o filme de antes sai como saía (e prova que as frases apertam)
