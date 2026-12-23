'use client';
// A folha «Tamanho e jeito»: duração, jeito e formato. Tudo que ele não escolher, o editor decide.
import { DURACOES, FORMATOS, JEITOS, type RascunhoPedido } from '@/lib/pedidoLapis';
import Folha from '../Folha';
import { Trio } from '../Pecas';

type Escolha = Pick<RascunhoPedido, 'duracao' | 'jeito' | 'formato'>;
const nome = <T extends string>(l: [T, string][], v: T) => l.find(([x]) => x === v)?.[1] ?? '';
/** "30 s, Animado" ou "O editor decide" (o formato só aparece quando não é o de sempre, em pé) */
export function resumoDoJeito(r: Escolha): string {
  const l = [r.duracao !== 'auto' && nome(DURACOES, r.duracao), r.jeito !== 'auto' && nome(JEITOS, r.jeito), r.formato !== '9:16' && nome(FORMATOS, r.formato)].filter(Boolean);
  return l.length ? l.join(', ') : 'O editor decide';
}

export default function TamanhoJeito({ aberta, aoFechar, r, aoMudar }: { aberta: boolean; aoFechar: () => void; r: Escolha; aoMudar: (m: Partial<Escolha>) => void }) {
  return (
    <Folha aberta={aberta} aoFechar={aoFechar} titulo="Tamanho e jeito" teste="folha-jeito"
      rodape={<button type="button" className="lp-botao lp-botao--vez" onClick={aoFechar}>Pronto</button>}>
      <div className="lp-grupo"><h3>Duração</h3><Trio nome="Duração" opcoes={DURACOES} valor={r.duracao} aoMudar={(duracao) => aoMudar({ duracao })} /></div>
      <div className="lp-grupo"><h3>Jeito</h3><Trio nome="Jeito" opcoes={JEITOS} valor={r.jeito} aoMudar={(jeito) => aoMudar({ jeito })} /></div>
      <div className="lp-grupo"><h3>Formato</h3><Trio nome="Formato" opcoes={FORMATOS} valor={r.formato} aoMudar={(formato) => aoMudar({ formato })} /></div>
    </Folha>
  );
}
