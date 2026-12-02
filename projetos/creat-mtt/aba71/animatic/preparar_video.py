"""Versão Zero, animatic: prepara as 3 camadas de vídeo a partir do bruto real (Super Kal).

  B  = estabilizado de verdade (tira o micro-tremor, mantém o movimento de câmera), nitidez, mas "cinza" (versão 0 sem cor)
  C  = estabilizado + nitidez + correção de cor (o que a Paleta pinta)
  A  = B com "lente engordurada": desfoque, véu, escuro (o que a Lupa limpa)
  tremor.json = resíduo do tremor real por quadro (px), que a página devolve ao quadro antes das mãos de Trilho e Forja.

Uso: python3 preparar_video.py   (escreve quadros/{A,B,C}/q_0000.jpg ... e quadros/tremor.json)
"""
import json, os, sys
import cv2
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(AQUI, 'bruto', 'versao0_superkal.mp4')
OUT = os.path.join(AQUI, 'quadros')
FPS_OUT, DUR = 30, 8.0
N_OUT = int(FPS_OUT * DUR) + 1
ZOOM = 1.06          # margem para a estabilização não mostrar borda
RAIO = 8             # janela da trajetória suave (quadros de cada lado)

cap = cv2.VideoCapture(SRC)
src_fps = cap.get(cv2.CAP_PROP_FPS)
frames = []
while True:
    ok, f = cap.read()
    if not ok: break
    frames.append(f)
H, W = frames[0].shape[:2]
print('quadros', len(frames), W, H, src_fps)

# 1. movimento entre quadros (meia-escala 1/4)
s = 0.25
prev = cv2.cvtColor(cv2.resize(frames[0], None, fx=s, fy=s), cv2.COLOR_BGR2GRAY)
mov = [(0.0, 0.0, 0.0)]
for f in frames[1:]:
    cur = cv2.cvtColor(cv2.resize(f, None, fx=s, fy=s), cv2.COLOR_BGR2GRAY)
    pts = cv2.goodFeaturesToTrack(prev, 300, 0.01, 8)
    dx = dy = da = 0.0
    if pts is not None:
        nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev, cur, pts, None)
        good = st.ravel() == 1
        if good.sum() > 10:
            m, _ = cv2.estimateAffinePartial2D(pts[good], nxt[good])
            if m is not None:
                dx, dy, da = m[0, 2] / s, m[1, 2] / s, float(np.arctan2(m[1, 0], m[0, 0]))
    mov.append((dx, dy, da))
    prev = cur
traj = np.cumsum(np.array(mov), axis=0)
k = np.ones(2 * RAIO + 1) / (2 * RAIO + 1)
pad = np.pad(traj, ((RAIO, RAIO), (0, 0)), mode='edge')
suave = np.stack([np.convolve(pad[:, i], k, mode='valid') for i in range(3)], 1)
resid = traj - suave            # o micro-tremor real
print('tremor real (px) desvio x,y:', resid[:, 0].std().round(2), resid[:, 1].std().round(2))


def estabiliza(img, i):
    dx, dy, da = -resid[i]
    c, sn = np.cos(da) * ZOOM, np.sin(da) * ZOOM
    cx, cy = W / 2, H / 2
    m = np.array([[c, -sn, cx - c * cx + sn * cy + dx * ZOOM], [sn, c, cy - sn * cx - c * cy + dy * ZOOM]], np.float32)
    return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def nitidez(x, amt=0.55, sig=1.3):
    return np.clip(x + amt * (x - cv2.GaussianBlur(x, (0, 0), sig)), 0, 1)


def lum(x):
    return (x[..., 0] * 0.114 + x[..., 1] * 0.587 + x[..., 2] * 0.299)[..., None]


def cinza(x):          # versão 0 "sem cor": lavado, frio, achatado
    y = lum(x)
    x = y + (x - y) * 0.42
    x = 0.55 + (x - 0.55) * 0.80 + 0.035
    x = x * np.array([1.035, 1.0, 0.975])   # BGR: leve frio esverdeado
    return np.clip(x, 0, 1)


def cor(x):            # Paleta: contraste em S, pele quente, céu e vermelho do Super Kal vivos
    x = np.clip(x, 0, 1)
    s_curve = x * x * (3 - 2 * x)
    x = x * 0.62 + s_curve * 0.38
    y = lum(x)
    sat = x - y
    x = y + sat * 1.22
    hi = np.clip((y - 0.35) / 0.65, 0, 1)
    x = x + (hi * np.array([-0.025, 0.004, 0.03]) + (1 - hi) * np.array([0.02, 0.008, -0.012]))   # BGR: altas quentes, sombras levemente frias
    return np.clip(x * 0.99, 0, 1)


def gordura(x):        # lente engordurada: desfoque + véu leitoso + escuro
    b1 = cv2.GaussianBlur(x, (0, 0), 7)
    bloom = cv2.GaussianBlur(np.clip(x - 0.6, 0, 1), (0, 0), 30) * 1.4
    x = b1 * 0.86 + x * 0.14 + bloom
    x = x * 0.70 + np.array([0.05, 0.055, 0.06]) * 0.9
    return np.clip(x, 0, 1)


for d in 'ABC':
    os.makedirs(os.path.join(OUT, d), exist_ok=True)
q = [cv2.IMWRITE_JPEG_QUALITY, 90]
for fo in range(N_OUT):
    i = min(int(round(fo / FPS_OUT * src_fps)), len(frames) - 1)
    base = estabiliza(frames[i], i).astype(np.float32) / 255
    nit = nitidez(base)
    B = cinza(nit); C = cor(nit); A = gordura(cinza(base))
    for d, img in (('A', A), ('B', B), ('C', C)):
        cv2.imwrite(os.path.join(OUT, d, f'q_{fo:04d}.jpg'), (img * 255 + 0.5).astype(np.uint8), q)
    if fo % 60 == 0: print('quadro', fo)

json.dump({'fps': FPS_OUT, 'n': N_OUT, 'resid': [[round(float(resid[min(int(round(fo / FPS_OUT * src_fps)), len(frames) - 1)][j]) * ZOOM, 2) for j in range(2)]
                                                    + [round(float(resid[min(int(round(fo / FPS_OUT * src_fps)), len(frames) - 1)][2]), 5)] for fo in range(N_OUT)]},
          open(os.path.join(OUT, 'tremor.json'), 'w'))
print('ok')
