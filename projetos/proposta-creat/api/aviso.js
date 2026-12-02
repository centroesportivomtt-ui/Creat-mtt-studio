// Aviso automático no WhatsApp do Marcos a cada proposta nova (CallMeBot, grátis, só para o próprio número).
// Segredos ficam nas variáveis do projeto no Vercel: CALLMEBOT_APIKEY (secreta) e CALLMEBOT_PHONE (+55...).
// Nunca no repositório. Sem as variáveis, a função responde 503 e o app segue normal (o resumo já está no Base44).
const REF = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const vistos = new Map(); // ref -> horário (evita aviso repetido da mesma proposta nesta instância)
const porIp = new Map();  // ip -> [horários] (no máximo 3 avisos por minuto por IP)

module.exports = async function handler(req, res) {
  if (req.method !== "POST") { res.setHeader("Allow", "POST"); return res.status(405).end(); }
  const chave = process.env.CALLMEBOT_APIKEY, fone = process.env.CALLMEBOT_PHONE;
  if (!chave || !fone) return res.status(503).json({ ok: false, motivo: "aviso desligado" });

  let corpo = req.body;
  if (typeof corpo === "string") { try { corpo = JSON.parse(corpo); } catch (_) { corpo = null; } }
  const ref = corpo && String(corpo.ref || "");
  const resumo = corpo && String(corpo.resumo || "");
  if (!REF.test(ref) || resumo.length < 40 || resumo.length > 2500 || !resumo.includes("creat.MTT")) {
    return res.status(400).json({ ok: false });
  }

  const agora = Date.now();
  for (const [k, t] of vistos) if (agora - t > 3600e3) vistos.delete(k);
  if (vistos.has(ref)) return res.status(200).json({ ok: true, repetido: true });
  const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim() || "?";
  const lista = (porIp.get(ip) || []).filter((t) => agora - t < 60e3);
  if (lista.length >= 3) return res.status(429).json({ ok: false });
  lista.push(agora); porIp.set(ip, lista);

  const texto = `🟢 *Nova proposta pelo app*\n\n${resumo.slice(0, 1800)}\n\nref ${ref.slice(0, 8)} · veja tudo no Base44`;
  const url = `https://api.callmebot.com/whatsapp.php?phone=${encodeURIComponent(fone)}&text=${encodeURIComponent(texto)}&apikey=${encodeURIComponent(chave)}`;
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(15000) });
    if (!r.ok) return res.status(502).json({ ok: false });
    vistos.set(ref, agora);
    return res.status(200).json({ ok: true });
  } catch (_) {
    return res.status(502).json({ ok: false });
  }
};
