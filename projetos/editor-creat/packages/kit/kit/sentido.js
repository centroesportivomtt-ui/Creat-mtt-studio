// SENTIDO DA LEGENDA (22/12): onde a página pode quebrar e o que nunca se separa. Sem DOM: o motor tem o espelho em
// services/motor/motor/etapas/montagem/sentido.py e um teste roda os dois lado a lado (tests/test_legenda_sentido_2212.py).
// Por que: a batida de loja saiu com as páginas «lá né», «é tenho», «ml 49» e «e de». A página enchia até 5 palavras e quebrava
// onde caísse; o número de até 2 algarismos contava como palavra curta e colava na unidade de trás («ml 49»).
//
// Regras, na ordem:
//   1. limite duro, força 3 (página nova sempre): pausa > 0,45 s (até 1 s depois de artigo ou preposição não conta: é quem fala
//      procurando a palavra, a frase segue), pontuação final escrita na palavra («.», «!», «?») e marca de força 3;
//   2. fim de frase pela marca de força 2, com a fala corrida: a frase acaba ali, mas é PREFERÊNCIA e não obrigação (regra 5);
//   3. a frase que cabe na página fica inteira; a que não cabe é cortada no melhor ponto: na vírgula, nunca dentro do que anda
//      junto (artigo, preposição e conjunção com a palavra seguinte; «lá», «né», «aí» com a de antes; número com a unidade;
//      «R$» com o número; «dois por um»; nome próprio de duas palavras), sem deixar palavra órfã nem página só de palavra vazia;
//   4. (a página só de palavras vazias é evitada no próprio corte, regra 3; quem desenha não desenha a que sobrar);
//   5. LEITURA MÍNIMA (22/12, segunda volta: a regra 2 sozinha fazia a legenda piscar, «Então gente» 0,17 s no ar): a página que
//      fica menos de 0,6 s (ou 0,2 s por palavra) até a seguinte nascer junta na vizinha da mesma fala corrida quando as duas
//      cabem em `porPagina`; se não cabem e ela fica menos de 0,6 s, a vizinha cede as palavras que faltam (o mínimo que resolve), num
//      ponto que não separa nada que anda junto. Nunca atravessa limite duro;
//   6. segunda palavra-chave: a página quebra antes dela e do artigo que anda com ela.
// `marcas`: [[t, força]] no tempo das palavras: a pontuação que a transcrição tinha e a legenda não mostra (1 = vírgula,
// 2 = fim de frase, 3 = outra gravação). A marca vale para o limite entre a palavra que começa antes de t e a que começa em t.
export const PAUSA = 0.45;
export const PAUSA_LIGADA = 1.0;   // depois de artigo ou preposição a pausa só é fim de frase acima disto
export const LEITURA_MIN = 0.6;      // 22/12: a página fica pelo menos isto no ar (do nascimento até a seguinte nascer)...
export const LEITURA_PALAVRA = 0.2;  // ...ou isto por palavra, o que for maior
export const LEITURA_SOBRA = 0.45;   // depois da última palavra, a página sem vizinha colada ainda fica isto no ar
export const VAZIAS = new Set(["a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas",
  "um", "uma", "que", "pra", "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"]);
// andam com a palavra SEGUINTE: artigo, preposição, conjunção, pronome átono, possessivo, demonstrativo, «não», «é» e «tá»
export const LIGA_FRENTE = new Set(["a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no", "na",
  "nos", "nas", "num", "numa", "por", "pra", "pro", "pras", "pros", "para", "pelo", "pela", "pelos", "pelas", "com", "sem", "ao", "à",
  "às", "aos", "e", "ou", "mas", "nem", "que", "se", "me", "te", "lhe", "meu", "minha", "meus", "minhas", "seu", "sua", "seus", "suas",
  "nosso", "nossa", "esse", "essa", "esses", "essas", "este", "esta", "aquele", "aquela", "cada", "não", "é", "tá"]);
// artigo, preposição e conjunção: a palavra que nunca fica sozinha numa linha (`linhas`)
export const SOLTAS = new Set(["a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no", "na", "nos",
  "nas", "num", "numa", "por", "pra", "pro", "pras", "pros", "para", "pelo", "pela", "pelos", "pelas", "com", "sem", "ao", "à", "às",
  "aos", "e", "ou", "mas", "nem", "que", "se"]);
// andam com a palavra de ANTES («vamos lá», «tá bom né», «meninada aí», «chega pra cá»)
export const LIGA_TRAS = new Set(["né", "lá", "cá", "aí", "ó", "viu", "hein"]);
export const UNIDADES = new Set(["ml", "l", "lt", "litro", "litros", "kg", "g", "gr", "quilo", "quilos", "kilo", "kilos", "grama",
  "gramas", "centavo", "centavos", "real", "reais", "cm", "mm", "m", "km", "metro", "metros", "un", "unidade", "unidades", "hora",
  "horas", "minuto", "minutos", "segundo", "segundos", "dia", "dias", "mês", "meses", "ano", "anos", "vez", "vezes", "x"]);
export const EXTENSO = new Set(["um", "uma", "dois", "duas", "três", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez",
  "onze", "doze", "treze", "quatorze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove", "vinte", "trinta",
  "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa", "cem", "cento", "duzentos", "trezentos", "quinhentos", "mil",
  "meio", "meia"]);
const ENTRE_NUMEROS = new Set(["por", "e", "vírgula", "virgula", "com"]);
const EPS = 1e-3;

const cru = (t) => String(t).trim().replace(/^[~*]+|[*]+$/g, "");
export const nu = (t) => cru(t).toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
export const temDigito = (t) => /[0-9]/.test(String(t));
export const maiuscula = (t) => /^\p{Lu}/u.test(cru(t));
export const fimForte = (t) => /[.!?…]$/.test(cru(t));
export const fimFraco = (t) => /[,;:]$/.test(cru(t));
export const unidade = (t) => UNIDADES.has(nu(t)) || /^%/.test(cru(t));
export const numero = (t) => temDigito(t) || EXTENSO.has(nu(t));
// palavra vazia: não segura uma página sozinha. Número nunca é vazio («49» tem 2 letras e é o preço).
export function vazia(t) {
  const s = nu(t);
  if (!s || temDigito(t) || /\s/.test(String(t).trim())) return false;
  return s.length <= 2 || VAZIAS.has(s) || LIGA_TRAS.has(s) || (LIGA_FRENTE.has(s) && s !== "não");
}

// força do limite antes de cada palavra k (k >= 1): 3 = duro (pausa, pontuação final escrita, outra gravação), 2 = fim de frase
// pela marca com a fala corrida (preferência: ver LEITURA MÍNIMA), 1 = vírgula, 0 = nada
export function limites(ws, marcas = []) {
  const L = new Array(ws.length).fill(0);
  const ms = marcas.map((x) => [+x[0], x[1] | 0]).sort((a, b) => a[0] - b[0]);
  let j = 0;
  for (let k = 1; k < ws.length; k++) {
    const a = ws[k - 1], b = ws[k];
    let m = 0;
    while (j < ms.length && ms[j][0] <= a.i + EPS) j++;         // marca até o começo da palavra de antes: já passou
    for (let n = j; n < ms.length && ms[n][0] <= b.i + EPS; n++) if (ms[n][1] > m) m = ms[n][1];
    const pausa = b.i - a.f;
    const ligada = LIGA_FRENTE.has(nu(a.t)) && !temDigito(a.t) && !fimFraco(a.t) && m === 0 && pausa <= PAUSA_LIGADA;
    if ((pausa > PAUSA && !ligada) || fimForte(a.t) || m >= 3) L[k] = 3;
    else if (m === 2) L[k] = 2;
    else if ((fimFraco(a.t) || m === 1) && !LIGA_TRAS.has(nu(b.t))) L[k] = 1;   // «biscoito, né»: a vírgula não separa o «né»
  }
  return L;
}

// as duas palavras do limite k andam juntas? 0 = não; 2 = nunca se separam (número e unidade, «R$» e número, nome de duas
// palavras); 1 = andam juntas, mas é onde se corta quando não há outro jeito (artigo ou preposição e a palavra seguinte,
// «lá» e «né» e a de antes: «o | Grupo Boa Feira | aí» quando a linha só leva 3). (`ini`, `fim`: a frase vai de ini a fim, fim fora)
export function gruda(ws, k, ini, fim) {
  const a = ws[k - 1], b = ws[k];
  const sa = nu(a.t), sb = nu(b.t);
  if (fimForte(a.t)) return 0;
  if (LIGA_TRAS.has(sb)) return 1;
  if (fimFraco(a.t)) return 0;
  if (numero(a.t) && unidade(b.t)) return 2;
  if (sa === "r" && /\$/.test(String(a.t)) && temDigito(b.t)) return 2;
  if (numero(a.t) && ENTRE_NUMEROS.has(sb) && k + 1 < fim && numero(ws[k + 1].t)) return 2;
  if (numero(b.t) && ENTRE_NUMEROS.has(sa) && k - 2 >= ini && numero(ws[k - 2].t)) return 2;   // «5 por | 2»: a outra metade do mesmo número
  if (k - 1 > ini && maiuscula(a.t) && maiuscula(b.t)) return 2;
  if (LIGA_FRENTE.has(sa) && !temDigito(a.t)) return 1;
  return 0;
}

const forte = (w) => !!w.chave || temDigito(w.t);
const todasVazias = (ws, a, b) => { for (let k = a; k < b; k++) if (!vazia(ws[k].t)) return false; return b > a; };

// corta a frase [ini, fim) em páginas de até `por` palavras, escolhendo o limite de mais pontos
function cortar(ws, L, ini, fim, por) {
  const pags = [];
  let i = ini;
  while (fim - i > por) {
    let melhor = -1e9, onde = i + 1;
    for (let j = i + 1; j <= i + por; j++) {
      const g = L[j] === 1 ? 0 : gruda(ws, j, ini, fim);
      let s = 2 * (j - i);                                       // quanto mais cheia, melhor
      if (L[j] === 1) s += 6;                                    // na vírgula
      else if (g) s -= g === 2 ? 200 : 80;                       // nunca dentro do que anda junto
      else if (maiuscula(ws[j].t) && !maiuscula(ws[j - 1].t)) s += 3;   // maiúscula no meio: frase nova (ou nome)
      // página que atravessa a vírgula perde; a palavra sozinha entre duas vírgulas («hoje, 9,99,», «segundinhos, irmão,») fica
      // com o que veio antes dela e não conta
      for (let k = i + 1; k < j; k++) if (L[k] === 1 && !(k === j - 1 && L[j] === 1)) s -= 8;
      if (fim - j === 1 && !forte(ws[j])) s -= 10;               // palavra órfã na página seguinte
      if (j - i === 1 && !forte(ws[i])) s -= 10;                 // página de uma palavra só
      if (todasVazias(ws, i, j)) s -= 100;                       // página só de palavra vazia: pior que cortar no artigo
      if (todasVazias(ws, j, fim)) s -= 100;
      if (s >= melhor) { melhor = s; onde = j; }
    }
    pags.push([i, onde]);
    i = onde;
  }
  pags.push([i, fim]);
  return pags;
}

// no máximo uma palavra-chave por página: quebra antes da segunda e do que anda com ela
function umaChave(ws, a, b) {
  const out = [];
  let ini = a, tem = false;
  for (let k = a; k < b; k++) {
    if (!ws[k].chave) continue;
    if (tem) {
      let c = k;
      while (c - 1 > ini && !ws[c - 1].chave && gruda(ws, c, a, b)) c--;
      out.push([ini, c]);
      ini = c;
    }
    tem = true;
  }
  out.push([ini, b]);
  return out;
}

// quanto do tempo de leitura a página n fica no ar (1 = o mínimo; abaixo disso é curta): do nascimento até a palavra seguinte
// nascer (ou, sem vizinha colada, até a sobra depois da última palavra), sobre 0,6 s ou 0,2 s por palavra
function noAr(ws, pags, n, porPalavra = true) {
  const [a, b] = pags[n];
  let fim = ws[b - 1].f + LEITURA_SOBRA;
  if (b < ws.length) fim = Math.min(fim, ws[b].i);
  return (fim - ws[a].i) / Math.max(LEITURA_MIN, porPalavra ? LEITURA_PALAVRA * (b - a) : 0);
}
const curtaNoAr = (ws, pags, n, porPalavra = true) => noAr(ws, pags, n, porPalavra) < 1 - 1e-9;

// Passo 1 da LEITURA MÍNIMA: quais páginas vizinhas de um bloco de fala corrida viram uma só. É a divisão do bloco inteiro de
// menor custo. Custa, por página que sai: piscar (menos de 0,6 s no ar: 100 a 200), ficar abaixo de 0,2 s por palavra (até 10) e
// começar em «né»/«viu» (5); e cada junção custa 1 quando puxa para a frente a frase curta ou leva o «né» para trás, 1,5 quando
// pendura a frase curta na de antes («Vinho.» vai com «Serrano», não com a pergunta de trás). Empate: menos junções. Nunca passa
// de `por` palavras nem põe duas chaves na mesma página. (a mesma conta do motor, operação por operação)
function juntarCurtas(ws, pags, por, porChave) {
  const n = pags.length;
  if (n < 2) return pags.map((p) => [p[0], p[1]]);
  const fala = (k) => ws[pags[k][1] - 1].f - ws[pags[k][0]].i;   // quanto dura a fala da página k
  const custo = (i, j) => {                                      // as páginas i..j juntas; null = não pode
    const a = pags[i][0], b = pags[j][1];
    if (j > i) {
      let chaves = 0;
      for (let k = a; k < b; k++) if (ws[k].chave) chaves++;
      if (b - a > por || (porChave && chaves > 1)) return null;
    }
    let fim = ws[b - 1].f + LEITURA_SOBRA;
    if (b < ws.length) fim = Math.min(fim, ws[b].i);
    const dur = fim - ws[a].i;
    let c = 0.0;
    if (dur < LEITURA_MIN - 1e-9) c += 200.0 - 100.0 * dur / LEITURA_MIN;
    else if (dur < LEITURA_PALAVRA * (b - a) - 1e-9) c += 10.0 - 10.0 * dur / (LEITURA_PALAVRA * (b - a));
    if (i > 0 && LIGA_TRAS.has(nu(ws[a].t))) c += 5.0;
    for (let k = i + 1; k <= j; k++) c += (fala(k - 1) < fala(k) || LIGA_TRAS.has(nu(ws[pags[k][0]].t))) ? 1.0 : 1.5;
    return c;
  };
  const melhor = new Array(n + 1).fill(0.0), de = new Array(n + 1).fill(0);   // melhor[j] = menor custo das páginas 0..j-1
  for (let j = 1; j <= n; j++) {
    melhor[j] = melhor[j - 1] + custo(j - 1, j - 1);
    de[j] = j - 1;
    for (let i = j - 2; i >= 0; i--) {
      const c = custo(i, j - 1);
      if (c === null) break;                                     // mais páginas só aumentam: daqui para trás não cabe
      if (melhor[i] + c < melhor[j] - 1e-9) { melhor[j] = melhor[i] + c; de[j] = i; }
    }
  }
  const out = [];
  for (let j = n; j > 0; j = de[j]) out.push([pags[de[j]][0], pags[j - 1][1]]);
  return out.reverse();
}

// LEITURA MÍNIMA sobre as páginas de UM bloco de fala corrida (sem limite duro dentro): a página curta no ar junta na vizinha
// (`juntarCurtas`); a que pisca (menos de 0,6 s) e não cabe em nenhuma recebe da vizinha as palavras que faltam (o mínimo que resolve). (a mesma conta do motor)
function leituraMinima(ws, L, pags, por, porChave) {
  let out = juntarCurtas(ws, pags, por, porChave);
  const chaves = (a, b) => { let c = 0; for (let k = a; k < b; k++) if (ws[k].chave) c++; return c; };
  const cabe = (a, b) => b - a <= por && !(porChave && chaves(a, b) > 1);
  let n;
  for (n = 0; n < out.length; n++) {                             // 2) a vizinha cede
    if (!curtaNoAr(ws, out, n, false)) continue;
    let feito = false;
    for (const lado of [-1, 1]) {                                // primeiro a de antes, depois a de depois
      const v = n + lado;
      if (feito || v < 0 || v >= out.length) continue;
      for (let j = 1; j < por; j++) {                            // quantas palavras a vizinha cede: o mínimo que resolve
        const c = lado < 0 ? out[v][1] - j : out[v][0] + j;      // o novo limite entre as duas
        if (!(out[v][0] < c && c < out[v][1])) break;
        const teste = out.map((p) => [p[0], p[1]]);
        if (lado < 0) { teste[v][1] = c; teste[n][0] = c; } else { teste[v][0] = c; teste[n][1] = c; }
        const limpo = L[c] >= 1 || gruda(ws, c, out[v][0], out[v][1]) === 0;
        // 22/12 (conserto da junção): quem cede não fica com uma palavra só («Tá na ação do dia | também» 0,30 s no ar)
        const orfa = teste[v][1] - teste[v][0] === 1 && !forte(ws[teste[v][0]]);
        if (limpo && !orfa && cabe(teste[n][0], teste[n][1]) && !todasVazias(ws, teste[v][0], teste[v][1]) && !curtaNoAr(ws, teste, n, false)
          && !curtaNoAr(ws, teste, v, false)) { out = teste; feito = true; break; }
      }
    }
  }
  return out;
}

// as páginas como faixas [de, ate) de índices de `ws` (palavras em ordem de tempo: { t, i, f, chave })
export function faixas(ws, porPagina = 5, { porChave = true, marcas = [] } = {}) {
  const por = Math.max(1, porPagina | 0);
  const L = limites(ws, marcas);
  const out = [];
  let bloco = 0;
  for (let fb = 1; fb <= ws.length; fb++) {
    if (fb < ws.length && L[fb] !== 3) continue;
    const pags = [];                                             // o bloco [bloco, fb) é fala corrida: frases pela marca de força 2
    let ini = bloco;
    for (let k = bloco + 1; k <= fb; k++) {
      if (k < fb && L[k] !== 2) continue;
      pags.push(...cortar(ws, L, ini, k, por));
      ini = k;
    }
    for (const [a, b] of leituraMinima(ws, L, pags, por, porChave)) out.push(...(porChave ? umaChave(ws, a, b) : [[a, b]]));
    bloco = fb;
  }
  return out;
}

export const paginar = (ws, porPagina = 5, opts = {}) => faixas(ws, porPagina, opts).map(([a, b]) => ws.slice(a, b));

// COLA (desenho da cinética): a curta nasce junto da palavra seguinte, como uma unidade só («a gente»). Devolve, para cada
// palavra da página, se ela cola na seguinte. Não cola: chave, pontuação na curta, número, unidade («ml 49» nunca), palavra que
// anda com a de antes («lá né») e a curta que vem antes de outra que já cola («é» + «de arrasar», nunca «é de» + «arrasar»).
export function colas(pag, cola = PAUSA) {
  const g = new Array(pag.length).fill(false);
  for (let k = pag.length - 2; k >= 0; k--) {
    const w = pag[k], nx = pag[k + 1], s = nu(w.t);
    const curta = s.length > 0 && !/\s/.test(String(w.t).trim()) && !temDigito(w.t) && (s.length <= 2 || VAZIAS.has(s));
    g[k] = curta && !w.chave && !nx.chave && !LIGA_TRAS.has(s) && !UNIDADES.has(s) && !/[.,;:!?]$/.test(cru(w.t))
      && nx.i - w.i <= cola && !g[k + 1];
  }
  return g;
}

// LINHA (23/12): onde a linha quebra dentro da página, nos filmes do olhar de hoje (`semSolta`). A quebra gulosa punha o artigo ou a
// preposição sozinho («DE | UM TEMPEROZINHO»). Vale a divisão de menor custo: caber na largura; nenhuma linha com UMA palavra de
// ligação só; o menor número de linhas; não acabar a linha no meio do que anda junto; linhas parecidas.
// `forte` (23/12 à noite, `semSolta: 2`): acabar a linha na preposição pesa dez vezes mais («AQUELA CEIA DE | NATAL»), ainda abaixo de uma linha a mais.
// `ws[k].t`: como veio, antes da caixa alta do estilo (a maiúscula diz o que é nome). `mede(a, b)`: a largura de [a, b). Devolve [[a, b), ...]. (a mesma conta de sentido.py)
export const solta = (t) => SOLTAS.has(nu(t));
export function linhas(ws, mede, larg, forte = false) {
  const n = ws.length;
  if (!n) return [];
  const custo = (a, b) => {
    const w = mede(a, b);
    let c = 1000.0 + (w > larg ? (b - a > 1 ? 1e6 : 0.0) : 20.0 * ((larg - w) / larg) ** 2);
    if (b - a === 1 && n > 1 && solta(ws[a].t)) c += 5000.0;
    if (b < n) { const g = gruda(ws, b, 0, n); c += forte ? (g === 2 ? 600.0 : g ? 300.0 : 0.0) : g === 2 ? 200.0 : g ? 30.0 : 0.0; }
    return c;
  };
  const melhor = [new Array(n + 1).fill(Infinity)], de = [new Array(n + 1).fill(0)];     // melhor[l][j]: palavras 0..j-1 em l linhas
  melhor[0][0] = 0.0;
  for (let l = 1; l <= n; l++) {
    melhor.push(new Array(n + 1).fill(Infinity)); de.push(new Array(n + 1).fill(0));
    for (let j = l; j <= n; j++) for (let i = l - 1; i < j; i++) {
      if (melhor[l - 1][i] === Infinity) continue;
      const c = melhor[l - 1][i] + custo(i, j);
      if (c < melhor[l][j] - 1e-9) { melhor[l][j] = c; de[l][j] = i; }
    }
  }
  let l = 1;
  for (let k = 2; k <= n; k++) if (melhor[k][n] < melhor[l][n] - 1e-9) l = k;
  const out = [];
  for (let j = n; l > 0; j = de[l][j], l--) out.push([de[l][j], j]);
  return out.reverse();
}
