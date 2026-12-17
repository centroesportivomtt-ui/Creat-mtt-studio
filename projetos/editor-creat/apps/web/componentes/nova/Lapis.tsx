// Primitivas do lápis vermelho (tela nova): círculo à mão, tique, til de ressalva, tracejado de "não medido", seta de volta.
// Todas em SVG, com a cor do token (currentColor). Com movimento reduzido o traço já aparece desenhado (CSS .nv-traco).
import type { CSSProperties } from 'react';
import type { EstadoConf } from '@/lib/contagem';

/** Círculo de lápis em volta de um texto: aberto no fim, como quem circula à mão. */
export function Circulo({ desenhar = false, className = '', style }: { desenhar?: boolean; className?: string; style?: CSSProperties }) {
  return (
    <svg className={`nv-circulo ${className}`} viewBox="0 0 120 48" preserveAspectRatio="none" aria-hidden="true" style={style}>
      <path className={desenhar ? 'nv-traco' : undefined} pathLength={1}
        d="M14 30 C10 14 40 5 66 6 C96 7 116 15 114 27 C112 40 82 45 56 44 C30 43 8 38 9 25 C10 17 22 11 34 9"
        fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export function Tique({ tamanho = 22 }: { tamanho?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={tamanho} height={tamanho} aria-hidden="true" className="nv-tique">
      <path d="M4.5 12.8l4.6 4.6L19.8 6.4" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Til({ tamanho = 22 }: { tamanho?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={tamanho} height={tamanho} aria-hidden="true" className="nv-til">
      <path d="M4 14c2.5-4 5-4 8-1.5s5.5 2.5 8-1.5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export function Tracejado({ tamanho = 22 }: { tamanho?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={tamanho} height={tamanho} aria-hidden="true" className="nv-tracejado">
      <path d="M4.5 12.8l4.6 4.6L19.8 6.4" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="3 3" strokeLinecap="round" />
    </svg>
  );
}

export function Vazio({ tamanho = 22 }: { tamanho?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={tamanho} height={tamanho} aria-hidden="true" className="nv-vazio">
      <circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" strokeWidth="1.8" />
    </svg>
  );
}

export function Volta({ tamanho = 22 }: { tamanho?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={tamanho} height={tamanho} aria-hidden="true" className="nv-volta">
      <path d="M9 7L4.5 11.5 9 16M5 11.5h9.5a5 5 0 0 1 0 10H12" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** O sinal de uma conferência: tique cheio (passou), til âmbar (passou com aviso) ou tracejado (não medido). */
export function Sinal({ estado, tamanho }: { estado: EstadoConf; tamanho?: number }) {
  if (estado === 'ok') return <span className="nv-sinal" data-estado="ok"><Tique tamanho={tamanho} /><span className="so-leitor">passou</span></span>;
  if (estado === 'ressalva') return <span className="nv-sinal" data-estado="ressalva"><Til tamanho={tamanho} /><span className="so-leitor">passou com aviso</span></span>;
  return <span className="nv-sinal" data-estado="nao_medido"><Tracejado tamanho={tamanho} /><span className="so-leitor">não medido</span></span>;
}
