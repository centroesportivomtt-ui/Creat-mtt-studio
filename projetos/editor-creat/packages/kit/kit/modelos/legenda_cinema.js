// LEGENDA CINEMA: tipografia de cinema em duas vozes (referência estudada em docs/referencias/formato-cinema-podcast-deepstory.md).
//   (a) Linha comum: caixa alta, Inter Fino (300/400), espaçamento largo (0,2 em), centrada, pequena (~2,2% da altura), branca
//       com contorno de 1 px e sombra curta. A página aparece INTEIRA (nada de palavra por palavra) com fade de 0,15 s.
//   (b) Frase-chave (página com palavra-chave): três tamanhos. As palavras de apoio ficam pequenas em branco, acima (antes
//       da chave) e abaixo (depois dela); a palavra forte entra em Instrument Serif ITÁLICA dourada (#D9B45A), grande
//       (~8,5% da altura), com contorno fino escuro e sombra. Três batidas no tempo da fala: o apoio de cima nasce com a
//       página, a chave nasce no tempo dela (escala 1,06 -> 1 em 0,2 s, power2.out, fade 0,15 s) e o apoio de baixo nasce
//       quando é dito (nunca antes da chave). Sem borrão e sem rastro (lição do v138: o borrão virava barra).
//
// Regras de legibilidade:
//   - toda linha fica com opacidade 1 do fim do fade até a página sair; a página troca por CORTE quando a seguinte nasce
//     até 0,25 s depois, e sai com fade de 0,1 s (mais curto que a entrada) quando há silêncio;
//   - página só de palavras curtas ("e", "a") não é desenhada (mesma regra da legenda cinética e do motor);
//   - 22/12: a página não separa o que anda junto (número e unidade, artigo e substantivo): `gruda` de kit/sentido.js;
//   - o bloco fica preso à zona segura (com folga) e a página é recortada nela (clipPath), como na cinética;
//   - véu escuro suave atrás do bloco (prop veu), para o branco fino ler sobre fundo claro sem halo pastoso.
//
// props:
//   palavras: [{ p, i, f, chave? }]   tempos absolutos. "*palavra*" também marca a chave; "~creat.MTT" mantém a caixa original.
//   y: centro do bloco em fração da altura (0.72, terço de baixo; o motor manda outro valor quando a direção pede)
//   topo, base: limites do bloco em fração da altura (opcionais; o motor manda base com o chip de série ou de nome no ar)
//   tamanho: px da linha comum (42 = 2,2% de 1920)    peso: 300 | 400 (400; 300 só sobre imagem escura e calma)
//   espaco: letter-spacing da linha comum ("0.2em")   largura: fração da largura para quebrar a linha (0.80)
//   tamanhoChave: px máximo da chave (163 = 8,5%)     chaveLargura: fração máxima da largura que a chave ocupa (0.80)
//   acima, abaixo: escala das palavras de apoio da frase-chave sobre o tamanho (1.0 e 1.3: os três tamanhos)
//   corChave: "#D9B45A"     porPagina: máximo de palavras por página (6)     veu: true
//   22/12 (estilos com fonte própria: só valem quando `fonte` vem; o peso é o do corte):
//   fonte (linha comum), fonteChave (frase-chave; sem ela a Instrument Serif itálica)     cor: "#FFFFFF"
//   caixa: "alta" (padrão) | "baixa" | "natural"      caixaChave: "baixa" (padrão) | "alta" | "natural"
//   corContorno, contorno (em), sombra, corSombra: ver cssEstilo em destaque.js
//   saida: "corte" | "fade" (fade) só para a ÚLTIMA página: o motor manda "corte" quando a camada seguinte emenda nesta
export const PAUSA = 0.45;      // mesma pausa da legenda cinética e do motor (overlay.py)
export const CORTE = 0.25;      // a página seguinte nasce até 0,25 s depois: troca por corte, sem fade de saída
const CURTAS = new Set(["a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas",
  "um", "uma", "que", "pra", "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"]);
const nu = (t) => String(t).toLowerCase().replace(/^[~*]+|[*]+$/g, "").replace(/[^\p{L}\p{N}]/gu, "");
// 22/12: número nunca é palavra curta («49» é o preço, não um artigo)
const curta = (t) => { const s = nu(t); return s.length > 0 && !/[0-9]/.test(s) && (s.length <= 2 || CURTAS.has(s)); };
import { gruda, linhas as quebrarLinhas } from "../sentido.js";

export function paginar(ws, porPagina = 6) {
  const frases = [];
  for (const w of ws) {
    const fr = frases[frases.length - 1];
    const ant = fr?.[fr.length - 1];
    if (!fr || (w.i - ant.f) > PAUSA || /[.!?]$/.test(ant.t) || (w.chave && fr.some((x) => x.chave))) frases.push([w]); else fr.push(w);
  }
  const out = [];
  for (const fr of frases) {
    const k = Math.ceil(fr.length / porPagina);
    const pags = [];
    let a = 0;
    for (let j = 0; j < k; j++) { const n = Math.floor(fr.length / k) + (j < fr.length % k ? 1 : 0); pags.push(fr.slice(a, a + n)); a += n; }
    // 22/12: a página não termina no que anda junto com a seguinte (kit/sentido.js, `gruda`): além da curta, o número fica com
    // a unidade («200 ml»), «R$» com o número e «vamos lá» inteiro; passa quantas palavras forem preciso, enquanto há vaga
    let lim = 0;
    for (let j = 0; j < pags.length - 1; j++) {
      lim += pags[j].length;                                   // índice, na frase, da 1ª palavra da página seguinte
      while (pags[j].length > 1 && pags[j + 1].length < porPagina && !fr[lim - 1].chave
        && ((curta(fr[lim - 1].t) && !/[.,;:!?]$/.test(fr[lim - 1].t)) || gruda(fr, lim, 0, fr.length))) { pags[j + 1].unshift(pags[j].pop()); lim--; }
    }
    out.push(...pags);
  }
  return out;
}

import { destaqueDaPagina, contornoPara, corLegivel, corDoNome, luminancia, chaveDoEstilo, cssEstilo } from "../destaque.js";
import { corte, fonteCss, emCaixa } from "../fontes.js";

export default function legenda_cinema(ctx, c) {
  const { el, tl, W, H, ZONA } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? Math.round(H * 0.022);
  const peso = p.peso ?? 400;
  const ls = p.espaco ?? "0.2em";
  const lsPx = (px) => (String(ls).endsWith("em") ? parseFloat(ls) * px : parseFloat(ls) || 0);
  const tamK = p.tamanhoChave ?? Math.round(H * 0.085);
  const corK = p.corChave ?? "#D9B45A";
  const porPagina = p.porPagina ?? 6;
  const escA = p.acima ?? 1.0, escB = p.abaixo ?? 1.3;
  const e = p.fonte ? p : {};
  const F = corte(e.fonte), FK = corte(e.fonteChave);
  const corBase = corDoNome(e.cor, "#FFFFFF"), ctBase = e.corContorno ?? contornoPara(corBase);
  const FONTE_L = "'Inter Fino'", FONTE_K = "'Instrument Serif'";
  const ENTRA = 0.15, SAI = 0.1, POUSO = 0.2;

  // 1) palavras normalizadas (mesmo contrato da legenda cinética)
  const cruas = (p.palavras ?? []).map((w) => {
    let t = String(w.p ?? w.word ?? "").trim();
    let chave = !!w.chave;
    const m = t.match(/^\*(.+)\*([,;:!?.]*)$/);
    if (m) { chave = true; t = m[1] + m[2]; }
    const cru = t.startsWith("~"); if (cru) t = t.slice(1);
    return { t, cru, i: +(w.i ?? w.start), f: +(w.f ?? w.end), chave };
  }).filter((w) => w.t && Number.isFinite(w.i)).sort((a, b) => a.i - b.i);
  if (!cruas.length) return;
  cruas.forEach((w) => { if (!Number.isFinite(w.f) || w.f <= w.i) w.f = w.i + 0.25; });

  // 2) páginas: a frase quebra em pausa > 0,45 s, pontuação final ou segunda chave; frase maior que porPagina vira páginas
  //    EQUILIBRADAS (7 palavras = 4 + 3, nunca 6 + 1 com uma palavra órfã); a curta do fim de uma página passa para a
  //    seguinte ("ENTREGA EM / HORAS" vira "ENTREGA / EM HORAS"). Mesma conta do motor (overlay.paginas_cinema).
  const paginas = paginar(cruas, porPagina);
  for (let n = paginas.length - 1; n >= 0; n--) if (paginas[n].every((w) => curta(w.t))) paginas.splice(n, 1);
  if (!paginas.length) return;

  // 3) medidas: largura no DOM (kerning e espaçamento reais), altura pela linha de base (canvas), como no cartao_tipo
  const regua = el("span", "", c.el, { position: "absolute", left: "0", top: "0", visibility: "hidden", whiteSpace: "pre" });
  const cv = document.createElement("canvas").getContext("2d");
  const fonteL = (px) => (F ? fonteCss(F, px) : `${peso} ${px}px ${FONTE_L}`);
  const fonteK = (px) => (FK ? fonteCss(FK, px) : `italic 400 ${px}px ${FONTE_K}`);
  const largura = (txt, font, espaco) => {
    regua.style.font = font; regua.style.letterSpacing = espaco; regua.textContent = txt;
    return regua.getBoundingClientRect().width;
  };
  const vertical = (txt, font) => {
    cv.font = font;
    const m = cv.measureText(txt);
    return { a: m.actualBoundingBoxAscent, d: m.actualBoundingBoxDescent, fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
  };
  const caixaAlta = (w) => (w.cru ? w.t : emCaixa(w.t, e.caixa ?? "alta"));
  const minusc = (w) => (w.cru ? w.t : emCaixa(w.t, e.caixaChave ?? "baixa"));

  const L = ZONA.esquerda + 14, R = W - ZONA.direita - 14;
  const topoZ = Math.max(ZONA.topo + 12, p.topo != null ? H * p.topo : 0);
  const baseZ = Math.min(H - ZONA.base - 12, p.base != null ? H * p.base : Infinity);
  const larg = Math.min(W * (p.largura ?? 0.8), R - L);
  // centro do quadro de verdade (540) quando a linha cabe; senão encosta no limite da zona (a coluna de botões fica livre)
  const xDe = (w) => Math.min(Math.max(W / 2 - w / 2, L), R - w);

  // quebra gulosa de palavras em linhas de até `larg` (caixa alta e espaçada)
  function linhas(ws, px) {
    let out = [];
    let atual = [];
    if (p.semSolta) out = quebrarLinhas(ws, (a, b) => largura(ws.slice(a, b).map(caixaAlta).join(" "), fonteL(px), ls) - lsPx(px), larg, p.semSolta === 2).map(([a, b]) => ws.slice(a, b));
    else for (const w of ws) {
      const tenta = [...atual, w].map(caixaAlta).join(" ");
      if (atual.length && largura(tenta, fonteL(px), ls) - lsPx(px) > larg) { out.push(atual); atual = [w]; } else atual.push(w);
    }
    if (atual.length) out.push(atual);
    return out.map((ws2) => {
      const txt = ws2.map(caixaAlta).join(" ");
      return { ws: ws2, txt, px, font: fonteL(px), w: largura(txt, fonteL(px), ls) - lsPx(px), v: vertical(txt, fonteL(px)), tipo: "l" };
    });
  }

  const cuesK = [];
  const regrasK = [];

  paginas.forEach((pag, n) => {
    const ini = pag[0].i;
    const prox = paginas[n + 1]?.[0].i;
    const fimFala = pag[pag.length - 1].f;
    // a página fica até a próxima nascer; em silêncio longo sai 1,2 s depois da última palavra (no motor, a camada já vem cortada)
    const fim = prox !== undefined ? Math.min(prox, fimFala + 1.2) : Math.min(c.ate, Math.max(fimFala + 1.2, c.ate));
    // troca por corte quando a seguinte nasce logo depois; a última página obedece `saida` ("corte" quando o motor emenda outra camada)
    const corta = prox !== undefined ? prox - fim < CORTE : p.saida === "corte";
    const k = pag.findIndex((w) => w.chave);
    // 16/12 (onda 4): cor da frase-chave desta página pelo contraste medido no fundo (motor); sem medida, o dourado de sempre
    const dq = destaqueDaPagina(p, ini, fim, corK);
    const doEstilo = chaveDoEstilo(e, dq);                 // 22/12: estilo com contorno próprio

    // blocos de texto (linhas) com a batida em que nascem
    const itens = [];
    if (k < 0) {
      linhas(pag, tam).forEach((ln) => itens.push({ ...ln, nasce: ini, gap: tam * 0.62 }));
    } else {
      const antes = pag.slice(0, k), depois = pag.slice(k + 1), ch = pag[k];
      const pxA = Math.round(tam * escA), pxB = Math.round(tam * escB);
      linhas(antes, pxA).forEach((ln) => itens.push({ ...ln, nasce: ini, gap: pxA * 0.55 }));
      // chave: maior que caiba (sem passar da zona) e nunca acima de tamanhoChave
      const txtK = minusc(ch);
      const w100 = largura(txtK, fonteK(100), "0px");
      const alvo = Math.min(W * (p.chaveLargura ?? 0.8), R - L - 8);
      const sk = Math.max(Math.round(tam * 1.6), Math.min(tamK, Math.floor((alvo / w100) * 100)));
      const skCabe = Math.min(sk, Math.floor(((R - L - 8) / w100) * 100));
      itens.push({ txt: txtK, px: skCabe, font: fonteK(skCabe), w: largura(txtK, fonteK(skCabe), "0px"), v: vertical(txtK, fonteK(skCabe)),
        tipo: "k", nasce: ch.i, gap: tam * 0.5 });
      const nasceB = depois.length ? Math.max(ch.i, depois[0].i) : ch.i;
      linhas(depois, pxB).forEach((ln) => itens.push({ ...ln, nasce: nasceB, gap: pxB * 0.55 }));
    }
    if (!itens.length) return;

    // empilha pela tinta real (actualBoundingBox) e acha a linha de base de cada item
    let y = 0;
    itens.forEach((it, j) => {
      if (j > 0) {
        const antG = itens[j - 1].gap, g = Math.max(antG, it.gap);
        y += g;
      }
      it.base = y + it.v.a;
      y = it.base + it.v.d;
    });
    const alt = y;
    let dy = H * (p.y ?? 0.72) - alt / 2;
    if (dy < topoZ) dy = topoZ;
    if (dy + alt > baseZ) dy = baseZ - alt;
    itens.forEach((it) => { it.base += dy; });

    const caixa = el("div", "mk-lcn-pagina", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px", display: "none",
      clipPath: `inset(${ZONA.topo}px ${ZONA.direita}px ${ZONA.base}px ${ZONA.esquerda}px)` });
    tl.set(caixa, { display: "none" }, c.de);
    tl.set(caixa, { display: "block" }, ini);
    tl.set(caixa, { display: "none" }, fim);

    // véu FORA da caixa recortada (o recorte da zona fazia uma borda reta no véu, print de 01/12) e justo ao bloco:
    // alfa máximo 0,26 (abaixo do limite de texto do QA de zona segura) e cai a zero antes da borda
    if (p.veu !== false) {
      const bw = Math.min(Math.max(...itens.map((it) => it.w)) + 180, W - 40), bh = alt + 140;
      const veu = el("div", "mk-lcn-veu", c.el, { position: "absolute", left: W / 2 - bw / 2 + "px", top: dy + alt / 2 - bh / 2 + "px", width: bw + "px", height: bh + "px",
        display: "none", background: "radial-gradient(ellipse 50% 50% at 50% 50%, rgba(6,6,8,0.26) 0%, rgba(6,6,8,0.2) 45%, rgba(6,6,8,0.07) 78%, rgba(6,6,8,0) 100%)" });
      c.el.insertBefore(veu, caixa);                     // por baixo do texto
      tl.set(veu, { display: "none" }, c.de);
      tl.set(veu, { display: "block" }, ini);
      tl.set(veu, { display: "none" }, fim);
      tl.fromTo(veu, { opacity: 0 }, { opacity: 1, duration: ENTRA, ease: "power2.out", immediateRender: false }, ini);
      if (!corta) tl.to(veu, { opacity: 0, duration: SAI, ease: "power2.in", immediateRender: false }, fim - SAI);
    }

    itens.forEach((it) => {
      const ehK = it.tipo === "k";
      // line-height = altura da fonte (ascendente + descendente): a linha de base fica em top + ascendente, sem meia entrelinha
      const lh = it.v.fa + it.v.fd;
      const css = {
        position: "absolute", left: xDe(it.w).toFixed(1) + "px", top: (it.base - it.v.fa).toFixed(1) + "px", whiteSpace: "pre",
        font: it.font, lineHeight: lh.toFixed(2) + "px", transformOrigin: "50% 60%",
        ...(ehK
          // 16/12 (onda 7): contorno de leitura garantido (destaque.js, cssLeitura) na chave e na linha branca. Antes a branca só
          // tinha o contorno de 1 px e a chave um traço de 2 px (1 px para fora): abaixo de 4,5:1 em camisa clara
          ? { color: doEstilo?.cor ?? corLegivel(dq.cor, dq.contorno || contornoPara(dq.cor)), ...cssEstilo(lh, doEstilo?.contorno ?? (dq.contorno || contornoPara(dq.cor)), e) }
          : { color: corBase, letterSpacing: ls, ...cssEstilo(lh, ctBase, e) }),
      };
      const s = el("div", "mk-leg " + (ehK ? "mk-lcn-k" : "mk-lcn-l"), caixa, css);
      s.textContent = it.txt;
      // para o checar: a linha é "a palavra ativa" do fim do fade até sair (o fade de 0,15 s é a entrada, não leitura)
      s.dataset.i = (it.nasce + ENTRA).toFixed(3); s.dataset.f = (corta ? fim : fim - SAI).toFixed(3);
      if (ehK) s.dataset.n = `${n}`;
      tl.set(s, { opacity: 0 }, c.de);
      if (ehK) {
        tl.fromTo(s, { opacity: 0 }, { opacity: 1, duration: ENTRA, ease: "power2.out", immediateRender: false }, it.nasce);
        tl.fromTo(s, { scale: 1.06 }, { scale: 1, duration: POUSO, ease: "power2.out", immediateRender: false }, it.nasce);
        cuesK.push(it.nasce);
        regrasK.push({ n, de: it.nasce + POUSO + 0.02 });
      } else {
        tl.fromTo(s, { opacity: 0 }, { opacity: 1, duration: ENTRA, ease: "power2.out", immediateRender: false }, it.nasce);
      }
      if (!corta) tl.to(s, { opacity: 0, duration: SAI, ease: "power2.in", immediateRender: false }, fim - SAI);
    });
  });
  regua.remove();

  ctx.cue(paginas[0][0].i, "legenda-entra", -18);
  cuesK.forEach((t) => ctx.cue(t, "impacto", -16));

  const base = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "legenda-clara", alvo: `${base} .mk-lcn-l`, de: c.de, ate: c.ate, minimo: Math.min(0.5, 0.9 * luminancia(corBase)) });
  ctx.exigir({ tipo: "seguro", alvo: `${base} .mk-lcn-l`, de: c.de, ate: c.ate });
  // dourado #D9B45A: luminância ~0,48 (contraste ~10:1 sobre preto)
  ctx.exigir({ tipo: "legenda-clara", alvo: `${base} .mk-lcn-k`, de: c.de, ate: c.ate, minimo: e.fonte ? Math.min(0.45, 0.9 * luminancia(corDoNome(corK, "#D9B45A"))) : 0.45 });
  regrasK.forEach((r) => ctx.exigir({ tipo: "seguro", alvo: `${base} .mk-lcn-k[data-n="${r.n}"]`, de: r.de, ate: c.ate }));
}
