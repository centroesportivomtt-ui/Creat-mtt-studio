"""23/12: a fala do filme se entende do começo ao fim (`etapas/fala_limpa.py`, `etapas/historia.py`, a espera da batida no `_layout` e o corte no vale entre
duas palavras). Nada de material de cliente: as frases imitam o jeito de falar, o produto é inventado."""
import copy
import json

import numpy as np
import pytest
import soundfile as sf
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import audio_vales as AV
from motor.etapas import fala_limpa as FL
from motor.etapas import historia as HIST
from motor.etapas import resolvedor as R
from motor.etapas.qa import fala_cortada as FC
from tests.test_qa_fala import _voz

SR = 16000


def _palavras(t: float, texto: str) -> list:
    """«|» é meia pausa de frase (0,5 s) e «/» um respiro (0,2 s); sem nada, 40 ms entre as palavras: fala corrida."""
    out = []
    for w in texto.split():
        if w in "|/":
            t += {"|": 0.5, "/": 0.2}[w]
            continue
        out.append([round(t, 2), round(t + 0.3, 2), w, 0.92])
        t += 0.34
    return out


def _segue(t: float, texto: str, depois: str) -> list:
    """Dois segmentos da transcrição colados: a mesma fala corrida, partida no meio como a transcrição de verdade parte."""
    return [(t, texto), (round(_palavras(t, texto)[-1][1] + 0.04, 2), depois)]


def _clipe(aid: str, falas: list, *, dur=40.0, pasta=None, conf=None) -> dict:
    a = analise(aid=aid, nome=f"20261118_10{aid[-1]}000.mov", falas=[(t, "x") for t, _ in falas], dur=dur)
    for seg, (t, texto) in zip(a["transcricao"]["segmentos"], falas):
        ws = _palavras(t, texto)
        seg.update(palavras=[[*w[:3], conf if conf is not None else w[3]] for w in ws], s=ws[0][0], e=ws[-1][1], texto=" ".join(w[2] for w in ws))
    a["sinais"]["rostos"] = [{"t": k * 0.5, "caixas": [[0.4, 0.3, 0.25, 0.22]]} for k in range(int(dur * 2))]
    a["visao"]["momentos"] = [{"t0": dur - 5.0, "t1": dur - 1.0, "tipo": "broll", "desc": "loja vazia", "nota": 3}]
    if pasta is not None:
        x = (0.0005 * np.random.default_rng(3).standard_normal(int(dur * SR))).astype(np.float32)
        for seg in a["transcricao"]["segmentos"]:
            for w in seg["palavras"]:
                v = _voz(w[1] - w[0], 180, 0.3, SR, silabas=False)
                i = int(w[0] * SR)
                x[i:i + len(v)] += v
        arq = pasta / f"{aid}.wav"
        sf.write(arq, x, SR)
        a["arquivo"]["chave"] = a["derivados"]["audio_wav"] = str(arq)
    return a


def _catalogo(clipes, voz="A"):
    """Uma fala por segmento da transcrição (o catálogo de verdade junta as vizinhas; aqui cada uma tem o seu id). `voz`: a medida, que a produção tem."""
    from motor.etapas import catalogo
    cat, _ = catalogo.montar(clipes, {"texto": "reel"}, "p_t")
    for c, a in zip(cat["clipes"], clipes):
        n = int(c["id"][1:])
        c["falas"] = [{"id": f"F{n:02d}.{k}", "t0": s["s"], "t1": s["e"], "texto": s["texto"], "voz": voz} for k, s in enumerate(a["transcricao"]["segmentos"], 1)]
    return cat


def _direcao(blocos: list) -> dict:
    """[(função, [falas], {campos do bloco})] -> direção; fala é o id ou (id, de, até)."""
    d = direcao()
    d.update(tipo_video="anuncio", gancho={"texto_tela": []}, duracao_alvo=20, vel_fala=1.0, tipografia={"par": "acougue_de_bairro"})
    d["blocos"] = [{"id": f"B{k}", "funcao": f, "intensidade": 3, "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida",
                    "falas": [{"id": x, "de": None, "ate": None, "corrigir": None, "imagem": "falante"} if isinstance(x, str) else
                              {"id": x[0], "de": x[1], "ate": x[2], "corrigir": None, "imagem": "falante"} for x in falas], **extra}
                   for k, (f, falas, extra) in enumerate(blocos, 1)]
    d["trilha"].update(drop_em=None)
    return d


def _resolver(clipes, blocos, *, hoje=True, trilhas=None, mexer=None, **kw):
    from motor.memoria.loja import Loja
    cat, d, loja = _catalogo(clipes), _direcao(blocos), Loja()
    if mexer:
        mexer(cat, d)
    return R.resolver(d, cat, clipes, loja.modelo("evento-reel"), trilhas or TRILHAS, vocabulario=loja.vocabulario(), cena_hoje=hoje, **kw)


def _dito(edl) -> str:
    return " ".join(v["texto"] or "" for v in edl["voz"]).lower()


def _legenda(edl) -> str:
    return " ".join(w[2] for w in edl["legendas"]["palavras"]).lower()


ABRE = (1.0, "hoje a loja abriu bem cedo.")
FIM = [(30.0, "o balcão atende até tarde."), (34.0, "passa aqui na loja.")]
FECHO = ("convite", ["F01.9", "F01.10"], {})


def _filme(meio: list, blocos: list, **kw):
    """Um clipe só: a abertura (F01.1), o que o teste quer (F01.2 em diante) e as duas últimas falas, que nunca saem."""
    falas = [ABRE, *meio, *FIM]
    n = len(falas)
    troca = {"F01.9": f"F01.{n - 1}", "F01.10": f"F01.{n}"}
    fecho = ("convite", [troca[x] for x in FECHO[1]], {})
    clipe = {k: kw.pop(k) for k in ("pasta", "conf") if k in kw}
    return _resolver([_clipe("a001", falas, **clipe)], [("gancho", ["F01.1"], {}), *blocos, fecho], **kw)


# ---------------------------------------------------------------- o começo da frase
def test_peca_que_comeca_no_meio_da_oracao_volta_ao_comeco_dela(dados):
    meio = _segue(5.0, "olá. | pra você que vai fazer aquela", "mesa de festa / temos aqui o bolo de nozes.")
    bl = [("prova", ["F01.3"], {})]
    antes, hoje = (_filme(meio, bl, hoje=h) for h in (False, True))
    assert "vai fazer aquela" not in _dito(antes) and "mesa de festa" in _dito(antes)        # filme já entregue: como era
    assert "pra você que vai fazer aquela mesa de festa" in _dito(hoje) and "olá" not in _dito(hoje)
    assert "pra você que vai fazer aquela mesa" in _legenda(hoje)
    # a fala que já começa a frase fica onde estava
    assert _filme([(5.0, "olá. | temos aqui o bolo de nozes.")], [("prova", [("F01.2", "temos aqui o", None)], {})])["voz"][1]["texto"].startswith("temos aqui")


def test_quem_pede_continuacao():
    def liga(texto, k):
        ws = _palavras(1.0, texto)
        return FL.pede_continuacao(ws[k - 1], ws[k])
    assert liga("pra fazer aquela mesa", 3) and liga("temos opções do mercado", 2) and liga("o doce que cai bem", 2) and liga("não tem erro", 1)
    assert liga("você que vai fazer", 2) and liga("quer comprar um doce", 2)
    def forca(texto, k):
        ws = _palavras(1.0, texto)
        return FL.pede_continuacao(ws[k - 1], ws[k], ws[k + 1] if k + 1 < len(ws) else None)
    assert forca("pra fazer aquela mesa", 3) == "certa" and forca("ele não tem erro", 2) == "certa" and forca("que vai fazer aquela mesa", 3) == "certa"
    assert forca("vamos começar o bolo de hoje", 2) == "pista"
    assert forca("o doce que cai bem", 2) == "pista" and forca("temos opções do mercado", 2) == "pista"          # só aviso
    for texto, k in (("rapaz que corte bonito", 1), ("gente que lugar maravilhoso", 1), ("chegou de noite a festa", 1), ("loja de segunda a sábado", 1),
                     ("eu quero esse leva dois", 3), ("a loja é sua vem ver", 4), ("gosto muito hoje tem", 2)):
        assert not forca(texto, k), texto
    for texto, k in (("mas eu indicaria", 1), ("acho que o doce é bom", 2), ("é aquela. mesa posta", 2), ("fazer aquela | mesa", 2), ("e o bolo", 1), ("o doce bom agora", 2)):
        assert not liga(texto, k), texto


def test_comeco_que_nao_cabe_fica_marcado_e_a_conferencia_segura(dados):
    meio = _segue(5.0, "bora gente comprar e levar e ver e provar e comer e pedir e pagar e sair e voltar e trazer e fazer aquela", "mesa de festa / temos aqui bolo.")
    edl = _filme(meio, [("prova", ["F01.3"], {})])
    x = edl["origem"]["fala_limpa"]["sem_cabeca"][0]
    assert x["fala"] == "F01.3" and any("começa no meio da frase" in a for a in edl["origem"]["avisos"])
    p = FC.sem_cabeca(edl, edl["voz"])
    assert p and p[0]["onde"] == "inicio" and "no meio da frase" in p[0]["motivo"]
    edl["voz"][1]["s0"] -= 1.0                                                     # a ponta andou: a marca não acusa mais
    assert not FC.sem_cabeca(edl, edl["voz"])


def test_a_frase_nao_volta_por_cima_de_outra_pessoa(dados):
    def vozes(cat, _d):
        fs = cat["clipes"][0]["falas"]
        fs[1]["voz"], fs[2]["voz"] = "B", "A"
    edl = _filme(_segue(5.0, "olá. | pra você que vai fazer aquela", "mesa de festa / temos aqui o bolo."), [("prova", [("F01.3", "mesa de festa", None)], {})], mexer=vozes)
    assert "vai fazer" not in _dito(edl)


# ---------------------------------------------------------------- resmungo
def test_resmungo_gaguejado_sai_e_o_buraco_dele_tambem(dados):
    meio = [(5.0, "o bolo já vem cortado."), (9.0, "é uma é opção massa aí"), (13.0, "temos também o doce de leite.")]
    bl = [("prova", ["F01.2", "F01.3"], {}), ("prova", ["F01.4"], {})]
    antes, hoje = (_filme(meio, bl, hoje=h) for h in (False, True))
    assert "opção massa" in _dito(antes) and "opção massa" not in _dito(hoje) and "massa" not in _legenda(hoje)
    assert hoje["origem"]["fala_limpa"]["tirados"][0]["regra"] == "resmungo"
    # quem se atrapalha e diz o produto ou o preço fica, com aviso; a única fala do bloco também
    for texto in ("é a é a picanha", "é o é nove reais"):
        edl = _filme([meio[0], (9.0, texto), meio[2]], bl)
        assert texto.split()[-1] in _dito(edl) and any("difícil de entender" in a for a in edl["origem"]["avisos"])
    assert "opção massa" in _dito(_filme(meio, [("prova", ["F01.2"], {}), ("prova", ["F01.3"], {}), ("prova", ["F01.4"], {})]))


def test_jeito_de_falar_nao_e_gagueira():
    for t in ("o que é que tem", "não é não", "um dia após o outro", "vem vem", "de pouco em pouco", "eu atendo um a um", "aqui é um por um", "costurada uma a uma",
              "a gente escolhe uma por uma", "de um em um", "ou é ou não é", "é sua é nossa", "é um é outro"):
        assert not FL.gagueja([FL._t(w) for w in t.split()]), t
    assert FL.gagueja(["e", "uma", "e", "opcao"])


def test_frase_que_nenhuma_escuta_entendeu_sai(dados):
    meio = [(5.0, "o bolo já vem cortado."), (9.0, "passa a mala azul"), (13.0, "temos também o doce de leite.")]
    bl = [("prova", ["F01.2", "F01.3"], {}), ("prova", ["F01.4"], {})]

    def filme(conf=0.9, ouvido=None):
        a = _clipe("a001", [ABRE, *meio, *FIM])
        for w in a["transcricao"]["segmentos"][2]["palavras"]:
            w[3] = conf
        a["transcricao"]["ouvido"] = ouvido or {}
        return _dito(_resolver([a], [("gancho", ["F01.1"], {}), *bl, ("convite", ["F01.5", "F01.6"], {})]))
    assert "mala azul" in filme() and "mala azul" in filme(0.5) and "mala azul" not in filme(0.2)
    troca = {"s": 9.0, "e": 10.3, "de": "passa a mala azul", "para": "pisca mansa aí"}
    assert "mala azul" not in filme(ouvido={"trocas": [{**troca, "cega": "outra"}]})
    assert "mala azul" in filme(ouvido={"trocas": [{**troca, "cega": "igual"}]}) and "mala azul" in filme(ouvido={"trocas": [troca]})


def test_frase_de_venda_com_um_a_um_fica(dados):
    for texto in ("eu atendo um a um", "costurada uma a uma", "aqui é um por um"):
        edl = _filme([(5.0, "o bolo já vem cortado."), (9.0, texto), (13.0, "temos também o doce.")], [("prova", ["F01.2", "F01.3"], {}), ("prova", ["F01.4"], {})])
        assert texto in _dito(edl) and "fala_limpa" not in edl["origem"]


def test_tropeco_que_se_completa_fica_com_aviso(dados):
    edl = _filme([(5.0, "o bolo já vem cortado."), (9.0, "é a é a melhor")], [("prova", ["F01.2", "F01.3"], {})])
    assert "é a melhor" in _dito(edl) and any("se completa depois do tropeço" in a for a in edl["origem"]["avisos"])


def test_efeito_preso_so_pela_fala_segura_o_resmungo(dados):
    meio = [(5.0, "o bolo já vem cortado."), (9.0, "é uma é opção massa aí")]
    for extra in ({"efeitos": [{"tipo": "texto_objeto", "texto": "BOLO", "sobre": "F01.3"}]}, {"chips": [{"nome": "ANA", "funcao": "CONFEITEIRA", "sobre": "F01.3"}]}):
        edl = _filme(meio, [("prova", ["F01.2", "F01.3"], extra)])
        assert "opção massa" in _dito(edl) and any("um efeito do bloco entra nela" in a for a in edl["origem"]["avisos"])


def test_comeco_que_so_parece_no_meio_e_aviso_e_nao_mexe_nem_segura(dados):
    """Exclamação e adjunto de tempo abrem frase; «que cai bem» pode ser corte, mas a pista é fraca: ninguém passa por cima do `de` do diretor."""
    for antes, texto, avisa in (("minha filha saiu sorrindo gente", "que lugar maravilhoso esse", False), ("eu perdi o ônibus", "de noite a festa começa", False),
                                ("eu trouxe um doce", "que cai bem com café", True)):
        edl = _filme(_segue(5.0, antes, texto), [("prova", [("F01.3", " ".join(texto.split()[:3]), None)], {})])
        assert antes.split()[-1] not in _dito(edl) and texto in _dito(edl) and not (edl["origem"].get("fala_limpa") or {}).get("sem_cabeca"), texto
        assert FC.sem_cabeca(edl, edl["voz"]) == [] and any("parece começar no meio" in a for a in edl["origem"]["avisos"]) == avisa


# ---------------------------------------------------------------- repetição
def test_emenda_que_repete_as_palavras_e_aparada(dados):
    meio = [(5.0, "eu iria do bom e velho docinho mineiro / que nós temos."), (14.0, "nós temos aqui ó / pudim de leite.")]
    bl = [("prova", ["F01.2", "F01.3"], {})]
    antes, hoje = (_filme(meio, bl, hoje=h) for h in (False, True))
    assert "que nós temos nós temos aqui" in _dito(antes)
    assert "docinho mineiro nós temos aqui ó pudim" in _dito(hoje) and "que nós" not in _legenda(hoje)
    # as duas falas seguidas na gravação: é quem fala que repete, e fica
    junto = _filme([(5.0, "leva o doce bom demais."), (7.2, "bom demais esse doce aqui.")], bl)
    assert "doce bom demais bom demais esse" in _dito(junto)


def _vozes(**por):
    def mexer(cat, _d):
        for c in cat["clipes"]:
            for f in c["falas"]:
                f["voz"] = por.get(f["id"].replace(".", "_"), f["voz"])
    return mexer


@pytest.mark.parametrize("um,dois", [
    ("me conta uma coisa qual / é / o melhor corte?", "o melhor corte / é o degradê."),
    ("amiga você gostou / do vestido azul?", "vestido azul / é a minha cor."),
    ("você gosta de / doce de leite?", "doce de leite / é o meu preferido."),
    ("eu sempre quis conhecer / essa clínica.", "essa clínica / mudou a minha vida."),
    ("eu amo / o vestido azul", "vestido azul / é a minha cor.")])
def test_pergunta_resposta_e_complemento_do_verbo_ficam_inteiros(dados, um, dois):
    for quem in ({}, {"F01_3": "B"}, {"F01_2": None, "F01_3": None}):
        edl = _filme([(5.0, um), (14.0, dois)], [("prova", ["F01.2", "F01.3"], {})], mexer=_vozes(**quem))
        limpo = lambda x: " ".join("".join(c for c in x if c not in ".?/").split())      # noqa: E731
        assert limpo(f"{um} {dois}") in limpo(_dito(edl)), quem
        assert "fala_limpa" not in edl["origem"]


def test_oracao_pendurada_so_e_aparada_com_a_mesma_pessoa_medida(dados):
    meio, bl = [(5.0, "eu iria do bom e velho docinho mineiro / que nós temos."), (14.0, "nós temos aqui ó / pudim de leite.")], [("prova", ["F01.2", "F01.3"], {})]
    avisou = lambda e: any(a.startswith("emenda") for a in e["origem"]["avisos"])      # noqa: E731
    outra, sem = _filme(meio, bl, mexer=_vozes(F01_3="B")), _filme(meio, bl, mexer=_vozes(F01_3=None))
    assert "que nós temos nós temos aqui" in _dito(outra) and not avisou(outra)
    assert "que nós temos nós temos aqui" in _dito(sem) and avisou(sem)
    # «eu acho» não fecha sentido: a segunda é que segue de onde a primeira parou
    acho = _filme([(5.0, "pra festa eu acho / que nós temos /"), (14.0, "/ nós temos / o melhor doce.")], bl)
    assert "eu acho que nós temos o melhor doce" in _dito(acho)
    preco = _filme([(5.0, "gente esse é o preço / que você paga /"), (14.0, "/ você paga / e leva na hora.")], bl)
    assert "esse é o preço que você paga e leva na hora" in _dito(preco)
    fechada = _filme([(5.0, "a vida é tudo / que eu tenho."), (14.0, "eu tenho / amor pela família.")], bl)
    assert "tudo que eu tenho eu tenho amor" in _dito(fechada) and avisou(fechada)


FRASE_2X = [(5.0, "então mostra o tempero. / nós temos tudo aqui na loja. / aqui tem cobertura pra bolo."),
            (12.0, "granulado ou coco ralado. / nós temos tudo aqui na loja também. / serve em casa.")]


def test_frase_repetida_em_poucos_segundos_fica_uma_vez(dados):
    bl = [("prova", ["F01.2", "F01.3"], {})]
    antes, hoje = (_filme(FRASE_2X, bl, hoje=h) for h in (False, True))
    assert _dito(antes).count("temos tudo aqui na loja") == 2 and _dito(hoje).count("temos tudo aqui na loja") == 1
    assert "coco ralado serve em casa" in _dito(hoje) and "coco ralado serve em casa" in _legenda(hoje)      # o «também» não fica solto
    peca = [v for v in hoje["voz"] if v["fala"] == "F01.3"]
    assert len(peca) == 2 and peca[1]["s0"] - peca[0]["s1"] > 2.0                                              # as palavras saíram do som também


def test_refrao_e_frase_de_outra_pessoa_ficam(dados):
    def dep(_cat, d):
        d["tipo_video"] = "depoimento"
    bl = [("prova", ["F01.2", "F01.3"], {})]
    conta = lambda e: _dito(e).count("temos tudo aqui na loja")      # noqa: E731
    assert conta(_filme(FRASE_2X, bl, mexer=dep)) == 2 and conta(_filme(FRASE_2X, bl, mexer=_vozes(F01_3="B"))) == 2 and conta(_filme(FRASE_2X, bl, mexer=_vozes(F01_3=None))) == 2
    # dentro de uma fala só, o diretor escolheu a repetição inteira
    refrao = "eu não desisti da minha loja. / faltou dinheiro. / eu não desisti da minha loja. / e hoje ela tá aqui."
    edl = _filme([(5.0, refrao)], [("prova", ["F01.2"], {})])
    assert _dito(edl).count("não desisti da minha loja") == 2 and any("dito duas vezes" in a for a in edl["origem"]["avisos"])
    # três gravações, ninguém mediu a voz: três pessoas
    clipes = [_clipe("a001", [ABRE, *FIM]), _clipe("a002", [(2.0, "parabéns vó. / que deus abençoe a senhora sempre.")]), _clipe("a003", [(2.0, "te amo muito. / que deus abençoe a senhora sempre.")])]
    edl = _resolver(clipes, [("gancho", ["F01.1"], {}), ("prova", ["F02.1", "F03.1"], {}), ("convite", ["F01.2", "F01.3"], {})], mexer=lambda cat, _d: [f.update(voz=None) for c in cat["clipes"] for f in c["falas"]])
    assert _dito(edl).count("deus abençoe a senhora") == 2


def test_o_que_segura_grafismo_ou_marca_nao_sai(dados):
    preso = {"texto_tela": [{"texto": "TUDO NA LOJA", "na_palavra": "tudo aqui na loja também"}]}
    edl = _filme(FRASE_2X, [("prova", ["F01.2", "F01.3"], preso)])
    assert "loja também" in _dito(edl) and _dito(edl).count("temos tudo aqui na loja") == 1                   # sai a outra
    # começo igual com fim diferente é jeito de falar, não repetição: tirar deixaria a frase sem pé
    igual = [(5.0, "aqui você vai encontrar o melhor doce. / aqui você vai encontrar o maior bolo.")]
    assert _dito(_filme(igual, [("prova", ["F01.2"], {})])).count("você vai encontrar") == 2


# ---------------------------------------------------------------- depois do auge
DEPOIS = [(5.0, "temos aqui o bolo de nozes / e o tempero da casa."), (11.0, "é o melhor bolo."),
          (15.0, "eu indicaria você levar o bolo de nozes. | e pra você que está querendo indicação de um temperozinho. | eu iria de canela em pau. | jogou no doce e pronto.")]


def test_depois_do_auge_o_que_so_repete_volta_ao_diretor_ou_sai(dados):
    bl = [("prova", ["F01.2"], {}), ("climax", ["F01.3"], {}), ("prova", ["F01.4"], {})]
    com_diretor, sem = _filme(DEPOIS, bl), _filme(DEPOIS, bl, sem_diretor=True)
    assert "temperozinho" in _dito(com_diretor) and any("repete o que já foi dito" in a for a in com_diretor["origem"]["avisos"])
    assert "temperozinho" not in _dito(sem) and "indicaria" not in _dito(sem) and "canela em pau" in _dito(sem)
    assert sem["origem"]["sem_diretor"] is True and "sem_diretor" not in com_diretor["origem"], "o ajuste direto deste filme apara de novo"
    assert "temperozinho" in _dito(_filme(DEPOIS, bl, hoje=False, sem_diretor=True))
    # antes do auge ninguém mexe, e o trecho com preço ou item do pedido fica
    assert "temperozinho" in _dito(_filme(DEPOIS, [("climax", ["F01.2"], {})][:0] + [("prova", ["F01.2"], {}), ("prova", ["F01.3", "F01.4"], {})], sem_diretor=True))
    pede = {"texto": "reel", "obrigatorio": ["temperozinho"]}
    assert "temperozinho" in _dito(_filme(DEPOIS, bl, sem_diretor=True, pedido=pede))


@pytest.mark.parametrize("texto", ["leva o bolo de nozes pra sua casa ainda hoje gente.", "vocês precisam ver o bolo de nozes com o tempero da casa gente.",
                                   "eu falo mesmo que o bolo de nozes é o melhor bolo gente."])
def test_sem_diretor_so_sai_o_preparo_nunca_a_chamada(dados, texto):
    meio = [*DEPOIS[:2], (15.0, f"{texto} | e pronto jogou canela em pau.")]
    edl = _filme(meio, [("prova", ["F01.2"], {}), ("climax", ["F01.3"], {}), ("prova", ["F01.4"], {})], sem_diretor=True)
    assert texto[:-1] in _dito(edl).replace(".", "")


# ---------------------------------------------------------------- o filme que já existe
def test_a_fala_do_filme_que_ja_existe_nao_muda(dados):
    """Ajuste, troca de música e correção com a fala travada: só sai o que já tinha saído, e o filme feito antes da limpeza continua sem ela."""
    from motor.etapas import conserto_local as CL
    bl = [("prova", ["F01.2"], {}), ("climax", ["F01.3"], {}), ("prova", ["F01.4"], {})]
    peca = lambda e: [(v["fonte"], v["fala"], v["s0"], v["s1"], v["t0"]) for v in e["voz"]]      # noqa: E731
    ant = _filme(DEPOIS, bl, sem_diretor=True)
    kw = FL.do_filme(ant)
    kw = {"sem_diretor": kw["sem_diretor"], **kw["fala"]}
    assert ant["origem"]["fala_regua"] == 2 and kw["fala_hoje"] is True and kw["sem_diretor"] is True
    # a direção paga que só devia mexer na imagem prende um texto na palavra que tinha saído
    novo = [*bl[:2], ("prova", ["F01.4"], {"texto_tela": [{"texto": "TEMPERINHO", "na_palavra": "de um temperozinho"}]})]
    assert "temperozinho" in _dito(_filme(DEPOIS, novo, sem_diretor=True))
    assert peca(_filme(DEPOIS, novo, **kw)) == peca(ant) and CL.sequencia_de_falas(_filme(DEPOIS, novo, **kw)) == CL.sequencia_de_falas(ant)
    # o contrário: o grafismo que segurava a frase saiu no ajuste, e a frase fica
    com = _filme(FRASE_2X, [("prova", ["F01.2", "F01.3"], {"texto_tela": [{"texto": "TUDO NA LOJA", "na_palavra": "tudo aqui na loja"}, {"texto": "TAMBÉM", "na_palavra": "na loja também"}]})])
    kc = FL.do_filme(com)["fala"]
    assert peca(_filme(FRASE_2X, [("prova", ["F01.2", "F01.3"], {})], **kc)) == peca(com)
    # a frase que voltou ao começo volta de novo
    volta = _segue(5.0, "olá. | pra você que vai fazer aquela", "mesa de festa / temos aqui o bolo de nozes.")
    v1 = _filme(volta, [("prova", ["F01.3"], {})])
    assert peca(_filme(volta, [("prova", ["F01.3"], {})], **FL.do_filme(v1)["fala"])) == peca(v1)
    # filme com a cena de hoje, feito antes da limpeza (sem a régua): nada sai, nada volta, e a batida espera como esperava
    v0 = _filme(DEPOIS, bl, fala_hoje=False)
    velho = {"origem": {"cena_hoje": True}}
    assert "fala_regua" not in v0["origem"] and FL.do_filme(velho) == {"sem_diretor": False, "fala": {"fala_hoje": False, "fala_antes": {}}} and FL.do_filme(None)["fala"]["fala_hoje"] is False
    for meio, b in ((DEPOIS, bl), (FRASE_2X, [("prova", ["F01.2", "F01.3"], {})]), (volta, [("prova", ["F01.3"], {})])):
        assert _dito(_filme(meio, b, **FL.do_filme(velho)["fala"])) == _dito(_filme(meio, b, hoje=False))


def test_imagem_presa_na_palavra_que_saiu_sai_junto(dados):
    cob = {"cobertura": [{"m": "M01.1", "sobre": "F01.4", "dur": 1.0, "efeito": "nenhum", "na_palavra": "bolo de nozes"}]}
    edl = _filme(DEPOIS, [("prova", ["F01.2"], {}), ("climax", ["F01.3"], {}), ("prova", ["F01.4"], cob)], sem_diretor=True)
    assert "canela em pau" in _dito(edl) and any("saíram com a palavra" in a for a in edl["origem"]["avisos"])
    assert not any("não foi achada" in a for a in edl["origem"]["avisos"])


# ---------------------------------------------------------------- a espera da batida
@pytest.mark.parametrize("bpm", [70.0, 100.0, 120.0])
def test_esperar_a_batida_nao_deixa_buraco_entre_duas_falas(dados, bpm):
    tr = [{**TRILHAS[0], "bpm": bpm}]
    meio = [(5.0, "o bolo já vem cortado."), (9.0, "leva pra casa hoje."), (13.0, "temos também o doce de leite.")]
    bl = [("prova", [f"F01.{k}"], {}) for k in (2, 3, 4)]

    def vaos(h):
        v = _filme(meio, bl, hoje=h, trilhas=tr)["voz"]
        return [round(b["t0"] - a["t1"], 3) for a, b in zip(v, v[1:]) if a["bloco"] != b["bloco"]]
    assert max(vaos(True)) <= 0.451 and min(vaos(True)) >= 0.119
    assert max(vaos(False)) > 0.451                                                # o filme já entregue espera a batida como esperava


# ---------------------------------------------------------------- o corte no som
def test_corte_na_fala_corrida_cai_no_vale_e_a_conferencia_confere(dados, tmp_path):
    """Sem pausa nenhuma entre «mineiro» e «que nós temos»: o corte vai para o fundo entre as duas palavras, marcado, e a régua da conferência aceita ali e só ali."""
    meio = [(5.0, "eu iria do bom e velho docinho mineiro que nós temos."), (14.0, "nós temos aqui pudim de leite.")]
    edl = _filme(meio, [("prova", ["F01.2", "F01.3"], {})], pasta=tmp_path, ouvido=AV.ouvido())
    import validar
    assert validar.erros("edl", edl) == []
    assert "docinho mineiro nós temos aqui" in _dito(edl)
    v = next(v for v in edl["voz"] if v["fala"] == "F01.2")
    mineiro, que = _palavras(*meio[0])[7][1], _palavras(*meio[0])[8][0]
    assert mineiro - 0.01 <= v["s1"] <= que + 0.01 and v["corte_vale"] == {"fim": v["s1"]}
    env = {v["fonte"]: AV.ouvido()(str(tmp_path / "a001.wav"))}
    assert not [p for p in FC.conferir_pecas(edl["voz"], env) if p["id"] == v["id"]]
    sem = [{**x} for x in edl["voz"]]
    [x.pop("corte_vale", None) for x in sem]
    assert [p["onde"] for p in FC.conferir_pecas(sem, env) if p["id"] == v["id"]] == ["fim"]
    # a marca sozinha não aprova: no meio da vogal, ou com a ponta fora do ponto marcado, a régua de sempre reprova
    for s in (mineiro - 0.12, mineiro - 0.06):
        torta = [{**x, "s1": s, "t1": x["t0"] + s - x["s0"], "corte_vale": {"fim": s}} if x["id"] == v["id"] else x for x in edl["voz"]]
        assert [p for p in FC.conferir_pecas(torta, env) if p["id"] == v["id"]], s


def test_pausa_escondida_na_palavra_esticada_nao_fica_no_filme(dados, tmp_path):
    """A transcrição esticou «você» por cima de 0,9 s de silêncio: a frase recuperada não pode trazer o buraco."""
    a = _clipe("a001", [ABRE, (5.0, "olá. | pra você | | que vai fazer aquela"), (9.1, "mesa de festa / temos aqui o bolo."), *FIM], pasta=tmp_path)
    ws = a["transcricao"]["segmentos"][1]["palavras"]
    ws[2][1] = ws[3][0]                                                            # «você» até o começo de «que»
    a["transcricao"]["segmentos"][2]["palavras"] = _palavras(ws[-1][1] + 0.04, "mesa de festa / temos aqui o bolo.")
    # o som acompanha as palavras novas
    x, _ = sf.read(tmp_path / "a001.wav", dtype="float32")
    x[int((ws[-1][1] + 0.02) * SR):int(14.0 * SR)] = 0.0003
    for w in a["transcricao"]["segmentos"][2]["palavras"]:
        v = _voz(0.3, 180, 0.3, SR, silabas=False)
        x[int(w[0] * SR):int(w[0] * SR) + len(v)] = v
    sf.write(tmp_path / "a001.wav", x, SR)
    s = a["transcricao"]["segmentos"][2]
    s["s"], s["e"] = s["palavras"][0][0], s["palavras"][-1][1]
    edl = _resolver([a], [("gancho", ["F01.1"], {}), ("prova", ["F01.3"], {}), ("convite", ["F01.4", "F01.5"], {})], ouvido=AV.ouvido())
    ps = [v for v in edl["voz"] if v["fala"] == "F01.3"]
    assert "pra você que vai fazer aquela mesa de festa" in " ".join(p["texto"] for p in ps)
    env = AV.ouvido()(str(tmp_path / "a001.wav"))
    for p in ps:
        mudo = [k for k in range(int(p["s0"] * 100), int(p["s1"] * 100)) if env["db"][k] <= env["limiar"]]
        seguidos = max((len(g) for g in np.split(np.array(mudo), np.where(np.diff(mudo) > 1)[0] + 1)), default=0)
        assert seguidos <= 40, p


# ---------------------------------------------------------------- a piada
def _da_piada():
    clipes = [_clipe("a001", [ABRE, (5.0, "é o doce o quê? | então segura sogra."), (10.0, "é bom demais. / serve pra quê? / esse doce aí? / serve pra fazer a sogra feliz no domingo."), *FIM]),
              _clipe("a002", [(1.0, "eu levaria o bolo de nozes.")], dur=20.0)]
    cat = _catalogo(clipes)
    d = _direcao([("gancho", ["F01.1"], {}), ("climax", ["F01.2"], {"efeitos": [{"tipo": "texto_objeto", "texto": "SEGURA SOGRA", "sobre": "F01.2", "na_palavra": "segura sogra"}]}),
                  ("prova", ["F02.1"], {}), ("convite", ["F01.4", "F01.5"], {})])
    d["trilha"]["cala"] = [{"bloco": "B2", "palavra": "o quê"}]
    return cat, d


def test_a_piada_sem_a_continuacao_volta_ao_diretor(dados):
    cat, d = _da_piada()
    x = HIST.continuacao(d, cat)
    assert (x["bloco"], x["fala"], x["de"], x["ate"]) == ("B3", "F01.3", "serve pra quê?", "sogra feliz no domingo.")
    p = HIST.pontos(d, cat)
    assert len(p) == 1 and "piada sem a continuação" in p[0] and "F01.3" in p[0]
    assert HIST.trazer(d, cat) and d["blocos"][2]["falas"][0]["id"] == "F01.3" and d["blocos"][2]["falas"][1]["id"] == "F02.1"
    assert HIST.trazer(d, cat) == [] and HIST.pontos(d, cat) == [], "repetir não muda nada"


def test_conversa_de_gravacao_e_outro_assunto_nao_viram_continuacao(dados):
    base, d = _da_piada()

    def com(texto, **extra):
        cat = copy.deepcopy(base)
        cat["clipes"][0]["falas"][2].update(texto=texto, **extra)
        return cat
    for texto in ("corta! qual é o próximo take? agora grava lá na frente do balcão.", "como é que eu falo isso? pera aí que eu errei, vou de novo.",
                  "que horas você fecha hoje? hoje a gente fecha às seis.", "corta! serve pra quê esse doce? agora fala do bolo de nozes."):
        assert HIST.continuacao(d, com(texto)) is None and HIST.pontos(d, com(texto)) == [], texto
        e = copy.deepcopy(d)
        assert HIST.trazer(e, com(texto)) == [] and e == d
    boa = "é bom demais. serve pra quê esse doce aí? serve pra fazer a sogra feliz no domingo."
    assert HIST.continuacao(d, com(boa))["certa"] is True
    assert HIST.continuacao(d, com(boa, voz="B")) is None and HIST.continuacao(d, com(boa, ditado="F01.4")) is None
    # quem responde está atrás da câmera
    fora = {"a001": {"transcricao": {"ouvido": {"fora": [[10.0, 16.0]]}}}}
    assert HIST.continuacao(d, com(boa), fora) is None and HIST.continuacao(d, com(boa), {"a001": {}})
    # voz que ninguém mediu: avisa, não põe sozinho
    e, cat = copy.deepcopy(d), com(boa, voz=None)
    av = HIST.trazer(e, cat)
    assert e["blocos"] == d["blocos"] and len(av) == 1 and "ninguém mediu" in av[0] and "confira" in HIST.pontos(d, cat)[0]


def test_sem_piada_ou_sem_pergunta_de_verdade_nao_inventa(dados):
    cat, d = _da_piada()
    sem = copy.deepcopy(d)
    sem["trilha"]["cala"] = []
    assert HIST.continuacao(sem, cat) is None
    for texto in ("é bom demais. entendeu? é o melhor que tem aqui.", "é bom demais. serve pra festa e pra casa."):
        c2 = copy.deepcopy(cat)
        c2["clipes"][0]["falas"][2]["texto"] = texto
        assert HIST.continuacao(d, c2) is None, texto
    longe = copy.deepcopy(cat)
    longe["clipes"][0]["falas"][2].update(t0=24.0, t1=29.0)
    assert HIST.continuacao(d, longe) is None
    assert HIST.pontos({"blocos": None}, cat) == [] and HIST.trazer({}, None) == []


def test_a_fala_da_piada_vai_ate_onde_a_continuacao_comeca(dados, tmp_path):
    """A resposta é dita duas vezes sem pausa e a continuação abre o bloco seguinte: o fim colado recuava por cima da piada inteira."""
    falas = [ABRE, (5.0, "o doce o quê? | então segura sogra segura sogra é bom mesmo. serve pra quê? / serve pra fazer a sogra feliz."), *FIM]
    a = _clipe("a001", falas, pasta=tmp_path)
    edl = _resolver([a], [("gancho", ["F01.1"], {}), ("climax", [("F01.2", "o doce o quê", "então segura sogra")], {}),
                          ("prova", [("F01.2", "serve pra quê", "a sogra feliz")], {}), ("convite", ["F01.3", "F01.4"], {})], ouvido=AV.ouvido())
    por = {b: " ".join(v["texto"] for v in edl["voz"] if v["bloco"] == b) for b in ("B2", "B3")}
    assert "então segura sogra" in por["B2"] and por["B2"].endswith("é bom mesmo") and por["B3"].startswith("serve pra quê")


# ---------------------------------------------------------------- o caminho da direção
def test_o_critico_recebe_a_historia_e_a_direcao_guardada_ganha_a_continuacao(dados, monkeypatch):
    from motor.etapas import direcao as D
    from motor.memoria.loja import Loja
    vistos = []

    def falso(d, **kw):
        vistos.append((kw.get("sem_diretor"), json.loads(json.dumps(d))))
        return _resolver([_clipe("a001", [ABRE, (5.0, "o bolo já vem cortado."), *FIM])], [("gancho", ["F01.1"], {}), ("prova", ["F01.2"], {}), ("convite", ["F01.3", "F01.4"], {})]), []
    monkeypatch.setattr(D, "_resolver_uma", falso)
    cat, d = _da_piada()

    class Cerebro(D.DirecaoGuardada):
        nome, critica = "fixture", True

        def criticar(self, *, direcao, problemas, **_):
            self.recebeu = list(problemas)
            return copy.deepcopy(direcao), {"modelo": "nenhum", "entrada": 0, "saida": 0, "custo_usd": 0.0}
    novo = Cerebro(d)
    base = dict(loja=Loja(), catalogo=cat, catalogo_txt="", pedido={"texto": "reel"}, analises={}, trilhas=[])
    D.dirigir_e_resolver(cerebro=novo, **base)
    assert any("piada sem a continuação" in x for x in novo.recebeu) and vistos[-1][0] is False
    r = D.dirigir_e_resolver(cerebro=D.DirecaoGuardada(d), correcao={"direcao_anterior": d, "cena_hoje": True}, **base)
    assert vistos[-1][0] is True and r["direcao"]["blocos"][2]["falas"][0]["id"] == "F01.3" and any("ganhou a continuação" in a for a in r["avisos"])
    r = D.dirigir_e_resolver(cerebro=D.DirecaoGuardada(d), correcao={"direcao_anterior": d, "cena_hoje": False}, **base)
    assert r["direcao"]["blocos"][2]["falas"][0]["id"] == "F02.1", "filme de antes, já aprovado, sai como era"
    # correção paga com a fala travada: leva do filme de antes o que saiu, e a piada não volta à conversa; sem a trava, o diretor é livre
    do_ant = {"sem_diretor": True, "fala": {"fala_hoje": True, "fala_antes": {"tirados": [{"fonte": "C01"}]}}}
    levou = []
    monkeypatch.setattr(D, "_resolver_uma", lambda d, **kw: (levou.append((kw["sem_diretor"], kw["fala"])), falso(d, **kw))[1])
    for travada in (True, False):
        novo = Cerebro(d)
        novo.recebeu = []
        D.dirigir_e_resolver(cerebro=novo, correcao={"direcao_anterior": d, "cena_hoje": True, "fala_do_filme": do_ant, "fala_travada": travada}, **base)
        assert levou[-1] == ((True, do_ant["fala"]) if travada else (False, {"fala_hoje": True}))
        assert any("piada sem a continuação" in x for x in novo.recebeu) is not travada


def test_o_que_a_limpeza_tirou_nao_e_fala_perdida():
    from motor.etapas import direcao as D
    ant = {"voz": [{"fonte": "C01", "s0": 1.0, "s1": 3.0, "t0": 0.0, "t1": 2.0, "texto": "um"}, {"fonte": "C01", "s0": 5.0, "s1": 6.2, "t0": 2.0, "t1": 3.2, "texto": "é uma é"},
                   {"fonte": "C01", "s0": 8.0, "s1": 12.0, "t0": 3.2, "t1": 7.2, "texto": "dois que nós temos"}]}
    novo = {"voz": [{"fonte": "C01", "s0": 1.0, "s1": 3.0, "t0": 0.0, "t1": 2.0}, {"fonte": "C01", "s0": 8.0, "s1": 10.9, "t0": 2.1, "t1": 5.0}], "origem": {}}
    assert D.fala_que_sairia(novo, ant) == "é uma é"
    novo["origem"]["fala_limpa"] = {"tirados": [{"fonte": "C01", "s0": 5.05, "s1": 6.1}, {"fonte": "C01", "s0": 11.0, "s1": 11.9}]}
    assert D.fala_que_sairia(novo, ant) == ""
    novo["voz"].pop()
    assert D.fala_que_sairia(novo, ant) == "dois que nós temos"


# ---------------------------------------------------------------- a palavra dita duas vezes
def test_palavra_de_ligacao_gaguejada_fica_uma_vez(dados, tmp_path):
    edl = _filme([(5.0, "aqui você está procurando / algumas / algumas frutas maduras da feira.")], [("prova", ["F01.2"], {})])
    assert _dito(edl).count("algumas") == 1 and "procurando algumas frutas maduras" in _legenda(edl)
    assert edl["origem"]["fala_limpa"]["tirados"][0]["regra"] == "gagueira"
    # a que dá força, o filme de antes e a fala sem repetição ficam como estão
    assert _legenda(_filme([(5.0, "aqui tem fruta muito / muito boa da feira.")], [("prova", ["F01.2"], {})])).count("muito") == 2
    assert _dito(_filme([(5.0, "está procurando / algumas / algumas frutas maduras.")], [("prova", ["F01.2"], {})], hoje=False)).count("algumas") == 2


def test_gagueira_que_o_segundo_ouvido_escreveu_uma_vez_sai_do_som(dados, tmp_path, monkeypatch):
    """O texto já vem limpo («algumas frutas») e o som continua com as duas: a troca anotada diz onde está a segunda."""
    a = _clipe("a001", [ABRE, (5.0, "aqui você está procurando algumas / algumas / frutas maduras da feira."), *FIM], pasta=tmp_path)
    ws = a["transcricao"]["segmentos"][1]["palavras"]
    k = [i for i, w in enumerate(ws) if w[2] == "algumas"][1]
    s, segunda = ws[k][0], ws.pop(k)
    ws[k][0] = s                                               # «frutas» fica esticada por cima do segundo «algumas»
    bl = [("gancho", ["F01.1"], {}), ("prova", ["F01.2"], {}), ("convite", ["F01.3", "F01.4"], {})]
    sem = _resolver([copy.deepcopy(a)], bl, ouvido=AV.ouvido())
    a["transcricao"]["ouvido"] = {"trocas": [{"s": s, "e": ws[k][1], "de": "algumas fruta", "para": "frutas"}]}
    # a transcrição dobrou uma palavra dita uma vez só: o som dali é o começo da seguinte, e nada sai
    monkeypatch.setattr(FL, "distancia_do_som", lambda x, y: 2.6)
    assert not (_resolver([copy.deepcopy(a)], bl, ouvido=AV.ouvido())["origem"].get("fala_limpa") or {}).get("tirados")
    monkeypatch.setattr(FL, "distancia_do_som", lambda x, y: 1.9)
    edl = _resolver([copy.deepcopy(a)], bl, ouvido=AV.ouvido())
    de_novo = _resolver([a], bl, ouvido=AV.ouvido(), **FL.do_filme(edl)["fala"])
    assert [(v["s0"], v["s1"]) for v in de_novo["voz"]] == [(v["s0"], v["s1"]) for v in edl["voz"]]
    meio = (segunda[0] + segunda[1]) / 2
    assert any(v["s0"] < meio < v["s1"] for v in sem["voz"]) and not any(v["s0"] < meio < v["s1"] for v in edl["voz"])
    assert "procurando algumas frutas maduras" in _legenda(edl) and [x["regra"] for x in edl["origem"]["fala_limpa"]["tirados"]] == ["gagueira"]


@pytest.mark.parametrize("fala", ["quem compra leva um / um é de graça na feira", "o cliente pergunta quando? / quando quiser pode vir na feira", "você quer que. / que bom ver você na feira"])
def test_palavra_repetida_que_diz_alguma_coisa_fica(dados, fala):
    assert _dito(_filme([(5.0, fala)], [("prova", ["F01.2"], {})])).count(fala.split(" / ")[1]) == 1
    assert not (_filme([(5.0, fala)], [("prova", ["F01.2"], {})])["origem"].get("fala_limpa") or {}).get("tirados")


def test_o_som_da_mesma_palavra_fica_perto_e_o_de_outra_longe():
    x = np.random.default_rng(1).standard_normal(16000).astype(np.float32)
    def fala(hz, n):                                           # dois timbres que mudam no tempo
        k = np.arange(n) / 16000
        return sum((np.sin(2 * np.pi * f * k + 3 * np.sin(2 * np.pi * 3 * k * n / 8000)) * np.linspace(a, b, n) for f, a, b in hz), 0.01 * x[:n]).astype(np.float32)
    um, outro = [(300, 1, 0.1), (900, 0.1, 1), (2500, 0.5, 0.2)], [(600, 0.1, 1), (1800, 1, 0.1), (4000, 0.1, 0.8)]
    assert FL.distancia_do_som(fala(um, 8000), fala(um, 6500)) < FL.distancia_do_som(fala(um, 8000), fala(outro, 6500))
    assert FL.distancia_do_som(x[:100], x) is None


# ---------------------------------------------------------------- 29/12: as pontas da fala, no som e nas palavras do servidor
def test_a_palavra_da_frase_vizinha_nao_entra_na_fala(dados):
    meio = [(5.0, "isso aqui é bom demais."), (round(_palavras(5.0, "isso aqui é bom demais.")[-1][1] + 0.04, 2), "nosso molho da casa leva pimenta.")]
    bl = [("prova", ["F01.3"], {})]
    antes, hoje = (_filme(meio, bl, hoje=h) for h in (False, True))
    assert "demais nosso molho" in _dito(antes) and "demais" not in _dito(hoje) and "nosso molho da casa leva pimenta" in _dito(hoje)
    # a palavra que a direção escreveu na ponta manda
    assert "demais nosso molho" in _dito(_filme(meio, [("prova", [("F01.3", "demais. nosso molho", None)], {})]))


def _colado(pasta, meio, bl, *, mudo=(), vizinha=None, **kw):
    """O filme com som: as palavras de `meio` são fala corrida, e entre as posições `mudo` (tempo da gravação) o som some por 60 ms (o vale)."""
    a = _clipe("a001", [ABRE, *meio, *FIM], pasta=pasta)
    x, _ = sf.read(pasta / "a001.wav", dtype="float32")
    ws = a["transcricao"]["segmentos"][1]["palavras"]
    v = _voz(ws[-1][1] - ws[0][0], 180, 0.3, SR, silabas=False)
    x[int(ws[0][0] * SR):int(ws[0][0] * SR) + len(v)] = v
    for t in mudo:
        x[int((t - 0.03) * SR):int((t + 0.03) * SR)] = 0.0002
    sf.write(pasta / "a001.wav", x, SR)
    n = len(a["transcricao"]["segmentos"])
    if vizinha:
        vizinha(a)
    return _resolver([a], [("gancho", ["F01.1"], {}), *bl, ("convite", [f"F01.{n - 1}", f"F01.{n}"], {})], ouvido=AV.ouvido(), **kw)


def test_a_pausa_longe_nao_traz_o_resto_da_frase_de_antes(dados, tmp_path):
    """«Fazer aquela / mesa farta temos aqui o doce»: a direção pediu desde «temos», e a volta até a pausa trazia «mesa farta» sem começo."""
    texto = "pra você que vai fazer aquela / mesa farta temos aqui o doce de nozes."
    ws = _palavras(5.0, texto)
    k = next(i for i, w in enumerate(ws) if w[2] == "temos")
    vale = (ws[k - 1][1] + ws[k][0]) / 2
    pausa = (ws[k - 3][1] + ws[k - 2][0]) / 2
    bl = [("prova", [("F01.2", "temos aqui o doce", None)], {})]
    fala = lambda e: next(v for v in e["voz"] if v["fala"] == "F01.2")      # noqa: E731
    edl = _colado(tmp_path, [(5.0, texto)], bl, mudo=(vale, pausa - 0.05, pausa, pausa + 0.05))
    assert fala(edl)["texto"].startswith("temos aqui") and abs(fala(edl)["s0"] - vale) < 0.06
    # o ajuste do filme pronto acerta a ponta igual; o filme da régua de antes não ganha ponta nova
    kw = FL.do_filme(edl)["fala"]
    assert edl["origem"]["fala_regua"] == 2 and kw["fala_antes"]["pontas"] is True
    outro = _colado(tmp_path, [(5.0, texto)], bl, mudo=(vale, pausa - 0.05, pausa, pausa + 0.05), **kw)
    assert [(v["s0"], v["s1"]) for v in outro["voz"]] == [(v["s0"], v["s1"]) for v in edl["voz"]] and outro["origem"]["fala_regua"] == 2
    velho = _colado(tmp_path, [(5.0, texto)], bl, mudo=(vale, pausa - 0.05, pausa, pausa + 0.05), fala_hoje=True, fala_antes={})
    assert velho["origem"]["fala_regua"] == 1


def test_a_fala_que_acaba_num_recomeco_volta_a_frase_inteira(dados, tmp_path):
    texto = "aqui vai a batata do lado, fazer bonito batata..."
    ws = _palavras(5.0, texto)
    k = next(i for i, w in enumerate(ws) if w[2] == "lado,")
    vale = (ws[k][1] + ws[k + 1][0]) / 2
    edl = _colado(tmp_path, [(5.0, texto)], [("prova", ["F01.2"], {})], mudo=(vale - 0.05, vale, vale + 0.05))
    assert "do lado" in _dito(edl) and "bonito" not in _dito(edl) and edl["origem"]["fala_limpa"]["tirados"][0]["regra"] == "rabo"
    # sem ponto de corte no som, a fala fica como estava
    assert "bonito batata" in _dito(_colado(tmp_path, [(5.0, texto)], [("prova", ["F01.2"], {})]))


def test_as_palavras_depois_da_gaguejada_se_apertam_no_que_sobra(dados, tmp_path, monkeypatch):
    """A correção dividiu o tempo da troca inteira («algumas fruta madura») entre as palavras certas: a primeira acabava antes de a repetida acabar."""
    a = _clipe("a001", [ABRE, (5.0, "aqui você está procurando algumas / algumas / frutas maduras da feira."), *FIM], pasta=tmp_path)
    ws = a["transcricao"]["segmentos"][1]["palavras"]
    k = [i for i, w in enumerate(ws) if w[2] == "algumas"][1]
    s, e = ws[k][0], ws[k + 2][1]
    segunda = ws.pop(k)
    meio = round(s + 0.25, 3)
    ws[k][:2], ws[k + 1][:2] = [s, meio], [meio, e]
    a["transcricao"]["ouvido"] = {"trocas": [{"s": s, "e": e, "de": "algumas fruta madura", "para": "frutas maduras"}]}
    monkeypatch.setattr(FL, "distancia_do_som", lambda x, y: 1.9)
    edl = _resolver([a], [("gancho", ["F01.1"], {}), ("prova", ["F01.2"], {}), ("convite", ["F01.3", "F01.4"], {})], ouvido=AV.ouvido())
    m = (segunda[0] + segunda[1]) / 2
    assert not any(v["s0"] < m < v["s1"] for v in edl["voz"]) and "procurando algumas frutas maduras" in _legenda(edl)


def test_quem_levanta_de_tras_do_balcao_surge_e_quem_levanta_a_peca_nao():
    from motor.etapas import entrada_em_cena as EC
    for d in ("funcionário levanta de trás do balcão de mármore", "ela se levanta de trás da mesa", "a pessoa sai de trás da porta"):
        assert EC._LEVANTA.search(d) and not EC._SURGE.search(d), d
    for d in ("funcionário levanta a peça de trás do balcão", "levanta a mão", "ela sai da loja"):
        assert not EC._SURGE.search(d) and not EC._LEVANTA.search(d), d


@pytest.mark.parametrize("texto", ["temos queijo coalho, manteiga da terra, doce de leite e", "temos goiabada cremosa, rapadura, mel de engenho e muito mais",
                                   "temos vestido de festa, calça jeans, sabonete e", "temos bolo de milho, cocada, pudim de tapioca e"])
def test_a_lista_que_acaba_aberta_nao_perde_produto(dados, tmp_path, texto):
    ws = _palavras(5.0, texto)
    v = [(a[1] + b[0]) / 2 for a, b in zip(ws, ws[1:]) if a[2].endswith(",")]
    edl = _colado(tmp_path, [(5.0, texto)], [("prova", ["F01.2"], {})], mudo=[t + d for t in v for d in (-0.05, 0, 0.05)])
    assert " ".join(texto.replace(",", "").split()[-5:-1]) in _dito(edl).replace(",", "")


@pytest.mark.parametrize("trava,nova", [(None, True), ({"pontas": True}, True), ({}, False)])
def test_a_abertura_do_filme_que_ja_existe_nao_muda(trava, nova):
    """«Levanta de trás do balcão» só vale para o filme novo: no ajuste do antigo a voz passaria a esperar pela entrada."""
    import types

    from motor.etapas import entrada_em_cena as EC
    rosto = [0.4, 0.3, 0.25, 0.22]
    c = {"id": "C01", "momentos": [{"t0": 0.0, "t1": 3.0, "desc": "funcionário levanta de trás do balcão"}]}
    R_ = types.SimpleNamespace(d={"blocos": [{"id": "B1", "falas": [{"id": "F01.1"}]}]}, clipe={"C01": c}, fala_antes=trava, _rostos_medidos=lambda cid: [(0.0, None), (1.0, rosto), (2.0, rosto)],
                               _rosto_perto=lambda cid, t: (t, rosto), _limites_da_fonte=lambda cid, s: (0.0, 20.0), _sem_voz=lambda cid, s, d: 99.0,
                               _serie=lambda cid: None)
    limpo, EC._limpo = EC._limpo, lambda *a: True
    try:
        assert bool(EC.achar(R_, {("B1", 0): {"clipe": "C01", "pecas": [(1.3, 4.0)]}})) is nova
    finally:
        EC._limpo = limpo


def test_a_imagem_entra_na_fala_que_diz_a_palavra(dados, monkeypatch):
    """A direção prendeu a imagem à fala vizinha: ela entrava antes de a palavra ser dita."""
    meio = [(5.0, "bota no forno e fica muito bom demais."), (9.0, "aqui do lado vai um bolo de milho quentinho.")]
    d, o = {}, FL.limpar
    monkeypatch.setattr(FL, "limpar", lambda r, res: (o(r, res), d.update(r.d))[0])
    itens = [{"tipo": "texto_objeto", "texto": "BOLO", "sobre": "F01.2", "na_palavra": "bolo de milho"}, {"tipo": "texto_objeto", "texto": "BOM", "sobre": "F01.2", "na_palavra": "muito bom"},
             {"tipo": "texto_objeto", "texto": "NADA", "sobre": "F01.2", "na_palavra": "palavra que ninguém diz"}]
    _filme(meio, [("climax", ["F01.2", "F01.3"], {"efeitos": itens})])
    assert [x["sobre"] for x in d["blocos"][1]["efeitos"]] == ["F01.3", "F01.2", "F01.2"]
    # o filme feito antes desta régua fica como a direção escreveu
    _filme(meio, [("climax", ["F01.2", "F01.3"], {"efeitos": itens})], fala_hoje=True, fala_antes={})
    assert [x["sobre"] for x in d["blocos"][1]["efeitos"]] == ["F01.2"] * 3


def test_a_ancora_quase_igual_fica_na_fala_dela():
    q = FL._Limpeza._quase
    assert q("a picanha maturada".split(), "chegaram as picanhas maturadas hoje".split()) and q("bolo de milho".split(), "um bolo de milho".split())
    assert not q("então segura sogra".split(), "ou molho segura sogra".split()) and not q("batata assada".split(), "fica show de bola".split())
