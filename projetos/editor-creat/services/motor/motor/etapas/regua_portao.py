"""A régua do PORTÃO no fim da resolução (18/12): a ponta de voz que o portão vai reprovar é fechada antes de existir tentativa.

Por que existe (p_03f1398673, «A linha que vira filme», 6 provas do mesmo filme): «gestão» em C03 termina em 126,58-126,81 s e a
fala continua. A régua do portão (o áudio: `qa.fala_cortada`, régua 1 `conferir_pecas` sobre o envelope do arquivo inteiro da
fonte, depois dos cortes pelo som da montagem) dizia «a fala continua depois do corte em 126.81 s, até 127.18 s». A régua do
resolvedor (a transcrição: `cortes_vale`, a raiz da fala colada) não via nada a corrigir ali: `reprovaveis` vazio para ela. Cada
direção nova (paga) voltava a escolher o mesmo corte e a tentativa só morria no portão. Juntar com a vizinha (a peça seguinte da
direção, em 127,27 s) passava no portão. Regra do dono: defeito conhecido se resolve na raiz, sem rodadas e sem versões a mais.

O que faz, no EDL resolvido (antes de gravar a tentativa e antes do portão):
1. a VISTA do portão: o EDL depois dos cortes pelo som da montagem (`montagem.cortes.novos_limites` + `aplicar`, as funções que
   `montagem.audio.preparar_som` roda no portão e na montagem, com as pontas firmes forçadas como lá) e, nela, as pontas que a
   fala cortada do portão reprova pelas MESMAS funções (`qa.fala_cortada.nao_ouvidas`, `conferir_pecas`, `reguas_do_fim` com a
   régua 2 de `audio_vales.medir_corte`; no diálogo, `colada_em_outra` pelo `aceita` de quem chama; `qa.cortes_confirmados` fora);
2. nenhuma: o EDL sai como estava (a montagem ajusta os cortes como sempre);
3. alguma: o EDL passa a ser a vista (com a marca `origem.cortes_audio`, como faz `cortes.ajustar_edl`: a montagem e o portão não
   mexem de novo no que foi medido aqui) e cada ponta reprovada sobe uma escada DETERMINÍSTICA, re-medindo tudo depois de cada
   degrau (no máximo `PASSADAS_MAX` degraus por ponta, sem diretor, sem tentativa nova):
   a) juntar: a peça seguinte no filme é da mesma gravação e começa logo depois na fonte (lacuna <= `VIZINHA_MAX_S`; `vizinha`):
      a ponta vai até ela e as duas viram uma, a fala corre sem corte;
   b) vale: o primeiro ponto entre o corte e o «até X s» medido (mais `ALEM_S`, e no máximo `raiz_fala.ESTENDER_MAX_S` além do
      corte) que passa na régua (`audio_vales.fim_passa`, com a régua 4 pessimista; no começo, `inicio_passa` fora de palavra),
      sem entrar na peça seguinte da mesma fonte;
   c) recuo: a peça termina no vale anterior perdendo palavra(s), nunca pendurada (`raiz_fala.fecha_sentido`); no começo só sai a
      palavra de ligação (`raiz_fala.avancar_inicio`);
   d) tirar: a peça sai e o filme emenda (`conserto_local.pode_tirar` + `tirar_trecho`), com registro em qa.riscos.
   Nenhum degrau serviu em nenhuma ponta: o EDL volta a ser exatamente o que o resolvedor fez (só o relatório fica).
   No diálogo (vozes "varias"), juntar e o vale só andam por cima de fala que a régua mediu como da MESMA pessoa.
Tudo vai em `origem.regua_portao` ({"passadas", "acoes", "restam"}). A memória da linhagem (`origem.memoria_conserto`) não é lida:
este laço não é estratégia repetida, é a mesma régua aplicada antes de gastar a tentativa. O que sobra (nenhum degrau serviu) fica
em `restam` e em `cortes_vale.reprovaveis`: o portão segura como antes e o diretor recebe «troque o trecho»."""
from __future__ import annotations

import copy
import re

from motor.etapas import audio_vales as AV

PASSADAS_MAX = 4               # degraus por ponta (juntar, vale, recuo, tirar): cada um no máximo uma vez
PASSADAS_TOTAL_MAX = 24        # passadas no filme inteiro (cada uma re-mede tudo): teto determinístico de custo
VIZINHA_MAX_S = 1.2            # lacuna máxima na fonte para juntar com a vizinha (a mesma de conserto_local.JUNTAR_MAX_S)
ALEM_S = 1.0                   # o vale é procurado até o «até X s» medido mais isto
DEGRAUS = ("juntar", "vale", "recuo", "tirar")
ORIGEM = "regua_portao"
_ATE = re.compile(r"até (\d+(?:\.\d+)?) s")


# ------------------------------------------------------------------ a vista do portão
def vista_do_portao(edl: dict, envs: dict, offs: dict, pals: dict) -> dict:
    """Cópia do EDL como o portão vai ouvi-lo: os cortes pelo som da montagem (`cortes.novos_limites` + `aplicar`, só nas pontas
    que a régua 1 reprova; as pontas firmes forçadas como em `montagem.audio.preparar_som`) e as vozes sobrepostas separadas.
    EDL com a marca `origem.cortes_audio` da lista de voz atual: a montagem não mexe, a vista é o próprio EDL."""
    from motor.etapas import conserto_local as CL
    from motor.etapas.montagem import cortes as C
    e = copy.deepcopy(edl)
    if not C.ja_ajustado(e) and all(v.get("fonte") in envs for v in e.get("voz") or []):
        firmes = CL.pontas_firmes(e)
        vz = C.novos_limites(e, envs, offs, pals, forcar=firmes or None)
        if any(v["_mexeu"] for v in vz):
            e, _rel, _av = C.aplicar(e, vz)
        C.separar_sobrepostas(e)
    return e


def marcar(edl: dict, nota: str | None = None) -> None:
    """A marca de `cortes.ajustar_edl` (algo + hash da lista de voz): a montagem e o portão não refazem os cortes pelo som."""
    from motor.etapas.montagem import cortes as C
    o = edl.setdefault("origem", {})
    m = dict(o.get("cortes_audio") or {})
    m.update({"algo": C.ALGO, "voz": C.hash_voz(edl.get("voz") or [])})
    if nota:
        m["notas"] = (list(m.get("notas") or []) + [nota])[-20:]
    o["cortes_audio"] = m


# ------------------------------------------------------------------ a régua (a do portão, pelas mesmas funções)
def reprovadas(edl: dict, envs: dict, offs: dict, pals: dict, aceita=None) -> list[dict]:
    """Pontas que a fala cortada do portão reprova, sem o mix: régua 1 (`conferir_pecas`, fim e começo) e, no fim, réguas 2 e 3
    (`reguas_do_fim` com `medir_corte` do envelope cheio). Peça surda (`nao_ouvidas`) e emenda colada ficam de fora, como lá;
    `qa.cortes_confirmados` também. `aceita(v, onde) -> (bool, nota)`: a régua do diálogo (`colada_em_outra`); a ponta da régua 1
    que ela aceita não conta e a recusada leva a nota em "dialogo". -> [{"id", "onde", "t", "fonte", "s", "palavra", "motivo", "regua"}]."""
    from motor.etapas.qa import fala_cortada as FC
    voz = [v for v in edl.get("voz") or [] if v.get("fonte") in envs]
    if not voz:
        return []
    surdas = {p["id"] for p in FC.nao_ouvidas(voz, envs, offs)}
    probs = [dict(p, regua="audio_fala") for p in FC.conferir_pecas(voz, envs, offs) if p["id"] not in surdas]
    ja = {(p["id"], p["onde"]) for p in probs}
    sem_fim, _ = FC.emendas(voz)
    for v in sorted(voz, key=lambda x: float(x["t0"])):
        if v["id"] in sem_fim or v["id"] in surdas or (v["id"], "fim") in ja:
            continue
        env, off = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0))
        fim = FC.fim_na_fonte(v)
        m = AV.medir_corte(env, fim - off) if len(env.get("db_cheio", [])) else None
        motivos, _ = FC.reguas_do_fim(v, fim, m, pals.get(v["fonte"]), None, None, FC.segue_no_filme(voz, v))
        if motivos:
            probs.append({"id": v["id"], "onde": "fim", "t": round(float(v["t1"]), 2), "fonte": v["fonte"], "s": round(fim, 2),
                          "palavra": FC._palavra(v.get("texto")), "motivo": "; ".join(motivos), "regua": "cauda_palavra"})
    confirmados = set((edl.get("qa") or {}).get("cortes_confirmados") or [])
    vid = {v["id"]: v for v in voz}
    out = []
    for p in probs:
        if p["id"] in confirmados:
            continue
        if aceita is not None and p["regua"] == "audio_fala":
            ok, nota = aceita(vid[p["id"]], p["onde"])
            if ok:
                continue
            p["dialogo"] = str(nota or "")
        out.append(p)
    return sorted(out, key=lambda p: (float(p["t"]), p["onde"] != "inicio"))


# ------------------------------------------------------------------ os degraus
def _pal_da_peca(pal: list, s0: float, s1: float) -> list[int]:
    return [i for i, w in enumerate(pal or []) if s0 <= (float(w[0]) + float(w[1])) / 2 < s1]


def _mesma_pessoa_ok(edl: dict, v: dict, p: dict, varias: bool) -> bool:
    """Fora do diálogo, sim. No diálogo, só quando a régua mediu a continuação como da MESMA pessoa e o resolvedor não marcou a
    fala colada daquela ponta como de outra pessoa (`conserto_local.outra_pessoa_marcada`, `cortes_vale.outras`)."""
    if not varias:
        return True
    from motor.etapas import conserto_local as CL
    return "mesma pessoa" in str(p.get("dialogo") or "") and not CL.outra_pessoa_marcada(edl, v, p["onde"])


def _forcar(edl: dict, envs: dict, offs: dict, pals: dict, vid: str, lado: str, s: float) -> None:
    """A ponta vai para `s` (tempo da fonte) pelo caminho da montagem (`cortes.novos_limites(forcar=)` + `aplicar`): o filme se
    reacomoda e peças da mesma fonte que passam a se encostar viram uma (juntar). Depois a marca acompanha."""
    from motor.etapas.montagem import cortes as C
    vz = C.novos_limites(edl, envs, offs, pals, forcar={vid: {lado: round(float(s), 4)}})
    # revisão 18/12: SÓ a ponta escolhida anda. O EDL já é a vista (os cortes pelo som entraram uma vez); `novos_limites` refaria
    # o ajuste nas outras pontas ainda reprovadas a cada degrau, a partir do ponto já ajustado, e elas derivariam (v173_1: o
    # corte foi parar dentro de «bastidores»)
    outro = "s0" if lado == "s1" else "s1"
    for q in vz:
        if q["id"] != vid:
            q["_s0"], q["_s1"], q["_mexeu"], q["_nota"] = q["s0"], q["s1"], set(), []
        else:
            q["_" + outro] = q[outro]
            q["_mexeu"] = {"fim" if lado == "s1" else "inicio"}
    novo, _rel, _av = C.aplicar(edl, vz)
    edl.clear()
    edl.update(novo)
    C.separar_sobrepostas(edl)
    marcar(edl)


def _peca_em(edl: dict, fonte: str, s: float) -> dict | None:
    return next((q for q in edl.get("voz") or [] if q.get("fonte") == fonte and float(q["s0"]) - 0.02 <= s <= float(q["s1"]) + 0.02), None)


def _palavras_entre(pal: list, de: float, ate: float) -> list:
    return [w for w in pal or [] if de - 0.02 <= (float(w[0]) + float(w[1])) / 2 < ate]


def _ganhou_palavras(edl: dict, fonte: str, s_dentro: float, novas: list, *, no_fim: bool, texto: str | None = None) -> None:
    """A peça que contém `s_dentro` (tempo da fonte) levou as palavras `novas` da fonte: entram no texto (no fim ou no começo; ou o
    `texto` pronto, na junção) e na legenda, no tempo do filme da peça."""
    from motor.etapas import conserto_local as CL
    v = _peca_em(edl, fonte, s_dentro)
    if v is None:
        return
    extra = " ".join(x for x in (CL._palavra_limpa(w[2]) for w in novas) if x)
    if texto is not None:
        v["texto"] = texto or None
    elif extra:
        atual = str(v.get("texto") or "")
        v["texto"] = ((atual + " " + extra) if no_fim else (extra + " " + atual)).strip()
    if novas:
        CL._legenda_da_peca(edl, v, novas, trocar=False)


def _proxima_mesma_fonte(edl: dict, v: dict) -> float | None:
    """Começo (tempo da fonte) da próxima peça da MESMA fonte que vem depois desta na gravação: o vale não entra nela."""
    s = [float(q["s0"]) for q in edl.get("voz") or [] if q is not v and q.get("fonte") == v.get("fonte") and float(q["s0"]) > float(v["s0"])]
    return min(s) if s else None


def _anterior_mesma_fonte(edl: dict, v: dict) -> float | None:
    s = [float(q["s1"]) for q in edl.get("voz") or [] if q is not v and q.get("fonte") == v.get("fonte") and float(q["s1"]) < float(v["s1"])]
    return max(s) if s else None


def vizinha(edl: dict, v: dict, lado: str) -> float | None:
    """A peça logo depois (fim, `lado` "s1") ou logo antes (começo, "s0") de `v` NO FILME é da MESMA fonte e continua a gravação ali
    (0 < lacuna <= VIZINHA_MAX_S na fonte)? -> o ponto da fonte onde juntar (o começo da seguinte ou o fim da anterior) ou None.
    Diferente de `conserto_local.vizinha_da_mesma_fonte`, a vizinha não precisa encostar no filme: entre dois blocos o filme tem
    respiro, e juntar tira o respiro junto (a fala corre sem corte de uma para a outra)."""
    vozes = sorted(edl.get("voz") or [], key=lambda q: float(q["t0"]))
    i = next((k for k, q in enumerate(vozes) if q is v), None)
    if i is None:
        return None
    q = (vozes[i + 1] if i + 1 < len(vozes) else None) if lado == "s1" else (vozes[i - 1] if i > 0 else None)
    if q is None or q.get("fonte") != v.get("fonte") or abs(float(q.get("vel", 1.0) or 1.0) - float(v.get("vel", 1.0) or 1.0)) > 1e-6:
        return None
    g = float(q["s0"]) - float(v["s1"]) if lado == "s1" else float(v["s0"]) - float(q["s1"])
    if not 0 < g <= VIZINHA_MAX_S + 1e-6:
        return None
    return round(float(q["s0"] if lado == "s1" else q["s1"]), 4)


def _juntar(edl, v, p, envs, offs, pals, varias):
    from motor.etapas import conserto_local as CL
    if not _mesma_pessoa_ok(edl, v, p, varias):
        return None
    lado = "s1" if p["onde"] == "fim" else "s0"
    viz = vizinha(edl, v, lado)
    if viz is None:
        return None
    fonte, de = v["fonte"], float(v[lado])
    outra = next((q for q in edl.get("voz") or [] if q is not v and q.get("fonte") == fonte
                  and abs(float(q["s0" if lado == "s1" else "s1"]) - viz) < 1e-3), None)
    a, b = (de, viz) if lado == "s1" else (viz, de)
    gap = _palavras_entre(pals.get(fonte), a, b)
    meio = " ".join(x for x in (CL._palavra_limpa(w[2]) for w in gap) if x)
    partes = [str(v.get("texto") or ""), meio, str((outra or {}).get("texto") or "")] if lado == "s1" else \
        [str((outra or {}).get("texto") or ""), meio, str(v.get("texto") or "")]
    s_v = float(v["s0"]) if lado == "s1" else float(v["s1"])
    _forcar(edl, envs, offs, pals, v["id"], lado, viz)
    junta = _peca_em(edl, fonte, s_v)
    juntou = junta is not None and outra is not None and float(junta["s0"]) <= float(outra["s0"]) + 0.02 \
        and float(junta["s1"]) >= float(outra["s1"]) - 0.02
    _ganhou_palavras(edl, fonte, s_v, gap, no_fim=lado == "s1",
                     texto=" ".join(x for x in partes if x).strip() if juntou else None)
    return {"lado": lado, "de": round(de, 3), "para": round(viz, 3),
            "nota": f"juntou com a vizinha da mesma gravação ({abs(viz - de):.2f} s de lacuna na fonte): a fala corre sem corte"}


def _vale(edl, v, p, envs, offs, pals, varias):
    from motor.etapas.qa import fala_cortada as FC
    if not _mesma_pessoa_ok(edl, v, p, varias):
        return None
    env, off, pal, fonte = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0)), pals.get(v["fonte"]), v["fonte"]
    dur = len(env["db"]) * AV.PASSO
    if p["onde"] == "fim":
        corte = FC.fim_na_fonte(v) - off
        m = _ATE.search(str(p.get("motivo") or ""))
        ate = float(m.group(1)) if m else corte                # o «até X s» da régua 1 vem em tempo do arquivo
        from motor.etapas import raiz_fala as RZ
        # nunca mais longe que a raiz da fala colada estende (`raiz_fala.ESTENDER_MAX_S`): fala longa fora da direção não entra
        hi = min(max(ate, corte) + ALEM_S, corte + RZ.ESTENDER_MAX_S, dur - AV.PASSO)
        prox = _proxima_mesma_fonte(edl, v)
        if prox is not None:
            hi = min(hi, prox - off - 0.02)
        lo = corte + AV.PASSO
        if hi < lo:
            return None
        s = _vale_que_fecha(env, pal, off, float(v["s0"]), corte, lo, hi)
        if s is None:
            return None
        de = float(v["s1"])
        _forcar(edl, envs, offs, pals, v["id"], "s1", s + off)
        _ganhou_palavras(edl, fonte, float(v["s0"]), _palavras_entre(pal, de, s + off), no_fim=True)
        return {"lado": "s1", "de": round(de, 3), "para": round(s + off, 3),
                "nota": f"a fala continuava até {ate:.2f} s (arquivo): a peça segue até o vale que passa na régua, +{s + off - de:.2f} s"}
    corte = float(v["s0"]) - off
    lo = max(corte - ALEM_S, 0.0)
    ant = _anterior_mesma_fonte(edl, v)
    if ant is not None:
        lo = max(lo, ant - off + 0.02)
    hi = corte - AV.PASSO
    if hi < lo:
        return None
    s = AV._procurar(lambda t: not AV._dentro_de_palavra(pal, t + off) and AV.inicio_passa(env, t)[0], hi, lo, hi, "inicio")
    if s is None or s >= corte:
        return None
    de = float(v["s0"])
    _forcar(edl, envs, offs, pals, v["id"], "s0", s + off)
    _ganhou_palavras(edl, fonte, float(v["s1"]), _palavras_entre(pal, s + off, de), no_fim=False)
    return {"lado": "s0", "de": round(de, 3), "para": round(s + off, 3),
            "nota": f"o começo volta até o vale que passa na régua, -{de - (s + off):.2f} s"}


def _vale_que_fecha(env: dict, pal: list | None, off: float, s0: float, corte: float, lo: float, hi: float) -> float | None:
    """O primeiro ponto em [lo, hi] (tempo do arquivo) que passa na régua (`fim_passa`) E em que a fala fecha o sentido: a última
    palavra antes dele não pede continuação (`raiz_fala.fecha_sentido`; «gestão de | a» ficaria pendurada). Vale depois de palavra
    pendente: procura o próximo depois da palavra seguinte."""
    from motor.etapas import raiz_fala as RZ
    while lo <= hi:
        s = AV._procurar(lambda t: AV.fim_passa(env, t, pal, off)[0], lo, lo, hi, "fim")
        if s is None or s <= corte:
            return None
        ult = next((w for w in reversed(pal or []) if s0 - 0.02 <= (float(w[0]) + float(w[1])) / 2 < s + off), None)
        if ult is None or RZ.fecha_sentido(ult[2]):
            return s
        nxt = next((w for w in pal or [] if float(w[0]) >= s + off), None)
        if nxt is None:
            return None
        lo = max(float(nxt[0]) - off + AV.PASSO, s + AV.PASSO)
    return None


def recuo_fim(env: dict, pal: list, off: float, s0: float, s1: float) -> tuple[float, int, str] | None:
    """O vale anterior mais perto do fim em que a fala fecha o sentido: a peça perde a(s) última(s) palavra(s), a nova última não
    pede continuação (`raiz_fala.fecha_sentido`) e o corte passa na régua (`fim_passa`). Tempos da fonte. -> (s, palavras
    perdidas, última que fica) ou None."""
    from motor.etapas import raiz_fala as RZ
    idx = _pal_da_peca(pal, s0, s1)
    for k in range(len(idx) - 2, -1, -1):
        fica, sai = pal[idx[k]], pal[idx[k + 1]]
        if not RZ.fecha_sentido(fica[2]):
            continue
        lo = max(float(fica[1]) - off - AV.PALAVRA_DENTRO, s0 - off + RZ.PECA_MIN_S)
        hi = float(sai[0]) - off + 0.02
        if hi < lo:
            continue
        s = AV._procurar(lambda t: AV.fim_passa(env, t, pal, off)[0], hi, lo, hi, "fim")
        if s is not None:
            return round(s + off, 4), len(idx) - 1 - k, str(fica[2])
    return None


def _recuo(edl, v, p, envs, offs, pals, varias):
    from motor.etapas import conserto_local as CL
    from motor.etapas import raiz_fala as RZ
    from motor.etapas.qa import fala_cortada as FC
    env, off, pal = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0)), pals.get(v["fonte"])
    if not pal:
        return None
    if p["onde"] == "fim":
        r = recuo_fim(env, pal, off, float(v["s0"]), FC.fim_na_fonte(v))
        if r is None:
            return None
        s, n, fica = r
        de = float(v["s1"])
        if CL.aparar_ponta(edl, v["id"], "s1", s) <= 0:
            return None
        ws = str(v.get("texto") or "").split()
        if len(ws) > n:
            v["texto"] = " ".join(ws[:-n])
        marcar(edl)
        return {"lado": "s1", "de": round(de, 3), "para": round(s, 3),
                "nota": f"a peça termina no vale depois de «{fica}» ({n} palavra(s) a menos), sem deixar a frase pendurada"}
    idx = _pal_da_peca(pal, float(v["s0"]), float(v["s1"]))
    r = RZ.avancar_inicio(env, pal, off, idx, float(v["s1"]) - off)
    if r is None:
        return None
    de, s = float(v["s0"]), round(r["s"] + off, 4)
    if CL.aparar_ponta(edl, v["id"], "s0", s) <= 0:
        return None
    ws = str(v.get("texto") or "").split()
    if len(ws) > 1:
        v["texto"] = " ".join(ws[1:])
    marcar(edl)
    return {"lado": "s0", "de": round(de, 3), "para": round(s, 3), "nota": f"o começo pula «{r['palavra']}» e abre no vale depois dela"}


def _tirar(edl, v, p, envs, offs, pals, varias):
    from motor.etapas import conserto_local as CL
    mem = (edl.get("origem") or {}).get(CL.MEMORIA)
    tent = CL._tentou(mem if isinstance(mem, dict) else {}).get(CL.alvo_fala({**p, "fonte": p.get("fonte") or v.get("fonte")})) or []
    ok, motivo = CL.pode_tirar(edl, v, diretor_ja=CL.SAIDA_DIRETOR in tent)
    # 18/12 (regra do diretor de produção: "uma frase a menos é melhor que um filme travado"): aqui, no último degrau, a fala que o
    # portão reprova sai mesmo de bloco de função ou de bloco forte. Ficam só o gancho, o fecho, a frase escrita na tela e o teto
    # de quanto o filme pode perder.
    if not ok and ("bloco" in str(motivo)) and "gancho" not in str(motivo) and "fecho" not in str(motivo):
        ok = True
    if not ok:
        return {"recusa": motivo}
    d = float(v["t1"]) - float(v["t0"])
    CL.tirar_trecho(edl, v)
    marcar(edl)
    aviso = (f"fala {v.get('fala') or v['id']}: «{str(v.get('texto') or '')[:50]}» saiu do filme antes de montar: a régua do portão "
             f"reprova a ponta ({p['onde']} em {float(p['s']):.2f} s da fonte {v['fonte']}: {str(p.get('motivo') or '')[:120]}), "
             f"sem vizinha para juntar, sem vale perto e sem recuo que feche o sentido; o roteiro fecha sem ela ({d:.1f} s a menos)")
    riscos = edl.setdefault("qa", {}).setdefault("riscos", [])
    if aviso not in riscos:
        riscos.append(aviso)
    return {"lado": "peca", "de": [round(float(v["s0"]), 3), round(float(v["s1"]), 3)],
            "nota": "a peça saiu e o filme emenda na fala seguinte", "aviso": aviso}


_FUNCOES = {"juntar": _juntar, "vale": _vale, "recuo": _recuo, "tirar": _tirar}


# ------------------------------------------------------------------ o laço
def _chave(v: dict, p: dict) -> tuple:
    # pelo id da peça (estável em `aplicar`, `aparar_ponta` e `tirar_trecho`): várias peças podem ser da MESMA fala, e pela fala a
    # segunda herdava os degraus já gastos pela primeira
    return (v.get("id"), v.get("fonte"), p["onde"])


def fechar(edl: dict, envs: dict, offs: dict, pals: dict, *, aceita=None, varias: bool = False,
           passadas: int = PASSADAS_MAX) -> dict:
    """O laço inteiro, NO LUGAR. -> o relatório gravado em `origem.regua_portao` ({"passadas", "acoes", "restam"}; vazio quando a
    vista do portão não reprova nada e o EDL fica como veio)."""
    rel: dict = {"passadas": 0, "acoes": [], "restam": []}
    if not edl.get("voz") or not envs:
        return rel
    if aceita is not None:
        # a régua do diálogo ouve a voz (assinatura): a mesma ponta no mesmo ponto não é medida de novo a cada passada
        real, memo = aceita, {}

        def aceita(v: dict, onde: str):
            from motor.etapas.qa import fala_cortada as FC
            k = (v.get("id"), v.get("fonte"), onde, round(float(v["s0"]), 3), round(FC.fim_na_fonte(v), 3))
            if k not in memo:
                memo[k] = real(v, onde)
            return memo[k]
    vista = vista_do_portao(edl, envs, offs, pals)
    probs = reprovadas(vista, envs, offs, pals, aceita)
    if not probs:
        return rel
    original = copy.deepcopy(edl)
    edl.clear()
    edl.update(vista)
    marcar(edl, "régua do portão no resolvedor: os cortes pelo som entram aqui")
    tentou: dict = {}
    degraus = DEGRAUS[:max(1, min(int(passadas), len(DEGRAUS)))]
    # cada degrau no máximo uma vez por ponta e no máximo PASSADAS_TOTAL_MAX passadas no filme: termina sempre, com custo limitado
    for _ in range(min(len(degraus) * len(probs) + 4 * len(degraus), PASSADAS_TOTAL_MAX)):
        alvo = None
        for p in probs:
            v = next((q for q in edl.get("voz") or [] if q.get("id") == p["id"]), None)
            feitos = tentou.setdefault(_chave(v, p), []) if v is not None else degraus
            if v is not None and any(d not in feitos for d in degraus):
                alvo = (p, v, feitos)
                break
        if alvo is None:
            break
        p, v, feitos = alvo
        rel["passadas"] += 1
        for d in degraus:
            if d in feitos:
                continue
            feitos.append(d)
            r = _FUNCOES[d](edl, v, p, envs, offs, pals, varias)
            if r and not r.get("recusa"):
                rel["acoes"].append({"id": v["id"], "fala": v.get("fala"), "fonte": v.get("fonte"), "ponta": p["onde"], "degrau": d,
                                     "motivo": str(p.get("motivo") or "")[:240], **{k: x for k, x in r.items() if k != "aviso"}})
                break
            if r and r.get("recusa"):
                rel.setdefault("recusas", []).append({"id": v["id"], "degrau": d, "motivo": r["recusa"]})
        probs = reprovadas(edl, envs, offs, pals, aceita)        # re-mede tudo depois de cada degrau
        if not probs:
            break
    if not rel["acoes"]:
        # nenhum degrau serviu: o EDL volta a ser o que o resolvedor fez (a montagem ajusta como sempre e o portão segura como
        # antes); só o relatório fica, com o que a vista do portão reprova
        edl.clear()
        edl.update(original)
    rel["restam"] = [{k: p.get(k) for k in ("id", "onde", "t", "fonte", "s", "palavra", "motivo", "regua", "dialogo") if p.get(k) is not None}
                     for p in probs]
    return rel


def para_reprovaveis(edl: dict, rel: dict) -> list[dict]:
    """`cortes_vale.reprovaveis` depois do laço: fica o que a régua do resolvedor já tinha (menos as pontas que o laço mexeu ou
    tirou) e o que a régua do portão ainda reprova, na forma que o portão lê (`prevoo.anotar_reprovaveis`: fonte, ponta, s a até
    0,3 s; só anota o que o portão de fato segurar)."""
    vz = {v.get("id"): v for v in edl.get("voz") or []}
    restam = rel.get("restam") or []
    antes = ((edl.get("origem") or {}).get("cortes_vale") or {}).get("reprovaveis") or []
    # revisão 18/12: a régua do resolvedor fica (ela tem a régua 4 pessimista, que esta não tem); só sai a ponta que o laço mexeu
    # (o ponto antigo não existe mais) e a da peça que saiu
    mexidas = []
    for a in rel.get("acoes") or []:
        des = a.get("de") if isinstance(a.get("de"), list) else [a.get("de")]
        for d in des:
            if isinstance(d, (int, float)):
                mexidas.append((a.get("fonte"), None if a.get("degrau") == "tirar" else a.get("ponta"), float(d)))

    def _mexida(r: dict) -> bool:
        try:
            s = float(r.get("s"))
        except (TypeError, ValueError):
            return False
        return any(f == r.get("fonte") and (pt is None or pt == r.get("ponta")) and abs(d - s) <= 0.3 for f, pt, d in mexidas)
    fica = [r for r in antes if isinstance(r, dict) and not _mexida(r)]
    for p in restam:
        if any(r.get("fonte") == p.get("fonte") and r.get("ponta") == p.get("onde") and abs(float(r.get("s") or 0) - float(p.get("s") or -99)) <= 0.3
               for r in fica):
            continue
        fica.append({"fala": (vz.get(p.get("id")) or {}).get("fala"), "ponta": p.get("onde"), "fonte": p.get("fonte"),
                     "s": p.get("s"), "motivo": f"[régua do portão] {p.get('motivo')}"})
    return fica
