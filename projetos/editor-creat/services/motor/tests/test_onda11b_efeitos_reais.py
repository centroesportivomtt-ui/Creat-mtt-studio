"""18/12 (onda 11b): os três efeitos do filme 1 que não viraram imagem, agora com material sintético que imita o real.

1) janela_tela: a janela do filme é um retângulo AZUL saturado (não é clara), cortado por uma travessa branca, com um canto
   escuro (objeto do lado de fora) e a cabeça da pessoa cobrindo a borda de baixo; a camiseta branca grande no pé do quadro não
   pode virar janela. Detecção estável no plano; reserva pela visão (provedor falso) com custo e cache.
2) texto_objeto: a regra dos "1,2 s livres" não barra mais: desloca dentro do plano, encurta ou vai para o plano com rosto.
3) item do conceito com efeito que a direção não pôs no bloco: o resolvedor completa pelo item.
Sem modelo e sem rede."""
import copy
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas.montagem import efeitos as EFE

W, H, FPS = 270, 480, 30
JANELA = (0.15, 0.18, 0.82, 0.36)        # x0, y0, x1, y1 (fração), no alto do quadro como no filme


def _parede(w=W, h=H, semente=5):
    import cv2
    rng = np.random.default_rng(semente)
    base = np.full((h, w, 3), (88, 112, 128), np.uint8)          # bege/marrom da sala (BGR)
    ruido = rng.integers(-6, 7, size=(h // 8 + 2, w // 8 + 2, 1)).astype(np.int16)
    ruido = cv2.resize(ruido.astype(np.float32), (w, h)).astype(np.int16)[..., None]
    return np.clip(base.astype(np.int16) + ruido, 0, 255).astype(np.uint8)


def _quadro_azul(dx=0, rect=JANELA, pessoa=True, camiseta=True, w=W, h=H):
    """A sala do filme 1 em miniatura: parede bege, janela azul com travessa branca na diagonal, um canto escuro, caixilho
    claro em volta; a pessoa (pele/cabelo) cobre a borda de baixo da janela; camiseta branca no pé do quadro."""
    import cv2
    fr = _parede(w, h)
    x0, y0, x1, y1 = (int(rect[0] * w) + dx, int(rect[1] * h), int(rect[2] * w) + dx, int(rect[3] * h))
    cv2.rectangle(fr, (x0 - 4, y0 - 4), (x1 + 4, y1 + 4), (200, 205, 210), -1)            # caixilho claro
    fr[y0:y1, x0:x1] = (190, 80, 25)                                                       # o azul saturado (BGR)
    cv2.line(fr, (x0, y0 + 6), (x0 + int(0.55 * (x1 - x0)), y1 - 10), (215, 220, 225), 3)  # travessa/reflexo branco
    cv2.rectangle(fr, (x0, y0), (x0 + int(0.12 * (x1 - x0)), y0 + int(0.35 * (y1 - y0))), (40, 45, 50), -1)   # canto escuro
    if pessoa:
        cv2.ellipse(fr, (int(0.5 * w) + dx, int(0.47 * h)), (int(0.17 * w), int(0.14 * h)), 0, 0, 360, (60, 90, 140), -1)
        cv2.ellipse(fr, (int(0.5 * w) + dx, int(0.36 * h)), (int(0.15 * w), int(0.05 * h)), 0, 180, 360, (25, 25, 30), -1)
    if camiseta:
        fr[int(0.62 * h):, :] = (238, 238, 240)
    return fr


def _esperado(rect=JANELA, dx=0):
    return np.array([[rect[0] * W + dx, rect[1] * H], [rect[2] * W + dx, rect[1] * H],
                     [rect[2] * W + dx, rect[3] * H], [rect[0] * W + dx, rect[3] * H]], np.float32)


# ---------------------------------------------------------------- 1) detecção da janela de cor
def test_detecta_janela_azul_saturada_com_travessa_canto_escuro_e_pessoa_na_frente():
    fr = _quadro_azul()
    q, info = EFE.detectar_janela(fr, info=True)
    assert q is not None, info
    assert info["mascara"].startswith("cor_"), info                     # achou pela COR, não pela claridade
    assert np.abs(q - _esperado()).max() < 0.03 * H, (q, info)            # caixa no retângulo inteiro (canto devolvido)


def test_camiseta_branca_e_teto_nao_viram_janela():
    fr = _quadro_azul()
    fr[: int(0.08 * H), :] = (225, 228, 230)                              # teto claro encostado no alto e nos lados
    q = EFE.detectar_janela(fr)
    assert q is not None and q[:, 1].max() < 0.45 * H                     # a janela, não a camiseta (pé) nem o teto
    so_camiseta = _parede()
    so_camiseta[int(0.62 * H):, :] = (238, 238, 240)
    assert EFE.detectar_janela(so_camiseta) is None


def test_janela_clara_continua_sendo_achada():
    fr = _parede()
    fr[int(0.12 * H):int(0.42 * H), int(0.2 * W):int(0.8 * W)] = (235, 235, 240)
    q, info = EFE.detectar_janela(fr, info=True)
    assert q is not None and info["mascara"].startswith("clara")


def test_deteccao_estavel_recusa_o_reflexo_de_passagem():
    est = [_quadro_azul(), _quadro_azul(), _quadro_azul()]
    q, rel = EFE.detectar_janela_estavel(est)
    assert q is not None and rel["confirmada_por"] == 2
    # a amostra do meio tem a pessoa cobrindo tudo (nada achado): não vota contra
    tampa = _quadro_azul()
    tampa[: int(0.6 * H)] = (60, 90, 140)
    q2, rel2 = EFE.detectar_janela_estavel([_quadro_azul(), tampa, _quadro_azul()])
    assert q2 is not None and rel2["achadas"] == 2
    # um retângulo azul em cada amostra num lugar diferente (luz passando): ninguém confirma ninguém
    import cv2
    sozinhos = []
    for k, (x, y) in enumerate([(0.05, 0.05), (0.55, 0.3), (0.1, 0.55)]):
        f = _parede(semente=9 + k)
        cv2.rectangle(f, (int(x * W), int(y * H)), (int(x * W) + 90, int(y * H) + 60), (190, 80, 25), -1)
        sozinhos.append(f)
    q3, rel3 = EFE.detectar_janela_estavel(sozinhos)
    assert q3 is None and rel3["achadas"] == 3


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


def test_compor_janela_azul_vira_tela_sem_regiao_da_direcao(tmp_path):
    from motor.etapas.montagem.comp import compor
    arq_a = _video(tmp_path, "a.mp4", [_quadro_azul() for _ in range(30)])
    verde = np.zeros((H, W, 3), np.uint8)
    verde[:] = (30, 200, 30)
    arq_c = _video(tmp_path, "c.mp4", [verde] * 30)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "fx": [],
           "efeitos": [{"id": "e1", "tipo": "janela_tela", "de": 0.0, "ate": 1.0, "plano": "P1", "quad": None,
                        "brilho": 0.0, "reflexo": 0.0, "conteudo": {"fonte": "c", "s0": 0}}],
           "planos": [{"id": "P1", "t0": 0.0, "t1": 1.0, "fonte": "a", "s0": 0.0}]}
    r = compor(edl, {"P1": {"arquivo": arq_a}, "e1~janela": {"arquivo": arq_c}}, None, None, tmp_path / "f.mp4", crf=10, partes=1)
    rel = r["efeitos"][0]
    assert rel["feito"] and rel["quadros"] == 30 and rel["deteccao"]["achadas"] >= 2, rel
    fr = _ler(tmp_path / "f.mp4")[15]
    px = fr[int(0.24 * H), int(0.7 * W)].astype(int)                     # dentro da janela: a tela verde
    assert px[1] > 150 and px[0] < 100, px


# ---------------------------------------------------------------- 1b) reserva pela visão
class _Cfg(SimpleNamespace):
    pass


@pytest.fixture()
def visao_falsa(monkeypatch, tmp_path):
    from motor.cerebro import gastos
    from motor.etapas.montagem import janela_visao as JV
    from motor.etapas.qa import olho_ia
    chamadas, livro = [], []
    monkeypatch.setattr(olho_ia, "revisores", lambda cfg: ["anthropic"])
    monkeypatch.setattr(olho_ia, "modelo_de", lambda cfg, p: "claude-teste")
    monkeypatch.setattr(olho_ia, "custo_previsto", lambda *a, **k: 0.004)

    def perguntar(prov, cfg, jpg, texto):
        chamadas.append(len(jpg))
        return ({"achou": True, "cantos": [[0.2, 0.12], [0.8, 0.12], [0.8, 0.42], [0.2, 0.42]], "confianca": 0.9},
                {"modelo": "claude-teste", "entrada": 900, "saida": 60, "custo_usd": 0.0041})
    monkeypatch.setattr(JV, "perguntar", perguntar)
    monkeypatch.setattr(gastos, "registrar", lambda cfg, o_que, uso, **k: livro.append((o_que, uso, k)) or True)
    return SimpleNamespace(JV=JV, chamadas=chamadas, livro=livro, cfg=_Cfg(dados=str(tmp_path / "dados"), cerebro="anthropic"))


def _textura_lisa():
    rng = np.random.default_rng(3)
    import cv2
    base = rng.integers(20, 110, size=(H // 6 + 2, W // 6 + 2, 3)).astype(np.uint8)
    return cv2.GaussianBlur(cv2.resize(base, (W, H), interpolation=cv2.INTER_NEAREST), (3, 3), 0)


def test_completar_regioes_pela_visao_com_custo_e_cache(tmp_path, visao_falsa):
    JV = visao_falsa.JV
    arq = _video(tmp_path, "a.mp4", [_textura_lisa()] * 30)               # sem janela que o detector ache
    edl = {"projeto": "p_t", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0,
           "efeitos": [{"id": "e1", "tipo": "janela_tela", "de": 0.1, "ate": 0.9, "plano": "P1", "quad": None,
                        "conteudo": {"fonte": "c", "s0": 0}}],
           "planos": [{"id": "P1", "t0": 0.0, "t1": 1.0, "fonte": "C01", "s0": 12.0, "vel": 1.0}]}
    rel = JV.completar_regioes(edl, {"P1": {"arquivo": arq}}, visao_falsa.cfg)
    e = edl["efeitos"][0]
    assert rel[0]["decisao"] == "região pela visão" and e["quad"][0] == pytest.approx([0.2, 0.12], abs=1e-3)
    assert "visão" in e["regiao_origem"]
    assert len(visao_falsa.chamadas) == 1 and visao_falsa.livro[0][0] == "janela_visao"
    assert visao_falsa.livro[0][1]["custo_usd"] == pytest.approx(0.0041)
    # a mesma fonte e tempo em outra versão: resposta do cache, nada cobrado
    edl2 = copy.deepcopy(edl)
    edl2["efeitos"][0]["quad"] = None
    JV.completar_regioes(edl2, {"P1": {"arquivo": arq}}, visao_falsa.cfg)
    assert len(visao_falsa.chamadas) == 1 and len(visao_falsa.livro) == 1 and edl2["efeitos"][0]["quad"]


def _edl_da_azul():
    return {"projeto": "p_t", "formato": {"w": W, "h": H, "fps": FPS}, "duracao": 1.0, "fx": [], "motion": [],
            "efeitos": [{"id": "e1", "tipo": "janela_tela", "de": 0.0, "ate": 1.0, "plano": "P1", "quad": None, "brilho": 0.0, "reflexo": 0.0,
                         "conteudo": {"fonte": "c", "s0": 0}}],
            "planos": [{"id": "P1", "t0": 0.0, "t1": 1.0, "fonte": "C01", "s0": 0.0}]}


def test_a_tela_do_detector_so_vale_se_a_visao_nao_negar(tmp_path, monkeypatch, visao_falsa):
    """23/12 (açougue v15 a v20): o detector inventou uma tela no mármore da bancada e o vídeo pedido foi colado ali, sem ninguém ver."""
    JV = visao_falsa.JV
    arq = _video(tmp_path, "a.mp4", [_quadro_azul()] * 30)
    q, _ = JV.EFE.detectar_janela_estavel([_quadro_azul()] * 3)
    certo = [[float(x) / W, float(y) / H] for x, y in q]
    resp = {}
    monkeypatch.setattr(JV, "perguntar", lambda *a: (visao_falsa.chamadas.append(1) or resp["r"], {"custo_usd": 0.003}))

    def rodar(r, nome, **k):
        resp["r"] = r
        edl = _edl_da_azul()
        edl["planos"][0]["fonte"] = nome                      # outra fonte: outra pergunta (o cache é por fonte e tempo)
        return JV.completar_regioes(edl, {"P1": {"arquivo": arq}}, visao_falsa.cfg, **k)[0], edl["efeitos"][0], edl
    # a visão confirma: fica como era (a composição refaz a detecção)
    rel, e, _ = rodar({"achou": True, "cantos": certo, "confianca": 0.9}, "A")
    assert rel["decisao"].startswith("o detector acha") and e["quad"] is None and not e.get("sem_tela")
    # a visão nega: a região inventada cai; com as camadas à mão o vídeo abre num cartão
    rel, e, edl = rodar({"achou": False, "cantos": [], "confianca": 0.9}, "B")
    assert e["sem_tela"] is True and not e.get("quad") and "não tem janela/tela" in rel["decisao"]
    canto = [[0.05, 0.1], [0.45, 0.1], [0.45, 0.4], [0.05, 0.4]]
    monkeypatch.setattr(JV, "ocupado_no_trecho", lambda *a, **k: (np.zeros((H // 8, W // 8), bool), ""))
    monkeypatch.setattr(JV.EFE, "lugar_do_cartao", lambda *a, **k: (canto, ""))
    rel, e, _ = rodar({"achou": False, "cantos": [], "confianca": 0.9}, "B", camadas={"dir": None})
    assert e.get("cartao") is True and e["quad"] == canto, rel
    # a visão vê a tela em outro lugar: vale o dela
    rel, e, _ = rodar({"achou": True, "cantos": [[0.02, 0.8], [0.2, 0.8], [0.2, 0.95], [0.02, 0.95]], "confianca": 0.9}, "C")
    assert e["quad"][0] == pytest.approx([0.02, 0.8], abs=1e-2)
    # a visão fora do ar no master de um filme de antes do registro: vale o detector, como valeu no filme
    monkeypatch.setattr(JV, "perguntar", lambda *a: (_ for _ in ()).throw(TimeoutError("fora")))
    rel, e, _ = rodar({}, "D", prontas=[])
    assert rel["decisao"].startswith("o detector acha") and not e.get("sem_tela")
    # o master de um filme aprovado antes desta regra faz o que o filme fez, sem perguntar
    n = len(visao_falsa.chamadas)
    monkeypatch.setattr(JV, "perguntar", lambda *a: (visao_falsa.chamadas.append(1) or {"achou": False, "cantos": []}, {"custo_usd": 0.003}))
    rel, e, _ = rodar({}, "E", prontas=[{"id": "e1", "decisao": "o detector acha a janela (a composição refaz o mesmo)"}])
    assert not e.get("sem_tela") and len(visao_falsa.chamadas) == n
    # no filme a visão falhou e valeu o detector; no filme a visão negou: o master repete a decisão, sem nova pergunta
    rel, e, _ = rodar({}, "F", prontas=[{"id": "e1", "decisao": "o detector acha a janela (a composição refaz o mesmo)", "visao": {"motivo": "a visão não respondeu"}}])
    assert not e.get("sem_tela") and len(visao_falsa.chamadas) == n
    rel, e, _ = rodar({}, "G", prontas=[{"id": "e1", "decisao": "o detector achou uma região lisa, mas a visão diz que a cena não tem janela/tela"}])
    assert e["sem_tela"] is True and len(visao_falsa.chamadas) == n


def test_sem_a_confirmacao_da_visao_a_regiao_lisa_vira_cartao(tmp_path, monkeypatch, visao_falsa):
    """23/12: com a visão fora (sem configuração, desligada, prazo estourado) o detector voltava a valer sozinho e o vídeo ia parar
    no mármore da bancada. Sem confirmação: cartão; sem canto livre, a montagem diz o porquê e o conserto tem por onde seguir."""
    from motor.etapas.montagem.comp import compor
    JV = visao_falsa.JV
    arq = _video(tmp_path, "a.mp4", [_quadro_azul()] * 30)
    canto = [[0.05, 0.1], [0.45, 0.1], [0.45, 0.4], [0.05, 0.4]]
    monkeypatch.setattr(JV, "ocupado_no_trecho", lambda *a, **k: (np.zeros((H // 8, W // 8), bool), ""))
    monkeypatch.setattr(JV, "perguntar", lambda *a: visao_falsa.chamadas.append(1) or (_ for _ in ()).throw(TimeoutError("prazo")))

    def rodar(cfg, lugar, **k):
        monkeypatch.setattr(JV.EFE, "lugar_do_cartao", lugar)
        edl = _edl_da_azul()
        k.setdefault("camadas", {"dir": None})
        return JV.completar_regioes(edl, {"P1": {"arquivo": arq}}, cfg, **k)[0], edl["efeitos"][0], edl
    cabe = lambda *a, **k: (canto, "")                        # noqa: E731
    for cfg in (None, visao_falsa.cfg):                       # sem configuração; prazo estourado
        rel, e, _ = rodar(cfg, cabe)
        assert e.get("cartao") is True and e["quad"] == rel["cartao"] == canto, rel
    monkeypatch.setenv("EDITOR_JANELA_VISAO", "0")            # desligada
    assert rodar(visao_falsa.cfg, cabe)[1].get("cartao") is True
    monkeypatch.delenv("EDITOR_JANELA_VISAO")
    # a legenda ocupa o canto, mas sem ela cabe: a frase que o conserto lê para reservar o lugar («cabe em»)
    rel, e, edl = rodar(None, lambda am, ocupado, *a, **k: (None, JV.EFE.SEM_CANTO) if ocupado is not None else (canto, ""))
    assert rel["cartao_pede"] == canto and "não confirmou a tela" in rel["decisao"] and not e.get("quad")
    r = compor(edl, {"P1": {"arquivo": arq}, "e1~janela": {"arquivo": arq}}, None, None, tmp_path / "f.mp4", crf=20, partes=1)["efeitos"][0]
    assert not r.get("feito") and "nenhuma janela/tela" in r["decisao"] and "o cartão não coube" in r["decisao"] and "cabe em x" in r["decisao"]
    # rosto no quadro todo: nem sem a legenda cabe; o trecho sai como gravado, com o porquê
    rel, e, _ = rodar(None, lambda *a, **k: (None, JV.EFE.SEM_CANTO))
    assert e["sem_tela"] is True and "cabe em" not in rel["sem_cartao"] and "cartao_pede" not in rel
    # o master repete, mesmo que a visão tenha voltado e dissesse outra coisa
    n = len(visao_falsa.chamadas)
    rel, e, _ = rodar(visao_falsa.cfg, cabe, prontas=[rel])
    assert e["sem_tela"] is True and not e.get("quad") and len(visao_falsa.chamadas) == n
    # a busca quebra no meio: a composição não volta a procurar sozinha
    monkeypatch.setattr(JV.EFE, "detectar_janela_estavel", lambda *a, **k: 1 / 0)
    edl = _edl_da_azul()
    with pytest.raises(ZeroDivisionError):
        JV.completar_regioes(edl, {"P1": {"arquivo": arq}}, None)
    assert edl["efeitos"][0]["sem_tela"] is True


def test_a_composicao_nao_procura_tela_que_a_visao_negou(tmp_path):
    from motor.etapas.montagem.comp import compor
    arq = _video(tmp_path, "a.mp4", [_quadro_azul()] * 30)
    edl = _edl_da_azul()
    edl["efeitos"][0]["sem_tela"] = True
    r = compor(edl, {"P1": {"arquivo": arq}, "e1~janela": {"arquivo": arq}}, None, None, tmp_path / "f.mp4", crf=20, partes=1)
    assert r["efeitos"][0].get("feito") is not True and "nenhuma janela/tela" in r["efeitos"][0]["decisao"]


def test_visao_sem_janela_tambem_fica_no_cache(tmp_path, monkeypatch, visao_falsa):
    JV = visao_falsa.JV
    n = []

    def nada(prov, cfg, jpg, texto):
        n.append(1)
        return {"achou": False, "cantos": [], "confianca": 0.8}, {"custo_usd": 0.003}
    monkeypatch.setattr(JV, "perguntar", nada)
    img = _textura_lisa()
    for _ in range(2):
        q, info = JV.cantos_janela(visao_falsa.cfg, img, JV.chave_de("C09", 3.0))
        assert q is None and "não viu" in info["motivo"]
    assert len(n) == 1


# ---------------------------------------------------------------- 2) âncora na concha do fone
def test_orelha_automatica_escolhe_a_concha_que_aparece():
    # linha do YuNet: x, y, w, h, olho_d(x,y), olho_e(x,y), nariz(x,y), boca_d, boca_e, nota
    virado_esq = [100, 100, 80, 100, 120, 130, 150, 130, 118, 160, 125, 175, 145, 175, 0.9]   # nariz à esquerda do meio
    virado_dir = [100, 100, 80, 100, 120, 130, 150, 130, 160, 160, 125, 175, 145, 175, 0.9]
    xe, _ = EFE.ancora_do_rosto(virado_esq, "orelha")
    xd, _ = EFE.ancora_do_rosto(virado_dir, "orelha")
    assert xe > 150 and xd < 120                                          # rosto para a esquerda: a orelha da direita
    assert "orelha" in EFE.ANCORAS


# ---------------------------------------------------------------- 2b/3) resolvedor
def _resolvedor_vazio():
    from motor.etapas import resolvedor
    return object.__new__(resolvedor.Resolvedor)


def test_host_efeito_desloca_encurta_e_vai_ao_plano_com_rosto():
    R = _resolvedor_vazio()
    planos = [{"id": "P1", "t0": 0.0, "t1": 5.0, "fonte": "C01", "bloco": "B1", "seguir": "rosto"},
              {"id": "P2", "t0": 5.0, "t1": 6.2, "fonte": "C02", "bloco": "B1"},              # apoio curto
              {"id": "P3", "t0": 6.2, "t1": 6.9, "fonte": "C01", "bloco": "B1"},              # 0,7 s: não cabe nem curto
              {"id": "P4", "t0": 6.9, "t1": 11.0, "fonte": "C01", "bloco": "B1", "seguir": "rosto"}]
    # a palavra cai 0,4 s antes do fim do plano: o efeito começa mais cedo no MESMO plano (o caso dos 5,81 s do filme 1)
    p, de, ate, aj = R._host_efeito("texto_objeto", 4.6, "C01", planos, 2.6, "B1", 11.0)
    assert p["id"] == "P1" and ate == pytest.approx(5.0) and ate - de == pytest.approx(2.6) and "deslocado" in aj
    # a palavra cai num apoio SEM rosto (P2): o efeito vai para o plano com rosto seguinte (a âncora é o rosto)
    p, de, ate, aj = R._host_efeito("texto_objeto", 5.1, "C01", planos, 2.6, "B1", 11.0)
    assert p["id"] == "P4" and "rosto" in aj
    # sem plano com rosto nenhum por perto: o apoio serve (encurtado), com o aviso da posição padrão
    p, de, ate, aj = R._host_efeito("texto_objeto", 5.1, "C09", [planos[1]], 2.6, None, 11.0)
    assert p["id"] == "P2" and ate - de >= 0.9 and "sem rosto" in aj
    # dentro de um plano de 0,7 s: vai para o próximo plano com rosto
    p, de, ate, aj = R._host_efeito("texto_objeto", 6.3, "C01", planos, 2.6, "B1", 11.0)
    assert p["id"] == "P4" and de == pytest.approx(6.9) and "rosto" in aj
    # sem P4: o plano com rosto ANTES, no mesmo bloco (P1)
    p, de, ate, aj = R._host_efeito("texto_objeto", 6.3, "C01", planos[:3], 2.6, "B1", 6.9)
    assert p["id"] == "P1" and "anterior" in aj
    # nenhum plano com rosto perto: motivo, sem exceção
    p, motivo, _, _ = R._host_efeito("texto_objeto", 6.3, "C09", [planos[2]], 2.6, "B1", 6.9)
    assert p is None and "rosto" in motivo


@pytest.fixture()
def base2():
    from motor.etapas import catalogo
    from motor.memoria.loja import Loja
    a1 = analise()
    a2 = analise(aid="a002", nome="20261118_110000.mov", falas=[(1.0, "olha só")], dur=20.0, falante="RUAN")
    a2["visao"]["momentos"] = [{"t0": 2.0, "t1": 12.0, "tipo": "loja", "desc": "loja cheia", "nota": 5}]
    cat, _ = catalogo.montar([a1, a2], {"texto": "reel"}, "p_t")
    return [a1, a2], cat, Loja()


def test_resolvedor_completa_pelo_item_o_efeito_que_a_direcao_nao_pos(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    d = copy.deepcopy(direcao())
    for b in d["blocos"]:
        b.pop("efeitos", None)
    d["itens_pedido"] = [
        {"id": "janela_loja", "descricao": "Janela atrás do Marcos vira tela com cenas da loja", "efeito": "janela_tela"},
        {"id": "fone", "descricao": "Gancho com a voz do cliente entrando no fone", "efeito": "texto_objeto",
         "bloco": d["blocos"][0]["id"]},
    ]
    assert validar.erros("direcao", d) == []
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert validar.erros("edl", edl) == []
    efs = {e["tipo"]: e for e in edl.get("efeitos") or []}
    assert "janela_tela" in efs and "texto_objeto" in efs, edl["origem"]["avisos"]
    jt, to = efs["janela_tela"], efs["texto_objeto"]
    assert jt["conteudo"]["momento"] and jt["conteudo"]["fonte"] in edl["fontes"]           # o momento escolhido sozinho
    assert to["sentido"] == "entra" and to["ancora"] == "orelha" and to["texto"]           # «entrando no fone»
    itens = {i["id"]: i for i in edl["origem"]["itens_pedido"]}
    assert itens["janela_loja"]["entrou"] is True and itens["janela_loja"]["ref"] == jt["id"]
    assert itens["fone"]["entrou"] is True and itens["fone"]["quando"][0] == pytest.approx(to["de"])
    rastro = edl["origem"]["efeitos_assinatura"]
    assert all(r.get("completado_do_item") for r in rastro)
    assert any("completado pelo item" in a for a in edl["origem"]["avisos"])
    from motor.etapas.montagem import validar_edl
    validar_edl(edl)


def test_resolvedor_nao_duplica_o_efeito_que_a_direcao_ja_pos(base2):
    from motor.etapas import resolvedor
    ans, cat, loja = base2
    d = copy.deepcopy(direcao())
    d["blocos"][0]["efeitos"] = [{"tipo": "texto_objeto", "texto": "a linha vira filme", "sentido": "sai", "ancora": "boca"}]
    d["itens_pedido"] = [{"id": "titulo", "descricao": "palavras saem do microfone", "efeito": "texto_objeto"}]
    edl = resolvedor.resolver(d, cat, ans, loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario())
    assert [e["tipo"] for e in edl["efeitos"]] == ["texto_objeto"]
    assert not any(r.get("completado_do_item") for r in edl["origem"]["efeitos_assinatura"])


# ---------------------------------------------------------------- revisão (18/12)
def test_redeteccao_nao_encolhe_a_margem_da_tela():
    """A correção do rastreio puxa para a detecção CRESCIDA pela mesma margem: sem isso a tela voltava ao tamanho cru e a
    fresta azul do caixilho reaparecia depois de poucas correções."""
    quadros = [_quadro_azul() for _ in range(30)]
    q, _ = EFE.detectar_janela_estavel(quadros[:3])
    assert q is not None
    c = q.mean(0)
    q0 = (c + (q - c) * (1.0 + EFE.MARGEM_TELA)).astype(np.float32)
    cam, inf = EFE.rastrear_quad(iter(quadros), q0, redetectar=True, margem=EFE.MARGEM_TELA)
    assert inf["corrigidos"] > 0
    assert EFE.area_quad(np.asarray(cam[-1], np.float32)) >= 0.98 * EFE.area_quad(q0)
    cam2, _ = EFE.rastrear_quad(iter(quadros), q0, redetectar=True)          # sem a margem: encolhe (o defeito)
    assert EFE.area_quad(np.asarray(cam2[-1], np.float32)) < EFE.area_quad(np.asarray(cam[-1], np.float32))


def test_item_completado_liga_ao_item_mesmo_com_bloco_que_nao_existe():
    from motor import itens_pedido as IP
    direc = {"itens_pedido": [{"id": "fone", "descricao": "voz entrando no fone", "efeito": "texto_objeto", "bloco": "B9"}]}
    rastro = [{"bloco": "B1", "tipo": "texto_objeto", "entrou": True, "de": 1.0, "ate": 3.0, "id": "ef_B1_0",
               "completado_do_item": "fone"}]
    it = IP.itens_do_pedido(direc, rastro)
    assert it[0]["id"] == "fone" and it[0]["entrou"] is True, it
    assert len(it) == 1


def test_a_resposta_da_visao_de_um_projeto_nao_vale_em_outro():
    from motor.etapas.montagem import janela_visao as JV
    assert JV.chave_de("C01", 3.0, "p_a") != JV.chave_de("C01", 3.0, "p_b")
    assert JV.chave_de("C01", 3.0, "p_a") == JV.chave_de("C01", 3.04, "p_a")
