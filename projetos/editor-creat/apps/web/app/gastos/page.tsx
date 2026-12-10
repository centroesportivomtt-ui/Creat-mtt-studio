import '../paginas.css';
import Link from 'next/link';
import { OctagonPause } from 'lucide-react';
import { motorJson } from '@/lib/motor';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Gastos do mês' };

type Linha = { id: string; nome?: string; custo_usd: number; chamadas: number };
type Resumo = {
  mes: string; meses: string[]; total_usd: number; chamadas: number; estimado_usd: number;
  por_tipo: Linha[]; por_projeto: Linha[]; por_dia: { dia: string; custo_usd: number }[];
  ultimas: { quando: string; o_que: string; projeto: string | null; projeto_nome?: string; versao: string | null; modelo: string | null; custo_usd: number; estimado?: boolean }[];
  fora_do_editor: string;
};

const usd = (n: number) => `US$ ${n.toFixed(n < 1 ? 3 : 2).replace('.', ',')}`;
const NOME_MES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const soMes = (m: string) => NOME_MES[Number(m.slice(5, 7)) - 1] ?? m;
const quando = (iso: string) => new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'America/Bahia' });
const maiuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const nomeProjeto = (p: Linha) => (p.id === 'sem projeto' ? 'Autotestes e manutenção' : p.nome || 'Projeto apagado');

function Barras({ itens, teste }: { itens: (Linha & { rotulo: string })[]; teste: string }) {
  const max = Math.max(...itens.map((i) => i.custo_usd), 1e-9);
  return (
    <ul className="pg-barras" data-teste={teste}>
      {itens.map((i) => (
        <li key={i.id}>
          <span className="pg-barras__nome">{i.rotulo}</span>
          <span className="pg-barras__valor">{usd(i.custo_usd)}</span>
          <span className="pg-barras__barra" aria-hidden="true">
            <span style={{ '--largura-barra': `${Math.max(2, (i.custo_usd / max) * 100)}%` } as React.CSSProperties} />
          </span>
        </li>
      ))}
    </ul>
  );
}

// Gastos (redesenho, seção 5.10): o total do mês em uma linha, por projeto (pelo nome, nunca o código) e por tipo de serviço.
// A lista técnica, com o nome do modelo, fica recolhida no fim.
export default async function Gastos({ searchParams }: { searchParams: Promise<{ mes?: string }> }) {
  const { mes } = await searchParams;
  const valido = mes && /^20\d\d-(0[1-9]|1[0-2])$/.test(mes) ? mes : undefined;
  const r = await motorJson<Resumo>(`/v1/gastos${valido ? `?mes=${valido}` : ''}`);
  if (!r.ok) {
    return (
      <main className="pagina">
        <div className="pg-cabeca"><h1 className="pg-titulo">Gastos</h1></div>
        <div className="cartela" role="alert">
          <OctagonPause aria-hidden="true" />
          <p className="cartela__frase">Não deu para abrir os gastos agora.</p>
          <p className="cartela__apoio">{r.erro}.</p>
        </div>
      </main>
    );
  }
  const g = r.dados;
  const projetos = [...g.por_projeto].sort((a, b) => b.custo_usd - a.custo_usd).map((p) => ({ ...p, rotulo: nomeProjeto(p) }));
  const tipos = [...g.por_tipo].sort((a, b) => b.custo_usd - a.custo_usd).slice(0, 5).map((t) => ({ ...t, rotulo: maiuscula(t.nome ?? t.id) }));
  const maior = projetos[0];
  return (
    <main className="pagina">
      <div className="pg-cabeca"><h1 className="pg-titulo">Gastos</h1></div>
      {g.meses.length > 1 && (
        <nav className="segmentos pg-segmentos" aria-label="Mês">
          {g.meses.map((m) => (
            <Link key={m} className="pg-alvo" href={`/gastos?mes=${m}`} aria-current={m === g.mes ? 'page' : undefined}>
              <span className="chip">{soMes(m)}{m.slice(0, 4) !== g.mes.slice(0, 4) ? ` ${m.slice(0, 4)}` : ''}</span>
            </Link>
          ))}
        </nav>
      )}
      <div className="resumo">
        <p className="resumo__numero" data-teste="gastos-total">{usd(g.total_usd)}</p>
        <p className="resumo__apoio">
          em {soMes(g.mes)}{maior && g.chamadas > 0 ? ` · maior gasto: ${maior.rotulo} (${usd(maior.custo_usd)})` : ''}
          {g.estimado_usd > 0 ? ` · ${usd(g.estimado_usd)} estimado (chamada que falhou depois de cobrada)` : ''}
        </p>
      </div>
      {g.chamadas > 0 && (
        <>
          <section className="pg-secao" aria-labelledby="g-proj">
            <h2 className="pg-secao__titulo" id="g-proj">Por projeto</h2>
            <Barras itens={projetos} teste="gastos-projetos" />
          </section>
          <section className="pg-secao" aria-labelledby="g-tipo">
            <h2 className="pg-secao__titulo" id="g-tipo">Por tipo de serviço</h2>
            <Barras itens={tipos} teste="gastos-tipos" />
          </section>
          <details className="pg-recolhido pg-secao">
            <summary>Ver as últimas chamadas ({g.ultimas.length})</summary>
            <ul className="pg-chamadas" data-teste="gastos-ultimas">
              {g.ultimas.map((u, i) => (
                <li key={i}>
                  <p>{maiuscula(g.por_tipo.find((t) => t.id === u.o_que)?.nome ?? u.o_que)}{u.projeto ? ` · ${u.projeto_nome || 'Projeto apagado'}${u.versao ? ` ${u.versao.toUpperCase()}` : ''}` : ''}</p>
                  <b>{usd(u.custo_usd)}{u.estimado ? '*' : ''}</b>
                  <small>{quando(u.quando)}{u.modelo ? ` · ${u.modelo}` : ''}{u.estimado ? ' · estimado' : ''}</small>
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
      {g.fora_do_editor && <p className="pg-nota pg-secao">{g.fora_do_editor}</p>}
    </main>
  );
}
