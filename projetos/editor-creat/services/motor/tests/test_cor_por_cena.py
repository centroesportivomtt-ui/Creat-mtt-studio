"""Bloco 4 (03/12): cor por cena no caminho padrão.

Cada cena medida na análise recebe a sua correção (look + balanço). Plano que atravessa uma troca de cena na fonte troca de
correção no corte de verdade (ou passa suave, se não há corte seco); o rabo do clipe depois do último quadro-chave fica com a
cena mais próxima; análise antiga sem medição avisa no relatório."""
import json
import subprocess

import numpy as np

from motor import config
from motor.etapas import cor as C

PELE_BGR = (120, 150, 200)


def _img(fundo_bgr, pele=True, h=640, w=360):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = fundo_bgr
    img += (np.random.default_rng(3).integers(0, 6, img.shape)).astype(np.uint8)
    if pele:
        img[250:400, 120:240] = PELE_BGR
    return img


MED_QUENTE = C.medir(_img((90, 100, 112)))           # loja com luz quente (cinza puxado para o laranja), BGR
MED_FRIA = C.medir(_img((112, 100, 90)))             # outra sala, luz fria (cinza puxado para o azul)


def _resolvedor(cenas, kfs=None, ambiente=None):
    from motor.etapas.resolvedor import Resolvedor
    r = Resolvedor.__new__(Resolvedor)
    an = {"sinais": {"cenas": cenas, "rostos": [], "telas": [], "tremor": {"passo": 1.0, "media_px": 0.0, "trechos": []}},
          "derivados": {"trechos": [], "quadros_chave": [{"t": t} for t in (kfs or [])]}, "midia": {"fps": 30}}
    r.an, r.clipe, r.ambiente, r.avisos, r.m = {"a.mp4": an}, {"c1": {"arquivo": "a.mp4"}}, ambiente, [], {}
    r.formato = {"w": 1080, "h": 1920, "fps": 30}
    return r


CENAS = [{"t0": 0.0, "t1": 10.0, "ambiente": "quente-medio", "luz": 0.5, "look": "loja", "medicao": MED_QUENTE},
         {"t0": 10.0, "t1": 18.0, "ambiente": "frio-medio", "luz": 0.4, "look": "rua_dia", "medicao": MED_FRIA}]
KFS = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 9.6, 10.0, 11.0, 12.0, 14.0, 16.0, 18.0]


def test_duas_cenas_medidas_diferentes_dao_correcoes_diferentes():
    r = _resolvedor(CENAS, KFS)
    b1, b2 = r._balanco("c1", 4.0), r._balanco("c1", 14.0)
    assert b1 and b2 and b1 != b2
    assert b1 == C.balanco(MED_QUENTE, "loja") and b2 == C.balanco(MED_FRIA, "rua_dia")
    assert r._cor("c1", 4.0) == "loja" and r._cor("c1", 14.0) == "rua_dia"
    # ganho em RGB: a luz quente pede menos vermelho e mais azul; a fria, o contrário (contra a dominante de cada cena)
    assert b1["ganho"][0] < 1.0 < b1["ganho"][2] and b2["ganho"][2] < 1.0 < b2["ganho"][0]
    # planos da mesma cena: a mesma correção (sem cor pulando entre cortes da mesma cena)
    assert r._balanco("c1", 1.0) == r._balanco("c1", 9.0)


def test_plano_do_caminho_padrao_leva_a_correcao_de_cada_cena():
    r = _resolvedor(CENAS, KFS)
    dentro = r._plano("P1", "b1", 0.0, 3.0, "c1", 2.0)
    assert dentro["cor"] == "loja" and dentro["balanco"] == C.balanco(MED_QUENTE, "loja") and "cor_cenas" not in dentro
    outra = r._plano("P2", "b1", 3.0, 6.0, "c1", 12.0)
    assert outra["cor"] == "rua_dia" and outra["balanco"] == C.balanco(MED_FRIA, "rua_dia")
    atravessa = r._plano("P3", "b1", 6.0, 10.0, "c1", 8.0)          # fonte 8 -> 12 s, a cena troca em 10 s
    assert atravessa["cor"] == "loja" and atravessa["balanco"] == C.balanco(MED_QUENTE, "loja")
    assert atravessa["cor_cenas"] == [{"s": 10.0, "de": 9.6, "cor": "rua_dia", "balanco": C.balanco(MED_FRIA, "rua_dia")}]
    # o pedido fixa o look; o balanço continua sendo o de cada cena
    r.ambiente = "academia"
    p = r._plano("P4", "b1", 6.0, 10.0, "c1", 8.0)
    assert p["cor"] == "academia" and p["cor_cenas"][0]["cor"] == "academia"
    assert p["cor_cenas"][0]["balanco"] == C.balanco(MED_FRIA, "academia")
    import validar
    edl = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text())
    edl["planos"][0].update({k: atravessa[k] for k in ("cor", "balanco", "cor_cenas")})
    assert validar.erros("edl", edl) == []
    edl["planos"][0]["cor_cenas"] = [{"s": 10.0, "cor": "loja", "balanco": {"ganho": [1, 1], "exp": 1.0}}]
    assert validar.erros("edl", edl)


def test_cenas_iguais_nao_viram_troca():
    mesma = [{**CENAS[0]}, {**CENAS[0], "t0": 10.0, "t1": 18.0}]
    r = _resolvedor(mesma, KFS)
    assert "cor_cenas" not in r._plano("P", "b", 0.0, 4.0, "c1", 8.0)


def test_rabo_do_clipe_depois_do_ultimo_quadro_chave_tem_cena():
    """A última cena acaba no último quadro-chave; o arquivo segue até um GOP depois. Antes: look neutro e sem balanço."""
    r = _resolvedor(CENAS, KFS)
    assert r._cor("c1", 18.7) == "rua_dia" and r._balanco("c1", 18.7) == C.balanco(MED_FRIA, "rua_dia")
    assert r._ambiente("c1", 18.7) == "frio-medio"
    assert _resolvedor([], KFS)._cor("c1", 5.0) == "neutro"       # sem cena nenhuma: como antes


def test_sem_quadro_chave_antes_da_cena_o_intervalo_vem_dos_quadros_chave_e_nao_do_tremor():
    """Revisão 03/12, item 9: a cena nova no PRIMEIRO quadro-chave (nenhum antes dela). O começo da janela onde o render procura
    o corte era `b - passo do tremor` (1,0 s, outra grade); agora é o intervalo real entre os quadros-chave (0,5 s aqui).
    Sem quadro-chave nenhum, o passo do tremor continua como queda."""
    kfs = [10.0, 10.5, 11.0, 11.5, 12.0, 12.5]
    p = _resolvedor(CENAS, kfs)._plano("P", "b", 0.0, 4.0, "c1", 8.0)
    assert p["cor_cenas"][0]["s"] == 10.0 and p["cor_cenas"][0]["de"] == 9.5, p["cor_cenas"]
    p = _resolvedor(CENAS, [])._plano("P", "b", 0.0, 4.0, "c1", 8.0)
    assert p["cor_cenas"][0]["de"] == 9.0                                # sem quadros-chave: o passo do tremor (1,0 s)
    p = _resolvedor(CENAS, KFS)._plano("P", "b", 0.0, 4.0, "c1", 8.0)
    assert p["cor_cenas"][0]["de"] == 9.6                                # com quadro-chave antes: ele, como antes


def test_analise_antiga_sem_medicao_avisa_uma_vez():
    antigas = [{"t0": 0.0, "t1": 10.0, "ambiente": "salao"}, {"t0": 10.0, "t1": 18.0, "ambiente": "mesa"}]
    r = _resolvedor(antigas, KFS)
    assert r._balanco("c1", 3.0) is None and r._balanco("c1", 14.0) is None
    assert len([a for a in r.avisos if "sem o balanço" in a]) == 1 and "c1" in r.avisos[0]
    # o look antigo de cada cena continua trocando dentro do plano
    p = r._plano("P", "b", 0.0, 4.0, "c1", 8.0)
    assert p["cor"] == "salao" and p["cor_cenas"] == [{"s": 10.0, "de": 9.6, "cor": "mesa"}]


def test_pesos_corte_seco_e_passagem_suave():
    from motor.etapas.montagem.planos import pesos_cor_cenas, segmento_cor
    ts = 0.5 + np.arange(60) / 30.0                                 # fonte 0,5 -> 2,47 s
    troca = [{"s": 2.0, "de": 1.0, "cor": "rua_dia"}]
    seco, rel = pesos_cor_cenas(troca, ts, lambda k: 0.9 if k == 27 else 0.02)
    assert rel[0]["corte"] == "seco" and rel[0]["quadro"] == 27
    assert seco[0][:27].max() == 0.0 and seco[0][27:].min() == 1.0
    assert segmento_cor(seco, 26) == (0, 0.0) and segmento_cor(seco, 27) == (1, 0.0)
    suave, rel = pesos_cor_cenas(troca, ts, lambda k: 0.05)
    w = suave[0]
    assert rel[0]["corte"] == "gradual"
    assert w[ts <= 1.0].max() == 0.0 and w[ts >= 2.0].min() == 1.0 and np.all(np.diff(w) >= 0)
    j, mix = segmento_cor(suave, 30)                                # 1,5 s: no meio da passagem
    assert j == 0 and 0.4 < mix < 0.6


def _render(p, src, tmp_path, nome):
    from motor.etapas.montagem.planos import render_plano
    saida = tmp_path / "cache" / f"{nome}.mp4"
    saida.parent.mkdir(exist_ok=True)
    info = render_plano(p, str(src), 0.0, str(saida), {"w": 180, "h": 320, "fps": 30}, nice=0)
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(saida), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         check=True, capture_output=True).stdout
    return info, np.frombuffer(raw, np.uint8).reshape(-1, 320, 180, 3).astype(np.float32)


def test_render_troca_a_correcao_no_corte_real(tmp_path):
    """Fonte com corte seco em 1,4 s (quente -> fria); a análise só viu a cena nova no quadro-chave de 2,0 s. O plano
    (fonte 0,5 -> 2,5 s) sai com a correção da cena 1 até o corte e a da cena 2 depois dele, quadro a quadro."""
    from motor.etapas.montagem.planos import chave_plano, plano_de_fundo
    src = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=0x966E5A:s=360x640:r=30:d=1.4",
                    "-f", "lavfi", "-i", "color=c=0x506E96:s=360x640:r=30:d=1.6",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1,drawbox=x=120:y=250:w=120:h=150:color=0xC89678:t=fill",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    b1, b2 = C.balanco(MED_QUENTE, "loja"), C.balanco(MED_FRIA, "rua_dia")
    base = {"id": "P", "t0": 0.0, "t1": 2.0, "fonte": "a", "s0": 0.5, "estab": "nao"}
    so1 = {**base, "cor": "loja", "balanco": b1}
    so2 = {**base, "cor": "rua_dia", "balanco": b2}
    por_cena = {**so1, "cor_cenas": [{"s": 2.0, "de": 1.0, "cor": "rua_dia", "balanco": b2}]}
    info, f = _render(por_cena, src, tmp_path, "cena")
    _, f1 = _render(so1, src, tmp_path, "so1")
    _, f2 = _render(so2, src, tmp_path, "so2")
    corte = info["cor_cenas"][0]
    assert corte["corte"] == "seco" and abs(corte["quadro"] - 27) <= 1, corte   # (1,4 - 0,5) x 30 = quadro 27
    k = corte["quadro"]
    def dif(a, b):
        return float(np.abs(a - b).mean())
    assert dif(f2[k + 3], f1[k + 3]) > 4.0                           # as duas correções são diferentes de verdade
    assert max(dif(f[i], f1[i]) for i in range(2, k - 2)) < 1.5      # antes do corte: a correção da cena 1
    assert max(dif(f[i], f2[i]) for i in range(k + 2, len(f) - 2)) < 1.5   # depois do corte: a da cena 2
    # a revisão de cor (quadro do meio, k=30) registra a correção que o quadro recebeu
    assert info["cor"]["look"] == "rua_dia" and info["cor"]["balanco"] == b2
    # cor_cenas entra na chave do cache; o fundo da "pessoa dentro da cena" carrega a troca junto
    fmt = {"w": 180, "h": 320, "fps": 30}
    assert chave_plano(por_cena, ["x"], fmt) != chave_plano(so1, ["x"], fmt)
    fundo = {k_: por_cena[k_] for k_ in ("fonte", "s0", "cor", "balanco", "cor_cenas")}
    assert plano_de_fundo({**base, "cena": {"fundo": fundo}})["cor_cenas"] == por_cena["cor_cenas"]
