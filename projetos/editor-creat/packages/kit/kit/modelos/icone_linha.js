// ÍCONE QUE SE DESENHA (22/12/2026): pictograma de traço (Tabler Icons, MIT, acervo em assets/elementos/icones) riscado traço a
// traço na palavra dita. O desenho do ícone serve só de molde: quem risca é o marcador da casa (pressão, tremor, contorno), para
// ter cara de desenho feito à mão e não de ícone de aplicativo. É a figura padrão do filme. Sai desfazendo o traço.
// props:
//   imagem: "assets/elementos/icones/truck-delivery.svg" (obrigatório)     x, y: centro em fração da tela (0.5, 0.35)
//   tamanho: largura em fração da tela (0.2)     cor, contorno: do traço (branco)     espessura: do traço na grade de 24 (1.9)
//   fundo: "disco" (bolacha da cor da marca atrás) | "nada" (padrão)     corFundo: "#hex"     semente: n
import { mola, cor as corDe } from "../blocos_comum.js";
import { luminancia } from "../destaque.js";
import { sementeDe, saiEm, suave, clamp, pincel, quadroDeTraco, fervura } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.icone_linha;

const NS = "http://www.w3.org/2000/svg";
const DESENHO = 0.62;                                // tempo do desenho inteiro

export default async function icone_linha(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem);
  let ds = [];
  try {
    const r = await fetch(p.imagem);
    if (!r.ok) throw new Error("ícone não encontrado");
    ds = [...new DOMParser().parseFromString(await r.text(), "image/svg+xml").querySelectorAll("path")].map((n) => n.getAttribute("d"));
  } catch (e) { console.error(`icone_linha: ${e.message} (${String(p.imagem).slice(0, 80)})`); return; }
  const disco = p.fundo === "disco", corF = corDe(p.corFundo, "#E5231B");
  const cor = p.cor ? corDe(p.cor, "#FFFFFF") : disco && luminancia(corF) > 0.5 ? "#141414" : "#FFFFFF";
  const lado = W * (p.tamanho ?? 0.2), esp = p.espessura ?? 2;
  const caixa = el("div", "mk-el-icone", c.el, { position: "absolute", left: W * (p.x ?? 0.5) - lado / 2 + "px", top: H * (p.y ?? 0.35) - lado / 2 + "px",
    width: lado + "px", height: lado + "px", willChange: "transform" });
  let bolacha = null;
  if (disco) {
    // disco recortado à mão: redondo quase certo, nunca o círculo perfeito do computador
    const f1 = rnd() * 6.28, f2 = rnd() * 6.28;
    const pts = Array.from({ length: 72 }, (_, i) => { const a = (i / 72) * Math.PI * 2, r = 48.4 + 0.8 * Math.sin(a * 2 + f1) + 0.6 * Math.sin(a * 3 + f2); return `${(50 + Math.cos(a) * r).toFixed(2)} ${(50 + Math.sin(a) * r).toFixed(2)}`; });
    bolacha = el("div", "", caixa, { position: "absolute", inset: "0", filter: `drop-shadow(0 ${(lado * 0.04).toFixed(1)}px ${(lado * 0.05).toFixed(1)}px rgba(0,0,0,0.42))`, willChange: "transform" });
    bolacha.innerHTML = `<svg xmlns="${NS}" viewBox="0 0 100 100" width="100%" height="100%"><path d="M${pts.join("L")}Z" fill="${corF}"/></svg>`;
  }
  const folga = disco ? 0.21 : 0.02, k24 = (lado * (1 - 2 * folga)) / 24, grosso = k24 * esp;
  const Q = quadroDeTraco(caixa, "", [0, 0, lado, lado], cor, grosso, disco ? cor : p.contorno);
  if (disco) Q.svg.style.filter = "none";
  // cada pedaço contínuo do molde vira um traço: ponto a ponto, cortando onde a caneta levantaria
  const molde = document.createElementNS(NS, "path"), tracos = [];
  Q.svg.appendChild(molde);
  for (const d of ds) {
    molde.setAttribute("d", d);
    const L = molde.getTotalLength(), n = Math.max(6, Math.round(L / 0.22)), pts = Array.from({ length: n + 1 }, (_, i) => molde.getPointAtLength((L * i) / n));
    let atual = [];
    for (const q of pts) {
      const u = atual[atual.length - 1];
      if (u && Math.hypot(q.x - u.x, q.y - u.y) > 0.5) { tracos.push(atual); atual = []; }
      atual.push(q);
    }
    tracos.push(atual);
  }
  molde.remove();
  const passa = (q) => [lado * folga + q.x * k24, lado * folga + q.y * k24], tam = (v) => v.reduce((s2, q, i) => (i ? s2 + Math.hypot(q.x - v[i - 1].x, q.y - v[i - 1].y) : 0), 0);
  const fila = tracos.filter((v) => v.length > 1).map((v, i) => {
    const L = tam(v), pts = L < 0.3 ? Array.from({ length: 13 }, (_, j) => [passa(v[0])[0] + Math.cos(j / 2) * grosso * 0.14, passa(v[0])[1] + Math.sin(j / 2) * grosso * 0.14]) : v.map(passa);
    return { L: Math.max(2, L), por: Q.novoTraco(), d: pincel(pts, { semente: sem + i * 23, esp: grosso * (L < 0.3 ? 1.25 : 1), tremor: 0.75, ponta0: 0.8, ponta1: 0.7 }) };
  });
  const total = fila.reduce((q, f) => q + f.L, 0) || 1;
  // cada traço leva o tempo do comprimento dele e começa antes do anterior terminar (30% de sobreposição)
  let ac = 0;
  for (const f of fila) { f.de = ac * 0.82 * DESENHO; f.dur = Math.max(0.1, (f.L / total) * DESENHO * 1.35); ac += f.L / total; }
  const inicio = disco ? 0.1 : 0;
  ctx.aCada((t) => {
    const a = t - c.de, s = clamp((t - (c.ate - JANELA.sai)) / JANELA.sai);
    for (const f of fila) f.por(f.d(0, suave((a - inicio - f.de) / f.dur) * (1 - s), fervura(t, c.de)));
    const u = (a - inicio - DESENHO) / 0.24, pulsa = u > 0 && u < 1 ? Math.sin(u * Math.PI) * 0.06 : 0;      // fechou: uma batida
    const resp = Math.sin((a / 2.6) * Math.PI * 2) * suave((a - 0.9) / 0.4);
    caixa.style.transform = `translateY(${(resp * lado * 0.014).toFixed(2)}px) scale(${(1 + pulsa - saiEm(s) * (disco ? 0.5 : 0.08)).toFixed(4)})`;
    caixa.style.opacity = (a >= 0 ? (disco ? 1 - saiEm(s) : 1) : 0).toFixed(3);
    if (bolacha) { const k = mola(a, { k: 330, c: 19, fim: 0.7 }); bolacha.style.transform = `scale(${Math.max(0, k).toFixed(4)}) rotate(${((1 - k) * -40).toFixed(2)}deg)`; }
  });
  ctx.cue(c.de, "risco", -12);
  if (c.ate - c.de > 1.1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-icone`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
