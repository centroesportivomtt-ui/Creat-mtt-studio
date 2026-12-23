// FECHO: cartão final com logo e CTA. Pousa em ~1,2 s e fica parado (CTA legível por no mínimo 2 s).
// props:
//   cta: ["MANDA NO", "*DIRECT*."]   (linhas; *palavra* em âmbar; "." vermelho)
//   apoio: "conta o que você quer vender"   (linha pequena embaixo do CTA)
//   logo: "assets/marca/logo_creatMTT_studio_claro.svg" (marca OFICIAL, vetor)  larguraLogo: 620
//   icone: true (aviãozinho do direct desenhado em traço)   aba: false (monograma "c." em quadrado vermelho no canto: só se
//     pedido; regra do dono de 02/12/2026: a marca não entra em quadrado de cor)
//   y: centro do bloco do CTA em fração da altura (0.5)
//   logo_cliente: logo do cliente em alta (chave do armazenamento). Quando existe, ELA é a protagonista no topo
//     (altura alturaCliente, 430 px) e a logo da creat.MTT vira assinatura pequena embaixo (larguraAssinatura, 230 px).
//   logo_parceiro: segunda marca (parceria): as duas lado a lado no topo.
//   veu: escurece o fundo para o CTA ler sobre qualquer plano (padrão: true com logo_cliente)
// 16/12 (fechamento da onda 5, achado do revisor): o fecho das linguagens tem até 2 s. Com o pouso fixo em 1,25 s e o mínimo
// de 2 s de CTA, a janela curta deixava o convite pousado ~0,25 s e quebrava a própria regra do kit. Agora, janela menor que
// 3,25 s (1,25 de pouso + 2 de CTA) encolhe a coreografia na proporção (até 45%): num fecho de 1,5 s o CTA pousa em ~0,56 s
// e fica parado ~0,9 s. Janela de 3,25 s ou mais: tudo igual a antes.
//   fonte, letra, corTexto, corDestaque, corContorno (23/12): a letra do filme no convite (motor/etapas/tipografia.vestir)
//   vende (23/12, anúncio de cliente): apoio na letra do filme; yLogo, alturaLogo: o meio da logo (fração da altura) e o teto dela em px
//   cantos: false tira a cantoneira vermelha (true)
//   casa: false (23/12, peça de cliente): a marca da creat.MTT nunca entra, nem quando falta a logo do cliente: sem `logo` vai o `nome` dele
import { MARCA_CLARA } from "../marca.js";
import { corte, larguraCorte } from "../fontes.js";
import { cssEstilo } from "../destaque.js";

export default async function fecho(ctx, c) {
  const { el, tl, EASE, DUR, W, H, palavras, ajustar, cantos, aba, ZONA } = ctx;
  const p = c.props;
  const t0 = c.de;
  const comCliente = !!p.logo_cliente;
  const k = Math.min(1, Math.max(0.45, (c.ate - c.de) / 3.25));
  const K = (s) => t0 + s * k;          // instante da coreografia (segundos da janela padrão) na janela desta camada

  if (p.veu ?? comCliente) {
    // 23/12: com a letra do filme o véu é da cor do contorno dela e o lugar ainda aparece; o quase preto apagava o fim do anúncio
    const cor = (q) => (p.letra && p.corContorno ? `color-mix(in srgb, ${p.corContorno} ${q}%, transparent)` : null);
    const veu = el("div", "", c.el, { position: "absolute", inset: "0", background: cor(66) ? `linear-gradient(180deg, ${cor(66)} 0%, ${cor(74)} 45%, ${cor(80)} 100%)`
      : "linear-gradient(180deg, rgba(8,8,10,0.55) 0%, rgba(8,8,10,0.72) 45%, rgba(8,8,10,0.82) 100%)" });
    tl.fromTo(veu, { opacity: 0 }, { opacity: 1, duration: 0.45 * k, ease: EASE.chegada }, t0);
  }
  let logo;
  if (comCliente && p.logo_parceiro) {
    // parceria: as duas marcas lado a lado, mesma altura, com um "×" fino entre elas
    const hc = p.alturaCliente ?? 340, cy = ZONA.topo + 20 + hc / 2;
    const larg = (W - ZONA.esquerda - ZONA.direita);
    const a = el("img", "", c.el, { position: "absolute", top: cy + "px", height: hc + "px", left: ZONA.esquerda + larg * 0.25 + "px", transform: "translate(-50%,-50%)" });
    const b = el("img", "", c.el, { position: "absolute", top: cy + "px", height: hc + "px", left: ZONA.esquerda + larg * 0.75 + "px", transform: "translate(-50%,-50%)" });
    const x = el("div", "mk-display", c.el, { position: "absolute", top: cy + "px", left: ZONA.esquerda + larg * 0.5 + "px", transform: "translate(-50%,-50%)", fontSize: "92px", color: "rgba(241,235,226,0.8)" });
    x.textContent = "×";
    a.src = p.logo_cliente; b.src = p.logo_parceiro;
    await a.decode().catch(() => {}); await b.decode().catch(() => {});
    tl.fromTo(a, { scale: 0.6, opacity: 0, x: -30 }, { scale: 1, opacity: 1, x: 0, duration: 0.55 * k, ease: EASE.mola }, K(0.05));
    tl.fromTo(b, { scale: 0.6, opacity: 0, x: 30 }, { scale: 1, opacity: 1, x: 0, duration: 0.55 * k, ease: EASE.mola }, K(0.15));
    tl.fromTo(x, { opacity: 0, scale: 0.4 }, { opacity: 1, scale: 1, duration: 0.35 * k, ease: EASE.chegada }, K(0.3));
    // logo nunca fica parada (regra do dono, 19/11): respiro leve e alternado depois do pouso
    tl.to(a, { scale: 1.035, duration: 1.1, ease: "sine.inOut", yoyo: true, repeat: 3 }, K(0.75));
    tl.to(b, { scale: 1.035, duration: 1.1, ease: "sine.inOut", yoyo: true, repeat: 3 }, K(1.3));
    logo = a;
    const ass = el("img", "", p.casa === false ? document.createElement("div") : c.el, { position: "absolute", left: "50%", top: H - ZONA.base - 40 + "px", width: (p.larguraAssinatura ?? 230) + "px", transform: "translate(-50%,-50%)", opacity: "0.92" });
    ass.src = p.logo ?? MARCA_CLARA;
    await ass.decode().catch(() => {});
    tl.fromTo(ass, { clipPath: "inset(0% 100% 0% 0%)" }, { clipPath: "inset(0% 0% 0% 0%)", duration: 0.5 * k, ease: EASE.chegada }, K(1.0));
  } else if (comCliente) {
    const hc = p.alturaCliente ?? 430;
    logo = el("img", "", c.el, { position: "absolute", left: "50%", top: ZONA.topo + 20 + hc / 2 + "px", height: hc + "px", transform: "translate(-50%,-50%)" });
    logo.src = p.logo_cliente;
    await logo.decode().catch(() => {});
    tl.fromTo(logo, { scale: 0.6, opacity: 0, y: 30 }, { scale: 1, opacity: 1, y: 0, duration: Math.max(0.5, 0.55 * k), ease: EASE.mola }, K(0.05));
    tl.to(logo, { scale: 1.035, duration: 1.1, ease: "sine.inOut", yoyo: true, repeat: 3 }, K(0.75));
    const ass = el("img", "", p.casa === false ? document.createElement("div") : c.el, { position: "absolute", left: "50%", top: H - ZONA.base - 40 + "px", width: (p.larguraAssinatura ?? 230) + "px", transform: "translate(-50%,-50%)", opacity: "0.92" });
    ass.src = p.logo ?? MARCA_CLARA;
    await ass.decode().catch(() => {});
    tl.fromTo(ass, { clipPath: "inset(0% 100% 0% 0%)" }, { clipPath: "inset(0% 0% 0% 0%)", duration: 0.5 * k, ease: EASE.chegada }, K(1.0));
  } else {
    const F = corte(p.fonte), semLogo = p.casa === false && !p.logo;
    logo = el(semLogo ? "div" : "img", semLogo ? "mk-display mk-sombra" : "", c.el, { position: "absolute", left: "50%", top: H * (p.yLogo ?? 0.3) + "px", transform: "translate(-50%,-50%)", ...(semLogo ? {} : { width: (p.larguraLogo ?? 620) + "px", ...(p.alturaLogo ? { maxHeight: p.alturaLogo + "px", objectFit: "contain" } : {}) }) });
    if (semLogo) {
      const nome = String(p.nome ?? "").toUpperCase();
      Object.assign(logo.style, { padding: "0.2em", fontSize: Math.min(120, F ? Math.floor((W * 0.7 / Math.max(1, larguraCorte(F, nome, 100))) * 100) : ajustar(nome || "A", "Anton", W * 0.7, 120)) + "px",
        ...(F ? { fontFamily: F.familia, fontWeight: String(F.peso) } : {}) });
      logo.textContent = nome;
    } else { logo.src = p.logo ?? MARCA_CLARA; await logo.decode().catch(() => {}); }
    // 21/12 (Super Kal do açougue: a conferência mediu a logo "parada"): no fecho curto a revelação com cauda longa cabia em 4 quadros
    // e o respiro de 2% não se via. A logo agora se revela em pelo menos 0,5 s, em ritmo constante, e respira 1,00 <-> 1,04
    const dRev = Math.max(0.5, 0.6 * k);
    tl.fromTo(logo, { clipPath: "inset(0% 100% 0% 0%)", y: 18 }, { clipPath: "inset(0% 0% 0% 0%)", y: 0, duration: dRev, ease: "power1.out" }, K(0.05));
    // marca nunca parada (regra do dono, 02/12/2026): respiro depois da revelação
    const r0 = K(0.05) + dRev, lg = logo;
    ctx.aCada((t) => { lg.style.scale = t < r0 ? "1" : (1 + 0.02 * (1 - Math.cos(((t - r0) / 1.6) * Math.PI * 2))).toFixed(5); });   // `scale` CSS: não briga com o transform do GSAP
  }

  const bloco = el("div", "", c.el, { position: "absolute", left: "50%", top: H * (p.y ?? 0.5) + "px", transform: "translate(-50%,-50%)", textAlign: "center" });
  const linhas = p.cta ?? ["MANDA NO", "*DIRECT*."];
  const larg = W * 0.7;
  const F = p.letra && p.corContorno ? corte(p.fonte) : null;
  const tam = Math.min(...linhas.map((l) => (F ? Math.min(190, Math.floor((larg / larguraCorte(F, l.replace(/\*/g, "").toUpperCase(), 100)) * 100)) : ajustar(l.replace(/\*/g, ""), "Anton", larg, 210))));
  const doFilme = F ? { fontFamily: F.familia, fontWeight: String(F.peso), letterSpacing: "0", color: p.corTexto, lineHeight: "1.18", ...cssEstilo(tam, p.corContorno, { contorno: 0.15, tetoTraco: 28 }) } : {};
  if (F) bloco.style.setProperty("--mk-destaque", p.corDestaque);
  const spans = [];
  linhas.forEach((l, i) => {
    const ln = el("div", "mk-display mk-sombra", bloco, { fontSize: tam + "px", lineHeight: "1.04", ...doFilme });   // 1,04: o acento de maiúscula (CÂMERA) não encosta na linha de cima
    palavras(l).forEach((w, k, arr) => {
      const s = el("span", "mk-palavra" + (w.destaque ? " mk-destaque" : ""), ln);
      s.textContent = w.t;
      if (w.ponto) { const pt = el("span", "mk-ponto", s); pt.textContent = "."; }
      if (k < arr.length - 1) ln.appendChild(document.createTextNode(" "));
      spans.push(s);
    });
  });
  const cs = p.cantos === false ? null : cantos(bloco, { arm: 44, esp: 7, folga: 34 });
  spans.forEach((s, i) => {
    tl.fromTo(s, { opacity: 0, y: 30, filter: "blur(6px)" }, { opacity: 1, y: 0, filter: "blur(0px)", duration: 0.3 * k, ease: EASE.chegadaForte }, K(0.32 + i * DUR.entrePalavras * 1.5));
  });
  if (cs) tl.fromTo(cs.no, { x: -40, y: -40, opacity: 0 }, { x: 0, y: 0, opacity: 1, duration: 0.5 * k, ease: EASE.chegada }, K(0.55));
  if (cs) tl.fromTo(cs.se, { x: 40, y: 40, opacity: 0 }, { x: 0, y: 0, opacity: 1, duration: 0.5 * k, ease: EASE.chegada }, K(0.58));

  let iconeSvg = null;
  if (p.icone ?? !comCliente) {
    // aviãozinho do direct, desenhado em traço vermelho
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    Object.assign(svg.style, { position: "absolute", width: tam * 0.62 + "px", height: tam * 0.62 + "px", left: "0px", top: "0px", overflow: "visible" });
    const d = ["M8 46 L92 10 L62 90 L46 56 Z", "M46 56 L92 10"];
    const tracos = d.map((dd) => {
      const pa = document.createElementNS(ns, "path");
      pa.setAttribute("d", dd); pa.setAttribute("fill", "none"); pa.setAttribute("stroke", "#FF1A1A");
      pa.setAttribute("stroke-width", "7"); pa.setAttribute("stroke-linejoin", "round"); pa.setAttribute("stroke-linecap", "round");
      svg.appendChild(pa); return pa;
    });
    svg.style.position = "relative"; svg.style.width = svg.style.height = "38px"; svg.style.marginRight = "14px"; svg.style.verticalAlign = "-8px";
    iconeSvg = svg;
    tracos.forEach((pa, i) => {
      const L = pa.getTotalLength();
      pa.style.strokeDasharray = `${L}`;
      tl.fromTo(pa, { strokeDashoffset: L }, { strokeDashoffset: 0, duration: 0.4 * k, ease: "power2.inOut" }, K(0.9 + i * 0.15));
    });
  }

  let apoio = null;
  if (p.apoio) {
    // dentro da zona segura (x 60 a 960), quebrando linha em vez de vazar (aviso legal longo cabe)
    apoio = el("div", "", c.el, { position: "absolute", left: ZONA.esquerda + "px", width: (W - ZONA.direita - ZONA.esquerda) + "px", top: H * (p.y ?? 0.5) + tam * (F ? 1.45 : 1.2) + "px", textAlign: "center", font: "600 32px/1.3 'Inter', sans-serif", letterSpacing: "0.02em", color: "rgba(241,235,226,0.95)" });
    // 23/12 (fecho do anúncio): a linha de apoio com a letra do filme, do tamanho da legenda; em 32 px ninguém lia no celular
    if (F && p.vende) {
      const meia = W / 2 - Math.max(ZONA.esquerda, ZONA.direita);      // no mesmo eixo da logo e do convite: centrada na zona segura, a linha saía 30 px à esquerda
      const ta = Math.min(56, Math.floor(((2 * meia - 20) / Math.max(1, larguraCorte(F, p.apoio.toUpperCase(), 100))) * 100));
      apoio.className = "mk-apoio";
      Object.assign(apoio.style, { left: W / 2 - meia + "px", width: 2 * meia + "px", font: "", fontFamily: F.familia, fontWeight: String(F.peso), fontSize: ta + "px", lineHeight: "1.2", letterSpacing: "0", color: p.corTexto, textTransform: "uppercase", ...cssEstilo(ta, p.corContorno, { contorno: 0.15, tetoTraco: 28 }) });
      if (linhas.length > 1) apoio.style.top = H * (p.y ?? 0.5) + tam * 1.18 * linhas.length / 2 + 14 + "px";
    }
    if (iconeSvg) apoio.appendChild(iconeSvg);
    apoio.appendChild(document.createTextNode(p.apoio));
    tl.fromTo(apoio, { opacity: 0, y: 12 }, { opacity: 1, y: 0, duration: 0.4 * k, ease: EASE.chegada }, K(0.85));
  }
  if (p.aba === true) {
    const a = aba(c.el, 84, { left: W - ZONA.direita - 84 - 24 + "px", top: H - ZONA.base - 84 + "px" });
    tl.fromTo(a, { scale: 0, rotation: -120 }, { scale: 1, rotation: 0, duration: 0.5 * k, ease: EASE.mola }, K(0.95));
  }
  ctx.cue(K(0.05), "logo", -2);
  ctx.cue(K(0.32), "cta", -6);

  const pousa = K(1.25);
  ctx.exigir({ tipo: "cta", alvo: `[data-id="${c.id}"] .mk-palavra`, de: pousa, ate: c.ate, minimo: Math.min(2, Math.max(0.5, c.ate - pousa - 0.05)) });
  ctx.exigir({ tipo: "parado", alvo: `[data-id="${c.id}"] .mk-display`, de: pousa, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-display`, de: pousa, ate: c.ate });
}
