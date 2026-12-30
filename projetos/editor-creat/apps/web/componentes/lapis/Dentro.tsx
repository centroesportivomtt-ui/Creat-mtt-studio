// A moldura das páginas de dentro (Ferramentas, Filtros e legendas, Trilhas, Caderno, Novidades, Clientes, Gastos, Sistema): o mesmo topo das
// telas do lápis, a mesma letra e as mesmas cores, sem barra embaixo. A página rola inteira; dentro.css veste o que já existe nela.
import Link from 'next/link';
import type { ReactNode } from 'react';
import Icone from './Icone';
import Logo from './Logo';
import './lapis.css';
import './dentro.css';

export default function Dentro({ children }: { children: ReactNode }) {
  return (
    <div className="lp-dentro">
      <header className="lp-dentro__topo">
        <Link className="lp-dentro__volta" href="/projetos" prefetch={false} data-teste="voltar-filmes"><Icone nome="volta" />Filmes</Link>
        <Link className="lp-dentro__logo" href="/projetos" prefetch={false} aria-label="creat.MTT, ir para Filmes" tabIndex={-1}><Logo /></Link>
      </header>
      {children}
    </div>
  );
}
