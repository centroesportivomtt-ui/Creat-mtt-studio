import '../paginas.css';
import { redirect } from 'next/navigation';
import { CircleAlert } from 'lucide-react';
import { configuracaoPronta, temSessao } from '@/lib/sessao';
import FormEntrar from '@/componentes/FormEntrar';
import Cartaz from '@/componentes/lapis/Cartaz';
import Fora, { LogoFora } from '@/componentes/lapis/Fora';
import { voltaSegura } from '@/lib/volta';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Entrar' };

// Entrar: a logo, o cartaz da casa e os dois campos, na mesma letra e nas mesmas cores das telas de dentro.
export default async function Entrar({ searchParams }: { searchParams: Promise<{ volta?: string | string[] }> }) {
  // sessão vencida no meio da conversa: depois da senha, volta para a mesma página (o texto e o áudio estão guardados)
  const volta = voltaSegura((await searchParams)?.volta);
  if (await temSessao()) redirect(volta);
  const conf = configuracaoPronta();
  return (
    <Fora><main className="pg-entrar">
      <div className="pg-entrar__bloco">
        <LogoFora />
        <Cartaz />
        {conf.ok ? (
          <FormEntrar volta={volta} />
        ) : (
          <p className="cartela erro" role="alert">
            <CircleAlert aria-hidden="true" />
            <span className="cartela__frase">O site ainda não foi configurado: falta {conf.falta.join(' e ')}.</span>
          </p>
        )}
      </div>
    </main></Fora>
  );
}
