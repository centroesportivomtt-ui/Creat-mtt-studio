'use client';
// Atualizações (redesenho, seção 5.7): a pesquisa semanal que o próprio editor faz. Regra de edição nova entra sozinha na
// direção (com Desfazer no menu "…"); modelo novo que a conta alcança vai para o cérebro; o resto fica "para construir".
// Cada novidade é uma linha com o GANHO numa frase; tocar abre o que é, o custo e a fonte. Agrupadas por semana.
import { CircleAlert, Undo2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import MenuMais from '@/componentes/MenuMais';

type Item = { titulo: string; categoria: string; o_que_e: string; ganho: string; custo: string; fonte: string; data: string;
  aplicacao: 'regra' | 'modelo' | 'construir'; instalado: string | null };
type Estado = { quando?: string; modelo?: string; custo_usd?: number; novidades?: Item[]; ligada: boolean };

const DIA = 86_400_000;
/** aceita "2026-12-09", "09/12/2026" e ISO completo */
function quandoMs(d: string): number | null {
  const iso = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (iso) return Date.UTC(+iso[1], +iso[2] - 1, +iso[3]);
  const br = /^(\d{2})\/(\d{2})\/(\d{4})/.exec(d);
  if (br) return Date.UTC(+br[3], +br[2] - 1, +br[1]);
  return null;
}
const ddmm = (d: string) => { const t = quandoMs(d); return t === null ? d : new Date(t).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', timeZone: 'UTC' }); };
/** a primeira frase do ganho, sem o rótulo "Ganho:" e sem ponto duplo */
const frase = (t: string) => {
  const limpo = t.replace(/^\s*ganho\s*:\s*/i, '').replace(/\.{2,}/g, '.').trim();
  const um = /^(.+?[.!?])(\s|$)/.exec(limpo)?.[1] ?? limpo;
  return um.charAt(0).toUpperCase() + um.slice(1);
};
const limpo = (t: string) => t.replace(/\.{2,}/g, '.').trim().replace(/([^.!?])$/, '$1.');
const rotulo = (i: Item) => i.aplicacao === 'regra' ? (i.instalado ? 'Instalada na direção' : 'Regra que já existia')
  : i.aplicacao === 'modelo' ? (i.instalado ? 'Modelo instalado no cérebro' : 'Modelo ainda não liberado na conta') : 'Para construir';

export default function Novidades() {
  const [e, setE] = useState<Estado | null>(null);
  const [msg, setMsg] = useState('');
  const [falhou, setFalhou] = useState(false);
  const [aberta, setAberta] = useState<string | null>(null);
  const [desfeitas, setDesfeitas] = useState<string[]>([]);
  const ler = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/atualizacoes', { cache: 'no-store' });
      if (r.status === 401) { window.location.assign('/entrar?volta=/atualizacoes'); return; }
      if (r.ok) { setE(await r.json()); setFalhou(false); } else setFalhou(true);
    } catch { setFalhou(true); }
  }, []);
  useEffect(() => { void ler(); }, [ler]);

  async function buscar() {
    setMsg('Pesquisando agora. Leva uns minutos: volte daqui a pouco.');
    await fetch('/api/motor/v1/atualizacoes/buscar', { method: 'POST' }).catch(() => setMsg('Sem conexão. Tente de novo.'));
  }
  async function desfazer(id: string) {
    const r = await fetch(`/api/motor/v1/atualizacoes/${id}/desfazer`, { method: 'POST' }).catch(() => null);
    if (r?.ok) setDesfeitas((d) => [...d, id]);
    setMsg(r?.ok ? 'Regra desfeita: a equipe não usa mais.' : 'Essa regra já não existe.');
  }

  const agora = Date.now();
  const itens = e?.novidades ?? [];
  const idade = (i: Item) => { const t = quandoMs(i.data); return t === null ? Infinity : agora - t; };
  const instaladasSemana = itens.filter((i) => i.instalado && !desfeitas.includes(i.instalado) && idade(i) < 7 * DIA).length;
  const grupos = [
    { id: 'esta', titulo: 'Esta semana', itens: itens.filter((i) => idade(i) < 7 * DIA) },
    { id: 'passada', titulo: 'Semana passada', itens: itens.filter((i) => idade(i) >= 7 * DIA && idade(i) < 14 * DIA) },
  ].filter((g) => g.itens.length);
  const anteriores = itens.filter((i) => idade(i) >= 14 * DIA);
  const ultima = e?.quando ? new Date(e.quando).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' }) : null;

  const linha = (i: Item) => {
    const k = i.titulo + i.data;
    const abre = aberta === k;
    const podeDesfazer = i.aplicacao === 'regra' && i.instalado && !desfeitas.includes(i.instalado);
    return (
      <li key={k} className="pg-novidade" data-aplicacao={i.aplicacao}>
        <button type="button" className="pg-novidade__corpo" aria-expanded={abre} onClick={() => setAberta(abre ? null : k)}>
          <span className="pg-novidade__ganho">{frase(i.ganho || i.o_que_e || i.titulo)}</span>
          <span className="pg-novidade__meta">
            <span className="pg-contador">{ddmm(i.data)}</span>
            <span className="pg-novidade__rotulo">{i.instalado && desfeitas.includes(i.instalado) ? 'Desfeita' : rotulo(i)}</span>
          </span>
        </button>
        {podeDesfazer ? (
          <MenuMais rotulo={`Ações: ${i.titulo.slice(0, 40)}`} itens={[{
            rotulo: 'Desfazer', icone: <Undo2 />, destrutivo: true, confirmar: 'Desfazer esta regra? A equipe para de usar.',
            aoTocar: () => void desfazer(i.instalado as string), teste: 'novidade-desfazer',
          }]} />
        ) : <span />}
        {abre && (
          <div className="pg-novidade__detalhe">
            <p><b>{i.titulo}</b>{i.categoria ? ` · ${i.categoria}` : ''}</p>
            {i.o_que_e && <p><b>O que muda:</b> {limpo(i.o_que_e)}</p>}
            {i.custo && <p><b>Custo:</b> {limpo(i.custo)}</p>}
            {i.fonte && <p><a className="pg-pedido__link" href={i.fonte} target="_blank" rel="noreferrer noopener">Ver a fonte</a></p>}
          </div>
        )}
      </li>
    );
  };

  return (
    <section aria-labelledby="c-novidades" data-teste="novidades">
      <div className="resumo pg-resumo">
        <h2 className="resumo__frase" id="c-novidades">
          {!e && !falhou ? 'Conferindo…' : instaladasSemana ? `${instaladasSemana} ${instaladasSemana === 1 ? 'novidade instalada' : 'novidades instaladas'} esta semana` : 'Nenhuma novidade instalada esta semana'}
        </h2>
        <p className="resumo__apoio">
          Toda semana a equipe pesquisa o que saiu de novo para editar melhor.
          {ultima ? ` Última pesquisa: ${ultima}.` : e ? ' A primeira pesquisa roda logo depois da atualização.' : ''}
        </p>
      </div>
      {falhou && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />Não deu para ler as novidades agora.</p>}
      {grupos.map((g) => (
        <div className="pg-secao" key={g.id}>
          <h3 className="pg-secao__titulo">{g.titulo}<span className="pg-contador">{g.itens.length}</span></h3>
          <ul className="lista">{g.itens.map(linha)}</ul>
        </div>
      ))}
      {anteriores.length > 0 && (
        <details className="pg-recolhido pg-secao">
          <summary>Ver anteriores ({anteriores.length})</summary>
          <ul className="lista">{anteriores.map(linha)}</ul>
        </details>
      )}
      <div className="pg-secao">
        <div className="pg-acoes">
          <button type="button" className="botao botao--sec" onClick={() => void buscar()} data-teste="novidades-buscar">Pesquisar agora</button>
        </div>
        {msg && <p className="pg-nota" role="status">{msg}</p>}
      </div>
    </section>
  );
}
