"""frase_repetida: frase de >= 3 palavras repetida >= 3 vezes no MIX além do que o roteiro fala é defeito até prova em contrário
(lição de 17/11: "vai competir" em laço sob o filme inteiro, vindo do tom de sala). Nos stems sem voz (ambiente, som direto),
qualquer frase de 3 palavras que aparece 2 vezes já reprova. Parâmetros da memória (checagem c_frase_repetida) valem.

Diálogo (onda 4, D46, SÓ com `edl.origem.vozes == "varias"`; em "uma" e no automático nada muda): no diálogo a mesma frase
volta de verdade ("vem pro super kal" dito por um e repetido pelo outro, ou ouvido também no som direto da outra câmera) e o
`texto` das peças não conta todas. Então, no MIX, o esperado de cada frase passa a ser o MAIOR entre o roteiro e as JANELAS
DE FONTE que estão no filme (cada peça de voz de `s0` ao fim real na fonte; cada plano com som direto de `s0` a
`s0 + (t1 - t0) * vel`; janelas da mesma fonte que se sobrepõem viram uma só, para a mesma fala não contar duas vezes),
transcritas pelo MESMO transcritor da conferência (`c.transcrever_janela`: o mix e a fonte erram igual). Frase repetida que
existe nessas janelas o mesmo número de vezes não é laço; uma vez a mais já é. O stem `ambiente` NUNCA afrouxa (o tom de sala
não é diálogo). O stem `direto` só afrouxa com as janelas dos planos que a `voz_externa` aceitou como o próprio diálogo da cena
(`voz_externa.cena_do_som_direto`). Janela que não se transcreve não conta (sem prova, vale o roteiro).

15/12 (releitura do editor, onda 3: "a conferência a favor do filme"): a contagem da transcrição só ACUSA; quem reprova é o SOM.
Super Kal 15-12 (p_89aa45e10e): as 7 versões foram seguradas por «"oi oi oi" 72x no mix (roteiro tem 0x)». Ouvido de novo: nos
primeiros 6 s o Whisper entra em laço ("o, o, o, o...") em cima da música e da voz; a mesma faixa cortada em janelas curtas
transcreve a fala certa ("estamos indo para que loja agora..."). 72 repetições de 3 palavras não cabem no trecho onde a
transcrição as põe. Por isso, cada frase acusada passa por duas provas, nesta ordem:
1. Repetição impossível (`impossivel`): as palavras que a contagem pede (k + n - 1, o mínimo com as repetições coladas) não
   cabem no trecho que a própria transcrição ocupa (mais de FALA_MAX_PS palavras/s) nem no filme (MIN_PALAVRA_S por palavra).
   É alucinação da transcrição: não barra, e o detalhe diz a conta.
2. Confirmação no som (`confirmar_no_som`): um laço de voz é a MESMA janela da fonte tocada duas vezes (o "vai competir" de
   17/11 era o tom de sala em laço). Então os trechos de duas ocorrências têm a mesma forma de onda: correlação normalizada
   >= CORR_LACO (com busca de +-FOLGA_S, porque o tempo da palavra do Whisper erra). Pessoas dizendo a mesma frase, ou a
   transcrição inventando em música, não têm a mesma forma de onda. Também confirma pela estrutura do EDL
   (`janelas_repetidas`: peças de voz ou som direto da mesma fonte com o mesmo trecho de fonte tocado duas vezes).
   O som ouvido para o MIX é o barramento da fala (stems voz + direto + ambiente, sem trilha nem efeito: música tem compasso
   repetido de propósito); sem os stems, o próprio mix. Trecho sem sílaba (envelope com menos de SILABA_DB de variação: zumbido,
   tom contínuo) não é fala e não confirma laço. Sem par de ocorrências separadas para comparar: não se confirma.
   Áudio que não se lê: NÃO VERIFICADO (reprova e bloqueia, como sempre: a versão não sai sem ouvir).
"""
from collections import Counter

import numpy as np

ID, BLOQUEIA = "frase_repetida", True
CONF_STEM = 0.6      # = sons_reais.CONF_QA
# 15/12: as provas no som (ver o topo)
FALA_MAX_PS = 7.0    # palavras por segundo: acima disso, ninguém fala (fala rápida em português fica em 4 a 5)
MIN_PALAVRA_S = 0.12 # a menor palavra dita ("é", "o") dura isso: k repetições pedem pelo menos k x n x isto de filme
CORR_LACO = 0.80     # forma de onda igual (a mesma janela tocada de novo dá 0,95 a 1,0; a mesma frase dita de novo, < 0,4)
FOLGA_S = 0.35       # o tempo da palavra do Whisper erra até isso
NUCLEO_MIN_S = 0.30  # trecho comparado: pelo menos isso (palavra curta) e no máximo NUCLEO_MAX_S
NUCLEO_MAX_S = 2.0
SILABA_DB = 2.5      # envelope de 20 ms com desvio menor que isso: sem sílaba, não é fala (o mesmo limite do tom de sala difuso)
SR_SOM = 8000
PARES_MAX = 8


def janelas_direto(edl: dict, folga: float = 0.3) -> list[tuple[float, float]]:
    """Trechos do filme (s) em que o stem direto tem som: os planos com som_direto_db, com folga nas pontas."""
    return [(float(p["t0"]) - folga, float(p["t1"]) + folga) for p in edl.get("planos") or []
            if p.get("som_direto_db") is not None and p.get("t1") is not None]


def _ngramas(toks, n):
    return Counter(tuple(toks[i:i + n]) for i in range(len(toks) - n + 1))


def _params(c):
    try:
        from motor.memoria.loja import Loja
        for ch in Loja().checagens():
            if ch.get("tipo") == "frase_repetida":
                p = ch.get("params") or {}
                return int(p.get("min_palavras", 3)), int(p.get("min_vezes", 3))
    except Exception:  # noqa: BLE001
        pass
    return 3, 3


def _uniao(janelas: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list = []
    for a, b in sorted(janelas):
        if out and a <= out[-1][1] + 0.05:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def janelas_no_filme(edl: dict, planos_ids: set | None = None) -> dict[str, list[tuple[float, float]]]:
    """Função pura: fonte -> janelas de fonte (unidas) que tocam no filme: peças de voz (s0 ao fim real) e planos com som
    direto (s0 a s0 + (t1 - t0) * vel). `planos_ids` dado: só esses planos e nenhuma peça de voz (o stem direto)."""
    from motor.etapas.qa.fala_cortada import fim_na_fonte
    por: dict = {}
    if planos_ids is None:
        for v in edl.get("voz") or []:
            a, b = float(v["s0"]), fim_na_fonte(v)
            if b > a:
                por.setdefault(v["fonte"], []).append((a, b))
    for p in edl.get("planos") or []:
        if p.get("som_direto_db") is None or (planos_ids is not None and p["id"] not in planos_ids):
            continue
        a = float(p["s0"])
        b = a + (float(p["t1"]) - float(p["t0"])) * float(p.get("vel", 1.0) or 1.0)
        if b > a:
            por.setdefault(p["fonte"], []).append((a, b))
    return {f: _uniao(j) for f, j in sorted(por.items())}


def esperado_das_janelas(c, janelas: dict, n: int) -> tuple[Counter, int]:
    """n-gramas das janelas de fonte, transcritas pelo transcritor da conferência; e quantas janelas foram ouvidas."""
    tot, ouvidas = Counter(), 0
    for fid, js in janelas.items():
        for a, b in js:
            try:
                tr = c.transcrever_janela(fid, a, b)
            except Exception:  # noqa: BLE001 - janela que não se lê não conta (sem prova, vale o roteiro)
                tr = None
            if not tr or tr.get("erro"):
                continue
            ouvidas += 1
            tot += _ngramas([w[2] for w in c.palavras(tr)], n)
    return tot, ouvidas


def _maior(a: Counter, b: Counter) -> Counter:
    return Counter({k: max(a.get(k, 0), b.get(k, 0)) for k in set(a) | set(b)})


def checar(c):
    from motor.etapas.qa import normalizar
    n, vezes = _params(c)
    roteiro = " ".join(normalizar(v.get("texto") or "") for v in c.edl.get("voz", []) or [])
    if not roteiro.strip():
        roteiro = " ".join(normalizar(w[2]) for w in c.palavras_legenda())
    esperado = _ngramas(roteiro.split(), n)
    dialogo = str((c.edl.get("origem") or {}).get("vozes") or "auto") == "varias" and getattr(c, "fontes", None) is not None
    esperado_direto, nota = Counter(), ""
    if dialogo:
        ej, k_mix = esperado_das_janelas(c, janelas_no_filme(c.edl), n)
        esperado = _maior(esperado, ej)
        aceitos = set()
        if "direto" in (getattr(c, "stems", None) or {}):
            from motor.etapas.qa import voz_externa as VE
            voz = c.edl.get("voz") or []
            for p in c.edl.get("planos") or []:
                if p.get("som_direto_db") is not None:
                    try:
                        if VE.cena_do_som_direto(c, p, voz)["aceito"]:
                            aceitos.add(p["id"])
                    except Exception:  # noqa: BLE001 - sem prova de que é o diálogo: o stem direto não afrouxa para ele
                        pass
            if aceitos:
                esperado_direto, _ = esperado_das_janelas(c, janelas_no_filme(c.edl, aceitos), n)
        nota = f"; diálogo: {k_mix} janela(s) de fonte ouvida(s) no esperado do mix" + (
            f", som direto do diálogo aceito em {', '.join(sorted(aceitos))}" if aceitos else "")
    achados, ouvidos = [], {}
    fontes = [("mix", c.mix if c.mix is not None else c.final, False, vezes)]
    difuso = bool((c.edl.get("tom_sala") or {}).get("difuso"))
    for nome in ("ambiente", "direto"):
        if nome == "ambiente" and difuso:
            from motor.etapas.qa import modulacao_db     # sem sílaba não há frase (ver tom_sala_sem_voz)
            if nome in c.stems and modulacao_db(c.stems[nome]) <= 2.5:
                continue
        if nome in c.stems:
            fontes.append((nome, c.stems[nome], True, 2))
    for nome, arq, normal, lim in fontes:
        tr = c.transcrever(nome if nome == "mix" else f"stem_{nome}", arq, normalizar_nivel=normal)
        falta = c.nao_verificado(tr, nome if nome == "mix" else f"stem {nome}")
        if falta:
            return falta
        # 09/12 ("Edit" V6): stem subido a -20 LUFS inventa "que e isso" no tom de sala; nos stems só conta palavra com a
        # mesma certeza que a sons_reais exige (CONF_QA). O mix segue sem filtro.
        pal = c.palavras(tr, conf_min=0.0 if nome == "mix" else CONF_STEM)
        if nome == "direto":
            # 27/11 (V9 dos Bastidores): o stem direto só tem som nos planos com som_direto_db; o resto é silêncio, que a
            # normalização de nível sobe até o Whisper inventar ("e o que" 74x num stem com 2,2 s de som). Palavra fora das
            # janelas com som direto não existe no filme: não conta.
            jan = janelas_direto(c.edl)
            pal = [w for w in pal if any(a <= float(w[0]) <= b for a, b in jan)]
        if nome == "mix":
            # 01/12 (Bastidor, v109): o Whisper inventa frase na música do fecho, depois da última fala ("tchau pessoal tchau" 7x,
            # 0x no roteiro e na fonte). Palavra do mix dentro do cartão de fecho e depois de toda fala não é fala do filme.
            vz = c.edl.get("voz") or []
            fechos = [float(m["de"]) for m in (c.edl.get("motion") or []) if str(m.get("modelo", "")).startswith("fecho")]
            if vz and fechos:
                corte = max(max(float(v["t1"]) for v in vz) + 0.6, min(fechos))
                pal = [w for w in pal if float(w[0]) < corte]
        toks = [w[2] for w in pal]
        ouvidos[nome] = len(toks)
        pos = ocorrencias(pal, n)
        for ng, k in _ngramas(toks, n).items():
            esp = esperado.get(ng, 0) if nome == "mix" else (esperado_direto.get(ng, 0) if nome == "direto" else 0)
            extra = k - esp
            if k >= lim and extra > 0:
                achados.append({"onde": nome, "frase": " ".join(ng), "vezes": k, "no_roteiro": esp, "_pos": pos.get(ng, []),
                                "_palavras": [float(w[0]) for w in pal]})
    achados.sort(key=lambda a: -a["vezes"])
    # 15/12: a contagem só acusa; o som decide (ver o topo)
    dur = float(c.edl.get("duracao") or 0.0)
    repetidas = janelas_repetidas(c.edl)
    seguram, descartes, sem_som = [], [], []
    for a in achados:
        pos, n_pal = a.pop("_pos"), a.pop("_palavras")
        imp = impossivel(pos, n, n_pal, dur)
        if imp:
            descartes.append({**a, "prova": "impossivel", "medida": imp})
            continue
        estrut = [j for j in repetidas if any(j[0] - 0.05 <= s0 <= j[1] + 0.05 for s0, _ in pos)]
        if estrut:
            seguram.append({**a, "prova": "estrutura", "medida": f"a mesma janela da fonte toca duas vezes ({estrut[0][2]})"})
            continue
        try:
            som = confirmar_no_som(c, a["onde"], pos)
        except Exception as e:  # noqa: BLE001 - sem ouvir, a frase acusada não passa calada
            sem_som.append({**a, "prova": "nao_verificado", "medida": f"{type(e).__name__}: {str(e)[:120]}"})
            continue
        if som["confirmado"]:
            seguram.append({**a, "prova": "som", "medida": som["medida"], "semelhanca": som["semelhanca"]})
        else:
            descartes.append({**a, "prova": "som", "medida": som["medida"], "semelhanca": som["semelhanca"]})
    esp_txt = "roteiro e fonte têm" if dialogo else "roteiro tem"
    if seguram or sem_som:
        a = (seguram or sem_som)[0]
        evid = sorted({f"stems/{x['onde']}.flac" for x in seguram + sem_som if x["onde"] != "mix"})
        if seguram:
            det = f"\"{a['frase']}\" {a['vezes']}x no {a['onde']} ({esp_txt} {a['no_roteiro']}x): laço de voz confirmado no som ({a['medida']})"
        else:
            det = (f"NÃO VERIFICADO no som: \"{a['frase']}\" {a['vezes']}x no {a['onde']} ({esp_txt} {a['no_roteiro']}x) e não consegui "
                   f"ouvir o trecho para confirmar ({a['medida']})")
        return {"ok": False, "bloqueia": True, "valor": (seguram + sem_som)[:5] + [{**d, "descartado": True} for d in descartes[:3]],
                "evidencia": evid, "detalhe": det + _nota_descartes(descartes) + nota}
    if descartes:
        return {"ok": True, "valor": {"palavras_ouvidas": ouvidos, "descartados": descartes[:5]},
                "detalhe": "nenhum laço no som" + _nota_descartes(descartes) + f" (mix e stems {sorted(ouvidos)})" + nota}
    return {"ok": True, "valor": {"palavras_ouvidas": ouvidos}, "detalhe": f"sem frase repetida (mix e stems {sorted(ouvidos)})" + nota}


def _nota_descartes(descartes: list[dict]) -> str:
    if not descartes:
        return ""
    d = descartes[0]
    como = "alucinação da transcrição" if d["prova"] == "impossivel" else "não se confirma no som"
    return (f"; {len(descartes)} repetição(ões) só da transcrição, sem laço: \"{d['frase']}\" {d['vezes']}x no {d['onde']}, "
            f"{como} ({d['medida']})")


# ------------------------------------------------------------------ 15/12: as provas no som
def ocorrencias(pal: list, n: int) -> dict[tuple, list[tuple[float, float]]]:
    """Função pura: n-grama -> [(começo, fim)] de cada ocorrência, pelos tempos das palavras da transcrição."""
    out: dict = {}
    for i in range(len(pal) - n + 1):
        ng = tuple(w[2] for w in pal[i:i + n])
        out.setdefault(ng, []).append((float(pal[i][0]), float(pal[i + n - 1][1])))
    return out


def impossivel(pos: list[tuple[float, float]], n: int, inicios_palavras: list[float] | None = None, dur_filme: float = 0.0) -> str | None:
    """Função pura: a repetição não cabe no tempo (alucinação da transcrição)? Devolve a conta, ou None se cabe.
    Palavras pedidas = o maior entre k + n - 1 (o mínimo, com as repetições coladas) e as palavras que a própria transcrição põe
    no trecho das ocorrências (`inicios_palavras`). Cabe se esse trecho comporta FALA_MAX_PS palavras/s e o filme comporta
    MIN_PALAVRA_S por palavra."""
    k = len(pos)
    if k < 2:
        return None
    a, b = min(p[0] for p in pos), max(p[1] for p in pos)
    pede = max(k + n - 1, sum(1 for t in (inicios_palavras or []) if a - 1e-6 <= t <= b + 1e-6))
    trecho = max(b - a, 0.05)
    if pede > FALA_MAX_PS * trecho:
        return f"{k}x em {trecho:.1f} s pede {pede / trecho:.0f} palavras/s; ninguém fala mais que {FALA_MAX_PS:.0f}".replace(".", ",")
    if dur_filme > 0 and pede * MIN_PALAVRA_S > dur_filme:
        return f"{k}x pede {pede} palavras, mais do que cabe em {dur_filme:.0f} s de filme".replace(".", ",")
    return None


def janelas_repetidas(edl: dict) -> list[tuple[float, float, str]]:
    """Função pura: trechos do FILME (t0, t1, descrição) em que um trecho de fonte que já tocou toca de novo: duas peças de voz
    da mesma fonte com o mesmo trecho de fonte (>= 0,3 s em comum), ou o som direto de um plano sobre o trecho de uma peça de
    voz da mesma fonte que não toca junto (fora de sincronia). É a definição de laço: a mesma janela tocada duas vezes."""
    def _src(x, t):
        return float(x["s0"]) + (t - float(x["t0"])) * float(x.get("vel", 1.0) or 1.0)

    trechos = []
    for v in edl.get("voz") or []:
        trechos.append(("voz", v, float(v["s0"]), float(v["s1"]), float(v["t0"]), float(v["t1"])))
    for p in edl.get("planos") or []:
        if p.get("som_direto_db") is not None and p.get("t1") is not None:
            trechos.append(("direto", p, _src(p, float(p["t0"])), _src(p, float(p["t1"])), float(p["t0"]), float(p["t1"])))
    out = []
    for i, (ti, xi, a0, a1, t0i, t1i) in enumerate(trechos):
        for tj, xj, b0, b1, t0j, t1j in trechos[i + 1:]:
            if xi.get("fonte") != xj.get("fonte"):
                continue
            comum = min(a1, b1) - max(a0, b0)
            if comum < 0.3:
                continue
            junto = min(t1i, t1j) - max(t0i, t0j)
            if junto > 0 and abs(_src(xi, max(t0i, t0j)) - _src(xj, max(t0i, t0j))) < 0.25:
                continue                                  # tocam juntos e em sincronia: é o mesmo som, não repetição
            s = max(a0, b0)
            for x, t0x in ((xi, t0i), (xj, t0j)):
                vel = float(x.get("vel", 1.0) or 1.0)
                ta = t0x + (s - float(x["s0"])) / vel
                out.append((round(ta, 3), round(ta + comum / vel, 3), f"{ti} {xi['id']} e {tj} {xj['id']}, fonte {xi['fonte']} "
                                                                     f"{s:.2f}-{s + comum:.2f} s".replace(".", ",")))
    return sorted(out)


def correlacao_max(a: np.ndarray, b: np.ndarray) -> float:
    """Função pura: a maior correlação normalizada de `a` (o núcleo) deslizando dentro de `b` (o núcleo da outra ocorrência
    com folga dos dois lados). 1,0 = a mesma forma de onda."""
    a = np.asarray(a, np.float64)
    b = np.asarray(b, np.float64)
    n = len(a)
    if n < 16 or len(b) < n:
        return 0.0
    a = a - a.mean()
    na = float(np.linalg.norm(a))
    if na < 1e-9:
        return 0.0
    m = 1 << int(np.ceil(np.log2(len(b) + n)))
    corr = np.fft.irfft(np.fft.rfft(b, m) * np.conj(np.fft.rfft(a, m)), m)[: len(b) - n + 1]
    c2 = np.concatenate([[0.0], np.cumsum(b * b)])
    nb = np.sqrt(np.maximum(c2[n:] - c2[:-n], 1e-18))
    return float(np.clip(np.max(corr / (na * nb)), -1.0, 1.0))


def tem_silaba(x: np.ndarray, sr: int) -> bool:
    """Função pura: o trecho tem modulação de fala (envelope de 20 ms com desvio >= SILABA_DB)? Zumbido e tom contínuo não."""
    h = max(1, int(0.02 * sr))
    k = len(x) // h
    if k < 5:
        return False
    rms = np.sqrt(np.mean(np.asarray(x[: k * h], np.float64).reshape(k, h) ** 2, axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    return bool(db.max() > -70 and np.std(db) >= SILABA_DB)


def _nucleo(p: tuple[float, float]) -> tuple[float, float]:
    a, b = float(p[0]), float(p[1])
    if b - a < NUCLEO_MIN_S:
        m = (a + b) / 2
        a, b = m - NUCLEO_MIN_S / 2, m + NUCLEO_MIN_S / 2
    return a, min(b, a + NUCLEO_MAX_S)


def semelhanca_pares(x: np.ndarray, sr: int, pos: list[tuple[float, float]]) -> tuple[float | None, int]:
    """Função pura: a maior semelhança de forma de onda entre pares de ocorrências que não se sobrepõem (até PARES_MAX pares,
    vizinhas primeiro), só entre trechos com sílaba. -> (semelhança ou None sem par comparável, pares comparados)."""
    nuc = sorted(_nucleo(p) for p in pos)
    pares = [(i, j) for d in range(1, len(nuc)) for i in range(len(nuc) - d) for j in (i + d,)
             if nuc[j][0] >= nuc[i][1] - 0.02]
    melhor, feitos = None, 0
    for i, j in pares[:PARES_MAX * 3]:
        (a0, a1), (b0, b1) = nuc[i], nuc[j]
        A = x[max(0, int(a0 * sr)):max(0, int(a1 * sr))]
        # a região de busca da 2a ocorrência começa depois do fim da 1a: senão o trecho se acha nele mesmo e dá 1,0
        B = x[max(0, int(max(b0 - FOLGA_S, a1) * sr)):max(0, int((b0 + (a1 - a0) + FOLGA_S) * sr))]
        if len(A) < 16 or len(B) < len(A) or not tem_silaba(A, sr):
            continue
        s = correlacao_max(A, B)
        feitos += 1
        melhor = s if melhor is None else max(melhor, s)
        if feitos >= PARES_MAX or melhor >= CORR_LACO:
            break
    return melhor, feitos


def _audio_para(c, onde: str) -> tuple[np.ndarray, str]:
    """O som em que a frase de `onde` é conferida (mono, SR_SOM), com cache na conferência. Mix: o barramento da fala (stems
    voz + direto + ambiente); sem nenhum deles, o próprio mix. Stem: ele mesmo. Levanta se não lê."""
    from motor.etapas.montagem.comum import ler_audio
    k = ("frase_repetida_som", onde)
    memo = getattr(c, "memo", None)
    if memo is not None and k in memo:
        return memo[k]
    stems = getattr(c, "stems", None) or {}
    if onde == "mix":
        fala = [n for n in ("voz", "direto", "ambiente") if n in stems]
        arqs = [stems[n] for n in fala] or [c.mix if c.mix is not None else c.final]
        nome = "+".join(fala) if fala else "mix"
    else:
        arqs, nome = [stems[onde]], onde
    soma = None
    for arq in arqs:
        x = np.asarray(ler_audio(arq, sr=SR_SOM, cfg=getattr(c, "cfg", None)), np.float32).reshape(-1)
        if not len(x):
            raise RuntimeError(f"áudio vazio em {arq}")
        if soma is None:
            soma = x
        else:
            n = max(len(soma), len(x))
            soma = np.pad(soma, (0, n - len(soma))) + np.pad(x, (0, n - len(x)))
    if memo is not None:
        memo[k] = (soma, nome)
    return soma, nome


def confirmar_no_som(c, onde: str, pos: list[tuple[float, float]]) -> dict:
    """{"confirmado", "semelhanca", "medida"}: as ocorrências da frase têm a mesma forma de onda (a mesma janela tocada de novo)?"""
    x, nome = _audio_para(c, onde)
    s, pares = semelhanca_pares(x, SR_SOM, pos)
    if s is None:
        return {"confirmado": False, "semelhanca": None,
                "medida": f"no som ({nome}) não há duas ocorrências com fala para comparar"}
    medida = f"forma de onda {s:.2f} entre ocorrências em {nome}, {pares} par(es); laço pede {CORR_LACO:.2f}".replace(".", ",")
    return {"confirmado": s >= CORR_LACO, "semelhanca": round(s, 3), "medida": medida}
