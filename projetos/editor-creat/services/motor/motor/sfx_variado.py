"""SFX VARIADO: um som por transição, nunca o mesmo seguido (regra do dono, 09/12/2026).

Antes, cada tipo de transição do modelo tinha UM som fixo (todo whip soava "whip"); um filme com 6 whips repetia o mesmo
arquivo 6 vezes. Agora o resolvedor marca cada som de transição (`_transicao`) e `variar` escolhe o som de cada uma:

- o TIPO do som vem do fx da transição: corte seco (flash, glitch, pixelize, match), whoosh (whip, chicote, zoom_blur, máscara,
  aba71, pessoa), impacto, ambiência (fade, luma) e riser, que substitui o som da transição que entra no AUGE (bloco do
  drop ou de intensidade 5) e TERMINA no corte (`ancora: "fim"`), para o pico cair no quadro certo;
- cada tipo tem um banco (BANCO): primeiro as gravações reais do kit da casa (packages/kit/assets/sfx, Sonniss GDC), depois
  variações sintetizadas aqui (o dono pode registrar `<nome>.wav` na biblioteca e a gravação dele substitui a síntese);
- a 1a transição de cada som fica com o som que o modelo escolheu; as seguintes rodam o banco: nunca o mesmo arquivo em duas
  transições seguidas, no máximo MAX_USOS vezes no filme enquanto houver alternativa, e longe (VIZINHO_S) do mesmo som
  usado por outro evento (chip, texto na tela);
- determinístico: a ordem dentro do banco vem de um hash do projeto + transições (mesma EDL, mesmo resultado; projetos
  diferentes, arranjos diferentes);
- o nível nunca sobe: g final = min(g pedido, teto do tipo). O ducking sob a voz e os limitadores do master (mix.py) seguem
  valendo por cima, então o pico total continua abaixo de -1 dBTP;
- o EDL registra em cada item: `transicao: {tipo, fx, de}` (`de` = som que o modelo tinha pedido).
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter

import numpy as np

TIPOS = ("corte_seco", "whoosh", "impacto", "riser", "ambiencia")
MAX_USOS = 2
VIZINHO_S = 0.8                  # o mesmo som de outro evento (chip, texto) a menos disso não entra na transição
AUGE_TOL = 0.06

FX_TIPO = {
    "whip": "whoosh", "mascara": "whoosh", "aba71": "whoosh", "chicote": "whoosh", "zoom_blur": "whoosh", "pessoa": "whoosh",
    "impacto": "impacto",
    "flash": "corte_seco", "glitch": "corte_seco", "pixelize": "corte_seco", "match": "corte_seco", "corte_batida": "corte_seco",
    "salto": "corte_seco",
    "fade": "ambiencia", "luma": "ambiencia",
}

# primeiro as gravações reais do kit, depois as variações sintetizadas (ver VARIANTES)
BANCO = {
    "whoosh": ("whoosh_curto", "embaralha", "abre", "swish_ar", "whoosh_descendo", "whoosh_grave_longo"),
    "impacto": ("impacto", "boom_sub", "stamp_seco", "clang_curto"),
    "corte_seco": ("tick_seco", "clique_fita", "pop_curto", "tick_duplo", "glitch_curto"),
    "riser": ("riser_curto", "reverse_ar", "riser_tenso", "riser_baixo"),
    "ambiencia": ("cta", "ar_respiro", "ar_sala", "vento_suave", "risco"),
}
TETO_DB = {"whoosh": -5.0, "impacto": -5.0, "corte_seco": -9.0, "riser": -10.0, "ambiencia": -11.0}
# banco esgotado: empresta do tipo mais parecido antes de repetir
PARENTES = {"whoosh": ("ambiencia", "corte_seco"), "impacto": ("corte_seco", "whoosh"), "corte_seco": ("impacto", "whoosh"),
            "riser": ("whoosh", "ambiencia"), "ambiencia": ("whoosh", "riser")}


def _no_kit(nome: str) -> bool:
    try:
        from motor import config
        return (config.KIT / "assets" / "sfx" / f"{nome}.flac").exists()
    except Exception:  # noqa: BLE001 - sem config (ferramenta solta): trata como sintético, a ordem continua determinística
        return False


def _ordem(sem: str, nome: str) -> str:
    return hashlib.sha256(f"{sem}|{nome}".encode()).hexdigest()


def tipo_da_transicao(fx: str, corte: float, auges) -> str:
    if any(abs(float(a) - corte) <= AUGE_TOL for a in auges or ()):
        return "riser"
    return FX_TIPO.get(fx, "whoosh")


def variar(sfx: list, auges=(), semente: str = "", evitar=()) -> list[dict]:
    """Escolhe, NO LUGAR, o som de cada item de `sfx` marcado com `_transicao` {fx, corte} pelo resolvedor (o item continua o
    mesmo dict: quem guardou referência a ele, como o pan do whip, segue valendo). Devolve o registro [{t, tipo, fx, som, de}]."""
    trans = sorted((c for c in sfx if isinstance(c.get("_transicao"), dict)), key=lambda c: float(c["_transicao"]["corte"]))
    if not trans:
        return []
    outros = [(float(c["t"]), c.get("som")) for c in sfx if not isinstance(c.get("_transicao"), dict)]
    sem = hashlib.sha256(json.dumps([semente, [(c["_transicao"]["fx"], c["som"], round(float(c["_transicao"]["corte"]), 2))
                                               for c in trans]], ensure_ascii=False).encode()).hexdigest()
    evitar = set(evitar or ())
    usos: Counter = Counter()
    anterior = None
    registro = []
    for c in trans:
        info = c.pop("_transicao")
        fx, corte, orig = str(info["fx"]), float(info["corte"]), c["som"]
        tipo = tipo_da_transicao(fx, corte, auges)
        proprio = tipo != "riser"                         # o riser substitui o som da transição; os outros partem dele
        pool = ([orig] if proprio else []) + [n for n in BANCO[tipo] if n != orig and n not in evitar]
        perto = {s for t, s in outros if abs(t - float(c["t"])) <= VIZINHO_S}

        def livre(n):
            return n != anterior and usos[n] < MAX_USOS

        ok = [n for n in pool if livre(n) and n not in perto] or [n for n in pool if livre(n)]
        if not ok:                                        # banco do tipo esgotado: empresta do parente antes de repetir
            ok = [n for k in PARENTES[tipo] for n in BANCO[k] if livre(n) and n not in evitar]
        if not ok:
            ok = [n for n in pool if n != anterior] or pool
        escolha = min(ok, key=lambda n: (usos[n], 0 if (proprio and n == orig) else 1, 0 if _no_kit(n) else 1, _ordem(sem, n)))
        usos[escolha] += 1
        anterior = escolha
        c["som"] = escolha
        c["g"] = round(min(float(c.get("g", -8)), TETO_DB[tipo]), 2)
        if tipo == "riser":
            c["t"] = round(corte, 3)
            c["ancora"] = "fim"                           # o riser termina no corte (montagem: trilha.montar_sfx)
        c["transicao"] = {"tipo": tipo, "fx": fx, "de": orig}
        registro.append({"t": c["t"], "tipo": tipo, "fx": fx, "som": escolha, "de": orig})
    return registro


# ---------------------------------------------------------------- variações sintetizadas
# Só para os nomes do BANCO que não existem no kit nem na biblioteca do dono. Pico de -12 dBFS (o kit real fica entre -10
# e -14), rampa de entrada e de saída em todos (nada de estalo), semente fixa pelo nome (mesmo nome, mesmo som).
SR = 48000
PICO_DB = -12.0


def _ruido(n: int, nome: str) -> np.ndarray:
    return np.random.default_rng(sum(map(ord, nome)) * 7919).standard_normal(n)


def _bp(x, lo, hi):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, [lo, hi], "bp", fs=SR, output="sos"), x)


def _lp(x, fc):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, fc, "lp", fs=SR, output="sos"), x)


def _varredura(r, dur, f0, f1, env):
    n = int(dur * SR)
    x = np.zeros(n)
    k = 10
    for i, fc in enumerate(np.geomspace(f0, f1, k)):
        a, b = i * n // k, (i + 1) * n // k
        x[a:b] = _bp(r[:n], fc * 0.6, min(fc * 1.5, SR / 2 - 100))[a:b]
    return x * env


def _swish_ar(nome):
    dur = 0.3
    t = np.arange(int(dur * SR)) / SR
    return _varredura(_ruido(len(t), nome), dur, 1500, 7000, np.sin(np.pi * t / dur) ** 3)


def _whoosh_descendo(nome):
    dur = 0.55
    t = np.arange(int(dur * SR)) / SR
    return _varredura(_ruido(len(t), nome), dur, 5000, 400, np.sin(np.pi * (t / dur) ** 0.7) ** 2)


def _whoosh_grave_longo(nome):
    dur = 0.9
    t = np.arange(int(dur * SR)) / SR
    return _lp(_varredura(_ruido(len(t), nome), dur, 200, 1800, np.sin(np.pi * t / dur) ** 2), 2500)


def _hit(nome, f0, f1, queda, dur, brilho):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = f0 + f1 * np.exp(-t * 22)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * queda)
    return x + brilho * _lp(_ruido(n, nome), 3000) * np.exp(-t * 40)


def _boom_sub(nome):
    return _hit(nome, 38, 45, 3.5, 1.1, 0.15)


def _stamp_seco(nome):
    return _hit(nome, 90, 120, 14.0, 0.35, 0.6)


def _clang_curto(nome):
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    parc = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((310, 1.0), (787, 0.6), (1423, 0.4), (2210, 0.25)))
    return parc * np.exp(-t * 9) + _hit(nome, 70, 60, 10.0, 0.5, 0.3)


def _clique(nome, f, dur=0.04):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return _bp(_ruido(n, nome), f * 0.7, f * 1.4) * np.exp(-t * 120)


def _tick_seco(nome):
    t = np.arange(int(0.06 * SR)) / SR
    return np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 90)


def _clique_fita(nome):
    return _clique(nome, 3200, 0.035)


def _pop_curto(nome):
    t = np.arange(int(0.09 * SR)) / SR
    f = 700 + 500 * np.exp(-t * 60)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 55)


def _tick_duplo(nome):
    um = _tick_seco(nome)
    x = np.zeros(int(0.12 * SR))
    x[:len(um)] += um
    i = int(0.055 * SR)
    x[i:i + len(um)] += 0.7 * um[:len(x) - i]
    return x


def _glitch_curto(nome):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    porta = (np.floor(t * 90) % 2 == 0).astype(float)
    return np.sign(np.sin(2 * np.pi * 330 * t)) * porta * 0.5 + 0.3 * _bp(_ruido(n, nome), 2000, 6000) * porta


def _riser(nome, dur, lo, hi):
    n = int(dur * SR)
    t = np.arange(n) / SR
    r = _ruido(n, nome)
    x = _varredura(r, dur, lo, hi, (t / dur) ** 2.2)
    tom = np.sin(2 * np.pi * np.cumsum(lo * 0.5 + (hi * 0.08) * (t / dur) ** 2) / SR) * (t / dur) ** 3 * 0.4
    return x + tom


def _riser_curto(nome):
    return _riser(nome, 1.0, 500, 6000)


def _riser_tenso(nome):
    return _riser(nome, 1.2, 900, 9000)


def _riser_baixo(nome):
    return _lp(_riser(nome, 1.2, 150, 1600), 2200)


def _reverse_ar(nome):
    dur = 0.8
    t = np.arange(int(dur * SR)) / SR
    x = _varredura(_ruido(len(t), nome), dur, 600, 5000, np.exp(-t * 6))
    return x[::-1]


def _ar(nome, dur, lo, hi, ataque):
    n = int(dur * SR)
    t = np.arange(n) / SR
    env = np.minimum(1.0, t / ataque) * np.minimum(1.0, (dur - t) / (dur * 0.5))
    return _bp(_ruido(n, nome), lo, hi) * env ** 1.5


def _ar_respiro(nome):
    return _ar(nome, 1.0, 300, 2500, 0.35)


def _ar_sala(nome):
    return _ar(nome, 1.4, 150, 1100, 0.5)


def _vento_suave(nome):
    dur = 1.6
    t = np.arange(int(dur * SR)) / SR
    return _lp(_varredura(_ruido(len(t), nome), dur, 300, 1200, np.sin(np.pi * t / dur) ** 2), 1800)


VARIANTES = {
    "swish_ar": _swish_ar, "whoosh_descendo": _whoosh_descendo, "whoosh_grave_longo": _whoosh_grave_longo,
    "boom_sub": _boom_sub, "stamp_seco": _stamp_seco, "clang_curto": _clang_curto,
    "tick_seco": _tick_seco, "clique_fita": _clique_fita, "pop_curto": _pop_curto, "tick_duplo": _tick_duplo,
    "glitch_curto": _glitch_curto,
    "riser_curto": _riser_curto, "reverse_ar": _reverse_ar, "riser_tenso": _riser_tenso, "riser_baixo": _riser_baixo,
    "ar_respiro": _ar_respiro, "ar_sala": _ar_sala, "vento_suave": _vento_suave,
}


def sintetizar_variante(nome: str) -> np.ndarray | None:
    """Som sintetizado de um nome do BANCO (mono float32, pico -12 dBFS, rampas de 3 ms) ou None se o nome não é daqui."""
    f = VARIANTES.get(nome)
    if f is None:
        return None
    x = np.asarray(f(nome), np.float64)
    r = min(int(0.003 * SR), len(x) // 4)
    if r > 0:                                            # rampa de ganho nas pontas: nunca corte seco (estalo)
        x[:r] *= np.linspace(0, 1, r)
        x[-r:] *= np.linspace(1, 0, r)
    x /= max(1e-9, float(np.abs(x).max()))
    return (x * 10 ** (PICO_DB / 20)).astype(np.float32)
