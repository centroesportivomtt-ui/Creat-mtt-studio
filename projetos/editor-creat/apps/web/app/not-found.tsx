import './paginas.css';
import Link from 'next/link';
import Fora from '@/componentes/lapis/Fora';

export const metadata = { title: 'Corte perdido' };

// 404 (redesenho, seção 5.3): um bloco só, alinhado à esquerda e centrado na altura. A película com um quadro riscado a
// lápis (o X da mão do montador, parado), a frase e o botão âmbar, juntos, sem meia tela vazia no meio.
export default function NaoEncontrado() {
  return (
    <Fora><main className="pg-perdido">
      <span className="pg-perdido__pelicula" aria-hidden="true">
        <span className="pg-perdido__quadro" />
        <span className="pg-perdido__quadro">
          <svg viewBox="0 0 56 90" preserveAspectRatio="none">
            <path d="M8 14 C 20 34, 34 58, 49 77" />
            <path d="M47 12 C 36 33, 21 55, 10 74" />
          </svg>
        </span>
        <span className="pg-perdido__quadro" />
      </span>
      <h1 className="pg-titulo">Corte perdido</h1>
      <p className="pg-nota">Essa página não existe.</p>
      <Link className="botao botao--vez" href="/projetos">Voltar para Filmes</Link>
    </main></Fora>
  );
}
