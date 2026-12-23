'use client';
import { nomeDaVelocidade, tempoFinal, type Mudancas, type Mudar } from '@/lib/mudar';
import { mmss } from '@/lib/textoLapis';
import { Opcoes } from '../Pecas';

export default function Velocidade({ m, r, mexer }: { m: Mudar; r: Mudancas; mexer(fn: (x: Mudancas) => Mudancas): void }) {
  const { atual, opcoes } = m.velocidade;
  return (
    <div className="lp-painel">
      <Opcoes nome="Velocidade" valor={r.velocidade ?? atual} aoMudar={(v) => mexer((x) => ({ ...x, velocidade: v }))}
        opcoes={opcoes.map((v) => ({ valor: v, rotulo: nomeDaVelocidade(v, atual), apoio: mmss(tempoFinal(m, { ...r, velocidade: v })) }))} />
    </div>
  );
}
