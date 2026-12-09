// Renderiza o animatic quadro a quadro (Playwright) e monta o MP4 com o som (ffmpeg).
// Uso: node render.cjs                    -> saida/animatic_v1.mp4
//      node render.cjs --so 0.5,1,2,3      -> só estes tempos, em saida/prova/q_<t>.png (conferência rápida)
const http = require('http'), fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const { chromium } = require('playwright');
const AQUI = __dirname, SAIDA = path.join(AQUI, 'saida');
const T = JSON.parse(fs.readFileSync(path.join(AQUI, 'tempos.json'), 'utf8'));
const so = (() => { const i = process.argv.indexOf('--so'); return i > 0 ? process.argv[i + 1].split(',').map(Number) : null; })();
const TIPOS = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.jpg': 'image/jpeg', '.ttf': 'font/ttf', '.png': 'image/png' };

const srv = http.createServer((req, res) => {
  const rel = decodeURIComponent(req.url.split('?')[0]).replace(/^\/+/, '') || 'index.html';
  const arq = path.resolve(AQUI, rel);
  if (!arq.startsWith(AQUI + path.sep) || rel.split('/').some(p => p.startsWith('.')) || !fs.existsSync(arq)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TIPOS[path.extname(arq)] || 'application/octet-stream' }); fs.createReadStream(arq).pipe(res);
});

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const url = `http://127.0.0.1:${srv.address().port}/index.html`;
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  const erros = [];
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') erros.push(`${m.type()}: ${m.text()}`); });
  page.on('pageerror', e => erros.push('pageerror: ' + e.message));
  await page.goto(url);
  await page.waitForFunction('window.pronto === true', null, { timeout: 120000 });
  const canvas = await page.$('#out');

  const tempos = so || Array.from({ length: Math.round(T.dur * T.fps) }, (_, i) => i / T.fps);
  const pasta = path.join(SAIDA, so ? 'prova' : 'quadros_render'); fs.rmSync(pasta, { recursive: true, force: true }); fs.mkdirSync(pasta, { recursive: true });
  const t0 = Date.now();
  for (let i = 0; i < tempos.length; i++){
    await page.evaluate(t => window.seek(t), tempos[i]);
    const nome = so ? `q_${tempos[i].toFixed(2)}.png` : `f_${String(i).padStart(4, '0')}.png`;
    await canvas.screenshot({ path: path.join(pasta, nome), type: 'png' });
    if (!so && i % 30 === 0) console.log('quadro', i, ((Date.now() - t0) / 1000).toFixed(1) + ' s');
  }
  const ms = (Date.now() - t0) / tempos.length;
  await browser.close(); srv.close();
  console.log(`ms por quadro: ${ms.toFixed(0)} · erros de console: ${erros.length}`); erros.slice(0, 10).forEach(e => console.log('  ' + e));
  if (so) return;
  const mp4 = path.join(SAIDA, 'animatic_v1.mp4');
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', String(T.fps), '-i', path.join(pasta, 'f_%04d.png'), '-i', path.join(AQUI, 'audio', 'mix.wav'),
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-pix_fmt', 'yuv420p', '-r', String(T.fps), '-c:a', 'aac', '-b:a', '256k', '-ar', '48000',
    '-shortest', '-movflags', '+faststart', mp4], { stdio: 'inherit' });
  console.log('ok', mp4);
})().catch(e => { console.error(e); process.exit(1); });
