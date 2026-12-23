// O pedido nas telas do lápis: o que vai quando ele não fala nada, como o texto aparece e o rascunho guardado na aba.
import type { Projeto } from './estados';

/** Começou sem falar nem escrever: o motor exige um texto, então vai este, e nenhuma tela mostra como se fosse frase dele. */
export const PEDIDO_LIVRE = 'Assista aos vídeos e decida o melhor filme.';
export const LIMITE_PEDIDO = 4000;             // letras (a mesma conta do motor)
const CORTE_DO_RESUMO = 200;                   // o projeto guarda só o começo do pedido; o inteiro vem de GET /pedido

/** O que ele pediu, para mostrar entre aspas; null quando não pediu nada. O resumo cortado pelo motor termina em «…». */
export const pedidoVisivel = (texto?: string | null): string | null => {
  const t = (texto ?? '').trim();
  if (!t || t === PEDIDO_LIVRE) return null;
  return t.length >= CORTE_DO_RESUMO ? `${t.replace(/\s+\S*$/, '')}…` : t;
};

export type Duracao = 'auto' | '15' | '30' | '60';
export type Jeito = 'auto' | 'criativo' | 'clean' | 'serio';
export type Formato = '9:16' | '1:1' | '16:9';
export const DURACOES: [Duracao, string][] = [['auto', 'O editor decide'], ['15', '15 s'], ['30', '30 s'], ['60', '1 min']];
export const JEITOS: [Jeito, string][] = [['auto', 'O editor decide'], ['criativo', 'Animado'], ['clean', 'Limpo'], ['serio', 'Sério']];
export const FORMATOS: [Formato, string][] = [['9:16', 'Em pé'], ['1:1', 'Quadrado'], ['16:9', 'Deitado']];
/** `cliente` null: ele não escolheu (vale o sugerido, ou o que o texto citar) */
export type RascunhoPedido = { texto: string; cliente: string | null; duracao: Duracao; jeito: Jeito; formato: Formato };
export const PEDIDO_VAZIO: RascunhoPedido = { texto: '', cliente: null, duracao: 'auto', jeito: 'auto', formato: '9:16' };

const um = <T extends string>(l: [T, string][], v: unknown, padrao: T): T => l.find(([x]) => x === v)?.[0] ?? padrao;
const arruma = (r: Record<string, unknown>): RascunhoPedido => ({
  texto: typeof r.texto === 'string' ? r.texto : '', cliente: typeof r.cliente === 'string' && r.cliente ? r.cliente : null,
  duracao: um(DURACOES, r.duracao, 'auto'), jeito: um(JEITOS, r.jeito, 'auto'), formato: um(FORMATOS, r.formato, '9:16'),
});
const chave = (pid: string) => `ec-pedido-lapis-${pid}`;
/** No lugar do id, enquanto o projeto não nasceu (ele só escreveu): sair e voltar não perde o texto. */
export const SEM_PROJETO = 'novo';
export function lerRascunhoPedido(pid: string): RascunhoPedido | null {
  try { const r = JSON.parse(sessionStorage.getItem(chave(pid)) ?? 'null') as Record<string, unknown> | null; return r ? arruma(r) : null; } catch { return null; }
}
export function guardarRascunhoPedido(pid: string, r: RascunhoPedido | null): void {
  try {
    if (r && JSON.stringify(r) !== JSON.stringify(PEDIDO_VAZIO)) sessionStorage.setItem(chave(pid), JSON.stringify(r));
    else sessionStorage.removeItem(chave(pid));
  } catch { /* sem armazenamento: vale na memória da página */ }
}

/** O pedido já gravado no motor, de volta para os campos (reabrir um filme que ainda não começou). */
export const doGravado = (g: Record<string, unknown>): RascunhoPedido =>
  arruma({ texto: pedidoLimpo(g.texto), cliente: g.cliente, jeito: g.modo, formato: g.formato, duracao: g.duracao_alvo ? String(g.duracao_alvo) : 'auto' });
const pedidoLimpo = (t: unknown) => (typeof t === 'string' && t !== PEDIDO_LIVRE ? t : '');

/** O corpo do POST /pedido. `cliente` só vai quando há um: sem ele, o motor lê o nome no próprio pedido. */
export const corpoDoPedido = (r: RascunhoPedido, cliente: string | null) => ({
  texto: r.texto.trim() || PEDIDO_LIVRE, modo: r.jeito, formato: r.formato,
  ...(r.duracao === 'auto' ? {} : { duracao_alvo: Number(r.duracao) }), ...(cliente ? { cliente } : {}),
});

/** "Filme de 23/12, 11h40": o nome provisório; o motor troca pelo título quando o filme fica pronto (nome_auto). */
export function nomeDoPedido(d = new Date()): string {
  const dd = (n: number) => String(n).padStart(2, '0');
  return `Filme de ${dd(d.getDate())}/${dd(d.getMonth() + 1)}, ${d.getHours()}h${dd(d.getMinutes())}`;
}

/** O nome do filme na tela: o título que o motor tirou do filme pronto; sem ele, o nome do projeto. */
export const nomeDoFilme = (p: Pick<Projeto, 'nome'> & { titulo?: string | null }): string => p.titulo?.trim() || p.nome;
