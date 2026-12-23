// Texto das telas do lápis: hora, tempo, dia, plural, endereço de mídia e a frase do motor sem jargão.
// `horaCurta` e `diaCurto` usam o fuso do aparelho. O servidor não sabe qual é: em componente desenhado no servidor, só mostre
// depois de `useNoAparelho()` dar true.
import { useSyncExternalStore } from 'react';
import { erroSemVersao, type OpcoesSemVersao } from './versao';
import { naLinguaDoDono } from './vocabulario';

const nada = () => () => {};
/** false no servidor e no primeiro desenho; true no aparelho. */
export const useNoAparelho = (): boolean => useSyncExternalStore(nada, () => true, () => false);

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
const data = (iso: string) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? null : d; };

/** "15h40", no fuso do aparelho ('' se a data não vale) */
export const horaCurta = (iso: string): string => {
  const d = data(iso);
  return d ? `${d.getHours()}h${String(d.getMinutes()).padStart(2, '0')}` : '';
};
/** 23.4 -> "0:23" (arredonda) */
export const mmss = (s: number): string => {
  const n = Math.max(0, Math.round(Number(s) || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
};
/** Hoje, Ontem, 18 de dez (com o ano quando não é este) */
export const diaCurto = (iso: string): string => {
  const d = data(iso);
  if (!d) return '';
  const hoje = new Date();
  const dia = (x: Date) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate()) / 864e5;
  const ha = dia(hoje) - dia(d);
  if (ha === 0) return 'Hoje';
  if (ha === 1) return 'Ontem';
  return `${d.getDate()} de ${MESES[d.getMonth()]}${d.getFullYear() === hoje.getFullYear() ? '' : ` de ${d.getFullYear()}`}`;
};
/** plural(1, 'mudança', 'mudanças') -> "1 mudança" */
export const plural = (n: number, um: string, varios: string): string => `${n} ${n === 1 ? um : varios}`;

/** "saidas/…", "derivados/…" ou "/v1/…" -> endereço no proxy do site */
export const midia = (chaveOuRota: string): string => {
  if (chaveOuRota.startsWith('/api/')) return chaveOuRota;
  if (chaveOuRota.startsWith('/v1/')) return `/api/motor${chaveOuRota}`;
  return `/api/motor/v1/arquivos/${chaveOuRota.split('/').map(encodeURIComponent).join('/')}`;
};

// «direção» é palavra de dentro: para o dono é a escolha das falas, como a tela Editando chama esse passo
const PALAVRAS: [RegExp, string][] = [
  [/\bPedir a direção de novo\b/g, 'Escolher as falas de novo'], [/\bcom a mesma direção\b/g, 'com as mesmas escolhas'], [/\bsem nova direção\b/g, 'sem escolher as falas de novo'],
  [/\b([Aa]|[Dd]a|[Nn]a|[Pp]ela) direção\b/g, '$1 escolha das falas'],
];
const semPalavraDeDentro = (t: string) => PALAVRAS.reduce((s, [de, para]) => s.replace(de, para), t)
  // «o render» vira «o montagem» na troca de palavras: acerta o artigo
  .replace(/\b([OoDdNn]o?|[Pp]elo) montagem\b/g, (_t, o: string) => `${o === 'O' ? 'A' : `${o.slice(0, -1)}a`} montagem`);

/** A frase que o motor escreveu, pronta para a tela: sem número de versão, sem termo técnico, com maiúscula e ponto. */
export function semJargao(texto: string | null | undefined, op?: OpcoesSemVersao): string {
  const t = semPalavraDeDentro(naLinguaDoDono(erroSemVersao(texto, op)))
    .replace(/\bmotor\b/g, 'editor').replace(/\bMotor\b/g, 'Editor').replace(/\s*\bAPI\b/g, '').replace(/\s*\(MOTOR_TOKEN\)/g, '').trim();
  if (!t) return '';
  const m = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?…»]$/.test(m) ? m : `${m}.`;
}
