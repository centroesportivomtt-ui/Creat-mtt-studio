"""Pessoa dentro da cena (01/12, docs/referencias/formato-cinema-podcast-deepstory.md): a fala com `fundo_de` (um momento do
catálogo) vira a pessoa recortada (máscara de pessoa) posta sobre o plano do momento, com fundo levemente desfocado e menos cor,
sombra suave e borda limpa. Recortador FALSO (retângulo): sem modelo, sem rede."""
import copy
import subprocess

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

W, H, FPS = 270, 480, 30
AZUL = (192, 96, 32)        # BGR: o fundo REAL do falante (tem de sumir)
VERMELHO = (40, 40, 220)    # BGR: a "pessoa"
VERDE = (40, 200, 40)       # BGR: o plano do momento


class RecortadorFalso:
    """'Pessoa' = tudo que é vermelho no quadro (a fonte A pinta a pessoa de vermelho)."""
    disponivel = True

    def __init__(self):
        self.planos = 0

    def novo_plano(self):
        self.planos += 1

    def alfa(self, bgr):
        return ((bgr[:, :, 2] > 150) & (bgr[:, :, 0] < 110)).astype(np.float32)


def _quadro_a(x0=0.30, x1=0.70, y0=0.25, y1=1.0):
    q = np.zeros((H, W, 3), np.uint8)
    q[:] = AZUL
    q[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = VERMELHO
    return q


def _video(tmp_path, nome, quadro, n=30):
    arq = tmp_path / nome
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", str(arq)], stdin=subprocess.PIPE)
    for _ in range(n):
        p.stdin.write(quadro.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return str(arq)


# ---------------------------------------------------------------- funções puras
def test_transformacao_busto_e_pes():
    from motor.etapas.montagem.comp import caixa_pessoa, transformacao_cena
    a = np.zeros((H, W), np.float32)
    a[int(0.2 * H):, int(0.3 * W):int(0.7 * W)] = 1.0                       # busto: cortado pela base
    cx = caixa_pessoa(a)
    tf = transformacao_cena([cx] * 3, W, H, {"pos": "centro"})
    assert tf["busto"] and tf["pes"] is None
    s, tx, ty = tf["M"][0, 0], tf["M"][0, 2], tf["M"][1, 2]
    assert s == pytest.approx(0.70 / 0.80, abs=0.01)                          # 70% da altura
    assert s * H + ty == pytest.approx(H, abs=1)                              # a base da fonte fica na base do quadro
    assert (s * (cx[0] + cx[2]) / 2 + tx) / W == pytest.approx(0.5, abs=0.01)  # centro
    tf_e = transformacao_cena([cx], W, H, {"pos": "esq"})
    tf_d = transformacao_cena([cx], W, H, {"pos": "dir"})
    assert tf_e["M"][0, 2] < tx < tf_d["M"][0, 2]
    b = np.zeros((H, W), np.float32)
    b[int(0.1 * H):int(0.8 * H), int(0.4 * W):int(0.6 * W)] = 1.0           # corpo inteiro, pés à vista
    tf2 = transformacao_cena([caixa_pessoa(b)], W, H, {})
    assert not tf2["busto"] and tf2["pes"] is not None
    assert tf2["M"][1, 1] * 0.8 * H + tf2["M"][1, 2] == pytest.approx(0.93 * H, abs=1.5)
    assert transformacao_cena([None, None], W, H, {}) is None                # sem pessoa: não compõe
    grande = np.ones((H, W), np.float32)
    assert transformacao_cena([caixa_pessoa(grande)], W, H, {"altura": 1.0})["s"] == 1.0   # nunca amplia o falante


def test_compor_cena_pessoa_de_a_sobre_fundo_de_b_sem_halo():
    from motor.etapas.montagem.comp import caixa_pessoa, compor_cena, transformacao_cena
    fa = _quadro_a()
    a = RecortadorFalso().alfa(fa)
    fb = np.zeros((H, W, 3), np.uint8)
    fb[:] = VERDE
    tf = transformacao_cena([caixa_pessoa(a)], W, H, {"pos": "centro"})
    out, aw = compor_cena(fa, a, fb, tf, {"pos": "centro"})
    assert out.shape == fa.shape and aw.shape == (H, W)
    meio = out[int(0.75 * H), W // 2]
    assert meio[2] > 200 and meio[1] < 60                                     # a pessoa (vermelha) no meio
    canto = out[int(0.10 * H), 10]
    assert canto[1] > 120 and canto[1] > canto[0] + 40 and canto[1] > canto[2] + 40   # o fundo é o verde de B (menos cor, mas verde)
    assert canto[1] < VERDE[1]                                               # dessaturado / mais escuro (profundidade)
    # nenhum pixel do azul do fundo real de A sobra (sem halo): azul = B alto e acima de R e G
    azul = (out[:, :, 0].astype(int) > out[:, :, 1].astype(int) + 25) & (out[:, :, 0].astype(int) > out[:, :, 2].astype(int) + 25)
    assert int(azul.sum()) == 0
    # a borda é macia (pena) mas curta: da pessoa ao fundo em poucos pixels
    y = int(0.75 * H)
    xs = np.flatnonzero(aw[y] > 0.5)
    borda = aw[y, max(0, xs[0] - 6):xs[0] + 6]
    assert 0 < ((borda > 0.05) & (borda < 0.95)).sum() <= 6
    # sombra suave no contato: o fundo logo ao lado da pessoa fica mais escuro que longe dela
    x_dir = xs[-1] + 4
    assert out[y, x_dir].astype(int).sum() < out[y, W - 3].astype(int).sum()


def test_corte_da_fonte_nunca_solto_no_meio_do_quadro():
    """Prova real de 01/12: ombro cortado pela lateral da fonte, com a pessoa encolhida, virava uma parede reta no meio do quadro."""
    from motor.etapas.montagem.comp import caixa_pessoa, preparar_mascara, transformacao_cena
    # close: encosta nas duas laterais desde o alto (rosto/ombros) -> o enquadre fica o da fala, só o fundo muda
    a = np.zeros((H, W), np.float32)
    a[int(0.3 * H):, :] = 1.0
    tf = transformacao_cena([caixa_pessoa(a)], W, H, {"pos": "esq"})
    assert tf["ancora"] == "quadro" and tf["s"] == 1.0 and np.allclose(tf["M"], [[1, 0, 0], [0, 1, 0]])
    m = preparar_mascara(a, tf)
    assert m[int(0.8 * H), 0] > 0.95                                          # sem rampa: a borda da fonte é a do quadro
    # tronco encosta nas laterais só embaixo -> encolhe, e a lateral dissolve só da altura do toque para baixo
    b = np.zeros((H, W), np.float32)
    b[int(0.2 * H):, int(0.3 * W):int(0.7 * W)] = 1.0                         # cabeça e pescoço
    b[int(0.8 * H):, :] = 1.0                                                 # braços/tronco encostam embaixo
    tf = transformacao_cena([caixa_pessoa(b)], W, H, {})
    assert tf["ancora"] is None and tf["s"] < 1.0 and tf["toque"][0] == pytest.approx(0.8, abs=0.01)
    m = preparar_mascara(b, tf)
    assert m[int(0.95 * H), 0] < 0.05 and m[int(0.95 * H), W - 1] < 0.05    # o corte lateral some
    assert m[int(0.95 * H), W // 2] > 0.95 and m[H - 1, W // 2] > 0.95        # o miolo e a base do busto ficam
    assert m[int(0.4 * H), W // 2] > 0.95                                     # o rosto fica inteiro
    # encosta só na esquerda (braço entrando) -> a pessoa vai para a borda esquerda, sem dissolve
    c = np.zeros((H, W), np.float32)
    c[int(0.3 * H):, :int(0.6 * W)] = 1.0
    tf = transformacao_cena([caixa_pessoa(c)], W, H, {"pos": "dir"})
    assert tf["ancora"] == "esq" and tf["M"][0, 2] == 0.0 and "pedido dir" in tf["pos"]
    assert preparar_mascara(c, tf)[int(0.8 * H), 0] > 0.95


# ---------------------------------------------------------------- composição com duas fontes
def _compor(tmp_path, rec, cena=None, fundo=True, fx=None):
    from motor.etapas.montagem.comp import compor
    arq_a = _video(tmp_path, "a.mp4", _quadro_a())
    fb = np.zeros((H, W, 3), np.uint8)
    fb[:] = VERDE
    arq_b = _video(tmp_path, "b.mp4", fb)
    p = {"id": "P1", "t0": 0.0, "t1": 1.0, "fonte": "a", "s0": 0.0,
         "cena": cena or {"momento": "M02.1", "pos": "centro", "fundo": {"fonte": "b", "s0": 0.0}}}
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "planos": [p], "fx": fx or []}
    res = {"P1": {"arquivo": arq_a}}
    if fundo:
        res["P1~cena"] = {"arquivo": arq_b}
    saida = tmp_path / "f.mp4"
    r = compor(edl, res, None, None, saida, recortador=rec, crf=10, partes=1)
    import cv2
    cap = cv2.VideoCapture(str(saida))
    ok, fr = cap.read()
    cap.release()
    assert ok
    return r, fr


def test_compor_le_dois_planos_pessoa_de_a_fundo_de_b(tmp_path):
    rec = RecortadorFalso()
    r, fr = _compor(tmp_path, rec)
    p = r["pessoa"]
    assert p["cena_quadros"] == 30, p
    assert p["cena_planos"][0]["decisao"] == "pessoa dentro da cena" and p["cena_planos"][0]["escala"] == pytest.approx(0.70 / 0.75, abs=0.02)
    assert fr[int(0.80 * H), W // 2][2] > 180                                 # pessoa de A
    assert fr[int(0.12 * H), 12][1] > fr[int(0.12 * H), 12][0] + 40            # fundo de B (verde)
    b, g, rr = (fr[:, :, c].astype(int) for c in range(3))
    assert int(((b > g + 30) & (b > rr + 30)).sum()) < 0.002 * W * H        # o azul do fundo real de A sumiu (codec tolera ruído)


def test_sem_modelo_ou_sem_fundo_entra_o_plano_da_fala(tmp_path):
    class SemModelo(RecortadorFalso):
        disponivel = False
    r, fr = _compor(tmp_path, SemModelo())
    assert r["pessoa"]["cena_sem_modelo"] and r["pessoa"]["cena_quadros"] == 0
    assert fr[int(0.12 * H), 12][0] > 150                                     # o quadro gravado (fundo azul real), nunca preto
    outro = tmp_path / "x"
    outro.mkdir()
    r2, fr2 = _compor(outro, RecortadorFalso(), fundo=False)
    assert r2["pessoa"]["cena_quadros"] == 0 and "sem o clipe do fundo" in r2["pessoa"]["cena_planos"][0]["decisao"]
    assert fr2[int(0.12 * H), 12][0] > 150


def test_planos_renderiza_o_fundo_como_plano_e_chave_ignora_a_cena():
    from motor.etapas.montagem import planos as PL
    p = {"id": "P03", "t0": 1.0, "t1": 3.0, "fonte": "a", "s0": 5.0, "vel": 1.1, "cor": "salao",
         "cena": {"momento": "M02.1", "pos": "dir", "fundo": {"fonte": "b_1", "s0": 14.15, "vel": 1.0, "enquadre": [[0, 1, 0.5, 0.5]], "cor": "loja"}}}
    f = PL.plano_de_fundo(p)
    assert f == {"fonte": "b_1", "s0": 14.15, "vel": 1.0, "enquadre": [[0, 1, 0.5, 0.5]], "cor": "loja", "id": "P03~cena", "t0": 1.0, "t1": 3.0}
    assert PL.id_cena("P03") == "P03~cena" and PL.plano_de_fundo({"id": "P1"}) is None
    sem = {k: v for k, v in p.items() if k != "cena"}
    assert PL.chave_plano(p, ["x"], {"w": 1080}) == PL.chave_plano(sem, ["x"], {"w": 1080})   # o clipe da fala não refaz


def test_usa_mascara_com_cena():
    from motor.etapas import pessoa as PESSOA
    assert PESSOA.usa_mascara({"cena": {"fundo": {"fonte": "b", "s0": 0}}})
    assert PESSOA.precisa({"planos": [{"cena": {"fundo": {"fonte": "b", "s0": 0}}}]})


# ---------------------------------------------------------------- resolvedor e QA
@pytest.fixture()
def base2():
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a1 = analise()
    a2 = analise(aid="a002", nome="20261118_110000.mov", falas=[(1.0, "olha só")], dur=20.0, falante="RUAN")
    a2["visao"]["momentos"] = [{"t0": 2.0, "t1": 12.0, "tipo": "loja", "desc": "loja cheia", "nota": 5}]
    cat, _ = catalogo.montar([a1, a2], {"texto": "reel"}, "p_t")
    return [a1, a2], cat, Loja()


def test_resolvedor_poe_a_cena_no_plano_da_fala(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    clipe_b = next(c for c in cat["clipes"] if any(m["tipo"] == "loja" for m in c["momentos"]))
    mom = next(m["id"] for m in clipe_b["momentos"] if m["tipo"] == "loja")
    d = copy.deepcopy(direcao())
    d["blocos"][0]["falas"][0]["fundo_de"] = mom
    d["blocos"][0]["falas"][0]["pos"] = "esq"
    assert validar.erros("direcao", d) == []
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert validar.erros("edl", edl) == []
    com = [p for p in edl["planos"] if p.get("cena")]
    assert com and all(p["bloco"] == "B1" for p in com)
    for p in com:
        c = p["cena"]
        assert c["momento"] == mom and c["pos"] == "esq" and c["fundo"]["fonte"] in edl["fontes"]
        assert c["fundo"]["fonte"].split("_")[0] == clipe_b["id"] and c["fundo"]["fonte"] != p["fonte"]
        assert 2.0 <= c["fundo"]["s0"] <= 12.0
        assert "fundo" not in p and p["enquadre"][0][1] == 1.0                 # sem fundo desfocado e sem corte de escala
    s = sorted(com, key=lambda p: p["t0"])                                     # o fundo corre com a fala, sem pulo entre partes
    for x, y in zip(s, s[1:]):
        assert y["cena"]["fundo"]["s0"] == pytest.approx(x["cena"]["fundo"]["s0"] + (y["t0"] - x["t0"]) * x["cena"]["fundo"]["vel"], abs=0.01)
    assert not any(p.get("cena") for p in edl["planos"] if p["bloco"] != "B1")
    # QA cobertura_sintonia: o plano com cena é o take da fala (sincronizado), não cobertura que pede rosto
    from motor.etapas.qa import cobertura_sintonia as CS
    cob = CS.coberturas(edl["planos"], edl["voz"])
    assert not any(p["id"] in cob for p in com)
    assert CS.decidir(edl["planos"], edl["voz"], {k: 0.0 for k in cob}) == []


def test_fundo_de_inexistente_vira_problema(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    d = copy.deepcopy(direcao())
    d["blocos"][0]["falas"][0]["fundo_de"] = "M99.9"
    with pytest.raises(resolvedor.ErroResolucao) as e:
        resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert any("fundo_de M99.9" in x for x in e.value.problemas)


def test_zona_segura_nao_mede_o_plano(tmp_path):
    """A cena mexe só na imagem do plano: o QA zona_segura continua medindo só o texto do overlay."""
    import types

    import cv2
    from motor.etapas.qa import zona_segura as ZS
    d = tmp_path / "ov"
    d.mkdir()
    o = np.zeros((1920, 1080, 4), np.uint8)
    o[900:960, 200:800] = (255, 255, 255, 255)                                 # legenda dentro da zona
    for n in range(0, 30, 3):
        cv2.imwrite(str(d / f"quadro_{n:05d}.png"), o)
    edl = {"duracao": 1.0, "motion": [{"id": "l", "modelo": "legenda", "de": 0, "ate": 1, "props": {}}],
           "planos": [{"id": "P1", "t0": 0, "t1": 1, "fonte": "a", "s0": 0, "cena": {"fundo": {"fonte": "b", "s0": 0}}}]}
    c = types.SimpleNamespace(overlay_dir=str(d), edl=edl, W=1080, H=1920, FPS=30)
    r = ZS.checar(c)
    assert r["ok"] and r["valor"]["quadros_medidos"] == 10


def test_salto_mostra_o_vizinho_ja_dentro_da_cena(tmp_path):
    """O salto lê o 1o quadro do plano seguinte (segundo leitor sob demanda): com cena, o vizinho vem composto, nunca com o
    fundo real do falante aparecendo na emenda."""
    from motor.etapas.montagem.comp import compor
    cinza = np.full((H, W, 3), 200, np.uint8)
    fb = np.zeros((H, W, 3), np.uint8)
    fb[:] = VERDE
    arq_c, arq_a, arq_b = _video(tmp_path, "c.mp4", cinza), _video(tmp_path, "a.mp4", _quadro_a()), _video(tmp_path, "b.mp4", fb)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 2.0, "fx": [{"tipo": "salto", "t": 1.0}],
           "planos": [{"id": "A", "t0": 0.0, "t1": 1.0},
                      {"id": "B", "t0": 1.0, "t1": 2.0, "cena": {"pos": "centro", "fundo": {"fonte": "b", "s0": 0.0}}}]}
    r = compor(edl, {"A": {"arquivo": arq_c}, "B": {"arquivo": arq_a}, "B~cena": {"arquivo": arq_b}}, None, None, tmp_path / "f.mp4",
               recortador=RecortadorFalso(), crf=10, partes=1, nice=0)
    assert r["quadros"] == 60 and r["pessoa"]["cena_quadros"] == 30
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(tmp_path / "f.mp4"), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True, check=True).stdout
    q = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3).astype(int)
    for n in (27, 28, 29, 30, 31, 32, 45):                           # a emenda inteira e o meio do plano B
        azul = (q[n, :, :, 0] > q[n, :, :, 1] + 30) & (q[n, :, :, 0] > q[n, :, :, 2] + 30)
        assert int(azul.sum()) < 0.002 * W * H, n                    # o fundo real (azul) do falante nunca aparece
    assert q[29, -3, 10, 1] > q[29, -3, 10, 0] + 40                  # embaixo, no salto, o vizinho já é o fundo verde de B
