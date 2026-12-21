// A lata do filme (seção 4.3f): a coluna ao lado do player com o nome do filme em Anton ("Filme atual"; nunca número), os dados em mono, o selo das
// conferências em quadradinhos (verde passou · âmbar aviso · X a lápis segurou), a frase "Passou em 19 de 21" e a
// etiqueta Aba 71 com o tempo da edição. É o único lugar da página com a Aba 71.
import { Check } from 'lucide-react';

export type ChecagemLata = { id: string; ok: boolean; bloqueia?: boolean; detalhe?: string };

export default function Lata({ nome, quando, duracao, planos, checagens, nomeChecagem, aprovada, cliente, feitoEm, aoVerConferencia }: {
  nome: string;
  /** "16/12, 10:40" */
  quando: string;
  /** duração lida do arquivo (segundos); null até o player ler os metadados */
  duracao: number | null;
  planos?: number | null;
  checagens: ChecagemLata[] | null;
  nomeChecagem: (id: string) => string;
  aprovada: boolean;
  /** para quem vai (cliente das entregas), quando há */
  cliente?: string | null;
  /** tempo da edição ("06:48"), só quando terminou */
  feitoEm: string | null;
  aoVerConferencia: () => void;
}) {
  const total = checagens?.length ?? 0;
  const ok = checagens?.filter((c) => c.ok).length ?? 0;
  const olho = total - ok;
  return (
    <aside className="pj-lata" aria-label={[nome, quando].filter(Boolean).join(', ')}>
      <p className="pj-lata__v">{nome}</p>
      <ul className="pj-lata__dados">
        {quando && <li>{quando}</li>}
        {duracao !== null && <li>{Math.round(duracao)} s</li>}
        {planos ? <li>{planos} planos</li> : null}
        {total > 0 && <li>{total} conferências</li>}
      </ul>
      {total > 0 && checagens && (
        <button type="button" className="pj-lata__selo" onClick={aoVerConferencia}
          aria-label={`Conferência: passou em ${ok} de ${total}. Ver os detalhes`}>
          {checagens.map((c) => (
            <i key={c.id} data-ok={c.ok} data-aviso={!c.ok && c.bloqueia === false ? 'sim' : undefined} title={nomeChecagem(c.id)} />
          ))}
        </button>
      )}
      {aprovada ? (
        <p className="pj-lata__aprovada" data-teste="lata-aprovada"><Check size={16} strokeWidth={2.5} aria-hidden="true" />Aprovada por você</p>
      ) : total > 0 ? (
        <p className="pj-lata__frase">{olho === 0 ? `Passou nas ${total}.` : `Passou em ${ok} de ${total}.`}</p>
      ) : null}
      {!aprovada && olho > 0 && (
        <button type="button" className="pj-lata__olho" onClick={aoVerConferencia}>
          {olho === 1 ? '1 pede seu olho' : `${olho} pedem seu olho`} <span aria-hidden="true">›</span>
        </button>
      )}
      {cliente && <p className="pj-lata__cliente">para <b>{cliente}</b></p>}
      {feitoEm !== null && (
        <p className="filme__etiqueta pj-lata__aba" data-teste="feito-em">
          <span className="etiqueta-aba aba71" aria-hidden="true">Aba 71</span>feito em {feitoEm}
        </p>
      )}
    </aside>
  );
}
