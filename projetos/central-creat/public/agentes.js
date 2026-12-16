// Os agentes da Central. Rodam aqui no aparelho, por regra, sem custo: montam a lista, conferem e escrevem o resumo.
// (Se um dia a equipe decidir ligar IA de verdade, é aqui que ela entra, com chave só no servidor e o "pode" do dono.)
(function () {
  const EQUIPE = [
    { id: "nimbus", nome: "Nimbus", cargo: "monta e organiza", cor: "#7c8cff" },
    { id: "crivo", nome: "Crivo", cargo: "confere", cor: "#34d399" },
    { id: "verbo", nome: "Verbo", cargo: "escreve o resumo", cor: "#e9a400" },
  ];
  const soma = (iso, d) => { if (!iso) return ""; const x = new Date(iso + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() + d); return x.toISOString().slice(0, 10); };

  // Nimbus: monta os itens do tipo escolhido, com prazos a partir da data do trabalho
  function montar(tipo, ctx) {
    const m = window.MODELOS[tipo] || window.MODELOS.rotina;
    return m.itens.map(([texto, area, obrigatorio, d]) => ({ texto, area, obrigatorio, resp: "", prazo: ctx.data ? soma(ctx.data, d) : "" }));
  }

  // Nimbus: o que merece atenção agora
  function briefing(estado, hoje) {
    const R = { atrasados: [], hoje: [], semResp: 0, abertas: 0, vencidas: [], proximas: [] };
    const cli = Object.fromEntries((estado.clientes || []).map((c) => [c.id, c]));
    for (const l of estado.listas || []) {
      if (l.status !== "aberta") continue;
      R.abertas++;
      const c = cli[l.clienteId] || { nome: "?" };
      const pend = (l.itens || []).filter((i) => !i.feito);
      for (const i of pend) {
        if (!i.resp) R.semResp++;
        const prazo = i.prazo || l.data;
        if (!prazo) continue;
        if (prazo < hoje) R.atrasados.push({ l, i, c, prazo });
        else if (prazo === hoje) R.hoje.push({ l, i, c, prazo });
      }
      if (l.data && l.data < hoje && pend.length) R.vencidas.push({ l, c, falta: pend.length });
      if (l.data && l.data > hoje && l.data <= soma(hoje, 7)) R.proximas.push({ l, c });
    }
    R.proximas.sort((a, b) => a.l.data.localeCompare(b.l.data));
    return R;
  }
  function falaNimbus(R) {
    if (!R.abertas) return "Nenhum checklist aberto. Quando surgir um trabalho, é só criar que eu monto.";
    const p = [];
    if (R.atrasados.length) p.push(`${R.atrasados.length} ${R.atrasados.length === 1 ? "item atrasado" : "itens atrasados"}`);
    if (R.hoje.length) p.push(`${R.hoje.length} para fechar hoje`);
    if (R.proximas.length) p.push(`${R.proximas.length} ${R.proximas.length === 1 ? "trabalho" : "trabalhos"} nos próximos 7 dias`);
    if (!p.length) return `${R.abertas} ${R.abertas === 1 ? "checklist aberto" : "checklists abertos"} e nada vencido. Segue o plano.`;
    return p.join(", ") + ".";
  }

  // Crivo: confere uma lista (usado na tela e antes de concluir)
  function conferir(l, hoje) {
    const itens = l.itens || [], feitos = itens.filter((i) => i.feito).length;
    const obrig = itens.filter((i) => i.obrigatorio && !i.feito);
    const atras = itens.filter((i) => !i.feito && (i.prazo || l.data) && (i.prazo || l.data) < hoje);
    const semResp = itens.filter((i) => !i.feito && !i.resp);
    const notas = [];
    if (!itens.length) notas.push("A lista está vazia.");
    if (obrig.length) notas.push(`Faltam ${obrig.length} obrigatório(s) para poder concluir.`);
    if (atras.length) notas.push(`${atras.length} item(ns) já passou do prazo.`);
    if (semResp.length && itens.length) notas.push(`${semResp.length} item(ns) sem responsável.`);
    return { total: itens.length, feitos, pct: itens.length ? Math.round((feitos / itens.length) * 100) : 0, obrig, atras, semResp, notas, ok: itens.length > 0 && !obrig.length };
  }

  // Verbo: resumo pronto para o cliente (a equipe copia e envia; a casa não manda mensagem sozinha)
  const fmt = (s) => (s ? s.slice(8, 10) + "/" + s.slice(5, 7) : "");
  function resumo(l, c) {
    const cf = conferir(l, "0000-00-00");
    const feitos = (l.itens || []).filter((i) => i.feito), faltam = (l.itens || []).filter((i) => !i.feito);
    const L = [`Olá! Segue o andamento de "${l.titulo}"${l.data ? " (" + fmt(l.data) + ")" : ""} — ${c ? c.nome : ""}.`, "", `Já feito (${feitos.length} de ${cf.total}):`];
    feitos.slice(0, 12).forEach((i) => L.push("✅ " + i.texto));
    if (faltam.length) { L.push("", "Falta:"); faltam.slice(0, 12).forEach((i) => L.push("▫️ " + i.texto + (i.prazo ? " (até " + fmt(i.prazo) + ")" : ""))); }
    L.push("", "Qualquer ajuste, é só chamar. — creat.MTT");
    return L.join("\n");
  }
  window.AGENTES = { EQUIPE, montar, briefing, falaNimbus, conferir, resumo, soma };
})();
