"""Conserto local da tela de uma cor só (22/12): a transição gráfica que cobriu o filme sai, de graça e sem diretor.

A conferência `tela_cor_unica` diz o trecho e a camada de transição que o cobre (`valor.trechos[].camada`). A trava da montagem
(montagem/cobertura.py) já encurta a transição antes do render; se mesmo assim o filme pronto ficou com a tela de uma cor só,
a camada não merece ficar:
- camada `transicao` com bloco HyperFrames (`props.hf`) e a transição do kit de reserva (`props.tipo`): volta a do kit, no
  tempo dela (`kit_de`/`kit_ate`), sem o bloco;
- sem reserva (ou bloco `hf_tr_*` direto): a camada sai; a transição do vídeo (`fx`) que já está no corte continua.
Trecho sem camada de transição por cima não tem conserto aqui (não se sabe o que pintou a tela): vai para quem dirige.
"""
from __future__ import annotations


def e_transicao(m: dict) -> bool:
    mod = str(m.get("modelo") or "")
    return mod == "transicao" or mod.startswith("hf_tr_")


def consertar_tela_cor_unica(edl: dict, valor) -> tuple[list[str], list[str]]:
    """(o que foi feito, o que ficou sem conserto). Mexe no EDL no lugar. Nunca levanta por valor torto."""
    notas, falta = [], []
    trechos = (valor or {}).get("trechos") if isinstance(valor, dict) else None
    motion = edl.get("motion") if isinstance(edl.get("motion"), list) else []
    for x in trechos or []:
        if not isinstance(x, dict) or not isinstance(x.get("t"), list) or len(x["t"]) < 2:
            continue
        try:
            a, b = float(x["t"][0]), float(x["t"][1])
        except (TypeError, ValueError):                    # 22/12 (conferência final): relatório com tempo torto não derruba o conserto
            continue
        onde = f"{a:.2f}-{b:.2f} s".replace(".", ",")
        cam = next((m for m in motion if e_transicao(m) and x.get("camada") and str(m.get("id")) == str(x["camada"])), None)
        if cam is None:                                    # o relatório não disse a camada (ou ela mudou de nome): a que cobre o trecho
            def cobre(m) -> float:                         # camada sem `de`/`ate` legível não cobre nada
                try:
                    return min(b, float(m["ate"])) - max(a, float(m["de"]))
                except (KeyError, TypeError, ValueError):
                    return 0.0
            cam = max((m for m in motion if e_transicao(m) and cobre(m) > 0), key=cobre, default=None)
        if cam is None:
            falta.append(f"tela de uma cor só em {onde} sem transição gráfica por cima")
            continue
        p = cam.get("props") or {}
        nome = str(p.get("hf") or p.get("tipo") or cam.get("modelo"))
        if cam.get("modelo") == "transicao" and p.get("hf") and p.get("tipo"):
            try:
                kd, ka = float(p["kit_de"]), float(p["kit_ate"])
                if ka > kd >= 0.0:
                    cam["de"], cam["ate"] = kd, ka
            except (KeyError, TypeError, ValueError):
                pass
            cam["props"] = {k: v for k, v in p.items() if k not in ("hf", "texto", "variaveis", "fx", "kit_de", "kit_ate")}
            notas.append(f"transição «{nome}» cobria a tela com uma cor só em {onde}: saiu e ficou a de sempre ({p['tipo']})")
        else:
            motion.remove(cam)
            notas.append(f"transição «{nome}» cobria a tela com uma cor só em {onde}: saiu do filme"
                         + (f" (o corte fica com «{p['fx']}»)" if p.get("fx") else ""))
    return notas, falta
