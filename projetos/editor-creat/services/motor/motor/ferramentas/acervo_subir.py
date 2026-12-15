"""Sobe um pacote do acervo para a biblioteca do motor, rodando NO SERVIDOR do motor (onda 2, 15/12; tipos novos na onda 3).

Por quê: o acervo não entra no git (pesa centenas de MB e é dado, não código). Um pacote é uma pasta (ou zip) com
`indice.json` e os arquivos. Desde 15/12 (onda 3) o pacote leva, além de trilhas, filtros de cor (.cube), texturas (grão,
poeira, vazamento de luz), estilos de legenda (JSON de parâmetros do kit) e b-roll (vídeo com ficha). A conferência e o
registro são os mesmos da rota `POST /v1/biblioteca/acervo/envio/...` (motor/biblioteca.py, `conferir_pacote` e
`registrar_pacote`): sha256 da ficha, licença por tipo (tipos novos: só Pexels, Pixabay, CC0 ou própria), ficha mínima, e
rodar de novo não duplica (id fixo; mesmo sha256 é pulado).

Do jeito normal o pacote chega pelo site, de qualquer lugar: `python -m motor.ferramentas.acervo_enviar <zip>` (envio em
partes pelo R2, com o cookie da sessão do site). Este script fica para quem está DENTRO do servidor:
    python -m motor.ferramentas.acervo_subir --pasta /caminho/acervo --conferir
    python -m motor.ferramentas.acervo_subir --zip-url /caminho/acervo.zip --valer
    python -m motor.ferramentas.acervo_subir --zip-url "https://link-publico/acervo.zip" --valer
Sem `--valer` nada é gravado: mostra o que entraria (prova a seco). `--so id1,id2` sobe só alguns.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import tempfile

from motor import biblioteca as B

CAMPOS_SUBIR = B.CAMPOS_SUBIR_TRILHA        # compatibilidade com a onda 2 (a lista mora na biblioteca desde 15/12)


def conferir(pasta: pathlib.Path) -> tuple[list[dict], list[str]]:
    """(itens prontos para subir, problemas), de todos os tipos do pacote. Não grava nada."""
    return B.conferir_pacote(pathlib.Path(pasta))


def subir(cfg, arm, pasta: pathlib.Path, *, so: set[str] | None = None) -> dict:
    """Registra o pacote (igual ao que a rota faz). Devolve {novos, atualizados, iguais, fora, por_tipo}."""
    return B.registrar_pacote(cfg, arm, pathlib.Path(pasta), so=so, avisar=lambda rot: print(f"subiu {rot}"))


def _baixar_zip(url: str, destino: pathlib.Path) -> pathlib.Path:
    if not url.startswith(("https://", "http://")):         # zip já no disco do servidor
        arq = pathlib.Path(url)
    else:
        from motor import importar
        link, tipo = importar.link_direto(url)
        if tipo != "arquivo":
            raise SystemExit("mande o link do ZIP do acervo (um arquivo), não de uma pasta")
        arq, _nome, _n = importar.baixar(link, destino / "acervo.zip", max_bytes=B.MAX_DESCOMPACTADO, timeout=300)
    try:
        return B.extrair_pacote(arq, destino / "acervo")
    except ValueError as e:
        raise SystemExit(str(e)) from None


def _resumo_conferencia(itens: list[dict], erros: list[str]) -> dict:
    return {"prontos": len(itens), "fora": len(erros),
            "por_tipo": {t: sum(1 for i in itens if i["tipo"] == t) for t in B.TIPOS_PACOTE},
            "trilhas_por_clima": {c: sum(1 for i in itens if i["tipo"] == "trilha" and i["ficha"].get("clima") == c)
                                  for c in B.CLIMAS_CANONICOS}}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sobe um pacote do acervo para a biblioteca do motor (rodar no servidor).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pasta")
    g.add_argument("--zip-url", help="caminho do zip no disco do servidor, ou link público direto do zip")
    ap.add_argument("--valer", action="store_true", help="grava de verdade (sem isto: só confere)")
    ap.add_argument("--conferir", action="store_true", help="só confere (padrão)")
    ap.add_argument("--so", default="")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as d:
        pasta = pathlib.Path(a.pasta) if a.pasta else _baixar_zip(a.zip_url, pathlib.Path(d))
        try:
            itens, erros = conferir(pasta)
        except ValueError as e:
            raise SystemExit(str(e)) from None
        so = {s.strip() for s in a.so.split(",") if s.strip()}
        if so:
            itens = [i for i in itens if i["id"] in so]
        for e in erros:
            print("fora:", e)
        print(json.dumps(_resumo_conferencia(itens, erros), ensure_ascii=False))
        if not a.valer or a.conferir:
            print("prova a seco: nada gravado (use --valer para subir)")
            return
        from motor import config
        from motor.provedores import armazenamento_de
        cfg = config.carregar()
        res = subir(cfg, armazenamento_de(cfg), pasta, so=so or None)
        ok, fora = B.trilhas_validas(cfg, armazenamento_de(cfg))
        print(json.dumps({**{k: len(v) for k, v in res.items() if isinstance(v, list)}, "por_tipo": res["por_tipo"],
                          "fora_do_pacote": res["fora"][:20], "trilhas_que_podem_tocar": len(ok), "fora_do_catalogo": fora[:10]},
                         ensure_ascii=False))


if __name__ == "__main__":
    main()
