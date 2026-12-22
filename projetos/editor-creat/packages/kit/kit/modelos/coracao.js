// CORAÇÃO À MÃO (22/12/2026, receita do filme do açougue): um a três corações riscados com marcador, preenchidos com a mesma
// tinta, que batem duas vezes e respiram. É desenho feito para o filme, não figurinha.
// props:
//   x, y: centro em fração da tela (0.5, 0.35)      tamanho: largura do conjunto em fração da tela (0.24)
//   quantos: 1 a 3 (1)      cor, contorno: "#hex"      cheio: true (tinta dentro)      semente: n
import { cor as corDe } from "../blocos_comum.js";
import { tracosDoCoracao, coracao as forma, quadroDeTraco, sementeDe, fervura, suave, saiEm, clamp } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.coracao;

const NS = "http://www.w3.org/2000/svg";

export default async function coracao(ctx, c) {
  const { W, H, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem), cor = corDe(p.cor, "#FDBD02");
  const w = W * (p.tamanho ?? 0.24), cx = W * (p.x ?? 0.5), cy = H * (p.y ?? 0.35), n = Math.max(1, Math.min(3, p.quantos ?? 1));
  // [deslocamento x, y, tamanho]: o maior no meio; os outros menores e desencontrados
  const lugar = n === 1 ? [[0, 0, 0.92]] : n === 2 ? [[-0.16, 0.08, 0.62], [0.27, -0.2, 0.4]] : [[-0.02, 0.1, 0.56], [0.32, -0.22, 0.34], [-0.34, -0.24, 0.3]];
  const pecas = lugar.map(([dx, dy, k], i) => {
    const hw = w * k, x = cx + dx * w, y = cy + dy * w, esp = Math.max(8, hw * 0.085), s = sem + i * 131;
    const Q = quadroDeTraco(c.el, "mk-el-coracao", [x - hw / 2, y - hw / 2, x + hw / 2, y + hw / 2], cor, esp, p.contorno);
    const tinta = document.createElementNS(NS, "path");
    tinta.setAttribute("fill", cor);
    // a tinta passa por baixo do traço: sem isso o contorno de dentro aparecia em lascas brancas no coração cheio
    tinta.setAttribute("stroke", cor); tinta.setAttribute("stroke-width", (esp * 0.3).toFixed(1)); tinta.setAttribute("stroke-linejoin", "round");
    tinta.setAttribute("d", "M" + forma(x, y, hw, s, 120, 0).map((v) => v.map((q) => q.toFixed(1)).join(" ")).join("L") + "Z");
    Q.cima.appendChild(tinta);
    Q.svg.style.transformOrigin = "50% 60%";
    return { Q, tinta, por: [Q.novoTraco(), Q.novoTraco()], d: tracosDoCoracao(x, y, hw, { semente: s, esp, tremor: 0.7 }), de: i * 0.14, giro: (rnd() - 0.5) * 22 + (dx > 0 ? 8 : dx < 0 ? -8 : 0),
      hw, fase: rnd() * 6.28 };
  });
  ctx.aCada((t) => {
    const s = clamp((t - (c.ate - JANELA.sai)) / JANELA.sai);
    for (const x of pecas) {
      const a = t - c.de - x.de, k = 1 - (1 - clamp(a / 0.3)) ** 1.8;
      x.d.forEach((d, i) => x.por[i](d(k, fervura(t, c.de))));
      x.tinta.style.opacity = p.cheio === false ? "0" : suave((a - 0.2) / 0.12).toFixed(3);
      const u = a - 0.34, bate = (q) => (u > q && u < q + 0.18 ? Math.sin(((u - q) / 0.18) * Math.PI) : 0);     // tum-tum
      const z = (1 + 0.13 * bate(0) + 0.08 * bate(0.2)) * (1 - 0.7 * saiEm(s)), r = Math.sin((a / 2.1) * 6.28 + x.fase) * suave((a - 0.8) / 0.4);
      x.Q.svg.style.transform = `translateY(${(r * x.hw * 0.02 - saiEm(s) * x.hw * 0.25).toFixed(2)}px) rotate(${(x.giro + r * 1.6).toFixed(3)}deg) scale(${z.toFixed(4)})`;
      x.Q.svg.style.opacity = a >= 0 ? (1 - saiEm(s)).toFixed(3) : "0";
    }
  });
  ctx.cue(c.de, "risco", -11);
}
