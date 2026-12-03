// Tabela de preços da Proposta creat.MTT (02/12/2026). O Marcos aprova ou ajusta AQUI e só aqui.
// Regra do dono: gestão mensal nunca abaixo de R$ 1.500 por mês; projeto avulso nunca abaixo de R$ 300.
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
    // versão para caber no orçamento: a proposta do próprio cliente, enxugada (menos Reels, menos extras, gravação mais leve)
    let cabe = null;
    if (teto < min && !r._interno) cabe = versaoQueCabe(r, teto);
    return { min, max, plano, cabe, linhas, total };
  }

  function subconjuntos(lista) {
    const out = [[]];
    for (const x of lista) for (const s of out.slice()) out.push([...s, x]);
    return out;
  }
  // procura a combinação mais completa (maior valor) que ainda cabe no teto; nunca abaixo do piso
  function versaoQueCabe(r, teto) {
    let melhor = null;
    const reels = [4, 8, 12, 16].filter((q) => q <= (r.reels || 4));
    const caps = r.captacao ? [...new Set([r.captacao, "misto", "cliente"])] : ["cliente"];
    for (const q of reels) for (const cap of caps) for (const ex of subconjuntos(r.extras || [])) {
      const c = calcular({ reels: q, captacao: cap, extras: ex, orcamento: "indica", _interno: true });
      if (c.min <= Math.max(teto, PISO) && (!melhor || c.min > melhor.min)) melhor = c;
    }
    return melhor;
  }

  // ---------------- projetos avulsos (valor único) ----------------
  // Regra do dono (03/12): R$ 1.500 é piso só da GESTÃO mensal (contrato com cronograma). Avulso tem piso de R$ 300.
  // Valores-base: site alinhado ao Porta Aberta (Abertura R$ 497, preço praticado pela casa); vídeo e evento são hipótese
  // de partida para o Marcos aprovar. Sem teto: a faixa sobe conforme o que o cliente escolhe.
  const PISO_AVULSO = 300;
  const VIDEO = {
    tipo: {
      edicao:   { nome: "Reels editado a partir do seu material", valor: 300 },
      gravado:  { nome: "Reels com gravação da equipe", valor: 650 },
      anuncio:  { nome: "Anúncio em vídeo com roteiro e versões", valor: 900 },
      institucional: { nome: "Vídeo institucional de até 2 minutos (roteiro, gravação, entrevistas e edição completa)", valor: 2800 },
      logo:     { nome: "Logo animada ou vinheta da marca", valor: 350 },
    },
    desconto: { 1: 1, 3: 0.9, 5: 0.82 },
  };
  const IA = {
    duracao: { d15: { nome: "até 15 segundos", valor: 600 }, d30: { nome: "até 30 segundos", valor: 900 }, d60: { nome: "até 60 segundos", valor: 1500 } },
    desconto: { 1: 1, 3: 0.88, 5: 0.8 },
    // mascote não é só desenho: criação do personagem, animação e o kit de entrega para a empresa usar
    mascote: { nome: "Mascote da marca: criação, animação e kit de entrega (poses, expressões e arquivos)", valor: 1500 },
  };
  const EVENTO = {
    duracao: { ate4: { nome: "até 4 horas", valor: 1000 }, dia: { nome: "um dia inteiro", valor: 1800 }, dias: { nome: "dois dias ou mais", valor: 3200 } },
    entregas: { reels_dia: { nome: "Reels editados no mesmo dia", valor: 450 }, fotos: { nome: "Fotos tratadas do evento", valor: 400 }, stories: { nome: "Stories ao vivo durante o evento", valor: 350 }, depoimentos: { nome: "Depoimentos e entrevistas editados", valor: 500 } },
  };
  const SITE = {
    tipo: { rapido: { nome: "Site rápido com a cara da marca (pronto em horas)", valor: 497 }, landing: { nome: "Página de vendas (landing page)", valor: 900 },
      catalogo: { nome: "Catálogo ou cardápio com pedido no WhatsApp", valor: 1200 }, institucional: { nome: "Site institucional completo", valor: 1800 }, loja: { nome: "Loja virtual", valor: 3500 } },
    extras: { conteudo: { nome: "Textos e fotos produzidos pela creat", valor: 400 }, whatsapp: { nome: "Integração com WhatsApp e agendamento", valor: 200 }, video: { nome: "Vídeo de apresentação na página", valor: 600 } },
  };
  // faixas de investimento para projeto avulso (as da gestão mensal ficam em ORCAMENTO)
  const ORCAMENTO_AVULSO = {
    ate500:  { nome: "Até R$ 500", teto: 500 },
    ate1500: { nome: "De R$ 500 a R$ 1.500", teto: 1500 },
    ate3000: { nome: "De R$ 1.500 a R$ 3.000", teto: 3000 },
    acima:   { nome: "Acima de R$ 3.000", teto: Infinity },
    indica:  { nome: "Quero ver o que vocês indicam", teto: Infinity },
  };

  // r.projeto: video | ia | evento | site. Devolve a mesma forma de calcular(), com unico: true.
  function calcularProjeto(r) {
    let total = 0; const linhas = [];
    if (r.projeto === "video") {
      const t = VIDEO.tipo[r.vid_tipo] || VIDEO.tipo.edicao; const q = Number(r.vid_qtd) || 1;
      const sub = Math.round(t.valor * q * (VIDEO.desconto[q] || 1));
      total += sub; linhas.push({ nome: `${q > 1 ? q + " × " : ""}${t.nome}${q > 1 ? " (preço de pacote)" : ""}`, valor: sub });
    } else if (r.projeto === "ia") {
      const d = IA.duracao[r.ia_duracao] || IA.duracao.d15; const q = Number(r.ia_qtd) || 1;
      const sub = Math.round(d.valor * q * (IA.desconto[q] || 1));
      total += sub; linhas.push({ nome: `${q} ${q > 1 ? "vídeos" : "vídeo"} com IA, ${d.nome}${q > 1 ? " (preço de pacote)" : ""}`, valor: sub });
      if (r.ia_tipo === "mascote") { total += IA.mascote.valor; linhas.push(IA.mascote); }
    } else if (r.projeto === "evento") {
      const d = EVENTO.duracao[r.ev_duracao] || EVENTO.duracao.ate4;
      total += d.valor; linhas.push({ nome: `Cobertura de ${d.nome} com filme do evento (aftermovie)`, valor: d.valor });
      for (const id of r.ev_entregas || []) { const e = EVENTO.entregas[id]; if (e) { total += e.valor; linhas.push(e); } }
    } else if (r.projeto === "site") {
      const t = SITE.tipo[r.site_tipo] || SITE.tipo.rapido;
      total += t.valor; linhas.push(t);
      for (const id of r.site_extras || []) { const e = SITE.extras[id]; if (e) { total += e.valor; linhas.push(e); } }
    }
    const min = Math.max(PISO_AVULSO, total < 1000 ? Math.round(total / 10) * 10 : cem(total));
    const max = Math.max(min + 100, total < 1000 ? Math.round((min * 1.25) / 10) * 10 : cem(min * 1.2));
    const teto = (ORCAMENTO_AVULSO[r.orcamento] || ORCAMENTO_AVULSO.indica).teto;
    return { min, max, linhas, total, unico: true, cabeNoOrcamento: teto >= min, plano: null, cabe: null };
  }

  raiz.PRECOS = { PISO, PISO_AVULSO, REELS, EXTRAS, CAPTACAO, PLANOS, ORCAMENTO, ORCAMENTO_AVULSO, VIDEO, IA, EVENTO, SITE, calcular, calcularProjeto };
  if (typeof module !== "undefined") module.exports = raiz.PRECOS;
})(typeof window !== "undefined" ? window : globalThis);
