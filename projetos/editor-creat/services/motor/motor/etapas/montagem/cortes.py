"""Corte de fala pelo SOM, dentro da montagem (onda 4, item 2, D44): passo `montagem.cortes`, depois de `fatos.revisar` e antes
de o render ser reaproveitado ou refeito.

Por que existe (Super Kal Black, 26/11): o resolvedor corta no fim de palavra do Whisper, que marca o fim de 0,1 a 0,5 s antes
de a voz acabar, e a conferência segurava a versão em `fala_cortada`. A ferramenta `ajustar_cortes` resolvia, mas era só à mão
e alongava o filme a cada rodada (provado no teste 2.1: 2,11 s -> 2,14 s na segunda rodada, com o corte reprovado nas duas).

A causa: o respiro novo era `fim + min(0,09; pausa - 0,13)` com piso de 30 ms. Com pausa curta, o corte ficava a 30 ms do fim
da voz; na rodada seguinte `fim_da_fala` via a voz "soando" nos 60 ms antes do corte, achava o fim no próprio corte e somava
mais 30 ms. Quando o corte passava de 60 ms do fim, a palavra seguinte a menos de 120 ms parecia "voz retomando" (oclusão) e
o fim pulava para o fim da PRÓXIMA palavra. Correção, em duas partes juntas (a marca sozinha esconderia o defeito; a correção
sozinha não protege de quem edita o EDL):

1. Causa: só mexe na ponta (fim ou começo) que REPROVA na régua 1 da conferência (`qa.fala_cortada.conferir_pecas`, com
   `audio_fala.corte_final_ok`/`corte_inicial_ok` no envelope do arquivo inteiro da fonte a 16 kHz, igual à conferência). O
   fim novo é escolhido para PASSAR nessa régua: pelo menos 50 ms depois do fim da voz e pelo menos 130 ms antes da voz
   voltar. Pausa curta demais para as duas coisas: corta no meio da pausa e anota "OUVIR". O fim nunca passa do começo da
   palavra seguinte da transcrição (nada de comer a próxima palavra). Corte que já passa fica como está.
2. Marca: `edl.origem.cortes_audio.voz` = hash da lista de voz DEPOIS do ajuste. Rodar de novo com a mesma voz não faz nada.

`qa.cortes_confirmados` (ouvido pelo diretor) continua intocado. Peças vizinhas da mesma fonte só viram uma quando uma das
pontas mexidas encosta na outra (< 0,30 s na fonte): o aperto de pausa do resolvedor fica como ele fez. O resto do filme
(planos, blocos, motion, legendas, fx, sfx, sons reais, logos, trilha e faixas) passa por um mapa de tempo antigo -> novo.
Música com UMA emenda acompanha a duração nova quando a música tem sobra; com várias emendas, aviso para conferir a emenda.
Qualquer falha (fonte sem áudio, exceção): o EDL fica como veio e o relatório diz por quê. A conferência continua sendo a régua.
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib

import numpy as np

from motor import audio_fala as AF
from motor.etapas.montagem import voz as VZ

ALGO = "cortes-2"
SR = 16000                  # o mesmo da conferência (qa/fala_cortada.SR_FALA): a decisão de quem corta bate com a de quem confere
RESPIRO = 0.09              # respiro preferido depois do fim da voz
FOLGA_MIN = 0.05            # corte_final_ok reprova voz nos 40 ms antes do corte: 50 ms dá a margem de um quadro do envelope
SILENCIO_DEPOIS = 0.13      # corte_final_ok reprova voz voltando em até 120 ms: 130 ms dá a margem
JUNTAR = 0.30               # pontas mexidas da mesma fonte mais próximas que isto viram uma peça só
PRE = 0.05
LONGE = 0.6                 # fim da voz a mais que isto do corte: é outra frase colada, corta no vale
PAUSA_MIN = 0.13            # silêncio em volta do corte a partir disto é pausa entre palavras, não oclusão (oclusão: até ~100 ms)
NOTAS_MAX = 20
PAUSA_FRASE = 0.16          # 27/11: 150 ms da conferência (audio_fala.comeco_colado) + um passo do envelope
ESTENDER_MAX = 1.6          # 27/11: "deixa a frase terminar" anda no máximo isto para frente, até uma pausa de verdade


# ------------------------------------------------------------------ marca
def hash_voz(voz: list[dict]) -> str:
    """Assinatura da lista de voz (só o que define o corte): ids, fontes e tempos, na ordem do filme."""
    chave = [[v.get("id"), v.get("fonte"), round(float(v["s0"]), 3), round(float(v["s1"]), 3), round(float(v["t0"]), 3),
              round(float(v["t1"]), 3), round(float(v.get("vel", 1.0) or 1.0), 4)] for v in sorted(voz, key=lambda v: v["t0"])]
    return hashlib.sha256(json.dumps(chave).encode()).hexdigest()[:16]


def ja_ajustado(edl: dict) -> bool:
    m = (edl.get("origem") or {}).get("cortes_audio") or {}
    return m.get("algo") == ALGO and m.get("voz") == hash_voz(edl.get("voz") or [])


# ------------------------------------------------------------------ leitura das fontes
def envelopes(edl: dict, fontes, cfg=None) -> tuple[dict, dict]:
    """{fonte: envelope a 16 kHz do arquivo inteiro} e {fonte: offset}, como a conferência (qa/fala_cortada.envelope_fonte)."""
    from motor.etapas.montagem.comum import ler_audio
    envs, offs = {}, {}
    vad = AF.contrato_onda6(edl)       # 16/12 (fechamento da onda 6): Silero só no EDL resolvido com ele; antigo ouve por volume
    for fid in sorted({v["fonte"] for v in edl.get("voz") or []}):
        x = ler_audio(fontes.audio(fid), sr=SR, cfg=cfg)
        envs[fid] = AF.envelope(x, SR, vad=vad)
        offs[fid] = float(fontes.offset(fid))
    return envs, offs


def palavras(fontes, fid: str) -> list:
    """Palavras da transcrição da fonte (analise.json ao lado do áudio); sem análise (clipe pronto): []."""
    try:
        arq = pathlib.Path(fontes.audio(fid)).parent / "analise.json"
        if not arq.exists():
            return []
        from motor.etapas.resolvedor import palavras_do_arquivo
        return palavras_do_arquivo(json.loads(arq.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 - sem transcrição, vale só o som
        return []


# ------------------------------------------------------------------ régua: o que reprova hoje
def reprovadas(voz: list[dict], envs: dict, offs: dict) -> set[tuple[str, str]]:
    """{(id, "fim"|"inicio")} que a régua 1 da conferência reprova (a mesma função, não uma cópia)."""
    from motor.etapas.qa.fala_cortada import conferir_pecas
    return {(p["id"], p["onde"]) for p in conferir_pecas(voz, envs, offs)}


def _fim_novo(env: dict, s1: float, teto: float | None) -> tuple[float, str]:
    """Fim (tempo do arquivo) que passa em corte_final_ok, ou o melhor possível com a nota do porquê."""
    f = AF.fim_da_fala(env, s1, silencio=0.08)
    if f["retoma"] and not f["soando"]:
        # corte num silêncio com a voz voltando logo depois: oclusão de "t/p/k" (até ~100 ms) ou a PAUSA entre duas palavras
        # (o corte que uma rodada anterior pôs no meio de uma pausa curta). Na pausa, estender comeria a palavra seguinte.
        e, lim = env["db"], env["limiar"]
        j = min(len(e), int(round(s1 / AF.PASSO)))
        a, b = j, j
        while a > 0 and e[a - 1] <= lim:
            a -= 1
        while b < len(e) and e[b] <= lim:
            b += 1
        if (b - a) * AF.PASSO >= PAUSA_MIN:
            # pausa que cabe a folga depois da voz E o silêncio antes da próxima palavra: o corte anda o mínimo para dentro dela
            # (antes ficava onde estava, perto da palavra seguinte, e a conferência segurava a versão por fala_cortada)
            lo, hi = a * AF.PASSO + FOLGA_MIN, b * AF.PASSO - SILENCIO_DEPOIS
            if teto is not None:
                hi = min(hi, teto)
            if hi >= lo:
                novo = round(float(np.clip(s1, lo, hi)), 3)
                return novo, f"corte numa pausa de {(b - a) * 10:.0f} ms: {'fica' if abs(novo - s1) < 1e-4 else f'anda {novo - s1:+.2f} s'} dentro da pausa"
            return s1, f"corte numa pausa de {(b - a) * 10:.0f} ms com a palavra seguinte logo depois: fica, OUVIR"
    if f["fim"] is None or f["fim"] - s1 > LONGE:
        return max(s1, f["vale"]), "fim no vale (palavra seguinte colada): OUVIR"
    if teto is not None and f["fim"] > teto + 0.03:
        # o "fim" achado é o da PRÓXIMA palavra (a voz voltou antes de calar): corta no ponto mais baixo antes dela
        a, b = int(round(s1 / AF.PASSO)), int(round(max(s1 + 0.02, teto) / AF.PASSO))
        e = env["db"]
        vale = (a + int(np.argmin(e[a:b]))) * AF.PASSO if b > a and b <= len(e) else s1
        return max(s1, round(vale, 3)), "palavra seguinte colada na transcrição: corte no vale, OUVIR"
    lo, hi = f["fim"] + FOLGA_MIN, f["fim"] + f["pausa"] - SILENCIO_DEPOIS
    if teto is not None:
        hi = min(hi, teto)
    if hi >= lo:
        return max(s1, round(max(lo, min(f["fim"] + RESPIRO, hi)), 3)), f"fim +{max(s1, max(lo, min(f['fim'] + RESPIRO, hi))) - s1:.2f}"
    meio = f["fim"] + max(0.0, f["pausa"]) / 2
    return max(s1, round(meio, 3)), f"pausa de {f['pausa'] * 1000:.0f} ms antes da palavra seguinte: corte no meio, OUVIR"


def _deixar_terminar(env: dict, s1: float, limite: float | None = None) -> float | None:
    """27/11 (Bastidores Super Kal, V1-V3 seguradas por fala_cortada): quando a palavra seguinte vem colada e não há como
    cortar sem partir a fala, a frase segue até a primeira PAUSA de verdade (até ESTENDER_MAX s), e o corte vai para dentro
    dela, desde que passe na mesma régua da conferência. `limite` (tempo do arquivo): não passa daqui (outra peça da mesma
    fonte começa ali; repetir fala é pior). None = não achou."""
    e, lim, P = env["db"], env["limiar"], AF.PASSO
    j = max(0, int(round(s1 / P)))
    fim = min(len(e), j + int(round(ESTENDER_MAX / P)))
    k = j
    while k < fim:
        if e[k] > lim:
            k += 1
            continue
        a = k
        while k < len(e) and e[k] <= lim:
            k += 1
        if (k - a) * P < PAUSA_MIN + FOLGA_MIN:
            continue
        for cand in (a * P + RESPIRO, a * P + FOLGA_MIN + 0.02, (a + k) * P / 2):
            cand = round(cand, 3)
            if cand <= s1 or cand > (k * P - SILENCIO_DEPOIS) + 1e-6 or (limite is not None and cand > limite):
                continue
            if AF.corte_final_ok(env, cand)[0]:
                return cand
        if limite is not None and a * P > limite:
            return None
    return None


def _dentro_de_palavra(pal: list, t: float, folga: float = 0.03) -> bool:
    """`t` (tempo do arquivo) cai no meio de uma palavra da transcrição (com folga nas pontas, que o Whisper marca solto)?"""
    return any(w[0] + folga < t < w[1] - folga for w in pal or [])


def _deixar_comecar(env: dict, s0: float, limite: float | None = None, pal: list | None = None) -> float | None:
    """Espelho de _deixar_terminar para o COMEÇO (27/11, V4 dos Bastidores: «E | você», «… | Aqui»): quando a peça começa
    colada no fim de outra fala e não há corte limpo ali, ela volta até a primeira PAUSA de verdade antes (até ESTENDER_MAX s)
    e começa logo antes da voz, desde que passe em corte_inicial_ok. `limite` (tempo do arquivo): não volta antes daqui (outra
    peça da mesma fonte termina ali; repetir fala é pior). None = não achou."""
    e, lim, P = env["db"], env["limiar"], AF.PASSO
    j = min(len(e) - 1, max(0, int(round(s0 / P))))
    ini = max(0, j - int(round(ESTENDER_MAX / P)))
    k = j
    while k > ini:
        if e[k - 1] > lim:
            k -= 1
            continue
        b = k                                      # a voz volta em b*P; o silêncio vai de a*P até b*P
        while k > 0 and e[k - 1] <= lim:
            k -= 1
        a = k
        if (b - a) * P < PAUSA_FRASE - 1e-9:        # pausa de frase: comeco_colado pede 150 ms (Bastidores real: 160 ms)
            continue
        for cand in (b * P - PRE, b * P - 0.03, (a + b) * P / 2):
            cand = round(cand, 3)
            if cand >= s0 or cand < a * P + 0.02 or (limite is not None and cand < limite) or _dentro_de_palavra(pal, cand):
                continue
            if AF.corte_inicial_ok(env, cand)[0]:
                return cand
        if limite is not None and b * P < limite:
            return None
    return None


def _inicio_novo(env: dict, s0: float, pal: list) -> tuple[float, str | None]:
    """Começo (tempo do arquivo) para o corte que reprova em corte_inicial_ok (a regra da ferramenta ajustar_cortes)."""
    if AF.comeco_colado(env, s0) is not None and not (AF._pico(env["db"], s0 - 0.06, s0) > env["limiar"]):
        return s0, "começo colado em outra fala (resto de palavra?): OUVIR"
    i = AF.inicio_da_fala(env, s0)
    ws = [w for w in pal if w[0] >= s0 - 0.05]
    w0 = ws[0][0] if ws else s0
    if i["inicio"] is not None and i["inicio"] >= w0 - 0.25:
        return round(max(0.0, i["inicio"] - PRE), 3), f"começo -{s0 - max(0.0, i['inicio'] - PRE):.2f}"
    return round(i["vale"], 3), "começo no vale (palavra anterior colada): OUVIR"


def novos_limites(edl: dict, envs: dict, offs: dict, pals: dict | None = None, forcar: dict | None = None) -> list[dict]:
    """Peças de voz (ordem do filme) com `_s0`/`_s1` novos (tempo da fonte, como no EDL), `_nota` e `_mexeu` ("fim"/"inicio").
    Só a ponta reprovada na régua 1 muda; `forcar` = {id: {"s0", "s1"}} põe o ponto escolhido por quem ouviu."""
    pals = pals or {}
    vz = sorted(copy.deepcopy(edl["voz"]), key=lambda v: v["t0"])
    ruins = reprovadas(vz, envs, offs)
    confirmados = set((edl.get("qa") or {}).get("cortes_confirmados") or [])
    for v in vz:
        v["_s0"], v["_s1"], v["_nota"], v["_mexeu"] = v["s0"], v["s1"], [], set()
        if v["id"] in confirmados:
            if (v["id"], "fim") in ruins or (v["id"], "inicio") in ruins:
                v["_nota"].append("corte confirmado de ouvido: não mexe")
            continue
        env, off = envs[v["fonte"]], float(offs.get(v["fonte"], 0.0))
        pal = pals.get(v["fonte"]) or []
        if (v["id"], "fim") in ruins:
            from motor.etapas.qa.fala_cortada import fim_na_fonte
            fim = fim_na_fonte(v)
            prox = next((w[0] for w in pal if w[0] >= fim + 0.02), None)          # começo da palavra seguinte (tempo do arquivo)
            teto = (prox - off - 0.02) if prox is not None else None
            s1n, nota = _fim_novo(env, fim - off, teto)
            if "OUVIR" in nota:
                outros = [o["s0"] - off for o in vz if o is not v and o["fonte"] == v["fonte"] and o["s0"] - off > fim - off + 0.05]
                ext = _deixar_terminar(env, fim - off, (min(outros) - 0.05) if outros else None)
                if ext is not None and ext > s1n:
                    s1n, nota = ext, f"frase completa até a pausa: +{ext - (fim - off):.2f} s"
            v["_s1"] = round(s1n + off, 3)
            if abs(v["_s1"] - v["s1"]) > 1e-4:
                v["_mexeu"].add("fim")
            v["_nota"].append(nota)
        if (v["id"], "inicio") in ruins:
            s0n, nota = _inicio_novo(env, v["s0"] - off, pal)
            if nota and "OUVIR" in nota:
                antes = [o["s1"] - off for o in vz if o is not v and o["fonte"] == v["fonte"] and o["s1"] - off < v["s0"] - off - 0.05]
                pal_f = [(w[0] - off, w[1] - off) for w in pal if len(w) > 1]
                ext = _deixar_comecar(env, v["s0"] - off, (max(antes) + 0.05) if antes else None, pal_f)
                if ext is not None and ext < s0n:
                    s0n, nota = ext, f"frase desde o começo, depois da pausa: -{(v['s0'] - off) - ext:.2f} s"
            v["_s0"] = round(s0n + off, 3)
            if abs(v["_s0"] - v["s0"]) > 1e-4:
                v["_mexeu"].add("inicio")
            if nota:
                v["_nota"].append(nota)
        if forcar and v["id"] in forcar:
            for lado in ("s0", "s1"):
                if lado in forcar[v["id"]]:
                    v["_" + lado] = float(forcar[v["id"]][lado])
                    v["_mexeu"].add("fim" if lado == "s1" else "inicio")
                    v["_nota"].append(f"{lado} forçado em {v['_' + lado]:.2f}")
    return vz


# ------------------------------------------------------------------ o filme se reacomoda
def _pode_juntar(g: dict, v: dict) -> bool:
    ult = g["pecas"][-1]
    mexida = "fim" in ult["_mexeu"] or "inicio" in v["_mexeu"] or g.get("_forcar_juntar")
    return (g["fonte"] == v["fonte"] and abs(g["vel"] - v["vel"]) < 1e-6 and v["_s0"] - g["_s1"] < JUNTAR
            and v["s0"] >= ult["s1"] - 0.03 and v.get("ganho_db", 0) == g["ganho_db"] and bool(mexida))


PLANO_MAX_CINETICO = 3.8
PLANO_ALVO_CINETICO = 2.8
PLANO_MAX_CINEMA = 5.0      # os mesmos do resolvedor (PLANO_MAX_CINEMA, PLANO_ALVO_CINEMA)
PLANO_ALVO_CINEMA = 4.0


def reenquadrar_longos(planos: list[dict], maximo: float = None, alvo: float = None, salto: float = 1.14, efeitos=None) -> list[dict]:
    """01/12 (estilo cinético): a junção de frases vizinhas da mesma fonte (`aplicar`) recriava plano de 7 s. Plano de fala que passa de
    3,8 s é cortado em partes de ~2,8 s com salto de escala (1,0 <-> +14%) sobre a MESMA fonte: a imagem corta, o som não muda.
    Estilo cinema: maximo 5,0, alvo 4,0 e salto 1,0 (cada parte recomeça o push-in lento 1,00 -> 1,06 do plano).
    23/12: a rampa, o fundo da cena, o flash e o tremor são divididos entre as partes (`conserto_local._parte`; antes cada parte
    repetia o movimento inteiro). `efeitos`: os do filme, já no tempo dos planos; o do plano partido passa para uma das partes."""
    from motor.etapas.conserto_local import _efeito_num_lado, _parte
    maximo = PLANO_MAX_CINETICO if maximo is None else maximo
    alvo = PLANO_ALVO_CINETICO if alvo is None else alvo
    out = []
    for p in planos:
        dur = p["t1"] - p["t0"]
        if dur <= maximo or p.get("janela"):
            out.append(p)
            continue
        n = max(2, round(dur / alvo))
        partes = []
        for k in range(n):
            q = _parte(p, k, p["t0"] + dur * k / n, p["t0"] + dur * (k + 1) / n)
            q["id"] = f"{p['id']}r{k}"
            if "enquadre" in p:                                 # o enquadre recomeça em cada parte, de propósito
                q["enquadre"] = copy.deepcopy(p["enquadre"])
            if k % 2 == 1 and q.get("enquadre") and abs(salto - 1.0) > 1e-9:
                q["enquadre"] = [[kf[0], round(kf[1] * salto, 4), *kf[2:]] for kf in q["enquadre"]]
            partes.append(q)
        for ef in efeitos or []:
            if isinstance(ef, dict) and ef.get("plano") == p["id"]:
                _efeito_num_lado(ef, partes)
        out += partes
    return out


def _n(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def remapear_tempos_props(props: dict, f) -> None:
    """02/12: os tempos ABSOLUTOS das props (do filme, não da camada) andam junto com a camada quando o filme se reacomoda:
    `tempos` [t, ...] (cartao_tipo), `letras` [[t, letra], ...] e `toque`/`segue` (segue_perfil) e qualquer prop «t_*» (número
    ou lista de números). Antes só `de`/`ate` andavam e as letras ficavam onde estavam (pegou no pré-voo: 18 s fora da camada)."""
    if not isinstance(props, dict):
        return
    if isinstance(props.get("tempos"), list):
        props["tempos"] = [f(x) if _n(x) else x for x in props["tempos"]]
    if isinstance(props.get("letras"), list):
        props["letras"] = [[f(x[0]), *x[1:]] if isinstance(x, (list, tuple)) and x and _n(x[0]) else x for x in props["letras"]]
    for k in list(props):
        # 21/12: `corte` e `kit_de`/`kit_ate` (transição) também são tempos do filme. Sem eles a máscara era desenhada para um corte
        # que já não estava ali (Super Kal do açougue: camada em 26,06-26,46 s com o corte em 27,60 s)
        if k in ("toque", "segue", "corte", "kit_de", "kit_ate") or str(k).startswith("t_"):
            if _n(props[k]):
                props[k] = f(props[k])
            elif str(k).startswith("t_") and isinstance(props[k], list):
                props[k] = [f(x) if _n(x) else x for x in props[k]]


def tirar_repetidos(edl: dict) -> list[str]:
    """21/12 (Super Kal do açougue): o que sairia errado na tela em edições gravadas antes da correção na raiz. O mesmo efeito com o
    mesmo texto no mesmo instante fica um só; a transição com o texto cortado no meio da palavra («SÓ AQUI NO SMART SUPER K») sai, e o
    corte fica com a transição do vídeo. NO LUGAR. -> ids tirados."""
    fora, vistos = [], []
    for e in edl.get("efeitos") or []:
        if not isinstance(e, dict) or not e.get("texto") or not _n(e.get("de")) or not _n(e.get("ate")):
            continue
        chave = (e.get("tipo"), str(e["texto"]).strip().upper())
        if any(c == chave and float(e["de"]) < b and a < float(e["ate"]) for c, a, b in vistos):
            fora.append(str(e.get("id")))
        else:
            vistos.append((chave, float(e["de"]), float(e["ate"])))
    if fora:
        edl["efeitos"] = [e for e in edl["efeitos"] if not (isinstance(e, dict) and str(e.get("id")) in fora)]
        o = edl.get("origem") or {}
        if o.get("itens_pedido"):                  # o item do repetido sai junto: senão a conferência cobraria um efeito que já está no filme
            o["itens_pedido"] = [i for i in o["itens_pedido"] if not (isinstance(i, dict) and str(i.get("ref")) in fora)]
    textos = [str(p.get("texto") or p.get("titulo") or "").strip() for m in edl.get("motion") or [] if m.get("modelo") != "transicao"
              for p in [m.get("props") or {}]]
    cortadas = [m for m in edl.get("motion") or [] if m.get("modelo") == "transicao" and (m.get("props") or {}).get("hf")
                and any(t.startswith(x) and t[len(x):len(x) + 1].isalnum() for x in [str((m.get("props") or {}).get("texto") or "").strip()] if x
                        for t in textos)]
    if cortadas:
        ids = {id(m) for m in cortadas}
        edl["motion"] = [m for m in edl["motion"] if id(m) not in ids]
        fora += [str(m.get("id")) for m in cortadas]
    return fora


def acertar_transicoes(edl: dict) -> list[str]:
    """21/12: a transição cujo `corte` ficou fora da própria camada (edições gravadas antes de `corte` andar com o filme) volta para
    o corte de plano que está dentro dela, ou para o meio. NO LUGAR. -> ids acertados."""
    ids = []
    pontos = sorted({float(p["t0"]) for p in edl.get("planos") or []})
    for m in edl.get("motion") or []:
        pr = m.get("props")
        if m.get("modelo") != "transicao" or not isinstance(pr, dict) or not _n(pr.get("corte")):
            continue
        de, ate, meio = float(m["de"]), float(m["ate"]), (float(m["de"]) + float(m["ate"])) / 2
        if de - 1e-3 <= float(pr["corte"]) <= ate + 1e-3:
            continue
        dentro = [t for t in pontos if de < t < ate]
        pr["corte"] = round(min(dentro, key=lambda t: abs(t - meio)) if dentro else meio, 3)
        ids.append(str(m.get("id")))
    return ids


def aplicar(edl: dict, vz: list[dict], duracao_musica=None, juntar_tudo: bool = False) -> tuple[dict, list[dict], list[str]]:
    """EDL novo (cópia), relatório por peça e avisos. `duracao_musica(chave) -> s | None` deixa a emenda única acompanhar."""
    antigo_dur = edl["duracao"]
    grupos: list[dict] = []
    for v in vz:
        g = grupos[-1] if grupos else None
        if g and (_pode_juntar(g, v) or (juntar_tudo and g["fonte"] == v["fonte"] and abs(g["vel"] - v["vel"]) < 1e-6
                                         and v["_s0"] - g["_s1"] < JUNTAR and v["s0"] >= g["pecas"][-1]["s1"] - 0.03
                                         and v.get("ganho_db", 0) == g["ganho_db"])):
            g["_s1"] = max(g["_s1"], v["_s1"])
            g["pecas"].append(v)
            g["texto"] = ((g.get("texto") or "") + " " + (v.get("texto") or "")).strip() or None
            if v.get("abafa"):                       # 22/12: o volume baixado (tempo da fonte) vai junto com a peça que se juntou
                g["abafa"] = [*(g.get("abafa") or []), *v["abafa"]]
        else:
            grupos.append({**{k: v[k] for k in v if not k.startswith("_")}, "_s0": v["_s0"], "_s1": v["_s1"], "pecas": [v],
                           "ganho_db": v.get("ganho_db", 0)})
    # tempo novo de cada grupo, mantendo os intervalos (o pequeno só encolhe o que ESTA rodada acrescentou, até 80 ms)
    # 01/12: e nunca por cima da anterior. Peça que vinha sobreposta (vão negativo) começa onde a anterior acaba: a montagem da voz
    # SOMA peças sobrepostas (voz em dobro, pico alto); empurrar não corta palavra nenhuma, o resto do filme anda junto pelo mapa
    sobrepostas: list[str] = []
    t = None
    for k, g in enumerate(grupos):
        p0 = g["pecas"][0]
        if t is None:
            t0 = max(0.0, p0["t0"] - max(0.0, p0["s0"] - g["_s0"]) / g["vel"])
        else:
            ant = grupos[k - 1]["pecas"][-1]
            vao = p0["t0"] - ant["t1"]
            ganho = (max(0.0, grupos[k - 1]["_s1"] - ant["s1"]) + max(0.0, p0["s0"] - g["_s0"])) / g["vel"]
            t0 = t + (vao if vao > 0.4 or ganho <= 0 else max(0.03, vao - min(0.08, ganho)))
            if t0 < t - VZ.SOBREPOE_TOL:
                sobrepostas.append(f"voz {g['id']} começava {t - t0:.2f} s antes do fim de {grupos[k - 1]['id']}: foi para depois "
                                   "dela (sobreposta, a voz sairia em dobro)".replace(".", ","))
            t0 = max(t0, t)
        g["_t0"] = round(t0, 4)
        g["_t1"] = round(t0 + (g["_s1"] - g["_s0"]) / g["vel"], 4)
        t = g["_t1"]
    # mapa antigo -> novo (âncoras: começo e fim de cada peça antiga)
    olds, news = [], []
    for g in grupos:
        for p in g["pecas"]:
            for s, tt in ((p["s0"], p["t0"]), (p["s1"], p["t1"])):
                olds.append(tt)
                news.append(float(np.clip(g["_t0"] + (s - g["_s0"]) / g["vel"], g["_t0"], g["_t1"])))
    if olds and olds[0] > 0:
        olds.insert(0, 0.0)
        news.insert(0, max(0.0, news[0] - olds[1]))
    fim_novo = (news[-1] + (antigo_dur - olds[-1])) if olds else antigo_dur
    olds.append(antigo_dur + 1e-6)
    news.append(fim_novo)
    olds_a, news_a = np.maximum.accumulate(np.array(olds)), np.maximum.accumulate(np.array(news))

    def f(tt: float) -> float:
        if tt >= olds_a[-1]:
            return round(float(news_a[-1] + (tt - olds_a[-1])), 4)
        return round(float(np.interp(tt, olds_a, news_a)), 4)

    def ini(tt: float) -> float:
        """21/12 (Super Kal do açougue: 1,39 s de tela preta na abertura): o que começa no quadro 0 continua no quadro 0. A primeira
        fala que volta até a pausa empurrava o filme inteiro, inclusive o primeiro plano, e a abertura ficava sem imagem."""
        return 0.0 if tt <= 1e-3 else f(tt)

    novo = copy.deepcopy(edl)

    def grupo_sinc(pl):
        melhor, cob = None, 0.0
        for g in grupos:
            for p in g["pecas"]:
                a, b = max(pl["t0"], p["t0"]), min(pl["t1"], p["t1"])
                if b - a > cob and pl["fonte"] == p["fonte"]:
                    tm = (a + b) / 2
                    if abs((pl["s0"] + (tm - pl["t0"]) * pl.get("vel", 1.0)) - (p["s0"] + (tm - p["t0"]) * p["vel"])) < 0.25:
                        melhor, cob = g, b - a
        return melhor
    for pl in novo["planos"]:
        g = grupo_sinc(pl)
        t0n, t1n = ini(pl["t0"]), f(pl["t1"])
        if g is not None:
            pl["s0"] = round(max(0.0, g["_s0"] + (t0n - g["_t0"]) * g["vel"]), 4)
        elif t0n < f(pl["t0"]) - 1e-3 and not pl.get("rampa"):          # abertura esticada para trás: o take anda junto
            pl["s0"] = round(max(0.0, pl["s0"] - (f(pl["t0"]) - t0n) * float(pl.get("vel", 1.0) or 1.0)), 4)
        pl["t0"], pl["t1"] = t0n, t1n
    novo["planos"] = [p for p in novo["planos"] if p["t1"] - p["t0"] > 0.02]
    novo["voz"] = []
    for g in grupos:
        v = {k: g[k] for k in g if not k.startswith("_") and k != "pecas"}
        v.update(s0=g["_s0"], s1=g["_s1"], t0=g["_t0"], t1=g["_t1"])
        novo["voz"].append(v)
    for b in novo.get("blocos", []):
        b["t0"], b["t1"] = ini(b["t0"]), f(b["t1"])
    for m in novo.get("motion", []):
        m["de"], m["ate"] = ini(m["de"]), f(m["ate"])
        for it in (m.get("props") or {}).get("itens", []) or []:
            if isinstance(it, dict) and "t" in it:
                it["t"] = f(it["t"])
        remapear_tempos_props(m.get("props") or {}, f)
    for ef in novo.get("efeitos") or []:                 # 18/12: os efeitos-assinatura (onda 11) andam com o filme, como em
        if isinstance(ef, dict) and "de" in ef and "ate" in ef:   # `conserto_local._tirar_janela`
            ef["de"], ef["ate"] = ini(ef["de"]), f(ef["ate"])
    if (edl.get("legendas") or {}).get("modelo") == "legenda_cinetica":
        novo["planos"] = reenquadrar_longos(novo["planos"], efeitos=novo.get("efeitos"))
    elif (edl.get("legendas") or {}).get("modelo") == "legenda_cinema":
        novo["planos"] = reenquadrar_longos(novo["planos"], PLANO_MAX_CINEMA, PLANO_ALVO_CINEMA, 1.0, novo.get("efeitos"))
    for it in (novo.get("origem") or {}).get("itens_pedido") or []:   # 18/12 (prova 8): o tempo pedido anda junto (o efeito
        if isinstance(it, dict) and isinstance(it.get("quando"), list) and len(it["quando"]) == 2 \
                and all(isinstance(x, (int, float)) for x in it["quando"]):   # andava ~1 s e o item caía "fora do tempo pedido")
            it["quando"] = [ini(it["quando"][0]), f(it["quando"][1])]
    for lista in ("fx", "sfx"):
        for x in novo.get(lista, []):
            x["t"] = ini(x["t"])
    for s in novo.get("sons_reais") or []:
        s["t0"], s["t1"] = ini(s["t0"]), f(s["t1"])
    leg = novo.get("legendas") or {}
    if "palavras" in leg:
        # 22/12: a pontuação da frase mora no 5º campo da palavra (`*w[2:]`) e anda com ela; o que ainda é guardado pelo relógio
        # (o trecho da voz de trás, o aperto da letra por plano) vai pelo mesmo mapa. Antes as palavras andavam 0,2 a 0,5 s e a
        # marca ficava no tempo velho: a página voltava a quebrar no meio da frase («é tenho», «ml 49 centavos chega»)
        leg["palavras"] = [[f(w[0]), f(w[1]), *w[2:]] for w in leg.get("palavras", [])]
    for campo in ("vozes", "dialogo"):
        if isinstance(leg.get(campo), list):
            leg[campo] = [[f(v[0]), f(v[1])] for v in leg[campo]]
    if isinstance(leg.get("aperto_trechos"), list):
        leg["aperto_trechos"] = [[ini(x[0]), f(x[1]), *x[2:]] for x in leg["aperto_trechos"] if f(x[1]) - ini(x[0]) > 0.05]
    for lg in (novo.get("qa") or {}).get("logos", []):
        lg["t"] = f(lg["t"])
    avisos: list[str] = list(sobrepostas)
    novo["duracao"] = round(fim_novo, 4)
    tr = novo.get("trilha") or {}
    if tr.get("acorde_final"):
        tr["acorde_final"] = f(tr["acorde_final"])
    if tr.get("cala"):                                       # 22/12: o silêncio da música na piada anda com a fala
        tr["cala"] = [[f(x[0]), f(x[1])] for x in tr["cala"] if f(x[1]) - f(x[0]) > 0.3]
    for fx_ in tr.get("faixas") or []:
        fx_["entra_em"] = max(0.0, ini(fx_["entra_em"]))
        if isinstance(fx_.get("troca_em"), (int, float)):
            fx_["troca_em"] = f(fx_["troca_em"])
    if tr.get("emendas"):
        tr["emendas"] = [[ini(e[0]), *e[1:]] for e in tr["emendas"]]
        delta = novo["duracao"] - antigo_dur
        if len(tr["emendas"]) == 1 and abs(delta) > 1e-3:
            e = tr["emendas"][0]
            dm = duracao_musica(tr.get("chave")) if (duracao_musica and tr.get("chave")) else None
            if dm is not None and e[2] + delta <= dm - 0.05:
                e[2] = round(e[2] + delta, 4)
            elif delta > 0:
                avisos.append(f"a música não tem sobra para os {delta:.2f} s a mais: confira o fim da música".replace(".", ","))
        elif len(tr["emendas"]) > 1 and abs(delta) > 1e-3:
            ems = ", ".join(f"{int(e[0]) // 60}:{int(e[0]) % 60:02d}" for e in tr["emendas"][1:4])
            avisos.append(f"a música foi emendada por compasso; confira a emenda aos {ems}")
    rel = []
    for g in grupos:
        ult = g["pecas"][-1]
        texto = (g.get("texto") or "").split()
        rel.append({"id": g["id"], "fonte": g["fonte"], "juntou": [p["id"] for p in g["pecas"]] if len(g["pecas"]) > 1 else [],
                    "s0": [g["pecas"][0]["s0"], g["_s0"]], "s1": [ult["s1"], g["_s1"]], "t": [g["_t0"], g["_t1"]],
                    "ultima": texto[-1] if texto else "", "primeira": texto[0] if texto else "",
                    "mexeu": sorted({x for p in g["pecas"] for x in p["_mexeu"]}),
                    "notas": [n for p in g["pecas"] for n in p["_nota"]]})
    return novo, rel, avisos


# ------------------------------------------------------------------ voz sobreposta
def separar_sobrepostas(edl: dict) -> dict:
    """01/12: nenhuma peça de voz por cima de outra no filme. Sem sobreposição, nada muda (nem a marca). Com: as peças passam por
    `aplicar` sem mexer em ponta nenhuma, que empurra a sobreposta para depois da anterior e reacomoda o resto do filme pelo mapa
    de tempo; o aviso vai para `origem.avisos` e `qa.riscos`. Ajusta `edl` NO LUGAR. Devolve {"sobrepostas", "avisos"}."""
    sob = VZ.sobreposicoes(edl.get("voz") or [])
    if not sob:
        return {"sobrepostas": [], "avisos": []}
    vz = sorted(copy.deepcopy(edl["voz"]), key=lambda v: v["t0"])
    for v in vz:
        v["_s0"], v["_s1"], v["_nota"], v["_mexeu"] = v["s0"], v["s1"], [], set()
    novo, _, avisos = aplicar(edl, vz)
    resto = VZ.sobreposicoes(novo.get("voz") or [])
    if resto:                                               # não devia: aplicar garante t0 >= t1 anterior
        avisos.append("voz ainda sobreposta depois de separar: " + ", ".join(f"{x['antes']}/{x['depois']}" for x in resto))
    marca = ((edl.get("origem") or {}).get("cortes_audio") or {}).get("voz") == hash_voz(edl.get("voz") or [])
    edl.clear()
    edl.update(novo)
    origem = edl.setdefault("origem", {})
    if marca:                                               # o corte pelo som já tinha rodado nesta lista: a marca acompanha
        origem["cortes_audio"]["voz"] = hash_voz(edl["voz"])
    origem["avisos"] = list(origem.get("avisos") or []) + [a for a in avisos if a not in (origem.get("avisos") or [])]
    qa = edl.setdefault("qa", {})
    qa["riscos"] = list(qa.get("riscos") or []) + [a for a in avisos if a not in (qa.get("riscos") or [])]
    return {"sobrepostas": sob, "avisos": avisos}


# ------------------------------------------------------------------ o passo
def ajustar_edl(edl: dict, fontes, cfg=None, *, forcar_marca: bool = False, forcar: dict | None = None) -> dict:
    """Passo `montagem.cortes`: ajusta `edl` NO LUGAR (como fatos.revisar) e devolve o relatório
    {"estado": "nada_a_fazer"|"ajustado"|"sem_mudanca"|"falhou", "n", "mexidas", "juntadas", "duracao_antes", "duracao_depois",
    "notas", "avisos", "motivo"}. `forcar_marca` ignora a marca (ferramenta com --forcar)."""
    voz = edl.get("voz") or []
    base = {"n": len(voz), "mexidas": 0, "juntadas": 0, "duracao_antes": edl.get("duracao"), "duracao_depois": edl.get("duracao"),
            "notas": [], "avisos": []}
    if not voz:
        return {**base, "estado": "nada_a_fazer", "motivo": "filme sem fala"}
    if not forcar_marca and not forcar and ja_ajustado(edl):
        return {**base, "estado": "nada_a_fazer", "motivo": "cortes já ajustados pelo som nesta lista de falas"}
    try:
        envs, offs = envelopes(edl, fontes, cfg)
        pals = {fid: palavras(fontes, fid) for fid in envs}
        vz = novos_limites(edl, envs, offs, pals, forcar=forcar)

        def dur_musica(chave):
            try:
                import soundfile as sf
                return float(sf.info(str(fontes.arquivo_qualquer(chave))).duration)
            except Exception:  # noqa: BLE001 - sem medir a música, a emenda não estica (vai aviso)
                return None
        novo, rel, avisos = aplicar(edl, vz, duracao_musica=dur_musica)
    except Exception as e:  # noqa: BLE001 - nada daqui derruba a montagem: o EDL fica como veio e a conferência julga
        return {**base, "estado": "falhou", "motivo": f"não consegui ouvir as fontes ({type(e).__name__}: {str(e)[:120]})"}
    mexidas = sum(1 for p in vz if p["_mexeu"])
    juntadas = sum(len(r["juntou"]) - 1 for r in rel if r["juntou"])
    notas = [f"{r['id']}: {'; '.join(r['notas'])}" for r in rel if r["notas"]][:NOTAS_MAX]
    if mexidas or juntadas:
        edl.clear()
        edl.update(novo)
    origem = edl.setdefault("origem", {})
    origem["cortes_audio"] = {"algo": ALGO, "voz": hash_voz(edl["voz"]), "mexidas": mexidas, "juntadas": juntadas,
                              "duracao_antes": base["duracao_antes"], "duracao_depois": edl["duracao"], "notas": notas}
    if avisos:
        origem["avisos"] = list(origem.get("avisos") or []) + [a for a in avisos if a not in (origem.get("avisos") or [])]
    return {**base, "estado": "ajustado" if (mexidas or juntadas) else "sem_mudanca", "mexidas": mexidas, "juntadas": juntadas,
            "duracao_depois": edl["duracao"], "notas": notas, "avisos": avisos, "pecas": rel, "motivo": None}


def achado(rel: dict) -> str:
    """'Cortes pelo som: 3 de 9 acertados; filme 44,2 s -> 44,6 s.' Só números da régua."""
    n, mx = rel.get("n", 0), rel.get("mexidas", 0)
    est = rel.get("estado")
    if est == "falhou":
        return f"Cortes pelo som não rodaram: {rel.get('motivo')}; a conferência ouve como o diretor cortou"
    if est == "nada_a_fazer":
        return "Filme sem fala: nada para cortar" if not n else "Cortes já acertados pelo som (nada a refazer)"
    txt = f"Cortes pelo som: {mx} de {n} acertados"
    a, d = rel.get("duracao_antes"), rel.get("duracao_depois")
    if isinstance(a, (int, float)) and isinstance(d, (int, float)) and abs(d - a) >= 0.05:
        txt += f"; filme {a:.1f} s -> {d:.1f} s".replace(".", ",")
    if rel.get("juntadas"):
        txt += f"; {rel['juntadas']} emenda(s) juntada(s)"
    ouvir = sum(1 for x in rel.get("notas") or [] if "OUVIR" in x)
    if ouvir:
        txt += f"; {ouvir} para ouvir"
    if rel.get("avisos"):
        txt += "; " + rel["avisos"][0]
    return txt
