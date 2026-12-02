// FECHO_LOGO: a vinheta de assinatura da creat.MTT (02/12/2026). O plano escurece num véu quase preto com vinheta
// vermelha, as letras de "creat" sobem uma a uma por máscara, o ".MTT" vermelho é ESCRITO com uma ponta de caneta
// acesa, a marca dá uma batida (soco de escala, feixe de luz, pulso vermelho) e o CTA sobe embaixo. A logo respira até
// o fim; nada sai de cena (o filme termina no cartão).
// O logo é PNG: na montagem ele é separado por cor num canvas (parte branca / parte vermelha) e as colunas de cada
// letra do "creat" saem do alfa (vales de coluna). Tudo depende só de t (tl pausada + ctx.aCada).
// props:
//   cta: ["TEM RECEIO DE", "*CÂMERA?* SIGA @creat.mtt"]   (duas linhas; *palavra* em âmbar; "." final vermelho;
//        palavra que começa com @ mantém a caixa original)
//   apoio: "Com você na tela ou sem aparecer, a gente comunica."   (linha pequena embaixo do CTA)
//   logo: "assets/marca/logo_creatMTT_claro.png"   larguraLogo: 780 (px em tela; nunca além de 1,15x o PNG)
//   y_logo: 0.40 (centro da logo em fração da altura)   y: 0.54 (centro do bloco do CTA)
//   letras: 5 (quantas letras brancas separar)   cortes: [x, ...] (colunas de corte em px do PNG, se quiser forçar)
// Janela típica: 3,6 s. Tempos internos (relativos a `de`) escalam pela duração quando ela foge de 3,6 s.
export default async function fecho_logo(ctx, c) {
  await document.fonts.ready;   // as métricas de tinta (fio, apoio) dependem das fontes carregadas
  const { el, tl, EASE, W, H, palavras, ajustar, medir, ZONA, gsap, semente, clamp } = ctx;
  const p = c.props;
  const t0 = c.de;
  const dur = Math.max(2.6, c.ate - c.de);
  // os tempos da direção valem para 3,6 s; numa janela maior a coreografia não estica (só o respiro dura mais)
  const T = (s) => t0 + s * Math.min(1, dur / 3.6);
  const ez = (n) => gsap.parseEase(n);

  // ---------- 1. o PNG separado em camadas ----------
  const img = new Image();
  img.src = p.logo ?? "assets/marca/logo_creatMTT_claro.png";
  await img.decode();
  const IW = img.naturalWidth, IH = img.naturalHeight;
  const larg = Math.min(p.larguraLogo ?? 780, IW * 1.15, W - ZONA.esquerda - ZONA.direita - 40);
  const s = larg / IW;
  const Wd = Math.round(IW * s), Hd = Math.round(IH * s);

  const fonte = document.createElement("canvas");
  fonte.width = IW; fonte.height = IH;
  const gf = fonte.getContext("2d", { willReadFrequently: true });
  gf.drawImage(img, 0, 0);
  const dados = gf.getImageData(0, 0, IW, IH);
  const px = dados.data;
  const branco = new ImageData(IW, IH), verm = new ImageData(IW, IH);
  const perfil = new Float32Array(IW);           // alfa branco por coluna
  const vermA = new Uint8Array(IW * IH);          // alfa vermelho (para a ponta da caneta)
  let rx0 = IW, rx1 = 0, ry0 = IH, ry1 = 0, by1 = 0;
  for (let y = 0; y < IH; y++) {
    for (let x = 0; x < IW; x++) {
      const i = (y * IW + x) * 4, a = px[i + 3];
      if (a < 4) continue;
      const ehVerm = px[i] > 110 && px[i + 1] < px[i] * 0.55;
      const alvo = ehVerm ? verm : branco;
      alvo.data[i] = px[i]; alvo.data[i + 1] = px[i + 1]; alvo.data[i + 2] = px[i + 2]; alvo.data[i + 3] = a;
      if (ehVerm) {
        vermA[y * IW + x] = a;
        if (a > 40) { rx0 = Math.min(rx0, x); rx1 = Math.max(rx1, x); ry0 = Math.min(ry0, y); ry1 = Math.max(ry1, y); }
      } else {
        perfil[x] += a / 255;
        if (a > 40) by1 = Math.max(by1, y);
      }
    }
  }

  // colunas das letras brancas: grupos separados por coluna vazia; grupos largos (letras encostadas) são divididos nos
  // vales mais fundos do perfil (proeminência numa janela de 16 px), sem criar pedaço mais estreito que 11% do bloco
  const grupos = [];
  for (let x = 0, ini = -1; x <= IW; x++) {
    const v = x < IW ? perfil[x] : 0;
    if (v > 0.5 && ini < 0) ini = x;
    if (v <= 0.5 && ini >= 0) { grupos.push([ini, x - 1]); ini = -1; }
  }
  const bx0 = grupos[0]?.[0] ?? 0, bx1 = grupos[grupos.length - 1]?.[1] ?? IW - 1;
  let cortes = Array.isArray(p.cortes) ? p.cortes.slice() : [];
  if (!cortes.length) {
    const nLetras = p.letras ?? 5, minLarg = (bx1 - bx0) * 0.11, JAN = 16;
    const cand = [];
    for (const [a, b] of grupos) {
      for (let x = a + 20; x < b - 20; x++) {
        const v = perfil[x];
        if (!(v <= perfil[x - 1] && v <= perfil[x + 1])) continue;
        let esq = 0, dir = 0;
        for (let k = 1; k <= JAN; k++) { esq = Math.max(esq, perfil[x - k]); dir = Math.max(dir, perfil[Math.min(IW - 1, x + k)]); }
        const prom = Math.min(esq, dir) - v;
        if (prom >= 6) cand.push({ x, prom });
      }
    }
    cand.sort((u, v) => v.prom - u.prom);
    const bordas = () => [...grupos.flatMap(([a, b]) => [a, b + 1]), ...cortes].sort((u, v) => u - v);
    for (const c2 of cand) {
      if (grupos.length + cortes.length >= nLetras) break;
      const bs = bordas();
      const antes = bs.filter((b) => b <= c2.x).pop(), depois = bs.find((b) => b > c2.x);
      if (c2.x - antes < minLarg || depois - c2.x < minLarg) continue;
      cortes.push(c2.x);
    }
  }
  // pedaços [x0, x1) em px do PNG
  const pedacos = [];
  for (const [a, b] of grupos) {
    const dentro = cortes.filter((x) => x > a && x <= b).sort((u, v) => u - v);
    let ini = a;
    for (const x of dentro) { pedacos.push([ini, x]); ini = x; }
    pedacos.push([ini, b + 1]);
  }
  // fronteiras em px de tela INTEIROS (pedaços encostados se juntam sem fio)
  const X = (x) => Math.round(x * s);

  // camadas já na escala de tela (redução de alta qualidade uma vez, na montagem)
  const emTela = (dadosCamada) => {
    const cv = document.createElement("canvas"); cv.width = IW; cv.height = IH;
    cv.getContext("2d").putImageData(dadosCamada, 0, 0);
    const out = document.createElement("canvas"); out.width = Wd; out.height = Hd;
    const g = out.getContext("2d"); g.imageSmoothingEnabled = true; g.imageSmoothingQuality = "high";
    g.drawImage(cv, 0, 0, Wd, Hd);
    return out;
  };
  const brancoTela = emTela(branco), vermTela = emTela(verm);
  const inteiroTela = (() => { const o = document.createElement("canvas"); o.width = Wd; o.height = Hd; const g = o.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(img, 0, 0, Wd, Hd); return o; })();
  const mascaraLogo = inteiroTela.toDataURL("image/png");

  // ---------- 2. véu, vinheta vermelha e granulado ----------
  const veu = el("div", "", c.el, {
    position: "absolute", inset: "0",
    background: "radial-gradient(120% 70% at 50% 42%, rgba(30,6,8,0.945) 0%, rgba(13,4,5,0.955) 55%, rgba(5,2,3,0.96) 100%)",
  });
  // chega a ~0,89 de alfa em 0,24 s (quando a 1ª letra sobe): a letra branca nunca disputa com o rosto
  tl.fromTo(veu, { opacity: 0 }, { opacity: 1, duration: T(0.32) - t0, ease: "power2.out" }, t0);
  // poça de luz vermelha atrás da marca (respira e acende na batida)
  const cy = Math.round(H * (p.y_logo ?? 0.40));
  const poca = el("div", "", c.el, {
    position: "absolute", left: "50%", top: cy + "px", width: Wd * 1.5 + "px", height: Hd * 4.2 + "px",
    transform: "translate(-50%,-50%)",
    background: "radial-gradient(closest-side, rgba(218,41,28,0.34), rgba(218,41,28,0.10) 55%, rgba(218,41,28,0) 100%)",
    opacity: "0",
  });
  // granulado: 4 placas com semente, trocadas a 15 fps (o grão "ferve" sem relógio)
  const rnd = semente(71);
  const graos = [];
  for (let k = 0; k < 4; k++) {
    const cv = document.createElement("canvas"); cv.width = 540; cv.height = 960;
    const g = cv.getContext("2d"); const im = g.createImageData(540, 960);
    for (let i = 0; i < im.data.length; i += 4) { const v = rnd() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; }
    g.putImageData(im, 0, 0);
    Object.assign(cv.style, { position: "absolute", inset: "0", width: W + "px", height: H + "px", opacity: "0", mixBlendMode: "soft-light" });
    c.el.appendChild(cv); graos.push(cv);
  }

  // ---------- 3. a marca ----------
  const caixa = el("div", "mk-fecho-logo", c.el, {
    position: "absolute", left: Math.round(W / 2 - Wd / 2) + "px", top: Math.round(cy - Hd / 2) + "px",
    width: Wd + "px", height: Hd + "px", transformOrigin: "50% 55%",
  });
  // letras brancas: cada uma numa fenda com máscara embaixo
  const fundoTinta = Math.min(Hd, Math.ceil((by1 + 2) * s));
  const folgaCima = Math.round(Hd * 0.9);
  const letras = pedacos.map(([a, b]) => {
    const x0 = X(a), x1 = Math.min(Wd, X(b));
    const fenda = el("div", "", caixa, { position: "absolute", left: x0 + "px", top: -folgaCima + "px", width: x1 - x0 + "px", height: folgaCima + fundoTinta + "px", overflow: "hidden" });
    const cv = document.createElement("canvas"); cv.width = x1 - x0; cv.height = Hd;
    cv.getContext("2d").drawImage(brancoTela, x0, 0, x1 - x0, Hd, 0, 0, x1 - x0, Hd);
    Object.assign(cv.style, { position: "absolute", left: "0px", top: folgaCima + "px", transformOrigin: `50% ${fundoTinta}px` });
    fenda.appendChild(cv);
    return { fenda, cv };
  });
  // depois do pouso as fendas dão lugar à camada inteira (mesmos pixels, sem emenda entre letras encostadas)
  const brancoInteiro = brancoTela;
  Object.assign(brancoInteiro.style, { position: "absolute", left: "0px", top: "0px", display: "none" });
  caixa.appendChild(brancoInteiro);

  const L0 = 0.24, PASSO = 0.06, DL = 0.5;
  letras.forEach(({ cv }, i) => {
    const em = T(L0 + i * PASSO);
    tl.fromTo(cv, { y: fundoTinta + 12 }, { y: 0, duration: DL, ease: "back.out(1.55)" }, em);
    // esticar na subida, assentar no pouso (volume constante)
    tl.fromTo(cv, { scaleY: 1.16, scaleX: 0.9 }, { scaleY: 1, scaleX: 1, duration: DL * 0.85, ease: "power3.out" }, em);
  });
  const pousoLetras = T(L0 + (letras.length - 1) * PASSO) + DL + 0.02;

  // .MTT vermelho escrito: a camada visível é um canvas redesenhado a cada quadro (vermelho inteiro, depois
  // destination-in com uma frente de borda curta, inclinada no eixo da caligrafia). À direita da frente: alfa 0.
  const vermVis = document.createElement("canvas"); vermVis.width = Wd; vermVis.height = Hd;
  Object.assign(vermVis.style, { position: "absolute", left: "0px", top: "0px" });
  caixa.appendChild(vermVis);
  const gV = vermVis.getContext("2d");
  const altVerm = Math.max(8, (ry1 - ry0) * s);
  const SUAVE = Math.max(3, Math.round(altVerm * 0.08));   // borda macia: 8% da altura do bloco vermelho
  const INCL = Math.tan((18 * Math.PI) / 180);               // frente inclinada 18° (topo à direita, como as hastes)
  const E0 = T(0.75), E1 = T(1.30);                          // a caneta termina antes da batida
  const tinta = ez("power1.inOut");
  // ponta da caneta: em cada coluna, o traço vermelho mais perto do anterior (segue a escrita, não o centro da letra)
  const pontaY = new Float32Array(IW);
  {
    let ant = null;
    for (let x = 0; x < IW; x++) {
      const runs = [];
      for (let y = 0, ini = -1; y <= IH; y++) {
        const on = y < IH && vermA[y * IW + x] > 110;
        if (on && ini < 0) ini = y;
        if (!on && ini >= 0) { runs.push((ini + y - 1) / 2); ini = -1; }
      }
      if (runs.length) {
        if (ant === null) ant = runs.reduce((u, v) => u + v, 0) / runs.length;
        ant = runs.reduce((m, v) => (Math.abs(v - ant) < Math.abs(m - ant) ? v : m), runs[0]);
      }
      pontaY[x] = ant ?? IH / 2;
    }
    const sua = new Float32Array(IW);
    for (let x = 0; x < IW; x++) { let soma = 0, n = 0; for (let k = -6; k <= 6; k++) { const j = x + k; if (j >= 0 && j < IW) { soma += pontaY[j]; n++; } } sua[x] = soma / n; }
    pontaY.set(sua);
  }
  const yPonta = (xTela) => pontaY[Math.min(IW - 1, Math.max(0, Math.round(xTela / s)))] * s;
  // curso da ponta (x em tela, na linha da ponta): começa com a frente inteira antes da 1ª tinta e termina com a borda
  // macia inteira depois da última (a inclinação adianta a frente no alto da letra)
  const xIni = X(rx0), xFim = X(rx1);
  // conta exata por linha de tinta: a frente (x = xc + 4 + INCL·(yp - y)) começa encostada na 1ª tinta de cada linha e
  // termina com a borda macia além da última (sem quadro de ponta parada esperando a máscara)
  const extremos = [];   // [y de tela, x mais à esquerda, x mais à direita] por linha do PNG com tinta vermelha
  for (let y = ry0; y <= ry1; y++) {
    let e0 = -1, e1 = -1;
    for (let x = rx0; x <= rx1; x++) if (vermA[y * IW + x] > 40) { if (e0 < 0) e0 = x; e1 = x; }
    if (e0 >= 0) extremos.push([y * s, e0 * s, (e1 + 1) * s]);
  }
  const yIni = yPonta(xIni), yFim = yPonta(xFim);
  const px0 = Math.min(...extremos.map(([y, a]) => a - INCL * (yIni - y))) - 5;
  const px1 = Math.max(...extremos.map(([y, , b]) => b - INCL * (yFim - y))) + SUAVE - 3;
  const desenhaVerm = (xp, yp, cheio) => {
    gV.globalCompositeOperation = "source-over";
    gV.clearRect(0, 0, Wd, Hd);
    if (cheio === 0) return;
    gV.drawImage(vermTela, 0, 0);
    if (cheio === 1) return;
    const xF = xp + 4;                                  // a frente presa 4 px à frente da ponta
    gV.save();
    gV.globalCompositeOperation = "destination-in";
    gV.setTransform(1, 0, -INCL, 1, INCL * yp, 0);     // x' = x + INCL·(yp - y): no alto a frente vai mais à direita
    const gr = gV.createLinearGradient(xF - SUAVE, 0, xF, 0);
    gr.addColorStop(0, "rgba(0,0,0,1)"); gr.addColorStop(1, "rgba(0,0,0,0)");
    gV.fillStyle = gr;
    gV.fillRect(-Wd, -Hd, xF + Wd, Hd * 3);
    gV.restore();
  };
  const ponta = el("div", "", caixa, {
    position: "absolute", left: "0px", top: "0px", width: "44px", height: "44px", marginLeft: "-22px", marginTop: "-22px",
    background: "radial-gradient(circle, rgba(255,255,255,0.98) 0%, rgba(255,214,196,0.9) 15%, rgba(255,70,50,0.5) 36%, rgba(255,26,26,0.14) 58%, rgba(255,26,26,0) 72%)",
    opacity: "0", pointerEvents: "none",
  });
  // feixe de luz por máscara (a forma da própria logo)
  const feixe = el("div", "", caixa, {
    position: "absolute", left: "0px", top: "0px", width: Wd + "px", height: Hd + "px", opacity: "0",
    maskImage: `url(${mascaraLogo})`, WebkitMaskImage: `url(${mascaraLogo})`, maskSize: "100% 100%", WebkitMaskSize: "100% 100%",
  });

  // ---------- 4. CTA e apoio ----------
  const linhas = (p.cta ?? ["SIGA", "*@creat.mtt*"]).slice(0, 2);
  const yCta = Math.round(H * (p.y ?? 0.54));
  const largCta = Math.min(p.larguraCta ?? 700, W - ZONA.esquerda - ZONA.direita - 60);
  const limpa = (l) => l.replace(/\*/g, "").split(/\s+/).map((w) => (/^@/.test(w) ? w : w.toUpperCase())).join(" ");
  const tam = Math.min(96, ...linhas.map((l) => ajustar(limpa(l), "Anton", largCta, 96, 56)));
  const bloco = el("div", "", c.el, { position: "absolute", left: "50%", top: yCta + "px", transform: "translate(-50%,-50%)", textAlign: "center" });
  const linhaEls = linhas.map((l) => {
    const fenda = el("div", "", bloco, { overflow: "hidden", padding: `${Math.round(tam * 0.12)}px 0.18em ${Math.round(tam * 0.06)}px`, margin: `${-Math.round(tam * 0.06)}px 0` });
    const ln = el("div", "mk-display mk-sombra", fenda, { fontSize: tam + "px", lineHeight: "1" });
    palavras(l).forEach((w, k, arr) => {
      const sp = el("span", "mk-palavra" + (w.destaque ? " mk-destaque" : ""), ln);
      sp.textContent = w.t;
      if (/^@/.test(w.t)) sp.style.textTransform = "none";
      if (w.ponto) { const pt = el("span", "mk-ponto", sp); pt.textContent = "."; }
      if (k < arr.length - 1) ln.appendChild(document.createTextNode(" "));
    });
    return ln;
  });
  // ritmo vertical pela TINTA (não pela caixa): topo das maiúsculas e linha de base saem das métricas da fonte
  const fonteCta = getComputedStyle(linhaEls[0]).fontFamily;
  const metr = (fonte, px, lh, amostra) => {
    const g = document.createElement("canvas").getContext("2d"); g.font = `${fonte.peso ?? ""} ${px}px ${fonte.familia}`;
    const m = g.measureText(amostra);
    const base = (lh - (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)) / 2 + m.fontBoundingBoxAscent;
    return { topo: base - m.actualBoundingBoxAscent, base };
  };
  const escDom = bloco.getBoundingClientRect().height / Math.max(1, bloco.offsetHeight) || 1;
  const topoBloco = yCta - bloco.offsetHeight / 2;
  const relTopo = (ln) => (ln.getBoundingClientRect().top - bloco.getBoundingClientRect().top) / escDom;
  const mCta = metr({ familia: fonteCta }, tam, tam, "TEMCÂ");
  const mCtaSemAcento = metr({ familia: fonteCta }, tam, tam, "TEM");
  const tintaTopoCta = topoBloco + relTopo(linhaEls[0]) + mCtaSemAcento.topo;
  const tintaBaseCta = topoBloco + relTopo(linhaEls[linhaEls.length - 1]) + mCta.base;
  const tintaBaseLogo = cy - Hd / 2 + Math.max(by1, ry1) * s;
  // fio vermelho na metade exata entre a base da logo e o topo do CTA (risca do centro para fora)
  const fio = el("div", "", c.el, {
    position: "absolute", left: "50%", top: Math.round((tintaBaseLogo + tintaTopoCta) / 2 - 2.5) + "px", width: "132px", height: "5px",
    marginLeft: "-66px", background: "var(--mk-ponto)", borderRadius: "3px", transformOrigin: "50% 50%",
  });
  // apoio: a mesma caixa do CTA (700 px, centrada no eixo), 2 linhas equilibradas, 44 px abaixo da tinta do CTA (o "@" e o "?" descem ~4 px da linha de base: 48 na conta)
  let apoio = null, tintaBaseApoio = tintaBaseCta;
  if (p.apoio) {
    const APOIO_PX = 31, APOIO_LH = Math.round(31 * 1.25), largApoio = Math.min(largCta, 700);
    const mAp = metr({ familia: "'Inter', sans-serif", peso: 600 }, APOIO_PX, APOIO_LH, "Com");
    apoio = el("div", "mk-fecho-apoio", c.el, {
      position: "absolute", left: Math.round(W / 2 - largApoio / 2) + "px", width: largApoio + "px",
      top: Math.round(tintaBaseCta + 48 - mAp.topo) + "px", textAlign: "center", textWrap: "balance",
      font: `600 ${APOIO_PX}px/${APOIO_LH}px 'Inter', sans-serif`, letterSpacing: "0.01em", color: "rgba(241,235,226,0.92)",
      textShadow: "0 2px 10px rgba(0,0,0,0.6)",
    });
    apoio.textContent = p.apoio;
    tintaBaseApoio = tintaBaseCta + 48 - mAp.topo + apoio.offsetHeight;
  }
  // almofada escura atrás do CTA e do apoio, ATRÁS da marca: cheia de 80 px acima do CTA até 260 px abaixo do apoio
  // (com o véu: cobertura ~0,99 ali; rosto e legenda queimada do plano não aparecem como fantasma)
  const almTopo = tintaTopoCta - 190, almFim = tintaBaseApoio + 420;
  const almofada = el("div", "", c.el, {
    position: "absolute", left: "0px", width: W + "px", top: Math.round(almTopo) + "px", height: Math.round(almFim - almTopo) + "px",
    background: "linear-gradient(180deg, rgba(5,2,3,0) 0px, rgba(5,2,3,0.88) 110px, rgba(5,2,3,0.88) calc(100% - 160px), rgba(5,2,3,0) 100%)",
    maskImage: "linear-gradient(90deg, rgba(0,0,0,0) 0%, rgba(0,0,0,0.55) 14%, #000 30%, #000 70%, rgba(0,0,0,0.55) 86%, rgba(0,0,0,0) 100%)",
    WebkitMaskImage: "linear-gradient(90deg, rgba(0,0,0,0) 0%, rgba(0,0,0,0.55) 14%, #000 30%, #000 70%, rgba(0,0,0,0.55) 86%, rgba(0,0,0,0) 100%)",
  });
  c.el.insertBefore(almofada, caixa);
  tl.fromTo(almofada, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "power2.out" }, T(1.3));   // nasce com o CTA: nunca uma caixa escura vazia
  const C1 = T(1.34), C2 = T(1.42);
  linhaEls.forEach((ln, i) => {
    const em = i ? C2 : C1;
    tl.fromTo(ln, { yPercent: 105 }, { yPercent: 0, duration: 0.5, ease: EASE.chegada }, em);
    tl.fromTo(ln, { opacity: 0 }, { opacity: 1, duration: 0.12, ease: "none" }, em);
  });
  tl.fromTo(fio, { scaleX: 0, opacity: 1 }, { scaleX: 1, duration: 0.42, ease: "expo.out" }, T(1.40));
  if (apoio) tl.fromTo(apoio, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.45, ease: EASE.chegada }, T(1.72));

  // ---------- 5. tudo o que é função pura de t ----------
  const B = T(1.40);                         // a batida
  const antecipa = ez("power2.in"), soco = ez("power3.out"), feixeE = ez("power2.inOut");
  const RESPIRA = T(1.80);
  ctx.aCada((t) => {
    const r = t - t0;
    // granulado acompanha o véu
    const op = clamp(r / (T(0.4) - t0));
    const k = Math.floor(Math.max(0, r) * 15) % graos.length;
    graos.forEach((g, i) => { g.style.opacity = i === k ? String(0.10 * op) : "0"; });
    // fendas -> camada inteira
    const inteiro = t >= pousoLetras;
    letras.forEach(({ fenda }) => { fenda.style.display = inteiro ? "none" : ""; });
    brancoInteiro.style.display = inteiro ? "" : "none";

    // escrita do .MTT
    const e = clamp((t - E0) / (E1 - E0));
    const xc = px0 + (px1 - px0) * tinta(e);                 // a frente (na linha da ponta)
    const xp = clamp(xc, xIni, xFim);                         // a ponta fica sobre a tinta
    const yp = yPonta(xp);
    desenhaVerm(xc, yPonta(clamp(xc, xIni, xFim)), t < E0 ? 0 : (t >= E1 ? 1 : 2));
    // ponta da caneta: acende no começo, segue o traço e apaga em 0,08 s, antes da batida (sem crescer)
    let opP = 0, escP = 1;
    if (t >= E0 && t < E1) { opP = clamp((t - E0) / 0.06); escP = 0.95 + 0.07 * Math.sin(r * 47); }
    else if (t >= E1 && t < E1 + 0.08) { opP = 1 - (t - E1) / 0.08; escP = 1 - 0.3 * ((t - E1) / 0.08); }
    ponta.style.opacity = opP.toFixed(3);
    ponta.style.transform = `translate(${xp.toFixed(1)}px, ${yp.toFixed(1)}px) scale(${escP.toFixed(3)})`;

    // escala da marca: antecipação -> soco 1,06 -> 1 -> respiro 1,00 <-> 1,02
    let esc = 1;
    if (t >= B - 0.08 && t < B) esc = 1 - 0.015 * antecipa((t - (B - 0.08)) / 0.08);
    else if (t >= B && t < B + 0.34) esc = 1.06 - 0.06 * soco((t - B) / 0.34);
    if (t >= RESPIRA) esc *= 1 + 0.01 * (1 - Math.cos(((t - RESPIRA) / 1.6) * Math.PI * 2));
    caixa.style.transform = `scale(${esc.toFixed(5)})`;

    // pulso vermelho (brilho do .MTT) e poça de luz
    let glowA = 0, glowR = 0;
    if (t >= E1) {
      const a = clamp((t - B) / 0.7);
      glowA = t < B ? 0.25 * clamp((t - E1) / 0.05) : 0.8 * (1 - soco(a)) + 0.28 * soco(a);
      glowR = t < B ? 10 : 30 - 14 * soco(a);
      if (t >= RESPIRA) glowA *= 0.9 + 0.1 * Math.sin(((t - RESPIRA) / 1.6) * Math.PI * 2);
    }
    vermVis.style.filter = glowA > 0.01 ? `drop-shadow(0 0 ${glowR.toFixed(1)}px rgba(255,26,26,${glowA.toFixed(3)}))` : "none";
    const pocaA = clamp((t - E0) / 0.6) * 0.55 + (t >= B ? 0.45 * (1 - soco(clamp((t - B) / 0.8))) : 0);
    poca.style.opacity = pocaA.toFixed(3);

    // feixe de luz varrendo a marca (só pela máscara do PNG: nada de brilho solto fora da tinta)
    const fe = clamp((t - B) / 0.55);
    if (fe > 0 && fe < 1) {
      const xf = -160 + (Wd + 320) * feixeE(fe);
      feixe.style.opacity = "1";
      feixe.style.background = `linear-gradient(105deg, rgba(255,255,255,0) ${(xf - 110).toFixed(0)}px, rgba(255,250,240,0.55) ${(xf - 26).toFixed(0)}px, rgba(255,255,255,0.95) ${xf.toFixed(0)}px, rgba(255,250,240,0.55) ${(xf + 26).toFixed(0)}px, rgba(255,255,255,0) ${(xf + 110).toFixed(0)}px)`;
    } else feixe.style.opacity = "0";
  });

  // ---------- 6. sons, QA ----------
  ctx.cue(T(0.24), "legenda-entra", -6);
  ctx.cue(T(0.75), "risco", -4);
  ctx.cue(B, "impacto", -2);
  ctx.cue(C1, "cta", -6);

  const pousa = T(1.42) + 0.45;
  ctx.exigir({ tipo: "cta", alvo: `[data-id="${c.id}"] .mk-palavra`, de: C2 + 0.12, ate: c.ate, minimo: Math.min(2, c.ate - (C2 + 0.12) - 0.05) });
  ctx.exigir({ tipo: "parado", alvo: `[data-id="${c.id}"] .mk-display`, de: pousa, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-display, [data-id="${c.id}"] .mk-fecho-logo, [data-id="${c.id}"] .mk-fecho-apoio`, de: pousa, ate: c.ate });
}
