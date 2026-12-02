// FECHO_LOGO: a vinheta de assinatura da creat.MTT com a marca OFICIAL (creat.MTT STUDIO), refeita em 02/12/2026.
// REGRA DO DONO (02/12/2026): logo em vídeo entra SEMPRE animada, a partir do VETOR, rasterizada no tamanho final ou
// maior, com fundo transparente (nunca dentro de selo, caixa, pílula ou quadrado de cor; nunca PNG ampliado; nunca parada).
// A marca é lida do SVG oficial (kit/marca.js): cada parte é o PRÓPRIO path em SVG em linha, nítido em qualquer escala.
// Coreografia (segundos a partir do início do cartão; janela padrão 4,3 s; tudo é função pura de t):
//   0,00–0,24  o plano escurece ATÉ O FIM (véu >= 0,95 em 0,24 s) com vinheta radial vermelho-escura nas bordas
//   0,24–0,82  "creat" letra a letra, com peso: 46 px abaixo, escala 0,86, opacidade 0 -> back.out(1.15) em 0,22 s,
//              intervalo 0,09 s. Sem máscara cortando a base (a letra sobe inteira).
//   0,98       a BATIDA: o ponto vermelho nasce de 0 a 1,25 e assenta em 1,0 (5 quadros), clarão vermelho de 2 quadros
//              (bloom 40 px), a marca pulsa 1,00 -> 1,035 -> 1,00 em 4 quadros e treme 6 px em 3 quadros
//   1,05–1,65  "MTT" ESCRITO: máscara que percorre as guias g-0..g-4 na ordem (traço data-largura x 1,25), tempo
//              proporcional ao comprimento, microparada entre traços, brilho na ponta da caneta. Acabou o traço, a
//              parte volta a ser o vetor puro (sem máscara): 100% igual ao arquivo.
//   1,60–1,99  "STUDIO": cada letra chega de 40 px à direita, opacidade 0 -> 1, power2.out (cúbica) em 0,16 s,
//              intervalo 0,045 s: o espaçamento "fecha" no lugar
//   1,65       bloom vermelho menor (60%) quando a última barra do T termina; 1,72 feixe de luz pela marca inteira
//   1,75       CTA linha 1 sobe 24 px com fade em 8 quadros (cúbica); linha 2 três quadros depois; apoio 0,2 s depois
//              da linha 1 (5 quadros). Cartão completo em ~2,07 s: >= 2,2 s parado e legível numa janela de 4,3 s.
//   1,25–fim   a marca respira 1,00 <-> 1,02 (nunca parada); sombra suave do "creat" com as medidas da arte oficial
// props:
//   cta: ["TEM RECEIO DE *CÂMERA?*", "SIGA @creat.mtt"]   (até 2 linhas; *palavra* em âmbar; "." final vermelho;
//        palavra que começa com @ mantém a caixa original)
//   apoio: "Com você na tela ou sem aparecer, a gente comunica."   (36 px, #EDE6DE a 92%, 2 linhas equilibradas)
//   logo: "assets/marca/logo_creatMTT_studio_claro.svg"   larguraLogo: 800 (largura da TINTA em px)
//   y_logo: 0.40 (centro da marca, fração da altura)   y: 0.57 (centro do CTA)   larguraCta: 720
// Logo sem a estrutura oficial (outro SVG ou PNG): sobe inteira, dá a batida e respira (o QA do motor reprova PNG).
// Janela menor que 4,3 s: a coreografia encolhe na mesma proporção.
import { lerMarca, svgDaMarca, mascaraDaMarca, pontoNaGuia, MARCA_CLARA } from "../marca.js";

const VERM = "255,26,26";

export default async function fecho_logo(ctx, c) {
  await document.fonts.ready;   // as métricas do CTA e do apoio dependem das fontes carregadas
  const { el, tl, W, H, palavras, ajustar, ZONA, gsap, clamp } = ctx;
  const p = c.props;
  const t0 = c.de;
  const fps = ctx.fps ?? 30, Q = 1 / fps;
  const dur = Math.max(2.8, c.ate - c.de);
  const k = Math.min(1, dur / 4.3);
  const T = (s) => t0 + s * k;
  const ez = (n) => gsap.parseEase(n);

  // ---------- 1. véu: escurece até o fim antes da 1ª letra; vinheta vermelho-escura nas bordas ----------
  const veu = el("div", "mk-fecho-veu", c.el, {
    position: "absolute", inset: "0",
    background: "radial-gradient(90% 62% at 50% 41%, rgba(7,3,4,0.99) 0%, rgba(9,3,4,0.988) 46%, rgba(34,6,8,0.98) 78%, rgba(66,9,11,0.975) 100%)",
  });
  tl.fromTo(veu, { opacity: 0 }, { opacity: 1, duration: T(0.24) - t0, ease: "power2.out" }, t0);

  // ---------- 2. a marca ----------
  const src = p.logo ?? MARCA_CLARA;
  const ehSvg = /\.svg(?:[?#]|$)/i.test(src) || /^data:image\/svg/i.test(src);
  const mk = ehSvg ? await lerMarca(src) : null;
  const oficial = !!mk?.oficial;
  const larguraUtil = W - ZONA.esquerda - ZONA.direita - 40;   // folga para o pulso (1,035) e o tremor (6 px)
  const larg = Math.min(p.larguraLogo ?? 800, larguraUtil);
  const cy = H * (p.y_logo ?? 0.40);
  const caixa = el("div", "mk-fecho-logo", c.el, { position: "absolute", left: "0px", top: "0px", transformOrigin: "50% 50%", background: "none" });
  caixa.dataset.fonte = oficial ? "svg-oficial" : ehSvg ? "svg" : "raster";

  let alt, s = 1, partes = null, pontoPx = null, imgGenerica = null;
  if (oficial) {
    s = larg / mk.caixa.w;
    alt = mk.caixa.h * s;
    const g = mk.grupos;
    partes = {
      creat: svgDaMarca(mk, g.creat, larg),
      ponto: svgDaMarca(mk, g.ponto, larg),
      mtt: svgDaMarca(mk, g.mtt, larg),
      studio: svgDaMarca(mk, g.studio, larg),
    };
    const bbP = g.ponto[0]?.bb ?? { x: mk.caixa.x + mk.caixa.w * 0.6, y: mk.caixa.y + mk.caixa.h * 0.6, w: 1, h: 1 };
    pontoPx = { x: (bbP.x + bbP.w / 2 - mk.caixa.x) * s, y: (bbP.y + bbP.h / 2 - mk.caixa.y) * s, vx: bbP.x + bbP.w / 2, vy: bbP.y + bbP.h / 2 };
  } else {
    imgGenerica = new Image(); imgGenerica.src = src; await imgGenerica.decode();
    alt = (larg * imgGenerica.naturalHeight) / imgGenerica.naturalWidth;
    Object.assign(imgGenerica.style, { position: "absolute", left: "0px", top: "0px", width: larg + "px", height: alt + "px", display: "block" });
  }
  Object.assign(caixa.style, { left: (W / 2 - larg / 2).toFixed(2) + "px", top: (cy - alt / 2).toFixed(2) + "px", width: larg + "px", height: alt + "px" });

  // halo do feixe (atrás da tinta: a luz aparece em volta das letras brancas), clarão da batida e ponta da caneta
  const halo = el("div", "", caixa, { position: "absolute", left: "0px", top: (-alt * 0.35) + "px", width: "220px", height: (alt * 1.7) + "px", marginLeft: "-110px",
    background: "radial-gradient(closest-side, rgba(255,240,228,0.30), rgba(255,200,180,0.10) 55%, rgba(255,200,180,0) 100%)", opacity: "0", pointerEvents: "none" });
  const clarao = el("div", "", caixa, { position: "absolute", left: (pontoPx?.x ?? larg * 0.6) + "px", top: (pontoPx?.y ?? alt * 0.6) + "px", width: "240px", height: "240px",
    marginLeft: "-120px", marginTop: "-120px", background: `radial-gradient(circle, rgba(255,120,100,0.85) 0%, rgba(${VERM},0.45) 30%, rgba(${VERM},0) 70%)`, opacity: "0", pointerEvents: "none" });

  const camadas = oficial ? [partes.creat.svg, partes.mtt.svg, partes.ponto.svg, partes.studio.svg] : [imgGenerica];
  for (const cv of camadas) caixa.appendChild(cv);
  const ponta = el("div", "", caixa, { position: "absolute", left: "0px", top: "0px", width: "34px", height: "34px", marginLeft: "-17px", marginTop: "-17px",
    background: `radial-gradient(circle, rgba(255,255,255,1) 0%, rgba(255,226,214,0.9) 16%, rgba(255,80,60,0.55) 38%, rgba(${VERM},0.16) 60%, rgba(${VERM},0) 74%)`,
    opacity: "0", pointerEvents: "none" });
  const mascara = oficial ? mascaraDaMarca(mk) : imgGenerica.src;
  const feixe = el("div", "", caixa, { position: "absolute", left: "0px", top: "0px", width: larg + "px", height: alt + "px", opacity: "0", pointerEvents: "none",
    maskImage: `url("${mascara}")`, WebkitMaskImage: `url("${mascara}")`, maskSize: "100% 100%", WebkitMaskSize: "100% 100%", maskRepeat: "no-repeat", WebkitMaskRepeat: "no-repeat" });

  // ---------- 3. "MTT" escrito: máscara SVG que percorre as guias ----------
  const E0 = T(1.05), E1 = T(1.65);
  let escrita = null;
  if (oficial) {
    const NS = "http://www.w3.org/2000/svg";
    const sv = partes.mtt.svg;
    const defs = document.createElementNS(NS, "defs");
    sv.insertBefore(defs, sv.firstChild);
    const idBase = `mkfl-${String(c.id).replace(/[^\w-]/g, "")}`;
    const vbx = mk.vb;
    const novaMascara = (sufixo) => {
      const m = document.createElementNS(NS, "mask");
      m.setAttribute("id", `${idBase}-${sufixo}`);
      m.setAttribute("maskUnits", "userSpaceOnUse");
      m.setAttribute("x", vbx[0] - 200); m.setAttribute("y", vbx[1] - 200); m.setAttribute("width", vbx[2] + 400); m.setAttribute("height", vbx[3] + 400);
      defs.appendChild(m);
      return m;
    };
    // qual guia escreve qual path: g-0 = M (m-1); g-1..g-4 = os dois T (m-2). Sem os ids esperados: tudo numa máscara só.
    const pathsM = Object.values(partes.mtt.paths);
    const donoDe = (gu) => (gu.id === "g-0" ? partes.mtt.paths["m-1"] : partes.mtt.paths["m-2"]) ?? null;
    const mascs = new Map();
    const tracos = mk.guias.map((gu) => {
      const alvo = donoDe(gu);
      const chave = alvo ? alvo.dataset.id : "todos";
      if (!mascs.has(chave)) mascs.set(chave, { m: novaMascara(chave), alvos: alvo ? [alvo] : pathsM, guias: [] });
      const reg = mascs.get(chave);
      const q = document.createElementNS(NS, "path");
      q.setAttribute("d", gu.d); q.setAttribute("fill", "none"); q.setAttribute("stroke", "#fff");
      q.setAttribute("stroke-width", String(gu.largura * 1.25)); q.setAttribute("stroke-linecap", "round"); q.setAttribute("stroke-linejoin", "round");
      q.setAttribute("stroke-dasharray", `${gu.L} ${gu.L * 2 + 10}`);
      reg.m.appendChild(q);
      const tr = { gu, q, reg };
      reg.guias.push(tr);
      return tr;
    });
    for (const [chave, reg] of mascs) for (const a of reg.alvos) a.setAttribute("mask", `url(#${reg.m.id})`);
    // tempo proporcional ao comprimento; microparada (caneta levanta) entre traços
    const PAUSA = 0.03 * k;
    const total = tracos.reduce((u, tr) => u + tr.gu.L, 0);
    const util = (E1 - E0) - PAUSA * (tracos.length - 1);
    let tt = E0;
    for (const tr of tracos) { tr.a = tt; tr.b = tt + (util * tr.gu.L) / total; tt = tr.b + PAUSA; }
    for (const reg of mascs.values()) reg.fim = Math.max(...reg.guias.map((tr) => tr.b));
    escrita = { tracos, mascs };
  }

  // ---------- 4. CTA e apoio (sem máscara: nada corta texto no meio) ----------
  const linhas = (p.cta ?? ["TEM RECEIO DE *CÂMERA?*", "SIGA @creat.mtt"]).slice(0, 2);
  const yCta = Math.round(H * (p.y ?? 0.57));
  const largCta = Math.min(p.larguraCta ?? 720, W - ZONA.esquerda - ZONA.direita - 60);
  const limpa = (l) => l.replace(/\*/g, "").split(/\s+/).map((w) => (/^@/.test(w) ? w : w.toUpperCase())).join(" ");
  const tam = Math.min(96, ...linhas.map((l) => ajustar(limpa(l), "Anton", largCta, 96, 56)));
  const bloco = el("div", "mk-fecho-cta", c.el, { position: "absolute", left: "50%", top: yCta + "px", transform: "translate(-50%,-50%)", textAlign: "center" });
  const linhaEls = linhas.map((l, i) => {
    const ln = el("div", "mk-display mk-sombra", bloco, { fontSize: tam + "px", lineHeight: "1.08", marginTop: i ? Math.round(tam * 0.04) + "px" : "0px" });
    palavras(l).forEach((w, j, arr) => {
      const sp = el("span", "mk-palavra" + (w.destaque ? " mk-destaque" : ""), ln);
      sp.textContent = w.t;
      if (/^@/.test(w.t)) sp.style.textTransform = "none";
      if (w.ponto) { const pt = el("span", "mk-ponto", sp); pt.textContent = "."; }
      if (j < arr.length - 1) ln.appendChild(document.createTextNode(" "));
    });
    return ln;
  });
  const fimCta = yCta + bloco.offsetHeight / 2;
  let apoio = null, fimApoio = fimCta;
  if (p.apoio) {
    const PX = 36, LH = Math.round(36 * 1.24);
    apoio = el("div", "mk-fecho-apoio", c.el, {
      position: "absolute", left: Math.round(W / 2 - largCta / 2) + "px", width: largCta + "px", top: Math.round(fimCta + 30) + "px",
      textAlign: "center", textWrap: "balance", whiteSpace: "pre-line", font: `600 ${PX}px/${LH}px 'Inter', sans-serif`, letterSpacing: "0.005em",
      color: "rgba(237,230,222,0.92)", textShadow: "0 2px 10px rgba(0,0,0,0.6)",
    });
    apoio.textContent = p.apoio;
    fimApoio = fimCta + 30 + apoio.offsetHeight;
  }
  // almofada escura local atrás do texto (cobertura ~0,997 ali: nada do plano aparece como fantasma atrás do CTA)
  const almTopo = yCta - bloco.offsetHeight / 2 - 120, almFim = fimApoio + 300;   // cobre também a faixa da legenda queimada do plano
  const almofada = el("div", "", c.el, {
    position: "absolute", left: "0px", width: W + "px", top: Math.round(almTopo) + "px", height: Math.round(almFim - almTopo) + "px",
    background: "radial-gradient(60% 50% at 50% 50%, rgba(5,2,3,0.8) 0%, rgba(5,2,3,0.8) 55%, rgba(5,2,3,0) 100%)",
  });
  c.el.insertBefore(almofada, caixa);
  const C1 = T(1.75), C2 = C1 + 3 * Q, CA = C1 + 0.15 * k;
  const DC = 8 * Q;
  tl.fromTo(almofada, { opacity: 0 }, { opacity: 1, duration: DC, ease: "power2.out" }, C1);
  linhaEls.forEach((ln, i) => {
    tl.fromTo(ln, { y: 24, opacity: 0 }, { y: 0, opacity: 1, duration: DC, ease: "power2.out" }, i ? C2 : C1);   // power2 = cúbica
  });
  if (apoio) tl.fromTo(apoio, { y: 14, opacity: 0 }, { y: 0, opacity: 1, duration: 5 * Q, ease: "power3.out" }, CA);

  // ---------- 5. tudo o que é função pura de t ----------
  const L0 = T(0.24), PASSO = 0.09 * k, DL = 0.22 * k;
  const chegaLetra = ez("back.out(1.15)"), suave = ez("power2.out");
  const B = T(0.98);                                         // a batida (ponto)
  const S0 = T(1.60), SP = 0.045 * k, SD = 0.16 * k;         // STUDIO
  const F0 = T(1.72), FD = 0.5 * k, feixeE = ez("power2.inOut");
  const R0 = T(1.25), RP = 2.0;                              // respiro: escala exatamente 1 em R0 + n·RP
  const pincel = ez("sine.inOut");
  const sombraCreat = oficial ? `drop-shadow(0 ${(37.3 * s).toFixed(2)}px ${(2 * 23.4 * s).toFixed(2)}px rgba(0,0,0,0.078))` : "none";
  const tremor = [[5, -3], [-3, 2], [1.5, -1]];
  // letras (creat e STUDIO): transform em unidades do viewBox, origem na base (creat) ou no centro (STUDIO)
  const letrasC = oficial ? mk.grupos.creat.map((f, i) => ({ el: partes.creat.paths[f.id], ox: f.bb.x + f.bb.w / 2, oy: f.bb.y + f.bb.h, em: L0 + i * PASSO })) : [];
  const letrasS = oficial ? mk.grupos.studio.map((f, i) => ({ el: partes.studio.paths[f.id], em: S0 + i * SP })) : [];
  const pontoEl = oficial ? Object.values(partes.ponto.paths) : [];

  ctx.aCada((t) => {
    // "creat": sobe com peso (46 px, 0,86 -> 1, back.out 1.15), opacidade rápida
    if (oficial) {
      for (const L of letrasC) {
        const u = clamp((t - L.em) / DL);
        const e = chegaLetra(u);
        const dy = (46 * (1 - e)) / s, sc = 0.86 + 0.14 * e;
        L.el.setAttribute("opacity", clamp((t - L.em) / (0.09 * k)).toFixed(3));
        L.el.setAttribute("transform", u >= 1 ? "" : `translate(${L.ox.toFixed(2)} ${(L.oy + dy).toFixed(2)}) scale(${sc.toFixed(4)}) translate(${(-L.ox).toFixed(2)} ${(-L.oy).toFixed(2)})`);
      }
      partes.creat.svg.style.filter = t >= L0 + 4 * PASSO + DL ? sombraCreat : "none";
    } else {
      const u = clamp((t - L0) / (0.4 * k));
      imgGenerica.style.opacity = clamp((t - L0) / (0.12 * k)).toFixed(3);
      imgGenerica.style.transform = `translateY(${(46 * (1 - chegaLetra(u))).toFixed(2)}px)`;
    }

    // a batida: ponto 0 -> 1,25 (2,5 quadros, saída rápida) -> 1,0 (2,5 quadros)
    let escP = 0;
    if (t >= B) {
      const a = (t - B) / (2.5 * Q);
      escP = a < 1 ? 1.25 * suave(a) : 1.25 - 0.25 * ez("power2.inOut")(clamp((t - B - 2.5 * Q) / (2.5 * Q)));
    }
    for (const q of pontoEl) {
      q.setAttribute("transform", escP === 1 ? "" : `translate(${pontoPx.vx} ${pontoPx.vy}) scale(${escP.toFixed(4)}) translate(${-pontoPx.vx} ${-pontoPx.vy})`);
      q.setAttribute("opacity", escP > 0 ? "1" : "0");
    }
    // clarão: 2 quadros cheios a partir do pico do ponto, depois some em 0,2 s
    const P = B + 2 * Q;
    const cl = t < P - Q ? 0 : t < P + 2 * Q ? 1 : 1 - suave(clamp((t - P - 2 * Q) / 0.2));
    clarao.style.opacity = (0.9 * cl).toFixed(3);
    clarao.style.transform = `scale(${(0.7 + 0.5 * clamp((t - (P - Q)) / (4 * Q))).toFixed(3)})`;
    if (oficial) partes.ponto.svg.style.filter = cl > 0.01 ? `drop-shadow(0 0 ${(40 * cl).toFixed(1)}px rgba(${VERM},${cl.toFixed(3)}))` : "none";

    // "MTT" escrito
    let pontaOp = 0, px = 0, py = 0;
    if (escrita) {
      for (const tr of escrita.tracos) {
        const q = clamp((t - tr.a) / (tr.b - tr.a));
        if (q <= 0) tr.q.setAttribute("display", "none");
        else {
          tr.q.removeAttribute("display");
          tr.q.setAttribute("stroke-dashoffset", (tr.gu.L * (1 - pincel(q))).toFixed(2));
        }
        if (t >= tr.a && t < tr.b + 0.02 * k) {
          const pt = pontoNaGuia(tr.gu, pincel(q));
          px = (pt.x - mk.caixa.x) * s; py = (pt.y - mk.caixa.y) * s;
          pontaOp = Math.min(clamp((t - tr.a) / 0.02), 1 - clamp((t - tr.b) / (0.02 * k)));
        }
      }
      for (const reg of escrita.mascs.values()) {
        const pronto = t >= reg.fim;
        const vazio = t < Math.min(...reg.guias.map((tr) => tr.a));
        for (const a of reg.alvos) {
          if (pronto) a.removeAttribute("mask"); else a.setAttribute("mask", `url(#${reg.m.id})`);
          a.setAttribute("opacity", vazio ? "0" : "1");
        }
      }
    }
    ponta.style.opacity = pontaOp.toFixed(3);
    ponta.style.transform = `translate(${px.toFixed(1)}px, ${py.toFixed(1)}px)`;

    // bloom do MTT pronto (60% do clarão) que assenta num brilho de repouso leve
    if (oficial) {
      let gA = 0, gR = 0;
      if (t >= E1 - Q) {
        const d = t - (E1 - Q);
        const pico = d < 2 * Q ? 1 : 1 - suave(clamp((d - 2 * Q) / 0.3));
        gA = 0.6 * pico + 0.16 * (1 - pico); gR = 24 * pico + 10 * (1 - pico);
        if (t >= R0) gA *= 0.9 + 0.1 * Math.sin(((t - R0) / RP) * Math.PI * 2);
      }
      partes.mtt.svg.style.filter = gA > 0.01 ? `drop-shadow(0 0 ${gR.toFixed(1)}px rgba(${VERM},${gA.toFixed(3)}))` : "none";
    }

    // STUDIO: de 40 px à direita, opacidade 0 -> 1 (cúbica, 0,16 s): o espaçamento fecha no lugar
    for (const L of letrasS) {
      const u = suave(clamp((t - L.em) / SD));
      L.el.setAttribute("opacity", u.toFixed(3));
      L.el.setAttribute("transform", u >= 1 ? "" : `translate(${((40 * (1 - u)) / s).toFixed(2)} 0)`);
    }

    // marca inteira: pulso da batida (1 -> 1,035 -> 1 em 4 quadros), tremor de 6 px em 3 quadros, respiro 1 <-> 1,02
    let esc = 1, tx = 0, ty = 0;
    const dp = (t - P) / (4 * Q);
    if (dp >= 0 && dp < 1) esc = 1 + 0.035 * Math.sin(dp * Math.PI);
    const iq = Math.floor((t - P) / Q + 1e-6);
    if (iq >= 0 && iq < tremor.length) [tx, ty] = tremor[iq];
    if (t >= R0) esc *= 1 + 0.01 * (1 - Math.cos(((t - R0) / RP) * Math.PI * 2));
    caixa.style.transform = `translate(${tx}px, ${ty}px) scale(${esc.toFixed(5)})`;

    // feixe de luz: faixa clara pela máscara da própria marca + halo atrás (lê sobre o "creat" branco)
    const fe = clamp((t - F0) / FD);
    if (fe > 0 && fe < 1) {
      const xf = -140 + (larg + 280) * feixeE(fe);
      feixe.style.opacity = "1";
      feixe.style.background = `linear-gradient(105deg, rgba(255,255,255,0) ${(xf - 120).toFixed(0)}px, rgba(255,236,226,0.5) ${(xf - 30).toFixed(0)}px, rgba(255,255,255,0.95) ${xf.toFixed(0)}px, rgba(255,236,226,0.5) ${(xf + 30).toFixed(0)}px, rgba(255,255,255,0) ${(xf + 120).toFixed(0)}px)`;
      halo.style.opacity = "0";   // 02/12: o halo atrás do feixe lia como mancha de fumaça fora da tinta (juiz de arte): fica só o brilho mascarado pela marca
      halo.style.transform = `translateX(${xf.toFixed(1)}px)`;
    } else { feixe.style.opacity = "0"; halo.style.opacity = "0"; }
  });

  // ---------- 6. sons e QA ----------
  ctx.cue(B, "impacto", -2);         // a batida do ponto
  ctx.cue(E0, "risco", -6);          // a caneta começa a escrever o MTT
  ctx.cue(C1, "cta", -8);            // o CTA sobe

  const completo = Math.max(C2 + DC, apoio ? CA + 5 * Q : 0);
  ctx.exigir({ tipo: "cta", alvo: `[data-id="${c.id}"] .mk-palavra`, de: C1, ate: c.ate, minimo: Math.min(2, Math.max(0.5, c.ate - completo - 0.05)) });
  ctx.exigir({ tipo: "parado", alvo: `[data-id="${c.id}"] .mk-display, [data-id="${c.id}"] .mk-fecho-apoio`, de: completo, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-fecho-logo, [data-id="${c.id}"] .mk-display, [data-id="${c.id}"] .mk-fecho-apoio`, de: t0, ate: c.ate });
}
