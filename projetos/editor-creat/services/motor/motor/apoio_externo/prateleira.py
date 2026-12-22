"""A PRATELEIRA DA CASA (22/12/2026): o banco de apoio de fala que funciona sem chave nenhuma.

Por quê: sem chave de Pixabay ou Pexels, sobravam Commons e Openverse, lentos, no limite (429) e com pouca coisa; os filmes saíam sem
imagem nenhuma e o texto do diretor já desistia antes. Aqui fica só METADADO (`prateleira.json`): endereço, sha256, medidas, ponto de
foco do recorte, autor, página de origem, licença e os conceitos que a imagem mostra. Nenhuma imagem mora neste repositório: o arquivo
é baixado quando fica num filme, conferido pelo sha256 e tratado como qualquer apoio de fora (servico.Apoio.materializar).

Como cada item entrou: licença CC0 lida na página da própria fonte (`fontes` no JSON guarda o endereço e a frase) e a imagem OLHADA uma a
uma, já no recorte 9:16. Ficou de fora: escura, datada, com texto, marca ou embalagem, gerada por IA e gente reconhecível (CC0 não cobre
direito de imagem, e isto é anúncio): pessoa só de costas, em silhueta, desfocada ou só as mãos.

A escolha é por CONCEITO, sem modelo e sem rede: a palavra falada e a `busca` do diretor viram conceitos (termo mais comprido primeiro),
e cada conceito diz também o que NÃO é ele («manga da camisa», «barco à vela», «pão duro»). Conceito que não está aqui segue para os bancos de
fora, como antes. As proibições (regras.py) são do serviço, antes de chegar aqui.

EDITOR_PRATELEIRA=0 desliga. Item que não baixou ou veio diferente descansa DESCANSO_S e a vez passa para o próximo do mesmo conceito."""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import pathlib
import re
import threading
import time

from motor.etapas.catalogo import norm

log = logging.getLogger("motor.apoio.prateleira")

ARQ = pathlib.Path(__file__).with_name("prateleira.json")
PROVEDOR = "prateleira"
RE_ID = re.compile(r"^pr-[a-z0-9-]{2,60}$")
RE_SHA = re.compile(r"^[0-9a-f]{64}$")
DESCANSO_S = 3 * 86400
DESCANSO_REDE_S = 1800
USOS_MAX = 2000
TERMO_MAX = 5                                              # palavras do maior termo
_TRAVA = threading.Lock()


def ligada() -> bool:
    return os.environ.get("EDITOR_PRATELEIRA", "1").strip() != "0"


# ---------------------------------------------------------------- catálogo
def _raiz(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def _tokens(t) -> list[str]:
    return [_raiz(w) for w in norm(str(t or "").replace("-", " ")).split()]


def _serve(m: dict, fontes: dict, conceitos: dict) -> bool:
    """A ficha está inteira? Endereço de site conhecido, licença livre, sha256, medida e conceito que existe."""
    from motor.apoio_externo import licencas
    from motor.apoio_externo.rede import host_ok, pagina_ok
    try:
        return bool(RE_ID.match(m["id"]) and RE_SHA.match(m["sha256"]) and host_ok(m["url"]) and pagina_ok(m["pagina"]) and m["fonte"] in fontes
                    and m["licenca"] in licencas.POR_PROVEDOR[PROVEDOR] and m["tipo"] in ("imagem", "video") and int(m["w"]) > 0 and int(m["h"]) > 0
                    and 0 <= float(m["cx"]) <= 1 and 0 <= float(m["cy"]) <= 1 and int(m["bytes"]) > 0 and m["conceitos"]
                    and all(c in conceitos for c in m["conceitos"]) and (m["tipo"] == "imagem" or float(m["dur"]) >= 2))
    except (KeyError, TypeError, ValueError):
        return False


@functools.lru_cache(maxsize=2)
def _catalogo(arq: str, _marca: float) -> dict:
    d = json.loads(pathlib.Path(arq).read_text(encoding="utf-8"))
    conceitos, itens = d["conceitos"], {}
    for m in d["itens"]:
        if _serve(m, d["fontes"], conceitos):
            itens[m["id"]] = m
        else:
            log.warning("prateleira: a ficha %s não está inteira e ficou de fora", m.get("id") if isinstance(m, dict) else m)
    indice: dict[str, dict] = {"pt": {}, "en": {}}
    for c, x in conceitos.items():
        for lingua in indice:
            for t in x.get(lingua) or []:
                indice[lingua].setdefault(tuple(_tokens(t)), c)
    nao = {c: [([_raiz(norm(t[1:]))], True) if t.startswith("+") else (_tokens(t), False) for t in x.get("nao") or []] for c, x in conceitos.items()}
    por: dict[str, list[dict]] = {}
    for m in itens.values():
        for c in m["conceitos"]:
            por.setdefault(c, []).append(m)
    return {"fontes": d["fontes"], "conceitos": conceitos, "itens": itens, "indice": indice, "nao": nao, "por": por}


def catalogo() -> dict:
    """Arquivo ausente ou ilegível: prateleira vazia, com aviso no log."""
    try:
        return _catalogo(str(ARQ), ARQ.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("prateleira ilegível (%s): o apoio segue só com os bancos de fora", type(e).__name__)
        return {"fontes": {}, "conceitos": {}, "itens": {}, "indice": {"pt": {}, "en": {}}, "nao": {}, "por": {}}


def item(ref) -> dict | None:
    return catalogo()["itens"].get(str(ref or ""))


def foco(ref) -> tuple[float, float]:
    """O centro do assunto: é em volta dele que o recorte da tela e o zoom acontecem."""
    m = item(ref)
    return (float(m["cx"]), float(m["cy"])) if m else (0.5, 0.5)


def nome_da_fonte(ref) -> str:
    m = item(ref)
    return f"{PROVEDOR} da casa ({catalogo()['fontes'][m['fonte']]['nome']})" if m else PROVEDOR


# ---------------------------------------------------------------- palavra -> conceito
def _acha(ts: list[str], sub: list[str]) -> list[int]:
    n = len(sub)
    return [i for i in range(len(ts) - n + 1) if ts[i:i + n] == sub] if n else []


def conceitos_de(texto, lingua: str = "pt") -> list[str]:
    """Os conceitos citados, na ordem, com o termo mais comprido na frente («batata frita» não é «batata»). Ocorrência que faz parte de um
    contexto proibido do conceito («pão duro», «manga da camisa») não conta; «+palavra» no `nao` proíbe em qualquer ponto da frase."""
    cat, ts = catalogo(), _tokens(texto)
    indice, preso = cat["indice"][lingua], {}
    achados: list[str] = []
    i = 0
    while i < len(ts):
        for n in range(min(TERMO_MAX, len(ts) - i), 0, -1):
            c = indice.get(tuple(ts[i:i + n]))
            if c is None:
                continue
            if c not in preso:
                preso[c] = {p for sub, solta in cat["nao"].get(c, []) for j in _acha(ts, sub)
                            for p in (range(len(ts)) if solta else range(j, j + len(sub)))}
            if any(p in preso[c] for p in range(i, i + n)):
                continue
            if c not in achados:
                achados.append(c)
            i += n - 1
            break
        i += 1
    return achados


# palavra que pode abrir a busca sem ser o assunto dela («close de batata», «mulher bebendo café»)
_ABRE = set(_tokens("a as o os um uma uns umas de da do das dos com sem no na nos nas em e ao aos para por sobre close detalhe imagem cena plano prato pratos copo "
                    "taca xicara garrafa jarra pote tigela cesta caixa pilha monte porcao pedaco fatia fatias mesa mulher homem pessoa pessoas gente jovem moca rapaz alguem "
                    "senhor senhora muito muita muitos muitas varias varios bem mais belo bela lindo linda grande pequeno fresco fresca frescos frescas quente quentinho "
                    "gelado gelada dourado dourada suculento suculenta cheio cheia comida alimento assando grelhando comendo bebendo servindo segurando pegando fazendo preparando "
                    "tomando colocando cru crua novo nova bom boa bebida folha folhas dia belas lindas"))


def _abre_com_outra_coisa(busca, cs: list[str]) -> bool:
    """A primeira palavra de peso não é de nenhum conceito achado («prego perto da batata», «rua pela janela»)? Então o assunto é outro."""
    ts = [t for t in _tokens(busca) if t not in _ABRE and not t.isdigit()]
    if not ts:
        return False
    return ts[0] not in {t for chave, c in catalogo()["indice"]["pt"].items() if c in cs for t in chave}


def _classe(c: str) -> str:
    return str(catalogo()["conceitos"].get(c, {}).get("classe") or "")


NATAL = {"natal", "ceia", "peru", "luzes"}              # quem fala disto pode receber imagem com cara de Natal; os outros, nunca


def entender(x: dict) -> tuple[list[str], str | None]:
    """(conceitos da frase, o principal). O principal é o da palavra falada, quando a busca fala dele; senão o primeiro da busca que é
    coisa (o ambiente só decide sozinho)."""
    busca, palavra = str(x.get("busca") or ""), str(x.get("palavra") or "")
    cs = conceitos_de(busca)
    do_ingles = not cs and bool(x.get("busca_en"))
    if do_ingles:
        cs = conceitos_de(x["busca_en"], "en")
    if not cs:
        return [], None
    falados = [c for c in conceitos_de(palavra) if c in cs]
    if falados:
        return cs, falados[0]
    if do_ingles or _abre_com_outra_coisa(busca, cs):
        return cs, None
    return cs, next((c for c in cs if "a" not in _classe(c)), cs[0])


# ---------------------------------------------------------------- a escolha
def _estado(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "apoio_prateleira.json"


def _ler_estado(cfg) -> dict:
    try:
        d = json.loads(_estado(cfg).read_text(encoding="utf-8"))
        return {"usos": dict(d.get("usos") or {}), "fora": dict(d.get("fora") or {})}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"usos": {}, "fora": {}}


def _anotar(cfg, parte: str, ref: str, valor) -> None:
    """Duas montagens anotando juntas: a última vence. É só preferência de escolha, nunca derruba nada."""
    try:
        with _TRAVA:
            d = _ler_estado(cfg)
            d[parte][str(ref)] = valor
            if len(d["usos"]) > USOS_MAX:
                d["usos"] = dict(sorted(d["usos"].items(), key=lambda kv: kv[1][1])[-USOS_MAX:])
            arq = _estado(cfg)
            tmp = arq.with_name(f"{arq.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(arq)
    except (OSError, TypeError, IndexError) as e:
        log.warning("prateleira: o uso de %s não ficou anotado (%s)", ref, type(e).__name__)


def usou(cfg, ref: str, projeto: str) -> None:
    _anotar(cfg, "usos", ref, [projeto, int(time.time())])


def descansar(cfg, ref: str, *, mudou: bool = True) -> None:
    """`mudou` = o endereço não existe mais ou entrega outra coisa; senão foi a rede de agora, e o item volta logo."""
    _anotar(cfg, "fora", ref, int(time.time() + (DESCANSO_S if mudou else DESCANSO_REDE_S)))


def candidatos(x: dict, *, projeto: str, cfg=None, usados=(), produtos=()) -> list[dict]:
    """Os itens que servem para a frase, melhor primeiro. `usados` = refs já no filme. Entre os que empatam, o que outros filmes não
    usaram (ou usaram há mais tempo) vem antes, e o resto é sorteado pelo projeto: o mesmo filme escolhe sempre igual."""
    cs, principal = entender(x)
    if not principal:
        return []
    cat, est, agora = catalogo(), _ler_estado(cfg) if cfg is not None else {"usos": {}, "fora": {}}, time.time()
    # o que o cliente vende não aparece nem de coadjuvante: a brasa com picanha em cima não entra no filme que vende picanha
    vende = {c for p in produtos or () for c in conceitos_de(p)} - {principal}
    de_natal = bool(NATAL & set(cs)) or bool(NATAL & set(conceitos_de(x.get("palavra"))))
    out = []
    # conceito sem item próprio aponta para o parente que não engana (picanha: bife grelhado; chimichurri: ervas frescas)
    onde = principal if cat["por"].get(principal) else str(cat["conceitos"][principal].get("parente") or principal)
    for m in cat["por"].get(onde, []):
        meus = set(m["conceitos"])
        if m["id"] in usados or meus & vende or ("natal" in meus and not de_natal):
            continue
        if float(est["fora"].get(m["id"]) or 0) > agora:
            continue
        nota = 2.0 * len(meus & set(cs)) + (1.5 if m["conceitos"][0] == onde else 0.0)
        uso = est["usos"].get(m["id"])
        quando = uso[1] if isinstance(uso, list) and len(uso) == 2 and uso[0] != projeto else 0
        sorte = hashlib.sha1(f"{projeto}:{m['id']}".encode()).hexdigest()
        out.append(((-nota, quando, sorte), m))
    return [m for _, m in sorted(out, key=lambda t: t[0])]


def achado(m: dict) -> dict:
    """A ficha da prateleira na cara de um achado de banco (provedores.Provedor._achado)."""
    f = catalogo()["fontes"][m["fonte"]]
    return {"provedor": PROVEDOR, "id": m["id"], "tipo": m["tipo"], "url_previa": None, "url_arquivo": m["url"], "w": m["w"], "h": m["h"],
            "dur": m.get("dur"), "licenca": m["licenca"], "autor": m.get("autor") or f["nome"], "pagina": m["pagina"], "tags": m.get("en") or "", "ia": False,
            "sha256": m["sha256"], "declaracao_url": f["declaracao"],
            "variantes": [{"url": m["url"], "w": m["w"], "h": m["h"], "mb": round(m["bytes"] / (1 << 20), 1)}]}


def busca_na_fala(texto) -> dict | None:
    """A fala crua (sem frase do diretor: o conserto) nomeia algo daqui? Só conceito que não engana sozinho: gente, ambiente e palavra de
    dois sentidos («conta», «hora», «amor») ficam de fora."""
    cat = catalogo()
    cs = [c for c in conceitos_de(texto) if not _classe(c) and (cat["por"].get(c) or cat["conceitos"][c].get("parente"))]
    return {"busca": " ".join(cat["conceitos"][c]["nome"] for c in cs[:2]), "busca_en": cat["conceitos"][cs[0]]["en"][0]} if cs else None


# ---------------------------------------------------------------- o que o diretor lê
def nomes(teto_tokens: int = 300) -> str:
    """Os conceitos que a prateleira TEM, na ordem do arquivo (os mais falados primeiro), até caber no teto."""
    from motor.cerebro import orcamento
    cat = catalogo()
    quais = [x["nome"] for c, x in cat["conceitos"].items() if cat["por"].get(c)]
    todos = len(quais)
    while quais and orcamento.estimar_tokens(", ".join(quais)) > teto_tokens:
        quais.pop()
    return ", ".join(quais) + (f" e mais {todos - len(quais)}" if quais and len(quais) < todos else "")
