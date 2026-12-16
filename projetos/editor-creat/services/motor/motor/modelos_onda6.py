"""Modelos da onda 6 que BAIXAM NO BOOT para o volume de dados, com conferência (16/12/2026, fechamento da onda 6).

Regra do fechamento: modelo grande não entra na imagem; baixa uma vez para `<dados>/modelos/`, conferido (tamanho e sha256, ou a
conferência própria do modelo), e só então fica no nome certo (temporário + troca atômica: nunca fica arquivo pela metade).
Tudo aqui roda em segundo plano no boot (`python -m motor.modelos`, deploy/iniciar.sh) e nunca derruba nada: o que não baixa
vira aviso no log e o editor segue com a ferramenta de antes (o roteador e cada frente já caem sozinhos).

O que baixa e quando:
- Parakeet TDT 0.6B v3 int8 (onnx-asr, ~670 MB): só quando a segunda opinião da transcrição está ligada
  (EDITOR_TRANSCRICAO com "parakeet") ou EDITOR_PARAKEET_BAIXAR=1. Pesos CC-BY-4.0 (crédito nos termos).
- checkpoint do beat_this (final0, 81 MB): só quando o comando `beat_this` está na imagem.
- BiRefNet lite (224 MB): só com EDITOR_BIREFNET_BAIXAR=1 (o modo qualidade ainda não tem quem chame; não ocupa o volume à toa).
- SigLIP 2 em ONNX (~920 MB): não existe pronto para baixar; é CONVERTIDO uma vez pelo Python do venv com torch da imagem
  (/opt/torch-cpu, processo separado: o torch nunca entra no processo do motor), num diretório temporário do disco efêmero,
  conferido contra o torch (cosseno) e só então copiado para o volume. Só roda com memória livre (>= 6 GB) e espaço no volume
  (>= 2,5 GB), e EDITOR_SIGLIP2 diferente de 0.

uso: python -m motor.modelos_onda6 [parakeet|beat_this|birefnet|siglip2]
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

log = logging.getLogger("motor.modelos_onda6")

# ------------------------------------------------------------------ Parakeet (onnx-asr), revisão fixada do Hugging Face
PARAKEET_REPO = "istupakov/parakeet-tdt-0.6b-v3-onnx"
PARAKEET_REV = "36f28a2de19134f6ff12d6fe9da639041b92ae7f"          # lida da API do Hugging Face em 16/12 (licença cc-by-4.0)
PARAKEET_PASTA = "parakeet-tdt-0.6b-v3-onnx"                        # a mesma de provedores/segunda_opiniao.dir_modelo
# arquivo -> (tamanho, sha256 do LFS ou None, sha1 de blob do git ou None)
PARAKEET_ARQS = {
    "encoder-model.int8.onnx": (652_183_999, "6139d2fa7e1b086097b277c7149725edbab89cc7c7ae64b23c741be4055aff09", None),
    "decoder_joint-model.int8.onnx": (18_202_004, "eea7483ee3d1a30375daedc8ed83e3960c91b098812127a0d99d1c8977667a70", None),
    "vocab.txt": (93_939, None, "fc43e1c723e262df60b70e1919614417162d1fe2"),
    "config.json": (131, None, "02db56f3d9bfa99bc815c3d0cacfb5b5ed82fe8c"),
}

# ------------------------------------------------------------------ beat_this (CPJKU), checkpoint final0
BEAT_URL = "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt"
BEAT_TAMANHO = 81_058_141
BEAT_SHA256 = "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"     # baixado e medido em 16/12
BEAT_ARQ = "beat_this/final0.ckpt"

# ------------------------------------------------------------------ SigLIP 2 -> ONNX (conversão no venv com torch)
TORCH_PY = "/opt/torch-cpu/bin/python"
SIGLIP_MEM_GB = 6.0
SIGLIP_DISCO_GB = 2.5
SIGLIP_COS_IMAGEM = 0.999
SIGLIP_COS_TEXTO = 0.995
SIGLIP_TEMPO_S = 3600


def _dados(cfg) -> pathlib.Path:
    return pathlib.Path(getattr(cfg, "dados", None) or os.environ.get("EDITOR_DADOS") or "dados")


def _ligado(var: str, padrao: str = "1") -> bool:
    return (os.environ.get(var) or padrao).strip().lower() not in ("0", "nao", "não", "false", "off")


def _sha1_blob(p: pathlib.Path) -> str:
    """sha1 de blob do git (como o Hugging Face publica os arquivos pequenos)."""
    dados = p.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(dados) + dados).hexdigest()


def _sha256(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _confere(p: pathlib.Path, tamanho: int, sha256: str | None, sha1: str | None) -> bool:
    try:
        if p.stat().st_size != tamanho:
            return False
        if sha256:
            return _sha256(p) == sha256
        if sha1:
            return _sha1_blob(p) == sha1
        return True
    except OSError:
        return False


def _baixar(url: str, destino: pathlib.Path, tamanho: int, sha256: str | None, sha1: str | None, *, timeout: float = 60) -> pathlib.Path:
    """Baixa para um temporário, confere e troca. Arquivo grande com sha256 usa o baixador conferido da pessoa (repete na rede)."""
    if sha256:
        from motor.etapas.pessoa import _baixar_conferido
        return _baixar_conferido(url, destino, sha256, tamanho, timeout=timeout, teto=int(tamanho * 1.05) + 1024)
    import urllib.request
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + f".{os.getpid()}.tmp")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "editor-motor/0.1"}), timeout=timeout) as r, \
                open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        if not _confere(tmp, tamanho, None, sha1):
            raise OSError(f"{destino.name}: tamanho ou sha1 não confere")
        os.replace(tmp, destino)
        return destino
    finally:
        tmp.unlink(missing_ok=True)


# ------------------------------------------------------------------ cada modelo
def parakeet(cfg, *, forcar: bool = False) -> dict:
    """Os 4 arquivos do Parakeet int8 na pasta que a segunda opinião lê. Só quando ela está ligada (ou forçado)."""
    quer = forcar or "parakeet" in (os.environ.get("EDITOR_TRANSCRICAO") or "") or _ligado("EDITOR_PARAKEET_BAIXAR", "0")
    pasta = pathlib.Path(os.environ.get("EDITOR_PARAKEET_ONNX_DIR", "") or (_dados(cfg) / "modelos" / PARAKEET_PASTA))
    if all((pasta / n).is_file() and (pasta / n).stat().st_size == t for n, (t, _, _) in PARAKEET_ARQS.items()):
        return {"ok": True, "pasta": str(pasta), "baixou": False}
    if not quer:
        return {"ok": False, "motivo": "segunda opinião desligada (EDITOR_TRANSCRICAO sem parakeet)"}
    if not _ligado("EDITOR_MODELOS_BAIXAR"):
        return {"ok": False, "motivo": "EDITOR_MODELOS_BAIXAR=0"}
    for nome, (tam, s256, s1) in PARAKEET_ARQS.items():
        dest = pasta / nome
        if dest.is_file() and _confere(dest, tam, s256, s1):
            continue
        url = f"https://huggingface.co/{PARAKEET_REPO}/resolve/{PARAKEET_REV}/{nome}"
        _baixar(url, dest, tam, s256, s1, timeout=120)
    return {"ok": True, "pasta": str(pasta), "baixou": True}


def beat_this(cfg) -> dict:
    """O checkpoint do beat_this no volume (motor/ferramentas/batidas.py usa este caminho sem EDITOR_BEAT_THIS_MODELO)."""
    from motor.ferramentas import batidas as BT
    dest = _dados(cfg) / "modelos" / BEAT_ARQ
    if dest.is_file() and dest.stat().st_size == BEAT_TAMANHO:
        return {"ok": True, "arquivo": str(dest), "baixou": False}
    if BT.executavel() is None:
        return {"ok": False, "motivo": "beat_this não está na imagem"}
    if not _ligado("EDITOR_MODELOS_BAIXAR"):
        return {"ok": False, "motivo": "EDITOR_MODELOS_BAIXAR=0"}
    _baixar(BEAT_URL, dest, BEAT_TAMANHO, BEAT_SHA256, None, timeout=120)
    return {"ok": True, "arquivo": str(dest), "baixou": True}


def birefnet(cfg) -> dict:
    """O BiRefNet lite (modo qualidade do recorte), só com EDITOR_BIREFNET_BAIXAR=1."""
    from motor.etapas import pessoa
    if not _ligado("EDITOR_BIREFNET_BAIXAR", "0"):
        p = pessoa._caminho_birefnet(cfg)
        return {"ok": bool(p and p.is_file()), "motivo": "EDITOR_BIREFNET_BAIXAR desligado"}
    p = pessoa.modelo_qualidade(cfg, baixar=True)
    return {"ok": p is not None, "arquivo": str(p) if p else None}


def _livre_disco_gb(p: pathlib.Path) -> float:
    try:
        p.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(str(p)).free / 1024 ** 3
    except OSError:
        return 0.0


def siglip2(cfg, *, py: str | None = None, forcar: bool = False) -> dict:
    """Converte o SigLIP 2 para ONNX no venv com torch (processo separado), confere contra o torch e copia para o volume."""
    from motor.etapas import broll_busca as BR
    from motor.etapas.pessoa import memoria_livre_gb
    destino = BR.pasta_modelo(cfg)
    if BR.onnx_presente(cfg) and (destino / "conferido.json").is_file():
        return {"ok": True, "pasta": str(destino), "converteu": False}
    if not forcar and not _ligado("EDITOR_SIGLIP2"):
        return {"ok": False, "motivo": "EDITOR_SIGLIP2=0"}
    py = py or os.environ.get("EDITOR_TORCH_PY", "") or TORCH_PY
    if not (os.path.isfile(py) and os.access(py, os.X_OK)):
        return {"ok": False, "motivo": f"sem o Python com torch ({py}): b-roll por frase fica desligado"}
    livre = memoria_livre_gb()
    if not forcar and livre is not None and livre < SIGLIP_MEM_GB:
        return {"ok": False, "motivo": f"memória livre {livre:.1f} GB (pede {SIGLIP_MEM_GB:.0f}); tenta no próximo boot"}
    if not forcar and _livre_disco_gb(destino.parent) < SIGLIP_DISCO_GB:
        return {"ok": False, "motivo": f"volume com menos de {SIGLIP_DISCO_GB} GB livres"}
    efemero = pathlib.Path(os.environ.get("EDITOR_CACHE_PLANOS_DIR", "") or tempfile.gettempdir()).parent
    with tempfile.TemporaryDirectory(prefix="siglip2-", dir=str(efemero) if efemero.is_dir() else None) as d:
        saida = pathlib.Path(d) / "onnx"
        env = {**os.environ, "HF_HOME": str(pathlib.Path(d) / "hf"), "HF_HUB_DISABLE_TELEMETRY": "1",
               "OMP_NUM_THREADS": os.environ.get("EDITOR_THREADS", "2"), "PYTHONNOUSERSITE": "1"}
        cmd = ["nice", "-n", "15", py, "-I", str(pathlib.Path(BR.__file__)), "exportar", str(saida)]
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=SIGLIP_TEMPO_S, env=env)
        if r.returncode != 0:
            return {"ok": False, "motivo": f"conversão falhou ({r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}"}
        meta = json.loads((saida / "meta.json").read_text())
        ci, ct = float(meta.get("confere_cos_imagem") or 0), float(meta.get("confere_cos_texto") or 0)
        if ci < SIGLIP_COS_IMAGEM or ct < SIGLIP_COS_TEXTO:
            return {"ok": False, "motivo": f"ONNX não confere com o torch (imagem {ci}, texto {ct})"}
        manifesto = {n: {"tamanho": (saida / n).stat().st_size, "sha256": _sha256(saida / n)} for n in BR.ARQS_ONNX}
        tmp = destino.with_name(destino.name + f".{os.getpid()}.tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for n in BR.ARQS_ONNX:
            shutil.copy2(saida / n, tmp / n)
        for n, m in manifesto.items():                      # a cópia para o volume também é conferida
            if _sha256(tmp / n) != m["sha256"]:
                shutil.rmtree(tmp, ignore_errors=True)
                return {"ok": False, "motivo": f"cópia de {n} para o volume não confere"}
        (tmp / "conferido.json").write_text(json.dumps({"arquivos": manifesto, "cos_imagem": ci, "cos_texto": ct,
                                                       "segundos": round(time.time() - t0, 1)}, indent=1))
        velho = destino.with_name(destino.name + ".velho")
        shutil.rmtree(velho, ignore_errors=True)
        if destino.exists():
            os.replace(destino, velho)
        os.replace(tmp, destino)
        shutil.rmtree(velho, ignore_errors=True)
    return {"ok": True, "pasta": str(destino), "converteu": True, "cos_imagem": ci, "cos_texto": ct}


def baixar(cfg=None) -> dict:
    """Todos os da onda 6, um de cada vez (os pequenos antes). Cada falha vira aviso e os outros seguem."""
    if cfg is None:
        from motor import config
        cfg = config.carregar()
    out = {}
    for nome, fn in (("beat_this", beat_this), ("parakeet", parakeet), ("birefnet", birefnet), ("siglip2", siglip2)):
        try:
            r = fn(cfg)
        except Exception as e:  # noqa: BLE001 - boot nunca cai por um modelo
            r = {"ok": False, "motivo": f"{type(e).__name__}: {str(e)[:200]}"}
        if not r.get("ok") and r.get("motivo"):
            log.warning("modelo %s da onda 6 não está pronto: %s", nome, r["motivo"])
        out[nome] = r
    try:
        p = _dados(cfg) / "modelos" / "onda6.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **out}, ensure_ascii=False, indent=1))
    except OSError:
        pass
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from motor import config as _config
    _cfg = _config.carregar()
    alvo = sys.argv[1] if len(sys.argv) > 1 else None
    fns = {"parakeet": lambda c: parakeet(c, forcar=True), "beat_this": beat_this, "birefnet": birefnet,
           "siglip2": lambda c: siglip2(c, forcar=True)}
    print(json.dumps(fns[alvo](_cfg) if alvo else baixar(_cfg), ensure_ascii=False, indent=1))
