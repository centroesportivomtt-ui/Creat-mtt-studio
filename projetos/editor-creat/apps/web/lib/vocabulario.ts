// Vocabulário da tela nova (especificação "Contagem conferida", seção 6.1): o termo do motor nunca chega ao dono.
// Tudo o que a tela nova mostra e vem do motor em texto livre passa por `naLinguaDoDono`. Nomes fixos (as 6 promessas, as
// linguagens, as funções das ferramentas) ficam em tabelas aqui, num lugar só.
import { semVersao, type OpcoesSemVersao } from './versao';

/** As 6 conferências de acabamento ("as 6 promessas"), na ordem da tela. */
export const PROMESSAS: { id: string; nome: string }[] = [
  { id: 'fala_cortada', nome: 'Fala sem corte' },
  { id: 'voz_externa', nome: 'Sem voz de fora' },
  { id: 'tom_sala_sem_voz', nome: 'Fundo natural' },
  { id: 'legenda_x_fala', nome: 'Legenda fiel à fala' },
  { id: 'estab_borda', nome: 'Imagem firme' },
  { id: 'fatos', nome: 'Nada inventado' },
];

/** Nome de cada conferência do motor para o dono (as que a tela nova pode citar). */
export const NOME_CONFERENCIA: Record<string, string> = {
  ...Object.fromEntries(PROMESSAS.map((p) => [p.id, p.nome])),
  frase_repetida: 'Frase sem repetir', marca_da_peca: 'Marca certa', pedido_atendido: 'Seu pedido', retencao: 'Ritmo',
  variedade: 'Novidade', lufs: 'Volume', true_peak: 'Volume sem estourar', quadros_pretos: 'Sem tela preta', zona_segura: 'Texto longe das bordas',
  legenda_sobre_rosto: 'Legenda fora do rosto', formato: 'Formato', duracao: 'Duração', sincronia: 'Som junto da imagem',
  telas_desfocadas: 'Telas nítidas', regra_memoria: 'Regras da casa', cor_medida: 'Cor', cobertura_sintonia: 'Imagem de apoio no tempo da fala', tela_cor_unica: 'Tela sem ficar de uma cor só',
  voz_natural: 'Voz natural', legenda_contraste: 'Legenda legível', logo_animada: 'Logo animada', logo_100: 'Logo inteira',
  sons_reais: 'Sons do lugar', taxa_fala: 'Fala no ritmo certo', olho_ia: 'Imagem sem defeito', juri_cego: 'Comparação com a anterior',
};

/** As 8 linguagens do motor (motor/etapas/linguagens.json): só o nome; a ficha inteira espera a rota GET /v1/linguagens. */
export const NOME_LINGUAGEM: Record<string, string> = {
  bastidor_vivo: 'Bastidor vivo', comunicado_claro: 'Comunicado claro', oferta_varejo: 'Oferta de varejo', treino_energia: 'Treino com energia',
  cinema_documental: 'Cinema documental', tech_preciso: 'Tecnologia precisa', vlog_leve: 'Vlog leve', institucional_premium: 'Institucional premium',
};

/** O papel de cada bloco do filme (EDL `blocos[].funcao`), em uma palavra. */
export const NOME_BLOCO: Record<string, string> = {
  gancho: 'Gancho', contexto: 'Contexto', virada: 'Virada', auge: 'Auge', convite: 'Convite', fecho: 'Convite', prova: 'Prova',
  apresentacao: 'Contexto', desenvolvimento: 'Contexto', cta: 'Convite', abertura: 'Gancho',
};

/** "C03" (id de fonte do motor) vira "seu vídeo 3". Sem número, "seu vídeo". */
export function nomeDaFonte(id: string | null | undefined, maiuscula = false): string {
  const n = /(\d+)/.exec(id ?? '')?.[1];
  const t = n ? `seu vídeo ${Number(n)}` : 'seu vídeo';
  return maiuscula ? t.charAt(0).toUpperCase() + t.slice(1) : t;
}

// Troca de termo para termo (na ordem: o mais longo primeiro). Palavra inteira, sem caixa.
const TROCAS: [RegExp, string | ((...a: string[]) => string)][] = [
  [/\bbleach bypass\b/gi, 'prata lavada'],
  [/\bteal (e|and|&) (laranja|orange)\b/gi, 'azul e laranja suave'],
  [/\binterpola[çc][ãa]o de quadros\b/gi, 'câmera lenta'],
  [/\bfaster-whisper\b/gi, 'Whisper'],
  [/\b(sherpa-onnx|pyannote|CAM\+\+)\b/gi, 'Separador de vozes'],
  [/\bbeat_this\b/gi, 'Beat This'],
  [/\bRVM\b/g, 'BiRefNet'],
  [/\bb-?roll\b/gi, 'imagem de apoio'],
  [/\bducking\b/gi, 'a música baixa quando alguém fala'],
  [/\bupscale\b/gi, 'aumentar a qualidade'],
  [/\brenderiza(r|ndo|do|da)\b/gi, 'montar'],
  [/\brender(s)?\b/gi, 'montagem'],
  [/\bEDLs?\b/g, 'montagem'],
  [/\bLUTs?\b/g, 'filtro de cor'],
  [/\blooks?\b/gi, 'filtro de cor'],
  [/\b(pel|d|n)o QA\b/g, (_m: string, pre: string) => `${pre}a conferência`],   // "pelo QA" vira "pela conferência" (gênero certo)
  [/\bQA\b/g, 'conferência'],
  [/\bchecage(m|ns)\b/gi, 'conferência'],
  [/\bbpm\b/gi, 'batidas por minuto'],
  [/\bgrain\b/gi, 'grão'],
  [/\boverlays?\b/gi, 'textura'],
  [/\bmatt(e|ing)\b/gi, 'recorte da pessoa'],
  [/\bVAD\b/g, 'detectar a voz'],
  [/\bdiariza[çc][ãa]o\b/gi, 'quem fala'],
  [/\bcin[ée]tica\b/gi, 'palavra que acende'],
  [/\bader[êe]ncia( ao pedido)?\b/gi, 'seu pedido'],
  [/\breten[çc][ãa]o\b/gi, 'ritmo'],
  [/\bfcpxml\b/gi, 'DaVinci Resolve e Final Cut'],
  [/\bxmeml\b/gi, 'Premiere Pro'],
  [/\bsrt\b/gi, 'a legenda em texto'],
  [/\bpipeline\b/gi, ''],
  [/\b(fps|qps)\b/gi, ''],
  [/\bgl-[a-z0-9_-]+\b/gi, 'passagem'],
  [/\bDirectionalWarp\b/g, 'passagem'],
  [/\broda(m)? (local|aqui)\b/gi, (_m: string, pl?: string) => `funciona${pl ? 'm' : ''} no nosso servidor`],
  [/\b(pel|n|d)a conta do dono\b/gi, (_m: string, pre: string) => `${pre}a sua conta`],
  [/\bconector do dono\b/gi, 'sua conta'],
  [/\bconta do dono\b/gi, 'sua conta'],
  [/\btentativa(s)? interna(s)?\b/gi, ''],
];

/** O texto do motor na língua do dono: troca os termos da tabela 6.1, o id de fonte vira "seu vídeo N" e tira o resto técnico. */
export function naLinguaDoDono(texto: string | null | undefined): string {
  if (!texto) return '';
  let t = String(texto);
  for (const [re, por] of TROCAS) t = typeof por === 'string' ? t.replace(re, por) : t.replace(re, por as (...a: string[]) => string);
  t = t.replace(/\bC(\d{1,3})\b/g, (_m, n) => `seu vídeo ${Number(n)}`);
  t = t.replace(/\b[a-z]+(_[a-z0-9]+)+\b/g, (m) => NOME_CONFERENCIA[m] ?? m.replace(/_/g, ' '));   // nenhum "_" chega à tela
  return t.replace(/\s{2,}/g, ' ').replace(/\s+([.,;:])/g, '$1').trim();
}

/**
 * A frase de `precisa_de_voce.falta` (ou `frase`) sem o que nunca chega à tela: o "Parei antes de gastar mais (…):", o
 * "(e mais N pontos)" e o número de tentativa. Primeira letra maiúscula, ponto no fim.
 */
export function fraseDaFalta(bruta: string | null | undefined, op?: OpcoesSemVersao): string {
  if (!bruta) return '';
  let t = String(bruta)
    .replace(/^\s*parei antes de gastar mais\s*(\([^)]*\))?\s*:?\s*/i, '')
    .replace(/\s*\(e mais \d+ pontos?\)/gi, '');
  t = naLinguaDoDono(semVersao(t, op)).replace(/[\s;:,]+$/, '');
  if (!t) return '';
  t = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(t) ? t : `${t}.`;
}

/** A palavra de apoio de cada ferramenta (tabela 6.1 e especificação 3.8): o nome sozinho não diz nada ao dono. */
const APOIO_FERRAMENTA: [RegExp, string][] = [
  [/whisper/i, 'programa aberto de transcrição'], [/elevenlabs/i, 'sua conta'], [/siglip/i, 'entende imagem e frase'],
  [/birefnet|\brvm\b/i, 'recortador de pessoa'], [/topaz/i, 'pela fal'], [/\bfilm\b/i, 'pela fal, cria os quadros do meio'],
  [/hyperframes/i, 'animações prontas'], [/beat this|beat_this/i, 'medidor de batida'], [/silero/i, 'separa fala de barulho'],
  [/separador de vozes|pyannote|sherpa/i, 'quem fala em cada trecho'], [/parakeet/i, 'programa aberto de transcrição'],
];
/** "Whisper" vira "Whisper, programa aberto de transcrição" (sem repetir se o apoio já está no texto). */
export function comApoio(nome: string): string {
  const n = nome.trim();
  const a = APOIO_FERRAMENTA.find(([re]) => re.test(n))?.[1];
  return a && !n.toLowerCase().includes(a.toLowerCase()) ? `${n}, ${a}` : n;
}

/** Palavras que nunca podem aparecer na tela nova (o QA visual e o teste procuram por elas). Número de versão, maiúsculo
 *  ou minúsculo, é proibido (21/12, ordem do dono: ver lib/versao.ts). */
export const PROIBIDAS = [/\bEDL\b/, /\bLUT\b/, /\bQA\b/, /\bfps\b/i, /\bducking\b/i, /\bbpm\b/i, /\brender\b/i, /\bpipeline\b/i,
  /\bupscale\b/i, /\bgl-/i, /After Effects/i, /\bv\d{1,4}\b/i, /\bC\d{2}\b/, /\w_\w/];

/** Primeira palavra proibida achada no texto (ou null). */
export function achaProibida(texto: string): string | null {
  for (const re of PROIBIDAS) {
    const m = re.exec(texto);
    if (m) return m[0];
  }
  return null;
}
