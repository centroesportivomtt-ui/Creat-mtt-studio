// FOTO FLUTUANTE (22/12/2026): a foto do produto (ou um quadro do próprio vídeo) entra de lado, com moldura, sombra e um
// respiro que não para, ao lado de quem fala. Mostra o que está sendo dito sem cortar o rosto de quem diz.
// props:
//   imagem: caminho servido pelo kit (obrigatório)     x, y: centro em fração da tela (0.5, 0.4)
//   largura: da peça inteira, em fração da tela (0.36)     proporcao: largura/altura da foto (polaroid 1, papel e cartao 0.82)
//   moldura: "polaroid" (padrão) | "papel" (rasgado, com fita) | "cartao" (canto redondo) | "adesivo" (recorte com contorno branco)
//     | "coracao" (a foto dentro de um coração pintado à mão)
//   texto: legendinha de uma linha     cor, contorno: da fita e do traço do coração (marca)     foco: [x, y] do corte da foto (0.5, 0.5)
//   lado: "direita" | "esquerda" (de onde entra)     giro: graus (sorteado, 2 a 5)     semente: n
import { mola, cor as corDe, largura as medirTxt } from "../blocos_comum.js";
import { rasterizar, figura, sementeDe, saiEm, suave, clamp, novaTela, coracao, tracosDoCoracao, quadroDeTraco, fervura, PINCEL } from "../elementos_comum.js";
import { recortar } from "./adesivo.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.foto_flutuante;

const FORTE = { familia: "Inter", peso: 900, estilo: "normal", caixa: null, espaco: "-0.02em" };

// contorno de papel rasgado: caminho ao acaso (com semente) em cima de uma ondulação larga; dente de passo igual parecia selo
function rasgo(w, h, recuo, forca, rnd) {
  const pts = [], lados = [[0, 0, w, 0, 0, 1], [w, 0, w, h, -1, 0], [w, h, 0, h, 0, -1], [0, h, 0, 0, 1, 0]];
  for (const [x0, y0, x1, y1, nx, ny] of lados) {
    const L = Math.hypot(x1 - x0, y1 - y0), f1 = rnd() * 6.28, f2 = rnd() * 6.28;
    let d0 = 0.5;
    for (let q = 0; q < L; q += rnd() < 0.3 ? 14 + rnd() * 26 : 3 + rnd() * 9) {      // passo irregular: trechos lisos e trechos picados
      d0 += (rnd() - 0.5) * 0.5; d0 += (0.5 - d0) * 0.35;
      const d = recuo + forca * Math.max(0, d0 + 0.24 * Math.sin(q / 97 + f1) + 0.1 * Math.sin(q / 41 + f2));
      const u = q / L;
      pts.push([x0 + (x1 - x0) * u + nx * d, y0 + (y1 - y0) * u + ny * d]);
    }
  }
  return pts;
}
const trilha = (g, pts) => { g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.closePath(); };

export default async function foto_flutuante(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem);
  const moldura = ["polaroid", "papel", "cartao", "adesivo", "coracao"].includes(p.moldura) ? p.moldura : "polaroid";
  const lw = Math.round(W * (p.largura ?? 0.36)), cx = W * (p.x ?? 0.5), cy = H * (p.y ?? 0.4);
  const deLado = p.lado === "esquerda" || p.lado === "direita" ? p.lado : (p.x ?? 0.5) < 0.5 ? "esquerda" : "direita";
  const sinal = deLado === "esquerda" ? -1 : 1;
  const giro = Number.isFinite(p.giro) ? p.giro : (rnd() < 0.7 ? sinal : -sinal) * (2 + rnd() * 3);
  const txt = String(p.texto ?? "").trim();
  let foto;
  try { foto = await rasterizar(p.imagem, lw * 3); } catch (e) { console.error(`foto_flutuante: ${e.message ?? "imagem não carregou"}`); return; }

  let fig, janela = null, dentro = null;
  if (moldura === "adesivo") {
    const rec = recortar(foto);                       // figura alta (garrafa) limita pela altura: a peça nunca passa de 1,2 x a largura
    fig = figura(ctx, c.el, rec, { cx, cy, w: Math.min(lw * 0.94, lw * 1.2 * (rec.width / rec.height)), classe: "mk-el-foto", origem: "50% 50%", contorno: Math.max(9, lw * 0.03), forcaSombra: 0.5 });
  } else if (moldura === "coracao") {
    // máscara de coração: a foto recortada no coração e o traço de marcador por cima da borda, torto como desenho
    const D = 2, esp = lw * 0.06, cw = lw * 0.9, lh = lw * 0.94, pts = coracao(lw / 2, lh / 2, cw, sem, 90, 0), cor = corDe(p.cor, "#FFFFFF");
    const [base, g] = novaTela(lw * D, lh * D);
    g.scale(D, D); trilha(g, pts); g.fillStyle = "#FFFFFF"; g.fill();
    fig = figura(ctx, c.el, base, { cx, cy, w: lw, classe: "mk-el-foto", origem: "50% 50%", forcaSombra: 0.5 });
    janela = el("div", "", fig.caixa, { position: "absolute", inset: "0", clipPath: `polygon(${pts.map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(",")})` });
    const esc = Math.max(lw / foto.width, lh / foto.height) * 1.02, fw = foto.width * esc, fh = foto.height * esc, [fx, fy] = Array.isArray(p.foco) ? p.foco : [0.5, 0.5];
    dentro = foto;
    Object.assign(foto.style, { position: "absolute", width: fw + "px", height: fh + "px", left: Math.min(0, Math.max(lw - fw, lw / 2 - fx * fw)) + "px",
      top: Math.min(0, Math.max(lh - fh, lh / 2 - fy * fh)) + "px", transformOrigin: "50% 50%", willChange: "transform" });
    janela.appendChild(foto);
    const Q = quadroDeTraco(fig.caixa, "", [0, 0, lw, lh], cor, esp, p.contorno), por = [Q.novoTraco(), Q.novoTraco()];
    const riscas = tracosDoCoracao(lw / 2, lh / 2, cw, { semente: sem, esp });
    ctx.aCada((t) => riscas.forEach((d, i) => por[i](d(1, fervura(t, c.de)))));
  } else {
    const M = moldura === "polaroid" ? { l: lw * 0.055, t: lw * 0.055, b: lw * (txt ? 0.245 : 0.17) } : moldura === "papel"
      ? { l: lw * 0.075, t: lw * 0.085, b: lw * (txt ? 0.245 : 0.085) } : { l: Math.max(6, lw * 0.018), t: Math.max(6, lw * 0.018), b: Math.max(6, lw * 0.018) };
    const jw = lw - 2 * M.l, jh = jw / (p.proporcao ?? (moldura === "polaroid" ? 1 : 0.82)), lh = jh + M.t + M.b, D = 2;
    const [base, g] = novaTela(lw * D, lh * D);
    g.scale(D, D);
    if (moldura === "papel") trilha(g, rasgo(lw, lh, 1, lw * 0.03, rnd));
    else { g.beginPath(); g.roundRect(0, 0, lw, lh, moldura === "cartao" ? lw * 0.085 : lw * 0.016); }
    const papel = g.createLinearGradient(0, 0, lw * 0.4, lh);
    papel.addColorStop(0, "#FFFFFF"); papel.addColorStop(1, moldura === "cartao" ? "#FFFFFF" : "#EFEBE2");
    g.fillStyle = papel; g.fill();
    if (moldura !== "cartao") {
      // grão do papel, quase invisível: tira a cara de retângulo de computador
      g.save(); g.clip();
      for (let i = 0; i < lw * lh / 260; i++) { g.fillStyle = rnd() < 0.5 ? "rgba(120,100,70,0.06)" : "rgba(255,255,255,0.5)"; g.fillRect(rnd() * lw, rnd() * lh, 1 + rnd() * 2, 1 + rnd() * 1.2); }
      g.restore();
    }
    fig = figura(ctx, c.el, base, { cx, cy, w: lw, classe: "mk-el-foto", origem: "50% 50%", forcaSombra: 0.55 });
    janela = el("div", "", fig.caixa, { position: "absolute", left: M.l + "px", top: M.t + "px", width: jw + "px", height: jh + "px", overflow: "hidden",
      borderRadius: moldura === "cartao" ? lw * 0.07 + "px" : "2px" });
    if (moldura === "papel") janela.style.clipPath = `polygon(${rasgo(jw, jh, 0, lw * 0.018, rnd).map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(",")})`;
    // a foto cobre a janela, com o foco pedido no centro, e folga de 8% para o avanço lento
    const esc = Math.max(jw / foto.width, jh / foto.height) * 1.02, fw = foto.width * esc, fh = foto.height * esc;
    const [fx, fy] = Array.isArray(p.foco) ? p.foco : [0.5, 0.5];
    dentro = foto;
    Object.assign(foto.style, { position: "absolute", width: fw + "px", height: fh + "px", left: Math.min(0, Math.max(jw - fw, jw / 2 - fx * fw)) + "px",
      top: Math.min(0, Math.max(jh - fh, jh / 2 - fy * fh)) + "px", transformOrigin: `${(fx * 100).toFixed(1)}% ${(fy * 100).toFixed(1)}%`, willChange: "transform" });
    janela.appendChild(foto);
    el("div", "", janela, { position: "absolute", inset: "0", boxShadow: moldura === "cartao" ? "none" : "inset 0 0 0 1px rgba(0,0,0,0.12), inset 0 2px 10px rgba(0,0,0,0.18)" });
    if (moldura === "papel") {
      const fw2 = lw * 0.34, fh2 = lw * 0.1, corF = corDe(p.cor, "#EBD9A0"), dente = (x, s) => Array.from({ length: 9 }, (_, i) => `${x + (i % 2 ? s * 2.2 : 0)}% ${(i / 8) * 100}%`);
      el("div", "", fig.caixa, { position: "absolute", left: (lw - fw2) / 2 + (rnd() - 0.5) * lw * 0.12 + "px", top: -fh2 * 0.46 + "px", width: fw2 + "px", height: fh2 + "px",
        background: `linear-gradient(180deg, rgba(255,255,255,0.28), rgba(0,0,0,0.05)), ${corF}`, opacity: "0.86", transform: `rotate(${((rnd() - 0.5) * 9).toFixed(2)}deg)`,
        clipPath: `polygon(${[...dente(0, 1), ...dente(100, -1).reverse()].join(",")})` });
    }
    if (txt) {
      const f = moldura === "cartao" ? FORTE : PINCEL, cabe = jw * (moldura === "cartao" ? 0.88 : 0.98);
      const px = Math.floor(Math.min(lw * (moldura === "cartao" ? 0.115 : 0.178), (cabe / Math.max(1, medirTxt(txt, f, 100))) * 100));
      if (moldura === "cartao") el("div", "", janela, { position: "absolute", left: "0", right: "0", bottom: "0", height: "42%", background: "linear-gradient(180deg, rgba(0,0,0,0), rgba(0,0,0,0.78))" });
      const leg = el("div", "mk-el-legfoto", moldura === "cartao" ? janela : fig.caixa, { position: "absolute", left: "0", right: "0", textAlign: "center", whiteSpace: "nowrap",
        font: `${f.peso} ${px}px "${f.familia}"`, letterSpacing: f.espaco, lineHeight: "1.1", color: moldura === "cartao" ? "#FFFFFF" : "#1B1A18" });
      if (moldura === "cartao") leg.style.bottom = lw * 0.05 + "px";
      else Object.assign(leg.style, { top: M.t + jh + (M.b - px * 1.1) / 2 + "px", transform: `rotate(${((rnd() - 0.5) * 2.4).toFixed(2)}deg)` });
      leg.textContent = txt;
    }
  }

  const M = { k: 150, c: 17, fim: 1.0 }, fora = sinal > 0 ? W - cx + fig.w * 0.75 : -(cx + fig.w * 0.75), fase = rnd() * 6.28;
  ctx.aCada((t) => {
    const a = t - c.de, k = mola(a, M), s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai), vivo = suave((a - 0.3) / 0.5);
    const r1 = Math.sin((a / 3.1) * Math.PI * 2 + fase) * vivo, r2 = Math.sin((a / 2.3) * Math.PI * 2 + fase * 1.7) * vivo;
    fig.mover({ x: (1 - k) * fora + s * fora * 0.9, y: r1 * 7 - Math.sin(clamp(k) * Math.PI) * H * 0.018, giro: giro + (1 - k) * 15 * sinal + r2 * 0.8 + s * 12 * sinal,
      sx: 1, sy: 1, alfa: a >= 0 ? 1 : 0, altura: 0.22 + 0.5 * clamp(Math.abs(1 - k)) + r1 * 0.05 });
    if (dentro) dentro.style.transform = `scale(${(1.0 + 0.07 * suave(a / Math.max(0.5, c.ate - c.de))).toFixed(4)})`;
  });
  ctx.cue(c.de, "whoosh_curto", -9);
  if (c.ate - c.de > 1.2) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-foto`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
