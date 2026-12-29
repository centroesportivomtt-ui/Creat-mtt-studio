import '../paginas.css';
import Link from 'next/link';
import { OctagonPause } from 'lucide-react';
import ListaProjetos, { type CartaoDados } from '@/componentes/ListaProjetos';
import { motor, motorJson } from '@/lib/motor';
import { USUARIOS, exigirSessao, usuarioAtual } from '@/lib/sessao';
import type { Evento, Projeto, ResumoProjeto } from '@/lib/estados';
import { caminhoDoFio, noPrazo, quemAbrir, resumoDoFio, UM_MS } from '@/lib/inicio';
import AtualizaLista from '@/componentes/AtualizaLista';
import { AvisaAoAbrir, Filmes } from '@/componentes/lapis/Porta';
import ChaveTela from '@/componentes/nova/ChaveTela';
import { trabalhoAtivo } from '@/lib/estadoUnico';
import { escolherTela, janelaDaTela, type Busca } from '@/lib/telaServidor';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Projetos' };

// O resumo da lista não traz versões, aprovação, vídeos lidos nem trabalhos do motor: o início abre os projetos para o cartão dizer
// a verdade (pronto x aprovado, "lendo 13 de 23", parado x na fila) e confere a capa. Cotas, prazo e ordem moram em lib/inicio.ts.
const capasVistas = new Map<string, string>();       // capa que já foi conferida não é perguntada de novo a cada releitura
async function capaDe(pid: string, projeto: Projeto): Promise<string | null> {
  const v = [...(projeto.versoes ?? [])].reverse().find((x) => x.estado === 'entregue');
  if (!v) return null;
  const chave = `saidas/${pid}/${v.id}/capa.jpg`;
  const vista = capasVistas.get(chave);
  if (vista) return vista;
  try {
    // HEAD: só confere que a capa existe (o motor responde HEAD nos arquivos); sem corpo, sem esperar download
    const r = await motor(`/v1/arquivos/${chave}`, { method: 'HEAD', signal: AbortSignal.timeout(1500) });
    if (!r.ok) return null;
    if (capasVistas.size > 500) capasVistas.clear();
    capasVistas.set(chave, `/api/motor/v1/arquivos/${chave}`);
    return `/api/motor/v1/arquivos/${chave}`;
  } catch { return null; }
}

async function fioCurto(pid: string): Promise<Evento[]> {
  try {
    const r = await motor(caminhoDoFio(pid), { signal: AbortSignal.timeout(UM_MS) });
    return r.ok ? resumoDoFio(await r.text()) : [];
  } catch { return []; }
}

async function detalhar(lista: ResumoProjeto[]): Promise<CartaoDados[]> {
  const abertos = await noPrazo(quemAbrir(lista), async (pid): Promise<Omit<CartaoDados, 'resumo'>> => {
    const r = await motorJson<Projeto>(`/v1/projetos/${pid}`, { signal: AbortSignal.timeout(UM_MS) });
    if (!r.ok) throw new Error(r.erro);
    const p = r.dados;
    // só quem parou com erro, ou está em edição sem trabalho nenhum na fila, paga a leitura do fio (o último erro e o último sinal)
    const precisaFio = !['recebendo', 'entregue', 'reprovado_qa', 'parado', 'esperando'].includes(p.estado) && !trabalhoAtivo(p.jobs);
    const [capa, eventos] = await Promise.all([capaDe(pid, p), precisaFio ? fioCurto(pid) : []]);
    return { projeto: p, capa, eventos };
  });
  return lista.map((resumo) => ({ resumo, ...abertos.get(resumo.id) }));
}

export const generateViewport = ({ searchParams }: { searchParams: Busca }) => janelaDaTela(searchParams);

export default async function Projetos({ searchParams }: { searchParams: Busca }) {
  const { pedida, tela, chave } = await escolherTela(searchParams);
  await exigirSessao(`/projetos${chave}`);
  const usuario = (await usuarioAtual()) ?? 'marcos';
  const busca = await searchParams;
  const apagado = busca.apagado === '1';   // volta do "Apagar projeto"
  const guardados = busca.guardados === '1' && tela === 'lapis';      // os que ele tirou da lista
  const r = await motorJson<ResumoProjeto[]>(`/v1/projetos?limite=100&usuario=${usuario}${guardados ? '&guardados=1' : ''}`, { signal: AbortSignal.timeout(8000) });
  const andando = r.ok && r.dados.some((p) => !['recebendo', 'entregue', 'reprovado_qa', 'parado', 'erro'].includes(p.estado));
  const lista = r.ok ? r.dados : [];
  const cartoes = r.ok ? await detalhar(lista) : [];
  const relendo = <AtualizaLista aCada={!r.ok ? 20 : andando ? 30 : 0} />;
  if (tela === 'lapis') {
    // 23/12: a releitura mora aqui (a tela não precisa cuidar disso); com o editor fora do ar, a tela recebe `erro` e nenhum cartão
    return (
      <>
        {pedida && <ChaveTela valor={pedida} />}
        {relendo}
        {apagado && <AvisaAoAbrir texto="Filme apagado" tirar="apagado" />}
        {busca.guardado === '1' && <AvisaAoAbrir texto="Guardado. Está em Ajustes, Filmes guardados." tirar="guardado" />}
        <Filmes key={guardados ? 'guardados' : 'lista'} guardados={guardados} cartoes={cartoes} erro={r.ok ? undefined : r.erro} usuario={USUARIOS[usuario]} lidoEm={Date.now()} />
      </>
    );
  }
  return (
    <main className="pagina">
      {pedida && <ChaveTela valor={pedida} />}
      {relendo}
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
          <p className="cartela__apoio">{r.erro}. A página tenta de novo sozinha.</p>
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
