// Início (redesenho Lápis Vermelho, seção 5.1): cartões de projeto agrupados pelo que pedem do dono.
// "Precisa de você" vem primeiro (padrão Linear Priority), do que espera há mais tempo para o mais recente; depois
// "Editando agora", "Esperando a vez" e "Aprovados" (os 6 últimos). Ordem, selo e frase saem de `estadoDoProjeto`: o mesmo estado do topo e
// da página do projeto. Só o primeiro cartão de "Precisa de você" ganha o botão âmbar (o único da tela).
// Miniatura 9:16 real (a capa da última versão entregue) ou película vazia com o número de vídeos; nunca o monograma.
import Link from 'next/link';
import { Plus } from 'lucide-react';
import Disco from '@/componentes/Disco';
import SeloEstado from '@/componentes/SeloEstado';
import { estadoDoProjeto, type EstadoUnico } from '@/lib/estadoUnico';
import { filmeDaSerie, nomeCliente, quando, seloDoProjeto, type Evento, type Projeto, type ResumoProjeto } from '@/lib/estados';

export type CartaoDados = {
  resumo: ResumoProjeto;
  /** o projeto inteiro, quando o início o buscou (entregue, segurado, em edição ou parado): versões, aprovação, cliente e trabalhos */
  projeto?: Projeto | null;
  /** endereço da capa da última versão entregue, já conferido no motor */
  capa?: string | null;
  /** o último erro e o último sinal do motor, buscados só para quem parece parado */
  eventos?: Evento[];
};

type Item = CartaoDados & { estado: EstadoUnico; tipoSelo: string; cliente: string };

const grupo = (e: EstadoUnico) => (e.chave === 'editando' ? 'editando' : e.chave === 'espera' ? 'espera' : e.chave === 'aprovado' ? 'aprovado'
  : e.incerto ? 'prontos' : 'precisa');

/** "há 2 h" / "desde 05/12": quanto tempo o filme espera o dono */
function espera(iso: string | null): string {
  const q = quando(iso);
  if (!q) return '';
  return q === 'agora' ? 'espera agora' : q.startsWith('há') ? `espera ${q}` : `espera desde ${q}`;
}

function fraseDoCartao(e: EstadoUnico): string {
  if (e.incerto) return 'Filme pronto. Abra para assistir.';      // o detalhe não veio: não diz que falta aprovar
  if (e.chave === 'pronta') return [e.frase, espera(e.desdeISO)].filter(Boolean).join(' · ');
  if (e.chave === 'aprovado') { const q = quando(e.desdeISO); return q ? `${e.frase} · ${q}` : e.frase; }
  return e.recado ?? e.frase;                // esperando ou parado: o que houve e o que fazer, numa frase
}

function rotuloAcao(e: EstadoUnico): string {
  if (e.chave === 'pronta') return 'Assistir ao filme';
  return e.acao?.rotulo ?? 'Abrir';
}

function Miniatura({ it }: { it: Item }) {
  const n = it.resumo.arquivos;
  if (it.capa) {
    return (
      <span className="pg-miniatura" data-chave={it.estado.chave}>
        <img src={it.capa} alt="" width={72} height={128} loading="lazy" decoding="async" />
      </span>
    );
  }
  return (
    <span className="pg-miniatura" data-vazia="" data-chave={it.estado.chave}>
      <span className="pg-miniatura__num"><b>{n}</b>{n === 1 ? 'vídeo' : 'vídeos'}</span>
      {it.estado.chave === 'editando' && it.estado.agente && <Disco agente={it.estado.agente} tamanho={24} vivo={false} />}
    </span>
  );
}

function Cartao({ it, comAcao }: { it: Item; comAcao: boolean }) {
  const href = `/projetos/${it.resumo.id}`;
  const acaoHref = it.estado.acao?.tipo === 'ver-falta' ? '/sistema' : href;
  return (
    <li className="pg-cartao" data-chave={it.estado.chave}>
      <Link className="pg-cartao__link" href={href} data-selo={it.tipoSelo}>
        <Miniatura it={it} />
        <span className="pg-cartao__corpo">
          <span className="pg-cartao__nome">{it.resumo.nome}</span>
          {it.cliente && <span className="pg-cartao__cliente">{it.cliente}</span>}
          <SeloEstado estado={it.estado} teste={it.tipoSelo === 'espera' ? 'selo-espera' : 'selo-projeto'} />
          <span className="pg-cartao__frase">{fraseDoCartao(it.estado)}</span>
        </span>
      </Link>
      {comAcao && (
        <Link className="botao botao--vez pg-cartao__acao" href={acaoHref} data-teste="inicio-acao">{rotuloAcao(it.estado)}</Link>
      )}
    </li>
  );
}

function NovoTile() {
  return (
    <li className="pg-cartao pg-cartao--novo">
      <Link className="pg-novo-tile" href="/projetos/novo"><Plus aria-hidden="true" strokeWidth={1.75} />Novo projeto</Link>
    </li>
  );
}

export default function ListaProjetos({ cartoes, todosAprovados }: { cartoes: CartaoDados[]; todosAprovados: boolean }) {
  const agora = Date.now();
  const itens: Item[] = cartoes.map((c) => {
    const base = c.projeto ?? c.resumo;
    const dados = { ...base, espera: c.resumo.espera ?? null, serie: c.resumo.serie ?? c.projeto?.serie ?? null, aprovado: c.resumo.aprovado ?? null };
    const estado = estadoDoProjeto(dados, c.eventos ?? [], agora);
    const slug = (c.projeto?.dados?.pedido as { cliente?: string } | undefined)?.cliente;
    return { ...c, estado, tipoSelo: seloDoProjeto(dados, estado).tipo, cliente: [slug ? nomeCliente(slug) : '', filmeDaSerie(dados.serie)].filter(Boolean).join(' · ') };
  });
  const t = (iso: string) => Date.parse(iso) || 0;
  const precisa = itens.filter((i) => grupo(i.estado) === 'precisa').sort((a, b) => t(a.resumo.atualizado) - t(b.resumo.atualizado));
  const editando = itens.filter((i) => grupo(i.estado) === 'editando').sort((a, b) => t(b.resumo.atualizado) - t(a.resumo.atualizado));
  const esperando = itens.filter((i) => grupo(i.estado) === 'espera').sort((a, b) => (a.resumo.serie?.n ?? 0) - (b.resumo.serie?.n ?? 0) || t(a.resumo.atualizado) - t(b.resumo.atualizado));
  const prontos = itens.filter((i) => grupo(i.estado) === 'prontos').sort((a, b) => t(b.resumo.atualizado) - t(a.resumo.atualizado));
  const aprovados = itens.filter((i) => grupo(i.estado) === 'aprovado').sort((a, b) => t(b.resumo.atualizado) - t(a.resumo.atualizado));
  const aprovadosNaTela = todosAprovados ? aprovados : aprovados.slice(0, 6);
  const secoes = [
    { id: 'precisa', titulo: 'Precisa de você', itens: precisa },
    { id: 'editando', titulo: 'Editando agora', itens: editando },
    { id: 'espera', titulo: 'Esperando a vez', itens: esperando },
    { id: 'prontos', titulo: 'Filmes prontos', itens: prontos },
    { id: 'aprovados', titulo: 'Aprovados', itens: aprovadosNaTela },
  ].filter((s) => s.itens.length);
  return (
    <>
      {secoes.map((s, i) => (
        <section className="pg-secao" key={s.id} aria-labelledby={`inicio-${s.id}`} data-teste={`inicio-${s.id}`}>
          <h2 className="pg-secao__titulo" id={`inicio-${s.id}`}>
            {s.titulo}<span className="pg-contador">{s.id === 'aprovados' ? aprovados.length : s.itens.length}</span>
          </h2>
          <ul className="pg-cartoes" data-teste={i === 0 ? 'lista-projetos' : undefined}>
            {i === 0 && <NovoTile />}
            {s.itens.map((it, j) => <Cartao key={it.resumo.id} it={it} comAcao={s.id === 'precisa' && j === 0} />)}
          </ul>
          {s.id === 'aprovados' && aprovados.length > 6 && !todosAprovados && (
            <Link className="pg-mais" href="/projetos?aprovados=todos#inicio-aprovados">Ver todos ({aprovados.length})</Link>
          )}
        </section>
      ))}
    </>
  );
}
