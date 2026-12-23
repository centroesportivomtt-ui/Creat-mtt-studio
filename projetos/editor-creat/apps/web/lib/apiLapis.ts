// Conversa das telas do lápis com o editor (pelo proxy do site). Toda resposta vem num formato só, com a frase pronta para a tela:
// quem chama nunca trata exceção nem lê `detail`. Serve dentro e fora de componente (lib/mudar.ts, lib/aprovarDepois.ts).
import { semJargao } from './textoLapis';

export type Falha = {
  ok: false;
  /** 0 = sem internet */
  status: number;
  /** código da tabela 2.2 do contrato ('base_mudou', 'ocupado'…) ou null */
  codigo: string | null;
  /** vai à tela como está */
  frase: string;
  /** o resto do detalhe ('versao_atual', 'frase_id'…) */
  extra: Record<string, unknown>;
};
export type Resultado<T> = { ok: true; dados: T } | Falha;

const SEM_REDE = 'Sem internet agora. Tente de novo quando a rede voltar.';
const obj = (x: unknown): Record<string, unknown> => (x && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : {});

function falha(status: number, corpo: unknown): Falha {
  const d = obj(corpo).detail;
  const { codigo, frase, ...extra } = obj(d);
  // {codigo, frase} já nasce na língua do dono; texto solto de rota antiga passa pela tradução; lista (campo inválido) é técnica
  const dita = typeof frase === 'string' ? frase : typeof d === 'string' && status < 500 ? semJargao(d) : '';
  return {
    ok: false, status, codigo: typeof codigo === 'string' ? codigo : null, extra,
    frase: dita || (status === 401 ? 'Entre com a senha de novo.' : status >= 500 ? 'O editor não respondeu agora. Tente de novo em instantes.' : 'O editor não conseguiu agora. Tente de novo.'),
  };
}

async function chamar<T>(caminho: string, init: RequestInit): Promise<Resultado<T>> {
  const r = await fetch(`/api/motor/v1${caminho}`, { cache: 'no-store', ...init }).catch(() => null);
  if (!r) return { ok: false, status: 0, codigo: null, frase: SEM_REDE, extra: {} };
  const corpo: unknown = await r.json().catch(() => null);
  return r.ok ? { ok: true, dados: corpo as T } : falha(r.status, corpo);
}
/** GET. `caminho` começa em "/projetos/…" */
export const lerDoEditor = <T>(caminho: string): Promise<Resultado<T>> => chamar<T>(caminho, {});
/** POST com corpo JSON */
export const mandarAoEditor = <T>(caminho: string, corpo?: unknown): Promise<Resultado<T>> =>
  chamar<T>(caminho, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo ?? {}) });

// ---------- 2.4: as falas escolhidas e as descartadas (Editando e "Veja o que foi feito") ----------
export type LinhaRoteiro = { id: string; texto: string; /** null = ainda não escolheu */ fica: boolean | null };
export type Roteiro = { fase: 'lendo' | 'lido' | 'escolhido' | 'mudanca'; lidas: number; escolhidas: number; linhas: LinhaRoteiro[] };
export const lerRoteiro = (pid: string): Promise<Resultado<Roteiro>> => lerDoEditor<Roteiro>(`/projetos/${pid}/roteiro`);
