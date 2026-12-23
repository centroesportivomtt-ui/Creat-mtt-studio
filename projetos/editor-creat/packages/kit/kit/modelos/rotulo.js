// RÓTULO de sistema: etiqueta de vidro com ponto (status) + título + linha de apoio, que entra decodificando.
// props: x, y (canto sup. esq.), titulo, sub, cor ("ambar"|"vermelho"), ponto (true), direita (alinha pela direita em x),
//        tam (30) e tamSub (18): corpo do título e da linha de apoio (aviso legal pede apoio maior, 24+)
//        fonte, fonteApoio (22/12): cortes de assets/fonts/fontes.json para o título e a linha de apoio (par tipográfico do filme)
//        letra, corTexto, corContorno (23/12): a letra do filme (motor/etapas/tipografia.vestir): sem placa nem ponto, a mesma letra e o mesmo
//        contorno da legenda, no lugar onde a placa ficaria
import { corte, fonteCss } from "../fontes.js";
import { cssEstilo } from "../destaque.js";

export default function rotulo(ctx, c) {
  const { el, tl, EASE, prog } = ctx;
  const p = c.props, t0 = c.de;
  const F = corte(p.fonte), FA = corte(p.fonteApoio);
  const daLetra = !!(p.letra && F && p.corContorno);
  const cor = p.cor === "vermelho" ? "#FF1A1A" : "#F5B84D";
  const card = el("div", "mk-chip", c.el, { position: "absolute", top: (p.y ?? 400) + "px", display: "flex", alignItems: "center", gap: "14px", padding: "14px 22px 14px 18px",
    background: "rgba(14,14,16,0.84)", borderRadius: "8px", borderLeft: `5px solid ${cor}`, boxShadow: "0 14px 36px rgba(0,0,0,0.35)", whiteSpace: "nowrap" });
  if (daLetra) Object.assign(card.style, { background: "none", borderLeftColor: "transparent", boxShadow: "none" });
  // Zona segura: o cartão nunca passa de x 960 (coluna de botões) nem de x 60; texto longo quebra de linha em vez de vazar.
  const zD = ctx.W - ctx.ZONA.direita, zE = ctx.ZONA.esquerda;
  if (p.direita) { const xr = Math.min(p.x, zD); card.style.right = (ctx.W - xr) + "px"; card.style.maxWidth = (xr - zE) + "px"; }
  else { const xl = Math.max(zE, Math.min(p.x ?? 60, zD - 260)); card.style.left = xl + "px"; card.style.maxWidth = (zD - xl) + "px"; }
  card.style.whiteSpace = "normal"; card.style.boxSizing = "border-box";
  let pt = null;
  if (p.ponto !== false && !daLetra) pt = el("div", "", card, { width: "16px", height: "16px", borderRadius: "50%", background: cor, flex: "0 0 auto" });
  const tx = el("div", "", card, {});
  const h1 = el("div", "", tx, { font: F ? fonteCss(F, p.tam ?? 30) : `900 ${p.tam ?? 30}px 'Inter'`, letterSpacing: F ? "0.01em" : "0.03em", color: "#fff",
    ...(daLetra ? { color: p.corTexto, textTransform: "uppercase", ...cssEstilo(p.tam ?? 30, p.corContorno, { contorno: 0.24, sombra: "suave" }) } : {}) });
  const h2 = p.sub ? el("div", "", tx, { font: FA ? fonteCss(FA, p.tamSub ?? 18) : `700 ${p.tamSub ?? 18}px 'JetBrains Mono'`, letterSpacing: FA ? "0.03em" : "0.08em", color: "rgba(241,235,226,0.78)", marginTop: "3px" }) : null;
  if (h2) h2.textContent = p.sub;
  if (daLetra) tl.fromTo(card, { scale: 0.75, transformOrigin: "0% 50%" }, { scale: 1, duration: 0.24, ease: "back.out(1.9)" }, t0);
  else tl.fromTo(card, { clipPath: "inset(0% 100% 0% 0% round 8px)" }, { clipPath: "inset(0% 0% 0% 0% round 8px)", duration: 0.36, ease: EASE.chegada }, t0);
  if (h2) tl.fromTo(h2, { opacity: 0, x: -10 }, { opacity: 1, x: 0, duration: 0.3, ease: EASE.chegada }, t0 + 0.22);
  // 16/12 (onda 9; Super Kal v22, 74,6 s: o rótulo «DEUS ABENÇOE» saía por uma cortina da esquerda para a direita e o último
  // quadro mostrava «BENÇOE»): a saída nunca recorta o texto. O cartão sai INTEIRO: some e recua 16 px para a esquerda
  // (o caminho por onde entrou), com a máscara aberta até o fim. Pedaço de palavra nunca aparece na saída.
  tl.to(card, { opacity: 0, x: -16, duration: 0.22, ease: EASE.saida, immediateRender: false }, c.ate - 0.24);
  ctx.aCada((t) => {
    // revelação letra a letra (0,16 s): nunca mostra letra errada, nem no primeiro quadro do filme (pedido do dono, 02/12)
    const k = daLetra ? 1 : prog(t, t0 + 0.05, 0.16), n = Math.ceil(k * p.titulo.length);
    h1.textContent = k >= 1 ? p.titulo : p.titulo.slice(0, n);
    if (pt) pt.style.opacity = String(0.55 + 0.45 * Math.cos((t - t0) * Math.PI * 2 * 1.2));
  });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-chip`, de: c.de + 0.5, ate: c.ate - 0.3 });
}
