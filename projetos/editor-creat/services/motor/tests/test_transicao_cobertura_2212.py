"""22/12, «transição gráfica nunca esconde o filme» (açougue v14: o rabisco deixou a tela inteira amarela por 0,8 s).

Cada regra com dado sintético, e cada teste cai sem a regra:
- a régua de cobertura (montagem/cobertura.py) e a da prova do kit (hyperframes/provar.py) medem igual;
- a trava da montagem encurta a camada que passa de 0,25 s de quadro cheio de uma cor só, põe o pico no corte, tira a que não
  cabe e não mexe na que já está certa (filme antigo sai igual);
- a conferência `tela_cor_unica` barra a tela de uma cor só no meio do filme e não dispara em abertura, fecho, cartão com
  logo e texto, preto de propósito nem plano escuro com detalhe; tem rótulo humano e conserto local;
- o filme usa UMA família de transição gráfica; o texto só vai para o bloco que o desenha; o olho de IA sabe que tela de uma
  cor só é defeito.
"""
import copy
import importlib.util
import json
import pathlib
import subprocess

import numpy as np
import pytest
from PIL import Image

from motor import config
from motor.api import motivos_qa as MQ
from motor.etapas import conserto_local as CL
from motor.etapas import conserto_transicao as CT
from motor.etapas import direcao as D
from motor.etapas import linguagens as LING
from motor.etapas import qa as QA
from motor.etapas.montagem import cobertura as COB
from motor.etapas.montagem import overlay as OV
from motor.etapas.qa import olho_ia
from motor.etapas.qa import tela_cor_unica as TCU

AMARELO = (255, 176, 32)
W, H, FPS = 64, 112, 30


def _quadro(frac: float, cor=AMARELO, alfa: int = 255) -> np.ndarray:
    """Quadro RGBA com as `frac` primeiras linhas tapadas pela cor (o resto transparente)."""
    q = np.zeros((H, W, 4), np.uint8)
    n = int(round(H * frac))
    q[:n, :, :3] = cor
    q[:n, :, 3] = alfa
    return q


def _rabisco(entra: int = 22, cheio: int = 21, sai: int = 22) -> list[np.ndarray]:
    """O defeito medido: o desenho entra, o quadro fica INTEIRO de uma cor por 0,7 s e o desenho sai."""
    return ([_quadro(0.9 * k / entra) for k in range(entra)] + [_quadro(1.0) for _ in range(cheio)]
            + [_quadro(0.9 * (1 - (k + 1) / sai)) for k in range(sai)])


def _gravar(d: pathlib.Path, quadros: list[np.ndarray]) -> pathlib.Path:
    d.mkdir(parents=True, exist_ok=True)
    for k, q in enumerate(quadros):
        Image.fromarray(q, "RGBA").save(d / f"quadro_{k:05d}.png")
    return d


# ------------------------------------------------------------------ a régua
def test_regua_mede_uma_cor_so_e_nao_confunde_colagem_nem_veu():
    assert COB.medir_quadro(_quadro(1.0)) == (1.0, 1.0)
    cob, cor = COB.medir_quadro(_quadro(0.5))
    assert abs(cob - 0.5) < 0.01 and abs(cor - 0.5) < 0.01
    # colagem de papel: tapa tudo, mas com duas cores (metade creme, metade marrom): não é «uma cor só»
    col = _quadro(1.0, (240, 232, 214))
    col[:, W // 2:, :3] = (150, 100, 50)
    cob, cor = COB.medir_quadro(col)
    assert cob == 1.0 and cor <= 0.51 < COB.QUADRO_CHEIO
    # véu translúcido (o filme aparece por baixo): não tapa
    assert COB.medir_quadro(_quadro(1.0, alfa=184))[1] == 0.0
    # granulado leve em volta da cor (papel, compressão) continua sendo a mesma cor
    rng = np.random.default_rng(7)
    gr = _quadro(1.0)
    gr[..., :3] = np.clip(gr[..., :3].astype(int) + rng.integers(-10, 11, (H, W, 3)), 0, 255)
    assert COB.medir_quadro(gr)[1] == 1.0


def test_prova_do_kit_mede_com_a_mesma_regua(tmp_path):
    spec = importlib.util.spec_from_file_location("provar_kit", config.RAIZ_REPO / "packages/kit/hyperframes/provar.py")
    PK = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(PK)
    assert (PK.COR_UNICA_MAX_S, PK.QUADRO_CHEIO, PK.ALFA_TAPA, PK.TOL_COR, PK.PLATO) == (
        COB.COR_UNICA_MAX_S, COB.QUADRO_CHEIO, COB.ALFA_TAPA, COB.TOL_COR, COB.PLATO)
    for q in _rabisco()[::5] + [_quadro(1.0, alfa=184)]:
        assert PK.medir_quadro(q)[:2] == COB.medir_quadro(q)
    # a prova do bloco reprova o defeito (antes: começo limpo, fim limpo e pico alto bastavam, e o rabisco tinha prova verde)
    d = _gravar(tmp_path / "bloco", _rabisco())
    med = PK.medir("hf_tr_x", {"tipo": "transicao"}, {"saida": str(d)}, {"quadros": 65, "fps": FPS})
    assert med["ok"] is False and med["cheio_s"] == 0.7 and "uma cor só por 0.70 s" in med["motivo"]
    assert abs(med["pico"] * 64 - 32) <= 0.5                    # o corte cai no MEIO do trecho cheio, não no 1o quadro dele
    d2 = _gravar(tmp_path / "bom", _rabisco(cheio=4))
    med2 = PK.medir("hf_tr_x", {"tipo": "transicao"}, {"saida": str(d2)}, {"quadros": 48, "fps": FPS})
    assert med2["ok"] is True and med2["cheio_s"] == round(4 / 30, 3)


def test_bloco_do_acervo_passa_na_regra_ou_esta_fora():
    """O acervo de verdade: transição com prova verde tem a medida nova e está dentro da regra."""
    reg, prv = OV._hf_ler()
    for bid, rec in OV.hf_blocos("transicao").items():
        assert isinstance(rec["prova"].get("cheio_s"), (int, float)), f"{bid}: prova sem a medida de quadro cheio"
        assert rec["prova"]["cheio_s"] <= COB.COR_UNICA_MAX_S, bid
    assert "hf_tr_rabisco" in OV.hf_blocos("transicao")          # consertado na receita, não tirado
    assert reg["hf_tr_rabisco"]["duracao_padrao"] < 2.2


# ------------------------------------------------------------------ a trava (função pura)
def _curva(quadros):
    return [COB.medir_quadro(q) for q in quadros]


def test_trava_encurta_o_quadro_cheio_e_poe_o_pico_no_corte():
    cur = _curva(_rabisco())                                     # cheio de 22 a 42 (0,70 s)
    assert COB.maior_cheio_s(cur, FPS) == 0.7
    n0, corte_q = 792, 792 + 28                                  # o corte do EDL caía no 1o terço do trecho cheio
    r = COB.travar(cur, FPS, n0, corte_q)
    assert r["cheio_s"] == 0.7 and r["cheio_depois_s"] == 0.2 <= COB.COR_UNICA_MAX_S
    assert r["acao"] == "encurtada e deslocada" and r["desvio_s"] == 0.133          # o meio do trecho cheio estava 4 quadros depois do corte
    assert COB.travar(cur, FPS, n0, n0 + 32)["acao"] == "encurtada"
    mapa = r["mapa"]
    assert mapa[:25] == list(range(25)) and mapa[25:28] == [40, 41, 42] and mapa[-1] == 64 and len(mapa) == 65 - 15
    # o meio do que sobrou cheio (quadros 22 a 27 do mapa) cai em cima do corte
    assert abs((r["n0"] + 24.5) - corte_q) <= 0.5
    # sem saber o corte: o pico fica no mesmo instante do filme (o meio do trecho antigo, quadro 32)
    r2 = COB.travar(cur, FPS, n0, None)
    assert abs((r2["n0"] + 24.5) - (n0 + 32)) <= 0.5


def test_trava_nao_mexe_no_que_ja_esta_certo():
    cur = _curva(_rabisco(cheio=5))                              # 0,17 s cheio, pico no quadro 24
    r = COB.travar(cur, FPS, 300, 300 + 24)
    assert r == {"mapa": None, "n0": 300, "acao": None, "cheio_s": round(5 / 30, 3), "cheio_depois_s": round(5 / 30, 3), "desvio_s": 0.0}
    assert COB.travar(cur, FPS, 300, 300 + 26)["acao"] is None   # 2 quadros de folga: fica onde estava (filme antigo igual)
    # pico longe do corte: a camada anda, sem encurtar
    r = COB.travar(cur, FPS, 300, 300 + 36)
    assert r["acao"] == "deslocada" and r["mapa"] is None and r["n0"] == 312 and r["desvio_s"] == -0.4


def test_trava_de_entrada_coberta_e_camada_que_nao_cabe():
    # entrada coberta (o bloco nasce cheio no corte e limpa): o trecho cheio do começo é encurtado e o começo fica no corte
    cur = _curva([_quadro(1.0)] * 20 + [_quadro(1 - (k + 1) / 10) for k in range(10)])
    r = COB.travar(cur, FPS, 500, 500, entrada_coberta=True)
    assert r["acao"] == "encurtada" and r["n0"] == 500 and r["cheio_depois_s"] == 0.2 and len(r["mapa"]) == 16
    # a 2 quadros por segundo um quadro cheio já dura 0,5 s: não há como caber, a camada sai
    with pytest.raises(COB.CoberturaDemais, match="mesmo encurtada"):
        COB.travar(_curva([_quadro(0.2), _quadro(1.0), _quadro(1.0), _quadro(0.2)]), 2, 0, 1)


# ------------------------------------------------------------------ a trava na montagem (overlay)
def _cena(tmp_path, monkeypatch, quadros, props=None, rec=None):
    """Um filme de 60 s com UMA transição HyperFrames no corte de 27,356 s; o render do bloco é trocado por PNG sintéticos."""
    d = _gravar(tmp_path / "hf" / "bloco", quadros)
    rec = {"tipo": "transicao", "area": "tela", **(rec or {})}
    monkeypatch.setattr(OV, "hf_blocos", lambda tipo=None: {"hf_tr_teste": rec})
    monkeypatch.setattr(OV, "_hf_ler", lambda: ({"hf_tr_teste": rec}, {}))
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: None)
    monkeypatch.setattr(OV, "_hf_render", lambda ped, base: {"bloco": "hf_tr_teste", "quadros": len(quadros), "fps": FPS, "x": 0, "y": 0,
                                                             "w": W, "h": H, "escala": 1.0, "dir": str(d), "tinta": None})
    edl = {"projeto": "p", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": 60.0, "origem": {},
           "motion": [{"id": "hftr2", "modelo": "transicao", "de": 26.408, "ate": 28.608,
                       "props": {"hf": "hf_tr_teste", "corte": 27.356, "fx": "chicote", **(props or {})}}]}
    cena = OV.cena_do_edl(edl)
    return edl, cena


def _cheios_colados(d: pathlib.Path) -> list[int]:
    out = []
    for arq in sorted(d.glob("quadro_*.png")):
        if COB.medir_quadro(np.asarray(Image.open(arq).convert("RGBA")))[1] >= COB.QUADRO_CHEIO:
            out.append(int(arq.stem.split("_")[1]))
    return out


def test_montagem_encurta_a_transicao_antes_de_colar_e_avisa(tmp_path, monkeypatch):
    edl, cena = _cena(tmp_path, monkeypatch, _rabisco())
    assert cena["hyperframes"][0]["props"]["corte"] == 27.356     # o corte chega à trava
    cena, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert len(prontos) == 1 and prontos[0]["trava"] and len(prontos[0]["mapa"]) == 50
    assert len(avisos) == 1 and "hftr2" in avisos[0] and "por 0.70 s e foi encurtada para 0.20 s" in avisos[0]
    saida = tmp_path / "ov"
    assert OV._hf_colar(saida, prontos, cena, 1.0, None) == 50
    cheios = _cheios_colados(saida)
    # a regra, medida nos quadros que vão para o ffmpeg: no máximo 0,25 s de quadro cheio, e o corte (quadro 821) no meio dele
    assert len(cheios) == 6 and len(cheios) / FPS <= COB.COR_UNICA_MAX_S
    assert cheios[0] <= round(27.356 * FPS) <= cheios[-1]
    # a entrada e a saída do desenho ficam inteiras: o 1o e o último quadro do bloco continuam os mesmos
    primeiro, ultimo = sorted(saida.glob("quadro_*.png"))[0], sorted(saida.glob("quadro_*.png"))[-1]
    assert np.array_equal(np.asarray(Image.open(primeiro)), _rabisco()[0]) and np.array_equal(np.asarray(Image.open(ultimo)), _rabisco()[-1])


def test_montagem_sem_a_trava_colaria_o_defeito(tmp_path, monkeypatch):
    """O que saía antes (a prova de que o teste acima cai sem a regra): 21 quadros = 0,7 s de tela de uma cor só."""
    edl, cena = _cena(tmp_path, monkeypatch, _rabisco())
    monkeypatch.setattr(COB, "travar_bloco", lambda *a, **k: None)
    cena, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert avisos == [] and "mapa" not in prontos[0]
    OV._hf_colar(tmp_path / "ov", prontos, cena, 1.0, None)
    assert len(_cheios_colados(tmp_path / "ov")) == 21


def test_montagem_nao_muda_a_transicao_que_ja_cabe(tmp_path, monkeypatch):
    quadros = _rabisco(entra=28, cheio=3, sai=20)                 # pico no quadro 29 = 26,408 s + 0,967 s, a 1 quadro do corte
    edl, cena = _cena(tmp_path, monkeypatch, quadros)
    cena, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert avisos == [] and "mapa" not in prontos[0] and "trava" not in prontos[0]
    assert (prontos[0]["de"], prontos[0]["ate"]) == (26.408, 28.608)   # o mesmo tempo do EDL: filme antigo sai igual
    assert OV._hf_colar(tmp_path / "ov", prontos, cena, 1.0, None) == len(quadros)


def test_camada_que_nao_cabe_sai_e_o_filme_segue(tmp_path, monkeypatch):
    edl, cena = _cena(tmp_path, monkeypatch, _rabisco())

    def nao_cabe(*a, **k):
        raise COB.CoberturaDemais("cobre o quadro inteiro com uma cor só por 0.50 s mesmo encurtada (regra: até 0.25 s)")
    monkeypatch.setattr(COB, "travar", nao_cabe)
    cena, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert prontos == [] and len(avisos) == 1
    assert "transição HyperFrames não saiu" in avisos[0] and "mesmo encurtada" in avisos[0] and "ficou a de sempre (chicote)" in avisos[0]
    # medida que quebra (PNG ilegível) nunca derruba a montagem: aviso, e a camada entra como veio
    edl, cena = _cena(tmp_path, monkeypatch, _rabisco())
    monkeypatch.setattr(COB, "travar", lambda *a, **k: (_ for _ in ()).throw(ValueError("png torto")))
    cena, prontos, avisos = OV._hf_preparar(edl, cena, tmp_path, 1.0, 2)
    assert len(prontos) == 1 and "não deu para medir a cobertura" in avisos[0]


# ------------------------------------------------------------------ a conferência no filme pronto
def _filme(partes: list[tuple[int, object]]) -> np.ndarray:
    """(n, 16, 9, 3): cada parte é (quadros, cor chapada | "imagem" | "escuro" | "cartao")."""
    rng = np.random.default_rng(3)
    out = []
    for n, o in partes:
        for _ in range(n):
            if o == "imagem":
                q = rng.integers(0, 256, (16, 9, 3))
            elif o == "escuro":                                  # plano real escuro, com detalhe: luz baixa, mas com faixa
                q = rng.integers(4, 60, (16, 9, 3))
            elif o == "cartao":                                  # cartão de fecho: fundo chapado com logo e texto (8% do quadro)
                q = np.full((16, 9, 3), 18)
                q[5:8, 2:6] = (240, 240, 240)
            else:
                q = np.clip(np.array(o) + rng.integers(-2, 3, (16, 9, 3)), 0, 255)   # cor chapada com o ruído da compressão
            out.append(q)
    return np.asarray(out, np.uint8)


def _julgar(partes, edl=None):
    pix = _filme(partes)
    plano, cores = TCU.quadros_planos(pix)
    return TCU.julgar(TCU.trechos_planos(plano, FPS), cores, edl or {}, len(pix) / FPS)


def test_conferencia_barra_a_tela_de_uma_cor_so_no_meio_do_filme():
    edl = {"motion": [{"id": "hftr2", "modelo": "transicao", "de": 1.5, "ate": 3.7, "props": {"hf": "hf_tr_rabisco", "corte": 2.4}}]}
    r = _julgar([(60, "imagem"), (16, AMARELO), (60, "imagem")], edl)
    assert r["trechos"] == [{"t": [2.0, 2.53], "cor": "#ffb020", "camada": "hftr2", "bloco": "hf_tr_rabisco"}] and r["bordas"] == []
    # 0,30 s não passa da régua («mais de 0,3 s»); 0,33 s passa
    assert _julgar([(60, "imagem"), (9, AMARELO), (60, "imagem")])["trechos"] == []
    assert len(_julgar([(60, "imagem"), (10, AMARELO), (60, "imagem")])["trechos"]) == 1


def test_conferencia_nao_dispara_no_que_e_de_proposito():
    preto = (0, 0, 0)
    # abertura e fecho em preto de até 0,5 s; cartão de fecho com logo e texto; plano real escuro com detalhe
    r = _julgar([(15, preto), (60, "imagem"), (45, "escuro"), (60, "cartao"), (15, preto)])
    assert r == {"trechos": [], "bordas": []}
    # ponta maior que 0,5 s não barra aqui (é assunto de quadros_pretos), mas fica anotada
    r = _julgar([(30, preto), (60, "imagem")])
    assert r["trechos"] == [] and r["bordas"] == [{"t": [0.0, 1.0], "cor": "#000000"}]
    # preto de propósito do EDL (fade) no meio do filme: a mesma janela de quadros_pretos
    from motor.etapas.montagem import fx as FX
    fade = {"tipo": "fade", "t": 2.2, "dur": 0.6}
    a, b = FX.janela(fade)
    n0, n1 = int(a * FPS) + 1, int(b * FPS) - 1
    partes = [(n0, "imagem"), (n1 - n0, preto), (60, "imagem")]
    assert n1 - n0 > 9 and _julgar(partes, {"fx": [fade]})["trechos"] == [] and len(_julgar(partes)["trechos"]) == 1
    # o fundo do cartão de fecho antes de a logo entrar (0,4 s dentro da camada do fecho)
    fecho = {"motion": [{"id": "f", "modelo": "fecho_logo", "de": 2.0, "ate": 5.0}]}
    partes = [(60, "imagem"), (12, (18, 18, 18)), (78, "cartao")]
    assert _julgar(partes, fecho)["trechos"] == [] and len(_julgar(partes)["trechos"]) == 1


def test_conferencia_le_um_filme_de_verdade(tmp_path):
    """Ponta a ponta com um mp4 sintético: 1 s de imagem, 0,5 s de amarelo chapado, 1 s de imagem."""
    arq = tmp_path / "f.mp4"
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=1",
                        "-f", "lavfi", "-i", "color=c=0xFFB020:s=270x480:r=30:d=0.5", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=1",
                        "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(arq)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-300:]

    class C:
        final, W, H, FPS = arq, 270, 480, 30
        edl = {"motion": [{"id": "hftr1", "modelo": "transicao", "de": 0.6, "ate": 1.9, "props": {"hf": "hf_tr_rabisco"}}]}

        def quadro(self, t):
            return None

        def salvar_quadro(self, img, nome):
            return nome
    res = TCU.checar(C())
    assert res["ok"] is False and res["valor"]["maior_s"] == 0.5
    assert res["valor"]["trechos"][0]["t"] == [1.0, 1.5] and res["valor"]["trechos"][0]["camada"] == "hftr1"
    assert "tela inteira de uma cor só" in res["detalhe"]
    C.final = tmp_path / "g.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(C.final)], check=True)
    assert TCU.checar(C())["ok"] is True


def test_conferencia_registrada_com_rotulo_humano_e_conserto_local():
    assert TCU.ID == "tela_cor_unica" and TCU.BLOQUEIA is True
    assert "tela_cor_unica" in (QA.ids_do_schema() or set())
    assert "tela_cor_unica" in QA.CHECAGENS and QA.CHECAGENS[-1] == "olho_ia"
    assert QA.registradas(QA._BASE, QA.NOVAS_2212, set()) == QA._BASE + ("olho_ia",)      # sem o id no contrato, não entra
    c = {"id": "tela_cor_unica", "ok": False, "bloqueia": True, "detalhe": "",
         "valor": {"trechos": [{"t": [27.33, 27.87], "cor": "#faad1a", "camada": "hftr2", "bloco": "hf_tr_rabisco"}], "maior_s": 0.54}}
    f = MQ.frase(c, 71.9)
    assert f["titulo"] == "Tela de uma cor só" and f["frase"].startswith("A tela fica de uma cor só") and f["quando"] == [27.3]
    assert MQ.acao_recomendada("tela_cor_unica") == "tiro ou encurto a transição que cobre a tela"
    assert "_" not in MQ.nome_curto("tela_cor_unica")
    assert "tela_cor_unica" in CL.IDS_CONSERTAVEIS and "tela_cor_unica" in CL.CHECAGENS_SEM_FALA
    # o conserto: sem reserva do kit, a camada sai (o chicote do vídeo continua); com reserva, volta a do kit no tempo dela
    edl = {"motion": [{"id": "hftr2", "modelo": "transicao", "de": 26.408, "ate": 28.608, "props": {"hf": "hf_tr_rabisco", "corte": 27.356, "fx": "chicote"}},
                      {"id": "trans_B3", "modelo": "transicao", "de": 39.0, "ate": 41.2,
                       "props": {"tipo": "whip", "corte": 40.0, "hf": "hf_tr_rabisco", "kit_de": 39.87, "kit_ate": 40.13, "texto": "X"}},
                      {"id": "rot1", "modelo": "rotulo", "de": 27.0, "ate": 29.0, "props": {"texto": "RECEITA"}}]}
    notas, falta = CT.consertar_tela_cor_unica(edl, {"trechos": c["valor"]["trechos"] + [{"t": [40.0, 40.5], "cor": "#faad1a", "camada": "trans_B3"},
                                                                                         {"t": [50.0, 50.6], "cor": "#ffffff"}]})
    assert [m["id"] for m in edl["motion"]] == ["trans_B3", "rot1"]
    assert edl["motion"][0] == {"id": "trans_B3", "modelo": "transicao", "de": 39.87, "ate": 40.13, "props": {"tipo": "whip", "corte": 40.0}}
    assert len(notas) == 2 and "saiu do filme (o corte fica com «chicote»)" in notas[0] and "ficou a de sempre (whip)" in notas[1]
    assert falta == ["tela de uma cor só em 50,00-50,60 s sem transição gráfica por cima"]
    assert CT.consertar_tela_cor_unica({"motion": []}, None) == ([], [])


# ------------------------------------------------------------------ uma família por filme, texto só onde se desenha, o olho
def _edl_blocos(n: int = 4) -> dict:
    return {"projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 10.0 * n, "origem": {}, "motion": [], "fx": [],
            "blocos": [{"id": f"B{k}", "t0": 10.0 * (k - 1), "t1": 10.0 * k} for k in range(1, n + 1)]}


def _acervo(monkeypatch):
    recs = {b: {"tipo": "transicao", "duracao_padrao": 1.0, "prova": {"ok": True, "pico": 0.5}}
            for b in ("hf_tr_rabisco", "hf_tr_colagem", "hf_tr_flash")}
    recs["hf_tr_parede"] = {"tipo": "transicao", "duracao_padrao": 1.0, "requer_texto": True, "entrada_coberta": True, "prova": {"ok": True}}
    monkeypatch.setattr(OV, "hf_blocos", lambda tipo=None: recs)
    return recs


def test_filme_usa_uma_familia_so_de_transicao_grafica(monkeypatch):
    _acervo(monkeypatch)
    edl = _edl_blocos()
    d = {"blocos": [{"id": "B1", "saida_hf": "hf_tr_flash"}, {"id": "B2", "saida_hf": "hf_tr_rabisco"}, {"id": "B3", "saida_hf": "hf_tr_colagem"}]}
    av = D.aplicar_no_edl(d, edl, hf_estado=lambda: None)
    assert [m["props"]["hf"] for m in edl["motion"]] == ["hf_tr_flash"] * 3      # antes: flash, rabisco e colagem no mesmo filme
    assert [b["saida_hf"] for b in d["blocos"]] == ["hf_tr_flash"] * 3           # a direção guardada acompanha
    assert len(av) == 2 and all("uma família só" in a and "«hf_tr_flash»" in a for a in av)
    assert "«hf_tr_rabisco» trocada" in av[0] and "«hf_tr_colagem» trocada" in av[1] and av == edl["origem"]["avisos"]
    # quem já usa uma só não ganha aviso nem muda
    edl2 = _edl_blocos()
    assert D.aplicar_no_edl({"blocos": [{"id": "B1", "saida_hf": "hf_tr_colagem"}, {"id": "B2", "saida_hf": "hf_tr_colagem"}]}, edl2,
                            hf_estado=lambda: None) == []
    # a família é a da primeira que ENTROU: a que não entra (bloco fora do filme) não escolhe pela seguinte
    edl3 = _edl_blocos()
    av = D.aplicar_no_edl({"blocos": [{"id": "B9", "saida_hf": "hf_tr_flash"}, {"id": "B1", "saida_hf": "hf_tr_rabisco"},
                                      {"id": "B2", "saida_hf": "hf_tr_flash"}]}, edl3, hf_estado=lambda: None)
    assert [m["props"]["hf"] for m in edl3["motion"]] == ["hf_tr_rabisco"] * 2 and sum("uma família só" in a for a in av) == 1
    assert LING.familia_transicao("hf_tr_flash") == "hf_tr_flash" != LING.familia_transicao("hf_tr_rabisco")


def test_texto_so_vai_para_o_bloco_que_o_desenha(monkeypatch):
    _acervo(monkeypatch)
    edl = _edl_blocos()
    D.aplicar_no_edl({"blocos": [{"id": "B1", "saida_hf": "hf_tr_rabisco", "texto_tela": [{"texto": "OFERTA DE HOJE"}]}]}, edl, hf_estado=lambda: None)
    assert "texto" not in edl["motion"][0]["props"]              # antes: o EDL prometia um texto que o rabisco não tem onde pôr
    edl = _edl_blocos()
    D.aplicar_no_edl({"blocos": [{"id": "B1", "saida_hf": "hf_tr_parede", "texto_tela": [{"texto": "OFERTA DE HOJE"}]}]}, edl, hf_estado=lambda: None)
    assert edl["motion"][0]["props"]["texto"] == "OFERTA DE HOJE"
    reg = json.loads((config.RAIZ_REPO / "packages/kit/hyperframes/registro.json").read_text(encoding="utf-8"))["blocos"]
    com_texto = sorted(b for b, r in reg.items() if r.get("tipo") == "transicao" and LING.bloco_desenha_texto(r))
    assert com_texto == ["hf_tr_parede"]


def test_olho_sabe_que_tela_de_uma_cor_so_e_defeito():
    assert olho_ia.VERSAO not in ("o5", "o4", "o3", "o2")
    s = olho_ia.SISTEMA
    assert "feita de propósito" in s and "TRANSIÇÃO GRÁFICA" in s           # o aviso de hoje continua
    assert "tela INTEIRA de uma cor só" in s and "é DEFEITO" in s and "esconder o corte, nunca o filme" in s


def test_a_conferencia_le_o_filme_em_lotes_e_mede_igual(tmp_path, monkeypatch):
    """22/12 (conferência final): o filme inteiro ficava na memória; em lotes a medida é a mesma, quadro a quadro."""
    import subprocess

    import numpy as np

    from motor.etapas.qa import tela_cor_unica as TCU
    arq = tmp_path / "f.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=0.7",
                    "-f", "lavfi", "-i", "color=c=0xFFB020:s=270x480:r=30:d=0.5", "-filter_complex", "[0][1]concat=n=2:v=1:a=0",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(arq)], check=True)
    plano0, cores0 = TCU.quadros_planos(TCU.ler_reduzido(arq, 270, 480))
    monkeypatch.setattr(TCU, "LOTE", 7)                     # 36 quadros em 6 leituras, a última incompleta
    plano, cores = TCU.medir_reduzido(arq, 270, 480)
    assert len(plano) == len(plano0) == 36 and (plano == plano0).all() and np.allclose(cores, cores0)
    assert plano[-10:].all() and not plano[:15].any()
    vazio, _ = TCU.medir_reduzido(tmp_path / "nao_existe.mp4", 270, 480)
    assert len(vazio) == 0                                 # arquivo ilegível: nenhum quadro, sem exceção


def test_o_conserto_da_tela_de_uma_cor_nao_cai_com_relatorio_ou_camada_tortos():
    from motor.etapas import conserto_transicao as CT
    edl = {"motion": [{"id": "x", "modelo": "transicao", "props": {"hf": "hf_tr_rabisco"}},                    # sem de/ate
                      {"id": "hftr2", "modelo": "transicao", "de": 1.0, "ate": 3.0, "props": {"hf": "hf_tr_rabisco"}}]}
    notas, falta = CT.consertar_tela_cor_unica(edl, {"trechos": [{"t": ["a", 2.0]}, {"t": [1.8, 2.4]}]})
    assert len(notas) == 1 and not falta and [m["id"] for m in edl["motion"]] == ["x"]
