// FECHO_LOGO: a vinheta de assinatura da creat.MTT com a marca OFICIAL (creat.MTT STUDIO), refeita em 02/12/2026.
// REGRA DO DONO (02/12/2026): logo em vídeo entra SEMPRE animada, a partir do VETOR, rasterizada no tamanho final ou
// maior, com fundo transparente (nunca dentro de selo, caixa, pílula ou quadrado de cor; nunca PNG ampliado; nunca parada).
// A marca é lida do SVG oficial (kit/marca.js): cada parte é o PRÓPRIO path em SVG em linha, nítido em qualquer escala.
// Coreografia (segundos a partir do início do cartão; janela padrão 4,3 s; tudo é função pura de t):
//   0,00–0,24  o plano some de vez: fundo LISO #0A0506 com um vermelho #3A0508 só da borda de baixo e grão de 2% (sem
//              degrau de compressão no preto); nada do plano anterior aparece por baixo (juiz de arte, 02/12)
//   0,24–0,84  "creat" letra a letra, com peso: 3 quadros por letra; cada uma sobe de 40 px (cúbica forte), passa 4 px
//              do ponto e volta em 2 quadros; opacidade 0 -> 1 em 2 quadros (sem fase cinza); um tique seco por letra
//   0,98       a BATIDA (carimbo): o ponto vermelho 0 -> 1,35 (3 quadros) -> 1,0 (3 quadros, assenta elástico), um anel
//              fino #E10600 abre de 1x a 3x o diâmetro e some em 8 quadros, a marca pulsa 1,00 -> 1,035 -> 1,00 e o
//              "creat" afunda 6 px no golpe e volta em 2 quadros; o som do impacto cai no quadro do pico
//   1,05–1,65  "MTT" ESCRITO: máscara que percorre as guias g-0..g-4 na ordem (traço data-largura x 1,25), tempo
//              proporcional ao comprimento, microparada entre traços, brilho na ponta da caneta. Acabou o traço, a
//              parte volta a ser o vetor puro (sem máscara): 100% igual ao arquivo.
//   1,60–1,99  "STUDIO": cada letra chega de 40 px à direita, opacidade 0 -> 1, power2.out (cúbica) em 0,16 s,
//              intervalo 0,045 s: o espaçamento "fecha" no lugar
//   1,65       bloom vermelho menor (60%) quando a última barra do T termina (o feixe de luz saiu em 02/12: branco
//              sobre letra branca não aparecia)
//   1,55       CTA linha 1 sobe 24 px com fade em 8 quadros (cúbica); linha 2 três quadros depois; apoio 0,15 s depois
//              da linha 1. Cartão completo em ~1,85 s: numa janela de 4,8 s ficam ~2,9 s parados e legíveis.
//   1,25–fim   a marca respira 1,00 <-> 1,02 (nunca parada); sombra suave do "creat" com as medidas da arte oficial
// props:
//   cta: ["TEM RECEIO DE *CÂMERA?*", "SIGA @creat.mtt"]   (até 2 linhas; *palavra* em branco sublinhada de vermelho
//        #E10600 (a marca é branco + vermelho; o âmbar fica só nas legendas do corpo); destaque: "ambar" volta ao âmbar;
//        palavra que começa com @ mantém a caixa original)
//   apoio: "Com você na tela ou sem aparecer, a gente comunica."   (36 px, #EDE6DE a 92%, 2 linhas equilibradas)
//   logo: "assets/marca/logo_creatMTT_studio_claro.svg"   larguraLogo: 800 (largura da TINTA em px)
//   y_logo: 0.40 (centro da marca, fração da altura)   y: 0.57 (centro do CTA)   larguraCta: 720
// Logo sem a estrutura oficial (outro SVG ou PNG): sobe inteira, dá a batida e respira (o QA do motor reprova PNG).
// Janela menor que 4,3 s: a coreografia encolhe na mesma proporção.
// 16/12 (fechamento da onda 5, achado do revisor): o fecho das linguagens tem de 1,5 a 2,0 s. Antes a coreografia nunca
// encolhia abaixo de 2,8 s (Math.max(2.8, ...)) e o CTA só ficava completo em ~1,38 s: num fecho de 1,5 s o convite ficava
// parado ~0,12 s. Agora encolhe até 1,4 s e, em janela curta (< 2,8 s), o CTA sobe a 30% da janela: completo em ~0,8 s num
// fecho de 1,5 s (~0,7 s parado e legível) e em ~1,0 s num de 2,0 s. Janelas de 2,8 s ou mais: tudo igual a antes.
import { lerMarca, svgDaMarca, pontoNaGuia, MARCA_CLARA } from "../marca.js";

const VERM = "255,26,26";
const ANEL = "#E10600";

export default async function fecho_logo(ctx, c) {
  await document.fonts.ready;   // as métricas do CTA e do apoio dependem das fontes carregadas
  const { el, tl, W, H, palavras, ajustar, ZONA, gsap, clamp } = ctx;
  const p = c.props;
  const t0 = c.de;
  const fps = ctx.fps ?? 30, Q = 1 / fps;
  const curto = c.ate - c.de < 2.8;
  const dur = Math.max(1.4, c.ate - c.de);
  const k = Math.min(1, dur / 4.3);
  const T = (s) => t0 + s * k;
  const ez = (n) => gsap.parseEase(n);

  // ---------- 1. véu: fundo liso e opaco (nada do plano anterior por baixo), vermelho só da borda de baixo, grão 2% ----------
  const veu = el("div", "mk-fecho-veu", c.el, {
    position: "absolute", inset: "0",
    background: "radial-gradient(150% 50% at 50% 100%, rgb(120,14,20) 0%, rgb(10,5,6) 100%)",   // o chão vermelho segura o quadro: não vira "tela preta" (QA quadros_pretos) antes da 1ª letra
  });
  el("div", "", veu, {
    position: "absolute", inset: "0", opacity: "0.02", pointerEvents: "none",
    backgroundImage: `url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='256' height='256'><filter id='g'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/></filter><rect width='256' height='256' filter='url(%23g)'/></svg>")`,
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
    pontoPx = { x: (bbP.x + bbP.w / 2 - mk.caixa.x) * s, y: (bbP.y + bbP.h / 2 - mk.caixa.y) * s, vx: bbP.x + bbP.w / 2, vy: bbP.y + bbP.h / 2, d: Math.max(bbP.w, bbP.h) * s };
  } else {
    imgGenerica = new Image(); imgGenerica.src = src; await imgGenerica.decode();
    alt = (larg * imgGenerica.naturalHeight) / imgGenerica.naturalWidth;
    Object.assign(imgGenerica.style, { position: "absolute", left: "0px", top: "0px", width: larg + "px", height: alt + "px", display: "block" });
  }
  Object.assign(caixa.style, { left: (W / 2 - larg / 2).toFixed(2) + "px", top: (cy - alt / 2).toFixed(2) + "px", width: larg + "px", height: alt + "px" });

  // anel da batida: fino, vermelho da marca, abre de 1x a 3x o diâmetro do ponto e some (02/12: a mancha borrada lia barata)
  const dPonto = Math.max(14, pontoPx?.d ?? 24);
  const anel = el("div", "", caixa, { position: "absolute", left: (pontoPx?.x ?? larg * 0.6) + "px", top: (pontoPx?.y ?? alt * 0.6) + "px",
    width: dPonto + "px", height: dPonto + "px", marginLeft: (-dPonto / 2) + "px", marginTop: (-dPonto / 2) + "px", boxSizing: "border-box",
    border: `3px solid ${ANEL}`, borderRadius: "50%", opacity: "0", pointerEvents: "none" });

  const camadas = oficial ? [partes.creat.svg, partes.mtt.svg, partes.ponto.svg, partes.studio.svg] : [imgGenerica];
  for (const cv of camadas) caixa.appendChild(cv);
  const ponta = el("div", "", caixa, { position: "absolute", left: "0px", top: "0px", width: "34px", height: "34px", marginLeft: "-17px", marginTop: "-17px",
    background: `radial-gradient(circle, rgba(255,255,255,1) 0%, rgba(255,226,214,0.9) 16%, rgba(255,80,60,0.55) 38%, rgba(${VERM},0.16) 60%, rgba(${VERM},0) 74%)`,
    opacity: "0", pointerEvents: "none" });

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
      if (w.destaque && (p.destaque ?? "sublinhado") === "sublinhado") Object.assign(sp.style, {
        color: "#FFFFFF", textDecorationLine: "underline", textDecorationColor: ANEL, textDecorationThickness: "6px", textUnderlineOffset: Math.round(tam * 0.1) + "px",
      });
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
  const C1 = curto ? t0 + 0.3 * dur : T(1.55), C2 = C1 + 3 * Q, CA = C1 + 0.15 * k;
  const DC = 8 * Q;
  tl.fromTo(almofada, { opacity: 0 }, { opacity: 1, duration: DC, ease: "power2.out" }, C1);
  linhaEls.forEach((ln, i) => {
    tl.fromTo(ln, { y: 24, opacity: 0 }, { y: 0, opacity: 1, duration: DC, ease: "power2.out" }, i ? C2 : C1);   // power2 = cúbica
  });
  if (apoio) tl.fromTo(apoio, { y: 14, opacity: 0 }, { y: 0, opacity: 1, duration: 5 * Q, ease: "power3.out" }, CA);

  // ---------- 5. tudo o que é função pura de t ----------
  const L0 = T(0.24), PASSO = 3 * Q * k, D1 = 4 * Q * k, D2 = 2 * Q * k, DL = D1 + D2;
  const forte = ez("power3.out"), volta = ez("power2.inOut"), chegaLetra = ez("back.out(1.15)"), suave = ez("power2.out");
  const B = T(0.98);                                         // a batida (ponto)
  const S0 = T(1.60), SP = 0.045 * k, SD = 0.16 * k;         // STUDIO
  const R0 = T(1.25), RP = 2.0;                              // respiro: escala exatamente 1 em R0 + n·RP
  const pincel = ez("sine.inOut");
  const sombraCreat = oficial ? `drop-shadow(0 ${(37.3 * s).toFixed(2)}px ${(2 * 23.4 * s).toFixed(2)}px rgba(0,0,0,0.078))` : "none";
  const tremor = [[0, 6], [0, 3]];                          // o "creat" afunda no golpe e volta em 2 quadros
  // letras (creat e STUDIO): transform em unidades do viewBox, origem na base (creat) ou no centro (STUDIO)
  const letrasC = oficial ? mk.grupos.creat.map((f, i) => ({ el: partes.creat.paths[f.id], ox: f.bb.x + f.bb.w / 2, oy: f.bb.y + f.bb.h, em: L0 + i * PASSO })) : [];
  const letrasS = oficial ? mk.grupos.studio.map((f, i) => ({ el: partes.studio.paths[f.id], em: S0 + i * SP })) : [];
  const pontoEl = oficial ? Object.values(partes.ponto.paths) : [];

  ctx.aCada((t) => {
    // "creat": cada letra sobe 40 px com cúbica forte, passa 4 px do ponto e volta em 2 quadros; opacidade em 2 quadros
    if (oficial) {
      for (const L of letrasC) {
        const a = t - L.em;
        const u1 = clamp(a / D1), e1 = forte(u1);
        const ypx = a < D1 ? 40 - 44 * e1 : -4 + 4 * volta(clamp((a - D1) / D2));
        const sc = 0.9 + 0.1 * e1;
        L.el.setAttribute("opacity", clamp(a / (2 * Q)).toFixed(3));
        L.el.setAttribute("transform", a >= DL ? "" : `translate(${L.ox.toFixed(2)} ${(L.oy + ypx / s).toFixed(2)}) scale(${sc.toFixed(4)}) translate(${(-L.ox).toFixed(2)} ${(-L.oy).toFixed(2)})`);
      }
      partes.creat.svg.style.filter = t >= L0 + 4 * PASSO + DL ? sombraCreat : "none";
    } else {
      const u = clamp((t - L0) / (0.4 * k));
      imgGenerica.style.opacity = clamp((t - L0) / (0.12 * k)).toFixed(3);
      imgGenerica.style.transform = `translateY(${(46 * (1 - chegaLetra(u))).toFixed(2)}px)`;
    }

    // a batida: ponto 0 -> 1,35 (3 quadros, saída rápida) -> 1,0 (3 quadros, assenta elástico curto)
    let escP = 0;
    if (t >= B) {
      const a = (t - B) / (3 * Q);
      escP = a < 1 ? 1.35 * forte(a) : 1.35 - 0.35 * ez("back.out(2.2)")(clamp((t - B - 3 * Q) / (3 * Q)));
    }
    for (const q of pontoEl) {
      q.setAttribute("transform", escP === 1 ? "" : `translate(${pontoPx.vx} ${pontoPx.vy}) scale(${escP.toFixed(4)}) translate(${-pontoPx.vx} ${-pontoPx.vy})`);
      q.setAttribute("opacity", escP > 0 ? "1" : "0");
    }
    // anel: nasce no pico do ponto, abre 1x -> 3x e some em 8 quadros (0,8 -> 0)
    const P = B + 3 * Q;
    const ua = (t - P) / (8 * Q);
    if (ua >= 0 && ua < 1) {
      anel.style.opacity = (0.8 * (1 - ua)).toFixed(3);
      anel.style.transform = `scale(${(1 + 2 * forte(ua)).toFixed(3)})`;
    } else anel.style.opacity = "0";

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

  });

  // ---------- 6. sons e QA ----------
  if (oficial) letrasC.forEach((L) => ctx.cue(L.em, "tique", -16));   // um tique seco por letra do "creat"
  ctx.cue(B + 3 * Q, "impacto", -2); // a batida, no quadro do pico do ponto
  ctx.cue(E0, "risco", -6);          // a caneta começa a escrever o MTT
  ctx.cue(C1, "cta", -8);            // o CTA sobe

  const completo = Math.max(C2 + DC, apoio ? CA + 5 * Q : 0);
  ctx.exigir({ tipo: "cta", alvo: `[data-id="${c.id}"] .mk-palavra`, de: C1, ate: c.ate, minimo: Math.min(2, Math.max(0.5, c.ate - completo - 0.05)) });
  ctx.exigir({ tipo: "parado", alvo: `[data-id="${c.id}"] .mk-display, [data-id="${c.id}"] .mk-fecho-apoio`, de: completo, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-fecho-logo, [data-id="${c.id}"] .mk-display, [data-id="${c.id}"] .mk-fecho-apoio`, de: t0, ate: c.ate });
}
