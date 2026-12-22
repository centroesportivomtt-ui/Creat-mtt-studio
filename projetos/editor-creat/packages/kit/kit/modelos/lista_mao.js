// LISTA ESCRITA À MÃO (22/12/2026, a lista de cortes do filme do açougue): cada item é riscado (visto de marcador) e escrito NA
// PALAVRA em que é dito; a lista fica na tela até o fim. O item que acabou de entrar fica na cor do filme, os outros em branco.
// props:
//   itens: [{texto: "contra-filé", i: 12.3}] (2 a 5; i = segundo do filme)      corpo: da letra em fração da largura (0.075)
//   x, y: centro da lista pronta, em fração da tela (0.3, 0.35)      cor, contorno: "#hex"      semente: n
import { cor as corDe } from "../blocos_comum.js";
import { pincel, quadroDeTraco, linhaPintada, pintarLinha, sementeDe, fervura, saiEm, clamp } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.lista_mao;

export default async function lista_mao(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem), cor = corDe(p.cor, "#FDBD02"), px = W * (p.corpo ?? 0.075);
  const itens = (p.itens ?? []).slice(0, 5), L = linhaPintada(px), visto = px * 0.95;
  const larg = visto + Math.max(0, ...itens.map((i) => L.larg(String(i.texto)))), alt = L.passo * (itens.length - 1) + L.alt;
  const x0 = W * (p.x ?? 0.3) - larg / 2, y0 = H * (p.y ?? 0.35) - alt / 2, esp = px * 0.15;
  const giro = (rnd() - 0.5) * 1.2;                                  // a lista inteira levemente torta, linha a linha paralelas
  const fila = itens.map((it, i) => {
    const y = y0 + i * L.passo, meio = y + L.alt * 0.52, de = Math.max(c.de, it.i ?? c.de + i * 0.4);
    const pts = [[x0 + visto * 0.1, meio - visto * 0.02], [x0 + visto * 0.3, meio + visto * 0.24], [x0 + visto * 0.76, meio - visto * (0.4 + rnd() * 0.1)]];
    const Q = quadroDeTraco(c.el, "mk-el-visto", [x0, meio - visto / 2, x0 + visto, meio + visto / 2], cor, esp, p.contorno);
    const cx = el("div", "", c.el, { position: "absolute", inset: "0", filter: `drop-shadow(0 ${(px * 0.04).toFixed(1)}px ${(px * 0.05).toFixed(1)}px rgba(0,0,0,0.4))` });
    const novas = [cor, "#FFFFFF"].map((q) => pintarLinha(cx, "mk-el-item", String(it.texto), { x: x0 + visto, y, px, cor: q, contorno: p.contorno }));
    return { por: Q.novoTraco(), Q, d: pincel(pts, { semente: sem + i * 17, esp, ponta0: 0.7 }), novas, de };
  });
  ctx.aCada((t) => {
    const s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai);
    fila.forEach((f, i) => {
      const a = t - f.de, k = 1 - (1 - clamp((a - 0.08) / 0.24)) ** 1.6, passou = i + 1 < fila.length && t >= fila[i + 1].de;
      f.por(f.d(0, clamp(a / 0.16), fervura(t, c.de)));
      f.Q.svg.style.opacity = a >= 0 ? (1 - s).toFixed(3) : "0";
      f.novas.forEach((n, j) => {
        n.svg.style.visibility = k > 0 && passou === (j === 1) ? "visible" : "hidden";
        n.svg.style.clipPath = k < 1 ? `inset(-30% ${(100 - 104 * k).toFixed(2)}% -30% -5%)` : "none";
        n.svg.style.opacity = (1 - s).toFixed(3);
        n.svg.style.transform = `translateX(${(-s * px * 0.6).toFixed(2)}px) rotate(${giro.toFixed(3)}deg)`;
      });
    });
  });
  fila.forEach((f) => ctx.cue(f.de, "risco", -12));
  if (c.ate - c.de > 1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-item`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
