"""Imagem de apoio por IA (22/12): DESLIGADA por padrão. Com EDITOR_APOIO_IA=1, só para a frase em que um banco com chave respondeu e
não tinha a imagem. Falha (rede, 429, prazo, memória do modelo, falta de chave) nunca vira imagem gerada.

Modelo e preço conferidos em 22/12/2026:
- https://docs.cloud.google.com/vertex-ai/generative-ai/docs/multimodal/image-generation (corpo do pedido: responseModalities,
  imageConfig.aspectRatio e imageSize; a imagem volta em inlineData) e https://aistudio.google.com/docs/pricing (US$ por imagem);
- a chave que o motor usa (modo expresso, cabeçalho x-goog-api-key) aceita `gemini-3.1-flash-image`
  (.../docs/start/express-mode/overview). O `gemini-nano-banana-3` é mais novo e mais barato, mas não está na lista do modo
  expresso: vai na frente e, se a conta responder 404, o processo passa para o seguinte e não tenta de novo.

Teto por filme (projeto): EDITOR_APOIO_IA_MAX imagens e EDITOR_APOIO_IA_USD dólares, contados em projetos/<p>/apoio/ia.json,
que vale para todas as versões do filme. Toda imagem paga entra no livro de gastos, mesmo a que foi recusada depois."""
from __future__ import annotations

import base64
import json
import logging
import os
import pathlib
import urllib.error
import urllib.request

from motor.apoio_externo import num

log = logging.getLogger("motor.apoio.ia")

# (modelo, tamanho, US$ por imagem nesse tamanho)
MODELOS = (("gemini-nano-banana-3", "2K", 0.0504), ("gemini-3.1-flash-image", "1K", 0.067))
PRECO_DESCONHECIDO = 0.24
TEMPO_S = 120
IMAGEM_MAX = 30 << 20
ROSTO_MAX = 0.12                      # rosto mais alto que isto no quadro: parece uma pessoa de verdade, a imagem não entra
_FORA: set = set()                    # modelo que esta chave não alcança (vale para o processo)


class SemImagem(RuntimeError):
    """A imagem não saiu (teto, cota, recusa): o motivo já é uma frase."""


def ligada(cfg=None) -> bool:
    """DESLIGADA por padrão: só com EDITOR_APOIO_IA=1 (e a chave). Quem decide a vez dela é servico.Apoio._por_ia."""
    return os.environ.get("EDITOR_APOIO_IA", "0").strip() == "1" and bool(os.environ.get("EDITOR_VERTEX_KEY", "").strip())


def _modelos() -> list[tuple[str, str, float]]:
    fixo = os.environ.get("EDITOR_APOIO_IA_MODELO", "").strip()
    if fixo:
        return [next((m for m in MODELOS if m[0] == fixo), (fixo, "1K", PRECO_DESCONHECIDO))]
    return [m for m in MODELOS if m[0] not in _FORA]


def gasto(arm, projeto: str) -> dict:
    d = arm.ler_json(f"projetos/{projeto}/apoio/ia.json", padrao={}) or {}
    return {"imagens": int(d.get("imagens") or 0), "usd": float(d.get("usd") or 0.0)}


def cabe(arm, projeto: str, reservadas: int = 0) -> str | None:
    """None se ainda cabe mais uma (além das `reservadas` nesta direção); senão a frase do teto."""
    ms = _modelos()
    if not ms:
        return "nenhum modelo de imagem alcançado por esta chave"
    g, n, usd = gasto(arm, projeto), int(num("EDITOR_APOIO_IA_MAX", 6)), num("EDITOR_APOIO_IA_USD", 0.40)
    if g["imagens"] + reservadas + 1 > n:
        return f"o filme já usou o teto de {n} imagens por IA"
    if g["usd"] + (reservadas + 1) * ms[0][2] > usd + 1e-9:
        return f"o filme já usou o teto de US$ {usd:.2f} em imagem por IA".replace(".", ",")
    return None


def instrucao(busca: str, busca_en: str | None) -> str:
    return ("Vertical candid photograph taken by a person with a real camera in Brazil, natural light, true colors, slight imperfections, "
            f"no studio look. Scene: {busca_en or busca} ({busca}). "
            "If people appear, show them from behind, from a distance or cropped to hands and body: no recognizable face. "
            "No text, no letters, no numbers, no price tags, no logos, no brand names, no product packaging, no signs, no watermark, "
            "no borders, no collage.")


def _pedir(modelo: str, tamanho: str, texto: str, razao: str, abrir=None) -> bytes:
    from motor.cerebro.gemini_vertex import BASE
    chave = os.environ.get("EDITOR_VERTEX_KEY", "").strip()
    corpo = {"contents": [{"role": "user", "parts": [{"text": texto}]}],
             "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": razao, "imageSize": tamanho}}}
    rq = urllib.request.Request(f"{BASE}{modelo}:generateContent", data=json.dumps(corpo).encode(),
                                headers={"Content-Type": "application/json", "x-goog-api-key": chave})
    with (abrir or urllib.request.urlopen)(rq, timeout=TEMPO_S) as f:
        d = json.loads(f.read(IMAGEM_MAX * 2))
    for c in d.get("candidates") or []:
        for parte in (c.get("content") or {}).get("parts") or []:
            dado = (parte.get("inlineData") or {}).get("data")
            if dado and not parte.get("thought"):
                return base64.b64decode(dado)
    return b""


def gerar(cfg, arm, projeto: str, busca: str, busca_en: str | None, destino: pathlib.Path, *, razao: str = "9:16", abrir=None) -> dict:
    """Gera UMA imagem em `destino`. Devolve {modelo, usd}. Levanta SemImagem com o porquê. O gasto é registrado assim que a
    chamada volta com imagem."""
    from motor.cerebro import gastos
    if not ligada(cfg):
        raise SemImagem("a imagem por IA está desligada neste servidor")
    texto = instrucao(busca, busca_en)
    while True:
        teto = cabe(arm, projeto)
        if teto:
            raise SemImagem(teto)
        modelo, tamanho, usd = _modelos()[0]
        try:
            dados = _pedir(modelo, tamanho, texto, razao, abrir)
        except urllib.error.HTTPError as e:
            if e.code in (400, 403, 404) and not os.environ.get("EDITOR_APOIO_IA_MODELO", "").strip():
                _FORA.add(modelo)                          # esta chave não tem este modelo: o seguinte da lista
                log.warning("imagem de apoio: %s respondeu %s; sai da fila deste processo", modelo, e.code)
                continue
            raise SemImagem(f"o gerador de imagem respondeu {e.code}") from None
        except Exception as e:  # noqa: BLE001 - rede: só o tipo no aviso
            raise SemImagem(f"o gerador de imagem não respondeu ({type(e).__name__})") from None
        break
    if not dados:
        raise SemImagem("o gerador recusou a cena")
    g = gasto(arm, projeto)
    arm.gravar_json(f"projetos/{projeto}/apoio/ia.json", {"imagens": g["imagens"] + 1, "usd": round(g["usd"] + usd, 4)})
    gastos.registrar(cfg, "apoio_ia", {"modelo": modelo, "cerebro": "gemini", "custo_usd": usd}, projeto=projeto)
    destino = pathlib.Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    if _rosto(cfg, destino) > ROSTO_MAX:
        destino.unlink(missing_ok=True)
        raise SemImagem("a imagem gerada saiu com um rosto em destaque e foi recusada")
    return {"modelo": modelo, "usd": usd}


def _rosto(cfg, arq: pathlib.Path) -> float:
    """Altura do maior rosto da imagem (0 a 1). Sem detector: 0 (a instrução já pede sem rosto)."""
    try:
        import cv2

        from motor.provedores.visao_local import DetectorRostos
        det = DetectorRostos(cfg)
        if det.nome == "nenhum":
            return 0.0
        img = cv2.imread(str(arq))
        esc = 720 / max(img.shape[:2])
        return max([c[3] for c in det.detectar(cv2.resize(img, None, fx=esc, fy=esc))] or [0.0])
    except Exception:  # noqa: BLE001
        return 0.0
