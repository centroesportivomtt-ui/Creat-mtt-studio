// CARTÃO TIPOGRÁFICO: tela cheia em creme, opaca, com a frase-tese construída em partes empilhadas.
// Técnica estudada em docs/referencias/formato-tipografia-cinetica-chamadegui.md (item 5), com a identidade da creat.MTT:
// creme #E9E4D8, vermelho Aba 71 #E5231B, Anton em caixa alta. O cartão ENCHE a tela: a parte de maior peso ocupa a
// largura útil da zona segura (~82%) e as outras têm metade do corpo dela, no mínimo 96 px. Bloco centrado.
// Cada parte entra por máscara de baixo para cima em 0,22 s; a 1ª já está à vista no 1º quadro da camada (nunca um
// cartão creme vazio). O que pousou fica parado (regra "parado" da casa).
// props:
//   partes: ["CRIATIVIDADE", "É SOLUÇÃO", "DE PROBLEMAS"]   1 a 4 partes, uma por linha; "*EQUIPE*" marca a de maior
//           peso (sem marca, é a última)
//   tempos: [t0, t1, ...]  tempos ABSOLUTOS de entrada de cada parte (ex.: transcrição). A 1ª é puxada para o início da
//           camada. Sem tempos, as partes entram a cada 0,45 s no máximo (a frase fica inteira e parada mais tempo)
//   cor: "vermelho" (#E5231B, padrão) | "preto" (#0B0B0C) | "#hex"
//   assinatura: true (ou qualquer texto, compatibilidade) = a marca OFICIAL pequena no rodapé (~240 px, vetor, sem caixa);
//               o cartão é creme, então vai a versão escura (logo_creatMTT_studio_escuro.svg). logoAssinatura troca o arquivo.
//               Regra do dono (02/12/2026): marca nunca em quadrado de cor e nunca parada: entra com deslize curto e respira.
//   alinhar: "centro" (padrão) | "esquerda" (escada editorial na margem da casa)
//   saida: "corte" (padrão, corte seco no c.ate) | "wipe" (as linhas sobem e somem, e a placa sobe com uma faixa
//          vermelha na borda, revelando o plano de baixo: nenhuma letra é cortada ao meio)
//   y: centro vertical do bloco em fração da altura (padrão: centro da zona segura)
//   maior: corpo máximo da parte de maior peso em px (360)
import { lerMarca, svgDaMarca, formasDaMarca, MARCA_ESCURA } from "../marca.js";
const CREME = "#E9E4D8";
const VERMELHO = "#E5231B";
const CORES = { vermelho: VERMELHO, preto: "#0B0B0C" };   // âmbar sobre creme não passa no contraste: fica de fora

export default async function cartao_tipo(ctx, c) {
  const { el, tl, EASE, W, H, ZONA, medir } = ctx;
  const p = c.props;
  const cruas = (p.partes ?? ["CRIATIVIDADE", "É SOLUÇÃO", "DE PROBLEMAS"]).slice(0, 4).map((s) => String(s).trim());
  let peso = cruas.findIndex((s) => /^\*.+\*$/.test(s));
  const partes = cruas.map((s) => s.replace(/^\*(.+)\*$/, "$1").toUpperCase());
  const n = partes.length;
  if (peso < 0) peso = n - 1;
  const cor = CORES[p.cor ?? "vermelho"] ?? p.cor;
  const centro = (p.alinhar ?? "centro") !== "esquerda";

  // placa creme opaca (entra no overlay com alfa também: é o cartão, não o fundo)
  el("div", "mk-cartao-placa", c.el, { position: "absolute", inset: "0", background: CREME });

  // 1) corpos: a de maior peso enche a largura útil; as outras têm metade dela (mínimo 96 px), sempre cabendo
  const esq = centro ? ZONA.esquerda + 10 : ZONA.margem;
  const larg = W - ZONA.direita - 10 - esq;                 // até x 950 (coluna de botões)
  const cabe = partes.map((s) => Math.floor((larg / medir(s, "Anton", 100)) * 100 * 0.97));   // 3% de folga para o tranco
  const tam = partes.map(() => 0);
  tam[peso] = Math.min(p.maior ?? 360, cabe[peso]);
  partes.forEach((_, i) => { if (i !== peso) tam[i] = Math.min(cabe[i], Math.max(96, Math.round(tam[peso] * 0.5))); });

  // 2) entrelinhamento ÓTICO medido no desenho das letras (lição de 01/12: acento e cedilha não encostam):
  //    do pé da letra (ou da cedilha) até o topo da letra seguinte (ou do acento) = ~2% + 6% dos corpos + 8 px.
  const g = document.createElement("canvas").getContext("2d");
  const met = partes.map((s, i) => {
    g.font = `${tam[i]}px Anton`;
    const m = g.measureText(s);
    const bo = (tam[i] - (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent)) / 2 + m.fontBoundingBoxAscent; // linha de base numa caixa de line-height 1
    return { w: m.width, asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), bo };
  });
  const pad = (i) => Math.round(tam[i] * 0.04);   // folga da máscara em volta do desenho
  const base = [];
  met.forEach((m, i) => { base[i] = i === 0 ? m.asc : base[i - 1] + met[i - 1].desc + Math.round(0.02 * tam[i - 1] + 0.06 * tam[i] + 8) + m.asc; });
  const altura = base[n - 1] + met[n - 1].desc;

  const yc = p.y != null ? H * p.y : (ZONA.topo + (H - ZONA.base)) / 2;
  const topoBloco = Math.round(yc - altura / 2);
  const bloco = el("div", "", c.el, { position: "absolute", left: esq + "px", top: topoBloco + "px", width: larg + "px", height: altura + "px" });
  const linhas = partes.map((s, i) => {
    const m = met[i], pd = pad(i);
    const xl = centro ? (larg - m.w) / 2 : 0;
    // caixa = do topo do acento ao pé da cedilha (+ folga): é ela que a máscara recorta e que o checar mede
    const ln = el("div", "mk-display mk-cartao-linha", bloco, { position: "absolute", left: (xl - pd) + "px", top: (base[i] - m.asc - pd) + "px",
      width: (m.w + 2 * pd) + "px", height: (m.asc + m.desc + 2 * pd) + "px", color: cor });
    const tx = el("span", "", ln, { position: "absolute", left: pd + "px", top: (pd + m.asc - m.bo) + "px", fontSize: tam[i] + "px", lineHeight: "1", letterSpacing: "0" });
    tx.textContent = s;
    return ln;
  });

  // 3) tempos de entrada: a 1ª parte começa 0,1 s ANTES da camada: no 1º quadro ela já está inteira à vista
  //    (com 0,05 s o acento de "VOCÊ" ainda estava recortado no 1º quadro: lia-se "VOCE")
  const a = c.de - 0.1, b = Math.max(a, c.ate - 0.6);
  const passo = n > 1 ? Math.min(0.45, (b - a) / (n - 1)) : 0;
  const tempos = partes.map((_, i) => p.tempos?.[i] ?? a + i * passo);
  tempos[0] = Math.min(tempos[0], a);
  for (let i = 1; i < n; i++) tempos[i] = Math.max(tempos[i], tempos[i - 1] + 0.08);

  // 4) entrada: máscara de baixo para cima (clip-path) em 0,22 s + a linha sobe 16% por dentro da máscara (expo.out:
  //    em 3 quadros a palavra já está 80% visível; nada nasce invisível por muito tempo)
  const oculto = "inset(100% -4% 0% -4%)", aberto = "inset(0% -4% 0% -4%)";
  linhas.forEach((ln, i) => {
    tl.set(ln, { clipPath: oculto, yPercent: 16 }, Math.max(0, Math.min(c.de, tempos[i]) - 0.02));
    tl.fromTo(ln, { clipPath: oculto, yPercent: 16 }, { clipPath: aberto, yPercent: 0, duration: 0.22, ease: EASE.chegada, immediateRender: false }, tempos[i]);
  });
  // a parte de maior peso pesa: o bloco dá um tranco de 1,5% e volta (comprimir e assentar), sem mexer depois
  if (n > 1) tl.fromTo(bloco, { scale: 1.015, transformOrigin: centro ? "50% 50%" : "0% 50%" }, { scale: 1, duration: 0.24, ease: EASE.chegadaForte, immediateRender: false }, tempos[peso]);

  // 5) assinatura no rodapé: a marca oficial pequena (vetor em linha, transparente), dentro da zona segura.
  //    Entra com deslize curto (18 px, 0,3 s) e respira 1,00 <-> 1,02 até o fim (nunca parada).
  let rod = null;
  if (p.assinatura) {
    const mk = await lerMarca(p.logoAssinatura ?? MARCA_ESCURA);
    const LA = p.larguraAssinatura ?? 240;   // 240: o STUDIO fica com ~12 px de altura, legível no celular (juiz de arte, 02/12)
    const { svg } = svgDaMarca(mk, formasDaMarca(mk), LA);
    const hA = mk.caixa.h * (LA / mk.caixa.w);
    rod = el("div", "mk-cartao-assina", c.el, { position: "absolute", left: ZONA.margem + "px", top: Math.round(H - ZONA.base - 24 - hA) + "px",
      width: LA + "px", height: hA + "px", transformOrigin: "0% 50%", background: "none" });
    rod.dataset.fonte = "svg-oficial";
    rod.appendChild(svg);
    const tA = tempos[0] + 0.1, respira = tA + 0.3;
    tl.fromTo(rod, { opacity: 0, x: -18 }, { opacity: 1, x: 0, duration: 0.3, ease: EASE.chegada, immediateRender: false }, tA);
    ctx.aCada((t) => {
      const esc = t < respira ? 1 : 1 + 0.01 * (1 - Math.cos(((t - respira) / 1.8) * Math.PI * 2));
      svg.style.transform = `scale(${esc.toFixed(5)})`;
      svg.style.transformOrigin = "0% 50%";
    });
  }

  // 6) saída: corte seco (a camada some no c.ate) ou wipe desenhado: as linhas sobem e fecham a máscara (0,12 s, de baixo
  //    para cima), e só então a placa sobe em 0,2 s com uma faixa vermelha presa na borda. Saída mais rápida que a entrada.
  const dSai = 0.2, dLinha = 0.12;
  if (p.saida === "wipe") {
    const tLin = c.ate - dSai - dLinha - 0.02 * (n - 1);
    linhas.slice().reverse().forEach((ln, k) => {
      tl.to(ln, { clipPath: "inset(0% -4% 100% -4%)", yPercent: -16, duration: dLinha, ease: EASE.saida, immediateRender: false }, tLin + k * 0.02);
    });
    if (rod) tl.to(rod, { opacity: 0, duration: dLinha, ease: "none", immediateRender: false }, tLin);
    const faixa = el("div", "mk-cartao-faixa", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: "44px", background: VERMELHO, display: "none" });
    tl.set(faixa, { display: "none" }, c.de);
    tl.set(faixa, { display: "block" }, c.ate - dSai);
    tl.fromTo(faixa, { y: H - 44 }, { y: -44, duration: dSai, ease: EASE.saida, immediateRender: false }, c.ate - dSai);
    tl.fromTo(c.el, { clipPath: "inset(0% 0% 0% 0%)" }, { clipPath: "inset(0% 0% 100% 0%)", duration: dSai, ease: EASE.saida, immediateRender: false }, c.ate - dSai);
  }

  ctx.cue(tempos[0], "chip", -12);
  ctx.cue(tempos[peso], "impacto", -10);
  const fimSeguro = p.saida === "wipe" ? c.ate - dSai - dLinha - 0.02 * n : c.ate;
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-cartao-linha`, de: c.de, ate: fimSeguro });
  if (p.assinatura) ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-cartao-assina`, de: c.de, ate: c.ate });
}
