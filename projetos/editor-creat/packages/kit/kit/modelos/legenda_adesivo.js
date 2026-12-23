// LEGENDA ADESIVO (Maryna Biscoitos, 25/11/2026): a mesma régua de tempo da `legenda`, com cara de adesivo de marca:
// Lilita One branca com contorno grosso escuro (como o adesivo do carro da Maryna), página levemente inclinada que alterna
// o lado, palavra falada que "cola" com um tranco de escala e uma fita vermelha por trás. Palavra-chave fica amarela.
// A palavra NUNCA escurece (o texto é sempre branco ou amarelo claro; a fita fica atrás, não por cima).
// Base: LEGENDA palavra por palavra, palavra ativa em âmbar que NUNCA pisca escura.
// Por que nunca pisca: a palavra entra com opacidade 1 desde o primeiro quadro (o que anima é escala e blur),
// a cor só viaja entre duas cores claras (âmbar <-> branco, sem passar por escuro) e não existe caixa de fundo
// que acende por cima ou por baixo do texto. O `checar` mede a luminância da palavra ativa em todo quadro.
// props:
//   texto: "cada quadro | deste vídeo | é *código*."  ("|" quebra a página; *palavra* fica âmbar e maior)
//   ritmo: segundos por palavra quando não há tempos (0.3)   inicio: tempo local da 1ª palavra (0.1)
//   palavras: [{ p: "CADA", i: 2.60, f: 2.85 }, ...]  tempos absolutos (ex.: transcrição do faster-whisper)
//   porPagina: máximo de palavras por página quando não há "|" (3)
//   y: centro da legenda em fração da altura (0.60)   tamanho: px (104)   largura: fração útil (0.78)
// 22/12 (estilos com fonte própria: só valem quando `fonte` vem):
//   fonte, fonteChave, caixa ("alta" | "baixa" | "natural"), espaco ("0.01em"), entrelinha (1.08), inclinar (2.2 graus, alterna o lado)
//   cor (branca), corChave (#FFD23F), corContorno (#241612), contorno (0.16 em), corFita (#E3121B), fita (true), escalaChave (1.18)
import { corDoNome, luminancia, cssAdesivo } from "../destaque.js";
import { corte, larguraCorte, em, emCaixa, entrelinhaCom } from "../fontes.js";
import { linhas as quebrarLinhas, solta } from "../sentido.js";

export default function legenda_adesivo(ctx, c) {
  const { el, tl, EASE, DUR, W, H } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? 104;
  const yc = H * (p.y ?? 0.6);
  const e = p.fonte ? p : {};
  const F = corte(e.fonte), FK = corte(e.fonteChave) ?? F;
  const caixaTxt = e.caixa ?? "alta", esc = e.escalaChave ?? 1.18, ls = em(e.espaco, 0.01), gira = e.inclinar ?? 2.2;
  const corBase = corDoNome(e.cor, "#FFFFFF"), corK = corDoNome(e.corChave, "#FFD23F");
  const ct = corDoNome(e.corContorno, "#241612"), traco = e.contorno ?? 0.16;

  // 1) lista de palavras com tempos
  let lista = [];
  if (p.palavras) {
    lista = p.palavras.map((w) => ({ bruto: w.p ?? w.word, i: w.i ?? w.start, f: w.f ?? w.end, quebra: !!w.quebra }));
  } else {
    const ritmo = p.ritmo ?? 0.3;
    let t = c.de + (p.inicio ?? 0.1);
    for (const pag of p.texto.split("|")) {
      pag.trim().split(/\s+/).filter(Boolean).forEach((w, k) => {
        lista.push({ bruto: w, i: t, f: t + ritmo, quebra: k === 0 });
        t += ritmo * (/[.,!?]$/.test(w) ? 1.6 : 1);
      });
    }
  }
  lista = lista.map((w) => {
    const ponto = /\.\*?$/.test(w.bruto);
    let t = w.bruto.replace(/\.(\*?)$/, "$1");
    const mch = t.match(/^\*(.*)\*([,;:!?]*)$/);   // *PALAVRA*, com pontuação depois também é palavra-chave
    const chave = !!mch;
    if (chave) t = mch[1] + mch[2];
    const cru = t.startsWith("~"); if (cru) t = t.slice(1);   // ~creat.MTT: mantém a caixa da marca
    return { ...w, b: t + (ponto ? "." : ""), t: cru ? t : caixaTxt === "alta" ? t.toUpperCase() : emCaixa(t, caixaTxt), ponto, chave, cru };
  });

  // 2) páginas
  const porPagina = p.porPagina ?? 3;
  const paginas = [];
  for (const w of lista) {
    const ult = paginas[paginas.length - 1];
    if (!ult || w.quebra || (!p.texto && ult.length >= porPagina)) paginas.push([w]);
    else ult.push(w);
  }

  // com fonte própria: a caixa nunca passa da zona segura e a palavra que não quebra encolhe a página (a regra da `legenda`)
  const larg = F ? Math.min(W * (p.largura ?? 0.78), W - 2 * Math.round(W * 0.111)) : W * (p.largura ?? 0.78);
  const emDe = (w) => { const f = w.chave ? FK : F; return (larguraCorte(f, w.t + (w.ponto ? "." : ""), 100, ls) / 100 + 0.52) * (w.chave ? esc : 1); };
  paginas.forEach((pag, n) => {
    // 23/12 (`semSolta`): a preposição sempre cabe com a palavra seguinte
    const maior = F ? Math.max(...pag.map(emDe), ...(p.semSolta ? pag.slice(1).map((w, k) => (solta(pag[k].t) ? emDe(pag[k]) + emDe(w) : 0)) : [])) : 0;
    const tamPag = maior * tam > larg ? Math.floor(larg / maior) : tam;
    // a sombra do adesivo desce 0,07 em: as linhas abrem até o contorno de uma não encostar na outra
    const lh = !F ? "1.08" : Math.max(e.entrelinha ?? 1, entrelinhaCom(pag.map((w) => ({ f: w.chave ? FK : F, t: w.t })), traco / 2, 0.07)).toFixed(4);
    const caixa = el("div", "", c.el, {
      position: "absolute", left: "50%", top: yc + "px", width: larg + "px", marginLeft: -larg / 2 + "px",
      textAlign: "center", whiteSpace: "normal", fontSize: tamPag + "px", lineHeight: lh, transform: `translateY(-50%) rotate(${n % 2 ? gira : -gira}deg)`,
      fontFamily: F ? F.familia : "'Lilita One', 'Anton', sans-serif", textTransform: caixaTxt === "alta" ? "uppercase" : "none", letterSpacing: ls + "em",
      ...(F ? { fontWeight: String(F.peso), fontVariantLigatures: "none" } : {}),
    });
    const ini = Math.max(pag[0].i, c.de);   // 22/12: nunca antes do `de` da camada (senão a página fica invisível; ver legenda.js)
    const fim = n < paginas.length - 1 ? paginas[n + 1][0].i : Math.max(pag[pag.length - 1].f, c.ate - 0.05);
    tl.set(caixa, { display: "none" }, c.de);
    tl.set(caixa, { display: "block" }, ini);
    tl.set(caixa, { display: "none" }, fim);
    gsap_inicial(caixa);

    pag.forEach((w, k) => {
      const s = el("span", "mk-palavra", caixa, { margin: "0 0.26em", fontSize: w.chave ? esc + "em" : "1em", color: w.chave ? corK : corBase,
        ...(w.chave && FK && FK !== F ? { fontFamily: FK.familia, fontWeight: String(FK.peso) } : {}),
        position: "relative", display: "inline-block",
        ...(F ? cssAdesivo(tamPag * (w.chave ? esc : 1), ct, traco) : { WebkitTextStroke: `${traco}em ${ct}`, paintOrder: "stroke fill",
          textShadow: `0 0.07em 0 ${ct}, 0 0.12em 0.18em rgba(0,0,0,0.45)` }) });
      const fita = el("span", "", s, { position: "absolute", left: "-0.12em", right: "-0.12em", top: "0.30em", bottom: "0.02em", background: corDoNome(e.corFita, "#E3121B"), ...(e.fita === false ? { display: "none" } : {}),
        borderRadius: "0.12em", zIndex: "-1", transformOrigin: "0 50%", transform: "scaleX(0) rotate(-2deg)" });
      const txt = el("span", "", s, { position: "relative" }); txt.textContent = w.t;
      if (w.cru) s.style.textTransform = "none";
      s.dataset.i = w.i; s.dataset.f = k < pag.length - 1 ? pag[k + 1].i : fim;
      if (w.ponto) { const pt = el("span", "", s, { position: "relative", color: corK }); pt.textContent = "."; }
      caixa.style.isolation = "isolate";
      // entrada: opacidade 1 já no 1º quadro; anima escala, subida e blur
      tl.set(s, { opacity: 0 }, c.de);
      tl.set(s, { opacity: 1 }, Math.max(w.i, c.de));
      tl.fromTo(s, { scale: 1.12, y: -6, rotation: k % 2 ? 3 : -3 }, { scale: 1, y: 0, rotation: 0, duration: 0.2, ease: "back.out(1.8)", immediateRender: false }, w.i);
      // ativa: fita vermelha corre por trás da palavra falada e sai quando entra a próxima
      tl.fromTo(fita, { scaleX: 0 }, { scaleX: 1, duration: 0.14, ease: "power3.out", immediateRender: false }, w.i);
      const sai = k < pag.length - 1 ? pag[k + 1].i : null;
      if (sai !== null) tl.to(fita, { scaleX: 0, transformOrigin: "100% 50%", duration: 0.12, ease: "power2.in", immediateRender: false }, sai);
      s.classList.add("mk-leg");
    });
    // 23/12 (`semSolta`, filme do olhar de hoje): a linha é decidida aqui (kit/sentido.js), não pelo navegador: artigo ou preposição
    // nunca fica sozinho («DE | UM TEMPEROZINHO»)
    if (p.semSolta) {
      const antes = caixa.style.display;
      caixa.style.display = "block";
      const ss = [...caixa.children], ls_ = ss.map((s, k) => s.offsetWidth + 2 * 0.26 * tamPag * (pag[k].chave ? esc : 1));
      caixa.style.display = antes;
      quebrarLinhas(pag.map((w) => ({ t: w.b })), (a, b) => ls_.slice(a, b).reduce((x, y) => x + y, 0), larg + 0.5, p.semSolta === 2).slice(1).forEach(([a]) => caixa.insertBefore(document.createElement("br"), ss[a]));
    }
  });
  function gsap_inicial(caixa) { caixa.style.display = "none"; }

  ctx.cue(lista[0].i, "legenda-entra", -14);
  ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate, minimo: Math.min(0.5, 0.9 * Math.min(luminancia(corBase), luminancia(corK))) });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate });
}
