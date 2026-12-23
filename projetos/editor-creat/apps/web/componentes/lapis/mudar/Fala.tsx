'use client';
// Fala: o filme escrito. O dedo passa por cima da frase, o lápis acompanha e ela sai do filme. Tocar mostra a frase no filme e os
// botões, para quem prefere não riscar.
// O risco e o gesto de voltar do celular não brigam: o toque que começa na beirada da tela é do celular, e o lápis não pega nele.
import { useEffect, useRef, type PointerEvent, type RefObject } from 'react';
import { levadaPorTrecho, saiu, type Frase, type Mudancas, type Mudar } from '@/lib/mudar';
import Icone from '../Icone';
import { risca, traca, type Traco } from '../Tracos';

const CERA_PX = 8;                               // grossura do lápis na letra grande
const BASTA = 0.32;                              // quanto da maior linha o dedo precisa cobrir para a frase sair
const PEGA_PX = 9;                               // antes disso ainda pode ser um toque
/** a beirada em que o celular ouve o gesto de voltar (Android dos dois lados, iPhone na esquerda) */
const BEIRADA_PX = 24;

type Props = {
  m: Mudar; r: Mudancas;
  /** a frase que está tocando */
  agora: string | null;
  foco: string | null;
  rolo: RefObject<HTMLDivElement | null>;
  aoTocar(f: Frase): void; aoCortar(f: Frase): boolean; aoTrazer(f: Frase): void; aoCorrigir(f: Frase): void; aoPedir(): void;
};

export default function Fala(p: Props) {
  // o papel acompanha o filme, menos quando ele está lendo ou mexendo
  const mexeu = useRef(-9999);
  const { agora, rolo } = p;
  useEffect(() => {
    const c = rolo.current;
    if (!c) return;
    const marca = () => { mexeu.current = performance.now(); };
    for (const e of ['pointerdown', 'touchmove', 'wheel']) c.addEventListener(e, marca, { passive: true });
    return () => { for (const e of ['pointerdown', 'touchmove', 'wheel']) c.removeEventListener(e, marca); };
  }, [rolo]);
  useEffect(() => {
    const c = rolo.current;
    const e = agora ? c?.querySelector<HTMLElement>(`[data-frase="${CSS.escape(agora)}"]`) : null;
    if (!c || !e || performance.now() - mexeu.current < 2500) return;
    const antes = e.previousElementSibling as HTMLElement | null;
    const alvo = antes && c.clientHeight > 230 ? antes : e;
    const topo = alvo.getBoundingClientRect().top - c.getBoundingClientRect().top + c.scrollTop;
    c.scrollTo({ top: Math.max(0, topo - 8), behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }, [agora, rolo]);

  return (
    <div className="lp-falas">
      {p.m.frases.map((f) => <UmaFrase key={f.id} f={f} p={p} />)}
      <button type="button" className="lp-outra" onClick={p.aoPedir}><Icone nome="mic" />Pedir outra coisa falando</button>
    </div>
  );
}

type Gesto = { x0: number; y0: number; mn: number; mx: number; riscando: boolean };

function UmaFrase({ f, p }: { f: Frase; p: Props }) {
  const caixa = useRef<HTMLDivElement>(null), span = useRef<HTMLSpanElement>(null), acoes = useRef<HTMLDivElement>(null);
  const traco = useRef<Traco | null>(null), gesto = useRef<Gesto | null>(null), foiRisco = useRef(false);
  const fora = saiu(f, p.r), foco = p.foco === f.id, texto = p.r.textos[f.id] ?? f.texto;

  // o risco acompanha o que vale: abriu já cortada, cortou pelo botão, trouxe de volta, desfez
  const antes = useRef<boolean | null>(null);
  useEffect(() => {
    const c = caixa.current, s = span.current;
    if (!c || !s) return;
    const era = antes.current;
    antes.current = fora;
    if (fora && era === null) traco.current = traca(c, s, CERA_PX, 'cheio');
    else if (fora && !era) { if (traco.current) void traco.current.completa(); else void risca(c, s, CERA_PX); }
    else if (!fora && era) { const t = traco.current ?? traca(c, s, CERA_PX, 'cheio'); traco.current = null; void t.some(); }
  }, [fora]);
  useEffect(() => { if (foco) acoes.current?.scrollIntoView({ block: 'nearest', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); }, [foco]);

  const pega = (e: PointerEvent<HTMLButtonElement>) => {
    foiRisco.current = false;
    gesto.current = null;
    if (!e.isPrimary || fora) return;
    if (e.pointerType !== 'mouse' && (e.clientX < BEIRADA_PX || e.clientX > window.innerWidth - BEIRADA_PX)) return;
    gesto.current = { x0: e.clientX, y0: e.clientY, mn: e.clientX, mx: e.clientX, riscando: false };
  };
  const anda = (e: PointerEvent<HTMLButtonElement>) => {
    const g = gesto.current;
    if (!g || !e.isPrimary) return;
    if (!g.riscando) {
      const dx = Math.abs(e.clientX - g.x0), dy = Math.abs(e.clientY - g.y0);
      if (dx < PEGA_PX || dx < dy * 1.2) return;
      g.riscando = true;
      e.currentTarget.setPointerCapture(e.pointerId);
      traco.current = traca(caixa.current!, span.current!, CERA_PX, 'vazio');
    }
    g.mn = Math.min(g.mn, e.clientX);
    g.mx = Math.max(g.mx, e.clientX);
    const x = caixa.current!.getBoundingClientRect().left;
    traco.current!.entre(g.mn - x, g.mx - x);
  };
  const larga = (vale: boolean) => {
    const g = gesto.current, t = traco.current;
    gesto.current = null;
    if (!g?.riscando || !t) return;
    foiRisco.current = true;
    if (vale && (g.mx - g.mn) / t.largura > BASTA && p.aoCortar(f)) return;     // o efeito de cima completa a linha
    traco.current = null;
    void t.some();
  };

  return (
    <div className="lp-frase lp-riscavel" ref={caixa} data-frase={f.id} data-fora={fora || undefined} data-agora={(p.agora === f.id && !fora) || undefined}>
      <button type="button" className="lp-frase__txt" aria-label={`${texto}${fora ? ' (cortada)' : ''}`} aria-expanded={foco} onPointerDown={pega} onPointerMove={anda}
        onPointerUp={() => larga(true)} onPointerCancel={() => larga(false)} onClick={() => { if (foiRisco.current) { foiRisco.current = false; return; } p.aoTocar(f); }}>
        <span ref={span}>{texto}</span>
      </button>
      {foco && (
        <div className="lp-faz" ref={acoes}>
          {fora ? <button type="button" className="lp-leve" onClick={() => p.aoTrazer(f)}><Icone nome="desfaz" />Trazer de volta</button> : <>
            {f.pode_tirar && <button type="button" className="lp-leve lp-corta" onClick={() => p.aoCortar(f)}><Icone nome="lapis" />Cortar</button>}
            {p.m.legenda && <button type="button" className="lp-leve" onClick={() => p.aoCorrigir(f)}>Corrigir palavra</button>}
          </>}
          {!fora && !f.pode_tirar && f.porque && <p>{f.porque} Ela precisa ficar.</p>}
          {fora && levadaPorTrecho(f, p.r) && !p.r.tirar.includes(f.id) && <p>Saiu com um trecho.</p>}
        </div>
      )}
    </div>
  );
}
