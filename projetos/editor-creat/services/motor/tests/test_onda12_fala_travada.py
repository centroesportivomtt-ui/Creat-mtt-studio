"""17/12 (onda 12): fala travada nas voltas de imagem. Prova real do filme 1 (p_03f1398673): a v35 juntou «gestão» com a peça
seguinte; a v36 barrou só por imagem, legenda, cor e som de fundo; a direção nova paga (v37) voltou ao corte em «gestão». Regra do
dono: defeito conhecido se resolve no próprio filme e nunca uma volta desfaz o que já foi resolvido."""
from __future__ import annotations

import copy

import pytest
from b_sintetico import TRILHAS, analise, direcao
from motor.cerebro import orcamento
from motor.etapas import conserto_local as CL


def _barram(*ids, **valores):
    return {i: {"id": i, "ok": False, "bloqueia": True, **({"valor": valores[i]} if i in valores else {})} for i in ids}


# ---------------------------------------------------------------- quem trava
def test_so_imagem_legenda_cor_ou_som_de_fundo_trava_a_fala():
    assert CL.fala_travada(_barram("estab_borda", "legenda_contraste", "voz_natural", "cor_medida", "legenda_sobre_rosto"))
    assert CL.fala_travada(_barram("zona_segura", "true_peak", "tom_sala_sem_voz", "cobertura_sintonia", "legenda_palavras"))
    assert not CL.fala_travada(_barram("fala_cortada", "cor_medida"))           # fala junto: não trava
    assert not CL.fala_travada(_barram("frase_repetida"))
    assert not CL.fala_travada({})                                              # nada barra: nada a travar


def test_pedido_do_dono_so_trava_quando_nenhum_item_mexe_na_fala():
    efeito = {"itens": [{"item": "sem_logo", "estado": "nao_atendido"}], "conceito": [{"estado": "nao_atendido"}]}
    assert CL.fala_travada(_barram("pedido_atendido", pedido_atendido=efeito))
    rapida = {"itens": [{"item": "fala_mais_rapida", "estado": "nao_atendido"}]}
    assert not CL.fala_travada(_barram("pedido_atendido", pedido_atendido=rapida))
    feito = {"itens": [{"item": "gancho_novo", "estado": "atendido"}]}
    assert CL.fala_travada(_barram("pedido_atendido", pedido_atendido=feito))


def test_a_direcao_le_a_trava_do_relatorio_completo_da_versao():
    from motor.etapas.direcao import fala_travada_da_correcao

    class Arm:
        def __init__(self, qa):
            self.qa = qa

        def ler_json(self, chave):
            if self.qa is None:
                raise FileNotFoundError(chave)
            return self.qa
    so_img = {"checagens": [{"id": "cor_medida", "ok": False, "bloqueia": True}, {"id": "variedade", "ok": False, "bloqueia": False}]}
    com_fala = {"checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True}]}
    assert fala_travada_da_correcao(Arm(so_img), "p", {"versao_anterior": "v36", "corrigir_qa": com_fala})   # o qa.json manda
    assert not fala_travada_da_correcao(Arm(None), "p", {"versao_anterior": "v36", "corrigir_qa": com_fala})  # sem ele, o resumo


# ---------------------------------------------------------------- o conserto local não toca a voz e não cede
def test_conserto_com_fala_travada_marca_a_linhagem_e_nao_mexe_na_voz():
    edl = {"versao": "1", "projeto": "p", "duracao": 6.0, "formato": {"w": 1080, "h": 1920, "fps": 30},
           "voz": [{"id": "V1", "fonte": "A", "fala": "F1", "s0": 0.0, "s1": 6.0, "t0": 0.0, "t1": 6.0, "vel": 1.0}],
           "planos": [{"id": "P1", "fonte": "A", "s0": 0.0, "t0": 0.0, "t1": 6.0, "vel": 1.0, "cor": "loja"}],
           "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": [[0.1, 0.4, "oi", 0]]}}
    cor = {"id": "cor_medida", "ok": False, "bloqueia": True, "valor": [{"plano": "P1", "look": "neutro", "sat": [0.38, 0.36]}]}
    novo, feitos, restantes = CL.consertar(edl, {"checagens": [cor]})
    assert restantes == [] and feitos and novo["voz"] == edl["voz"]
    assert novo["origem"]["fala_travada"]["de"] == ["cor_medida"] and "fala_travada" in CL.DIAGNOSTICO


# ---------------------------------------------------------------- o diretor inevitável recebe a fala travada
def test_travar_falas_devolve_as_falas_e_a_velocidade_da_direcao_anterior():
    ant, nova = direcao(), direcao()
    nova["blocos"][0]["falas"][0]["ate"] = None
    nova["vel_fala"] = 1.2
    nova["blocos"][1]["cobertura"] = []                       # imagem nova: fica
    notas = CL.travar_falas(nova, ant)
    assert [b["falas"] for b in nova["blocos"]] == [b["falas"] for b in ant["blocos"]] and nova["vel_fala"] == 1.1
    assert nova["blocos"][1]["cobertura"] == [] and len(notas) == 2
    assert CL.travar_falas(nova, ant) == []                   # já iguais: nada a dizer
    menos = direcao()
    menos["blocos"] = menos["blocos"][:2]                     # número de blocos diferente: os da anterior inteiros
    CL.travar_falas(menos, ant)
    assert menos["blocos"] == ant["blocos"]


class _Cerebro:
    """O diretor que muda a fala (fim da 1a fala e velocidade) além da imagem."""

    def __init__(self, mudar: bool):
        self.mudar, self.pedidos = mudar, []

    def dirigir(self, *, pedido_txt, **_):
        self.pedidos.append(pedido_txt)
        d = direcao()
        if self.mudar:
            d["blocos"][0]["falas"][0]["ate"] = None
            d["vel_fala"] = 1.2
            d["gancho"] = {"texto_tela": ["OUTRO GANCHO"]}
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, **_):
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


def _dirigir(correcao, cer):
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = analise()
    cat, txt = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return dirigir_e_resolver(cerebro=cer, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido={"texto": "reel"},
                              analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS, correcao=correcao)


QA_IMG = {"checagens": [{"id": "cor_medida", "ok": False, "bloqueia": True, "detalhe": "cor ficou mais pálida"}]}


def test_diretor_com_fala_travada_resolve_as_mesmas_pecas_de_voz_e_so_muda_imagem_e_texto(dados):
    base = _dirigir(None, _Cerebro(False))
    corr = {"corrigir_qa": QA_IMG, "versao_anterior": "v36", "direcao_anterior": direcao()}
    livre = _dirigir(dict(corr), _Cerebro(True))
    cer = _Cerebro(True)
    trav = _dirigir({**corr, "fala_travada": True}, cer)
    voz = lambda r: [(v["fonte"], v["fala"], v["s0"], v["s1"], v["t0"], v["t1"], v["vel"]) for v in r["edl"]["voz"]]   # noqa: E731
    assert voz(livre) != voz(base)                                               # sem a trava, o diretor troca a fala (1,2x)
    assert voz(trav) == voz(base)                                                # com a trava, as mesmas peças de voz
    assert trav["direcao"]["gancho"]["texto_tela"] == ["OUTRO GANCHO"]          # imagem e texto da direção nova ficam
    assert trav["edl"]["origem"]["fala_travada"]["direcao"] is True
    assert "A FALA ESTÁ TRAVADA" in cer.pedidos[0]


def test_prompt_diz_ao_diretor_que_a_fala_esta_travada():
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao={"corrigir_qa": QA_IMG, "versao_anterior": "v36", "fala_travada": True})
    assert "A FALA ESTÁ TRAVADA" in txt
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao={"corrigir_qa": QA_IMG, "versao_anterior": "v36"})
    assert "A FALA ESTÁ TRAVADA" not in txt


# ---------------------------------------------------------------- pontas consertadas atravessam a direção
def _voz(*pecas):
    out, t = [], 0.0
    for i, (f, s0, s1) in enumerate(pecas):
        out.append({"id": f"B{i}.0.0", "bloco": f"B{i}", "fonte": f, "fala": f"F{i}", "s0": s0, "s1": s1, "t0": t, "t1": t + s1 - s0, "vel": 1.0})
        t += s1 - s0
    return out


def _edl(voz, **o):
    return {"versao": "1", "projeto": "p", "duracao": voz[-1]["t1"], "voz": voz, "planos": [], "motion": [],
            "blocos": [{"id": v["bloco"], "funcao": "prova", "intensidade": 3, "t0": v["t0"], "t1": v["t1"]} for v in voz],
            "legendas": {"palavras": []}, "origem": dict(o)}


def test_conserto_registra_a_ponta_pelo_trecho_da_fonte():
    edl = _edl(_voz(("C03", 120.0, 126.58)))
    CL.registrar_ponta(edl, "C03", 120.0, 126.58, "s1", 127.27, "juntar_vizinha")
    CL.registrar_ponta(edl, "C03", 120.0, 126.58, "s1", 127.27, "juntar_vizinha")            # repetido: uma vez só
    assert edl["origem"]["pontas_consertadas"] == [{"fonte": "C03", "s0": 120.0, "s1": 126.58, "ponta": "s1", "s": 127.27,
                                                     "como": "juntar_vizinha"}]


def test_direcao_nova_que_volta_ao_corte_em_gestao_reaplica_a_juncao(monkeypatch):
    """v35 juntou «gestão» (C03, fim 126,58 s) com a peça seguinte (C03 127,27 s); a v37 do diretor voltou ao fim em 126,58 s."""
    ant = _edl(_voz(("C01", 10.0, 14.0), ("C03", 120.0, 127.27), ("C03", 127.27, 130.0)),
               pontas_consertadas=[{"fonte": "C03", "s0": 120.0, "s1": 126.58, "ponta": "s1", "s": 127.27, "como": "juntar_vizinha"}])
    novo = _edl(_voz(("C01", 10.0, 14.0), ("C03", 120.0, 126.58), ("C03", 127.27, 130.0)))
    from motor.etapas.montagem import cortes as C
    chamadas = []

    def ajustar(edl, fontes, cfg, forcar_marca=False, forcar=None):
        chamadas.append(copy.deepcopy(forcar))
        for v in edl["voz"]:
            for lado, sx in (forcar or {}).get(v["id"], {}).items():
                v[lado] = sx
        return {"estado": "ajustado"}
    monkeypatch.setattr(C, "ajustar_edl", ajustar)
    notas = CL.herdar_consertos_de_fala(novo, ant, fontes=object())
    assert chamadas == [{"B1.0.0": {"s1": 127.27}}]
    assert novo["voz"][1]["s1"] == 127.27 and any("não desfaz" in n for n in notas)
    assert novo["origem"]["pontas_consertadas"] == ant["origem"]["pontas_consertadas"]     # a lista segue na linhagem
    assert "pontas_firmes" not in novo["origem"]                                           # junção não é ponta firme


def test_ponta_firme_da_anterior_tambem_atravessa_e_continua_firme(monkeypatch):
    ant = _edl(_voz(("A", 0.0, 5.0), ("B", 50.0, 56.33), ("A", 9.0, 12.0)), pontas_firmes=[{"id": "B1.0.0", "ponta": "s1", "s": 56.33}])
    novo = _edl(_voz(("A", 0.0, 5.0), ("B", 50.0, 57.13), ("A", 9.0, 12.0)))
    from motor.etapas.montagem import cortes as C

    def ajustar(edl, fontes, cfg, forcar_marca=False, forcar=None):
        for v in edl["voz"]:
            v.update((forcar or {}).get(v["id"], {}))
        return {"estado": "ajustado"}
    monkeypatch.setattr(C, "ajustar_edl", ajustar)
    CL.herdar_consertos_de_fala(novo, ant, fontes=object())
    assert novo["voz"][1]["s1"] == 56.33 and novo["origem"]["pontas_firmes"] == [{"id": "B1.0.0", "ponta": "s1", "s": 56.33}]


def test_sem_as_fontes_a_lista_fica_na_linhagem_e_diz_por_que():
    ant = _edl(_voz(("C03", 120.0, 127.27)),
               pontas_consertadas=[{"fonte": "C03", "s0": 120.0, "s1": 126.58, "ponta": "s1", "s": 127.27, "como": "recuo_limpo"}])
    novo = _edl(_voz(("C03", 120.0, 126.58)))
    notas = CL.herdar_consertos_de_fala(novo, ant)
    assert novo["voz"][0]["s1"] == 126.58 and "portão" in notas[0] and novo["origem"]["pontas_consertadas"]


def test_trecho_tirado_no_conserto_continua_fora_na_direcao_nova():
    pecas = [("A", 0.0, 3.0), ("A", 10.0, 13.0), ("A", 20.0, 23.0), ("A", 30.0, 33.0), ("A", 40.0, 43.0)]
    ant = _edl(_voz(*pecas), trechos_tirados=[{"fonte": "A", "s0": 20.0, "s1": 23.0, "texto": "a pessoa"}])
    novo = _edl(_voz(*pecas))
    novo["duracao"] = 20.0
    notas = CL.herdar_consertos_de_fala(novo, ant)
    assert [v["s0"] for v in novo["voz"]] == [0.0, 10.0, 30.0, 40.0] and "continua fora" in notas[0]
    assert novo["origem"]["trechos_tirados"] == ant["origem"]["trechos_tirados"]


def test_sequencia_de_falas_ignora_a_ponta_e_ve_a_troca_de_fala():
    a = _edl(_voz(("A", 0.0, 3.0), ("B", 5.0, 9.0)))
    b = copy.deepcopy(a)
    b["voz"][1]["s1"] = 9.5
    assert CL.sequencia_de_falas(a) == CL.sequencia_de_falas(b) and CL.assinatura_voz(a) != CL.assinatura_voz(b)
    b["voz"][1]["fala"] = "F9"
    assert CL.sequencia_de_falas(a) != CL.sequencia_de_falas(b)


@pytest.mark.parametrize("cid", sorted(CL.CONSERTOS_IMAGEM))
def test_toda_falha_de_imagem_da_prova_trava_a_fala_e_tem_conserto_local(cid):
    assert cid in CL.CHECAGENS_SEM_FALA and cid in CL.IDS_CONSERTAVEIS


def test_revisao_ponta_acusada_pela_fala_cortada_nao_e_reaplicada_e_sai_da_linhagem(monkeypatch):
    """Revisão da onda 12: a ponta consertada que a conferência acusou (fala_cortada no mesmo ponto) não estava resolvida; a
    direção nova que escolheu outro corte ali não é desfeita."""
    ant = _edl(_voz(("C01", 10.0, 14.0), ("C03", 120.0, 127.27), ("C03", 127.27, 130.0)),
               pontas_consertadas=[{"fonte": "C03", "s0": 120.0, "s1": 126.58, "ponta": "s1", "s": 127.27, "como": "juntar_vizinha"}])
    novo = _edl(_voz(("C01", 10.0, 14.0), ("C03", 120.0, 126.9), ("C03", 127.27, 130.0)))
    from motor.etapas.montagem import cortes as C
    monkeypatch.setattr(C, "ajustar_edl", lambda *a, **k: pytest.fail("não devia reaplicar"))
    qa = {"checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True,
                         "valor": {"problemas": [{"id": "B1.0.0", "onde": "fim", "fonte": "C03", "s": 127.27}]}}]}
    notas = CL.herdar_consertos_de_fala(novo, ant, fontes=object(), evitar=CL.pontas_acusadas(qa))
    assert novo["voz"][1]["s1"] == 126.9 and any("acusada" in n for n in notas)
    assert "pontas_consertadas" not in novo["origem"]


def test_revisao_fala_travada_sem_vel_na_anterior_volta_ao_padrao():
    d_ant = {"blocos": [{"id": "B1", "falas": [{"id": "F01.1", "de": "a", "ate": "b"}]}]}
    d = {"blocos": [{"id": "B1", "falas": [{"id": "F01.1", "de": "a", "ate": "b"}]}], "vel_fala": 1.15}
    notas = CL.travar_falas(d, d_ant)
    assert "vel_fala" not in d and any("velocidade" in n for n in notas)
