// Os testes de unidade leem lib/*.ts direto no Node 22 (sem bundler). O Node não resolve import sem extensão ("./estados") nem
// JSON sem atributo: este gancho resolve os dois. Uso: import './ts-no-node.mjs' antes do `await import('../lib/…')`.
import { registerHooks } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
registerHooks({
  resolve(alvo, ctx, seguir) {
    const base = alvo.startsWith('@/') ? path.join(RAIZ, alvo.slice(2))
      : alvo.startsWith('.') && ctx.parentURL?.startsWith('file:') ? path.resolve(path.dirname(fileURLToPath(ctx.parentURL)), alvo) : null;
    if (base && !path.extname(base) && existsSync(`${base}.ts`)) return { url: pathToFileURL(`${base}.ts`).href, shortCircuit: true };
    if (base && base.endsWith('.json')) return { url: pathToFileURL(base).href, shortCircuit: true, importAttributes: { type: 'json' } };
    return seguir(alvo, ctx);
  },
  load(url, ctx, seguir) {
    if (url.startsWith('file:') && url.endsWith('.json')) return { format: 'module', source: `export default ${readFileSync(fileURLToPath(url), 'utf8')}`, shortCircuit: true };
    return seguir(url, ctx);
  },
});
