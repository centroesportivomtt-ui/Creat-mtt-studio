// DESTAQUE DESENHADO À MÃO (22/12/2026): círculo, sublinhado ou risco de marcador que se DESENHA em volta (ou por cima) de um
// ponto do quadro: o produto na bancada, o preço na placa, o detalhe da peça. Cor da marca, traço diferente a cada semente.
// props:
//   forma: "circulo" (padrão) | "sublinhado" | "risco"
//   x, y: centro em fração da tela (obrigatório)      largura, altura: área destacada em fração da tela (0.34, 0.14)
//   cor, contorno: "#hex" (branco; o contorno sai da cor)    espessura: 18 px     voltas: 1 ou 2 (círculo; sorteado)     semente: n
import { cor as corDe } from "../blocos_comum.js";
import { pincel, quadroDeTraco, sementeDe, fervura } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.destaque;

export default async function destaque(ctx, c) {
  const { W, H, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem);
  const forma = ["circulo", "sublinhado", "risco"].includes(p.forma) ? p.forma : "circulo";
  const cor = corDe(p.cor, "#FFFFFF"), esp = p.espessura ?? 18;
  const cx = W * (p.x ?? 0.5), cy = H * (p.y ?? 0.4), w = W * (p.largura ?? 0.34), h = H * (p.altura ?? 0.14);
  const partes = [];
  if (forma === "circulo") {
    // volta que passa do ponto de partida e não fecha certinho: começa por fora, termina por dentro, como mão com pressa
    const voltas = p.voltas ?? (rnd() < 0.35 ? 2 : 1), giro = ((rnd() * 2 - 1) * 5 * Math.PI) / 180;
    const total = Math.PI * 2 * (voltas + 0.09 + rnd() * 0.07), a0 = (-118 - rnd() * 28) * (Math.PI / 180), n = 70 * voltas + 20;
    // expoente < 1 na curva: oval cheia, menos "forma do Word". Duas voltas: a segunda corre por dentro e desencontrada (duas
    // linhas à vista); com o raio quase igual elas se somavam num anel grosso
    const abre = voltas > 1 ? 0.085 + rnd() * 0.02 : 0.05 + rnd() * 0.03, q = 0.93, foge = voltas > 1 ? esp * (0.5 + rnd() * 0.4) : 0;
    const pts = Array.from({ length: n + 1 }, (_, i) => {
      const u = i / n, a = a0 + total * u, r = 1 + abre * (1 - 2 * u) + 0.012 * Math.sin(a * 2 + sem);
      const co = Math.cos(a), si = Math.sin(a);
      const x = (w / 2) * r * Math.sign(co) * Math.abs(co) ** q, y = (h / 2) * r * Math.sign(si) * Math.abs(si) ** q;
      return [cx + foge * (2 * u - 1) + x * Math.cos(giro) - y * Math.sin(giro), cy - foge * 0.7 * (2 * u - 1) + x * Math.sin(giro) + y * Math.cos(giro)];
    });
    partes.push({ pts, de: 0, dur: voltas > 1 ? 0.62 : 0.42 });
  } else {
    const riscoDiag = forma === "risco" ? -(0.10 + rnd() * 0.06) : -(0.01 + rnd() * 0.02);
    const linha = (x0, x1, y, arco, incl) => Array.from({ length: 41 }, (_, i) => {
      const u = i / 40;
      return [x0 + (x1 - x0) * u, y + incl * (x1 - x0) * (u - 0.5) + arco * Math.sin(Math.PI * u)];
    });
    if (forma === "sublinhado") {
      const y = cy + h / 2;
      partes.push({ pts: linha(cx - w / 2, cx + w / 2, y, -esp * (0.3 + rnd() * 0.5), riscoDiag), de: 0, dur: 0.24 });
      const cur = 0.55 + rnd() * 0.2;                                // segundo traço, mais curto, voltando
      partes.push({ pts: linha(cx + w * 0.42, cx + w * 0.42 - w * cur, y + esp * 1.55, esp * 0.3, riscoDiag * 0.6), de: 0.21, dur: 0.17, fino: 0.78 });
    } else {
      partes.push({ pts: linha(cx - w / 2, cx + w / 2, cy, esp * 0.3, riscoDiag), de: 0, dur: 0.2 });
      partes.push({ pts: linha(cx - w * 0.47, cx + w * 0.46, cy + esp * (0.9 + rnd() * 0.5), -esp * 0.25, riscoDiag * 0.72), de: 0.2, dur: 0.17, fino: 0.86 });
    }
  }
  const todos = partes.flatMap((x) => x.pts), xs = todos.map((v) => v[0]), ys = todos.map((v) => v[1]);
  const Q = quadroDeTraco(c.el, "mk-el-destaque", [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], cor, esp, p.contorno);
  partes.forEach((x, i) => { x.d = pincel(x.pts, { semente: sem + i * 57, esp: esp * (x.fino ?? 1), tremor: forma === "circulo" ? 0.8 : 1.1 }); x.por = Q.novoTraco(); });
  ctx.aCada((t) => {
    const a = t - c.de, s = Math.max(0, Math.min(1, (t - (c.ate - JANELA.sai)) / JANELA.sai)), quadro = fervura(t, c.de);
    for (const x of partes) {
      const k = Math.min(1, Math.max(0, (a - x.de) / x.dur));
      x.por(x.d(s * s, k < 1 ? 1 - (1 - k) ** 1.8 : 1, quadro));         // a mão sai rápida e freia no fim
    }
    // quando fecha, a volta dá uma respirada curta: chama o olho sem piscar
    const fim = partes[partes.length - 1], u = (a - fim.de - fim.dur) / 0.26;
    const z = 1 + (u > 0 && u < 1 ? 0.035 * Math.sin(u * Math.PI) : 0);
    Q.svg.style.transform = `scale(${z.toFixed(4)})`;
    Q.svg.style.visibility = a >= 0 ? "visible" : "hidden";
  });
  ctx.cue(c.de, "risco", -10);
}
