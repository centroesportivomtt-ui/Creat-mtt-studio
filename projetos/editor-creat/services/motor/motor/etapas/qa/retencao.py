"""retencao (15/12, onda 3 da releitura, item 17): quem assiste não pode ser perdido. Regra do dono (10/11): «gancho no início,
nada de ar morto, novidade para o olho ou o ouvido a cada poucos segundos, final com convite claro».

Por que existe: ninguém media ar morto. Em "A LINHA" (v11) o bloco "clímax" de intensidade 5 ficou 30,2 a 33,7 s dentro de um
buraco de 4,2 s sem fala; o set (v11) abriu com 6,5 s perto de -30 LUFS, 16 dB abaixo do resto; o fecho fica parado no fim.

O que mede, primeiro no EDL e depois no filme montado:
1. Tempo até o primeiro estímulo (fala, texto ou movimento): no máximo 1 s.
2. Maior trecho sem novidade (corte, texto ou grafismo, zoom de verdade, som desenhado ou fala): no máximo 3 s, salvo pausa
   declarada (bloco com função "pausa"/"respiro"/"silencio" ou `pausa: true`, ou `edl.qa.pausas` [[t0, t1], ...]).
3. Convite no fim: bloco final de convite, fecho com chamada escrita ou fala de chamada no fim.
4. No filme montado: o primeiro estímulo de verdade (voz no stem `voz`, mudança de imagem) e a abertura baixa (primeiros 3 s
   muito abaixo do resto do mix).

O que seguraria (decisão de 15/12, «começa avisando»; no fechamento da onda, BLOQUEIO_LIGADO = False até o gabarito): SÓ o ar morto acima de 3 s com prova no filme montado, isto é, o trecho
que o EDL acusa E em que a imagem fica parada (nenhuma mudança acima do limiar entre quadros a cada 0,25 s) E sem voz (stem
`voz` calado, ou o mix inteiro em silêncio). Sem o filme ou sem como ouvir a voz, é só aviso. Primeiro estímulo tardio, falta
de convite e abertura baixa avisam. Detector novo segurando antes de calibrar já prendeu filme em laço (frase_repetida,
voz_externa): por isso a régua de prova é estrita e o resto avisa até o gabarito da onda 3 medir a precisão.

16/12 (onda 4, frente de ritmo):
5. Energia por segundo no filme montado (janelas de 0,25 s): viva = fala (stem; sem stem, o EDL) OU som desenhado (stem `sfx`;
   sem stem, os efeitos do EDL) OU movimento (imagem). Buraco de mais de 1 s fora de pausa declarada e do fecho é reprovação
   CANDIDATA (ENERGIA_BLOQUEIO_LIGADO = False até a precisão ser provada). Filme sem fala: a música conta como som.
6. Fecho de no máximo 2 s (do início do motion fecho ao fim) e com movimento (nenhum trecho parado de mais de 1 s): avisa.
Medido nos 4 filmes do ar com final.mp4 legível (A LINHA v11, academia v14, set v5, comunicado v11; os outros 3 baixaram
quebrados): 1 buraco candidato (A LINHA v11, 32,0-33,25 s, o clímax mudo que o diagnóstico já tinha visto: verdadeiro) e os 4
fechos com 3,6 a 3,74 s, 3 deles parados por 1,25 a 2,75 s.
"""
from __future__ import annotations

import itertools
import pathlib
import re
import subprocess
import unicodedata

import numpy as np

# 15/12 (fechamento da onda 3): a régua de ar morto não tem precisão medida no gabarito (o limiar de imagem parada foi calibrado em
# 4 filmes com fala, e os 16 trechos de fim de filme dos 108 EDLs eram o fecho de um filme de final corrompido, nunca provados).
# A regra da onda ("nenhuma checagem segura sem precisão medida") vale aqui como nas 5 regras do dono: a prova completa continua
# rodando e o relatório diz "seguraria", mas só avisa. Para segurar, troque para True depois de >= 90% num gabarito.
BLOQUEIO_LIGADO = False
# 16/12 (onda 4, energia por segundo): buraco de mais de 1 s sem fala, som desenhado nem movimento no filme montado é reprovação
# CANDIDATA. Fica desligado pela mesma regra da onda 3: a precisão medida nos 7 filmes do ar (só final.mp4, sem stems; fala e som
# pelo EDL) não chegou a 90% (números no relatório da frente de ritmo). Para segurar, troque para True depois do gabarito.
ENERGIA_BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "retencao", BLOQUEIO_LIGADO
STEMS_DE_FALA = ("voz", "direto", "reais")   # 15/12: quem fala pode estar no som direto (`direto`) ou nos sons reais (`reais`)

LIMITE_PRIMEIRO_S = 1.0           # tempo máximo até o primeiro estímulo
LIMITE_NOVIDADE_S = 3.0           # maior trecho sem novidade
PASSO_FALA_S = 0.5                # fala em curso é novidade contínua (amostrada a cada 0,5 s)
ZOOM_VISIVEL = 1.04               # aproximação dentro do plano que se vê (o 1,02 de todo plano não é novidade, é tique)
FUNCOES_PAUSA = ("pausa", "respiro", "silencio")
FUNCOES_CONVITE = ("convite", "cta", "chamada")
JANELA_CONVITE_S = 10.0           # a chamada falada conta se está nos últimos 10 s (ou no último quarto do filme)
FPS_PROVA = 4.0                   # amostragem da imagem para a prova (a cada 0,25 s)
LIMIAR_MOV = 0.012                # diferença média (0 a 1, cinza 64 px) entre quadros a 0,25 s: abaixo disso a imagem está parada
LIMIAR_VOZ_DB = -45.0             # stem de voz acima disso (RMS de 0,25 s) = alguém falando
LIMIAR_SILENCIO_DB = -50.0        # mix inteiro abaixo disso = silêncio (prova sem stem de voz)
ABERTURA_BAIXA_DB = 10.0          # primeiros 3 s mais de 10 dB abaixo da mediana do mix = abertura sem energia

# 16/12 (onda 4, frente de ritmo): energia por segundo e fecho curto (regra do dono: «nada de ar morto»; diagnóstico: "fecho de no
# máximo 2 s, com movimento"). Janelas de 0,25 s (as mesmas da prova acima).
LIMITE_BURACO_S = 1.0             # mais que isso sem fala, som desenhado nem movimento = buraco de energia
LIMIAR_SFX_DB = -45.0             # stem `sfx` acima disso (RMS de 0,25 s) = som desenhado tocando
SFX_DUR_EDL_S = 0.5               # sem o stem, cada efeito do EDL conta como 0,5 s de som (whoosh, hit, pop curtos)
LIMITE_FECHO_S = 2.0              # fecho (do início do motion fecho até o fim) de no máximo 2 s
FOLGA_FECHO_S = 0.05

# verbos e chamadas de convite (sem acento, minúsculas): «segue», «chama no direct», «comenta», «link na bio»...
_CONVITE = re.compile(r"\b(?:segu\w*|sig[ao]\w*|chama\w*|comenta\w*|compartilh\w*|salv[ae]\w*|marc[ae]\w*|link|bio|clica\w*|clique\w*"
                      r"|manda\w*|vem|venha\w*|agend\w*|acess\w*|whats\w*|zap|direct|dm|liga\w*|reserv\w*|garant\w*|aproveit\w*"
                      r"|pe[cç]a\w*|encomend\w*|visit\w*|inscrev\w*|ative\w*|participe\w*)\b|@")


def _n(txt) -> str:
    s = unicodedata.normalize("NFKD", str(txt or "").lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# ------------------------------------------------------------------ EDL
def pausas_declaradas(edl: dict) -> list[tuple[float, float]]:
    """Trechos em que o silêncio é intencional (o diretor declarou): não contam como ar morto."""
    out = []
    for b in edl.get("blocos") or []:
        if str(b.get("funcao") or "").lower() in FUNCOES_PAUSA or b.get("pausa") is True:
            out.append((float(b["t0"]), float(b["t1"])))
    for p in (edl.get("qa") or {}).get("pausas") or []:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            out.append((float(p[0]), float(p[1])))
    return sorted(out)


def eventos(edl: dict) -> list[tuple[float, str, str]]:
    """Função pura: [(t, tipo, o_que)] de cada novidade do EDL, em ordem. tipo: fala, texto, movimento, som.
    Fala em curso é novidade contínua (cada palavra da legenda e a voz amostrada a cada 0,5 s); o corte, o zoom visível, a
    transição e o efeito de imagem são movimento; camada do kit é texto; efeito sonoro é som."""
    ev: list[tuple[float, str, str]] = []
    for w in (edl.get("legendas") or {}).get("palavras") or []:
        if isinstance(w, (list, tuple)) and len(w) >= 3:
            ev.append((float(w[0]), "fala", f"palavra «{w[2]}»"))
    for v in edl.get("voz") or []:
        t0, t1 = float(v["t0"]), float(v["t1"])
        t = t0
        while t < t1 - 1e-6:
            ev.append((round(t, 3), "fala", f"fala {v.get('id', '')}"))
            t += PASSO_FALA_S
        ev.append((round(t1, 3), "fala", f"fim da fala {v.get('id', '')}"))     # a fala vai até o fim da peça, não até a última amostra
    for k, p in enumerate(sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))):
        t0, t1 = float(p["t0"]), float(p.get("t1") or p["t0"])
        if k > 0 and t0 > 0.05:
            ev.append((t0, "movimento", f"corte {p.get('id', '')}"))
        zs = [float(kf[1]) for kf in p.get("enquadre") or [] if isinstance(kf, (list, tuple)) and len(kf) >= 2]
        if zs and min(zs) > 0 and max(zs) / min(zs) >= ZOOM_VISIVEL:
            ev.append((t0, "movimento", f"zoom {min(zs):.2f}>{max(zs):.2f} em {p.get('id', '')}"))
            if t1 - t0 > LIMITE_NOVIDADE_S:      # aproximação longa: a imagem segue mudando, amostrada como a fala
                t = t0 + PASSO_FALA_S * 2
                while t < t1:
                    ev.append((round(t, 3), "movimento", f"zoom em curso {p.get('id', '')}"))
                    t += PASSO_FALA_S * 2
        if p.get("flash") or p.get("rampa"):
            ev.append((t0, "movimento", f"{'flash' if p.get('flash') else 'rampa'} em {p.get('id', '')}"))
    for m in edl.get("motion") or []:
        if m.get("de") is None:
            continue
        tipo = "movimento" if m.get("modelo") == "transicao" else "texto"
        ev.append((float(m["de"]), tipo, f"{m.get('modelo')} {m.get('id', '')}".strip()))
    for f in edl.get("fx") or []:
        if f.get("t") is not None:
            ev.append((float(f["t"]), "movimento", f"efeito {f.get('nome') or f.get('tipo')}"))
    for s in edl.get("sfx") or []:
        if s.get("t") is not None:
            ev.append((float(s["t"]), "som", f"som {s.get('som')}"))
    return sorted(ev, key=lambda e: e[0])


def _menos_pausas(a: float, b: float, pausas) -> list[tuple[float, float]]:
    """O trecho [a, b] sem as pausas declaradas (o que sobra pode virar dois pedaços)."""
    partes = [(a, b)]
    for x, y in pausas:
        novas = []
        for p, q in partes:
            if y <= p or x >= q:
                novas.append((p, q))
                continue
            if x > p:
                novas.append((p, x))
            if y < q:
                novas.append((y, q))
        partes = novas
    return partes


def fecho_ate_o_fim(edl: dict) -> tuple[float, float] | None:
    """15/12 (fechamento da onda 3): [início do fecho, fim do filme]. O fecho (motion fecho*) É o convite que a regra pede, e a
    cauda depois dele (preta ou parada) já é coberta por quadros_pretos e duracao: não entra na prova de ar morto. Antes, o fecho
    padrão de 3,6 s sem legenda nem som depois da entrada virava "trecho sem novidade" e, com a voz calada e a respiração de
    1,035x abaixo do limiar de imagem, podia segurar a entrega justo no convite."""
    dur = float(edl.get("duracao") or 0.0)
    des = [float(m["de"]) for m in edl.get("motion") or []
           if m.get("de") is not None and (str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho")]
    if not des or min(des) >= dur:
        return None
    return (min(des), dur)


def trechos_sem_novidade(edl: dict, evs=None) -> list[dict]:
    """Função pura: cada trecho sem novidade (do início ao 1o evento, entre eventos e do último ao fim), já sem as pausas
    declaradas e sem o fecho até o fim (`fecho_ate_o_fim`), em ordem decrescente de duração."""
    dur = float(edl.get("duracao") or 0.0)
    ts = sorted({min(max(0.0, e[0]), dur) for e in (evs if evs is not None else eventos(edl))})
    marcos = [0.0] + [t for t in ts if 0.0 < t < dur] + [dur]
    fe = fecho_ate_o_fim(edl)
    pausas = sorted(pausas_declaradas(edl) + ([fe] if fe else []))
    out = []
    for a, b in itertools.pairwise(marcos):
        for p, q in _menos_pausas(a, b, pausas):
            if q - p > 1e-3:
                out.append({"t0": round(p, 2), "t1": round(q, 2), "dur": round(q - p, 2)})
    return sorted(out, key=lambda g: -g["dur"])


def primeiro_estimulo(evs) -> dict:
    """O primeiro evento de fala, texto ou movimento (efeito sonoro sozinho não prende o olho na abertura)."""
    for t, tipo, o_que in evs:
        if tipo in ("fala", "texto", "movimento"):
            return {"t": round(max(0.0, t), 2), "tipo": tipo, "o_que": o_que}
    return {"t": None, "tipo": None, "o_que": "nenhum"}


def convite(edl: dict) -> dict:
    """Existe convite no fim? Bloco final de convite, fecho com chamada escrita (cta ou @) ou fala de chamada no fim."""
    dur = float(edl.get("duracao") or 0.0)
    blocos = sorted(edl.get("blocos") or [], key=lambda b: float(b.get("t1") or 0))
    if blocos and str(blocos[-1].get("funcao") or "").lower() in FUNCOES_CONVITE:
        return {"ok": True, "como": f"bloco {blocos[-1].get('id')} de {blocos[-1].get('funcao')} no fim"}
    for m in edl.get("motion") or []:
        if str(m.get("modelo") or "").startswith("fecho") or m.get("id") == "fecho":
            pr = m.get("props") or {}
            cta = pr.get("cta")
            txt = " ".join(map(str, cta)) if isinstance(cta, list) else str(cta or "")
            if txt.strip():
                return {"ok": True, "como": f"fecho com «{txt.strip()[:60]}»"}
            if any(isinstance(pr.get(k), str) and "@" in pr[k] for k in ("arroba", "apoio")):
                return {"ok": True, "como": f"fecho com {pr.get('arroba') or pr.get('apoio')}"}
    desde = min(dur - JANELA_CONVITE_S, dur * 0.75)
    fala = [str(w[2]) for w in (edl.get("legendas") or {}).get("palavras") or [] if float(w[0]) >= desde]
    fala += [str(v.get("texto") or "") for v in edl.get("voz") or [] if float(v.get("t0") or 0) >= desde]
    m = _CONVITE.search(_n(" ".join(fala)))
    if m:
        return {"ok": True, "como": f"fala de chamada no fim («{m.group(0)}»)"}
    return {"ok": False, "como": "nenhum convite no fim (bloco de convite, chamada no fecho ou fala de chamada)"}


def medir_edl(edl: dict) -> dict:
    """Função pura: as medidas de retenção no EDL (a montagem, o diretor e o teste usam direto)."""
    evs = eventos(edl)
    gaps = trechos_sem_novidade(edl, evs)
    pe = primeiro_estimulo(evs)
    if pe["t"] is None:
        pe["t"] = round(float(edl.get("duracao") or 0.0), 2)
    return {"primeiro_estimulo": pe,
            "maior_trecho": gaps[0] if gaps else {"t0": 0.0, "t1": 0.0, "dur": 0.0},
            "trechos_longos": [g for g in gaps if g["dur"] > LIMITE_NOVIDADE_S],
            "convite": convite(edl), "pausas": [[round(a, 2), round(b, 2)] for a, b in pausas_declaradas(edl)],
            "eventos": len(evs)}


# ------------------------------------------------------------------ filme montado (a prova)
def diferencas_imagem(final, ini: float = 0.0, dur: float | None = None, fps: float = FPS_PROVA) -> np.ndarray | None:
    """Diferença média (0 a 1) entre quadros consecutivos do trecho [ini, ini + dur] amostrados a `fps` (cinza, 64 px de
    largura). Só o trecho é decodificado (a prova olha os buracos do EDL, não o filme inteiro). None quando o ffmpeg não lê."""
    w, h = 64, 112
    cmd = ["ffmpeg", "-nostdin", "-v", "error"] + (["-ss", f"{max(0.0, ini):.3f}"] if ini > 0 else []) + ["-i", str(final)]
    cmd += (["-t", f"{dur:.3f}"] if dur is not None else []) + ["-an", "-vf", f"fps={fps},scale={w}:{h},format=gray",
                                                                  "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    r = subprocess.run(cmd, capture_output=True, check=False)
    n = len(r.stdout) // (w * h)
    if r.returncode != 0 or n < 2:
        return None
    q = np.frombuffer(r.stdout[: n * w * h], np.uint8).reshape(n, h, w).astype(np.float32) / 255.0
    return np.abs(np.diff(q, axis=0)).mean(axis=(1, 2))


def rms_db(x: np.ndarray, sr: int, passo: float = 0.25) -> np.ndarray:
    """RMS em dBFS por janela de `passo` s (mono)."""
    if x.ndim > 1:
        x = x.mean(1)
    h = max(1, int(sr * passo))
    n = len(x) // h
    if n < 1:
        return np.zeros(0)
    return 20 * np.log10(np.sqrt(np.mean(x[: n * h].reshape(n, h).astype(np.float64) ** 2, axis=1)) + 1e-9)


def janela(db, a: float, b: float, passo: float = 0.25):
    """O pedaço [a, b] de uma série por janela de `passo` s (None continua None)."""
    if db is None:
        return None
    return db[max(0, int(a / passo)):max(0, int(np.ceil(b / passo)))]


def _ler(arq):
    import soundfile as sf
    x, sr = sf.read(str(arq), dtype="float32", always_2d=True)
    return x.mean(1), sr


def provar(diffs, voz_db, mix_db) -> dict:
    """Função pura: um trecho do filme montado está morto? Recebe as séries JÁ do trecho: diferenças de imagem, RMS do stem de
    voz e RMS do mix. Morto = imagem parada (nenhuma diferença acima de LIMIAR_MOV) E sem voz (stem de voz calado; sem o stem,
    o mix em silêncio). Sem a imagem ou sem como ouvir a voz, não há prova (só aviso)."""
    out: dict = {"morto": False}
    if diffs is None or not len(diffs):
        out["prova"] = "sem a imagem do filme montado"
        return out
    imagem_max = float(np.max(diffs))
    out["imagem_max"] = round(imagem_max, 4)
    parada = imagem_max < LIMIAR_MOV
    calado = None
    if voz_db is not None and len(voz_db):
        out["voz_max_db"] = round(float(np.max(voz_db)), 1)
        calado = float(np.max(voz_db)) < LIMIAR_VOZ_DB
    elif mix_db is not None and len(mix_db):
        out["mix_max_db"] = round(float(np.max(mix_db)), 1)
        calado = float(np.max(mix_db)) < LIMIAR_SILENCIO_DB
    if calado is None:
        out["prova"] = "sem como ouvir a voz (sem stem de voz)"
        return out
    out["morto"] = bool(parada and calado)
    if out["morto"]:
        out["prova"] = "imagem parada e sem voz"
    elif not parada:
        out["prova"] = "a imagem muda"
    elif voz_db is not None and len(voz_db):
        out["prova"] = "tem voz no trecho"
    else:                                   # 15/12: sem o stem, som no mix pode ser só a música; não prova que alguém fala
        out["prova"] = "sem como ouvir a voz (sem stem de voz e o mix tem som)"
    return out


def primeiro_no_filme(diffs, voz_db, passo: float = 0.25) -> float | None:
    """Função pura: o primeiro instante com voz (stem) ou mudança de imagem acima do limiar, contado do início do filme
    (diffs[i] é a mudança que aparece no quadro i + 1)."""
    ts = []
    if diffs is not None and len(diffs):
        k = np.nonzero(diffs >= LIMIAR_MOV)[0]
        if len(k):
            ts.append((int(k[0]) + 1) / FPS_PROVA)
    if voz_db is not None and len(voz_db):
        k = np.nonzero(voz_db >= LIMIAR_VOZ_DB)[0]
        if len(k):
            ts.append(int(k[0]) * passo)
    return round(min(ts), 2) if ts else None


def abertura_baixa(mix_db, passo: float = 0.25) -> float | None:
    """Quantos dB os primeiros 3 s ficam abaixo da mediana do mix (None se o mix é curto demais)."""
    if mix_db is None or len(mix_db) < int(8 / passo):
        return None
    ini = mix_db[: int(3 / passo)]
    ativo = mix_db[mix_db > -70]
    if not len(ativo):
        return None
    return round(float(np.median(ativo) - np.median(ini)), 1)


def fala_db(series: list) -> np.ndarray | None:
    """Função pura (15/12, fechamento da onda 3): o RMS de quem fala por janela = o maior entre os stems de fala presentes
    (voz, direto, reais). Antes só o stem `voz` contava: a fala no som direto de quem aparece (sem legenda) passava por calada,
    e o talking head no tripé mexe pouco a imagem. None sem nenhuma série."""
    xs = [np.asarray(x) for x in series if x is not None and len(x)]
    if not xs:
        return None
    n = max(len(x) for x in xs)
    return np.max(np.stack([np.pad(x, (0, n - len(x)), constant_values=-200.0) for x in xs]), axis=0)


def _sons(c):
    """(RMS de quem fala, RMS do mix) do filme montado, por janela de 0,25 s. Cada um None quando falta. 15/12: quem fala é o
    maior entre os stems voz, direto e reais (`fala_db`); sem o stem `voz` não há prova (a fala pode estar na música do mix)."""
    voz_db = mix_db = None
    try:
        st = c.stems or {}
        if "voz" in st:
            series = []
            for nome in STEMS_DE_FALA:
                if nome in st:
                    x, sr = _ler(st[nome])
                    series.append(rms_db(x, sr))
            voz_db = fala_db(series)
    except Exception:  # noqa: BLE001 - sem o stem, a prova fica sem a voz (só aviso)
        voz_db = None
    try:
        if c.mix is not None:
            x, sr = _ler(c.mix)
        else:
            from motor.etapas.montagem.comum import SR
            x, sr = c.audio_final().mean(1), SR
        mix_db = rms_db(x, sr)
    except Exception:  # noqa: BLE001 - sem o mix, sem prova de silêncio
        mix_db = None
    return voz_db, mix_db


# ------------------------------------------------------------------ 16/12: energia por segundo e fecho (onda 4, frente de ritmo)
def _janelas_de_intervalos(intervalos, n: int, passo: float = 0.25) -> np.ndarray:
    """Máscara de n janelas de `passo` s tocadas por algum intervalo [a, b]."""
    m = np.zeros(n, bool)
    for a, b in intervalos:
        i0, i1 = max(0, int(np.floor(float(a) / passo))), min(n, int(np.ceil(float(b) / passo)))
        if i1 > i0:
            m[i0:i1] = True
    return m


def energia_por_janela(n: int, diffs=None, fala=None, som=None, passo: float = 0.25) -> dict:
    """Função pura: de cada janela de `passo` s, o que a mantém viva. `diffs` = diferenças de imagem entre amostras consecutivas
    (diffs[j] cobre a janela j); `fala` e `som` = máscaras booleanas por janela (já decididas pelo stem ou pelo EDL).
    Devolve {"mov", "fala", "som", "viva"} (máscaras de n janelas)."""
    mov = np.zeros(n, bool)
    if diffs is not None and len(diffs):
        k = min(n, len(diffs))
        mov[:k] = np.asarray(diffs[:k]) >= LIMIAR_MOV
    f = np.zeros(n, bool) if fala is None else np.r_[np.asarray(fala, bool), np.zeros(max(0, n - len(fala)), bool)][:n]
    s = np.zeros(n, bool) if som is None else np.r_[np.asarray(som, bool), np.zeros(max(0, n - len(som)), bool)][:n]
    return {"mov": mov, "fala": f, "som": s, "viva": mov | f | s}


def buracos_de_energia(viva, excluir=(), passo: float = 0.25, limite: float = LIMITE_BURACO_S) -> list[dict]:
    """Função pura: os trechos de janelas mortas seguidas com mais de `limite` s, fora dos intervalos de `excluir` (pausas declaradas
    e o fecho, que tem régua própria). Em ordem decrescente de duração."""
    viva = np.asarray(viva, bool).copy()
    viva |= _janelas_de_intervalos(excluir, len(viva), passo)       # trecho excluído não é buraco (nem emenda dois buracos)
    out, i, n = [], 0, len(viva)
    while i < n:
        if viva[i]:
            i += 1
            continue
        j = i
        while j < n and not viva[j]:
            j += 1
        if (j - i) * passo > limite + 1e-9:
            out.append({"t0": round(i * passo, 2), "t1": round(j * passo, 2), "dur": round((j - i) * passo, 2)})
        i = j
    return sorted(out, key=lambda g: -g["dur"])


def fala_do_edl(edl: dict, n: int, passo: float = 0.25) -> np.ndarray:
    """Sem o stem de voz: as janelas com fala segundo o EDL (peças de voz e palavras da legenda)."""
    iv = [(v["t0"], v["t1"]) for v in edl.get("voz") or [] if v.get("t0") is not None and v.get("t1") is not None]
    iv += [(w[0], w[1]) for w in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(w, (list, tuple)) and len(w) >= 2]
    return _janelas_de_intervalos(iv, n, passo)


def som_do_edl(edl: dict, n: int, passo: float = 0.25) -> np.ndarray:
    """Sem o stem de efeitos: cada efeito sonoro do EDL vale SFX_DUR_EDL_S s a partir do seu instante. 16/12 (fechamento, achado
    do revisor): o som de âncora "fim" (o riser que TERMINA no corte do auge) vale os SFX_DUR_EDL_S s ANTES do instante; antes
    a janela que ele enche contava morta e a de depois contava viva."""
    iv = []
    for s in edl.get("sfx") or []:
        if s.get("t") is None:
            continue
        t = float(s["t"])
        iv.append((max(0.0, t - SFX_DUR_EDL_S), t) if s.get("ancora") == "fim" else (t, t + SFX_DUR_EDL_S))
    return _janelas_de_intervalos(iv, n, passo)


def medir_fecho(edl: dict, diffs=None, passo: float = 0.25) -> dict | None:
    """Função pura: o fecho (início do motion fecho até o fim do filme) tem no máximo 2 s e mexe? `diffs` = diferenças de imagem
    DO FECHO (amostras a `passo` s a partir do início dele). parado_s = maior trecho sem mudança acima do limiar. None sem fecho."""
    fe = fecho_ate_o_fim(edl)
    if fe is None:
        return None
    from motor.etapas.linguagens import FECHO_VENDE_S
    vende = any(m.get("id") == "fecho" and (m.get("props") or {}).get("vende") for m in edl.get("motion") or [])      # 23/12: anúncio de cliente
    limite = FECHO_VENDE_S if vende else LIMITE_FECHO_S
    out = {"t0": round(fe[0], 2), "dur": round(fe[1] - fe[0], 2), "longo": fe[1] - fe[0] > limite + FOLGA_FECHO_S}
    if diffs is not None and len(diffs):
        mexe = np.asarray(diffs) >= LIMIAR_MOV
        maior, run = 0, 0
        for x in mexe:
            run = 0 if x else run + 1
            maior = max(maior, run)
        out["parado_s"] = round(maior * passo, 2)
        out["parado"] = maior * passo > LIMITE_BURACO_S + 1e-9 or not mexe.any()
    return out


def _sfx_db(c):
    try:
        st = c.stems or {}
        if "sfx" in st:
            x, sr = _ler(st["sfx"])
            return rms_db(x, sr)
    except Exception:  # noqa: BLE001 - sem o stem, o som desenhado vem do EDL
        return None
    return None


def energia_do_filme(c, voz_db, mix_db, sem_fala: bool) -> dict | None:
    """Energia por segundo no filme montado. Fala: o stem (voz, direto, reais) quando existe; sem ele, o EDL. Som desenhado: o
    stem `sfx`; sem ele, os efeitos do EDL. Filme sem fala (só música): a música também conta como som (é ela que leva o filme).
    Movimento: diferença de imagem a cada 0,25 s. Fora: pausas declaradas e o fecho (régua própria em medir_fecho)."""
    dur = float(c.edl.get("duracao") or 0.0)
    if dur <= 0:
        return None
    diffs = diferencas_imagem(c.final, 0.0, dur)
    if diffs is None:
        return None
    n = int(np.ceil(dur / 0.25))
    fonte_fala = "stem" if voz_db is not None else "EDL"
    fala = (np.asarray(voz_db) >= LIMIAR_VOZ_DB) if voz_db is not None else fala_do_edl(c.edl, n)
    sd = _sfx_db(c)
    som = (sd >= LIMIAR_SFX_DB) if sd is not None else som_do_edl(c.edl, n)
    if sem_fala and mix_db is not None:
        som = np.r_[som, np.zeros(max(0, n - len(som)), bool)][:n] | np.r_[mix_db >= LIMIAR_SILENCIO_DB, np.zeros(max(0, n - len(mix_db)), bool)][:n]
    e = energia_por_janela(n, diffs, fala, som)
    fe = fecho_ate_o_fim(c.edl)
    buracos = buracos_de_energia(e["viva"], pausas_declaradas(c.edl) + ([fe] if fe else []))
    return {"buracos": buracos, "fala_pelo": fonte_fala, "som_pelo": "stem" if sd is not None else "EDL",
            "viva_pct": round(100 * float(e["viva"].mean()), 1), "diffs": diffs}


# ------------------------------------------------------------------ checagem
def checar(c):
    m = medir_edl(c.edl)
    avisos, segura, evid = [], [], []
    pe = m["primeiro_estimulo"]
    if pe["t"] > LIMITE_PRIMEIRO_S:
        avisos.append(f"primeiro estímulo só aos {pe['t']:.2f} s ({pe['o_que']}); o gancho pede algo antes de 1 s")
    if not m["convite"]["ok"]:
        avisos.append("sem convite no fim (bloco de convite, chamada no fecho ou fala de chamada)")
    final_ok = getattr(c, "final", None) is not None and pathlib.Path(c.final).exists()
    voz_db, mix_db = _sons(c) if final_ok else (None, None)
    # 15/12 (fechamento da onda 3): filme sem fala (só música) tem o stem de voz calado do começo ao fim, e a música não conta
    # como novidade na prova: qualquer plano longo e quieto viraria "ar morto". Sem fala no EDL, a prova só informa.
    sem_fala = not (c.edl.get("voz") or [])
    provas = []
    for g in m["trechos_longos"]:
        if final_ok:
            # 0,1 s de margem nas pontas: o evento que abre o trecho (o corte) não conta como movimento dentro dele
            a, b = g["t0"] + 0.1, g["t1"] - 0.1
            p = provar(diferencas_imagem(c.final, a, b - a), janela(voz_db, a, b), janela(mix_db, a, b))
        else:
            p = {"morto": False, "prova": "sem o filme montado"}
        if p["morto"] and sem_fala:
            p = {**p, "morto": False, "prova": "imagem parada num filme sem fala (só música): não se prova ar morto"}
        provas.append({**g, **p})
        if p["morto"]:
            segura.append(g)
            q = c.quadro((g["t0"] + g["t1"]) / 2)
            if q is not None:
                evid.append(c.salvar_quadro(q, f"ar_morto_{len(segura)}.jpg"))
        else:
            avisos.append(f"{g['dur']:.1f} s sem novidade no EDL ({g['t0']:.1f}-{g['t1']:.1f} s): {p['prova']}")
    no_filme = primeiro_no_filme(diferencas_imagem(c.final, 0.0, 2.5), janela(voz_db, 0.0, 2.5)) if final_ok else None
    if no_filme is not None and no_filme > LIMITE_PRIMEIRO_S and pe["t"] <= LIMITE_PRIMEIRO_S:
        avisos.append(f"no filme montado o primeiro estímulo vem aos {no_filme:.2f} s (o EDL dizia {pe['t']:.2f} s)")
    baixa = abertura_baixa(mix_db)
    if baixa is not None and baixa > ABERTURA_BAIXA_DB:
        avisos.append(f"abertura baixa: os primeiros 3 s ficam {baixa:.0f} dB abaixo do resto do filme")
    # 16/12 (onda 4): energia por segundo (buraco > 1 s sem fala, som desenhado nem movimento) e fecho de no máximo 2 s com movimento
    energia = energia_do_filme(c, voz_db, mix_db, sem_fala) if final_ok else None
    candidatos = []
    if energia is not None:
        candidatos = energia["buracos"]
        if candidatos:
            txt = "; ".join(f"{g['dur']:.2f} s ({g['t0']:.2f}-{g['t1']:.2f} s)" for g in candidatos[:5])
            avisos.append(f"energia: {len(candidatos)} buraco(s) de mais de {LIMITE_BURACO_S:.0f} s sem fala, som desenhado nem movimento: "
                          f"{txt} (fala pelo {energia['fala_pelo']}, som pelo {energia['som_pelo']}); cubra ou declare a pausa"
                          + ("" if ENERGIA_BLOQUEIO_LIGADO else " (reprovação candidata; em observação até medir a precisão)"))
    fe_diffs = None
    fe_rng = fecho_ate_o_fim(c.edl)
    if fe_rng is not None and energia is not None:
        fe_diffs = energia["diffs"][int(fe_rng[0] / 0.25):]
    fecho = medir_fecho(c.edl, fe_diffs)
    if fecho is not None:
        if fecho["longo"]:
            avisos.append(f"fecho de {fecho['dur']:.1f} s (máximo {LIMITE_FECHO_S:.0f} s): encurte o fecho")
        if fecho.get("parado"):
            avisos.append(f"fecho parado por {fecho['parado_s']:.1f} s: o fecho precisa de movimento até o fim")
    valor = {"primeiro_estimulo_s": pe["t"], "primeiro_no_filme_s": no_filme, "maior_trecho": m["maior_trecho"],
             "trechos_longos": provas, "convite": m["convite"], "abertura_db_abaixo": baixa, "pausas": m["pausas"],
             "energia": None if energia is None else {k: v for k, v in energia.items() if k != "diffs"}, "fecho": fecho}
    if candidatos and ENERGIA_BLOQUEIO_LIGADO and not segura:
        det = ("buraco de energia no filme montado: " + "; ".join(f"{g['dur']:.2f} s ({g['t0']:.2f}-{g['t1']:.2f} s)" for g in candidatos[:5])
               + "; avisos: " + "; ".join(avisos))
        return {"ok": False, "bloqueia": True, "valor": valor, "detalhe": det}
    if segura:
        det = ("ar morto com prova no filme montado: " + "; ".join(f"{g['dur']:.1f} s ({g['t0']:.1f}-{g['t1']:.1f} s) com imagem parada e "
               "sem voz" for g in segura) + ". Cubra com corte, zoom, texto na palavra ou som desenhado, ou declare a pausa")
        if not BLOQUEIO_LIGADO:
            det += " (seguraria; em observação até o gabarito medir a precisão)"
        if avisos:
            det += "; avisos: " + "; ".join(avisos)
        return {"ok": False, "bloqueia": BLOQUEIO_LIGADO or bool(candidatos and ENERGIA_BLOQUEIO_LIGADO), "valor": valor, "detalhe": det,
                "evidencia": evid}
    if avisos:
        return {"ok": False, "bloqueia": False, "valor": valor, "detalhe": "aviso de retenção: " + "; ".join(avisos)}
    return {"ok": True, "valor": valor,
            "detalhe": (f"1o estímulo aos {pe['t']:.2f} s, maior trecho sem novidade {m['maior_trecho']['dur']:.1f} s, "
                        f"convite: {m['convite']['como']}")}
