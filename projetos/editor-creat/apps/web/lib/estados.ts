// Rótulos em pt-BR dos estados do projeto e das etapas do motor (ARQUITETURA §3).
import { estadoDoProjeto, NOME_DA_CHAVE, type EstadoUnico, type ProjetoParaEstado } from './estadoUnico';
import { semVersao, type FilmeParaNome } from './versao';
export const ESTADOS = ['recebendo', 'lendo', 'dirigindo', 'montando', 'conferindo', 'entregue'] as const;
export type Estado = (typeof ESTADOS)[number] | 'reprovado_qa' | 'erro';

// Vocabulário fixo do dono (especificação do redesenho, seção 2): editando · precisa de você · pronta · aprovado · parou.
export const ROTULO_ESTADO: Record<string, string> = {
  recebendo: 'Recebendo', lendo: 'Lendo', dirigindo: 'Dirigindo', montando: 'Montando',
  conferindo: 'Conferindo', esperando: 'Esperando a vez', parado: 'Parou', entregue: 'Pronta para aprovar', reprovado_qa: 'Precisa de você', erro: 'Parou',
};
export const EXPLICA_ESTADO: Record<string, string> = {
  recebendo: 'Projeto aberto: mande os vídeos (botão ou link do Dropbox) e faça o pedido. Se a rede cair no meio do envio, ele continua de onde parou.',
  lendo: 'Lendo tudo: falas, momentos e rostos.',
  dirigindo: 'O diretor escolhe gancho, falas e ritmo no modo pedido.',
  montando: 'Cortes, cor, legendas, motion e mix.',
  conferindo: 'Conferindo som, logo, legenda e zona segura. Com erro, a entrega fica segura.',
  entregue: 'Pronto. Assiste e me diz: aprova ou corta.',
};
export const ROTULO_ETAPA: Record<string, string> = {
  ingest: 'Ingestão', analise: 'Leitura', catalogo: 'Catálogo', direcao: 'Direção',
  montagem: 'Montagem', qa: 'Conferência', entrega: 'Entrega',
};
export const ETAPA_DO_ESTADO: Record<string, string> = {
  ingest: 'recebendo', analise: 'lendo', catalogo: 'dirigindo', direcao: 'dirigindo',
  montagem: 'montando', qa: 'conferindo', entrega: 'entregue',
};
export const TIPOS_VIDEO: { valor: string; rotulo: string }[] = [
  { valor: 'auto', rotulo: 'O editor decide' },
  { valor: 'evento', rotulo: 'Evento' },
  { valor: 'empresa', rotulo: 'Empresa' },
  { valor: 'bastidor', rotulo: 'Bastidor' },
  { valor: 'daily_vlog', rotulo: 'Daily vlog' },
  { valor: 'anuncio', rotulo: 'Anúncio' },
  { valor: 'depoimento', rotulo: 'Depoimento' },
];
export const MODOS: { valor: string; rotulo: string; dica: string }[] = [
  { valor: 'auto', rotulo: 'O editor decide', dica: 'Ele lê o material e escolhe.' },
  { valor: 'criativo', rotulo: 'Criativo', dica: 'Ritmo vivo e tipografia em movimento.' },
  { valor: 'ultra', rotulo: '⚡ ULTRA', dica: 'Edição completa: 3 diretores disputam (retenção, cinema, verdade) e o crítico junta o melhor.' },
  { valor: 'cinema', rotulo: 'Cinema', dica: 'Transições de cinema, cor e trilha com emoção.' },
  { valor: 'ia', rotulo: 'Com IA', dica: 'Cenas geradas junto do material real, sempre rotuladas.' },
  { valor: 'clean', rotulo: 'Clean', dica: 'Limpo e neutro, cortes precisos.' },
  { valor: 'serio', rotulo: 'Sério', dica: 'Institucional e sóbrio.' },
  { valor: 'fala', rotulo: 'Fala', dica: 'A fala é o filme. Legenda fiel.' },
];
export const rotuloModo = (v: string | null | undefined) => MODOS.find((m) => m.valor === v)?.rotulo ?? 'O editor decide';
// Perguntas que o editor faz antes de montar: o dono só toca nos botões. Cada uma vira campo do pedido (destino, formato) ou
// entra em "obrigatório"/"proibido", que o diretor lê. `modos` limita a pergunta a certos modos (vazio = todos).
export type Pergunta = {
  id: string; texto: string; tipo: 'um' | 'varios'; campo: 'formato' | 'destino' | 'obrigatorio' | 'proibido' | 'ambiente' | 'vozes';
  opcoes: { valor: string; rotulo: string }[]; modos?: string[];
};
export const PERGUNTAS: Pergunta[] = [
  { id: 'formato', texto: 'Qual formato?', tipo: 'um', campo: 'formato', opcoes: [
    { valor: '9:16', rotulo: 'Vertical 9:16' }, { valor: '4:5', rotulo: 'Feed 4:5' }, { valor: '1:1', rotulo: 'Quadrado' }, { valor: '16:9', rotulo: 'Horizontal 16:9' }] },
  { id: 'destino', texto: 'Onde vai ser postado?', tipo: 'varios', campo: 'destino', opcoes: [
    { valor: 'reels', rotulo: 'Reels' }, { valor: 'stories', rotulo: 'Stories' }, { valor: 'tiktok', rotulo: 'TikTok' },
    { valor: 'shorts', rotulo: 'Shorts' }, { valor: 'feed', rotulo: 'Feed' }, { valor: 'youtube', rotulo: 'YouTube' }] },
  { id: 'vozes', texto: 'Quem fala no vídeo?', tipo: 'um', campo: 'vozes', opcoes: [
    { valor: 'auto', rotulo: 'O editor ouve e decide' }, { valor: 'uma', rotulo: 'Só o apresentador' }, { valor: 'varias', rotulo: 'Várias pessoas falam' }] },
  { id: 'ambiente', texto: 'Onde foi gravado? (para a cor)', tipo: 'um', campo: 'ambiente', opcoes: [
    { valor: 'auto', rotulo: 'O editor mede' }, { valor: 'loja', rotulo: 'Dentro da loja' }, { valor: 'rua_dia', rotulo: 'Rua de dia' },
    { valor: 'rua_noite', rotulo: 'Rua à noite' }, { valor: 'academia', rotulo: 'Academia' }, { valor: 'palco', rotulo: 'Palco' }] },
  { id: 'proibido', texto: 'O que NÃO pode aparecer?', tipo: 'varios', campo: 'proibido', opcoes: [
    { valor: 'palavrão', rotulo: 'Palavrão' }, { valor: 'rosto de terceiros', rotulo: 'Rosto de terceiros' }, { valor: 'preços', rotulo: 'Preços' },
    { valor: 'placa de carro', rotulo: 'Placa de carro' }, { valor: 'marca de concorrente', rotulo: 'Marca de concorrente' }] },
  { id: 'mascote', texto: 'Usar o mascote do cliente?', tipo: 'um', campo: 'obrigatorio', modos: ['ultra', 'criativo'], opcoes: [
    { valor: '', rotulo: 'Não' }, { valor: 'mascote do cliente pequeno, estratégico, em 3 aparições no máximo', rotulo: 'Sim, pequeno' }] },
  { id: 'ia', texto: 'Pode gerar cenas por IA? (tem custo)', tipo: 'um', campo: 'obrigatorio', modos: ['ia', 'ultra'], opcoes: [
    { valor: '', rotulo: 'Não' }, { valor: 'cenas geradas por IA permitidas, sempre rotuladas como conceito; informar o gasto antes', rotulo: 'Sim, informe o gasto' }] },
  { id: 'telas', texto: 'Recriar telas de celular ou computador em motion?', tipo: 'um', campo: 'obrigatorio', modos: ['ultra', 'criativo', 'cinema', 'ia'], opcoes: [
    { valor: '', rotulo: 'Não' }, { valor: 'recriar em motion as telas mostradas, sem inventar dado', rotulo: 'Sim, sem inventar dado' }] },
  { id: 'legenda', texto: 'Como a legenda?', tipo: 'um', campo: 'obrigatorio', modos: ['fala', 'clean', 'serio'], opcoes: [
    { valor: '', rotulo: 'O editor decide' }, { valor: 'legenda discreta e fiel à fala', rotulo: 'Discreta' }, { valor: 'sem legenda na tela', rotulo: 'Sem legenda' }] },
  { id: 'musica', texto: 'Música?', tipo: 'um', campo: 'obrigatorio', opcoes: [
    { valor: '', rotulo: 'O editor decide' }, { valor: 'sem música, só o som direto', rotulo: 'Sem música' }, { valor: 'trilha com curva emocional e ducking sob a fala', rotulo: 'Trilha com emoção' }] },
  { id: 'fecho', texto: 'Como termina?', tipo: 'um', campo: 'obrigatorio', opcoes: [
    { valor: '', rotulo: 'O editor decide' }, { valor: 'fecho com logo animada e convite para seguir', rotulo: 'Logo + seguir' }, { valor: 'fecho com chamada para comentar', rotulo: 'Chamar comentário' }] },
];
export const perguntasDoModo = (modo: string) => PERGUNTAS.filter((q) => !q.modos || q.modos.includes(modo));
export const rotuloTipo = (v: string | null | undefined) => TIPOS_VIDEO.find((t) => t.valor === v)?.rotulo ?? 'O editor decide';

export function classeEstado(estado: string): string {
  if (estado === 'entregue') return 'chip chip--ok';
  if (estado === 'erro' || estado === 'reprovado_qa') return 'chip chip--erro';
  if (['lendo', 'dirigindo', 'montando', 'conferindo'].includes(estado)) return 'chip chip--vivo';
  return 'chip chip--neutro';
}

export function bytesLegiveis(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(u.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toLocaleString('pt-BR', { maximumFractionDigits: i >= 3 ? 2 : 0 })} ${u[i]}`;
}

export function quando(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  if (s < 60) return 'agora';
  if (s < 3600) return `há ${Math.floor(s / 60)} min`;
  if (s < 86400) return `há ${Math.floor(s / 3600)} h`;
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
}

// nuvem: cópia do arquivo no Cloudflare (espelho do material). Só vem com o espelho ligado no motor; desligado, o campo não existe.
export type EstadoNuvem = 'guardado' | 'pendente' | 'fora_do_teto';
export type Arquivo = { id: string; nome: string; chave: string | null; bytes: number; estado: string; criado: string; nuvem?: EstadoNuvem | null };
export type ResumoNuvem = { guardados: number; total: number; bytes: number; pendentes: number; fora_do_teto?: number; teto_gb?: number };
// Filme aprovado na página de entregas do Cloudflare (GET /projetos/{pid}/versoes). Só vem com as entregas ligadas no motor.
export type EstadoEntregas = 'enviando' | 'no_ar' | 'pendente' | 'falhou' | 'substituida' | 'retirando' | 'retirada';
export type Entregas = {
  estado: EstadoEntregas | string; cliente?: string | null; nome_cliente?: string | null; painel?: string | null; video_url?: string | null;
  capa_url?: string | null; motivo?: string | null; proxima?: string | null; substituida_por?: string | null; em?: string | null;
};
export type Versao = { id: string; numero_mostrado?: number | null; rotulo?: string | null; estado: string; video: string | null; qa: unknown; link: string | null; reprovacao: string | null; criado: string; entregas?: Entregas };
/** Um trabalho do motor (tabela jobs): vem no projeto inteiro. estado: pendente, rodando, feito, falhou, cancelado. */
export type Job = { id?: string; etapa: string; alvo?: string | null; estado: string; tentativas?: number; erro?: string | null };
// Lista do "Vai para as entregas de:" (GET /entregas/clientes?projeto=). ligado=false: nada de entregas aparece na tela.
export type ClientesEntregas = { ligado: boolean; clientes: { slug: string; nome: string }[]; padrao: string; sugerido?: string };
// O motor escreve o nome do cliente como a página de entregas ("Creat Mtt"); na tela do dono vale a grafia da marca.
const GRAFIA_CLIENTE: Record<string, string> = { 'creat-mtt': 'creat.MTT', 'super-kal': 'Super Kal' };
export const nomeCliente = (slug: string | null | undefined, nome?: string | null) =>
  (slug && GRAFIA_CLIENTE[slug]) || nome || (slug ?? '').replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
/** O filme numa série: um pedido que virou vários filmes, um projeto por filme (motor/serie.py). Ausente = projeto comum. */
export type Serie = { id: string; n: number; de: number; titulo?: string | null; foco?: string | null;
  espera?: { filme: number | null; projeto: string | null; estado: string | null; frase: string } | null };
/** "Filme 2 de 4" ('' no projeto comum). */
export const filmeDaSerie = (s: Serie | null | undefined) => (s && Number(s.n) > 0 && Number(s.de) > 1 ? `Filme ${s.n} de ${s.de}` : '');
export type Projeto = {
  id: string; nome: string; estado: string; tipo_video: string | null; criado: string; atualizado: string;
  dados: { envio_fechado?: boolean; envio_fechado_em?: string; pedido?: { texto: string; tipo_video?: string; modo?: string }; aprovadas?: Record<string, { em: string; nota: string | null }> } & Record<string, unknown>;
  arquivos: Arquivo[]; versoes: Versao[]; jobs?: Job[]; serie?: Serie | null; nuvem?: ResumoNuvem;
};
export type ResumoProjeto = { id: string; nome: string; estado: string; tipo_video: string | null; criado: string; atualizado: string; arquivos: number;
  /** a conversa espera o dono neste projeto (motor com a conversa; ausente no motor antigo) */
  espera?: 'pergunta' | 'confirmacao' | null;
  serie?: Serie | null;
  /** pedido ao motor em 21/12: sem ele, o início precisa abrir cada projeto entregue para saber */
  aprovado?: boolean | null };
export type Evento = {
  id: number; projeto: string; ts: string; tipo: string; etapa: string | null; alvo: string | null;
  progresso: number | null; estado: string | null; mensagem: string | null; dados: Record<string, unknown> | null;
};

// ---------- onda 3: a mensagem do motor na língua do dono (sem mexer no motor) ----------
// "Envio fechado (2 arquivo(s)). Falta o pedido." com o pedido já feito vira "Envio fechado (2 vídeos).";
// "Arquivo lido: 48 quadros-chave, 12 s" vira "Vídeo lido: 12 s". Tudo o que não casa passa igual.
const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;
const TRADUCOES: [RegExp, string | ((...m: string[]) => string)][] = [
  [/(\d+)\s+arquivo\(s\)/g, (_t, n) => plural(Number(n), 'vídeo', 'vídeos')],
  [/(\d+)\s+chamada\(s\)\s+paga\(s\)/g, (_t, n) => plural(Number(n), 'chamada paga', 'chamadas pagas')],
  [/Arquivo lido: \d+ quadros-chave, ([\d.,]+) s/g, (_t, s) => `Vídeo lido: ${s} s`],
  [/quadros-chave e áudio prontos/g, 'chegou e está pronto para ler'],
  [/Extraindo quadros-chave e áudio \(sem decodificar o 4K inteiro\)/g, 'Preparando o vídeo para ler'],
  [/(\d+) ponto\(s\)/g, (_t, n) => plural(Number(n), 'ponto', 'pontos')],
  [/(\d+) plano\(s\)/g, (_t, n) => plural(Number(n), 'plano', 'planos')],
  [/(\d+) fonte\(s\)/g, (_t, n) => plural(Number(n), 'vídeo', 'vídeos')],
  [/\bQA\b/g, 'conferência'],
];
// paradas que o dono entende sem o detalhe técnico: falta de crédito da IA e passo sem notícia
const SEM_CREDITO = /cr[ée]dito (insuficiente|acabou)|saldo insuficiente|insufficient[_ ]?(credit|balance|funds|quota)|quota[_ ]?exceeded|payment required/i;
const SEM_NOTICIA = /sem[_ ]not[ií]cia(?:\s+h[áa])?\s+(\d+)\s*min/i;
export function traduzirMensagem(msg: string | null | undefined, ctx: { temPedido?: boolean; versoes?: readonly FilmeParaNome[]; nomes?: (string | null | undefined)[] } = {}): string {
  if (!msg) return '';
  let t = msg;
  if (/^Projeto criado/.test(t)) return t.trim();   // 09/12: o nome do projeto nunca é traduzido ("TESTE QA" virava "TESTE conferência")
  if (SEM_CREDITO.test(t)) return /voz|elevenlabs|tts/i.test(t) ? 'Acabou o crédito da IA de voz.' : 'Acabou o crédito da IA.';
  const semNoticia = SEM_NOTICIA.exec(t);
  if (semNoticia) return `A equipe não dá sinal há ${semNoticia[1]} min.`;
  for (const [re, por] of TRADUCOES) t = t.replace(re, por as never);
  // o pedido já chegou: "Falta o pedido." some (o motor escreveu antes do pedido)
  if (ctx.temPedido) t = t.replace(/Falta terminar a leitura e o pedido\.?/g, 'Falta terminar a leitura.').replace(/\s*Falta o pedido\.?/g, '');
  return semVersao(t.trim(), ctx);
}

// ---------- selo da lista de projetos (cor + ícone + texto, nunca só cor) ----------
// Desde o redesenho (10/12) o selo sai do estado único (`estadoDoProjeto`): mesmo nome no início, no projeto e no topo.
// O `tipo` antigo continua para quem já o lê (data-teste selo-espera no início); o `estado` traz a chave nova.
export type Selo = { tipo: 'espera' | 'editando' | 'pronto' | 'problema' | 'aberto'; texto: string; estado: EstadoUnico };
export function seloDoProjeto(p: ProjetoParaEstado, pronto?: EstadoUnico): Selo {
  const estado = pronto ?? estadoDoProjeto(p);
  const tipo: Selo['tipo'] = estado.chave === 'editando' || estado.chave === 'espera' ? 'editando' : estado.chave === 'parou' ? 'problema'
    : estado.chave === 'pronta' || estado.chave === 'aprovado' ? 'pronto'
    : p.espera || p.estado === 'reprovado_qa' ? 'espera' : 'aberto';
  const texto = estado.chave === 'pronta' || estado.chave === 'aprovado' ? NOME_DA_CHAVE[estado.chave] : `${NOME_DA_CHAVE[estado.chave]} · ${estado.frase}`;
  return { tipo, texto, estado };
}
/** @deprecated o início do redesenho mostra a miniatura real; nunca a letra do monograma (sai com a Parte C) */
/** "AN" de "Aniversário do mercado": a capa do cartão quando o motor ainda não manda o quadro do filme */
export function monograma(nome: string): string {
  // só letras e números contam (emoji e pontuação ficam de fora; Array.from não parte caractere fora do BMP)
  const limpas = nome.normalize('NFC').split(/\s+/).map((w) => Array.from(w).filter((c) => /[\p{L}\p{N}]/u.test(c)).join('')).filter(Boolean);
  const palavras = limpas.filter((w) => Array.from(w).length > 2 || /^\d+$/.test(w));
  const base = palavras.length ? palavras : limpas;
  return (base.slice(0, 2).map((w) => Array.from(w)[0]).join('') || '·').toUpperCase();
}
