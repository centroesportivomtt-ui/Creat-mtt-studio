// CHIP DE SÉRIE (estilo "cinema", referência docs/referencias/formato-cinema-podcast-deepstory.md): selo no canto de baixo
// com o nome da série em caixa alta pequena (dourado) e a tese do vídeo em UMA linha (Instrument Serif). Dá continuidade e
// autoridade entre episódios ("mesa de negócios #012"). Fundo escuro translúcido com filete dourado à esquerda.
// Entra em 0,3 s (máscara da esquerda para a direita + subida curta, expo.out) e fica a camada toda; sai em 0,2 s.
// props:
//   serie: "mesa de negócios #012"     tese: "quem vende sem prova, vende no desconto" (uma linha)
//   lado: "esquerdo" (padrão) | "direito"
//   y: px do topo da placa (padrão: a base encosta no limite de baixo da zona segura, y 1480)
//   largura: largura máxima da placa em px (padrão 0,62 da largura útil)
//   saida: true (sai sozinho no fim da camada)
// A tese encolhe (34 -> 24 px) para caber numa linha; se ainda não couber, termina em reticências e avisa no console.
export default function chip_serie(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const L = ZONA.esquerda + 14, R = W - ZONA.direita - 14;
  const largMax = Math.min(p.largura ?? (R - L) * 0.62, R - L);
  const direito = p.lado === "direito";

  const caixa = el("div", "mk-chip mk-chip-serie", c.el, {
    position: "absolute", top: "0px", maxWidth: largMax + "px", boxSizing: "border-box",
    padding: "16px 26px 18px 24px", borderRadius: "8px", background: "rgba(10,10,12,0.66)",
    boxShadow: "0 12px 34px rgba(0,0,0,0.28)", borderLeft: "3px solid #D9B45A",
  });
  const serie = el("div", "mk-chip-serie-nome", caixa, {
    font: "500 21px/1.25 'Inter', sans-serif", letterSpacing: "0.22em", textTransform: "uppercase", color: "#D9B45A",
    whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
  });
  serie.textContent = p.serie ?? "";
  const tese = el("div", "mk-chip-serie-tese", caixa, {
    font: "400 34px/1.2 'Instrument Serif', serif", color: "#F4EFE4", marginTop: "6px",
    whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
  });
  tese.textContent = p.tese ?? "";
  if (!p.tese) tese.style.display = "none";

  // tese numa linha: encolhe até 24 px; se ainda não couber, reticências (o roteiro passou do tamanho)
  const util = largMax - 24 - 26 - 3;
  let px = 34;
  while (px > 24 && tese.scrollWidth > util + 0.5) { px--; tese.style.fontSize = px + "px"; }
  if (tese.scrollWidth > util + 0.5) console.warn(`chip_serie: a tese "${p.tese}" não cabe numa linha (${largMax}px)`);

  const x = direito ? R - caixa.offsetWidth : L;
  const y = p.y ?? Math.round(H - ZONA.base - 8 - caixa.offsetHeight);
  caixa.style.left = x + "px";
  caixa.style.top = y + "px";

  const t0 = c.de;
  const de = direito ? "inset(0% 0% 0% 100% round 8px)" : "inset(0% 100% 0% 0% round 8px)";
  tl.fromTo(caixa, { clipPath: de, y: 10, opacity: 0 }, { clipPath: "inset(0% 0% 0% 0% round 8px)", y: 0, opacity: 1, duration: 0.3, ease: EASE.chegada }, t0);
  tl.fromTo([serie, tese], { opacity: 0 }, { opacity: 1, duration: 0.24, ease: "power2.out", stagger: 0.06 }, t0 + 0.06);
  ctx.cue(t0, "chip", -14);

  if (p.saida !== false) tl.to(caixa, { opacity: 0, y: 6, duration: 0.2, ease: EASE.saida, immediateRender: false }, c.ate - 0.2);
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-chip-serie`, de: c.de + 0.32, ate: c.ate - 0.2 });
}
