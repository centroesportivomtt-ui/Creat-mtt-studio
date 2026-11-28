// Teste de unidade do fatiador e da retomada do envio direto ao R2 (28/11). Roda sem navegador:
//   node --test scripts/teste-envio-r2.mjs   (Node 22.18+ lê o .ts direto)
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  fatiar, parteValida, enviarParaR2, Medidor, EnvioDiretoIndisponivel, EnvioPausado, EnvioFalhou,
} from '../lib/envioR2.ts';

const MiB = 1024 * 1024;
const arq = (tam, nome = 'a.mov') => ({ name: nome, size: tam, type: 'video/quicktime', lastModified: 1, slice: (a, b) => ({ a, b, size: b - a }) });
const memoria = () => { const m = new Map(); return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k), m }; };
const resp = (corpo, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });
const semEspera = () => Promise.resolve();

test('fatiar: cobre o arquivo sem buraco e a última parte leva o resto', () => {
  const f = fatiar(10 * 64 * MiB + 5, 64 * MiB);
  assert.equal(f.length, 11);
  assert.equal(f[0].inicio, 0);
  for (let i = 1; i < f.length; i++) assert.equal(f[i].inicio, f[i - 1].fim);
  assert.equal(f.at(-1).fim, 10 * 64 * MiB + 5);
  assert.deepEqual(f.map((x) => x.n), Array.from({ length: 11 }, (_, i) => i + 1));
  assert.deepEqual(fatiar(0, 64 * MiB), []);
});

test('parteValida: múltiplo de 1 MiB e no máximo 9000 partes', () => {
  assert.ok(parteValida(64 * MiB, 10 * 1024 * MiB));
  assert.ok(!parteValida(64 * MiB + 1, 10 * 1024 * MiB));
  assert.ok(!parteValida(MiB, 10 * 1024 * MiB)); // 10240 partes
  assert.ok(parteValida(100 * MiB, 3 * MiB)); // arquivo menor que a parte
});

test('Medidor: velocidade e tempo restante', () => {
  const m = new Medidor();
  m.amostrar(0, 0); m.amostrar(1000, 50 * MiB);
  assert.equal(m.velocidade(), 50 * MiB);
  assert.equal(m.restante(100 * MiB, 50 * MiB), 1);
});

// servidor falso: guarda as partes "no R2" e responde ao contrato
function servidor({ parte = 64 * MiB, paralelas = 6, urlsIniciais = null, falhaIniciar = null } = {}) {
  const s = { chamadas: [], etags: new Map(), concluido: null, expiradas: new Set(), url: (n) => `https://r2/x?n=${n}&v=${s.v}`, v: 1 };
  s.fetcher = async (url, init = {}) => {
    const metodo = init.method ?? 'GET';
    const rota = String(url).replace(/^.*\/envio/, '');
    s.chamadas.push(`${metodo} ${rota}`);
    if (rota === '/iniciar') {
      if (falhaIniciar === 'rede') throw new TypeError('fetch failed');
      if (falhaIniciar === 'desligado') return resp({ ligado: false }, 200);
      if (falhaIniciar) return resp({ detail: 'sem R2' }, falhaIniciar);
      const { tamanho } = JSON.parse(init.body);
      const n = Math.ceil(tamanho / parte);
      return resp({ arquivo_id: 'a1', chave: 'c', upload_id: 'u1', parte_bytes: parte, paralelas, partes: (urlsIniciais ?? Array.from({ length: n }, (_, i) => i + 1)).map((i) => ({ n: i, url: s.url(i) })) }, 201);
    }
    if (rota === '/a1' && metodo === 'GET') return resp({ estado: 'enviando', parte_bytes: parte, enviadas: [...s.etags].map(([n, etag]) => ({ n, etag, tamanho: parte })) });
    if (rota === '/a1/partes') { const { de, ate } = JSON.parse(init.body); s.v++; s.expiradas.clear(); return resp({ partes: Array.from({ length: ate - de + 1 }, (_, i) => ({ n: de + i, url: s.url(de + i) })) }); }
    if (rota === '/a1/concluir') { s.concluido = JSON.parse(init.body).partes; return resp({ arquivo_id: 'a1' }, 202); }
    return resp({}, 404);
  };
  return s;
}

test('envia todas as partes, no máximo 6 em paralelo, e conclui com os ETags em ordem', async () => {
  const s = servidor();
  let ativas = 0, pico = 0;
  const put = async (url) => {
    ativas++; pico = Math.max(pico, ativas);
    await new Promise((r) => setTimeout(r, 5));
    ativas--;
    const n = Number(new URL(url).searchParams.get('n'));
    s.etags.set(n, `"e${n}"`);
    return { status: 200, etag: `"e${n}"` };
  };
  const arm = memoria();
  const prog = [];
  const r = await enviarParaR2(arq(20 * 64 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put, armazem: arm, espera: semEspera, aoProgredir: (e) => prog.push(e) });
  assert.equal(r.arquivoId, 'a1');
  assert.equal(pico, 6);
  assert.equal(s.concluido.length, 20);
  assert.deepEqual(s.concluido.map((p) => p.n), Array.from({ length: 20 }, (_, i) => i + 1));
  assert.equal(s.concluido[3].etag, '"e4"');
  assert.equal(prog.at(-1), 20 * 64 * MiB);
  assert.equal(arm.m.size, 0, 'esquece o envio guardado ao concluir');
});

test('repete a parte que falha com recuo e reassina a URL vencida (403)', async () => {
  const s = servidor({ paralelas: 2 });
  const tentativas = new Map();
  const esperas = [];
  const put = async (url) => {
    const n = Number(new URL(url).searchParams.get('n'));
    const v = Number(new URL(url).searchParams.get('v'));
    tentativas.set(n, (tentativas.get(n) ?? 0) + 1);
    if (n === 2 && v === 1) return { status: 403, etag: null }; // URL vencida
    if (n === 3 && tentativas.get(3) < 3) throw new Error('rede');
    s.etags.set(n, `"e${n}"`);
    return { status: 200, etag: `"e${n}"` };
  };
  await enviarParaR2(arq(3 * 64 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put, armazem: memoria(), espera: async (ms) => { esperas.push(ms); } });
  assert.equal(tentativas.get(3), 3);
  assert.equal(tentativas.get(2), 2);
  assert.ok(s.chamadas.includes('POST /a1/partes'), 'reassinou');
  assert.ok(esperas.length >= 3 && esperas.every((e) => e >= 0));
  assert.equal(s.concluido.length, 3);
});

test('retoma: pergunta ao servidor quais partes subiram e só envia o resto', async () => {
  const s = servidor({ paralelas: 2 });
  const arm = memoria();
  const a = arq(4 * 64 * MiB);
  const ctl = new AbortController();
  let enviadas = 0;
  const put1 = async (url) => {
    const n = Number(new URL(url).searchParams.get('n'));
    if (n >= 3) { ctl.abort(); throw new EnvioPausado('x'); }
    s.etags.set(n, `"e${n}"`); enviadas++;
    return { status: 200, etag: `"e${n}"` };
  };
  await assert.rejects(enviarParaR2(a, { projeto: 'p_abcd', fetcher: s.fetcher, put: put1, armazem: arm, espera: semEspera, sinal: ctl.signal }), EnvioPausado);
  assert.equal(arm.m.size, 1, 'guardou o envio para retomar');
  s.chamadas.length = 0;
  const feitas = [];
  let retomado = -1;
  const put2 = async (url) => { const n = Number(new URL(url).searchParams.get('n')); feitas.push(n); s.etags.set(n, `"e${n}"`); return { status: 200, etag: `"e${n}"` }; };
  await enviarParaR2(a, { projeto: 'p_abcd', fetcher: s.fetcher, put: put2, armazem: arm, espera: semEspera, aoIniciar: (i) => { retomado = i.retomadoDe; } });
  assert.ok(!s.chamadas.includes('POST /iniciar'), 'não iniciou outro multipart');
  assert.deepEqual(feitas.sort(), [3, 4]);
  assert.equal(retomado, 2 * 64 * MiB);
  assert.equal(s.concluido.length, 4);
});

test('iniciar com 503 ou rede caída: avisa para cair no tus', async () => {
  for (const f of [503, 404, 'rede']) {
    const s = servidor({ falhaIniciar: f });
    await assert.rejects(enviarParaR2(arq(100 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put: async () => ({ status: 200, etag: 'x' }), armazem: memoria(), espera: semEspera }), EnvioDiretoIndisponivel);
  }
});

test('sessão expirada (401) não cai no tus: falha com mensagem', async () => {
  const s = servidor({ falhaIniciar: 401 });
  await assert.rejects(enviarParaR2(arq(100 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, armazem: memoria(), espera: semEspera }), (e) => e instanceof EnvioFalhou && e.status === 401);
});

test('sem ETag legível no PUT, busca no servidor antes de concluir', async () => {
  const s = servidor();
  const put = async (url) => { const n = Number(new URL(url).searchParams.get('n')); s.etags.set(n, `"e${n}"`); return { status: 200, etag: null }; };
  await enviarParaR2(arq(2 * 64 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put, armazem: memoria(), espera: semEspera });
  assert.deepEqual(s.concluido, [{ n: 1, etag: '"e1"' }, { n: 2, etag: '"e2"' }]);
});

test('falha definitiva depois de esgotar os recuos', async () => {
  const s = servidor();
  await assert.rejects(
    enviarParaR2(arq(64 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put: async () => ({ status: 500, etag: null }), armazem: memoria(), espera: semEspera, recuos: [0, 0] }),
    EnvioFalhou,
  );
  assert.equal(s.concluido, null);
});

test('servidor sem R2 responde 200 com ligado:false e cai no envio antigo (sem erro de rede no console)', async () => {
  const s = servidor({ falhaIniciar: 'desligado' });
  await assert.rejects(enviarParaR2(arq(100 * MiB), { projeto: 'p_abcd', fetcher: s.fetcher, put: async () => ({ status: 200, etag: 'x' }), armazem: memoria(), espera: semEspera }), EnvioDiretoIndisponivel);
});
