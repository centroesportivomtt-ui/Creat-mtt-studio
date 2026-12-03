// CARTÃO DE RELÓGIO: tela preta com a hora em dígitos de relógio digital em vermelho neon e uma linha de apoio abaixo
// ("03:00" / "às três da manhã"). Formato "problema que é dom" (docs/referencias/formato-criativo-demais-guilhermeleal.md),
// com a identidade da creat.MTT: preto #0B0B0B, vermelho Aba 71 #E5231B no brilho, creme #F4EFE4 no apoio.
// Dígitos na fonte monoespaçada do kit (JetBrains Mono 700, nada baixado); atrás de cada algarismo, o "8" apagado em
// vinho escuro, como os segmentos de um relógio de verdade. O brilho é text-shadow em camadas (núcleo claro, vermelho
// perto e halo largo); um halo atrás do mostrador "acende" com uma piscada curta, sem mexer na opacidade dos dígitos.
// Os dígitos VIRAM: contador rápido que para no valor, da esquerda para a direita, em 0,4 s (um valor por quadro).
// O apoio entra quando o último dígito para. Saída: corte seco. Tudo é função de t (render por seek).
// props:
//   hora: "03:00"          texto do mostrador (algarismos e separadores; até 8 caracteres)
//   apoio: "às três da manhã"   linha de apoio abaixo (vazio = sem apoio)
//   vira: 0.4              duração da virada dos dígitos em s (0 = já parados)
const PRETO = "#0B0B0B", VERMELHO = "#E5231B", CREME = "#F4EFE4";
const NUCLEO = "#FF4A3D";   // o neon tem o núcleo mais claro que o vermelho da casa; o brilho é o Aba 71
const BRILHO = `0 0 3px #FF9A90, 0 0 12px ${NUCLEO}, 0 0 30px rgba(229,35,27,0.85), 0 0 64px rgba(229,35,27,0.55)`;

function desenho(texto, fonte, ls) {
  const g = document.createElement("canvas").getContext("2d");
  g.font = fonte;
  if (ls) g.letterSpacing = ls;
  const m = g.measureText(texto);
  return { w: m.width, asc: m.actualBoundingBoxAscent, desc: Math.max(0, m.actualBoundingBoxDescent), fa: m.fontBoundingBoxAscent, fd: m.fontBoundingBoxDescent };
}

export default function cartao_relogio(ctx, c) {
  const { el, tl, EASE, W, H, ZONA } = ctx;
  const p = c.props;
  const hora = String(p.hora ?? "03:00").trim().slice(0, 8);
  const apoio = p.apoio == null ? "" : String(p.apoio).trim();
  const vira = Math.max(0, p.vira ?? 0.4);
  const n = hora.length;

  el("div", "mk-cr-placa", c.el, { position: "absolute", inset: "0", background: PRETO });

  // 1) corpo: o mostrador enche a largura útil centrada em x 540 (mono: avanço igual por caractere)
  const cx = W / 2;
  const meia = Math.min(cx - ZONA.esquerda, W - ZONA.direita - cx) - 24;   // folga para o brilho perto
  const fonte = (px) => `700 ${px}px "JetBrains Mono"`;
  const m100 = desenho("8".repeat(n), fonte(100));
  const px = Math.floor(Math.min(p.tamanho ?? 300, (2 * meia) / (m100.w / 100)));
  const md = desenho("8".repeat(n), fonte(px));
  const adv = md.w / n;
  const altD = md.asc + md.desc;
  const pxA = 58;
  const mA = apoio ? desenho(apoio, `500 ${pxA}px Inter`, "0.01em") : null;
  const vao = apoio ? Math.round(px * 0.3) : 0;
  const altA = mA ? mA.asc + mA.desc : 0;
  const zonaAlt = H - ZONA.topo - ZONA.base;
  const topo = Math.round(ZONA.topo + (zonaAlt - (altD + vao + altA)) / 2 - zonaAlt * 0.04);   // um pouco acima do meio
  const xD = Math.round(cx - md.w / 2);
  const bo = (px - (md.fa + md.fd)) / 2 + md.fa;

  // halo atrás do mostrador (radial, sem texto): acende com piscada curta no 1º décimo de segundo
  const halo = el("div", "mk-cr-halo", c.el, { position: "absolute", left: (xD - px * 0.5) + "px", top: (topo - px * 0.55) + "px",
    width: (md.w + px) + "px", height: (altD + px * 1.1) + "px",
    background: "radial-gradient(closest-side, rgba(229,35,27,0.30), rgba(229,35,27,0.10) 55%, rgba(229,35,27,0) 100%)" });

  // 2) mostrador: caixa do desenho (o checar mede esta caixa); cada caractere numa coluna fixa, com o "8" apagado atrás
  const pd = 10;
  const dig = el("div", "mk-leg mk-cr-dig", c.el, { position: "absolute", left: (xD - pd) + "px", top: (topo - pd) + "px",
    width: (md.w + 2 * pd) + "px", height: (altD + 2 * pd) + "px", color: NUCLEO });
  dig.dataset.i = c.de; dig.dataset.f = c.ate;
  const base = { position: "absolute", top: (pd + md.asc - bo) + "px", width: adv + "px", textAlign: "center",
    font: fonte(px), lineHeight: "1", whiteSpace: "pre" };
  const colunas = [...hora].map((ch, i) => {
    const ehDig = /[0-9]/.test(ch);
    const x = pd + i * adv;
    if (ehDig) el("span", "mk-cr-apagado", dig, { ...base, left: x + "px", color: "#36100C" }).textContent = "8";
    const s = el("span", "", dig, { ...base, left: x + "px", color: NUCLEO, textShadow: BRILHO });
    s.textContent = ch;
    return { s, ch, ehDig, alvo: ehDig ? +ch : null };
  });

  // 3) virada: cada dígito mostra alvo+k (k quadros até parar) e para no valor; o 1º para em ~0,22 s, o último em `vira`
  const digitos = colunas.filter((x) => x.ehDig);
  digitos.forEach((d, j) => { d.para = c.de + vira * (0.55 + 0.45 * (j + 1) / digitos.length); });
  // cada casa gira no limite dela, como um relógio: dezena depois de ":" vai até 5; dezena da hora ("03:00"), até 2
  colunas.forEach((d, i) => { if (d.ehDig) d.base = hora[i - 1] === ":" ? 6 : (i === 0 && /^\d\d:/.test(hora) ? 3 : 10); });
  const fps = ctx.fps || 30;
  ctx.aCada((t) => {
    for (const d of digitos) {
      const k = t < c.de || t >= d.para ? 0 : Math.ceil((d.para - t) * fps - 1e-6);
      const v = String((d.alvo + k) % Math.max(d.base, d.alvo + 1));
      if (d.s.textContent !== v) d.s.textContent = v;
    }
    // o halo acende: 0 -> 1 -> 0,45 -> 1 nos 4 primeiros quadros (a luz chega antes, os dígitos já estão inteiros)
    const q = Math.floor((t - c.de) * fps + 1e-6);
    halo.style.opacity = (q <= 0 ? 0.35 : q === 1 ? 1 : q === 2 ? 0.45 : 1).toFixed(2);
  });

  // 4) apoio: entra quando o último dígito para (sobe 12 px em 0,2 s, sem fade: nasce inteiro)
  let lin = null;
  const tApoio = c.de + vira;
  if (mA) {
    const xA = Math.round(cx - mA.w / 2);
    const yA = topo + altD + vao;
    const boA = (pxA - (mA.fa + mA.fd)) / 2 + mA.fa;
    lin = el("div", "mk-leg mk-cr-apoio", c.el, { position: "absolute", left: (xA - 6) + "px", top: (yA - 6) + "px",
      width: (mA.w + 12) + "px", height: (altA + 12) + "px", color: CREME });
    el("span", "", lin, { position: "absolute", left: "6px", top: (6 + mA.asc - boA) + "px", font: `500 ${pxA}px 'Inter'`, lineHeight: "1",
      letterSpacing: "0.01em", color: CREME, whiteSpace: "nowrap" }).textContent = apoio;
    lin.dataset.i = tApoio; lin.dataset.f = c.ate;
    tl.set(lin, { opacity: 0 }, Math.max(0, c.de - 0.02));
    tl.set(lin, { opacity: 1 }, tApoio);
    tl.fromTo(lin, { y: 12 }, { y: 0, duration: 0.2, ease: EASE.chegada, immediateRender: false }, tApoio);
  }

  ctx.cue(c.de, "embaralha", -10);
  ctx.cue(c.de + vira, "risco", -8);
  const sel = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-cr-dig`, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-cr-dig`, de: c.de, ate: c.ate, minimo: 0.2 });   // núcleo ~0,26
  ctx.exigir({ tipo: "parado", alvo: `${sel} .mk-cr-dig`, de: c.de, ate: c.ate });
  if (lin) {
    ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-cr-apoio`, de: tApoio, ate: c.ate });
    ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-cr-apoio`, de: c.de, ate: c.ate, minimo: 0.5 });
  }
}
