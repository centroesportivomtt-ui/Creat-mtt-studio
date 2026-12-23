import '../../paginas.css';
import NovoProjeto from '@/componentes/NovoProjeto';
import ChaveTela from '@/componentes/nova/ChaveTela';
import { Pedir } from '@/componentes/lapis/Porta';
import { USUARIOS, exigirSessao, usuarioAtual } from '@/lib/sessao';
import { escolherTela, janelaDaTela, type Busca } from '@/lib/telaServidor';

export const metadata = { title: 'Novo projeto' };

export const dynamic = 'force-dynamic';

export const generateViewport = ({ searchParams }: { searchParams: Busca }) => janelaDaTela(searchParams);

export default async function Novo({ searchParams }: { searchParams: Busca }) {
  const { pedida, tela, chave } = await escolherTela(searchParams);
  await exigirSessao(`/projetos/novo${chave}`);
  if (tela === 'lapis') {
    const parteMB = Math.min(512, Math.max(5, Number(process.env.EDITOR_ENVIO_PARTE_MB) || 64));
    const u = await usuarioAtual();
    return <>{pedida && <ChaveTela valor={pedida} />}<Pedir parteMB={parteMB} usuario={u ? USUARIOS[u] : undefined} /></>;
  }
  return (
    <main className="pagina">
      {pedida && <ChaveTela valor={pedida} />}
      <div className="pg-cabeca">
        <h1 className="pg-titulo">Novo projeto</h1>
      </div>
      <NovoProjeto />
    </main>
  );
}
