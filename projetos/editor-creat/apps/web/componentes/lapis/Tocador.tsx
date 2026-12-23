'use client';
// O filme das telas Filme e Mudar: um <video> só, que nunca sai da página. Trocar de tela muda o lugar e o tamanho dele, não o que
// ele está tocando. Aqui mora o motor de tocar (pula o que saiu, no ritmo escolhido) e o que fica por cima do vídeo na tela Filme.
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type RefObject } from 'react';
import Icone from './Icone';
import { mmss } from '@/lib/textoLapis';

export type Tocador = {
  video: RefObject<HTMLVideoElement | null>;
  tocando: boolean;
  /** segundos do arquivo; 0 até o vídeo dizer */
  dur: number;
  falhou: boolean;
  tocar(): void; pausar(): void; alternar(): void;
  /** vai para o segundo `t` do filme como está hoje */
  ir(t: number, tocando?: boolean): void;
  tentarDeNovo(): void;
  /** chama a cada quadro tocando e a cada pulo; devolve o desligar */
  ouvir(fn: (t: number) => void): () => void;
  agora(): number;
};

const ANTES = 0.03;                              // pula um quadro antes: a frase cortada não chega a soar

/** `fora`: o que não toca. `ritmo`: velocidade escolhida / velocidade do filme. */
export function useTocador(fora: [number, number][], ritmo: number): Tocador {
  const video = useRef<HTMLVideoElement>(null);
  const [tocando, setTocando] = useState(false);
  const [dur, setDur] = useState(0);
  const [falhou, setFalhou] = useState(false);
  const saltos = useRef(fora), passo = useRef(ritmo);
  const ouvintes = useRef(new Set<(t: number) => void>());
  const pendente = useRef<number | null>(null);  // pediu um ponto antes de o vídeo dizer a duração

  const agora = useCallback(() => pendente.current ?? video.current?.currentTime ?? 0, []);
  const avisar = useCallback(() => { const t = agora(); for (const o of ouvintes.current) o(t); }, [agora]);

  /** está num pedaço que saiu: vai para depois dele; o pedaço ia até o fim: acabou o filme */
  const pular = useCallback(() => {
    const v = video.current;
    if (!v || !v.duration) return;
    const j = saltos.current.find(([a, b]) => v.currentTime >= a - (v.paused ? 0 : ANTES) && v.currentTime < b - 0.005);
    if (!j) return;
    if (j[1] >= v.duration - 0.06) { v.pause(); v.currentTime = saltos.current[0]?.[0] === 0 ? saltos.current[0][1] : 0; } else v.currentTime = j[1];
  }, []);

  useEffect(() => { saltos.current = fora; if (video.current && !video.current.paused) pular(); }, [fora, pular]);
  useEffect(() => {
    passo.current = ritmo;
    const v = video.current;
    if (v) { v.defaultPlaybackRate = ritmo; v.playbackRate = ritmo; }
  }, [ritmo]);

  useEffect(() => {
    const v = video.current;
    if (!v) return;
    let quadro = 0;
    const roda = () => { pular(); avisar(); quadro = v.paused ? 0 : requestAnimationFrame(roda); };
    const comecou = () => { setTocando(true); setFalhou(false); v.playbackRate = passo.current; cancelAnimationFrame(quadro); quadro = requestAnimationFrame(roda); };
    const parou = () => { setTocando(false); avisar(); };
    const acabou = () => { v.currentTime = 0; setTocando(false); };
    const mediu = () => {
      setDur(Number.isFinite(v.duration) ? v.duration : 0);
      v.playbackRate = passo.current;
      if (pendente.current !== null) { const t = pendente.current; pendente.current = null; v.currentTime = Math.min(t, Math.max(0, v.duration - 0.05)); }
      avisar();
    };
    const andou = () => { if (!v.paused) pular(); avisar(); };       // com a tela em segundo plano não há quadro: o pulo vem daqui
    const errou = () => { setFalhou(true); setTocando(false); };
    const ouve: [string, () => void][] = [['play', comecou], ['pause', parou], ['ended', acabou], ['loadedmetadata', mediu], ['timeupdate', andou], ['seeked', andou], ['error', errou]];
    for (const [e, f] of ouve) v.addEventListener(e, f);
    // o HTML do servidor já traz o <video>: ele pode ter medido, ou falhado, antes de chegarmos aqui
    if (v.readyState >= 1) mediu();
    if (v.error) errou();
    return () => { cancelAnimationFrame(quadro); for (const [e, f] of ouve) v.removeEventListener(e, f); };
  }, [avisar, pular]);

  return useMemo<Tocador>(() => {
    const tocar = () => {
      const v = video.current;
      if (!v) return;
      if (v.readyState >= 1) pular();
      v.muted = false;
      void v.play().catch(() => { /* o aparelho não deixou começar agora: o botão de tocar continua ali */ });
    };
    const pausar = () => video.current?.pause();
    return {
      video, tocando, dur, falhou, tocar, pausar, agora,
      alternar: () => { if (video.current?.paused === false) pausar(); else tocar(); },
      ir: (t, comecar) => {
        const v = video.current;
        if (!v) return;
        const x = Math.max(0, t);
        if (v.readyState < 1) pendente.current = x; else v.currentTime = Math.min(x, Math.max(0, v.duration - 0.05));
        if (comecar) tocar();
        avisar();
      },
      tentarDeNovo: () => { setFalhou(false); video.current?.load(); },
      ouvir: (fn) => { ouvintes.current.add(fn); fn(agora()); return () => { ouvintes.current.delete(fn); }; },
    };
  }, [tocando, dur, falhou, agora, avisar, pular]);
}

/** Arrastar numa faixa: devolve de 0 a 1. */
export function useArrasta(fn: (k: number) => void) {
  const indo = useRef(false);
  const conta = (e: PointerEvent<HTMLElement>) => { const r = e.currentTarget.getBoundingClientRect(); fn(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width))); };
  const solta = () => { indo.current = false; };
  return {
    onPointerDown: (e: PointerEvent<HTMLElement>) => { if (!e.isPrimary) return; indo.current = true; e.currentTarget.setPointerCapture(e.pointerId); conta(e); },
    onPointerMove: (e: PointerEvent<HTMLElement>) => { if (indo.current) conta(e); },
    onPointerUp: solta, onPointerCancel: solta,
  };
}

/** Tela Filme: a imagem inteira toca e pausa; a bola some enquanto toca (e enquanto o visto está desenhado). */
export function DarPlay({ toc, some }: { toc: Tocador; some: boolean }) {
  if (toc.falhou) return (
    <div className="lp-dar-play" role="alert"><p>O vídeo não abriu agora.</p><button type="button" className="lp-botao" onClick={toc.tentarDeNovo}>Tentar de novo</button></div>
  );
  return (
    <button type="button" className="lp-dar-play" data-some={toc.tocando || some || undefined} aria-label={toc.tocando ? 'Pausar o filme' : 'Tocar o filme'} onClick={toc.alternar}>
      <span><Icone nome="play" /></span>
    </button>
  );
}

/** Tela Filme: a linha branca no pé do vídeo, com 44 px para o dedo. */
export function Corre({ toc }: { toc: Tocador }) {
  const barra = useRef<HTMLDivElement>(null);
  const { ouvir, dur } = toc;
  useEffect(() => ouvir((t) => {
    const e = barra.current;
    if (!e) return;
    const k = dur ? Math.min(1, t / dur) : 0;
    e.style.setProperty('--x', String(k));
    e.setAttribute('aria-valuenow', String(Math.round(k * 100)));
    e.setAttribute('aria-valuetext', `${mmss(t)} de ${mmss(dur)}`);
  }), [ouvir, dur]);
  const teclas = (e: KeyboardEvent) => {
    const s = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (s) { e.preventDefault(); toc.ir(toc.agora() + s); }
  };
  return (
    <div ref={barra} className="lp-corre" role="slider" tabIndex={0} aria-label="Ponto do filme" aria-valuemin={0} aria-valuemax={100} aria-valuenow={0}
      onKeyDown={teclas} {...useArrasta((k) => toc.ir(k * dur))}><i /></div>
  );
}
