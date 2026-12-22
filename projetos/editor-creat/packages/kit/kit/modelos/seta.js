// SETA DESENHADA À MÃO (22/12/2026): marcador que risca a haste, fecha a ponta em dois traços e cutuca o alvo duas vezes.
// O desenho muda pela semente (curva para um lado ou para o outro, laço no meio, comprimento da ponta), então dois filmes não
// têm a mesma seta. Sai apagando pela cauda.
// props:
//   x, y: o PONTO apontado, em fração da tela (obrigatório)
//   origem: [x, y] de onde a seta sai (fração)      ou angulo: direção de onde ela vem, em graus (0 = da direita, 90 = de baixo)
//   comprimento: 0.24 (fração da largura)            estilo: "curva" | "laco" | "reta" (sorteado entre curva e laço)
//   cor, contorno: "#hex" (branco; o contorno sai da cor)                    espessura: 20 px              semente: n
//   texto: recado curto na cauda ("olha isso"), letra de pincel
import { cor as corDe } from "../blocos_comum.js";
import { pincel, curva, quadroDeTraco, sementeDe, fervura, suave, saiEm, filete } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.seta;

const FOLGA = 0.02;                          // a ponta para um pouco antes do alvo: aponta, não tapa

function comLaco(pts, raio, lado) {
  // no meio do caminho a mão dá uma volta: círculo que nasce e morre na tangente da haste
  const m = Math.floor(pts.length * 0.46), [ax, ay] = pts[m - 1], [bx, by] = pts[m + 1];
  const th = Math.atan2(by - ay, bx - ax), nx = -Math.sin(th) * lado, ny = Math.cos(th) * lado;
  const cx = pts[m][0] + nx * raio, cy = pts[m][1] + ny * raio, a0 = Math.atan2(pts[m][1] - cy, pts[m][0] - cx);
  const volta = Array.from({ length: 44 }, (_, i) => {
    const a = a0 + lado * ((i + 1) / 45) * Math.PI * 2;
    return [cx + Math.cos(a) * raio * 1.12, cy + Math.sin(a) * raio * 0.94];
  });
  return [...pts.slice(0, m), ...volta, ...pts.slice(m + 1)];
}

export default async function seta(ctx, c) {
  const { W, H, el, semente, ZONA } = ctx;
  const p = c.props, sem = sementeDe(p, c), rnd = semente(sem);
  const cor = corDe(p.cor, "#FFFFFF"), esp = p.espessura ?? 20;
  const alvo = [W * (p.x ?? 0.5), H * (p.y ?? 0.4)];
  let q;
  if (Array.isArray(p.origem)) q = [W * p.origem[0], H * p.origem[1]];
  else {
    const g = ((p.angulo ?? 135) * Math.PI) / 180, L = W * (p.comprimento ?? 0.24);
    q = [alvo[0] + Math.cos(g) * L, alvo[1] + Math.sin(g) * L];
  }
  const dx0 = alvo[0] - q[0], dy0 = alvo[1] - q[1], L0 = Math.hypot(dx0, dy0) || 1, ux = dx0 / L0, uy = dy0 / L0;
  const b = [alvo[0] - ux * W * FOLGA, alvo[1] - uy * W * FOLGA];
  const L = Math.hypot(b[0] - q[0], b[1] - q[1]);
  const estilo = ["curva", "laco", "reta"].includes(p.estilo) ? p.estilo : (L > 230 && rnd() < 0.4 ? "laco" : "curva");
  const lado = (p.lado === "esquerda" ? 1 : p.lado === "direita" ? -1 : rnd() < 0.5 ? 1 : -1);
  const barriga = estilo === "reta" ? 0.05 : estilo === "laco" ? 0.16 : 0.24 + rnd() * 0.08;
  const meio = [(q[0] + b[0]) / 2 - uy * L * barriga * lado, (q[1] + b[1]) / 2 + ux * L * barriga * lado];
  let haste = curva(q, meio, b);
  if (estilo === "laco") haste = comLaco(haste, L * 0.13, lado);
  const n = haste.length, ang = Math.atan2(b[1] - haste[n - 7][1], b[0] - haste[n - 7][0]);
  const hl = Math.max(esp * 2.6, Math.min(W * 0.085, L * 0.34));
  const farpa = (sinal, k) => {
    const g = ang + Math.PI + sinal * (0.52 + rnd() * 0.1), f = [b[0] + Math.cos(g) * hl * k, b[1] + Math.sin(g) * hl * k];
    const mx = (b[0] + f[0]) / 2 + Math.cos(ang) * hl * 0.07, my = (b[1] + f[1]) / 2 + Math.sin(ang) * hl * 0.07;
    return curva(b, [mx, my], f, 24);
  };
  const partes = [{ pts: haste, de: 0, dur: 0.3 }, { pts: farpa(1, 1), de: 0.27, dur: 0.1 }, { pts: farpa(-1, 0.94 + rnd() * 0.12), de: 0.34, dur: 0.1 }];
  const todos = partes.flatMap((x) => x.pts);
  const caixa = [Math.min(...todos.map((v) => v[0])), Math.min(...todos.map((v) => v[1])), Math.max(...todos.map((v) => v[0])), Math.max(...todos.map((v) => v[1]))];
  const Q = quadroDeTraco(c.el, "mk-el-seta", caixa, cor, esp, p.contorno);
  partes.forEach((x, i) => { x.d = pincel(x.pts, { semente: sem + i * 101, esp: i ? esp * 0.96 : esp, ponta0: i ? 0.8 : 0.5, ponta1: i ? 0.5 : 0.9 }); x.por = Q.novoTraco(); });

  let nota = null;
  if (p.texto) {
    const px = Math.round(p.corpo ?? 82), f = filete(cor, p.contorno);
    nota = el("div", "mk-el-nota", c.el, { position: "absolute", font: `400 ${px}px "Caveat Brush"`, lineHeight: "1", color: cor, whiteSpace: "nowrap",
      WebkitTextStroke: `${Math.round(px * 0.14)}px ${f}`, paintOrder: "stroke fill", filter: `drop-shadow(0 4px 6px rgba(0,0,0,0.45))`, padding: "8px 14px" });
    nota.textContent = String(p.texto);
    const r = nota.getBoundingClientRect(), nw = nota.offsetWidth || r.width, nh = nota.offsetHeight || r.height;
    const nx = Math.max(ZONA.esquerda + 6, Math.min(W - ZONA.direita - 6 - nw, q[0] - nw / 2 - ux * nw * 0.42));
    const ny = q[1] - nh / 2 - uy * nh * 0.85 - (Math.abs(uy) < 0.35 ? nh * 0.0 : 0);
    Object.assign(nota.style, { left: Math.round(nx) + "px", top: Math.round(Math.max(ZONA.topo + 6, Math.min(H - ZONA.base - 6 - nh, ny))) + "px" });
  }
  const inclina = (rnd() * 2 - 1) * 2 - 3;
  ctx.aCada((t) => {
    const a = t - c.de, s = Math.max(0, Math.min(1, (t - (c.ate - JANELA.sai)) / JANELA.sai)), quadro = fervura(t, c.de);
    partes.forEach((x, i) => {
      const k = (a - x.de) / x.dur;
      const ate = i ? suave(k) : 1 - (1 - Math.min(1, Math.max(0, k))) ** 2.2;
      x.por(x.d(i ? 0 : s, i ? ate * (1 - s) : ate, quadro));
    });
    const u = (a - 0.55) / 0.42, bate = u > 0 && u < 2 ? Math.sin((u % 1) * Math.PI) : 0;       // duas cutucadas no alvo
    const recuo = -bate * W * 0.016;
    Q.svg.style.transform = `translate(${(ux * recuo).toFixed(2)}px,${(uy * recuo).toFixed(2)}px)`;
    Q.svg.style.visibility = a >= 0 ? "visible" : "hidden";
    if (nota) {
      const k = 1 - (1 - Math.min(1, Math.max(0, (a - 0.12) / 0.26))) ** 2;
      nota.style.clipPath = `inset(-20% ${(100 - 112 * k).toFixed(2)}% -20% -6%)`;
      nota.style.opacity = (k > 0 ? 1 - saiEm(s) : 0).toFixed(3);
      nota.style.transform = `rotate(${inclina.toFixed(2)}deg)`;
    }
  });
  ctx.cue(c.de, "risco", -10);
  if (nota && c.ate - c.de > 0.9) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-nota`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
