'use client';
import type { Mudancas, Mudar } from '@/lib/mudar';
import { Opcoes, Trio } from '../Pecas';

const NOMES: Record<string, string> = { animada: 'Mais animada', calma: 'Mais calma' };
export const SO_DEPOIS = 'Você vê esta mudança quando o filme for refeito.';

export default function Musica({ m, r, mexer }: { m: Mudar; r: Mudancas; mexer(fn: (x: Mudancas) => Mudancas): void }) {
  const u = m.musica;
  const opcoes = [
    { valor: 'como', rotulo: 'Como está', apoio: u.atual ? u.atual.titulo ?? undefined : 'sem música' },
    ...u.opcoes.map((o) => ({ valor: o.trilha, rotulo: NOMES[o.id] ?? 'Outra música', apoio: o.titulo })),
    ...(u.pode_tirar ? [{ valor: 'sem', rotulo: 'Sem música', apoio: m.frases.length ? 'só a voz' : undefined }] : []),
  ];
  const valor = !r.musica ? 'como' : 'sem' in r.musica ? 'sem' : r.musica.trilha;
  const escolhe = (v: string) => {
    const o = u.opcoes.find((x) => x.trilha === v);
    mexer((x) => ({ ...x, musica: v === 'sem' ? { sem: true } : o ? { trilha: o.trilha, titulo: o.titulo } : null }));
  };
  const volumes = [...u.volumes.filter((v) => v < 0), 0, ...u.volumes.filter((v) => v > 0)];
  return (
    <div className="lp-painel">
      {opcoes.length > 1 && <Opcoes nome="Música" opcoes={opcoes} valor={valor} aoMudar={escolhe} />}
      {volumes.length > 1 && valor !== 'sem' && (
        <div><h2>Volume</h2>
          <Trio nome="Volume" opcoes={volumes.map((v): [number, string] => [v, v < 0 ? 'Mais baixo' : v > 0 ? 'Mais alto' : 'Assim'])} valor={r.volume ?? 0} aoMudar={(v) => mexer((x) => ({ ...x, volume: v || null }))} /></div>
      )}
      <p className="lp-apoio">{SO_DEPOIS}</p>
    </div>
  );
}
