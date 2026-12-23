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
// 22/12 (estilos com fonte própria: estes campos só valem quando `fonte` vem; sem ela o desenho é o de sempre):
//   fonte, fonteChave: corte de assets/fonts/fontes.json (a chave usa o da comum quando não tem o dela)
//   caixa: "alta" (padrão) | "baixa" | "natural"      espaco: "0.02em"      entrelinha: 1.0      inclinar: graus (0)
//   cor (branca), corChave (âmbar), corFala (a da chave), corContorno, contorno (em), sombra, corSombra: ver cssEstilo
//   corAuge, corContornoAuge: a palavra do auge do filme (palavras[].auge) em cor e contorno só dela (padrão: a chave)
//   corVoz2: a fala de quem está atrás da câmera (palavras[].voz = 2): duas vozes, duas cores
//   entrelinha é o mínimo pedido: a página abre mais quando o contorno de uma linha encostaria na outra (entrelinhaCom)
//   escalaChave: 1.22      entrada: "pulo" (padrão) | "bate" | "sobe" | "seca"
import { destaqueDaPagina, contornoPara, corLegivel, luminancia, corDoNome, chaveDoEstilo, cssEstilo, tracoEstilo } from "../destaque.js";
import { corte, larguraCorte, em, emCaixa, entrelinhaCom } from "../fontes.js";
import { linhas as quebrarLinhas, solta } from "../sentido.js";

export default function legenda(ctx, c) {
  const { el, tl, EASE, DUR, W, H } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? 104;
  const yc = H * (p.y ?? 0.6);
  const e = p.fonte ? p : {};                             // os campos do estilo com fonte própria
  const F = corte(e.fonte), FK = corte(e.fonteChave) ?? F;
  const caixaTxt = e.caixa ?? "alta", esc = e.escalaChave ?? 1.22, ls = em(e.espaco, F ? 0 : 0.005);
  const corBase = corDoNome(e.cor, "#FFFFFF"), ctBase = e.corContorno ?? contornoPara(corBase);
  const corChave = corDoNome(e.corChave, "#F5B84D");
  const corVoz2 = e.corVoz2 ? corLegivel(corDoNome(e.corVoz2, corBase), ctBase) : corBase;
  const ctAuge = corDoNome(e.corContornoAuge, ctBase), corAuge = e.corAuge ? corLegivel(corDoNome(e.corAuge, corChave), ctAuge) : null;

  // 1) lista de palavras com tempos
  let lista = [];
  if (p.palavras) {
    lista = p.palavras.map((w) => ({ bruto: w.p ?? w.word, i: w.i ?? w.start, f: w.f ?? w.end, quebra: !!w.quebra, auge: !!w.auge, voz: w.voz }));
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

  // 18/12 (prova 8, «ECOSSISTEMA» a 140 px estourou a margem direita do Reels): a caixa centrada nunca passa da zona segura
  // (120 px de cada lado, a margem do lado dos botões) e a palavra que não quebra encolhe a página até caber. A largura de uma
  // palavra em caixa alta na fonte da casa é ~0,62 em por letra (medido: 11 letras a 140 px = 956 px); 0,66 dá folga.
  const larg = Math.min(W * (p.largura ?? 0.78), W - 2 * Math.round(W * 0.111));
  const LETRA_EM = 0.66;
  // fonte pedida por nome: a largura é a medida no próprio corte (a conta por letra vale para a Anton)
  const emDe = (w) => { const f = w.chave ? FK : F;
    return (f ? larguraCorte(f, w.t + (w.ponto ? "." : ""), 100, ls) / 100 + 0.24 : (w.t.length + (w.ponto ? 0.4 : 0) + 0.24) * LETRA_EM) * (w.chave ? esc : 1); };
  paginas.forEach((pag, n) => {
    // 23/12 (`semSolta`): a preposição sempre cabe com a palavra seguinte
    const maior = Math.max(...pag.map(emDe), ...(p.semSolta ? pag.slice(1).map((w, k) => (solta(pag[k].t) ? emDe(pag[k]) + emDe(w) : 0)) : []));
    const tamPag = maior * tam > larg ? Math.floor(larg / maior) : tam;
    const lh = !F ? "1.0" : Math.max(e.entrelinha ?? 1, entrelinhaCom(pag.map((w) => ({ f: w.chave ? FK : F, t: w.t })),
      tracoEstilo(tamPag, e) / 2 / tamPag, e.sombra === "dura" ? 0.05 : 0)).toFixed(4);
    const caixa = el("div", "mk-display mk-sombra", c.el, {
      position: "absolute", left: "50%", top: yc + "px", width: larg + "px", marginLeft: -larg / 2 + "px",
      textAlign: "center", whiteSpace: "normal", fontSize: tamPag + "px", lineHeight: lh, transform: "translateY(-50%)" + (e.inclinar ? ` rotate(${e.inclinar}deg)` : ""),
      ...(F ? { fontFamily: F.familia, fontWeight: String(F.peso), letterSpacing: ls + "em", fontVariantLigatures: "none" } : {}),
      ...(caixaTxt === "alta" ? {} : { textTransform: "none" }),
    });
    // 22/12: nunca antes do `de` da camada. Com a 1ª palavra começando 0,02 s antes, o «some» do `de` vinha DEPOIS do «aparece» e a
    // página ficava invisível a vida inteira (no filme real, três páginas sem legenda com a pessoa falando)
    const ini = Math.max(pag[0].i, c.de);
    const fim = n < paginas.length - 1 ? paginas[n + 1][0].i : Math.max(pag[pag.length - 1].f, c.ate - 0.05);
    // 16/12 (onda 4): cor de destaque desta página pelo contraste medido no fundo (motor); sem medida, o âmbar de sempre
    const dq = destaqueDaPagina(p, ini, fim, corChave);
    const doEstilo = chaveDoEstilo(e, dq);                 // 22/12: estilo com contorno próprio
    // 16/12 (onda 7): contorno de leitura em TODA palavra (destaque.js, cssLeitura). O da cor do destaque é o que o motor mediu
    // ou o que separa a cor (preto para toda a paleta da casa); o da palavra branca é sempre o preto.
    const ctDestaque = doEstilo?.contorno ?? (dq.contorno || contornoPara(dq.cor));
    // contorno escuro (o preto da paleta da casa): a palavra falada ganha a cor do destaque sobre o mesmo contorno da branca
    const falaColore = doEstilo ? ctDestaque === ctBase : luminancia(ctDestaque) < 0.18 && ctBase === "#000000";
    const corDq = doEstilo?.cor ?? corLegivel(dq.cor, ctDestaque);          // a tinta que chega a 4,8:1 contra o contorno (folga do H.264)
    // 16/12 (fecho da onda 7; revisão: "palavra-chave branca com traço branco e brilho branco até ser falada: um borrão"): com
    // contorno CLARO (cor escura de marca, contornoPara -> branco, ou o branco que o motor mandou) a chave nasce JÁ na cor dela
    // (escura sobre o contorno branco), nunca branca sobre branco; e a palavra falada que não é chave (contorno preto) ganha o
    // âmbar da casa (11,8:1 contra o preto) no lugar da cor escura, que sumiria no contorno preto.
    const chaveNasce = falaColore && !doEstilo ? corBase : corDq;
    const corFala = e.corFala ? corLegivel(corDoNome(e.corFala, corDq), ctBase) : falaColore ? corDq : ctBase === "#000000" ? "#F5B84D" : corBase;
    tl.set(caixa, { display: "none" }, c.de);
    tl.set(caixa, { display: "block" }, ini);
    tl.set(caixa, { display: "none" }, fim);
    gsap_inicial(caixa);

    pag.forEach((w, k) => {
      const auge = w.auge && w.chave && corAuge;
      const parada = w.voz === 2 ? corVoz2 : corBase;            // a cor da palavra fora da vez dela
      const s = el("span", "mk-palavra", caixa, { margin: "0 0.12em", fontSize: w.chave ? esc + "em" : "1em", color: auge ? corAuge : w.chave ? chaveNasce : parada,
        ...(w.chave && FK && FK !== F ? { fontFamily: FK.familia, fontWeight: String(FK.peso) } : {}),
        ...cssEstilo(tamPag * (w.chave ? esc : 1), auge ? ctAuge : w.chave ? ctDestaque : ctBase, e) });
      s.textContent = w.t;
      if (w.cru) s.style.textTransform = "none";
      s.dataset.i = w.i; s.dataset.f = k < pag.length - 1 ? pag[k + 1].i : fim;
      if (w.ponto) { const pt = el("span", "mk-ponto", s); pt.textContent = "."; }
      // a PÁGINA inteira aparece de uma vez, em branco e nítida (30/11, queixa do dono: palavra "sumindo e voltando").
      // Antes cada palavra nascia invisível e borrada no seu tempo; as curtas ("o", "a", "é") duravam milésimos e piscavam.
      // Agora só a palavra falada ganha o pulo (escala e subida, sem blur nem opacidade) e a cor âmbar.
      tl.set(s, { opacity: 0 }, c.de);
      tl.set(s, { opacity: 1 }, ini);
      const nasce = { bate: { scale: 1.2, y: 0 }, sobe: { scale: 1, y: tamPag * 0.32 }, seca: null }[e.entrada];
      if (nasce !== null) tl.fromTo(s, nasce ?? { scale: 1.12, y: 8 }, { scale: 1, y: 0, duration: DUR.palavra, ease: EASE.chegadaForte, immediateRender: false }, w.i);
      // ativa: âmbar enquanto é a palavra falada; depois volta a branco (palavra-chave continua âmbar)
      // 16/12 (onda 7): antes o contorno medido pelo motor só entrava na chave, e a palavra falada ficava na cor do destaque SEM
      // contorno (Super Kal v9: "UMA" vermelha sobre camisa azul-clara, 1,3:1). Agora toda palavra já nasce com o contorno.
      tl.set(s, { color: auge ? corAuge : w.chave ? corDq : w.voz === 2 && e.corVoz2 ? corVoz2 : corFala }, w.i);
      const sai = k < pag.length - 1 ? pag[k + 1].i : null;
      if (sai !== null && !w.chave) tl.to(s, { color: parada, duration: 0.1, ease: "none", immediateRender: false }, sai);
      s.classList.add("mk-leg");
    });
    // 23/12 (`semSolta`, filme do olhar de hoje): a linha é decidida aqui (kit/sentido.js), não pelo navegador: artigo ou preposição
    // nunca fica sozinho («DE | UM TEMPEROZINHO»)
    if (p.semSolta) {
      const antes = caixa.style.display;
      caixa.style.display = "block";
      const ss = [...caixa.children], ls_ = ss.map((s, k) => s.offsetWidth + 2 * 0.12 * tamPag * (pag[k].chave ? esc : 1));
      caixa.style.display = antes;
      quebrarLinhas(pag.map((w) => ({ t: w.b })), (a, b) => ls_.slice(a, b).reduce((x, y) => x + y, 0), larg + 0.5, p.semSolta === 2).slice(1).forEach(([a]) => caixa.insertBefore(document.createElement("br"), ss[a]));
    }
  });
  function gsap_inicial(caixa) { caixa.style.display = "none"; }

  ctx.cue(lista[0].i, "legenda-entra", -14);
  ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate,
    minimo: Math.min(0.5, 0.9 * Math.min(luminancia(corBase), luminancia(corChave), ...(corAuge ? [luminancia(corAuge)] : []))) });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-leg`, de: c.de, ate: c.ate });
}
