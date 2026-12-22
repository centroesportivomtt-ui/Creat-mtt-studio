"""revisao_legenda (21/12): o cérebro lê a legenda inteira e corrige a palavra que a transcrição ouviu errado COM certeza.

Filme do supermercado de hoje (áudio de loja barulhenta): a legenda saiu com «Iperio é o seguinte» (a cerveja é Império), «você
gacha menos de 4 reais» (gasta), «seus vídeos e cupom no caixa», «Vão em rota». A transcrição deu confiança ALTA a essas palavras,
então a régua de confiança (`qa/legenda_palavras.py`) não tinha o que pegar: ela pune a palavra incerta, não a palavra errada com
certeza. Só quem lê a frase inteira vê que «Iperio» não existe e que «gacha» é «gasta».

O passo (barato, uma chamada `leve`): depois de o resolvedor montar o EDL (direção normal, de correção, ajuste direto, troca de
música e direção manual), antes de gravar a versão, o cérebro em uso recebe as falas com as palavras numeradas e o contexto (marca
do cliente, nomes do projeto, textos de tela da direção, pedido do dono) e devolve trocas {peca, i, de, para}. Ele NÃO manda
sozinho; as guardas daqui decidem o que entra:
- `de` tem de ser exatamente a palavra daquele índice daquela peça;
- token com algarismo, e palavra de número, preço ou medida escrita por extenso, é intocável (nos dois lados da troca);
- a palavra nova tem de soar parecida com a antiga (SequenceMatcher >= 0,5 sem acento) E existir: palavra comum do português
  (`legenda_palavras.COMUNS` + `FALA_LOJA`), nome do projeto ou do contexto, ou ouvida com certeza em outro ponto das análises;
- mais de 20% das palavras do filme na resposta: a resposta não é confiável, descarta tudo e avisa;
- tirar palavra nunca deixa uma peça de voz sem legenda nenhuma.
A troca muda só o texto, no lugar (o tempo e o destaque ficam); palavra tirada sai da lista. Cada mudança vai para
`origem.legenda_revisao` ({t, de, para, fonte, s}) e para `qa.riscos` em português simples.

A conferência `legenda_palavras` não desfaz a revisão: a palavra revisada não casa mais com a da análise (`_par` compara o texto),
então ela fica «não veio da transcrição» e não é julgada. O conserto local que refaz a legenda de uma peça a partir da fonte
(`conserto_local._legenda_da_peca`) traria o erro de volta; por isso ele chama `reaplicar` com a fonte, o tempo da fonte e a
palavra, e a troca guardada vale de novo.

Custo: a resposta fica em `<dados>/cache/legenda_revisao/<chave>.json` (chave = hash das falas + contexto); a versão seguinte do
mesmo filme com as mesmas falas não paga de novo. Cérebro que falha (hoje só o Gemini roda; o Claude está sem crédito): a legenda
fica como está e fica um aviso técnico em `origem.avisos`; o passo nunca derruba o filme. EDITOR_LEGENDA_REVISAO=0 desliga.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import re
from difflib import SequenceMatcher

from motor.etapas.qa import legenda_palavras as LP

log = logging.getLogger(__name__)

VERSAO_PROMPT = "1"            # muda a chave do cache quando a instrução muda
TETO_FRACAO = 0.20             # mais que isto de palavras do filme na resposta: descarta tudo
PARECIDA_MIN = 0.5             # a palavra nova soa parecida com a antiga (sem acento)
REAPLICAR_FOLGA_S = 0.12       # tempo da fonte guardado x palavra que o conserto põe de volta
CONTEXTO_MAX = 1500            # caracteres de cada parte do contexto (tela, pedido)

# fala de loja que o português escrito (COMUNS) não tem entre as ~1000 mais frequentes; a revisão pode escrever estas sem prova
# extra (continua valendo a semelhança com a palavra ouvida)
FALA_LOJA = frozenset("""
gasta gastar gastou gasto gastando economiza economizar economia economizou compra compras comprou comprando leva levando
paga pagou pagando paguei oferta ofertas promocao promocoes desconto descontos cupom cupons caixa caixas cliente clientes
produto produtos loja lojas mercado supermercado acougue padaria hortifruti carne carnes frango peixe cerveja cervejas
refrigerante leite arroz feijao cafe acucar oleo pao frutas verduras legumes queijo presunto linguica picanha alcatra
contrafile file costela pacote pacotes garrafa lata latas fardo caixinha unidade unidades marca marcas sabor qualidade
barato barata baratos baratas caro cara aproveita aproveitar aproveite corre corram venha venham vem vamos garante garantir
garanta confere conferir confira passa passar dados cadastro cartao pix dinheiro troco fila balcao gondola prateleira
setor sacola entrega delivery whatsapp aplicativo app site hoje amanha semana sabado domingo segunda terca quarta quinta
sexta feriado embora
""".split())

# número, preço e medida escritos por extenso: a revisão não toca (nem tira, nem escreve)
NUMEROS_ESCRITOS = frozenset("""
zero um uma dois duas tres quatro cinco seis sete oito nove dez onze doze treze quatorze catorze quinze dezesseis dezessete
dezoito dezenove vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem cento duzentos duzentas trezentos
quatrocentos quinhentos seiscentos setecentos oitocentos novecentos mil milhao milhoes real reais centavo centavos quilo
quilos kg grama gramas g litro litros ml metro metros cm porcento meio meia dobro metade
""".split())

INSTRUCAO = (
    "Você revisa a legenda de um vídeo curto em português do Brasil. A legenda veio de uma transcrição automática feita com "
    "barulho (loja, rua) e algumas palavras foram ouvidas errado mesmo com confiança alta. Abaixo vêm o contexto do filme e as "
    "falas, cada peça com as palavras numeradas a partir de 0.\n"
    "Devolva SÓ as trocas necessárias, cada uma {peca: id da peça, i: índice da palavra dentro da peça, de: a palavra atual "
    "exatamente como está, para: a palavra corrigida, ou \"\" para tirar a palavra}.\n"
    "Regras:\n"
    "1. Só corrija a palavra que claramente foi ouvida errado, pelo sentido da frase (ex.: «você gacha menos» -> «gasta»).\n"
    "2. Nunca reescreva, resuma, mude a ordem, junte ou invente palavras. Uma troca é uma palavra por outra que soa parecido.\n"
    "3. Número, preço e medida NÃO se tocam (algarismos, valores, «reais», «quilo», números por extenso).\n"
    "4. Nome de produto ou marca: só com a grafia que aparece no contexto (nomes do projeto, textos de tela, pedido).\n"
    "5. Na dúvida, não mexa. Lista vazia é uma resposta boa.\n"
    "6. Trecho sem sentido que não dá para recuperar: tire as palavras sem sentido (para = \"\"); melhor legenda mais curta "
    "que legenda errada. Nunca tire todas as palavras de uma peça.\n"
    "7. Não corrija gíria, fala oral nem concordância informal (tá, pra, né, a gente vai): é como a pessoa falou."
)

ESQUEMA = {
    "type": "object",
    "properties": {
        "trocas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"peca": {"type": "string"}, "i": {"type": "integer"}, "de": {"type": "string"},
                               "para": {"type": "string"}},
                "required": ["peca", "i", "de", "para"],
            },
        },
    },
    "required": ["trocas"],
}

_PONTA = ".,;:!?…\"'“”«»()[]"


def ligada() -> bool:
    return os.environ.get("EDITOR_LEGENDA_REVISAO", "1").strip() != "0"


def _nucleo(t) -> str:
    return str(t or "").strip().strip(_PONTA)


def _sem_acento(t) -> str:
    return " ".join(LP.fichas(t))


def _tem_numero(t) -> bool:
    s = str(t or "")
    return any(ch.isdigit() for ch in s) or "$" in s or "%" in s or any(f in NUMEROS_ESCRITOS for f in LP.fichas(s))


# ------------------------------------------------------------------ o material (puro)
def pecas(edl: dict, palavras_por_fonte: dict | None) -> list[dict]:
    """As peças de voz em ordem, cada uma com as palavras da legenda que tocam nela: {"id", "fonte", "texto", "palavras":
    [{"k": índice em legendas.palavras, "texto", "conf", "s": tempo da fonte}]}. Peça sem palavra de legenda fica de fora."""
    por_voz: dict[str, list] = {}
    for it in LP.mapear(edl, palavras_por_fonte or {}):
        if it.get("voz") is None:
            continue
        s = it.get("s_par", it.get("s"))
        por_voz.setdefault(it["voz"], []).append({"k": it["i"], "texto": it["texto"], "conf": it.get("conf"),
                                                  "s": None if s is None else round(float(s), 3)})
    out = []
    for v in sorted(edl.get("voz") or [], key=lambda v: float(v["t0"])):
        ws = por_voz.get(v.get("id"))
        if ws:
            out.append({"id": str(v.get("id")), "fonte": v.get("fonte"), "texto": str(v.get("texto") or ""), "palavras": ws})
    return out


def _textos_de_tela(edl: dict) -> list[str]:
    out = []
    for m in edl.get("motion") or []:
        pr = m.get("props") if isinstance(m, dict) and isinstance(m.get("props"), dict) else {}
        for x in pr.values():
            if isinstance(x, str) and re.search(r"[A-Za-zÀ-ú]", x) and not x.startswith(("#", "http", "saidas/", "projetos/")):
                t = " ".join(x.split())
                if t and t not in out:
                    out.append(t)
            elif isinstance(x, list):
                for y in x:
                    if isinstance(y, str) and re.search(r"[A-Za-zÀ-ú]", y):
                        t = " ".join(y.split())
                        if t and t not in out:
                            out.append(t)
    return out


def contexto_do_edl(edl: dict, pedido=None, extra=()) -> dict:
    """O contexto que o cérebro lê e que as guardas aceitam como grafia certa: marca do cliente, nomes do projeto (os que o
    resolvedor gravou, a marca, os da casa ficam de fora do texto para não inchar), textos de tela da direção e o pedido do dono."""
    origem = edl.get("origem") or {}
    marca = origem.get("marca") if isinstance(origem.get("marca"), dict) else {}
    nomes = [str(x) for x in origem.get("legenda_nomes") or [] if str(x).strip()]
    nomes += [str(x) for x in extra or () if str(x).strip()]
    ped = pedido.get("texto") if isinstance(pedido, dict) else pedido
    return {"marca": str((marca or {}).get("nome") or ""), "nomes": sorted(set(nomes)),
            "tela": _textos_de_tela(edl), "pedido": " ".join(str(ped or "").split())[:CONTEXTO_MAX]}


def nomes_do_contexto(edl: dict, contexto: dict) -> set[str]:
    """Fichas que a revisão pode escrever por virem do projeto ou do contexto (régua de `nomes_do_projeto` + tela + pedido)."""
    out = LP.nomes_do_projeto(edl)
    for k in ("marca",):
        out |= set(LP.fichas(contexto.get(k) or ""))
    for x in contexto.get("nomes") or []:
        out |= set(LP.fichas(x))
    for x in contexto.get("tela") or []:
        out |= set(LP.fichas(x))
    out |= set(LP.fichas(contexto.get("pedido") or ""))
    return out


def material(ps: list[dict], contexto: dict) -> str:
    def conf(c):
        return "" if c is None else f"({float(c):.2f})".replace(".", ",")
    linhas = ["CONTEXTO"]
    if contexto.get("marca"):
        linhas.append(f"Cliente/marca: {contexto['marca']}")
    if contexto.get("nomes"):
        linhas.append("Nomes do projeto (grafia certa): " + ", ".join(contexto["nomes"])[:CONTEXTO_MAX])
    if contexto.get("tela"):
        linhas.append("Textos de tela da direção: " + " | ".join(contexto["tela"])[:CONTEXTO_MAX])
    if contexto.get("pedido"):
        linhas.append(f"Pedido do dono: {contexto['pedido']}")
    linhas += ["", "FALAS (peça: palavras numeradas; entre parênteses, a confiança da transcrição, que pode estar errada)"]
    for p in ps:
        linhas.append(f"{p['id']}: " + " ".join(f"{i}:{w['texto']}{conf(w['conf'])}" for i, w in enumerate(p["palavras"])))
    return "\n".join(linhas)


def chave(ps: list[dict], contexto: dict) -> str:
    """Hash das frases (fonte + palavras, sem o id da peça nem o tempo) e do contexto: as mesmas falas reaproveitam a resposta."""
    corpo = {"v": VERSAO_PROMPT, "ctx": contexto,
             "falas": [[p.get("fonte"), [w["texto"] for w in p["palavras"]]] for p in ps]}
    return hashlib.sha256(json.dumps(corpo, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32]


# ------------------------------------------------------------------ as guardas (puras)
def julgar_troca(de_atual: str, de: str, para: str, *, lex: dict | None, nomes: set) -> str | None:
    """None se a troca passa; senão o motivo da recusa."""
    if _nucleo(de).casefold() != _nucleo(de_atual).casefold():
        return f"«{de}» não é a palavra daquele lugar («{de_atual}»)"
    if _tem_numero(de_atual) or _tem_numero(para):
        return "número, preço ou medida não se toca"
    if para == "":
        return None
    fs = LP.fichas(para)
    if not fs:
        return "palavra nova sem letra"
    if len(fs) > 1 and not all(f in nomes for f in fs):
        return "troca de uma palavra por várias (só nome do projeto escrito assim)"
    if SequenceMatcher(None, " ".join(fs), _sem_acento(de_atual), autojunk=False).ratio() < PARECIDA_MIN:
        return f"«{para}» não soa como «{de_atual}»"
    falta = [f for f in fs if f not in LP.COMUNS and f not in FALA_LOJA and f not in nomes and not LP.ouvida_com_certeza(f, lex)]
    if falta:
        return f"«{para}» não é palavra comum, nem nome do projeto ou do contexto, nem foi ouvida com certeza em outro ponto"
    return None


def validar_trocas(trocas, ps: list[dict], *, lex: dict | None, nomes: set) -> tuple[list[dict], list[dict], str | None]:
    """-> (aceitas [{"n", "i", "k", "de", "para"}], recusadas [{..., "motivo"}], descarte). `n` é a ordem da peça em `ps` (o cache
    guarda a ordem, não o id). `descarte` != None: a resposta inteira não vale (mais de 20% das palavras)."""
    total = sum(len(p["palavras"]) for p in ps)
    props = [t for t in trocas or [] if isinstance(t, dict)]
    teto = max(1, int(TETO_FRACAO * total))
    if len(props) > teto:
        return [], [], f"a resposta mexia em {len(props)} de {total} palavras (mais de {int(TETO_FRACAO * 100)}%)"
    aceitas, recusadas, vistas = [], [], set()
    for t in props:
        n = t.get("n")
        if n is None:
            n = next((k for k, p in enumerate(ps) if p["id"] == str(t.get("peca"))), None)
        try:
            i = int(t.get("i"))
        except (TypeError, ValueError):
            i = -1
        de, para = str(t.get("de") or ""), ("" if t.get("para") is None else str(t.get("para")).strip())
        item = {"n": n, "i": i, "de": de, "para": para}
        if n is None or not 0 <= int(n) < len(ps) or not 0 <= i < len(ps[int(n)]["palavras"]):
            recusadas.append({**item, "motivo": "peça ou índice que não existe"})
            continue
        if (n, i) in vistas:
            continue
        w = ps[int(n)]["palavras"][i]
        if para and _nucleo(para) == _nucleo(w["texto"]):
            continue                                            # troca que não troca nada
        motivo = julgar_troca(w["texto"], de, para, lex=lex, nomes=nomes)
        if motivo:
            recusadas.append({**item, "motivo": motivo})
            continue
        vistas.add((n, i))
        aceitas.append({**item, "k": w["k"]})
    # tirar nunca deixa uma peça sem legenda: se todas as palavras de uma peça sairiam, nenhuma tirada daquela peça vale
    for n in {a["n"] for a in aceitas if a["para"] == ""}:
        tiradas = [a for a in aceitas if a["n"] == n and a["para"] == ""]
        if len(tiradas) >= len(ps[int(n)]["palavras"]):
            for a in tiradas:
                aceitas.remove(a)
                recusadas.append({**a, "motivo": "tirar deixaria a peça sem legenda"})
    return aceitas, recusadas, None


def _com_pontuacao(antiga: str, nova: str) -> str:
    """A pontuação que fechava a palavra antiga fecha a nova («Iperio,» -> «Império,»)."""
    fim = re.search(r"[.,!?;:…]+$", str(antiga).strip())
    return nova + fim.group(0) if fim and not re.search(r"[.,!?;:…]$", nova) else nova


def aplicar(edl: dict, aceitas: list[dict], ps: list[dict]) -> list[dict]:
    """NO LUGAR: troca o texto (tempo e destaque ficam) ou tira a palavra. -> registro [{t, de, para, fonte, s}]."""
    pal = (edl.get("legendas") or {}).get("palavras")
    if not isinstance(pal, list) or not aceitas:
        return []
    reg, tirar = [], set()
    for a in sorted(aceitas, key=lambda a: a["k"]):
        k = a["k"]
        if not 0 <= k < len(pal):
            continue
        w = pal[k]
        p = ps[int(a["n"])]
        s = p["palavras"][a["i"]].get("s")
        antiga = str(w[2])
        if a["para"] == "":
            tirar.add(k)
            nova = ""
        else:
            nova = _com_pontuacao(antiga, a["para"])
            pal[k] = [w[0], w[1], nova] + list(w[3:])
        reg.append({"t": round(float(w[0]), 3), "de": antiga, "para": nova, "fonte": p.get("fonte"),
                    "s": None if s is None else round(float(s), 3)})
    if tirar:
        from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
        edl["legendas"]["palavras"] = sem_palavras(pal, tirar)
    return reg


def frase_de_risco(r: dict) -> str:
    if r["para"] == "":
        return f"legenda: «{r['de']}» saiu (revisão do texto: palavra sem sentido na frase)"
    return f"legenda: «{_nucleo(r['de'])}» virou «{_nucleo(r['para'])}» (revisão do texto)"


def _anotar(edl: dict, reg: list[dict]) -> None:
    origem = edl.setdefault("origem", {})
    ant = [x for x in origem.get("legenda_revisao") or [] if isinstance(x, dict)]
    origem["legenda_revisao"] = ant + reg
    riscos = edl.setdefault("qa", {}).setdefault("riscos", [])
    riscos += [f for f in (frase_de_risco(r) for r in reg) if f not in riscos]


def _avisar(edl: dict, msg: str) -> None:
    av = edl.setdefault("origem", {}).setdefault("avisos", [])
    if msg not in av:
        av.append(msg)


# ------------------------------------------------------------------ o passo
def _ler_cache(pasta, k: str):
    if pasta is None:
        return None
    try:
        return json.loads((pathlib.Path(pasta) / f"{k}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _gravar_cache(pasta, k: str, dado: dict) -> None:
    if pasta is None:
        return
    try:
        arq = pathlib.Path(pasta) / f"{k}.json"
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(dado, ensure_ascii=False), encoding="utf-8")
        tmp.replace(arq)
    except OSError as e:
        log.warning("revisão da legenda: o cache não gravou (%s)", e)


def revisar(edl: dict, palavras_por_fonte: dict | None, *, perguntar, contexto: dict | None = None, cache_dir=None) -> dict:
    """O passo puro (com `perguntar(instr, texto, esquema) -> dict` injetável). Mexe no EDL NO LUGAR. Nunca levanta.
    -> {"estado": revisada|sem_mudanca|sem_legenda|falhou|descartada, "trocas", "recusadas", "do_cache", "aviso"}."""
    rel = {"estado": "sem_mudanca", "trocas": [], "recusadas": [], "do_cache": False, "aviso": None}
    try:
        ps = pecas(edl, palavras_por_fonte)
        if not ps:
            rel["estado"] = "sem_legenda"
            return rel
        contexto = contexto if contexto is not None else contexto_do_edl(edl)
        k = chave(ps, contexto)
        guardada = _ler_cache(cache_dir, k)
        if isinstance(guardada, dict) and isinstance(guardada.get("trocas"), list):
            trocas, rel["do_cache"] = guardada["trocas"], True
        else:
            if perguntar is None:
                rel["estado"] = "sem_mudanca"
                return rel
            try:
                r = perguntar(INSTRUCAO, material(ps, contexto), ESQUEMA)
            except Exception as e:  # noqa: BLE001 - o cérebro que falha nunca derruba o filme
                rel.update(estado="falhou", aviso=f"revisão da legenda pelo cérebro não rodou ({type(e).__name__}: {str(e)[:160]}); "
                                                  f"a legenda ficou como a transcrição deu")
                _avisar(edl, rel["aviso"])
                return rel
            if not isinstance(r, dict) or not isinstance(r.get("trocas"), list):
                rel.update(estado="falhou", aviso="revisão da legenda: o cérebro respondeu fora do contrato; a legenda ficou como a "
                                                  "transcrição deu")
                _avisar(edl, rel["aviso"])
                return rel
            # o cache guarda a ordem da peça (n), não o id: a versão seguinte pode renumerar as peças com as mesmas falas
            ids = {p["id"]: n for n, p in enumerate(ps)}
            trocas = [{**{kk: t.get(kk) for kk in ("i", "de", "para")}, "n": ids.get(str(t.get("peca")))}
                      for t in r["trocas"] if isinstance(t, dict)]
            _gravar_cache(cache_dir, k, {"trocas": trocas, "versao_prompt": VERSAO_PROMPT})
        lex = LP.corpus(palavras_por_fonte or {})
        aceitas, recusadas, descarte = validar_trocas(trocas, ps, lex=lex, nomes=nomes_do_contexto(edl, contexto))
        rel["recusadas"] = recusadas
        if descarte:
            rel.update(estado="descartada", aviso=f"revisão da legenda: {descarte}; resposta não confiável, descartada inteira "
                                                  f"(a legenda ficou como a transcrição deu)")
            _avisar(edl, rel["aviso"])
            return rel
        reg = aplicar(edl, aceitas, ps)
        if reg:
            _anotar(edl, reg)
            rel.update(estado="revisada", trocas=reg)
        return rel
    except Exception as e:  # noqa: BLE001 - qualquer falha aqui deixa a legenda como estava
        log.warning("revisão da legenda falhou: %s", e)
        rel.update(estado="falhou", aviso=f"revisão da legenda não rodou ({type(e).__name__}: {str(e)[:160]})")
        try:
            _avisar(edl, rel["aviso"])
        except Exception:  # noqa: BLE001, S110
            pass
        return rel


def _perguntador(ctx, cerebro=None, versao: str | None = None):
    """O cérebro em uso (`cerebro` de quem chama, ou `provedor("cerebro")`), com o gasto no livro. None sem cérebro de verdade."""
    from motor.cerebro import gastos
    from motor.provedores import provedor
    cer = cerebro
    if cer is None:
        try:
            cer = provedor("cerebro", ctx.cfg)
        except Exception as e:  # noqa: BLE001
            log.warning("revisão da legenda sem cérebro: %s", e)
            return None
    if getattr(cer, "nome", "") in ("fixture", "sessao") or not hasattr(cer, "leve"):
        return None
    p = getattr(ctx, "projeto", None)

    def no_livro(uso, marca=""):
        gastos.registrar(ctx.cfg, "legenda_revisao", uso or {}, projeto=p, versao=versao,
                         servico="google" if getattr(cer, "nome", "") == "gemini" else "anthropic",
                         ref=f"saidas/{p}/{versao or '?'}/edl.json#legenda_revisao{marca}")

    def perguntar(instr, texto, esquema):
        try:
            r, uso = cer.leve(tarefa=instr, texto=texto, esquema=esquema)
        except Exception as e:
            if isinstance(getattr(e, "uso_pago", None), dict):      # 21/12 (revisão): a chamada cobrada que estourou entra no livro
                no_livro(e.uso_pago, "-perdida")
            raise
        no_livro(uso)
        return r
    return perguntar


def herdar(edl: dict, edl_ant: dict | None, palavras_por_fonte: dict | None) -> list[dict]:
    """As trocas que a revisão fez na versão de origem (`edl_ant.origem.legenda_revisao`) valem na versão nova que repete as
    mesmas falas sem perguntar ao cérebro (troca de música: custo zero). Casa por fonte, tempo da fonte e palavra. NO LUGAR."""
    regs = [r for r in ((edl_ant or {}).get("origem") or {}).get("legenda_revisao") or [] if isinstance(r, dict) and r.get("s") is not None]
    pal = (edl.get("legendas") or {}).get("palavras")
    if not regs or not isinstance(pal, list):
        return []
    mp = [it for it in LP.mapear(edl, palavras_por_fonte or {}) if it.get("voz") is not None]
    por_voz: dict = {}
    for it in mp:
        por_voz.setdefault(it["voz"], []).append(it)
    feitas: dict[int, tuple[dict, dict]] = {}
    for it in mp:
        a = it.get("s_par", it["s"]) - REAPLICAR_FOLGA_S
        b = it.get("e_par", it["s"]) + REAPLICAR_FOLGA_S
        r = next((r for r in regs if r.get("fonte") == it["fonte"] and a <= float(r["s"]) <= b
                  and LP.fichas(r.get("de")) == LP.fichas(it["texto"])), None)
        if r is not None:
            feitas[it["i"]] = (it, r)
    for vid, its in por_voz.items():                          # tirar nunca esvazia a peça
        if all(it["i"] in feitas and not feitas[it["i"]][1].get("para") for it in its):
            for it in its:
                feitas.pop(it["i"], None)
    reg, tirar = [], set()
    for k, (it, r) in sorted(feitas.items()):
        w = pal[k]
        nova = _com_pontuacao(w[2], _nucleo(r["para"])) if r.get("para") else ""
        if nova:
            pal[k] = [w[0], w[1], nova] + list(w[3:])
        else:
            tirar.add(k)
        reg.append({"t": round(float(w[0]), 3), "de": str(w[2]), "para": nova, "fonte": it["fonte"], "s": r["s"]})
    if tirar:
        from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
        edl["legendas"]["palavras"] = sem_palavras(pal, tirar)
    if reg:
        _anotar(edl, reg)
    return reg


def no_edl(ctx, edl: dict, *, fontes=None, palavras_por_fonte: dict | None = None, pedido=None, cerebro=None,
           versao: str | None = None, edl_ant: dict | None = None) -> dict:
    """O passo dentro da direção: lê as palavras das fontes, pergunta ao cérebro (ou ao cache) e corrige a legenda NO LUGAR.
    `cerebro=False`: não pergunta (só o cache e o que `edl_ant` já revisou; a troca de música não chama cérebro nenhum).
    Nunca levanta; desligado com EDITOR_LEGENDA_REVISAO=0."""
    if not ligada():
        return {"estado": "desligada", "trocas": []}
    try:
        if palavras_por_fonte is None:
            fts = fontes() if callable(fontes) else fontes        # `fontes` pode vir preguiçoso: montado só aqui, dentro da guarda
            palavras_por_fonte = LP.palavras_das_fontes(edl, fts) if fts is not None else {}
        dados = getattr(getattr(ctx, "cfg", None), "dados", None)
        cache = pathlib.Path(dados) / "cache" / "legenda_revisao" if dados else None
        ctxto = contexto_do_edl(edl, pedido)
        ps = pecas(edl, palavras_por_fonte)
        if not ps:
            return {"estado": "sem_legenda", "trocas": []}
        if cerebro is not False and callable(fontes):           # 22/12: o Gemini já OUVIU estas gravações: quem só lê não mexe mais
            from motor.etapas import legenda_ouvido as LO
            usadas = {v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}
            if usadas and usadas <= {f for f, o in LO.ouvidos(edl, fontes()).items() if not o.get("falhas")}:
                cerebro = False
        sem_pergunta = cerebro is False or _ler_cache(cache, chave(ps, ctxto)) is not None
        perguntar = None if sem_pergunta else _perguntador(ctx, cerebro, versao)
        rel = revisar(edl, palavras_por_fonte, perguntar=perguntar, contexto=ctxto, cache_dir=cache)
        if edl_ant is not None:
            herdadas = herdar(edl, edl_ant, palavras_por_fonte)
            if herdadas:
                rel = {**rel, "estado": "revisada", "trocas": list(rel.get("trocas") or []) + herdadas}
        return rel
    except Exception as e:  # noqa: BLE001 - a revisão nunca derruba o filme
        log.warning("revisão da legenda falhou: %s", e)
        _avisar(edl, f"revisão da legenda não rodou ({type(e).__name__}: {str(e)[:160]})")
        return {"estado": "falhou", "trocas": []}


# ------------------------------------------------------------------ o conserto refaz a legenda: a troca vale de novo
def reaplicar(edl: dict, fonte, w) -> str | None:
    """Palavra da fonte `w` ([s, e, texto, ...], tempo da fonte) que a legenda vai receber de novo: se a revisão já trocou essa
    palavra (mesma fonte, mesmo tempo da fonte, mesmo texto), devolve a palavra revisada ("" = sai). None = fica como veio."""
    try:
        a, b, txt = float(w[0]), float(w[1]), LP.fichas(w[2])
    except (TypeError, ValueError, IndexError):
        return None
    for r in (edl.get("origem") or {}).get("legenda_revisao") or []:
        if not isinstance(r, dict) or r.get("fonte") != fonte or r.get("s") is None:
            continue
        if a - REAPLICAR_FOLGA_S <= float(r["s"]) <= b + REAPLICAR_FOLGA_S and LP.fichas(r.get("de")) == txt:
            return _nucleo(r.get("para")) if r.get("para") else ""
    return None
