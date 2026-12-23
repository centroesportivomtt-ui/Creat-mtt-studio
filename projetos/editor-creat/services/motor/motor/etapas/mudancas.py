"""Mudanças diretas do dono (23/12, telas do lápis): tirar frase, tirar trecho, corrigir palavra, música, volume, legenda e velocidade.

Tudo é conta feita no filme montado (EDL) da versão pronta, sem direção nova e sem modelo de IA. Nada além do pedido muda: o que fica
só anda no tempo. Funções puras (sem banco, sem disco, sem rede); quem grava a versão nova é `motor/api/mudancas.py`.

- `frases(edl)`, `respiros(edl)`, `fim_util(edl)`: o que a tela mostra e deixa riscar.
- `base_de(edl)`: a impressão do filme que o dono está vendo. Filme diferente = pedido velho, recusado.
- `opcoes(edl, ...)`: música, legenda e velocidade que dá para escolher AGORA (a tela só desenha o que vem daqui).
- `aplicar(edl, corpo, trilha)`: (filme novo, itens em português, quantas mudanças). Recusa com `Recusa(codigo, frase)`.

A janela que sai leva o som junto. Ela encosta na borda da voz que fica (nunca apara fala), e a emenda que ficou exposta (duas peças
que eram uma fala só na gravação) perde a marca de «já ajustada»: a montagem e o portão ouvem a ponta e acertam pelo som.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
from difflib import SequenceMatcher

from motor.etapas import ajuste_direto as AD

FOLGA = 0.05                 # s: o trecho pode passar isto da borda de uma frase
RESPIRO_MIN = 0.40
TRECHO_MIN = 0.30
FILME_MIN = 5.0
VELOCIDADES = (1.0, 1.1, 1.2)
VEL_MIN, VEL_MAX = 1.0, 1.25
TAMANHOS = (0.85, 1.0, 1.2)
LUGARES = ("cima", "meio", "baixo", "sem")
MAX_FRASES, MAX_TRECHOS, MAX_CORRECOES, MAX_TEXTO = 60, 10, 20, 400
CAMPOS_LOGO = ("logo", "logo_cliente", "logo_parceiro")

FRASES = {
    "base_mudou": "Este filme já mudou. Abra o novo para continuar.",
    "ocupado": "O editor está trabalhando neste filme. Espere terminar.",
    "nao_entregue": "Este filme ainda não está pronto.",
    "sem_edicao": "Este filme é antigo e não guardou a edição. Peça a mudança falando.",
    "desligado": "As mudanças diretas estão desligadas agora.",
    "nada_mudou": "Nada mudou no filme.",
    "curto_demais": "Deixe pelo menos 5 segundos de filme.",
    "corta_fala": "Esse pedaço corta uma frase no meio.",
    "frase_nao_existe": "Não achei essa frase no filme.",
    "logo_no_trecho": "A logo aparece nesta hora e precisa ficar.",
    "valor_fora": "Essa opção não está mais disponível.",
    "nao_fecha": "Essas mudanças juntas não fecharam. Desfaça a última e tente de novo.",
}
CONFLITO = ("base_mudou", "ocupado", "nao_entregue", "sem_edicao", "desligado")
SEM_FALA = "Deixe pelo menos uma fala no filme."


class Recusa(Exception):
    """O pedido não vale. `frase` vai à tela como está; `tecnico` só ao log."""

    def __init__(self, codigo: str, *, frase: str | None = None, tecnico: str = "", **extra):
        super().__init__(f"{codigo}: {tecnico or extra}")
        self.codigo, self.frase, self.tecnico, self.extra = codigo, frase or FRASES[codigo], tecnico, extra


def ligado() -> bool:
    return os.environ.get("EDITOR_MUDAR", "1").strip() != "0"


# ------------------------------------------------------------------ o que há no filme
def _voz(edl: dict) -> list[dict]:
    return sorted(edl.get("voz") or [], key=lambda v: (float(v["t0"]), float(v["t1"])))


def base_de(edl: dict) -> str:
    from motor.etapas.montagem.cortes import hash_voz
    tr = edl.get("trilha") or {}
    leg = {k: v for k, v in (edl.get("legendas") or {}).items() if k != "palavras"}
    alvo = [hash_voz(edl.get("voz") or []), round(float(edl.get("duracao") or 0), 3), tr.get("chave"), tr.get("ganho_db"), leg]
    return hashlib.sha256(json.dumps(alvo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def _camadas_logo(edl: dict) -> list[tuple[float, float, bool]]:
    """[(de, ate, é o fecho?)] das camadas em que a logo aparece."""
    out = []
    for m in edl.get("motion") or []:
        pr = m.get("props") if isinstance(m.get("props"), dict) else {}
        fecho = str(m.get("id") or "").startswith("fecho")
        if fecho or any(pr.get(k) for k in CAMPOS_LOGO):
            out.append((float(m["de"]), float(m["ate"]), fecho))
    return out


def fim_util(edl: dict) -> float:
    """O começo do encerramento com a logo (dali em diante nada sai). Logo que aparece no meio do filme não encerra nada: quem a protege
    é a janela dela (`_toca_logo`)."""
    dur = float(edl["duracao"])
    return round(min([de for de, ate, fecho in _camadas_logo(edl) if fecho or ate >= dur - 0.3 and de > dur / 2] or [dur]), 3)


def _toca_logo(edl: dict, a: float, b: float) -> bool:
    dur = float(edl["duracao"])
    return any(min(b, ate) - max(a, de) > FOLGA for de, ate, fecho in _camadas_logo(edl) if fecho or ate - de < dur / 2)


def frases(edl: dict) -> list[dict]:
    """As frases do filme, na ordem: peças de voz seguidas da mesma fala. `leva` é a janela que sai com a frase (até a próxima começar)."""
    grupos: list[list[dict]] = []
    for v in _voz(edl):
        ant = grupos[-1][-1] if grupos else None
        if ant is not None and v.get("fala") and (ant.get("bloco"), ant.get("fala")) == (v.get("bloco"), v.get("fala")):
            grupos[-1].append(v)
        else:
            grupos.append([v])
    out = []
    ate_aqui = 0.0
    for g in grupos:
        ini, fim = float(g[0]["t0"]), max(float(v["t1"]) for v in g)
        out.append({"id": str(g[0]["id"]), "inicio": round(ini, 3), "fim": round(fim, 3), "pecas": [str(v["id"]) for v in g],
                    "leva": [round(max(ini, min(ate_aqui, fim)), 3), 0.0]})
        ate_aqui = max(ate_aqui, fim)
    for i, f in enumerate(out):
        f["leva"][1] = round(max(f["leva"][0], out[i + 1]["inicio"] if i + 1 < len(out) else f["fim"]), 3)
        toks = _mostradas(edl, f)
        f["texto"] = " ".join(t for t, _ in toks) if toks else " ".join(
            str(v.get("texto") or "") for v in edl["voz"] if str(v["id"]) in f["pecas"]).strip()
        f["pode_tirar"], f["porque"] = True, None
        if len(out) == 1:
            f["pode_tirar"], f["porque"] = False, "É a única fala do filme."
        elif _toca_logo(edl, *f["leva"]):
            f["pode_tirar"], f["porque"] = False, "A logo aparece nesta hora."
    return out


def respiros(edl: dict) -> list[list[float]]:
    """Os vãos sem voz de 0,40 s ou mais, até o encerramento."""
    fim, out, t = fim_util(edl), [], 0.0
    for v in _voz(edl):
        if min(float(v["t0"]), fim) - t >= RESPIRO_MIN - 1e-6:
            out.append([round(t, 3), round(min(float(v["t0"]), fim), 3)])
        t = max(t, float(v["t1"]))
    if fim - t >= RESPIRO_MIN - 1e-6:
        out.append([round(t, 3), round(fim, 3)])
    return out


# ------------------------------------------------------------------ o texto da frase
_PONTA = ".,;:!?…"


def _indices(edl: dict, f: dict) -> list[int]:
    pal = (edl.get("legendas") or {}).get("palavras") or []
    ids = [i for i, w in enumerate(pal) if f["inicio"] - FOLGA <= (float(w[0]) + float(w[1])) / 2 <= f["fim"] + FOLGA]
    return sorted(ids, key=lambda i: (float(pal[i][0]), i))


def _antes(w) -> int:
    """5º campo da palavra: a pontuação que a transcrição tinha ANTES dela (1 vírgula, 2 fim de frase, 3 outra voz)."""
    try:
        return int(w[4]) if len(w) > 4 else 0
    except (TypeError, ValueError):
        return 0


def _mostradas(edl: dict, f: dict) -> list[tuple[str, int]]:
    """[(palavra como a tela mostra, índice em legendas.palavras)]: com a vírgula e o ponto guardados e maiúscula depois do ponto."""
    pal = (edl.get("legendas") or {}).get("palavras") or []
    ids = _indices(edl, f)
    depois = sorted((float(w[0]), i) for i, w in enumerate(pal))
    ordem = [i for _, i in depois]
    out, abre = [], True
    for i in ids:
        txt = " ".join(str(pal[i][2]).split())
        if not txt:
            continue
        if abre:
            txt = txt[:1].upper() + txt[1:]
        k = ordem.index(i)
        m = _antes(pal[ordem[k + 1]]) if k + 1 < len(ordem) else 0
        if m and txt[-1] not in _PONTA:
            txt += "," if m == 1 else "."
        abre = txt[-1] in ".!?"
        out += [(t, i) for t in txt.split(" ")]
    return out


def _seco(t: str) -> str:
    return t.strip(_PONTA + "\"'«»“”()")


def corrigir(edl: dict, f: dict, texto: str) -> bool:
    """Troca NO LUGAR as palavras da legenda da frase que o dono mudou. Trecho de m palavras que virou n divide o mesmo tempo por igual;
    ênfase e pontuação das palavras ficam. False = o texto é o mesmo."""
    pal = edl["legendas"]["palavras"]
    antes = _mostradas(edl, f)
    depois = [t for t in " ".join(texto.split()).split(" ") if _seco(t)]
    if not antes or not depois:
        raise Recusa("valor_fora", campo="corrigir")
    a, b = [_seco(t) for t, _ in antes], [_seco(t) for t in depois]
    if a == b:
        return False
    novas: list[list] = []
    fora: set[int] = set()
    trocas = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op == "insert":                                    # palavra a mais: divide o tempo com a vizinha
            if i1 > 0:
                i1, j1 = i1 - 1, j1 - 1
            else:
                i2, j2 = i2 + 1, j2 + 1
        idx = sorted({i for _, i in antes[i1:i2]})
        # palavra da legenda com mais de uma parte (ex.: «R$ 3»): a troca leva a palavra inteira
        ks = [k for k, (_, i) in enumerate(antes) if i in idx]
        toks = b[j1:j2] if ks == list(range(i1, i2)) else a[ks[0]:i1] + b[j1:j2] + a[i2:ks[-1] + 1]
        fora.update(idx)
        velhas = [pal[i] for i in idx]
        if not toks:
            continue
        # a palavra que o dono não mexeu (a vizinha de uma palavra a mais) volta como estava, sem a maiúscula que é só da tela
        cru = {_seco(m): _seco(str(pal[i][2])) for m, i in antes[ks[0]:ks[-1] + 1] if len(str(pal[i][2]).split()) == 1}
        toks = [cru.get(t, t) for t in toks]
        t0, t1 = float(velhas[0][0]), max(float(w[1]) for w in velhas)
        for n, t in enumerate(toks):
            w0 = velhas[min(len(velhas) - 1, n * len(velhas) // len(toks))]
            if len(toks) == len(velhas):
                ini, fim = w0[0], w0[1]
            else:
                ini, fim = round(t0 + (t1 - t0) * n / len(toks), 4), round(t0 + (t1 - t0) * (n + 1) / len(toks), 4)
            w = [ini, fim, t, *w0[3:4]]
            if len(w0) > 4:
                w.append(w0[4] if n == 0 or len(toks) == len(velhas) else 0)
            novas.append(w)
        if len(toks) == len(velhas):
            trocas += [(o, t) for o, t in zip(velhas, toks)]
    fica = [w for i, w in enumerate(pal) if i not in fora]
    if not novas and not any(i not in fora for _, i in antes):
        raise Recusa("valor_fora", campo="corrigir")
    edl["legendas"]["palavras"] = sorted(fica + novas, key=lambda w: (float(w[0]), float(w[1])))
    _guardar_revisao(edl, trocas)
    return True


def _guardar_revisao(edl: dict, trocas: list) -> None:
    """A palavra que o dono escreveu vale também se um conserto refizer a legenda da peça pela gravação (revisao_legenda.reaplicar)."""
    lista = []
    for velha, nova in trocas:
        meio = (float(velha[0]) + float(velha[1])) / 2
        v = next((v for v in _voz(edl) if float(v["t0"]) - FOLGA <= meio <= float(v["t1"]) + FOLGA), None)
        if v is not None:
            s = float(v["s0"]) + (meio - float(v["t0"])) * float(v.get("vel") or 1.0)
            lista.append({"t": round(meio, 3), "de": str(velha[2]), "para": nova, "fonte": v["fonte"], "s": round(s, 3), "dono": True})
    if lista:
        o = edl.setdefault("origem", {})
        o["legenda_revisao"] = [*(o.get("legenda_revisao") or []), *lista][-200:]


# ------------------------------------------------------------------ as janelas que saem
def _unir(janelas: list) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted(janelas):
        if out and a <= out[-1][1] + FOLGA:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def janelas_fora(edl: dict, fs: list[dict], tirar: list[str], trechos: list) -> tuple[list[list[float]], set[str]]:
    """(janelas do filme que saem, ids das frases que saem). A mesma conta da tela; recusa o que corta fala ou leva a logo."""
    por_id = {f["id"]: f for f in fs}
    for i in tirar:
        if i not in por_id:
            raise Recusa("frase_nao_existe", frase_id=i)
    saem = set(tirar)
    if any(_toca_logo(edl, *por_id[i]["leva"]) for i in saem):
        raise Recusa("logo_no_trecho")
    fim, janelas = fim_util(edl), [list(por_id[i]["leva"]) for i in saem]
    for a, b in trechos:
        if a < 0 or b - a < TRECHO_MIN - 1e-3 or b > float(edl["duracao"]) + FOLGA:
            raise Recusa("valor_fora", campo="tirar_trechos")
        if b > fim + FOLGA or _toca_logo(edl, a, b):
            raise Recusa("logo_no_trecho")
        for f in fs:
            if f["id"] in tirar:
                continue
            if f["inicio"] >= a - FOLGA and f["fim"] <= b + FOLGA:
                saem.add(f["id"])
            elif f["fim"] > a + FOLGA and f["inicio"] < b - FOLGA:
                raise Recusa("corta_fala", trecho=[a, b])
        janelas.append([a, min(b, fim)])
    return _unir(janelas), saem


def _encostar(edl: dict, a: float, b: float) -> tuple[float, float]:
    """A janela encosta na borda da voz que ficou, em vez de aparar a ponta dela."""
    for v in edl.get("voz") or []:
        t0, t1 = float(v["t0"]), float(v["t1"])
        if t0 < a < t1:
            a = t1
        if t0 < b < t1 and t0 >= a - 1e-6:
            b = t0
    return a, b


def _tempos_que_faltam(edl: dict, f) -> None:
    """Os tempos do filme que o corte de janela não conhece: a revelação do negativo, o destaque medido e a revisão da legenda."""
    for x in edl.get("fx") or []:
        for k in ("desde", "ate"):
            if isinstance(x.get(k), (int, float)):
                x[k] = f(x[k])
    o = edl.get("origem") or {}
    for r in o.get("legenda_revisao") or []:
        if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
            r["t"] = f(r["t"])
    d = (o.get("texto_rosto") or {}).get("destaque") if isinstance(o.get("texto_rosto"), dict) else None
    if isinstance(d, dict) and isinstance(d.get("trechos"), list):
        d["trechos"] = [[f(x[0]), f(x[1]), *x[2:]] for x in d["trechos"] if isinstance(x, list) and len(x) > 2 and f(x[1]) - f(x[0]) > 0.02]
    m = o.get("musica")
    if isinstance(m, dict) and isinstance(m.get("virada_filme"), (int, float)):
        m["virada_filme"] = f(m["virada_filme"])


def _tirar(edl: dict, janelas: list, saem: set[str], fs: list[dict]) -> None:
    from motor.etapas import conserto_local as CL
    pecas = {p for f in fs if f["id"] in saem for p in f["pecas"]}
    voz = _voz(edl)
    # peça que fica e era vizinha, na MESMA fala da gravação, de uma que sai: a ponta dela nunca foi um corte
    exposta = any((x["id"] in pecas) != (y["id"] in pecas) and x["fonte"] == y["fonte"] and abs(float(y["s0"]) - float(x["s1"])) < 0.3
                  for x, y in zip(voz, voz[1:]))
    for v in voz:
        if v["id"] in pecas:
            CL.registrar_tirado(edl, v)
    edl["voz"] = [v for v in edl.get("voz") or [] if v["id"] not in pecas]

    def no_ar() -> set[str]:
        return {str(x.get("id")) for k in ("efeitos", "motion") for x in edl.get(k) or [] if isinstance(x, dict)}
    antes = no_ar()
    inteiras = {str(m["id"]): float(m["ate"]) - float(m["de"]) for m in edl.get("motion") or []}
    for a, b in reversed(janelas):
        a, b = _encostar(edl, a, b)
        if b - a <= 1e-3:
            continue
        CL._tirar_janela(edl, a, b)
        _tempos_que_faltam(edl, lambda t, a=a, b=b: round(float(t) if t <= a else a if t < b else float(t) - (b - a), 4))
    # camada de texto que perdeu quase tudo com a janela piscaria na tela: sai (a transição encolhe e fica na emenda nova)
    if "motion" in edl:
        edl["motion"] = [m for m in edl["motion"] if m.get("modelo") == "transicao" or float(m["ate"]) - float(m["de"]) >= 0.5
                         or inteiras.get(str(m["id"]), 0) - (float(m["ate"]) - float(m["de"])) < 0.05]
    foram = antes - no_ar()
    perdeu = [i for i in (edl.get("origem") or {}).get("itens_pedido") or []
              if isinstance(i, dict) and i.get("ref") and str(i["ref"]) in foram and not i.get("desistido")]
    for i in perdeu:
        i["desistido"] = "o trecho saiu do filme a pedido do dono"
    if perdeu:
        CL.marcar_nucleo(edl)
    CL._limpar_legenda(edl)
    if exposta:
        (edl.get("origem") or {}).pop("cortes_audio", None)


# ------------------------------------------------------------------ velocidade
def _acelerar(edl: dict, k: float) -> None:
    """O filme inteiro `k` vezes mais rápido: todo tempo passa por t / k; voz e imagem andam `k` vezes mais na gravação."""
    from motor.etapas.montagem import cortes as C

    def f(t):
        return round(float(t) / k, 4)

    def par(x, *campos):
        for c in campos:
            if isinstance(x.get(c), (int, float)) and not isinstance(x[c], bool):
                x[c] = f(x[c])
    for x in (*(edl.get("voz") or []), *(edl.get("planos") or [])):
        par(x, "t0", "t1")
        x["vel"] = round(float(x.get("vel") or 1.0) * k, 5)
    for x in (*(edl.get("blocos") or []), *(edl.get("sons_reais") or [])):
        par(x, "t0", "t1")
    for m in edl.get("motion") or []:
        par(m, "de", "ate")
        pr = m.get("props") if isinstance(m.get("props"), dict) else {}
        for it in pr.get("itens") or [] if isinstance(pr.get("itens"), list) else []:
            if isinstance(it, dict):
                par(it, "t")
        C.remapear_tempos_props(pr, f)
        if isinstance(m.get("ancora"), dict):
            par(m["ancora"], "t_palavra")
    for x in edl.get("efeitos") or []:
        par(x, "de", "ate")
    for x in (*(edl.get("fx") or []), *(edl.get("sfx") or [])):
        par(x, "t")
    leg = edl.get("legendas") or {}
    for campo in ("palavras", "y_trechos", "aperto_trechos", "vozes", "dialogo"):
        if isinstance(leg.get(campo), list):
            leg[campo] = [[f(x[0]), f(x[1]), *x[2:]] for x in leg[campo]]
    for i in (edl.get("origem") or {}).get("itens_pedido") or []:
        if isinstance(i, dict) and isinstance(i.get("quando"), list) and len(i["quando"]) == 2 and None not in i["quando"]:
            i["quando"] = [f(i["quando"][0]), f(i["quando"][1])]
    for x in (edl.get("qa") or {}).get("logos") or []:
        par(x, "t")
    tr = edl.get("trilha") or {}
    par(tr, "acorde_final")
    if tr.get("cala"):
        tr["cala"] = [[f(x[0]), f(x[1])] for x in tr["cala"]]
    if tr.get("emendas"):
        tr["emendas"] = [[f(e[0]), *e[1:]] for e in tr["emendas"]]
    for x in tr.get("faixas") or []:
        par(x, "entra_em", "troca_em")
    _tempos_que_faltam(edl, f)
    edl["duracao"] = f(edl["duracao"])


# ------------------------------------------------------------------ música
def _emendas(edl: dict, dur_musica: float | None, comeca: float, entra: float = 0.0) -> list[list[float]]:
    """A música para a duração de agora (a regra do resolvedor): uma vez só quando cabe; senão, emenda por compassos inteiros."""
    dur, tr = float(edl["duracao"]) - entra, edl["trilha"]
    td = float(dur_musica or 0) or None
    if td is None or comeca + dur <= td + 1e-3:
        return [[round(entra, 3), round(comeca, 3), round(comeca + dur, 3), 0.05 if comeca > 0 else 0.0]]
    if td >= dur:
        return [[round(entra, 3), 0.0, round(dur, 3), 0.0]]
    compasso = 4 * 60.0 / float(tr.get("bpm") or 120.0)
    volta = max(min(compasso, td), math.floor(td / compasso + 1e-6) * compasso)
    out, t = [], 0.0
    while t < dur - 1e-3:
        out.append([round(entra + t, 3), 0.0, round(min(volta, dur - t), 3), 0.05 if t > 0 else 0.0])
        t += volta
    return out


def _musica_da_trilha(edl: dict, t: dict) -> None:
    tr = edl.setdefault("trilha", {})
    for k in ("faixas", "batidas", "tempos_fortes", "bpm_medido"):
        tr.pop(k, None)
    tr.update(chave=t["chave"], bpm=t.get("bpm"), fase=float(t.get("fase") or 0.0))
    if t.get("bpm") and t.get("bpm_medido") is False:
        tr["bpm_medido"] = False
    for k in ("batidas", "tempos_fortes"):
        if isinstance(t.get(k), list):
            tr[k] = list(t[k])
    edl.setdefault("origem", {})["musica"] = {"id": t.get("id"), "titulo": t.get("titulo"), "autor": t.get("autor"),
                                              "origem_url": t.get("origem_url"), "porque": "escolhida pelo dono"}


def _pode_tocar(t: dict) -> bool:
    return bool(t.get("id") and t.get("chave")) and t.get("no_servidor") is not False


def titulo_da(t: dict) -> str:
    return str(t.get("titulo") or "").strip()


def musicas(edl: dict, trilhas: list[dict], recentes=(), semente: str = "") -> dict:
    """A música de agora e até duas para trocar: a mais animada e a mais calma que estão mais perto dela."""
    from motor import biblioteca
    chave = (edl.get("trilha") or {}).get("chave")
    aqui = next((t for t in trilhas if chave and t.get("chave") == chave), None)
    guardada = (edl.get("origem") or {}).get("musica")
    guardada = guardada if isinstance(guardada, dict) else {}
    atual = None
    if chave:
        # a ficha guardada só vale quando é a desta música (o filme pode ter trocado de faixa por outro caminho)
        ficha = aqui or (guardada if guardada.get("id") and str(guardada["id"]) in chave else {})
        atual = {"trilha": ficha.get("id"), "titulo": titulo_da(ficha) or None}
    energia = float((aqui or {}).get("energia") or 3)
    livres = [t for t in trilhas if _pode_tocar(t) and t.get("chave") != chave and t["id"] not in set(recentes or ())
              and isinstance(t.get("energia"), (int, float)) and titulo_da(t)]
    out = []
    for ident, lado in (("animada", 1), ("calma", -1)):
        c = [t for t in livres if (float(t["energia"]) - energia) * lado > 0]
        if c:
            t = min(c, key=lambda t: (abs(float(t["energia"]) - energia), biblioteca._sorteio(semente, str(t["id"]))))
            out.append({"id": ident, "trilha": t["id"], "titulo": titulo_da(t)})
    db = float(AD._ajustes(edl).get("trilha_db") or 0)
    passos = [p for p in (-AD.DB_PASSO, AD.DB_PASSO) if AD.TRILHA_DB_MIN <= db + p <= AD.TRILHA_DB_MAX]
    return {"atual": atual, "opcoes": out, "pode_tirar": bool(chave), "volumes": passos if chave else []}


# ------------------------------------------------------------------ legenda e velocidade: o que dá para escolher
def lugar_da_legenda(edl: dict) -> str:
    lg = edl.get("legendas") or {}
    if lg.get("oculta"):
        return "sem"
    y = float(lg.get("y", 0.62))
    return "cima" if y < 0.38 else "meio" if y < 0.55 else "baixo"


def _tamanhos_na_tela(edl: dict, escala: float) -> list:
    from motor.etapas.montagem import overlay as OV
    e = {**edl, "legendas": {**edl["legendas"], "escala": escala, "oculta": False}}
    # a palavra grande só conta na página que tem uma
    return [(c["props"].get("tamanho"), any(isinstance(w, dict) and w.get("chave") for w in c["props"].get("palavras") or [])
             and c["props"].get("tamanhoChave")) for c in OV.camadas_legenda(e)]


def legenda(edl: dict) -> dict | None:
    """O que muda de verdade na legenda deste filme (tamanho que o piso de leitura anula não aparece)."""
    lg = edl.get("legendas") or {}
    if not lg.get("palavras"):
        return None
    atual = float(lg.get("escala") or 1.0)
    try:
        agora = _tamanhos_na_tela(edl, atual)
        tams = [t for t in TAMANHOS if abs(t - atual) < 1e-6 or _tamanhos_na_tela(edl, t) != agora]
    except Exception:  # noqa: BLE001 - estilo que não se mede: fica o tamanho de agora
        tams = [atual]
    return {"lugar": lugar_da_legenda(edl), "lugares": list(LUGARES), "tamanho": atual, "tamanhos": sorted({*tams, atual})}


def velocidade(edl: dict) -> dict:
    atual = round(float(edl.get("vel_fala") or 1.0), 3)
    vels = [float(v.get("vel") or 1.0) for v in edl.get("voz") or []]
    cabe = [o for o in VELOCIDADES if all(VEL_MIN - 1e-3 <= v * o / atual <= VEL_MAX + 1e-3 for v in vels)]
    return {"atual": atual, "opcoes": sorted({*cabe, atual})}


def opcoes(edl: dict, trilhas: list[dict], recentes=(), semente: str = "") -> dict:
    return {"musica": musicas(edl, trilhas, recentes, semente), "legenda": legenda(edl), "velocidade": velocidade(edl)}


# ------------------------------------------------------------------ o pedido inteiro
def _conta(n: int, um: str, varios: str) -> list[str]:
    return [f"{n} {um if n == 1 else varios}"] if n else []


NOME_LUGAR = {"cima": "Legenda em cima", "meio": "Legenda no meio", "baixo": "Legenda embaixo", "sem": "Sem legenda"}


def aplicar(edl: dict, corpo: dict, trilhas: list[dict] | None = None) -> tuple[dict, list[str], int]:
    """(filme novo, itens em português, quantas mudanças). Ordem fixa: palavras, cortes, velocidade, música, legenda, origem. `edl` não
    muda. `corpo` já vem com os tipos conferidos (api/mudancas.Pedido)."""
    novo = copy.deepcopy(edl)
    fs, itens = frases(edl), []
    por_id = {f["id"]: f for f in fs}
    tirar, trechos = list(corpo.get("tirar_frases") or []), [list(map(float, t)) for t in corpo.get("tirar_trechos") or []]

    corrigidas = 0                                           # 1) as palavras (ids e tempos ainda são os do filme de antes)
    for c in corpo.get("corrigir") or []:
        if c["frase"] not in por_id:
            raise Recusa("frase_nao_existe", frase_id=c["frase"])
        if not (novo.get("legendas") or {}).get("palavras"):
            raise Recusa("valor_fora", campo="corrigir")
        corrigidas += corrigir(novo, por_id[c["frase"]], c["texto"])

    janelas, saem = janelas_fora(edl, fs, tirar, trechos)    # 2) o que sai
    itens += _conta(len(tirar), "frase fora", "frases fora") + _conta(len(trechos), "trecho fora", "trechos fora") + _conta(
        corrigidas, "legenda corrigida", "legendas corrigidas")
    n = len(tirar) + len(trechos) + corrigidas
    if fs and len(saem) == len(fs):
        raise Recusa("curto_demais", frase=SEM_FALA, duracao=0.0)

    vel = corpo.get("velocidade")                            # 3) a velocidade
    v_atual = velocidade(edl)
    k = 1.0
    if vel is not None and abs(float(vel) - v_atual["atual"]) > 1e-3:
        if not any(abs(float(vel) - o) < 1e-3 for o in v_atual["opcoes"]):
            raise Recusa("valor_fora", campo="velocidade")
        k = float(vel) / v_atual["atual"]
    fica = (float(edl["duracao"]) - sum(b - a for a, b in janelas)) / k
    if fica < FILME_MIN - 1e-6:
        raise Recusa("curto_demais", duracao=round(fica, 2))
    if janelas:
        _tirar(novo, janelas, saem, fs)
    if k != 1.0:
        _acelerar(novo, k)
        novo["vel_fala"] = float(vel)

    itens_mus, n_mus = _aplicar_musica(edl, novo, corpo, trilhas or [], mudou_tempo=bool(janelas) or k != 1.0)   # 4) a música
    itens_leg, n_leg = _aplicar_legenda(edl, novo, corpo.get("legenda") or {})                                    # 5) a legenda
    itens += itens_mus + itens_leg
    if k != 1.0:
        itens.append("Mais rápido" if k > 1 else "Mais devagar")
    n += n_mus + n_leg + (k != 1.0)
    if not n:
        raise Recusa("nada_mudou")

    from motor.etapas.montagem import cortes as C            # 6) de onde veio
    o = novo.setdefault("origem", {})
    for x in (*AD.ORIGEM_DA_VERSAO, "conserto_externo", "fala_travada", "invariantes"):
        o.pop(x, None)                                       # conserto_externo: sem isto, a mudança que não passa parava a tela em vez de voltar ao filme
    if vel is not None and k != 1.0:
        o.pop("vel_trechos", None)
        o.pop("vel_diretor", None)
        if float(vel) > 1.0:
            o["vel_diretor"] = float(vel)
    if C.ja_ajustado(edl) and isinstance(o.get("cortes_audio"), dict):
        o["cortes_audio"] = {**o["cortes_audio"], "voz": C.hash_voz(novo.get("voz") or [])}
    o.update(cerebro="ajuste_direto", direto=True, manual=True, critica=AD.CRITICA, mudancas=itens, resumo="; ".join(itens))
    return novo, itens, n


def _aplicar_musica(edl: dict, novo: dict, corpo: dict, trilhas: list[dict], *, mudou_tempo: bool) -> tuple[list[str], int]:
    itens, n = [], 0
    m, db = corpo.get("musica"), corpo.get("volume_db")
    antes = AD._ajustes(edl)
    aj = dict(antes)
    tr = novo.setdefault("trilha", {"chave": None})
    chave = tr.get("chave")
    ficha = next((t for t in trilhas if chave and t.get("chave") == chave), None)
    trocou = False
    if m and m.get("sem"):
        if not chave:
            raise Recusa("valor_fora", campo="musica")
        aj["sem_trilha"] = True
        aj.pop("trilha_db", None)
        itens, n = ["Sem música"], 1
        if db:
            raise Recusa("valor_fora", campo="volume_db")
    elif m:
        t = next((t for t in trilhas if t.get("id") == m.get("trilha")), None)
        if t is None or not _pode_tocar(t):
            raise Recusa("valor_fora", campo="musica")
        if t["chave"] != chave:
            _musica_da_trilha(novo, t)
            aj.pop("sem_trilha", None)
            ficha, trocou = t, True
            itens, n = [f"Música: {titulo_da(t)}" if titulo_da(t) else "Outra música"], 1
    if db:
        soma = float(aj.get("trilha_db") or 0) + float(db)
        if not (tr.get("chave") and AD.TRILHA_DB_MIN <= soma <= AD.TRILHA_DB_MAX):
            raise Recusa("valor_fora", campo="volume_db")
        aj["trilha_db"] = round(soma, 2)
        itens.append(f"Música mais {'baixa' if db < 0 else 'alta'}")
        n += 1
    if (trocou or mudou_tempo) and tr.get("chave") and not tr.get("faixas"):
        em = tr.get("emendas") or []
        dur = (ficha or {}).get("dur")
        if not dur and em and (len(em) > 1 or float(novo["duracao"]) > float(edl["duracao"])):
            dur = max(float(e[2]) for e in em)               # música que saiu da lista: só se sabe que ela chega até aqui
        tr["emendas"] = _emendas(novo, dur, 0.0 if trocou or not em else float(em[0][1]), 0.0 if trocou or not em else float(em[0][0]))
    if aj != antes:
        AD.aplicar_no_edl(novo, aj, base=antes)
    return itens, n


def _aplicar_legenda(edl: dict, novo: dict, pedido: dict) -> tuple[list[str], int]:
    lugar, tam = pedido.get("lugar"), pedido.get("tamanho")
    if lugar is None and tam is None:
        return [], 0
    pode = legenda(edl)
    if pode is None:
        raise Recusa("valor_fora", campo="legenda")
    if (lugar is not None and lugar not in pode["lugares"]) or (tam is not None and not any(abs(tam - t) < 1e-6 for t in pode["tamanhos"])):
        raise Recusa("valor_fora", campo="legenda")
    itens, aj = [], dict(AD._ajustes(edl).get("legenda") or {})
    if lugar is not None and lugar != pode["lugar"]:
        itens.append(NOME_LUGAR[lugar])
        aj["lugar"] = lugar
    if tam is not None and abs(tam - pode["tamanho"]) > 1e-6:
        itens.append("Legenda maior" if tam > pode["tamanho"] else "Legenda menor")
        aj["tamanho"] = float(tam)
    if itens:
        AD.legenda_no_edl(novo, aj)
        novo["origem"]["ajustes"] = {**AD._ajustes(novo), "legenda": aj}
    return itens, len(itens)


# ------------------------------------------------------------------ o que acompanha a versão nova
def direcao_sem_as_falas(direcao: dict, edl_antes: dict, edl_novo: dict, corpo: dict, catalogo: dict | None = None) -> dict:
    """A direção guardada sem as falas que saíram inteiras, com a velocidade e a música novas. Não coube: a cópia igual."""
    import validar
    d = copy.deepcopy(direcao)
    try:
        def pares(e):
            return {(v.get("bloco"), v.get("fala")) for v in e.get("voz") or [] if v.get("fala")}
        foram = pares(edl_antes) - pares(edl_novo)
        falas_cat = AD._falas_cat(catalogo or {})
        for b in d.get("blocos") or []:
            for fala in [x for bid, x in foram if bid == b.get("id")]:
                b["falas"] = [f for f in b.get("falas") or [] if f.get("id") != fala]
                b["cobertura"] = [c for c in b.get("cobertura") or [] if c.get("sobre") != fala]
                AD._chips_sem_a_fala(b, fala, falas_cat)
        if foram:
            AD._limpar_blocos_vazios(d)
        if corpo.get("velocidade") is not None:
            d["vel_fala"] = float(corpo["velocidade"])
        if (corpo.get("musica") or {}).get("trilha") and isinstance(d.get("trilha"), dict):
            d["trilha"]["id"] = corpo["musica"]["trilha"]
            for k in ("ids", "troca_em"):
                d["trilha"].pop(k, None)
        return d if not validar.erros("direcao", d) else copy.deepcopy(direcao)
    except (AD.NaoDireto, KeyError, TypeError, ValueError):
        return copy.deepcopy(direcao)


def leitura_do_pedido(edl_antes: dict, edl_novo: dict, corpo: dict, fs: list[dict]) -> tuple[str, dict]:
    """(texto, leitura) para a lista viva de pedidos do projeto: o que o dono escolheu agora revoga o pedido antigo que diz o contrário."""
    from motor import pedido as PED
    ids = []
    antes, depois = PED.assinatura(edl_antes) or {}, PED.assinatura(edl_novo) or {}
    if (corpo.get("musica") or {}).get("sem"):
        ids.append("sem_musica")
    elif antes.get("trilha") != depois.get("trilha"):
        ids.append("trilha_diferente")
    if corpo.get("volume_db"):
        ids.append("volume_musica_baixo" if corpo["volume_db"] < 0 else "volume_musica_alto")
    va, vd = float(antes.get("vel_max") or 1.0), float(depois.get("vel_max") or 1.0)
    if corpo.get("velocidade") is not None and abs(va - vd) > 0.005:
        if vd > va:
            ids.append("fala_mais_rapida")
        elif vd <= 1.001:
            ids.append("fala_natural")
    itens = [{"id": i, "texto": txt, "tipo": tipo, "campo": campo, "possivel": pode}
             for i, _rx, txt, tipo, campo, pode in PED.ITENS if i in ids]
    por_id = {f["id"]: f["texto"] for f in fs}
    fora = [f"«{por_id[i][:80]}»" for i in corpo.get("tirar_frases") or [] if i in por_id]
    partes = [x for x in (edl_novo.get("origem") or {}).get("mudancas") or [] if "frase" not in x]
    # sem verbo de corte: este texto também é lido por quem procura emenda pedida (etapas/corte_pedido)
    texto = ". ".join(x for x in ("; ".join(partes), "Fora do filme: " + ", ".join(fora) if fora else "") if x)
    return re.sub(r"\s+", " ", texto)[:500], {"classe": "pontual", "itens": itens, "manter": []}
