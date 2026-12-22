// EMOJI NA PALAVRA (22/12/2026): entra na palavra dita com um pulo (sobe esticado, passa do tamanho, assenta amassado),
// leve giro, sombra macia que encosta quando ele pousa, respiro contínuo e saída rápida. Arte do acervo da casa
// (assets/elementos/emojis, Fluent Emoji MIT e Noto Emoji Apache 2.0; licenças em assets/elementos/LICENCAS.md).
// Reforça a ideia da frase; nunca substitui a palavra. Linguagem séria não usa (quem decide é o motor).
// props:
//   imagem: "assets/elementos/emojis/fogo.svg"      (obrigatório)
//   x, y: centro em fração da tela (0.5, 0.35)      tamanho: largura em fração da tela (0.24)
//   entrada: "pulo" (padrão) | "queda" | "giro"     giro: inclinação de pouso em graus (sorteada, -9 a 9)     semente: n
import { mola } from "../blocos_comum.js";
import { rasterizar, figura, sementeDe, saiEm } from "../elementos_comum.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.emoji;

const MOLAS = { pulo: { k: 340, c: 15, fim: 0.8 }, queda: { k: 360, c: 16, fim: 0.8 }, giro: { k: 230, c: 19, fim: 0.8 } };

export default async function emoji(ctx, c) {
  const { W, H, semente } = ctx;
  const p = c.props, rnd = semente(sementeDe(p, c));
  const w = W * (p.tamanho ?? 0.24);
  let tela;
  try { tela = await rasterizar(p.imagem, w * 2); } catch (e) { console.error(`emoji: ${e.message ?? "imagem não carregou"}`); return; }
  const fig = figura(ctx, c.el, tela, { cx: W * (p.x ?? 0.5), cy: H * (p.y ?? 0.35), w: tela.width / 2, classe: "mk-el-emoji", origem: "50% 82%" });
  const entrada = MOLAS[p.entrada] ? p.entrada : "pulo";
  const M = MOLAS[entrada];
  const lado = rnd() < 0.5 ? -1 : 1;
  const pouso = Number.isFinite(p.giro) ? p.giro : lado * (4 + rnd() * 5);
  const fase = rnd() * Math.PI * 2;
  ctx.aCada((t) => {
    const a = t - c.de, k = mola(a, M);
    const v = (mola(a + 0.012, M) - mola(a - 0.012, M)) / 0.024;             // velocidade: estica subindo, amassa voltando
    const s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai);
    const vivo = Math.min(1, Math.max(0, (a - 0.5) / 0.3));
    const resp = Math.sin((a / 1.5) * Math.PI * 2 + fase) * vivo;
    const estica = Math.max(-0.12, Math.min(0.16, v * 0.016));
    let x = 0, y = 0, giro = pouso, tam = Math.max(0, k);
    if (entrada === "pulo") { y = (1 - k) * fig.h * 0.55; giro = pouso + (1 - k) * -26 * lado; }
    else if (entrada === "queda") { y = (1 - k) * -H * 0.16; tam = 0.7 + 0.3 * k; giro = pouso + (1 - k) * 14 * lado; }
    else giro = pouso + (1 - k) * -170 * lado;
    fig.mover({ x, y: y + resp * fig.h * 0.018 + s * fig.h * 0.12, giro: giro + resp * 1.8 + s * 10 * lado,
      sx: tam * (1 - estica * 0.8) * (1 - s * 0.85), sy: tam * (1 + estica) * (1 - s * 0.85),
      alfa: Math.min(1, a * 22 + 0.02) * (1 - s * s), altura: Math.max(0, Math.min(1, 1 - k)) + s * 0.5 });
  });
  ctx.cue(c.de, "chip", -12);
  if (c.ate - c.de > 1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-emoji`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
