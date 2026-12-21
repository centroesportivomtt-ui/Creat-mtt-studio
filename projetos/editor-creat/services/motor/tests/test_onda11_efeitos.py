"""Onda 11, frente A1: efeitos-assinatura (janela que vira tela, palavras que saem do microfone ou entram no fone, título atrás
da pessoa). Material sintético: quadro com retângulo claro (a janela), fundo texturizado que anda (câmera), ponto que se move.
Sem modelo e sem rede."""
import copy
import subprocess

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas.montagem import efeitos as EFE

W, H, FPS = 270, 480, 30


def _textura(w, h, semente=3):
    rng = np.random.default_rng(semente)
    base = rng.integers(20, 110, size=(h // 6 + 2, w // 6 + 2, 3)).astype(np.uint8)
    import cv2
    t = cv2.resize(base, (w, h), interpolation=cv2.INTER_NEAREST)
    return cv2.GaussianBlur(t, (3, 3), 0)


def _quadro_janela(dx=0.0, dy=0.0, rect=(0.2, 0.12, 0.8, 0.42), w=W, h=H):
    """Parede texturizada (escura) com uma janela clara; tudo deslocado por (dx, dy) px (câmera andando)."""
    import cv2
    grande = _textura(w + 80, h + 80)
    x0, y0, x1, y1 = (int(rect[0] * w) + 40, int(rect[1] * h) + 40, int(rect[2] * w) + 40, int(rect[3] * h) + 40)
    grande[y0:y1, x0:x1] = (235, 235, 240)
    M = np.float32([[1, 0, dx - 40], [0, 1, dy - 40]])
    return cv2.warpAffine(grande, M, (w, h), borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- funções puras
def test_ordenar_quad_e_area():
    q = EFE.ordenar_quad([[10, 50], [100, 10], [10, 10], [100, 50]])
    assert q.tolist() == [[10, 10], [100, 10], [100, 50], [10, 50]]
    assert EFE.area_quad(q) == pytest.approx(90 * 40)
    assert EFE.quad_valido(q, 200, 200)
    assert not EFE.quad_valido(np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32), 200, 200)     # pequeno demais


def test_detectar_janela_acha_o_retangulo_claro():
    fr = _quadro_janela()
    q = EFE.detectar_janela(fr)
    assert q is not None
    esperado = np.array([[0.2 * W, 0.12 * H], [0.8 * W, 0.12 * H], [0.8 * W, 0.42 * H], [0.2 * W, 0.42 * H]])
    assert np.abs(q - esperado).max() < 0.03 * H, q


def test_detectar_janela_sem_janela_devolve_none():
    assert EFE.detectar_janela(_textura(W, H)) is None


def test_detectar_janela_com_pessoa_na_frente_junta_as_duas_metades():
    fr = _quadro_janela()
    fr[int(0.25 * H):, int(0.42 * W):int(0.58 * W)] = (40, 40, 200)     # a pessoa corta a janela ao meio
    masc = np.zeros((H, W), np.float32)
    masc[int(0.25 * H):, int(0.42 * W):int(0.58 * W)] = 1.0
    q = EFE.detectar_janela(fr, masc)
    assert q is not None
    assert q[0][0] < 0.25 * W and q[1][0] > 0.75 * W                     # as duas metades viraram uma janela só


def test_rastrear_quad_camera_parada_nao_treme():
    quadros = [_quadro_janela() for _ in range(12)]
    q0 = EFE.quad_px([[0.2, 0.12], [0.8, 0.12], [0.8, 0.42], [0.2, 0.42]], W, H)
    caminho, info = EFE.rastrear_quad(quadros, q0)
    assert len(caminho) == 12
    assert max(float(np.abs(c - q0).max()) for c in caminho) < 0.01
    assert info["parados"] >= 10


def test_rastrear_quad_segue_a_camera_que_anda():
    passo = 3.0                                                          # px por quadro, para a direita e um pouco para baixo
    quadros = [_quadro_janela(dx=passo * i, dy=1.0 * i) for i in range(15)]
    q0 = EFE.quad_px([[0.2, 0.12], [0.8, 0.12], [0.8, 0.42], [0.2, 0.42]], W, H)
    caminho, info = EFE.rastrear_quad(quadros, q0)
    desl = (caminho[-1] - q0).mean(0)
    assert desl[0] == pytest.approx(passo * 14, abs=4.0), (desl, info)
    assert desl[1] == pytest.approx(14.0, abs=4.0), (desl, info)


def test_rastrear_ponto_que_se_move():
    quadros = [_quadro_janela(dx=-2.0 * i, dy=2.5 * i) for i in range(12)]
    p0 = np.array([0.5 * W, 0.7 * H])
    caminho, info = EFE.rastrear_ponto(quadros, p0)
    d = caminho[-1] - p0
    assert d[0] == pytest.approx(-22.0, abs=4.0) and d[1] == pytest.approx(27.5, abs=4.0), (d, info)
    parado, inf2 = EFE.rastrear_ponto([_quadro_janela()] * 8, p0)
    assert float(np.abs(np.asarray(parado) - p0).max()) < 0.01


def test_aplicar_janela_poe_o_conteudo_so_dentro():
    fr = _quadro_janela()
    conteudo = np.zeros((90, 160, 3), np.uint8)
    conteudo[:] = (30, 200, 30)                                         # verde
    q = EFE.quad_px([[0.2, 0.12], [0.8, 0.12], [0.8, 0.42], [0.2, 0.42]], W, H)
    out, m = EFE.aplicar_janela(fr, conteudo, q, brilho=0.0, reflexo=0.0)
    cx, cy = int(0.5 * W), int(0.27 * H)
    assert out[cy, cx][1] > 180 and out[cy, cx][0] < 60                  # tela verde no meio da janela
    assert np.array_equal(out[int(0.8 * H), 5], fr[int(0.8 * H), 5])     # longe da janela, nada muda
    assert m[cy, cx] > 0.99 and m[int(0.8 * H), 5] == 0
    out2, _ = EFE.aplicar_janela(fr, conteudo, q)                       # com halo e reflexo: a parede perto acende um pouco
    y_halo = int(0.45 * H)
    assert int(out2[y_halo, cx].sum()) > int(fr[y_halo, cx].sum())


def test_texto_objeto_sai_do_ponto_e_vira_titulo():
    fr = np.zeros((H, W, 3), np.uint8)
    e = {"id": "e", "tipo": "texto_objeto", "de": 0.0, "ate": 2.6, "texto": "VIRA FILME", "sentido": "sai",
         "destino": [0.5, 0.2], "tamanho": 0.08}
    ponto = (0.5 * W, 0.6 * H)
    inicio = EFE.desenhar_texto_objeto(fr.copy(), e, 0.18, ponto)
    perto = inicio[int(0.5 * H):int(0.7 * H)].astype(int).sum()
    longe = inicio[:int(0.3 * H)].astype(int).sum()
    assert perto > 0 and perto > longe                                  # no começo, a palavra está saindo do ponto
    meio = EFE.desenhar_texto_objeto(fr.copy(), e, 1.8, ponto)
    assert meio[int(0.12 * H):int(0.28 * H)].max() > 200                # depois, o título está no destino
    fim = EFE.desenhar_texto_objeto(fr.copy(), e, 2.6, ponto)
    assert fim.max() < 30                                               # e some no fim do efeito


def test_texto_objeto_entra_no_ponto_e_some():
    fr = np.zeros((H, W, 3), np.uint8)
    e = {"id": "e", "tipo": "texto_objeto", "de": 0.0, "ate": 2.4, "texto": "OUVI ISSO", "sentido": "entra",
         "destino": [0.5, 0.16], "tamanho": 0.08}
    ponto = (0.3 * W, 0.35 * H)
    comeco = EFE.desenhar_texto_objeto(fr.copy(), e, 0.2, ponto)
    assert comeco[:int(0.25 * H)].max() > 200                           # as palavras aparecem no lugar delas
    depois = EFE.desenhar_texto_objeto(fr.copy(), e, 2.39, ponto)
    assert depois[:int(0.25 * H)].max() < 60                            # e já entraram no fone


def test_ancora_do_rosto_lado_do_quadro():
    # YuNet: x, y, w, h, olho direito (da pessoa = esquerda do quadro), olho esquerdo, nariz, boca d, boca e, nota
    face = [100, 100, 80, 100, 120, 140, 160, 140, 140, 165, 125, 185, 155, 185, 0.9]
    ex, ey = EFE.ancora_do_rosto(face, "orelha_esq")
    dx, dy = EFE.ancora_do_rosto(face, "orelha_dir")
    bx, by = EFE.ancora_do_rosto(face, "boca")
    assert ex < 100 < 180 < dx and 140 < ey < 165 and 140 < dy < 165
    assert bx == pytest.approx(140) and by > 185


def test_achar_ancora_sem_detector_usa_posicao_padrao_e_avisa():
    fr = np.zeros((H, W, 3), np.uint8)
    p, dec = EFE.achar_ancora(fr, {"ancora": "boca"}, None)
    assert "padrão" in dec and p[0] == pytest.approx(0.5 * W)
    p2, dec2 = EFE.achar_ancora(fr, {"ancora": "ponto", "ponto": [0.25, 0.75]}, None)
    assert dec2 == "ponto da direção" and p2.tolist() == [0.25 * W, 0.75 * H]


def test_plano_da_janela_e_problemas():
    e = {"id": "ef1", "tipo": "janela_tela", "de": 1.0, "ate": 4.0, "plano": "P1",
         "conteudo": {"momento": "M01.2", "fonte": "b", "s0": 3.0, "cor": "loja"}}
    q = EFE.plano_da_janela(e)
    assert q == {"fonte": "b", "s0": 3.0, "cor": "loja", "vel": 1.0, "id": "ef1~janela", "t0": 1.0, "t1": 4.0}
    assert EFE.plano_da_janela({"id": "x", "tipo": "texto_objeto", "de": 0, "ate": 1}) is None
    edl = {"duracao": 5.0, "planos": [{"id": "P1", "t0": 0.0, "t1": 5.0}], "fontes": {"a": {}}, "efeitos": [e]}
    assert any("fonte 'b'" in x for x in EFE.problemas(edl))
    edl["fontes"]["b"] = {}
    assert EFE.problemas(edl) == []
    edl["efeitos"] = [dict(e, ate=9.0)]
    assert any("fora do filme" in x for x in EFE.problemas(edl))


def test_planos_renderiza_o_conteudo_da_janela_como_plano():
    from motor.etapas.montagem import planos as PL
    e = {"id": "ef1", "tipo": "janela_tela", "de": 1.0, "ate": 4.0, "plano": "P1", "conteudo": {"fonte": "b", "s0": 3.0}}
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "planos": [{"id": "P1", "t0": 0.0, "t1": 5.0, "fonte": "a", "s0": 0.0}],
           "efeitos": [e]}
    vistos = []

    class F:
        def video(self, f):
            vistos.append(f)
            raise RuntimeError("para aqui")
    with pytest.raises(RuntimeError):
        PL._a_fazer(edl, F(), __import__("pathlib").Path("/tmp/nao_existe_cache"), tocar=False)
    assert vistos == ["a"]                                              # o 1o da lista é o plano; o conteúdo vem depois
    # a lista que o _a_fazer monta: plano + conteúdo da janela
    lista = [p for p in edl["planos"]] + [EFE.plano_da_janela(e)]
    assert [p["id"] for p in lista] == ["P1", "ef1~janela"]


# ---------------------------------------------------------------- a composição executa de verdade
def _video(tmp_path, nome, quadros):
    arq = tmp_path / nome
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", str(arq)], stdin=subprocess.PIPE)
    for q in quadros:
        p.stdin.write(q.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return str(arq)


def _ler(arq):
    import cv2
    cap = cv2.VideoCapture(str(arq))
    out = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        out.append(fr)
    cap.release()
    return out


def test_compor_janela_vira_tela_rastreada_e_texto_sai_do_ponto(tmp_path):
    from motor.etapas.montagem.comp import compor
    n = 45
    arq_a = _video(tmp_path, "a.mp4", [_quadro_janela(dx=1.5 * i) for i in range(n)])       # a câmera anda devagar
    verde = np.zeros((H, W, 3), np.uint8)
    verde[:] = (30, 200, 30)
    arq_c = _video(tmp_path, "c.mp4", [verde] * 30)
    efeitos = [
        {"id": "ef_B1_0", "tipo": "janela_tela", "de": 0.2, "ate": 1.2, "plano": "P1", "rastrear": True, "quad": None,
         "brilho": 0.0, "reflexo": 0.0, "conteudo": {"fonte": "c", "s0": 0.0}},
        {"id": "ef_B1_1", "tipo": "texto_objeto", "de": 0.0, "ate": 1.5, "plano": "P1", "texto": "VIRA FILME",
         "sentido": "sai", "ancora": "ponto", "ponto": [0.5, 0.8], "destino": [0.5, 0.62]},
    ]
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.5, "fx": [], "efeitos": efeitos,
           "planos": [{"id": "P1", "t0": 0.0, "t1": 1.5, "fonte": "a", "s0": 0.0}]}
    res = {"P1": {"arquivo": arq_a}, "ef_B1_0~janela": {"arquivo": arq_c}}
    r = compor(edl, res, None, None, tmp_path / "f.mp4", crf=10, partes=1)
    rel = {x["id"]: x for x in r["efeitos"]}
    assert rel["ef_B1_0"]["feito"] and rel["ef_B1_0"]["quadros"] == 30 and "sozinha" in rel["ef_B1_0"]["regiao"]
    assert rel["ef_B1_0"]["rastreio"]["andou_px"] > 20                  # acompanhou a câmera (1,5 px/quadro em 30 quadros)
    assert rel["ef_B1_1"]["feito"] and rel["ef_B1_1"]["ancora"] == "ponto da direção"
    fr = _ler(tmp_path / "f.mp4")
    assert len(fr) == 45
    # antes do efeito: a janela clara; durante: a tela verde DENTRO da janela, que andou com a câmera
    assert fr[2][int(0.27 * H), int(0.5 * W)].min() > 200
    for k in (10, 30):
        x = int(0.5 * W + 1.5 * k)
        px = fr[k][int(0.27 * H), x].astype(int)
        assert px[1] > 150 and px[0] < 90 and px[2] < 90, (k, px)
    k = 40                                                              # depois do efeito: a janela clara de volta
    assert fr[k][int(0.27 * H), int(0.5 * W + 1.5 * k)].min() > 200
    # o título chegou no destino (texto branco perto de y=0,62)
    assert fr[33][int(0.56 * H):int(0.68 * H)].max() > 220


def test_compor_janela_nao_achada_sai_como_gravado(tmp_path):
    from motor.etapas.montagem.comp import compor
    t = _textura(W, H)
    arq_a = _video(tmp_path, "a.mp4", [t] * 20)
    arq_c = _video(tmp_path, "c.mp4", [np.full((H, W, 3), 200, np.uint8)] * 20)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 20 / FPS, "fx": [],
           "efeitos": [{"id": "e1", "tipo": "janela_tela", "de": 0.0, "ate": 0.5, "plano": "P1", "conteudo": {"fonte": "c", "s0": 0}}],
           "planos": [{"id": "P1", "t0": 0.0, "t1": 20 / FPS, "fonte": "a", "s0": 0.0}]}
    r = compor(edl, {"P1": {"arquivo": arq_a}, "e1~janela": {"arquivo": arq_c}}, None, None, tmp_path / "f.mp4", crf=10, partes=1)
    assert r["efeitos"][0]["feito"] is False and "nenhuma janela" in r["efeitos"][0]["decisao"]
    fr = _ler(tmp_path / "f.mp4")
    assert np.abs(fr[5].astype(int) - t.astype(int)).mean() < 8          # o quadro gravado (só o ruído do codec), sem nada colado


def test_compor_pessoa_continua_na_frente_da_tela(tmp_path):
    from motor.etapas.montagem.comp import compor

    class Rec:
        disponivel = True

        def novo_plano(self):
            pass

        def alfa(self, bgr):
            return ((bgr[:, :, 2] > 150) & (bgr[:, :, 0] < 110)).astype(np.float32)
    fr0 = _quadro_janela()
    fr0[int(0.2 * H):, int(0.44 * W):int(0.56 * W)] = (40, 40, 220)      # a pessoa (vermelha) na frente da janela
    arq_a = _video(tmp_path, "a.mp4", [fr0] * 15)
    verde = np.zeros((H, W, 3), np.uint8)
    verde[:] = (30, 200, 30)
    arq_c = _video(tmp_path, "c.mp4", [verde] * 15)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 0.5, "fx": [],
           "efeitos": [{"id": "e1", "tipo": "janela_tela", "de": 0.0, "ate": 0.5, "plano": "P1", "brilho": 0.0, "reflexo": 0.0,
                        "quad": [[0.2, 0.12], [0.8, 0.12], [0.8, 0.42], [0.2, 0.42]], "conteudo": {"fonte": "c", "s0": 0}}],
           "planos": [{"id": "P1", "t0": 0.0, "t1": 0.5, "fonte": "a", "s0": 0.0}]}
    compor(edl, {"P1": {"arquivo": arq_a}, "e1~janela": {"arquivo": arq_c}}, None, None, tmp_path / "f.mp4", crf=10, partes=1,
           recortador=Rec())
    fr = _ler(tmp_path / "f.mp4")[5]
    assert fr[int(0.3 * H), int(0.5 * W)][2] > 180                       # a pessoa por cima da tela
    assert fr[int(0.3 * H), int(0.3 * W)][1] > 150                       # a tela em volta dela


def test_cortes_das_partes_nunca_caem_dentro_de_um_efeito():
    from motor.etapas.montagem.comp import escolher_cortes
    planos = [{"id": f"P{i}", "t0": float(i), "t1": float(i + 1), "fonte": "a", "s0": 0.0} for i in range(8)]
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 8.0, "fx": [], "planos": planos,
           "efeitos": [{"id": "e", "tipo": "texto_objeto", "de": 3.5, "ate": 4.6, "texto": "x"}]}
    import os
    res = {p["id"]: {"arquivo": os.devnull} for p in planos}
    cortes = escolher_cortes(edl, res, 0, 8 * FPS, 8)
    assert cortes and not any(3.5 * FPS - 1 <= c <= 4.6 * FPS + 1 for c in cortes), cortes


# ---------------------------------------------------------------- contrato, resolvedor e caixa de ferramentas
def test_edl_com_efeitos_valida_no_esquema():
    import json
    from motor import config
    edl = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text(encoding="utf-8"))
    assert validar.erros("edl", edl) == []
    p0 = edl["planos"][0]
    edl["efeitos"] = [
        {"id": "e1", "tipo": "janela_tela", "de": p0["t0"], "ate": p0["t1"], "plano": p0["id"], "quad": None, "rastrear": True,
         "conteudo": {"momento": "M01.1", "fonte": p0["fonte"], "s0": 0.0, "vel": 1.0}},
        {"id": "e2", "tipo": "texto_objeto", "de": p0["t0"], "ate": p0["t1"], "texto": "OI", "sentido": "entra",
         "ancora": "orelha_dir", "ponto": None, "destino": [0.5, 0.16]},
    ]
    assert validar.erros("edl", edl) == []
    edl["efeitos"][0]["tipo"] = "holograma"
    assert validar.erros("edl", edl)


@pytest.fixture()
def base2():
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a1 = analise()
    a2 = analise(aid="a002", nome="20261118_110000.mov", falas=[(1.0, "olha só")], dur=20.0, falante="RUAN")
    a2["visao"]["momentos"] = [{"t0": 2.0, "t1": 12.0, "tipo": "loja", "desc": "loja cheia", "nota": 5}]
    cat, _ = catalogo.montar([a1, a2], {"texto": "reel"}, "p_t")
    return [a1, a2], cat, Loja()


def test_resolvedor_transforma_efeitos_da_direcao(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    clipe_b = next(c for c in cat["clipes"] if any(m["tipo"] == "loja" for m in c["momentos"]))
    mom = next(m["id"] for m in clipe_b["momentos"] if m["tipo"] == "loja")
    d = copy.deepcopy(direcao())
    d["blocos"][0]["efeitos"] = [
        {"tipo": "janela_tela", "momento": mom, "dur": 3.0},
        {"tipo": "texto_objeto", "texto": "a linha vira filme", "sentido": "sai", "ancora": "boca", "dur": 2.0},
        {"tipo": "texto_atras", "texto": "bastidor", "dur": 1.6},
    ]
    assert validar.erros("direcao", d) == []
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert validar.erros("edl", edl) == []
    efs = {e["tipo"]: e for e in edl["efeitos"]}
    jt, to = efs["janela_tela"], efs["texto_objeto"]
    planos = {p["id"]: p for p in edl["planos"]}
    for e in (jt, to):
        p = planos[e["plano"]]
        assert p["t0"] - 1e-3 <= e["de"] < e["ate"] <= p["t1"] + 1e-3          # dentro do plano anfitrião
    assert jt["conteudo"]["momento"] == mom and jt["conteudo"]["fonte"] in edl["fontes"]
    assert 2.0 <= jt["conteudo"]["s0"] <= 12.0 and jt["quad"] is None
    assert to["texto"] == "a linha vira filme" and to["ancora"] == "boca" and to["sentido"] == "sai"
    atras = [m for m in edl["motion"] if m.get("atras") and m["id"].startswith("ef_")]
    assert atras and atras[0]["props"]["linhas"] == ["BASTIDOR"]
    rastro = edl["origem"]["efeitos_assinatura"]
    assert [r["tipo"] for r in rastro] == ["janela_tela", "texto_objeto", "texto_atras"] and all(r["entrou"] for r in rastro)
    from motor.etapas.montagem import validar_edl
    validar_edl(edl)                                                    # a montagem aceita


def test_resolvedor_efeito_impossivel_sai_com_aviso(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    d = copy.deepcopy(direcao())
    d["blocos"][0]["efeitos"] = [{"tipo": "janela_tela", "momento": "M99.9"}]
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert not edl.get("efeitos")
    r = edl["origem"]["efeitos_assinatura"][0]
    assert r["entrou"] is False and "M99.9" in r["motivo"]
    assert any("janela_tela" in a and "ficou de fora" in a for a in edl["origem"]["avisos"])


def test_caixa_de_ferramentas_descreve_os_efeitos_e_confere_por_codigo():
    from motor.etapas import catalogo
    txt = catalogo.caixa_de_ferramentas(None, resumir=False)
    assert "janela_tela" in txt and "texto_objeto" in txt and "texto_atras" in txt
    from motor import config
    assert "janela_tela" in (config.RAIZ_REPO / "services" / "motor" / "motor" / "cerebro" / "prompts" / "diretor.md").read_text(encoding="utf-8")
    d = copy.deepcopy(direcao())
    d["blocos"][0]["efeitos"] = [{"tipo": "janela_tela"}, {"tipo": "texto_objeto"}]
    prob = catalogo.recursos_inexistentes(d)
    assert any("janela_tela sem `momento`" in x for x in prob) and any("texto_objeto sem `texto`" in x for x in prob)


def test_titulo_do_texto_objeto_tem_espaco_entre_as_palavras():
    """21/12 (açougue do Super Kal, v10): o olho de IA leu «PEGAmarido»: as palavras da mesma linha ficavam coladas."""
    from motor.etapas.montagem import efeitos as EF
    tam, W = 144, 1080
    larg = [EF.palavra_rgba(p, tam).shape[1] * 0.92 for p in ("PEGA", "MARIDO")]
    a, b = EF.layout_titulo(["pega", "marido"], tam, W, (540.0, 420.0))
    if a[1] == b[1]:                                                       # na mesma linha: o vão entre elas é o espaço de palavra
        vao = (b[0] - larg[1] / 2) - (a[0] + larg[0] / 2)
        assert vao == pytest.approx(EF.ESPACO_TITULO * tam, abs=0.5)
        assert (a[0] - larg[0] / 2 + b[0] + larg[1] / 2) / 2 == pytest.approx(540.0, abs=0.5)      # a linha continua centrada
    tres = EF.layout_titulo(["a", "b", "c"], 60, W, (540.0, 400.0))
    ls = [EF.palavra_rgba(p, 60).shape[1] * 0.92 for p in ("A", "B", "C")]
    assert tres[0][1] == tres[1][1] == tres[2][1]
    for i in (0, 1):
        assert (tres[i + 1][0] - ls[i + 1] / 2) - (tres[i][0] + ls[i] / 2) == pytest.approx(EF.ESPACO_TITULO * 60, abs=0.5)
    um = EF.layout_titulo(["sozinha"], 60, W, (540.0, 400.0))
    assert um[0] == (540.0, 400.0)
