'use client';
// Trecho: tirar um pedaço sem palavra (um respiro, uma cena parada) ou uma fala inteira. A alça anda livre no silêncio e, em cima de
// uma fala, pula para a borda da frase: nunca corta no meio de uma palavra.
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { comTrecho, escolhaInicial, ima, janelasFora, MENOR_TRECHO, passoDaAlca, pedacoEm, saiu, semTrecho, sobra, unir, type Mudancas, type Mudar } from '@/lib/mudar';
import { mmss } from '@/lib/textoLapis';
import Icone from '../Icone';
import { vibra } from '../Tracos';
import type { Tocador } from '../Tocador';
import { Quadro } from './Fita';

const QUADROS = 8;
const dec = (n: number) => n.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
/** pedaço curto precisa do décimo: "de 0:11 até 0:11" não diz nada */
const ponto = (s: number, curto: boolean) => { if (!curto) return mmss(s); const d = Math.round(s * 10) / 10; return `${Math.floor(d / 60)}:${dec(d % 60).padStart(4, '0')}`; };
const segundos = (n: number) => (n < 9.95 ? `${dec(n)} ${n < 1.95 ? 'segundo' : 'segundos'}` : `${Math.round(n)} segundos`);

export default function Trecho({ m, r, mexer, toc, url }: { m: Mudar; r: Mudancas; mexer(fn: (x: Mudancas) => Mudancas): boolean; toc: Tocador; url: string | null }) {
  const T = m.duracao;
  const [sel, setSel] = useState<[number, number]>(() => escolhaInicial(m, r));
  const fita = useRef<HTMLDivElement>(null);
  const pega = useRef<{ dx: number } | null>(null);
  const [a, z] = sel;

  const fora = janelasFora(m, r);
  const ganho = sobra(a, z, fora) / (r.velocidade ?? m.velocidade.atual) * m.velocidade.atual;
  const jaSaiu = ganho < 0.05;
  const volta = jaSaiu && sobra(a, z, unir(r.trechos)) < z - a - 0.05;       // saiu por um trecho: dá para trazer daqui
  const dentro = m.frases.filter((f) => f.inicio >= a - 0.05 && f.fim <= z + 0.05 && !saiu(f, r));
  const presa = dentro.find((f) => !f.pode_tirar);
  const curto = z - a < 2;

  const mostra = (k: 0 | 1, s: [number, number]) => { toc.pausar(); toc.ir(k ? s[1] - 0.1 : s[0]); };
  const muda = (k: 0 | 1, x: number) => {
    const s: [number, number] = k ? [a, x] : [x, z];
    if (s[1] - s[0] < MENOR_TRECHO - 0.001 || (s[0] === a && s[1] === z)) return;
    setSel(s);
    mostra(k, s);
  };
  const onde = (e: PointerEvent<HTMLElement>) => { const c = fita.current!.getBoundingClientRect(); return ((e.clientX - c.left) / c.width) * T; };
  const teclas = (k: 0 | 1) => (e: KeyboardEvent) => {
    const s = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (s) { e.preventDefault(); muda(k, passoDaAlca(m, sel[k], s)); }
  };
  // desfez, ou cortou a frase em Fala: a escolha continua onde estava, só o texto muda
  const lugar = useRef(m);
  useEffect(() => { if (lugar.current !== m) { lugar.current = m; setSel(escolhaInicial(m, r)); } }, [m, r]);

  const tirar = (e: { detail: number }) => {
    if (e.detail > 1) return;                    // o segundo toque de um toque duplo não desfaz o primeiro
    vibra(14);
    if (mexer((x) => (volta ? semTrecho(x, a, z) : comTrecho(x, a, z)))) toc.ir(a - 1.2, true);
  };
  const pc = (v: number) => `${(v / T) * 100}%`;
  return (
    <div className="lp-painel lp-painel--trecho">
      <div>
        <h2>Tirar um pedaço do filme</h2>
        <div className="lp-corte" ref={fita} style={{ '--de': pc(a), '--ate': pc(z) } as CSSProperties}>
          <div className="lp-corte__fundo" onClick={(e) => { const c = e.currentTarget.getBoundingClientRect(), s = pedacoEm(m, r, ((e.clientX - c.left) / c.width) * T); setSel(s); mostra(0, s); }}>
            {Array.from({ length: QUADROS }, (_, i) => <span key={i}><Quadro url={url} quadros={m.fita?.quadros ?? 0} t={((i + 0.5) / QUADROS) * T} dur={T} /></span>)}
          </div>
          {fora.map(([x, y]) => <svg key={x} className="lp-saiu" style={{ left: pc(x), width: pc(y - x) }} viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M4 62C30 40 66 66 96 40" /></svg>)}
          <div className="lp-corte__escolha" />
          {([0, 1] as const).map((k) => (
            <button key={k} type="button" className="lp-pega" data-p={k} role="slider" aria-label={k ? 'Fim do trecho' : 'Começo do trecho'} aria-valuemin={0} aria-valuemax={Math.round(m.fim_util)}
              aria-valuenow={Math.round(sel[k])} aria-valuetext={ponto(sel[k], true)} onKeyDown={teclas(k)}
              onPointerDown={(e) => { if (!e.isPrimary) return; pega.current = { dx: sel[k] - onde(e) }; e.currentTarget.setPointerCapture(e.pointerId); }}
              onPointerMove={(e) => { if (pega.current) muda(k, ima(m, onde(e) + pega.current.dx)); }}
              onPointerUp={() => { pega.current = null; }} onPointerCancel={() => { pega.current = null; }} />
          ))}
        </div>
        <p className="lp-corte__conta">{!jaSaiu ? `De ${ponto(a, curto)} até ${ponto(z, curto)}: ${segundos(ganho)} a menos.` : volta ? 'Este pedaço já saiu do filme.' : 'Esta frase já foi cortada em Fala.'}</p>
        <p className="lp-corte__leva">{jaSaiu ? '' : presa ? `${presa.porque ?? ''} Este pedaço precisa ficar.` : dentro.length
          ? <>Leva fala junto: <s>{dentro.map((f) => r.textos[f.id] ?? f.texto).join(' ')}</s></> : m.frases.length ? 'Nenhuma fala sai junto.' : ''}</p>
      </div>
      <button type="button" className="lp-botao" disabled={(jaSaiu && !volta) || (!jaSaiu && Boolean(presa))} onClick={tirar}>
        <Icone nome={volta ? 'desfaz' : 'tesoura'} />{volta ? 'Trazer de volta' : 'Tirar este trecho'}</button>
    </div>
  );
}
