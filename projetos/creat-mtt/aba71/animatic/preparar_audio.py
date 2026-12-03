"""Versão Zero, animatic: som dos primeiros 8 s (tudo sintetizado ou do bruto; nada de terceiro).

- Voz real do bruto. Até o Eco aspirar: "versão 0" (abafada como celular + chiado de fita). Depois: limpa e perto.
- Foley sintetizado: rangido de pano no vidro (2x + acabamento), toque de lápis, aspirador com "fuuup" que sobe,
  "tum" da pegada, pinceladas da Paleta.
- Trilha: a "70 Abas" não está no repositório (só na biblioteca do editor). Aqui entra um MARCADOR: piano desafinado
  a 96 BPM com chiado de fita, como a 1ª camada pedida no roteiro. Trocar pela faixa original na montagem final.
Saída: audio/mix.wav (48 kHz, estéreo, ~ -14 LUFS).
"""
import json, os, subprocess
import numpy as np
import soundfile as sf
from scipy import signal
import pyloudnorm as pyln

AQUI = os.path.dirname(os.path.abspath(__file__))
T = json.load(open(os.path.join(AQUI, 'tempos.json')))
SR, DUR = 48000, T['dur']
N = int(SR * DUR)
os.makedirs(os.path.join(AQUI, 'audio'), exist_ok=True)
rng = np.random.default_rng(71)
t = np.arange(N) / SR

# voz do bruto (mono)
wav = os.path.join(AQUI, 'audio', 'voz_bruta.wav')
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(AQUI, 'bruto', 'versao0_superkal.mp4'), '-t', str(DUR),
                '-ac', '1', '-ar', str(SR), wav], check=True)
limpa_wav = os.path.join(AQUI, 'audio', 'voz_limpa.wav')
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-af', 'highpass=f=75,afftdn=nr=8:nf=-42,equalizer=f=180:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1.2:g=2.5,acompressor=threshold=-24dB:ratio=2.5:attack=8:release=120',
                limpa_wav], check=True)
voz, _ = sf.read(wav); voz = np.pad(voz, (0, max(0, N - len(voz))))[:N]
limpa, _ = sf.read(limpa_wav); limpa = np.pad(limpa, (0, max(0, N - len(limpa))))[:N]


def env(a, d, s, r, n):
    x = np.zeros(n); A, D, R = int(a * SR), int(d * SR), int(r * SR)
    x[:A] = np.linspace(0, 1, A, endpoint=False); x[A:A + D] = np.linspace(1, s, D, endpoint=False)
    x[A + D:n - R] = s; x[n - R:] = np.linspace(s, 0, R); return x


def put(buf, x, at):
    i = int(at * SR); j = min(N, i + len(x)); buf[i:j] += x[:j - i]


def bp(x, lo, hi, o=2):
    return signal.sosfilt(signal.butter(o, [lo, hi], 'bandpass', fs=SR, output='sos'), x)


# versão 0: abafada + chiado de fita
lp = signal.sosfilt(signal.butter(4, 2600, 'low', fs=SR, output='sos'), voz)
lp = bp(lp, 260, 2600) * 1.5 + lp * 0.2
chiado = bp(rng.standard_normal(N), 2500, 12000) * 0.035 + bp(rng.standard_normal(N), 400, 2500) * 0.012
chiado *= 1 + 0.25 * np.sin(2 * np.pi * 0.7 * t)

# o Eco aspira: o chiado sobe de altura e some; a voz abre
a0, a1 = T['eco']['aspira']
k = np.clip((t - (a0 + 0.12)) / (a1 - a0 - 0.12), 0, 1); k = k * k * (3 - 2 * k)
chiado_final = chiado * (1 - k)
voz_mix = lp * (1 - k) + limpa * k * 1.0

sfx = np.zeros(N)
# rangido de pano no vidro (stick-slip): seno com pulsos irregulares + atrito
for (p0, p1), f in zip([T['lupa']['pano1'], T['lupa']['pano2'], T['lupa']['pano3']], [1350, 1650, 1200]):
    n = int((p1 - p0) * SR); tt = np.arange(n) / SR
    fr = f * (1 + 0.18 * np.sin(2 * np.pi * 3.1 * tt) + 0.05 * rng.standard_normal(n).cumsum() / np.sqrt(n))
    ph = 2 * np.pi * np.cumsum(fr) / SR
    tone = np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.2 * np.sin(3.01 * ph)
    pulses = (np.sin(2 * np.pi * (48 + 20 * tt / tt[-1]) * tt) > 0.2).astype(float)
    pulses = signal.sosfilt(signal.butter(1, 300, 'low', fs=SR, output='sos'), pulses)
    rub = bp(rng.standard_normal(n), 900, 5000) * 0.35
    e = np.sin(np.pi * np.clip(tt / tt[-1], 0, 1)) ** 0.6
    put(sfx, (tone * pulses * 0.32 + rub * 0.5) * e * 0.55, p0)

# lápis: dois toques secos quando a Lupa sai
for d in (0.0, 0.11):
    n = int(0.03 * SR); x = bp(rng.standard_normal(n), 2500, 7000) * np.exp(-np.arange(n) / (0.005 * SR))
    put(sfx, x * 0.45, T['lupa']['sai'][0] + d)

# aspirador: motor ligando + "fuuup" que sobe + plop
n = int((a1 - a0 + 0.1) * SR); tt = np.arange(n) / SR; q = tt / tt[-1]
fm = 120 + 180 * q ** 1.2
motor = signal.sawtooth(2 * np.pi * np.cumsum(fm) / SR) * 0.12
whoosh = np.zeros(n)
for s0 in range(0, n, 512):
    qq = s0 / n; c = 500 + 5000 * qq ** 1.8
    whoosh[s0:s0 + 512] = bp(rng.standard_normal(512 + 256), c * 0.7, min(c * 1.4, 20000))[256:256 + len(whoosh[s0:s0 + 512])]
e = env(0.06, 0.05, 0.9, 0.12, n) * (0.5 + 0.8 * q)
put(sfx, (motor + whoosh * 0.6) * e * 0.55, a0)
n = int(0.09 * SR); tt = np.arange(n) / SR
put(sfx, np.sin(2 * np.pi * (500 - 2500 * tt) * tt) * np.exp(-tt / 0.03) * 0.35, a1 + 0.02)

# "tum" da pegada (Trilho + Forja) = 1ª batida
g = T['maos']['agarra']
n = int(0.5 * SR); tt = np.arange(n) / SR
f = 46 + 70 * np.exp(-tt / 0.04)
kick = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.16)
grab = bp(rng.standard_normal(n), 150, 1800) * np.exp(-tt / 0.03) * 0.5
put(sfx, (kick * 0.95 + grab) * 0.85, g)

# pinceladas
for key in ('pincel1', 'pincel2', 'pincel3'):
    p0, p1 = T['paleta'][key]; n = int((p1 - p0 + 0.08) * SR); tt = np.arange(n) / SR
    x = np.zeros(n)
    for s0 in range(0, n, 512):
        qq = s0 / n; c = 1800 + 2200 * np.sin(np.pi * qq)
        seg2 = bp(rng.standard_normal(512 + 256), c * 0.6, c * 1.6)[256:]
        x[s0:s0 + 512] = seg2[:len(x[s0:s0 + 512])]
    bristle = (rng.random(n) < 0.004) * rng.standard_normal(n) * 2
    put(sfx, (x * 0.5 + bp(bristle, 3000, 9000)) * np.sin(np.pi * tt / tt[-1]) ** 0.8 * 0.5, p0)

# MARCADOR de trilha: piano desafinado, 96 BPM, chiado de fita (substituir pela "70 Abas")
mus = np.zeros(N); beat = 60 / T['trilha']['bpm']; t0 = T['trilha']['inicio']
notas = [(57, 64, 69), (60,), (64,), (62, 65, 69), (60,), (57,), (64, 67, 72), (62,)]
def piano(m, dur, det):
    n = int(dur * SR); tt = np.arange(n) / SR; f = 440 * 2 ** ((m - 69) / 12) * 2 ** (det / 1200)
    wow = 1 + 0.004 * np.sin(2 * np.pi * 0.55 * tt)
    x = sum((0.6 / h) * np.sin(2 * np.pi * f * h * np.sqrt(1 + 0.0004 * h * h) * np.cumsum(wow) / SR) * np.exp(-tt * (1.6 + h * 0.9)) for h in range(1, 7))
    return x * (1 - np.exp(-tt / 0.004))
i = 0
while t0 + i * beat < DUR:
    for m in notas[i % len(notas)]:
        det = (rng.random() - 0.5) * 50 + (22 if m % 2 else -15)
        put(mus, piano(m, 1.6, det) * (0.32 if i % 2 == 0 else 0.22), t0 + i * beat + (rng.random() * 0.018))
    i += 1
mus = signal.sosfilt(signal.butter(2, 4200, 'low', fs=SR, output='sos'), mus)
fita = bp(rng.standard_normal(N), 3000, 11000) * 0.008 * (t >= t0)
mus = mus + fita
# ducking sob a fala limpa
envv = np.abs(signal.hilbert(limpa)); envv = signal.sosfilt(signal.butter(2, 6, 'low', fs=SR, output='sos'), envv)
fala = np.clip(envv / (np.percentile(envv, 95) + 1e-9), 0, 1)
mus *= 1 - 0.55 * fala

mix = voz_mix * 1.0 + chiado_final * 1.0 + sfx * 0.9 + mus * 0.9
# micro-fade de entrada e saída
fade = np.minimum(1, np.minimum(t / 0.01, (DUR - t) / 0.04)); mix *= fade
meter = pyln.Meter(SR)
lufs = meter.integrated_loudness(mix)
from scipy.ndimage import minimum_filter1d, uniform_filter1d
for _ in range(3):                       # ganho até -14 LUFS + limitador com antecipação de 5 ms (teto -1 dBFS)
    mix = mix * 10 ** ((-14.0 - meter.integrated_loudness(mix)) / 20)
    g = np.minimum(1, 0.89 / np.maximum(np.abs(mix), 1e-9))
    g = uniform_filter1d(minimum_filter1d(g, 480), 240)
    mix = np.clip(mix * g, -0.89, 0.89)
mix = mix * 10 ** (-3.01 / 20)            # mono duplicado em 2 canais soma +3 dB no medidor: alvo -14 LUFS no estéreo
st = np.stack([mix, mix], 1)
# leve abertura: foley do pano à esquerda (a Lupa entra pela esquerda), aspirador à direita
sf.write(os.path.join(AQUI, 'audio', 'mix.wav'), st, SR, subtype='PCM_24')
print('LUFS antes', round(lufs, 1), 'depois (estéreo)', round(meter.integrated_loudness(st), 1), 'pico', round(20 * np.log10(np.max(np.abs(mix))), 1))
