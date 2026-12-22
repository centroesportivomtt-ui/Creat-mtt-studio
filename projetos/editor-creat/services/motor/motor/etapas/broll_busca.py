"""B-ROLL POR FRASE (16/12, onda 6, frente visão): índice de planos do material do projeto e do acervo, e busca por frase em português.

Por quê: o diretor só via o b-roll pela descrição curta do catálogo (o "resumo" do olho de IA, ~1 por clipe). A palavra que pede
imagem ("cacau em pó", "caixa registradora", "funcionário comemorando") ficava sem cobertura ou com o plano errado. O garimpo de
16/12 provou o SigLIP 2 nos quadros do Super Kal: 8 de 8 acertos em 1º lugar, 7 com frase em português, 0,14 s por quadro.

Como:
1. QUADROS-CHAVE: o PySceneDetect (BSD-3, `scenedetect`) acha as cenas de cada clipe; sem ele, um detector próprio por
   histograma HSV (o mesmo limiar das cenas do reframe). Cena longa vira planos de até PLANO_MAX_S; cada plano tem 1 a 2
   quadros-chave (meio, ou 30% e 70%).
2. ÍNDICE: o SigLIP 2 (ViT-B-16-SigLIP2-256, Apache-2.0, timm/open_clip) transforma cada quadro-chave num vetor. O índice fica no
   ARMAZENAMENTO por escopo: `derivados/<projeto>/broll/` (os clipes do projeto) e `biblioteca/indice_broll/` (o acervo de b-roll).
   É incremental: clipe que não mudou (tamanho, data e modelo iguais) reaproveita os vetores.
3. BUSCA: a frase vira vetor pelo mesmo modelo; nota = sigmoide(cos x escala + viés), a probabilidade do próprio SigLIP. Devolve os
   melhores PLANOS com início e fim no tempo do clipe (o mesmo tempo das falas do catálogo).

Memória e processo: o modelo NUNCA roda no processo do worker. Cada chamada (indexar ou buscar) abre um processo filho que carrega
o modelo, responde e sai (a memória volta inteira). O filho é este mesmo arquivo rodado como script (`python broll_busca.py
vetores ...`), sem importar o pacote `motor`, para rodar também no Python de outro venv. Dois motores, nesta ordem:
- ONNX (preferido): `<dados>/modelos/siglip2/{visual.onnx,texto.onnx,tokenizer.json,meta.json}`, com o onnxruntime e o `tokenizers`
  que o motor já tem (o `tokenizers` vem com o faster-whisper). Sem torch no motor. Os arquivos saem do comando `exportar`, rodado
  no build da imagem num estágio que tem torch (o torch não vai para a imagem final);
- torch (reserva): EDITOR_VISAO_PY = o Python de um venv separado com torch e open_clip. O mesmo filho, com `--motor torch`.
Sem nenhum dos dois: `disponivel` é False, nada é indexado e o catálogo sai como antes (nunca quebra o filme).

Uso de ferramenta: cada indexação e cada busca registram uma linha em <dados>/ferramentas_usos.jsonl (custo US$ 0, local).

16/12 (onda 8): o índice também é feito na LEITURA DO MATERIAL e a frase vira plano do filme antes do resolvedor
(etapas/broll_frase.py), com a nota mínima medida NOTA_APOIO; o achado ganhou `tq` como um tempo só.
"""
from __future__ import annotations

import contextlib
import html
import io
import json
import logging
import math
import os
import pathlib
import shutil
import string
import subprocess
import sys
import tempfile
import time
import unicodedata

import numpy as np

log = logging.getLogger(__name__)

VERSAO = "b1"                                        # muda quando o índice muda de formato ou de regra de planos
MODELO_HF = "timm/ViT-B-16-SigLIP2-256"
MODELO_COMMIT = "fb14461786ff5cd7b18210817522546f28c7143a"   # lido do Hugging Face em 16/12 (licença apache-2.0)
MODELO_OPEN_CLIP = "ViT-B-16-SigLIP2-256"
MODELO_LICENCA = "Apache-2.0 (pesos SigLIP 2), MIT (open_clip), BSD-3 (PySceneDetect)"
LADO = 256                                           # entrada da imagem (squash, como o pré-processamento do open_clip)
CONTEXTO = 64                                        # tokens do texto
PASTA_MODELO = "siglip2"
ARQS_ONNX = ("visual.onnx", "texto.onnx", "tokenizer.json", "meta.json")
PLANO_MAX_S = 6.0                                    # cena mais longa que isto vira vários planos
PLANO_MIN_S = 0.6                                    # cena mais curta é pulada (flash, transição)
QUADROS_MAX_CLIPE = 40
QUADROS_MAX_RODADA = 300                             # teto por indexação (~80 s com 2 threads; o resto entra na próxima)
CORTE_HIST = 0.35                                    # o mesmo de reframe.CORTE_HIST (distância de Bhattacharyya HSV 16x8)
NOTA_MIN = 0.02                                      # probabilidade do SigLIP abaixo disto não é "b-roll disponível"
# 16/12 (onda 8): nota mínima do APOIO POR FRASE (etapas/broll_frase.py: o plano entra no filme sem o diretor ver a imagem).
# Medido em 16/12 com o modelo ONNX no filme real do Super Kal (v9, 26 quadros-chave, 20 frases em português): as 10 frases de
# coisa que NÃO está no filme ("praia com coqueiros", "avião decolando"...) ficaram todas em até 0,0018; as que estão e acertam
# de forma clara ("homem falando dentro do carro" 0,94, "pessoa dirigindo um carro" 0,86, "rua vista da janela do carro" 0,11)
# ficaram de 0,11 para cima. 0,10 fica 50x acima do maior ausente. Entre 0,02 e 0,10 há acerto fraco e erro misturados
# ("fachada de supermercado" certa a 0,014; "sacola de compras" errada a 0,033): serve para o diretor olhar (NOTA_MIN, seção
# do catálogo), não para entrar sozinho.
NOTA_APOIO = 0.10
POR_CLIPE_MAX = 2                                    # a mesma busca não devolve mais que 2 planos do mesmo clipe
# memória livre mínima para abrir o filho. Medido em 16/12 (pico de RSS do filho): ONNX 0,98 GB indexando 123 quadros;
# torch 3,8 GB (o open_clip carrega o modelo fp32 inteiro, 1,5 GB, mais o torch)
MEM_GB = {"onnx": 2.0, "torch": 4.5}
TIMEOUT_S = 900.0
CHAVE_ACERVO = "biblioteca/indice_broll"


# ================================================================ disponibilidade (nunca carrega nada)
def pasta_modelo(cfg) -> pathlib.Path:
    env = os.environ.get("EDITOR_SIGLIP", "").strip()
    return pathlib.Path(env) if env else pathlib.Path(cfg.dados) / "modelos" / PASTA_MODELO


def onnx_presente(cfg) -> bool:
    p = pasta_modelo(cfg)
    return all((p / n).is_file() for n in ARQS_ONNX)


def python_visao() -> str | None:
    """O Python do venv com torch e open_clip (motor de reserva). Só pela variável: o torch nunca entra no venv do motor."""
    p = os.environ.get("EDITOR_VISAO_PY", "").strip()
    return p if p and os.path.isfile(p) and os.access(p, os.X_OK) else None


def motor_disponivel(cfg) -> str | None:
    """'onnx', 'torch' ou None. EDITOR_BROLL=0 desliga (saída de emergência)."""
    if os.environ.get("EDITOR_BROLL", "1") == "0":
        return None
    if onnx_presente(cfg):
        try:
            import importlib.util
            if importlib.util.find_spec("onnxruntime") and importlib.util.find_spec("tokenizers"):
                return "onnx"
        except Exception:  # noqa: BLE001
            pass
    if python_visao():
        return "torch"
    return None


def disponivel(cfg) -> bool:
    return motor_disponivel(cfg) is not None


def assinatura_modelo(cfg) -> str:
    """O que muda os vetores: o modelo e a versão do índice. Vazio sem motor (a chave do catálogo fica igual à de antes)."""
    m = motor_disponivel(cfg)
    return f"{MODELO_OPEN_CLIP}@{MODELO_COMMIT[:8]}:{VERSAO}" if m else ""


# ================================================================ quadros-chave
def _cenas_pyscenedetect(caminho: str) -> list[tuple[float, float]] | None:
    try:
        from scenedetect import AdaptiveDetector, detect
    except Exception:  # noqa: BLE001 - sem o pacote: o detector próprio
        return None
    try:
        lista = detect(caminho, AdaptiveDetector(), show_progress=False)
    except Exception as e:  # noqa: BLE001
        log.warning("PySceneDetect falhou em %s (%s); uso o detector por histograma", os.path.basename(caminho), e)
        return None
    return [(float(a.get_seconds()), float(b.get_seconds())) for a, b in lista]


def _cenas_histograma(caminho: str, dur: float | None = None, hz: float = 4.0) -> list[tuple[float, float]]:
    """Detector próprio (sem dependência nova): histograma HSV 16x8 a 4 amostras por segundo, troca de cena acima de CORTE_HIST."""
    import cv2
    cap = cv2.VideoCapture(caminho)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        total = float(dur) if dur else (n / fps if n and fps else 0.0)
        passo = max(1, int(round(fps / hz)))
        cortes, ant, i, t = [], None, 0, 0.0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % passo == 0:
                ok, q = cap.retrieve()
                if not ok:
                    break
                t = i / fps
                peq = cv2.resize(q, (160, max(16, int(160 * q.shape[0] / max(1, q.shape[1])))), interpolation=cv2.INTER_AREA)
                h = cv2.calcHist([cv2.cvtColor(peq, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256])
                cv2.normalize(h, h)
                if ant is not None and cv2.compareHist(ant, h, cv2.HISTCMP_BHATTACHARYYA) > CORTE_HIST:
                    cortes.append(t)
                ant = h
            i += 1
        total = max(total, t)
    finally:
        cap.release()
    marcos = [0.0] + cortes + [total]
    return [(a, b) for a, b in zip(marcos, marcos[1:]) if b > a]


def cenas(caminho: str, dur: float | None = None) -> tuple[list[tuple[float, float]], str]:
    """As cenas do clipe e quem achou ('pyscenedetect' ou 'histograma'). Sem corte nenhum: o clipe inteiro é uma cena."""
    lista = _cenas_pyscenedetect(caminho)
    nome = "pyscenedetect"
    if lista is None:
        lista, nome = _cenas_histograma(caminho, dur), "histograma"
    if not lista:
        d = float(dur or _duracao(caminho) or 0.0)
        lista = [(0.0, d)] if d > 0 else []
    return lista, nome


def _duracao(caminho: str) -> float:
    import cv2
    cap = cv2.VideoCapture(caminho)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        return float(n / fps) if n and fps else 0.0
    finally:
        cap.release()


def _cenas_de_quadros(kfs: list[tuple[float, str]], dur: float | None = None) -> list[tuple[float, float]]:
    """Cenas pelos quadros-chave do ingest (histograma entre vizinhos): sem abrir o vídeo."""
    import cv2
    cortes, ant = [], None
    for t, f in kfs:
        q = cv2.imread(f)
        if q is None:
            continue
        peq = cv2.resize(q, (160, max(16, int(160 * q.shape[0] / max(1, q.shape[1])))), interpolation=cv2.INTER_AREA)
        h = cv2.calcHist([cv2.cvtColor(peq, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 8], [0, 180, 0, 256])
        cv2.normalize(h, h)
        if ant is not None and cv2.compareHist(ant, h, cv2.HISTCMP_BHATTACHARYYA) > CORTE_HIST:
            cortes.append(t)
        ant = h
    fim = float(dur) if dur else (kfs[-1][0] + 1.0 if kfs else 0.0)
    marcos = [0.0] + cortes + [fim]
    return [(a, b) for a, b in zip(marcos, marcos[1:]) if b > a]


def _mais_perto(kfs: list[tuple[float, str]], t: float, folga: float = 1.6) -> str | None:
    """O quadro-chave do ingest mais perto do tempo pedido (o ingest guarda ~1 por segundo); longe demais = None."""
    if not kfs:
        return None
    tt, f = min(kfs, key=lambda x: abs(x[0] - t))
    return f if abs(tt - t) <= folga else None


def planos_de(cenas_: list[tuple[float, float]]) -> list[dict]:
    """Cenas -> planos de até PLANO_MAX_S, cada um com seus quadros-chave (tempos). Cena curta demais é pulada."""
    out = []
    for c, (a, b) in enumerate(cenas_):
        d = b - a
        if d < PLANO_MIN_S:
            continue
        n = max(1, math.ceil(d / PLANO_MAX_S))
        for k in range(n):
            t0, t1 = a + d * k / n, a + d * (k + 1) / n
            dd = t1 - t0
            tq = [t0 + dd * 0.5] if dd < 2.0 else [t0 + dd * 0.3, t0 + dd * 0.7]
            out.append({"cena": c, "t0": round(t0, 2), "t1": round(t1, 2), "tq": [round(x, 2) for x in tq]})
    if sum(len(p["tq"]) for p in out) > QUADROS_MAX_CLIPE:      # clipe muito longo: um quadro por plano
        for p in out:
            p["tq"] = [round((p["t0"] + p["t1"]) / 2, 2)]
        out = out[:QUADROS_MAX_CLIPE]
    return out


def ler_quadros(caminho: str, tempos: list[float], lado: int = 384) -> list[np.ndarray | None]:
    """Os quadros nos tempos pedidos (BGR, lado maior `lado`). Quadro que não lê vem None."""
    import cv2
    out = []
    cap = cv2.VideoCapture(caminho)
    try:
        for t in tempos:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(t)) * 1000.0)
            ok, q = cap.read()
            if not ok or q is None:
                out.append(None)
                continue
            esc = lado / max(q.shape[:2])
            if esc < 1:
                q = cv2.resize(q, (max(1, int(q.shape[1] * esc)), max(1, int(q.shape[0] * esc))), interpolation=cv2.INTER_AREA)
            out.append(q)
    finally:
        cap.release()
    return out


# ================================================================ texto e imagem para o modelo (iguais ao open_clip)
def limpar_texto(s: str) -> str:
    """O "canonicalize" do open_clip para o SigLIP 2: sem pontuação ASCII, minúsculo, espaços únicos (acentos ficam)."""
    s = unicodedata.normalize("NFC", html.unescape(html.unescape(str(s or ""))).strip())
    s = s.replace("_", " ").translate(str.maketrans("", "", string.punctuation)).lower()
    return " ".join(s.split())


def preparar_imagem(bgr: np.ndarray) -> np.ndarray:
    """BGR -> (3, 256, 256) float32 normalizado (média e desvio 0,5: o "squash" do SigLIP)."""
    import cv2
    rgb = cv2.cvtColor(cv2.resize(bgr, (LADO, LADO), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    return ((rgb.astype(np.float32) / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)


def _normalizar(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def nota(sim: np.ndarray | float, escala: float, vies: float) -> np.ndarray:
    """Probabilidade do SigLIP: sigmoide(cos x escala + viés)."""
    z = np.asarray(sim, np.float64) * float(escala) + float(vies)
    return 1.0 / (1.0 + np.exp(-z))


# ================================================================ o processo filho (roda também fora do pacote motor)
def _tokens(tok_arq: str, frases: list[str]) -> np.ndarray:
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(tok_arq)
    tok.enable_truncation(CONTEXTO)
    tok.enable_padding(length=CONTEXTO, pad_id=0)
    return np.asarray([e.ids for e in tok.encode_batch([limpar_texto(f) for f in frases])], np.int64)


def _filho_onnx(pasta: str, imagens: list[str], frases: list[str]) -> dict:
    import cv2
    import onnxruntime as ort
    meta = json.loads(pathlib.Path(pasta, "meta.json").read_text())
    op = ort.SessionOptions()
    op.intra_op_num_threads = int(os.environ.get("EDITOR_THREADS", "2") or 2)
    op.log_severity_level = 3
    out = {"escala": float(meta["escala"]), "vies": float(meta["vies"]), "dim": int(meta["dim"])}
    if imagens:
        s = ort.InferenceSession(str(pathlib.Path(pasta, "visual.onnx")), sess_options=op, providers=["CPUExecutionProvider"])
        nome = s.get_inputs()[0].name
        vs = []
        for i in range(0, len(imagens), 16):
            lote = np.stack([preparar_imagem(cv2.imread(p)) for p in imagens[i:i + 16]])
            vs.append(s.run(None, {nome: lote})[0])
        out["imagens"] = _normalizar(np.concatenate(vs))
        del s
    if frases:
        s = ort.InferenceSession(str(pathlib.Path(pasta, "texto.onnx")), sess_options=op, providers=["CPUExecutionProvider"])
        ids = _tokens(str(pathlib.Path(pasta, "tokenizer.json")), frases)
        out["textos"] = _normalizar(s.run(None, {s.get_inputs()[0].name: ids})[0])
    return out


def _carregar_open_clip():
    import open_clip
    import torch
    torch.set_num_threads(int(os.environ.get("EDITOR_THREADS", "2") or 2))
    # 16/12 (fechamento, achado do revisor): o motor de reserva em torch fica fixado na mesma revisão do ONNX (MODELO_COMMIT);
    # sem isso baixava a revisão mais nova do Hugging Face na hora
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    try:
        from huggingface_hub import snapshot_download
        local = snapshot_download(MODELO_HF, revision=MODELO_COMMIT)
        modelo, _, _ = open_clip.create_model_and_transforms(f"local-dir:{local}")
    except Exception:  # noqa: BLE001 - open_clip sem "local-dir:": o caminho de antes, com aviso
        log.warning("open_clip sem local-dir: o SigLIP 2 em torch vem do hub sem revisão fixa")
        modelo, _, _ = open_clip.create_model_and_transforms(f"hf-hub:{MODELO_HF}")
    modelo.eval()
    return modelo, torch


def _filho_torch(pasta: str | None, imagens: list[str], frases: list[str]) -> dict:
    import cv2
    modelo, torch = _carregar_open_clip()
    out = {"escala": float(modelo.logit_scale.exp().item()), "vies": float(modelo.logit_bias.item()),
           "dim": int(modelo.text_projection.shape[-1]) if hasattr(modelo, "text_projection") and modelo.text_projection is not None else 768}
    with torch.no_grad():
        if imagens:
            vs = []
            for i in range(0, len(imagens), 16):
                lote = torch.from_numpy(np.stack([preparar_imagem(cv2.imread(p)) for p in imagens[i:i + 16]]))
                vs.append(modelo.encode_image(lote).float().numpy())
            out["imagens"] = _normalizar(np.concatenate(vs))
        if frases:
            tok = pathlib.Path(pasta or "", "tokenizer.json")
            if pasta and tok.is_file():
                ids = torch.from_numpy(_tokens(str(tok), frases))
            else:
                import open_clip
                ids = open_clip.get_tokenizer(f"hf-hub:{MODELO_HF}")([limpar_texto(f) for f in frases])
            out["textos"] = _normalizar(modelo.encode_text(ids).float().numpy())
    out["dim"] = int((out.get("imagens") if "imagens" in out else out.get("textos", np.zeros((1, out["dim"])))).shape[-1])
    return out


def exportar_onnx(destino: str, *, quantizar_texto: bool = True) -> dict:
    """Exporta o SigLIP 2 para ONNX (roda num Python COM torch e open_clip, no build da imagem): visual.onnx (372 MB), texto.onnx
    (540 MB: só a tabela de 256 mil tokens em int8 se `quantizar_texto`; 1,13 GB em fp32), tokenizer.json e meta.json
    (escala, viés, dimensão, modelo, commit). Confere a saída do ONNX contra o torch e grava a diferença no meta."""
    import torch
    modelo, _ = _carregar_open_clip()
    dest = pathlib.Path(destino)
    dest.mkdir(parents=True, exist_ok=True)

    class _Img(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            return self.m.encode_image(x)

    class _Txt(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, ids):
            return self.m.encode_text(ids)

    x = torch.randn(2, 3, LADO, LADO)
    ids = torch.ones(2, CONTEXTO, dtype=torch.long)
    t0 = time.time()
    torch.onnx.export(_Img(modelo), (x,), str(dest / "visual.onnx"), input_names=["imagem"], output_names=["vetor"],
                      dynamic_axes={"imagem": {0: "n"}, "vetor": {0: "n"}}, opset_version=17, dynamo=False)
    bruto = dest / "texto_fp32.onnx"
    torch.onnx.export(_Txt(modelo), (ids,), str(bruto), input_names=["ids"], output_names=["vetor"],
                      dynamic_axes={"ids": {0: "n"}, "vetor": {0: "n"}}, opset_version=17, dynamo=False)
    if quantizar_texto:
        from onnxruntime.quantization import QuantType, quantize_dynamic
        # 16/12 (prova): int8 em TUDO derrubou o cosseno contra o torch para 0,77 (frase vira outra); só a tabela de tokens
        # (Gather) em int8 fica em 0,9989 no pior caso de 14 frases e o arquivo cai de 1,13 GB para 540 MB
        quantize_dynamic(str(bruto), str(dest / "texto.onnx"), weight_type=QuantType.QInt8, op_types_to_quantize=["Gather"])
        bruto.unlink()
    else:
        os.replace(bruto, dest / "texto.onnx")
    from huggingface_hub import hf_hub_download
    shutil.copy(hf_hub_download(MODELO_HF, "tokenizer.json", revision=MODELO_COMMIT), dest / "tokenizer.json")
    meta = {"modelo": MODELO_HF, "commit": MODELO_COMMIT, "escala": float(modelo.logit_scale.exp().item()),
            "vies": float(modelo.logit_bias.item()), "dim": 0, "texto_int8": bool(quantizar_texto), "versao": VERSAO,
            "exportado_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "segundos": round(time.time() - t0, 1)}
    with torch.no_grad():                                          # a conferência: mesma entrada, torch x ONNX
        ref_i = _normalizar(modelo.encode_image(x).numpy())
        frases = ["pote de cacau em pó com etiqueta de preço", "funcionário de camisa vermelha comemorando"]
        ref_t = _normalizar(modelo.encode_text(torch.from_numpy(_tokens(str(dest / "tokenizer.json"), frases))).numpy())
    meta["dim"] = int(ref_i.shape[-1])
    (dest / "meta.json").write_text(json.dumps(meta, indent=1))
    import onnxruntime as ort
    si = ort.InferenceSession(str(dest / "visual.onnx"), providers=["CPUExecutionProvider"])
    st = ort.InferenceSession(str(dest / "texto.onnx"), providers=["CPUExecutionProvider"])
    oi = _normalizar(si.run(None, {"imagem": x.numpy()})[0])
    ot = _normalizar(st.run(None, {"ids": _tokens(str(dest / "tokenizer.json"), frases)})[0])
    meta["confere_cos_imagem"] = round(float(np.min(np.sum(oi * ref_i, -1))), 5)
    meta["confere_cos_texto"] = round(float(np.min(np.sum(ot * ref_t, -1))), 5)
    (dest / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def _main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="broll_busca")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("vetores", help="(filho) imagens e frases -> vetores normalizados (.npz)")
    v.add_argument("--motor", choices=("onnx", "torch"), required=True)
    v.add_argument("--pasta", default="")
    v.add_argument("--entrada", required=True, help="json {imagens: [...], frases: [...]}")
    v.add_argument("--saida", required=True)
    e = sub.add_parser("exportar", help="SigLIP 2 -> ONNX (precisa de torch e open_clip)")
    e.add_argument("destino")
    e.add_argument("--texto-fp32", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "exportar":
        print(json.dumps(exportar_onnx(a.destino, quantizar_texto=not a.texto_fp32), indent=1))
        return 0
    ent = json.loads(pathlib.Path(a.entrada).read_text())
    imagens, frases = list(ent.get("imagens") or []), list(ent.get("frases") or [])
    r = _filho_onnx(a.pasta, imagens, frases) if a.motor == "onnx" else _filho_torch(a.pasta or None, imagens, frases)
    np.savez(a.saida, imagens=r.get("imagens", np.zeros((0, r["dim"]), np.float32)),
             textos=r.get("textos", np.zeros((0, r["dim"]), np.float32)),
             meta=np.asarray([r["escala"], r["vies"], r["dim"]], np.float64))
    return 0


# ================================================================ o lado do worker: abre o filho e lê a resposta
def _timeout_s() -> float:
    """16/12 (fechamento, achado do revisor): EDITOR_BROLL_TIMEOUT_S vazio ou inválido vale o padrão (antes: ValueError)."""
    try:
        return float(os.environ.get("EDITOR_BROLL_TIMEOUT_S", "") or TIMEOUT_S)
    except ValueError:
        return TIMEOUT_S


@contextlib.contextmanager
def _vez_do_modelo(cfg, espera_s: float):
    """Trava entre processos (`<dados>/tmp/siglip.lock`). O sistema solta sozinho se o dono morrer. TimeoutError se a vez não chega."""
    try:
        import fcntl
        arq = pathlib.Path(cfg.dados) / "tmp" / "siglip.lock"
        arq.parent.mkdir(parents=True, exist_ok=True)
        fd = open(arq, "a")                               # noqa: SIM115 - fechado no fim: fechar solta a trava
    except (ImportError, OSError, AttributeError):
        yield                                              # sistema sem trava de arquivo: segue como antes de 22/12
        return
    fim = time.monotonic() + max(0.0, espera_s)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= fim:
                    raise TimeoutError("o modelo de imagem está ocupado com outro filme") from None
                time.sleep(min(0.5, max(0.01, fim - time.monotonic())))
        yield
    finally:
        fd.close()


class Vetorizador:
    """Imagens (arquivos) e frases -> vetores, num processo filho. `imagens()`/`textos()` devolvem (N, D) normalizado."""

    def __init__(self, cfg, motor: str | None = None):
        self.cfg = cfg
        self.motor = motor or motor_disponivel(cfg)
        self.escala, self.vies, self.nome = 1.0, 0.0, f"siglip2-{self.motor}"
        self.espera_s = _timeout_s()                        # quanto esperar a vez (22/12): um filho por vez na máquina

    def _rodar(self, imagens: list[str], frases: list[str]) -> tuple[np.ndarray, np.ndarray]:
        if not self.motor:
            raise RuntimeError("sem motor de b-roll (nem ONNX nem torch)")
        # 22/12: dois filmes pedindo ao mesmo tempo abriam dois modelos de 1 a 4 GB, cada um tendo medido a memória ANTES do outro
        # carregar. Agora um de cada vez, entre processos; a memória é medida já com a vez na mão.
        with _vez_do_modelo(self.cfg, self.espera_s):
            return self._rodar_na_vez(imagens, frases)

    def _rodar_na_vez(self, imagens: list[str], frases: list[str]) -> tuple[np.ndarray, np.ndarray]:
        livre = _memoria_livre_gb()
        pede = float(os.environ.get("EDITOR_BROLL_MEM_GB", "") or MEM_GB.get(self.motor, 4.5))
        if livre is not None and livre < pede:
            raise MemoryError(f"memória livre {livre:.1f} GB, o índice de b-roll ({self.motor}) pede {pede:.1f} GB")
        py = sys.executable if self.motor == "onnx" else python_visao()
        with tempfile.TemporaryDirectory(prefix="broll_") as tmp:
            ent, sai = pathlib.Path(tmp, "entrada.json"), pathlib.Path(tmp, "saida.npz")
            ent.write_text(json.dumps({"imagens": imagens, "frases": frases}, ensure_ascii=False))
            env = dict(os.environ)
            t = str(int(os.environ.get("EDITOR_THREADS", "2") or 2))
            env.update(OMP_NUM_THREADS=t, OPENBLAS_NUM_THREADS=t, MKL_NUM_THREADS=t, HF_HUB_DISABLE_TELEMETRY="1")
            cmd = [py, "-I", str(pathlib.Path(__file__).resolve()), "vetores", "--motor", self.motor,
                   "--pasta", str(pasta_modelo(self.cfg)), "--entrada", str(ent), "--saida", str(sai)]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=_timeout_s(),
                               env=env, cwd=tmp)
            if r.returncode != 0 or not sai.is_file():
                raise RuntimeError(f"filho do b-roll falhou ({r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")
            z = np.load(sai)
            self.escala, self.vies = float(z["meta"][0]), float(z["meta"][1])
            return z["imagens"].astype(np.float32), z["textos"].astype(np.float32)

    def imagens(self, arquivos: list[str]) -> np.ndarray:
        return self._rodar(list(arquivos), [])[0]

    def textos(self, frases: list[str]) -> np.ndarray:
        return self._rodar([], list(frases))[1]


def _memoria_livre_gb() -> float | None:
    try:
        from motor.etapas.pessoa import memoria_livre_gb
        return memoria_livre_gb()
    except Exception:  # noqa: BLE001
        return None


# ================================================================ índice no armazenamento
def prefixo_projeto(projeto: str) -> str:
    return f"derivados/{projeto}/broll"


def _assin_arquivo(caminho: str) -> list:
    try:
        st = os.stat(caminho)
        return [int(st.st_size), int(st.st_mtime)]
    except OSError:
        return [None, None]


def ler_indice(arm, prefixo: str) -> tuple[dict, np.ndarray]:
    """O índice gravado (vazio se não existe ou não lê: quem chama indexa de novo; nunca derruba)."""
    vet = np.zeros((0, 0), np.float32)
    try:
        ind = arm.ler_json(f"{prefixo}/indice.json", padrao={}) or {}
        if ind.get("planos"):
            vet = np.load(arm.caminho(f"{prefixo}/vetores.npy")).astype(np.float32)
    except Exception as e:  # noqa: BLE001 - arquivo truncado, armazenamento fora do ar
        log.warning("índice de b-roll em %s não leu (%s): indexo de novo", prefixo, e)
        return {}, vet
    return ind, vet


def indexar(cfg, arm, clipes: list[dict], prefixo: str, *, vetorizador=None, progresso=None, projeto: str | None = None) -> dict:
    """Indexa (ou reaproveita) os clipes. `clipes` = [{"id", "caminho", "dur"?, "origem"?}]. Grava `<prefixo>/indice.json` e
    `<prefixo>/vetores.npy` (float16). Devolve o relatório: novos, reaproveitados, quadros, motor, segundos, avisos."""
    t_ini = time.time()
    vz = vetorizador or Vetorizador(cfg)
    assin_mod = assinatura_modelo(cfg) if vetorizador is None else f"{getattr(vz, 'nome', 'vetorizador')}:{VERSAO}"
    ant, vet_ant = ler_indice(arm, prefixo)
    if ant.get("modelo") != assin_mod or ant.get("versao") != VERSAO:
        ant, vet_ant = {}, np.zeros((0, 0), np.float32)
    rel = {"novos": 0, "reaproveitados": 0, "quadros": 0, "motor": getattr(vz, "nome", None), "avisos": []}
    clipes_out, planos_out, vetores = {}, [], []
    pendentes = []
    for c in clipes:
        cid, cam = str(c["id"]), str(c["caminho"])
        assin = _assin_arquivo(cam)
        velho = (ant.get("clipes") or {}).get(cid)
        linhas = [p for p in ant.get("planos", []) if p.get("clipe") == cid] if velho else []
        cabe = all(0 <= i < len(vet_ant) for p in linhas for i in p.get("linhas") or [])
        if velho and velho.get("assinatura") == assin and assin[0] is not None and cabe:
            for p in linhas:
                novo = dict(p, linhas=[len(vetores) + k for k in range(len(p["linhas"]))])
                vetores.extend(vet_ant[i] for i in p["linhas"])
                planos_out.append(novo)
            clipes_out[cid] = velho
            rel["reaproveitados"] += 1
            continue
        if assin[0] is None:
            rel["avisos"].append(f"clipe {cid} sem arquivo local: fica fora do índice")
            continue
        pendentes.append((c, assin))
    orcamento = int(os.environ.get("EDITOR_BROLL_MAX_QUADROS", QUADROS_MAX_RODADA) or QUADROS_MAX_RODADA)
    with tempfile.TemporaryDirectory(prefix="broll_q_") as tmp:
        arqs, novos_planos = [], []
        for n, (c, assin) in enumerate(pendentes):
            cid, cam = str(c["id"]), str(c["caminho"])
            if progresso:
                progresso(n / max(1, len(pendentes)), f"Procurando os planos do clipe {n + 1} de {len(pendentes)} para o b-roll.")
            # 16/12 (prova): ler o 4K HEVC do celular custa ~1 s por quadro buscado e ~0,8x o tempo real para achar as cenas.
            # Clipe do projeto já tem as cenas da análise e os quadros-chave do ingest (um por GOP, sem decodificar o 4K): usa
            # esses e não abre o vídeo. Só o clipe sem eles (acervo) passa pelo PySceneDetect e pela leitura do arquivo.
            kfs = sorted((float(t), str(f)) for t, f in (c.get("quadros") or []) if f and os.path.isfile(str(f)))
            if c.get("cenas"):
                lista, detector = [(float(a), float(b)) for a, b in c["cenas"] if float(b) > float(a)], "analise"
            elif kfs:
                lista, detector = _cenas_de_quadros(kfs, c.get("dur")), "quadros_chave"
            else:
                lista, detector = cenas(cam, c.get("dur"))
            pls = planos_de(lista)
            tempos = [t for p in pls for t in p["tq"]]
            if len(arqs) + len(tempos) > orcamento:
                rel["avisos"].append(f"teto de {orcamento} quadros por rodada: clipe {cid} entra na próxima")
                continue
            if kfs:
                quadros = [_mais_perto(kfs, t) for t in tempos]
            else:
                quadros = ler_quadros(cam, tempos)
            k = 0
            for p in pls:
                idx, usados = [], set()
                for _t in p["tq"]:
                    q = quadros[k]
                    k += 1
                    if q is None or (isinstance(q, str) and q in usados):
                        continue
                    if isinstance(q, str):                  # quadro-chave do ingest: o arquivo já existe
                        usados.add(q)
                        f = q
                    else:
                        import cv2
                        f = str(pathlib.Path(tmp, f"q{len(arqs):05d}.jpg"))
                        cv2.imwrite(f, q, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    idx.append(len(arqs))
                    arqs.append(f)
                if idx:
                    novos_planos.append((cid, dict(p, clipe=cid, origem=c.get("origem") or "projeto"), idx))
            clipes_out[cid] = {"assinatura": assin, "detector": detector, "cenas": len(lista), "planos": len(pls),
                               "arquivo": c.get("arquivo") or cid}
            rel["novos"] += 1
        if arqs:
            v_novos = np.asarray(vz.imagens(arqs), np.float32)
            for _cid, p, idx in novos_planos:
                p["linhas"] = [len(vetores) + j for j in range(len(idx))]
                vetores.extend(v_novos[i] for i in idx)
                planos_out.append(p)
            rel["quadros"] = len(arqs)
    dim = int(vetores[0].shape[-1]) if vetores else int(ant.get("dim") or 0)
    mat = np.stack(vetores).astype(np.float16) if vetores else np.zeros((0, dim), np.float16)
    ind = {"versao": VERSAO, "modelo": assin_mod, "dim": dim, "escala": float(getattr(vz, "escala", 1.0)),
           "vies": float(getattr(vz, "vies", 0.0)), "clipes": clipes_out, "planos": planos_out,
           "atualizado_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if not rel["quadros"] and ant:                                 # o modelo não rodou: escala/viés ficam os do índice antigo
        ind["escala"], ind["vies"] = ant.get("escala", ind["escala"]), ant.get("vies", ind["vies"])
    buf = io.BytesIO()
    np.save(buf, mat)
    arm.gravar_bytes(f"{prefixo}/vetores.npy", buf.getvalue())
    arm.gravar_json(f"{prefixo}/indice.json", ind)
    rel["segundos"] = round(time.time() - t_ini, 2)
    rel["planos"] = len(planos_out)
    if rel["quadros"]:
        _registrar_uso(cfg, projeto, f"indexou {rel['quadros']} quadros de {rel['novos']} clipes ({rel['motor']})")
    return rel


def _registrar_uso(cfg, projeto, detalhe: str) -> None:
    """Regra do dono (16/12): todo uso de ferramenta é registrado com o custo (aqui US$ 0, local)."""
    try:
        from motor import ferramentas_registro
        ferramentas_registro.registrar_uso(cfg, "siglip2", projeto=projeto, custo_usd=0.0, detalhe=detalhe)
    except Exception:  # noqa: BLE001 - sem o registro, segue (nunca derruba o filme)
        pass


def indexar_projeto(cfg, arm, projeto: str, analises: list[dict], *, vetorizador=None, progresso=None) -> dict:
    """Os clipes do projeto (as análises do catálogo): o id do índice é o id do arquivo (o catálogo traduz para C01...)."""
    clipes = []
    for a in analises:
        arq = a.get("arquivo") or {}
        if not arq.get("id") or not arq.get("chave"):
            continue
        if str(arq.get("tipo") or "video") not in ("video", ""):
            continue
        try:
            cam = str(arm.caminho(arq["chave"]))
        except Exception:  # noqa: BLE001
            continue
        quadros = []
        for q in (a.get("derivados") or {}).get("quadros_chave") or []:
            try:
                quadros.append((float(q["t"]), str(arm.caminho(q["chave"]))))
            except Exception:  # noqa: BLE001 - quadro sumido: o índice usa os que há
                continue
        cenas_a = [(c["t0"], c["t1"]) for c in (a.get("sinais") or {}).get("cenas") or [] if c.get("t1") is not None]
        clipes.append({"id": arq["id"], "caminho": cam, "dur": (a.get("midia") or {}).get("duracao"), "origem": "projeto",
                       "arquivo": arq["id"], "quadros": quadros, "cenas": cenas_a})
    return indexar(cfg, arm, clipes, prefixo_projeto(projeto), vetorizador=vetorizador, progresso=progresso, projeto=projeto)


def indexar_acervo(cfg, arm, *, vetorizador=None, progresso=None) -> dict:
    """O acervo de b-roll da biblioteca (só o que pode usar: ativo e com licença válida)."""
    from motor import biblioteca
    clipes = []
    for i in biblioteca.ler(cfg, "broll"):
        if not i.get("ativo", True) or biblioteca.problema_licenca_item("broll", i.get("licenca")) or not i.get("chave"):
            continue
        clipes.append({"id": i["id"], "caminho": str(arm.caminho(i["chave"])), "dur": i.get("dur"), "origem": "acervo",
                       "arquivo": i["chave"]})
    return indexar(cfg, arm, clipes, CHAVE_ACERVO, vetorizador=vetorizador, progresso=progresso)


# ================================================================ busca
def buscar(cfg, arm, frases: list[str], *, projeto: str | None = None, acervo: bool = True, k: int = 3,
           minimo: float | None = None, vetorizador=None) -> dict[str, list[dict]]:
    """Para cada frase, os melhores planos: [{"origem", "clipe", "t0", "t1", "tq", "tqs", "nota", "sim"}], melhor primeiro.
    Nota = probabilidade do SigLIP (0..1); abaixo de `minimo` não entra (padrão: NOTA_MIN com o acervo junto, NOTA_APOIO na
    busca só do projeto). Sem índice ou sem motor: listas vazias.
    16/12 (onda 8): `tq` é UM tempo, o do quadro-chave que mais parece com a frase (antes era a lista de quadros do plano, e
    quem fazia float(tq) para achar o momento do catálogo descartava todo achado real); a lista inteira fica em `tqs`."""
    frases = [f for f in dict.fromkeys(str(x).strip() for x in frases) if f]
    out: dict[str, list[dict]] = {f: [] for f in frases}
    if not frases:
        return out
    indices = []
    if projeto:
        indices.append(ler_indice(arm, prefixo_projeto(projeto)))
    if acervo:
        indices.append(ler_indice(arm, CHAVE_ACERVO))
    indices = [(i, v) for i, v in indices if i.get("planos") and v.size]
    if not indices:
        return out
    vz = vetorizador or Vetorizador(cfg)
    tv = np.asarray(vz.textos(frases), np.float32)
    # 16/12 (onda 8): a busca só no material do projeto (`acervo=False`) é a do APOIO POR FRASE (a direção troca a frase por
    # um plano do filme sem ninguém olhar a imagem): vale a nota mínima do apoio. Com o acervo junto é a seção do catálogo, que
    # o diretor lê e julga: vale NOTA_MIN. `minimo` explícito manda nos dois casos.
    lim = float(minimo) if minimo is not None else (NOTA_MIN if acervo else NOTA_APOIO)
    for ind, vet in indices:
        if vet.shape[-1] != tv.shape[-1]:
            log.warning("índice de b-roll com dimensão %s, o texto tem %s: refaça o índice", vet.shape[-1], tv.shape[-1])
            continue
        sims = _normalizar(vet) @ tv.T                                 # (quadros, frases)
        for j, f in enumerate(frases):
            for p in ind["planos"]:
                sims_p = [float(sims[i, j]) for i in p["linhas"]]
                s = max(sims_p)
                pr = float(nota(s, ind.get("escala", 1.0), ind.get("vies", 0.0)))
                if pr >= lim:
                    tqs = list(p["tq"]) if isinstance(p.get("tq"), (list, tuple)) else [p.get("tq")]
                    tqs = [float(t) for t in tqs if t is not None] or [round((float(p["t0"]) + float(p["t1"])) / 2, 2)]
                    out[f].append({"origem": p.get("origem") or "projeto", "clipe": p["clipe"], "t0": p["t0"], "t1": p["t1"],
                                   "tq": tqs[min(sims_p.index(s), len(tqs) - 1)], "tqs": tqs, "nota": round(pr, 4), "sim": round(s, 4)})
    for f in frases:
        # 16/12 (fechamento da onda 6, achado do revisor): o corte em k é POR ORIGEM (projeto e acervo, cada um com até k).
        # Antes os dois disputavam as mesmas k vagas e três clipes bons do acervo expulsavam o material do projeto da seção do
        # diretor (que só mostra o projeto). A lista final continua da maior semelhança para a menor.
        lista, por_clipe, por_origem = [], {}, {}
        for h in sorted(out[f], key=lambda h: -h["sim"]):
            ch = (h["origem"], h["clipe"])
            if por_clipe.get(ch, 0) >= POR_CLIPE_MAX or por_origem.get(h["origem"], 0) >= k:
                continue
            por_clipe[ch] = por_clipe.get(ch, 0) + 1
            por_origem[h["origem"]] = por_origem.get(h["origem"], 0) + 1
            lista.append(h)
        out[f] = lista
    _registrar_uso(cfg, projeto, f"buscou {len(frases)} frases")
    return out


if __name__ == "__main__":
    sys.exit(_main())
