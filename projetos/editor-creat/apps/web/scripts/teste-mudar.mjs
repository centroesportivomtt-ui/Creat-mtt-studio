// Teste de unidade da tela Mudar: a conta do tempo, o ímã da alça, o corpo do pedido e o rascunho guardado no aparelho.
//   node --test scripts/teste-mudar.mjs
import './ts-no-node.mjs';
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const loja = new Map();
globalThis.window = { localStorage: { getItem: (k) => loja.get(k) ?? null, setItem: (k, v) => loja.set(k, String(v)), removeItem: (k) => loja.delete(k), key: (i) => [...loja.keys()][i] ?? null, get length() { return loja.size; } } };
const M = await import('../lib/mudar.ts');
const R = await import('../lib/rascunhoMudar.ts');
beforeEach(() => loja.clear());

/** Um filme sorteado, com respiros, frases coladas e a logo no fim (o mesmo formato do GET …/mudar). */
function sorteio(semente) {
  let s = semente;
  return () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296; };
}
const arred = (x) => Math.round(x * 1000) / 1000;
function filme(rnd, n = 9) {
  let t = rnd() < 0.5 ? 0.2 : 0.9;
  const frases = [];
  for (let i = 0; i < n; i++) {
    const inicio = arred(t), fim = arred(t + 1.2 + rnd() * 4);
    frases.push({ id: `B${i}.0.0`, inicio, fim, texto: `Frase ${i}.`, pode_tirar: i < n - 1, porque: i < n - 1 ? null : 'A logo aparece nesta hora.' });
    t = fim + (rnd() < 0.5 ? 0.08 : 0.4 + rnd());
  }
  const u = frases[n - 1].fim, fim_util = arred(u + 0.9), duracao = arred(fim_util + 2.5);
  frases.forEach((f, i) => { f.leva = [f.inicio, frases[i + 1]?.inicio ?? f.fim]; });
  const respiros = [[0, frases[0].inicio], ...frases.map((f, i) => [f.fim, frases[i + 1]?.inicio ?? fim_util])].filter(([a, b]) => b - a >= 0.4);
  return { versao: 'v1', base: 'abc', pode: true, porque: null, codigo: null, duracao, fim_util, frases, respiros,
    musica: { atual: { trilha: 'a', titulo: 'A' }, opcoes: [{ id: 'calma', trilha: 'b', titulo: 'B' }], pode_tirar: true, volumes: [-3, 3] },
    legenda: { lugar: 'baixo', lugares: ['cima', 'meio', 'baixo', 'sem'], tamanho: 1, tamanhos: [0.85, 1, 1.2] }, velocidade: { atual: 1.1, opcoes: [1, 1.1, 1.2] }, fita: null };
}
const mudas = (x) => ({ ...R.NADA, ...x });

test('o tempo da tela é o do editor: 200 combinações contra a conta feita de milésimo em milésimo', () => {
  for (let k = 0; k < 200; k++) {
    const rnd = sorteio(k * 7919 + 3), m = filme(rnd);
    const tirar = m.frases.filter((f) => f.pode_tirar && rnd() < 0.3).map((f) => f.id);
    let r = mudas({ tirar, velocidade: rnd() < 0.5 ? 1.2 : null });
    for (const [a, b] of m.respiros) if (rnd() < 0.4) r = M.comTrecho(r, M.ima(m, a + 0.05), M.ima(m, b));
    const janelas = [...m.frases.filter((f) => tirar.includes(f.id)).map((f) => f.leva), ...r.trechos];
    let fica = 0;
    for (let ms = 0; ms < m.duracao * 1000; ms++) if (!janelas.some(([a, b]) => ms + 0.5 >= a * 1000 && ms + 0.5 < b * 1000)) fica++;
    const certo = fica / 1000 * 1.1 / (r.velocidade ?? 1.1);
    assert.ok(Math.abs(M.tempoFinal(m, r) - certo) <= 0.1, `combinação ${k}: ${M.tempoFinal(m, r)} x ${certo}`);
  }
  // o exemplo do contrato: 63,063 s, uma frase de 9,0 s fora, 1,1
  const m = { ...filme(sorteio(1)), duracao: 63.063, frases: [{ id: 'x', inicio: 10, fim: 18, leva: [10, 19], texto: '', pode_tirar: true, porque: null }], velocidade: { atual: 1, opcoes: [1, 1.1] } };
  assert.equal(M.tempoFinal(m, mudas({ tirar: ['x'], velocidade: 1.1 })).toFixed(2), '49.15');
});

test('a alça nunca para no meio de uma frase', () => {
  for (let k = 0; k < 60; k++) {
    const rnd = sorteio(k * 104729 + 1), m = filme(rnd);
    for (let i = 0; i < 200; i++) {
      const x = M.ima(m, rnd() * (m.duracao + 1) - 0.5);
      assert.ok(x >= 0 && x <= m.fim_util, `${x} fora do filme`);
      const cortada = m.frases.find((f) => x > f.inicio + 0.05 && x < f.fim - 0.05);
      assert.equal(cortada, undefined, `alça em ${x} corta ${JSON.stringify(cortada)}`);
    }
    // pela seta: anda sempre, e chega na outra ponta
    let t = 0, passos = 0;
    for (;;) { const n = M.passoDaAlca(m, t, 1); if (n === t) break; assert.ok(n > t); t = n; passos++; }
    assert.ok(Math.abs(t - m.fim_util) < 0.11 && passos > 5, `parou em ${t} de ${m.fim_util}`);
  }
});

test('vozes que se cruzam: a alça não para na borda que cai dentro da outra frase', () => {
  const f = (id, inicio, fim, leva) => ({ id, inicio, fim, leva, texto: id, pode_tirar: true, porque: null });
  const m = { ...filme(sorteio(3)), duracao: 20, fim_util: 18, frases: [f('a', 1, 6, [1, 5]), f('b', 5, 9, [6, 11]), f('c', 11, 16, [11, 16])], respiros: [[0, 1], [9, 11], [16, 18]] };
  for (let t = 0; t <= 18; t += 0.05) { const x = M.ima(m, t); assert.ok(!m.frases.some((y) => y.inicio < x - 0.05 && y.fim > x + 0.05), `${t} parou em ${x}`); }
});

test('trecho: junta os que se tocam, traz de volta e não deixa sobra menor que o mínimo', () => {
  let r = M.comTrecho(mudas({}), 2, 3);
  r = M.comTrecho(r, 3.02, 4);
  assert.deepEqual(r.trechos, [[2, 4]]);
  assert.deepEqual(M.semTrecho(r, 2.5, 3).trechos, [[2, 2.5], [3, 4]]);
  assert.deepEqual(M.semTrecho(r, 2.2, 4).trechos, []);
});

test('a escolha que já vem pronta é o maior respiro que ainda está no filme; sem nenhum, a última frase que pode sair', () => {
  const m = filme(sorteio(42));
  const maior = [...m.respiros].sort((p, q) => (q[1] - q[0]) - (p[1] - p[0]))[0];
  assert.deepEqual(M.escolhaInicial(m, R.NADA), maior);
  const semRespiro = { ...m, respiros: [] };
  assert.deepEqual(M.escolhaInicial(semRespiro, R.NADA), m.frases.at(-2).leva);
  const semVoz = { ...m, frases: [], respiros: [[0, m.fim_util]] };
  const [a, b] = M.escolhaInicial(semVoz, R.NADA);
  assert.ok(b - a <= 3.01 && a > 0 && b < m.fim_util, 'filme sem voz não vem com o filme inteiro escolhido');
});

test('o que não pode: menos de 5 s, nenhuma fala, limites; voltar atrás sempre pode', () => {
  const m = filme(sorteio(5));
  m.frases.forEach((f) => { f.pode_tirar = true; });
  const todas = m.frases.map((f) => f.id);
  assert.match(M.naoPode(m, R.NADA, mudas({ tirar: todas })), /uma fala/);
  const m2 = { ...m, duracao: m.frases.at(-1).fim, fim_util: m.frases.at(-1).fim };
  const curta = m2.frases.reduce((p, f) => (f.leva[1] - f.leva[0] < p.leva[1] - p.leva[0] ? f : p));
  assert.match(M.naoPode(m2, R.NADA, mudas({ tirar: todas.filter((x) => x !== curta.id) })) ?? '', /5 segundos|^$/);
  assert.match(M.naoPode(m, R.NADA, mudas({ trechos: Array.from({ length: 11 }, (_, i) => [i, i + 0.3]) })), /10 trechos/);
  assert.equal(M.naoPode(m, mudas({ tirar: todas }), mudas({ tirar: todas.slice(1) })), null);
});

test('valor igual ao do filme não conta; o N do botão é o do corpo mandado', () => {
  const m = filme(sorteio(9));
  const id = m.frases[1].id, outra = m.frases[2].id;
  const igual = M.normal(m, mudas({ lugar: 'baixo', tamanho: 1, velocidade: 1.1, volume: 0, musica: { trilha: 'a', titulo: 'A' }, textos: { [id]: 'Frase 1.' } }));
  assert.deepEqual(igual, R.NADA);
  // corrigiu e depois cortou a mesma frase: conta uma vez só, e a correção não vai
  const r = M.normal(m, mudas({ tirar: [id], textos: { [id]: 'Outra', [outra]: 'Certo' }, musica: { sem: true }, volume: -3, lugar: 'sem', tamanho: 1.2, velocidade: 1.2 }));
  const corpo = M.corpoDoPedido(m, r, 'uuid');
  assert.deepEqual(corpo, { id: 'uuid', base: 'abc', tirar_frases: [id], corrigir: [{ frase: outra, texto: 'Certo' }], musica: { sem: true }, legenda: { lugar: 'sem' }, velocidade: 1.2 });
  assert.equal(M.quantas(r), 5);
  assert.deepEqual(M.resumo(m, r).map((x) => x.texto), ['1 frase cortada', '1 legenda corrigida', 'Sem música', 'Sem legenda', 'Mais rápido']);
  assert.deepEqual(M.corpoDoPedido(m, R.NADA, 'u'), { id: 'u', base: 'abc' });
});

test('trazer de volta serve para a frase riscada e para a que saiu com um trecho', () => {
  const m = filme(sorteio(11)), f = m.frases[3];
  assert.equal(M.saiu(f, M.trazer(mudas({ tirar: [f.id] }), f)), false);
  const r = M.comTrecho(R.NADA, m.frases[2].leva[0], m.frases[4].leva[0]);
  assert.equal(M.saiu(f, r), true);
  const v = M.trazer(r, f);
  assert.equal(M.saiu(f, v), false);
  assert.equal(M.saiu(m.frases[2], v), true);
});

test('só as abas do que dá para mudar; a velocidade fala em relação ao filme', () => {
  const m = filme(sorteio(2));
  assert.deepEqual(M.abasDe(m), ['fala', 'musica', 'legenda', 'velocidade', 'trecho']);
  assert.deepEqual(M.abasDe({ ...m, frases: [], legenda: null, velocidade: { atual: 1, opcoes: [1] }, musica: { atual: null, opcoes: [], pode_tirar: false, volumes: [] } }), ['trecho']);
  assert.deepEqual([1, 1.1, 1.2].map((v) => M.nomeDaVelocidade(v, 1)), ['Normal', 'Um pouco mais rápido', 'Bem mais rápido']);
  assert.deepEqual([1, 1.1, 1.2].map((v) => M.nomeDaVelocidade(v, 1.2)), ['Bem mais devagar', 'Um pouco mais devagar', 'Como está']);
});

test('rascunho: conta, some quando foi mandado, quando saiu filme novo e quando envelhece', () => {
  const f = { v: 1, base: 'abc', agora: mudas({ tirar: ['a', 'b'] }), historia: [R.NADA], id: null, enviado: null, em: new Date().toISOString() };
  assert.equal(R.contarMudancas('p_1', 'v1'), 0);
  R.gravarRascunho('p_1', 'v1', f);
  assert.deepEqual([...loja.keys()], ['ec-mudar|p_1|v1']);
  assert.equal(R.contarMudancas('p_1', 'v1'), 2);
  R.gravarRascunho('p_1', 'v1', { ...f, enviado: f.em });
  assert.equal(R.contarMudancas('p_1', 'v1'), 0);
  R.gravarRascunho('p_1', 'v1', f); R.gravarRascunho('p_10', 'v1', f); R.gravarRascunho('p_1', 'v2', f);
  R.limparRascunhos('p_1', 'v2');
  assert.deepEqual([...loja.keys()].sort(), ['ec-mudar|p_10|v1', 'ec-mudar|p_1|v2']);
  R.gravarRascunho('p_1', 'v2', { ...f, em: new Date(Date.now() - 31 * 864e5).toISOString() });
  assert.equal(R.lerRascunho('p_1', 'v2'), null);
  loja.set('ec-mudar|p_1|v3', '{"v":1,"agora":{"tirar":"x"}}');
  assert.equal(R.lerRascunho('p_1', 'v3'), null);
});

test('sem armazenamento, o rascunho vale na memória da página', () => {
  const guarda = window.localStorage;
  window.localStorage = { getItem() { throw new Error('bloqueado'); }, setItem() { throw new Error('bloqueado'); }, removeItem() { throw new Error('bloqueado'); }, key() { throw new Error('bloqueado'); }, get length() { throw new Error('bloqueado'); } };
  R.gravarRascunho('p_m', 'v1', { v: 1, base: 'abc', agora: mudas({ volume: 3 }), historia: [], id: null, enviado: null, em: new Date().toISOString() });
  assert.equal(R.contarMudancas('p_m', 'v1'), 1);
  R.gravarRascunho('p_m', 'v1', null);
  assert.equal(R.contarMudancas('p_m', 'v1'), 0);
  window.localStorage = guarda;
});

test('a frase do editor chega sem palavra de dentro e com o artigo certo', async () => {
  const { semJargao } = await import('../lib/textoLapis.ts');
  assert.equal(semJargao('A direção parou e não vai tentar de novo'), 'A escolha das falas parou e não vai tentar de novo.');
  assert.equal(semJargao('Pedir a direção de novo com o mesmo material e o mesmo pedido.'), 'Escolher as falas de novo com o mesmo material e o mesmo pedido.');
  assert.equal(semJargao('o render caiu no meio'), 'A montagem caiu no meio.');
  assert.equal(semJargao('parou no render'), 'Parou na montagem.');
  assert.equal(semJargao('a montagem parou no meio da legenda'), 'A montagem parou no meio da legenda.');
});
