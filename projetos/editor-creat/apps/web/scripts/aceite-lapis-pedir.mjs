#!/usr/bin/env node
// Aceite de FILMES, PEDIR, EDITANDO e PARADA nas telas do lápis (?tela=lapis), no celular emulado, com o motor falso.
//   node scripts/aceite-lapis-pedir.mjs [--manter] [--sem-build] [--so=filmes,pedir,editando,parada,medidas]
//   (ACEITE_DIR = pasta de trabalho; ACEITE_PORTA_WEB, ACEITE_PORTA_MOTOR; --manter deixa a cópia compilada para o --sem-build)
// Copia o site para a pasta de trabalho, compila, sobe e percorre como o dono: escolhe vídeos de verdade no seletor, fala, perde a
// internet, recarrega, começa. Os prints ficam em .verificacao/lapis-pedir/.
import { spawn, spawnSync } from 'node:child_process';
import { randomBytes, scryptSync } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SEM_BUILD = process.argv.includes('--sem-build');
const MANTER = SEM_BUILD || process.argv.includes('--manter');
const SO = process.argv.find((a) => a.startsWith('--so='))?.slice(5).split(',');
const roda = (n) => !SO || SO.includes(n);
const DIR = process.env.ACEITE_DIR || path.join(process.env.TMPDIR || '/tmp', `lapis-pedir-${process.pid}`);
const SITE = path.join(DIR, 'site'), DADOS = path.join(DIR, 'dados');
const PRINTS = path.join(WEB, '.verificacao', 'lapis-pedir');
const PW = Number(process.env.ACEITE_PORTA_WEB || 3072), PM = Number(process.env.ACEITE_PORTA_MOTOR || 8872);
const B = `http://127.0.0.1:${PW}`, M = `http://127.0.0.1:${PM}`;
const SENHA = `t-${randomBytes(6).toString('hex')}`, TOKEN = randomBytes(18).toString('base64url'), sal = randomBytes(16);
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
let falhas = 0;
const ok = (nome, passou, d = '') => { if (!passou) falhas++; console.log(`${passou ? 'ok   ' : 'FALHA'} ${nome}${d !== '' ? ` — ${d}` : ''}`); };

for (const u of [B, M]) if (await fetch(u).then(() => true, () => false)) { console.log(`${u} já está em uso: escolha outra com ACEITE_PORTA_WEB ou ACEITE_PORTA_MOTOR`); process.exit(1); }
const filhos = [];
const fim = () => { for (const p of filhos) { try { process.kill(-p.pid, 'SIGTERM'); } catch { /* já saiu */ } } fs.rmSync(DADOS, { recursive: true, force: true }); if (!MANTER) fs.rmSync(DIR, { recursive: true, force: true }); };
for (const s of ['SIGINT', 'SIGTERM']) process.once(s, () => { fim(); process.exit(130); });
if (!SEM_BUILD) {
  fs.mkdirSync(DIR, { recursive: true });
  fs.cpSync(WEB, SITE, { recursive: true, filter: (f) => !/\/(node_modules|\.next|\.verificacao)(\/|$)/.test(f.slice(WEB.length)) });
  if (!fs.existsSync(path.join(SITE, 'node_modules'))) fs.symlinkSync(path.join(WEB, 'node_modules'), path.join(SITE, 'node_modules'));
}
const env = { ...process.env, NEXT_TELEMETRY_DISABLED: '1', EDITOR_DADOS: DADOS, MOTOR_URL: M, MOTOR_TOKEN: TOKEN, MOTOR_FALSO_PORTA: String(PM), MOTOR_FALSO_PASSO_MS: '450', EDITOR_ENVIO_PARTE_MB: '5',
  EDITOR_SENHA_HASH: ['scrypt', 32768, 8, 1, sal.toString('base64'), scryptSync(SENHA, sal, 32, { N: 32768, r: 8, p: 1, maxmem: 64 << 20 }).toString('base64')].join(':'), EDITOR_SEGREDO_SESSAO: randomBytes(32).toString('base64url') };
const next = 'node_modules/next/dist/bin/next';
const comp = SEM_BUILD ? { status: 0, stdout: '', stderr: '' } : spawnSync('nice', ['-n', '5', 'node', next, 'build'], { cwd: SITE, env, encoding: 'utf8' });
if (comp.status !== 0) { console.log((comp.stdout + comp.stderr).slice(-3000)); fim(); process.exit(1); }
fs.rmSync(DADOS, { recursive: true, force: true });          // o --sem-build pode achar os dados de outro aceite na mesma pasta
fs.mkdirSync(DADOS, { recursive: true });
const sobe = (nome, a) => { const l = fs.openSync(path.join(DIR, `${nome}.log`), 'w'); filhos.push(spawn('node', a, { cwd: SITE, env, stdio: ['ignore', l, l], detached: true })); };
sobe('motor', ['scripts/motor-falso.mjs']); sobe('web', [next, 'start', '-p', String(PW), '-H', '127.0.0.1']);
for (const u of [`${M}/v1/saude`, `${B}/entrar`]) for (let i = 0; i < 200; i++) { if (await fetch(u).then((r) => r.status < 500, () => false)) break; await dormir(250); }

// três vídeos de verdade (H.264) e um arquivo que diz ser vídeo e não abre
const MAT = path.join(DADOS, 'material');
fs.mkdirSync(MAT, { recursive: true });
const cria = (nome, seg, mb, cor) => {
  const f = path.join(MAT, nome);
  spawnSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', `testsrc2=size=540x960:rate=30:duration=${seg}`, '-vf', `drawbox=c=${cor}@0.5:t=fill`, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', f]);
  const falta = mb * 1024 * 1024 - fs.statSync(f).size;
  if (falta > 8) { const b = Buffer.alloc(falta); b.writeUInt32BE(falta, 0); b.write('free', 4); fs.appendFileSync(f, b); }    // caixa «free»: pesa sem mudar o vídeo
  return f;
};
const V1 = cria('VID_0512.mp4', 23, 6, 'orange'), V2 = cria('VID_0530.mp4', 12, 4, 'blue'), V3 = cria('VID_0541.mp4', 9, 2, 'green');
const RUIM = path.join(MAT, 'VID_estranho.mov'); fs.writeFileSync(RUIM, randomBytes(200_000));
const LOGO = path.join(MAT, 'logo.png'); spawnSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=800x800', '-frames:v', '1', LOGO]);

fs.rmSync(PRINTS, { recursive: true, force: true });
fs.mkdirSync(PRINTS, { recursive: true });
const chrome = ['/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find((f) => fs.existsSync(f));
const nav = await chromium.launch({ ...(chrome ? { executablePath: chrome } : {}), args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
const motor = async (rota, corpo) => (await fetch(`${M}/v1/${rota}`, { headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, ...(corpo === undefined ? {} : { method: 'POST', body: JSON.stringify(corpo) }) })).json();
const criar = async (nome, extra = {}) => (await motor('projetos', { nome, nome_auto: true, ...extra })).id;
const cena = (projeto, cenario, extra = {}) => motor('_falso/cenario', { projeto, cenario, ...extra });
const segura = (ligado) => motor('_falso/segurar', { ligado });      // a edição começa e espera na porta da primeira etapa
const conta = async (pid) => (await motor(`_falso/contagem${pid ? `?projeto=${pid}` : ''}`)).total;
async function abrir(op = {}) {
  const c = await nav.newContext({ viewport: { width: 390, height: 664 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'pt-BR', timezoneId: 'America/Bahia', colorScheme: 'light', ...op });
  await c.grantPermissions(['microphone'], { origin: B });
  await c.addCookies([{ name: 'ec_tela2', value: 'lapis', url: B }]);
  const p = await c.newPage();
  p.erros = [];
  p.on('console', (m) => m.type() === 'error' && p.erros.push(m.text()));
  p.on('pageerror', (e) => p.erros.push(String(e)));
  p.on('response', (r) => r.status() >= 400 && p.erros.push(`${r.status()} ${r.url()}`));
  p.on('dialog', (d) => d.accept());
  p.setDefaultTimeout(9000);
  await p.goto(`${B}/projetos`);
  await p.fill('input[name=usuario]', 'Marcos Creat'); await p.fill('input[name=senha]', SENHA); await p.click('main button[type=submit]');
  await p.waitForURL((u) => u.pathname !== '/entrar');
  return p;
}
const T = (n) => `[data-teste=${n}]`;
const rota = (p) => p.url().replace(B, '');
const foto = (p, n) => p.screenshot({ path: `${PRINTS}/${n}.png` });
const vira = (p, fn, arg, ms = 9000) => p.waitForFunction(fn, arg, { timeout: ms, polling: 80 }).then(() => true, () => false);
const some = (p, t) => p.waitForSelector(T(t), { state: 'detached', timeout: 4000 }).then(() => true, () => false);
const vem = (p, t, ms = 6000) => p.waitForSelector(T(t), { timeout: ms }).then(() => true, () => false);
async function rede(p, kbps) {         // só a subida fica lenta; null solta
  const c = p.cdp ??= await p.context().newCDPSession(p);
  await c.send('Network.enable');
  await c.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: kbps ? kbps * 1024 : -1 });
}
async function escolher(p, alvo, arquivos) {
  const [f] = await Promise.all([p.waitForEvent('filechooser'), p.tap(T(alvo))]);
  await f.setFiles(arquivos);
}
const pedirCom = async (p, arquivos) => {          // de Filmes até Pedir, com os vídeos escolhidos e o endereço já do projeto
  await p.goto(`${B}/projetos`);
  await escolher(p, 'novo-filme', arquivos);
  await p.waitForURL(/\/projetos\/p_/, { timeout: 12000 });
  return p.url().split('/').pop().split('?')[0];
};
const texto = (p, t) => p.locator(T(t)).innerText();
const falar = async (p, ms = 1400) => { await p.tap('.lp-mic'); await p.waitForSelector('.lp-mic[aria-pressed=true]'); await dormir(ms); };
const PROIBIDO = /\bv\d+\b|\bEDL\b|\bQA\b|\brender\b|\bmotor\b|\bAPI\b|Radar|Faísca|Órbita|Lupa|Trilho|Nimbus/i;
const FALA = 'Corta o silêncio do começo e abre com a minha fala mais forte.';

/** medida, contraste, alvo de toque e âmbar da tela (ou da folha aberta) */
const medir = (p) => p.evaluate(() => {
  const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const cor = (s) => { const n = (s.match(/[\d.]+/g) ?? []).map(Number); return n.length === 4 && n[3] < 0.5 ? null : n.slice(0, 3); };
  const fundo = (e) => { for (let x = e; x; x = x.parentElement) { const c = cor(getComputedStyle(x).backgroundColor); if (c) return c; } return [255, 255, 255]; };
  const raiz = document.querySelector('.lp-folha') ?? document.querySelector('.lp-app');
  const ve = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden'; };
  const alvo = [...raiz.querySelectorAll('button,a,textarea,input,label.lp-escolher')].filter((e) => !e.closest('.lp-escolher') || e.matches('.lp-escolher')).filter(ve)
    .filter((e) => { const r = e.getBoundingClientRect(); return r.width < 43.9 || r.height < 43.9; }).map((e) => `${e.textContent || e.ariaLabel} ${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`);
  const ruins = [], pequenos = [], cortados = [];
  for (const e of raiz.querySelectorAll('*')) {
    if (!ve(e) || e.closest('svg,:disabled,.so-leitor,.lp-video:not(.lp-video--mais),.lp-capa__foto:has(img),[data-sumiu]') || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const s = getComputedStyle(e), a = lum(cor(s.color)), b = lum(fundo(e)), c = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), t = parseFloat(s.fontSize);
    if (c < (t >= 24 || (t >= 18.66 && s.fontWeight >= 700) ? 3 : 4.5)) ruins.push(`${e.textContent.slice(0, 20)} ${c.toFixed(1)}`);
    if (t < 15) pequenos.push(`${e.textContent.slice(0, 20)} ${t}`);
  }
  const col = document.querySelector('.lp-coluna').getBoundingClientRect();
  for (const e of raiz.querySelectorAll('.lp-botao, .lp-mic, .lp-linha')) { const r = e.getBoundingClientRect(); if (ve(e) && !e.closest('.lp-rolo,.lp-folha__dentro') && (r.bottom > innerHeight + 1 || r.right > col.right + 1)) cortados.push(e.textContent.slice(0, 20)); }
  return { lateral: document.documentElement.scrollWidth > innerWidth || [...document.querySelectorAll('.lp-rolo,.lp-folha__dentro')].some((x) => x.scrollWidth > x.clientWidth + 1), alvo, ruins, pequenos, cortados, vez: [...raiz.querySelectorAll('.lp-botao--vez')].filter(ve).length, dito: raiz.innerText };
});
async function confere(p, nome, vez = 1) {
  const x = await medir(p);
  const ruim = PROIBIDO.exec(x.dito)?.[0];
  ok(`${nome}: medida, contraste, alvos, uma âmbar e sem jargão`, !x.lateral && !x.alvo.length && !x.ruins.length && !x.pequenos.length && !x.cortados.length && x.vez <= vez && !ruim,
    x.lateral || x.alvo.length || x.ruins.length || x.pequenos.length || x.cortados.length || x.vez > vez || ruim ? JSON.stringify({ lateral: x.lateral, alvo: x.alvo, ruins: x.ruins, pequenos: x.pequenos, cortados: x.cortados, vez: x.vez, ruim }) : '');
}
const limpo = (p, nome, tolera) => { const l = p.erros.filter((e) => !tolera?.test(e)); ok(`${nome}: console e rede limpos`, l.length === 0, l.slice(0, 3).join(' | ')); p.erros.length = 0; };

try {
  // ---------- FILMES ----------
  if (roda('filmes')) {
    let p = await abrir();
    await p.goto(`${B}/projetos`);
    ok('casa limpa: o convite, os três passos e só o âmbar', /^manda o vídeo que\s+eu edito$/i.test((await p.innerText('.lp-filmes h1')).trim()) && (await p.locator('.lp-vazia li').count()) === 3
      && (await p.innerText('[data-teste=novo-filme]')).trim() === 'Escolher os vídeos' && (await p.locator('.lp-capa').count()) === 0 && (await medir(p)).vez === 1);
    await dormir(1300);
    await foto(p, 'filmes-vazio');
    // guardar: o filme sai da lista, aparece em Filmes guardados e volta
    const g = await criar('Vai para a gaveta'); await cena(g, 'lapis_aprovado');
    await motor(`projetos/${g}/guardar`, { guardado: true });
    await p.goto(`${B}/projetos`);
    ok('filme guardado não está na lista', (await p.locator('.lp-capa').count()) === 0 && (await p.locator('.lp-vazia').count()) === 1);
    await p.click('[data-teste=ajustes]'); await p.getByRole('button', { name: 'Filmes guardados' }).click();
    await p.waitForURL(/guardados=1/); await p.waitForSelector('.lp-capa');
    ok('Ajustes leva aos guardados: o filme está lá, sem botão de filme novo', (await p.innerText('.lp-filmes h1')) === 'Filmes guardados' && (await p.locator(`[data-filme=${g}]`).count()) === 1 && (await p.locator('[data-teste=novo-filme]').count()) === 0);
    await confere(p, 'filmes guardados', 0);
    await foto(p, 'filmes-guardados');
    await motor(`projetos/${g}/guardar`, { guardado: false });
    await p.goto(`${B}/projetos`);
    ok('devolvido, volta para a lista', (await p.locator(`[data-filme=${g}]`).count()) === 1);
    await motor(`projetos/${g}/guardar`, { guardado: true });
    const ids = {};
    for (const n of ['Aprovado um', 'Aprovado dois', 'Aprovado três']) { ids[n] = await criar(n); await cena(ids[n], 'lapis_aprovado'); }
    ids.edita = await criar('Editando'); await cena(ids.edita, 'lapis_editando', { etapa: 'montagem' }); await dormir(4500);
    ids.pede = await criar('Falta o pedido');
    ids.precisa = await criar('Precisa de mim'); await cena(ids.precisa, 'lapis_falta');
    ids.pronto = await criar('Pronto'); await cena(ids.pronto, 'lapis_pronto');
    await dormir(1100); await cena(ids.pronto, 'lapis_sem_previsao', { ligado: false });
    await p.goto(`${B}/projetos`);
    const capas = await p.evaluate(() => [...document.querySelectorAll('.lp-capa')].map((c) => [c.dataset.filme, c.dataset.grupo]));
    ok('3 com você, 1 editando e 3 aprovados: título, ordem e a grande é a mais nova', (await p.innerText('.lp-filmes h1')) === 'Tem 3 filmes esperando você' && capas[0][0] === ids.pronto
      && capas.map((c) => c[1]).join() === 'comvoce,comvoce,comvoce,andando,aprovado,aprovado,aprovado', JSON.stringify(capas.map((c) => c[1])));
    await vira(p, () => /Sai às \d/.test(document.querySelector('[data-grupo=andando]')?.innerText ?? ''));
    const anda = await p.innerText('[data-grupo=andando]');
    ok('editando mostra a hora que o motor deu', /Sai às \d{1,2}h\d\d/.test(anda), anda.replace(/\n/g, ' · '));
    await p.waitForFunction(() => [...document.querySelectorAll('.lp-capa img')].slice(0, 3).every((i) => i.complete && i.naturalWidth));
    await foto(p, 'filmes-390x664'); await confere(p, 'Filmes');
    await cena(ids.edita, 'lapis_sem_previsao'); await p.reload();
    ok('sem previsão: nenhuma hora na tela inteira', !/\d{1,2}h\d\d|\d{1,2}:\d\d/.test(await p.innerText('.lp-app')) && /Editando/.test(await p.innerText('[data-grupo=andando]')));
    // rascunho de 2 mudanças num aprovado: sobe para «com você» com o selo
    const alvo = ids['Aprovado um'];
    await p.evaluate(([id]) => localStorage.setItem(`ec-mudar|${id}|v1`, JSON.stringify({ v: 1, base: 'x', agora: { tirar: ['B1.0.0'], trechos: [], textos: {}, musica: null, volume: null, lugar: null, tamanho: null, velocidade: 1.1 }, historia: [], id: null, enviado: null, em: new Date().toISOString() })), [alvo]);
    await p.reload(); await vira(p, () => document.querySelector('.lp-capa__marca[data-lapis]'));
    const mex = await p.evaluate((id) => { const e = document.querySelector(`[data-filme="${id}"]`); return [e.dataset.grupo, e.querySelector('[data-lapis]')?.textContent]; }, alvo);
    ok('2 mudanças guardadas no aparelho: o selo e a vez dele', mex[0] === 'comvoce' && mex[1] === '2 mudanças para refazer' && (await p.innerText('.lp-filmes h1')) === 'Tem 4 filmes esperando você', JSON.stringify(mex));
    await foto(p, 'filmes-mudancas');
    // ficou pronto com a lista aberta
    await cena(ids.edita, 'lapis_editando', { etapa: null });
    for (let i = 0; i < 40 && (await motor(`projetos/${ids.edita}`)).estado !== 'entregue'; i++) await dormir(300);
    await dormir(5200); await p.evaluate(() => window.dispatchEvent(new Event('online')));          // como quem voltou para a página
    ok('ficou pronto com a lista aberta: a faixa avisa', await vira(p, () => /ficou pronto/.test(document.querySelector('.lp-aviso[data-aberta]')?.textContent ?? ''), null, 8000), await p.innerText('.lp-aviso'));
    // o seletor
    const antes = await conta();
    const [f] = await Promise.all([p.waitForEvent('filechooser'), p.tap(T('novo-filme'))]);
    ok('«Novo filme» abre o seletor no mesmo toque, para vários vídeos', f.isMultiple());
    await p.evaluate(() => document.querySelector('[data-teste=novo-filme] input').dispatchEvent(new Event('cancel')));
    ok('desistiu do seletor: a folha pergunta de onde vêm os vídeos', await vem(p, 'folha-origem')); await dormir(400); await foto(p, 'filmes-origem'); await confere(p, 'Folha de onde vêm');
    await p.goBack(); ok('voltar fecha a folha e fica em Filmes', (await some(p, 'folha-origem')) && rota(p) === '/projetos');
    ok('desistir não cria filme', JSON.stringify(await conta()) === JSON.stringify(antes));
    await p.tap(T('novo-filme')).catch(() => {}); await dormir(200);
    await p.evaluate(() => document.querySelector('[data-teste=novo-filme] input').dispatchEvent(new Event('cancel'))); await vem(p, 'folha-origem'); await dormir(400);
    await p.tap(T('origem-link')); await p.waitForURL(/novo/); ok('«Colar um link» abre o pedido já no campo do link', await vem(p, 'link'));
    await dormir(700); ok('e o cursor já está no campo', await p.evaluate(() => document.activeElement?.dataset?.teste === 'link')); await foto(p, 'pedir-link');
    // ajustes
    await p.goto(`${B}/projetos`); await p.tap(T('ajustes')); await vem(p, 'folha-ajustes'); await dormir(450); await foto(p, 'ajustes'); await confere(p, 'Ajustes');
    await p.getByRole('radio', { name: 'Escura' }).tap(); ok('Aparência: escura na hora e guardada', (await p.evaluate(() => [document.documentElement.dataset.tema, localStorage.tema].join())) === 'escuro,escuro');
    await p.getByRole('radio', { name: 'Automática' }).tap();
    await p.getByRole('button', { name: 'Avisos no celular' }).tap(); ok('Avisos no celular abre a folha dele', await vem(p, 'folha-avisos')); await dormir(500); await confere(p, 'Folha dos avisos');
    for (const [nome, rota] of [['Ferramentas', '/ferramentas'], ['Filtros e legendas', '/acervo'], ['Trilhas e efeitos', '/biblioteca'], ['Caderno de regras', '/caderno'], ['Novidades', '/atualizacoes'], ['Clientes e logos', '/clientes'], ['Gastos do mês', '/gastos'], ['Sistema e cérebro', '/sistema']]) {
      await p.goto(`${B}/projetos`); await p.tap(T('ajustes')); await vem(p, 'folha-ajustes'); await dormir(400);
      await p.getByRole('button', { name: nome }).tap(); await dormir(1800); const la = new URL(p.url()).pathname;
      await p.goBack(); await dormir(900);
      ok(`Ajustes: «${nome}» abre e fica; voltar cai em Filmes sem a folha`, la === rota && new URL(p.url()).pathname === '/projetos' && (await p.locator(T('folha-ajustes')).count()) === 0, `${la} · ${new URL(p.url()).pathname}`);
    }
    limpo(p, 'Filmes');
    // servidor lento: a capa tocada responde na hora
    await p.goto(`${B}/projetos`); await p.waitForSelector(`[data-filme="${ids.pronto}"]`); await dormir(500);
    await p.route(new RegExp(`/projetos/${ids.pronto}`), async (r) => { await dormir(2500); await r.continue().catch(() => {}); });
    await p.tap(`[data-filme="${ids.pronto}"]`);
    ok('tocou na capa com o servidor lento: «Abrindo…» nela, e só nela', await vira(p, (id) => document.querySelector(`[data-filme="${id}"] .lp-capa__abrindo`)?.textContent === 'Abrindo…' && document.querySelectorAll('.lp-capa__abrindo').length === 1, ids.pronto, 1200));
    await dormir(400); await foto(p, 'filmes-abrindo');
    ok('e abre o filme', await p.waitForSelector('.lp-app[data-tela=filme]', { timeout: 12000 }).then(() => true, () => false)); await p.unrouteAll();
    await p.goto(`${B}/projetos`); await p.evaluate(() => { sessionStorage.setItem('ec-pedido-lapis-x', '1'); }); await p.tap(T('ajustes')); await vem(p, 'folha-ajustes'); await dormir(400);
    await p.getByRole('button', { name: 'Sair' }).tap(); await p.waitForURL(/entrar/);
    ok('Sair: apaga o que estava guardado e volta para a senha', (await p.evaluate(() => sessionStorage.getItem('ec-pedido-lapis-x') === null && !Object.keys(localStorage).some((k) => k.startsWith('ec-mudar')))) );
    await p.context().close();
  }

  // ---------- PEDIR ----------
  if (roda('pedir')) {
    await motor('_falso/contagem', {});
    let p = await abrir();
    await rede(p, 110);
    await p.goto(`${B}/projetos`);
    await p.evaluate(() => { window.__mesma = true; });
    await escolher(p, 'novo-filme', [V1, V2]);
    await p.waitForURL(/\/projetos\/p_/, { timeout: 12000 });
    const pid = p.url().split('/').pop();
    ok('escolheu 2 vídeos: 1 projeto, e o endereço vira o dele sem recarregar', (await conta()).projetos === 1 && (await p.evaluate(() => window.__mesma === true)), rota(p));
    ok('a fileira mostra os 2 com o tempo de cada um', await vira(p, () => [...document.querySelectorAll('.lp-video__tempo')].map((e) => e.textContent).join() === '0:23,0:12'), (await p.locator('.lp-video__tempo').allInnerTexts()).join());
    ok('«Enviando. Pode ir pedindo.»', /Enviando\. Pode ir pedindo\./.test(await texto(p, 'envio')));
    await foto(p, 'pedir-enviando'); await confere(p, 'Pedir');
    // voltar do celular com vídeo subindo: pergunta antes
    await p.tap('.lp-dito'); await dormir(300); await p.goBack();
    ok('voltar com vídeo subindo: pergunta antes de sair', await vem(p, 'folha-sair')); await dormir(400); await foto(p, 'pedir-sair'); await confere(p, 'Folha de sair');
    await p.getByRole('button', { name: 'Continuar aqui' }).tap(); await some(p, 'folha-sair');
    // falar duas vezes, escrever e falar de novo
    await falar(p); await foto(p, 'pedir-gravando'); ok('gravando: «Pode falar…» e «Toque para terminar»', /Pode falar…/.test(await texto(p, 'dito')) && (await texto(p, 'escrever')) === 'Toque para terminar');
    await p.tap(T('escrever'));
    ok('terminou: a fala vira o pedido', await vira(p, (f) => document.querySelector('[data-teste=dito]').innerText.trim() === `«${f}»`, FALA), await texto(p, 'dito'));
    await falar(p); await p.tap('.lp-mic');
    ok('falou de novo: as duas falas ficam', await vira(p, (f) => document.querySelector('[data-teste=dito]').innerText.trim() === `«${f} ${f}»`, FALA));
    await p.tap(T('escrever')); await p.fill('.lp-dito textarea', 'Quero um vídeo curto.'); await foto(p, 'pedir-escrevendo'); await falar(p); await p.tap('.lp-mic');
    ok('escreveu e voltou a falar: nada se perde', await vira(p, (f) => document.querySelector('[data-teste=dito]').innerText.trim() === `«Quero um vídeo curto. ${f}»`, FALA), await texto(p, 'dito'));
    // tamanho e jeito
    await p.getByRole('button', { name: /Tamanho e jeito/ }).tap(); await vem(p, 'folha-jeito'); await dormir(400); await foto(p, 'pedir-jeito'); await confere(p, 'Folha do jeito');
    await p.getByRole('radio', { name: '30 s' }).tap(); await p.getByRole('radio', { name: 'Animado' }).tap(); await p.getByRole('button', { name: 'Pronto' }).tap(); await some(p, 'folha-jeito');
    ok('o resumo diz o que ele escolheu', /30 s, Animado/.test(await p.innerText('.lp-linhas')));
    // cliente sem logo, e a logo entrando sem sair da tela
    await p.getByRole('button', { name: /Para quem/ }).tap(); await vem(p, 'folha-quem'); await dormir(400); await foto(p, 'pedir-quem'); await confere(p, 'Folha para quem');
    await p.tap('[data-cliente=super-kal]'); await dormir(200);
    ok('cliente sem logo: a folha explica e pede o arquivo', /Sem a logo, o editor para e pede o arquivo/.test(await texto(p, 'folha-quem'))); await foto(p, 'pedir-sem-logo'); await confere(p, 'Folha sem logo');
    await p.tap(T('logo-depois')); await some(p, 'folha-quem');
    ok('deixou para depois: o aviso fica à vista antes de Começar', (await vem(p, 'sem-logo')) && /Super Kal/.test(await p.innerText('.lp-linhas'))); await dormir(300); await foto(p, 'pedir-aviso-logo'); await confere(p, 'Pedir com aviso da logo');
    // cliente novo: nome e logo, e ele passa a existir
    await p.getByRole('button', { name: /Para quem/ }).tap(); await vem(p, 'folha-quem'); await dormir(400); await p.tap(T('cliente-novo')); await p.fill(T('cliente-nome'), 'Padaria Trigal'); await dormir(100); await foto(p, 'pedir-cliente-novo'); await confere(p, 'Folha cliente novo');
    await p.setInputFiles(`${T('mandar-logo')} input`, RUIM); await dormir(300); ok('arquivo que não é logo: diz e não quebra', /não serve como logo/.test(await texto(p, 'logo-erro')));
    await p.setInputFiles(`${T('mandar-logo')} input`, LOGO); await some(p, 'folha-quem');
    const marca = (await motor('marcas')).marcas.find((m) => m.slug === 'padaria-trigal');
    ok('cliente novo funciona: cadastrado com a logo e já escolhido', marca?.logo === true && /Padaria Trigal/.test(await p.innerText('.lp-linhas')) && !(await p.locator(T('sem-logo')).count()));
    // começar com o envio no meio
    const c0 = await conta(pid);
    await p.tap(T('comecar'));
    await vira(p, () => document.querySelector('[data-teste=comecar]').textContent === 'Esperando os vídeos');
    let c1 = await conta(pid);
    ok('Começar com vídeo subindo: grava o pedido e não fecha o envio', c1.pedido === 1 && !c1['fechar-envio'] && /Começa sozinho quando os vídeos chegarem/.test(await texto(p, 'envio')), JSON.stringify([c0, c1]));
    await foto(p, 'pedir-esperando'); await confere(p, 'Pedir esperando');
    await p.tap(T('nao-comecar')); ok('«Não começar ainda» devolve o botão', (await texto(p, 'comecar')) === 'Começar');
    await p.tap(T('comecar')); await dormir(400);
    c1 = await conta(pid); ok('começar de novo sem mudar nada não manda o pedido outra vez', c1.pedido === 1);
    // cai a internet no meio e volta
    await p.context().setOffline(true);
    ok('a internet caiu: a tela diz que continua sozinho', await vira(p, () => /A internet caiu\. Continua sozinho de onde parou\./.test(document.querySelector('[data-teste=envio]').innerText), null, 15000), await texto(p, 'envio')); await foto(p, 'pedir-sem-internet');
    // 23/12: ele foi mexer numa folha enquanto o último vídeo subia. Fechada tarde, a folha cancelava a ida e o Pedir voltava vazio
    await p.context().setOffline(false); await p.getByRole('button', { name: /Para quem/ }).tap(); await vem(p, 'folha-quem'); await rede(p, null);
    await segura(true);
    ok('chegaram: fecha uma vez, começa sozinho e a tela vira Editando', await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 40000 }).then(() => true, () => false));
    c1 = await conta(pid); ok('1 pedido, 1 fechamento', c1.pedido === 1 && c1['fechar-envio'] === 1, JSON.stringify(c1));
    const d = await motor(`projetos/${pid}`);
    ok('os 2 vídeos inteiros, com o tamanho exato', d.arquivos.map((a) => a.bytes).sort().join() === [V1, V2].map((f) => fs.statSync(f).size).sort().join(), d.arquivos.map((a) => a.bytes).join());
    ok('cliente, jeito e formato chegaram no pedido', d.dados.pedido.cliente === 'padaria-trigal' && d.dados.pedido.modo === 'criativo' && d.dados.pedido.respostas.formato === '9:16', JSON.stringify(d.dados.pedido));
    ok('depois de começar, a página é a do projeto e um voltar cai em Filmes', rota(p) === `/projetos/${pid}` && (await p.goBack().then(() => p.waitForURL(`${B}/projetos`)).then(() => true, () => false)), rota(p));
    limpo(p, 'Pedir', /ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|Failed to load resource: net|410/);
    await segura(false);

    // falar e tocar em Começar sem terminar a fala
    let id = await pedirCom(p, [V3]);
    await vira(p, () => /enviado/.test(document.querySelector('[data-teste=envio]').innerText), null, 15000);
    await falar(p); await p.tap(T('comecar'));
    ok('tocou em Começar gravando: primeiro escreve a fala', /Escrevendo o que você falou/.test(await texto(p, 'comecar')));
    await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 15000 });
    ok('a fala inteira foi no pedido', (await motor(`projetos/${id}`)).dados.pedido.texto === FALA && (await conta(id)).pedido === 1);

    // a fala que não consegue virar texto segura o Começar
    id = await pedirCom(p, [V3]);
    await vira(p, () => /enviado/.test(document.querySelector('[data-teste=envio]').innerText), null, 15000);
    await p.route('**/conversa/audio', (r) => r.abort('internetdisconnected'));
    await falar(p); await p.tap(T('comecar'));
    ok('sem internet para a fala: não começa e diz por quê', (await vem(p, 'erro', 12000)) && /guardado/.test(await texto(p, 'erro')) && !(await conta(id)).pedido, await texto(p, 'erro').catch(() => ''));
    await p.tap(T('comecar')); ok('insistiu: a tela lembra da fala guardada', await vem(p, 'ouvir-de-novo')); await foto(p, 'pedir-fala-presa'); await confere(p, 'Pedir com fala presa');
    await p.unroute('**/conversa/audio'); await p.tap(T('ouvir-de-novo'));
    await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 20000 }).catch(() => {});
    ok('a internet voltou: a fala vira texto, entra no pedido e começa', (await motor(`projetos/${id}`)).dados.pedido?.texto === FALA, (await motor(`projetos/${id}`)).dados.pedido?.texto);
    limpo(p, 'Fala presa', /ERR_INTERNET_DISCONNECTED/);

    // recarregar no meio
    await rede(p, 500); id = await pedirCom(p, [V1, V3]);
    await p.tap(T('escrever')); await p.fill('.lp-dito textarea', 'Um filme de madrugada.'); await vira(p, () => document.querySelector('[data-teste=videos] .lp-video__veu') && true); await dormir(5000);
    await p.reload(); await p.waitForSelector(T('dito'));
    ok('recarregou no meio: diz o que não subiu e o pedido continua', (await vira(p, () => /não termin(ou|aram) de subir/.test(document.querySelector('[data-teste=envio]').innerText))) && /Um filme de madrugada\./.test(await texto(p, 'dito')), (await texto(p, 'envio')).replace(/\n/g, ' · '));
    await foto(p, 'pedir-interrompido'); await confere(p, 'Pedir interrompido');
    await rede(p, null); await p.setInputFiles(`${T('de-novo')} input`, [V1, V3]);
    ok('escolheu os mesmos de novo: continua e termina', await vira(p, () => /Vídeos enviados/.test(document.querySelector('[data-teste=envio]').innerText), null, 20000), await texto(p, 'envio'));
    // guardar e sair, voltar e achar tudo
    await p.tap(T('fechar')); await vem(p, 'folha-sair'); await dormir(350); await p.tap(T('guardar-sair')); await p.waitForURL(`${B}/projetos`);
    ok('«Guardar e sair»: o filme fica em Filmes, falta terminar o pedido', /Falta terminar o pedido/.test(await p.innerText(`[data-filme="${id}"]`)));
    await p.evaluate(() => sessionStorage.clear()); await p.goto(`${B}/projetos/${id}`);
    ok('voltou outro dia: vídeos e pedido estão lá', (await vira(p, () => /Um filme de madrugada/.test(document.querySelector('[data-teste=dito]')?.innerText ?? ''))) && (await p.locator('.lp-video:not(.lp-video--mais)').count()) === 2);
    ok('os vídeos já no editor mostram o quadro e o tempo', await vira(p, () => document.querySelectorAll('.lp-video img[data-abriu]').length === 2 && document.querySelectorAll('.lp-video__tempo').length === 2)); await foto(p, 'pedir-reaberto');
    // apagar
    await p.tap(T('fechar')); await vem(p, 'folha-sair'); await dormir(350);
    const alvoAp = await p.locator(T('apagar-pedido')).boundingBox();
    for (let i = 0; i < 2; i++) await p.touchscreen.tap(alvoAp.x + 60, alvoAp.y + 20);
    await dormir(500);
    ok('«Apagar este pedido» pergunta antes, com o que vai embora; toque duplo não apaga', (await p.locator(T('folha-sair')).count()) === 1 ? /Apagar este pedido\?[\s\S]*2 vídeos e o que você pediu saem do editor para sempre\./.test(await texto(p, 'folha-sair')) && !(await conta(id)).apagar : false, await texto(p, 'folha-sair').catch(() => 'a folha fechou'));
    await foto(p, 'pedir-apagar'); await confere(p, 'Folha de apagar');
    await p.getByRole('button', { name: 'Não apagar' }).tap(); await some(p, 'folha-sair');
    await p.tap(T('fechar')); await vem(p, 'folha-sair'); ok('voltou atrás: a folha abre do começo', await p.locator(T('apagar-pedido')).count() === 1 && !(await conta(id)).apagar); await dormir(350);
    await p.tap(T('apagar-pedido')); await dormir(900); await p.tap(T('apagar-mesmo')); await p.waitForURL((u) => u.pathname === '/projetos');
    ok('apagar: some do editor e a faixa confirma', (await vira(p, () => document.querySelector('.lp-aviso')?.textContent === 'Filme apagado')) && (await motor(`projetos/${id}`)).detail !== undefined);

    // o editor recusa apagar com vídeo subindo: nada do que estava no caminho se perde
    await rede(p, 110); id = await pedirCom(p, [V1]); await vira(p, () => /Enviando/.test(document.querySelector('[data-teste=envio]').innerText));
    await p.route('**/apagar', (r) => r.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: 'o editor está lendo um vídeo agora; espere terminar para apagar' }) }));
    await p.tap(T('fechar')); await vem(p, 'folha-sair'); await dormir(350); await p.tap(T('apagar-pedido')); await dormir(900); await p.tap(T('apagar-mesmo'));
    ok('recusou: a folha diz por quê', await vira(p, () => /Não apaguei: o editor está lendo/.test(document.querySelector('[data-teste=folha-sair]')?.innerText ?? '')), await texto(p, 'folha-sair').catch(() => ''));
    await p.unroute('**/apagar'); await p.getByRole('button', { name: 'Não apagar' }).tap(); await some(p, 'folha-sair'); await rede(p, null);
    ok('e o vídeo que subia continua e chega inteiro', await vira(p, () => /Vídeo enviado/.test(document.querySelector('[data-teste=envio]').innerText), null, 25000) && (await motor(`projetos/${id}`)).arquivos[0]?.bytes === fs.statSync(V1).size, await texto(p, 'envio'));
    // sem internet em Começar: o erro some quando ela volta
    await p.context().setOffline(true); await p.tap(T('comecar'));
    const semNet = await vem(p, 'erro'); await p.context().setOffline(false);
    ok('sem internet: diz; ela voltou: o erro sai da tela', semNet && await some(p, 'erro'));
    // só escreveu, saiu pelo voltar do celular: o texto está lá quando ele volta
    await p.goto(`${B}/projetos`); await p.evaluate(() => sessionStorage.clear()); await p.goto(`${B}/projetos/novo`); await vem(p, 'escolher');
    await p.tap(T('escrever')); await p.fill('.lp-dito textarea', 'Quero um filme do forno.'); await dormir(150); await p.goBack(); await p.waitForURL(`${B}/projetos`); await dormir(500); await p.goForward();
    ok('escreveu sem escolher vídeo e voltou: o texto não se perde', await vira(p, () => /Quero um filme do forno\./.test(document.querySelector('[data-teste=dito]')?.innerText ?? '')), await texto(p, 'dito').catch(() => ''));
    await p.tap(T('fechar')); await vem(p, 'folha-sair'); await dormir(350); await p.tap(T('apagar-pedido')); await p.waitForURL(`${B}/projetos`); await p.goto(`${B}/projetos/novo`); await vem(p, 'escolher'); await dormir(300);
    ok('«Sair sem guardar» esquece o texto', !/forno/.test(await texto(p, 'dito')));

    // link, vídeo que o celular não mostra, sem pedido nenhum
    await p.goto(`${B}/projetos/novo`); await vem(p, 'escolher'); await foto(p, 'pedir-vazio'); await confere(p, 'Pedir vazio');
    await p.tap(T('fechar')); await p.waitForURL(`${B}/projetos`); ok('nada escolhido: o X sai sem perguntar', true);
    await p.goto(`${B}/projetos/novo#link`); await vem(p, 'link'); await p.fill(T('link'), 'https://exemplo.com/x'); await p.tap(T('importar')); await vira(p, () => document.querySelector('[data-teste=link-dito]'));
    ok('link que não é do Dropbox nem do Drive: explica', /não é link do Dropbox/i.test(await texto(p, 'link-dito')), await texto(p, 'link-dito'));
    await p.fill(T('link'), 'https://www.dropbox.com/s/abc/pao.mp4?dl=0'); await p.tap(T('importar'));
    ok('link do Dropbox: entra na lista', await vira(p, () => /Vídeo do link|pao\.mp4/.test(document.querySelector('[data-teste=folha-videos] ul')?.innerText ?? ''), null, 9000)); await dormir(300); await foto(p, 'pedir-videos'); await confere(p, 'Folha dos vídeos');
    await p.setInputFiles(`${T('juntar-mais')} input`, RUIM); await some(p, 'folha-videos');
    ok('vídeo que o celular não mostra: fica o nome no lugar', await vira(p, () => /VID_estranho/.test(document.querySelector('[data-teste=videos]').innerText)));
    ok('o endereço vira o do projeto depois que a folha fecha', await p.waitForURL(/\/projetos\/p_/, { timeout: 5000 }).then(() => true, () => false), rota(p));
    id = p.url().split('/').pop(); await dormir(1500);
    await segura(true); await p.tap(T('comecar')); await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 15000 });
    ok('sem falar nada: começa, e Editando não inventa citação', !(await p.locator(T('ouvi')).count()) && (await motor(`projetos/${id}`)).dados.pedido.texto === 'Assista aos vídeos e decida o melhor filme.');
    await segura(false);
    limpo(p, 'Pedir, segunda parte', /409 .*apagar|status of 409|ERR_INTERNET_DISCONNECTED|422 .*importar|status of 422|410/);

    // o editor fora do ar na hora de criar
    await p.route('**/api/motor/v1/projetos', (r) => (r.request().method() === 'POST' ? r.fulfill({ status: 503, body: '{}' }) : r.continue()));
    await p.goto(`${B}/projetos`); await escolher(p, 'novo-filme', [V3]); await p.waitForURL(/novo/);
    ok('editor fora do ar: diz e guarda os vídeos na tela', await vira(p, () => /O editor não respondeu\. Tentando de novo\./.test(document.querySelector('[data-teste=envio]')?.innerText ?? '')));
    await p.unroute('**/api/motor/v1/projetos');
    ok('ele voltou: o envio sai sozinho', (await p.waitForURL(/\/projetos\/p_/, { timeout: 12000 }).then(() => true, () => false)) && (await vira(p, () => /enviado/.test(document.querySelector('[data-teste=envio]').innerText), null, 12000)));
    // toque duplo em Começar
    id = p.url().split('/').pop(); await segura(true);
    await p.evaluate(() => { const b = document.querySelector('[data-teste=comecar]'); b.click(); b.click(); }); await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 15000 });
    const cd = await conta(id); ok('toque duplo em Começar: 1 pedido e 1 fechamento', cd.pedido === 1 && cd['fechar-envio'] === 1, JSON.stringify(cd));
    await segura(false);
    await p.context().close();
  }

  // ---------- EDITANDO ----------
  if (roda('editando')) {
    const push = (perm) => `(() => { const perm = { v: ${JSON.stringify(perm)} }; let sub = null;
      const nova = () => ({ endpoint: 'https://push.exemplo/abc123', options: {}, toJSON: () => ({ keys: { p256dh: 'a'.repeat(87), auth: 'b'.repeat(22) } }), unsubscribe: async () => { sub = null; return true; } });
      class N { static get permission() { return perm.v; } static async requestPermission() { window.__pediu = (window.__pediu ?? 0) + 1; perm.v = 'granted'; return 'granted'; } }
      Object.defineProperty(window, 'Notification', { value: N, configurable: true }); window.PushManager = window.PushManager ?? class {};
      const reg = { active: {}, pushManager: { getSubscription: async () => sub, subscribe: async () => (sub = nova()) } };
      Object.defineProperty(navigator, 'serviceWorker', { value: { register: async () => reg, getRegistration: async () => reg, ready: Promise.resolve(reg) }, configurable: true }); })();`;
    await motor('_falso/avisos', { ligado: true });
    let p = await abrir();
    await p.addInitScript(push('default'));
    const id = await criar('O pão da madrugada');
    await cena(id, 'lapis_editando', { etapa: 'direcao' }); await dormir(2500);
    await p.goto(`${B}/projetos/${id}`); await p.waitForSelector('.lp-app[data-tela=editando]'); await vem(p, 'hora'); await vem(p, 'roteiro');
    const hora = await texto(p, 'hora'), falta = Number(/\d+/.exec(await texto(p, 'falta'))?.[0] ?? 1);
    const dif = await p.evaluate(([h, f]) => { const [a, b] = h.split('h').map(Number), x = new Date(); x.setHours(a, b, 0, 0); return Math.abs((x - Date.now()) / 6e4 - f); }, [hora, falta]);
    ok('hora e minutos combinam (±1)', dif <= 1.1, `${hora}, ${falta} min, diferença ${dif.toFixed(1)}`);
    const passos = () => p.evaluate(() => [...document.querySelectorAll('[data-teste=passos] i')].map((e) => Number(getComputedStyle(e).getPropertyValue('--f')).toFixed(2)));
    ok('filme novo: 4 partes, a primeira feita', (await passos()).length === 4 && (await passos())[0] === '1.00', (await passos()).join());
    ok('frases do passo', /Escolhendo as melhores falas/.test(await p.innerText('.lp-agora')) && /Depois: música e legenda/.test(await p.innerText('.lp-agora')));
    const rot = await motor(`projetos/${id}/roteiro`);
    ok('o roteiro mostra só o que o motor mandou, sem risco antes da escolha', JSON.stringify(await p.locator('.lp-roteiro .lp-riscavel > span:first-child').allInnerTexts()) === JSON.stringify(rot.linhas.map((l) => l.texto)) && (await p.locator('.lp-risco').count()) === 0);
    ok('os quadros do material dele aparecem em cinza', await vira(p, () => { const i = document.querySelector('[data-teste=bruto][data-bruto] img'); return i?.complete && i.naturalWidth > 0; }));
    ok('a citação é o pedido dele', /«Quero um vídeo curto/.test(await texto(p, 'ouvi')));
    await foto(p, 'editando-falas'); await confere(p, 'Editando');
    // a letra do celular 35% maior: o roteiro continua com três linhas, e o resto rola
    const gr = await p.evaluate(() => { const l = [...document.querySelectorAll('.lp-app *')].filter((e) => !e.closest('svg')).map((e) => [e, e.style.fontSize, parseFloat(getComputedStyle(e).fontSize)]); for (const [e, , t] of l) e.style.fontSize = `${t * 1.35}px`;
      const r = document.querySelector('.lp-roteiro').getBoundingClientRect(), x = { linhas: r.height / (19 * 1.35 * 1.26), lateral: document.documentElement.scrollWidth > innerWidth }; window.__volta = () => { for (const [e, s] of l) e.style.fontSize = s; }; return x; });
    await foto(p, 'editando-letra-grande'); await p.evaluate(() => window.__volta());
    ok('letra 35% maior: o roteiro não some', gr.linhas >= 3 && !gr.lateral, JSON.stringify(gr));
    // a escolha chega: risca as que saem e só elas
    const marca = await p.evaluate(() => { window.__mesma = true; return true; });
    await cena(id, 'lapis_editando', { etapa: 'montagem' });
    ok('chegou a escolha: o lápis risca as que ficam de fora, e só elas', marca && (await vira(p, () => document.querySelectorAll('.lp-roteiro__fala[data-fica=false] .lp-risco').length === 3 && document.querySelectorAll('.lp-risco').length === 3, null, 15000)));
    await dormir(700); await foto(p, 'editando-risca'); await confere(p, 'Editando, riscando'); await vira(p, () => /cor, música e legenda/.test(document.querySelector('.lp-agora').innerText)); await vira(p, () => document.querySelectorAll('[data-sumiu]').length === 3); await dormir(900);
    ok('montando: as riscadas somem e o material ganha cor', await p.evaluate(() => [...document.querySelectorAll('[data-fica=false]')].every((e) => e.getBoundingClientRect().height < 2) && !document.querySelector('[data-teste=bruto][data-bruto]')));
    await foto(p, 'editando-montando'); await confere(p, 'Editando, montando');
    // me avise
    await p.tap(T('avisar')); ok('«Me avise»: pede a permissão uma vez e confirma', (await vem(p, 'avisado')) && (await texto(p, 'avisado')) === 'Combinado. Este celular avisa.' && (await p.evaluate(() => window.__pediu)) === 1); await foto(p, 'editando-avisado');
    // sem previsão e sem sinal de barra andando para trás
    await cena(id, 'lapis_sem_previsao'); await vem(p, 'sem-hora'); ok('sem previsão: nenhuma hora na tela', !/\d{1,2}h\d\d|minuto/.test(await p.innerText('.lp-app'))); await dormir(200); await foto(p, 'editando-sem-hora');
    let volta = false, ant = [0, 0, 0, 0]; const olhos = setInterval(async () => { const a = (await passos().catch(() => ant)).map(Number); if (a.length === 4 && a.reduce((x, y) => x + y, 0) < ant.reduce((x, y) => x + y, 0) - 0.001) volta = true; if (a.length === 4) ant = a; }, 120);
    const t0 = Date.now(); await cena(id, 'lapis_editando', { etapa: null });
    await p.waitForSelector('.lp-app[data-tela=filme]', { timeout: 20000 }).catch(() => {}); const chegou = Date.now(); clearInterval(olhos);
    let pronto = chegou; for (const e of [(await motor(`projetos/${id}`))]) pronto = Date.parse(e.atualizado);
    ok('as barras nunca andam para trás', !volta, ant.join());
    ok('ficou pronto com a tela aberta: vira Filme em até 3 s, sem recarregar', (await p.getAttribute('.lp-app', 'data-tela')) === 'filme' && chegou - pronto < 4000 && (await p.evaluate(() => window.__mesma === true)), `${chegou - pronto} ms (hora do motor em segundos), ${chegou - t0} ms ao todo`);
    limpo(p, 'Editando');
    // refazendo com mudanças: 3 partes e o filme de antes
    const v = (await motor(`projetos/${id}`)).versoes.at(-1).id, m = await motor(`projetos/${id}/versoes/${v}/mudar`);
    await cena(id, 'lapis_editando', { etapa: 'montagem' });
    const feita = await motor(`projetos/${id}/versoes/${v}/mudar`, { id: '5b0a8d1e-6c1b-4e0f-9c55-0f6c2a1b7d33', base: m.base, tirar_frases: [m.frases[1].id], velocidade: 1.1 });
    await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 9000 }).catch(() => {});
    ok('refazendo: 3 partes, as mudanças pedidas e o filme de antes', (await vira(p, () => document.querySelectorAll('[data-teste=passos] i').length === 3)) && (await vem(p, 'filme-de-antes')) && (await texto(p, 'ouvi').catch(() => '')).startsWith(feita.itens?.[0] ?? '???'), JSON.stringify([feita.itens, await texto(p, 'ouvi').catch(() => '')]));
    await dormir(1500); await foto(p, 'editando-mudanca'); await confere(p, 'Editando mudança');
    await cena(id, 'lapis_editando', { etapa: null });
    await p.context().close();
    // sem suporte a aviso; vídeo que não abriu
    p = await abrir(); await p.addInitScript(() => { delete window.Notification; delete window.PushManager; });
    const id2 = await criar('Um não abriu'); await cena(id2, 'lapis_editando', { etapa: 'direcao' }); await dormir(2000); await cena(id2, 'lapis_video_falhou');
    await p.goto(`${B}/projetos/${id2}`); await vem(p, 'video-falhou');
    ok('vídeo que não abriu: 1 linha, e a edição segue', /1 vídeo não abriu e ficou de fora\./.test(await texto(p, 'video-falhou')));
    ok('aparelho sem aviso: não há botão, há a frase', (await vem(p, 'sem-aviso')) && !(await p.locator(T('avisar')).count())); await foto(p, 'editando-falhou'); await confere(p, 'Editando com vídeo de fora');
    await cena(id2, 'lapis_editando', { etapa: null });
    await p.context().close();
    // iPhone fora do aplicativo: os 2 passos
    p = await abrir({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1' });
    const id3 = await criar('No iPhone'); await cena(id3, 'lapis_editando', { etapa: 'direcao' }); await dormir(1500);
    await p.goto(`${B}/projetos/${id3}`); await p.tap(T('avisar')); ok('iPhone no navegador: os 2 passos da Tela de Início', (await vem(p, 'passos-iphone')) && (await p.locator(`${T('passos-iphone')} li`).count()) === 2); await dormir(400); await foto(p, 'editando-iphone'); await confere(p, 'Folha do iPhone');
    await cena(id3, 'lapis_editando', { etapa: null });
    await p.context().close();
  }

  // ---------- PARADA ----------
  if (roda('parada')) {
    const p = await abrir();
    const parada = async (nome, cenario, extra) => { const id = await criar(nome); const r = await cena(id, cenario, extra); await p.goto(`${B}/projetos/${id}`); await p.waitForSelector('.lp-app[data-tela=parada]'); await dormir(700); return [id, r]; };
    let [id] = await parada('Conferência segurou', 'lapis_falta');
    ok('a conferência segurou: a pergunta e o sim dela', (await p.innerText('.lp-titulo')) === 'Falta uma decisão sua' && /Uma fala ficou cortada/.test(await texto(p, 'frase')) && (await texto(p, 'sim')) === 'Tire a fala'); await foto(p, 'parada-falta'); await confere(p, 'Parada, falta');
    await p.tap(T('responder')); await vem(p, 'folha-falar'); await dormir(400); await foto(p, 'parada-responder'); await confere(p, 'Folha de responder'); await p.tap('.lp-mic'); await p.waitForSelector('.lp-mic[aria-pressed=true]'); await dormir(1200); await p.tap('.lp-mic');
    ok('responder falando: a fala aparece antes de mandar', await vira(p, (f) => document.querySelector('[data-teste=folha-falar] textarea')?.value === f, FALA)); await p.goBack(); await some(p, 'folha-falar');
    await p.tap(T('sim'));
    ok('tocou no sim: a resposta sai e a tela muda', await vira(p, () => !/Falta uma decisão sua/.test(document.querySelector('.lp-titulo')?.textContent ?? '')), await p.innerText('.lp-titulo')); await dormir(1500);
    const ev = await fetch(`${M}/v1/projetos/${id}/eventos?seguir=false`, { headers: { authorization: `Bearer ${TOKEN}` } }).then((r) => r.text());
    ok('o editor recebeu a resposta dele', /Tire a fala\./.test(ev)); await foto(p, 'parada-respondida');
    [id] = await parada('Tem pergunta', 'lapis_pergunta');
    ok('o editor perguntou: as opções dele, a sugerida em âmbar', (await vira(p, () => document.querySelectorAll('[data-opcao]').length === 2)) && (await p.innerText('.lp-titulo')) === 'O editor tem uma pergunta' && (await p.locator('[data-opcao=forno].lp-botao--vez').count()) === 1); await foto(p, 'parada-pergunta'); await confere(p, 'Parada, pergunta');
    await p.tap('[data-opcao=fala]'); ok('escolheu: a pergunta sai da tela', await vira(p, () => !document.querySelector('[data-opcao=fala]'), null, 12000));
    [id] = await parada('Pede o sim', 'lapis_confirmacao');
    ok('o editor pede o sim: o texto exato e os dois botões', (await vem(p, 'agora-nao')) && /O cliente prefere o começo com o pão|Guardar esta nota/.test(await texto(p, 'frase'))); await foto(p, 'parada-sim'); await confere(p, 'Parada, sim');
    await p.tap(T('agora-nao')); ok('«Agora não» fecha o cartão', await vira(p, () => !document.querySelector('[data-teste=agora-nao]'), null, 12000));
    [id] = await parada('Nenhum abriu', 'lapis_video_falhou', { todos: true });
    ok('nenhum vídeo abriu: mandar de novo ou usar um link', (await p.innerText('.lp-titulo')) === 'Não consegui abrir os vídeos.' && (await vem(p, 'filme-novo'))); await foto(p, 'parada-nenhum'); await confere(p, 'Parada, nenhum abriu');
    // erro na montagem com um filme já pronto
    id = await criar('Parou montando'); await cena(id, 'lapis_pronto'); await cena(id, 'erro_montagem', { nova: true }); await p.goto(`${B}/projetos/${id}`); await p.waitForSelector('.lp-app[data-tela=parada]'); await vem(p, 'tentar');
    ok('a edição parou: a causa sem jargão, tentar de novo e o filme pronto', (await p.innerText('.lp-titulo')) === 'A edição parou' && (await vem(p, 'ver-filme')) && (await vem(p, 'faz')), await texto(p, 'frase')); await dormir(300); await foto(p, 'parada-erro'); await confere(p, 'Parada, erro');
    await p.tap(T('ver-filme')); await p.waitForSelector('.lp-app[data-tela=filme]'); await dormir(300); await p.goBack(); ok('ver o filme pronto e voltar', await p.waitForSelector('.lp-app[data-tela=parada]').then(() => true, () => false));
    await vem(p, 'tentar'); await p.tap(T('tentar')); ok('tentar de novo: volta a editar sozinho', await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 9000 }).then(() => true, () => false));
    // estados que o motor falso não monta: a leitura do projeto volta com outro estado, como o motor de verdade responderia
    const disfarca = async (nome, muda, ops) => {
      const x = await criar(nome); await cena(x, 'lapis_falta'); await p.goto(`${B}/projetos/${x}`); await p.waitForSelector('.lp-app[data-tela=parada]');
      await p.route(`**/api/motor/v1/projetos/${x}`, async (r) => { const j = await (await r.fetch()).json(); delete j.dados.precisa_de_voce; muda(j); await r.fulfill({ json: j }); });
      if (ops) await p.route(`**/api/motor/v1/projetos/${x}/refazer`, (r) => (r.request().method() === 'GET' ? r.fulfill({ json: ops }) : r.continue()));
      await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
      return x;
    };
    id = await disfarca('Mandou parar', (j) => { j.estado = 'parado'; }, { opcoes: [], sugerida: null });
    ok('parado a pedido e sem o que tentar: «Pedir de novo»', (await vem(p, 'pedir-de-novo')) && (await texto(p, 'frase')) === 'Você mandou parar esta edição.', await texto(p, 'frase')); await foto(p, 'parada-pediu'); await confere(p, 'Parada a pedido');
    await p.tap(T('pedir-de-novo')); await vem(p, 'folha-falar'); await dormir(400);
    ok('o pedido de antes já vem escrito', (await p.inputValue(`${T('folha-falar')} textarea`)).startsWith('Quero um vídeo curto, mostrando o pão')); await foto(p, 'parada-pedir-de-novo'); await confere(p, 'Folha pedir de novo');
    await p.fill(`${T('folha-falar')} textarea`, 'Agora mais curto.'); await p.tap(T('mandar')); await dormir(900);
    ok('mandou: o pedido novo chegou no motor', (await motor(`projetos/${id}`)).dados.pedido.texto === 'Agora mais curto.');
    id = await disfarca('Falta a logo', (j) => { j.estado = 'erro'; j.dados.pedido.cliente = 'super-kal'; j.jobs = [{ etapa: 'direcao', estado: 'falhou', erro: 'falta a logo de Super Kal: mande a logo em SVG ou PDF' }]; },
      { sugerida: 0, opcoes: [{ de: 'direcao', titulo: 'x', faz: 'Pedir a direção de novo.', refaz: ['direcao'], custo_usd_est: 0.4, custo_ate: false, minutos_est: 11, volta: '', botao: 'Tentar de novo', pela_conversa: true }] });
    ok('parou por falta da logo: diz de quem e pede o arquivo ali mesmo', (await vem(p, 'mandar-logo')) && (await vira(p, () => /Falta a logo de Super Kal/.test(document.querySelector('[data-teste=frase]')?.textContent ?? ''))), await texto(p, 'frase')); await dormir(300); await foto(p, 'parada-logo'); await confere(p, 'Parada, falta a logo');
    await p.setInputFiles(`${T('mandar-logo')} input`, LOGO);
    ok('a logo entrou: «Tentar de novo» vira o âmbar', (await some(p, 'mandar-logo')) && (await p.locator(`${T('tentar')}.lp-botao--vez`).count()) === 1);
    id = await disfarca('Filme da série', (j) => { j.estado = 'esperando'; j.serie = { id: 's', n: 2, de: 4, titulo: 'x', espera: { filme: 1, projeto: 'p_x', estado: 'montando', frase: 'Esperando o filme 1 ficar pronto.' }, pode_soltar: true }; });
    ok('esperando a vez: a frase do motor e «Começar este agora»', (await vem(p, 'comecar-agora')) && (await p.innerText('.lp-titulo')) === 'Esperando o filme 1 ficar pronto.', await p.innerText('.lp-titulo')); await foto(p, 'parada-esperando'); await confere(p, 'Parada, esperando');
    // conversa desligada: a saída é a tela de antes
    await p.unrouteAll({ behavior: 'ignoreErrors' }); await motor('conversa', { ligada: false }); [id] = await parada('Conversa desligada', 'lapis_falta');
    ok('conversa desligada: a pergunta fica e o botão abre a tela de antes', (await vem(p, 'tela-antes')) && /Uma fala ficou cortada/.test(await texto(p, 'frase'))); await foto(p, 'parada-desligada'); await confere(p, 'Parada, conversa desligada');
    await motor('conversa', { ligada: true });
    limpo(p, 'Parada', /capa\.jpg|status of 40[0-9]|segurada/);
    await p.context().close();
  }

  // ---------- as telas em 390x844, 360x640 e escuro; movimento reduzido ----------
  if (roda('medidas')) {
    const idE = await criar('Medida editando'); await cena(idE, 'lapis_editando', { etapa: 'direcao' }); await dormir(2000);
    const idF = await criar('Medida parada'); await cena(idF, 'lapis_falta');
    for (let i = 0; i < 4; i++) { const x = await criar(`Medida ${i}`); await cena(x, i ? 'lapis_aprovado' : 'lapis_pronto'); }
    for (const [w, h] of [[390, 844], [390, 664], [360, 640], [320, 568]]) for (const tema of ['light', 'dark']) {
      const p = await abrir({ viewport: { width: w, height: h }, colorScheme: tema }), n = `${w}x${h}-${tema === 'dark' ? 'escuro' : 'claro'}`;
      await p.goto(`${B}/projetos`); await dormir(900); await foto(p, `filmes-${n}`); await confere(p, `Filmes ${n}`);
      await p.goto(`${B}/projetos/${idE}`); await vem(p, 'roteiro'); await dormir(1300); await foto(p, `editando-${n}`); await confere(p, `Editando ${n}`);
      await p.goto(`${B}/projetos/${idF}`); await vem(p, 'sim'); await dormir(500); await foto(p, `parada-${n}`); await confere(p, `Parada ${n}`);
      const id = await pedirCom(p, [V1, V2, V3]); await dormir(900); await foto(p, `pedir-vazio-${n}`); await confere(p, `Pedir ${n}`);
      await p.tap(T('escrever')); await p.fill('.lp-dito textarea', 'Quero um vídeo curto, com cara de madrugada, chamando o pessoal pra tomar café aqui cedo.'); await p.tap(T('escrever')); await dormir(300); await foto(p, `pedir-${n}`); await confere(p, `Pedir com texto ${n}`);
      limpo(p, n); await p.context().close(); void id;
    }
    const p = await abrir({ reducedMotion: 'reduce' });
    await cena(idE, 'lapis_editando', { etapa: 'montagem' }); await p.goto(`${B}/projetos/${idE}`); await vem(p, 'roteiro'); await dormir(2500);
    const lentas = await p.evaluate(() => [...document.querySelectorAll('.lp-app *')].flatMap((e) => [null, '::before', '::after'].map((q) => getComputedStyle(e, q))).filter((s) => [...s.animationDuration.split(','), ...s.transitionDuration.split(',')].some((d) => parseFloat(d) > 0.0011)).length);
    ok('movimento reduzido: nada passa de 1 ms', lentas === 0, `${lentas} lentas`);
    await cena(idE, 'lapis_editando', { etapa: null });
    await p.context().close();
  }
} catch (e) { ok('o aceite foi até o fim', false, String(e?.stack ?? e).slice(0, 900)); }
await nav.close();
fim();
console.log(falhas ? `${falhas} falha(s)` : 'Filmes, Pedir, Editando e Parada: tudo certo');
process.exit(falhas ? 1 : 0);
