"""23/12: o retorno da produção sobre o texto do filme do editor contra o filme feito à mão. Tudo com fala e quadro sintéticos.

- nenhuma linha com um artigo ou preposição sozinho: a mesma conta no kit (kit/sentido.js, `linhas`) e no motor (sentido.py);
- uma altura de legenda por filme: só sai dela para não cobrir rosto ou outro texto, e volta no corte; a tarja de nome sobe;
- a cor do texto de impacto sai do fundo e do destaque da legenda;
- a lista na tela lê no celular ou não entra, e a legenda não a repete;
- «nós tem» sai escrito «nós temos», e nenhum português certo muda."""
import copy
import json
import os
import pathlib
import random
import shutil
import subprocess

import numpy as np
import pytest

from motor import config
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO
from motor.etapas.montagem import texto_caixas as TC

KIT, W, H, S = config.KIT, 1080, 1920, OV.S
AMARELO, MARINHO = "#FFD23F", RO.CONTORNO_FAMILIA


def _fala(txt: str, t0: float = 0.0, passo: float = 0.3) -> list:
    out, t = [], t0
    for p in txt.split():
        out.append([round(t, 3), round(t + passo - 0.05, 3), p.rstrip("*"), int(p.endswith("*"))])
        t += passo
    return out


def _edl(pal, planos=((0.0, 30.0),), motion=(), **legendas):
    return {"versao": "1", "projeto": "p_teste", "formato": {"w": W, "h": H, "fps": 30}, "duracao": planos[-1][1],
            "fontes": {"C01": {"chave": "/nao/existe.mov"}},
            "planos": [{"id": f"P{k:02d}", "t0": a, "t1": b, "fonte": "C01", "s0": a, "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}
                       for k, (a, b) in enumerate(planos)],
            "motion": copy.deepcopy(list(motion)),
            "legendas": {"modelo": "legenda_cinetica", "y": 0.74, "leitura": "2212", "palavras": pal, **legendas}}


class Detector:
    """O rosto (x, y, w, h normalizados) que o quadro da fonte diz: o leitor falso escreve o segundo no quadro."""
    nome = "falso"

    def __init__(self, por_tempo):
        self.por_tempo = por_tempo

    def detectar(self, bgr):
        return [[*r, 0.9] for r in self.por_tempo(float(bgr[0, 0, 0]) / 5.0)]


def _ler(cor=(0, 0, 0)):
    def ler(_fid, s):
        q = np.full((960, 540, 3), cor, np.uint8)
        q[0, 0, 0] = min(255, round(s * 5))
        return q
    return ler


def _encaixar(edl, rosto=lambda t: [], cor=(0, 0, 0)):
    return RO.encaixar(edl, None, None, detector=Detector(rosto), ler=_ler(cor), atras_possivel=False)


def _alturas(edl) -> list[tuple[float, float]]:
    return [(round(pg["de"], 2), round(RO._meio(pg, float(c["props"]["y"]), H), 2)) for c in OV.camadas_legenda(edl) for pg in TC.layout_legenda(c)]


def _linhas(camada: dict) -> list[str]:
    """As linhas que o motor prevê para a camada (as palavras com o mesmo pé)."""
    p = camada["props"]
    if camada["modelo"] == "legenda_cinetica":
        out = []
        for pag in TC.paginas_cineticas_kit(p):
            F = TC.corte_ou(p, "fonte", TC.INTER_BLACK)
            pag = TC._em_linhas_inteiras(pag, lambda u: TC.largura(u["t"], F, p["tamanho"], -0.035) + 0.1 * p["tamanho"] * u["t"].count(" "), p["tamanho"] * 0.32, W * 0.78)
            for n in sorted({u["linha"] for u in pag}):
                out.append(" ".join(u["t"] for u in pag if u["linha"] == n))
        return out
    raise AssertionError(camada["modelo"])


# ---------------------------------------------------------------- a linha
def _node(prog: str, pasta: pathlib.Path, cwd=None):
    if not shutil.which("node"):
        pytest.skip("sem node")
    arq = pasta / "prova.mjs"
    arq.write_text(prog, encoding="utf-8")
    r = subprocess.run(["node", str(arq)], capture_output=True, text=True, timeout=120, cwd=cwd)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_nenhuma_linha_com_artigo_ou_preposicao_sozinho_no_kit_e_no_motor(tmp_path):
    sorteio, vocab = random.Random(7), "de um uma temperozinho no tempero e carne pra você a o churrasco com 49 reais Casa Boa nós temos ou melhores que".split()
    casos = [["de", "um", "temperozinho"], ["E", "O", "CHURRASCO?"], ["de"], []]
    casos += [[sorteio.choice(vocab) for _ in range(sorteio.randint(1, 8))] for _ in range(300)]
    larg = 842.0

    def mede(ws):
        return lambda a, b: sum(len(w) for w in ws[a:b]) * 48.0 + 30.0 * (b - a - 1)
    motor = [S.linhas(ws, mede(ws), larg) for ws in casos]
    kit = _node(f"import * as S from '{(KIT / 'kit' / 'sentido.js').as_uri()}'; const cs = {json.dumps(casos)};"
                f"console.log(JSON.stringify({{ l: cs.map((c) => S.linhas(c.map((t) => ({{ t }})), (a, b) => c.slice(a, b).reduce((s, w) => s + w.length, 0) * 48 + 30 * (b - a - 1), {larg})),"
                " soltas: [...S.SOLTAS] }));", tmp_path)
    assert kit["l"] == motor and set(kit["soltas"]) == set(S.SOLTAS)
    assert [casos[0][a:b] for a, b in motor[0]] == [["de", "um", "temperozinho"]] and [["E", "O"], ["CHURRASCO?"]] == [casos[1][a:b] for a, b in S.linhas(casos[1], mede(casos[1]), 550.0)]
    for ws, ls in zip(casos, motor):
        assert [x for a, b in ls for x in range(a, b)] == list(range(len(ws)))            # nenhuma palavra perdida
        assert not any(b - a == 1 and len(ls) > 1 and S.solta(ws[a]) for a, b in ls), (ws, ls)


def test_a_legenda_do_filme_de_hoje_nao_deixa_a_preposicao_sozinha_e_a_de_antes_nao_muda():
    pal = _fala("de um temperozinho", passo=0.12)
    (c,) = OV.camadas_legenda(_edl(pal))
    assert c["props"]["semSolta"] and _linhas(c) == ["DE UM", "TEMPEROZINHO"]
    for origem in ({"texto_rosto": {"algo": "tr4"}}, {"texto_rosto": {"algo": "tr5"}}, {"olhar_legenda": "2212"}):
        for modelo in ("legenda", "legenda_cinetica", "legenda_cinema", "legenda_adesivo"):
            velho = _edl(copy.deepcopy(pal), modelo=modelo)
            velho["origem"] = origem
            assert not any("semSolta" in c["props"] for c in OV.camadas_legenda(velho)), (origem, modelo)


@pytest.mark.parametrize("texto, cor", [
    ("deixa vermelho", "#E5231B"), ("o texto grande podia ser azul", "#1E63D6"), ("Muda a cor pra amarelo, por favor", "#FFD23F"),
    ("coloca as letras em verde", "#1FA34A"), ("deixa vermelho. Melhor: deixa amarelo", "#FFD23F"),
    ("sem texto vermelho", None), ("não deixa vermelho", None), ("tira o texto vermelho", None), ("deixa a legenda amarela", None),
    ("a camisa dele é vermelha", None), ("deixa o fundo preto", None), ("o texto sobre a carne vermelha some", None), ("deixa o final com emoção", None),
    ("quero o texto amarelo", "#FFD23F"), ("deixa VERMELHO", "#E5231B"), ("usa amarelo no texto", "#FFD23F"), ("coloca amarelo no lugar do vermelho", "#FFD23F"),
    # troca de cor: vale a de destino
    ("muda o texto de vermelho para amarelo", "#FFD23F"), ("troca a letra vermelha por branca", "#FFFFFF"), ("troca o vermelho por azul", "#1E63D6"), ("muda a letra vermelha", None),
    # reclamação não é pedido
    ("o texto vermelho some em cima da carne", None), ("o texto vermelho não dá pra ler", None), ("o texto em cima da camisa vermelha não lê", None),
    ("esse texto deixa vermelho feio na tela", None), ("o texto vermelho não lê, deixa amarelo", "#FFD23F"),
    # nome próprio não é cor; cor de outra coisa também não
    ("coloca o nome Açougue Rosa na tela", None), ("troca o nome para Alho Roxo", None), ("escreve o nome Ouro Preto", None), ("coloca o nome Rosa na tela", None),
    ("coloca vermelho na camisa", None), ("deixa a carne vermelha", None),
])
def test_cor_que_o_dono_pede_pelo_nome(texto, cor):
    from motor import pedido as PED
    assert PED.cor_do_texto([texto]) == cor


def test_a_cor_pedida_pelo_dono_chega_ao_texto_grande_com_contorno_que_le():
    from test_apoio_externo import _res
    rv = _res()
    antes = rv._props_texto_tela("palavra_tela", "OFERTA", {})["cor"]
    rv._dono_disse = [{"texto": "reel do açougue", "_ajustes_do_dono": ["deixa vermelho", "não, deixa azul"]}, ""]
    props = rv._props_texto_tela("palavra_tela", "OFERTA", {})
    edl = _edl(_fala("um dois"), motion=[{"id": "t", "modelo": "palavra_tela", "de": 0.0, "ate": 1.0, "props": props}])
    for _ in range(2):                                                              # remontar não muda a cor
        [r] = RO.decidir_impacto(edl, {}, W, H)
        r2, g, b = (int(r["cor"][k:k + 2], 16) for k in (1, 3, 5))
        assert b > 150 and b > 1.8 * max(r2, g) and r["contorno"] == "#FFFFFF" and antes[0] != "#"
        assert float(RO.razao_wcag(RO._rgb(r["cor"]), RO._rgb("#FFFFFF"))) >= RO.CONTORNO_MIN
        edl["origem"] = {"texto_rosto": {"algo": RO.ALGO, "impacto": [r]}}


@pytest.mark.parametrize("modelo", ["legenda_cinetica", "legenda_cinema"])
def test_a_preposicao_que_sobra_depois_da_palavra_grande_nao_fica_sozinha(modelo):
    def paginas(pal):
        return [[p["p"].lower() for p in c["props"]["palavras"]] for c in OV.camadas_legenda(_edl(pal, modelo=modelo))]
    pal = _fala("é uma pessoa* que")
    emenda = [*pal, *_fala("trabalha muito.", t0=pal[-1][1] + 0.6 if modelo == "legenda_cinema" else pal[-1][1] + 0.05)]
    solta = lambda ps: any(len(p) > 1 and S.solta(p[-1]) for p in ps)              # noqa: E731
    assert paginas(pal)[-1][-1] == "pessoa que"                                     # nada depois: entra na palavra grande
    assert not solta(paginas(emenda))
    velho = _edl(pal, modelo=modelo)
    velho["origem"] = {"texto_rosto": {"algo": "tr5"}}                              # filme de antes: igual
    assert [p["p"].lower() for p in OV.camadas_legenda(velho)[-1]["props"]["palavras"]][-1] == "que"


def test_o_artigo_sozinho_em_cima_da_palavra_grande_entra_nela():
    for modelo in ("legenda_cinetica", "legenda_cinema"):
        (c,) = OV.camadas_legenda(_edl(_fala("de churrasco* bom demais"), modelo=modelo))
        ws = c["props"]["palavras"]
        assert ws[0]["p"] == "de churrasco" and ws[0]["chave"] and [w["p"] for w in ws[1:]] == ["bom", "demais"], modelo
    # duas palavras em cima não ficam sozinhas: a grande segue como era
    (c,) = OV.camadas_legenda(_edl(_fala("e o churrasco* bom")))
    assert [w["p"] for w in c["props"]["palavras"]] == ["e", "o", "churrasco", "bom"]


def test_o_kit_desenha_as_linhas_que_o_motor_preve(tmp_path):
    """Paridade no navegador: a mesma página, nos quatro modelos de legenda e na palavra de impacto, sem linha de uma preposição só
    e, na cinética e no adesivo, com as palavras onde `texto_caixas` diz (12 px)."""
    pw = pathlib.Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers"))
    if not shutil.which("node") or not pw.is_dir() or not (KIT / "node_modules").exists():
        pytest.skip("sem navegador")
    pal = _fala("de um temperozinho", passo=0.12)
    base = {"palavras": [{"p": w[2], "i": w[0] + 0.1, "f": w[1] + 0.1} for w in pal], "y": 0.6, "semSolta": True}
    cams = [{"id": "cin", "modelo": "legenda_cinetica", "props": {**base, "tamanho": 92, "reta": True}},
            {"id": "ade", "modelo": "legenda_adesivo", "props": {**base, "tamanho": 110, "fonte": "bowlby", "inclinar": 0}},
            {"id": "leg", "modelo": "legenda", "props": {**base, "tamanho": 120}},
            {"id": "cma", "modelo": "legenda_cinema", "props": {**base, "tamanho": 96}},
            {"id": "imp", "modelo": "palavra_tela", "props": {"texto": "de temperozinho", "cor": AMARELO, "contorno": MARINHO}}]
    cams = [{**c, "de": 0.0, "ate": 2.0} for c in cams]
    arq = tmp_path / "ver.cjs"
    arq.write_text(f"""const {{ abrir }} = require({json.dumps(str(KIT / 'ferramentas' / 'comum.cjs'))});
(async () => {{ const s = await abrir({json.dumps({"nome": "t", "formato": {"w": W, "h": H, "fps": 30}, "duracao": 2.0, "cor": "transparent", "camadas": cams})}, {{ alfa: true, escala: 1 }});
  await s.tiro(1.5, {{ formato: 'png' }});
  const r = await s.page.evaluate(() => Object.fromEntries(['cin', 'ade', 'leg', 'cma', 'imp'].map((id) => [id,
    [...document.querySelectorAll(`[data-id="${{id}}"] .mk-leg, [data-id="${{id}}"] .mk-pt-linha`)].map((e) => {{ const b = e.getBoundingClientRect(); return [e.textContent, b.left, b.top, b.right, b.bottom]; }})])));
  console.log(JSON.stringify({{ r, erros: s.erros }})); await s.fechar(); }})().catch((e) => {{ console.error(e); process.exit(1); }});""", encoding="utf-8")
    r = subprocess.run(["node", str(arq)], capture_output=True, text=True, timeout=120, cwd=KIT)
    assert r.returncode == 0, r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert not out["erros"], out["erros"]
    for id_, itens in out["r"].items():
        filas: dict[int, list] = {}
        for t, _x0, _y0, _x1, y1 in itens:
            filas.setdefault(round(y1 / 20), []).append(t.lower())
        textos = [" ".join(v).split() for v in filas.values()]
        assert textos and not any(len(v) == 1 and S.solta(v[0]) for v in textos), (id_, textos)
    assert [t.lower() for t, *_ in out["r"]["cin"]] == ["de um", "temperozinho"]
    assert len(out["r"]["imp"]) == 1                                              # «DE | TEMPEROZINHO» não: uma linha só, menor
    for c in cams[:2]:
        (pg,) = TC.layout_legenda(c)
        for previsto, (t, *real) in zip(TC.posicionar(pg, 0.6), out["r"][c["id"]], strict=True):
            assert max(abs(a - b) for a, b in zip(previsto, real)) <= 12, (c["id"], t, previsto, real)


MISTURA = ("encontra e churrasco Casa Boa carne pra você um temperozinho no Mercado Central de lá, com 49 reais. hoje a melhor costela "
           "do Bairro Novo e linguiça tá aqui").split()


def test_com_a_caixa_alta_do_estilo_o_kit_e_o_motor_quebram_a_linha_no_mesmo_lugar(tmp_path, monkeypatch):
    """A quebra lê a palavra como veio (a maiúscula diz o que é nome), não a caixa alta do estilo: nos três modelos que quebram a
    página inteira, a divisão que `texto_caixas` decide é a que o navegador desenha."""
    pw = pathlib.Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers"))
    if not shutil.which("node") or not pw.is_dir() or not (KIT / "node_modules").exists():
        pytest.skip("sem navegador")
    sorteio, cams = random.Random(11), []
    for n in range(75):
        ws = ["carne", *(sorteio.choice(MISTURA) for _ in range(sorteio.randint(2, 6)))]
        modelo, extra = (("legenda", {"tamanho": 92, "fonte": "bowlby", "porPagina": 9}), ("legenda_adesivo", {"tamanho": 84, "fonte": "bowlby", "inclinar": 0, "porPagina": 9}),
                         ("legenda_cinema", {"tamanho": 64, "fonte": "bowlby", "espaco": "0em", "caixa": "alta", "porPagina": 9}))[n % 3]
        cams.append({"id": f"c{n}", "modelo": modelo, "de": 0.0, "ate": 4.0, "props": {"palavras": [{"p": w, "i": 0.1 + 0.02 * k, "f": 0.12 + 0.02 * k}
                                                                                                    for k, w in enumerate(ws)], "y": 0.5, "semSolta": True, **extra}})
    quebra, previsto = S.linhas, {}

    def espia(textos, mede, larg, forte=False):
        out = quebra(textos, mede, larg)
        if quebra(textos, mede, larg - 3) == out == quebra(textos, mede, larg + 3):   # (a menos de 3 px do limite a fonte do navegador decide)
            previsto[cam["id"]] = [" ".join(textos[a:b]).lower() for a, b in out]
        return out
    monkeypatch.setattr(S, "linhas", espia)
    for cam in cams:
        assert len(TC.layout_legenda(cam)) == 1
    monkeypatch.undo()
    arq = tmp_path / "quebra.cjs"
    arq.write_text(f"""const {{ abrir }} = require({json.dumps(str(KIT / 'ferramentas' / 'comum.cjs'))});
(async () => {{ const s = await abrir({json.dumps({"nome": "t", "formato": {"w": W, "h": H, "fps": 30}, "duracao": 4.0, "cor": "transparent", "camadas": cams})}, {{ alfa: true, escala: 1 }});
  await s.tiro(3.5, {{ formato: 'png' }});
  const r = await s.page.evaluate(() => Object.fromEntries([...document.querySelectorAll('[data-id]')].map((c) => [c.dataset.id, [...c.querySelectorAll('.mk-leg')].map((e) => [e.textContent, e.offsetTop + e.offsetHeight])])));
  console.log(JSON.stringify({{ r, erros: s.erros }})); await s.fechar(); }})().catch((e) => {{ console.error(e); process.exit(1); }});""", encoding="utf-8")
    r = subprocess.run(["node", str(arq)], capture_output=True, text=True, timeout=120, cwd=KIT)
    assert r.returncode == 0, r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert not out["erros"], out["erros"]
    difere = {}
    assert len(previsto) > 60
    for cam in cams:
        if cam["id"] not in previsto:
            continue
        filas: list[list] = []
        for t, pe in out["r"][cam["id"]]:
            if not filas or pe - filas[-1][1] > 20:
                filas.append([[], pe])
            filas[-1][0].append(t.lower())
        real = [" ".join(ws) for ws, _ in filas]
        if real != previsto[cam["id"]]:
            difere[cam["id"], cam["modelo"]] = (previsto[cam["id"]], real)
    assert not difere, difere


# ---------------------------------------------------------------- a altura
FALA_LONGA = ("hoje tem carne boa demais aqui você vai encontrar as melhores ofertas da semana chega cedo "
              "acrescenta mais um poucozinho de tempero bom e leva pra casa agora mesmo")
CHIP = {"id": "chip", "modelo": "chip", "de": 1.0, "ate": 3.4, "props": {"nome": "FULANO", "cargo": "AÇOUGUEIRO", "aba": False}}
LONGE = [0.40, 0.32, 0.20, 0.10]              # x, y, w, h: o rosto do plano aberto (queixo em 0,42)


def test_uma_altura_no_filme_e_a_tarja_de_nome_sobe():
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 4.0), (4.0, 9.0)), motion=[CHIP])
    antes = copy.deepcopy(edl)
    antes["origem"] = {"olhar_legenda": "2212"}
    _encaixar(antes, lambda t: [LONGE])
    assert len({y for _, y in _alturas(antes)}) >= 3                              # o defeito: chip, 1, 2 e 3 linhas, cada um numa altura
    assert "y" not in antes["motion"][0]["props"]
    rel = _encaixar(edl, lambda t: [LONGE])
    assert {y for _, y in _alturas(edl)} == {edl["legendas"]["y"]} and not edl["legendas"].get("y_trechos")
    assert rel["chips_no_alto"] == ["chip"] and edl["motion"][0]["props"]["y"] == 330
    assert _encaixar(edl, lambda t: [LONGE]).get("pulado")                       # e a segunda montagem não mexe em nada

    # com rosto no alto ela fica embaixo (e a legenda desvia só naquele plano)
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 4.0), (4.0, 9.0)), motion=[CHIP])
    rel = _encaixar(edl, lambda t: [[0.1, 0.14, 0.4, 0.2]] if t < 4 else [LONGE])
    assert "chips_no_alto" not in rel and "y" not in edl["motion"][0]["props"]


def test_a_legenda_so_sai_da_altura_no_plano_do_rosto_e_volta_no_corte():
    baixo = [0.30, 0.55, 0.40, 0.22]                                              # plano fechado com o rosto embaixo
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 2.7), (2.7, 5.35), (5.35, 9.0)))
    _encaixar(edl, lambda t: [baixo] if 2.7 <= t < 5.35 else [LONGE])
    y = edl["legendas"]["y"]
    (tr,) = edl["legendas"]["y_trechos"]
    assert tr[:2] == [2.7, 5.35] and abs(tr[2] - y) > 0.05
    fora = [t for t, a in _alturas(edl) if abs(a - y) > 0.006]
    assert fora and all(2.6 <= t < 5.35 for t in fora)


def test_rosto_fantasma_de_um_quadro_so_nao_muda_a_altura():
    fantasma = [0.22, 0.62, 0.10, 0.06]
    visto = []

    def rosto(t):
        if 4.0 < t < 9.0 and not visto:
            visto.append(t)
            return [LONGE, fantasma]
        return [LONGE]
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 4.0), (4.0, 9.0)))
    _encaixar(edl, rosto)
    assert visto and not edl["legendas"].get("y_trechos")
    r = {0.5: [(400, 860, 620, 1060)], 1.0: [(400, 860, 620, 1060), (240, 1190, 330, 1280)], 1.5: [(400, 860, 620, 1060)]}
    assert RO.sem_fantasma(edl, r)[1.0] == r[1.0][:1]
    r[1.5].append((245, 1195, 332, 1282))                                         # duas vezes no mesmo lugar: é gente
    assert RO.sem_fantasma(edl, r) == r


# ---------------------------------------------------------------- a cor do texto de impacto
def _impacto(cor="vermelho", **p):
    return {"id": "imp", "modelo": "palavra_tela", "de": 5.0, "ate": 6.2, "props": {"texto": "PICANHA", "cor": cor, "fonte": "bowlby", **p}}


CARNE, JALECO = (130, 120, 200), (235, 238, 240)                                  # BGR


@pytest.mark.parametrize("fundo", [CARNE, JALECO, (20, 20, 20), (120, 120, 120)])
def test_texto_de_impacto_segue_o_amarelo_da_legenda_em_qualquer_fundo(fundo):
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 9.0),), motion=[_impacto()])
    edl["origem"] = {"paleta_destaque": [AMARELO, "#E5231B"]}
    rel = _encaixar(edl, lambda t: [LONGE], fundo)
    p = edl["motion"][0]["props"]
    assert (p["cor"], p["contorno"]) == (AMARELO, MARINHO)
    assert rel["impacto"][0]["separa"] >= RO.SEPARA_MIN and rel["impacto"][0]["pedida"] == "vermelho"
    assert float(RO.razao_wcag(RO._rgb(p["cor"]), RO._rgb(p["contorno"]))) >= RO.CONTORNO_MIN


def test_vermelho_so_com_contorno_branco_e_so_onde_separa_do_fundo():
    def cor(fundo, de="direcao"):
        edl = _edl(_fala(FALA_LONGA), planos=((0.0, 9.0),), motion=[_impacto()], corChave="vermelho", estilo={"cor_de": de})
        _encaixar(edl, lambda t: [LONGE], fundo)
        return edl["motion"][0]["props"]
    ambar = {"cor": RO.CORES_CHAVE["ambar"], "contorno": MARINHO}
    assert cor(JALECO, "linguagem") == {**_impacto()["props"], **ambar}           # ninguém escolheu o vermelho: vale a cor que lê, a da legenda
    j = cor(JALECO)                                                               # filme de destaque vermelho, roupa clara: contorno branco
    r, g, b = RO._rgb(j["cor"])
    assert j["contorno"] == "#FFFFFF" and r > 150 and g < 40 and b < 40
    assert cor((150, 150, 210)) == {**j, **ambar}                                 # na gordura da carne ele não separa: âmbar, nunca branco


def test_palavra_grande_da_legenda_segue_a_mesma_regra(tmp_path):
    def trecho(fundo, **origem):
        edl = _edl(_fala("chegou picanha* boa"), planos=((0.0, 3.0),), corChave="vermelho", estilo={"cor_de": "direcao"})
        edl["origem"] = origem
        _encaixar(edl, lambda t: [LONGE], fundo)
        return edl["origem"]["texto_rosto"]["destaque"]["trechos"][0][2:]
    cor, cont = trecho((255, 255, 255))
    assert cont == "#FFFFFF" and cor != "#E5231B" and float(RO.razao_wcag(RO._rgb(cor), RO._rgb(cont))) >= RO.CONTORNO_MIN
    assert trecho((150, 150, 210))[0] == RO.CORES_CHAVE["ambar"]                   # onde o vermelho não separa, a outra cor da paleta
    assert trecho((255, 255, 255), olhar_legenda="2212") == ["#E5231B", None]               # filme de antes: como saiu
    # sem medida, o kit faz a mesma conta
    js = (KIT / "kit" / "destaque.js").as_uri()
    kit = _node(f"import {{ destaqueDaPagina as d }} from '{js}'; console.log(JSON.stringify([d({{ semSolta: true }}, 0, 1, '#E5231B'), d({{}}, 0, 1, '#E5231B'),"
                " d({ semSolta: true }, 0, 1, '#FFD23F')].map((x) => [x.cor, x.contorno])));", tmp_path)
    assert kit[0][1] == "#FFFFFF" and np.abs(RO._rgb(kit[0][0]) - RO._rgb(cor)).max() <= 6 and kit[1:] == [["#E5231B", None], [AMARELO, None]]


@pytest.mark.parametrize("legenda", [{"corChave": "vermelho"}, {"corChave": "vermelho", "estilo": {"cor_de": "direcao"}}, {},
                                     {"acervo": {"modelo": "legenda_cinetica", "props": {"corChave": "#7A1010"}}}])
def test_a_palavra_que_vende_nunca_sai_da_cor_da_linha(legenda, tmp_path):
    """23/12 (açougue: 21 páginas marcadas e nenhuma pintada): com o vermelho, que não lê no contorno preto, o kit devolvia a palavra branca."""
    [c] = OV.camadas_legenda(_edl(_fala("chegou o tempero"), **legenda))
    assert [w["p"] for w in c["props"]["palavras"] if w.get("cor")] == ["tempero"]
    js = (KIT / "kit" / "destaque.js").as_uri()
    # a conta do kit (legenda_cinetica.js): a palavra só ganha a cor se ela lê no contorno da linha
    cor, linha, contorno = _node(f"import * as d from '{js}'; const p = {json.dumps(c['props'])}; const v = d.destaqueDaPagina(p, 0, 1, d.corDoNome(p.corChave, '#E5231B')).cor;"
                                 " console.log(JSON.stringify([v, d.contornoPara('#FFFFFF'), d.contornoPara(v)]));", tmp_path)
    assert contorno == linha and cor == RO.CORES_CHAVE["ambar"]


def _cliente(pal, **k):
    edl = _edl(pal, **k)
    edl["origem"] = {"marca": {"dona": "cliente", "nome": "Super Boi"}, "legenda_nomes": ["super", "boi"]}
    return edl


@pytest.mark.parametrize("fala, grande, na_cor", [
    ("aqui no Mercado Super* Boi", None, "Mercado Super Boi"),                     # nome de várias palavras: inteiro, nunca pela metade
    ("chegou Jogou* o tempero", "tempero", ""),                                    # a grande é a que vende, não o verbo
    ("top Jogou* botou", None, ""),                                                # sem pontuação, maiúscula não prova nome
    ("tempero por 49* reais", "49", ""), ("vem pro Super* hoje", "Super", ""),      # preço e marca continuam
])
def test_a_palavra_grande_e_a_que_vende_e_o_nome_nao_parte(fala, grande, na_cor):
    [c] = OV.camadas_legenda(_cliente(_fala(fala)))
    ws = c["props"]["palavras"]
    assert [w["p"] for w in ws if w.get("chave")] == ([grande] if grande else [])
    assert " ".join(w["p"] for w in ws if w.get("cor")) == na_cor
    if fala.startswith("top"):                                                     # troca de voz não é pontuação; a vírgula da transcrição é
        for marca, fica in ((3, []), (1, ["Jogou"])):
            pal = [[*w, 0] for w in _fala(fala)] + [[9.0, 9.3, "tchau", 0, marca]]
            assert [w["p"] for c in OV.camadas_legenda(_cliente(pal)) for w in c["props"]["palavras"] if w.get("chave")] == fica
    velho = _cliente(_fala(fala))
    velho["origem"]["olhar_legenda"] = OV.OLHAR_2212                               # filme de antes: a palavra marcada, como saiu
    assert [w["p"] for w in OV.camadas_legenda(velho)[0]["props"]["palavras"] if w.get("chave")] == [x[2] for x in _fala(fala) if x[3]]


def test_cor_pedida_em_hex_fica_e_o_filme_de_antes_nao_muda():
    edl = _edl(_fala(FALA_LONGA), planos=((0.0, 9.0),), motion=[_impacto("#C6F432")])
    _encaixar(edl, lambda t: [LONGE], CARNE)
    assert edl["motion"][0]["props"]["cor"] == "#C6F432"
    velho = _edl(_fala(FALA_LONGA), planos=((0.0, 9.0),), motion=[_impacto()])
    velho["origem"] = {"texto_rosto": {"algo": "tr5"}}
    _encaixar(velho, lambda t: [LONGE], CARNE)
    assert velho["motion"][0]["props"] == _impacto()["props"]
    # sem detector no disco a cor também sai da família do filme
    cego = _edl(_fala(FALA_LONGA), planos=((0.0, 9.0),), motion=[_impacto()], corChave="ambar")
    assert RO.encaixar(cego, None, None).get("pulado") and cego["motion"][0]["props"]["contorno"] == MARINHO


# ---------------------------------------------------------------- a lista
def _lista(corpo=0.052, x=0.3, y=0.22):
    itens = [("Sal grosso", 4.4), ("Alecrim", 5.3), ("Molho da casa", 5.9)]
    return {"id": "lista", "modelo": "lista_mao", "de": 4.4, "ate": 8.0,
            "props": {"itens": [{"texto": t, "i": i} for t, i in itens], "cor": "#FFFFFF", "corpo": corpo, "x": x, "y": y, "semente": 3}}


PAL_LISTA = _fala("hoje nós temos aqui tempero pra todo churrasco", 1.0, 0.35) + _fala("Salzinho grosso", 4.5) + _fala("ou alecrim", 5.1) \
    + _fala("ou tempero molho da casa", 5.7, 0.25) + _fala("tudo aqui na loja também", 7.4)


def _escrito(edl) -> str:
    return " ".join(w["p"] for c in OV.camadas_legenda(edl) for w in c["props"]["palavras"])


PISO = OV.CINETICA_PISO_TAMANHO / W + 1e-4


def test_a_legenda_nao_repete_a_lista():
    edl = _edl(copy.deepcopy(PAL_LISTA), planos=((0.0, 9.0),), motion=[_lista(PISO)])
    # saem os itens e o «ou» entre dois itens seguidos; o resto da frase fica
    assert _escrito(edl) == "hoje nós temos aqui tempero pra todo churrasco ou tempero tudo aqui na loja também"
    assert len(edl["legendas"]["palavras"]) == len(PAL_LISTA)                     # a fala inteira continua no EDL para a conferência
    assert {round(w[0], 3) for w in PAL_LISTA if w[2] in ("Salzinho", "alecrim", "casa")} <= OV.tempos_ditos_na_tela(edl)
    velho = {**edl, "origem": {"olhar_legenda": "2212"}}
    assert "alecrim" in _escrito(velho)
    # a lista em letra que não se lê (o passo do rosto não rodou: sem detector) não cala nada
    miuda = _edl(copy.deepcopy(PAL_LISTA), planos=((0.0, 9.0),), motion=[_lista(0.052)])
    assert RO.encaixar(miuda, None, None).get("pulado")
    assert _escrito(miuda) == " ".join(w[2] for w in PAL_LISTA)


@pytest.mark.parametrize("fala,itens,escrito", [
    # a negação nunca some, nem com o item escrito na lista
    ("sem taxa, sem juros e sem entrada", "Taxa Juros Entrada", None), ("tem sal grosso não, só chimichurri", "Sal-grosso Chimichurri", None),
    ("tem tudo menos mel e café", "Mel Café", None), ("zero taxa e zero juros", "Taxa Juros", None),
    # outra palavra que só começa igual
    ("as melhores carnes, linguiça e carvão", "Mel Linguiça Carvão", "as melhores carnes,"), ("melhores ofertas", "Mel", None),
    ("salada boa", "Sal", None), ("o caminho certo", "Cama", None),
    # o que não é item fica
    ("temos mel, queijo e café", "Mel Queijo Café", "temos"), ("temos queijinho, pãozinho e limões", "Queijo Pão Limão", "temos"),
    ("temos mel, queijo e café na loja toda", "Mel Queijo Café", "temos e café na loja toda"),
    # tirar deixaria a preposição ou o resto do nome solto
    ("carne com mel", "Mel", None), ("queijo coalho e mel", "Queijo Mel", None)])
def test_a_lista_so_cala_a_palavra_do_item(fala, itens, escrito):
    pal = _fala(fala, 1.0, 0.25)
    nus = [S.nu(w[2])[:3] for w in pal]
    lista = _lista(PISO)
    lista["de"], lista["ate"] = 0.9, 5.0
    lista["props"]["itens"] = [{"texto": t.replace("-", " "), "i": pal[next((k for k, x in enumerate(nus) if x == S.nu(t)[:3]), 0)][0]} for t in itens.split()]
    assert _escrito(_edl(pal, planos=((0.0, 9.0),), motion=[lista])) == (escrito or fala)


def test_lista_cresce_ate_a_letra_da_legenda_ou_sai():
    piso = OV.CINETICA_PISO_TAMANHO / W
    edl = _edl(copy.deepcopy(PAL_LISTA), planos=((0.0, 9.0),), motion=[_lista()])
    _encaixar(edl, lambda t: [[0.40, 0.45, 0.20, 0.10]])
    (m,) = edl["motion"]
    assert m["props"]["corpo"] >= piso - 1e-4 and "alecrim" not in _escrito(edl)
    # rosto grande no alto: em letra de celular ela não cabe; sai com o som dela, e a legenda volta a dizer tudo
    edl = _edl(copy.deepcopy(PAL_LISTA), planos=((0.0, 9.0),), motion=[_lista(x=0.7)])
    edl["sfx"] = [{"t": i["i"], "som": "risco", "g": -13} for i in edl["motion"][0]["props"]["itens"]]
    rel = _encaixar(edl, lambda t: [[0.2, 0.20, 0.55, 0.30]])
    assert edl["motion"] == [] and edl["sfx"] == [] and rel["elementos"] == [{"id": "lista", "como": "saiu"}]
    assert "Salzinho grosso ou alecrim" in _escrito(edl)


# ---------------------------------------------------------------- a concordância
CONCORDANCIA = [
    ("Nós tem tudo aqui na loja", "Nós temos tudo aqui na loja"), ("aqui nós também tem tempero", "aqui nós também temos tempero"),
    ("aqui nós tem tempero pra todo gosto", "aqui nós temos tempero pra todo gosto"), ("tempero da casa, nós tem tudo", "tempero da casa, nós temos tudo"),
    ("e nós vai cortar na hora", "e nós vamos cortar na hora"), ("tá aberto. Nós faz entrega, viu", "tá aberto. Nós fazemos entrega, viu"),
    # outra leitura ou gíria: não muda
    *((x, None) for x in (
        "pra nós tem desconto", "entre nós tem confiança", "nóis tem de tudo", "nós é que temos", "nós, tem de tudo", "nós temos tudo", "ele tem",
        "a gente tem", "com a gente vamos longe", "vem visitar a gente vamos te atender",
        "quem vai atender vocês é o João", "receber vocês é uma alegria", "o que espera vocês é muita oferta", "atendendo vocês faz vinte anos",
        "aqui pra atender vocês tem carne fresca", "servindo vocês tá o nosso time", "quem prepara eles é o mestre", "vocês vai gostar",
        "quem atende nós tem carinho", "atendendo nós tem o João", "o que espera nós tem nome", "quem fez nós foi Deus", "nós é gente boa",
        "mais barato que nós não tem", "igual nós não tem", "você e nós tem história", "vem conhecer nós faz tempo"))]


def test_concordancia_so_na_legenda():
    for dito, escrito in CONCORDANCIA:
        edl = _edl(_fala(dito))
        edl["voz"] = [{"id": "V0", "fonte": "C01", "t0": 0.0, "t1": 3.0, "s0": 0.0, "s1": 3.0}]
        voz, tempos = copy.deepcopy(edl["voz"]), [w[:2] for w in edl["legendas"]["palavras"]]
        notas = OV.arrumar_palavras(edl)
        pal = edl["legendas"]["palavras"]
        assert " ".join(w[2] for w in pal) == (escrito or dito) and bool(notas) == bool(escrito)
        assert edl["voz"] == voz and [w[:2] for w in pal] == tempos                   # o áudio e o tempo não mudam
        assert OV.arrumar_palavras(edl) == []                                         # duas vezes dá o mesmo
    # sem pontuação na transcrição: a maiúscula ou a respirada (0,19 s) antes do «nós» abre a oração, e a página vira ali
    colada = [*_fala("ou tempero da casa"), *_fala("nós tem tudo", 1.34)]
    for pal in (_fala("aqui é o básico Nós tem tudo"), colada):
        edl = _edl(copy.deepcopy(pal))
        OV.arrumar_palavras(edl)
        assert "nós temos tudo" in " ".join(w[2] for w in edl["legendas"]["palavras"]).lower()
        assert any(c["props"]["palavras"][0]["p"].lower().startswith("nós") for c in OV.camadas_legenda(edl)) and OV.arrumar_palavras(edl) == []
    for frase in ("quem atende", "mais barato que", "vem conhecer", "igual"):         # objeto ou comparação: nem com a pausa
        edl = _edl([*(a := _fala(frase)), *_fala("nós tem carinho", a[-1][1] + 0.2)])
        assert OV.arrumar_palavras(edl) == []
    # gaguejo: «É uma É opção», com 0,06 s entre a do meio e a repetida
    edl = _edl([[1.0, 1.06, "É", 0], [1.02, 1.08, "uma", 0], [1.08, 1.14, "É", 0], [1.14, 1.5, "opção", 0]])
    OV.arrumar_palavras(edl)
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["É", "uma", "opção"]
    # a graça do filme (outro texto da tela escreve igual) e o filme de antes ficam
    edl = _edl(_fala("nós vai chegar"), motion=[{"id": "g", "modelo": "rotulo", "de": 5.0, "ate": 6.0, "props": {"titulo": "NÓS VAI, SIM"}}])
    assert OV.arrumar_palavras(edl) == [] and edl["legendas"]["palavras"][1][2] == "vai"
    velho = _edl(_fala("nós tem tudo"))
    velho["origem"] = {"texto_rosto": {"algo": "tr4"}}
    assert OV.arrumar_palavras(velho) == [] and velho["legendas"]["palavras"][1][2] == "tem"


@pytest.mark.parametrize("rosto,dito,como", [((150, 300, 400, 600), False, "direita"), ((300, 100, 800, 700), True, "sai"),
                                             ((300, 100, 800, 700), False, "sai"), ((700, 700, 900, 980), True, "fica")])
def test_etiqueta_nao_fica_na_boca_de_quem_fala(rosto, dito, como):
    """23/12 (açougue): a pessoa chegou perto da câmera e a etiqueta ficou em cima da boca, repetindo a legenda. Passa para a direita; sem
    lugar, sai com o som, diga a fala o mesmo ou não («RECEITA DO …» colada no boné); longe do rosto, nada muda."""
    edl = {"motion": [{"id": "r", "modelo": "rotulo", "de": 1.0, "ate": 3.0,
                       "props": {"titulo": "NOVIDADE", "x": 60, "y": 330, "tam": 56, "fonte": "barlow_cond_black"}}],
           "sfx": [{"t": 1.0, "som": "texto_tela"}], "legendas": {"palavras": [[1.1, 1.5, "novidade" if dito else "outra", 0, 0]]}}
    RO.tirar_rotulo_do_rosto(edl, {1.0: [rosto], 2.0: [rosto]}, 1080, 1920)
    if como == "sai":
        assert not edl["motion"] and not edl["sfx"]
    else:
        assert (edl["motion"][0]["props"]["x"] > 500) is (como == "direita") and len(edl["sfx"]) == 1


def test_etiqueta_que_entra_num_plano_livre_sai_no_corte_antes_do_rosto():
    def rodar(corte):
        edl = {"motion": [{"id": "r", "modelo": "rotulo", "de": 1.0, "ate": 3.0, "props": {"titulo": "NOVIDADE", "x": 60, "y": 330, "tam": 56, "fonte": "barlow_cond_black"}}],
               "sfx": [{"t": 1.0, "som": "texto_tela"}], "planos": [{"id": "P1", "t0": 0.0, "t1": corte}, {"id": "P2", "t0": corte, "t1": 5.0}]}
        RO.tirar_rotulo_do_rosto(edl, {corte - 0.3: [], corte + 0.1: [(300, 100, 800, 700)]}, 1080, 1920)
        return [m["ate"] for m in edl["motion"]]
    assert rodar(2.4) == [2.4] and rodar(1.6) == []
