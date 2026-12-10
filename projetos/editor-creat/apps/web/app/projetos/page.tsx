import '../paginas.css';
import Link from 'next/link';
import { OctagonPause } from 'lucide-react';
import ListaProjetos, { type CartaoDados } from '@/componentes/ListaProjetos';
import { motor, motorJson } from '@/lib/motor';
import { exigirSessao, usuarioAtual } from '@/lib/sessao';
import type { Projeto, ResumoProjeto } from '@/lib/estados';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Projetos' };

// O resumo da lista não traz versões nem aprovação: para quem tem versão (entregue ou segurado), o início busca o projeto
// inteiro e confere a capa no motor, para o cartão dizer a verdade (pronta x aprovada) e mostrar o quadro real.
const COM_VERSAO = new Set(['entregue', 'reprovado_qa']);
const MAX_DETALHE = 24;

async function capaDe(pid: string, projeto: Projeto): Promise<string | null> {
  const v = [...(projeto.versoes ?? [])].reverse().find((x) => x.estado === 'entregue');
  if (!v) return null;
  const chave = `saidas/${pid}/${v.id}/capa.jpg`;
  try {
    // HEAD: só confere que a capa existe (o motor responde HEAD nos arquivos); sem corpo, sem esperar download
    const r = await motor(`/v1/arquivos/${chave}`, { method: 'HEAD', signal: AbortSignal.timeout(4000) });
    return r.ok ? `/api/motor/v1/arquivos/${chave}` : null;
  } catch { return null; }
}

async function detalhar(lista: ResumoProjeto[]): Promise<CartaoDados[]> {
  const alvo = new Set(lista.filter((p) => COM_VERSAO.has(p.estado)).slice(0, MAX_DETALHE).map((p) => p.id));
  return Promise.all(lista.map(async (resumo): Promise<CartaoDados> => {
    if (!alvo.has(resumo.id)) return { resumo };
    const r = await motorJson<Projeto>(`/v1/projetos/${resumo.id}`);
    if (!r.ok) return { resumo };
    return { resumo, projeto: r.dados, capa: await capaDe(resumo.id, r.dados) };
  }));
}

export default async function Projetos({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  await exigirSessao('/projetos');
  const usuario = (await usuarioAtual()) ?? 'marcos';
  const busca = await searchParams;
  const apagado = busca.apagado === '1';   // volta do "Apagar projeto"
  const r = await motorJson<ResumoProjeto[]>(`/v1/projetos?limite=100&usuario=${usuario}`);
  const lista = r.ok ? r.dados : [];
  const cartoes = r.ok ? await detalhar(lista) : [];
  return (
    <main className="pagina">
      <div className="pg-cabeca">
        <h1 className="pg-titulo">Projetos</h1>
        {lista.length > 0 && <span className="pg-contador" data-teste="projetos-resumo">{lista.length} {lista.length === 1 ? 'projeto' : 'projetos'}</span>}
      </div>
      {apagado && (
        <p className="pg-nota" role="status" data-teste="projeto-apagado">Projeto apagado. Os arquivos somem do servidor em alguns minutos.</p>
      )}
      {!r.ok ? (
        <div className="cartela" role="alert">
          <OctagonPause aria-hidden="true" />
          <p className="cartela__frase">A equipe não respondeu agora.</p>
          <p className="cartela__apoio">{r.erro}. A página tenta de novo quando você voltar.</p>
        </div>
      ) : lista.length === 0 ? (
        <div className="pg-vazio" data-teste="lista-vazia">
          <span className="pg-vazio__pelicula" aria-hidden="true"><span /><span /><span /></span>
          <p className="pg-vazio__frase">Nenhum projeto ainda.</p>
          <Link className="botao botao--vez" href="/projetos/novo">Criar o primeiro</Link>
        </div>
      ) : (
        <ListaProjetos cartoes={cartoes} todosAprovados={busca.aprovados === 'todos'} />
      )}
    </main>
  );
}
