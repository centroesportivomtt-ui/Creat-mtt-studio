import '../paginas.css';
import Biblioteca from '@/componentes/Biblioteca';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Trilhas e efeitos' };

// Trilhas e efeitos (redesenho, seção 5.9). Só toca no filme o que tiver licença registrada para vídeo de cliente e anúncio.
export default function PaginaBiblioteca() {
  return (
    <main className="pagina">
      <div className="pg-cabeca"><h1 className="pg-titulo">Trilhas e efeitos</h1></div>
      <Biblioteca />
    </main>
  );
}
