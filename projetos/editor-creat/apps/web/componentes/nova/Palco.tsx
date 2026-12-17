'use client';
// O palco que mede a si mesmo (especificação 2 e 3.1): o filme é o maior 9:16 que cabe entre as duas margens no espaço que
// sobra (unidades de contêiner, nenhuma conta em JavaScript). Atrás, a luz ambiente: o próprio quadro desfocado (canvas, só
// quando o filme está parado). Na margem esquerda, a borda da película (linguagem, tempo, bloco, play); na direita, o trilho
// com as 4 gavetas e o Lápis. Nada de texto em cima do filme parado. No play, o filme ocupa o palco e as margens somem.
import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { mss } from '@/lib/telaNova';
import { NOME_BLOCO } from '@/lib/vocabulario';

export type Bloco = { id: string; funcao?: string; t0: number; t1: number };
export type AbaGaveta = 'pedido' | 'ideia' | 'feito' | 'versoes';

type Props = {
  modo: 'filme' | 'conferindo' | 'parou' | 'vazio';
  src?: string | null;
  videoRef: RefObject<HTMLVideoElement | null>;
  numero?: string | null;
  linguagem?: string | null;
  cliente?: string | null;
  blocos?: Bloco[];
  assistindo?: boolean;
  laterais?: boolean;
  /** contorno verde (aprovado e entregue) */
  aprovado?: boolean;
  lapis?: boolean;
  aoLapis?: (ligado: boolean) => void;
  aoPlay?: () => void;
  aoAbrirGaveta?: (a: AbaGaveta) => void;
  /** a anterior, em Anton, no ícone de Versões ("V1") */
  anterior?: string | null;
  /** por cima do filme: só a contagem (momento-assinatura) e o líder do Conferindo */
  sobre?: ReactNode;
  aoTempo?: (t: number, dur: number) => void;
  mudo: boolean;
};

export function blocoNoTempo(blocos: Bloco[] | undefined, t: number): string | null {
  const b = (blocos ?? []).find((x) => t >= x.t0 && t < x.t1) ?? (blocos ?? [])[0];
  return b?.funcao ? NOME_BLOCO[b.funcao] ?? null : null;
}

export default function Palco(p: Props) {
  const luz = useRef<HTMLCanvasElement>(null);
  const [t, setT] = useState(0);
  const [dur, setDur] = useState(0);
  const segurar = useRef<number | undefined>(undefined);
  // depois de segurar (o Lápis ligou), o navegador ainda manda o "click" ao soltar: esse click não pode virar play
  const segurou = useRef(false);

  // luz ambiente: copia o quadro parado para um canvas pequeno (o CSS desfoca); nada roda enquanto o filme toca
  const pintar = useCallback(() => {
    const v = p.videoRef.current;
    const c = luz.current;
    if (!v || !c || v.readyState < 2) return;
    try {
      const ctx = c.getContext('2d');
      if (!ctx) return;
      c.width = 36; c.height = 64;
      ctx.drawImage(v, 0, 0, 36, 64);
    } catch { /* quadro de outra origem: fica o fundo liso */ }
  }, [p.videoRef]);

  useEffect(() => () => window.clearTimeout(segurar.current), []);
  // o HTML do servidor já traz o <video>: o navegador pode ler a duração e o primeiro quadro antes de o React ouvir os
  // eventos. Na montagem (e a cada troca de filme), lê o que já chegou.
  useEffect(() => {
    const v = p.videoRef.current;
    if (!v) return;
    if (v.readyState >= 1 && Number.isFinite(v.duration)) setDur(v.duration);
    if (v.readyState >= 2) pintar();
  }, [p.src, p.videoRef, pintar]);
  const comecarSegurar = () => {
    if (!p.aoLapis || p.assistindo) return;
    window.clearTimeout(segurar.current);
    segurou.current = false;
    segurar.current = window.setTimeout(() => { segurou.current = true; p.aoLapis?.(true); navigator.vibrate?.(8); }, 450);
  };
  const soltar = () => { window.clearTimeout(segurar.current); };

  const bloco = blocoNoTempo(p.blocos, t);
  const laterais = p.laterais !== false && !p.assistindo && p.modo === 'filme';
  return (
    <div className="nv-palco" data-modo={p.modo} data-assistindo={p.assistindo ? 'sim' : undefined}>
      <canvas ref={luz} className="nv-palco__luz" aria-hidden="true" />
      <div className="nv-palco__veu" aria-hidden="true" />
      <div className="nv-filme" data-lapis={p.lapis ? 'sim' : undefined} data-aprovado={p.aprovado ? 'sim' : undefined}
        onPointerDown={comecarSegurar} onPointerUp={soltar} onPointerLeave={soltar} onPointerCancel={soltar}
        onContextMenu={(e) => { if (p.aoLapis) e.preventDefault(); }}>
        {p.modo === 'filme' && p.src ? (
          <video ref={p.videoRef} className="nv-filme__video" src={p.src} playsInline preload="metadata" muted={p.mudo}
            controls={Boolean(p.assistindo)} data-teste="player-novo" aria-label={p.numero ? `Filme, ${p.numero}` : 'Filme'}
            onLoadedData={pintar} onSeeked={pintar} onPause={pintar}
            onLoadedMetadata={(e) => { const d = e.currentTarget.duration; setDur(Number.isFinite(d) ? d : 0); }}
            onTimeUpdate={(e) => { const v = e.currentTarget; setT(v.currentTime); p.aoTempo?.(v.currentTime, v.duration); }}
            onClick={(e) => {
              if (p.assistindo) return;
              e.preventDefault();
              if (segurou.current) { segurou.current = false; return; }
              p.aoPlay?.();
            }} />
        ) : (
          <div className="nv-filme__vazio" aria-hidden="true" />
        )}
        {p.modo === 'filme' && dur > 0 && (
          <div className="nv-filme__progresso" aria-hidden="true"><i style={{ transform: `scaleX(${Math.min(1, t / dur)})` }} /></div>
        )}
        {p.sobre}
      </div>

      {laterais && (
        <div className="nv-borda" role="group" aria-label="Borda do filme">
          <p className="nv-borda__marca" aria-hidden="true">
            {p.linguagem && <span className="nv-borda__ling">{p.linguagem}</span>}
            {p.numero && <span className="nv-borda__extra"> · {p.numero}</span>}
            {p.cliente && <span className="nv-borda__extra"> · {p.cliente}</span>}
          </p>
          <p className="nv-borda__tempo" aria-label={`${mss(t)} de ${mss(dur)}`}>
            <span>{mss(t)}</span><span className="nv-borda__de">de {mss(dur)}</span>
          </p>
          {bloco && <p className="nv-borda__bloco">{bloco}</p>}
          <button type="button" className="nv-redondo" onClick={p.aoPlay} aria-label={p.numero ? `Assistir a ${p.numero}` : 'Assistir'} data-teste="borda-play">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor" /></svg>
          </button>
        </div>
      )}

      {laterais && p.aoAbrirGaveta && (
        <nav className="nv-trilho" aria-label="Dentro da versão">
          <button type="button" className="nv-trilho__item" onClick={() => p.aoAbrirGaveta?.('pedido')} data-teste="trilho-pedido">
            <span className="nv-redondo nv-trilho__bola nv-tinta-lapis" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22"><path d="M4.5 12.8l4.6 4.6L19.8 6.4" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </span>
            <span className="nv-trilho__rotulo">Pedido</span>
          </button>
          <button type="button" className="nv-trilho__item" onClick={() => p.aoAbrirGaveta?.('ideia')} data-teste="trilho-ideia">
            <span className="nv-redondo nv-trilho__bola nv-trilho__cores" aria-hidden="true"><i /><i /><i /><i /></span>
            <span className="nv-trilho__rotulo">Ideia</span>
          </button>
          <button type="button" className="nv-trilho__item" onClick={() => p.aoAbrirGaveta?.('feito')} data-teste="trilho-feito">
            <span className="nv-redondo nv-trilho__bola" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22"><circle cx="12" cy="12" r="7.5" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M12 4.5v15" stroke="currentColor" strokeWidth="1.8" /><path d="M12 4.5a7.5 7.5 0 0 1 0 15z" fill="currentColor" opacity=".55" /></svg>
            </span>
            <span className="nv-trilho__rotulo">Feito com</span>
          </button>
          <button type="button" className="nv-trilho__item" onClick={() => p.aoAbrirGaveta?.('versoes')} data-teste="trilho-versoes">
            <span className="nv-redondo nv-trilho__bola nv-trilho__v" aria-hidden="true">{p.anterior ?? p.numero ?? 'V'}</span>
            <span className="nv-trilho__rotulo">Versões</span>
          </button>
          {p.aoLapis && (
            <button type="button" className="nv-trilho__item" onClick={() => p.aoLapis?.(!p.lapis)} aria-pressed={Boolean(p.lapis)} data-teste="trilho-lapis">
              <span className="nv-redondo nv-trilho__bola nv-tinta-lapis" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="22" height="22"><path d="M5 19l1-4.5L15.5 5a2 2 0 0 1 2.8 0l.7.7a2 2 0 0 1 0 2.8L9.5 18z M13.5 7l3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /></svg>
              </span>
              <span className="nv-trilho__rotulo">Lápis</span>
            </button>
          )}
        </nav>
      )}
    </div>
  );
}
