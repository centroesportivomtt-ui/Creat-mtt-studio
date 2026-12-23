// PALAVRA NA TELA: palavra ou frase curta condensada em caixa alta POR CIMA DA CENA, no terço de baixo ("FALTA DE FOCO").
// Formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md), com a identidade da casa:
// Anton (a condensada pesada do kit) em creme #F4EFE4 com sombra dura preta (sem halo), ou vermelho Aba 71 com contorno
// creme fino (o mesmo da chave da legenda cinética, que lê sobre parede vermelha).
// O desenho das letras mira 9% da altura da tela (~173 px); frase que não cabe na largura útil quebra em 2 linhas
// equilibradas antes de encolher. Bloco centrado na zona segura (x 510), centro em y 0,70, sempre acima de y 1480.
// Movimento: corte seco (inteira no 1º quadro) + escala 1,08 -> 1 em 0,12 s; pousa parada; sai em corte seco.
// props:
//   texto: "FALTA DE FOCO"     1 a 2 linhas ("|" força a quebra: "FALTA DE|FOCO")
//   cor: "creme" (padrão) | "vermelho" | "#hex"
//   contorno: "#hex"   23/12, filme do olhar de hoje: a cor e o contorno que o motor mediu no fundo (montagem/rostos.py, `cor_do_impacto`)
//             saem como vieram, com o contorno grosso; sem ele, o contorno de sempre
//   y: centro do bloco em fração da altura (0.70)       altura: alvo da altura das letras em fração da tela (0.09)
//   fonte: corte de assets/fonts/fontes.json (22/12, par tipográfico do filme); sem ela, a Anton. A altura das letras é a mesma
import { corte, fonteCss } from "../fontes.js";
import { solta } from "../sentido.js";
import { cssLeitura, cssEstilo, tracoEstilo, contornoPara, corLegivel } from "../destaque.js";

const CREME = "#F4EFE4", VERMELHO = "#E5231B";
const LUM = { creme: 0.5, vermelho: 0.15 };
const ENTRA = 1.08;   // escala do 1º quadro

function desenho(texto, px, F) {
  const g = document.createElement("canvas").getContext("2d");
  g.font = F ? fonteCss(F, px) : `${px}px Anton`;
  const m = g.measureText(texto);
  return { w: m.width, asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
}

// melhor quebra em 2 linhas: a que deixa a linha mais larga menor (`semSolta`: nunca um artigo ou preposição sozinho na linha)
function emDuas(txt, F, semSolta) {
  const ps = txt.split(/\s+/);
  let melhor = [txt];
  let wMin = semSolta ? 1e6 : Infinity;      // sem jeito de não deixar uma sozinha: fica numa linha só, menor
  for (let k = 1; k < ps.length; k++) {
    const a = ps.slice(0, k).join(" "), b = ps.slice(k).join(" ");
    const w = Math.max(desenho(a, 100, F).w, desenho(b, 100, F).w) + (semSolta && (solta(a) || solta(b)) ? 1e6 : 0);
    if (w < wMin) { wMin = w; melhor = [a, b]; }
  }
  return melhor;
}

export default function palavra_tela(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const F = corte(p.fonte);
  const cru = String(p.texto ?? "FALTA DE FOCO").trim().toUpperCase();
  const corNome = p.cor ?? "creme";
  const cor = corNome === "vermelho" ? VERMELHO : corNome === "creme" ? CREME : corNome;
  const L = ZONA.esquerda + 14, R = W - ZONA.direita - 14;
  const cx = (L + R) / 2, larg = R - L;

  // 1) corpo: 9% da altura no desenho; quebra em 2 linhas antes de encolher abaixo de 80% do alvo
  const r100 = desenho("H", 100, F);
  const alvo = Math.floor(((p.altura ?? 0.09) * H) / ((r100.asc + r100.desc) / 100));
  // cabe já com o soco de entrada (escala 1,08): nem o 1º quadro sai da zona segura
  const cabe = (linhas) => Math.floor(Math.min(...linhas.map((s) => (larg * 0.98) / ENTRA / (desenho(s, 100, F).w / 100))));
  let linhas = cru.includes("|") ? cru.split("|").map((s) => s.trim()).filter(Boolean).slice(0, 2) : [cru];
  if (linhas.length === 1 && cabe(linhas) < alvo * 0.8 && /\s/.test(cru)) linhas = emDuas(cru, F, !!p.contorno);
  const px = Math.min(alvo, cabe(linhas));
  const ms = linhas.map((s) => desenho(s, px, F));

  // 2) empilha pelo desenho (entrelinha ótica de 10% do corpo) e centra em y, preso na zona segura
  const pd = Math.round(px * 0.05);
  const medido = /^#[0-9a-f]{6}$/i.test(p.contorno ?? "") ? p.contorno : null;
  const CT = { contorno: medido ? 0.12 : 0.09, sombra: "nenhuma" };
  const vao = Math.round(px * 0.1) + (F || medido ? tracoEstilo(px, CT) : 0);   // com fonte própria o vão também conta o contorno das duas linhas
  const alt = ms.reduce((s, m) => s + m.asc + m.desc, 0) + vao * (ms.length - 1);
  let topo = Math.round(H * (p.y ?? 0.7) - alt / 2);
  topo = Math.max(ZONA.topo + 16, Math.min(topo, H - ZONA.base - 16 - alt - Math.round(px * 0.06)));   // a sombra também fica dentro
  const bloco = el("div", "mk-pt-bloco", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px",
    transformOrigin: `${cx}px ${topo + alt / 2}px` });
  // 16/12 (fecho da onda 7; revisão: o aviso de contraste da v9 não sumia): o vermelho com contorno creme de 3 px media 1,04:1
  // no quadro real de 38,8 s (camada real "NA SACOLA: ABRAÇO", vermelho) e 1,81:1 sobre camisa clara: o creme fino some na luz
  // e o vermelho fica direto na cena. Agora o contorno de LEITURA da legenda (destaque.js, cssLeitura: traço por baixo + brilho
  // denso da mesma cor) em toda cor: preto para o creme, o vermelho e o âmbar (contornoPara), branco para cor escura de marca;
  // e a tinta que chega a 4,8:1 contra ele (corLegivel: o vermelho #E5231B vira #EC241C, mesmo tom). A sombra dura fica por baixo.
  const contorno = medido ?? contornoPara(/^#[0-9a-f]{6}$/i.test(cor) ? cor : CREME);
  const tinta = corLegivel(cor, contorno);
  // com fonte própria o corpo varia muito (a larga sai menor): o contorno tem piso de 4 px para fora, senão some na cena clara
  const leitura = F || medido ? cssEstilo(px, contorno, CT) : cssLeitura(px, contorno);
  const sombra = `${leitura.textShadow}, 0 ${Math.round(px * 0.05)}px 0 ${medido ?? "rgba(11,11,11,0.92)"}`;
  const extra = F || medido ? {} : { WebkitTextStroke: leitura.WebkitTextStroke, paintOrder: leitura.paintOrder };
  let y = topo;
  ms.forEach((m, i) => {
    const bo = (px - (m.fa + m.fd)) / 2 + m.fa;
    const x = Math.round(cx - m.w / 2);
    const ln = el("div", "mk-display mk-pt-linha", bloco, { position: "absolute", left: (x - pd) + "px", top: (y - pd) + "px",
      width: (m.w + 2 * pd) + "px", height: (m.asc + m.desc + 2 * pd) + "px", color: tinta });
    el("span", "", ln, { position: "absolute", left: pd + "px", top: (pd + m.asc - bo) + "px", fontFamily: F ? F.familia : "Anton", ...(F ? { fontWeight: String(F.peso) } : {}), fontSize: px + "px",
      lineHeight: "1", letterSpacing: F ? "0" : "0.005em", color: tinta, textShadow: sombra, whiteSpace: "nowrap", ...extra }).textContent = linhas[i];
    ln.dataset.i = c.de + i * 0.001; ln.dataset.f = c.ate;
    y += m.asc + m.desc + vao;
  });

  // 3) corte seco + escala curta (nada nasce invisível)
  tl.fromTo(bloco, { scale: ENTRA }, { scale: 1, duration: 0.12, ease: EASE.chegadaForte, immediateRender: false }, c.de);

  ctx.cue(c.de, "risco", -6);
  const sel = `[data-id="${c.id}"] .mk-pt-linha`;
  ctx.exigir({ tipo: "seguro", alvo: sel, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: sel, de: c.de, ate: c.ate, minimo: medido ? 0.05 : LUM[corNome] ?? 0.15 });
  ctx.exigir({ tipo: "parado", alvo: sel, de: c.de + 0.14, ate: c.ate });
}
