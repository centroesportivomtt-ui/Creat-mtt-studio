import { notFound } from 'next/navigation';
import Projeto from '@/componentes/Projeto';
import TentarDeNovo from '@/componentes/TentarDeNovo';
import ChaveTela from '@/componentes/nova/ChaveTela';
import ProjetoNovo from '@/componentes/nova/ProjetoNovo';
import { ProjetoLapis, SemResposta } from '@/componentes/lapis/Porta';
import '@/componentes/projeto/projeto.css';
import { motorJson } from '@/lib/motor';
import { USUARIOS, exigirSessao, temSessao, usuarioAtual } from '@/lib/sessao';
import { escolherTela, janelaDaTela, type Busca } from '@/lib/telaServidor';
import type { Projeto as TProjeto } from '@/lib/estados';

export const dynamic = 'force-dynamic';

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!(await temSessao())) return { title: 'Projeto' };        // sem senha, nem o nome do projeto vai no título
  const r = /^p_[a-z0-9]{4,40}$/.test(id) ? await motorJson<TProjeto>(`/v1/projetos/${id}`) : null;
  return { title: r?.ok ? r.dados.nome : 'Projeto' };
}

export const generateViewport = ({ searchParams }: { searchParams: Busca }) => janelaDaTela(searchParams);

export default async function PaginaProjeto({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Busca }) {
  const { id } = await params;
  // a chave da tela (?tela=lapis|nova|atual|envio) atravessa a senha: sem ela, quem abre o link sem sessão cairia em outra tela
  const { pedida, tela, chave } = await escolherTela(searchParams);
  await exigirSessao(/^p_[a-z0-9]{4,40}$/.test(id) ? `/projetos/${id}${chave}` : '/projetos');
  if (!/^p_[a-z0-9]{4,40}$/.test(id)) notFound();
  const r = await motorJson<TProjeto>(`/v1/projetos/${id}`);
  if (!r.ok) {
    if (r.status === 404) notFound();
    if (tela === 'lapis') return <>{pedida && <ChaveTela valor={pedida} />}<SemResposta /></>;
    return (
      <main className="pagina">
        <p className="erro" role="alert">Não deu para abrir o projeto: {r.erro}.</p>
        <TentarDeNovo />
      </main>
    );
  }
  const parteMB = Math.min(512, Math.max(5, Number(process.env.EDITOR_ENVIO_PARTE_MB) || 64));
  const u = await usuarioAtual();
  // 16/12: a tela nova ("Contagem conferida") entra atrás de uma chave: ?tela=nova liga (e grava a preferência no aparelho),
  // ?tela=atual desliga. Sem chave, a tela atual de sempre. A tela nova não desenha o envio (projeto recebendo vídeos e
  // pedido): nesse estado, mesmo com a chave, abre a tela atual. ?tela=envio abre a tela atual sem mexer na preferência.
  if (tela === 'envio') return <Projeto inicial={r.dados} parteMB={parteMB} usuario={u ? USUARIOS[u] : undefined} />;
  // 23/12: as telas do lápis (?tela=lapis) cobrem o projeto inteiro, do envio à aprovação
  if (tela === 'lapis') return <>{pedida && <ChaveTela valor={pedida} />}<ProjetoLapis inicial={r.dados} parteMB={parteMB} usuario={u ? USUARIOS[u] : undefined} /></>;
  // 18/12 (dono: "já deveria estar no ar com layout novo"): a tela nova é o padrão; ?tela=atual (cookie ec_tela=atual) volta à antiga
  // envio fechado sem pedido ('lendo'): só o dono destrava, e o campo do pedido mora na tela do envio
  const temPedido = Boolean(r.dados.dados?.pedido?.texto);
  const recebendo = (r.dados.estado === 'recebendo' && !(r.dados.dados?.envio_fechado && temPedido)) || (r.dados.estado === 'lendo' && !temPedido);
  if (tela === 'nova' && !recebendo) {
    return <>{pedida && <ChaveTela valor="nova" />}<ProjetoNovo inicial={r.dados} usuario={u ? USUARIOS[u] : undefined} /></>;
  }
  return <>{pedida && <ChaveTela valor={pedida} />}<Projeto inicial={r.dados} parteMB={parteMB} usuario={u ? USUARIOS[u] : undefined} /></>;
}
