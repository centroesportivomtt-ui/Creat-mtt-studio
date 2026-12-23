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


def _catalogo(clipes):
    """Uma fala por segmento da transcrição (o catálogo de verdade junta as vizinhas; aqui cada uma tem o seu id)."""
    from motor.etapas import catalogo
    cat, _ = catalogo.montar(clipes, {"texto": "reel"}, "p_t")
    for c, a in zip(cat["clipes"], clipes):
        n = int(c["id"][1:])
        c["falas"] = [{"id": f"F{n:02d}.{k}", "t0": s["s"], "t1": s["e"], "texto": s["texto"], "voz": None} for k, s in enumerate(a["transcricao"]["segmentos"], 1)]
    return cat


def _direcao(blocos: list) -> dict:
    """[(função, [falas], {campos do bloco})] -> direção; fala é o id ou (id, de, até)."""
    d = direcao()
    d.update(gancho={"texto_tela": []}, duracao_alvo=20, vel_fala=1.0, tipografia={"par": "acougue_de_bairro"})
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
    for t in ("o que é que tem", "não é não", "um dia após o outro", "vem vem", "de pouco em pouco"):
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


FRASE_2X = [(5.0, "então mostra o tempero. / nós temos tudo aqui na loja. / aqui tem cobertura pra bolo."),
            (12.0, "granulado ou coco ralado. / nós temos tudo aqui na loja também. / serve em casa.")]


def test_frase_repetida_em_poucos_segundos_fica_uma_vez(dados):
    bl = [("prova", ["F01.2", "F01.3"], {})]
    antes, hoje = (_filme(FRASE_2X, bl, hoje=h) for h in (False, True))
    assert _dito(antes).count("temos tudo aqui na loja") == 2 and _dito(hoje).count("temos tudo aqui na loja") == 1
    assert "coco ralado serve em casa" in _dito(hoje) and "coco ralado serve em casa" in _legenda(hoje)      # o «também» não fica solto
    peca = [v for v in hoje["voz"] if v["fala"] == "F01.3"]
    assert len(peca) == 2 and peca[1]["s0"] - peca[0]["s1"] > 2.0                                              # as palavras saíram do som também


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
