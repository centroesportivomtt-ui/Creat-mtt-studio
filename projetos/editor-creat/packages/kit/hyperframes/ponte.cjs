#!/usr/bin/env node
// Ponte HyperFrames <-> motor (16/12/2026, onda 6, frente HyperFrames).
//
// O motor pede UM bloco do registro (estilo de legenda, transição ou título) com texto e tempo; a ponte monta um projeto
// HyperFrames num diretório temporário a partir do arquivo vendorizado em hyperframes/fontes/ (Apache-2.0, ver
// LICENCA-hyperframes.md), adapta o arquivo pela receita do registro (palavras, páginas, palavra-chave, medidas, fontes
// locais, GSAP local, nada de rede) e renderiza uma sequência PNG RGBA (fundo transparente) que a composição atual cola
// por cima do quadro do kit, na posição devolvida (x, y).
//
//   node hyperframes/ponte.cjs pedido.json            -> imprime "HFSTATS {...}" e grava <saida>/quadro_00000.png...
//   node hyperframes/ponte.cjs --ver                  -> imprime "HFVER {...}" (binário, versão, Node) ou sai com 3 se ausente
//   node hyperframes/ponte.cjs --montar pedido.json   -> só monta o projeto (teste, sem render); imprime "HFPROJ <dir>"
//
// Pedido: {bloco, formato:{w,h,fps}, escala, duracao, palavras:[{p,i,f,chave}], paginas:[[i0,i1]...], texto,
//          variaveis:{}, zona:{topo,base,esquerda,direita}, saida}
// Tempo das palavras: relativo ao início do bloco. O quadro k da saída mostra o instante k/fps do bloco.
//
// Binário: HYPERFRAMES_BIN, ou hyperframes instalado em /opt/hyperframes, no kit ou no NODE_PATH. Ausente: sai com 3
// ("HF_AUSENTE"); o motor cai para o modelo atual do kit com aviso (nunca quebra o filme).
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const AQUI = __dirname;
const KIT = path.resolve(AQUI, "..");
const VERSAO_FIXADA = "0.10.46";
const SAIDA_AUSENTE = 3;
// 16/12/2026 (onda 8): o HyperFrames 0.10.46 pede Node >= 22.19 (`node_minimo` do registro). Antes a ponte não conferia: com
// Node mais velho o render quebrava no meio (HF_FALHOU) depois de montar o projeto. Agora `--ver` diz a versão do Node e se
// ela serve, e o render sai com 7 ("HF_NODE_VELHO") antes de começar; o motor cai para o bloco do kit com aviso.
const SAIDA_NODE_VELHO = 7;

function nodeMinimo() {
  try { return String(registro().node_minimo || "22.19.0"); } catch (_) { return "22.19.0"; }
}

function versaoMenor(a, b) {
  // a < b, comparando os três números (22.9.0 < 22.19.0); o que não for número conta como 0
  const pa = String(a).replace(/^v/, "").split(".").map((x) => parseInt(x, 10) || 0);
  const pb = String(b).replace(/^v/, "").split(".").map((x) => parseInt(x, 10) || 0);
  for (let k = 0; k < 3; k++) {
    if ((pa[k] || 0) !== (pb[k] || 0)) return (pa[k] || 0) < (pb[k] || 0);
  }
  return false;
}

function nodeServe(versao) {
  return !versaoMenor(versao || process.versions.node, nodeMinimo());
}
const FONTES_KIT = path.join(KIT, "assets", "fonts");

// famílias que os arquivos do HyperFrames pedem ao Google Fonts -> arquivo local do kit (OFL). Nenhuma fonte vem da rede.
const FAMILIAS = {
  "Montserrat": [{ arq: "Montserrat-VF.ttf", peso: "100 900" }],
  "Poppins": [{ arq: "Poppins-Bold.ttf", peso: "600 700" }, { arq: "Poppins-ExtraBold.ttf", peso: "800 900" }],
  "Inter": [{ arq: "Inter-Light.otf", peso: "100 300" }, { arq: "Inter-Regular.otf", peso: "400" }, { arq: "static_InterMedium.ttf", peso: "500 700" }, { arq: "static_InterBlack.ttf", peso: "800 900" }],
  "Playfair Display": [{ arq: "PlayfairDisplay-VF.ttf", peso: "400 900" }, { arq: "PlayfairDisplay-Italic-VF.ttf", peso: "400 900", estilo: "italic" }],
  "Instrument Serif": [{ arq: "InstrumentSerif-Regular.ttf", peso: "400" }, { arq: "InstrumentSerif-Italic.ttf", peso: "400", estilo: "italic" }],
  "Anton": [{ arq: "Anton-Regular.ttf", peso: "100 900" }],
  "Gabarito": [{ arq: "Gabarito-VF.ttf", peso: "400 900" }],
  "Space Grotesk": [{ arq: "SpaceGrotesk-VF.ttf", peso: "300 700" }],
  "Outfit": [{ arq: "Outfit-VF.ttf", peso: "100 900" }],
};

function registro() {
  return JSON.parse(fs.readFileSync(path.join(AQUI, "registro.json"), "utf8"));
}

function acharBinario() {
  const cand = [];
  if (process.env.HYPERFRAMES_BIN) cand.push(process.env.HYPERFRAMES_BIN);
  cand.push("/opt/hyperframes/node_modules/hyperframes/bin/hyperframes.mjs");
  for (const base of [KIT, ...(process.env.NODE_PATH || "").split(path.delimiter).filter(Boolean)]) {
    cand.push(path.join(base, base === KIT ? "node_modules" : "", "hyperframes", "bin", "hyperframes.mjs"));
  }
  for (const c of cand) {
    try { if (c && fs.statSync(c).isFile()) return c; } catch (_) { /* segue */ }
  }
  return null;
}

function versaoDe(bin) {
  // a versão vem do package.json ao lado do binário (sem rodar o CLI: rápido e sem rede)
  for (const p of [path.join(path.dirname(bin), "..", "package.json"), path.join(path.dirname(bin), "..", "lib", "node_modules", "hyperframes", "package.json")]) {
    try { return JSON.parse(fs.readFileSync(p, "utf8")).version; } catch (_) { /* segue */ }
  }
  return null;
}

function envHF() {
  // telemetria, checagem de atualização e instalação automática desligadas (regra da casa: versão fixada, nada de rede)
  return { ...process.env, HYPERFRAMES_NO_TELEMETRY: "1", HYPERFRAMES_NO_UPDATE_CHECK: "1", HYPERFRAMES_NO_AUTO_INSTALL: "1",
    HYPERFRAMES_NO_OPTIONAL_INSTALL: "1", HYPERFRAMES_SKIP_SKILLS: "1", DO_NOT_TRACK: "1" };
}

// ------------------------------------------------------------------ adaptação do arquivo
function fimDoLiteral(s, ini) {
  // índice logo depois do ']' que fecha o '[' em s[ini], pulando texto entre aspas
  let prof = 0, q = null;
  for (let k = ini; k < s.length; k++) {
    const c = s[k];
    if (q) { if (c === "\\") k++; else if (c === q) q = null; continue; }
    if (c === '"' || c === "'" || c === "`") { q = c; continue; }
    if (c === "[") prof++;
    else if (c === "]") { prof--; if (prof === 0) return k + 1; }
  }
  return -1;
}

function trocarArray(s, nome, valorJs, emSet = false) {
  // troca `var NOME = [ ... ]` (ou `var NOME = new Set([ ... ])`) pelo valor dado; devolve [texto, trocou]
  const re = new RegExp("var\\s+" + nome + "\\s*=\\s*" + (emSet ? "new Set\\(\\s*" : ""));
  const m = re.exec(s);
  if (!m) return [s, false];
  const ini = m.index + m[0].length;
  if (s[ini] !== "[") return [s, false];
  const fim = fimDoLiteral(s, ini);
  if (fim < 0) return [s, false];
  // 23/12: o valor mora dentro de um <script>; "<" vira \u003c (a mesma letra para o JavaScript) para nenhum texto de legenda, venha
  // da tela, da conversa ou da transcrição, fechar a marca e virar código no navegador que monta o filme
  return [s.slice(0, ini) + valorJs.replace(/</g, "\\u003c") + s.slice(fim), true];
}

function limpa(p) {
  return String(p).replace(/^[~*]+|\*+$/g, "").trim();
}

function paginasPadrao(pal, porPagina) {
  // reserva (o motor sempre manda `paginas`, feitas com a regra da casa: overlay.paginas_cineticas)
  const out = [];
  let a = 0;
  for (let k = 1; k <= pal.length; k++) {
    const quebra = k === pal.length || k - a >= porPagina || pal[k].i - pal[k - 1].f > 0.45 || /[.!?]$/.test(limpa(pal[k - 1].p));
    if (quebra) { out.push([a, k - 1]); a = k; }
  }
  return out;
}

function gruposObjetos(pal, pags) {
  return pags.map(([a, b], n) => {
    const prox = n + 1 < pags.length ? pal[pags[n + 1][0]].i : Infinity;
    return { wordStart: a, wordEnd: b, start: pal[a].i, end: Math.min(pal[b].f + 0.5, prox - 0.05) };
  });
}

function blocosEditorial(pal, pags) {
  // [índice, tipo]: n normal, e ênfase grande (a palavra-chave); a página vira duas linhas
  return pags.map(([a, b]) => {
    const idx = [];
    for (let k = a; k <= b; k++) idx.push([k, pal[k].chave ? "e" : "n"]);
    if (idx.length === 1) return { line1: idx, line2: null };
    const meio = Math.ceil(idx.length / 2);
    return { line1: idx.slice(0, meio), line2: idx.slice(meio) };
  });
}

function blocosParallax(pal, pags) {
  // a palavra-chave vai para trás (3D vermelha); as outras na frente
  return pags.map(([a, b]) => {
    const atras = [], frente = [];
    for (let k = a; k <= b; k++) (pal[k].chave ? atras : frente).push([k]);
    return { behind: atras.length ? atras : null, front: frente.length ? frente : null };
  });
}

function caixa(rec, ped) {
  // área do bloco no quadro do filme: "zona" (dentro da zona segura do kit) ou "tela" (quadro inteiro)
  const W = ped.formato.w, H = ped.formato.h;
  if ((rec.area || "zona") === "tela") return { x: 0, y: 0, w: W, h: H };
  const z = ped.zona || { topo: 285, base: 440, esquerda: 60, direita: 120 };
  const w = W - z.esquerda - z.direita, h = H - z.topo - z.base;
  return { x: z.esquerda, y: z.topo, w: w - (w % 2), h: h - (h % 2) };
}

function fontFace(texto) {
  let css = "";
  const usadas = new Set();
  for (const [fam, arqs] of Object.entries(FAMILIAS)) {
    if (!new RegExp("[\"'\\s,:]" + fam.replace(/ /g, "[ +]") + "[\"'\\s,;:&]").test(texto)) continue;
    for (const a of arqs) {
      css += `@font-face{font-family:"${fam}";src:url("fonts/${a.arq}");font-weight:${a.peso};font-style:${a.estilo || "normal"};font-display:block}\n`;
      usadas.add(a.arq);
    }
  }
  return { css, usadas: [...usadas] };
}

function adaptar(rec, ped, cx) {
  let s = fs.readFileSync(path.join(AQUI, "fontes", rec.fonte), "utf8");
  const avisos = [];
  // 1) rede fora: GSAP local e fontes do Google trocadas por arquivos do kit
  s = s.replace(/https:\/\/cdn\.jsdelivr\.net\/npm\/gsap@[0-9.]+\/dist\/gsap\.min\.js/g, "gsap.min.js");
  s = s.replace(/<link\b[^>]*fonts\.(googleapis|gstatic)\.com[^>]*>/gs, "");
  // 2) medidas: 1920x1080 (paisagem do catálogo) vira a caixa do bloco
  if (rec.medidas !== false) {
    s = s.replace(/\b1920\b/g, "\u0001W").replace(/\b1080\b/g, "\u0001H").replace(/\u0001W/g, String(cx.w)).replace(/\u0001H/g, String(cx.h));
  }
  // 3) duração do bloco (atributo da composição raiz e dos clips do mesmo tamanho)
  const dur = Math.max(0.2, Number(ped.duracao) || 1);
  if (rec.duracao_original) {
    s = s.split(`data-duration="${rec.duracao_original}"`).join(`data-duration="${dur.toFixed(3)}"`);
    for (const dj of [].concat(rec.dur_js || [])) s = s.split(dj.replace("{D}", rec.duracao_original)).join(dj.replace("{D}", dur.toFixed(3)));
  }
  // 4) palavras, páginas e palavra-chave (legendas)
  const pal = (ped.palavras || []).map((w) => ({ p: limpa(w.p), i: Number(w.i), f: Number(w.f), chave: !!w.chave }));
  if (rec.palavras) {
    if (!pal.length) throw new Error("legenda sem palavras");
    const arr = pal.map((w) => ({ text: w.p, start: +w.i.toFixed(3), end: +w.f.toFixed(3), ...(w.chave ? { accent: true, emphasis: true } : {}) }));
    let ok;
    [s, ok] = trocarArray(s, rec.palavras, JSON.stringify(arr));
    if (!ok) throw new Error(`receita: variável ${rec.palavras} não achada em ${rec.fonte}`);
    const pags = (ped.paginas && ped.paginas.length ? ped.paginas : paginasPadrao(pal, rec.por_pagina || 4));
    if (rec.grupos) {
      const forma = rec.grupos.forma;
      const val = forma === "pares" ? pags : forma === "objetos" ? gruposObjetos(pal, pags)
        : forma === "editorial" ? blocosEditorial(pal, pags) : forma === "parallax" ? blocosParallax(pal, pags) : null;
      if (!val) throw new Error(`receita: forma de grupos desconhecida ${forma}`);
      [s, ok] = trocarArray(s, rec.grupos.var, JSON.stringify(val));
      if (!ok) throw new Error(`receita: variável ${rec.grupos.var} não achada em ${rec.fonte}`);
    }
    if (rec.chaves) {
      const val = rec.chaves.forma === "indices" ? pal.map((w, k) => (w.chave ? k : -1)).filter((k) => k >= 0)
        : pal.filter((w) => w.chave).map((w) => w.p.toLowerCase().replace(/[^\p{L}\p{N}]/gu, ""));
      [s, ok] = trocarArray(s, rec.chaves.var, JSON.stringify(val), true);
      if (!ok) avisos.push(`variável ${rec.chaves.var} não achada: sem palavra-chave`);
    }
  }
  // 5) trocas literais da receita ({TEXTO}, {LARG}, {COR} etc.)
  const texto = String(ped.texto || rec.texto_padrao || "").replace(/["\\<>]/g, "").slice(0, 40);
  const subst = { TEXTO: texto, LARG: String(cx.w), ALT: String(cx.h), LARG_UTIL: String(Math.round(cx.w * 0.86)), DUR: dur.toFixed(3),
    ...Object.fromEntries(Object.entries({ ...(rec.variaveis_padrao || {}), ...(ped.variaveis || {}) }).map(([k, v]) => [k.toUpperCase(), String(v).replace(/["\\<>]/g, "")])) };
  for (const [de, para] of rec.trocas || []) {
    const valor = para.replace(/\{([A-Z_]+)\}/g, (_, k) => (k in subst ? subst[k] : `{${k}}`));
    if (!s.includes(de)) { avisos.push(`troca não achada: ${de.slice(0, 40)}`); continue; }
    s = s.split(de).join(valor);
  }
  // 6) CSS da casa: fundo sempre transparente, fontes locais e o extra da receita
  const ff = fontFace(s);
  const css = `<style>${ff.css}html,body{background:transparent!important}${rec.css || ""}</style>`;
  s = s.includes("</head>") ? s.replace("</head>", css + "</head>") : css + s;
  if (rec.slot) s = s.replace("</body>", `<template data-slot="${rec.slot}"><div style="width:100%;height:100%;background:transparent"></div></template></body>`);
  // 7) nada de rede no render: qualquer http(s) que sobrou em src/href/url() derruba o bloco (cai para o kit)
  const rede = s.match(/(?:src|href)\s*=\s*["']https?:[^"']+|url\(\s*["']?https?:[^)]+/i);
  if (rede) throw new Error(`o bloco ainda busca na rede: ${rede[0].slice(0, 80)}`);
  return { html: s, fontes: ff.usadas, avisos };
}

function hospedeiro(rec, ped, cx) {
  // componente de "template" do catálogo (cortina, colagem): o runtime só monta a cópia do <template> dentro de uma
  // composição raiz. A casa escreve essa raiz (1080x1920, transparente), monta o componente pelo data-composition-src e
  // põe o slot vazio e transparente no documento (sem slot o componente desenharia um cartão de demonstração)
  const dur = Math.max(0.2, Number(ped.duracao) || 1).toFixed(3);
  const vars = JSON.stringify({ ...(rec.variaveis_padrao || {}), ...(ped.variaveis || {}) }).replace(/'/g, "");
  return `<!doctype html>
<html lang="pt-BR"><head><meta charset="UTF-8" /><script src="gsap.min.js"></script>
<style>html,body{margin:0;width:${cx.w}px;height:${cx.h}px;overflow:hidden;background:transparent}#casa{position:relative;width:${cx.w}px;height:${cx.h}px;overflow:hidden}</style></head>
<body><div id="casa" data-composition-id="casa" data-start="0" data-duration="${dur}" data-width="${cx.w}" data-height="${cx.h}">
<div id="bloco" data-composition-id="${rec.origem}" data-composition-src="compositions/components/${rec.fonte}" data-variable-values='${vars}' data-start="0" data-duration="${dur}" data-track-index="0" data-width="${cx.w}" data-height="${cx.h}" style="position:absolute;inset:0"></div>
</div>
<template data-slot="${rec.slot}"><div style="width:100%;height:100%;background:transparent"></div></template>
<script>window.__timelines = window.__timelines || {}; window.__timelines["casa"] = gsap.timeline({ paused: true }); window.__timelines["casa"].to({}, { duration: ${dur} }, 0);</script>
</body></html>`;
}

function montar(ped) {
  const reg = registro();
  const rec = reg.blocos[ped.bloco];
  if (!rec) throw new Error(`bloco desconhecido: ${ped.bloco}`);
  const cx = caixa(rec, ped);
  const { html, fontes, avisos } = rec.hospede ? { html: hospedeiro(rec, ped, cx), fontes: [], avisos: [] } : adaptar(rec, ped, cx);
  if (rec.hospede) rec.arquivos = [...(rec.arquivos || []), { de: rec.fonte, para: `compositions/components/${rec.fonte}` }];
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "hf-bloco-"));
  fs.writeFileSync(path.join(dir, "index.html"), html);
  fs.writeFileSync(path.join(dir, "hyperframes.json"), JSON.stringify({ paths: { blocks: "compositions", components: "compositions/components", assets: "assets" } }));
  fs.copyFileSync(path.join(KIT, "node_modules", "gsap", "dist", "gsap.min.js"), path.join(dir, "gsap.min.js"));
  fs.mkdirSync(path.join(dir, "fonts"));
  for (const f of fontes) fs.copyFileSync(path.join(FONTES_KIT, f), path.join(dir, "fonts", f));
  for (const extra of rec.arquivos || []) {
    const dest = path.join(dir, extra.para);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(path.join(AQUI, "fontes", extra.de), dest);
  }
  return { dir, rec, cx, avisos };
}

function renderizar(ped) {
  const bin = acharBinario();
  if (!bin) { console.error("HF_AUSENTE: hyperframes não instalado (HYPERFRAMES_BIN, /opt/hyperframes ou node_modules do kit)"); process.exit(SAIDA_AUSENTE); }
  const t0 = Date.now();
  const { dir, rec, cx, avisos } = montar(ped);
  if (rec.escala_nao && Math.abs((Number(ped.escala) || 1) - 1) > 1e-9) { fs.rmSync(dir, { recursive: true, force: true }); console.error("HF_SEM_ESCALA"); process.exit(6); }
  const saida = path.resolve(ped.saida);
  const tmpOut = saida.replace(/\/+$/, "") + ".hf-tmp";
  fs.rmSync(tmpOut, { recursive: true, force: true });
  const fps = Number(ped.formato.fps) || 30;
  const escala = Number(ped.escala) || 1;
  const args = [bin, "render", dir, "--format", "png-sequence", "--output", tmpOut, "--fps", String(fps),
    "--workers", String(Math.max(1, Math.min(4, Number(ped.workers) || 1))), "--quiet", "--no-browser-gpu"];
  if (Math.abs(escala - 1) > 1e-9) {
    // master 4K (16/12): o HyperFrames só aceita os tamanhos de catálogo no --resolution (medido: "1800x2388" sai com 2).
    // Quadro inteiro 1080x1920 (ou 1920x1080, 1080x1080) com escala 2 vira portrait-4k nativo (deviceScaleFactor 2, nunca
    // PNG ampliado). Caixa da zona segura com escala: ainda não; sai com 6 e o motor usa o modelo do kit, com aviso.
    const preset = Math.abs(escala - 2) < 1e-9 && { "1080x1920": "portrait-4k", "1920x1080": "landscape-4k", "1080x1080": "square-4k" }[`${cx.w}x${cx.h}`];
    if (!preset) { console.error(`HF_SEM_ESCALA: escala ${escala} numa caixa ${cx.w}x${cx.h}`); process.exit(6); }
    args.push("--resolution", preset);
  }
  const r = spawnSync(process.execPath, args, { cwd: dir, env: envHF(), encoding: "utf8", timeout: Number(ped.timeout_s || 900) * 1000, maxBuffer: 64 << 20 });
  const log = `${r.stdout || ""}\n${r.stderr || ""}`;
  let quadros = [];
  try { quadros = fs.readdirSync(tmpOut).filter((f) => /^frame_\d+\.png$/.test(f)).sort(); } catch (_) { /* sem saída */ }
  if (r.status !== 0 || !quadros.length) {
    fs.rmSync(dir, { recursive: true, force: true });
    fs.rmSync(tmpOut, { recursive: true, force: true });
    console.error(`HF_FALHOU (${r.status}${r.error ? " " + r.error.code : ""}): ${log.split("\n").filter((l) => /error|Error|falh|fail/i.test(l)).slice(-4).join(" | ").slice(0, 600)}`);
    process.exit(4);
  }
  fs.rmSync(saida, { recursive: true, force: true });
  fs.mkdirSync(saida, { recursive: true });
  quadros.forEach((f, k) => fs.renameSync(path.join(tmpOut, f), path.join(saida, `quadro_${String(k).padStart(5, "0")}.png`)));
  fs.rmSync(tmpOut, { recursive: true, force: true });
  if (!process.env.HF_MANTER_PROJETO) fs.rmSync(dir, { recursive: true, force: true });
  const st = { bloco: ped.bloco, quadros: quadros.length, fps, x: cx.x, y: cx.y, w: cx.w, h: cx.h, escala, ms: Date.now() - t0,
    ms_quadro: Math.round((Date.now() - t0) / quadros.length), versao: versaoDe(bin), avisos,
    captura: /falling back to screenshot/.test(log) ? "screenshot" : "beginFrame" };
  console.log("HFSTATS " + JSON.stringify(st));
}

function main() {
  const a = process.argv.slice(2);
  if (a[0] === "--ver") {
    const bin = acharBinario();
    if (!bin) { console.error("HF_AUSENTE"); process.exit(SAIDA_AUSENTE); }
    const v = versaoDe(bin);
    console.log("HFVER " + JSON.stringify({ bin, versao: v, fixada: VERSAO_FIXADA, confere: v === VERSAO_FIXADA,
      node: process.versions.node, node_minimo: nodeMinimo(), node_ok: nodeServe() }));
    return;
  }
  if (a[0] === "--montar") {
    const ped = JSON.parse(fs.readFileSync(a[1], "utf8"));
    const m = montar(ped);
    console.log("HFPROJ " + JSON.stringify({ dir: m.dir, caixa: m.cx, avisos: m.avisos }));
    return;
  }
  if (!a[0]) { console.error("uso: ponte.cjs pedido.json | --ver | --montar pedido.json"); process.exit(2); }
  if (!nodeServe()) { console.error(`HF_NODE_VELHO: Node ${process.versions.node} < ${nodeMinimo()}`); process.exit(SAIDA_NODE_VELHO); }
  renderizar(JSON.parse(fs.readFileSync(a[0], "utf8")));
}

if (require.main === module) {
  try { main(); } catch (e) { console.error("HF_ERRO: " + (e && e.message)); process.exit(5); }
}
module.exports = { adaptar, caixa, trocarArray, paginasPadrao, acharBinario, FAMILIAS, VERSAO_FIXADA, versaoMenor, nodeServe, nodeMinimo,
  SAIDA_NODE_VELHO };
