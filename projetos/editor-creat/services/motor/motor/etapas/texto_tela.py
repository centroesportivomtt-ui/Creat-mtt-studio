"""O TEXTO GRANDE E A FALA (23/12, noite). O que o filme novo do açougue mostrou, e que vale para qualquer filme:
- o texto grande tomava o lugar da legenda por um tempo fixo: «que é o coxão duro» era dito com «CHÃ DE FORA» no ar e não aparecia, e a
  palavra final do texto, dita depois de ele sair, era escrita duas vezes («PERU ESPECIAL», «ESPECIAL MUITO PROCURADO»);
- o texto dizia outra coisa («DIRETO PRO FORNO») por cima de «bota pra assar», e a fala não era escrita em lugar nenhum;
- o fecho mandava para «MERCADO AZUL» num filme em que a voz só diz «Novo Mercado Azul».
Funções puras sobre palavras e EDL. Quem liga é o resolvedor, só no filme do olhar de hoje; a legenda (montagem/overlay.sob_os_textos) desenha
o que o texto não escreve."""
from __future__ import annotations

import copy
import re

from motor.etapas import por_extenso as PE
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import sentido as S

ANTECIPA = 0.1              # o texto entra isto antes da palavra dele (camadas.ANTECIPA)
MINIMO = 0.7                # menos que isto no ar ninguém lê duas linhas
SEGURA = 0.6                # a palavra seguinte do texto dita até isto depois da anterior ainda é dele: ele espera por ela
MAXIMO = 2.6                # teto do texto que espera a última palavra
DEPOIS = 0.12               # quanto ele fica depois de a última palavra dele acabar
TRECHO_PALAVRAS = (2, 4)    # o tamanho do trecho dito que vira texto grande
PIADA_MIN = 1.6             # a resposta gigante fica pelo menos isto: pousar, ler e rir


# ---------------------------------------------------------------- o que o texto diz
def _fichas(t) -> list[str]:
    return [p for x in str(t or "").split() for p in OV._partes(x)]


# a condição da oferta, a data e o endereço: é informação que ninguém precisa dizer, e trocar por um pedaço de fala a apagaria
_CONDICAO = frozenset("""entrega entregamos delivery frete taxa juros pix cartao credito debito boleto parcela parcelas parcelado vale ticket troca aberto
aberta abre fecha funcionamento horario horarios manha tarde noite dia dias rua avenida av travessa praca rodovia estrada bairro centro shopping galeria
quadra telefone whatsapp whats zap link site inscricao inscricoes inscreva vaga vagas ingresso ingressos entrada retirada retire reserva reservas agenda agende
encomenda encomendas segunda terca quarta quinta sexta sabado domingo feira feriado janeiro fevereiro marco abril maio junho julho agosto setembro outubro
novembro dezembro metade dobro compre leve pague ganhe por""".split())
_NUMEROS = frozenset(p for x in (*PE._UNID, *PE._DEZ, *PE._CEM, "cem", "quatorze", "mil", "milhão", "milhões") for p in OV._partes(x)) - {"um"}
COBRE_PALAVRAS = 2          # a fala dita com o texto no ar que faz falta a quem vê sem som: duas palavras com conteúdo (`overlay.fala_sem_letra`)


def _numero_igual(p: str) -> str:
    """«duas», «uma» e «duzentas» são o mesmo número que «dois», «um» e «duzentos»."""
    return {"duas": "dois", "uma": "um", "quatorze": "catorze"}.get(p, re.sub("entas$", "entos", p))


def _como_se_fala(palavras: list[str]) -> list[list[str]]:
    """Cada palavra do jeito que se diz: «50» é «cinquenta», «20%» é «vinte por cento», «9H» é «nove horas»."""
    ditas, _ = PE.soletrar_frase([str(p).lower() for p in palavras])
    return [d.split() for d in ditas]


def _fichas_ditas(palavras: list[str]) -> list[list[str]]:
    """As fichas de cada palavra como ela se diz, com o número numa forma só."""
    return [[_numero_igual(p) for x in d for p in OV._partes(x)] for d in _como_se_fala(palavras)]


def ditas_com_numero(edl: dict, pal: list) -> set[float]:
    """Os começos das palavras que o texto grande com número escreve em algarismo («3 CORTES POR 50» / «três cortes por cinquenta reais»):
    ele cala a legenda como cartão, e isso não é fala sem letra."""
    out: set[float] = set()
    for m in edl.get("motion") or []:
        if not isinstance(m, dict) or m.get("modelo") not in OV.TEXTO_GRANDE or OV.texto_e_fala(m):
            continue
        dele = {p for ps in _fichas_ditas(str((m.get("props") or {}).get("texto") or "").split()) for p in ps} | {"real", "reais", "centavos"}
        sob = [w for w in pal if float(m["de"]) - OV.FORA_DO_TEXTO <= float(w[0]) < float(m["ate"])]
        out |= {round(float(w[0]), 3) for w, ps in zip(sob, _fichas_ditas([w[2] for w in sob])) if ps and all(any(OV._mesma_coisa(p, d) for d in dele) for p in ps)}
    return out


def no_pedido(texto: str, pedido: str) -> bool:
    """O dono escreveu este texto, com estas palavras em seguida, no pedido ou nos ajustes."""
    fs = " ".join(_fichas(texto))
    return bool(fs) and f" {fs} " in f" {' '.join(_fichas(pedido))} "


def traz_informacao(texto: str, nomes=()) -> bool:
    """O texto informa alguma coisa (número, oferta, condição, data, lugar, produto, qualidade, nome da casa)? Só a frase de efeito, que não
    informa nada, pode dar lugar ao que a fala diz («DIRETO PRO FORNO» / «bota pra assar»)."""
    from motor.etapas import texto_dito as TD
    fs = TD.fichas(texto)
    casa = {f for n in nomes or () for f in TD.fichas(n) if f not in TD.SEM_PESO}
    return S.tem_digito(texto) or bool(re.search(r"[%$€£@#]", str(texto))) or any(
        f in _CONDICAO or f in _NUMEROS or f in casa or f in TD._SO or f in TD._ULTIMO or f in TD._NEGA
        or any(TD.raiz(f) in g for g in (TD.AFIRMA, TD.COMPARA, TD.ALCANCE, TD.VAREJO, TD.QUALIDADE)) for f in fs)


def _le_sozinho(dito: list[str]) -> bool:
    """O trecho da fala se entende sozinho, grande na tela? «bota pra assar» sim; «quando eu», «essa aqui» e «a carne fica» não."""
    from motor.etapas import texto_dito as TD
    return (TRECHO_PALAVRAS[0] <= len(dito) <= TRECHO_PALAVRAS[1] and not S.vazia(dito[-1]) and S.nu(dito[-1]) not in S.AUXILIAR
            and not any(S.tem_digito(x) for x in dito) and any(f not in TD.SEM_PESO for x in dito for f in TD.fichas(x))
            and TD.fichas(dito[-1])[-1] not in TD.SEM_PESO and TD.bem_formado(" ".join(dito).upper()))


def fala_do_texto(texto: str, na_palavra: str | None, palavras: list, de: float, fraca=None, *, ate: float | None = None, troca: bool = True,
                  pedido: str = "", nomes=()) -> str | None:
    """O que o texto grande vira quando a fala não diz as palavras dele ali e ele a esconderia. None: fica como está (é dito, com o número por
    extenso ou não; não há fala embaixo dele; ou o dono o escreveu no `pedido`). "": desce para a etiqueta com o texto INTEIRO e a legenda segue.
    Outro texto: o trecho dito em que a direção o prendeu («BOTA PRA ASSAR»), só com `troca` (o filme que vende) e só para a frase de efeito: a
    que informa alguma coisa (`traz_informacao`) nunca perde as palavras. `palavras`: [t0, t1, texto]."""
    perto = [w for w in palavras if de - 0.6 <= float(w[0]) < de + 2.6]
    ali = {p for ps in _fichas_ditas([w[2] for w in perto]) for p in ps}
    crus = str(texto).split()
    forte, todas, numeros = [], [], []
    for t, dito in zip(crus, _como_se_fala(crus)):
        com_digito = S.tem_digito(t)
        for x in dito:
            ps = [_numero_igual(p) for p in OV._partes(x)]
            numeros += [p for p in ps if p in _NUMEROS or (com_digito and p == "um")]
            todas += ps if not S.vazia(x) else []
            forte += ps if not S.vazia(x) and not (fraca and fraca(x)) else []
    forte = forte or todas                                    # «SÓ HOJE»: nenhuma vende sozinha, e o texto inteiro diz
    if not forte and not numeros:
        return None
    bate = lambda p: any(OV._mesma_coisa(d, p) or OV._mesma_coisa(p, d) for d in ali)      # noqa: E731
    if 2 * sum(1 for p in forte if bate(p)) >= len(forte) and all(p in ali for p in numeros):
        return None
    dele = {p for ps in _fichas_ditas(crus) for p in ps}
    sob = [w for w in palavras if de - 0.05 <= float(w[0]) < (de + MAXIMO / 2 if ate is None else ate) and not S.vazia(w[2])]
    if sum(1 for w in sob if not all(any(OV._mesma_coisa(p, d) for d in dele) for p in _fichas(w[2]))) < COBRE_PALAVRAS:
        return None                                           # nada que faça falta é dito embaixo dele
    if no_pedido(texto, pedido):
        return None                                           # o dono mandou escrever: fica grande, e `overlay.fala_sem_letra` avisa o que ele cobre
    if not troca or traz_informacao(texto, nomes):
        return ""
    alvo = _fichas(na_palavra)
    ws = sorted((w for w in palavras if de - 0.3 <= float(w[0]) < de + 3.0), key=lambda w: float(w[0]))
    for i in range(len(ws)):
        j, fs = i, []
        while j < len(ws) and len(fs) < len(alvo):
            fs += _fichas(ws[j][2])
            j += 1
        if fs == alvo and alvo:
            dito = [re.sub(r"[.,;:!?…]+$", "", str(w[2]).strip()) for w in ws[i:j]]
            return " ".join(dito).upper() if _le_sozinho(dito) and all(
                float(b[0]) - float(a[1]) < 0.3 and not S.fim_forte(a[2]) for a, b in zip(ws[i:j], ws[i + 1:j])) else ""
    return ""


# ---------------------------------------------------------------- o nome da casa
def nome_completo_dito(palavras: list, nome: str | None) -> tuple[str | None, int]:
    """(o nome como a fala diz, quantas vezes): a palavra com maiúscula colada antes do nome da marca em TODAS as vezes em que ele é dito faz
    parte dele («Mercado Azul» no cadastro, «Novo Mercado Azul» na fala). (None, vezes) quando a fala diz o nome curto alguma vez."""
    alvo = _fichas(nome)
    if not alvo:
        return None, 0
    ws = sorted(palavras, key=lambda w: float(w[0]))
    antes, vezes = [], 0
    for i in range(len(ws)):
        j, fs = i, []
        while j < len(ws) and len(fs) < len(alvo):
            fs += _fichas(ws[j][2])
            j += 1
        if fs != alvo:
            continue
        vezes += 1
        a = ws[i - 1] if i else None
        colada = a is not None and float(ws[i][0]) - float(a[1]) < 0.3 and not re.search(r"[.,;:!?…]$", str(a[2]).strip())
        antes.append(str(a[2]).strip() if colada and S.maiuscula(str(a[2])) and not S.vazia(a[2]) and S.nu(a[2]) not in S.ABRE_FRASE else None)
    iguais = {S.nu(x) for x in antes if x}
    if not antes or None in antes or len(iguais) != 1:
        return None, vezes
    return f"{antes[0]} {str(nome).strip()}", vezes


_NO_LUGAR = {"no": "na", "do": "da", "ao": "à", "pro": "pra", "pelo": "pela"}                   # o nome como lugar: «no», «do», «ao»... e o par feminino
_PAR = {**_NO_LUGAR, **{f: m for m, f in _NO_LUGAR.items()}}


def genero_do_nome(palavras: list, completo: str | None) -> str | None:
    """"m" ou "f", pelo artigo que a fala usa antes do nome completo («na Barbearia...»); None quando ela não usa ou varia. O «pra» não conta:
    na fala ele serve aos dois."""
    alvo, out = _fichas(completo), set()
    ws = sorted(palavras, key=lambda w: float(w[0]))
    for i in range(1, len(ws)):
        if alvo and [p for w in ws[i: i + len(alvo)] for p in _fichas(w[2])][: len(alvo)] == alvo:
            a = S.nu(ws[i - 1][2])
            if a != "pra" and (a in _PAR or a in ("o", "a")):
                out.add("m" if a in _NO_LUGAR or a == "o" else "f")
    return out.pop() if len(out) == 1 else None


def com_nome_completo(texto: str, nome: str | None, completo: str | None, pedido: str = "", genero: str | None = None) -> tuple[str, bool]:
    """(o texto com o nome da casa como a fala o diz, dúvida?). Só troca onde o nome é LUGAR («PASSE NO MERCADO AZUL»), com o artigo do nome
    completo. Perfil (@), endereço de site e o texto que o dono escreveu no pedido nunca mudam. Dúvida, sem troca: nome de uma palavra só (pode
    ser a palavra comum: «ACABAMENTO NA NAVALHA») ou fala que não diz o artigo."""
    if not texto or not nome or not completo:
        return texto, False
    a_mais = completo[: len(completo) - len(str(nome).strip())].strip()
    if not a_mais or no_pedido(texto, pedido):
        return texto, False
    acha = re.compile(r"(?<![\w@#/.&-])(" + "|".join(_PAR) + r")(\s+[*~]?)(" + r"\s+".join(re.escape(p) for p in str(nome).split())
                      + r")(?![\w@/&-]|\.\w)", re.I)
    if not acha.search(texto):
        return texto, False
    if len(_fichas(nome)) < 2 or genero not in ("m", "f"):
        return texto, True

    def por(m: re.Match) -> str:
        art = m[1].lower()
        novo = art if (art in _NO_LUGAR) == (genero == "m") else _PAR[art]
        novo = novo.upper() if m[1].isupper() else novo.capitalize() if m[1][0].isupper() else novo
        return f"{novo}{m[2]}{a_mais.upper() if m[3].isupper() else a_mais} {m[3]}"
    return acha.sub(por, texto), False


# ---------------------------------------------------------------- o tempo do texto
def _apoio_entra(edl: dict, a: float, b: float) -> float | None:
    """A primeira imagem de apoio que entra entre a e b: o texto que esperava não passa para cima dela."""
    fontes = edl.get("fontes") or {}
    ts = [float(p["t0"]) for p in edl.get("planos") or [] if isinstance(p, dict) and a < float(p.get("t0", -1)) < b
          and (p.get("origem") == "apoio" or (fontes.get(p.get("fonte")) or {}).get("origem") == "apoio")]
    return min(ts, default=None)


def teto(edl: dict, m: dict) -> float:
    """Até quando o texto `m` pode ficar: outro texto que toma o mesmo lugar, a resposta da piada, o fecho."""
    de = float(m["de"])
    ts = [float(x["de"]) - 0.05 for x in edl.get("motion") or [] if isinstance(x, dict) and x is not m and float(x["de"]) > de
          and (x.get("modelo") in OV.COBRE_LEGENDA or x.get("modelo") in ("rotulo", "carimbo", "lista_mao"))]
    ts += [float(x["de"]) for x in edl.get("efeitos") or [] if isinstance(x, dict) and x.get("tipo") in ("texto_objeto", "texto_atras") and float(x["de"]) > de]
    return min([float(edl.get("duracao") or 1e9), *ts])


def _sem_o_que_nao_coube(texto: str, ditas: list[str]) -> str | None:
    """O texto sem as palavras do fim que só são ditas depois de ele sair; None quando o que sobra não é uma frase limpa."""
    from motor.etapas import texto_dito as TD
    ps = str(texto).split()
    while ps and any(OV._mesma_coisa(d, p) for d in ditas for p in _fichas(ps[-1])):
        ps.pop()
    novo = " ".join(ps).strip(" |·")
    return novo if novo and novo != str(texto).strip() and any(not S.vazia(p) for p in ps) and TD.bem_formado(novo, texto) else None


def acertar_tempos(edl: dict) -> list[str]:
    """NO LUGAR: cada texto grande entra quando a palavra de antes acabou, espera a última palavra dele e sai quando a fala segue com outra
    coisa; a pergunta da piada sai quando a resposta começa a ser dita; e a resposta gigante dá a vez à frase seguinte. -> avisos"""
    from motor.etapas import camadas as CAM
    pal = sorted((edl.get("legendas") or {}).get("palavras") or [], key=lambda w: float(w[0]))
    if not pal:
        return []
    ws, avs = [S._v(w) for w in pal], []
    L = S.limites(ws, OV.marcas_de_sentido(edl))
    for m in sorted((m for m in edl.get("motion") or [] if OV.texto_e_fala(m)), key=lambda m: float(m["de"])):
        de, ate, texto = float(m["de"]), float(m["ate"]), str(m["props"].get("texto") or "")
        pergunta = str(m.get("id") or "").startswith("pergunta_")
        k0 = next((k for k, w in enumerate(ws) if w[1] >= de - OV.FORA_DO_TEXTO), len(ws))
        k1 = next((k for k, w in enumerate(ws) if w[1] >= de + MAXIMO), len(ws))
        trechos = [t for t in OV.trechos_escritos(texto, ws, L, k0, k1) if ws[t[1]][1] >= de - OV.CINETICA_JUSTA]
        if not trechos:
            continue                                          # texto que a fala não diz: o tempo é o da direção
        a, b = trechos[0]
        for c, d in trechos[1:]:                              # «pega marido, pega marido»: a mesma coisa dita em seguida
            if ws[c][1] - ws[b][2] <= SEGURA and not any(not S.vazia(ws[k][0]) for k in range(b + 1, c)):
                b = d
        fim_antes = ws[a - 1][2] if a and ws[a - 1][1] < ws[a][1] else 0.0
        entra = max(de, min(fim_antes, ws[a][1])) if ws[a][1] >= de else de
        seguinte = ws[b + 1][1] if b + 1 < len(ws) else float("inf")
        sai = max(ate, ws[b][2] + DEPOIS)
        ate_onde = teto(edl, m)
        if sai > ate:
            imagem = _apoio_entra(edl, ate - 0.02, sai)
            ate_onde = min(ate_onde, imagem if imagem is not None else ate_onde)
        sai = min(max(min(sai, seguinte), entra + MINIMO), ate_onde, entra + MAXIMO)
        entre = [w for w in ws[b + 1:] if w[1] < ate]
        if pergunta and (sum(1 for w in entre if not S.vazia(w[0])) < 2 and len(entre) < 3 or ate - seguinte < S.LEITURA_MIN):
            sai = ate                                         # nada que faça página é dito entre a pergunta e a resposta: ela segura a tela até lá
        if sai - entra < MINIMO - 1e-3:
            entra, sai = de, max(sai, min(ate, ate_onde))
        tarde = [p for k in range(a, b + 1) if ws[k][1] > sai - 0.02 and not S.vazia(ws[k][0]) for p in OV._partes(ws[k][0])]
        if tarde:
            novo = _sem_o_que_nao_coube(texto, tarde)
            if novo:
                m["props"]["texto"] = novo
                avs.append(f"texto de tela «{texto}» virou «{novo}»: o resto é dito depois de ele sair, e a legenda escreve")
            else:
                avs.append(f"texto de tela «{texto}»: sai antes de a fala acabar de dizê-lo; a legenda repete o fim")
        if abs(entra - de) > 1e-3:
            CAM._mover_som(edl, m, round(entra, 3))
        m["de"], m["ate"] = round(entra, 3), round(sai, 3)
    avs += _resposta_da_vez(edl, ws, L)
    return avs


def _resposta_da_vez(edl: dict, ws: list, L: list) -> list[str]:
    """A resposta gigante da piada não tem lugar para legenda embaixo (ela vai até o pé da zona segura). A frase dita com ela ainda no ar
    espera até `overlay.ESPERA_DO_TEXTO` e entra quando ela sai, com tempo de ler; sem esse tempo, a resposta fica como estava, com aviso."""
    ficha = (edl.get("origem") or {}).get("piada") or {}
    e = next((x for x in edl.get("efeitos") or [] if isinstance(x, dict) and ficha.get("efeito") and x.get("id") == ficha["efeito"]), None)
    if e is None:
        return []
    de, ate = float(e["de"]), float(e["ate"])
    k0 = next((k for k, w in enumerate(ws) if w[1] >= de - OV.FORA_DO_TEXTO), len(ws))
    k1 = next((k for k, w in enumerate(ws) if w[1] >= ate), len(ws))
    trechos = OV.trechos_escritos(str(e.get("texto") or ""), ws, L, k0, k1)
    if not trechos:
        return []
    fora = [k for k in range(trechos[-1][1] + 1, k1)]
    n = next((k for k in fora if not S.vazia(ws[k][0])), None)
    if n is None:
        return []
    n = fora[0]
    fim = n                                                   # a frase que ficaria escondida, inteira
    while fim + 1 < len(ws) and L[fim + 1] < 2:
        fim += 1
    depois = min([float(edl.get("duracao") or 1e9), *(ws[k][1] for k in (fim + 1,) if k < len(ws)),
                  *(float(m["de"]) for m in edl.get("motion") or [] if isinstance(m, dict) and m.get("modelo") in OV.COBRE_LEGENDA and float(m["de"]) > ws[n][1])])
    sai = min(ate, ws[n][1] + OV.ESPERA_DO_TEXTO - 0.02)
    precisa = max(S.LEITURA_MIN, S.LEITURA_PALAVRA * (fim - n + 1))
    if min(depois, ws[fim][2] + OV.CINETICA_SOBRA) - sai < precisa:
        sai = max(ws[n][1], min(depois, ws[fim][2] + OV.CINETICA_SOBRA) - precisa)
    if sai - de < PIADA_MIN:
        return [f"a resposta «{e.get('texto')}» cobre «{' '.join(ws[k][0] for k in range(n, fim + 1))}»: a frase vem colada nela e fica sem legenda"]
    if sai < ate:
        e["ate"] = round(sai, 3)
    return []


PISCA_S, ATRASA_S = 0.3, 0.2     # página de legenda mais curta que isto antes do texto grande só pisca; o texto espera por ela até ATRASA_S


def sem_piscar(edl: dict) -> None:
    """NO LUGAR: a palavra dita logo antes do texto grande ganhava página própria e ele entrava 0,12 s depois: piscava e ninguém lia. O texto
    espera a página ter PISCA_S no ar, quando ainda sobra tempo para ele."""
    from motor.etapas import camadas as CAM
    grandes = [m for m in edl.get("motion") or [] if OV.texto_e_fala(m)]
    if not grandes or not (edl.get("legendas") or {}).get("palavras"):
        return
    for c in OV.camadas_legenda(copy.deepcopy(edl)):
        de, ate = float(c["de"]), float(c["ate"])
        m = next((m for m in grandes if abs(float(m["de"]) - ate) < 0.045), None) if ate - de < PISCA_S - 1e-3 else None
        novo = round(de + PISCA_S, 3)
        if m is not None and 0 < novo - float(m["de"]) <= ATRASA_S and float(m["ate"]) - novo >= MINIMO:
            CAM._mover_som(edl, m, novo)
            m["de"] = novo


def no_edl(edl: dict) -> list[str]:
    """NO LUGAR, no fim da resolução do filme do olhar de hoje: marca a régua nova (`overlay.tela_dita`), manda a linha quebrar pelo sentido
    e acerta o tempo dos textos grandes. -> avisos"""
    edl.setdefault("origem", {})["tela_dita"] = True
    for m in edl.get("motion") or []:
        if isinstance(m, dict) and m.get("modelo") == "palavra_tela" and isinstance(m.get("props"), dict):
            m["props"]["semSolta"] = 2
    avs = acertar_tempos(edl)
    sem_piscar(edl)
    return avs
