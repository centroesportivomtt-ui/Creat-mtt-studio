'use client';
// Tela nova do projeto: "Contagem conferida" (projetos/editor-creat/docs/redesenho-nova-geracao-2026-12-16.md).
// Entra atrás da chave (?tela=nova ou a preferência salva no cookie ec_tela); a tela atual (Projeto.tsx) continua o padrão.
// Celular primeiro: topo, palco que mede a si mesmo, leitura e barra, nada rola (só a mesa do Trabalhando e as folhas, por
// dentro). Computador: 360 | 1fr | 440 com as gavetas abertas na pronta; nos outros estados, o rodapé e a barra do celular
// descem para baixo do palco. Uma âmbar por tela. Tudo o que aparece vem do motor; o que ele ainda não manda cai no que
// existe hoje (a frase de precisa_de_voce e a conversa).
import Link from 'next/link';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { avisar } from '../Avisos';
import AvisosNoCelular from '../AvisosNoCelular';
import Gaveta from '../Gaveta';
import LinkCliente from '../LinkCliente';
import SerieEspera from '../SerieEspera';
import BarraConversa from '../conversa/Barra';
import Fio from '../conversa/Fio';
import { AgoraNaMesa } from '../conversa/MesaAoVivo';
import { useConversa } from '../conversa/useConversa';
import * as Acoes from '@/lib/acoes';
import { contagemDoQa, itensDoPedido, juriDaVersao, lerQa, linhaDoJuri, placar, promessas, type Qa } from '@/lib/contagem';
import { comEstadoVivo, ETAPAS_GERUNDIO, restoDoRecado, tempoDesde } from '@/lib/estadoUnico';
import { filmeDaSerie, quando, rotuloModo, nomeCliente, type ClientesEntregas, type Evento, type Projeto as TProjeto } from '@/lib/estados';
import { useFioAoVivo } from '@/lib/fio';
import { anunciarNoTopo } from '@/lib/noTopo';
import { irEntrar } from '@/lib/pendentes';
import { baterClaquete } from '@/lib/som';
import { estadoDaTela, mss, numerarVersoes, type Tela } from '@/lib/telaNova';
import { filmeNaFrase, semVersao } from '@/lib/versao';
import { comApoio, fraseDaFalta, naLinguaDoDono, nomeDaFonte, NOME_LINGUAGEM, PROMESSAS } from '@/lib/vocabulario';
import Contagem from './Contagem';
import Gavetas, { type Dentro, type ItemFeito, type UsoFerramenta } from './Gavetas';
import { Circulo, Vazio } from './Lapis';
import Palco, { blocoNoTempo, type AbaGaveta, type Bloco } from './Palco';
import './nova.css';

type J = Record<string, unknown>;
const obj = (x: unknown): J => (x && typeof x === 'object' && !Array.isArray(x) ? (x as J) : {});
const arr = (x: unknown): unknown[] => (Array.isArray(x) ? x : []);
const str = (x: unknown): string | null => (typeof x === 'string' && x.trim() ? x.trim() : null);

async function lerJson(url: string): Promise<unknown | null> {
  const r = await fetch(url, { cache: 'no-store' }).catch(() => null);
  if (r?.status === 401) return { __401: true };
  if (!r?.ok) return null;
  return r.json().catch(() => null);
}

function useMidia(q: string): boolean {
  const [sim, setSim] = useState(false);
  useEffect(() => {
    const m = window.matchMedia(q);
    const f = () => setSim(m.matches);
    f();
    m.addEventListener('change', f);
    return () => m.removeEventListener('change', f);
  }, [q]);
  return sim;
}

const INICIAIS: Record<string, string> = { Faísca: 'FA', Lupa: 'LU', Trilho: 'TR', Radar: 'RA', Órbita: 'ÓR', Nimbus: 'NI' };
const iniciais = (nome?: string) => (nome ? INICIAIS[nome] ?? nome.slice(0, 2).toUpperCase() : '··');
const visto = new Set<string>();
const ARMAR_MS = 1200;
// causas de parada que chegam em inglês do servidor: a frase do dono (nunca o detalhe técnico)
const CAUSAS: [RegExp, string][] = [
  [/no space left|disk full|sem espa[çc]o/i, 'O servidor ficou sem espaço por um momento.'],
  [/out of memory|oom|killed|mem[óo]ria/i, 'O servidor ficou sem memória no meio da montagem.'],
  [/timed? ?out|tempo esgotado/i, 'Uma parte demorou demais e foi interrompida.'],
  [/connection|conex[ãa]o|network|unreachable/i, 'A conexão com um serviço caiu no meio do caminho.'],
];
function causaNaLingua(c: string | null | undefined): string {
  if (!c) return 'O editor parou no meio do caminho.';
  for (const [re, t] of CAUSAS) if (re.test(c)) return t;
  return /[a-z]{3,} (of|the|on|is|not|failed|error)\b/i.test(c) ? 'O editor parou por um problema no servidor.' : naLinguaDoDono(c);
}
/** "3 arquivos, desde 17/12 10:40. " (sem data válida, só a contagem; sem arquivo, nada) */
function fraseEnviado(e: J): string {
  const n = arr(e.arquivos).length;
  if (!n) return '';
  const t = typeof e.em === 'string' ? Date.parse(e.em) : NaN;
  const conta = n === 1 ? '1 arquivo' : `${n} arquivos`;
  return Number.isFinite(t) ? `${conta}, desde ${new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}. ` : `${conta}. `;
}
/** "HÁ 6 MIN" (ou "AGORA") para a linha do disco */
const haQuanto = (iso: string | null | undefined) => { const q = quando(iso); return !q || q === 'agora' ? 'AGORA' : q.startsWith('há ') ? q.toUpperCase() : `DESDE ${q}`; };      // a contagem não repete na mesma sessão quando o armazenamento falha

export default function ProjetoNovo({ inicial, usuario }: { inicial: TProjeto; usuario?: string }) {
  const pid = inicial.id;
  const [pCru, setP] = useState(inicial);
  const p = useMemo(() => comEstadoVivo(pCru), [pCru]);    // erro com trabalho ainda andando não é parada
  const [eventos, setEventos] = useState<Evento[]>([]);
  const [agora, setAgora] = useState(() => Date.parse(inicial.atualizado) || 0);
  const recarga = useRef<number | undefined>(undefined);
  const ultimoEstado = useRef<{ estado: string; t: number } | null>(null);
  const trava = useRef(false);

  const recarregar = useCallback(() => {
    window.clearTimeout(recarga.current);
    recarga.current = window.setTimeout(async () => {
      const pedidoEm = performance.now();
      const r = await fetch(`/api/motor/v1/projetos/${pid}`, { cache: 'no-store' }).catch(() => null);
      if (r?.ok) {
        const novo = (await r.json()) as TProjeto;
        const u = ultimoEstado.current;
        if (u && u.t > pedidoEm) novo.estado = u.estado;
        setP(novo);
      } else if (r?.status === 401) irEntrar(pid);
    }, 250);
  }, [pid]);
  useEffect(() => () => window.clearTimeout(recarga.current), []);
  // 21/12: em edição, relê o projeto de minuto em minuto. Um vídeo demorado fica calado por muito tempo, e só a lista de
  // trabalhos do motor diz se a equipe continua nele (nada de "parou" falso, nada de "editando" para sempre)
  const emEdicao = ['lendo', 'dirigindo', 'montando', 'conferindo'].includes(p.estado);
  useEffect(() => {
    if (!emEdicao) return;
    const t = window.setInterval(() => { if (document.visibilityState === 'visible') recarregar(); }, 60_000);
    return () => window.clearInterval(t);
  }, [emEdicao, recarregar]);

  const receber = useCallback((e: Evento) => {
    setEventos((l) => [...l, e].slice(-400));
    if (e.estado) {
      ultimoEstado.current = { estado: e.estado, t: performance.now() };
      setP((x) => ({ ...x, estado: e.estado! }));
    }
    if (['arquivo_recebido', 'etapa_inicio', 'etapa_fim', 'estado', 'versao_pronta', 'entregue', 'qa_reprovado', 'etapa_erro', 'aviso'].includes(e.tipo)) recarregar();
  }, [recarregar]);
  const fio = useFioAoVivo(pid, receber, useCallback(() => irEntrar(pid), [pid]));
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    setAgora(Date.now());
    const t = window.setInterval(() => setAgora(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);

  const vidRef = useRef<string | null>(null);
  const nomes = useMemo(() => ({ versoes: p.versoes ?? [], nomes: [p.nome, p.serie?.titulo ?? '', ...p.arquivos.map((a) => a.nome)] }), [p.versoes, p.nome, p.serie?.titulo, p.arquivos]);
  const conversa = useConversa(pid, fio, {
    nomes,
    aoMostrar: (d) => mostrarNoFilme(d),
    aoMudouProjeto: recarregar,
    contexto: () => {
      const v = videoRef.current;
      const t = v && v.played.length > 0 && Number.isFinite(v.currentTime) && v.currentTime > 0.2 ? Math.round(v.currentTime * 10) / 10 : undefined;
      return { tela: 'fio' as const, ...(vidRef.current && /^v[0-9]{1,3}$/.test(vidRef.current) ? { versao: vidRef.current } : {}), ...(t !== undefined ? { t_player: t } : {}) };
    },
  });

  // a pergunta da conversa chega pelo fio (o detalhe do projeto não traz `espera`): vale para o estado da tela
  const espera = conversa.montado.espera?.tipo ?? null;
  const et = useMemo(() => estadoDaTela({ ...(p as object), espera } as never, eventos, agora), [p, espera, eventos, agora]);
  const versoes = useMemo(() => numerarVersoes(p.versoes, p.dados), [p.versoes, p.dados]);
  /** o texto do motor na língua do dono e sem número de versão (lib/versao.ts, o tradutor da borda) */
  const semTecnico = useCallback((t: string) => naLinguaDoDono(semVersao(t, nomes)), [nomes]);
  const vid = et.versao?.id ?? null;
  vidRef.current = vid;
  const tela: Tela = et.tela;

  useEffect(() => { anunciarNoTopo({ projeto: pid, nome: p.nome, estado: et.unico }); }, [pid, p.nome, et.unico]);
  useEffect(() => () => anunciarNoTopo(null), []);

  // ---------- o que está dentro da versão em foco (só versão que passou: nunca tentativa) ----------
  const [qa, setQa] = useState<Qa | null>(null);
  const [qaLido, setQaLido] = useState(false);
  const [edl, setEdl] = useState<J | null>(null);
  const [juriArq, setJuriArq] = useState<unknown>(null);
  const [editavel, setEditavel] = useState<Dentro['editavel']>(null);
  const [usos, setUsos] = useState<UsoFerramenta[] | null>(null);
  const [acervo, setAcervo] = useState<Record<string, string>>({});
  const [origens, setOrigens] = useState<Record<string, J>>({});
  const temFilme = ['pronta', 'aprovado', 'entregue'].includes(tela) || (tela === 'parou' && Boolean(vid));

  useEffect(() => {
    let vivo = true;
    void lerJson(`/api/motor/v1/projetos/${pid}/versoes`).then((c) => {
      if (!vivo || !c) return;
      const m: Record<string, J> = {};
      for (const v of arr(obj(c).versoes)) { const o = obj(v); if (typeof o.id === 'string') m[o.id] = obj(o.origem); }
      setOrigens(m);
    });
    return () => { vivo = false; };
  }, [pid, p.versoes?.length, p.estado]);

  // primeira versão mostrada: não há com quem comparar, e o júri cego nem existe (nada de pedir um arquivo que dá 404)
  const primeiraMostrada = !vid || versoes.findIndex((v) => v.id === vid) <= 0;
  useEffect(() => {
    setQa(null); setQaLido(false); setEdl(null); setJuriArq(null); setEditavel(null); setUsos(null);
    if (!vid) return;
    let vivo = true;
    const base = `/api/motor/v1/arquivos/saidas/${pid}/${vid}`;
    void Promise.all([lerJson(`${base}/qa.json`), lerJson(`${base}/edl.json`)]).then(async ([q, e]) => {
      if (!vivo) return;
      if (obj(q).__401) { irEntrar(pid); return; }
      const lido = lerQa(q) ?? lerQa(et.versao?.qa);
      // o veredito do júri vem primeiro do próprio qa.json; o arquivo à parte só quando ele não trouxe e há anterior
      const temVeredito = Boolean(str(obj(lido?.checagens.find((x) => x.id === 'juri_cego')?.valor).veredito));
      const j = !temVeredito && !primeiraMostrada ? await lerJson(`${base}/juri_cego.json`) : null;
      if (!vivo) return;
      setQa(lido); setQaLido(true); setEdl(e ? obj(e) : null); setJuriArq(j);
    });
    void lerJson(`/api/motor/v1/projetos/${pid}/versoes/${vid}/editavel`).then((c) => {
      if (!vivo) return;
      const o = obj(c);
      setEditavel(c ? {
        pronto: o.pronto === true,
        arquivos: arr(o.arquivos).map(obj).filter((a) => typeof a.url === 'string' && typeof a.qual === 'string')
          .map((a) => ({ qual: String(a.qual), nome: String(a.nome ?? ''), url: String(a.url), bytes: typeof a.bytes === 'number' ? a.bytes : undefined })),
      } : { pronto: false, arquivos: [], motivo: 'A montagem editável sai quando a versão passa na conferência.' });
    });
    void lerJson('/api/motor/v1/ferramentas').then((c) => {
      if (!vivo) return;
      const lista = arr(obj(obj(c).gasto_mes).ultimos).map(obj)
        .filter((u) => u.projeto === pid && (u.versao_tecnica === vid || u.versao === vid));
      const vistos = new Set<string>();
      setUsos(lista.flatMap((u) => {
        const chave = `${u.funcao}|${u.ferramenta}`;
        if (vistos.has(chave)) return [];
        vistos.add(chave);
        return [{ funcao: naLinguaDoDono(String(u.funcao ?? 'Parte do filme')), nome: comApoio(naLinguaDoDono(String(u.ferramenta_nome ?? u.ferramenta ?? '').replace(/\s*\([^)]*\)/g, ''))), porque: str(u.porque) ? naLinguaDoDono(String(u.porque)) : null }];
      }));
    });
    return () => { vivo = false; };
  }, [pid, vid]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!edl) return;
    let vivo = true;
    void lerJson('/api/motor/v1/acervo?limite=500').then((c) => {
      if (!vivo || !c) return;
      const m: Record<string, string> = {};
      for (const t of arr(obj(c).tipos)) for (const f of arr(obj(t).familias)) for (const i of arr(obj(f).itens)) {
        const o = obj(i);
        if (typeof o.id === 'string' && typeof o.titulo === 'string') m[o.id] = o.titulo;
      }
      setAcervo(m);
    });
    return () => { vivo = false; };
  }, [edl]);

  const criterios = useMemo(() => contagemDoQa(qa), [qa]);
  const pl = placar(criterios);
  const indice = versoes.findIndex((v) => v.id === vid);
  const juri = useMemo(() => juriDaVersao(qa, juriArq, indice <= 0), [qa, juriArq, indice]);
  const blocos: Bloco[] = useMemo(() => arr(edl?.blocos).map(obj).filter((b) => typeof b.t0 === 'number' && typeof b.t1 === 'number')
    .map((b, k) => ({ id: String(b.id ?? k), funcao: typeof b.funcao === 'string' ? b.funcao : undefined, t0: Number(b.t0), t1: Number(b.t1) })), [edl]);
  const idLing = str(obj(obj(edl?.origem).linguagem).id);
  const linguagem = idLing ? NOME_LINGUAGEM[idLing] ?? naLinguaDoDono(idLing.replace(/_/g, ' ')) : null;
  const clientePedido = str(obj(p.dados?.pedido).cliente);
  const cliente = clientePedido ? nomeCliente(clientePedido) : null;

  // o que mudou em cada versão (origem da versão, sem número técnico): a lista inteira vai para a gaveta Versões; na tela da
  // pronta fica só a primeira mudança, inteira, com "e mais N" quando há mais (nunca cortada no meio com reticências)
  const mudancasDe = useCallback((id: string) => {
    const o = origens[id] ?? {};
    return (str(o.resumo) ? [String(o.resumo)] : arr(o.mudancas).map(String)).map((x) => naLinguaDoDono(semVersao(x, { ...nomes, ids: true }))).map((x) => x.replace(/[.;\s]+$/, '')).filter(Boolean);
  }, [origens, nomes]);
  const fraseMudou = useMemo(() => {
    if (!vid) return '';
    if (indice <= 0) return 'Primeira montagem do seu pedido.';
    const lista = mudancasDe(vid);
    if (!lista.length) return 'Nova montagem depois da anterior.';
    const t = lista[0];
    const mais = lista.length > 1 ? ` E mais ${lista.length - 1} ${lista.length === 2 ? 'mudança' : 'mudanças'}.` : '';
    return `O que mudou: ${t.charAt(0).toLowerCase()}${t.slice(1)}.${mais}`;
  }, [vid, indice, mudancasDe]);

  const feito: ItemFeito[] = useMemo(() => {
    const out: ItemFeito[] = [];
    const ac = obj(edl?.acervo);
    const nome = (id: string) => acervo[id] ?? naLinguaDoDono(id.replace(/[_-]+/g, ' ')).replace(/^./, (c) => c.toUpperCase());
    const lut = obj(ac.lut);
    if (typeof lut.id === 'string') out.push({ tipo: 'filtro', nome: `${nome(lut.id)} ${Math.round(Number(lut.intensidade ?? 0) * 100)}%`, apoio: 'Filtro de cor. A porcentagem é a força usada no filme.' });
    const tx = obj(ac.textura);
    if (typeof tx.id === 'string') out.push({ tipo: 'textura', nome: `${nome(tx.id)} ${Math.round(Number(tx.opacidade ?? 0) * 100)}%`, apoio: 'Textura. No filme vai sempre fraquinha.' });
    const modelo = str(obj(edl?.legendas).modelo);
    if (modelo) out.push({ tipo: 'legenda', nome: modelo === 'legenda_cinetica' ? 'Palavra que acende' : modelo === 'legenda_cinema' ? 'Legenda de cinema' : 'Legenda fiel à fala', apoio: 'Estilo da legenda.' });
    const trilha = str(obj(edl?.trilha).chave);
    if (trilha) {
      const id = trilha.split('/').pop()?.replace(/\.[a-z0-9]+$/i, '') ?? trilha;
      out.push({ tipo: 'trilha', nome: nome(id), apoio: 'Trilha do acervo da casa.' });
    }
    return out;
  }, [edl, acervo]);

  const novidade = criterios.find((c) => c.id === 'novidade');
  // só entram na lista a pronta e a que virou ajuste (numerarVersoes): segurada antiga e erro nunca aparecem
  const ROTULO_V: Record<string, string> = { entregue: 'PRONTA', reprovada: 'AJUSTE PEDIDO' };
  const dentro: Dentro = {
    pedidoTexto: str(p.dados?.pedido?.texto), modo: p.dados?.pedido?.modo ? rotuloModo(p.dados.pedido.modo).replace(/^[^\p{L}]+/u, '') : null,
    criterios, promessas: promessas(qa), itens: itensDoPedido(qa), juri, linguagem, blocos,
    novidade: novidade && novidade.estado !== 'nao_medido' ? novidade.medida : null, feito, usos, editavel,
    versoes: [...versoes].reverse().map((v) => {
      const aprov = Boolean(p.dados?.aprovadas?.[v.id]);
      const i = versoes.indexOf(v);
      const mud = mudancasDe(v.id).map((x) => `${x.charAt(0).toUpperCase()}${x.slice(1)}.`);
      return { id: v.id, nome: v.nome === 'Filme anterior' ? 'Anterior' : 'Atual', quando: v.quando, atual: v.id === vid, selo: aprov ? 'APROVADA' : ROTULO_V[v.estado] ?? 'PRONTA',
        frases: i === 0 ? ['Primeira montagem.'] : mud.length ? mud : ['Nova montagem.'] };
    }),
    aoIrPara: (t) => { const v = videoRef.current; if (v) { v.currentTime = t; } setGaveta(null); },
    aoPedir: (texto) => { setGaveta(null); escreverNaConversa(texto); },
  };

  // ---------- interação ----------
  const computador = useMidia('(min-width: 1024px)');
  const reduzido = useMidia('(prefers-reduced-motion: reduce)');
  const [gaveta, setGaveta] = useState<AbaGaveta | null>(null);
  const [abaColuna, setAbaColuna] = useState<AbaGaveta>('pedido');
  const [assistindo, setAssistindo] = useState(false);
  const [mudo, setMudo] = useState(true);
  const [lapis, setLapis] = useState(false);
  const [tAtual, setTAtual] = useState(0);
  const [contando, setContando] = useState(false);
  const [desenhar, setDesenhar] = useState(false);
  const [dica, setDica] = useState(false);
  const [batendo, setBatendo] = useState(false);
  const [folha, setFolha] = useState<null | 'cliente' | 'avise' | 'aprovar'>(null);
  const [erro, setErro] = useState('');
  // "Aprovar" só vale depois de um instante: o botão âmbar troca de "Assistir" para "Aprovar" no mesmo lugar, e um toque duplo
  // nervoso não pode aprovar sem o dono ter visto o filme
  const [armando, setArmando] = useState(false);
  const armadoEm = useRef(0);
  const armar = () => { armadoEm.current = Date.now(); setArmando(true); window.setTimeout(() => setArmando(false), ARMAR_MS); };

  // página de entregas (pública para quem tem o link): com ela ligada, o dono escolhe o cliente ou aprova SEM mandar, como na
  // tela atual (mesmo contrato: GET /entregas/clientes?projeto=; POST aprovar com {cliente} ou {entregas:false})
  const [clientesEnt, setClientesEnt] = useState<ClientesEntregas | null>(null);
  const [clienteEnt, setClienteEnt] = useState('');
  const [mandarEnt, setMandarEnt] = useState(true);
  useEffect(() => {
    let vivo = true;
    void lerJson(`/api/motor/v1/entregas/clientes?projeto=${encodeURIComponent(pid)}`).then((c) => {
      const o = obj(c) as Partial<ClientesEntregas>;
      if (!vivo || !o.ligado || !Array.isArray(o.clientes) || !o.clientes.length) return;
      setClientesEnt(o as ClientesEntregas);
      setClienteEnt((x) => x || o.sugerido || o.padrao || o.clientes![0].slug);
    });
    return () => { vivo = false; };
  }, [pid]);

  // a cópia chega conferida: uma vez por versão, só na pronta, nunca com movimento reduzido
  useEffect(() => {
    if (tela !== 'pronta' || !vid || !qaLido) return;
    const chave = `copia-vista-${pid}-${vid}`;
    let ja = visto.has(chave);
    try { ja = ja || localStorage.getItem(chave) === '1'; } catch { /* sem armazenamento: vale a sessão */ }
    if (ja) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { visto.add(chave); try { localStorage.setItem(chave, '1'); } catch { /* */ } return; }
    setContando(true);
  }, [tela, vid, qaLido, pid]);
  const fimContagem = useCallback(() => {
    if (!vid) return;
    const chave = `copia-vista-${pid}-${vid}`;
    visto.add(chave);
    try { localStorage.setItem(chave, '1'); } catch { /* */ }
    setContando(false);
    setDesenhar(true);
    window.setTimeout(() => setDica(true), 300);
    window.setTimeout(() => setDica(false), 3800);
  }, [pid, vid]);

  useEffect(() => { setAssistindo(false); setLapis(false); }, [vid, tela]);

  const assistir = () => {
    const v = videoRef.current;
    if (!v) return;
    setLapis(false);
    if (!assistindo) armar();
    setAssistindo(true);
    setMudo(false);
    v.muted = false;
    void v.play().catch(() => { v.muted = true; setMudo(true); void v.play().catch(() => {}); });
  };
  const sairDoFilme = () => { videoRef.current?.pause(); setAssistindo(false); };
  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    const fim = () => setAssistindo(false);
    v.addEventListener('ended', fim);
    return () => v.removeEventListener('ended', fim);
  });

  async function postar(caminho: string, corpo?: unknown): Promise<unknown | null> {
    setErro('');
    const r = await fetch(`/api/motor/v1/projetos/${pid}${caminho}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo ?? {}) }).catch(() => null);
    if (!r) { setErro('Sem conexão com o editor. Tente de novo.'); return null; }
    const c = await r.json().catch(() => null);
    if (!r.ok) {
      if (r.status === 401) { irEntrar(pid); return null; }
      // o texto do motor passa pela tabela de vocabulário e perde o número técnico; nunca o código do erro
      const d = typeof obj(c).detail === 'string' ? semTecnico(String(obj(c).detail)) : '';
      setErro(d ? Acoes.maiuscula(d) : 'O editor não conseguiu agora. Tente de novo.');
      return null;
    }
    recarregar();
    return c;
  }
  /** o toque em "Aprovar": com as entregas ligadas, primeiro a folha que diz para onde vai (e deixa aprovar sem mandar) */
  function pedirAprovar() {
    if (!vid || Date.now() - armadoEm.current < ARMAR_MS) return;
    if (clientesEnt) { setFolha('aprovar'); return; }
    void aprovar();
  }
  async function aprovar() {
    if (!vid || trava.current) return;
    trava.current = true;
    setBatendo(true);
    navigator.vibrate?.(8);
    baterClaquete();
    try {
      const corpo = clientesEnt ? (mandarEnt ? (clienteEnt ? { cliente: clienteEnt } : {}) : { entregas: false }) : {};
      const c = await postar(`/versoes/${vid}/aprovar`, corpo);
      if (c) { avisar.ok('Filme aprovado. Corta!'); videoRef.current?.pause(); setAssistindo(false); setFolha(null); }
    } finally { trava.current = false; setBatendo(false); }
  }
  /** "Ver o filme em 0:12" (e a etiqueta de uma fala): a conversa fecha, o palco volta para a tela e o filme vai ao ponto. O player só
   *  existe com a conversa fechada, então espera ele montar e saber a duração antes de mexer no tempo. */
  function mostrarNoFilme(d: { versao?: string; tempo_s?: number }) {
    if (!temFilme || !vid) { avisar.info(vid ? 'O filme volta para esta tela quando a edição terminar.' : 'Ainda não tem filme para mostrar.'); return; }
    if (d.versao && d.versao !== vid) { avisar.info(`Aqui toca ${filmeNaFrase(vid, versoes)}. O ponto pedido é ${filmeNaFrase(d.versao, versoes, 'de')}.`); return; }
    const limite = Date.now() + 5000;
    const ir = () => {
      const v = videoRef.current;
      if (!v || !v.isConnected || v.readyState < 1) { if (Date.now() < limite) window.setTimeout(ir, 80); return; }
      v.pause();
      if (typeof d.tempo_s === 'number') v.currentTime = Math.max(0, Math.min(d.tempo_s, Number.isFinite(v.duration) ? Math.max(0, v.duration - 0.05) : d.tempo_s));
      setContando(false);
      v.focus({ preventScroll: true });
    };
    window.setTimeout(ir, 60);
  }
  const marcar = () => {
    const v = videoRef.current;
    if (!vid) { conversa.abrir(); return; }
    v?.pause();
    setAssistindo(false);
    const t = v && Number.isFinite(v.currentTime) ? Math.max(0, Math.round(v.currentTime * 100) / 100) : 0;
    if (!conversa.ligada) { avisar.info('A conversa está desligada. Ligue para marcar.'); conversa.abrir(); return; }
    conversa.setRespondendo(null);
    conversa.setMarca({ versao: vid, t });
    conversa.abrir();
    window.setTimeout(() => conversa.campoRef.current?.focus({ preventScroll: true }), 80);
  };
  const escreverNaConversa = (texto: string) => {
    if (texto) conversa.setTexto(texto, 'texto');
    conversa.abrir();
    window.setTimeout(() => conversa.campoRef.current?.focus({ preventScroll: true }), 80);
  };

  // Parou: o que dá para tentar de novo (mesma rota e guarda da tela atual)
  const [opcoes, setOpcoes] = useState<Acoes.Opcoes | null>(null);
  const [tentando, setTentando] = useState(false);
  useEffect(() => {
    if (tela !== 'parou') { setOpcoes(null); return; }
    let vivo = true;
    void Acoes.refazerOpcoes(pid).then((r) => { if (vivo && r.ok) setOpcoes(r.dados); else if (!r.ok && r.status === 401) irEntrar(pid); });
    return () => { vivo = false; };
  }, [tela, pid, p.estado]);
  async function tentarDeNovo(o: Acoes.Opcao) {
    if (trava.current) return;
    trava.current = true;
    setTentando(true);
    setErro('');
    try {
      const r = await Acoes.refazer(pid, o);
      if (r.ok) { if (typeof r.dados.estado === 'string') setP((x) => ({ ...x, estado: r.dados.estado })); recarregar(); }
      else if (r.status === 401) irEntrar(pid);
      else setErro(r.erro);
    } finally { trava.current = false; setTentando(false); }
  }

  // atalhos do computador: espaço toca e pausa, setas andam 1 s, A aprova, M marca
  useEffect(() => {
    if (!computador) return;
    const f = (e: KeyboardEvent) => {
      const alvo = e.target as HTMLElement | null;
      if (conversa.aberta || gaveta || folha || (alvo && /^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(alvo.tagName)) || e.metaKey || e.ctrlKey || e.altKey) return;
      const v = videoRef.current;
      if (e.key === ' ' && v) { e.preventDefault(); if (v.paused) assistir(); else v.pause(); }
      else if (e.key === 'ArrowRight' && v) v.currentTime = Math.min(v.duration || 0, v.currentTime + 1);
      else if (e.key === 'ArrowLeft' && v) v.currentTime = Math.max(0, v.currentTime - 1);
      else if ((e.key === 'a' || e.key === 'A') && tela === 'pronta') pedirAprovar();
      else if ((e.key === 'm' || e.key === 'M') && temFilme) marcar();
    };
    window.addEventListener('keydown', f);
    return () => window.removeEventListener('keydown', f);
  });

  // ---------- a conversa: o fio da tela atual, aberto por cima (folha própria, em qualquer estado) ----------
  const barraRef = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!conversa.aberta) return;
    const el = barraRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const raiz = document.documentElement;
    const medir = () => raiz.style.setProperty('--altura-comando', `${Math.ceil(el.getBoundingClientRect().height)}px`);
    medir();
    const ro = new ResizeObserver(medir);
    ro.observe(el);
    return () => { ro.disconnect(); raiz.style.removeProperty('--altura-comando'); };
  }, [conversa.aberta]);

  // o topo geral do site (Projetos · Mais) fica por baixo da tela nova, que cobre a página inteira: some da tela, do leitor de
  // tela e do teclado enquanto ela está aberta (na conversa também: a volta é uma só, a "‹ Projeto" do próprio fio)
  useEffect(() => {
    const topo = document.querySelector<HTMLElement>('header.topo');
    if (!topo) return;
    const antes = { display: topo.style.display, inert: topo.hasAttribute('inert'), oculto: topo.getAttribute('aria-hidden') };
    topo.setAttribute('inert', '');
    topo.setAttribute('aria-hidden', 'true');
    topo.style.display = 'none';
    return () => {
      topo.style.display = antes.display;
      if (!antes.inert) topo.removeAttribute('inert');
      if (antes.oculto === null) topo.removeAttribute('aria-hidden'); else topo.setAttribute('aria-hidden', antes.oculto);
    };
  }, []);

  // o nome do estado é um só em toda a tela nova (a luz do topo, a faixa da conversa)
  const LUZ: Record<Tela, { tipo: string; texto: string; classe: string }> = {
    trabalhando: { tipo: 'ar', texto: 'NO AR', classe: 'chip chip--vivo' }, conferindo: { tipo: 'ar', texto: 'NO AR', classe: 'chip chip--vivo' },
    pronta: { tipo: 'ok', texto: 'PRONTA', classe: 'chip chip--ok' }, precisa: { tipo: 'vez', texto: 'SUA VEZ', classe: 'chip chip--neutro' },
    aprovado: { tipo: 'ok', texto: 'APROVADO', classe: 'chip chip--ok' }, entregue: { tipo: 'ok', texto: 'ENTREGUE', classe: 'chip chip--ok' },
    esperando: { tipo: 'espera', texto: et.unico.selo, classe: 'chip chip--neutro' },
    parou: { tipo: 'parou', texto: 'PAROU', classe: 'chip chip--erro' }, recebendo: { tipo: 'vez', texto: 'ANTES DE COMEÇAR', classe: 'chip chip--neutro' },
  };

  if (conversa.aberta) {
    return (
      <main className="pagina pagina--comando pj-pagina nv-conversa" data-conversa="aberta" data-teste="conversa-nova">
        <Fio c={conversa} arquivos={p.arquivos.map((a) => a.id)} semGastoZerado palco={{ nome: p.nome, estado: p.estado, rotuloEstado: LUZ[tela].texto,
          classeEstado: LUZ[tela].classe, tc: '', correndo: false }} />
        <div className="barra-comando" role="region" aria-label="Conversa" ref={barraRef}>
          <BarraConversa c={conversa} comando={null} />
        </div>
      </main>
    );
  }

  // ---------- peças comuns ----------
  const desde = tempoDesde(et.unico.desdeISO, agora);
  const luz: { tipo: string; texto: ReactNode } = tela === 'trabalhando' || tela === 'conferindo'
    ? { tipo: 'ar', texto: <>NO AR<b className="nv-luz__tempo"> {desde}</b></> }
    : { tipo: LUZ[tela].tipo, texto: LUZ[tela].texto };

  const topo = (
    <header className="nv-topo" data-flutua={assistindo ? 'sim' : undefined}>
      {assistindo ? (
        <button type="button" className="nv-icone" onClick={sairDoFilme} aria-label="Voltar para o filme" data-teste="sair-do-filme">
          <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      ) : (
        <Link className="nv-icone" href="/projetos" aria-label="Voltar para Projetos" data-teste="voltar-projetos">
          <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </Link>
      )}
      <h1 className="nv-topo__nome">{p.nome}{filmeDaSerie(p.serie) && <small className="nv-topo__serie">{filmeDaSerie(p.serie)}</small>}</h1>
      <p className="nv-luz" data-luz={luz.tipo} data-teste="luz-nova"><span className="nv-luz__ponto" aria-hidden="true" />{luz.texto}</p>
      {temFilme && vid && (
        <button type="button" className="nv-icone nv-topo__som" onClick={() => { const v = videoRef.current; const m = !mudo; setMudo(m); if (v) v.muted = m; }}
          aria-label={mudo ? 'Ligar o som do filme' : 'Desligar o som do filme'} aria-pressed={!mudo}>
          {mudo ? <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /><path d="M16 9.5l5 5M21 9.5l-5 5" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" /></svg>
            : <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /><path d="M16 9a4.5 4.5 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" /></svg>}
        </button>
      )}
    </header>
  );

  const botaoConversa = (
    <button type="button" className="nv-botao nv-botao--icone" onClick={conversa.abrir} data-teste="abrir-conversa-nova"
      aria-label={conversa.montado.espera ? 'Abrir a conversa: a equipe espera sua resposta' : 'Abrir a conversa com a equipe'}>
      <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M4.5 5.5h15v10h-8l-4.5 3.5v-3.5h-2.5z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /></svg>
      {conversa.montado.espera && <span className="nv-ponto-vez" aria-hidden="true" />}
    </button>
  );
  const microfone = <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>;
  const sino = <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 20.5h4" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" strokeLinecap="round" /></svg>;
  const disco = (agente: string | undefined, linha1: string, linha2: string, cor?: 'ok') => (
    <div className="nv-disco" data-cor={cor}>
      <span className="nv-disco__bola" data-girando={cor ? undefined : 'sim'} aria-hidden="true">{iniciais(agente)}</span>
      <p className="nv-disco__texto"><b>{linha1}</b><span className="nv-mono">{linha2}</span></p>
    </div>
  );
  const regua = (etapa: number) => (
    <div className="nv-regua" role="img" aria-label={`Etapa ${etapa + 1} de 6: ${ETAPAS_GERUNDIO[etapa]}`}>
      {ETAPAS_GERUNDIO.map((_, k) => <i key={k} data-situacao={k < etapa ? 'feito' : k === etapa ? 'agora' : 'falta'} />)}
    </div>
  );

  // ---------- o palco ----------
  const src = vid && et.versao?.video ? `/api/motor/v1/arquivos/${et.versao.video}#t=0.1` : null;
  const plano = (() => {
    const ps = arr(edl?.planos).map(obj);
    const x = ps.find((q) => typeof q.t0 === 'number' && typeof q.t1 === 'number' && tAtual >= Number(q.t0) && tAtual < Number(q.t1));
    if (!x) return null;
    const s = Number(x.s0 ?? 0) + (tAtual - Number(x.t0)) * Number(x.vel ?? 1);
    return { fonte: String(x.fonte ?? ''), s };
  })();
  const palco = (
    <Palco
      modo={temFilme && src ? 'filme' : tela === 'conferindo' ? 'conferindo' : tela === 'parou' ? 'parou' : 'vazio'}
      src={src} videoRef={videoRef} linguagem={linguagem} cliente={cliente} blocos={blocos} mudo={mudo}
      assistindo={assistindo} laterais={tela === 'pronta' && !computador} aprovado={tela === 'aprovado' || tela === 'entregue'}
      lapis={lapis} aoLapis={tela === 'pronta' ? setLapis : undefined} aoPlay={tela === 'pronta' || tela === 'aprovado' || tela === 'entregue' ? assistir : undefined}
      aoAbrirGaveta={tela === 'pronta' ? setGaveta : undefined}
      aoTempo={(t) => setTAtual(t)}
      sobre={contando ? <Contagem criterios={criterios} aoTerminar={fimContagem} />
        : tela === 'conferindo' ? <div className="nv-lider" aria-hidden="true"><span className="nv-lider__varre" /><span className="nv-lider__aro" /><span className="nv-lider__aro nv-lider__aro--2" /><span className="nv-lider__cruz" /><span className="nv-lider__palavra">conferindo</span></div>
        : null} />
  );

  // ---------- leitura, rodapé e barra de cada estado ----------
  let rodape: ReactNode = null;
  let barra: ReactNode = null;
  let corpoSemPalco: ReactNode = null;

  const veredito = (
    <button type="button" className="nv-veredito" onClick={() => (computador ? setAbaColuna('pedido') : setGaveta('pedido'))} data-teste="veredito"
      aria-label={`${pl.feitos} de ${pl.total} ${pl.frase} ${linhaDoJuri(juri)} Abrir o pedido`}>
      <span className="nv-veredito__placar">
        <span className="nv-mono">{pl.feitos} de {pl.total}</span>
        {!contando && <Circulo desenhar={desenhar && !reduzido} className="nv-veredito__circulo" />}
      </span>
      <span className="nv-veredito__texto">
        <b>{pl.frase}</b>
        <span data-tom={juri.caso === 'perdeu' ? 'vez' : undefined}>{juri.caso === 'perdeu' && <span aria-hidden="true">~ </span>}{linhaDoJuri(juri) || (pl.ressalva ? pl.ressalva.medida : '')}</span>
      </span>
      <svg className="nv-veredito__seta" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
    </button>
  );

  if (tela === 'pronta') {
    const blocoAgora = blocoNoTempo(blocos, tAtual);
    rodape = lapis ? (
      <div className="nv-leitura nv-faixa-lapis" data-teste="faixa-lapis" role="status">
        <p className="nv-selo-mono nv-tinta-lapis">NESTE SEGUNDO · {mss(tAtual)}</p>
        <p className="nv-corpo">{plano ? `Imagem do ${nomeDaFonte(plano.fonte)}, aos ${mss(plano.s)}.` : 'A montagem deste filme não diz o que entrou neste segundo.'}{blocoAgora ? ` Bloco: ${blocoAgora}.` : ''}</p>
        <button type="button" className="nv-botao nv-botao--sec nv-botao--pequeno" onClick={() => setLapis(false)}>Fechar o lápis</button>
      </div>
    ) : assistindo ? null : (
      <div className="nv-leitura">
        {computador && linguagem && <p className="nv-ling">{linguagem}</p>}
        <button type="button" className="nv-mudou" onClick={() => (computador ? setAbaColuna('versoes') : setGaveta('versoes'))} data-teste="mudou"
          aria-label={`${fraseMudou} Ver todas as mudanças`}>{fraseMudou}</button>
        {qaLido ? veredito : <p className="nv-apoio">Lendo as conferências…</p>}
        {dica && !computador && <p className="nv-dica" role="status">Segure o filme e veja o que fiz</p>}
        {computador && blocos.length > 0 && (
          <div className="nv-notas">
            <p className="nv-selo-mono">O FILME EM BLOCOS</p>
            <ol className="nv-blocos">{blocos.map((b) => (
              <li key={b.id}><button type="button" className="nv-bloco" data-agora={tAtual >= b.t0 && tAtual < b.t1 ? 'sim' : undefined}
                onClick={() => { const v = videoRef.current; if (v) v.currentTime = b.t0; }}>
                <span className="nv-mono">{mss(b.t0)}</span><span className="nv-bloco__nome">{blocoNoTempo([b], b.t0) ?? 'Trecho'}</span>
              </button></li>))}
            </ol>
          </div>
        )}
      </div>
    );
    // no computador o filme já está à vista (especificação 3.6): a âmbar é "Aprovar" desde o começo, e o play e o Lápis viram
    // botões da coluna (o trilho do celular não aparece ali). No celular, a âmbar troca de "Assistir" para "Aprovar" no play,
    // com um instante de trava contra o toque duplo (outro botão, outra chave: o foco não passa de um para o outro).
    const botaoAprovar = (
      <button key="aprovar" type="button" className="nv-botao nv-botao--vez" onClick={pedirAprovar} disabled={batendo || armando} data-teste="aprovar-novo">
        <span className={`claquete${batendo ? ' claquete--bateu' : ''}`} aria-hidden="true" />{batendo ? 'Batendo…' : 'Aprovar o filme'}
      </button>
    );
    barra = (
      <>
        {computador || assistindo ? botaoAprovar : (
          <button key="assistir" type="button" className="nv-botao nv-botao--vez" onClick={assistir} data-teste="assistir-novo">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor" /></svg>Assistir ao filme
          </button>
        )}
        {computador && (
          <button type="button" className="nv-botao nv-botao--sec" onClick={() => (assistindo ? sairDoFilme() : assistir())} data-teste="assistir-coluna"
            aria-label={assistindo ? 'Pausar o filme' : 'Assistir ao filme'}>
            {assistindo ? <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5h3v13H8zM13 5.5h3v13h-3z" fill="currentColor" /></svg>
              : <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor" /></svg>}
            <span className="nv-botao__texto">{assistindo ? 'Pausar' : 'Assistir'}</span>
          </button>
        )}
        {computador && (
          <button type="button" className="nv-botao nv-botao--sec" onClick={() => { videoRef.current?.pause(); setAssistindo(false); setLapis(!lapis); }}
            aria-pressed={lapis} data-teste="lapis-coluna">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M5 19l1-4.5L15.5 5a2 2 0 0 1 2.8 0l.7.7a2 2 0 0 1 0 2.8L9.5 18z M13.5 7l3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /></svg>
            <span className="nv-botao__texto">Lápis</span>
          </button>
        )}
        <button type="button" className="nv-botao nv-botao--sec nv-botao--marcar" onClick={marcar} data-teste="marcar-novo" aria-label="Marcar este ponto e falar o ajuste">
          {microfone}<span className="nv-botao__texto">Marcar</span>
        </button>
        {botaoConversa}
      </>
    );
  } else if (tela === 'trabalhando') {
    const etapa = et.unico.etapa;
    const lidos = p.arquivos.filter((a) => a.estado !== 'falhou');
    corpoSemPalco = (
      <div className="nv-mesa" data-teste="mesa-nova">
        <div className="nv-mesa__col">
          {regua(etapa)}
          <p className="nv-selo-mono">ETAPA {etapa + 1} DE 6 · {ETAPAS_GERUNDIO[etapa].toUpperCase()}</p>
          <h2 className="nv-titulo">{et.unico.frase}</h2>
          {linguagem && <p className="nv-apoio">Linguagem escolhida: <b>{linguagem}</b></p>}
          <AgoraNaMesa agora={conversa.montado.agora} compacto />
          <p className="nv-selo-mono nv-espaco">DO SEU MATERIAL</p>
          <ul className="nv-contato" aria-label="Seus vídeos">
            {lidos.map((a, k) => (
              <li key={a.id} className="nv-contato__item" data-estado-arquivo={a.estado}>
                <span className="nv-contato__n">Vídeo {k + 1}</span>
                <span className="nv-apoio">{a.estado === 'analisado' ? 'lido' : a.estado === 'ingerido' ? 'lendo as falas' : 'na fila'}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="nv-mesa__col">
          <p className="nv-selo-mono">SEU PEDIDO</p>
          <p className="nv-corpo nv-citacao">{p.dados?.pedido?.texto ? `«${p.dados.pedido.texto}»` : 'Sem pedido escrito.'}</p>
          <p className="nv-selo-mono nv-espaco">ANTES DE TE MOSTRAR</p>
          <ul className="nv-lista nv-lista--curta">
            <li className="nv-linha"><span className="nv-sinal" data-estado="nao_medido"><Vazio /></span><div><p className="nv-linha__titulo">Montar o filme</p></div></li>
            <li className="nv-linha"><span className="nv-sinal" data-estado="nao_medido"><Vazio /></span><div><p className="nv-linha__titulo">Conferir antes de te mostrar</p></div></li>
          </ul>
          <p className="nv-apoio">A nova versão só aparece quando passar em tudo.</p>
        </div>
      </div>
    );
    barra = <>{disco(et.unico.agente, `${et.unico.agente ?? 'Equipe'} ${et.unico.verbo ?? 'trabalhando'}`, haQuanto(et.unico.desdeISO))}
      <button type="button" className="nv-botao nv-botao--sec nv-botao--avise" onClick={() => setFolha('avise')} data-teste="me-avise" aria-label="Me avise quando sair">{sino}<span className="nv-botao__texto">Me avise</span></button>{botaoConversa}</>;
  } else if (tela === 'conferindo') {
    const demorado = (agora - (Date.parse(et.unico.desdeISO ?? '') || agora)) > 10 * 60_000;
    rodape = (
      <div className="nv-leitura">
        {regua(4)}
        <h2 className="nv-titulo">Conferindo antes de te mostrar</h2>
        <p className="nv-apoio">A nova versão só aparece quando passar em tudo.</p>
        <ul className="nv-promessas" aria-label="As 6 conferências de acabamento">
          {PROMESSAS.map((x) => <li key={x.id}><Vazio tamanho={20} /><span>{x.nome}</span></li>)}
        </ul>
        {demorado && <p className="nv-filete">Ainda conferindo. Prefiro demorar a te mostrar com erro.</p>}
      </div>
    );
    barra = <>{disco('Lupa', 'Lupa conferindo', haQuanto(et.unico.desdeISO))}
      <button type="button" className="nv-botao nv-botao--sec nv-botao--avise" onClick={() => setFolha('avise')} data-teste="me-avise" aria-label="Me avise quando sair">{sino}<span className="nv-botao__texto">Me avise</span></button>{botaoConversa}</>;
  } else if (tela === 'precisa') {
    const pv = obj(p.dados?.precisa_de_voce);
    const pg = obj(pv.pergunta);
    const temPergunta = Boolean(str(pg.pergunta));
    const texto = temPergunta ? naLinguaDoDono(semVersao(String(pg.pergunta), nomes))
      : et.pergunta === 'conversa' ? (espera === 'confirmacao' ? 'A equipe precisa de uma confirmação sua para seguir.' : 'A equipe tem uma pergunta para você. Ela está na conversa.')
      : fraseDaFalta(str(pv.falta) ?? str(pv.frase), nomes) || 'A conferência achou um defeito e segurou o filme. Me diga como seguir.';
    const sim = temPergunta && str(pg.sim) ? semVersao(String(pg.sim), nomes) : null;
    const textoSim = temPergunta && str(pg.texto_sim) ? semVersao(String(pg.texto_sim), nomes) : null;   // 18/12: o pedido inteiro, sem a conversa perguntar qual item
    corpoSemPalco = (
      <div className="nv-pergunta" data-teste="pergunta-nova">
        {temPergunta && str(pg.fala) && (
          <div className="nv-pergunta__fala">
            <p className="nv-selo-mono">{(str(pg.rotulo_fala) ?? 'O QUE ELE DIZ').toUpperCase()}</p>
            <p className="nv-corpo">«{String(pg.fala)}»{str(pg.fonte) ? ` · ${nomeDaFonte(String(pg.fonte))}` : ''}</p>
          </div>
        )}
        {!temPergunta && p.dados?.pedido?.texto && (
          <div className="nv-pergunta__fala">
            <p className="nv-selo-mono">SEU PEDIDO</p>
            <p className="nv-corpo nv-citacao">«{p.dados.pedido.texto}»</p>
          </div>
        )}
        <p className="nv-selo-mono nv-tinta-vez">UMA PERGUNTA</p>
        <h2 className="nv-pergunta__texto">{texto}</h2>
        {temPergunta && str(pg.perde) && <p className="nv-corpo"><span className="nv-selo-mono">SE TIRAR </span>{naLinguaDoDono(semVersao(String(pg.perde), nomes))}</p>}
        <p className="nv-apoio nv-calma">{et.pergunta === 'conversa' ? 'Responda do seu jeito, por texto ou áudio. Depois da resposta, a equipe segue sozinha.'
          : 'Tentei resolver sozinho antes de te chamar. Depois da resposta, confiro tudo de novo.'}</p>
        <div className="nv-pergunta__acoes">
          {et.pergunta === 'conversa' ? (
            <button type="button" className="nv-botao nv-botao--vez nv-botao--largo" onClick={() => conversa.abrir()} data-teste="responder-novo">Responder</button>
          ) : (
            <>
              <button type="button" className="nv-botao nv-botao--vez nv-botao--largo" data-teste="pergunta-sim"
                onClick={() => escreverNaConversa(textoSim ?? (sim ? `${sim}.` : 'Pode tentar outro caminho.'))}>{sim ?? 'Pode tentar outro caminho'}</button>
              <button type="button" className="nv-botao nv-botao--sec nv-botao--largo" onClick={() => escreverNaConversa('')} data-teste="pergunta-outra">
                {microfone}{temPergunta ? 'Prefiro outra saída' : 'Prefiro explicar'}
              </button>
            </>
          )}
        </div>
      </div>
    );
  } else if (tela === 'aprovado' || tela === 'entregue') {
    const db = obj(p.dados?.dropbox);
    const enviado = vid ? obj(obj(db.enviados)[vid]) : {};
    const ligado = Boolean(str(db.pedido));
    rodape = (
      <div className="nv-leitura">
        <p className="nv-carimbo" data-teste="carimbo">{tela === 'entregue' ? 'Entregue' : 'Aprovado'}</p>
        {tela === 'entregue' ? (
          <>
            <h2 className="nv-titulo">Está na sua pasta do Dropbox</h2>
            <p className="nv-apoio">{fraseEnviado(enviado)}O cliente pode aprovar pelo link, sem baixar nada.</p>
          </>
        ) : ligado ? (
          <>
            <h2 className="nv-titulo">Levando para a sua pasta do Dropbox</h2>
            <div className="nv-progresso-ok" aria-hidden="true"><i /></div>
          </>
        ) : (
          <>
            <h2 className="nv-titulo">Filme aprovado</h2>
            <p className="nv-apoio">A entrega no Dropbox ainda não está ligada neste projeto. Mande o link ao cliente por aqui.</p>
          </>
        )}
        <button type="button" className="nv-linha-acao" onClick={() => setGaveta('feito')} data-teste="levar-programa">
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M3.5 7.5h6l2 2h9v9a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 3.5 18.5z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" /></svg>
          <span><b>Levar para o seu programa</b><span className="nv-apoio">Premiere, DaVinci Resolve e Final Cut</span></span>
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
        </button>
      </div>
    );
    barra = tela === 'aprovado' && ligado
      ? <>{disco('Trilho', 'Trilho entregando', 'NO DROPBOX', 'ok')}{botaoConversa}</>
      : <><button type="button" className="nv-botao nv-botao--vez" onClick={() => setFolha('cliente')} data-teste="link-cliente-novo">Mandar o link ao cliente</button>{botaoConversa}</>;
  } else if (tela === 'esperando') {
    corpoSemPalco = (
      <div className="nv-pergunta" data-teste="esperando-nova">
        <p className="nv-selo-mono">{et.unico.selo}</p>
        <h2 className="nv-pergunta__texto">{et.unico.frase}.</h2>
        <p className="nv-apoio">{restoDoRecado(et.unico)}{/precisa de você|conversa/.test(et.unico.recado ?? '') ? '' : ' Você não precisa fazer nada.'}</p>
        {p.serie?.titulo && <p className="nv-corpo"><span className="nv-selo-mono">ESTE FILME </span>{p.serie.titulo}{p.serie.foco ? `: ${p.serie.foco}` : ''}</p>}
        {p.estado === 'esperando' && p.serie && <SerieEspera pid={pid} serie={p.serie} classe="nv-botao nv-botao--sec" aoSoltar={recarregar} />}
      </div>
    );
    barra = <><button type="button" className="nv-botao nv-botao--sec nv-botao--largo" onClick={() => setFolha('avise')} data-teste="me-avise">{sino}Me avise quando sair</button>{botaoConversa}</>;
  } else if (tela === 'recebendo') {
    corpoSemPalco = (
      <div className="nv-pergunta" data-teste="recebendo-nova">
        <p className="nv-selo-mono">ANTES DE COMEÇAR</p>
        <h2 className="nv-pergunta__texto">{et.unico.frase}.</h2>
        <p className="nv-apoio">O envio dos vídeos e o pedido ficam na tela de envio. Assim que a edição começar, esta tela acompanha.</p>
        <div className="nv-pergunta__acoes">
          <a className="nv-botao nv-botao--vez nv-botao--largo" href={`/projetos/${pid}?tela=envio`} data-teste="abrir-envio">{et.unico.acao?.rotulo ?? 'Abrir o envio'}</a>
        </div>
      </div>
    );
    barra = botaoConversa;
  } else if (tela === 'parou') {
    const sugerida = opcoes && opcoes.sugerida !== null ? opcoes.opcoes[opcoes.sugerida] ?? null : null;
    const semCredito = et.unico.acao?.tipo === 'ver-falta';
    rodape = (
      <div className="nv-leitura">
        <div className="nv-cartela" data-teste="cartela-parou">
          <p className="nv-cartela__titulo">{et.unico.frase.toUpperCase()}</p>
          <p className="nv-cartela__causa">{causaNaLingua(et.unico.causa)}</p>
          <p className="nv-cartela__apoio">Nada do seu material se perdeu. {semCredito ? 'Coloque crédito na conta e peça para tentar de novo.'
            : sugerida ? `Toque em Tentar de novo: ${sugerida.faz.charAt(0).toLowerCase()}${sugerida.faz.slice(1)}` : 'Toque em Pedir na conversa para a equipe continuar.'}</p>
        </div>
      </div>
    );
    barra = <>
      {semCredito || !sugerida ? (
        <button type="button" className="nv-botao nv-botao--vez" onClick={() => conversa.abrir()} data-teste="parou-conversa">{semCredito ? 'Ver o que falta' : 'Pedir na conversa'}</button>
      ) : (
        <button type="button" className="nv-botao nv-botao--vez" disabled={tentando} onClick={() => void tentarDeNovo(sugerida)} data-teste="tentar-novo">{tentando ? 'Tentando…' : 'Tentar de novo'}</button>
      )}
      {botaoConversa}
    </>;
  }

  const comPalco = !corpoSemPalco;
  const colunaGavetas = computador && tela === 'pronta';
  return (
    <div className="nv pelicula" data-tela={tela} data-assistindo={assistindo ? 'sim' : undefined} data-contando={contando ? 'sim' : undefined} data-folha={folha ?? undefined}
      data-computador={computador ? 'sim' : undefined} data-teste="tela-nova">
      {topo}
      {comPalco ? <main className="nv-centro" aria-label="Filme">{palco}</main> : <main className="nv-centro nv-centro--mesa">{corpoSemPalco}</main>}
      <div className="nv-lado">
        {rodape && <div className="nv-rodape">{rodape}</div>}
        {erro && <p className="nv-erro" role="alert">{erro}</p>}
        {barra && <div className="nv-barra" role="region" aria-label="Próximo passo">{barra}</div>}
      </div>
      {colunaGavetas && <Gavetas modo="coluna" aba={abaColuna} aoTrocar={setAbaColuna} aoFechar={() => {}} d={dentro} />}
      {!colunaGavetas && gaveta && <Gavetas modo="folha" aba={gaveta} aoTrocar={setGaveta} aoFechar={() => setGaveta(null)} d={dentro} />}
      <Gaveta aberta={folha === 'cliente'} aoMudar={(a) => !a && setFolha(null)} titulo="Mandar o link ao cliente" teste="folha-cliente">
        {vid && folha === 'cliente' && <LinkCliente pid={pid} versao={vid} />}
      </Gaveta>
      <Gaveta aberta={folha === 'aprovar'} aoMudar={(a) => !a && setFolha(null)} titulo="Aprovar o filme" teste="folha-aprovar">
        {folha === 'aprovar' && clientesEnt && (
          <div className="nv-folha-aprovar">
            <label className="nv-campo">
              <span className="nv-selo-mono">VAI PARA AS ENTREGAS DE</span>
              <select className="entrada nv-escolha" value={clienteEnt} disabled={!mandarEnt} onChange={(e) => setClienteEnt(e.currentTarget.value)} data-teste="aprovar-cliente">
                {clientesEnt.clientes.map((c) => <option key={c.slug} value={c.slug}>{nomeCliente(c.slug, c.nome)}</option>)}
              </select>
            </label>
            <label className="nv-marcar">
              <input type="checkbox" checked={mandarEnt} onChange={(e) => setMandarEnt(e.currentTarget.checked)} data-teste="aprovar-mandar" />
              <span>Mandar para a página de entregas ao aprovar</span>
            </label>
            <p className="nv-apoio">{mandarEnt
              ? 'O filme sobe sozinho para a página de entregas desse cliente. A página é pública: quem tiver o link vê o filme, a legenda e as outras entregas da página.'
              : 'O filme fica só aqui no editor. Dá para mandar para a página depois, com um toque.'}</p>
            {erro && <p className="nv-erro" role="alert">{erro}</p>}
            <button type="button" className="nv-botao nv-botao--vez nv-botao--largo" onClick={() => void aprovar()} disabled={batendo} data-teste="aprovar-confirmar">
              <span className={`claquete${batendo ? ' claquete--bateu' : ''}`} aria-hidden="true" />{batendo ? 'Batendo…' : mandarEnt ? `Aprovar e mandar` : `Aprovar sem mandar`}
            </button>
          </div>
        )}
      </Gaveta>
      <Gaveta aberta={folha === 'avise'} aoMudar={(a) => !a && setFolha(null)} titulo="Me avise quando sair" teste="folha-avise">
        {folha === 'avise' && <AvisosNoCelular variante="projeto" usuario={usuario} />}
      </Gaveta>
    </div>
  );
}
