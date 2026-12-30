"""SENTIDO DA LEGENDA (22/12): onde a página pode quebrar e o que nunca se separa. É o espelho de packages/kit/kit/sentido.js: as
mesmas listas e a mesma conta, e um teste roda os dois lado a lado (tests/test_legenda_sentido_2212.py).

Por que: a batida de loja saiu com as páginas «lá né», «é tenho», «ml 49» e «e de». A página enchia até 5 palavras e quebrava onde
caísse; o número de até 2 algarismos contava como palavra curta e colava na unidade de trás («ml 49»); e a pontuação da transcrição,
que diz onde a frase acaba, era jogada fora antes de a legenda nascer.

Regras, na ordem (as do kit):
  1. limite duro, força 3 (página nova sempre): pausa > 0,45 s (até 1 s depois de artigo ou preposição não conta: é quem fala
     procurando a palavra, a frase segue), pontuação final escrita na palavra e marca de força 3 (outra gravação);
  2. fim de frase pela marca de força 2 (a pontuação da transcrição, com a fala corrida): a frase acaba ali, mas é PREFERÊNCIA e
     não obrigação: a página que ficaria no ar menos que o tempo de leitura junta na vizinha (regra 5);
  3. a frase que cabe na página fica inteira; a que não cabe é cortada no melhor ponto: na vírgula, nunca dentro do que anda junto
     (artigo, preposição e conjunção com a palavra seguinte; «lá», «né», «aí» com a de antes; número com a unidade; «R$» com o
     número; «dois por um»; nome próprio de duas palavras), sem palavra órfã nem página só de palavra vazia;
  4. (a página só de palavras vazias é evitada no próprio corte, regra 3; a regra à parte que a juntava na vizinha saiu na
     segunda volta: em 300 mil falas sorteadas ela nunca tirou uma página dessas que o corte já não tivesse evitado);
  5. LEITURA MÍNIMA (22/12, segunda volta: a regra 2 sozinha fazia a legenda piscar, «Então gente» 0,17 s no ar): a página que fica
     menos de 0,6 s (ou 0,2 s por palavra) até a seguinte nascer junta na vizinha da mesma fala corrida quando as duas cabem em
     `por_pagina`; se não cabem e ela fica menos de 0,6 s, a vizinha cede as palavras que faltam (o mínimo que resolve), num ponto que não
     separa nada que anda junto. Nunca atravessa limite duro (pausa, outra gravação). 23/12, só no motor: a página que o aperto
     por plano encurtou e fica 0,5 s no ar fecha na marca de frase e não pega palavra do outro lado dela;
  6. segunda palavra-chave: a página quebra antes dela e do artigo que anda com ela.
`marcas`: [[t, força]] no tempo do filme (a pontuação que o resolvedor prende a cada palavra da legenda, 5º campo, mais as trocas
de gravação da voz): 1 = vírgula, 2 = fim de frase, 3 = outra gravação (outra pessoa, outro lugar). A marca vale para o limite
entre a palavra que começa antes de t e a que começa em t; palavra tirada da legenda não desloca marca nenhuma.

Palavra: lista do EDL [t0, t1, texto, chave, pontuação antes] ou dicionário do kit {"t", "i", "f", "chave"}."""
from __future__ import annotations

import re

PAUSA = 0.45
PAUSA_LIGADA = 1.0        # depois de artigo ou preposição a pausa só é fim de frase acima disto
LEITURA_MIN = 0.6         # 22/12: a página fica pelo menos isto no ar (do nascimento até a seguinte nascer)...
LEITURA_PALAVRA = 0.2     # ...ou isto por palavra, o que for maior
LEITURA_SOBRA = 0.45      # depois da última palavra, a página sem vizinha colada ainda fica isto no ar (a pausa mínima)
LEITURA_NA_MARCA = 0.5    # 23/12: a página que o aperto do plano encurtou e fica isto no ar não atravessa a marca de frase
VAZIAS = frozenset(("a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "um", "uma", "que",
                    "pra", "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"))
LIGA_FRENTE = frozenset(("a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no", "na", "nos",
                         "nas", "num", "numa", "por", "pra", "pro", "pras", "pros", "para", "pelo", "pela", "pelos", "pelas", "com",
                         "sem", "ao", "à", "às", "aos", "e", "ou", "mas", "nem", "que", "se", "me", "te", "lhe", "meu", "minha", "meus",
                         "minhas", "seu", "sua", "seus", "suas", "nosso", "nossa", "esse", "essa", "esses", "essas", "este", "esta",
                         "aquele", "aquela", "cada", "não", "é", "tá"))
# artigo, preposição e conjunção: a palavra que nunca fica sozinha numa linha (`linhas`)
SOLTAS = frozenset(("a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "num",
                    "numa", "por", "pra", "pro", "pras", "pros", "para", "pelo", "pela", "pelos", "pelas", "com", "sem", "ao", "à", "às",
                    "aos", "e", "ou", "mas", "nem", "que", "se"))
LIGA_TRAS = frozenset(("né", "lá", "cá", "aí", "ó", "viu", "hein"))
UNIDADES = frozenset(("ml", "l", "lt", "litro", "litros", "kg", "g", "gr", "quilo", "quilos", "kilo", "kilos", "grama", "gramas",
                      "centavo", "centavos", "real", "reais", "cm", "mm", "m", "km", "metro", "metros", "un", "unidade", "unidades",
                      "hora", "horas", "minuto", "minutos", "segundo", "segundos", "dia", "dias", "mês", "meses", "ano", "anos", "vez",
                      "vezes", "x"))
EXTENSO = frozenset(("um", "uma", "dois", "duas", "três", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze",
                     "doze", "treze", "quatorze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove", "vinte",
                     "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa", "cem", "cento", "duzentos",
                     "trezentos", "quinhentos", "mil", "meio", "meia"))
ENTRE_NUMEROS = frozenset(("por", "e", "vírgula", "virgula", "com"))
EPS = 1e-3


def _cru(t) -> str:
    return re.sub(r"^[~*]+|[*]+$", "", str(t).strip())


def nu(t) -> str:
    return re.sub(r"[\W_]", "", _cru(t).lower())


def tem_digito(t) -> bool:
    return bool(re.search(r"[0-9]", str(t)))


def maiuscula(t) -> bool:
    return _cru(t)[:1].isupper()


def fim_forte(t) -> bool:
    return bool(re.search(r"[.!?…]$", _cru(t)))


def fim_fraco(t) -> bool:
    return bool(re.search(r"[,;:]$", _cru(t)))


def unidade(t) -> bool:
    return nu(t) in UNIDADES or _cru(t).startswith("%")


def numero(t) -> bool:
    return tem_digito(t) or nu(t) in EXTENSO


def vazia(t) -> bool:
    """Palavra vazia: não segura uma página sozinha. Número nunca é vazio («49» tem 2 letras e é o preço)."""
    s = nu(t)
    if not s or tem_digito(t) or re.search(r"\s", str(t).strip()):
        return False
    return len(s) <= 2 or s in VAZIAS or s in LIGA_TRAS or (s in LIGA_FRENTE and s != "não")


def _v(w) -> tuple:
    """(texto, início, fim, chave) de uma palavra do EDL ou do kit."""
    if isinstance(w, dict):
        i = float(w["i"])
        return str(w["t"]), i, float(w.get("f", i + 0.25)), bool(w.get("chave"))
    return str(w[2]), float(w[0]), float(w[1]), len(w) > 3 and bool(w[3])


def forcas_das_marcas(ws: list, marcas=()) -> list[int]:
    """A maior força de marca no limite antes de cada palavra k (k >= 1): a marca cujo tempo cai depois do começo da palavra k-1 e
    até o começo da palavra k. `ws`: saída de `_v`, em ordem de tempo. Uma passada só (as marcas entram em ordem)."""
    M = [0] * len(ws)
    ms = sorted(([float(x[0]), int(x[1])] for x in marcas or ()), key=lambda x: x[0])
    j = 0
    for k in range(1, len(ws)):
        while j < len(ms) and ms[j][0] <= ws[k - 1][1] + EPS:  # marca até o começo da palavra de antes: já passou
            j += 1
        n = j
        while n < len(ms) and ms[n][0] <= ws[k][1] + EPS:
            M[k] = max(M[k], ms[n][1])
            n += 1
    return M


def limites(ws: list, marcas=(), M: list | None = None) -> list[int]:
    """Força do limite antes de cada palavra k (k >= 1): 3 = duro (pausa, pontuação final escrita, outra gravação ou outra voz),
    2 = fim de frase pela marca com a fala corrida (preferência: ver LEITURA MÍNIMA), 1 = vírgula, 0 = nada. `ws`: saída de `_v`."""
    L = [0] * len(ws)
    M = forcas_das_marcas(ws, marcas) if M is None else M
    for k in range(1, len(ws)):
        a, b, m = ws[k - 1], ws[k], M[k]
        pausa = b[1] - a[2]
        ligada = nu(a[0]) in LIGA_FRENTE and not tem_digito(a[0]) and not fim_fraco(a[0]) and m == 0 and pausa <= PAUSA_LIGADA
        if (pausa > PAUSA and not ligada) or fim_forte(a[0]) or m >= 3:
            L[k] = 3
        elif m == 2:
            L[k] = 2
        elif (fim_fraco(a[0]) or m == 1) and nu(b[0]) not in LIGA_TRAS:      # «biscoito, né»: a vírgula não separa o «né»
            L[k] = 1
    return L


# ---------------------------------------------------------------- a marca presa à palavra (22/12, segunda volta)
# A pontuação que vem ANTES de uma palavra da legenda mora no 5º campo dela: [t0, t1, texto, chave, pontuação antes]
# (1 = vírgula, 2 = fim de frase, 3 = outra voz: quem filma fala no meio de quem aparece). Era uma lista à parte pelo relógio
# (`legendas.frases`) e o corte pelo som, que anda as palavras 0,2 a 0,5 s, deixava a marca no tempo velho: a frase voltava a
# quebrar no lugar errado («é tenho», «ml 49 centavos chega»). Presa à palavra, quem mexe no tempo leva as duas juntas sem saber.
def marcas_das_palavras(pal: list) -> list[list]:
    """[[t, força]] das marcas presas às palavras (o tempo é o começo da própria palavra, sempre o de agora)."""
    out = []
    for w in pal or ():
        if isinstance(w, dict) or len(w) < 5:
            continue
        try:
            if int(w[4]) > 0:
                out.append([float(w[0]), int(w[4])])
        except (TypeError, ValueError):
            continue
    return out


def prender_marcas(pal: list, marcas) -> None:
    """NO LUGAR: prende cada marca [t, força] à palavra que começa em t (ou à primeira depois dele). Com alguma marca, todas as
    palavras ficam com o 5º campo (0 = nada antes); sem nenhuma, a lista não muda."""
    ordem = sorted((w for w in pal if not isinstance(w, dict)), key=lambda w: float(w[0]))
    ws = [_v(w) for w in ordem]
    M = forcas_das_marcas(ws, marcas)
    if not any(M) and not any(len(w) > 4 for w in ordem):
        return
    for w, m in zip(ordem, M):
        while len(w) < 5:
            w.append(0)
        w[4] = max(int(w[4] or 0), m)


NEGAM = ("não", "nao", "nunca", "nem", "jamais", "sem")


def com_o_resto_da_negacao(pal: list, fora: set, max_palavras: int = 6) -> set:
    """`fora` e o que sobraria da oração cuja negação saiu. 30/12 (prova real, painel «FECHADO: DOMINGOS E FERIADOS»): a página «não vamos mais»
    esperou o painel sair e a seguinte ficou na tela dizendo o contrário da fala: «ABRIR INFELIZMENTE». A sobra sai junto até o fim da oração
    (vírgula, frase nova ou pausa). Só com o «não» colado no corte (até 3 palavras antes), nunca com número na sobra (é o preço, a hora) e nunca
    pela metade: oração que passa de `max_palavras` fica como está."""
    fora = set(fora or ())
    sai = set(fora)
    for k in sorted(fora):
        if k + 1 in fora or k + 1 >= len(pal):
            continue
        i, perto = k, []                                    # as últimas palavras tiradas, dentro da mesma oração
        while i in fora and len(perto) < 4:
            perto.append(nu(pal[i][2]))
            if _oracao_nova(pal, i):
                break
            i -= 1
        if not any(p in NEGAM for p in perto):
            continue
        resto = []
        for j in range(k + 1, len(pal)):
            if _oracao_nova(pal, j):
                break
            resto.append(j)
        if resto and len(resto) <= max_palavras and not any(numero(pal[j][2]) for j in resto):
            sai |= set(resto)
    return sai


def _oracao_nova(pal: list, j: int) -> bool:
    if j <= 0:
        return True
    w, a = pal[j], pal[j - 1]
    return int((w[4] if len(w) > 4 else 0) or 0) >= 1 or float(w[0]) - float(a[1]) > 0.6 or bool(re.search(r"[.,!?;:]$", str(a[2])))


def sem_palavras(pal: list, fora) -> list:
    """`pal` sem as palavras de índice em `fora`, numa lista nova. 22/12 (conserto da junção): a marca de fim de frase mora na
    PRIMEIRA palavra da frase; quem tirava essa palavra (palavra duvidosa, preço proibido, segunda escuta) levava a marca embora e
    a página juntava duas frases («chega pra loja tenho | suco hoje então vem»). A marca da palavra tirada passa para a primeira
    palavra que fica depois dela (vale a maior). Todo passo que tira palavra de `legendas.palavras` usa esta função."""
    fora = set(fora or ())
    out, pend = [], 0
    for k, w in enumerate(pal or ()):
        lista = isinstance(w, (list, tuple))
        try:
            m = int(w[4] or 0) if lista and len(w) > 4 else 0
        except (TypeError, ValueError):
            m = 0
        if k in fora:
            pend = max(pend, m)
            continue
        if pend > m and lista and len(w) > 2:
            w = list(w) + [0] * (5 - len(w))
            w[4] = pend
        pend = 0
        out.append(w)
    return out


def prender_troca_de_voz(pal: list, vozes) -> None:
    """NO LUGAR: a palavra em que a fala passa de quem aparece para quem filma (ou volta) fica marcada com força 3 (`vozes`:
    [[t0, t1]] da voz de trás, `legendas.vozes`): a página nunca mistura as duas pessoas, nem depois de o tempo andar."""
    ordem = sorted((w for w in pal if not isinstance(w, dict)), key=lambda w: float(w[0]))
    fora = [any(float(a) - 0.02 <= float(w[0]) < float(b) for a, b in vozes or ()) for w in ordem]
    prender_marcas(pal, [[float(ordem[k][0]), 3] for k in range(1, len(ordem)) if fora[k] != fora[k - 1]])


def gruda(ws: list, k: int, ini: int, fim: int) -> int:
    """As duas palavras do limite k andam juntas? 0 = não; 2 = nunca se separam (número e unidade, «R$» e número, nome de duas
    palavras); 1 = andam juntas, mas é onde se corta quando não há outro jeito (artigo ou preposição e a palavra seguinte, «lá»
    e «né» e a de antes: «o | Grupo Boa Feira | aí» quando a linha só leva 3). (a frase vai de ini a fim, fim fora)"""
    a, b = ws[k - 1][0], ws[k][0]
    sa, sb = nu(a), nu(b)
    if fim_forte(a):
        return 0
    if sb in LIGA_TRAS:
        return 1
    if fim_fraco(a):
        return 0
    if numero(a) and unidade(b):
        return 2
    if sa == "r" and "$" in str(a) and tem_digito(b):
        return 2
    if numero(a) and sb in ENTRE_NUMEROS and k + 1 < fim and numero(ws[k + 1][0]):
        return 2
    if numero(b) and sa in ENTRE_NUMEROS and k - 2 >= ini and numero(ws[k - 2][0]):      # 30/12: «5 por | 2»: a outra metade do mesmo número
        return 2
    if k - 1 > ini and maiuscula(a) and maiuscula(b):
        return 2
    return 1 if sa in LIGA_FRENTE and not tem_digito(a) else 0


def _forte(w) -> bool:
    return bool(w[3]) or tem_digito(w[0])


def _todas_vazias(ws, a, b) -> bool:
    return b > a and all(vazia(ws[k][0]) for k in range(a, b))


def _cortar(ws, L, ini, fim, por) -> list[list[int]]:
    """Corta a frase [ini, fim) em páginas de até `por` palavras, escolhendo o limite de mais pontos (a mesma conta do kit).
    `por`: número, ou função do índice da palavra que abre a página (só o motor: o aperto por plano, `faixas(por_de=...)`)."""
    P = por if callable(por) else (lambda _i: por)
    pags, i = [], ini
    while fim - i > P(i):
        melhor, onde = -10 ** 9, i + 1
        for j in range(i + 1, i + P(i) + 1):
            g = 0 if L[j] == 1 else gruda(ws, j, ini, fim)
            s = 2 * (j - i)                                       # quanto mais cheia, melhor
            if L[j] == 1:
                s += 6                                            # na vírgula
            elif g:
                s -= 200 if g == 2 else 80                        # nunca dentro do que anda junto
            elif maiuscula(ws[j][0]) and not maiuscula(ws[j - 1][0]):
                s += 3                                            # maiúscula no meio: frase nova (ou nome)
            # página que atravessa a vírgula perde; a palavra sozinha entre duas vírgulas («hoje, 9,99,», «segundinhos, irmão,»)
            # fica com o que veio antes dela e não conta
            s -= 8 * sum(1 for k in range(i + 1, j) if L[k] == 1 and not (k == j - 1 and L[j] == 1))
            if fim - j == 1 and not _forte(ws[j]):
                s -= 10                                           # palavra órfã na página seguinte
            if j - i == 1 and not _forte(ws[i]):
                s -= 10                                           # página de uma palavra só
            if _todas_vazias(ws, i, j):
                s -= 100                                          # página só de palavra vazia: pior que cortar no artigo
            if _todas_vazias(ws, j, fim):
                s -= 100
            if s >= melhor:
                melhor, onde = s, j
        pags.append([i, onde])
        i = onde
    pags.append([i, fim])
    return pags


def _uma_chave(ws, a, b) -> list[list[int]]:
    """No máximo uma palavra-chave por página: quebra antes da segunda e do que anda com ela."""
    out, ini, tem = [], a, False
    for k in range(a, b):
        if not ws[k][3]:
            continue
        if tem:
            c = k
            while c - 1 > ini and not ws[c - 1][3] and gruda(ws, c, a, b):
                c -= 1
            out.append([ini, c])
            ini = c
        tem = True
    out.append([ini, b])
    return out


def _no_ar(ws, pags, n, por_palavra=True) -> float:
    """Quanto do tempo de leitura a página n fica no ar (1 = o mínimo; abaixo disso é curta): do nascimento até a palavra seguinte
    nascer (ou, sem vizinha colada, até a sobra depois da última palavra), sobre 0,6 s ou 0,2 s por palavra."""
    a, b = pags[n]
    fim = ws[b - 1][2] + LEITURA_SOBRA
    if b < len(ws):
        fim = min(fim, ws[b][1])
    return (fim - ws[a][1]) / max(LEITURA_MIN, LEITURA_PALAVRA * (b - a) if por_palavra else 0.0)


def _curta_no_ar(ws, pags, n, por_palavra=True) -> bool:
    return _no_ar(ws, pags, n, por_palavra) < 1 - 1e-9


def _juntar_curtas(ws, pags, por, por_chave) -> list[list[int]]:
    """Passo 1 da LEITURA MÍNIMA: quais páginas vizinhas de um bloco de fala corrida viram uma só. Não é página a página (a
    primeira tentativa juntava «Viu?» para trás e deixava «Então, gente.» piscando sem par): é a divisão do bloco inteiro de
    menor custo. Custa, por página que sai: piscar (menos de 0,6 s no ar: 100 a 200), ficar abaixo de 0,2 s por palavra (até 10) e
    começar em «né»/«viu» (5); e cada junção custa 1 quando puxa para a frente a frase curta ou leva o «né» para trás, 1,5 quando
    pendura a frase curta na de antes («Vinho.» vai com «Serrano», não com a pergunta de trás). Empate: menos junções. Nunca passa
    de `por` palavras nem põe duas chaves na mesma página. (a mesma conta do kit, operação por operação)"""
    n = len(pags)
    if n < 2:
        return [list(p) for p in pags]
    P = por if callable(por) else (lambda _i: por)

    def fala(k):                                              # quanto dura a fala da página k
        return ws[pags[k][1] - 1][2] - ws[pags[k][0]][1]

    def custo(i, j):                                          # as páginas i..j juntas; None = não pode
        a, b = pags[i][0], pags[j][1]
        if j > i and (b - a > P(a) or (por_chave and sum(1 for k in range(a, b) if ws[k][3]) > 1)):
            return None
        fim = ws[b - 1][2] + LEITURA_SOBRA
        if b < len(ws):
            fim = min(fim, ws[b][1])
        dur, c = fim - ws[a][1], 0.0
        if dur < LEITURA_MIN - 1e-9:
            c += 200.0 - 100.0 * dur / LEITURA_MIN
        elif dur < LEITURA_PALAVRA * (b - a) - 1e-9:
            c += 10.0 - 10.0 * dur / (LEITURA_PALAVRA * (b - a))
        if i > 0 and nu(ws[a][0]) in LIGA_TRAS:
            c += 5.0
        for k in range(i + 1, j + 1):
            c += 1.0 if (fala(k - 1) < fala(k) or nu(ws[pags[k][0]][0]) in LIGA_TRAS) else 1.5
        return c

    melhor, de = [0.0] * (n + 1), [0] * (n + 1)               # melhor[j] = menor custo das páginas 0..j-1; de[j] = onde a última começa
    for j in range(1, n + 1):
        melhor[j], de[j] = melhor[j - 1] + custo(j - 1, j - 1), j - 1
        for i in range(j - 2, -1, -1):
            c = custo(i, j - 1)
            if c is None:
                break                                         # mais páginas só aumentam: daqui para trás não cabe
            if melhor[i] + c < melhor[j] - 1e-9:
                melhor[j], de[j] = melhor[i] + c, i
    out, j = [], n
    while j > 0:
        out.append([pags[de[j]][0], pags[j - 1][1]])
        j = de[j]
    return out[::-1]


def juntar_frases_curtas(grupos: list[list], mole: list[bool], por: int, uma_chave: bool = True) -> list[list]:
    """LEITURA MÍNIMA para as legendas que mostram a frase inteira (cinema e padrão; `grupos`: as frases, cada uma lista de
    palavras do EDL). A frase que ficaria no ar menos que o tempo de leitura junta na vizinha quando o limite entre as duas é só
    o fim de frase da pontuação com a fala corrida (`mole[k]`: o limite antes do grupo k é desses) e as duas cabem em `por`
    palavras. Pausa, outra voz, cartão e segunda palavra-chave continuam separando."""
    out, k = [], 0
    while k < len(grupos):
        j = k + 1
        while j < len(grupos) and mole[j]:
            j += 1
        bloco = grupos[k:j]                                    # frases coladas, separadas só pela marca de fim de frase
        if len(bloco) > 1:
            pal = [w for g in bloco for w in g]
            ws = [_v(w) for w in pal]
            if j < len(grupos):
                ws.append(_v(grupos[j][0]))                    # a palavra seguinte diz até quando a última frase fica no ar
            pags, a = [], 0
            for g in bloco:
                pags.append([a, a + len(g)])
                a += len(g)
            out += [pal[a:b] for a, b in _juntar_curtas(ws, pags, por, uma_chave)]
        else:
            out += bloco
        k = j
    return out


def _leitura_minima(ws, L, pags, por, por_chave) -> list[list[int]]:
    """LEITURA MÍNIMA sobre as páginas de UM bloco de fala corrida (sem limite duro dentro): a página curta no ar junta na vizinha
    (`_juntar_curtas`); a que pisca (menos de 0,6 s) e não cabe em nenhuma recebe da vizinha as palavras que faltam (o mínimo que resolve). (a mesma conta
    do kit)"""
    out = _juntar_curtas(ws, pags, por, por_chave)
    P = por if callable(por) else (lambda _i: por)
    geral = getattr(por, "geral", None)                       # as palavras por página do filme; só existe com o aperto por plano

    def chaves(a, b):
        return sum(1 for k in range(a, b) if ws[k][3])

    def cabe(a, b):
        return b - a <= P(a) and not (por_chave and chaves(a, b) > 1)

    for n in range(len(out)):                                 # 2) a vizinha cede
        if not _curta_no_ar(ws, out, n, False):
            continue
        feito = False
        # 23/12 (açougue v18, de 3,5 a 5,9 s): o aperto do plano cortou «pra você fazer | sua ceia» e a segunda, com 0,59 s no
        # ar, foi buscar o «aqui» da frase seguinte: «sua ceia aqui | no Smart Super Kal». A página que o aperto encurtou (ela
        # ou a de antes abre num plano apertado) e fica meio segundo no ar não pisca: fecha na marca (vírgula ou fim de frase)
        # e não pega palavra do outro lado dela. Abaixo de meio segundo vale a regra de sempre. Só o motor: o kit não aperta.
        na_marca = (geral is not None and (P(out[n][0]) < geral or (n > 0 and P(out[n - 1][0]) < geral))
                    and _no_ar(ws, out, n, False) * LEITURA_MIN >= LEITURA_NA_MARCA - 1e-9)
        for lado in (-1, 1):                                  # primeiro a de antes, depois a de depois
            v = n + lado
            if feito or not 0 <= v < len(out):
                continue
            if na_marca and L[out[n][0] if lado < 0 else out[n][1]] >= 1:
                continue
            for j in range(1, max(P(out[n][0]), P(out[v][0]))):   # quantas palavras a vizinha cede: o mínimo que resolve
                c = out[v][1] - j if lado < 0 else out[v][0] + j          # o novo limite entre as duas
                if not out[v][0] < c < out[v][1]:
                    break
                teste = [list(p) for p in out]
                if lado < 0:
                    teste[v][1], teste[n][0] = c, c
                else:
                    teste[v][0], teste[n][1] = c, c
                limpo = L[c] >= 1 or gruda(ws, c, out[v][0], out[v][1]) == 0
                # 22/12 (conserto da junção): quem cede não fica com uma palavra só («Tá na ação do dia | também» 0,30 s no ar)
                orfa = teste[v][1] - teste[v][0] == 1 and not _forte(ws[teste[v][0]])
                if (limpo and not orfa and cabe(*teste[n]) and not _todas_vazias(ws, *teste[v]) and not _curta_no_ar(ws, teste, n, False)
                        and not _curta_no_ar(ws, teste, v, False)):
                    out, feito = teste, True
                    break
    return out


def faixas(pal: list, por_pagina: int = 5, por_chave: bool = True, marcas=(), por_de=None) -> list[list[int]]:
    """As páginas como faixas [de, ate) de índices de `pal` (palavras em ordem de tempo). `por_de(t)` (só o motor): as palavras
    por página da página que começa no tempo t, quando são menos que `por_pagina` (o aperto por plano do passo do rosto,
    `legendas.aperto_trechos`); None ou 0 = `por_pagina`. A leitura mínima vale por cima, com a página de cada trecho."""
    ws = [_v(w) for w in pal]
    por = max(1, int(por_pagina))
    if por_de is not None:
        geral = por

        def por(i, _geral=geral):                              # noqa: E306 - as palavras por página da página que abre na palavra i
            try:
                n = int(por_de(ws[i][1]) or 0)
            except (TypeError, ValueError):
                n = 0
            return max(1, min(_geral, n)) if n > 0 else _geral
        por.geral = geral                                      # 23/12: a leitura mínima sabe qual página o aperto encurtou
    L = limites(ws, marcas)
    out, bloco = [], 0
    for fb in range(1, len(ws) + 1):
        if fb < len(ws) and L[fb] != 3:
            continue
        pags, ini = [], bloco                                  # o bloco [bloco, fb) é fala corrida: frases pela marca de força 2
        for k in range(bloco + 1, fb + 1):
            if k < fb and L[k] != 2:
                continue
            pags += _cortar(ws, L, ini, k, por)
            ini = k
        for a, b in _leitura_minima(ws, L, pags, por, por_chave):
            out += _uma_chave(ws, a, b) if por_chave else [[a, b]]
        bloco = fb
    return out


def paginar(pal: list, por_pagina: int = 5, por_chave: bool = True, marcas=(), por_de=None) -> list[list]:
    return [pal[a:b] for a, b in faixas(pal, por_pagina, por_chave, marcas, por_de)]


def solta(t) -> bool:
    """Artigo, preposição ou conjunção: palavra que não fica sozinha numa linha."""
    return nu(t) in SOLTAS


def linhas(textos: list, mede, larg: float, forte: bool = False) -> list[list[int]]:
    """LINHA (23/12): onde a linha quebra dentro da página, nos filmes do olhar de hoje (`semSolta`). A quebra gulosa punha o artigo ou
    a preposição sozinho («DE | UM TEMPEROZINHO»). Vale a divisão de menor custo: caber na largura; nenhuma linha com UMA palavra de
    ligação só; o menor número de linhas; não acabar a linha no meio do que anda junto; linhas parecidas. `mede(a, b)`: a largura da
    linha com as palavras [a, b). -> [[a, b), ...]. `textos`: como vieram, antes da caixa alta do estilo (a maiúscula diz o que é nome).
    `forte` (23/12 à noite, `semSolta: 2`): acabar a linha na preposição pesa dez vezes mais («AQUELA CEIA DE | NATAL»), ainda abaixo de uma
    linha a mais. (a mesma conta de kit/sentido.js)"""
    ws = [(str(t), 0.0, 0.0, False) for t in textos]
    n = len(ws)
    if not n:
        return []
    inf = float("inf")

    def custo(a: int, b: int) -> float:
        w = mede(a, b)
        c = 1000.0 + ((1e6 if b - a > 1 else 0.0) if w > larg else 20.0 * ((larg - w) / larg) ** 2)
        if b - a == 1 and n > 1 and solta(ws[a][0]):
            c += 5000.0
        if b < n:
            c += ((0.0, 300.0, 600.0) if forte else (0.0, 30.0, 200.0))[gruda(ws, b, 0, n)]
        return c

    melhor, de = [[0.0] + [inf] * n], [[0] * (n + 1)]           # melhor[l][j]: as palavras 0..j-1 em l linhas
    for k in range(1, n + 1):
        melhor.append([inf] * (n + 1))
        de.append([0] * (n + 1))
        for j in range(k, n + 1):
            for i in range(k - 1, j):
                if melhor[k - 1][i] == inf:
                    continue
                c = melhor[k - 1][i] + custo(i, j)
                if c < melhor[k][j] - 1e-9:
                    melhor[k][j], de[k][j] = c, i
    k = 1
    for x in range(2, n + 1):
        if melhor[x][n] < melhor[k][n] - 1e-9:
            k = x
    out, j = [], n
    while k > 0:
        out.append([de[k][j], j])
        j, k = de[k][j], k - 1
    return out[::-1]


def colas(pag: list, cola: float = PAUSA) -> list[bool]:
    """COLA (desenho da cinética): para cada palavra da página, se ela nasce junto da seguinte, como uma unidade só («a gente»). Não
    cola: chave, pontuação na curta, número, unidade («ml 49» nunca), palavra que anda com a de antes («lá né») e a curta que vem
    antes de outra que já cola («é» + «de arrasar», nunca «é de» + «arrasar»)."""
    ws = [_v(w) for w in pag]
    g = [False] * len(ws)
    for k in range(len(ws) - 2, -1, -1):
        w, nx = ws[k], ws[k + 1]
        s = nu(w[0])
        curta = bool(s) and not re.search(r"\s", w[0].strip()) and not tem_digito(w[0]) and (len(s) <= 2 or s in VAZIAS)
        g[k] = bool(curta and not w[3] and not nx[3] and s not in LIGA_TRAS and s not in UNIDADES
                    and not re.search(r"[.,;:!?]$", _cru(w[0])) and nx[1] - w[1] <= cola and not g[k + 1])
    return g


# ---------------------------------------------------------------- 23/12: a página da LETRA DO FILME (tipografia.vestir)
# O filme do açougue feito à mão mostra de 2 a 5 palavras que dizem alguma coisa, e o do editor mostrava «as maiores | ofertas da
# cidade», «um queijo muito | bom pra pizza», «pra você o molho | aqui é simples» e palavra sozinha. A causa é o corte guloso de
# `_cortar`: enche a página e só depois olha o que ficou. Aqui a fala corrida inteira é dividida de uma vez, na divisão de menor custo.
# O kit desenha a página como ela chega (`inteira`): não há segunda conta para espelhar. Filme sem a letra segue em `faixas`.
ANTEPOSTAS = frozenset(("melhor", "melhores", "maior", "maiores", "bom", "boa", "bons", "boas", "grande", "grandes", "novo", "nova", "novos",
                        "novas", "próximo", "próxima", "feliz", "belo", "bela", "velho", "velha", "primeiro", "primeira", "último", "última",
                        "algum", "alguma", "alguns", "algumas", "muito", "muita", "muitos", "muitas", "pouco", "pouca", "mais", "menos", "tão",
                        "bem", "super", "todo", "toda", "todos", "todas", "qualquer", "outro", "outra", "outros", "outras"))
SUJEITO = frozenset(("eu", "você", "vocês", "nós", "ele", "ela", "eles", "elas", "gente", "quem"))
AUXILIAR = frozenset(("vai", "vou", "vão", "vamos", "está", "estão", "estou", "tô", "tá", "é", "são", "foi", "quer", "quero", "pode", "podem", "fica",
                      "ficam", "tem", "temos", "tenho"))
ABRE_FRASE = VAZIAS | LIGA_FRENTE | SUJEITO | AUXILIAR | frozenset(("então", "já", "agora", "aqui", "aí", "hoje", "ó", "olha", "também", "vem"))
PAGINA_MIN, PAGINA_BOA = 2, 5


def _entre(ws: list, L: list, k: int, ini: int, fim: int, juntas) -> float:
    """O custo de virar a página antes da palavra k (negativo: é ali que a fala vira)."""
    if k in juntas:
        return 1e5                                            # nome de produto ou da casa: nunca em duas páginas
    a, b = ws[k - 1], ws[k]
    sa, sb = nu(a[0]), nu(b[0])
    abre = L[k] == 2 or (maiuscula(b[0]) and sb in ABRE_FRASE)       # sem pontuação na transcrição, a maiúscula do «Nós», do «O», do «Então»
    if abre:
        return -40.0
    if L[k] == 1:
        return -15.0
    g = gruda(ws, k, ini, fim)
    if g:
        return 1e4 if g == 2 else 60.0
    if sa in ANTEPOSTAS:
        return 45.0
    if sa in SUJEITO:
        return 25.0
    if sa in AUXILIAR:
        return 20.0
    solto = -8.0 if b[1] - a[2] >= 0.2 else 0.0
    return solto + (0.0 if sb in LIGA_FRENTE or sb in SUJEITO else 12.0)


def paginas_de_fala(pal: list, marcas=(), *, por: int = PAGINA_BOA, por_de=None, juntas=(), quebras=(), linhas_de=None, teto=0) -> list[list]:
    """As páginas da legenda, cada uma com sentido. `juntas`: os índices k em que as palavras k-1 e k são o mesmo nome. `quebras`: os índices
    em que a página vira sempre (um cartão entrou, a voz trocou). `linhas_de(a, b)`: em quantas linhas a página [a, b) é escrita.
    `por_de(t)`: menos palavras na página que começa em t (o aperto por plano do passo do rosto). Um nome mais comprido que a página fica
    inteiro nela. `teto`: o máximo que o dono pediu; nada passa dele, só um nome inteiro sozinho na página."""
    ws = [_v(w) for w in pal]
    L = limites(ws, marcas)
    juntas = set(juntas)
    out, bloco = [], 0

    def limite(i: int) -> int:
        try:
            n = int((por_de(ws[i][1]) if por_de else 0) or 0)
        except (TypeError, ValueError):
            n = 0
        return max(1, min(por, n)) if n > 0 else por

    def pagina(a: int, b: int, ini: int, fim: int) -> float:
        n, c = b - a, 10.0
        sobra = n - limite(a)
        if sobra > 0:                                         # uma a mais fecha a frase («o molho aqui é bem simples»), se cabe em duas linhas; o nome, sempre
            if teto:
                if n > teto and not all(k in juntas for k in range(a + 1, b)):
                    return float("inf")
            elif not any(k in juntas for k in range(b - sobra, b)) and (sobra > 1 or limite(a) < por):
                return float("inf")
            c += 15.0 * sobra
        if _todas_vazias(ws, a, b):
            c += 150.0
        elif n < PAGINA_MIN:
            c += 30.0 if _forte(ws[a]) else 55.0
        nasce_outra = ws[b][1] if b < len(ws) else float("inf")
        no_ar = min(ws[b - 1][2] + LEITURA_SOBRA, nasce_outra) - ws[a][1]
        if no_ar < LEITURA_MIN - 1e-9:
            c += 300.0 * (1.0 - no_ar / LEITURA_MIN)          # 0,55 s com a frase inteira vale mais que 0,8 s com o começo da seguinte
        elif no_ar < LEITURA_PALAVRA * n:
            c += 10.0 - 10.0 * no_ar / (LEITURA_PALAVRA * n)
        if linhas_de is not None:
            c += {1: 0.0, 2: 0.0, 3: 35.0}.get(linhas_de(a, b), 120.0)
        for k in range(a + 1, b):                             # o que a página atravessa: fim de frase, vírgula, respiração
            if L[k] == 2 or (maiuscula(ws[k][0]) and nu(ws[k][0]) in ABRE_FRASE and k not in juntas):
                c += 35.0
            elif L[k] == 1:
                c += 6.0
            elif ws[k][1] - ws[k - 1][2] >= 0.25:
                c += 8.0
        return c

    for fb in range(1, len(ws) + 1):
        if fb < len(ws) and L[fb] != 3 and fb not in quebras:
            continue
        n = fb - bloco
        melhor, de = [0.0] + [float("inf")] * n, [0] * (n + 1)
        for j in range(1, n + 1):
            for i in range(max(0, j - por - 3), j):
                c = melhor[i] + pagina(bloco + i, bloco + j, bloco, fb) + (_entre(ws, L, bloco + i, bloco, fb, juntas) if i else 0.0)
                if c < melhor[j] - 1e-9:
                    melhor[j], de[j] = c, i
        cortes, j = [], n
        while j > 0:
            cortes.append([bloco + de[j], bloco + j])
            j = de[j]
        out += cortes[::-1]
        bloco = fb
    return [pal[a:b] for a, b in out]

# ---------------------------------------------------------------- contagem solta (gancho para o contador)
_CONTA = frozenset(x for x in EXTENSO if x not in ("meio", "meia", "cem", "cento", "duzentos", "trezentos", "quinhentos", "mil"))
_VALOR = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
          "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
          "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
          "setenta": 70, "oitenta": 80, "noventa": 90}
CONTAGEM_SOLTA_S = 0.6
_ANTES_DE_QUANTIDADE = frozenset(("por", "r", "leve", "pague", "são", "sao", "tem", "temos", "tenho", "de", "a", "os", "as", "uns", "umas",
                                  "com", "em"))
_PERGUNTA_DE_NUMERO = frozenset(("quanto", "quantos", "quanta", "quantas"))


class Leitura:
    """As palavras e os limites de um filme, calculados UMA vez (22/12, segunda volta: `contagem_solta` refazia a lista inteira a
    cada palavra consultada e a escolha da palavra grande de um filme de 2.400 palavras passou de 0,01 s para 7,6 s)."""

    def __init__(self, pal: list, marcas=()):
        self.ws = [_v(w) for w in pal]
        self.M = forcas_das_marcas(self.ws, marcas)            # a força da marca em cada limite (sem a pausa)
        self.L = limites(self.ws, marcas, self.M)
        self.com_marcas = bool(marcas)


def _de_contar(t) -> bool:
    return nu(t) in _CONTA or bool(re.fullmatch(r"[0-9]{1,2}", _cru(t).strip(".,!?;:")))


def valor_de_contar(t) -> int | None:
    """O número que a palavra conta («quatro» -> 4, «7» -> 7); None se não é número de contar."""
    if not _de_contar(t):
        return None
    s = nu(t)
    return _VALOR.get(s) if s in _VALOR else int(s) if s.isdigit() else None


def contagem_solta(pal: list, i: int, marcas=(), vozes=(), lido: Leitura | None = None) -> bool:
    """«Isto é contagem solta»: a palavra `pal[i]` é um número de contar («quatro», «seis», «7») dito sozinho, quase sempre por
    quem filma, e não preço, quantidade, oferta nem resposta («dois por um», «6 unidades», «2,99», «tem quatro», «três ofertas»,
    «Quanto custa? Cinco.», «Vinte. Vinte reais só.»). A legenda nunca destaca. Quem faz CONTADOR não deve usar esta pergunta
    sozinha para tirar a palavra: use `sequencia_de_contagem`, que ainda exige a ordem da contagem. Vale quando o número:
      - não tem vizinho de preço ou de quantidade na mesma frase, até 0,6 s (unidade, outro número, «por», «R$», «tem», nem um
        nome logo depois: «três ofertas»);
      - não responde a uma pergunta de número («quanto», «quantos») nem é repetido em seguida como preço; e
      - está na voz de trás da câmera (`vozes`: [[t0, t1]] de `legendas.vozes`), ou é uma frase de uma palavra só pelas marcas, ou,
        sem marca nenhuma, é frase nova (maiúscula ou silêncio antes) e depois dele vem silêncio, outra maiúscula ou o fim.
    `lido`: `Leitura(pal, marcas)` já calculada (quem pergunta por todas as palavras do filme passa, para não refazer a conta)."""
    if not 0 <= i < len(pal):
        return False
    lido = lido or Leitura(pal, marcas)
    ws, L = lido.ws, lido.L
    t, t0, t1, _ = ws[i]
    if not _de_contar(t):
        return False
    por_extenso = nu(t) in _CONTA
    def de_tras(k):                                             # a palavra k é da voz de trás da câmera?
        return any(float(a) - 0.02 <= ws[k][1] < float(b) for a, b in vozes or ())

    # vizinho só conta se é da MESMA pessoa: quem filma diz «sete» e quem aparece emenda «temos banana» (não é «sete bananas»)
    eu = de_tras(i)
    ant = ws[i - 1] if i and L[i] < 2 and t0 - ws[i - 1][2] <= CONTAGEM_SOLTA_S and de_tras(i - 1) == eu else None
    dep = ws[i + 1] if i + 1 < len(ws) and L[i + 1] < 2 and ws[i + 1][1] - t1 <= CONTAGEM_SOLTA_S and de_tras(i + 1) == eu else None
    if dep is not None and (unidade(dep[0]) or tem_digito(dep[0]) or nu(dep[0]) in ENTRE_NUMEROS):
        return False
    if dep is not None and not vazia(dep[0]) and not maiuscula(dep[0]):
        return False                                              # «três ofertas», «quatro opções»: quantidade, não contagem
    if ant is not None and (tem_digito(ant[0]) or nu(ant[0]) in _ANTES_DE_QUANTIDADE):
        return False
    k = i - 1                                                     # a frase de antes pergunta um número: é a resposta
    while k >= 0 and i - k <= 8 and t0 - ws[k][2] <= 3.0 and not (k < i - 1 and L[k + 1] >= 2):
        if nu(ws[k][0]) in _PERGUNTA_DE_NUMERO:
            return False
        k -= 1
    for k in range(i + 1, min(len(ws) - 1, i + 3)):               # o mesmo número volta em seguida como preço ou medida
        if nu(ws[k][0]) == nu(t) and ws[k][1] - t1 <= 2.0 and (unidade(ws[k + 1][0]) or tem_digito(ws[k + 1][0])):
            return False
    if eu:
        return True
    if lido.com_marcas:
        return (i == 0 or L[i] >= 2) and (i + 1 == len(ws) or L[i + 1] >= 2)
    antes = i == 0 or L[i] == 3 or (maiuscula(t) if por_extenso else t0 - ws[i - 1][2] >= 0.2)
    depois = i + 1 == len(ws) or L[i + 1] == 3 or maiuscula(ws[i + 1][0]) or ws[i + 1][1] - t1 >= 0.2
    return bool(antes and depois)


def sequencia_de_contagem(pal: list, marcas=(), vozes=()) -> list[int]:
    """GANCHO PARA O CONTADOR: os índices das palavras que são contagem solta E formam a contagem do filme: números que sobem na
    ordem em que são ditos (a maior sequência crescente; «quatro ... seis ... sete»), pelo menos dois. Um número solto sozinho
    («Cinco.») não é contagem de nada: fica de fora, para ninguém tirar da tela um número que era resposta ou quantidade."""
    lido = Leitura(pal, marcas)
    soltas = [(i, valor_de_contar(pal[i][2] if not isinstance(pal[i], dict) else pal[i]["t"])) for i in range(len(pal))
              if contagem_solta(pal, i, marcas, vozes, lido)]
    soltas = [(i, v) for i, v in soltas if v is not None]
    melhor: list[list[int]] = []                                  # melhor[k] = a maior sequência crescente que acaba em soltas[k]
    for k, (i, v) in enumerate(soltas):
        antes = max((melhor[j] for j in range(k) if soltas[j][1] < v), key=len, default=[])
        melhor.append(antes + [i])
    seq = max(melhor, key=len, default=[])
    return seq if len(seq) >= 2 else []
