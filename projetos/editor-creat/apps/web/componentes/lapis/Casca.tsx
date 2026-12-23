'use client';
// A casca das telas do lápis: a coluna de até 430 px na altura inteira, a cera do lápis, a faixa de aviso do alto e a cor da barra
// do celular. Toda tela abre com ela, uma vez. As classes prontas estão no mapa do lapis.css.
import { useEffect, useSyncExternalStore, type ReactNode } from 'react';
import { preload } from 'react-dom';
import { comecarCamadas } from '@/lib/camada';
import { aplicarTema, lerTema } from '@/lib/tema';
import { CeraFiltro } from './Tracos';
import './lapis.css';

// ---------- a faixa do alto ----------
// mora no módulo, não na tela: o aviso dado na hora de trocar de tela continua visível na próxima
type Faixa = { texto: string; aberta: boolean };
const VAZIA: Faixa = { texto: '', aberta: false };
let faixa = VAZIA;
let some: number | undefined;
const ouvintes = new Set<() => void>();
const mudar = (f: Faixa) => { faixa = f; for (const o of ouvintes) o(); };
const ouvir = (o: () => void) => { ouvintes.add(o); return () => { ouvintes.delete(o); }; };

/** A faixa do alto (role=status). Uma por vez: o aviso novo toma o lugar do anterior. */
export function avisa(texto: string, ms = 2400): void {
  window.clearTimeout(some);
  mudar({ texto, aberta: true });
  some = window.setTimeout(() => {
    mudar({ texto, aberta: false });
    some = window.setTimeout(() => mudar(VAZIA), 400);      // esvazia depois de subir: o mesmo aviso, de novo, é lido outra vez
  }, ms);
}

/** Para página do servidor: dá um aviso ao abrir (ex.: voltou de apagar um filme) e tira o motivo do endereço. */
export function AvisaAoAbrir({ texto, tirar }: { texto: string; tirar: string }) {
  useEffect(() => {
    avisa(texto);
    // depois deste desenho: antes disso o Next ainda não cuida do histórico e perderia o estado dele
    const t = window.setTimeout(() => {
      const u = new URL(window.location.href);
      u.searchParams.delete(tirar);
      window.history.replaceState(null, '', u.pathname + u.search + u.hash);
    }, 0);
    return () => window.clearTimeout(t);
  }, [texto, tirar]);
  return null;
}

const ESCURAS = new Set(['editando', 'filme', 'mudar', 'parada']);      // em cima é a mesa, escura nos dois temas
const COR_DA_MESA = '#0B0A0A';

export default function Casca({ tela, children }: { tela: 'filmes' | 'pedir' | 'editando' | 'filme' | 'mudar' | 'parada'; children: ReactNode }) {
  // a letra do lápis é medida pela fonte: ela vem junto com a página, não depois
  preload('/fontes/FamiljenGrotesk-VF.ttf', { as: 'font', type: 'font/ttf', crossOrigin: 'anonymous' });
  const f = useSyncExternalStore(ouvir, () => faixa, () => VAZIA);
  useEffect(() => { comecarCamadas(); }, []);
  const escura = ESCURAS.has(tela);
  useEffect(() => {
    if (!escura) return;
    for (const m of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) m.content = COR_DA_MESA;
    return () => aplicarTema(lerTema());
  }, [escura]);
  return (
    <div className="lp-app" data-tela={tela}>
      <CeraFiltro />
      <main className="lp-coluna">{children}</main>
      <div className="lp-aviso" role="status" data-aberta={f.aberta || undefined}>{f.texto}</div>
    </div>
  );
}
