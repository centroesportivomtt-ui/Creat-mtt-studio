import '../paginas.css';
import Ferramentas from '@/componentes/nova/Ferramentas';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Ferramentas da equipe' };

// Ferramentas da equipe (especificação 3.8): roteador, gasto do mês e a fila de pedidos para as plataformas do dono.
export default function PaginaFerramentas() {
  return <Ferramentas />;
}
