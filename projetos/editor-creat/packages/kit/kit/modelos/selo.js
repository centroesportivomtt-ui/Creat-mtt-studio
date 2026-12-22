// SELO: (a) assinatura animada da creat.MTT na abertura, numa "barra de endereço" de vidro; (b) cartão da cobertura com a logo do cliente.
// props: tipo:"assinatura" | "cobertura"; logo (padrão: marca OFICIAL em SVG); x,y; linhas; largura (assinatura, 300 px)
//   Regra do dono (02/12/2026): a marca não entra em selo, caixa ou quadrado de cor. Na assinatura, a barra de vidro
//   (caixa: true) e o monograma "c." em quadrado vermelho (aba: true) só aparecem se pedidos; o padrão é a marca
//   transparente sobre o plano, com o fio vermelho embaixo, respirando até sair.
import { MARCA_CLARA } from "../marca.js";

export default async function selo(ctx, c) {
  const { el, tl, EASE, W, aba, prog, ease } = ctx;
  const p = c.props, t0 = c.de;
  if (p.tipo === "assinatura") {
    const comCaixa = p.caixa === true;
    const barra = el("div", "", c.el, { position: "absolute", left: "50%", top: (p.y ?? 292) + "px", transform: "translateX(-50%)", display: "flex", alignItems: "center", gap: "18px",
      height: comCaixa ? "84px" : "auto", padding: comCaixa ? "0 30px 0 18px" : "0 0 14px 0",
      background: comCaixa ? "rgba(14,14,16,0.84)" : "none", borderRadius: "16px", boxShadow: comCaixa ? "0 14px 40px rgba(0,0,0,0.4)" : "none" });
    const a = p.aba === true ? aba(barra, 54, { position: "relative", flex: "0 0 auto" }) : null;
    const img = el("img", "", barra, comCaixa ? { height: "46px", display: "block" }
      : { width: (p.largura ?? 300) + "px", display: "block", filter: "drop-shadow(0 2px 8px rgba(0,0,0,0.55))" });
    img.src = p.logo ?? MARCA_CLARA; await img.decode().catch(() => {});
    const fio = el("div", "", barra, { position: "absolute", left: "0", bottom: "0", height: "4px", width: "100%", background: "#FF1A1A", transformOrigin: "0 50%", borderRadius: comCaixa ? "0 0 16px 16px" : "2px" });
    tl.fromTo(barra, { clipPath: "inset(-20% 50% -20% 50% round 16px)" }, { clipPath: "inset(-20% 0% -20% 0% round 16px)", duration: 0.32, ease: EASE.chegada }, t0);
    if (a) tl.fromTo(a, { rotation: -270, scale: 0.3 }, { rotation: 0, scale: 1, duration: 0.5, ease: EASE.mola }, t0 + 0.04);
    tl.fromTo(img, { clipPath: "inset(-20% 100% -20% 0%)", x: -14 }, { clipPath: "inset(-20% 0% -20% 0%)", x: 0, duration: 0.42, ease: EASE.chegada }, t0 + 0.14);
    tl.fromTo(fio, { scaleX: 0 }, { scaleX: 1, duration: 0.5, ease: "power2.inOut" }, t0 + 0.2);
    // nunca parada: respiro 1,00 <-> 1,02 entre a entrada e a saída
    const r0 = t0 + 0.56;
    ctx.aCada((t) => { img.style.scale = t < r0 ? "1" : (1 + 0.01 * (1 - Math.cos(((t - r0) / 1.8) * Math.PI * 2))).toFixed(5); });
    // 22/12 (açougue v9, 9,8 s: a cortina da saída deixava «PER KAL» no ar): sai INTEIRO, sem recortar palavra (ver rotulo.js)
    tl.to(barra, { opacity: 0, x: -24, duration: 0.24, ease: EASE.saida, immediateRender: false }, c.ate - 0.26);
    return;
  }
  // cobertura
  const x = p.x ?? 60, y = p.y ?? 380;
  const card = el("div", "mk-chip", c.el, { position: "absolute", left: x + "px", top: y + "px", display: "flex", alignItems: "center", gap: "22px", padding: "18px 28px 18px 22px",
    background: "rgba(14,14,16,0.84)", borderRadius: "8px", borderLeft: "6px solid #FF1A1A", boxShadow: "0 16px 40px rgba(0,0,0,0.35)" });
  const img = el("img", "", card, { height: (p.altura ?? 96) + "px", display: "block" });
  img.src = p.logo; await img.decode().catch(() => {});
  const tx = el("div", "", card, {});
  const l1 = el("div", "", tx, { font: "700 19px 'JetBrains Mono'", letterSpacing: "0.14em", color: "#F5B84D" }); l1.textContent = p.linhas[0];
  const l2 = el("div", "mk-display", tx, { fontSize: "56px", lineHeight: "1.05", marginTop: "4px" }); l2.textContent = p.linhas[1];
  const l3 = el("div", "", tx, { font: "700 18px 'JetBrains Mono'", letterSpacing: "0.10em", color: "rgba(241,235,226,0.75)", marginTop: "4px" }); l3.textContent = p.linhas[2];
  tl.fromTo(card, { clipPath: "inset(0% 100% 0% 0% round 8px)" }, { clipPath: "inset(0% 0% 0% 0% round 8px)", duration: 0.45, ease: EASE.chegada }, t0);
  tl.fromTo(img, { scale: 0.6, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.4, ease: EASE.mola }, t0 + 0.12);
  tl.fromTo([l1, l2, l3], { x: -18, opacity: 0 }, { x: 0, opacity: 1, duration: 0.3, ease: EASE.chegada, stagger: 0.07 }, t0 + 0.2);
  tl.to(card, { opacity: 0, x: -16, duration: 0.24, ease: EASE.saida, immediateRender: false }, c.ate - 0.26);
  ctx.exigir({ tipo: "seguro", alvo: `[data-id="${c.id}"] .mk-chip`, de: c.de + 0.6, ate: c.ate - 0.3 });
}
