// CONTADOR (16/12/2026, onda 5): número que corre do valor inicial ao final na fala ("mais de 3.000 clientes", "R$ 9,90",
// "48% mais rápido") e pousa com um soco curto. Formato brasileiro (ponto no milhar, vírgula na casa decimal).
// Fonte: bloco "Number Ticker" do 21st.dev (https://21st.dev/@dillionverma/components/number-ticker, Magic UI, MIT,
// Copyright (c) Magic UI, https://github.com/magicuidesign/magicui). Reescrito do zero para o kit (React + useSpring do
// motion/react, disparado ao entrar na tela -> DOM + função pura de t): a curva é a MESMA mola do original (rigidez 100,
// amortecimento 60, superamortecida, sem passar do valor), encaixada na duração pedida; o formato en-US virou pt-BR.
// Licença MIT: aviso em LICENCAS-blocos-de-fora.md.
// Por quê: o kit tinha cartão de número (cartao_numero, placa de tela cheia), mas nenhum número que corre POR CIMA DA CENA,
// no tempo da palavra; prova de número (preço, quantidade, resultado) é o que mais segura no varejo e no comunicado.
// props:
//   valor: 3000 (obrigatório)      inicio: 0       casas: casas decimais (0)
//   prefixo: "R$ " | "+" ...       sufixo: "%" | " mil" ...       rotulo: linha pequena embaixo ("clientes atendidos")
//   duracao: s da contagem (1.1)   cor: "creme" (padrão) | nome | "#hex"     corRotulo: "creme"
//   fonte: anton (padrão) | inter | serif | mono | lilita | montserrat       tamanho: px alvo (260)    y: centro (0.42)
import { fonte, fonteCss, largura, metricas, faixa, cor as corDe, minimoLum, sombraLeitura, mola, tempoDaMola } from "../blocos_comum.js";

const MOLA = { k: 100, c: 60 };              // a do original (Magic UI): superamortecida, chega sem passar
const T995 = tempoDaMola(MOLA);              // ~3,1 s na escala original; encaixada em `duracao`

export function formatar(v, casas, prefixo = "", sufixo = "") {
  const n = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas, useGrouping: true })
    .format(Number(v.toFixed(casas)));
  return `${prefixo}${n}${sufixo}`;
}

export default function contador(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const f = fonte(p.fonte);
  const cor = corDe(p.cor, "#F4EFE4");
  const corR = corDe(p.corRotulo, "#F4EFE4");
  const alvo = Number(p.valor ?? 3000), ini = Number(p.inicio ?? 0), casas = Math.max(0, Math.min(3, p.casas ?? 0));
  const pre = String(p.prefixo ?? ""), suf = String(p.sufixo ?? "");
  const dur = Math.max(0.3, p.duracao ?? 1.1);
  const { cx, larg } = faixa(ctx);

  // corpo pelo MAIOR texto da contagem (o final e o inicial, com todo dígito trocado por "8", o mais largo do Anton):
  // o número nunca estoura a zona enquanto corre
  const maior = [formatar(alvo, casas, pre, suf), formatar(ini, casas, pre, suf)].map((s) => s.replace(/\d/g, "8"))
    .sort((a, b) => largura(b, f, 100) - largura(a, f, 100))[0];
  const px = Math.max(40, Math.min(p.tamanho ?? 260, Math.floor((larg * 0.96) / 1.06 / (largura(maior, f, 100) / 100))));
  const m = metricas(f, px);
  const altNum = Math.ceil(m.cap + px * 0.12);
  const pxR = Math.max(34, Math.round(px * 0.2));
  const fR = fonte("inter");
  const temRot = !!String(p.rotulo ?? "").trim();
  const altR = temRot ? Math.ceil(pxR * 1.25) : 0;
  const vao = temRot ? Math.round(px * 0.14) : 0;
  const altBloco = altNum + vao + altR;
  let topo = Math.round(H * (p.y ?? 0.42) - altBloco / 2);
  topo = Math.max(ZONA.topo + 16, Math.min(topo, H - ZONA.base - altBloco - 16));

  const bloco = el("div", "mk-ct-bloco", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px",
    transformOrigin: `${cx}px ${topo + altNum / 2}px` });
  // número: caixa da largura do maior texto, centrada; o texto corre dentro dela (alinhado ao centro, algarismos tabulares)
  const wCaixa = Math.ceil(largura(maior, f, px));
  const num = el("div", "mk-ct-num", bloco, { position: "absolute", left: Math.round(cx - wCaixa / 2) + "px", width: wCaixa + "px",
    top: Math.round(topo - (m.fa - m.cap) + ((px - m.fa - m.fd) / -2) + px * 0.06) + "px", textAlign: "center", font: fonteCss(f, px),
    lineHeight: "1", letterSpacing: f.espaco, color: cor, textShadow: sombraLeitura(px), whiteSpace: "nowrap",
    fontVariantNumeric: "tabular-nums" });
  const txtNum = el("span", "mk-ct-t", num, {});
  txtNum.dataset.i = String(c.de); txtNum.dataset.f = String(c.ate);
  let rot = null;
  if (temRot) {
    // caixa do tamanho do texto, centrada (a régua "seguro" mede a caixa: largura de tela inteira sairia da zona)
    const txtR = String(p.rotulo).trim().toLowerCase();
    const cabe = larg * 0.98;
    const pxR2 = largura(txtR, fR, pxR) > cabe ? Math.floor(pxR * cabe / largura(txtR, fR, pxR)) : pxR;
    const wR = Math.ceil(largura(txtR, fR, pxR2));
    rot = el("div", "mk-ct-rot", bloco, { position: "absolute", left: Math.round(cx - wR / 2) + "px", width: wR + "px", top: (topo + altNum + vao) + "px",
      textAlign: "center", font: fonteCss(fR, pxR2), letterSpacing: fR.espaco, color: corR, textShadow: sombraLeitura(pxR2), whiteSpace: "nowrap" });
    rot.textContent = txtR;
    rot.dataset.i = String(c.de); rot.dataset.f = String(c.ate);
  }

  // contagem: mola do original encaixada em `dur`; no fim, o valor exato
  const fim = c.de + dur;
  ctx.aCada((t) => {
    const x = t >= fim ? 1 : mola(t - c.de, { ...MOLA, fim: Infinity, escala: T995 / dur });
    txtNum.textContent = formatar(ini + (alvo - ini) * x, casas, pre, suf);
  });
  // entrada: corte seco + escala curta; pouso: soco de 1,06 -> 1 quando o número chega
  tl.fromTo(bloco, { scale: 1.08 }, { scale: 1, duration: 0.12, ease: EASE.chegadaForte, immediateRender: false }, c.de);
  tl.fromTo(bloco, { scale: 1.06 }, { scale: 1, duration: 0.14, ease: EASE.chegadaForte, immediateRender: false }, fim);

  ctx.cue(c.de, "embaralha", -14);
  ctx.cue(fim, "impacto", -10);
  const pousa = fim + 0.16;
  const sel = `[data-id="${c.id}"] .mk-ct-t, [data-id="${c.id}"] .mk-ct-rot`;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: c.de + 0.13, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] .mk-ct-t`, de: c.de, ate: c.ate, minimo: minimoLum(cor) });
  if (c.ate - pousa > 0.05) ctx.exigir({ tipo: "parado", alvo: sel, de: pousa, ate: c.ate });
}
