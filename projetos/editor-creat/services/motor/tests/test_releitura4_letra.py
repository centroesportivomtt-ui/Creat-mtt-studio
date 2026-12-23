"""16/12 (releitura do editor, onda 4, frente "letra legível").

(a) Título atrás da pessoa: altura E escala escolhidas pela máscara para que pelo menos 90% das letras fiquem visíveis em
    TODO quadro da janela; nenhuma posição atinge: texto na frente, sem o efeito, e aviso.
(b) Cor do destaque pelo contraste medido no fundo da página (WCAG >= 4,5, dentro da paleta da peça); nenhuma cor chega lá:
    contorno preto ou branco (nunca destaque ilegível).
(c) Altura da legenda fixa dentro do plano (troca só no corte), respeitando rosto e zona segura.

Sintéticos: recortador de pessoa falso (retângulos), detector de rosto e leitura de quadro falsos, sem rede nem navegador.
"""
import copy
import json
import pathlib
import subprocess

import numpy as np
import pytest

from motor.etapas.montagem import comp as C
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import rostos as RO

W, H, FPS = 270, 480, 30
KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit" / "kit"


# ---------------------------------------------------------------- (a) título atrás da pessoa
class Recortador:
    """'Pessoa' = retângulos fixos [(y0, x0, x1)] (de y0 até o pé do quadro), iguais em todo quadro."""
    disponivel = True

    def __init__(self, partes):
        self.partes = partes

    def novo_plano(self):
        pass

    def alfa(self, bgr):
        h, w = bgr.shape[:2]
        a = np.zeros((h, w), np.float32)
        for y0, x0, x1 in self.partes:
            a[y0:, x0:x1] = 1.0
        return a


def _plano(tmp_path):
    arq = tmp_path / "p.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x2060c0:s={W}x{H}:r={FPS}:d=1",
                    "-pix_fmt", "yuv420p", str(arq)], check=True)
    return str(arq)


def _overlay(tmp_path, linhas, n=30):
    """Texto branco de lado a lado (x 20..250) nas faixas `linhas` [(y0, y1)], em todos os quadros."""
    import cv2
    d = tmp_path / "ov_atras"
    d.mkdir()
    for k in range(n):
        o = np.zeros((H, W, 4), np.uint8)
        for y0, y1 in linhas:
            o[y0:y1, 20:250] = (255, 255, 255, 255)
        cv2.imwrite(str(d / f"quadro_{k:05d}.png"), o)
    return str(d)


def _compor(tmp_path, ov, rec):
    import cv2
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "planos": [{"id": "P1", "t0": 0.0, "t1": 1.0}], "fx": []}
    saida = tmp_path / "f.mp4"
    r = C.compor(edl, {"P1": {"arquivo": _plano(tmp_path)}}, None, None, saida, dir_overlay_atras=ov, recortador=rec, crf=12)
    cap = cv2.VideoCapture(str(saida))
    ok, fr = cap.read()
    cap.release()
    assert ok
    return r, fr


def test_regua_e_o_pior_quadro_nao_o_p90():
    # 9 quadros limpos e 1 em que a pessoa cobre metade: o p90 de antes dizia "legível"; o pior quadro diz que não
    d, m = C.escolher_posicao({0.0: [0.0] * 9 + [0.5], -0.08: [0.05] * 10}, False)
    assert d == -0.08 and "95% visível" in m
    # 20% coberto em todo quadro passava (<= 30%); agora 90% visível em todo quadro é o mínimo
    d, m = C.escolher_posicao({0.0: [0.2] * 10}, False)
    assert d is None and "na frente" in m and C.VISIVEL_MIN == 0.90


def test_cabeca_cobre_23_por_cento_o_titulo_sobe_ate_90_visivel(tmp_path):
    # cabeça (x 40-60%) a partir de y 264 cobre 23% da linha do título em y 280-320 (antes: aceito, até 30%)
    rec = Recortador([(264, 108, 162)])
    r, fr = _compor(tmp_path, _overlay(tmp_path, [(280, 320)]), rec)
    j = r["pessoa"]["janelas_atras"][0]
    assert j["deslocamento"] is not None and j["deslocamento"] < 0, j
    assert j["visivel_min"] >= 0.90, j
    y = int((300 / H + j["deslocamento"]) * H)
    assert fr[y, 135].mean() > 230                                            # o título aparece inteiro acima da cabeça
    assert not r["pessoa"]["avisos"]


def test_so_menor_cabe_entre_o_topo_da_zona_e_a_cabeca(tmp_path):
    # duas linhas (100-160 e 180-240); cabeça a partir de y 150. No tamanho da direção nenhuma altura deixa 90% da 2a linha
    # visível sem sair da zona segura; a 85% e 16% mais alto, cabe.
    rec = Recortador([(150, 108, 162)])
    r, fr = _compor(tmp_path, _overlay(tmp_path, [(100, 160), (180, 240)]), rec)
    j = r["pessoa"]["janelas_atras"][0]
    assert j["escala"] == 0.85 and j["deslocamento"] == -0.16, j
    assert j["visivel_min"] >= 0.90 and "85% do tamanho" in j["decisao"]
    assert fr[150, 60].mean() > 230                                           # a 2a linha (menor, mais alta) ao lado da cabeça
    assert fr[60, 135].mean() > 230                                           # a 1a linha lá em cima


def test_nenhuma_posicao_texto_na_frente_e_aviso(tmp_path):
    rec = Recortador([(0, 27, 243)])                                          # pessoa cobre o quadro de lado a lado
    r, fr = _compor(tmp_path, _overlay(tmp_path, [(280, 320)]), rec)
    j = r["pessoa"]["janelas_atras"][0]
    assert j["deslocamento"] is None and j["escala"] is None
    assert r["pessoa"]["avisos"] and "90%" in r["pessoa"]["avisos"][0] and "na frente" in r["pessoa"]["avisos"][0]
    assert fr[300, 135].mean() > 230                                          # o título inteiro, por cima da pessoa


def test_escalar_mantem_o_centro_e_corta_na_borda():
    rgb = np.full((40, 100, 3), 200, np.uint8)
    al = np.full((40, 100, 1), 255, np.uint8)
    v = ("rgba", 100, 140, rgb, al, 50, 150)
    s = C.escalar(v, 0.5, 270, 480)
    assert (s[1], s[2], s[5], s[6]) == (110, 130, 75, 125) and s[3].shape == (20, 50, 3) and s[4].shape == (20, 50, 1)
    assert C.escalar(v, 1.0, 270, 480) is v
    borda = C.escalar(("rgba", 0, 40, rgb, al, 0, 100), 0.5, 270, 480)
    assert borda[1] == 10 and borda[5] == 25


# ---------------------------------------------------------------- (b) cor do destaque pelo contraste
PAL_CINETICA = [("vermelho", "#E5231B"), ("ambar", "#F5B84D")]


def test_cor_do_destaque_pelo_fundo():
    escuro = np.full((500, 3), 18, np.uint8)
    claro = np.full((500, 3), 255, np.uint8)
    a = RO.escolher_cor_destaque(escuro, PAL_CINETICA)
    assert a["nome"] == "ambar" and a["razao"] >= 4.5 and a["contorno"] is None    # vermelho no escuro: 3,3:1
    b = RO.escolher_cor_destaque(claro, PAL_CINETICA)
    assert b["nome"] == "vermelho" and b["razao"] >= 4.5 and b["contorno"] is None


def test_nenhuma_cor_da_paleta_le_ganha_contorno():
    bege = np.tile(np.array([[200, 220, 230]], np.uint8), (500, 1))          # BGR da camisa bege (o caso do Super Kal)
    c = RO.escolher_cor_destaque(bege, PAL_CINETICA)
    assert c["razao"] < 4.5 and c["contorno"] in ("#000000", "#FFFFFF") and c["razao_contorno"] >= 4.5


def test_nunca_destaque_ilegivel_em_fundos_aleatorios():
    rng = np.random.default_rng(16)
    for _ in range(60):
        base = rng.integers(0, 256, 3)
        px = np.clip(base + rng.integers(-25, 26, (400, 3)), 0, 255).astype(np.uint8)
        for pal in (PAL_CINETICA, [("dourado", "#D9B45A"), ("vermelho", "#E5231B")], [("X", "#3A7BD5")]):
            e = RO.escolher_cor_destaque(px, pal)
            assert e["razao"] >= 4.5 or (e["contorno"] and e["razao_contorno"] >= 4.5), (base, pal, e)


class SemRosto:
    nome = "falso"

    def detectar(self, bgr):
        return []


def _edl_legenda(y_trechos=None, dois_planos=False):
    pal = [[0.25, 0.41, "vamos", 0], [0.41, 0.62, "fazer", 0], [0.66, 0.98, "magia", 0], [0.98, 1.48, "acontecer", 1],
           [3.0, 3.3, "lá", 0], [3.3, 3.5, "do", 0], [3.5, 4.0, "centro", 1], [4.6, 4.9, "agora", 0], [4.9, 5.4, "vai", 1]]
    planos = ([{"id": "P00", "t0": 0.0, "t1": 3.2, "fonte": "C01", "s0": 0.0, "vel": 1.0},
               {"id": "P01", "t0": 3.2, "t1": 6.0, "fonte": "C01", "s0": 3.2, "vel": 1.0}] if dois_planos else
              [{"id": "P00", "t0": 0.0, "t1": 6.0, "fonte": "C01", "s0": 0.0, "vel": 1.0}])
    lg = {"modelo": "legenda_cinetica", "y": 0.62, "palavras": pal}
    if y_trechos:
        lg["y_trechos"] = y_trechos
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6.0,
            "fontes": {"C01": {"chave": "/nao/existe.mov", "offset": 0.0}}, "planos": planos, "motion": [], "legendas": lg}


def test_fundo_escuro_troca_a_chave_para_ambar_antes_do_render():
    edl = _edl_legenda()
    rel = RO.encaixar(edl, None, None, detector=SemRosto(), ler=lambda f, s: np.full((960, 540, 3), 15, np.uint8),
                      atras_possivel=False)
    dq = rel["destaque"]
    assert dq["trechos"] and all(t[2] == "#F5B84D" and t[3] is None for t in dq["trechos"]), dq
    assert all(m["razao"] >= 4.5 for m in dq["medidas"])
    assert edl["legendas"]["corChave"] == "ambar"                            # o campo que o overlay já leva ao kit
    assert edl["origem"]["texto_rosto"]["destaque"]["trechos"] == dq["trechos"]
    cam = OV.camadas_legenda(edl)[0]
    assert cam["props"]["corChave"] == RO.CORES_CHAVE["ambar"]


def test_fundo_misto_cada_pagina_com_a_sua_cor():
    def ler(fid, s):                                                          # claro até 2,5 s, escuro depois
        return np.full((960, 540, 3), 255 if s < 2.5 else 15, np.uint8)
    edl = _edl_legenda()
    rel = RO.encaixar(edl, None, None, detector=SemRosto(), ler=ler, atras_possivel=False)
    cores = [t[2] for t in rel["destaque"]["trechos"]]
    assert cores == ["#CA1F17", "#F5B84D", "#F5B84D"], rel["destaque"]      # vermelho no claro (23/12: a tinta que lê no contorno branco), âmbar no escuro
    assert [t[3] for t in rel["destaque"]["trechos"]] == ["#FFFFFF", None, None]


def test_kit_le_destaque_trechos_por_pagina():
    js = (f"import('{(KIT / 'destaque.js').as_uri()}').then(m => console.log(JSON.stringify(["
          "m.destaqueDaPagina({destaqueTrechos: [[0, 2, '#F5B84D', null], [2, 4, '#E5231B', '#FFFFFF']]}, 0.2, 1.9, '#E5231B'),"
          "m.destaqueDaPagina({destaqueTrechos: [[0, 2, '#F5B84D', null], [2, 4, 'vermelho', '#FFFFFF']]}, 2.1, 3.5, '#D9B45A'),"
          "m.destaqueDaPagina({}, 0, 1, '#D9B45A')])))")
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    a, b, c = json.loads(r.stdout.strip().splitlines()[-1])
    assert a == {"cor": "#F5B84D", "contorno": None, "medido": True}
    assert b == {"cor": "#E5231B", "contorno": "#FFFFFF", "medido": True}
    assert c == {"cor": "#D9B45A", "contorno": None, "medido": False}
    for f in ("legenda_cinetica.js", "legenda_cinema.js", "legenda.js"):
        assert "destaqueDaPagina(p, ini, fim" in (KIT / "modelos" / f).read_text(encoding="utf-8"), f


# ---------------------------------------------------------------- (c) altura estável dentro do plano
def test_alinhar_trechos_bordas_nos_cortes():
    planos = [{"t0": 0.0, "t1": 2.0}, {"t0": 2.0, "t1": 5.0}, {"t0": 5.0, "t1": 8.0}]
    # 16/12 (fechamento): trecho decidido que cabe inteiro no plano do meio vira a altura do plano inteiro (antes sumia calado e
    # o plano voltava ao padrão; o trecho é decisão da direção ou do conserto, e o custo não vê estampa nem produto)
    assert RO.alinhar_trechos(planos, [[3.0, 4.0, 0.45]], 0.62) == [[2.0, 5.0, 0.45]]
    # cobre 2,5 de 3 s do plano do meio e 0,5 s do último: o meio inteiro vai para 0,45; o último fica no padrão
    assert RO.alinhar_trechos(planos, [[2.5, 5.5, 0.45]], 0.62) == [[2.0, 5.0, 0.45]]
    # dois planos seguidos com a mesma altura: um trecho só, das bordas dos cortes
    assert RO.alinhar_trechos(planos, [[0.0, 2.0, 0.4], [2.1, 4.9, 0.4]], 0.62) == [[0.0, 5.0, 0.4]]
    # o custo (rosto, zona) decide entre as alturas que tocam o plano
    custo = lambda p, y: 0.0 if abs(y - 0.62) < 1e-6 else 1.0          # noqa: E731
    assert RO.alinhar_trechos(planos, [[2.0, 4.8, 0.45]], 0.62, custo) == []


def test_trecho_da_direcao_no_meio_do_plano_vira_altura_do_plano():
    # a direção (ou o conserto) pôs 0,40 de 2,8 a 4,2 s: começa no meio do P00 e acaba no meio do P01
    edl = _edl_legenda(y_trechos=[[2.8, 4.2, 0.40]], dois_planos=True)
    antes = RO.saltos_no_plano(copy.deepcopy(edl), 1080, 1920)
    assert antes, "o caso de teste precisa pular de altura no meio de um plano"
    rel = RO.encaixar(edl, None, None, detector=SemRosto(), ler=lambda f, s: np.full((960, 540, 3), 60, np.uint8),
                      atras_possivel=False)
    assert RO.saltos_no_plano(edl, 1080, 1920) == [] and rel["saltos_no_plano"] == []
    for t0, t1, _y in edl["legendas"].get("y_trechos") or []:
        assert any(abs(t0 - p["t0"]) < 1e-3 for p in edl["planos"]) and any(abs(t1 - p["t1"]) < 1e-3 for p in edl["planos"])


def test_sem_detector_a_altura_ainda_fica_estavel(monkeypatch):
    monkeypatch.setattr(RO, "_detector_padrao", lambda cfg: None)
    edl = _edl_legenda(y_trechos=[[2.8, 4.2, 0.40]], dois_planos=True)
    rel = RO.encaixar(edl, None, None, atras_possivel=False)
    assert rel["pulado"] and "trechos_alinhados" in rel
    assert RO.saltos_no_plano(edl, 1080, 1920) == []


def test_edl_antigo_sem_campos_novos_nao_quebra():
    # EDL guardado antes de 16/12: sem y_trechos, sem paleta, origem.texto_rosto do algoritmo tr1
    edl = _edl_legenda()
    edl["origem"] = {"texto_rosto": {"algo": "tr1", "marca": "x"}}
    rel = RO.encaixar(edl, None, None, detector=SemRosto(), ler=lambda f, s: None, atras_possivel=False)
    assert rel["algo"] == RO.ALGO and rel["destaque"]["trechos"] == [] and "motivo" in rel["destaque"]
    assert "y_trechos" not in edl["legendas"] and "corChave" not in edl["legendas"]


# ---------------------------------------------------------------- fechamento da onda 4 (achados do revisor, 16/12)
def test_overlay_leva_a_cor_medida_por_pagina_ao_kit_nos_tres_modelos():
    def ler(fid, s):
        return np.full((960, 540, 3), 255 if s < 2.5 else 15, np.uint8)
    for modelo in ("legenda_cinetica", "legenda_cinema", None):
        edl = _edl_legenda()
        if modelo:
            edl["legendas"]["modelo"] = modelo
        else:
            edl["legendas"].pop("modelo")
        RO.encaixar(edl, None, None, detector=SemRosto(), ler=ler, atras_possivel=False)
        tr = edl["origem"]["texto_rosto"]["destaque"]["trechos"]
        cams = OV.camadas_legenda(edl)
        levados = [x for c in cams for x in c["props"].get("destaqueTrechos") or []]
        assert tr and levados, modelo
        assert all(x in tr for x in levados)
        for c in cams:                                         # cada camada leva só os trechos que cruzam o tempo dela
            assert all(x[0] < c["ate"] and c["de"] < x[1] for x in c["props"].get("destaqueTrechos") or [])


def test_edl_sem_destaque_medido_sai_como_sempre():
    edl = _edl_legenda()
    assert all("destaqueTrechos" not in c["props"] for c in OV.camadas_legenda(edl))
    edl["origem"] = {"texto_rosto": {"destaque": {"trechos": [["x"], None, [1, 0, "#fff", None]]}}}   # lixo: ignorado
    assert all("destaqueTrechos" not in c["props"] for c in OV.camadas_legenda(edl))


def test_altura_da_direcao_curta_no_plano_nao_some_calada():
    edl = _edl_legenda(y_trechos=[[3.3, 4.4, 0.40]], dois_planos=True)
    rel = RO.encaixar(edl, None, None, detector=SemRosto(), ler=lambda f, s: np.full((960, 540, 3), 60, np.uint8),
                      atras_possivel=False)
    assert edl["legendas"].get("y_trechos") == [[3.2, 6.0, 0.4]], rel
    assert RO.saltos_no_plano(edl, 1080, 1920) == []


def test_escalar_nao_escurece_a_borda_da_letra():
    rgb = np.zeros((100, W, 3), np.uint8)
    al = np.zeros((100, W, 1), np.uint8)
    rgb[30:70, 50:220] = 255
    al[30:70, 50:220] = 255
    e = C.escalar(("rgba", 200, 300, rgb, al), 0.72, W, H)
    _y0, _y1, _x0, _x1, r2, a2 = C._rgba(e)
    borda = (a2[..., 0] > 0) & (a2[..., 0] < 255)
    assert borda.any() and int(r2[borda].min()) == 255                  # antes a borda caía para ~191 (anel cinza)


def test_tamanho_da_direcao_legivel_vence_escala_menor():
    c, _ = C.escolher_posicao({(0.0, 1.0): [0.15] * 5, (-0.08, 1.0): [0.0] * 5, (0.0, 0.85): [0.05] * 5}, False)
    assert c == (-0.08, 1.0)
    c, _ = C.escolher_posicao({(0.0, 1.0): [0.15] * 5, (-0.08, 1.0): [0.2] * 5, (0.0, 0.85): [0.05] * 5}, False)
    assert c == (0.0, 0.85)                                              # só reduz quando nenhuma altura cheia se lê
