// Cabeça do projeto (redesenho Lápis Vermelho, seção 4.2): o nome em Anton, uma linha de dado (cliente · vídeos · modo),
// o selo do estado único e a régua viva de 6 etapas com o tempo real da edição. Só apresenta: quem decide é o Projeto.tsx.
// Os data-teste do aceite ficam aqui num elemento só cada: estado (com data-estado do motor), faixa e .relogio__tc.
import type { ReactNode } from 'react';
import { NOME_DA_CHAVE, type EstadoUnico } from '@/lib/estadoUnico';

export type Situacao = 'feito' | 'agora' | 'parou' | 'falta';

export default function Cabeca({ nome, meta, estado, estadoMotor, segmentos, rotuloRegua, ariaRegua, fracao, tc, correndo, ocultarRegua, extra }: {
  nome: string;
  /** cliente · N vídeos · modo, já em texto (vira caixa alta no CSS) */
  meta: string[];
  estado: EstadoUnico;
  /** o estado cru do motor, para o aceite e o leitor de tela */
  estadoMotor: string;
  segmentos: Situacao[];
  rotuloRegua: string;
  ariaRegua: string;
  /** quanto da etapa atual andou (0 a 1) quando o motor diz; sem medida, o segmento atual fica cheio e parado */
  fracao: number | null;
  /** tempo real da edição ("06:48"); null antes de começar */
  tc: string | null;
  correndo: boolean;
  /** pronta e aprovado: a régua some e o palco ganha a altura */
  ocultarRegua: boolean;
  extra?: ReactNode;
}) {
  return (
    <header className="pj-cabeca">
      <h1 className="pj-nome">{nome}</h1>
      <p className="pj-meta">
        {meta.filter(Boolean).map((m, i) => <span key={i}>{m}</span>)}
      </p>
      <div className="pj-regua" data-oculta={ocultarRegua || undefined}>
        <div className="faixa pj-regua__faixa" role="img" data-teste="faixa" aria-label={ariaRegua}>
          {segmentos.map((s, i) => (
            <span key={i} className="faixa__seg pj-regua__seg" data-situacao={s}
              style={s === 'agora' && fracao !== null ? ({ '--fracao': String(Math.max(0.04, Math.min(1, fracao))) } as React.CSSProperties) : undefined} />
          ))}
        </div>
        <p className="pj-regua__rotulo">
          {/* o estado mora aqui, uma vez só (a luz do topo diz o mesmo com a forma; o selo não se repete na cabeça) */}
          <span className="pj-regua__estado" data-teste="estado" data-estado={estadoMotor} data-chave={estado.chave}>
            <span className="so-leitor">{NOME_DA_CHAVE[estado.chave]}: </span>{rotuloRegua}
          </span>
          {tc !== null && (
            <span className="pj-regua__tempo">
              <span className="so-leitor">Tempo de edição: </span>
              <span className="relogio__tc" data-correndo={correndo}>{tc}</span>
            </span>
          )}
        </p>
      </div>
      {extra}
    </header>
  );
}
