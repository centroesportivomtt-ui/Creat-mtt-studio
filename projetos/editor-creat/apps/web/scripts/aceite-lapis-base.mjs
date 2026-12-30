#!/usr/bin/env node
// Aceite da BASE das telas do lápis (?tela=lapis): a chave, a casca, a folha que o voltar fecha, o risco, a voz e as escolhas.
//   node scripts/aceite-lapis-base.mjs [--manter] [--sem-build]        (--sem-build reaproveita a cópia que o --manter deixou; ACEITE_DIR = pasta de trabalho; ACEITE_PORTA_WEB, ACEITE_PORTA_MOTOR)
// Copia o site para a pasta de trabalho, põe lá uma página de prova com todas as peças (ela nunca entra no site de verdade), compila,
// sobe com o motor falso e percorre no celular emulado, claro e escuro. Apaga a cópia no fim; os prints ficam em .verificacao/lapis-base/.
import { spawn, spawnSync } from 'node:child_process';
import { randomBytes, scryptSync } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SEM_BUILD = process.argv.includes('--sem-build');
const MANTER = SEM_BUILD || process.argv.includes('--manter');
const DIR = process.env.ACEITE_DIR || path.join(process.env.TMPDIR || '/tmp', `lapis-base-${process.pid}`);
const SITE = path.join(DIR, 'site');
const PRINTS = path.join(WEB, '.verificacao', 'lapis-base');
const PW = Number(process.env.ACEITE_PORTA_WEB || 3071), PM = Number(process.env.ACEITE_PORTA_MOTOR || 8871);
const B = `http://127.0.0.1:${PW}`, M = `http://127.0.0.1:${PM}`;
const SENHA = `t-${randomBytes(6).toString('hex')}`, TOKEN = randomBytes(18).toString('base64url'), sal = randomBytes(16);
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
let falhas = 0;
const ok = (nome, passou, d = '') => { if (!passou) falhas++; console.log(`${passou ? 'ok   ' : 'FALHA'} ${nome}${d !== '' ? ` — ${d}` : ''}`); };

// ---------- a página de prova ----------
const PROVA = `'use client';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import Casca, { avisa } from '@/componentes/lapis/Casca';
import Folha from '@/componentes/lapis/Folha';
import Icone from '@/componentes/lapis/Icone';
import Logo from '@/componentes/lapis/Logo';
import { Mic, useFalar } from '@/componentes/lapis/Falar';
import { Arrepende, Linha, Opcoes, Trio } from '@/componentes/lapis/Pecas';
import { risca, traca, vibra, Visto, type Traco } from '@/componentes/lapis/Tracos';
import { depoisDeFechar, useCamada } from '@/lib/camada';

function Frase({ texto, cheia, sozinha }: { texto: string; cheia?: boolean; sozinha?: boolean }) {
  const caixa = useRef<HTMLDivElement>(null), span = useRef<HTMLSpanElement>(null), t = useRef<Traco | null>(null);
  const [fora, setFora] = useState(false);
  const x = useRef<{ x0: number; mn: number; mx: number; dr: boolean } | null>(null);
  useEffect(() => { if (cheia) t.current = traca(caixa.current!, span.current!, 8, 'cheio'); if (sozinha) void risca(caixa.current!, span.current!, 5.5).then(() => setFora(true)); }, [cheia, sozinha]);
  return (
    <div className="lp-riscavel" data-frase data-fora={fora || cheia || undefined} ref={caixa}>
      <button className="lp-fala" style={{ display: 'block', width: '100%', minHeight: 44, padding: '8px 0', touchAction: 'pan-y' }}
        onPointerDown={(e) => { x.current = { x0: e.clientX, mn: e.clientX, mx: e.clientX, dr: false }; }}
        onPointerMove={(e) => { const g = x.current; if (!g || fora || cheia) return;
          if (!g.dr) { if (Math.abs(e.clientX - g.x0) < 9) return; g.dr = true; e.currentTarget.setPointerCapture(e.pointerId); t.current = traca(caixa.current!, span.current!, 8, 'vazio'); }
          g.mn = Math.min(g.mn, e.clientX); g.mx = Math.max(g.mx, e.clientX); const o = caixa.current!.getBoundingClientRect().left; t.current!.entre(g.mn - o, g.mx - o); }}
        onPointerUp={() => { const g = x.current; x.current = null; if (!g?.dr) return; if ((g.mx - g.mn) / t.current!.largura > 0.32) { vibra(16); void t.current!.completa(); setFora(true); } else void t.current!.some(); }}>
        <span ref={span}>{texto}</span></button>
    </div>);
}
function Prova() {
  const router = useRouter(), q = useSearchParams();
  const [a, setA] = useState(false), [b, setB] = useState(false), [mudar, setMudar] = useState(false), [txt, setTxt] = useState('');
  const [trio, setTrio] = useState('auto'), [op, setOp] = useState(1);
  const falar = useFalar(q.get('pid'), useCallback((t: string) => setTxt((x) => [x, t].filter(Boolean).join(' ')), []));
  useCamada(mudar, () => setMudar(false), '#mudar');
  useEffect(() => { if (window.location.hash === '#mudar') setMudar(true); }, []);
  return (
    <Casca tela="mudar">
      <div className="lp-mesa"><div className="lp-topo"><button className="lp-leve" onClick={() => router.push('/projetos')}><Icone nome="volta" />Filmes</button><button className="lp-leve" onClick={() => avisa('Baixando o filme')}><Icone nome="baixar" />Baixar</button></div>
        <div className="lp-bancada"><div className="lp-vaga"><div className="lp-filme"><Visto modo="agora" /></div></div>
          <div className="lp-ao-lado"><p className="lp-rotulo">O filme fica com</p><p className="lp-tempo">0:23</p><p className="lp-nota">1 frase cortada</p><button className="lp-redondo" aria-label="Tocar"><Icone nome="play" /></button></div></div></div>
      <div className="lp-papel"><div className="lp-rolo"><div className="lp-linhas">
        <div style={{ position: 'relative', height: 90 }} className="lp-mesa"><Arrepende rotulo="Desfazer a aprovação" ms={8000} aoTocar={() => undefined} /></div>
        <p data-mudar={mudar ? 'sim' : 'nao'}>{mudar ? 'Mudar aberto' : 'Filme'}</p>
        <Frase texto="Esse mês o horário mudou por causa da reforma." cheia />
        <Frase texto="Farinha boa, mão boa e ninguém com pressa." />
        <Frase texto="É… peraí, deixa eu começar de novo." sozinha />
        <div className="lp-voz"><span data-voz={falar.estado}>{falar.estado}</span><Mic falar={falar} /></div>
        <p data-texto>{txt}</p><p data-nota className="lp-apoio">{falar.nota}</p>
        <Trio nome="Duração" opcoes={[['auto', 'O editor decide'], ['15', '15 s'], ['30', '30 s'], ['60', '1 min']]} valor={trio} aoMudar={setTrio} />
        <Opcoes nome="Velocidade" opcoes={[{ valor: 1, rotulo: 'Normal', apoio: '1:03' }, { valor: 1.1, rotulo: 'Um pouco mais rápido', apoio: '0:57' }]} valor={op} aoMudar={setOp} />
        <Linha rotulo="Para quem" valor="Padaria com um nome muito comprido mesmo Limitada" aoTocar={() => setA(true)} />
        <Linha rotulo="Sistema" href="/sistema" />
        <Logo />
        <button className="lp-botao" data-abre-mudar onClick={() => setMudar(true)}>Mudar</button>
      </div></div>
      <div className="lp-pe"><button className="lp-botao lp-botao--vez" data-abre onClick={() => setA(true)}>Refazer com 2 mudanças</button></div></div>
      <Folha aberta={a} aoFechar={() => setA(false)} titulo="Tamanho e jeito" teste="folha-a" rodape={<button className="lp-botao" data-pronto onClick={() => setA(false)}>Pronto</button>}>
        <div className="lp-grupo"><h3>Duração</h3><Trio nome="Duração" opcoes={[['auto', 'O editor decide'], ['15', '15 s'], ['30', '30 s'], ['60', '1 min']]} valor={trio} aoMudar={setTrio} /></div>
        <div className="lp-grupo"><h3>Texto</h3><textarea aria-label="Texto" defaultValue="Cinco da manhã." /></div>
        <Linha rotulo="Avisos no celular" aoTocar={() => { setA(false); setB(true); }} />
        <Linha rotulo="Clientes e logos" href="/clientes" />
        <button className="lp-botao" data-ir onClick={() => { setA(false); depoisDeFechar(() => router.push('/projetos/novo')); }}>Fechar e ir</button>
      </Folha>
      <Folha aberta={b} aoFechar={() => setB(false)} titulo="Avisos no celular" teste="folha-b"><p>Este celular avisa.</p></Folha>
    </Casca>);
}
export default function Pagina() { return <Suspense><Prova /></Suspense>; }
`;

// ---------- sobe a cópia ----------
for (const u of [B, M]) if (await fetch(u).then(() => true, () => false)) { console.log(`${u} já está em uso: escolha outra com ACEITE_PORTA_WEB ou ACEITE_PORTA_MOTOR`); process.exit(1); }
const filhos = [];
const fim = () => { for (const p of filhos) { try { process.kill(-p.pid, 'SIGTERM'); } catch { /* já saiu */ } } if (!MANTER) fs.rmSync(DIR, { recursive: true, force: true }); };
for (const s of ['SIGINT', 'SIGTERM']) process.once(s, () => { fim(); process.exit(130); });
if (!SEM_BUILD) {
  fs.mkdirSync(DIR, { recursive: true });
  fs.cpSync(WEB, SITE, { recursive: true, filter: (f) => !/\/(node_modules|\.next|\.verificacao)(\/|$)/.test(f.slice(WEB.length)) });
  fs.symlinkSync(path.join(WEB, 'node_modules'), path.join(SITE, 'node_modules'));
  fs.mkdirSync(path.join(SITE, 'app/projetos/prova-lapis'), { recursive: true });
  fs.writeFileSync(path.join(SITE, 'app/projetos/prova-lapis/page.tsx'), PROVA);
}
const env = { ...process.env, NEXT_TELEMETRY_DISABLED: '1', EDITOR_DADOS: path.join(DIR, 'dados'), MOTOR_URL: M, MOTOR_TOKEN: TOKEN, MOTOR_FALSO_PORTA: String(PM), MOTOR_FALSO_PASSO_MS: '450',
  EDITOR_SENHA_HASH: ['scrypt', 32768, 8, 1, sal.toString('base64'), scryptSync(SENHA, sal, 32, { N: 32768, r: 8, p: 1, maxmem: 64 << 20 }).toString('base64')].join(':'), EDITOR_SEGREDO_SESSAO: randomBytes(32).toString('base64url') };
const next = 'node_modules/next/dist/bin/next';
const comp = SEM_BUILD ? { status: 0, stdout: '', stderr: '' } : spawnSync('nice', ['-n', '5', 'node', next, 'build'], { cwd: SITE, env, encoding: 'utf8' });
if (comp.status !== 0) { console.log((comp.stdout + comp.stderr).slice(-3000)); fim(); process.exit(1); }
if (MANTER) console.log(comp.stdout.split('\n').filter((l) => /projetos/.test(l)).join('\n'));
const sobe = (nome, a) => { const l = fs.openSync(path.join(DIR, `${nome}.log`), 'w'); filhos.push(spawn('node', a, { cwd: SITE, env, stdio: ['ignore', l, l], detached: true })); };
sobe('motor', ['scripts/motor-falso.mjs']); sobe('web', [next, 'start', '-p', String(PW), '-H', '127.0.0.1']);
for (const u of [`${M}/v1/saude`, `${B}/entrar`]) for (let i = 0; i < 160; i++) { if (await fetch(u).then((r) => r.status < 500, () => false)) break; await dormir(250); }

fs.rmSync(PRINTS, { recursive: true, force: true });
fs.mkdirSync(PRINTS, { recursive: true });
const chrome = ['/usr/bin/google-chrome', '/opt/google/chrome/chrome'].find((f) => fs.existsSync(f));
const nav = await chromium.launch({ ...(chrome ? { executablePath: chrome } : {}), args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
const PROVA_URL = `${B}/projetos/prova-lapis`;
async function abrir(op = {}) {
  const c = await nav.newContext({ viewport: { width: 390, height: 664 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'pt-BR', timezoneId: 'America/Bahia', colorScheme: 'light', ...op });
  const p = await c.newPage();
  p.erros = [];
  p.on('console', (m) => m.type() === 'error' && p.erros.push(m.text()));
  p.on('pageerror', (e) => p.erros.push(String(e)));
  p.on('response', (r) => r.status() >= 400 && p.erros.push(`${r.status()} ${r.url()}`));
  return p;
}
async function entrar(p, volta = '/projetos') {
  await p.goto(B + volta);
  await p.fill('input[name=usuario]', 'Marcos Creat'); await p.fill('input[name=senha]', SENHA); await p.click('main button[type=submit]');
  await p.waitForURL((u) => u.pathname !== '/entrar');
}
const lp = (p) => p.locator('.lp-app').count();
const cookie = async (p) => (await p.context().cookies()).find((c) => c.name === 'ec_tela2')?.value ?? null;
const criar = async (nome) => (await (await fetch(`${M}/v1/projetos`, { method: 'POST', headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, body: JSON.stringify({ nome, usuario: 'marcos' }) })).json()).id;

try {
  // ---------- 1. a chave ----------
  const pid = await criar('Aceite do lápis');
  let p = await abrir();
  await entrar(p);
  const paginas = ['/projetos', '/projetos/novo', `/projetos/${pid}`];
  for (const [chave, nome] of [['?tela=envio', 'envio'], ['?tela=atual', 'atual'], ['?tela=nova', 'nova']]) {
    const n = [];
    for (const r of paginas) { await p.goto(B + r + chave); n.push(await lp(p), Number(await p.locator('header.topo').isVisible())); }
    ok(`${nome}: nenhuma tela do lápis e o topo de sempre`, n.join() === '0,1,0,1,0,1', n.join());
  }
  await p.context().clearCookies({ name: 'ec_tela2' });
  await p.goto(`${B}/projetos`);
  ok('sem chave, o lápis é o padrão', (await lp(p)) === 1);
  ok('abrir sem chave não grava preferência', (await cookie(p)) === null);
  await p.goto(`${B}/projetos?tela=lapis`);
  for (let i = 0; i < 40 && (await cookie(p)) !== 'lapis'; i++) await dormir(50);      // quem grava é a página, depois de abrir
  ok('?tela=lapis abre a tela, grava o cookie e esconde o topo', (await lp(p)) === 1 && (await cookie(p)) === 'lapis' && !(await p.locator('header.topo').isVisible()));
  const com = [];
  for (const r of paginas) { await p.goto(B + r); com.push(await lp(p)); }
  ok('com o cookie, as três páginas continuam na tela do lápis', com.join() === '1,1,1', com.join());
  ok('o teclado encolhe a página só no lápis', /interactive-widget=resizes-content/.test(await p.getAttribute('meta[name=viewport]', 'content')));
  // o projeto muda de estado com a tela aberta: a tela troca sozinha, sem recarregar
  const telaAgora = () => p.getAttribute('.lp-app', 'data-tela');
  const t0 = await telaAgora();
  await p.evaluate(() => { window.__mesma = true; });
  await fetch(`${M}/v1/_falso/cenario`, { method: 'POST', headers: { authorization: `Bearer ${TOKEN}`, 'content-type': 'application/json' }, body: JSON.stringify({ projeto: pid, cenario: 'erro_montagem' }) });
  await p.waitForSelector('.lp-app[data-tela=parada]', { timeout: 5000 }).catch(() => {});
  ok('o projeto parou: Pedir vira Parada sem recarregar', t0 === 'pedir' && (await telaAgora()) === 'parada' && (await p.evaluate(() => window.__mesma === true)), `${t0} → ${await telaAgora()}`);
  ok('em tela escura, a barra do celular fica da cor da mesa', (await p.getAttribute('meta[name=theme-color]', 'content')) === '#0B0A0A');
  await p.goto(`${B}/projetos/${pid}?tela=envio`);
  ok('?tela=envio mostra a de antes sem mexer na preferência', (await lp(p)) === 0 && (await cookie(p)) === 'lapis' && !/interactive/.test(await p.getAttribute('meta[name=viewport]', 'content')));
  await p.goto(`${B}/projetos?apagado=1`);
  await p.waitForSelector('.lp-aviso[data-aberta]');
  await dormir(200);
  ok('voltou de apagar: avisa e limpa o endereço', (await p.innerText('.lp-aviso')) === 'Filme apagado' && !p.url().includes('apagado'), p.url().replace(B, ''));
  await p.goto(`${B}/projetos?tela=nova`);
  for (let i = 0; i < 40 && (await cookie(p)) !== 'nova'; i++) await dormir(50);
  await p.goto(`${B}/projetos`);
  ok('?tela=nova volta', (await lp(p)) === 0 && (await cookie(p)) === 'nova');
  ok('páginas: console limpo', p.erros.length === 0, p.erros.slice(0, 3).join(' | '));
  await p.context().close();
  p = await abrir();
  await entrar(p, `/projetos/${pid}?tela=lapis`);
  ok('a chave atravessa a senha', (await lp(p)) === 1 && p.url().includes('tela=lapis'), p.url().replace(B, ''));
  await p.context().close();

  // ---------- 2. a folha e o voltar ----------
  p = await abrir();
  await entrar(p);
  const aberta = (t) => p.locator(`[data-teste=${t}]`).isVisible();
  const espera = (t, v) => p.waitForSelector(`[data-teste=${t}]`, { state: v ? 'visible' : 'detached', timeout: 3000 }).then(() => true, () => false);
  const rota = () => p.url().replace(B, '');
  await p.goto(PROVA_URL);
  await p.tap('[data-abre]');
  await espera('folha-a', true); await dormir(450);
  await p.screenshot({ path: `${PRINTS}/folha-claro.png` });
  const foco = await p.evaluate(() => document.activeElement?.className);
  ok('folha: o foco entra nela e a página de trás para', /lp-folha/.test(foco ?? '') && (await p.evaluate(() => Boolean(document.querySelector('.lp-coluna')?.closest('[aria-hidden=true],[inert]')))), foco);
  await p.goBack();
  ok('voltar fecha a folha e fica na tela', (await espera('folha-a', false)) && rota() === '/projetos/prova-lapis', rota());
  await p.goBack(); await p.waitForURL(`${B}/projetos`, { timeout: 3000 }).catch(() => {});
  ok('o segundo voltar sai da tela', rota() === '/projetos', rota());
  await p.goForward(); await p.waitForSelector('[data-abre]'); await dormir(600);

  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(400);
  await p.tap('[data-teste=folha-a] [aria-label=Fechar]'); await espera('folha-a', false); await dormir(200);
  ok('fechar no X devolve o foco a quem abriu', await p.evaluate(() => document.activeElement?.hasAttribute('data-abre')));
  await p.goBack(); await dormir(500);
  ok('depois do X, um voltar só já sai', rota() === '/projetos', rota());
  await p.goForward(); await p.waitForSelector('[data-abre]'); await dormir(600);

  // folha que troca por outra no mesmo toque
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(400);
  await p.getByRole('button', { name: 'Avisos no celular' }).tap(); await espera('folha-b', true); await espera('folha-a', false); await dormir(200);
  await p.goBack();
  ok('folha que abriu outra: voltar fecha a segunda', (await espera('folha-b', false)) && !(await aberta('folha-a')) && rota() === '/projetos/prova-lapis');
  // arrastar para baixo
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(450);
  const cdp = await p.context().newCDPSession(p);
  const cab = await p.locator('.lp-folha__cabeca').boundingBox();
  const toque = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  await toque('touchStart', 150, cab.y + 20); for (let i = 1; i <= 6; i++) { await toque('touchMove', 150, cab.y + 20 + i * 10); await dormir(60); } await toque('touchEnd'); await dormir(500);
  ok('puxar 60 px e soltar: a folha volta', await aberta('folha-a'));
  await toque('touchStart', 150, cab.y + 20); for (let i = 1; i <= 10; i++) { await toque('touchMove', 150, cab.y + 20 + i * 11); await dormir(60); } await toque('touchEnd');
  ok('arrastar para baixo fecha a folha', await espera('folha-a', false)); await dormir(200);
  await p.goBack(); await dormir(500);
  ok('depois de arrastar, um voltar só já sai', rota() === '/projetos', rota());
  await p.goForward(); await p.waitForSelector('[data-abre]'); await dormir(600);
  // Mudar por baixo, folha por cima
  await p.locator('[data-abre-mudar]').scrollIntoViewIfNeeded(); await p.tap('[data-abre-mudar]'); await dormir(200);
  const comHash = rota();
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(400);
  await p.goBack(); await espera('folha-a', false);
  const depois1 = [rota(), await p.getAttribute('[data-mudar]', 'data-mudar')].join(' ');
  await p.goBack(); await dormir(300);
  const depois2 = [rota(), await p.getAttribute('[data-mudar]', 'data-mudar')].join(' ');
  await p.goBack(); await dormir(500);
  ok('Mudar com folha: folha, Mudar, sair, um voltar para cada', comHash.endsWith('#mudar') && depois1.endsWith('#mudar sim') && depois2 === '/projetos/prova-lapis nao' && rota() === '/projetos', `${depois1} · ${depois2} · ${rota()}`);
  // endereço aberto já com #mudar, e recarregado
  await p.goto(`${PROVA_URL}#mudar`); await dormir(900);
  const m1 = await p.getAttribute('[data-mudar]', 'data-mudar');
  await p.reload(); await dormir(900);
  const m2 = await p.getAttribute('[data-mudar]', 'data-mudar');
  await p.goBack(); await dormir(400);
  ok('#mudar aberto direto e recarregado: voltar cai no Filme', m1 === 'sim' && m2 === 'sim' && rota() === '/projetos/prova-lapis' && (await p.getAttribute('[data-mudar]', 'data-mudar')) === 'nao', rota());
  // recarregou com a folha aberta: não sobra um voltar morto
  await p.goto(`${B}/projetos`); await p.goto(PROVA_URL); await dormir(600);
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(300);
  await p.reload(); await dormir(1200);
  await p.goBack(); await dormir(600);
  ok('recarregou com a folha aberta: um voltar só já sai', rota() === '/projetos', rota());
  // fechar e navegar por código; link comum dentro da folha
  await p.goto(PROVA_URL); await dormir(600);
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(400);
  await p.tap('[data-ir]'); await p.waitForURL(`${B}/projetos/novo`, { timeout: 5000 }).catch(() => {});
  ok('depoisDeFechar: fecha a folha e navega', rota() === '/projetos/novo', rota());
  await p.goBack(); await p.waitForSelector('[data-abre]'); await dormir(700);
  ok('voltou dela: a folha não reabre', !(await aberta('folha-a')));
  await p.tap('[data-abre]'); await espera('folha-a', true); await dormir(400);
  await p.getByRole('link', { name: 'Clientes e logos' }).tap(); await p.waitForURL(`${B}/clientes`, { timeout: 10000 }).catch(() => {});
  ok('link dentro da folha navega e o topo volta', rota() === '/clientes' && await p.locator('.lp-dentro__topo').isVisible(), rota());
  ok('folha: console limpo', p.erros.length === 0, p.erros.slice(0, 3).join(' | '));

  // ---------- 3. o risco ----------
  await p.waitForLoadState('networkidle');
  await p.goto(PROVA_URL); await p.waitForSelector('[data-frase]'); await dormir(900);
  const riscos = () => p.evaluate(() => [...document.querySelectorAll('[data-frase]')].map((f) => [...f.querySelectorAll('.lp-risco g')].map((g) => Math.round(parseFloat(g.firstChild.style.strokeDasharray)))));
  const linhas = await p.evaluate(() => [...document.querySelectorAll('[data-frase] span')].map((s) => Math.round(s.getBoundingClientRect().height / parseFloat(getComputedStyle(s).lineHeight))));
  let r = await riscos();
  ok('um traço por linha; a frase cortada já nasce riscada e o lápis sozinho termina', r[0].length === linhas[0] && r[0].every((x) => x === 100) && r[1].length === 0 && r[2].length === linhas[2] && r[2].every((x) => x === 100), JSON.stringify({ r, linhas }));
  await p.locator('[data-frase]').nth(1).scrollIntoViewIfNeeded();
  const cx = await p.locator('[data-frase]').nth(1).boundingBox();
  const arrasta = async (de, ate) => { const y = cx.y + 24; await toque('touchStart', cx.x + de * cx.width, y); for (let i = 1; i <= 8; i++) { await toque('touchMove', cx.x + (de + (ate - de) * i / 8) * cx.width, y); await dormir(16); } };
  await arrasta(0.1, 0.3); r = await riscos();
  ok('o traço segue o dedo', r[1].length > 0 && r[1][0] > 10 && r[1][0] < 35, JSON.stringify(r[1]));
  await toque('touchEnd'); await dormir(350);
  ok('20% da linha: o risco volta', (await riscos())[1].length === 0);
  await arrasta(0.1, 0.55); await toque('touchEnd'); await dormir(350);
  r = await riscos();
  ok('45% da linha: o risco completa em todas as linhas', r[1].length === linhas[1] && r[1].every((x) => x === 100), JSON.stringify(r[1]));
  await p.locator('[data-frase]').first().scrollIntoViewIfNeeded(); await dormir(200);
  await p.screenshot({ path: `${PRINTS}/pecas-claro.png` });
  await p.setViewportSize({ width: 230, height: 664 }); await dormir(300);
  const novas = await p.evaluate(() => { const s = document.querySelector('[data-frase] span'); return Math.round(s.getBoundingClientRect().height / parseFloat(getComputedStyle(s).lineHeight)); });
  r = await riscos();
  ok('mudou a largura: o risco acompanha as linhas novas', novas !== linhas[0] && r[0].length === novas && r[0].every((x) => x === 100), `${linhas[0]} linhas viraram ${novas}`);
  await p.setViewportSize({ width: 390, height: 664 });

  // ---------- 4. a voz ----------
  await p.context().grantPermissions(['microphone'], { origin: B });
  await p.goto(`${PROVA_URL}?pid=${pid}`); await p.waitForSelector('.lp-mic');
  await p.locator('.lp-mic').scrollIntoViewIfNeeded(); await p.tap('.lp-mic');
  await p.waitForSelector('[data-voz=gravando]', { timeout: 5000 }); await dormir(1500);
  const nivel = await p.evaluate(() => getComputedStyle(document.querySelector('.lp-mic')).getPropertyValue('--nivel'));
  ok('grava, e o anel mostra o nível do microfone', Number(nivel) >= 0 && nivel !== '', nivel);
  await p.tap('.lp-mic');
  await p.waitForFunction(() => document.querySelector('[data-texto]')?.textContent, null, { timeout: 8000 }).catch(() => {});
  const fala1 = await p.innerText('[data-texto]');
  ok('terminou: a fala vira texto', fala1.length > 3, fala1);
  await p.tap('.lp-mic'); await p.waitForSelector('[data-voz=gravando]'); await dormir(1300);
  await p.getByRole('button', { name: 'Filmes' }).tap(); await p.waitForURL(`${B}/projetos`); await dormir(2500);
  const sobra = await p.evaluate((k) => sessionStorage.getItem(k), `ec-falar-${pid}`);
  await p.goto(`${PROVA_URL}?pid=${pid}`); await dormir(1500);
  ok('saiu da tela gravando: a fala espera e chega na volta', Boolean(sobra) && (await p.innerText('[data-texto]')).includes(sobra) && (await p.evaluate((k) => sessionStorage.getItem(k), `ec-falar-${pid}`)) === null, sobra ?? 'nada guardado');
  await p.goto(PROVA_URL); await p.locator('.lp-mic').scrollIntoViewIfNeeded(); await p.tap('.lp-mic'); await dormir(4300);
  ok('sem projeto ainda: espera e explica', (await p.innerText('[data-nota]')) === 'Escolha os vídeos primeiro. Depois é só falar.');
  ok('voz: console limpo', p.erros.length === 0, p.erros.slice(0, 3).join(' | '));
  await p.context().close();

  // ---------- 5. medida, contraste, teclado e movimento, nos dois temas ----------
  for (const [w, h] of [[390, 664], [360, 640], [320, 568], [1440, 900]]) for (const tema of ['light', 'dark']) {
    p = await abrir({ viewport: { width: w, height: h }, colorScheme: tema, isMobile: w < 1000, hasTouch: w < 1000 });
    await entrar(p); await p.goto(PROVA_URL); await dormir(900);
    const olha = () => p.evaluate(() => {
      const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const cor = (s) => { const n = (s.match(/[\d.]+/g) ?? []).map(Number); return n.length === 4 && n[3] === 0 ? null : n.slice(0, 3); };
      const fundo = (e) => { for (let x = e; x; x = x.parentElement) { const c = cor(getComputedStyle(x).backgroundColor); if (c) return c; } return [255, 255, 255]; };
      const raiz = document.querySelector('.lp-folha') ?? document.querySelector('.lp-app');
      const ve = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
      const alvo = [...raiz.querySelectorAll('button,a,textarea,input')].filter(ve).filter((e) => { const r = e.getBoundingClientRect(); return r.width < 44 || r.height < 44; }).map((e) => e.textContent || e.ariaLabel);
      const ruins = [], pequenos = [];
      for (const e of raiz.querySelectorAll('*')) {
        if (!ve(e) || e.closest('svg,:disabled,.so-leitor') || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
        const s = getComputedStyle(e), a = lum(cor(s.color)), b = lum(fundo(e)), c = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), t = parseFloat(s.fontSize);
        if (c < (t >= 24 || (t >= 18.66 && s.fontWeight >= 700) ? 3 : 4.5)) ruins.push(`${e.textContent.slice(0, 20)} ${c.toFixed(1)}`);
        if (t < 15) pequenos.push(`${e.textContent.slice(0, 20)} ${t}`);
      }
      const fam = document.fonts.check('17px Familjen') && getComputedStyle(raiz).fontFamily.includes('Familjen');
      return { lateral: document.documentElement.scrollWidth > innerWidth || [...document.querySelectorAll('.lp-rolo')].some((x) => x.scrollWidth > x.clientWidth), alvo, ruins, pequenos, vez: [...raiz.querySelectorAll('.lp-botao--vez')].filter(ve).length, fam };
    });
    const x = await olha();
    if (w >= 390) await p.screenshot({ path: `${PRINTS}/pecas-${w}-${tema}.png` });
    await p.click('[data-abre]'); await p.waitForSelector('.lp-folha'); await dormir(450);
    const f = await olha();
    if (w >= 390) await p.screenshot({ path: `${PRINTS}/folha-${w}-${tema}.png` });
    ok(`${w}x${h} ${tema}: sem rolagem lateral, alvos de 44, contraste, letra de 15 ou mais, uma âmbar`, !x.lateral && !f.lateral && ![x, f].some((y) => y.alvo.length || y.ruins.length || y.pequenos.length) && x.vez === 1 && x.fam, JSON.stringify([x, f].map(({ alvo, ruins, pequenos }) => [alvo, ruins, pequenos])));
    await p.context().close();
  }
  p = await abrir({ reducedMotion: 'reduce' });
  await entrar(p); await p.goto(PROVA_URL); await p.waitForSelector('.lp-risco'); await dormir(150);
  const lentas = await p.evaluate(() => [...document.querySelectorAll('.lp-app *')].flatMap((e) => [null, '::before', '::after'].map((q) => getComputedStyle(e, q))).filter((s) => [...s.animationDuration.split(','), ...s.transitionDuration.split(',')].some((d) => parseFloat(d) > 0.0011)).length);
  const inteiro = await p.evaluate(() => [...document.querySelectorAll('.lp-risco path')].every((x) => parseFloat(x.style.strokeDasharray) === 100));
  ok('movimento reduzido: nada passa de 1 ms e o risco nasce inteiro', lentas === 0 && inteiro, `${lentas} lentas`);
  await p.locator('.lp-trio [aria-checked=true]').first().focus(); await p.keyboard.press('ArrowRight');
  ok('setas trocam a opção e levam o foco', (await p.evaluate(() => document.activeElement?.textContent)) === '15 s' && (await p.locator('.lp-trio [aria-checked=true]').first().innerText()) === '15 s');
  await p.context().close();
} catch (e) { ok('o aceite foi até o fim', false, String(e?.stack ?? e).slice(0, 600)); }
await nav.close();
fim();
console.log(falhas ? `${falhas} falha(s)` : 'Base do lápis: tudo certo');
process.exit(falhas ? 1 : 0);
