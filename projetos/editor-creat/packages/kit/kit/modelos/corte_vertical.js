// CORTE VERTICAL (16/12/2026, onda 5): frase que nasce de baixo para cima, letra a letra (ou palavra, ou linha), cada peça
// saindo de trás de uma linha de corte invisível com uma mola curta (leve passada de 1,6% e pouso). É o "Vertical Cut Reveal".
// Fonte: bloco "Vertical Cut Reveal" do 21st.dev (https://21st.dev/@cnippet-dev/components/vertical-cut-reveal, Cnippet UI,
// MIT), que é o "VerticalCutReveal" do Fancy Components (https://github.com/danielpetho/fancy, MIT, Copyright (c) 2024
// Daniel Petho). Reescrito do zero para o kit (React + motion/react -> DOM + função pura de t), sem dependência nova:
// a mola do original (spring rigidez 190, amortecimento 22) virou a mola analítica de blocos_comum.js; o "random" do
// escalonamento saiu (render por seek precisa ser determinístico). Licença MIT: aviso em LICENCAS-blocos-de-fora.md.
// Por quê: o kit só tinha "corte seco + escala" e "letra por letra com soco"; faltava uma entrada limpa, de cinema, que
// funcione em qualquer nicho e mude de cara pela fonte e pela ordem (primeira, última, centro).
// props:
//   texto: "o seu pedido|manda"   1 a 3 linhas ("|" força a quebra; sem "|", quebra antes de encolher)
//   por: "letras" (padrão) | "palavras" | "linhas"          de_onde: "primeira" (padrão) | "ultima" | "centro" | índice
//   inverso: true -> desce de cima                          escalonamento: s entre peças (0,025 letra; 0,07 palavra; 0,12 linha)
//   fonte: anton (padrão) | inter | serif | mono | lilita | montserrat      cor: "creme" (padrão) | nome | "#hex"
//   tamanho: px alvo das letras (150)   y: centro do bloco em fração da altura (0.45)   alinhar: "centro" | "esquerda"
//   saida: "recolhe" (padrão: as peças voltam para trás do corte nos últimos 0,22 s) | "corte"
import { fonte, fonteCss, largura, metricas, arrumar, faixa, cor as corDe, minimoLum, sombraLeitura, mola } from "../blocos_comum.js";

const MOLA = { k: 190, c: 22, fim: 0.62 };   // a do original; pousa (1 exato) em 0,62 s
const SAI = 0.22;
const ENTRADA_MAX = 0.9;                     // a frase inteira entra em até 0,9 s (frase longa aperta o escalonamento)

export default function corte_vertical(ctx, c) {
  const { el, W, H, ZONA } = ctx;
  const p = c.props;
  const f = fonte(p.fonte);
  const cor = corDe(p.cor, "#F4EFE4");
  const { L, R, cx, larg } = faixa(ctx);
  const { linhas, px } = arrumar(p.texto ?? "o seu pedido|manda", f, p.tamanho ?? 150, larg, { semSolta: p.semSolta });
  const m = metricas(f, px);
  const padT = Math.ceil(px * 0.14), padB = Math.ceil(px * 0.1);          // folga do acento e da descendente
  const altLinha = Math.ceil(m.asc + m.desc) + padT + padB;
  const vao = Math.round(px * 0.02);
  const altBloco = linhas.length * altLinha + (linhas.length - 1) * vao;
  let topo = Math.round(H * (p.y ?? 0.45) - altBloco / 2);
  topo = Math.max(ZONA.topo + 4, Math.min(topo, H - ZONA.base - altBloco - 4));
  const esquerda = p.alinhar === "esquerda";
  const por = ["letras", "palavras", "linhas"].includes(p.por) ? p.por : "letras";
  const dir = p.inverso ? -1 : 1;
  const espaco = largura(" ", f, px);
  const desce = altLinha + Math.ceil(px * 0.06) + 14;                       // caixa + sombra dura + borrão de 12 px

  const pecas = [];   // {caixa, dentro}
  const bloco = el("div", "mk-cv-bloco", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px" });
  linhas.forEach((ln, i) => {
    const wLinha = largura(ln, f, px);
    const x0 = esquerda ? L : Math.round(cx - wLinha / 2);
    const linha = el("div", "mk-cv-linha", bloco, { position: "absolute", left: x0 + "px", top: (topo + i * (altLinha + vao)) + "px",
      height: altLinha + "px", whiteSpace: "nowrap", display: "flex", alignItems: "flex-start" });
    const unidades = por === "linhas" ? [[ln]] : ln.split(/\s+/).map((w) => (por === "letras" ? [...w] : [w]));
    unidades.forEach((un, j) => {
      const palavra = el("span", "", linha, { display: "inline-flex", marginRight: j < unidades.length - 1 ? espaco + "px" : "0" });
      for (const s of un) {
        // corte só embaixo (ou em cima, no inverso): dos lados e do outro lado a letra pode passar (itálico, acento)
        const caixa = el("span", "mk-cv-caixa", palavra, { display: "inline-block", position: "relative", height: altLinha + "px",
          clipPath: dir > 0 ? "inset(-60% -40% 0 -40%)" : "inset(0 -40% -60% -40%)" });
        const dentro = el("span", "mk-cv-u", caixa, { display: "block", boxSizing: "border-box", height: altLinha + "px", paddingTop: padT + "px",
          font: fonteCss(f, px), lineHeight: "1", letterSpacing: f.espaco, color: cor, whiteSpace: "pre",
          textShadow: sombraLeitura(px), transform: `translateY(${dir * (altLinha + Math.ceil(px * 0.06) + 14)}px)` });
        dentro.textContent = s;
        pecas.push({ caixa, dentro });
      }
    });
  });

  // escalonamento: ordem por peça (primeira, última, centro ou índice) e passo que cabe em ENTRADA_MAX
  const N = pecas.length;
  const ordem = (k) => {
    const de = p.de_onde ?? "primeira";
    if (de === "ultima") return N - 1 - k;
    if (de === "centro") return Math.abs(Math.floor(N / 2) - k);
    if (typeof de === "number") return Math.abs(Math.round(de) - k);
    return k;
  };
  const maxOrdem = Math.max(1, ...pecas.map((_, k) => ordem(k)));
  const passoPadrao = { letras: 0.025, palavras: 0.07, linhas: 0.12 }[por];
  const passo = Math.min(p.escalonamento ?? passoPadrao, ENTRADA_MAX / maxOrdem);
  const atrasos = pecas.map((_, k) => ordem(k) * passo);
  const pouso = c.de + Math.max(...atrasos) + MOLA.fim;
  const recolhe = (p.saida ?? "recolhe") === "recolhe" && c.ate - SAI > pouso;
  const tSai = c.ate - SAI;

  pecas.forEach(({ dentro }, k) => {
    dentro.dataset.i = (c.de + atrasos[k]).toFixed(4);
    dentro.dataset.f = String(c.ate);
  });
  ctx.aCada((t) => {
    pecas.forEach(({ dentro }, k) => {
      let y = 1 - mola(t - c.de - atrasos[k], MOLA);
      if (recolhe && t >= tSai) {
        const q = Math.min(1, (t - tSai - (maxOrdem - ordem(k)) * (SAI * 0.4 / maxOrdem)) / (SAI * 0.6));
        y = Math.max(y, q <= 0 ? 0 : q * q);
      }
      // desce a caixa inteira mais a folga da sombra (o borrão da sombra não aparece acima da linha de corte)
      dentro.style.transform = y === 0 ? "none" : `translateY(${(dir * y * desce).toFixed(2)}px)`;
    });
  });

  ctx.cue(c.de, por === "letras" ? "embaralha" : "whoosh_curto", -12);
  const sel = `[data-id="${c.id}"] .mk-cv-u`;
  const fimParado = recolhe ? tSai : c.ate;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: pouso, ate: fimParado });
  ctx.exigir({ tipo: "legenda-clara", alvo: sel, de: c.de, ate: c.ate, minimo: minimoLum(cor) });
  if (fimParado - pouso > 0.05) ctx.exigir({ tipo: "parado", alvo: sel, de: pouso, ate: fimParado });
}
