// ADESIVO COLADO NA TELA (22/12/2026): figura recortada (PNG ou SVG com transparência; foto de catálogo em fundo branco liso
// perde o fundo) com contorno branco de adesivo. Entra como quem cola: vem de perto, girada, encosta pela borda de cima, bate
// na tela e assenta; a sombra larga vira sombra justa no contato. Sai descolando pela ponta.
// props:
//   imagem: caminho servido pelo kit (obrigatório)     x, y: centro em fração da tela (0.5, 0.35)
//   tamanho: lado maior em fração da largura (0.34)    contorno: px do contorno branco (3,4% do tamanho; 0 = sem)
//   corContorno: "#FFFFFF"     giro: graus de pouso (sorteado, 3 a 8)      brilho: true      semente: n
import { mola } from "../blocos_comum.js";
import { rasterizar, aparar, figura, sementeDe, saiEm, clamp, novaTela } from "../elementos_comum.js";
import { decidir, tirarBranco } from "./produto_palavra.js";
import { JANELAS } from "../janelas_elementos.js";

const JANELA = JANELAS.adesivo;

// recorte: com transparência fica como está; fundo branco liso sai; foto cheia vira adesivo de canto redondo (nunca a borda
// esfumada, que com contorno branco pareceria erro)
export function recortar(tela) {
  const { width: w, height: h } = tela, g = tela.getContext("2d", { willReadFrequently: true });
  const dados = g.getImageData(0, 0, w, h), modo = decidir(dados, w, h);
  if (modo === "nenhum") return aparar(tela);
  if (modo === "branco") { tirarBranco(dados, w, h); g.putImageData(dados, 0, 0); return aparar(tela); }
  const [t, gt] = novaTela(w, h);
  gt.beginPath(); gt.roundRect(0, 0, w, h, Math.min(w, h) * 0.09); gt.clip();
  gt.drawImage(tela, 0, 0);
  return t;
}

export default async function adesivo(ctx, c) {
  const { W, H, el, semente } = ctx;
  const p = c.props, rnd = semente(sementeDe(p, c));
  const lado = W * (p.tamanho ?? 0.34);
  let tela;
  try { tela = recortar(await rasterizar(p.imagem, lado * 2)); } catch (e) { console.error(`adesivo: ${e.message ?? "imagem não carregou"}`); return; }
  // aparado, o lado maior volta ao tamanho pedido (sem ampliar o arquivo além de 2x)
  const w = Math.min(lado * (tela.width / Math.max(tela.width, tela.height)), tela.width * 1.2);
  const fig = figura(ctx, c.el, tela, { cx: W * (p.x ?? 0.5), cy: H * (p.y ?? 0.35), w, classe: "mk-el-adesivo", origem: "50% 0%",
    contorno: p.contorno ?? Math.max(8, lado * 0.034), corContorno: p.corContorno ?? "#FFFFFF", forcaSombra: 0.5 });
  const sinal = rnd() < 0.5 ? -1 : 1, pouso = Number.isFinite(p.giro) ? p.giro : sinal * (3 + rnd() * 5);
  const M = { k: 420, c: 27, fim: 0.6 };
  // luz de vinil que atravessa a figura depois de colada, recortada pela forma dela
  let luz = null;
  if (p.brilho !== false) {
    const url = `url(${fig.arte.toDataURL("image/png")})`;
    luz = el("div", "", fig.caixa, { position: "absolute", inset: "0", mixBlendMode: "screen", WebkitMaskImage: url, maskImage: url, WebkitMaskSize: "100% 100%",
      maskSize: "100% 100%", background: "linear-gradient(108deg, rgba(255,255,255,0) 40%, rgba(255,255,255,0.5) 50%, rgba(255,255,255,0) 60%)", backgroundSize: "300% 100%", opacity: "0" });
  }
  ctx.aCada((t) => {
    const a = t - c.de, k = mola(a, M), longe = clamp(1 - k);
    const bate = a > 0.13 && a < 0.33 ? Math.sin(((a - 0.13) / 0.2) * Math.PI) : 0;          // amassa no contato
    const s = saiEm((t - (c.ate - JANELA.sai)) / JANELA.sai);
    fig.mover({ y: -longe * fig.h * 0.16 - s * fig.h * 0.12, giro: pouso + longe * 13 * sinal - s * 16 * sinal,
      sx: (1 + longe * 0.55) * (1 + bate * 0.035) * (1 + s * 0.12), sy: (1 + longe * 0.55) * (1 - bate * 0.045) * (1 + s * 0.12),
      extra: `perspective(1400px) rotateX(${(longe * 38 - s * 48).toFixed(2)}deg)`, alfa: Math.min(1, a * 16 + 0.05) * (1 - s), altura: Math.max(longe, s) });
    if (luz) {
      const r = clamp((a - 0.42) / 0.5);
      luz.style.backgroundPosition = `${(100 - r * 100).toFixed(2)}% 0`;
      luz.style.opacity = r > 0 && r < 1 ? "1" : "0";
    }
  });
  ctx.cue(c.de, "chip", -11);
  if (c.ate - c.de > 1) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-el-adesivo`, de: c.de + JANELA.entra, ate: c.ate - JANELA.sai });
}
