// LEGENDA LETRA: exemplo mínimo do SplitText (GSAP 3.15.1) no kit. Cada palavra nasce no tempo da fala, letra por letra
// (stagger de 1 quadro, DUR.letra), subindo 0,35 em com fade, em Anton caixa alta. Serve de molde para os modelos que
// quiserem tipografia por caractere; a quebra em letras usa ctx.dividir (espera document.fonts.ready, sem autoSplit).
//
// props:
//   palavras: [{ p, i, f, chave? }]   tempos absolutos; "*palavra*" ou chave:true pinta a palavra em âmbar
//   y: centro do bloco em fração da altura (0.62)     tamanho: px da letra (104)     cor: "#F4F1EA"   corChave: "#F5B84D"
//
// Contrato: o split acontece UMA vez, na montagem; o seek só move a timeline pausada (mesmo quadro no preview e no render).
export default async function legenda_letra(ctx, c) {
  const { el, tl, W, H, ZONA, DUR, EASE } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? 104;
  const ws = (p.palavras ?? []).map((w) => {
    let t = String(w.p ?? "").trim(), chave = !!w.chave;
    const m = t.match(/^\*(.+)\*([,;:!?.]*)$/);
    if (m) { chave = true; t = m[1] + m[2]; }
    return { t: t.toLocaleUpperCase("pt-BR"), i: +w.i, f: +(w.f ?? w.i + 0.3), chave };
  }).filter((w) => w.t && Number.isFinite(w.i)).sort((a, b) => a.i - b.i);
  if (!ws.length) return;

  const L = ZONA.esquerda + ZONA.margem / 2, R = W - ZONA.direita - ZONA.margem / 2;
  const bloco = el("div", "mk-letra-bloco", c.el, {
    position: "absolute", left: L + "px", width: R - L + "px", top: Math.round(H * (p.y ?? 0.62)) + "px",
    transform: "translateY(-50%)", textAlign: "center", font: `400 ${tam}px Anton`, lineHeight: "1.02",
    color: p.cor ?? "#F4F1EA", textShadow: "0 4px 18px rgba(0,0,0,.55)",
  });
  const spans = ws.map((w, n) => {
    if (n) bloco.appendChild(document.createTextNode(" "));
    const s = el("span", "mk-leg mk-letra-palavra", bloco, { display: "inline-block", color: w.chave ? (p.corChave ?? "#F5B84D") : "" });
    s.textContent = w.t;
    s.dataset.i = String(w.i);
    s.dataset.f = String(ws[n + 1]?.i ?? c.ate);   // ativa até a próxima nascer (regra legenda-clara do checar)
    return s;
  });

  for (const [n, s] of spans.entries()) {
    const corte = await ctx.dividir(s, { type: "chars", charsClass: "mk-letra" });
    tl.fromTo(corte.chars, { opacity: 0, yPercent: 35 }, {
      opacity: 1, yPercent: 0, duration: 0.22, ease: EASE.chegadaForte, stagger: DUR.letra,
    }, ws[n].i);
  }

  const sel = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-letra-palavra`, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-letra-palavra`, de: c.de, ate: c.ate });
}
