"""23/12: a fala do filme se entende do começo ao fim (`limpar`, chamada pelo resolvedor antes do corte no vale, só no filme de hoje).

O que o dono ouviu num filme real e o que cada regra faz, sempre com as palavras da transcrição e um ponto de corte medido no som:
- a fala começava no meio da oração («aquela ceia, temos aqui»): volta ao começo da frase (`_cabeca`);
- resmungo curto que nenhuma escuta entende, ou recomeço gaguejado sem conteúdo: sai (`_resmungo`);
- emenda de falas distantes que repete as palavras («que nós temos | Nós temos aqui»): a cauda da primeira é aparada (`_emenda`);
- frase que só repete o assunto antes da pergunta da piada: sai (`preparo_piada.encurtar`);
- a mesma frase dita de novo a poucos segundos: uma das duas sai (`_repetida`);
- depois do auge, trecho que só repete o que o filme já disse: aviso ao diretor; sem diretor (direção guardada), sai (`_ja_dito`).

Só sai o que é certo: a mesma pessoa medida, sinal claro e frase inteira dos dois lados do corte. Pista fraca vira aviso.
O filme que já existe não muda de fala: `do_filme` leva a régua e o que já tinha saído para o ajuste, a troca de música e a correção.

Nada disso corta palavra no meio, tira preço, número, nome do cliente, convite, piada ou palavra em que um grafismo está preso: na dúvida a
fala fica como estava e o aviso diz por quê. O que saiu fica em `origem.fala_limpa` (a conferência do reencaixe lê: não é fala perdida)."""
from __future__ import annotations

import copy
import difflib
import json
import re

from motor.etapas import audio_vales as AV
from motor.etapas import raiz_fala as RZ
from motor.etapas.catalogo import norm, tokens

PAUSA_FRASE_S = 0.45          # silêncio que separa uma frase da outra
VOLTA_MAX_S = 3.0             # até onde a fala volta atrás do começo da frase (fala corrida, sem contar as pausas)
RESMUNGO_MAX_S = 2.0
CONF_RESMUNGO = 0.35          # medido em 171 falas reais: frase curta e clara («serve pra quê?») vem com 0,45 a 0,6; abaixo disto não é fala
DIVERGE = 0.4                 # daqui para cima, as escutas ouviram coisas diferentes
EMENDA_PERTO_S = 1.0          # falas a até isto na mesma gravação são fala corrida: a repetição é de quem fala
REPETE_S = 15.0
REPETE_PALAVRAS = 4
JA_DITO_S = 2.5
JA_DITO_MAX_S = 10.0

_PEDE = RZ.PENDENTES - frozenset("e ou mas que se quando como porque pois isso isto tipo ja nos esta mesmo bem mais menos".split()) | frozenset("nunca jamais nossa".split())
_DE = frozenset("de do da dos das".split())
_TEMPO = frozenset("noite manha tarde madrugada dia segunda terca quarta quinta sexta sabado domingo hoje amanha agora repente novo volta fato verdade "
                   "nada vez qualquer graca licenca uma um".split())      # «de noite a festa começa», «de repente», «do nada»: a frase pode abrir assim
# palavras que também fecham frase («eu quero esse», «a loja é sua», «gosto muito», «acho que não»): sozinhas não provam que a frase foi cortada
_ADVERBIOS = frozenset("muito tao nao nunca jamais so ate".split())
_SOLTAS = frozenset("um uma uns umas essa esse esses essas este estes estas aquela aquele minha minhas meu meus sua suas seu seus nossa nosso nossas nossos me te lhe vos".split())
_DET = frozenset("a o as os um uma uns umas aquele aquela aqueles aquelas esse essa este esta seu sua seus suas nosso nossa".split())
_VERBOS = frozenset("e sao vai vao ta tao esta estao quer querem tem procura procuram gosta busca precisa".split())
# depois de «que», o que liga à frase de antes («que cai bem», «que nós temos»); nome ou adjetivo é exclamação («que corte bonito»)
_SEGUE_QUE = _VERBOS | frozenset("eu nos voce voces ele ela eles elas a o as os se me te lhe nao ja so nunca sempre tambem cai vem faz fica era foi vai deu da pode podem serve custa vale "
                                 "leva sai chega vende combina usa precisa estava tava teve tinha veio fazem ficam vem".split())
_SOBRAS = frozenset("tambem ne viu hein entendeu ta ok".split())
_ENTRADAS = frozenset("eu nos voce voces ele ela eles elas a e aqui hoje entao".split())
_COMECA = _ENTRADAS | _DET | _VERBOS | RZ.PENDENTES | frozenset("vem vamos bora leva olha pode agora ai la ali amanha chega venha passa pega traz".split())
_PEDE_OBJETO = frozenset("fazer comprar montar preparar servir ter botar colocar usar escolher dar levar pegar trazer encontrar".split())      # «vai fazer | aquela ceia»
_LIGA_ORACAO = frozenset("que e mas porque quando onde".split())
_SUJEITO = frozenset("eu nos voce voces ele ela eles elas a aqui".split())
_ARTIGOS = frozenset("a o as os um uma uns umas".split())
# antes de «que», verbo ou palavra que só fecha sentido com a oração («eu acho que nós temos», «é tudo que nós temos»)
_PEDE_ORACAO = re.compile(r"^(ach\w*|sei|sab\w*|diz\w*|diss\w*|digo|fal\w*|quer\w*|quis|esper\w*|pens\w*|vi|vej\w*|ve|viu|lembr\w*|te[mr]|tenho|tinha|garant\w*|apost\w*|parece\w*|e|foi|era|sao|"
                          r"claro|certeza|tudo|nada|isso|aquilo|unic\w*|melhor\w*|\w+(?:ei|ou|iu|ava|ando|endo|indo|amos|emos|imos|aram|eram|iram|ria|sse))$")
_INDICA = re.compile(r"\b(indic\w*|suger\w*|sugest\w*|recomend\w*|dicas?|procur\w*|querendo|buscando)\b")      # a cara de quem prepara o assunto
_CONVITE = re.compile(r"\b(vem|venha\w*|passa la|passe|corr[ae]|corram|aproveit\w+|esper\w+ (?:voce|vc|por)|te espero|garant\w+|chega (?:pra|para) ca|acess[ae]|lig(?:ue|a)|chama no|"
                      r"clica|clique|link|arroba|segue a|siga|compr[ae]|peca|pede|so encontra|feliz natal|abraco|lev[ae]m?|pode(?:m)? levar|prov[ae]m?|experiment[ae]m?|escolh[ae]m?|"
                      r"agend\w+|marque|visit[ae]m?|reserv[ae]|(?:nao|nem) perc?[da]\w*|ainda hoje|(?:precisam?|tem que|tem de) (?:ver|conhecer|provar|experimentar))\b")
_NUMERO = re.compile(r"\d|\b(reais|real|centavos?|por cento|metade|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|vinte|trinta|quarenta|cinquenta|cem|mil)\b")
# palavras de quem prepara o assunto, sem dizer nada dele («pra você que está querendo uma indicação»)
_PREPARO = re.compile(r"^(quer\w*|procur\w*|busc\w*|indic\w*|suger\w*|sugest\w*|dica|dicas|fal(?:ar|o|ou|ando|amos)|diz\w*|diss\w*|cont(?:ar|o|ando)|olh\w*|v(?:er|iu|endo)|mostr\w*|"
                      r"sab\w*|ach(?:ar|o|ou|ando)|pens\w*|gost\w*|precis\w*|lev(?:ar|o|a|ando)|pod\w*|dev\w*|iria|irei|vou|vai|vamos|ter|tem|tenho|temos|tendo|ta|esta\w*|fica\w*|faz\w*|gente|pessoal|galera|"
                      r"cara|coisa\w*|negocio\w*|opc\w*|hoje|agora|tudo|ainda|assim|outr[ao]s?|aquel[ea]s?|mesm[ao]|bem|bom|boa|muito|voces?)$")


def _t(w) -> str:
    return "".join(tokens(str(w[2] if isinstance(w, (list, tuple)) else w)))


def _fecha(w) -> bool:
    return bool(re.search(r"[.!?…][\"'”»]*$", str(w[2]).strip()))


def _virgula(w) -> bool:
    return bool(re.search(r"[,;:]$", str(w[2]).strip()))


def _achar(alvo: list[str], ts: list[str]) -> int | None:
    n = len(alvo)
    return next((k for k in range(len(ts) - n + 1) if ts[k:k + n] == alvo), None) if n else None


def _frase(ws) -> str:
    return " ".join(str(w[2]).strip() for w in ws)


# ------------------------------------------------------------------ o começo da frase
def pede_continuacao(antes, w, prox=None) -> str:
    """A fala que começa em `w`, logo depois de `antes` na gravação, começa no meio da oração? "certa": artigo, preposição, posse ou negação ficaram para
    trás («fazer aquela | ceia»); "pista": a primeira palavra costuma ligar à de antes («do mercado», «que cai bem»), mas também abre frase («que corte
    bonito», «de noite a festa começa»): só serve de aviso; "": não. `prox`: a palavra depois de `w`, quando quem chama sabe."""
    if _fecha(antes) or float(w[0]) - float(antes[1]) >= PAUSA_FRASE_S:
        return ""
    a, b, c = _t(antes), _t(w), _t(prox) if prox is not None else None
    if b == "que":
        return "" if a in ("e", "mas", "entao", "ai") or (c is not None and c not in _SEGUE_QUE) else "pista"
    if _virgula(antes):
        return ""
    if b in _DE:
        return "" if c in _TEMPO else "pista"
    if a == "que":
        return "certa" if b in _VERBOS else ""
    if a in _ADVERBIOS:
        return "certa" if a in ("nao", "nunca", "jamais") and b in _VERBOS else "" if b in _COMECA else "pista"
    if a in _SOLTAS:
        return "" if b in _COMECA else "certa"
    if a in _PEDE:
        return "certa"
    if a in _PEDE_OBJETO and b in _DET - {"a", "o", "as", "os"}:
        return "certa"
    return "pista" if b in _DET and len(a) >= 4 and a not in ("lugar", "mulher", "qualquer", "sabor", "favor") and a.endswith(("ar", "er", "ir")) else ""


def comeco_da_frase(pal: list, ws: int, pode=lambda j: True) -> int | None:
    """O índice da palavra em que a frase de `ws` começa, até `VOLTA_MAX_S` de fala antes dela; None = não há começo claro. `pode(j)`: a palavra j
    pode entrar na peça (mesma pessoa, ainda não usada no filme)?"""
    fala, serve = 0.0, None
    for j in range(ws - 1, -1, -1):
        if not pode(j):
            return serve
        fala += min(float(pal[j + 1][0]) - float(pal[j][0]), min(0.6, float(pal[j][1]) - float(pal[j][0])) + 0.3)      # a palavra esticada por cima da pausa não conta a pausa
        if fala > VOLTA_MAX_S:
            return serve
        b = _t(pal[j])
        if b in ("pra", "para") and j + 1 < len(pal) and _t(pal[j + 1]) in ("voce", "voces", "quem"):
            return j
        if j == 0:
            return 0
        antes = pal[j - 1]
        if b == "que" or (b in _DE and not _fecha(antes)):
            continue
        if serve is None and b in (_DET | _ENTRADAS) - {"e"} and _t(antes) not in RZ.PENDENTES and not pede_continuacao(antes, pal[j]):
            serve = j                                         # sem pausa nem ponto por perto: pelo menos o nome inteiro («o corte de fora»)
        if _fecha(antes) or ((_virgula(antes) or float(pal[j][0]) - float(antes[1]) >= PAUSA_FRASE_S) and _t(antes) not in RZ.PENDENTES):
            return j
    return serve


# palavra de ligação que ninguém repete para dar força (ao contrário de «muito muito», «vem vem», «oferta, oferta»)
_GAGA = frozenset("algum alguns alguma algumas para pra pro com que porque quando como essa esse essas esses esta este nosso minha meu seu sua "
                  "do da dos das no na nos nas".split())
GAGA_VAO_S = 0.6
# medido em 8.572 pares de palavras de gravações reais: a mesma palavra fica em 1,6 a 2,9 (metade abaixo de 2,2); de 100 pares diferentes, 1 fica abaixo de 2,1
SOM_IGUAL, SOM_IGUAL_ESCRITO = 2.05, 2.5      # só no som (a pista é fraca) e quando as duas escutas escreveram a palavra duas vezes


def distancia_do_som(a, b) -> float | None:
    """O quanto dois trechos de fala (16 kHz) soam diferentes: os coeficientes do timbre alinhados no tempo, sem o nível nem a voz de quem fala."""
    import numpy as np
    from scipy.fft import dct
    from motor.etapas.falante import fbank
    fa, fb = fbank(np.asarray(a)), fbank(np.asarray(b))
    if min(len(fa), len(fb)) < 8 or max(len(fa), len(fb)) > 200:
        return None

    def timbre(f):
        c = dct(f, axis=1, norm="ortho")[:, 1:14]
        return (c - c.mean(0)) / (c.std(0) + 1e-6)
    A, B = timbre(fa), timbre(fb)
    D = np.sqrt(((A[:, None] - B[None]) ** 2).sum(2))
    n, m = D.shape
    C = np.full((n + 1, m + 1), np.inf)
    C[0, 0] = 0.0
    for i in range(n):
        for j in range(m):
            C[i + 1, j + 1] = D[i, j] + min(C[i, j], C[i, j + 1], C[i + 1, j])
    return float(C[n, m] / (n + m))


def tropeco(ts: list[str]) -> list[str] | None:
    """O recomeço de quem se atrapalhou («é uma é», «eu a eu»): o verbo ou o pronome volta logo depois de um artigo que ficou sem nome. -> as palavras depois
    dele, ou None. «Um a um», «uma por uma», «ou é ou não é», «é sua é nossa» são jeito de falar."""
    for k in range(len(ts) - 2):
        if ts[k] == ts[k + 2] and ts[k] in ("e", "eu") and ts[k + 1] in _ARTIGOS and not (ts[k + 3:] and ts[k + 3].startswith("outr")):
            return ts[k + 3:]
    return None


def gagueja(ts: list[str]) -> bool:
    return tropeco(ts) is not None


def do_filme(edl_ant: dict | None) -> dict:
    """O que o ajuste, a troca de música e a correção com a fala travada levam do filme de antes para `_resolver_uma`: a fala dele fica igual.
    `fala_hoje`: ele já nasceu com esta limpeza (`origem.fala_regua`)? `fala_antes`: só sai de novo o que já tinha saído nele.
    `fala_regua` 2: as pontas das falas também foram acertadas pela gravação (`palavras_dela`, `assentar`, `rabo`), e o ajuste as acerta igual."""
    o = (edl_ant or {}).get("origem") or {} if isinstance(edl_ant, dict) else {}
    return {"sem_diretor": bool(o.get("sem_diretor")), "fala": {"fala_hoje": bool(o.get("fala_regua")), "fala_antes": {**(o.get("fala_limpa") or {}), **({"pontas": True} if (o.get("fala_regua") or 0) >= 2 else {})}}}


# ------------------------------------------------------------------ o ponto de corte
def ponto(r, cid: str, i: int, lado: str) -> tuple[float, bool] | None:
    """Onde cortar entre as palavras `i` e `i + 1` da gravação (tempo da fonte): o fim da peça que acaba em `i` ou o começo da que abre em `i + 1`.
    -> (tempo, é vale) ou None. A pausa que passa na régua da conferência vem antes; na fala corrida vale o fundo entre as duas palavras
    (`fala_cortada.vale_entre_palavras`), que a conferência mede de novo no som."""
    pal = r.pal(cid)
    if i < 0 or i + 1 >= len(pal):
        return (max(0.0, float(pal[0][0]) - 0.06), False) if i < 0 else (float(pal[-1][1]) + 0.09, False)
    fim, ini = float(pal[i][1]), float(pal[i + 1][0])
    ev = r._env(r.fonte_de(cid, fim)) if r.ouvido is not None else None
    if ev is None:
        if ini - fim < 0.12:
            return None
        return (fim + min(0.09, (ini - fim) / 2), False) if lado == "fim" else (ini - min(0.06, (ini - fim) / 2), False)
    from motor.etapas.qa import fala_cortada as FC
    env, off = ev[0], ev[1]
    lo, hi = min(fim, ini) - off, max(fim, ini) - off
    if lado == "fim":
        s = AV._procurar(lambda t: AV.fim_passa(env, t, pal, off)[0], fim - off, lo - AV.PALAVRA_DENTRO, hi + AV.PALAVRA_DENTRO, "fim")
    else:
        s = AV._procurar(lambda t: not AV._dentro_de_palavra(pal, t + off) and AV.inicio_passa(env, t)[0], ini - off, lo, hi + AV.PALAVRA_DENTRO, "inicio")
    if s is not None:
        return round(s + off, 4), False
    a, b = max(0, int((lo - 0.05) / AV.PASSO)), min(len(env["db"]) - 1, int((hi + 0.05) / AV.PASSO) + 1)
    if b <= a:
        return None
    s = round(min(range(a, b + 1), key=lambda k: float(env["db"][k])) * AV.PASSO, 2)
    if not FC.vale_entre_palavras(env, s) or AV._dentro_de_palavra(pal, s + off):
        return None
    if lado == "fim" and FC.reguas_do_fim({"id": "-"}, s + off, AV.medir_corte(env, s), pal, AV.OUVIDA_NO_MIX, None)[0]:
        return None
    return round(s + off, 4), True


def engolida(rf: dict, w) -> bool:
    """O artigo que se perdeu na vogal da palavra em que o corte caiu (`preparo_piada`): soa junto dela e não é palavra da fala."""
    return any(abs(float(w[0]) - a) < 1e-3 and abs(float(w[1]) - b) < 1e-3 for a, b in rf.get("engole") or [])


def sem_buracos(rf: dict) -> list:
    return [w for w in rf["palavras"] if not engolida(rf, w) and not any(a < (float(w[0]) + float(w[1])) / 2 < b for a, b in rf.get("buracos") or [])]


class _Limpeza:
    def __init__(self, r, resolvidas: dict):
        self.r, self.res = r, resolvidas
        self.blocos = {b["id"]: b for b in r.d["blocos"]}
        self.tirados: list[dict] = []
        self.sem_cabeca: list[dict] = []
        self.voltas: list[dict] = []
        self.trava = getattr(r, "fala_antes", None)           # a limpeza do filme de antes: a fala dele não muda mais (None: filme livre)
        self.pontas = self.trava is None or bool(self.trava.get("pontas"))      # as pontas dependem só da gravação: o filme que nasceu com elas as refaz iguais
        self.antes = {b: self._ditas(b) for b in self.blocos}
        self.antes_fala = {ch: [_t(w) for w in rf["palavras"]] for ch, rf in resolvidas.items()}
        self.obrigatorio = [ts for o in ((r._dono_disse or [{}])[0] or {}).get("obrigatorio") or [] if (ts := tokens(str(o)))]
        try:
            from motor.etapas.qa import legenda_palavras as LP
            # os nomes da casa trazem pedaços de sigla («e», «t»): sozinhos eles protegeriam qualquer frase
            self.nomes = {n for n in LP.nomes_do_projeto(vocabulario=r.voc, extra=[str((r.perfil or {}).get("nome") or "")]) if len(n) >= 3}
        except Exception:  # noqa: BLE001 - sem a lista de nomes valem as outras guardas
            self.nomes = set()

    # --- leitura
    def _ditas(self, bid) -> list[str]:
        return [_t(w) for ch, rf in self.res.items() if ch[0] == bid for w in rf["palavras"] if _t(w)]

    def ordem(self) -> list:
        return [(b["id"], k) for b in self.r.d["blocos"] for k in range(len(b.get("falas") or [])) if (b["id"], k) in self.res]

    def voz(self, cid: str, i: int):
        w = self.r.pal(cid)[i]
        m = (float(w[0]) + float(w[1])) / 2
        fora = ((self.r.an[self.r.clipe[cid]["arquivo"]].get("transcricao") or {}).get("ouvido") or {}).get("fora") or []
        if any(float(a) <= m <= float(b) for a, b in fora):
            return "fora"
        return next((f.get("voz") for f in self.r.clipe[cid].get("falas") or [] if f["t0"] - 0.05 <= m <= f["t1"] + 0.05), None)

    def mesma_pessoa(self, cida, i: int, cidb, j: int) -> bool | None:
        """As duas palavras são da mesma pessoa? None: ninguém mediu a voz (e não é o mesmo falante da mesma gravação)."""
        a, b = self.voz(cida, i), self.voz(cidb, j)
        if a is not None or b is not None:
            return a == b and a != "fora" if a is not None and b is not None else None
        quem = [next((f.get("falante") for f in self.r.clipe[c].get("falas") or [] if f["t0"] - 0.05 <= float(self.r.pal(c)[k][0]) + 0.05 <= f["t1"] + 0.05), None)
                for c, k in ((cida, i), (cidb, j))]
        return True if cida == cidb and quem[0] == quem[1] else None

    def _marcado(self, lista: str, cid: str, a: float, b: float) -> bool:
        """O trecho [a, b] da gravação está em `lista` da limpeza do filme de antes?"""
        fid = self.r.fonte_de(cid, a)
        return any(x.get("fonte") == fid and min(b, float(x["s1"])) - max(a, float(x["s0"])) > 0.5 * max(b - a, 0.01) for x in (self.trava or {}).get(lista) or [])

    def ja_saiu(self, ch, idx: list[int]) -> bool:
        pal = self.r.pal(self.res[ch]["clipe"])
        return self._marcado("tirados", self.res[ch]["clipe"], float(pal[idx[0]][0]), float(pal[idx[-1]][1]))

    def efeito_na_fala(self, ch) -> bool:
        """Um efeito, chip ou elemento entra nesta fala (`sobre`)? A imagem de apoio não conta: ela sai junto (`soltar_imagens`)."""
        ids = {self.res[ch]["id"], self.blocos[ch[0]]["falas"][ch[1]]["id"]}
        if any(c[0] == ch[0] and c != ch and self.res[c]["id"] in ids for c in self.ordem()):
            return False                                      # a mesma fala continua no bloco por outro trecho
        return any(isinstance(x, dict) and x.get("sobre") in ids for k, v in self.blocos[ch[0]].items() if k not in ("falas", "cobertura") and isinstance(v, list) for x in v)

    def fica(self, rf: dict) -> list[int]:
        """Índices das palavras da gravação que a fala leva."""
        pal, cur = self.r.pal(rf["clipe"]), rf.get("buracos") or []
        return [i for i in range(rf["i0"], rf["i1"] + 1) if not engolida(rf, pal[i]) and not any(a < (float(pal[i][0]) + float(pal[i][1])) / 2 < b for a, b in cur)]

    def tempos(self) -> dict:
        """{(chave, índice): segundos desde o começo do filme}, pela soma do que cada fala dura (basta para medir a distância entre duas frases)."""
        out, t = {}, 0.0
        for ch in self.ordem():
            rf = self.res[ch]
            pal = self.r.pal(rf["clipe"])
            for a, b in rf["pecas"]:
                out.update({(ch, i): t + max(0.0, float(pal[i][0]) - a) for i in self.fica(rf) if a <= (float(pal[i][0]) + float(pal[i][1])) / 2 < b})
                t += b - a
            t += 0.1
        return out

    def importa(self, ch, idx: list[int], *, cobertura: bool = True, coisa: bool = False, textos: bool = True) -> str:
        """Por que estas palavras não podem sair ("" = podem): número, nome do cliente ou do projeto, convite, item obrigatório, coisa que se vê
        (`coisa`) ou palavra em que a direção prendeu um grafismo e que não é dita em outro ponto do bloco. `cobertura`, `textos`: a imagem e o texto
        de tela presos também seguram."""
        if self.trava is not None:
            return "" if self.ja_saiu(ch, idx) else "a fala deste filme já está decidida"
        rf, bloco = self.res[ch], self.blocos[ch[0]]
        ws = [self.r.pal(rf["clipe"])[i] for i in idx]
        ts, txt = [_t(w) for w in ws], norm(_frase(ws))
        from motor import marca as MARCA
        from motor.apoio_externo import regras as RG
        if _NUMERO.search(txt):
            return "tem número"
        if any(MARCA.eh_destaque(str(w[2]), self.r.perfil or {}) or _t(w) in self.nomes for w in ws):
            return "tem o nome do cliente ou de alguém do projeto"
        if _CONVITE.search(txt):
            return "é convite"
        if any(_achar(o, ts) is not None for o in self.obrigatorio):
            return "o pedido exige"
        if coisa and any(RG.coisa_concreta(str(w[2])) for w in ws):
            return "nomeia o que se vende ou se vê"
        resto = [_t(self.r.pal(self.res[c]["clipe"])[i]) for c in self.ordem() if c[0] == ch[0] for i in self.fica(self.res[c]) if c != ch or i not in set(idx)]
        for na, tipo in self._presas(bloco):
            alvo = [x for x in tokens(na)]
            if (cobertura or tipo != "cobertura") and (textos or tipo != "texto_tela") and _achar(alvo, ts) is not None and _achar(alvo, resto) is None:
                return f"«{na}» segura um grafismo"
        return ""

    @staticmethod
    def _presas(b: dict) -> list[tuple[str, str]]:
        out = []

        def varrer(x, tipo):
            if isinstance(x, dict):
                na = x.get("na_palavra")
                if isinstance(na, str) and na.strip():
                    out.append((na, tipo))
                elif isinstance(na, dict):
                    out.extend((str(v), tipo) for v in na.values() if v)
                for v in x.values():
                    varrer(v, tipo)
            elif isinstance(x, list):
                for v in x:
                    varrer(v, tipo)
        for k, v in b.items():
            if k == "na_palavra":
                varrer({"na_palavra": v}, k)
            elif k != "falas":
                varrer(v, k)
        return out

    def da_piada(self, ch) -> set[int]:
        """As palavras da pergunta e da resposta (o texto que sai da boca e o que cala a música): o ritmo da piada não se mexe."""
        b, rf = self.blocos[ch[0]], self.res[ch]
        cala = [x.get("palavra") for x in (self.r.d.get("trilha") or {}).get("cala") or [] if isinstance(x, dict) and x.get("bloco") == ch[0]]
        alvos = [e.get("texto") for e in b.get("efeitos") or [] if e.get("tipo") == "texto_objeto"] + cala
        fs = self.fica(rf)
        ts, out = [_t(self.r.pal(rf["clipe"])[i]) for i in fs], set()
        for a in alvos:
            alvo = tokens(str(a or ""))
            out |= {fs[k + m] for k in range(len(ts) - len(alvo) + 1) if alvo and ts[k:k + len(alvo)] == alvo for m in range(len(alvo))}
        if (self.r.fala[rf["fala"]["id"]][1].get("funcao") or "") == "piada":
            out |= set(fs) if len(fs) <= 8 else set()
        return out

    # --- mudanças
    def desinchar(self, cid: str, i0: int, i1: int) -> None:
        """A transcrição às vezes estica a palavra por cima do silêncio («você» com 1 s), e a pausa do trecho recuperado ficava no filme: a palavra
        volta ao pedaço em que há voz (na cópia do resolvedor) e o aperto de pausa de sempre corta o resto."""
        pal = self.r.pal(cid)
        ev = self.r._env(self.r.fonte_de(cid, float(pal[i0][0]))) if self.r.ouvido is not None else None
        if ev is None:
            return
        db, lim, off, novas = ev[0]["db"], ev[0]["limiar"], ev[1], list(pal)
        for i in range(i0, i1):
            a, b = int((float(pal[i][0]) - off) / AV.PASSO), int((float(pal[i][1]) - off) / AV.PASSO)
            if b - a < 30:
                continue
            soa, partes = [k for k in range(max(0, a), min(b, len(db))) if db[k] > lim], []
            for k in soa:
                if partes and k - partes[-1][1] <= 20:
                    partes[-1][1] = k
                else:
                    partes.append([k, k])
            partes = [p for p in partes if p[1] - p[0] >= 3]
            if partes:
                x, y = max(partes, key=lambda p: p[1] - p[0])
                novas[i] = [max(float(pal[i][0]), round(x * AV.PASSO + off, 3)), min(float(pal[i][1]), round((y + 1) * AV.PASSO + off, 3)), *pal[i][2:]]
        self.r._pal[cid] = novas

    def refazer(self, ch, ws: int, we: int, *, ini=None, fim=None) -> None:
        """A fala com outras palavras nas pontas, pelos mesmos passos do resolvedor; `ini`/`fim`: a ponta já medida ((tempo, é vale))."""
        velho = self.res[ch]
        fd = self.blocos[ch[0]]["falas"][ch[1]]
        c = self.r.clipe[velho["clipe"]]
        rf = self.r._recortar({**fd, "corrigir": velho.get("corrigir")}, c, velho["fala"], self.r.pal(c["id"]), ws, we)
        rf["id"] = velho["id"]
        for k in ("fala_usada", "firmes", "vales", "engole"):
            if k in velho:
                rf[k] = velho[k]
        firmes, vales = dict(rf.get("firmes") or {}), set(rf.get("vales") or ())
        for lado, p in (("s0", ini), ("s1", fim)):
            if p is not None:
                firmes[lado] = p[0]
                vales |= {("inicio" if lado == "s0" else "fim", p[0])} if p[1] else set()
        rf["firmes"], rf["vales"] = firmes, vales
        ps = rf["pecas"]
        if "s0" in firmes:
            ps[0] = (firmes["s0"], ps[0][1])
        if "s1" in firmes:
            ps[-1] = (ps[-1][0], firmes["s1"])
        for a, b in velho.get("buracos") or []:
            self._furar(rf, a, b)
        rf["s0"], rf["s1"] = rf["pecas"][0][0], rf["pecas"][-1][1]
        self.res[ch] = rf

    @staticmethod
    def _furar(rf: dict, a: float, b: float) -> None:
        novas = []
        for x, y in rf["pecas"]:
            novas += [(x, y)] if y <= a or x >= b else [(p, q) for p, q in ((x, a), (b, y)) if q - p > 0.05]
        rf["pecas"] = novas
        rf["coladas"] = [[None, None, None] for _ in novas]
        rf["buracos"] = [*(rf.get("buracos") or []), (a, b)]
        rf["palavras"] = sem_buracos(rf)

    def anotar(self, regra: str, ch, ws: list, aviso: str) -> None:
        rf = self.res.get(ch) or self._saiu
        self.tirados.append({"regra": regra, "bloco": ch[0], "fala": rf["id"], "fonte": self.r.fonte_de(rf["clipe"], float(ws[0][0])), "s0": round(float(ws[0][0]), 3),
                             "s1": round(float(ws[-1][1]), 3), "texto": _frase(ws)[:160]})
        self.r.avisos.append(aviso)

    def tirar_fala(self, ch, regra: str, porque: str) -> None:
        self._saiu = self.res.pop(ch)
        ws = self._saiu["palavras"]
        self.anotar(regra, ch, ws, f"fala {self._saiu['id']}: «{_frase(ws)[:90]}» saiu do filme ({porque})")

    def tirar(self, ch, idx: list[int], regra: str, porque: str, pontos: tuple | None = None) -> bool:
        """Tira as palavras `idx` (seguidas) da fala, se houver ponto de corte dos dois lados (`pontos`: os que quem chama já mediu). -> saíram?"""
        rf = self.res[ch]
        cid, pal, fs = rf["clipe"], self.r.pal(rf["clipe"]), self.fica(rf)
        ws = [pal[i] for i in idx]
        if set(fs) <= set(idx):
            if not self.pode_sair(ch) or (self.trava is None and self.efeito_na_fala(ch)):
                return False
            self.tirar_fala(ch, regra, porque)
            return True
        antes, depois = idx[0] == fs[0], idx[-1] == fs[-1]
        fim, ini = pontos or (None if antes else ponto(self.r, cid, idx[0] - 1, "fim"), None if depois else ponto(self.r, cid, idx[-1], "inicio"))
        if (not antes and fim is None) or (not depois and ini is None):
            return False
        if antes:
            self.refazer(ch, idx[-1] + 1, rf["i1"], ini=ini)
        elif depois:
            self.refazer(ch, rf["i0"], idx[0] - 1, fim=fim)
        else:
            if ini[0] - fim[0] < 0.1:
                return False
            rf["firmes"] = dict(rf.get("firmes") or {})
            rf["vales"] = set(rf.get("vales") or ()) | ({("fim", fim[0])} if fim[1] else set()) | ({("inicio", ini[0])} if ini[1] else set())
            self._furar(rf, fim[0], ini[0])
        self.anotar(regra, ch, ws, f"fala {rf['id']}: «{_frase(ws)[:90]}» saiu do filme ({porque})")
        return True

    def pode_sair(self, ch) -> bool:
        """A fala inteira pode sair? Nunca a primeira, as duas últimas, nem a única do bloco."""
        o = self.ordem()
        return ch in o[1:-2] and sum(c[0] == ch[0] for c in o) > 1

    # --- as regras
    def cabeca(self) -> None:
        for ch in self.ordem():
            rf = self.res[ch]
            cid, pal, ws = rf["clipe"], self.r.pal(rf["clipe"]), rf["i0"]
            forca = pede_continuacao(pal[ws - 1], pal[ws], pal[ws + 1] if ws + 1 < len(pal) else None) if ws else ""
            if not forca or self.voz(cid, ws - 1) != self.voz(cid, ws):
                continue
            if self.trava is not None and not any(self._marcado(x, cid, float(pal[ws][0]), float(pal[ws][1])) for x in ("voltas", "sem_cabeca")):
                continue                                      # o filme de antes começava aqui, e foi assim que ficou
            usadas = {i for c, o in self.res.items() if c != ch and o["clipe"] == cid for i in self.fica(o)}
            o = self.ordem()
            k = o.index(ch)
            if k and self.res[o[k - 1]]["clipe"] == cid and ws - 1 in usadas and self.res[o[k - 1]]["i1"] == ws - 1:
                continue                                      # a fala de antes, no filme, é a que diz o começo
            if forca == "pista":                              # «que», «de»: pode ser o começo de verdade; quem dirige é que sabe
                self.r.avisos.append(f"fala {rf['id']}: parece começar no meio da frase («{_t(pal[ws - 1])} | {_frase(rf['palavras'][:4])}»): confira o `de`")
                continue
            j = comeco_da_frase(pal, ws, lambda i, u=usadas, q=self.voz(cid, ws), c=cid: i not in u and self.voz(c, i) == q)
            dito = _frase(rf["palavras"][:4])
            if j is None:
                self.sem_cabeca.append({"fala": rf["id"], "fonte": self.r.fonte_de(cid, float(pal[ws][0])), "s": round(float(pal[ws][0]), 3), "texto": dito,
                                        "s0": round(float(pal[ws][0]), 3), "s1": round(float(pal[ws][1]), 3)})
                self.r.avisos.append(f"fala {rf['id']}: começa no meio da frase («{_t(pal[ws - 1])} | {dito}») e o começo dela não cabe (é longo, é de outra pessoa ou já está "
                                     "no filme): comece antes (`de`) ou troque o trecho")
                continue
            self.voltas.append({"fala": rf["id"], "fonte": self.r.fonte_de(cid, float(pal[ws][0])), "s0": round(float(pal[ws][0]), 3), "s1": round(float(pal[ws][1]), 3)})
            self.desinchar(cid, j, ws)
            self.refazer(ch, j, rf["i1"])
            self.r.avisos.append(f"fala {rf['id']}: começava no meio da frase; voltou ao começo dela: «{_frase(pal[j:ws])[:80]}»")

    def palavras_dela(self) -> None:
        """O trecho da gravação entra com 0,3 s de folga de cada lado, e a palavra da frase vizinha vinha junto («bola. Ó, aqui...», «quê? O molho»): com
        o texto da fala achado inteiro nas palavras, ela fica só com as dela. A ponta que a direção escreveu (`de`, `ate`) não muda."""
        if not self.pontas:
            return
        for ch in self.ordem():
            rf, fd = self.res[ch], self.blocos[ch[0]]["falas"][ch[1]]
            pal, alvo = self.r.pal(rf["clipe"]), tokens(str(rf["fala"].get("texto") or ""))
            idx = [i for i in range(rf["i0"], rf["i1"] + 1) if _t(pal[i])]
            if len(alvo) < 3 or rf.get("buracos") or rf.get("firmes"):
                continue
            ts, n = [_t(pal[i]) for i in idx], min(4, len(alvo))
            a, b = _achar(alvo[:n], ts), _achar(alvo[-n:][::-1], ts[::-1])
            ws = rf["i0"] if fd.get("de") or a is None or a > 3 else idx[a]
            we = rf["i1"] if fd.get("ate") or b is None or b > 3 else idx[len(ts) - 1 - b]
            if (ws, we) != (rf["i0"], rf["i1"]) and we > ws:
                self.refazer(ch, ws, we)

    def _pouso(self, ch) -> tuple[int, int]:
        """(primeira, última) palavra que a fala leva depois do corte na pausa, que estende a ponta colada até a pausa mais perto: a mesma conta, sem mexer."""
        r, rf = self.r, self.res[ch]
        pal, ws, we = r.pal(rf["clipe"]), rf["i0"], rf["i1"]
        usos = [(float(r.pal(o["clipe"])[o["i0"]][0]), float(r.pal(o["clipe"])[o["i1"]][1])) for c, o in self.res.items() if c != ch and o["clipe"] == rf["clipe"]]
        depois, antes = [a for a, _ in usos if a > float(pal[we][1]) - 1e-6], [b for _, b in usos if b < float(pal[ws][0]) + 1e-6]
        fixos = {*(rf.get("firmes") or {}).values(), *(x for q in rf.get("buracos") or [] for x in q)}
        guarda = {k: copy.deepcopy(r.__dict__.get(k)) for k in ("_vales", "_raiz_perdeu", "_fala_no_vale")}
        try:
            r._fala_no_vale, r._raiz_perdeu = rf["id"], set()
            pecas = r._no_vale(rf["clipe"], rf["pecas"], pal, ws, we, teto=min(depois) if depois else None, piso=max(antes) if antes else None, fixos=fixos)[0]
        finally:
            r.__dict__.update(guarda)
        dentro = [i for i, w in enumerate(pal) if pecas[0][0] <= (float(w[0]) + float(w[1])) / 2 < pecas[-1][1]]
        return min([ws, *dentro]), max([we, *dentro])

    def assentar(self) -> None:
        """Sem pausa antes da palavra pedida, o corte volta até a pausa e traz palavras que ninguém pediu. Quando elas abrem no meio da frase («aquela |
        ceia de Natal temos aqui o doce»), a fala começa no vale antes da palavra pedida ou, sem vale, no começo da frase. Nos outros casos as palavras
        que vêm junto passam a contar para as regras seguintes: era por elas que o tropeço («é uma, é...») escapava."""
        if not self.pontas or self.r.ouvido is None:
            return
        for ch in self.ordem():
            rf = self.res[ch]
            cid, pal, ws, we = rf["clipe"], self.r.pal(rf["clipe"]), rf["i0"], rf["i1"]
            if not ws or "s0" in (rf.get("firmes") or {}):
                continue
            j = self._pouso(ch)[0]
            if j == ws:
                continue
            meio = j and not _fecha(pal[j - 1]) and float(pal[j][0]) - float(pal[j - 1][1]) < PAUSA_FRASE_S and self.voz(cid, j - 1) == self.voz(cid, j)
            pede = meio and pede_continuacao(pal[j - 1], pal[j], pal[j + 1])
            if not pede and not _fecha(pal[ws - 1]):          # quem fecha a frase antes de `ws` é resto da vizinha, e não vem junto
                self.refazer(ch, j, we)
                continue
            p = ponto(self.r, cid, ws - 1, "inicio")
            if p is not None:
                self.refazer(ch, ws, we, ini=p)
                continue
            if not pede:
                self.refazer(ch, j, we)
                continue
            usadas = {i for c, o in self.res.items() if c != ch and o["clipe"] == cid for i in self.fica(o)}
            k = comeco_da_frase(pal, j, lambda i, u=usadas, q=self.voz(cid, ws), c=cid: i not in u and self.voz(c, i) == q)
            if k is not None:
                self.desinchar(cid, k, ws)
                self.refazer(ch, k, we)
                self.r.avisos.append(f"fala {rf['id']}: sem pausa antes dela, a fala voltou ao começo da frase: «{_frase(pal[k:ws])[:80]}»")

    def rabo(self) -> None:
        """A fala que acaba num recomeço largado («um molho do lado, fazer bonito. molho...», «é, uma»): volta à última frase inteira, com corte medido."""
        from motor.apoio_externo import regras as RG
        if not self.pontas or self.r.ouvido is None:
            return
        o = self.ordem()
        for n, ch in enumerate(o):
            rf = self.res[ch]
            cid, pal, fs = rf["clipe"], self.r.pal(rf["clipe"]), self.fica(rf)
            prox = self.res[o[n + 1]] if n + 1 < len(o) else None
            segue = prox and prox["clipe"] == cid and prox["i0"] == rf["i1"] + 1 and float(pal[prox["i0"]][0]) - float(pal[rf["i1"]][1]) < PAUSA_FRASE_S
            if segue or len(fs) < 5 or "s1" in (rf.get("firmes") or {}) or set(fs[-6:]) & self.da_piada(ch):
                continue
            fim = self._pouso(ch)[1]
            fs += range(fs[-1] + 1, fim + 1)
            ts = [_t(pal[i]) for i in fs]
            larga = bool(re.search(r"(\.\.\.|…)$", str(pal[fs[-1]][2]).strip())) and ts[-1] in ts[-13:-1]
            if ts[-2:] == ["muito", "mais"] or not larga and (RZ.fecha_sentido(pal[fs[-1]][2]) or _fecha(pal[fs[-1]])):
                continue
            sobra = pal[fs[-1]] if fs[-1] == rf["i1"] + 1 and _fecha(pal[rf["i1"]]) else None
            for k in range(len(fs) - 2, max(2, len(fs) - 9), -1):
                w = pal[fs[k]]
                if not (_fecha(w) or _virgula(w)) or re.search(r"(\.\.\.|…)$", str(w[2]).strip()) or not RZ.fecha_sentido(w[2]):
                    continue
                fora = [i for i in fs[k + 1:] if i <= rf["i1"]]
                p = ponto(self.r, cid, fs[k], "fim")
                # «queijo, manteiga da terra, camisa e»: a lista sem fim ainda vende. Sem o recomeço marcado, só sai ligação e palavra já dita
                novo = any(_t(pal[i]) not in ts[:fs.index(i)] and (RG.coisa_concreta(str(pal[i][2])) or not (larga or _t(pal[i]) in RZ.PENDENTES | _VERBOS | _SOBRAS)) for i in fora)
                if p is None or novo or (fora and self.importa(ch, fora, cobertura=False)):
                    continue
                self.refazer(ch, rf["i0"], fs[k], fim=p)
                self.anotar("rabo", ch, [pal[i] for i in fs[k + 1:]], f"fala {rf['id']}: «{_frase([pal[i] for i in fs[k + 1:]])[:90]}» saiu do filme (a frase recomeçava e não acabava)")
                break
            else:
                if sobra is not None:                         # sem pausa nenhuma até ali, o som é o fim da palavra pedida: só a legenda não a escreve
                    rf["engole"] = [*(rf.get("engole") or []), (float(sobra[0]), float(sobra[1]))]

    def gaguejo(self) -> None:
        """A palavra de ligação dita duas vezes seguidas («procurando algumas... algumas maçãs») fica uma vez. Só a palavra que ninguém repete para
        dar força (_GAGA). O segundo ouvido escreve a repetida uma vez só e o som continua com as duas: ali a pista está na troca que ele anotou."""
        for ch in self.ordem():
            rf = self.res[ch]
            cid, pal, piada = rf["clipe"], self.r.pal(rf["clipe"]), self.da_piada(ch)
            fs = self.fica(rf)
            for i in fs[1:-1]:                                # a ponta da fala não: ali quem manda é o começo e o fim da frase
                if i + 1 not in fs or _t(pal[i]) not in _GAGA or i in piada or re.search(r"[?!]$|(?<!\.)\.$", str(pal[i][2]).strip()):      # «quando? quando quiser»
                    continue
                if self.trava is not None and not self.ja_saiu(ch, [i]) and not any(
                        x.get("regra") == "gagueira" and -0.05 <= float(x["s0"]) - float(pal[i][1]) <= GAGA_VAO_S for x in self.trava.get("tirados") or []):
                    continue
                if _t(pal[i + 1]) == _t(pal[i]) and float(pal[i + 1][0]) - float(pal[i][1]) <= GAGA_VAO_S:
                    if self._mesmo_som(cid, pal[i], pal[i + 1], SOM_IGUAL_ESCRITO) is not False and self.tirar(ch, [i], "gagueira", "a palavra foi dita duas vezes seguidas"):
                        break
                elif self._gagueira_escondida(ch, i):
                    break

    def _gagueira_escondida(self, ch, i: int) -> bool:
        """A segunda vez da palavra `i` está no som, embaixo do começo da palavra seguinte: sai a segunda, de silêncio a silêncio. O texto já está certo."""
        rf = self.res[ch]
        cid, pal = rf["clipe"], self.r.pal(rf["clipe"])
        trocas = ((self.r.an[self.r.clipe[cid]["arquivo"]].get("transcricao") or {}).get("ouvido") or {}).get("trocas") or []
        for t in trocas:
            de, para, s = tokens(str(t.get("de") or "")), tokens(str(t.get("para") or "")), float(t["s"])
            if not de or de[0] != _t(pal[i]) or de[0] in para[:1] or not -0.05 <= s - float(pal[i][1]) <= GAGA_VAO_S or float(pal[i + 1][0]) < s - 0.05:
                continue
            fim, ini = ponto(self.r, cid, i, "fim"), self._volta_do_som(cid, s, float(pal[i][1]) - float(pal[i][0]))
            if fim is None or ini is None or not 0.12 <= ini - fim[0] <= 1.2 or self._mesmo_som(cid, pal[i], (s, ini), SOM_IGUAL) is not True:
                continue
            # as palavras corrigidas dividiram entre si o tempo da troca inteira, com a repetida dentro: elas se apertam no que sobra depois dela
            t0, e = float(pal[i + 1][0]), float(t.get("e") or pal[i + 1][1])
            n = next((k for k in range(i + 1, len(pal)) if float(pal[k][1]) >= e - 0.02), i + 1)
            e = float(pal[n][1])
            if (e - ini - 0.03) < 0.1 * (n - i) or e - t0 <= 0:
                continue
            anda = lambda x, a=t0, z=e, b=max(t0, ini + 0.03): round(z - (z - float(x)) * (z - b) / (z - a), 3)      # noqa: E731
            for velha in [list(w) for w in pal[i + 1:n + 1]]:
                copias = [x for x in (*pal[i + 1:n + 1], *rf["palavras"]) if x[0] == velha[0] and x[1] == velha[1] and x[2] == velha[2]]
                for x in {id(x): x for x in copias}.values():      # a fala pode levar cópias
                    x[0], x[1] = anda(velha[0]), anda(velha[1])
            rf["firmes"] = dict(rf.get("firmes") or {})
            rf["vales"] = set(rf.get("vales") or ()) | ({("fim", fim[0])} if fim[1] else set()) | {("inicio", ini)}
            self._furar(rf, fim[0], ini)
            self.anotar("gagueira", ch, [[s, ini, pal[i][2]]], f"fala {rf['id']}: «{pal[i][2]}» foi dita duas vezes seguidas; ficou uma")
            return True
        return False

    def _mesmo_som(self, cid: str, a, b, teto: float) -> bool | None:
        """Os dois trechos (tempo da fonte) soam como a mesma palavra? None: sem som para comparar. A transcrição também dobra palavra que foi dita uma vez
        só, e aí o que vem depois é o começo da palavra seguinte."""
        fid = self.r.fonte_de(cid, float(a[0]))
        ev, audio = self.r._env(fid) if self.r.ouvido is not None else None, getattr(self.r.ouvido, "audio", None)
        x = audio(ev[2]) if ev is not None and audio is not None else None
        if x is None:
            return None
        def pedaco(p, mais=0.0):
            return x[max(0, int((float(p[0]) - ev[1]) * AV.SR)):max(0, int((float(p[1]) + mais - ev[1]) * AV.SR))]
        # a ponta da segunda vez é estimada, e 20 ms mudavam a resposta: vale a melhor de três (de 451 pares diferentes, 2 ficam abaixo de 2,05)
        ds = [d for m in (0.0, -0.02, 0.02) if (d := distancia_do_som(pedaco(a), pedaco(b, m))) is not None]
        return min(ds) <= teto if ds else None

    def _volta_do_som(self, cid: str, s: float, dur: float) -> float | None:
        """O primeiro silêncio depois da palavra que começa em `s` e dura perto de `dur` (tempo da fonte). Sem som para medir, None."""
        ev = self.r._env(self.r.fonte_de(cid, s)) if self.r.ouvido is not None else None
        if ev is None:
            return None
        from motor.etapas.qa import fala_cortada as FC
        env, off = ev[0], ev[1]
        db = env["db"]
        a, b = int((s + 0.45 * dur - off) / AV.PASSO), min(len(db) - 1, int((s + 1.3 * dur + 0.1 - off) / AV.PASSO))
        vales = [k for k in range(max(0, a), b) if FC.vale_entre_palavras(env, k * AV.PASSO)]
        if not vales:
            return None
        fundo = [vales[0]]
        while fundo[-1] + 1 in vales:
            fundo.append(fundo[-1] + 1)
        k = min(fundo, key=lambda k: float(db[k]))
        k = next((q for q in (k - 2, k - 1) if q in fundo), k)              # um respiro antes: a consoante seca da palavra seguinte fica inteira
        return round(k * AV.PASSO + off, 4)

    def resmungo(self) -> None:
        for ch in self.ordem():
            rf = self.res[ch]
            ws, fs = rf["palavras"], self.fica(rf)
            if len(ws) < 2 or float(ws[-1][1]) - float(ws[0][0]) > RESMUNGO_MAX_S or not self.pode_sair(ch) or self.da_piada(ch):
                continue
            if self.trava is not None and not self.ja_saiu(ch, fs):
                continue
            confs = [float(w[3]) for w in ws if len(w) > 3 and w[3] is not None]
            resto = tropeco([_t(w) for w in ws])
            motivo = ("quem fala se atrapalhou e a frase não diz nada" if resto is not None else
                      "a transcrição não entendeu a frase" if confs and sum(confs) / len(confs) < CONF_RESMUNGO else
                      "as duas escutas ouviram coisas diferentes" if self._divergem(rf) else "")
            if not motivo:
                continue
            segura = self.importa(ch, fs, coisa=True, cobertura=False)
            if not segura and self.trava is None:
                # «é a é a melhor da cidade»: depois do tropeço a frase recomeça e se completa
                segura = ("a frase se completa depois do tropeço" if resto and (len(resto) > 4 or resto[0] in _DET or set(resto) & (_VERBOS - {"e"})) else
                          "um efeito do bloco entra nela" if self.efeito_na_fala(ch) else "")
            if segura:
                self.r.avisos.append(f"fala {rf['id']}: «{_frase(ws)[:60]}» é difícil de entender ({motivo}) e ficou porque {segura}: ouça ou troque o trecho")
                continue
            self.tirar_fala(ch, "resmungo", motivo)

    def _divergem(self, rf: dict) -> bool:
        """O segundo ouvido trocou boa parte das palavras e a escuta às cegas ouviu outra coisa, ou ele nem achou o trecho parecido com a transcrição?
        A troca que ninguém conferiu não conta: na maior parte das vezes ela é a correção certa."""
        ouv = (self.r.an[self.r.clipe[rf["clipe"]]["arquivo"]].get("transcricao") or {}).get("ouvido") or {}
        a, b = float(rf["palavras"][0][0]), float(rf["palavras"][-1][1])
        n = sum(max(len(tokens(str(t.get("de") or ""))), len(tokens(str(t.get("para") or "")))) for t in ouv.get("trocas") or []
                if t.get("cega") in ("outra", "nada") and a - 0.1 <= float(t["s"]) < b)
        outra = any(a - 0.3 <= float(d["s"]) < b and len(tokens(str(d.get("de") or ""))) >= 3 and "número" not in str(d.get("motivo") or "") for d in ouv.get("duvidas") or [])
        return outra or (len(rf["palavras"]) >= 3 and n >= DIVERGE * len(rf["palavras"]) and n >= 2)

    def emenda(self) -> None:
        o = self.ordem()
        for ca, cb in zip(o, o[1:]):
            ra, rb = self.res.get(ca), self.res.get(cb)
            if not ra or not rb:
                continue
            pa, pb = self.r.pal(ra["clipe"]), self.r.pal(rb["clipe"])
            if ra["clipe"] == rb["clipe"] and abs(float(pb[rb["i0"]][0]) - float(pa[ra["i1"]][1])) <= EMENDA_PERTO_S:
                continue
            fa, fb = self.fica(ra), self.fica(rb)
            n = next((n for n in (4, 3, 2) if len(fa) > n and len(fb) > n and [_t(pa[i]) for i in fa[-n:]] == [_t(pb[i]) for i in fb[:n]]), 0)
            if not n:
                continue
            dito = _frase([pb[i] for i in fb[:n]])
            mesma = self.mesma_pessoa(ra["clipe"], fa[-1], rb["clipe"], fb[0])
            if mesma is False or str(pa[fa[-1]][2]).strip().endswith("?"):
                continue                                      # pergunta e resposta, ou outra pessoa retomando: é conversa, não tropeço
            corta, resta = self._oracao_solta(pa, fa, n)
            if mesma and corta:
                if resta and not set(corta) & self.da_piada(ca) and not self.importa(ca, corta, cobertura=False) \
                        and self.tirar(ca, corta, "emenda", "a fala seguinte começa com as mesmas palavras"):
                    continue
                corta = fb[:n]                                # «eu acho que nós temos | nós temos o doce»: a segunda segue de onde a primeira parou
                if len(fb) - n >= 2 and not _fecha(pa[fa[-1]]) and not set(corta) & self.da_piada(cb) and not self.importa(cb, corta, cobertura=False) \
                        and self.tirar(cb, corta, "emenda", "a fala anterior acaba com as mesmas palavras"):
                    continue
            self.r.avisos.append(f"emenda {ra['id']} | {rb['id']}: as duas dizem «{dito}» e tirar uma delas quebraria a frase ou não tem corte limpo: se for a mesma pessoa repetindo, termine a primeira antes (`ate`)")

    @staticmethod
    def _oracao_solta(pa: list, fa: list[int], n: int) -> tuple[list[int], bool]:
        """A repetição no fim da fala é uma oração pendurada («... mineiro | que nós temos»), com a ligação e quem fala? -> (as palavras dela, o que fica
        antes é frase inteira?). «Conhecer | essa clínica», «gosta | de doce de leite» são o complemento do verbo: ([], False), ninguém mexe."""
        ts = [_t(pa[i]) for i in fa]
        ini = len(fa) - n
        k = next((k for k in (ini, ini - 1, ini - 2) if 0 <= k < len(ts) - 1 and ts[k] in _LIGA_ORACAO and ts[k + 1] in _SUJEITO), None)
        if k is None:
            return [], False
        # «esse é o preço | que você paga»: depois de «é» a oração é a frase, não um enfeite dela
        liga = any(re.sub(r"\W", "", str(pa[i][2]).lower()) in ("é", "são", "foi", "era", "eram") for i in fa[max(0, k - 3):k])
        return fa[k:], k >= 3 and not liga and RZ.fecha_sentido(ts[k - 1]) and not _PEDE_ORACAO.match(ts[k - 1])

    def preparo(self) -> None:
        from motor.etapas import preparo_piada
        preparo_piada.encurtar(self)

    def repetida(self) -> None:
        for _ in range(6):                                    # cada volta mexe numa frase; mais que isto a direção é que precisa de outra
            if not self._uma_repetida():
                return

    def _uma_repetida(self) -> bool:
        """Acha UMA frase dita duas vezes e tira uma delas (ou avisa). -> achou?"""
        from motor.apoio_externo import regras as RG
        from motor.etapas.elementos import filme_que_vende
        tempo, o = self.tempos(), self.ordem()
        linha = [(ch, i, _t(self.r.pal(self.res[ch]["clipe"])[i])) for ch in o for i in self.fica(self.res[ch])]
        linha = [x for x in linha if x[2]]
        ditos = self.__dict__.setdefault("_ja_avisei", set())
        for q in range(len(linha)):
            for p in range(max(0, q - 90), q - REPETE_PALAVRAS + 1):
                if linha[p][2] != linha[q][2] or (p and q and linha[p - 1][2] == linha[q - 1][2] and linha[p - 1][0] == linha[p][0] and linha[q - 1][0] == linha[q][0]):
                    continue
                if tempo.get(linha[q][:2], 0.0) - tempo.get(linha[p][:2], 0.0) > REPETE_S:
                    continue
                n = 0
                while q + n < len(linha) and p + n < q and linha[p + n][2] == linha[q + n][2] and linha[p + n][0] == linha[p][0] and linha[q + n][0] == linha[q][0]:
                    n += 1
                a, b = [x[1] for x in linha[p:p + n]], [x[1] for x in linha[q:q + n]]
                ca, cb = linha[p][0], linha[q][0]
                cida, cidb = self.res[ca]["clipe"], self.res[cb]["clipe"]
                ws = [self.r.pal(cidb)[i] for i in b]
                if n < REPETE_PALAVRAS or len(RG.radicais(_frase(ws))) < 2 or (ca, a[0], cb, b[0]) in ditos:
                    continue
                mesma = self.mesma_pessoa(cida, a[0], cidb, b[0])
                if mesma is False:
                    continue                                  # duas pessoas dizendo a mesma frase
                if self.blocos[ca[0]].get("funcao") == "gancho" and ca[0] != cb[0] and cida == cidb and a == b:
                    continue                                  # o gancho mostra de propósito um pedaço da fala do corpo
                ditos.add((ca, a[0], cb, b[0]))
                # no discurso e no depoimento a frase que volta é refrão, e dentro da mesma fala o diretor a escolheu inteira: ali é só aviso
                if mesma and ca != cb and filme_que_vende(self.r.d) and \
                        (self._tirar_frase(cb, b, "já foi dito pouco antes") or self._tirar_frase(ca, a, "é dito de novo logo depois")):
                    return True
                self.r.avisos.append(f"fala {self.res[cb]['id']}: «{_frase(ws)[:70]}» é dito duas vezes em poucos segundos: se não for de propósito nem de outra pessoa, use de/ate para ficar com uma só")
                return True
        return False

    def _tirar_frase(self, ch, idx: list[int], porque: str) -> bool:
        """Tira a frase inteira, nunca um pedaço: os dois lados são fim ou começo de frase («você vai encontrar o | melhor» não é)."""
        rf = self.res[ch]
        pal, fs = self.r.pal(rf["clipe"]), self.fica(rf)
        a, b = fs.index(idx[0]), fs.index(idx[-1])
        fecha = _fecha(pal[fs[b]]) or _virgula(pal[fs[b]]) or b == len(fs) - 1 or float(pal[fs[b] + 1][0]) - float(pal[fs[b]][1]) >= 0.15
        while b + 1 < len(fs) and _t(pal[fs[b + 1]]) in _SOBRAS:        # «...na loja também»: a sobra não fica solta
            b, fecha = b + 1, True
        abre = a == 0 or _fecha(pal[fs[a - 1]]) or float(pal[fs[a]][0]) - float(pal[fs[a - 1]][1]) >= 0.15 or _t(pal[fs[a]]) in _ENTRADAS
        idx = fs[a:b + 1]
        if not abre or not fecha or not RZ.fecha_sentido(pal[idx[-1]][2]) or (a and not RZ.fecha_sentido(pal[fs[a - 1]][2])):
            return False
        if idx != list(range(idx[0], idx[-1] + 1)) or set(idx) & self.da_piada(ch) or self.importa(ch, idx, coisa=False):
            return False
        return self.tirar(ch, idx, "repetida", porque)

    def ja_dito(self) -> None:
        """Depois do auge, o trecho entre duas pausas que não traz produto, número, nome nem assunto novo."""
        from motor.apoio_externo import regras as RG
        o = self.ordem()
        bs = [b["id"] for b in self.r.d["blocos"]]
        auge = next((k for k, b in enumerate(self.r.d["blocos"]) if b.get("funcao") == "climax"), None)
        if auge is None:
            return
        ouvidas: list = []
        achados: dict = {}
        for ch in o:
            rf = self.res[ch]
            pal, fs = self.r.pal(rf["clipe"]), self.fica(rf)
            if bs.index(ch[0]) > auge and ch in o[:-2]:
                for a, b in rf["pecas"]:
                    idx = [i for i in fs if a <= (float(pal[i][0]) + float(pal[i][1])) / 2 < b]
                    rad = RG.radicais(_frase([pal[i] for i in idx]))
                    novo = [x for x in rad if not _PREPARO.match(x) and not any(RG.mesma_coisa(frozenset((x,)), y) for y in ouvidas)]
                    if idx and rad and not novo and not self.importa(ch, idx, cobertura=False) and not set(idx) & self.da_piada(ch):
                        achados.setdefault(ch, []).append(idx)
            ouvidas.append(RG.radicais(_frase([pal[i] for i in fs])))
        total = 0.0
        for ch, partes in achados.items():
            pal = self.r.pal(self.res[ch]["clipe"])
            grupos: list = []
            for idx in partes:
                if grupos and grupos[-1][-1] + 1 == idx[0]:
                    grupos[-1] += idx
                else:
                    grupos.append(list(idx))
            for idx in grupos:
                dur = float(pal[idx[-1]][1]) - float(pal[idx[0]][0])
                fs = self.fica(self.res[ch])
                depois = fs[fs.index(idx[-1]) + 1:]
                if dur < JA_DITO_S or total + dur > JA_DITO_MAX_S or (depois and pede_continuacao(pal[idx[-1]], pal[depois[0]])):
                    continue
                txt = f"«{_frase([pal[i] for i in idx])[:110]}»"
                # sem diretor só sai o que tem cara de preparo («pra você que está querendo indicação de»); o resto vira aviso
                if (self.trava is not None or (self.r.sem_diretor and _INDICA.search(norm(txt)))) and self.tirar(ch, idx, "ja_dito", "depois do auge, só repete o que o filme já disse"):
                    total += dur
                    continue
                self.r.avisos.append(f"fala {self.res[ch]['id']} (bloco {ch[0]}): {txt} repete o que já foi dito ({f'{dur:.1f}'.replace('.', ',')} s depois do auge "
                                     "sem nada novo): use de/ate para pular ou troque o trecho")

    def encostar(self) -> None:
        """O bloco seguinte abre com a continuação da mesma gravação: a fala de antes, que acaba sem pausa, vai até a palavra em que a outra começa. Sem
        isto o fim dela ficava colado, e a régua do portão recuava até a pausa anterior por cima da fala inteira (era a resposta da piada)."""
        o = self.ordem()
        for ca, cb in zip(o, o[1:]):
            ra, rb = self.res[ca], self.res[cb]
            cid, pal, i, j = ra["clipe"], self.r.pal(ra["clipe"]), ra["i1"], rb["i0"]
            if ca[0] == cb[0] or cid != rb["clipe"] or not i < j or float(pal[j][0]) - float(pal[i][1]) > RZ.ESTENDER_MAX_S or "s1" in (ra.get("firmes") or {}):
                continue
            aqui = ponto(self.r, cid, i, "fim")
            if self.r.ouvido is None or (aqui and not aqui[1]) or self.voz(cid, i) != self.voz(cid, j - 1):
                continue
            fim, ini = ponto(self.r, cid, j - 1, "fim"), ponto(self.r, cid, j - 1, "inicio")
            if fim and ini:
                self.refazer(ca, ra["i0"], j - 1, fim=fim)
                self.refazer(cb, j, rb["i1"], ini=ini)

    @staticmethod
    def _quase(alvo: list[str], ts: list[str]) -> bool:
        """`alvo` está em `ts`, ao pé da letra ou quase («a picanha», «as picanhas»)? «Então segura sogra» e «molho segura sogra» não são a mesma."""
        n = len(alvo)
        return any(difflib.SequenceMatcher(None, " ".join(alvo), " ".join(ts[k:k + n])).ratio() >= 0.85 for k in range(len(ts) - n + 1))

    def reancorar(self) -> None:
        """A imagem, o texto ou o efeito escrito para uma fala (`sobre`) com a palavra que é dita em outra do mesmo bloco («batatinha do lado», «então
        segura sogra») passa para a fala que a diz: presa à vizinha, ela entrava segundos antes da palavra."""
        if not self.pontas:
            return
        d = None
        for bid, b in self.blocos.items():
            chs = [c for c in self.ordem() if c[0] == bid]
            ids = {c: {self.res[c]["id"], b["falas"][c[1]]["id"]} for c in chs}
            for campo, v in b.items():
                for k, x in enumerate(v if isinstance(v, list) and campo != "falas" else []):
                    alvo = tokens(x["na_palavra"]) if isinstance(x, dict) and isinstance(x.get("na_palavra"), str) and x.get("sobre") else []
                    dela = [c for c in chs if alvo and x["sobre"] in ids[c]]
                    diz = [c for c in chs if alvo and _achar(alvo, [_t(w) for w in self.res[c]["palavras"]]) is not None]
                    if not dela or not diz or set(dela) & set(diz) or any(self._quase(alvo, self.antes_fala.get(c, [])) for c in dela):
                        continue                              # a fala dela dizia, e a frase saiu: a imagem sai junto (`soltar_imagens`)
                    c = min(diz, key=lambda c, n=chs.index(dela[0]): abs(chs.index(c) - n))
                    d = d or json.loads(json.dumps(self.r.d))
                    next(q for q in d["blocos"] if q["id"] == bid)[campo][k]["sobre"] = b["falas"][c[1]]["id"]
        if d is not None:
            self.r.d = d

    def soltar_imagens(self) -> None:
        """A imagem de apoio presa a uma palavra que saiu sai junto: sem a palavra ela entraria em cima de outra frase. O texto de tela, só o que mostrava a
        frase tirada de antes da piada, e nunca o que o dono escreveu ou que traz número."""
        from motor.etapas import preparo_piada as PP
        d = None
        for bid, antes in self.antes.items():
            hoje = self._ditas(bid)
            if hoje == antes:
                continue
            fora = [k for k, c in enumerate(self.blocos[bid].get("cobertura") or []) if isinstance(c.get("na_palavra"), str) and (alvo := tokens(c["na_palavra"]))
                    and _achar(alvo, antes) is not None and _achar(alvo, hoje) is None]
            usadas = {f for ch, rf in self.res.items() if ch[0] == bid for f in (rf["id"], self.blocos[bid]["falas"][ch[1]]["id"])}
            fora += [k for k, c in enumerate(self.blocos[bid].get("cobertura") or []) if k not in fora and c.get("sobre") and c["sobre"] not in usadas
                     and c["sobre"] in {f["id"] for f in self.blocos[bid]["falas"]}]
            andou = any(x["regra"] == PP.REGRA and x["bloco"] == bid for x in self.tirados)
            fora += [k for k, c in enumerate(self.blocos[bid].get("cobertura") or []) if andou and k not in fora and isinstance(c.get("na_palavra"), str) and PP.imagem_perdeu(self, bid, c)]
            soltos = [k for k, x in enumerate(self.blocos[bid].get("texto_tela") or []) if andou and isinstance(x, dict) and not PP.texto_segura(self.r, x) and (alvo := tokens(str(x.get("na_palavra") or "")))
                      and _achar(alvo, antes) is not None and _achar(alvo, hoje) is None]
            if not fora and not soltos:
                continue
            d = d or json.loads(json.dumps(self.r.d))
            b = next(b for b in d["blocos"] if b["id"] == bid)
            for k in reversed(soltos):
                self.r.avisos.append(f"bloco {bid}: o texto «{b['texto_tela'].pop(k).get('texto')}» saiu com a frase que ele mostrava")
            if not fora:
                continue
            self.r.avisos.append(f"bloco {bid}: {len(fora)} imagem(ns) de apoio saíram com a palavra que elas mostravam")
            b["cobertura"] = [c for k, c in enumerate(b["cobertura"]) if k not in fora]
        if d is not None:
            self.r.d = d


def limpar(r, resolvidas: dict) -> None:
    """As regras em ordem, no lugar. Uma regra que quebra não derruba o filme: as falas dela ficam como estavam."""
    lp = _Limpeza(r, resolvidas)
    for regra in (lp.palavras_dela, lp.cabeca, lp.assentar, lp.gaguejo, lp.resmungo, lp.assentar, lp.rabo, lp.emenda, lp.preparo, lp.repetida, lp.ja_dito, lp.encostar):
        try:
            regra()
        except Exception as e:  # noqa: BLE001 - a limpeza é a mais: sem ela, o filme sai como a direção escreveu
            r.avisos.append(f"a limpeza da fala ({regra.__name__}) não rodou ({type(e).__name__})")
    try:
        lp.reancorar()
    except Exception as e:  # noqa: BLE001 - sem isto a âncora fica como a direção escreveu
        r.avisos.append(f"a âncora das imagens não foi conferida ({type(e).__name__})")
    lp.blocos = {b["id"]: b for b in r.d["blocos"]}
    lp.soltar_imagens()
    r.fala_regua = 2 if lp.pontas else 1
    r._fala_limpa = {k: v for k, v in (("tirados", lp.tirados), ("sem_cabeca", lp.sem_cabeca), ("voltas", lp.voltas)) if v}


def marcar_vales(r, voz: list[dict], resolvidas: dict) -> None:
    """A ponta cortada no vale entre duas palavras (fala corrida, sem pausa) leva `corte_vale` com o ponto medido: a conferência e a montagem
    conferem no som que ali é vale e não mexem nela. A ponta que andou depois perde a marca e volta à régua de sempre."""
    for v in voz:
        for rf in resolvidas.values():
            if r.fonte_de(rf["clipe"], float(v["s0"])) != v["fonte"]:
                continue
            for lado, s in rf.get("vales") or ():
                if abs(float(v["s0" if lado == "inicio" else "s1"]) - s) < 0.006:
                    v.setdefault("corte_vale", {})[lado] = round(s, 4)
