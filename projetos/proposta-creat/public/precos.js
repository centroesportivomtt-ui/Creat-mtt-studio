// Tabela de preços da Proposta creat.MTT (02/12/2026). O Marcos aprova ou ajusta AQUI e só aqui.
// Regra do dono: nada abaixo de R$ 1.500 por mês, em nenhuma combinação.
// É estimativa: o resultado mostra uma faixa e o Marcos confirma a proposta final.
(function (raiz) {
  const PISO = 1500;

  // Reels por mês -> valor base mensal (roteiro, direção, edição premium, legenda animada, cor, som, capa, relatório)
  const REELS = { 4: 1500, 8: 2400, 12: 3300, 16: 4200 };

  // Extras mensais
  const EXTRAS = {
    gestao:   { nome: "Gestão do perfil (posts, stories, legendas e agenda)", valor: 600 },
    trafego:  { nome: "Tráfego pago (gestão; a verba vai direto para a Meta)", valor: 700 },
    fotos:    { nome: "Fotos de produto para o mês", valor: 400 },
    vinheta:  { nome: "Logo animada e vinheta da marca nos vídeos", valor: 300 },
  };

  // Quem grava
  const CAPTACAO = {
    imersao: { nome: "Imersão creat: a equipe grava dentro da empresa", valor: 900 },
    misto:   { nome: "Misto: uma imersão por trimestre e o resto gravado por vocês com a nossa direção", valor: 450 },
    cliente: { nome: "Vocês gravam com roteiro e direção da creat; a gente edita", valor: 0 },
  };

  // Planos de referência (o que aparece na tabela do resultado)
  const PLANOS = [
    { id: "essencial", nome: "Essencial", preco: 1500,
      itens: ["4 Reels premium por mês", "Roteiro e direção de cada vídeo", "Edição com legenda animada, cor e som", "Capa de cada Reel e relatório do mês"] },
    { id: "crescimento", nome: "Crescimento", preco: 3000,
      itens: ["8 Reels premium por mês", "Gestão do perfil: posts, stories e legendas", "Calendário do mês aprovado com você", "Tudo do Essencial"] },
    { id: "completa", nome: "Gestão Completa + Imersão", preco: 5500,
      itens: ["12 Reels premium por mês", "Imersão creat: equipe gravando na empresa", "Gestão do perfil e tráfego pago", "Tudo do Crescimento"] },
  ];

  // Teto do orçamento informado (em R$/mês)
  const ORCAMENTO = {
    ate1500: { nome: "Até R$ 1.500", teto: 1500 },
    ate3000: { nome: "De R$ 1.500 a R$ 3.000", teto: 3000 },
    ate5000: { nome: "De R$ 3.000 a R$ 5.000", teto: 5000 },
    acima:   { nome: "Acima de R$ 5.000", teto: Infinity },
    indica:  { nome: "Quero ver o que vocês indicam", teto: Infinity },
  };

  const cem = (v) => Math.round(v / 100) * 100;

  // r = { reels: 4|8|12|16, extras: [ids], captacao: id, orcamento: id }
  function calcular(r) {
    let total = REELS[r.reels] ?? REELS[4];
    const linhas = [{ nome: `${r.reels || 4} Reels premium por mês`, valor: total }];
    const cap = CAPTACAO[r.captacao];
    if (cap) { total += cap.valor; if (cap.valor) linhas.push({ nome: cap.nome, valor: cap.valor }); }
    for (const id of r.extras || []) {
      const e = EXTRAS[id];
      if (e) { total += e.valor; linhas.push({ nome: e.nome, valor: e.valor }); }
    }
    const min = Math.max(PISO, cem(total));
    const max = Math.max(min + 300, cem(min * 1.2));
    const plano = min < 2400 ? PLANOS[0] : min < 4500 ? PLANOS[1] : PLANOS[2];
    const teto = (ORCAMENTO[r.orcamento] || ORCAMENTO.indica).teto;
    // o que cabe hoje: o maior plano de referência dentro do teto; nunca abaixo do piso
    let cabe = null;
    if (teto < min) cabe = [...PLANOS].reverse().find((p) => p.preco <= teto) || PLANOS[0];
    return { min, max, plano, cabe, linhas, total };
  }

  raiz.PRECOS = { PISO, REELS, EXTRAS, CAPTACAO, PLANOS, ORCAMENTO, calcular };
  if (typeof module !== "undefined") module.exports = raiz.PRECOS;
})(typeof window !== "undefined" ? window : globalThis);
