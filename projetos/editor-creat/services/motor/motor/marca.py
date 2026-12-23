"""Perfil de marca por peça (onda 2 da releitura de 15/12; C1 do diagnóstico, itens críticos 3 e 4).

Por que existe: até 15/12 o editor supunha que todo filme era da casa. A logo, o @, o "// creat.MTT" do gancho, o cargo do
chip, as palavras de destaque da legenda e a cor vinham fixos nos modelos de vídeo (`memoria/modelos/*.json`), e as regras
e o crítico mandavam "vender a creat.MTT" em qualquer peça. Resultado medido nos 108 EDLs do ar: logo da creat no fecho em
108, @creat.mtt em 101, "// creat.MTT" no gancho em 90 de 95, inclusive no comunicado da loja de motos (recado da loja para
os clientes DELA) e no Reel do Super Kal.

Decisão do dono (15/12): em filme de CLIENTE a creat.MTT não aparece dentro da peça (nem logo, nem @creat.mtt, nem
"// creat.MTT", nem cargo ou chip da casa); o crédito vai no texto do post. Sem logo vetorial do cliente, o editor para e pede
o arquivo: a direção não monta (motor/etapas/direcao.py, `parar_sem_logo`) e a conferência segura o EDL que chegar por outro
caminho (c_marca_da_peca). O fecho só de texto que `fecho_de_cliente` monta sem vetor fica para EDL antigo e para a prova.

O que este módulo faz (funções puras, sem rede e sem custo):
- `perfil_da_peca(...)`: de quem é a peça (creat.MTT ou cliente) e o perfil dela: nome, logo vetorial, @, sobrelinha do
  gancho, cargo padrão do chip, palavras de destaque da legenda, cor e se a assinatura da casa (Aba 71) vale.
- `aplicar_no_modelo(m, perfil)`: o modelo de vídeo com os campos de marca trocados pelos do perfil (cópia).
- `aplicar_no_edl(edl, perfil)`: a última trava do resolvedor (e o conserto de um EDL antigo): tira do EDL de cliente
  tudo o que é da casa, inclusive o que o kit desenharia sozinho por padrão (fecho sem `logo` vira a logo da creat, chip
  sem `aba: false` leva o monograma "c.", transição aba71 é a etiqueta Aba 71).
- `ocorrencias_da_casa(edl)`: o que a checagem nova conta (texto, logo, @ e assinatura da casa no que aparece na tela).
- `dona_do_edl(edl)`: o perfil gravado em `origem.marca`; EDL de antes de 15/12 é deduzido pelos textos da tela.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata

from motor import entregas_r2

CASA = "creat"
CLIENTE = "cliente"
SLUG_CASA = entregas_r2.CLIENTE_PADRAO                       # "creat-mtt"
# slugs que são a própria casa: a página de entregas usa "creat-mtt" e "marcos" (Insta pessoal do dono) como "clientes fixos"
SLUGS_CASA = {"creat-mtt", "creat", "creatmtt", "creat-mtt-studio", "marcos", "mtt"}

LOGO_CASA = "assets/marca/logo_creatMTT_studio_claro.svg"
PERFIL_CASA = {
    "dona": CASA, "slug": SLUG_CASA, "nome": "creat.MTT", "por": "padrão",
    "logo": LOGO_CASA, "logo_vetor": True, "arroba": "@creat.mtt", "sobrelinha": "// creat.MTT", "cargo": "creat.MTT",
    "destaque": ["creat", "mtt", "qualidade", "sistema", "automação", "automacao", "evento", "energia", "inteligência",
                 "inteligencia", "abas", "comunicação", "comunicacao"],
    "destaque_preco": False, "cor": "vermelho", "assinatura": "creat.MTT", "assinatura_casa": True,
    "fala_base": "MARCOS", "aviso": None,
}

# 15/12: frase que o resolvedor põe nos avisos (e a conferência devolve na mesa) quando a peça é de cliente e a marca dele
# não tem vetor cadastrado. Prefixo fixo: `regra_memoria` e a checagem `marca_da_peca` acham o aviso por ele.
AVISO_SEM_LOGO = "peça de cliente sem logo vetorial"

# Pedido do dono que diz com todas as letras que a peça é da casa (vence a adivinhação pelo nome do cliente):
# «bastidor da creat no Super Kal», «Reel da casa», «vídeo pra creat.MTT».
# 15/12 (revisão da onda 2): «casa», «estúdio» e «agência» SOLTOS não contam. «leve pra casa o frango», «pão da casa» e
# «produto da casa» são frases comuns em pedido de supermercado e viravam «a peça é da casa», com a logo da creat de volta no
# filme do Super Kal. Forte = um substantivo de peça colado («Reel da casa», «bastidor da creat», «Insta da creat»): vence o
# cliente citado. Fraca = «da creat» / «pra creat.MTT» soltos: só vale quando o pedido não cita cliente nenhum (o crédito
# «feito pela creat» num pedido do Super Kal continua peça do Super Kal).
_PECA = r"(?:reel|reels|video|filme|post|story|stories|bastidor(?:es)?|insta(?:gram)?|perfil|conteudo|peca|carrossel)"
_CASA_FORTE = re.compile(
    rf"\b{_PECA}\s+(?:da|pra|para a|para|pro|do|de)\s+(?:creat(?:\s*\.?\s*mtt)?\b|casa\b(?!\s+(?:de|do|da|dos|das)\b)"
    r"|agencia\b|estudio\b)(?!\s+(?:do|da|de)\s+cliente)|\binsta(?:gram)? pessoal\b")
_CASA_FRACA = re.compile(r"\b(?:da|pra|para a|para|pro|do|na|no)\s+creat(?:\s*\.?\s*mtt)?\b(?!\s+(?:do|da|de)\s+cliente)")

# O que conta como "a creat.MTT dentro da peça" (texto, @, arquivo da logo). "aba 71"/"aba71" é a assinatura da casa.
RE_CASA = re.compile(r"creat\s*\.?\s*mtt|@\s*creat|\bcreat\b|logo_creatmtt|\baba\s*71\b|\baba71\b", re.IGNORECASE)


def _n(txt) -> str:
    s = unicodedata.normalize("NFD", str(txt or "").lower())
    return " ".join("".join(ch for ch in s if unicodedata.category(ch) != "Mn").split())


def _tem_casa(v) -> bool:
    return bool(RE_CASA.search(str(v or "")))


# ---------------------------------------------------------------- de quem é a peça
def _clientes_conhecidos(cadastradas) -> dict[str, str]:
    """slug -> regex (sem acento, minúsculas) dos clientes que o motor conhece: os da página de entregas
    (`entregas_r2.CLIENTES`) e as marcas cadastradas no armazenamento (`marcas/<slug>`: nome e slug)."""
    out = {s: rx for s, rx in entregas_r2.CLIENTES.items()}
    for c in cadastradas or ():
        if isinstance(c, str):
            c = {"slug": c}
        s = entregas_r2.slug(str((c or {}).get("slug") or ""))[:40]
        if not s or s in SLUGS_CASA or s in out or not entregas_r2.RE_CLIENTE.match(s):
            continue
        nomes = {s.replace("-", " ")} | ({_n(c["nome"])} if c.get("nome") else set())
        out[s] = "|".join(r"\b" + r"\s*-?\s*".join(map(re.escape, nm.split())) + r"\b" for nm in sorted(nomes) if nm.strip())
    return out


def _achar_cliente(texto: str, conhecidos: dict[str, str]) -> str | None:
    alvo = entregas_r2.sem_acento(str(texto or "")).lower()
    for s, rx in conhecidos.items():
        if rx and re.search(rx, alvo, re.IGNORECASE):
            return s
    return None


def _titulos_da_tela(direcao: dict | None) -> str:
    """15/12 (revisão da onda 2): só os TÍTULOS que o diretor escolheu (gancho e textos dos blocos), sem o fecho. O convite e o
    apoio do fecho levavam «SEGUE A creat.MTT» e «@creat.mtt» em toda peça (a regra antiga c_arroba_fecho mandava), então
    não dizem de quem é a peça; um título com a creat («BASTIDOR DA CREAT NO SUPER KAL») diz."""
    d = direcao or {}
    partes = list((d.get("gancho") or {}).get("texto_tela") or [])
    for b in d.get("blocos") or []:
        # 16/12 (fechamento da onda 4): o item de texto_tela pode ser {texto, na_palavra}. Só o TEXTO é título de tela; as
        # palavras da âncora são fala (citar «a creat filmou» na fala não faz da peça de cliente uma peça da casa). Inline,
        # sem importar o resolvedor (ele importa este módulo).
        partes += [str(x.get("texto") or "") if isinstance(x, dict) else str(x) for x in b.get("texto_tela") or []]
    return " ".join(str(x) for x in partes)


def _textos_da_tela(direcao: dict | None) -> str:
    """Só o que o diretor pôs NA TELA (gancho, textos dos blocos, fecho). O conceito fica de fora: a direção do Super Kal
    v7 escreveu «a assinatura da casa num reel de varejo» no conceito justamente por aplicar a regra errada."""
    d = direcao or {}
    fe = d.get("fecho") or {}
    return " ".join([_titulos_da_tela(d), str(fe.get("cta") or ""), str(fe.get("apoio") or "")])


def dona_pelo_pedido(*, cliente=None, pedido=None, nome_projeto=None, direcao=None, cadastradas=None) -> tuple[str, str | None, str]:
    """(dona, slug do cliente ou None, por quê). Ordem (15/12):
    1. cliente escolhido (pedido.cliente ou o argumento): slug da casa -> creat; outro slug -> cliente;
    2. o pedido diz que é da casa («bastidor da creat», «Reel da casa») -> creat;
    3. o pedido ou o nome do projeto cita um cliente conhecido (Super Kal, marca cadastrada) -> cliente;
    4. sem pedido nenhum (quem chama não passou): os textos de tela da direção citam um cliente conhecido -> cliente;
    5. senão, creat."""
    conhecidos = _clientes_conhecidos(cadastradas)
    p = pedido if isinstance(pedido, dict) else {}
    for origem, c in (("cliente do pedido", cliente), ("cliente do pedido", p.get("cliente"))):
        s = entregas_r2.slug(str(c or ""))[:40]
        if s and entregas_r2.RE_CLIENTE.match(s):
            return (CASA, None, origem) if s in SLUGS_CASA else (CLIENTE, s, origem)
    texto = " ".join(str(p.get(k) or "") for k in ("texto", "transcricao", "obrigatorio")) + " " + str(nome_projeto or "")
    if _CASA_FORTE.search(_n(texto)):
        return CASA, None, "o pedido diz que é da casa"
    s = _achar_cliente(texto, conhecidos)
    if s:
        return CLIENTE, s, "pedido e nome do projeto"
    if _CASA_FRACA.search(_n(texto)):
        return CASA, None, "o pedido diz que é da casa"
    if pedido is None and nome_projeto is None:
        # 15/12 (revisão da onda 2): título da direção com a creat («BASTIDOR DA CREAT NO SUPER KAL») é peça da casa, mesmo
        # citando o cliente. Palpite só para quem chama sem o pedido; a direção passa o pedido e o nome do projeto desde 15/12.
        if _tem_casa(_titulos_da_tela(direcao)):
            return CASA, None, "a direção põe a creat no título"
        s = _achar_cliente(_textos_da_tela(direcao), conhecidos)
        if s:
            return CLIENTE, s, "textos de tela da direção"
    return CASA, None, "padrão"


def _ficha(existe, slug: str, fichas) -> dict:
    """Ficha da marca (`marcas/<slug>/marca.json`): de `fichas[slug]` ou de `existe.ficha(slug)` quando quem chama tem."""
    f = (fichas or {}).get(slug) if isinstance(fichas, dict) else None
    if f is None and callable(getattr(existe, "ficha", None)):
        try:
            f = existe.ficha(slug)
        except Exception:  # noqa: BLE001 - ficha ilegível: perfil sem os extras, nunca derruba a montagem
            f = None
    return f if isinstance(f, dict) else {}


def _logo_vetor(existe, slug: str) -> str | None:
    """Chave do VETOR da logo do cliente, ou None. Regra do dono de 02/12: logo só do vetor. `existe.chave_logo` (a da
    direção) devolve o logo.svg (vetorizando o PNG antigo uma vez). Consulta antiga, sem `chave_logo`: o logo.png
    cadastrado (desde 09/12 ele é desenhado do logo.svg e a conferência logo_100 confere pela ficha)."""
    if existe is None or not slug:
        return None
    try:
        if not existe(slug):
            return None
    except Exception:  # noqa: BLE001
        return None
    if callable(getattr(existe, "chave_logo", None)):
        try:
            return existe.chave_logo(slug) or None
        except Exception:  # noqa: BLE001
            return None
    return f"marcas/{slug}/logo.png"


def arroba_do_cliente(v) -> str | None:
    s = str(v or "").strip()
    if not s:
        return None
    s = "@" + s.lstrip("@")
    return None if _tem_casa(s) or not re.fullmatch(r"@[A-Za-z0-9._]{2,40}", s) else s


def perfil_da_peca(*, cliente=None, pedido=None, nome_projeto=None, direcao=None, existe=None, cadastradas=None,
                   fichas=None) -> dict:
    """O perfil da peça. `existe` é a consulta de marca da direção (`direcao.marca_existe`): existe(slug), .chave_logo(slug)
    e, se tiver, .ficha(slug). A ficha pode trazer `nome`, `arroba`, `cor` (ou `cores.destaque`), `destaque` (produtos,
    bordões) e `sobrelinha`; sem ela, o perfil fica só com o nome."""
    if cadastradas is None and callable(getattr(existe, "listar", None)):
        try:
            cadastradas = existe.listar()
        except Exception:  # noqa: BLE001
            cadastradas = None
    dona, slug, por = dona_pelo_pedido(cliente=cliente, pedido=pedido, nome_projeto=nome_projeto, direcao=direcao,
                                       cadastradas=cadastradas)
    if dona == CASA:
        return dict(copy.deepcopy(PERFIL_CASA), por=por)
    f = _ficha(existe, slug, fichas) or next((dict(c) for c in cadastradas or () if isinstance(c, dict)
                                              and entregas_r2.slug(str(c.get("slug") or "")) == slug), {})
    nome = str(f.get("nome") or entregas_r2.nome_cliente(slug)).strip()
    cores = f.get("cores") if isinstance(f.get("cores"), dict) else {}
    cor = f.get("cor") or cores.get("destaque")
    # sem cor cadastrada, o cartão sai em preto (o vermelho #E5231B é o da Aba 71, cor da casa)
    cor = cor if isinstance(cor, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", cor) else "preto"
    itens = [nome] + [x for x in (f.get("destaque") or []) if isinstance(x, str)] + _obrigatorio(pedido)
    destaque = list(dict.fromkeys(w for x in itens for w in _n(re.sub(r"[^\w\s]", " ", x)).split() if len(w) >= 3 or x == nome))
    logo = _logo_vetor(existe, slug)
    sobrelinha = f.get("sobrelinha") if isinstance(f.get("sobrelinha"), str) and not _tem_casa(f.get("sobrelinha")) else None
    perfil = {"dona": CLIENTE, "slug": slug, "nome": nome, "por": por, "logo": logo, "logo_vetor": bool(logo and logo.endswith(".svg")),
              "largura_logo": _largura_logo(f),
              "arroba": arroba_do_cliente(f.get("arroba")), "sobrelinha": sobrelinha, "cargo": nome, "destaque": destaque,
              "destaque_preco": True, "cor": cor, "assinatura": None, "assinatura_casa": False, "fala_base": None, "aviso": None}
    if not logo:
        cadastrada = False
        try:
            cadastrada = bool(existe is not None and existe(slug))
        except Exception:  # noqa: BLE001, S110 - consulta que não responde: o aviso sai sem a frase do PNG
            pass
        # cadastrada só em PNG sem vetor possível: abre com a frase de 09/12 (a conferência logo_100 já a mostra na mesa)
        from motor.marcas import AVISO_SO_PNG
        inicio = f"{AVISO_SO_PNG} (não deu para vetorizar «{slug}»); " if cadastrada else ""
        perfil["aviso"] = (f"{inicio}{AVISO_SEM_LOGO} de {nome}: o fecho saiu sem logo (a creat.MTT não entra no lugar). "
                           f"Mande a logo de {nome} em SVG ou PDF no Caderno, em Marcas, e peça para montar de novo.")
    return perfil


def _largura_logo(f: dict) -> int:
    """Largura da logo no fecho pela proporção cadastrada (`medidas` w/h da ficha ou da listagem das marcas). O fecho do
    kit põe a logo com centro em 30% da altura e o convite em 50%: a do Super Kal é quadrada (2048x2048) e com 620 px de
    largura desceria até o convite. Quadrada: 380 px; larga (4:1): 620 px; sem medida: 440 px."""
    med = f.get("medidas") if isinstance(f.get("medidas"), dict) else (f.get("logo") if isinstance(f.get("logo"), dict) else {})
    try:
        r = float(med.get("w")) / float(med.get("h"))
    except (TypeError, ValueError, ZeroDivisionError):
        return 440
    return int(max(300, min(620, round(380 * r))))


def _obrigatorio(pedido) -> list[str]:
    o = (pedido or {}).get("obrigatorio") if isinstance(pedido, dict) else None
    o = [o] if isinstance(o, str) else (o or [])
    return [str(x) for x in o if isinstance(x, (str, int, float))][:12]


def resumo(perfil: dict) -> dict:
    """O que fica gravado no EDL (`origem.marca`): a conferência e o conserto leem a dona daqui."""
    return {k: perfil.get(k) for k in ("dona", "slug", "nome", "por", "logo", "arroba")}


# ---------------------------------------------------------------- destaque da legenda
_PRECO = re.compile(r"^(?:r\$)?\d+(?:[.,]\d+)*%?$|^r\$$|^(?:reais|centavos|off|promocao|promo|oferta|ofertas|desconto|gratis)$")


def eh_destaque(palavra: str, perfil: dict, enfase: set[str] | None = None) -> bool:
    """A palavra da legenda vai em destaque? Casa: as palavras do modelo (como sempre, pela mesma `norm` do catálogo).
    Cliente: o nome da marca, os produtos e bordões da ficha, o que o pedido diz que é obrigatório e preço (número, R$,
    reais, %, oferta)."""
    from motor.etapas.catalogo import norm
    w = norm(str(palavra or ""))
    if enfase is not None and (w.replace(" ", "") in enfase or w in enfase):
        return True
    if perfil.get("dona") != CLIENTE:
        return False
    dest = {norm(x) for x in perfil.get("destaque") or []}
    if w in dest or w.replace(" ", "") in dest:
        return True
    cru = re.sub(r"[^a-z0-9$%.,]+", "", _n(palavra)).strip(".,")
    return bool(perfil.get("destaque_preco") and cru and _PRECO.match(cru))


# ---------------------------------------------------------------- o modelo de vídeo pelo perfil
def aplicar_no_modelo(m: dict, perfil: dict) -> dict:
    """Cópia do modelo com gancho, chip, fecho, destaque da legenda e assinatura vindos do perfil. Casa: igual ao
    modelo (o modelo É o perfil da casa hoje). Cliente: sem sobrelinha da casa, cargo padrão = nome do cliente, fecho
    com a logo VETORIAL do cliente (ou sem logo), destaque com as palavras do cliente e a transição aba71 (a etiqueta
    Aba 71, assinatura da casa) trocada pela máscara."""
    if perfil.get("dona") != CLIENTE:
        return m
    m = copy.deepcopy(m)
    g = m.setdefault("gancho", {})
    g["sobrelinha"] = perfil.get("sobrelinha")
    m.setdefault("chip", {})["cargo"] = perfil.get("cargo")
    fe = m.setdefault("fecho", {})
    fe["logo"] = perfil.get("logo")
    if fe.get("modelo") in ("fecho2", "fecho_logo"):
        # fecho2 escreve «@creat.mtt» quando não recebe @ e o fecho_logo é a vinheta da marca da casa: peça de cliente
        # usa o fecho de cartão, que anima qualquer logo vetorial (revelação + respiro, sem caixa)
        fe["modelo"] = "fecho"
    leg = m.setdefault("legenda", {})
    leg["enfase"] = list(perfil.get("destaque") or [])
    tr = m.get("transicoes") or {}
    if "aba71" in tr:
        tr["aba71"] = copy.deepcopy(tr.get("mascara")) if tr.get("mascara") else None
        if tr["aba71"] is None:
            tr.pop("aba71")
    return m


# ---------------------------------------------------------------- o que a casa desenharia sem ninguém pedir
def _padrao_da_casa(m: dict) -> list[str]:
    """Camadas do kit que desenham a marca da casa POR PADRÃO quando falta uma prop (kit/modelos/*.js):
    fecho/fecho2/fecho_logo/selo sem `logo` (MARCA_CLARA), fecho com logo_cliente e sem `logo` (assinatura da creat
    embaixo), fecho2 sem `arroba` («@creat.mtt»), segue_perfil sem avatar/handle/nome (perfil da casa), chip sem
    `aba: false` (monograma "c."), fecho com `aba: true`, cartao_tipo com `assinatura` e sem `logoAssinatura`
    (marca oficial no rodapé), transição aba71 (a etiqueta Aba 71)."""
    p = m.get("props") or {}
    mod = m.get("modelo")
    achou = []
    if mod in ("fecho", "fecho2", "fecho_logo", "selo") and not p.get("logo"):
        achou.append(f"{mod} sem logo: o kit desenha a logo da creat.MTT")
    if mod == "fecho2" and not p.get("arroba"):
        achou.append("fecho2 sem @: o kit escreve @creat.mtt")
    if mod == "segue_perfil" and not (p.get("avatar") and p.get("handle") and p.get("nome")):
        achou.append("segue_perfil sem perfil próprio: o kit mostra o perfil da creat.MTT")
    if mod == "chip" and p.get("aba") is not False:
        achou.append("chip com o monograma da casa (aba)")
    if mod in ("fecho", "fecho2") and p.get("aba") is True:
        achou.append(f"{mod} com o monograma da casa (aba)")
    if mod == "cartao_tipo" and p.get("assinatura") and not p.get("logoAssinatura"):
        achou.append("cartão com a assinatura da creat.MTT no rodapé")
    if mod == "transicao" and p.get("tipo") == "aba71":
        achou.append("transição aba71 (etiqueta Aba 71, assinatura da casa)")
    # 16/12 (achado no ar, Super Kal v22): a moldura de cartão desenha a assinatura da casa (monograma, «creat.MTT» e ®)
    # no rodapé sempre que `assinatura` não é false; a conferência não via porque a prop não estava no EDL
    if mod == "moldura_cartao" and p.get("assinatura") is not False:
        achou.append("moldura de cartão com a assinatura da creat.MTT no rodapé")
    if mod == "papel" and p.get("modo") in ("envelope", "cartao"):
        if not p.get("aba") or _tem_casa(p.get("aba")) or "aba 71" in str(p.get("aba")).lower():
            achou.append(f"papel ({p.get('modo')}) com a etiqueta Aba 71 da casa")
        a_ = p.get("assinatura")
        if isinstance(a_, dict) and not a_.get("texto"):
            achou.append("papel com a assinatura a lápis «creat.MTT» (padrão do kit)")
        r_ = p.get("arroba")
        if isinstance(r_, dict) and not r_.get("texto"):
            achou.append("papel com o @creat.mtt datilografado (padrão do kit)")
    return achou


def _textos(obj, caminho=""):
    """(caminho, texto) de toda string dentro das props (lista e dicionário aninhados)."""
    if isinstance(obj, str):
        yield caminho, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _textos(v, f"{caminho}.{k}" if caminho else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _textos(v, f"{caminho}[{i}]")


def ocorrencias_da_casa(edl: dict) -> dict:
    """{"tela": [...], "fala": [...]} com cada aparição da creat.MTT no EDL. "tela" é o que a peça MOSTRA: textos e logos
    das camadas do kit, o que o kit desenharia por padrão, logos conferidas (qa.logos) e a transição aba71 (fx). "fala"
    é a legenda: palavra dita não se apaga (regra r_so_dito); vira aviso para a direção trocar a fala.
    Fora da conta: trilha, fontes, sons e origem (arquivo de trabalho, nunca aparece)."""
    tela, fala = [], []
    for m in edl.get("motion") or []:
        if m.get("modelo") in ("legenda", "legenda_cinetica", "legenda_cinema", "legenda_revelada", "legenda_adesivo", "legenda_letra"):
            continue
        for cam, txt in _textos(m.get("props") or {}):
            if _tem_casa(txt):
                tela.append({"onde": f"{m.get('id')}.{cam}", "o_que": txt[:80]})
        for x in _padrao_da_casa(m):
            tela.append({"onde": str(m.get("id")), "o_que": x})
    for q in (edl.get("qa") or {}).get("logos") or []:
        if _tem_casa(q.get("chave")):
            tela.append({"onde": "qa.logos", "o_que": str(q.get("chave"))[:80]})
    for f in edl.get("fx") or []:
        if f.get("tipo") == "aba71" or f.get("nome") == "aba71":
            tela.append({"onde": f"fx {f.get('t')}", "o_que": "transição aba71 (etiqueta Aba 71, assinatura da casa)"})
    pal = (edl.get("legendas") or {}).get("palavras") or []
    for w in pal:
        txt = str(w[2]) if isinstance(w, (list, tuple)) and len(w) > 2 else ""
        if _tem_casa(txt):
            fala.append({"onde": f"legenda {w[0]}", "o_que": txt})
    vistos, unicos = set(), []
    for x in tela:                                     # a transição aba71 aparece no texto da prop e no padrão do kit
        chave = (x["onde"].split(".")[0], "aba71" if "aba71" in x["o_que"].lower() else x["o_que"])
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(x)
    return {"tela": unicos, "fala": fala}


# ---------------------------------------------------------------- dona de um EDL
def dona_do_edl(edl: dict) -> str:
    """`origem.marca.dona` (EDL de 15/12 em diante). EDL antigo: os textos de TELA citam um cliente conhecido (o Super
    Kal: «GENTE DO SUPER KAL», «VEM PRO SUPER KAL») -> cliente; senão, creat (o que valia até 15/12).
    15/12 (revisão da onda 2): título com a creat (gancho, rótulo, cartão: «BASTIDOR DA CREAT NO SUPER KAL») segura a peça
    como da casa. O convite, o apoio, o @, a sobrelinha e o cargo do chip ficam de fora dessa conta: eram da casa em TODO
    filme até 15/12 (o modelo e a regra antiga punham), inclusive no Reel do Super Kal v7."""
    mc = (edl.get("origem") or {}).get("marca")
    if isinstance(mc, dict) and mc.get("dona") in (CASA, CLIENTE):
        return mc["dona"]
    titulos, textos = [], []
    for m in edl.get("motion") or []:
        mod = str(m.get("modelo", ""))
        if mod.startswith("legenda"):
            continue
        p = m.get("props") or {}
        for k in ("linhas", "titulo", "cta", "apoio", "texto", "partes"):
            v = p.get(k)
            vals = [str(x) for x in v] if isinstance(v, list) else [str(v or "")]
            eh_titulo = not mod.startswith("fecho") and k in ("linhas", "titulo", "texto", "partes")
            (titulos if eh_titulo else textos).extend(vals)
    if _tem_casa(" ".join(titulos)):
        return CASA
    return CLIENTE if _achar_cliente(" ".join(titulos + textos), _clientes_conhecidos(None)) else CASA


# ---------------------------------------------------------------- a trava final: EDL de cliente sem a casa
def _sem_casa_em_texto(v):
    """Texto sem os pedaços da casa: «Aqui gente é patrimônio. · @creat.mtt» -> «Aqui gente é patrimônio.»."""
    if isinstance(v, list):
        out = [x for x in (_sem_casa_em_texto(x) for x in v) if x not in (None, "")]
        return out
    if not isinstance(v, str):
        return v
    partes = [x.strip() for x in re.split(r"\s+[·|•]\s+", v)]
    partes = [x for x in partes if x and not _tem_casa(x)]
    return " · ".join(partes) if partes else None


def aplicar_no_edl(edl: dict, perfil: dict) -> list[str]:
    """Garante, NO EDL, que peça de cliente não leva a casa (muda o EDL; devolve os avisos). Peça da casa: só grava o
    perfil em `origem.marca`. Vale para o EDL que o resolvedor acabou de montar (última trava: o diretor pode ter escrito
    «@creat.mtt» no fecho ou «SIGA A creat.MTT» num rótulo) e para EDL antigo (conserto, prova do Super Kal v7)."""
    edl.setdefault("origem", {})["marca"] = resumo(perfil)
    if perfil.get("dona") != CLIENTE:
        return []
    avisos: list[str] = []
    motion = edl.get("motion") or []
    sfx = edl.get("sfx") or []
    fora_ids: set[str] = set()
    logo = perfil.get("logo")
    for m in motion:
        p = m.setdefault("props", {})
        mod = m.get("modelo")
        if str(mod).startswith("legenda"):
            continue
        if mod == "gancho" or mod == "gancho2":
            if "sobrelinha" in p and p.get("sobrelinha") != perfil.get("sobrelinha"):
                if perfil.get("sobrelinha"):
                    p["sobrelinha"] = perfil["sobrelinha"]
                else:
                    p.pop("sobrelinha", None)
            if any(_tem_casa(x) for x in p.get("linhas") or []):
                p["linhas"] = _sem_casa_em_texto(p["linhas"])
                if not p["linhas"]:
                    fora_ids.add(m["id"])
                    avisos.append("gancho saiu: o título só falava da creat.MTT (peça de cliente)")
        elif mod == "chip":
            from motor.etapas.catalogo import EQUIPE
            if str(p.get("nome", "")).upper() in EQUIPE or _tem_casa(p.get("nome")):
                fora_ids.add(m["id"])
                avisos.append(f"chip «{p.get('nome')}» saiu: peça de cliente não leva chip da equipe da casa (decisão do dono, 15/12)")
                continue
            if _tem_casa(p.get("cargo")):
                if perfil.get("cargo"):
                    p["cargo"] = perfil["cargo"]
                else:
                    p.pop("cargo", None)
            p["aba"] = False
        elif mod == "transicao" and p.get("tipo") == "aba71":
            p["tipo"] = "mascara"
            avisos.append("transição aba71 virou máscara: a etiqueta Aba 71 é a assinatura da casa (peça de cliente)")
        elif str(mod).startswith("fecho"):
            avisos += fecho_de_cliente(m, perfil, logo)
            p = m["props"]
        elif mod == "cartao_tipo":
            if p.get("assinatura") and not (p.get("logoAssinatura") and not _tem_casa(p.get("logoAssinatura"))):
                p.pop("assinatura", None)
                p.pop("logoAssinatura", None)
            if p.get("cor") == "vermelho":
                p["cor"] = perfil.get("cor") or "preto"
        elif mod == "moldura_cartao":
            # 16/12 (achado no ar, Super Kal v22): sem `assinatura: false` o kit põe a assinatura da casa no rodapé
            p["assinatura"] = False
        elif mod == "papel" and p.get("modo") in ("envelope", "cartao"):
            # a etiqueta do papel leva o nome do cliente (o padrão do kit é «Aba 71», a assinatura da casa)
            if not p.get("aba") or _tem_casa(p.get("aba")) or "aba 71" in str(p.get("aba")).lower():
                p["aba"] = str(perfil.get("nome") or "")[:18] or " "
            for k in ("assinatura", "arroba"):
                if isinstance(p.get(k), dict) and not p[k].get("texto"):
                    p.pop(k)
        elif mod == "segue_perfil" and _padrao_da_casa(m):
            fora_ids.add(m["id"])
            avisos.append("o «segue o perfil» saiu: sem o perfil do cliente, o kit mostraria o da creat.MTT")
        elif mod in ("selo",) and not p.get("logo"):
            fora_ids.add(m["id"])
            avisos.append("selo saiu: sem logo, o kit desenharia a da creat.MTT")
        if m["id"] in fora_ids:
            continue
        # qualquer texto da casa que sobrou (rótulo «SIGA A creat.MTT», cartão, vitrine): sai o pedaço; camada vazia sai
        for k in list(p.keys()):
            if k in ("logo", "logo_cliente", "logo_parceiro", "src", "avatar", "logoAssinatura", "logo_assina"):
                if _tem_casa(p[k]):
                    p.pop(k)
                continue
            if _tem_casa(json.dumps(p[k], ensure_ascii=False)):
                novo = _sem_casa_em_texto(p[k])
                if novo in (None, "", []):
                    p.pop(k)
                else:
                    p[k] = novo
        if mod in ("rotulo", "palavra_tela", "palavra_cores", "palavra_contorno") and not any(
                p.get(k) for k in ("titulo", "texto", "palavras", "linhas")):
            fora_ids.add(m["id"])
            avisos.append(f"{m['id']} saiu: o texto só falava da creat.MTT (peça de cliente)")
    if fora_ids:
        saem = [m for m in motion if m.get("id") in fora_ids]
        edl["motion"] = [m for m in motion if m.get("id") not in fora_ids]
        for m in saem:                                   # o som de entrada da camada sai junto (mesmo instante)
            for s in [s for s in sfx if abs(float(s.get("t", -1)) - float(m.get("de", -9))) < 1e-3 and s.get("som") in ("chip", "embaralha", "abre", "cta")]:
                sfx.remove(s)
                break
    for f in edl.get("fx") or []:
        if f.get("tipo") == "aba71":
            f["tipo"] = "mascara"
    qa = edl.setdefault("qa", {})
    logos = [q for q in qa.get("logos") or [] if q.get("chave") and not _tem_casa(q.get("chave"))]
    fecho = next((m for m in edl["motion"] if m.get("id") == "fecho"), None)
    if logo and fecho is not None and not any(q.get("chave") == logo for q in logos):
        from motor.etapas.sem_fala import POUSO_LOGO
        logos.append({"t": round(float(fecho["de"]) + POUSO_LOGO.get(str(fecho.get("modelo")), 0.6), 3), "chave": logo})
    qa["logos"] = logos
    if perfil.get("aviso"):
        avisos.append(perfil["aviso"])
    return avisos


def fecho_de_cliente(m: dict, perfil: dict, logo: str | None) -> list[str]:
    """Fecho de cliente: a logo VETORIAL dele como protagonista (o fecho de cartão anima, sem caixa e sem a assinatura da
    creat embaixo) ou, sem vetor, um cartão só de texto (cartao_tipo sem assinatura): o kit não tem fecho sem logo e o
    `fecho` sem `logo` desenharia a da creat. O @ só fica se é do cliente."""
    p = m["props"]
    avisos = []
    cta = p.get("cta")
    if cta is not None and _tem_casa(json.dumps(cta, ensure_ascii=False)):
        # «SEGUE A creat.MTT» virava «SEGUE»: convite pela metade. O convite que sobra é o nome do cliente
        avisos.append(f"o convite do fecho falava da creat.MTT: virou «{perfil.get('nome', '')}» (peça de cliente)")
        cta = [f"*{str(perfil.get('nome', '')).upper()}*"]
    apoio = _sem_casa_em_texto(p.get("apoio")) if p.get("apoio") else None
    arroba = arroba_do_cliente(p.get("arroba")) or perfil.get("arroba")
    if apoio and arroba and arroba not in apoio:
        apoio = f"{apoio} · {arroba}"
    elif not apoio and arroba:
        apoio = arroba
    if logo:
        m["modelo"] = "fecho"
        # véu: a logo do cliente (de qualquer cor) e o convite leem sobre qualquer plano, como o fecho com logo_cliente fazia
        novo = {"cta": cta or [perfil.get("nome", "").upper()], "apoio": apoio, "arroba": arroba, "logo": logo,
                "larguraLogo": perfil.get("largura_logo") or 440, "veu": True}
        if p.get("vende"):                                   # 23/12: o fecho grande do anúncio (resolvedor) passa por aqui de novo quando a marca é aplicada
            novo.update({k: p[k] for k in ("vende", "larguraLogo", "alturaLogo", "yLogo", "y", "icone") if k in p})
        m["props"] = {k: v for k, v in novo.items() if v is not None}
        return avisos
    linhas = [str(x) for x in (cta or [])] or [perfil.get("nome", "").upper()]
    if not any(re.match(r"^\*.+\*$", x) for x in linhas):
        linhas[-1] = f"*{linhas[-1].strip('*')}*"
    linhas = [x.upper() if not x.startswith("@") else x for x in linhas]
    if apoio and len(apoio) <= 26 and len(linhas) < 4:
        linhas.append(apoio)
    m["modelo"] = "cartao_tipo"
    m["props"] = {"partes": linhas[:4], "cor": perfil.get("cor") or "preto", "saida": "corte"}
    return avisos
