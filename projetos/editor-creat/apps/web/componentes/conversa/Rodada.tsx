'use client';
// Onda 5 (página do Kal com 116 mil px no celular): a mesa em blocos (lib/fio.ts, blocosDaMesa).
// - A leitura dos vídeos (uma etapa por arquivo) vira UMA linha: "Leu 56 vídeos · 3 min". A lista fica recolhida; enquanto
//   lê, aparecem só os vídeos sendo lidos agora e os que deram problema.
// - Cada rodada antiga recolhe numa linha: "Rodada de 16/12, 10:40 · 4 min · conferência reprovou". Só a rodada atual fica aberta.
// O conteúdo recolhido fica montado dentro do <details> fechado (não ocupa altura nem é desenhado), então nada some da
// página quando ela remonta ao trocar de fase, e a busca do navegador e o leitor de tela continuam achando tudo.
import { useState, type ReactNode } from 'react';
import { resumoBloco, type Bloco, type LinhaMesa, type Progresso } from '@/lib/fio';
import GrupoMesa from './GrupoMesa';
import { IconeEstado, useAgora } from './Pecas';

/** Um grupo por etapa (a decisão e os avisos vão junto da etapa em que chegaram). */
export function gruposPorEtapa(linhas: LinhaMesa[]): { id: number; linhas: LinhaMesa[] }[] {
  const grupos: { id: number; linhas: LinhaMesa[] }[] = [];
  for (const l of linhas) {
    if (l.k === 'etapa' || !grupos.length) grupos.push({ id: l.id, linhas: [l] });
    else grupos[grupos.length - 1].linhas.push(l);
  }
  return grupos;
}

function fase(b: Bloco): 'rodando' | 'feito' | 'erro' {
  if (b.rodando) return 'rodando';
  if (b.k === 'leitura') return b.problemas ? 'erro' : 'feito';
  return b.resultado === 'entregue' || b.resultado === 'feito' ? 'feito' : 'erro';
}

/** Linha recolhida: o resumo à vista; o conteúdo abre no toque. */
export function LinhaRecolhida({ b, extra, teste, children }: { b: Bloco; extra?: string; teste: string; children: () => ReactNode }) {
  const [aberto, setAberto] = useState(false);
  const agora = useAgora(b.rodando);
  const texto = resumoBloco(b, agora) + (extra ? ` · ${extra}` : '');
  return (
    <li className="mesa-rodada" data-teste={teste} data-bloco={b.k} data-resultado={b.k === 'rodada' ? b.resultado : undefined} data-aberto={aberto}>
      <details onToggle={(e) => setAberto((e.currentTarget as HTMLDetailsElement).open)}>
        <summary className="mesa-rodada__resumo">
          <IconeEstado fase={fase(b)} />
          <span className="mesa-rodada__texto" data-teste={`${teste}-resumo`}>{texto}</span>
          <span className="mesa-rodada__ver" aria-hidden="true">{aberto ? 'fechar' : 'ver'}</span>
        </summary>
        <div className="mesa-rodada__corpo">{children()}</div>
      </details>
    </li>
  );
}

/** A leitura dos vídeos numa linha. Lendo agora (ou sendo o bloco mais novo da mesa), os vídeos em leitura e os que deram
 *  problema ficam à vista embaixo dela: um vídeo que ficou de fora agora não pode estar escondido. */
export function BlocoLeitura({ b, progresso, arquivos, bastidores, atual = false }: { b: Bloco; progresso: Record<string, Progresso>; arquivos: string[]; bastidores: boolean; atual?: boolean }) {
  const grupos = gruposPorEtapa(b.linhas);
  const problema = grupos.filter((g) => g.linhas.some((l) => (l.k === 'etapa' && (l.fase === 'rodando' || l.fase === 'erro' || l.fase === 'interrompido')) || (l.k === 'nota' && l.tom === 'alerta')));
  const vistos = b.rodando || atual ? problema.slice(-4) : [];
  // o que fica à vista não se repete dentro da gaveta (nada aparece duas vezes na página)
  const dentro = grupos.filter((g) => !vistos.includes(g));
  return (
    <>
      <LinhaRecolhida b={b} teste="mesa-leitura">
        {() => <ol className="mesa-rodada__lista">{dentro.map((g) => <GrupoMesa key={`l${g.id}`} linhas={g.linhas} progresso={progresso} arquivos={arquivos} bastidores={bastidores} />)}</ol>}
      </LinhaRecolhida>
      {vistos.map((g) => <GrupoMesa key={`lv${g.id}`} linhas={g.linhas} progresso={progresso} arquivos={arquivos} bastidores={bastidores} />)}
    </>
  );
}
