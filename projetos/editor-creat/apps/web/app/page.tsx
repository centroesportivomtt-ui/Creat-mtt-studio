import { redirect } from 'next/navigation';
import { temSessao } from '@/lib/sessao';
import { escolherTela, type Busca } from '@/lib/telaServidor';

export const dynamic = 'force-dynamic';

// a chave da tela (?tela=lapis) no endereço curto do editor continua valendo depois do desvio e da senha
export default async function Inicio({ searchParams }: { searchParams: Busca }) {
  const { chave } = await escolherTela(searchParams);
  redirect((await temSessao()) ? `/projetos${chave}` : chave ? `/entrar?volta=${encodeURIComponent(`/projetos${chave}`)}` : '/entrar');
}
