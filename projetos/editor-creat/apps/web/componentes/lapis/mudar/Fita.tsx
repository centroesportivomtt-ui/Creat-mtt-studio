'use client';
// A fita do filme: um bloco por frase, com a cena dela. O bloco que sai encolhe até virar o risco vermelho da emenda.
import { useEffect, useRef, type CSSProperties, type KeyboardEvent } from 'react';
import { janelasFora, sobra, type Mudancas, type Mudar } from '@/lib/mudar';
import { mmss } from '@/lib/textoLapis';
import { useArrasta, type Tocador } from '../Tocador';

/** O quadro do filme no segundo `t`, tirado da fita do editor. Sem a fita, o bloco fica liso. */
export function Quadro({ url, quadros, t, dur }: { url: string | null; quadros: number; t: number; dur: number }) {
  if (!url || quadros < 2) return null;
  const i = Math.max(0, Math.min(quadros - 1, Math.floor((t / Math.max(0.1, dur)) * quadros)));
  return <i className="lp-quadro" aria-hidden="true" style={{ backgroundImage: `url("${url}")`, backgroundSize: `${quadros * 100}% 100%`, backgroundPositionX: `${(i / (quadros - 1)) * 100}%` }} />;
}

type Bloco = { a: number; b: number };
export function blocosDe(m: Mudar): Bloco[] {
  const d = m.duracao;
  if (!m.frases.length) return Array.from({ length: 6 }, (_, i) => ({ a: (d * i) / 6, b: (d * (i + 1)) / 6 }));
  const l = m.frases.map((f, i) => ({ a: i ? f.leva[0] : 0, b: f.leva[1] }));
  const u = l[l.length - 1];
  if (d - u.b > 0.5) l.push({ a: u.b, b: d }); else u.b = d;
  return l;
}

export default function Fita({ m, r, toc, url }: { m: Mudar; r: Mudancas; toc: Tocador; url: string | null }) {
  const fita = useRef<HTMLDivElement>(null);
  const blocos = blocosDe(m), fora = janelasFora(m, r);
  const { ouvir } = toc;
  const pinta = useRef<(t: number) => void>(() => undefined);
  useEffect(() => {
    pinta.current = (t) => {
      const e = fita.current;
      const i = Math.max(0, blocos.findIndex((x) => t < x.b)), x = blocos[i], p = e?.querySelectorAll<HTMLElement>('[data-bloco]')[i];
      if (!e || !x || !p || !e.clientWidth) return;       // tela baixa: a fita não aparece
      e.style.setProperty('--x', `${p.offsetLeft + (p.offsetWidth * sobra(x.a, Math.max(x.a, Math.min(t, x.b)), fora)) / Math.max(0.01, sobra(x.a, x.b, fora))}px`);
      e.setAttribute('aria-valuenow', String(Math.round(t)));
      e.setAttribute('aria-valuetext', mmss(t));
    };
  });
  useEffect(() => ouvir((t) => pinta.current(t)), [ouvir, r]);

  /** do ponto da fita para o segundo do filme, contando só o que ficou */
  const vai = (k: number) => {
    const e = fita.current;
    if (!e) return;
    const x = k * e.clientWidth, ps = [...e.querySelectorAll<HTMLElement>('[data-bloco]')];
    const i = ps.findIndex((p, n) => sobra(blocos[n].a, blocos[n].b, fora) >= 0.05 && x <= p.offsetLeft + p.offsetWidth + 2);
    if (i < 0) return;
    let t = blocos[i].a, resta = Math.max(0, (x - ps[i].offsetLeft) / Math.max(1, ps[i].offsetWidth)) * sobra(blocos[i].a, blocos[i].b, fora);
    for (const [a, b] of fora) { if (b <= t) continue; if (resta < a - t) break; resta -= Math.max(0, a - t); t = b; }
    toc.ir(t + resta);
  };
  const teclas = (e: KeyboardEvent) => {
    const s = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (s) { e.preventDefault(); toc.ir(toc.agora() + s); }
  };
  return (
    <div className="lp-fita" ref={fita} role="slider" tabIndex={0} aria-label="Ponto do filme" aria-valuemin={0} aria-valuemax={Math.round(m.duracao)} aria-valuenow={0}
      onKeyDown={teclas} onTransitionEnd={() => pinta.current(toc.agora())} {...useArrasta(vai)}>
      {blocos.map((x) => {
        const s = sobra(x.a, x.b, fora), saiu = s < 0.05;
        return (
          <span key={x.a} data-bloco data-fora={saiu || undefined} style={{ '--d': Math.max(0.01, s) } as CSSProperties}>
            <span><Quadro url={url} quadros={m.fita?.quadros ?? 0} t={(x.a + x.b) / 2} dur={m.duracao} /></span>
            {!saiu && fora.filter(([a, b]) => a >= x.a - 0.05 && a < x.b && b > x.a).map(([a]) => <i key={a} className="lp-emenda" style={{ left: `${(sobra(x.a, Math.max(x.a, a), fora) / s) * 100}%` }} />)}
          </span>
        );
      })}
      <i className="lp-agulha" />
    </div>
  );
}
