import '../paginas.css';
import Acervo from '@/componentes/nova/Acervo';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Filtros e legendas' };

// Acervo da tela nova (especificação 3.7). A página /biblioteca continua como está até o dono aprovar a tela nova.
export default function PaginaAcervo() {
  return <Acervo />;
}
