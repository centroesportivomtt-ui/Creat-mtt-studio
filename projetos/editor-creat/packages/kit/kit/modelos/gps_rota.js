// GPS DA ROTA: o "GPS da creat.MTT" que aparece na LOCOMOÇÃO (troca de lugar no carro) enquanto as cenas passam por baixo.
// Diferente do minimapa (chip pequeno no canto): aqui é um painel de navegação protagonista por 2 a 4 s, com identidade da casa
// (nenhuma marca de terceiros, nada de imitar app de mapa conhecido): vidro escuro arredondado com desfoque, barra vermelha Aba 71
// na esquerda, malha de ruas abstrata gerada por semente, a ROTA vermelha se desenhando da origem ao destino, um carro (seta) que
// anda pela rota e gira na curva, pinos com os nomes, a faixa "EM ROTA" com o horário real andando e um pulso quando chega.
// Nada de km, velocidade ou tempo estimado: só o que vem nas props.
//
// props:
//   origem: "COITÉ"                       nome curto do ponto de saída (caixa alta automática)
//   destino: "VALENTE · ELITE DRAKO"      nome do ponto de chegada; o " · " vira quebra de linha se não couber
//   hora0: "13:12"   hora1: "13:39"       horário real no começo e no fim do trecho (JetBrains Mono); anda junto com o carro
//   progresso0: 0    progresso1: 1        quanto da rota já foi feito no começo e no fim do trecho (0 a 1). Em dois trechos:
//                                         saída { progresso0: 0, progresso1: 0.5 } e chegada { progresso0: 0.5, progresso1: 1 },
//                                         mesma semente, mesma rota.
//   y: 0.30                               centro vertical do painel, fração da altura (o painel nunca sai da zona segura)
//   largura: 860                          largura do painel em px (máx. 900, a largura da zona segura)
//   entrada: true                         sobe 30 px com fade em 0,25 s e a rota se desenha da origem ao destino
//   saida: true                           sai em 0,2 s (fade + desce 14 px)
//   semente: 7                            muda a malha e o desenho da rota (sem ela, sai do nome da origem e do destino)
//   chegada: "CHEGADA"                    texto que troca o "EM ROTA" quando progresso1 = 1 e o carro chega
//
// Movimento com motivo: o painel entra rápido (fica pouco tempo), a rota se desenhando diz "para onde", o carro andando diz
// "estamos indo" (nunca para no meio), o relógio andando diz "o dia está passando", o pulso no destino diz "chegou".
// Tudo é função de t (timeline pausada + ctx.aCada), então preview e render saem iguais.
export default function gps_rota(ctx, c) {
  const { el, tl, EASE, W, H, ZONA, prog, semente, clamp } = ctx;
  const p = c.props;
  const VERMELHO = "#E5231B";
  const CREME = "241,235,226";
  const NS = "http://www.w3.org/2000/svg";
  const up = (s) => String(s ?? "").trim().toLocaleUpperCase("pt-BR");
  const origem = up(p.origem) || "ORIGEM";
  const destino = up(p.destino) || "DESTINO";
  const p0 = clamp(+(p.progresso0 ?? 0)), p1 = clamp(+(p.progresso1 ?? 1));
  const entra = p.entrada !== false, sai = p.saida !== false;
  const chega = p1 >= 0.999;

  // ---------- semente determinística (mesma rota nos dois trechos) ----------
  let hs = 2166136261;
  for (const ch of origem + "|" + destino) hs = Math.imul(hs ^ ch.charCodeAt(0), 16777619) >>> 0;
  const r = semente(p.semente != null ? (+p.semente * 7919 + 13) >>> 0 : hs);
  const entre = (a, b) => a + (b - a) * r();

  // ---------- painel: dentro da zona segura em qualquer y (contando os 30 px da subida) ----------
  const zonaL = W - ZONA.esquerda - ZONA.direita;                 // 900
  const L = Math.round(clamp(+(p.largura ?? 860), 600, zonaL));
  const PH = Math.round(L * 0.64);                                 // 550 em 860
  const BANDA = 96, M = 18;                                        // faixa do topo e margem do mapa
  const x0 = ZONA.esquerda + Math.round((zonaL - L) / 2);
  const SOBE = entra ? 30 : 0;
  const topoMin = ZONA.topo + 2, topoMax = H - ZONA.base - PH - SOBE - 2;
  const y0 = Math.round(clamp(+(p.y ?? 0.30) * H - PH / 2, topoMin, Math.max(topoMin, topoMax)));

  const painel = el("div", "mk-chip mk-gps", c.el, {
    position: "absolute", left: x0 + "px", top: y0 + "px", width: L + "px", height: PH + "px", boxSizing: "border-box",
    // alfa 0,90: no overlay com alfa (render --sobre / motor) o backdrop-filter não enxerga o vídeo, então quem segura a leitura
    // é a opacidade; com 0,78 o título queimado da cena aparecia atrás do mapa. 0,90 (+ 0,35 no mapa) deixa ~6% da cena: ela
    // continua viva nas bordas sem brigar com a rota. Alfa > 200 é medido como texto pelo QA do motor: o painel inteiro já
    // fica dentro da zona segura. O desfoque continua para o preview sobre fundo (onde ele funciona).
    background: "rgba(11,11,12,0.90)", backdropFilter: "blur(14px) saturate(1.1)", WebkitBackdropFilter: "blur(14px) saturate(1.1)",
    borderRadius: "26px", border: `1px solid rgba(${CREME},0.16)`, boxShadow: "0 18px 44px rgba(0,0,0,0.32)", overflow: "hidden",
    willChange: "transform, opacity",
  });
  el("div", "", painel, { position: "absolute", left: "0", top: "0", bottom: "0", width: "6px", background: VERMELHO });   // assinatura Aba 71

  // ---------- faixa do topo: ponto vivo + EM ROTA à esquerda, hora à direita, barra de progresso embaixo ----------
  const ponto = el("div", "", painel, { position: "absolute", left: "34px", top: BANDA / 2 - 9 + "px", width: "18px", height: "18px", borderRadius: "50%", background: VERMELHO });
  const pontoAnel = el("div", "", painel, { position: "absolute", left: "34px", top: BANDA / 2 - 9 + "px", width: "18px", height: "18px", borderRadius: "50%",
    border: `3px solid ${VERMELHO}`, boxSizing: "border-box", opacity: "0" });
  const status = el("div", "mk-gps-status", painel, { position: "absolute", left: "66px", top: BANDA / 2 - 16 + "px", font: "900 32px/32px 'Inter'",
    letterSpacing: "0.12em", color: "#FFFFFF", whiteSpace: "nowrap" });
  status.textContent = "EM ROTA";
  const textoChegada = up(p.chegada) || "CHEGADA";

  const min = (s) => { const m = String(s ?? "").match(/(\d{1,2})\s*[:h]\s*(\d{2})/); return m ? (+m[1]) * 60 + (+m[2]) : null; };
  const m0 = min(p.hora0), m1raw = min(p.hora1);
  const m1 = m0 == null ? null : m1raw == null ? m0 : (m1raw < m0 ? m1raw + 1440 : m1raw);   // passa da meia-noite
  const fmt = (m) => { const v = ((Math.round(m) % 1440) + 1440) % 1440; return String(Math.floor(v / 60)).padStart(2, "0") + ":" + String(v % 60).padStart(2, "0"); };
  let hora = null;
  const legI = c.de + (entra ? 0.25 : 0), legF = c.ate - (sai ? 0.2 : 0);
  if (m0 != null) {
    hora = el("div", "mk-leg mk-gps-hora", painel, { position: "absolute", right: "30px", top: BANDA / 2 - 21 + "px", font: "700 42px/42px 'JetBrains Mono'",
      letterSpacing: "0.02em", color: "#FFFFFF", whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" });
    hora.textContent = fmt(m0);
    hora.dataset.i = String(legI);
    hora.dataset.f = String(legF);
  }
  const trilho = el("div", "", painel, { position: "absolute", left: M + 8 + "px", right: M + "px", top: BANDA - 8 + "px", height: "4px", borderRadius: "2px", background: `rgba(${CREME},0.14)` });
  const barra = el("div", "", trilho, { position: "absolute", left: "0", top: "0", bottom: "0", width: "0%", borderRadius: "2px", background: VERMELHO });

  // ---------- mapa: área recortada; o "mundo" (ruas, rota, pinos, nomes) anda um pouco atrás do carro ----------
  const MX = M + 8, MY = BANDA + 6, MW = L - MX - M, MH = PH - MY - M;
  const mapa = el("div", "", painel, { position: "absolute", left: MX + "px", top: MY + "px", width: MW + "px", height: MH + "px", borderRadius: "16px",
    overflow: "hidden", background: "rgba(4,4,5,0.35)", boxShadow: "inset 0 0 0 1px rgba(241,235,226,0.06)" });
  const mundo = el("div", "", mapa, { position: "absolute", left: "0", top: "0", width: MW + "px", height: MH + "px", willChange: "transform" });
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("width", MW); svg.setAttribute("height", MH);
  svg.setAttribute("viewBox", `0 0 ${MW} ${MH}`);
  Object.assign(svg.style, { position: "absolute", left: "0", top: "0", overflow: "visible" });
  mundo.appendChild(svg);
  const sv = (tag, attrs, pai = svg) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); pai.appendChild(n); return n; };

  // malha: 7 ruas verticais e 6 horizontais levemente tortas, que passam da borda (o mundo anda sem mostrar o fim da rua)
  const FX = [0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95], FY = [0.08, 0.25, 0.42, 0.58, 0.74, 0.9];
  const EX = 90;   // quanto a rua passa da borda
  const verticais = FX.map((f) => { const x = f * MW + entre(-14, 14), d = entre(-16, 16); return [[x - d, -EX], [x + d, MH + EX]]; });
  const horizontais = FY.map((f) => { const y = f * MH + entre(-9, 9), d = entre(-12, 12); return [[-EX, y - d], [MW + EX, y + d]]; });
  const cruza = (a, b) => {   // interseção de duas retas (a e b como pares de pontos)
    const [[x1, y1], [x2, y2]] = a, [[x3, y3], [x4, y4]] = b;
    const den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4);
    const u = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den;
    return [x1 + u * (x2 - x1), y1 + u * (y2 - y1)];
  };
  const no = (i, j) => cruza(verticais[i], horizontais[j]);
  // quarteirões (alguns preenchidos de leve, uma "praça") e ruas
  const blocos = sv("g", {});
  for (let i = 0; i < FX.length - 1; i++) for (let j = 0; j < FY.length - 1; j++) {
    if (r() > 0.32) continue;
    const q = [no(i, j), no(i + 1, j), no(i + 1, j + 1), no(i, j + 1)];
    const cx = q.reduce((s, v) => s + v[0], 0) / 4, cy = q.reduce((s, v) => s + v[1], 0) / 4;
    const enc = q.map(([x, y]) => [cx + (x - cx) * 0.78, cy + (y - cy) * 0.74]);
    sv("path", { d: "M" + enc.map((v) => v.map((n) => n.toFixed(1)).join(",")).join("L") + "Z", fill: `rgba(${CREME},${r() < 0.3 ? 0.075 : 0.04})` }, blocos);
  }
  const ruas = sv("g", { fill: "none", "stroke-linecap": "round" });
  const linha = (a, b, w, al) => sv("line", { x1: a[0].toFixed(1), y1: a[1].toFixed(1), x2: b[0].toFixed(1), y2: b[1].toFixed(1), stroke: `rgba(${CREME},${al})`, "stroke-width": w }, ruas);
  verticais.forEach(([a, b], k) => linha(a, b, k % 3 === 1 ? 5 : 2.5, k % 3 === 1 ? 0.2 : 0.13));
  horizontais.forEach(([a, b], k) => linha(a, b, k % 3 === 2 ? 5 : 2.5, k % 3 === 2 ? 0.2 : 0.13));
  // avenida diagonal e becos curtos para a malha não parecer papel quadriculado
  const dgY = entre(0.15, 0.45) * MH;
  linha([-EX, dgY + MH * 0.55], [MW + EX, dgY - MH * 0.35], 6, 0.16);
  for (let k = 0; k < 9; k++) {
    const i = Math.floor(entre(0, FX.length - 1)), j = Math.floor(entre(0, FY.length - 1));
    const a = no(i, j), b = no(i + 1, j), c2 = no(i, j + 1), u = entre(0.3, 0.7), v = entre(0.35, 0.65);
    const s = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u];
    linha(s, [s[0] + (c2[0] - a[0]) * v, s[1] + (c2[1] - a[1]) * v], 2, 0.1);
  }

  // ---------- rota: sobe, vira, sobe, vira, sobe, sempre pelas ruas; cantos arredondados ----------
  const iO = 1, jO = 5, iD = 5, jD = 1;
  const jA = 4, jC = 3;                                            // jC >= 3 deixa a linha 2 livre embaixo do nome do destino
  const iB = r() < 0.5 ? 2 : 3;
  const vert = [no(iO, jO), no(iO, jA), no(iB, jA), no(iB, jC), no(iD, jC), no(iD, jD)];
  const RAIO = 24;
  const pts = [vert[0]];
  for (let k = 1; k < vert.length - 1; k++) {
    const [a, b, d] = [vert[k - 1], vert[k], vert[k + 1]];
    const la = Math.hypot(b[0] - a[0], b[1] - a[1]), lb = Math.hypot(d[0] - b[0], d[1] - b[1]);
    const ra = Math.min(RAIO, la / 2), rb = Math.min(RAIO, lb / 2);
    const s = [b[0] + (a[0] - b[0]) * ra / la, b[1] + (a[1] - b[1]) * ra / la];
    const e = [b[0] + (d[0] - b[0]) * rb / lb, b[1] + (d[1] - b[1]) * rb / lb];
    for (let q = 0; q <= 12; q++) {
      const u = q / 12, w = 1 - u;
      pts.push([w * w * s[0] + 2 * w * u * b[0] + u * u * e[0], w * w * s[1] + 2 * w * u * b[1] + u * u * e[1]]);
    }
  }
  pts.push(vert[vert.length - 1]);
  const acum = [0];
  for (let k = 1; k < pts.length; k++) acum.push(acum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
  const TOTAL = acum[acum.length - 1];
  const em = (s) => {   // ponto da rota a s px do começo
    s = clamp(s, 0, TOTAL);
    let k = 1; while (k < acum.length - 1 && acum[k] < s) k++;
    const u = (s - acum[k - 1]) / Math.max(1e-6, acum[k] - acum[k - 1]);
    return [pts[k - 1][0] + (pts[k][0] - pts[k - 1][0]) * u, pts[k - 1][1] + (pts[k][1] - pts[k - 1][1]) * u];
  };
  const dRota = "M" + pts.map((v) => v[0].toFixed(1) + "," + v[1].toFixed(1)).join("L");
  const caminho = (attrs) => sv("path", { d: dRota, fill: "none", "stroke-linecap": "round", "stroke-linejoin": "round", ...attrs });
  const casca = caminho({ stroke: "rgba(0,0,0,0.55)", "stroke-width": 18 });
  const aFazer = caminho({ stroke: VERMELHO, "stroke-opacity": 0.42, "stroke-width": 10 });
  const feito = caminho({ stroke: VERMELHO, "stroke-width": 11 });
  const brilho = caminho({ stroke: "rgba(255,255,255,0.55)", "stroke-width": 2.5 });
  for (const n of [casca, aFazer, feito, brilho]) n.setAttribute("stroke-dasharray", `${TOTAL.toFixed(1)} ${TOTAL.toFixed(1)}`);

  // pinos: origem = anel branco; destino = gota vermelha com 2 anéis de pulso
  const [ox, oy] = vert[0], [dx, dy] = vert[vert.length - 1];
  const pinoO = sv("g", { transform: `translate(${ox.toFixed(1)},${oy.toFixed(1)})` });
  sv("circle", { r: 15, fill: "#141416", stroke: "#FFFFFF", "stroke-width": 5 }, pinoO);
  // carro (embaixo do pino do destino: ele entra no pino ao chegar): seta vermelha com borda branca e halo; gira pela tangente da rota
  const carro = sv("g", {});
  const halo = sv("circle", { r: 30, fill: VERMELHO, opacity: 0.22 }, carro);
  const seta = sv("g", {}, carro);
  sv("path", { d: "M0,-21 L16,15 L0,7 L-16,15 Z", fill: VERMELHO, stroke: "#FFFFFF", "stroke-width": 4.5, "stroke-linejoin": "round" }, seta);
  const pulsos = [0, 1].map(() => sv("circle", { cx: dx.toFixed(1), cy: dy.toFixed(1), r: 18, fill: "none", stroke: VERMELHO, "stroke-width": 4, opacity: 0 }));
  const pinoD = sv("g", {});
  sv("path", { d: "M0,0 C-6,-12 -19,-20 -19,-34 A19,19 0 1 1 19,-34 C19,-20 6,-12 0,0 Z", fill: VERMELHO, stroke: "#FFFFFF", "stroke-width": 4, "stroke-linejoin": "round" }, pinoD);
  sv("circle", { cx: 0, cy: -34, r: 7, fill: "#FFFFFF" }, pinoD);


  // ---------- nomes (HTML no mundo, corpo >= 34 px, dentro do mapa com folga para o mundo andar) ----------
  const FOLGA = 26;
  const regua = document.createElement("canvas").getContext("2d");
  const larg = (t, px) => { regua.font = `900 ${px}px Inter`; return regua.measureText(t).width + t.length * px * 0.03; };
  const PXN = 34, PADX = 16, PADY = 10, LH = 38;
  const nome = (linhas, cor) => {
    const w = Math.max(...linhas.map((t) => larg(t, PXN))) + PADX * 2 + (cor ? 5 : 0);
    const h = linhas.length * LH + PADY * 2;
    const caixa = el("div", "mk-gps-nome", mundo, { position: "absolute", width: w.toFixed(0) + "px", height: h + "px", boxSizing: "border-box",
      padding: `${PADY}px ${PADX}px ${PADY}px ${PADX + (cor ? 5 : 0)}px`, background: "rgba(11,11,12,0.86)", borderRadius: "10px",
      borderLeft: cor ? `5px solid ${cor}` : "none", font: `900 ${PXN}px/${LH}px 'Inter'`, letterSpacing: "0.03em", color: "#FFFFFF", whiteSpace: "nowrap" });
    caixa.innerHTML = linhas.map((t) => t.replace(/[&<>]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[m])).join("<br>");
    return { caixa, w, h };
  };
  // origem: à direita do pino (a rota sai para cima)
  const nO = nome([origem], null);
  const nOx = clamp(ox + 30, FOLGA, MW - FOLGA - nO.w), nOy = clamp(oy - nO.h / 2, FOLGA, MH - FOLGA - nO.h);
  Object.assign(nO.caixa.style, { left: nOx.toFixed(1) + "px", top: nOy.toFixed(1) + "px" });
  // destino: à esquerda do pino (a rota chega por baixo); quebra no " · " se não couber numa linha
  const espacoD = dx - 34 - FOLGA;
  let linhasD = [destino];
  if (larg(destino, PXN) + PADX * 2 + 5 > espacoD && destino.includes("·")) linhasD = destino.split(/\s*·\s*/).filter(Boolean);
  const nD = nome(linhasD, VERMELHO);
  const nDx = clamp(dx - 34 - nD.w, FOLGA, MW - FOLGA - nD.w), nDy = clamp(dy - 34 - nD.h / 2, FOLGA, MH - FOLGA - nD.h);
  Object.assign(nD.caixa.style, { left: nDx.toFixed(1) + "px", top: nDy.toFixed(1) + "px", maxWidth: (MW - 2 * FOLGA) + "px" });
  if (nD.w > MW - 2 * FOLGA) { nD.caixa.style.whiteSpace = "normal"; nD.caixa.style.height = "auto"; }

  // ---------- tempo ----------
  const tFimMov = chega ? Math.max(c.de + 0.6 * (c.ate - c.de), c.ate - (sai ? 0.2 : 0) - 0.5) : c.ate;
  const tDesenho0 = c.de + 0.06, DDES = entra ? 0.5 : 0;           // a rota se desenha da origem ao destino em 0,5 s
  const curva = (k) => (chega ? 1 - Math.pow(1 - k, 1.8) : k);      // trecho de chegada desacelera; os outros andam linear (nunca param)

  if (entra) {
    tl.fromTo(painel, { opacity: 0, y: SOBE }, { opacity: 1, y: 0, duration: 0.25, ease: EASE.chegada }, c.de);
    ctx.cue(c.de, "chip", -14);
  }
  if (sai) tl.to(painel, { opacity: 0, y: 14, duration: 0.2, ease: EASE.saida, immediateRender: false }, c.ate - 0.2);

  ctx.aCada((t) => {
    const k = prog(t, c.de, tFimMov - c.de);
    const q = p0 + (p1 - p0) * curva(k);
    const s = q * TOTAL;
    const des = DDES > 0 ? prog(t, tDesenho0, DDES) : 1;
    const desE = 1 - Math.pow(1 - des, 3);
    // rota planejada (desenhando) e rota feita (até o carro)
    const off = (v) => (TOTAL * (1 - v)).toFixed(1);
    casca.setAttribute("stroke-dashoffset", off(Math.max(desE, q)));
    aFazer.setAttribute("stroke-dashoffset", off(Math.max(desE, q)));
    feito.setAttribute("stroke-dashoffset", off(q));
    brilho.setAttribute("stroke-dashoffset", off(q));
    barra.style.width = (q * 100).toFixed(2) + "%";
    // carro: posição e rumo (média da tangente em ±16 px suaviza a virada)
    const [cx, cy] = em(s);
    const a = em(s - 16), b = em(s + 16);
    let ang = Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI + 90;
    if (s >= TOTAL - 0.5) { const e = em(TOTAL - 32); ang = Math.atan2(dy - e[1], dx - e[0]) * 180 / Math.PI + 90; }
    carro.setAttribute("transform", `translate(${cx.toFixed(2)},${cy.toFixed(2)})`);
    seta.setAttribute("transform", `rotate(${ang.toFixed(2)})`);
    const fase = ((t - c.de) % 0.8 + 0.8) % 0.8 / 0.8;
    halo.setAttribute("r", (24 + 12 * fase).toFixed(2));
    halo.setAttribute("opacity", (0.3 * (1 - fase)).toFixed(3));
    // mundo anda um pouco atrás do carro (câmera que segue): nenhum quadro parado
    const mxv = -(cx - MW / 2) * 0.05, myv = -(cy - MH / 2) * 0.05;
    mundo.style.transform = `translate(${mxv.toFixed(2)}px, ${myv.toFixed(2)}px)`;
    // chegada: carro entra no pino, pino dá um soco, 2 anéis pulsam, EM ROTA vira CHEGADA
    const chegou = chega && t >= tFimMov - 1e-4;
    const kc = chega ? prog(t, tFimMov - 0.08, 0.22) : 0;
    carro.setAttribute("opacity", (1 - kc).toFixed(3));
    const soco = chegou ? 1 + 0.28 * Math.sin(Math.PI * prog(t, tFimMov, 0.28)) : 1;
    pinoD.setAttribute("transform", `translate(${dx.toFixed(1)},${dy.toFixed(1)}) scale(${soco.toFixed(3)})`);
    pulsos.forEach((n, j) => {
      if (!chegou) { n.setAttribute("opacity", "0"); return; }
      const f = ((t - tFimMov - j * 0.3) / 0.6);
      if (f < 0) { n.setAttribute("opacity", "0"); return; }
      const ff = f % 1;
      n.setAttribute("r", (18 + 46 * ff).toFixed(2));
      n.setAttribute("opacity", (0.85 * (1 - ff)).toFixed(3));
    });
    status.textContent = chegou ? textoChegada : "EM ROTA";
    // ponto vivo do topo: 1 pulso a cada 0,8 s (em rota) ou aceso (chegou)
    pontoAnel.style.opacity = chegou ? "0" : (0.8 * (1 - fase)).toFixed(3);
    pontoAnel.style.transform = `scale(${(1 + 1.2 * fase).toFixed(3)})`;
    ponto.style.transform = chegou ? "scale(1.15)" : "none";
    // relógio real: anda com o carro, de hora0 a hora1
    if (hora) hora.textContent = fmt(m0 + (m1 - m0) * curva(k));
  });

  const sel = `[data-id="${c.id}"]`;
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-gps`, de: c.de, ate: c.ate });
  ctx.exigir({ tipo: "seguro", alvo: `${sel} .mk-gps-nome`, de: c.de, ate: c.ate });
  if (hora) ctx.exigir({ tipo: "legenda-clara", alvo: `${sel} .mk-gps-hora`, de: legI, ate: legF, minimo: 0.5 });
  ctx.exigir({ tipo: "parado", alvo: `${sel} .mk-gps`, de: c.de + (entra ? 0.27 : 0), ate: c.ate - (sai ? 0.22 : 0) });
}
