// Envio direto do navegador ao R2 (multipart pré-assinado). 28/11: o arquivo de 5 a 10 GB não passa mais pelo Railway;
// o navegador fatia com File.slice, faz PUT em cada URL pré-assinada (6 a 8 em paralelo) e só avisa o servidor no fim.
// Este módulo é lógica pura (sem React) e só usa sintaxe apagável, para rodar em teste com `node --test`.
// Contrato: POST envio/iniciar, GET envio/{aid}, POST envio/{aid}/partes, POST envio/{aid}/concluir, DELETE envio/{aid}.

export type ParteUrl = { n: number; url: string };
export type ParteEnviada = { n: number; etag: string; tamanho?: number };
export type Iniciado = { arquivo_id: string; chave: string; upload_id: string; parte_bytes: number; paralelas: number; partes: ParteUrl[] };
export type Fatia = { n: number; inicio: number; fim: number };

/** Rota de envio direto indisponível (503 sem R2, rota ausente, rede): o chamador cai no envio tus. */
export class EnvioDiretoIndisponivel extends Error {}
/** Envio interrompido de propósito (pausa). */
export class EnvioPausado extends Error {}
/** Falha definitiva (sessão expirada, arquivo recusado): não adianta repetir sozinho. */
export class EnvioFalhou extends Error {
  status: number;
  constructor(msg: string, status = 0) { super(msg); this.status = status; }
}

export type Armazem = { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void };
export type PutParte = (url: string, corpo: Blob, aoProgredir: (bytes: number) => void, sinal: AbortSignal) => Promise<{ status: number; etag: string | null }>;
export type ArquivoLike = { name: string; size: number; type: string; lastModified?: number; slice(a: number, b: number): Blob };

export type Opcoes = {
  projeto: string;
  base?: string; // prefixo do proxy do motor
  fetcher?: typeof fetch;
  put?: PutParte;
  armazem?: Armazem | null;
  espera?: (ms: number) => Promise<void>;
  recuos?: number[];
  sinal?: AbortSignal;
  aoProgredir?: (enviados: number, total: number) => void;
  aoIniciar?: (info: { retomadoDe: number }) => void;
  lote?: number; // partes reassinadas por chamada
};

const MiB = 1024 * 1024;
export const RECUOS_PADRAO = [0, 1000, 3000, 5000, 10000, 20000, 30000, 60000];
const dorme = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Faixas [inicio, fim) de cada parte numerada de 1. A última leva o resto. */
export function fatiar(tamanho: number, parteBytes: number): Fatia[] {
  const lista: Fatia[] = [];
  if (tamanho <= 0 || parteBytes <= 0) return lista;
  for (let inicio = 0, n = 1; inicio < tamanho; inicio += parteBytes, n++) {
    lista.push({ n, inicio, fim: Math.min(inicio + parteBytes, tamanho) });
  }
  return lista;
}

/** Valida a resposta do iniciar: múltiplo de 1 MiB (ou arquivo menor que a parte) e no máximo 9000 partes. */
export function parteValida(parteBytes: number, tamanho: number): boolean {
  if (!Number.isInteger(parteBytes) || parteBytes <= 0) return false;
  if (Math.ceil(tamanho / parteBytes) > 9000) return false;
  return parteBytes % MiB === 0 || tamanho <= parteBytes;
}

export const chaveRetomada = (projeto: string, a: { name: string; size: number; lastModified?: number }) =>
  ['ecr2', projeto, a.name, a.size, a.lastModified ?? 0].join('|');

/** Velocidade média numa janela deslizante (bytes/s) e tempo restante em segundos. */
export class Medidor {
  janelaMs: number;
  amostras: { t: number; b: number }[] = [];
  constructor(janelaMs = 8000) { this.janelaMs = janelaMs; }
  amostrar(t: number, bytes: number) {
    this.amostras.push({ t, b: bytes });
    while (this.amostras.length > 2 && t - this.amostras[0].t > this.janelaMs) this.amostras.shift();
  }
  velocidade(): number {
    const a = this.amostras;
    if (a.length < 2) return 0;
    const dt = a[a.length - 1].t - a[0].t;
    return dt > 0 ? Math.max(0, ((a[a.length - 1].b - a[0].b) / dt) * 1000) : 0;
  }
  restante(total: number, enviados: number): number | null {
    const v = this.velocidade();
    return v > 0 ? Math.max(0, (total - enviados) / v) : null;
  }
}

/** PUT padrão no navegador (XHR, porque fetch não informa o progresso do upload). */
export const putXhr: PutParte = (url, corpo, aoProgredir, sinal) => new Promise((resolve, reject) => {
  const x = new XMLHttpRequest();
  const abortar = () => x.abort();
  sinal.addEventListener('abort', abortar, { once: true });
  x.open('PUT', url);
  x.upload.onprogress = (e) => { if (e.lengthComputable) aoProgredir(e.loaded); };
  x.onload = () => { sinal.removeEventListener('abort', abortar); resolve({ status: x.status, etag: x.getResponseHeader('ETag') }); };
  x.onerror = () => { sinal.removeEventListener('abort', abortar); reject(new Error('rede')); };
  x.onabort = () => { sinal.removeEventListener('abort', abortar); reject(new EnvioPausado('pausado')); };
  x.send(corpo);
});

function armazemPadrao(): Armazem | null {
  try { return typeof localStorage !== 'undefined' ? localStorage : null; } catch { return null; }
}

type Guardado = { aid: string; uploadId: string; tamanho: number };

export async function enviarParaR2(arquivo: ArquivoLike, op: Opcoes): Promise<{ arquivoId: string; retomadoDe: number }> {
  const fetcher = op.fetcher ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  const put = op.put ?? putXhr;
  const espera = op.espera ?? dorme;
  const recuos = op.recuos ?? RECUOS_PADRAO;
  const armazem = op.armazem === undefined ? armazemPadrao() : op.armazem;
  const lote = op.lote ?? 500;
  const sinal = op.sinal ?? new AbortController().signal;
  const raiz = `${op.base ?? '/api/motor'}/v1/projetos/${op.projeto}/envio`;
  const chaveLocal = chaveRetomada(op.projeto, arquivo);
  const total = arquivo.size;

  const json = async (url: string, metodo: string, corpo?: unknown) => {
    try {
      return await fetcher(url, {
        method: metodo, headers: corpo ? { 'content-type': 'application/json' } : undefined,
        body: corpo ? JSON.stringify(corpo) : undefined, cache: 'no-store', signal: sinal,
      });
    } catch (e) {
      if (sinal.aborted) throw new EnvioPausado('pausado');
      throw e;
    }
  };
  const lerGuardado = (): Guardado | null => {
    try { const v = armazem?.getItem(chaveLocal); return v ? (JSON.parse(v) as Guardado) : null; } catch { return null; }
  };
  const guardar = (g: Guardado) => { try { armazem?.setItem(chaveLocal, JSON.stringify(g)); } catch { /* sem armazenamento: não retoma depois de fechar */ } };
  const esquecer = () => { try { armazem?.removeItem(chaveLocal); } catch { /* ignora */ } };

  const urlsDe = async (aid: string, de: number, ate: number): Promise<ParteUrl[]> => {
    const saida: ParteUrl[] = [];
    for (let i = de; i <= ate; i += lote) {
      const r = await json(`${raiz}/${aid}/partes`, 'POST', { de: i, ate: Math.min(i + lote - 1, ate) });
      if (!r.ok) throw new EnvioFalhou('não consegui renovar o endereço de envio', r.status);
      saida.push(...((await r.json()) as { partes: ParteUrl[] }).partes);
    }
    return saida;
  };

  // 1) retomar um envio guardado, ou iniciar
  let aid = '';
  let parteBytes = 0;
  let paralelas = 6;
  const urls = new Map<number, string>();
  const feitas = new Map<number, ParteEnviada>();
  const guardado = lerGuardado();
  if (guardado && guardado.tamanho === total) {
    try {
      const r = await json(`${raiz}/${guardado.aid}`, 'GET');
      if (r.ok) {
        const est = (await r.json()) as { parte_bytes: number; enviadas: ParteEnviada[] };
        if (parteValida(est.parte_bytes, total)) {
          aid = guardado.aid; parteBytes = est.parte_bytes;
          for (const p of est.enviadas ?? []) feitas.set(p.n, p);
        }
      } else if (r.status === 401) throw new EnvioFalhou('Sua sessão expirou. Entre de novo e escolha o arquivo para continuar.', 401);
      else esquecer();
    } catch (e) {
      if (e instanceof EnvioFalhou || e instanceof EnvioPausado) throw e;
      // rede caiu no GET: tenta começar do zero abaixo
    }
  }
  if (!aid) {
    let r: Response;
    try {
      r = await json(`${raiz}/iniciar`, 'POST', { nome: arquivo.name, tamanho: total, tipo: arquivo.type || 'application/octet-stream' });
    } catch (e) {
      if (e instanceof EnvioPausado) throw e;
      throw new EnvioDiretoIndisponivel('rede no iniciar');
    }
    if (r.status === 401) throw new EnvioFalhou('Sua sessão expirou. Entre de novo e escolha o arquivo para continuar.', 401);
    if (!r.ok) throw new EnvioDiretoIndisponivel(`iniciar respondeu ${r.status}`);
    const ini = (await r.json()) as Iniciado & { ligado?: boolean };
    if (ini.ligado === false) throw new EnvioDiretoIndisponivel('envio direto desligado neste servidor');   // 200, sem erro no console
    if (!parteValida(ini.parte_bytes, total)) throw new EnvioDiretoIndisponivel('parte inválida');
    aid = ini.arquivo_id; parteBytes = ini.parte_bytes; paralelas = ini.paralelas;
    for (const p of ini.partes) urls.set(p.n, p.url);
    guardar({ aid, uploadId: ini.upload_id, tamanho: total });
  }
  paralelas = Math.min(8, Math.max(1, paralelas));

  const todas = fatiar(total, parteBytes);
  const pendentes = todas.filter((f) => !feitas.has(f.n));
  let confirmados = 0;
  for (const f of todas) if (feitas.has(f.n)) confirmados += f.fim - f.inicio;
  const retomadoDe = confirmados;
  op.aoIniciar?.({ retomadoDe });
  const emVoo = new Map<number, number>();
  const avisar = () => {
    let b = confirmados;
    for (const v of emVoo.values()) b += v;
    op.aoProgredir?.(Math.min(b, total), total);
  };
  avisar();

  // 2) fila de partes com N trabalhadores; cada parte tenta com recuo e reassina se a URL expirou
  let proxima = 0;
  let renovando: Promise<void> | null = null;
  const renovar = (n: number) => {
    // uma renovação de cada vez, da parte n até o fim, para não bombardear a API
    renovando ??= (async () => {
      try { for (const p of await urlsDe(aid, n, todas.length)) urls.set(p.n, p.url); } finally { renovando = null; }
    })();
    return renovando;
  };
  const enviarParte = async (f: Fatia) => {
    let ultimo = 'falha de rede';
    for (let tentativa = 0; tentativa <= recuos.length; tentativa++) {
      if (sinal.aborted) throw new EnvioPausado('pausado');
      if (tentativa > 0) await espera(recuos[tentativa - 1]);
      if (sinal.aborted) throw new EnvioPausado('pausado');
      try {
        if (!urls.has(f.n)) await renovar(f.n);
        const url = urls.get(f.n);
        if (!url) throw new Error('sem endereço da parte');
        emVoo.set(f.n, 0);
        const resp = await put(url, arquivo.slice(f.inicio, f.fim), (b) => { emVoo.set(f.n, b); avisar(); }, sinal);
        emVoo.delete(f.n);
        if (resp.status >= 200 && resp.status < 300) {
          feitas.set(f.n, { n: f.n, etag: resp.etag ?? '', tamanho: f.fim - f.inicio });
          confirmados += f.fim - f.inicio;
          avisar();
          return;
        }
        if (resp.status === 403 || resp.status === 400) urls.delete(f.n); // URL vencida: reassina na próxima volta
        ultimo = `R2 respondeu ${resp.status}`;
      } catch (e) {
        emVoo.delete(f.n);
        if (e instanceof EnvioPausado || sinal.aborted) throw new EnvioPausado('pausado');
        if (e instanceof EnvioFalhou) throw e;
        ultimo = e instanceof Error ? e.message : 'falha de rede';
      }
      avisar();
    }
    throw new EnvioFalhou(`a parte ${f.n} falhou depois de várias tentativas (${ultimo})`);
  };

  let erro: unknown = null;
  const trabalhador = async () => {
    while (!erro && !sinal.aborted) {
      const f = pendentes[proxima++];
      if (!f) return;
      try { await enviarParte(f); } catch (e) { erro ??= e; return; }
    }
  };
  await Promise.all(Array.from({ length: Math.min(paralelas, pendentes.length) }, trabalhador));
  if (sinal.aborted && !erro) erro = new EnvioPausado('pausado');
  if (erro) throw erro;

  // 3) ETag ausente (CORS sem ExposeHeaders): pergunta ao servidor o que o R2 guardou
  if ([...feitas.values()].some((p) => !p.etag)) {
    const r = await json(`${raiz}/${aid}`, 'GET');
    if (!r.ok) throw new EnvioFalhou('o navegador não leu o ETag das partes (CORS do bucket sem ExposeHeaders: ETag)', r.status);
    for (const p of ((await r.json()) as { enviadas: ParteEnviada[] }).enviadas ?? []) if (p.etag) feitas.set(p.n, p);
    if ([...feitas.values()].some((p) => !p.etag)) throw new EnvioFalhou('faltou o ETag de uma parte; confira o CORS do bucket');
  }

  // 4) concluir: o servidor completa o multipart, registra o arquivo e enfileira a leitura
  const partes = [...feitas.values()].sort((a, b) => a.n - b.n).map((p) => ({ n: p.n, etag: p.etag }));
  let fim: Response | null = null;
  for (let t = 0; t <= 3; t++) {
    try {
      fim = await json(`${raiz}/${aid}/concluir`, 'POST', { partes });
      if (fim.ok || (fim.status >= 400 && fim.status < 500)) break;
    } catch (e) {
      if (e instanceof EnvioPausado) throw e;
    }
    await espera(recuos[Math.min(t + 1, recuos.length - 1)]);
  }
  if (!fim || !fim.ok) throw new EnvioFalhou(`não consegui concluir o envio (${fim?.status ?? 'rede'})`, fim?.status ?? 0);
  esquecer();
  return { arquivoId: aid, retomadoDe };
}

/** Cancela de vez: aborta o multipart no servidor e esquece o envio guardado. Melhor esforço. */
export async function cancelarEnvio(projeto: string, arquivo: { name: string; size: number; lastModified?: number }, base = '/api/motor', armazem: Armazem | null = armazemPadrao()): Promise<void> {
  const chave = chaveRetomada(projeto, arquivo);
  try {
    const g = armazem?.getItem(chave);
    armazem?.removeItem(chave);
    if (g) await fetch(`${base}/v1/projetos/${projeto}/envio/${(JSON.parse(g) as Guardado).aid}`, { method: 'DELETE' });
  } catch { /* melhor esforço */ }
}
