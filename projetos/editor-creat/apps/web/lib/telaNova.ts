// Tela nova do projeto ("Contagem conferida"): a chave que liga a tela, o estado da tela (7 estados da especificação, 3.5)
// e o nome que o dono vê em cada versão (atual e anterior, com a data; nunca número). O estado parte do
// estado único (lib/estadoUnico.ts): ninguém decide de novo o que já está decidido lá; aqui só se separa o que a tela nova mostra diferente (conferindo, aprovado x entregue).
import { estadoDoProjeto, versoesVisiveis, type EstadoUnico, type ProjetoParaEstado } from './estadoUnico';
import type { Evento, Versao } from './estados';
import { nomeDoFilme } from './versao';

/** Cookie da preferência deste aparelho. O nome mudou em 29/12, quando o lápis virou o padrão: quem tinha `nova` guardada também passa a vê-lo. */
export const COOKIE_TELA = 'ec_tela2';

// 23/12: as telas do lápis ("o roteiro riscado") entram pela mesma chave: são o padrão; `?tela=nova` e `?tela=atual` abrem as de antes e gravam o cookie.
export type ChaveDaTela = 'lapis' | 'nova' | 'atual';
/** O que o endereço pede (`?tela=`), ou null. */
export const telaPedida = (tela: string | string[] | undefined): ChaveDaTela | null => (tela === 'lapis' || tela === 'nova' || tela === 'atual' ? tela : null);
/** A preferência deste aparelho. Sem cookie, ou com valor desconhecido, o lápis (o padrão desde 29/12, pedido do dono). */
export const telaDoAparelho = (cookie: string | undefined): ChaveDaTela => (cookie === 'nova' || cookie === 'atual' ? cookie : 'lapis');

export type Tela = 'recebendo' | 'trabalhando' | 'esperando' | 'conferindo' | 'precisa' | 'pronta' | 'aprovado' | 'entregue' | 'parou';

export type EstadoTela = {
  tela: Tela;
  unico: EstadoUnico;
  /** a versão em foco (a que toca), id técnico; nunca vai para a tela */
  versao: (Versao & Record<string, unknown>) | null;
  /** precisa de você: de onde vem a pergunta */
  pergunta?: 'conversa' | 'falta';
};

type ProjetoTela = ProjetoParaEstado & { versoes?: Versao[]; tentativas_tecnicas?: { id: string; criado?: string | null }[] };

const t = (iso: string | null | undefined) => { const x = iso ? Date.parse(iso) : NaN; return Number.isFinite(x) ? x : 0; };

/** Só ganha lugar na tela nova a versão que passou em tudo: a pronta (entregue) e a que virou ajuste pedido pelo dono
 *  (reprovada). Segurada antiga (reprovada_qa), a que deu erro e a que ainda está montando ficam de fora. */
const MOSTRADAS = new Set(['entregue', 'reprovada']);

/** Versões que o dono vê, da mais antiga para a mais nova, com o nome ("Filme atual") e a data. Sem tentativa interna, sem segurada antiga. */
export function numerarVersoes<T extends Versao>(versoes: T[] | undefined, dados?: Record<string, unknown> | null): (T & { nome: string; quando: string })[] {
  const lista = [...versoesVisiveis(versoes ?? [], dados)].filter((v) => MOSTRADAS.has(v.estado))
    .sort((a, b) => t(a.criado) - t(b.criado));
  return lista.map((v) => ({ ...v, ...nomeDoFilme(v.id, lista) }));
}

export function estadoDaTela(p: ProjetoTela, eventos: Evento[], agora: number): EstadoTela {
  const unico = estadoDoProjeto(p, eventos, agora);
  const lista = numerarVersoes(p.versoes, p.dados);
  const entregue = [...lista].reverse().find((v) => v.estado === 'entregue' && v.video) ?? null;
  const foco = (v: typeof entregue) => ({ versao: v as EstadoTela['versao'] });
  const dados = (p.dados ?? {}) as Record<string, unknown>;

  if (unico.chave === 'parou') return { tela: 'parou', unico, ...foco(entregue) };
  if (unico.chave === 'espera') return { tela: 'esperando', unico, ...foco(entregue) };
  if (p.espera) return { tela: 'precisa', unico, pergunta: 'conversa', ...foco(entregue) };
  if (p.estado === 'reprovado_qa') return { tela: 'precisa', unico, pergunta: 'falta', ...foco(entregue) };

  if (p.estado === 'entregue' && entregue) {
    const aprovadas = (dados.aprovadas ?? {}) as Record<string, unknown>;
    if (!aprovadas[entregue.id]) return { tela: 'pronta', unico, ...foco(entregue) };
    const enviados = ((dados.dropbox as Record<string, unknown> | undefined)?.enviados ?? {}) as Record<string, unknown>;
    return { tela: enviados[entregue.id] ? 'entregue' : 'aprovado', unico, ...foco(entregue) };
  }

  if (unico.chave === 'editando') {
    // "Não existe Ajustando": depois que uma tentativa desta rodada falhou, a tela fica em Conferindo até a versão passar
    const ultimaVisivel = lista.length ? t(lista[lista.length - 1].criado) : 0;
    const inicio = Math.max(ultimaVisivel, t(unico.desdeISO));
    const tentouNaRodada = (p.tentativas_tecnicas ?? []).some((x) => t(x.criado) > inicio);
    const conferindo = p.estado === 'conferindo' || (tentouNaRodada && ['dirigindo', 'montando'].includes(p.estado));
    return { tela: conferindo ? 'conferindo' : 'trabalhando', unico, ...foco(entregue) };
  }
  return { tela: 'recebendo', unico, ...foco(entregue) };
}

/** segundos em m:ss ("0:25") */
export function mss(s: number | null | undefined): string {
  const n = Math.max(0, Math.floor(Number(s) || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
}
