// GPS DA CIDADE: o mapa REAL da cidade (ruas do OpenStreetMap, projetadas em metros) visto em perspectiva, com a câmera
// voando atrás do carro, a rota vermelha se desenhando pelas ruas de verdade e as lojas marcadas por colunas de luz.
// Irmão do gps_rota (painel com malha inventada): aqui nada é inventado, a malha e os pontos vêm das coordenadas das
// próprias gravações (metadado do celular) e da base aberta do OpenStreetMap (ODbL; crédito na tela quando o mapa aparece).
//
// props:
//   dados: { ruas: [{c, p:[x0,y0,x1,y1...], br?}], pernas: [[x,y,...], ...], lojas: { chave: [x,y] } }
//          x = metros para leste, y = metros para o sul, a partir do centro das lojas. c = classe (0 rodovia ... 4 serviço).
//   lojas: [{ chave: "principal", num: "1", nome: "LOJA PRINCIPAL", aparece: 0.4 }]   aparece = s desde o início da camada
//   camera: [{ u: 0, alvo: [x,y] | "carro", escala: 0.55, rumo: 0, inclina: 52 }]  u = s desde o início; entre chaves a
//          câmera desliza com suavização (nunca para: o último trecho continua andando devagar)
//   rota:   [{ u: 0, p: 0 }, { u: 2, p: 1 }]   p de 0 a N pernas (1 = chegou na 2a loja, 2 = chegou na 3a)
//   hud:    { titulo: "ROTA SUPER KAL", horas: [{ u: 0, h: "17:49" }, { u: 3, h: "17:57" }] }   horas = horário REAL das tomadas
//   logo:   caminho do SVG oficial (entra animado, sem caixa); logo_u: [entra, sai] em s
//   rodape: "MAPA © OPENSTREETMAP"   (crédito da base, obrigatório pela licença)
//   saida: true    entrada: true
// Tudo é função de t (ctx.aCada): preview e render saem iguais.
export default function gps_cidade(ctx, c) {
  const { el, W, H, ZONA, clamp, prog } = ctx;
  const p = c.props;
  const D = p.dados || { ruas: [], pernas: [], lojas: {} };
  const VERMELHO = "#E5231B", AMARELO = "#FDBD02";
  const dur = c.ate - c.de;

  const cv = el("canvas", "mk-gps-cidade", c.el, { position: "absolute", left: "0", top: "0", width: W + "px", height: H + "px" });
  cv.width = W; cv.height = H;
  const g = cv.getContext("2d");

  // ---------- grão fixo (semente), deslocado por quadro ----------
  const grao = document.createElement("canvas"); grao.width = 256; grao.height = 256;
  { const gg = grao.getContext("2d"), im = gg.createImageData(256, 256); let s = 12345;
    for (let i = 0; i < im.data.length; i += 4) { s = (s * 1103515245 + 12345) >>> 0; const v = (s >>> 24); im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 14; }
    gg.putImageData(im, 0, 0); }

  // ---------- rota: pernas viram uma polilinha só, com distância acumulada; p (0..N) mapeia em metros ----------
  const pernas = D.pernas.map((arr) => { const pts = []; for (let i = 0; i < arr.length; i += 2) pts.push([arr[i], arr[i + 1]]); return pts; });
  const pts = [], marcos = [0];
  pernas.forEach((pp, k) => { (k ? pp.slice(1) : pp).forEach((q) => pts.push(q)); });
  const acum = [0];
  for (let k = 1; k < pts.length; k++) acum.push(acum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
  { let s = 0; pernas.forEach((pp) => { for (let k = 1; k < pp.length; k++) s += Math.hypot(pp[k][0] - pp[k - 1][0], pp[k][1] - pp[k - 1][1]); marcos.push(s); }); }
  const TOTAL = acum[acum.length - 1] || 1;
  const metros = (pv) => { const k = clamp(Math.floor(pv), 0, pernas.length - 1); const f = clamp(pv - k, 0, 1); return marcos[k] + (marcos[k + 1] - marcos[k]) * f; };
  const em = (s) => { s = clamp(s, 0, TOTAL); let k = 1; while (k < acum.length - 1 && acum[k] < s) k++;
    const u = (s - acum[k - 1]) / Math.max(1e-6, acum[k] - acum[k - 1]);
    return [pts[k - 1][0] + (pts[k][0] - pts[k - 1][0]) * u, pts[k - 1][1] + (pts[k][1] - pts[k - 1][1]) * u]; };

  // ---------- chaves (câmera, rota, horas) ----------
  const suave = (x) => x * x * (3 - 2 * x);
  const chave = (lista, u, campo, lerp) => {
    if (!lista?.length) return null;
    if (u <= lista[0].u) return lista[0][campo];
    for (let i = 1; i < lista.length; i++) if (u <= lista[i].u) {
      const a = lista[i - 1], b = lista[i], f = suave((u - a.u) / Math.max(1e-6, b.u - a.u));
      return lerp(a[campo], b[campo], f);
    }
    return lista[lista.length - 1][campo];
  };
  const lerpN = (a, b, f) => a + (b - a) * f;
  const rotaP = (u) => chave(p.rota, u, "p", lerpN) ?? 0;

  // ---------- projeção em perspectiva (câmera atrás do alvo, olhando para ele) ----------
  const CX = W / 2, CY = H * 0.56, DIST = 1400;
  let cam = null;
  const montaCam = (alvo, escala, rumo, inclina) => {
    const a = inclina * Math.PI / 180, r = rumo * Math.PI / 180;
    cam = { tx: alvo[0], ty: alvo[1], cr: Math.cos(r), sr: Math.sin(r), ca: Math.cos(a), sa: Math.sin(a), Hc: DIST * Math.sin(a), Dc: DIST * Math.cos(a), F: escala * DIST };
  };
  // devolve [x, y, z] na tela; z = profundidade (m). altura h em metros (colunas de luz)
  const proj = (x, y, h = 0) => {
    const dx = x - cam.tx, dy = y - cam.ty;
    const xr = dx * cam.cr - dy * cam.sr, yr = -(dx * cam.sr + dy * cam.cr);   // yr = para frente (norte da tela)
    const vy = yr + cam.Dc, vz = h - cam.Hc;
    const z = vy * cam.ca - vz * cam.sa;
    const up = vy * cam.sa + vz * cam.ca;
    return [CX + cam.F * xr / z, CY - cam.F * up / z, z];
  };
  const NEAR = 60;

  // ---------- ruas ----------
  const LARG = [16, 11, 8, 5.5, 3.5], ALFA = [0.0, 0.36, 0.3, 0.2, 0.13];
  const ruas = D.ruas.map((w) => { const q = []; for (let i = 0; i < w.p.length; i += 2) q.push([w.p[i], w.p[i + 1]]); return { c: w.c, br: !!w.br, q }; });
  const desenhaRuas = (vis) => {
    for (const passo of [4, 3, 2, 1, 0]) for (const w of ruas) {
      if (w.c !== passo) continue;
      const br = w.br;
      g.beginPath(); let on = false, zm = 0, n = 0;
      for (const [x, y] of w.q) {
        const [sx, sy, z] = proj(x, y);
        if (z < NEAR) { on = false; continue; }
        if (!on) { g.moveTo(sx, sy); on = true; } else g.lineTo(sx, sy);
        zm += z; n++;
      }
      if (!n) continue;
      zm /= n;
      const esc = cam.F / zm;
      const nevoa = clamp(1.25 - zm / 4200, 0.12, 1);
      g.lineWidth = Math.max(1.2, LARG[w.c] * esc);
      g.strokeStyle = br ? `rgba(245,184,77,${0.62 * nevoa * vis})` : `rgba(241,235,226,${ALFA[w.c] * nevoa * vis})`;
      g.stroke();
    }
  };

  // ---------- rótulos de rodovia (BR-324): no ponto visível da rodovia mais perto do centro ----------
  const rotuloBR = (vis) => {
    let best = null;
    for (const w of ruas) if (w.br) for (const [x, y] of w.q) {
      const [sx, sy, z] = proj(x, y); if (z < NEAR) continue;
      if (sx < ZONA.esquerda + 80 || sx > W - ZONA.direita - 80 || sy < ZONA.topo + 160 || sy > H - ZONA.base - 40) continue;
      if (pinosTela.some(([px, py]) => Math.abs(px - sx) < 230 && Math.abs(py - sy) < 110)) continue;   // longe dos cartões das lojas
      const d = Math.abs(sx - CX) + Math.abs(sy - CY) * 0.5; if (!best || d < best.d) best = { sx, sy, d };
    }
    if (!best) return;
    g.save(); g.globalAlpha = vis; g.font = "900 30px 'Inter'"; const t = "BR-324", tw = g.measureText(t).width;
    g.fillStyle = "rgba(11,11,12,0.88)"; rr(best.sx - tw / 2 - 14, best.sy - 46, tw + 28, 44, 8); g.fill();
    g.strokeStyle = "rgba(245,184,77,0.9)"; g.lineWidth = 3; g.stroke();
    g.fillStyle = "#F5B84D"; g.textBaseline = "middle"; g.fillText(t, best.sx - tw / 2, best.sy - 23); g.restore();
  };
  const rr = (x, y, w, h, r) => { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); };

  // ---------- rota ----------
  const caminhoAte = (s0, s1) => {
    g.beginPath(); let on = false;
    const passo = 6;
    for (let s = s0; s <= s1 + 1e-6; s += passo) {
      const [x, y] = em(Math.min(s, s1)); const [sx, sy, z] = proj(x, y);
      if (z < NEAR) { on = false; continue; }
      if (!on) { g.moveTo(sx, sy); on = true; } else g.lineTo(sx, sy);
    }
  };
  const larguraEm = (s) => { const [x, y] = em(s); const z = proj(x, y)[2]; return cam.F / Math.max(z, NEAR); };

  // ---------- logo (vetor oficial, sem caixa; entra com subida e escala, sai com fade) ----------
  let logo = null;
  if (p.logo) {
    logo = el("img", "mk-gps-logo", c.el, { position: "absolute", left: "50%", top: ZONA.topo + 8 + "px", height: "150px", width: "auto",
      transform: "translateX(-50%)", opacity: "0", filter: "drop-shadow(0 6px 18px rgba(0,0,0,0.55))" });
    logo.src = p.logo;
  }
  const lu = p.logo_u || [0.15, dur - 0.3];

  // ---------- HUD ----------
  const titulo = String(p.hud?.titulo ?? "").toLocaleUpperCase("pt-BR");
  const minutos = (s) => { const m = String(s ?? "").match(/(\d{1,2})\s*[:h]\s*(\d{2})/); return m ? +m[1] * 60 + +m[2] : null; };
  const horas = (p.hud?.horas || []).map((k) => ({ u: k.u, m: minutos(k.h) })).filter((k) => k.m != null);
  const fmt = (m) => { const v = ((Math.round(m) % 1440) + 1440) % 1440; return String(Math.floor(v / 60)).padStart(2, "0") + ":" + String(v % 60).padStart(2, "0"); };

  const pinosTela = [];
  const lojas = (p.lojas || []).map((l) => ({ ...l, xy: D.lojas[l.chave] })).filter((l) => l.xy);
  const entra = p.entrada !== false, sai = p.saida !== false;

  ctx.aCada((t) => {
    const u = t - c.de;
    const vis = (entra ? prog(t, c.de, 0.35) : 1) * (sai ? 1 - prog(t, c.ate - 0.3, 0.3) : 1);
    if (u < -1e-6 || t > c.ate + 1e-6) { cv.style.opacity = "0"; if (logo) logo.style.opacity = "0"; return; }
    cv.style.opacity = "1";
    const pv = rotaP(u), sCarro = metros(pv);
    const carro = em(sCarro);

    // câmera
    const k0 = p.camera?.[0] || { alvo: [0, 0], escala: 0.5, rumo: 0, inclina: 50 };
    const alvoDe = (k) => (k.alvo === "carro" ? carro : k.alvo || [0, 0]);
    let alvo = alvoDe(k0), escala = k0.escala, rumo = k0.rumo, incl = k0.inclina;
    const L = p.camera || [];
    if (L.length > 1) {
      let i = 1; while (i < L.length - 1 && u > L[i].u) i++;
      const a = L[i - 1], b = L[i];
      const f = u <= a.u ? 0 : u >= b.u ? 1 : suave((u - a.u) / Math.max(1e-6, b.u - a.u));
      const A = alvoDe(a), B = alvoDe(b);
      alvo = [A[0] + (B[0] - A[0]) * f, A[1] + (B[1] - A[1]) * f];
      escala = a.escala * Math.pow(b.escala / a.escala, f); rumo = a.rumo + (b.rumo - a.rumo) * f; incl = a.inclina + (b.inclina - a.inclina) * f;
      if (u > b.u) { const extra = (u - b.u); escala *= 1 + 0.02 * extra; rumo += 2.5 * extra; }   // nunca para
    }
    // empurrão lento contínuo (movimento sempre vivo)
    escala *= 1 + 0.025 * (u / Math.max(dur, 0.1));
    montaCam(alvo, escala, rumo, incl);

    // fundo
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    const fundo = g.createRadialGradient(CX, CY, 80, CX, CY, H * 0.85);
    fundo.addColorStop(0, "#1A1A1D"); fundo.addColorStop(1, "#070708");
    g.globalAlpha = vis; g.fillStyle = fundo; g.fillRect(0, 0, W, H); g.globalAlpha = 1;

    // ruas + rodovia
    desenhaRuas(vis);
    pinosTela.length = 0;

    // rota planejada (desenha de 0 até o fim em 0,7 s) e rota feita (até o carro)
    const des = 1 - Math.pow(1 - prog(t, c.de + 0.1, 0.7), 3);
    const wR = larguraEm(sCarro);
    g.lineCap = "round"; g.lineJoin = "round";
    if (des > 0) { caminhoAte(0, TOTAL * des); g.strokeStyle = `rgba(229,35,27,${0.35 * vis})`; g.lineWidth = Math.max(4, 9 * wR); g.stroke(); }
    if (sCarro > 0.5) {
      caminhoAte(0, sCarro);
      g.save(); g.shadowColor = "rgba(229,35,27,0.9)"; g.shadowBlur = 28;
      g.strokeStyle = VERMELHO; g.globalAlpha = vis; g.lineWidth = Math.max(7, 14 * wR); g.stroke(); g.restore();
      caminhoAte(0, sCarro); g.strokeStyle = `rgba(255,255,255,${0.75 * vis})`; g.lineWidth = Math.max(2, 3 * wR); g.stroke();
    }

    // lojas: coluna de luz + pino + cartão
    for (const l of lojas) {
      const ap = prog(t, c.de + (l.aparece ?? 0.3), 0.45);
      if (ap <= 0) continue;
      const [x, y] = l.xy;
      const base = proj(x, y), topo = proj(x, y, 70 * (1 - Math.pow(1 - ap, 3)));
      if (base[2] < NEAR) continue;
      const passou = sCarro >= metros(+(l.ordem ?? l.num) - 1) - 5;    // carro chegou (ou partiu) desta loja
      g.save(); g.globalAlpha = vis;
      const grad = g.createLinearGradient(base[0], base[1], topo[0], topo[1]);
      grad.addColorStop(0, passou ? "rgba(253,189,2,0.95)" : "rgba(229,35,27,0.95)"); grad.addColorStop(1, "rgba(229,35,27,0)");
      g.strokeStyle = grad; g.lineWidth = 10; g.beginPath(); g.moveTo(base[0], base[1]); g.lineTo(topo[0], topo[1]); g.stroke();
      // pulso no chão
      const fase = ((u * 1.25) % 1 + 1) % 1, esc = cam.F / base[2];
      g.strokeStyle = `rgba(229,35,27,${0.7 * (1 - fase)})`; g.lineWidth = 4;
      g.beginPath(); g.ellipse(base[0], base[1], (14 + 40 * fase) * esc * 2.2, (14 + 40 * fase) * esc * 2.2 * cam.ca * 0.9 + 2, 0, 0, Math.PI * 2); g.stroke();
      g.fillStyle = passou ? AMARELO : VERMELHO; g.strokeStyle = "#FFFFFF"; g.lineWidth = 5;
      g.beginPath(); g.arc(topo[0], topo[1], 16, 0, Math.PI * 2); g.fill(); g.stroke();
      // cartão (corpo >= 34 px; dentro da zona segura)
      const nome = String(l.nome).toLocaleUpperCase("pt-BR");
      g.font = "900 36px 'Inter'"; const tw = g.measureText(nome).width;
      const bw = tw + 30 + 58, bh = 60;
      // lado do cartão: "esq" / "dir" / "cima" (padrão); evita cartões de lojas vizinhas um em cima do outro
      let lado = l.lado || "auto";
      if (lado === "auto") {   // foge da loja vizinha mais perto na tela (vale com a câmera girando)
        let viz = null, dm = 1e9;
        for (const o of lojas) if (o !== l) { const q = proj(o.xy[0], o.xy[1]); const d = Math.hypot(q[0] - base[0], q[1] - base[1]); if (q[2] > NEAR && d < dm) { dm = d; viz = q; } }
        lado = viz && dm < 420 ? (viz[0] > base[0] ? "esq" : "dir") : "cima";
      }
      const bx0 = lado === "dir" ? topo[0] + 26 : lado === "esq" ? topo[0] - 26 - bw : topo[0] - bw / 2;
      const by0 = lado === "cima" ? topo[1] - 34 - bh : topo[1] - bh / 2;
      let bx = clamp(bx0, ZONA.esquerda + 6, W - ZONA.direita - bw - 6), by = clamp(by0, ZONA.topo + 170, H - ZONA.base - bh - 6);
      pinosTela.push([topo[0], topo[1]], [bx + bw / 2, by + bh / 2]);
      g.globalAlpha = vis * ap;
      g.fillStyle = "rgba(11,11,12,0.9)"; rr(bx, by, bw, bh, 12); g.fill();
      g.fillStyle = passou ? AMARELO : VERMELHO; rr(bx, by, 50, bh, 12); g.fill(); g.fillRect(bx + 38, by, 12, bh);
      g.textBaseline = "middle"; g.textAlign = "center";
      if (l.num) { g.fillStyle = passou ? "#0B0B0C" : "#FFFFFF"; g.font = "900 34px 'Inter'"; g.fillText(String(l.num), bx + 25, by + bh / 2 + 1); }
      else { g.fillStyle = passou ? "#0B0B0C" : "#FFFFFF"; g.beginPath(); g.arc(bx + 25, by + bh / 2, 8, 0, Math.PI * 2); g.fill(); }
      g.fillStyle = "#FFFFFF"; g.font = "900 36px 'Inter'"; g.textAlign = "left"; g.fillText(nome, bx + 64, by + bh / 2 + 1);
      g.restore();
    }

    rotuloBR(vis * clamp((u - 0.4) / 0.4, 0, 1));

    // carro: seta na ponta da rota, girando pela tangente projetada, com halo
    if (des > 0.2 || pv > 0) {
      const a = proj(...em(sCarro - 12)), b = proj(...em(sCarro + 12)), cc = proj(...carro);
      if (cc[2] > NEAR) {
        const ang = Math.atan2(b[1] - a[1], b[0] - a[0]) + Math.PI / 2;
        const fase = ((u * 1.6) % 1 + 1) % 1;
        g.save(); g.globalAlpha = vis; g.translate(cc[0], cc[1]);
        g.fillStyle = `rgba(229,35,27,${0.3 * (1 - fase)})`; g.beginPath(); g.arc(0, 0, 30 + 26 * fase, 0, Math.PI * 2); g.fill();
        g.rotate(ang); g.fillStyle = VERMELHO; g.strokeStyle = "#FFFFFF"; g.lineWidth = 5; g.lineJoin = "round";
        g.beginPath(); g.moveTo(0, -30); g.lineTo(22, 20); g.lineTo(0, 9); g.lineTo(-22, 20); g.closePath(); g.fill(); g.stroke();
        g.restore();
      }
    }

    // HUD do topo (abaixo do logo): título + hora real andando
    if (titulo || horas.length) {
      const y = ZONA.topo + 186;
      g.save(); g.globalAlpha = vis * prog(t, c.de + 0.2, 0.3);
      g.font = "900 30px 'Inter'"; g.textBaseline = "middle";
      const hs = horas.length ? fmt(chave(horas, u, "m", lerpN)) : "";
      g.font = "700 40px 'JetBrains Mono'"; const hw = hs ? g.measureText(hs).width : 0;
      g.font = "900 30px 'Inter'"; const twt = g.measureText(titulo).width + titulo.length * 3.6;
      const tot = 44 + twt + (hs ? 30 + hw : 0) + 28, x0 = CX - tot / 2;
      g.fillStyle = "rgba(11,11,12,0.82)"; rr(x0, y - 32, tot, 64, 32); g.fill();
      const fase = ((u * 1.25) % 1 + 1) % 1;
      g.fillStyle = VERMELHO; g.beginPath(); g.arc(x0 + 30, y, 9, 0, Math.PI * 2); g.fill();
      g.strokeStyle = `rgba(229,35,27,${0.8 * (1 - fase)})`; g.lineWidth = 3; g.beginPath(); g.arc(x0 + 30, y, 9 + 12 * fase, 0, Math.PI * 2); g.stroke();
      g.fillStyle = "#FFFFFF"; g.letterSpacing = "3.6px"; g.fillText(titulo, x0 + 48, y + 1); g.letterSpacing = "0px";
      if (hs) { g.font = "700 40px 'JetBrains Mono'"; g.fillStyle = AMARELO; g.fillText(hs, x0 + 48 + twt + 26, y + 2); }
      g.restore();
    }

    // crédito da base de mapa (licença ODbL)
    if (p.rodape !== false) {
      g.save(); g.globalAlpha = 0.55 * vis; g.font = "500 22px 'Inter'"; g.fillStyle = "#F1EBE2"; g.textAlign = "right"; g.textBaseline = "bottom";
      g.fillText(p.rodape || "MAPA © OPENSTREETMAP", W - ZONA.direita - 10, H - ZONA.base - 10); g.restore();
    }

    // grão
    g.save(); g.globalAlpha = vis; const ox = (Math.floor(u * 30) * 73) % 256, oy = (Math.floor(u * 30) * 151) % 256;
    g.fillStyle = g.createPattern(grao, "repeat"); g.translate(-ox, -oy); g.fillRect(ox, oy, W, H); g.restore();

    // logo
    if (logo) {
      const e = prog(t, c.de + lu[0], 0.5), s = 1 - prog(t, c.de + lu[1], 0.3);
      const ee = 1 - Math.pow(1 - e, 3);
      const pulso = 1 + 0.06 * Math.sin(Math.PI * clamp((t - c.de - lu[0] - 0.5) / 0.3, 0, 1));
      logo.style.opacity = (ee * s * vis).toFixed(3);
      logo.style.transform = `translateX(-50%) translateY(${((1 - ee) * 40).toFixed(1)}px) scale(${((0.82 + 0.18 * ee) * pulso).toFixed(4)})`;
    }
  });

  const sel = `[data-id="${c.id}"]`;
  if (logo) ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-gps-logo`, de: c.de + lu[0] + 0.5, ate: c.de + lu[1] });
}
