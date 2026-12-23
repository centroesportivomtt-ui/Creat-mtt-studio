"""Elementos na tela x conferência e conserto (22/12/2026, achados da revisão independente).

O que reprovou a frente: a zona segura barrava todo filme com máscara de coração (o campo escuro não é texto) e quase todo filme com
foto ou adesivo (entram e saem pela borda, de propósito); o conserto tirava a camada e deixava o som; o número sem fonte apagava a
foto por causa da legendinha; o olho pago gastava vaga de texto com figura; e `o_que` aceitava qualquer arquivo do servidor."""
import copy
import json
import os
import pathlib
import types

import numpy as np
import pytest
from test_elementos_tela import GARRAFA, KIT, _chromium, _node, dire, elems, emoji, filme

from motor.etapas import conserto_local as CL
from motor.etapas import elementos as E
from motor.etapas import numero_sem_fonte as N
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.montagem.comum import Fontes
from motor.etapas.qa import olho_ia as OLHO
from motor.etapas.qa import zona_segura as ZS

QUADROS = pathlib.Path(__file__).parent / "fixtures" / "elementos_zona"
FOTO = "assets/amostras/produto_garrafa.png"
ROSTO = (0.4, 0.2, 0.62, 0.36)


# ================================================================ 1) zona segura
def _um_de_cada():
    """O filme que o resolvedor monta com os 10 modelos, com quem fala em quadro e legenda na tela inteira."""
    def it(t, tipo, **k):
        return {"tipo": tipo, "na_palavra": f"alvo{t:02d}", "dur": 1.8, **k}
    edl = filme(80.0)
    av = E.elementos_no_edl(dire(
        it(4, "emoji", o_que="carne", lado="esquerda"), it(8, "adesivo", o_que=FOTO, lado="direita"),
        it(12, "foto_flutuante", o_que=FOTO, lado="direita", texto="o da casa"), it(16, "icone_linha", o_que="fogo"),
        it(20, "coracao", lado="esquerda"), it(24, "seta", ponto=[0.3, 0.6], texto="olha essa"),
        it(28, "destaque", o_que="circulo", ponto=[0.35, 0.52]), it(32, "mascara_coracao"),
        it(36, "texto_balcao", texto="tudo fresco", ponto=[0.45, 0.6]),
        it(40, "lista_mao", itens=[{"texto": "Alvo40", "na_palavra": "alvo40"}, {"texto": "Alvo41", "na_palavra": "alvo41"}]),
        it(46, "foto_flutuante", o_que=FOTO, lado="esquerda", moldura="papel")), edl, rostos=lambda t: [ROSTO], emoji_ok=True)
    assert av == [] and {m["modelo"] for m in elems(edl)} == set(E.TIPOS)
    return edl


def _amostra(edl):
    """Os quadros que a conferência olha (um a cada três) nas pontas e no meio de cada elemento."""
    out = []
    for m in elems(edl):
        ns = [n for n in range(0, int(edl["duracao"] * 30), 3) if m["de"] <= n / 30 < m["ate"]]
        out += ns if m["modelo"] == "mascara_coracao" else ns[1:4] + ns[len(ns) // 2:len(ns) // 2 + 1] + ns[-2:]
    return sorted(set(out))


def _render(edl, ns, pasta):
    """Os quadros `ns` do overlay de verdade (Chromium do kit), com o nome que a conferência lê."""
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "cena.json"
    arq.write_text(json.dumps(OV.cena_do_edl(edl, None)), encoding="utf-8")
    _node(["ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(pasta / "q"), "--quadros", ",".join(f"{n / 30:.2f}" for n in ns)])
    ov = pasta / "ov"
    ov.mkdir()
    for n in ns:
        os.rename(pasta / "q" / f"q_{n / 30:06.2f}.png", ov / f"quadro_{n:05d}.png")
    return ov


def _conferir(edl, ov):
    c = types.SimpleNamespace(overlay_dir=str(ov), edl=edl, W=1080, H=1920, FPS=30, quadro=lambda t: None, salvar_quadro=lambda *a: "")
    return ZS.checar(c)


def _fora_cru(p):
    b = ZS.caixa_png(str(p))
    return 0 if b is None else max(44 - b[0], b[2] - 976, 269 - b[1], b[3] - 1496)


def test_os_dez_modelos_de_verdade_passam_na_zona_segura(tmp_path):
    _chromium()
    edl = _um_de_cada()
    ns = _amostra(edl)
    ov = _render(edl, ns, tmp_path)
    # a prova morde: sem o desconto, a máscara e a foto entrando reprovariam (o defeito que a revisão achou)
    cru = {m["modelo"]: max(_fora_cru(ov / f"quadro_{n:05d}.png") for n in ns if m["de"] <= n / 30 < m["ate"]) for m in elems(edl)}
    assert cru["mascara_coracao"] > 400 and cru["foto_flutuante"] > 30
    r = _conferir(edl, ov)
    assert r["ok"], r
    assert r["valor"]["quadros_medidos"] > 0.7 * len(ns)                       # quase tudo continua medido (legenda e elemento pousado)


def test_contraprova_elemento_pousado_e_legenda_fora_da_zona_reprovam(tmp_path):
    _chromium()
    # a foto parada em cima da faixa dos botões do aplicativo
    edl = _um_de_cada()
    foto = next(m for m in elems(edl) if m["modelo"] == "foto_flutuante")
    foto["props"]["x"] = 0.86
    meio = [n for n in range(0, 2400, 3) if foto["de"] + 0.8 <= n / 30 <= foto["de"] + 1.3]
    r = _conferir(edl, _render(edl, meio, tmp_path / "a"))
    assert not r["ok"] and r["valor"]["quadros_fora"] == len(meio)
    # a legenda baixa demais, debaixo da máscara e com a foto ainda entrando
    edl = _um_de_cada()
    edl["legendas"]["y"] = 0.84
    for k, modelo in enumerate(("mascara_coracao", "foto_flutuante")):
        m = next(m for m in elems(edl) if m["modelo"] == modelo)
        ns = [n for n in range(0, 2400, 3) if m["de"] + (0.6 if k == 0 else 0.3) <= n / 30 <= m["de"] + (0.9 if k == 0 else 0.6)]
        r = _conferir(edl, _render(edl, ns, tmp_path / modelo))
        assert not r["ok"] and r["valor"]["caixa"][3] > 1496, (modelo, r)
        novo = copy.deepcopy(edl)
        assert "sobem" in CL.consertar_zona_segura(novo, r["valor"])[0]       # quem se mexe é a legenda; a máscara e a foto ficam
        assert novo["motion"] == edl["motion"] and novo["sfx"] == edl["sfx"]


@pytest.mark.parametrize("nome", ["mascara", "foto_entrando", "foto_saindo", "foto_pousada_fora"])
def test_quadros_gravados_do_kit(nome, tmp_path):
    """Os mesmos casos sem Chromium: quadros que o kit desenhou, guardados com a cena deles (fixtures/elementos_zona)."""
    caso = json.loads((QUADROS / "casos.json").read_text(encoding="utf-8"))[nome]
    p = tmp_path / f"quadro_{caso['n']:05d}.png"
    p.write_bytes((QUADROS / f"{nome}.png").read_bytes())
    edl = {"duracao": 80.0, "motion": [caso["camada"]]}
    assert _fora_cru(p) > 16                                                   # como era: todos reprovavam
    assert _conferir(edl, tmp_path)["ok"] is (nome != "foto_pousada_fora")     # parado fora do lugar continua reprovando


def test_a_janela_da_conferencia_e_a_do_kit():
    """Um lugar só: os modelos leem kit/janelas_elementos.js, e o motor lê o mesmo arquivo."""
    _chromium()
    do_kit = json.loads(_node(["--input-type=module", "-e",
                               "import('./kit/janelas_elementos.js').then((m) => console.log(JSON.stringify(m.JANELAS)))"]))
    assert do_kit == TC.janelas_elementos() and set(do_kit) == set(E.TIPOS)
    for m in E.TIPOS:
        js = (KIT / "kit" / "modelos" / f"{m}.js").read_text(encoding="utf-8")
        assert f"JANELAS.{m};" in js and "JANELA.sai" in js
        if "ctx.exigir(" in js:
            assert "de: c.de + JANELA.entra, ate: c.ate - JANELA.sai" in js


def test_filme_sem_elementos_nao_tem_desconto():
    assert ZS._descontos([{"modelo": "chip", "de": 0.0, "ate": 9.0}, {"modelo": "rotulo", "de": 0.0, "ate": 9.0}], 0.1, 1080, 1920) == ()


# ================================================================ 2) o som sai com a camada
def _lista():
    edl = filme()
    E.elementos_no_edl(dire({"tipo": "lista_mao", "na_palavra": "alvo10", "itens": [
        {"texto": f"Alvo{k}", "na_palavra": f"alvo{k}"} for k in (10, 11, 12)]}), edl, rostos=lambda t: [])
    assert len(edl["sfx"]) == 3
    edl["sfx"].append({"t": 30.0, "som": "risco"})                             # de outra coisa: fica
    return edl, elems(edl)[0]


def test_conserto_da_zona_tira_o_elemento_com_os_sons_dele():
    edl, m = _lista()
    c = [int(v) for v in TC.caixa_elemento(m)]
    edl["legendas"]["palavras"] = []
    assert "sai do filme" in CL.consertar_zona_segura(edl, {"pior_t": m["de"] + 1, "caixa": [0, c[1], c[2], c[3]]})[0]
    assert elems(edl) == [] and edl["sfx"] == [{"t": 30.0, "som": "risco"}]


def test_mascara_nunca_sai_nem_sobe_a_legenda_no_conserto():
    edl = filme()
    E.elementos_no_edl(dire({"tipo": "mascara_coracao", "na_palavra": "alvo10"}), edl, rostos=lambda t: [ROSTO])
    antes = copy.deepcopy(edl)
    edl["legendas"]["palavras"] = antes["legendas"]["palavras"] = []
    assert CL.consertar_zona_segura(edl, {"pior_t": 11.0, "caixa": [0, 0, 1079, 1919]}) == [] and edl == antes


# ================================================================ 3) número sem fonte
def test_numero_sem_fonte_tira_o_recado_e_deixa_a_figura():
    edl = filme()
    E.elementos_no_edl(dire({"tipo": "foto_flutuante", "o_que": FOTO, "na_palavra": "alvo10", "moldura": "polaroid", "texto": "R$ 49,90"},
                            {"tipo": "texto_balcao", "na_palavra": "alvo20", "texto": "R$ 77"}), edl, rostos=lambda t: [])
    foto, balcao = elems(edl)
    assert foto["props"]["texto"] == "R$ 49,90"
    N.aplicar(edl)
    [m] = elems(edl)                                                           # o letreiro que era só o preço sai, com o som
    assert m["id"] == foto["id"] and "texto" not in m["props"] and m["props"]["imagem"] == FOTO
    assert [s["t"] for s in edl["sfx"]] == [foto["de"]]
    assert "a figura ficou" in " ".join(edl["origem"]["numero_sem_fonte"])


# ================================================================ 4) olho pago
def test_figura_sem_palavras_nao_toma_vaga_de_texto_no_olho():
    textos = [{"id": f"r{k}", "modelo": "rotulo", "de": 5.0 + 8 * k, "ate": 7.0 + 8 * k, "props": {"texto": f"rótulo {k}"}} for k in range(4)]
    edl = filme(motion=copy.deepcopy(textos), voz=[{"id": "V1", "s0": 0.0, "t0": 0.0, "t1": 60.0, "fonte": "C01", "texto": "fala"}])
    ref = OLHO.pontos_de_risco(copy.deepcopy(edl))
    edl["motion"] += [{"id": f"e{k}", "modelo": "coracao", "de": 1.5 + 8 * k, "ate": 3.4 + 8 * k, "props": {"x": 0.3, "y": 0.3}} for k in range(6)]
    assert OLHO.pontos_de_risco(edl) == ref
    edl["motion"].append({"id": "s", "modelo": "seta", "de": 50.0, "ate": 52.0, "props": {"texto": "olha essa"}})
    assert any("olha essa" in str(p.get("esperado")) for p in OLHO.pontos_de_risco({**edl, "motion": edl["motion"][-1:]}))
    assert OLHO.VERSAO == "o7"   # 22/12: o7 = recebe a lista dos textos do filme (test_olho_ia); o6 = tela de uma cor só é defeito


# ================================================================ 5) de onde a imagem pode vir
def test_imagem_so_do_kit_ou_do_proprio_projeto(tmp_path):
    arm = tmp_path / "armazenamento"
    for ch in ("entrada/p/ok.png", "entrada/outro/segredo.png", "derivados/p/recorte.png"):
        (arm / ch).parent.mkdir(parents=True, exist_ok=True)
        (arm / ch).write_bytes(GARRAFA.read_bytes())
    fora = tmp_path / "chave.png"
    fora.write_bytes(GARRAFA.read_bytes())
    (arm / "entrada/p/atalho.png").symlink_to(fora)
    fontes = Fontes({"fontes": {}}, dados=tmp_path)
    boas = [FOTO, str(GARRAFA), f"/@abs{GARRAFA}", "entrada/p/ok.png", "derivados/p/recorte.png", str(arm / "entrada/p/ok.png")]
    ruins = [str(arm / "entrada/outro/segredo.png"), f"/@abs{fora}", str(fora), "entrada/outro/segredo.png", "entrada/p/../outro/segredo.png",
             f"{arm}/entrada/p/../outro/segredo.png", "assets/../../../services/motor/pyproject.toml", "/etc/passwd", "/@abs/etc/passwd",
             "marcas/outro/logo.png", "https://exemplo.com/x.png", "data:image/png;base64,AAAA", str(arm / "entrada/p/atalho.png"), "", None]
    assert [E.imagem_permitida(i, "p", fontes) for i in boas] == boas
    assert [E.imagem_permitida(i, "p", fontes) for i in ruins] == [None] * len(ruins)
    assert E.imagem_permitida("entrada/p/ok.png", "", fontes) is None          # filme sem projeto: nenhuma chave vale
    # na direção vira aviso; e um EDL já escrito com o caminho ruim é barrado de novo antes do render
    edl = filme()
    av = E.elementos_no_edl(dire({"tipo": "foto_flutuante", "o_que": str(arm / "entrada/outro/segredo.png"), "na_palavra": "alvo10"},
                                 {"tipo": "adesivo", "o_que": "entrada/p/ok.png", "na_palavra": "alvo20"}), edl, rostos=lambda t: [])
    assert "não está no projeto" in av[0] and [m["modelo"] for m in elems(edl)] == ["adesivo"]
    ruim = copy.deepcopy(edl["motion"][0])
    ruim.update(id="ruim", props={**ruim["props"], "imagem": str(fora)})
    mot = [*edl["motion"], ruim]
    assert "ruim" in E.preparar_na_cena(mot, fontes, edl)[0] and [m["id"] for m in mot] == [edl["motion"][0]["id"]]
    assert mot[0]["props"]["imagem"] == str((arm / "entrada/p/ok.png").resolve())


# ================================================================ 6) texto comprido encolhe aqui, sem volta paga
@pytest.mark.parametrize("cru, letras, sai", [
    ("olha essa peça", 22, "olha essa peça"), ("picanha maturada na brasa agora", 22, "picanha maturada"),
    ("tudo fresco direto da roça", 22, "tudo fresco direto"), ("contra-filé de primeira", 18, "contra-filé"),
    ("a b", 22, "a b"), ("inconstitucionalissimamente", 22, ""), ("12345678901234567890 12 fim", 22, "12345678901234567890")])
def test_texto_comprido_e_cortado_entre_palavras(cru, letras, sai):
    assert E._caber(cru, letras) == sai and len(sai) <= letras


def test_texto_comprido_passa_no_contrato():
    import sys
    sys.path.insert(0, str(KIT.parent / "schemas" / "py"))
    import jsonschema
    from validar import esquema
    s = esquema("direcao")
    el = s["properties"]["blocos"]["items"]["properties"]["elementos"]
    longo = "tudo fresco direto da roça para a sua mesa hoje"
    jsonschema.validate([{"tipo": "texto_balcao", "na_palavra": "alvo10", "texto": longo},
                         {"tipo": "lista_mao", "na_palavra": "x", "itens": [{"texto": longo, "na_palavra": "x"}] * 2}],
                        {**el, "$defs": s.get("$defs", {})})
    edl = filme()
    assert E.elementos_no_edl(dire({"tipo": "texto_balcao", "na_palavra": "alvo10", "texto": longo}), edl, rostos=lambda t: []) == []
    assert " ".join(elems(edl)[0]["props"]["linhas"]) == "tudo fresco direto"


# ================================================================ 7) filme sem legenda também confere o rosto
def test_filme_sem_texto_encaixa_o_elemento_no_rosto_medido():
    edl = filme()
    E.elementos_no_edl(dire(emoji(10)), edl, rostos=lambda t: [])
    edl["legendas"]["palavras"] = []
    c = TC.caixa_elemento(elems(edl)[0])
    cx = [c[0] / 1080, c[1] / 1920, (c[2] - c[0]) / 1080, (c[3] - c[1]) / 1920, 0.9]
    k = {"detector": types.SimpleNamespace(nome="falso", detectar=lambda q: [cx]), "ler": lambda fid, s: np.zeros((960, 540, 3), np.uint8)}
    rel = RO.encaixar(edl, None, **k)
    assert rel["elementos"][0]["como"] == "mudou de lugar" and rel["rostos"] == rel["amostras"] > 0
    assert RO.encaixar(edl, None, **k)["pulado"]                               # a segunda montagem do mesmo filme não mede de novo
    vazio = {**filme(), "motion": []}
    vazio["legendas"]["palavras"] = []
    assert RO.encaixar(vazio, None, **k) == {"pulado": True, "motivo": "sem texto para encaixar"} and "texto_rosto" not in vazio["origem"]


# ================================================================ cor
@pytest.mark.parametrize("destaque, cor, esperado, contorno", [
    (None, None, "#FFFFFF", E.TINTA), ("#2EC4B6", None, "#2EC4B6", "#FFFFFF"), ("#F5B84D", None, "#F5B84D", E.TINTA),
    ("#E5231B", None, "#FFFFFF", E.TINTA), ("#2EC4B6", "#0B8F3C", "#0B8F3C", "#FFFFFF"), (None, "#E5231B", "#E5231B", "#FFFFFF")])
def test_auge_de_cliente_sem_cor_nunca_sai_no_vermelho_da_casa(destaque, cor, esperado, contorno):
    for tipo in ("coracao", "mascara_coracao"):
        edl = filme()
        assert E.elementos_no_edl(dire(emoji(10, tipo=tipo, auge=True)), edl, rostos=lambda t: [ROSTO], cor=cor, cliente=True, destaque=destaque) == []
        p = elems(edl)[0]["props"]
        assert (p["cor"], p["contorno"]) == (esperado, contorno)


def test_paleta_da_direcao_nao_traz_o_vermelho_da_casa_para_o_cliente():
    d = {**dire(emoji(10, tipo="coracao", auge=True)), "paleta_elementos": {"cor": "#E5231B", "auge": "#e5231b"}}
    edl = filme()
    E.elementos_no_edl(d, edl, rostos=lambda t: [], cliente=True)
    assert elems(edl)[0]["props"]["cor"] == "#FFFFFF"
    edl = filme()
    E.elementos_no_edl(d, edl, rostos=lambda t: [], cor=E.VERMELHO_CASA)       # peça da casa: vermelho
    assert elems(edl)[0]["props"]["cor"].upper() == E.VERMELHO_CASA
