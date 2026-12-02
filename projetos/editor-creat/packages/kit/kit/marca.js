// MARCA: leitura do vetor OFICIAL da creat.MTT STUDIO (02/12/2026) para os modelos do kit.
// Regra do dono (02/12/2026): logo em vídeo só a partir do VETOR, animada, sem caixa por trás e nunca parada.
// O SVG da casa (assets/marca/logo_creatMTT_studio_*.svg) tem os grupos creat (l-c..l-t), ponto (m-0), mtt (m-1, m-2),
// studio (s-s..s-o) e guia (g-0..g-4: linhas de centro do manuscrito, com data-largura). Os modelos LEEM o arquivo
// (nada de paths copiados para o JS): retoques de curva no SVG entram sozinhos.
export const MARCA_CLARA = "assets/marca/logo_creatMTT_studio_claro.svg";   // "creat" branco: sobre fundo escuro
export const MARCA_ESCURA = "assets/marca/logo_creatMTT_studio_escuro.svg"; // "creat" #111: sobre fundo claro
const NS = "http://www.w3.org/2000/svg";
const cache = new Map();

// cor e regra de preenchimento herdadas (atributo ou style no path ou nos grupos acima)
function herda(n, prop) {
  for (let q = n; q && q.nodeType === 1; q = q.parentNode) {
    const est = (q.getAttribute("style") ?? "").match(new RegExp(`(?:^|;)\\s*${prop}\\s*:\\s*([^;]+)`));
    if (est) return est[1].trim();
    if (q.hasAttribute(prop)) return q.getAttribute(prop);
  }
  return null;
}

// lerMarca(src) -> { texto, vb:[x,y,w,h], grupos:{creat,ponto,mtt,studio}: [{id,d,cor,regra,bb}], guias:[{id,d,largura,L,amostras}],
//                    caixa:{x,y,w,h} (tinta da arte inteira, sem a guia), oficial: true quando tem a estrutura completa }
export function lerMarca(src) {
  if (!cache.has(src)) cache.set(src, ler(src));
  return cache.get(src);
}

async function ler(src) {
  const resp = await fetch(src);
  if (!resp.ok) throw new Error(`marca: não abri o SVG (${src}): HTTP ${resp.status}`);
  const texto = await resp.text();
  const doc = new DOMParser().parseFromString(texto, "image/svg+xml");
  const raiz = doc.documentElement;
  if (raiz.localName !== "svg" || doc.querySelector("parsererror")) throw new Error(`marca: SVG inválido (${src})`);
  const vb = (raiz.getAttribute("viewBox") ?? `0 0 ${parseFloat(raiz.getAttribute("width")) || 100} ${parseFloat(raiz.getAttribute("height")) || 100}`)
    .trim().split(/[\s,]+/).map(Number);
  if (!(vb[2] > 0 && vb[3] > 0)) throw new Error(`marca: SVG sem viewBox (${src})`);
  const forma = (pa) => ({ id: pa.getAttribute("id") ?? "", d: pa.getAttribute("d") ?? "", cor: herda(pa, "fill") ?? "#000",
    regra: herda(pa, "fill-rule") === "evenodd" ? "evenodd" : "nonzero" });
  const g = (id) => { const n = raiz.querySelector(`g#${id}`); return n ? [...n.querySelectorAll("path")].map(forma) : []; };
  const grupos = { creat: g("creat"), ponto: g("ponto"), mtt: g("mtt"), studio: g("studio") };
  const gGuia = raiz.querySelector("g#guia");
  const guias = gGuia ? [...gGuia.querySelectorAll("path")].map((pa) => ({ id: pa.id, d: pa.getAttribute("d") ?? "", largura: +(pa.getAttribute("data-largura") || 30) })) : [];
  const soPaths = ![...raiz.querySelectorAll("*")].some((n) => !["title", "desc", "metadata", "g", "path"].includes(n.localName));
  const oficial = soPaths && !raiz.querySelector("[transform]") && grupos.creat.length >= 2 && grupos.mtt.length >= 1 && guias.length >= 1;

  // medidas no próprio navegador (caixa de tinta de cada path, comprimento e pontos das guias)
  const med = document.createElementNS(NS, "svg");
  med.setAttribute("viewBox", vb.join(" "));
  Object.assign(med.style, { position: "absolute", left: "-99999px", top: "0px", width: "10px", height: "10px", visibility: "hidden" });
  document.body.appendChild(med);
  const caixa = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
  for (const lista of Object.values(grupos)) for (const f of lista) {
    const q = document.createElementNS(NS, "path"); q.setAttribute("d", f.d); med.appendChild(q);
    const b = q.getBBox();
    f.bb = { x: b.x, y: b.y, w: b.width, h: b.height };
    caixa.x0 = Math.min(caixa.x0, b.x); caixa.y0 = Math.min(caixa.y0, b.y);
    caixa.x1 = Math.max(caixa.x1, b.x + b.width); caixa.y1 = Math.max(caixa.y1, b.y + b.height);
  }
  for (const gu of guias) {
    const q = document.createElementNS(NS, "path"); q.setAttribute("d", gu.d); med.appendChild(q);
    gu.L = q.getTotalLength();
    const N = 400;
    gu.amostras = new Float32Array((N + 1) * 2);
    for (let i = 0; i <= N; i++) { const pt = q.getPointAtLength((gu.L * i) / N); gu.amostras[i * 2] = pt.x; gu.amostras[i * 2 + 1] = pt.y; }
  }
  med.remove();
  if (!Number.isFinite(caixa.x0)) Object.assign(caixa, { x0: vb[0], y0: vb[1], x1: vb[0] + vb[2], y1: vb[1] + vb[3] });
  return { src, texto, vb, grupos, guias, oficial, caixa: { x: caixa.x0, y: caixa.y0, w: caixa.x1 - caixa.x0, h: caixa.y1 - caixa.y0 } };
}

// ponto da guia a uma fração q (0..1) do comprimento, das amostras (função pura: sem DOM no seek)
export function pontoNaGuia(gu, q) {
  const N = gu.amostras.length / 2 - 1;
  const f = Math.min(N, Math.max(0, q * N)), i = Math.min(N - 1, Math.floor(f)), r = f - i;
  const a = gu.amostras;
  return { x: a[i * 2] + (a[i * 2 + 2] - a[i * 2]) * r, y: a[i * 2 + 1] + (a[i * 2 + 3] - a[i * 2 + 1]) * r };
}

// SVG em linha recortado na caixa de tinta, com largura `larg` px. Devolve { svg, paths: {id: <path>} }.
// overflow visível: letra que entra de fora da caixa (subindo, deslizando) continua desenhada.
export function svgDaMarca(m, formas, larg, { caixa = m.caixa } = {}) {
  const s = larg / caixa.w;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `${caixa.x} ${caixa.y} ${caixa.w} ${caixa.h}`);
  svg.setAttribute("width", String(larg)); svg.setAttribute("height", String(caixa.h * s));
  svg.setAttribute("aria-hidden", "true");
  Object.assign(svg.style, { position: "absolute", left: "0px", top: "0px", display: "block", overflow: "visible" });
  const paths = {};
  for (const f of formas) {
    const q = document.createElementNS(NS, "path");
    q.setAttribute("d", f.d); q.setAttribute("fill", f.cor); q.setAttribute("fill-rule", f.regra);
    if (f.id) q.dataset.id = f.id;
    svg.appendChild(q);
    paths[f.id || `p${Object.keys(paths).length}`] = q;
  }
  return { svg, paths, s };
}

// a arte inteira (sem a guia) como data URL recortada na caixa de tinta: máscara do feixe de luz
export function mascaraDaMarca(m) {
  const doc = new DOMParser().parseFromString(m.texto, "image/svg+xml");
  const r = doc.documentElement;
  r.querySelector("g#guia")?.remove();
  r.setAttribute("viewBox", `${m.caixa.x} ${m.caixa.y} ${m.caixa.w} ${m.caixa.h}`);
  r.setAttribute("width", String(m.caixa.w)); r.setAttribute("height", String(m.caixa.h));
  r.setAttribute("preserveAspectRatio", "none");
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(r))}`;
}

// todas as formas visíveis da arte, na ordem de desenho
export const formasDaMarca = (m) => [...m.grupos.creat, ...m.grupos.ponto, ...m.grupos.mtt, ...m.grupos.studio];
