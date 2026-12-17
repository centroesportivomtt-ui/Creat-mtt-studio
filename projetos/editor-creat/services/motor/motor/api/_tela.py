"""O que toda rota de leitura da tela nova precisa (16/12, onda 8): nada de caminho do servidor em texto, e nada de número de
versão que o dono nunca viu.

- `sem_caminho(txt)`: caminho absoluto do servidor (/opt/..., /dados/...) vira só o nome do arquivo. As frases do roteador dizem
  "falta /opt/hyperframes/node_modules/.bin/hyperframes": a tela precisa saber O QUE falta, não onde o servidor guarda.
- `Visiveis(con)`: por projeto, o nome e quais versões a tela pode mostrar. A regra é a mesma da lista de versões
  (`motor.api.versoes.interna`): tentativa interna (projetos.dados["internas"]) ou 'tentativa_reprovada' não é versão para o
  dono (onda 7: "versão com defeito não deve sair de forma nenhuma"). `versao()` devolve o número só da versão que existe e
  aparece; `texto()` tira "V8"/"versão v8" de tentativa interna de uma frase (a mesma troca dos eventos: banco._sem_numero).
"""
from __future__ import annotations

import json
import re

from motor import banco

ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# dois ou mais pedaços depois da barra: "/opt/hyperframes/x" sim; "3/4", "e/ou" e "/v1" não
_RE_ABS = re.compile(r"(?<![\w.:/])(?:/[\w.@~+-]+){2,}/?")
_RE_CHAVE = re.compile(r"\b(?:entrada|derivados|saidas|projetos|biblioteca|marcas|acervo_gerado|fila_geracao|cache)/[\w.@~+/-]+")


def sem_caminho(txt):
    """Texto sem caminho do servidor nem chave do armazenamento (fica o nome do arquivo). Não-texto volta como veio."""
    if not isinstance(txt, str) or "/" not in txt:
        return txt

    def nome(m):
        return m.group(0).rstrip("/").rsplit("/", 1)[-1]
    return _RE_CHAVE.sub(nome, _RE_ABS.sub(nome, txt))


class Visiveis:
    """Lido uma vez por projeto, dentro de UM pedido (a conexão é de quem chama)."""

    def __init__(self, con):
        self.con = con
        self._memo: dict[str, tuple[str | None, set[str], dict[str, str]]] = {}
        self._numeros: dict[str, dict[str, int]] = {}     # 17/12 (onda 10): id técnico -> número que o dono vê

    def _ler(self, pid: str | None) -> tuple[str | None, set[str], dict[str, str]]:
        pid = str(pid or "")
        if pid in self._memo:
            return self._memo[pid]
        nome, internas, estados, numeros = None, set(), {}, {}
        if ID.match(pid):
            try:
                from motor.api import versoes as V
                r = self.con.execute("SELECT nome, dados FROM projetos WHERE id=?", (pid,)).fetchone()
                if r is not None:
                    nome = r["nome"]
                    try:
                        dados = json.loads(r["dados"] or "{}")
                    except ValueError:
                        dados = {}
                    linhas = [dict(v) for v in self.con.execute("SELECT id, estado, criado FROM versoes WHERE projeto=?", (pid,))]
                    for v in linhas:
                        estados[v["id"]] = v["estado"]
                        if V.interna(dados, v["id"], v["estado"]):
                            internas.add(v["id"])
                    internas |= {str(x) for x in (dados.get("internas") or []) if isinstance(x, str)}
                    numeros = banco.numeros_mostrados(dados, linhas)
            except Exception:  # noqa: BLE001 - banco ilegível: na dúvida nada é mostrado (sem nome, sem versão)
                nome, internas, estados, numeros = None, set(), {}, {}
        self._memo[pid] = (nome, internas, estados)
        self._numeros[pid] = numeros
        return self._memo[pid]

    def rotulo(self, pid: str | None, v) -> str | None:
        """17/12 (onda 10): "V20", o número que o dono vê (sem buraco, sem tentativa interna); None se a tela não a mostra."""
        self._ler(pid)
        return banco.rotulo(self._numeros.get(str(pid or "")) or {}, self.versao(pid, v))

    def nome(self, pid: str | None) -> str | None:
        return self._ler(pid)[0]

    def versao(self, pid: str | None, v) -> str | None:
        """O número só quando a versão existe e a tela pode mostrá-la; senão None (projeto apagado também)."""
        _nome, internas, estados = self._ler(pid)
        v = str(v) if v else None
        return v if v and v in estados and v not in internas else None

    def frase(self, pid: str | None, txt):
        """Texto escrito por gente (o pedido de uma geração): só sai o número de tentativa interna; o resto fica como veio."""
        if not isinstance(txt, str):
            return txt
        internas = self._ler(pid)[1]
        return banco._sem_numero(txt, internas) if internas else txt

    def texto(self, pid: str | None, txt):
        """Frase para a tela (escrita pelo sistema, com o número técnico): sem número de tentativa interna, com o número que o dono
        vê (17/12, onda 10) e sem caminho do servidor."""
        if not isinstance(txt, str):
            return txt
        internas = self._ler(pid)[1]
        return sem_caminho(banco.para_o_dono(txt, internas, self._numeros.get(str(pid or ""))))
