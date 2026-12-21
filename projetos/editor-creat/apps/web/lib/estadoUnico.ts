// Estado único do projeto (especificação do redesenho, seção 2). UMA função diz o que o projeto está fazendo, com o mesmo
// nome e a mesma forma no início, na cabeça do projeto, na barra, no topo (luz NO AR), no título da aba e no aviso do celular.
// Ninguém mais decide estado na tela: quem precisa de selo, frase ou ação chama `estadoDoProjeto`.
//
// Vocabulário fixo (6 chaves): editando · espera · precisa · pronta · aprovado · parou. `espera` (21/12) é o filme que ainda não começou
// porque a vez não chegou (outro filme na frente, ou o filme anterior da série): não é parada, não pede nada e não acende o NO AR.
// Regras que impedem a tela de mentir enquanto o motor não corrige os estados presos:
//  - `vivo` só com evento do motor há menos de 20 s (só então algo pulsa ou corre);
//  - 21/12: trabalho de edição rodando ou na fila (`jobs`), ou sinal recente do motor, nunca é `parou`. O `atualizado` do projeto
//    só anda quando o ESTADO muda (ler 23 vídeos leva mais de 30 min no mesmo estado), então sozinho ele não prova parada;
//  - sem trabalho nenhum na fila e sem sinal há mais de 10 min (30 min quando só há o `atualizado`), aí sim vira `parou`;
//  - vídeos lidos saem do estado de cada arquivo, nunca da contagem de eventos (a tela só guarda os últimos 400);
//  - conversa e resposta de cliente não são sinal da edição: escrever num projeto parado não o faz parecer editando;
//  - nenhum número de versão sai daqui (lib/versao.ts);
//  - versão reprovada pelo motor nunca conta como feita; fase entregue nunca tem relógio correndo.
import { ETAPA_DO_ESTADO, traduzirMensagem, type Arquivo, type Evento, type Job, type Serie, type Versao } from './estados';
import { semVersao } from './versao';

export type ChaveEstado = 'editando' | 'espera' | 'precisa' | 'pronta' | 'aprovado' | 'parou';

/** O que o botão âmbar da tela faz (quem desenha a tela liga o tipo à ação de verdade). */
export type TipoAcao = 'enviar' | 'fechar-envio' | 'pedido' | 'responder' | 'ver-segurou' | 'aprovar' | 'baixar' | 'tentar' | 'ver-falta';
export type AcaoEstado = { tipo: TipoAcao; rotulo: string };

export type EstadoUnico = {
  chave: ChaveEstado;
  /** selo em mono 13 caixa alta: EDITANDO, PRECISA DE VOCÊ, PRONTA PARA APROVAR, APROVADO, PAROU */
  selo: string;
  /** frase-modelo de até 6 palavras ("Radar lendo 34 de 56", "Filme pronto", "Parou na montagem") */
  frase: string;
  /** uma frase inteira para quem está parado ou esperando: o que houve e o que o dono faz (cartão do início) */
  recado?: string;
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
  /** entregue, mas sem saber se já foi aprovado (o detalhe não veio): a tela não cobra nada do dono */
  incerto?: boolean;
  /** causa da parada já traduzida ("Acabou o crédito da IA.", "A equipe não dá sinal há 14 min.") */
  causa?: string;
};

export const ETAPAS_NOMES = ['Receber', 'Ler', 'Dirigir', 'Montar', 'Conferir', 'Entregar'] as const;
/** a etapa no gerúndio, para "ETAPA 3 DE 6 · DIRIGINDO" e "Parou na montagem" */
export const ETAPAS_GERUNDIO = ['Recebendo', 'Lendo', 'Dirigindo', 'Montando', 'Conferindo', 'Entregando'] as const;
const ETAPAS_NA = ['no envio', 'na leitura', 'na direção', 'na montagem', 'na conferência', 'na entrega'] as const;

export const SELO_DA_CHAVE: Record<ChaveEstado, string> = {
  editando: 'EDITANDO', espera: 'NA FILA', precisa: 'PRECISA DE VOCÊ', pronta: 'PRONTA PARA APROVAR', aprovado: 'APROVADO', parou: 'PAROU',
};
/** o mesmo selo em caixa normal, para frases e leitores de tela */
export const NOME_DA_CHAVE: Record<ChaveEstado, string> = {
  editando: 'Editando', espera: 'Na fila', precisa: 'Precisa de você', pronta: 'Pronta para aprovar', aprovado: 'Aprovado', parou: 'Parou',
};

const VIVO_MS = 20_000;
const SEM_NOTICIA_MS = 10 * 60_000;
const SEM_NOTICIA_SEM_FIO_MS = 30 * 60_000;
const FILA_MS = 60_000;                 // entre um passo e outro o próximo fica uns segundos na fila: isso não é espera
const FILA_LONGA_MS = 60 * 60_000;
// não contam como sinal da edição (a conversa e o cliente falam com projeto parado também)
export const NAO_E_EDICAO = ['fala_dono', 'fala_editor', 'ferramenta', 'pergunta', 'confirmacao', 'resposta', 'turno_fim', 'mostrar', 'aviso', 'cliente'];
// estados que o motor grava fora do caminho comum: a revisão da leitura (/revisao) e a organização do material
const APELIDO: Record<string, string> = { analisando: 'lendo', catalogando: 'dirigindo' };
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
  /** os trabalhos do motor neste projeto (vêm no projeto inteiro; o resumo da lista não traz) */
  jobs?: Job[];
  /** o filme numa série ("Filme 2 de 4") e de quem ele espera a vez */
  serie?: Serie | null;
  /** o resumo da lista já diz se o filme foi aprovado (campo pedido ao motor); ausente = não se sabe */
  aprovado?: boolean | null;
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
const CREDITO = /cr[ée]dito|saldo insuficiente|insufficient[_ ]?(credit|balance|funds|quota)|quota[_ ]?exceeded|payment required|\b402\b/i;
const VOZ = /voz|elevenlabs|tts|fala sint/i;

// trabalhos de fundo do motor (cópia na nuvem, página de entregas, Dropbox): não são a edição, podem ficar na fila por dias
const DE_FUNDO = new Set(['entregas', 'espelho', 'dropbox', 'master']);
const ATIVO = new Set(['rodando', 'pendente']);
/** O trabalho de edição que está rodando (ou, sem nenhum rodando, o próximo da fila). null = nada na fila deste projeto. */
export function trabalhoAtivo(jobs: Job[] | undefined): Job | null {
  const ativos = (jobs ?? []).filter((j) => ATIVO.has(j.estado) && !DE_FUNDO.has(j.etapa));
  return ativos.find((j) => j.estado === 'rodando') ?? ativos[0] ?? null;
}
/** O motor marcou erro, mas a edição continua (outro vídeo na fila, uma nova tentativa): vale o trabalho que está andando. */
export function comEstadoVivo<T extends { estado: string; jobs?: Job[] }>(p: T): T {
  if (APELIDO[p.estado]) return { ...p, estado: APELIDO[p.estado] };
  if (p.estado !== 'erro') return p;
  const j = trabalhoAtivo(p.jobs);
  if (!j) return p;
  const est = j.etapa === 'ingest' ? 'lendo' : ETAPA_DO_ESTADO[j.etapa] ?? 'montando';
  return { ...p, estado: EDITANDO.includes(est) ? est : 'conferindo' };
}
const haQuantoTempo = (min: number) => (min >= 2880 ? `${Math.floor(min / 1440)} dias` : min >= 60 ? `${Math.floor(min / 60)} h` : `${min} min`);

/** Causa curta de uma parada, a partir da mensagem do motor (nunca o detalhe técnico). */
export function causaDaParada(msg: string | null | undefined, versoes?: Versao[]): string {
  if (!msg) return '';
  if (CREDITO.test(msg)) return VOZ.test(msg) ? 'Acabou o crédito da IA de voz.' : 'Acabou o crédito da IA.';
  const t = traduzirMensagem(msg, { versoes });
  return t.length > 80 ? `${t.slice(0, 77).trimEnd()}…` : t;
}

/**
 * O estado único do projeto. `eventos` são os do fio ao vivo (página do projeto); sem eles (lista), vale o que o resumo diz.
 * `agora` entra de fora para a tela poder re-renderizar com o relógio (e para testar).
 */
export function estadoDoProjeto(projeto: ProjetoParaEstado, eventos: Evento[] = [], agora: number = Date.now()): EstadoUnico {
  const p = comEstadoVivo(projeto);
  const evs = eventos.filter((e) => ms(e.ts) !== null);
  const ultimo = [...evs].reverse().find((e) => !NAO_E_EDICAO.includes(e.tipo)) ?? null;
  const ultimoMs = ultimo ? ms(ultimo.ts) : null;
  const nArquivos = Array.isArray(p.arquivos) ? p.arquivos.filter((a) => a.estado !== 'falhou').length : (p.arquivos ?? 0);
  const versoes = versoesVisiveis(p.versoes, p.dados);
  const aprovadas = p.dados?.aprovadas ?? {};

  // ---------- início desta rodada de edição: a última passagem de "parado" (recebendo, entregue, erro) para "editando"
  let inicioRodada: string | null = null;
  let estadoCorrido: string | null = null;
  for (const e of evs) {
    const est = e.tipo === 'entregue' ? 'entregue' : e.tipo === 'estado' ? (e.estado ? APELIDO[e.estado] ?? e.estado : null)
      : e.tipo === 'etapa_inicio' && e.etapa ? ETAPA_DO_ESTADO[e.etapa] ?? null : e.tipo === 'etapa_erro' ? 'erro' : null;
    if (!est) continue;
    if (est === 'esperando') { estadoCorrido = est; continue; }
    const editando = EDITANDO.includes(est);
    if (editando && !(estadoCorrido && EDITANDO.includes(estadoCorrido))) inicioRodada = e.ts;
    estadoCorrido = est;
  }

  const base = (chave: ChaveEstado, etapa: EstadoUnico['etapa'], frase: string, acao: AcaoEstado | null, extra: Partial<EstadoUnico> = {}): EstadoUnico =>
    ({ chave, selo: SELO_DA_CHAVE[chave], frase, acao, etapa, fracao: null, desdeISO: p.atualizado ?? null, vivo: false, ...extra });

  // ---------- a conversa espera o dono: vale em qualquer fase
  if (p.espera) {
    const etapa = INDICE[p.estado] ?? 0;
    return base('precisa', etapa, p.espera === 'confirmacao' ? '1 confirmação da equipe' : '1 pergunta da equipe', { tipo: 'responder', rotulo: 'Responder' },
      { recado: p.espera === 'confirmacao' ? 'A equipe só precisa do seu sim para continuar.' : 'A equipe tem uma pergunta. Responda e ela continua sozinha.' });
  }

  // ---------- filme de uma série esperando a vez: a frase vem pronta do motor ("Esperando o filme 1 ficar pronto.")
  if (p.estado === 'esperando') {
    const bruta = semVersao(p.serie?.espera?.frase, { nomes: [p.nome, p.serie?.titulo] }).trim() || 'Esperando a vez de começar.';
    const frase = bruta.replace(/[.\s]+$/, '');
    return base('espera', 2, frase.replace(/:.*$/, ''), null, { selo: 'ESPERANDO', recado: /[»:]/.test(frase) ? `${frase}.` : `${frase}. Ele começa sozinho.` });
  }

  // ---------- o dono mandou parar
  if (p.estado === 'parado') {
    return base('parou', INDICE[ETAPA_DO_ESTADO[[...(p.jobs ?? [])].reverse().find((j) => j.estado === 'cancelado')?.etapa ?? ''] ?? ''] ?? 3, 'Edição parada a pedido',
      { tipo: 'tentar', rotulo: 'Voltar a editar' }, { causa: 'Você mandou parar esta edição.', recado: 'Você mandou parar esta edição. Para voltar, abra o projeto e peça na conversa.' });
  }

  // ---------- parou: erro do motor
  if (p.estado === 'erro') {
    const erro = [...evs].reverse().find((e) => e.tipo === 'etapa_erro');
    // no início não há eventos: o trabalho que falhou diz onde parou (o erro dele é técnico, só serve para reconhecer o crédito)
    const falhou = erro ? undefined : [...(p.jobs ?? [])].reverse().find((j) => j.estado === 'falhou' && !DE_FUNDO.has(j.etapa));
    const onde = erro?.etapa ?? falhou?.etapa;
    const etapa = (onde ? INDICE[ETAPA_DO_ESTADO[onde] ?? ''] : undefined) ?? 3;
    const lugar = onde ? ` ${ETAPAS_NA[etapa]}` : '';                 // sem saber onde, não chuta a etapa
    const semCredito = CREDITO.test(erro?.mensagem ?? falhou?.erro ?? '');
    const causa = semCredito ? causaDaParada(erro?.mensagem ?? falhou?.erro) : causaDaParada(erro?.mensagem, p.versoes);
    return base('parou', etapa, `Parou${lugar}${semCredito ? ' · sem crédito' : ''}`,
      semCredito ? { tipo: 'ver-falta', rotulo: 'Ver o que falta' } : { tipo: 'tentar', rotulo: 'Tentar de novo' },
      { causa: causa || undefined, recado: semCredito ? `${causa} Coloque crédito e abra o projeto para tentar de novo.` : `A edição parou${lugar}. Abra o projeto para tentar de novo.` });
  }

  // ---------- a conferência segurou e espera decisão
  if (p.estado === 'reprovado_qa') {
    // 16/12 (onda 7): o editor parou antes de gastar mais e pergunta em UMA frase (nenhuma versão com defeito é mostrada)
    const pv = p.dados?.precisa_de_voce as { falta?: string } | undefined;
    if (pv && typeof pv.falta === 'string' && pv.falta) {
      const falta = semVersao(pv.falta, { versoes: p.versoes, nomes: [p.nome] });
      const f = falta.charAt(0).toUpperCase() + falta.slice(1);
      return base('precisa', 4, f, { tipo: 'responder', rotulo: 'Responder' }, { agente: 'Lupa' });
    }
    return base('precisa', 4, 'A conferência segurou o filme', { tipo: 'ver-segurou', rotulo: 'Ver o que segurou' },
      { recado: 'A conferência achou um defeito e segurou o filme. Abra e diga como seguir.', agente: 'Lupa' });
  }

  // ---------- entregue: pronta para aprovar ou aprovada (nunca relógio correndo)
  if (p.estado === 'entregue') {
    const v = [...versoes].reverse().find((x) => x.estado === 'entregue');
    const aprov = v ? aprovadas[v.id] : undefined;
    if (aprov || (!v && p.aprovado === true)) return base('aprovado', 5, 'Filme aprovado', { tipo: 'baixar', rotulo: 'Baixar' }, { desdeISO: aprov?.em ?? p.atualizado ?? null });
    // só o resumo, sem dizer se foi aprovado: não afirma que o dono deve alguma coisa
    if (p.versoes === undefined && typeof p.aprovado !== 'boolean') return base('pronta', 5, 'Filme pronto', null, { selo: 'PRONTO', incerto: true });
    return base('pronta', 5, 'Filme pronto', { tipo: 'aprovar', rotulo: 'Aprovar o filme' },
      { desdeISO: v?.criado ?? p.atualizado ?? null });
  }

  // ---------- recebendo: o dono manda os vídeos, faz o pedido e fecha o envio
  const temPedido = Boolean(p.dados?.pedido?.texto);
  // fechado e com pedido, o motor está começando: é edição, ainda na etapa de receber (segue para as regras de lá embaixo)
  if (p.estado === 'recebendo' && !(p.dados?.envio_fechado && temPedido)) {
    if (!nArquivos) return base('precisa', 0, 'Mande os vídeos para começar', { tipo: 'enviar', rotulo: 'Enviar os vídeos' });
    if (p.dados && !temPedido) return base('precisa', 0, 'Diga o que quer do vídeo', { tipo: 'pedido', rotulo: 'Escrever o pedido' });
    if (!p.dados) return base('precisa', 0, 'Falta terminar o envio', { tipo: 'fechar-envio', rotulo: 'Abrir o envio' });     // só o resumo: não se sabe o que falta
    return base('precisa', 0, 'Feche o envio para começar', { tipo: 'fechar-envio', rotulo: 'Fechar envio e começar' });
  }

  // envio fechado sem pedido: o motor lê os vídeos e fica esperando o dono, e só ele destrava
  if (p.estado === 'lendo' && p.dados && !temPedido) {
    return base('precisa', 1, 'Diga o que quer do vídeo', { tipo: 'pedido', rotulo: 'Escrever o pedido' },
      { recado: `${trabalhoAtivo(p.jobs) ? 'A equipe já está lendo os vídeos.' : 'Os vídeos chegaram.'} Falta você escrever o pedido para a edição começar.` });
  }

  // ---------- editando (lendo, dirigindo, montando, conferindo)
  const etapa = INDICE[p.estado] ?? 1;
  const vivo = ultimoMs !== null && agora - ultimoMs < VIVO_MS;
  // parou de verdade = nenhum trabalho de edição rodando nem na fila E nenhum sinal recente. O resumo da lista não traz nem os
  // trabalhos nem os eventos: com ele sozinho não há prova de parada, então segue como editando (sem pulsar).
  const referencia = Math.max(ultimoMs ?? 0, ms(p.atualizado) ?? 0) || null;
  const limite = ultimoMs !== null ? SEM_NOTICIA_MS : SEM_NOTICIA_SEM_FIO_MS;
  const temProva = p.jobs !== undefined || ultimoMs !== null;
  const job = trabalhoAtivo(p.jobs);
  if (temProva && !job && referencia !== null && agora - referencia > limite) {
    const quanto = haQuantoTempo(Math.floor((agora - referencia) / 60_000));
    return base('parou', etapa, `Parou ${ETAPAS_NA[etapa]}`, { tipo: 'tentar', rotulo: 'Tentar de novo' },
      { causa: `A equipe não dá sinal há ${quanto}.`, recado: `A edição parou ${ETAPAS_NA[etapa]} há ${quanto}. Abra o projeto e peça na conversa para continuar.`, desdeISO: new Date(referencia).toISOString() });
  }

  // só na fila (nenhum trabalho deste projeto rodando): o servidor monta um filme por vez. Não é parada, mas também não é edição.
  if (job?.estado === 'pendente' && (referencia === null || agora - referencia > FILA_MS)) {
    const espera = referencia === null ? 0 : agora - referencia;
    return base('espera', etapa, 'Na fila', null, {
      recado: espera > FILA_LONGA_MS ? `Na fila há ${haQuantoTempo(Math.floor(espera / 60_000))} e ainda não andou. Se tiver pressa, pergunte na conversa.`
        : job.etapa === 'montagem' ? 'Na fila: a montagem começa quando o outro filme terminar.' : 'Na fila: começa assim que a equipe ficar livre.',
      desdeISO: referencia === null ? null : new Date(referencia).toISOString(),
    });
  }

  // quem trabalha e quanto andou: na leitura, vídeos lidos de quantos chegaram; nas outras, o progresso do motor
  const q = QUEM[etapa];
  let fracao: number | null = null;
  let contador: string | undefined;
  let frase = `${q.agente} ${q.verbo}`;
  const jaTemFilme = versoes.some((x) => x.estado === 'entregue' || x.estado === 'reprovada');
  if (etapa === 1 && nArquivos > 0) {
    // o estado de cada arquivo é a verdade ("lido" na lista de vídeos); o resumo da lista só tem o total, então não inventa número
    if (Array.isArray(p.arquivos)) {
      const lidos = p.arquivos.filter((a) => a.estado === 'analisado').length;
      fracao = Math.min(1, lidos / nArquivos);
      contador = `${lidos} / ${nArquivos}`;
      frase = lidos >= nArquivos ? 'Radar terminando a leitura' : `Radar lendo ${lidos} de ${nArquivos}`;
    } else frase = `Radar lendo ${nArquivos} ${nArquivos === 1 ? 'vídeo' : 'vídeos'}`;
  } else {
    const etapaMotor = ['ingest', 'analise', 'direcao', 'montagem', 'qa', 'entrega'][etapa];
    const prog = [...evs].reverse().find((e) => e.tipo === 'etapa_progresso' && e.etapa === etapaMotor && typeof e.progresso === 'number');
    if (prog && typeof prog.progresso === 'number') fracao = Math.max(0, Math.min(1, prog.progresso > 1 ? prog.progresso / 100 : prog.progresso));
    if (etapa === 3 || etapa === 4) frase = `${q.agente} ${q.verbo} ${jaTemFilme ? 'a nova versão' : 'o filme'}`;
  }
  return base('editando', etapa, frase, null, {
    fracao, contador, agente: q.agente, verbo: etapa === 1 ? 'lendo o material' : q.verbo, vivo, desdeISO: inicioRodada ?? p.atualizado ?? null,
  });
}

/** O que o recado diz além da frase, para a tela que já mostra a frase em cima ("Ele começa sozinho."). */
export function restoDoRecado(e: Pick<EstadoUnico, 'frase' | 'recado'>): string {
  const r = e.recado ?? '';
  const resto = r.startsWith(e.frase) ? r.slice(e.frase.length).replace(/^[.:]\s*/, '') : r;
  return resto.charAt(0).toUpperCase() + resto.slice(1);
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
