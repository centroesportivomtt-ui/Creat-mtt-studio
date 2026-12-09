'use client';
// Onda 5 (página do Kal com 116 mil px no celular): a mesa em blocos (lib/fio.ts, blocosDaMesa).
// - A leitura dos vídeos (uma etapa por arquivo) vira UMA linha: "Leu 56 vídeos · 3 min". A lista fica recolhida; enquanto
//   lê, aparecem só os vídeos sendo lidos agora e os que deram problema.
// - Cada rodada antiga recolhe numa linha: "V3 · 4 min · conferência reprovou". Só a rodada atual fica aberta.
// O conteúdo recolhido só é montado quando o dono abre a linha: 56 vídeos × etapas não pesam no celular.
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

/** Linha recolhida: o resumo à vista; o conteúdo só existe depois do primeiro toque. */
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
        {aberto && <div className="mesa-rodada__corpo">{children()}</div>}
      </details>
    </li>
  );
}

/** A leitura dos vídeos numa linha; lendo agora, os vídeos em leitura e os problemas ficam à vista embaixo dela. */
export function BlocoLeitura({ b, progresso, arquivos, bastidores }: { b: Bloco; progresso: Record<string, Progresso>; arquivos: string[]; bastidores: boolean }) {
  const grupos = gruposPorEtapa(b.linhas);
  const vistos = grupos.filter((g) => g.linhas.some((l) => (l.k === 'etapa' && (l.fase === 'rodando' || l.fase === 'erro' || l.fase === 'interrompido')) || (l.k === 'nota' && l.tom === 'alerta')));
  return (
    <>
      <LinhaRecolhida b={b} teste="mesa-leitura">
        {() => <ol className="mesa-rodada__lista">{grupos.map((g) => <GrupoMesa key={`l${g.id}`} linhas={g.linhas} progresso={progresso} arquivos={arquivos} bastidores={bastidores} />)}</ol>}
      </LinhaRecolhida>
      {b.rodando && vistos.slice(-4).map((g) => <GrupoMesa key={`lv${g.id}`} linhas={g.linhas} progresso={progresso} arquivos={arquivos} bastidores={bastidores} />)}
    </>
  );
}
