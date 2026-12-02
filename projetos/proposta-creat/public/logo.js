// Assinatura animada da creat.MTT a partir do VETOR oficial (regra do dono, 02/12/2026):
// "creat" sobe com peso e sombra suave, o ponto entra como batida, o "MTT" aparece seguindo a caneta
// (máscara pelas guias do traço manuscrito do próprio SVG) e o "STUDIO" fecha o espaçamento.
// Fundo transparente, sem caixa, sem PNG. Cada chamada cria uma cópia com ids próprios.
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const ARQ = "marca/logo_creatMTT_studio_claro.svg";
  let textoSVG = null;
  let n = 0;

  async function carregar() {
    if (!textoSVG) {
      const r = await fetch(ARQ);
      if (!r.ok) throw new Error("logo: HTTP " + r.status);
      textoSVG = await r.text();
    }
    return textoSVG;
  }

  function montar(alvo) {
    const pfx = "lg" + (++n) + "-";
    const doc = new DOMParser().parseFromString(textoSVG, "image/svg+xml");
    const svg = document.importNode(doc.documentElement, true);
    svg.removeAttribute("width"); svg.removeAttribute("height");
    svg.setAttribute("aria-hidden", "true");
    svg.querySelectorAll("title").forEach((t) => t.remove());
    svg.querySelectorAll("[id]").forEach((el) => { el.dataset.g = el.id; el.id = pfx + el.id; });
    alvo.replaceChildren(svg);
    const g = (id) => svg.querySelector(`[data-g="${id}"]`);
    return { svg, pfx, g };
  }

  const espera = (ms) => new Promise((r) => setTimeout(r, ms));

  // opcoes: { som: boolean, rapido: boolean }
  async function animar(alvo, opcoes = {}) {
    await carregar();
    const { svg, pfx, g } = montar(alvo);
    const reduzido = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduzido) return; // logo inteira, parada só para quem pediu menos movimento ao sistema
    const vivo = typeof opcoes.vivo === "function" ? opcoes.vivo : () => true;
    const somBase = opcoes.som && window.SOM ? window.SOM : null;
    const som = somBase && new Proxy(somBase, { get: (o, k) => (vivo() ? o[k] : () => {}) });
    const anims = [];
    const anima = (el, k, o) => { const a = el.animate(k, o); anims.push(a); return a; };
    const k = opcoes.rapido ? 0.75 : 1;

    const creat = [...g("creat").querySelectorAll("path")];
    const ponto = g("ponto");
    const mtt = g("mtt");
    const studio = [...g("studio").querySelectorAll("path")];
    const guias = [...g("guia").querySelectorAll("path")];

    // estado inicial
    for (const p of [...creat, ponto, ...studio]) { p.style.transformBox = "fill-box"; p.style.transformOrigin = "50% 100%"; p.style.opacity = "0"; }
    ponto.style.transformOrigin = "50% 50%";

    // máscara da caneta para o MTT
    const defs = document.createElementNS(NS, "defs");
    const mask = document.createElementNS(NS, "mask");
    mask.setAttribute("id", pfx + "caneta");
    mask.setAttribute("maskUnits", "userSpaceOnUse");
    const vb = svg.viewBox.baseVal;
    mask.setAttribute("x", vb.x); mask.setAttribute("y", vb.y); mask.setAttribute("width", vb.width); mask.setAttribute("height", vb.height);
    const ordem = ["g-0", "g-3", "g-1", "g-4", "g-2"];
    const tracos = ordem.map((id) => guias.find((p) => p.dataset.g === id)).filter(Boolean).map((gu) => {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("d", gu.getAttribute("d"));
      p.setAttribute("fill", "none");
      p.setAttribute("stroke", "#fff");
      p.setAttribute("stroke-linecap", "round");
      p.setAttribute("stroke-linejoin", "round");
      p.setAttribute("stroke-width", String((+gu.dataset.largura || 34) * 3.2));
      mask.appendChild(p);
      return p;
    });
    defs.appendChild(mask); svg.prepend(defs);
    const comp = tracos.map((p) => p.getTotalLength());
    tracos.forEach((p, i) => { p.style.strokeDasharray = comp[i] + " " + comp[i]; p.style.strokeDashoffset = String(comp[i]); });
    mtt.setAttribute("mask", `url(#${pfx}caneta)`);

    const cortar = () => {
      anims.forEach((a) => { try { a.finish(); } catch (_) {} });
      for (const p of [...creat, ponto, ...studio]) { p.style.opacity = "1"; p.style.transform = "none"; }
      mtt.removeAttribute("mask");
      return true;
    };
    const parou = () => !vivo() && cortar();

    // 1. creat sobe com peso
    const sombra = "drop-shadow(0 26px 22px rgba(0,0,0,.28))";
    g("creat").style.filter = sombra;
    if (som) som.subida();
    creat.forEach((p, i) => anima(p, 
      [{ opacity: 0, transform: "translateY(38%) scaleY(1.08)" }, { opacity: 1, offset: 0.55, transform: "translateY(-5%) scaleY(.97)" }, { opacity: 1, transform: "none" }],
      { duration: 720 * k, delay: i * 85 * k, easing: "cubic-bezier(.2,.9,.25,1)", fill: "forwards" }));
    await espera((creat.length * 85 + 620) * k);
    if (parou()) return;

    // 2. o ponto como batida
    if (som) som.batida();
    anima(ponto, [{ opacity: 0, transform: "scale(0)" }, { opacity: 1, offset: 0.55, transform: "scale(1.45)" }, { opacity: 1, transform: "scale(1)" }],
      { duration: 380 * k, easing: "cubic-bezier(.3,1.6,.5,1)", fill: "forwards" });
    await espera(260 * k);
    if (parou()) return;

    // 3. MTT segue a caneta, da esquerda para a direita
    if (som) som.caneta();
    const total = comp.reduce((a, b) => a + b, 0);
    const tempoTotal = 1250 * k;
    for (let i = 0; i < tracos.length; i++) {
      const dur = Math.max(140, (comp[i] / total) * tempoTotal);
      anima(tracos[i], [{ strokeDashoffset: comp[i] }, { strokeDashoffset: 0 }], { duration: dur, easing: "cubic-bezier(.45,.05,.4,1)", fill: "forwards" });
      await espera(dur * 0.92);
      if (parou()) return;
    }
    await espera(120);
    mtt.removeAttribute("mask"); // garante o MTT inteiro, exatamente como no vetor

    // 4. STUDIO fecha o espaçamento
    const meio = (studio.length - 1) / 2;
    studio.forEach((p, i) => anima(p, 
      [{ opacity: 0, transform: `translateX(${(i - meio) * 60}%)` }, { opacity: 1, transform: "none" }],
      { duration: 700 * k, easing: "cubic-bezier(.16,1,.3,1)", fill: "forwards" }));
    await espera(720 * k);
  }

  window.LOGO = { carregar, animar };
})();
