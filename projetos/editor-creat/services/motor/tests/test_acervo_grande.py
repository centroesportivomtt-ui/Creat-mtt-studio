"""Acervo grande (16/12/2026, decisão do dono: «preciso de um banco de dados bem grande… infinitas possibilidades»).

O gerador (motor/ferramentas/acervo_gerar.py, receitas em acervo_grande.json) passa de 12 para ~60 filtros de cor, de 12 para
~80 texturas (metade das novas também em vídeo de 2 s em laço) e de 9 para 40 estilos de legenda (dados do kit). Estes testes
conferem: contagem por tipo, etiquetas válidas (família, força e uso nos filtros; categoria e mistura nas texturas; fundo nas
legendas), que nenhum filtro do pacote estraga pele (matiz, croma, luz e canal estourado medidos em CIELAB pelo próprio .cube),
que todo estilo novo usa fonte que existe no kit e que o contraste medido passa de 4,5:1 no fundo que ele promete. O teste de
render pula sem node, Playwright ou o gsap do kit."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import numpy as np
import pytest
from motor import biblioteca as B
from motor import config
from motor.ferramentas import acervo_gerar as G

KIT = config.KIT
FONTES = KIT / "assets" / "fonts"
D = G.dados_grande()


@pytest.fixture(scope="module")
def pacote(tmp_path_factory):
    """Filtros e legendas do conjunto grande (LUT 9³ no arquivo; a prova de pele mede sempre no 33³)."""
    saida = tmp_path_factory.mktemp("grande")
    ind = G.gerar(saida, so={"luts", "legendas"}, tamanho_lut=9, conjunto="grande")
    return saida, ind


def _estilos_novos() -> list[tuple[str, dict]]:
    out = []
    for js in sorted((KIT / "estilos" / "legendas").glob("*.json")):
        d = json.loads(js.read_text(encoding="utf-8"))
        if "contraste" in (d.get("ficha") or {}):
            out.append((js.stem, d))
    return out


# ================================================================ contagem por tipo
def test_contagem_por_tipo(pacote):
    saida, ind = pacote
    assert 55 <= len(ind["luts"]) <= 70                                    # ~60 depois da prova de pele
    imagens = len(G.TEXTURAS) + len(D["texturas"])
    videos = len(G.TEXTURAS_VIDEO) + sum(1 for t in D["texturas"] if t.get("video"))
    assert imagens >= 50 and videos >= 25 and videos >= 0.45 * imagens      # metade também em vídeo
    assert len(ind["legendas"]) >= 38 and len(_estilos_novos()) >= 29
    assert G.conferir(saida / "acervo") == []
    rel = json.loads((saida / "relatorio-acervo.json").read_text(encoding="utf-8"))
    assert {f["id"] for f in rel["luts_fora"]} <= set(G.LOOKS)             # só filtro antigo cai na prova de pele
    assert len(G.LOOKS) == 12                                               # o conjunto base da onda 5 não mudou


def test_conjunto_base_continua_com_os_12(tmp_path):
    ind = G.gerar(tmp_path, so={"luts"}, tamanho_lut=3)
    assert len(ind["luts"]) == 12 and ind["versao"] == 5


# ================================================================ etiquetas válidas
def test_etiquetas_dos_filtros(pacote):
    _, ind = pacote
    fam, forca, usos_ok = D["familias_lut"], D["forca_intensidade"], set(D["usos_validos"])
    familias_vistas = set()
    for it in ind["luts"]:
        assert B.ID_OK.match(it["id"]), it["id"]
        assert it["familia"] in fam and it["forca"] in forca, it["id"]
        assert it["usos"] and set(it["usos"]) <= usos_ok, it["id"]
        et = it["etiquetas"]
        assert len(et) <= B.ETIQUETAS_MAX and len(set(et)) == len(et), it["id"]
        assert fam[it["familia"]] in et and it["forca"] in et and set(it["usos"]) <= set(et), it["id"]
        assert it["intensidade"] == forca[it["forca"]]
        assert B.clima_canonico(it["clima"]) == it["clima"], it["id"]
        assert len(it["descricao"]) <= 160 and it["ambiente"].startswith("uso: ")
        familias_vistas.add(it["familia"])
    # as famílias que o dono pediu estão todas no pacote
    assert {"cinema-quente", "teal-laranja-suave", "teal-laranja-forte", "filme-kodak", "filme-fuji", "pb", "noturno-neon", "pastel",
            "documentario", "verao", "varejo-vibrante", "pele-natural"} <= familias_vistas
    pb = [i for i in ind["luts"] if i["familia"] == "pb"]
    assert {i["forca"] for i in pb} >= {"suave", "media", "forte"} and len(pb) >= 4      # P&B em 4 contrastes (ou mais)


def test_etiquetas_das_texturas():
    vistos = set(G.TEXTURAS) | set(G.TEXTURAS_VIDEO)
    for t in D["texturas"]:
        ids = [t["id"]] + ([f"{t['id']}-loop"] if t.get("video") else [])
        for i in ids:
            assert B.ID_OK.match(i) and i not in vistos, i
            vistos.add(i)
        assert t["categoria"] in B.CATEGORIAS_TEXTURA and t["mistura"] in B.MISTURAS, t["id"]
        assert 1 <= len(t["etiquetas"]) <= 10 and len(t["descricao"]) <= 160, t["id"]
        assert len(G._descricao_video(t["descricao"])) <= 160
        assert t["g"] in G.GERADORES
        if t.get("video"):
            assert t["g"] in G._COM_FASE | {"grao", "poeira", "arranhado", "bokeh"}, t["id"]
    pedidos = {"grao", "poeira", "arranhado", "vazamento_luz", "bokeh", "papel"}
    assert {t["categoria"] for t in D["texturas"]} == pedidos
    nomes = " ".join(" ".join(t["etiquetas"]) for t in D["texturas"])
    for palavra in ("vhs", "halacao", "vinheta", "gradiente", "flare", "16mm", "8mm"):
        assert palavra in nomes, palavra


def test_etiquetas_e_ficha_das_legendas_novas():
    for ident, d in _estilos_novos():
        f = d["ficha"]
        assert B.ID_OK.match(ident) and B.clima_canonico(f["clima"]) == f["clima"], ident
        assert f["fundo"] in G.ROTULO_FUNDO and G.ROTULO_FUNDO[f["fundo"]] in f["etiquetas"], ident
        assert len(f["etiquetas"]) <= B.ETIQUETAS_MAX
        out = B.conferir_ficha("legenda", KIT / "estilos" / "legendas" / f"{ident}.json", f)
        assert out["modelo"] == d["modelo"]
        assert "creat" not in json.dumps(d, ensure_ascii=False).lower()          # filme de cliente não mostra a casa


# ================================================================ pele
def test_nenhum_filtro_do_pacote_estraga_pele(pacote):
    _, ind = pacote
    for it in ind["luts"]:
        m = G.medir_pele(G.ler_cube(G.gerar_cube(it["id"], 33)))
        ok, motivo = G.pele_ok(m, it["familia"])
        assert ok, f"{it['id']}: {motivo}"
        assert m["estouro"] == 0 and m["dL_max"] <= G.PELE_LIMITES["dL_max"]


def test_prova_de_pele_pega_filtro_que_estraga():
    """A régua funciona: girar o matiz, saturar demais ou estourar o vermelho reprova."""
    n = 17
    v = np.linspace(0, 1, n)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    x = np.stack([r, g, b], -1)

    def tab(fn):
        return np.clip(fn(x.reshape(-1, 3)), 0, 1).reshape(n, n, n, 3)
    gira = tab(lambda c: c[:, [1, 2, 0]] * 0.5 + c * 0.5)                         # mistura canais: pele vira verde-oliva
    satura = tab(lambda c: G._sat(c, 1.8))
    estoura = tab(lambda c: c * np.array([1.25, 1.0, 0.95]))
    for t, familia in ((gira, "x"), (satura, "x"), (estoura, "x")):
        assert not G.pele_ok(G.medir_pele(t), familia)[0]
    assert G.pele_ok(G.medir_pele(tab(lambda c: c)), "x")[0]                       # identidade passa


def test_varejo_nao_estoura_vermelho():
    """Vermelho de oferta (#E5231B, tomate, carne) fica vivo e com o mesmo matiz, sem chapar canal nem perder degradê."""
    vermelhos = np.array([[0.9, 0.14, 0.11], [0.78, 0.1, 0.08], [0.95, 0.3, 0.25], [0.62, 0.05, 0.05], [0.85, 0.2, 0.15]])
    rampa = np.concatenate([vermelhos * k for k in (0.6, 0.8, 1.0)], 0)
    varejo = [t["id"] for t in D["luts"] if t["familia"] == "varejo-vibrante"]
    assert len(varejo) >= 4
    for ident in varejo:
        y = G.aplicar_tabela(G.ler_cube(G.gerar_cube(ident, 33)), rampa)
        assert (y >= 0.998).sum() == 0, ident                                        # nenhum canal no teto
        a, c = G.lab(rampa), G.lab(y)
        dh = np.abs((np.degrees(np.arctan2(c[:, 2], c[:, 1]) - np.arctan2(a[:, 2], a[:, 1])) + 180) % 360 - 180)
        assert dh.max() < 8, ident
        # o degradê de cada vermelho continua degradê (60% < 80% < 100% no canal vermelho e na luz)
        assert np.all(y[:5, 0] < y[5:10, 0]) and np.all(y[5:10, 0] < y[10:, 0]), ident
        assert np.all(c[:5, 0] < c[5:10, 0]) and np.all(c[5:10, 0] < c[10:, 0]), ident


def test_filtros_novos_sao_distintos_e_validos(tmp_path):
    amostra = np.array([[0.5, 0.5, 0.5], [0.85, 0.62, 0.5], [0.2, 0.4, 0.7], [0.9, 0.2, 0.15], [0.1, 0.1, 0.12]])
    vistos = {}
    for ident in list(G.LOOKS) + list(G.LOOKS_GRANDE):
        chave = tuple(np.round(G.funcao_do_look(ident)(amostra) * 255).astype(int).ravel())
        assert chave not in vistos, f"{ident} repete {vistos.get(chave)}"
        vistos[chave] = ident
    arq = tmp_path / "x.cube"
    arq.write_text(G.gerar_cube("varejo-vibrante", 9))
    assert B.conferir_lut(arq) == {"lut_dim": 3, "lut_tamanho": 9}
    assert G.gerar_cube("varejo-vibrante", 9) == arq.read_text()                   # determinístico


# ================================================================ legendas: fonte e contraste
def _faces() -> dict[str, set[str]]:
    """{família: {arquivos}} das @font-face do tokens.css do kit."""
    css = (KIT / "kit" / "tokens.css").read_text(encoding="utf-8")
    out: dict[str, set[str]] = {}
    for fam, arq in re.findall(r'@font-face\s*\{\s*font-family:\s*"([^"]+)";[^}]*?url\("\.\./assets/fonts/([^"]+)"\)', css):
        out.setdefault(fam, set()).add(arq)
    return out


def test_estilos_novos_usam_fonte_que_existe_no_kit():
    faces = _faces()
    assert faces, "tokens.css sem @font-face?"
    for ident, d in _estilos_novos():
        tip = d["ficha"]["tipografia"]
        if d["props"].get("fonte"):                    # 22/12: estilo com fonte própria carrega pelo manifesto, não pelo tokens.css
            man = json.loads((FONTES / "fontes.json").read_text(encoding="utf-8"))["cortes"]
            cortes = [man[d["props"][k]] for k in ("fonte", "fonteChave") if d["props"].get(k)]
            assert {c["arquivo"] for c in cortes} == set(tip["arquivos"]) and tip["familia"] == cortes[0]["familia"], ident
            assert all((FONTES / a).is_file() for a in tip["arquivos"]), ident
            continue
        js = (KIT / "kit" / "modelos" / f"{d['modelo']}.js").read_text(encoding="utf-8")
        pares = [(tip["familia"], tip["arquivos"])] + ([(tip["chave_familia"], tip["chave_arquivos"])] if "chave_familia" in tip else [])
        for fam, arqs in pares:
            for arq in arqs:
                assert (FONTES / arq).is_file(), f"{ident}: {arq} não está em assets/fonts"
                assert arq in faces.get(fam, set()), f"{ident}: {fam} não aponta para {arq} no tokens.css"
            # o modelo pede essa família de verdade (a legenda clássica pede pela classe mk-display, que é Anton)
            usa = fam in js or (fam == "Anton" and "mk-display" in js and '--mk-display: "Anton"' in (KIT / "kit" / "tokens.css").read_text())
            assert usa or (fam == "Instrument Serif" and "revelacao_comum" in js), f"{ident}: {d['modelo']} não usa {fam}"
        if d["modelo"] == "legenda_cinema":
            assert tip["arquivos"] == ["Inter-Light.otf" if d["props"].get("peso", 400) == 300 else "Inter-Regular.otf"]


def test_estilos_novos_com_contraste_de_45_no_fundo_que_prometem():
    novos = _estilos_novos()
    por_fundo = {"qualquer": 0, "claro": 0, "escuro": 0}
    for ident, d in novos:
        f, c = d["ficha"], d["ficha"]["contraste"]
        assert c["minimo"] == 4.5 and c["fundo_claro"] == G.FUNDO_CLARO and c["fundo_escuro"] == G.FUNDO_ESCURO
        assert G.fundo_do_estilo(c) == f["fundo"], ident
        if f["fundo"] in ("qualquer", "claro"):
            assert c["claro"] >= 4.5, ident
        if f["fundo"] in ("qualquer", "escuro"):
            assert c["escuro"] >= 4.5, ident
        por_fundo[f["fundo"]] += 1
    # pedido do dono: contraste >= 4,5:1 também em fundo claro. Com o contorno de leitura da onda 7 nos modelos (16/12), quase
    # todos leem nos dois fundos; o que só lê no escuro fica marcado "fundo escuro" para o diretor não pôr em cena clara
    assert por_fundo["qualquer"] >= 20
    assert sum(1 for _i, d in novos if d["ficha"]["contraste"]["claro"] >= 4.5) >= 0.9 * len(novos)
    # a régua do contraste é a WCAG: branco no preto 21:1, cinza #767676 no branco ~4,5:1
    assert round(G.contraste_wcag(_rgb("#FFFFFF"), _rgb("#000000")), 1) == 21.0
    assert 4.4 < G.contraste_wcag(_rgb("#767676"), _rgb("#FFFFFF")) < 4.6


def _rgb(h: str) -> list[float]:
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def test_contraste_no_quadro_le_contorno_e_ignora_fundo():
    """Branco com contorno escuro grosso passa no fundo claro; branco sem contorno, não; cor igual ao fundo vale 0."""
    import cv2
    img = np.full((200, 400, 3), 240, np.uint8)
    cv2.putText(img, "VALE", (20, 140), cv2.FONT_HERSHEY_SIMPLEX, 4, (20, 20, 20), 22, cv2.LINE_AA)
    cv2.putText(img, "VALE", (20, 140), cv2.FONT_HERSHEY_SIMPLEX, 4, (255, 255, 255), 8, cv2.LINE_AA)
    assert G.contraste_no_quadro(img, {"comum": "#FFFFFF"}, "#F0F0F0")["comum"] > 4.5
    sem = np.full((200, 400, 3), 240, np.uint8)
    cv2.putText(sem, "VALE", (20, 140), cv2.FONT_HERSHEY_SIMPLEX, 4, (255, 255, 255), 8, cv2.LINE_AA)
    assert (G.contraste_no_quadro(sem, {"comum": "#FFFFFF"}, "#F0F0F0")["comum"] or 0) < 4.5
    assert G.contraste_no_quadro(sem, {"x": "#F2F2F2"}, "#F0F0F0")["x"] == 0.0


def _sem_chromium():
    if not shutil.which("node"):
        return "sem node"
    if not (KIT / "node_modules" / "gsap").exists():
        return "kit sem node_modules (npm ci --omit=dev em packages/kit)"
    return None


def test_contraste_gravado_bate_com_o_render_do_kit(tmp_path):
    """O número gravado na ficha é medido de verdade: refaz a medida de 3 estilos (um de cada fundo) no Chromium do kit."""
    motivo = _sem_chromium()
    if motivo:
        pytest.skip(motivo)
    novos = dict(_estilos_novos())
    alvo = []
    for fundo in ("qualquer", "claro", "escuro"):
        ident = next(i for i, d in novos.items() if d["ficha"]["fundo"] == fundo)
        alvo.append({"id": ident, "modelo": novos[ident]["modelo"], "props": novos[ident]["props"]})
    try:
        m = G.medir_contraste_legendas(alvo, tmp_path)
    except RuntimeError as e:
        if "playwright" in str(e).lower():
            pytest.skip("sem playwright")
        raise
    for e in alvo:
        gravado = novos[e["id"]]["ficha"]["contraste"]
        for fundo in ("claro", "escuro"):
            assert m[e["id"]][fundo] == pytest.approx(gravado[fundo], rel=0.15, abs=0.3), (e["id"], fundo)
        assert not m[e["id"]]["erros"]


# ================================================================ texturas
def test_texturas_novas_1080x1920_com_ficha_e_mesmos_bytes(tmp_path):
    for ident in ("vhs-ruido", "vinheta-media", "flare-anamorfico-azul", "papel-amassado", "grao-fino-colorido"):
        k, t = next((k, t) for k, t in enumerate(D["texturas"]) if t["id"] == ident)
        a, b = tmp_path / f"{ident}-a.png", tmp_path / f"{ident}-b.png"
        G._png(G.GERADORES[t["g"]](np.random.default_rng(2600 + k), **t["p"]), a)
        G._png(G.GERADORES[t["g"]](np.random.default_rng(2600 + k), **t["p"]), b)
        assert a.read_bytes() == b.read_bytes(), ident
        f = B.conferir_ficha("textura", a, {k2: t[k2] for k2 in ("categoria", "mistura", "etiquetas", "descricao")})
        assert (f["largura"], f["altura"], f["midia"]) == (1080, 1920, "imagem")


def _quadros_cinza(arq, n=48):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-vf", "scale=135:240,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, 240, 135).astype(float)


def test_textura_em_video_tem_2s_e_emenda_o_laco(tmp_path):
    k, t = next((k, t) for k, t in enumerate(D["texturas"]) if t["id"] == "vazamento-azul")
    arq = tmp_path / "vazamento-azul-loop.mp4"
    G.gerar_video_grande(t, arq, 7100 + k)
    f = B.conferir_ficha("textura", arq, {"categoria": t["categoria"], "mistura": t["mistura"], "etiquetas": t["etiquetas"]})
    assert f["midia"] == "video" and (f["largura"], f["altura"]) == (1080, 1920) and 1.9 <= f["dur"] <= 2.1
    q = _quadros_cinza(arq)
    assert len(q) == 48
    passo = np.mean([np.abs(q[i + 1] - q[i]).mean() for i in range(47)])
    emenda = np.abs(q[0] - q[-1]).mean()
    assert passo > 0.05 and emenda < 2.5 * passo                                      # o último quadro emenda no primeiro
