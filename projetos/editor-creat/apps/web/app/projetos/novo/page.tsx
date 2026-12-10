import '../../paginas.css';
import NovoProjeto from '@/componentes/NovoProjeto';
import { exigirSessao } from '@/lib/sessao';

export const metadata = { title: 'Novo projeto' };

export const dynamic = 'force-dynamic';

export default async function Novo() {
  await exigirSessao('/projetos/novo');
  return (
    <main className="pagina">
      <div className="pg-cabeca">
        <h1 className="pg-titulo">Novo projeto</h1>
      </div>
      <NovoProjeto />
    </main>
  );
}
