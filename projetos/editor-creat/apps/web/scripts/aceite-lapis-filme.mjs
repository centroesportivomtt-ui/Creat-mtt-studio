#!/usr/bin/env node
// Aceite das telas Filme e Mudar do lápis (?tela=lapis): tocar, riscar, desfazer, refazer, aprovar com volta, mandar ao cliente.
//   node scripts/aceite-lapis-filme.mjs [--manter] [--sem-build] [--so <trecho do nome do bloco>]
//   ACEITE_DIR = pasta de trabalho · ACEITE_PORTA_WEB · ACEITE_PORTA_MOTOR · ACEITE_CENAS = pasta com 0.png…5.png (cenas 9:16 para os prints)
// Copia o site, compila, sobe com o motor falso (cenários lapis_*) e percorre no celular emulado. Prints em .verificacao/lapis-filme/.
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { randomBytes, scryptSync } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SEM_BUILD = process.argv.includes('--sem-build');
const MANTER = SEM_BUILD || process.argv.includes('--manter');
const SO = process.argv.includes('--so') ? process.argv[process.argv.indexOf('--so') + 1] : '';
const DIR = process.env.ACEITE_DIR || path.join(process.env.TMPDIR || '/tmp', `lapis-filme-${process.pid}`);
const SITE = path.join(DIR, 'site'), DADOS = path.join(DIR, 'dados'), ARM = path.join(DADOS, 'armazenamento');
const PRINTS = path.join(WEB, '.verificacao', 'lapis-filme');
const PW = Number(process.env.ACEITE_PORTA_WEB || 3073), PM = Number(process.env.ACEITE_PORTA_MOTOR || 8873);
const B = `http://127.0.0.1:${PW}`, M = `http://127.0.0.1:${PM}`;
const SENHA = `t-${randomBytes(6).toString('hex')}`, TOKEN = randomBytes(18).toString('base64url'), sal = randomBytes(16);
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
let falhas = 0;
const ok = (nome, passou, d = '') => { if (!passou) falhas++; console.log(`${passou ? 'ok   ' : 'FALHA'} ${nome}${d !== '' ? ` — ${d}` : ''}`); };

// ---------- sobe a cópia ----------
for (const u of [B, M]) if (await fetch(u).then(() => true, () => false)) { console.log(`${u} já está em uso: escolha outra com ACEITE_PORTA_WEB ou ACEITE_PORTA_MOTOR`); process.exit(1); }
const filhos = [];
const fim = () => { for (const p of filhos) { try { process.kill(-p.pid, 'SIGTERM'); } catch { /* já saiu */ } } if (!MANTER) fs.rmSync(DIR, { recursive: true, force: true }); };
for (const s of ['SIGINT', 'SIGTERM']) process.once(s, () => { fim(); process.exit(130); });
if (!SEM_BUILD) {
  fs.rmSync(SITE, { recursive: true, force: true });
  fs.mkdirSync(DIR, { recursive: true });
  fs.cpSync(WEB, SITE, { recursive: true, filter: (f) => !/\/(node_modules|\.next|\.verificacao)(\/|$)/.test(f.slice(WEB.length)) });
  fs.symlinkSync(path.join(WEB, 'node_modules'), path.join(SITE, 'node_modules'));
}
fs.rmSync(DADOS, { recursive: true, force: true });
const env = { ...process.env, NEXT_TELEMETRY_DISABLED: '1', EDITOR_DADOS: DADOS, MOTOR_URL: M, MOTOR_TOKEN: TOKEN, MOTOR_FALSO_PORTA: String(PM), MOTOR_FALSO_PASSO_MS: '350',
  EDITOR_SENHA_HASH: ['scrypt', 32768, 8, 1, sal.toString('base64'), scryptSync(SENHA, sal, 32, { N: 32768, r: 8, p: 1, maxmem: 64 << 20 }).toString('base64')].join(':'), EDITOR_SEGREDO_SESSAO: randomBytes(32).toString('base64url') };
const next = 'node_modules/next/dist/bin/next';
const comp = SEM_BUILD ? { status: 0, stdout: '', stderr: '' } : spawnSync('nice', ['-n', '5', 'node', next, 'build'], { cwd: SITE, env, encoding: 'utf8' });
if (comp.status !== 0) { console.log((comp.stdout + comp.stderr).slice(-3000)); fim(); process.exit(1); }
const sobe = (nome, a) => { const l = fs.openSync(path.join(DIR, `${nome}.log`), 'w'); filhos.push(spawn('node', a, { cwd: SITE, env, stdio: ['ignore', l, l], detached: true })); };
sobe('motor', ['scripts/motor-falso.mjs']); sobe('web', [next, 'start', '-p', String(PW), '-H', '127.0.0.1']);
for (const u of [`${M}/v1/saude`, `${B}/entrar`]) for (let i = 0; i < 160; i++) { if (await fetch(u).then((r) => r.status < 500, () => false)) break; await dormir(250); }

// ---------- o motor falso ----------
const motor = async (caminho, corpo, metodo = corpo === undefined ? 'GET' : 'POST') => {
  const r = await fetch(`${M}/v1${caminho}`, { method: metodo, headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, body: metodo === 'GET' ? undefined : JSON.stringify(corpo ?? {}) });
  return r.json().catch(() => null);
};
const cenario = (projeto, qual, extra = {}) => motor('/_falso/cenario', { projeto, cenario: qual, ...extra });
const contagem = async (pid) => (await motor(`/_falso/contagem?projeto=${pid}`))?.total ?? {};
const zerar = () => motor('/_falso/contagem', {});
const CENAS = process.env.ACEITE_CENAS;
let filmeDasCenas = null;
/** Põe um filme com as cenas da maquete no lugar da amostra colorida (só para os prints ficarem comparáveis). */
function vestir(pid, v) {
  if (!CENAS) return;
  const ff = (...a) => execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', ...a]);
  if (!filmeDasCenas) {
    filmeDasCenas = path.join(DIR, 'cenas.mp4');
    const partes = [[0, 4.3], [1, 2.7], [3, 5], [2, 3.6], [4, 2.6], [5, 5.8]];
    ff(...partes.flatMap(([i, d]) => ['-loop', '1', '-t', String(d), '-r', '30', '-i', path.join(CENAS, `${i}.png`)]), '-f', 'lavfi', '-t', '24', '-i', 'sine=frequency=220:sample_rate=48000',
      '-filter_complex', `${partes.map((_, i) => `[${i}]scale=540:960:force_original_aspect_ratio=increase,crop=540:960,setsar=1,format=yuv420p[s${i}]`).join(';')};${partes.map((_, i) => `[s${i}]`).join('')}concat=n=6[v]`,
      '-map', '[v]', '-map', '6:a', '-c:v', 'libx264', '-preset', 'veryfast', '-g', '15', '-c:a', 'aac', '-t', '24', '-movflags', '+faststart', filmeDasCenas);
    ff('-i', filmeDasCenas, '-vf', 'fps=1,scale=90:160,tile=24x1', '-frames:v', '1', path.join(ARM, '_amostras', 'lapis_fita.jpg'));
  }
  const dir = path.join(ARM, 'saidas', pid, v);
  fs.rmSync(path.join(dir, 'final.mp4'), { force: true });
  fs.copyFileSync(filmeDasCenas, path.join(dir, 'final.mp4'));
  ff('-ss', '9', '-i', filmeDasCenas, '-frames:v', '1', path.join(dir, 'capa.jpg'));
}
const novo = async (qual = 'lapis_pronto', extra = {}) => {
  const pid = (await motor('/projetos', { nome: 'Filme de 23/12, 11h40', nome_auto: true })).id;
  const { versao } = await cenario(pid, qual, extra);
  vestir(pid, versao);
  return { pid, v: versao };
};

// ---------- o navegador ----------
fs.mkdirSync(PRINTS, { recursive: true });
const chrome = ['/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find((f) => fs.existsSync(f));
const nav = await chromium.launch({ env: { ...process.env, LC_ALL: 'C.UTF-8' }, ...(chrome ? { executablePath: chrome } : {}), args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
let sessao = null;
async function abrir(op = {}) {
  const c = await nav.newContext({ viewport: { width: 390, height: 664 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'pt-BR', timezoneId: 'America/Bahia', colorScheme: 'light', storageState: sessao ?? undefined, ...op });
  await c.addInitScript(() => { window.__vibrou = []; navigator.vibrate = (x) => { window.__vibrou.push(x); return true; }; });
  const p = await c.newPage();
  p.erros = [];
  p.on('console', (m) => m.type() === 'error' && p.erros.push(m.text()));
  p.on('pageerror', (e) => p.erros.push(String(e)));
  p.on('response', (r) => r.status() >= 400 && p.erros.push(`${r.status()} ${r.url()}`));
  if (!sessao) {
    await p.goto(`${B}/projetos?tela=lapis`);
    await p.fill('input[name=usuario]', 'Marcos Creat'); await p.fill('input[name=senha]', SENHA); await p.click('main button[type=submit]');
    await p.waitForURL((u) => u.pathname !== '/entrar');
    await p.goto(`${B}/projetos?tela=lapis`); await dormir(300);
    sessao = await c.storageState({ origins: [] });
    sessao.origins = [];
  }
  return p;
}
const botao = (p, nome) => p.getByRole('button', { name: nome, exact: typeof nome === 'string' });
const ate = async (fn, ms = 4000) => { const t = Date.now(); for (;;) { const x = await fn().catch(() => null); if (x) return x; if (Date.now() - t > ms) return x; await dormir(60); } };
const irPara = async (p, pid, resto = '') => { await p.goto(`${B}/projetos/${pid}${resto}`); await p.waitForSelector('.lp-sala'); await p.waitForFunction(() => document.querySelector('video')?.readyState >= 1, null, { timeout: 8000 }); await dormir(350); };
const abreMudar = async (p) => { await botao(p, 'Mudar').tap(); await p.waitForSelector('.lp-abas'); await dormir(650); };
const aba = async (p, nome) => { await p.getByRole('tab', { name: nome }).tap(); await dormir(120); };
const texto = (p, sel) => p.locator(sel).first().innerText().then((t) => t.replace(/\s+/g, ' ').trim(), () => null);
const tempo = (p) => p.evaluate(() => document.querySelector('.lp-tempo .lp-so-leitor')?.textContent ?? null);
const rasc = (p, pid, v) => p.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? 'null'), `ec-mudar|${pid}|${v}`);
const rota = (p) => p.url().replace(B, '');
const quadro = (p) => p.evaluate(() => ({ t: document.querySelector('video').currentTime, pausado: document.querySelector('video').paused, ritmo: document.querySelector('video').playbackRate }));
const dedo = async (p) => { const c = await p.context().newCDPSession(p); return (type, x, y) => c.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' || type === 'touchCancel' ? [] : [{ x, y }] }); };
/** arrasta por cima da frase: `de` e `ate` em fração da maior linha */
async function riscar(p, toque, id, de, para, op = {}) {
  await p.locator(`[data-frase="${id}"]`).scrollIntoViewIfNeeded(); await dormir(120);
  const c = await p.evaluate((x) => { const s = document.querySelector(`[data-frase="${x}"] .lp-frase__txt > span`), r = document.createRange(); r.selectNodeContents(s); const l = [...r.getClientRects()]; const m = Math.max(...l.map((b) => b.width)); return { x: l[0].left, y: l[0].top + l[0].height / 2, w: m }; }, id);
  const y = c.y, x0 = op.x0 ?? c.x + de * c.w, x1 = op.x0 !== undefined ? op.x0 + (para - de) * c.w : c.x + para * c.w;
  await toque('touchStart', x0, y);
  for (let i = 1; i <= 10; i++) { await toque('touchMove', x0 + (x1 - x0) * i / 10, y + (op.dy ?? 0) * i / 10); await dormir(16); }
  if (op.meio) await op.meio();
  await toque(op.solta ?? 'touchEnd'); await dormir(op.espera ?? 350);
}
const riscada = (p, id) => p.evaluate((x) => { const e = document.querySelector(`[data-frase="${x}"]`); return { fora: e.hasAttribute('data-fora'), linhas: [...e.querySelectorAll('.lp-risco g')].map((g) => Math.round(parseFloat(g.firstChild.style.strokeDasharray))) }; }, id);
const print = (p, nome) => p.screenshot({ path: `${PRINTS}/${nome}.png` });

async function bloco(nome, fn) {
  if (SO && !nome.includes(SO)) return;
  console.log(`\n· ${nome}`);
  const paginas = [];
  const abre = async (op) => { const p = await abrir(op); paginas.push(p); return p; };
  try { await fn(abre); } catch (e) { ok(`${nome}: percorreu`, false, String(e).split('\n').slice(0, 3).join(' ')); const p = paginas.at(-1); if (p) await print(p, 'parou-aqui').catch(() => {}); }
  for (const [i, p] of paginas.entries()) { if (!p.podeErrar && (p.erros.length || i === paginas.length - 1)) ok(`${nome}: console limpo e nenhuma resposta 4xx/5xx`, p.erros.length === 0, p.erros.slice(0, 3).join(' | ')); await p.context().close(); }
}

try {
  await bloco('filme: tocar', async (abre) => {
    const { pid } = await novo();
    const p = await abre();
    await irPara(p, pid);
    ok('nome do filme, tempo e o que foi feito', (await texto(p, '.lp-ficha h1')) === 'O PÃO SAI ÀS CINCO 0:24. Veja o que foi feito', await texto(p, '.lp-ficha h1'));
    await botao(p, 'Tocar o filme').tap(); await dormir(900);
    const q = await quadro(p);
    ok('o toque na imagem toca, com som', !q.pausado && q.t > 0.3 && await p.evaluate(() => !document.querySelector('video').muted), JSON.stringify(q));
    await botao(p, 'Pausar o filme').tap(); await dormir(150);
    ok('e o outro toque pausa', (await quadro(p)).pausado);
    const c = await p.locator('.lp-corre').boundingBox();
    ok('a linha do tempo tem 44 px para o dedo', c.height >= 44, c.height);
    await p.touchscreen.tap(c.x + c.width * 0.75, c.y + 30); await dormir(250);
    ok('tocar na linha leva ao ponto', Math.abs((await quadro(p)).t - 18) < 0.4, (await quadro(p)).t);
    const [baixa] = await Promise.all([p.waitForEvent('download', { timeout: 6000 }).catch(() => null), p.getByRole('link', { name: 'Baixar' }).tap()]);
    ok('Baixar entrega o arquivo com o nome do filme', baixa?.suggestedFilename() === 'O pão sai às cinco.mp4', baixa?.suggestedFilename());
    ok('e avisa', (await texto(p, '.lp-aviso')) === 'Baixando o filme');
    await p.evaluate(() => { const v = document.querySelector('video'); v.currentTime = v.duration - 0.4; });
    await botao(p, 'Tocar o filme').tap(); await dormir(1200);
    const f = await quadro(p);
    ok('no fim, volta ao começo e para', f.pausado && f.t < 0.1, JSON.stringify(f));
  });

  await bloco('filme: aprovar com volta', async (abre) => {
    let { pid, v } = await novo();
    let p = await abre();
    await irPara(p, pid);
    await zerar();
    await botao(p, 'Aprovar').tap(); await dormir(300);
    ok('o lápis dá o visto e a pílula aparece; mandar ao cliente ainda não existe', await p.locator('.lp-visto').isVisible() && await botao(p, 'Desfazer a aprovação').isVisible() && !(await botao(p, 'Mandar para o cliente').count())
      && (await texto(p, '.lp-ficha')).endsWith('Ainda dá para desfazer Mudar Aprovando…'), await texto(p, '.lp-ficha'));
    await dormir(700); await print(p, 'aprovando');
    await dormir(4000);
    await botao(p, 'Desfazer a aprovação').tap(); await dormir(5000);
    ok('desfez aos 5 s: nada foi enviado', !(await contagem(pid)).aprovar && await botao(p, 'Aprovar').isVisible() && !(await p.locator('.lp-visto').count()), JSON.stringify(await contagem(pid)));
    // toque duplo, e deixar valer
    const b = await botao(p, 'Aprovar').boundingBox();
    const t0 = Date.now();
    await p.touchscreen.tap(b.x + 60, b.y + 20); await p.touchscreen.tap(b.x + 60, b.y + 20);
    await dormir(400);
    ok('o segundo toque do toque duplo não abre a folha do cliente', !(await p.locator('[data-teste=folha-cliente]').count()));
    await dormir(7200 - (Date.now() - t0));
    const antes = (await contagem(pid)).aprovar ?? 0;
    const foi = await ate(async () => (await contagem(pid)).aprovar && Date.now() - t0, 3000);
    ok('sem desfazer: vai uma vez, entre 8 e 9 s', antes === 0 && foi >= 7900 && foi <= 9300 && (await contagem(pid)).aprovar === 1, `${foi} ms`);
    await ate(async () => (await texto(p, '.lp-ficha small'))?.includes('aprovado'));
    ok('a tela diz aprovado', (await texto(p, '.lp-ficha small')) === '0:24, aprovado. Veja o que foi feito', await texto(p, '.lp-ficha small'));
    ok('valeu: agora sim, Mandar para o cliente', await botao(p, 'Mandar para o cliente').isVisible());
    await dormir(1500);
    ok('continua uma aprovação só', (await contagem(pid)).aprovar === 1);
    // ir para Filmes não encurta o prazo
    ({ pid, v } = await novo()); await irPara(p, pid); await zerar();
    const t1 = Date.now();
    await botao(p, 'Aprovar').tap(); await dormir(2900);
    await p.getByRole('link', { name: 'Filmes' }).tap(); await p.waitForURL(`${B}/projetos`);
    await dormir(Math.max(0, 7400 - (Date.now() - t1)));
    const cedo = (await contagem(pid)).aprovar ?? 0;
    const tarde = await ate(async () => (await contagem(pid)).aprovar && Date.now() - t1, 3000);
    const aviso = await ate(async () => (await texto(p, '.lp-aviso')) === 'Filme aprovado', 2000);
    ok('foi para Filmes aos 3 s: só aprova aos 8 s, e avisa lá', cedo === 0 && tarde >= 7900 && (await contagem(pid)).aprovar === 1 && aviso, `${tarde} ms`);
    // fechar o aplicativo antes
    ({ pid, v } = await novo()); await irPara(p, pid); await zerar();
    await botao(p, 'Aprovar').tap(); await dormir(3000);
    const estado = await p.context().storageState();
    await p.context().close(); await dormir(6500);
    ok('fechou aos 3 s: nada foi enviado', !(await contagem(pid)).aprovar);
    p = await abre({ storageState: estado });
    await irPara(p, pid);
    ok('ao reabrir, a faixa conta o que houve', (await texto(p, '.lp-recado p')) === 'Você saiu antes de a aprovação valer. Toque em Aprovar de novo.', await texto(p, '.lp-recado p'));
    await print(p, 'aprovacao-perdida');
    await botao(p, 'Aprovar').tap(); await dormir(200);
    ok('aprovar de novo tira a faixa', !(await p.locator('.lp-recado').count()));
    // abrir Mudar no meio do prazo: a vontade é mudar, então nada é entregue
    await abreMudar(p);
    ok('abriu Mudar no prazo: a aprovação é desfeita e a tela diz', (await texto(p, '.lp-aviso')).startsWith('Aprovação desfeita')); await dormir(8200);
    ok('e nada foi aprovado', !(await contagem(pid)).aprovar);
    // rede lenta: o prazo acabou e o envio ainda está no caminho. Não tem volta, e a tela não diz que desfez
    ({ pid, v } = await novo()); await irPara(p, pid); await zerar();
    await p.route('**/aprovar', async (r) => { await dormir(4000); await r.continue(); });
    await botao(p, 'Aprovar').tap(); await dormir(8700);
    const indo = await texto(p, '.lp-ficha small');
    await abreMudar(p);
    ok('no caminho: o texto não promete desfazer, e Mudar avisa que já foi', indo === 'Mandando a aprovação' && (await texto(p, '.lp-aviso')) === 'A aprovação já foi enviada. Se você mudar, sai outro filme para aprovar.', `${indo} · ${await texto(p, '.lp-aviso')}`);
    await print(p, 'aprovacao-no-caminho');
    await ate(async () => (await contagem(pid)).aprovar, 6000); await p.goBack(); await dormir(700);
    ok('e ela vale: uma aprovação, e a tela diz aprovado', (await contagem(pid)).aprovar === 1 && /aprovado/.test(await texto(p, '.lp-ficha small')), await texto(p, '.lp-ficha small'));
    await p.unroute('**/aprovar');
    // filme antigo: pedir falando no meio do prazo também desfaz
    ({ pid, v } = await novo('lapis_sem_edicao')); await irPara(p, pid); await ate(() => botao(p, 'Pedir mudança').isVisible()); await zerar();
    await botao(p, 'Aprovar').tap(); await dormir(1500); await botao(p, 'Pedir mudança').tap(); await dormir(400);
    ok('«Pedir mudança» no prazo desfaz a aprovação e diz', (await texto(p, '.lp-aviso')).startsWith('Aprovação desfeita') && await p.locator('[data-teste=folha-pedir]').isVisible(), await texto(p, '.lp-aviso'));
    await dormir(8200); ok('e nada foi aprovado', !(await contagem(pid)).aprovar);
    // aprovação que o editor recusa
    ({ pid, v } = await novo()); await irPara(p, pid);
    await p.route('**/aprovar', (r) => r.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: { codigo: 'x', frase: 'Este filme ainda está saindo.' } }) }));
    p.podeErrar = true;
    await botao(p, 'Aprovar').tap(); await dormir(8700);
    ok('o editor recusou: o visto sai, volta a Aprovar e diz por quê', (await texto(p, '.lp-aviso')) === 'Este filme ainda está saindo.' && await botao(p, 'Aprovar').isVisible() && !(await p.locator('.lp-visto').count()));
  });

  await bloco('filme: página de entregas', async (abre) => {
    await motor('/_falso/entregas', { ligado: true });
    const { pid } = await novo();
    const p = await abre();
    let corpo = null;
    p.on('request', (r) => { if (r.url().endsWith('/aprovar')) corpo = r.postDataJSON(); });
    await irPara(p, pid); await dormir(300);
    await botao(p, 'Aprovar').tap(); await dormir(300);
    const sub = await texto(p, '.lp-ficha small');
    await dormir(8300);
    ok('no prazo diz para onde vai, e manda esse cliente', /^Vai para a página de \S/.test(sub ?? '') && typeof corpo?.cliente === 'string', `${sub} · ${JSON.stringify(corpo)}`);
    await motor('/_falso/entregas', { ligado: false });
  });

  await bloco('filme: mandar para o cliente', async (abre) => {
    const { pid } = await novo('lapis_aprovado');
    const p = await abre();
    await p.context().grantPermissions(['clipboard-read', 'clipboard-write'], { origin: B });
    await irPara(p, pid); await zerar();
    ok('filme aprovado abre com Mandar para o cliente', await botao(p, 'Mandar para o cliente').isVisible() && !(await botao(p, 'Aprovar').count()));
    await botao(p, 'Mandar para o cliente').tap(); await p.waitForSelector('[data-teste=folha-cliente]'); await dormir(700);
    ok('abrir a folha não cria link', !(await contagem(pid))['link-cliente']);
    await print(p, 'cliente');
    await p.route('https://wa.me/**', (r) => r.fulfill({ status: 200, contentType: 'text/html', body: 'zap' }));
    await botao(p, 'Copiar o link do filme').tap();
    const copiado = await ate(() => p.evaluate(() => navigator.clipboard.readText()), 4000);
    ok('copiar cria um link e ele vai para a área de cópia', /\/c\/[\w-]{43}$/.test(copiado ?? '') && (await contagem(pid))['link-cliente'] === 1, copiado?.replace(/[\w-]{43}$/, '<token>'));
    await botao(p, 'Mandar no WhatsApp').tap(); await p.waitForURL('https://wa.me/**', { timeout: 5000 }).catch(() => {});
    ok('o WhatsApp leva o mesmo link: mandar não mata o que foi copiado', decodeURIComponent(p.url()).endsWith(copiado) && (await contagem(pid))['link-cliente'] === 1);
    await irPara(p, pid);
    await botao(p, 'Mandar para o cliente').tap(); await dormir(900);
    ok('com link ativo, avisa que um novo desliga o anterior', (await texto(p, '[data-teste=folha-cliente]')).includes('Um link novo desliga o anterior.'));
    await p.goBack(); await dormir(500);
    ok('voltar fecha a folha e fica no filme', !(await p.locator('[data-teste=folha-cliente]').count()) && rota(p) === `/projetos/${pid}`, rota(p));
  });

  await bloco('filme: o que foi feito', async (abre) => {
    const { pid } = await novo();
    const p = await abre();
    await irPara(p, pid);
    await p.locator('.lp-ficha h1 button').tap(); await p.waitForSelector('[data-teste=folha-feito] li'); await dormir(500);
    const l = await p.locator('[data-teste=folha-feito] .lp-lista li').allInnerTexts();
    ok('só linhas com dado do editor', l[0].startsWith('Você pediu') && l.includes('Escolheu 6 falas de 63.') && l.includes('De 0:32 de gravação ficou 0:24.') && l.includes('Pôs a música «Maré alta».') && !l.some((x) => /mudou neste filme|undefined|null|NaN/.test(x)), JSON.stringify(l));
    await print(p, 'feito');
    ok('apagar o projeto fica no fim', await p.locator('[data-teste=apagar-abrir]').count() === 1);
    // guardar tira da lista sem apagar; o mesmo botão devolve
    await p.locator('[data-teste=guardar-filme]').tap(); await p.waitForURL(/\/projetos(\?|$)/); await dormir(900);
    ok('guardar: volta para Filmes, e ele não está mais lá', (await p.locator(`[data-filme=${pid}]`).count()) === 0 && (await p.locator('.lp-filmes').count()) === 1);
    await irPara(p, pid);
    await p.locator('.lp-ficha h1 button').tap(); await p.waitForSelector('[data-teste=guardar-filme]'); await dormir(400);
    ok('guardado: o botão devolve', (await p.locator('[data-teste=guardar-filme]').innerText()) === 'Voltar para a lista');
    await p.locator('[data-teste=guardar-filme]').tap(); await p.waitForURL(/\/projetos(\?|$)/); await p.waitForSelector(`[data-filme=${pid}]`);
    await irPara(p, pid);
    await p.locator('.lp-ficha h1 button').tap(); await p.waitForSelector('[data-teste=folha-feito] li'); await dormir(400);
    // apagado: o aparelho não guarda frase nenhuma deste filme, e o rascunho dos outros fica
    await p.evaluate((id) => { for (const k of [`ec-mudar|${id}|v1`, `ec-aprovar|${id}|v1`, 'ec-mudar|p_outro|v1']) localStorage.setItem(k, '{}'); sessionStorage.setItem(`ec-pedido-lapis-${id}`, '{}'); }, pid);
    await p.locator('[data-teste=apagar-abrir]').tap(); await p.fill('[data-teste=apagar-nome]', 'Filme de 23/12, 11h40'); await p.locator('[data-teste=apagar-confirmar]').tap();
    await p.waitForURL((u) => u.pathname === '/projetos');
    const sobra = await p.evaluate((id) => [...Object.keys(localStorage), ...Object.keys(sessionStorage)].filter((k) => k.includes(id) || k.includes('p_outro')), pid);
    ok('apagou o filme: some do aparelho o que era dele, e só dele', sobra.join() === 'ec-mudar|p_outro|v1', sobra.join());
  });

  await bloco('mudar: riscar', async (abre) => {
    const { pid, v } = await novo();
    const p = await abre({ viewport: { width: 390, height: 844 } });
    const toque = await dedo(p);
    await irPara(p, pid);
    await p.evaluate(() => { window.__v = document.querySelector('video'); });
    await print(p, 'filme');
    await abreMudar(p);
    ok('é o mesmo vídeo, que mudou de lugar', await p.evaluate(() => window.__v === document.querySelector('video') && window.__v.isConnected && window.__v.getBoundingClientRect().height < 310));
    ok('endereço com #mudar e as cinco abas', rota(p).endsWith('#mudar') && (await p.getByRole('tab').allInnerTexts()).join() === 'Fala,Música,Legenda,Velocidade,Trecho');
    await dormir(400);
    await print(p, 'mudar-inicio');
    ok('antes de mexer: O filme tem 0:24, sem Desfazer e com a dica', (await texto(p, '.lp-rotulo')) === 'O filme tem' && (await tempo(p)) === '0:24' && !(await botao(p, 'Desfazer').count()) && (await texto(p, '.lp-dica')).startsWith('Toque na frase'));
    const F = 'B2.0.0';                          // 7,0 a 10,6; leva até 12,0
    await riscar(p, toque, F, 0.08, 0.28);
    ok('20% da linha: o risco volta e nada muda', !(await riscada(p, F)).fora && (await riscada(p, F)).linhas.length === 0 && (await tempo(p)) === '0:24', JSON.stringify(await riscada(p, F)));
    let noMeio = null;
    await p.evaluate(() => { window.__vibrou = []; });
    await riscar(p, toque, F, 0.08, 0.5, { meio: async () => { noMeio = await riscada(p, F); await print(p, 'mudar-riscando'); } });
    const r = await riscada(p, F);
    ok('o lápis segue o dedo; 42% da linha corta e completa todas as linhas', noMeio.linhas[0] > 25 && noMeio.linhas[0] < 60 && r.fora && r.linhas.length > 1 && r.linhas.every((x) => x === 100), `${JSON.stringify(noMeio)} → ${JSON.stringify(r)}`);
    ok('vibra', (await p.evaluate(() => window.__vibrou)).includes(16));
    ok('o tempo desce para 0:19 (24 − 5,0)', (await texto(p, '.lp-rotulo')) === 'O filme fica com' && (await tempo(p)) === '0:19', await tempo(p));
    const q = await quadro(p);
    ok('e toca a emenda, um pouco antes do corte', !q.pausado && q.t > 5.4 && q.t < 7.2, JSON.stringify(q));
    // tocar por cima do corte: nunca soa a frase que saiu
    const pior = await p.evaluate(() => new Promise((fim) => { const vd = document.querySelector('video'); let dentro = 0, max = 0, u = performance.now(); const t0 = u;
      const f = (n) => { const dt = (n - u) / 1000; u = n; if (!vd.paused && vd.currentTime > 7 && vd.currentTime < 11.99) { dentro += dt; max = Math.max(max, dentro); } else dentro = 0; if (n - t0 > 3200) fim({ max, t: vd.currentTime }); else requestAnimationFrame(f); }; requestAnimationFrame(f); }));
    ok('o filme pula o pedaço cortado (nunca mais de 0,15 s dentro dele)', pior.max <= 0.15 && pior.t > 12, JSON.stringify(pior));
    const ag = await p.evaluate(() => document.querySelector('[data-agora]')?.dataset.frase ?? null);
    ok('a frase que toca fica acesa no papel', ag === 'B2.1.0', ag);
    await print(p, 'mudar-riscou');
    ok('a fita aparece, com 44 px para o dedo, e a emenda em vermelho', await p.evaluate(() => { const f = document.querySelector('.lp-fita'), c = getComputedStyle(f, '::before'); return f.offsetHeight + 10 >= 44 && parseFloat(c.top) === -5 && f.querySelectorAll('[data-fora]').length === 1; }));
    // a fita leva ao ponto
    await botao(p, 'Pausar').tap(); await dormir(600);
    const ft = await p.evaluate(() => { const b = [...document.querySelectorAll('.lp-fita [data-bloco]')].at(3).getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top - 4 }; });
    await p.touchscreen.tap(ft.x, ft.y); await dormir(300);
    const qf = await quadro(p);
    ok('tocar na fita vai ao meio daquele bloco', Math.abs(qf.t - 13.8) < 0.4, qf.t);
    // rolar não risca
    const antes = await p.evaluate(() => document.querySelector('.lp-rolo').scrollTop);
    const cx = await p.locator('[data-frase="B2.1.0"]').boundingBox();
    await toque('touchStart', cx.x + 90, cx.y + 20); for (let i = 1; i <= 10; i++) { await toque('touchMove', cx.x + 90 + i * 2, cx.y + 20 - i * 14); await dormir(16); } await toque('touchEnd'); await dormir(400);
    ok('rolar o papel na vertical não risca', (await p.evaluate(() => document.querySelector('.lp-rolo').scrollTop)) > antes && (await p.locator('.lp-frase[data-fora]').count()) === 1);
    // a beirada é do celular
    for (const [nome, x0, para] of [['esquerda', 12, 0.7], ['direita', 382, -0.7]]) {
      await riscar(p, toque, 'B1.1.0', 0, para, { x0 });
      ok(`gesto que começa na beirada ${nome} não risca (é o voltar do celular)`, !(await riscada(p, 'B1.1.0')).fora && (await riscada(p, 'B1.1.0')).linhas.length === 0);
    }
    await riscar(p, toque, 'B1.1.0', 0.05, 0.6, { solta: 'touchCancel' });
    ok('o celular tomou o gesto no meio: o risco volta', !(await riscada(p, 'B1.1.0')).fora && (await riscada(p, 'B1.1.0')).linhas.length === 0);
    await riscar(p, toque, 'B4.0.0', 0.05, 0.7);
    ok('frase com a logo: o risco volta e a tela diz por quê', !(await riscada(p, 'B4.0.0')).fora && (await texto(p, '.lp-aviso')) === 'A logo aparece nesta hora.', await texto(p, '.lp-aviso'));
    // guardado no aparelho
    const g = await rasc(p, pid, v);
    ok('o rascunho está no aparelho, só com a frase', g?.agora.tirar.join() === F && g.historia.length === 1 && g.id === null);
    await p.reload(); await p.waitForSelector('.lp-abas'); await dormir(700);
    ok('recarregou: mesma frase riscada, inteira', (await riscada(p, F)).fora && (await riscada(p, F)).linhas.every((x) => x === 100) && (await tempo(p)) === '0:19');
    await botao(p, 'Desfazer').tap(); await dormir(500);
    ok('Desfazer traz de volta e o rascunho some', !(await riscada(p, F)).fora && (await riscada(p, F)).linhas.length === 0 && (await tempo(p)) === '0:24' && (await rasc(p, pid, v)) === null && !(await botao(p, 'Desfazer').count()));
  });

  await bloco('mudar: por toque', async (abre) => {
    const { pid, v } = await novo();
    const p = await abre({ viewport: { width: 390, height: 844 } });
    await p.goto(`${B}/projetos`); await irPara(p, pid); await abreMudar(p);
    const frase = (id) => p.locator(`[data-frase="${id}"] .lp-frase__txt`);
    await frase('B1.1.0').tap(); await dormir(300);
    const q = await quadro(p);
    ok('tocar na frase mostra ela no filme e abre os botões', q.t >= 4.2 && q.t < 5.2 && !q.pausado && await botao(p, 'Cortar').isVisible() && await botao(p, 'Corrigir palavra').isVisible(), JSON.stringify(q));
    await print(p, 'mudar-toque');
    await botao(p, 'Cortar').tap(); await dormir(900);
    ok('Cortar risca sozinho', (await riscada(p, 'B1.1.0')).fora && (await riscada(p, 'B1.1.0')).linhas.every((x) => x === 100));
    await frase('B1.1.0').tap(); await dormir(200);
    ok('na frase cortada, o botão é Trazer de volta', await botao(p, 'Trazer de volta').isVisible() && !(await botao(p, 'Cortar').count()));
    await botao(p, 'Trazer de volta').tap(); await dormir(400);
    ok('e ela volta', !(await riscada(p, 'B1.1.0')).fora && (await riscada(p, 'B1.1.0')).linhas.length === 0);
    await frase('B4.0.0').tap(); await dormir(250);
    ok('frase que não pode sair não oferece Cortar e diz por quê', !(await botao(p, 'Cortar').count()) && (await texto(p, '.lp-faz p')).startsWith('A logo aparece'));
    // corrigir
    await frase('B1.1.0').tap(); await dormir(200);
    await botao(p, 'Corrigir palavra').tap(); await p.waitForSelector('[data-teste=folha-corrigir]'); await dormir(500);
    await print(p, 'corrigir');
    await p.fill('[data-teste=folha-corrigir] textarea', 'Aqui sai pão quente de hora em hora.');
    await botao(p, 'Salvar').tap(); await dormir(600);
    ok('corrigir muda a frase no papel e conta', (await frase('B1.1.0').innerText()) === 'Aqui sai pão quente de hora em hora.' && (await p.locator('.lp-mexeu').innerText()).includes('1 legenda corrigida'));
    await p.goBack(); await dormir(700);
    ok('voltar do celular sai de Mudar para o Filme', rota(p) === `/projetos/${pid}` && await p.locator('.lp-ficha').isVisible(), rota(p));
    ok('com mudança marcada não existe Aprovar; existe Refazer', !(await botao(p, 'Aprovar').count()) && await botao(p, 'Refazer com 1 mudança').isVisible());
    await print(p, 'filme-pendente');
    await p.getByRole('link', { name: 'Baixar' }).tap(); await dormir(150);
    ok('Baixar avisa que é o filme de antes', (await texto(p, '.lp-aviso')) === 'Baixando o filme de antes, sem as mudanças');
    await p.goBack(); await dormir(600);
    ok('mais um voltar sai do filme', rota(p) === '/projetos', rota(p));
    ok('o rascunho continua guardado', (await rasc(p, pid, v))?.agora.textos['B1.1.0'] !== undefined);
  });

  await bloco('mudar: música, legenda e velocidade', async (abre) => {
    const { pid, v } = await novo();
    const p = await abre({ viewport: { width: 390, height: 844 } });
    await irPara(p, pid); await abreMudar(p);
    const radio = (n) => p.getByRole('radio', { name: n });
    await aba(p, 'Música');
    ok('música: os nomes reais do acervo', (await p.locator('.lp-painel [role=radio]').allInnerTexts()).map((x) => x.replace(/\s+/g, ' ')).join('|') === 'Como está Maré alta|Mais animada Varejo pulso|Mais calma Primeira vez|Sem música só a voz|Mais baixo|Assim|Mais alto');
    await radio('Mais calma Primeira vez').tap(); await radio('Mais baixo').tap(); await dormir(200);
    await print(p, 'mudar-musica');
    ok('diz que música só muda ao refazer', (await texto(p, '.lp-painel')).includes('Você vê esta mudança quando o filme for refeito.'));
    await radio('Sem música só a voz').tap(); await dormir(150);
    ok('sem música: o volume some e não conta', !(await radio('Mais baixo').count()) && await botao(p, 'Refazer com 1 mudança').isVisible());
    await botao(p, 'Desfazer').tap(); await dormir(150);
    ok('Desfazer volta um passo', await radio('Mais calma Primeira vez').isChecked() && await radio('Mais baixo').isChecked());
    await aba(p, 'Legenda');
    await radio('Em cima').tap(); await radio('Maior').tap(); await dormir(150); await print(p, 'mudar-legenda');
    await aba(p, 'Velocidade');
    ok('velocidade: cada uma com o tempo da conta', (await p.locator('.lp-painel [role=radio]').allInnerTexts()).map((x) => x.replace(/\s+/g, ' ')).join('|') === 'Normal 0:24|Um pouco mais rápido 0:22|Bem mais rápido 0:20');
    await radio('Bem mais rápido 0:20').tap(); await dormir(500);
    const q = await quadro(p);
    ok('a velocidade toca na hora', q.ritmo === 1.2 && !q.pausado && (await tempo(p)) === '0:20', JSON.stringify(q));
    await print(p, 'mudar-velocidade');
    ok('conta 5 e marca as três abas', await botao(p, 'Refazer com 5 mudanças').isVisible() && (await p.locator('.lp-pingo').count()) === 3, (await texto(p, '.lp-pe')));
    await radio('Normal 0:24').tap(); await dormir(150);
    ok('voltou ao que era: deixa de contar', await botao(p, 'Refazer com 4 mudanças').isVisible() && (await rasc(p, pid, v)).agora.velocidade === null);
    let passos = 0;
    while (await botao(p, 'Desfazer').count()) { await botao(p, 'Desfazer').tap(); await dormir(60); if (++passos > 20) break; }
    ok('Desfazer, um por um, até zero', passos === 6 && (await rasc(p, pid, v)) === null, `${passos} passos`);
    await botao(p, 'Filme').tap(); await dormir(700);
    ok('zerado: volta a existir Aprovar', await botao(p, 'Aprovar').isVisible());
  });

  await bloco('mudar: trecho', async (abre) => {
    const { pid, v } = await novo();
    const p = await abre({ viewport: { width: 390, height: 844 } });
    const toque = await dedo(p);
    await irPara(p, pid); await abreMudar(p); await aba(p, 'Trecho'); await dormir(300);
    ok('já vem no maior respiro, sem fala junto', (await texto(p, '.lp-corte__conta')) === 'De 0:10,6 até 0:12,0: 1,4 segundo a menos.' && (await texto(p, '.lp-corte__leva')) === 'Nenhuma fala sai junto.', await texto(p, '.lp-corte__conta'));
    await print(p, 'mudar-trecho');
    const m = await p.evaluate(() => { const f = document.querySelector('.lp-corte').getBoundingClientRect(); return { x: f.left, w: f.width, y: f.top + 36, pegas: [...document.querySelectorAll('.lp-pega')].map((e) => { const r = e.getBoundingClientRect(); return { x: r.left, w: r.width, h: r.height }; }) }; });
    ok('alças com 44 px ou mais', m.pegas.every((e) => e.w >= 44 && e.h >= 44));
    // arrasta a alça do fim para dentro da frase seguinte (12,0 a 14,8): pula para a borda
    const puxa = async (k, seg) => { const e = await p.evaluate((n) => { const r = document.querySelectorAll('.lp-pega')[n].getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }, k); const dx = seg / 24 * m.w; await toque('touchStart', e.x, e.y); for (let i = 1; i <= 12; i++) { await toque('touchMove', e.x + dx * i / 12, e.y); await dormir(16); } await toque('touchEnd'); await dormir(200); };
    await puxa(1, 1.2);
    ok('alça largada no começo da frase volta para a borda dela', (await texto(p, '.lp-corte__conta')) === 'De 0:10,6 até 0:12,0: 1,4 segundo a menos.', await texto(p, '.lp-corte__conta'));
    await puxa(1, 2.8);
    ok('passou do meio: leva a frase inteira, e diz qual', (await texto(p, '.lp-corte__leva')) === 'Leva fala junto: Farinha boa, mão boa e ninguém com pressa.' && (await texto(p, '.lp-corte__conta')) === 'De 0:11 até 0:15: 4,2 segundos a menos.', `${await texto(p, '.lp-corte__conta')} ${await texto(p, '.lp-corte__leva')}`);
    await print(p, 'mudar-trecho-fala');
    await puxa(1, -4);
    await p.locator('.lp-pega').nth(0).focus(); await p.keyboard.press('ArrowRight'); await dormir(120);
    ok('pela seta, a alça anda um décimo', (await texto(p, '.lp-corte__conta')).startsWith('De 0:10,7 até'), await texto(p, '.lp-corte__conta'));
    await botao(p, 'Tirar este trecho').tap(); await dormir(500);
    const g = await rasc(p, pid, v);
    ok('tirar: conta um trecho e vira Trazer de volta', g?.agora.trechos.length === 1 && await botao(p, 'Refazer com 1 mudança').isVisible() && await botao(p, 'Trazer de volta').isVisible() && (await p.locator('.lp-saiu').count()) === 1, JSON.stringify(g?.agora.trechos));
    await print(p, 'mudar-trecho-tirado');
    await botao(p, 'Trazer de volta').tap(); await dormir(300);
    ok('trazer de volta', (await rasc(p, pid, v)).agora.trechos.length === 0);
    // trecho que leva a logo
    const f = await p.locator('.lp-corte__fundo').boundingBox();
    await p.touchscreen.tap(f.x + f.width * 19.5 / 24, f.y + 36); await dormir(200);
    ok('pedaço com a logo: diz e não deixa tirar', (await texto(p, '.lp-corte__leva')).startsWith('A logo aparece') && await botao(p, 'Tirar este trecho').isDisabled());
    // uma frase levada por trecho aparece riscada em Fala, e volta por lá
    await p.touchscreen.tap(f.x + f.width * 5.5 / 24, f.y + 36); await dormir(200);
    await botao(p, 'Tirar este trecho').tap(); await dormir(200); await aba(p, 'Fala'); await dormir(300);
    ok('a frase que saiu com o trecho está riscada em Fala', (await riscada(p, 'B1.1.0')).fora);
    await p.locator('[data-frase="B1.1.0"] .lp-frase__txt').tap(); await dormir(150); await botao(p, 'Trazer de volta').tap(); await dormir(300);
    ok('e volta por lá', !(await riscada(p, 'B1.1.0')).fora && (await rasc(p, pid, v)).agora.trechos.length === 0);
  });

  await bloco('mudar: o que não pode', async (abre) => {
    const { pid } = await novo();
    const p = await abre({ viewport: { width: 390, height: 844 } });
    await irPara(p, pid); await abreMudar(p);
    for (const id of ['B1.0.0', 'B1.1.0', 'B2.0.0', 'B2.1.0', 'B3.0.0']) { await p.locator(`[data-frase="${id}"] .lp-frase__txt`).tap(); await dormir(120); await botao(p, 'Cortar').tap(); await dormir(120); }
    ok('dá para cortar tudo menos a que tem a logo', (await p.locator('.lp-frase[data-fora]').count()) === 5 && (await tempo(p)) === '0:06', await tempo(p));
    const o = await novo('lapis_sem_voz'); await irPara(p, o.pid); await abreMudar(p); await aba(p, 'Trecho');
    for (const [k, tecla] of [[0, 'ArrowLeft'], [1, 'ArrowRight']]) { await p.locator('.lp-pega').nth(k).focus(); for (let i = 0; i < 100; i++) await p.keyboard.press(tecla); }
    await botao(p, 'Tirar este trecho').tap(); await dormir(200);
    ok('com menos de 5 s a tela não deixa e diz', (await texto(p, '.lp-aviso')) === 'Deixe pelo menos 5 segundos de filme.' && (await tempo(p)) === '0:24', `${await texto(p, '.lp-aviso')} ${await texto(p, '.lp-corte__conta')}`);
  });

  await bloco('refazer: do rascunho ao filme novo', async (abre) => {
    const { pid, v } = await novo('lapis_aprovado');
    const p = await abre({ viewport: { width: 390, height: 844 } });
    const respostas = [];
    p.on('response', async (r) => { if (r.request().method() === 'POST' && r.url().endsWith('/mudar')) respostas.push(await r.json().catch(() => null)); });
    await irPara(p, pid); await abreMudar(p); await zerar();
    await p.locator('[data-frase="B2.0.0"] .lp-frase__txt').tap(); await dormir(150); await botao(p, 'Cortar').tap(); await dormir(200);
    await aba(p, 'Música'); await p.getByRole('radio', { name: 'Mais calma Primeira vez' }).tap();
    await aba(p, 'Velocidade'); await p.getByRole('radio').nth(1).tap(); await dormir(200);
    const t = await tempo(p);
    const b = await botao(p, 'Refazer com 3 mudanças').boundingBox();
    ok('três mudanças num filme já aprovado', Boolean(b));
    await p.touchscreen.tap(b.x + 100, b.y + 20); await p.touchscreen.tap(b.x + 100, b.y + 20);
    const saiu = await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 4000 }).then(() => true, () => false);
    ok('toque duplo: um pedido só, com as mesmas 3 mudanças, e a tela vira Editando', saiu && respostas.length === 1 && respostas[0]?.mudancas === 3 && (await contagem(pid)).mudar === 1, JSON.stringify(respostas));
    const s = respostas[0]?.duracao_prevista;
    ok('o tempo da tela é o do editor', t === `0:${String(Math.round(s)).padStart(2, '0')}` && Math.abs(s - 19 / 1.1) < 0.1, `${t} · ${s}`);
    const g = await rasc(p, pid, v);
    ok('o rascunho foi, e não conta mais', Boolean(g?.enviado) && g.id === respostas[0].id);
    await p.waitForSelector('.lp-ficha', { timeout: 15000 }); await p.waitForFunction(() => document.querySelector('video')?.readyState >= 1); await dormir(500);
    ok('ficou pronto: o filme novo entra sozinho, sem aprovação e sem rascunho velho', (await texto(p, '.lp-ficha small')) === '0:17. Veja o que foi feito' && await botao(p, 'Aprovar').isVisible() && (await p.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('ec-mudar')).length)) === 0, await texto(p, '.lp-ficha small'));
    ok('e o endereço saiu de #mudar', rota(p) === `/projetos/${pid}`, rota(p));
    await p.locator('.lp-ficha h1 button').tap(); await p.waitForSelector('[data-teste=folha-feito] li');
    ok('o que foi feito conta as mudanças', (await p.locator('[data-teste=folha-feito] .lp-lista').innerText()).includes('1 frase fora · Música: Primeira vez · Mais rápido'));
  });

  await bloco('refazer: 20 combinações no editor', async (abre) => {
    const p = await abre();
    let s = 77; const rnd = () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296; };
    await import('./ts-no-node.mjs');
    const conta = await import('../lib/mudar.ts');
    let piores = 0, iguais = 0; const ruins = [];
    for (let k = 0; k < 20; k++) {
      const { pid, v } = await novo();
      const agora = { tirar: ['B1.0.0', 'B1.1.0', 'B2.0.0', 'B2.1.0', 'B3.0.0'].filter(() => rnd() < 0.3), trechos: [[10.6, 12], [14.8, 15.6]].filter(() => rnd() < 0.4), textos: {}, musica: rnd() < 0.3 ? { sem: true } : null,
        volume: null, lugar: rnd() < 0.3 ? 'cima' : null, tamanho: null, velocidade: [null, 1.1, 1.2][Math.floor(rnd() * 3)] };
      if (!agora.tirar.length && !agora.trechos.length) agora.tirar = ['B2.0.0'];
      const base = (await motor(`/projetos/${pid}/versoes/${v}/mudar`)).base;
      await p.goto(`${B}/projetos/${pid}`);
      await p.evaluate(([k1, r]) => localStorage.setItem(k1, JSON.stringify(r)), [`ec-mudar|${pid}|${v}`, { v: 1, base, agora, historia: [], id: null, enviado: null, em: new Date().toISOString() }]);
      await p.goto(`${B}/projetos/${pid}`);
      const bt = p.getByRole('button', { name: /^Refazer com/ });
      await bt.waitFor(); await ate(async () => (await texto(p, '.lp-ficha small'))?.startsWith('Fica com'));
      const n = Number((await bt.innerText()).match(/\d+/)[0]);
      const [resp] = await Promise.all([p.waitForResponse((r) => r.url().endsWith('/mudar') && r.request().method() === 'POST'), bt.tap()]);
      const r = await resp.json();
      if (r.mudancas === n) iguais++; else ruins.push(`${k}: ${n} x ${JSON.stringify(r)}`);
      const m = { duracao: 24, velocidade: { atual: 1 }, frases: [['B1.0.0', 0.3, 4.3], ['B1.1.0', 4.3, 7], ['B2.0.0', 7, 12], ['B2.1.0', 12, 15.6], ['B3.0.0', 15.6, 18.2], ['B4.0.0', 18.2, 21.2]].map(([id, a, b]) => ({ id, leva: [a, b] })) };
      piores = Math.max(piores, Math.abs(conta.tempoFinal(m, agora) - r.duracao_prevista));
    }
    ok('o número do botão é o do editor nas 20', iguais === 20, ruins.join(' | '));
    ok('a duração prevista bate com a da tela (±0,1 s) nas 20', piores <= 0.1, `maior diferença ${piores.toFixed(3)} s`);
  });

  await bloco('refazer: quando dá errado', async (abre) => {
    let { pid, v } = await novo();
    let p = await abre({ viewport: { width: 390, height: 844 } });
    p.podeErrar = true;
    const corta = async () => { await p.locator('[data-frase="B2.0.0"] .lp-frase__txt').tap(); await dormir(150); await botao(p, 'Cortar').tap(); await dormir(200); };
    await irPara(p, pid); await abreMudar(p); await corta(); await zerar();
    await p.context().setOffline(true);
    await botao(p, 'Refazer com 1 mudança').tap(); await dormir(400);
    const id1 = (await rasc(p, pid, v))?.id;
    ok('sem internet: diz que está guardado e oferece tentar de novo', (await texto(p, '.lp-pe')) === 'Sem internet. As mudanças estão guardadas. Tentar de novo' && Boolean(id1), await texto(p, '.lp-pe'));
    await print(p, 'refazer-sem-rede');
    // a resposta se perdeu no caminho: o editor recebeu, a tela não soube
    await p.context().setOffline(false);
    let ids = [];
    p.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/mudar')) ids.push(r.postDataJSON().id); });
    await p.route('**/eventos**', (r) => r.abort());
    await p.route(`**/v1/projetos/${pid}`, (r) => r.abort());
    await p.reload(); await p.waitForSelector('.lp-abas'); await dormir(600);
    await p.route('**/mudar', async (r) => { if (r.request().method() !== 'POST') return r.continue(); await r.fetch(); await r.abort(); });
    await botao(p, 'Refazer com 1 mudança').tap(); await dormir(900);
    ok('a resposta se perdeu: a tela não sabe e oferece tentar de novo', await botao(p, 'Tentar de novo').isVisible());
    await p.unroute('**/mudar'); await p.unroute('**/eventos**'); await p.unroute(`**/v1/projetos/${pid}`);
    await botao(p, 'Tentar de novo').tap();
    await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 6000 }).catch(() => {});
    await p.waitForSelector('.lp-ficha', { timeout: 15000 });
    const vs = (await motor(`/projetos/${pid}/versoes`)).versoes.length;
    ok('tentar de novo usa o mesmo número: um filme novo só', ids.every((x) => x === id1) && ids.length === 2 && vs === 2, `${ids.length} pedidos, ${vs} filmes`);

    // o filme mudou por baixo
    ({ pid, v } = await novo()); await irPara(p, pid); await abreMudar(p); await corta(); await zerar();
    await p.route('**/eventos**', (r) => r.abort());
    await p.route(`**/v1/projetos/${pid}`, (r) => r.abort());
    await cenario(pid, 'lapis_base_mudou');
    await botao(p, 'Refazer com 1 mudança').tap(); await dormir(500);
    const pe = await texto(p, '.lp-pe');
    await dormir(1500);
    if (pe) ok('o filme já mudou: diz e oferece o novo, sem mandar de novo sozinho', pe === 'Este filme já mudou. Ver o filme novo' && (await contagem(pid)).mudar === 1, `${pe} · ${(await contagem(pid)).mudar}`);
    await p.unrouteAll();
    await botao(p, 'Ver o filme novo').tap(); await dormir(2500);
    ok('e abre o filme novo, sem mudança pendente', await botao(p, 'Aprovar').isVisible() && !(await p.locator('.lp-abas').count()));

    // o filme novo chega sozinho enquanto ele marca, e também logo depois do toque em Refazer: o que sumiu é dito
    for (const toca of [false, true]) {
      ({ pid, v } = await novo()); await irPara(p, pid); await abreMudar(p); await corta();
      if (toca) await p.route('**/mudar', async (r) => { if (r.request().method() !== 'POST') return r.continue(); await cenario(pid, 'lapis_base_mudou'); await dormir(900); await r.continue(); });
      if (toca) await botao(p, 'Refazer com 1 mudança').tap(); else await cenario(pid, 'lapis_base_mudou');
      const disse = await ate(async () => (await texto(p, '.lp-aviso')) === 'Este filme já mudou. O que você marcou era do filme de antes.', 6000);
      ok(`${toca ? 'tocou em Refazer com' : 'marcava quando saiu'} outro filme: a tela diz que as marcas eram do de antes`, disse, await texto(p, '.lp-aviso'));
      await p.unroute('**/mudar'); await p.goto(`${B}/projetos`); await dormir(5600);
    }

    // não passou na conferência
    ({ pid, v } = await novo()); await cenario(pid, 'lapis_mudanca_falhou', { proxima: true });
    await irPara(p, pid); await abreMudar(p); await corta();
    await botao(p, 'Refazer com 1 mudança').tap();
    await p.waitForSelector('.lp-app[data-tela=editando]', { timeout: 5000 });
    await p.waitForSelector('.lp-ficha', { timeout: 15000 }); await dormir(500);
    ok('não passou: a faixa diz por quê e o filme de antes continua', (await texto(p, '.lp-recado p')) === 'As mudanças não passaram: fala cortada no meio. O filme de antes continua aqui.', await texto(p, '.lp-recado p'));
    await dormir(600);
    ok('o rascunho está inteiro e pronto para outra tentativa', await botao(p, 'Refazer com 1 mudança').isVisible() && !(await botao(p, 'Aprovar').count()) && (await rasc(p, pid, v))?.id === null);
    await print(p, 'mudanca-falhou');
    await abreMudar(p);
    ok('em Mudar, a frase continua riscada', (await riscada(p, 'B2.0.0')).fora);
    // não deu para ler o que dá para mudar
    ({ pid } = await novo());
    await p.route('**/versoes/*/mudar', (r) => r.fulfill({ status: 503, contentType: 'application/json', body: '{}' }), { times: 1 });
    await irPara(p, pid); await botao(p, 'Mudar').tap(); await p.waitForSelector('.lp-painel'); await dormir(600);
    ok('o editor não respondeu: o filme continua à vista e dá para tentar de novo', (await texto(p, '.lp-painel')).startsWith('O editor não respondeu') && await p.locator('video').isVisible());
    await botao(p, 'Tentar de novo').tap(); await p.waitForSelector('.lp-abas');
    ok('tentar de novo abre as abas', true);
  });

  await bloco('pedir falando', async (abre) => {
    const { pid } = await novo();
    const p = await abre();
    await p.context().grantPermissions(['microphone'], { origin: B });
    await irPara(p, pid); await abreMudar(p);
    const outra = botao(p, 'Pedir outra coisa falando');
    await outra.scrollIntoViewIfNeeded(); await outra.tap(); await p.waitForSelector('[data-teste=folha-pedir]'); await dormir(500);
    ok('diz que escolhe as falas de novo e demora mais; sem texto não há Mandar', (await texto(p, '[data-teste=folha-pedir]')).includes('Esse pedido escolhe as falas de novo e demora mais.') && !(await botao(p, 'Mandar').count()));
    await print(p, 'pedir');
    await botao(p, 'Falar o pedido').tap(); await dormir(1600);
    ok('o microfone abre', (await texto(p, '.lp-pedir-fala p')).startsWith('Pode falar'));
    await botao(p, 'Terminar de falar').tap();
    const falou = await ate(() => p.locator('[data-teste=folha-pedir] textarea').inputValue(), 8000);
    ok('a fala vira texto à vista', (falou ?? '').length > 3, falou);
    let corpo = null; p.on('request', (r) => { if (r.url().endsWith('/reprovar')) corpo = r.postDataJSON(); });
    await botao(p, 'Mandar').tap(); await p.waitForSelector('.lp-app[data-tela=editando], .lp-app[data-tela=pedir]', { timeout: 6000 }).catch(() => {});
    ok('Mandar vai como pedido deste filme, sem virar regra', corpo?.motivo === falou && corpo?.vira_regra === false, JSON.stringify(corpo));
    // com mudança pendente, primeiro refaz
    const o = await novo(); await irPara(p, o.pid); await abreMudar(p);
    await p.locator('[data-frase="B1.1.0"] .lp-frase__txt').tap(); await dormir(150); await botao(p, 'Cortar').tap(); await dormir(300);
    await outra.scrollIntoViewIfNeeded(); await outra.tap(); await dormir(500);
    ok('com mudança marcada, a folha manda refazer primeiro', (await texto(p, '[data-teste=folha-pedir]')).includes('Mande refazer com ela primeiro') && !(await p.locator('[data-teste=folha-pedir] .lp-mic').count()));
  });

  await bloco('filme antigo e filme sem voz', async (abre) => {
    let { pid } = await novo('lapis_sem_edicao');
    const p = await abre();
    await irPara(p, pid); await dormir(300);
    ok('sem a edição guardada: Pedir mudança no lugar de Mudar', await botao(p, 'Pedir mudança').isVisible() && !(await botao(p, 'Mudar').count()));
    await botao(p, 'Pedir mudança').tap(); await dormir(500);
    ok('e abre a folha de pedido', await p.locator('[data-teste=folha-pedir] .lp-mic').isVisible());
    ({ pid } = await novo('lapis_sem_voz'));
    await irPara(p, pid); await abreMudar(p);
    ok('sem voz: sem Fala e sem Legenda, abre em Música', (await p.getByRole('tab').allInnerTexts()).join() === 'Música,Velocidade,Trecho' && await p.getByRole('tab', { name: 'Música' }).getAttribute('aria-selected') === 'true');
    ok('pedir falando continua à mão', await botao(p, 'Pedir outra coisa falando').count() === 1);
    await aba(p, 'Trecho'); ok('trecho sem voz não vem com o filme inteiro', (await texto(p, '.lp-corte__conta')).includes('segundo'), await texto(p, '.lp-corte__conta'));
  });

  await bloco('letra do celular aumentada', async (abre) => {
    const { pid } = await novo();
    const p = await abre({ colorScheme: 'dark' });
    await irPara(p, pid); await abreMudar(p);
    // a letra 35% maior em tudo, como o celular faz: cada tamanho calculado vira o dele vezes 1,35
    const cresce = () => p.evaluate(() => { const l = [...document.querySelectorAll('.lp-app *')].filter((e) => !e.closest('svg') && !e.dataset.cresceu).map((e) => [e, parseFloat(getComputedStyle(e).fontSize)]); for (const [e, t] of l) { e.style.fontSize = `${t * 1.35}px`; e.dataset.cresceu = '1'; } });
    const maus = [];
    for (const a of ['Legenda', 'Música', 'Velocidade', 'Trecho', 'Fala']) {
      const t = p.getByRole('tab', { name: a }); await t.scrollIntoViewIfNeeded(); await t.tap(); await dormir(200); await cresce(); await dormir(150);
      const x = await p.evaluate(() => {
        const r = (e) => e.getBoundingClientRect(), abas = [...document.querySelectorAll('.lp-abas button')];
        const largura = (e) => { const g = document.createRange(); g.selectNodeContents(e); return Math.max(...[...g.getClientRects()].map((c) => c.right)) - Math.min(...[...g.getClientRects()].map((c) => c.left)); };
        return { emcima: abas.some((b) => largura(b) > r(b).width + 1), lateral: document.documentElement.scrollWidth > innerWidth || document.querySelector('.lp-rolo').scrollWidth > document.querySelector('.lp-rolo').clientWidth,
          fora: [...document.querySelectorAll('.lp-trio button, .lp-opcoes button')].filter((b) => r(b).right > innerWidth + 1 || r(b).left < -1 || b.scrollWidth > b.clientWidth + 1).map((b) => b.textContent) };
      });
      if (x.emcima || x.lateral || x.fora.length) maus.push(`${a} ${JSON.stringify(x)}`);
      if (a === 'Legenda') await print(p, 'letra-grande');
    }
    ok('letra 35% maior: nome de aba não cobre o outro e nenhuma opção sai da tela', maus.length === 0, maus.join(' | '));
  });

  await bloco('medida, contraste e movimento', async (abre) => {
    const { pid } = await novo();
    for (const [w, h] of [[390, 664], [360, 640], [320, 568], [390, 844], [1440, 900]]) for (const tema of ['light', 'dark']) {
      const p = await abre({ viewport: { width: w, height: h }, colorScheme: tema, isMobile: w < 1000, hasTouch: w < 1000 });
      const vai = (l) => (w < 1000 ? l.tap() : l.click());
      await irPara(p, pid);
      const olha = () => p.evaluate(() => {
        const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
        const cor = (s) => { const n = (s.match(/[\d.]+/g) ?? []).map(Number); return n.length === 4 && n[3] === 0 ? null : n.slice(0, 3); };
        const fundo = (e) => { for (let x = e; x; x = x.parentElement) { const c = cor(getComputedStyle(x).backgroundColor); if (c) return c; } return [255, 255, 255]; };
        const raiz = document.querySelector('.lp-folha') ?? document.querySelector('.lp-app');
        const ve = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
        const nome = (e) => (e.textContent || e.ariaLabel || e.className).slice(0, 24);
        const alvo = [...raiz.querySelectorAll('button,a,textarea,input')].filter(ve).filter((e) => { const r = e.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5; }).map(nome);
        const ruins = [], pequenos = [], cortados = [];
        for (const e of raiz.querySelectorAll('*')) {
          if (!ve(e) || e.closest('svg,:disabled,.lp-so-leitor,.lp-aviso') || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
          const s = getComputedStyle(e), a = lum(cor(s.color)), b = lum(fundo(e)), c = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), t = parseFloat(s.fontSize);
          if (c < (t >= 24 || (t >= 18.66 && s.fontWeight >= 700) ? 3 : 4.5)) ruins.push(`${nome(e)} ${c.toFixed(1)}`);
          if (t < (innerWidth < 360 && e.closest('.lp-abas') ? 13 : 15)) pequenos.push(`${nome(e)} ${t}`);
          if (e.closest('button,a') && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline') cortados.push(nome(e));
        }
        const t = raiz.innerText + [...raiz.querySelectorAll('[aria-label]')].map((e) => e.ariaLabel).join(' ');
        return { lateral: document.documentElement.scrollWidth > innerWidth || [...document.querySelectorAll('.lp-rolo')].some((x) => x.scrollWidth > x.clientWidth), alvo, ruins, pequenos, cortados,
          tirar: (() => { const b = document.querySelector('.lp-painel--trecho > .lp-botao'); return !b || innerHeight < 640 || b.getBoundingClientRect().bottom <= document.querySelector('.lp-pe').getBoundingClientRect().top; })(),
          jargao: t.match(/\bv\d+\b|\bEDL\b|\bQA\b|\brender\b|\bmotor\b|\bAPI\b/gi) ?? [], vez: [...raiz.querySelectorAll('.lp-botao--vez')].filter(ve).length,
          filme: (() => { const r = document.querySelector('video').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.height > (innerHeight <= 700 ? 150 : 180); })() };
      });
      const telas = [['filme', async () => {}], ['mudar', async () => { await vai(botao(p, 'Mudar')); await p.waitForSelector('.lp-abas'); await dormir(700); }]];
      for (const a of ['Música', 'Legenda', 'Velocidade', 'Trecho']) telas.push([a, async () => { await vai(p.getByRole('tab', { name: a })); await dormir(150); }]);
      telas.push(['refazer', async () => { await vai(p.getByRole('tab', { name: 'Fala' })); await vai(p.locator('[data-frase="B2.0.0"] .lp-frase__txt')); await dormir(150); await vai(botao(p, 'Cortar')); await dormir(700); }]);
      const maus = [];
      for (const [nome, chega] of telas) {
        await chega();
        const x = await olha();
        if (x.lateral || x.alvo.length || x.ruins.length || x.pequenos.length || x.cortados.length || x.jargao.length || x.vez > 1 || !x.filme || !x.tirar) maus.push(`${nome} ${JSON.stringify(x)}`);
        if (['filme', 'mudar', 'Trecho', 'refazer'].includes(nome) && (w === 390 || w === 320 || w === 1440)) await print(p, `m-${nome.toLowerCase()}-${w}x${h}-${tema}`);
      }
      ok(`${w}x${h} ${tema}: filme à vista, sem rolagem lateral, 44 px, contraste, letra, uma âmbar, sem jargão`, maus.length === 0, maus.join('\n        ').slice(0, 1500));
      await p.evaluate(() => localStorage.clear());
    }
    const p = await abre({ reducedMotion: 'reduce', viewport: { width: 390, height: 844 } });
    await irPara(p, pid); await abreMudar(p);
    await p.locator('[data-frase="B2.0.0"] .lp-frase__txt').tap(); await dormir(100); await botao(p, 'Cortar').tap(); await dormir(60);
    const mv = await p.evaluate(() => ({ linhas: [...document.querySelectorAll('[data-frase="B2.0.0"] .lp-risco g')].map((g) => Math.round(parseFloat(g.firstChild.style.strokeDasharray))), longas: document.getAnimations().filter((a) => a.effect.getTiming().duration > 1).length }));
    ok('movimento reduzido: o risco nasce inteiro e nada anima', mv.linhas.length > 0 && mv.linhas.every((x) => x === 100) && mv.longas === 0, JSON.stringify(mv));
  });
} finally { await nav.close(); fim(); }
console.log(falhas ? `\n${falhas} falha(s).` : '\nFilme e Mudar: tudo certo.');
process.exit(falhas ? 1 : 0);
