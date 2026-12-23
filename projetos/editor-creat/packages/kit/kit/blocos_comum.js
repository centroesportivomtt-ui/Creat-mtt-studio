// PEÇAS COMUNS DOS BLOCOS DA ONDA 5 (16/12/2026, releitura do editor, "cada filme com a sua cara").
// Por quê: os quatro modelos novos (corte_vertical, marca_texto, contador, produto_palavra) dividem a mesma régua de texto
// sobre a cena: fonte escolhida por nome (o diretor varia a família de filme para filme), cor por nome ou #hex, medida pelo
// desenho da letra (canvas), quebra em linhas antes de encolher, zona segura da casa e sombra dura de leitura (sem caixa,
// sem halo). Também a mola analítica: a curva do "spring" dos blocos de fora (motion/react) virou função pura de t, porque o
// render é por seek (nada de relógio, nada de requestAnimationFrame).
import { luminancia } from "./destaque.js";
import { solta } from "./sentido.js";

export const CORES = { creme: "#F4EFE4", branco: "#FFFFFF", vermelho: "#E5231B", ambar: "#F5B84D", dourado: "#D9B45A",
  breu: "#0B0B0C", lima: "#C6F432", ciano: "#4FD1E8", rosa: "#FF5C8A" };

export function cor(nome, padrao = CORES.creme) {
  if (!nome) return padrao;
  if (CORES[nome]) return CORES[nome];
  return /^#[0-9a-f]{6}$/i.test(String(nome)) ? String(nome) : padrao;
}

// régua da checagem "legenda-clara": letra clara passa em 0,5; cor de marca escura (vermelho Aba 71, ~0,18) em 0,15
export function minimoLum(hex) {
  const l = luminancia(hex);
  return l >= 0.5 ? 0.5 : l >= 0.15 ? 0.15 : Math.max(0.01, +(l * 0.9).toFixed(3));
}

// famílias por nome. caixa: "alta" força maiúsculas, "baixa" minúsculas, null mantém como veio
export const FONTES = {
  anton: { familia: "Anton", peso: 400, estilo: "normal", caixa: "alta", espaco: "0.005em" },
  inter: { familia: "Inter", peso: 900, estilo: "normal", caixa: "baixa", espaco: "-0.035em" },
  serif: { familia: "Instrument Serif", peso: 400, estilo: "italic", caixa: null, espaco: "0" },
  mono: { familia: "JetBrains Mono", peso: 700, estilo: "normal", caixa: "alta", espaco: "0.02em" },
  lilita: { familia: "Lilita One", peso: 400, estilo: "normal", caixa: "alta", espaco: "0.01em" },
  montserrat: { familia: "Montserrat", peso: 900, estilo: "normal", caixa: "alta", espaco: "-0.01em" },
};

export const fonte = (nome) => FONTES[nome] ?? FONTES.anton;
export const fonteCss = (f, px) => `${f.estilo} ${f.peso} ${px}px "${f.familia}"`;
export const caixaDe = (f, s) => (f.caixa === "alta" ? String(s).toUpperCase() : f.caixa === "baixa" ? String(s).toLowerCase() : String(s));

const g = document.createElement("canvas").getContext("2d");
export function largura(txt, f, px) {
  g.font = fonteCss(f, px);
  g.letterSpacing = f.espaco && f.espaco !== "0" ? `${parseFloat(f.espaco) * px}px` : "0px";
  const w = g.measureText(txt).width;
  g.letterSpacing = "0px";
  return w;
}

// desenho vertical com acento e descendente (É, Ç, g): a caixa de recorte nunca corta letra
export function metricas(f, px) {
  g.font = fonteCss(f, px);
  const m = g.measureText("ÉÇÃÁHgjpQ");
  const fm = g.measureText("H");
  return { asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), cap: fm.actualBoundingBoxAscent,
    fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
}

// faixa útil da casa: zona segura menos 14 px de cada lado (a mesma de palavra_tela)
export function faixa(ctx) {
  const L = ctx.ZONA.esquerda + 14, R = ctx.W - ctx.ZONA.direita - 14;
  return { L, R, cx: (L + R) / 2, larg: R - L };
}

// melhor quebra de uma frase em n linhas (2 ou 3): a que deixa a linha mais larga menor. `semSolta` (23/12, filme do olhar de hoje):
// nenhuma linha com um artigo ou preposição sozinho
export function quebrar(txt, n, f, semSolta = false) {
  const ps = String(txt).trim().split(/\s+/);
  if (n <= 1 || ps.length < 2) return [ps.join(" ")];
  let melhor = [ps.join(" ")], wMin = semSolta ? 1e6 : Infinity;
  const tenta = (cortes) => {
    const linhas = [];
    let a = 0;
    for (const k of [...cortes, ps.length]) { linhas.push(ps.slice(a, k).join(" ")); a = k; }
    const w = Math.max(...linhas.map((s) => largura(s, f, 100) + (semSolta && solta(s) ? 1e6 : 0)));
    if (w < wMin) { wMin = w; melhor = linhas; }
  };
  for (let i = 1; i < ps.length; i++) {
    if (n === 2) tenta([i]);
    else for (let j = i + 1; j < ps.length; j++) tenta([i, j]);
  }
  return melhor;
}

// linhas e corpo: "|" força a quebra; senão quebra (até `maxLinhas`) antes de encolher abaixo de 80% do alvo
export function arrumar(texto, f, alvoPx, larguraUtil, { maxLinhas = 3, folga = 1.0, semSolta = false } = {}) {
  const cru = caixaDe(f, String(texto ?? "").trim());
  const cabe = (linhas) => Math.floor(Math.min(...linhas.map((s) => (larguraUtil * 0.98) / folga / (Math.max(1, largura(s, f, 100)) / 100))));
  let linhas = cru.includes("|") ? cru.split("|").map((s) => s.trim()).filter(Boolean).slice(0, maxLinhas) : [cru];
  if (!cru.includes("|")) {
    for (let n = 2; n <= maxLinhas && cabe(linhas) < alvoPx * 0.8 && /\s/.test(cru); n++) linhas = quebrar(cru, n, f, semSolta);
  }
  return { linhas, px: Math.max(12, Math.min(alvoPx, cabe(linhas))) };
}

// contorno de 1 px + sombra dura + véu justo: lê sobre camiseta branca e sobre parede escura, sem caixa (receita de palavra_tela)
export function sombraLeitura(px, clara = true) {
  if (!clara) return `0 0 1px rgba(255,255,255,0.9), 0 ${Math.max(2, Math.round(px * 0.035))}px 0 rgba(255,255,255,0.55)`;
  return `0 0 1px rgba(11,11,11,0.95), 0 0 2px rgba(11,11,11,0.6), 0 ${Math.max(2, Math.round(px * 0.05))}px 0 rgba(11,11,11,0.92), 0 2px 12px rgba(11,11,11,0.45)`;
}

// MOLA analítica (massa 1): x(t) de 0 a 1 com rigidez k e amortecimento c, nos três regimes. `fim`: a partir dali é 1 exato
// (o que pousa fica parado: a cauda microscópica da mola não pode mexer meio pixel depois do pouso).
export function mola(t, { k = 190, c = 22, fim = 0.7, escala = 1 } = {}) {
  if (t <= 0) return 0;
  if (t >= fim) return 1;
  const s = t * escala;
  const w0 = Math.sqrt(k), z = c / (2 * w0);
  if (z < 1) {
    const wd = w0 * Math.sqrt(1 - z * z);
    return 1 - Math.exp(-z * w0 * s) * (Math.cos(wd * s) + ((z * w0) / wd) * Math.sin(wd * s));
  }
  if (z === 1) return 1 - (1 + w0 * s) * Math.exp(-w0 * s);
  const r = w0 * Math.sqrt(z * z - 1), r1 = -z * w0 + r, r2 = -z * w0 - r;
  return 1 - (r2 * Math.exp(r1 * s) - r1 * Math.exp(r2 * s)) / (r2 - r1);
}

// tempo (s) que a mola leva até `alvo` (0,995): serve para encaixar a curva numa duração pedida
export function tempoDaMola(opcoes, alvo = 0.995) {
  let t = 0;
  while (t < 20 && mola(t, { ...opcoes, fim: Infinity }) < alvo) t += 0.002;
  return t;
}
