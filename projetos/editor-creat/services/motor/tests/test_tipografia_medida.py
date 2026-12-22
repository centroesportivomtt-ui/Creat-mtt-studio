"""A caixa prevista em Python (texto_caixas) contra o que o Chromium do kit desenha (22/12/2026): erro de largura até 3%.

Por quê: com a medida errada a legenda cobre o rosto sem ninguém saber. Três provas no navegador, com as fontes do repositório:
a largura de cada corte, a caixa da página de um estilo de cada modelo e a caixa dos grafismos com par tipográfico. E a cena sem
`fonte` não lê o manifesto nem carrega fonte nova.
"""
import json
import subprocess

import pytest

from motor import config
from motor.etapas import tipografia as T
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import texto_caixas as TC

KIT = config.KIT
ERRO_MAX = 0.03
if not (KIT / "node_modules" / "gsap").exists():
    pytest.skip("kit sem node_modules (npm ci --omit=dev em packages/kit)", allow_module_level=True)

JS = r"""
const { abrir } = require("./ferramentas/comum.cjs");
(async () => {
  const e = JSON.parse(require("fs").readFileSync(0, "utf8"));
  const s = await abrir(e.comp, { alfa: true });
  const out = { quadros: [], familias: [], larguras: [], erros: [] };
  for (const [t, sel] of e.tempos) {
    await s.tiro(t);
    out.quadros.push(await s.page.evaluate((sel) => [...document.querySelectorAll(sel)].filter((x) => x.offsetParent !== null && getComputedStyle(x).opacity !== "0")
      .map((x) => { const b = x.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }), sel));
  }
  out.familias = await s.page.evaluate(() => [...document.fonts].map((f) => f.family.replace(/["']/g, "")).filter((f) => f.startsWith("mk-")));
  if (e.textos) out.larguras = await s.page.evaluate(async (e) => {
    const m = await import("/kit/fontes.js"), sp = document.createElement("span"), r = [];
    sp.style.cssText = "position:absolute;white-space:pre"; document.body.appendChild(sp);
    for (const c of e.cortes) for (const [t, px] of e.textos) {
      sp.style.font = m.fonteCss(m.corte(c), px); sp.style.fontVariantLigatures = "none"; sp.textContent = t;
      r.push([c, t, px, sp.getBoundingClientRect().width]);
    }
    return r;
  }, e);
  out.erros = s.erros;
  await s.fechar();
  console.log(JSON.stringify(out));
})().catch((x) => { console.error(x); process.exit(1); });
"""


def _kit(entrada: dict) -> dict:
    r = subprocess.run(["node", "-e", JS], input=json.dumps(entrada), cwd=str(KIT), capture_output=True, text=True, timeout=240)
    if r.returncode != 0 and "não encontrado" in r.stderr:
        pytest.skip("sem playwright")
    assert r.returncode == 0, r.stderr[-800:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["erros"] == []
    return out


def _comp(camadas: list, dur: float) -> dict:
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": dur, "camadas": camadas}


def _uniao(rs):
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))


def test_largura_de_todo_corte_contra_o_chromium():
    cs = list(TC.cortes())
    cams = [{"id": f"r{i}", "modelo": "rotulo", "de": 0, "ate": 1, "props": {"titulo": "x", "fonte": c}} for i, c in enumerate(cs)]
    out = _kit({"comp": _comp(cams, 1), "tempos": [], "cortes": cs,
                "textos": [["CHURRASQUINHO", 100], ["R$ 34,99 O KG", 100], ["Chega pra cá, irmão", 60], ["você é VIP", 240], ["AVATAR", 300]]})
    assert len(out["larguras"]) == len(cs) * 5
    ruins = [(c, t, px, round(TC.largura(t, c, px) / w - 1, 4)) for c, t, px, w in out["larguras"] if abs(TC.largura(t, c, px) / w - 1) > ERRO_MAX]
    assert ruins == []


def test_caixa_da_pagina_contra_o_render():
    """Dois estilos de cada modelo, pelo caminho do filme (EDL -> overlay -> kit): a caixa prevista é a desenhada."""
    ids = ("classica-lilita-balcao", "classica-unbounded-estreia", "adesivo-marcador-cartaz", "adesivo-nunito-clinica",
           "cinetica-oleo-caseiro", "cinetica-archivo-alerta", "cinema-gloock-prato", "cinema-teko-atleta")
    cams, tempos, previstas = [], [], []
    for n, ident in enumerate(ids):
        d = json.loads((KIT / "estilos" / "legendas" / f"{ident}.json").read_text(encoding="utf-8"))
        ini = n * 3.0
        pal = [[ini + 0.1 + k * 0.3, ini + 0.35 + k * 0.3, t, e] for k, (t, e) in enumerate([("Churrasquinho", 0), ("R$", 0), ("34,99", 1)])]
        props = {k: v for k, v in d["props"].items() if k != "y"}
        edl = {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 60.0, "motion": [],
               "legendas": {"modelo": d["modelo"], "y": 0.6, "palavras": pal, "acervo": {"id": ident, "modelo": d["modelo"], "props": props}}}
        for c in OV.camadas_legenda(edl):
            c["ate"] = min(c["ate"], ini + 2.0)
            cams.append({**c, "id": f"{ident}-{len(cams)}"})
            pg = TC.layout_legenda(c)[-1]
            tempos.append([round(min(c["ate"], pg["ate"]) - 0.2, 3), f'[data-id="{ident}-{len(cams) - 1}"] .mk-leg'])
            previstas.append((ident, d["modelo"], _uniao(TC.posicionar(pg, c["props"]["y"]))))
    out = _kit({"comp": _comp(cams, 60), "tempos": tempos})
    for (ident, modelo, p), q in zip(previstas, out["quadros"]):
        assert q, ident
        r = _uniao(q)
        larg = r[2] - r[0]
        assert abs((p[2] - p[0]) / larg - 1) <= ERRO_MAX and abs(p[0] - r[0]) <= ERRO_MAX * larg, (ident, p, r)
        if modelo != "legenda_cinema":                            # na cinema o DOM é a linha inteira e a previsão é a tinta
            assert abs(p[1] - r[1]) <= 6 and abs(p[3] - r[3]) <= 6, (ident, p, r)


def test_caixa_dos_grafismos_com_par():
    cams, sels = [], {"rotulo": ".mk-chip", "palavra_tela": ".mk-pt-linha", "palavra_cores": ".mk-pcor-linha", "gancho": ".mk-display"}
    base = [("rotulo", {"titulo": "PERU SADIA TEMPERADO", "x": 60, "y": 400}), ("palavra_tela", {"texto": "R$ 34,99 O KG"}),
            ("palavra_cores", {"texto": "macia"}), ("gancho", {"linhas": ["CHEGA PRA CÁ", "*IRMÃO*"], "cantos": False})]
    for par in ("humor_de_balcao", "encarte_de_atacado", "vitrine_de_moda"):
        edl = {"motion": [{"id": f"{par}{k}", "modelo": m, "de": 0, "ate": 0, "props": json.loads(json.dumps(p))} for k, (m, p) in enumerate(base)]}
        T.aplicar_no_edl({"tipografia": {"par": par}}, edl)
        for m in edl["motion"]:
            m["de"], m["ate"] = len(cams) * 1.5, len(cams) * 1.5 + 1.4
            cams.append(m)
    out = _kit({"comp": _comp(cams, len(cams) * 1.5), "tempos": [[m["de"] + 0.9, f'[data-id="{m["id"]}"] {sels[m["modelo"]]}'] for m in cams]})
    for m, q in zip(cams, out["quadros"]):
        r, p = _uniao(q), TC.caixa_camada(m)
        folga = 2 * TC.GANCHO_FOLGA if m["modelo"] == "gancho" else 0
        assert abs((p[2] - p[0] - folga) / (r[2] - r[0]) - 1) <= ERRO_MAX, (m["id"], m["modelo"], p, r)
        if m["modelo"] in ("gancho", "palavra_tela", "rotulo"):   # e a altura: o vão entre linhas já conta til e contorno
            assert abs((p[3] - p[1] - folga) - (r[3] - r[1])) <= 6, (m["id"], m["modelo"], p, r)


def test_cena_sem_fonte_nao_carrega_corte_nenhum():
    cams = [{"id": "a", "modelo": "palavra_tela", "de": 0, "ate": 1, "props": {"texto": "MACIA"}},
            {"id": "b", "modelo": "legenda", "de": 0, "ate": 1, "props": {"palavras": [{"p": "oi", "i": 0.1, "f": 0.5}], "cor": "#FF0000", "inclinar": 4}}]
    out = _kit({"comp": _comp(cams, 1), "tempos": [[0.5, ".mk-leg"]]})
    assert out["familias"] == []
    # corte que não existe no kit: desenha com a fonte de sempre, sem erro
    cams[0]["props"]["fonte"] = "nao_existe"
    assert _kit({"comp": _comp(cams, 1), "tempos": [[0.5, ".mk-pt-linha"]]})["quadros"][0]
