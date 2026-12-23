'use client';
// O projeto ao vivo para as telas do lápis: a leitura, o fio de eventos, a conversa e o estado da tela (tirado de
// componentes/nova/ProjetoNovo.tsx, que continua como está). Quem chama é o ProjetoLapis; as telas recebem o `Vivo` pronto.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useConversa, type Conversa } from '@/componentes/conversa/useConversa';
import { mandarAoEditor, type Resultado } from './apiLapis';
import { comEstadoVivo } from './estadoUnico';
import type { Arquivo, Evento, Projeto as TProjeto } from './estados';
import { useFioAoVivo } from './fio';
import { anunciarNoTopo } from './noTopo';
import { irEntrar } from './pendentes';
import { estadoDaTela, type EstadoTela } from './telaNova';

export type Previsao = { pronto_em: string; falta_min: number; amostras: number };
/** `quadros`: até 6 chaves de imagem do vídeo mandado (use `midia()`); faltam no motor antigo e no vídeo ainda não lido */
export type ArquivoLapis = Arquivo & { duracao_s?: number | null; quadros?: string[] | null };
export type ProjetoLapisDados = Omit<TProjeto, 'arquivos'> & { arquivos: ArquivoLapis[]; titulo?: string | null; previsao?: Previsao | null };
export type Vivo = {
  p: ProjetoLapisDados; et: EstadoTela; eventos: Evento[]; agora: number; conversa: Conversa; semSinal: boolean;
  recarregar(): void;
  /** caminho relativo a /projetos/{pid}; no 401 vai para a senha e volta para cá */
  postar<T>(caminho: string, corpo?: unknown): Promise<Resultado<T>>;
};

const RELE = ['arquivo_recebido', 'etapa_inicio', 'etapa_fim', 'estado', 'versao_pronta', 'entregue', 'qa_reprovado', 'etapa_erro', 'aviso'];
const EM_EDICAO = ['lendo', 'dirigindo', 'montando', 'conferindo'];

export function useProjetoVivo(inicial: TProjeto): Vivo {
  const pid = inicial.id;
  const [pCru, setP] = useState(inicial as ProjetoLapisDados);
  const p = useMemo(() => comEstadoVivo(pCru), [pCru]);        // erro com trabalho ainda andando não é parada
  const [eventos, setEventos] = useState<Evento[]>([]);
  const [agora, setAgora] = useState(() => Date.parse(inicial.atualizado) || 0);
  const recarga = useRef<number | undefined>(undefined);
  const ultimoEstado = useRef<{ estado: string; t: number } | null>(null);
  // o fio conta a história inteira ao abrir: evento mais velho que o projeto lido é passado, e o estado dele não vale. Sem isto, um
  // filme pronto passaria por Pedir e Editando a cada abertura, e a tela dele seria montada de novo
  const lidoEm = useRef(inicial.atualizado);

  const recarregar = useCallback(() => {
    window.clearTimeout(recarga.current);
    recarga.current = window.setTimeout(async () => {
      const pedidoEm = performance.now();
      const r = await fetch(`/api/motor/v1/projetos/${pid}`, { cache: 'no-store' }).catch(() => null);
      if (r?.status === 401) { irEntrar(pid); return; }
      const novo = r?.ok ? ((await r.json().catch(() => null)) as ProjetoLapisDados | null) : null;
      if (!novo) return;
      const u = ultimoEstado.current;
      if (u && u.t > pedidoEm) novo.estado = u.estado;         // o evento chegou depois da pergunta: vale o evento
      if (novo.atualizado > lidoEm.current) lidoEm.current = novo.atualizado;
      setP(novo);
    }, 250);
  }, [pid]);
  useEffect(() => () => window.clearTimeout(recarga.current), []);

  // em edição, relê de minuto em minuto (vídeo demorado fica calado, e a previsão anda); destravou o celular, relê na hora
  const emEdicao = EM_EDICAO.includes(p.estado);
  useEffect(() => {
    const voltou = () => { if (document.visibilityState === 'visible') recarregar(); };
    document.addEventListener('visibilitychange', voltou);
    const t = emEdicao ? window.setInterval(voltou, 60_000) : undefined;
    return () => { document.removeEventListener('visibilitychange', voltou); window.clearInterval(t); };
  }, [emEdicao, recarregar]);

  const receber = useCallback((e: Evento) => {
    setEventos((l) => [...l, e].slice(-400));
    if (e.estado && !(e.ts < lidoEm.current)) {
      ultimoEstado.current = { estado: e.estado, t: performance.now() };
      setP((x) => ({ ...x, estado: e.estado! }));
    }
    if (RELE.includes(e.tipo)) recarregar();
  }, [recarregar]);
  const fio = useFioAoVivo(pid, receber, useCallback(() => irEntrar(pid), [pid]));

  // o relógio só corre de segundo em segundo com a edição andando: com o filme na tela, redesenhar tudo à toa trava o dedo
  useEffect(() => {
    setAgora(Date.now());
    const t = window.setInterval(() => setAgora(Date.now()), emEdicao ? 1000 : 30_000);
    return () => window.clearInterval(t);
  }, [emEdicao]);

  // a conversa que ficou aberta na tela de antes não abre aqui (poria #conversa no endereço sem nada para mostrar).
  // Vem antes do useConversa de propósito: o efeito dele lê esta marca.
  useEffect(() => { try { sessionStorage.removeItem(`ec-conversa-aberta-${pid}`); } catch { /* sem armazenamento */ } }, [pid]);
  const nomes = useMemo(() => ({ versoes: p.versoes ?? [], nomes: [p.nome, p.serie?.titulo ?? '', ...p.arquivos.map((a) => a.nome)] }), [p.versoes, p.nome, p.serie?.titulo, p.arquivos]);
  const conversa = useConversa(pid, fio, { nomes, aoMudouProjeto: recarregar, contexto: () => ({ tela: 'fio' }) });

  // a pergunta da conversa chega pelo fio (o detalhe do projeto não traz `espera`): vale para o estado da tela
  const espera = conversa.montado.espera?.tipo ?? null;
  const et = useMemo(() => estadoDaTela({ ...(p as object), espera } as never, eventos, agora), [p, espera, eventos, agora]);

  // o topo de antes fica escondido, mas continua montado: com o estado anunciado, ele não fica lendo o projeto por conta própria
  useEffect(() => { anunciarNoTopo({ projeto: pid, nome: p.nome, estado: et.unico }); }, [pid, p.nome, et.unico]);
  useEffect(() => () => anunciarNoTopo(null), []);

  const postar = useCallback(async <T,>(caminho: string, corpo?: unknown): Promise<Resultado<T>> => {
    const r = await mandarAoEditor<T>(`/projetos/${pid}${caminho}`, corpo);
    if (r.ok) recarregar();
    else if (r.status === 401) irEntrar(pid);
    return r;
  }, [pid, recarregar]);

  return { p, et, eventos, agora, conversa, semSinal: fio.semSinal, recarregar, postar };
}
