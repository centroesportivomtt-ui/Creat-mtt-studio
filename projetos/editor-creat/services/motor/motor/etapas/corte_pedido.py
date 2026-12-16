"""corte_pedido: a EMENDA que o dono pediu no meio de uma frase corrida (16/12).

Por que existe (achado no ar, Super Kal p_89aa45e10e, v13): o dono pediu "cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo
mundo que acompanha o grupo Super Kal'". O diretor obedeceu (B5.0.1 termina em «abraço», C04 37,05 s; B5.1.0 começa em «a todo
mundo», C04 38,04 s), mas a fala ali é corrida: tirar «pro rapaziara aí e» do meio da frase SEMPRE "continua depois do corte" e
"começa no meio de um som". A régua 1 da conferência reprovou, e pior: o corte pelo som da montagem (`montagem.cortes`) via a
ponta reprovada e a "consertava" andando o fim para 37,26 s, dentro de «rapaziara». O editor não tinha como obedecer ao dono.
Editor humano faz isso todo dia: corta na fronteira das palavras, no mínimo de energia, com um fade de poucos ms.

O que faz (só com pedido EXPLÍCITO do dono, e só o pedido que vale agora; o diretor não marca sozinho):
1. `textos_que_valem` / `textos_do_projeto`: só os pedidos do dono ABERTOS mais o da rodada atual (o mais novo da lista viva de
   projetos.dados["pedidos"]); o pedido do formulário (dados["pedido"]) só quando a lista está vazia. Pedido já respondido numa
   rodada anterior não relaxa a régua de novo. A MESMA função serve ao gancho e à conferência (que lê do banco, não do EDL).
2. `objetos_de_corte(textos)`: o que vem logo depois de um verbo de corte (cortar, tirar, remover, sem, pular, apagar...): entre
   aspas vale o que está entre aspas (até muleta: "sem o 'né'"); sem aspas, até 4 palavras de conteúdo. Negação ("não corte",
   "nunca tire", "sem cortar") e verbo de manter na mesma oração ("mantém", "deixa", "preserva", "não mexe") anulam: na dúvida,
   NÃO é pedido de corte.
3. `achar_emendas(voz, palavras, objetos)`: duas peças CONSECUTIVAS no filme, mesma fonte, em ordem na fonte, com as palavras
   puladas (transcrição da fonte, entre a última palavra da peça de antes e a primeira da de depois, ancoradas no `texto` de cada
   peça) num vão de até 4 s, e TODA palavra de conteúdo pulada no MESMO pedido (comparação tolerante: «rapaziara» x "rapaziada").
4. `janelas` + `escolher_ponto`: o ponto de cada lado pelo áudio, no mínimo do envelope fino da conferência, numa janela que não
   come mais que 30 ms da palavra MANTIDA (pelos tempos de palavra da fonte) nem passa do meio da palavra tirada.
5. `marcar(edl, textos, fontes)`: confere o ponto na régua da emenda da conferência, põe `fade_fim` de 30 ms na peça de antes e
   força os pontos pelo caminho do conserto local (`montagem.cortes.ajustar_edl(..., forcar_marca=True, forcar=...)`) quando o
   EDL ainda não passou pelo corte pelo som; quando já passou (marca `origem.cortes_audio`: conserto, segunda rodada), só as duas
   pontas pedidas andam (`montagem.cortes.aplicar`, sem ouvir o resto): rodar de novo não mexe em nenhuma outra borda. Registra
   `origem.cortes_pedidos` = [{de, para, fonte, s_fim, s_inicio, palavras, pedido}].
6. `marcas_validas(edl, voz, palavras_de, textos_do_dono)`: a conferência só aceita a marca cujo `pedido` é um dos pedidos que
   valem agora, LIDOS PELA CONFERÊNCIA, e que BATE com as peças (ids consecutivos, mesma fonte, tempos, janela das palavras,
   palavras tiradas nesse pedido). Sem acesso aos pedidos do dono, nenhuma marca vale (régua de sempre)."""
from __future__ import annotations

import copy
import difflib
import json
import pathlib
import re
import time
import unicodedata
from itertools import pairwise

import numpy as np

VAO_MAX_S = 4.0               # o vão das palavras puladas na fonte (fim da última palavra mantida -> começo da primeira de depois)
JANELA_S = 0.08               # o ponto anda no máximo 80 ms para dentro da palavra tirada (e nunca passa do meio dela)
FOLGA_MANTIDA_S = 0.03        # e no máximo 30 ms para dentro da palavra MANTIDA (o alinhador marca solto nas pontas)
EMPATE_DB = 1.0               # pontos até 1 dB acima do mínimo empatam: fica o mais perto da fronteira
FADE_S = 0.03                 # fade_fim da peça de antes (termina no corte; montagem/voz.py)
TOL_S = 0.015                 # a marca bate com a peça: fim e começo a até 15 ms dos tempos marcados
ANCORA_BUSCA = 3              # a palavra do `texto` da peça é procurada até 3 palavras em volta da ponta
PARECIDA = 0.75               # SequenceMatcher: «rapaziara» x «rapaziada» = 0,89
TETO_AUDIO_TRANSACAO_S = 900.0  # gancho dentro da transação do worker: soma das fontes ouvidas (real: 225 s em 1,3 s)

MULETAS = {"a", "o", "as", "os", "e", "é", "eh", "ah", "ai", "aí", "ó", "ô", "oh", "uh", "hum", "hm", "né", "ne", "pro", "pra",
           "pros", "pras", "de", "da", "do", "das", "dos", "um", "uma", "uns", "umas", "no", "na", "em", "tipo", "assim", "entao",
           "então", "que", "nem", "ta", "tá", "la", "lá", "so", "só", "ja", "já", "mas", "ou", "se", "me", "te", "lhe", "por", "com"}
_MULETAS_N = None
ASPAS = "\"'“”‘’«»"
MAX_OBJ = 6                   # palavras de um objeto de corte

# ---- o leitor do pedido, por ORAÇÃO (16/12, rodada 3: pedido ditado por áudio chega sem aspas e sem pontuação)
VERBO_CORTE = re.compile(r"(?:cort\w*|tir[aeo]\w*|tira|tire|retir\w*|remov\w*|pul[aeo]\w*|pula|pule|apag\w*|elimin\w*|exclu\w*)")
VERBO_MANTER = re.compile(r"(?:mant[eiao]\w*|deix\w*|preserv\w*|conserv\w*)")
# outros verbos: fecham o objeto e impedem a oração sem verbo de herdar o corte ("e emendar 'X' em 'Y'")
VERBO_OUTRO = re.compile(r"(?:emend\w*|junt\w*|lig[aeu]\w*|cola|colar|cole|coloc\w*|bot[ae]\w*|poe|ponha|troc\w*|mud[ae]\w*|"
                         r"aument\w*|diminu\w*|fic[aeo]\w*|gost\w*|acelera\w*|faz\w*|fiz\w*|quer[eo]\w*|acho|achei|refaz\w*|entra)")
NEGACAO = {"nao", "nunca", "jamais", "nem"}
MODAIS = {"pode", "podia", "poderia", "precisa", "precisava", "preciso", "queria", "gostaria", "deve", "devia", "tem", "que", "vai", "quero", "da", "pra", "para", "so",
          "somente", "apenas", "favor", "por", "voce", "vc", "me", "gente", "mesmo"}
FORA_DO_OBJETO = {"o", "a", "os", "as", "um", "uma", "uns", "umas", "do", "da", "dos", "das", "de", "no", "na", "nos", "nas", "em",
                  "esse", "essa", "este", "esta", "aquele", "aquela", "palavra", "parte", "trecho", "frase", "pedaco", "momento", "hora",
                  "onde", "quando", "eu", "fala", "diz", "falou", "disse", "fora", "com", "nada", "inteira", "inteiro", "toda", "todo"}
PRONOMES = {"ele", "ela", "isso", "isto", "aquilo"}
CONJUNCOES = {"mas", "porem", "e", "entao"}
CORRECAO = {("nao",), ("quer", "dizer"), ("digo",), ("ou", "melhor"), ("nao", "nao")}
JUNTAS = (("some", "com"), ("sume", "com"), ("sumir", "com"), ("suma", "com"), ("ta", "sobrando"), ("esta", "sobrando"),
          ("pode", "sair"), ("tem", "que", "sair"), ("precisa", "sair"), ("deve", "sair"), ("sai", "fora"), ("nao", "mexe"),
          ("nao", "mexer"), ("nao", "mexa"))
JUNTA_TOKEN = {"some": "§corta", "sume": "§corta", "sumir": "§corta", "suma": "§corta", "ta": "§sobra", "esta": "§sobra",
               "pode": "§corta", "tem": "§corta", "precisa": "§corta", "deve": "§corta", "sai": "§corta", "nao": "§mantem"}
ANTES_DO_VERBO = {"§sobra"}    # «o rapaziada tá sobrando»: o objeto vem antes
# rodada 4: «o rapaziada sai», «preciso que o rapaziada saia», «o abraço fica mas o rapaziada sai». Só valem como verbo quando
# fecham a oração (sujeito antes, nada depois): «a música sai mais alta» e «fica melhor» não são corte nem proteção.
SAI = {"sai", "saia", "sair", "saiam", "saem"}
FICA = {"fica", "fique", "ficar", "ficam", "fiquem"}


def _fc():
    """A conferência (`qa.fala_cortada`), importada só quando precisa: importar o pacote `qa` registra a etapa (o gancho do
    pipeline não pode mexer no registro só por ler os pedidos)."""
    from motor.etapas.qa import fala_cortada
    return fala_cortada


def _sem_acento(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def _n(s) -> str:
    """Minúsculas, sem acento, só letras, dígitos e espaço."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _sem_acento(s)).split())


def _conteudo(palavra: str) -> bool:
    global _MULETAS_N
    if _MULETAS_N is None:
        _MULETAS_N = {_n(m) for m in MULETAS}
    w = _n(palavra)
    return len(w) >= 3 and w not in _MULETAS_N


def parecida(a: str, b: str) -> bool:
    """Palavra da transcrição x palavra do pedido: igual, prefixo comum de 5+ letras (plural, diminutivo) ou 75% parecida."""
    a, b = _n(a), _n(b)
    if not a or not b:
        return False
    if a == b:
        return True
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)):
        return True
    return min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= PARECIDA


# ------------------------------------------------------------------ 1. os pedidos que valem agora
def textos_que_valem(pedidos: list | None, inicial: str | None = None) -> list[str]:
    """Função pura: a lista de pedidos do projeto (projetos.dados["pedidos"] ou a lista viva) -> os textos que podem pedir uma
    emenda AGORA: os abertos e o mais novo não revogado (o da rodada atual: um pedido de texto livre vira "atendido" assim que a
    versão responde, antes de passar na conferência). Lista vazia: o pedido do formulário (`inicial`)."""
    vivos = [p for p in pedidos or [] if isinstance(p, dict) and p.get("estado") != "revogado" and str(p.get("texto") or "").strip()]
    if not vivos:
        return [str(inicial)] if str(inicial or "").strip() else []
    out = [str(p["texto"]) for p in vivos if p.get("estado") == "aberto"] + [str(vivos[-1]["texto"])]
    return [t for i, t in enumerate(out) if t not in out[:i]]


def textos_do_projeto(dados: dict | None) -> list[str]:
    """Os textos que valem, a partir de projetos.dados (a fonte de verdade: o gancho e a conferência leem daqui)."""
    d = dados or {}
    return textos_que_valem(d.get("pedidos") if isinstance(d.get("pedidos"), list) else [], (d.get("pedido") or {}).get("texto"))


# ------------------------------------------------------------------ 2. o que o dono mandou tirar
def _tokens(bruto: str) -> tuple[list[str], dict]:
    """Texto -> tokens (palavras sem acento, pontuação de frase e de oração) e {"qN": [palavras]} das aspas (cada trecho entre
    aspas vira um token "qN": "e" e vírgula dentro das aspas não dividem a oração). Locuções de verbo viram um token (§corta,
    §sobra, §mantem)."""
    # «é» (verbo ser) não é o «e» de ligar orações: o que vem depois dele é predicado, não objeto («o rapaziada é demais, tira»)
    baixo = _sem_acento(re.sub(r"(?<![\wÀ-ÿ])[éÉ](?![\wÀ-ÿ])", " §eh ", str(bruto or "")))
    aspas: dict = {}

    def troca(m):
        k = f"q{len(aspas)}"
        aspas[k] = _n(m.group(1)).split()
        return f" {k} "
    baixo = re.sub(r"[\"'“”‘’«»]([^\"'“”‘’«»]{1,80})[\"'“”‘’«»]", troca, baixo)
    brutos = re.findall(r"[a-z0-9§]+|[.;!?\n,]", baixo)
    toks, i = [], 0
    while i < len(brutos):
        for j in JUNTAS:
            if tuple(brutos[i:i + len(j)]) == j:
                toks.append(JUNTA_TOKEN[j[0]] if j[-1] != "sobrando" else "§sobra")
                i += len(j)
                break
        else:
            toks.append(brutos[i])
            i += 1
    return toks, aspas


def _tipo(tok: str, prox: str | None = None) -> str | None:
    """"corta", "mantem", "sem", "outro" ou None (não é verbo). `prox`: o token seguinte na oração (None = fim da oração)."""
    if tok in SAI:
        return "corta" if prox is None else None
    if tok in FICA:
        return "mantem" if prox is None else "outro"
    if tok in ("§corta", "§sobra"):
        return "corta"
    if tok == "§mantem":
        return "mantem"
    if tok == "sem":
        return "sem"
    if re.fullmatch(VERBO_CORTE, tok):
        return "corta"
    if re.fullmatch(VERBO_MANTER, tok):
        return "mantem"
    if re.fullmatch(VERBO_OUTRO, tok):
        return "outro"
    return None


def _objeto(trecho: list[str], aspas: dict) -> tuple[list[str], bool, bool]:
    """(palavras, explícito, só pronome) de um trecho de oração."""
    if "§eh" in trecho:                         # «X é Y»: o objeto é X (Y é predicado); sem X, o que vem depois («é o X que sai»)
        k = trecho.index("§eh")
        trecho = trecho[:k] if any(t not in FORA_DO_OBJETO and t not in MODAIS for t in trecho[:k]) else trecho[k + 1:]
        if "§eh" in trecho:
            trecho = trecho[:trecho.index("§eh")]
    qs = [w for t in trecho if t in aspas for w in aspas[t]]
    if qs:
        return qs[:MAX_OBJ], True, False
    ws = [t for t in trecho if t not in FORA_DO_OBJETO and t not in MODAIS and t not in NEGACAO and t not in PRONOMES
          and not t.startswith("§")]
    so_pronome = not ws and any(t in PRONOMES for t in trecho)
    return ws[:MAX_OBJ], bool(ws) and not any(_conteudo(w) for w in ws), so_pronome


def _intencoes(bruto: str) -> list[dict]:
    """As intenções de um pedido: [{"pol": "corta"|"mantem"|"nao_corta", "palavras", "explicito", "frase", "oracao", "verbo"}]."""
    toks, aspas = _tokens(bruto)
    frases: list[list[str]] = [[]]
    for t in toks:
        if t in ".;!?\n":
            frases.append([])
        else:
            frases[-1].append(t)
    out: list[dict] = []
    for fi, frase in enumerate(frases):
        oracoes: list[list[str]] = [[]]
        seps: list[str] = []
        for t in frase:
            if t == "," or t in CONJUNCOES:
                oracoes.append([])
                seps.append(t)
            else:
                oracoes[-1].append(t)
        ultimo_obj: list[str] | None = None
        correcao = False
        ora_ant: list[str] = []                 # a oração anterior (não vazia) e se ela teve intenção própria
        intencoes_ant, marca, atual = False, 0, []
        for oi, ora in enumerate(oracoes):
            if not ora:
                continue
            ora_ant, atual = atual, ora
            intencoes_ant, marca = len(out) > marca, len(out)
            if tuple(ora) in CORRECAO:
                correcao = True
                continue
            verbos = [(k, _tipo(t, ora[k + 1] if k + 1 < len(ora) else None)) for k, t in enumerate(ora)]
            verbos = [(k, tp) for k, tp in verbos if tp]
            if not verbos:
                ws, expl, _ = _objeto(ora, aspas)
                ant = next((x for x in reversed(out) if x["frase"] == fi and x["pol"] == "corta"), None)
                if ws and ant is not None and (correcao or len(ws) <= 2) and oi > 0 and (correcao or seps[oi - 1] in (",", "e")):
                    if correcao:                     # «tira o A, não, o B»: vale a última intenção
                        ant.update(palavras=ws, explicito=expl, corrigida=True)
                    else:                            # «corta o rapaziada e o né»
                        out.append({**ant, "palavras": ws, "explicito": expl, "oracao": oi})
                correcao = False
                continue
            correcao = False
            for n, (k, tp) in enumerate(verbos):
                if tp == "outro":
                    continue
                prox = ora[k + 1] if k + 1 < len(ora) else None
                if tp == "sem":
                    if prox is None or _tipo(prox, None) in ("corta", "mantem") or (re.search(r"(?:ar|er|ir)$", prox) and len(prox) >= 4):
                        continue                     # «sem cortar», «sem corte», «sem tapar»: não é corte
                    tp = "corta"
                neg = False
                q = k - 1
                while q >= 0 and ora[q] in MODAIS:
                    q -= 1
                if q >= 0 and (ora[q] in NEGACAO or ora[q] == "sem"):
                    neg = True
                fim = verbos[n + 1][0] if n + 1 < len(verbos) else len(ora)
                depois = ora[k + 1:fim]
                if depois and depois[0] in NEGACAO:          # «... tira o A não tira o B»: o "não" é da próxima
                    depois = depois[:0]
                elif any(t in NEGACAO for t in depois):
                    depois = depois[:next(i for i, t in enumerate(depois) if t in NEGACAO)]
                antes_do_verbo = ora[k] in ANTES_DO_VERBO or ora[k] in SAI or ora[k] in FICA
                ws, expl, pron = ([], False, False) if antes_do_verbo else _objeto(depois, aspas)
                if pron and ultimo_obj:
                    ws, expl = list(ultimo_obj), not any(_conteudo(w) for w in ultimo_obj)
                if not ws and not pron:
                    ini = verbos[n - 1][0] + 1 if n > 0 else 0
                    ws, expl, _ = _objeto([t for t in ora[ini:k] if t not in NEGACAO], aspas)
                if not ws and not pron and all(t in MODAIS or t == ora[k] for t in ora) and ora_ant and not intencoes_ant:
                    # oração só com o verbo («o rapaziada é demais, tira»; «não gostei do rapaziada, corta»): o objeto é o
                    # sujeito da oração anterior (depois do último outro verbo, antes do «é»), se ela não tinha intenção própria
                    outros = [i for i, t in enumerate(ora_ant) if _tipo(t, None) == "outro"]
                    ws, expl, _ = _objeto([t for t in ora_ant[(outros[-1] + 1 if outros else 0):] if t not in NEGACAO], aspas)
                if not ws:
                    continue
                pol = "mantem" if tp == "mantem" else ("nao_corta" if neg else "corta")
                out.append({"pol": pol, "palavras": ws, "explicito": expl, "frase": fi, "oracao": oi, "k": k,
                            "verbo": ora[k][:4], "sep": seps[oi - 1] if oi > 0 else None})
                if pol == "corta":
                    ultimo_obj = ws
    return out


def objetos_de_corte(textos: list[str]) -> list[dict]:
    """Função pura: textos dos pedidos do dono -> [{"palavras", "pedido", "aspas"}] do que ele mandou TIRAR.

    Lê por oração (vírgula, "mas", "e", "então"; e cada verbo dentro da oração): cada oração tem polaridade própria; o objeto
    vem depois do verbo, ou antes quando depois não há nada («o rapaziada pode sair», «não gostei do rapaziada, corta»);
    pronome («tira ele») retoma o último objeto. Verbos de corte: cortar, tirar, remover, apagar, pular, eliminar, excluir,
    "some com", "pode sair", "tá sobrando", e "sem X" (não "sem cortar", "sem corte", "sem tapar"). Negação logo antes do verbo
    (não, nunca, jamais, nem, sem; com "precisa", "pode"... no meio) e verbo de manter (manter, deixar, preservar, "não mexe")
    protegem o objeto. "pode deixar X" numa oração não anula o corte de outra. Autocorreção: «tira o A, não, o B» fica com B;
    «tira o A não tira o B» (o mesmo verbo negado logo depois, sem "mas") é ambígua e não vira corte nenhum. Palavra que o
    pedido manda tirar E proteger não vira corte. Na dúvida, NÃO é corte. "aspas": o objeto foi dito entre aspas ou é só
    muleta («corta o né»): aí a muleta pulada sozinha vale."""
    out = []
    for txt in textos or []:
        bruto = str(txt or "")
        its = _intencoes(bruto)
        ambiguas = set()
        for a, b in pairwise(its):
            if (a["pol"] == "corta" and b["pol"] == "nao_corta" and a["frase"] == b["frase"] and a["verbo"] == b["verbo"]
                    and b.get("sep") in (None, ",") and not a.get("corrigida")):
                ambiguas |= {id(a), id(b)}
        protegidas = {w for it in its if it["pol"] != "corta" for w in it["palavras"]}
        for it in its:
            if it["pol"] != "corta" or id(it) in ambiguas:
                continue
            ws = [w for w in it["palavras"] if w not in protegidas]
            if ws and any(_n(w) for w in ws):
                out.append({"palavras": ws, "pedido": bruto.strip(), "aspas": it["explicito"] or not any(_conteudo(w) for w in ws)})
    return out


def palavras_pedidas(objetos: list[dict], puladas: list[str]) -> dict | None:
    """Toda palavra de conteúdo pulada está num objeto de corte de UM mesmo pedido? -> esse objeto, ou None. Pulada só de muleta
    vale quando o dono pôs a muleta entre aspas ("sem o 'né'")."""
    conteudo = [w for w in puladas if _conteudo(w)]
    for ob in objetos:
        req = conteudo or ([w for w in puladas if _n(w) and _n(w) in ob["palavras"]] if ob.get("aspas") else [])
        if req and all(any(parecida(w, p) for p in ob["palavras"]) for w in req):
            return ob
    return None


# ------------------------------------------------------------------ 3. as emendas pedidas no EDL
def _meio(w) -> float:
    return (float(w[0]) + float(w[1])) / 2


def _ancora(pal: list, i0: int, alvo: str | None, ordem: list[int]) -> int:
    """Índice da palavra da transcrição que é a ponta da peça: a do `texto` (alvo) perto de i0, senão i0."""
    if alvo:
        for d in ordem:
            k = i0 + d
            if 0 <= k < len(pal) and parecida(pal[k][2], alvo) and (len(_n(alvo)) > 2 or _n(pal[k][2]) == _n(alvo)):
                return k
    return i0


def _texto_ponta(v: dict, ultima: bool) -> str | None:
    ws = _n(v.get("texto")).split()
    return (ws[-1] if ultima else ws[0]) if ws else None


def emenda_do_par(a: dict, b: dict, pal: list) -> dict | None:
    """Função pura: a e b consecutivas no filme, mesma fonte -> {"ia", "ib", "puladas", "vao"} (índices das palavras-âncora em
    `pal` e as palavras entre elas), ou None quando não há palavra pulada entre as duas peças."""
    if not pal or a["fonte"] != b["fonte"]:
        return None
    fim_a, s0_b = _fc().fim_na_fonte(a), float(b["s0"])
    if not float(a["s0"]) < s0_b or s0_b - fim_a > VAO_MAX_S + 2 * JANELA_S + 1.0:
        return None
    dentro_a = [k for k, w in enumerate(pal) if float(a["s0"]) - 0.05 <= _meio(w) <= fim_a]
    depois_b = [k for k, w in enumerate(pal) if _meio(w) >= s0_b]
    if not dentro_a or not depois_b:
        return None
    ia = _ancora(pal, dentro_a[-1], _texto_ponta(a, True), [0, 1, -1, -2, -3][: 2 + ANCORA_BUSCA])
    ib = _ancora(pal, depois_b[0], _texto_ponta(b, False), [0, -1, 1, 2, 3][: 2 + ANCORA_BUSCA])
    if ib - ia < 2 or float(pal[ia][0]) < float(a["s0"]) - 0.05:
        return None
    puladas = pal[ia + 1:ib]
    vao = float(pal[ib][0]) - float(pal[ia][1])
    if not 0 < vao <= VAO_MAX_S:
        return None
    return {"ia": ia, "ib": ib, "puladas": puladas, "vao": round(vao, 3)}


def _tiradas(puladas: list) -> str:
    return " ".join(str(w[2]).strip(".,;:!?…\"'") for w in puladas)


def achar_emendas(voz: list[dict], palavras: dict, objetos: list[dict]) -> list[dict]:
    """Função pura: peças de voz + {fonte: palavras da transcrição [[s, e, palavra, conf]]} + objetos de corte do dono ->
    [{"de", "para", "fonte", "ia", "ib", "puladas", "tiradas", "pedido"}] das emendas que o dono pediu."""
    if not objetos:
        return []
    pecas = sorted(voz or [], key=lambda v: float(v["t0"]))
    out = []
    for a, b in pairwise(pecas):
        if a.get("fonte") != b.get("fonte"):
            continue
        e = emenda_do_par(a, b, palavras.get(a["fonte"]) or [])
        if e is None:
            continue
        ob = palavras_pedidas(objetos, [str(w[2]) for w in e["puladas"]])
        if ob is None:
            continue
        out.append({"de": a["id"], "para": b["id"], "fonte": a["fonte"], **e, "tiradas": _tiradas(e["puladas"]), "pedido": ob["pedido"]})
    return out


# ------------------------------------------------------------------ 4. o ponto pelo áudio
def escolher_ponto(x: np.ndarray, sr: int, lo: float, hi: float, centro: float) -> float | None:
    """Função pura: o mínimo do envelope fino da conferência em [lo, hi] (tempos do arquivo); empate (até EMPATE_DB) fica com o
    mais perto de `centro` (a fronteira das palavras)."""
    if hi <= lo:
        return None
    ts, db = _fc().envelope_fino(x, sr, lo, hi)
    if len(db) == 0:
        return None
    m = float(db.min())
    cand = np.where(db <= m + EMPATE_DB)[0]
    k = cand[int(np.argmin(np.abs(ts[cand] - centro)))]
    return round(float(ts[k]), 3)


def janelas(pal: list, ia: int, ib: int) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """((lo, hi, centro) do fim, (lo, hi, centro) do começo) em tempo da fonte. O fim não come mais que FOLGA_MANTIDA_S da última
    palavra mantida (`pal[ia]`) e não entra mais que JANELA_S nem passa do meio da primeira tirada; o começo, espelhado: não
    começa depois de FOLGA_MANTIDA_S dentro da primeira palavra mantida (`pal[ib]`) nem antes do meio da última tirada."""
    wa, p1, pn, wb = pal[ia], pal[ia + 1], pal[ib - 1], pal[ib]
    fim = (float(wa[1]) - FOLGA_MANTIDA_S, min(_meio(p1), float(p1[0]) + JANELA_S), (float(wa[1]) + float(p1[0])) / 2)
    ini = (max(_meio(pn), float(pn[1]) - JANELA_S), float(wb[0]) + FOLGA_MANTIDA_S, (float(pn[1]) + float(wb[0])) / 2)
    return fim, ini


def pontos_da_emenda(x: np.ndarray, sr: int, pal: list, ia: int, ib: int, off: float = 0.0) -> tuple[float | None, float | None]:
    """(fim, começo) em tempo do ARQUIVO: o mínimo do envelope em cada janela (`janelas`). Se o ponto cai dentro da palavra
    mantida e o pedaço comido tem som (`qa.fala_cortada.conferir_pedaco`: não fica 12 dB abaixo da vizinhança), a folga vira zero
    (o ponto só pode ficar fora da palavra mantida); sem vale assim, None (a emenda é recusada)."""
    FC = _fc()
    (lo_a, hi_a, c_a), (lo_b, hi_b, c_b) = janelas(pal, ia, ib)
    borda_a, borda_b = float(pal[ia][1]) - off, float(pal[ib][0]) - off
    sa = escolher_ponto(x, sr, lo_a - off, hi_a - off, c_a - off)
    if sa is not None and sa < borda_a and FC.conferir_pedaco(x, sr, sa, borda_a)[0]:
        sa = escolher_ponto(x, sr, borda_a, hi_a - off, c_a - off)
    sb = escolher_ponto(x, sr, lo_b - off, hi_b - off, c_b - off)
    if sb is not None and sb > borda_b and FC.conferir_pedaco(x, sr, sb, borda_b)[0]:
        sb = escolher_ponto(x, sr, lo_b - off, borda_b, c_b - off)
    return sa, sb


def segmentos_sem_palavras(fontes, fid: str) -> list[tuple[float, float]]:
    """Trechos da transcrição da fonte sem tempo por palavra: `palavras_do_arquivo` inventa tempos uniformes ali, que não servem
    para corte fino (nenhuma emenda é marcada dentro deles)."""
    try:
        arq = pathlib.Path(fontes.audio(fid)).parent / "analise.json"
        segs = json.loads(arq.read_text(encoding="utf-8"))["transcricao"]["segmentos"]
    except Exception:  # noqa: BLE001 - sem análise não há palavra nenhuma (C.palavras devolve [])
        return []
    return [(float(s["s"]), float(s["e"])) for s in segs if not s.get("palavras") and s.get("texto")]


def _duracao_fontes(fontes, fids) -> float:
    import soundfile as sf
    total = 0.0
    for fid in fids:
        try:
            total += float(sf.info(str(fontes.audio(fid))).duration)
        except Exception:  # noqa: BLE001 - não dá para medir: conta como acima do teto
            return float("inf")
    return total


# ------------------------------------------------------------------ 5. marcar no EDL
def marcar(edl: dict, textos: list[str], fontes, cfg=None, *, teto_audio_s: float | None = None, avisar=None) -> dict:
    """Marca e aplica as emendas pedidas pelo dono em `edl` (NO LUGAR). `textos`: os pedidos do dono que valem agora
    (`textos_do_projeto`). `teto_audio_s`: soma máxima das fontes a ouvir (o gancho dentro da transação do worker).
    -> {"mudou", "marcadas", "recusadas": [{de, para, motivo}], "removidas", "tempo_s", "audio_s"}. Recusada = o dono pediu, mas o
    ponto não passa na régua da emenda (a versão segue e a conferência reprova como hoje). Exceção sobe para quem chama."""
    from motor.etapas.montagem import cortes as C
    t0 = time.time()
    origem = edl.setdefault("origem", {})
    havia = "cortes_pedidos" in origem
    velhas = origem.pop("cortes_pedidos", None)                 # o que o diretor (ou uma versão velha) escreveu não vale
    removidas = len(velhas) if isinstance(velhas, list) else int(havia)
    rel = {"mudou": bool(removidas), "marcadas": [], "recusadas": [], "removidas": removidas, "tempo_s": 0.0, "audio_s": 0.0}

    def fim(r):
        r["tempo_s"] = round(time.time() - t0, 2)
        return r
    objetos = objetos_de_corte(textos)
    voz = edl.get("voz") or []
    if not objetos or len(voz) < 2:
        return fim(rel)
    pals = {fid: C.palavras(fontes, fid) for fid in sorted({v["fonte"] for v in voz})}
    candidatas = achar_emendas(voz, pals, objetos)
    if not candidatas:
        return fim(rel)
    if avisar is not None:                      # a mesa só fala da emenda quando há emenda pedida neste filme
        try:
            avisar("Conferindo a emenda que você pediu")
        except Exception:  # noqa: BLE001, S110 - o aviso é conforto
            pass
    ja = C.ja_ajustado(edl)
    if teto_audio_s is not None:
        fids = {e["fonte"] for e in candidatas} if ja else {v["fonte"] for v in voz}
        rel["audio_s"] = round(_duracao_fontes(fontes, fids), 1)
        if rel["audio_s"] > teto_audio_s:
            rel["recusadas"] += [{"de": e["de"], "para": e["para"], "motivo": f"áudio somado das fontes ({rel['audio_s']:.0f} s) acima "
                                  f"do teto da marcação ({teto_audio_s:.0f} s)"} for e in candidatas]
            _avisar(origem, rel)
            return fim(rel)
    audios: dict = {}
    forcar: dict = {}
    escolhidas = []
    sr = _fc().SR_FALA
    for e in candidatas:
        fid = e["fonte"]
        pal = pals[fid]
        inventados = segmentos_sem_palavras(fontes, fid)
        envolvidas = pal[e["ia"]:e["ib"] + 1]
        if any(a - 1e-6 <= _meio(w) <= b + 1e-6 for w in envolvidas for a, b in inventados):
            rel["recusadas"].append({"de": e["de"], "para": e["para"], "motivo": "trecho sem tempo por palavra na transcrição (tempo inventado)"})
            continue
        if fid not in audios:
            from motor.etapas.montagem.comum import ler_audio
            x = ler_audio(fontes.audio(fid), sr=sr, cfg=cfg)
            audios[fid] = (x.mean(1) if x.ndim == 2 else x, float(fontes.offset(fid)))
        x, off = audios[fid]
        sa, sb = pontos_da_emenda(x, sr, pal, e["ia"], e["ib"], off)
        if sa is None or sb is None:
            rel["recusadas"].append({"de": e["de"], "para": e["para"], "motivo": "sem áudio da fonte (ou sem janela) em volta da emenda"})
            continue
        motivos, med = _fc().conferir_emenda(x, sr, sa, sb)
        s_fim, s_ini = round(sa + off, 3), round(sb + off, 3)
        if motivos:
            rel["recusadas"].append({"de": e["de"], "para": e["para"], "motivo": "; ".join(m for _, m in motivos), "medidas": med})
            continue
        if s_ini - s_fim < C.JUNTAR + 0.02:
            # a montagem juntaria as duas peças (pontas a menos de 0,30 s) e a palavra tirada voltaria
            rel["recusadas"].append({"de": e["de"], "para": e["para"], "motivo": f"vão de {s_ini - s_fim:.2f} s: curto demais para emendar sem juntar"})
            continue
        if (e["de"] in forcar and "s1" in forcar[e["de"]]) or (e["para"] in forcar and "s0" in forcar[e["para"]]):
            continue
        forcar.setdefault(e["de"], {})["s1"] = s_fim
        forcar.setdefault(e["para"], {})["s0"] = s_ini
        escolhidas.append({**e, "s_fim": s_fim, "s_inicio": s_ini, "medidas": med})
    if not escolhidas:
        _avisar(origem, rel)
        return fim(rel)
    antes = copy.deepcopy(edl)
    for v in edl["voz"]:
        if v["id"] in forcar and "s1" in forcar[v["id"]]:
            v["fade_fim"] = FADE_S
    try:
        aj = _so_as_pontas(edl, forcar) if ja else C.ajustar_edl(edl, fontes, cfg, forcar_marca=True, forcar=forcar)
    except Exception as ex:  # noqa: BLE001 - sem o ajuste, nada muda (a conferência julga como sempre)
        aj = {"estado": "falhou", "motivo": f"{type(ex).__name__}: {str(ex)[:160]}"}
    por_id = {v["id"]: v for v in edl.get("voz") or []}
    ordem = [v["id"] for v in sorted(edl.get("voz") or [], key=lambda v: float(v["t0"]))]
    marcas = []
    for e in escolhidas:
        a, b = por_id.get(e["de"]), por_id.get(e["para"])
        ok = (aj.get("estado") in ("ajustado", "sem_mudanca") and a is not None and b is not None
              and ordem.index(e["para"]) == ordem.index(e["de"]) + 1
              and abs(_fc().fim_na_fonte(a) - e["s_fim"]) <= TOL_S and abs(float(b["s0"]) - e["s_inicio"]) <= TOL_S)
        if not ok:
            rel["recusadas"].append({"de": e["de"], "para": e["para"], "motivo": f"o ajuste dos cortes não fechou ({aj.get('estado')}: "
                                     f"{str(aj.get('motivo') or '')[:120]})"})
            continue
        marcas.append({"de": e["de"], "para": e["para"], "fonte": e["fonte"], "s_fim": e["s_fim"], "s_inicio": e["s_inicio"],
                       "palavras": e["tiradas"], "pedido": e["pedido"],
                       "medidas": {"fim_db": e["medidas"]["fim"]["rel_db"], "inicio_db": e["medidas"]["inicio"]["rel_db"],
                                   "salto_piso_db": e["medidas"]["salto_piso_db"]}})
    if not marcas:                              # nada fechou: o EDL volta como veio (sem o fade e sem o ajuste)
        edl.clear()
        edl.update(antes)
        _avisar(edl.setdefault("origem", {}), rel)
        rel["mudou"] = bool(removidas)
        return fim(rel)
    try:
        from motor.etapas.conserto_local import _limpar_legenda
        _limpar_legenda(edl)                    # a legenda só mostra palavra dita (a palavra tirada sai)
    except Exception:  # noqa: BLE001, S110 - a legenda fica como a direção pôs; a legenda_x_fala confere
        pass
    edl["origem"]["cortes_pedidos"] = marcas
    rel["marcadas"] = marcas
    rel["mudou"] = True
    _avisar(edl["origem"], rel)
    return fim(rel)


def _so_as_pontas(edl: dict, forcar: dict) -> dict:
    """EDL que já passou pelo corte pelo som (marca `origem.cortes_audio`): só as pontas pedidas andam, pelo `aplicar` da
    montagem (recalcula t0/t1 e reacomoda as outras camadas), sem ouvir de novo as outras peças. A marca acompanha a lista nova."""
    from motor.etapas.montagem import cortes as C
    vz = sorted(copy.deepcopy(edl["voz"]), key=lambda v: float(v["t0"]))
    mexeu = False
    for v in vz:
        f = forcar.get(v["id"]) or {}
        v["_s0"], v["_s1"], v["_nota"], v["_mexeu"] = float(f.get("s0", v["s0"])), float(f.get("s1", v["s1"])), [], set()
        if abs(v["_s1"] - v["s1"]) > 1e-4:
            v["_mexeu"].add("fim")
        if abs(v["_s0"] - v["s0"]) > 1e-4:
            v["_mexeu"].add("inicio")
        mexeu = mexeu or bool(v["_mexeu"])
    if not mexeu:
        return {"estado": "sem_mudanca"}
    marca = dict((edl.get("origem") or {}).get("cortes_audio") or {})
    novo, _, _ = C.aplicar(edl, vz)
    edl.clear()
    edl.update(novo)
    edl.setdefault("origem", {})["cortes_audio"] = {**marca, "voz": C.hash_voz(edl["voz"])}
    return {"estado": "ajustado"}


def _avisar(origem: dict, rel: dict) -> None:
    """A emenda pedida que não deu para fazer vai em origem.avisos (o diretor lê na correção)."""
    novos = [f"emenda pedida pelo dono {r['de']} -> {r['para']} não aplicada: {r['motivo']}" for r in rel["recusadas"]]
    if novos:
        origem["avisos"] = list(origem.get("avisos") or []) + [a for a in novos if a not in (origem.get("avisos") or [])]


# ------------------------------------------------------------------ 6. a conferência confere a marca
def marcas_validas(edl: dict, voz: list[dict], palavras_de, textos_do_dono: list[str] | None) -> tuple[list[dict], list[dict]]:
    """Função pura (com `palavras_de(fonte) -> [[s, e, palavra, conf]] | None`): as marcas de `origem.cortes_pedidos` que valem ->
    (válidas, cada uma com "tiradas"; ignoradas, cada uma com "motivo"). `textos_do_dono`: os pedidos que valem agora, lidos pela
    CONFERÊNCIA da fonte de verdade (None = sem acesso: nenhuma marca vale). Vale = o `pedido` da marca é um desses textos; `de` e
    `para` existem e são consecutivas no filme, na fonte da marca; o fim real de `de` e o começo de `para` a até TOL_S dos tempos
    marcados e dentro das janelas das palavras (`janelas`); vão de até VAO_MAX_S; e as palavras puladas estão nesse pedido."""
    marcas = (edl.get("origem") or {}).get("cortes_pedidos")
    if not isinstance(marcas, list):
        return [], []
    pecas = sorted(voz or [], key=lambda v: float(v["t0"]))
    pos = {v["id"]: i for i, v in enumerate(pecas)}
    validas, ignoradas, usadas = [], [], set()
    dono = {_n(t): t for t in textos_do_dono or []}
    for m in marcas:
        if textos_do_dono is None:
            ok, texto = False, "a conferência não leu os pedidos do dono: sem prova de que ele pediu"
        else:
            ok, texto = _conferir_marca(m, pecas, pos, palavras_de, usadas, dono)
        if not ok:
            ignoradas.append({"de": str(m.get("de") if isinstance(m, dict) else "?"),
                              "para": str(m.get("para") if isinstance(m, dict) else "?"), "motivo": texto})
        else:
            usadas |= {(m["de"], "fim"), (m["para"], "inicio")}
            validas.append({**m, "tiradas": texto[0], "borda_fim": texto[1], "borda_inicio": texto[2]})
    return validas, ignoradas


def _conferir_marca(m, pecas: list[dict], pos: dict, palavras_de, usadas: set, dono: dict):
    """(True, (palavras tiradas, fim da última palavra mantida, começo da primeira mantida)) quando a marca vale; (False, por que
    não vale)."""
    if not isinstance(m, dict):
        return False, "marca sem formato"
    try:
        de, para, fonte = str(m["de"]), str(m["para"]), str(m["fonte"])
        s_fim, s_ini = float(m["s_fim"]), float(m["s_inicio"])
    except (KeyError, TypeError, ValueError):
        return False, "marca sem de/para/fonte/s_fim/s_inicio"
    pedido = dono.get(_n(m.get("pedido")))
    if pedido is None:
        return False, "o pedido da marca não é um pedido aberto (ou da rodada atual) do dono"
    if de not in pos or para not in pos:
        return False, "peça da marca não existe no EDL"
    if pos[para] != pos[de] + 1:
        return False, "as peças da marca não são consecutivas no filme"
    if (de, "fim") in usadas or (para, "inicio") in usadas:
        return False, "ponta marcada duas vezes"
    a, b = pecas[pos[de]], pecas[pos[para]]
    if a["fonte"] != fonte or b["fonte"] != fonte:
        return False, "fonte da marca não é a das peças"
    if abs(_fc().fim_na_fonte(a) - s_fim) > TOL_S or abs(float(b["s0"]) - s_ini) > TOL_S:
        return False, (f"tempos da marca ({s_fim:.3f}/{s_ini:.3f} s) não batem com as peças "
                       f"({_fc().fim_na_fonte(a):.3f}/{float(b['s0']):.3f} s)")
    if not 0 < s_ini - s_fim <= VAO_MAX_S + 2 * JANELA_S:
        return False, f"vão de {s_ini - s_fim:.2f} s na fonte (até {VAO_MAX_S:.0f} s)"
    pal = palavras_de(fonte)
    if not pal:
        return False, "sem transcrição da fonte para conferir as palavras tiradas"
    e = emenda_do_par(a, b, pal)
    if e is None:
        return False, "nenhuma palavra pulada entre as duas peças (pela transcrição da fonte)"
    (lo_a, hi_a, _), (lo_b, hi_b, _) = janelas(pal, e["ia"], e["ib"])
    if not lo_a - 0.002 <= s_fim <= hi_a + 0.002:
        return False, (f"o fim ({s_fim:.3f} s) sai da janela das palavras ({lo_a:.3f}-{hi_a:.3f} s): come a palavra mantida "
                       f"«{str(pal[e['ia']][2]).strip()}» ou deixa a tirada")
    if not lo_b - 0.002 <= s_ini <= hi_b + 0.002:
        return False, (f"o começo ({s_ini:.3f} s) sai da janela das palavras ({lo_b:.3f}-{hi_b:.3f} s): começa dentro da palavra "
                       f"mantida «{str(pal[e['ib']][2]).strip()}» ou deixa a tirada")
    if palavras_pedidas(objetos_de_corte([pedido]), [str(w[2]) for w in e["puladas"]]) is None:
        return False, "as palavras tiradas (" + _tiradas(e["puladas"])[:60] + ") não estão no pedido do dono"
    return True, (_tiradas(e["puladas"]), float(pal[e["ia"]][1]), float(pal[e["ib"]][0]))
