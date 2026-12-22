"""Segundo ouvido (22/12): o Gemini OUVE a gravação e corrige o texto da transcrição, antes de o diretor ler e de a legenda nascer.

Por que existe (batida de loja do Super Kal, filme 1, v16): o filme passou em todas as conferências com «tá na sonduria», «tem um
coca», «temos bom garoto» (é Bombom Garoto), «R 49 00» (são 49 centavos) e «quatro» gigante. A transcrição automática erra em loja
barulhenta com confiança alta, e a revisão da legenda (`revisao_legenda`) só LÊ o texto: ela tirou o «bom» de Bombom por achar que
sobrava. Quem escuta o áudio com o contexto do pedido acerta. O texto certo na raiz conserta tudo que vem depois: o catálogo do
diretor, a legenda, os preços da tela e a conferência.

Onde entra:
- `catalogo.ouvido`: depois do ouvido fino (`escuta.ouvir`) e antes do alinhamento palavra a palavra (`escuta.alinhar`), que dá o
  tempo exato às palavras novas;
- `garantir(edl, ...)`: a conferência (`qa/legenda_ouvido.py`) chama para o filme cujas gravações foram lidas antes deste passo.

Como decide:
- a gravação vai em blocos de até BLOCO_S segundos, com os trechos numerados e o texto da transcrição como rascunho;
- a palavra que os dois ouvidos deram igual ganha confiança (0,9); a palavra trocada entra com 0,85 no tempo da antiga;
- palavra em DISPUTA (22/12, açougue v10: a transcrição ouviu «longo», o segundo ouvido trocou por «lombo» e o rótulo afirmou
  «LOMBO»): a troca em que os dois ouvidos ouviram palavras diferentes guarda a pista (`disputa`, na própria troca) e passa por uma
  segunda escuta às cegas do trecho, com veredito PALAVRA POR PALAVRA (`cega_palavras`: igual, outra, nada; `cega` é o resumo). Quem
  não foi ouvido («nada») ganha uma segunda escuta, de janela maior, antes de o veredito valer. A legenda mostra o melhor palpite;
  texto de tela só usa a palavra com a escuta às cegas igual (`etapas/texto_dito.py`). Análise ouvida antes disto ganha a escuta às
  cegas na rodada seguinte;
- número e preço só valem com DUAS escutas iguais: transcrição e Gemini com o mesmo valor, ou, se discordam, uma segunda escuta às
  cegas do trecho (sem mostrar nenhum texto). Sem acordo, o número SAI do texto da fala (nem
  legenda, nem título, nem diretor podem usar) e vai para `duvidas`;
- guardas contra invenção: mais de RITMO_MAX palavras por segundo, resposta com pouca certeza ou que não lembra em nada uma
  transcrição confiante: o trecho fica como estava;
- o que foi dito por quem está fora da câmera volta em `fora` (tempo da fonte), para a legenda poder dar outra cor à voz.

A transcrição de entrada fica guardada (`derivados/<p>/<a>/ouvido_cerebro.json`), com a assinatura: o mesmo áudio com as mesmas
dicas não paga de novo. Nunca derruba nada: sem chave, sem resposta ou com erro, a transcrição fica como estava e a mesa diz.
Custo: cerca de 32 fichas por segundo de áudio mais o raciocínio do modelo (o livro de gastos guarda o real, em «ouvido»). EDITOR_OUVIDO_CEREBRO=0 desliga;
EDITOR_OUVIDO_MAX_MIN (40) é o teto de minutos por rodada."""
from __future__ import annotations

import base64
import concurrent.futures
import copy
import hashlib
import json
import logging
import os
import pathlib
import re
import subprocess
import time
from difflib import SequenceMatcher

log = logging.getLogger("motor.ouvido")

ALGO = "ouvido-2"
BLOCO_S = 75.0
FOLGA_S = 0.6                  # o bloco começa e termina um pouco fora da fala
CONF_DOIS, CONF_TROCA = 0.9, 0.85
CERTEZA_MIN = 60               # abaixo disso o trecho fica como estava
RITMO_MAX = 6.5                # palavras por segundo: acima disso não é fala, é invenção
SEMELHANCA_MIN = 0.45          # sem nenhuma palavra em comum e abaixo disto: não tem a ver com a transcrição confiante
PRAZO_S = 170.0                # de cada volta da escuta; TEMPO_S é o de cada chamada: cabe o modelo seguinte quando um pendura
TEMPO_S = 80.0
NIVEIS_DA_ESCUTA = (1, 3)      # quantos degraus abaixo do raciocínio máximo: médio, depois o mínimo
QUEDAS_SEGUIDAS = 2            # tantas gravações seguidas sem resposta: o Gemini está fora agora, o filme segue sem esperar as outras
PAUSA_NO_NUMERO_S = 0.35        # «2 ... 99»: pausa maior que isto parte o preço no tempo
PARALELO = 3
TENTATIVAS_MAX = 2
DESCANSO_S = 6 * 3600           # gravação que falhou TENTATIVAS_MAX vezes seguidas: só tenta de novo depois disto

INSTRUCAO = (
    "Você é o segundo ouvido de uma ilha de edição brasileira. OUÇA o áudio e escreva, para cada trecho numerado, exatamente o que é "
    "dito, em português do Brasil. O texto que acompanha cada trecho é o RASCUNHO de um transcritor automático que erra em lugar "
    "barulhento: confie no som e no sentido da frase, não no rascunho.\n"
    "Regras:\n"
    "1. Escreva só o que se ouve, na ordem em que se ouve. Nunca complete, resuma, corrija a gramática nem troque a gíria (tá, pra, né). "
    "Só a gagueira some: palavra repetida sem querer (a a galera) escreva uma vez.\n"
    "2. Nome de produto, marca, pessoa e lugar: com a grafia certa (ex.: Bombom Garoto, Coca-Cola, Maggi). Os nomes do contexto têm "
    "prioridade quando o som bate com eles.\n"
    "3. Número e preço em algarismos, como a pessoa disse: «nove e noventa e nove» vira 9,99; «quarenta e nove centavos» vira 49 "
    "centavos; «dez reais» vira 10 reais. Nunca escreva R$. Nunca deduza um preço que não foi dito.\n"
    "4. Outra pessoa, longe do microfone ou atrás da câmera: escreva a fala dela no lugar certo do texto E repita as palavras dela em `fora`.\n"
    "5. `certeza` de 0 a 100: quanto você ouviu com clareza aquele trecho. Trecho sem fala ou que não dá para entender: texto vazio "
    "e certeza baixa. Não invente.\n"
    "6. Responda todos os trechos, um item para cada número."
)
ESQUEMA = {"type": "object", "required": ["trechos"], "properties": {"trechos": {"type": "array", "items": {
    "type": "object", "required": ["n", "texto", "certeza"], "properties": {
        "n": {"type": "integer"}, "texto": {"type": "string"}, "certeza": {"type": "integer"},
        "fora": {"type": "array", "items": {"type": "string"}}}}}}}

INSTRUCAO_VALOR = (
    "Ouça o áudio e escreva todos os números e preços que são ditos, na ordem, em algarismos, como a pessoa disse (9,99 ou 49 centavos "
    "ou 10 reais). Só o que se ouve com clareza; nada de deduzir. Sem número dito: lista vazia.")
ESQUEMA_VALOR = {"type": "object", "required": ["valores"], "properties": {"valores": {"type": "array", "items": {"type": "string"}}}}

# 22/12: a segunda escuta às cegas das PALAVRAS em disputa (a do número é a de cima). Vários trechos curtos numa chamada só
INSTRUCAO_CEGA = (
    "Você vai ouvir alguns áudios curtos, numerados. Para cada um, escreva exatamente o que é dito nele, em português do Brasil. Só o "
    "que se ouve com clareza: não complete, não deduza, não corrija. Áudio sem fala clara: texto vazio. Um item para cada número.")
ESQUEMA_CEGA = {"type": "object", "required": ["audios"], "properties": {"audios": {"type": "array", "items": {
    "type": "object", "required": ["n", "texto"], "properties": {"n": {"type": "integer"}, "texto": {"type": "string"}}}}}}
CEGA_LOTE = 8                   # trechos por chamada
CEGA_FOLGA_S = 1.0              # de cada lado da palavra: o bastante para a frase dar sentido, sem trazer a frase seguinte
CEGA_FOLGA_LARGA_S = 2.5        # a segunda escuta da palavra que a primeira não ouviu («nada»): mais frase em volta
CEGA_VOLTAS = 2                 # escutas às cegas por troca, no máximo; depois disso o «nada» vale (a palavra fica fora da tela)
CEGA_TENTATIVAS = 2             # a troca cuja escuta falhou tantas vezes fica sem veredito (a palavra não vai para a tela)
CEGA_POR_RODADA = 12            # chamadas, no máximo, para dar a escuta às cegas às análises ouvidas antes de 22/12


def ligado() -> bool:
    return os.environ.get("EDITOR_OUVIDO_CEREBRO", "1").strip() != "0"


def _num_env(nome: str, padrao: float) -> float:
    try:
        return float(os.environ.get(nome, "") or padrao)
    except ValueError:
        return padrao


# ------------------------------------------------------------------ texto (puro)
def _fichas(txt) -> list[str]:
    from motor.etapas.qa.legenda_palavras import fichas
    return fichas(txt)


def _chave(txt) -> str:
    return "".join(_fichas(txt))


def separar(texto: str) -> list[str]:
    """O texto em palavras de legenda; «R$» solto não vira palavra e número com a moeda colada perde a moeda."""
    out = []
    for w in str(texto or "").replace("\n", " ").split():
        w = re.sub(r"^R\$\s*", "", w, flags=re.I)
        if _chave(w):
            out.append(w)
    return out


_PRECO = re.compile(r"(\d+)\s*(?:reais|real)\s*(?:e\s*)?(\d{1,2})(?:\s*centavos)?\b"        # 9 reais e 99 centavos
                    r"|(\d+)\s*centavos?\b"                                                # 49 centavos
                    r"|(\d+)[.,](\d{2})\b(?!\d)"                                            # 9,99
                    r"|(\d{1,3})\s+(\d{2})\b(?!\s*(?:reais|real|%|kg|g|ml|l)\b)"               # 9 99
                    r"|(\d{1,3})\s+(9[0589]|[1-8]9)\s*(?:reais|real)\b"                       # 2 99 reais (o transcritor parte o 2,99)
                    r"|(\d+(?:[.,]\d+)?)", re.I)


_UNIDADES = {"zero": 0, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9}
_DEZ_A_19 = {"dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17,
             "dezoito": 18, "dezenove": 19}
_DEZENAS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90}
EXTENSO = {**_UNIDADES, **_DEZ_A_19, **_DEZENAS, "cem": 100}          # «um» e «uma» quase nunca são número na fala


def em_algarismos(texto: str) -> str:
    """«nove e noventa e nove» -> «9 99»; «vinte e nove reais» -> «29 reais». O resto do texto fica como está."""
    ws, out, i = str(texto or "").split(), [], 0
    ks = [_chave(w) for w in ws]
    while i < len(ws):
        k = ks[i]
        if k in _DEZENAS and i + 2 < len(ws) and ks[i + 1] == "e" and ks[i + 2] in _UNIDADES:
            out.append(str(_DEZENAS[k] + _UNIDADES[ks[i + 2]]))
            i += 3
        elif k in EXTENSO:
            out.append(str(EXTENSO[k]))
            i += 1
        else:
            out.append(ws[i])
            i += 1
            continue
        if i + 1 < len(ws) and ks[i] == "e" and (ks[i + 1] in _DEZENAS or ks[i + 1] in _DEZ_A_19 or re.fullmatch(r"\d{2}", ks[i + 1])):
            i += 1                                              # o «e» entre o inteiro e os centavos
    return " ".join(out)


def valores(texto: str) -> list[float]:
    """Os números ditos, em ordem, na mesma medida: «9 99», «9,99», «nove e noventa e nove» e «9 reais e 99 centavos» são 9.99; «49
    centavos» é 0.49; «1.000» é mil."""
    t = " ".join(w.strip(".,;:!?…\"'«»()") for w in em_algarismos(texto).split())       # «2, 49.» é «2 49»
    t = re.sub(r"\br\$?(?=\s*\d)", " ", t, flags=re.I)
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)
    out = []
    for m in _PRECO.finditer(t):
        a, b, c, d, e, f, g, p, q, h = m.groups()
        if a:
            out.append(int(a) + int(b) / 100)
        elif c:
            out.append(int(c) / 100)
        elif d:
            out.append(int(d) + int(e) / 100)
        elif f:
            out.append(int(f) + int(g) / 100)
        elif p:
            out.append(int(p) + int(q) / 100)
        else:
            out.append(float(h.replace(",", ".")))
    return [round(x, 3) for x in out]


def _tem_numero(txt) -> bool:
    return any(ch.isdigit() for ch in str(txt or ""))


def _dividir(tokens: list[str], s: float, e: float, conf: float) -> list[list]:
    """`tokens` no intervalo [s, e], cada um com o tempo na proporção das letras."""
    pesos = [max(2, len(_chave(t))) for t in tokens]
    tot, t, out = sum(pesos) or 1, float(s), []
    for tk, p in zip(tokens, pesos):
        f = t + (e - s) * p / tot
        out.append([round(t, 3), round(max(f, t + 0.02), 3), tk, conf])
        t = f
    return out


_MOEDA = frozenset(("reais", "real", "centavos", "centavo"))


def atomos(palavras: list[list]) -> list[dict]:
    """As palavras com o número inteiro numa peça só («9», «99», «reais» ou «R», «49,00»): o preço é comparado pelo VALOR, nunca pela
    metade. [{"k", "w": [palavras]}]; a chave do número é o valor («#9.99»)."""
    ks, out, i = [_chave(w[2]) for w in palavras], [], 0

    def num(j):
        return j < len(ks) and (_tem_numero(ks[j]) or ks[j] in EXTENSO)
    while i < len(ks):
        j = i
        if num(i) or (ks[i] == "r" and num(i + 1)):
            j = i + 1
            while j < len(ks) and (num(j) or ks[j] in _MOEDA or (ks[j] == "e" and num(j + 1))):
                j += 1
            w = palavras[i:j]
            tx = " ".join(str(x[2]) for x in w)
            out.append({"k": "#" + "|".join(str(v) for v in valores(tx)) + ("%" if "%" in tx else ""), "w": w})
        else:
            j = i + 1
            out.append({"k": ks[i], "w": palavras[i:j]})
        i = j
    return out


def _preco(txt) -> bool:
    """É valor de dinheiro ou número em algarismo (o que nunca pode sair errado na tela)? «dois sabores» não é; «nove reais» é."""
    ks = [_chave(w) for w in str(txt or "").split()]
    return _tem_numero(txt) or (any(k in EXTENSO for k in ks) and any(k in _MOEDA for k in ks))


def _trecho_firme(seg: dict, resp: dict | None) -> tuple[list[str], str | None]:
    """(palavras do segundo ouvido, None) quando a resposta do trecho vale; (as dela, motivo) quando o trecho fica como estava."""
    velhas = [w for w in seg.get("palavras") or []]
    if not isinstance(resp, dict):
        return [], "sem resposta"
    novas = separar(resp.get("texto") or "")
    try:
        certeza = float(resp.get("certeza") or 0)
    except (TypeError, ValueError):
        certeza = 0.0
    if 0 < certeza <= 1:                                        # de 0 a 1 em vez de 0 a 100
        certeza *= 100
    if not novas:
        return [], "vazio"
    if certeza < CERTEZA_MIN:
        return novas, f"certeza {int(certeza)}"
    if len(novas) > 4 and len(novas) / max(0.3, float(seg["e"]) - float(seg["s"])) > RITMO_MAX:
        return novas, "palavras demais para o tempo do trecho"
    confs = [float(w[3]) for w in velhas if len(w) > 3 and w[3] is not None]
    ka, kb = [x["k"] for x in atomos(velhas)], [x["k"] for x in atomos([[0, 0, t] for t in novas])]
    parec = SequenceMatcher(None, "".join(_chave(w[2]) for w in velhas), "".join(_chave(w) for w in novas), autojunk=False).ratio()
    comuns = {k for k in ka if len(k) >= 3} & set(kb)
    if not comuns and parec < SEMELHANCA_MIN and len(velhas) >= 4 and confs and sum(confs) / len(confs) >= 0.8:
        return novas, "não lembra em nada a transcrição"
    return novas, None


def _parecenca(a: list[str], b: list[str]) -> float:
    return SequenceMatcher(None, "".join(_chave(x) for x in a), "".join(_chave(x) for x in b), autojunk=False).ratio()


def _invadiu(resposta: list[str], proprias: list[str], vizinha: list[str], *, depois: bool) -> int:
    """Quantas palavras da ponta da vizinha (o começo, se ela vem `depois`; o fim, se vem antes) o segundo ouvido escreveu na resposta DESTE
    trecho. 0 = nenhuma. Compara a resposta com o rascunho daqui mais m palavras de lá: vale o m que mais se parece."""
    if not resposta or not vizinha:
        return 0
    base, melhor, m_ = _parecenca(resposta, proprias), 0.0, 0
    for m in range(1, len(vizinha) + 1):
        r = _parecenca(resposta, proprias + vizinha[:m] if depois else vizinha[-m:] + proprias)
        if r > max(melhor, base) + (0.02 if not m_ else 0.0):
            melhor, m_ = r, m
    return m_


def _novas_do_bloco(dele: list[list[str]], respostas: list[list[str]], motivos: list[str | None]) -> list[list[tuple[str, bool]]]:
    """As palavras novas de cada trecho, com a marca «o segundo ouvido confirmou». Trecho que fica como estava entra com as palavras dele,
    MENOS as que a resposta do trecho ao lado já trouxe (senão saíam duas vezes); trecho aceito cujo vizinho incerto escreveu a ponta
    dele ganha essa ponta de volta (senão sumia)."""
    n = len(dele)
    tira_ini, tira_fim, volta_ini, volta_fim = [0] * n, [0] * n, [0] * n, [0] * n
    for k in range(n):
        for q, depois in ((k + 1, True), (k - 1, False)):
            if not 0 <= q < n or (motivos[k] is None) == (motivos[q] is None):
                continue
            m = _invadiu(respostas[k], dele[k], dele[q], depois=depois)
            if not m:
                continue
            if motivos[k] is None:                              # k aceito trouxe palavras do vizinho que fica como estava
                (tira_ini if depois else tira_fim)[q] = m
            else:                                               # k incerto escreveu palavras do vizinho aceito: faltam na resposta dele?
                resto = dele[q][m:] if depois else dele[q][:-m]
                if _parecenca(respostas[q], resto) > _parecenca(respostas[q], dele[q]):
                    (volta_ini if depois else volta_fim)[q] = m
    out = []
    for q in range(n):
        if motivos[q] is None:
            out.append([(t, False) for t in dele[q][:volta_ini[q]]] + [(t, True) for t in respostas[q]]
                       + [(t, False) for t in dele[q][len(dele[q]) - volta_fim[q]:]])
        else:
            a, b = tira_ini[q], len(dele[q]) - tira_fim[q]
            out.append([(t, False) for t in dele[q][a:b]] if a < b else [])
    return out


def juntar_bloco(segs: list[dict], respostas: list[dict | None], confirmar=None) -> tuple[list[dict], list[dict], list[dict]]:
    """Os trechos vizinhos de um bloco com o que o segundo ouvido escreveu em cada um. As palavras do bloco são casadas em FILA, não trecho
    por trecho: a que ele pôs no trecho ao lado casa com a mesma palavra da transcrição e não sai duas vezes; o preço partido na emenda
    («2» | «99 reais») é um número só. -> (trechos novos, trocas [{s, e, de, para}], dúvidas [{s, de, para, motivo}])."""
    velhas: list[list] = []                                     # [s, e, texto, conf, trecho]
    por_trecho: list[list[str]] = []
    motivos: list[str | None] = []
    for n, seg in enumerate(segs):
        velhas += [[float(w[0]), float(w[1]), str(w[2]), (float(w[3]) if len(w) > 3 and w[3] is not None else None), n] for w in seg.get("palavras") or []]
        toks, motivo = _trecho_firme(seg, respostas[n] if n < len(respostas) else None)
        por_trecho.append(toks)
        motivos.append(motivo)
    dele = [[str(w[2]) for w in seg.get("palavras") or []] for seg in segs]
    novas: list[list] = []                                      # [0, 0, texto, None, trecho, confirmada]
    for n, toks in enumerate(_novas_do_bloco(dele, por_trecho, motivos)):
        novas += [[0.0, 0.0, t, None, n, ok] for t, ok in toks]
    trocas: list[dict] = []
    duvidas = [{"s": round(float(seg["s"]), 2), "de": str(seg.get("texto") or "")[:200], "para": " ".join(por_trecho[n])[:200], "motivo": motivos[n]}
               for n, seg in enumerate(segs) if motivos[n] not in (None, "vazio", "sem resposta")]
    out: list[list] = []

    def por(atoms):
        return [w for x in atoms for w in x["w"]]

    def ouvidos_perto(a, b):
        return (confirmar(a - 1.2, b + 1.2) if confirmar else None) or []

    def no_tempo(tokens, a, b, conf, de, ate):
        """`tokens` no intervalo, cada um no trecho (entre `de` e `ate`) em que o meio dele cai."""
        for w in _dividir(tokens, a, b, conf):
            m = (w[0] + w[1]) / 2
            n = min(range(de, ate + 1), key=lambda k: (max(float(segs[k]["s"]) - m, m - float(segs[k]["e"]), 0.0), k))
            out.append([*w, n])
    va, vb = atomos(velhas), atomos(novas)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [x["k"] for x in va], [x["k"] for x in vb], autojunk=False).get_opcodes():
        if op == "equal":
            for x, y in zip(va[i1:i2], vb[j1:j2]):
                firme = all(q[5] for q in y["w"])
                numero = x["k"].startswith("#") and _tem_numero("".join(w[2] for w in x["w"]))
                a, b = x["w"][0][0], x["w"][-1][1]
                if numero and not firme:                        # o número que só a transcrição ouviu precisa da escuta às cegas
                    vs, perto = valores(" ".join(w[2] for w in x["w"])), ouvidos_perto(a, b)
                    if confirmar and not all(v in perto for v in vs):
                        dito = " ".join(w[2] for w in x["w"])
                        duvidas.append({"s": round(a, 2), "de": dito, "para": "", "motivo": "número que só a transcrição ouviu"})
                        trocas.append({"s": round(a, 2), "e": round(b, 2), "de": dito, "para": ""})
                        continue
                velha = [w[3] for w in x["w"] if w[3] is not None]
                conf = max([CONF_DOIS, *velha]) if firme else (min(velha) if velha else CONF_TROCA)
                if not firme:
                    out += [[w[0], w[1], w[2], w[3] if w[3] is not None else conf, w[4]] for w in x["w"]]
                elif len(x["w"]) == len(y["w"]):
                    out += [[w[0], w[1], q[2], conf, w[4]] for w, q in zip(x["w"], y["w"])]
                else:                                           # o mesmo valor escrito de outro jeito
                    # «2 ... 99 reais» com pausa no meio: a palavra fica onde o preço termina de ser dito
                    pausas = [k for k in range(1, len(x["w"])) if x["w"][k][0] - x["w"][k - 1][1] > PAUSA_NO_NUMERO_S]
                    if len(y["w"]) == 1 and pausas:
                        a = x["w"][pausas[-1]][0]
                    no_tempo([q[2] for q in y["w"]], a, b, conf, x["w"][0][4], x["w"][-1][4])
            continue
        antigas, tks = por(va[i1:i2]), [w[2] for w in por(vb[j1:j2])]
        com_numero = any(x["k"].startswith("#") for x in va[i1:i2] + vb[j1:j2])
        if antigas:
            a, b, n1, n2 = antigas[0][0], antigas[-1][1], antigas[0][4], antigas[-1][4]
        else:                                                   # palavra que a transcrição não tinha: o vão entre as vizinhas
            n1 = n2 = vb[j1]["w"][0][4]
            a = max(out[-1][1], float(segs[n1]["s"])) if out else float(segs[n1]["s"])
            b = min(va[i1]["w"][0][0], float(segs[n1]["e"])) if i1 < len(va) else float(segs[n1]["e"])
            falta = 0.09 * len(tks) - (b - a)
            if falta > 0 and out:                               # sem vão: primeiro o silêncio de antes, depois a palavra de antes cede o fim
                usa = min(falta, max(0.0, a - out[-1][1]))
                a, falta = a - usa, falta - usa
                if falta > 0:
                    a -= min(falta, 0.6 * (out[-1][1] - out[-1][0]))
                    out[-1][1] = round(a, 3)
            b = max(b, a + 0.05 * len(tks))
        de, para = " ".join(w[2] for w in antigas), " ".join(tks)
        if com_numero:
            na, nb = valores(de), valores(para)
            ouvidos = ouvidos_perto(a, b)
            if nb and not all(v in ouvidos for v in nb):
                # número em dúvida não fica no texto da fala: nem o diretor, nem a legenda, nem a tela podem usar um preço sem prova
                duvidas.append({"s": round(a, 2), "de": de, "para": para, "motivo": "número sem duas escutas iguais"})
                if antigas and not _preco(de):                  # o rascunho não tinha preço: fica como a transcrição ouviu
                    out += [[w[0], w[1], w[2], w[3] if w[3] is not None else CONF_TROCA, w[4]] for w in antigas]
                    continue
                tks = [w[2] for x in atomos([[0, 0, t] for t in tks]) if not x["k"].startswith("#") for w in x["w"]]
                para = " ".join(tks)
            elif na and not nb and (_preco(de) or all(v in ouvidos for v in na)):       # o segundo ouvido não ouviu número nenhum ali
                if all(v in ouvidos for v in na):
                    out += [[w[0], w[1], w[2], CONF_DOIS, w[4]] for w in antigas]
                    continue
                duvidas.append({"s": round(a, 2), "de": de, "para": para, "motivo": "número que só a transcrição ouviu"})
        if tks:
            no_tempo(tks, a, b, CONF_TROCA, n1, n2)
        if de or para:
            disputadas = palavras_em_disputa(de, para)          # 22/12: a pista fica na troca (antes só sobrava o 0,85 na palavra)
            trocas.append({"s": round(a, 2), "e": round(b, 2), "de": de, "para": para, **({"disputa": disputadas} if disputadas else {})})
    pals = [[w[:4] for w in out if w[4] == n] for n in range(len(segs))]
    iguais = [[w[2] for w in pals[n]] == dele[n] and motivos[n] is not None for n in range(len(segs))]     # nada mudou neste trecho
    fila = [(w, iguais[n]) for n, pal in enumerate(pals) for w in pal]
    ant = -1.0
    for w, parada in fila:                                      # os tempos nunca andam para trás, nem de um trecho para o outro
        if not parada:
            w[0] = max(w[0], ant)
        ant = max(ant, w[0])
    prox = float("inf")
    for w, parada in reversed(fila):                            # nem passam da palavra seguinte
        if not parada:
            w[0] = round(min(w[0], prox), 3)
            w[1] = round(max(w[1], w[0] + 0.02), 3)
        prox = min(prox, w[0])
    prontos = []
    for n, seg in enumerate(segs):
        pal = pals[n]
        if iguais[n]:
            prontos.append(seg)
            continue
        lim = {"s": round(min(float(seg["s"]), pal[0][0]), 3), "e": round(max(float(seg["e"]), *(w[1] for w in pal)), 3)} if pal else {}
        prontos.append({**seg, **lim, "texto": " ".join(w[2] for w in pal), "palavras": pal})
    return prontos, trocas, duvidas


def juntar(seg: dict, texto: str, certeza: float, confirmar=None) -> tuple[dict, list[dict], list[dict]]:
    """Um trecho só (ver `juntar_bloco`)."""
    segs, trocas, duvidas = juntar_bloco([seg], [{"texto": texto, "certeza": certeza}], confirmar)
    return segs[0], trocas, duvidas


def achar_fora(seg: dict, falas_fora) -> list[list[float]]:
    """[[s, e]] das palavras do trecho que o segundo ouvido disse serem de quem está fora da câmera."""
    pal = seg.get("palavras") or []
    ks = [_chave(w[2]) for w in pal]
    out = []
    for f in falas_fora or []:
        alvo = [_chave(t) for t in separar(f)]
        n = len(alvo)
        i = next((i for i in range(len(ks) - n + 1) if n and ks[i:i + n] == alvo), None)
        if i is not None:
            out.append([round(float(pal[i][0]), 3), round(float(pal[i + n - 1][1]), 3)])
    return sorted(out)


def palavras_em_disputa(de, para) -> list[str]:
    """As palavras que o segundo ouvido escreveu e a transcrição automática ouviu de outro jeito (`texto_dito.disputa`)."""
    from motor.etapas.texto_dito import disputa
    return disputa(de, para)


def _por_palavra(t: dict) -> dict:
    """{palavra disputada: veredito ou None} da troca. A troca de antes do veredito por palavra (só `cega`) vale para todas."""
    por = t.get("cega_palavras")
    if isinstance(por, dict):
        return {str(x): por.get(str(x)) for x in t.get("disputa") or []}
    return {str(x): (t.get("cega") if t.get("cega") in ("igual", "outra", "nada") else None) for x in t.get("disputa") or []}


def _cega_falta(t: dict) -> list[str]:
    """As palavras da troca que ainda pedem escuta às cegas: as sem veredito e, enquanto houver volta, as que deram «nada»."""
    voltas = int(t.get("cega_voltas") or (1 if t.get("cega") else 0))
    return [x for x, v in _por_palavra(t).items() if v is None or (v == "nada" and voltas < CEGA_VOLTAS)]


def a_confirmar(trocas: list[dict]) -> list[dict]:
    """As trocas em disputa que ainda pedem a segunda escuta às cegas: as que não a tiveram e as que têm palavra «nada» com volta
    sobrando (22/12, segunda rodada: o «nada» ficava gravado para sempre na primeira escuta). A troca de análise antiga (sem
    `disputa`) ganha a marca aqui, pela mesma conta. Só palavra de 4 letras ou mais vale a chamada («cês», «alô» ficam em disputa e
    não vão para a tela)."""
    out = []
    for t in trocas or []:
        if not isinstance(t, dict) or int(t.get("cega_falhas") or 0) >= CEGA_TENTATIVAS:
            continue
        if "disputa" not in t:
            d = palavras_em_disputa(t.get("de"), t.get("para"))
            if d:
                t["disputa"] = d
        if any(len(x) >= 4 for x in _cega_falta(t)):
            out.append(t)
    return out


def confirmar_palavras(wav, trocas: list[dict], perguntar, cortar=None, teto: int | None = None) -> int:
    """A segunda escuta às cegas das palavras em disputa: o trecho de cada troca vai SEM texto nenhum, vários por chamada, e o
    veredito fica na troca, PALAVRA POR PALAVRA (`cega_palavras`: «igual» = ouviu a palavra do segundo ouvido; «outra» = ouviu a da
    transcrição; «nada»; `cega` é o resumo da troca). A palavra que deu «nada» é ouvida mais uma vez, com mais frase em volta
    (`CEGA_FOLGA_LARGA_S`); o «igual» e o «outra» já dados não mudam. Chamada que falha não derruba nada: a troca fica sem veredito
    e a palavra não sobe para texto de tela. -> quantas chamadas fez."""
    from motor.etapas.texto_dito import resumo_do_veredito, veredito_palavras
    cortar = cortar or recorte
    feitas = 0
    for _ in range(CEGA_VOLTAS):
        pend = a_confirmar(trocas)
        if not pend:
            break
        for k in range(0, len(pend), CEGA_LOTE):
            if teto is not None and feitas >= teto:
                return feitas
            lote = pend[k:k + CEGA_LOTE]
            feitas += 1
            try:
                partes = []
                for n, t in enumerate(lote, 1):
                    folga = CEGA_FOLGA_LARGA_S if int(t.get("cega_voltas") or (1 if t.get("cega") else 0)) else CEGA_FOLGA_S
                    partes += [f"Áudio {n}:", _som(cortar(wav, float(t["s"]) - folga, float(t.get("e") or t["s"]) + folga))]
                r = perguntar(INSTRUCAO_CEGA, partes, ESQUEMA_CEGA)
                ouvidos = {}
                for it in r.get("audios") or []:
                    try:
                        ouvidos.setdefault(int(it.get("n")), str(it.get("texto") or ""))
                    except (TypeError, ValueError, AttributeError):
                        continue
            except Exception as e:  # noqa: BLE001 - sem a escuta às cegas a palavra fica em disputa
                log.warning("escuta às cegas das palavras falhou: %s: %s", type(e).__name__, str(e)[:160])
                for t in lote:
                    t["cega_falhas"] = int(t.get("cega_falhas") or 0) + 1
                continue
            for n, t in enumerate(lote, 1):
                if n not in ouvidos:
                    t["cega_falhas"] = int(t.get("cega_falhas") or 0) + 1
                    continue
                antes, agora = _por_palavra(t), veredito_palavras(t, ouvidos[n])
                por = {x: (antes.get(x) if antes.get(x) in ("igual", "outra") else agora.get(x, "nada")) for x in antes}
                t["cega_voltas"] = int(t.get("cega_voltas") or (1 if t.get("cega") else 0)) + 1
                t["cega_palavras"], t["cega"] = por, resumo_do_veredito(por)
                t.pop("cega_falhas", None)
    return feitas


def blocos(segs: list[dict], teto: float = BLOCO_S, so=None) -> list[list[int]]:
    out: list[list[int]] = []
    for i, s in enumerate(segs):
        if not str(s.get("texto") or "").strip() or not s.get("palavras") or (so is not None and not so(s)):
            continue
        if out and float(s["e"]) - float(segs[out[-1][0]]["s"]) <= teto:
            out[-1].append(i)
        else:
            out.append([i])
    return out


# ------------------------------------------------------------------ o áudio e a chamada
def recorte(wav: pathlib.Path, t0: float, t1: float) -> bytes:
    t0 = max(0.0, t0)
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t0:.3f}", "-t", f"{max(0.3, t1 - t0):.3f}", "-i", str(wav), "-vn",
                        "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"], capture_output=True, timeout=120)
    if r.returncode or not r.stdout:
        raise RuntimeError("recorte do áudio falhou: " + r.stderr.decode("utf-8", "replace")[-200:])
    return r.stdout


class Gemini:
    """`perguntar(instrucao, partes, esquema) -> dict`, com o gasto no livro (`registrar(uso)`)."""

    def __init__(self, cfg, registrar=None):
        from motor.cerebro.gemini_vertex import CerebroGemini
        self.g, self.registrar = CerebroGemini(cfg), registrar or (lambda uso: None)

    def __call__(self, instr: str, partes: list, esquema: dict) -> dict:
        from motor.cerebro.anthropic_api import contrato_texto
        from motor.cerebro.gemini_vertex import _json
        partes = [*partes, "Responda APENAS com um objeto JSON que cumpra este contrato:\n" + contrato_texto(esquema)]
        # 22/12 (batida e açougue, no ar): pensando no máximo, o modelo passava de 150 s para um minuto de áudio e a chamada única gastava o
        # prazo inteiro. Escutar não é dirigir: raciocínio médio e, se não vier, o mínimo; em cada volta, o modelo que pendura dá a vez
        ultimo: Exception | None = None
        for rebaixar in NIVEIS_DA_ESCUTA:
            t0 = time.monotonic()
            try:
                t, uso = self.g._gerar(instr, partes, max_saida=24000, json_saida=True, pensar=True, rebaixar=rebaixar, prazo_s=PRAZO_S, tempo_s=TEMPO_S)
                self.registrar(uso)
                r = json.loads(_json(t))
                log.info("escuta: %s em %.0f s (%s)", uso.get("modelo"), time.monotonic() - t0, uso.get("pensar") or "padrão")
                return r
            except Exception as e:  # noqa: BLE001 - a volta seguinte pensa menos; sem ela, quem chama trata
                if isinstance(getattr(e, "uso_pago", None), dict) or isinstance(getattr(e, "uso", None), dict):
                    self.registrar(getattr(e, "uso_pago", None) or e.uso)
                log.warning("escuta: volta sem resposta em %.0f s: %s: %s", time.monotonic() - t0, type(e).__name__, str(e)[:200])
                ultimo = e
        raise ultimo


def _som(mp3: bytes) -> dict:
    return {"inline_data": {"mime_type": "audio/mp3", "data": base64.standard_b64encode(mp3).decode()}}


def ouvir_transcricao(wav, tr: dict, perguntar, dicas: list[str] | None = None, contexto: str = "", cortar=recorte) -> dict:
    """A transcrição corrigida pelo segundo ouvido (dicionário novo, com `ouvido`). Bloco que falha fica como estava e entra em `pendentes`
    (o começo de cada trecho): a próxima rodada ouve só ele. Todos falhando, levanta o último erro."""
    segs = copy.deepcopy(tr.get("segmentos") or [])
    ant = tr.get("ouvido") if ((tr.get("ouvido") or {}).get("algo") == ALGO) else None
    trocas, duvidas, fora = ([list(ant.get(k) or []) for k in ("trocas", "duvidas", "fora")] if ant else ([], [], []))
    falhas, pendentes, feitos = [], [], 0
    cab = ("Contexto do vídeo: " + contexto.strip()[:600] + "\n" if contexto.strip() else "") + (
        "Nomes que podem aparecer: " + ", ".join(dicas) + ".\n" if dicas else "")

    def confirmar(a, b):
        try:
            r = perguntar(INSTRUCAO_VALOR, [_som(cortar(wav, a, b))], ESQUEMA_VALOR)
            return [v for x in r.get("valores") or [] for v in valores(str(x))]
        except Exception as e:  # noqa: BLE001 - sem a segunda escuta o número fica em dúvida
            log.warning("escuta às cegas falhou: %s", e)
            return None

    def um(ids):
        t0 = max(0.0, float(segs[ids[0]]["s"]) - FOLGA_S)
        t1 = float(segs[ids[-1]]["e"]) + FOLGA_S
        linhas = [f"#{k} [{float(segs[i]['s']) - t0:.1f} s a {float(segs[i]['e']) - t0:.1f} s] {segs[i]['texto']}" for k, i in enumerate(ids, 1)]
        r = perguntar(INSTRUCAO, [_som(cortar(wav, t0, t1)), cab + "Trechos (tempo dentro deste áudio) com o rascunho:\n" + "\n".join(linhas)], ESQUEMA)
        res = {}
        for it in r.get("trechos") or []:
            try:
                n = int(it.get("n"))
            except (TypeError, ValueError, AttributeError):
                continue
            if 1 <= n <= len(ids) and n not in res:
                res[n] = it
        novos, tc, dv = juntar_bloco([segs[i] for i in ids], [res.get(n) for n in range(1, len(ids) + 1)], confirmar)
        confirmar_palavras(wav, tc, perguntar, cortar)          # 22/12: palavra em disputa só sobe para a tela com a escuta às cegas igual
        fr = [x for n, novo in enumerate(novos, 1) for x in achar_fora(novo, (res.get(n) or {}).get("fora"))]
        return list(zip(ids, novos)), tc, dv, fr
    if ant:                                                     # só o que faltou ouvir (o alinhamento mexe no começo do trecho: vale o meio)
        quais = [(float(a), float(b)) for a, b in ant.get("pendentes") or []]
        lotes = blocos(segs, so=lambda x: any(a - 0.3 <= (float(x["s"]) + float(x["e"])) / 2 <= b + 0.3 for a, b in quais))
    else:
        lotes = blocos(segs)
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARALELO) as ex:
        for ids, fut in [(ids, ex.submit(um, ids)) for ids in lotes]:
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001 - o bloco fica como a transcrição deu
                falhas.append(e)
                pendentes.append([round(float(segs[ids[0]]["s"]), 2), round(float(segs[ids[-1]]["e"]), 2)])
                continue
            feitos += 1
            for i, novo in res[0]:
                segs[i] = novo
            trocas += res[1]
            duvidas += res[2]
            fora += res[3]
    if lotes and not feitos and not ant:
        raise falhas[-1]
    segs = [s for s in segs if s.get("palavras") or str(s.get("texto") or "").strip()]
    base = {k: v for k, v in tr.items() if k not in ("alinhamento", "ouvido")}
    return {**base, "segmentos": segs, "ouvido": {"algo": ALGO, "entrada": ant["entrada"] if ant else hash_entrada(tr), "trocas": sorted(trocas, key=lambda x: x["s"])[:400],
                                                  "duvidas": sorted(duvidas, key=lambda x: x["s"])[:200], "fora": sorted(fora)[:200],
                                                  "blocos": len(lotes), "falhas": len(falhas), "pendentes": pendentes[:200],
                                                  "tentativas": int((ant or {}).get("tentativas") or 0) + 1}}


def hash_entrada(tr: dict) -> str:
    from motor.etapas.escuta import hash_cru
    cru = ((tr or {}).get("alinhamento") or {}).get("cru")
    if cru and not (tr or {}).get("ouvido"):                     # já alinhada: a entrada é a crua de que ela saiu (a que a escuta reaplica)
        return cru
    return hash_cru({k: v for k, v in (tr or {}).items() if k != "ouvido"})


def assinatura(tr: dict, dicas: list[str] | None) -> str:
    return hashlib.sha256(json.dumps([ALGO, hash_entrada(tr), list(dicas or [])], ensure_ascii=False).encode()).hexdigest()[:24]


def feito(tr: dict | None) -> bool:
    """Nada mais a ouvir: tudo ouvido, ou o que falhou já teve a segunda chance."""
    o = (tr or {}).get("ouvido") or {}
    return o.get("algo") == ALGO and (not o.get("falhas") or int(o.get("tentativas") or 1) >= TENTATIVAS_MAX)


def completo(tr: dict | None) -> bool:
    o = (tr or {}).get("ouvido") or {}
    return o.get("algo") == ALGO and not o.get("falhas")


# ------------------------------------------------------------------ o passo
def ouvir(arm, p: str, analises: list[dict], cfg, *, dicas=None, contexto: str = "", perguntar=None, progresso=None) -> dict:
    """`catalogo.ouvido`: corrige `analise.json` de cada gravação com fala, no lugar. -> relatório
    {"estado": "desligado"|"sem_fala"|"pronto"|"queda", "videos", "feitos", "do_cache", "trocas", "duvidas", "fora_do_teto", "frase"}."""
    from motor.cerebro import gemini_vertex as G
    from motor.etapas import analise as A
    base = {"videos": 0, "feitos": 0, "do_cache": 0, "trocas": 0, "duvidas": 0, "fora_do_teto": 0, "frase": None}
    if not ligado() or (perguntar is None and not G.disponivel()):
        return {**base, "estado": "desligado"}
    alvos = [a for a in analises if (a.get("derivados") or {}).get("audio_wav")
             and any(s.get("palavras") for s in (a.get("transcricao") or {}).get("segmentos") or [])]
    if not alvos:
        return {**base, "estado": "sem_fala"}
    rel = {**base, "videos": len(alvos)}
    if perguntar is None:
        from motor.cerebro import gastos
        perguntar = Gemini(cfg, lambda uso: gastos.registrar(cfg, "ouvido", uso or {}, projeto=p, servico="google", ref=f"derivados/{p}#ouvido"))
    resta, ultimo, quedas = 60.0 * _num_env("EDITOR_OUVIDO_MAX_MIN", 40.0), None, 0
    cegas_resta = CEGA_POR_RODADA
    for n, an in enumerate(alvos, 1):
        aid, tr = an["arquivo"]["id"], an["transcricao"]
        if feito(tr):
            rel["feitos"] += 1
            rel["do_cache"] += 1
            if cegas_resta > 0:                                 # 22/12: ouvida antes da escuta às cegas das palavras em disputa
                cegas_resta -= _cegas_da_guardada(arm, p, an, perguntar, cegas_resta)
            continue
        arq, sig = f"derivados/{p}/{aid}/ouvido_cerebro.json", assinatura(tr, dicas)
        guardado = arm.ler_json(arq, padrao={}) if arm.existe(arq) else {}
        falhou = guardado if guardado.get("assinatura") == sig and guardado.get("falhou") else {}
        if int(falhou.get("falhou") or 0) >= TENTATIVAS_MAX and time.time() - float(falhou.get("quando") or 0) < DESCANSO_S:
            ultimo = RuntimeError("em descanso")                # sem isto cada conferência pagava de novo a mesma falha
            continue
        if guardado.get("assinatura") == sig and isinstance(guardado.get("transcricao"), dict):
            nova = guardado["transcricao"]
            rel["do_cache"] += 1
        else:
            if quedas >= QUEDAS_SEGUIDAS:
                continue
            seg = sum(float(s["e"]) - float(s["s"]) for s in tr["segmentos"])
            if seg > resta:
                rel["fora_do_teto"] += 1
                continue
            if progresso:
                progresso(f"Ouvindo com atenção o vídeo {n} de {len(alvos)}", (n - 1) / len(alvos))
            try:
                nova = ouvir_transcricao(arm.caminho(an["derivados"]["audio_wav"]), tr, perguntar, dicas, contexto)
            except Exception as e:  # noqa: BLE001 - sem o segundo ouvido vale a transcrição de sempre
                ultimo, quedas = e, quedas + 1
                log.warning("segundo ouvido falhou em %s/%s: %s: %s", p, aid, type(e).__name__, str(e)[:200])
                arm.gravar_json(arq, {"assinatura": sig, "falhou": int(falhou.get("falhou") or 0) + 1, "quando": time.time()})
                continue
            resta, quedas = resta - seg, 0
            if not nova["ouvido"]["falhas"]:                    # bloco que falhou: a próxima rodada tenta de novo
                arm.gravar_json(arq, {"assinatura": sig, "entrada": tr, "transcricao": nova})
        # ouvir leva minutos: a análise é lida de novo antes de gravar, e só a transcrição que foi ouvida é trocada
        atual = arm.ler_json(f"derivados/{p}/{aid}/analise.json", padrao=an)
        if hash_entrada(atual.get("transcricao") or {}) != hash_entrada(tr):
            log.warning("segundo ouvido: a transcrição de %s/%s mudou enquanto era ouvida; fica a nova", p, aid)
            continue
        obj = {**atual, "transcricao": nova}
        A.validar_analise(obj)
        arm.gravar_json(f"derivados/{p}/{aid}/analise.json", obj)
        an.clear()
        an.update(obj)
        rel["feitos"] += 1
        rel["trocas"] += len(nova["ouvido"]["trocas"])
        rel["duvidas"] += len(nova["ouvido"]["duvidas"])
    if not rel["feitos"]:
        return {**rel, "estado": "queda", "frase": "O segundo ouvido não respondeu agora; segui com a transcrição que já havia."
                if ultimo else "O material passou do teto do segundo ouvido; segui com a transcrição que já havia."}
    return {**rel, "estado": "pronto"}


def _cegas_da_guardada(arm, p: str, an: dict, perguntar, teto: int) -> int:
    """A análise que já tem o segundo ouvido mas não a escuta às cegas das palavras em disputa (feita antes de 22/12, ou a chamada
    falhou): faz só essa escuta, barata, e grava o veredito nas trocas. Nunca levanta. -> chamadas feitas."""
    try:
        tr = an.get("transcricao") or {}
        trocas = (tr.get("ouvido") or {}).get("trocas")
        if not isinstance(trocas, list) or not a_confirmar(trocas):
            return 0
        feitas = confirmar_palavras(arm.caminho(an["derivados"]["audio_wav"]), trocas, perguntar, teto=teto)
        aid = an["arquivo"]["id"]
        atual = arm.ler_json(f"derivados/{p}/{aid}/analise.json", padrao=an)
        if hash_entrada(atual.get("transcricao") or {}) != hash_entrada(tr) or not isinstance((atual.get("transcricao") or {}).get("ouvido"), dict):
            return feitas                                       # a transcrição mudou enquanto era ouvida: fica a nova
        atual["transcricao"]["ouvido"]["trocas"] = trocas
        arm.gravar_json(f"derivados/{p}/{aid}/analise.json", atual)
        return feitas
    except Exception as e:  # noqa: BLE001 - a escuta às cegas nunca derruba o passo
        log.warning("escuta às cegas da análise guardada falhou em %s: %s: %s", p, type(e).__name__, str(e)[:160])
        return 1


def cegas_que_faltam(arm, p: str, analises, cfg, *, perguntar=None, teto: int = 6) -> int:
    """22/12: a escuta às cegas das palavras em disputa nas análises do projeto que ainda não a tiveram (ouvidas antes de 22/12, ou
    a chamada falhou). A direção chama antes de resolver: sem o veredito, a palavra disputada não sobe para texto de tela e o filme
    perderia rótulo certo (a marca do produto que a transcrição automática ouviu de outro jeito). Trechos de poucos segundos, no máximo
    `teto` chamadas por vez, no livro de gastos em «ouvido»; uma vez feita, fica gravada na análise. Nunca levanta. -> chamadas."""
    try:
        lista = list(analises.values()) if isinstance(analises, dict) else list(analises or [])
        alvos = [a for a in lista if (a.get("derivados") or {}).get("audio_wav") and feito(a.get("transcricao"))
                 and a_confirmar(((a.get("transcricao") or {}).get("ouvido") or {}).get("trocas") or [])]
        if not alvos or not ligado():
            return 0
        if perguntar is None:
            from motor.cerebro import gemini_vertex as G
            if not G.disponivel():
                return 0
            from motor.cerebro import gastos
            perguntar = Gemini(cfg, lambda uso: gastos.registrar(cfg, "ouvido", uso or {}, projeto=p, servico="google", ref=f"derivados/{p}#ouvido"))
        feitas = 0
        for an in alvos:
            if feitas >= teto:
                break
            feitas += _cegas_da_guardada(arm, p, an, perguntar, teto - feitas)
        return feitas
    except Exception as e:  # noqa: BLE001 - sem a escuta às cegas a palavra fica em disputa (fora da tela)
        log.warning("escuta às cegas das análises de %s não rodou: %s: %s", p, type(e).__name__, str(e)[:160])
        return 0


def achado(rel: dict) -> str:
    if rel.get("frase"):
        return rel["frase"]
    n = rel.get("trocas") or 0
    txt = f"O Gemini ouviu {rel.get('feitos')} de {rel.get('videos')} gravação(ões): {n} correção(ões) no texto da fala"
    return txt + (f"; {rel['duvidas']} ponto(s) em dúvida" if rel.get("duvidas") else "")


def _aid(edl: dict, fid: str) -> tuple[str, str] | None:
    m = re.match(r"^derivados/([^/]+)/([^/]+)/[^/]+$", str(((edl.get("fontes") or {}).get(fid) or {}).get("audio") or ""))
    return (m.group(1), m.group(2)) if m else None


def garantir(edl: dict, cfg, arm=None, *, dicas=None, contexto: str = "", perguntar=None) -> dict:
    """As gravações que a voz deste filme usa, ouvidas pelo segundo ouvido (as que ainda não foram), com o alinhamento palavra a palavra
    refeito. Nunca levanta. -> {fonte: True se a análise dela já tem o segundo ouvido}."""
    out: dict[str, bool] = {}
    try:
        if arm is None:
            from motor.etapas.armazem_b import Armazem
            from motor.provedores import provedor
            arm = Armazem(dados=getattr(cfg, "dados", None), provedor=provedor("armazenamento", cfg))
        por_projeto: dict[str, list] = {}
        for fid in sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}):
            x = _aid(edl, fid)
            if not x or not arm.existe(f"derivados/{x[0]}/{x[1]}/analise.json"):
                continue
            an = arm.ler_json(f"derivados/{x[0]}/{x[1]}/analise.json")
            out[fid] = feito(an.get("transcricao"))
            if not out[fid]:
                por_projeto.setdefault(x[0], []).append((fid, an))
        for p, itens in por_projeto.items():
            nomes = list(dicas or [])
            nomes += [n for n in (edl.get("origem") or {}).get("legenda_nomes") or [] if isinstance(n, str) and n not in nomes][:40]
            r = ouvir(arm, p, [a for _, a in itens], cfg, dicas=nomes, contexto=contexto, perguntar=perguntar)
            if r["estado"] != "pronto":
                continue
            novos = [a for _, a in itens if feito(a.get("transcricao"))]
            try:
                from motor.etapas import escuta
                escuta.alinhar(arm, p, novos, cfg)
            except Exception as e:  # noqa: BLE001 - sem alinhar ficam os tempos na proporção das letras
                log.warning("alinhamento depois do segundo ouvido falhou: %s", e)
            for fid, a in itens:
                out[fid] = feito(a.get("transcricao"))
    except Exception as e:  # noqa: BLE001 - o segundo ouvido nunca derruba a conferência
        log.warning("segundo ouvido na conferência falhou: %s: %s", type(e).__name__, str(e)[:200])
    return out
