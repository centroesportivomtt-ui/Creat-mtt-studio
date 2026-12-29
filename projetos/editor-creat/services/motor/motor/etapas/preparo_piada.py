"""23/12: o preparo da piada anda. Num filme real, entre o pedido que levanta o assunto e a pergunta da piada passavam mais de 9 s de frases que só
repetiam o assunto («o molho aqui é o básico», «nós temos tudo aqui na loja»); o corte feito à mão levava 4 s.

`encurtar(lp)` é uma das regras de `fala_limpa.limpar` (`lp`), antes da frase repetida. O preparo vai da primeira frase da gravação, no bloco da piada, que
nomeia o assunto até a pergunta (sem pergunta, até a resposta). Passou de `ALVO_S`, saem frases inteiras do meio que não trazem nada, da maior sequência
para a menor, até caber.

A frase só sai quando TUDO vale: ela só diz que o assunto existe ali, e isso se decide pela lista do que PODE sair (`so_repete`), nunca pela do que segura:
palavra fora dela (produto, serviço, lugar, qualidade, ação de alguém) deixa a frase no filme; sem número, preço, nome, convite ou item que o pedido
exige; sem palavra da pergunta, da resposta, da lista ou de outro grafismo da piada (a imagem de apoio e o texto de tela que só a repetem saem com ela; os
que o dono pediu seguram); não é pergunta nem a primeira frase depois de uma; quem diz a frase é quem segue falando, e a voz de antes também foi medida;
a frase que fica começa sozinha; e há corte medido no som dos dois lados. Faltou uma: a frase fica, e o aviso diz que o preparo está longo.

Filme que já existe: só sai de novo o que já tinha saído nele, e no mesmo bloco (`lp.trava`)."""
from __future__ import annotations

import re
from copy import deepcopy

from motor.etapas import audio_vales as AV
from motor.etapas import fala_limpa as FL
from motor.etapas import raiz_fala as RZ
from motor.etapas.catalogo import norm, tokens

ALVO_S = 5.0
FRASE_MIN = 4                 # «olha só», «presta atenção»: a chamada curta é o ritmo de quem conta, não enrolação
VIZINHA_S = 0.15              # respiro que separa duas orações quando a segunda abre com quem fala
GRUDA_S = 0.14                # o artigo colado na última palavra («gente o»): até isto ele se perde na vogal e ninguém o ouve
REGRA = "preparo"

# o que uma frase vazia pode ter, e nada além (a lista aberta engolia sabonete, estacionamento, massa e casa)
_VERBO = frozenset("é são tem têm temos tenho tá está estão".split())      # com acento: «esta» e o «e» de ligação não são verbo
_LIVRE = frozenset("a o as os um uma uns umas e nos eu aqui tambem ai entao ne viu olha tudo".split())
_COMUM = frozenset("basico basica basicos basicas simples normal comum".split())
_LUGAR = frozenset("loja mercado supermercado acougue padaria restaurante salao clinica academia oficina estudio escritorio".split())
_EM, _NOSSO, _PRA, _TURMA = (frozenset(x.split()) for x in ("na no nessa nesse nesta neste", "nosso nossa nossos nossas", "pra para", "gente pessoal galera"))
_ALGUEM = frozenset("cachorro gato bicho pet crianca bebe noiva noivo casal familia cliente amigo vizinho".split())      # «molho pra cachorro» é outra conversa
_PERGUNTA = re.compile(r"^(?:(?:e|ai|entao|mas|olha|gente|agora|o|a|de|com|pra|para) )*(?:que|quem|qual|quais|quantos?|quantas?|como|onde|quando|cade|por ?que)\b|\b(?:o|por) que$")
_PERGUNTA_SE = re.compile(r"^(?:(?:e|ai|entao|mas|olha|gente|a|o) )*(?:voces? |senhora? )?(?:tem|teria|da|pode|vende\w*|faz\w*|e|ta|esta|sera)\b")
_MOSTRA = re.compile(r"\b(mostr\w*|coloc\w*|coloqu\w*|bota\w*|bote\w*|poe|ponha|aparec\w*|(?:imagens?|fotos?|cenas?|takes?) d[aeo]s?)\b")
_QUEM_ABRE = frozenset("eu nos voce voces ele ela eles elas aqui".split())
# a frase que abre assim se apoia na que veio antes: sem ela, fica solta
_APOIA = frozenset("mas que porque pois entao isso esse essa esses essas ele ela eles elas dele dela tambem ou ai inclusive assim ainda ja".split())


def _abre_solta(w) -> bool:
    return str(w[2]).strip().lower().strip(",.;:") != "e" and FL._t(w) not in _APOIA


def so_repete(ws: list, assunto: frozenset, ouvido: list[str]) -> tuple[frozenset, frozenset] | None:
    """A frase só diz que o assunto existe ali («o molho aqui é o básico», «nós temos tudo aqui na loja», «temos molho pra churrasco»)? -> (palavras do
    assunto, para que serve), ou None: há nela algo que a lista fechada não conhece. `ouvido`: as palavras que o filme já disse, em ordem."""
    from motor.apoio_externo import regras as RG
    ts, crus = [FL._t(w) for w in ws], [str(w[2]).strip().lower().strip(".,;:!?…\"'") for w in ws]
    ja = RG.radicais(" ".join(ouvido))
    da_coisa, serve, verbo, k = set(), set(), False, 0
    while k < len(ts):
        t, a, d = ts[k], ts[k - 1] if k else "", ts[k + 1] if k + 1 < len(ts) else ""
        if t in ("aqui", *_EM) and k and crus[k - 1] == "é":
            return None                                       # «o molho é aqui»: diz onde
        if crus[k] in _VERBO:
            verbo = True
        elif t in _LIVRE or t in _COMUM or (t == "de" and d == "tudo"):
            pass
        elif t in _TURMA:
            if not (a in ("a", *_PRA) or (k and FL._virgula(ws[k - 1]))):
                return None
        elif t in _PRA:
            if d in ("voce", "voces"):
                k += 1
            elif d not in (*_TURMA, "a"):
                if not RG.mesma_coisa(RG.radicais(d), ja) or not RG.coisa_concreta(d) or RG.mesma_coisa(RG.radicais(d), _ALGUEM):
                    return None                               # serve para outra coisa, ou é de alguém («pra sogra»)
                serve.add(d)
                k += 1
        elif t in _EM:
            n = k + 1 + (d in _NOSSO)
            if n >= len(ts) or ts[n] not in _LUGAR:
                return None
            k = n
        elif t in _NOSSO:
            if not (d in _COMUM or RG.mesma_coisa(RG.radicais(d), assunto)):
                return None
        elif t == "de" and any(ouvido[j:j + 3] == [a, t, d] for j in range(len(ouvido) - 2)):
            k += 1                                            # «molho de churrasco», já dito com estas palavras
        elif RG.mesma_coisa(RG.radicais(t), assunto) and RG.mesma_coisa(RG.radicais(t), ja):
            da_coisa.add(t)
        else:
            return None
        k += 1
    return (frozenset(da_coisa), frozenset(serve)) if verbo and len(da_coisa) <= 1 else None


def pergunta(dita: str, *, abre: bool = False) -> bool:
    """A frase pergunta? A transcrição nem sempre traz o «?»: vale também a palavra que pergunta e, na frase que levanta o assunto (`abre`), o começo
    com verbo sem ponto nenhum («vocês têm molho aí»)."""
    n = " ".join(tokens(dita))
    return "?" in dita or bool(_PERGUNTA.search(n)) or (abre and not re.search(r"[.!…]\W*$", dita) and bool(_PERGUNTA_SE.search(n)))


def frases(lp, chaves: list) -> list[tuple]:
    """[(chave da fala, [índices das palavras])]: as frases do que o filme diz, em ordem. A transcrição nem sempre traz ponto: também abrem frase a
    pausa, a maiúscula em palavra que começa oração e quem fala depois de um respiro ou vírgula («..., aqui nós temos»). A troca de voz medida também abre."""
    out: list = []
    for ch in chaves:
        pal, cur = lp.r.pal(lp.res[ch]["clipe"]), []
        for i in lp.fica(lp.res[ch]):
            if cur:
                a, w = pal[cur[-1]], pal[i]
                t, vao, txt = FL._t(w), float(w[0]) - float(a[1]), str(w[2]).strip()
                nova = i != cur[-1] + 1 or lp.mesma_pessoa(lp.res[ch]["clipe"], cur[-1], lp.res[ch]["clipe"], i) is False or (t not in FL._SOBRAS and (
                    FL._fecha(a) or vao >= FL.PAUSA_FRASE_S or (txt[:1].isupper() and t in FL._COMECA and RZ.fecha_sentido(a[2]))
                    or ((vao >= VIZINHA_S or FL._virgula(a)) and t in _QUEM_ABRE and len(cur) >= 3 and RZ.fecha_sentido(a[2]))))
                if nova:
                    out.append((ch, cur))
                    cur = []
            cur.append(i)
        if cur:
            out.append((ch, cur))
    return out


def _onde(alvo: list[str], linha: list, ate: int) -> int | None:
    """A posição, em `linha`, da última vez em que `alvo` é dito antes de `ate`."""
    ts = [x[2] for x in linha]
    return next((k for k in range(ate - len(alvo), -1, -1) if ts[k:k + len(alvo)] == alvo), None) if alvo else None


def _pontos(lp, cid: str, antes: int | None, idx: list[int], depois: int | None) -> tuple | None:
    """(corte do fim, corte do começo, artigo engolido) para tirar `idx`; `antes`/`depois`: a fala tem palavra daquele lado? None: não há corte limpo."""
    r, pal, engole = lp.r, lp.r.pal(cid), None
    fim = ini = None
    if antes is not None:
        fim = FL.ponto(r, cid, antes, "fim")
        w = pal[idx[0]]
        if fim is None and len(idx) > 1 and FL._t(w) in FL._ARTIGOS and float(w[1]) - float(w[0]) <= GRUDA_S and float(w[0]) - float(pal[antes][1]) <= 0.05:
            fim, engole = FL.ponto(r, cid, idx[0], "fim"), idx[0]
        if fim is None:
            return None
    if depois is not None:
        ini = FL.ponto(r, cid, idx[-1], "inicio") or _ataque(r, cid, idx[-1])
        if ini is None or (fim is not None and ini[0] - fim[0] < 0.1):
            return None
    return fim, ini, engole


def _ataque(r, cid: str, i: int) -> tuple[float, bool] | None:
    """A palavra `i + 1` começa sem pausa, mas o som cai fundo e sobe logo em seguida: o quadro em que ela arranca (`fala_cortada.vale_do_ataque`, que a
    conferência mede de novo)."""
    from motor.etapas.qa import fala_cortada as FC
    pal = r.pal(cid)
    ev = r._env(r.fonte_de(cid, float(pal[i][1]))) if r.ouvido is not None else None
    if ev is None:
        return None
    env, off = ev[0], ev[1]
    a, b = (int(round((x - off) / AV.PASSO)) for x in (min(float(pal[i][1]), float(pal[i + 1][0])) - 0.04, float(pal[i + 1][0]) + 0.03))
    bons = [k for k in range(max(1, a), min(b, len(env["db"]) - 2) + 1) if FC.vale_do_ataque(env, k * AV.PASSO) and not AV._dentro_de_palavra(pal, k * AV.PASSO + off)]
    return (round(min(bons) * AV.PASSO + off, 4), True) if bons else None


def _tirar(lp, ch, idx: list[int], porque: str) -> bool:
    fs, cid = lp.fica(lp.res[ch]), lp.res[ch]["clipe"]
    if idx != list(range(idx[0], idx[-1] + 1)) or set(fs) <= set(idx):
        return False                                          # a fala inteira nunca sai por aqui: a direção a escolheu
    k0, k1 = fs.index(idx[0]), fs.index(idx[-1])
    # a fala vizinha que continua a mesma gravação também ganha a ponta medida: sem isto ela acabava colada no que saiu, e o portão a tirava inteira
    o, viz = lp.ordem(), {}
    for lado, n, falta in (("fim", o.index(ch) - 1, k0 == 0), ("inicio", o.index(ch) + 1, k1 == len(fs) - 1)):
        c = o[n] if falta and 0 <= n < len(o) else None
        rf = lp.res[c] if c else None
        if rf and rf["clipe"] == cid and (rf["i1"] == idx[0] - 1 if lado == "fim" else rf["i0"] == idx[-1] + 1) and ("s1" if lado == "fim" else "s0") not in (rf.get("firmes") or {}):
            viz[lado] = (c, _pontos(lp, cid, rf["i1"], idx, None) if lado == "fim" else _pontos(lp, cid, None, idx, rf["i0"]))
            if viz[lado][1] is None:
                return False
    ps = _pontos(lp, cid, fs[k0 - 1] if k0 else None, idx, fs[k1 + 1] if k1 + 1 < len(fs) else None)
    if ps is None:
        return False
    if ps[2] is not None:                                     # antes de cortar: `_furar` e `refazer` já leem as palavras sem ele
        w = lp.r.pal(cid)[ps[2]]
        lp.res[ch]["engole"] = [*(lp.res[ch].get("engole") or []), (float(w[0]), float(w[1]))]
    if not lp.tirar(ch, idx, REGRA, porque, pontos=ps[:2]):
        return False
    for c, (fim, ini, engole) in viz.values():
        rf = lp.res[c]
        if engole is not None:
            w = lp.r.pal(cid)[engole]
            rf["engole"] = [*(rf.get("engole") or []), (float(w[0]), float(w[1]))]
        lp.refazer(c, rf["i0"], rf["i1"], ini=ini, fim=fim)
    return True


def _de_novo(lp) -> None:
    """O filme que já existe: sai o que já tinha saído, nada além, e só no bloco de onde saiu (o gancho pode mostrar o mesmo trecho da gravação)."""
    antes = [x for x in lp.trava.get("tirados") or [] if x.get("regra") == REGRA]
    if not antes:
        return

    def dentro(x: dict, bid) -> list:
        out = []
        for ch in lp.ordem():
            cid = lp.res[ch]["clipe"]
            pal = lp.r.pal(cid)
            if ch[0] == bid and lp.r.fonte_de(cid, float(x["s0"])) == x.get("fonte") and \
                    (idx := [i for i in lp.fica(lp.res[ch]) if float(x["s0"]) - 0.01 <= (float(pal[i][0]) + float(pal[i][1])) / 2 <= float(x["s1"]) + 0.01]):
                out.append((ch, idx))
        return out
    for x in antes:
        achou = dentro(x, x.get("bloco"))
        if not achou and (pi := lp.r._qual_piada(deepcopy(lp.r.d), lp.res)):
            achou = dentro(x, pi["bloco"])                    # a direção trocou o nome do bloco
        for ch, idx in achou:
            _tirar(lp, ch, idx, "enrolava antes da piada, como no filme de antes")


def texto_segura(r, x: dict) -> bool:
    """O texto de tela foi o dono que escreveu, ou informa um número?"""
    from motor.etapas import texto_dito as TD
    dono = " ".join(tokens(str(TD.texto_do_dono((r._dono_disse or [{}])[0] or {}) or "")))
    tx = " ".join(tokens(str(x.get("texto") or "")))
    return bool(FL._NUMERO.search(tx) or (tx and f" {tx} " in f" {dono} "))


def _imagem_do_dono(r, c: dict) -> bool:
    """O dono pediu esta imagem? Uma frase do pedido manda mostrar algo e fala da mesma coisa que a imagem ou a palavra dela. Na dúvida, sim."""
    from motor.apoio_externo import regras as RG
    from motor.etapas import texto_dito as TD
    dono = str(TD.texto_do_dono((r._dono_disse or [{}])[0] or {}) or "")
    desc = next((m.get("desc") for cl in r.clipe.values() for m in cl.get("momentos") or [] if m.get("id") == c.get("m")), "")
    dela = RG.radicais(" ".join(str(y or "") for y in (c.get("na_palavra"), c.get("busca"), desc)))
    return any(_MOSTRA.search(norm(f)) and RG.mesma_coisa(RG.radicais(f), dela) for f in re.split(r"[.;|\n]+", dono))


def _da_fala(lp, bid, sobre) -> list:
    """As falas do bloco em que o item entra: a de `sobre`, ou todas."""
    chs = [c for c in lp.ordem() if c[0] == bid]
    return [c for c in chs if sobre in (lp.res[c]["id"], lp.blocos[bid]["falas"][c[1]]["id"])] or chs


def _ditas(lp, chs, fora=()) -> list[str]:
    return [FL._t(lp.r.pal(lp.res[c]["clipe"])[i]) for c in chs for i in lp.fica(lp.res[c]) if (c, i) not in fora]


def imagem_perdeu(lp, bid, c: dict) -> bool:
    """A imagem de apoio estava presa a uma palavra da fala dela que já não está lá (em outra fala do bloco ela entraria na hora errada)?"""
    chs, alvo = _da_fala(lp, bid, c.get("sobre")), tokens(str(c.get("na_palavra") or ""))
    antes = [w for ch in chs for w in lp.antes_fala.get(ch, ())]
    return FL._achar(alvo, antes) is not None and FL._achar(alvo, _ditas(lp, chs)) is None


def _prende(lp, bid, fora: set) -> bool:
    """Tirar as palavras `fora` ({(fala, índice)}) desfaz a palavra em que a direção prendeu algo que não pode sumir? Vale também a âncora que cruza a
    emenda. Mede sobre o que o filme leva AGORA: duas frases iguais não se desculpam uma com a outra."""
    def some(na, sobre=None) -> bool:
        chs, alvo = _da_fala(lp, bid, sobre), tokens(str(na))
        return FL._achar(alvo, _ditas(lp, chs)) is not None and FL._achar(alvo, _ditas(lp, chs, fora)) is None
    for k, v in lp.blocos[bid].items():
        if k in ("texto_tela", "cobertura"):
            segura = texto_segura if k == "texto_tela" else _imagem_do_dono
            if any(isinstance(x, dict) and isinstance(x.get("na_palavra"), str) and some(x["na_palavra"], x.get("sobre")) and segura(lp.r, x) for x in v or []):
                return True
        elif any(some(na) for na, _ in lp._presas({k: v})):
            return True
    return False


def encurtar(lp) -> None:
    from motor.apoio_externo import regras as RG
    if lp.trava is not None:
        return _de_novo(lp)
    r = lp.r
    pi = r._qual_piada(deepcopy(r.d), lp.res)
    if pi is None:
        return
    chaves = [c for c in lp.ordem() if c[0] == pi["bloco"] and c[1] <= pi["fala"]]
    fr = frases(lp, chaves)
    linha = [(k, i, FL._t(r.pal(lp.res[ch]["clipe"])[i])) for k, (ch, idx) in enumerate(fr) for i in idx]
    resposta, perg = tokens(pi["texto"]), tokens(" ".join(pi["pergunta"] or ()))
    kr = _onde(resposta, linha, len(linha))
    if kr is None:
        return
    kp = _onde(perg, linha, kr)
    k0 = kp if kp is not None else kr
    fim = linha[k0][0]
    cid = lp.res[fr[fim][0]]["clipe"]
    ini = fim
    while ini and lp.res[fr[ini - 1][0]]["clipe"] == cid:
        ini -= 1
    texto = lambda f: FL._frase([r.pal(lp.res[f[0]]["clipe"])[i] for i in f[1]])      # noqa: E731
    da_pergunta = RG.radicais(" ".join(perg))
    assunto = frozenset(x for x in da_pergunta or RG.radicais(" ".join(resposta)) if x not in _LIVRE | _COMUM | _TURMA | {"coisa"})
    graca = frozenset(x for x in RG.radicais(" ".join(resposta)) if not RG.mesma_coisa(frozenset((x,)), da_pergunta))
    abre = next((k for k in range(ini, fim) if RG.mesma_coisa(RG.radicais(texto(fr[k])), assunto)), None)
    if not assunto or abre is None:
        return
    alvo = (fr[fim][0], fr[fim][1][0] if linha[k0][1] - fr[fim][1][0] <= 3 else linha[k0][1])      # «é o molho o quê?» conta desde o «é»

    def preparo() -> float:
        t = lp.tempos()
        return t[alvo] - t[(fr[abre][0], fr[abre][1][0])]
    if preparo() <= ALVO_S:
        return
    pal, voz = r.pal(cid), lambda a, b: lp.mesma_pessoa(cid, a, cid, b) is True      # noqa: E731
    o = lp.ordem()
    ouvido = _ditas(lp, o[:o.index(chaves[0])]) + [FL._t(pal_[i]) for ch, idx in fr[:abre + 1] for pal_ in (r.pal(lp.res[ch]["clipe"]),) for i in idx]
    meio = range(abre + 1, fim)
    # «temos molho pra salada», «temos molho pra massa»: usos diferentes, ou coisas diferentes, ditos um atrás do outro são a lista de quem conta
    usos, coisas = set(), set()
    for k in meio:
        ts = [FL._t(pal[i]) for i in fr[k][1]]
        usos |= {b for a, b in zip(ts, ts[1:]) if a in _PRA and b not in _TURMA | {"voce", "voces", "a"}}
        coisas |= {t for t in ts if RG.mesma_coisa(RG.radicais(t), assunto)}

    def vazia(k: int) -> bool:
        ch, idx = fr[k]
        dita, ts = texto(fr[k]), [FL._t(pal[i]) for i in idx]
        if len(idx) < FRASE_MIN or pergunta(dita) or pergunta(texto(fr[k - 1]), abre=k - 1 == abre) or not voz(idx[0], idx[-1]):
            return False
        acha = so_repete([pal[i] for i in idx], assunto, ouvido)
        if acha is None or (acha[0] and len(coisas) > 1) or (acha[1] and len(usos) > 1) or RG.mesma_coisa(RG.radicais(dita), graca):
            return False
        return not (set(idx) & lp.da_piada(ch) or (perg and FL._achar(perg, ts) is not None) or lp.importa(ch, idx, cobertura=False, textos=False))
    soltas = []
    for k in meio:
        if vazia(k):
            soltas.append(k)
        else:
            ouvido += [FL._t(pal[i]) for i in fr[k][1]]
    grupos: list = []
    for k in soltas:                                          # sequências da mesma fala, sem buraco no meio
        if grupos and grupos[-1][-1] == k - 1 and fr[k - 1][0] == fr[k][0] and fr[k - 1][1][-1] + 1 == fr[k][1][0]:
            grupos[-1].append(k)
        else:
            grupos.append([k])
    fora: set = set()
    dura = lambda ks: float(pal[fr[ks[-1]][1][-1]][1]) - float(pal[fr[ks[0]][1][0]][0])      # noqa: E731

    def serve(ks: list[int]) -> bool:
        a = next(k for k in range(ks[0] - 1, -1, -1) if k not in fora)
        b = next(k for k in range(ks[-1] + 1, len(fr)) if k not in fora)
        x, y = fr[a][1][-1], fr[b][1][0]
        # quem pede pode ser outro, medido («conta o molho pra gente», de trás da câmera): a emenda continua sendo o pedido dele e a resposta de quem responde
        return RZ.fecha_sentido(pal[x][2]) and _abre_solta(pal[y]) and voz(fr[ks[-1]][1][-1], y) and lp.mesma_pessoa(cid, x, cid, fr[ks[0]][1][0]) is not None
    for g in sorted(grupos, key=dura, reverse=True):
        partes = [g[a:a + n] for n in range(len(g), 0, -1) for a in range(len(g) - n + 1)]
        for ks in partes:
            if preparo() <= ALVO_S:
                break
            if fora & set(ks) or not serve(ks):
                continue
            ch, idx = fr[ks[0]][0], [i for k in ks for i in fr[k][1]]
            if not _prende(lp, pi["bloco"], {(ch, i) for i in idx}) and _tirar(lp, ch, idx, "antes da piada, só repete o assunto que já foi dito"):
                fora |= set(ks)
    falta = preparo()
    if falta > ALVO_S + 0.05:
        r.avisos.append(f"bloco {pi['bloco']}: a piada demora {f'{falta:.1f}'.replace('.', ',')} s entre «{texto(fr[abre])[:50]}» e a pergunta dela: "
                        "use de/ate para pular o que não traz nada novo")
