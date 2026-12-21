'use client';
// Envio direto ao R2 (multipart pré-assinado, 28/11) com queda silenciosa para o envio retomável (tus).
// Envio retomável (tus). Partes de EDITOR_ENVIO_PARTE_MB; a impressão digital inclui o projeto, então o mesmo
// arquivo em outro projeto não se mistura. Fechou a aba ou caiu a rede: escolha o mesmo arquivo e ele continua.
// 09/12: retoma sozinho (rede voltou, aba voltou a ficar visível, ou no relógio com intervalo crescente); lista também os envios
// R2 que pararam quando a página recarregou; celular sobe em 16 MB x 2; "o motor já vai ler" só depois que o motor confirma.
// Bucket sem CORS (achado no ar, 09/12): a primeira parte nem sai; o mesmo arquivo segue pelo tus e a página não tenta mais o R2.
import { useCallback, useEffect, useRef, useState } from 'react';
import * as tus from 'tus-js-client';
import { bytesLegiveis } from '@/lib/estados';
import { erroSemVersao } from '@/lib/versao';
import {
  EnvioDiretoBloqueado, EnvioDiretoIndisponivel, EnvioFalhou, EnvioPausado, Medidor, cancelarEnvio, enviarParaR2, esquecerPendenteR2, listarPendentesR2,
} from '@/lib/envioR2';

type EstadoEnvio = 'preparando' | 'enviando' | 'pausado' | 'concluido' | 'erro';
type Item = {
  chave: string; nome: string; tamanho: number; enviados: number; estado: EstadoEnvio;
  retomadoDe: number | null; velocidade: number; mensagem: string; upload?: tus.Upload; controle?: AbortController; arquivo?: File;
  /** erro de rede ou servidor fora: tenta de novo sozinho */
  retentavel?: boolean;
  /** quantas vezes já tentou sozinho desde a última vez que andou */
  tentativasAuto: number;
  /** arquivo já salvo pelo tus, mas o motor ainda não confirmou o registro */
  registrar?: { chave: string };
};
type Pendente = { tipo: 'tus' | 'r2'; id: string; nome: string; tamanho: number; fracao: number | null; url?: string };

const MSG_SESSAO = 'Sua sessão expirou. Entre de novo e escolha o arquivo para continuar.';
const MSG_CONFIRMADO = 'Recebido pelo motor. A leitura começa em seguida.';
const MSG_SEM_CONFIRMAR = 'Arquivo salvo. Esperando o motor confirmar…';
// Intervalo crescente entre as tentativas automáticas; para de tentar sozinho depois de MAX_AUTO (aí fica o botão Continuar).
const RECUO_AUTO_MS = [3_000, 10_000, 30_000, 60_000, 120_000, 300_000];
const MAX_AUTO = 12;

const ehCelular = () => typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches;

// No celular a parte é menor (16 MB): se o iPhone corta a conexão (tela bloqueada, troca de app, 4G oscilando),
// perde no máximo 16 MB em vez de 64 e retoma logo. Computador segue com EDITOR_ENVIO_PARTE_MB.
function tamanhoParte(parteMB: number): number {
  return ehCelular() ? Math.min(parteMB, 16) : parteMB;
}

const impressao = (projeto: string, f: File) => ['ec', projeto, f.name, f.size, f.lastModified].join('|');

function tempoLegivel(s: number): string {
  if (s < 60) return `${Math.max(1, Math.ceil(s))} s`;
  if (s < 3600) return `${Math.ceil(s / 60)} min`;
  const h = Math.floor(s / 3600);
  return `${h} h ${Math.ceil((s - h * 3600) / 60)} min`;
}

async function offsetRemoto(url: string): Promise<number | null> {
  try {
    const r = await fetch(url, { method: 'HEAD', headers: { 'Tus-Resumable': '1.0.0' }, cache: 'no-store' });
    if (!r.ok) return null;
    return Number(r.headers.get('Upload-Offset') ?? NaN);
  } catch {
    return null;
  }
}

export default function Envio({ projeto, parteMB, aberto, aoConcluir, aoMudarAtivos, aoMudarInterrompidos }: {
  projeto: string; parteMB: number; aberto: boolean; aoConcluir: () => void;
  /** quantos envios ainda estão subindo: a barra de comando não deixa começar a edição no meio de um envio */
  aoMudarAtivos?: (n: number) => void;
  /** quantos envios pararam (interrompidos ao recarregar, pausados, com erro): fechar o envio perderia esses vídeos */
  aoMudarInterrompidos?: (n: number) => void;
}) {
  const [itens, setItens] = useState<Item[]>([]);
  const [pendentes, setPendentes] = useState<Pendente[]>([]);
  const [arrastando, setArrastando] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  const medidas = useRef(new Map<string, { t: number; b: number }>());
  const medidores = useRef(new Map<string, Medidor>());
  const itensRef = useRef<Item[]>([]);
  // o envio direto foi bloqueado nesta página (CORS do bucket): os próximos arquivos vão direto pelo tus
  const r2Bloqueado = useRef(false);
  useEffect(() => { itensRef.current = itens; }, [itens]);

  const atualizar = useCallback((chave: string, mudanca: Partial<Item>) => {
    setItens((lista) => lista.map((i) => (i.chave === chave ? { ...i, ...mudanca } : i)));
  }, []);

  // Envios interrompidos deste projeto: os do tus (localStorage do tus) e os diretos ao R2 (chaves `ecr2|`).
  const carregarPendentes = useCallback(async () => {
    const lista: Pendente[] = [];
    try {
      const todos = await tus.defaultOptions.urlStorage.findAllUploads();
      const meus = todos.filter((u) => u.metadata?.projeto === projeto && u.uploadUrl);
      for (const u of meus) {
        const off = await offsetRemoto(u.uploadUrl!);
        if (off === null || Number.isNaN(off)) {
          if (u.urlStorageKey) await tus.defaultOptions.urlStorage.removeUpload(u.urlStorageKey);
          continue;
        }
        lista.push({ tipo: 'tus', id: u.urlStorageKey ?? u.uploadUrl!, nome: u.metadata?.nome ?? 'arquivo', tamanho: Number(u.size ?? 0), fracao: u.size ? off / Number(u.size) : null, url: u.uploadUrl! });
      }
    } catch { /* sem armazenamento do tus */ }
    try {
      for (const p of await listarPendentesR2(projeto)) lista.push({ tipo: 'r2', id: p.chave, nome: p.nome, tamanho: p.tamanho, fracao: p.fracao });
    } catch { /* sem armazenamento */ }
    setPendentes(lista);
  }, [projeto]);

  useEffect(() => { void carregarPendentes(); }, [carregarPendentes]);

  const ativos = itens.filter((i) => i.estado === 'enviando' || i.estado === 'preparando').length;
  useEffect(() => { aoMudarAtivos?.(ativos); }, [ativos, aoMudarAtivos]);
  useEffect(() => () => aoMudarAtivos?.(0), [aoMudarAtivos]);
  // um pendente do armazenamento que já está na lista desta aba (subindo, pausado ou com erro) aparece só uma vez
  const interrompidosVisiveis = pendentes.filter((x) => !itens.some((i) => i.nome === x.nome && i.tamanho === x.tamanho));
  const parados = interrompidosVisiveis.length + itens.filter((i) => i.estado === 'pausado' || i.estado === 'erro').length;
  useEffect(() => { aoMudarInterrompidos?.(parados); }, [parados, aoMudarInterrompidos]);
  useEffect(() => () => aoMudarInterrompidos?.(0), [aoMudarInterrompidos]);

  // Avisa antes de fechar a aba com envio em andamento (o envio continua depois, mas o dono precisa saber).
  useEffect(() => {
    const ativo = itens.some((i) => i.estado === 'enviando' || i.estado === 'preparando');
    if (!ativo) return;
    const aviso = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener('beforeunload', aviso);
    return () => window.removeEventListener('beforeunload', aviso);
  }, [itens]);

  // Direto ao R2: partes em paralelo, sem passar pelo servidor. Devolve false se a rota não existe (503/rede/arquivo que não é
  // vídeo nem áudio): aí o chamador usa o tus sem o dono perceber. Numa continuação, "indisponível" vira erro retentável.
  const viaR2 = useCallback(async (arquivo: File, chave: string, continuacao = false): Promise<boolean> => {
    if (r2Bloqueado.current) return false;
    const controle = new AbortController();
    const medidor = new Medidor(); // novo a cada volta: a pausa não entra na média da velocidade
    medidores.current.set(chave, medidor);
    atualizar(chave, { controle, arquivo });
    const celular = ehCelular();
    try {
      const r = await enviarParaR2(arquivo, {
        projeto, sinal: controle.signal,
        ...(celular ? { parteMB: 16, maxParalelas: 2 } : {}),
        aoAvisar: (mensagem) => atualizar(chave, { mensagem }),
        aoIniciar: ({ retomadoDe }) => { if (retomadoDe > 0) atualizar(chave, { retomadoDe, enviados: retomadoDe, mensagem: `Retomando de ${Math.floor((retomadoDe / arquivo.size) * 100)}%` }); },
        aoProgredir(enviados, total) {
          medidor.amostrar(performance.now(), enviados);
          setItens((l) => l.map((i) => (i.chave === chave ? {
            ...i, enviados, tamanho: total, estado: 'enviando', velocidade: medidor.velocidade() || i.velocidade,
            mensagem: enviados > i.enviados ? '' : i.mensagem, // aviso de falha fica até voltar a andar
            // andou de verdade: zera a contagem das tentativas automáticas
            tentativasAuto: enviados > i.enviados ? 0 : i.tentativasAuto,
          } : i)));
        },
      });
      // o concluir só responde depois que o motor registrou o arquivo e pôs a leitura na fila
      atualizar(chave, { estado: 'concluido', enviados: arquivo.size, mensagem: r.arquivoId ? MSG_CONFIRMADO : MSG_SEM_CONFIRMAR, retentavel: false });
      aoConcluir();
      return true;
    } catch (e) {
      if (e instanceof EnvioDiretoBloqueado) {
        r2Bloqueado.current = true;
        atualizar(chave, { controle: undefined, mensagem: 'Trocando para o envio alternativo…' });
        return false; // mesmo numa continuação: o chamador segue pelo tus
      }
      if (e instanceof EnvioDiretoIndisponivel) {
        if (!continuacao) return false;
        atualizar(chave, { estado: 'erro', retentavel: true, mensagem: 'Sem conexão. Tenta de novo sozinho.' });
        return true;
      }
      if (e instanceof EnvioPausado) { atualizar(chave, { estado: 'pausado', mensagem: 'Pausado. Toque em Continuar quando quiser.' }); return true; }
      if (e instanceof EnvioFalhou && !e.retentavel) {
        atualizar(chave, { estado: 'erro', retentavel: false, mensagem: e.status === 401 ? MSG_SESSAO : e.message });
        return true;
      }
      atualizar(chave, { estado: 'erro', retentavel: true, mensagem: 'A conexão caiu. Continua sozinho de onde parou.' });
      return true;
    }
  }, [projeto, atualizar, aoConcluir]);

  // tus terminou e o motor estava fora: registra de novo pelo proxy. Só diz que o motor vai ler depois do 201.
  const registrar = useCallback(async (chave: string, arquivo: { name: string; size: number }, chaveArm: string): Promise<void> => {
    let r: Response | null = null;
    try {
      r = await fetch(`/api/motor/v1/projetos/${projeto}/arquivos`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, cache: 'no-store',
        body: JSON.stringify({ chave: chaveArm, nome: arquivo.name, bytes: arquivo.size }),
      });
    } catch { r = null; }
    if (r?.ok) {
      atualizar(chave, { estado: 'concluido', enviados: arquivo.size, mensagem: MSG_CONFIRMADO, registrar: undefined, retentavel: false });
      aoConcluir();
      return;
    }
    const status = r?.status ?? 0;
    const definitivo = status === 401 || (status >= 400 && status < 500 && status !== 408 && status !== 429);
    let msg = MSG_SEM_CONFIRMAR;
    if (status === 401) msg = MSG_SESSAO;
    else if (definitivo && r) {
      try { const d = ((await r.json()) as { detail?: unknown }).detail; if (typeof d === 'string' && d.length < 300) msg = erroSemVersao(d); } catch { /* padrão */ }
    }
    atualizar(chave, { estado: 'erro', enviados: arquivo.size, registrar: { chave: chaveArm }, retentavel: !definitivo, mensagem: msg });
  }, [projeto, atualizar, aoConcluir]);

  // Envio retomável pelo próprio site (tus): caminho de reserva quando o direto ao R2 não existe ou foi bloqueado.
  const viaTus = useCallback(async (arquivo: File, chave: string) => {
    atualizar(chave, { controle: undefined, enviados: 0, retomadoDe: null, estado: 'enviando' });
    const upload = new tus.Upload(arquivo, {
      endpoint: '/api/envio',
      chunkSize: tamanhoParte(parteMB) * 1024 * 1024,
      retryDelays: [0, 1000, 3000, 5000, 10000, 20000, 30000, 60000],
      metadata: { projeto, nome: arquivo.name, filetype: arquivo.type || 'application/octet-stream' },
      fingerprint: async (f) => impressao(projeto, f as File),
      storeFingerprintForResuming: true,
      removeFingerprintOnSuccess: true,
      onProgress(enviados, total) {
        const agora = performance.now();
        const m = medidas.current.get(chave);
        let velocidade = 0;
        if (m && agora - m.t > 400) {
          velocidade = ((enviados - m.b) / (agora - m.t)) * 1000;
          medidas.current.set(chave, { t: agora, b: enviados });
        } else if (!m) medidas.current.set(chave, { t: agora, b: enviados });
        setItens((l) => l.map((i) => (i.chave === chave ? {
          ...i, enviados, tamanho: total, estado: 'enviando',
          velocidade: velocidade || i.velocidade, mensagem: '', tentativasAuto: enviados > i.enviados ? 0 : i.tentativasAuto,
        } : i)));
      },
      async onSuccess(payload) {
        const resp = payload?.lastResponse;
        const registro = resp?.getHeader('Editor-Registro');
        const chaveArm = resp?.getHeader('Editor-Chave');
        void carregarPendentes();
        if (registro === 'ok') {
          atualizar(chave, { estado: 'concluido', enviados: arquivo.size, mensagem: MSG_CONFIRMADO, retentavel: false });
          aoConcluir();
          return;
        }
        if (chaveArm) { await registrar(chave, arquivo, chaveArm); return; }
        // sem cabeçalho (proxy no meio): o arquivo subiu, mas não dá para afirmar que o motor recebeu
        atualizar(chave, { estado: 'concluido', enviados: arquivo.size, mensagem: 'Arquivo salvo. Confira na lista de material.', retentavel: false });
        aoConcluir();
      },
      onError(e) {
        const r = (e as tus.DetailedError).originalResponse;
        const corpo = r?.getBody?.();
        const status = r?.getStatus?.() ?? 0;
        const retentavel = status === 0 || status === 408 || status === 423 || status === 429 || status >= 500;
        const msg = status === 401 ? MSG_SESSAO
          : retentavel ? 'A conexão caiu. Continua sozinho de onde parou.'
            : corpo && corpo.length < 300 ? corpo : 'O envio parou. Escolha o mesmo arquivo para continuar de onde parou.';
        atualizar(chave, { estado: 'erro', mensagem: msg, retentavel });
      },
    });
    atualizar(chave, { upload });
    try {
      const anteriores = await upload.findPreviousUploads();
      if (anteriores.length) {
        const ultimo = anteriores.sort((a, b) => String(b.creationTime).localeCompare(String(a.creationTime)))[0];
        const off = ultimo.uploadUrl ? await offsetRemoto(ultimo.uploadUrl) : null;
        if (off !== null && !Number.isNaN(off)) {
          upload.resumeFromPreviousUpload(ultimo);
          atualizar(chave, { retomadoDe: off, enviados: off, mensagem: `Retomando de ${Math.floor((off / arquivo.size) * 100)}%` });
        }
      }
    } catch { /* sem envio anterior: começa do zero */ }
    upload.start();
  }, [projeto, parteMB, atualizar, aoConcluir, carregarPendentes, registrar]);

  const comecar = useCallback(async (arquivo: File) => {
    const chave = `${impressao(projeto, arquivo)}|${Date.now()}`;
    setPendentes((p) => p.filter((x) => !(x.nome === arquivo.name && x.tamanho === arquivo.size)));
    setItens((l) => [{ chave, nome: arquivo.name, tamanho: arquivo.size, enviados: 0, estado: 'preparando', retomadoDe: null, velocidade: 0, mensagem: 'Preparando…', tentativasAuto: 0 }, ...l]);
    if (await viaR2(arquivo, chave)) return;
    await viaTus(arquivo, chave);
  }, [projeto, viaR2, viaTus]);

  const [aviso, setAviso] = useState('');
  // Entre tocar em "Escolher" e o seletor devolver os vídeos, o iPhone prepara/baixa cada um (do app Dropbox ou da
  // galeria) e a página fica parada: sem este aviso parece que "o botão não vai para lugar nenhum".
  const [esperandoSeletor, setEsperandoSeletor] = useState(false);
  useEffect(() => {
    const el = entrada.current;
    if (!el) return;
    const cancelou = () => setEsperandoSeletor(false);
    el.addEventListener('cancel', cancelou);
    return () => el.removeEventListener('cancel', cancelou);
  }, []);
  // Safari antigo não avisa quando a pessoa cancela: o aviso some sozinho em 3 min
  useEffect(() => {
    if (!esperandoSeletor) return;
    const t = window.setTimeout(() => setEsperandoSeletor(false), 180_000);
    return () => window.clearTimeout(t);
  }, [esperandoSeletor]);
  const escolher = (lista: FileList | null) => {
    setEsperandoSeletor(false);
    const arquivos = lista ? Array.from(lista) : [];
    // o seletor do iPhone com arquivos do app Dropbox pode voltar VAZIO (ele precisa baixar os vídeos antes e às vezes desiste)
    setAviso(arquivos.length ? '' : 'Nenhum arquivo chegou do seletor. Vídeos do app Dropbox: o celular baixa tudo antes de entregar, '
      + 'e com vídeo grande isso pode falhar. Mais rápido: cole aqui embaixo o link do Dropbox (da pasta ou dos vídeos).');
    for (const f of arquivos) void comecar(f);
    if (entrada.current) entrada.current.value = '';
  };

  const pausar = (i: Item) => { i.controle?.abort(); void i.upload?.abort(); atualizar(i.chave, { estado: 'pausado', mensagem: 'Pausado. Toque em Continuar quando quiser.' }); };
  const continuar = useCallback((i: Item, auto = false) => {
    const tentativasAuto = auto ? i.tentativasAuto + 1 : 0;
    if (i.registrar) {
      atualizar(i.chave, { tentativasAuto, mensagem: 'Confirmando com o motor…' });
      void registrar(i.chave, { name: i.nome, size: i.tamanho }, i.registrar.chave);
      return;
    }
    atualizar(i.chave, { estado: 'enviando', mensagem: auto ? 'Reconectando…' : '', tentativasAuto });
    if (i.controle && i.arquivo) {
      const arquivo = i.arquivo;
      void viaR2(arquivo, i.chave, true).then((ok) => { if (!ok) void viaTus(arquivo, i.chave); });
      return;
    }
    i.upload?.start();
  }, [atualizar, registrar, viaR2, viaTus]);

  // ---- retomada automática: relógio com intervalo crescente, rede que volta, aba que volta a ficar visível ----
  const timers = useRef(new Map<string, number>());
  const tentarDeNovo = useCallback((chave: string) => {
    const i = itensRef.current.find((x) => x.chave === chave);
    if (!i || i.estado !== 'erro' || !i.retentavel || i.tentativasAuto >= MAX_AUTO) return;
    // aba escondida (tela bloqueada) ou sem rede: espera o visibilitychange ou o online, sem gastar tentativa
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
    continuar(i, true);
  }, [continuar]);

  useEffect(() => {
    const t = timers.current;
    const vivos = new Set<string>();
    for (const i of itens) {
      if (i.estado !== 'erro' || !i.retentavel || i.tentativasAuto >= MAX_AUTO) continue;
      vivos.add(i.chave);
      if (t.has(i.chave)) continue;
      const ms = RECUO_AUTO_MS[Math.min(i.tentativasAuto, RECUO_AUTO_MS.length - 1)];
      t.set(i.chave, window.setTimeout(() => { t.delete(i.chave); tentarDeNovo(i.chave); }, ms));
    }
    for (const [k, id] of t) if (!vivos.has(k)) { window.clearTimeout(id); t.delete(k); }
  }, [itens, tentarDeNovo]);

  useEffect(() => {
    const t = timers.current;
    const agora = () => {
      for (const i of itensRef.current) {
        if (i.estado !== 'erro' || !i.retentavel) continue;
        const id = t.get(i.chave);
        if (id !== undefined) { window.clearTimeout(id); t.delete(i.chave); }
        tentarDeNovo(i.chave);
      }
    };
    const visivel = () => { if (document.visibilityState === 'visible') agora(); };
    window.addEventListener('online', agora);
    document.addEventListener('visibilitychange', visivel);
    return () => {
      window.removeEventListener('online', agora);
      document.removeEventListener('visibilitychange', visivel);
    };
  }, [tentarDeNovo]);

  useEffect(() => () => {
    for (const id of timers.current.values()) window.clearTimeout(id);
    timers.current.clear();
  }, []);

  // Cancelar é escolha explícita do dono: para o envio, descarta o que subiu e tira da lista; só então o envio pode fechar.
  const cancelar = (i: Item) => {
    i.controle?.abort();
    if (i.arquivo && i.controle) void cancelarEnvio(projeto, i.arquivo);
    void i.upload?.abort(true).catch(() => null);
    setItens((l) => l.filter((x) => x.chave !== i.chave));
  };
  const esquecer = async (x: Pendente) => {
    try {
      if (x.tipo === 'r2') await esquecerPendenteR2(projeto, x.id);
      else if (x.id) await tus.defaultOptions.urlStorage.removeUpload(x.id);
    } catch { /* já saiu */ }
    setPendentes((l) => l.filter((y) => y.id !== x.id));
  };
  const escolherDeNovo = () => { if (aberto) entrada.current?.click(); };

  const temAtivo = ativos > 0 || itens.some((i) => i.estado === 'erro' && i.retentavel);

  return (
    <div>
      <div
        className="soltar"
        data-arrastando={arrastando}
        onDragOver={(e) => { e.preventDefault(); if (aberto) setArrastando(true); }}
        onDragLeave={() => setArrastando(false)}
        onDrop={(e) => { e.preventDefault(); setArrastando(false); if (aberto) escolher(e.dataTransfer.files); }}
      >
        {/* No celular não existe arrastar: lá o gesto é escolher os vídeos da galeria (o título some e o botão vem primeiro). */}
        <p className="soltar__grande so-mouse">Solte o material aqui</p>
        <label className="botao botao--secundario" aria-disabled={!aberto}>
          <span className="so-mouse">Escolher arquivos</span><span className="so-toque">Escolher vídeos</span>
          <input ref={entrada} id="entrada-arquivo" className="so-leitor" type="file" multiple disabled={!aberto}
            accept="video/*,audio/*,image/*,.mov,.mp4,.mts,.m4a,.wav,.zip,.pdf"
            onClick={() => setEsperandoSeletor(true)}
            onChange={(e) => escolher(e.currentTarget.files)} data-teste="entrada-arquivo" />
        </label>
        <p className="aviso">Vídeos de vários GB. Se a rede cair, continua sozinho de onde parou.</p>
        {esperandoSeletor && (
          <p className="aviso" role="status" data-teste="envio-esperando">
            Escolheu? Se o celular mostrar &quot;Preparando&quot; ou &quot;Baixando&quot;, espere nesta tela: ele está pegando os vídeos
            (do app Dropbox pode levar alguns minutos). O envio começa sozinho.
          </p>
        )}
        {!aberto && <p className="aviso">O envio foi fechado: este projeto já está sendo editado.</p>}
        {aviso && <p className="erro" role="alert" data-teste="envio-aviso">{aviso}</p>}
        <p className="aviso">No Dropbox ou no Drive? Cole o link logo abaixo (pasta também vale): o servidor baixa direto.</p>
      </div>

      {interrompidosVisiveis.length > 0 && (
        <ul className="envios" aria-label="Envios interrompidos">
          {interrompidosVisiveis.map((p) => (
            <li className="envio" key={p.id} data-estado="pausado" data-pendente={p.nome} data-tipo={p.tipo}>
              <div className="envio__linha">
                <span className="envio__nome">{p.nome}</span>
                <span className="envio__num">{p.fracao !== null ? `${Math.floor(p.fracao * 100)}%` : '…'}</span>
              </div>
              <div className="barra" role="progressbar" aria-label={`Envio interrompido de ${p.nome}`} aria-valuemin={0} aria-valuemax={100}
                aria-valuenow={p.fracao !== null ? Math.floor(p.fracao * 100) : undefined}>
                <i style={{ transform: `scaleX(${p.fracao ?? 0})` }} />
              </div>
              <div className="envio__linha">
                <p className="envio__info">Parou quando a página fechou. Escolha o mesmo arquivo: continua de onde parou.</p>
                {aberto && <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-escolher-de-novo" onClick={escolherDeNovo}>Escolher</button>}
                <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-esquecer" onClick={() => void esquecer(p)}>Cancelar</button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {itens.length > 0 && (
        <>
          {temAtivo && (
            <p className="aviso" role="status" data-teste="envio-pode-bloquear">Pode bloquear a tela: se cair, continua sozinho de onde parou.</p>
          )}
          <ul className="envios" aria-label="Envios" aria-live="polite">
            {itens.map((i) => {
              const fracao = i.tamanho ? Math.min(1, i.enviados / i.tamanho) : 0;
              const pct = Math.floor(fracao * 100);
              const falta = i.velocidade > 0 && i.estado === 'enviando' ? Math.max(0, (i.tamanho - i.enviados) / i.velocidade) : null;
              const andamento = `${bytesLegiveis(i.enviados)} de ${bytesLegiveis(i.tamanho)}`
                + `${i.velocidade && i.estado === 'enviando' ? ` · ${bytesLegiveis(i.velocidade)}/s` : ''}`
                + `${falta !== null ? ` · faltam ~${tempoLegivel(falta)}` : ''}`;
              const parado = i.estado === 'pausado' || i.estado === 'erro';
              return (
                <li className="envio" key={i.chave} data-envio={i.nome} data-estado={i.estado}
                  data-progresso={fracao.toFixed(4)} data-retomado-de={i.retomadoDe !== null && i.tamanho ? (i.retomadoDe / i.tamanho).toFixed(4) : undefined}>
                  <div className="envio__linha">
                    <span className="envio__nome">{i.nome}</span>
                    <span className="envio__num">{pct}%</span>
                  </div>
                  <div className="barra" role="progressbar" aria-label={`Envio de ${i.nome}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
                    <i style={{ transform: `scaleX(${fracao})` }} />
                  </div>
                  <div className="envio__linha">
                    <span className="envio__info" data-teste="envio-andamento">
                      {i.mensagem || andamento}
                      {i.retomadoDe !== null && i.estado === 'enviando' && !i.mensagem ? ` · retomado de ${Math.floor((i.retomadoDe / i.tamanho) * 100)}%` : ''}
                    </span>
                    {i.estado === 'enviando' && <button type="button" className="botao botao--fantasma botao--pequeno" onClick={() => pausar(i)}>Pausar</button>}
                    {parado && (i.upload || i.controle || i.registrar) && <button type="button" className="botao botao--fantasma botao--pequeno" onClick={() => continuar(i)}>Continuar</button>}
                    {i.estado !== 'concluido' && !i.registrar && (
                      <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-cancelar"
                        aria-label={`Cancelar o envio de ${i.nome}`} onClick={() => cancelar(i)}>Cancelar</button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
