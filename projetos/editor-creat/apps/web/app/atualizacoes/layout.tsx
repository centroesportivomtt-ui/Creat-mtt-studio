import Topo from '@/componentes/Topo';
import { exigirSessao } from '@/lib/sessao';

export const dynamic = 'force-dynamic';

export default async function LayoutAtualizacoes({ children }: { children: React.ReactNode }) {
  await exigirSessao('/atualizacoes');
  return (
    <>
      <Topo />
      {children}
    </>
  );
}
