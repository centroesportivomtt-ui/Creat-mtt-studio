// Tela nova do projeto ("Contagem conferida"): a chave que liga a tela, o estado da tela (7 estados da especificação, 3.5)
// e o número que o dono vê em cada versão. O estado parte do estado único (lib/estadoUnico.ts): ninguém decide de novo o
// que já está decidido lá; aqui só se separa o que a tela nova mostra diferente (conferindo, aprovado x entregue).
import { estadoDoProjeto, versoesVisiveis, type EstadoUnico, type ProjetoParaEstado } from './estadoUnico';
import type { Evento, Versao } from './estados';

/** Cookie da preferência: `nova` liga a tela nova neste aparelho. `?tela=nova` liga, `?tela=atual` desliga. */
export const COOKIE_TELA = 'ec_tela';

export type Tela = 'recebendo' | 'trabalhando' | 'conferindo' | 'precisa' | 'pronta' | 'aprovado' | 'entregue' | 'parou';

export type EstadoTela = {
  tela: Tela;
  unico: EstadoUnico;
  /** a versão em foco (a que toca), id técnico; nunca vai para a tela */
  versao: (Versao & Record<string, unknown>) | null;
  /** "V2": o número que o dono vê */
  numero: string | null;
  /** precisa de você: de onde vem a pergunta */
  pergunta?: 'conversa' | 'falta';
};

type ProjetoTela = ProjetoParaEstado & { versoes?: Versao[]; tentativas_tecnicas?: { id: string; criado?: string | null }[] };

const t = (iso: string | null | undefined) => { const x = iso ? Date.parse(iso) : NaN; return Number.isFinite(x) ? x : 0; };

/** Só ganha lugar na tela nova a versão que passou em tudo: a pronta (entregue) e a que virou ajuste pedido pelo dono
 *  (reprovada). Segurada antiga (reprovada_qa), a que deu erro e a que ainda está montando ficam de fora. */
const MOSTRADAS = new Set(['entregue', 'reprovada']);

/** O número que o dono vê. Quando o motor mandar `numero_mostrado` (V1, V2 sem buraco), vale ele. Enquanto não manda, vale o
 *  número do próprio motor ("V12"), o mesmo da tela atual, do fio e das respostas da conversa: assim o dono nunca escreve
 *  "volta para a V2" pensando numa versão e o motor entende outra. */
export function rotuloDaVersao(v: { id: string } & Record<string, unknown>): string {
  const m = v.numero_mostrado;
  if (typeof m === 'number' && Number.isFinite(m) && m > 0) return `V${Math.round(m)}`;
  if (typeof m === 'string' && /^V?\d{1,4}$/i.test(m.trim())) return `V${m.trim().replace(/^v/i, '')}`;
  return /^v\d{1,4}$/i.test(v.id) ? v.id.toUpperCase() : 'Versão';
}

/** O motor já numera sem buraco (`numero_mostrado` em todas as versões da lista)? */
export function numeroSemBuraco(versoes: { numero_mostrado?: unknown }[]): boolean {
  return versoes.length > 0 && versoes.every((v) => v.numero_mostrado !== undefined && v.numero_mostrado !== null);
}

/** Versões que o dono vê, da mais antiga para a mais nova, com o número mostrado. Sem tentativa interna, sem segurada antiga. */
export function numerarVersoes<T extends Versao>(versoes: T[] | undefined, dados?: Record<string, unknown> | null): (T & { numero: string })[] {
  return [...versoesVisiveis(versoes ?? [], dados)].filter((v) => MOSTRADAS.has(v.estado))
    .sort((a, b) => t(a.criado) - t(b.criado)).map((v) => ({ ...v, numero: rotuloDaVersao(v as T & Record<string, unknown>) }));
}

export function estadoDaTela(p: ProjetoTela, eventos: Evento[], agora: number): EstadoTela {
  const unico = estadoDoProjeto(p, eventos, agora);
  const lista = numerarVersoes(p.versoes, p.dados);
  const entregue = [...lista].reverse().find((v) => v.estado === 'entregue' && v.video) ?? null;
  const foco = (v: typeof entregue) => ({ versao: v as EstadoTela['versao'], numero: v?.numero ?? null });
  const dados = (p.dados ?? {}) as Record<string, unknown>;

  if (unico.chave === 'parou') return { tela: 'parou', unico, ...foco(entregue) };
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

/** "Super Kal · V2 · 0:25" e afins: segundos em m:ss. */
export function mss(s: number | null | undefined): string {
  const n = Math.max(0, Math.floor(Number(s) || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
}
