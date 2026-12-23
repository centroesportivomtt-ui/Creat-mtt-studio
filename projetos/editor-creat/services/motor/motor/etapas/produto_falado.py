"""PRODUTO NA PALAVRA (22/12/2026, reprovação da batida de loja: «77 s no mesmo corredor, 10 produtos falados e NENHUM na tela;
falta o contador 1/10 a 10/10 e o cronômetro, que é a ideia do filme; três estilos de preço no mesmo filme; etiquetas do topo
pequenas demais para celular»).

Por que nada entrou naquele filme (lido no EDL v19 e no caminho que o gerou):
- `bloco.produtos` exigia uma IMAGEM parada do projeto (logo, foto, página de PDF). Projeto só com vídeo não tinha o que citar;
- cada bloco leva no máximo um punhado de `texto_tela`, e o modelo de cada um vinha de `linguagens.escolher_grafismo`, que proíbe
  o mesmo grafismo duas vezes seguidas: o preço saía ora como rótulo pequeno no topo, ora como palavra grande, e a legenda ainda
  destacava o número. Três estilos;
- o catálogo de um filme de série só enxerga os vídeos dele (`serie.do_filme`); o produto que APARECE em outro vídeo do mesmo
  projeto nunca chegava ao diretor nem à busca por frase (`broll_frase.momento_do_achado` recusa clipe fora do catálogo);
- não existia campo para dizer «este filme é uma lista numerada / um desafio com tempo», nem modelo do kit para o placar.

O que este módulo faz, tudo função pura sobre a direção, o EDL e as análises (sem rede, sem IA, US$ 0):
1. `oferta_na_palavra`: produto SEM imagem (`produtos: [{nome, na_palavra, preco}]`) vira texto na palavra exata: o nome na palavra
   que o nomeia e o preço na palavra do preço. O preço só entra se foi DITO entre este produto e o próximo (a mesma leitura de
   `numero_sem_fonte`); o que não foi dito fica fora, com aviso. Todo preço do filme sai no MESMO modelo e formato («R$ 9,99»).
2. `preco_modelo`: o estilo de preço do filme, um só (o resolvedor usa nos `texto_tela` que são preço).
3. `placar`: `direcao.lista` = {total, itens?, tempo_s?, comeca_em?} liga o contador (kit `placar`), que sobe na palavra de cada item.
   Só entra com TODOS os itens achados na fala, em ordem, e na conta do total (contador que para em 8/10 é pior que nenhum). O
   relógio conta o tempo do FILME, do começo do desafio ao último preço dito; se o trecho passa do tempo prometido, o relógio não
   entra (mostraria o desafio perdido) e o aviso diz quanto falta cortar.
4. `rotulos_de_celular`: a etiqueta do topo (rótulo) sai com corpo de celular (56 px; eram 30, 22 px de letra no quadro de 1920).
5. `cenas_do_material`: apoio de cena do PRÓPRIO material. O produto falado que aparece num momento sem fala de outro trecho ou de
   outro vídeo do mesmo projeto (inclusive vídeo que a série deu a outro filme, quando o arquivo está no projeto) vira cobertura
   muda na palavra, pela receita de apoio aprovada (0,7 a 3 s, o rosto volta no preço).

22/12, segunda rodada (o que a conferência independente barrou e o que cada parte passou a garantir):
- preço de milhar: `valor` lê «R$ 2.499,00» como 2499 (saía «R$ 2,00» na tela) e `formato` escreve com o ponto;
- o nome na tela é só o que a fala DIZ entre este produto e o próximo (`nome_dito`); a unidade dita vai com o preço (`unidade_dita`);
- o placar nunca é encurtado pela grade (`camadas._ceder_ao_placar`) e, se algo o encurtar, sai inteiro (`conferir_placar`);
- a contagem que o locutor fala sozinha («Quatro!», «Seis!») tem de bater com o contador (`contagem_falada`); se não bate, sem contador;
- a cena de apoio é conferida na análise do arquivo: nunca um rosto falando (`_boca_falando`), e o plano não segue rosto;
- a fala do produto é achada por palavra, sem pontuação; a cena achada que não entra vira aviso; o vídeo do próprio catálogo também
  serve, no trecho que o filme não usa.

22/12, terceira rodada (conferência da junção das três frentes, no filme real da batida):
- a contagem solta que não bate e está na PONTA de uma fala («...por 2,99. Seis!») não tira mais o contador: `placar` devolve quais são
  (`fora_da_conta`) e o resolvedor apara a fala uma palavra e resolve de novo, uma vez (`resolvedor._sem_contagem_na_ponta`);
- a contagem que o contador mostra sai da legenda mesmo sendo uma só (`contagem_do_placar`, lida por `overlay.sem_contagem_do_filme`);
- o nome fica até o preço entrar quando o vão é curto, e o resto de frase que o nome ou o preço engolem pela metade (uma ou duas
  palavras soltas antes, entre ou depois deles) não é desenhado (na junção quem faz isso é `overlay.fora_do_cartao`, da frente da legenda;
  `sem_sobra_de_produto` ficou só como função, sem chamada);
- as placas saem pouco depois do último preço (ficavam em 10/10 e 0:00 até o fim do bloco).
"""
from __future__ import annotations

import copy
import difflib
import re
import unicodedata

from motor.etapas import camadas as CAM
from motor.etapas.catalogo import tokens

PRECO_PREFERIDO = "palavra_tela"     # grande, no tempo da palavra, cobre a legenda enquanto está no ar (nunca dois preços juntos)
MODELOS_TEXTO = ("rotulo", "palavra_tela", "palavra_cores", "carimbo")
NOME_DUR, PRECO_DUR, TEXTO_MIN = 1.4, 1.4, 0.6
JANELA_ULTIMO_S = 8.0                # o último produto procura o preço dele até isto depois do nome
POR_BLOCO_MAX = 6
RAZAO_FIRME = 0.8                    # a âncora de produto e de item do contador é mais dura que a do texto de tela (0,6): «geleia de amora»
                                     # achava «de» com 0,67; nome de produto na palavra errada e contador que pula item são erro na tela
ROTULO_TAM, ROTULO_TAM_MIN, ROTULO_SUB = 56, 44, 30
PLACAR_FOLGA_S = 0.5                 # o relógio pode fechar até isto depois do tempo prometido (arredondamento da fala)
PLACAR_SAIDA_S = 1.2                 # o placar fica no ar este tanto depois do último item
PLACAR_PRECO_S = 0.4                 # o relógio para este tanto depois da palavra do último preço (o resto do preço: «... centavos»)
PLACAR_FECHO_S = 1.5                 # 22/12: e as placas saem este tanto depois (10/10 e 0:00 parados 6,8 s liam como «tempo esgotado»)
NOME_ATE_PRECO_S = 1.0               # vão menor que isto entre o nome sair e o preço do mesmo produto entrar: o nome fica até o preço
SOBRA_PALAVRAS, SOBRA_S = 3, 1.0     # resto de frase colado no nome ou no preço: até 3 palavras em menos de 1 s não é desenhado
RE_M_CENA = re.compile(r"^M8[0-9]{2}\.1$")      # reservados do apoio de cena (os do catálogo não chegam a 800; os de banco são 900+)
CENA_NOTA_MIN, CENA_MIN_S, CENA_DUR = 3, 1.0, 2.0
_SEM_PRODUTO = re.compile(r"nao (?:e |esta |fica )?visivel|sem mostrar|nao aparece|nao mostra|fora de quadro")
_FRACAS = frozenset("de da do das dos e o a os as um uma com sem em no na por para pra kg g ml l lt litro litros un und unidade pacote "
                    "caixa lata garrafa tipo marca hoje so apenas".split())


def _plano(s) -> str:
    t = unicodedata.normalize("NFD", str(s or "").lower())
    return re.sub(r"[^a-z0-9$,%]+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


def _numero(s) -> str:
    """Minúsculas e sem acento, mas COM o ponto (o `_plano` o troca por espaço e «2.499,00» virava «2» e «499,00»). A transcrição
    escreve «9 ,99»: a vírgula volta para junto do número."""
    t = unicodedata.normalize("NFD", str(s or "").lower())
    return re.sub(r"(?<=\d) +,(?=\d)", ",", "".join(c for c in t if unicodedata.category(c) != "Mn"))


# 22/12 (conferência): a régua emprestada da tipografia tratava «100% NATURAL» como preço e não via «49 CENTAVOS»
_RE_E_PRECO = re.compile(r"r\s?\$|\d[.,]\d{2}(?!\d)|\b\d+\s?(?:reais|real|centavos?|x de)\b")


def e_preco(texto) -> bool:
    """O texto de tela é um preço? «R$ 9,99», «12,99», «49 CENTAVOS», «3X DE 20». Porcentagem não é preço."""
    return bool(_RE_E_PRECO.search(_numero(texto)))


def preco_modelo(ling: dict | None) -> str:
    """O modelo do kit de TODO preço do filme: a palavra grande quando a linguagem a tem; senão o primeiro texto de tela dela.
    Não depende do `grafismo` do bloco nem do texto anterior: a alternância de `escolher_grafismo` é para o que não é preço."""
    lista = [m for m in ((ling or {}).get("texto_tela") or []) if m in MODELOS_TEXTO] or ["rotulo"]
    return PRECO_PREFERIDO if PRECO_PREFERIDO in lista else lista[0]


_RE_PRECO_FALA = re.compile(r"r\$ ?\d|\b\d{1,4},\d{2}\b|\b\d{1,4} (?:e )?\d{2} (?:reais|centavos)\b|\b\d{1,4} (?:reais|centavos)\b|\bcentavos\b")
_RE_LISTA = re.compile(r"\b(?:desafio|contagem regressiva|ranking|top \d{1,2}|(?:\d{1,2}|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez) "
                       r"(?:ofertas|precos|dicas|itens|motivos|passos|produtos|erros|segredos|razoes|coisas|perguntas|receitas)|"
                       r"\d{1,3} (?:segundos|minutos)\b[^.]{0,40}\b(?:para|pra)\b)")
PRECOS_PARA_AVISAR = 2               # com menos preços ditos que isto o filme não é de oferta: o diretor não recebe a linha


def para_prompt(catalogo_txt: str | None, pedido: dict | None) -> list[str]:
    """As linhas que o diretor lê no PEDIDO sobre produto sem imagem e sobre o placar. Só quando o material diz preço (ou o pedido,
    a série ou a fala falam de lista, contagem ou desafio): o filme que não é disso recebe o mesmo pedido de antes, byte a byte."""
    p = pedido or {}
    s = p.get("serie") if isinstance(p.get("serie"), dict) else {}
    cat = re.sub(r"\br \$ ?", "r$", re.sub(r" +,", ",", _plano(catalogo_txt)))      # a transcrição escreve «R $9 ,99»
    pedido_txt = _plano(" ".join(str(x or "") for x in (p.get("texto"), s.get("titulo"), s.get("foco"))))
    precos = len(_RE_PRECO_FALA.findall(cat))
    lista = bool(_RE_LISTA.search(pedido_txt) or _RE_LISTA.search(cat))
    out = []
    if precos >= PRECOS_PARA_AVISAR:
        out.append(f"PRODUTO NA PALAVRA (a fala deste material diz preço {precos} vezes): cada produto anunciado entra em `produtos` do bloco, "
                   'SEM `imagem`: {"nome": "Bombom", "na_palavra": "<palavras exatas em que ele é dito>", "preco": "R$ 9,99"} (até 6 por bloco). '
                   "O editor põe o nome e o preço na palavra exata, todos os preços no mesmo estilo, e procura no material (até em outro vídeo "
                   "do projeto) uma cena muda do produto para cobrir a fala. Não escreva preço em `texto_tela` nem repita o produto ali. Preço "
                   "só o que a fala diz, igual à fala; `nome` com as palavras que a fala diz (o que não é dito sai do nome na tela).")
    if lista:
        out.append('LISTA NUMERADA OU DESAFIO COM TEMPO: se o filme é uma contagem («10 ofertas em 60 segundos», «5 dicas»), preencha `lista`: '
                   '{"total": 10, "tempo_s": 60, "comeca_em": "<palavras em que o tempo começa>"}. Os itens são os `produtos`, na ordem; sem '
                   "produto, `itens` = as palavras em que cada item começa. Liga o contador (1/10 ... 10/10) e o relógio. O contador só entra com "
                   "TODOS os itens na fala do filme; o relógio conta o tempo do filme, então o trecho do desafio tem de caber em `tempo_s`. A "
                   "contagem dita solta («quatro», «seis») não vira texto. Se a fala conta em voz alta, ela tem de bater com a lista: "
                   "cortar um item do meio deixa a fala contando errado e o contador sai. Corte junto a contagem solta ou mantenha o item.")
    return out


# 22/12 (conferência barrou: «R$ 2.499,00» saía «R$ 2,00» na tela): ponto seguido de 3 algarismos é milhar; «9.99» segue decimal
_RE_VALOR = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d{1,6})(?:,(\d{1,2})|\.(\d{1,2}))?(?!\d)")
_RE_MILHAR = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?!\d)")


def _valor_de(m: re.Match, t: str) -> float | None:
    cent = m.group(2) or m.group(3)
    v = float(f"{int(m.group(1).replace('.', ''))}.{(cent or '0').ljust(2, '0')}")
    resto = t[m.end():]
    if re.match(r"\s*mil\b", resto):
        v *= 1000.0
    elif re.match(r"\s*centavos?\b", resto) and not cent:
        v /= 100.0
    return round(v, 2) if v > 0 else None


def valor(preco) -> float | None:
    """«R$ 9,99», «9.99», «0,49», «49 centavos», «R$ 2.499,00», «1.299» -> 9.99, 9.99, 0.49, 0.49, 2499.0, 1299.0. None quando não
    é um preço legível."""
    t = _numero(preco)
    m = _RE_VALOR.search(t)
    return _valor_de(m, t) if m else None


def formato(v: float) -> str:
    """O formato único do preço na tela, com o ponto de milhar: «R$ 9,99», «R$ 2.499,00»."""
    inteiro, cent = f"{v:,.2f}".split(".")
    return "R$ " + inteiro.replace(",", ".") + "," + cent


def so_texto(item) -> bool:
    """Produto falado sem imagem parada: {nome, na_palavra[, preco]}. O com imagem segue em `camadas.produtos_na_palavra`."""
    return isinstance(item, dict) and not str(item.get("imagem") or "").strip() and bool(str(item.get("nome") or "").strip())


def _palavras(edl: dict) -> list[list]:
    return sorted((list(p) for p in (edl.get("legendas") or {}).get("palavras") or [] if p and len(p) >= 3), key=lambda p: float(p[0]))


def _fim_do_filme(edl: dict) -> float:
    fecho = next((m for m in edl.get("motion") or [] if m.get("id") == "fecho"), None)
    return min(float(edl.get("duracao") or 1e9), float(fecho["de"]) if fecho else 1e9)


def _janelas(edl: dict) -> dict:
    return {b.get("id"): (float(b["t0"]), float(b["t1"])) for b in edl.get("blocos") or [] if "t0" in b and "t1" in b}


def preco_dito(v: float, palavras: list[list]) -> float | None:
    """O instante (início da palavra) em que o preço `v` é dito em `palavras` ([t0, t1, texto]), ou None se não é dito ali.
    «9,99», «9 99», «nove e noventa e nove» e «49 centavos» valem; outro número qualquer não."""
    from motor.apoio_externo.regras import palavras_de_preco
    from motor.etapas import numero_sem_fonte as NSF
    if not palavras:
        return None
    textos = [str(w[2]) for w in palavras]
    exatas = [i for i, t in enumerate(textos) if (re.search(r"\d[.,]\d{2}(?!\d)", t) or _RE_MILHAR.search(t)) and valor(t) == round(v, 2)]
    if exatas:                                               # a palavra que É o preço («9,99»): vale ela, mesmo com outro preço antes
        return float(palavras[exatas[0]][0])
    if round(v, 4) not in {round(x, 4) for x in NSF._precos_ditos(" ".join(textos))}:
        return None
    try:
        idx = palavras_de_preco(textos)
    except Exception:  # noqa: BLE001 - sem a leitura fina, vale a primeira palavra com algarismo
        idx = []
    i = ([k for k in idx if re.search(r"\d", textos[k])] or idx or [k for k, t in enumerate(textos) if re.search(r"\d", t)] or [None])[0]
    return None if i is None else float(palavras[i][0])


def _firme(na: str, pal: list, **k) -> dict:
    """`camadas.achar` com a régua firme: abaixo de RAZAO_FIRME é «não achada»."""
    a = CAM.achar(na, pal, **k) if pal else {"achou": False}
    return a if a.get("achou") and float(a.get("razao") or 0.0) >= RAZAO_FIRME else {**a, "achou": False}


def ancorar(direcao: dict, edl: dict, *, vocabulario=None, corrigir=None) -> tuple[list[dict], list[str]]:
    """Cada produto da direção (com ou sem imagem) achado na fala do bloco dele, na ordem do filme:
    [{"bloco", "k", "item", "t", "fim", "texto"}] e os avisos dos que não foram achados."""
    pal, jan, avisos, out = _palavras(edl), _janelas(edl), [], []
    for b in (direcao or {}).get("blocos") or []:
        for k, item in enumerate((b.get("produtos") or [])[:POR_BLOCO_MAX]):
            if not isinstance(item, dict) or not str(item.get("na_palavra") or "").strip():
                continue
            j = jan.get(b.get("id"))
            a = _firme(str(item["na_palavra"]), pal, perto=j[0] if j else 0.0, janela=j, vocabulario=vocabulario, corrigir=corrigir)
            if not a.get("achou"):
                if so_texto(item):
                    avisos.append(f"produto «{item.get('nome')}» ({b.get('id')}): «{item['na_palavra']}» não foi achada na fala; ele saiu "
                                  "(texto de produto nunca entra fora da palavra)")
                continue
            out.append({"bloco": b.get("id"), "k": k, "item": item, "t": float(a["t"]), "fim": float(a["fim"]), "texto": a.get("texto")})
    out.sort(key=lambda x: x["t"])
    return out, avisos


def _singular(t: str) -> str:
    if len(t) >= 4 and t.endswith(("oes", "aes")):          # pães -> pão, limões -> limão
        return t[:-3] + "ao"
    return t[:-1] if len(t) > 3 and t.endswith("s") else t


def _dita(tok: str, ditas: set) -> bool:
    """A palavra do nome foi dita? Igual, no plural/singular, ou parecida (a transcrição erra letra de marca)."""
    r = _singular(tok)
    for d in ditas:
        rd = _singular(d)
        if r == rd or (len(r) >= 4 and len(rd) >= 4 and difflib.SequenceMatcher(None, r, rd).ratio() >= RAZAO_FIRME):
            return True
    return False


def nome_dito(nome: str, palavras: list[list], corrigir=None) -> tuple[str | None, list[str]]:
    """22/12 (conferência: «Suco Aurora Premium Zero 1 litro» ia inteiro para a tela com a fala dizendo só «suco Aurora»; a mesma
    classe do «OFERTAS IMBATÍVEIS HOJE» que ninguém disse). O nome que vai para a tela é o que a fala DIZ entre este produto e o
    próximo: (nome só com as palavras ditas, ou None se nenhuma palavra forte foi dita; as palavras que saíram).
    Palavra fraca («de», «da», «ml») fica quando as vizinhas fortes ficam."""
    ditas: set = set()
    for w in palavras:
        for txt in ([str(w[2])] + ([corrigir(str(w[2]))] if corrigir else [])):
            ditas.update(tokens(txt))
    partes = str(nome or "").split()
    forte = [bool(tokens(x)) and not all(t in _FRACAS for t in tokens(x)) for x in partes]
    fica = [f and all(_dita(t, ditas) for t in tokens(x)) for x, f in zip(partes, forte)]
    for i, x in enumerate(partes):
        if forte[i] or not tokens(x):
            continue
        antes = next((fica[j] for j in range(i - 1, -1, -1) if forte[j]), False)
        depois = next((fica[j] for j in range(i + 1, len(partes)) if forte[j]), None)
        fica[i] = antes and (depois if depois is not None else all(_dita(t, ditas) for t in tokens(x)))
    if not any(f and k for f, k in zip(forte, fica)):
        return None, [x for x in partes if tokens(x)]
    return " ".join(x for x, k in zip(partes, fica) if k), [x for x, k in zip(partes, fica) if not k and tokens(x)]


# a unidade que a fala diz logo depois do preço («34,90 o quilo», «49 centavos cada»): sem ela o preço por quilo parece o da peça.
# Vai para a tela com a palavra que foi DITA («O QUILO» para «o quilo», «O KG» só se a fala disser «kg»)
_UNIDADES = (("o quilo", "O QUILO"), ("por quilo", "O QUILO"), ("quilo", "O QUILO"), ("o kg", "O KG"), ("kg", "O KG"), ("cada", "CADA"),
             ("a unidade", "A UNIDADE"), ("unidade", "A UNIDADE"), ("o litro", "O LITRO"), ("a duzia", "A DÚZIA"), ("duzia", "A DÚZIA"))
_DE_PRECO = frozenset("r reais real centavos centavo e com por virgula um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze catorze "
                      "quinze dezesseis dezessete dezoito dezenove vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem cento".split())
UNIDADE_ATE_S = 2.5


def unidade_dita(t_preco: float, palavras: list[list]) -> str | None:
    """A unidade dita em seguida ao preço que começa em `t_preco`, ou None. Só o que vem colado: passadas as palavras do próprio
    preço, as duas seguintes."""
    toks = [t for w in palavras if t_preco - 1e-6 <= float(w[0]) < t_preco + UNIDADE_ATE_S for t in tokens(str(w[2]))]
    i = 0
    while i < len(toks) and (toks[i].isdigit() or toks[i] in _DE_PRECO):
        i += 1
    if i == 0:
        return None
    frase = " ".join(toks[i:i + 2])
    return next((rotulo for forma, rotulo in _UNIDADES if frase == forma or frase.startswith(forma + " ")), None)


def oferta_na_palavra(direcao: dict, edl: dict, *, modelo: str, props_de, som: str | None = None, vocabulario=None, corrigir=None,
                      ancorados: list[dict] | None = None) -> list[str]:
    """Põe no EDL (no lugar) o nome e o preço de cada produto SEM imagem, na palavra exata, e devolve os avisos.
    `modelo`: o estilo de preço do filme (`preco_modelo`); `props_de(modelo, texto) -> props` do kit; `som`: o som do texto de tela.
    Direção sem produto de texto: o EDL não muda um byte. Chamar ANTES da grade (`camadas.arrumar`)."""
    if not any(so_texto(x) for b in (direcao or {}).get("blocos") or [] for x in b.get("produtos") or []):
        return []
    avisos: list[str] = []
    if ancorados is None:
        ancorados, avisos = ancorar(direcao, edl, vocabulario=vocabulario, corrigir=corrigir)
    pal, fim = _palavras(edl), _fim_do_filme(edl)
    mot = edl.setdefault("motion", [])
    postos: list[float] = []
    for i, a in enumerate(ancorados):
        item = a["item"]
        if not so_texto(item):
            continue
        quem = f"produto «{item['nome']}» ({a['bloco']})"
        prox = ancorados[i + 1]["t"] if i + 1 < len(ancorados) else min(fim, a["t"] + JANELA_ULTIMO_S)
        do_produto = [w for w in pal if a["t"] - 1e-6 <= float(w[0]) < prox - 1e-6]
        dito, sobrou = nome_dito(" ".join(str(item["nome"]).split()), do_produto, corrigir)
        nome = (dito or "").upper()[:40]
        if dito is None:
            avisos.append(f"{quem}: nenhuma palavra do nome é dita entre este produto e o próximo; o nome ficou fora da tela "
                          "(texto que a fala não diz não entra)")
        elif sobrou:
            avisos.append(f"{quem}: «{' '.join(sobrou)[:60]}» não é dito na fala e saiu do nome na tela (ficou «{nome}»)")
        v = valor(item.get("preco")) if item.get("preco") else None
        t_preco = None
        if item.get("preco") and v is None:
            avisos.append(f"{quem}: «{item.get('preco')}» não é um preço legível; o preço ficou fora da tela")
        elif v is not None:
            t_preco = preco_dito(v, do_produto)
            if t_preco is None:
                avisos.append(f"{quem}: o preço {formato(v)} não foi dito entre este produto e o próximo; ficou fora da tela "
                              "(preço só entra se foi dito)")
        de = CAM.instante({"t": a["t"], "achou": True})
        teto = min(fim - 0.05, prox - 0.1 - 0.05)
        anc = {"na_palavra": str(item["na_palavra"]), "t_palavra": round(a["t"], 3), "achou": True}
        base = f"oferta_{a['bloco']}_{a['k']}"
        un = unidade_dita(t_preco, do_produto) if t_preco is not None else None
        # o preço na tela: «R$ 34,90» e, quando a fala diz, a unidade («O KG», «CADA») na linha de baixo da palavra grande
        preco_tx = formato(v) if v is not None else ""
        preco_so = (f"{preco_tx}|{un}" if modelo == "palavra_tela" else f"{preco_tx} {un}") if un else preco_tx
        # 22/12 (conferência): «juntos» sempre que o nome NÃO teria o mínimo de leitura antes de o preço entrar (antes o limite era
        # fixo em 0,6 s e, entre 0,60 e 0,65 s, o nome saía e o preço ficava sozinho)
        ate_antes_do_preco = (t_preco - CAM.ANTECIPA - CAM.FOLGA_COLISAO) if t_preco is not None else 1e9
        juntos = bool(nome) and t_preco is not None and ate_antes_do_preco - de < TEXTO_MIN
        if juntos:                                           # nome e preço ditos de uma vez: uma camada só, o preço na segunda linha
            texto = f"{nome}|{preco_tx}{' ' + un if un else ''}" if modelo == "palavra_tela" else f"{nome} · {preco_tx}{' ' + un if un else ''}"
            ate = min(de + NOME_DUR + 0.4, teto)
        else:
            texto = nome
            ate = min(de + NOME_DUR, teto, ate_antes_do_preco)
            # 22/12 (conferência da junção; filme real: uma palavra sozinha 0,54 s entre o nome e o preço): o vão curto entre o nome
            # e o preço do mesmo produto deixava uma palavra de legenda piscando. O nome fica até o preço entrar
            if t_preco is not None and 0 < ate_antes_do_preco - ate < NOME_ATE_PRECO_S:
                ate = min(ate_antes_do_preco, teto)
        if not nome:
            pass                                             # o aviso já foi dado: nome que a fala não diz
        elif ate - de < TEXTO_MIN:
            avisos.append(f"{quem}: não sobram {str(TEXTO_MIN).replace('.', ',')} s para o nome antes do que vem depois; o nome saiu")
            juntos = False                                   # o preço dito não sai junto com o nome que não coube
        else:
            mot.append({"id": base, "modelo": modelo, "de": round(de, 3), "ate": round(ate, 3), "props": props_de(modelo, texto), "ancora": anc})
            if som and isinstance(edl.get("sfx"), list):
                edl["sfx"].append({"t": round(de, 3), "som": som, "g": -12, "pan": 0})
        if t_preco is not None and not juntos:
            de_p = max(0.0, t_preco - CAM.ANTECIPA)
            ate_p = min(de_p + PRECO_DUR, teto)
            if ate_p - de_p < TEXTO_MIN:
                avisos.append(f"{quem}: não sobram {str(TEXTO_MIN).replace('.', ',')} s para o preço antes do próximo produto; o preço saiu")
            else:
                mot.append({"id": base.replace("oferta_", "preco_"), "modelo": modelo, "de": round(de_p, 3), "ate": round(ate_p, 3),
                            "props": props_de(modelo, preco_so),
                            "ancora": {"na_palavra": formato(v), "t_palavra": round(t_preco, 3), "achou": True}})
                postos.append(v)
        elif juntos:
            postos.append(v)
    # o preço que a direção TAMBÉM escreveu como texto de tela não aparece duas vezes: fica o da palavra exata
    if postos:
        for m in [m for m in mot if str(m.get("id") or "").startswith("texto_") and m.get("modelo") in MODELOS_TEXTO]:
            pr = m.get("props") if isinstance(m.get("props"), dict) else {}
            txt = str(pr.get("titulo") or pr.get("texto") or "")
            if e_preco(txt) and valor(txt) in postos:
                CAM.tirar(edl, m)
                avisos.append(f"{m.get('id')} («{txt}») saiu: o mesmo preço já entra na palavra exata, no estilo de preço do filme")
        mot = edl["motion"]
    mot.sort(key=lambda x: float(x["de"]))
    return avisos


# ---------------------------------------------------------------- placar: contador de itens e cronômetro
_CONTAGEM = {"um": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11,
             "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
             "vinte": 20}
CONTAGEM_PAUSA_S = 0.3               # numeral com esta pausa do lado é dito sozinho (a transcrição nem sempre traz a pontuação)
_SEGUE_NUMERO = frozenset("e reais real centavos centavo com virgula por de ml l kg g litro litros gramas quilo quilos".split())


def contagem_falada(palavras: list[list], de: float, ate: float, total: int) -> list[tuple[float, int, str]]:
    """Os numerais ditos SOZINHOS entre `de` e `ate` («Quatro!», «Seis!»): a contagem que o locutor fala no meio da lista.
    [(instante, valor, palavra)]. Sozinho = frase de uma palavra só: começa com maiúscula, vem depois de pausa ou de ponto final, e
    a palavra seguinte começa outra frase (maiúscula, pausa ou fim). Número dentro de frase («tem 10 preços», «200 ml», «2,99»,
    «dois reais») não é contagem. Lê de 1 a 20 por extenso e o algarismo até `total`."""
    pal = [w for w in palavras if w and len(w) >= 3]
    out = []
    for i, w in enumerate(pal):
        t = float(w[0])
        if not de - 1e-6 <= t < ate:
            continue
        cru = str(w[2]).strip()
        tk = tokens(cru)
        if len(tk) != 1 or re.search(r"\d[.,]\d", cru):
            continue
        n = int(tk[0]) if tk[0].isdigit() else _CONTAGEM.get(tk[0])
        if not n or (tk[0].isdigit() and not 1 <= n <= max(1, total)):
            continue                                         # algarismo solto acima do total é outra coisa; «Onze!» por extenso é contagem
        ant, seg = (pal[i - 1] if i else None), (pal[i + 1] if i + 1 < len(pal) else None)
        maiuscula = lambda x: str(x).strip()[:1].isupper()       # noqa: E731
        antes = ant is None or t - float(ant[1]) >= CONTAGEM_PAUSA_S or bool(re.search(r"[.!?…]$", str(ant[2]).strip())) or \
            (not tk[0].isdigit() and maiuscula(cru))
        depois = seg is None or float(seg[0]) - float(w[1]) >= CONTAGEM_PAUSA_S or bool(re.search(r"[.!?…]$", cru)) or maiuscula(seg[2])
        if seg is not None and not maiuscula(seg[2]) and float(seg[0]) - float(w[1]) < 1.0 \
                and (set(tokens(str(seg[2]))) & _SEGUE_NUMERO or re.search(r"^\d", str(seg[2]).strip())):
            depois = False                                   # «Dois... e noventa e nove», «dois reais»: é preço ou medida, não contagem
        if antes and depois:
            out.append((t, n, cru))
    return out


def placar(direcao: dict, edl: dict, *, cor: str | None = None, vocabulario=None, corrigir=None, ancorados: list[dict] | None = None,
           fora_da_conta: list | None = None) -> list[str]:
    """`direcao.lista` vira a camada `placar` do kit, no lugar, e devolve os avisos. Sem `lista`: nada muda.
    `fora_da_conta`: lista de quem chamou; quando o contador sai porque a fala conta diferente, recebe as contagens que não batem
    [(instante, valor, palavra)], para o resolvedor tentar aparar as que estão na ponta de uma fala."""
    lista = (direcao or {}).get("lista")
    if not isinstance(lista, dict):
        return []
    avisos: list[str] = []
    pal, fim = _palavras(edl), _fim_do_filme(edl)
    if not pal:
        return ["placar: filme sem fala; não há palavra onde contar os itens e ele ficou de fora"]
    itens = [str(x).strip() for x in lista.get("itens") or [] if str(x or "").strip()]
    marcos: list[float] = []
    if itens:
        t_ant = 0.0
        for n, na in enumerate(itens, 1):
            a = _firme(na, pal, perto=t_ant, janela=(t_ant, fim), vocabulario=vocabulario, corrigir=corrigir)
            if not a.get("achou") or float(a["t"]) < t_ant - 1e-6:
                return avisos + [f"placar: o item {n} («{na}») não foi achado na fala depois do item {n - 1}; o contador ficou de fora "
                                 "(só entra com todos os itens, na ordem em que são ditos)"]
            marcos.append(float(a["t"]))
            t_ant = float(a["fim"])
    else:
        if ancorados is None:
            ancorados, _ = ancorar(direcao, edl, vocabulario=vocabulario, corrigir=corrigir)
        marcos = [a["t"] for a in ancorados]
        n_dir = sum(1 for b in direcao.get("blocos") or [] for x in (b.get("produtos") or [])[:POR_BLOCO_MAX]
                    if isinstance(x, dict) and str(x.get("na_palavra") or "").strip())
        if n_dir != len(marcos):
            return avisos + [f"placar: {n_dir - len(marcos)} dos {n_dir} produtos da lista não foram achados na fala; o contador ficou de fora "
                             "(só entra com todos os itens)"]
    try:
        total = int(lista.get("total") or len(marcos))
    except (TypeError, ValueError):
        total = len(marcos)
    if not marcos or total != len(marcos) or any(b <= a for a, b in zip(marcos, marcos[1:])):
        return avisos + [f"placar: a lista promete {total} itens e a fala do filme tem {len(marcos)} na ordem; o contador ficou de fora "
                         "(contador que não fecha a conta não entra)"]
    from motor.etapas.montagem import texto_caixas as TC
    tempo = None
    t_ini = marcos[0] - 0.1
    if str(lista.get("comeca_em") or "").strip():
        a = _firme(str(lista["comeca_em"]), pal, perto=0.0, janela=(0.0, marcos[0]), vocabulario=vocabulario, corrigir=corrigir)
        if a.get("achou") and float(a["fim"]) <= marcos[0] + 1e-6:
            t_ini = float(a["fim"])
        else:
            avisos.append(f"placar: «{lista['comeca_em']}» não foi achada antes do primeiro item; o relógio começa no primeiro item")
    jan = _janelas(edl)
    t_fim = t_bloco = min(fim, next((j[1] for j in jan.values() if j[0] - 1e-6 <= marcos[-1] < j[1]), marcos[-1] + 3.0))
    # 22/12 (conferência; filme real: 67 s até o fim do bloco, cerca de 60 até o 10º preço): o desafio acaba quando o ÚLTIMO PREÇO é dito.
    # A despedida que vem depois, no mesmo bloco, não é tempo de desafio. Sem preço dito no último item, vale o fim do bloco.
    if not itens and ancorados and ancorados[-1]["item"].get("preco"):
        ult = ancorados[-1]
        v = valor(ult["item"]["preco"])
        do_ultimo = [w for w in pal if ult["t"] - 1e-6 <= float(w[0]) < min(fim, ult["t"] + JANELA_ULTIMO_S)]
        tp = preco_dito(v, do_ultimo) if v is not None else None
        if tp is not None:
            t_fim = min(t_bloco, next((float(w[1]) for w in do_ultimo if abs(float(w[0]) - tp) < 1e-6), tp) + PLACAR_PRECO_S)
    # 22/12 (conferência barrou; filme real: a direção cortou o 5º item e a fala seguiu contando, «Seis» com a tela em 5/10): a contagem
    # que o locutor fala sozinha TEM de bater com o contador. Dois jeitos de contar valem, um por filme: o número depois do item
    # («...12,99. Quatro!») ou antes dele («Cinco! Arroz...», e aí o contador sobe na própria palavra). Qualquer outra coisa: sem contador.
    soltas = contagem_falada(pal, min(t_ini, marcos[0]), max(t_bloco, marcos[-1] + PLACAR_SAIDA_S), total)
    if soltas:
        na_tela = lambda t: sum(1 for m in marcos if m <= t + 1e-6)      # noqa: E731
        depois = [n == na_tela(t) for t, n, _ in soltas]
        antes = [n == na_tela(t) + 1 for t, n, _ in soltas]
        if all(antes):
            for t, n, _ in soltas:
                marcos[n - 1] = min(marcos[n - 1], t)
        elif not all(depois):
            regua = depois if depois[0] or not antes[0] else antes       # o jeito de contar é o da primeira contagem dita
            t, n, txt = next(x for x, ok in zip(soltas, regua) if not ok)
            if fora_da_conta is not None:
                fora_da_conta.extend(x for x, ok in zip(soltas, regua) if not ok)
            return avisos + [f"placar: a fala conta «{txt}» em {_br(t)} s e o contador mostraria {na_tela(t)}/{total} ali (falta um item da "
                             f"lista antes dessa palavra, ou a contagem saiu da ordem); o contador ficou de fora. Corte o «{txt}» de "
                             f"{_br(t)} s ou devolva o item que falta"]
    # contador no canto esquerdo e relógio no direito (duas camadas): os cantos do topo ficam fora da zona do rosto de quem fala
    props: dict = {"total": total, "marcos": [round(t, 3) for t in marcos], "cor": cor or "ambar", "mostra": "contador", "lado": "esquerda",
                   "tam": TC.PLACAR_TAM_CANTOS}
    if soltas:                                               # a contagem dita que o contador mostra: a legenda não a desenha (`contagem_do_placar`)
        props["contagem"] = [round(t, 3) for t, _, _ in soltas]
    try:
        limite = float(lista.get("tempo_s") or 0)
    except (TypeError, ValueError):
        limite = 0.0
    if limite > 0:
        if t_fim - t_ini > limite + PLACAR_FOLGA_S:
            avisos.append(f"placar: o trecho do desafio dura {_br(t_fim - t_ini)} s no filme e o prometido são {_br(limite)} s; o relógio ficou de "
                          f"fora (mostraria o tempo estourado) e entrou só o contador. Para ter o relógio, corte {_br(t_fim - t_ini - limite)} s "
                          "entre o começo do desafio e o último preço dito")
        else:
            tempo = {"de": round(t_ini, 3), "ate": round(min(t_fim, t_ini + limite), 3), "limite": limite}
    de = max(0.0, t_ini - 0.3)
    # 22/12 (conferência; filme real: 10/10 e 0:00 parados de 63,8 a 70,6 s, com a pessoa falando da despedida): com o último preço
    # dito, as placas saem PLACAR_FECHO_S depois dele. Sem preço dito no último item (t_fim == t_bloco) vão até o fim do bloco, como antes
    ate = min(fim - 0.05, max(min(t_bloco, t_fim + PLACAR_FECHO_S), marcos[-1] + PLACAR_SAIDA_S) + 0.3)
    if ate - de < 1.5:
        return avisos + ["placar: não sobra tempo de tela para o contador antes do fecho; ele ficou de fora"]
    camadas = [{"id": "placar", "modelo": "placar", "de": round(de, 3), "ate": round(ate, 3), "props": props}]
    if tempo:
        camadas.append({"id": "placar_relogio", "modelo": "placar", "de": round(de, 3), "ate": round(ate, 3),
                        "props": {"total": total, "tempo": tempo, "cor": cor or "ambar", "mostra": "relogio", "lado": "direita", "tam": TC.PLACAR_TAM_CANTOS}})
    mot = edl.setdefault("motion", [])
    # a etiqueta do topo que cruzaria uma placa desce para baixo dela (o placar fica o desafio inteiro: nada espera por ele)
    W, H = CAM._fmt(edl)
    for camada in camadas:
        cx = TC.caixa_placar(camada["props"], W, H)
        for m in mot:
            if m.get("modelo") == "rotulo" and CAM._junto(m, camada) > CAM.TOL_TEMPO and TC.sobrepoe(TC.caixa_rotulo(m.get("props") or {}, W), cx):
                m["props"]["y"] = round(cx[3] + 14)
    mot.extend(camadas)
    mot.sort(key=lambda x: float(x["de"]))
    return avisos


def _numeral(txt) -> bool:
    tk = tokens(str(txt))
    return len(tk) == 1 and (tk[0].isdigit() or tk[0] in _CONTAGEM)


def contagem_do_placar(edl: dict, pal: list) -> set:
    """22/12 (conferência da junção; item 3 da reprovação: «palavra de contagem solta na legenda: vira contador ou sai»). Os índices,
    em `pal`, das contagens soltas que o CONTADOR conferiu e mostra (`placar.props.contagem`, os instantes). Só com o contador no ar
    (a grade ou `conferir_placar` podem tê-lo tirado). `sentido.sequencia_de_contagem` só tira a contagem com dois números ou mais:
    no filme real, cortado o «Seis», sobrava o «Quatro» numa página de 0,47 s junto com o 4/10 na tela."""
    cont = next((m for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("id") == "placar" and m.get("modelo") == "placar"), None)
    try:
        ts = [float(t) for t in ((cont or {}).get("props") or {}).get("contagem") or []]
    except (TypeError, ValueError):
        return set()
    return {k for k, w in enumerate(pal) if _numeral(w[2]) and any(abs(float(w[0]) - t) < 0.02 for t in ts)} if ts else set()


def sem_sobra_de_produto(edl: dict, pal: list, marcas=(), cobre=("palavra_tela", "palavra_cores", "palavra_contorno"), justa: float = 0.25) -> list:
    """22/12 (conferência da junção; item 2 da reprovação: legenda quebrada no meio do sentido; «nada piscando»). O nome e o preço
    na palavra grande SÃO a legenda daquele instante: as palavras ditas sob eles não são desenhadas. O que sobrava da MESMA frase
    de um lado ou do outro ficava solto e piscava: «SOMENTE» 0,54 s entre o nome e o preço, a pergunta sem a última palavra, o
    «TEM» antes do nome («tem queijo coalho»). Sobra = o pedaço visível de uma frase (sem fim de frase nem pausa no meio) colado numa palavra
    que o nome ou o preço cobrem, com até SOBRA_PALAVRAS palavras em menos de SOBRA_S: sai da tela (continua em `legendas.palavras`
    para o QA). A frase inteira que vem antes ou depois («Tá na ação do dia.») fica. `pal`: as palavras que a legenda vai desenhar,
    em ordem; `cobre`: os modelos que cobrem a legenda (`overlay.COBRE_LEGENDA`); `justa`: `overlay.CINETICA_JUSTA`.
    Filme sem `oferta_*`/`preco_*` que cobre a legenda: a mesma lista."""
    from motor.etapas.montagem import sentido as S
    capas = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or []
             if isinstance(m, dict) and m.get("modelo") in cobre and str(m.get("id") or "").startswith(("oferta_", "preco_"))]
    if not capas or not pal:
        return pal
    ws = [S._v(w) for w in pal]
    L = S.limites(ws, marcas)                                 # 2 e 3 = fim de frase ou pausa antes da palavra k
    sob = [any(a - justa - 1e-6 <= w[1] < b for a, b in capas) for w in ws]
    fora: set = set()
    k = 0
    while k < len(ws):
        if sob[k]:
            k += 1
            continue
        j = k
        while j + 1 < len(ws) and not sob[j + 1] and L[j + 1] < 2:
            j += 1
        colada = (k > 0 and sob[k - 1] and L[k] < 2) or (j + 1 < len(ws) and sob[j + 1] and L[j + 1] < 2)
        if colada and j - k + 1 <= SOBRA_PALAVRAS and ws[j][2] - ws[k][1] < SOBRA_S:
            fora.update(range(k, j + 1))
        k = j + 1
    return [w for i, w in enumerate(pal) if i not in fora] if fora else pal


def conferir_placar(edl: dict) -> list[str]:
    """22/12 (conferência barrou): DEPOIS da grade. O contador tem de estar no ar do primeiro item ao último (entrar atrasado só se
    for antes do segundo) e sair PLACAR_SAIDA_S depois do último; o relógio, até o fim do tempo. A grade não corta o placar (quem
    cruza a placa desce, encolhe ou sai), mas qualquer passo que o encurte cai aqui: contador que some no meio da lista é pior que
    nenhum, e ele sai inteiro, com aviso. Sem o contador o relógio sai junto. No lugar; devolve os avisos."""
    mot = edl.get("motion")
    if not isinstance(mot, list):
        return []
    avisos = []
    cont = next((m for m in mot if m.get("id") == "placar" and m.get("modelo") == "placar"), None)
    rel = next((m for m in mot if m.get("id") == "placar_relogio" and m.get("modelo") == "placar"), None)
    if cont is not None:
        marcos = [float(x) for x in (cont.get("props") or {}).get("marcos") or []]
        ok = bool(marcos) and float(cont["de"]) < (marcos[1] if len(marcos) > 1 else marcos[0] + 0.5) and \
            float(cont["ate"]) >= marcos[-1] + PLACAR_SAIDA_S - 0.05
        if not ok:
            CAM.tirar(edl, cont)
            avisos.append(f"placar saiu inteiro: ficaria no ar de {_br(float(cont['de']))} a {_br(float(cont['ate']))} s e a lista vai de "
                          f"{_br(marcos[0]) if marcos else '?'} a {_br(marcos[-1]) if marcos else '?'} s (contador que não fecha a conta não entra)")
            cont = None
    if rel is not None and cont is not None and abs(float(rel["de"]) - float(cont["de"])) > 1e-6:
        rel["de"] = cont["de"] = max(float(rel["de"]), float(cont["de"]))       # as duas placas entram juntas (o título do gancho atrasa uma só)
    if rel is not None:
        tp = (rel.get("props") or {}).get("tempo") or {}
        try:
            ok = cont is not None and float(rel["ate"]) >= float(tp["ate"]) - 0.05 and float(rel["de"]) < float(tp["ate"]) - 3.0
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            CAM.tirar(edl, rel)
            avisos.append("o relógio do placar saiu: " + ("sem o contador ele não fica" if cont is None else "ele sairia antes de o tempo acabar"))
    return avisos


def _br(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


# ---------------------------------------------------------------- etiqueta do topo em tamanho de celular
def rotulos_de_celular(edl: dict) -> None:
    """22/12 (item 6 da reprovação): o rótulo saía com o corpo padrão do kit, 30 px (letra de 22 px no quadro de 1920, menos da
    metade da menor palavra da legenda). Agora 56 px; título que não cabe em uma linha desce até 44 antes de quebrar. Quem já
    traz `tam` (aviso legal, estilo próprio) fica com o dele."""
    from motor.etapas.montagem import texto_caixas as TC
    W, _ = CAM._fmt(edl)
    for m in edl.get("motion") or []:
        pr = m.get("props")
        if m.get("modelo") != "rotulo" or not isinstance(pr, dict) or pr.get("tam"):
            continue
        tam = ROTULO_TAM
        while tam > ROTULO_TAM_MIN and TC.caixa_rotulo({**pr, "tam": tam + 1}, W)[2] >= W - TC.ZONA["direita"] - 0.5:
            tam -= 2
        pr["tam"] = tam
        if pr.get("sub") and not pr.get("tamSub"):
            pr["tamSub"] = ROTULO_SUB


# ---------------------------------------------------------------- o nome do produto só em cima do produto certo
# 23/12 (açougue v23, 38,8 s: «CONTRAFILÉ» grande em cima da peça vizinha, com o contrafilé etiquetado atrás; leu como rótulo trocado).
# Com a pessoa em quadro o texto é a fala dela. No close do balcão ele vira etiqueta do que está embaixo: só entra com certeza.
NOME_EM_TELA = ("rotulo", "palavra_tela", "palavra_cores", "carimbo")
PONTO_VALE_S = 1.5                   # o `ponto` do produto é o do meio do momento: longe disso a câmera já andou
NOME_MIN_S = 1.0                     # o nome que só cabe num pedaço do tempo dele precisa disto para ser lido
_VARIOS = re.compile(r"\b(pecas|carnes|cortes|produtos|itens|opcoes|vari[oa]s|divers[oa]s)\b")
_MESMO_CORTE = {"chadefora": "coxaoduro", "chadedentro": "coxaomole"}


def _nomes_de_produto(texto) -> set[str]:
    """Os produtos que o texto nomeia, cada um numa palavra só («Contra Filé» e «contrafilé» são o mesmo; chã de fora é o coxão duro)."""
    from motor.apoio_externo import prateleira
    from motor.etapas import texto_dito as TD
    ws, out, i, pt = TD._palavras(str(texto or "")), set(), 0, prateleira.catalogo()["indice"]["pt"]
    while i < len(ws):
        n = 1
        for k in (4, 3, 2):
            junto, corte = "".join(ws[i:i + k]), pt.get(tuple(prateleira._tokens(" ".join(ws[i:i + k])))) == "corte_boi"
            if i + k <= len(ws) and (corte or TD.raiz(junto) in TD.VAREJO):
                out.add(_MESMO_CORTE.get(junto, junto) if corte else TD.raiz(junto))
                n = k
                break
        else:
            if TD.raiz(ws[i]) in TD.VAREJO:
                out.add(TD.raiz(ws[i]))
        i += n
    return out


def _y_na_tela(p: dict, t: float, ponto: dict, proporcao: float, fmt: tuple[int, int]) -> float | None:
    """A altura (fração da tela) do `ponto` do quadro da gravação no instante `t` do plano; None quando ele cai fora do miolo da tela."""
    e = p.get("enquadre") or [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]
    k = min(1.0, max(0.0, (t - float(p["t0"])) / max(1e-6, float(p["t1"]) - float(p["t0"]))))
    z, cx, cy = (float(e[0][i]) + (float(e[-1][i]) - float(e[0][i])) * k for i in (1, 2, 3))
    tela = fmt[0] / fmt[1]
    lw, lh = (min(1.0, tela / proporcao) / z, min(1.0, proporcao / tela) / z)      # a janela da tela, em fração da gravação
    x = (float(ponto["x"]) - min(max(cx - lw / 2, 0.0), 1.0 - lw)) / lw
    y = (float(ponto["y"]) - min(max(cy - lh / 2, 0.0), 1.0 - lh)) / lh
    return round(y, 3) if 0.25 <= x <= 0.75 and 0.15 <= y <= 0.85 else None


def _sobre_o_que(p: dict, t: float, nomes: set, analise_de) -> tuple[str, float | None]:
    """O que o nome teria embaixo no instante `t` do plano: («certo», altura do produto ou None), («errado», None), («incerto», None) ou
    («fala», None) quando não é close de produto (pessoa em quadro, momento de fala, material sem leitura)."""
    an = analise_de(p.get("fonte")) if p.get("origem") != "apoio" else None
    if not isinstance(an, dict):
        return "fala", None
    s = float(p["s0"]) + (t - float(p["t0"])) * float(p.get("vel") or 1.0)
    m = next((m for m in (an.get("visao") or {}).get("momentos") or [] if isinstance(m, dict)
              and float(m.get("t0") or 0) <= s < float(m.get("t1") or 0)), None)
    if m is None or (m.get("tipo") != "produto" and not m.get("aparece")):
        return "fala", None
    pessoa = any(abs(float(r.get("t") or -9) - s) <= 0.6 and any(len(c) >= 4 and float(c[2]) >= ROSTO_MIN and float(c[3]) >= ROSTO_MIN for c in r.get("caixas") or [])
                 for r in (an.get("sinais") or {}).get("rostos") or [] if isinstance(r, dict))
    if pessoa:
        return "fala", None
    vistos = _nomes_de_produto(" · ".join(str(m.get(k) or "") for k in ("desc", "produto", "texto_tela")))
    if vistos and not vistos & nomes:
        return "errado", None
    mi = an.get("midia") or {}
    if isinstance(m.get("ponto"), dict) and _nomes_de_produto(m.get("produto")) & nomes and mi.get("w") and mi.get("h") \
            and abs(s - (float(m["t0"]) + float(m["t1"])) / 2) <= PONTO_VALE_S:
        y = _y_na_tela(p, t, m["ponto"], float(mi["w"]) / float(mi["h"]), p.get("_fmt") or (1080, 1920))
        return ("certo", y) if y is not None else ("incerto", None)
    if vistos == nomes and not _VARIOS.search(_plano(m.get("desc"))):
        return "certo", None
    return "incerto", None


def _volta_para_quem_diz(edl: dict, p: dict) -> bool:
    """O apoio em cima da hora em que o nome é dito sai, e volta o take da própria fala (em sincronia: é ali que quem fala aponta o
    produto). O plano novo fica com o mesmo id, que os efeitos citam. False quando não há take da fala para voltar."""
    from motor.etapas import conserto_local as CL
    antes = edl["planos"]
    if p.get("janela") or not CL.tirar_plano(edl, p["id"]):
        return False
    novos = [q for q in edl["planos"] if str(q["id"]).startswith(f"{p['id']}p") and not any(q is x for x in antes)]
    maior = max(novos, key=lambda q: float(q["t1"]) - float(q["t0"]))
    maior["id"] = p["id"]
    for q in [q for q in novos if q is not maior and float(q["t1"]) - float(q["t0"]) < CENA_MIN_S]:      # a lasca do apoio na ponta seria um pisca
        if abs(float(q["t0"]) - float(maior["t1"])) < 1e-3:
            maior["t1"] = q["t1"]
        elif abs(float(q["t1"]) - float(maior["t0"])) < 1e-3:
            maior["s0"] = round(max(0.0, float(maior["s0"]) - (float(maior["t0"]) - float(q["t0"])) * float(maior.get("vel") or 1.0)), 4)
            maior["t0"] = q["t0"]
        else:
            continue
        edl["planos"] = [x for x in edl["planos"] if x is not q]
    return True


ADIANTA_S, FICA_S = 1.6, 0.6         # até onde o close do produto anda para a palavra dele, e o que sobra do plano de quem fala


def adiantar_produto(edl: dict, analise_de) -> list[str]:
    """23/12 (açougue, 9,7 s): o nome do produto, gigante, sobre quem fala, com o balcão vazio, e o produto só aparecia 1,3 s depois. Quando o plano
    seguinte é a cobertura que mostra o produto escrito na tela, o corte dela vem para a palavra dita. No lugar; -> avisos."""
    avisos, planos = [], edl.get("planos") or []
    for m in edl.get("motion") or []:
        pr = m.get("props")
        nomes = _nomes_de_produto(str(pr.get("titulo") or pr.get("texto") or "")) if m.get("modelo") in NOME_EM_TELA and isinstance(pr, dict) else set()
        i = next((i for i, p in enumerate(planos[:-1]) if float(p["t0"]) <= float(m.get("de") or 0) < float(p["t1"])), None) if nomes else None
        if i is None:
            continue
        p, q, t = planos[i], planos[i + 1], float(m["de"])
        anda, vel, an = float(q["t0"]) - t, float(q.get("vel") or 1.0), analise_de(q.get("fonte")) if q.get("origem") != "apoio" else None
        if not 0.15 < anda <= ADIANTA_S or t - float(p["t0"]) < FICA_S or not isinstance(an, dict) or any(x.get("rampa") or x.get("janela") for x in (p, q)):
            continue
        emenda = lambda v, x: v.get("fonte") == x.get("fonte") and abs((float(v["s0"]) - float(v["t0"])) - (float(x["s0"]) - float(x["t0"]))) < 0.1      # noqa: E731
        mostra = lambda x, s: next((k for k in (an.get("visao") or {}).get("momentos") or [] if float(k.get("t0") or 0) <= s < float(k.get("t1") or 0)      # noqa: E731, B023
                                    and k.get("tipo") == "produto" and _nomes_de_produto(str(k.get("desc") or "")) & nomes), None)      # noqa: B023
        k, leva = mostra(q, float(q["s0"]) + 0.2), (float(q["t1"]) - t) * vel
        if k is None or any(emenda(v, q) and float(v["t0"]) < float(q["t1"]) and float(v["t1"]) > float(q["t0"]) for v in edl.get("voz") or []):
            continue
        lim = min(float(k["t1"]) + 0.5, float((an.get("midia") or {}).get("duracao") or 0) - 0.1)
        s0 = max(float(k["t0"]), min(float(q["s0"]), lim - leva))
        a0, a1 = float(q["s0"]), float(q["s0"]) + (float(q["t1"]) - float(q["t0"])) * vel      # o que já estava no filme; no resto, nada de boca falando
        troca = [(float(q["t0"]), t)]
        if s0 + leva > lim + 1e-6 or any(min(b, y) - max(a, x) > 0.05 for a, b in _boca_falando(an) for x, y in ((s0, a0), (a1, s0 + leva))):
            # 23/12 (noite): esticar traria a boca falando outra coisa. A cobertura vem inteira para a palavra, e quem fala volta mais cedo, em sincronia
            r = planos[i + 2] if i + 2 < len(planos) else None
            fim = round(t + float(q["t1"]) - float(q["t0"]), 4)
            if r is None or r.get("rampa") or r.get("janela") or abs(float(r["t0"]) - float(q["t1"])) > 0.02 \
                    or not any(emenda(v, r) and float(v["t0"]) - 0.02 <= fim and float(v["t1"]) >= float(r["t0"]) - 0.02 for v in edl.get("voz") or []):
                continue
            s0, troca = float(q["s0"]), [*troca, (float(q["t1"]), fim)]
            r["s0"] = round(float(r["s0"]) - (float(r["t0"]) - fim) * float(r.get("vel") or 1.0), 4)
            r["t0"] = q["t1"] = fim
            kf = r.get("enquadre") or []
            if kf and max(k[1] for k in kf) > 1.02:             # o quadro foi medido no pedaço de antes: no que entrou agora ele cortaria o rosto
                r["enquadre"] = [[0, 1.0, *kf[0][2:4]], [1, 1.04, *kf[0][2:4]]]
        for lista in ("fx", "sfx"):
            for x in edl.get(lista) or []:
                novo = next((b for a, b in troca if abs(float(x.get("t") or -9) - a) < 0.05), None)
                if novo is not None:
                    x["t"] = round(novo, 3)
        p["t1"], q["t0"], q["s0"] = t, t, round(s0, 4)
        avisos.append(f"o plano {q['id']} entrou {_br(anda)} s antes: mostra o que «{pr.get('titulo') or pr.get('texto')}» diz")
    return avisos


def nome_no_produto_certo(edl: dict, analise_de) -> list[str]:
    """O texto de tela que nomeia um produto só fica onde a leitura do material garante que é ele: com quem fala em quadro, em cima do
    `ponto` do produto, ou num close que só mostra ele. Em close de outro produto, ou de vários sem saber qual é qual: o apoio que cobria a
    fala sai e volta o take em que o nome é dito (`_volta_para_quem_diz`), só quando ali o nome ganha NOME_MIN_S de certeza; sem isso o
    apoio fica, e o nome fica só no pedaço certo do tempo dele ou sai (a legenda, que ele cobria, volta a dizer a palavra).
    `analise_de(fonte)` -> análise ou None.
    No lugar; -> avisos."""
    avisos = []
    fmt = CAM._fmt(edl)
    for m in list(edl.get("motion") or []):
        pr = m.get("props")
        if m.get("modelo") not in NOME_EM_TELA or not isinstance(pr, dict):
            continue
        txt = str(pr.get("titulo") or pr.get("texto") or "")
        nomes = _nomes_de_produto(txt)
        if not nomes or e_preco(txt):
            continue                                         # (o nome que divide a camada com o preço diz de quem é o preço)
        fora = ("errado",) if str(m.get("id") or "").startswith("oferta_") else ("errado", "incerto")
        de, ate = float(m["de"]), float(m["ate"])
        n = max(3, round((ate - de) / 0.1))

        def ler(de=de, ate=ate, n=n, nomes=nomes) -> list[tuple]:
            out = []
            for i in range(n):
                t = de + (i + 0.5) * (ate - de) / n
                p = next((p for p in edl.get("planos") or [] if float(p["t0"]) <= t < float(p["t1"])), None)
                out.append((t, *(_sobre_o_que({**p, "_fmt": fmt}, t, nomes, analise_de) if p else ("fala", None)), p))
            return out

        passo = (ate - de) / n

        def certo(serie, de=de, ate=ate, passo=passo, fora=fora) -> tuple[float, float, float]:
            """O maior trecho seguido em que o nome está certo: (duração, de, até)."""
            melhor, ini = (0.0, de, de), None
            for i, x in enumerate([*serie, (ate, fora[0], None, None)]):
                if x[1] not in fora:
                    ini = de + i * passo if ini is None else ini
                elif ini is not None:
                    fim = de + i * passo
                    melhor, ini = max(melhor, (fim - ini, ini, fim)), None
            return melhor
        serie = de_antes = ler()
        planos, trocas = edl.get("planos"), []
        for p in {x[3]["id"]: x[3] for x in serie if x[1] in fora and x[3]}.values():
            guardado, antes = edl["planos"], sum(x[1] == "errado" for x in serie)
            if not _volta_para_quem_diz(edl, p):
                continue
            nova = ler()
            if sum(x[1] == "errado" for x in nova) > antes:
                edl["planos"] = guardado                       # o take da fala mostra outro produto: fica como estava
                continue
            serie = nova
            trocas.append(f"apoio do plano {p['id']} saiu: enquanto a fala diz «{txt}» a tela mostra o take de quem diz")
        if trocas and certo(serie)[0] < NOME_MIN_S - 1e-6:
            edl["planos"], serie, trocas = planos, de_antes, []     # nem o take da fala dá certeza: o filme não perde a imagem à toa
        avisos += trocas
        ruins = [x for x in serie if x[1] in fora]
        ys = [x[2] for x in serie if x[2] is not None]
        if ys and not ruins and m["modelo"] != "rotulo":
            pr["y"] = round(sum(ys) / len(ys), 3)              # em cima dele, não na altura de sempre
        if not ruins:
            continue
        melhor = certo(serie)
        porque = "a imagem ali é de outro produto" if any(x[1] == "errado" for x in ruins) else "a imagem ali mostra mais de uma peça e a leitura não diz qual é a dele"
        if melhor[0] >= NOME_MIN_S:
            if abs(melhor[1] - de) > 1e-6:
                CAM._mover_som(edl, m, melhor[1])
            m["de"], m["ate"] = round(melhor[1], 3), round(melhor[2], 3)
            avisos.append(f"{m.get('id')} («{txt}») fica só de {_br(melhor[1])} a {_br(melhor[2])} s: no resto do tempo {porque}")
        else:
            CAM.tirar(edl, m)
            avisos.append(f"{m.get('id')} («{txt}») saiu: {porque}; a legenda diz a palavra")
    return avisos + _legenda_no_produto(edl, analise_de)


LEGENDA_ALTO_Y = 0.2                 # logo abaixo do topo da zona segura: no close da bancada é parede, não peça


def _produtos_na_legenda(edl: dict):
    """Cada produto que a legenda diz: (palavras dele, texto, {produto})."""
    pal = [w for w in (edl.get("legendas") or {}).get("palavras") or [] if len(w) >= 3]
    dito = lambda a, b: " ".join(str(w[2]) for w in pal[a:b])      # noqa: E731
    i = 0
    while i < len(pal):
        k = next((k for k in (1, 2, 3, 4) if i + k <= len(pal) and _nomes_de_produto(dito(i, i + k)) - _nomes_de_produto(dito(i + 1, i + k))), 0)
        if k:
            yield pal[i:i + k], dito(i, i + k), _nomes_de_produto(dito(i, i + k))
        i += max(1, k)


def _legenda_sobe(edl: dict, p: dict, ws: list) -> bool:
    """A legenda do plano vai para o alto da tela e o nome do produto sai no tamanho das outras palavras. False: já estava, ou há outro texto lá."""
    lg = edl["legendas"]
    grande = [w for w in ws if len(w) > 3 and w[3]]
    for w in grande:
        w[3] = 0
    a, b = round(float(p["t0"]), 3), round(float(p["t1"]), 3)
    if any(x[2] <= LEGENDA_ALTO_Y and x[0] <= a and x[1] >= b for x in lg.get("y_trechos") or []) or any(
            m.get("modelo") in (*NOME_EM_TELA, "gancho", "chip") and float(m["de"]) < b and float(m["ate"]) > a for m in edl.get("motion") or []):
        return bool(grande)
    from motor.etapas.montagem.rostos import _trocar_y_do_plano
    lg["y_trechos"] = _trocar_y_do_plano(lg.get("y_trechos") or [], a, b, LEGENDA_ALTO_Y, float(lg.get("y") or 0.62))
    return True


def _legenda_no_produto(edl: dict, analise_de) -> list[str]:
    """23/12 (açougue v23, 38,8 e 39,5 s): sem o rótulo, a própria legenda escrevia CONTRAFILÉ, gigante, em cima da peça vizinha. No close em
    que não se sabe qual peça é a do nome, volta o take de quem diz, se ele mostra a pessoa ou a peça certa; senão a legenda do plano sobe
    para o alto, fora das peças. No lugar; -> avisos."""
    avisos, fmt = [], CAM._fmt(edl)
    for ws, txt, nomes in list(_produtos_na_legenda(edl)):
        t = (float(ws[0][0]) + float(ws[-1][1])) / 2

        def onde(t=t, nomes=nomes):
            p = next((p for p in edl.get("planos") or [] if float(p["t0"]) <= t < float(p["t1"])), None)
            return p, _sobre_o_que({**p, "_fmt": fmt}, t, nomes, analise_de)[0] if p else "fala"
        p, que = onde()
        if que in ("fala", "certo"):
            continue
        planos = edl["planos"]
        if _volta_para_quem_diz(edl, p):
            if onde()[1] in ("fala", "certo"):
                avisos.append(f"apoio do plano {p['id']} saiu: a legenda diz «{txt}» e a imagem não garante que é essa peça")
                continue
            edl["planos"] = planos
        if _legenda_sobe(edl, p, ws):
            avisos.append(f"legenda no alto em {_br(t)} s: a fala diz «{txt}» e a imagem mostra mais de uma peça")
    return avisos


def tirar_nome_errado(edl: dict, t: float) -> list[str]:
    """A conferência viu, em `t`, o nome de um produto em cima de outro: o rótulo ou a palavra grande daquele instante sai com o som dela, e a
    legenda que escreve o nome sobe para o alto. De graça (`conserto_local.consertar_recorte`). -> notas ([] = nada a mudar ali)."""
    notas = []
    for m in [m for m in edl.get("motion") or [] if m.get("modelo") in NOME_EM_TELA and isinstance(m.get("props"), dict)
              and float(m["de"]) - 0.1 <= t <= float(m["ate"]) + 0.1]:
        txt = str(m["props"].get("titulo") or m["props"].get("texto") or "")
        if _nomes_de_produto(txt):
            CAM.tirar(edl, m)
            notas.append(f"«{txt}» estava em cima de outro produto aos {_br(t)} s: sai, e a legenda diz a palavra")
    p = next((p for p in edl.get("planos") or [] if float(p["t0"]) <= t < float(p["t1"])), None)
    if p:                                                      # sem o rótulo, quem escreve o nome ali é a legenda: sobe na mesma volta
        for ws, txt, _ in _produtos_na_legenda(edl):
            if float(p["t0"]) <= float(ws[0][0]) < float(p["t1"]) and _legenda_sobe(edl, p, ws):
                notas.append(f"a legenda «{txt}» estava em cima de outro produto aos {_br(t)} s: vai para o alto da tela")
    return notas


# ---------------------------------------------------------------- apoio de cena do próprio material
def _raizes(texto) -> list[str]:
    out = []
    for t in _plano(texto).replace("$", " ").replace(",", " ").replace("%", " ").split():
        if len(t) < 3 or t in _FRACAS or t.isdigit():
            continue
        out.append(t[:-1] if len(t) > 3 and t.endswith("s") else t)
    return out


def _bate(a: str, b: str) -> bool:
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])


ROSTO_MIN = 0.07                     # rosto com menos que isto de largura E de altura (fração do quadro) é gente ao fundo, não quem fala
CENA_FOLGA_S = 0.25                  # distância do trecho que o filme já usa do mesmo vídeo


def _tirar(faixas: list[tuple[float, float]], fora: list[tuple[float, float]]) -> list[tuple[float, float]]:
    for a, b in fora:
        faixas = [x for t0, t1 in faixas for x in ((t0, min(t1, a)), (max(t0, b), t1)) if x[1] - x[0] > 1e-6]
    return faixas


def _boca_falando(an: dict) -> list[tuple[float, float]]:
    """Os trechos do vídeo em que há um rosto de frente E fala ao mesmo tempo: ali a boca apareceria dizendo outra coisa.
    A análise guarda uma amostra de rosto a cada ~1 s, só quando acha rosto: cada amostra vale de uma amostra antes a uma depois."""
    rs = [r for r in (an.get("sinais") or {}).get("rostos") or [] if isinstance(r, dict) and r.get("t") is not None]
    ts = sorted(float(r["t"]) for r in rs)
    difs = sorted(b - a for a, b in zip(ts, ts[1:]) if b - a > 1e-3)
    passo = min(2.0, max(0.2, difs[len(difs) // 2])) if difs else 1.0
    falas = [(float(g["s"]), float(g["e"])) for g in (an.get("transcricao") or {}).get("segmentos") or []
             if isinstance(g, dict) and g.get("s") is not None and g.get("e") is not None]
    out = []
    for r in rs:
        try:
            de_frente = any(float(c[2]) >= ROSTO_MIN and float(c[3]) >= ROSTO_MIN for c in r.get("caixas") or [] if len(c) >= 4)
        except (TypeError, ValueError):
            de_frente = True
        t = float(r["t"])
        if de_frente and any(a < t + passo and b > t - passo for a, b in falas):
            out.append((t - passo, t + passo))
    return out


def candidatos(analises, *, fora_de=(), usados=(), ocupados: dict | None = None) -> list[dict]:
    """Momentos dos vídeos do projeto que servem de apoio de cena MUDO: nunca um rosto falando (a boca apareceria fora de sincronia).
    22/12 (conferência barrou): o rótulo `tipo` da visão não basta. No material real o momento «produto» de 10 a 16,3 s tinha o
    locutor falando para a câmera o trecho inteiro. Agora a janela é conferida na análise do próprio arquivo: onde há rosto de frente
    junto com fala, o momento é APARADO para o maior trecho sem isso (a etiqueta filmada depois que o locutor sai do quadro), e sai
    se não sobrar CENA_MIN_S. `fora_de`: ids de arquivo que não entram. `ocupados`: {arquivo: [(t0, t1)]} que o filme já usa (falas
    e coberturas da direção): o apoio não repete a imagem que o filme já mostra."""
    fora_de, usados, out = set(fora_de), set(usados), []
    for a in (analises.values() if isinstance(analises, dict) else analises or []):
        try:
            aid = a["arquivo"]["id"]
        except (KeyError, TypeError):
            continue
        if aid in fora_de or not (a.get("midia") or {}).get("tem_video", True):
            continue
        fora = _boca_falando(a) + [(x - CENA_FOLGA_S, y + CENA_FOLGA_S) for x, y in (ocupados or {}).get(aid) or []]
        for m in (a.get("visao") or {}).get("momentos") or []:
            try:
                t0, t1, tipo, nota = float(m["t0"]), float(m["t1"]), str(m.get("tipo") or ""), int(m.get("nota") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            desc = str(m.get("desc") or "")
            if tipo.startswith("fala") or t1 - t0 < CENA_MIN_S or nota < CENA_NOTA_MIN or _SEM_PRODUTO.search(_plano(desc)):
                continue
            livres = _tirar([(t0, t1)], fora)
            if not livres:
                continue
            t0, t1 = max(livres, key=lambda x: x[1] - x[0])
            if t1 - t0 < CENA_MIN_S or (aid, round(t0, 2)) in usados:
                continue
            out.append({"arquivo": aid, "t0": round(t0, 2), "t1": round(t1, 2), "tipo": tipo, "nota": nota, "desc": desc})
    return out


_RE_MEDIDA = re.compile(r"(\d+(?:,\d+)?) ?(ml|l|lt|litros?|kg|quilos?|g|gramas?|un|unidades?)\b")
_UNIDADE = {"lt": "l", "litro": "l", "litros": "l", "quilo": "kg", "quilos": "kg", "grama": "g", "gramas": "g", "unidade": "un", "unidades": "un"}


def _medidas(texto) -> set:
    return {(n, _UNIDADE.get(u, u)) for n, u in _RE_MEDIDA.findall(_plano(texto))}


def _precos_no_texto(texto) -> set:
    """Os preços escritos numa descrição da visão (cartaz, etiqueta): com centavos, com «R$» na frente ou em centavos."""
    t = _numero(texto)
    out = set()
    for m in _RE_VALOR.finditer(t):
        tem_cifrao = bool(re.search(r"r\s?\$\s*$", t[:m.start()]))
        if m.group(2) or tem_cifrao or re.match(r"\s*centavos?\b", t[m.end():]):
            v = _valor_de(m, t)
            if v is not None:
                out.add(v)
    return out


def achar_cena(nome: str, cands: list[dict], preco=None) -> dict | None:
    """O momento que MOSTRA o produto `nome`, pela descrição da visão: pelo menos duas palavras fortes do nome na descrição (uma, se
    o nome só tem uma) e metade delas. «milho de pipoca» não leva o sachê de «milho verde» de outra marca. Empate: plano de produto,
    nota maior, mais longo. A imagem nunca contradiz a fala: produto dito com medida («200 ml») só leva a cena que mostra a mesma
    medida, e cartaz com preço diferente do que o produto tem na direção fica de fora."""
    alvo = list(dict.fromkeys(_raizes(nome)))
    if not alvo:
        return None
    medidas, v = _medidas(nome), (valor(preco) if preco else None)
    melhor = None
    for c in cands:
        desc = _raizes(c["desc"])
        n = sum(1 for a in alvo if any(_bate(a, d) for d in desc))
        if n < min(2, len(alvo)) or n / len(alvo) < 0.5:
            continue
        md, pd = _medidas(c["desc"]), _precos_no_texto(c["desc"])
        if (medidas and not medidas & md) or (v is not None and pd and v not in pd):
            continue                                         # produto dito com medida só entra com a mesma medida na cena (lata não é a garrafinha)
        chave = (n / len(alvo), n, c["tipo"] == "produto", c["nota"], c["t1"] - c["t0"])
        if melhor is None or chave > melhor[0]:
            melhor = (chave, c)
    return melhor[1] if melhor else None


def _fala_da_palavra(bloco: dict, na: str, texto_da_fala) -> str | None:
    """Id da fala do bloco que diz `na` (o texto do catálogo), para a cobertura entrar sob ela. 22/12 (conferência barrou): a
    comparação é por PALAVRA, sem pontuação e com a mesma régua da âncora (`_firme`). Antes o nome seguido de vírgula no catálogo
    («suco Aurora, 9,99») não casava com a âncora «suco Aurora» e a cena achada não entrava, calada."""
    melhor = None
    for f in bloco.get("falas") or []:
        fid = f.get("id") if isinstance(f, dict) else None
        toks = tokens(texto_da_fala(fid) or "") if fid else []
        a = _firme(na, [[float(i), float(i) + 1.0, t] for i, t in enumerate(toks)])
        if a.get("achou") and (melhor is None or float(a["razao"]) > melhor[0] + 1e-9):
            melhor = (float(a["razao"]), fid)
    return melhor[1] if melhor else None


def cenas_do_material(direcao: dict, catalogo: dict, analises: dict) -> tuple[dict, list[dict]]:
    """A direção com a cobertura de apoio de cena de cada produto falado sem imagem (cópia; a de quem chamou fica igual) e o rastro
    [{"bloco", "produto", "m", "arquivo", "t0", "t1", "desc"}]. O item novo leva `cena` e um `m` reservado (M800.1...). Regras:
    nunca um rosto falando; nunca o mesmo momento duas vezes; a palavra que o diretor já cobriu fica com a escolha dele; vídeo que
    não está no projeto (o irmão da série recebeu só os dele) não entra. Vale para o vídeo que a série deu a outro filme e, desde a
    conferência de 22/12, para o vídeo do PRÓPRIO catálogo: o trecho que o filme não usa (fala ou cobertura da direção) também serve.
    A cena achada que não pôde entrar vai no rastro com `fora` (o motivo), sem `m`: o resolvedor avisa.
    Sem produto de texto ou sem cena achada: a mesma direção."""
    if not isinstance(direcao, dict) or not any(so_texto(x) for b in direcao.get("blocos") or [] for x in b.get("produtos") or []):
        return direcao, []
    clipes = [c for c in (catalogo or {}).get("clipes") or [] if isinstance(c, dict)]
    textos = {f.get("id"): f.get("texto") for c in clipes for f in c.get("falas") or []}
    onde = {x.get("id"): (c.get("arquivo"), x.get("t0"), x.get("t1")) for c in clipes for x in [*(c.get("falas") or []), *(c.get("momentos") or [])]}
    ocupados: dict = {}
    for b in direcao.get("blocos") or []:
        for x in [*(b.get("falas") or []), *(b.get("cobertura") or [])]:
            arq, t0, t1 = onde.get((x.get("id") or x.get("m")) if isinstance(x, dict) else None) or (None, None, None)
            if arq is not None and t0 is not None and t1 is not None:
                ocupados.setdefault(arq, []).append((float(t0), float(t1)))
    cands = candidatos(analises, ocupados=ocupados)
    if not cands:
        return direcao, []
    d = None
    rastro: list[dict] = []
    usados_m = {str(cb.get("m")) for b in direcao.get("blocos") or [] for cb in b.get("cobertura") or [] if isinstance(cb, dict)}
    for bi, b in enumerate(direcao.get("blocos") or []):
        for item in (b.get("produtos") or [])[:POR_BLOCO_MAX]:
            if not so_texto(item) or not str(item.get("na_palavra") or "").strip():
                continue
            na = str(item["na_palavra"]).strip()
            if any(isinstance(cb, dict) and tokens(cb.get("na_palavra") or "") == tokens(na) for cb in b.get("cobertura") or []):
                continue                                     # o diretor já pôs uma imagem nesta palavra
            c = achar_cena(str(item["nome"]), cands, item.get("preco"))
            if c is None:
                continue
            base = {"bloco": b.get("id"), "produto": str(item["nome"])[:40]}
            resto = {"arquivo": c["arquivo"], "t0": round(c["t0"], 2), "t1": round(c["t1"], 2), "desc": c["desc"][:140]}
            fid = _fala_da_palavra(b, na, textos.get)
            if fid is None:
                rastro.append({**base, **resto, "fora": f"«{na[:40]}» não está em nenhuma fala do bloco no catálogo"})
                continue
            cands = [x for x in cands if x is not c]
            m = next(f"M{n}.1" for n in range(800, 900) if f"M{n}.1" not in usados_m)
            usados_m.add(m)
            if d is None:
                d = {**direcao, "blocos": [dict(x) for x in direcao["blocos"]]}
            alvo = d["blocos"][bi]
            alvo["cobertura"] = [*copy.deepcopy(alvo.get("cobertura") or []),
                                 {"m": m, "sobre": fid, "na_palavra": na, "dur": CENA_DUR,
                                  "cena": {"arquivo": c["arquivo"], "t0": round(c["t0"], 2), "t1": round(c["t1"], 2), "desc": c["desc"][:140]}}]
            rastro.append({**base, "m": m, **resto})
    return (d or direcao), rastro


def clipe_da_cena(cena: dict, m: str, analise: dict) -> tuple[dict, dict]:
    """(clipe, momento) no formato que o resolvedor lê do catálogo: o arquivo é o do projeto e a análise é a dele, de verdade."""
    cid = "S" + re.sub(r"[^A-Za-z0-9]", "", str(cena["arquivo"]))       # sem «_»: o EDL usa C03_1 para o trecho 1 do clipe
    mom = {"id": m, "tipo": "produto", "t0": float(cena["t0"]), "t1": float(cena["t1"]), "nota": 3, "desc": str(cena.get("desc") or "")}
    amb = [c["ambiente"] for c in (analise.get("sinais") or {}).get("cenas") or [] if isinstance(c, dict) and c.get("ambiente")]
    return {"id": cid, "arquivo": cena["arquivo"], "falas": [], "momentos": [mom], "ambientes": list(dict.fromkeys(amb)), "_cena": cena}, mom
