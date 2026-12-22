"""22/12 (filme do açougue, p_484280532a v5): o filme montou sem a piada. «PEGA MARIDO» saindo da boca, o auge, ficou de fora com «a fala
onde ele acontece não está no filme», e a fala estava lá, junta com a anterior; a janela prometida «sumiu do filme» porque a fala dela
foi cortada por outra etapa; e um quadro só de transição foi medido como texto fora da zona segura e segurou a entrega."""
import copy

import numpy as np
import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import conserto_local as CL
from motor.etapas import resolvedor as R

FALAS = [(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"), (6.0, "é o tempero o quê"),
         (9.0, "é o pega marido do prego"), (22.0, "então sigam a create")]


@pytest.fixture()
def base(dados):
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a = analise(falas=FALAS)
    cat, _ = catalogo.montar([a], {"texto": "reel"}, "p_t")
    d = copy.deepcopy(direcao())
    f = {"de": None, "ate": None, "corrigir": None, "imagem": "falante"}
    d["blocos"][1].update(falas=[{"id": "F01.2", **f}, {"id": "F01.3", **f}], cobertura=[], texto_tela=[],
                          efeitos=[{"tipo": "texto_objeto", "texto": "PEGA MARIDO", "sobre": "F01.3", "na_palavra": "pega marido", "dur": 1.4}])
    d["blocos"][2]["falas"] = [{"id": "F01.4", **f}]
    return [a], cat, Loja(), d


def _resolver(base, d, juntas=False, monkeypatch=None):
    ans, cat, loja, _ = base
    if juntas:                                               # o que `_juntar_falas` faz quando ouve as duas falas coladas
        def junta(self, resolvidas):
            resolvidas[("B2", 1)]["junta_anterior"] = True
        monkeypatch.setattr(R.Resolvedor, "_juntar_falas", junta)
    return R.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())


def _palavra(edl, w):
    return next(float(p[0]) for p in edl["legendas"]["palavras"] if w in str(p[2]).lower())


def test_a_piada_entra_na_palavra_mesmo_com_as_falas_juntas(base, monkeypatch):
    solta = _resolver(base, copy.deepcopy(base[3]))
    junta = _resolver(base, copy.deepcopy(base[3]), True, monkeypatch)
    assert not any(v["fala"] == "F01.3" for v in junta["voz"]) and any(v["fala"] == "F01.3" for v in solta["voz"])      # o caso é este
    for edl in (solta, junta):
        reg = edl["origem"]["efeitos_assinatura"][0]
        assert reg["entrou"], reg
        assert edl["efeitos"][0]["de"] == pytest.approx(_palavra(edl, "pega") - 0.1, abs=0.06)


def test_a_mesma_fala_no_gancho_e_no_corpo_cada_efeito_no_seu_lugar(base, monkeypatch):
    """Revisão de 22/12: com a fala do corpo junta à anterior, o efeito do corpo nascia em cima do gancho e era tirado como repetido."""
    d = copy.deepcopy(base[3])
    f = {"id": "F01.3", "de": None, "ate": None, "corrigir": None, "imagem": "falante"}
    d["blocos"][0].update(falas=[f], chips=[], efeitos=[{"tipo": "texto_objeto", "texto": "O QUE É", "sobre": "F01.3", "dur": 1.2}])
    edl = _resolver(base, d, True, monkeypatch)
    e1, e2 = edl["efeitos"]
    b2 = next(b for b in edl["blocos"] if b["id"] == "B2")
    pegas = [float(p[0]) for p in edl["legendas"]["palavras"] if "pega" in str(p[2]).lower()]
    assert len(pegas) == 2 and e1["de"] < b2["t0"] <= e2["de"] and e2["de"] == pytest.approx(pegas[1] - 0.1, abs=0.06)


def test_fala_com_endereco_errado_vai_para_a_palavra_do_bloco_e_sem_palavra_fica_de_fora(base):
    d = copy.deepcopy(base[3])
    d["blocos"][1]["efeitos"][0]["sobre"] = "F01.9"
    edl = _resolver(base, d)
    assert edl["efeitos"][0]["de"] == pytest.approx(_palavra(edl, "pega") - 0.1, abs=0.06)
    assert any("não está no filme" in a and "foi para lá" in a for a in edl["origem"]["avisos"])
    d["blocos"][1]["efeitos"][0]["na_palavra"] = "churrasqueira"
    reg = _resolver(base, d)["origem"]["efeitos_assinatura"][0]
    assert not reg["entrou"] and "não está no filme" in reg["motivo"]


def _filme():
    def v(i, bloco, t0, t1, texto):
        return {"id": i, "bloco": bloco, "fala": f"F{i}", "fonte": "A", "s0": 10.0 + t0, "s1": 10.0 + t1, "t0": t0, "t1": t1, "vel": 1.0, "texto": texto}
    blocos = [("B1", "gancho", 4, 0, 4), ("B2", "contexto", 3, 4, 10), ("B3", "prova", 5, 10, 18), ("B4", "contexto", 3, 18, 24), ("B5", "convite", 3, 24, 30)]
    voz = [v("V1", "B1", 0.5, 3.5, "olha aqui"), v("V2", "B2", 4.2, 6.4, "ele apresentou o contrafilé"), v("V3", "B2", 7.0, 9.5, "que é muito bom"),
           v("V4", "B3", 10.2, 12.5, "é o tempero o quê"), v("V5", "B3", 13.0, 16.0, "é o pega marido"), v("V6", "B4", 18.2, 21.0, "vem para cá"), v("V7", "B5", 24.5, 29.0, "te espero")]
    itens = [{"id": "janela", "descricao": "janela com o Prego", "efeito": "janela_tela", "bloco": "B2", "ref": "ef_B2_0", "entrou": True, "quando": [4.3, 6.2]},
             {"id": "piada", "descricao": "PEGA MARIDO sai da boca", "efeito": "texto_objeto", "bloco": "B3", "ref": "ef_B3_0", "entrou": True, "quando": [13.4, 15.4],
              "spec": {"tipo": "texto_objeto", "texto": "PEGA MARIDO", "sobre": "FV5", "na_palavra": "pega marido", "dur": 1.6}}]
    return {"duracao": 30.0, "formato": {"w": 1080, "h": 1920, "fps": 30}, "fontes": {"A": {}},
            "planos": [{"id": f"P{i}", "bloco": x["bloco"], "fonte": "A", "s0": x["s0"], "t0": x["t0"], "t1": x["t1"], "vel": 1.0} for i, x in enumerate(voz)],
            "motion": [], "blocos": [{"id": i, "funcao": f, "intensidade": n, "t0": a, "t1": b} for i, f, n, a, b in blocos], "voz": voz,
            "legendas": {"palavras": [[13.1, 13.3, "é", 0], [13.3, 13.45, "o", 0], [13.5, 13.8, "pega", 0], [13.8, 14.4, "marido", 0]]},
            "efeitos": [{"id": "ef_B2_0", "tipo": "janela_tela", "bloco": "B2", "de": 4.3, "ate": 6.2, "plano": "P1"},
                        {"id": "ef_B3_0", "tipo": "texto_objeto", "bloco": "B3", "de": 13.4, "ate": 15.4, "plano": "P4", "texto": "PEGA MARIDO"}],
            "sfx": [], "trilha": {}, "origem": {"itens_pedido": itens}, "qa": {}}


def test_a_fala_do_auge_nao_sai_sozinha_e_a_outra_sai_dizendo_o_que_levou():
    from motor.etapas.qa import pedido_atendido as PA
    edl = _filme()
    por = {v["id"]: v for v in edl["voz"]}
    assert CL.pode_tirar(edl, por["V5"]) == (False, "é onde acontece a ideia central do filme (PEGA MARIDO sai da boca)")
    assert CL.pode_tirar(edl, por["V4"]) == (True, "")
    # a janela é núcleo: na 1a versão a fala dela não sai (o diretor escolhe outro lugar); na volta final sai, com o aviso
    assert "janela com o Prego" in CL.pode_tirar(edl, por["V2"])[1]
    edl["origem"][CL.VOLTA_FINAL_ORIGEM] = True
    assert CL.pode_tirar(edl, por["V2"]) == (True, "") and not CL.pode_tirar(edl, por["V5"])[0]
    CL.tirar_trecho(edl, por["V2"])
    assert [e["id"] for e in edl["efeitos"]] == ["ef_B3_0"]
    linhas = {x["id"]: x for x in PA.conferir_itens_edl(edl)}
    assert linhas["janela"]["estado"] == "desistido" and linhas["piada"]["estado"] == "no_edl"       # não segura mais a entrega
    assert any("NÚCLEO DO CONCEITO FORA" in r and "janela" in r for r in edl["qa"]["riscos"])        # e não some calado


def test_ponta_aparada_com_a_fala_no_filme_nao_desobriga_do_efeito():
    from motor.etapas.qa import pedido_atendido as PA
    edl = _filme()
    edl["efeitos"][0].update(de=4.2, ate=4.7)
    edl["origem"]["itens_pedido"][0]["quando"] = [4.2, 4.7]
    CL._tirar_janela(edl, 4.1, 4.8)                          # só a ponta da fala V2: a fala segue no filme
    linhas = {x["id"]: x for x in PA.conferir_itens_edl(edl)}
    assert linhas["janela"]["estado"] == "nao_atendido" and "sumiu" in linhas["janela"]["motivo"]


def test_titulo_atras_que_sai_com_a_fala_tambem_diz():
    edl = _filme()
    edl["motion"] = [{"id": "ef_B4_0", "modelo": "gancho", "atras": True, "de": 18.4, "ate": 20.0, "props": {}}]
    edl["origem"]["itens_pedido"].append({"id": "t", "descricao": "título atrás", "efeito": "texto_atras", "bloco": "B4", "ref": "ef_B4_0", "entrou": True, "quando": [18.4, 20.0]})
    CL.tirar_trecho(edl, next(v for v in edl["voz"] if v["id"] == "V6"))
    assert "saiu do filme" in edl["origem"]["itens_pedido"][-1]["desistido"] and not edl["origem"]["itens_pedido"][0].get("desistido")


def test_o_conserto_poe_a_piada_de_volta_na_palavra():
    edl = _filme()
    edl["efeitos"] = edl["efeitos"][:1]
    it = edl["origem"]["itens_pedido"][1]
    it.update(entrou=False, ref=None, quando=None, motivo="a fala onde ele acontece não está no filme")
    edl["planos"][0]["t1"] = 9.0                             # há plano mais longo em outro lugar: a palavra manda
    notas, falta = CL.consertar_itens_pedido(edl, [{"id": "piada", "descricao": it["descricao"], "estado": "nao_atendido", "motivo": it["motivo"]}])
    assert not falta and any("posto de novo" in n for n in notas), (notas, falta)
    e = edl["efeitos"][-1]
    assert CL._na_palavra_do_item(edl, {**it, "bloco": "B4"}, 1.6) is None                    # dita só em outro bloco: não é a hora dele
    assert e["texto"] == "PEGA MARIDO" and e["plano"] == "P4" and e["de"] == pytest.approx(13.4, abs=0.02) and it["ref"] == e["id"]


def test_quadro_de_transicao_no_arredondamento_nao_e_texto(tmp_path):
    """A transição de 26,41 s é colada do quadro 792 (26,40 s) em diante: um quadro antes de `de`. Texto de verdade fora da zona segue
    reprovando, também no quadro vizinho da transição."""
    import types

    import cv2

    from motor.etapas.qa import zona_segura as ZS

    def conferir(motion, quadros):
        d = tmp_path / str(len(list(tmp_path.iterdir())))
        d.mkdir()
        for n in range(0, 60):
            img = np.zeros((1920, 1080, 4), np.uint8)
            if n in quadros:
                img[1000:1848, 200:800] = 255               # 368 px abaixo do limite
            cv2.imwrite(str(d / f"quadro_{n:05d}.png"), img)
        c = types.SimpleNamespace(overlay_dir=str(d), edl={"motion": motion, "legendas": {}, "duracao": 2.0}, W=1080, H=1920, FPS=30.0,
                                  quadro=lambda t: None, fontes=None, final=None)
        return ZS.checar(c)
    tr = {"id": "tr1", "modelo": "transicao", "de": 0.41, "ate": 0.9, "props": {"hf": "hf_x"}}
    assert conferir([tr], range(12, 27))["ok"]                 # 0,41 x 30 = 12,3 -> desenhada desde o 12
    assert not conferir([{"id": "r", "modelo": "rotulo", "de": 0.4, "ate": 1.5, "props": {}}], range(12, 27))["ok"]
    assert not conferir([tr], range(9, 27))["ok"]              # o quadro 9 não é da transição: é defeito de verdade
    from motor.etapas import qa
    assert qa.reguas_das_checagens()["zona_segura"] == ZS.REGUA       # quem reprovou com a medida de antes é conferido de novo


@pytest.fixture()
def colada(tmp_path, monkeypatch):
    """O filme do teste numa gravação sem pausa nenhuma: toda ponta fica colada, e as saídas locais e o diretor já tiveram a vez."""
    import json

    import soundfile as sf

    from motor.etapas import falante
    from test_onda4_dialogo import _AssinadorPorTom
    monkeypatch.setattr(falante, "Assinador", _AssinadorPorTom)
    t = np.arange(45 * 16000) / 16000
    x = 0.2 * sum(np.sin(2 * np.pi * 200 * k * t) / k for k in range(1, 8)) * (0.8 + 0.2 * np.sin(2 * np.pi * 4 * t))
    d = tmp_path / "A"
    d.mkdir()
    sf.write(str(d / "audio.wav"), x.astype(np.float32), 16000, subtype="PCM_16")
    e = _filme()
    e["fontes"] = {"A": {"audio": str(d / "audio.wav"), "chave": str(d / "x.mp4")}}
    segs = []
    for v in e["voz"]:
        p, passo = v["texto"].split(), (v["s1"] - v["s0"]) / len(v["texto"].split())
        segs.append({"s": v["s0"], "e": v["s1"], "texto": v["texto"], "falante": None, "conf": 0.9,
                     "palavras": [[round(v["s0"] + i * passo, 2), round(v["s0"] + (i + 1) * passo, 2), w, 0.9] for i, w in enumerate(p)]})
    (d / "analise.json").write_text(json.dumps({"transcricao": {"segmentos": segs}}))
    return e


def _colado(edl, vid, final=False, diretor=True):
    from motor import config
    from motor.etapas.montagem.comum import Fontes
    v = next(x for x in edl["voz"] if x["id"] == vid)
    pr = {"id": vid, "onde": "fim", "fonte": "A", "s": v["s1"], "motivo": "fim colado em outra fala"}
    edl = copy.deepcopy(edl)
    mem = edl["origem"].setdefault(CL.MEMORIA, {"alvos": {}, "tentou": {}, "repetidos": [], "esgotados": []})
    mem["tentou"].setdefault(CL.alvo_fala(pr), [*CL.SAIDAS_LOCAIS, *([CL.SAIDA_DIRETOR] if diretor else [])])
    if final:
        edl["origem"][CL.VOLTA_FINAL_ORIGEM] = True
    rel = {"checagens": [{"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x", "valor": {"problemas": [pr]}}]}
    return CL.consertar(edl, rel, fontes=Fontes(edl), cfg=config.carregar())


def test_janela_numa_fala_colada_o_diretor_tem_a_vez_e_depois_o_filme_fecha_sozinho(colada, dados):
    """Revisão de 22/12: a janela segurava a fala para sempre e o filme terminava perguntando ao dono."""
    novo, feitos, restantes = _colado(colada, "V2", diretor=False)
    assert any(v["id"] == "V2" for v in novo["voz"]) and "fala_cortada" in restantes                 # a vez do diretor
    novo, feitos, restantes = _colado(colada, "V2")
    assert not any(v["id"] == "V2" for v in novo["voz"]) and restantes == [], (feitos, restantes, CL.DIAGNOSTICO)
    assert any("NÚCLEO DO CONCEITO FORA" in r for r in novo["qa"]["riscos"])


def test_recusa_nao_gasta_a_saida_e_o_auge_nunca_sai(colada, dados):
    for final in (False, True):
        novo, _, restantes = _colado(colada, "V5", final)
        assert any(v["id"] == "V5" for v in novo["voz"]) and "fala_cortada" in restantes
        assert all(CL.SAIDA_TIRAR not in x for x in ((novo["origem"].get(CL.MEMORIA) or {}).get("tentou") or {}).values())
