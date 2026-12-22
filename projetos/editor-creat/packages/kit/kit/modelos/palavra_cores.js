// PALAVRA EM CORES: uma palavra em que cada letra tem uma cor (paleta de 6 cores vivas), com um pulinho por letra.
// Formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md: "criativa" multicolorida).
// Motion próprio, por cima da cena (a legenda cinética dá lugar a ele no overlay do motor: COBRE_LEGENDA). Não virou
// chave especial da legenda_cinetica para não mexer na conta de páginas que o kit e o motor fazem juntos.
// Inter 900 minúscula, apertada (a mesma voz da legenda cinética), ~62% da largura; cada letra com contorno creme fino
// (paint-order: stroke embaixo) e sombra dura curta: lê sobre qualquer fundo, claro ou escuro.
// As cores seguem a paleta em ordem (vermelho Aba 71 primeiro), sem sorteio: o mesmo texto sai sempre igual.
// Movimento: a palavra inteira está à vista no 1º quadro; cada letra dá um pulo (sobe 14% do corpo e volta, com
// comprime-e-estica no pouso) com 0,04 s de atraso entre letras; depois fica parada. Sai em corte seco.
// props:
//   texto: "criativa"     uma palavra (ou duas curtas)
//   y: centro em fração da altura (0.60)       largura: fração da largura que a palavra ocupa (0.62)
//   paleta: ["#E5231B", ...]  troca as 6 cores
//   fonte: corte de assets/fonts/fontes.json (22/12, par tipográfico do filme); sem ela, a Inter 900. Com ela, cada letra
//          leva o contorno escuro da legenda (as cores vivas leem a 4,5:1 ou mais contra ele; contra o creme, o âmbar não lê)
import { corte, fonteCss } from "../fontes.js";
import { cssEstilo, corLegivel } from "../destaque.js";

const PALETA = ["#E5231B", "#F5B84D", "#22C55E", "#2E7BFF", "#FF4FA3", "#8B5CFF"];   // luminância mínima ~0,18
const STAGGER = 0.04;

export default function palavra_cores(ctx, c) {
  const { el, tl, W, H, ZONA } = ctx;
  const p = c.props;
  const texto = String(p.texto ?? "criativa").trim().toLowerCase();
  const paleta = Array.isArray(p.paleta) && p.paleta.length ? p.paleta : PALETA;
  const F = corte(p.fonte);
  const LS = F ? "0.04em" : "-0.04em";   // com contorno grosso, um respiro para uma letra não comer a outra
  const fonte = (px) => (F ? fonteCss(F, px) : `900 ${px}px Inter`);
  const L = ZONA.esquerda + 16, R = W - ZONA.direita - 16;
  const cx = (L + R) / 2;

  // 1) corpo: ~62% da largura, nunca além da largura útil; máximo 330 px
  const g = document.createElement("canvas").getContext("2d");
  g.letterSpacing = LS;
  const med = (px) => { g.font = fonte(px); return g.measureText(texto); };
  // cada letra é uma caixa (inline-block): com fonte própria a largura é a soma das letras, sem o kerning do par
  const larguraDe = (px) => (F ? [...texto].reduce((s, ch) => { g.font = fonte(px); return s + g.measureText(ch).width; }, 0) : med(px).width);
  const w100 = larguraDe(100);
  const px = Math.floor(Math.min(p.maior ?? 330, ((p.largura ?? 0.62) * W) / (w100 / 100), (R - L - 8) / (w100 / 100)));
  const mt = med(px);
  const hop = Math.round(px * 0.14);

  // 2) linha de letras: cada letra é um inline-block (transform próprio); a caixa da linha é o desenho + o pulo
  const asc = mt.actualBoundingBoxAscent, desc = Math.max(0, mt.actualBoundingBoxDescent);
  const bo = (px - (mt.fontBoundingBoxAscent + mt.fontBoundingBoxDescent)) / 2 + mt.fontBoundingBoxAscent;
  let topo = Math.round(H * (p.y ?? 0.6) - (asc + desc) / 2);
  topo = Math.max(ZONA.topo + 16 + hop, Math.min(topo, H - ZONA.base - 20 - asc - desc));   // o pulo não sai da zona
  const linha = el("div", "mk-pcor-linha", c.el, { position: "absolute", left: Math.round(cx - larguraDe(px) / 2) + "px", top: Math.round(topo - (bo - asc)) + "px",
    font: F ? fonte(px).replace("px ", "px/1 ") : `900 ${px}px/1 'Inter'`, letterSpacing: LS, whiteSpace: "pre" });
  // fio escuro em volta do contorno creme + sombra dura curta: o "adesivo" lê sobre branco e sobre preto
  const sombra = `0 0 1.5px rgba(11,11,11,0.85), 0 ${Math.round(px * 0.03)}px 0 rgba(11,11,11,0.5), 0 2px 10px rgba(11,11,11,0.3)`;
  const letras = [...texto].map((ch, k) => {
    const s = el("span", ch.trim() ? "mk-leg mk-pcor-letra" : "", linha, { display: "inline-block", color: F ? corLegivel(paleta[k % paleta.length]) : paleta[k % paleta.length],
      WebkitTextStroke: `${Math.max(3, Math.round(px * 0.022))}px #F4EFE4`, paintOrder: "stroke fill", textShadow: sombra,
      ...(F ? { WebkitTextStroke: "0", ...cssEstilo(px, "#000000", { contorno: 0.09 }) } : {}), transformOrigin: "50% 100%" });
    s.textContent = ch;
    return s;
  }).filter((s) => s.className);

  // 3) pulinho por letra: sobe (0,09 s), desce (0,09 s), comprime no pouso (0,05 s) e assenta (0,06 s)
  letras.forEach((s, k) => {
    const t = c.de + k * STAGGER;
    s.dataset.i = t; s.dataset.f = c.ate;
    tl.fromTo(s, { y: 0, scaleX: 1, scaleY: 1 }, { y: -hop, scaleX: 0.96, scaleY: 1.06, duration: 0.09, ease: "power2.out", immediateRender: false }, t);
    tl.to(s, { y: 0, scaleX: 1, scaleY: 1, duration: 0.09, ease: "power2.in", immediateRender: false }, t + 0.09);
    tl.to(s, { scaleX: 1.07, scaleY: 0.9, duration: 0.05, ease: "power1.out", immediateRender: false }, t + 0.18);
    tl.to(s, { scaleX: 1, scaleY: 1, duration: 0.06, ease: "power1.out", immediateRender: false }, t + 0.23);
  });
  const fimPulo = c.de + (letras.length - 1) * STAGGER + 0.3;

  ctx.cue(c.de, "chip", -8);
  const sel = `[data-id="${c.id}"] .mk-pcor-letra`;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: sel, de: c.de, ate: c.ate, minimo: 0.15 });
  ctx.exigir({ tipo: "parado", alvo: sel, de: fimPulo, ate: c.ate });
}
