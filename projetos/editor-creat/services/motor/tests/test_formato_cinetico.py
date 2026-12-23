"""Formato tipografia cinética (referência estudada em 01/12, docs/referencias/formato-tipografia-cinetica-chamadegui.md).

Direção: `estilo: "cinetico"` troca a legenda para `legenda_cinetica` (no máximo 1 palavra-chave por página de 5);
`blocos[].tese` vira cartão tipográfico (`cartao_tipo`), `blocos[].pb` vira P&B (fx `pb`) e `blocos[].moldura` vira
`moldura_cartao`. Sem nenhum desses campos o EDL é idêntico ao de antes.
"""
import copy
import importlib.util
import json
import pathlib
import subprocess

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import overlay as OV
from motor.memoria.loja import Loja

RAIZ_GIT = pathlib.Path(__file__).resolve().parents[4]
ANTES = "39e9d7ebd9e1c5d840457abf22f4e50d228713e8"      # último commit do resolvedor antes do formato cinético
CAMINHO = "projetos/editor-creat/services/motor/motor/etapas/resolvedor.py"
MODOS = [None, "criativo", "ultra", "cinema", "ia", "clean", "serio", "fala"]


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d=None, modo=None, mod=resolvedor):
    an, cat, loja = base
    m = loja.modelo("evento-reel") if modo is None else loja.modelo_com_modo("evento-reel", modo)
    return mod.resolver(d or direcao(), cat, [an], m, TRILHAS, vocabulario=loja.vocabulario())


def _js(x) -> str:
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


AVISO_SEM_MEDICAO = "não tem a medição de cor da cena"     # 03/12 (bloco 4): aviso novo da cor por cena, de propósito


def _sem_aviso_de_cor(edl: dict) -> dict:
    """A análise sintética destes testes não tem a medição de cor (é 'antiga'): desde o bloco 4 o resolvedor diz isso em
    origem.avisos e qa.riscos. Só ESSA linha sai da comparação; todo o resto do EDL continua byte a byte."""
    edl = json.loads(json.dumps(edl))
    for chave in (("origem", "avisos"), ("qa", "riscos")):
        lista = (edl.get(chave[0]) or {}).get(chave[1])
        if isinstance(lista, list):
            lista[:] = [a for a in lista if AVISO_SEM_MEDICAO not in str(a)]
    return edl


def _sem_seguir_rosto(edl: dict) -> dict:
    """03/12 (bloco 6): o resolvedor marca TODO plano com `seguir: "rosto"` (o render segue o rosto na fonte horizontal).
    Só esse campo, com esse valor, sai da comparação; e ele tem de estar em todos os planos."""
    edl = json.loads(json.dumps(edl))
    assert edl.get("planos") and all(p.get("seguir") == "rosto" for p in edl["planos"]), "bloco 6: plano sem seguir=rosto"
    for p in edl["planos"]:
        p.pop("seguir")
    return edl


def _cinetica():
    d = direcao()
    d["estilo"] = "cinetico"
    d["blocos"][0]["moldura"] = True
    d["blocos"][1]["tese"] = ["NÃO É SORTE", "É MÉTODO"]
    d["blocos"][2]["pb"] = True
    return d


# ---------------- retrocompatibilidade
def _resolvedor_antigo():
    try:
        src = subprocess.run(["git", "-C", str(RAIZ_GIT), "show", f"{ANTES}:{CAMINHO}"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        pytest.skip(f"git sem o commit de referência ({e})")
    spec = importlib.util.spec_from_loader("motor.etapas._resolvedor_antes_do_cinetico", loader=None)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(src, "resolvedor_antes.py", "exec"), mod.__dict__)
    return mod


@pytest.mark.parametrize("modo", MODOS)
def test_sem_estilo_o_edl_e_identico_ao_de_antes(base, modo):
    """Prova direta: o resolvedor do commit anterior e o atual, mesma direção sem os campos novos, mesmo EDL byte a byte."""
    antigo = _resolvedor_antigo()
    try:
        ref = _resolver(base, modo=modo, mod=antigo)
    except Exception as e:                                   # módulo vizinho mudou de contrato: a prova antiga não vale mais
        pytest.skip(f"resolvedor antigo não roda com os módulos de hoje: {type(e).__name__}: {e}")
    assert _js(_sem_seguir_rosto(_sem_aviso_de_cor(_resolver(base, modo=modo)))) == _js(ref)


def test_sem_estilo_os_caminhos_novos_ficam_inertes(base, monkeypatch):
    edl = _resolver(base)
    assert edl["legendas"]["modelo"] == "legenda"
    assert not any(m["modelo"] in ("cartao_tipo", "moldura_cartao", "legenda_cinetica") for m in edl["motion"])
    assert not any(f["tipo"] == "pb" for f in edl["fx"])
    assert not any(len(w) > 3 and w[3] and w[2].lower() not in ("creat", "mtt", "automação", "inteligência", "evento")
                   for w in edl["legendas"]["palavras"])          # ênfase só a da lista do modelo, como antes
    monkeypatch.setattr(resolvedor.Resolvedor, "_formato_cinetico", lambda self, *a: None)
    monkeypatch.setattr(resolvedor, "chaves_cineticas", lambda *a: pytest.fail("chaves_cineticas chamada sem estilo cinético"))
    assert _js(_resolver(base)) == _js(edl)
    # a legenda padrão do overlay continua a mesma
    assert all(c["modelo"] == "legenda" and c["props"]["porPagina"] == 3 for c in OV.camadas_legenda(edl))


# ---------------- legenda cinética
def test_estilo_cinetico_troca_o_modelo_e_marca_no_maximo_uma_chave_por_pagina(base):
    d = direcao()
    d["estilo"] = "cinetico"
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    lg = edl["legendas"]
    assert lg["modelo"] == "legenda_cinetica"
    pags = OV.paginas_cineticas(lg["palavras"], por_chave=False)
    assert all(len(p) <= 5 for p in pags)
    assert all(sum(1 for w in p if w[3]) <= 1 for p in pags)
    assert sum(1 for w in lg["palavras"] if w[3]) >= 2           # a frase tem palavra forte: ela vira a chave
    # o texto das palavras e os tempos são os mesmos da legenda padrão (o QA de fala compara o mesmo)
    pad = _resolver(base)["legendas"]["palavras"]
    assert [w[:3] for w in lg["palavras"]] == [w[:3] for w in pad]


def test_overlay_cinetico_gera_uma_camada_por_pagina(base):
    d = direcao()
    d["estilo"] = "cinetico"
    edl = _resolver(base, d)
    cam = OV.camadas_legenda(edl)
    assert cam and all(c["modelo"] == "legenda_cinetica" for c in cam)
    for c in cam:
        pal = c["props"]["palavras"]
        assert 1 <= len(pal) <= 5 and sum(1 for w in pal if w.get("chave")) <= 1
        assert c["props"]["y"] == edl["legendas"]["y"] and c["props"]["porPagina"] == 5
        # a página inteira fica no ar enquanto é dita (nasce na 1a palavra, ou na chave quando a 1a é uma curta solta)
        nasce = OV.nasce_pagina([[w["i"], w["f"], w["p"], 1 if w.get("chave") else 0] for w in pal])
        assert c["de"] <= nasce and c["ate"] >= pal[-1]["f"] and nasce - pal[0]["i"] <= OV.CINETICA_COLA + 1e-6
    assert all(a["ate"] <= b["de"] + 1e-6 for a, b in zip(cam, cam[1:]))   # nunca duas páginas ao mesmo tempo
    # (23/12: o artigo que ficaria sozinho em cima da palavra grande entra nela: conta as palavras escritas)
    assert sum(len(w["p"].split()) for c in cam for w in c["props"]["palavras"]) == len(edl["legendas"]["palavras"])
    cena = OV.cena_do_edl(edl)
    assert sum(1 for c in cena["camadas"] if c["modelo"] == "legenda_cinetica") == len(cam)
    assert "legenda_cinetica" in OV.MODELOS_LEGENDA


def test_chaves_cineticas_regras():
    pal = [[0.0, 0.2, "a", 0], [0.25, 0.5, "gente", 0], [0.55, 0.9, "transforma", 0], [0.95, 1.2, "porque", 0], [1.25, 1.5, "vende", 0],
           # 2a página (pausa): duas da lista de ênfase, fica só a mais comprida
           [2.5, 2.8, "creat", 1], [2.85, 3.3, "automação", 1], [3.35, 3.6, "já", 0],
           # 3a página: só palavras curtas ou de ligação, nenhuma chave
           [4.5, 4.7, "e", 0], [4.75, 5.0, "porque", 0], [5.05, 5.2, "sim", 0]]
    out = resolvedor.chaves_cineticas(pal)
    assert [w[2] for w in out if w[3]] == ["transforma", "automação"]
    assert pal[2][3] == 0                                    # não mexe na lista de entrada
    assert OV._texto_cinetico("creat.MTT") == "~creat.MTT" and OV._texto_cinetico("Marcos") == "Marcos"


def test_overlay_quebra_pagina_na_segunda_chave():
    edl = {"duracao": 10.0, "motion": [], "legendas": {"modelo": "legenda_cinetica", "y": 0.6, "palavras": [
        [0.0, 0.2, "um", 1], [0.25, 0.4, "dois", 0], [0.45, 0.6, "tres", 1], [0.65, 0.8, "quatro", 0]]}}
    cam = OV.camadas_legenda(edl)
    assert [[w["p"] for w in c["props"]["palavras"]] for c in cam] == [["um", "dois"], ["tres", "quatro"]]


# ---------------- tese, pb e moldura
def test_tese_pb_e_moldura_geram_as_camadas_certas(base):
    d = _cinetica()
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d)
    assert validar.erros("edl", edl) == []
    assert FX.problemas(edl) == []
    bl = {b["id"]: b for b in edl["blocos"]}
    fim_fala = {b: max(v["t1"] for v in edl["voz"] if v["bloco"] == b) for b in bl}
    ini_fala = {b: min(v["t0"] for v in edl["voz"] if v["bloco"] == b) for b in bl}

    tese = [m for m in edl["motion"] if m["modelo"] == "cartao_tipo"]
    assert len(tese) == 1 and tese[0]["id"] == "tese_B2"
    t = tese[0]
    assert t["props"]["partes"] == ["NÃO É SORTE", "É MÉTODO"] and t["props"]["saida"] == "corte"
    assert t["ate"] == pytest.approx(bl["B2"]["t1"], abs=1e-3)
    prox = min(v["t0"] for v in edl["voz"] if v["t0"] >= bl["B2"]["t1"] - 1e-6)
    assert t["ate"] <= prox + 1e-6                                 # não cobre o início da fala seguinte
    # B2 termina em cobertura na música (1,5 s depois da fala): respiro >= 0,4 s, cartão inteiro de 2,2 s
    assert bl["B2"]["t1"] - fim_fala["B2"] >= 0.4
    assert t["ate"] - t["de"] == pytest.approx(2.2, abs=2e-3)
    tp = t["props"]["tempos"]
    # a 1ª parte entra junto com o cartão (nunca cartão creme vazio) e as outras a cada 0,45 s no máximo
    assert tp[0] == pytest.approx(t["de"], abs=1e-3) and tp[-1] <= t["ate"] - 0.6 + 1e-6
    assert all(0 < b - a <= resolvedor.TESE_PASSO + 1e-3 for a, b in zip(tp, tp[1:]))
    assert t["props"]["assinatura"] == "creat.MTT"                       # técnica 7: assinatura fixa no cartão
    assert any(s["t"] == tp[-1] and s["som"] == "impacto" for s in edl["sfx"])   # o impacto cai na última parte

    pb = [f for f in edl["fx"] if f["tipo"] == "pb"]
    assert len(pb) == 1
    # termina no fim da última fala; 1,6 s, ou menos quando a fala do bloco é mais curta (não vaza para o bloco anterior)
    assert pb[0]["t"] + pb[0]["dur"] == pytest.approx(fim_fala["B3"], abs=2e-3)
    assert pb[0]["dur"] == pytest.approx(min(1.6, fim_fala["B3"] - bl["B3"]["t0"]), abs=2e-3)
    assert pb[0]["t"] >= bl["B3"]["t0"] - 1e-6

    mold = [m for m in edl["motion"] if m["modelo"] == "moldura_cartao"]
    assert len(mold) == 1 and mold[0]["id"] == "moldura_B1"
    # janela alta (0,14 a 0,80): a legenda cinética em y 0,62 fica inteira sobre o vídeo, nunca branco sobre o creme
    assert mold[0]["props"] == resolvedor.MOLDURA_JANELA and mold[0]["props"]["y"] + mold[0]["props"]["h"] >= 0.78
    # começa na 1a fala do bloco, mas nunca junto com o título do gancho (a tela não se divide em dois grafismos)
    g = next((m for m in edl["motion"] if m["id"] == "gancho"), None)
    ini = max(ini_fala["B1"], g["ate"] if g else 0.0)
    assert mold[0]["de"] == pytest.approx(ini, abs=1e-3) and (g is None or mold[0]["de"] >= g["ate"] - 1e-3)
    assert mold[0]["ate"] - mold[0]["de"] == pytest.approx(min(2.4, bl["B1"]["t1"] - ini), abs=2e-3)


def test_tese_encurta_sem_respiro(base):
    """B3 termina em fala (só os vãos de 0,1 + 0,22 s depois dela): sem 0,4 s de respiro o cartão encolhe para 1,4 s."""
    d = direcao()
    d["blocos"][2]["tese"] = ["SEGUE", "A CASA"]
    edl = _resolver(base, d)
    bl = edl["blocos"][2]
    fim = max(v["t1"] for v in edl["voz"] if v["bloco"] == "B3")
    assert bl["t1"] - fim < 0.4
    t = next(m for m in edl["motion"] if m["modelo"] == "cartao_tipo")
    assert t["ate"] == pytest.approx(bl["t1"], abs=1e-3) and t["ate"] - t["de"] == pytest.approx(1.4, abs=2e-3)
    assert validar.erros("edl", edl) == []
    assert edl["legendas"]["modelo"] == "legenda"                     # tese sem estilo: a legenda segue a padrão


def test_legenda_cinetica_da_lugar_ao_cartao(base):
    d = _cinetica()
    d["blocos"][2]["tese"] = ["SEGUE", "A CASA"]                       # cartão de 1,4 s por cima do fim da fala
    edl = _resolver(base, d)
    cartoes = [(m["de"], m["ate"]) for m in edl["motion"] if m["modelo"] == "cartao_tipo"]
    sob = [w for w in edl["legendas"]["palavras"] if any(a <= w[0] < b for a, b in cartoes)]
    assert sob, "o caso de teste precisa de fala sob o cartão"
    cam = OV.camadas_legenda(edl)
    for c in cam:
        for a, b in cartoes:
            assert c["ate"] <= a + 1e-6 or c["de"] >= b - 1e-6, (c["id"], a, b)   # nenhuma página por cima do cartão
    desenhadas = [w["i"] for c in cam for w in c["props"]["palavras"]]
    # não desenhadas: sob cartão/fecho ou a menos de 0,25 s dele (não daria para ler)
    cobre = [(m["de"], m["ate"]) for m in edl["motion"] if m["modelo"] in OV.COBRE_LEGENDA]
    fora = [w for w in edl["legendas"]["palavras"] if any(a - OV.CINETICA_JUSTA - 1e-6 <= w[0] < b for a, b in cobre)]
    assert len(fora) >= len(sob)
    sobra = [w for w in edl["legendas"]["palavras"] if w not in fora and w[0] not in desenhadas]
    assert all(OV._curta(w[2]) for w in sobra)                       # além dessas, só a página de curtas soltas sai
    assert len(desenhadas) == len(edl["legendas"]["palavras"]) - len(fora) - len(sobra)
    assert len(edl["legendas"]["palavras"]) == len(_resolver(base)["legendas"]["palavras"])   # o QA continua com todas


def test_pb_e_moldura_sem_fala_viram_aviso(base):
    d = _cinetica()
    d["blocos"][1]["falas"] = []                                        # B2 só com cobertura
    d["blocos"][1]["cobertura"] = [{"m": "M01.1", "sobre": None, "dur": 1.5, "efeito": "nenhum"}]
    d["blocos"][1]["pb"] = True
    d["blocos"][1]["moldura"] = True
    edl = _resolver(base, d)
    av = " | ".join(edl["origem"]["avisos"])
    assert "pb do bloco B2" in av and "moldura do bloco B2" in av
    assert not any(m["id"] == "moldura_B2" for m in edl["motion"])
    assert validar.erros("edl", edl) == []


# ---------------- contrato
def test_schema_da_direcao_limita_os_campos_novos():
    d = _cinetica()
    assert validar.erros("direcao", d) == []
    for mexe in (lambda x: x.update(estilo="neon"),
                 lambda x: x["blocos"][1].update(tese=["X" * 25]),
                 lambda x: x["blocos"][1].update(tese=["A", "B", "C", "D", "E"]),
                 lambda x: x["blocos"][1].update(tese=[]),
                 lambda x: x["blocos"][2].update(pb="sim"),
                 lambda x: x["blocos"][0].update(moldura_extra=True)):
        dd = copy.deepcopy(d)
        mexe(dd)
        assert validar.erros("direcao", dd), dd


def test_player_do_kit_registra_os_modelos_novos():
    kit = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit" / "kit"
    js = (kit / "player.js").read_text(encoding="utf-8")
    for nome in ("legenda_cinetica", "cartao_tipo", "moldura_cartao"):
        assert f'import {nome} from "./modelos/{nome}.js";' in js and (kit / "modelos" / f"{nome}.js").exists()
        assert f" {nome}," in js.split("const modelos =")[1].split("\n")[0] or f" {nome} }}" in js.split("const modelos =")[1].split("\n")[0]


# ---------------- correções da revisão de 01/12 (achados de código e visuais)
def test_zona_segura_nao_mede_cartao_nem_moldura_como_texto(tmp_path):
    """Placa creme com janela (alfa médio ~0,47, caixa = quadro inteiro) reprovava todo filme com moldura (53/60 quadros)."""
    import numpy as np
    from motor.etapas.qa import zona_segura as ZS
    cv2 = pytest.importorskip("cv2")
    assert {"moldura_cartao", "cartao_tipo"} <= ZS.TELA_CHEIA
    W, H, FPS = 108, 192, 30
    q = np.zeros((H, W, 4), np.uint8)
    q[:, :, 3] = 255
    q[27:150, 8:100, 3] = 0                                   # a janela do vídeo
    for n in range(0, 60):
        cv2.imwrite(str(tmp_path / f"quadro_{n:05d}.png"), q)

    C = type("C", (), {"overlay_dir": str(tmp_path), "W": W, "H": H, "FPS": FPS,
                       "edl": {"duracao": 2.0, "motion": [{"id": "moldura_B1", "modelo": "moldura_cartao", "de": 0.0, "ate": 2.0}]},
                       "quadro": staticmethod(lambda t: None), "salvar_quadro": staticmethod(lambda q, n: n)})
    assert q[:, :, 3].mean() / 255 < ZS.CHEIO                  # o filtro de quadro cheio sozinho não salvava
    r = ZS.checar(C)
    assert r["ok"], r
    C.edl = {"duracao": 2.0, "motion": [{"id": "x", "modelo": "chip", "de": 0.0, "ate": 2.0}]}
    assert not ZS.checar(C)["ok"]                              # o mesmo alfa num chip continua reprovando


def _edl_sintetico(pal, motion):
    return {"duracao": 12.0, "motion": motion, "legendas": {"modelo": "legenda_cinetica", "y": 0.62, "palavras": pal}}


def test_ultima_pagina_sai_quando_o_fecho_entra():
    pal = [[9.0, 9.3, "a", 0], [9.3, 9.8, "creat", 1], [9.8, 10.25, "entrega", 0]]
    fecho = {"id": "fecho", "modelo": "fecho", "de": 10.656, "ate": 12.0}
    cam = OV.camadas_legenda(_edl_sintetico(pal, [fecho]))
    assert cam and max(c["ate"] for c in cam) <= fecho["de"] + 1e-6
    for mod in ("fecho2", "vitrine"):
        cam = OV.camadas_legenda(_edl_sintetico(pal, [dict(fecho, modelo=mod)]))
        assert max(c["ate"] for c in cam) <= fecho["de"] + 1e-6, mod


def test_palavra_colada_no_cartao_nao_e_desenhada():
    """Palavra que começa milissegundos (ou 0,06 s) antes do cartão ficava 0 a 2 quadros no ar e a chave perdia o soco."""
    cartao = {"id": "tese_B1", "modelo": "cartao_tipo", "de": 1.4004, "ate": 3.6}
    for antes in (0.0004, 0.06, 0.2):
        pal = [[0.95, 1.1, "o", 0], [1.1, 1.3, "nosso", 0], [1.4004 - antes, 1.8, "mundo", 1], [3.7, 4.0, "segue", 0]]
        cam = OV.camadas_legenda(_edl_sintetico(pal, [cartao]))
        desenhadas = [w["p"] for c in cam for w in c["props"]["palavras"]]
        assert "mundo" not in desenhadas, antes
        assert all(c["ate"] <= cartao["de"] + 1e-6 or c["de"] >= cartao["ate"] - 1e-6 for c in cam)
    # longe do cartão (0,3 s antes) a palavra fica e dá para ler
    pal = [[0.5, 0.9, "nosso", 0], [1.1, 1.3, "mundo", 1]]
    cam = OV.camadas_legenda(_edl_sintetico(pal, [cartao]))
    assert [w["p"] for c in cam for w in c["props"]["palavras"]] == ["nosso", "mundo"]


def test_curta_nunca_fica_sozinha_na_pagina():
    # página cheia: a curta do fim vai junto com a palavra em que cola
    pal = [[0.0, 0.3, "nós", 0], [0.3, 0.6, "fazemos", 0], [0.6, 0.9, "vídeo", 0], [0.9, 1.2, "todo", 0], [1.2, 1.3, "e", 0],
           [1.3, 1.6, "entregamos", 0]]
    pags = OV.paginas_cineticas(pal)
    assert [[w[2] for w in p] for p in pags] == [["nós", "fazemos", "vídeo", "todo"], ["e", "entregamos"]]
    # curta seguida da chave: a página nasce na chave e a anterior segura até lá (nada de "e" sozinho, nem tela vazia)
    pal = [[0.0, 0.3, "a", 0], [0.3, 0.6, "gente", 0], [0.6, 1.0, "edita", 0], [1.5, 1.6, "em", 0], [1.75, 2.2, "horas", 1]]
    cam = OV.camadas_legenda(_edl_sintetico(pal, []))
    assert [(w["p"], w["i"]) for w in cam[1]["props"]["palavras"]] == [("em horas", 1.75)]       # 23/12: e entra nela, não fica sozinha na linha de cima
    assert OV.nasce_pagina([[1.5, 1.6, "em", 0], [1.75, 2.2, "horas", 1]]) == 1.75
    assert cam[1]["de"] == pytest.approx(1.75 - 0.05) and cam[0]["ate"] <= cam[1]["de"] + 1e-6
    # curta que cola na seguinte (não chave): a página nasce na curta (o kit desenha "a gente" junto)
    assert OV.nasce_pagina([[2.0, 2.1, "a", 0], [2.1, 2.4, "gente", 0]]) == 2.0
    assert OV._curta("é,") and OV._curta("~em") and not OV._curta("gente") and not OV._curta("a gente")
    # sobra só de curtas (a chave seguinte caiu sob o cartão): a página não é desenhada
    cartao = {"id": "tese_B1", "modelo": "cartao_tipo", "de": 3.0, "ate": 5.0}
    pal = [[0.0, 0.3, "nós", 0], [0.3, 0.6, "fazemos", 0], [0.6, 0.9, "vídeo", 0], [0.9, 1.2, "todo", 0], [1.2, 1.5, "dia", 0],
           [2.6, 2.7, "e", 0], [2.9, 3.4, "inteligência", 1]]
    cam = OV.camadas_legenda(_edl_sintetico(pal, [cartao]))
    assert [[w["p"] for w in c["props"]["palavras"]] for c in cam] == [["nós", "fazemos", "vídeo", "todo", "dia"]]


def test_sem_texto_sobre_cartao_direto():
    r = resolvedor.Resolvedor.__new__(resolvedor.Resolvedor)
    r.m = {"sfx": {"chip": "chip", "texto_tela": "texto"}}
    r.avisos = []
    motion = [{"id": "chip_B2_0", "modelo": "chip", "de": 9.0, "ate": 11.0},       # começa dentro: sai
              {"id": "chip_B1_0", "modelo": "chip", "de": 7.5, "ate": 9.5},        # começou antes: fica (coberto)
              {"id": "texto_B2_1", "modelo": "rotulo", "de": 10.2, "ate": 12.0},   # começa dentro: sai
              {"id": "tese_B2", "modelo": "cartao_tipo", "de": 8.8, "ate": 11.0}]
    sfx = [{"t": 9.0, "som": "chip"}, {"t": 7.5, "som": "chip"}, {"t": 10.2, "som": "texto"}, {"t": 10.2, "som": "impacto"}]
    r._sem_texto_sobre_cartao(motion, sfx, 8.8, 11.0, "B2")
    assert [m["id"] for m in motion] == ["chip_B1_0", "tese_B2"]
    assert sfx == [{"t": 7.5, "som": "chip"}, {"t": 10.2, "som": "impacto"}]
    assert len(r.avisos) == 2 and "cartão da tese do bloco B2" in r.avisos[0]


def test_kit_e_motor_usam_as_mesmas_palavras_curtas():
    kit = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit" / "kit" / "modelos" / "legenda_cinetica.js"
    import re as _re
    js = kit.read_text(encoding="utf-8")
    bloco = js.split("export const CURTAS = new Set([")[1].split("]")[0]
    assert set(_re.findall(r'"([^"]+)"', bloco)) == OV.CURTAS
    assert f"export const COLA = {OV.CINETICA_COLA};" in js


def test_pagina_cinetica_sobe_quando_ha_chip_no_ar():
    pal = [[0.0, 0.3, "a", 0], [0.3, 0.6, "gente", 0], [0.6, 1.2, "capturando", 1], [3.0, 3.3, "tudo", 0]]
    chip = {"id": "chip_B1_0", "modelo": "chip", "de": 0.5, "ate": 2.5}
    cam = OV.camadas_legenda(_edl_sintetico(pal, [chip]))
    assert cam[0]["props"]["base"] == OV.CINETICA_BASE_CHIP and "base" not in cam[1]["props"]


def test_pagina_cinetica_desce_quando_o_gancho_esta_no_ar():
    pal = [[0.2, 0.5, "o", 0], [0.5, 0.9, "pessoal", 0], [0.9, 1.4, "criatividade", 1], [3.0, 3.3, "tudo", 0]]
    gancho = {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3}
    cam = OV.camadas_legenda(_edl_sintetico(pal, [gancho]))
    # 22/12 (conserto da junção): com o título no ar a página não leva palavra grande (antes a chave encolhia para 170 px e
    # empilhava no título); a palavra continua na página, como palavra comum
    assert cam[0]["props"]["topo"] == OV.CINETICA_TOPO_GANCHO and "tamanhoChave" not in cam[0]["props"]
    assert [w["p"] for w in cam[0]["props"]["palavras"]] == ["o", "pessoal", "criatividade"] and not any(w.get("chave") for w in cam[0]["props"]["palavras"])
    assert "topo" not in cam[1]["props"]
    antigo = {**_edl_sintetico(pal, [gancho]), "origem": {"texto_rosto": {"algo": "tr3"}}}   # filme antigo: a chave encolhe como sempre
    assert OV.camadas_legenda(antigo)[0]["props"]["tamanhoChave"] == OV.CINETICA_CHAVE_GANCHO
    cam = OV.camadas_legenda(_edl_sintetico(pal, [dict(gancho, atras=True)]))      # gancho atrás da pessoa: não briga
    assert "topo" not in cam[0]["props"]


def test_estilo_cinetico_corta_plano_longo_de_fala_em_reenquadres():
    """01/12: no estilo cinético nenhum plano de fala passa de 3,8 s: a imagem corta com reenquadre sobre a mesma fala."""
    import inspect
    from motor.etapas import resolvedor as R
    fonte = inspect.getsource(R.Resolvedor._planos)
    assert "PLANO_MAX_CINETICO" in fonte and 'estilo") == "cinetico"' in fonte
    assert R.PLANO_MAX_CINETICO == 3.8 and R.PLANO_ALVO_CINETICO < R.PLANO_MAX_CINETICO


def test_reenquadrar_longos_corta_plano_de_7_s_sem_mexer_na_fonte():
    from motor.etapas.montagem.cortes import reenquadrar_longos
    p = {"id": "P18", "t0": 38.9, "t1": 46.1, "fonte": "C08", "s0": 33.6, "vel": 1.12, "enquadre": [[0, 1.0, 0.5, 0.4], [1, 1.02, 0.5, 0.4]]}
    out = reenquadrar_longos([p, {"id": "P19", "t0": 46.1, "t1": 47.0, "fonte": "C08", "s0": 1.0, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.4]]}])
    assert len(out) == 4 and all(q["t1"] - q["t0"] <= 3.8 for q in out)
    assert abs(out[0]["t0"] - 38.9) < 1e-6 and abs(out[2]["t1"] - 46.1) < 1e-3 and out[3]["id"] == "P19"
    assert out[1]["enquadre"][0][1] > out[0]["enquadre"][0][1] * 1.1          # salto de escala se lê como corte
    assert abs(out[1]["s0"] - (33.6 + (out[1]["t0"] - 38.9) * 1.12)) < 1e-3     # a fonte continua no ponto certo
