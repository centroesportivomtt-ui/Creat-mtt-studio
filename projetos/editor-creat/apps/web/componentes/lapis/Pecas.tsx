'use client';
// Peças de escolha das telas do lápis: três botões lado a lado, lista com bola, linha que abre alguma coisa e a pílula de desfazer.
import Link from 'next/link';
import type { KeyboardEvent, ReactNode } from 'react';
import Icone from './Icone';

const PASSO: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
/** Setas andam entre as opções e já escolhem, como em qualquer grupo de rádio. */
function comSetas<T>(e: KeyboardEvent<HTMLElement>, valores: T[], valor: T, aoMudar: (v: T) => void) {
  const passo = PASSO[e.key];
  if (!passo) return;
  e.preventDefault();
  const i = (Math.max(0, valores.indexOf(valor)) + passo + valores.length) % valores.length;
  aoMudar(valores[i]);
  (e.currentTarget.querySelectorAll<HTMLElement>('[role=radio]')[i])?.focus();
}
/** só a escolhida entra no Tab (sem nenhuma escolhida, a primeira) */
const tab = (escolhida: boolean, i: number, temEscolhida: boolean) => (escolhida || (!temEscolhida && i === 0) ? 0 : -1);

/** Até 4 opções curtas lado a lado. */
export function Trio<T extends string | number>({ nome, opcoes, valor, aoMudar }: { nome: string; opcoes: [T, string][]; valor: T; aoMudar(v: NoInfer<T>): void }) {
  const valores = opcoes.map(([v]) => v), tem = valores.includes(valor);
  return (
    <div className="lp-trio" role="radiogroup" aria-label={nome} onKeyDown={(e) => comSetas(e, valores, valor, aoMudar)}>
      {opcoes.map(([v, rotulo], i) => (
        <button key={v} type="button" role="radio" aria-checked={v === valor} tabIndex={tab(v === valor, i, tem)} onClick={() => aoMudar(v)}>{rotulo}</button>
      ))}
    </div>
  );
}

/** Lista com a bola de escolha e, à direita, o apoio (nome da música, tempo). */
export function Opcoes<T extends string | number>({ nome, opcoes, valor, aoMudar }:
  { nome: string; opcoes: { valor: T; rotulo: string; apoio?: string }[]; valor: T; aoMudar(v: NoInfer<T>): void }) {
  const valores = opcoes.map((o) => o.valor), tem = valores.includes(valor);
  return (
    <div className="lp-opcoes" role="radiogroup" aria-label={nome} onKeyDown={(e) => comSetas(e, valores, valor, aoMudar)}>
      {opcoes.map((o, i) => (
        <button key={o.valor} type="button" role="radio" aria-checked={o.valor === valor} tabIndex={tab(o.valor === valor, i, tem)} onClick={() => aoMudar(o.valor)}>
          <i className="lp-bola" aria-hidden="true" /><span>{o.rotulo}</span>{o.apoio && <small>{o.apoio}</small>}
        </button>
      ))}
    </div>
  );
}

/** Rótulo à esquerda, valor à direita e a seta. Sem `aoTocar` nem `href`, é só leitura (e fica sem a seta). */
export function Linha({ rotulo, valor, aoTocar, href }: { rotulo: string; valor?: string; aoTocar?: () => void; href?: string }) {
  const dentro: ReactNode = <><span>{rotulo}</span>{valor !== undefined && <b>{valor}</b>}{(href || aoTocar) && <Icone nome="frente" />}</>;
  const classe = `lp-linha${valor === undefined ? ' lp-linha--so' : ''}`;
  if (href) return <Link className={classe} href={href} prefetch={false} onClick={aoTocar}>{dentro}</Link>;
  if (aoTocar) return <button type="button" className={classe} onClick={aoTocar}>{dentro}</button>;
  return <div className={classe}>{dentro}</div>;
}

/** A pílula com o prazo correndo embaixo ("Desfazer a aprovação"). Só desenha: quem conta o prazo e a tira da tela é quem chama. */
export function Arrepende({ rotulo, ms, aoTocar }: { rotulo: string; ms: number; aoTocar: () => void }) {
  return (
    <button type="button" className="lp-arrepende" style={{ ['--ms' as string]: `${ms}ms` }} onClick={aoTocar}><Icone nome="desfaz" />{rotulo}</button>
  );
}
