"""22/12: a prateleira da casa (motor/apoio_externo/prateleira.py): palavra vira conceito sem falso positivo, a escolha vem antes dos bancos e
respeita as proibições, o arquivo só entra se o sha256 confere, e sem rede o filme sai como saía. Nenhum teste faz rede."""
from __future__ import annotations

import hashlib
import json
import re
import time
import types
import urllib.error

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao
from test_apoio_externo import VERDE, VERMELHO, Internet, _consertar, _foto, _reprovado

from motor import disco
from motor.apoio_externo import consultas, fonte, licencas, prateleira
from motor.apoio_externo.rede import Rede, host_ok, pagina_ok
from motor.apoio_externo.servico import Apoio
from motor.cerebro import orcamento
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo
from motor.etapas import direcao as D
from motor.etapas.armazem_b import Armazem
from motor.memoria.loja import Loja

FOTOS = {"brasa-1": _foto(VERMELHO), "brasa-2": _foto(VERDE), "casal": _foto((200, 0, 0))}


def _item(n, conceitos, foto=None, **k):
    b = foto or FOTOS.get(n) or n.encode()
    return {"id": f"pr-{n}", "fonte": "teste", "tipo": "imagem", "conceitos": conceitos, "pt": n, "en": n, "url": f"https://isorepublic.com/{n}.jpg",
            "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b), "w": 853, "h": 1280, "cx": 0.5, "cy": 0.5, "autor": "Ana",
            "pagina": f"https://isorepublic.com/photo/{n}/", "licenca": "cc0", "pessoas": "nenhuma", "porque": "teste", **k}


ITENS = [_item("brasa-1", ["brasa", "churrasco"]), _item("brasa-2", ["brasa"]), _item("picanha", ["picanha", "carne", "brasa"]),
         _item("casal", ["casal"]), _item("arvore", ["natal"]), _item("vela-de-natal", ["vela", "natal"]), _item("vela", ["vela"]),
         _item("manga", ["manga", "fruta"]), _item("batata", ["batata"]), _item("larga", ["praia"], w=6000, h=4000, cx=0.8, cy=0.4)]


@pytest.fixture(autouse=True)
def _isolado(monkeypatch):
    monkeypatch.setattr(Rede, "_descanso", {})
    for n in ("EDITOR_PRATELEIRA", "EDITOR_APOIO_EXTERNO", "EDITOR_APOIO_IA", "PIXABAY_API_KEY", "PEXELS_API_KEY", "EDITOR_APOIO_FILME_MAX", "EDITOR_APOIO_LIVRE_GB"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("EDITOR_APOIO_ABERTOS", "0")
    monkeypatch.setenv("EDITOR_NICE", "0")
    monkeypatch.setattr(disco, "livre", lambda _d: 50 << 30)


@pytest.fixture()
def pequena(tmp_path, monkeypatch):
    """Dez itens inventados com os conceitos de verdade."""
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    arq = tmp_path / "prateleira.json"
    arq.write_text(json.dumps({"fontes": {"teste": {"nome": "Fonte de teste", "licenca": "cc0", "declaracao": "https://isorepublic.com/license/", "diz": "CC0"}},
                               "conceitos": d["conceitos"], "itens": ITENS}), encoding="utf-8")
    monkeypatch.setattr(prateleira, "ARQ", arq)


@pytest.fixture()
def casa(tmp_path):
    cfg = types.SimpleNamespace(dados=tmp_path / "dados", nice=0, threads=2)
    cfg.dados.mkdir()
    return cfg, Armazem(dados=cfg.dados)


class SemOlho:
    """O modelo de imagem não pode ser chamado pela prateleira."""
    def __getattr__(self, n):
        raise AssertionError(f"a prateleira pediu o modelo ({n})")


def _servico(casa, net=None, projeto="p_t", **k):
    return Apoio(casa[0], casa[1], projeto, rede=Rede(net or Internet()), vetorizador=SemOlho(), **k)


def _refs(casa, itens, **k):
    s = _servico(casa, **k)
    return [f and f["ref"] for f, _ in s.achar(itens)]


# ================================================================ 1. o arquivo de verdade
def test_o_arquivo_da_casa_esta_inteiro_e_so_tem_metadado():
    bruto = prateleira.ARQ.read_text(encoding="utf-8")
    d, cat = json.loads(bruto), prateleira.catalogo()
    assert len(d["itens"]) >= 250 and len(cat["itens"]) == len(d["itens"])                     # nenhuma ficha caiu fora na leitura
    assert "base64" not in bruto and "@" not in bruto                                          # nem imagem, nem endereço de e-mail de autor
    assert len({m["sha256"] for m in d["itens"]}) == len(d["itens"]) == len({m["url"] for m in d["itens"]})
    for m in d["itens"]:
        assert host_ok(m["url"]) and pagina_ok(m["pagina"]) and m["licenca"] in ("cc0", "pdm") and m["bytes"] <= (60 if m["tipo"] == "video" else 25) << 20, m["id"]
        assert min(m["w"], m["h"]) >= (1080 if m["tipo"] == "video" else 1400), m["id"]
        assert m["pessoas"] in ("nenhuma", "maos", "costas", "silhueta", "desfocada", "parte do corpo") and m["porque"] and m["pt"] and m["en"], m["id"]
    for f in d["fontes"].values():
        assert f["declaracao"].startswith("https://") and f["diz"]
    for c in ("carne", "churrasco", "brasa", "batata", "ceia", "natal", "casal", "sal", "ervas", "cerveja", "pao", "queijo", "cafe"):
        assert len(cat["por"].get(c, [])) >= 3, c


def test_nenhum_termo_vale_para_dois_conceitos():
    vistos = {}
    for c, x in json.loads(prateleira.ARQ.read_text(encoding="utf-8"))["conceitos"].items():
        for t in x["pt"]:
            k = tuple(prateleira._tokens(t))
            assert vistos.setdefault(k, c) == c, (t, c, vistos[k])


# ================================================================ 2. palavra -> conceito
@pytest.mark.parametrize("texto,quer", [
    ("sal grosso na carne", ["sal", "carne"]), ("batata frita crocante", ["batata_frita"]), ("batata na brasa", ["batata", "brasa"]),
    ("contra-filé grelhado", ["bife"]), ("manga madura", ["manga"]), ("homem dobrando a manga da camisa", []), ("camisa azul de manga", []),
    ("vela acesa", ["vela"]), ("barco à vela", []), ("ele é pão duro", []), ("pão de queijo", []), ("pães fresquinhos", ["pao"]),
    ("vai mandar brasa", []), ("chuva de ofertas", []), ("suco de laranja", ["suco"]), ("ceia de Natal", ["ceia"]), ("moro em Natal RN", []),
    ("peru assado", ["peru"]), ("viagem ao Peru", ["viagem"]), ("banco da praça", []), ("descascar o abacaxi", []), ("lua de mel", []),
    ("chimichurri", ["chimichurri"]), ("água de coco", ["coco"]), ("dar água na boca", []), ("leve de brinde", [])])
def test_conceito_sem_falso_positivo(texto, quer):
    assert prateleira.conceitos_de(texto) == quer


def test_a_palavra_falada_decide_e_busca_de_outro_assunto_nao_e_atendida(pequena, casa):
    assert _refs(casa, [{"busca": "casal com carne na brasa", "palavra": "casal"}]) == ["pr-casal"]
    assert _refs(casa, [{"busca": "batata na brasa", "palavra": "batatinha"}]) == ["pr-batata"]
    assert _refs(casa, [{"busca": "prego enferrujado perto da batata"}, {"busca": "rua pela janela"}, {"busca": "sapateado irlandês", "busca_en": "potato"}, {"busca": "homem arregaçando a manga", "palavra": "manga"}]) == [None] * 4


def test_fala_crua_do_conserto_so_vale_para_palavra_que_nao_engana(monkeypatch):
    assert consultas.da_fala("joga a batata aqui")["busca"] == "batata"
    assert consultas.da_fala("me dá um minuto, amor, e faz a conta") is None
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")
    assert consultas.da_fala("joga a batata aqui") is None


# ================================================================ 3. a escolha
def test_vem_antes_dos_bancos_sem_rede_e_sem_modelo(pequena, casa, monkeypatch):
    monkeypatch.setenv("PIXABAY_API_KEY", "chave-falsa-de-teste-0123456789")
    net = Internet()
    s = _servico(casa, net)
    (f, motivo), = s.achar([{"busca": "brasa", "busca_en": "charcoal", "palavra": "brasa"}])
    assert f["provedor"] == "prateleira" and f["ref"] in ("pr-brasa-1", "pr-brasa-2") and motivo == "" and net.pedidos == [] and fonte.valida(f)
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")                                                # desligada: a frase vai para o banco, como antes
    assert s.achar([{"busca": "brasa", "busca_en": "charcoal"}])[0][0] is None and net.pedidos and s.da_prateleira() == ""


def test_nao_repete_no_filme_e_varia_entre_projetos(pequena, casa):
    pede = [{"busca": "brasa", "palavra": "brasa"}] * 4
    achou = _refs(casa, pede)
    assert len(set(achou[:3])) == 3 and achou[3] is None and achou[2] == "pr-picanha"            # a que é mais outra coisa fica por último
    assert achou == _refs(casa, pede)                                                          # o mesmo projeto escolhe sempre igual
    assert {_refs(casa, pede[:1], projeto=f"p_{i}")[0] for i in range(12)} == {"pr-brasa-1", "pr-brasa-2"}
    prateleira.usou(casa[0], achou[0], "p_outro")                                              # outro filme usou: a vez passa
    assert _refs(casa, pede[:1]) == [achou[1]]
    prateleira.usou(casa[0], achou[0], "p_t")                                                  # o uso do próprio filme não muda a escolha dele
    assert _refs(casa, pede[:1]) == [achou[0]]


def test_as_proibicoes_continuam_valendo(pequena, casa):
    assert _refs(casa, [{"busca": "brasa"}], pedido={"proibido": ["cenas de banco de imagem"]}) == [None]
    assert _refs(casa, [{"busca": "brasa"}], recado="não use imagem de fora") == [None]
    assert _refs(casa, [{"busca": "brasa", "origem_ok": "material"}]) == [None]
    assert _refs(casa, [{"busca": "picanha na grelha"}]) == ["pr-picanha"]
    assert _refs(casa, [{"busca": "picanha na grelha", "produtos": ["Picanha Maturatta picanha"]}]) == [None]
    # nem de coadjuvante: a brasa que tem picanha em cima não entra no filme que vende picanha
    assert _refs(casa, [{"busca": "brasa", "produtos": ["Picanha"]}] * 3) .count("pr-picanha") == 0
    assert _refs(casa, [{"busca": "açougue com brasa"}, {"busca": "logo na brasa"}]) == [None, None]


def test_natal_so_quando_a_frase_fala_de_natal(pequena, casa):
    assert _refs(casa, [{"busca": "vela acesa"}] * 2) == ["pr-vela", None]
    assert "pr-vela-de-natal" in _refs(casa, [{"busca": "vela de natal na mesa", "palavra": "vela"}])


def test_formato_deitado_nao_recebe_foto_em_pe(pequena, casa):
    assert _refs(casa, [{"busca": "brasa"}, {"busca": "praia"}], pedido={"formato": "16:9"}) == [None, "pr-larga"]


# ================================================================ 4. da direção ao filme
def _filme(casa, net, item):
    s = _servico(casa, net)
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [item]
    achar = lambda fs: {}
    achar.fora = s
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar)
    assert prob == []
    return d, edl, s


ITEM = {"busca": "casal cozinhando", "sobre": "F01.2", "na_palavra": "automação", "dur": 1.5}


def test_do_pedido_ao_arquivo_conferido_com_licenca_e_uso_anotado(pequena, casa):
    net = Internet(("casal.jpg", FOTOS["casal"]))
    d, edl, s = _filme(casa, net, dict(ITEM))
    f = d["blocos"][1]["cobertura"][0]["apoio"]
    assert f["ref"] == "pr-casal" and net.pedidos == [] and validar.erros("direcao", d) == [] and validar.erros("edl", edl) == []
    lic = edl["fontes"][fonte.fonte_id(f)]["licenca"]
    assert lic["tipo"] == "cc0" and lic["fonte"] == "prateleira da casa (Fonte de teste)" and lic["pagina"].endswith("/casal/")
    assert BF.materializar_apoio(s, d, edl) == [] and net.pedidos == ["https://isorepublic.com/casal.jpg"]
    reg = casa[1].ler_json(f["chave"][:-4] + ".json")
    assert casa[1].existe(f["chave"]) and reg["declaracao_url"] == "https://isorepublic.com/license/" and reg["autor"] == "Ana"
    assert prateleira._ler_estado(casa[0])["usos"]["pr-casal"][0] == "p_t"


@pytest.mark.parametrize("corpo,volta", [(b"outra foto", False), (urllib.error.HTTPError("https://x", 404, "x", {}, None), False), (TimeoutError("x"), True)])
def test_arquivo_que_mudou_ou_nao_veio_nao_entra_e_descansa(pequena, casa, corpo, volta):
    net = Internet(("casal.jpg", corpo))
    d, edl, s = _filme(casa, net, dict(ITEM))
    avisos = BF.materializar_apoio(s, d, edl)
    assert len(avisos) == 1 and "não entrou" in avisos[0] and validar.erros("edl", edl) == [] and all(p.get("origem") != "apoio" for p in edl["planos"])
    assert not list((casa[0].dados / "cache/apoio/arquivos").glob("*"))
    ate = prateleira._ler_estado(casa[0])["fora"]["pr-casal"]
    assert _refs(casa, [{"busca": "casal"}]) == [None] and (ate - time.time() < 3600) is volta       # a rede caiu: volta logo


def test_o_site_caiu_e_a_irma_de_outro_site_entra_no_lugar(pequena, casa):
    d0 = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    b = FOTOS["brasa-2"]
    irma = {**_item("casal-2", ["casal"], foto=b), "url": "https://freestocks.org/casal-2.jpg", "cx": 0.3}
    mesmo = {**_item("casal-3", ["casal"], foto=b + b"0")}
    d0["itens"] = [ITENS[3], mesmo, irma]
    prateleira.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    net = Internet(("casal-2.jpg", b), ("isorepublic.com", TimeoutError("x")))
    d, edl, s = _filme(casa, net, dict(ITEM))
    antes = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    if d["blocos"][1]["cobertura"][0]["apoio"]["ref"] == "pr-casal-2":                          # o sorteio já caiu na que funciona: força a outra
        prateleira.usou(casa[0], "pr-casal-2", "p_outro")
        d, edl, s = _filme(casa, net, dict(ITEM))
        antes = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    t0, t1 = antes["t0"], antes["t1"]
    assert BF.materializar_apoio(s, d, edl) == [] and validar.erros("edl", edl) == [] and validar.erros("direcao", d) == []
    f = d["blocos"][1]["cobertura"][0]["apoio"]
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    assert f["ref"] == "pr-casal-2" and p["fonte"] == fonte.fonte_id(f) and (p["t0"], p["t1"]) == (t0, t1) and p["enquadre"][0][2] == 0.3
    assert [k for k, x in edl["fontes"].items() if x.get("origem") == "apoio"] == [p["fonte"]] and casa[1].existe(edl["fontes"][p["fonte"]]["chave"])
    assert sum("isorepublic.com" in u for u in net.pedidos) == 1                                 # não insiste no site que caiu


def test_o_recorte_segue_o_ponto_de_foco(pequena, casa):
    _, edl, _ = _filme(casa, Internet(), {**ITEM, "busca": "praia"})
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    assert [kf[2:] for kf in p["enquadre"]] == [[0.8, 0.4], [0.8, 0.4]]
    assert fonte.foco({"provedor": "pixabay", "ref": "1"}) == (0.5, 0.5) == fonte.foco({"provedor": "prateleira", "ref": "sumiu"})


def test_conserto_troca_o_take_pela_imagem_da_casa(pequena, casa, monkeypatch):
    edl, an = _reprovado([0.3, 0.35, 0.4, 0.3], 1080, 1920, reserva={"busca": "casal cozinhando"})
    notas, sem, _ = _consertar(monkeypatch, edl, an, _servico(casa, Internet(("casal.jpg", FOTOS["casal"]))))
    assert sem == [] and "prateleira, cc0" in notas[0]


def test_ficha_torta_fica_de_fora_e_arquivo_ausente_nao_derruba(pequena, casa, monkeypatch):
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    tortas = [{"url": "https://golpe.example/x.jpg"}, {"licenca": "cc-by"}, {"sha256": "abc"}, {"cx": 3}, {"conceitos": ["nao_existe"]}, {"pagina": "http://x"}]
    d["itens"] = [{**ITENS[0], "id": f"pr-t{i}", **t} for i, t in enumerate(tortas)] + [ITENS[1]]
    prateleira.ARQ.write_text(json.dumps(d), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    assert list(prateleira.catalogo()["itens"]) == ["pr-brasa-2"]
    monkeypatch.setattr(prateleira, "ARQ", casa[0].dados / "nao-existe.json")
    assert _refs(casa, [{"busca": "brasa"}]) == [None] and prateleira.nomes() == ""


def test_licenca_da_prateleira_e_so_dominio_publico():
    assert licencas.permitida({"provedor": "prateleira", "licenca": "cc0"}) and not licencas.permitida({"provedor": "prateleira", "licenca": "pexels"})


# ================================================================ 5. o que o diretor lê
def test_o_diretor_ve_os_nomes_do_que_existe_e_o_texto_pessimista_sai(casa):
    nomes = _servico(casa).da_prateleira()
    txt = D.acervo_para_prompt({}, apoio=True, hf=False, fora=True, prateleira=nomes)
    assert all(re.search(rf"\b{n}\b", nomes) for n in ("brasa", "churrasco", "batata", "sal grosso", "ceia de Natal", "casal"))
    assert nomes in txt and "é para usar" in txt and "quase nunca tem a cena" not in txt and "{" not in nomes and "{nomes}" not in txt and "{resto}" not in txt
    assert orcamento.estimar_tokens(txt) - orcamento.estimar_tokens(D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)) <= 350
    assert "35% a 50%" in D.texto_do_apoio(True, False, nomes) and "35%" not in txt
    assert "quase nunca tem a cena" in D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)     # desligada: o texto de antes, inteiro
