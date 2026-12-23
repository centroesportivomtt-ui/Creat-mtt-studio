'use client';
import type { Lugar, Mudancas, Mudar } from '@/lib/mudar';
import { Trio } from '../Pecas';
import { SO_DEPOIS } from './Musica';

const LUGAR: Record<Lugar, string> = { cima: 'Em cima', meio: 'No meio', baixo: 'Embaixo', sem: 'Sem' };
const nome = (t: number, atual: number) => (t < 1 ? 'Menor' : t > 1 ? 'Maior' : atual === 1 ? 'Assim' : 'Normal');

export default function Legenda({ m, r, mexer }: { m: Mudar; r: Mudancas; mexer(fn: (x: Mudancas) => Mudancas): void }) {
  const l = m.legenda;
  if (!l) return null;
  const lugar = r.lugar ?? l.lugar;
  return (
    <div className="lp-painel">
      {l.lugares.length > 1 && <div><h2>Onde aparece</h2><Trio nome="Onde aparece" opcoes={l.lugares.map((x): [Lugar, string] => [x, LUGAR[x]])} valor={lugar} aoMudar={(v) => mexer((x) => ({ ...x, lugar: v }))} /></div>}
      {l.tamanhos.length > 1 && lugar !== 'sem' && <div><h2>Tamanho</h2><Trio nome="Tamanho" opcoes={l.tamanhos.map((x): [number, string] => [x, nome(x, l.tamanho)])} valor={r.tamanho ?? l.tamanho} aoMudar={(v) => mexer((x) => ({ ...x, tamanho: v }))} /></div>}
      {m.frases.length > 0 && <p className="lp-dica">Palavra escrita errada? Toque na frase, em Fala, e escolha Corrigir.</p>}
      <p className="lp-apoio">{lugar !== 'sem' && 'Se cobrir um rosto, o editor afasta a legenda naquele trecho. '}{SO_DEPOIS}</p>
    </div>
  );
}
