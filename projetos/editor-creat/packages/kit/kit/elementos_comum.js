// PEÇAS COMUNS DOS ELEMENTOS NA TELA (22/12/2026: emoji, seta, destaque, foto_flutuante, adesivo, icone_linha).
// Por quê: até aqui o editor só punha texto e cartão; editor humano aponta, circula, cola figura e mostra a foto do que está
// sendo dito. Duas peças servem os seis modelos:
//   1. figura: qualquer imagem (SVG do acervo, PNG recortado do cliente) vira canvas no dobro do tamanho, com a sombra num
//      canvas separado (a sombra se afasta quando a figura sobe) e, se pedido, o contorno branco de adesivo;
//   2. pincel: traço de marcador com pressão (engrossa e afina), tremor de mão e ponta redonda, que se DESENHA. É conta
//      própria (polígono em volta da linha), não tracejado: o traço cresce com a ponta viva, sem emenda. Mesmo papel do
//      rough.js/rough-notation (MIT), sem dependência nova e sem código deles.
// Regra do kit: tudo aqui é função pura de t e da semente. Nada de relógio nem de sorteio sem semente.
import { semente as gerador, clamp } from "./nucleo.js";
export { clamp };
import { luminancia } from "./destaque.js";

export const SAIDA = 0.18;                         // saída mais curta que a entrada (regra da casa)

// sementinha estável a partir de um texto (id da camada): o mesmo filme sai sempre igual, dois elementos saem diferentes
export function sementeDe(p, c) {
  if (Number.isFinite(+p.semente) && p.semente !== null && p.semente !== undefined && p.semente !== "") return Math.abs(Math.trunc(+p.semente)) >>> 0;
  let h = 2166136261;
  for (const ch of String(c.id)) h = Math.imul(h ^ ch.codePointAt(0), 16777619);
  return h >>> 0;
}

export const suave = (x) => { const k = clamp(x); return k * k * (3 - 2 * k); };
export const saiEm = (x) => { const k = clamp(x); return k * k * k; };

// ---------------------------------------------------------------- imagem -> canvas
// SVG sem width/height é desenhado pelo canvas em 300x150 (ou nem é): as medidas saem do viewBox antes de carregar.
async function abrirImagem(url) {
  const img = new Image();
  let src = String(url ?? "");
  if (/\.svg($|\?)/i.test(src)) {
    const r = await fetch(src);
    if (!r.ok) throw new Error(`imagem não encontrada (${src.slice(0, 80)})`);
    const doc = new DOMParser().parseFromString(await r.text(), "image/svg+xml");
    const s = doc.documentElement;
    const vb = (s.getAttribute("viewBox") ?? "").split(/[\s,]+/).map(Number);
    const w = parseFloat(s.getAttribute("width")) || vb[2] || 100, h = parseFloat(s.getAttribute("height")) || vb[3] || 100;
    if (vb.length !== 4) s.setAttribute("viewBox", `0 0 ${w} ${h}`);
    const k = 1024 / Math.max(w, h);
    s.setAttribute("width", String(w * k)); s.setAttribute("height", String(h * k));
    src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(s));
  }
  img.src = src;
  await img.decode();
  return img;
}

export function novaTela(w, h) {
  const tela = document.createElement("canvas");
  tela.width = Math.max(1, Math.round(w)); tela.height = Math.max(1, Math.round(h));
  const g = tela.getContext("2d", { willReadFrequently: true });
  g.imageSmoothingQuality = "high";
  return [tela, g];
}

// imagem num canvas de lado maior `lado` px (já no dobro da tela). SVG passa por uma tela 2x maior antes: os filtros do
// emoji não têm borda suave e, desenhados direto, saem com degrau.
export async function rasterizar(url, lado) {
  const img = await abrirImagem(url);
  const nw = img.naturalWidth, nh = img.naturalHeight;
  const vetor = /\.svg($|\?)/i.test(String(url));
  const k = vetor ? lado / Math.max(nw, nh) : Math.min(lado / Math.max(nw, nh), 2);
  const [tela, g] = novaTela(nw * k, nh * k);
  if (vetor) {
    const [maior, gm] = novaTela(tela.width * 2, tela.height * 2);
    gm.drawImage(img, 0, 0, maior.width, maior.height);
    g.drawImage(maior, 0, 0, tela.width, tela.height);
  } else g.drawImage(img, 0, 0, tela.width, tela.height);
  return tela;
}

// corta o vazio em volta do desenho (PNG do cliente com margem transparente): o tamanho pedido vale para a figura, não para o ar
export function aparar(tela, limiar = 24) {
  const { width: w, height: h } = tela;
  const d = tela.getContext("2d", { willReadFrequently: true }).getImageData(0, 0, w, h).data;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (d[(y * w + x) * 4 + 3] > limiar) {
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  if (x1 < 0) return tela;
  const [nova, g] = novaTela(x1 - x0 + 1, y1 - y0 + 1);
  g.drawImage(tela, -x0, -y0);
  return nova;
}

function tingir(tela, cor) {
  const [t, g] = novaTela(tela.width, tela.height);
  g.drawImage(tela, 0, 0);
  g.globalCompositeOperation = "source-in";
  g.fillStyle = cor;
  g.fillRect(0, 0, t.width, t.height);
  return t;
}

// contorno de adesivo: a silhueta carimbada em volta (48 direções, dois raios) por baixo da arte
export function comContorno(tela, raio, cor = "#FFFFFF") {
  const pad = Math.ceil(raio) + 2;
  const [t, g] = novaTela(tela.width + pad * 2, tela.height + pad * 2);
  const forma = tingir(tela, cor);
  for (const r of [raio * 0.5, raio]) for (let i = 0; i < 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    g.drawImage(forma, pad + Math.cos(a) * r, pad + Math.sin(a) * r);
  }
  g.drawImage(tela, pad, pad);
  return t;
}

// a sombra da própria forma, num canvas maior (cabe o desfoque)
export function sombraDe(tela, borrao) {
  const pad = Math.ceil(borrao * 3);
  const [t, g] = novaTela(tela.width + pad * 2, tela.height + pad * 2);
  g.filter = `blur(${borrao}px)`;
  g.drawImage(tingir(tela, "#000000"), pad, pad);
  return { tela: t, pad };
}

// Põe a figura na tela: caixa (gira e escala) com a sombra atrás. `mover({x, y, giro, sx, sy, alfa, altura})`: `altura` 0..1
// é o quanto a figura está longe da tela (a sombra se afasta e clareia).
export function figura(ctx, pai, tela, { cx, cy, w, classe, contorno = 0, corContorno, origem = "50% 60%", forcaSombra = 0.42 }) {
  const { el } = ctx;
  const dens = tela.width / w;
  const arte = contorno > 0 ? comContorno(tela, contorno * dens, corContorno) : tela;
  const lw = arte.width / dens, lh = arte.height / dens;
  const borrao = Math.max(6, lw * 0.045);
  const s = sombraDe(arte, borrao * dens);
  const caixa = el("div", classe, pai, { position: "absolute", left: (cx - lw / 2).toFixed(2) + "px", top: (cy - lh / 2).toFixed(2) + "px",
    width: lw.toFixed(2) + "px", height: lh.toFixed(2) + "px", transformOrigin: origem, willChange: "transform" });
  const px = (v) => (v / dens).toFixed(2) + "px";
  Object.assign(s.tela.style, { position: "absolute", left: px(-s.pad), top: px(-s.pad), width: px(s.tela.width), height: px(s.tela.height), willChange: "transform" });
  Object.assign(arte.style, { position: "absolute", left: "0", top: "0", width: px(arte.width), height: px(arte.height) });
  caixa.append(s.tela, arte);
  return { caixa, arte, sombra: s.tela, w: lw, h: lh,
    mover({ x = 0, y = 0, giro = 0, sx = 1, sy = 1, alfa = 1, altura = 0, extra = "" } = {}) {
      caixa.style.transform = `translate(${x.toFixed(2)}px,${y.toFixed(2)}px) ${extra} rotate(${giro.toFixed(3)}deg) scale(${sx.toFixed(4)},${sy.toFixed(4)})`;
      caixa.style.opacity = clamp(alfa).toFixed(3);
      const d = lw * (0.035 + 0.16 * altura);
      s.tela.style.transform = `translate(${(d * 0.25).toFixed(2)}px,${d.toFixed(2)}px)`;
      s.tela.style.opacity = (forcaSombra * (1 - 0.45 * clamp(altura))).toFixed(3);
    } };
}

// ---------------------------------------------------------------- pincel
// ruído liso de baixa frequência (soma de senos com fase da semente): a mão treme devagar, não vibra
function onda(rnd, freqs) {
  const fs = freqs.map((f) => ({ f: f * (0.8 + 0.4 * rnd()), p: rnd() * Math.PI * 2, a: 0.6 + 0.8 * rnd() }));
  const tot = fs.reduce((s, x) => s + x.a, 0);
  return (u) => fs.reduce((s, x) => s + x.a * Math.sin(u * x.f * Math.PI * 2 + x.p), 0) / tot;
}

function reamostrar(pts, n) {
  const ac = [0];
  for (let i = 1; i < pts.length; i++) ac.push(ac[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const L = ac[ac.length - 1] || 1, out = [];
  for (let k = 0, i = 1; k <= n; k++) {
    const alvo = (k / n) * L;
    while (i < pts.length - 1 && ac[i] < alvo) i++;
    const f = (alvo - ac[i - 1]) / Math.max(1e-6, ac[i] - ac[i - 1]);
    out.push([pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * f, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * f]);
  }
  return { pts: out, L };
}

// pincel(pontos, {semente, esp}) -> (a, b, quadro) => "d" do trecho a..b (0..1) do traço. `quadro` (0, 1, 2) é a variação
// da fervura: o mesmo risco redesenhado, como animação feita à mão.
export function pincel(pontos, { semente = 1, esp = 18, tremor = 1, ponta0 = 0.55, ponta1 = 0.42, preso = false } = {}) {
  // um ponto a cada 8 px (de 130 a 420): com quantidade fixa, o coração do tamanho da tela saía facetado
  const N = Math.max(130, Math.min(420, Math.round(pontos.reduce((q, v, i) => (i ? q + Math.hypot(v[0] - pontos[i - 1][0], v[1] - pontos[i - 1][1]) : 0), 0) / 8)));
  const { pts, L } = reamostrar(pontos, N);
  const ciclos = Math.max(1.2, L / 260);
  const variantes = [0, 1, 2].map((v) => {
    const base = gerador(semente), ferve = gerador(semente * 31 + v * 977 + 7);
    const oB = onda(base, [ciclos * 0.5, ciclos]), eB = onda(base, [ciclos * 0.6, ciclos * 1.4]);
    const oV = onda(ferve, [ciclos * 1.2, ciclos * 2]), lA = onda(ferve, [ciclos * 5, ciclos * 9]), lB = onda(ferve, [ciclos * 6, ciclos * 8]);
    return pts.map((p, i) => {
      const u = i / N, a = pts[Math.max(0, i - 1)], b = pts[Math.min(N, i + 1)];
      const dx = b[0] - a[0], dy = b[1] - a[1], m = Math.hypot(dx, dy) || 1, nx = -dy / m, ny = dx / m;
      const solto = preso ? suave(Math.min(u, 1 - u) / 0.12) : 1;              // `preso`: as pontas não saem do lugar nem da grossura
      const des = esp * tremor * (0.16 * oB(u) + 0.045 * oV(u)) * solto;
      const pressao = (0.86 + 0.14 * (1 - solto) + 0.16 * eB(u) * solto) * (ponta0 + (1 - ponta0) * suave(u / 0.1)) * (ponta1 + (1 - ponta1) * suave((1 - u) / 0.16));
      const w = (esp / 2) * pressao;
      return { x: p[0] + nx * des, y: p[1] + ny * des, nx, ny, e: w * (1 + 0.05 * lA(u) * solto), d: w * (1 + 0.05 * lB(u) * solto) };
    });
  });
  const f = (v) => v.toFixed(1);
  return (de, ate, quadro = 0) => {
    const V = variantes[((quadro % 3) + 3) % 3];
    const i0 = clamp(de) * N, i1 = clamp(ate) * N;
    if (i1 - i0 < 0.4) return "";
    const em = (x) => {
      const i = Math.min(N - 1, Math.floor(x)), k = x - i, A = V[i], B = V[i + 1], o = {};
      for (const c of ["x", "y", "nx", "ny", "e", "d"]) o[c] = A[c] + (B[c] - A[c]) * k;
      return o;
    };
    const seq = [em(i0)];
    for (let i = Math.floor(i0) + 1; i < i1; i++) seq.push(V[i]);
    seq.push(em(i1));
    const ida = seq.map((q) => `${f(q.x + q.nx * q.e)} ${f(q.y + q.ny * q.e)}`);
    const volta = seq.map((q) => `${f(q.x - q.nx * q.d)} ${f(q.y - q.ny * q.d)}`).reverse();
    const fim = seq[seq.length - 1], ini = seq[0], r1 = (fim.e + fim.d) / 2, r0 = (ini.e + ini.d) / 2;
    // pontas redondas: a do fim é a caneta encostada na tela enquanto o traço anda
    return `M${ida[0]}L${ida.slice(1).join("L")}A${f(r1)} ${f(r1)} 0 0 0 ${volta[0]}L${volta.slice(1).join("L")}A${f(r0)} ${f(r0)} 0 0 0 ${ida[0]}Z`;
  };
}

// pontos de uma curva quadrática
export function curva(a, c, b, n = 60) {
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n, s = 1 - t;
    return [s * s * a[0] + 2 * s * t * c[0] + t * t * b[0], s * s * a[1] + 2 * s * t * c[1] + t * t * b[1]];
  });
}

// Todo traço tem contorno, como letreiro pintado: cor clara (amarelo, branco) com azul-escuro, cor escura (vermelho, verde) com
// branco. É a receita do filme do açougue aprovada pelo dono (22/12); `pedido` é a cor de contorno da paleta do filme.
export const TINTA = "#10223E";
export function filete(cor, pedido) {
  if (/^#[0-9a-f]{6}$/i.test(pedido ?? "")) return pedido;
  return luminancia(cor) < 0.42 ? "#FFFFFF" : TINTA;
}

const NS = "http://www.w3.org/2000/svg";
// Quadro de desenho: um SVG do tamanho da área do traço, com a sombra única e o filete embaixo de TODOS os traços.
export function quadroDeTraco(pai, classe, caixa, cor, esp, contorno) {
  const pad = esp * 2.4;
  const [x0, y0, x1, y1] = [caixa[0] - pad, caixa[1] - pad, caixa[2] + pad, caixa[3] + pad].map(Math.round);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", classe);
  svg.setAttribute("viewBox", `${x0} ${y0} ${x1 - x0} ${y1 - y0}`);
  Object.assign(svg.style, { position: "absolute", left: x0 + "px", top: y0 + "px", width: x1 - x0 + "px", height: y1 - y0 + "px", overflow: "visible",
    filter: `drop-shadow(0 ${(esp * 0.22).toFixed(1)}px ${(esp * 0.3).toFixed(1)}px rgba(0,0,0,0.5))`, willChange: "transform" });
  pai.appendChild(svg);
  const baixo = document.createElementNS(NS, "g"), cima = document.createElementNS(NS, "g");
  svg.append(baixo, cima);
  const f = filete(cor, contorno);
  return { svg, baixo, cima, novoTraco() {
    const a = document.createElementNS(NS, "path"), b = document.createElementNS(NS, "path");
    b.setAttribute("fill", cor);
    if (f) { a.setAttribute("fill", f); a.setAttribute("stroke", f); a.setAttribute("stroke-width", (esp * 0.42).toFixed(1)); a.setAttribute("stroke-linejoin", "round"); baixo.appendChild(a); }
    cima.appendChild(b);
    return (d) => { b.setAttribute("d", d); if (f) a.setAttribute("d", d); };
  } };
}

// ---------------------------------------------------------------- coração e letra à mão
// coração de quem desenha rápido: começa na covinha, desce por um lado, sobe pelo outro e passa um pouco do começo
export function coracao(cx, cy, w, semente = 1, n = 90, sobra = 0.05) {
  const r = gerador(semente), torto = (r() - 0.5) * 0.1, gordo = 0.94 + r() * 0.12, h = w * 0.92;
  return Array.from({ length: n + 1 }, (_, i) => {
    const a = (i / n) * Math.PI * 2 * (1 + sobra), s = Math.sin(a);
    // expoente 2 da metade para baixo: a ponta fecha em V (com o 3 da fórmula clássica ela afinava num bico de pingo); 2,5 em cima
    const x = (Math.sign(s) * Math.abs(s) ** (Math.cos(a) < 0 ? 2 : 2.5)) / 2, y = -(13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a)) / 29.5 - 0.07;
    return [cx + w * (x * (x > 0 ? gordo : 1) + torto * y), cy + h * (y + torto * x * 0.6)];
  });
}

// O traço do coração em duas metades, da reentrância à ponta de baixo, cada uma com ponta redonda e grossura cheia nas quinas.
// Num traço só, o polígono dobrava sobre si nas quinas: abria furo, cortava a ponta reta e deixava degrau na reentrância (22/12).
// Devolve [(k, quadro) => "d"]: k de 0 a 1 é o desenho inteiro, metade depois de metade.
export function tracosDoCoracao(cx, cy, w, { semente = 1, esp = 18, tremor = 0.6 } = {}) {
  const n = 180, pts = coracao(cx, cy, w, semente, n, 0), op = { esp, tremor, ponta0: 1, ponta1: 1, preso: true };
  const metades = [pincel(pts.slice(0, n / 2 + 1), { ...op, semente }), pincel(pts.slice(n / 2), { ...op, semente: semente + 53 })];
  return metades.map((d, i) => (k, quadro = 0) => d(0, clamp(k * 2 - i), quadro));
}

// Linha de letreiro. A altura da linha é a do desenho mais alto e mais fundo (Á, Ç, g) JÁ COM o contorno dos dois lados: medida
// só pela letra, o contorno de uma linha entrava na de cima (erro real do filme do açougue, 22/12). texto_caixas.py faz a mesma conta.
export const PINCEL = { familia: "Caveat Brush", peso: 400, estilo: "normal", caixa: null, espaco: "0" };
export const grossura = (px) => Math.max(6, px * 0.16);
const lapis = document.createElement("canvas").getContext("2d");
export function linhaPintada(px) {
  lapis.font = `400 ${px}px "Caveat Brush"`;
  const m = lapis.measureText("ÁÉÇÃgjpqQ"), cont = grossura(px);
  return { asc: m.actualBoundingBoxAscent, desc: m.actualBoundingBoxDescent, cont, alt: m.actualBoundingBoxAscent + m.actualBoundingBoxDescent + cont,
    passo: m.actualBoundingBoxAscent + m.actualBoundingBoxDescent + cont + px * 0.05, larg: (t) => lapis.measureText(t).width + cont };
}
// escreve `txt` com o topo do DESENHO (contorno incluído) em y e a esquerda em x
export function pintarLinha(pai, classe, txt, { x, y, px, cor, contorno }) {
  const L = linhaPintada(px), svg = document.createElementNS(NS, "svg"), t = document.createElementNS(NS, "text"), w = L.larg(txt);
  svg.setAttribute("class", classe);
  Object.assign(svg.style, { position: "absolute", left: x + "px", top: y + "px", width: w + "px", height: L.alt + "px", overflow: "visible" });
  for (const [k, v] of Object.entries({ x: L.cont / 2, y: L.cont / 2 + L.asc, fill: cor, stroke: filete(cor, contorno), "stroke-width": L.cont,
    "stroke-linejoin": "round", "paint-order": "stroke fill" })) t.setAttribute(k, v);
  t.style.font = `400 ${px}px "Caveat Brush"`;
  t.textContent = txt;
  svg.appendChild(t); pai.appendChild(svg);
  return { svg, w, h: L.alt };
}

// a fervura troca de desenho 6 vezes por segundo (animação em dois tempos), a partir da entrada
export const fervura = (t, de) => Math.floor(Math.max(0, t - de) * 6 + 1e-6) % 3;
