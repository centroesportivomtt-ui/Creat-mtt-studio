const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
  const erros = []; p.on('pageerror', e => erros.push(String(e))); p.on('console', m => { if (m.type() === 'error') erros.push(m.text()); });
  for (const [f, nome] of [['%23EFE7DA', 'faisca_papel.png'], ['%23FFFFFF', 'faisca_branco.png']]) {
    await p.goto('file://' + __dirname + '/ficha_faisca.html?fundo=' + f);
    await p.waitForFunction('window.pronto === true', null, { timeout: 60000 });
    await (await p.$('#out')).screenshot({ path: __dirname + '/' + nome });
  }
  console.log(erros.join('\n') || 'ok'); await b.close();
})();
