// TEXTO DE TRÁS DO BALCÃO (22/12/2026, receita do filme do açougue): a frase pintada sobe de trás de uma borda (o balcão, a
// bancada, a prateleira), passa um pouco e assenta apoiada nela; sai descendo. Sem uma borda na cena, o próprio modelo risca uma.
// props:
//   linhas: ["CONTRA-FILÉ", "MACIO"] (1 a 2; o motor já quebrou)      corpo: da letra em fração da largura (0.12)
//   x: centro, y: altura da borda, em fração da tela (0.5, 0.6)      borda: true risca a linha      cor, contorno: "#hex"      semente: n
import { cor as corDe, mola } from "../blocos_comum.js";
import { pincel, curva, quadroDeTraco, linhaPintada, pintarLinha, sementeDe, fervura, saiEm, clamp } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.texto_balcao;

export default async function texto_balcao(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem), cor = corDe(p.cor, "#FDBD02"), px = W * (p.corpo ?? 0.12);
  const linhas = (Array.isArray(p.linhas) ? p.linhas : [p.linhas]).map(String).filter(Boolean).slice(0, 2), L = linhaPintada(px);
  const larg = Math.max(...linhas.map(L.larg)), alt = L.passo * (linhas.length - 1) + L.alt, cx = W * (p.x ?? 0.5), y = H * (p.y ?? 0.6);
  // a janela acaba na borda: tudo abaixo dela está "atrás do balcão"
  const janela = el("div", "", c.el, { position: "absolute", left: cx - larg / 2 - 40 + "px", top: y - alt * 1.35 + "px", width: larg + 80 + "px", height: alt * 1.35 + "px", overflow: "hidden" });
  const giro = (rnd() - 0.5) * 2.2;                                  // as linhas giram juntas: giro próprio encostaria uma na outra
  const blocos = linhas.map((txt, i) => {
    const b = el("div", "", janela, { position: "absolute", inset: "0", willChange: "transform", filter: `drop-shadow(0 ${(px * 0.04).toFixed(1)}px ${(px * 0.05).toFixed(1)}px rgba(0,0,0,0.4))` });
    pintarLinha(b, "mk-el-balcao", txt, { x: 40 + (larg - L.larg(txt)) / 2, y: alt * 0.35 + i * L.passo, px, cor, contorno: p.contorno });
    b.style.transformOrigin = "50% 100%";
    return { b, de: i * 0.07 };
  });
  let traco = null;
  if (p.borda) {
    const esp = Math.max(12, px * 0.12), a = [cx - larg / 2 - px * 0.3, y + esp * 0.6], b = [cx + larg / 2 + px * 0.3, y + esp * 0.6 + (rnd() - 0.5) * px * 0.08];
    const Q = quadroDeTraco(c.el, "mk-el-borda", [a[0], y, b[0], y + esp * 2], cor, esp, p.contorno);
    traco = { por: Q.novoTraco(), d: pincel(curva(a, [cx, y + esp * 0.2], b), { semente: sem, esp }) };
  }
  ctx.aCada((t) => {
    const s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai);
    for (const x of blocos) {
      const k = mola(t - c.de - (traco ? 0.1 : 0) - x.de, { k: 230, c: 19, fim: 0.75 });
      x.b.style.transform = `translateY(${((1 - k) * alt * 1.3 + s * alt * 1.4).toFixed(2)}px) rotate(${(giro * k).toFixed(3)}deg)`;
      x.b.style.opacity = t >= c.de ? "1" : "0";
    }
    if (traco) { const k = 1 - (1 - clamp((t - c.de) / 0.2)) ** 2; traco.por(traco.d(clamp(s * 1.2 - 0.2), k, fervura(t, c.de))); }
  });
  ctx.cue(c.de, "whoosh_curto", -11);
  if (c.ate - c.de > 1.1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-balcao`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
