"""Conserto de contrato comum aos dois cérebros (saiu de anthropic_api.py em 23/12): a direção já paga que vem com um erro
pequeno não é refeita inteira.

1. `consertar_local`: no código, de graça, só o que não muda o filme (nunca corta texto do filme, nunca inventa id).
2. `pedido_de_remendo` + `aplicar_remendo`: o que sobrou volta ao modelo como {caminho: valor}, só os campos com erro. Quem monta
   a mensagem no formato da API é cada cérebro."""
from __future__ import annotations

import copy
import difflib
import json
import re

# 27/11: no modo texto a API não restringe nada, então o contrato vai COM os limites (maxLength, maximum, maxItems,
# pattern...). Antes ia sem eles (esquema_para_api tira) e o modelo errava limite que nunca viu: 2 correções por direção.
_FORA_DO_TEXTO = {"description", "examples", "title", "$comment", "$schema", "$id", "default"}

# Os limites mais violados, em frase (o modelo segue frase melhor que palavra-chave de schema). Conferidos contra o
# direcao.schema.json em tests/test_cerebro_conserto.py.
LIMITES_DIRECAO = ("LIMITES DO CONTRATO (a validação reprova o que passar): texto_tela e cta com no máximo 40 caracteres cada; "
                   "de/ate com no máximo 60 caracteres; no máximo 14 blocos, 4 textos de tela, 3 chips e 3 sons por bloco; "
                   "dur da cobertura entre 0.3 e 8; ids exatamente como no catálogo, em maiúscula (B1, F03.2, M12.1).")

# Notas do diretor para a equipe: nunca aparecem no filme (direcao.py já aparava `riscos` assim)
_NOTAS = {"conceito", "riscos", "alem_do_pedido"}
_VAZIO = (None, "", [], {})
MAX_CAMPOS_REMENDO = 25     # mais campos que isto não é erro pequeno: a direção volta inteira


def _enxuto(s, _props: bool = False):
    """Contrato sem descrições, exemplos e padrões, com todos os limites (para ir no texto do pedido quando o modo
    estrito não cabe). Dentro de "properties" as chaves são nomes de campo e ficam."""
    if isinstance(s, list):
        return [_enxuto(x) for x in s]
    if not isinstance(s, dict):
        return s
    if _props:
        return {k: _enxuto(v) for k, v in s.items()}
    return {k: _enxuto(v, _props=(k in ("properties", "$defs"))) for k, v in s.items() if k not in _FORA_DO_TEXTO}


def contrato_texto(esquema: dict) -> str:
    return json.dumps(_enxuto(copy.deepcopy(esquema)), ensure_ascii=False, separators=(",", ":"))


def json_do_texto(t: str) -> str:
    """Tira cercas de código e texto ao redor, se o modelo puser; devolve só o objeto JSON."""
    t = (t or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    a, b = t.find("{"), t.rfind("}")
    return t[a:b + 1] if a >= 0 and b > a else t


# ---------------------------------------------------------------- validação e caminhos
def erros_brutos(obj, esquema: dict) -> list:
    try:
        import jsonschema
    except ImportError:
        return []
    v = jsonschema.Draft202012Validator(esquema)
    return sorted(v.iter_errors(obj), key=lambda e: list(map(str, e.absolute_path)))


def frases(erros: list) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '(raiz)'}: {e.message[:160]}" for e in erros[:25]]


def _ponteiro(caminho) -> str:
    return "/" + "/".join(str(x) for x in caminho)


def _ler_ponteiro(p: str) -> list:
    t = str(p).strip().lstrip("/")
    partes = [x.replace("~1", "/").replace("~0", "~") for x in t.split("/")] if t else []
    return [int(x) if x.isdigit() else x for x in partes]


def _ir(obj, caminho):
    for k in caminho:
        obj = obj[k]
    return obj


def _por(obj, caminho, valor) -> bool:
    caminho = list(caminho)
    if not caminho:
        return False
    alvo = _ir(obj, caminho[:-1])
    if isinstance(alvo, list) and not (isinstance(caminho[-1], int) and 0 <= caminho[-1] < len(alvo)):
        raise IndexError(caminho[-1])
    alvo[caminho[-1]] = valor
    return True


def ids_conhecidos(catalogo_txt: str | None, obj) -> set[str] | None:
    """Ids que existem (catálogo + blocos da própria direção). None = sem catálogo: não confere existência."""
    if catalogo_txt is None:
        return None
    ids = set(re.findall(r"\b[A-Z][0-9]+(?:\.[0-9]+)?\b", catalogo_txt))
    if isinstance(obj, dict):
        for b in obj.get("blocos") or []:
            if isinstance(b, dict) and isinstance(b.get("id"), str):
                ids.add(b["id"].strip().upper())
    return ids


# ---------------------------------------------------------------- 1. conserto local (de graça)
def _aparar(texto: str, limite: int) -> str:
    """Nota do diretor acima do limite: fica até o fim da última frase que cabe (ou da última palavra)."""
    t = texto[:limite + 1]
    fim = max(t.rfind(p) for p in (". ", "! ", "? "))
    if fim >= limite // 2:
        return t[:fim + 1]
    return (t.rsplit(None, 1)[0] if re.search(r"\s", t) else t)[:limite].rstrip(" ,;:")


def _opcional_vazio(e, obj, esquema: dict) -> bool:
    """Campo opcional que veio null ou "" onde o contrato não aceita: é o mesmo que não ter vindo."""
    cam, regra = list(e.absolute_path), list(e.absolute_schema_path)
    if e.instance not in (None, "") or len(regra) < 3 or regra[-3] != "properties":
        return False
    return cam[-1] not in (_ir(esquema, regra[:-3]).get("required") or []) and isinstance(_ir(obj, cam[:-1]), dict)


def _nome_certo(k: str, x: dict, validos: set[str]) -> str | None:
    """Campo do contrato, ainda vazio em `x`, que a chave errada `k` queria ser: o mesmo nome com ou sem `_tela`, ou quase igual.
    Apagar a chave tiraria do filme, calado, o texto ou o produto que o modelo escreveu."""
    vagos = sorted(v for v in validos if x.get(v) in _VAZIO)
    return next((v for v in vagos if v.removesuffix("_tela") == k.removesuffix("_tela")), None) \
        or next(iter(difflib.get_close_matches(k, vagos, 1, 0.8)), None)


def consertar_local(obj, esquema: dict, conhecidos: set[str] | None, *, amplo: bool = False) -> list[str]:
    """27/11: conserta no código, sem chamar o modelo, só o que não muda conteúdo: id em maiúscula quando ele existe
    (catálogo ou bloco da direção), número preso na faixa, enum sem diferenciar maiúscula, chave extra apagada.
    Nunca completa dígito (F3.2 pode ser outra fala) nem corta texto do filme. Devolve o que mudou.
    `amplo` (Gemini, 23/12): também tira campo opcional vazio, apara as notas do diretor, que não vão para a tela, e devolve
    ao campo certo o valor que veio em chave de nome trocado (se não servir ali, o erro vai ao remendo com o valor)."""
    feitos: list[str] = []
    for _ in range(60):                     # um conserto por volta: o caminho dos outros erros pode mudar
        achou = None
        for e in erros_brutos(obj, esquema):
            cam, x = list(e.absolute_path), e.instance
            if not cam and e.validator != "additionalProperties":
                continue                    # valor na raiz não tem onde trocar
            if amplo and cam and _opcional_vazio(e, obj, esquema):
                del _ir(obj, cam[:-1])[cam[-1]]
                achou = (None, None, f"{_ponteiro(cam)}: campo opcional vazio tirado")
            elif amplo and cam and cam[0] in _NOTAS and e.validator == "maxLength":
                achou = (cam, _aparar(x, e.validator_value), f"{_ponteiro(cam)}: nota aparada de {len(x)} para até {e.validator_value} caracteres")
            elif amplo and cam and cam[0] in _NOTAS and e.validator == "maxItems":
                achou = (cam, x[:e.validator_value], f"{_ponteiro(cam)}: {len(x)} notas → {e.validator_value}")
            elif e.validator == "pattern" and isinstance(x, str) and x != x.upper():
                up = x.upper()
                if re.search(e.validator_value, up) and (conhecidos is None or up in conhecidos):
                    achou = (cam, up, f"{_ponteiro(cam)}: {x!r} → {up!r}")
            elif e.validator in ("minimum", "maximum") and isinstance(x, (int, float)) and not isinstance(x, bool) \
                    and isinstance(e.validator_value, (int, float)) and not isinstance(e.validator_value, bool):
                achou = (cam, e.validator_value, f"{_ponteiro(cam)}: {x} → {e.validator_value}")
            elif e.validator == "enum" and isinstance(x, str):
                iguais = [o for o in e.validator_value if isinstance(o, str) and o.lower() == x.strip().lower()]
                if len(iguais) == 1 and iguais[0] != x:
                    achou = (cam, iguais[0], f"{_ponteiro(cam)}: {x!r} → {iguais[0]!r}")
            elif e.validator == "additionalProperties" and e.validator_value is False and isinstance(x, dict) \
                    and not e.schema.get("patternProperties"):
                validos = set((e.schema.get("properties") or {}).keys())
                extras = [k for k in x if k not in validos]
                troca = next(((k, c) for k in extras if amplo and x[k] not in _VAZIO and (c := _nome_certo(k, x, validos))), None)
                if troca:
                    x[troca[1]] = x.pop(troca[0])
                    achou = (None, None, f"{_ponteiro(cam)}: nome de campo trocado, {troca[0][:80]} → {troca[1]}")
                elif extras:                # e.instance é o próprio dict dentro de obj: apaga ali mesmo
                    for k in extras:
                        del x[k]
                    achou = (None, None, f"{_ponteiro(cam)}: chave extra apagada ({', '.join(map(str, extras))[:80]})")
            if achou:
                break
        if not achou:
            break
        if achou[0] is not None:
            _por(obj, achou[0], achou[1])
        feitos.append(achou[2])
    return feitos


# ---------------------------------------------------------------- 2. remendo curto (só os campos com erro)
def remendavel(e) -> bool:
    """Texto ou lista curta acima do limite: o modelo devolve só aquele campo. A lista de blocos inteira não."""
    if e.validator == "maxLength":
        return isinstance(e.instance, str)
    if e.validator == "maxItems":
        return len(e.absolute_path) > 0 and list(e.absolute_path)[-1] != "blocos"
    return False


def cabe_em_remendo(caminhos: set[str]) -> bool:
    """Falso: o erro não é pequeno (a raiz, a lista de blocos inteira ou campos demais) e a direção tem de voltar inteira."""
    return 0 < len(caminhos) <= MAX_CAMPOS_REMENDO and not caminhos & {"/", "/blocos"}


def pedido_de_remendo(erros: list) -> tuple[str, set[str]]:
    """(texto do pedido, caminhos que o modelo pode trocar)."""
    linhas: dict[str, str] = {}
    for e in sorted(erros, key=lambda e: not remendavel(e)):      # o mesmo campo pode ter dois erros: vale a frase do limite
        p, valor = _ponteiro(e.absolute_path), json.dumps(e.instance, ensure_ascii=False)
        if e.validator == "maxLength":
            linhas.setdefault(p, f"- {p}: texto com {len(e.instance)} caracteres, o máximo é {e.validator_value}: {valor}")
        elif e.validator == "maxItems":
            linhas.setdefault(p, f"- {p}: lista com {len(e.instance)} itens, o máximo é {e.validator_value}: {valor[:600]}")
        elif e.validator == "required":
            for k in e.validator_value:
                if k not in e.instance:
                    q = _ponteiro([*e.absolute_path, k])
                    linhas.setdefault(q, f"- {q}: falta este campo; ele precisa cumprir {contrato_texto((e.schema.get('properties') or {}).get(k) or {})}")
        else:
            linhas.setdefault(p, f"- {p}: não serve ({valor[:600]}); precisa cumprir {contrato_texto(e.schema)}")
    return ("Estes campos passaram do limite do contrato. Devolva SOMENTE um objeto JSON {caminho: novo_valor}, uma chave para "
            "cada caminho abaixo (o caminho exatamente como está escrito), sem texto fora dele e sem repetir o resto da direção. "
            "Texto: reescreva mais curto com o mesmo sentido e o mesmo tom, nunca cortado no meio; em de/ate, use menos palavras "
            "do mesmo começo ou do mesmo fim da fala. Lista: devolva a lista inteira já dentro do limite, ficando com o melhor.\n"
            + "\n".join(linhas.values())), set(linhas)


def _ids_citados(v) -> set[str]:
    if isinstance(v, str):
        return {v} if re.fullmatch(r"[FM][0-9]+\.[0-9]+", v) else set()
    filhos = v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()
    return set().union(*(_ids_citados(x) for x in filhos))


def aplicar_remendo(obj: dict, texto: str, caminhos: set[str], conhecidos: set[str] | None = None) -> dict | None:
    """A direção com os campos trocados, ou None se a resposta não serve. Só os caminhos pedidos: o remendo nunca mexe no resto
    da direção. Com `conhecidos`, valor que cita fala ou momento que não existe no catálogo não entra."""
    try:
        troca = json.loads(json_do_texto(texto))
    except json.JSONDecodeError:
        return None
    if not isinstance(troca, dict) or not troca:
        return None
    novo = copy.deepcopy(obj)
    for p, v in troca.items():
        cam = _ler_ponteiro(p)
        if _ponteiro(cam) not in caminhos or (conhecidos is not None and _ids_citados(v) - conhecidos):
            continue
        try:
            _por(novo, cam, v)
        except (KeyError, IndexError, TypeError):
            return None
    return novo
