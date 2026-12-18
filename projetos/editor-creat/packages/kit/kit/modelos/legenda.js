// LEGENDA: palavra por palavra, palavra ativa em âmbar que NUNCA pisca escura.
// Por que nunca pisca: a palavra entra com opacidade 1 desde o primeiro quadro (o que anima é escala e blur),
// a cor só viaja entre duas cores claras (âmbar <-> branco, sem passar por escuro) e não existe caixa de fundo
// que acende por cima ou por baixo do texto. O `checar` mede a luminância da palavra ativa em todo quadro.
// props:
//   texto: "cada quadro | deste vídeo | é *código*."  ("|" quebra a página; *palavra* fica âmbar e maior)
//   ritmo: segundos por palavra quando não há tempos (0.3)   inicio: tempo local da 1ª palavra (0.1)
//   palavras: [{ p: "CADA", i: 2.60, f: 2.85 }, ...]  tempos absolutos (ex.: transcrição do faster-whisper)
//   porPagina: máximo de palavras por página quando não há "|" (3)
//   y: centro da legenda em fração da altura (0.60)   tamanho: px (104)   largura: fração útil (0.78)
import { destaqueDaPagina, cssLeitura, contornoPara, corLegivel, luminancia } from "../destaque.js";

export default function legenda(ctx, c) {
  const { el, tl, EASE, DUR, W, H } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? 104;
  const yc = H * (p.y ?? 0.6);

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
    return { ...w, t: cru ? t : t.toUpperCase(), ponto, chave, cru };
  });

  // 2) páginas
  const porPagina = p.porPagina ?? 3;
  const paginas = [];
  for (const w of lista) {
    const ult = paginas[paginas.length - 1];
    if (!ult || w.quebra || (!p.texto && ult.length >= porPagina)) paginas.push([w]);
    else ult.push(w);
  }

  // 18/12 (prova 8, «ECOSSISTEMA» a 140 px estourou a margem direita do Reels): a caixa centrada nunca passa da zona segura
  // (120 px de cada lado, a margem do lado dos botões) e a palavra que não quebra encolhe a página até caber. A largura de uma
  // palavra em caixa alta na fonte da casa é ~0,62 em por letra (medido: 11 letras a 140 px = 956 px); 0,66 dá folga.
  const larg = Math.min(W * (p.largura ?? 0.78), W - 2 * Math.round(W * 0.111));
  const LETRA_EM = 0.66;
  paginas.forEach((pag, n) => {
    const maior = Math.max(...pag.map((w) => (w.t.length + (w.ponto ? 0.4 : 0) + 0.24) * LETRA_EM * (w.chave ? 1.22 : 1)));
    const tamPag = maior * tam > larg ? Math.floor(larg / maior) : tam;
    const caixa = el("div", "mk-display mk-sombra", c.el, {
      position: "absolute", left: "50%", top: yc + "px", width: larg + "px", marginLeft: -larg / 2 + "px",
      textAlign: "center", whiteSpace: "normal", fontSize: tamPag + "px", lineHeight: "1.0", transform: "translateY(-50%)",
    });
    const ini = pag[0].i;
    const fim = n < paginas.length - 1 ? paginas[n + 1][0].i : Math.max(pag[pag.length - 1].f, c.ate - 0.05);
    // 16/12 (onda 4): cor de destaque desta página pelo contraste medido no fundo (motor); sem medida, o âmbar de sempre
    const dq = destaqueDaPagina(p, ini, fim, "#F5B84D");
    // 16/12 (onda 7): contorno de leitura em TODA palavra (destaque.js, cssLeitura). O da cor do destaque é o que o motor mediu
    // ou o que separa a cor (preto para toda a paleta da casa); o da palavra branca é sempre o preto.
    const ctDestaque = dq.contorno || contornoPara(dq.cor);
    // contorno escuro (o preto da paleta da casa): a palavra falada ganha a cor do destaque sobre o mesmo contorno da branca
    const falaColore = luminancia(ctDestaque) < 0.18;
    const corDq = corLegivel(dq.cor, ctDestaque);          // a tinta que chega a 4,8:1 contra o contorno (folga do H.264)
    // 16/12 (fecho da onda 7; revisão: "palavra-chave branca com traço branco e brilho branco até ser falada: um borrão"): com
    // contorno CLARO (cor escura de marca, contornoPara -> branco, ou o branco que o motor mandou) a chave nasce JÁ na cor dela
    // (escura sobre o contorno branco), nunca branca sobre branco; e a palavra falada que não é chave (contorno preto) ganha o
    // âmbar da casa (11,8:1 contra o preto) no lugar da cor escura, que sumiria no contorno preto.
    const chaveNasce = falaColore ? "#FFFFFF" : corDq;
    const corFala = falaColore ? corDq : "#F5B84D";
    tl.set(caixa, { display: "none" }, c.de);
    tl.set(caixa, { display: "block" }, ini);
    tl.set(caixa, { display: "none" }, fim);
    gsap_inicial(caixa);

    pag.forEach((w, k) => {
      const s = el("span", "mk-palavra", caixa, { margin: "0 0.12em", fontSize: w.chave ? "1.22em" : "1em", color: w.chave ? chaveNasce : "#FFFFFF",
        ...cssLeitura(tamPag * (w.chave ? 1.22 : 1), w.chave ? ctDestaque : "#000000") });
      s.textContent = w.t;
      if (w.cru) s.style.textTransform = "none";
      s.dataset.i = w.i; s.dataset.f = k < pag.length - 1 ? pag[k + 1].i : fim;
      if (w.ponto) { const pt = el("span", "mk-ponto", s); pt.textContent = "."; }
      // a PÁGINA inteira aparece de uma vez, em branco e nítida (30/11, queixa do dono: palavra "sumindo e voltando").
      // Antes cada palavra nascia invisível e borrada no seu tempo; as curtas ("o", "a", "é") duravam milésimos e piscavam.
      // Agora só a palavra falada ganha o pulo (escala e subida, sem blur nem opacidade) e a cor âmbar.
      tl.set(s, { opacity: 0 }, c.de);
      tl.set(s, { opacity: 1 }, ini);
      tl.fromTo(s, { scale: 1.12, y: 8 }, { scale: 1, y: 0, duration: DUR.palavra, ease: EASE.chegadaForte, immediateRender: false }, w.i);
      // ativa: âmbar enquanto é a palavra falada; depois volta a branco (palavra-chave continua âmbar)
      // 16/12 (onda 7): antes o contorno medido pelo motor só entrava na chave, e a palavra falada ficava na cor do destaque SEM
      // contorno (Super Kal v9: "UMA" vermelha sobre camisa azul-clara, 1,3:1). Agora toda palavra já nasce com o contorno.
      tl.set(s, { color: w.chave ? corDq : corFala }, w.i);
      const sai = k < pag.length - 1 ? pag[k + 1].i : null;
      if (sai !== null && !w.chave) tl.to(s, { color: "#FFFFFF", duration: 0.1, ease: "none", immediateRender: false }, sai);
      s.classList.add("mk-leg");
    });
  });
  function gsap_inicial(caixa) { caixa.style.display = "none"; }

  ctx.cue(lista[0].i, "legenda-entra", -14);
  ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate, minimo: 0.5 });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate });
}
