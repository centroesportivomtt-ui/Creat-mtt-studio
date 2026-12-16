"""Baixa (uma vez) os modelos locais do motor no boot do servidor, em segundo plano: o primeiro filme não espera o download
e a saúde (/api/saude -> modelos) mostra cedo se a hospedagem alcança os endereços. Cada modelo confere o próprio sha256.
uso: python -m motor.modelos"""
from __future__ import annotations


def navegador(cfg) -> dict:
    """O Chromium do kit (render dos filmes e envio do backup) acha o Playwright? Grava em <dados>/modelos/navegador.json
    para a saúde mostrar (o envio do backup caiu em 20/11 porque não achava; antes ninguém via)."""
    import json
    import pathlib
    import subprocess
    from motor import config
    try:
        r = subprocess.run(["node", "-e", "const p=require('./ferramentas/comum.cjs').playwright(); console.log(p.chromium ? 'ok' : 'sem chromium')"],
                           cwd=str(config.KIT), capture_output=True, text=True, timeout=60)
        ok = r.returncode == 0 and "ok" in r.stdout
        erro = None if ok else ((r.stderr or r.stdout).strip().splitlines() or ["?"])[0][:160]
    except Exception as e:  # noqa: BLE001
        ok, erro = False, f"{type(e).__name__}"
    out = {"ok": ok, "erro": erro}
    p = pathlib.Path(cfg.dados) / "modelos" / "navegador.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


def baixar() -> dict:
    from motor import config
    from motor.etapas import falante, pessoa
    cfg = config.carregar()
    from motor import qualidade_voz
    from motor.etapas.montagem import dfn3
    from motor.etapas import alinhar
    from motor.provedores import visao_local
    out = {"pessoa": pessoa._modelo(cfg) is not None, "voz": falante._modelo(cfg) is not None,
           "rostos": visao_local._modelo_yunet(cfg) is not None,   # reframe (bloco 6) só lê do disco: chega aqui no boot
           "limpeza_voz": dfn3._pasta(cfg) is not None, "medidor_voz": qualidade_voz._modelo(cfg) is not None,
           "navegador": navegador(cfg)["ok"],
           "alinhador": alinhar.pasta(cfg) is not None}      # bloco 1: 241 MB, por último (os pequenos chegam antes)
    # 16/12 (fechamento da onda 6): beat_this, Parakeet (se ligado), BiRefNet (se pedido) e a conversão do SigLIP 2 para ONNX,
    # depois de todos os de antes (os do filme de hoje chegam primeiro). Cada um confere e cai sozinho (motor/modelos_onda6.py)
    try:
        from motor import modelos_onda6
        out["onda6"] = {k: bool(v.get("ok")) for k, v in modelos_onda6.baixar(cfg).items()}
    except Exception as e:  # noqa: BLE001 - o boot nunca cai por um modelo novo
        out["onda6"] = {"erro": type(e).__name__}
    return out


if __name__ == "__main__":
    print(baixar())
