// LOCAL DA LOJA: o "letreiro de chegada" quando a fala nomeia um lugar. Mini GPS circular com as ruas REAIS em volta do
// ponto (mesmos dados do gps_cidade), um pino que cai com quique e pulso, selo de ordem ("3ª LOJA"), o nome gigante letra por
// letra, endereço que se escreve e uma frase de assinatura opcional em serifa itálica dourada. Overlay transparente (alfa).
//
// props:
//   dados: { ruas: [...], lojas: { chave: [x,y] } }   (o mesmo bloco do gps_cidade; metros, x leste, y sul)
//   chave: "br"                      ponto central do mini mapa
//   selo: "3ª LOJA"   nome: "LOJA DA BR"   endereco: "ROD. LOMANTO JÚNIOR · BR-324"   cidade: "RIACHÃO DO JACUÍPE · BA"
//   assinatura: "onde tudo começou"  (opcional)
//   y: 0.17                          topo do bloco (fração da altura; nunca acima da zona segura)
//   raio_m: 320                      raio do mini mapa em metros
// Tudo é função de t (ctx.aCada).
export default function local_loja(ctx, c) {
  const { el, W, H, ZONA, clamp, prog } = ctx;
  const p = c.props, D = p.dados || { ruas: [], lojas: {} };
  const VERMELHO = "#E5231B", AMARELO = "#FDBD02", CREME = "241,235,226";
  const up = (s) => String(s ?? "").toLocaleUpperCase("pt-BR");
  const cv = el("canvas", "mk-local", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px" });
  cv.width = W; cv.height = H; const g = cv.getContext("2d");
  const centro = D.lojas[p.chave] || [0, 0];
  const R_M = +(p.raio_m ?? 320), RP = 150;                    // raio em metros e em px
  const top0 = Math.max(ZONA.topo + 10, (p.y ?? 0.17) * H);
  const MX = W / 2, MY = top0 + RP;                            // centro do mini mapa
  const ruas = (D.ruas || []).map((w) => { const q = []; for (let i = 0; i < w.p.length; i += 2) q.push([w.p[i], w.p[i + 1]]); return { c: w.c, br: !!w.br, q }; })
    .filter((w) => w.q.some(([x, y]) => Math.hypot(x - centro[0], y - centro[1]) < R_M * 1.6));
  const nome = up(p.nome), selo = up(p.selo), end = up(p.endereco), cid = up(p.cidade), ass = String(p.assinatura || "");
  const ease = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);
  const back = (x) => { x = clamp(x, 0, 1); const s = 1.9; return 1 + (s + 1) * Math.pow(x - 1, 3) + s * Math.pow(x - 1, 2); };
  const rr = (x, y, w, h, r) => { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); };
  // tamanho do nome: cabe em 900 px
  g.font = "900 140px 'Montserrat'"; let FS = 140;
  while (g.measureText(nome).width > W - ZONA.esquerda - ZONA.direita - 40 && FS > 70) { FS -= 4; g.font = `900 ${FS}px 'Montserrat'`; }

  ctx.aCada((t) => {
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
    if (t < c.de || t > c.ate) return;
    const u = t - c.de, dur = c.ate - c.de;
    const sai = prog(t, c.ate - 0.35, 0.35), vis = 1 - sai;
    // véu escuro no topo (leitura do texto em cena clara), suave, sem caixa
    const veu = g.createLinearGradient(0, 0, 0, top0 + 2 * RP + 520);
    veu.addColorStop(0, `rgba(0,0,0,${0.62 * vis * ease(u / 0.3)})`); veu.addColorStop(0.75, `rgba(0,0,0,${0.38 * vis * ease(u / 0.3)})`); veu.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = veu; g.fillRect(0, 0, W, top0 + 2 * RP + 520);

    // ---- mini mapa circular ----
    const em = ease(u / 0.35) * vis;
    if (em > 0) {
      g.save(); g.globalAlpha = em; g.translate(MX, MY);
      const esc = 0.85 + 0.15 * back(u / 0.45); g.scale(esc, esc);
      g.beginPath(); g.arc(0, 0, RP, 0, Math.PI * 2); g.fillStyle = "rgba(11,11,12,0.88)"; g.fill();
      g.save(); g.clip();
      const k = RP / R_M, rot = -0.25 + 0.12 * u;            // gira devagar: vivo
      const cr = Math.cos(rot), sr = Math.sin(rot);
      for (const passo of [4, 3, 2, 1, 0]) for (const w of ruas) {
        if (w.c !== passo) continue;
        g.beginPath();
        w.q.forEach(([x, y], i) => { const dx = (x - centro[0]) * k, dy = (y - centro[1]) * k; const X = dx * cr - dy * sr, Y = dx * sr + dy * cr; i ? g.lineTo(X, Y) : g.moveTo(X, Y); });
        g.lineWidth = w.br ? 7 : [7, 5, 4, 2.6, 1.8][w.c]; g.strokeStyle = w.br ? "rgba(245,184,77,0.85)" : `rgba(${CREME},${[0.5, 0.45, 0.4, 0.28, 0.18][w.c]})`;
        g.lineCap = "round"; g.stroke();
      }
      // anéis de pulso no ponto
      for (let j = 0; j < 2; j++) { const f = ((u * 0.9 + j * 0.5) % 1); g.beginPath(); g.arc(0, 0, 14 + 90 * f, 0, Math.PI * 2); g.strokeStyle = `rgba(229,35,27,${0.7 * (1 - f) * prog(t, c.de + 0.55, 0.2)})`; g.lineWidth = 4; g.stroke(); }
      g.restore();
      g.beginPath(); g.arc(0, 0, RP, 0, Math.PI * 2); g.strokeStyle = VERMELHO; g.lineWidth = 6; g.stroke();
      // pino: cai de cima e quica no centro
      const qp = prog(t, c.de + 0.25, 0.45), py = -260 * (1 - back(qp));
      if (qp > 0) {
        g.translate(0, py);
        g.fillStyle = "rgba(0,0,0,0.35)"; g.beginPath(); g.ellipse(0, -py + 4, 18 * qp, 6 * qp, 0, 0, Math.PI * 2); g.fill();
        g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(-8, -16, -30, -30, -30, -54); g.arc(0, -54, 30, Math.PI, 0); g.bezierCurveTo(30, -30, 8, -16, 0, 0); g.closePath();
        g.fillStyle = VERMELHO; g.fill(); g.strokeStyle = "#FFFFFF"; g.lineWidth = 5; g.stroke();
        g.beginPath(); g.arc(0, -54, 11, 0, Math.PI * 2); g.fillStyle = "#FFFFFF"; g.fill();
      }
      g.restore();
    }
    let y = MY + RP + 34;
    // ---- selo ----
    if (selo) {
      const sp = ease(prog(t, c.de + 0.35, 0.3)) * vis;
      g.save(); g.globalAlpha = sp; g.font = "900 40px 'Inter'"; const tw = g.measureText(selo).width + selo.length * 5;
      g.translate(MX, y + 30); g.scale(0.7 + 0.3 * back(prog(t, c.de + 0.35, 0.35)), 0.7 + 0.3 * back(prog(t, c.de + 0.35, 0.35)));
      g.fillStyle = AMARELO; rr(-tw / 2 - 22, -30, tw + 44, 60, 30); g.fill();
      g.fillStyle = "#0B0B0C"; g.textAlign = "center"; g.textBaseline = "middle"; g.letterSpacing = "5px"; g.fillText(selo, 2.5, 2); g.restore();
      y += 84;
    }
    // ---- nome, letra por letra (sobe com leve giro) ----
    g.save(); g.font = `900 ${FS}px 'Montserrat'`; g.textBaseline = "alphabetic";
    const larg = g.measureText(nome).width; let x = MX - larg / 2; const base = y + FS * 0.82;
    [...nome].forEach((ch, i) => {
      const lp = prog(t, c.de + 0.45 + i * 0.035, 0.35), e = back(lp), w = g.measureText(ch).width;
      if (lp <= 0) { x += w; return; }
      g.save(); g.globalAlpha = clamp(lp * 2, 0, 1) * vis; g.translate(x + w / 2, base + (1 - e) * 70 + sai * 40); g.rotate((1 - e) * 0.25);
      g.lineJoin = "round"; g.lineWidth = 14; g.strokeStyle = "rgba(0,0,0,0.55)"; g.strokeText(ch, -w / 2, 0);
      g.fillStyle = "#FFFFFF"; g.fillText(ch, -w / 2, 0); g.restore(); x += w;
    });
    g.restore();
    y = base + 34;
    // ---- endereço (escreve) ----
    if (end) {
      const n = Math.floor(end.length * clamp((u - 0.9) / 0.6, 0, 1));
      g.save(); g.globalAlpha = vis; g.font = "900 40px 'Inter'"; g.textAlign = "center"; g.textBaseline = "top"; g.letterSpacing = "2px";
      const txt = end.slice(0, n); const tw = g.measureText(end).width;
      if (n > 0) {
        g.fillStyle = VERMELHO; g.beginPath(); g.arc(MX - tw / 2 - 26, y + 21, 10, 0, Math.PI * 2); g.fill();
        g.lineWidth = 8; g.strokeStyle = "rgba(0,0,0,0.6)"; g.lineJoin = "round"; g.textAlign = "left";
        g.strokeText(txt, MX - tw / 2, y); g.fillStyle = "#FFFFFF"; g.fillText(txt, MX - tw / 2, y);
      }
      g.restore(); y += 56;
    }
    if (cid) {
      const cp = ease(prog(t, c.de + 1.3, 0.4)) * vis;
      g.save(); g.globalAlpha = 0.85 * cp; g.font = "500 30px 'Inter'"; g.textAlign = "center"; g.textBaseline = "top"; g.letterSpacing = "6px";
      g.lineWidth = 6; g.strokeStyle = "rgba(0,0,0,0.55)"; g.strokeText(cid, MX, y); g.fillStyle = `rgb(${CREME})`; g.fillText(cid, MX, y); g.restore(); y += 52;
    }
    if (ass) {
      const ap = ease(prog(t, c.de + 1.55, 0.5)) * vis;
      g.save(); g.globalAlpha = ap; g.font = "italic 400 78px 'Instrument Serif'"; g.textAlign = "center"; g.textBaseline = "top";
      g.translate(MX, y + (1 - ap) * 20); g.lineWidth = 8; g.strokeStyle = "rgba(0,0,0,0.5)"; g.strokeText(ass, 0, 0);
      g.fillStyle = "#D9B45A"; g.fillText(ass, 0, 0); g.restore();
    }
  });
}
