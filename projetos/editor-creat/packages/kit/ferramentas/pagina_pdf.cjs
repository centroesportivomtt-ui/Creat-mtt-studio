#!/usr/bin/env node
// PÁGINA DE PDF -> PNG para o modelo produto_palavra (16/12/2026, onda 5, "imagem ou PDF do cliente animado na palavra").
// Por quê: o cliente manda o encarte ou o catálogo em PDF; o kit anima imagem. Aqui a página vira PNG nítido (lado maior
// 2000 px, o suficiente para ocupar 62% de um 1080x1920 sem borrão) pelo pdftoppm (poppler), que é determinístico e não
// executa nada do PDF. O fundo branco da página sai no próprio modelo (recorte "auto"/"branco"), sem caixa.
//   node ferramentas/pagina_pdf.cjs catalogo.pdf --pagina 3 --out /tmp/x/pagina3.png [--lado 2000]
// Sai com código 2 se faltar argumento, 3 se o pdftoppm não existir, 1 se a página não sair.
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const { args } = require("./comum.cjs");

function pdftoppm() {
  for (const p of [process.env.MK_PDFTOPPM, "/usr/local/bin/pdftoppm", "/usr/bin/pdftoppm"]) if (p && fs.existsSync(p)) return p;
  try { return execFileSync("sh", ["-c", "command -v pdftoppm"], { encoding: "utf8" }).trim() || null; } catch { return null; }
}

function rasterizar(pdf, { pagina = 1, out, lado = 2000 } = {}) {
  const exe = pdftoppm();
  if (!exe) { const e = new Error("pdftoppm não encontrado (instale poppler-utils)"); e.codigo = 3; throw e; }
  const n = Math.max(1, parseInt(pagina, 10) || 1);
  const base = out.replace(/\.png$/i, "");
  fs.mkdirSync(path.dirname(path.resolve(out)), { recursive: true });
  // -singlefile: grava <base>.png sem sufixo de página; -scale-to: lado maior em px; nada de fonte externa nem rede
  execFileSync(exe, ["-png", "-f", String(n), "-l", String(n), "-singlefile", "-scale-to", String(Math.max(256, Math.min(4000, +lado || 2000))),
    path.resolve(pdf), base], { stdio: ["ignore", "ignore", "pipe"], timeout: 120000 });
  const arq = base + ".png";
  if (!fs.existsSync(arq)) { const e = new Error(`a página ${n} não saiu`); e.codigo = 1; throw e; }
  return arq;
}

module.exports = { rasterizar };

if (require.main === module) {
  const o = args(process.argv.slice(2));
  const pdf = o._?.[0];
  if (!pdf || !o.out) { console.error("uso: pagina_pdf.cjs <arquivo.pdf> --pagina N --out <saida.png> [--lado 2000]"); process.exit(2); }
  try { console.log(rasterizar(pdf, { pagina: o.pagina, out: o.out, lado: o.lado })); }
  catch (e) { console.error(String(e.message || e)); process.exit(e.codigo ?? 1); }
}
