// SEGUE_PERFIL: tela de celular estilizada flutuando sobre o vídeo, com a busca soletrada letra a letra no tempo da fala,
// o toque no resultado, o perfil da casa abrindo e o "Seguir" virando "Seguindo ✓" (02/12/2026, Bastidor creat 27-11).
// Interface com identidade da casa: NÃO é cópia de rede social nenhuma (sem logotipo, sem nome de app, sem a interface
// exata); ícones genéricos (lupa, casa, perfil) e tipografia da casa (Inter). O espectador entende "busca -> perfil -> seguir".
// O avatar do perfil é a marca OFICIAL creat.MTT em vetor (kit/marca.js), no círculo escuro, sem selo, animada (as letras
// sobem, o ponto bate, a marca respira): nunca parada.
// Coreografia (tempos ABSOLUTOS do filme; tudo função pura de t em ctx.aCada, nada de relógio):
//   de          a tela entra: escala 0,9 -> 1 e rotação 3° -> 0 em 0,25 s (power3.out), opacidade em 0,12 s;
//               cresce a partir de `origem` (o celular real na mão), se vier
//   letras[i]   cada letra aparece no instante em que é falada, com "pop" (escala 1,45 -> 1, back.out) e cursor vermelho
//               piscando (fixo enquanto digita); antes da 1ª letra o campo mostra "Buscar"
//   letra n.º listaCom (4: "crea")  a lista de contas aparece sobre a grade (linhas sobem 14 px, 0,04 s entre elas);
//               a nossa entra em 3.º lugar; as outras mostram só o trecho digitado + barra neutra (nenhuma conta real)
//   última letra ("creat")  @creat.mtt sobe para o topo (0,3 s) e brilha (faixa de luz + borda vermelha); as outras apagam
//   toque       o círculo de toque chega em arco, aperta (antecipação + onda) e o PERFIL abre empurrando a busca (0,34 s)
//   segue       o círculo aperta "Seguir" (#E5231B) -> "Seguindo ✓" (cinza), corações vermelhos sobem 0,6 s e um "+1"
//   ate         a tela encolhe e some em 0,2 s
// props:
//   letras: [[t, "c"], [t, "r"], ...]   toque: t   segue: t   (ate da camada = saída)
//   x: 0.5, y: 0.36 (centro, fração do quadro)   largura: 560 (px; abaixo de ~560 o texto fica < 28 px)
//   origem: {x, y} (fração; ponto de onde a tela cresce, ex. o celular na mão)   hora: "" (relógio da barra de status)
//   nome: "creat.MTT STUDIO"   handle: "creat.mtt"   bio: "Estúdio criativo de vídeo e design"
//   avatar: marca oficial clara (SVG da casa)   outros: 3 (linhas neutras na lista)   listaCom: 4
//   numeros: [posts, seguidores, seguindo] (número ou texto; sem eles, barras neutras: NUNCA inventar contagem real)
// QA: ctx.exigir "seguro" na tela inteira; cues "chip" (-12) nos toques e "impacto" (-10) no "Seguindo".
import { lerMarca, svgDaMarca, MARCA_CLARA } from "../marca.js";

const VERM = "#E5231B";
const FUNDO = "#0E0E10";
const BW = 560, BH = 795;          // desenho base (px); a tela inteira escala por largura / 560
const BORDA = 7, RAIO = 58;
const SW = BW - 2 * BORDA, SH = BH - 2 * BORDA;   // área da tela: 546 x 781
const NAV = 86;                    // barra de navegação de baixo
const LISTA_TOPO = 156, LIN_TOPO = 214, LIN_H = 112;
const NS = "http://www.w3.org/2000/svg";

// ícones genéricos em traço (24x24): nada de ícone proprietário
const ICONE = {
  lupa: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 L21 21"/>',
  casa: '<path d="M3.5 11 L12 4 L20.5 11 V20 H14.5 V14.5 H9.5 V20 H3.5 Z"/>',
  mais: '<rect x="3.5" y="3.5" width="17" height="17" rx="5"/><path d="M12 8 V16 M8 12 H16"/>',
  play: '<rect x="3.5" y="3.5" width="17" height="17" rx="5"/><path d="M10 8.5 L15.5 12 L10 15.5 Z"/>',
  perfil: '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5 C5.5 15.8 18.5 15.8 19.5 20.5"/>',
  volta: '<path d="M15 4.5 L7.5 12 L15 19.5"/>',
  pontos: '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
};
const CORACAO = "M12 21 C12 21 3 14.6 3 8.9 C3 5.9 5.3 3.8 8 3.8 C9.8 3.8 11.2 4.8 12 6.1 C12.8 4.8 14.2 3.8 16 3.8 C18.7 3.8 21 5.9 21 8.9 C21 14.6 12 21 12 21 Z";

function icone(pai, nome, px, cor, larguraTraco = 2, preenche = false) {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", px); s.setAttribute("height", px);
  s.setAttribute("fill", preenche ? cor : "none"); s.setAttribute("stroke", cor); s.setAttribute("stroke-width", larguraTraco);
  s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.innerHTML = ICONE[nome];
  s.style.display = "block";
  pai.appendChild(s);
  return s;
}

export default async function segue_perfil(ctx, c) {
  await document.fonts.ready;
  const { el, W, H, ZONA, clamp, gsap } = ctx;
  const p = c.props;
  const fps = ctx.fps ?? 30, Q = 1 / fps;
  const ez = (n) => gsap.parseEase(n);
  const sai = ez("power3.out"), mola = ez("back.out(2.2)"), molaLeve = ez("back.out(1.5)"), cam = ez("power2.inOut"), cai = ez("power3.in"), expo = ez("expo.out");
  const sem = ctx.semente(7127);

  // ---------- geometria: escala e posição dentro da zona segura ----------
  const zE = ZONA.esquerda, zD = W - ZONA.direita, zT = ZONA.topo, zB = H - ZONA.base;
  let L = Math.min(p.largura ?? 560, zD - zE, ((zB - zT) * BW) / BH);
  const u = L / BW, A = BH * u;
  const cx = clamp(W * (p.x ?? 0.5), zE + L / 2, zD - L / 2);
  const cy = clamp(H * (p.y ?? 0.36), zT + A / 2, zB - A / 2);

  // ---------- tempos ----------
  const letras = (p.letras ?? []).map(([t, l]) => [+t, String(l)]).sort((a, b) => a[0] - b[0]);
  const alvo = letras.map((x) => x[1]).join("");
  const listaCom = Math.max(1, Math.min(letras.length, p.listaCom ?? 4));
  const tLista = letras.length ? letras[listaCom - 1][0] : Infinity;
  const tTopo = letras.length ? Math.max(tLista + 0.2, letras[letras.length - 1][0]) : Infinity;
  const tToque = p.toque ?? Infinity, tAbre = tToque + 0.1;
  const tSegue = p.segue ?? Infinity;
  const t0 = c.de, tSai = c.ate - 0.2;

  // ---------- estrutura ----------
  const fora = el("div", "mk-segue-tela", c.el, { position: "absolute", left: (cx - L / 2).toFixed(2) + "px", top: (cy - A / 2).toFixed(2) + "px",
    width: L.toFixed(2) + "px", height: A.toFixed(2) + "px", opacity: "0" });
  const ox = p.origem ? clamp(((W * p.origem.x - (cx - L / 2)) / L) * 100, -40, 140) : 50;
  const oy = p.origem ? clamp(((H * p.origem.y - (cy - A / 2)) / A) * 100, -40, 140) : 62;
  fora.style.transformOrigin = `${ox.toFixed(1)}% ${oy.toFixed(1)}%`;
  // desenho base 560 x 795, escalado (texto continua vetorial no Chromium)
  const base = el("div", "", fora, { position: "absolute", left: "0px", top: "0px", width: BW + "px", height: BH + "px", transformOrigin: "0 0", transform: `scale(${u.toFixed(5)})` });
  const moldura = el("div", "", base, { position: "absolute", inset: "0", borderRadius: RAIO + "px", background: "linear-gradient(160deg, #3A3A41 0%, #1A1A1E 45%, #2C2C32 100%)",
    boxShadow: "0 40px 90px rgba(0,0,0,0.55), 0 10px 28px rgba(0,0,0,0.45), inset 0 0 0 1.5px rgba(255,255,255,0.16)" });
  const tela = el("div", "", moldura, { position: "absolute", left: BORDA + "px", top: BORDA + "px", width: SW + "px", height: SH + "px", borderRadius: (RAIO - BORDA) + "px",
    overflow: "hidden", background: FUNDO, isolation: "isolate" });
  const txt = (pai, s, css) => { const e = el("div", "", pai, { position: "absolute", whiteSpace: "nowrap", color: "#F4F4F6", font: "500 28px 'Inter'", ...css }); e.textContent = s; return e; };

  // ======== TELA 1: busca ========
  const busca = el("div", "", tela, { position: "absolute", inset: "0", background: FUNDO });
  // grade "explorar" (tons neutros com semente: nada de conteúdo de terceiros)
  const grade = el("div", "", busca, { position: "absolute", left: "0px", top: LISTA_TOPO + "px", width: SW + "px", height: (SH - LISTA_TOPO) + "px" });
  const ladoT = (SW - 8) / 3;
  for (let i = 0; i < 9; i++) {
    const r = sem(), q = sem();
    const h = 228 + Math.round(r * 30), lz = 9 + Math.round(q * 9);
    const tom = i === 4 ? `linear-gradient(150deg, #3B1012 0%, #16090A 100%)` : `linear-gradient(${120 + Math.round(r * 90)}deg, hsl(${h} 6% ${lz + 7}%) 0%, hsl(${h} 5% ${lz}%) 100%)`;
    el("div", "", grade, { position: "absolute", left: ((i % 3) * (ladoT + 4)).toFixed(1) + "px", top: (Math.floor(i / 3) * (ladoT + 4)).toFixed(1) + "px",
      width: ladoT.toFixed(1) + "px", height: ladoT.toFixed(1) + "px", background: tom });
  }
  // campo de busca
  const campo = el("div", "", busca, { position: "absolute", left: "22px", top: "60px", width: (SW - 44) + "px", height: "78px", borderRadius: "22px", background: "#1F1F24",
    boxShadow: "inset 0 0 0 2px rgba(229,35,27,0)" });
  const lupa = icone(campo, "lupa", 32, "#9A9AA2", 2.4); Object.assign(lupa.style, { position: "absolute", left: "22px", top: "23px" });
  const linhaTxt = el("div", "", campo, { position: "absolute", left: "70px", top: "0px", height: "78px", display: "flex", alignItems: "center", font: "500 38px 'Inter'", color: "#FFFFFF", whiteSpace: "nowrap" });
  const marcador = txt(campo, "Buscar", { left: "70px", top: "0px", lineHeight: "78px", font: "500 38px 'Inter'", color: "#7C7C85" });
  const spans = letras.map(([, l]) => { const s = el("span", "", linhaTxt, { display: "none", transformOrigin: "50% 80%" }); s.textContent = l; return s; });
  const cursor = el("span", "", linhaTxt, { display: "inline-block", width: "3px", height: "44px", background: VERM, marginLeft: "3px", borderRadius: "2px" });

  // lista de contas (cobre a grade quando a busca fecha em "crea")
  const lista = el("div", "", busca, { position: "absolute", left: "0px", top: LISTA_TOPO + "px", width: SW + "px", height: (SH - LISTA_TOPO) + "px", background: FUNDO, opacity: "0" });
  txt(lista, "Contas", { left: "24px", top: "12px", font: "900 28px 'Inter'", color: "#A0A0A8", letterSpacing: "0.01em" });
  const nOutros = Math.max(0, Math.min(4, p.outros ?? 3));
  const ordem = [];   // linhas na ordem inicial; a nossa entra em 3.º (ou última, se houver menos)
  const posNossa = Math.min(2, nOutros);
  const handle = p.handle ?? "creat.mtt", nome = p.nome ?? "creat.MTT STUDIO";
  const mk = await lerMarca(p.avatar ?? MARCA_CLARA);
  // caixa só de "creat" + ponto + "MTT" (sem STUDIO): a marca fica maior no círculo
  const sub = [...mk.grupos.creat, ...mk.grupos.ponto, ...mk.grupos.mtt];
  const cx0 = Math.min(...sub.map((f) => f.bb.x)), cy0 = Math.min(...sub.map((f) => f.bb.y));
  const cx1 = Math.max(...sub.map((f) => f.bb.x + f.bb.w)), cy1 = Math.max(...sub.map((f) => f.bb.y + f.bb.h));
  const caixaMarca = mk.oficial ? { x: cx0, y: cy0, w: cx1 - cx0, h: cy1 - cy0 } : mk.caixa;
  const formasAvatar = mk.oficial ? sub : [...mk.grupos.creat, ...mk.grupos.ponto, ...mk.grupos.mtt, ...mk.grupos.studio];
  const avatarMarca = (pai, d, frac) => {
    const larg = d * frac;
    const m = svgDaMarca(mk, formasAvatar, larg, { caixa: caixaMarca });
    const alt = caixaMarca.h * m.s;
    Object.assign(m.svg.style, { left: ((d - larg) / 2).toFixed(2) + "px", top: ((d - alt) / 2 + d * 0.02).toFixed(2) + "px" });
    pai.appendChild(m.svg);
    return m;
  };
  const linhas = [];
  for (let i = 0; i <= nOutros; i++) {
    const nossa = i === posNossa;
    const pos = el("div", "", lista, { position: "absolute", left: "10px", top: (LIN_TOPO - LISTA_TOPO + i * LIN_H) + "px", width: (SW - 20) + "px", height: (LIN_H - 8) + "px", zIndex: nossa ? "2" : "1" });
    const lin = el("div", "", pos, { position: "absolute", inset: "0", borderRadius: "20px", overflow: "hidden", background: nossa ? "#121215" : "rgba(255,255,255,0)" });
    const brilho = el("div", "", lin, { position: "absolute", inset: "0", borderRadius: "20px", opacity: "0",
      background: "linear-gradient(90deg, rgba(229,35,27,0.30) 0%, rgba(229,35,27,0.10) 70%, rgba(229,35,27,0.04) 100%)", boxShadow: `inset 0 0 0 2.5px ${VERM}` });
    const faixa = el("div", "", lin, { position: "absolute", top: "-20px", left: "0px", width: "140px", height: (LIN_H + 32) + "px", opacity: "0",
      background: "linear-gradient(90deg, rgba(255,255,255,0) 0%, rgba(255,240,236,0.38) 50%, rgba(255,255,255,0) 100%)", transform: "skewX(-18deg)" });
    const av = el("div", "", lin, { position: "absolute", left: "14px", top: ((LIN_H - 8 - 82) / 2) + "px", width: "82px", height: "82px", borderRadius: "50%", overflow: "hidden",
      background: nossa ? "#0A0A0B" : `linear-gradient(140deg, hsl(${230 + i * 17} 5% 30%) 0%, hsl(${230 + i * 17} 5% 17%) 100%)`,
      boxShadow: nossa ? `0 0 0 3px ${FUNDO}, 0 0 0 5.5px ${VERM}` : "none" });
    let rotulo = null;
    if (nossa) {
      avatarMarca(av, 82, 0.8);
      txt(lin, handle, { left: "116px", top: "12px", font: "900 36px 'Inter'", color: "#FFFFFF", letterSpacing: "-0.005em" });
      txt(lin, nome, { left: "116px", top: "56px", font: "500 28px 'Inter'", color: "#9C9CA4" });
    } else {
      const l1 = el("div", "", lin, { position: "absolute", left: "116px", top: "12px", height: "44px", display: "flex", alignItems: "center", gap: "8px" });
      rotulo = el("span", "", l1, { font: "900 36px 'Inter'", color: "#D9D9DE", whiteSpace: "nowrap" });
      el("span", "", l1, { display: "inline-block", width: (70 + Math.round(sem() * 90)) + "px", height: "22px", borderRadius: "11px", background: "#2A2A30" });
      el("div", "", lin, { position: "absolute", left: "116px", top: "66px", width: (150 + Math.round(sem() * 110)) + "px", height: "20px", borderRadius: "10px", background: "#222227" });
    }
    const L0 = { pos, lin, brilho, faixa, rotulo, nossa, i };
    linhas.push(L0); ordem.push(L0);
  }

  // ======== TELA 2: perfil ========
  const perfil = el("div", "", tela, { position: "absolute", inset: "0", background: FUNDO, transform: "translateX(100%)", boxShadow: "-24px 0 40px rgba(0,0,0,0.5)" });
  const volta = icone(perfil, "volta", 34, "#F4F4F6", 2.6); Object.assign(volta.style, { position: "absolute", left: "18px", top: "64px" });
  txt(perfil, handle, { left: "64px", top: "58px", lineHeight: "46px", font: "900 36px 'Inter'", color: "#FFFFFF" });
  const mais3 = icone(perfil, "pontos", 34, "#F4F4F6", 2.4, true); Object.assign(mais3.style, { position: "absolute", right: "22px", top: "64px" });
  // avatar grande: anel vermelho que se desenha + círculo escuro + marca oficial
  const DAV = 184, AVX = (SW - DAV) / 2, AVY = 126;
  const anel = document.createElementNS(NS, "svg");
  anel.setAttribute("viewBox", `0 0 ${DAV} ${DAV}`); anel.setAttribute("width", DAV); anel.setAttribute("height", DAV);
  Object.assign(anel.style, { position: "absolute", left: AVX + "px", top: AVY + "px", overflow: "visible", transform: "rotate(-90deg)" });
  const RA = DAV / 2 - 3, CA = 2 * Math.PI * RA;
  anel.innerHTML = `<circle cx="${DAV / 2}" cy="${DAV / 2}" r="${RA}" fill="none" stroke="${VERM}" stroke-width="5.5" stroke-linecap="round" stroke-dasharray="${CA.toFixed(2)}" stroke-dashoffset="${CA.toFixed(2)}"/>`;
  perfil.appendChild(anel);
  const traco = anel.firstElementChild;
  const DIN = DAV - 22;
  const avG = el("div", "", perfil, { position: "absolute", left: (AVX + 11) + "px", top: (AVY + 11) + "px", width: DIN + "px", height: DIN + "px", borderRadius: "50%", overflow: "hidden",
    background: "radial-gradient(circle at 50% 38%, #19191C 0%, #070708 100%)" });
  const mG = avatarMarca(avG, DIN, 0.84);
  const sG = mG.s;
  const letrasAv = mk.grupos.creat.map((f, i) => ({ el: mG.paths[f.id], i }));
  const mttAv = mk.grupos.mtt.map((f) => mG.paths[f.id]);
  const pontoAv = mk.grupos.ponto.map((f) => ({ el: mG.paths[f.id], vx: f.bb.x + f.bb.w / 2, vy: f.bb.y + f.bb.h / 2 }));
  txt(perfil, nome, { left: "0px", width: SW + "px", textAlign: "center", top: "324px", font: "900 34px 'Inter'", color: "#FFFFFF" });
  txt(perfil, p.bio ?? "Estúdio criativo de vídeo e design", { left: "0px", width: SW + "px", textAlign: "center", top: "370px", font: "500 28px 'Inter'", color: "#A8A8B0" });
  // números: só os que vierem por props; sem eles, barra neutra (nunca inventar contagem)
  const rot = ["posts", "seguidores", "seguindo"];
  const nums = Array.isArray(p.numeros) ? p.numeros : [];
  const fmt = (v) => (typeof v === "number" ? v.toLocaleString("pt-BR") : String(v));
  const colX = [SW / 2 - 172, SW / 2, SW / 2 + 172];
  let numSeg = null;
  rot.forEach((r, i) => {
    const v = nums[i];
    if (v !== undefined && v !== null && v !== "") {
      const n = txt(perfil, fmt(v), { left: (colX[i] - 90) + "px", width: "180px", textAlign: "center", top: "420px", font: "900 36px 'Inter'", color: "#FFFFFF" });
      if (i === 1) numSeg = { el: n, v };
    } else el("div", "", perfil, { position: "absolute", left: (colX[i] - 34) + "px", top: "432px", width: "68px", height: "24px", borderRadius: "12px", background: "#2A2A30" });
    txt(perfil, r, { left: (colX[i] - 90) + "px", width: "180px", textAlign: "center", top: "466px", font: "500 28px 'Inter'", color: "#9A9AA2" });
  });
  // botão Seguir
  const BX = 28, BY = 530, BWb = SW - 56, BHb = 82;
  const botao = el("div", "", perfil, { position: "absolute", left: BX + "px", top: BY + "px", width: BWb + "px", height: BHb + "px", borderRadius: "18px", background: VERM, transformOrigin: "50% 50%" });
  const bSeguir = txt(botao, "Seguir", { left: "0px", width: BWb + "px", textAlign: "center", top: "0px", lineHeight: BHb + "px", font: "900 34px 'Inter'", color: "#FFFFFF" });
  const bSeguindo = txt(botao, "Seguindo ✓", { left: "0px", width: BWb + "px", textAlign: "center", top: "0px", lineHeight: BHb + "px", font: "900 34px 'Inter'", color: "#F1F1F3", opacity: "0" });
  // tira de posts (corta na barra de baixo: sugere rolagem)
  for (let i = 0; i < 3; i++) el("div", "", perfil, { position: "absolute", left: (i * (ladoT + 4)).toFixed(1) + "px", top: "634px", width: ladoT.toFixed(1) + "px", height: ladoT.toFixed(1) + "px",
    background: i === 1 ? "linear-gradient(150deg, #3B1012 0%, #16090A 100%)" : `linear-gradient(140deg, hsl(${236 + i * 20} 6% 22%) 0%, hsl(${236 + i * 20} 5% 13%) 100%)` });

  // ======== barra de status e navegação (comuns às duas telas) ========
  const status = el("div", "", tela, { position: "absolute", left: "0px", top: "0px", width: SW + "px", height: "50px", zIndex: "5" });
  if (p.hora) txt(status, p.hora, { left: "40px", top: "12px", font: "900 28px 'Inter'", color: "#FFFFFF" });
  el("div", "", status, { position: "absolute", left: (SW / 2 - 56) + "px", top: "12px", width: "112px", height: "30px", borderRadius: "15px", background: "#000" });
  const sinal = el("div", "", status, { position: "absolute", right: "86px", top: "18px", width: "30px", height: "18px" });
  for (let i = 0; i < 4; i++) el("div", "", sinal, { position: "absolute", left: (i * 8) + "px", bottom: "0px", width: "5px", height: (6 + i * 4) + "px", borderRadius: "1.5px", background: "#FFFFFF" });
  const bat = el("div", "", status, { position: "absolute", right: "34px", top: "17px", width: "40px", height: "20px", borderRadius: "6px", boxShadow: "inset 0 0 0 2px rgba(255,255,255,0.55)" });
  el("div", "", bat, { position: "absolute", left: "4px", top: "4px", width: "26px", height: "12px", borderRadius: "3px", background: "#FFFFFF" });
  const nav = el("div", "", tela, { position: "absolute", left: "0px", top: (SH - NAV) + "px", width: SW + "px", height: NAV + "px", background: FUNDO, borderTop: "1px solid #232328", zIndex: "5" });
  ["casa", "lupa", "mais", "play", "perfil"].forEach((n, i) => {
    const ic = icone(nav, n, 36, i === 1 ? "#FFFFFF" : "#8A8A92", i === 1 ? 2.8 : 2);
    Object.assign(ic.style, { position: "absolute", left: ((SW / 5) * (i + 0.5) - 18).toFixed(1) + "px", top: "18px" });
  });
  el("div", "", tela, { position: "absolute", left: (SW / 2 - 70) + "px", top: (SH - 14) + "px", width: "140px", height: "5px", borderRadius: "3px", background: "rgba(255,255,255,0.55)", zIndex: "6" });

  // ======== efeitos por cima (fora do recorte da tela): toques, corações, +1 ========
  const efeitos = el("div", "", base, { position: "absolute", inset: "0", pointerEvents: "none" });
  const novoToque = () => {
    const g = el("div", "", efeitos, { position: "absolute", left: "0px", top: "0px", width: "0px", height: "0px", opacity: "0" });
    const onda = el("div", "", g, { position: "absolute", left: "-36px", top: "-36px", width: "72px", height: "72px", borderRadius: "50%", boxSizing: "border-box", border: "3px solid rgba(255,255,255,0.9)", opacity: "0" });
    const dedo = el("div", "", g, { position: "absolute", left: "-36px", top: "-36px", width: "72px", height: "72px", borderRadius: "50%", boxSizing: "border-box",
      background: "radial-gradient(circle, rgba(255,255,255,0.55) 0%, rgba(255,255,255,0.28) 62%, rgba(255,255,255,0.18) 100%)", border: "3px solid rgba(255,255,255,0.95)",
      boxShadow: "0 6px 18px rgba(0,0,0,0.45)" });
    return { g, onda, dedo };
  };
  // alvo 1: a linha da nossa conta já no topo; alvo 2: o botão
  const alvo1 = { x: BORDA + 10 + 250, y: BORDA + LIN_TOPO + (LIN_H - 8) / 2 };
  const alvo2 = { x: BORDA + BX + BWb / 2 + 60, y: BORDA + BY + BHb / 2 };
  // o 2.º toque sai de onde o 1.º soltou (a mesma mão), se vierem perto; senão chega de baixo, em arco
  const toques = [];
  if (Number.isFinite(tToque)) toques.push({ ...novoToque(), T: tToque, a: alvo1, de: { x: alvo1.x + 150, y: alvo1.y + 200 } });
  if (Number.isFinite(tSegue)) toques.push({ ...novoToque(), T: tSegue, a: alvo2,
    de: Number.isFinite(tToque) && tSegue - tToque < 2.5 ? { x: alvo1.x + 40, y: alvo1.y + 90 } : { x: alvo2.x + 150, y: alvo2.y + 200 } });
  const coracoes = [];
  for (let i = 0; i < 8; i++) {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", "44"); s.setAttribute("height", "44");
    s.innerHTML = `<path d="${CORACAO}" fill="${i % 3 === 2 ? "#FF5A4E" : VERM}"/>`;
    Object.assign(s.style, { position: "absolute", left: "-22px", top: "-22px", opacity: "0", overflow: "visible", filter: "drop-shadow(0 3px 6px rgba(0,0,0,0.45))" });
    efeitos.appendChild(s);
    coracoes.push({ el: s, dx: (sem() - 0.5) * 420, dy: 170 + sem() * 170, rot: (sem() - 0.5) * 50, esc: 0.7 + sem() * 0.6, atraso: i * 0.025 + sem() * 0.04, x0: (sem() - 0.5) * 120 });
  }
  const mais1 = txt(efeitos, "+1", { font: "900 32px 'Inter'", color: "#FF3B30", textShadow: "0 2px 8px rgba(0,0,0,0.6)", opacity: "0" });
  // o "+1" nasce ao lado da coluna "seguidores" (no número, se vier; senão, na barra neutra)
  const m1x = BORDA + colX[1] + (numSeg ? 70 : 44), m1y = BORDA + (numSeg ? 412 : 418);
  Object.assign(mais1.style, { left: m1x + "px", top: m1y + "px" });

  // ---------- sons e QA ----------
  for (const tq of toques) ctx.cue(tq.T, "chip", -12);
  if (Number.isFinite(tSegue)) ctx.cue(tSegue + 0.03, "impacto", -10);
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-segue-tela`, de: t0, ate: c.ate });

  // ---------- o quadro em função de t ----------
  ctx.aCada((t) => {
    // entrada e saída da tela
    const ue = clamp((t - t0) / 0.25), ee = sai(ue);
    const us = clamp((t - tSai) / 0.2), es = cai(us);
    const esc = (0.9 + 0.1 * ee) * (1 - 0.14 * es), rotg = 3 * (1 - ee);
    fora.style.opacity = (clamp((t - t0) / 0.12) * (1 - es)).toFixed(3);
    fora.style.transform = `rotate(${rotg.toFixed(3)}deg) scale(${esc.toFixed(4)})`;

    // letras digitadas
    let n = 0;
    letras.forEach(([tl], i) => {
      const a = t - tl, vis = a >= -1e-6;
      if (vis) n = i + 1;
      const s = spans[i];
      s.style.display = vis ? "inline-block" : "none";
      if (vis) {
        const k = clamp(a / 0.16);
        s.style.opacity = "1";   // a letra já está inteira no quadro em que é falada; o "pop" é só escala
        s.style.transform = k >= 1 ? "none" : `translateY(${(-8 * (1 - sai(k))).toFixed(2)}px) scale(${(1.45 - 0.45 * mola(k)).toFixed(4)})`;
        s.style.color = a < 0.22 ? VERM : "#FFFFFF";
      }
    });
    marcador.style.display = n ? "none" : "";
    linhaTxt.style.marginLeft = "0px";
    const ultima = n ? letras[n - 1][0] : t0;
    const digitando = n && t - ultima < 0.45;
    cursor.style.opacity = digitando || ((t - t0) % 1.0) < 0.55 ? "1" : "0";
    campo.style.boxShadow = `inset 0 0 0 2px rgba(229,35,27,${(0.55 * clamp((t - t0 - 0.2) / 0.2)).toFixed(3)})`;
    const digitado = alvo.slice(0, n);

    // lista de contas
    const ul = clamp((t - tLista) / 0.14);
    lista.style.opacity = ul.toFixed(3);
    const uT = clamp((t - tTopo) / 0.3), eT = cam(uT);
    for (const Lr of linhas) {
      const ua = clamp((t - tLista - Lr.i * 0.04) / 0.22);
      let y = 14 * (1 - sai(ua));
      // a nossa sobe para o topo, as de cima descem uma linha
      if (Lr.nossa) y += -Lr.i * LIN_H * eT;
      else if (Lr.i < posNossa) y += LIN_H * eT;
      const pulo = Lr.nossa ? 1 + 0.035 * Math.sin(Math.PI * uT) : 1;
      Lr.pos.style.transform = `translateY(${y.toFixed(2)}px) scale(${pulo.toFixed(4)})`;
      Lr.pos.style.opacity = (clamp(ua * 1.6) * (Lr.nossa ? 1 : 1 - 0.6 * eT)).toFixed(3);
      if (Lr.rotulo) Lr.rotulo.textContent = digitado;
      if (Lr.nossa) {
        // brilho: acende ao chegar no topo, pulsa e assenta em 35%
        const ub = t - (tTopo + 0.22);
        const gb = ub < 0 ? 0 : ub < 0.12 ? ub / 0.12 : Math.max(0.42, 1 - (ub - 0.12) / 0.5 * 0.58);
        Lr.brilho.style.opacity = gb.toFixed(3);
        const uf = clamp((t - (tTopo + 0.26)) / 0.45);
        Lr.faixa.style.opacity = uf > 0 && uf < 1 ? (Math.sin(Math.PI * uf)).toFixed(3) : "0";
        Lr.faixa.style.transform = `translateX(${(-160 + (SW + 160) * cam(uf)).toFixed(1)}px) skewX(-18deg)`;
        // apertou: a linha clareia
        const up = t - (tToque - 0.06);
        const cl = up >= 0 && up < 0.3 ? 0.10 * Math.sin(Math.PI * clamp(up / 0.3)) : 0;   // fundo opaco: cobre as linhas que ela cruza
        Lr.lin.style.background = `rgb(${Math.round(18 + 237 * cl)},${Math.round(18 + 237 * cl)},${Math.round(21 + 234 * cl)})`;
      }
    }

    // o perfil abre empurrando a busca
    const uo = clamp((t - tAbre) / 0.34), eo = expo(uo);
    perfil.style.transform = uo >= 1 ? "none" : `translateX(${(100 * (1 - eo)).toFixed(3)}%)`;
    perfil.style.visibility = uo > 0 ? "visible" : "hidden";
    busca.style.transform = `translateX(${(-28 * eo).toFixed(3)}%)`;
    busca.style.filter = uo > 0 ? `brightness(${(1 - 0.5 * eo).toFixed(3)})` : "none";

    // avatar: anel se desenha, letras do creat sobem pela fenda do círculo, o ponto bate, a marca respira
    const ta = tAbre + 0.12;
    traco.setAttribute("stroke-dashoffset", (CA * (1 - cam(clamp((t - ta) / 0.45)))).toFixed(2));
    letrasAv.forEach((Lt) => {
      const a = clamp((t - ta - Lt.i * 0.04) / 0.26);
      Lt.el.setAttribute("opacity", clamp(a * 3).toFixed(3));
      Lt.el.setAttribute("transform", a >= 1 ? "" : `translate(0 ${((30 * (1 - molaLeve(a))) / sG).toFixed(2)})`);
    });
    const am = clamp((t - ta - 0.2) / 0.2);
    for (const q of mttAv) q.setAttribute("opacity", am.toFixed(3));
    const ab = t - (ta + 0.36);
    const ep = ab < 0 ? 0 : ab < 3 * Q ? 1.35 * sai(ab / (3 * Q)) : 1.35 - 0.35 * mola(clamp((ab - 3 * Q) / (4 * Q)));
    for (const q of pontoAv) {
      q.el.setAttribute("opacity", ep > 0 ? "1" : "0");
      q.el.setAttribute("transform", ep === 1 ? "" : `translate(${q.vx} ${q.vy}) scale(${ep.toFixed(4)}) translate(${-q.vx} ${-q.vy})`);
    }
    const resp = t > ta + 0.6 ? 1 + 0.01 * (1 - Math.cos(((t - ta - 0.6) / 2.2) * Math.PI * 2)) : 1;
    mG.svg.style.transform = `scale(${resp.toFixed(5)})`;

    // toques: chega em arco (x sai, y entra e sai), antecipação, aperta, onda, solta e some
    for (const tq of toques) {
      const T = tq.T, a0 = T - 0.42;
      const um = clamp((t - a0) / 0.3);
      const x = tq.a.x + (tq.de.x - tq.a.x) * (1 - sai(um)), y = tq.a.y + (tq.de.y - tq.a.y) * (1 - cam(um));
      // antecipação: cresce 8% (T-0,12 a T-0,06), aperta até 0,8 (T-0,06 a T), solta com mola
      let es2 = 1;
      if (t >= T - 0.12 && t < T - 0.06) es2 = 1 + 0.08 * sai((t - (T - 0.12)) / 0.06);
      else if (t >= T - 0.06 && t < T) es2 = 1.08 - 0.28 * cai((t - (T - 0.06)) / 0.06);
      else if (t >= T) es2 = 0.8 + 0.2 * mola(clamp((t - T) / 0.14));
      const op = clamp((t - a0) / 0.1) * (1 - clamp((t - T - 0.14) / 0.18));
      tq.g.style.opacity = op.toFixed(3);
      tq.g.style.transform = `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px)`;
      tq.dedo.style.transform = `scale(${es2.toFixed(4)})`;
      const uo2 = clamp((t - T) / 0.36);
      tq.onda.style.opacity = uo2 > 0 && uo2 < 1 ? (0.9 * (1 - uo2)).toFixed(3) : "0";
      tq.onda.style.transform = `scale(${(1 + 1.6 * sai(uo2)).toFixed(4)})`;
    }

    // Seguir -> Seguindo ✓
    const ds = t - tSegue;
    let eb = 1;
    if (ds >= -0.05 && ds < 0) eb = 1 - 0.06 * ((ds + 0.05) / 0.05);
    else if (ds >= 0) eb = 0.94 + 0.06 * mola(clamp(ds / 0.18));
    botao.style.transform = `scale(${eb.toFixed(4)})`;
    const uc = clamp(ds / 0.15);
    botao.style.background = uc <= 0 ? VERM : uc >= 1 ? "#2B2B31" : `rgb(${Math.round(229 + (43 - 229) * uc)},${Math.round(35 + (43 - 35) * uc)},${Math.round(27 + (49 - 27) * uc)})`;
    bSeguir.style.opacity = (1 - uc).toFixed(3);
    bSeguindo.style.opacity = uc.toFixed(3);
    if (numSeg) numSeg.el.textContent = ds >= 0.08 && typeof numSeg.v === "number" ? fmt(numSeg.v + 1) : fmt(numSeg.v);

    // corações sobem 0,6 s a partir do botão
    for (const h of coracoes) {
      const k = clamp((ds - h.atraso) / 0.6);
      if (k <= 0 || k >= 1) { h.el.style.opacity = "0"; continue; }
      const x = alvo2.x + 0.5 * h.x0 + h.dx * sai(k), y = alvo2.y - 10 - h.dy * sai(k);   // nascem do ponto do toque
      const sc = h.esc * (k < 0.2 ? mola(k / 0.2) : 1);
      h.el.style.opacity = (k < 0.6 ? 1 : 1 - (k - 0.6) / 0.4).toFixed(3);
      h.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) rotate(${(h.rot * k).toFixed(1)}deg) scale(${sc.toFixed(3)})`;
    }
    const k1 = clamp((ds - 0.06) / 0.6);
    mais1.style.opacity = k1 > 0 && k1 < 1 ? (k1 < 0.15 ? k1 / 0.15 : k1 > 0.7 ? (1 - k1) / 0.3 : 1).toFixed(3) : "0";
    mais1.style.transform = `translateY(${(-40 * sai(k1)).toFixed(1)}px) scale(${(0.7 + 0.3 * mola(clamp(k1 / 0.3))).toFixed(3)})`;
  });
}
