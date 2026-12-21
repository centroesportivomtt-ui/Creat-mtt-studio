// Teste de unidade do estado do projeto na tela (21/12): "parou" só com prova, "lendo N de M" de verdade e nenhum número de versão
// em frase nenhuma. Roda sem navegador:
//   node --test scripts/teste-estado.mjs
import './ts-no-node.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
const { estadoDoProjeto, comEstadoVivo, restoDoRecado, trabalhoAtivo } = await import('../lib/estadoUnico.ts');
const { estadoDaTela, numerarVersoes } = await import('../lib/telaNova.ts');
const { quemAbrir, noPrazo, resumoDoFio, caminhoDoFio } = await import('../lib/inicio.ts');
const { traduzirMensagem, seloDoProjeto, filmeDaSerie } = await import('../lib/estados.ts');
const { montarFio, blocosDaMesa, resumoBloco } = await import('../lib/fio.ts');
const { rotuloEtapa, rotuloPasso, rotuloFerramenta } = await import('../lib/equipe.ts');
const { fraseDaFalta } = await import('../lib/vocabulario.ts');
const { juriDaVersao, linhaDoJuri, fraseDoJuri } = await import('../lib/contagem.ts');
const { semVersao } = await import('../lib/versao.ts');
const acoes = await import('../lib/acoes.ts');

const NUM = /\b[vV]\d{1,4}\b|vers[ãa]o\s+\d/;
const AGORA = Date.parse('2026-12-21T20:00:00Z');
const ha = (min) => new Date(AGORA - min * 60_000).toISOString();
const arq = (n, lidos) => Array.from({ length: n }, (_, i) => ({ id: `a${i + 1}`, nome: `v${i + 1}.mov`, chave: null, bytes: 1, estado: i < lidos ? 'analisado' : 'ingerido', criado: ha(90) }));
const job = (etapa, estado, extra = {}) => ({ id: `${etapa}-${estado}`, etapa, estado, alvo: null, tentativas: 1, erro: null, ...extra });
const ev = (id, tipo, min, extra = {}) => ({ id, projeto: 'p_x', ts: ha(min), tipo, etapa: null, alvo: null, progresso: null, estado: null, mensagem: null, dados: null, ...extra });
const lendo = (x = {}) => ({ id: 'p_x', nome: 'BATIDA DE LOJA', estado: 'lendo', atualizado: ha(45), criado: ha(120), dados: { envio_fechado: true, pedido: { texto: 'x' } }, versoes: [], arquivos: arq(23, 13), ...x });

test('o caso do dono: lendo há 45 min sem mudar de estado, com trabalho rodando, não é parada; e conta 13 de 23', () => {
  const e = estadoDoProjeto(lendo({ jobs: [job('analise', 'feito'), job('analise', 'rodando'), job('ingest', 'pendente')] }), [], AGORA);
  assert.equal(e.chave, 'editando');
  assert.equal(e.frase, 'Radar lendo 13 de 23');
  assert.equal(e.contador, '13 / 23');
});

test('só com evento recente também não é parada', () => {
  assert.equal(estadoDoProjeto(lendo({ jobs: [] }), [ev(1, 'etapa_progresso', 2, { etapa: 'analise' })], AGORA).chave, 'editando');
});

test('um vídeo calado por 31 min com o trabalho rodando segue em edição, sem fingir que está vivo', () => {
  const e = estadoDoProjeto(lendo({ jobs: [job('analise', 'rodando')] }), [ev(1, 'etapa_inicio', 31, { etapa: 'analise', alvo: 'a14' })], AGORA);
  assert.equal(e.chave, 'editando');
  assert.equal(e.vivo, false);
});

test('o resumo da lista sozinho não prova parada', () => {
  const e = estadoDoProjeto({ id: 'p_x', nome: 'x', estado: 'lendo', atualizado: ha(300), arquivos: 23 }, [], AGORA);
  assert.equal(e.chave, 'editando');
  assert.ok(!/ 0 de /.test(e.frase));
});

test('parada de verdade: nada na fila e sem sinal; diz o que houve e o que fazer, sem jargão', () => {
  const e = estadoDoProjeto(lendo({ jobs: [job('analise', 'feito')] }), [ev(1, 'etapa_progresso', 40, { etapa: 'analise' })], AGORA);
  assert.equal(e.chave, 'parou');
  assert.equal(e.frase, 'Parou na leitura');
  assert.equal(e.recado, 'A edição parou na leitura há 40 min. Abra o projeto e peça na conversa para continuar.');
  assert.ok(!/sem not/i.test(JSON.stringify(e)));
});

test('trabalho de fundo (cópia na nuvem, Dropbox) na fila não esconde uma parada', () => {
  assert.equal(trabalhoAtivo([job('espelho', 'pendente'), job('dropbox', 'rodando')]), null);
  assert.equal(estadoDoProjeto(lendo({ jobs: [job('espelho', 'pendente')] }), [], AGORA).chave, 'parou');
});

test('erro num vídeo com outro trabalho andando continua em edição; erro sem nada na fila parou, na etapa certa', () => {
  const p = lendo({ estado: 'erro', jobs: [job('analise', 'falhou', { erro: 'boom' }), job('analise', 'rodando')] });
  assert.equal(comEstadoVivo(p).estado, 'lendo');
  assert.equal(estadoDoProjeto(p, [], AGORA).chave, 'editando');
  const q = estadoDoProjeto(lendo({ estado: 'erro', jobs: [job('analise', 'falhou', { erro: 'boom' })] }), [], AGORA);
  assert.equal(q.frase, 'Parou na leitura');
  assert.equal(q.recado, 'A edição parou na leitura. Abra o projeto para tentar de novo.');
  const c = estadoDoProjeto(lendo({ estado: 'erro', jobs: [job('montagem', 'falhou', { erro: 'HTTP 402 payment required' })] }), [], AGORA);
  assert.match(c.recado, /^Acabou o crédito da IA\. Coloque crédito/);
});

const VERSOES = [
  { id: 'v11', rotulo: 'V7', estado: 'reprovada', criado: '2026-12-14T12:12:00Z', video: 'a', qa: null, link: null, reprovacao: null },
  { id: 'v23', rotulo: 'V8', estado: 'entregue', criado: '2026-12-16T13:40:00Z', video: 'b', qa: null, link: null, reprovacao: null },
];
test('nenhum estado mostra número de versão', () => {
  const base = { nome: 'x', atualizado: ha(5), arquivos: arq(3, 3), dados: { envio_fechado: true, pedido: { texto: 'x' } } };
  const casos = [
    { ...base, estado: 'reprovado_qa', versoes: [{ ...VERSOES[1], id: 'v32', estado: 'reprovada_qa' }] },
    { ...base, estado: 'reprovado_qa', versoes: VERSOES, dados: { precisa_de_voce: { falta: 'a V32 ficou sem a fala do preço' } } },
    { ...base, estado: 'entregue', versoes: VERSOES },
    { ...base, estado: 'entregue', versoes: VERSOES, dados: { aprovadas: { v23: { em: ha(9) } } } },
    { ...base, estado: 'montando', versoes: [...VERSOES, { ...VERSOES[0], id: 'v24', estado: 'montando' }], jobs: [job('montagem', 'rodando', { alvo: 'v24' })] },
    { ...base, estado: 'conferindo', versoes: [{ ...VERSOES[0], id: 'v24', estado: 'montada' }], jobs: [job('qa', 'rodando')] },
    { ...base, estado: 'erro', versoes: VERSOES, jobs: [] },
  ];
  const frases = casos.map((p) => {
    const e = estadoDoProjeto(p, p.estado === 'erro' ? [ev(1, 'etapa_erro', 5, { etapa: 'montagem', mensagem: 'A montagem da V32 parou' })] : [], AGORA);
    const texto = [e.selo, e.frase, e.recado, e.causa, e.acao?.rotulo, seloDoProjeto(p).texto].filter(Boolean).join(' | ');
    assert.ok(!NUM.test(texto), texto);
    return e.frase;
  });
  assert.deepEqual(frases, ['A conferência segurou o filme', 'A nova versão ficou sem a fala do preço', 'Filme pronto', 'Filme aprovado', 'Órbita montando a nova versão', 'Lupa conferindo o filme', 'Parou na montagem']);
});

test('tela nova: atual e anterior com data; júri sem número', () => {
  assert.deepEqual(numerarVersoes(VERSOES, {}).map((v) => `${v.nome} · ${v.quando}`), ['Filme anterior · 14/12, 09:12', 'Filme atual · 16/12, 10:40']);
  assert.equal(estadoDaTela({ nome: 'x', estado: 'entregue', versoes: VERSOES, dados: {} }, [], AGORA).tela, 'pronta');
  const qa = (veredito) => ({ checagens: [{ id: 'juri_cego', ok: true, valor: { veredito, contra: 'v11', melhor_em: ['gancho'], pior_em: ['novidade'] } }] });
  for (const v of ['melhor', 'igual', 'pior']) {
    const j = juriDaVersao(qa(v), null, false);
    assert.ok(!NUM.test(linhaDoJuri(j) + fraseDoJuri(j)));
  }
  assert.equal(linhaDoJuri(juriDaVersao(qa('melhor'), null, false)), 'Ficou melhor que a versão anterior.');
});

test('a mesa e a conversa perdem o número; o que o dono escreveu fica igual', () => {
  const traduz = (t) => semVersao(t, { versoes: VERSOES, nomes: ['A VIAGEM V8'] });
  const fio = montarFio([
    ev(1, 'fala_dono', 9, { dados: { turno: 't1', texto: 'volta para a V7', via: 'texto' } }),
    ev(2, 'fala_editor', 9, { dados: { turno: 't1', bloco: 0, texto: 'Vou refazer a V8 sem a V7.' } }),
    ev(3, 'pergunta', 9, { dados: { turno: 't1', tool_use_id: 'q', texto: 'Mexo na V8?', opcoes: [{ id: 'a', rotulo: 'Sim, na V8', efeito: 'a V8 muda' }], aceita_texto: true } }),
    ev(4, 'confirmacao', 9, { dados: { turno: 't1', tool_use_id: 'c', acao: 'ajuste', titulo: 'Pedir ajuste da V8', texto_exato: 'tirar o final da V8', refaz: [], volta: 'A V8 continua guardada.', partes: [{ rotulo: 'Direção da V9', usd: 1 }] } }),
    ev(5, 'etapa_inicio', 8, { etapa: 'montagem', alvo: 'v24', mensagem: 'A montagem da V24 começou.' }),
    ev(6, 'passo', 8, { etapa: 'montagem', alvo: 'v24', dados: { passo: 'ps_1', chave: 'montagem.voz', fase: 'fim', numeros: { versao: 'v24' }, achado: 'voz da V24 limpa' } }),
    ev(7, 'aviso', 7, { mensagem: 'A V24 não passou na conferência.' }),
  ], {}, traduz);
  const dono = fio.itens.find((i) => i.k === 'dono');
  assert.equal(dono.d.texto, 'volta para a V7');
  const resto = JSON.stringify(fio.itens.filter((i) => i.k !== 'dono')).replace(/"(alvo|chave|versao)":"[^"]*"/g, '');
  assert.ok(!NUM.test(resto), resto.match(NUM)?.input);
  assert.equal(fio.itens.find((i) => i.k === 'editor').d.texto, 'Vou refazer a versão atual sem a versão anterior.');
  const { blocos } = blocosDaMesa(fio.itens.flatMap((i) => (i.k === 'mesa' ? i.linhas : [])));
  for (const b of blocos) assert.ok(!NUM.test(resumoBloco(b, AGORA)));
});

test('os rótulos da equipe não levam número', () => {
  for (const et of ['montagem', 'qa', 'entrega']) for (const f of ['rodando', 'feito', 'erro']) assert.ok(!NUM.test(rotuloEtapa(et, f, { versao: 'v60' }).texto));
  assert.equal(rotuloEtapa('montagem', 'feito', { versao: 'v60' }).texto, 'Nova versão montada');
  assert.equal(rotuloPasso('direcao', 'fim', { versao: 'v60' }).texto, 'Direção da nova versão pronta');
  assert.equal(rotuloFerramenta('propor_ajuste', 'fim', { versao: 'v60' }).texto, 'Ajuste da versão pedido');
});

test('mensagem do motor e a frase do "precisa de você"', () => {
  assert.equal(traduzirMensagem('Montando a V60 de novo, a seu pedido.'), 'Montando a nova versão de novo, a seu pedido.');
  assert.equal(traduzirMensagem('Projeto criado: A VIAGEM V8'), 'Projeto criado: A VIAGEM V8');
  assert.equal(traduzirMensagem('Sem notícia há 14 min'), 'A equipe não dá sinal há 14 min.');
  assert.ok(!NUM.test(fraseDaFalta('Parei antes de gastar mais (3 tentativas): a v12 não coube no tempo (e mais 2 pontos)')));
});

test('"Tentar de novo": o que vai acontecer, sem número nem jargão', async () => {
  const antes = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ sugerida: 0, opcoes: [
    { de: 'montagem', versao: 'v60', titulo: 'Montar de novo a v60', faz: 'Montar de novo a v60 com a mesma direção. Depois o editor confere e entrega sozinho.', refaz: [], custo_usd_est: 0, custo_ate: false, minutos_est: 9, volta: 'ok', botao: 'x', pela_conversa: true },
  ] }), { status: 200 });
  try {
    const r = await acoes.refazerOpcoes('p_x');
    assert.equal(r.dados.opcoes[0].versao, 'v60');                 // o id segue para a chamada de API
    assert.equal(r.dados.opcoes[0].faz, 'O editor monta o filme outra vez com a mesma direção, confere e entrega sozinho.');
    assert.ok(!NUM.test(r.dados.opcoes[0].titulo));
  } finally { globalThis.fetch = antes; }
});

// ---------------- revisão independente de 21/12 ----------------
test('envio fechado sem pedido: precisa do dono, em qualquer idade, e a tela leva ao campo do pedido', () => {
  for (const min of [5, 45, 600]) {
    const p = lendo({ atualizado: ha(min), arquivos: arq(3, 3), jobs: [job('analise', 'feito')], dados: { envio_fechado: true } });
    const e = estadoDoProjeto(p, [], AGORA);
    assert.equal(e.chave, 'precisa');
    assert.equal(e.acao.tipo, 'pedido');
    assert.match(e.recado, /Falta você escrever o pedido/);
    assert.equal(estadoDaTela(p, [], AGORA).tela, 'recebendo');
  }
});

test('parado, analisando e catalogando existem para o site', () => {
  const p = estadoDoProjeto(lendo({ estado: 'parado', atualizado: ha(4000), jobs: [job('montagem', 'cancelado')] }), [], AGORA);
  assert.deepEqual([p.chave, p.frase, p.etapa], ['parou', 'Edição parada a pedido', 3]);
  const resumo = (estado) => estadoDoProjeto({ id: 'p', estado, atualizado: ha(3), arquivos: 3 }, [], AGORA);
  assert.equal(resumo('parado').chave, 'parou');
  assert.deepEqual([resumo('analisando').chave, resumo('analisando').etapa], ['editando', 1]);
  assert.deepEqual([resumo('catalogando').chave, resumo('catalogando').etapa], ['editando', 2]);
  assert.equal(estadoDoProjeto(lendo({ estado: 'recebendo', jobs: [] }), [], AGORA).chave, 'parou');      // fechado, com pedido e nada andando
});

test('só na fila não é "montando" nem parada; entre um passo e outro não pisca', () => {
  const p = lendo({ estado: 'montando', atualizado: ha(5), jobs: [job('montagem', 'pendente')] });
  const e = estadoDoProjeto(p, [], AGORA);
  assert.deepEqual([e.chave, e.selo, e.vivo], ['espera', 'NA FILA', false]);
  assert.match(e.recado, /quando o outro filme terminar/);
  assert.equal(estadoDaTela(p, [], AGORA).tela, 'esperando');
  assert.match(estadoDoProjeto({ ...p, atualizado: ha(300) }, [], AGORA).recado, /Na fila há 5 h e ainda não andou/);
  assert.equal(estadoDoProjeto({ ...p, atualizado: ha(0.3) }, [], AGORA).chave, 'editando');
  assert.equal(estadoDoProjeto({ ...p, jobs: [job('montagem', 'pendente'), job('portao', 'rodando')] }, [], AGORA).chave, 'editando');
});

test('conversar num projeto parado não o faz parecer editando', () => {
  const p = lendo({ estado: 'montando', atualizado: ha(300), jobs: [] });
  assert.equal(estadoDoProjeto(p, [ev(1, 'etapa_progresso', 300, { etapa: 'montagem' }), ev(2, 'fala_dono', 1), ev(3, 'turno_fim', 1)], AGORA).chave, 'parou');
  assert.match(caminhoDoFio('p_x'), /&sem=fala_dono,.*turno_fim.*passo/);
});

test('na lista, o erro que vale é o último do fio (sem crédito), não a falha antiga da montagem', () => {
  const sse = [ev(1, 'etapa_erro', 900, { etapa: 'montagem', mensagem: 'OOM' }), ev(2, 'etapa_erro', 5, { etapa: 'direcao', mensagem: 'HTTP 402 payment required' }), ev(3, 'estado', 5, { estado: 'erro' }), ev(4, 'fala_dono', 1)]
    .map((e) => `id: ${e.id}\nevent: ${e.tipo}\ndata: ${JSON.stringify(e)}\n`).join('\n') + '\n: ping\n\ndata: quebrado\n';
  const evs = resumoDoFio(sse);
  assert.deepEqual(evs.map((e) => e.id), [2, 3]);
  const e = estadoDoProjeto(lendo({ estado: 'erro', jobs: [job('direcao', 'falhou', { erro: 'HTTP 402' }), job('montagem', 'falhou', { erro: 'OOM' })] }), evs, AGORA);
  assert.equal(e.acao.tipo, 'ver-falta');
  assert.match(e.frase, /na direção · sem crédito/);
  assert.equal(estadoDoProjeto({ id: 'p', estado: 'erro', atualizado: ha(5), arquivos: 3 }, [], AGORA).frase, 'Parou');    // sem saber onde, não chuta
});

test('entregue sem detalhe não cobra aprovação; com `aprovado` no resumo, diz a verdade', () => {
  const p = { id: 'p', nome: 'x', estado: 'entregue', atualizado: ha(5), arquivos: 3 };
  const e = estadoDoProjeto(p, [], AGORA);
  assert.deepEqual([e.incerto, e.acao, e.selo], [true, null, 'PRONTO']);
  assert.equal(estadoDoProjeto({ ...p, aprovado: true }, [], AGORA).chave, 'aprovado');
  assert.equal(estadoDoProjeto({ ...p, aprovado: false }, [], AGORA).acao.tipo, 'aprovar');
});

test('cada grupo tem a sua cota, e um projeto lento não prende a lista', async () => {
  const l = (n, estado) => Array.from({ length: n }, (_, i) => ({ id: `${estado}${i}`, estado }));
  const ids = quemAbrir([...l(30, 'erro'), ...l(30, 'entregue'), ...l(3, 'esperando'), ...l(2, 'recebendo')]);
  assert.equal(ids.filter((x) => x.startsWith('entregue')).length, 24);
  assert.equal(ids.filter((x) => x.startsWith('erro')).length, 24);
  assert.ok(!ids.some((x) => x.startsWith('esperando')));
  let juntos = 0, pico = 0;
  const t0 = Date.now();
  const r = await noPrazo(['a', 'lento', 'ruim', 'b', 'c'], async (x) => {
    pico = Math.max(pico, ++juntos);
    try { if (x === 'ruim') throw new Error('x'); await new Promise((ok) => { const t = setTimeout(ok, x === 'lento' ? 3000 : 5); t.unref?.(); }); return x; } finally { juntos -= 1; }
  }, { juntos: 2, prazoMs: 150 });
  assert.deepEqual([...r.keys()].sort(), ['a', 'b', 'c']);
  assert.ok(pico <= 2 && Date.now() - t0 < 1000);
});

test('série: "Filme 2 de 4", e a espera não é parada, não pede nada e não acende o NO AR', () => {
  const serie = { id: 's1', n: 2, de: 4, titulo: 'Açougue', foco: 'cortes', espera: { filme: 1, projeto: 'p_1', estado: 'montando', frase: 'Esperando o filme 1 ficar pronto.' } };
  assert.equal(filmeDaSerie(serie), 'Filme 2 de 4');
  assert.equal(filmeDaSerie(undefined), '');
  for (const p of [{ id: 'p', nome: 'x', estado: 'esperando', atualizado: ha(9000), arquivos: 5, serie }, lendo({ estado: 'esperando', atualizado: ha(9000), jobs: [], serie })]) {
    const e = estadoDoProjeto(p, [], AGORA);
    assert.deepEqual([e.chave, e.selo, e.frase, e.acao, e.vivo], ['espera', 'ESPERANDO', 'Esperando o filme 1 ficar pronto', null, false]);
    assert.equal(e.recado, 'Esperando o filme 1 ficar pronto. Ele começa sozinho.');
    assert.equal(estadoDaTela(p, [], AGORA).tela, 'esperando');
  }
  const parou = { ...serie, espera: { ...serie.espera, estado: 'erro', frase: 'Esperando o filme 1 ficar pronto: ele parou e precisa de você («Padaria»).' } };
  const e = estadoDoProjeto({ id: 'p', estado: 'esperando', arquivos: 5, serie: parou }, [], AGORA);
  assert.equal(e.frase, 'Esperando o filme 1 ficar pronto');
  assert.equal(e.recado, 'Esperando o filme 1 ficar pronto: ele parou e precisa de você («Padaria»).');
  assert.equal(restoDoRecado(e), 'Ele parou e precisa de você («Padaria»).');
  // sem o campo, nada muda
  assert.equal(estadoDoProjeto({ id: 'p', estado: 'esperando', arquivos: 5 }, [], AGORA).frase, 'Esperando a vez de começar');
});
