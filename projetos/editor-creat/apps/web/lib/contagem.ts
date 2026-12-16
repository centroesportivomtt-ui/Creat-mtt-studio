// A contagem conferida (especificação "Contagem conferida", 3.2): os 5 números vêm SÓ das conferências medidas no filme
// pronto (qa.json da versão). Nada aqui inventa medida: conferência ausente, ou medida "pelo EDL", vira "não medido nesta
// versão" e não conta no "de 5". O motor ainda não manda o campo `contagem` pronto (rota por-dentro): esta leitura é a ponte.
import { naLinguaDoDono, NOME_CONFERENCIA, PROMESSAS } from './vocabulario';

export type Checagem = { id: string; ok: boolean; bloqueia?: boolean; valor?: unknown; detalhe?: string };
export type Qa = { aprovado?: boolean; checagens: Checagem[] };

export type EstadoConf = 'ok' | 'ressalva' | 'nao_medido';
export type Criterio = { id: 'pedido' | 'gancho' | 'ritmo' | 'novidade' | 'verdade'; numero: number; palavra: string; nome: string; estado: EstadoConf; medida: string };
export type Promessa = { id: string; nome: string; estado: EstadoConf };
export type EstadoItem = 'atendido' | 'nao_atendido' | 'avisado' | 'nao_conferivel' | 'desfeito';
export type ItemPedido = { texto: string; estado: EstadoItem; pedido: string };

/** O qa.json pode chegar como objeto ou string (a coluna `qa` da versão). */
export function lerQa(qa: unknown): Qa | null {
  let v = qa;
  if (typeof v === 'string') { try { v = JSON.parse(v); } catch { return null; } }
  if (!v || typeof v !== 'object' || !Array.isArray((v as Qa).checagens)) return null;
  return v as Qa;
}

const num = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null);
const obj = (x: unknown): Record<string, unknown> => (x && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : {});
const seg = (s: number) => `${s.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`;
const peloEdl = (c: Checagem) => obj(c.valor).fonte === 'edl' || /pelo EDL/i.test(c.detalhe ?? '');
const estadoDe = (c: Checagem | undefined): EstadoConf => (!c || peloEdl(c) ? 'nao_medido' : c.ok ? 'ok' : c.bloqueia ? 'nao_medido' : 'ressalva');
const fraseAviso = (c: Checagem) => {
  const t = naLinguaDoDono(c.detalhe ?? '').replace(/^aviso de ritmo:\s*/i, '');
  return t ? `${t.charAt(0).toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? '' : '.'}` : 'Passou com um aviso.';
};
const NAO_MEDIDO = 'Não medido nesta versão.';

/** Os itens do pedido do dono como o motor conferiu (qa.json, `pedido_atendido`). `nao_atendido` nunca chega a versão mostrada. */
export function itensDoPedido(qa: Qa | null): ItemPedido[] {
  const c = qa?.checagens.find((x) => x.id === 'pedido_atendido');
  const itens = obj(c?.valor).itens;
  if (!Array.isArray(itens)) return [];
  return itens.map((i) => obj(i)).filter((i) => typeof i.texto === 'string' && typeof i.estado === 'string')
    .map((i) => ({ texto: naLinguaDoDono(String(i.texto)), estado: i.estado as EstadoItem, pedido: String(i.pedido_texto ?? '') }));
}

/** As 5 conferências da contagem, na ordem 6 · 5 · 4 · 3 · 2. */
export function contagemDoQa(qa: Qa | null): Criterio[] {
  const ch = (id: string) => qa?.checagens.find((x) => x.id === id);

  // 6 · PEDIDO
  const cp = ch('pedido_atendido');
  const itens = itensDoPedido(qa);
  const conferidos = itens.filter((i) => i.estado === 'atendido' || i.estado === 'nao_atendido');
  const feitos = itens.filter((i) => i.estado === 'atendido').length;
  let ePedido = estadoDe(cp);
  let mPedido = NAO_MEDIDO;
  if (cp && ePedido !== 'nao_medido') {
    if (!conferidos.length) { ePedido = 'nao_medido'; mPedido = 'Sem item do pedido para medir nesta versão.'; }
    else if (itens.some((i) => i.estado === 'desfeito')) { ePedido = 'ressalva'; mPedido = 'Um item voltou ao que era. Veja na lista acima.'; }
    else mPedido = ePedido === 'ressalva' ? fraseAviso(cp) : `${feitos} de ${conferidos.length} ${conferidos.length === 1 ? 'item feito' : 'itens feitos'}.`;
  }

  // 5 · GANCHO e 4 · RITMO: a mesma conferência de ritmo do filme pronto (a ressalva fica no ritmo, nunca contada duas vezes)
  const cr = ch('retencao');
  const vr = obj(cr?.valor);
  const pe = num(vr.primeiro_estimulo_s);
  const mt = num(obj(vr.maior_trecho).dur);
  const er = estadoDe(cr);
  const eGancho: EstadoConf = er === 'nao_medido' || pe === null ? 'nao_medido' : 'ok';
  const mGancho = eGancho === 'ok' && pe !== null ? `A primeira troca de imagem vem aos ${seg(pe)}.` : NAO_MEDIDO;
  const eRitmo: EstadoConf = er === 'nao_medido' || mt === null ? 'nao_medido' : er;
  const mRitmo = eRitmo === 'nao_medido' || mt === null ? NAO_MEDIDO : eRitmo === 'ressalva' && cr ? fraseAviso(cr) : `Nenhum trecho parado por mais de ${seg(mt)}.`;

  // 3 · NOVIDADE
  const cv = ch('variedade');
  const vv = obj(cv?.valor);
  const comparados = num(vv.comparados) ?? 0;
  let eNov = estadoDe(cv);
  let mNov = NAO_MEDIDO;
  if (cv && eNov !== 'nao_medido') {
    if (!comparados) { eNov = 'nao_medido'; mNov = 'Ainda não há filmes anteriores para comparar.'; }
    else mNov = eNov === 'ressalva' ? fraseAviso(cv) : `Nada igual aos ${comparados} últimos filmes.`;
  }

  // 2 · VERDADE: as 6 promessas + os avisos de frase repetida e marca da peça
  const proms = promessas(qa);
  const medidas = proms.filter((p) => p.estado !== 'nao_medido');
  const avisos = ['frase_repetida', 'marca_da_peca'].map(ch).filter((c): c is Checagem => Boolean(c && !c.ok && !c.bloqueia));
  let eVer: EstadoConf = !medidas.length ? 'nao_medido' : medidas.some((p) => p.estado === 'ressalva') || avisos.length ? 'ressalva' : 'ok';
  let mVer = NAO_MEDIDO;
  if (eVer === 'ok') mVer = `As ${medidas.length} conferências de acabamento passaram${medidas.length < PROMESSAS.length ? ' (as outras não foram medidas nesta versão)' : ''}.`;
  else if (eVer === 'ressalva') mVer = avisos.length ? fraseAviso(avisos[0]) : 'Uma conferência de acabamento passou com aviso.';
  if (!qa) eVer = 'nao_medido';

  return [
    { id: 'pedido', numero: 6, palavra: 'PEDIDO', nome: 'Pedido', estado: ePedido, medida: mPedido },
    { id: 'gancho', numero: 5, palavra: 'GANCHO', nome: 'Gancho', estado: eGancho, medida: mGancho },
    { id: 'ritmo', numero: 4, palavra: 'RITMO', nome: 'Ritmo', estado: eRitmo, medida: mRitmo },
    { id: 'novidade', numero: 3, palavra: 'NOVIDADE', nome: 'Novidade', estado: eNov, medida: mNov },
    { id: 'verdade', numero: 2, palavra: 'VERDADE', nome: 'Verdade', estado: eVer, medida: mVer },
  ];
}

export function promessas(qa: Qa | null): Promessa[] {
  return PROMESSAS.map((p) => ({ ...p, estado: estadoDe(qa?.checagens.find((x) => x.id === p.id)) }));
}

/** "5 de 5" e a frase: só o que foi medido conta. */
export function placar(cs: Criterio[]): { feitos: number; total: number; frase: string; ressalva: Criterio | null } {
  const medidos = cs.filter((c) => c.estado !== 'nao_medido');
  const feitos = medidos.filter((c) => c.estado === 'ok').length;
  const ressalva = medidos.find((c) => c.estado === 'ressalva') ?? null;
  return { feitos, total: medidos.length, ressalva, frase: ressalva ? 'conferências sem ressalva.' : 'conferências passaram.' };
}

// ---------------- júri cego (só avisa, nunca segura) ----------------
export type Juri = {
  caso: 'ganhou' | 'empate' | 'perdeu' | 'primeira' | 'sem';
  /** a anterior, já no número que o dono vê ("V1") */
  contra: string | null;
  melhorEm: string[];
  piorEm: string[];
  comparados: string[];
  fora: string[];
};
const PONTO: Record<string, string> = {
  gancho: 'gancho', 'retenção': 'ritmo', retencao: 'ritmo', 'aderência ao pedido': 'pedido', aderencia: 'pedido', novidade: 'novidade', verdade: 'verdade',
};
const ponto = (x: unknown) => PONTO[String(x)] ?? naLinguaDoDono(String(x));
const lista = (x: unknown) => (Array.isArray(x) ? x.map(ponto) : []);

/**
 * O júri da versão: a conferência `juri_cego` do qa.json (comparada com a anterior que passou) e, se veio, o juri_cego.json
 * (traz o que ficou fora da comparação). `numero` traduz o id técnico da anterior no número mostrado; sem número conhecido,
 * a tela fala "a anterior".
 */
export function juriDaVersao(qa: Qa | null, arquivo: unknown, numero: (id: string) => string | null, primeira: boolean): Juri {
  const c = qa?.checagens.find((x) => x.id === 'juri_cego');
  const v = obj(c?.valor);
  const a = obj(arquivo);
  const veredito = typeof v.veredito === 'string' ? v.veredito : typeof a.veredito === 'string' ? a.veredito
    : a.vencedor ? (a.nova_ganhou ? 'melhor' : a.vencedor === 'empate' ? 'igual' : 'pior') : null;
  if (!veredito) return { caso: primeira ? 'primeira' : 'sem', contra: null, melhorEm: [], piorEm: [], comparados: [], fora: [] };
  const idContra = typeof v.contra === 'string' ? v.contra : typeof a.anterior === 'string' ? a.anterior : null;
  const fora = Array.isArray(a.fora_da_comparacao) ? a.fora_da_comparacao.map(ponto) : obj(a.fora_da_comparacao) ? Object.keys(obj(a.fora_da_comparacao)).map(ponto) : [];
  return {
    caso: veredito === 'melhor' ? 'ganhou' : veredito === 'pior' ? 'perdeu' : 'empate',
    contra: idContra ? numero(idContra) : null,
    melhorEm: lista(v.melhor_em), piorEm: lista(v.pior_em),
    comparados: lista(v.comparados ?? a.comparados), fora,
  };
}

const juntar = (l: string[]) => (l.length <= 1 ? l.join('') : `${l.slice(0, -1).join(', ')} e ${l[l.length - 1]}`);

/** A linha curta embaixo do veredito ("Ficou melhor que a V1."). */
export function linhaDoJuri(j: Juri): string {
  const a = j.contra ? `a ${j.contra}` : 'a anterior';
  if (j.caso === 'ganhou') return `Ficou melhor que ${a}.`;
  if (j.caso === 'empate') return `Empatou com ${a}.`;
  if (j.caso === 'perdeu') return `${j.contra ? `A ${j.contra}` : 'A anterior'} foi melhor ${j.piorEm.length ? `no ${j.piorEm[0]}` : 'na comparação'}.`;
  if (j.caso === 'primeira') return 'Primeira versão do seu pedido.';
  return '';
}

/** A frase da gaveta Versões. `atual` é o número mostrado desta versão ("V2"). */
export function fraseDoJuri(j: Juri, atual: string): string {
  const a = j.contra ?? 'a anterior';
  if (j.caso === 'primeira') return `${atual} é a primeira. Ainda não há com o que comparar.`;
  if (j.caso === 'sem') return 'Esta versão não foi comparada com a anterior.';
  const base = `Julguei a ${atual} e ${j.contra ? `a ${a}` : a} sem saber qual era qual.`;
  if (j.caso === 'ganhou') return `${base}${j.melhorEm.length ? ` A ${atual} ficou melhor no ${juntar(j.melhorEm)}.` : ''}${j.piorEm.length ? ` Ficou atrás no ${juntar(j.piorEm)}.` : ''}`;
  if (j.caso === 'empate') return `${base} Deu empate.${j.melhorEm.length ? ` A ${atual} ganhou no ${juntar(j.melhorEm)}` : ''}${j.melhorEm.length && j.piorEm.length ? ` e perdeu no ${juntar(j.piorEm)}.` : j.melhorEm.length ? '.' : j.piorEm.length ? ` A ${atual} perdeu no ${juntar(j.piorEm)}.` : ''}`;
  return `${base} ${j.contra ? `A ${a}` : 'A anterior'} ficou melhor${j.piorEm.length ? ` no ${juntar(j.piorEm)}` : ''}.`;
}

export const nomeConferencia = (id: string) => NOME_CONFERENCIA[id] ?? naLinguaDoDono(id);
