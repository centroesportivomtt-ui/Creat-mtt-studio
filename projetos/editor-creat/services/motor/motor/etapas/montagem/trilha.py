"""TRILHA e SFX.

Trilha (V1/py/trilha2.py + corte por meios-compassos do V2/py/mix.py, como biblioteca):
- `emendas` [[t_filme, s_de, s_ate, xf], ...]: cada trecho da trilha entra em t_filme com crossfade de igual potência `xf` s;
  é assim que o acorde final cai na logo (trecho do fim da música colado no ponto certo) — curva emocional de verdade, não laço;
- sem emendas e com `bpm`: a música toca do começo e, se for mais curta que o filme, emenda no início de um compasso
  (na batida, fase `fase`) com crossfade curto; se for mais longa, sai com fade no fim do filme;
- `chave` nula = filme sem música (só voz, SFX e ambiente);
- `faixas` (M4, opcional): duas ou três músicas em sequência. Cada faixa entra em `entra_em` (s do filme) tocando a partir
  de `s_de` (s da música), cruza com a anterior por `xf` s em igual potência (seno/cosseno: a soma não afunda nem incha no
  meio) e corre `razao` s de música por s de filme (esticamento fatiado na batida, que mantém o tom; atempo só sem bpm). Com faixas,
  `emendas` não é usado; o resolvedor põe a troca no 1 do compasso das duas (musica.ponto_de_troca).

Auge (16/12, onda 4 da releitura, frente de ritmo): antes de tocar, a montagem OUVE a música (musica.mapa: a virada, a maior
subida sustentada de energia) e confere se ela cai a menos de meia batida do AUGE do filme (o corte do riser que o resolvedor pôs
no bloco do drop; senão o bloco de função auge/clímax/virada; senão o de maior intensidade). Se não cai, refaz as emendas:
- a música começa adiantada (pula a intro) ou com entrada atrasada (entra depois do 0 do filme), sempre deslocada em batidas
  inteiras da grade que o resolvedor usou para os cortes (os cortes continuam na batida);
- intro longa demais para uma entrada atrasada curta: a intro repete por compassos inteiros até a virada cair no auge;
- música que acaba antes do filme: volta por compassos inteiros até a virada (um segundo auge), em vez de desistir.
Por que: o resolvedor desistia ("a virada não coube no auge") sempre que a música não cobria o filme a partir do ponto
casado, e sem a virada na ficha nem tentava; o diagnóstico de 15/12 mediu metade dos filmes com a virada fora do auge.
Quando não dá, o relatório da trilha (`auge`) diz por quê.

SFX: procura `<som>.wav` em MK_SOM/sfx/ (biblioteca licenciada, fora do git). Sem a biblioteca, sintetiza uma versão
determinística do som pelo nome (whoosh, hit/boom, pop, tick, riser, glitch, swish, stamp…) para o motor nunca parar.
Transições (09/12): o resolvedor já escolheu um som diferente para cada uma (motor/sfx_variado.py, registrado em
`sfx[].transicao`); aqui só se honra `ancora: "fim"` (riser que termina no corte) e o relatório lista o som de cada transição.
"""
from __future__ import annotations

import math
import pathlib
import subprocess

import numpy as np

from motor.etapas.montagem import nivel_som as NIV
from motor.etapas.montagem.comum import SR, montagem_de_hoje


VIDEO = frozenset((".mov", ".mp4", ".m4v", ".mkv", ".webm", ".avi", ".3gp"))


def _st(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x], 1) if x.ndim == 1 else x[:, :2]


def ler_trilha(arq: pathlib.Path, ate_s: float | None = None) -> np.ndarray:
    if pathlib.Path(arq).suffix.lower() in VIDEO:
        # 31/12, show ao vivo: a trilha é o som da própria gravação, no relógio da imagem (o áudio que começa depois do vídeo ganha o
        # silêncio que falta). `ate_s`: numa gravação de meia hora só vem até onde o filme usa
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-i", str(arq), "-map", "0:a:0", "-vn", "-af", "aresample=async=1:first_pts=0",
                            "-f", "f32le", "-ac", "2", "-ar", str(SR),
                           *(["-t", f"{float(ate_s):.3f}"] if ate_s else []), "-"], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg não leu o som de {arq}: {r.stderr[-300:]!r}")
        return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()
    import soundfile as sf
    x, sr = sf.read(str(arq), dtype="float32", always_2d=True)
    x = _st(x if x.shape[1] > 1 else x[:, 0])
    if sr != SR:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g, axis=0).astype(np.float32)
    return x


def esticar_na_batida(m: np.ndarray, razao: float, bpm: float, fase: float = 0.0, xf_s: float = 0.006) -> np.ndarray:
    """Esticamento fatiado na batida (como os aparelhos de DJ): cada batida da fonte começa EXATAMENTE onde a grade do
    filme manda (batida k em (fase + k*b)/razao) e o tom não muda, porque nada é reamostrado. Acelerando, o fim de cada
    batida (a cauda, a parte mais baixa) perde ~razao-1 do tamanho; desacelerando, a cauda se repete. As fatias se juntam
    com 6 ms de cruzamento. O atempo do ffmpeg mantém o tom mas deixa a batida derivar até ~15 ms (medido), e duas
    músicas cruzando com 15 ms de diferença já soam como "flam"."""
    b = 60.0 / bpm
    n_src = len(m)
    X = max(1, int(round(xf_s * SR)))
    k0 = -int(np.ceil(max(fase, 0.0) / b))
    k1 = int(np.ceil((n_src / SR - fase) / b)) + 1
    n_out = int(round(n_src / SR / razao * SR))
    out = np.zeros((n_out + 4 * X, m.shape[1]), np.float32)
    sobe = (np.sin(np.linspace(0, np.pi / 2, X)) ** 2).astype(np.float32)[:, None]
    for k in range(k0, k1):
        s_k = (fase + k * b) * SR
        d_k = int(round(s_k / razao))
        d_n = int(round((fase + (k + 1) * b) * SR / razao))
        if d_n <= 0 or d_k >= n_out:
            continue
        # a fatia cobre [d_k - X, d_n) no filme: o cruzamento fica ANTES do ataque, que sai inteiro (sem amaciar o transiente)
        L = d_n - d_k + X
        a = int(round(s_k)) - X
        disp = int(round((fase + (k + 1) * b) * SR)) - a          # até o ataque da próxima batida
        if L <= disp:
            fatia = _trecho(m, a, L)
        else:                                                 # desacelerando: repete a cauda, emendada em cruzamento
            falta = L - disp
            corpo = _trecho(m, a, disp)
            rep = _trecho(m, a + disp - falta - X, falta + X)
            corpo[-X:] *= sobe[::-1]
            rep[:X] *= sobe
            fatia = np.concatenate([corpo[:-X], corpo[-X:] + rep[:X], rep[X:]])[:L]
        if k > k0:
            fatia[:X] *= sobe
        fatia[-X:] *= sobe[::-1]
        i0 = d_k - X
        if i0 < 0:
            fatia, i0 = fatia[-i0:], 0
        n = min(len(fatia), len(out) - i0)
        if n > 0:
            out[i0:i0 + n] += fatia[:n]
    return out[:n_out]


def _trecho(m: np.ndarray, a: int, n: int) -> np.ndarray:
    """m[a:a+n] com zeros fora do arquivo (antes do começo ou depois do fim)."""
    seg = np.zeros((n, m.shape[1]), np.float32)
    lo, hi = max(0, a), min(len(m), a + n)
    if hi > lo:
        seg[lo - a:hi - a] = m[lo:hi]
    return seg


def ler_esticada(arq: pathlib.Path, razao: float, bpm: float | None = None, fase: float = 0.0) -> np.ndarray:
    """Música no tempo do filme: `razao` s de música por s de filme, sem mudar o tom (reamostrar mudaria o tom em até um
    semitom nos 6%, e é o tom que casa as duas músicas). Com bpm conhecido: fatiado na batida (exato na grade); sem bpm:
    atempo do ffmpeg (WSOLA)."""
    if abs(razao - 1.0) < 1e-4:
        return ler_trilha(arq)
    if bpm:
        return esticar_na_batida(ler_trilha(arq), razao, float(bpm), float(fase or 0.0))
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-af", f"atempo={razao:.6f}", "-ar", str(SR), "-ac", "2",
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"esticar a trilha falhou: {r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


# ---------------------------------------------------------------- 16/12: a virada da música no AUGE do filme (onda 4)
FUNCOES_AUGE = ("auge", "climax", "clímax", "virada", "drop", "pico", "explosao", "explosão")
ATRASO_MAX_S = 6.0            # entrada atrasada até isso; mais que isso, a intro repete por compassos (o filme não fica sem música)
XF_EMENDA_S = 0.05            # cruzamento das emendas por compasso (o mesmo do resolvedor)
TOL_SEM_BPM_S = 0.05          # sem bpm (sem grade), "casada" é a menos de 50 ms


GRADE_BATIDAS_MIN = 8         # 16/12 (onda 6): menos batidas gravadas que isso não é grade


def grade_gravada(tr: dict, *, cru: bool = False) -> tuple[float | None, float]:
    """(bpm, fase) da grade de batidas de uma trilha (ou faixa) do EDL. 16/12 (onda 6, frente ouvido e ritmo):
    - com `batidas` gravadas pelo beat_this na entrada do acervo (motor/ferramentas/batidas.py): bpm = 60 / mediana dos
      intervalos, fase = o 1º tempo forte (`tempos_fortes`) ou a 1ª batida. Vale no lugar do 120 de reserva;
    - sem batidas: o de antes. `cru=False` (casar_auge): o 120 de reserva (bpm_medido falso) não é grade -> None.
      `cru=True` (laço e esticamento das faixas): o bpm do EDL como está, mesmo o de reserva (EDL antigo sai igual)."""
    bt = tr.get("batidas") if isinstance(tr, dict) else None
    if isinstance(bt, list) and len(bt) >= GRADE_BATIDAS_MIN:
        b = np.asarray(sorted(float(t) for t in bt if isinstance(t, (int, float))), np.float64)
        ibi = np.diff(b)
        ibi = ibi[ibi > 1e-3]
        if len(ibi):
            bpm = 60.0 / float(np.median(ibi))
            decl = tr.get("bpm") if tr.get("bpm_medido", True) is not False else None
            # 16/12 (fechamento da onda 6, achado do revisor): batidas que contradizem o andamento declarado (meio tempo, dobro)
            # não viram grade: vale o bpm que o resolvedor usou (o de antes)
            bate = not decl or abs(bpm / float(decl) - 1) <= 0.04
            if 40.0 <= bpm <= 240.0 and bate:
                fortes = [float(t) for t in (tr.get("tempos_fortes") or []) if isinstance(t, (int, float))]
                return round(bpm, 3), round(min(fortes) if fortes else float(b[0]), 3)
    if cru:
        return tr.get("bpm"), float(tr.get("fase", 0) or 0)
    bpm = float(tr["bpm"]) if tr.get("bpm") and tr.get("bpm_medido", True) is not False else None
    return bpm, float(tr.get("fase") or 0.0)


def contrato_onda4(edl: dict) -> bool:
    """16/12 (fechamento da onda 4, achado do revisor): o EDL resolvido no contrato de ritmo de 16/12 (direcao._resolver_uma grava
    `origem.ritmo_onda4`). Só ele ganha o arranjo novo da música no auge e a automação de volume na montagem: a remontagem de uma
    versão antiga (um ajuste de legenda) não muda a música nem a mixagem que o dono já ouviu e aprovou."""
    return bool((edl.get("origem") or {}).get("ritmo_onda4"))


def auge_do_filme(edl: dict) -> dict | None:
    """Função pura: onde está o AUGE do filme. 1) o bloco que o diretor marcou como o do drop (`trilha.drop_em`): o resolvedor
    põe nele o efeito `impacto` de força 1,0 no corte; 2) o bloco de função auge/clímax/virada; 3) o riser que o resolvedor pôs no
    corte de um bloco de intensidade 5; 4) o bloco de maior intensidade, se a curva tem um pico (todos iguais: sem auge).
    16/12 (fechamento, achado do revisor): o riser vinha primeiro e o PRIMEIRO riser vencia; como há riser em todo bloco de
    intensidade 5, um bloco intenso antes do drop roubava o auge e a montagem tirava a virada do lugar que o diretor marcou."""
    drop = sorted(float(e["t"]) for e in edl.get("fx") or [] if e.get("tipo") == "impacto" and e.get("t") is not None
                  and float(e.get("forca") or 0) >= 1.0 - 1e-6)
    blocos = sorted(edl.get("blocos") or [], key=lambda b: float(b.get("t0") or 0))
    if drop:
        b = next((b for b in blocos if abs(float(b.get("t0") or 0) - drop[0]) < 1e-3), None)
        return {"t": round(drop[0], 3), **({"bloco": b.get("id")} if b else {}), "como": "bloco do drop marcado pelo diretor"}
    for b in blocos:
        if str(b.get("funcao") or "").lower() in FUNCOES_AUGE:
            return {"t": round(float(b["t0"]), 3), "bloco": b.get("id"), "como": f"bloco de função {b.get('funcao')}"}
    ris = sorted(float(c["t"]) for c in edl.get("sfx") or [] if (c.get("transicao") or {}).get("tipo") == "riser" and c.get("t") is not None)
    if ris:
        return {"t": round(ris[0], 3), "como": "riser do resolvedor no corte do auge"}
    ints = [b.get("intensidade") for b in blocos if isinstance(b.get("intensidade"), (int, float))]
    if ints and max(ints) > min(ints):
        b = next(b for b in blocos if b.get("intensidade") == max(ints))
        return {"t": round(float(b["t0"]), 3), "bloco": b.get("id"), "como": f"bloco mais intenso ({b.get('intensidade')})"}
    return None


def virada_no_filme(emendas: list, virada: float, dur: float) -> float | None:
    """Função pura: o 1o instante do filme em que a música toca a virada, pelas emendas [[t_filme, s_de, s_ate, xf], ...]
    (sem emendas: a música do começo, t = virada)."""
    if not emendas:
        return round(virada, 3) if virada < dur else None
    for tf, sa, sb, _ in emendas:
        # 16/12 (fechamento, achado do revisor): as emendas vão arredondadas a 3 casas. O trecho que TERMINA na virada (o laço da
        # intro) não a toca, e o que COMEÇA nela conta mesmo com o início arredondado para cima; antes a virada era "achada" no
        # fim do laço e o plano certo era descartado
        if float(sa) - 2e-3 <= virada < float(sb) - 2e-3:
            t = float(tf) + virada - float(sa)
            return round(t, 3) if t < dur else None
    return None


def _cobrir_depois(segs: list, t: float, s: float, dur: float, td: float, virada: float, compasso: float | None) -> str | None:
    """Acrescenta a `segs` a música do filme `t` (tocando `s`) até o fim do filme. Quando a música acaba antes, volta por compassos
    inteiros até a virada (segundo auge) ou, perto do fim da música, ao compasso mais distante possível. Devolve o porquê de não
    conseguir (None quando cobriu)."""
    voltas = 0
    while t < dur - 1e-3:
        resta = dur - t
        if s + resta <= td + 1e-6:
            segs.append([t, s, s + resta])
            return None
        if compasso:
            # sai no último compasso inteiro (contado da virada) antes do fim da música e volta para a virada: o salto é de
            # compassos inteiros (a grade dos cortes segue valendo) e a virada toca de novo (segundo auge)
            ate, volta = virada + math.floor((td - 0.1 - virada) / compasso + 1e-9) * compasso, virada
            if ate - s < 0.5:                             # já passou do último compasso: sai na última batida, mesma posição do compasso
                b = compasso / 4
                ate = virada + math.floor((td - 0.1 - virada) / b + 1e-9) * b
                volta = virada + round(((ate - virada) % compasso) / b) * b
                if volta >= ate - 0.25:
                    volta -= compasso
        else:
            ate, volta = td - 0.05, virada
        if ate - s < 0.5 or volta < 0 or volta >= ate - 0.25:
            return "a música é curta demais para voltar por compasso"
        segs.append([t, s, ate])
        t += ate - s
        s = volta
        voltas += 1
        if voltas > 40:
            return "voltas demais para cobrir o filme"
    return None


def planejar_auge(dur: float, td: float, virada: float, t_auge: float, bpm: float | None, fase: float = 0.0,
                  s_de0: float = 0.0) -> tuple[list | None, dict]:
    """Função pura: as emendas que põem a virada da música no AUGE do filme, mantendo a grade de batidas que o resolvedor usou
    (s = t + s_de0 + n batidas). Devolve (emendas [[t, s_de, s_ate, xf]] ou None, relatório)."""
    b = 60.0 / bpm if bpm else None
    compasso = 4 * b if b else None
    if b:
        off = s_de0 + round((virada - t_auge - s_de0) / b) * b
    else:
        off = virada - t_auge
    segs: list = []
    como = []
    if b and off > virada + 1e-6:
        # 16/12 (fechamento): auge colado no 0 do filme e o arredondamento para a batida fazia a música começar DEPOIS da virada
        # (ela nunca tocava). Recua uma batida: a virada toca no começo do filme, mais perto do auge que for possível.
        off -= b
    if virada - off >= dur - 1e-3:
        return None, {"por_que": f"a virada cairia aos {virada - off:.2f} s, depois do fim do filme ({dur:.2f} s)"}
    if off >= -1e-6:                                    # pula a intro: a música começa em `off`
        t_ini, s_ini = 0.0, max(0.0, off)
        como.append(f"a música começa em {s_ini:.2f} s (pula a intro)" if s_ini > 0.01 else "a música começa do 0")
    elif -off <= ATRASO_MAX_S or not compasso:          # entrada atrasada
        t_ini, s_ini = -off, 0.0
        como.append(f"entrada atrasada: a música entra aos {-off:.2f} s do filme")
    else:                                               # intro repete por compassos inteiros até a virada cair no auge
        n_c = math.floor((virada - (fase % compasso)) / compasso + 1e-9)
        if n_c < 1:
            return None, {"por_que": "a intro da música tem menos de um compasso para repetir"}
        laco_ini = virada - n_c * compasso              # trecho da intro que repete (compassos inteiros até a virada)
        t_v = virada - off                              # a virada no filme, na grade dos cortes (a menos de meia batida do auge)
        t, pre = t_v, []
        while t > 1e-6:                                 # de trás para a frente: [laco_ini, virada] repetido até o 0 do filme
            L = min(virada - laco_ini, t)
            pre.append([t - L, virada - L, virada])
            t -= L
        segs += pre[::-1]
        t_ini, s_ini = t_v, virada
        como.append(f"a intro repete por compassos ({len(pre)} vez(es) {n_c} compasso(s)) até a virada cair no auge")
    if t_ini >= dur - 1e-3:
        return None, {"por_que": "a virada cairia depois do fim do filme"}
    n0 = len(segs)
    falha = _cobrir_depois(segs, t_ini, s_ini, dur, td, virada, compasso)
    if falha:
        return None, {"por_que": falha}
    if len(segs) - n0 > 1:
        como.append(f"volta por compasso até a virada {len(segs) - n0 - 1} vez(es) para cobrir o filme")
    em = []
    for k, (t, sa, sb) in enumerate(segs):
        xf = XF_EMENDA_S if (k > 0 or sa > 0.01 or t > 0.01) else 0.0
        em.append([round(t, 3), round(sa, 3), round(sb, 3), xf])
    t_v = virada_no_filme([[e[0], e[1], e[2] + (1e-3 if k + 1 == len(em) else 0), e[3]] for k, e in enumerate(em)], virada, dur)
    erro = None if t_v is None else round(t_v - t_auge, 3)
    return em, {"como": "; ".join(como), "virada_no_filme": t_v, "erro_s": erro}


def casar_auge(edl: dict, m: np.ndarray) -> tuple[list | None, dict]:
    """A virada da música cai a menos de meia batida do AUGE? Se não, as emendas novas (planejar_auge). Devolve (emendas novas ou
    None para manter as do EDL, relatório `auge`)."""
    from motor import musica as MU
    tr = edl.get("trilha") or {}
    dur = float(edl["duracao"])
    td = len(m) / SR
    au = auge_do_filme(edl)
    if au is None:
        return None, {"casada": False, "por_que": "o filme não marca auge (sem riser, sem bloco de clímax e a curva é plana)"}
    # 16/12 (fechamento): o 120 de reserva da biblioteca (bpm_medido falso) não é grade; o resolvedor também não o usa (_bpm_real)
    # 16/12 (onda 6): com as batidas gravadas pelo beat_this no item, a grade vem delas (grade_gravada)
    bpm, fase = grade_gravada(tr)
    try:
        mp = MU.mapa(m.mean(1) if m.ndim > 1 else m, SR, bpm, fase)
    except Exception as e:  # noqa: BLE001 - música que não se deixa medir não derruba a montagem
        return None, {"casada": False, "auge": au, "por_que": f"não deu para medir a música ({type(e).__name__})"}
    v = mp.get("virada")
    if v is None:
        return None, {"casada": False, "auge": au, "por_que": "a música não tem virada clara (nenhuma subida sustentada de 3 dB)"}
    meia = 30.0 / bpm if bpm else TOL_SEM_BPM_S
    em = tr.get("emendas") or []
    t_v = virada_no_filme(em, float(v), dur)
    rel = {"auge": au, "virada_musica": v, "meia_batida_s": round(meia, 3)}
    if t_v is not None and abs(t_v - au["t"]) <= meia + 1e-6:
        return None, {**rel, "casada": True, "como": "as emendas do EDL já põem a virada no auge", "virada_no_filme": t_v,
                      "erro_s": round(t_v - au["t"], 3)}
    s_de0 = float(em[0][1]) - float(em[0][0]) if em else 0.0
    novas, r = planejar_auge(dur, td, float(v), float(au["t"]), bpm, fase, s_de0)
    if novas is None:
        return None, {**rel, "casada": False, "virada_no_filme_antes": t_v, **r}
    ok = r.get("erro_s") is not None and abs(r["erro_s"]) <= meia + 1e-6
    return (novas if ok else None), {**rel, **r, "casada": ok, "virada_no_filme_antes": t_v,
                                     **({} if ok else {"por_que": "o plano novo não pôs a virada a menos de meia batida"})}


JANELA_NIVEL_S = 4.0          # nível casado na troca: 4 s de A sozinha antes do cruzamento contra 4 s de B sozinha depois
FALTA_AVISO_S = 0.5           # música que acaba antes do filme por mais que isso vira aviso (silêncio no fim)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) if len(x) else 0.0


def montar_faixas(edl: dict, arquivos: dict) -> tuple[np.ndarray, dict]:
    """Duas ou mais músicas em sequência (trilha.faixas). A anterior sai com cosseno enquanto a próxima entra com seno no
    mesmo intervalo: igual potência, sem buraco no meio.

    Nível: cada faixa é igualada à anterior NA TROCA (4 s de A sozinha antes do cruzamento contra 4 s de B sozinha
    depois), até ±6 dB, e esse ganho vale para a faixa inteira. Medir o trecho inteiro de cada uma (como na 1a versão)
    puxava o refrão de B para baixo quando A só tocava a intro calma: o volume caía bem em cima da troca, justamente onde
    musica.ponto_de_troca casou a energia (revisão M4, 25/11). Faixa que acaba antes do filme vira aviso em rel.avisos."""
    N = int(round(edl["duracao"] * SR))
    out = np.zeros((N, 2), np.float32)
    fx = (edl.get("trilha") or {}).get("faixas") or []
    rel = {"musica": True, "faixas": [], "emendas": 0, "avisos": []}
    J = int(round(JANELA_NIVEL_S * SR))
    ant = None                                         # (seg já com ganho, d0 no filme) da faixa anterior, antes dos fades
    for k, f in enumerate(fx):
        razao = float(f.get("razao") or 1.0)
        bpm_f, fase_f = grade_gravada(f, cru=True)        # 16/12 (onda 6): sem batidas gravadas, exatamente o bpm/fase da faixa
        m = ler_esticada(pathlib.Path(arquivos[f["chave"]]), razao, bpm_f, fase_f)
        d0 = int(round(float(f["entra_em"]) * SR))
        fim = int(round((float(fx[k + 1]["entra_em"]) + float(fx[k + 1].get("xf") or 0.0)) * SR)) if k + 1 < len(fx) else N
        fim = min(fim, N)
        n = fim - d0
        if n <= 0:
            continue
        a = int(round(float(f.get("s_de") or 0.0) / razao * SR))
        seg = np.zeros((n, 2), np.float32)
        lo = max(0, a)
        pega = m[lo:lo + n - (lo - a)]
        seg[lo - a: lo - a + len(pega)] = pega
        falta = round((n - (lo - a) - len(pega)) / SR, 2)
        if falta > FALTA_AVISO_S:
            rel["avisos"].append(f"a música {f.get('id') or f['chave']} acaba {falta:.1f} s antes do trecho dela: silêncio no fim")
        xi = int(round(float(f.get("xf") or 0.0) * SR)) if k > 0 else (int(0.03 * SR) if a > 0 else 0)
        xi = min(xi, n)
        g = 1.0
        if ant is not None:
            sa, da = ant
            a0, a1 = max(da, d0 - J), d0                        # A sozinha, antes do cruzamento (posições do filme)
            na = sa[a0 - da:a1 - da] if a1 > a0 else sa[:0]
            nb = seg[xi:xi + J]                                  # B sozinha, depois do cruzamento
            ra, rb = _rms(na), _rms(nb)
            if rb > 1e-5 and ra > 1e-5:
                g = float(np.clip(ra / rb, 10 ** (-6 / 20), 10 ** (6 / 20)))
        seg *= g
        ant = (seg.copy(), d0)
        if xi > 0:
            seg[:xi] *= np.sin(np.linspace(0, np.pi / 2, xi, dtype=np.float64)).astype(np.float32)[:, None]
        if k + 1 < len(fx):
            xo = min(n, int(round(float(fx[k + 1].get("xf") or 0.0) * SR)))
            if xo > 0:
                seg[n - xo:] *= np.cos(np.linspace(0, np.pi / 2, xo, dtype=np.float64)).astype(np.float32)[:, None]
        if d0 < 0:
            seg, d0 = seg[-d0:], 0
        out[d0:d0 + len(seg)] += seg[: N - d0]
        rel["faixas"].append({"chave": f["chave"], "entra_em": f["entra_em"], "razao": razao, "ganho_db": round(20 * np.log10(g), 2),
                              **({"faltou_s": falta} if falta > 0.01 else {})})
    return out, rel


ABRE_S, ABRE_ABAIXO_DB = 3.0, 12.0      # quanto o começo do filme sem fala pode ficar abaixo da parte cheia da música


def pular_intro_muda(m: np.ndarray, emenda: list, bpm: float | None) -> list | None:
    """Função pura. 31/12 (praia): sem voz, a música é o único som, e a faixa de introdução sussurrada deixou os 10 primeiros segundos do
    filme 30 dB abaixo do resto: no celular é vídeo mudo. A entrada anda para a frente em compassos inteiros (os cortes continuam na
    batida) até a abertura ficar a no máximo 12 dB da parte cheia. None: a abertura já se ouve, ou não há para onde andar."""
    tf, sa, sb, xf = (float(x) for x in emenda)
    D, dur = sb - sa, len(m) / SR
    h = SR // 2
    n = len(m) // h
    if tf > 0.05 or n < 8:
        return None
    mono = m[:n * h].mean(1).reshape(n, h)
    p = np.einsum("ij,ij->i", mono, mono, dtype=np.float64) / h
    trecho = lambda a, b: 10 * np.log10(p[max(0, int(a * 2)):max(int(a * 2) + 1, int(b * 2))].mean() + 1e-12)      # noqa: E731
    abre = lambda a: min(trecho(a, a + 1.0), trecho(a, a + ABRE_S))      # noqa: E731 - o primeiro segundo já se ouve, e os três seguem assim
    cheia = 10 * np.log10(np.percentile(p, 80) + 1e-12)
    if abre(sa) >= cheia - ABRE_ABAIXO_DB:
        return None
    passo = 240.0 / float(bpm) if bpm else 2.0
    cabem = [round(sa + k * passo, 3) for k in range(1, int((dur - D - sa) / passo + 1e-6) + 1)]
    if not cabem:
        return None
    novo = next((x for x in cabem if abre(x) >= cheia - ABRE_ABAIXO_DB), None) or max(cabem, key=lambda x: abre(x))
    if abre(novo) < abre(sa) + 3.0:
        return None
    return [0.0, novo, round(novo + D, 3), max(xf, 0.05)]


def montar_trilha(edl: dict, arq: pathlib.Path | None, arquivos: dict | None = None) -> tuple[np.ndarray, dict]:
    N = int(round(edl["duracao"] * SR))
    out = np.zeros((N, 2), np.float32)
    tr = edl.get("trilha", {}) or {}
    if tr.get("faixas") and arquivos:
        out, rel = montar_faixas(edl, arquivos)
        return _saida(out, tr, N, hoje=montagem_de_hoje(edl), acaba=any(0 < x.get("faltou_s", 0) <= ACABA_S for x in rel["faixas"][-1:])), rel
    if arq is None:
        return out, {"musica": False}
    m = ler_trilha(arq, max((float(e[2]) for e in tr.get("emendas") or []), default=0) + 1.0 if tr.get("show") else None)
    emendas = tr.get("emendas") or []
    # 16/12 (onda 4): a virada da música no AUGE do filme; o EDL antigo sem bpm/auge só ganha o porquê no relatório
    if tr.get("show"):                                        # 31/12: mover a música tiraria a boca da voz
        novas, rel_auge = None, {"casada": None, "por_que": "show ao vivo: o som anda junto com a imagem"}
    elif contrato_onda4(edl):
        novas, rel_auge = casar_auge(edl, m)
    else:
        novas, rel_auge = None, {"casada": None, "por_que": "EDL de antes de 16/12: a música toca como foi entregue"}
    if montagem_de_hoje(edl) and not edl.get("voz") and not tr.get("show") and len(novas or emendas) == 1:
        depois = pular_intro_muda(m, (novas or emendas)[0], tr.get("bpm"))
        if depois:
            rel_auge = {**rel_auge, "intro_pulada_s": round(depois[1] - float((novas or emendas)[0][1]), 2)}
            novas = [depois]
    if novas is not None:
        # 16/12 (fechamento, achado do revisor): as emendas novas voltam ao EDL (trilha.emendas descreve o filme que sai; a
        # conferência e a próxima montagem leem dali, e a próxima já acha a virada casada)
        rel_auge["emendas_antes"] = emendas
        emendas = novas
        if isinstance(edl.get("trilha"), dict):
            edl["trilha"]["emendas"] = novas
    rel = {"musica": True, "dur_trilha": round(len(m) / SR, 2), "emendas": len(emendas), "auge": rel_auge,
           **({"emendas_novas": novas} if novas is not None else {})}
    if emendas:
        for k, (tf, sa, sb, xf) in enumerate(emendas):
            a, b = int(round(sa * SR)), min(len(m), int(round(sb * SR)))
            seg = m[max(0, a):b].copy()
            if len(seg) == 0:
                continue
            nx = max(1, int(round(max(xf, 0.005) * SR)))
            d0 = int(round(tf * SR))
            if k > 0:                                   # entra no crossfade (igual potência), recuando nx
                pre_a = max(0, a - nx)
                seg = np.concatenate([m[pre_a:a], seg])
                d0 -= (a - pre_a)
                w = np.sin(np.linspace(0, np.pi / 2, a - pre_a)) ** 2
                seg[: a - pre_a] *= w[:, None]
            elif a > 0 or d0 > 0:                       # música do meio (auge na virada) ou entrada atrasada (16/12): entrada suave
                n0 = min(len(seg), int(round(max(xf, 0.03) * SR)))
                seg[:n0] *= (np.sin(np.linspace(0, np.pi / 2, n0)) ** 2)[:, None]
            if k < len(emendas) - 1:                    # sai no crossfade
                prox = int(round(emendas[k + 1][0] * SR))
                fim = prox - d0
                if fim > 0:
                    seg = seg[:fim]
                    z = min(nx, len(seg))
                    seg[-z:] *= (np.cos(np.linspace(0, np.pi / 2, z)) ** 2)[:, None]
            if d0 < 0:
                seg, d0 = seg[-d0:], 0
            n = min(len(seg), N - d0)
            if n > 0:
                out[d0:d0 + n] += seg[:n]
    else:
        pos, fonte = 0, 0
        bpm, fase = grade_gravada(tr, cru=True)          # 16/12 (onda 6): sem batidas gravadas, o bpm/fase do EDL como antes
        while pos < N and len(m) > 0:
            n = min(len(m) - fonte, N - pos)
            if n <= int(0.06 * SR):
                break
            seg = m[fonte:fonte + n].copy()
            if pos > 0:
                z = min(int(0.03 * SR), len(seg))
                seg[:z] *= (np.sin(np.linspace(0, np.pi / 2, z)) ** 2)[:, None]
            out[pos:pos + n] += seg
            pos += n
            if pos < N:                                 # emenda na batida: volta para o início de um compasso
                fonte = int(round(fase * SR)) if bpm else 0
                pos -= int(0.03 * SR)
        rel["laco"] = len(m) < N
    # onde a gravação está quando o filme acaba: a música só "termina sozinha" se o arquivo acaba ali
    fim_m = float(emendas[-1][1]) + N / SR - float(emendas[-1][0]) if emendas else (fonte + n) / SR if len(m) else 0.0
    return _saida(out, tr, N, hoje=montagem_de_hoje(edl), acaba=abs(len(m) / SR - fim_m) <= ACABA_S), rel


CALA_SAI_S, CALA_VOLTA_S = 0.09, 0.16


def calar(out: np.ndarray, trechos: list | None) -> np.ndarray:
    """22/12: `trilha.cala` [[de, ate]]: a música some de verdade no trecho (etapas/cala_musica.py), sem estalo nas pontas."""
    for x in trechos or []:
        a, b = int(float(x[0]) * SR), int(float(x[1]) * SR)
        if not 0 <= a < b or a >= len(out):
            continue
        s, v = int(CALA_SAI_S * SR), int(CALA_VOLTA_S * SR)
        i0 = max(0, a - s)
        if a > i0:
            out[i0:a] *= (np.cos(np.linspace(0, np.pi / 2, a - i0)) ** 2)[:, None]
        out[a:min(b, len(out))] = 0
        z = out[b:b + v]
        if len(z):
            z *= (np.sin(np.linspace(0, np.pi / 2, v)) ** 2)[:len(z), None]
    return out


ACABA_S = 0.3


def _saida(out: np.ndarray, tr: dict, N: int, hoje: bool = False, acaba: bool = False) -> np.ndarray:
    """`hoje` (23/12): o resolvedor marca `acorde_final` em todo filme, sem ouvir a música, e ela era cortada em volume cheio. No filme novo ela sai
    devagar sempre, menos quando a gravação de fato termina no fim do filme (`acaba`)."""
    toca = out
    if hoje and len(out):                              # a gravação pode acabar um pouco antes do filme: a saída termina com ela, não no vazio
        p = np.abs(out[-int(3 * SR):]).max(1)
        soa = np.flatnonzero(p > 1e-3 * p.max())
        vazio = len(p) - 1 - int(soa[-1]) if len(soa) else 0
        toca = out[:len(out) - vazio] if vazio < int(1.4 * SR) else out
    calar(out, tr.get("cala"))
    fim = int(1.4 * SR)                                # sem acorde final marcado, a música sai devagar (0,5 s soava interrompida)
    if acaba:                                          # arquivo cortado no meio da música também "acaba": só vale se o som já vem morrendo
        acaba = _rms(toca[-int(0.3 * SR):]) < 0.3 * _rms(toca[-int(3 * SR):])
    if len(toca) > fim and np.abs(toca[-fim:]).max() > 0 and not (acaba if hoje else tr.get("acorde_final")):
        toca[-fim:] *= (np.linspace(1, 0, fim) ** (1.0 if hoje else 1.5))[:, None]      # no filme novo ela é ouvida até quase o fim, como no aprovado
    return out


# ---------------------------------------------------------------- SFX
def _ruido(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def sintetizar(nome: str) -> np.ndarray:
    """Som de reserva determinístico pelo nome (só quando a biblioteca MK_SOM não está nesta máquina)."""
    from scipy.signal import butter, sosfilt

    from motor import sfx_variado as SV
    v = SV.sintetizar_variante(nome)                    # banco de variações das transições (um som por transição, 09/12)
    if v is not None:
        return v
    n0 = nome.lower()
    seed = sum(map(ord, n0))
    if any(k in n0 for k in ("hit", "boom", "impacto", "stamp", "clang", "grave")):
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        f = 48 + 60 * np.exp(-t * 18)
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5.5)
        x += 0.35 * sosfilt(butter(2, 2500, "lp", fs=SR, output="sos"), _ruido(n, seed)) * np.exp(-t * 30)
    elif any(k in n0 for k in ("riser", "reverse")):
        dur = 4.0 if "4" in n0 else 2.0
        n = int(dur * SR)
        t = np.arange(n) / SR
        x = sosfilt(butter(2, [400, 6000], "bp", fs=SR, output="sos"), _ruido(n, seed)) * (t / dur) ** 2
    elif any(k in n0 for k in ("pop", "tick", "ui")):
        n = int(0.08 * SR)
        t = np.arange(n) / SR
        x = np.sin(2 * np.pi * (1800 if "tick" in n0 else 900) * t) * np.exp(-t * 70)
    elif "glitch" in n0:
        n = int(0.35 * SR)
        x = np.sign(np.sin(2 * np.pi * 220 * np.arange(n) / SR)) * (np.random.default_rng(seed).random(n) > 0.6) * 0.5
    elif "heart" in n0:
        n = int(1.2 * SR)
        t = np.arange(n) / SR
        x = sum(np.sin(2 * np.pi * 55 * (t - a)) * np.exp(-np.clip(t - a, 0, None) * 14) * (t >= a) for a in (0.0, 0.28))
    else:                                               # whoosh / swish: ruído com varredura de banda
        dur = 1.1 if "longo" in n0 else 0.45
        n = int(dur * SR)
        t = np.arange(n) / SR
        env = np.sin(np.pi * t / dur) ** 2
        x = np.zeros(n, np.float32)
        r = _ruido(n, seed)
        for k, fc in enumerate(np.linspace(500, 5000, 8)):
            a, b = k * n // 8, (k + 1) * n // 8
            x[a:b] = sosfilt(butter(2, [fc * 0.6, fc * 1.4], "bp", fs=SR, output="sos"), r)[a:b]
        x = x * env
    x = np.asarray(x, np.float32)
    x /= max(1e-6, float(np.abs(x).max()))
    return (x * 10 ** (-1 / 20)).astype(np.float32)


_SFX: dict = {}


def _kit_sfx(nome: str) -> pathlib.Path | None:
    """Efeito da casa embutido no kit (gravação real, licença em packages/kit/assets/sfx/sfx.json)."""
    from motor import config
    p = config.KIT / "assets" / "sfx" / f"{nome}.flac"
    return p if p.exists() else None


def som(nome: str, biblioteca: str | None) -> tuple[np.ndarray, str]:
    """Ordem: efeito registrado pelo dono na biblioteca (ou MK_SOM) -> efeito da casa no kit -> sintético de reserva."""
    cands = [p for p in ((pathlib.Path(biblioteca) / "sfx" / f"{nome}.wav", pathlib.Path(biblioteca) / f"{nome}.wav") if biblioteca else ())
             if p.exists()]
    kit = None if cands else _kit_sfx(nome)
    if kit is not None:
        cands = [kit]
    chave = (nome, str(cands[0]), cands[0].stat().st_mtime) if cands else (nome, None, None)   # som novo na biblioteca vale sem reiniciar
    if chave in _SFX:
        return _SFX[chave]
    origem = "sintetico"
    x = None
    if cands:
        for p in cands[:1]:
            if p.exists():
                import soundfile as sf
                x, sr = sf.read(str(p), dtype="float32", always_2d=True)
                if sr != SR:
                    from scipy.signal import resample_poly
                    x = resample_poly(x, SR, sr, axis=0).astype(np.float32)
                x = _st(x if x.shape[1] > 1 else x[:, 0])
                origem = "kit" if kit is not None else "biblioteca"
                break
    if x is None:
        x = _st(sintetizar(nome))
    _SFX[chave] = (x, origem)
    return _SFX[chave]


def no_agudo(x: np.ndarray, alvo_db: float, hoje: bool = False) -> np.ndarray:
    """23/12: a gravação do que se vê (chiado, faca, sal) no nível em que ela é OUVIDA: a energia acima de 5 kHz vai para `alvo_db` no filme
    pronto (a voz já entra no mix a -14 LUFS: o master quase não mexe). O corpo abaixo de 1,8 kHz desce 8 dB: ali mora a voz, e o que faz a boca salivar está em cima."""
    from scipy.signal import butter, sosfilt
    x = x - 0.6 * sosfilt(butter(2, 1800, "lp", fs=SR, output="sos"), x, axis=0).astype(np.float32)
    h = sosfilt(butter(4, 5000, "hp", fs=SR, output="sos"), x.mean(1))
    if hoje:
        return NIV.chiado(x, h, alvo_db)
    n = max(1, len(h) // int(0.05 * SR))
    q = np.sqrt(np.mean(h[:n * (len(h) // n)].reshape(n, -1) ** 2, axis=1))
    g = 10 ** (alvo_db / 20) / max(1e-6, float(np.percentile(q, 60)))
    return (x * min(g, 0.4 / max(1e-6, float(np.abs(x).max())))).astype(np.float32)


def outra_vez(x: np.ndarray, k: int, dur: float) -> np.ndarray:
    """A k-ésima repetição da mesma gravação no filme (0 = a primeira, sem mexer): o pedaço seguinte dela, se couber e soar tão forte
    quanto o primeiro (o brinde é só no começo); senão, a mesma em outro tom, 4% para cima ou para baixo. Repetir a amostra idêntica soa de máquina."""
    if k <= 0 or len(x) < int(0.1 * SR):
        return x
    n = int(dur * SR)
    if n and len(x) >= (k + 1) * n and NIV.ouvido_db(x[k * n:(k + 1) * n]) > NIV.ouvido_db(x[:n]) - 6.0:
        y = np.array(x[k * n:])
        r = int(0.02 * SR)
        y[:r] *= np.linspace(0, 1, r, dtype=np.float32)[:, None]
        return y
    from scipy.signal import resample_poly
    return resample_poly(x, 100, 100 + 4 * min(3, (k + 1) // 2) * (1 if k % 2 else -1), axis=0).astype(np.float32)


def montar_sfx(edl: dict, biblioteca: str | None, cfg=None, apoio: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Os efeitos do filme numa pista. 22/12: o item com `real` toca a GRAVAÇÃO dele (motor/sfx_gravados.py, só do cache) com o
    pico no instante do som; sem ela no cache toca o `som` antigo, e o relatório diz quais foram na reserva. 23/12: o som do que se vê com
    nível próprio (`real.agudo`) vai para a pista `apoio`, que o mix não abaixa sob a fala."""
    from motor import sfx_gravados as SFXG
    N = int(round(edl["duracao"] * SR))
    fx = np.zeros((N, 2), np.float32)
    origens = {}
    transicoes = []
    gravados, reserva = 0, []
    fps = float(edl.get("formato", {}).get("fps", 30))
    hoje = montagem_de_hoje(edl)
    tocadas: dict[int, int] = {}
    for c in edl.get("sfx", []) or []:
        gr = SFXG.ler(c.get("real"), cfg)
        do_apoio = (c.get("real") or {}).get("papel") == "foley"
        if do_apoio and gr is None:                         # o som do que se vê não tem reserva: imagem muda, nunca um som qualquer
            reserva.append(int(c["real"]["id"]))
            continue
        if gr is not None:
            x, pico_s = gr
            origem = "gravado"
            if hoje and do_apoio:                           # a mesma gravação outra vez no filme: outro pedaço dela, ou outro tom
                k = tocadas[int(c["real"]["id"])] = tocadas.get(int(c["real"]["id"]), 0) + 1
                x = outra_vez(x, k - 1, float(c.get("dur") or 0))
            gravados += 1
        else:
            x, origem = som(c["som"], biblioteca)
            pico_s = None
            if c.get("real"):
                reserva.append(int(c["real"]["id"]))
            origens[c["som"]] = origem
        if c.get("dur") and len(x) > int(float(c["dur"]) * SR) > 0:       # o som do plano acaba com ele, com saída curta
            x = np.array(x[:int(float(c["dur"]) * SR)])
            r = min(len(x), int(0.12 * SR))
            x[-r:] *= np.linspace(1, 0, r, dtype=np.float32)[:, None]
        pan = float(c.get("pan", 0) or 0)
        g = 10 ** ((float(c.get("g", -8)) - 1.0) / 20)
        agudo = (c.get("real") or {}).get("agudo") if gr is not None and apoio is not None else None
        if agudo is not None:
            x, g = no_agudo(x, float(agudo), hoje), 1.0
        elif hoje:
            x, g = NIV.nivelar_efeito(x * g, float(c.get("g", -8)), (c.get("real") or {}).get("papel") or ""), 1.0
        x = x * g * np.array([np.sqrt(0.5 - pan / 2) * 1.414, np.sqrt(0.5 + pan / 2) * 1.414], np.float32)
        t_som = c["t"] + 1 / fps                            # 1 quadro depois: o som casa com o quadro do corte
        if c.get("ancora") == "fim":                        # riser (sfx_variado): o som TERMINA no corte
            i = int(round(t_som * SR)) - len(x)
        elif pico_s is not None and not do_apoio:
            # o som do whip é pedido 0,12 s antes do corte (o sopro do kit não tem pico marcado); a gravação tem: pico NO corte
            adianta = 0.12 if (c.get("transicao") or {}).get("fx") == "whip" else 0.0
            i = int(round((t_som + adianta - pico_s) * SR))
        else:
            i = int(round(max(0.0, t_som) * SR))
        if i < 0:                                           # começo do filme: o que viria antes do 1o quadro é cortado com rampa
            x = np.array(x[-i:])
            r = min(len(x), int(0.004 * SR))
            if r:
                x[:r] *= np.linspace(0, 1, r, dtype=np.float32)[:, None]
            i = 0
        n = min(len(x), N - i)
        if n > 0:
            (fx if agudo is None else apoio)[i:i + n] += x[:n]
        if c.get("transicao"):
            transicoes.append({"t": c["t"], "som": c["som"], "tipo": c["transicao"].get("tipo"), "origem": origem,
                               **({"gravacao": c["real"].get("nome")} if gr is not None else {})})
    extra = {}
    if gravados or reserva:
        extra = {"gravados": gravados, "na_reserva": reserva}
    return fx, {"sfx": len(edl.get("sfx", []) or []), "origens": origens, **extra, **({"transicoes": transicoes} if transicoes else {})}
