// LEGENDA CINÉTICA: tipografia que mora na cena (técnica estudada em docs/referencias/formato-tipografia-cinetica-chamadegui.md).
// Palavras em minúsculas (Inter 900, apertadas) nascem no tempo da fala e ficam ACUMULADAS num bloco compacto em volta da
// palavra-chave (2 a 3 degraus, no máximo 2 por linha). A palavra-chave entra GIGANTE (vermelho Aba 71 ou âmbar, ~62% da
// largura) com soco de escala 1,25 -> 1, borrão direcional e rastro (ghost) nos primeiros 5 quadros, e pousa parada e nítida.
//
// Regras de legibilidade (regra dura do dono):
//   - toda palavra nasce com opacidade 1 no seu tempo e não some mais até a página trocar (nada de fade-in);
//   - artigo/preposição curta ("a", "e", "em", "de"...) nasce COLADA na palavra seguinte ("a gente"): nunca fica solta;
//   - 22/12 (batida de loja: páginas «lá né», «é tenho», «ml 49», «e de»): a página quebra pelo SENTIDO (kit/sentido.js, a mesma
//     conta do motor): frase inteira quando cabe, corte na vírgula, número junto da unidade, artigo junto do substantivo, nunca
//     página só de palavra vazia; número nunca é palavra curta e a unidade não cola no número seguinte;
//   - a página nunca começa com uma palavra curta sozinha: se a seguinte é a chave, as duas nascem juntas (a página
//     anterior segura até lá; o motor faz a mesma conta em overlay.py, `nasce_pagina`);
//   - a falada fica em 1, as já ditas em 0,92 (brancas e nítidas); sombra curta e dura (sem halo pastoso);
//   - a palavra-chave só passa da zona segura nos <= 0,17 s do soco; a regra "seguro" vale para ela a partir do pouso.
//
// props:
//   palavras: [{ p: "a", i: 0.20, f: 0.32, chave?: true }, ...]  tempos absolutos (como em legenda.js).
//             "*palavra*" também marca a chave; "~creat.MTT" mantém a caixa original.
//   y: centro do bloco em fração da altura (0.60)       largura: fração útil para as pequenas (0.78)
//   topo, base: limites de cima e de baixo do bloco em fração da altura (opcionais; sem eles, a zona segura)
//   tamanho: px das pequenas (72, ~3,75% da altura)     tamanhoChave: px máximo da chave (330)
//   chaveLargura: fração da largura que a chave ocupa (0.62; encolhe para caber na zona segura)
//   corChave: "vermelho" (#E5231B, padrão) | "ambar" (#F5B84D)
//   porPagina: máximo de palavras por página, chave incluída (5). A página também troca em pausa > 0,45 s, em pontuação
//              final e quando chega uma 2ª chave (máximo 1 por página).
//   semSolta: true -> filme do olhar de hoje (23/12): a linha enche pela palavra e nenhuma fica com um artigo ou preposição sozinho
//             (kit/sentido.js, `linhas`; a mesma conta em texto_caixas.py)
//   marcas: [[t, força]] opcional, a pontuação que as palavras não mostram (1 vírgula, 2 fim de frase): ver kit/sentido.js
//   letras: true -> a palavra-chave entra LETRA POR LETRA (SplitText, ctx.dividir): 1 letra a cada quadro, cada letra com
//           escala 1,3 -> 1 em 0,12 s, sem borrão e sem rastro (lição do v138: borrão virava barra). O resto da página
//           continua como sempre (cada palavra visível desde o seu quadro). Sem `letras`, o soco da palavra inteira de sempre.
//   22/12 (estilos com fonte própria: só valem quando `fonte` vem):
//   fonte, fonteChave: cortes de assets/fonts/fontes.json      caixa, caixaChave: "baixa" (padrão) | "alta" | "natural"
//   espaco, espacoChave: letter-spacing em em ("0em")          balanco: quanto a linha foge do centro (0.7; 0 = centrada)
//   cor (branca), corContorno, contorno (em), sombra, corSombra: ver cssEstilo em destaque.js      inclinar: graus da chave (0 a 4)
//   23/12 (a letra do filme, motor/etapas/tipografia.vestir; também só com `fonte`):
//   inteira: true -> as palavras da camada são UMA página, desenhada como chegou (o motor já dividiu a fala)
//   vao: espaço entre duas palavras, em em (0.32), o mesmo dentro e fora da cola: contorno grosso pede mais ar
//   entrelinha: passo entre linhas em em (1.12)      escalaCor: quanto a palavra em cor cresce (1)
//   corVoz2: a cor das palavras de quem fala de trás da câmera (palavras[].voz = 2)
export const CURTAS = new Set(["a", "o", "as", "os", "e", "é", "em", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas",
  "um", "uma", "que", "pra", "pro", "se", "eu", "me", "te", "ao", "à", "às", "aos", "por", "com", "sem", "mas", "nem", "já", "só"]);
export const COLA = 0.45;   // a curta cola na seguinte se a seguinte começa até 0,45 s depois
const nu = (t) => String(t).toLowerCase().replace(/^[~*]+|[*]+$/g, "").replace(/[^\p{L}\p{N}]/gu, "");
import { destaqueDaPagina, luminancia, contornoPara, corDoNome, chaveDoEstilo, cssEstilo, tracoEstilo, corLegivel } from "../destaque.js";
import { corte, fonteCss, em, emCaixa, tintaCorte } from "../fontes.js";

import { paginar, colas, vazia, linhas as quebrarLinhas } from "../sentido.js";

// 22/12: número nunca é palavra curta («49» é o preço, não um artigo)
export const curta = (t) => { const s = nu(t); return !/\s/.test(String(t).trim()) && s.length > 0 && !/[0-9]/.test(s) && (s.length <= 2 || CURTAS.has(s)); };

export default async function legenda_cinetica(ctx, c) {
  const { el, tl, EASE, W, H, ZONA, clamp, blurDirecional } = ctx;
  const p = c.props;
  const tam = p.tamanho ?? 72;
  const tamK = p.tamanhoChave ?? 330;
  // 16/12 (onda 5, acervo de estilos): corChave aceita também #hex (antes só "ambar"; qualquer outra coisa virava vermelho em
  // silêncio, e o estilo de legenda do acervo com cor própria aparecia vermelho). "vermelho"/"ambar" seguem iguais.
  const corK = corDoNome(p.corChave, "#E5231B");
  const porPagina = p.porPagina ?? 5;
  const e = p.fonte ? p : {};
  const F = corte(e.fonte), FK = corte(e.fonteChave) ?? F;
  const fonte = (ehK, px) => { const f = ehK ? FK : F; return f ? fonteCss(f, px) : `900 ${px}px 'Inter'`; };
  const corBase = corDoNome(e.cor, "#FFFFFF"), ctBase = e.corContorno ?? contornoPara(corBase);
  const gira = Math.max(-4, Math.min(4, e.inclinar ?? 0)), balanco = e.balanco ?? (p.reta ? 0 : 0.7);   // 23/12: `reta` = centrada
  // 23/12 (açougue v18 contra o filme aprovado da produção): `reta` = linha reta e caixa alta. A 92 px o degrau de 20 px lia como
  // desalinho e a produção reprovou a legenda «minúscula»; o filme feito à mão usa caixa alta, na mesma altura. Estilo com `caixa`
  // própria continua mandando; filme antigo não traz `reta` e sai como saía.
  const reta = !!p.reta;
  const naCaixa = (t, chave) => emCaixa(t, (chave ? e.caixaChave ?? e.caixa : e.caixa) ?? (reta ? "alta" : "baixa"));
  const SOCO = 0.17;   // 5 quadros a 30 fps
  const LETRA_DUR = 0.12;                    // letra por letra: cada letra pousa (1,3 -> 1) em 0,12 s
  const porLetra = [];                       // chaves que entram letra por letra: divididas depois de montar a página

  // 1) palavras normalizadas
  const cruas = (p.palavras ?? []).map((w) => {
    let t = String(w.p ?? w.word ?? "").trim();
    let chave = !!w.chave;
    const m = t.match(/^\*(.+)\*([,;:!?.]*)$/);
    if (m) { chave = true; t = m[1] + m[2]; }
    const cru = t.startsWith("~"); if (cru) t = t.slice(1);
    return { t: cru ? t : e.fonte || reta ? naCaixa(t, chave) : emCaixa(t, "baixa"), b: t, cor: !!w.cor, voz: w.voz, i: +(w.i ?? w.start), f: +(w.f ?? w.end), chave };
  }).filter((w) => w.t && Number.isFinite(w.i)).sort((a, b) => a.i - b.i);
  if (!cruas.length) return;
  cruas.forEach((w) => { if (!Number.isFinite(w.f) || w.f <= w.i) w.f = w.i + 0.25; });

  // 2) páginas pelo sentido (22/12), sobre o texto como veio (a caixa alta do estilo não entra na conta): frase inteira quando
  //    cabe, corte na vírgula, nada separado do que anda junto, pausa > 0,45 s, pontuação final e segunda chave
  const porSentido = e.inteira ? [cruas.map((w) => ({ t: w.b, i: w.i, f: w.f, chave: w.chave, o: w }))] : paginar(cruas.map((w) => ({ t: w.b, i: w.i, f: w.f, chave: w.chave, o: w })), porPagina, { marcas: p.marcas ?? [] })
    .filter((pag) => !pag.every((w) => vazia(w.t)));

  // 3) cola dentro da página: curta + seguinte (não chave, sem pontuação no meio, até 0,45 s) viram UMA unidade, nascida no
  //    tempo da curta. A unidade («ml») e a que anda com a de antes («lá») não colam; ver `colas` em kit/sentido.js
  const unidades = (pag) => {
    const g = colas(pag, COLA), lista = [];
    for (let k = 0; k < pag.length; k++) {
      const w = pag[k].o;
      if (g[k]) { const nx = pag[k + 1].o; lista.push({ t: w.t + " " + nx.t, i: w.i, f: nx.f, chave: false, partes: [w, nx] }); k++; }
      else lista.push({ t: w.t, i: w.i, f: w.f, chave: w.chave, partes: [w] });
    }
    return lista;
  };
  const paginas = porSentido.map(unidades);
  // página só de palavras vazias (sobra de uma frase cortada) não é desenhada: seria texto solto (filtrada acima, mesma regra do motor)
  if (!paginas.length) return;
  // a página nunca nasce com uma curta sozinha: ela espera a seguinte (só acontece quando a seguinte é a chave)
  paginas.forEach((pag) => { if (pag.length > 1 && curta(pag[0].t) && pag[1].i - pag[0].i <= COLA) pag[0].i = pag[1].i; });

  // 23/12: com o aperto de letra da Inter Black, em caixa alta «DE PARRILLA» lia «DEPARRILLA»: o espaço dentro da unidade ganha ar
  const ar = reta && !F ? "0.1em" : "0em";
  // 4) medida real no DOM (fontes já carregadas pelo player antes de montar)
  const regua = el("span", "", c.el, { position: "absolute", left: "0", top: "0", visibility: "hidden", whiteSpace: "nowrap" });
  if (F) regua.style.fontVariantLigatures = "none";
  const medir = (txt, px, ls, ehK) => {
    regua.style.font = fonte(ehK, px);
    regua.style.letterSpacing = ls;
    regua.style.wordSpacing = ar;
    regua.textContent = txt;
    return regua.getBoundingClientRect().width;
  };

  // limites: zona segura da casa com folga, para sombra e glifo não encostarem
  const L = ZONA.esquerda + 14, R = W - ZONA.direita - 14;
  // a base desconta a entrada das pequenas (sobem 14 px com escala 1.06), para nem o 1º quadro sair da zona
  // topo/base: limites opcionais em fração da altura. O motor manda base 0.66 com chip no ar (o bloco sobe e não o cobre)
  // e topo 0.6 com o título do gancho no ar (o bloco desce e não o cobre). Se não couber, vale a base.
  const topoZ = Math.max(ZONA.topo + 10, p.topo != null ? H * p.topo : 0);
  const baseZ = Math.min(H - ZONA.base - 10 - 20, p.base != null ? H * p.base : Infinity);
  const cx = (L + R) / 2;
  const larg = Math.min(W * (p.largura ?? 0.78), R - L);
  const pL = cx - larg / 2, pR = cx + larg / 2;
  const hb = tam * 1.08;           // caixa de uma palavra pequena (line-height 1.08)
  const passo = tam * (e.entrelinha ?? 1.12);        // linhas coladas, como bloco (o contorno grosso da letra do filme abre mais)
  const degrau = reta ? 0 : tam * 0.22;       // a 2ª palavra da linha sobe um degrau (com `reta`, não)
  const folgaK = tam * 0.12;       // respiro entre pequenas e chave
  const vao = tam * (F && e.vao != null ? e.vao : 0.32);          // vão entre duas palavras da mesma linha
  const LS = F ? em(e.espaco) + "em" : "-0.035em", LSK = FK ? em(e.espacoChave ?? e.espaco) + "em" : "-0.055em";

  // 23/12 (a letra do filme): a unidade é feita de palavras medidas uma a uma, com o mesmo vão e a que vende maior
  const escCor = F ? e.escalaCor ?? 1 : 1, porPalavra = !!F && (e.vao != null || escCor !== 1);
  const medirU = (u) => (porPalavra ? u.partes.reduce((s, x) => s + medir(x.t, tam * (x.cor ? escCor : 1), LS), 0) + vao * (u.partes.length - 1) : medir(u.t, tam, LS));

  // 23/12 (`semSolta`): a linha é decidida palavra a palavra e as unidades (a cola) são feitas dentro de cada linha
  if (p.semSolta) paginas.forEach((pag, n) => {
    const nasce = pag[0].i, k = pag.findIndex((w) => w.chave), nova = [];
    let r = 0;
    for (const lado of k < 0 ? [pag] : [pag.slice(0, k), [pag[k]], pag.slice(k + 1)]) {
      const ws = lado.flatMap((w) => w.partes).map((w) => ({ t: w.b, i: w.i, f: w.f, chave: w.chave, o: w }));
      const mede = (a, b) => { const us = unidades(ws.slice(a, b)); return us.reduce((s, u) => s + medirU(u), 0) + vao * (us.length - 1); };
      for (const [a, b] of k >= 0 && lado[0] === pag[k] ? [[0, 1]] : quebrarLinhas(ws, mede, larg, p.semSolta === 2)) { nova.push(...unidades(ws.slice(a, b)).map((u) => ({ ...u, linha: r }))); r++; }
    }
    nova[0].i = nasce;
    paginas[n] = nova;
  });

  // linhas gulosas: até 2 unidades por linha, se couberem na largura
  function emLinhas(ws) {
    const linhas = [];
    if (p.semSolta) {
      for (const w of ws) { const ult = linhas[linhas.length - 1]; if (ult && ult[0].linha === w.linha) ult.push(w); else linhas.push([w]); }
      return linhas;
    }
    for (const w of ws) {
      const ult = linhas[linhas.length - 1];
      if (ult && ult.length < 2 && ult[0].w + vao + w.w <= larg) ult.push(w); else linhas.push([w]);
    }
    return linhas;
  }
  // posiciona uma linha; r = índice global da linha (alterna o lado, pouco: o bloco fica junto da chave)
  function porLinha(linha, r, y, ancora) {
    const lado = r % 2 === 0 ? -1 : 1;
    const rw = linha.reduce((s, w) => s + w.w, 0) + vao * (linha.length - 1);
    const meio = ancora ?? cx;
    let x0 = meio + lado * tam * balanco - rw / 2;
    x0 = Math.min(Math.max(x0, pL), pR - rw);
    linha.forEach((w, j) => { w.x = x0; w.y = y - (j === 1 && linha.length === 2 ? degrau : 0); x0 += w.w + vao; });
  }

  const cueChaves = [];
  paginas.forEach((pag, n) => {
    const ini = pag[0].i;
    const prox = paginas[n + 1]?.[0].i;
    const fimFala = pag[pag.length - 1].f;
    // a página fica até a próxima nascer; em silêncio longo sai 1,2 s depois da última palavra
    const fim = prox !== undefined ? Math.min(prox, fimFala + 1.2) : Math.min(c.ate, Math.max(fimFala + 1.2, c.ate));
    // 16/12 (onda 4): cor da chave desta página pelo contraste medido no fundo (motor); a clara leva contorno escuro, a escura o creme
    const dq = destaqueDaPagina(p, ini, fim, corK);
    const doEstilo = chaveDoEstilo(e, dq);                 // 22/12: estilo com contorno próprio

    // a página é recortada na zona segura: o soco de entrada da chave (escala, deslocamento e borrão) nunca desenha fora dela
    const caixa = el("div", "mk-lc-pagina", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px", display: "none",
      clipPath: `inset(${ZONA.topo}px ${ZONA.direita}px ${ZONA.base}px ${ZONA.esquerda}px)` });
    tl.set(caixa, { display: "none" }, c.de);
    tl.set(caixa, { display: "block" }, ini);
    tl.set(caixa, { display: "none" }, fim);

    // medidas e tamanho da chave (~62% da largura, sem passar da zona segura)
    const k = pag.findIndex((w) => w.chave);
    let sk = tamK;
    pag.forEach((w, j) => {
      if (j === k) {
        const w100 = medir(w.t, 100, LSK, true);
        const alvo = Math.min(W * (p.chaveLargura ?? 0.62), R - L - 8);
        // 01/12 (v111 a v119): o piso de 1,8x estourava a zona segura em palavra comprida ("acompanhamento", 14 letras).
        // A chave nunca passa da largura útil; o piso só vale quando cabe.
        const cabe = Math.floor(((R - L - 8) / w100) * 100);
        sk = Math.min(cabe, Math.max(tam * 1.8, Math.min(tamK, Math.floor((alvo / w100) * 100))));
        w.w = medir(w.t, sk, LSK, true); w.h = sk * 0.96;
      } else { w.w = medirU(w); w.h = hb; }
    });

    // layout: pequenas antes da chave acima, depois abaixo; sem chave, um bloco só; tudo ancorado no centro da chave
    const antes = k >= 0 ? pag.slice(0, k) : pag;
    const depois = k >= 0 ? pag.slice(k + 1) : [];
    const lA = emLinhas(antes), lD = emLinhas(depois);
    let y = 0, r = 0;
    lA.forEach((ln) => { const d = ln.length === 2 ? degrau : 0; porLinha(ln, r++, y + d); y += passo + d; });
    if (k >= 0) {
      const ch = pag[k];
      // estilo com fonte própria: a tinta da gigante (til do Ã, perna da vírgula) e o contorno dela pedem ar em cima e embaixo
      const [tA, tD] = FK ? tintaCorte(FK, ch.t) : [0, 0], linhaK = FK ? FK.sobe - 0.12 : 0, fora = FK ? tracoEstilo(sk, e) / 2 : 0;
      const arA = FK ? Math.max(0, (tA - linhaK) * sk + fora) : 0, arD = FK ? Math.max(0, (tD - (0.96 - linhaK)) * sk + fora) : 0;
      if (lA.length) y += folgaK - (passo - hb) + arA;
      ch.x = cx - ch.w / 2; ch.y = y;
      y += ch.h + folgaK + (lD.length ? arD : 0);
    }
    lD.forEach((ln) => { const d = ln.length === 2 ? degrau : 0; porLinha(ln, r++, y + d); y += passo + d; });

    // 23/12 (a letra do filme): a linha entra inteira e centrada, na primeira palavra dela, e cada palavra pulsa na vez dela. Palavra por palavra, o
    // lugar das que faltavam ficava vazio e a linha aparecia torta («FAZER / SUA ____»)
    if (porPalavra) for (const ln of [...lA, ...lD]) for (const w of ln) w.nasce = ln[0].i;
    // centraliza o bloco em y e prende na zona segura
    const topo = Math.min(...pag.map((w) => w.y)), base = Math.max(...pag.map((w) => w.y + w.h));
    let dy = H * (p.y ?? 0.6) - (topo + base) / 2;
    if (topo + dy < topoZ) dy = topoZ - topo;
    if (base + dy > baseZ) dy = baseZ - base;
    pag.forEach((w) => { w.y += dy; });

    pag.forEach((w, j) => {
      const ehK = j === k;
      const css = {
        position: "absolute", left: w.x.toFixed(1) + "px", top: w.y.toFixed(1) + "px", whiteSpace: "nowrap",
        font: fonte(ehK, ehK ? sk : tam).replace("px ", `px/${ehK ? 0.96 : 1.08} `), letterSpacing: ehK ? LSK : LS, wordSpacing: ar,
        // (a cor da chave fica a da página, exata: tests/test_releitura5_kit.py confere o #E5231B; a tinta de leitura de
        // destaque.js, corLegivel, ainda não entra aqui — ver o relatório da onda 7)
        color: ehK ? doEstilo?.cor ?? dq.cor : corBase, transformOrigin: "50% 55%", ...(F ? { fontVariantLigatures: "none" } : {}),
        // 16/12 (onda 7): contorno de leitura em toda palavra (destaque.js, cssLeitura), o fundo imediato da letra é o contorno em
        // qualquer cena. Antes: chave vermelha com contorno creme de 3 px (01/12, parede vermelha) dava 3,9:1 contra o próprio
        // contorno, e a branca só tinha contorno de 1 px e véu (branco sobre camisa branca abaixo de 4,5:1). A chave clara
        // (âmbar) e a vermelha levam o preto (11,8:1 e 4,59:1); cor escura de marca, o branco (contornoPara).
        ...cssEstilo(ehK ? sk : tam, ehK ? doEstilo?.contorno ?? (dq.contorno || contornoPara(dq.cor)) : ctBase, e),
      };
      const s = el("span", "mk-palavra mk-leg " + (ehK ? "mk-lc-k" : "mk-lc-p"), caixa, css);
      // 23/12 (o filme aprovado da produção): a palavra que vende sai na cor de destaque, no MESMO tamanho da linha. Só a palavra, não
      // o artigo colado nela
      if (!ehK && (porPalavra || w.partes?.some((x) => x.cor))) {
        w.partes.forEach((x, m) => {
          if (m && !porPalavra) s.append(" ");
          const b = document.createElement("span");
          b.textContent = x.t;
          if (porPalavra) {
            if (m) b.style.marginLeft = vao + "px";
            if (x.cor && escCor !== 1) Object.assign(b.style, { fontSize: escCor + "em", lineHeight: "0" }, cssEstilo(tam * escCor, ctBase, e));
            if (x.voz === 2 && e.corVoz2) b.style.color = corLegivel(corDoNome(e.corVoz2, corBase), ctBase);
          }
          // cor de marca escura sobre o contorno preto da linha não se lê: fica branca como o resto
          const v = doEstilo?.cor ?? dq.cor;
          if (x.cor && (doEstilo ? doEstilo.contorno : contornoPara(v)) === ctBase) b.style.color = v;
          s.append(b);
        });
      } else s.textContent = w.t;
      const sai = j < pag.length - 1 ? pag[j + 1].i : fim;
      const nasce = w.nasce ?? w.i;
      s.dataset.i = nasce; s.dataset.f = sai;
      if (ehK) s.dataset.n = `${n}`;
      if (ehK && gira) tl.set(s, { rotation: gira }, c.de);

      // nasce visível no tempo exato (opacidade 1 desde o primeiro quadro)
      tl.set(s, { opacity: 0 }, c.de);
      tl.set(s, { opacity: 1 }, nasce);
      if (ehK && p.letras) {
        porLetra.push({ s, w, caixa, n });
        cueChaves.push(w.i);
      } else if (ehK) {
        // 01/12 (v138, olhar de perto): o soco com borrão direcional de 26 px e dois rastros virava uma BARRA vermelha lisa por
        // 3 a 13 quadros a cada chave (12,7 s; 16,3 a 16,7 s; 18,7 s do Bastidor). Agora a chave pousa nítida em todo quadro:
        // só escala 1,18 -> 1 em 0,12 s, sem filtro e sem rastro.
        tl.fromTo(s, { scale: 1.18 }, { scale: 1, duration: 0.12, ease: EASE.chegadaForte, immediateRender: false }, w.i);
        cueChaves.push(w.i);
      } else {
        // pequena: sobe 14 px e assenta, sem fade nem blur. A letra do filme pula (cresce, passa um pouco e assenta) e fica acesa
        if (porPalavra) {
          tl.fromTo(s, { y: 16, scale: 0.72 }, { y: 0, scale: 1, duration: 0.2, ease: "back.out(2.2)", immediateRender: false }, nasce);
          if (w.i > nasce + 0.2) tl.fromTo(s, { scale: 1 }, { scale: 1.09, duration: 0.07, ease: "power1.out", yoyo: true, repeat: 1, immediateRender: false }, w.i);
        }
        else tl.fromTo(s, { y: 14, scale: 1.06 }, { y: 0, scale: 1, duration: 0.15, ease: EASE.chegadaForte, immediateRender: false }, w.i);
        if (j < pag.length - 1 && !porPalavra) tl.to(s, { opacity: 0.92, duration: 0.1, ease: "none", immediateRender: false }, sai);
      }
    });
  });
  regua.remove();

  // letra por letra: a quebra em letras mede glifos, então acontece com a página exibida por um instante (display block)
  // e a chave é recentrada pela largura nova (letras em inline-block perdem o kerning do par). 1 letra por quadro:
  // a letra k aparece no quadro f0 + k (f0 = 1º quadro em que a chave está no ar), opacidade 1 seca, escala 1,3 -> 1.
  const fimLetras = {};
  for (const { s, w, caixa, n } of porLetra) {
    const corte = await ctx.dividir(s, { type: "chars", charsClass: "mk-lc-letra" });
    const antes = caixa.style.display;
    caixa.style.display = "block";
    const larg = s.getBoundingClientRect().width;
    caixa.style.display = antes;
    if (larg > 0) s.style.left = (cx - larg / 2).toFixed(1) + "px";
    const fps = ctx.fps || 30;
    const f0 = Math.ceil(w.i * fps - 1e-6);
    let ult = w.i;
    corte.chars.forEach((ch, k) => {
      ch.style.transformOrigin = "50% 60%";
      const tk = k === 0 ? w.i : Math.max(w.i, (f0 + k) / fps - 0.002);
      tl.set(ch, { opacity: 0 }, c.de);
      tl.set(ch, { opacity: 1 }, tk);
      tl.fromTo(ch, { scale: 1.3 }, { scale: 1, duration: LETRA_DUR, ease: EASE.chegadaForte, immediateRender: false }, tk);
      ult = tk;
    });
    fimLetras[n] = ult + LETRA_DUR;
  }

  ctx.cue(paginas[0][0].i, "legenda-entra", -14);
  cueChaves.forEach((t) => ctx.cue(t, "impacto", -10));

  const base = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "legenda-clara", alvo: `${base} .mk-lc-p`, de: c.de, ate: c.ate, minimo: Math.min(0.5, 0.9 * luminancia(corBase)) });
  ctx.exigir({ tipo: "seguro", alvo: `${base} .mk-lc-p`, de: c.de, ate: c.ate });
  // chave: âmbar passa no 0.5; o vermelho Aba 71 tem luminância ~0.18 (contraste ~4.6:1 sobre preto), então a régua é 0.15
  ctx.exigir({ tipo: "legenda-clara", alvo: `${base} .mk-lc-k`, de: c.de, ate: c.ate, minimo: luminancia(corK) >= 0.5 ? 0.5 : p.semSolta ? 0.05 : e.fonte ? Math.min(0.15, 0.9 * luminancia(corK)) : 0.15 });
  paginas.forEach((pag, n) => {
    const ch = pag.find((w) => w.chave);
    // letra por letra: a regra vale depois que a última letra pousou (a escala 1,3 de uma letra da ponta é recortada na zona)
    if (ch) ctx.exigir({ tipo: "seguro", alvo: `${base} .mk-lc-k[data-n="${n}"]`, de: (fimLetras[n] ?? ch.i + SOCO) + 0.02, ate: c.ate });
  });
}
