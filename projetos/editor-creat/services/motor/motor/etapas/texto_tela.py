"""O TEXTO GRANDE E A FALA (23/12, noite). O que o filme novo do açougue mostrou, e que vale para qualquer filme:
- o texto grande tomava o lugar da legenda por um tempo fixo: «que é o coxão duro» era dito com «CHÃ DE FORA» no ar e não aparecia, e a
  palavra final do texto, dita depois de ele sair, era escrita duas vezes («PERU ESPECIAL», «ESPECIAL MUITO PROCURADO»);
- o texto dizia outra coisa («DIRETO PRO FORNO») por cima de «bota pra assar», e a fala não era escrita em lugar nenhum;
- o fecho mandava para «MERCADO AZUL» num filme em que a voz só diz «Novo Mercado Azul».
Funções puras sobre palavras e EDL. Quem liga é o resolvedor, só no filme do olhar de hoje; a legenda (montagem/overlay.sob_os_textos) desenha
o que o texto não escreve."""
from __future__ import annotations

import re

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


def fala_do_texto(texto: str, na_palavra: str | None, palavras: list, de: float, fraca=None) -> str | None:
    """O que o texto de tela vira quando a fala não diz as palavras dele ali: o trecho dito em que ele foi preso («BOTA PRA ASSAR»), ou "" quando
    não há trecho que sirva (ele desce para a etiqueta e a legenda segue). None: o texto é dito, fica como está. `palavras`: [t0, t1, texto]."""
    ali = {p for w in palavras if de - 0.6 <= float(w[0]) < de + 2.6 for p in _fichas(w[2])}
    forte = [p for t in str(texto).split() if not S.vazia(t) and not (fraca and fraca(t)) for p in OV._partes(t)]
    ditas = sum(1 for p in forte if any(OV._mesma_coisa(d, p) or OV._mesma_coisa(p, d) for d in ali))
    if not forte or 2 * ditas >= len(forte):
        return None
    alvo = _fichas(na_palavra)
    ws = sorted((w for w in palavras if de - 0.3 <= float(w[0]) < de + 3.0), key=lambda w: float(w[0]))
    for i in range(len(ws)):
        j, fs = i, []
        while j < len(ws) and len(fs) < len(alvo):
            fs += _fichas(ws[j][2])
            j += 1
        if fs == alvo and alvo:
            dito = [re.sub(r"[.,;:!?…]+$", "", str(w[2]).strip()) for w in ws[i:j]]
            if TRECHO_PALAVRAS[0] <= len(dito) <= TRECHO_PALAVRAS[1] and not S.solta(dito[-1]) and not all(S.vazia(x) for x in dito) \
                    and not any(S.tem_digito(x) for x in dito):
                return " ".join(dito).upper()
            break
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


def com_nome_completo(texto: str, nome: str | None, completo: str | None, pedido: str = "") -> str:
    """O texto com o nome da marca trocado pelo nome completo dito. O texto que o dono escreveu assim no pedido fica como ele escreveu."""
    if not texto or not nome or not completo:
        return texto
    a_mais = completo[: len(completo) - len(str(nome).strip())].strip()
    if not a_mais or f" {' '.join(_fichas(texto))} " in f" {' '.join(_fichas(pedido))} ":
        return texto
    acha = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(p) for p in str(nome).split()) + r"(?!\w)", re.I)

    def por(m: re.Match) -> str:
        antes = re.findall(r"[^\W_]+", texto[: m.start()])
        if antes and S.nu(antes[-1]) == S.nu(a_mais):
            return m[0]                                       # o texto já traz o nome inteiro
        return f"{a_mais.upper() if m[0].isupper() else a_mais} {m[0]}"
    return acha.sub(por, texto)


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


def no_edl(edl: dict) -> list[str]:
    """NO LUGAR, no fim da resolução do filme do olhar de hoje: marca a régua nova (`overlay.tela_dita`), manda a linha quebrar pelo sentido
    e acerta o tempo dos textos grandes. -> avisos"""
    edl.setdefault("origem", {})["tela_dita"] = True
    for m in edl.get("motion") or []:
        if isinstance(m, dict) and m.get("modelo") == "palavra_tela" and isinstance(m.get("props"), dict):
            m["props"]["semSolta"] = 2
    return acertar_tempos(edl)
