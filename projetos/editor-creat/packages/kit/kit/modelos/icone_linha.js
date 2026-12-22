// ÍCONE QUE SE DESENHA (22/12/2026): pictograma de traço (Tabler Icons, MIT, acervo em assets/elementos/icones) riscado traço a
// traço na palavra dita. É o elemento da linguagem séria: ilustra sem figurinha. Sai desfazendo o traço.
// props:
//   imagem: "assets/elementos/icones/truck-delivery.svg" (obrigatório)     x, y: centro em fração da tela (0.5, 0.35)
//   tamanho: largura em fração da tela (0.2)     cor: do traço (branco)     espessura: do traço na grade de 24 (1.9)
//   fundo: "disco" (bolacha da cor da marca atrás) | "nada" (padrão)     corFundo: "#hex"     semente: n
import { mola, cor as corDe } from "../blocos_comum.js";
import { luminancia } from "../destaque.js";
import { sementeDe, saiEm, suave, clamp, filete, SAIDA } from "../elementos_comum.js";

const NS = "http://www.w3.org/2000/svg";
const DESENHO = 0.62;                                // tempo do desenho inteiro

export default async function icone_linha(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, rnd = semente(sementeDe(p, c));
  let ds = [];
  try {
    const r = await fetch(p.imagem);
    if (!r.ok) throw new Error("ícone não encontrado");
    ds = [...new DOMParser().parseFromString(await r.text(), "image/svg+xml").querySelectorAll("path")].map((n) => n.getAttribute("d"));
  } catch (e) { console.error(`icone_linha: ${e.message} (${String(p.imagem).slice(0, 80)})`); return; }
  const disco = p.fundo === "disco", corF = corDe(p.corFundo, "#E5231B");
  const cor = p.cor ? corDe(p.cor, "#FFFFFF") : disco && luminancia(corF) > 0.5 ? "#141414" : "#FFFFFF";
  const lado = W * (p.tamanho ?? 0.2), esp = p.espessura ?? 1.9;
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
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const folga = disco ? 0.21 : 0.02;
  Object.assign(svg.style, { position: "absolute", left: folga * 100 + "%", top: folga * 100 + "%", width: (1 - 2 * folga) * 100 + "%", height: (1 - 2 * folga) * 100 + "%", overflow: "visible",
    filter: disco ? "none" : `drop-shadow(0 0 1px rgba(0,0,0,0.7)) drop-shadow(0 ${(lado * 0.022).toFixed(1)}px ${(lado * 0.028).toFixed(1)}px rgba(0,0,0,0.55))` });
  for (const [k, v] of Object.entries({ fill: "none", "stroke-linecap": "round", "stroke-linejoin": "round" })) svg.setAttribute(k, v);
  caixa.appendChild(svg);
  const f = disco ? null : filete(cor), camadas = [f && [f, esp + 1.3], [cor, esp]].filter(Boolean).map(([co, e]) => {
    const g = document.createElementNS(NS, "g"); g.setAttribute("stroke", co); g.setAttribute("stroke-width", String(e)); svg.appendChild(g); return g;
  });
  const tracos = ds.map((d) => camadas.map((g) => { const n = document.createElementNS(NS, "path"); n.setAttribute("d", d); g.appendChild(n); return n; }));
  const comp = tracos.map((ns) => ns[0].getTotalLength());
  const total = comp.reduce((s, x) => s + Math.max(2, x), 0);
  // cada traço leva o tempo do comprimento dele e começa antes do anterior terminar (30% de sobreposição)
  let ac = 0;
  const janelas = comp.map((L) => { const f0 = Math.max(2, L) / total, i = ac * 0.82; ac += f0; return [i * DESENHO, Math.max(0.1, f0 * DESENHO * 1.35)]; });
  comp.forEach((L, i) => tracos[i].forEach((n) => n.setAttribute("stroke-dasharray", `${(L + 0.02).toFixed(3)} ${(L + 4).toFixed(3)}`)));
  const inicio = disco ? 0.1 : 0;
  ctx.aCada((t) => {
    const a = t - c.de, s = clamp((t - (c.ate - SAIDA)) / SAIDA);
    comp.forEach((L, i) => {
      const k = suave((a - inicio - janelas[i][0]) / janelas[i][1]) * (1 - s);
      tracos[i].forEach((n) => { n.setAttribute("stroke-dashoffset", (L * (1 - k) + (k > 0 ? 0 : 1)).toFixed(3)); n.style.visibility = k > 0.004 ? "visible" : "hidden"; });
    });
    const u = (a - inicio - DESENHO) / 0.24, pulsa = u > 0 && u < 1 ? Math.sin(u * Math.PI) * 0.06 : 0;      // fechou: uma batida
    const resp = Math.sin((a / 2.6) * Math.PI * 2) * suave((a - 0.9) / 0.4);
    caixa.style.transform = `translateY(${(resp * lado * 0.014).toFixed(2)}px) scale(${(1 + pulsa - saiEm(s) * (disco ? 0.5 : 0.08)).toFixed(4)})`;
    caixa.style.opacity = (a >= 0 ? (disco ? 1 - saiEm(s) : 1) : 0).toFixed(3);
    if (bolacha) { const k = mola(a, { k: 330, c: 19, fim: 0.7 }); bolacha.style.transform = `scale(${Math.max(0, k).toFixed(4)}) rotate(${((1 - k) * -40).toFixed(2)}deg)`; }
  });
  ctx.cue(c.de, "risco", -12);
  if (c.ate - c.de > 1.1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-icone`, de: c.de + 0.5, ate: c.ate - SAIDA });
}
