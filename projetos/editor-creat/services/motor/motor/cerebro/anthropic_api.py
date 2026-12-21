"""Cérebro 'anthropic' (Claude via API oficial). Só liga com ANTHROPIC_API_KEY (config.provedor_efetivo) e é PAGO:
o teste real fica marcado 'pago' e só roda com a chave e a autorização do dono.

- Direção e crítica: EDITOR_MODELO_DIRECAO (claude-opus-5-5), thinking adaptativo, effort EDITOR_ESFORCO_DIRECAO (high)
  na direção e EDITOR_ESFORCO_CRITICO (medium) na crítica; correções do contrato em EDITOR_ESFORCO_CORRECAO (low); streaming, structured outputs (output_config.format) com o direcao.schema.json
  sem as restrições que a API não aceita (o motor revalida com o schema completo), fallbacks "default" do servidor.
- Cache: prefixo = sistema (regras + modelos + casos) + catálogo, os dois com cache_control. A crítica reusa o mesmo
  prefixo (lido do cache a 10%) e só acrescenta a direção proposta.
- Leve: EDITOR_MODELO_LEVE (claude-haiku-5-5), effort low.
- Modo rápido (01/12): EDITOR_ANTHROPIC_SPEED=fast manda `speed: "fast"` (parâmetro do topo, sem beta) só nos modelos que
  aceitam assim (MODELOS_RAPIDOS: Opus 5.5, Fable 5.2, Mythos 5.2); custa 2x (orcamento.FATOR_RAPIDO). Tem limite de uso
  próprio: num 429 em modo rápido a mesma chamada é refeita uma vez em velocidade normal. Vazio ou "standard" = normal.
Uso gravado por chamada em uso_<n>.json: entrada, cache lido/escrito, saída e custo em US$, e (27/11) o `detalhe` de
cada passo do conserto: caminho (principal, local, remendo, completo), esforço, saída, segundos e os erros.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import time

from motor import config
from motor.cerebro import orcamento

BETAS = ["server-side-fallback-2026-07-01"]
log = logging.getLogger("motor.cerebro.anthropic")
# speed "fast" sem beta (skill claude-api, conferida em 01/12/2026). Opus 5 e Opus 4.8 só em prévia com beta: ficam de fora.
MODELOS_RAPIDOS = frozenset({"claude-opus-5-5", "claude-fable-5-2", "claude-mythos-5-2"})


def velocidade() -> str | None:
    """EDITOR_ANTHROPIC_SPEED: "fast" liga o modo rápido; vazio, "standard" ou "normal" = velocidade padrão (None).
    Valor desconhecido não liga nada (e avisa): modo pago não sobe por erro de digitação."""
    v = os.environ.get("EDITOR_ANTHROPIC_SPEED", "").strip().lower()
    if v in ("", "standard", "normal", "padrao", "padrão"):
        return None
    if v == "fast":
        return "fast"
    log.warning("EDITOR_ANTHROPIC_SPEED=%r não existe (use fast ou standard): seguindo em velocidade normal", v[:20])
    return None


_FORA = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength", "pattern",
         "minItems", "maxItems", "uniqueItems", "default", "$schema", "$id", "title", "prefixItems"}


# 27/11: no modo texto a API não restringe nada, então o contrato vai COM os limites (maxLength, maximum, maxItems,
# pattern...). Antes ia sem eles (esquema_para_api tira) e o modelo errava limite que nunca viu: 2 correções por direção.
_FORA_DO_TEXTO = {"description", "examples", "title", "$comment", "$schema", "$id", "default"}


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


# Os limites mais violados, em frase (o modelo segue frase melhor que palavra-chave de schema). Conferidos contra o
# direcao.schema.json em tests/test_cerebro_conserto.py.
LIMITES_DIRECAO = ("LIMITES DO CONTRATO (a validação reprova o que passar): texto_tela e cta com no máximo 40 caracteres cada; "
                   "de/ate com no máximo 60 caracteres; no máximo 14 blocos, 4 textos de tela, 3 chips e 3 sons por bloco; "
                   "dur da cobertura entre 0.3 e 8; ids exatamente como no catálogo, em maiúscula (B1, F03.2, M12.1).")

ESFORCOS = config.ESFORCOS
# campos internos: o remendo deles vai no esforço de correção; o resto (o que aparece na tela, de/ate) no mínimo medium
_CAMPOS_INTERNOS = {"riscos", "alem_do_pedido", "conceito", "trilha"}


def _nivel(e: str) -> int:
    return ESFORCOS.index(e) if e in ESFORCOS else ESFORCOS.index("medium")


def _menor(a: str, b: str) -> str:
    return a if _nivel(a) <= _nivel(b) else b


def _maior(a: str, b: str) -> str:
    return a if _nivel(a) >= _nivel(b) else b


def teto_saida(esforco: str) -> int:
    """27/11: em xhigh e max o pensamento cresce; com 32 000 a direção estoura max_tokens e se perde (skill claude-api:
    64 000 no mínimo nesses esforços). Streaming já está ligado.
    21/12 (Super Kal do dia, 23 vídeos): em high também estourou 32 000 e a direção já paga foi para o lixo. O teto não custa
    nada quando não é usado: só o low fica com o menor."""
    return 32000 if esforco == "low" else 64000


class _Estourou(RuntimeError):
    """stop_reason max_tokens, levando o uso da chamada (que foi paga) para quem quiser somar."""

    def __init__(self, msg: str, uso: dict):
        super().__init__(msg)
        self.uso = self.uso_pago = uso          # uso_pago: o nome que o livro de gastos lê quando uma chamada falha


def _ponteiro(caminho) -> str:
    return "/" + "/".join(str(x) for x in caminho)


def _por(obj, caminho, valor) -> bool:
    caminho = list(caminho)
    if not caminho:
        return False
    alvo = obj
    for k in caminho[:-1]:
        alvo = alvo[k]
    if isinstance(alvo, list) and not (isinstance(caminho[-1], int) and 0 <= caminho[-1] < len(alvo)):
        raise IndexError(caminho[-1])
    alvo[caminho[-1]] = valor
    return True


def _ler_ponteiro(p: str) -> list:
    t = str(p).strip().lstrip("/")
    partes = [x.replace("~1", "/").replace("~0", "~") for x in t.split("/")] if t else []
    return [int(x) if x.isdigit() else x for x in partes]


def _ids_conhecidos(catalogo_txt: str | None, obj) -> set[str] | None:
    """Ids que existem (catálogo + blocos da própria direção). None = sem catálogo: não confere existência."""
    if catalogo_txt is None:
        return None
    ids = set(re.findall(r"\b[A-Z][0-9]+(?:\.[0-9]+)?\b", catalogo_txt))
    if isinstance(obj, dict):
        for b in obj.get("blocos") or []:
            if isinstance(b, dict) and isinstance(b.get("id"), str):
                ids.add(b["id"].strip().upper())
    return ids


def _remendavel(e) -> bool:
    """Texto ou lista curta acima do limite: o modelo devolve só aquele campo. A lista de blocos inteira não."""
    if e.validator == "maxLength":
        return isinstance(e.instance, str)
    if e.validator == "maxItems":
        return len(e.absolute_path) > 0 and list(e.absolute_path)[-1] != "blocos"
    return False


def _json_do_texto(t: str) -> str:
    """Tira cercas de código e texto ao redor, se o modelo puser; devolve só o objeto JSON."""
    t = (t or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    a, b = t.find("{"), t.rfind("}")
    return t[a:b + 1] if a >= 0 and b > a else t


def esquema_para_api(s):
    """Tira do JSON Schema o que os structured outputs não aceitam e troca type:[x,null] por anyOf."""
    if isinstance(s, list):
        return [esquema_para_api(x) for x in s]
    if not isinstance(s, dict):
        return s
    out = {}
    for k, v in s.items():
        if k in _FORA:
            continue
        out[k] = esquema_para_api(v) if k in ("properties", "items", "anyOf", "allOf", "$defs", "additionalProperties") or isinstance(v, (dict, list)) else v
    if isinstance(out.get("properties"), dict):
        out["properties"] = {k: esquema_para_api(v) for k, v in s["properties"].items()}
    t = out.get("type")
    if isinstance(t, list):
        base = {k: v for k, v in out.items() if k not in ("type", "description")}
        variantes = []
        for x in t:
            if x == "null":
                variantes.append({"type": "null"})
            elif x == "object":
                variantes.append(dict(base, type="object"))
            elif x == "array":
                variantes.append(dict({k: v for k, v in base.items() if k == "items"}, type="array"))
            else:
                variantes.append(dict({k: v for k, v in base.items() if k == "enum"}, type=x))
        out = {"anyOf": variantes, **({"description": s["description"]} if "description" in s else {})}
    if out.get("type") == "object" and "additionalProperties" not in out:
        out["additionalProperties"] = False
    return out


class CerebroAnthropic:
    nome = "anthropic"
    paralelo = True          # 17/12: o cliente HTTP aguenta chamadas simultâneas (diretores do ULTRA ao mesmo tempo)

    def __init__(self, cfg=None):
        self.cfg = cfg or config.carregar()
        import anthropic  # dependência opcional: pip install 'editor-motor[cerebro]'
        self._anthropic = anthropic
        self.cli = config.cliente_anthropic()
        self.speed = velocidade()

    # --- montagem da chamada
    def _base(self, sistema: str, catalogo_txt: str, cauda: list[dict]) -> dict:
        return {
            "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": [{"type": "text", "text": "CATÁLOGO DO MATERIAL\n" + catalogo_txt, "cache_control": {"type": "ephemeral"}},
                                                      *cauda]}],
        }

    _sem_gramatica = False   # a API recusou o contrato por ser grande demais para o modo estrito: vai pelo texto + validação local

    def _chamar(self, modelo: str, esforco: str, corpo: dict, esquema: dict | None, max_tokens: int) -> tuple[str, dict]:
        if esquema is not None and not self._sem_gramatica:
            try:
                return self._chamar_uma(modelo, esforco, corpo, esquema, max_tokens, estrito=True)
            except self._anthropic.BadRequestError as e:
                msg = str(e).lower()
                # 27/11: "Schema is too complex for compilation" é a mensagem oficial do excesso; antes subia como erro
                if "grammar" not in msg and "too large" not in msg and "too complex" not in msg:
                    raise
                type(self)._sem_gramatica = True
        return self._chamar_uma(modelo, esforco, corpo, esquema, max_tokens, estrito=False)

    def _chamar_uma(self, modelo: str, esforco: str, corpo: dict, esquema: dict | None, max_tokens: int, *, estrito: bool) -> tuple[str, dict]:
        oc = {"effort": esforco}
        if esquema is not None and estrito:
            oc["format"] = {"type": "json_schema", "schema": esquema_para_api(copy.deepcopy(esquema))}
        elif esquema is not None:
            corpo = copy.deepcopy(corpo)
            contrato = contrato_texto(esquema)       # 27/11: com os limites (antes ia sem, via esquema_para_api)
            corpo["messages"][-1]["content"].append({"type": "text", "text": "Responda SOMENTE com um objeto JSON válido (sem texto antes ou depois, "
                                                     "sem cercas de código) que siga exatamente este JSON Schema:\n" + contrato})
        extra = {"betas": BETAS, "fallbacks": "default"} if modelo != self.cfg.modelo_leve else {}
        api = self.cli.beta.messages if extra else self.cli.messages
        rapido = getattr(self, "speed", None) == "fast" and modelo in MODELOS_RAPIDOS
        t0 = time.monotonic()
        try:
            with api.stream(model=modelo, max_tokens=max_tokens, thinking={"type": "adaptive"}, output_config=oc,
                            **({"speed": "fast"} if rapido else {}), **extra, **corpo) as st:
                msg = st.get_final_message()
        except self._anthropic.RateLimitError:
            if not rapido:
                raise
            # o modo rápido tem limite próprio: esgotado, a direção segue em velocidade normal (o cache troca de prefixo)
            log.warning("modo rápido sem limite (429) em %s: refazendo em velocidade normal", modelo)
            rapido = False
            with api.stream(model=modelo, max_tokens=max_tokens, thinking={"type": "adaptive"}, output_config=oc, **extra, **corpo) as st:
                msg = st.get_final_message()
        u = msg.usage
        sp = getattr(u, "speed", None)
        sp = sp if isinstance(sp, str) else ("fast" if rapido else None)    # a API diz em usage.speed qual velocidade rodou
        uso = orcamento.uso(getattr(msg, "model", modelo), entrada=int(u.input_tokens or 0), saida=int(u.output_tokens or 0),
                            cache_lido=int(getattr(u, "cache_read_input_tokens", 0) or 0), cache_escrito=int(getattr(u, "cache_creation_input_tokens", 0) or 0),
                            estimado=False, cerebro="anthropic", esforco=esforco, speed=sp)
        uso["s"] = round(time.monotonic() - t0, 1)     # 27/11: segundos de cada chamada, para medir a direção de verdade
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"o modelo recusou a direção ({getattr(msg, 'stop_details', None)})")
        if msg.stop_reason == "max_tokens":
            raise _Estourou("a direção estourou max_tokens", uso)
        texto = _json_do_texto(next((b.text for b in msg.content if getattr(b, "type", "") == "text"), ""))
        return texto, uso

    def _chamar_com_folga(self, modelo: str, esforco: str, corpo: dict, esquema: dict) -> tuple[str, dict]:
        """Resposta que não coube no teto: mais uma vez no MESMO cérebro, pensando menos (medium), antes de trocar de cérebro.
        O gasto das duas soma no uso; se nem assim couber, vai junto do erro para o livro."""
        try:
            return self._chamar(modelo, esforco, corpo, esquema, teto_saida(esforco))
        except _Estourou as ex:
            primeiro = ex.uso or {}
        esf = _menor(esforco, "medium")
        log.warning("resposta não coube no teto em %s: refazendo em %s", esforco, esf)
        try:
            texto, uso = self._chamar(modelo, esf, corpo, esquema, teto_saida(esf))
        except _Estourou as ex:
            raise _Estourou(str(ex), self._juntar(ex.uso or {}, primeiro)) from None
        return texto, self._juntar(uso, primeiro)

    @staticmethod
    def _juntar(uso: dict, antes: dict) -> dict:
        out = dict(uso, estourou_antes=True)
        for k in ("custo_usd", "entrada", "saida", "entrada_cache", "cache_escrito", "s"):
            if isinstance(antes.get(k), (int, float)):
                out[k] = round((out.get(k) or 0) + antes[k], 5)
        return out

    def contar(self, *, sistema: str, catalogo_txt: str, pedido_txt: str) -> int:
        """Confirma o orçamento com a contagem oficial (uma vez por projeto)."""
        corpo = self._base(sistema, catalogo_txt, [{"type": "text", "text": pedido_txt}])
        return int(self.cli.messages.count_tokens(model=self.cfg.modelo_direcao, **corpo).input_tokens)

    # --- interface Cerebro
    def _erros_brutos(self, obj, esquema: dict) -> list:
        try:
            import jsonschema
        except ImportError:
            return []
        v = jsonschema.Draft202012Validator(esquema)
        return sorted(v.iter_errors(obj), key=lambda e: list(map(str, e.absolute_path)))

    @staticmethod
    def _fmt(e) -> str:
        return f"{'/'.join(map(str, e.absolute_path)) or '(raiz)'}: {e.message[:160]}"

    def _validar(self, obj, esquema: dict) -> list[str]:
        return [self._fmt(e) for e in self._erros_brutos(obj, esquema)][:25]

    def _consertar_local(self, obj, esquema: dict, conhecidos: set[str] | None) -> list[str]:
        """27/11: conserta no código, sem chamar o modelo, só o que não muda conteúdo: id em maiúscula quando ele existe
        (catálogo ou bloco da direção), número preso na faixa, enum sem diferenciar maiúscula, chave extra apagada.
        Nunca completa dígito (F3.2 pode ser outra fala) nem corta texto. Devolve o que mudou."""
        feitos: list[str] = []
        for _ in range(60):                     # um conserto por volta: o caminho dos outros erros pode mudar
            achou = None
            for e in self._erros_brutos(obj, esquema):
                cam, x = list(e.absolute_path), e.instance
                if not cam and e.validator != "additionalProperties":
                    continue                    # valor na raiz não tem onde trocar
                if e.validator == "pattern" and isinstance(x, str) and x != x.upper():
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
                    if extras:                  # e.instance é o próprio dict dentro de obj: apaga ali mesmo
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

    def _remendo(self, modelo: str, esforco: str, corpo: dict, obj: dict, erros: list) -> tuple[dict | None, dict | None]:
        """27/11: texto ou lista curta acima do limite: o modelo devolve só {caminho: valor} (centenas de tokens, não o
        JSON inteiro), com o mesmo prefixo em cache. Devolve (objeto remendado ou None, uso)."""
        linhas, caminhos = [], set()
        for e in erros:
            p = _ponteiro(e.absolute_path)
            caminhos.add(p)
            if e.validator == "maxLength":
                linhas.append(f"- {p}: texto com {len(e.instance)} caracteres, o máximo é {e.validator_value}: {json.dumps(e.instance, ensure_ascii=False)}")
            else:
                linhas.append(f"- {p}: lista com {len(e.instance)} itens, o máximo é {e.validator_value}: {json.dumps(e.instance, ensure_ascii=False)[:600]}")
        c2 = copy.deepcopy(corpo)
        c2["messages"].append({"role": "assistant", "content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}]})
        c2["messages"].append({"role": "user", "content": [{"type": "text", "text":
            "Estes campos passaram do limite do contrato. Devolva SOMENTE um objeto JSON {caminho: novo_valor}, uma chave para "
            "cada caminho abaixo (o caminho exatamente como está escrito), sem texto fora dele e sem repetir o resto da direção. "
            "Texto: reescreva mais curto com o mesmo sentido e o mesmo tom, nunca cortado no meio; em de/ate, use menos palavras "
            "do mesmo começo ou do mesmo fim da fala. Lista: devolva a lista inteira já dentro do limite, ficando com o melhor.\n"
            + "\n".join(linhas)}]})
        try:
            # teto de 4000 (e não ~2000): o pensamento adaptativo conta no teto e um remendo cortado se perde; paga-se só o que sai
            texto, uso = self._chamar_uma(modelo, esforco, c2, None, 4000, estrito=False)
        except _Estourou as ex:                 # o remendo é o caminho barato: se não coube, o conserto completo assume
            return None, ex.uso
        try:
            troca = json.loads(_json_do_texto(texto))
        except json.JSONDecodeError:
            return None, uso
        if not isinstance(troca, dict) or not troca:
            return None, uso
        novo = copy.deepcopy(obj)
        for p, v in troca.items():
            cam = _ler_ponteiro(p)
            if _ponteiro(cam) not in caminhos:
                continue                        # só os caminhos pedidos: o remendo nunca mexe no resto da direção
            try:
                _por(novo, cam, v)
            except (KeyError, IndexError, TypeError):
                return None, uso
        return novo, uso

    def _conserta(self, modelo: str, esforco: str, corpo: dict, esquema: dict, texto: str, uso: dict, tentativas: int = 2, *,
                  esforco_correcao: str | None = None, catalogo_txt: str | None = None, remendo: bool | None = None) -> tuple[dict, dict]:
        """Sem o modo estrito, o modelo às vezes foge do contrato (id minúsculo, valor acima do máximo, enum fora da lista).
        27/11, nesta ordem: (1) conserto local, sem chamada; (2) remendo curto, uma vez, quando todo erro que sobrou é
        texto ou lista acima do limite (por padrão só com tentativas >= 2); (3) conserto completo, até `tentativas`
        vezes: as do meio em min(esforço da chamada, o maior entre medium e o de correção), a última no esforço da
        chamada, para não perder a direção já paga. Os usos somam no custo e o `detalhe` de cada passo vai no uso."""
        corr = esforco_correcao or getattr(getattr(self, "cfg", None), "esforco_correcao", None) or "low"
        remendo = tentativas >= 2 if remendo is None else remendo
        usos = [uso]
        detalhe: list[dict] = []

        def _ler(t):
            try:
                o = json.loads(t)
            except json.JSONDecodeError as e:
                return None, [], [f"JSON inválido: {e}"]
            b = self._erros_brutos(o, esquema)
            return o, b, [self._fmt(x) for x in b][:25]

        def _local(o):
            feitos = self._consertar_local(o, esquema, _ids_conhecidos(catalogo_txt, o))
            b = self._erros_brutos(o, esquema)
            return feitos, b, [self._fmt(x) for x in b][:25]

        def _passo(caminho, u, esf, pedido, depois):
            u = u or {}             # cache_lido: confere se a troca de esforço da correção não quebrou o cache do prefixo
            detalhe.append({"caminho": caminho, "esforco": esf, "saida": int(u.get("saida", 0) or 0), "s": u.get("s"),
                            "cache_lido": int(u.get("entrada_cache", 0) or 0), "erros": pedido[:25], "erros_depois": depois[:25]})

        obj, brutos, erros = _ler(texto)
        detalhe.append({"caminho": "principal", "esforco": uso.get("esforco", esforco), "saida": int(uso.get("saida", 0) or 0),
                        "s": uso.get("s"), "cache_lido": int(uso.get("entrada_cache", 0) or 0), "erros": erros[:25]})
        if obj is not None and brutos:
            feitos, brutos, erros = _local(obj)
            if feitos:
                detalhe.append({"caminho": "local", "consertos": feitos[:25], "erros_depois": erros[:25]})
        if remendo and obj is not None and brutos and all(_remendavel(e) for e in brutos):
            interno = all(len(e.absolute_path) and e.absolute_path[0] in _CAMPOS_INTERNOS for e in brutos)
            esf = _menor(corr if interno else _maior(corr, "medium"), esforco)   # na tela, no mínimo medium
            pedido = erros
            novo, u = self._remendo(modelo, esf, corpo, obj, brutos)
            if u:
                usos.append(u)
            if novo is not None:
                b2 = self._erros_brutos(novo, esquema)
                if len(b2) < len(brutos):
                    obj, brutos, erros = novo, b2, [self._fmt(x) for x in b2][:25]
            _passo("remendo", u, esf, pedido, erros)
        for i in range(tentativas):
            if not erros:
                break
            ultima = i == tentativas - 1
            esf = esforco if ultima else _menor(esforco, _maior(corr, "medium"))
            pedido = erros
            c2 = copy.deepcopy(corpo)
            c2["messages"].append({"role": "assistant", "content": [{"type": "text", "text":
                json.dumps(obj, ensure_ascii=False) if obj is not None else texto}]})
            c2["messages"].append({"role": "user", "content": [{"type": "text", "text":
                "Essa resposta não passou no contrato. Corrija SOMENTE estes erros e devolva o JSON completo, sem texto fora dele:\n- " + "\n- ".join(erros)}]})
            try:
                texto, u = self._chamar_uma(modelo, esf, c2, esquema, teto_saida(esf), estrito=False)
            except _Estourou as ex:
                if ultima:
                    raise
                usos.append(ex.uso)
                _passo("completo", ex.uso, esf, pedido, ["estourou max_tokens"])
                continue
            usos.append(u)
            o2, b2, e2 = _ler(texto)
            if o2 is not None and b2:
                _, b2, e2 = _local(o2)
            if o2 is not None or obj is None:
                obj, brutos, erros = o2, b2, e2
            _passo("completo", u, esf, pedido, e2)
        if obj is None:
            raise RuntimeError("o cérebro não devolveu JSON válido depois das correções")
        total = orcamento.somar(usos)
        # 27/11: cache lido e escrito também somam (antes ficavam só os da 1ª chamada e o livro subestimava o cache)
        uso_final = dict(usos[0], custo_usd=total["custo_usd"], entrada=total["entrada"], saida=total["saida"],
                         entrada_cache=total["entrada_cache"], cache_escrito=total["cache_escrito"], correcoes=len(usos) - 1,
                         detalhe=detalhe)
        segs = [u.get("s") for u in usos if isinstance(u.get("s"), (int, float))]
        if segs:
            uso_final["s"] = round(sum(segs), 1)
        return obj, uso_final

    def dirigir(self, *, sistema: str, catalogo_txt: str, pedido_txt: str, esquema: dict, maximo_saida: int = 4000,
                modelo: str | None = None) -> tuple[dict, dict]:
        corpo = self._base(sistema, catalogo_txt, [{"type": "text", "text": pedido_txt}, {"type": "text", "text": LIMITES_DIRECAO}])
        esf = self.cfg.esforco_direcao          # 27/11: a direção fica no esforço que o dono escolheu; só as correções ficam leves
        mod = modelo or self.cfg.modelo_direcao  # 10/12: diretor rival do ULTRA pode vir com outro modelo
        texto, uso = self._chamar_com_folga(mod, esf, corpo, esquema)
        if self._sem_gramatica:
            return self._conserta(mod, esf, corpo, esquema, texto, uso,
                                  esforco_correcao=self.cfg.esforco_correcao, catalogo_txt=catalogo_txt)
        return json.loads(texto), uso

    # 16/12 (releitura, onda 5): o crítico adversarial vê os quadros-chave do filme proposto (miniaturas da análise)
    ve_imagens = True

    def criticar(self, *, sistema: str, catalogo_txt: str, direcao: dict, pedido_txt: str, esquema: dict, problemas: list[str] | None = None,
                 imagens: list[dict] | None = None) -> tuple[dict, dict]:
        from motor.cerebro import prompts_texto
        import base64
        olhos = []
        for im in (imagens or [])[:6]:
            olhos += [{"type": "text", "text": f"QUADRO-CHAVE ({im.get('papel', '')}, {im.get('t_filme', 0) or 0:.1f} s do filme)"},
                      {"type": "image", "source": {"type": "base64", "media_type": im.get("mime") or "image/jpeg",
                                                   "data": base64.b64encode(im["dados"]).decode("ascii")}}]
        cauda = [*olhos, {"type": "text", "text": pedido_txt},
                 {"type": "text", "text": "DIREÇÃO PROPOSTA\n" + json.dumps(direcao, ensure_ascii=False)
                  + "\n\nPROBLEMAS DO RESOLVEDOR\n" + ("\n".join(f"- {p}" for p in problemas) if problemas else "- nenhum")
                  + "\n\n" + prompts_texto("critico")},
                 {"type": "text", "text": LIMITES_DIRECAO}]
        corpo = self._base(sistema, catalogo_txt, cauda)
        esf = self.cfg.esforco_critico          # 27/11: EDITOR_ESFORCO_CRITICO (medium, como antes)
        mod = getattr(self.cfg, "modelo_critico", "") or self.cfg.modelo_direcao   # 10/12: olhar independente do diretor
        texto, uso = self._chamar_com_folga(mod, esf, corpo, esquema)
        if self._sem_gramatica:
            return self._conserta(mod, esf, corpo, esquema, texto, uso,
                                  esforco_correcao=self.cfg.esforco_correcao, catalogo_txt=catalogo_txt)
        return json.loads(texto), uso

    def leve(self, *, tarefa: str, texto: str, esquema: dict | None = None) -> tuple[dict | str, dict]:
        instr = {"reprovacao": "O dono da creat.MTT reprovou uma versão com o motivo abaixo. Transforme em UMA regra de direção curta e UMA checagem verificável. "
                               "Se for erro de palavra, use legenda_proibida com a palavra errada e preencha vocabulario {de, para}.",
                 "tipo_video": "Classifique o pedido em um tipo: evento, empresa, daily_vlog, anuncio, depoimento, bastidor. Responda só o tipo.",
                 "legenda_post": "Escreva a legenda do post do Instagram em português do Brasil, até 300 caracteres, terminando com @creat.mtt."}.get(tarefa, tarefa)
        corpo = {"messages": [{"role": "user", "content": f"{instr}\n\n{texto}"}]}
        saida, uso = self._chamar(self.cfg.modelo_leve, "low", corpo, esquema, 4000)
        return (json.loads(saida) if esquema else saida.strip()), uso
