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


# ---------------------------------------------------------------- 23/12: UMA LETRA NO FILME
# O açougue aprovado à mão e o do editor, medidos lado a lado: lá, uma letra gorda só (legenda, pergunta e resposta da piada, título), a
# maiúscula com 59 px e a palavra que vende com 70, contorno azul-escuro de 9 a 10 px para fora, amarelo vivo e azul-claro em quem fala de
# trás da câmera. Aqui, a legenda na Inter com 3 px de contorno (some na parede branca), a palavra em mostarda, o título noutra família e
# o rótulo numa terceira. O estilo certo já estava no acervo; ninguém garantia que o filme saísse com ele, nem que o resto o seguisse.
# Aqui a letra é decidida UMA vez, no começo da montagem, e escrita no EDL: quem desenha, mede e confere lê o mesmo lugar.
VAREJO_FORTE = {"id": "varejo-forte", "fonte": "lilita", "cor": "#FFFFFF", "corChave": "#FDBD02", "corContorno": "#10223E", "corVoz2": "#BCE2FF",
                "corAuge": "#D61E28"}
# como a legenda de encarte é escrita, qualquer que seja a fonte dela: palavra por palavra, linha reta, a que vende maior e em cor
ENCARTE_MAIUSCULA, ENCARTE_ESCALA = 60, 1.18                 # px da maiúscula comum; quanto a palavra que vende cresce
ENCARTE = {"reta": True, "caixa": "alta", "sombra": "suave", "vao": 0.46, "entrelinha": 1.4, "largura": 0.8, "porPagina": 5, "escalaCor": ENCARTE_ESCALA}
CONTORNO_FORA = 9.5                                         # px do contorno para fora da letra comum no encarte...
CONTORNO_MIN_FORA = 6.0                                     # ... e o mínimo em qualquer filme (a letra de antes tinha 3)
CLASSES_DE_ENCARTE = ("arredondada", "cartaz", "impacto")
SEM_ENCARTE = ("treino_energia", "tech_preciso", "vlog_leve")      # e as sérias (elementos.SERIAS): cada uma com a letra dela
# a mesma fonte que o modelo do kit usa quando o estilo não traz fonte, agora como corte (só assim o contorno e a medida dela mudam)
FONTE_DO_MODELO = {"legenda_cinetica": "inter_black", "legenda": "anton", "legenda_adesivo": "lilita", "legenda_cinema": "outfit"}      # (a de cinema era a Inter fina)
CORPO_DO_MODELO = {"legenda_cinetica": 92, "legenda": 94, "legenda_adesivo": 94, "legenda_cinema": 66}
TITULO_ENCARTE = 1.15                                      # a letra de encarte é estreita: o título cresce sem ficar mais largo que o de antes
PRETO = "#0B0D12"
AMARELO_VIVO, MOSTARDA = "#FFC629", (None, "", "ambar", "vermelho", "dourado", "#F5B84D")      # o âmbar de antes, lavado no branco


def _fala(edl: dict) -> str:
    return " ".join(str(w[2]) for w in (edl.get("legendas") or {}).get("palavras") or [] if len(w) > 2)


def assuntos_do_edl(edl: dict) -> list[str]:
    """`assuntos_do_filme` com o que o EDL sabe: a marca da peça, a fala, o conceito e o que está escrito na tela."""
    o = edl.get("origem") or {}
    marca = o.get("marca") if isinstance(o.get("marca"), dict) else {}
    tela = [str(v) for m in edl.get("motion") or [] if isinstance(m, dict) for v in (m.get("props") or {}).values() if isinstance(v, (str, list))]
    return assuntos_do_filme({"transcricao": _fala(edl)}, cliente=f"{marca.get('nome') or ''} {marca.get('slug') or ''}" if marca.get("dona") == "cliente" else "",
                             direcao={"conceito": f"{o.get('conceito') or ''} {' '.join(tela)}"})


def e_encarte(edl: dict) -> bool:
    """O filme vende produto (anúncio de varejo ou de comida)? Evento, depoimento e recado de empresa não ganham cara de encarte, nem quando
    o cliente é um supermercado."""
    from motor.etapas.elementos import SERIAS
    o = edl.get("origem") or {}
    ling = str((o.get("linguagem") or {}).get("id") or "")
    if ling in SERIAS + SEM_ENCARTE or not (ling == "oferta_varejo" or o.get("modelo") == "anuncio-produto"):
        return False
    return bool(set(assuntos_do_edl(edl)[:1]) & {"varejo", "comida"})


def _contorno_em(fora: float, corpo: float) -> float:
    return round(min(20.0, 2 * fora) / max(1.0, corpo), 3)


def letra_do_filme(edl: dict) -> dict | None:
    """{id, modelo, encarte, props: os do estilo de legenda, e as cores e o corte que os outros textos usam}; None = não há o que vestir
    (legenda de outro mundo: HyperFrames, camada pronta do formato, estilo escuro sobre claro)."""
    from motor.etapas.montagem import texto_caixas as TC
    lg = edl.get("legendas") or {}
    modelo = str(lg.get("modelo") or "legenda")
    if modelo not in FONTE_DO_MODELO:
        return None
    ac = lg.get("acervo") if isinstance(lg.get("acervo"), dict) else {}
    est = dict(ac.get("props") or {}) if ac.get("modelo") in (None, modelo) else {}
    cortes = TC.cortes()
    dono = (edl.get("origem") or {}).get("legenda_do_dono")                    # 30/12: a letra e o bloco do pedido dele valem mais que o encarte
    dono = dono if isinstance(dono, dict) else {}
    o_dono_pediu = bool(dono.get("fonte") or dono.get("reta"))
    pedida = (lg.get("estilo") or {}).get("cor") if (lg.get("estilo") or {}).get("cor_de") == "direcao" else None
    pedida = pedida.upper() if isinstance(pedida, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", pedida) else None      # a cor que o dono disse
    if e_encarte(edl) and not o_dono_pediu:
        # o estilo do acervo que já é de encarte (letra gorda, contorno próprio) fica, para dois clientes não saírem iguais
        forte = (cortes.get(est.get("fonte")) or {}).get("classe") in CLASSES_DE_ENCARTE and est.get("corContorno") and not est.get("fonteChave")
        base = {**VAREJO_FORTE, **({"id": ac.get("id"), **{k: est[k] for k in ("fonte", "cor", "corChave", "corContorno", "corVoz2", "corAuge") if est.get(k)}}
                                   if forte else {})}
        corpo = round(ENCARTE_MAIUSCULA / float(cortes[base["fonte"]]["maiuscula"]))
        props = {**ENCARTE, **{k: v for k, v in base.items() if k != "id"}, "tamanho": corpo, "contorno": _contorno_em(CONTORNO_FORA, corpo)}
        if pedida:
            props["corChave"] = pedida
        if dono.get("palavras"):
            from motor import legenda_pedida as LEG
            props["porPagina"] = LEG.por_pagina(dono, int(props.get("porPagina") or LEG.POR_PAGINA["legenda_cinetica"]))
        return {"id": base["id"], "modelo": "legenda_cinetica", "encarte": True, "props": props}
    fonte = est.get("fonte") if est.get("fonte") in cortes else FONTE_DO_MODELO[modelo]
    corpo = max(float(est.get("tamanho") or 0), 60.0) if est.get("tamanho") else float(CORPO_DO_MODELO[modelo])
    atual = float(est.get("contorno") or 0.0)
    props = {**est, "fonte": fonte, "corContorno": est.get("corContorno") or PRETO, "contorno": max(atual, _contorno_em(CONTORNO_MIN_FORA, corpo)),
             "corChave": pedida or (est["corChave"] if est.get("corChave") not in MOSTARDA else AMARELO_VIVO), "tamanho": round(corpo)}
    if modelo == "legenda_cinetica":
        props.update(reta=True, balanco=0, **({} if est.get("fonte") else {"caixa": "alta", "vao": 0.4, "entrelinha": 1.3, "espaco": "-0.02em"}))
    return {"id": str(ac.get("id") or f"{modelo}-forte"), "modelo": modelo, "encarte": False, "props": props}


def vestir(edl: dict) -> dict | None:
    """NO LUGAR: a letra do filme novo (`origem.cena_hoje`), escolhida uma vez e guardada em `origem.letra`; toda camada de texto usa a mesma.
    O filme que já foi encaixado sem ela não muda de letra: pode ter sido aprovado assim. -> a letra ou None."""
    o = edl.get("origem") or {}
    letra = o.get("letra") if isinstance(o.get("letra"), dict) else None
    if letra is None:
        if not o.get("cena_hoje") or (o.get("texto_rosto") or {}).get("algo") or not (edl.get("legendas") or {}).get("palavras"):
            return None
        from motor.etapas.montagem.overlay import MODELOS_LEGENDA
        if any(m.get("modelo") in MODELOS_LEGENDA for m in edl.get("motion") or [] if isinstance(m, dict)):
            return None
        nova = letra_do_filme(edl)
        if nova is None:
            return None
        p = nova["props"]
        letra = o["letra"] = {"id": nova["id"], "encarte": nova["encarte"], "fonte": p["fonte"], "cor": p.get("cor") or "#FFFFFF",
                              "corChave": p["corChave"], "corContorno": p["corContorno"], "corAuge": p.get("corAuge")}
        lg = edl["legendas"]
        lg["modelo"], lg["acervo"] = nova["modelo"], {"id": nova["id"], "modelo": nova["modelo"], "props": p}
        if o.get("chaves_do_dono") and nova["modelo"] == "legenda":
            # 30/12: o dono listou as palavras que levam cor: a palavra comum fica na cor da letra também quando é falada (o pulo dela continua)
            lg["acervo"]["props"] = {**p, "corFala": p.get("cor") or "#FFFFFF", "escalaChave": 1.12}
        if nova["encarte"]:
            lg.pop("letras", None)
        o["paleta_destaque"] = [c for c in (p["corChave"], p.get("corAuge")) if c]
        if isinstance(edl.get("tipografia"), dict):
            edl["tipografia"].update({k: p["fonte"] for k in ("titulo", "apoio", "preco")})
    for m in edl.get("motion") or []:
        if isinstance(m, dict) and isinstance(m.get("props"), dict):
            _vestir_camada(m, letra)
    return letra


def _vestir_camada(m: dict, letra: dict) -> None:
    """O corte, as cores e o contorno da letra do filme numa camada de texto. A cor do `palavra_tela` é medida no fundo pelo passo do rosto."""
    p, modelo = m["props"], m.get("modelo")
    if modelo == "quadro_pedido":                            # 30/12: o painel tem fundo próprio: só a fonte e as cores do filme
        p.update(fonte=letra["fonte"], corDestaque=letra["corChave"], corTexto="#FFFFFF")
        return
    if modelo not in ("gancho", "rotulo", "palavra_tela", "palavra_cores", "fecho") or p.get("letra") == letra["id"]:
        return
    p.update(letra=letra["id"], fonte=letra["fonte"])
    p.pop("fonteApoio", None)
    if modelo == "palavra_cores":
        return
    p.update(corContorno=letra["corContorno"], corDestaque=letra["corChave"], corTexto=letra["cor"])
    if not letra["encarte"]:
        return
    if modelo in ("gancho", "fecho"):
        p["cantos"] = False                                  # a cantoneira vermelha é da casa: em peça de encarte ela briga com a letra
    if modelo == "gancho":
        p["centro"] = True
        if p.get("maximo"):
            p["maximo"] = round(float(p["maximo"]) * TITULO_ENCARTE)
    if modelo == "palavra_tela":
        p.update(realce_da_tela(str(p.get("texto") or "")))


def realce_da_tela(texto: str) -> dict:
    """As linhas do texto grande e qual delas leva a cor. No filme aprovado a linha que carrega a ideia é maior e amarela, a outra é branca:
    «MOLHO / QUAL?». Nome de uma coisa só («SAL DE ERVAS») sai inteiro em cor."""
    from motor.apoio_externo.regras import coisa_concreta, nome_composto
    from motor.etapas.montagem import sentido as S
    ps = texto.replace("|", " ").split()
    if len(ps) < 2 or nome_composto(ps) or (len(ps) == 3 and S.nu(ps[1]) in ("de", "do", "da", "dos", "das")):
        return {"realce": "tudo"}
    if "|" in texto:
        linhas = [x.strip() for x in texto.split("|") if x.strip()][:2]
    else:
        def custo(k: int) -> float:
            a, b = " ".join(ps[:k]), " ".join(ps[k:])
            return abs(len(a) - len(b)) + 30 * (S.solta(ps[k - 1]) or all(S.solta(w) for w in ps[k:])) + 6 * coisa_concreta(ps[k - 1])
        k = min(range(1, len(ps)), key=custo)
        linhas = [" ".join(ps[:k]), " ".join(ps[k:])]
    if len(linhas) < 2:
        return {"realce": "tudo"}
    vale = [("?" in x or "!" in x, any(coisa_concreta(w) for w in x.split()), i) for i, x in enumerate(linhas)]
    return {"texto": "|".join(linhas), "realce": max(vale)[2]}
