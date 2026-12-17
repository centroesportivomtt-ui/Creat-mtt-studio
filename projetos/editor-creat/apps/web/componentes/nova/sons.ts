// Sons da contagem (especificação, seção 4): tique de contador em cada número e risco de lápis no 2, a -18 dB, só com o som
// da ilha ligado em Sistema (a mesma chave da claquete, lib/som.ts). Feitos na hora com Web Audio: nada para baixar.
import { somLigado } from '@/lib/som';

let ctx: AudioContext | null = null;
const GANHO = 0.126;   // -18 dB

function contexto(): AudioContext | null {
  if (!somLigado()) return null;
  try {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AC) return null;
    ctx ??= new AC();
    if (ctx.state !== 'running') void ctx.resume();
    return ctx;
  } catch { return null; }
}

function ruido(dur: number, passaAlta: number, ganho: number) {
  const c = contexto();
  if (!c) return;
  try {
    const t = c.currentTime;
    const buf = c.createBuffer(1, Math.ceil(c.sampleRate * dur), c.sampleRate);
    const d = buf.getChannelData(0);
    for (let k = 0; k < d.length; k++) d[k] = (Math.random() * 2 - 1) * Math.pow(1 - k / d.length, 3);
    const s = c.createBufferSource();
    s.buffer = buf;
    const f = c.createBiquadFilter();
    f.type = 'highpass';
    f.frequency.value = passaAlta;
    const g = c.createGain();
    g.gain.value = ganho;
    s.connect(f).connect(g).connect(c.destination);
    s.start(t);
  } catch { /* sem áudio: segue em silêncio */ }
}

/** tique seco de 40 ms */
export const tique = () => ruido(0.04, 2600, GANHO);
/** risco de lápis de 60 ms */
export const riscoDeLapis = () => ruido(0.06, 4200, GANHO * 0.8);
