// MINIMAPA DA ROTA: interface de jogo da casa por cima do mundo real (conceito em docs/referencias/formato-vida-em-jogo-matcreates.md;
// técnica, nunca a marca do jogo). Chip escuro translúcido no canto de cima à direita, dentro da zona segura: uma linha com os
// pontos da rota (nomes curtos), o ponto atual pulsando em vermelho Aba 71, um traço vermelho que avança entre os pontos e o
// horário em JetBrains Mono embaixo. É o "você está aqui" do dia: o espectador sabe onde a história está sem ninguém dizer.
//
// props:
//   pontos: ["RIACHÃO", "COITÉ", "VALENTE"]   3 a 4 nomes curtos (caixa alta; o nome encolhe para caber)
//   atual: índice do ponto onde a história está (0)
//   progresso: 0 a 1, quanto do caminho do ponto atual até o seguinte já foi feito (0)
//   hora: "11:41" (opcional)        etapa: true mostra "ETAPA 2/3" à direita da hora
//   anterior: { atual, progresso }  o traço sai daqui (bloco anterior) e anda até o novo ponto em 0,7 s; sem ele, sai do ponto atual
//   entrada: true (desliza da direita em 0,3 s)    saida: true (sai para a direita em 0,2 s)
//   (o motor desliga entrada/saída entre dois blocos colados com rota: o mapa fica no ar e só o traço anda)
//
// Movimento com motivo: entrar orienta (0,3 s, expo.out), o traço anda (dá o retorno do avanço), o pulso diz "aqui".
// Tudo é função de t (timeline pausada + ctx.aCada), então preview e render saem iguais.
export default function minimapa(ctx, c) {
  const { el, tl, EASE, W, ZONA, prog, ease, semente } = ctx;
  const p = c.props;
  const VERMELHO = "#E5231B";   // o mesmo vermelho da palavra-chave da legenda cinética
  const nomes = (p.pontos ?? []).map((x) => String(x).trim().toLocaleUpperCase("pt-BR")).filter(Boolean).slice(0, 4);
  if (nomes.length < 2) return;
  const N = nomes.length;
  const atual = Math.max(0, Math.min(N - 1, Math.round(+p.atual || 0)));
  const progresso = Math.max(0, Math.min(1, +p.progresso || 0));
  const alvo = Math.min(N - 1, atual + (atual < N - 1 ? progresso : 0));   // posição do traço em "pontos" (1,4 = 40% de COITÉ a VALENTE)
  const ant = p.anterior ? Math.max(0, Math.min(N - 1, (+p.anterior.atual || 0) + (+p.anterior.progresso || 0))) : atual;
  const entra = p.entrada !== false, sai = p.saida !== false;

  // caixa: 320 x 124 encostada no canto de cima à direita da zona segura, com 16 px de folga
  const CW = 320, CH = 124, PAD = 20;
  const x0 = W - ZONA.direita - 16 - CW, y0 = ZONA.topo + 16;
  const chip = el("div", "mk-chip mk-minimapa", c.el, {
    position: "absolute", left: x0 + "px", top: y0 + "px", width: CW + "px", height: CH + "px", boxSizing: "border-box",
    // alfa 0,74: lê sobre fundo claro (cinza ~80 sob texto branco, contraste ~8:1) e fica abaixo do limite de texto do QA (200/255)
    background: "rgba(11,11,12,0.74)", borderRadius: "14px", border: "1px solid rgba(241,235,226,0.16)",
    boxShadow: "0 10px 28px rgba(0,0,0,0.22)", overflow: "hidden",
  });
  el("div", "", chip, { position: "absolute", left: "0", top: "0", bottom: "0", width: "5px", background: VERMELHO });   // assinatura Aba 71
  const dentro = el("div", "", chip, { position: "absolute", inset: "0" });

  // trilho: x dos pontos dentro da caixa
  const LX = PAD + 10, RX = CW - PAD - 6, LY = 30;
  const xs = nomes.map((_, k) => LX + ((RX - LX) * k) / (N - 1));
  const xDe = (pos) => { const k = Math.min(N - 2, Math.floor(pos)); return xs[k] + (xs[k + 1] - xs[k]) * (pos - k); };
  el("div", "", dentro, { position: "absolute", left: LX + "px", top: LY - 2 + "px", width: RX - LX + "px", height: "4px", borderRadius: "2px",
    background: "repeating-linear-gradient(90deg, rgba(241,235,226,0.42) 0 10px, transparent 10px 16px)" });
  const traco = el("div", "", dentro, { position: "absolute", left: LX + "px", top: LY - 3 + "px", width: "0px", height: "6px", borderRadius: "3px", background: VERMELHO });
  const ponta = el("div", "", dentro, { position: "absolute", top: LY - 7 + "px", width: "14px", height: "14px", marginLeft: "-7px", borderRadius: "50%",
    background: "#FFFFFF", boxShadow: `0 0 0 3px ${VERMELHO}` });

  // pontos: aceso (já passou), apagado (ainda não) e o atual, com o anel do pulso
  const pontos = xs.map((x) => {
    const g = el("div", "", dentro, { position: "absolute", left: x - 9 + "px", top: LY - 9 + "px", width: "18px", height: "18px" });
    const anel = el("div", "", g, { position: "absolute", inset: "0", borderRadius: "50%", border: `3px solid ${VERMELHO}`, boxSizing: "border-box", opacity: "0" });
    const bola = el("div", "", g, { position: "absolute", inset: "0", borderRadius: "50%", boxSizing: "border-box", border: "3px solid rgba(241,235,226,0.85)", background: "#141416" });
    return { anel, bola };
  });

  // nomes: o 1º encosta à esquerda, o último à direita, os do meio centrados no ponto; corpo único que caiba sem encostar
  const regua = document.createElement("canvas").getContext("2d");
  const larg = (t, px) => { regua.font = `800 ${px}px Inter`; return regua.measureText(t).width * 1.04 + t.length * px * 0.04; };
  let px = 22;
  const cabe = (q) => {
    const caixas = nomes.map((t, k) => { const w = larg(t, q); const a = k === 0 ? xs[k] - 9 : k === N - 1 ? xs[k] + 9 - w : xs[k] - w / 2; return [a, a + w]; });
    return caixas.every(([a, b], k) => a >= PAD - 4 && b <= CW - PAD + 4 && (k === 0 || a - caixas[k - 1][1] >= 10));
  };
  while (px > 16 && !cabe(px)) px--;
  const rotulos = nomes.map((t, k) => {
    const s = el("div", "mk-minimapa-nome", dentro, { position: "absolute", top: LY + 16 + "px", font: `800 ${px}px/1 'Inter'`, letterSpacing: "0.04em",
      whiteSpace: "nowrap", color: k === atual ? "#FFFFFF" : "rgba(241,235,226,0.62)" });
    s.textContent = t;
    const w = larg(t, px);
    s.style.left = (k === 0 ? xs[k] - 9 : k === N - 1 ? xs[k] + 9 - w : xs[k] - w / 2).toFixed(1) + "px";
    return s;
  });

  // hora em mono (decodifica na entrada, como o HUD) e a etapa
  let hora = null;
  if (p.hora) {
    hora = el("div", "mk-leg mk-minimapa-hora", dentro, { position: "absolute", left: PAD + "px", top: CH - 46 + "px", font: "700 30px/1 'JetBrains Mono'",
      letterSpacing: "0.02em", color: "#FFFFFF", whiteSpace: "nowrap" });
    hora.textContent = String(p.hora);
    hora.dataset.i = String(c.de + (entra ? 0.3 : 0));
    hora.dataset.f = String(c.ate - (sai ? 0.2 : 0));
  }
  if (p.etapa !== false) {
    const e = el("div", "mk-minimapa-etapa", dentro, { position: "absolute", right: PAD - 2 + "px", top: CH - 40 + "px", font: "700 19px/1 'JetBrains Mono'",
      letterSpacing: "0.08em", color: "rgba(241,235,226,0.7)", whiteSpace: "nowrap" });
    e.textContent = `ETAPA ${atual + 1}/${N}`;
  }

  // entrada: a caixa se abre da direita para a esquerda (recorte) enquanto o conteúdo desliza 36 px; nada sai da caixa,
  // então nada passa da zona segura nem no 1º quadro. Saída 0,2 s, mais curta, para a direita.
  if (entra) {
    tl.fromTo(chip, { clipPath: "inset(0% 0% 0% 100% round 14px)" }, { clipPath: "inset(0% 0% 0% 0% round 14px)", duration: 0.3, ease: EASE.chegada }, c.de);
    tl.fromTo(dentro, { x: 36 }, { x: 0, duration: 0.3, ease: EASE.chegada }, c.de);
    ctx.cue(c.de, "chip", -14);
  }
  if (sai) {
    tl.to(chip, { clipPath: "inset(0% 0% 0% 100% round 14px)", duration: 0.2, ease: EASE.saida, immediateRender: false }, c.ate - 0.2);
    tl.to(dentro, { x: 28, duration: 0.2, ease: EASE.saida, immediateRender: false }, c.ate - 0.2);
  }

  // o traço anda de `ant` até `alvo` depois que o mapa abriu; o pulso fica no ponto em que o traço está (até o atual)
  const anda = ease("power2.inOut");
  const t0 = c.de + (entra ? 0.22 : 0.05), DUR = 0.7;
  const r = semente(String(p.hora ?? "").length * 13 + atual * 7 + 1);
  const glifos = "0123456789";
  const lixo = hora ? Array.from({ length: 8 }, () => [...hora.textContent].map((ch) => (/\d/.test(ch) ? glifos[Math.floor(r() * 10)] : ch)).join("")) : [];
  ctx.aCada((t) => {
    const k = prog(t, t0, DUR);
    const pos = ant + (alvo - ant) * anda(k);
    const xp = xDe(Math.max(0, Math.min(N - 1, pos)));
    traco.style.width = Math.max(0, xp - LX).toFixed(1) + "px";
    ponta.style.left = xp.toFixed(1) + "px";
    ponta.style.opacity = Math.abs(pos - Math.round(pos)) < 0.02 ? "0" : "1";      // pousado num ponto: o ponto já diz tudo
    const aqui = Math.min(atual, Math.floor(pos + 1e-6));
    const fase = ((t - c.de) % 1.0 + 1.0) % 1.0;                                     // 1 pulso por segundo
    pontos.forEach(({ anel, bola }, j) => {
      const aceso = j <= pos + 1e-6;
      bola.style.background = aceso ? VERMELHO : "#141416";
      bola.style.borderColor = aceso ? "#FFFFFF" : "rgba(241,235,226,0.85)";
      if (j === aqui) {
        anel.style.opacity = (0.75 * (1 - fase)).toFixed(3);
        anel.style.transform = `scale(${(1 + 1.3 * fase).toFixed(3)})`;
        bola.style.transform = `scale(${(1 + 0.12 * Math.max(0, 1 - fase * 4)).toFixed(3)})`;
      } else { anel.style.opacity = "0"; bola.style.transform = "none"; }
    });
    rotulos.forEach((s, j) => { s.style.color = j === aqui ? "#FFFFFF" : "rgba(241,235,226,0.62)"; });
    if (hora) {
      const d = prog(t, c.de + 0.04, 0.26);
      hora.textContent = !entra || d >= 1 ? String(p.hora) : lixo[Math.floor(d * 7.99)];
    }
  });

  const sel = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-minimapa`, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-minimapa-nome`, de: c.de + (entra ? 0.3 : 0), ate: c.ate - (sai ? 0.2 : 0) });
  if (hora) ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-minimapa-hora`, de: c.de + (entra ? 0.3 : 0), ate: c.ate - (sai ? 0.2 : 0), minimo: 0.5 });
  ctx.exigir({ tipo: "parado", alvo: `${sel} .mk-minimapa`, de: c.de + (entra ? 0.32 : 0), ate: c.ate - (sai ? 0.22 : 0) });
}
