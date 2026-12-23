// Aprovar com volta: o toque começa um prazo, e só no fim dele a aprovação vai para o editor (é ela que dispara a entrega).
// É módulo, não hook: ir para outra tela do site não encurta nem cancela o prazo. Fechar o aplicativo antes do fim não envia nada;
// a marca que fica no aparelho conta isso quando o filme é aberto de novo.
import { mandarAoEditor } from './apiLapis';
import { irEntrar } from './pendentes';

export type Andando = { fase: 'prazo' | 'mandando'; /** quando o prazo acaba (Date.now) */ ate: number;
  /** false = já foi para o editor: não tem volta */ desfazer(): boolean };
type Ficha = Andando & { relogio: number };

/** Celular que dormiu no meio do prazo e acordou muito depois: não aprova sozinho uma coisa que ele já esqueceu. */
const ATRASO_MS = 60_000;
export const SAIU_ANTES = 'Você saiu antes de a aprovação valer. Toque em Aprovar de novo.';
const fichas = new Map<string, Ficha>();
const valeram = new Set<string>();              // aprovadas nesta visita: o projeto leva um instante para contar
const ouvintes = new Set<() => void>();
const contar = () => { for (const o of ouvintes) o(); };
const chave = (pid: string, v: string) => `ec-aprovar|${pid}|${v}`;
const marcar = (k: string, valor: string | null) => {
  try { if (valor) window.localStorage.setItem(k, valor); else window.localStorage.removeItem(k); } catch { /* sem armazenamento */ }
};

/** Para `useSyncExternalStore`. */
export const ouvirAprovacoes = (o: () => void): (() => void) => { ouvintes.add(o); return () => { ouvintes.delete(o); }; };
export const aprovacaoAndando = (pid: string, v: string): Andando | null => fichas.get(chave(pid, v)) ?? null;
export const aprovouAgora = (pid: string, v: string): boolean => valeram.has(chave(pid, v));

/** Aprova daqui a `ms`. `aoFim(null)` = aprovado; com texto = por que não foi (vai à tela). Desfazer não chama `aoFim`. Tocar duas vezes vale uma. */
export function aprovarEm(pid: string, v: string, corpo: object, ms: number, aoFim: (erro: string | null) => void): { desfazer(): boolean } {
  const k = chave(pid, v);
  const ja = fichas.get(k);
  if (ja) return ja;
  const ate = Date.now() + ms;
  const desfazer = () => {
    const f = fichas.get(k);
    if (f?.fase !== 'prazo') return false;       // já foi para o editor: não tem volta
    window.clearTimeout(f.relogio);
    fichas.delete(k);
    marcar(k, null);
    contar();
    return true;
  };
  const relogio = window.setTimeout(async () => {
    if (Date.now() > ate + ATRASO_MS) { fichas.delete(k); contar(); aoFim(SAIU_ANTES); return; }
    fichas.set(k, { fase: 'mandando', ate, desfazer, relogio });
    contar();
    const r = await mandarAoEditor(`/projetos/${pid}/versoes/${v}/aprovar`, corpo);
    fichas.delete(k);
    marcar(k, null);
    if (r.ok) valeram.add(k);
    contar();
    if (!r.ok && r.status === 401) { irEntrar(pid); return; }
    aoFim(r.ok ? null : r.frase);
  }, ms);
  marcar(k, new Date().toISOString());
  fichas.set(k, { fase: 'prazo', ate, desfazer, relogio });
  contar();
  return { desfazer };
}

/** Fechou antes do prazo: nada foi enviado e o filme continua sem aprovação. */
export function aprovacaoPerdida(pid: string, v: string): boolean {
  if (typeof window === 'undefined' || fichas.has(chave(pid, v))) return false;
  try { return window.localStorage.getItem(chave(pid, v)) !== null; } catch { return false; }
}
/** Ele já viu a faixa (ou o filme já está aprovado): não conta de novo. */
export const esquecerPerdida = (pid: string, v: string): void => { if (!fichas.has(chave(pid, v))) marcar(chave(pid, v), null); };
