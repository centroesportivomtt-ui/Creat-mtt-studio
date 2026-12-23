"""Só vai para a tela o que foi dito com certeza (22/12/2026).

Por que existe (dois filmes do Super Kal reprovados no olho):
- batida de loja, filme 1: o fecho levou «OFERTAS IMBATÍVEIS HOJE». Ninguém disse «imbatíveis» e o dono não pediu; o diretor
  escreveu a frase no `fecho.apoio`, que ia para a tela sem conferência nenhuma (só número era conferido, em `numero_sem_fonte`);
- açougue, v10: o rótulo «CHÃ DE FORA · LOMBO» afirmou uma palavra em que os dois ouvidos discordam (a transcrição automática
  ouviu «longo», o segundo ouvido trocou por «lombo»). A troca entrava com confiança 0,85 e ninguém mais sabia que era disputa.

A regra (uma função só, `aplicar`, usada pelo resolvedor, pela direção, pela montagem, pelo conserto e pela conferência):
1. palavra DISPUTADA (os dois ouvidos ouviram palavras diferentes e a segunda escuta às cegas não confirmou) não vai para texto de
   tela nenhum. A legenda continua mostrando o melhor palpite: aqui só se julga o que o editor ESCREVE por cima do filme;
2. afirmação de anúncio (oferta, grátis, barato, «hoje», imbatível, exclusivo, garantia, novidade: lista fechada `AFIRMA`) só
   entra se a fala do filme diz o mesmo (palavra do mesmo grupo vale: «oferta» com a fala «promoção») ou se o dono escreveu no
   pedido. A afirmação que tem complemento só vale DITA JUNTO dele (segunda rodada, a conferência barrou: um «apenas 12,99» solto
   provava «SÓ HOJE», «EXCLUSIVO» e «ÚNICO», e «o melhor vinho» provava «AS MELHORES OFERTAS DA CIDADE»): «só hoje», «só no X»
   e «últimos dias» com as duas palavras juntas na fala; o comparativo («o melhor», «o maior», «o menor», «o único») junto de uma
   das palavras que ele acompanha no texto, e só quando o texto fala de comércio (sozinho num título, «QUAL A SUA MAIOR DOR?», é
   jeito de falar). No texto que afirma, o alcance e o prazo («da cidade», «da região», «da semana») também têm de ter sido ditos.
   Vale para TODO texto, inclusive o título do gancho e o fecho; o título que fica sem pé nem cabeça, ou que perde a linha do
   meio, sai inteiro;
3. nome de produto e corte de carne que o varejo vende pelo nome (`VAREJO`) só entra se foi dito ou está no pedido. Todo texto;
4. rótulo e palavra de bloco (não o título criativo) que fala de produto, preço ou oferta, ou que junta uma qualidade de produto
   (`QUALIDADE`: reserva, premium, zero, fresco...) a uma coisa dita: TODA palavra de conteúdo dele tem de ter sido dita.
   «CONTRAFILÉ RESERVA» com a fala «contrafilé bovino» afirma do produto uma coisa que ninguém disse. A qualidade sozinha num nome
   de quadro («MOMENTO ESPECIAL», «LUZ NATURAL») não é julgada.
O texto com partes separadas por «·», «|» ou quebra de linha perde só a parte reprovada. O rótulo de bloco perde só a PALAVRA
(a disputada, o produto ou o atributo não dito) quando o começo dele, o nome dito, fica de pé: «BISCOITO ZIRBEL» com «zirbel» em
disputa vira «BISCOITO», «CONTRAFILÉ RESERVA» vira «CONTRAFILÉ»; «GOIABA PALUMA» com as duas em disputa sai inteiro (decisão desta
frente para o rótulo de produto enquanto a escuta às cegas não confirma: fica o que é certo, o resto espera o veredito). O que
fica sem nada sai do filme, com o som dele, e o motivo vai para os avisos. Vale como dito: plural, diminutivo, acento, a mesma
palavra em outra ordem, o nome da marca e as palavras da ficha dela, o vocabulário da casa e do projeto, o que o dono escreveu
(pedido e ajustes) e a tarja de nome.

5. (22/12, terceira rodada; a conferência da junção achou «ENTREGA EM CASA», «TOMATE · METADE DO PREÇO» e o apoio «PREÇO BAIXO TODO
   DIA» na batida) no FILME DE OFERTA (a fala diz preço, ou o filme tem o nome e o preço na palavra ou o placar) o texto de bloco
   (rótulo, palavra grande, carimbo, texto de transição e de efeito) e o apoio do fecho só levam palavra de conteúdo dita: ali
   quem assiste lê tudo como informação da loja («ACEITAMOS PIX», «SEM JUROS», «ABERTO DOMINGO»). No filme de varejo sem preço (a
   fala nomeia produto de `VAREJO`) a mesma regra vale para o texto que fala de comércio (preço, loja, entrega...). Nos outros
   filmes o nome de quadro continua livre. A lista fechada não fecha essa família; o tipo do filme fecha. Fica o começo dito
   quando ele nomeia uma coisa («GOIABA PALUMA GRAÚDA» -> «GOIABA PALUMA»); senão o texto sai inteiro. O apoio do fecho é texto
   de bloco (criativo é só o título do gancho e o convite) e, por ser uma frase, sai inteiro quando perde um pedaço. O cartão
   (ficha, número, lista) não entra nesta regra: tem as conferências dele (`numero_sem_fonte`, `fatos`);
6. a unidade DEPOIS de um preço («O QUILO», «CADA», «100 G») só fica se a fala traz a mesma unidade em qualquer forma.
7. (22/12, quarta rodada; açougue v18: «SAL DE PARRILLA NA BRASA» sem a palavra em dúvida foi para a tela «SAL DE NA BRASA») o que
   sobra de um texto aparado tem de ser uma frase limpa, e quem diz isso é uma função só, `bem_formado`: a palavra que sai leva
   junto a ligação que só existia por causa dela («SAL NA BRASA»); o que ainda fica com preposição, artigo ou conjunção pendurados,
   com duas palavras de ligação emendadas ou com a unidade sem o número («ARROZ KG») sai inteiro. Todo caminho que apara texto
   passa por ela: `julgar` (resolvedor, direção, montagem, conserto e conferência chegam por `aplicar`), `numero_sem_fonte` e
   `preco_proibido`. 22/12 (conferência da frente): também não é frase limpa a marcação do kit que ficou vazia ou sem o par
   («* *» pintava a linha inteira de destaque), a medida de tempo, distância ou temperatura sem o número («ABERTO H», «FORNO POR
   MIN») e a letra que sobrou de um código («VITAMINA B» de «B12»).

8. (23/12; açougue v23: «SAL NA BRASA» com a fala «salzinho de parrilla, top. Jogou, temperou, botou na brasa») no filme de varejo, o
   rótulo e a palavra grande escrevem o nome inteiro que a fala deu à coisa («SAL DE PARRILLA») em vez de ligá-la por preposição a outra
   que a fala diz longe dela (`JUNTO` palavras, ou `NA_FRASE` dentro da frase). Lista, produto dito e coisa sem nome melhor na fala ficam
   como o diretor escreveu. Vale para o filme que nasceu com a régua de hoje: o de antes sai igual (`regua_de_hoje`).

O que NÃO julga (está no relatório da frente): título só de palavras que não estão em lista nenhuma («DIRETO PRO FORNO», «DESAFIO
ACEITO») passa como título criativo, dito ou não; marca que não está no vocabulário e aparece sem produto ao lado passa; «só no X»
num filme que não fala de venda é jeito de falar. Medido em 22/12 nos 181 EDLs reais com fala guardados na máquina de trabalho,
sem o pedido na mão: 7 textos mexidos (os dois casos acima e os rótulos de produto com atributo que a fala não diz, que agora
ficam com o nome), os mesmos antes e depois da segunda rodada.

Disputa: `ouvido_cerebro` grava em cada troca as palavras disputadas (`disputa`) e o veredito da escuta às cegas, PALAVRA POR
PALAVRA (`cega_palavras`; `cega` é o resumo): a palavra confirmada sobe mesmo que a vizinha da mesma troca não tenha sido ouvida.
Quem não foi ouvido («nada») ganha uma segunda escuta, com janela maior, antes de o veredito valer. Análise feita antes disto não
tem a marca: a disputa é lida das trocas que ela já guarda (`transcricao.ouvido.trocas`, de -> para) e, na falta delas, da
transcrição automática guardada em `ouvido_cerebro.json` (`trocas_pela_entrada`). A palavra que o DIRETOR trocou na fala
(`corrigir`) também é disputa: ele não ouviu o áudio. Sem veredito, a palavra não sobe.
22/12 (terceira rodada): a palavra em disputa que a IMAGEM do material mostra escrita (momento de tipo «produto» da análise: placa,
embalagem, etiqueta) vale como confirmada e fica marcada (`vista`) na lista que o EDL guarda. E o nome de produto na palavra que
perde a palavra em disputa e fica igual ao começo de outro nome de produto do filme sai (`_nomes_repetidos`): a legenda, que a
palavra grande cobria, volta a mostrar a fala ali.
O que é disputa se decide pelo SOM (`chave_som`), não por letras parecidas: «caminho» e «carrinho» são disputa; a transcrição
que ouviu os mesmos sons e só cortou as palavras em outro lugar («a goia bapa luma» para «a goiaba Paluma») não é: os dois ouvidos
concordam.
"""
from __future__ import annotations

import copy
import itertools
import re
import unicodedata
from difflib import SequenceMatcher

REGUA = "2026-12-23-dito-junto"
JANELA_DISPUTA_S = 2.0         # a troca guarda o tempo de antes do alinhamento: a palavra dela é procurada até isto de distância
SOM_IGUAL = 0.8                # só para NOME PRÓPRIO (maiúscula no texto do segundo ouvido): acima disto é a mesma palavra com outra
                               # grafia («Zirbal» / «zirbel»). Palavra comum tem de soar igual (`chave_som`): «caminho» não é «carrinho»
PAUSA_S = 0.45                 # a pausa que parte a frase (a mesma da legenda, camadas.PAUSA_FRASE)
JUNTO = 4                      # a afirmação e o complemento dela valem ditos juntos até esta distância, em palavras
NA_FRASE = 8                   # as palavras do rótulo valem ditas juntas até esta distância dentro da MESMA frase
LISTA_MAX = 20

# palavras sem peso: artigo, preposição, pronome, verbo de ligação, unidade. Nunca são a afirmação nem a prova
SEM_PESO = frozenset("""a o as os um uma uns umas de da do das dos em no na nos nas num numa por pra para pro pras pros com sem que e
ou mas se ao aos pelo pela pelos pelas ate entre sobre sob desde eu tu voce voces ele ela eles elas me te lhe meu minha meus minhas
seu sua seus suas nosso nossa nossos nossas esse essa esses essas isso este esta estes estas isto aquele aquela aquilo quem qual
quais quando onde como porque pois eh era foi sao ser estar esta estao estamos ta to tava tem temos tenho ter tinha vai vamos vou
bem muito muita mais menos ja ainda tambem nao sim so somente apenas ne ai la aqui ali cada tudo todo toda todos todas r rs kg g ml
l lt un cx x reais real centavos centavo km m cm ah oh eita opa hein entao dai assim tipo ha""".split())

# moldura de título: palavra que arma a frase e não afirma nada do produto («HORA DO CHURRASCO», «DICA DO AÇOUGUEIRO»)
MOLDURA = frozenset("""hora dia vez dica receita jeito modo time turma galera desafio missao parte momento lista passo rodada final
comeco inicio proximo agora bora olha veja confira conheca prove experimente peca vem venha chegou chega aproveite corre corra
garanta pegue escolha monte faca faz use sinta imagine descubra partiu direto casa familia mesa gente povo pessoal quer quero pode
vale ver segredo truque toque detalhe opcao sugestao lado junto pronto certo sempre nunca viu ok alo oi fala papo conversa historia
resposta pergunta verdade vida mundo coisa nome cara aquele bom boa bons boas
quilo quilos litro litros grama gramas unidade unidades pacote pacotes duzia duzias""".split())
# (a última linha são as unidades por extenso: «R$ 69,90 O QUILO» com a fala «69,90kg» não afirma nada novo. Ficam aqui, e não em
# `SEM_PESO`, porque a unidade trocada pelo segundo ouvido («muito» -> «litro») ainda é disputa)

# afirmação de anúncio -> grupo. A fala (ou o pedido) precisa trazer uma palavra do MESMO grupo. `_PROVA` soma o que só serve de prova
_AFIRMA_GRUPOS = {
    # 22/12 (segunda rodada): desconto e liquidação são afirmações mais fortes que «promoção» e pedem a própria palavra («QUEIMA DE
    # ESTOQUE» ficava na tela de um filme que só dizia «promoção»)
    "oferta": "oferta ofertas ofertao promocao promocoes promo",
    "desconto": "desconto descontos", "liquidacao": "liquidacao liquidacoes saldao queima",
    "barato": "barato barata baratinho economia economize economico pechincha",
    "gratis": "gratis gratuito gratuita brinde",
    "imbativel": "imbativel imbativeis", "insuperavel": "insuperavel", "incomparavel": "incomparavel", "inigualavel": "inigualavel",
    "imperdivel": "imperdivel imperdiveis", "exclusivo": "exclusivo exclusiva exclusivos exclusivas exclusividade",
    "garantia": "garantia garantido garantida", "novidade": "novidade novidades lancamento lancamentos",
    "hoje": "hoje", "amanha": "amanha", "limitado": "limitado limitada limitados limitadas", "relampago": "relampago",
}
# comparativo («o melhor», «o maior», «o menor», «o único»): é afirmação de anúncio quando o MESMO texto fala de comércio («O MELHOR
# DA CIDADE», «A MAIOR OFERTA», «O MENOR PREÇO»). Sozinho num título («QUAL A SUA MAIOR DOR?», «A MELHOR PARTE») é só jeito de falar
_COMPARA_GRUPOS = {"melhor": "melhor melhores", "maior": "maior maiores", "menor": "menor menores", "unico": "unico unica unicos unicas"}
_COMERCIO = """preco precos precinho loja lojas mercado supermercado acougue padaria hortifruti cidade regiao bairro brasil mundo estado
atendimento qualidade produto produtos marca marcas sabor carne carnes churrasco tempero variedade estoque entrega servico compra
compras cliente clientes negocio custo valor"""
# 22/12 (segunda rodada): «exclusivo» e «único» só se provam pela própria palavra; «barato» não se prova por «precinho» (a raiz
# é a de «preços»: qualquer filme que diz preço provava «TUDO BARATO»)
_PROVA = {"oferta": "acao acoes preco precos", "novidade": "novo nova novos novas chegou"}
# «só» e «último» só afirmam com o que vem depois: «SÓ HOJE», «SÓ NO SUPER KAL», «ÚLTIMOS DIAS» (não «SÓ R$ 2,99» nem «ÚLTIMO TRAÇO»).
# E só valem com as duas palavras ditas JUNTAS: um «apenas 12,99» em outro ponto da fala não prova «SÓ HOJE»
_SO = ("so", "somente", "apenas")
_SO_DIRETO = frozenset(("hoje", "amanha", "aqui"))
_SO_PREP = frozenset("no na nos nas em com ate neste nesta nesse nessa".split())
_ULTIMO = ("ultimo", "ultima", "ultimos", "ultimas")
_ULTIMO_DE = frozenset("dia dias chance chances unidade unidades hora horas vaga vagas peca pecas semana lote".split())
# alcance e prazo: no texto que afirma (oferta, comparativo), «da cidade», «da região», «da semana» também são afirmação
_ALCANCE = """cidade regiao bairro brasil mundo estado pais interior capital vizinhanca semana mes ano sabado domingo feriado natal
pascoa carnaval reveillon"""
_NEGA = frozenset(("nao", "sem", "nem", "nunca", "jamais"))

# produto e corte que o varejo vende pelo nome: na tela, só se alguém disse (ou o dono pediu)
_VAREJO = """picanha alcatra maminha fraldinha contrafile mignon lombo pernil costela costelinha cupim acem patinho coxao lagarto
linguica bisteca ancho chorizo peru chester tender frango sobrecoxa bacalhau salmao tilapia camarao bacon salsicha hamburguer
arroz feijao acucar leite oleo azeite macarrao farinha biscoito bolacha bombom chocolate cerveja refrigerante vinho suco queijo
presunto mortadela manteiga margarina iogurte ovo ovos tomate cebola batata banana maca uva melancia abacaxi alface sabao detergente
amaciante fralda shampoo sabonete panetone chocotone milho pipoca maionese ketchup"""
# qualidade de produto: no rótulo de bloco, é fato sobre o que se vende («CONTRAFILÉ RESERVA», «PROTEÍNA ZERO LACTOSE»). Em título
# criativo a mesma palavra tem outros usos («ESPECIAL DE NATAL», «ANO NOVO») e não é julgada
_QUALIDADE = """reserva especial premium gourmet nobre selecionado zero lactose light diet integral natural caseiro tradicional extra
importado nacional angus maturado defumado temperado congelado resfriado organico artesanal original legitimo puro fresco
fresquinho macio suculento crocante"""

# 22/12 (terceira rodada): a unidade de venda em todas as formas -> o grupo dela. Ao lado de um preço, só fica a que a fala traz
_UNIDADE_GRUPOS = {"kg": "kg quilo quilos kilo kilos", "g": "g grama gramas", "l": "l lt litro litros", "ml": "ml",
                   "un": "un und unidade unidades cada", "pacote": "pacote pacotes pct", "duzia": "duzia duzias", "caixa": "cx caixa caixas",
                   "bandeja": "bandeja bandejas", "lata": "lata latas", "garrafa": "garrafa garrafas", "fardo": "fardo fardos"}
UNIDADE = {w: g for g, ws in _UNIDADE_GRUPOS.items() for w in ws.split()}
_RE_NUM_UNIDADE = re.compile(r"\d+(kg|g|ml|l|lt|un)")
_RE_PRECO_DITO = re.compile(r"\d+,\d{2}(?!\d)|r\$\s*\d", re.I)   # «2,99», «R$ 9»: a fala (ou a legenda) diz um preço
# o texto de bloco que a regra do filme de venda julga: rótulo, palavra grande e carimbo (os modelos do `texto_tela`), o apoio do
# fecho, o texto da transição e o do efeito. O cartão (ficha, número, lista) fica com as regras 1 a 4 e com as conferências dele
# (`numero_sem_fonte`, `fatos`): a ficha conferida com fonte escreve o que a fala não diz («LONG NECK 275 ML»)
BLOCO_DE_VENDA = ("rotulo", "palavra_tela", "palavra_cores", "palavra_contorno", "carimbo", "transicao")
CAMADAS_DE_OFERTA = ("oferta_", "preco_")                        # o nome e o preço na palavra (`produto_falado.oferta_na_palavra`)

CRIATIVOS = ("gancho", "fecho")                                  # começo do nome do modelo: o título é da direção
CRIATIVOS_INTEIROS = frozenset(("cartao_tipo", "minimapa", "vitrine", "segue_perfil"))
SEM_TEXTO_DE_TELA = ("legenda", "chip")                           # a legenda É a fala; o nome da tarja tem a régua dele
COM_NUMERO = ("cartao_numero", "cartao_relogio")                  # o cartão é o número: sem a linha de apoio ele ainda diz o que tem a dizer
TEXTOS = ("titulo", "texto", "apoio", "linha", "frase", "palavra", "sub")
LISTAS = ("linhas", "partes", "cta", "pontos", "itens")
_SEPARA = re.compile(r"\s*(?:[·•|]|\n)\s*")
_SEPARA_GUARDA = re.compile(r"(\s*(?:[·•|]|\n)\s*)")           # o mesmo, guardando o separador (para juntar de volta igual)


# a palavra sem peso que ainda é do nome da coisa («churrasco DO fim de semana», «carne NA SUA mesa»); as outras abrem outra oração
SEGUE_O_NOME = frozenset("""a o as os um uma uns umas de da do das dos em no na nos nas num numa com sem ao aos meu minha meus minhas seu sua seus
suas nosso nossa nossos nossas""".split())


def abre_oracao(palavra) -> bool:
    """«que nós temos», «e a gente», «pra você»: dali em diante a frase já não fala da coisa que acabou de nomear."""
    f = _ficha(palavra)
    return f in SEM_PESO and (f not in SEGUE_O_NOME or "nós" in str(palavra).lower())


def fichas(txt) -> list[str]:
    """Minúsculas, sem acento, pontuação vira espaço (a mesma conta de `qa.legenda_palavras.fichas`)."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return "".join(ch if ch.isalnum() else " " for ch in t).split()


def raiz(f: str) -> str:
    """A ficha sem plural, diminutivo e vogal final: «ofertas» e «oferta», «salzinho» e «sal», «selecionadas» e «selecionado»."""
    if not f or any(ch.isdigit() for ch in f):
        return f
    r = f
    for fim, troca in (("oes", "ao"), ("aes", "ao"), ("ais", "al"), ("eis", "el"), ("ois", "ol"), ("uis", "ul"), ("ns", "m")):
        if len(r) > len(fim) + 1 and r.endswith(fim):
            r = r[:-len(fim)] + troca
            break
    else:
        if len(r) > 4 and r.endswith("es") and r[-3] in "rzs":
            r = r[:-2]
        elif len(r) > 3 and r.endswith("s"):
            r = r[:-1]
    m = re.fullmatch(r"(.{3,})z(?:inh[oa]|ao|ona)", r)
    if m:
        r = m.group(1)
    elif len(r) >= 8 and re.search(r"inh[oa]$", r):
        r = r[:-4]
        r = r[:-2] + "c" if r.endswith("qu") else (r[:-1] if r.endswith("gu") else r)
    if len(r) > 3 and r[-1] in "aoe":
        r = r[:-1]
    return r


def mesma(a: str, b: str) -> bool:
    """Duas raízes da mesma palavra: iguais, ou o mesmo começo em 5 letras ou mais («churrasc» e «churrasca» de churrascão)."""
    if a == b:
        return True
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 5 and n >= 0.75 * min(len(a), len(b))


def _tem(r: str, conjunto) -> bool:
    return r in conjunto or (len(r) >= 5 and any(mesma(r, d) for d in conjunto))


AFIRMA = {raiz(w): g for g, ws in _AFIRMA_GRUPOS.items() for w in ws.split()}
COMPARA = {raiz(w): g for g, ws in _COMPARA_GRUPOS.items() for w in ws.split()}
PROVA = {g: {raiz(w) for w in (ws + " " + _PROVA.get(g, "")).split()} for g, ws in {**_AFIRMA_GRUPOS, **_COMPARA_GRUPOS}.items()}
ALCANCE = frozenset(raiz(w) for w in _ALCANCE.split())
VAREJO = frozenset(raiz(w) for w in _VAREJO.split())
COMERCIO = frozenset(raiz(w) for w in _COMERCIO.split()) | VAREJO | frozenset(AFIRMA)
QUALIDADE = frozenset(raiz(w) for w in _QUALIDADE.split())
_MOLDURA_R = frozenset(raiz(w) for w in MOLDURA)
_MOEDA = frozenset(("reais", "real", "centavos", "centavo"))
# palavra de comércio que não nomeia coisa nenhuma («PREÇO», «LOJA», «OFERTA»): sozinha, não segura um rótulo de pé
_GENERICO = (frozenset(raiz(w) for w in _COMERCIO.split()) | frozenset(AFIRMA)) - VAREJO


# ---------------------------------------------------------------- a disputa entre os dois ouvidos
_RE_CRUA = re.compile(r"[^\W_]+")


def _cruas(txt) -> list[str]:
    """As palavras do texto como foram escritas (com maiúscula e acento): a maiúscula diz que é nome próprio e o «ç» diz o som."""
    return _RE_CRUA.findall(str(txt or ""))


def _ficha(w: str) -> str:
    return "".join(fichas(w))


def chave_som(palavra) -> str:
    """Como a palavra SOA, para saber se duas escutas escreveram a mesma palavra de jeitos diferentes: «zugine» e «Zugini», «Zagi» e
    «Zaggi», «Zugi» e «Zuji», «mini nada» e «meninada». Palavras de som diferente ficam diferentes: «caminho» e «carrinho»,
    «patinho» e «pratinho», «maminha» e «maninha», «longo» e «lombo»."""
    t = str(palavra or "").lower().replace("ç", "s")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch) and ch.isalnum())
    t = t.replace("ph", "f").replace("ch", "x").replace("y", "i").replace("w", "u").replace("k", "c")
    t = re.sub(r"qu(?=[ei])", "k", t)
    t = re.sub(r"ss|s?c(?=[ei])|xc(?=[ei])|z", "s", t)
    t = re.sub(r"g(?=[ei])", "j", t.replace("gg", "g"))
    t = re.sub(r"([^r])\1", r"\1", t)                       # letra dobrada soa uma («Zaggi»); «rr» não («caro» e «carro»)
    t = re.sub(r"m$", "n", re.sub(r"^h", "", t).replace("e", "i").replace("o", "u"))
    return t[:-1] if len(t) >= 6 and t.endswith("n") else t         # o nasal do fim («zirbelã» / «Zirbelan») não muda a palavra comprida


def _razao(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


_RE_FRASE = re.compile(r"[^\W_]+|[.!?…]+")


def _proprias(txt) -> set[str]:
    """As fichas do texto escritas com maiúscula NO MEIO da frase: nome próprio. A primeira palavra e a que vem depois de ponto têm
    maiúscula de começo de frase, que não diz nada («Patinho.» no começo é o corte de carne, não uma marca)."""
    out, comeco = set(), True
    for w in _RE_FRASE.findall(str(txt or "")):
        if not w[0].isalnum():
            comeco = True
            continue
        if w[:1].isupper() and not comeco:
            out.add(_ficha(w))
        comeco = False
    return out


def mesma_escuta(a: str, b: str, proprio: bool = False) -> bool:
    """As duas palavras (como foram escritas) são a mesma palavra ouvida? Mesma ficha, mesmo som ou mesma raiz (plural, diminutivo).
    22/12 (segunda rodada): a folga de 0,8 por letras ficou só para o NOME PRÓPRIO (`proprio`, de 5 letras ou mais). Com ela em toda
    palavra, «caminho» e «carrinho» eram a mesma, e a troca real de uma pela outra não virava disputa."""
    fa, fb = _ficha(a), _ficha(b)
    if not fa or not fb:
        return False
    if fa == fb or chave_som(a) == chave_som(b) or raiz(fa) == raiz(fb):
        return True
    if "ll" in fa + fb and chave_som(a.lower().replace("ll", "lh")) == chave_som(b.lower().replace("ll", "lh")):
        return True                                         # 23/12: o «ll» do espanhol é o nosso «lh»: «parrilla» e «parrilha», «tortilla» e «tortilha»
    return proprio and len(fa) >= 5 and _razao(fa, fb) >= SOM_IGUAL


def _conteudo(f: str) -> bool:
    return f not in SEM_PESO and len(f) >= 3 and not any(ch.isdigit() for ch in f)


def disputa(de, para) -> list[str]:
    """As palavras de `para` (o que o segundo ouvido, ou o diretor, escreveu) que a transcrição automática ouviu de OUTRO jeito, em
    fichas. Não é disputa: a mesma palavra com outra grafia («bom bom» -> «Bombom», «zugine» -> «Zugini»), palavra sem peso («para»
    -> «pra») e número (o número tem a régua dele, com duas escutas iguais)."""
    cd, cp = _cruas(de), _cruas(para)
    fd, fp = [_ficha(w) for w in cd], [_ficha(w) for w in cp]
    jd, jp = "".join(fd), "".join(fp)
    sd, sp = chave_som("".join(cd)), chave_som("".join(cp))
    if not fp or jd == jp or (jd and sd == sp):
        return []
    proprias = _proprias(para)
    nomes = [f for f in fp if _conteudo(f)]
    if jd and len(jp) >= 4 and nomes and all(f in proprias for f in nomes) and _razao(jd, jp) >= SOM_IGUAL:
        return []                                           # nome próprio inteiro com outra grafia («dos grandourado» -> «do Grão Dourado»)
    out = []
    for w, f in zip(cp, fp):
        if not _conteudo(f) or f in out:
            continue
        if any(mesma_escuta(w, d, f in proprias) for d in cd) or (len(f) >= 4 and (f in jd or chave_som(w) in sd)):
            continue
        out.append(f)
    return out


def _disputa_da(troca: dict) -> list[str]:
    d = troca.get("disputa")
    return [str(x) for x in d if not _so_grafia(x, troca.get("de"))] if isinstance(d, list) else disputa(troca.get("de"), troca.get("para"))


def _so_grafia(palavra, outra) -> bool:
    """A disputa guardada (análise ou EDL de antes) que a régua de hoje sabe ser a mesma palavra com outra grafia."""
    return any(mesma_escuta(str(palavra), w) for w in _cruas(outra))


def veredito_palavras(troca: dict, ouvido: str) -> dict[str, str]:
    """A segunda escuta às cegas do trecho (`ouvido`, sem ter visto texto nenhum), PALAVRA POR PALAVRA: {ficha disputada: «igual»
    (ouviu a palavra do segundo ouvido), «outra» (ouviu o que a transcrição automática tinha escrito) ou «nada»}.
    22/12 (segunda rodada): antes o veredito era da troca inteira; a troca «a goiaba Paluma, né, no setor da feira» só confirmava
    «goiaba Paluma» se a escuta também trouxesse «setor» e «feira». A comparação é pelo som, não por letras parecidas (ouvir «caminho» não confirma
    «carrinho»)."""
    co = _cruas(ouvido)
    pares = co + [a + b for a, b in zip(co, co[1:])]         # a escuta às cegas pode partir a palavra («bom bom», «mai zena»)

    proprias = _proprias(troca.get("para"))

    def ouviu(w: str, proprio: bool = False) -> bool:
        return any(mesma_escuta(w, o, proprio) for o in pares)
    cruas = {_ficha(w): w for w in reversed(_cruas(troca.get("para")))}
    de = [w for w in _cruas(troca.get("de")) if _conteudo(_ficha(w))]
    outra = bool(de) and all(ouviu(w) for w in de)
    return {f: ("igual" if ouviu(cruas.get(f, f), f in proprias) else ("outra" if outra else "nada")) for f in _disputa_da(troca)}


def resumo_do_veredito(por_palavra: dict) -> str:
    """O veredito da troca inteira, para quem só quer saber se ela está resolvida: «igual» (todas confirmadas), «parte», «outra», «nada»."""
    vs = set(por_palavra.values())
    if vs <= {"igual"}:
        return "igual"
    return "parte" if "igual" in vs else ("outra" if vs == {"outra"} else "nada")


def veredito(troca: dict, ouvido: str) -> str:
    return resumo_do_veredito(veredito_palavras(troca, ouvido))


def em_aberto(troca: dict) -> list[str]:
    """As palavras da troca que continuam em disputa: sem escuta às cegas, ou com ela e sem «igual»."""
    por = troca.get("cega_palavras")
    if isinstance(por, dict):
        return [x for x in _disputa_da(troca) if por.get(x) != "igual"]
    return [] if troca.get("cega") == "igual" else _disputa_da(troca)


def trocas_pela_entrada(entrada: dict | None, atual: dict | None) -> list[dict]:
    """Reserva para a análise que não guarda as trocas: compara a transcrição automática guardada (`ouvido_cerebro.json`, `entrada`)
    com a de agora, palavra a palavra, e devolve [{s, e, de, para}] no tempo da transcrição automática."""
    def pal(tr):
        return [w for s in (tr or {}).get("segmentos") or [] for w in s.get("palavras") or [] if len(w) >= 3]
    a, b = pal(entrada), pal(atual)
    ka, kb = ["".join(fichas(w[2])) for w in a], ["".join(fichas(w[2])) for w in b]
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if op == "equal" or j1 == j2:
            continue
        s = float(a[i1][0]) if i1 < i2 else float(b[j1][0])
        e = float(a[i2 - 1][1]) if i1 < i2 else float(b[j2 - 1][1])
        out.append({"s": round(s, 2), "e": round(e, 2), "de": " ".join(str(w[2]) for w in a[i1:i2]), "para": " ".join(str(w[2]) for w in b[j1:j2])})
    return out


def disputas_da_transcricao(tr: dict | None, entrada: dict | None = None) -> list[dict]:
    """[{s, e, palavras, de, para}] das trocas do segundo ouvido que continuam em disputa (só as palavras sem escuta às cegas igual)."""
    o = (tr or {}).get("ouvido") or {}
    trocas = o.get("trocas")
    if not isinstance(trocas, list) or (not trocas and entrada):
        trocas = trocas_pela_entrada(entrada, tr) if entrada and o else []
    out = []
    for t in trocas:
        if not isinstance(t, dict):
            continue
        toks = em_aberto(t)
        if toks:
            try:
                s, e = float(t.get("s") or 0), float(t.get("e") or t.get("s") or 0)
            except (TypeError, ValueError):
                continue
            out.append({"s": s, "e": e, "palavras": toks, "de": str(t.get("de") or ""), "para": str(t.get("para") or "")})
    return out


def _marcar_disputas(pal: list, disputas: list[dict]) -> dict[int, dict]:
    """{índice da palavra da análise: disputa}. Cada palavra disputada de uma troca marca UMA palavra da transcrição: a mesma
    palavra mais perto do tempo da troca (o alinhamento mexe no tempo, e a mesma palavra dita logo depois sem disputa não é marcada)."""
    out: dict[int, dict] = {}
    for d in disputas:
        for x in d["palavras"]:
            rx = raiz(x)
            perto = [(abs(float(w[0]) - d["s"]), i) for i, w in enumerate(pal)
                     if d["s"] - JANELA_DISPUTA_S <= float(w[0]) <= d["e"] + JANELA_DISPUTA_S and any(raiz(f) == rx for f in fichas(w[2]))]
            if perto:
                out.setdefault(min(perto)[1], d)
    return out


VISTA_MAX = 80


def _vistas_no_material(analises) -> list[tuple[str, str]]:
    """[(palavra como a visão escreveu, descrição)] dos momentos de tipo «produto» destas análises: o que a IMAGEM mostra (placa,
    embalagem, etiqueta). Os outros momentos («fala_evento»: «locutor anuncia o caldo sem mostrar produto») repetem o que a
    visão OUVIU, o mesmo áudio em disputa, e não confirmam nada."""
    out = []
    for an in analises or ():
        vis = an.get("visao") if isinstance(an, dict) else None
        for mo in (vis.get("momentos") if isinstance(vis, dict) else None) or []:
            if isinstance(mo, dict) and mo.get("tipo") == "produto" and mo.get("desc"):
                out += [(w, str(mo["desc"])) for w in _cruas(mo["desc"]) if _conteudo(_ficha(w))]
    return out


def disputadas_no_filme(edl: dict, analise_de, entrada_de=None, corrigidas=(), material=None) -> list[dict] | None:
    """As palavras da fala DESTE filme que só existem em disputa: [{palavra, outra, t, fonte}] (t no tempo do filme). A mesma palavra
    dita em outro ponto do filme sem disputa vale como dita. `analise_de(fonte)` devolve a análise da gravação (ou None);
    `entrada_de(fonte)`, a transcrição automática guardada. `corrigidas`: os pares {de, para} que o DIRETOR trocou na fala
    (`corrigir`): a palavra nova que a transcrição ouviu de outro jeito é disputa igual (ele leu o texto, não ouviu o áudio; era o
    caminho do «longo» -> «lombo» por fora do segundo ouvido). None quando nenhuma análise pôde ser lida e não há par corrigido
    (quem chama usa o que o EDL guarda).
    22/12 (terceira rodada; batida: o nome do biscoito saía sem a marca, com a placa da marca filmada no mesmo
    material): a palavra em disputa que a IMAGEM do material mostra escrita (momento de tipo «produto» da análise) ganha `vista` e
    vale como confirmada. `material`: as análises do projeto (o resolvedor tem todas); sem ele, as das gravações deste filme. A
    marca fica guardada no EDL (`origem.texto_dito.disputadas`) e quem mede depois só com as gravações do filme a respeita."""
    memo: dict = {}
    disp: dict[str, dict] = {}
    firmes: set[str] = set()
    leu = False
    for v in edl.get("voz") or []:
        fid = v.get("fonte")
        if fid not in memo:
            try:
                an = analise_de(fid)
            except Exception:  # noqa: BLE001 - sem a análise desta gravação, vale o que as outras dizem
                an = None
            tr = (an or {}).get("transcricao") if isinstance(an, dict) else None
            if isinstance(tr, dict):
                ent = None
                if entrada_de is not None and isinstance(tr.get("ouvido"), dict) and not tr["ouvido"].get("trocas"):
                    try:
                        ent = entrada_de(fid)
                    except Exception:  # noqa: BLE001
                        ent = None
                pal = [w for s in tr.get("segmentos") or [] for w in s.get("palavras") or [] if len(w) >= 3]
                memo[fid] = (pal, _marcar_disputas(pal, disputas_da_transcricao(tr, ent)))
            else:
                memo[fid] = None
        if memo[fid] is None:
            continue
        leu = True
        pal, marcadas = memo[fid]
        try:
            s0, s1, t0, vel = float(v["s0"]), float(v["s1"]), float(v["t0"]), float(v.get("vel") or 1.0)
        except (KeyError, TypeError, ValueError):
            continue
        for i, w in enumerate(pal):
            ws = float(w[0])
            if not s0 - 0.05 <= ws < s1 + 0.05:
                continue
            d = marcadas.get(i)
            for f in fichas(w[2]):
                if f in SEM_PESO or any(ch.isdigit() for ch in f):
                    continue
                r = raiz(f)
                if d is None or not any(raiz(x) == r for x in d["palavras"]):
                    firmes.add(r)
                elif r not in disp:
                    disp[r] = {"palavra": f, "outra": d["de"][:40], "t": round(t0 + (ws - s0) / max(vel, 1e-6), 2), "fonte": fid}
    pares = [c for c in corrigidas or () if isinstance(c, dict) and c.get("para")]
    for c in pares:
        for f in disputa(c.get("de"), c.get("para")):
            disp.setdefault(raiz(f), {"palavra": f, "outra": str(c.get("de") or "")[:40], "t": None, "fonte": "corrigir"})
    if not leu and not pares:
        return None
    if material is None:
        material = []
        for fid in (edl.get("fontes") if isinstance(edl.get("fontes"), dict) else {}):
            try:
                an = analise_de(fid)
            except Exception:  # noqa: BLE001 - sem a análise desta gravação, valem as outras
                an = None
            if isinstance(an, dict):
                material.append(an)
    vistas = _vistas_no_material(material)
    org = edl.get("origem") if isinstance(edl.get("origem"), dict) else {}
    guardadas = {raiz(str(d.get("palavra"))): str(d["vista"]) for d in ((org.get("texto_dito") or {}).get("disputadas") or [])
                 if isinstance(d, dict) and d.get("palavra") and d.get("vista")}
    for r, x in disp.items():
        if x.get("fonte") == "corrigir":
            continue                                        # o que o diretor trocou na fala não ganha confirmação pela imagem
        v = next((desc for w, desc in vistas if mesma_escuta(x["palavra"], w)), None) or guardadas.get(r)
        if v:
            x["vista"] = v[:VISTA_MAX]
    return [x for r, x in disp.items() if r not in firmes]


# ---------------------------------------------------------------- o que vale como dito
DONO_MAX = 3000                # letras do texto do dono que a conferência entrega ao conserto


def texto_do_dono(pedido) -> str:
    """Tudo o que o dono escreveu, num texto só: o pedido (texto, cliente, obrigatório) e os ajustes que a direção juntou
    (`_ajustes_do_dono`, de `direcao.pedido_para_resolver`). Aceita o dicionário do pedido ou um texto pronto."""
    if isinstance(pedido, str):
        return pedido
    if not isinstance(pedido, dict):
        return ""
    partes = []
    for k in ("texto", "cliente", "obrigatorio", "_ajustes_do_dono"):
        v = pedido.get(k)
        partes += [str(x) for x in v] if isinstance(v, (list, tuple)) else ([str(v)] if v else [])
    return " | ".join(partes)


def contexto(edl: dict, pedido="", *, conhecidas=(), disputadas=None, vocabulario=None) -> dict:
    """O que este filme pode afirmar: `ditas` (raízes da fala do filme: o texto de cada peça de voz e a legenda), `conhecidas`
    (pedido do dono, marca, vocabulário, nome das tarjas e o que o resolvedor já guardou em `origem.texto_dito.de_fora`) e
    `disputadas` ({raiz: registro}). `disputadas=None` usa as que o EDL guarda. `fala` e `fora` são as mesmas palavras NA ORDEM
    (a fala do filme; o que veio de fora dela), para a afirmação que só vale dita junto do complemento («só hoje»)."""
    voz = [fichas(v.get("texto")) for v in edl.get("voz") or []]
    leg = [f for w in ((edl.get("legendas") or {}).get("palavras") or []) if len(w) >= 3 for f in fichas(w[2])]
    ditas = {raiz(f) for fs in voz for f in fs} | {raiz(f) for f in leg}
    org = edl.get("origem") if isinstance(edl.get("origem"), dict) else {}
    td = org.get("texto_dito") if isinstance(org.get("texto_dito"), dict) else {}
    fora = [fichas(texto_do_dono(pedido))] + [fichas(x) for x in conhecidas or ()] + [fichas(x) for x in td.get("de_fora") or []]
    con = {raiz(f) for fs in fora for f in fs}
    try:
        from motor.etapas.qa.legenda_palavras import nomes_do_projeto
        con |= {raiz(f) for f in nomes_do_projeto(edl, vocabulario)}
    except Exception:  # noqa: BLE001, S110 - sem os nomes da casa, valem os do pedido e os da fala
        pass
    for m in edl.get("motion") or []:
        if str(m.get("modelo") or "").startswith("chip") and isinstance(m.get("props"), dict):
            con |= {raiz(f) for k in ("nome", "cargo", "serie") for f in fichas(m["props"].get(k))}
    lista = disputadas if disputadas is not None else (td.get("disputadas") or [])
    # a palavra em disputa que a imagem do material mostra escrita (`vista`) vale como confirmada: fica na lista, não na disputa
    dis = {raiz(str(d.get("palavra"))): d for d in lista if isinstance(d, dict) and d.get("palavra") and not d.get("vista")
           and not _so_grafia(d["palavra"], d.get("outra"))}
    marca = org.get("marca") if isinstance(org.get("marca"), dict) else {}
    cruas = [str(v.get("texto") or "") for v in edl.get("voz") or []] + [str(w[2]) for w in ((edl.get("legendas") or {}).get("palavras") or []) if len(w) >= 3]
    falas = [f for fs in voz for f in fs] + leg
    return {"ditas": ditas, "conhecidas": con, "disputadas": dis, "usadas": set(), "lista": [d for d in lista if isinstance(d, dict)],
            "marca": {raiz(f) for k in ("nome", "slug") for f in fichas(marca.get(k))},
            "fala": [[f for fs in voz for f in fs], leg], "fora": [fs for fs in fora if fs], "frases": _frases(edl), "junto": False,
            "venda": _nivel_de_venda(edl, cruas, falas, ditas), "unidades": _unidades_em(falas) | _unidades_em([f for fs in fora for f in fs])}


def _frases(edl: dict) -> list[list[str]]:
    """As frases da fala do filme, com as palavras como foram escritas: cada peça de voz (cortada numa pausa); sem o texto delas, a
    legenda partida na pontuação e na pausa."""
    out = [_cruas(v.get("texto")) for v in edl.get("voz") or []]
    if any(out):
        return [f for f in out if f]
    atual: list[str] = []
    fim = None
    for w in ((edl.get("legendas") or {}).get("palavras") or []):
        if len(w) < 3:
            continue
        if atual and fim is not None and float(w[0]) - fim >= PAUSA_S:
            out.append(atual)
            atual = []
        atual = atual + _cruas(w[2])
        fim = float(w[1])
        if str(w[2]).strip()[-1:] in tuple(".!?…"):
            out.append(atual)
            atual = []
    return [f for f in [*out, atual] if f]


def _ditas_juntas(a: str, b: str, ctx: dict) -> bool:
    """As duas palavras do rótulo foram ditas juntas em algum ponto da fala (em qualquer ordem)?"""
    ra, rb = raiz(a), raiz(b)
    for seqs, longe in ((ctx.get("fala") or [], JUNTO), ([[_ficha(w) for w in f] for f in ctx.get("frases") or []], NA_FRASE)):
        for seq in seqs:
            rs = [raiz(f) for f in seq]
            ia, ib = ([i for i, r in enumerate(rs) if r and _tem(r, (x,))] for x in (ra, rb))
            if any(i != j and abs(i - j) <= longe for i in ia for j in ib):
                return True
    return False


def _nome_como_foi_dito(f: str, ctx: dict) -> str | None:
    """O complemento que a fala dá a esta coisa: «de parrilla» para «sal», com a fala «salzinho de parrilla». None quando ela não dá
    nenhum, quando dá mais de um (não se sabe de qual o rótulo fala) ou quando ele não é coisa que se vê («carne de hoje»)."""
    from motor.apoio_externo.regras import coisa_concreta
    if raiz(f) not in VAREJO and not coisa_concreta(f):
        return None
    ditos = {}
    for frase in ctx.get("frases") or []:
        for x, de, y in zip(frase, frase[1:], frase[2:]):
            fy = _ficha(y)
            if raiz(_ficha(x)) == raiz(f) and _ficha(de) in ("de", "da", "do") and _conteudo(fy):
                ditos.setdefault(raiz(fy), (f"{de} {y}", raiz(fy) not in ctx["disputadas"] and coisa_concreta(fy)))
    return next((nome for nome, vale in ditos.values() if vale), None) if len(ditos) == 1 else None


def _com_o_nome_dito(texto: str, ctx: dict) -> str:
    """Regra 8: a coisa que a fala chama pelo nome inteiro («salzinho de parrilla»), ligada por preposição a outra que a fala diz longe
    dela («SAL NA BRASA»), volta com o nome dito. É o único caso: sem nome melhor na fala o rótulo fica como o diretor escreveu, cada item
    de uma lista («PICANHA E FRANGO», «CARNE + SAL») vale sozinho, e produto de varejo dito nunca sai. Nada a trocar: o mesmo texto."""
    ws = str(texto).split()
    if any(f in _NEGA for f in _palavras(texto)):
        return texto
    itens: list[list[tuple[int, str]]] = [[]]
    for i, w in enumerate(ws):
        fs = _palavras(w)
        if len(fs) != 1 or fs[0] in ("e", "ou"):
            itens.append([])
            continue
        itens[-1].append((i, fs[0]))
        if w.rstrip("*~")[-1:] in tuple(",;:+&/"):
            itens.append([])
    for item in reversed(itens):                             # de trás para a frente: a troca de um não muda a posição dos de antes
        ini = None
        pesam = [k for k, (_i, f) in enumerate(item) if _conteudo(f)]
        for x, y in itertools.pairwise(pesam):
            if not any(f in _PREPOSICAO for _i, f in item[x + 1:y]):
                ini = None
                continue
            ini = x if ini is None else ini
            a, b = item[x][1], item[y][1]
            if raiz(a) == raiz(b) or any(raiz(f) in ctx["conhecidas"] or not _tem(raiz(f), ctx["ditas"]) for f in (a, b)) or _ditas_juntas(a, b, ctx):
                continue
            nome = _nome_como_foi_dito(item[ini][1], ctx)
            if nome is None or any(raiz(f) in VAREJO and raiz(f) not in map(raiz, fichas(nome)) for _i, f in item[ini + 1:]):
                break
            fim = re.search(r"[,;:+&/*~]*$", ws[item[-1][0]])[0]
            ws[item[ini][0] + 1:item[-1][0] + 1] = [(nome.upper() if texto.isupper() else nome) + fim]
            break
    novo = " ".join(ws)
    return texto if novo.split() == str(texto).split() else novo


def regua_de_hoje(edl: dict) -> bool:
    """Este filme nasceu com a régua de 23/12 (a regra 8 e a pergunta do olho de IA sobre o nome do produto)? O filme já aprovado
    remontado sai como o dono viu."""
    td = (edl.get("origem") or {}).get("texto_dito") if isinstance(edl.get("origem"), dict) else None
    if isinstance(td, dict) and td.get("regua"):
        return td["regua"] == REGUA
    from motor.etapas.montagem.overlay import olhar_de_antes
    return not olhar_de_antes(edl)


def _nivel_de_venda(edl: dict, cruas: list[str], falas: list[str], ditas: set) -> int:
    """22/12 (terceira rodada): que filme é este? 2 = filme de oferta (a fala diz um preço, ou o filme tem o nome e o preço na
    palavra ou o placar: tudo o que está escrito é lido como informação da loja); 1 = filme de varejo sem preço (a fala nomeia
    produto que o varejo vende pelo nome); 0 = outro (o nome de quadro é da direção)."""
    for m in edl.get("motion") or []:
        if str(m.get("id") or "").startswith(CAMADAS_DE_OFERTA) or m.get("modelo") == "placar":
            return 2
    if any(_RE_PRECO_DITO.search(t) for t in cruas) or any(f in ("reais", "centavos", "centavo") for f in falas):
        return 2
    return 1 if ditas & VAREJO else 0


def _unidades_em(fs: list[str]) -> set:
    """Os grupos de unidade de venda que estas fichas trazem («quilo» e «kg» são o mesmo; «90kg» colado também conta)."""
    out = set()
    for f in fs:
        m = _RE_NUM_UNIDADE.fullmatch(f)
        g = UNIDADE.get(m.group(1) if m else f)
        if g:
            out.add(g)
    return out


def _palavras(pedaco: str) -> list[str]:
    """As fichas do pedaço, sem a marcação do kit (*chave*, ~risco~), sem @ e sem hashtag."""
    return [f for w in str(pedaco).replace("*", " ").replace("~", " ").split() if not w.startswith(("@", "#", "//")) for f in fichas(w)]


def _fala_de_comercio(fs: list[str], ctx: dict) -> bool:
    """O texto fala de comércio: preço, oferta, produto, loja, cidade ou o nome da marca da peça."""
    for i, f in enumerate(fs):
        if any(ch.isdigit() for ch in f) and ((i and fs[i - 1] in ("r", "rs")) or (i + 1 < len(fs) and fs[i + 1] in _MOEDA)):
            return True
        r = raiz(f)
        if r in COMERCIO or (r in ctx.get("marca", ()) and f not in SEM_PESO):
            return True
    return False


def _junto(ctx: dict, cabeca, complemento, antes: bool = False, janela: int = JUNTO) -> str | None:
    """A afirmação (`cabeca(ficha)`) foi dita JUNTO do complemento (`complemento(ficha)`, até `janela` palavras depois; `antes`:
    também antes)? -> «fala» (o filme diz), «fora» (o dono escreveu, ou o resolvedor já tinha guardado) ou None."""
    for onde in ("fala", "fora"):
        for seq in ctx.get(onde) or []:
            for i, t in enumerate(seq):
                if cabeca(t) and (any(complemento(x) for x in seq[i + 1:i + 1 + janela])
                                  or (antes and any(complemento(x) for x in seq[max(0, i - janela):i]))):
                    return onde
    return None


def _bate(alvos: list[str]):
    """A ficha é uma das palavras-alvo (pela raiz) ou afirma a mesma coisa (mesmo grupo: «ofertas» e «promoção»)?"""
    rs = [raiz(a) for a in alvos]
    grupos = {AFIRMA[r] for r in rs if r in AFIRMA}

    def ok(t: str) -> bool:
        r = raiz(t)
        return any(r == x or (len(r) >= 5 and mesma(r, x)) for x in rs) or AFIRMA.get(r) in grupos
    return ok


def _motivo(pedaco: str, ctx: dict, criativo: bool = False, vizinhanca: str | None = None, antes=(), segue=()) -> tuple | None:
    """(tipo, palavras a tirar, frase) do que impede este pedaço de ir para a tela; None = pode. Tipos: «afirma» (a parte sai
    inteira) e «disputa», «produto», «faltam» (no rótulo de bloco, saem só as palavras quando o nome dito fica de pé).
    `antes` e `segue`: as fichas das outras linhas da mesma camada, na ordem (a afirmação pode estar numa linha e o complemento na
    seguinte: «SÓ» / «HOJE»)."""
    fs = _palavras(pedaco)
    ditas, con, usadas = ctx["ditas"], ctx["conhecidas"], ctx["usadas"]
    frente, tras = fs + list(segue), list(antes) + fs
    n0 = len(antes)
    viz = _palavras(vizinhanca) if vizinhanca else tras + list(segue)
    comercio = None                                          # só se calcula se houver comparativo
    # a camada afirma alguma coisa de anúncio (oferta, grátis...; ou comparativo num texto de comércio)? Então alcance e prazo também
    afirma_na_camada = any(raiz(t) in AFIRMA for t in viz) or (any(raiz(t) in COMPARA for t in viz) and _fala_de_comercio(viz, ctx))

    def provado(grupo: str) -> str | None:
        if any(_tem(p, ditas) for p in PROVA[grupo]):
            return "fala"
        return "fora" if any(_tem(p, con) for p in PROVA[grupo]) else None
    gatilho, faltam, quais, nomeia = None, [], [], False
    brutas = str(pedaco).replace("*", " ").replace("~", " ").split()
    for i, f in enumerate(fs):
        nxt = frente[i + 1] if i + 1 < len(frente) else None
        # 22/12 (terceira rodada): a unidade DEPOIS de um preço («R$ 69,90 O QUILO», «CADA», «100 G») é fato sobre o preço: só fica
        # se a fala traz a mesma unidade em qualquer forma. O tamanho do produto («SUCO 200 ML», antes do preço) não é isto
        mu = _RE_NUM_UNIDADE.fullmatch(f)
        un = None if criativo else UNIDADE.get(mu.group(1) if mu else f)
        if un and un not in ctx.get("unidades", ()) and _tem_preco(tras[:n0 + i]):
            j = next((k for k, w in enumerate(brutas) if fichas(w) == [f]), None)
            qtd = [brutas[j - 1]] if j and brutas[j - 1].isdigit() and not (j >= 2 and brutas[j - 2].lower().startswith("r$")) else []
            return ("unidade", qtd + [f], f"põe a unidade «{' '.join(qtd + [f])}» ao lado do preço e a fala não diz essa unidade")
        # «só hoje», «só aqui», «só no X»: as duas palavras ditas juntas
        if f in _SO and nxt in _SO_DIRETO | _SO_PREP:
            alvos = [nxt] if nxt in _SO_DIRETO else [t for t in frente[i + 2:i + 6] if t not in SEM_PESO and not any(ch.isdigit() for ch in t)][:2]
            if nxt in _SO_PREP and not any(raiz(a) in COMERCIO or raiz(a) in ALCANCE or raiz(a) in ctx.get("marca", ()) for a in alvos) \
                    and not _fala_de_comercio(viz, ctx):
                alvos = []                                   # «SÓ NO GOGÓ» num filme que não é de venda: jeito de falar, não exclusividade de loja
            if alvos:
                ok = _bate(alvos)
                na_marca = any(raiz(a) in ctx.get("marca", ()) for a in alvos) or "aqui" in alvos      # «só aqui» é «só no <a marca>»
                onde = _junto(ctx, lambda t: t in _SO, lambda t: ok(t) or (na_marca and (t == "aqui" or raiz(t) in ctx.get("marca", ()))))
                if onde is None:
                    return ("afirma", [f], f"afirma «{f} {' '.join(frente[i + 1:i + 2 + (nxt in _SO_PREP)])}» e ninguém disse isso junto, na fala nem no pedido")
                if onde == "fora":
                    usadas.add(f"{f} {alvos[0]}")
        if f in _ULTIMO and nxt in _ULTIMO_DE:
            ok = _bate([nxt])
            onde = _junto(ctx, lambda t: t in _ULTIMO, ok, janela=3)
            if onde is None:
                return ("afirma", [f], f"afirma «{f} {nxt}» e ninguém disse isso junto, na fala nem no pedido")
            if onde == "fora":
                usadas.add(f"{f} {nxt}")
        if any(ch.isdigit() for ch in f):
            if (i and fs[i - 1] in ("r", "rs")) or (i + 1 < len(fs) and fs[i + 1] in _MOEDA):
                gatilho = gatilho or "o preço"
            continue
        if f in SEM_PESO or len(f) < 2:
            continue
        r = raiz(f)
        dita, sabida = _tem(r, ditas), _tem(r, con)
        d = ctx["disputadas"].get(r)                        # a MESMA palavra (plural e diminutivo contam); «filmar» não é «filmagem»
        if d is not None:
            if not sabida:
                return ("disputa", [f], f"«{f}» é palavra em que os dois ouvidos discordam (a transcrição ouviu «{d.get('outra') or '?'}») e "
                                        "nenhuma segunda escuta confirmou")
            usadas.add(f)                                    # o dono escreveu a palavra: quem confere sem o pedido precisa saber
        g = AFIRMA.get(r)
        if g:
            onde = provado(g)
            if onde is None:
                return ("afirma", [f], f"afirma «{f}» e ninguém disse isso na fala nem no pedido")
            if onde == "fora":
                usadas.add(f)
        c = COMPARA.get(r)
        if c:
            comercio = _fala_de_comercio(viz, ctx) if comercio is None else comercio
        if c and comercio:
            # o comparativo vale dito junto de uma das palavras que ele acompanha no texto («o melhor vinho» não prova «AS MELHORES OFERTAS»)
            alvos = [t for t in frente[i + 1:i + 5] if _conteudo(t) and raiz(t) not in COMPARA]
            alvos = alvos or [t for t in tras[max(0, n0 + i - 3):n0 + i] if _conteudo(t) and raiz(t) not in COMPARA]
            cabeca = lambda t, c=c: raiz(t) in PROVA[c]      # noqa: E731
            onde = _junto(ctx, cabeca, _bate(alvos), antes=True, janela=3) if alvos else provado(c)
            if onde is None:
                return ("afirma", [f], f"afirma «{f}{' ' + alvos[0] if alvos else ''}» de loja, produto ou preço e ninguém disse isso na fala nem no pedido")
            if onde == "fora":
                usadas.add(f"{f} {alvos[0]}" if alvos else f)
        if r in ALCANCE and afirma_na_camada and not dita and not sabida:
            return ("afirma", [f], f"afirma «{f}» (alcance ou prazo da oferta) e ninguém disse isso na fala nem no pedido")
        if r in VAREJO and not dita and not sabida:
            return ("produto", [f], f"nomeia «{f}», produto que ninguém disse na fala nem está no pedido")
        if g or r in VAREJO:
            gatilho = gatilho or f"«{f}»"
        elif r in QUALIDADE:
            quais.append(f)
        if g:                                               # afirmação provada por palavra do mesmo grupo («oferta» com a fala «promoção»)
            continue
        if not dita and sabida:
            usadas.add(f)
        elif not dita and r not in _MOLDURA_R and len(f) >= 3:
            faltam.append(f)
        elif dita and r not in _MOLDURA_R and r not in QUALIDADE and len(f) >= 3:
            nomeia = True
    if gatilho is None and quais and (nomeia or len(quais) >= 2):
        # 22/12 (segunda rodada): a qualidade só pesa junto de uma coisa dita («CHÃ DE FORA PREMIUM») ou de outra qualidade («ZERO
        # LACTOSE»). Sozinha num nome de quadro («MOMENTO ESPECIAL», «LUZ NATURAL») não afirma nada do que se vende
        gatilho = f"«{quais[0]}»"
    if not criativo and gatilho and faltam:
        # rótulo que fala de produto, preço ou oferta: toda palavra de conteúdo dele tem de ter sido dita
        return ("faltam", faltam, f"fala de {gatilho} e junta «{' '.join(faltam)}», que ninguém disse na fala nem está no pedido")
    if not criativo and faltam and ctx.get("bloco", True):
        # 22/12 (terceira rodada; batida: «ENTREGA EM CASA», «METADE DO PREÇO», «PREÇO BAIXO TODO DIA»): no filme de oferta todo
        # texto de bloco é lido como informação da loja; no filme de varejo sem preço, o texto que fala de comércio
        venda = ctx.get("venda", 0)
        if venda >= 2 or (venda == 1 and any(raiz(t) in COMERCIO for t in fs)):
            onde = "num filme de oferta" if venda >= 2 else "de comércio num filme de varejo"
            return ("fato", faltam, f"escreve {onde} «{' '.join(faltam)}», que ninguém disse na fala nem está no pedido")
    if not criativo and ctx.get("junto") and ctx.get("venda", 0) >= 1:
        dito = _com_o_nome_dito(pedaco, ctx)
        if dito != pedaco:
            return ("longe", [], f"junta coisas que a fala diz longe uma da outra; o nome que ela diz é «{dito}»")
    if not criativo and ctx.get("bloco", True) and ctx.get("venda", 0) >= 2 and len(fs) >= 2 and fs[-1] in _PREPOSICAO and not segue:
        # o texto de bloco do filme de oferta que acaba em preposição perdeu o fim («TUDO POR R$ 1,99» sem o preço que ninguém
        # disse, tirado por `numero_sem_fonte` na montagem, vira «TUDO POR»): meia frase na tela é pior que nenhuma
        return ("afirma", [fs[-1]], f"acaba em «{fs[-1]}», sem o fim da frase")
    return None


def _tem_preco(fs: list[str]) -> bool:
    """Estas fichas trazem um preço («R$ 9,99», «9 reais»)?"""
    return any(any(ch.isdigit() for ch in f) and ((i and fs[i - 1] in ("r", "rs")) or (i + 1 < len(fs) and fs[i + 1] in _MOEDA))
               for i, f in enumerate(fs))


def motivo(pedaco: str, ctx: dict, criativo: bool = False, vizinhanca: str | None = None) -> str | None:
    """Por que este pedaço de texto não pode ir para a tela (None = pode). `vizinhanca`: o texto inteiro da camada (as outras linhas
    do título), para o comparativo saber se a frase fala de comércio."""
    m = _motivo(pedaco, ctx, criativo, vizinhanca)
    return m[2] if m else None


_PREPOSICAO = frozenset("de da do das dos com pra para por em no na nos nas ao aos".split())
_PONTA_SOLTA = frozenset("de da do das dos e ou que com pra para por em no na nos nas a o as os um uma ao aos".split())
# 22/12 (quarta rodada): palavra de LIGAÇÃO (preposição, artigo, conjunção e as contrações): sozinha na ponta ou emendada em outra
# depois de um corte, é resto de frase
LIGACAO = _PONTA_SOLTA | frozenset("""uns umas num numa nuns numas dum duma pelo pela pelos pelas pro pros pras sem sob sobre entre ate
desde nem mas""".split())
_SO_PREPOSICAO = LIGACAO - frozenset("a o as os um uma uns umas e ou que nem mas".split())
_COMECO_SOLTO = frozenset("de da do das dos e ou que com nem mas".split())     # começo que só existe pendurado no que vinha antes
_UNIDADE_CURTA = frozenset("kg g gr ml l lt un und h hs hr hrs min mins seg segs km cm mm".split())   # sem o número do lado não diz nada («ARROZ KG», «ABERTO H»)
# 22/12: a medida por extenso. Só é resto quando o corte levou o número que ela tinha («ABERTO 24 HORAS» -> «ABERTO HORAS»); a «HORA
# DO CHURRASCO» e os «3 ANOS» que ficaram com o número passam
_MEDIDA_LONGA = frozenset("""hora horas minuto minutos segundo segundos grau graus dia dias semana semanas mes meses ano anos m c
quilo quilos kilo kilos grama gramas litro litros unidade unidades""".split())
_ANTES_DA_UNIDADE = frozenset("o a por cada ao no de em".split())             # «O KG», «POR KG»: unidade de preço, não resto de peso
_NAO_DIZ = LIGACAO | frozenset(w for w, g in UNIDADE.items() if g in ("kg", "g", "l", "ml", "un")) | frozenset(
    "gr r rs reais real centavos centavo so somente apenas tipo".split())


def _tinha_numero(f: str, antes: list[str]) -> bool:
    """No texto de antes esta unidade vinha com um número: logo depois dele («5 KG», «200 °C») ou colada nele («22h», «5kg»)."""
    return any((a == f and k > 0 and any(ch.isdigit() for ch in antes[k - 1])) or re.fullmatch(rf"\d[\d.,]*{re.escape(f)}(?:\d\d)?", a)
               for k, a in enumerate(antes))


def marcas_fechadas(sobra, era=None) -> str:
    """22/12 (conferência da frente): a marcação do kit (*destaque*, ~risco~) depois de um corte. O número destacado que saía
    deixava «* *», e no kit isso abre o destaque e nunca fecha: a linha inteira ia para a tela na cor de destaque (no rótulo, os
    asteriscos apareciam escritos). O par que ficou vazio some; a marca que ficou sem o par (a palavra que saiu levou o asterisco
    dela) sai e o texto fica sem destaque. A marcação que já vinha torta do diretor não se mexe, e o texto sem marca volta igual."""
    s = antes = str(sobra or "")
    for c in "*~":
        if c not in s or (era is not None and str(era).count(c) % 2):
            continue
        if s.count(c) % 2:
            s = s.replace(c, "")
            continue
        ps = s.split(c)
        for k in range(1, len(ps), 2):
            ps[k] = f"{c}{ps[k].strip()}{c}" if ps[k].strip() else ""
        s = "".join(ps)
    return antes if s == antes else re.sub(r"[ \t]{2,}", " ", s).strip(" \t")


def bem_formado(sobra, era=None) -> bool:
    """22/12 (açougue v18: «SAL DE NA BRASA» na tela, em letra grande): o texto que SOBROU depois de aparado ainda é uma frase
    limpa? A conferência do resultado é uma só, para todo caminho que tira palavra ou número de um texto de tela (`julgar` e
    `numero_sem_fonte`). `era`: o texto de antes; com ele, só é defeito o que o corte criou (o título que já acabava em «O», a
    «VITAMINA A» e o «E O PREÇO» que o diretor escreveu passam). Não é frase limpa:
    - o que não diz nada (só ligação, unidade ou moeda: «O KG», «POR», «DE»);
    - a ponta solta: acaba em preposição, artigo ou conjunção, ou começa por «de», «e», «ou», «que», «com» («TUDO POR», «E ALCATRA»);
    - a emenda: duas palavras de ligação seguidas que não vinham juntas («SAL DE NA BRASA»; sem `era`, duas preposições);
    - a unidade, a medida ou o «tipo» que perdeu o número («ARROZ KG», «ABERTO H», «FORNO POR MIN», «ARROZ TIPO») e a letra que
      sobrou de um código («VITAMINA B» de «B12»);
    - a marcação do kit vazia ou sem o par («ARROZ * *», «*SAL NA BRASA»): no kit ela abre o destaque e não fecha.
    As partes separadas por «·», «|» ou quebra de linha são frases à parte: a emenda não conta de uma para a outra. 22/12: a
    parte que o diretor escreveu inteira e ninguém aparou pode começar por «de», «que», «com» («PREÇO BAIXO · DE DOMINGO A
    DOMINGO» sem a primeira parte); só «e», «ou», «nem» e «mas» continuam pendurados no que saiu."""
    for c in "*~":                                           # (a marcação que já vinha torta do diretor não é obra do corte)
        ps = str(sobra or "").split(c)
        if not (era is not None and str(era).count(c) % 2) and (len(ps) % 2 == 0 or any(not ps[k].strip() for k in range(1, len(ps), 2))):
            return False
    if re.search(r"R\$(?![\s*~]*\d)", str(sobra or ""), re.I) and not (era is not None and re.search(r"R\$(?![\s*~]*\d)", str(era), re.I)):
        return False                                        # a moeda que perdeu o valor («PICANHA R$»)
    cruas = [p for p in _SEPARA.split(str(sobra or "")) if p.strip()]
    arroba = any(w.startswith(("@", "#")) and len(w) > 1 for p in cruas for w in p.split())     # o arroba sozinho é texto inteiro
    partes = [fs for fs in (_palavras(p) for p in cruas) if fs]
    if not partes:
        return arroba
    antes = _palavras(era) if era is not None else None
    juntas = set(itertools.pairwise(antes)) if antes else set()
    # a medida ou a letra que no texto de antes já aparecia SEM número do lado («HORA DO CHURRASCO», «VITAMINA C») não é resto
    antes_soltas = {a for k, a in enumerate(antes or []) if not (k > 0 and any(ch.isdigit() for ch in antes[k - 1]))}
    # a parte que o diretor escreveu inteira e ninguém aparou («TUDO · FILMAGEM» sem a segunda) diz o que ele quis dizer
    inteiras = {tuple(_palavras(p)) for p in _SEPARA.split(str(era))} if era is not None else set()
    if not arroba and not any(tuple(fs) in inteiras or any(any(ch.isdigit() for ch in f) or (f not in _NAO_DIZ and f not in SEM_PESO) for f in fs)
                              for fs in partes):
        return False                                        # «TUDO», «O KG», «POR»: sem nome nem número, não diz nada
    fim, ini = partes[-1][-1], partes[0][0]
    if fim in LIGACAO and not (antes and antes[-1] == fim):
        return False
    if ini in _COMECO_SOLTO and not (antes and antes[0] == ini) and not (tuple(partes[0]) in inteiras and ini not in ("e", "ou", "nem", "mas")):
        return False
    for fs in partes:
        for x, y in itertools.pairwise(fs):
            if x in LIGACAO and y in LIGACAO and (((x, y) not in juntas) if antes is not None else (x in _SO_PREPOSICAO and y in _SO_PREPOSICAO)):
                return False
        for i, f in enumerate(fs):
            tem_num = i > 0 and any(ch.isdigit() for ch in fs[i - 1])
            # «O KG», «POR KG» ao lado do preço é unidade de preço. 22/12: com o texto de antes, só quando já vinha escrito assim
            # («FORNO POR 40 MIN» sem o número não é «POR MIN»)
            de_preco = i > 0 and fs[i - 1] in _ANTES_DA_UNIDADE and (antes is None or (fs[i - 1], f) in juntas)
            # a unidade solta: sem `era` já é defeito; com ele, só se o corte levou o número que ela tinha
            if f in _UNIDADE_CURTA and not tem_num and not de_preco and (antes is None or _tinha_numero(f, antes)):
                return False
            # 22/12: a medida por extenso que perdeu o número («ABERTO HORAS», «GRAUS NO FORNO») e a letra que sobrou de um código
            # («B» de «B12», «H» de «22H»): só com o texto de antes, que diz que o número estava ali
            if antes is not None and not tem_num and (
                    (f in _MEDIDA_LONGA and f not in antes_soltas and _tinha_numero(f, antes) and not de_preco)
                    or (len(f) == 1 and f.isalpha() and f not in LIGACAO and f not in antes)):
                return False
            if f == "tipo" and antes is not None and not (i + 1 < len(fs) and any(ch.isdigit() for ch in fs[i + 1])) \
                    and any(a == "tipo" and k + 1 < len(antes) and any(ch.isdigit() for ch in antes[k + 1]) for k, a in enumerate(antes)):
                return False
    return True


def _so_o_nome(pedaco: str, m: tuple, ctx: dict, criativo: bool, viz: str | None, antes, segue) -> tuple[str, list[str]] | None:
    """22/12 (segunda rodada; açougue v10: «CONTRAFILÉ RESERVA» saía inteiro e o filme ficava sem o nome do produto dito; batida:
    rótulo de produto com a marca em disputa): o rótulo de bloco perde só a PALAVRA reprovada (a disputada, o produto ou o atributo
    não dito) quando o começo dele, o nome dito, fica de pé. -> (o que fica, motivos) ou None (a parte sai inteira): título
    criativo, afirmação de anúncio, frase com negação (tirar uma palavra pode virar o sentido) ou quando o que cai é o próprio nome."""
    if criativo:
        return None
    texto, motivos = str(pedaco), []
    primeira = next((f for f in _palavras(texto) if _conteudo(f)), None)
    tipos = set()
    for _ in range(4):
        if m is None:
            break
        if m[0] == "afirma" or any(f in _NEGA for f in _palavras(texto)):
            return None
        if m[0] != "unidade" and (primeira is None or primeira in m[1]):
            return None                                     # (a unidade sai do lado do preço mesmo sem nome nenhum: «R$ 9,99|CADA»)
        motivos.append(m[2])
        tipos.add(m[0])
        if m[0] == "longe":
            texto = marcas_fechadas(_com_o_nome_dito(texto, ctx), pedaco)
            m = _motivo(texto, ctx, criativo, viz, antes, segue)
            continue
        fora = set(m[1])
        cai = [any(f in fora for f in fichas(w.replace("*", " ").replace("~", " "))) for w in texto.split()]
        # 22/12 (açougue v18: «SAL DE PARRILLA NA BRASA» virou «SAL DE NA BRASA»): a ligação logo ANTES da palavra que sai só existia
        # por causa dela e sai junto («SAL NA BRASA»). Antes, só a ponta do texto era limpa; o meio ficava com o resto pendurado
        for i in [i for i, c in enumerate(cai) if c]:
            j = i - 1
            while j >= 0 and not cai[j] and (fl := fichas(texto.split()[j])) and all(f in LIGACAO for f in fl):
                cai[j] = True
                j -= 1
        ws = [w for w, c in zip(texto.split(), cai) if not c]
        if m[0] == "fato":
            # o fato não dito num filme de venda: fica só o COMEÇO dito («GOIABA PALUMA GRAÚDA» -> «GOIABA PALUMA»); tirar a palavra
            # do meio faria outra frase («PREÇO BAIXO TODO DIA» -> «PREÇO TODO DIA»)
            ws = texto.split()[:cai.index(True)]
        while ws and all(f in LIGACAO for f in fichas(ws[-1])):
            ws.pop()
        while ws and all(f in _PONTA_SOLTA for f in fichas(ws[0])):
            ws.pop(0)
        texto = marcas_fechadas(" ".join(ws).strip(" ,;:-·"), pedaco)     # 22/12: a palavra que sai não deixa o asterisco dela aberto
        m = _motivo(texto, ctx, criativo, viz, antes, segue) if texto else ("afirma", [], "")
    fs = [f for f in _palavras(texto) if _conteudo(f)]
    if m is not None or not texto:
        return None
    if not bem_formado(texto, pedaco):
        return None                                         # o que sobra não é frase limpa («SAL DE NA BRASA»): a parte sai inteira
    if tipos == {"unidade"}:
        return texto, motivos                               # só a unidade saiu: o preço (ou o nome com o preço) fica como estava
    if not any(_tem(raiz(f), ctx["ditas"]) for f in fs):
        return None
    if "fato" in tipos and not any(_tem(raiz(f), ctx["ditas"]) and raiz(f) not in _MOLDURA_R and raiz(f) not in _GENERICO for f in fs):
        return None                                         # o começo que sobra não nomeia coisa nenhuma («PREÇO», «VENHA»): sai inteiro
    if len(fs[-1]) >= 4 and fs[-1].endswith(("ar", "er", "ir")) and raiz(fs[-1]) not in VAREJO and (len(fs) == 1 or fs[-1] == primeira):
        # sobrou um verbo sem o complemento («ENCHER O CARRINHO» -> «ENCHER»): sai inteiro. 22/12 (terceira rodada): só quando o
        # verbo fica SOZINHO; «BISCOITO ZIRBEL CRACKER» sem a palavra em disputa é «BISCOITO CRACKER», nome com cara de verbo no fim
        return None
    return texto, motivos


def _julgar_pedaco(p: str, ctx: dict, criativo: bool, viz: str | None, antes, segue) -> tuple[str, list[str]]:
    m = _motivo(p, ctx, criativo, viz, antes, segue)
    if m is None:
        return p, []
    fica = _so_o_nome(p, m, ctx, criativo, viz, antes, segue)
    return fica if fica else ("", [m[2]])


def julgar(texto, ctx: dict, criativo: bool = False, vizinhanca: str | None = None, antes=(), segue=()) -> tuple[str, list[str]]:
    """(texto que pode ir para a tela, motivos do que saiu). O texto com partes («A · B», quebra de linha) perde só a parte
    reprovada; o rótulo de bloco perde só a palavra quando o nome dito fica de pé (`_so_o_nome`)."""
    txt = str(texto or "")
    if not txt.strip():
        return txt, []
    viz = vizinhanca if vizinhanca is not None else txt
    # 22/12 (terceira rodada): cada parte guarda o separador que vinha ANTES dela. A camada «NOME|R$ 2,99» da frente do produto
    # (duas linhas) voltava «NOME · R$ 2,99», com o ponto solto no fim da linha e outro desenho de preço no mesmo filme
    cacos = _SEPARA_GUARDA.split(txt)
    partes, seps = [], []
    for i in range(0, len(cacos), 2):
        if cacos[i].strip():
            partes.append(cacos[i])
            seps.append(cacos[i - 1] if i else "")
    if len(partes) <= 1:
        novo, ms = _julgar_pedaco(txt, ctx, criativo, viz, antes, segue)
        return (novo, ms) if ms else (txt, [])
    ficam, motivos = [], []
    fichas_das = [_palavras(p) for p in partes]
    for i, p in enumerate(partes):
        a = list(antes) + [f for fs in fichas_das[:i] for f in fs]
        s = [f for fs in fichas_das[i + 1:] for f in fs] + list(segue)
        novo, ms = _julgar_pedaco(p, ctx, criativo, viz, a, s)
        motivos += ms
        if novo.strip():
            ficam.append((seps[i], novo.strip()))
    if not motivos:
        return txt, []
    novo = marcas_fechadas("".join((sep if k else "") + parte for k, (sep, parte) in enumerate(ficam)), txt)
    if novo.strip() and not bem_formado(novo, txt):
        # 22/12: a parte que saiu deixou a vizinha pendurada («TUDO POR · R$ 1,99» sem o preço): meia frase na tela é pior que nenhuma
        return "", motivos + [f"o que sobrava, «{novo}», não era uma frase inteira"]
    return novo, motivos


def pendurado(linhas: list) -> bool:
    """O título que perdeu uma linha ficou sem pé nem cabeça? («QUEM TEM O», «DA CIDADE»): termina em palavra sem peso ou começa
    por preposição. Título assim sai inteiro (meia frase na tela é pior que nenhuma)."""
    fs = [f for x in linhas for f in _palavras(x)]
    return bool(fs) and (fs[-1] in SEM_PESO and not any(ch.isdigit() for ch in fs[-1]) or fs[0] in ("de", "da", "do", "das", "dos", "e", "ou", "que", "com"))


# ---------------------------------------------------------------- o EDL
CONVITE_NEUTRO = ["VEM", "*CONFERIR*"]          # o convite do fecho sem marca cujo texto caiu: não afirma nada e não é o exemplo do kit


def _criativo(modelo: str) -> bool:
    return modelo.startswith(CRIATIVOS) or modelo in CRIATIVOS_INTEIROS


def _limpar_props(pr: dict, ctx: dict, criativo: bool, quem: str, apoio_e_bloco: bool = False) -> tuple[list[str], bool, dict]:
    """Limpa os textos das props (no lugar). -> (notas, sobrou texto, {lista: [índices das linhas que saíram inteiras]}).
    `apoio_e_bloco` (o fecho; 22/12, terceira rodada): a linha de apoio é texto de bloco, não título criativo («PREÇO BAIXO TODO
    DIA» e «ARROZ TIO JOÃO» passavam ali), e é uma frase: a que perde um pedaço sai inteira (o arroba, que é parte à parte, fica)."""
    notas: list[str] = []
    sobrou = False
    tiradas: dict = {}
    for k in TEXTOS:
        v = pr.get(k)
        if isinstance(v, str) and v.strip():
            bloco = apoio_e_bloco and k == "apoio"
            novo, ms = julgar(v, ctx, criativo and not bloco)
            if ms and bloco:
                novo = " · ".join(x for x in _SEPARA.split(novo) if x.strip().startswith("@"))
            if ms:
                pr[k] = novo
                notas.append(f"{quem}: «{v}» -> «{novo}» ({'; '.join(ms)})")
            sobrou = sobrou or bool(str(pr[k]).strip())
    for k in LISTAS:
        v = pr.get(k)
        if not isinstance(v, list):
            continue
        ficam, idx = [], []
        alvos = [(x.get("texto") if isinstance(x, dict) else x) for x in v]
        fichas_das = [_palavras(a) if isinstance(a, str) else [] for a in alvos]
        viz = " ".join(str(a) for a in alvos if isinstance(a, str))
        for i, x in enumerate(v):
            alvo = alvos[i]
            if not isinstance(alvo, str) or not alvo.strip():
                ficam.append(x)
                idx.append(i)
                continue
            novo, ms = julgar(alvo, ctx, criativo, viz, [f for fs in fichas_das[:i] for f in fs], [f for fs in fichas_das[i + 1:] for f in fs])
            if ms:
                notas.append(f"{quem}: «{alvo}» -> «{novo}» ({'; '.join(ms)})")
            if novo.strip():
                ficam.append({**x, "texto": novo} if isinstance(x, dict) else novo)
                idx.append(i)
        if len(ficam) != len(v) or ficam != v:
            if k == "partes" and isinstance(pr.get("tempos"), list) and len(pr["tempos"]) == len(v):
                pr["tempos"] = [pr["tempos"][i] for i in idx]              # cartão tipográfico: um tempo por parte
            pr[k] = ficam
            if len(idx) != len(v):
                tiradas[k] = {"saiu": [i for i in range(len(v)) if i not in idx], "de": len(v)}
        sobrou = sobrou or any((x.get("texto") if isinstance(x, dict) else x) for x in ficam)
    tr = pr.get("troca")
    if isinstance(tr, dict) and any(julgar(tr.get(k), ctx, criativo)[1] for k in ("de", "para")):
        notas.append(f"{quem}: a troca «{tr.get('de')}» -> «{tr.get('para')}» saiu (palavra que ninguém disse)")
        pr.pop("troca")
    return notas, sobrou, tiradas


def _transicao_sem_texto(m: dict) -> bool:
    """A transição HyperFrames que perdeu o texto: o bloco que PRECISA de texto volta a ser a transição do kit que estava ali (ou sai,
    se não havia). -> True quando a camada sai."""
    pr = m["props"]
    pr.pop("texto", None)
    try:
        from motor.etapas.montagem.overlay import hf_blocos
        precisa = bool((hf_blocos("transicao").get(str(pr.get("hf"))) or {}).get("requer_texto"))
    except Exception:  # noqa: BLE001 - sem o registro dos blocos, o seguro é a transição do kit
        precisa = True
    if not pr.get("hf") or not precisa:
        return False
    if "tipo" not in pr:
        return True
    de, ate = pr.pop("kit_de", None), pr.pop("kit_ate", None)
    pr.pop("hf", None)
    pr.pop("fx", None)
    if de is not None and ate is not None:
        m["de"], m["ate"] = de, ate
    return False


def _nome_de(m: dict) -> tuple[list[str], str, str]:
    """(raízes de conteúdo do NOME, chave do texto, parte do preço) de uma camada de nome de produto: «CALDO|R$ 2,99» -> ([cald], texto, «R$ 2,99»)."""
    pr = m.get("props") if isinstance(m.get("props"), dict) else {}
    k = "texto" if isinstance(pr.get("texto"), str) else "titulo"
    partes = [x for x in _SEPARA.split(str(pr.get(k) or "")) if x.strip()]
    nome = [x for x in partes if not _tem_preco(_palavras(x))]
    preco = [x for x in partes if _tem_preco(_palavras(x))]
    return [raiz(f) for x in nome for f in _palavras(x) if _conteudo(f)], k, (preco[0].strip() if preco else "")


def _nomes_repetidos(edl: dict, esvaziados: list, saem: list) -> list[str]:
    """22/12 (terceira rodada; batida: «MILHO R$ 2,99» 4 s antes de «MILHO VERDE R$ 2,99», duas ofertas de milho pelo mesmo
    preço): o nome de produto que perdeu palavra e ficou IGUAL ao começo de outro nome de produto do filme não diz mais qual produto
    é. O nome sai (fica o preço, se estava na mesma camada) e a legenda, que a palavra grande cobria, volta a mostrar a fala ali."""
    notas = []
    outros = [m for m in edl.get("motion") or [] if str(m.get("id") or "").startswith("oferta_") and m not in saem]
    for m, era in esvaziados:
        rs, k, preco = _nome_de(m)
        par = next((o for o in outros if o is not m and rs and set(rs) <= set(_nome_de(o)[0])), None)
        if par is None:
            continue
        outro = str((par.get("props") or {}).get(_nome_de(par)[1]) or "").split("|")[0].strip()
        if preco:
            m["props"][k] = preco
            notas.append(f"{m.get('id')}: «{era}» ficou só com o preço «{preco}» (sem a palavra em dúvida o nome era o mesmo de «{outro}»; a legenda mostra a fala)")
        else:
            saem.append(m)
            notas.append(f"{m.get('id')}: «{era}» saiu (sem a palavra em dúvida o nome era o mesmo de «{outro}»; a legenda mostra a fala nesse trecho)")
    return notas


_RE_NOTA_APARO = re.compile(r"^(?P<id>[^:«»]+): «(?P<era>[^«»]*)» -> «(?P<novo>[^«»]+)» [(]")


def _desfazer_mal_aparados(edl: dict) -> list[tuple]:
    """22/12 (açougue v18): o EDL que a régua de ANTES aparou e deixou com resto de frase («SAL DE NA BRASA» já gravado no rótulo)
    não tem mais a palavra que saiu, e a régua de hoje não acharia nada para tirar ali. A nota do corte guarda o texto de antes
    (`origem.texto_dito.tirados`: «id: «era» -> «ficou» (...)»): quando o que ficou ainda está na camada e não é frase limpa, o texto
    de antes volta para ser julgado de novo, pela régua de hoje. -> [(id, era, ficou, nota)] do que voltou."""
    org = edl.get("origem") if isinstance(edl.get("origem"), dict) else {}
    td = org.get("texto_dito") if isinstance(org.get("texto_dito"), dict) else {}
    voltam = []
    for nota in td.get("tirados") or []:
        mt = _RE_NOTA_APARO.match(str(nota))
        if not mt or bem_formado(mt["novo"], mt["era"]):
            continue
        quem, era, ficou = mt["id"].strip(), mt["era"], mt["novo"]
        for m in edl.get("motion") or []:
            pr = m.get("props")
            if str(m.get("id") or m.get("modelo") or "") != quem or not isinstance(pr, dict):
                continue
            for k in TEXTOS:
                if pr.get(k) == ficou:
                    pr[k] = era
                    voltam.append((quem, era, ficou, nota))
            for k in LISTAS:
                v = pr.get(k)
                for i, x in enumerate(v if isinstance(v, list) else []):
                    if x == ficou:
                        v[i] = era
                        voltam.append((quem, era, ficou, nota))
                    elif isinstance(x, dict) and x.get("texto") == ficou:
                        x["texto"] = era
                        voltam.append((quem, era, ficou, nota))
        for e in edl.get("efeitos") or []:
            alvo = e.get("props") if isinstance(e, dict) and isinstance(e.get("props"), dict) else e
            if isinstance(alvo, dict) and alvo.get("texto") == ficou and str(e.get("id") or e.get("tipo") or e.get("efeito") or "efeito") == quem:
                alvo["texto"] = era
                voltam.append((quem, era, ficou, nota))
    return voltam


def aplicar(edl: dict, pedido="", *, conhecidas=(), disputadas=None, vocabulario=None, avisar: bool = True, registrar: bool = True) -> list[str]:
    """Tira do EDL (no lugar) todo texto de tela que afirma o que ninguém disse ou usa palavra disputada. Devolve as notas, em frase
    que o dono lê. O que foi decidido fica em `origem.texto_dito` (régua, o que saiu, as palavras de fora da fala que os textos usam e
    as disputadas), para o conserto e a conferência julgarem igual sem o pedido na mão. `avisar=False`: quem chama põe as notas nos
    avisos (o resolvedor tem a lista dele). `registrar=False` (montagem): o EDL em que nada saiu fica intocado, byte a byte (o filme
    já montado continua valendo)."""
    ctx = contexto(edl, pedido, conhecidas=conhecidas, disputadas=disputadas, vocabulario=vocabulario)
    notas: list[str] = []
    saem = []
    junto = regua_de_hoje(edl)
    try:
        voltaram = _desfazer_mal_aparados(edl)             # o resto de frase que a régua de antes deixou gravado é julgado de novo
    except Exception:  # noqa: BLE001 - nota antiga em formato que não se lê nunca derruba a régua
        voltaram = []
    esvaziados: list = []                                    # nome de produto na palavra que perdeu palavra nesta passada
    marca = str(((edl.get("origem") or {}).get("marca") or {}).get("nome") or "").strip() if isinstance((edl.get("origem") or {}).get("marca"), dict) else ""
    try:
        from motor.etapas.numero_sem_fonte import COM_DESENHO
    except Exception:  # noqa: BLE001
        COM_DESENHO = ()
    for m in list(edl.get("motion") or []):
        modelo = str(m.get("modelo") or "")
        pr = m.get("props")
        if not isinstance(pr, dict) or any(s in modelo for s in SEM_TEXTO_DE_TELA):
            continue
        cta_antes = copy.deepcopy(pr.get("cta")) if isinstance(pr.get("cta"), list) else None
        itens_antes = [x.get("i") for x in pr.get("itens") or [] if isinstance(x, dict)] if modelo == "lista_mao" else []
        era, nome_era = str(pr.get("texto") or pr.get("titulo") or ""), _nome_de(m)[0]
        ctx["junto"] = junto and modelo in BLOCO_DE_VENDA and modelo != "transicao"
        ctx["bloco"] = modelo in BLOCO_DE_VENDA or modelo.startswith("fecho")      # a regra do filme de venda só julga o texto de bloco
        ns, sobrou, tiradas = _limpar_props(pr, ctx, _criativo(modelo), str(m.get("id") or modelo), apoio_e_bloco=modelo.startswith("fecho"))
        if not ns:
            continue
        notas += ns
        if str(m.get("id") or "").startswith("oferta_") and sobrou and _nome_de(m)[0] != nome_era:
            esvaziados.append((m, era))
        if modelo == "minimapa":                           # o mapa conta os pontos pela posição: sem um deles, sai o mapa
            saem.append(m)
            continue
        if itens_antes and sobrou and isinstance(edl.get("sfx"), list):
            ficaram = {x.get("i") for x in pr.get("itens") or [] if isinstance(x, dict)}
            from motor.etapas.camadas import SOM_DA_FAMILIA
            for t in [t for t in itens_antes if t not in ficaram and isinstance(t, (int, float))]:   # o risco do item que saiu sai com ele
                som = next((x for x in edl["sfx"] if x.get("som") in SOM_DA_FAMILIA.get("lista_mao", ()) and isinstance(x.get("t"), (int, float))
                            and abs(float(x["t"]) - float(t)) < 1e-3), None)
                if som is not None:
                    edl["sfx"].remove(som)
        if modelo.startswith("fecho") or (modelo == "cartao_tipo" and m.get("id") == "fecho"):
            # o fecho fica (é o convite e a logo). Sem `cta` o kit escreveria o texto de exemplo: fica o nome da marca. Sem marca
            # (EDL antigo), um convite que não afirma nada: antes voltava o convite reprovado e a conferência barrava para sempre
            if cta_antes and not pr.get("cta"):
                pr["cta"] = [f"*{marca.upper()}*"] if marca else list(CONVITE_NEUTRO)
                if not marca:
                    notas.append(f"{m.get('id')}: o convite do fecho virou «{' '.join(CONVITE_NEUTRO).replace('*', '')}» (não há nome de marca para pôr no lugar)")
            if modelo == "cartao_tipo" and not pr.get("partes"):
                saem.append(m)
            continue
        if modelo == "transicao":
            if "texto" in pr and not str(pr.get("texto") or "").strip() and _transicao_sem_texto(m):
                saem.append(m)
            continue
        if modelo.startswith("gancho"):
            # o título que perde a linha do MEIO vira outra frase («NÃO É / PROMOÇÃO / É PRESENTE» -> «NÃO É / É PRESENTE»): sai inteiro
            t = tiradas.get("linhas") or {}
            do_meio = any(0 < i < int(t.get("de") or 0) - 1 for i in t.get("saiu") or [])
            if not pr.get("linhas") or do_meio or pendurado(pr["linhas"]):
                saem.append(m)
            continue
        if sobrou or modelo in COM_NUMERO:
            continue
        if modelo in COM_DESENHO:
            for k in TEXTOS + LISTAS:                      # a figura fica, o recado sai
                if k in pr and not pr[k]:
                    pr.pop(k)
            notas.append(f"{m.get('id')}: o recado saiu e a figura ficou")
        else:
            saem.append(m)
    repetidos = _nomes_repetidos(edl, esvaziados, saem)
    notas += repetidos
    if saem:
        from motor.etapas import camadas as CAM
        for m in saem:
            CAM.tirar(edl, m)                              # o som da camada sai com ela
            if not any(n.startswith(f"{m.get('id')}:") for n in repetidos):
                notas.append(f"{m.get('id')}: ficou sem texto e saiu do filme")
    fica = []
    ctx["bloco"], ctx["junto"] = True, False
    for e in edl.get("efeitos") or []:
        alvo = e.get("props") if isinstance(e, dict) and isinstance(e.get("props"), dict) else e
        if isinstance(alvo, dict) and isinstance(alvo.get("texto"), str) and alvo["texto"].strip():
            nome = str(e.get("id") or e.get("tipo") or e.get("efeito") or "efeito")
            novo, ms = julgar(alvo["texto"], ctx, str(e.get("tipo") or "") == "texto_atras")
            if ms:
                notas.append(f"{nome}: «{alvo['texto']}» -> «{novo}» ({'; '.join(ms)})")
                if not novo.strip():
                    notas.append(f"{nome}: ficou sem texto e saiu do filme")
                    continue
                alvo["texto"] = novo
        fica.append(e)
    if edl.get("efeitos") is not None and len(fica) != len(edl.get("efeitos") or []):
        edl["efeitos"] = fica
    for quem, era, ficou, _nota in voltaram:
        if not any(n.startswith(f"{quem}: «{era}» -> ") for n in notas):
            notas.append(f"{quem}: «{ficou}» voltou a ser «{era}» (o corte de antes deixava resto de frase na tela e hoje nada impede o texto inteiro)")
    if not notas and not registrar:
        return notas
    o = edl.setdefault("origem", {})
    ant = o.get("texto_dito") if isinstance(o.get("texto_dito"), dict) else {}
    td = {"regua": ant.get("regua") or (REGUA if junto else "antes")}       # o filme fica com a régua com que nasceu
    refeitas = {n for _q, _e, _f, n in voltaram}             # a nota do corte que foi refeito dá lugar à de hoje
    tirados = list(dict.fromkeys([n for n in ant.get("tirados") or [] if n not in refeitas] + notas))[:LISTA_MAX]
    if tirados:
        td["tirados"] = tirados
    fora = sorted(set(ant.get("de_fora") or []) | ctx["usadas"])[:120]
    if fora:
        td["de_fora"] = fora
    if ctx["lista"]:
        td["disputadas"] = ctx["lista"]                    # inteira: com o corte em 40, a 41ª palavra em disputa voltava para a tela
    o["texto_dito"] = td
    if refeitas and avisar and isinstance(o.get("avisos"), list):
        o["avisos"] = [n for n in o["avisos"] if n not in refeitas]     # 22/12: a nota do corte refeito não fica ao lado da de hoje
    if refeitas and avisar and isinstance((edl.get("qa") or {}).get("riscos"), list):
        edl["qa"]["riscos"] = [r for r in edl["qa"]["riscos"] if r not in {f"TEXTO NÃO DITO TIRADO DA TELA: {n}" for n in refeitas}]
    if notas and avisar:
        av = o.setdefault("avisos", [])
        if isinstance(av, list):
            av.extend(n for n in notas if n not in av)
        q = edl.setdefault("qa", {})
        riscos = q.get("riscos") if isinstance(q.get("riscos"), list) else []
        q["riscos"] = riscos + [f"TEXTO NÃO DITO TIRADO DA TELA: {n}" for n in notas[:6] if f"TEXTO NÃO DITO TIRADO DA TELA: {n}" not in riscos]
    return notas


def medir(edl: dict, pedido="", *, conhecidas=(), disputadas=None, vocabulario=None) -> dict:
    """O que `aplicar` tiraria deste EDL, sem mexer nele: {"notas", "de_fora", "disputadas", "dono"}. A conferência usa (as notas
    têm de voltar vazias) e passa o resto ao conserto, que assim julga IGUAL sem ler o pedido: `dono` é o texto do dono que a
    conferência usou (22/12, segunda rodada: sem ele o conserto tirava da tela o que o dono pediu e a conferência tinha aceitado)."""
    copia = copy.deepcopy(edl)
    notas = aplicar(copia, pedido, conhecidas=conhecidas, disputadas=disputadas, vocabulario=vocabulario, avisar=False)
    td = (copia.get("origem") or {}).get("texto_dito") or {}
    return {"notas": notas, "de_fora": list(td.get("de_fora") or []), "disputadas": list(td.get("disputadas") or []),
            "dono": texto_do_dono(pedido)[:DONO_MAX]}


def analises_ao_lado(fontes):
    """(`analise_de`, `entrada_de`) para `disputadas_no_filme` a partir das fontes da montagem ou da conferência: a análise e a
    transcrição automática guardada ficam ao lado do áudio da gravação (`derivados/<p>/<a>/`)."""
    import json
    import pathlib

    def pasta(fid):
        return pathlib.Path(fontes.audio(fid)).parent

    def analise_de(fid):
        arq = pasta(fid) / "analise.json"
        return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None

    def entrada_de(fid):
        arq = pasta(fid) / "ouvido_cerebro.json"
        return (json.loads(arq.read_text(encoding="utf-8")) or {}).get("entrada") if arq.exists() else None
    return analise_de, entrada_de
