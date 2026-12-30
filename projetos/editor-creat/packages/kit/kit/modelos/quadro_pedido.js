// QUADRO PEDIDO (30/12/2026): o grafismo que o dono DESCREVEU no pedido, com o texto dele entre aspas.
// Por quê: o pedido listava o calendário com X e «FECHADO: DOMINGOS E FERIADOS», o cartão «DE 15h -> AGORA ATÉ 18h24», o coração da equipe
// e a barra das redes; nada disso foi para a tela e a conferência deu «2 de 2 atendidos». Aqui cada um tem desenho próprio.
// Um painel só, embaixo do rosto, na zona segura; a legenda sobe ou espera ele sair (montagem/rostos.py, obstáculo duro). Tudo é função pura de t.
// A conta do painel (`ALTURA`, `largura`) é a mesma de services/motor/motor/etapas/montagem/texto_caixas.caixa_quadro.
// props:
//   tipo: "calendario" | "relogio" | "coracao" | "redes" | "aviso"
//   sobre: linha pequena de cima ("FECHADO")      linhas: o texto grande, 1 ou 2 linhas (*palavra* = cor da marca)
//   antes, agora: (relogio) o que valia, que é riscado, e o que vale      horas: [15, 18.4] de onde o ponteiro sai e onde para
//   redes: ["instagram", "tiktok", "youtube", "facebook"]      icone: "assets/elementos/icones/x.svg" (aviso)
//   y: centro do painel em fração da altura      corDestaque, corTexto, corAlerta, fonte: da letra e da marca do filme
import { cor as corDe } from "../blocos_comum.js";
import { luminancia } from "../destaque.js";
import { corte, larguraCorte } from "../fontes.js";

const NS = "http://www.w3.org/2000/svg";
export const ALTURA = { calendario: 252, relogio: 300, coracao: 156, redes: 236, aviso: 220 };
export const Y_PADRAO = 0.685;

export function medidas(p, W, H, ZONA) {
  const w = p.tipo === "coracao" ? Math.min(760, W - ZONA.esquerda - ZONA.direita) : W - ZONA.esquerda - ZONA.direita;
  const h = ALTURA[p.tipo] ?? ALTURA.aviso;
  const x = ZONA.esquerda + (W - ZONA.esquerda - ZONA.direita - w) / 2;
  return { x: Math.round(x), y: Math.round(H * (p.y ?? Y_PADRAO) - h / 2), w, h };
}

const svg = (pai, vb, css) => {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", vb);
  Object.assign(s.style, { position: "absolute", overflow: "visible", ...css });
  pai.appendChild(s);
  return s;
};
const no = (pai, tag, at) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(at)) n.setAttribute(k, v);
  pai.appendChild(n);
  return n;
};

export default async function quadro_pedido(ctx, c) {
  const { el, tl, EASE, W, H, ZONA, palavras, prog, clamp } = ctx;
  const p = c.props, tipo = ALTURA[p.tipo] ? p.tipo : "aviso";
  const g = medidas({ ...p, tipo }, W, H, ZONA);
  const marca = corDe(p.corDestaque, "#FFC629"), claro = corDe(p.corTexto, "#FFFFFF"), alerta = corDe(p.corAlerta, "#E5231B");
  const tinta = luminancia(marca) > 0.35 ? "#0B0D12" : "#FFFFFF";
  const F = corte(p.fonte);
  const familia = F ? F.familia : '"Anton"', peso = F ? String(F.peso) : "400";
  const larg = (t, px) => (F ? larguraCorte(F, t, px) : ctx.medir(t, "Anton", px));
  const vida = c.ate - c.de;

  const painel = el("div", "mk-qp", c.el, { position: "absolute", left: g.x + "px", top: g.y + "px", width: g.w + "px", height: g.h + "px",
    boxSizing: "border-box", background: "rgba(11,13,18,0.9)", borderRadius: "34px", willChange: "transform" });

  // o texto entra em caixas de altura fixa, medido para caber: nunca quebra nem passa da borda
  const linha = (txt, x, y, w, max, cor, extra = {}) => {
    const ps = palavras(txt), cru = ps.map((q) => q.t + (q.ponto ? "." : "")).join(" ");
    const px = Math.max(30, Math.min(max, Math.floor((w / Math.max(1, larg(cru, 100))) * 100 * 0.985)));
    const d = el("div", "mk-qp-t", painel, { position: "absolute", left: x + "px", top: y + "px", width: w + "px", fontFamily: familia, fontWeight: peso,
      fontSize: px + "px", lineHeight: "1.12", color: cor, whiteSpace: "nowrap", ...extra });
    ps.forEach((q, i) => {
      const s = el("span", "", d, q.destaque ? { color: marca } : {});
      s.textContent = q.t + (q.ponto ? "." : "");
      if (i < ps.length - 1) d.appendChild(document.createTextNode(" "));
    });
    return { d, px, w: larg(cru, px) };
  };
  const bate = (alvo, t, de = 0.7) => {
    tl.fromTo(alvo, { scale: de }, { scale: 1, duration: 0.34, ease: "back.out(2.2)", immediateRender: false }, t);
  };

  const pad = 30, lado = g.h - 2 * pad;                        // a peça de desenho é um quadrado da altura do painel
  const xT = pad + lado + 34, wT = g.w - xT - 40;
  const peca = (css = {}) => el("div", "", painel, { position: "absolute", left: pad + "px", top: pad + "px", width: lado + "px", height: lado + "px",
    borderRadius: "24px", background: marca, transformOrigin: "50% 50%", willChange: "transform", ...css });
  const traco = async (pai, arquivo, css, cor, esp = 2) => {
    const s = svg(pai, "0 0 24 24", css);
    try {
      const r = await fetch(arquivo);
      if (!r.ok) throw new Error("ícone não encontrado");
      for (const n of new DOMParser().parseFromString(await r.text(), "image/svg+xml").querySelectorAll("path"))
        no(s, "path", { d: n.getAttribute("d"), fill: "none", stroke: cor, "stroke-width": esp, "stroke-linecap": "round", "stroke-linejoin": "round" });
    } catch (e) { console.error(`quadro_pedido: ${e.message} (${String(arquivo).slice(0, 80)})`); }
    return s;
  };

  if (tipo === "calendario") {
    const q = peca();
    const s = svg(q, "0 0 100 100", { left: "0", top: "0", width: "100%", height: "100%" });
    no(s, "rect", { x: 16, y: 21, width: 68, height: 64, rx: 9, fill: "#FFFFFF" });
    no(s, "path", { d: "M16 41V30a9 9 0 0 1 9-9h50a9 9 0 0 1 9 9v11z", fill: "#0B0D12" });
    for (const x of [33, 67]) no(s, "rect", { x: x - 3.5, y: 13, width: 7, height: 16, rx: 3.5, fill: "#0B0D12" });
    for (let i = 0; i < 8; i++) no(s, "rect", { x: 24 + (i % 4) * 14.4, y: 50 + Math.floor(i / 4) * 15, width: 9, height: 9, rx: 2.4, fill: "#C9CDD6" });
    // o X risca a folha, um traço depois do outro, com borda clara para ler em cima do desenho
    const xis = ["M22 26 L79 82", "M79 26 L22 82"].map((d) => [no(s, "path", { d, stroke: "#FFFFFF", "stroke-width": 16, "stroke-linecap": "round", fill: "none" }),
      no(s, "path", { d, stroke: alerta, "stroke-width": 9.5, "stroke-linecap": "round", fill: "none" })]);
    ctx.aCada((t) => xis.forEach((par, i) => {
      const k = prog(t, c.de + 0.42 + i * 0.16, 0.16);
      for (const n of par) { n.style.strokeDasharray = "82"; n.style.strokeDashoffset = String(82 * (1 - k)); n.style.opacity = k > 0 ? "1" : "0"; }
    }));
    tl.fromTo(q, { rotation: -10, scale: 0.8 }, { rotation: 0, scale: 1, duration: 0.36, ease: "back.out(2)" }, c.de + 0.08);
    tl.to(q, { keyframes: [{ x: 7, duration: 1 / 30 }, { x: -5, duration: 1 / 30 }, { x: 0, duration: 1 / 30 }], ease: "none", immediateRender: false }, c.de + 0.74);
    ctx.cue(c.de + 0.42, "risco", -10);
  } else if (tipo === "relogio") {
    const q = peca({ borderRadius: "50%" });
    const s = svg(q, "0 0 100 100", { left: "0", top: "0", width: "100%", height: "100%" });
    no(s, "circle", { cx: 50, cy: 50, r: 40, fill: "#FFFFFF" });
    for (let i = 0; i < 12; i++) no(s, "line", { x1: 50, y1: 14, x2: 50, y2: i % 3 ? 17 : 21, stroke: "#0B0D12", "stroke-width": i % 3 ? 2 : 4, "stroke-linecap": "round", transform: `rotate(${i * 30} 50 50)` });
    const hora = no(s, "line", { x1: 50, y1: 52, x2: 50, y2: 30, stroke: "#0B0D12", "stroke-width": 7, "stroke-linecap": "round" });
    const minuto = no(s, "line", { x1: 50, y1: 53, x2: 50, y2: 21, stroke: alerta, "stroke-width": 4.5, "stroke-linecap": "round" });
    no(s, "circle", { cx: 50, cy: 50, r: 5, fill: "#0B0D12" });
    // o ponteiro anda do horário antigo ao novo enquanto o texto troca; depois o relógio pulsa
    const [h0, h1] = Array.isArray(p.horas) && p.horas.length === 2 ? p.horas.map(Number) : [9, 12];
    const anda = ctx.ease("power2.inOut");
    ctx.aCada((t) => {
      const h = h0 + (h1 - h0) * anda(prog(t, c.de + 0.55, 0.75));
      hora.setAttribute("transform", `rotate(${((h % 12) * 30).toFixed(2)} 50 50)`);
      minuto.setAttribute("transform", `rotate(${((h % 1) * 360).toFixed(2)} 50 50)`);
      const a = t - c.de - 1.35, entra = 0.8 + 0.2 * clamp((t - c.de) / 0.22);
      q.style.transform = `scale(${(entra + (a > 0 ? 0.045 * Math.sin(a * Math.PI * 2.4) ** 2 : 0)).toFixed(4)})`;
    });
  } else if (tipo === "coracao") {
    const q = peca({ background: "none" });
    const s = svg(q, "0 0 100 100", { left: "0", top: "0", width: "100%", height: "100%" });
    no(s, "path", { d: "M50 88 C20 66 8 50 8 33 C8 19 19 10 31 10 C39 10 46 14 50 21 C54 14 61 10 69 10 C81 10 92 19 92 33 C92 50 80 66 50 88 Z", fill: marca });
    ctx.aCada((t) => {
      const a = t - c.de, b = (a % 0.95) / 0.95;               // duas batidas e uma pausa, como coração
      const pulso = a < 0.3 ? 0 : 0.12 * Math.max(0, Math.sin(clamp(b / 0.22) * Math.PI)) + 0.07 * Math.max(0, Math.sin(clamp((b - 0.26) / 0.22) * Math.PI));
      q.style.transform = `scale(${(clamp(a / 0.2) * 0.3 + 0.7 + pulso).toFixed(4)})`;
    });
  } else if (tipo === "aviso" && p.icone) {
    const q = peca();
    await traco(q, p.icone, { left: "16%", top: "16%", width: "68%", height: "68%" }, tinta);
    bate(q, c.de + 0.08);
  }

  const textos = [];
  if (tipo === "redes") {
    const redes = (p.redes ?? []).slice(0, 5), d = 96, vao = 26, wR = redes.length * d + (redes.length - 1) * vao;
    const x0 = (g.w - wR) / 2;
    for (const [i, nome] of redes.entries()) {
      const b = el("div", "", painel, { position: "absolute", left: x0 + i * (d + vao) + "px", top: "28px", width: d + "px", height: d + "px", borderRadius: "28px",
        background: marca, willChange: "transform" });
      await traco(b, `assets/elementos/icones/brand-${nome}.svg`, { left: "20%", top: "20%", width: "60%", height: "60%" }, tinta, 2);
      const t = c.de + 0.14 + i * 0.09;
      tl.fromTo(b, { scale: 0 }, { scale: 1, duration: 0.36, ease: "back.out(2.4)" }, t);
      tl.to(b, { keyframes: [{ y: -12, duration: 0.14 }, { y: 0, duration: 0.2 }], ease: "power2.out", immediateRender: false }, c.de + 1.25 + i * 0.09);
      ctx.cue(t, "chip", -14);
    }
    textos.push(linha((p.linhas ?? [])[0] ?? "", 40, 138, g.w - 80, 72, claro, { textAlign: "center" }).d);
  } else if (tipo === "relogio") {
    if (p.sobre) textos.push(linha(p.sobre, xT, 18, wT, 70, claro).d);
    const y1 = p.sobre ? 98 : 46;
    const velho = linha(p.antes ?? "", xT, y1, wT, 62, "rgba(255,255,255,0.72)");
    const r = el("div", "", velho.d, { position: "absolute", left: "-6px", top: "50%", width: velho.w + 12 + "px", height: "7px", marginTop: "-3px", borderRadius: "4px",
      background: alerta, transformOrigin: "0 50%" });
    tl.fromTo(r, { scaleX: 0 }, { scaleX: 1, duration: 0.18, ease: EASE.chegada }, c.de + 0.5);
    const novo = linha(`*${p.agora ?? ""}*`, xT, y1 + 74, wT, 96, marca, { transformOrigin: "0 50%" });
    tl.set(novo.d, { opacity: 0 }, c.de);
    tl.set(novo.d, { opacity: 1 }, c.de + 0.82);
    bate(novo.d, c.de + 0.82, 0.6);
    textos.push(velho.d);
    ctx.cue(c.de + 0.5, "risco", -12);
    ctx.cue(c.de + 0.82, "chip", -8);
  } else {
    const temPeca = tipo !== "aviso" || p.icone, x = temPeca ? xT : 44, w = temPeca ? wT : g.w - 88, meio = temPeca ? {} : { textAlign: "center" };
    const ls = (p.linhas ?? []).slice(0, 2), pS = ls.length > 1 ? 52 : 84, hS = p.sobre ? Math.round(pS * 1.16) : 0;
    const max = Math.min(tipo === "coracao" ? 76 : 104, Math.floor((g.h - 40 - hS) / Math.max(1, ls.length) / 1.12));
    // todas as linhas no mesmo corpo: o da mais comprida
    const corpo = Math.min(max, ...ls.map((t) => Math.floor((w / Math.max(1, larg(t.replaceAll("*", ""), 100))) * 98)));
    let y = (g.h - hS - ls.length * corpo * 1.12) / 2;
    if (p.sobre) { textos.push(linha(p.sobre, x, y, w, pS, tipo === "calendario" ? marca : claro, meio).d); y += hS; }
    ls.forEach((t) => { textos.push(linha(t, x, y, w, corpo, claro, meio).d); y += corpo * 1.12; });
  }
  textos.forEach((d, i) => {
    tl.fromTo(d, { x: 34, opacity: 0 }, { x: 0, opacity: 1, duration: 0.26, ease: EASE.chegada }, c.de + 0.12 + i * 0.07);
  });

  tl.fromTo(painel, { y: 70, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: EASE.chegadaForte }, c.de);
  tl.to(painel, { y: 40, opacity: 0, duration: 0.2, ease: EASE.saida, immediateRender: false }, c.ate - 0.21);
  if (vida > 1.2) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-qp`, de: c.de + 0.34, ate: c.ate - 0.24 });
}
