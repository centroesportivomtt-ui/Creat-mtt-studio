// Aceite de 09/12 no site: (1) "Comentar aqui" no player (o instante preso na mensagem, as sugestões que só preenchem, a etiqueta
// no fio que leva o player ao ponto), (2) avisos no celular (Web Push) nos estados que dá para simular no Chromium e (3) o selo
// "ajuste direto" na origem da versão. Roda contra o motor falso (scripts/motor-falso.mjs). Chamado pelo aceite.mjs depois do
// aceite da onda 4; também roda sozinho:
//   ACEITE_BASE=… ACEITE_MOTOR=… MOTOR_TOKEN=… ACEITE_SENHA=… EDITOR_DADOS=… node scripts/aceite-ponto-avisos.mjs
// Prints (celular 390x844 e computador) em apps/web/.verificacao/ponto-avisos/.
// O que o Chromium NÃO prova: o push chegando de verdade (o falso não fala com o serviço de push) e a permissão no iPhone
// instalado. Para o "ligado", o PushManager e a permissão são simulados na página; o service worker é o real (/sw.js).
import { telaClassica } from './tela-classica.mjs';
import fs from 'node:fs';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(AQUI, '..');
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const UA_ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36';
const UA_IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1';

// PushManager e permissão simulados (guardados no localStorage para valer depois de recarregar a página)
const PUSH_FALSO = () => {
  const get = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const set = (k, v) => { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* sem armazenamento */ } };
  if (!('PushManager' in window) || !('Notification' in window)) return;
  const deB64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  const sub = (chave) => ({
    endpoint: 'https://push.exemplo.test/aceite/assinatura-1',
    options: { applicationServerKey: chave.buffer },
    toJSON() { return { endpoint: this.endpoint, keys: { p256dh: 'BAceiteP256dhFalsa_0123456789', auth: 'aceiteAuth_456' } }; },
    unsubscribe: async () => { set('__sub', null); return true; },
  });
  PushManager.prototype.getSubscription = async function () { const k = get('__sub'); return k ? sub(deB64(k)) : null; };
  PushManager.prototype.subscribe = async function (o) {
    const b = new Uint8Array(o.applicationServerKey);
    set('__sub', btoa(String.fromCharCode(...b)));
    set('__subscribe_chave', btoa(String.fromCharCode(...b)));
    return sub(b);
  };
  Object.defineProperty(Notification, 'permission', { configurable: true, get: () => get('__perm') || 'default' });
  Notification.requestPermission = async () => { set('__pedidos', String(Number(get('__pedidos') || 0) + 1)); set('__perm', 'granted'); return 'granted'; };
};
const NEGADO = () => { if ('Notification' in window) Object.defineProperty(Notification, 'permission', { configurable: true, get: () => 'denied' }); };
const SEM_SUPORTE = () => { try { delete window.PushManager; } catch { /* sem como apagar */ } };

export async function aceitePontoAvisos({ BASE, MOTOR, TOKEN, SENHA, DADOS, ok }) {
  const PRINTS = path.join(WEB, '.verificacao', 'ponto-avisos');
  fs.rmSync(PRINTS, { recursive: true, force: true });
  fs.mkdirSync(PRINTS, { recursive: true });
  const problemas = [];
  const prints = [];
  const motor = (rota, corpo) => fetch(`${MOTOR}/v1/${rota}`, { method: corpo ? 'POST' : 'GET', headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, body: corpo ? JSON.stringify(corpo) : undefined }).then((r) => r.json().catch(() => null));
  const chrome = ['/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find((f) => fs.existsSync(f));
  const navegador = await chromium.launch({ ...(chrome ? { executablePath: chrome } : {}) });
  telaClassica(navegador, BASE);
  const celular = (colorScheme, extra = {}) => navegador.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, locale: 'pt-BR', colorScheme, userAgent: UA_ANDROID, ...extra });
  const erros = [];
  const vigiar = (pg, nome) => {
    pg.on('console', (m) => { if (m.type() === 'error') erros.push(`${nome}: ${m.text()} (${m.location()?.url ?? ''})`); });
    pg.on('pageerror', (e) => erros.push(`${nome}: ${String(e)}`));
  };
  const api = (pg, rota, corpo) => pg.evaluate(async ([rota, corpo]) => {
    const r = await fetch(`/api/motor/v1/${rota}`, corpo === undefined ? {} : { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo) });
    return { status: r.status, corpo: await r.json().catch(() => null) };
  }, [rota, corpo]);
  const medir = (pg) => pg.evaluate(() => {
    const larg = document.documentElement.clientWidth;
    const pequenos = [];
    for (const el of document.querySelectorAll('body *')) {
      if (![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const t = parseFloat(getComputedStyle(el).fontSize);
      if (t < 11) pequenos.push(`${el.tagName.toLowerCase()} ${t}px "${el.textContent.trim().slice(0, 20)}"`);
    }
    const alvos = [...document.querySelectorAll('a, button, input:not(.so-leitor), select, textarea, label.botao, summary')]
      .filter((el) => { const r = el.getBoundingClientRect(); return r.width && r.height && (r.height < 44 || r.width < 44) && !el.closest('.opcao'); })
      .filter((el) => !(el.matches('input[type=checkbox], input[type=radio]') && (el.closest('label')?.getBoundingClientRect().height ?? 0) >= 44))
      .map((el) => `${el.tagName.toLowerCase()}${el.dataset.teste ? `[${el.dataset.teste}]` : ''}:${Math.round(el.getBoundingClientRect().width)}x${Math.round(el.getBoundingClientRect().height)}`);
    return { rolagem: document.documentElement.scrollWidth > larg + 1, pequenos, alvos };
  });
  async function print(pg, nome, alvo, { desktop = false } = {}) {
    if (alvo) await pg.locator(alvo).first().scrollIntoViewIfNeeded().catch(() => {});
    await dormir(250);
    const m = await medir(pg);
    const arq = `${nome}.png`;
    await pg.screenshot({ path: path.join(PRINTS, arq) });
    prints.push(arq);
    if (m.rolagem) problemas.push(`${arq}: rolagem horizontal`);
    if (m.pequenos.length) problemas.push(`${arq}: texto < 11px (${m.pequenos.slice(0, 2).join('; ')})`);
    if (!desktop && m.alvos.length) problemas.push(`${arq}: alvo < 44px (${m.alvos.slice(0, 4).join(', ')})`);
  }
  async function entrar(ctx) {
    const pg = await ctx.newPage();
    await pg.goto(`${BASE}/entrar`);
    await pg.fill('input[name=usuario]', 'Marcos Creat');
    await pg.fill('input[name=senha]', SENHA);
    await pg.click('main button[type=submit]');
    await pg.waitForURL(`${BASE}/projetos`, { timeout: 20000 });
    return pg;
  }
  async function projeto(pg, nome) {
    const r = await api(pg, 'projetos', { nome, tipo_video: 'anuncio' });
    const pid = r.corpo.id;
    fs.mkdirSync(path.join(DADOS, 'armazenamento', 'entrada', pid), { recursive: true });
    const chave = `entrada/${pid}/ponto-1.mp4`;
    fs.writeFileSync(path.join(DADOS, 'armazenamento', chave), randomBytes(4096));
    await api(pg, `projetos/${pid}/arquivos`, { chave, nome: 'IMG_0909.MOV', bytes: 4096 });
    for (let i = 0; i < 60; i++) {
      const p = await motor(`projetos/${pid}`);
      if (p?.arquivos?.length === 1 && p.arquivos[0].estado === 'analisado') break;
      await dormir(200);
    }
    return pid;
  }
  async function esperarEstado(pid, estado, limite = 40000) {
    const t = Date.now();
    while (Date.now() - t < limite) {
      const p = await motor(`projetos/${pid}`);
      if (p?.estado === estado && !p.rodando) return p;
      await dormir(250);
    }
    throw new Error(`o projeto ${pid} não chegou em ${estado}`);
  }
  const texto = (pg, sel) => pg.locator(sel).first().textContent({ timeout: 8000 }).then((t) => (t ?? '').replace(/\s+/g, ' ').trim(), () => '');
  const estadoAvisos = (pg, sel) => pg.waitForFunction((s) => {
    const el = document.querySelector(s);
    return el && el.dataset.estado !== 'conferindo' && !['ligando', 'desligando'].includes(el.dataset.estado) ? el.dataset.estado : null;
  }, sel, { timeout: 15000 }).then((h) => h.jsonValue()).catch(() => null);

  try {
    await motor('_falso/entregas', { ligado: false });
    await motor('_falso/avisos', { ligado: true });
    await motor('_teste/conversa', { gasto: 0, servidor: true, ligada: true });   // os aceites de antes chegam no teto de propósito

    // ---------- 0. o service worker e o manifesto ----------
    const rSw = await fetch(`${BASE}/sw.js`);
    const sw = await rSw.text();
    const cacheSw = rSw.headers.get('cache-control') ?? '';
    const manifesto = await fetch(`${BASE}/manifest.webmanifest`).then((r) => r.json()).catch(() => null);
    let caminhos = null;
    try {
      const ouvintes = {};
      const self = { addEventListener: (n, f) => { ouvintes[n] = f; }, location: { origin: 'https://editor.exemplo' }, skipWaiting() {}, clients: {}, registration: {} };
      const caminhoSeguro = new Function('self', `${sw}\nreturn caminhoSeguro;`)(self);
      caminhos = ['/projetos/p_abc?x=1', '//mal.exemplo/x', 'https://mal.exemplo/', '/\\mal.exemplo', 'javascript:alert(1)', 42].map((u) => caminhoSeguro(u));
      caminhos.ouvintes = Object.keys(ouvintes).sort().join(',');
    } catch (e) { caminhos = String(e); }
    ok('09/12 · avisos: /sw.js sem cache longo, sem interceptar fetch, toque só abre caminho do próprio site; manifesto instalável',
      rSw.ok && /no-cache|no-store/.test(cacheSw) && !/max-age=[1-9]/.test(cacheSw) && !/addEventListener\(\s*['"]fetch/.test(sw)
        && Array.isArray(caminhos) && caminhos.join('|') === '/projetos/p_abc?x=1|/projetos|/projetos|/projetos|/projetos|/projetos'
        && caminhos.ouvintes === 'activate,install,notificationclick,push'
        && manifesto?.display === 'standalone' && Boolean(manifesto?.start_url) && manifesto.icons?.some((i) => i.sizes === '192x192') && manifesto.icons?.some((i) => i.sizes === '512x512'),
      `cache "${cacheSw}" | ${Array.isArray(caminhos) ? `${caminhos.join(' ')} | ouvintes ${caminhos.ouvintes}` : caminhos} | manifesto ${manifesto?.display} ${manifesto?.start_url}`);

    // ---------- 1. "Comentar aqui": o instante preso, sugestões que só preenchem, o contexto do instante marcado ----------
    const ctxA = await celular('dark');
    const A = await entrar(ctxA);
    vigiar(A, 'celular');
    const pid = await projeto(A, 'Ponto do vídeo 09/12');
    await api(A, `projetos/${pid}/pedido`, { texto: 'Reels de 30 s do bastidor', modo: 'auto' });
    await api(A, `projetos/${pid}/fechar-envio`, {});
    await esperarEstado(pid, 'entregue');
    await A.goto(`${BASE}/projetos/${pid}`);
    await A.waitForSelector('[data-teste=player][data-versao=v1]', { timeout: 15000 });
    await A.waitForFunction(() => { const v = document.querySelector('[data-teste=player]'); return v && v.readyState >= 1 && v.duration > 3; }, null, { timeout: 15000 });
    await A.evaluate(async () => {
      const v = document.querySelector('[data-teste=player]');
      v.muted = true;
      await v.play().catch(() => {});
      v.currentTime = 2.6;
      await new Promise((r) => { v.addEventListener('seeked', r, { once: true }); setTimeout(r, 2000); });
    });
    const posts = [];
    A.on('request', (q) => { if (q.method() === 'POST' && /\/api\/motor\/v1\/projetos\/p_[a-z0-9]+\/conversa$/.test(q.url())) posts.push(q.postDataJSON()); });
    const nomeBotao = await A.getAttribute('[data-teste=comentar-aqui]', 'aria-label');
    await A.click('[data-teste=comentar-aqui]');
    await A.waitForSelector('[data-teste=marca-presa]', { timeout: 8000 });
    const depois = await A.evaluate(() => ({
      pausado: document.querySelector('[data-teste=player]').paused,
      conversa: document.querySelector('main')?.dataset.conversa,
      foco: document.activeElement?.id ?? '',
      sugestoes: [...document.querySelectorAll('[data-teste=marca-sugestao]')].map((b) => b.textContent.trim()),
      soltar: document.querySelector('[data-teste=marca-soltar]')?.getAttribute('aria-label') ?? '',
      descrito: document.querySelector('#conversa-campo')?.getAttribute('aria-describedby') ?? '',
    }));
    const rotulo = await texto(A, '[data-teste=marca-rotulo]');
    ok('09/12 · comentar 1a: "Comentar aqui" pausa o filme, prende "0:02 · filme" na caixa (com X) e põe o foco no campo, sem tirar o player da tela',
      depois.pausado && rotulo === '0:02 · filme' && depois.conversa === 'fechada' && depois.foco === 'conversa-campo'
        && /Soltar o instante 0:02 do filme/.test(depois.soltar) && /conversa-marca/.test(depois.descrito) && /Comentar aqui/.test(nomeBotao ?? ''),
      `${rotulo} | pausado ${depois.pausado} | conversa ${depois.conversa} | foco ${depois.foco} | ${depois.soltar} | ${nomeBotao}`);
    await A.locator('[data-teste=marca-sugestao]', { hasText: 'Zoom aqui' }).click();
    await dormir(400);
    const campo = await A.inputValue('#conversa-campo');
    ok('09/12 · comentar 1b: as 4 sugestões aparecem numa linha e o toque só preenche a caixa (nada é enviado)',
      depois.sugestoes.join('|') === 'Tira esse trecho|Corta antes daqui|Zoom aqui|Troca a legenda daqui' && campo === 'Zoom aqui' && posts.length === 0,
      `${depois.sugestoes.join(', ')} | campo "${campo}" | ${posts.length} envio(s)`);
    await print(A, '01-etiqueta-presa-celular', '[data-teste=marca-presa]');
    await A.evaluate(() => window.scrollTo(0, 0));
    await print(A, '01b-etiqueta-presa-celular-topo');
    // o player anda depois de marcar: a mensagem leva o instante MARCADO
    await A.evaluate(() => { document.querySelector('[data-teste=player]').currentTime = 4.2; });
    await A.fill('#conversa-campo', 'Zoom aqui no rosto dele');
    await A.click('[data-teste=conversa-enviar]');
    await A.waitForSelector('[data-teste=fio] [data-teste=fala-instante]', { timeout: 10000 });
    const instanteFio = await A.waitForFunction(() => {
      const b = [...document.querySelectorAll('[data-teste=fala-dono] [data-teste=fala-instante]')].pop();
      return b ? b.textContent.trim() : null;
    }, null, { timeout: 10000 }).then((h) => h.jsonValue()).catch(() => null);
    const ctx = posts[0]?.contexto ?? null;
    const sumiu = (await A.locator('[data-teste=marca-presa]').count()) === 0;
    // revisão de 09/12: o instante vai com 2 casas (2,6 s, não 2 truncado); a etiqueta continua "0:02", o m:ss do player
    ok('09/12 · comentar 1c: a mensagem sai com contexto {tela: player, versao: v1, t_player: 2.6} (o instante marcado com 2 casas, não o do envio) e a etiqueta solta',
      posts.length === 1 && ctx?.tela === 'player' && ctx?.versao === 'v1' && typeof ctx?.t_player === 'number'
        && Math.abs(ctx.t_player - 2.6) < 0.05 && Math.round(ctx.t_player * 100) === ctx.t_player * 100 && sumiu,
      `${JSON.stringify(ctx)} | ${posts.length} envio(s) | etiqueta solta ${sumiu}`);
    await A.waitForSelector('[data-teste=fio-rodando]', { state: 'detached', timeout: 20000 }).catch(() => {});
    await print(A, '02-fio-com-instante-celular', '[data-teste=fala-instante]');
    // tocar na etiqueta do fio leva o player da V1 ao instante marcado (2,6 s; a etiqueta mostra 0:02)
    await A.evaluate(() => { const b = [...document.querySelectorAll('[data-teste=fala-dono] [data-teste=fala-instante]')].pop(); b.click(); });
    const foi = await A.waitForFunction(() => {
      const v = document.querySelector('[data-teste=player]');
      return document.querySelector('main')?.dataset.conversa === 'fechada' && v && Math.abs(v.currentTime - 2.6) < 0.3 ? v.currentTime : null;
    }, null, { timeout: 8000 }).then((h) => h.jsonValue()).catch(() => null);
    ok('09/12 · comentar 1d: no fio, a fala mostra "0:02 · filme" e o toque fecha o fio e leva o player da V1 ao instante marcado (2,6 s)',
      instanteFio?.endsWith('0:02 · filme') && foi !== null, `etiqueta "${instanteFio}" | player em ${foi}`);
    // o X solta a etiqueta; sem ela, a mensagem volta a sair com tela "fio"
    await A.click('[data-teste=comentar-aqui]');
    await A.waitForSelector('[data-teste=marca-presa]', { timeout: 5000 });
    await A.focus('[data-teste=marca-soltar]');
    await A.keyboard.press('Enter');
    const soltou = await A.waitForSelector('[data-teste=marca-presa]', { state: 'detached', timeout: 5000 }).then(() => true, () => false);
    await dormir(100);
    const focoDepois = await A.evaluate(() => document.activeElement?.dataset?.teste ?? document.activeElement?.tagName);
    await A.click('[data-teste=conversa-abrir]');
    await A.fill('#conversa-campo', 'Ficou bom no geral');
    await A.click('[data-teste=conversa-enviar]');
    for (let i = 0; i < 20 && posts.length < 2; i++) await dormir(150);
    ok('09/12 · comentar 1e: o X (pelo teclado) solta a etiqueta e a próxima mensagem volta a sair sem o instante preso',
      soltou && focoDepois === 'conversa-abrir' && posts.length === 2 && posts[1]?.contexto?.tela === 'fio',
      `soltou ${soltou} | foco ${focoDepois} | ${JSON.stringify(posts[1]?.contexto ?? null)}`);
    await A.waitForSelector('[data-teste=fio-rodando]', { state: 'detached', timeout: 20000 }).catch(() => {});

    // ---------- 3. selo "ajuste direto": sem os campos nada muda; com origem.direto, selo e resumo ----------
    if (await A.locator('[data-teste=fio]').count()) await A.click('[data-teste=fio-fechar]');
    const antesSelo = await A.locator('[data-teste=selo-direto]').count();
    await motor('_falso/versao', { projeto: pid, versao: 'v1', origem: { de: null, pedido: null, cerebro: null, modelo: null, quem: null,
      mudancas: ['Zoom de 1,3× em 0:02', 'Legenda de 0:02 a 0:04 trocada'], direto: true, resumo: 'Zoom no rosto em 0:02, sem refazer a direção.' } });
    await A.waitForSelector('[data-teste=selo-direto]', { timeout: 10000 }).catch(() => {});
    const selo = await texto(A, '[data-teste=selo-direto]');
    const resumo = await texto(A, '[data-teste=resumo-direto]');
    const mais = await texto(A, '[data-teste=o-que-mudou] summary');
    ok('09/12 · ajuste direto: sem origem.direto não há selo; com ele, o selo "ajuste direto" e o resumo viram a linha do que mudou',
      antesSelo === 0 && selo === 'ajuste direto' && resumo === 'Zoom no rosto em 0:02, sem refazer a direção.' && /Mais 2 mudanças/.test(mais),
      `antes ${antesSelo} | selo "${selo}" | "${resumo}" | ${mais}`);
    await print(A, '03-selo-ajuste-direto-celular', '[data-teste=origem-versao]');

    // computador: a etiqueta presa e o selo, na mesma página
    const ctxD = await navegador.newContext({ viewport: { width: 1440, height: 900 }, locale: 'pt-BR', colorScheme: 'light' });
    await ctxD.addCookies(await ctxA.cookies());
    const D = await ctxD.newPage();
    vigiar(D, 'computador');
    await D.goto(`${BASE}/projetos/${pid}`);
    await D.waitForFunction(() => { const v = document.querySelector('[data-teste=player]'); return v && v.readyState >= 1 && v.duration > 3; }, null, { timeout: 15000 });
    await D.evaluate(async () => { const v = document.querySelector('[data-teste=player]'); v.currentTime = 3.2; await new Promise((r) => { v.addEventListener('seeked', r, { once: true }); setTimeout(r, 2000); }); });
    await D.click('[data-teste=comentar-aqui]');
    await D.waitForSelector('[data-teste=marca-presa]', { timeout: 8000 });
    const rotuloD = await texto(D, '[data-teste=marca-rotulo]');
    await print(D, '04-etiqueta-presa-computador', null, { desktop: true });
    ok('09/12 · comentar 1f: no computador a etiqueta presa também aparece ("0:03 · filme"), sem rolagem lateral', rotuloD === '0:03 · filme', rotuloD);
    await D.click('[data-teste=marca-soltar]');

    // ---------- 2. avisos no celular: sem suporte, iPhone fora do app, negado, motor sem avisos, ligado ----------
    const telaSistema = async (ctx, nome, init) => {
      if (init) await ctx.addInitScript(init);
      await ctx.addCookies(await ctxA.cookies());
      const pg = await ctx.newPage();
      vigiar(pg, nome);
      await pg.goto(`${BASE}/sistema#avisos`);
      const est = await estadoAvisos(pg, '[data-teste=avisos-sistema]');
      return { pg, est };
    };
    const semSup = await telaSistema(await celular('dark'), 'sem-suporte', SEM_SUPORTE);
    const semSupTrava = await semSup.pg.getAttribute('[data-teste=avisos-chave]', 'disabled');
    await print(semSup.pg, '10-avisos-sem-suporte-celular', '[data-teste=avisos-sistema]');
    const ios = await telaSistema(await celular('light', { userAgent: UA_IPHONE }), 'iphone', null);
    const passos = await texto(ios.pg, '[data-teste=avisos-instalar]');
    await print(ios.pg, '11-avisos-iphone-fora-do-app-celular', '[data-teste=avisos-sistema]');
    const neg = await telaSistema(await celular('dark'), 'negado', NEGADO);
    const negTexto = await texto(neg.pg, '[data-teste=avisos-negado]');
    await print(neg.pg, '12-avisos-negado-celular', '[data-teste=avisos-sistema]');
    await motor('_falso/avisos', { ligado: false });
    const off = await telaSistema(await celular('dark'), 'motor-sem-avisos', PUSH_FALSO);
    const offTexto = await texto(off.pg, '[data-teste=avisos-sistema] .linha__apoio');
    await print(off.pg, '13-avisos-indisponiveis-celular', '[data-teste=avisos-sistema]');
    await motor('_falso/avisos', { ligado: true });
    ok('09/12 · avisos 2a: sem suporte, iPhone fora do app (2 passos), negado (como reativar) e motor sem avisos: cada um em uma linha, interruptor travado',
      semSup.est === 'sem-suporte' && semSupTrava !== null && ios.est === 'instalar' && /Compartilhar → Adicionar à Tela de Início/.test(passos) && /Abra por lá e ative aqui/.test(passos)
        && neg.est === 'negado' && /cadeado ao lado do endereço → Notificações → Permitir/.test(negTexto)
        && off.est === 'indisponivel' && offTexto === 'Avisos indisponíveis agora',
      `${semSup.est}/${semSupTrava !== null} | ${ios.est}: ${passos} | ${neg.est}: ${negTexto} | ${off.est}: ${offTexto}`);

    // ligado: pede a permissão só no toque, assina com a chave do motor, registra o aparelho, testa e desliga
    const ctxL = await celular('dark');
    const L = (await telaSistema(ctxL, 'ligado', PUSH_FALSO)).pg;
    const pedidosAntes = await L.evaluate(() => localStorage.getItem('__pedidos'));
    const avisosReq = [];
    L.on('request', (q) => { if (/\/api\/motor\/v1\/avisos\/(assinatura|teste)$/.test(q.url())) avisosReq.push({ m: q.method(), url: q.url(), corpo: q.postData() ? q.postDataJSON() : null }); });
    const respDelete = [];
    L.on('response', (r) => { if (r.request().method() === 'DELETE' && /avisos\/assinatura$/.test(r.url())) respDelete.push(r.status()); });
    await print(L, '14-avisos-desligado-celular', '[data-teste=avisos-sistema]');
    await L.click('[data-teste=avisos-chave]');
    const estL = await L.waitForFunction(() => document.querySelector('[data-teste=avisos-sistema]')?.dataset.estado === 'ligado' ? 'ligado' : null, null, { timeout: 20000 }).then(() => 'ligado', () => null);
    const chaveMotor = (await motor('avisos/chave'))?.chave_publica ?? '';
    const usada = await L.evaluate(() => localStorage.getItem('__subscribe_chave'));
    const swAtivo = await L.evaluate(async () => (await navigator.serviceWorker.getRegistration('/'))?.active?.scriptURL ?? '');
    const post1 = avisosReq.find((x) => x.m === 'POST' && /assinatura$/.test(x.url));
    await L.waitForSelector('[data-teste=avisos-aparelhos] li', { timeout: 8000 }).catch(() => {});
    const lista = await texto(L, '[data-teste=avisos-aparelhos]');
    const linhaEstado = await texto(L, '[data-teste=avisos-sistema] .linha__apoio');
    ok('09/12 · avisos 2b: a permissão só é pedida no toque; liga com a chave pública do motor, o /sw.js ativo e a assinatura (Android, Marcos) vai ao editor',
      pedidosAntes === null && estL === 'ligado' && linhaEstado === 'Avisos ligados neste aparelho' && Buffer.from(usada ?? '', 'base64').toString('base64url') === chaveMotor
        && swAtivo.endsWith('/sw.js') && post1?.corpo?.endpoint === 'https://push.exemplo.test/aceite/assinatura-1' && post1?.corpo?.chaves?.auth === 'aceiteAuth_456'
        && post1?.corpo?.aparelho === 'Android' && post1?.corpo?.usuario === 'Marcos' && /Android · Marcos · desde/.test(lista),
      `pedidos antes ${pedidosAntes} | ${estL} | chave ${Buffer.from(usada ?? '', 'base64').toString('base64url') === chaveMotor} | sw ${swAtivo} | ${JSON.stringify(post1?.corpo ?? null).slice(0, 160)} | ${lista}`);
    await L.click('[data-teste=avisos-teste]');
    await L.waitForSelector('[data-teste=avisos-recado]', { timeout: 8000 }).catch(() => {});
    await L.waitForFunction(() => /Teste enviado/.test(document.querySelector('[data-teste=avisos-recado]')?.textContent ?? ''), null, { timeout: 8000 }).catch(() => {});
    const recadoTeste = await texto(L, '[data-teste=avisos-recado]');
    const testes = (await motor('_falso/avisos', {}))?.testes ?? 0;
    await print(L, '15-avisos-ligado-celular', '[data-teste=avisos-sistema]');
    ok('09/12 · avisos 2c: "Mandar um teste" chama o editor e diz quantos aparelhos receberam', /Teste enviado para 1 aparelho\./.test(recadoTeste) && testes >= 1, `${recadoTeste} | testes no motor ${testes}`);
    // recarregar com a permissão dada: reenvia a assinatura em silêncio, sem perguntar de novo
    const antesRecarga = avisosReq.length;
    await L.reload();
    const estRecarga = await estadoAvisos(L, '[data-teste=avisos-sistema]');
    for (let i = 0; i < 20 && avisosReq.length === antesRecarga; i++) await dormir(150);
    const reenvio = avisosReq.slice(antesRecarga).filter((x) => x.m === 'POST' && /assinatura$/.test(x.url)).length;
    const pedidosDepois = await L.evaluate(() => localStorage.getItem('__pedidos'));
    ok('09/12 · avisos 2d: ao abrir de novo com a permissão dada, reenvia a assinatura em silêncio (sem perguntar de novo)',
      estRecarga === 'ligado' && reenvio === 1 && pedidosDepois === '1', `${estRecarga} | ${reenvio} reenvio(s) | pedidos ${pedidosDepois}`);
    // o computador vê o Sistema com o aviso ligado
    await D.goto(`${BASE}/sistema#avisos`);
    await D.waitForSelector('[data-teste=avisos-aparelhos] li', { timeout: 8000 }).catch(() => {});
    await print(D, '16-sistema-aparelhos-computador', '[data-teste=avisos-sistema]', { desktop: true });

    // ---------- 2e. no projeto, enquanto o editor trabalha: uma linha e o interruptor ----------
    const pid2 = await projeto(L, 'Avisos enquanto edita');
    await motor('_falso/segurar', { ligado: true });
    await api(L, `projetos/${pid2}/pedido`, { texto: 'Reels de 15 s', modo: 'auto' });
    await api(L, `projetos/${pid2}/fechar-envio`, {});
    await L.goto(`${BASE}/projetos/${pid2}`);
    const estProj = await estadoAvisos(L, '[data-teste=avisos-projeto]');
    const fraseProj = await texto(L, '[data-teste=avisos-projeto] .avisos__frase');
    await print(L, '20-projeto-editando-avisos-ligado-celular', '[data-teste=avisos-projeto]');
    const iosP = await ios.pg.goto(`${BASE}/projetos/${pid2}`).then(() => estadoAvisos(ios.pg, '[data-teste=avisos-projeto]'));
    await print(ios.pg, '21-projeto-editando-iphone-celular', '[data-teste=avisos-projeto]');
    await semSup.pg.goto(`${BASE}/projetos/${pid2}`);
    await semSup.pg.waitForSelector('[data-teste=passo-atual]', { timeout: 10000 });
    await dormir(800);
    const semSupProj = await semSup.pg.locator('[data-teste=avisos-projeto]').count();
    await motor('_falso/segurar', { ligado: false });
    ok('09/12 · avisos 2e: no projeto em edição, "Pode fechar. Aviso você quando ficar pronto." com o interruptor; iPhone vê os passos; sem suporte, a linha some',
      estProj === 'ligado' && fraseProj === 'Pode fechar. Aviso você quando ficar pronto.' && iosP === 'instalar' && semSupProj === 0,
      `${estProj}: ${fraseProj} | iPhone ${iosP} | sem suporte ${semSupProj}`);

    // desligar: unsubscribe + DELETE com o endpoint
    await L.goto(`${BASE}/sistema#avisos`);
    await estadoAvisos(L, '[data-teste=avisos-sistema]');
    await L.click('[data-teste=avisos-chave]');
    const estOff = await L.waitForFunction(() => document.querySelector('[data-teste=avisos-sistema]')?.dataset.estado === 'desligado', null, { timeout: 10000 }).then(() => 'desligado', () => null);
    const del = avisosReq.find((x) => x.m === 'DELETE');
    for (let i = 0; i < 20 && !respDelete.length; i++) await dormir(100);
    const restam = (await motor('_falso/avisos', {}))?.assinaturas;
    ok('09/12 · avisos 2f: desligar tira a assinatura do aparelho e manda DELETE com o endpoint (204 pelo site); o editor fica sem aparelho',
      estOff === 'desligado' && del?.corpo?.endpoint === 'https://push.exemplo.test/aceite/assinatura-1' && respDelete[0] === 204 && restam === 0
        && (await L.evaluate(() => localStorage.getItem('__sub'))) === null,
      `${estOff} | ${JSON.stringify(del?.corpo ?? null)} | ${respDelete.join(',')} | restam ${restam}`);
    await print(L, '17-avisos-desligado-depois-celular', '[data-teste=avisos-sistema]');
  } catch (e) {
    ok('09/12: o aceite do ponto do vídeo e dos avisos rodou até o fim', false, String(e?.stack || e).slice(0, 600));
  } finally {
    await motor('_falso/segurar', { ligado: false }).catch(() => {});
    await navegador.close().catch(() => {});
  }
  ok('09/12: prints de celular (390 px) e computador sem rolagem lateral, sem texto < 11 px e com alvos de 44 px no celular', problemas.length === 0 && prints.length >= 14,
    problemas.length ? problemas.slice(0, 6).join(' || ') : `${prints.length} prints em ${path.relative(WEB, PRINTS)}`);
  ok('09/12: nenhum erro de console nas telas novas', erros.length === 0, erros.slice(0, 4).join(' | '));
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const r = [];
  const ok = (nome, passou, detalhe = '') => { r.push(passou); console.log(`${passou ? 'ok   ' : 'FALHA'} ${nome}${detalhe ? ` — ${detalhe}` : ''}`); };
  await aceitePontoAvisos({ BASE: process.env.ACEITE_BASE, MOTOR: process.env.ACEITE_MOTOR, TOKEN: process.env.MOTOR_TOKEN, SENHA: process.env.ACEITE_SENHA, DADOS: process.env.EDITOR_DADOS, ok });
  console.log(`\nACEITE PONTO E AVISOS: ${r.filter(Boolean).length}/${r.length} ok`);
  process.exit(r.every(Boolean) ? 0 : 1);
}
