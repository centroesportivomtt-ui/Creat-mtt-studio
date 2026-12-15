// Monta .vercel/output (Build Output API v3) a partir desta pasta: estáticos de public/, a função api/d.js e os cabeçalhos do vercel.json.
// Uso (no build do Vercel): node montar.cjs <pasta-do-projeto> <pasta-de-saída>
"use strict";
const fs = require("fs"), path = require("path"), { execSync } = require("child_process");
const [raiz, saida] = [path.resolve(process.argv[2] || "."), path.resolve(process.argv[3] || ".vercel/output")];
const instalar = process.argv[4] !== "--sem-npm";
const cfg = JSON.parse(fs.readFileSync(path.join(raiz, "vercel.json"), "utf8"));
fs.rmSync(saida, { recursive: true, force: true });
fs.mkdirSync(path.join(saida, "static"), { recursive: true });
fs.cpSync(path.join(raiz, "public"), path.join(saida, "static"), { recursive: true });
const func = path.join(saida, "functions", "api", "d.func");
fs.mkdirSync(func, { recursive: true });
for (const f of fs.readdirSync(path.join(raiz, "api"))) if (f.endsWith(".js")) fs.copyFileSync(path.join(raiz, "api", f), path.join(func, f));
fs.copyFileSync(path.join(raiz, "package.json"), path.join(func, "package.json"));
fs.writeFileSync(path.join(func, ".vc-config.json"), JSON.stringify({ runtime: "nodejs22.x", handler: "d.js", launcherType: "Nodejs", shouldAddHelpers: true, maxDuration: 15 }));
if (instalar) execSync("npm install --omit=dev --no-audit --no-fund", { cwd: func, stdio: "inherit" });
const rotas = [];
for (const h of cfg.headers || []) {
  const cab = {}; for (const x of h.headers) cab[x.key] = x.value;
  rotas.push({ src: h.source, headers: cab, continue: true });
}
rotas.push({ handle: "filesystem" });
fs.writeFileSync(path.join(saida, "config.json"), JSON.stringify({ version: 3, routes: rotas }, null, 2));
console.log("saida pronta:", saida);
