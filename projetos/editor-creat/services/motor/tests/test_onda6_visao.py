"""Onda 6, frente visão (16/12): download conferido do RVM, recorte de qualidade (BiRefNet) só em quadro-chave, b-roll por frase
(índice e busca) e o b-roll disponível no catálogo do diretor. Nenhum teste baixa modelo nem carrega modelo grande: os que
precisam do modelo real são pulados se ele não estiver no disco."""
import hashlib
import io
import json
import os
import pathlib
import types
import urllib.error

import numpy as np
import pytest

MODELO_FALSO = b"modelo-onnx-de-mentira-" * 100
SHA_FALSO = hashlib.sha256(MODELO_FALSO).hexdigest()


class _Resp(io.BytesIO):
    def __init__(self, dados: bytes, cabecalhos: dict | None = None):
        super().__init__(dados)
        self.headers = cabecalhos or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@pytest.fixture()
def P(monkeypatch, tmp_path):
    from motor.etapas import pessoa as P
    monkeypatch.delenv("EDITOR_PESSOA", raising=False)
    monkeypatch.delenv("EDITOR_BIREFNET", raising=False)
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "1")
    monkeypatch.setenv("EDITOR_MODELOS_PAUSA_S", "0")
    monkeypatch.setattr(P, "MODELO_SHA256", SHA_FALSO)
    monkeypatch.setattr(P, "MODELO_TAMANHO", len(MODELO_FALSO), raising=False)
    monkeypatch.setattr(P, "_TENTOU", 0.0)
    if hasattr(P, "_CONFERIDOS"):
        monkeypatch.setattr(P, "_CONFERIDOS", {})
    return P


def _cfg(tmp_path):
    return types.SimpleNamespace(dados=str(tmp_path))


# ------------------------------------------------------------------ (a) download do RVM
def test_rvm_tenta_de_novo_depois_da_janela(P, tmp_path, monkeypatch):
    """Antes: uma tentativa por processo, para sempre (queda de rede no boot = worker sem máscara até o próximo deploy)."""
    chamadas = []
    monkeypatch.setattr(P.urllib.request, "urlopen", lambda req, timeout: chamadas.append(1) or _Resp(MODELO_FALSO))
    monkeypatch.setattr(P, "_TENTOU", 1.0)                                   # a última tentativa foi há muito tempo
    p = P._modelo(_cfg(tmp_path))
    assert p is not None and p.read_bytes() == MODELO_FALSO and chamadas == [1]


def test_rvm_repete_uma_vez_falha_de_rede(P, tmp_path, monkeypatch):
    respostas = [urllib.error.URLError("rede caiu"), _Resp(MODELO_FALSO)]

    def falso(req, timeout):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(P.urllib.request, "urlopen", falso)
    p = P._modelo(_cfg(tmp_path))
    assert p is not None and p.is_file() and not respostas
    assert not list((tmp_path / "modelos").glob("*.tmp"))


def test_rvm_tamanho_anunciado_errado_nao_repete_nem_deixa_lixo(P, tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(P.urllib.request, "urlopen",
                        lambda req, timeout: chamadas.append(1) or _Resp(MODELO_FALSO, {"Content-Length": "123"}))
    assert P._modelo(_cfg(tmp_path)) is None and chamadas == [1]
    assert not [x for x in (tmp_path / "modelos").glob("*") if x.is_file()]


def test_rvm_arquivo_ruim_no_disco_vai_para_ruim_e_baixa_de_novo(P, tmp_path, monkeypatch):
    """Antes: arquivo truncado no disco era usado para sempre (o onnxruntime falhava e o filme saía sem máscara)."""
    alvo = tmp_path / "modelos" / P.MODELO_NOME
    alvo.parent.mkdir(parents=True)
    alvo.write_bytes(b"truncado")
    monkeypatch.setattr(P.urllib.request, "urlopen", lambda req, timeout: _Resp(MODELO_FALSO))
    p = P._modelo(_cfg(tmp_path))
    assert p == alvo and alvo.read_bytes() == MODELO_FALSO
    assert (alvo.parent / (alvo.name + ".ruim")).read_bytes() == b"truncado"


def test_rvm_env_inexistente_cai_no_caminho_padrao(P, tmp_path, monkeypatch):
    """Antes: EDITOR_PESSOA apontando para arquivo que não existe desligava a máscara em silêncio."""
    alvo = tmp_path / "modelos" / P.MODELO_NOME
    alvo.parent.mkdir(parents=True)
    alvo.write_bytes(MODELO_FALSO)
    monkeypatch.setenv("EDITOR_PESSOA", str(tmp_path / "nao_existe.onnx"))
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "0")
    assert P._modelo(_cfg(tmp_path)) == alvo


def test_estado_modelos_sem_baixar(P, tmp_path, monkeypatch):
    monkeypatch.setattr(P.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("baixou")))
    e = P.estado_modelos(_cfg(tmp_path))
    assert e["rvm"]["presente"] is False and "github.com/PeterL1n" in e["rvm"]["url"] and "GPL" in e["rvm"]["licenca"]
    assert e["birefnet"]["licenca"] == "MIT" and e["birefnet"]["url"].startswith("https://huggingface.co/onnx-community/")


# ------------------------------------------------------------------ (b) modo qualidade: BiRefNet só em quadro-chave
class _RvmFalso:
    disponivel = True

    def __init__(self):
        self.passadas, self.zerou = 0, 0

    def novo_plano(self):
        self.zerou += 1

    def alfa_pequena(self, bgr):
        self.passadas += 1
        return np.full((32, 18), 200, np.uint8)


def _quadro():
    q = np.zeros((64, 36, 3), np.uint8)
    q[10:50, 8:28] = (40, 120, 200)
    return q


def test_qualidade_sem_memoria_nao_roda_e_cai_no_rvm(P, tmp_path, monkeypatch):
    monkeypatch.setattr(P, "modelo_qualidade", lambda cfg, baixar=True: tmp_path / "birefnet.onnx")
    monkeypatch.setattr(P, "memoria_livre_gb", lambda: 2.0)
    monkeypatch.setattr(P, "_rodar_filho", lambda *a: (_ for _ in ()).throw(AssertionError("rodou sem memória")))
    rvm = _RvmFalso()
    r = P.recorte_qualidade(_quadro(), _cfg(tmp_path), rvm=rvm)
    assert r["motor"] == "rvm" and "memória livre 2.0 GB" in r["aviso"] and r["alfa"].shape == (64, 36)
    assert rvm.passadas == 4 and rvm.zerou == 2                    # 4 passadas no quadro parado, memória zerada antes e depois


def test_qualidade_fila_de_um_por_vez(P, tmp_path, monkeypatch):
    import fcntl
    monkeypatch.setattr(P, "modelo_qualidade", lambda cfg, baixar=True: tmp_path / "birefnet.onnx")
    monkeypatch.setattr(P, "memoria_livre_gb", lambda: 64.0)
    monkeypatch.setattr(P, "_rodar_filho", lambda *a: (_ for _ in ()).throw(AssertionError("furou a fila")))
    trava = tmp_path / "modelos" / P.BIREFNET_PASTA / "fila.lock"
    trava.parent.mkdir(parents=True)
    with open(trava, "a+") as fd:                                  # outro worker está recortando
        fcntl.flock(fd, fcntl.LOCK_EX)
        r = P.recorte_qualidade(_quadro(), _cfg(tmp_path), rvm=_RvmFalso(), espera_s=0.3)
    assert r["motor"] == "rvm" and "fila" in r["aviso"]


def test_qualidade_roda_no_filho_uma_vez_e_guarda_em_cache(P, tmp_path, monkeypatch):
    monkeypatch.setattr(P, "modelo_qualidade", lambda cfg, baixar=True: tmp_path / "birefnet.onnx")
    monkeypatch.setattr(P, "memoria_livre_gb", lambda: 64.0)
    chamadas = []

    def filho(modelo, bgr):
        chamadas.append(bgr.shape)
        a = np.zeros(bgr.shape[:2], np.float32)
        a[10:50, 8:28] = 1.0
        return a
    monkeypatch.setattr(P, "_rodar_filho", filho)
    q = _quadro()
    r1 = P.recorte_qualidade(q, _cfg(tmp_path))
    r2 = P.recorte_qualidade(q.copy(), _cfg(tmp_path))
    assert r1["motor"] == r2["motor"] == "birefnet" and r1["aviso"] is None and not r1["cache"] and r2["cache"]
    assert len(chamadas) == 1 and np.allclose(r1["alfa"], r2["alfa"])


def test_qualidade_desligada_por_variavel(P, tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_BIREFNET", "0")
    r = P.recorte_qualidade(_quadro(), _cfg(tmp_path), rvm=_RvmFalso())
    assert r["motor"] == "rvm" and "desligado" in r["aviso"]


def test_qualidade_filho_que_falha_nao_derruba(P, tmp_path, monkeypatch):
    monkeypatch.setattr(P, "modelo_qualidade", lambda cfg, baixar=True: tmp_path / "birefnet.onnx")
    monkeypatch.setattr(P, "memoria_livre_gb", lambda: 64.0)
    monkeypatch.setattr(P, "_rodar_filho", lambda *a: (_ for _ in ()).throw(RuntimeError("BiRefNet saiu com -9")))
    r = P.recorte_qualidade(_quadro(), _cfg(tmp_path), rvm=_RvmFalso())
    assert r["motor"] == "rvm" and "-9" in r["aviso"]


def test_memoria_livre_le_algo_nesta_maquina():
    from motor.etapas.pessoa import memoria_livre_gb
    m = memoria_livre_gb()
    assert m is None or m >= 0


@pytest.mark.skipif(not os.environ.get("EDITOR_BIREFNET") or not os.path.isfile(os.environ.get("EDITOR_BIREFNET", "")),
                    reason="BiRefNet real só com EDITOR_BIREFNET apontando o ONNX (pesado: 6 GB por quadro)")
def test_birefnet_real_um_quadro(tmp_path):
    from motor.etapas import pessoa as P
    r = P.recorte_qualidade(_quadro(), _cfg(tmp_path), espera_s=5)
    assert r["motor"] == "birefnet" and r["alfa"].shape == (64, 36)


# ------------------------------------------------------------------ reframe: caminho do YuNet
def test_yunet_env_inexistente_cai_no_caminho_padrao(tmp_path, monkeypatch):
    from motor.etapas.montagem import reframe as RF
    from motor.provedores.visao_local import YUNET_NOME
    alvo = tmp_path / "modelos" / YUNET_NOME
    alvo.parent.mkdir(parents=True)
    alvo.write_bytes(b"x")
    monkeypatch.setenv("EDITOR_YUNET", str(tmp_path / "nao_existe.onnx"))
    assert RF.modelo_rostos(_cfg(tmp_path)) == str(alvo)
    monkeypatch.delenv("EDITOR_YUNET")
    assert RF.modelo_rostos(None) is None                          # sem cfg segue como antes (filme antigo sai igual)


# ------------------------------------------------------------------ (c) b-roll por frase
class VetorizadorFalso:
    """Cor média do quadro -> vetor (vermelho, verde, azul); a frase escolhe a cor pelo nome."""
    nome = "falso"
    escala, vies = 10.0, -5.0

    def __init__(self):
        self.imagens_vistas = 0

    def imagens(self, arquivos):
        import cv2
        self.imagens_vistas += len(arquivos)
        out = []
        for a in arquivos:
            b, g, r = cv2.imread(a).reshape(-1, 3).mean(0)
            out.append([r, g, b])
        v = np.asarray(out, np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def textos(self, frases):
        cores = {"vermelho": [1, 0, 0], "verde": [0, 1, 0], "azul": [0, 0, 1]}
        return np.asarray([cores.get(f.split()[0], [0.3, 0.3, 0.3]) for f in frases], np.float32)


def _quadros(pasta: pathlib.Path, cores: list[tuple[float, tuple]]):
    import cv2
    pasta.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (t, bgr) in enumerate(cores):
        f = pasta / f"{i:04d}.jpg"
        cv2.imwrite(str(f), np.full((90, 160, 3), bgr, np.uint8))
        out.append((t, str(f)))
    return out


def test_planos_de_cenas_divide_longa_e_pula_flash():
    from motor.etapas.broll_busca import planos_de
    pls = planos_de([(0.0, 0.3), (0.3, 1.5), (1.5, 14.0)])
    assert pls[0]["cena"] == 1 and pls[0]["tq"] == [0.9]           # cena curta: um quadro no meio; o flash de 0,3 s some
    longos = [p for p in pls if p["cena"] == 2]
    assert len(longos) == 3 and all(p["t1"] - p["t0"] <= 6.0 + 1e-6 for p in longos) and all(len(p["tq"]) == 2 for p in longos)


def test_limpar_texto_como_o_open_clip():
    from motor.etapas.broll_busca import limpar_texto
    assert limpar_texto("Oferta  imperdível!!! Só_hoje &amp; já") == "oferta imperdível só hoje já"


def test_indexar_buscar_e_reaproveitar(tmp_path):
    from motor.etapas import broll_busca as BR
    from motor.etapas.armazem_b import Armazem
    arm = Armazem(dados=tmp_path / "dados")
    cfg = _cfg(tmp_path / "dados")
    video = tmp_path / "clipe.mp4"
    video.write_bytes(b"so para ter tamanho e data")
    kfs = _quadros(tmp_path / "kf", [(t, (0, 0, 230)) for t in range(0, 6)] + [(t, (230, 0, 0)) for t in range(6, 12)])
    clipes = [{"id": "a01", "caminho": str(video), "dur": 12.0, "quadros": kfs, "cenas": [(0.0, 6.0), (6.0, 12.0)]}]
    vz = VetorizadorFalso()
    rel = BR.indexar(cfg, arm, clipes, BR.prefixo_projeto("p1"), vetorizador=vz, projeto="p1")
    assert rel["novos"] == 1 and rel["quadros"] == 4 and rel["planos"] == 2
    assert arm.existe("derivados/p1/broll/indice.json") and arm.existe("derivados/p1/broll/vetores.npy")
    r = BR.buscar(cfg, arm, ["vermelho vivo", "azul"], projeto="p1", acervo=False, vetorizador=vz)
    assert r["vermelho vivo"][0]["clipe"] == "a01" and (r["vermelho vivo"][0]["t0"], r["vermelho vivo"][0]["t1"]) == (0.0, 6.0)
    assert (r["azul"][0]["t0"], r["azul"][0]["t1"]) == (6.0, 12.0) and r["azul"][0]["nota"] > 0.9
    vz2 = VetorizadorFalso()                                       # nada mudou: reaproveita e não roda o modelo
    rel2 = BR.indexar(cfg, arm, clipes, BR.prefixo_projeto("p1"), vetorizador=vz2)
    assert rel2["reaproveitados"] == 1 and rel2["novos"] == 0 and vz2.imagens_vistas == 0
    assert BR.buscar(cfg, arm, ["azul"], projeto="p1", acervo=False, vetorizador=vz2)["azul"][0]["t0"] == 6.0


def test_indexar_video_sem_quadros_acha_a_cena(tmp_path):
    """Clipe sem quadros do ingest (acervo): detector de cena (PySceneDetect ou histograma) e leitura do arquivo."""
    import cv2
    from motor.etapas import broll_busca as BR
    from motor.etapas.armazem_b import Armazem
    video = tmp_path / "acervo.mp4"
    vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 90))
    if not vw.isOpened():
        pytest.skip("OpenCV sem codificador mp4v nesta máquina")
    for i in range(60):
        vw.write(np.full((90, 160, 3), (0, 200, 0) if i < 30 else (200, 0, 0), np.uint8))
    vw.release()
    arm = Armazem(dados=tmp_path / "dados")
    cfg = _cfg(tmp_path / "dados")
    rel = BR.indexar(cfg, arm, [{"id": "b1", "caminho": str(video), "origem": "acervo"}], BR.CHAVE_ACERVO, vetorizador=VetorizadorFalso())
    assert rel["planos"] == 2
    r = BR.buscar(cfg, arm, ["verde"], acervo=True, vetorizador=VetorizadorFalso())
    assert r["verde"][0]["origem"] == "acervo" and r["verde"][0]["t1"] <= 3.2


def test_sem_motor_nada_disponivel_e_chave_igual(tmp_path, monkeypatch):
    from motor.etapas import broll_busca as BR
    monkeypatch.setenv("EDITOR_SIGLIP", str(tmp_path / "vazio"))
    monkeypatch.delenv("EDITOR_VISAO_PY", raising=False)
    cfg = _cfg(tmp_path)
    assert not BR.disponivel(cfg) and BR.assinatura_modelo(cfg) == ""
    from motor.etapas.armazem_b import Armazem
    assert BR.buscar(cfg, Armazem(dados=tmp_path), ["carne"], projeto="p1") == {"carne": []}


def test_vetorizador_sem_memoria_recusa(tmp_path, monkeypatch):
    from motor.etapas import broll_busca as BR
    monkeypatch.setattr(BR, "_memoria_livre_gb", lambda: 0.5)
    with pytest.raises(MemoryError):
        BR.Vetorizador(_cfg(tmp_path), motor="onnx").textos(["carne"])


@pytest.mark.skipif(not os.environ.get("EDITOR_SIGLIP") or not all(
    os.path.isfile(os.path.join(os.environ.get("EDITOR_SIGLIP", ""), n)) for n in ("visual.onnx", "texto.onnx", "tokenizer.json", "meta.json")),
    reason="SigLIP 2 em ONNX só com EDITOR_SIGLIP apontando a pasta exportada")
def test_siglip_real_frase_em_portugues(tmp_path):
    from motor.etapas import broll_busca as BR
    import cv2
    vermelho, verde = tmp_path / "v.jpg", tmp_path / "g.jpg"
    cv2.imwrite(str(vermelho), np.full((256, 256, 3), (0, 0, 220), np.uint8))
    cv2.imwrite(str(verde), np.full((256, 256, 3), (0, 200, 0), np.uint8))
    vz = BR.Vetorizador(_cfg(tmp_path), motor="onnx")
    im = vz.imagens([str(vermelho), str(verde)])
    tx = vz.textos(["uma imagem toda vermelha", "uma imagem toda verde"])
    s = im @ tx.T
    assert s[0, 0] > s[0, 1] and s[1, 1] > s[1, 0]


# ------------------------------------------------------------------ catálogo: b-roll disponível para o diretor
def test_chave_do_catalogo_sem_broll_e_a_mesma_de_antes():
    from motor.etapas import catalogo
    an = [{"arquivo": {"id": "a1"}, "x": 1}]
    base = catalogo.chave_entrada(an, {"texto": "reel"}, [{"id": "70-abas"}], "v1 False")
    assert base == catalogo.chave_entrada(an, {"texto": "reel"}, [{"id": "70-abas"}], "v1 False", broll="")
    assert base != catalogo.chave_entrada(an, {"texto": "reel"}, [{"id": "70-abas"}], "v1 False", broll="ViT-B-16-SigLIP2-256@fb144617:b1")


def test_frases_broll_pedido_e_falas_com_acento():
    from motor.etapas import catalogo
    clipes = [{"falas": [{"texto": "O açougue do Kal tem a melhor picanha"}, {"texto": "Vem pro açougue, picanha fresquinha"}]}]
    fr = catalogo.frases_broll({"texto": "Reel da promoção de cacau", "obrigatorio": ["cacau em pó"]}, clipes)
    assert fr[0] == "cacau em pó" and "promoção" in fr and "açougue" in fr and "picanha" in fr
    assert "cacau" not in fr[1:] or fr.count("cacau") == 1


def test_texto_broll_so_com_material_do_projeto():
    from motor.etapas import catalogo
    clipes = [{"id": "C01", "arquivo": "a01"}, {"id": "C02", "arquivo": "a02"}]
    achados = {"açougue": [{"origem": "projeto", "clipe": "a02", "t0": 19.37, "t1": 24.74, "nota": 0.7461},
                           {"origem": "acervo", "clipe": "b9", "t0": 0, "t1": 3, "nota": 0.9}],
               "carro": []}
    t = catalogo.texto_broll(achados, clipes)
    assert '- "açougue": C02 19.4-24.7 s (nota 0.75)' in t and "b9" not in t and "carro" not in t
    assert catalogo.texto_broll({"carro": []}, clipes) == ""


def test_broll_para_diretor_grava_e_devolve_secao(tmp_path, monkeypatch):
    from motor.etapas import broll_busca as BR, catalogo
    from motor.etapas.armazem_b import Armazem
    arm = Armazem(dados=tmp_path)
    monkeypatch.setattr(BR, "disponivel", lambda cfg: True)
    monkeypatch.setattr(BR, "assinatura_modelo", lambda cfg: "falso:b1")
    monkeypatch.setattr(BR, "indexar_projeto", lambda cfg, arm, p, an, progresso=None: {"novos": 1})
    monkeypatch.setattr(BR, "buscar", lambda cfg, arm, frases, **k: {f: [{"origem": "projeto", "clipe": "a01", "t0": 1, "t1": 4,
                                                                         "nota": 0.5}] for f in frases})
    ctx = types.SimpleNamespace(cfg=_cfg(tmp_path), progresso=lambda *a: None)
    cat = {"clipes": [{"id": "C01", "arquivo": "a01", "falas": []}]}
    sec = catalogo.broll_para_diretor(ctx, arm, "p1", [], cat, {"texto": "picanha no açougue"})
    assert sec.startswith("### B-roll disponível") and '"picanha": C01 1-4 s' in sec
    assert json.loads((tmp_path / "armazenamento/projetos/p1/broll.json").read_text())["frases"] == ["picanha", "açougue"]
    monkeypatch.setattr(BR, "buscar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("filho morreu")))
    # nunca quebra o catálogo; 16/12 (fechamento): a falha devolve None (a etapa não guarda a chave com o b-roll e tenta de novo)
    assert catalogo.broll_para_diretor(ctx, arm, "p1", [], cat, {"texto": "picanha"}) is None
