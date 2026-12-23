// MARCA-TEXTO (16/12/2026, onda 5): frase curta por cima da cena e, no instante da palavra, um traço que passa por baixo da
// palavra-chave: pincel desenhado à mão, sublinhado que corre da esquerda, ou marca-texto de fundo (faixa inclinada atrás da
// palavra, nunca uma caixa em volta da frase).
// Fonte: bloco "Text Highlight" do 21st.dev (https://21st.dev/@uiable/components/text-highlight, uiable.com, camada Community,
// licença MIT conferida em https://uiable.com/pricing em 16/12/2026). Reescrito do zero para o kit (React + framer-motion,
// disparado por rolagem -> DOM + timeline GSAP pausada, disparado pelo tempo da palavra). As três variantes e a curva do
// pincel ("M0 15 Q 25 5, 50 15 T 100 12") vêm do original; cor, fonte, medida e regras de leitura são as da casa.
// Por quê: o destaque da casa era só cor da palavra; um traço que se desenha NA palavra dita prende o olho sem tampar a cena.
// props:
//   texto: "o filme tem *a sua cara*"   *chave* marca uma ou mais palavras; "|" força a quebra (até 3 linhas)
//   estilo: "pincel" (padrão) | "sublinhado" | "fundo"     cor: cor do traço ("ambar" padrão) | nome | "#hex"
//   corTexto: "creme" (padrão)    fonte: inter (padrão) | anton | serif | mono | lilita | montserrat
//   tamanho: px alvo (104)        y: centro do bloco (0.62)
//   quando: tempo absoluto em que o traço começa (a palavra; o resolvedor manda palavra - 0,1 s). Sem ele: de + 0,15 s
//   duracao: s do traço (0.45)
import { fonte, fonteCss, largura, metricas, arrumar, faixa, cor as corDe, minimoLum, sombraLeitura, caixaDe } from "../blocos_comum.js";

const NS = "http://www.w3.org/2000/svg";
const ENTRA = 1.06;

// "o *seu pedido* manda" -> [{t:"o"}, {t:"seu", k:0}, {t:"pedido", k:0}, {t:"manda"}] (k = grupo da chave)
function marcar(linha, estado) {
  return linha.trim().split(/\s+/).filter(Boolean).map((bruta) => {
    let t = bruta, k = estado.aberto ? estado.n : null;
    if (/^\*.+\*[.,!?]*$/.test(t)) { k = ++estado.n; t = t.replace(/^\*/, "").replace(/\*([.,!?]*)$/, "$1"); }
    else if (/^\*/.test(t)) { estado.aberto = true; k = ++estado.n; t = t.slice(1); }
    else if (/\*[.,!?]*$/.test(t) && estado.aberto) { estado.aberto = false; t = t.replace(/\*([.,!?]*)$/, "$1"); }
    return { t, k };
  });
}

export default function marca_texto(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const f = fonte(p.fonte ?? "inter");
  const corT = corDe(p.corTexto, "#F4EFE4");
  const corM = corDe(p.cor, "#F5B84D");
  const estilo = ["pincel", "sublinhado", "fundo"].includes(p.estilo) ? p.estilo : "pincel";
  const { cx, larg } = faixa(ctx);
  const limpo = String(p.texto ?? "o filme tem *a sua cara*").replace(/\*/g, "");
  const { linhas: lsLimpas, px } = arrumar(limpo, f, p.tamanho ?? 104, larg / ENTRA, { semSolta: p.semSolta });
  // reaplica as marcas nas linhas escolhidas (a quebra foi medida sem os asteriscos)
  const marcadas = (() => {
    const fonteTxt = caixaDe(f, String(p.texto ?? "o filme tem *a sua cara*")).split(/[\s|]+/).filter(Boolean);
    let i = 0;
    return lsLimpas.map((ln) => ln.split(/\s+/).map(() => fonteTxt[i++] ?? "").join(" "));
  })();
  const estado = { aberto: false, n: -1 };
  const linhas = marcadas.map((ln) => marcar(ln, estado));
  const m = metricas(f, px);
  const altLinha = Math.ceil((m.asc + m.desc) * 1.12);
  const vao = Math.round(px * 0.12);
  const altBloco = linhas.length * altLinha + (linhas.length - 1) * vao;
  let topo = Math.round(H * (p.y ?? 0.62) - altBloco / 2);
  topo = Math.max(ZONA.topo + 16, Math.min(topo, H - ZONA.base - altBloco - Math.round(px * 0.25)));
  const espaco = largura(" ", f, px);
  const bo = (altLinha - (m.asc + m.desc)) / 2 + m.asc;   // linha de base dentro da linha

  const bloco = el("div", "mk-mt-bloco", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px",
    transformOrigin: `${cx}px ${topo + altBloco / 2}px` });
  const grupos = new Map();   // k -> [span da palavra]
  linhas.forEach((ps, i) => {
    const wLinha = ps.reduce((s, w, j) => s + largura(w.t, f, px) + (j ? espaco : 0), 0);
    const linha = el("div", "mk-mt-linha", bloco, { position: "absolute", left: Math.round(cx - wLinha / 2) + "px",
      top: (topo + i * (altLinha + vao)) + "px", height: altLinha + "px", whiteSpace: "nowrap" });
    let x = 0;
    ps.forEach((w) => {
      const wPal = largura(w.t, f, px);
      const pal = el("span", `mk-mt-w ${w.k === null ? "mk-mt-p" : "mk-mt-k"}`, linha, { position: "absolute", left: x + "px", top: "0",
        width: Math.ceil(wPal) + "px", height: altLinha + "px" });
      const txt = el("span", "", pal, { position: "absolute", left: "0", top: (bo - m.fa - (px - m.fa - m.fd) / 2) + "px", zIndex: "2",
        font: fonteCss(f, px), lineHeight: "1", letterSpacing: f.espaco, color: corT, textShadow: sombraLeitura(px), whiteSpace: "pre" });
      txt.textContent = w.t;
      txt.dataset.i = String(c.de);
      txt.dataset.f = String(c.ate);
      if (w.k !== null) {
        if (!grupos.has(w.k)) grupos.set(w.k, []);
        grupos.get(w.k).push({ pal, txt, x, w: wPal, linha });
      }
      x += wPal + espaco;
    });
  });

  // corte seco + escala curta (nada nasce invisível; o que pousa fica parado)
  tl.fromTo(bloco, { scale: ENTRA }, { scale: 1, duration: 0.12, ease: EASE.chegadaForte, immediateRender: false }, c.de);

  // o traço: um por grupo de chave (palavras seguidas na mesma linha viram um traço só)
  const t0 = p.quando ?? c.de + 0.15;
  const dur = p.duracao ?? 0.45;
  let n = 0;
  for (const pals of grupos.values()) {
    const porLinha = new Map();
    for (const q of pals) { if (!porLinha.has(q.linha)) porLinha.set(q.linha, []); porLinha.get(q.linha).push(q); }
    for (const [linha, qs] of porLinha) {
      const xa = Math.min(...qs.map((q) => q.x)), xb = Math.max(...qs.map((q) => q.x + q.w));
      const ini = t0 + n * 0.12;
      n++;
      if (estilo === "pincel") {
        const alt = Math.round(px * 0.32), folga = Math.round(px * 0.08);
        // a curva do original ("M0 15 Q 25 5, 50 15 T 100 12" numa caixa 100x20) refeita em pixels da palavra: o traço não
        // estica (sem preserveAspectRatio "none") e o comprimento normalizado (pathLength 1) desenha o traço inteiro de uma vez
        const sw = Math.max(6, Math.round(px * 0.11));
        const wT = xb - xa + 2 * folga, hT = alt;
        const svg = document.createElementNS(NS, "svg");
        svg.setAttribute("width", wT); svg.setAttribute("height", hT); svg.setAttribute("viewBox", `0 0 ${wT} ${hT}`);
        Object.assign(svg.style, { position: "absolute", left: (xa - folga) + "px", top: Math.round(bo + px * 0.02) + "px",
          overflow: "visible", zIndex: "1" });
        const X = (v) => (v / 100 * (wT - sw) + sw / 2).toFixed(1), Y = (v) => (v / 20 * (hT - sw) + sw / 2).toFixed(1);
        const pth = document.createElementNS(NS, "path");
        pth.setAttribute("d", `M${X(0)} ${Y(15)} Q ${X(25)} ${Y(5)}, ${X(50)} ${Y(15)} T ${X(100)} ${Y(12)}`);
        pth.setAttribute("fill", "none"); pth.setAttribute("stroke", corM); pth.setAttribute("stroke-linecap", "round");
        pth.setAttribute("stroke-width", sw);
        pth.setAttribute("pathLength", "1"); pth.setAttribute("stroke-dasharray", "1 1"); pth.setAttribute("stroke-dashoffset", "1");
        svg.appendChild(pth); linha.appendChild(svg);
        tl.fromTo(pth, { attr: { "stroke-dashoffset": 1 } }, { attr: { "stroke-dashoffset": 0 }, duration: dur, ease: "power2.inOut", immediateRender: false }, ini);
      } else if (estilo === "sublinhado") {
        const esp = Math.max(6, Math.round(px * 0.08));
        const barra = el("div", "mk-mt-traco", linha, { position: "absolute", left: xa + "px", top: Math.round(bo + px * 0.1) + "px",
          width: (xb - xa) + "px", height: esp + "px", borderRadius: esp + "px", background: corM, transformOrigin: "0 50%",
          transform: "scaleX(0)", zIndex: "1", boxShadow: "0 2px 8px rgba(11,11,11,0.45)" });
        tl.fromTo(barra, { scaleX: 0 }, { scaleX: 1, duration: dur, ease: EASE.chegada, immediateRender: false }, ini);
      } else {
        // marca-texto: faixa inclinada atrás da palavra; a letra da chave vira breu quando a faixa passa (contraste)
        const pad = Math.round(px * 0.1);
        const faixaEl = el("div", "mk-mt-traco", linha, { position: "absolute", left: (xa - pad) + "px",
          top: Math.round(bo - m.cap - pad * 0.8) + "px", width: (xb - xa + 2 * pad) + "px", height: Math.round(m.cap + pad * 1.9) + "px",
          background: corM, borderRadius: Math.round(px * 0.06) + "px", transform: "rotate(-1.2deg)", clipPath: "inset(0 100% 0 0)", zIndex: "1" });
        tl.fromTo(faixaEl, { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)", duration: dur, ease: EASE.chegada, immediateRender: false }, ini);
        for (const q of qs) {
          tl.set(q.txt, { color: "#0B0B0C", textShadow: "none" }, ini + dur * 0.35);
        }
      }
      ctx.cue(ini, estilo === "pincel" ? "risco" : "chip", -10);
    }
  }

  const sel = `[data-id="${c.id}"] .mk-mt-w`;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: c.de + 0.13, ate: c.ate });
  ctx.exigir({ tipo: "parado", alvo: sel, de: c.de + 0.14, ate: c.ate });
  if (linhas.some((ps) => ps.some((w) => w.k === null))) {
    ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] .mk-mt-p > span`, de: c.de, ate: c.ate, minimo: minimoLum(corT) });
  }
}
