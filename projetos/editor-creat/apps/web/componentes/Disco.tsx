// Disco do agente (avatar): círculo com a inicial em Montserrat Black sobre a superfície, anel de 2 px na cor do agente
// (lib/equipe.json). Vivo = anel âmbar que gira uma volta a cada 2 s (parado com movimento reduzido).
// O boneco aprovado entra só quando a arte existe de verdade em /public/agentes/<slug>.png (lista abaixo): nunca é
// redesenhado aqui, e nunca se pede imagem que não existe (o 404 sujaria o console).
import { quem } from '@/lib/equipe';

/** Agentes que já têm o boneco aprovado em /public/agentes/<slug>.png. Acrescente aqui quando a arte chegar. */
const COM_BONECO = new Set<string>([]);

export const slugAgente = (nome: string) => nome.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-');

type Props = {
  agente: string;
  /** 32 (padrão, barra e gavetas) ou 24 (listas) */
  tamanho?: 24 | 32;
  vivo?: boolean;
  /** some do leitor de tela quando o nome já está escrito ao lado (o caso comum) */
  decorativo?: boolean;
};

export default function Disco({ agente, tamanho = 32, vivo = false, decorativo = true }: Props) {
  const q = quem(agente);
  const slug = slugAgente(q.agente);
  return (
    <span className="disco" data-tamanho={tamanho} data-vivo={vivo || undefined}
      style={{ '--cor-agente': q.cor } as React.CSSProperties}
      role={decorativo ? undefined : 'img'} aria-label={decorativo ? undefined : `${q.agente}, ${q.cargo}`} aria-hidden={decorativo || undefined}>
      {COM_BONECO.has(slug)
        ? <img className="disco__boneco" src={`/agentes/${slug}.png`} alt="" width={tamanho} height={tamanho} loading="lazy" decoding="async" />
        : <span className="disco__inicial">{q.inicial}</span>}
    </span>
  );
}
