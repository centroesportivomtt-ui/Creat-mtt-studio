// CARTÃO DE NÚMERO: tela cheia vermelha (ou creme) com uma linha pequena em cima ("eu tenho") e o NÚMERO gigante.
// Formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md): o cartão vermelho com
// "eu tenho 40", com a identidade da creat.MTT (vermelho Aba 71 #E5231B, creme #F4EFE4, Anton).
// O número mira 45% da altura da tela no desenho das letras (Anton, a mais pesada e condensada da casa); quando não cabe
// na largura útil da zona segura (dois ou mais algarismos), ele enche a largura (~39% da altura com dois algarismos).
// Movimento: corte seco (a placa e o texto já estão no 1º quadro), o número entra com escala 1,12 -> 1 em 0,15 s e um
// tremor curto que morre em 0,2 s; depois fica PARADO (regra da casa). Saída: corte seco no c.ate. Dura 0,6 a 1,2 s.
// props:
//   numero: "40"            texto do número (algarismos, "3x", "+70"...)
//   linha: "eu tenho"       linha pequena em cima (Inter 900 minúscula); vazio = só o número
//   cor: "vermelho" (placa vermelha, texto creme; padrão) | "creme" (placa creme, texto vermelho)
//   altura: alvo da altura do desenho do número em fração da tela (0.45)
const TEMAS = {
  vermelho: { placa: "#E5231B", texto: "#F4EFE4", sombra: "rgba(11,11,11,0.22)", lum: 0.5 },
  creme: { placa: "#E9E4D8", texto: "#E5231B", sombra: "rgba(11,11,11,0.10)", lum: 0.15 },   // vermelho Aba 71: luminância ~0,18
};

// medidas do desenho (não da caixa) de um texto; ls = espaçamento entre letras (CSS)
function desenho(texto, fonte, ls) {
  const g = document.createElement("canvas").getContext("2d");
  g.font = fonte;
  if (ls) g.letterSpacing = ls;
  const m = g.measureText(texto);
  return { w: m.width, asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
}

// caixa do tamanho do DESENHO (+ folga pd) com o texto posto pela linha de base: é ela que o checar mede
function caixa(el, pai, cls, texto, px, m, pd, x, yTopo, css) {
  const bx = el("div", cls, pai, { position: "absolute", left: (x - pd) + "px", top: (yTopo - pd) + "px",
    width: (m.w + 2 * pd) + "px", height: (m.asc + m.desc + 2 * pd) + "px", transformOrigin: "50% 50%", color: css.color });
  const bo = (px - (m.fa + m.fd)) / 2 + m.fa;   // linha de base numa caixa de line-height 1
  const sp = el("span", "", bx, { position: "absolute", left: pd + "px", top: (pd + m.asc - bo) + "px", lineHeight: "1", whiteSpace: "nowrap", ...css });
  sp.textContent = texto;
  return bx;
}

export default function cartao_numero(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const numero = String(p.numero ?? "40").trim().toUpperCase();
  const linha = p.linha == null ? "eu tenho" : String(p.linha).trim().toLowerCase();
  const tema = TEMAS[p.cor] ?? TEMAS.vermelho;

  el("div", "mk-cn-placa", c.el, { position: "absolute", inset: "0", background: tema.placa });

  // 1) corpo do número: altura do desenho = altura * H, sem passar da largura útil (centro em x 540, até x 946)
  const cx = W / 2;
  const meia = Math.min(cx - ZONA.esquerda, W - ZONA.direita - cx) - 14 - 4 - 10;   // folga, caixa (4 px) e tremor (10 px)
  const m100 = desenho(numero, "100px Anton");
  const zonaAlt = H - ZONA.topo - ZONA.base;
  const pxL = linha ? 64 : 0;
  const mL = linha ? desenho(linha, `900 ${pxL}px Inter`, "-0.03em") : null;
  const vao = linha ? 34 : 0;
  const altL = mL ? mL.asc + mL.desc : 0;
  let px = Math.floor(Math.min(((p.altura ?? 0.45) * H) / ((m100.asc + m100.desc) / 100), (2 * meia) / (m100.w / 100)));
  px = Math.min(px, Math.floor((zonaAlt - 40 - altL - vao) / ((m100.asc + m100.desc) / 100)));
  const mN = desenho(numero, `${px}px Anton`);

  // 2) bloco (linha + número) centrado na zona segura; a linha fica alinhada à esquerda do número
  const altN = mN.asc + mN.desc;
  const total = altL + vao + altN;
  const topo = Math.round(ZONA.topo + (zonaAlt - total) / 2);
  const xN = Math.round(cx - mN.w / 2);
  const grupo = el("div", "mk-cn-grupo", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px" });
  let lin = null;
  if (mL) {
    const xL = Math.max(ZONA.esquerda + 14, xN + Math.round(px * 0.02));
    lin = caixa(el, grupo, "mk-leg mk-cn-linha", linha, pxL, mL, 6, xL, topo,
      { font: `900 ${pxL}px 'Inter'`, letterSpacing: "-0.03em", color: tema.texto });
    lin.dataset.i = c.de; lin.dataset.f = c.ate;
  }
  const num = caixa(el, grupo, "mk-display mk-cn-num", numero, px, mN, 4, xN, topo + altL + vao,
    { fontFamily: "Anton", fontSize: px + "px", letterSpacing: "0", color: tema.texto, textShadow: `0 ${Math.round(px * 0.018)}px 0 ${tema.sombra}` });
  num.dataset.i = c.de + 0.001; num.dataset.f = c.ate;

  // 3) entrada: escala 1,12 -> 1 em 0,15 s (power4.out) + tremor que morre em 0,2 s; a linha sobe 10 px junto
  tl.fromTo(num, { scale: 1.12 }, { scale: 1, duration: 0.15, ease: EASE.chegadaForte, immediateRender: false }, c.de);
  if (lin) tl.fromTo(lin, { y: 10 }, { y: 0, duration: 0.15, ease: EASE.chegada, immediateRender: false }, c.de);
  const k = px / 870;   // tremor proporcional ao corpo (870 px = dois algarismos)
  const passos = [[-9, 4], [7, -5], [-4, 3], [2, -1], [0, 0]];
  passos.forEach(([dx, dy], i) => {
    tl.to(grupo, { x: dx * k, y: dy * k, duration: 0.04, ease: "power1.out", immediateRender: false }, c.de + 0.06 + i * 0.04);
  });
  tl.set(grupo, { x: 0, y: 0 }, Math.max(0, c.de - 0.02));

  ctx.cue(c.de, "impacto", -8);
  const sel = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-cn-num`, de: c.de + 0.16, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-cn-num`, de: c.de, ate: c.ate, minimo: tema.lum });
  ctx.exigir({ tipo: "parado", alvo: `${sel} .mk-cn-num`, de: c.de + 0.3, ate: c.ate });
  if (lin) {
    ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-cn-linha`, de: c.de, ate: c.ate });
    ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-cn-linha`, de: c.de, ate: c.ate, minimo: tema.lum });
  }
}
