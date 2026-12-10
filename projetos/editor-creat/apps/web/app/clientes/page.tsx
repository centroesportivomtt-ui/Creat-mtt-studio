import '../paginas.css';
import Marcas, { type ListaMarcas } from '@/componentes/Marcas';
import PedidosCliente from '@/componentes/PedidosCliente';
import { motorJson } from '@/lib/motor';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Clientes' };

// Clientes (redesenho, seção 5.8): a resposta numa linha, uma linha por cliente (abre a gaveta com a logo, o mascote e o
// estado) e, embaixo, o que os clientes responderam pelos links de aprovação.
export default async function Clientes() {
  const r = await motorJson<ListaMarcas>('/v1/marcas');
  const n = r.ok ? new Set([...r.dados.marcas.map((m) => m.slug), ...r.dados.fixos]).size : 0;
  const comLogo = r.ok ? r.dados.marcas.filter((m) => m.logo).length : 0;
  return (
    <main className="pagina">
      <div className="pg-cabeca"><h1 className="pg-titulo">Clientes</h1></div>
      {r.ok && (
        <div className="resumo pg-resumo" data-teste="clientes-resumo">
          <p className="resumo__frase">{n} {n === 1 ? 'cliente' : 'clientes'} · {comLogo} com logo</p>
          <p className="resumo__apoio">Com a logo aqui, o fim de cada filme do cliente assina com ela sozinho.</p>
        </div>
      )}
      <section aria-labelledby="c-marcas" id="marcas">
        <h2 className="so-leitor" id="c-marcas">Marcas</h2>
        <Marcas />
      </section>
      <section className="pg-secao" aria-labelledby="c-clientes" id="clientes">
        <h2 className="pg-secao__titulo" id="c-clientes">O que os clientes responderam</h2>
        <PedidosCliente />
      </section>
    </main>
  );
}
