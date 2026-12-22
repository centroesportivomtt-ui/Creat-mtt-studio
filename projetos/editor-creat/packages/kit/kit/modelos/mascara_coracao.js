// MÁSCARA DE CORAÇÃO (22/12/2026, o auge do filme do açougue): a tela fecha num coração pintado em volta de quem fala, bate duas
// vezes e abre de novo. É recurso de UMA vez por filme. O campo em volta é escuro, para a legenda continuar lendo por cima.
// props:
//   x, y: centro do coração (o rosto), em fração da tela (0.5, 0.36)      tamanho: largura em fração da tela (0.92)
//   campo: cor em volta ("#10223E")      cor, contorno: do traço ("#D61E28", "#FFFFFF")      semente: n
import { cor as corDe } from "../blocos_comum.js";
import { coracao, tracosDoCoracao, sementeDe, fervura, suave, saiEm, clamp } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.mascara_coracao;

const NS = "http://www.w3.org/2000/svg";

export default async function mascara_coracao(ctx, c) {
  const { W, H } = ctx;
  const p = c.props, sem = sementeDe(p, c), w = W * (p.tamanho ?? 0.92), cx = W * (p.x ?? 0.5), cy = H * (p.y ?? 0.36), esp = w * 0.045;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "mk-el-mascara");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  Object.assign(svg.style, { position: "absolute", inset: "0", width: W + "px", height: H + "px", overflow: "hidden" });
  const novo = (cor, larg = 0) => {
    const n = document.createElementNS(NS, "path");
    n.setAttribute("fill", cor);
    if (larg) { n.setAttribute("stroke", cor); n.setAttribute("stroke-width", larg.toFixed(1)); n.setAttribute("stroke-linejoin", "round"); }
    svg.appendChild(n); return n;
  };
  const campo = novo(corDe(p.campo, "#10223E"));
  // o contorno das duas metades embaixo, o vermelho das duas por cima: o branco só aparece do lado de fora da linha
  const baixo = [0, 1].map(() => novo(corDe(p.contorno, "#FFFFFF"), esp * 0.5)), cima = [0, 1].map(() => novo(corDe(p.cor, "#D61E28")));
  campo.setAttribute("fill-rule", "evenodd");                        // só o campo tem furo
  c.el.appendChild(svg);
  const borda = coracao(cx, cy, w, sem, 360, 0), riscas = tracosDoCoracao(cx, cy, w, { semente: sem, esp });
  const longe = 3.6 * Math.max(1, (H / w) * 0.5);                    // o coração começa maior que a tela: nada aparece no primeiro quadro
  ctx.aCada((t) => {
    const a = t - c.de, k = 1 - (1 - clamp(a / JANELA.entra)) ** 3, s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai);
    const u = a - 0.46, bate = (q) => (u > q && u < q + 0.2 ? Math.sin(((u - q) / 0.2) * Math.PI) : 0);
    const z = (longe + (1 - longe) * k) * (1 + 0.05 * bate(0) + 0.03 * bate(0.22)) * (1 - 0.02 * suave((a - 1) / 1)) + (longe - 1) * s;
    const f = ([x, y]) => `${(cx + (x - cx) * z).toFixed(1)} ${(cy + (y - cy) * z).toFixed(1)}`;
    campo.setAttribute("d", `M0 0H${W}V${H}H0ZM${borda.map(f).join("L")}Z`);
    const m = `translate(${(cx * (1 - z)).toFixed(2)} ${(cy * (1 - z)).toFixed(2)}) scale(${z.toFixed(4)})`;
    riscas.forEach((d, i) => {
      const forma = d(1, fervura(t, c.de));
      for (const n of [baixo[i], cima[i]]) { n.setAttribute("d", forma); n.setAttribute("transform", m); }
    });
    svg.style.opacity = a >= 0 ? "1" : "0";
  });
  ctx.cue(c.de, "whoosh_curto", -8);
}
