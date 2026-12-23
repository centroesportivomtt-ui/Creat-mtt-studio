// O que dá para mudar num filme pronto (GET …/mudar) e a conta que a tela faz na hora, igual à do editor: as janelas que saem,
// o tempo com que o filme fica, onde a alça do Trecho pode parar e o corpo do pedido. Só contas: nada aqui mexe na tela.
import { lerDoEditor, type Resultado } from './apiLapis';
import { NADA, quantas, valendo, type Lugar, type Mudancas } from './rascunhoMudar';
import { plural } from './textoLapis';

export type { Lugar, Mudancas } from './rascunhoMudar';
export type Frase = {
  id: string; inicio: number; fim: number;
  /** a janela que sai do filme junto com a frase (vai até a próxima começar) */
  leva: [number, number];
  texto: string; pode_tirar: boolean; porque: string | null;
};
export type Faixa = { trilha: string; titulo: string };
/** a música que está no filme: a que saiu do acervo não tem mais id nem nome */
export type FaixaDoFilme = { trilha: string | null; titulo: string | null };
export type Mudar = {
  versao: string; base: string; pode: boolean; porque: string | null; codigo: string | null;
  duracao: number;
  /** daqui em diante nada sai: é a logo do fim */
  fim_util: number;
  frases: Frase[]; respiros: [number, number][];
  musica: { atual: FaixaDoFilme | null; opcoes: (Faixa & { id: string })[]; pode_tirar: boolean; volumes: number[] };
  legenda: { lugar: Lugar; lugares: Lugar[]; tamanho: number; tamanhos: number[] } | null;
  velocidade: { atual: number; opcoes: number[] };
  fita: { url: string; quadros: number } | null;
  /** quanto a conferência do filme novo deve custar, em dólar (`ate`: é o teto, ainda não há média); null = nada, ou editor antigo */
  custo?: { usd: number; ate: boolean } | null;
};
/** "Conferir o filme novo custa uns US$ 0,03." Sem custo, null. */
export function dizCusto(c: Mudar['custo']): string | null {
  if (!c || !(c.usd > 0)) return null;
  return `Conferir o filme novo custa ${c.usd < 0.01 ? 'menos de US$ 0,01' : `${c.ate ? 'até' : 'uns'} US$ ${c.usd.toFixed(2).replace('.', ',')}`}.`;
}
export type Aba = 'fala' | 'musica' | 'legenda' | 'velocidade' | 'trecho';

export const FOLGA = 0.05, MENOR_TRECHO = 0.3, MENOR_FILME = 5, MAX_FRASES = 60, MAX_TRECHOS = 10, MAX_CORRECOES = 20, MAX_LETRAS = 400;
const SEM_MUSICA: Mudar['musica'] = { atual: null, opcoes: [], pode_tirar: false, volumes: [] };

/** Com `pode: false` o editor manda as listas vazias (ou nulas): a tela recebe sempre as formas inteiras. */
export async function lerMudar(pid: string, v: string): Promise<Resultado<Mudar>> {
  const r = await lerDoEditor<Mudar>(`/projetos/${pid}/versoes/${v}/mudar`);
  if (!r.ok) return r;
  const d = r.dados, frases = d.frases ?? [];
  // silêncio no meio de uma fala não é respiro para cortar: o editor recusa o trecho que parte uma frase
  const respiros = (d.respiros ?? []).filter(([a, b]) => !frases.some((f) => f.inicio < a - FOLGA && f.fim > b + FOLGA));
  return { ok: true, dados: { ...d, frases, respiros, musica: d.musica ?? SEM_MUSICA, legenda: d.legenda ?? null,
    velocidade: d.velocidade ?? { atual: 1, opcoes: [] }, fita: d.fita ?? null, duracao: d.duracao ?? 0, fim_util: d.fim_util ?? d.duracao ?? 0 } };
}

// ---------- janelas e tempo ----------
/** Junta as que se tocam (folga 0,05 s), em ordem. */
export function unir(janelas: readonly (readonly [number, number])[]): [number, number][] {
  const l: [number, number][] = [];
  for (const [a, b] of [...janelas].sort((x, y) => x[0] - y[0])) {
    const u = l[l.length - 1];
    if (u && a <= u[1] + FOLGA) u[1] = Math.max(u[1], b); else l.push([a, b]);
  }
  return l;
}
/** O que não toca mais, em segundos do filme como está hoje. */
export function janelasFora(m: Mudar, r: Mudancas): [number, number][] {
  return unir([...m.frases.filter((f) => r.tirar.includes(f.id)).map((f) => f.leva), ...r.trechos]);
}
const cruza = (a: number, b: number, x: number, y: number) => Math.max(0, Math.min(b, y) - Math.max(a, x));
/** Quanto de [a, b] continua no filme. */
export const sobra = (a: number, b: number, fora: readonly (readonly [number, number])[]): number => fora.reduce((s, [x, y]) => s - cruza(a, b, x, y), b - a);
/** Com quantos segundos o filme fica. */
export function tempoFinal(m: Mudar, r: Mudancas): number {
  return sobra(0, m.duracao, janelasFora(m, r)) * m.velocidade.atual / (r.velocidade ?? m.velocidade.atual);
}
/** A frase saiu: riscada em Fala, ou levada inteira por um trecho. */
export const saiu = (f: Frase, r: Mudancas): boolean => r.tirar.includes(f.id) || levadaPorTrecho(f, r);
export const levadaPorTrecho = (f: Frase, r: Mudancas): boolean => r.trechos.some(([a, b]) => f.inicio >= a - FOLGA && f.fim <= b + FOLGA);

// ---------- o trecho e a alça ----------
const arred = (x: number, casas = 3) => Math.round(x * 10 ** casas) / 10 ** casas;
/** Onde a alça para: livre no respiro (de 0,1 em 0,1 s); em cima de uma fala, na borda mais perto da frase. */
export function ima(m: Mudar, t: number): number {
  const x = Math.max(0, Math.min(m.fim_util, t));
  const r = m.respiros.find(([a, b]) => x >= a && x <= b);
  if (r) return Math.max(r[0], Math.min(r[1], arred(x, 1)));
  // vozes que se cruzam: a borda de uma frase pode cair dentro da outra, e aí não serve
  const bordas = [0, m.fim_util, ...m.frases.flatMap((f) => f.leva)].filter((b) => b <= m.fim_util && !m.frases.some((f) => f.inicio < b - FOLGA && f.fim > b + FOLGA));
  return bordas.reduce((p, b) => (Math.abs(b - x) < Math.abs(p - x) ? b : p), 0);
}
/** A próxima parada da alça naquele sentido (seta do teclado). */
export function passoDaAlca(m: Mudar, t: number, sentido: 1 | -1): number {
  for (let i = 1; i * 0.1 <= m.fim_util + 0.1; i++) { const x = ima(m, t + sentido * i * 0.1); if ((x - t) * sentido > 0.001) return x; }
  return t;
}
const MAIOR_ESCOLHA = 3;
/** O pedaço que já vem escolhido: o maior respiro que ainda está no filme; sem nenhum, a última frase que pode sair. */
export function escolhaInicial(m: Mudar, r: Mudancas): [number, number] {
  const fora = janelasFora(m, r);
  const livres = m.respiros.flatMap((x) => semPedacos([x], fora)).sort((p, q) => (q[1] - q[0]) - (p[1] - p[0]));
  const maior = livres[0];
  if (maior) {
    // filme sem voz é um respiro só: escolher tudo não serve
    const sobraDele = Math.max(0, maior[1] - maior[0] - MAIOR_ESCOLHA) / 2;
    return sobraDele ? [arred(maior[0] + sobraDele, 1), arred(maior[1] - sobraDele, 1)] : maior;
  }
  const f = [...m.frases].reverse().find((x) => x.pode_tirar && !saiu(x, r));
  return f ? [f.leva[0], Math.min(m.fim_util, f.leva[1])] : m.respiros[0] ?? [0, Math.min(m.fim_util, 1)];
}
/** O que está embaixo do dedo na fita grande: um trecho já tirado, um respiro ou a frase inteira. */
export function pedacoEm(m: Mudar, r: Mudancas, t: number): [number, number] {
  const x = Math.max(0, Math.min(m.fim_util, t));
  const dentro = ([a, b]: readonly [number, number]) => x >= a && x < b;
  const tirado = r.trechos.find(dentro);
  if (tirado) return [...tirado];
  const respiro = m.respiros.find(dentro);
  if (respiro && respiro[1] - respiro[0] <= MAIOR_ESCOLHA) return [...respiro];
  if (respiro) { const a = Math.max(respiro[0], Math.min(respiro[1] - 2, arred(x - 1, 1))); return [a, arred(a + 2, 1)]; }
  const f = m.frases.find((y) => dentro(y.leva));
  return f ? [f.leva[0], Math.min(m.fim_util, f.leva[1])] : escolhaInicial(m, r);
}
/** Tira os `fora` de dentro dos `pedacos`; sobra menor que o mínimo some. */
function semPedacos(pedacos: readonly (readonly [number, number])[], fora: readonly (readonly [number, number])[]): [number, number][] {
  return fora.reduce<[number, number][]>((l, [a, b]) => l.flatMap(([x, y]) => [[x, Math.min(y, a)], [Math.max(x, b), y]] as [number, number][])
    .filter(([p, q]) => q - p >= MENOR_TRECHO - 0.001), pedacos.map(([a, b]) => [a, b]));
}
export function comTrecho(r: Mudancas, a: number, b: number): Mudancas {
  const junto = r.trechos.filter(([x, y]) => x <= b + FOLGA && y >= a - FOLGA);
  const novo: [number, number] = [arred(Math.min(a, ...junto.map((x) => x[0]))), arred(Math.max(b, ...junto.map((x) => x[1])))];
  return { ...r, trechos: [...r.trechos.filter((x) => !junto.includes(x)), novo].sort((p, q) => p[0] - q[0]) };
}
export const semTrecho = (r: Mudancas, a: number, b: number): Mudancas => ({ ...r, trechos: semPedacos(r.trechos, [[a, b]]).map(([x, y]) => [arred(x), arred(y)]) });

/** A frase volta, esteja ela riscada em Fala ou levada por um trecho. */
export function trazer(r: Mudancas, f: Frase): Mudancas {
  const x = { ...r, tirar: r.tirar.filter((id) => id !== f.id) };
  return levadaPorTrecho(f, r) ? semTrecho(x, f.leva[0], f.leva[1]) : x;
}

// ---------- o rascunho ----------
/** Valor igual ao do filme volta a "como está" e deixa de contar. */
export function normal(m: Mudar, r: Mudancas): Mudancas {
  const l = m.legenda;
  const semMusica = r.musica !== null && 'sem' in r.musica;
  const lugar = l && r.lugar !== l.lugar ? r.lugar : null;
  const fica = lugar ?? l?.lugar;
  return {
    tirar: m.frases.filter((f) => r.tirar.includes(f.id)).map((f) => f.id), trechos: r.trechos,
    textos: Object.fromEntries(m.frases.filter((f) => r.textos[f.id] !== undefined && r.textos[f.id] !== f.texto).map((f) => [f.id, r.textos[f.id]])),
    musica: r.musica && 'trilha' in r.musica && r.musica.trilha === m.musica.atual?.trilha ? null : r.musica,
    volume: semMusica || !r.volume ? null : r.volume,
    lugar, tamanho: !l || fica === 'sem' || r.tamanho === l.tamanho ? null : r.tamanho,
    velocidade: r.velocidade === m.velocidade.atual ? null : r.velocidade,
  };
}
export const mesmas = (a: Mudancas, b: Mudancas): boolean => JSON.stringify(a) === JSON.stringify(b);

/** Por que esta mudança não pode (na língua do dono), ou null. Só barra o que diminui: voltar atrás sempre pode. */
export function naoPode(m: Mudar, antes: Mudancas, r: Mudancas): string | null {
  if (r.tirar.length > MAX_FRASES) return `Dá para cortar até ${MAX_FRASES} frases por vez. Refaça com estas e continue depois.`;
  if (r.trechos.length > MAX_TRECHOS) return `Dá para tirar até ${MAX_TRECHOS} trechos por vez. Refaça com estes e continue depois.`;
  if (Object.keys(valendo(r).textos).length > MAX_CORRECOES) return `Dá para corrigir até ${MAX_CORRECOES} frases por vez. Refaça com estas e continue depois.`;
  if (m.frases.length && m.frases.every((f) => saiu(f, r)) && !m.frases.every((f) => saiu(f, antes))) return 'Deixe pelo menos uma fala no filme.';
  const t = tempoFinal(m, r);
  if (t < MENOR_FILME && t < tempoFinal(m, antes) - 0.001) return `Deixe pelo menos ${MENOR_FILME} segundos de filme.`;
  return null;
}

/** O corpo do POST …/mudar. Campo que não mudou não vai. */
export function corpoDoPedido(m: Mudar, r: Mudancas, id: string): object {
  const x = valendo(normal(m, r));
  const corrigir = Object.entries(x.textos).map(([frase, texto]) => ({ frase, texto }));
  const legenda = { ...(x.lugar !== null && { lugar: x.lugar }), ...(x.tamanho !== null && { tamanho: x.tamanho }) };
  return {
    id, base: m.base,
    ...(x.tirar.length > 0 && { tirar_frases: x.tirar }),
    ...(x.trechos.length > 0 && { tirar_trechos: x.trechos }),
    ...(corrigir.length > 0 && { corrigir }),
    ...(x.musica && { musica: 'sem' in x.musica ? { sem: true } : { trilha: x.musica.trilha } }),
    ...(x.volume !== null && { volume_db: x.volume }),
    ...(Object.keys(legenda).length > 0 && { legenda }),
    ...(x.velocidade !== null && { velocidade: x.velocidade }),
  };
}
export type Pedido = { feito: boolean; id: string; repetida: boolean; mudancas: number; itens: string[]; duracao_prevista: number; estado: string };

/** O que mudou, em palavras, com a aba de cada um. */
export function resumo(m: Mudar | null, r: Mudancas): { aba: Aba; texto: string }[] {
  const x = valendo(r), l: { aba: Aba; texto: string }[] = [];
  const textos = Object.keys(x.textos).length;
  if (x.tirar.length) l.push({ aba: 'fala', texto: plural(x.tirar.length, 'frase cortada', 'frases cortadas') });
  if (textos) l.push({ aba: 'fala', texto: plural(textos, 'legenda corrigida', 'legendas corrigidas') });
  if (x.trechos.length) l.push({ aba: 'trecho', texto: plural(x.trechos.length, 'trecho fora', 'trechos fora') });
  if (x.musica) {
    const trilha = 'trilha' in x.musica ? x.musica.trilha : null;
    const id = m?.musica.opcoes.find((o) => o.trilha === trilha)?.id;
    l.push({ aba: 'musica', texto: trilha === null ? 'Sem música' : id === 'animada' ? 'Música mais animada' : id === 'calma' ? 'Música mais calma' : 'Outra música' });
  }
  if (x.volume !== null) l.push({ aba: 'musica', texto: x.volume < 0 ? 'Música mais baixa' : 'Música mais alta' });
  if (x.lugar) l.push({ aba: 'legenda', texto: { sem: 'Sem legenda', baixo: 'Legenda embaixo', meio: 'Legenda no meio', cima: 'Legenda em cima' }[x.lugar] });
  if (x.tamanho !== null) l.push({ aba: 'legenda', texto: x.tamanho > (m?.legenda?.tamanho ?? 1) ? 'Legenda maior' : 'Legenda menor' });
  if (x.velocidade !== null) l.push({ aba: 'velocidade', texto: x.velocidade > (m?.velocidade.atual ?? 1) ? 'Mais rápido' : 'Mais devagar' });
  return l;
}

/** As abas que têm o que mudar neste filme. */
export function abasDe(m: Mudar): Aba[] {
  const u = m.musica, l = m.legenda;
  return ([
    ['fala', m.frases.length > 0],
    ['musica', u.opcoes.length > 0 || u.pode_tirar || u.volumes.length > 0],
    ['legenda', Boolean(l && (l.lugares.length > 1 || l.tamanhos.length > 1))],
    ['velocidade', m.velocidade.opcoes.length > 1],
    ['trecho', m.fim_util > MENOR_FILME],
  ] as [Aba, boolean][]).filter(([, tem]) => tem).map(([a]) => a);
}

/** "Normal", "Um pouco mais rápido"… sempre em relação a como o filme está. */
export function nomeDaVelocidade(v: number, atual: number): string {
  if (v === atual) return atual === 1 ? 'Normal' : 'Como está';
  return `${Math.abs(v - atual) > 0.14 ? 'Bem' : 'Um pouco'} mais ${v > atual ? 'rápido' : 'devagar'}`;
}
export { NADA, quantas };
