import Dentro from '@/componentes/lapis/Dentro';
import { exigirSessao } from '@/lib/sessao';

export const dynamic = 'force-dynamic';

export default async function LayoutClientes({ children }: { children: React.ReactNode }) {
  await exigirSessao('/clientes');
  return (
    <Dentro>
      {children}
    </Dentro>
  );
}
