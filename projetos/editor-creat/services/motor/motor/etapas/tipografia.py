"""TIPOGRAFIA do filme (22/12/2026): o assunto do filme e o par tipográfico (título + apoio + preço).

Por quê (o filme do açougue): a legenda saiu com um estilo «de academia», porque o sorteio olhava só personalidade e clima, e o
texto de tela era sempre Anton, do gancho ao preço. Agora:
- `assuntos_do_filme` lê o pedido, o cliente e a direção e diz do que o filme fala (biblioteca.ASSUNTOS). O sorteio da legenda
  (biblioteca.escolher_do_acervo) e o do par usam a mesma lista: o que diz não servir a um assunto do filme nunca entra;
- o PAR (packages/kit/estilos/pares/pares.json) dá uma família a cada função do texto dentro do mesmo filme: o título e a palavra
  de emoção, o nome do produto e o preço. Fica na direção (`tipografia.par`) e no EDL (`tipografia`), e cada camada leva o corte
  em `props.fonte`: a medida de caixa (montagem/texto_caixas) e o kit leem o mesmo campo.
Sem o campo na direção, o EDL não ganha nada e o filme sai como sempre. Funções puras; nada aqui derruba a direção.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from motor import config
from motor.biblioteca import ASSUNTOS, _sem_acento, _sorteio

PARES = config.KIT / "estilos" / "pares" / "pares.json"
CHEIAS = {  # radical da palavra (sem acento) -> assuntos. Radical inteiro no começo da palavra: "treino" pega "treinos"
    "varejo": ("supermercado", "mercado", "mercearia", "mercadinho", "atacad", "atacarejo", "loja", "oferta", "promoc", "desconto", "preco",
               "encarte", "feirao", "liquida", "varejo", "estoque", "vitrine", "moveis", "roupa", "calcado", "otica", "joalheria", "farmacia",
               "papelaria", "black friday", "compre", "parcel"),
    "comida": ("acougue", "acougueiro", "carne", "churrasc", "picanha", "brasa", "parrilla", "peru", "frango", "peixe", "padaria", "pao",
               "bolo", "doce", "docer", "confeit", "restaurante", "lanch", "hamburg", "pizza", "marmita", "delivery", "cardapio", "comida",
               "receita", "cozinha", "tempero", "hortifruti", "fruta", "verdura", "cafe", "cafeteria", "sorvete", "acai", "bebida",
               "cerveja", "vinho", "ceia", "boteco", "petisco", "chef", "biscoito", "salgad", "supermercado"),
    "festa": ("festa", "aniversario", "casamento", "formatura", "show", "carnaval", "sao joao", "forro", "reveillon", "balada", "inaugurac",
              "infantil", "crianca", "brinquedo", "parque", "evento"),
    "esporte": ("academia", "treino", "musculac", "crossfit", "corrida", "maratona", "futebol", "campeonato", "atleta", "luta", "jiu", "boxe",
                "esporte", "esportiv", "fitness", "personal trainer", "pilates", "volei", "natacao", "ciclis"),
    "servico": ("clinica", "dentista", "odonto", "medic", "consultorio", "estetica", "salao", "barbearia", "oficina", "mecanica", "advoga",
                "contab", "imobiliaria", "corretor", "escola", "curso", "pet shop", "veterinar", "assistencia", "agendamento", "agende",
                "consultoria", "servico", "aplicativo", "software", "site"),
    "institucional": ("institucional", "empresa", "comunicado", "nota oficial", "prefeitura", "sindicato", "cooperativa", "missao", "quem somos",
                      "equipe", "fabrica", "industria", "certificac", "premio"),
    "emocional": ("homenagem", "historia de", "depoimento", "saudade", "emocion", "gratidao", "agradec", "mae", "pai", "avo", "luto",
                  "superac", "sonho"),
    "bastidor": ("bastidor", "making of", "dia a dia", "daily", "vlog", "rotina", "por tras", "montagem do", "gravacao", "processo"),
}
TIPO_ASSUNTO = {"anuncio": ("varejo", 1.0), "empresa": ("institucional", 2.0), "depoimento": ("emocional", 2.0), "bastidor": ("bastidor", 3.0),
                "daily_vlog": ("bastidor", 3.0), "evento": ("festa", 0.5)}       # «evento» cobre feira de negócios: peso baixo
AMBIENTE_ASSUNTO = {"loja": ("varejo", 1.0), "academia": ("esporte", 4.0), "palco": ("festa", 1.0)}
# cliente conhecido cujo nome não diz o ramo (entregas_r2.slug). Os outros saem das palavras do nome («Padaria do Zé»)
CLIENTE_ASSUNTO = {"super-kal": ("varejo", "comida"), "supermercado-super-kal": ("varejo", "comida"), "maryna-biscoitos": ("comida", "varejo")}
FORTE = 0.45                 # assunto com pelo menos 45% dos pontos do principal também manda no filtro
PESOS = {"cliente": 4.0, "pedido": 2.0, "direcao": 1.0}


def _pontos(txt: str, peso: float, soma: dict) -> None:
    t = " " + re.sub(r"[^a-z0-9$%]+", " ", _sem_acento(txt or "").lower()) + " "
    for assunto, radicais in CHEIAS.items():
        # palavra diferente conta uma vez: «carne, carne, carne» não vale mais que «carne, brasa»
        n = sum(1 for r in radicais if f" {r}" in t and (len(r) > 4 or f" {r} " in t or f" {r}s " in t))
        if n:
            soma[assunto] = soma.get(assunto, 0.0) + peso * min(n, 4)


def _texto_da_direcao(d: dict | None) -> str:
    """O que a direção põe na tela e o conceito dela (nunca os nomes de campo): gancho, textos de tela, produtos, fecho."""
    if not isinstance(d, dict):
        return ""
    out: list[str] = [str(d.get("conceito") or "")]

    def anda(v):
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                anda(x)
        elif isinstance(v, list):
            for x in v:
                anda(x)
    anda(d.get("gancho"))
    for b in d.get("blocos") or []:
        if isinstance(b, dict):
            for k in ("texto_tela", "produtos", "tese", "palavra_tela", "cores"):
                anda(b.get(k))
    anda((d.get("fecho") or {}).get("cta") if isinstance(d.get("fecho"), dict) else None)
    return " ".join(out)


def assuntos_do_filme(pedido: dict | None, *, cliente: str | None = None, nome_projeto: str | None = None, direcao: dict | None = None) -> list[str]:
    """Os assuntos do filme, do principal para o secundário ([] = não deu para saber). O cliente pesa mais que o pedido, que pesa
    mais que o texto da direção. Só entra assunto com pelo menos FORTE dos pontos do primeiro: «Natal» num pedido de açougue não
    vira filme de festa."""
    p = pedido if isinstance(pedido, dict) else {}
    soma: dict[str, float] = {}
    nome = " ".join(str(x or "") for x in (cliente, p.get("cliente")))
    slug = re.sub(r"[^a-z0-9]+", "-", _sem_acento(nome).lower()).strip("-")
    for chave, ass in CLIENTE_ASSUNTO.items():
        if chave in slug:
            for k, a in enumerate(ass):
                soma[a] = soma.get(a, 0.0) + PESOS["cliente"] - k * 0.5
            break
    _pontos(nome, PESOS["cliente"], soma)
    _pontos(" ".join(str(p.get(k) or "") for k in ("texto", "transcricao", "obrigatorio")) + " " + str(nome_projeto or ""), PESOS["pedido"], soma)
    _pontos(_texto_da_direcao(direcao), PESOS["direcao"], soma)
    for tabela, valor in ((TIPO_ASSUNTO, p.get("tipo_video")), (AMBIENTE_ASSUNTO, p.get("ambiente"))):
        if valor in tabela:
            a, peso = tabela[valor]
            soma[a] = soma.get(a, 0.0) + peso
    if not soma:
        return []
    topo = max(soma.values())
    return sorted((a for a, v in soma.items() if v >= FORTE * topo), key=lambda a: (-soma[a], ASSUNTOS.index(a)))


# ---------------------------------------------------------------- par tipográfico
@lru_cache(maxsize=1)
def pares() -> dict[str, dict]:
    """{id: {nome, titulo, apoio, preco, serve, nao_serve, motivo}} do kit, só os que têm os três cortes; {} sem o arquivo."""
    from motor.etapas.montagem.texto_caixas import cortes
    try:
        d = json.loads(PARES.read_text(encoding="utf-8")).get("pares") or {}
    except (OSError, ValueError):
        return {}
    tem = cortes()
    return {k: v for k, v in d.items() if all(v.get(f) in tem for f in ("titulo", "apoio", "preco"))}


def escolher_par(assuntos, *, evitar=(), semente: str = "", pedido: str | None = None) -> tuple[str | None, str]:
    """(id do par, motivo). `pedido`: o par que a direção escolheu (vale se existe e serve ao assunto). Senão, sorteio entre os que
    servem ao assunto principal, fora do que os últimos filmes usaram; a mesma `semente` dá sempre o mesmo par."""
    todos = pares()
    ass = [a for a in assuntos or () if a in ASSUNTOS]
    ok = {k: v for k, v in todos.items() if not set(v.get("nao_serve") or []) & set(ass)}
    if pedido and pedido in todos:
        if pedido in ok:
            return pedido, ""
        aviso = f"o par tipográfico «{pedido}» não serve para {', '.join(ass)}"
    else:
        aviso = f"o par tipográfico «{str(pedido)[:40]}» não existe no kit" if pedido else ""
    if not ass and not pedido:
        return None, ""                                    # sem assunto claro o filme fica com a tipografia de sempre
    cands = [k for k, v in ok.items() if ass and ass[0] in v["serve"]] or [k for k, v in ok.items() if set(ass) & set(v["serve"])]
    if not cands:
        return None, aviso
    livres = [k for k in cands if k not in set(evitar or ())] or cands
    esc = min(livres, key=lambda k: (_sorteio(f"{semente}|par", k), k))
    return esc, f"{aviso}; entrou «{esc}»" if aviso else ""


_PEDIU_LETRA = re.compile(r"\b(?:letras?|fontes?|tipografias?|letreiros?)\b")


def pediu_letra(texto) -> bool:
    """O dono falou da letra na correção («troca essa fonte», «letra mais grossa»): só aí o par do filme muda."""
    return bool(_PEDIU_LETRA.search(_sem_acento(str(texto or "")).lower()))


def par_na_direcao(d: dict, assuntos, *, evitar=(), semente: str = "", anterior: dict | None = None, mudar: bool = False) -> list[str]:
    """Grava `d.tipografia.par` numa direção NOVA e devolve os avisos. Correção de um filme (`anterior`: a direção dele, {} quando ela
    não existe mais) herda o que ele tinha, mesmo que o diretor escreva outro par: com par, o mesmo; sem par, continua sem. O filme só
    troca de letra quando o dono falou de letra (`mudar`)."""
    if not isinstance(d, dict):
        return []
    t = d.get("tipografia") if isinstance(d.get("tipografia"), dict) else {}
    if isinstance(anterior, dict):
        velho = anterior.get("tipografia")
        velho_par = velho.get("par") if isinstance(velho, dict) else None
        if not mudar:
            if velho_par:
                d["tipografia"] = dict(velho)
            else:
                d.pop("tipografia", None)
            return []
        evitar = [*(evitar or ()), *([velho_par] if velho_par else [])]
    esc, aviso = escolher_par(assuntos, evitar=evitar, semente=semente, pedido=t.get("par"))
    if esc:
        d["tipografia"] = {"par": esc}
    else:
        d.pop("tipografia", None)
    return [aviso] if aviso else []


_PRECO = re.compile(r"R\s?\$|\d+\s?%|\d+[.,]\d{2}(?!\d)|\b\d+\s?(?:reais|x de)\b", re.I)


def papel(modelo: str, props: dict) -> str | None:
    """A função do texto de uma camada: "preco", "apoio" (nome de produto, rótulo) ou "titulo" (gancho, palavra de emoção)."""
    if modelo == "gancho":
        return "titulo"
    if modelo in ("rotulo", "palavra_tela", "palavra_cores"):
        if _PRECO.search(str(props.get("titulo") if modelo == "rotulo" else props.get("texto") or "")):
            return "preco"
        return "apoio" if modelo == "rotulo" else "titulo"
    return None


def aplicar_no_edl(d: dict, edl: dict) -> list[str]:
    """O par da direção no EDL (no lugar): `edl.tipografia` e o corte de cada camada de texto em `props.fonte`. Camada que já traz
    `fonte` fica com a dela. Direção sem `tipografia`: o EDL não muda um byte. Devolve os avisos."""
    t = d.get("tipografia") if isinstance(d, dict) else None
    pid = t.get("par") if isinstance(t, dict) else None
    if not pid or not isinstance(edl, dict):
        return []
    par = pares().get(str(pid))
    if par is None:
        aviso = f"o par tipográfico «{str(pid)[:40]}» não existe no kit; ficou a letra de sempre"
        av = edl.setdefault("origem", {}).setdefault("avisos", [])
        if aviso not in av:
            av.append(aviso)
        return [aviso]
    for m in edl.get("motion") or []:
        props = m.get("props")
        fn = papel(str(m.get("modelo") or ""), props) if isinstance(props, dict) else None
        if fn is None or props.get("fonte"):
            continue
        props["fonte"] = par[fn]
        if m["modelo"] == "rotulo" and props.get("sub"):
            props.setdefault("fonteApoio", par["apoio"])
    edl["tipografia"] = {"par": str(pid), **{k: par[k] for k in ("titulo", "apoio", "preco")}}
    return []


def texto_para_prompt() -> str:
    """Uma linha para a caixa de ferramentas do diretor: os pares e em que assunto cada um serve."""
    ps = pares()
    if not ps:
        return ""
    return ("Par tipográfico (título, apoio e preço em famílias diferentes), `tipografia` = {\"par\"}; sem ele o editor escolhe pelo assunto: "
            + "; ".join(f"{k} ({', '.join(v['serve'][:2])})" for k, v in ps.items()) + ".")
