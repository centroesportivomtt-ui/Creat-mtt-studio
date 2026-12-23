"""As bibliotecas instaladas são as da bateria de testes (`versoes.txt`) e têm o que o código usa? Roda na construção da imagem
(deploy/Dockerfile.*): se não, a publicação para ali e a versão que está no ar continua. `python -m motor.prova_libs`."""
from __future__ import annotations

import ast
import importlib
import importlib.metadata as md
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent
VERSOES = RAIZ.parent / "versoes.txt"
OLHADAS = ("cv2", "soundfile", "pyloudnorm", "onnxruntime")          # módulos cujo uso é conferido nome a nome


def travadas(arquivo: pathlib.Path = VERSOES) -> dict[str, str]:
    linhas = [x.split("#")[0].strip() for x in arquivo.read_text(encoding="utf-8").splitlines()]
    return dict(x.split("==") for x in linhas if x)


def versoes_diferentes(quais: dict[str, str]) -> list[str]:
    out = []
    for nome, pede in quais.items():
        try:
            tem = md.version(nome)
        except md.PackageNotFoundError:
            continue                                            # extra que este ambiente não instala
        if tem != pede:
            out.append(f"{nome}: instalado {tem}, os testes rodam com {pede}")
    return out


def _cadeia(no: ast.AST) -> list[str] | None:
    partes: list[str] = []
    while isinstance(no, ast.Attribute):
        partes.append(no.attr)
        no = no.value
    return [no.id, *reversed(partes)] if isinstance(no, ast.Name) else None


def usos(raiz: pathlib.Path = RAIZ) -> dict[str, set[str]]:
    """{"cv2.data.haarcascades": {arquivos}} de tudo o que o motor usa dos módulos de OLHADAS."""
    out: dict[str, set[str]] = {}
    for arq in sorted(raiz.rglob("*.py")):
        arvore = ast.parse(arq.read_text(encoding="utf-8"))
        nomes = {a.asname or a.name: a.name for n in ast.walk(arvore) if isinstance(n, ast.Import) for a in n.names if a.name in OLHADAS}
        for n in ast.walk(arvore) if nomes else ():
            c = _cadeia(n) if isinstance(n, ast.Attribute) else None
            if c and c[0] in nomes:
                out.setdefault(".".join([nomes[c[0]], *c[1:]]), set()).add(str(arq.relative_to(raiz)))
    return out


def faltas(quais: dict[str, set[str]], importar=importlib.import_module) -> list[str]:
    out = []
    for nome, onde in sorted(quais.items()):
        modulo, *resto = nome.split(".")
        try:
            obj = importar(modulo)
            for parte in resto:
                obj = getattr(obj, parte)
        except (ImportError, AttributeError):
            out.append(f"{nome} não existe aqui (usado em {', '.join(sorted(onde))})")
    return out


def main() -> int:
    ruins = versoes_diferentes(travadas()) + faltas(usos())
    print("\n".join(ruins) if ruins else "bibliotecas iguais às dos testes")
    return 1 if ruins else 0


if __name__ == "__main__":
    sys.exit(main())
