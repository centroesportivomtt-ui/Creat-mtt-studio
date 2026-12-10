import '../paginas.css';
import Novidades from '@/componentes/Novidades';
import { ATUALIZACOES } from '@/lib/atualizacoes';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Atualizações' };

// Atualizações (redesenho, seção 5.7): em cima, o que a pesquisa da semana instalou (com Desfazer); embaixo, o que mudou
// no próprio editor, uma linha por entrega, recolhida (tocar abre a lista).
export default function Atualizacoes() {
  const [fila, ...entregues] = ATUALIZACOES[0]?.data === 'Próximas' ? ATUALIZACOES : [null, ...ATUALIZACOES];
  return (
    <main className="pagina">
      <div className="pg-cabeca"><h1 className="pg-titulo">Atualizações</h1></div>
      <Novidades />
      <section className="pg-secao" aria-labelledby="c-mudou">
        <h2 className="pg-secao__titulo" id="c-mudou">O que mudou no editor</h2>
        <ul className="lista">
          {entregues.map((a, i) => a && (
            <li key={a.data + a.titulo} data-teste="atualizacao">
              <details className="pg-novidade__det" open={i === 0}>
                <summary className="linha">
                  <span className="linha__texto">
                    <span className="linha__titulo">{a.titulo}</span>
                    <span className="linha__apoio"><span className="pg-contador">{a.data}</span> · {a.itens.length} {a.itens.length === 1 ? 'mudança' : 'mudanças'}</span>
                  </span>
                </summary>
                <div className="pg-novidade__detalhe"><ul>{a.itens.map((t) => <li key={t}>{t}</li>)}</ul></div>
              </details>
            </li>
          ))}
          {fila && (
            <li data-teste="atualizacao">
              <details className="pg-novidade__det">
                <summary className="linha">
                  <span className="linha__texto">
                    <span className="linha__titulo">{fila.titulo}</span>
                    <span className="linha__apoio">Na fila · {fila.itens.length} {fila.itens.length === 1 ? 'item' : 'itens'}</span>
                  </span>
                </summary>
                <div className="pg-novidade__detalhe"><ul>{fila.itens.map((t) => <li key={t}>{t}</li>)}</ul></div>
              </details>
            </li>
          )}
        </ul>
      </section>
    </main>
  );
}
