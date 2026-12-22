// PRODUTO NA PALAVRA (16/12/2026, onda 5, item "grafismo de produto citado na fala"): a imagem do produto do cliente (foto
// recortada, PNG com transparência, ou página de PDF rasterizada por ferramentas/pagina_pdf.cjs) entra NA PALAVRA que o
// nomeia, com fundo transparente e sem caixa: só o produto, a sombra dele no chão invisível e, se pedido, nome e preço.
// Entra pela âncora `na_palavra` que já existe (resolvedor: de = palavra - 0,1 s); este modelo não procura palavra nenhuma.
// Por quê: o diagnóstico da onda 5 pede "imagem ou PDF do cliente animado na palavra"; até aqui o produto só aparecia no
// fecho (vitrine) ou num apoio de vídeo. Regra do dono: filme de cliente não mostra a creat.MTT (nada de assinatura aqui).
//
// Recorte (fundo transparente sempre):
//   recorte "auto" (padrão): imagem com transparência fica como está; fundo branco liso (PDF, foto de catálogo) é tirado por
//   preenchimento a partir da borda (o branco DENTRO do rótulo do produto fica); outro fundo vira vinheta suave (a borda some,
//   nunca um retângulo duro). "branco" e "suave" forçam; "nenhum" usa a imagem como veio.
// props:
//   imagem: caminho servido pelo kit ("assets/...", "/@abs/<caminho absoluto>")      (obrigatório)
//   x, y: centro em fração da tela (0.5, 0.40)     largura, altura: caixa máxima em fração da tela (0.62, 0.36)
//   entrada: "pop" (padrão) | "queda" | "giro" | "lateral"     deriva: true (flutua leve enquanto está no ar)
//   brilho: true (um reflexo passa pelo produto, recortado pela forma dele)            sombra: true
//   nome: "Suco de Laranja 1 L"   preco: "R$ 9,90"   corPreco: "ambar" | nome | "#hex"  (texto Anton, sem caixa, embaixo)
import { fonte, fonteCss, largura, metricas, faixa, cor as corDe, minimoLum, sombraLeitura, mola } from "../blocos_comum.js";

const SAI = 0.2;
const MOLAS = { pop: { k: 260, c: 18, fim: 0.75 }, queda: { k: 300, c: 13, fim: 0.95 }, giro: { k: 200, c: 24, fim: 0.7 },
  lateral: { k: 220, c: 24, fim: 0.7 } };

// fundo branco liso: alfa 0 no fundo ligado à borda (preenchimento), rampa suave de 1 px na fronteira. O fundo é a cor
// mediana da borda e a tolerância é curta (12 por canal, o ruído do JPEG): o rótulo creme encostado na borda do produto
// não vaza (prova de 16/12: com "branco >= 232" o rótulo da garrafa sumia junto com o fundo).
export function tirarBranco(dados, w, h, tol = 12) {
  const d = dados.data, N = w * h;
  const borda = [];
  for (let x = 0; x < w; x += 2) borda.push(x, (h - 1) * w + x);
  for (let y = 0; y < h; y += 2) borda.push(y * w, y * w + w - 1);
  const med = [0, 1, 2].map((k) => { const v = borda.map((i) => d[i * 4 + k]).sort((a, b) => a - b); return v[v.length >> 1]; });
  const claro = (i) => d[i * 4 + 3] > 0 && Math.abs(d[i * 4] - med[0]) <= tol && Math.abs(d[i * 4 + 1] - med[1]) <= tol && Math.abs(d[i * 4 + 2] - med[2]) <= tol;
  const fora = new Uint8Array(N);
  const pilha = new Int32Array(N);
  let topo = 0;
  const por = (i) => { if (!fora[i] && claro(i)) { fora[i] = 1; pilha[topo++] = i; } };
  for (let x = 0; x < w; x++) { por(x); por((h - 1) * w + x); }
  for (let y = 0; y < h; y++) { por(y * w); por(y * w + w - 1); }
  while (topo) {
    const i = pilha[--topo], x = i % w, y = (i / w) | 0;
    if (x > 0) por(i - 1); if (x < w - 1) por(i + 1); if (y > 0) por(i - w); if (y < h - 1) por(i + w);
  }
  for (let i = 0; i < N; i++) {
    if (fora[i]) { d[i * 4 + 3] = 0; continue; }
    const x = i % w, y = (i / w) | 0;
    const viz = (x > 0 && fora[i - 1]) || (x < w - 1 && fora[i + 1]) || (y > 0 && fora[i - w]) || (y < h - 1 && fora[i + w]);
    if (viz) d[i * 4 + 3] = Math.round(d[i * 4 + 3] * 0.55);
  }
}

function vinheta(dados, w, h) {
  const d = dados.data;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const dx = Math.min(x, w - 1 - x) / (w * 0.14), dy = Math.min(y, h - 1 - y) / (h * 0.14);
    const k = Math.max(0, Math.min(1, Math.min(dx, dy)));
    d[(y * w + x) * 4 + 3] = Math.round(d[(y * w + x) * 4 + 3] * k * k * (3 - 2 * k));
  }
}

export function decidir(dados, w, h) {
  const d = dados.data;
  let transp = 0, branco = 0, n = 0;
  const olha = (x, y) => { const i = (y * w + x) * 4; n++; if (d[i + 3] < 250) transp++; else if (Math.min(d[i], d[i + 1], d[i + 2]) >= 232) branco++; };
  for (let x = 0; x < w; x += Math.max(1, (w / 80) | 0)) { olha(x, 0); olha(x, h - 1); }
  for (let y = 0; y < h; y += Math.max(1, (h / 80) | 0)) { olha(0, y); olha(w - 1, y); }
  if (transp / n > 0.3) return "nenhum";
  if (branco / n > 0.8) return "branco";
  return "suave";
}

export default async function produto_palavra(ctx, c) {
  const { el, W, H, ZONA } = ctx;
  const p = c.props;
  const img = new Image();
  img.src = p.imagem ?? "";
  try { await img.decode(); } catch { console.error(`produto_palavra: imagem não carregou (${String(p.imagem).slice(0, 80)})`); return; }

  // caixa máxima e escala (sem ampliar além de 2x o arquivo: produto pequeno esticado vira borrão)
  const maxW = W * (p.largura ?? 0.62), maxH = H * (p.altura ?? 0.36);
  const esc = Math.min(maxW / img.naturalWidth, maxH / img.naturalHeight, 2);
  const w = Math.round(img.naturalWidth * esc), h = Math.round(img.naturalHeight * esc);
  // recorte num canvas no tamanho final x2 (nitidez no 1080x1920)
  const cw = Math.min(img.naturalWidth, w * 2), ch = Math.round(cw * img.naturalHeight / img.naturalWidth);
  const tela = document.createElement("canvas");
  tela.width = cw; tela.height = ch;
  const g = tela.getContext("2d", { willReadFrequently: true });
  g.drawImage(img, 0, 0, cw, ch);
  const dados = g.getImageData(0, 0, cw, ch);
  const modo = (p.recorte ?? "auto") === "auto" ? decidir(dados, cw, ch) : p.recorte;
  if (modo === "branco") tirarBranco(dados, cw, ch);
  else if (modo === "suave") vinheta(dados, cw, ch);
  g.putImageData(dados, 0, 0);
  const url = tela.toDataURL("image/png");

  const cx = W * (p.x ?? 0.5), cy = H * (p.y ?? 0.4);
  const caixa = el("div", "mk-pp-produto", c.el, { position: "absolute", left: Math.round(cx - w / 2) + "px", top: Math.round(cy - h / 2) + "px",
    width: w + "px", height: h + "px", transformOrigin: "50% 85%", willChange: "transform" });
  caixa.dataset.recorte = modo;
  const foto = el("img", "", caixa, { position: "absolute", inset: "0", width: w + "px", height: h + "px", display: "block",
    filter: p.sombra === false ? "none" : `drop-shadow(0 ${Math.round(h * 0.05)}px ${Math.round(h * 0.06)}px rgba(0,0,0,0.5))` });
  foto.src = url;
  await foto.decode().catch(() => {});
  let reflexo = null;
  if (p.brilho !== false) {
    // reflexo recortado pela forma do produto (máscara = o próprio recorte): nunca acende o fundo
    reflexo = el("div", "", caixa, { position: "absolute", inset: "0", pointerEvents: "none", mixBlendMode: "screen",
      WebkitMaskImage: `url(${url})`, maskImage: `url(${url})`, WebkitMaskSize: "100% 100%", maskSize: "100% 100%",
      background: "linear-gradient(105deg, rgba(255,255,255,0) 35%, rgba(255,255,255,0.55) 50%, rgba(255,255,255,0) 65%)",
      backgroundSize: "300% 100%", backgroundPosition: "100% 0" });
  }

  // texto embaixo do produto (ou em cima, se não couber), dentro da zona segura, sem caixa
  const textos = [];
  const fN = fonte("anton");
  const { cx: fcx, larg } = faixa(ctx);
  let yTxt = Math.round(cy + h / 2 + H * 0.02);
  const blocoTxt = [];
  if (p.nome) blocoTxt.push({ t: String(p.nome).toUpperCase(), px: 74, cor: corDe(p.corNome, "#F4EFE4"), cls: "mk-pp-nome" });
  if (p.preco) blocoTxt.push({ t: String(p.preco).toUpperCase(), px: 150, cor: corDe(p.corPreco, "#F5B84D"), cls: "mk-pp-preco" });
  const alturas = blocoTxt.map((b) => {
    b.px = Math.min(b.px, Math.floor((larg * 0.96) / 1.08 / (largura(b.t, fN, 100) / 100)));
    b.m = metricas(fN, b.px);
    return Math.ceil(b.m.cap + b.px * 0.22);
  });
  const altTxt = alturas.reduce((s, a) => s + a, 0);
  if (yTxt + altTxt > H - ZONA.base - 8) yTxt = Math.max(ZONA.topo + 8, Math.round(cy - h / 2 - H * 0.02 - altTxt));
  blocoTxt.forEach((b, i) => {
    const bo = (b.px - (b.m.fa + b.m.fd)) / 2 + b.m.fa;
    const topoTxt = yTxt + Math.round(b.px * 0.08) - (bo - b.m.cap);
    const wT = largura(b.t, fN, b.px);
    const tx = el("div", `mk-display ${b.cls}`, c.el, { position: "absolute", left: Math.round(fcx - wT / 2) + "px", top: Math.round(topoTxt) + "px",
      font: fonteCss(fN, b.px), lineHeight: "1", letterSpacing: fN.espaco, color: b.cor, textShadow: sombraLeitura(b.px), whiteSpace: "nowrap",
      transformOrigin: "50% 60%" });
    tx.textContent = b.t;
    tx.dataset.i = String(c.de + 0.18 + i * 0.12); tx.dataset.f = String(c.ate);
    textos.push({ tx, t: c.de + 0.18 + i * 0.12, cor: b.cor });
    yTxt += alturas[i];
  });

  // movimento: função pura de t
  const entrada = MOLAS[p.entrada] ? p.entrada : "pop";
  const M = MOLAS[entrada];
  const deriva = p.deriva !== false;
  const tSai = c.ate - SAI;
  ctx.aCada((t) => {
    const k = mola(t - c.de, M);                 // 0 -> 1 (com passada nas molas sub-amortecidas)
    const s = Math.max(0, Math.min(1, (t - tSai) / SAI));
    const fl = deriva ? Math.sin(((t - c.de) / 3.2) * Math.PI * 2) : 0;
    let tf = "";
    if (entrada === "pop") tf = `scale(${(0.55 + 0.45 * k).toFixed(4)}) rotate(${((1 - k) * -8).toFixed(3)}deg)`;
    else if (entrada === "queda") tf = `translateY(${((1 - k) * -H * 0.35).toFixed(2)}px) rotate(${((1 - k) * 6).toFixed(3)}deg)`;
    else if (entrada === "giro") tf = `perspective(1400px) rotateY(${((1 - k) * 85).toFixed(3)}deg) scale(${(0.8 + 0.2 * k).toFixed(4)})`;
    else tf = `translateX(${((1 - k) * W * 0.7).toFixed(2)}px) rotate(${((1 - k) * 5).toFixed(3)}deg)`;
    tf += ` translateY(${(fl * 7 + s * 40).toFixed(2)}px) rotate(${(fl * 0.8).toFixed(3)}deg) scale(${(1 - 0.15 * s).toFixed(4)})`;
    caixa.style.transform = tf;
    caixa.style.opacity = (Math.min(1, (t - c.de) * 15 + 0.01) * (1 - s)).toFixed(3);
    if (reflexo) {
      const r = Math.max(0, Math.min(1, (t - c.de - 0.35) / 0.55));
      reflexo.style.backgroundPosition = `${(100 - r * 100).toFixed(2)}% 0`;
      reflexo.style.opacity = r > 0 && r < 1 ? "1" : "0";
    }
    for (const q of textos) {
      const a = t - q.t;
      q.tx.style.visibility = a >= 0 ? "visible" : "hidden";
      q.tx.style.transform = a >= 0 && a < 0.12 ? `scale(${(1.08 - 0.08 * (a / 0.12)).toFixed(4)})` : "none";
    }
  });

  ctx.cue(c.de, entrada === "queda" ? "impacto" : "abre", -10);
  textos.forEach((q) => ctx.cue(q.t, "risco", -12));
  if (textos.length) {
    const sel = `[data-id="${c.id}"] .mk-pp-nome, [data-id="${c.id}"] .mk-pp-preco`;
    const t1 = textos[textos.length - 1].t + 0.13;
    ctx.exigir({ tipo: "seguro", alvo: sel, de: t1, ate: c.ate });
    if (c.ate - t1 > 0.05) ctx.exigir({ tipo: "parado", alvo: sel, de: t1, ate: c.ate });
    ctx.exigir({ tipo: "legenda-clara", alvo: sel, de: textos[0].t, ate: c.ate, minimo: Math.min(...textos.map((q) => minimoLum(q.cor))) });
  }
}
