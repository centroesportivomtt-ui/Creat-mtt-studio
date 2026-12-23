#!/usr/bin/env node
// O caminho inteiro nas telas do lápis (?tela=lapis), de uma vez só e sem recarregar: Filmes → Pedir → Editando → Filme → Mudar →
// Editando → Filme → Aprovar → mandar ao cliente. As telas têm cada uma o seu aceite; aqui se prova que elas se encaixam.
//   node scripts/aceite-lapis-fluxo.mjs [--manter] [--sem-build] [--escuro]
//   ACEITE_DIR = pasta de trabalho · ACEITE_PORTA_WEB · ACEITE_PORTA_MOTOR · ACEITE_CENAS = pasta com 0.png…12.png (cenas 9:16, as da
//   maquete) · ACEITE_PRINTS = onde deixar os prints (390x844, 2x). Conteúdo de exemplo, no motor falso: nada é gasto.
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { randomBytes, scryptSync } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SEM_BUILD = process.argv.includes('--sem-build'), MANTER = SEM_BUILD || process.argv.includes('--manter');
const ESCURO = process.argv.includes('--escuro'), FIM = ESCURO ? '-escuro' : '';
const DIR = process.env.ACEITE_DIR || path.join(process.env.TMPDIR || '/tmp', `lapis-fluxo-${process.pid}`);
const SITE = path.join(DIR, 'site'), DADOS = path.join(DIR, 'dados'), ARM = path.join(DADOS, 'armazenamento');
const PRINTS = process.env.ACEITE_PRINTS || path.join(WEB, '.verificacao', 'lapis-fluxo');
const CENAS = process.env.ACEITE_CENAS;
const PW = Number(process.env.ACEITE_PORTA_WEB || 3074), PM = Number(process.env.ACEITE_PORTA_MOTOR || 8874);
const B = `http://127.0.0.1:${PW}`, M = `http://127.0.0.1:${PM}`;
const SENHA = `t-${randomBytes(6).toString('hex')}`, TOKEN = randomBytes(18).toString('base64url'), sal = randomBytes(16);
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
let falhas = 0;
const ok = (nome, passou, d = '') => { if (!passou) falhas++; console.log(`${passou ? 'ok   ' : 'FALHA'} ${nome}${d !== '' ? ` — ${d}` : ''}`); };

for (const u of [B, M]) if (await fetch(u).then(() => true, () => false)) { console.log(`${u} já está em uso: escolha outra com ACEITE_PORTA_WEB ou ACEITE_PORTA_MOTOR`); process.exit(1); }
const filhos = [];
const fim = () => { for (const p of filhos) { try { process.kill(-p.pid, 'SIGTERM'); } catch { /* já saiu */ } } if (!MANTER) fs.rmSync(DIR, { recursive: true, force: true }); };
for (const s of ['SIGINT', 'SIGTERM']) process.once(s, () => { fim(); process.exit(130); });
if (!SEM_BUILD) {
  fs.rmSync(SITE, { recursive: true, force: true });
  fs.mkdirSync(DIR, { recursive: true });
  fs.cpSync(WEB, SITE, { recursive: true, filter: (f) => !/\/(node_modules|\.next|\.verificacao)(\/|$)/.test(f.slice(WEB.length)) });
  fs.symlinkSync(path.join(WEB, 'node_modules'), path.join(SITE, 'node_modules'));
} else fs.copyFileSync(path.join(WEB, 'scripts/motor-falso.mjs'), path.join(SITE, 'scripts/motor-falso.mjs'));
fs.rmSync(DADOS, { recursive: true, force: true });
const env = { ...process.env, NEXT_TELEMETRY_DISABLED: '1', EDITOR_DADOS: DADOS, MOTOR_URL: M, MOTOR_TOKEN: TOKEN, MOTOR_FALSO_PORTA: String(PM), MOTOR_FALSO_PASSO_MS: '350', EDITOR_ENVIO_PARTE_MB: '5',
  EDITOR_SENHA_HASH: ['scrypt', 32768, 8, 1, sal.toString('base64'), scryptSync(SENHA, sal, 32, { N: 32768, r: 8, p: 1, maxmem: 64 << 20 }).toString('base64')].join(':'), EDITOR_SEGREDO_SESSAO: randomBytes(32).toString('base64url') };
const next = 'node_modules/next/dist/bin/next';
const comp = SEM_BUILD ? { status: 0, stdout: '', stderr: '' } : spawnSync('nice', ['-n', '5', 'node', next, 'build'], { cwd: SITE, env, encoding: 'utf8' });
if (comp.status !== 0) { console.log((comp.stdout + comp.stderr).slice(-3000)); fim(); process.exit(1); }
process.on('exit', () => { for (const p of filhos) { try { process.kill(-p.pid, 'SIGTERM'); } catch { /* já saiu */ } } });
const sobe = (nome, a) => { const l = fs.openSync(path.join(DIR, `${nome}.log`), 'w'); filhos.push(spawn('node', a, { cwd: SITE, env, stdio: ['ignore', l, l], detached: true })); };
sobe('motor', ['scripts/motor-falso.mjs']); sobe('web', [next, 'start', '-p', String(PW), '-H', '127.0.0.1']);
for (const u of [`${M}/v1/saude`, `${B}/entrar`]) for (let i = 0; i < 160; i++) { if (await fetch(u).then((r) => r.status < 500, () => false)) break; await dormir(250); }

// o ffmpeg daqui prende este processo e a conexão guardada morre: a primeira tentativa em cima dela pode falhar
const motor = async (rota, corpo, vez = 0) => { try { return await (await fetch(`${M}/v1/${rota}`, { headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, ...(corpo === undefined ? {} : { method: 'POST', body: JSON.stringify(corpo) }) })).json(); } catch (e) { if (vez) throw e; await dormir(200); return motor(rota, corpo, 1); } };
const cena = (projeto, cenario, extra = {}) => motor('_falso/cenario', { projeto, cenario, ...extra });
const conta = async (pid) => (await motor(`_falso/contagem?projeto=${pid}`)).total;
const ff = (...a) => execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', ...a]);

// ---------- material: as cenas da maquete viram vídeo de verdade; sem elas, cores ----------
const MAT = path.join(DADOS, 'material'), AMO = path.join(ARM, '_amostras'), DER = path.join(ARM, 'derivados', '_vestido');
for (const d of [MAT, AMO, DER]) fs.mkdirSync(d, { recursive: true });
const entra = (i, d) => (CENAS ? ['-loop', '1', '-t', String(d), '-r', '30', '-i', path.join(CENAS, `${i}.png`)] : ['-f', 'lavfi', '-t', String(d), '-i', `color=c=${['maroon', 'orange', 'brown', 'tan', 'gray', 'teal', 'navy', 'olive', 'green', 'red', 'lime', 'gray', 'pink'][i]}:s=540x960:r=30`]);
const CORTE = 'scale=540:960:force_original_aspect_ratio=increase,crop=540:960,setsar=1,format=yuv420p';
const bruto = (nome, i, d) => { const f = path.join(MAT, nome); ff(...entra(i, d), '-vf', CORTE, '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '15', '-movflags', '+faststart', f); return f; };
const BRUTOS = [bruto('VID_0512.mp4', 3, 48), bruto('VID_0530.mp4', 1, 22), bruto('VID_0541.mp4', 2, 31)];
const quadro = (i) => { const k = `derivados/_vestido/${i}.jpg`; if (!fs.existsSync(path.join(ARM, k))) ff(...entra(i, 0.1), '-vf', CORTE, '-frames:v', '1', path.join(ARM, k)); return k; };
/** a amostra de 24 s do motor falso: as cenas da padaria, com a fala escrita no vídeo (a legenda de verdade também vem gravada) */
function amostra() {
  const partes = [[0, 4.3], [1, 2.7], [3, 5], [2, 3.6], [4, 2.6], [5, 5.8]];
  const fonte = path.resolve(WEB, '../../packages/kit/assets/fonts/static_MontserratBlack.ttf');
  const FALAS = [[0.3, 3.9, 'Cinco da manhã. A cidade dorme e o forno já tá quente.'], [4.3, 6.8, 'Aqui sai pão de hora em hora.'], [7, 10.6, 'Esse mês o horário mudou por causa da reforma.'], [12, 14.8, 'Farinha boa, mão boa e ninguém com pressa.'], [15.6, 18, 'Quem prova uma vez volta no outro dia.'], [18.2, 21.2, 'Passa aqui cedo. O primeiro café é por nossa conta.']];
  const letras = FALAS.flatMap(([a, b, t]) => { const p = t.split(' '), n = Math.ceil(p.length / 2), d = (b - a) / n; return Array.from({ length: n }, (_, k) => [a + k * d, a + (k + 1) * d, p.slice(k * 2, k * 2 + 2).join(' ').toUpperCase()]); });
  const escreve = letras.map(([a, b, t], k) => { const f = path.join(MAT, `l${k}.txt`); fs.writeFileSync(f, t); return `drawtext=fontfile='${fonte}':textfile='${f}':fontsize=46:fontcolor=white:shadowcolor=black@0.7:shadowx=0:shadowy=3:x=(w-tw)/2:y=h*0.66:enable='between(t,${a.toFixed(2)},${b.toFixed(2)})'`; }).join(',');
  const f = path.join(AMO, 'lapis_24s.mp4');
  ff(...partes.flatMap(([i, d]) => entra(i, d)), '-f', 'lavfi', '-t', '24', '-i', 'sine=frequency=220:sample_rate=48000',
    '-filter_complex', `${partes.map((_, i) => `[${i}]${CORTE}[s${i}]`).join(';')};${partes.map((_, i) => `[s${i}]`).join('')}concat=n=6,${escreve}[v]`,
    '-map', '[v]', '-map', '6:a', '-c:v', 'libx264', '-preset', 'veryfast', '-g', '15', '-c:a', 'aac', '-t', '24', '-movflags', '+faststart', f);
  ff('-i', f, '-vf', 'fps=1,scale=90:160,tile=24x1', '-frames:v', '1', path.join(AMO, 'lapis_fita.jpg'));
}
amostra();
const LOGO = path.join(MAT, 'logo.png'); ff('-f', 'lavfi', '-i', 'color=c=0x9A4A12:s=800x800', '-frames:v', '1', LOGO);

// ---------- os filmes que já estão lá, como na maquete ----------
const criar = async (nome, qual, capa, extra = {}) => {
  const id = (await motor('projetos', { nome, nome_auto: true })).id, r = qual === 'andando' ? null : await cena(id, qual);
  await cena(id, 'lapis_vestir', { titulo: nome, quadros: [quadro(capa)], ...extra });
  if (r?.versao) fs.copyFileSync(path.join(ARM, quadro(capa)), path.join(ARM, 'saidas', id, r.versao, 'capa.jpg'));
  await dormir(1050);
  return id;
};
const dia = (n) => new Date(Date.now() - n * 864e5).toISOString();
await criar('Café passado', 'lapis_aprovado', 5, { aprovado_em: dia(14) }); await criar('A cadeira', 'lapis_aprovado', 6, { aprovado_em: dia(11) });
await criar('Três bolas', 'lapis_aprovado', 12, { aprovado_em: dia(5) }); await criar('Sábado tem feira', 'lapis_aprovado', 9, { aprovado_em: dia(1) });
const farol = await criar('Liga o farol', 'andando', 11); await cena(farol, 'lapis_editando', { etapa: 'direcao' });
await criar('Corte na régua', 'lapis_pronto', 8);

// ---------- o celular ----------
fs.mkdirSync(PRINTS, { recursive: true });
const chrome = ['/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find((f) => fs.existsSync(f));
const nav = await chromium.launch({ env: { ...process.env, LC_ALL: 'C.UTF-8' }, ...(chrome ? { executablePath: chrome } : {}), args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
const c = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'pt-BR', timezoneId: 'America/Bahia', colorScheme: ESCURO ? 'dark' : 'light' });
await c.grantPermissions(['microphone'], { origin: B });
// o Chrome sem janela não tem aviso no celular: aqui ele responde como um que ainda não foi perguntado
await motor('_falso/avisos', { ligado: true });
await c.addInitScript(() => {
  const perm = { v: 'default' }; let sub = null;
  const nova = () => ({ endpoint: 'https://push.exemplo/abc123', options: {}, toJSON: () => ({ keys: { p256dh: 'a'.repeat(87), auth: 'b'.repeat(22) } }), unsubscribe: async () => { sub = null; return true; } });
  Object.defineProperty(window, 'Notification', { value: class { static get permission() { return perm.v; } static async requestPermission() { perm.v = 'granted'; return 'granted'; } }, configurable: true });
  const reg = { active: {}, pushManager: { getSubscription: async () => sub, subscribe: async () => (sub = nova()) } };
  Object.defineProperty(navigator, 'serviceWorker', { value: { register: async () => reg, getRegistration: async () => reg, ready: Promise.resolve(reg) }, configurable: true });
});
// as telas por que a página passou, na ordem
await c.addInitScript(() => { window.__telas = []; const v = () => { const t = document.querySelector('.lp-app')?.dataset.tela; if (t && window.__telas.at(-1) !== t) window.__telas.push(t); };
  new MutationObserver(v).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-tela'] }); });
const p = await c.newPage();
p.setDefaultTimeout(12000);
const erros = [];
p.on('console', (m) => m.type() === 'error' && erros.push(m.text())); p.on('pageerror', (e) => erros.push(String(e)));
p.on('response', (r) => r.status() >= 400 && erros.push(`${r.status()} ${r.url()}`));
const T = (n) => `[data-teste=${n}]`;
const foto = async (n) => { await p.evaluate(() => Promise.all([...document.images].filter((i) => i.loading !== 'lazy').map((i) => i.decode().catch(() => {})))); await p.screenshot({ path: path.join(PRINTS, `${n}${FIM}.png`) }); };
const tela = (n, ms = 20000) => p.waitForSelector(`.lp-app[data-tela=${n}]`, { timeout: ms }).then(() => true, () => false);
const botao = (nome) => p.getByRole('button', { name: nome, exact: typeof nome === 'string' });
const diz = (sel) => p.locator(sel).first().innerText().then((t) => t.replace(/\s+/g, ' ').trim(), () => '');
const vira = (fn, arg, ms = 9000) => p.waitForFunction(fn, arg, { timeout: ms, polling: 60 }).then(() => true, () => false);
const semFolha = () => p.waitForSelector('.lp-folha', { state: 'detached', timeout: 4000 }).then(() => true, () => false);

try {
  await p.goto(`${B}/projetos?tela=lapis`);
  await p.fill('input[name=usuario]', 'Marcos Creat'); await p.fill('input[name=senha]', SENHA); await p.click('main button[type=submit]');
  ok('entrou pela senha e caiu na tela nova', await tela('filmes'));
  await vira(() => /Sai às/.test(document.querySelector('[data-grupo=andando]')?.innerText ?? '')); await dormir(500);
  ok('Filmes: um esperando, um saindo com a hora, os aprovados com o dia', (await diz('.lp-filmes h1')) === 'Tem um filme esperando você' && /Sai às \d+h\d\d/.test(await diz('[data-grupo=andando]')) && /Ontem/.test(await diz('.lp-filmes')), await diz('.lp-filmes'));
  await foto('filmes');
  await p.evaluate(() => { window.__mesma = true; });

  // ---------- Pedir ----------
  const [f] = await Promise.all([p.waitForEvent('filechooser'), p.tap(T('novo-filme'))]);
  const cdp = await c.newCDPSession(p); await cdp.send('Network.enable');
  const lento = (kbps) => cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: kbps ? kbps * 1024 : -1 });
  await lento(35); await f.setFiles(BRUTOS);
  ok('escolheu os vídeos: Pedir abre com eles subindo', await tela('pedir') && await vira(() => document.querySelectorAll('.lp-video__tempo').length === 3) && /Enviando/.test(await diz(T('envio'))), await diz(T('envio')));
  await p.waitForURL(/\/projetos\/p_/); const pid = p.url().split('/').pop();
  await cena(pid, 'lapis_vestir', { titulo: 'Pão quente às cinco', quadros: [quadro(1), quadro(3), quadro(2)] });
  await foto('pedir-vazio');
  await p.tap(T('escrever')); await p.fill('.lp-dito textarea', 'Quero um vídeo curto, com cara de madrugada, chamando o pessoal pra tomar café aqui cedo.'); await p.tap(T('escrever'));
  await botao(/Para quem/).tap(); await p.waitForSelector(T('folha-quem')); await dormir(450); await foto('pedir-cliente');
  await p.tap(T('cliente-novo')); await p.fill(T('cliente-nome'), 'Padaria Trigal'); await p.setInputFiles(`${T('mandar-logo')} input`, LOGO);
  ok('cliente novo com logo, sem sair da tela', await semFolha() && /Padaria Trigal/.test(await diz('.lp-linhas')) && (await p.evaluate(() => window.__mesma)), await diz('.lp-linhas'));
  await botao(/Tamanho e jeito/).tap(); await p.waitForSelector(T('folha-jeito')); await dormir(450); await foto('pedir-jeito'); await p.goBack();
  ok('o voltar do celular fecha só a folha', await semFolha() && await tela('pedir'));
  await dormir(400); await foto('pedir');
  await p.tap(T('comecar')); await vira(() => document.querySelector('[data-teste=comecar]').textContent === 'Esperando os vídeos');
  ok('Começar com vídeo subindo espera por ele', !(await conta(pid))['fechar-envio'] && (await conta(pid)).pedido === 1);
  await motor('_falso/segurar', { ligado: true });          // a edição começa e espera na porta da primeira etapa
  await lento(null);

  // ---------- Editando ----------
  ok('chegaram: começa sozinho e vira Editando', await tela('editando', 40000) && (await p.evaluate(() => window.__mesma)));
  await cena(pid, 'lapis_editando', { etapa: 'direcao' }); await motor('_falso/segurar', { ligado: false });
  ok('Editando: a hora, o pedido dele e as falas, ainda sem risco', await vira(() => document.querySelectorAll('.lp-roteiro__fala').length === 9 && /\d+h\d\d/.test(document.querySelector('.lp-ao-lado').innerText), null, 25000) && /Quero um vídeo curto/.test(await diz('.lp-ao-lado')) && !(await p.locator('.lp-risco').count()), await diz('.lp-ao-lado'));
  await dormir(900); await foto('editando-falas');
  await cena(pid, 'lapis_editando', { etapa: 'portao' });
  ok('a escolha chegou: o lápis risca as 3 que ficam de fora, ainda em «Escolhendo as melhores falas»', await vira(() => document.querySelectorAll('.lp-riscavel .lp-risco').length === 3 && /Escolhendo as melhores falas/.test(document.querySelector('.lp-agora').innerText), null, 15000), await diz('.lp-agora'));
  await dormir(500); await foto('editando');
  // o voltar do celular: Filmes sai da memória do navegador, com o filme como estava antes de Começar, e tem de se corrigir sozinha
  await p.goBack(); await tela('filmes');
  ok('voltar do celular durante a edição: Filmes mostra que ele está sendo editado', await vira((id) => { const e = document.querySelector(`[data-filme="${id}"]`); return e?.dataset.grupo === 'andando' && /Sai às/.test(e.innerText); }, pid, 6000), await diz(`[data-filme="${pid}"]`));
  await p.goForward(); await tela('editando');
  await cena(pid, 'lapis_editando', { etapa: null });

  // ---------- Filme ----------
  ok('ficou pronto: vira Filme sozinho, sem recarregar', await tela('filme', 30000) && (await p.evaluate(() => window.__mesma)));
  await vira(() => document.querySelector('video')?.readyState >= 2); await dormir(500); await foto('filme-parado');
  await botao('Tocar o filme').tap(); await p.evaluate(() => { document.querySelector('video').currentTime = 13.4; }); await dormir(900); await foto('filme');
  ok('toca com som', await p.evaluate(() => { const v = document.querySelector('video'); return !v.paused && !v.muted && v.currentTime > 13; }));
  await botao('Pausar o filme').tap(); await p.locator('.lp-ficha h1 button').tap(); await p.waitForSelector(T('folha-feito')); await dormir(600); await foto('filme-feito');
  await p.goBack(); await semFolha();

  // ---------- Mudar ----------
  await botao('Mudar').tap(); await p.waitForSelector('.lp-abas'); await dormir(700);
  ok('Mudar abre no mesmo filme', await tela('mudar') && /#mudar$/.test(p.url()));
  await p.getByRole('tab', { name: 'Música' }).tap(); await dormir(250); await p.getByRole('radio', { name: /Primeira vez/ }).tap(); await dormir(300); await foto('mudar-musica');
  for (const [a, n] of [['Legenda', 'mudar-legenda'], ['Velocidade', 'mudar-velocidade'], ['Trecho', 'mudar-trecho']]) { await p.getByRole('tab', { name: a }).tap(); await dormir(450); await foto(n); }
  await p.getByRole('tab', { name: 'Fala' }).tap(); await dormir(300);
  const caixa = await p.evaluate(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('[data-frase="B2.0.0"] .lp-frase__txt > span')); const l = r.getClientRects()[0]; return { x: l.left, y: l.top + l.height / 2, w: l.width }; });
  const dedo = (type, x) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y: caixa.y }] });
  await dedo('touchStart', caixa.x + 20); for (let i = 1; i <= 14; i++) { await dedo('touchMove', caixa.x + 20 + caixa.w * 0.05 * i); await dormir(16); if (i === 8) await foto('mudar-riscando'); } await dedo('touchEnd');
  ok('o dedo risca a frase e o tempo cai', await vira(() => document.querySelector('[data-frase="B2.0.0"]')?.hasAttribute('data-fora') && document.querySelector('.lp-tempo .lp-so-leitor')?.textContent === '0:19'), await diz('.lp-ao-lado'));
  await p.evaluate(() => { document.querySelector('video').currentTime = 12.4; }); await p.locator('.lp-redondo').tap(); await dormir(1100); await foto('mudar');
  ok('duas mudanças no botão', await botao('Refazer com 2 mudanças').isVisible());
  const url = p.url();
  await p.goBack(); ok('voltar sai de Mudar e fica no Filme, com o rascunho guardado', await tela('filme') && await botao('Refazer com 2 mudanças').isVisible() && !(await botao('Aprovar').count()), `${url} → ${p.url()}`);
  await dormir(600); await foto('filme-pendente');
  await cena(pid, 'lapis_editando', { etapa: 'montagem' });
  await botao('Refazer com 2 mudanças').tap();
  ok('Refazer: vira Editando com as mudanças dele', await tela('editando') && await vira(() => /1 frase cortada\. Música mais calma/.test(document.querySelector('.lp-ao-lado')?.innerText ?? '')), await diz('.lp-ao-lado'));
  await vira(() => document.querySelector('[data-teste=filme-de-antes] video')?.readyState >= 1);
  ok('refazendo: o filme pequeno já pula o pedaço que saiu', await p.evaluate(async () => { const v = document.querySelector('[data-teste=filme-de-antes] video'); v.currentTime = 6.6; let dentro = 0; const fim = Date.now() + 1500; while (Date.now() < fim) { if (v.currentTime > 7.45 && v.currentTime < 11.8) dentro++; await new Promise((r) => setTimeout(r, 40)); } return dentro === 0 && v.currentTime >= 11.9; }));
  await vira(() => /Montando/.test(document.querySelector('.lp-papel')?.innerText ?? ''), null, 15000); await dormir(700); await foto('editando-mudanca');
  await cena(pid, 'lapis_editando', { etapa: null });
  ok('refeito: volta ao Filme com o tempo novo e sem mudança pendente', await tela('filme', 30000) && await vira(() => /0:19/.test(document.querySelector('.lp-ficha')?.innerText ?? '')) && await botao('Aprovar').isVisible(), await diz('.lp-ficha'));

  // ---------- Aprovar ----------
  await dormir(500); await botao('Aprovar').tap(); await dormir(1100); await foto('filme-aprovando');
  await botao('Desfazer a aprovação').tap(); await dormir(8400);
  ok('desfez no prazo: nada foi entregue', !(await conta(pid)).aprovar && await botao('Aprovar').isVisible());
  await botao('Aprovar').tap(); await dormir(9200);
  ok('deixou valer: uma aprovação', (await conta(pid)).aprovar === 1, JSON.stringify(await conta(pid)));
  await botao('Mandar para o cliente').tap(); await p.waitForSelector(T('folha-cliente')); await dormir(500); await foto('filme-cliente');
  await p.goBack(); await semFolha(); await p.getByRole('link', { name: 'Filmes' }).tap(); await tela('filmes');
  ok('em Filmes, ele já está entre os aprovados', await vira((id) => document.querySelector(`[data-filme="${id}"]`)?.dataset.grupo === 'aprovado', pid), await diz(`[data-filme="${pid}"]`));
  await p.goBack(); ok('o voltar do celular volta ao Filme', await tela('filme'));
  ok('o caminho inteiro sem recarregar a página', await p.evaluate(() => window.__mesma === true));
  // aprovado, mudado e refeito: o filme novo ainda não foi aprovado, e o voltar do celular não pode mostrar o de antes
  await botao('Mudar').tap(); await p.waitForSelector('.lp-abas'); await dormir(600); await p.getByRole('tab', { name: 'Velocidade' }).tap(); await dormir(250); await p.getByRole('radio', { name: /Um pouco mais rápido/ }).tap(); await dormir(300);
  ok('refazer diz quanto custa a conferência', /Conferir o filme novo custa uns US\$ 0,03\./.test(await diz('.lp-pe')), await diz('.lp-pe')); await foto('mudar-custo');
  await botao('Refazer com 1 mudança').tap(); await tela('editando');
  ok('o filme refeito espera a aprovação dele', await tela('filme', 30000) && await vira(() => [...document.querySelectorAll('.lp-ficha button')].some((x) => x.textContent === 'Aprovar')));
  await p.goBack(); if (!(await tela('filmes', 1500))) { await p.goBack(); await tela('filmes'); }
  ok('voltar do celular: Filmes mostra o novo «Pronto para ver», com ele, e não o aprovado', await vira((id) => { const e = document.querySelector(`[data-filme="${id}"]`); return e?.dataset.grupo === 'comvoce' && /Pronto para ver/.test(e.textContent); }, pid, 6000) && /esperando você/.test(await diz('.lp-filmes h1')), `${await p.getAttribute(`[data-filme="${pid}"]`, 'data-grupo')} · ${await diz('.lp-filmes h1')}`);
  await p.goto(`${B}/projetos/${pid}`); await tela('filme'); await dormir(1800);
  ok('abrir o filme pronto mostra só o Filme: a história antiga não passa pela tela', (await p.evaluate(() => window.__telas.join())) === 'filme', await p.evaluate(() => window.__telas.join()));
  ok('nenhum erro no console e nenhuma resposta 4xx ou 5xx', erros.length === 0, erros.slice(0, 5).join(' | '));
} catch (e) { ok('percorreu até o fim', false, String(e).split('\n').slice(0, 4).join(' ')); await p.screenshot({ path: path.join(PRINTS, 'parou-aqui.png') }).catch(() => {}); if (erros.length) console.log(erros.slice(0, 5)); }
await nav.close(); fim();
console.log(falhas ? `${falhas} falha(s)` : 'O caminho inteiro: tudo certo'); process.exit(falhas ? 1 : 0);
