import '../paginas.css';
import AjustesSistema from '@/componentes/paginas/AjustesSistema';
import { USUARIOS, usuarioAtual } from '@/lib/sessao';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Sistema' };

// Sistema (redesenho, seção 5.5): a resposta numa linha ("Tudo certo" ou o que parou) e os ajustes em lista; cada um abre
// a sua gaveta. O ponto de saúde do topo leva para cá.
export default async function Sistema() {
  const u = await usuarioAtual();
  return (
    <main className="pagina">
      <div className="pg-cabeca">
        <h1 className="pg-titulo">Sistema</h1>
      </div>
      <AjustesSistema usuario={u ? USUARIOS[u] : undefined} />
    </main>
  );
}
