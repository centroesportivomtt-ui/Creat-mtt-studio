import Dentro from '@/componentes/lapis/Dentro';
import { exigirSessao } from '@/lib/sessao';

export const dynamic = 'force-dynamic';

export default async function Layout({ children }: { children: React.ReactNode }) {
  await exigirSessao('/ferramentas');
  return (
    <Dentro>
      {children}
    </Dentro>
  );
}
