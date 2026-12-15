"""Releitura do editor, onda 3 (15/12): as regras do dono deixam de só avisar e ganham CONSERTO automático, calibrado.

(a) estabilização: o plano que ondula ou estica borda é refeito (vidstab com zoom fixo, LK com suavização mais forte ou só por
    translação); nunca borda preta. (b) voz natural: a cama de ambiente acompanha o fundo da fala (não some entre os trechos,
    no máximo 3 dB de salto), na montagem e no conserto. (c) pele: giro de matiz só na pele medida no rosto, fora do look que é
    escolha da direção. (d) as réguas de voz natural e de pele calibradas nos casos reais (os falsos de 15/12 viram teste).
Tudo sintético: nenhum material de cliente."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from motor import config
from motor.etapas import conserto_local as CL
from motor.etapas.montagem import planos as PL

SR = 48000


# ================================================================ (a) estabilização
precisa_vidstab = pytest.mark.skipif(not PL.tem_vidstab(), reason="ffmpeg desta máquina sem libvidstab")


def test_transbordo_conta_o_canto_que_sai_da_regiao():
    W, H, ww, wh = 540, 960, 560, 990
    sc = 1.0
    A = np.array([[sc, 0.0], [0.0, sc]])
    b = np.array([ww / 2, wh / 2]) - A @ np.array([W / 2, H / 2])
    assert PL.transbordo_px(A, b, ww, wh, W, H) == 0.0                      # janela centrada, menor que a região: dentro
    th = np.radians(3.0)                                                     # o mesmo quadro girado 3 graus: canto fora
    R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]) * sc
    b2 = np.array([ww / 2, wh / 2]) - R @ np.array([W / 2, H / 2])
    assert PL.transbordo_px(R, b2, ww, wh, W, H) > 5.0                      # ~25 px de giro no canto contra 10 de margem


def _caminho(n=90, giro=0.0, treme=0.0, seed=3):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / 30
    x = treme * np.sin(2 * np.pi * 5 * t) + rng.normal(0, 0.3, n)
    y = treme * np.cos(2 * np.pi * 4 * t) + rng.normal(0, 0.3, n)
    r = giro * np.sin(2 * np.pi * 3 * t)
    return np.stack([x, y, r], 1)


def test_guarda_lk_giro_que_transborda_vai_so_por_translacao():
    c = _caminho(giro=0.01, treme=3.0)
    sel = np.arange(len(c))
    # transbordo de mentira: qualquer giro amostra fora, em qualquer zoom (15/12, fechamento: o próximo zoom e o giro em parte
    # vêm antes; só translação é o último recurso)
    tb = lambda d, mult: float(np.max(np.abs(d[:, 2]))) * 520.0 + (1.0 if np.any(d[:, 2] != 0) else 0.0)   # noqa: E731
    g = PL.guarda_lk(c, sel, 540.0, 960.0, 1.0, (1.0, 1.05, 1.10, 1.16), 540, tb)
    assert g["translacao"] is True and g["transbordo_px"] <= PL.TRANSBORDO_MAX_PX
    assert np.all(g["d"][:, 2] == 0.0) and any("só translação" in n for n in g["notas"])


def test_guarda_lk_sem_transbordo_mantem_o_giro():
    c = _caminho(giro=0.004, treme=2.0)
    g = PL.guarda_lk(c, np.arange(len(c)), 540.0, 960.0, 1.0, (1.0, 1.05, 1.10, 1.16), 540, lambda d, m: 0.0)
    assert g["translacao"] is False and np.any(g["d"][:, 2] != 0.0) and g["sig"] == PL.SIG_PADRAO


def test_guarda_lk_ondulando_tenta_suavizacao_mais_forte(monkeypatch):
    c = _caminho(treme=6.0)
    jits = {PL.SIG_PADRAO: 3.0, PL.SIG_FORTE: 1.0}
    original = PL.correcao
    usados = []

    def correcao(cam, sig, mx, my, mrot=0.010):
        usados.append(sig)
        return original(cam, sig, mx, my, mrot)
    monkeypatch.setattr(PL, "correcao", correcao)
    monkeypatch.setattr(PL, "jitter", lambda cam, esc: jits[usados[-1]])
    g = PL.guarda_lk(c, np.arange(len(c)), 540.0, 960.0, 1.0, (1.0, 1.05, 1.10, 1.16), 540, lambda d, m: 0.0)
    assert g["sig"] == PL.SIG_FORTE and g["jit"] == 1.0 and any("suavização mais forte" in n for n in g["notas"])


@precisa_vidstab
def test_vidstab_que_respira_e_refeito_com_zoom_fixo(tmp_path):
    """O zoom adaptativo do vidstab (optzoom=2) pulsa: a régua da conferência (estab_borda.ondulacao) mede 3,5 px de respiração
    no clipe que saía antes (acima do limite de 3 px). Agora a montagem mede, refaz com zoom fixo e a mesma régua dá ~0."""
    from motor.etapas.qa import estab_borda as EB
    from tests.test_estab_cor_hdr import FMT, _plano, _tremido
    src, out = tmp_path / "t.mp4", tmp_path / "o.mkv"
    _tremido(src, 6, n=90)
    info = PL.render_plano(_plano(estab="sim", estab_metodo="vidstab", t1=2.5), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "vidstab" and info["jit_depois"] < 1.0
    q = EB.ler_cinza(out, 0.2, 2.1, 270, 480)
    passos = EB.passos_afim(q)
    passos[:, 2] -= EB.zoom_planejado({"t0": 0, "t1": 2.5, "enquadre": None}, 0.2, len(q), 30)
    on = EB.ondulacao(passos, 30, escala_px=1080 / 270, meia_altura_px=960)
    assert on["escala_px"] <= EB.ESCALA_PX and on["tremor_px"] <= EB.ONDA_PX, on


@precisa_vidstab
def test_vidstab_com_borda_preta_nunca_chega_ao_filme(tmp_path, monkeypatch):
    """vidstab que devolve preenchimento preto dentro da área visível (aqui forçado: 1/5 da largura na esquerda) é recusado
    (as duas tentativas) e o plano vai pelo LK guardado: nenhuma coluna preta na saída. Antes, o tremor medido caía e o
    vidstab valia com a faixa preta e tudo."""
    import cv2

    from tests.test_estab_cor_hdr import FMT, _plano, _tremido
    src, out = tmp_path / "t.mp4", tmp_path / "o.mkv"
    _tremido(src, 6, n=60)
    real = PL.vidstab

    def com_faixa(n, w, h, fps, pega, recebe=None, **k):
        def pinta(i, q):
            q = q.copy()
            q[:, : w // 5] = 0
            recebe(i, q)
        return real(n, w, h, fps, pega, pinta, **k)
    monkeypatch.setattr(PL, "vidstab", com_faixa)
    info = PL.render_plano(_plano(estab="sim", estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "lk", info
    cap = cv2.VideoCapture(str(out))
    pretos = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        pretos += int((fr[:, :8].max(axis=2) <= 6).mean() > 0.5)
    cap.release()
    assert pretos == 0


def test_preto_novo_nao_conta_o_que_a_fonte_ja_tinha():
    fonte = np.full((100, 100, 3), 120, np.uint8)
    fonte[:, :20] = 0                                      # camisa preta / banco do carro na beira: já era preto
    saida = fonte.copy()
    assert PL.preto_novo(saida, fonte) == 0.0
    saida[:, 80:] = 0                                      # preenchimento novo do vidstab
    assert PL.preto_novo(saida, fonte) == pytest.approx(0.2, abs=0.02)


# ================================================================ (b) voz natural na montagem (mix)
def _nivel(db):
    return 10 ** (db / 20)


PECAS = [("V1", "a", 0.5, 4.0, -40.0), ("V2", "b", 4.8, 8.3, -54.0), ("V3", "a", 9.1, 12.5, -41.0)]


def _voz_montada(n):
    """A pista de voz como sai de montar_voz: cada peça com o fundo da gravação dela e palavras por cima; zero entre as peças."""
    rng = np.random.default_rng(5)
    voz = np.zeros(n, np.float32)
    palavras = []
    for _, _, a, b, piso in PECAS:
        i, j = int(a * SR), int(b * SR)
        voz[i:j] += (rng.standard_normal(j - i) * _nivel(piso)).astype(np.float32)
        t, k = a + 0.1, 0
        while t + 0.35 <= b - 0.1:
            pi, pj = int(t * SR), int((t + 0.35) * SR)
            voz[pi:pj] += (rng.standard_normal(pj - pi) * _nivel(-20) * np.sin(np.linspace(0, np.pi, pj - pi)) ** 0.5).astype(np.float32)
            palavras.append([round(t, 3), round(t + 0.35, 3), f"p{len(palavras)}", 0])
            t += 0.35 + (0.3 if k % 2 == 0 else 0.6)
            k += 1
    return voz, palavras


def _edl_voz(palavras, tom_sala=None):
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 13.0, "fontes": {},
            "voz": [{"id": i, "fonte": f, "s0": a, "s1": b, "t0": a, "t1": b} for i, f, a, b, _ in PECAS],
            "planos": [], "motion": [], "legendas": {"palavras": palavras}, "trilha": {"chave": None}, "sfx": [],
            "master": {"lufs": -14, "tp": -1.0}, "tom_sala": tom_sala}


def _fundos(stems):
    """(piso de cada peça nas pausas, nível do vão entre peças) da soma voz + direto + ambiente, em dB."""
    import soundfile as sf
    soma = None
    for nome in ("voz", "direto", "ambiente"):
        x, _ = sf.read(stems[nome], dtype="float32", always_2d=True)
        soma = x.mean(1) if soma is None else soma + x.mean(1)

    def db(a, b):
        s = soma[int(a * SR):int(b * SR)]
        return 20 * np.log10(np.sqrt(np.mean(s.astype(np.float64) ** 2)) + 1e-12)
    pisos = [db(a + 0.47, a + 0.73) for _, _, a, _, _ in PECAS]           # 1a pausa de 0,3 s de cada peça (sem as pontas)
    vaos = [db(PECAS[i][3] + 0.1, PECAS[i + 1][2] - 0.1) for i in range(len(PECAS) - 1)]
    return pisos, vaos


def test_mix_casa_a_cama_com_o_fundo_da_fala(tmp_path):
    """Sem tom de sala no EDL (o comunicado de 15/12) o vão entre as peças caía no piso rosa de -66 dB. Agora a cama nasce do
    fundo da voz e segue o fundo LOCAL (fechamento da onda, 15/12): o vão fica no nível das peças vizinhas (nenhum buraco), e a
    peça limpa (V2, -54 dB) não ganha o fundo das sujas (-40 dB): sobe no máximo ~3,5 dB do que tinha."""
    from motor.etapas.montagem import mix as MX
    n = int(13.0 * SR)
    voz, palavras = _voz_montada(n)
    z = np.zeros((n, 2), np.float32)
    rel = MX.mixar(_edl_voz(palavras), voz, z, z.copy(), None, tmp_path / "mix", codec=lambda a: a)
    pisos, vaos = _fundos(rel["stems"])                                     # (o master muda o ganho de tudo junto: só diferenças)
    assert pisos[0] - pisos[1] >= 10.0 and pisos[2] - pisos[1] >= 10.0, pisos  # a peça limpa segue limpa (-54 contra -40/-41)
    assert abs(pisos[0] - pisos[2]) <= 3.0, pisos
    for k, vao in enumerate(vaos):                                          # o vão nunca cai abaixo das duas peças vizinhas
        assert vao >= min(pisos[k], pisos[k + 1]) - 3.0, (pisos, vaos)


def test_mix_cama_do_tom_de_sala_sobe_ate_o_fundo(monkeypatch):
    """Com tom de sala (a academia de 15/12: cama -52 dB sob um fundo de voz de -38 a -40 dB) a cama sobe até o maior fundo."""
    from motor.etapas.montagem import mix as MX
    n = int(13.0 * SR)
    voz, palavras = _voz_montada(n)
    rng = np.random.default_rng(1)
    amb = (rng.standard_normal((n, 2)) * _nivel(-52)).astype(np.float32)
    nova, rel = MX.casar_cama(amb, voz, _edl_voz(palavras, {"fonte": "a", "s0": 0, "s1": 2, "db": -52}), n)
    cama = rel["cama"]
    assert cama["origem"] == "tom de sala" and cama["alvo_db"] == pytest.approx(cama["maior_fundo_db"] + MX.CAMA_FOLGA_DB, abs=0.01)
    assert -41.0 < cama["alvo_db"] < -37.0
    # 15/12 (fechamento): sob cada peça, o nível dela (medido na soma mono, como a conferência ouve); sob a peça limpa (V2), o
    # tom de sala fica perto do que a direção pediu, sem subir ao fundo das outras
    for pid, _, a, b, _ in PECAS:
        trecho = nova[int((a + 0.3) * SR):int((b - 0.3) * SR)]
        assert MX._rms_mono_db(trecho) == pytest.approx(max(cama["alvos_pecas_db"][pid], cama["antes_db"]), abs=0.6), pid


def test_cama_nunca_desce_o_que_a_direcao_pediu_nem_passa_do_teto():
    from motor.etapas.montagem import mix as MX
    n = int(13.0 * SR)
    voz, palavras = _voz_montada(n)
    rng = np.random.default_rng(2)
    alta = (rng.standard_normal((n, 2)) * _nivel(-30)).astype(np.float32)
    nova, rel = MX.casar_cama(alta, voz, _edl_voz(palavras, {"fonte": "a", "s0": 0, "s1": 2, "db": -30}), n)
    assert nova is alta and "ganho_db" not in rel["cama"]                 # pedida acima do fundo: fica como está
    ruidosa = (voz * 30).astype(np.float32)                                # fundo de -10 dB: acima do teto, a cama para no teto
    _, rel = MX.casar_cama(np.zeros((n, 2), np.float32), ruidosa, _edl_voz(palavras), n)
    assert rel["cama"]["alvo_db"] == MX.TETO_CAMA_DB and "teto" in rel["cama"]


# ================================================================ (b) régua de voz natural calibrada
def _stems_sem_pausa(tmp_path):
    """Uma fonte só, fundo real -60 dB. V1 é fala corrida (palavra colada na palavra: nenhuma pausa, o percentil 10 da peça
    mede a fala, -33 dB);
    V2 e V3 têm pausas de verdade. O comunicado de 15/12 deu assim 4 saltos falsos de 11 a 18 dB."""
    import soundfile as sf
    rng = np.random.default_rng(9)
    n = int(13.0 * SR)
    voz = (rng.standard_normal(n) * _nivel(-60)).astype(np.float32)
    voz[: int(0.4 * SR)] = 0
    pal = []
    for pid, a, b, vao in (("V1", 0.5, 4.0, 0.0), ("V2", 4.6, 8.0, 0.4), ("V3", 8.6, 12.0, 0.4)):
        t = a + 0.05
        while t + 0.3 <= b - 0.05:
            i, j = int(t * SR), int((t + 0.3) * SR)
            voz[i:j] += (rng.standard_normal(j - i) * _nivel(-20) * np.sin(np.linspace(0, np.pi, j - i)) ** 0.5).astype(np.float32)
            pal.append([round(t, 3), round(t + 0.3, 3), f"p{len(pal)}", 0])
            t += 0.3 + vao
    amb = (rng.standard_normal(n) * _nivel(-60)).astype(np.float32)
    for a, b in ((0.5, 4.0), (4.6, 8.0), (8.6, 12.0)):
        amb[int(a * SR):int(b * SR)] = 0
    sf.write(tmp_path / "voz.wav", voz, SR)
    sf.write(tmp_path / "amb.wav", amb, SR)
    edl = {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 13.0, "fontes": {},
           "voz": [{"id": i, "fonte": "a", "s0": a, "s1": b, "t0": a, "t1": b} for i, a, b in (("V1", 0.5, 4.0), ("V2", 4.6, 8.0), ("V3", 8.6, 12.0))],
           "planos": [], "motion": [], "legendas": {"palavras": pal}, "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}}
    return edl, {"voz": str(tmp_path / "voz.wav"), "ambiente": str(tmp_path / "amb.wav")}


def test_voz_natural_peca_sem_pausa_nao_vira_salto_falso(tmp_path, dados):
    from motor.etapas import qa
    edl, stems = _stems_sem_pausa(tmp_path)
    ch = qa.conferir(tmp_path / "final.mp4", edl, config.carregar(), stems=stems, so=["voz_natural"])["checagens"][0]
    assert ch["ok"], ch["detalhe"]
    assert not ch["valor"]["saltos"]


# ================================================================ (c) pele
def _rosto_magenta(ang=152.0):
    """Quadro 540x960: parede azul e um rosto (elipse) com a pele num ângulo do vetorscópio dado (magenta demais)."""
    import cv2
    img = np.full((960, 540, 3), (150, 90, 60), np.uint8)               # azul acinzentado (BGR): fora da faixa de pele
    th = np.radians(ang)
    y, croma = 150.0, 40.0
    cr, cb = 128 + croma * np.sin(th), 128 + croma * np.cos(th)
    pele = cv2.cvtColor(np.array([[[y, cr, cb]]], np.uint8), cv2.COLOR_YCrCb2BGR)[0, 0]
    cv2.ellipse(img, (270, 300), (90, 120), 0, 0, 360, [int(c) for c in pele], -1)
    return img, [[(270 - 90) / 540, (300 - 120) / 960, 180 / 540, 240 / 960]]


def test_pele_magenta_medida_no_rosto_e_girada_ate_a_faixa():
    from motor.etapas import cor as CR
    img, rostos = _rosto_magenta(152.0)
    med, ancorada = PL.medir_pele_no_rosto(img, rostos)
    assert ancorada and not CR.pele_ok(med["pele"])
    fr = float((PL.mascara_giro_pele(img, med["pele"]["angulo"]) > 0.5).mean())
    dec = PL.decidir_pele(med, ancorada, "loja", fr)
    assert dec["giro"] < 0 and dec["alvo"] == CR.PELE_FAIXA[1] - PL.PELE_MARGEM
    out = PL.girar_pele(img, dec["giro"], dec["angulo"])
    depois, _ = PL.medir_pele_no_rosto(out, rostos)
    assert CR.pele_ok(depois["pele"]) and abs(depois["pele"]["angulo"] - dec["alvo"]) < 3.0
    assert np.array_equal(out[:100, :100], img[:100, :100])                # a parede não muda


@pytest.mark.parametrize("caso,motivo", [("look", "escolha de cor da direção"), ("sem_rosto", "sem rosto"),
                                         ("longe", "não permite"), ("cenario", "cenário tem a cor da pele")])
def test_pele_que_nao_se_gira(caso, motivo):
    img, rostos = _rosto_magenta(152.0 if caso != "longe" else 168.0)
    med, ancorada = PL.medir_pele_no_rosto(img, rostos if caso != "sem_rosto" else None)
    look = "palco" if caso == "look" else "loja"
    fr = 0.4 if caso == "cenario" else 0.05
    dec = PL.decidir_pele(med, ancorada, look, fr)
    assert dec["giro"] == 0.0 and motivo in dec["motivo"], dec


def test_looks_de_escolha_da_direcao():
    assert PL.look_de_escolha("palco") and PL.look_de_escolha("rua_noite") and PL.look_de_escolha("matriz_memoria")
    assert PL.look_de_escolha("frio") and PL.look_de_escolha("salao")
    assert not PL.look_de_escolha("loja") and not PL.look_de_escolha("academia") and not PL.look_de_escolha("neutro")


class _Conf:
    def __init__(self, itens):
        self.cor = itens
        self.edl = {"planos": [{"id": i["plano"]} for i in itens]}


def _item(plano, ang, fracao, **k):
    pele = {"angulo": ang, "sat": 0.2, "fracao": fracao, "rgb": [0.5, 0.3, 0.3]}
    return {"plano": plano, "look": k.pop("look", "academia"), "antes": {"pele": pele, "p50": 0.4}, "depois": {"pele": pele, "p50": 0.4}, **k}


def test_cor_medida_parede_com_cor_de_pele_nao_e_pele():
    """p_2455ef3278 v14 P00 (15/12): "pele a 102°" com a máscara cobrindo 53% do quadro era a parede vermelha da academia."""
    from motor.etapas.qa import cor_medida as CM
    r = CM.checar(_Conf([_item("P00", 102.5, 0.53)]))
    assert r["ok"] and "cenário" in r["detalhe"]


def test_cor_medida_pele_no_rosto_fora_da_faixa_avisa_e_look_da_direcao_nao():
    from motor.etapas.qa import cor_medida as CM
    assert not CM.checar(_Conf([_item("P01", 150.0, 0.6, pele_ancora="rosto")]))["ok"]
    assert CM.checar(_Conf([_item("P02", 150.0, 0.04, pele_ancora="rosto", look="palco", look_de_escolha=True)]))["ok"]
    assert CM.checar(_Conf([_item("P03", 150.0, 0.04, pele_ancora="quadro")]))["ok"]


# ================================================================ conserto rápido
def _edl_planos():
    return {"versao": "1", "projeto": "p", "duracao": 9.0, "formato": {"w": 1080, "h": 1920, "fps": 30},
            "voz": [{"id": "V1", "fonte": "a", "s0": 0.0, "s1": 4.0, "t0": 0.0, "t1": 4.0}],
            "planos": [{"id": "P1", "fonte": "a", "s0": 10.0, "t0": 0.0, "t1": 3.0, "estab": "auto"},
                       {"id": "P2", "fonte": "a", "s0": 13.0, "t0": 3.0, "t1": 6.0, "estab": "auto"},       # mesmo take de P1
                       {"id": "P3", "fonte": "b", "s0": 2.0, "t0": 6.0, "t1": 9.0, "estab": "auto"}],
            "legendas": {"palavras": [], "y": 0.62}, "tom_sala": {"fonte": "a", "s0": 50.0, "s1": 52.0, "db": -48}}


def _qa(*checagens):
    return {"checagens": list(checagens)}


ESTAB = {"id": "estab_borda", "ok": False, "bloqueia": False,
         "valor": {"planos": [{"plano": "P2", "ondulacao": {"tremor_px": 6.0, "escala_px": 1.0}},
                              {"plano": "P3", "ondulacao": {"tremor_px": 0.5, "escala_px": 1.0}}],
                   "limiares": {"onda_px": 2.0, "escala_px": 3.0}}}
VOZ = {"id": "voz_natural", "ok": False, "bloqueia": False,
       "valor": {"buracos": [{"t": 4.0, "vao_db": -52.0, "piso_db": -39.0}], "saltos": []}}
ZONA = {"id": "zona_segura", "ok": False, "bloqueia": True, "valor": {}}


def test_conserto_reestabiliza_o_take_que_ondula_junto_do_que_barrou():
    # 15/12 (fechamento): só quando a própria estab_borda barra (com o bloqueio ligado depois do gabarito)
    edl = _edl_planos()
    novo, feitos, restantes = CL.consertar(edl, _qa(ZONA, {**ESTAB, "bloqueia": True}))
    pl = {p["id"]: p for p in novo["planos"]}
    assert pl["P2"]["estab"] == "sim" and pl["P2"]["estab_zoom"] == CL.ESTAB_ZOOM_CONSERTO
    assert pl["P1"]["estab_zoom"] == CL.ESTAB_ZOOM_CONSERTO                 # o take contínuo inteiro, sem salto de escala
    assert "estab_zoom" not in pl["P3"] and any("reestabilizado" in f for f in feitos)
    assert edl["planos"][1].get("estab_zoom") is None                       # o EDL de entrada fica igual


def test_conserto_reestabiliza_quando_a_regra_barra_sozinha():
    edl = _edl_planos()
    edl["planos"][1]["estab_zoom"] = 1.10
    edl["planos"][0]["estab_zoom"] = 1.10
    novo, feitos, restantes = CL.consertar(edl, _qa({**ESTAB, "bloqueia": True}))
    assert {p["id"]: p.get("estab_zoom") for p in novo["planos"]}["P2"] == pytest.approx(1.14)
    assert "estab_borda" not in restantes


def test_conserto_estab_no_zoom_maximo_volta_como_restante():
    edl = _edl_planos()
    for p in edl["planos"][:2]:
        p["estab_zoom"] = CL.ESTAB_ZOOM_MAX
    novo, feitos, restantes = CL.consertar(edl, _qa({**ESTAB, "bloqueia": True}))
    assert "estab_borda" in restantes and "zoom máximo" in CL.DIAGNOSTICO["estab_borda"]


def test_conserto_sobe_o_tom_de_sala_o_buraco_medido():
    edl = _edl_planos()
    voz = {**VOZ, "bloqueia": True}                                         # 15/12 (fechamento): só quando a própria voz_natural barra
    novo, feitos, _ = CL.consertar(edl, _qa(ZONA, voz))
    assert novo["tom_sala"]["db"] == CL.TETO_TOM_SALA_DB                    # -48 + 13 = -35, limitado ao teto de -36
    edl["tom_sala"]["db"] = -60
    novo, feitos, _ = CL.consertar(edl, _qa(ZONA, voz))
    assert novo["tom_sala"]["db"] == pytest.approx(-47.0) and any("tom de sala sobe" in f for f in feitos)


def test_conserto_sem_tom_de_sala_procura_trecho_sem_fala(monkeypatch):
    edl = _edl_planos()
    edl["tom_sala"] = None
    monkeypatch.setattr(CL, "_novo_tom_sala", lambda e, f: {**e["tom_sala"], "s0": 30.0, "s1": 32.0})
    voz = {**VOZ, "bloqueia": True}
    novo, feitos, _ = CL.consertar(edl, _qa(ZONA, voz), fontes=object())
    assert novo["tom_sala"]["difuso"] is True and novo["tom_sala"]["s0"] == 30.0
    novo, feitos, _ = CL.consertar(copy.deepcopy(edl), _qa(ZONA, voz))     # sem fontes: não inventa, diz por quê
    assert novo["tom_sala"] is None and "fundo da própria voz" in CL.DIAGNOSTICO["voz_natural"]


def test_avisos_das_regras_sozinhos_nao_viram_versao():
    edl = _edl_planos()
    novo, feitos, restantes = CL.consertar(edl, _qa(ESTAB, VOZ))
    assert not feitos and novo == edl
