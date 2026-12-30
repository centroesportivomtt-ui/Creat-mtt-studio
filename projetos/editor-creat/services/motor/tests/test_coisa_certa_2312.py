"""23/12 (noite): a imagem certa para a coisa dita, no filme certo; e o acabamento do anúncio (câmera, transição, fecho, pausa da piada).
Tudo com fala, marca e imagem inventadas; nenhum teste faz rede."""
from __future__ import annotations

import copy
import time
import types
import urllib.error

import numpy as np
import pytest
from test_apoio_completo_2312 import VAGO, _dirige, acervo  # noqa: F401
from test_prateleira import _servico, casa, pequena  # noqa: F401 - as mesmas salas de prova
from test_ritmo_som_2312 import _edl, _r

from motor.apoio_externo import completar as AC
from motor.apoio_externo import fonte, prateleira, rede
from motor.apoio_externo.servico import ErroApoio
from motor.etapas import broll_frase as BF
from motor.etapas import direcao as DIR
from motor.etapas import linguagens as LING
from motor.etapas import resolvedor as RES
from motor.etapas.montagem import comum, efeitos, mix
from motor.etapas.qa import logo_animada, retencao


def _coisas(fala, pedido=None):
    ws = fala.split()
    return [c for *_, c in prateleira.coisas_ditas(ws, prateleira.filme_de_comida(ws, pedido))]


# ================================================================ 1. cozinha só no filme de comida
@pytest.mark.parametrize("fala,pedido", [
    ("aqui a gente corta e faz a barba", None), ("o barbeiro corta do jeito que você pede e assa no secador", {"texto": "reel da barbearia do bairro"}),
    ("o cliente cortou a conta de luz pela metade com energia solar", None), ("chegou calça vinho blusa café e saia na cor chocolate", None),
    ("temos vestido uva e blusa limão", {"texto": "vídeo da loja de roupa"}), ("corta o cabelo e toma uma cerveja gelada", {"texto": "barbearia"}),
])
def test_filme_que_nao_e_de_comida_nao_ganha_imagem_de_cozinha(fala, pedido):
    comida = [c for c in _coisas(fala, pedido) if prateleira._de_comer(c)]
    assert comida == []


def test_no_filme_de_comida_a_acao_vale_e_ja_vem_temperado_nao_e_alguem_temperando():
    assert _coisas("bota pra assar esse peru já vem temperado e depois corta com batata") == ["forno", "peru", "cortar", "batata"]
    assert _coisas("corta bem fininho", {"texto": "vídeo do açougue"}) == ["cortar"]


@pytest.mark.parametrize("tipo", ["depoimento", "evento", "empresa", "bastidor"])
def test_so_o_anuncio_e_completado_mesmo_com_uma_imagem_de_fora(tipo):
    fora = types.SimpleNamespace(proibido=lambda: None)
    d = {"linguagem": "bastidor_vivo", "blocos": [{"cobertura": [{"apoio": {"id": "x"}}]}]}
    assert AC.serve_para({**d, "tipo_video": "anuncio"}, fora) and not AC.serve_para({**d, "tipo_video": tipo}, fora)


@pytest.mark.parametrize("tipo,modelo,linguagem,vende", [
    ("bastidor", "anuncio-produto", "bastidor_vivo", True), ("empresa", "anuncio-produto", "cinema_documental", True),
    ("anuncio", "anuncio-produto", "institucional_premium", True), ("anuncio", "empresa-institucional", "cinema_documental", False),
    ("anuncio", "anuncio-produto", "comunicado_claro", False), ("depoimento", "anuncio-produto", "bastidor_vivo", False),
    ("evento", "anuncio-produto", "bastidor_vivo", False), ("bastidor", "evento-reel", "bastidor_vivo", False),
])
def test_o_anuncio_de_produto_vale_pelo_modelo_mesmo_que_o_diretor_o_chame_de_outra_coisa(tipo, modelo, linguagem, vende):
    fora = types.SimpleNamespace(proibido=lambda: None)
    assert AC.serve_para({"tipo_video": tipo, "modelo": modelo, "linguagem": linguagem, "blocos": []}, fora) is vende


# ================================================================ 2. a imagem é do produto de que se fala, e uma para cada coisa
def test_o_tempero_dito_do_peru_nao_mostra_bife():
    boi, pizza = {"conceitos": ["carne_crua", "temperos"]}, {"conceitos": ["forno", "pizza"]}
    assert prateleira._outro_prato(boi, "temperos", ["peru"]) and not prateleira._outro_prato(boi, "temperos", ["corte_boi"])
    assert prateleira._outro_prato(pizza, "forno", ["peru"]) and not prateleira._outro_prato(pizza, "forno", [])
    assert not prateleira._outro_prato({"conceitos": ["alho", "temperos"]}, "temperos", ["peru"])
    assert not prateleira._outro_prato({"conceitos": ["ceia", "frango"]}, "ceia", ["corte_boi"])
    assert prateleira.comida_da_vez("temos picanha e também peru é só pôr tempero".split()) == ["peru"]
    q = {"busca": "tempero", "busca_en": "spice", "palavra": "tempero", "assunto": ["peru", "corte_boi", "temperos"]}
    carne = lambda **k: [m["id"] for m in prateleira.candidatos({**q, **k}, projeto="p") if {"carne_crua", "costela", "bife"} & set(m["conceitos"])]      # noqa: E731
    assert carne(da_vez=["peru"]) == [] and carne(da_vez=["corte_boi"]) != []


def test_a_segunda_coisa_da_lista_ganha_a_imagem_dela(acervo, casa):  # noqa: F811
    falas = [f"{VAGO} {VAGO}", f"{VAGO} olha a brasa {VAGO} {VAGO} {VAGO}", f"{VAGO} {VAGO} põe salzinho grosso ou chimichurri {VAGO}", f"{VAGO} até mais"]
    d, edl, _ = _dirige(casa, falas)
    ref = {fonte.fonte_id(c["apoio"]): c["apoio"]["ref"] for b in d["blocos"] for c in b["cobertura"]}
    onde = {ref[p["fonte"]]: (p["t0"], p["t1"]) for p in edl["planos"] if p.get("origem") == "apoio"}
    t = next(w[0] for w in edl["legendas"]["palavras"] if w[2].startswith("chimi"))
    assert onde["pr-ervas"][0] <= t < onde["pr-ervas"][1]                                                  # as ervas em «chimichurri»
    assert onde["pr-sal"][1] <= t + 0.01                                                                    # e o sal nunca por cima dela


def test_a_ficha_diz_onde_o_video_mostra_o_que_promete(monkeypatch):
    fichas = {"pr-a": {"ini": 7.4, "zoom": 1.4, "cx": 0.5, "cy": 0.5}, "pr-b": {"zoom": 9, "cx": 0.5, "cy": 0.5}, "pr-c": {"cx": 0.5, "cy": 0.5}}
    monkeypatch.setattr(prateleira, "item", fichas.get)
    assert prateleira.comeco("pr-a") == 7.4 and prateleira.comeco("pr-c") is None
    assert prateleira.aperto("pr-b") == prateleira.ZOOM_MAX and prateleira.aperto("pr-c") == 1.0
    p: dict = {}
    fonte.vestir(p, 0, {"provedor": prateleira.PROVEDOR, "ref": "pr-a", "tipo": "video"})
    assert p["enquadre"][0][1] == 1.4 and p["enquadre"][1][1] == round(1.4 * 1.08, 4)
    fonte.vestir(p, 0, {"provedor": prateleira.PROVEDOR, "ref": "pr-c", "tipo": "video"})
    assert [k[1] for k in p["enquadre"]] == [1.0, 1.08]                                                     # ficha sem marca: a câmera de sempre


# ================================================================ 3. o arquivo que não vem
def test_site_que_recusa_descansa_ele_e_nao_a_ficha():
    def recusa(rq, timeout=0):
        raise urllib.error.HTTPError(rq.full_url, 403, "não", {}, None)
    r = rede.Rede(recusa)
    host = "videos.pexels.com"
    try:
        with pytest.raises(rede.Recuo):
            r.json(f"https://{host}/x")
        assert r.descansando(host)
    finally:
        r._descanso.pop(host, None)


def test_o_prazo_de_baixar_e_do_filme_inteiro(casa, monkeypatch):  # noqa: F811
    s = _servico(casa)
    s.abrir_prazo()
    assert 200 < s.prazo - time.monotonic() <= 240
    s.prazo = time.monotonic() - 1
    monkeypatch.setattr(s.rede, "baixar", lambda *a, **k: pytest.fail("não devia pedir"), raising=False)
    with pytest.raises(ErroApoio, match="o tempo de baixar"):
        s._baixar({"variante": {"url": "https://videos.pexels.com/a.mp4"}}, casa.dados / "x" if hasattr(casa, "dados") else None, None)


def test_os_arquivos_vem_dois_por_vez_e_o_que_falha_nao_segura_os_outros():
    vivos, pico = [], []

    def traz(f):
        vivos.append(f["id"])
        pico.append(len(vivos))
        time.sleep(0.03)
        vivos.remove(f["id"])
        if f["id"].startswith("2"):
            raise RuntimeError("site fora")
        return f
    fora = types.SimpleNamespace(materializar=traz)
    fichas = [{"id": f"{i}" * 10, "ref": "r", "provedor": "x", "tipo": "video"} for i in range(1, 6)]
    d = {"blocos": [{"id": "B1", "cobertura": [{"m": f"M90{i}.1", "apoio": f} for i, f in enumerate(fichas)]}]}
    edl = {"fontes": {fonte.fonte_id(f): {"origem": "apoio"} for f in fichas}, "origem": {}, "voz": [{"id": "B1.0.0", "bloco": "B1", "fala": "F01.1", "fonte": "C01", "t0": 0.0, "t1": 10.0, "s0": 0.0, "s1": 10.0}],
           "planos": [{"id": f"P{i}", "bloco": "B1", "fonte": fonte.fonte_id(f), "origem": "apoio", "t0": 2.0 * i, "t1": 2.0 * i + 2, "s0": 0.0, "vel": 1.0} for i, f in enumerate(fichas)]}
    BF.materializar_apoio(fora, d, edl)
    assert max(pico) == 2 and len(d["blocos"][0]["cobertura"]) == 4 and all(c["apoio"]["id"][0] != "2" for c in d["blocos"][0]["cobertura"])


# ================================================================ 4. o texto pedido fica; a régua nova reencaixa
@pytest.mark.parametrize("tipo", ["evento", "anuncio"])
def test_texto_de_tela_que_ninguem_fala_nunca_some(acervo, casa, tipo):  # noqa: F811
    falas = [f"{VAGO} {VAGO}", f"{VAGO} {VAGO}", f"{VAGO} até mais"]
    d, _, _ = _dirige(casa, falas, tipo_video=tipo)
    d = copy.deepcopy(d)
    textos = ["INSCRIÇÕES ATÉ 30 DE JANEIRO", "AUDITÓRIO CENTRAL"]
    for b, tx in zip(d["blocos"], textos):
        b["texto_tela"] = [{"texto": tx, "na_palavra": "todo santo dia"}]
    _, edl, _ = _dirige(casa, falas, d=d, tipo_video=tipo)
    na_tela = " ".join(str(v) for m in edl["motion"] for v in (m["props"].get("texto"), m["props"].get("titulo")) if v).replace("|", " ")
    assert all(t in na_tela for t in textos), na_tela
    assert not any("saiu: era etiqueta" in a for a in edl["origem"]["avisos"])


def test_filme_da_regua_anterior_pode_ser_encaixado_de_novo():
    d = {"blocos": [{"id": "B1"}]}
    antes = {"origem": {"encaixe": "2026-12-23-capa-piada-nome-certo", "cena_hoje": True}}
    assert DIR.vale_reencaixar(antes, d, None, pedido_da_equipe=True)
    assert not DIR.vale_reencaixar({"origem": {"encaixe": RES.ENCAIXE}}, d, None, pedido_da_equipe=True)


# ================================================================ 5. o que é só do anúncio, e o que é só desta entrega
def test_evento_na_mesma_linguagem_fica_com_a_musica_e_a_camera_de_antes(acervo, casa):  # noqa: F811
    falas = [f"{VAGO} {VAGO}", f"{VAGO} {VAGO}", f"{VAGO} até mais"]
    _, evento, _ = _dirige(casa, falas, tipo_video="evento")
    _, anuncio, _ = _dirige(casa, falas)
    assert evento["trilha"]["ganho_db"] == -14 and evento["trilha"]["ducking"]["db"] == 10 and "camera" not in evento["origem"]
    assert anuncio["trilha"]["ganho_db"] == -11 and "camera" in anuncio["origem"]


def test_a_montagem_nova_tem_marca_propria():
    assert comum.montagem_de_hoje({"origem": {"montagem_hoje": True}})
    assert not comum.montagem_de_hoje({"origem": {"cena_hoje": True}}) and not comum.montagem_de_hoje(None)


# ================================================================ 6. câmera, transição, piada e fecho
def test_recorte_da_pessoa_so_entre_duas_pessoas():
    r = _r()
    r.fala = {k: ({}, v) for k, v in {"a": {"voz": "A"}, "a2": {"voz": "A"}, "b": {"voz": "B"}, "x": {"falante": "C01-0"}, "y": {"falante": "C02-0"}}.items()}
    b = lambda *f: {"falas": [{"id": i} for i in f]}      # noqa: E731
    assert r._troca_de_pessoa(b("b", "a"), b("b"))
    assert not any(r._troca_de_pessoa(x, y) for x, y in ((b("a"), b("a2")), (b("x"), b("y")), (b("a"), None), (b(), b("a"))))


def test_a_mesma_pessoa_pela_voz_ou_pela_gravacao():
    r, c1, c2 = _r(), {"id": "C01"}, {"id": "C02"}
    r.fala = {"a": (c1, {"voz": "A"}), "a2": (c2, {"voz": "A"}), "b": (c1, {"voz": "B"}), "x": (c1, {}), "y": (c1, {}), "z": (c2, {})}
    b = lambda *f: {"falas": [{"id": i} for i in f]}      # noqa: E731
    assert all(r._mesma_pessoa(x, y) for x, y in ((b("a"), b("a2")), (b("x"), b("y")), (b("a"), b("x")), (b("b", "a"), b("a2", "b")), (b("a"), None)))
    assert not any(r._mesma_pessoa(x, y) for x, y in ((b("a"), b("b")), (b("x"), b("z")), (b(), None), (b(), b("a")), (b("a"), b())))


@pytest.mark.parametrize("ling,saida", [("comunicado_claro", "luma"), ("bastidor_vivo", "mascara"), ("institucional_premium", "CrossWarp")])
def test_transicao_que_rasga_o_rosto_nao_entra_com_a_mesma_pessoa_dos_dois_lados(acervo, casa, ling, saida):  # noqa: F811
    """30/12 (prova real): a `luma` entre dois planos do mesmo apresentador deixou a testa flutuando ao lado do rosto."""
    falas = [f"{VAGO} {VAGO}", f"{VAGO} {VAGO}", f"{VAGO} até mais"]
    d, _, _ = _dirige(casa, falas, tipo_video="evento", linguagem=ling)
    for b in d["blocos"]:
        b["saida"] = saida
    _, e, _ = _dirige(casa, falas, d=d)
    usadas = {f.get("nome") or f["tipo"] for f in e["fx"]}
    assert e["origem"]["linguagem"]["id"] == ling and saida not in usadas
    assert usadas <= set(LING.LIMPAS_NO_ROSTO) | {"bloom", "fundo_fecho"}, usadas
    assert any(f"«{saida}» rasgaria o rosto" in a for a in e["origem"]["avisos"])


def test_a_camera_chega_em_quem_esta_longe_com_a_peca_na_mao():
    r, e = _r(rosto=(0.24, 0.44, 0.14, 0.10), tipo="produto"), _edl([0.0, 2.0])
    r._camera_viva(e)
    kf = e["planos"][0]["enquadre"]
    assert 1.4 <= kf[0][1] < kf[1][1] <= 1.7 and kf[0][2] == 0.5 and abs(kf[0][3] - 0.54) < 0.02
    r, e = _r(tipo="produto"), _edl([0.0, 2.0])                                                             # de perto: a peça continua inteira
    r._camera_viva(e)
    assert e["planos"][0]["enquadre"][0][1] == 1.0


def test_a_camera_nao_fecha_em_quem_esta_saindo_do_quadro():
    r, e = _r(rosto=(0.02, 0.2, 0.12, 0.15)), _edl([0.0, 3.0], [(1.5, "costela", 1)])
    r._camera_viva(e)
    assert max(k[1] for k in e["planos"][0]["enquadre"]) < 1.2 and e["origem"]["camera"]["fechou_na_palavra"] == []


def test_pedaco_curto_depois_de_um_pulo_muda_o_quadro():
    e = _edl([0.0, 2.0, 2.5])
    e["planos"][1]["s0"] = 2.6                                                                              # 0,6 s da gravação saíram entre os dois
    r = _r()
    r._camera_viva(e)
    a, b = e["planos"][0]["enquadre"][-1][1], e["planos"][1]["enquadre"][0][1]
    assert max(a, b) / min(a, b) >= 1.14


def test_na_pausa_da_piada_o_som_da_sala_segura():
    N = mix.SR * 4
    amb = np.random.default_rng(1).standard_normal((N, 2)).astype(np.float32) * 10 ** (-50 / 20)
    db = lambda x: mix._rms_mono_db(x)      # noqa: E731
    y = mix.sala_na_pausa(amb, {"trilha": {"cala": [[1.0, 3.0]]}}, N)
    assert db(y[int(1.5 * mix.SR):int(2.5 * mix.SR)]) > db(amb) + 6 and np.array_equal(y[:int(0.8 * mix.SR)], amb[:int(0.8 * mix.SR)])
    assert mix.sala_na_pausa(amb, {"trilha": {}}, N) is amb


def test_figura_da_piada_nao_nasce_embaixo_do_queixo():
    comp = {"zona": (76, 285, 944, 1480), "caixa": (150, 1100, 930, 1400), "itens": [{"x": 540, "y": 1250, "w": 780, "h": 300}]}
    rosto = (420, 420, 660, 760)
    fig = efeitos.espalhar_figuras(comp, "coracao", ((255, 200, 0), None), None, 1080, 1920, [rosto], 7, True)
    assert len(fig) >= 4 and not any(336 < f["x"] < 744 and f["y"] < 964 for f in fig)


def test_fecho_do_anuncio_dura_o_tempo_de_ler_e_os_outros_ficam_em_2_s():
    fe = lambda dur, **p: {"duracao": 10.0 + dur, "motion": [{"id": "fecho", "modelo": "fecho", "de": 10.0, "ate": 10.0 + dur, "props": p}]}      # noqa: E731
    assert not retencao.medir_fecho(fe(LING.FECHO_VENDE_S, vende=True))["longo"] and retencao.medir_fecho(fe(LING.FECHO_VENDE_S))["longo"]
    x0, y0, x1, y1 = logo_animada._caixa({"modelo": "fecho", "props": {"larguraLogo": 620, "alturaLogo": 800, "yLogo": 0.36}}, 1080, 1920)
    assert abs((y0 + y1) / 2 - 0.36 * 1920) < 3 and x1 - x0 > 620


def test_o_fecho_grande_do_anuncio_sobrevive_a_marca_aplicada_duas_vezes():
    from motor import marca
    m = {"id": "fecho", "modelo": "fecho", "de": 10.0, "ate": 13.2, "props": {"cta": ["PASSE", "*NA FEIRA*"], "apoio": "Da horta à mesa"}}
    perfil = {"nome": "Feira Boa", "largura_logo": 440}
    marca.fecho_de_cliente(m, perfil, "marcas/feira-boa/logo.svg")
    assert m["props"]["larguraLogo"] == 440 and "vende" not in m["props"]
    m["props"].update(vende=True, larguraLogo=620, alturaLogo=800, yLogo=0.36, y=0.65, icone=False)
    antes = dict(m["props"])
    marca.fecho_de_cliente(m, perfil, "marcas/feira-boa/logo.svg")
    assert m["props"] == antes


def test_a_ideia_que_o_editor_trocou_de_proposito_e_contada_e_nao_segura_o_filme():
    """O editor deixava de fora a janelinha que tapava a peça de perto e a conferência barrava o filme por falta dela; e, contada como
    perda, ela impedia o reencaixe grátis de um filme que a tinha."""
    from motor import itens_pedido
    from motor.etapas import conserto_local as CL
    from motor.etapas.qa import pedido_atendido as PA
    reg = {"bloco": "B1", "tipo": "janela_tela", "entrou": False, "spec": {"momento": "M01.1"}, "motivo": "o produto de perto fica com a tela inteira"}

    def filme(**k):
        edl = {"efeitos": [], "motion": [], "duracao": 9.0, "origem": {"itens_pedido": itens_pedido.itens_do_pedido({}, [{**reg, **k}])}}
        return edl, PA.checar(types.SimpleNamespace(edl=edl, contexto={"pedidos": []}, montagem=None, final=None, cfg=None))
    edl, r = filme(de_proposito=True)
    assert not r.get("bloqueia") and "fora por escolha do editor" in r["detalhe"] and "tela inteira" in r["detalhe"]
    assert DIR.itens_perdidos(edl) == [] and CL.marcar_nucleo(edl) == []
    edl, r = filme()                                                                                        # a que falhou segue barrando
    assert r["bloqueia"] and DIR.itens_perdidos(edl) == ["efeito_b1_janela_tela"]


def test_a_boca_so_conta_enquanto_o_rosto_esta_na_tela():
    """O take abre em quem segura o produto e desce para o produto: a fala dele, dita depois, com o rosto já fora, reprovava o plano."""
    from motor.etapas.qa import cobertura_sintonia as CS
    v = {"id": "V"}
    assert CS.com_rosto_na_tela([(v, 10.0, 13.0)], [10.1, 10.5, 10.9]) == [(v, 10.0, pytest.approx(11.3))]
    assert CS.com_rosto_na_tela([(v, 11.5, 13.0)], [10.1, 10.5, 10.9]) == []
    assert len(CS.com_rosto_na_tela([(v, 10.0, 13.0)], [10.1, 12.6])) == 2                                  # voltou ao quadro: volta a contar
