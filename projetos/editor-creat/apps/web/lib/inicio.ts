// O que a lista do início busca de cada projeto, e quanto espera por isso (21/12). O resumo do motor não traz aprovação, vídeos
// lidos nem trabalhos; o projeto inteiro traz. Mas a lista não pode mentir por falta de vaga nem ficar presa num projeto lento.
import type { Evento, ResumoProjeto } from './estados';
import { NAO_E_EDICAO } from './estadoUnico';

/** no máximo quantos projetos de cada grupo são abertos por vez que a lista é desenhada (um grupo nunca toma a vaga do outro) */
export const COTA = 24;
export const JUNTOS = 8;
export const UM_MS = 2500;         // um projeto lento sai sem detalhe; os outros não esperam por ele
export const TUDO_MS = 4500;       // a página inteira nunca espera mais que isto

const PRONTOS = new Set(['entregue']);
const SEM_DETALHE = new Set(['esperando']);      // o resumo já traz a frase da espera
/** Quais projetos abrir, na ordem: quem está em edição ou parado, os entregues, e os que ainda estão recebendo vídeo. */
export function quemAbrir(lista: ResumoProjeto[], cota = COTA): string[] {
  const grupo = (p: ResumoProjeto) => (SEM_DETALHE.has(p.estado) ? null : PRONTOS.has(p.estado) ? 'prontos' : p.estado === 'recebendo' ? 'recebendo' : 'edicao');
  return (['edicao', 'prontos', 'recebendo'] as const).flatMap((g) => lista.filter((p) => grupo(p) === g).slice(0, cota)).map((p) => p.id);
}

/** Roda `fn` em cada item, poucos por vez, e devolve o que ficou pronto no prazo (o que falhou ou passou do prazo fica de fora). */
export async function noPrazo<T, R>(itens: T[], fn: (x: T) => Promise<R>, op: { juntos?: number; prazoMs?: number } = {}): Promise<Map<T, R>> {
  const { juntos = JUNTOS, prazoMs = TUDO_MS } = op;
  const feito = new Map<T, R>();
  const fila = [...itens];
  let acabou = false;
  const braco = async () => {
    for (let x = fila.shift(); x !== undefined && !acabou; x = fila.shift()) {
      try { const r = await fn(x); if (!acabou) feito.set(x, r); } catch { /* sem detalhe: o resumo fala por ele */ }
    }
  };
  let relogio: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([
    Promise.all(Array.from({ length: Math.min(juntos, itens.length) }, braco)),
    new Promise<void>((ok) => { relogio = setTimeout(ok, prazoMs); }),
  ]);
  clearTimeout(relogio);
  acabou = true;
  return new Map(feito);
}

/** O fio sem a conversa nem os passos miúdos: é o filtro que o motor já tem (`sem=`), e deixa a leitura pequena. */
export const caminhoDoFio = (pid: string) => `/v1/projetos/${pid}/eventos?seguir=false&sem=${[...NAO_E_EDICAO, 'passo', 'decisao'].join(',')}`;
/** Do texto do fio (SSE), só o que muda o que a lista diz: o último erro e o último sinal. */
export function resumoDoFio(sse: string): Evento[] {
  let erro: Evento | null = null, ultimo: Evento | null = null;
  for (const linha of sse.split('\n')) {
    if (!linha.startsWith('data:')) continue;
    let e: Evento;
    try { e = JSON.parse(linha.slice(5)); } catch { continue; }
    if (typeof e?.id !== 'number' || typeof e.ts !== 'string' || NAO_E_EDICAO.includes(e.tipo)) continue;
    if (e.tipo === 'etapa_erro') erro = e;
    ultimo = e;
  }
  return [erro, ultimo].filter((e, i, l): e is Evento => e !== null && l.indexOf(e) === i);
}
