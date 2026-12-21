// Teste de unidade do nome do filme e do tradutor da borda (21/12, ordem do dono: "não pode ter essa questão de V1, V2, V3").
//   node --test scripts/teste-versao.mjs
import './ts-no-node.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
const { semVersao, erroSemVersao, filmeCitado, nomeDoFilme, filmeNaFrase, papelDoFilme, dataHora } = await import('../lib/versao.ts');

const NUM = /\b[vV]\d{1,4}\b|vers[ãa]o\s+\d/;
// 13:40Z = 10:40 na Bahia
const LISTA = [
  { id: 'v12', rotulo: 'V9', estado: 'reprovada', criado: '2026-12-14T12:12:00Z' },
  { id: 'v20', rotulo: 'V10', estado: 'entregue', criado: '2026-12-15T12:00:00Z' },
  { id: 'v23', rotulo: 'V11', estado: 'entregue', criado: '2026-12-16T13:40:00Z' },
];

test('sem a lista do projeto: a mensagem do motor fala "nova versão" e concorda', () => {
  const casos = [
    ['A conferência segurou a V32.', 'A conferência segurou a nova versão.'],
    ['Montar de novo a v60 com a mesma direção. Depois o editor confere e entrega sozinho.', 'Montar de novo a nova versão com a mesma direção. Depois o editor confere e entrega sozinho.'],
    ['A V60 foi reprovada.', 'A nova versão foi reprovada.'],
    ['V60 montada', 'Nova versão montada'],
    ['Conferência da V5 pronta', 'Conferência da nova versão pronta'],
    ['Conferindo a versão 32', 'Conferindo a nova versão'],
    ['A versão V32 ficou pronta', 'A nova versão ficou pronta'],
    ['Montagem V3 pronta', 'Montagem da nova versão pronta'],
    ['A música nova sai na v61.', 'A música nova sai na nova versão.'],
    ['V12 trocada pela V13 na página de entregas.', 'Versão anterior trocada pela nova versão na página de entregas.'],
    ['V7: conserto rápido do que falhou na V6 (2 ajustes)', 'Nova versão: conserto rápido do que falhou na versão anterior (2 ajustes)'],
    ['as versões V1, V2 e V3 ficam guardadas', 'as versões anteriores ficam guardadas'],
    ['O filme (v60) está pronto', 'O filme está pronto'],
    ['Montando a nova V3', 'Montando a nova versão'],
  ];
  for (const [de, para] of casos) assert.equal(semVersao(de), para);
});

test('com a lista: atual, anterior e data em vez de número (id técnico minúsculo, número do dono maiúsculo)', () => {
  const op = { versoes: LISTA };
  assert.equal(semVersao('A V11 continua pronta e guardada.', op), 'A versão atual continua pronta e guardada.');
  assert.equal(semVersao('a v23 já foi aprovada', op), 'a versão atual já foi aprovada');
  assert.equal(semVersao('Quer voltar para a V9 ou para a V10?', op), 'Quer voltar para a versão de 14/12, 09:12 ou para a versão de 15/12, 09:00?');
  assert.equal(semVersao('Montando a v24 de novo', op), 'Montando a nova versão de novo');
  assert.equal(semVersao('a v15 não é a mais nova', op), 'a versão anterior não é a mais nova');
  assert.equal(semVersao('O que mudou desde a V9', { versoes: [LISTA[0], LISTA[2]] }), 'O que mudou desde a versão anterior');
});

test('não estraga nome de projeto, ferramenta, arquivo, medida nem o que está entre aspas', () => {
  const iguais = [
    'Projeto criado: A VIAGEM V8', 'O projeto A VIAGEM V8 entrou na fila', 'Vídeo gerado no Kling V3', 'Kling V3 gerou a cena', 'voz feita com eleven_v3',
    'saidas/p_abc/v3/final.mp4', 'final_v3.mp4', 'baixou v3.mp4', 'modelo v2.5 no ar', 'Trocar a música por “Pulso V3”', 'Ele disse «compre o V8 hoje»',
    'fiz uma versão 30 s mais curta', 'Radar lendo 13 de 23', 'Master 4K pronto', 'motor V8 na legenda', 'TV50 e V60s', '',
  ];
  for (const t of iguais) assert.equal(semVersao(t), t);
  assert.equal(semVersao('O projeto a viagem v8 parou: a V3 não montou', { nomes: ['a viagem v8'] }), 'O projeto a viagem v8 parou: a nova versão não montou');
  assert.equal(semVersao(null), '');
  assert.equal(semVersao('Peça "V3" na conversa'), 'Peça "nova versão" na conversa');
});

test('traduzir duas vezes dá o mesmo texto', () => {
  for (const t of ['A conferência segurou a V32.', 'V7: conserto do que falhou na V6', 'Entregar de novo a v2']) {
    assert.equal(semVersao(semVersao(t)), semVersao(t));
    assert.ok(!NUM.test(semVersao(t)));
  }
});

test('o papel e o nome na tela', () => {
  assert.deepEqual(LISTA.map((v) => papelDoFilme(v.id, LISTA)), ['anterior', 'anterior', 'atual']);
  assert.deepEqual(nomeDoFilme('v23', LISTA), { nome: 'Filme atual', quando: '16/12, 10:40' });
  assert.deepEqual(nomeDoFilme('v12', LISTA), { nome: 'Filme anterior', quando: '14/12, 09:12' });
  assert.equal(nomeDoFilme('v23', [LISTA[2]]).nome, 'Filme');               // um filme só: não há o que distinguir
  const comNova = [...LISTA, { id: 'v24', estado: 'reprovada_qa', criado: '2026-12-17T12:00:00Z' }];
  assert.equal(nomeDoFilme('v24', comNova).nome, 'Nova versão');
  assert.equal(nomeDoFilme('v23', comNova).nome, 'Filme atual');
  assert.equal(filmeNaFrase('v23', [LISTA[2]], 'a'), 'ao filme');
  assert.equal(filmeNaFrase('v23', LISTA, 'de'), 'do filme atual');
  assert.equal(filmeNaFrase('v12', LISTA, 'em'), 'no filme de 14/12, 09:12');
  assert.equal(filmeNaFrase('v24', comNova, 'de'), 'da nova versão');
  assert.equal(filmeNaFrase('v99', LISTA), 'o filme');
  assert.equal(dataHora('lixo'), '');
});

test('o aviso do celular (public/sw.js): sem número, sem prometer filme novo e sem mexer no nome do projeto', async () => {
  const { readFileSync } = await import('node:fs');
  const sw = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8');
  const fonte = /const semVersao = [\s\S]*?;\n(?=const texto)/.exec(sw)[0];
  const doAviso = new Function(`${fonte} return semVersao;`)();
  assert.equal(doAviso('Super Kal · V23'), 'Super Kal');
  assert.equal(doAviso('A VIAGEM V8 · V2'), 'A VIAGEM V8');
  assert.equal(doAviso('A VIAGEM V8'), 'A VIAGEM V8');
  assert.equal(doAviso('Super Kal: a V12 ficou segurada na conferência'), 'Super Kal: a versão ficou segurada na conferência');
  assert.equal(doAviso('Lançamento do V8 · V2'), 'Lançamento do V8');
  assert.equal(doAviso('Lançamento do V8: a montagem da V3 parou'), 'Lançamento do V8: a montagem da versão parou');
  assert.equal(doAviso('Natal: nada montado: a direção nova saiu igual à V23. A V23 fica para você olhar'), 'Natal: nada montado: a direção nova saiu igual à de antes. A versão fica para você olhar');
});

test('pedir ajuste não troca o posto dos filmes (achado da revisão de 21/12)', () => {
  const v20 = { id: 'v20', estado: 'entregue', criado: '2026-12-15T12:00:00Z' }, v23 = { id: 'v23', estado: 'reprovada', criado: '2026-12-16T13:40:00Z' };
  const v24 = { id: 'v24', estado: 'montando', criado: '2026-12-16T15:00:00Z' };
  assert.deepEqual([v20, v23].map((v) => nomeDoFilme(v.id, [v20, v23]).nome), ['Filme anterior', 'Filme em ajuste']);
  assert.deepEqual([v20, v23, v24].map((v) => nomeDoFilme(v.id, [v20, v23, v24]).nome), ['Filme anterior', 'Filme em ajuste', 'Nova versão']);
  assert.equal(nomeDoFilme('v23', [v23]).nome, 'Filme em ajuste');           // um filme só: não vira "anterior"
  assert.equal(semVersao('Ajuste da v23 pedido (só neste projeto).', { versoes: [v20, v23] }), 'Ajuste do filme pedido (só neste projeto).');
  const seg = { id: 'v24', estado: 'reprovada_qa', criado: '2026-12-16T15:00:00Z' }, v25 = { id: 'v25', estado: 'montando', criado: '2026-12-16T16:00:00Z' };
  assert.equal(nomeDoFilme('v24', [v20, seg, v25]).nome, 'Versão segurada');
  assert.equal(nomeDoFilme('v20', [v20, seg, v25]).nome, 'Filme');
});

test('V8 de motor, V6 de carro e "versão 2026" não são versão do filme', () => {
  const op = { versoes: LISTA };
  const iguais = ['tela final para carro V8 por 50 mil. Usar o jingle na versão 2026', 'Hilux V6 entrou na abertura', 'motor 3.0 V6 na legenda', 'motor 2.0 V6', 'troca a legenda para carro V8 por 50 mil'];
  for (const t of iguais) { assert.equal(semVersao(t), t); assert.equal(semVersao(t, op), t); assert.equal(semVersao(t, { ...op, exato: true }), t); }
  // o texto exato que o dono confirma: só sai número que é de uma versão do projeto
  assert.equal(semVersao('tirar o final da V11 e pôr a V6 da Hilux', { ...op, exato: true }), 'tirar o final da versão atual e pôr a V6 da Hilux');
  assert.equal(semVersao('Montei a V3 e refiz a V4'), 'Montei a versão anterior e refiz a nova versão');
});

test('"o que mudou" fala do filme de antes, pelo id técnico mesmo em maiúscula', () => {
  const op = { versoes: LISTA, ids: true };
  assert.equal(semVersao('Mesmo corte da V20, montado de novo', { ...op, versoes: LISTA.slice(1) }), 'Mesmo corte da versão anterior, montado de novo');
  assert.equal(semVersao('Corrigiu o que a conferência apontou na V12: volume', op), 'Corrigiu o que a conferência apontou na versão de 14/12, 09:12: volume');
  // V11 é o rótulo do v23: com ids, um número que é id vence o rótulo de outro
  const troca = [{ id: 'v11', rotulo: 'V7', estado: 'entregue', criado: '2026-12-14T12:00:00Z' }, { id: 'v23', rotulo: 'V11', estado: 'entregue', criado: '2026-12-16T12:00:00Z' }];
  assert.equal(semVersao('Mesmo corte da V11', { versoes: troca, ids: true }), 'Mesmo corte da versão anterior');
  assert.equal(semVersao('Mesmo corte da V11', { versoes: troca }), 'Mesmo corte da versão atual');
});

test('erro sem a lista do projeto fala "esta versão"', () => {
  assert.equal(erroSemVersao('a v20 já foi aprovada'), 'esta versão já foi aprovada');
  assert.equal(erroSemVersao('A entrega da v20 não falhou'), 'A entrega desta versão não falhou');
  assert.equal(erroSemVersao('a v3 não é a mais nova; a mais nova é a v5'), 'a versão anterior não é a mais nova; a mais nova é a nova versão');
  assert.equal(erroSemVersao('sem espaço no disco'), 'sem espaço no disco');
});

test('nome de vídeo com V2 no meio passa igual', () => {
  const t = 'O vídeo 3 (natal v2 final.mp4) não pôde ser lido e ficou de fora.';
  assert.equal(semVersao(t, { versoes: LISTA, nomes: ['Natal', 'natal v2 final.mp4'] }), t);
  assert.equal(semVersao('O vídeo 1 (V2 final.mp4) ficou de fora.', { nomes: ['V2 final.mp4'] }), 'O vídeo 1 (V2 final.mp4) ficou de fora.');
});

test('o filme citado pela data que a tela mostra vira o id; na dúvida, nenhum', () => {
  assert.equal(filmeCitado('volta para a abertura do filme de 14/12', LISTA), 'v12');
  assert.equal(filmeCitado('usa o final da versão de 16/12, 10:40', LISTA), 'v23');
  assert.equal(filmeCitado('usa o final da versão de 16/12, 11:00', LISTA), null);
  assert.equal(filmeCitado('gostei do filme anterior', LISTA), null);                    // dois anteriores
  assert.equal(filmeCitado('gostei do filme anterior', LISTA.slice(1)), 'v20');
  assert.equal(filmeCitado('a oferta vale até 14/12', LISTA), null);
});
