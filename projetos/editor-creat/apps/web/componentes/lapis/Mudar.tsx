'use client';
// Mudar: a mesa em cima com o filme e o tempo dele, a fita, e o papel com as abas. Só entra a aba do que o editor sabe mudar neste
// filme (GET …/mudar). O filme em si, o rascunho e o "Refazer" moram em Filme.tsx: aqui é só o papel e o que fica ao lado do vídeo.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { abasDe, quantas, resumo, saiu, tempoFinal, trazer, type Aba, type Frase, type Mudancas, type Mudar as TMudar } from '@/lib/mudar';
import { mmss, plural } from '@/lib/textoLapis';
import { avisa } from './Casca';
import Icone, { type NomeIcone } from './Icone';
import type { Tocador } from './Tocador';
import { vibra } from './Tracos';
import Fala from './mudar/Fala';
import Legenda from './mudar/Legenda';
import Musica from './mudar/Musica';
import Trecho from './mudar/Trecho';
import Velocidade from './mudar/Velocidade';

const ABAS: Record<Aba, [NomeIcone, string]> = {
  fala: ['fala', 'Fala'], musica: ['musica', 'Música'], legenda: ['letra', 'Legenda'], velocidade: ['veloz', 'Velocidade'], trecho: ['tesoura', 'Trecho'],
};
const parado = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** "0:23" descendo (ou subindo) de segundo em segundo até o tempo novo. O leitor de tela ouve só o final. */
function Tempo({ s }: { s: number }) {
  const alvo = Math.round(s);
  const [n, setN] = useState(alvo);
  useEffect(() => {
    if (n === alvo) return;
    if (parado() || Math.abs(n - alvo) > 30) { setN(alvo); return; }
    const t = window.setTimeout(() => setN(n + Math.sign(alvo - n)), 85);
    return () => window.clearTimeout(t);
  }, [n, alvo]);
  return <p className="lp-tempo"><span aria-hidden="true">{mmss(n)}</span><span className="lp-so-leitor" aria-live="polite">{mmss(alvo)}</span></p>;
}

/** Ao lado do filme: com quanto tempo ele fica e o que já mudou. */
export function AoLado({ m, r, toc }: { m: TMudar | null; r: Mudancas; toc: Tocador }) {
  const n = quantas(r);
  const s = m?.pode ? tempoFinal(m, r) : toc.dur;
  return (
    <div className="lp-ao-lado">
      <p className="lp-rotulo">{n ? 'O filme fica com' : 'O filme tem'}</p>
      {s > 0 ? <Tempo s={s} /> : <p className="lp-tempo" aria-hidden="true">&nbsp;</p>}
      <ul className="lp-mexeu">{resumo(m, r).slice(-3).map((x) => <li key={x.texto}>{x.texto}</li>)}</ul>
      <button type="button" className="lp-redondo" aria-label={toc.tocando ? 'Pausar' : 'Tocar'} onClick={toc.alternar}><Icone nome={toc.tocando ? 'pausa' : 'play'} /></button>
    </div>
  );
}

export type Refazer = {
  n: number; indo: boolean;
  /** o que aconteceu no último toque, e o botão que resolve (sem `botao`: o de sempre) */
  recado: { texto: string; botao?: string } | null;
  /** quanto a conferência do filme novo custa, em palavras */
  custo: string | null;
  aoTocar(): void;
};
type Props = {
  /** null = ainda lendo */
  m: TMudar | null; erro: string | null; aoReler(): void;
  r: Mudancas; mexer(fn: (x: Mudancas) => Mudancas): boolean;
  toc: Tocador; fita: string | null; refazer: Refazer;
  aoCorrigir(f: Frase): void; aoPedir(): void;
};

export default function Papel({ m, erro, aoReler, r, mexer, toc, fita, refazer, aoCorrigir, aoPedir }: Props) {
  const abas = m?.pode ? abasDe(m) : [];
  const [escolhida, setAba] = useState<Aba | null>(null);
  const aba = escolhida && abas.includes(escolhida) ? escolhida : abas[0] ?? null;
  const [foco, setFoco] = useState<string | null>(null);
  const [agora, setAgora] = useState<string | null>(null);
  const rolo = useRef<HTMLDivElement>(null);
  const { ouvir } = toc;
  useEffect(() => (m ? ouvir((t) => setAgora(m.frases.find((f, i) => t >= (i ? f.leva[0] : 0) && t < f.leva[1])?.id ?? null)) : undefined), [ouvir, m]);

  const troca = (a: Aba) => { setAba(a); setFoco(null); if (rolo.current) rolo.current.scrollTop = 0; };
  const setas = (e: KeyboardEvent<HTMLDivElement>) => {
    const s = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!s || !aba) return;
    e.preventDefault();
    const i = (abas.indexOf(aba) + s + abas.length) % abas.length;
    troca(abas[i]);
    e.currentTarget.querySelectorAll<HTMLElement>('[role=tab]')[i]?.focus();
  };

  if (!m?.pode || !aba) return (
    <div className="lp-papel"><div className="lp-rolo"><div className="lp-painel" role="status">
      {erro ? <><p>{erro}</p><button type="button" className="lp-botao" onClick={aoReler}>Tentar de novo</button></>
        : m ? <><p>{m.porque ?? 'Este filme não dá para mudar por aqui agora.'}</p><button type="button" className="lp-botao" onClick={aoReler}>Tentar de novo</button></>
          : <p className="lp-apoio">Abrindo o que dá para mudar…</p>}
    </div></div></div>
  );

  const cortar = (f: Frase): boolean => {
    if (!f.pode_tirar) { avisa(f.porque ?? 'Esta frase precisa ficar.'); return false; }
    if (!mexer((x) => ({ ...x, tirar: [...x.tirar, f.id] }))) return false;
    vibra(16);
    setFoco(null);
    toc.ir(Math.max(0, f.leva[0] - 1.4), true);
    return true;
  };
  const mudadas = new Set(resumo(m, r).map((x) => x.aba));
  const { n, indo, recado, custo } = refazer;
  return (
    <div className="lp-papel">
      <div className="lp-abas" role="tablist" aria-label="O que mudar" onKeyDown={setas}>
        {abas.map((a) => (
          <button key={a} type="button" role="tab" id={`lp-aba-${a}`} aria-selected={a === aba} aria-controls="lp-painel" tabIndex={a === aba ? 0 : -1} onClick={() => troca(a)}>
            <Icone nome={ABAS[a][0]} />{ABAS[a][1]}{mudadas.has(a) && <i className="lp-pingo"><span className="lp-so-leitor">, mudou</span></i>}
          </button>
        ))}
      </div>
      <div className="lp-rolo" ref={rolo} id="lp-painel" role="tabpanel" aria-labelledby={`lp-aba-${aba}`}>
        {aba === 'fala' && <Fala m={m} r={r} agora={agora} foco={foco} rolo={rolo} aoCortar={cortar} aoCorrigir={aoCorrigir} aoPedir={aoPedir}
          aoTocar={(f) => { setFoco(foco === f.id ? null : f.id); if (!saiu(f, r)) toc.ir(f.leva[0] + 0.02, true); }}
          aoTrazer={(f) => { mexer((x) => trazer(x, f)); setFoco(null); toc.ir(f.leva[0] + 0.02, true); }} />}
        {aba === 'musica' && <Musica m={m} r={r} mexer={mexer} />}
        {aba === 'legenda' && <Legenda m={m} r={r} mexer={mexer} />}
        {aba === 'velocidade' && <Velocidade m={m} r={r} mexer={(fn) => { if (mexer(fn)) toc.tocar(); }} />}
        {aba === 'trecho' && <Trecho m={m} r={r} mexer={mexer} toc={toc} url={fita} />}
        {aba !== 'fala' && aba === abas[0] && <div className="lp-falas"><button type="button" className="lp-outra" onClick={aoPedir}><Icone nome="mic" />Pedir outra coisa falando</button></div>}
      </div>
      <div className="lp-pe lp-pe--refazer">
        {recado ? <p role="alert">{recado.texto}</p> : n > 0 && !indo && custo && <p>{custo}</p>}
        {n > 0 ? <button type="button" className="lp-botao lp-botao--vez" disabled={indo} onClick={refazer.aoTocar}>{indo ? 'Mandando refazer…' : recado?.botao ?? `Refazer com ${plural(n, 'mudança', 'mudanças')}`}</button>
          : <p className="lp-dica">{aba === 'fala' ? 'Toque na frase para ver. Passe o dedo por cima para cortar.' : 'O filme só é refeito quando você mandar.'}</p>}
      </div>
    </div>
  );
}
