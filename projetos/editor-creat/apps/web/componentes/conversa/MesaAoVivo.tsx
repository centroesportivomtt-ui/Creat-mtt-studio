'use client';
// Mesa ao vivo (onda 2): a linha do tempo do filme na tela do projeto, no lugar do antigo "Diário da ilha" (12 linhas
// escondidas). Responde, sem rolar: quem está trabalhando agora, fazendo o quê, há quanto tempo, quanto já custou e o
// que cada um achou. É a MESMA linha do tempo do fio da conversa (lib/fio.ts, um SSE só): aqui aparece só a mesa; no
// fio, a mesa e a conversa intercaladas. Assistir é de graça: nada aqui chama o Claude.
import { useCallback, useEffect, useState } from 'react';
import { usd } from '@/lib/conversa';
import { agenteDoPasso, quem, rotuloEtapa, rotuloPasso } from '@/lib/equipe';
import { blocosDaMesa, type Fio, type LinhaMesa, type PassoMesa, type Progresso } from '@/lib/fio';
import GrupoMesa from './GrupoMesa';
import { BlocoLeitura, gruposPorEtapa, LinhaRecolhida } from './Rodada';
import type { Bloco } from '@/lib/fio';
import type { ReactNode } from 'react';

type Rodada = Extract<Bloco, { k: 'rodada' }>;
const CAUSA: Record<string, [string, string]> = {
  reprovou: ['segurada pela conferência', 'seguradas pela conferência'],
  erro: ['parou com erro', 'pararam com erro'],
  parou: ['interrompida', 'interrompidas'],
  entregue: ['entregue antes', 'entregues antes'],
  feito: ['feita antes', 'feitas antes'],
};
/** As rodadas antigas numa linha só: "30 tentativas antes · 16 pararam com erro, 14 seguradas". Cada causa é um número;
 *  o detalhe de cada rodada continua dentro, recolhido. */
function Tentativas({ antigas, grupo }: { antigas: Rodada[]; grupo: (g: { id: number; linhas: LinhaMesa[] }) => ReactNode }) {
  const porCausa = new Map<string, number>();
  for (const b of antigas) porCausa.set(b.resultado, (porCausa.get(b.resultado) ?? 0) + 1);
  const partes = [...porCausa.entries()].sort((a, b) => b[1] - a[1])
    .map(([c, n]) => `${n} ${(CAUSA[c] ?? [c, c])[n === 1 ? 0 : 1]}`);
  return (
    <li className="mesa-rodada pj-tentativas" data-teste="mesa-tentativas">
      <details>
        <summary className="mesa-rodada__resumo pj-tentativas__resumo">
          <span className="pj-tentativas__n">{antigas.length}</span>
          <span className="pj-tentativas__texto">
            <b>{antigas.length === 1 ? 'rodada antes desta' : 'rodadas antes desta'}</b>
            <span>{partes.join(' · ')}</span>
          </span>
          <span className="mesa-rodada__ver" aria-hidden="true">ver</span>
        </summary>
        <ol className="mesa-rodada__lista">
          {antigas.map((b) => (
            <LinhaRecolhida key={`b${b.i}`} b={b} teste="mesa-rodada">
              {() => <ol className="mesa-rodada__lista">{gruposPorEtapa(b.linhas).map(grupo)}</ol>}
            </LinhaRecolhida>
          ))}
        </ol>
      </details>
    </li>
  );
}
import { Avatar, Avatares, decorrido, useAgora } from './Pecas';

const CHAVE_BASTIDORES = 'editor:bastidores';
const EVENTO = 'editor:bastidores';

/** Modo Bastidores (todas as gavetas abertas), lembrado por aparelho. Sem armazenamento, só vale nesta tela. */
export function useBastidores(): [boolean, (v: boolean) => void] {
  const [b, setB] = useState(false);
  useEffect(() => {
    const ler = () => { try { setB(localStorage.getItem(CHAVE_BASTIDORES) === '1'); } catch { /* sem armazenamento */ } };
    ler();
    window.addEventListener(EVENTO, ler);
    return () => window.removeEventListener(EVENTO, ler);
  }, []);
  const mudar = useCallback((v: boolean) => {
    setB(v);
    try { localStorage.setItem(CHAVE_BASTIDORES, v ? '1' : '0'); } catch { /* sem armazenamento */ }
    try { window.dispatchEvent(new Event(EVENTO)); } catch { /* sem janela */ }
  }, []);
  return [b, mudar];
}

function rotuloAgora(p: PassoMesa) {
  if (p.pai || p.passo.startsWith('ps_')) return rotuloPasso(p.chave, 'inicio', p.numeros);
  const r = rotuloEtapa(p.chave, 'rodando', { versao: typeof p.numeros?.versao === 'string' ? p.numeros.versao : undefined });
  return { ...r.agentes[0], texto: r.texto };
}

/** "Trabalhando agora": até 3 linhas (avatar com anel + quem + verbo + tempo); o resto vira "+N". */
export function AgoraNaMesa({ agora, compacto = false }: { agora: PassoMesa[]; compacto?: boolean }) {
  const t = useAgora(agora.length > 0);
  if (!agora.length) return null;
  const lista = agora.map((p) => ({ p, r: rotuloAgora(p) }));
  if (compacto) {
    const { p, r } = lista[lista.length - 1];
    return (
      <p className="agora agora--compacto" data-teste="agora-compacto">
        <Avatares lista={lista.map((x) => quem(x.r.agente))} trabalhando />
        <span><b>{r.agente}</b> {r.texto.replace(/^./, (c) => c.toLowerCase())}</span>
        <span className="agora__tempo" aria-hidden="true">{decorrido(p.inicio, t)}</span>
      </p>
    );
  }
  return (
    <div className="agora" data-teste="agora">
      <p className="agora__titulo">Trabalhando agora</p>
      <ul className="agora__lista">
        {lista.slice(-3).map(({ p, r }) => (
          <li key={p.passo} data-teste="agora-linha">
            <Avatar q={quem(r.agente)} trabalhando />
            <span className="agora__texto"><b>{r.agente}</b> <span>{r.texto}</span></span>
            <span className="agora__tempo">{decorrido(p.inicio, t)}</span>
          </li>
        ))}
      </ul>
      {lista.length > 3 && <p className="agora__mais">+{lista.length - 3} trabalhando junto</p>}
    </div>
  );
}

/** Taxímetro: o que este filme já custou (mesa paga + conversa), e o placar por agente ao toque. */
function Taximetro({ montado }: { montado: Fio }) {
  const [aberto, setAberto] = useState(false);
  const total = montado.custoMesa + montado.custoConversa;
  const porAgente = new Map<string, number>();
  for (const x of montado.porAgente) {
    const a = agenteDoPasso(x.chave).agente;
    porAgente.set(a, (porAgente.get(a) ?? 0) + x.custo);
  }
  const placar = [...porAgente.entries()].sort((a, b) => b[1] - a[1]);
  if (total <= 0) return <p className="taximetro taximetro--zero" data-teste="taximetro">Custo até aqui: {usd(0)} · assistir é de graça</p>;
  return (
    <div className="taximetro" data-teste="taximetro">
      <button type="button" className="taximetro__botao" aria-expanded={aberto} aria-controls="placar" onClick={() => setAberto((v) => !v)} data-teste="taximetro-botao">
        <span>Este filme: <b data-teste="taximetro-total">{usd(total)}</b></span>
        <span className="taximetro__parte">mesa {usd(montado.custoMesa)} · conversa {usd(montado.custoConversa)}</span>
      </button>
      {aberto && (
        <ul className="taximetro__placar" id="placar" data-teste="taximetro-placar">
          {placar.map(([a, c]) => (
            <li key={a}><Avatar q={quem(a)} /><span>{a}</span><b>{usd(c)}</b></li>
          ))}
          {montado.custoConversa > 0 && <li><Avatar q={quem('Nimbus')} /><span>Nimbus, na conversa</span><b>{usd(montado.custoConversa)}</b></li>}
        </ul>
      )}
    </div>
  );
}

export default function MesaAoVivo({ montado, progresso, arquivos, conectado, aoAbrirConversa }: {
  montado: Fio; progresso: Record<string, Progresso>; arquivos: string[]; conectado: boolean; aoAbrirConversa: () => void;
}) {
  const [bastidores, setBastidores] = useBastidores();
  // onda 5: a mesa em blocos. A leitura dos vídeos é uma linha só; cada rodada antiga recolhe numa linha; a rodada atual
  // fica aberta, com um grupo por etapa (a decisão e os avisos vão junto da etapa em que chegaram)
  const linhas = montado.itens.flatMap((it) => (it.k === 'mesa' ? it.linhas : []));
  const { blocos } = blocosDaMesa(linhas);
  const ultimaRodada = blocos.length && blocos[blocos.length - 1].k === 'rodada' ? blocos.length - 1 : -1;
  const temLinhas = linhas.length > 0;
  // redesenho 10/12 (dono: "dezenas de linhas Rodada · parou com erro"): as rodadas antigas viram UMA linha de tentativas,
  // agrupada por causa. O conteúdo continua montado dentro do <details> (a busca e o leitor de tela acham tudo).
  const antigas = blocos.filter((b): b is Extract<typeof b, { k: 'rodada' }> => b.k === 'rodada' && b.i !== ultimaRodada && !b.rodando);
  const primeiraAntiga = antigas[0]?.i ?? -1;
  if (!temLinhas && !montado.temConversa) return null;
  return (
    <section className="cartao bloco-mesa" id="mesa" aria-labelledby="t-mesa" data-teste="mesa-ao-vivo">
      <h2 className="cartao__titulo pj-mesa__titulo" id="t-mesa">
        Como foi feito
        {montado.mesaRodando && <span className="ao-vivo" data-conectado={conectado}>{conectado ? 'ao vivo' : 'sem sinal · reconectando…'}</span>}
      </h2>
      <AgoraNaMesa agora={montado.agora} />
      {!montado.agora.length && temLinhas && <p className="agora agora--parado">{montado.mesaRodando ? 'A equipe passa para o próximo passo.' : 'A equipe espera o próximo passo.'}</p>}
      <div className="bloco-mesa__ferramentas">
        <Taximetro montado={montado} />
        <button type="button" className="chip-alternar" aria-pressed={bastidores} onClick={() => setBastidores(!bastidores)} data-teste="bastidores">
          Bastidores {bastidores ? 'abertos' : ''}
        </button>
      </div>
      {temLinhas && (
        <ol className="bloco-mesa__lista" aria-label="O que a mesa fez neste filme" data-teste="mesa-lista">
          {blocos.map((b) => {
            if (b.k === 'leitura') return <BlocoLeitura key={`b${b.i}`} b={b} progresso={progresso} arquivos={arquivos} bastidores={bastidores} atual={b.i === blocos.length - 1} />;
            const grupo = (g: { id: number; linhas: LinhaMesa[] }) => <GrupoMesa key={`m${g.id}`} linhas={g.linhas} progresso={progresso} arquivos={arquivos} bastidores={bastidores} />;
            if (b.i === ultimaRodada || b.rodando) return gruposPorEtapa(b.linhas).map(grupo);
            if (b.i !== primeiraAntiga) return null;
            return <Tentativas key="tentativas" antigas={antigas} grupo={grupo} />;
          })}
        </ol>
      )}
      {montado.temConversa && (
        <button type="button" className="botao botao--fantasma bloco-mesa__conversa" onClick={aoAbrirConversa} data-teste="mesa-abrir-conversa">
          Ver junto da conversa ({montado.falas} fala{montado.falas === 1 ? '' : 's'})
        </button>
      )}
    </section>
  );
}
