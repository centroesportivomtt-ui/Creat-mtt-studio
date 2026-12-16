// Estado único do projeto (especificação do redesenho, seção 2). UMA função diz o que o projeto está fazendo, com o mesmo
// nome e a mesma forma no início, na cabeça do projeto, na barra, no topo (luz NO AR), no título da aba e no aviso do celular.
// Ninguém mais decide estado na tela: quem precisa de selo, frase ou ação chama `estadoDoProjeto`.
//
// Vocabulário fixo (5 chaves): editando · precisa · pronta · aprovado · parou.
// Regras que impedem a tela de mentir enquanto o motor não corrige os estados presos:
//  - `vivo` só com evento do motor há menos de 20 s (só então algo pulsa ou corre);
//  - passo aberto sem evento há mais de 10 min vira `parou` ("Sem notícia há N min");
//    sem a lista de eventos (início), vale o `atualizado` do projeto com folga de 30 min (plano B: o início não ouve o fio);
//  - versão reprovada pelo motor nunca conta como feita; fase entregue nunca tem relógio correndo.
import { ETAPA_DO_ESTADO, traduzirMensagem, type Arquivo, type Evento, type Versao } from './estados';

export type ChaveEstado = 'editando' | 'precisa' | 'pronta' | 'aprovado' | 'parou';

/** O que o botão âmbar da tela faz (quem desenha a tela liga o tipo à ação de verdade). */
export type TipoAcao = 'enviar' | 'fechar-envio' | 'pedido' | 'responder' | 'ver-segurou' | 'aprovar' | 'baixar' | 'tentar' | 'ver-falta';
export type AcaoEstado = { tipo: TipoAcao; rotulo: string };

export type EstadoUnico = {
  chave: ChaveEstado;
  /** selo em mono 13 caixa alta: EDITANDO, PRECISA DE VOCÊ, PRONTA PARA APROVAR, APROVADO, PAROU */
  selo: string;
  /** frase-modelo de até 6 palavras ("Radar lendo 34 de 56", "V25 pronta", "Parou na montagem · sem crédito") */
  frase: string;
  /** a ação âmbar da tela; null em `editando` (a barra mostra a frase viva) */
  acao: AcaoEstado | null;
  /** 0 Receber · 1 Ler · 2 Dirigir · 3 Montar · 4 Conferir · 5 Entregar */
  etapa: 0 | 1 | 2 | 3 | 4 | 5;
  /** quanto da etapa atual andou (0 a 1), quando o motor diz; null = sem medida (a régua não inventa) */
  fracao: number | null;
  /** quem trabalha agora (nome da equipe: Radar, Faísca, Lupa…) e o verbo ("lendo o material") */
  agente?: string;
  verbo?: string;
  /** contador em mono para a barra ("34 / 56"), quando existe */
  contador?: string;
  /** início desta rodada de edição (luz NO AR) ou o momento em que chegou ao estado atual */
  desdeISO: string | null;
  /** o motor mandou sinal há menos de 20 s: só então pulsa, gira ou corre relógio */
  vivo: boolean;
  /** versão em foco ("V25"), quando há */
  versao?: string;
  /** causa da parada já traduzida ("Acabou o crédito da IA.", "Sem notícia há 14 min.") */
  causa?: string;
};

export const ETAPAS_NOMES = ['Receber', 'Ler', 'Dirigir', 'Montar', 'Conferir', 'Entregar'] as const;
/** a etapa no gerúndio, para "ETAPA 3 DE 6 · DIRIGINDO" e "Parou na montagem" */
export const ETAPAS_GERUNDIO = ['Recebendo', 'Lendo', 'Dirigindo', 'Montando', 'Conferindo', 'Entregando'] as const;
const ETAPAS_NA = ['no envio', 'na leitura', 'na direção', 'na montagem', 'na conferência', 'na entrega'] as const;

export const SELO_DA_CHAVE: Record<ChaveEstado, string> = {
  editando: 'EDITANDO', precisa: 'PRECISA DE VOCÊ', pronta: 'PRONTA PARA APROVAR', aprovado: 'APROVADO', parou: 'PAROU',
};
/** o mesmo selo em caixa normal, para frases e leitores de tela */
export const NOME_DA_CHAVE: Record<ChaveEstado, string> = {
  editando: 'Editando', precisa: 'Precisa de você', pronta: 'Pronta para aprovar', aprovado: 'Aprovado', parou: 'Parou',
};

const VIVO_MS = 20_000;
const SEM_NOTICIA_MS = 10 * 60_000;
const SEM_NOTICIA_SEM_FIO_MS = 30 * 60_000;
const EDITANDO = ['lendo', 'dirigindo', 'montando', 'conferindo'];
const INDICE: Record<string, EstadoUnico['etapa']> = { recebendo: 0, lendo: 1, dirigindo: 2, montando: 3, conferindo: 4, entregue: 5, reprovado_qa: 4 };
// quem trabalha em cada etapa e o verbo curto (frase de até 6 palavras, sem nome de arquivo)
const QUEM: { agente: string; verbo: string }[] = [
  { agente: 'Trilho', verbo: 'recebendo os vídeos' },
  { agente: 'Radar', verbo: 'lendo o material' },
  { agente: 'Faísca', verbo: 'escolhendo o gancho' },
  { agente: 'Órbita', verbo: 'montando' },
  { agente: 'Lupa', verbo: 'conferindo' },
  { agente: 'Trilho', verbo: 'entregando' },
];

/** O mínimo que a função lê: serve o projeto inteiro (página) e o resumo (lista do início). */
export type ProjetoParaEstado = {
  id?: string;
  nome?: string;
  estado: string;
  atualizado?: string;
  criado?: string;
  espera?: 'pergunta' | 'confirmacao' | null;
  arquivos?: number | Arquivo[];
  versoes?: Versao[];
  dados?: { envio_fechado?: boolean; pedido?: { texto?: string } | null; aprovadas?: Record<string, { em: string; nota?: string | null }> } & Record<string, unknown>;
};

/**
 * 16/12 (onda 7, ordem do dono: "sai a versão e depois olham os quadros para ver o defeito"): tentativa interna do editor não
 * aparece. O motor marca em `dados.internas` as versões que ainda não passaram em tudo que bloqueia e põe 'tentativa_reprovada' na
 * que o portão ou a conferência segurou. Versão reprovada antiga (sem a marca) continua aparecendo como antes.
 */
export function versoesVisiveis<T extends { id: string; estado: string }>(versoes: T[] | undefined, dados?: Record<string, unknown> | null): T[] {
  const internas = Array.isArray(dados?.internas) ? (dados?.internas as unknown[]).filter((x): x is string => typeof x === 'string') : [];
  return (versoes ?? []).filter((v) => v.estado !== 'tentativa_reprovada' && !internas.includes(v.id));
}

const ms = (iso: string | null | undefined) => { const t = iso ? Date.parse(iso) : NaN; return Number.isFinite(t) ? t : null; };
const V = (id: string | null | undefined) => (id ? id.toUpperCase() : '');
const CREDITO = /cr[ée]dito|saldo insuficiente|insufficient[_ ]?(credit|balance|funds|quota)|quota[_ ]?exceeded|payment required|\b402\b/i;
const VOZ = /voz|elevenlabs|tts|fala sint/i;

/** Causa curta de uma parada, a partir da mensagem do motor (nunca o detalhe técnico). */
export function causaDaParada(msg: string | null | undefined): string {
  if (!msg) return '';
  if (CREDITO.test(msg)) return VOZ.test(msg) ? 'Acabou o crédito da IA de voz.' : 'Acabou o crédito da IA.';
  const t = traduzirMensagem(msg);
  return t.length > 80 ? `${t.slice(0, 77).trimEnd()}…` : t;
}

/**
 * O estado único do projeto. `eventos` são os do fio ao vivo (página do projeto); sem eles (lista), vale o que o resumo diz.
 * `agora` entra de fora para a tela poder re-renderizar com o relógio (e para testar).
 */
export function estadoDoProjeto(p: ProjetoParaEstado, eventos: Evento[] = [], agora: number = Date.now()): EstadoUnico {
  const evs = eventos.filter((e) => ms(e.ts) !== null);
  const ultimo = evs.length ? evs[evs.length - 1] : null;
  const ultimoMs = ultimo ? ms(ultimo.ts) : null;
  const nArquivos = Array.isArray(p.arquivos) ? p.arquivos.filter((a) => a.estado !== 'falhou').length : (p.arquivos ?? 0);
  const versoes = versoesVisiveis(p.versoes, p.dados);
  const aprovadas = p.dados?.aprovadas ?? {};

  // ---------- início desta rodada de edição: a última passagem de "parado" (recebendo, entregue, erro) para "editando"
  let inicioRodada: string | null = null;
  let estadoCorrido: string | null = null;
  for (const e of evs) {
    const est = e.tipo === 'entregue' ? 'entregue' : e.tipo === 'estado' ? e.estado
      : e.tipo === 'etapa_inicio' && e.etapa ? ETAPA_DO_ESTADO[e.etapa] ?? null : e.tipo === 'etapa_erro' ? 'erro' : null;
    if (!est) continue;
    const editando = EDITANDO.includes(est);
    if (editando && !(estadoCorrido && EDITANDO.includes(estadoCorrido))) inicioRodada = e.ts;
    estadoCorrido = est;
  }

  const base = (chave: ChaveEstado, etapa: EstadoUnico['etapa'], frase: string, acao: AcaoEstado | null, extra: Partial<EstadoUnico> = {}): EstadoUnico =>
    ({ chave, selo: SELO_DA_CHAVE[chave], frase, acao, etapa, fracao: null, desdeISO: p.atualizado ?? null, vivo: false, ...extra });

  // ---------- a conversa espera o dono: vale em qualquer fase
  if (p.espera) {
    const etapa = INDICE[p.estado] ?? 0;
    return base('precisa', etapa, p.espera === 'confirmacao' ? '1 confirmação da equipe' : '1 pergunta da equipe', { tipo: 'responder', rotulo: 'Responder' });
  }

  // ---------- parou: erro do motor
  if (p.estado === 'erro') {
    const erro = [...evs].reverse().find((e) => e.tipo === 'etapa_erro');
    const etapa = (erro?.etapa ? INDICE[ETAPA_DO_ESTADO[erro.etapa] ?? ''] : undefined) ?? 3;
    const causa = causaDaParada(erro?.mensagem);
    const semCredito = CREDITO.test(erro?.mensagem ?? '');
    return base('parou', etapa, `Parou ${ETAPAS_NA[etapa]}${semCredito ? ' · sem crédito' : ''}`,
      semCredito ? { tipo: 'ver-falta', rotulo: 'Ver o que falta' } : { tipo: 'tentar', rotulo: 'Tentar de novo' }, { causa: causa || undefined });
  }

  // ---------- a conferência segurou e espera decisão
  if (p.estado === 'reprovado_qa') {
    // 16/12 (onda 7): o editor parou antes de gastar mais e pergunta em UMA frase (nenhuma versão com defeito é mostrada)
    const pv = p.dados?.precisa_de_voce as { falta?: string } | undefined;
    if (pv && typeof pv.falta === 'string' && pv.falta) {
      const f = pv.falta.charAt(0).toUpperCase() + pv.falta.slice(1);
      return base('precisa', 4, f, { tipo: 'responder', rotulo: 'Responder' }, { agente: 'Lupa' });
    }
    const v = [...versoes].reverse().find((x) => x.estado === 'reprovada_qa');
    return base('precisa', 4, v ? `A conferência segurou a ${V(v.id)}` : 'A conferência segurou a versão', { tipo: 'ver-segurou', rotulo: 'Ver o que segurou' },
      { versao: v ? V(v.id) : undefined, agente: 'Lupa' });
  }

  // ---------- entregue: pronta para aprovar ou aprovada (nunca relógio correndo)
  if (p.estado === 'entregue') {
    const v = [...versoes].reverse().find((x) => x.estado === 'entregue');
    const nome = v ? V(v.id) : '';
    const aprov = v ? aprovadas[v.id] : undefined;
    if (aprov) return base('aprovado', 5, `${nome} aprovada`, { tipo: 'baixar', rotulo: 'Baixar' }, { versao: nome, desdeISO: aprov.em });
    return base('pronta', 5, nome ? `${nome} pronta` : 'Versão pronta', { tipo: 'aprovar', rotulo: nome ? `Aprovar a ${nome}` : 'Aprovar' },
      { versao: nome || undefined, desdeISO: v?.criado ?? p.atualizado ?? null });
  }

  // ---------- recebendo: o dono manda os vídeos, faz o pedido e fecha o envio
  if (p.estado === 'recebendo' || !EDITANDO.includes(p.estado)) {
    const fechado = Boolean(p.dados?.envio_fechado);
    const temPedido = Boolean(p.dados?.pedido?.texto);
    if (fechado && temPedido) {
      // tudo entregue pelo dono: o motor está começando (é edição, ainda na etapa de receber)
      return base('editando', 0, 'Trilho recebendo os vídeos', null, { agente: 'Trilho', verbo: 'recebendo os vídeos', vivo: ultimoMs !== null && agora - ultimoMs < VIVO_MS });
    }
    if (!nArquivos) return base('precisa', 0, 'Mande os vídeos para começar', { tipo: 'enviar', rotulo: 'Enviar os vídeos' });
    if (p.dados && !temPedido) return base('precisa', 0, 'Diga o que quer do vídeo', { tipo: 'pedido', rotulo: 'Escrever o pedido' });
    return base('precisa', 0, 'Feche o envio para começar', { tipo: 'fechar-envio', rotulo: 'Fechar envio e começar' });
  }

  // ---------- editando (lendo, dirigindo, montando, conferindo)
  const etapa = INDICE[p.estado] ?? 1;
  const vivo = ultimoMs !== null && agora - ultimoMs < VIVO_MS;
  const referencia = ultimoMs ?? ms(p.atualizado);
  const limite = ultimoMs !== null ? SEM_NOTICIA_MS : SEM_NOTICIA_SEM_FIO_MS;
  if (referencia !== null && agora - referencia > limite) {
    const min = Math.floor((agora - referencia) / 60_000);
    const quanto = min >= 120 ? `${Math.floor(min / 60)} h` : `${min} min`;
    return base('parou', etapa, `Parou ${ETAPAS_NA[etapa]} · sem notícia`, { tipo: 'tentar', rotulo: 'Tentar de novo' },
      { causa: `Sem notícia há ${quanto}.`, desdeISO: new Date(referencia).toISOString() });
  }

  // quem trabalha e quanto andou: na leitura, vídeos lidos de quantos chegaram; nas outras, o progresso do motor
  const q = QUEM[etapa];
  let fracao: number | null = null;
  let contador: string | undefined;
  let frase = `${q.agente} ${q.verbo}`;
  const versaoAtual = [...versoes].reverse().find((x) => x.estado !== 'reprovada' && x.estado !== 'entregue');
  if (etapa === 1 && nArquivos > 0) {
    const desde = ms(inicioRodada) ?? 0;
    const lidos = new Set(evs.filter((e) => e.tipo === 'etapa_fim' && e.etapa === 'analise' && e.alvo && (ms(e.ts) ?? 0) >= desde).map((e) => e.alvo)).size;
    fracao = Math.min(1, lidos / nArquivos);
    contador = `${lidos} / ${nArquivos}`;
    frase = `Radar lendo ${lidos} de ${nArquivos}`;
  } else {
    const etapaMotor = ['ingest', 'analise', 'direcao', 'montagem', 'qa', 'entrega'][etapa];
    const prog = [...evs].reverse().find((e) => e.tipo === 'etapa_progresso' && e.etapa === etapaMotor && typeof e.progresso === 'number');
    if (prog && typeof prog.progresso === 'number') fracao = Math.max(0, Math.min(1, prog.progresso > 1 ? prog.progresso / 100 : prog.progresso));
    if (versaoAtual && (etapa === 3 || etapa === 4)) frase = `${q.agente} ${q.verbo} a ${V(versaoAtual.id)}`;
  }
  return base('editando', etapa, frase, null, {
    fracao, contador, agente: q.agente, verbo: etapa === 1 ? 'lendo o material' : q.verbo, vivo,
    versao: versaoAtual ? V(versaoAtual.id) : undefined, desdeISO: inicioRodada ?? p.atualizado ?? null,
  });
}

/** "06:48" (ou "1:06:48") desde um instante: o tempo da luz NO AR. */
export function tempoDesde(iso: string | null | undefined, agora: number = Date.now()): string {
  const t = ms(iso);
  if (t === null) return '00:00';
  const s = Math.max(0, Math.floor((agora - t) / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  const dd = (n: number) => String(n).padStart(2, '0');
  return h ? `${h}:${dd(m)}:${dd(ss)}` : `${dd(m)}:${dd(ss)}`;
}
