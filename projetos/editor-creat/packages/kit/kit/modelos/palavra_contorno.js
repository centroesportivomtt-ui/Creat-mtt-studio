// PALAVRA EM CONTORNO EMPILHADO: palavra gigante repetida 4 a 6 vezes em diagonal, sobre tela cheia vermelho-escura.
// Só a cópia da frente é preenchida (creme #F4EFE4); as de trás são só contorno vermelho Aba 71 (#E5231B), como um eco.
// Formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md: "TDAH" em contorno empilhado).
// A pilha inteira (frente + ecos) enche a largura útil da zona segura e fica centrada nela.
// Movimento: a frente nasce inteira no 1º quadro com escala 1,1 -> 1 (0,15 s); os ecos saem de trás dela um por um,
// em 0,3 s no total, cada um deslizando 0,12 s até o seu degrau (expo.out). Depois tudo fica parado; sai em corte seco.
// props:
//   texto: "TDAH"         palavra (curta: 2 a 8 letras rende mais)
//   copias: 5             total de cópias, frente incluída (4 a 6)
//   fundo: "#4A0A07"      vermelho escuro da placa
//   passo: 0.12           degrau de cada eco em fração do corpo: sobe `passo` e anda `passo`·0,5 para a direita
//                         (degrau curto, < 0,1, embola os contornos num moiré; 01/12, print do teste)
const CREME = "#F4EFE4", VERMELHO = "#E5231B";

function desenho(texto, px) {
  const g = document.createElement("canvas").getContext("2d");
  g.font = `${px}px Anton`;
  const m = g.measureText(texto);
  return { w: m.width, asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
}

export default function palavra_contorno(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const texto = String(p.texto ?? "TDAH").trim().toUpperCase();
  const n = Math.max(4, Math.min(6, Math.round(p.copias ?? 5)));
  const passo = p.passo ?? 0.12;
  const LADO = 0.5;   // fração do degrau que vai para a direita

  // placa: vermelho escuro com um centro um pouco mais aceso (profundidade, sem textura)
  el("div", "mk-pc-placa", c.el, { position: "absolute", inset: "0", background: p.fundo ?? "#4A0A07" });
  el("div", "", c.el, { position: "absolute", inset: "0", background: "radial-gradient(ellipse 70% 45% at 50% 47%, rgba(229,35,27,0.22), rgba(229,35,27,0) 70%)" });

  // 1) corpo: a pilha (largura da palavra + (n-1) degraus) enche a largura útil; altura até 46% da zona
  const L = ZONA.esquerda + 16, R = W - ZONA.direita - 16;
  const zonaAlt = H - ZONA.topo - ZONA.base;
  const m100 = desenho(texto, 100);
  const pilhaW = (px) => (m100.w / 100) * px + (n - 1) * passo * LADO * px;
  const pilhaH = (px) => ((m100.asc + m100.desc) / 100) * px + (n - 1) * passo * px;
  const px = Math.floor(Math.min((R - L) / pilhaW(1), (zonaAlt * 0.46) / pilhaH(1), p.maior ?? 520));
  const m = desenho(texto, px);
  const d = Math.round(passo * px), dx = Math.round(passo * LADO * px);
  const pd = Math.round(px * 0.03);
  const bo = (px - (m.fa + m.fd)) / 2 + m.fa;
  const cx = (L + R) / 2;
  const xF = Math.round(cx - pilhaW(px) / 2);                           // a frente fica embaixo à esquerda da pilha
  const yF = Math.round(ZONA.topo + (zonaAlt - pilhaH(px)) / 2 - zonaAlt * 0.03 + (n - 1) * d);
  const traco = Math.max(3, Math.round(px * 0.012));

  // 2) cópias: k = n-1 (mais longe) .. 0 (frente). Ordem no DOM = de trás para a frente. O eco mais perto é o vermelho
  //    Aba 71 e os de trás escurecem para o fundo (profundidade, e o cruzamento dos contornos pesa menos)
  const eco = (k) => { const f = 1 - 0.5 * (k - 1) / Math.max(1, n - 2); return `rgb(${Math.round(229 * f + 74 * (1 - f))},${Math.round(35 * f + 10 * (1 - f))},${Math.round(27 * f + 7 * (1 - f))})`; };
  const copia = (k) => {
    const frente = k === 0;
    const bx = el("div", frente ? "mk-display mk-pc-frente" : "mk-pc-eco", c.el, { position: "absolute", left: (xF - pd) + "px", top: (yF - pd) + "px",
      width: (m.w + 2 * pd) + "px", height: (m.asc + m.desc + 2 * pd) + "px", transformOrigin: "50% 50%", color: frente ? CREME : eco(k) });
    el("span", "", bx, { position: "absolute", left: pd + "px", top: (pd + m.asc - bo) + "px", fontFamily: "Anton", fontSize: px + "px", lineHeight: "1",
      letterSpacing: "0.005em", whiteSpace: "nowrap", color: frente ? CREME : "transparent",
      WebkitTextStroke: frente ? "0" : `${traco}px ${eco(k)}`,
      textShadow: frente ? `0 ${Math.round(px * 0.02)}px 0 rgba(11,11,11,0.35)` : "none" }).textContent = texto;
    return bx;
  };
  const ecos = [];
  for (let k = n - 1; k >= 1; k--) ecos[k] = copia(k);
  const frente = copia(0);
  frente.dataset.i = c.de; frente.dataset.f = c.ate;

  // 3) entrada: frente com soco curto; eco k sai de trás dela em de + k * 0,3/(n-1) e desliza até (+k·dx, −k·d)
  tl.fromTo(frente, { scale: 1.1 }, { scale: 1, duration: 0.15, ease: EASE.chegadaForte, immediateRender: false }, c.de);
  for (let k = 1; k < n; k++) {
    const t = c.de + (k * 0.3) / (n - 1) - 0.3 / (n - 1);              // o 1º eco já sai junto com a frente
    tl.set(ecos[k], { opacity: 0, x: 0, y: 0 }, Math.max(0, c.de - 0.02));
    tl.set(ecos[k], { opacity: 1 }, t);
    tl.fromTo(ecos[k], { x: (k - 1) * dx, y: -(k - 1) * d }, { x: k * dx, y: -k * d, duration: 0.12, ease: EASE.chegada, immediateRender: false }, t);
  }

  ctx.cue(c.de, "abre", -6);
  const sel = `[data-id="${c.id}"]`;
  const pousa = c.de + 0.3 + 0.12;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-pc-frente`, de: c.de + 0.16, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-pc-eco`, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-pc-frente`, de: c.de, ate: c.ate, minimo: 0.5 });
  ctx.exigir({ tipo: "parado", alvo: `${sel} .mk-pc-frente, ${sel} .mk-pc-eco`, de: pousa, ate: c.ate });
}
