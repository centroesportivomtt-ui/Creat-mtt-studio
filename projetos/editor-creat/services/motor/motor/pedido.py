"""Leitor do pedido do dono (onda 1 da releitura de 15/12, "o seu pedido manda").

Por que existe: até 15/12 o pedido de ajuste era lido por uma lista de palavras (`preservar_no_ajuste`) e o resto era
copiado da versão anterior. «Quero um criativo do zero, com tudo diferente» não usava nenhuma das palavras, e voltaram o
mesmo gancho, o mesmo fecho e a mesma música (bastidor do set, v9 a v11). A correção automática e o conserto rápido também
esqueciam o pedido: o @ que saiu a pedido do dono voltou na v9 de "marcos 71".

O que faz (regra simples, sem custo de API):
- `ler(texto)` classifica em pontual, revisão ou recriação e quebra o texto em itens conferíveis no EDL (sem logo, sem @,
  trilha diferente, volume da música, gancho novo, velocidade da fala, formato). O que o motor ainda não faz (3D) vira aviso
  ANTES de rodar, sem travar o resto do pedido. 15/12 (onda 2): o formato (9:16, 4:5, 1:1, 16:9) deixou de ser "não faço":
  `formato_da_peca` diz em que formato a versão sai (o último pedido vivo de formato manda; sem ele, o do formulário).
- `assinatura(edl)` e `atende(item, edl, antes)` conferem cada item no EDL montado.
- A lista viva dos pedidos do projeto (projetos.dados["pedidos"]): `registrar`, `marcar`, `vivos`, `desfeitos`, `reaplicar`.
  Cada pedido e cada item têm estado: aberto, atendido ou revogado (o dono pediu o contrário depois).
Funções puras: quem grava no banco é a rota (api/direcao.py) e a etapa de direção.
"""
from __future__ import annotations

import re
import unicodedata

from motor import legenda_pedida as LEG
from motor import telas_pedidas as TELAS

CLASSES = ("pontual", "revisao", "recriacao")
MAX_PEDIDOS = 30          # a lista viva guarda os 30 pedidos mais novos do projeto


def _n(txt) -> str:
    """Minúsculas e sem acento, mantendo a pontuação (o @ e o "4:5" contam)."""
    s = unicodedata.normalize("NFD", str(txt or "").lower())
    return " ".join("".join(ch for ch in s if unicodedata.category(ch) != "Mn").split())


# ---------------- classe do pedido ----------------
# recriação: o dono recusou o filme inteiro. Lista do diagnóstico de 15/12 (item 1) e afins.
# 15/12 (revisão da onda 1): saíram da lista positiva o que o dono usa justamente para dizer "mantém o filme" ou mudar um ponto
# só: «mantém o mesmo vídeo mas tira o @», «deixa igualzinho, só troca a palavra», «o resto igual ao anterior», «tive outra
# ideia: coloca o Ruan antes», «deixa o gancho mais viral», «recomeça a música no refrão». Recriação desliga toda proteção e,
# no ULTRA, chama 3 diretores: "mesmo vídeo"/"igual" só contam como QUEIXA («saiu o mesmo vídeo», «ficou igual ao anterior»);
# "mais viral", "outra ideia" e "recomeça" só contam ligados ao filme inteiro («o vídeo mais viral», «recomeça tudo»).
_FILME = r"(?:video|filme|tudo|criativo|reel|edicao)"
_RECRIACAO = re.compile(
    r"\bdo zero\b|\btud[oa] diferente|\btotalmente diferente|\bcompletamente diferente|\bbem diferente\b"
    r"|\brefa[zc]\w* tudo\b|\brefazer tudo\b|\brefa[zc]\w* do (?:zero|comeco|inicio)\b|\bnada mudou\b|\bnao mudou nada\b"
    r"|\bnao mudou (?:quase )?nada\b|\boutro criativo\b|\bcriativo novo\b|\bnovo criativo\b"
    r"|\b" + _FILME + r"\b[^.;,!?:]{0,15}?\bmais viral\b|\bmais viral\b[^.;,!?:]{0,8}?\b(?:o |esse |este )?" + _FILME + r"\b"
    r"|\boutra ideia (?:de|para|pro|pra) (?:o |um )?" + _FILME + r"\b|\b" + _FILME + r" com outra ideia\b"
    r"|\boutro conceito\b|\bconceito novo\b|\bnovo conceito\b|\bcomec\w* (?:tudo |o video |o filme )de novo\b|\bcomec\w* tudo\b"
    r"|\brecomec\w* (?:tudo|(?:o |esse |este )?(?:video|filme|criativo)|do (?:zero|comeco|inicio))\b"
    r"|\b(?:saiu|sai|ficou|fica|veio|vem|continua|continuou|esta|ta|e|era|virou)\s+(?:o |a |um |uma )?(?:mesm[oa] (?:video|filme|coisa|criativo)"
    r"|igual\w* (?:a |ao )?(?:anterior|v\d+|versao anterior|outra|de antes|antes))\b"
    r"|\boutra pegada\b|\boutra linguagem\b")
# pontual: um ponto do filme (tira, corta, troca a palavra, nesse trecho, 0:12)
_PONTUAL = re.compile(
    r"\b(?:tira|tirar|tire|remove|remover|corta|cortar|corte|apaga|apagar|corrige|corrigir|arruma|arrumar|conserta|consertar)\b"
    r"|\b\d{1,2}:\d{2}\b|\b(?:nesse|neste|esse|este|nessa|nesta|essa|esta) (?:trecho|ponto|parte|momento|pedaco|plano)\b|\baqui\b"
    r"|\bescrit[oa] errad|\blegenda errad|\bpalavra errad")


# ---------------- itens conferíveis ----------------
_NEG = r"(?:sem|tir\w*|remov\w*|apag\w*|retir\w*|nao (?:quero|qro|coloc\w*|poe|ponha|precisa|bota|mostra\w*))"
_POS = r"(?:volt\w*|coloc\w*|poe|ponha|bota\w*|quero|mostr\w*|inclu\w*|adicion\w*|com)"
_MUSICA = r"(?:musica|trilha|som de fundo)"

# (id, regex, texto para o dono, tipo, campo da direção, possível hoje)
# tipo "restricao": vale nas versões seguintes até o dono pedir o contrário; "mudanca": muda em relação à versão do pedido.
ITENS = (
    ("sem_logo", re.compile(_NEG + r"\b[^.;,!?]{0,25}?\blogo"), "Tirar a logo", "restricao", "fecho", False),
    ("com_logo", re.compile(_POS + r"\b[^.;,!?]{0,20}?\blogo"), "Voltar a logo", "restricao", "fecho", True),
    # 15/12 (revisão): o alvo é o @ ("@", "arroba"); "insta"/"instagram" só quando é o perfil no fecho («tira o insta do final»,
    # «sem o perfil do instagram»). «Vídeo sem cortes bruscos pro Instagram» e «não precisa legenda pro insta» são o destino do
    # filme e tiravam o @ do projeto inteiro (restrição viva, e a conferência do @ deixava de valer).
    ("sem_arroba", re.compile(_NEG + r"\b[^.;,!?]{0,25}?(?:@|\barroba\b|\b(?:perfil|conta|usuario|user)\b[^.;,!?]{0,12}?\b(?:insta|instagram)\b"
                              r"|\b(?:o |do |no )(?:insta|instagram)\b[^.;,!?]{0,6}?\b(?:d[oa] (?:fecho|final|fim)|n[oa] (?:fecho|final|fim)))"),
     "Tirar o @ do fecho", "restricao", "fecho", True),
    ("com_arroba", re.compile(_POS + r"\b[^.;,!?]{0,20}?(?:@|\barroba\b)"), "Voltar o @ no fecho", "restricao", "fecho", True),
    ("sem_musica", re.compile(r"\bsem " + _MUSICA + r"|\b(?:tir\w*|remov\w*|corta\w*) (?:a |o )?" + _MUSICA),
     "Tirar a música", "restricao", "trilha", True),
    ("trilha_diferente", re.compile(r"\b(?:mud\w*|troc\w*|outr[ao]|nov[ao]|diferente)\b[^.;,!?]{0,20}?\b" + _MUSICA + r"|\b" + _MUSICA
                                    + r"\b[^.;,!?]{0,15}?\b(?:diferente|nova|outra|ruim|chata|repetid\w*|enjoa\w*)"),
     "Trocar a música por outra", "mudanca", "trilha", True),
    ("volume_musica_baixo", re.compile(r"\b(?:abaix\w*|diminu\w*|reduz\w*|mais baix\w*|menos alt\w*)\b[^.;,!?]{0,20}?\b(?:volume|" + _MUSICA[3:-1]
                                       + r")|\b" + _MUSICA + r"\b[^.;,!?]{0,20}?\b(?:mais baix\w*|muito alt\w*|alta demais|abafando|por cima da (?:fala|voz))"),
     "Música mais baixa", "mudanca", "trilha", True),
    ("volume_musica_alto", re.compile(r"\b(?:aument\w*|sobe|subir|mais alt\w*)\b[^.;,!?]{0,20}?\b(?:volume|" + _MUSICA[3:-1]
                                      + r")|\b" + _MUSICA + r"\b[^.;,!?]{0,20}?\b(?:mais alt\w*|muito baix\w*|baixa demais|sumiu)"),
     "Música mais alta", "mudanca", "trilha", True),
    ("gancho_novo", re.compile(r"\b(?:gancho|abertura|comeco|inicio)\b[^.;,!?]{0,25}?\b(?:nov[oa]|outr[oa]|mud\w*|troc\w*|diferente|fraco|fraca"
                               r"|melhor|mais forte|chato|chata|ruim|sem graca)|\b(?:nov[oa]|outr[oa]|mud\w*|troc\w*|melhor\w*)\b[^.;,!?]{0,15}?\b"
                               r"(?:gancho|abertura|comeco|inicio)\b"),
     "Gancho novo", "mudanca", "gancho", True),
    # 30/12: «manter o ritmo acelerado» do pedido real virou «sem acelerar» (o contrário), reprovou a versão e custou outra direção e outra
    # montagem. «acelerado» só é queixa com o verbo de resultado, com a fala/voz ou com «demais/muito»
    ("fala_natural", re.compile(r"\b(?:muito|demais|tao|bastante|meio|ficou|esta|ta|saiu|veio|parece|soa|continua)\s+(?:\w+\s+){0,2}?acelerad\w*|\bacelerad\w* demais"
                                r"|(?<!mantendo a )(?<!manter a )(?<!quero a )\b(?:fala|voz|audio)\s+(?:\w+\s+){0,2}?acelerad\w*|\b(?:sem|nao|tir\w+)\s+(?:\w+\s+){0,3}?acelerad\w*|\b(?:rapid\w*|corrid\w*) demais|\bmuito (?:rapid\w*|corrid\w*)|\bfora de tempo|\bmais devagar"
                                r"|\bmais lent\w*|\bvelocidade normal|\bsem acelerar|\bnao acelera\w*|\btempo normal|\bvoz natural|\bfala natural"),
     "Fala na velocidade natural (sem acelerar)", "restricao", "vel_fala", True),
    ("fala_mais_rapida", re.compile(r"\b(?:acelera|acelerar|acelere)\b[^.;,!?]{0,12}?\b(?:fala|voz)|\b(?:fala|voz)\b[^.;,!?]{0,12}?\bmais rapid"),
     "Fala mais rápida", "mudanca", "vel_fala", True),
)
# o contrário de cada item: o pedido novo revoga o item antigo
OPOSTOS = {"sem_logo": ("com_logo",), "com_logo": ("sem_logo",), "sem_arroba": ("com_arroba",), "com_arroba": ("sem_arroba",),
           "fala_natural": ("fala_mais_rapida",), "fala_mais_rapida": ("fala_natural",),
           "volume_musica_baixo": ("volume_musica_alto", "sem_musica"), "volume_musica_alto": ("volume_musica_baixo", "sem_musica"),
           "sem_musica": ("trilha_diferente", "volume_musica_baixo", "volume_musica_alto"), "trilha_diferente": ("sem_musica",),
           "gancho_novo": ()}
CAMPO = {i[0]: i[4] for i in ITENS}

# o que o dono protegeu de propósito ("mantém a música", "o gancho está bom", "sem mexer no final")
# 15/12 (revisão da onda 1): "deixa" e "segura" sozinhos saíram. «deixa a música mais baixa» é o jeito mais comum de pedir
# MUDANÇA, e virava "manter a trilha" (o pedido era desfeito em silêncio). Agora "deixa"/"segura" só protegem com o
# complemento de permanência: «deixa a música como está», «deixa o gancho igual», «segura o final assim».
_ALVOS_MANTER = r"musica|trilha|gancho|abertura|fecho|final|legenda|letras|velocidade|cor|cores|estilo"
_MANTER = re.compile(r"\b(?:mant[ei]\w*|conserv\w*|sem mexer n[oa]s?|nao mex\w* n[oa]s?|nao mud\w*|nao troc\w*)\b"
                     r"[^.;,!?]{0,20}?\b(?P<alvo>" + _ALVOS_MANTER + r")\b"
                     r"|\b(?:deix[ae]\w*|segur[ae]\w*)\b[^.;,!?]{0,20}?\b(?P<alvo3>" + _ALVOS_MANTER + r")\b[^.;,!?]{0,15}?"
                     r"\b(?:como (?:esta|ta|estava|era)|igual\w*|assim|do jeito que|intact\w*|quiet\w*)"
                     r"|\b(?P<alvo2>musica|trilha|gancho|abertura|fecho|final|legenda|letras)\b[^.;,!?]{0,12}?\b(?:esta|ta|ficou|ficaram)\s+"
                     r"(?:bo[am]|otim[oa]|perfeit[oa]|legal|massa|show|certo|certa)\b")
# verbo de manter sem alvo de campo («mantém o mesmo vídeo», «deixa igualzinho», «o resto igual»): a oração não é recriação
_VERBO_MANTER = re.compile(r"\b(?:mant[ei]\w*|conserv\w*|sem mexer|nao mex\w*)\b|\bresto (?:fica |todo )?igual"
                           r"|\b(?:deix|segur)[ae]\w*\s+(?:o |a |tudo )?(?:mesm[oa]|igual\w*|como (?:esta|ta)|assim)")
# comparativo: o mesmo trecho que cita o campo pede mudança dele («mais baixa», «menos alta», «maior»)
_COMPARATIVO = re.compile(r"\b(?:mais|menos|maior|menor|melhor|pior)\b")
_CAMPO_MANTER = {"musica": "trilha", "trilha": "trilha", "gancho": "gancho", "abertura": "gancho", "fecho": "fecho", "final": "fecho",
                 "legenda": "estilo", "letras": "letras", "velocidade": "vel_fala", "cor": "estilo", "cores": "estilo", "estilo": "estilo"}

# ajuste pontual: o campo da direção e as palavras que mostram que o pedido mexe nele (aí ele não fica protegido sozinho).
# O gancho não entra: o trecho cortado pode ser o do gancho.
_CAMPOS_DO_PONTUAL = (
    ("trilha", re.compile(r"\b(?:musica|trilha|som|volume|batida|refrao)\b")),
    ("estilo", re.compile(r"\b(?:legenda\w*|letra\w*|fonte|cor|cores|estilo|tipografia|texto)\b")),
    ("letras", re.compile(r"\b(?:legenda\w*|letra\w*|tipografia)\b")),
    ("fecho", re.compile(r"\b(?:fecho|final|fim|logo|cta|encerramento|assinatura)\b|@|\barroba\b")),
    ("vel_fala", re.compile(r"\b(?:fala|voz|velocidade|rapid\w*|devagar|lent\w*|aceler\w*)\b")),
)

# o que o motor ainda não faz: aviso antes de rodar, sem travar o pedido
_VAGO = re.compile(r"\berrad\w*|\bruim\b|\bnao gostei|\bnao curti|\bnao ficou bo[am]|\bhorrivel|\bpessim\w*|\bfei[oa]\b"
                   r"|\bnao (?:esta|ta) bo[am]|\brefaz\w*\b|\bde novo\b|\bnao serve|\bnao e isso")
# 15/12 (onda 2): "9:16" também é pedido de formato («volta para 9:16» depois de um 4:5 revoga o 4:5)
# 15/12 (revisão da onda 2): com o formato virando item POSSÍVEL (revoga o anterior e reformata o filme inteiro), palavra solta
# não basta. «faz um quadrado vermelho atrás do preço» virava 1:1, «a cena dela deitada no sofá» e «tira aquele texto na
# horizontal» viravam 16:9. Agora: a proporção escrita (4:5, 1x1, 16/9, 9:16), menos hora e data («às 9:16», «dia 16/9»), ou
# a palavra com contexto de formato: «formato quadrado», «vídeo na horizontal», «filme deitado», «feed quadrado» ou um verbo
# de mudar o filme («volta pro vertical», «deixa na horizontal», «passa para quadrado»). «vertical», «em pé» e «retrato» são 9:16.
_FORMATO = re.compile(r"\b(4\s*[:x/]\s*5|1\s*[:x/]\s*1|16\s*[:x/]\s*9|9\s*[:x/]\s*16)\b")
_NAO_FORMATO_ANTES = re.compile(r"(?:\b(?:as|aos|ate|das|desde|dia|data)\s*)$")
_NAO_FORMATO_DEPOIS = re.compile(r"^\s*(?:h|hs|hr|hrs|horas?|min|minutos?)\b")
_PALAVRA_FORMATO = r"(quadrad[oa]|horizontal|deitad[oa]|paisagem|vertical|em pe|retrato)\b"
_FORMATO_PALAVRA = re.compile(
    r"\b(?:formato|proporcao|video|filme|reel|reels|post|feed|versao|corte|enquadramento)\s+(?:(?:em|no|na|de|do|da)\s+)?"
    r"(?:formato\s+)?" + _PALAVRA_FORMATO
    + r"|\b(?:volt\w*|deix\w*|mant\w*|pass\w*|vir\w*|mud\w*|troc\w*|faz\w*|quero|sai\w*|coloc\w*|bot\w*|refaz\w*|mont\w*"
    r"|export\w*)\s+(?:(?:o|a|esse|essa|este|esta)\s+(?:video|filme|reel|peca|versao|corte)\s+)?"
    r"(?:pro|pra|para o|para a|para|no|na|em|o|a)\s+(?:formato\s+)?" + _PALAVRA_FORMATO)
_TRES_D = re.compile(r"\b3\s?d\b|\btridimension\w*")
# 15/12 (onda 2): o formato pedido é feito (era "o editor ainda monta só em 9:16"). O aviso agora diz o que muda, antes de rodar,
# e só um formato fora da tabela (ex.: 2:3) continua impossível.
AVISO_FORMATO = ("Formato {f} ({w}x{h}): o filme sai em {f}, não em 9:16. Reenquadre pelo rosto, legenda e zona segura do {f}; "
                 "o resto do pedido segue.")
AVISO_FORMATO_FORA = "Formato {f}: o editor monta em 9:16, 4:5, 1:1 e 16:9. O filme sai em 9:16; o resto do pedido segue."
AVISO_3D = "3D: o kit do editor ainda não tem cena ou objeto 3D. O filme sai com grafismo 2D; o resto do pedido segue."
AVISO_LOGO = ("Tirar a logo: o fecho ainda sai sempre com a logo (o perfil de marca vem na onda 2). "
              "O @ e o resto do pedido seguem.")
AVISO_UMA_TRILHA = "Trocar a música: a biblioteca tem só uma música agora, então a trilha não muda. O resto do pedido segue."
AVISO_VAGO = ("O pedido não diz o que mudar. O diretor refaz a direção pelo texto e a versão nova não pode sair igual; "
              "para um ajuste certeiro, diga o quê (gancho, música, legenda, um trecho).")


def _formato_pedido(txt: str) -> str | None:
    for m in _FORMATO.finditer(txt):
        if _NAO_FORMATO_ANTES.search(txt[:m.start()]) or _NAO_FORMATO_DEPOIS.search(txt[m.end():]):
            continue                                       # «às 9:16», «dia 16/9»: hora e data, não formato
        return re.sub(r"\s*[x/]\s*|\s*:\s*", ":", m.group(1))
    m = _FORMATO_PALAVRA.search(txt)
    if not m:
        return None
    w = next(g for g in m.groups() if g)
    return "1:1" if w.startswith("quadrad") else "9:16" if w in ("vertical", "em pe", "retrato") else "16:9"


_GENERO = (r"(?:sertanej[oa]s?|forro|piseiro|samba|pagode|bossa|mpb|axe|reggae|rock|jazz|blues|lo ?fi|trap|rap|hip hop|funk|soul|eletronica|"
           r"techno|house|sax(?:ofone)?|piano|violao|orquestra)\b")
_MUSICA = re.compile(r"\b(?:musicas?|trilhas?|cancao|cancoes|som (?:de|do|no|ao) fundo|(?:d?ess[ae]|outra|a|uma) batida(?! de\b)|"
                     r"(?:uma|algo) (?:de|bem) natal(?:ina)?)\b")
# o gênero sozinho pode ser nome de loja ou objeto da cena («a logo da Eletrônica Silva», «o samba da vitrine»): só conta quando é
# o que se manda pôr ou trocar, ou com «no fundo»
_POR_GENERO = re.compile(r"\b(?:coloc\w*|coloqu\w*|bot\w*|poe\w*|ponha|troc\w*|troqu\w*|quer\w*|prefir\w*|prefer\w*|mud\w*|us[ae]\w*|toc\w*|toqu\w*|que tal|"
                         r"em vez d[aeo])\s+(?:(?:um|uma|uns|o|a|por|pra|pro|para|num|numa|algo|mais|bem|bom|boa|so|de|tipo|esse|essa|outro|outra|com|que|fosse|seja|ritmo|clima|"
                         r"som|fundo|brega|estilo)\s+){0,5}" + _GENERO + r"(?!\s+(?:d[aeo]s?|n[ao]s?)\b(?! fundo))(?!(?<=eletronica)\s+(?!(?:no|de|ao|com|mais|bem|animad\w*|leve|e)\b)\w)"
                         r"|\b" + _GENERO + r"\s+(?:\w+\s+){0,2}(?:no|de|ao) fundo\b(?! d[aeo]s?\b)")


def fala_da_musica(texto: str | None) -> bool:
    """22/12: o texto do dono fala da música do filme (não do som em geral)? Pelo nome, por «som de fundo», por «essa batida» (a batida de
    loja, assunto de filme, não é música) ou por mandar pôr um gênero («coloca um sertanejo no fundo»)."""
    t = _n(texto)
    return bool(_MUSICA.search(t) or _POR_GENERO.search(t))


def ler(texto: str | None, *, t_player=None, n_trilhas: int | None = None, formato: str | None = None, inicial: bool = False) -> dict:
    """Leitura do pedido: {classe, itens[], manter[], avisos[], vago}. Função pura, sem custo de API.
    `n_trilhas`: quantas músicas a biblioteca tem (1 = trocar a música não vai mudar nada: vira aviso).
    `formato`: o formato escolhido no formulário do pedido (diferente de 9:16 vira aviso)."""
    txt = _n(texto)
    oracoes = [o for o in re.split(r"[.;!?\n]+", txt) if o.strip()] or [txt]
    manter: list[str] = []
    trechos_manter: list[list] = []          # [oração, a, b] de cada "manter": o item de mudança só cai se for o MESMO trecho
    for k, o in enumerate(oracoes):
        for m in _MANTER.finditer(o):
            c = _CAMPO_MANTER.get(m.group("alvo") or m.group("alvo2") or m.group("alvo3"))
            if c:
                trechos_manter.append([k, m.start(), m.end(), c])
                if c not in manter:
                    manter.append(c)
    itens: list[dict] = []
    vistos: set = set()
    for ident, rx, rotulo, tipo, campo, possivel in ITENS:
        for k, o in enumerate(oracoes):
            mi = rx.search(o)
            if not mi or ident in vistos:
                continue
            # "não muda a música" não é pedido de música nova. 15/12 (revisão): só cai o item que é o mesmo trecho do "manter"
            # e sem comparativo («não muda a música, só abaixa o volume» continua pedindo volume mais baixo)
            if tipo == "mudanca" and not _COMPARATIVO.search(mi.group(0)) and any(
                    kk == k and c == campo and mi.start() < b and a < mi.end() for kk, a, b, c in trechos_manter):
                continue
            vistos.add(ident)
            itens.append({"id": ident, "texto": rotulo, "tipo": tipo, "campo": campo, "possivel": possivel})
    ids = {i["id"] for i in itens}
    # "tirar a logo e o @": o "com_*" só vale quando o "sem_*" do mesmo assunto não apareceu
    for a, b in (("sem_logo", "com_logo"), ("sem_arroba", "com_arroba"), ("fala_natural", "fala_mais_rapida")):
        if a in ids and b in ids:
            itens = [i for i in itens if i["id"] != b]
    if "sem_musica" in ids:
        itens = [i for i in itens if i["id"] not in ("trilha_diferente", "volume_musica_baixo", "volume_musica_alto")]
    avisos: list[str] = []
    # 15/12 (onda 2): formato da tabela vira item POSSÍVEL (o resolvedor monta no tamanho dele e a conferência confere); "9:16"
    # escrito no texto também é item (volta ao vertical). O do formulário só vira item quando não é o 9:16 de sempre.
    from motor.etapas.montagem import formatos as FMT
    f_txt = _formato_pedido(txt)
    f = f_txt or (formato if formato and formato != FMT.PADRAO else None)
    if f:
        valido = FMT.normalizar(f)
        itens.append({"id": "formato", "texto": f"Formato {valido or f}", "tipo": "restricao", "campo": "formato",
                      "possivel": valido is not None, "valor": valido or f})
        if valido is None:
            avisos.append(AVISO_FORMATO_FORA.format(f=f))
        elif valido != FMT.PADRAO:
            w, h = FMT.FORMATOS[valido]
            avisos.append(AVISO_FORMATO.format(f=valido, w=w, h=h))
    itens += LEG.itens(texto, ajuste=not inicial)                                       # 30/12: palavras por bloco e tipo de letra da legenda
    itens += TELAS.itens(texto, inicial)                            # 30/12: título, calendário, cartão, coração e barra que ele descreveu
    if _TRES_D.search(txt):
        itens.append({"id": "tres_d", "texto": "Elemento em 3D", "tipo": "mudanca", "campo": None, "possivel": False})
        avisos.append(AVISO_3D)
    if any(i["id"] == "sem_logo" for i in itens):
        avisos.append(AVISO_LOGO)
    if n_trilhas is not None and n_trilhas < 2:
        for i in itens:
            if i["id"] == "trilha_diferente":
                i["possivel"] = False
                avisos.append(AVISO_UMA_TRILHA)
    # 15/12 (revisão): oração com verbo de manter («mantém...», «sem mexer...») nunca vira recriação
    # (a parte da oração conta: «do zero, mas mantém a música» continua recriação; a música fica protegida pelo "manter")
    partes = [x for o in oracoes for x in re.split(r",|\bmas\b|\bso que\b", o) if x.strip()]
    if any(_RECRIACAO.search(x) and not _VERBO_MANTER.search(x) for x in partes):
        classe = "recriacao"
    elif t_player is not None or (_PONTUAL.search(txt) and not any(i["tipo"] == "mudanca" for i in itens)):
        classe = "pontual"
    else:
        classe = "revisao"
    # 15/12 (revisão da onda 1): o ajuste pontual também protege. Sem a cópia por palavras, «tira a parte do corredor» que caía
    # no diretor (sempre, com o Claude) voltava com outra música, outra legenda e outro fecho. No pontual, o que o pedido não
    # toca (nenhum item do campo e nenhuma palavra dele no texto) entra no "fica igual", na lista que o dono vê no cartão.
    auto: list[str] = []
    if classe == "pontual":
        tocados = {i.get("campo") for i in itens}
        for campo, rx in _CAMPOS_DO_PONTUAL:
            if campo not in manter and campo not in tocados and not rx.search(txt):
                manter.append(campo)
                auto.append(campo)
    # vago: queixa curta sem dizer o quê ("vídeo errado", "não gostei"); "coloca o Ruan antes do Marcos" é curto e não é vago
    vago = classe == "revisao" and not itens and not manter and len(txt.split()) <= 6 and bool(_VAGO.search(txt))
    if vago:
        avisos.append(AVISO_VAGO)
    return {"classe": classe, "itens": itens, "manter": manter, "avisos": avisos, "vago": vago, "manter_auto": auto}


def resumo(leitura: dict) -> str:
    """Uma linha para a mesa: 'Li o seu pedido: revisão; 2 itens: Tirar o @ do fecho, Gancho novo.'"""
    nome = {"pontual": "ajuste pontual", "revisao": "revisão", "recriacao": "recriação (do zero)"}[leitura.get("classe", "revisao")]
    its = [i["texto"] for i in leitura.get("itens") or [] if i.get("possivel", True)]
    txt = f"Li o seu pedido: {nome}"
    if its:
        txt += f"; {len(its)} item{'s' if len(its) != 1 else ''} conferido{'s' if len(its) != 1 else ''} no filme: " + ", ".join(its)
    if leitura.get("manter"):          # 15/12 (revisão): em palavras do dono (o pontual agora lista o que ele não tocou)
        nomes = {"trilha": "música", "estilo": "legenda", "letras": "letras", "fecho": "final", "vel_fala": "velocidade da fala",
                 "gancho": "gancho"}
        txt += "; fica igual: " + ", ".join(nomes.get(c, c) for c in leitura["manter"])
    return txt + "."


# ---------------- conferência no EDL ----------------
def _fechos(edl: dict) -> list[dict]:
    return [m for m in (edl or {}).get("motion") or [] if str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho"]


def _tem_arroba(props) -> bool:
    import json
    return "@" in json.dumps(props or {}, ensure_ascii=False)


def assinatura(edl: dict | None) -> dict | None:
    """O que os itens conferem num EDL: trilha, volume, gancho, @ e logo do fecho, velocidade da fala e formato."""
    if not isinstance(edl, dict):
        return None
    tr = edl.get("trilha") or {}
    aj = (edl.get("origem") or {}).get("ajustes") or {}
    gancho = [m for m in edl.get("motion") or [] if m.get("modelo") == "gancho" or m.get("id") == "gancho"]
    g = gancho[0].get("props") or {} if gancho else {}
    fechos = _fechos(edl)
    vels = [float(v.get("vel") or 1.0) for v in edl.get("voz") or [] if isinstance(v.get("vel"), (int, float))]
    fm = edl.get("formato") or {}
    w, h = fm.get("w"), fm.get("h")
    return {"show": bool(tr.get("show")), "trilha": tr.get("chave") if not aj.get("sem_trilha") else None, "ganho_db": float(tr.get("ganho_db", -14) or 0),
            "gancho": " / ".join(str(x) for x in (g.get("linhas") or g.get("texto_tela") or [])) + (
                f" > {(g.get('troca') or {}).get('para')}" if isinstance(g.get("troca"), dict) else ""),
            "arroba": any(_tem_arroba(m.get("props")) for m in fechos),
            "logo": any((m.get("props") or {}).get("logo") for m in fechos),
            "vel_max": max(vels) if vels else float(edl.get("vel_fala") or 1.0),
            "formato": _razao(w, h)}


def _razao(w, h) -> str | None:
    """15/12 (onda 2): a mesma tabela de formatos da montagem (um lugar só); fora dela, 'LxA'."""
    from motor.etapas.montagem import formatos as FMT
    if w is None or h is None:
        return None
    return FMT.razao(w, h) or f"{w}x{h}"


# 23/12: a cor que o dono pede para o texto grande da tela, pelo nome («deixa vermelho», «quero o texto amarelo»). Só vale verbo de pedir seguido
# da cor de DESTINO: «troca a letra vermelha por branca» é branca. Reclamação («o texto vermelho some»), nome próprio («Açougue Rosa») e cor de
# outra coisa (legenda, fundo, camisa) não contam.
CORES_DE_TEXTO = {"vermelh": "#E5231B", "amarel": "#FFD23F", "azu": "#1E63D6", "verde": "#1FA34A", "branc": "#FFFFFF", "pret": "#111111", "laranja": "#FF7A1A",
                  "rosa": "#FF4F9A", "rox": "#7B3FE4", "dourad": "#E0A526"}
_COR = r"(?:" + "|".join(CORES_DE_TEXTO) + r")(?:[oa]s?|l|is|s)?\b"
_TEXTO = r"(?:textos?|letras?|palavras?|titulos?|letreiros?|nomes?|escritas?)"
_ENCHE = rf"(?:\s+(?:tudo|ele|ela|isso|os?|as?|em|de|da|do|na|no|tela|grandes?|ser|ficar|cor|{_TEXTO})\b){{0,6}}?"
_COR_PEDIDA = re.compile(rf"\b(?:(?P<troca>(?:mud|troc|pass|alter|substitu)\w+)|(?:deix|coloc|bot|ponh|pint|quer|prefir|us[ae]|fa[zc])\w*|poe|{_TEXTO}{_ENCHE}\s+pod\w+)"
                         rf"{_ENCHE}(?P<para>\s+(?:para|pra|pro|por)(?:\s+(?:o|a|cor))?)?\s+(?P<cor>{_COR})(?:\s+(?:para|pra|pro|por)(?:\s+(?:o|a|cor))?\s+(?P<destino>{_COR}))?")
_RECLAMA = re.compile(r"\b(?:nao|nada|nunca|tir\w+|evit\w+|some[m]?|sum\w+|fei[oa]s?|ruim|ruins|horrive\w+|pessim\w+|ilegive\w+|dificil|apagad\w+|atrapalh\w+)\b")


def cor_do_texto(textos) -> str | None:
    """O #hex da última cor pedida para o texto grande, ou None. Na dúvida, None: o filme segue a cor da família."""
    ult = None
    for t in textos or []:
        for f in re.split(r"[.!?;\n,]+", str(t or "")):
            n = _n(f)
            for m in _COR_PEDIDA.finditer(n):
                qual = "destino" if m["destino"] else "cor"
                resto = re.match(rf"\s+(?:[oa]s?|n[oa]s?)\s+(?!{_TEXTO}|tela\b|lugar\b|filme\b|video\b)\w", n[m.end():])
                if (m["troca"] and not (m["para"] or m["destino"])) or _RECLAMA.search(n) or re.search(r"\bsem\b", n[:m.end()]) or (resto and not re.search(_TEXTO, m[0])):
                    continue
                if any(w[:1].isupper() and not w.isupper() for w in re.findall(r"\w+", f)[1:] if _n(w) == m[qual]):
                    continue                                    # maiúscula no meio da frase: é nome, não cor
                ult = next(h for k, h in CORES_DE_TEXTO.items() if m[qual].startswith(k))
    return ult


def formato_da_peca(pedido: dict | None, pedidos_vivos: list[dict] | None = None) -> str:
    """15/12 (onda 2, item 11): em que formato a próxima versão sai. Manda o pedido vivo MAIS NOVO com item de formato possível
    (o dono escreveu «Manter 4:5» na reprovação); sem ele, o formato do formulário do pedido; sem nada, 9:16. A direção decide
    isto num ponto só, antes de qualquer caminho que resolve (motor/etapas/direcao.py, `pedido_para_resolver`, revisão de 15/12)."""
    from motor.etapas.montagem import formatos as FMT
    for p in reversed(pedidos_vivos or []):
        for i in p.get("itens") or []:
            if i.get("id") == "formato" and i.get("estado") != "revogado" and i.get("possivel", True):
                f = FMT.normalizar(i.get("valor"))
                if f:
                    return f
    return FMT.normalizar((pedido or {}).get("formato")) or FMT.PADRAO


def atende(item: dict, edl: dict, antes: dict | None = None) -> bool | None:
    """True/False: o EDL atende o item. None: não dá para conferir no EDL (ou falta a versão de antes do pedido)."""
    a = assinatura(edl)
    if a is None:
        return None
    ident = item.get("id")
    if ident == "sem_logo":
        return not a["logo"]
    if ident == "com_logo":
        return a["logo"]
    if ident == "sem_arroba":
        return not a["arroba"]
    if ident == "com_arroba":
        return a["arroba"]
    if ident == "sem_musica":
        return a["trilha"] is None or a["show"]             # show ao vivo: o som é o da gravação, música nenhuma foi posta
    if ident == "fala_natural":
        return a["vel_max"] <= 1.001
    if ident == "formato":
        return a["formato"] == item.get("valor")
    if item.get("campo") == "tela" and isinstance(item.get("valor"), dict):
        return TELAS.presente(edl, item["valor"]) or (None if TELAS.ficou_de_fora(edl, item["valor"]) else False)
    if item.get("campo") == "legenda" and isinstance(item.get("valor"), dict):
        return LEG.atende(edl, item["valor"])
    if item.get("campo") == "chaves":                      # nenhuma delas dita no filme: não há o que destacar
        return True if (edl.get("origem") or {}).get("chaves_do_dono") else None
    if antes is None:
        return None
    if ident == "trilha_diferente":
        return a["trilha"] is not None and a["trilha"] != antes.get("trilha")
    if ident == "volume_musica_baixo":
        return a["trilha"] is not None and a["ganho_db"] < float(antes.get("ganho_db") or 0) - 0.5
    if ident == "volume_musica_alto":
        return a["trilha"] is not None and a["ganho_db"] > float(antes.get("ganho_db") or 0) + 0.5
    if ident == "gancho_novo":
        return bool(a["gancho"]) and a["gancho"] != antes.get("gancho")
    if ident == "fala_mais_rapida":
        return a["vel_max"] > float(antes.get("vel_max") or 1.0) + 0.005
    return None


# ---------------- a lista viva dos pedidos do projeto (projetos.dados["pedidos"]) ----------------
def _estado_pedido(p: dict) -> str:
    its = p.get("itens") or []
    vivos = [i for i in its if i.get("estado") != "revogado"]
    if its and not vivos:
        return "revogado"
    if not p.get("respondido_em"):
        return "aberto"
    pendentes = [i for i in vivos if i.get("possivel", True) and i.get("estado") != "atendido"]
    return "aberto" if pendentes else "atendido"


def registrar(dados: dict, texto: str, leitura: dict, *, de: str | None, antes: dict | None, em: str | None = None) -> dict:
    """Põe o pedido novo na lista viva (no fim) e revoga, nos pedidos antigos, o item que o novo contradiz ("volta o @" revoga
    "sem @"). Mexe em `dados` no lugar e devolve o pedido novo."""
    lista = dados.setdefault("pedidos", [])
    if not isinstance(lista, list):
        lista = dados["pedidos"] = []
    if de:                                                 # ajuste: o texto citado que já está na tela não vira elemento (nem encurta o título)
        telas, g = telas_vivas(lista), str((antes or {}).get("gancho") or "").replace("*", "")
        leitura["itens"] = [i for i in leitura.get("itens") or [] if i.get("campo") != "tela" or not TELAS.ja_no_filme(i["valor"], telas, g)]
    novos = {i["id"] for i in leitura.get("itens") or []}
    legenda = next((i for i in leitura.get("itens") or [] if i.get("campo") == "legenda"), None)
    outra_letra = legenda is None and bool(de) and LEG.mexe_na_letra(texto)       # «quero a legenda cursiva»: daí em diante quem escolhe é o diretor
    for p in lista:
        for i in p.get("itens") or [] if legenda or outra_letra else []:
            if i.get("campo") == "legenda" and i.get("estado") != "revogado":
                i["estado"] = "revogado"
                if legenda:                                # «5 palavras por bloco» depois de «Montserrat»: a letra continua
                    legenda.update(LEG.item(LEG.juntar(i["valor"], legenda["valor"])))
        for i in p.get("itens") or []:
            contra = set(OPOSTOS.get(i.get("id")) or ()) & novos
            # 15/12 (onda 2): o formato é restrição, mas um formato novo substitui o antigo («agora em 1:1» depois de «4:5»)
            if i.get("estado") != "revogado" and (contra or (i.get("id") in novos and (i.get("tipo") == "mudanca" or i.get("id") == "formato"))):
                i["estado"] = "revogado"
        vivas = [i for i in p.get("itens") or [] if i.get("campo") == "tela" and i.get("estado") != "revogado"]
        for k in TELAS.negados(texto, [i["valor"] for i in vivas]):      # 30/12: «tira o calendário»
            vivas[k]["estado"] = "revogado"
        for i in vivas:                                    # um título, um calendário, uma barra por filme: o pedido novo do mesmo tipo substitui
            if i["valor"]["tipo"] != "aviso" and any(x.get("campo") == "tela" and x["valor"]["tipo"] == i["valor"]["tipo"] for x in leitura.get("itens") or []):
                i["estado"] = "revogado"
        p["estado"] = _estado_pedido(p)
    n = 1 + max((int(str(p.get("id", "pd0"))[2:] or 0) for p in lista if str(p.get("id", "")).startswith("pd")
                 and str(p.get("id"))[2:].isdigit()), default=0)
    novo = {"id": f"pd{n}", "texto": str(texto or "")[:500], "de": de, "em": em, "classe": leitura.get("classe"),
            "itens": [dict(i, estado="aberto") for i in leitura.get("itens") or []], "manter": list(leitura.get("manter") or []),
            "antes": antes, "estado": "aberto"}
    lista.append(novo)
    del lista[:-MAX_PEDIDOS]
    return novo


def vivos(dados: dict | None) -> list[dict]:
    """Os pedidos que ainda valem (não revogados), do mais antigo ao mais novo."""
    lista = (dados or {}).get("pedidos")
    return [p for p in lista if isinstance(p, dict) and p.get("estado") != "revogado"] if isinstance(lista, list) else []


def restricoes(pedidos: list[dict]) -> list[str]:
    """Ids das restrições vivas (sem_arroba, fala_natural...): vão em edl.origem.restricoes, que a conferência lê."""
    return sorted({i["id"] for p in pedidos for i in p.get("itens") or [] if i.get("tipo") == "restricao" and i.get("estado") != "revogado" and i.get("campo") not in ("tela", "chaves", "legenda")})


def chaves_vivas(pedidos: list[dict] | None) -> list[str]:
    """30/12: as palavras que o dono mandou destacar na legenda (o pedido mais novo que lista)."""
    out: list[str] = []
    for p in pedidos or []:
        for i in p.get("itens") or [] if p.get("estado") != "revogado" else []:
            if i.get("campo") == "chaves" and i.get("estado") != "revogado":
                out = [*out, *(x for x in i["valor"] if x not in out)] if i.get("soma") else list(i["valor"])      # «destaca também» soma
    return out


def sem_telas_do_tema(pedidos: list[dict]) -> list[dict]:
    """30/12: pedido que vira SÉRIE. O título e os painéis falam de um filme só («no do açougue, título X; no da padaria, título Y») e não dá para
    saber de qual: em cada filme fica só a barra das redes, que é de todos; o resto é do diretor, que lê o pedido e o tema."""
    fica = lambda i: i.get("campo") != "tela" or i["valor"]["tipo"] == "redes"                  # noqa: E731
    return [{**p, "itens": [i for i in p.get("itens") or [] if fica(i)]} for p in pedidos or []]


def sem_telas(leitura: dict) -> dict:
    """A releitura do ajuste na etapa de direção: as telas registradas já têm quem as ponha (resolvedor) e quem as cobre (pedido_atendido). Reler sem
    o filtro de `registrar` cobrava do diretor um item que ninguém ia pôr, e a rodada acabava sem versão."""
    return {**leitura, "itens": [i for i in leitura.get("itens") or [] if i.get("campo") not in ("tela", "chaves", "legenda")]}


def legenda_viva(pedidos: list[dict] | None, texto: str | None = None) -> dict | None:
    """30/12: a legenda que o dono descreveu (motor/legenda_pedida.py), a do pedido mais novo que vale. O projeto de antes não tem o item
    registrado: lê o `texto` do pedido, a não ser que um ajuste de depois já tenha falado da letra."""
    todos = [i for p in pedidos or [] for i in p.get("itens") or [] if i.get("campo") == "legenda" and isinstance(i.get("valor"), dict)]
    if todos:
        return next((i["valor"] for i in reversed(todos) if i.get("estado") != "revogado"), None)
    if pedidos and all(p.get("de") for p in pedidos):       # o pedido do começo foi todo revogado: a legenda dele também
        return None
    v = LEG.ler(texto)
    for p in pedidos or []:
        if p.get("de"):
            novo = LEG.ler_ajuste(p.get("texto"))
            v = LEG.juntar(v, novo) if novo else None if LEG.mexe_na_letra(p.get("texto")) else v
    return v


def telas_vivas(pedidos: list[dict] | None) -> list[dict]:
    """30/12: os elementos gráficos que o dono descreveu e ainda valem (motor/telas_pedidas.py), do pedido mais antigo ao mais novo."""
    return [i["valor"] for p in pedidos or [] if p.get("estado") != "revogado" for i in p.get("itens") or []
            if i.get("campo") == "tela" and i.get("estado") != "revogado" and isinstance(i.get("valor"), dict)]


def marcar(dados: dict, edl: dict, versao: str) -> list[dict]:
    """Depois de uma versão nova: cada item vivo vira atendido ou aberto conforme o EDL. O pedido mais novo sem resposta
    passa a ser respondido por esta versão. Devolve [{pedido, item, texto, atendido}] dos itens conferidos."""
    out = []
    lista = vivos(dados)
    for p in lista:
        if not p.get("respondido_em"):
            p["respondido_em"] = versao
        for i in p.get("itens") or []:
            if i.get("estado") == "revogado" or not i.get("possivel", True):
                continue
            r = atende(i, edl, p.get("antes"))
            if r is None:
                continue
            i["estado"] = "atendido" if r else "aberto"
            if r:
                i.setdefault("atendido_em", versao)
            else:
                i.pop("atendido_em", None)
            out.append({"pedido": p.get("id"), "item": i["id"], "texto": i.get("texto"), "atendido": r})
        p["estado"] = _estado_pedido(p)
    return out


def desfeitos(pedidos: list[dict], edl: dict) -> list[dict]:
    """Itens ATENDIDOS que o EDL novo desfaz (o @ que voltou, a música antiga que voltou)."""
    out = []
    for p in pedidos or []:
        for i in p.get("itens") or []:
            if i.get("estado") == "atendido" and atende(i, edl, p.get("antes")) is False:
                out.append(dict(i, pedido=p.get("id")))
    return out


def campos_atendidos(pedidos: list[dict]) -> list[str]:
    """Campos da direção que um item atendido mudou (trilha, gancho, vel_fala, fecho): a correção automática não os troca."""
    cs = []
    for p in pedidos or []:
        for i in p.get("itens") or []:
            c = i.get("campo")
            if i.get("estado") == "atendido" and c and c not in ("formato", "tela", "chaves", "legenda") and c not in cs:
                cs.append(c)
    return cs


def reaplicar(edl: dict, itens: list[dict]) -> list[str]:
    """Reaplica no EDL o que dá para reaplicar sem diretor (hoje: tirar o @ do fecho). Mexe no lugar; devolve o que fez."""
    feitos = []
    ids = {i.get("id") for i in itens}
    if "sem_arroba" in ids:
        mexeu = False
        for m in _fechos(edl):
            pr = m.get("props") or {}
            if pr.get("arroba"):
                pr["arroba"] = None
                mexeu = True
            for k in ("apoio", "cta"):
                v = pr.get(k)
                if isinstance(v, str) and "@" in v:
                    pr[k] = " · ".join(x for x in (s.strip() for s in re.sub(r"@[\w.]+", "", v).split("·")) if x) or None
                    mexeu = True
                elif isinstance(v, list) and any("@" in str(x) for x in v):
                    pr[k] = [x for x in (re.sub(r"@[\w.]+", "", str(s)).strip() for s in v) if x]
                    mexeu = True
        if mexeu:
            feitos.append("tirei o @ do fecho de novo (pedido do dono)")
    leg = next((i["valor"] for i in reversed(itens) if i.get("campo") == "legenda" and isinstance(i.get("valor"), dict)), None)
    if leg and LEG.atende(edl, leg) is False and LEG.aplicar(edl, leg):      # 30/12: o conserto ou o ajuste partiu de um filme com outra legenda
        o = edl.get("origem") or {}
        meus = [list(x) for x in (o.pop("texto_rosto", None) or {}).get("trechos_escritos") or []]
        lg = edl["legendas"]
        if lg.get("y_trechos"):                            # as alturas que o encaixe escreveu para a letra de antes
            lg["y_trechos"] = [x for x in lg["y_trechos"] if list(x) not in meus]
        o.pop("letra", None)                               # a letra dos outros textos e o encaixe são refeitos com ela
        feitos.append("a legenda voltou para a que o dono pediu")
    return feitos


def reaplicar_direcao(direcao: dict, itens: list[dict]) -> None:
    """O mesmo de `reaplicar`, na direção guardada (a próxima correção parte dela e não traz o @ de volta). Mexe no lugar."""
    if not isinstance(direcao, dict) or "sem_arroba" not in {i.get("id") for i in itens}:
        return
    fe = direcao.get("fecho")
    if isinstance(fe, dict):
        fe["arroba"] = None
        for k in ("apoio", "cta"):
            if isinstance(fe.get(k), str) and "@" in fe[k]:
                fe[k] = " ".join(re.sub(r"@[\w.]+", "", fe[k]).split()) or (None if k == "apoio" else fe[k])


def para_prompt(pedidos: list[dict]) -> str:
    """Linhas dos pedidos vivos para o diretor (o que já foi atendido não pode ser desfeito)."""
    linhas = []
    for p in pedidos or []:
        its = [i for i in p.get("itens") or [] if i.get("estado") != "revogado" and i.get("campo") != "chaves"]
        feitos = [i["texto"] for i in its if i.get("estado") == "atendido"]
        abertos = [i["texto"] for i in its if i.get("estado") != "atendido" and i.get("possivel", True)]
        if not feitos and not abertos:
            continue
        t = f"- «{str(p.get('texto') or '')[:160]}»" + (f" (pedido na {p['de']})" if p.get("de") else "")
        if feitos:
            t += "; atendido, não desfaça: " + ", ".join(feitos)
        if abertos:
            t += "; ainda em aberto: " + ", ".join(abertos)
        linhas.append(t)
    return "\n".join(linhas)


def nao_repita(direcao: dict | None, pular=()) -> str:
    """Recriação: o que a versão recusada usou e a nova não pode repetir (gancho, trilha, família de legenda, transições,
    conceito, fecho). 15/12 (revisão): `pular` = o que o dono mandou manter («do zero, mas mantém a música») fica fora da lista."""
    d = direcao if isinstance(direcao, dict) else {}
    pular = set(pular or ())
    partes = []
    g = d.get("gancho") or {}
    if g.get("texto_tela") and "gancho" not in pular:
        troca = g.get("troca") or {}
        partes.append("gancho «" + " / ".join(map(str, g["texto_tela"])) + "»" + (f" (riscado para «{troca.get('para')}»)" if troca.get("para") else ""))
    tr = d.get("trilha") or {}
    if (tr.get("id") or tr.get("clima")) and "trilha" not in pular:
        partes.append(f"trilha «{tr.get('id') or 'a mesma'}» (clima {tr.get('clima', '?')})")
    if "estilo" not in pular:
        partes.append(f"família de legenda «{d.get('estilo') or 'padrao'}»" + (" com letras" if d.get("letras") else ""))
    saidas = sorted({str(b.get("saida")) for b in d.get("blocos") or [] if b.get("saida") and b.get("saida") not in ("corte_batida", "corte")})
    if saidas:
        partes.append("transições " + ", ".join(saidas))
    if d.get("conceito"):
        partes.append(f"conceito «{str(d['conceito'])[:160]}»")
    fe = d.get("fecho") or {}
    if fe.get("cta") and "fecho" not in pular:
        partes.append(f"fecho «{fe['cta']}»")
    return "; ".join(partes)
