// Aviso automático no WhatsApp do Marcos a cada proposta nova.
// Caminho 1 (oficial): WhatsApp Cloud API da Meta, com modelo aprovado. Variáveis no Vercel:
//   WHATSAPP_TOKEN (secreta, token permanente de usuário do sistema), WHATSAPP_PHONE_ID (id do número remetente),
//   WHATSAPP_TO (opcional; padrão CALLMEBOT_PHONE), WHATSAPP_TEMPLATE (padrão nova_proposta), WHATSAPP_LANG (padrão pt_BR).
// Caminho 2 (reserva, grátis): CallMeBot, com CALLMEBOT_APIKEY (secreta) e CALLMEBOT_PHONE.
// Nada disso fica no repositório. Sem nenhum dos dois configurado, responde 503 e o app segue normal.
const REF = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const GRAPH = "https://graph.facebook.com/v23.0";
const vistos = new Map(); // ref -> horário (não repete aviso da mesma proposta nesta instância)
const porIp = new Map();  // ip -> [horários] (no máximo 3 avisos por minuto por IP)

// parâmetro de modelo em uma linha só, sem tab e sem espaços repetidos (regra da Meta para parâmetros)
const umaLinha = (t, max) => t.replace(/\s*\n+\s*/g, " | ").replace(/\t/g, " ").replace(/ {2,}/g, " ").trim().slice(0, max);

async function viaMeta(resumo, ref) {
  const token = process.env.WHATSAPP_TOKEN, id = process.env.WHATSAPP_PHONE_ID;
  const para = String(process.env.WHATSAPP_TO || process.env.CALLMEBOT_PHONE || "").replace(/\D/g, "");
  if (!token || !id || !para) return null;
  const enviar = (corpo) => fetch(`${GRAPH}/${encodeURIComponent(id)}/messages`, {
    method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ messaging_product: "whatsapp", recipient_type: "individual", to: para, ...corpo }),
    signal: AbortSignal.timeout(15000),
  });
  const r = await enviar({ type: "template", template: {
    name: process.env.WHATSAPP_TEMPLATE || "nova_proposta",
    language: { code: process.env.WHATSAPP_LANG || "pt_BR" },
    components: [{ type: "body", parameters: [{ type: "text", text: umaLinha(resumo, 900) }] }],
  } });
  if (r.ok) return true;
  // reserva: texto livre funciona se o Marcos falou com o número nas últimas 24 h
  const t = await enviar({ type: "text", text: { preview_url: false, body: `🟢 Nova proposta pelo app\n\n${resumo.slice(0, 3500)}\n\nref ${ref.slice(0, 8)}` } });
  return t.ok;
}

async function viaCallMeBot(resumo, ref) {
  const chave = process.env.CALLMEBOT_APIKEY, fone = process.env.CALLMEBOT_PHONE;
  if (!chave || !fone) return null;
  const texto = `🟢 *Nova proposta pelo app*\n\n${resumo.slice(0, 1800)}\n\nref ${ref.slice(0, 8)} · veja tudo no Base44`;
  const r = await fetch(`https://api.callmebot.com/whatsapp.php?phone=${encodeURIComponent(fone)}&text=${encodeURIComponent(texto)}&apikey=${encodeURIComponent(chave)}`, { signal: AbortSignal.timeout(15000) });
  return r.ok;
}

module.exports = async function handler(req, res) {
  if (req.method !== "POST") { res.setHeader("Allow", "POST"); return res.status(405).end(); }
  const meta = process.env.WHATSAPP_TOKEN && process.env.WHATSAPP_PHONE_ID;
  const cmb = process.env.CALLMEBOT_APIKEY && process.env.CALLMEBOT_PHONE;
  if (!meta && !cmb) return res.status(503).json({ ok: false, motivo: "aviso desligado" });

  let corpo = req.body;
  if (typeof corpo === "string") { try { corpo = JSON.parse(corpo); } catch (_) { corpo = null; } }
  const ref = corpo && String(corpo.ref || "");
  const resumo = corpo && String(corpo.resumo || "");
  if (!REF.test(ref) || resumo.length < 40 || resumo.length > 4000 || !resumo.includes("creat.MTT")) {
    return res.status(400).json({ ok: false });
  }

  const agora = Date.now();
  for (const [k, t] of vistos) if (agora - t > 3600e3) vistos.delete(k);
  if (vistos.has(ref)) return res.status(200).json({ ok: true, repetido: true });
  const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim() || "?";
  const lista = (porIp.get(ip) || []).filter((t) => agora - t < 60e3);
  if (lista.length >= 3) return res.status(429).json({ ok: false });
  lista.push(agora); porIp.set(ip, lista);

  try {
    let ok = meta ? await viaMeta(resumo, ref) : null;
    let canal = "meta";
    if (!ok && cmb) { ok = await viaCallMeBot(resumo, ref); canal = "callmebot"; }
    if (!ok) return res.status(502).json({ ok: false });
    vistos.set(ref, agora);
    return res.status(200).json({ ok: true, canal });
  } catch (_) {
    return res.status(502).json({ ok: false });
  }
};
