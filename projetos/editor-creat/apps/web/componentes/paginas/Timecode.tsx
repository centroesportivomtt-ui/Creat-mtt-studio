'use client';
// O timecode da tela Entrar (redesenho, seção 5.4): corre em tempo real desde a abertura da página, 24 quadros por segundo
// no último par. É a única ousadia da tela. Com movimento reduzido fica parado em 00:00:00:00.
import { useEffect, useState } from 'react';

const dd = (n: number) => String(n).padStart(2, '0');
function formatar(ms: number): string[] {
  const s = Math.floor(ms / 1000);
  return [dd(Math.floor(s / 3600) % 100), dd(Math.floor(s / 60) % 60), dd(s % 60), dd(Math.floor((ms % 1000) / (1000 / 24)))];
}

export default function Timecode() {
  const [partes, setPartes] = useState(['00', '00', '00', '00']);
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const t0 = performance.now();
    const id = window.setInterval(() => setPartes(formatar(performance.now() - t0)), 1000 / 24);
    return () => window.clearInterval(id);
  }, []);
  return (
    <p className="pg-tc" aria-hidden="true" data-teste="entrar-timecode">
      {partes.map((p, i) => (
        <span key={i}>{i > 0 && <i>:</i>}{p}</span>
      ))}
    </p>
  );
}
