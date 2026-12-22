// PLACAR (22/12/2026): contador de itens («3/10») e cronômetro por cima da cena, para filme de desafio, contagem ou lista numerada.
// Por quê: o filme «10 ofertas em 60 segundos» saiu com 10 produtos falados e nenhum número na tela; a ideia do filme é a conta
// e o relógio. A contagem falada («quatro», «seis») vira este contador, que sobe na palavra de cada item (`marcos`).
// Regras: tamanho de celular (número de 84 px, a legenda tem 94); placa de vidro no topo da zona segura, largura fixa (o número
// troca sem a placa mexer); entra e sai INTEIRA (some e sobe 12 px; nunca cortina que recorta algarismo); tudo é função pura de t.
// O relógio conta o tempo DO FILME entre `tempo.de` e `tempo.ate` (o motor só manda `limite` quando o trecho cabe nele).
// A conta da placa (pad, casa, vão) é a mesma de services/motor/motor/etapas/montagem/texto_caixas.caixa_placar.
// props:
//   total: 10 (obrigatório)        marcos: [8.5, 13.1, ...] instante (s do filme) em que o contador passa a 1, 2, 3...
//   tempo: { de: 3.4, ate: 61.0, limite: 60 }  (opcional) sem `limite` conta para cima; com ele mostra o que falta
//   mostra: "tudo" (padrão: contador e relógio na mesma placa) | "contador" | "relogio". O motor manda duas camadas, o contador
//           à esquerda e o relógio à direita: os dois cantos do topo ficam fora de onde o rosto de quem fala costuma estar
//   lado: "direita" (padrão) | "esquerda" | "centro"      y: topo da placa em px (topo da zona segura + 8)
//   tam: corpo do número em px (84)      cor: "ambar" (padrão) | "vermelho" | "#hex"      som: true toca um toque em cada item
import { cor as corDe } from "../blocos_comum.js";

export function medidas(p, W, ZONA) {
  const tam = Math.max(56, Math.round(p.tam ?? 84));
  const padH = Math.round(tam * 0.3), padV = Math.round(tam * 0.2), casa = Math.round(tam * 0.54), barra = Math.round(tam * 0.3);
  const nDig = String(Math.max(1, Math.round(p.total ?? 1))).length;
  const temCont = p.mostra !== "relogio";
  const wCont = temCont ? nDig * 2 * casa + barra : 0;
  const temTempo = p.mostra !== "contador" && !!(p.tempo && Number.isFinite(+p.tempo.de) && Number.isFinite(+p.tempo.ate) && +p.tempo.ate > +p.tempo.de);
  const tamT = Math.round(tam * 0.72), casaT = Math.round(tamT * 0.54), ptsT = Math.round(tamT * 0.3);
  const longo = temTempo && Math.max(+p.tempo.limite || 0, +p.tempo.ate - +p.tempo.de) >= 600;
  const wTempo = temTempo ? (longo ? 4 : 3) * casaT + ptsT : 0;
  const vao = temTempo && temCont ? Math.round(tam * 0.36) : 0;
  const w = padH * 2 + wCont + vao + wTempo, h = tam + padV * 2;
  const zE = ZONA.esquerda + 8, zD = W - ZONA.direita - 8;
  const x = p.lado === "esquerda" ? zE : p.lado === "centro" ? Math.round((zE + zD - w) / 2) : zD - w;
  const y = Math.round(p.y ?? ZONA.topo + 8);
  return { tam, padH, padV, casa, barra, nDig, wCont, temCont, temTempo, tamT, casaT, ptsT, longo, wTempo, vao, w, h, x, y };
}

export const relogio = (s, longo) => {
  const n = Math.max(0, Math.round(s)), m = Math.floor(n / 60), r = String(n % 60).padStart(2, "0");
  return `${longo ? String(m).padStart(2, "0") : m}:${r}`;
};

export default function placar(ctx, c) {
  const { el, tl, EASE, W, ZONA, prog, ease } = ctx;
  const p = c.props;
  const g = medidas(p, W, ZONA);
  const total = Math.max(1, Math.round(p.total ?? 1));
  const marcos = (p.marcos ?? []).map(Number).filter(Number.isFinite).sort((a, b) => a - b).slice(0, total);
  const cor = corDe(p.cor === "vermelho" ? "#FF1A1A" : p.cor, "#F5B84D");
  const CREME = "#F4EFE4";
  const placa = el("div", "mk-chip mk-placar-placa", c.el, { position: "absolute", left: g.x + "px", top: g.y + "px", width: g.w + "px", height: g.h + "px",
    boxSizing: "border-box", background: "rgba(14,14,16,0.86)", borderRadius: "12px", borderLeft: `6px solid ${cor}`,
    boxShadow: "0 14px 36px rgba(0,0,0,0.35)" });
  // cada algarismo na sua casa de largura fixa: o número troca e nada anda
  const casa = (pai, x, w, tam, corTxt, classe) => el("div", classe, pai, { position: "absolute", left: x + "px", top: "0", width: w + "px", height: g.h + "px",
    lineHeight: g.h + "px", textAlign: "center", font: `400 ${tam}px "Anton"`, color: corTxt, whiteSpace: "nowrap" });
  let atual = null, dAtual = [];
  if (g.temCont) {
    const cont = el("div", "mk-placar-cont", placa, { position: "absolute", left: g.padH + "px", top: "0", width: g.wCont + "px", height: g.h + "px" });
    atual = el("div", "", cont, { position: "absolute", left: "0", top: "0", width: g.nDig * g.casa + "px", height: g.h + "px", transformOrigin: "50% 55%" });
    dAtual = Array.from({ length: g.nDig }, (_, i) => casa(atual, i * g.casa, g.casa, g.tam, cor, "mk-placar-n"));
    casa(cont, g.nDig * g.casa, g.barra, g.tam, "rgba(244,239,228,0.55)", "mk-placar-b").textContent = "/";
    String(total).split("").forEach((d, i) => { casa(cont, g.nDig * g.casa + g.barra + i * g.casa, g.casa, g.tam, CREME, "mk-placar-t").textContent = d; });
  }
  let dTempo = null;
  if (g.temTempo) {
    const x0 = g.padH + g.wCont + g.vao;
    if (g.temCont) el("div", "", placa, { position: "absolute", left: x0 - Math.round(g.vao / 2) - 1 + "px", top: Math.round(g.h * 0.22) + "px", width: "3px",
      height: Math.round(g.h * 0.56) + "px", background: "rgba(244,239,228,0.28)", borderRadius: "2px" });
    // o relógio é menor que o contador: desce o que falta para as duas linhas de base ficarem na mesma altura
    const rel = el("div", "mk-placar-rel", placa, { position: "absolute", left: x0 + "px", top: (g.temCont ? Math.round((g.tam - g.tamT) * 0.4) : 0) + "px", width: g.wTempo + "px",
      height: g.h + "px" });
    const nMin = g.longo ? 2 : 1;
    dTempo = [];
    let x = 0;
    for (let i = 0; i < nMin; i++) { dTempo.push(casa(rel, x, g.casaT, g.tamT, CREME, "mk-placar-r")); x += g.casaT; }
    casa(rel, x, g.ptsT, g.tamT, "rgba(244,239,228,0.7)", "mk-placar-p").textContent = ":"; x += g.ptsT;
    for (let i = 0; i < 2; i++) { dTempo.push(casa(rel, x, g.casaT, g.tamT, CREME, "mk-placar-r")); x += g.casaT; }
  }
  // entra descendo 14 px e sai subindo 12 px, sempre inteira (a máscara nunca recorta algarismo)
  tl.fromTo(placa, { opacity: 0, y: -14 }, { opacity: 1, y: 0, duration: 0.28, ease: EASE.chegada }, c.de);
  tl.to(placa, { opacity: 0, y: -12, duration: 0.22, ease: EASE.saida, immediateRender: false }, c.ate - 0.24);
  const soco = ease(EASE.chegadaForte ?? EASE.chegada);
  ctx.aCada((t) => {
    let n = 0;
    while (n < marcos.length && t >= marcos[n]) n++;
    const s = String(n).padStart(g.nDig, " ");
    dAtual.forEach((d, i) => { d.textContent = s[i] === " " ? "" : s[i]; });
    const k = n ? prog(t, marcos[n - 1], 0.2) : 1;
    if (atual) atual.style.transform = k < 1 ? `scale(${(1.28 - 0.28 * soco(k)).toFixed(4)})` : "none";
    if (dTempo) {
      const pas = Math.min(Math.max(t, +p.tempo.de), +p.tempo.ate) - +p.tempo.de;
      const lim = +p.tempo.limite;
      // para cima: segundos inteiros já passados; para baixo: o que falta, arredondado para cima (só mostra 0:00 no fim do tempo)
      const txt = relogio(lim > 0 ? Math.ceil(Math.max(0, lim - pas) - 1e-6) : Math.floor(pas + 1e-6), g.longo).replace(":", "");
      dTempo.forEach((d, i) => { d.textContent = txt[i]; });
    }
  });
  if (p.som && g.temCont) marcos.forEach((m) => ctx.cue(m, "chip", -16));
  const sel = `[data-id="${c.id}"] .mk-placar-placa`;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: c.de + 0.3, ate: c.ate - 0.3 });
  ctx.exigir({ tipo: "legenda-clara", alvo: `[data-id="${c.id}"] ${g.temCont ? ".mk-placar-t" : ".mk-placar-r"}`, de: c.de + 0.3, ate: c.ate - 0.3, minimo: 0.5 });
  if (c.ate - c.de > 1.2) ctx.exigir({ tipo: "parado", alvo: sel, de: c.de + 0.32, ate: c.ate - 0.3 });
}
