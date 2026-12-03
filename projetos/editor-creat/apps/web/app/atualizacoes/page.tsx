import Novidades from '@/componentes/Novidades';
import { ATUALIZACOES } from '@/lib/atualizacoes';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Atualizações' };

export default function Atualizacoes() {
  return (
    <main className="pagina caderno">
      <div className="cabeca-pagina">
        <div>
          <p className="sobretitulo">O que mudou no editor</p>
          <h1 className="titulo">Atualizações</h1>
        </div>
      </div>
      <Novidades />
      <h2 className="cartao__titulo" style={{ margin: '24px 0 8px' }}>O que já mudou no editor</h2>
      {ATUALIZACOES.map((a) => (
        <section className="cartao" key={a.data + a.titulo} data-teste="atualizacao">
          <h2 className="cartao__titulo">{a.data} · {a.titulo}</h2>
          <ul style={{ margin: 0, paddingLeft: 20, maxWidth: '70ch' }}>
            {a.itens.map((i) => <li key={i} style={{ margin: '4px 0' }}>{i}</li>)}
          </ul>
        </section>
      ))}
    </main>
  );
}
