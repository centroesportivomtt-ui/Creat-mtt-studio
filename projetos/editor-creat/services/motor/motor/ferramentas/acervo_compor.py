"""Compositor do acervo (onda 2, 15/12): trilhas feitas por código, com camadas, sem licença de terceiros.

Por quê: a biblioteca no ar tinha uma trilha só e ela tocava em 100% dos filmes (releitura de 15/12, item crítico 6). O dono
decidiu no mesmo dia: «preciso de um banco de dados maior pra tudo: músicas...». Metade do acervo sai daqui (grátis, nossa,
licença `propria`), a outra metade sai do Lyria 3 Pro pela fal (`acervo_fal.py`).

Como soa: síntese em numpy/scipy (sem amostras de ninguém). Bateria sintetizada (bumbo com queda de altura, caixa e palmas
de ruído filtrado, chimbal, surdo, tamborim, conga, taiko, 808), instrumentos por síntese aditiva e FM (piano com
inarmonicidade, piano elétrico FM, cordas e pads com serras desafinadas, marimba, steel pan, violão de nylon, metais,
assovio, sino), baixo (sub, 808 com queda, serra filtrada), efeitos de transição (subida de ruído, rufada, impacto,
prato ao contrário), reverb por convolução, sidechain do bumbo, vinil e fita para o lo-fi.

Forma de toda trilha (o que o resolvedor precisa para casar o auge do filme com a música): intro (energia 1-2), verso (3),
subida (rufada + ruído subindo + meio tempo de respiro), AUGE com impacto (5), respiro (2), segundo auge (4-5) e final com
batida e cauda. Assim a virada e as partes saem MEDIDAS pela análise (`biblioteca.ouvir`), não declaradas.

Uso (gera os brutos; a catalogação mede, normaliza e escreve o índice):
    python -m motor.ferramentas.acervo_compor --saida /tmp/claude-0/acervo/musica/bruto            # todas
    python -m motor.ferramentas.acervo_compor --saida ... --so pulso-neon,cafe-das-sete --dur 40   # algumas, curtas
"""
from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000
_SOS: dict = {}


# ================================================================ utilidades
def mtof(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _n(dur: float) -> int:
    return max(1, round(dur * SR))


def _t(n: int) -> np.ndarray:
    return np.arange(n, dtype=np.float64) / SR


def _filtro(tipo: str, fc, ordem: int = 2):
    k = (tipo, fc if np.isscalar(fc) else tuple(fc), ordem)
    if k not in _SOS:
        f = fc if np.isscalar(fc) else list(fc)
        if np.isscalar(f):
            f = min(float(f), SR / 2 * 0.95)
        else:
            f = [max(20.0, f[0]), min(f[1], SR / 2 * 0.95)]
        _SOS[k] = butter(ordem, f, btype=tipo, fs=SR, output="sos")
    return _SOS[k]


def lp(x, fc, ordem=2):
    return sosfilt(_filtro("lowpass", float(fc), ordem), x, axis=0)


def hp(x, fc, ordem=2):
    return sosfilt(_filtro("highpass", float(fc), ordem), x, axis=0)


def bp(x, f1, f2, ordem=2):
    return sosfilt(_filtro("bandpass", (float(f1), float(f2)), ordem), x, axis=0)


def adsr(dur: float, a=0.005, d=0.1, s=0.7, r=0.2) -> np.ndarray:
    """Envelope com portão `dur` e soltura exponencial `r` (a nota dura dur + r)."""
    n = _n(dur + r)
    t = _t(n)
    a = max(a, 1e-4)
    e = np.where(t < a, t / a, s + (1 - s) * np.exp(-(t - a) / max(d, 1e-4)))
    fim = float(np.interp(dur, t, e)) if dur < t[-1] else float(e[-1])
    rel = t >= dur
    e[rel] = fim * np.exp(-5.0 * (t[rel] - dur) / max(r, 1e-3))
    return e


def fase(freq, n: int) -> np.ndarray:
    """Fase acumulada (em ciclos) para frequência constante ou variável."""
    if np.isscalar(freq):
        return freq * _t(n)
    return np.cumsum(freq) / SR


def serra(freq, n: int, desl=0.0) -> np.ndarray:
    return 2.0 * ((fase(freq, n) + desl) % 1.0) - 1.0


def quadrada(freq, n: int, desl=0.0) -> np.ndarray:
    return np.where(((fase(freq, n) + desl) % 1.0) < 0.5, 1.0, -1.0)


def ruido(n: int, rng) -> np.ndarray:
    return rng.standard_normal(n)


# ================================================================ bateria
def bumbo(rng, f0=150.0, f1=46.0, dur=0.42, clique=0.35, queda=0.035) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    f = f1 + (f0 - f1) * np.exp(-t / queda)
    x = np.sin(2 * np.pi * fase(f, n)) * np.exp(-t / (dur * 0.38))
    c = hp(ruido(n, rng) * np.exp(-t / 0.0025), 1800) * clique
    return np.tanh(1.6 * (x + c)) * 0.85


def b808(freq: float, dur: float, rng=None) -> np.ndarray:
    n = _n(dur + 0.08)
    t = _t(n)
    f = freq * (1 + 1.2 * np.exp(-t / 0.025))
    env = np.exp(-t / max(0.25, dur * 0.7)) * np.clip((dur + 0.08 - t) / 0.08, 0, 1)
    x = np.sin(2 * np.pi * fase(f, n)) * env
    return np.tanh(2.2 * x) / np.tanh(2.2) * 0.9


def caixa(rng, tom=185.0, dur=0.25, brilho=7000.0) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    corpo = np.sin(2 * np.pi * tom * t) * np.exp(-t / 0.045) * 0.55
    esteira = lp(hp(ruido(n, rng), 900), brilho) * np.exp(-t / 0.11) * 0.7
    return np.tanh(1.3 * (corpo + esteira)) * 0.8


def palmas(rng, dur=0.3) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    env = np.zeros(n)
    for ti in (0.0, 0.011, 0.023, 0.036):
        env += np.where(t >= ti, np.exp(-(t - ti) / 0.007), 0.0)
    env += np.where(t >= 0.036, 0.6 * np.exp(-(t - 0.036) / 0.09), 0.0)
    return bp(ruido(n, rng), 850, 3800) * env * 0.9


def chimbal(rng, aberto=False) -> np.ndarray:
    dur = 0.32 if aberto else 0.07
    n = _n(dur)
    t = _t(n)
    metal = sum(quadrada(f, n) for f in (3150, 4245, 5370, 6620, 7930)) / 5
    x = hp(0.6 * ruido(n, rng) + 0.5 * metal, 7000) * np.exp(-t / (0.12 if aberto else 0.018))
    return x * 0.5


def chocalho(rng) -> np.ndarray:
    n = _n(0.12)
    t = _t(n)
    env = np.minimum(t / 0.012, 1.0) * np.exp(-t / 0.045)
    return bp(ruido(n, rng), 4500, 11000) * env * 0.45


def aro(rng) -> np.ndarray:
    n = _n(0.06)
    t = _t(n)
    return (np.sin(2 * np.pi * 1750 * t) * 0.6 + hp(ruido(n, rng), 3000) * 0.4) * np.exp(-t / 0.009)


def conga(rng, f=330.0, dur=0.3) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    ff = f * (1 + 0.35 * np.exp(-t / 0.008))
    return (np.sin(2 * np.pi * fase(ff, n)) * np.exp(-t / 0.16) + hp(ruido(n, rng), 2000) * np.exp(-t / 0.004) * 0.3) * 0.7


def surdo(rng, f=62.0, abafado=False) -> np.ndarray:
    dur = 0.25 if abafado else 0.7
    n = _n(dur)
    t = _t(n)
    ff = f * (1 + 0.5 * np.exp(-t / 0.02))
    x = np.sin(2 * np.pi * fase(ff, n)) * np.exp(-t / (0.06 if abafado else 0.32))
    return np.tanh(1.4 * (x + lp(ruido(n, rng), 300) * np.exp(-t / 0.01) * 0.3)) * 0.9


def tamborim(rng) -> np.ndarray:
    n = _n(0.09)
    t = _t(n)
    return (np.sin(2 * np.pi * 1150 * t) * 0.5 + hp(ruido(n, rng), 2500) * 0.6) * np.exp(-t / 0.022) * 0.6


def taiko(rng, f=58.0) -> np.ndarray:
    n = _n(1.4)
    t = _t(n)
    ff = f * (1 + 0.6 * np.exp(-t / 0.03))
    x = np.sin(2 * np.pi * fase(ff, n)) * np.exp(-t / 0.45) + lp(ruido(n, rng), 500) * np.exp(-t / 0.08) * 0.5
    return np.tanh(1.8 * x) * 0.95


def sineta(rng) -> np.ndarray:                       # cowbell 808
    n = _n(0.3)
    t = _t(n)
    x = bp(quadrada(540, n) + quadrada(800, n), 500, 2500) * np.exp(-t / 0.08)
    return x * 0.35


def prato(rng, dur=2.2) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    metal = sum(quadrada(f, n) for f in (3300, 4700, 5900, 7400, 9100, 10800)) / 6
    return hp(0.7 * ruido(n, rng) + 0.4 * metal, 4500) * np.exp(-t / (dur * 0.35)) * 0.4


# ================================================================ instrumentos
def piano(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    r = 0.25
    n = _n(dur + r + 0.3)
    t = _t(n)
    x = np.zeros(n)
    bmod = 0.00035
    for k in range(1, 11):
        fk = k * f * np.sqrt(1 + bmod * k * k)
        if fk > SR / 2.2:
            break
        tau = 2.8 / (1 + 0.45 * k) * (220.0 / f) ** 0.25
        x += np.sin(2 * np.pi * fk * t + k) * np.exp(-t / tau) * (vel ** (0.5 + 0.15 * k)) / k ** 1.2
    gate = np.where(t < dur, 1.0, np.exp(-(t - dur) / 0.08))
    ataque = np.minimum(t / 0.002, 1.0)
    return x * gate * ataque * 0.35


def epiano(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    n = _n(dur + 0.5)
    t = _t(n)
    indice = (1.8 * vel) * np.exp(-t / 0.35) + 0.25
    x = np.sin(2 * np.pi * f * t + indice * np.sin(2 * np.pi * f * t))
    x += 0.15 * np.sin(2 * np.pi * 14 * f * t) * np.exp(-t / 0.03)                 # brilho do diapasão
    env = np.exp(-t / 2.2) * np.where(t < dur, 1.0, np.exp(-(t - dur) / 0.12)) * np.minimum(t / 0.003, 1)
    trem = 1 + 0.12 * np.sin(2 * np.pi * 4.8 * t)
    return x * env * trem * 0.3 * vel


def pad(f: float, dur: float, brilho=2200.0, a=0.6, r=1.2) -> np.ndarray:
    n = _n(dur + r)
    e = adsr(dur, a=a, d=0.5, s=0.85, r=r)[:n]
    L = sum(serra(f * 2 ** (c / 1200), n, desl=i * 0.13) for i, c in enumerate((-9, -3, 4))) / 3
    R = sum(serra(f * 2 ** (c / 1200), n, desl=i * 0.29) for i, c in enumerate((-5, 2, 8))) / 3
    sub = np.sin(2 * np.pi * f * _t(n)) * 0.4
    L, R = lp(L + sub, brilho), lp(R + sub, brilho)
    return np.stack([L * e, R * e], 1) * 0.22


def cordas(f: float, dur: float, brilho=2600.0, a=0.35) -> np.ndarray:
    r = 0.6
    n = _n(dur + r)
    t = _t(n)
    vib = 1 + 0.0028 * np.sin(2 * np.pi * 5.3 * t + 1.0) * np.minimum(t / 0.6, 1)
    e = adsr(dur, a=a, d=0.4, s=0.9, r=r)[:n]
    L = sum(serra(f * vib * 2 ** (c / 1200), n, desl=0.21 * i) for i, c in enumerate((-6, 5)))
    R = sum(serra(f * vib * 2 ** (c / 1200), n, desl=0.37 * i) for i, c in enumerate((-4, 7)))
    L, R = lp(hp(L, 180), brilho, 2), lp(hp(R, 180), brilho, 2)
    return np.stack([L * e, R * e], 1) * 0.16


def pluck(f: float, dur: float, vel=0.8, rng=None, brilho=1.0) -> np.ndarray:
    n = _n(min(dur, 1.2) + 0.4)
    t = _t(n)
    x = np.zeros(n)
    for k in range(1, 13):
        fk = k * f
        if fk > SR / 2.2:
            break
        x += np.sin(2 * np.pi * fk * t) * np.exp(-t * (3.0 + 2.2 * k / brilho)) / k
    return x * np.minimum(t / 0.0015, 1) * vel * 0.45


def marimba(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    n = _n(0.9)
    t = _t(n)
    x = (np.sin(2 * np.pi * f * t) * np.exp(-t / 0.42) + 0.35 * np.sin(2 * np.pi * 3.93 * f * t) * np.exp(-t / 0.09)
         + 0.12 * np.sin(2 * np.pi * 9.2 * f * t) * np.exp(-t / 0.025))
    return x * np.minimum(t / 0.001, 1) * vel * 0.55


def steelpan(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    n = _n(1.3)
    t = _t(n)
    x = (np.sin(2 * np.pi * f * t) * np.exp(-t / 0.9) + 0.5 * np.sin(2 * np.pi * 2.005 * f * t) * np.exp(-t / 0.55)
         + 0.28 * np.sin(2 * np.pi * 3.01 * f * t) * np.exp(-t / 0.35) + 0.1 * np.sin(2 * np.pi * 4.2 * f * t) * np.exp(-t / 0.15))
    return x * np.minimum(t / 0.004, 1) * vel * 0.4


def nylon(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    n = _n(min(dur, 1.6) + 0.3)
    t = _t(n)
    x = np.zeros(n)
    p = 0.17                                            # ponto onde a corda é tocada
    for k in range(1, 15):
        fk = k * f * (1 + 0.0002 * k * k)
        if fk > SR / 2.2:
            break
        x += abs(np.sin(np.pi * k * p)) / k ** 1.1 * np.sin(2 * np.pi * fk * t) * np.exp(-t * (1.6 + 0.9 * k))
    gate = np.where(t < dur, 1.0, np.exp(-(t - dur) / 0.06))
    return x * gate * np.minimum(t / 0.002, 1) * vel * 0.5


def metais(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    r = 0.15
    n = _n(dur + r)
    t = _t(n)
    e = adsr(dur, a=0.04, d=0.15, s=0.8, r=r)[:n]
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t) * np.clip((t - 0.25) / 0.3, 0, 1)
    ph = fase(f * vib, n)
    x = np.zeros(n)
    for k in range(1, 15):
        if k * f > SR / 2.2:
            break
        x += np.sin(2 * np.pi * k * ph) * (e ** (1 + 0.28 * k)) / k
    return x * vel * 0.32


def assovio(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    r = 0.12
    n = _n(dur + r)
    t = _t(n)
    e = adsr(dur, a=0.03, d=0.1, s=0.85, r=r)[:n]
    vib = 1 + 0.006 * np.sin(2 * np.pi * 5.8 * t) * np.clip((t - 0.15) / 0.2, 0, 1)
    x = np.sin(2 * np.pi * fase(f * vib, n))
    sopro = bp(ruido(n, rng or np.random.default_rng(0)), f * 0.9, f * 1.2) * 0.08
    return (x + sopro) * e * vel * 0.3


def sino(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    n = _n(2.0)
    t = _t(n)
    ind = 3.0 * np.exp(-t / 0.5)
    x = np.sin(2 * np.pi * f * t + ind * np.sin(2 * np.pi * 3.5 * f * t)) * np.exp(-t / 0.9)
    return x * np.minimum(t / 0.002, 1) * vel * 0.22


def lead_serra(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    r = 0.12
    n = _n(dur + r)
    e = adsr(dur, a=0.008, d=0.2, s=0.7, r=r)[:n]
    x = (serra(f * 2 ** (-6 / 1200), n) + serra(f * 2 ** (6 / 1200), n, 0.3) + 0.5 * quadrada(f / 2, n)) / 2.5
    return lp(x, 3800) * e * vel * 0.3


def orgao(f: float, dur: float, vel=0.8, rng=None) -> np.ndarray:
    r = 0.05
    n = _n(dur + r)
    t = _t(n)
    e = adsr(dur, a=0.01, d=0.05, s=1.0, r=r)[:n]
    x = sum(a * np.sin(2 * np.pi * k * f * t) for k, a in ((1, 1.0), (2, 0.6), (3, 0.4), (4, 0.25), (6, 0.15)))
    return x * e * (1 + 0.1 * np.sin(2 * np.pi * 6.5 * t)) * vel * 0.15


INSTR = {"piano": piano, "epiano": epiano, "pluck": pluck, "marimba": marimba, "steelpan": steelpan, "nylon": nylon,
         "metais": metais, "assovio": assovio, "sino": sino, "lead": lead_serra, "orgao": orgao}


# ---------------------------------------------------------------- baixos
def sub(f: float, dur: float) -> np.ndarray:
    n = _n(dur + 0.06)
    e = adsr(dur, a=0.006, d=0.1, s=0.9, r=0.06)[:n]
    t = _t(n)
    return np.tanh(1.5 * (np.sin(2 * np.pi * f * t) + 0.15 * np.sin(4 * np.pi * f * t))) * e * 0.6


def baixo_serra(f: float, dur: float, brilho=700.0) -> np.ndarray:
    n = _n(dur + 0.06)
    e = adsr(dur, a=0.004, d=0.15, s=0.75, r=0.06)[:n]
    x = lp(serra(f, n) * 0.6 + np.sin(2 * np.pi * f * _t(n)) * 0.7, brilho, 2)
    return np.tanh(1.3 * x) * e * 0.55


def baixo_pluck(f: float, dur: float) -> np.ndarray:
    n = _n(min(dur, 0.9) + 0.1)
    t = _t(n)
    x = sum(np.sin(2 * np.pi * k * f * t) * np.exp(-t * (2.5 + 3 * k)) / k for k in range(1, 7))
    return x * np.minimum(t / 0.002, 1) * 0.6


# ================================================================ efeitos de transição
def subida(rng, dur: float) -> np.ndarray:
    n = _n(dur)
    t = _t(n)
    cresc = (t / dur) ** 2.2
    x = np.zeros(n)
    pedacos = 24
    tam = n // pedacos + 1
    ru = ruido(n, rng)
    for i in range(pedacos):                           # filtro que abre aos poucos (passa-alta sobe de 300 Hz a 6 kHz)
        a, b = i * tam, min(n, (i + 1) * tam)
        fc = 300 * (20 ** (i / (pedacos - 1)))
        x[a:b] = hp(ru[a:b], fc)
    tom = np.sin(2 * np.pi * fase(220 * 2 ** (2.5 * t / dur), n)) * 0.15
    return (x * 0.35 + tom) * cresc


def rufada(rng, dur: float, bpm: float) -> list[tuple[float, float]]:
    """Batidas da rufada: (tempo, velocidade), de colcheia a fusa, crescendo."""
    batida = 60.0 / bpm
    out, t = [], 0.0
    while t < dur - 1e-6:
        frac = t / dur
        passo = batida / (2 if frac < 0.5 else 4 if frac < 0.8 else 8)
        out.append((t, 0.35 + 0.65 * frac))
        t += passo
    return out


def impacto(rng) -> np.ndarray:
    n = _n(2.6)
    t = _t(n)
    boom = np.sin(2 * np.pi * fase(38 * (1 + 1.5 * np.exp(-t / 0.05)), n)) * np.exp(-t / 0.7)
    estouro = hp(ruido(n, rng), 2500) * np.exp(-t / 0.5) * 0.35
    return np.tanh(1.5 * boom + estouro) * 0.9


def prato_reverso(rng, dur: float) -> np.ndarray:
    return prato(rng, dur)[::-1] * 0.8


def vinil(rng, n: int) -> np.ndarray:
    chiado = lp(hp(ruido(n, rng), 900), 5000) * 0.006
    estalos = np.zeros(n)
    k = rng.integers(0, n, size=int(n / SR * 9))
    estalos[k] = rng.uniform(-0.25, 0.25, size=len(k))
    return chiado + lp(estalos, 6000)


# ================================================================ mesa de som
class Mesa:
    def __init__(self, dur: float):
        self.n = _n(dur + 5.0)
        self.bus: dict[str, np.ndarray] = {}
        self.bumbos: list[float] = []

    def por(self, bus: str, x: np.ndarray, t: float, ganho=1.0, pan=0.0):
        b = self.bus.setdefault(bus, np.zeros((self.n, 2)))
        i = round(t * SR)
        if i >= self.n or i < 0:
            return
        if x.ndim == 1:
            ang = (pan + 1) * np.pi / 4
            x = np.stack([x * np.cos(ang), x * np.sin(ang)], 1) * np.sqrt(2)
        seg = x[: self.n - i]
        b[i:i + len(seg)] += seg * ganho


def reverb(x: np.ndarray, rt60=1.8, pre=0.018, brilho=6000.0, semente=7) -> np.ndarray:
    rng = np.random.default_rng(semente)
    n = _n(rt60 * 1.2)
    t = _t(n)
    env = np.exp(-6.9 * t / rt60)
    ir = np.stack([lp(rng.standard_normal(n), brilho) * env, lp(rng.standard_normal(n), brilho) * env], 1)
    ir[: _n(pre)] = 0
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    return np.stack([fftconvolve(x[:, c], ir[:, c])[: len(x)] for c in range(2)], 1)


def eco(x: np.ndarray, atraso: float, volta=0.35, vezes=4) -> np.ndarray:
    y = x.copy()
    d = _n(atraso)
    for k in range(1, vezes + 1):
        if d * k >= len(x):
            break
        s = x[: len(x) - d * k] * (volta ** k)
        if k % 2:                                        # pingue-pongue
            s = s[:, ::-1]
        y[d * k:] += s
    return y


def sidechain(n: int, tempos: list[float], prof=0.55, rec=0.16) -> np.ndarray:
    g = np.ones(n)
    for tk in tempos:
        i = int(tk * SR)
        m = min(n - i, _n(rec * 4))
        if m <= 0:
            continue
        tt = _t(m)
        g[i:i + m] = np.minimum(g[i:i + m], 1 - prof * np.exp(-tt / rec))
    return g


def fita(x: np.ndarray, prof_ms=1.6, hz=0.45) -> np.ndarray:
    """Oscilação de fita (lo-fi): lê o áudio com um atraso que ondula devagar."""
    n = len(x)
    t = _t(n)
    d = (prof_ms / 1000) * (1 + np.sin(2 * np.pi * hz * t) + 0.3 * np.sin(2 * np.pi * 2.1 * hz * t)) * SR
    idx = np.clip(np.arange(n) - d, 0, n - 1)
    return np.stack([np.interp(idx, np.arange(n), x[:, c]) for c in range(2)], 1)


# ================================================================ harmonia
ESCALAS = {"maior": [0, 2, 4, 5, 7, 9, 11], "menor": [0, 2, 3, 5, 7, 8, 10], "dorico": [0, 2, 3, 5, 7, 9, 10],
           "mixo": [0, 2, 4, 5, 7, 9, 10]}


def grau(escala: list[int], tonica: int, g: int) -> int:
    o, k = divmod(g, 7)
    return tonica + 12 * o + escala[k]


def acorde(escala, tonica, g, notas=3, oitava=0) -> list[int]:
    return [grau(escala, tonica, g + 2 * i) + 12 * oitava for i in range(notas)]


# ================================================================ estilos
@dataclass
class Estilo:
    id: str
    titulo: str
    clima: str
    bpm: float
    tonica: int                       # midi da tônica na oitava do acorde (ex.: 57 = lá3)
    modo: str
    progressao: list[int]
    bateria: str
    baixo: str
    harm: tuple[str, str]             # (instrumento, ritmo)
    lead: str | None
    energia_alvo: int
    descricao: str
    instrumentos: list[str]
    notas_acorde: int = 3
    swing: float = 0.0
    extras: tuple[str, ...] = ()
    sidechain: float = 0.0
    sala: float = 1.6                 # rt60 do reverb
    forma: list | None = None
    lead_ritmo: str = "pop"
    cordas_no_auge: bool = False


ESTILOS: list[Estilo] = [
    Estilo("pulso-neon", "Pulso Neon", "energetico", 126, 57, "menor", [0, 5, 2, 6], "house", "house_off", ("pad", "longo"), "lead", 5,
           "house eletrônico de pista, bumbo reto, baixo no contratempo, serra brilhante no auge",
           ["bumbo reto", "palmas", "chimbal aberto", "baixo serra", "pad de serras", "lead serra", "subida de ruído"], sidechain=0.6),
    Estilo("arrancada", "Arrancada", "energetico", 138, 52, "menor", [0, 3, 5, 4], "pop_forte", "oitavas", ("pluck", "arpejo"), "lead", 5,
           "eletrônico rápido para esporte e academia, baixo em oitavas, arpejo nervoso",
           ["bumbo", "caixa", "chimbal 16", "baixo serra em oitavas", "arpejo pluck", "lead serra"], sidechain=0.45),
    Estilo("carta-aberta", "Carta Aberta", "emocional", 74, 60, "maior", [3, 4, 0, 5], "cinema_leve", "longo", ("piano", "arpejo_lento"), "piano", 2,
           "piano íntimo que cresce para cordas e tambor grave; para depoimento e homenagem",
           ["piano", "cordas", "tambor grave", "sino"], cordas_no_auge=True, sala=2.6, lead_ritmo="lento"),
    Estilo("amanhecer", "Amanhecer", "emocional", 88, 62, "maior", [0, 4, 5, 3], "pop_leve", "pluck", ("nylon", "arpejo"), "sino", 3,
           "violão dedilhado e cordas que abrem, esperança e começo de dia",
           ["violão de nylon", "cordas", "sino", "caixa leve", "baixo dedilhado"], cordas_no_auge=True, sala=2.2, lead_ritmo="lento"),
    Estilo("ponto-de-virada", "Ponto de Virada", "corporativo", 112, 60, "maior", [0, 5, 3, 4], "corp", "pop8", ("piano", "batido"), "pluck", 3,
           "corporativo otimista: piano em colcheias, palmas, pluck e um auge que sobe sem gritar",
           ["piano", "palmas", "chimbal", "pluck", "baixo", "pad"], sidechain=0.25),
    Estilo("plano-limpo", "Plano Limpo", "corporativo", 100, 64, "maior", [5, 3, 0, 4], "minimal", "sub_8", ("marimba", "arpejo"), "sino", 3,
           "tecnologia limpa e minimalista: marimba em arpejo, sub grave, aro e sino",
           ["marimba", "sub", "aro", "sino", "pad"], sidechain=0.2, notas_acorde=4),
    Estilo("carrinho-cheio", "Carrinho Cheio", "varejo", 120, 62, "maior", [0, 4, 5, 3], "pop", "pop8", ("pluck", "skank"), "assovio", 4,
           "pop alegre de supermercado: palmas, assovio, pluck saltitante, sineta",
           ["palmas", "assovio", "pluck", "sineta", "baixo", "chocalho"], extras=("sineta",)),
    Estilo("oferta-relampago", "Oferta Relâmpago", "varejo", 132, 65, "maior", [0, 3, 4, 4], "pop_forte", "oitavas", ("metais", "stab"), "lead", 5,
           "varejo de oferta, rápido e chamativo: metais em golpes, baixo em oitavas, impacto em cada virada",
           ["metais", "lead serra", "bumbo", "palmas", "baixo em oitavas", "impacto"], sidechain=0.35),
    Estilo("horizonte", "Horizonte", "cinematografico", 92, 50, "menor", [0, 5, 2, 6], "cinema", "longo", ("cordas", "ostinato"), "metais", 4,
           "épico de trailer: ostinato de cordas, taikos, metais e prato reverso antes do auge",
           ["cordas em ostinato", "taiko", "metais", "pad", "impacto", "prato reverso"], sala=2.8, cordas_no_auge=True, lead_ritmo="lento"),
    Estilo("revelacao", "Revelação", "cinematografico", 104, 50, "menor", [0, 0, 5, 4], "tensao", "pulso", ("pad", "longo"), "sino", 4,
           "tensão que revela: pulso grave em semicolcheias, tique-taque, impacto e abertura",
           ["pulso grave", "tique-taque", "pad escuro", "sino", "impacto", "taiko"], sala=2.4, lead_ritmo="lento"),
    Estilo("cafe-das-sete", "Café das Sete", "lofi", 82, 62, "maior", [1, 4, 0, 5], "lofi", "walk", ("epiano", "jazz"), "epiano", 2,
           "lo-fi de bastidor: piano elétrico com sétimas, bateria balançada, vinil e fita",
           ["piano elétrico", "bateria lo-fi", "baixo", "vinil", "fita"], notas_acorde=4, swing=0.58, extras=("vinil", "fita"), sala=1.2,
           lead_ritmo="lento"),
    Estilo("tarde-mansa", "Tarde Mansa", "lofi", 76, 57, "dorico", [0, 3, 0, 4], "lofi", "walk", ("piano", "jazz"), "nylon", 2,
           "lo-fi jazzístico e calmo: piano abafado, violão, chocalho e vinil",
           ["piano", "violão de nylon", "chocalho", "vinil", "baixo"], notas_acorde=4, swing=0.6, extras=("vinil", "fita"), sala=1.4,
           lead_ritmo="lento"),
    Estilo("quebrada-fina", "Quebrada Fina", "urbano", 140, 53, "menor", [0, 5, 3, 4], "trap", "808", ("pad", "longo"), "sino", 4,
           "trap urbano: 808 com queda, chimbal em rolagem, sino escuro e atitude",
           ["808", "chimbal em rolagem", "palmas", "sino", "pad escuro"], notas_acorde=3),
    Estilo("boom-bap-centro", "Boom Bap Centro", "urbano", 92, 55, "dorico", [0, 0, 3, 4], "boombap", "boombap", ("epiano", "stab"), "orgao", 3,
           "boom bap de rua: bumbo e caixa secos, baixo cheio, órgão e piano elétrico em golpes",
           ["bumbo", "caixa seca", "baixo", "órgão", "piano elétrico"], swing=0.56, extras=("vinil",), sala=1.0),
    Estilo("mare-alta", "Maré Alta", "tropical", 112, 62, "maior", [0, 4, 5, 3], "tropical", "tresillo", ("steelpan", "arpejo"), "marimba", 4,
           "tropical house de verão: steel pan, marimba, chocalho e bumbo suave",
           ["steel pan", "marimba", "chocalho", "palmas", "baixo pluck", "pad"], sidechain=0.4),
    Estilo("batucada-digital", "Batucada Digital", "tropical", 130, 57, "menor", [0, 5, 3, 4], "funk", "funk", ("metais", "stab"), "assovio", 5,
           "batida de baile brasileira: tamborzão, conga, surdo, metais e apito",
           ["tamborzão", "conga", "surdo", "metais", "assovio", "808"], extras=("apito",)),
    Estilo("bossa-clara", "Bossa Clara", "tropical", 118, 60, "maior", [1, 4, 0, 0], "bossa", "bossa", ("nylon", "bossa"), "assovio", 3,
           "bossa nova leve: violão batido de bossa, aro em clave, chocalho e assovio",
           ["violão de nylon", "aro", "chocalho", "baixo", "assovio"], notas_acorde=4, sala=1.4),
    Estilo("samba-de-vitrine", "Samba de Vitrine", "tropical", 100, 64, "maior", [0, 5, 1, 4], "samba", "samba", ("nylon", "bossa"), "metais", 4,
           "samba de vitrine: surdo, tamborim, pandeiro, violão e metais",
           ["surdo", "tamborim", "chocalho", "violão", "metais", "baixo"], notas_acorde=4),
    # 15/12 (segunda leva): a fal recusou por saldo esgotado; o acervo chega a 30+ por código e a metade IA entra na recarga
    Estilo("salto-alto", "Salto Alto", "energetico", 124, 61, "maior", [0, 4, 5, 3], "house", "house_off", ("pluck", "skank"), "lead", 5,
           "electro-pop brilhante e otimista, bumbo reto, pluck no contratempo, lead serra no auge",
           ["bumbo reto", "pluck", "lead serra", "palmas", "baixo serra"], sidechain=0.5),
    Estilo("folego", "Fôlego", "energetico", 134, 55, "menor", [0, 6, 5, 4], "pop_forte", "oitavas", ("pluck", "arpejo"), "metais", 5,
           "eletrônico de superação: arpejo rápido, baixo em oitavas, metais no auge",
           ["arpejo pluck", "baixo em oitavas", "metais", "bateria cheia"], sidechain=0.4),
    Estilo("primeira-vez", "Primeira Vez", "emocional", 68, 64, "maior", [0, 5, 3, 4], "cinema_leve", "longo", ("piano", "arpejo_lento"), "sino", 2,
           "piano delicado e cordas que abrem devagar, para conquista e primeira vez",
           ["piano", "cordas", "sino", "tambor grave"], cordas_no_auge=True, sala=2.8, lead_ritmo="lento"),
    Estilo("saudade-boa", "Saudade Boa", "emocional", 80, 57, "menor", [0, 3, 6, 2], "pop_leve", "pluck", ("nylon", "arpejo"), "piano", 3,
           "violão dedilhado em menor com cordas, saudade que termina em esperança",
           ["violão de nylon", "cordas", "piano", "caixa leve"], cordas_no_auge=True, sala=2.2, lead_ritmo="lento"),
    Estilo("linha-de-chegada", "Linha de Chegada", "corporativo", 120, 62, "maior", [0, 4, 5, 3], "corp", "pop8", ("pluck", "arpejo"), "piano", 4,
           "corporativo de resultado: pluck em arpejo, palmas, piano no auge e baixo firme",
           ["pluck", "palmas", "piano", "baixo", "chimbal"], sidechain=0.3),
    Estilo("painel-azul", "Painel Azul", "corporativo", 96, 57, "dorico", [0, 3, 0, 4], "minimal", "sub_8", ("marimba", "arpejo"), "epiano", 3,
           "tecnologia sóbria: marimba em dórico, sub grave, aro e piano elétrico",
           ["marimba", "sub", "aro", "piano elétrico"], notas_acorde=4, sidechain=0.2),
    Estilo("sacola-feliz", "Sacola Feliz", "varejo", 124, 60, "maior", [0, 3, 4, 3], "pop", "pop8", ("steelpan", "skank"), "assovio", 4,
           "varejo ensolarado: steel pan no contratempo, assovio, palmas e sineta",
           ["steel pan", "assovio", "palmas", "sineta", "baixo"], extras=("sineta",)),
    Estilo("leva-dois", "Leva Dois", "varejo", 128, 65, "mixo", [0, 6, 3, 0], "pop_forte", "oitavas", ("orgao", "stab"), "metais", 5,
           "oferta com suingue: órgão em golpes, metais, baixo em oitavas, bateria cheia",
           ["órgão", "metais", "baixo em oitavas", "bateria cheia"], sidechain=0.3),
    Estilo("ultima-volta", "Última Volta", "cinematografico", 84, 52, "menor", [0, 5, 3, 4], "cinema", "longo", ("cordas", "ostinato"), "metais", 4,
           "drama de corrida contra o tempo: ostinato de cordas, taikos e metais heróicos",
           ["cordas em ostinato", "taiko", "metais", "impacto"], sala=2.6, cordas_no_auge=True, lead_ritmo="lento"),
    Estilo("neblina", "Neblina", "cinematografico", 96, 53, "menor", [0, 1, 0, 6], "tensao", "pulso", ("pad", "longo"), "piano", 3,
           "mistério: pulso grave, tique-taque, pad escuro e piano esparso",
           ["pulso grave", "tique-taque", "pad escuro", "piano"], sala=2.8, lead_ritmo="lento"),
    Estilo("fim-de-expediente", "Fim de Expediente", "lofi", 86, 65, "maior", [1, 4, 0, 3], "lofi", "walk", ("epiano", "jazz"), "nylon", 2,
           "lo-fi de fim de tarde: piano elétrico com nona, violão, bateria balançada e vinil",
           ["piano elétrico", "violão de nylon", "bateria lo-fi", "vinil"], notas_acorde=4, swing=0.57, extras=("vinil", "fita"),
           sala=1.3, lead_ritmo="lento"),
    Estilo("madrugada-criativa", "Madrugada Criativa", "lofi", 70, 55, "dorico", [0, 4, 3, 0], "lofi", "walk", ("piano", "arpejo_lento"), "epiano", 2,
           "lo-fi noturno e concentrado: piano em arpejo lento, baixo andante, vinil e fita",
           ["piano", "piano elétrico", "baixo", "vinil", "fita"], notas_acorde=4, swing=0.6, extras=("vinil", "fita"), sala=1.6,
           lead_ritmo="lento"),
    Estilo("asfalto-quente", "Asfalto Quente", "urbano", 145, 50, "menor", [0, 0, 5, 6], "trap", "808", ("pad", "longo"), "metais", 5,
           "trap de atitude com metais: 808 pesado, chimbal em rolagem e frase de metais",
           ["808", "chimbal em rolagem", "metais", "palmas", "pad"]),
    Estilo("rima-solta", "Rima Solta", "urbano", 88, 58, "menor", [0, 5, 3, 4], "boombap", "boombap", ("piano", "stab"), "sino", 3,
           "boom bap com piano em golpes, baixo cheio, sino e vinil",
           ["piano", "bumbo", "caixa seca", "baixo", "sino", "vinil"], swing=0.55, extras=("vinil",), sala=1.1),
    Estilo("sol-de-domingo", "Sol de Domingo", "tropical", 116, 64, "maior", [0, 5, 3, 4], "tropical", "tresillo", ("marimba", "arpejo"), "steelpan", 4,
           "tropical de domingo: marimba, steel pan, conga e chocalho",
           ["marimba", "steel pan", "conga", "chocalho", "baixo pluck"], sidechain=0.35),
    Estilo("ciranda-nova", "Ciranda Nova", "tropical", 104, 62, "maior", [0, 3, 4, 0], "samba", "samba", ("nylon", "bossa"), "assovio", 4,
           "roda brasileira: violão, surdo, tamborim, chocalho e assovio",
           ["violão", "surdo", "tamborim", "chocalho", "assovio"], notas_acorde=3),
]


def forma_para(bpm: float) -> list[tuple[str, int, int]]:
    """Partes (nome, compassos, energia) com ~60 a 85 s."""
    if bpm >= 105:
        return [("intro", 4, 2), ("verso", 8, 3), ("sobe", 4, 3), ("auge", 8, 5), ("respiro", 4, 2), ("auge2", 8, 4), ("final", 2, 2)]
    if bpm >= 85:
        return [("intro", 2, 2), ("verso", 6, 3), ("sobe", 2, 3), ("auge", 8, 5), ("respiro", 2, 2), ("auge2", 6, 4), ("final", 2, 2)]
    return [("intro", 2, 2), ("verso", 4, 3), ("sobe", 2, 3), ("auge", 6, 5), ("respiro", 2, 2), ("auge2", 6, 4), ("final", 2, 2)]


# ---------------------------------------------------------------- padrões de bateria (16 passos por compasso)
BATERIA = {
    "house": {"bumbo": [0, 4, 8, 12], "palmas": [4, 12], "aberto": [2, 6, 10, 14], "fechado": list(range(16))},
    "pop": {"bumbo": [0, 6, 8], "palmas": [4, 12], "fechado": list(range(0, 16, 2)), "chocalho": list(range(16))},
    "pop_forte": {"bumbo": [0, 4, 8, 12], "caixa": [4, 12], "fechado": list(range(16)), "aberto": [14]},
    "pop_leve": {"bumbo": [0, 8, 10], "caixa": [4, 12], "fechado": list(range(0, 16, 2))},
    "corp": {"bumbo": [0, 8, 10], "palmas": [4, 12], "fechado": list(range(0, 16, 2)), "aberto": [6, 14]},
    "minimal": {"bumbo": [0, 7, 10], "aro": [4, 12, 15], "fechado": list(range(0, 16, 2))},
    "trap": {"bumbo": [0, 7, 10], "palmas": [8], "fechado": list(range(0, 16, 2)), "rolagem": True},
    "boombap": {"bumbo": [0, 7, 10], "caixa": [4, 12], "fechado": list(range(0, 16, 2))},
    "lofi": {"bumbo": [0, 7, 10], "caixa": [4, 12], "fechado": list(range(0, 16, 2)), "chocalho": [3, 11]},
    "tropical": {"bumbo": [0, 4, 8, 12], "palmas": [4, 12], "chocalho": list(range(16)), "conga": [3, 7, 11, 14]},
    "funk": {"bumbo": [0, 3, 6, 10], "palmas": [4, 12], "conga": [2, 7, 9, 14, 15], "surdo": [0, 8], "fechado": list(range(0, 16, 2))},
    "bossa": {"bumbo": [0, 6, 8, 14], "aro": [0, 3, 6, 10, 13], "chocalho": list(range(16))},
    "samba": {"surdo_leve": [0, 8], "surdo": [4, 12], "tamborim": [0, 2, 3, 5, 6, 8, 10, 11, 13, 14], "chocalho": list(range(16)),
              "aro": [3, 10]},
    "cinema": {"taiko": [0, 6, 8, 11], "caixa": [12], "aro": []},
    "cinema_leve": {"taiko": [0, 8], "aro": []},
    "tensao": {"taiko": [0, 10], "aro": list(range(16)), "bumbo": [0, 8]},
}


@dataclass
class Trilha:
    estilo: Estilo
    semente: int
    dur_alvo: float | None = None
    secoes: list = field(default_factory=list)


def compor(e: Estilo, *, semente: int = 1, dur_max: float | None = None) -> tuple[np.ndarray, dict]:
    """Compõe a trilha inteira. Devolve (áudio estéreo float32 48 kHz, ficha declarada: forma, energia alvo, instrumentos)."""
    rng = np.random.default_rng(semente)
    esc = ESCALAS[e.modo]
    batida = 60.0 / e.bpm
    compasso = 4 * batida
    passo = batida / 4
    forma = e.forma or forma_para(e.bpm)
    if dur_max:                                        # versão curta (testes e prévias): corta compassos de verso e auge2
        while sum(c for _, c, _ in forma) * compasso > dur_max and any(c > 2 for _, c, _ in forma):
            forma = [(nm, max(2, c - 2) if nm in ("verso", "auge2", "auge") and c > 2 else c, en) for nm, c, en in forma]
            if sum(c for _, c, _ in forma) * compasso > dur_max and all(c <= 2 for nm, c, _ in forma if nm in ("verso", "auge2", "auge")):
                break
    dur = sum(c for _, c, _ in forma) * compasso
    mesa = Mesa(dur)
    pat = BATERIA[e.bateria]

    def t_passo(bar_t: float, k: int) -> float:
        base = bar_t + k * passo
        if e.swing and k % 2 == 1:
            base += (e.swing - 0.5) * 2 * passo
        return base

    # motivo da melodia (2 compassos): ritmo em semicolcheias e contorno em graus
    ritmos = {"pop": [0, 3, 6, 8, 10, 14, 16, 19, 22, 24, 28], "lento": [0, 6, 8, 16, 22, 24], "denso": list(range(0, 32, 2))}
    ritmo = ritmos.get(e.lead_ritmo, ritmos["pop"])
    contorno = np.cumsum(rng.choice([-2, -1, -1, 0, 1, 1, 2, 3], size=len(ritmo)))
    contorno = np.clip(contorno - contorno.min() + rng.integers(0, 3), 0, 9)
    arp_ordem = rng.permutation([0, 1, 2, 1, 2, 0, 2, 1])

    secoes_decl, t_bar, idx_bar = [], 0.0, 0
    som = {"bumbo": [bumbo(rng) for _ in range(3)], "caixa": [caixa(rng) for _ in range(3)], "palmas": [palmas(rng) for _ in range(3)],
           "fechado": [chimbal(rng) for _ in range(4)], "aberto": [chimbal(rng, True) for _ in range(2)],
           "chocalho": [chocalho(rng) for _ in range(4)], "aro": [aro(rng) for _ in range(2)], "conga": [conga(rng, f) for f in (330, 250, 410)],
           "surdo": [surdo(rng)], "surdo_leve": [surdo(rng, 75, abafado=True)], "tamborim": [tamborim(rng) for _ in range(3)],
           "taiko": [taiko(rng, f) for f in (58, 72, 49)], "sineta": [sineta(rng)]}
    if e.bateria in ("lofi", "boombap"):
        som["caixa"] = [lp(caixa(rng, 200, 0.2, 4500), 4500) for _ in range(3)]
        som["bumbo"] = [lp(bumbo(rng, 120, 50, 0.35, 0.15), 3000) for _ in range(2)]
    if e.bateria == "trap":
        som["bumbo"] = [bumbo(rng, 170, 50, 0.3, 0.5)]
    n_prog = len(e.progressao)
    instr_h, ritmo_h = e.harm
    fn_h = INSTR.get(instr_h)

    for nome, compassos, energia in forma:
        t0_sec = t_bar
        for cb in range(compassos):
            bar_t = t_bar
            g = e.progressao[idx_bar % n_prog]
            notas = acorde(esc, e.tonica, g, e.notas_acorde)
            raiz = grau(esc, e.tonica, g) - 24
            ult_da_secao = cb == compassos - 1
            frac = cb / max(1, compassos - 1)
            en = energia
            if nome == "sobe":
                en = 3 + (1 if frac > 0.5 else 0)
            vol = {1: 0.55, 2: 0.7, 3: 0.82, 4: 0.93, 5: 1.0}[en]
            corte_fim = nome == "sobe" and ult_da_secao   # último compasso da subida: meio tempo de respiro antes do auge

            # ---------------- harmonia
            dur_bar = compasso
            if instr_h in ("pad", "cordas"):
                if ritmo_h == "ostinato":
                    for k in range(0, 16, 2):
                        if corte_fim and k >= 12:
                            break
                        nt = notas[0] if k % 4 == 0 else notas[2] if k % 8 == 2 else notas[1]
                        mesa.por("harm", cordas(mtof(nt), passo * 1.8, 3000 if en >= 4 else 1600, a=0.02), t_passo(bar_t, k), 0.9 * vol)
                    mesa.por("harm", pad(mtof(notas[0] - 12), dur_bar, 900 + 300 * en, a=0.3), bar_t, 0.6 * vol)
                else:
                    brilho = 700 + 450 * en
                    for i, nt in enumerate(notas):
                        mesa.por("harm", pad(mtof(nt), dur_bar * (0.75 if corte_fim else 1.0), brilho, a=0.25 if en >= 4 else 0.7),
                                 bar_t, 0.75 * vol, pan=(i - 1) * 0.3)
            elif fn_h is not None:
                if ritmo_h == "longo":
                    for i, nt in enumerate(notas):
                        mesa.por("harm", fn_h(mtof(nt), dur_bar, 0.7, rng), bar_t, 0.8 * vol, pan=(i - 1) * 0.25)
                elif ritmo_h in ("arpejo", "arpejo_lento"):
                    cada = 2 if ritmo_h == "arpejo" else 4
                    if en <= 1 and ritmo_h == "arpejo":
                        cada = 4
                    for j, k in enumerate(range(0, 16, cada)):
                        if corte_fim and k >= 12:
                            break
                        i = int(arp_ordem[j % len(arp_ordem)]) % len(notas)
                        nt = notas[i] + (12 if (j // len(notas)) % 2 and en >= 4 else 0)
                        mesa.por("harm", fn_h(mtof(nt), passo * cada * 1.5, 0.55 + 0.1 * en, rng), t_passo(bar_t, k), 0.75 * vol,
                                 pan=0.35 * np.sin(j))
                elif ritmo_h == "batido":
                    for k in range(0, 16, 2 if en >= 3 else 4):
                        if corte_fim and k >= 12:
                            break
                        for i, nt in enumerate(notas):
                            mesa.por("harm", fn_h(mtof(nt), passo * 1.6, 0.5 + 0.08 * en + (0.1 if k % 4 == 0 else 0), rng),
                                     t_passo(bar_t, k), 0.55 * vol, pan=(i - 1) * 0.2)
                elif ritmo_h == "jazz":
                    for k, d in ((0, 6), (7, 6), (14, 2)) if en >= 3 else ((0, 14),):
                        for i, nt in enumerate(notas):
                            mesa.por("harm", fn_h(mtof(nt), passo * d, 0.6, rng), t_passo(bar_t, k) + 0.012 * i, 0.6 * vol, pan=(i - 1.5) * 0.2)
                elif ritmo_h == "skank":
                    for k in (2, 6, 10, 14) if en >= 2 else (2, 10):
                        for i, nt in enumerate(notas):
                            mesa.por("harm", fn_h(mtof(nt + 12), passo * 1.2, 0.6, rng), t_passo(bar_t, k), 0.55 * vol, pan=(i - 1) * 0.3)
                elif ritmo_h == "stab":
                    golpes = (0, 3, 6, 10, 12) if en >= 4 else (0, 10) if en >= 2 else (0,)
                    for k in golpes:
                        if corte_fim and k >= 12:
                            break
                        for i, nt in enumerate(notas):
                            mesa.por("harm", fn_h(mtof(nt), passo * (1.5 if en >= 4 else 4), 0.75, rng), t_passo(bar_t, k), 0.6 * vol,
                                     pan=(i - 1) * 0.3)
                    if en <= 3:
                        mesa.por("harm", pad(mtof(notas[0]), dur_bar, 1100, a=0.4), bar_t, 0.4 * vol)
                elif ritmo_h == "bossa":
                    for k in (0, 3, 6, 8, 11, 14) if en >= 2 else (0, 8):
                        for i, nt in enumerate(notas):
                            mesa.por("harm", fn_h(mtof(nt), passo * 1.6, 0.6, rng), t_passo(bar_t, k) + 0.008 * i, 0.55 * vol, pan=-0.2 + 0.15 * i)
            if e.cordas_no_auge and en >= 4:
                for i, nt in enumerate(notas):
                    mesa.por("harm", cordas(mtof(nt + 12 if i == 0 else nt), dur_bar, 2800), bar_t, 0.7 * vol, pan=(i - 1) * 0.4)

            # ---------------- baixo
            if en >= 2:
                b = e.baixo
                f_r = mtof(raiz)
                notas_b: list[tuple[int, float, float]] = []      # (passo, freq, dur em passos)
                if b == "house_off":
                    notas_b = [(k, f_r, 1.6) for k in (2, 6, 10, 14)] + ([(0, f_r / 2, 1.5)] if en >= 5 else [])
                elif b == "oitavas":
                    notas_b = [(k, f_r * (2 if k % 4 == 2 else 1), 1.4) for k in range(0, 16, 2)]
                elif b == "pop8":
                    notas_b = [(k, f_r * (1.5 if k == 10 else 1), 1.8) for k in range(0, 16, 2)] if en >= 3 else [(0, f_r, 14)]
                elif b == "sub_8":
                    notas_b = [(0, f_r, 6), (7, f_r, 3), (10, f_r, 5)]
                elif b == "808":
                    notas_b = [(0, f_r, 7), (7, f_r, 3), (10, f_r * (1.5 if idx_bar % 2 else 1), 6)]
                elif b == "boombap":
                    notas_b = [(0, f_r, 5), (7, f_r, 2), (10, f_r * 1.5, 3), (14, f_r * 2, 2)]
                elif b == "walk":
                    cs = [n - 24 for n in notas]
                    notas_b = [(0, mtof(cs[0]), 3.5), (4, mtof(cs[2] - 12 if len(cs) > 2 else cs[0]), 3.5), (8, mtof(cs[1] - 12), 3.5),
                               (12, mtof(cs[0] + 2), 3.5)]
                elif b == "bossa":
                    notas_b = [(0, f_r, 5), (6, f_r * 1.5, 2), (8, f_r * 1.5, 5), (14, f_r, 2)]
                elif b == "samba":
                    notas_b = [(0, f_r, 3), (4, f_r * 1.5, 3), (8, f_r, 3), (12, f_r * 1.5, 3)]
                elif b == "tresillo":
                    notas_b = [(0, f_r, 4), (6, f_r, 4), (12, f_r * 1.5, 3)]
                elif b == "funk":
                    notas_b = [(0, f_r, 2.5), (3, f_r, 2.5), (6, f_r, 3), (10, f_r * 1.2, 4)]
                elif b == "pulso":
                    notas_b = [(k, f_r, 0.8) for k in range(16)] if en >= 3 else [(k, f_r, 0.8) for k in range(0, 16, 2)]
                elif b == "pluck":
                    notas_b = [(0, f_r, 6), (8, f_r * 1.5, 4), (12, f_r, 4)]
                else:                                      # longo
                    notas_b = [(0, f_r, 15)]
                if en == 2 and b not in ("longo",):
                    notas_b = [(0, f_r, 14)]
                for k, fb, dp in notas_b:
                    if corte_fim and k >= 12:
                        continue
                    if b == "808":
                        x = b808(fb, dp * passo)
                    elif b in ("pluck", "tresillo"):
                        x = baixo_pluck(fb, dp * passo)
                    elif b in ("house_off", "oitavas", "pulso"):
                        x = baixo_serra(fb, dp * passo, 500 + 180 * en)
                    elif b in ("sub_8", "longo"):
                        x = sub(fb, dp * passo)
                    else:
                        x = baixo_serra(fb, dp * passo, 450 + 80 * en)
                    mesa.por("baixo", x, t_passo(bar_t, k), 0.85 * vol)

            # ---------------- bateria
            if en >= 2:
                for parte, passos in pat.items():
                    if parte == "rolagem" or not passos:
                        continue
                    if en == 2 and parte not in ("fechado", "chocalho", "aro", "tamborim", "surdo_leve", "taiko"):
                        continue
                    if en == 3 and parte in ("aberto", "conga") and nome != "sobe":
                        continue
                    if parte == "fechado" and en >= 5 and e.bateria in ("house", "pop_forte", "funk"):
                        passos = list(range(16))
                    for k in passos:
                        if corte_fim and k >= 8:
                            continue
                        lista = som.get(parte)
                        if not lista:
                            continue
                        x = lista[(k + idx_bar) % len(lista)]
                        g = {"bumbo": 1.0, "caixa": 0.8, "palmas": 0.75, "fechado": 0.32 if k % 4 else 0.45, "aberto": 0.35,
                             "chocalho": 0.3 if k % 2 else 0.42, "aro": 0.45, "conga": 0.5, "surdo": 0.9, "surdo_leve": 0.6,
                             "tamborim": 0.45 if k % 2 else 0.6, "taiko": 0.95, "sineta": 0.35}.get(parte, 0.5)
                        pan = {"fechado": 0.25, "aberto": 0.3, "chocalho": -0.35, "conga": -0.3, "tamborim": 0.35, "aro": 0.15,
                               "sineta": 0.4}.get(parte, 0.0)
                        tk = t_passo(bar_t, k)
                        mesa.por("perc" if parte not in ("bumbo", "caixa", "palmas", "surdo", "taiko") else "bat", x, tk,
                                 g * (0.8 + 0.2 * (en / 5)), pan=pan)
                        if parte == "bumbo":
                            mesa.bumbos.append(tk)
                if pat.get("rolagem") and en >= 3 and cb % 2 == 1:          # trap: rolagem de chimbal no fim do compasso
                    for j in range(6):
                        mesa.por("perc", som["fechado"][j % 4], bar_t + 12 * passo + j * passo * 2 / 3, 0.28, pan=0.25)
                if "sineta" in e.extras and en >= 4:
                    for k in (2, 6, 10, 14):
                        mesa.por("perc", som["sineta"][0], t_passo(bar_t, k), 0.3, pan=0.4)
                if "apito" in e.extras and en >= 4 and cb % 2 == 0:
                    for k in (0, 3, 6):
                        mesa.por("perc", assovio(2600, passo * 0.9, 0.8, rng), t_passo(bar_t, k), 0.22, pan=-0.3)
            elif nome == "intro" and e.bateria in ("cinema", "cinema_leve", "tensao") and cb == 0:
                mesa.por("bat", som["taiko"][0], bar_t, 0.6)

            # ---------------- melodia
            if e.lead and en >= 4:
                fn = INSTR[e.lead]
                meio = idx_bar % 2
                for j, k16 in enumerate(ritmo):
                    if (k16 >= 16) != bool(meio):
                        continue
                    k = k16 % 16
                    if corte_fim and k >= 12:
                        continue
                    alvo_g = int(contorno[j]) + (2 if (idx_bar // 2) % 2 and j >= len(ritmo) - 3 else 0)
                    nt = grau(esc, e.tonica, alvo_g) + 12
                    if k % 4 == 0:                           # tempo forte: nota do acorde mais perto
                        cand = [c + 12 * o for c in notas for o in (0, 1, 2)]
                        nt = min(cand, key=lambda c: abs(c - nt))
                    prox = [r % 16 for r in ritmo if (r >= 16) == bool(meio) and r % 16 > k]
                    dpass = (prox[0] - k) if prox else 16 - k
                    vel = 0.65 + 0.1 * (en - 4) + (0.1 if k % 4 == 0 else 0)
                    mesa.por("lead", fn(mtof(nt), passo * dpass * 0.9, vel, rng), t_passo(bar_t, k), 0.7, pan=0.1)
                    if en >= 5 and e.lead in ("lead", "metais", "assovio"):
                        mesa.por("lead", fn(mtof(nt - 12), passo * dpass * 0.9, vel * 0.7, rng), t_passo(bar_t, k), 0.35, pan=-0.15)
            elif e.lead in ("piano", "sino", "epiano", "nylon", "marimba") and en in (2, 3) and nome in ("intro", "respiro", "verso") and cb % 2 == 1:
                fn = INSTR[e.lead]
                nt = grau(esc, e.tonica, int(contorno[0]) + 7)
                mesa.por("lead", fn(mtof(nt), compasso * 0.9, 0.5, rng), bar_t + 2 * batida, 0.45, pan=-0.1)

            t_bar += compasso
            idx_bar += 1

        # ---------------- transições da parte
        t1_sec = t_bar
        if nome == "sobe":
            dur_s = t1_sec - t0_sec
            mesa.por("fx", subida(rng, dur_s - batida * 0.5), t0_sec, 0.55)
            for tt, v in rufada(rng, dur_s * 0.5, e.bpm):
                if tt < dur_s * 0.5 - batida * 0.5:
                    mesa.por("bat", som["caixa"][0], t0_sec + dur_s * 0.5 + tt, 0.25 + 0.4 * v)
            mesa.por("fx", prato_reverso(rng, 1.6), t1_sec - 1.6, 0.55)
        if nome in ("auge", "auge2"):
            mesa.por("fx", impacto(rng), t0_sec, 0.8 if nome == "auge" else 0.55)
            mesa.por("perc", prato(rng), t0_sec, 0.5)
        if nome == "respiro":
            mesa.por("fx", subida(rng, compasso)[::-1] * 0.6, t0_sec, 0.4)
        if nome == "final":
            mesa.por("fx", impacto(rng), t0_sec, 0.5)
        secoes_decl.append({"nome": nome, "t0": round(t0_sec, 3), "t1": round(t1_sec, 3), "energia": energia})

    # ---------------- mixagem
    n = mesa.n
    g = {"bat": 0.95, "perc": 0.7, "baixo": 0.85, "harm": 0.75, "lead": 0.6, "fx": 0.5}
    env_sc = sidechain(n, mesa.bumbos, prof=e.sidechain) if e.sidechain else np.ones(n)
    seco = np.zeros((n, 2))
    envio = np.zeros((n, 2))
    send = {"bat": 0.12, "perc": 0.18, "baixo": 0.0, "harm": 0.35, "lead": 0.3, "fx": 0.4}
    for nome_b, x in mesa.bus.items():
        if nome_b == "baixo":
            x = hp(x, 32)
        if nome_b in ("harm", "lead", "baixo") and e.sidechain:
            x = x * env_sc[:, None]
        if nome_b == "harm":
            x = hp(x, 140)
        seco += x * g.get(nome_b, 0.6)
        envio += x * send.get(nome_b, 0.2)
    if any(k in ("lead",) for k in mesa.bus):
        seco += eco(mesa.bus.get("lead", np.zeros((n, 2))), batida * 0.75, 0.3, 3) * 0.12
    mix = seco + reverb(envio, rt60=e.sala, semente=semente) * 0.55
    if "fita" in e.extras:
        mix = fita(lp(mix, 9000))
    if "vinil" in e.extras:
        v = vinil(rng, n)
        mix += np.stack([v, np.roll(v, 37)], 1)
    # automação de volume por parte (a energia se ouve também no nível). O verso fica contido de propósito: a maior subida
    # sustentada da música tem de ser a da subida para o AUGE, que é onde a análise acha a virada e o resolvedor põe o auge
    # do filme (com o verso alto, a virada medida caía na entrada da bateria, aos 7 s; prova de 15/12 em pulso-neon).
    auto = np.ones(n)
    nivel_db = {1: -4.0, 2: -4.5, 3: -6.0, 4: -2.5, 5: 0.0}
    por_nome = {"sobe": -9.0, "respiro": -1.0}           # subida contida (a rufada e o ruído já sobem) e respiro sem buraco
    for s in secoes_decl:
        a, b = int(s["t0"] * SR), int(s["t1"] * SR)
        auto[a:b] = 10 ** (por_nome.get(s["nome"], nivel_db[s["energia"]]) / 20)
    auto = np.convolve(auto, np.ones(_n(0.05)) / _n(0.05), mode="same")
    mix *= auto[:, None]
    mix = hp(mix, 28)
    pico = np.abs(mix).max() + 1e-9
    mix = np.tanh(1.4 * mix / pico) / np.tanh(1.4) * 0.9           # cola suave (o pico real fica para a normalização)
    fim = int((dur + min(3.5, e.sala * 1.2)) * SR)
    mix = mix[:fim]
    cauda = _n(1.5)
    mix[-cauda:] *= np.linspace(1, 0, cauda)[:, None] ** 2
    ficha = {"id": e.id, "titulo": e.titulo, "clima": e.clima, "bpm_alvo": e.bpm, "tonalidade_alvo": f"{e.tonica}:{e.modo}",
             "energia_alvo": e.energia_alvo, "descricao": e.descricao, "instrumentos": e.instrumentos, "forma": secoes_decl,
             "semente": semente, "origem": "composta por código (motor/ferramentas/acervo_compor.py)"}
    return mix.astype(np.float32), ficha


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compõe as trilhas do acervo (por código, sem licença de terceiros).")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--so", default="", help="ids separados por vírgula")
    ap.add_argument("--dur", type=float, default=None, help="duração máxima (prévias curtas)")
    a = ap.parse_args(argv)
    import soundfile as sf
    pasta = pathlib.Path(a.saida)
    pasta.mkdir(parents=True, exist_ok=True)
    so = {s.strip() for s in a.so.split(",") if s.strip()}
    for i, e in enumerate(ESTILOS):
        if so and e.id not in so:
            continue
        x, ficha = compor(e, semente=1000 + i, dur_max=a.dur)
        arq = pasta / f"{e.id}.wav"
        sf.write(str(arq), x, SR, subtype="PCM_24")
        ficha["arquivo"] = arq.name
        (pasta / f"{e.id}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{e.id}: {len(x) / SR:.1f} s")


if __name__ == "__main__":
    main()
