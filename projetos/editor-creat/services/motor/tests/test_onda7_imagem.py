"""16/12 (onda 7, ordem do dono: "nada sai errado"), frente da imagem: legenda que lê em todo quadro e estabilização sem borda
e sem ondular. Cada teste falha no código anterior e passa no novo; os números vêm do caso real (Super Kal p_89aa45e10e, v9).

Legenda (legenda_contraste avisou 13 de 24 amostras abaixo de 3:1):
- causa, conferida renderizando o kit sobre os quadros reais: a palavra FALADA ganhava a cor do destaque (vermelho) sem o contorno
  que o motor mediu e mandou (o contorno só entrava na chave). Agora todo modelo de legenda leva o contorno de leitura
  (packages/kit/kit/destaque.js, cssLeitura). Sobre os quadros reais da v9: antes 1,1 a 2,6:1, depois 4,51 a 11,85:1;
- a régua (mediana do anel) contava o antisserrilhado letra x contorno como fundo e dava 4,24:1 onde o contorno é preto puro.
Estabilização (estab_borda avisou borda preta em 2 planos e ondulação em 10):
- P01 (C01 1,06 s, fonte 2160x3840, rosto em x = 0,22): a janela estabilizada ficava colada na beira esquerda da fonte, a correção
  para a esquerda era cortada e o giro amostrava 10,1 px fora em todo zoom: "só translação", 6,78 px de tremor. Refeito da fonte
  real com o código novo: zoom 1,16 com o giro inteiro, 1,85 px previstos; na régua da conferência, 11,32 -> 3,44 px de tremor e
  20,4 -> 6,1 px de escala (a escala da fonte, que nenhum estabilizador corrigia, agora é corrigida no LK);
- a "borda preta na base" de P01 e P02 era o banco do carro (preto que entra fundo e em diagonal), não preenchimento.
"""
import json
import math
import pathlib
import shutil
import subprocess

import numpy as np
import pytest

KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"


# ---------------------------------------------------------------- estabilização: a janela não cola na beira da fonte
def test_janela_estabilizada_fica_com_folga_dos_dois_lados_no_p01():
    from motor.etapas.montagem import planos as PL
    fw, fh = 2160.0, 3840.0                                # fonte vertical do C01 (iPhone 4K de pé)
    ww0, wh0 = 2160.0, 3840.0                              # enquadre zoom 1,0 de 1080x1920 numa fonte 9:16 = a fonte inteira
    cx, cy, ww, wh = PL.centro_da_janela(0.22, 0.477, ww0, wh0, 1.10, fw, fh)
    folga = (ww0 - ww) / 2                                 # 98,2 px de cada lado com o zoom 1,10
    assert ww == pytest.approx(1963.6, abs=0.1)
    # antes: centro preso pela janela MENOR (x = ww/2 = 981,8): beira esquerda em 0, nenhuma folga para a correção nem para o giro
    assert cx - ww / 2 == pytest.approx(folga, abs=0.1)
    assert fw - (cx + ww / 2) == pytest.approx(folga, abs=0.1)
    # sem estabilização (mult 1) a conta é a de sempre: rosto à esquerda numa fonte larga continua à esquerda
    cx1, _, ww1, _ = PL.centro_da_janela(0.22, 0.5, 1215.0, 2160.0, 1.0, 3840.0, 2160.0)
    assert ww1 == 1215.0 and cx1 == pytest.approx(0.22 * 3840.0)


def _textura(w, h, seed=7):
    import cv2
    rng = np.random.default_rng(seed)
    base = rng.uniform(0, 255, (h, w)).astype(np.float32)
    base = cv2.GaussianBlur(base, (0, 0), 2.5)
    base = (base - base.min()) / (base.max() - base.min()) * 150 + 50
    for _ in range(140):
        x, y = rng.integers(0, w - 40), rng.integers(0, h - 30)
        cv2.rectangle(base, (int(x), int(y)), (int(x) + 24, int(y) + 16), float(rng.uniform(30, 230)), -1)
    return base


def _fonte_tremida(tmp_path, n=75, w=432, h=768):
    """Fonte VERTICAL (como o C01) com tremor de mão: translação +-7 px, giro +-0,012 rad e escala +-2% (o celular indo e
    voltando), em frequências de tremor (2 a 3,3 Hz) sobre uma cena parada."""
    import cv2
    base = _textura(w + 160, h + 160)
    cx0, cy0 = (w + 160) / 2, (h + 160) / 2
    quadros = []
    for i in range(n):
        t = i / 30
        dx, dy = 7 * math.sin(2 * math.pi * 3.1 * t), 6 * math.cos(2 * math.pi * 2.3 * t)
        th = 0.012 * math.sin(2 * math.pi * 2.0 * t + 0.7)
        z = 1 + 0.02 * math.sin(2 * math.pi * 3.3 * t)
        M = cv2.getRotationMatrix2D((cx0, cy0), math.degrees(th), z)
        M[:, 2] += (dx, dy)
        img = cv2.warpAffine(base, M, (w + 160, h + 160), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        q = img[80:80 + h, 80:80 + w]
        quadros.append(np.repeat(q[:, :, None], 3, 2).clip(0, 255).astype(np.uint8))
    out = tmp_path / "tremida.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", "30", "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    p.communicate(b"".join(q.tobytes() for q in quadros))
    assert p.returncode == 0
    return out


def test_plano_com_rosto_na_beira_estabiliza_com_giro_e_escala(tmp_path):
    """O caso do P01 em miniatura: fonte vertical inteira como janela (zoom 1,0) e o rosto em x = 0,22. Antes: "só translação"
    (o giro amostrava fora em todo zoom) e nenhuma correção de escala. Agora: o giro inteiro cabe, a escala é corrigida e a
    saída é medida com a régua da conferência antes de gravar."""
    from motor.etapas.montagem import planos as PL
    from motor.etapas.qa import estab_borda as EB
    src = _fonte_tremida(tmp_path)
    p = {"id": "P01", "t0": 0.0, "t1": 2.5, "fonte": "C01", "s0": 0.0, "vel": 1.0, "estab": "sim", "estab_metodo": "lk",
         "enquadre": [[0, 1.0, 0.22, 0.477], [1, 1.0, 0.22, 0.477]], "cor": "neutro"}
    # fecho de 16/12: EDL de antes da onda 7 (sem o contrato) monta como sempre montou: "só translação", sem escala nem medida
    velho = PL.render_plano(p, str(src), 0.0, str(tmp_path / "velho.mkv"), {"w": 216, "h": 384, "fps": 30}, nice=0)
    assert any("só translação" in x for x in velho["estab_guarda"]["notas"]) and "escala" not in velho["estab_guarda"]
    assert "medido_saida" not in velho["estab_guarda"]
    p = {**p, "estab_v": PL.ESTAB_VERSAO}                            # o que a montagem põe no plano do EDL da onda 7
    saida = tmp_path / "p01.mkv"
    info = PL.render_plano(p, str(src), 0.0, str(saida), {"w": 216, "h": 384, "fps": 30}, nice=0)
    g = info["estab_guarda"]
    assert info["estab"] and info["estab_metodo"] == "lk"
    assert g["translacao"] is False and g["giro"] == 1.0, g          # antes: só translação, giro 0
    assert not any("só translação" in x for x in g["notas"]), g["notas"]
    assert g["escala"]["corrigida"] > 0 and g["escala"]["depois_px"] < g["escala"]["antes_px"], g["escala"]
    assert "tremor_px" in g["medido_saida"], g                       # a régua da conferência, medida na montagem
    # e a conferência, no clipe gravado, concorda: sem borda e com o tremor e a escala da fonte cortados
    qs = EB.ler_cinza(saida, 0.2, 2.1, 216, 384)
    assert not EB._bordas_do_plano(qs, 2)[0]
    on = EB.ondulacao(EB.passos_afim(qs[:, ::2, ::2]), 30, escala_px=1080 / 108, meia_altura_px=960)
    cru = EB.ler_cinza(src, 0.2, 2.1, 216, 384)
    on_cru = EB.ondulacao(EB.passos_afim(cru[:, ::2, ::2]), 30, escala_px=1080 / 108, meia_altura_px=960)
    assert on["tremor_px"] < 0.5 * on_cru["tremor_px"], (on, on_cru)
    assert on["escala_px"] < 0.5 * on_cru["escala_px"], (on, on_cru)


def test_estabilizacao_nova_so_no_edl_da_onda_7_e_o_cache_de_antes_fica():
    """Revisão (fecho de 16/12): a 1a versão tirava do cache TODO plano "sim" (16 de 17 na v9): o 1o conserto depois do deploy
    refazia enquadre e estabilização que o dono não pediu (em P01 o rosto andava ~5% da largura), e o "auto" ficava com a janela
    colada. Agora a estabilização nova é um contrato do EDL (origem.estab_onda7, só na direção nova): o EDL de antes (e o conserto
    dele) tem a MESMA chave de antes, para "sim" e "auto"; o EDL da onda 7 tem chave nova nos dois."""
    from motor.etapas import ajuste_direto as AJ
    from motor.etapas.montagem import planos as PL
    p = {"id": "P01", "t0": 0.0, "t1": 2.0, "fonte": "C01", "s0": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5]], "cor": "neutro"}
    for estab in ("sim", "auto"):
        q = {**p, "estab": estab}
        antes = PL.hash_obj({k: v for k, v in {**q, "t1": 2.0}.items() if k != "t0"}, ["a"], {"w": 1080}, PL.COR["neutro"], PL.VERSAO)
        assert PL.chave_plano(q, ["a"], {"w": 1080}) == antes, estab                         # EDL de antes: cache de sempre
        assert PL.chave_plano({**q, "estab_v": PL.ESTAB_VERSAO}, ["a"], {"w": 1080}) != antes, estab
    assert not PL.contrato_estab7({"origem": {"ritmo_onda4": True}}) and PL.contrato_estab7({"origem": {"estab_onda7": True}})
    novo = {"origem": {}}
    AJ.herdar(novo, {"origem": {"estab_onda7": True}})                                      # o ajuste re-resolve e o contrato segue
    assert novo["origem"]["estab_onda7"] is True
    import inspect
    from motor.etapas import direcao
    assert 'r[0].setdefault("origem", {})["estab_onda7"] = True' in inspect.getsource(direcao)


def test_medida_da_saida_le_o_mesmo_trecho_da_conferencia():
    """Revisão: a montagem media o plano inteiro (menos 0,2 s de cada ponta) e a conferência no máximo 2,5 s do miolo, sem o tremor
    de impacto: P03 dava 16,67 -> 9,47 px num e 10,21 -> 10,53 no outro. Agora as duas usam estab_borda.janela_do_plano."""
    from motor.etapas.montagem import planos as PL
    from motor.etapas.qa import estab_borda as EB
    p = {"id": "P03", "t0": 10.0, "t1": 16.0, "fonte": "C01", "s0": 0.0, "vel": 1.0, "tremor": [[0.5, 0.4]]}
    lidos = []

    def quadro(k):
        lidos.append(k)
        return np.full((64, 36, 3), 128, np.uint8)
    PL.medir_saida(__import__("cv2"), quadro, lambda k: (np.eye(2) * 0.1, np.zeros(2), 0.1), 180, 216, 384, p, 30.0)
    u, v = EB.janela_do_plano(p, 30.0, EB.tremor_do_plano(p))
    assert v - u <= EB.JANELA_MAX + 1e-6
    assert min(lidos) == round((u - 10.0) * 30) and max(lidos) == round((v - 10.0) * 30) - 1
    assert not any(13.0 - 0.05 <= 10.0 + k / 30 <= 13.4 + 0.05 for k in lidos)                # o tremor de impacto fica fora


# ---------------------------------------------------------------- estab_borda: banco do carro não é borda preta
def _quadro_com_preto_na_base(perfil):
    """Quadro cinza 540x960 (meia resolução da conferência) com textura média e, na base, preto com a profundidade `perfil`
    (px, um valor por coluna a partir da esquerda)."""
    rng = np.random.default_rng(1)
    g = (rng.uniform(70, 170, (960, 540))).astype(np.uint8)
    for x, d in enumerate(perfil):
        if d > 0:
            g[960 - int(d):, x] = rng.integers(0, 7, int(d))
    return g


def test_banco_do_carro_em_diagonal_nao_e_borda_preta():
    from motor.etapas.qa import estab_borda as EB
    # o perfil medido no quadro 53 da janela de P01 da v9: 136 px de largura, de 73 px de fundo a 8 px (encosto em diagonal)
    banco = list(np.linspace(73, 8, 136)) + [0] * (540 - 136)
    assert EB.bordas(_quadro_com_preto_na_base(banco), 2) == {}      # antes: {"base": "preta"}
    # o encosto que entra mais fundo que a medida (metade das colunas passa de 40 px no quadro 10): objeto, não preenchimento
    fundo = [90] * 160 + [0] * (540 - 160)
    assert EB.bordas(_quadro_com_preto_na_base(fundo), 2) == {}


def test_faixa_de_preenchimento_continua_sendo_borda():
    from motor.etapas.qa import estab_borda as EB
    reta = [6] * 540                                                 # faixa de 6 px na base inteira (vidstab com crop=black)
    assert EB.bordas(_quadro_com_preto_na_base(reta), 2)["base"]["tipo"] == "preta"
    cunha = list(np.linspace(14, 3, 300)) + [0] * 240                # cunha do giro que sobra (inclinação 0,037)
    assert EB.bordas(_quadro_com_preto_na_base(cunha), 2)["base"]["tipo"] == "preta"


def test_regua_da_borda_nao_ficou_cega_os_casos_do_revisor():
    """Revisão (fecho de 16/12): a 1a versão descartava a faixa INTEIRA quando um objeto escuro encostava no mesmo lado, quando a
    faixa passava de 8% do lado ou de ~3° de cunha. Agora a reta é robusta (RANSAC): a faixa reta é vista ao lado do objeto."""
    from motor.etapas.qa import estab_borda as EB
    banco = list(np.linspace(73, 8, 136)) + [0] * (540 - 136)          # o encosto da v9 em diagonal (quadro 53 de P01)
    com_faixa = [max(b, 6) for b in banco]                              # + faixa reta de 6 px na base inteira
    assert EB.bordas(_quadro_com_preto_na_base(com_faixa), 2)["base"]["tipo"] == "preta"
    assert EB.bordas(_quadro_com_preto_na_base([80] * 540), 2)["base"]["tipo"] == "preta"    # faixa de 80 px (8,3%)
    cunha4 = [4 + math.tan(math.radians(4)) * (540 - x) for x in range(540)]                 # cunha do giro de 4°
    assert EB.bordas(_quadro_com_preto_na_base(cunha4), 2)["base"]["tipo"] == "preta"
    objeto = [40] * 160 + [0] * 380                                     # preto reto e fundo que ACABA de repente: beirada de objeto
    assert EB.bordas(_quadro_com_preto_na_base(objeto), 2) == {}


@pytest.mark.skipif(not pathlib.Path("/tmp/claude-0/teste-v9/v9.mp4").exists(), reason="sem o filme v9 real")
def test_regua_da_borda_no_filme_v9_real():
    """No v9.mp4 real: P02 (6,39 s, com o banco) cru não tem borda; com uma faixa reta de 6 px na esquerda inteira ou na base
    inteira (por cima do banco), tem. Os 10 planos que a conferência da v9 acusou: nenhuma borda (era o banco)."""
    from motor.etapas.qa import estab_borda as EB
    v9 = "/tmp/claude-0/teste-v9/v9.mp4"
    qs = EB.ler_cinza(v9, 6.39, 0.3, 540, 960)
    for g0 in qs[:3]:
        assert EB.bordas(g0, 2) == {}
        g = g0.copy()
        g[:, :6] = 3
        assert EB.bordas(g, 2).get("esquerda", {}).get("tipo") == "preta"
        g = g0.copy()
        g[-6:, :] = 3
        assert EB.bordas(g, 2).get("base", {}).get("tipo") == "preta"
    for a, b in ((2.88, 5.38), (22.86, 25.36)):
        assert EB._bordas_do_plano(EB.ler_cinza(v9, a, b - a, 540, 960), 2)[0] == {}


# ---------------------------------------------------------------- legenda_contraste: a régua
def _letra_com_contorno(fundo_rgb, contorno_px=3, mistura=True):
    """Overlay BGRA e quadro final 200x600: um bloco "letra" vermelho #E5231B (as tintas do kit), com contorno preto opaco de
    `contorno_px` (0 = sem contorno) e 1 px de antisserrilhado entre a letra e o contorno (a mistura que o Chromium desenha)."""
    import cv2
    H_, W_ = 200, 600
    ov = np.zeros((H_, W_, 4), np.uint8)
    letra = np.zeros((H_, W_), np.uint8)
    for x0 in range(40, 560, 90):                                   # 6 "traços" de 50 x 120 px
        letra[40:160, x0:x0 + 50] = 1
    k = np.ones((3, 3), np.uint8)
    if contorno_px:
        anel1 = cv2.dilate(letra, k) & ~letra.astype(bool)
        tudo = cv2.dilate(letra, np.ones((2 * contorno_px + 1,) * 2, np.uint8)).astype(bool)
        ov[tudo] = (0, 0, 0, 255)
        if mistura:
            ov[anel1.astype(bool)] = (14, 18, 115, 255)             # metade vermelho, metade preto (BGR)
    ov[letra.astype(bool)] = (27, 35, 229, 255)
    fundo = np.zeros((H_, W_, 3), np.uint8)
    fundo[:] = fundo_rgb[::-1]
    a = ov[:, :, 3:4].astype(np.float32) / 255
    q = (fundo * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)
    return ov, q


def test_regua_nao_conta_o_antisserrilhado_letra_contorno_como_fundo():
    from motor.etapas.qa import legenda_contraste as LC
    camisa = (170, 200, 230)                                        # camisa azul-clara do Super Kal (P08, 22,6 s)
    ov, q = _letra_com_contorno(camisa, 3, mistura=True)
    m = LC.contraste_no_quadro(ov, q)
    assert m["razao"] >= 4.5, m                                     # antes: a mistura entrava no anel e puxava para baixo
    assert LC.MINIMO == 4.5


def test_regua_continua_reprovando_vermelho_sem_contorno_na_camisa_clara():
    from motor.etapas.qa import legenda_contraste as LC
    ov, q = _letra_com_contorno((170, 200, 230), 0)
    m = LC.contraste_no_quadro(ov, q)
    assert m["razao"] < 3.0, m                                      # o defeito da v9 continua sendo pego (vermelho x camisa: ~2,3:1)
    # contorno de 1 px não é tirado do anel (só o de 2 px ou mais tem o pixel de mistura excluído), e sozinho não basta:
    # 1 px preto + 3 px de camisa no anel de 4 px continua reprovando
    ov, q = _letra_com_contorno((170, 200, 230), 1, mistura=False)
    assert LC.contraste_no_quadro(ov, q)["razao"] < LC.MINIMO


def _pagina(palavras):
    """Overlay 200x1000 com palavras (blocos de 4 letras de 40x100 px) sobre a camisa clara do Super Kal (232, 230, 226).
    `palavras` = [(x0, cor_letra_BGR, cor_contorno_BGR, contorno_px)]."""
    import cv2
    ov = np.zeros((200, 1000, 4), np.uint8)
    for x0, letra_bgr, cont, px in palavras:
        letra = np.zeros((200, 1000), np.uint8)
        for x in range(x0, x0 + 200, 50):
            letra[50:150, x:x + 40] = 1
        ov[cv2.dilate(letra, np.ones((2 * px + 1, 2 * px + 1), np.uint8)).astype(bool)] = (*cont, 255)
        ov[letra.astype(bool)] = (*letra_bgr, 255)
    fundo = np.zeros((200, 1000, 3), np.uint8)
    fundo[:] = (226, 230, 232)
    a = ov[:, :, 3:4].astype(np.float32) / 255
    return ov, (fundo * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)


def test_regua_mede_palavra_a_palavra():
    """Revisão: a chave branca com contorno branco (ilegível: 1,54:1 isolada) sumia na mediana da tinta branca das outras palavras
    (contorno preto) e o quadro dava 8,13:1. A régua mede cada palavra: a pior vale. Três palavras brancas de contorno preto e uma
    branca de contorno branco fino: antes a mediana do anel era o preto das três; agora a quarta segura."""
    from motor.etapas.qa import legenda_contraste as LC
    branco, preto = (255, 255, 255), (0, 0, 0)
    boas = [(20, branco, preto, 6), (260, branco, preto, 6), (500, branco, preto, 6)]
    ov, q = _pagina(boas)
    assert LC.contraste_no_quadro(ov, q)["razao"] >= 15
    ov, q = _pagina(boas + [(760, branco, branco, 2)])
    assert LC.contraste_no_quadro(ov, q)["razao"] < 2.0


RENDER_REVISOR = pathlib.Path("/tmp/claude-0/-home-user-Creat-mtt-studio/ad8f0fe1-d4e8-55dc-a48f-0be374d2f17f/scratchpad/branco")


@pytest.mark.skipif(not (RENDER_REVISOR / "ov" / "quadro_00010.png").exists(), reason="sem o render do revisor nesta máquina")
def test_regua_pega_a_chave_branca_no_render_real_da_1a_versao():
    """O render que o revisor fez do kit da 1a versão da onda 7 (chave #1A1A40 com contorno branco: "NOTA" branca no branco),
    composto sobre camisa clara: a régua de antes deu 8,13:1 no quadro inteiro (as outras palavras dominavam a mediana); a régua
    palavra a palavra dá 1,54:1. O kit de antes (HEAD, branco com sombra): 2,4:1."""
    import cv2
    from motor.etapas.qa import legenda_contraste as LC
    for pasta, teto in (("ov", 2.0), ("ov_velho", 3.0)):
        ov = cv2.imread(str(RENDER_REVISOR / pasta / "quadro_00010.png"), cv2.IMREAD_UNCHANGED)
        assert LC.contraste_no_quadro(ov, _sobre(ov, (226, 230, 232)))["razao"] < teto, pasta


def test_contorno_claro_de_letra_escura_nao_e_lido_como_letra():
    """A chave escura de marca (#1A1A40) com contorno BRANCO lê (navy contra o branco). Ao lado de uma palavra branca de contorno
    preto (a página real: "UMA" + "NOTA"), a régua juntava o traço branco da chave à tinta branca e media o anel dele contra a
    camisa clara (2,04:1 no kit renderizado). Agora o traço é o fundo imediato da letra que ele envolve."""
    from motor.etapas.qa import legenda_contraste as LC
    ov, q = _pagina([(20, (255, 255, 255), (0, 0, 0), 6), (300, (64, 26, 26), (255, 255, 255), 6)])
    m = LC.contraste_no_quadro(ov, q)
    assert m["razao"] >= 10, m


# ---------------------------------------------------------------- kit: contorno de leitura em toda palavra
def _node(js):
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_kit_contorno_de_leitura_garante_4_5_para_a_paleta():
    from motor.etapas.qa.legenda_contraste import razao
    uri = (KIT / "kit" / "destaque.js").as_uri()
    css, c_verm, c_amb, c_escura, t_verm, t_amb = _node(
        f"import('{uri}').then(m => console.log(JSON.stringify([m.cssLeitura(104), m.contornoPara('#E5231B'), "
        "m.contornoPara('#F5B84D'), m.contornoPara('#1A1A40'), m.corLegivel('#E5231B'), m.corLegivel('#F5B84D')])))")
    assert css["WebkitTextStroke"] == "6px #000000" and css["paintOrder"] == "stroke fill"
    assert c_verm == c_amb == "#000000" and c_escura == "#FFFFFF"
    # o vermelho da casa só tem 4,59:1 contra o preto puro (4,47:1 depois do H.264): a tinta de leitura sobe o tom igual
    # nos três canais até 4,8:1; o âmbar já passa e não muda
    assert t_verm == "#EC241C" and t_amb == "#F5B84D"
    assert razao([0x1C, 0x24, 0xEC], [0, 0, 0]) >= 4.8 > razao([0x1B, 0x23, 0xE5], [0, 0, 0])
    hexa = lambda h: [int(h[i:i + 2], 16) for i in (5, 3, 1)]       # noqa: E731 - #RRGGBB -> BGR
    for cor in ("#E5231B", "#F5B84D", "#D9B45A", "#FFFFFF"):        # toda cor da paleta da casa contra o próprio contorno
        assert razao(hexa(cor), [0, 0, 0]) >= 4.5, cor
    assert razao(hexa("#1A1A40"), [255, 255, 255]) >= 4.5


def test_modelos_de_legenda_poem_o_contorno_em_toda_palavra():
    mod = KIT / "kit" / "modelos"
    leg = (mod / "legenda.js").read_text(encoding="utf-8")
    assert "if (dq.contorno && w.chave)" not in leg                 # o defeito da v9: contorno só na chave
    # 18/12: o corpo da página (encolhe para caber). 22/12: o contorno passa por cssEstilo, que sem estilo próprio É a cssLeitura
    assert "...cssEstilo(tamPag * (w.chave ? esc : 1)" in leg
    assert "if (p.contorno == null && p.sombra == null) return cssLeitura(px, cor);" in (KIT / "kit" / "destaque.js").read_text(encoding="utf-8")
    for f in ("legenda_cinetica.js", "legenda_cinema.js", "legenda_letra.js"):
        s = (mod / f).read_text(encoding="utf-8")
        assert "cssLeitura(" in s or "cssEstilo(" in s, f


@pytest.mark.skipif(shutil.which("node") is None, reason="sem node")
def test_legenda_renderizada_le_sobre_camisa_clara(tmp_path):
    """O kit de verdade (Chromium do render.cjs) com a página da v9: "UMA" falada em vermelho, página com destaque vermelho e
    contorno preto medido pelo motor; sobre a camisa azul-clara e a camisa branca, no PNG e depois do H.264 4:2:0 (como no
    filme). Antes: 1,3 a 2,6:1 na palavra falada; com o contorno e o vermelho original, 4,47:1 depois do H.264."""
    import cv2
    from motor.etapas.qa import legenda_contraste as LC
    comp = {"nome": "onda7", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 1.2, "cor": "#000000",
            "camadas": [{"id": "leg", "modelo": "legenda", "de": 0, "ate": 1.2, "props": {
                "y": 0.57, "tamanho": 104,
                "palavras": [{"p": "UMA", "i": 0.2, "f": 0.5}, {"p": "PESSOA", "i": 0.5, "f": 0.8}, {"p": "*NOTA*", "i": 0.8, "f": 1.1}],
                "destaqueTrechos": [[0.2, 1.2, "#E5231B", "#000000"]]}}]}
    arq = tmp_path / "comp.json"
    arq.write_text(json.dumps(comp))
    out = tmp_path / "ov"
    r = subprocess.run(["node", "ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(out) + "/"], cwd=KIT,
                       capture_output=True, text=True, timeout=240)
    if r.returncode != 0 and ("Playwright" in r.stderr or "Executable doesn't exist" in r.stderr):
        pytest.skip("sem Chromium do Playwright")
    assert r.returncode == 0, r.stderr[-800:]
    medidas = []
    for camisa in ((170, 200, 230), (232, 230, 226)):               # azul-clara (P08) e branca (P01)
        for n in (10, 19, 28):                                      # UMA falada, PESSOA falada, NOTA chave
            ov = cv2.imread(str(out / f"quadro_{n:05d}.png"), cv2.IMREAD_UNCHANGED)
            fundo = np.zeros(ov.shape[:2] + (3,), np.uint8)
            fundo[:] = camisa[::-1]
            a = ov[:, :, 3:4].astype(np.float32) / 255
            q = (fundo * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)
            medidas.append(LC.contraste_no_quadro(ov, q)["razao"])
            png, mp4, volta = tmp_path / "q.png", tmp_path / "q.mp4", tmp_path / "qd.png"
            cv2.imwrite(str(png), q)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(png), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                            str(mp4)], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-frames:v", "1", str(volta)], check=True)
            medidas.append(LC.contraste_no_quadro(ov, cv2.imread(str(volta)))["razao"])
    assert min(medidas) >= LC.MINIMO, medidas


def _render_kit(tmp_path, nome, camada):
    comp = {"nome": nome, "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 1.2, "cor": "#000000", "camadas": [camada]}
    arq = tmp_path / f"{nome}.json"
    arq.write_text(json.dumps(comp))
    r = subprocess.run(["node", "ferramentas/render.cjs", str(arq), "--alfa", "png", "--out", str(tmp_path / nome) + "/"], cwd=KIT,
                       capture_output=True, text=True, timeout=240)
    if r.returncode != 0 and ("Playwright" in r.stderr or "Executable doesn't exist" in r.stderr):
        pytest.skip("sem Chromium do Playwright")
    assert r.returncode == 0, r.stderr[-800:]
    return tmp_path / nome


def _sobre(ov, bgr):
    a = ov[:, :, 3:4].astype(np.float32) / 255
    f = np.zeros(ov.shape[:2] + (3,), np.uint8)
    f[:] = bgr
    return (f * (1 - a) + ov[:, :, :3] * a).astype(np.uint8)


@pytest.mark.skipif(shutil.which("node") is None, reason="sem node")
def test_chave_escura_com_contorno_branco_le_antes_e_depois_de_falada(tmp_path):
    """Revisão (regressão da 1a versão): com contorno branco (cor escura de marca) a chave nascia BRANCA com traço branco até ser
    falada: 1,54:1 isolada sobre camisa clara. Agora nasce na cor dela (navy sobre o contorno branco) e a palavra falada que não
    é chave ganha o âmbar da casa. Kit renderizado no Chromium, régua palavra a palavra: >= 4,5:1 antes e depois de falada."""
    import cv2
    from motor.etapas.qa import legenda_contraste as LC
    d = _render_kit(tmp_path, "chave", {"id": "leg", "modelo": "legenda", "de": 0, "ate": 1.2, "props": {"y": 0.57, "tamanho": 104,
                    "palavras": [{"p": "UMA", "i": 0.2, "f": 0.5}, {"p": "*NOTA*", "i": 0.8, "f": 1.1}],
                    "destaqueTrechos": [[0.0, 1.2, "#1A1A40", "#FFFFFF"]]}})
    for n in (10, 28):                                                  # NOTA esperando (UMA falada) e NOTA falada
        ov = cv2.imread(str(d / f"quadro_{n:05d}.png"), cv2.IMREAD_UNCHANGED)
        for camisa in ((226, 230, 232), (230, 200, 170)):
            assert LC.contraste_no_quadro(ov, _sobre(ov, camisa))["razao"] >= LC.MINIMO, (n, camisa)


@pytest.mark.skipif(shutil.which("node") is None, reason="sem node")
def test_palavra_tela_vermelha_le_sobre_a_cena(tmp_path):
    """Revisão: o aviso de contraste da v9 vinha também do palavra_tela vermelho de contorno creme fino ("NA SACOLA: ABRAÇO",
    38,8 s): 1,04:1 no quadro real, 1,81:1 sobre camisa clara. Agora leva o contorno de leitura e a tinta de 4,8:1: 4,84:1."""
    import cv2
    from motor.etapas.qa import legenda_contraste as LC
    d = _render_kit(tmp_path, "pt", {"id": "pt", "modelo": "palavra_tela", "de": 0, "ate": 1.2,
                                     "props": {"texto": "NA SACOLA: ABRAÇO", "cor": "vermelho"}})
    ov = cv2.imread(str(d / "quadro_00020.png"), cv2.IMREAD_UNCHANGED)
    assert LC.contraste_no_quadro(ov, _sobre(ov, (226, 230, 232)))["razao"] >= 4.5
    v9 = pathlib.Path("/tmp/claude-0/teste-v9/v9.mp4")
    if v9.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "38.8", "-i", str(v9), "-frames:v", "1", str(tmp_path / "q.png")], check=True)
        q = cv2.resize(cv2.imread(str(tmp_path / "q.png")), (1080, 1920))
        a = ov[:, :, 3:4].astype(np.float32) / 255
        assert LC.contraste_no_quadro(ov, (q * (1 - a) + ov[:, :, :3] * a).astype(np.uint8))["razao"] >= 4.5


def test_legenda_letra_chave_escura_ganha_o_contorno_dela():
    """Revisão: o contorno de leitura do legenda_letra era sempre preto; com `corChave` escura de marca a chave ficava escura sobre
    o preto. Agora a chave leva contornoPara(corChave) e corLegivel."""
    src = (KIT / "kit" / "modelos" / "legenda_letra.js").read_text(encoding="utf-8")
    assert "contornoPara(" in src and "corLegivel(corK, ctK)" in src and "cssLeitura(tam, ctK)" in src
