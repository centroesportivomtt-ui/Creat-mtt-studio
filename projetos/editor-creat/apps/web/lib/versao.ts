// 21/12 (ordem do dono: "não pode ter essa questão de V1, V2, V3, isso não pode existir"): nenhum número de versão chega à tela.
// O id técnico (v60) continua em endereço, chave e chamada de API; o que o dono lê sai daqui, e só daqui:
//  - `nomeDoFilme` e `filmeNaFrase`: como a tela chama uma versão ("o filme", "o filme atual", "o filme de 16/12, 10:40");
//  - `semVersao`: o tradutor da borda, para a mensagem que o motor manda pronta com "a V60" ou "da v12".
// Sem import de propósito: o teste roda direto no Node e o arquivo serve ao servidor e ao navegador.

export type FilmeParaNome = { id: string; estado?: string | null; criado?: string | null; rotulo?: string | null; numero_mostrado?: number | string | null };
export type Papel = 'atual' | 'ajuste' | 'anterior' | 'nova' | 'fora';

// fuso fixo: o servidor (UTC) e o celular do dono escrevem a mesma data, sem erro de hidratação
const FUSO = 'America/Bahia';
const ms = (iso: string | null | undefined) => { const t = iso ? Date.parse(iso) : NaN; return Number.isFinite(t) ? t : null; };

/** "16/12, 10:40" ('' sem data válida). */
export function dataHora(iso: string | null | undefined): string {
  const t = ms(iso);
  if (t === null) return '';
  return new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: FUSO });
}

const numeroDoId = (id: string) => { const m = /^v(\d{1,4})$/i.exec(id); return m ? Number(m[1]) : null; };
const FEITAS = new Set(['entregue', 'reprovada']);   // já foi mostrada ao dono (pronta, ou virou ajuste)

/** Da mais antiga para a mais nova: pela data e, no empate, pelo número técnico. */
function emOrdem<T extends FilmeParaNome>(lista: readonly T[]): T[] {
  return [...lista].sort((a, b) => (ms(a.criado) ?? 0) - (ms(b.criado) ?? 0) || (numeroDoId(a.id) ?? 0) - (numeroDoId(b.id) ?? 0));
}

/**
 * O lugar da versão na história. O último filme que o dono viu é o `atual`; se ele pediu ajuste nesse, é o `ajuste` (o filme mais
 * velho não sobe de posto por causa disso). O que ele viu antes é `anterior`. O que ainda não foi mostrado: a mais nova de todas é
 * a `nova`; as outras ficaram de `fora` (seguradas na conferência ou paradas no meio).
 */
export function papelDoFilme(id: string, lista: readonly FilmeParaNome[]): Papel {
  const ordem = emOrdem(lista);
  const i = ordem.findIndex((v) => v.id === id);
  if (i < 0) return 'nova';
  const feita = (v: FilmeParaNome) => FEITAS.has(v.estado ?? '');
  if (!feita(ordem[i])) return i === ordem.length - 1 ? 'nova' : 'fora';
  if (ordem.slice(i + 1).some(feita)) return 'anterior';
  return ordem[i].estado === 'reprovada' ? 'ajuste' : 'atual';
}

/** Título de linha ou de cartela: "Filme", "Filme atual", "Filme em ajuste", "Filme anterior", "Nova versão". `quando` vem à parte. */
export function nomeDoFilme(id: string, lista: readonly FilmeParaNome[]): { nome: string; quando: string } {
  const v = lista.find((x) => x.id === id);
  const quando = dataHora(v?.criado);
  const mostrados = lista.filter((x) => FEITAS.has(x.estado ?? '')).length;
  switch (papelDoFilme(id, lista)) {
    case 'nova': return { nome: 'Nova versão', quando };
    case 'fora': return { nome: v?.estado === 'reprovada_qa' ? 'Versão segurada' : 'Versão que não saiu', quando };
    case 'anterior': return { nome: 'Filme anterior', quando };
    case 'ajuste': return { nome: 'Filme em ajuste', quando };
    default: return { nome: mostrados > 1 ? 'Filme atual' : 'Filme', quando };
  }
}

export type Prep = '' | 'de' | 'a' | 'em' | 'por';
const JUNTA: Record<Prep, { o: string; a: string }> = { '': { o: 'o', a: 'a' }, de: { o: 'do', a: 'da' }, a: { o: 'ao', a: 'à' }, em: { o: 'no', a: 'na' }, por: { o: 'pelo', a: 'pela' } };

/** Dentro da frase, com o artigo certo: "o filme", "do filme atual", "ao filme de 14/12, 09:12", "da nova versão". */
export function filmeNaFrase(id: string | null | undefined, lista: readonly FilmeParaNome[], prep: Prep = ''): string {
  const j = JUNTA[prep];
  if (!id || !lista.some((v) => v.id === id)) return `${j.o} filme`;
  const papel = papelDoFilme(id, lista);
  const { nome, quando } = nomeDoFilme(id, lista);
  if (papel === 'nova' || papel === 'fora') return `${j.a} ${nome.toLowerCase()}${papel === 'fora' && quando ? ` de ${quando}` : ''}`;
  if (papel === 'anterior') return `${j.o} filme ${quando ? `de ${quando}` : 'anterior'}`;
  return `${j.o} ${nome.toLowerCase()}`;
}

/**
 * O filme que o dono citou pelo nome que a tela dá ("a abertura do filme de 14/12", "o filme anterior"): o id técnico, para a
 * mensagem ir com ele. null quando não citou, ou quando dois filmes cabem no que ele disse (aí quem pergunta é a equipe).
 */
export function filmeCitado(texto: string, lista: readonly FilmeParaNome[]): string | null {
  const vistos = lista.filter((v) => FEITAS.has(v.estado ?? ''));
  const m = /(?:filmes?|vers(?:ão|ao)|v[íi]deo|corte)\s+(?:anterior\s+)?(?:do dia|de|do)\s+(\d{1,2})\/(\d{1,2})(?:\/\d{2,4})?(?:\s*(?:,|às|as|-)?\s*(\d{1,2})[:h](\d{2}))?/i.exec(texto);
  const dois = (x: string) => x.padStart(2, '0');
  const cabem = m
    ? vistos.filter((v) => { const q = dataHora(v.criado); return q.startsWith(`${dois(m[1])}/${dois(m[2])}`) && (!m[3] || q.endsWith(`${dois(m[3])}:${m[4]}`)); })
    : /\b(?:filme|vers(?:ão|ao)|v[íi]deo)\s+anterior\b/i.test(texto) ? vistos.filter((v) => papelDoFilme(v.id, lista) === 'anterior') : [];
  return cabem.length === 1 ? cabem[0].id : null;
}

// ---------------- o tradutor da borda ----------------
export type OpcoesSemVersao = {
  /** as versões do projeto: com elas, o número vira "versão atual" ou "versão de 14/12, 09:12"; sem elas, "nova versão" */
  versoes?: readonly FilmeParaNome[];
  /** nomes que passam intactos, mesmo com "V8" dentro (nome do projeto, dos vídeos que ele mandou) */
  nomes?: (string | null | undefined)[];
  /** o texto vai entre aspas para o dono confirmar: só sai número que é mesmo de uma versão deste projeto */
  exato?: boolean;
  /** os números deste texto são ids técnicos, mesmo em maiúscula ("Mesmo corte da V11", em `origem.mudancas`) */
  ids?: boolean;
};

const TEM = /[vV]\.?\s?\d|vers(?:ão|ao|ões|oes)\s+\d/i;
// "V60", "v12", "versão 32", "versão V32"; nunca pedaço de caminho ou arquivo (saidas/p_x/v3/final.mp4, v3.mp4, v2.5) nem medida ("versão 30 s")
// (o caractere de antes vem no 1º grupo: "olhar para trás" na expressão quebra a página inteira no iPhone antigo)
const NUMERO = /(^|[^\p{L}\p{N}_/\\.@#&=?-])((?:vers[ãa]o\s+(?:n[úu]mero\s+|n[º°.]\s*)?(?:v\.?\s?)?|v\.?)(\d{1,4}))(?![\p{L}\p{N}_/\\@=-])(?!\.\p{L}|[.,:]\d|\s*(?:%|x\d|(?:s|seg|segundos?|min|minutos?|fps|px|mb|gb|k)(?![\p{L}])))/giu;
const PARENTESES = /\s*\((?:id\s+|vers[ãa]o\s+)?v\d{1,4}\)/giu;
const LISTA = /\bvers[õo]es\s+v?\d{1,3}(?:\s*(?:,|e|ou|a|x)\s*v?\d{1,3})+(?![\p{L}\p{N}])/giu;
const ENTRE_ASPAS = /“[^”]*”|«[^»]*»|"[^"\n]*"/gu;
// Solto no meio da frase, "V8" pode ser motor, carro ou ferramenta ("carro V8", "Hilux V6", "Kling V3"). Ele só é versão quando a
// palavra de antes diz isso: artigo feminino ("a V60", "na V3"), o nome de uma etapa nossa ("Montagem V3") ou o que se faz com filme.
const ARTIGO = /(?:^|[^\p{L}])(?:a|à|da|na|pela|esta|essa|desta|dessa|nesta|nessa|uma|nova|última|cada|as|das|nas)\s+$/iu;
const ETAPA_OU_FILME = /(?:^|[^\p{L}])(?:montagem|direção|conferência|entrega|rodada|ajuste|tentativa|master 4k|master|filme|versão|corte|montei|refiz|fiz|entreguei|refazer|montar|conferir|entregar|aprovar|aprovou|aprovei|comparar|abrir|assistir|desde|era|virou)\s+$/iu;
const COMECO = /(?:^|[.!?·\n(]\s*|["“«]\s*|\uE001[:.]\s*|:\s+)$/;
const PEDE_DA = /(?:montagem|direção|conferência|entrega|rodada|ajuste|master 4k|master|filme|corte)\s+$/i;

const escapar = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Que versão do projeto é este número? "v60" (minúsculo) é o id técnico; "V20" é o número antigo do dono. Um cobre o outro. */
function acharVersao(n: number, minusculo: boolean, lista: readonly FilmeParaNome[]): FilmeParaNome | undefined {
  const rot = (v: FilmeParaNome) => { const r = v.rotulo ?? v.numero_mostrado; const m = r === null || r === undefined ? null : /^v?(\d{1,4})$/i.exec(String(r).trim()); return m ? Number(m[1]) : null; };
  const porId = () => lista.find((v) => numeroDoId(v.id) === n);
  const porRotulo = () => lista.find((v) => rot(v) === n);
  return minusculo ? porId() ?? porRotulo() : porRotulo() ?? porId();
}

/**
 * Tira o número de versão de uma mensagem DO SISTEMA (motor, conferência, conversa da equipe). Nunca passe por aqui o que uma
 * pessoa escreveu nem nome de projeto. O gênero fica feminino ("a V60 foi reprovada" → "a nova versão foi reprovada"), então a
 * frase continua concordando. O que está entre aspas (fala, legenda, nome de música) passa igual.
 */
export function semVersao(texto: string | null | undefined, op: OpcoesSemVersao = {}): string {
  if (!texto) return '';
  const bruto = String(texto);
  if (!TEM.test(bruto)) return bruto;

  // guarda o que não se mexe: nomes dados e trechos entre aspas (menos quando as aspas só têm o número)
  const guardado: string[] = [];
  const guardar = (t: string) => { guardado.push(t); return `\uE000${guardado.length - 1}\uE001`; };
  let t = bruto;
  for (const n of [...new Set((op.nomes ?? []).filter((x): x is string => typeof x === 'string' && TEM.test(x)))].sort((a, b) => b.length - a.length)) {
    t = t.replace(new RegExp(escapar(n), 'giu'), guardar);
  }
  t = t.replace(ENTRE_ASPAS, (m) => (/^.\s*v?\d{1,4}\s*.$/i.test(m) ? m : guardar(m)));

  const lista = op.versoes ?? [];
  const conhecidos = lista.map((v) => numeroDoId(v.id) ?? 0);
  const teto = Math.max(0, ...conhecidos) + 1;             // a próxima versão ainda não está na lista (solta no começo da frase)
  const existe = (n: number, minusculo: boolean) => !lista.length || Boolean(acharVersao(n, minusculo || Boolean(op.ids), lista));
  // com artigo ou nome de etapa antes (`certo`), é versão mesmo fora da lista: tentativa interna do motor não vem nela e pula números
  const cabe = (n: number, minusculo: boolean, certo = true) => (op.exato ? lista.length > 0 && existe(n, minusculo)
    : n <= 999 && (certo || !lista.length || n <= teto || existe(n, minusculo)));
  t = t.replace(PARENTESES, (m) => (cabe(Number(/\d+/.exec(m)![0]), /v\d/.test(m)) ? '' : m)).replace(LISTA, (m) => (op.exato ? m : 'versões anteriores'));
  // sem a lista do projeto, dois números diferentes na mesma frase dizem quem é a nova e quem é a anterior
  const naFrase = new Set([...t.matchAll(NUMERO)].map((m) => Number(m[3])));
  const maior = Math.max(...naFrase, 0);
  const papel = (n: number, minusculo: boolean): string => {
    const v = lista.length ? acharVersao(n, minusculo || Boolean(op.ids), lista) : undefined;
    if (!v) {
      const antiga = lista.length ? n < Math.max(...conhecidos) : naFrase.size > 1 && n < maior;
      return antiga ? 'versão anterior' : 'nova versão';
    }
    const p = papelDoFilme(v.id, lista);
    if (p === 'nova') return 'nova versão';
    if (p === 'atual') return 'versão atual';
    if (p === 'ajuste') return 'versão em ajuste';
    const quando = dataHora(v.criado);
    if (p === 'fora') return quando ? `versão de ${quando}` : 'versão que não saiu';
    return quando && lista.filter((x) => papelDoFilme(x.id, lista) === 'anterior').length > 1 ? `versão de ${quando}` : 'versão anterior';
  };
  let seguido = false;                                       // "a V12 e V13": a segunda herda da primeira
  t = t.replace(NUMERO, (tudo0: string, pre: string, m: string, n: string, pos: number, tudo: string) => {
    const antes = tudo.slice(0, pos) + pre;
    const minusculo = !/V/.test(m.replace(/^vers[ãa]o/i, ''));
    const certo = /^vers/i.test(m) || ARTIGO.test(antes) || ETAPA_OU_FILME.test(antes) || (seguido && /(?:,| e| ou| x)\s+$/i.test(antes));
    seguido = (certo || COMECO.test(antes)) && cabe(Number(n), minusculo, certo);
    if (!seguido) return tudo0;
    const por = papel(Number(n), minusculo);
    if (/(^|[.!?·\n]\s*)$/.test(antes)) return pre + por.charAt(0).toUpperCase() + por.slice(1);
    return pre + (PEDE_DA.test(antes) ? 'da ' : '') + por;          // "Montagem V3 pronta" vira "Montagem da nova versão pronta"
  });
  // "a nova V3" e "a V12 anterior" não ficam repetidos; "versão nova V3" idem
  t = t.replace(/(^|[^\p{L}])(nova|versão) \2(?!\p{L})/giu, '$1$2').replace(/versão (?:nova )?nova versão/giu, 'nova versão')
    .replace(/(versão (?:anterior|atual)) (?:anterior|atual)(?!\p{L})/giu, '$1')
    .replace(/(ajuste) da versão em ajuste/giu, '$1 do filme');
  return t.replace(/\uE000(\d+)\uE001/g, (_m, i: string) => guardado[Number(i)]);
}

const ESTA: Record<string, string> = { a: 'esta', da: 'desta', na: 'nesta', 'à': 'a esta', pela: 'por esta' };
/**
 * Erro de uma chamada, sem a lista do projeto à mão: "a v20 já foi aprovada" vira "esta versão já foi aprovada" (não dá para dizer
 * se é a nova). Com dois números na frase, vale a regra de sempre (o maior é a nova, o menor a anterior).
 */
export function erroSemVersao(texto: string | null | undefined, op: OpcoesSemVersao = {}): string {
  const t = String(texto ?? '');
  if (op.versoes?.length || new Set([...t.matchAll(NUMERO)].map((m) => m[3])).size !== 1) return semVersao(t, op);
  return semVersao(t.replace(/(^|[^\p{L}])(a|da|na|à|pela)\s+(?:vers[ãa]o\s+)?v\d{1,4}(?![\p{L}\p{N}_./-]\p{L}|[\p{L}\p{N}_])/giu,
    (_m, pre: string, art: string) => { const e = ESTA[art.toLowerCase()]; return `${pre}${/^\p{Lu}/u.test(art) ? e.charAt(0).toUpperCase() + e.slice(1) : e} versão`; }), op);
}
