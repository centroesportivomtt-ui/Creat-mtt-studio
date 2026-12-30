import Dentro from '@/componentes/lapis/Dentro';
import { exigirSessao } from '@/lib/sessao';

export const dynamic = 'force-dynamic';

export default async function LayoutBiblioteca({ children }: { children: React.ReactNode }) {
  await exigirSessao('/biblioteca');
  return (
    <Dentro>
      {children}
    </Dentro>
  );
}
