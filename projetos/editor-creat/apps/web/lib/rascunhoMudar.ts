// As mudanças que o dono marcou num filme e ainda não mandou refazer. Moram só no aparelho, uma ficha por versão do filme
// (localStorage 'ec-mudar|{projeto}|{versao}'): sair da tela, fechar o aplicativo ou perder a rede não apaga nada, nem o Desfazer.
// Sem armazenamento (aba privada, cota cheia), valem na memória da página. Sem import de propósito: a lista de filmes só lê a conta.

export type Lugar = 'cima' | 'meio' | 'baixo' | 'sem';
/** `null` = como está no filme */
export type Mudancas = {
  /** ids das frases que saem */
  tirar: string[];
  /** pedaços que saem, em segundos do filme como está hoje */
  trechos: [number, number][];
  /** id da frase -> como a legenda passa a ser escrita */
  textos: Record<string, string>;
  musica: { trilha: string; titulo: string } | { sem: true } | null;
  volume: number | null;
  lugar: Lugar | null;
  tamanho: number | null;
  velocidade: number | null;
};
export type Rascunho = {
  v: 1;
  /** impressão digital do filme em que as mudanças foram marcadas */
  base: string;
  agora: Mudancas;
  /** os passos do Desfazer, do mais velho para o mais novo */
  historia: Mudancas[];
  /** nasce no 1º toque em Refazer e fica até o conteúdo mudar: tentar de novo sem rede não refaz duas vezes */
  id: string | null;
  /** hora em que o editor aceitou; enquanto existe, não conta como pendente */
  enviado: string | null;
  em: string;
  /** o que foi no último «Refazer»: os pedaços que saem e as mudanças em palavras. Enquanto refaz, o editor não responde mais por
   *  este filme, e a tela Editando mostra daqui (só se o `id` for o da mudança em andamento) */
  mandado?: { fora: [number, number][]; dito: string[] };
};

export const NADA: Mudancas = { tirar: [], trechos: [], textos: {}, musica: null, volume: null, lugar: null, tamanho: null, velocidade: null };
export const PASSOS = 40;
const DIAS_MS = 30 * 864e5;
const chave = (pid: string, versao: string) => `ec-mudar|${pid}|${versao}`;
const memoria = new Map<string, string>();

/** O que vale de verdade: a correção de uma frase que saiu não conta nem vai (volta com a frase). */
export function valendo(r: Mudancas): Mudancas {
  const textos = Object.fromEntries(Object.entries(r.textos).filter(([id]) => !r.tirar.includes(id)));
  return { ...r, textos };
}
/** O mesmo N do botão "Refazer com N mudanças" e da resposta do editor. */
export function quantas(r: Mudancas): number {
  const x = valendo(r);
  return x.tirar.length + x.trechos.length + Object.keys(x.textos).length
    + [x.musica, x.volume, x.lugar, x.tamanho, x.velocidade].filter((y) => y !== null).length;
}

function ler(k: string): string | null {
  try { return window.localStorage.getItem(k) ?? memoria.get(k) ?? null; } catch { return memoria.get(k) ?? null; }
}
function apagar(k: string) {
  memoria.delete(k);
  try { window.localStorage.removeItem(k); } catch { /* sem armazenamento */ }
}

const texto = (x: unknown): x is string => typeof x === 'string';
const numOuNulo = (x: unknown) => x === null || (typeof x === 'number' && Number.isFinite(x));
function inteira(m: unknown): m is Mudancas {
  const x = m as Mudancas | null;
  return Boolean(x) && typeof x === 'object' && Array.isArray(x!.tirar) && x!.tirar.every(texto)
    && Array.isArray(x!.trechos) && x!.trechos.every((t) => Array.isArray(t) && t.length === 2 && t.every((n) => Number.isFinite(n)))
    && Boolean(x!.textos) && typeof x!.textos === 'object' && Object.values(x!.textos).every(texto)
    && (x!.musica === null || (typeof x!.musica === 'object' && ('sem' in x!.musica || texto(x!.musica.trilha))))
    && [x!.volume, x!.tamanho, x!.velocidade].every(numOuNulo) && (x!.lugar === null || texto(x!.lugar));
}

export function lerRascunho(pid: string, versao: string): Rascunho | null {
  if (typeof window === 'undefined') return null;
  const k = chave(pid, versao);
  const cru = ler(k);
  if (!cru) return null;
  try {
    const r = JSON.parse(cru) as Rascunho;
    const velho = !(Date.now() - Date.parse(r.em) < DIAS_MS);
    if (r.v === 1 && texto(r.base) && !velho && inteira(r.agora) && Array.isArray(r.historia) && r.historia.every(inteira)) {
      if (r.mandado && !(Array.isArray(r.mandado.fora) && Array.isArray(r.mandado.dito))) delete r.mandado;
      return r;
    }
  } catch { /* ficha estragada: some */ }
  apagar(k);
  return null;
}

export function gravarRascunho(pid: string, versao: string, r: Rascunho | null): void {
  if (typeof window === 'undefined') return;
  const k = chave(pid, versao);
  if (!r) { apagar(k); return; }
  const s = JSON.stringify(r);
  try { window.localStorage.setItem(k, s); memoria.delete(k); } catch { memoria.set(k, s); }
}

/** Quantas mudanças esperam o "Refazer" neste filme. 0 no servidor, sem rascunho ou com ele já mandado. */
export function contarMudancas(pid: string, versao: string): number {
  const r = lerRascunho(pid, versao);
  return r && !r.enviado ? quantas(r.agora) : 0;
}

/** Saiu filme novo: as mudanças marcadas nos filmes anteriores deste projeto não servem mais. Devolve quantas ele tinha marcado e não
 *  mandou (`id` null): essas somem sem terem sido feitas, e a tela conta. */
export function limparRascunhos(pid: string, versaoAtual: string): number {
  if (typeof window === 'undefined') return 0;
  let perdeu = 0;
  const conta = (cru: string | null | undefined) => {
    try { const r = JSON.parse(cru ?? 'null') as Rascunho | null; if (r && !r.enviado && !r.id && inteira(r.agora)) perdeu += quantas(r.agora); } catch { /* ficha estragada */ }
  };
  const meu = `ec-mudar|${pid}|`, fica = chave(pid, versaoAtual);
  for (const k of [...memoria.keys()]) if (k.startsWith(meu) && k !== fica) { conta(memoria.get(k)); memoria.delete(k); }
  try {
    for (let i = window.localStorage.length - 1; i >= 0; i--) {
      const k = window.localStorage.key(i);
      if (k && k.startsWith(meu) && k !== fica) { conta(window.localStorage.getItem(k)); window.localStorage.removeItem(k); }
    }
  } catch { /* sem armazenamento */ }
  return perdeu;
}
