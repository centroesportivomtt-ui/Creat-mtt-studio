import '../paginas.css';
import { redirect } from 'next/navigation';
import { CircleAlert } from 'lucide-react';
import { configuracaoPronta, temSessao } from '@/lib/sessao';
import FormEntrar from '@/componentes/FormEntrar';
import Iso from '@/componentes/Iso';
import Timecode from '@/componentes/paginas/Timecode';
import { voltaSegura } from '@/lib/volta';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Entrar' };

// Entrar (redesenho, seção 5.4): um bloco centrado na altura, com no máximo 400 px. A logo, o timecode correndo (a única
// ousadia), uma linha do que é o editor e os dois campos. Nada de promessa de prazo que o produto não cumpre.
export default async function Entrar({ searchParams }: { searchParams: Promise<{ volta?: string | string[] }> }) {
  // sessão vencida no meio da conversa: depois da senha, volta para a mesma página (o texto e o áudio estão guardados)
  const volta = voltaSegura((await searchParams)?.volta);
  if (await temSessao()) redirect(volta);
  const conf = configuracaoPronta();
  return (
    <main className="pg-entrar">
      <div className="pg-entrar__bloco">
        <div className="pg-entrar__marca">
          <img className="pg-entrar__logo logo-claro" src="/marca/logo_creatMTT_claro.png" alt="creat.MTT" width={120} height={21} />
          <img className="pg-entrar__logo logo-escuro" src="/marca/logo_creatMTT_escuro.png" alt="creat.MTT" width={120} height={21} />
          <span className="pg-entrar__editor" aria-hidden="true">Editor</span>
        </div>
        <Timecode />
        <h1 className="pg-entrar__frase">Seus vídeos, editados pela equipe creat.MTT.</h1>
        {conf.ok ? (
          <FormEntrar volta={volta} />
        ) : (
          <p className="cartela erro" role="alert">
            <CircleAlert aria-hidden="true" />
            <span className="cartela__frase">O site ainda não foi configurado: falta {conf.falta.join(' e ')}.</span>
          </p>
        )}
        <p className="pg-entrar__assina"><Iso tamanho={22} gato />Pula o óbvio.</p>
      </div>
    </main>
  );
}
