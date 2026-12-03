// MOLDURA DE CARTÃO: placa creme de tela cheia com janela(s) de canto bem arredondado por onde o vídeo aparece.
// Técnica estudada em docs/referencias/formato-tipografia-cinetica-chamadegui.md (item 6), com a identidade da creat.MTT.
// A janela é REALMENTE transparente no render com alfa: a placa é um SVG com <mask> (retângulo branco menos retângulos
// arredondados pretos). A máscara soma os buracos (união), então janelas vizinhas nunca "acendem" uma sobreposição.
// A geometria é função pura de t (ctx.aCada): render por seek, sem relógio.
// Movimento: entrada SIMULTÂNEA e simétrica (a placa aparece em 0,22 s e cada janela assenta de 1,06 para 1 em volta do
// próprio centro, sem tombar nem cruzar a vizinha); saída mais curta (0,16 s), o inverso.
// props:
//   x, y, w, h: janela em fração da tela (padrão 0.07, 0.14, 0.86, 0.585: chega perto das bordas, como a referência)
//   janelas: [{x, y, w, h}, ...]  opcional, no lugar de x/y/w/h (ex.: dois cartões lado a lado: quem ouve e quem fala,
//            {x:0.05,w:0.44} e {x:0.51,w:0.44})
//   raio: raio do canto em px (64)
//   legenda: texto curto, vermelho, Inter 900 minúsculo (74 px), centrado abaixo da(s) janela(s), dentro da zona segura
//   entra: duração da entrada em s (0.22)
//   cor: cor da placa (creme #E9E4D8)
//   assinatura: texto da marca no rodapé, com a etiqueta Aba 71 à esquerda e ® à direita ("creat.MTT"; false desliga).
//               É decorativa como o HUD: fica abaixo da legenda, fora da régua de texto.
const CREME = "#E9E4D8", VERMELHO = "#E5231B";
const NS = "http://www.w3.org/2000/svg";
let nMolde = 0;

export default function moldura_cartao(ctx, c) {
  const { el, tl, EASE, W, H, ZONA, ease, clamp } = ctx;
  const p = c.props;
  const raio = p.raio ?? 64;
  const dEntra = p.entra ?? 0.22, dSai = Math.max(0.12, dEntra * 0.7);   // saída ~30% mais curta que a entrada
  const lista = (p.janelas ?? [{ x: p.x ?? 0.07, y: p.y ?? 0.14, w: p.w ?? 0.86, h: p.h ?? 0.585 }])
    .map((j) => ({ x: j.x * W, y: j.y * H, w: j.w * W, h: j.h * H }));

  // placa: <svg> de tela cheia, retângulo creme com máscara
  const id = "mkmold" + nMolde++;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  Object.assign(svg.style, { position: "absolute", left: "0", top: "0", display: "block" });
  const mask = document.createElementNS(NS, "mask");
  mask.setAttribute("id", id); mask.setAttribute("maskUnits", "userSpaceOnUse");
  for (const [k, v] of Object.entries({ x: 0, y: 0, width: W, height: H })) mask.setAttribute(k, v);
  const branco = document.createElementNS(NS, "rect");
  for (const [k, v] of Object.entries({ x: 0, y: 0, width: W, height: H, fill: "#fff" })) branco.setAttribute(k, v);
  mask.appendChild(branco);
  const buracos = lista.map(() => { const r = document.createElementNS(NS, "rect"); r.setAttribute("fill", "#000"); mask.appendChild(r); return r; });
  const defs = document.createElementNS(NS, "defs"); defs.appendChild(mask); svg.appendChild(defs);
  const placa = document.createElementNS(NS, "rect");
  for (const [k, v] of Object.entries({ x: 0, y: 0, width: W, height: H, fill: p.cor ?? CREME, mask: `url(#${id})` })) placa.setAttribute(k, v);
  svg.appendChild(placa);
  c.el.appendChild(svg);

  // geometria: k = 0 placa transparente e janelas 6% maiores, k = 1 tudo no lugar. Todas juntas.
  const eEntra = ease(EASE.chegada), eSai = ease(EASE.saida);
  ctx.aCada((t) => {
    const kIn = eEntra(clamp((t - c.de) / dEntra));
    const kOut = eSai(clamp((t - (c.ate - dSai)) / dSai));
    const k = kIn * (1 - kOut);
    svg.style.opacity = clamp(k * 1.8).toFixed(3);   // a placa fica opaca na 1ª metade: nada de véu creme demorado
    const s = 1 + 0.06 * (1 - k);
    lista.forEach((j, i) => {
      const w = j.w * s, h = j.h * s;
      const r = buracos[i];
      r.setAttribute("x", (j.x + (j.w - w) / 2).toFixed(2)); r.setAttribute("y", (j.y + (j.h - h) / 2).toFixed(2));
      r.setAttribute("width", w.toFixed(2)); r.setAttribute("height", h.toFixed(2));
      r.setAttribute("rx", raio); r.setAttribute("ry", raio);
    });
  });

  const xa = Math.min(...lista.map((j) => j.x)), xb = Math.max(...lista.map((j) => j.x + j.w));
  const fundoJan = Math.max(...lista.map((j) => j.y + j.h));

  // legenda: vermelha, Inter 900 minúscula, espaçamento negativo; entra por máscara junto com o pouso da moldura
  if (p.legenda) {
    const corpo = 74, alt = Math.round(corpo * 1.04);
    const topoLeg = Math.min(Math.round(fundoJan + 14), H - ZONA.base - alt - 4);   // sempre acima de y 1480
    const cx = Math.min(Math.max((xa + xb) / 2, ZONA.esquerda + 200), W - ZONA.direita - 200);
    const leg = el("div", "mk-moldura-leg", c.el, { position: "absolute", top: topoLeg + "px", left: Math.round(cx) + "px",
      transform: "translateX(-50%)", font: `900 ${corpo}px/1.04 'Inter'`, letterSpacing: "-0.04em", color: VERMELHO,
      textTransform: "lowercase", whiteSpace: "nowrap", padding: "0 0.08em" });
    leg.textContent = p.legenda;
    // não passa da coluna de botões nem da borda esquerda: reduz o corpo se precisar
    const cabe = W - ZONA.direita - ZONA.esquerda - 20;
    if (leg.offsetWidth > cabe) leg.style.fontSize = Math.floor(corpo * cabe / leg.offsetWidth) + "px";
    const tIn = c.de + dEntra * 0.5;
    tl.set(leg, { clipPath: "inset(100% 0% 0% 0%)" }, Math.max(0, c.de - 0.02));
    tl.fromTo(leg, { clipPath: "inset(100% -5% 0% -5%)", yPercent: 30 }, { clipPath: "inset(0% -5% 0% -5%)", yPercent: 0, duration: 0.2, ease: EASE.chegada, immediateRender: false }, tIn);
    tl.to(leg, { clipPath: "inset(0% -5% 100% -5%)", duration: 0.12, ease: EASE.saida, immediateRender: false }, c.ate - dSai - 0.04);
    ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-moldura-leg`, de: tIn + 0.2, ate: c.ate - dSai - 0.05 });
  }

  // assinatura fixa (técnica 7): etiqueta Aba 71 + marca à esquerda, ® à direita, no creme abaixo da legenda
  if (p.assinatura !== false) {
    const yA = H - ZONA.base + 22;
    const rod = el("div", "mk-moldura-assina", c.el, { position: "absolute", left: ZONA.margem + "px", top: yA + "px",
      height: "40px", display: "flex", alignItems: "center", gap: "12px" });
    const marca = el("div", "", rod, { position: "relative", width: "34px", height: "34px", flex: "0 0 auto" });
    ctx.aba(marca, 34, { left: "0", top: "0" });
    el("div", "", rod, { font: "900 24px 'Inter'", letterSpacing: "-0.02em", color: VERMELHO, whiteSpace: "nowrap" }).textContent = p.assinatura ?? "creat.MTT";
    const reg = el("div", "mk-moldura-assina", c.el, { position: "absolute", left: (W - ZONA.direita - 44) + "px", top: (yA + 2) + "px",
      font: "500 34px/1 'Inter'", color: VERMELHO });
    reg.textContent = "®";
    tl.set([rod, reg], { opacity: 0 }, Math.max(0, c.de - 0.02));
    tl.fromTo([rod, reg], { opacity: 0 }, { opacity: 1, duration: 0.2, ease: "none", immediateRender: false }, c.de + dEntra * 0.5);
    tl.to([rod, reg], { opacity: 0, duration: dSai, ease: "none", immediateRender: false }, c.ate - dSai);
  }

  ctx.cue(c.de, "abre", -16);
}
