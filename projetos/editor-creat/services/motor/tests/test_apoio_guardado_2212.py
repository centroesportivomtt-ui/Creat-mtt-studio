"""22/12 (açougue v15 a v18): a imagem de apoio já presa ao projeto pela direção antiga só volta ao filme se a prateleira de HOJE
ainda a escolheria para a busca. Vale no encaixe da direção guardada, no resolvedor sozinho e no EDL que o conserto local herda.
Tudo sintético; nenhum teste faz rede."""
from __future__ import annotations

import copy
import json

import validar
from b_sintetico import TRILHAS, analise
from test_apoio_externo import Internet
from test_prateleira import FOTOS, ITEM, ITENS, _filme, _isolado, _item, _servico, casa, pequena  # noqa: F401 - fixtures

from motor.apoio_externo import fonte, prateleira
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo
from motor.etapas import conserto_local as CL
from motor.etapas import direcao as D
from motor.memoria.loja import Loja


def _prateleira(tmp_path, monkeypatch, itens, nome="outra.json"):
    """Troca a prateleira no meio do teste: os conceitos de verdade, os itens do teste."""
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    arq = tmp_path / nome
    teste = {"teste": {"nome": "Fonte de teste", "licenca": "cc0", "declaracao": "https://isorepublic.com/license/", "diz": "CC0"}}
    arq.write_text(json.dumps({"fontes": teste, "conceitos": d["conceitos"], "compostos": d["compostos"], "itens": itens}), encoding="utf-8")
    monkeypatch.setattr(prateleira, "ARQ", arq)


def _sem(n):
    return [m for m in ITENS if m["id"] != f"pr-{n}"]


def _de_novo(casa, d, net=None, fora=True):
    """A direção GUARDADA resolvida de novo pelo caminho do motor (direcao._resolver_uma), como no encaixe grátis."""
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    achar = lambda fs: {}  # noqa: E731
    if fora:
        achar.fora = _servico(casa, net)
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar)
    assert prob == []
    return edl


def _de_apoio(edl):
    return [p for p in edl["planos"] if p.get("origem") == "apoio"]


def test_a_pergunta_a_prateleira_de_hoje(tmp_path, monkeypatch):
    """`so_com`, produto do cliente e ficha que perdeu o conceito: a mesma imagem, a mesma busca, e a resposta de hoje."""
    _prateleira(tmp_path, monkeypatch, [_item("mesa-com-velas", ["ceia", "mesa_posta", "vela"]), _item("ave-na-mesa", ["peru", "ceia"]),
                                         _item("so-mesa", ["mesa_posta", "vela"]), _item("batata", ["batata"])])
    ceia = {"busca": "ceia de Natal", "busca_en": "christmas dinner table"}
    assert "comida" in prateleira.responde("pr-mesa-com-velas", ceia)                         # refeição só com comida na imagem
    assert "não é mais de" in prateleira.responde("pr-so-mesa", {**ceia, "palavra": "fazer sua ceia"})      # a ficha perdeu o conceito
    assert prateleira.responde("pr-ave-na-mesa", ceia) == ""
    assert "cliente vende" in prateleira.responde("pr-ave-na-mesa", ceia, ["Peru Sadia Especial"])
    assert prateleira.responde("pr-mesa-com-velas", {"busca": "mesa posta com velas"}) == ""       # a ficha vale para o que ela mostra
    assert prateleira.responde("pr-sumiu", ceia) and prateleira.responde("pr-batata", {"busca": "batata"}) == ""
    f = {"provedor": "prateleira", "ref": "pr-mesa-com-velas", "busca": "ceia de Natal"}
    assert fonte.nao_serve_mais(f, palavra="ceia") and fonte.nao_serve_mais({**f, "provedor": "pixabay"}) == ""      # banco de fora não é perguntado
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")
    assert fonte.nao_serve_mais(f) == ""                                                       # prateleira desligada: o filme sai como saía


def test_o_acervo_de_verdade_recusa_a_mesa_com_velas_e_fica_com_as_outras_do_acougue():
    assert prateleira.responde("pr-mesa-de-festa-posta-com-velas", {"busca": "ceia de Natal", "busca_en": "christmas dinner table"})
    for ref, pt, en in (("pr-batatas-com-alecrim", "batata", "roasted potatoes"), ("pr-cristais-de-sal-grosso-de-perto", "sal grosso", "coarse salt"),
                        ("pr-lenha-em-brasa-com-chama", "brasa", "charcoal grill fire"), ("pr-milho-carnes-e-legumes-na-churrasqueira", "churrasco", "barbecue grill meat")):
        assert prateleira.responde(ref, {"busca": pt, "busca_en": en}) == "", ref


def test_direcao_guardada_nao_traz_de_volta_a_imagem_que_a_prateleira_de_hoje_nao_escolheria(pequena, casa, tmp_path, monkeypatch):
    d, edl, _ = _filme(casa, Internet(("casal.jpg", FOTOS["casal"])), dict(ITEM))
    assert len(_de_apoio(edl)) == 1 and d["blocos"][1]["cobertura"][0]["apoio"]["ref"] == "pr-casal"
    igual = _de_novo(casa, copy.deepcopy(d))                                                   # a prateleira não mudou: o filme sai igual
    assert [(p["t0"], p["t1"], p["fonte"]) for p in igual["planos"]] == [(p["t0"], p["t1"], p["fonte"]) for p in edl["planos"]]
    # a ficha perdeu o conceito (a foto continua na prateleira, só não é mais «casal») e não há outra de casal
    _prateleira(tmp_path, monkeypatch, [*_sem("casal"), _item("casal", ["praia"])])
    d2 = copy.deepcopy(d)
    novo = _de_novo(casa, d2)
    assert _de_apoio(novo) == [] and not any(f.get("origem") == "apoio" for f in novo["fontes"].values()) and validar.erros("edl", novo) == []
    assert not any(c.get("apoio") for b in d2["blocos"] for c in b.get("cobertura") or [])    # a direção guardada fica sem a ficha velha
    assert any("a imagem guardada (pr-casal) não entra de novo" in a and "fica quem fala" in a for a in novo["origem"]["avisos"])
    # (conferência) mesmo havendo hoje outra imagem para a mesma busca, a frase NÃO é procurada de novo no encaixe da direção guardada:
    # fica quem fala (outra imagem no mesmo lugar tirava o rótulo de outra coisa da tela outra vez; e o encaixe grátis não vai à rede)
    _prateleira(tmp_path, monkeypatch, [*_sem("casal"), _item("casal", ["praia"]), _item("casal-2", ["casal"], foto=FOTOS["casal"])], "terceira.json")
    d3 = copy.deepcopy(d)
    net = Internet(("casal.jpg", FOTOS["casal"]))
    fica = _de_novo(casa, d3, net)
    assert not any(c.get("apoio") or c.get("busca") == "casal" for b in d3["blocos"] for c in b.get("cobertura") or [])
    assert _de_apoio(fica) == [] and validar.erros("edl", fica) == [] and net.pedidos == []
    falas = lambda e: [(v["t0"], v["t1"]) for v in e["voz"]]  # noqa: E731
    assert falas(fica) == falas(edl) and fica["duracao"] == edl["duracao"]                    # a fala e a duração não mudam: só a imagem não entra


def test_o_resolvedor_sozinho_tambem_recusa_e_avisa(pequena, casa, tmp_path, monkeypatch):
    """Caminho que resolve a direção guardada sem passar pela limpeza do apoio: o resolvedor não faz clipe da ficha, o item sai da
    cobertura (momento que não existe derrubaria a resolução) e o aviso diz o porquê."""
    d, edl, _ = _filme(casa, Internet(("casal.jpg", FOTOS["casal"])), dict(ITEM))
    _prateleira(tmp_path, monkeypatch, [*_sem("casal"), _item("casal", ["praia"])])
    monkeypatch.setattr(BF, "_limpar_apoio", lambda d, c, f: [])                               # a limpeza de antes: só a ficha inteira
    novo = _de_novo(casa, copy.deepcopy(d), fora=False)
    assert _de_apoio(novo) == [] and validar.erros("edl", novo) == []
    assert any("a imagem guardada não entra de novo" in a and "fica quem fala" in a for a in novo["origem"]["avisos"])


def test_edl_herdado_pelo_conserto_perde_a_imagem_e_o_texto_de_tela_volta_inteiro(pequena, casa, tmp_path, monkeypatch):
    d, edl, _ = _filme(casa, Internet(("casal.jpg", FOTOS["casal"])), dict(ITEM))
    p = _de_apoio(edl)[0]
    fid = p["fonte"]
    # como o resolvedor deixa: o rótulo de outra coisa saiu quando a imagem entrou, e o `ate` de antes ficou guardado
    edl["motion"] = [m for m in edl["motion"] if not str(m.get("id")).startswith("texto_")]
    edl["motion"].append({"id": "texto_B2_9", "modelo": "rotulo", "de": round(p["t0"] - 1.3, 3), "ate": round(p["t0"], 3),
                          "props": {"titulo": "CARNES SELECIONADAS", "x": 60, "y": 330}})
    edl["origem"]["texto_cedeu"] = [{"id": "texto_B2_9", "ate": round(p["t0"] + 0.9, 3), "plano": p["id"]}]
    assert validar.erros("edl", edl) == []
    antes = copy.deepcopy(edl)
    assert BF.apoio_que_nao_serve(edl) == [] and edl == antes                                  # a prateleira ainda responde: nada muda
    _prateleira(tmp_path, monkeypatch, [*_sem("casal"), _item("casal", ["praia"])])
    novo, feitos, _ = CL.consertar(antes, {"aprovado": False, "checagens": []})
    assert _de_apoio(novo) == [] and fid not in novo["fontes"] and validar.erros("edl", novo) == []
    assert not novo["origem"].get("apoio_externo")
    rot = next(m for m in novo["motion"] if m["id"] == "texto_B2_9")
    assert rot["ate"] == round(p["t0"] + 0.9, 3)                                               # inteiro de novo
    assert any("não entra de novo" in n for n in feitos) and any("volta inteiro" in n for n in feitos)
    falas = lambda e: [(v["t0"], v["t1"], v.get("fala")) for v in e["voz"]]  # noqa: E731
    assert falas(novo) == falas(antes) and novo["duracao"] == antes["duracao"]                 # só a imagem muda: a fala é a mesma
    # filme de antes de 22/12 (sem o `ate` guardado): o rótulo volta com o tempo de rótulo
    del antes["origem"]["texto_cedeu"]
    velho = copy.deepcopy(antes)
    assert BF.apoio_que_nao_serve(velho)
    assert next(m for m in velho["motion"] if m["id"] == "texto_B2_9")["ate"] > p["t0"] + 0.5


def test_sem_a_palavra_falada_a_regra_do_natal_nao_tira_a_imagem_de_natal(tmp_path, monkeypatch):
    """Conferência de 22/12: a imagem com cara de Natal só é escolhida quando a FALA é de Natal, e o EDL já montado não guarda a
    palavra falada. Perguntar sem a palavra não pode aplicar essa regra: tirava do filme de Natal a imagem certa (11 no acervo)."""
    _prateleira(tmp_path, monkeypatch, [_item("presente-de-natal", ["presente", "natal"]), _item("batata", ["batata"])])
    pres = {"busca": "presente", "busca_en": "gift"}
    assert [m["id"] for m in prateleira.candidatos({**pres, "palavra": "Natal"}, projeto="p_t")] == ["pr-presente-de-natal"]      # a escolha de hoje
    assert prateleira.candidatos({**pres, "palavra": "presente"}, projeto="p_t") == []          # fala sem Natal: a escolha não a traz
    assert prateleira.responde("pr-presente-de-natal", pres) == ""                               # o EDL herdado (sem a palavra): a imagem fica
    assert prateleira.responde("pr-presente-de-natal", {**pres, "palavra": "presente de Natal"}) == ""
    assert prateleira.responde("pr-presente-de-natal", {**pres, "palavra": "presente"})          # com a palavra (a direção guardada) a regra vale
    assert prateleira.responde("pr-batata", pres)                                                # o resto da pergunta continua valendo sem a palavra


def test_o_conserto_nao_tira_a_imagem_de_natal_do_edl_herdado(pequena, casa, tmp_path, monkeypatch):
    d, edl, _ = _filme(casa, Internet(("casal.jpg", FOTOS["casal"])), dict(ITEM))
    assert len(_de_apoio(edl)) == 1
    # a ficha do plano é de «casal» com cara de Natal: escolhida porque a fala era de Natal, que o EDL não guarda
    _prateleira(tmp_path, monkeypatch, [*_sem("casal"), _item("casal", ["casal", "natal"])])
    antes = copy.deepcopy(edl)
    assert BF.apoio_que_nao_serve(edl) == [] and edl == antes
