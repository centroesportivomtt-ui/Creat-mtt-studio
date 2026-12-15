"""Sobe o acervo catalogado para a biblioteca do motor (onda 2, 15/12). Roda NO SERVIDOR do motor, não nesta sessão.

Por quê: o áudio do acervo não entra no git (pesa ~400 MB e é dado, não código). A catalogação (`acervo_catalogar.py`) deixa
uma pasta com `indice.json` + `<id>.flac`; este script confere cada arquivo pelo sha256 da ficha e registra na biblioteca da
casa com `motor.biblioteca.registrar` (o mesmo caminho da tela): o áudio vai para o armazenamento em
`biblioteca/trilhas/<id>.wav` e a ficha (clima, energia, bpm, fase, tom, partes, virada, loudness, licença, origem) para
`<EDITOR_DADOS>/biblioteca/trilhas.json`. Rodar de novo é seguro: o id é fixo, a faixa é substituída, não duplicada.

Como rodar no servidor (com as mesmas variáveis do motor, para cair no mesmo armazenamento e na mesma pasta de dados):
    # 1. leve a pasta do acervo até o servidor (ex.: zip no Dropbox do dono) e, de dentro de services/motor:
    python -m motor.ferramentas.acervo_subir --zip-url "https://www.dropbox.com/scl/fi/.../acervo.zip?rlkey=...&dl=0" --conferir
    python -m motor.ferramentas.acervo_subir --zip-url "..." --valer
    # ou, com a pasta já no disco do servidor:
    python -m motor.ferramentas.acervo_subir --pasta /caminho/acervo/musica --valer
Sem `--valer` nada é gravado: mostra o que entraria (prova a seco). `--so id1,id2` sobe só algumas.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import tempfile
import zipfile

from motor import biblioteca as B

CAMPOS_SUBIR = ("energia", "energia_alvo", "energia_medida", "lufs", "pico_dbtp", "ganho_db", "origem", "descricao", "instrumentos",
                "clipe_pct", "silencio_max_s", "brilho", "densidade", "ouvida_em", "acervo", "bpm", "fase", "virada", "secoes", "tom",
                "tom_origem", "bpm_ouvido")


def conferir(pasta: pathlib.Path) -> tuple[list[dict], list[str]]:
    """(fichas prontas para subir, problemas). Recusa ficha sem arquivo, com sha256 diferente ou sem licença válida."""
    ind = json.loads((pasta / "indice.json").read_text(encoding="utf-8"))
    ok, erros = [], []
    for t in ind.get("trilhas") or []:
        arq = pasta / str(t.get("arquivo") or "")
        if not t.get("aceita") or not t.get("arquivo") or not arq.is_file():
            erros.append(f"{t.get('id')}: sem arquivo aceito")
            continue
        if pathlib.Path(t["arquivo"]).name != t["arquivo"]:
            erros.append(f"{t.get('id')}: nome de arquivo inválido")
            continue
        if hashlib.sha256(arq.read_bytes()).hexdigest() != t.get("sha256"):
            erros.append(f"{t['id']}: o arquivo não é o que a ficha ouviu (sha256 diferente)")
            continue
        prob = B.problema_licenca(t.get("licenca"))
        if prob:
            erros.append(f"{t['id']}: {prob}")
            continue
        if not B.ID_OK.match(str(t.get("id"))):
            erros.append(f"{t.get('id')}: id inválido")
            continue
        ok.append(t)
    return ok, erros


def subir(cfg, arm, pasta: pathlib.Path, fichas: list[dict]) -> list[dict]:
    feitos = []
    for t in fichas:
        lic = {k: t["licenca"].get(k) for k in ("tipo", "fonte", "autor", "termos_url", "atribuicao", "uso_comercial")}
        item = B.registrar(cfg, arm, pasta / t["arquivo"], tipo="trilha", titulo=t.get("titulo") or t["id"], licenca=lic,
                           clima=t.get("clima"), ident=t["id"], geracao=t.get("geracao") or None,
                           ficha={k: t.get(k) for k in CAMPOS_SUBIR if t.get(k) is not None})
        feitos.append(item)
        print(f"subiu {item['id']}: {item.get('clima')} E{item.get('energia')} {item.get('bpm')} bpm, {item['dur']} s")
    return feitos


def _baixar_zip(url: str, destino: pathlib.Path) -> pathlib.Path:
    if not url.startswith(("https://", "http://")):         # zip já no disco do servidor
        arq = pathlib.Path(url)
    else:
        from motor import importar
        link, tipo = importar.link_direto(url)
        if tipo != "arquivo":
            raise SystemExit("mande o link do ZIP do acervo (um arquivo), não de uma pasta")
        arq, _nome, _n = importar.baixar(link, destino / "acervo.zip", max_bytes=2 << 30, timeout=300)
    with zipfile.ZipFile(arq) as z:
        for n in z.namelist():                           # nada de caminho para fora da pasta
            if n.startswith("/") or ".." in pathlib.PurePosixPath(n).parts:
                raise SystemExit(f"zip com caminho suspeito: {n}")
        z.extractall(destino / "acervo")
    raiz = destino / "acervo"
    achado = next(iter(raiz.rglob("indice.json")), None)
    if achado is None:
        raise SystemExit("o zip não tem indice.json")
    return achado.parent


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sobe o acervo catalogado para a biblioteca do motor (rodar no servidor).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pasta")
    g.add_argument("--zip-url", help="link do zip (Dropbox/Drive) ou caminho do zip no disco")
    ap.add_argument("--valer", action="store_true", help="grava de verdade (sem isto: só confere)")
    ap.add_argument("--conferir", action="store_true", help="só confere (padrão)")
    ap.add_argument("--so", default="")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as d:
        pasta = pathlib.Path(a.pasta) if a.pasta else _baixar_zip(a.zip_url, pathlib.Path(d))
        fichas, erros = conferir(pasta)
        so = {s.strip() for s in a.so.split(",") if s.strip()}
        if so:
            fichas = [t for t in fichas if t["id"] in so]
        for e in erros:
            print("fora:", e)
        print(json.dumps({"prontas": len(fichas), "fora": len(erros),
                          "por_clima": {c: sum(1 for t in fichas if t.get("clima") == c) for c in B.CLIMAS_CANONICOS}}, ensure_ascii=False))
        if not a.valer or a.conferir:
            print("prova a seco: nada gravado (use --valer para subir)")
            return
        from motor import config
        from motor.provedores import armazenamento_de
        cfg = config.carregar()
        feitos = subir(cfg, armazenamento_de(cfg), pasta, fichas)
        ok, fora = B.trilhas_validas(cfg, armazenamento_de(cfg))
        print(json.dumps({"subiram": len(feitos), "trilhas_que_podem_tocar": len(ok), "fora_do_catalogo": fora[:10]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
