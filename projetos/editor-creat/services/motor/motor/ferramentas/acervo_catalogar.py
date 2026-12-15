"""Catalogação do acervo (onda 2, 15/12): ouve cada trilha bruta, normaliza, mede e escreve a ficha no índice.

Por quê: trilha sem ficha é trilha que o editor não sabe escolher (a de 15/12 tinha uma só, sem clima nem energia, e ela tocou
em 100% dos filmes). Aqui cada faixa só entra depois de OUVIDA pela análise (`motor.biblioteca.ouvir`):
- normalizada a -14 LUFS com pico real até -1 dBTP (o mesmo alvo do master da montagem);
- recusada se tiver clipe, silêncio no meio (> 1,5 s), loudness fora do alvo, menos de 25 s ou nenhuma mudança de energia;
- andamento conferido: o declarado (compositor ou pedido ao Lyria) contra o medido; fase medida no áudio com o andamento certo;
- partes, virada e tom medidos; energia 1..5 = média entre a pedida e a medida (andamento, ataques e brilho).

Entrada: pastas com o áudio bruto e um .json ao lado de cada faixa (`acervo_compor.py` e `acervo_fal.py` escrevem os dois).
Saída: <saida>/<id>.flac (normalizado, 48 kHz, 16 bits) e <saida>/indice.json com as fichas e as recusadas.

    python -m motor.ferramentas.acervo_catalogar --bruto /tmp/claude-0/acervo/musica/bruto --saida /tmp/claude-0/acervo/musica
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import tempfile
import time

import numpy as np

from motor import biblioteca as B
from motor import musica

SR = 48000
NOTAS = musica.NOTAS
LIC_PROPRIA = {"tipo": "propria", "fonte": "composta por código pela creat.MTT (motor/ferramentas/acervo_compor.py)",
               "autor": "creat.MTT (síntese procedural, sem amostras de terceiros)", "termos_url": None,
               "atribuicao": "Obra própria da casa: uso livre em peça da creat.MTT e de cliente, inclusive anúncio pago.",
               "uso_comercial": True}


def _ler(arq: pathlib.Path) -> np.ndarray:
    """Qualquer áudio -> float32 (n, 2) a 48 kHz (mp3 passa pelo ffmpeg)."""
    import soundfile as sf
    if arq.suffix.lower() in (".wav", ".flac"):
        x, sr = sf.read(str(arq), dtype="float32", always_2d=True)
        if sr == SR:
            return x if x.shape[1] == 2 else np.repeat(x[:, :1], 2, axis=1)
    with tempfile.TemporaryDirectory() as d:
        w = pathlib.Path(d) / "a.wav"
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(arq), "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_f32le",
                            str(w)], capture_output=True, text=True, check=False)
        if r.returncode != 0:
            raise ValueError(f"não consegui ler {arq.name}: {r.stderr[:200]}")
        x, _ = sf.read(str(w), dtype="float32", always_2d=True)
        return x


def _tom_declarado(t: str | None) -> str | None:
    """'57:menor' (midi:modo do compositor) -> 'lá menor'. Dórico e mixolídio viram o modo relativo mais perto."""
    if not t or ":" not in str(t):
        return None
    m, modo = str(t).split(":", 1)
    k = int(m) % 12
    if modo == "dorico":
        modo = "menor"
    elif modo == "mixo":
        modo = "maior"
    return f"{NOTAS[k]} {modo}"


def catalogar_um(audio: pathlib.Path, meta: dict, saida: pathlib.Path) -> dict:
    """Ficha completa de uma faixa (com `aceita` e `problemas`). Grava o FLAC normalizado só se aceita."""
    import soundfile as sf
    x = _ler(audio)
    corte = B.inicio_som(x, SR)
    y, ganho = B.normalizar(x, SR)
    f = B.ouvir(y, SR)
    problemas = B.problemas_audio(f)
    codigo = str(meta.get("origem", "")).startswith("composta")
    declarado = meta.get("bpm_alvo")
    bpm, bateu = B.bpm_confere(f.get("bpm"), declarado)
    if declarado and not bateu and not codigo and f.get("bpm"):
        bpm = f["bpm"]                                   # IA que não obedeceu o andamento: vale o que se ouve
    if codigo and declarado:
        fase = round((-(corte / SR)) % (60.0 / bpm), 3)  # a grade do compositor começa no 0 do arquivo bruto
    else:
        fase = B.fase_com_bpm(y, SR, bpm) if bpm else 0.0
    virada = musica.na_batida(f["virada"], bpm, fase) if f.get("virada") is not None else None
    tom, tom_origem = f.get("tom"), "medido"
    if not tom and meta.get("tonalidade_alvo"):
        tom, tom_origem = _tom_declarado(meta.get("tonalidade_alvo")), "declarado"
    e_alvo, e_med = meta.get("energia_alvo"), B.energia_de(bpm, f["densidade"], f["brilho"])
    energia = round((e_alvo + e_med) / 2 + 1e-9) if e_alvo and e_med else (e_alvo or e_med)
    ident = str(meta.get("id") or audio.stem)
    lic = meta.get("licenca") if isinstance(meta.get("licenca"), dict) else (LIC_PROPRIA if codigo else None)
    if B.problema_licenca(lic):
        problemas.append(f"licença: {B.problema_licenca(lic)}")
    ficha = {
        "id": ident, "titulo": meta.get("titulo") or ident, "clima": B.clima_canonico(meta.get("clima")) or meta.get("clima"),
        "energia": energia, "energia_alvo": e_alvo, "energia_medida": e_med,
        "bpm": round(float(bpm), 2) if bpm else None, "bpm_ouvido": f.get("bpm"), "bpm_declarado": declarado, "bpm_bateu": bateu,
        "fase": fase, "tom": tom, "tom_origem": tom_origem, "virada": virada, "secoes": f.get("secoes"),
        "dur": f["dur"], "lufs": f["lufs"], "pico_dbtp": f["pico_dbtp"], "ganho_db": ganho, "clipe_pct": f["clipe_pct"],
        "silencio_max_s": f["silencio_max_s"], "densidade": f["densidade"], "brilho": f["brilho"],
        "descricao": meta.get("descricao"), "instrumentos": meta.get("instrumentos"), "origem": meta.get("origem"),
        "licenca": lic, "ouvida_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "acervo": "2026-12-15",
        "problemas": problemas, "aceita": not problemas,
    }
    if not codigo:
        ficha["geracao"] = {k: meta.get(k) for k in ("modelo", "prompt", "custo_usd", "request_id", "gerada_em", "legenda_modelo")
                            if meta.get(k) is not None}
    if ficha["aceita"]:
        destino = saida / f"{ident}.flac"
        sf.write(str(destino), y, SR, subtype="PCM_16")
        ficha["arquivo"] = destino.name
        ficha["sha256"] = hashlib.sha256(destino.read_bytes()).hexdigest()
    return ficha


def catalogar(bruto: pathlib.Path, saida: pathlib.Path) -> dict:
    saida.mkdir(parents=True, exist_ok=True)
    aceitas, recusadas = [], []
    for meta_arq in sorted(bruto.rglob("*.json")):
        meta = json.loads(meta_arq.read_text(encoding="utf-8"))
        audio = next((meta_arq.with_suffix(ext) for ext in (".wav", ".flac", ".mp3") if meta_arq.with_suffix(ext).exists()), None)
        if audio is None:
            continue
        try:
            f = catalogar_um(audio, meta, saida)
        except Exception as e:  # noqa: BLE001 - uma faixa ilegível vai para recusadas, as outras seguem
            f = {"id": meta.get("id") or audio.stem, "aceita": False, "problemas": [f"erro: {str(e)[:160]}"]}
        (aceitas if f.get("aceita") else recusadas).append(f)
        print(f"{'ok ' if f.get('aceita') else 'NÃO'} {f['id']}: {f.get('clima')} E{f.get('energia')} {f.get('bpm')} bpm "
              f"{f.get('tom')} virada {f.get('virada')} {f.get('lufs')} LUFS {'; '.join(f.get('problemas') or [])}")
    ids = [a["id"] for a in aceitas]
    if len(ids) != len(set(ids)):
        raise SystemExit("id repetido no acervo")
    indice = {"versao": 1, "gerado_em": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "alvo_lufs": B.ALVO_LUFS,
              "teto_dbtp": B.TETO_DBTP, "trilhas": aceitas, "recusadas": recusadas,
              "por_clima": {c: sum(1 for a in aceitas if a.get("clima") == c) for c in B.CLIMAS_CANONICOS}}
    (saida / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")
    return indice


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ouve, normaliza e cataloga as trilhas brutas do acervo.")
    ap.add_argument("--bruto", required=True)
    ap.add_argument("--saida", required=True)
    a = ap.parse_args(argv)
    ind = catalogar(pathlib.Path(a.bruto), pathlib.Path(a.saida))
    print(json.dumps({"aceitas": len(ind["trilhas"]), "recusadas": len(ind["recusadas"]), "por_clima": ind["por_clima"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
