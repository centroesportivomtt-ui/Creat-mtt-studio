// Central creat.MTT: acesso da equipe, checklists por cliente/evento/visita e os produtos da casa.
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const A = window.AGENTES, M = window.MODELOS;
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));

  const S = { tok: null, eu: null, e: null, aba: "hoje", cli: null, lista: null, aberto: null, verFeitas: false, folha: null, logoOk: false, membros: null, prodAberto: null };
  const CH = "central.sessao";
  const guardar = (v) => { try { v ? localStorage.setItem(CH, v) : localStorage.removeItem(CH); } catch {} };
  const lerSessao = () => { try { return localStorage.getItem(CH); } catch { return null; } };

  const hoje = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
  const fmt = (s) => (s ? s.slice(8, 10) + "/" + s.slice(5, 7) : "");
  const ago = (iso) => { const m = Math.round((Date.now() - new Date(iso)) / 60000); return m < 1 ? "agora" : m < 60 ? m + " min" : m < 1440 ? Math.round(m / 60) + " h" : Math.round(m / 1440) + " d"; };

  function aviso(txt, ruim) {
    const el = $("#aviso"); el.textContent = txt; el.className = "aviso" + (ruim ? " ruim" : ""); el.hidden = false;
    clearTimeout(aviso.t); aviso.t = setTimeout(() => (el.hidden = true), ruim ? 6000 : 3000);
  }

  async function api(acao, extra) {
    const r = await fetch("/api/d", { method: "POST", headers: { "Content-Type": "application/json", ...(S.tok ? { Authorization: "Bearer " + S.tok } : {}) }, body: JSON.stringify({ acao, ...extra }) });
    let j = {}; try { j = await r.json(); } catch {}
    if (r.status === 401 && j.sair) { sair(true); throw new Error(j.erro); }
    if (!r.ok) throw new Error(j.erro || "Algo deu errado. Tente de novo.");
    return j;
  }
  async function op(tipo, dados) {
    const j = await api("op", { tipo, dados });
    S.e = j.estado;
    return j;
  }
  async function recarregar(silencioso) {
    try { const j = await api("estado"); S.e = j.estado; S.eu = j.eu; if (!silencioso || !S.folha) render(); } catch (err) { if (!silencioso) aviso(err.message, true); }
  }

  function sair(vencida) {
    S.tok = null; S.eu = null; S.e = null; S.aba = "hoje"; S.cli = null; S.lista = null; S.aberto = null; S.membros = null; S.prodAberto = null; guardar(null);
    if (vencida) aviso("Sessão vencida. Entre de novo.", true);
    render();
  }

  // ---------- partes comuns ----------
  const cliente = (id) => (S.e.clientes || []).find((c) => c.id === id);
  const ini = (n) => n.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  // creat.MTT: sempre o vetor oficial animado, sem caixa (regra da casa). Os outros: logo em vetor sobre uma placa da cor da marca.
  const logoCli = (c) => (c.id === "mtt" ? `<span class="logo-mtt" data-logo-mtt aria-label="creat.MTT"></span>` : `<span class="logo" style="--c:${esc(c.cor)}">${c.logo ? `<img src="${esc(c.logo)}" alt="${esc(c.nome)}">` : esc(ini(c.nome))}</span>`);
  function animarLogosMtt() { document.querySelectorAll("[data-logo-mtt]").forEach((el) => { if (!el.dataset.ok) { el.dataset.ok = "1"; window.LOGO.animar(el, { rapido: true }).catch(() => {}); } }); }
  const rosto = (id) => { const a = A.EQUIPE.find((x) => x.id === id); return `<span class="rosto">${window.AVATAR(a.id, a.cor)}</span>`; };

  function chipPrazo(i, l) {
    const p = i.prazo || l.data; if (!p || i.feito) return "";
    const h = hoje();
    return `<span class="chip ${p < h ? "ruim" : p === h ? "alerta" : ""}">${p < h ? "atrasado " : p === h ? "hoje " : "até "}${fmt(p)}</span>`;
  }
  const progresso = (l) => A.conferir(l, hoje());

  // ---------- login ----------
  function telaLogin() {
    $("#app").innerHTML = `
      <div class="login">
        <div class="logo-grande" id="logoGrande" aria-label="creat.MTT"></div>
        <div style="text-align:center"><h1>Central da equipe</h1><p class="mudo">Checklists e produtos da casa. Entre com o seu nome e o seu código.</p></div>
        <form id="formLogin" class="cartao campos" autocomplete="on">
          <label>Seu nome<input id="lgNome" name="username" autocomplete="username" autocapitalize="words" required maxlength="40"></label>
          <label>Seu código<input id="lgCod" name="password" type="password" autocomplete="current-password" required maxlength="64"></label>
          <p class="erro" id="lgErro" role="alert"></p>
          <button class="btn prim" id="lgBtn" type="submit">Entrar</button>
          <p class="mudo pequeno">Não tem código? Peça ao administrador.</p>
        </form>
      </div>`;
    window.LOGO.animar($("#logoGrande"), { rapido: false }).catch(() => {});
    $("#formLogin").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const b = $("#lgBtn"); b.disabled = true; $("#lgErro").textContent = "";
      try {
        const j = await api("login", { nome: $("#lgNome").value, codigo: $("#lgCod").value });
        S.tok = j.token; S.eu = j.eu; guardar(j.token);
        await recarregar(); S.logoOk = false; render();
      } catch (err) { $("#lgErro").textContent = err.message; b.disabled = false; }
    });
  }

  // ---------- casca ----------
  function casca() {
    $("#topo").hidden = false; $("#abas").hidden = false;
    $("#quemNome").textContent = S.eu.nome + (S.eu.admin ? " · admin" : "");
    if (!S.logoOk) { S.logoOk = true; window.LOGO.animar($("#logoTopo"), { rapido: true }).catch(() => {}); }
    const abas = [["hoje", "🏠", "Hoje"], ["listas", "✅", "Checklists"], ["produtos", "🧩", "Produtos"], ["marcas", "🎨", "Marcas"]];
    if (S.eu.admin) abas.push(["equipe", "👥", "Equipe"]);
    $("#abas").innerHTML = abas.map(([k, i, t]) => `<button type="button" data-aba="${k}" ${S.aba === k ? 'aria-current="page"' : ""}><span class="i">${i}</span>${t}</button>`).join("");
  }

  function render() {
    if (!S.tok || !S.e) { $("#topo").hidden = true; $("#abas").hidden = true; if (S.tok && !S.e) { $("#app").innerHTML = '<p class="mudo" style="padding:30px;text-align:center">Carregando…</p>'; return; } telaLogin(); return; }
    if (S.aba === "equipe" && !S.eu.admin) S.aba = "hoje";
    casca();
    const v = { hoje: vHoje, listas: vListas, produtos: vProdutos, marcas: vMarcas, equipe: vEquipe }[S.aba] || vHoje;
    $("#app").innerHTML = v();
    animarLogosMtt();
  }

  // ---------- HOJE ----------
  function vHoje() {
    const R = A.briefing(S.e, hoje());
    const cardItem = (x) => `<li><button class="tarefa" data-abrir="${x.l.id}"><span class="t"><b>${esc(x.i.texto)}</b><small>${esc(x.c.nome)} · ${esc(x.l.titulo)}${x.i.resp ? " · " + esc(x.i.resp) : " · sem responsável"}</small></span><span class="chip ${x.prazo < hoje() ? "ruim" : "alerta"}">${x.prazo < hoje() ? "atrasado" : "hoje"} ${fmt(x.prazo)}</span></button></li>`;
    const log = (S.e.log || []).slice(0, 8);
    return `<div class="pilha">
      <div><h1>Olá, ${esc(S.eu.nome.split(" ")[0])}.</h1><p class="mudo">${new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" })}</p></div>
      <div class="cartao fala">${rosto("nimbus")}<div><b>Nimbus</b><p>${esc(A.falaNimbus(R))}</p></div></div>
      <div class="numeros">
        <div class="num ${R.atrasados.length ? "alerta" : ""}"><b>${R.atrasados.length}</b><small>atrasados</small></div>
        <div class="num ${R.hoje.length ? "hoje" : ""}"><b>${R.hoje.length}</b><small>para hoje</small></div>
        <div class="num"><b>${R.semResp}</b><small>sem responsável</small></div>
      </div>
      ${R.atrasados.length ? `<section class="pilha"><h2>Atrasados</h2><ul class="lista-u">${R.atrasados.slice(0, 8).map(cardItem).join("")}</ul></section>` : ""}
      ${R.hoje.length ? `<section class="pilha"><h2>Para hoje</h2><ul class="lista-u">${R.hoje.slice(0, 8).map(cardItem).join("")}</ul></section>` : ""}
      ${R.proximas.length ? `<section class="pilha"><h2>Próximos 7 dias</h2><ul class="lista-u">${R.proximas.map((x) => `<li><button class="tarefa" data-abrir="${x.l.id}"><span class="t"><b>${esc(x.l.titulo)}</b><small>${esc(x.c.nome)}</small></span><span class="chip">${fmt(x.l.data)}</span></button></li>`).join("")}</ul></section>` : ""}
      ${!R.atrasados.length && !R.hoje.length ? '<p class="mudo">Nada vencendo hoje. Abra um checklist ou crie um novo.</p>' : ""}
      <div class="linha-btn"><button class="btn prim" data-novo-checklist="">+ Novo checklist</button></div>
      <section class="pilha"><h2>A equipe de agentes</h2>
        <div class="agentes">${A.EQUIPE.map((a) => `<div class="ag">${rosto(a.id)}<div><b>${a.nome}</b><small>${a.cargo}</small></div></div>`).join("")}</div>
        <p class="mudo pequeno">Eles montam o checklist do trabalho, conferem os obrigatórios antes de concluir e escrevem o resumo para o cliente. A mensagem quem envia é a equipe.</p></section>
      <section class="pilha"><h2>Atividade recente</h2><ul class="lista-u atividade">${log.map((x) => `<li>${esc(x.txt)} <span class="pequeno">· ${ago(x.t)}</span></li>`).join("")}</ul></section>
    </div>`;
  }

  // ---------- CHECKLISTS ----------
  function vListas() {
    if (S.lista) return vLista();
    if (S.cli) return vCliente();
    const h = hoje();
    return `<div class="pilha"><div class="cab"><h1>Clientes</h1><button class="btn prim peq" data-novo-checklist="">+ Checklist</button></div>
      <div class="grade">${S.e.clientes.map((c) => {
        const ab = S.e.listas.filter((l) => l.clienteId === c.id && l.status === "aberta");
        const at = ab.reduce((n, l) => n + l.itens.filter((i) => !i.feito && (i.prazo || l.data) && (i.prazo || l.data) < h).length, 0);
        return `<button class="cli" data-cli="${c.id}">${logoCli(c)}<b>${esc(c.nome)}</b><small>${ab.length} aberto${ab.length === 1 ? "" : "s"}${at ? ` · <span style="color:var(--ruim)">${at} atrasado${at === 1 ? "" : "s"}</span>` : ""}</small></button>`;
      }).join("")}
      <button class="cli novo" data-novo-cliente=""><span class="logo" style="--c:var(--bg2);color:var(--tinta2)">+</span><b>Novo cliente</b><small>evento, empresa ou visita</small></button></div></div>`;
  }

  function cartaoLista(l) {
    const cf = progresso(l);
    return `<button class="cartao-l" data-lista="${l.id}">
      <div class="topo-l"><b>${esc((M[l.tipo] || {}).ico || "")} ${esc(l.titulo)}</b><span class="chip ${l.status === "concluida" ? "ok" : ""}">${l.status === "concluida" ? "concluído" : l.status === "arquivada" ? "arquivado" : cf.pct + "%"}</span></div>
      <div class="barra"><i style="width:${cf.pct}%"></i></div>
      <div class="chips"><span class="chip">${cf.feitos}/${cf.total} itens</span>${l.data ? `<span class="chip">${fmt(l.data)}${l.hora ? " " + esc(l.hora) : ""}</span>` : ""}${cf.atras.length ? `<span class="chip ruim">${cf.atras.length} atrasado(s)</span>` : ""}</div></button>`;
  }

  function vCliente() {
    const c = cliente(S.cli); if (!c) { S.cli = null; return vListas(); }
    const ls = S.e.listas.filter((l) => l.clienteId === c.id);
    const ab = ls.filter((l) => l.status === "aberta"), fim = ls.filter((l) => l.status !== "aberta");
    return `<div class="pilha">
      <div class="cab"><button class="link" data-voltar="cli">← Clientes</button></div>
      <div class="cartao fala" style="align-items:center"><div class="cli" style="border:0;background:none;min-height:0;padding:0">${logoCli(c)}</div><div style="flex:1;min-width:0"><h1 style="overflow-wrap:anywhere">${esc(c.nome)}</h1><p class="mudo">${c.tipo === "fixo" ? "Cliente fixo" : "Cliente cadastrado"}</p></div></div>
      <div class="linha-btn"><button class="btn prim" data-novo-checklist="${c.id}">+ Novo checklist</button><label class="btn peq" style="display:inline-grid;place-items:center;cursor:pointer;margin:0">Trocar logo<input type="file" accept="image/png,image/jpeg,image/webp" data-logo="${c.id}" hidden></label>${c.tipo === "novo" && S.eu.admin ? `<button class="btn peq perigo" data-rm-cli="${c.id}">Remover cliente</button>` : ""}</div>
      <section class="pilha"><h2>Abertos</h2>${ab.length ? ab.map(cartaoLista).join("") : '<p class="mudo">Nenhum checklist aberto.</p>'}</section>
      ${fim.length ? `<section class="pilha"><button class="link" style="text-align:left" data-ver-feitas="">${S.verFeitas ? "Esconder" : "Ver"} concluídos e arquivados (${fim.length})</button>${S.verFeitas ? fim.map(cartaoLista).join("") : ""}</section>` : ""}
    </div>`;
  }

  function linhaItem(l, i) {
    const aberto = S.aberto === i.id;
    return `<li class="item ${i.feito ? "feito" : ""}"><div class="item-linha">
      <button class="caixa" data-marca="${i.id}" aria-pressed="${i.feito}" aria-label="${i.feito ? "Desmarcar" : "Marcar"}: ${esc(i.texto)}"><i>✓</i></button>
      <button class="corpo" data-edita="${i.id}" aria-expanded="${aberto}"><span class="txt">${esc(i.texto)}</span>
        <span class="chips">${i.obrigatorio ? '<span class="chip obrig">obrigatório</span>' : ""}${i.area ? `<span class="chip">${esc(i.area)}</span>` : ""}${i.resp ? `<span class="chip">👤 ${esc(i.resp)}</span>` : '<span class="chip">sem responsável</span>'}${chipPrazo(i, l)}${i.nota ? '<span class="chip">📝</span>' : ""}${i.feito && i.feitoPor ? `<span class="chip ok">${esc(i.feitoPor)} · ${ago(i.feitoEm)}</span>` : ""}</span></button></div>
      ${aberto ? `<form class="edita" data-form-item="${i.id}">
        <label>Item<input name="texto" value="${esc(i.texto)}" maxlength="160"></label>
        <div class="dupla"><label>Responsável<input name="resp" value="${esc(i.resp)}" maxlength="40" placeholder="Quem faz"></label><label>Prazo<input name="prazo" type="date" value="${esc(i.prazo)}"></label></div>
        <label>Anotação<textarea name="nota" maxlength="240" placeholder="Observação, problema, o que combinou">${esc(i.nota)}</textarea></label>
        <label class="check-linha"><input type="checkbox" name="obrigatorio" ${i.obrigatorio ? "checked" : ""}> Obrigatório para concluir</label>
        <div class="linha-btn"><button class="btn prim peq" type="submit">Salvar</button><button class="btn peq perigo" type="button" data-rm-item="${i.id}">Tirar item</button></div></form>` : ""}</li>`;
  }

  function vLista() {
    const l = S.e.listas.find((x) => x.id === S.lista); if (!l) { S.lista = null; return vListas(); }
    const c = cliente(l.clienteId) || { nome: "?", cor: "#888", logo: "" };
    const cf = progresso(l);
    return `<div class="pilha">
      <div class="cab"><button class="link" data-voltar="lista">← ${esc(c.nome)}</button><span class="chip ${l.status === "concluida" ? "ok" : ""}">${l.status === "concluida" ? "concluído" : l.status === "arquivada" ? "arquivado" : "aberto"}</span></div>
      <div><h1 style="overflow-wrap:anywhere">${esc((M[l.tipo] || {}).ico || "")} ${esc(l.titulo)}</h1>
        <p class="mudo">${esc(c.nome)}${l.data ? " · " + fmt(l.data) + (l.hora ? " às " + esc(l.hora) : "") : ""}${l.local ? " · " + esc(l.local) : ""}</p>
        ${l.obs ? `<p class="mudo pequeno" style="margin-top:6px">${esc(l.obs)}</p>` : ""}</div>
      <div class="cartao fala">${rosto("crivo")}<div style="flex:1;min-width:0"><b>Crivo conferiu</b><div class="barra" style="margin:8px 0"><i style="width:${cf.pct}%"></i></div><p class="mudo">${cf.feitos} de ${cf.total} feitos. ${cf.notas.length ? esc(cf.notas.join(" ")) : "Tudo certo por aqui."}</p></div></div>
      <ul class="lista-u">${l.itens.map((i) => linhaItem(l, i)).join("")}</ul>
      <div class="linha-btn"><button class="btn peq" data-add-item="${l.id}">+ Acrescentar item</button><button class="btn peq" data-resumo="${l.id}">✍️ Resumo para o cliente</button></div>
      <div class="linha-btn">
        ${l.status === "aberta" ? `<button class="btn prim" data-status="concluida">Concluir checklist</button><button class="btn" data-status="arquivada">Arquivar</button>` : `<button class="btn" data-status="aberta">Reabrir</button>`}
        ${S.eu.admin ? '<button class="btn perigo" data-rm-lista="">Apagar</button>' : ""}</div></div>`;
  }

  // ---------- PRODUTOS ----------
  function vProdutos() {
    const P = S.e.produtos || [];
    const n = (e) => P.filter((p) => p.estado === e).length;
    const abertas = P.reduce((s, p) => s + (p.melhorias || []).filter((m) => !m.feito).length, 0);
    return `<div class="pilha"><div><h1>Produtos da creat.MTT</h1><p class="mudo">${P.length} produtos · ${n("no ar")} no ar · ${n("pronto")} prontos · ${n("ideia")} só ideia · ${abertas} melhorias abertas</p></div>
      ${P.map((p) => {
        const ab = S.prodAberto === p.id, mel = p.melhorias || [], pend = mel.filter((m) => !m.feito).length;
        return `<article class="prod"><div class="cab-p"><h2 style="overflow-wrap:anywhere">${esc(p.nome)}</h2>${ab ? `<select data-prod-estado="${p.id}" aria-label="Estado de ${esc(p.nome)}" style="width:auto;min-height:36px">${["no ar", "pronto", "construindo", "ideia"].map((e) => `<option ${p.estado === e ? "selected" : ""}>${e}</option>`).join("")}</select>` : `<span class="estado ${p.estado === "no ar" ? "" : p.estado}">${esc(p.estado)}</span>`}</div>
          <p>${esc(p.resumo)}</p>
          ${p.preco ? `<p class="mudo pequeno">💰 ${esc(p.preco)}</p>` : ""}
          <div class="linha-btn">${p.url ? `<a class="btn peq" style="display:inline-grid;place-items:center;text-decoration:none" href="${esc(p.url)}" target="_blank" rel="noopener">Abrir ↗</a>` : ""}<button class="btn peq" data-prod="${p.id}" aria-expanded="${ab}">${ab ? "Fechar" : `O que melhorar (${pend})`}</button></div>
          ${ab ? `<div class="pilha">${mel.map((m) => `<div class="melhoria ${m.feito ? "feito" : ""}"><button class="caixa" data-mel="${p.id}|${m.id}" aria-pressed="${m.feito}" aria-label="${m.feito ? "Reabrir" : "Fechar"}: ${esc(m.texto)}"><i>✓</i></button><span>${esc(m.texto)}</span><button class="link" data-mel-rm="${p.id}|${m.id}" aria-label="Tirar">✕</button></div>`).join("")}
            <form data-form-mel="${p.id}" class="linha-btn" style="flex-wrap:nowrap"><input name="texto" placeholder="Anotar uma melhoria" maxlength="200" required><button class="btn peq prim" type="submit">Anotar</button></form></div>` : ""}</article>`;
      }).join("")}</div>`;
  }

  // ---------- MARCAS ----------
  const USO = {
    mtt: "Vetor oficial. Na tela, sempre animado a partir do vetor, sem caixa, com fundo transparente. Nunca PNG pequeno ampliado.",
    kal: "As partes brancas pedem fundo escuro (ou a cor da marca). Sobre branco puro o logo perde força.",
    drako: "Branco e vermelho: use sobre fundo escuro. Sobre claro, o branco some.",
    ctmtt: "O CT vinho quase some no preto e o MTT branco some no branco. Use placa cinza média, ou brilho branco sutil atrás do CT.",
  };
  const MARCAS_MTT = [["claro", "marca/logo_creatMTT_studio_claro.svg", "versão para fundo escuro"], ["escuro", "marca/logo_creatMTT_studio_escuro.svg", "versão para fundo claro"]];
  const doSvg = (d) => { try { return atob(String(d).split(",")[1] || ""); } catch { return ""; } };
  const coresSvg = (t) => [...new Set([...t.matchAll(/(?:fill|stroke)="(#[0-9a-fA-F]{3,8})"/g)].map((m) => m[1].toLowerCase()))];
  const razao = (t) => { const m = /viewBox="[\d.\-]+[ ,]+[\d.\-]+[ ,]+([\d.]+)[ ,]+([\d.]+)"/.exec(t); return m ? { l: +m[1], a: +m[2] } : { l: 4, a: 1 }; };
  const MARCAS = []; // preenchido ao abrir a aba: {id, nome, svg, ref, nota}
  function montarMarcas() {
    MARCAS.length = 0;
    for (const c of S.e.clientes) {
      if (c.id === "mtt") continue;
      const t = c.logo && c.logo.startsWith("data:image/svg+xml") ? doSvg(c.logo) : "";
      MARCAS.push({ id: c.id, nome: c.nome, svg: t, src: c.logo || "", nota: USO[c.id] || (t ? "" : "Este logo está em imagem, não em vetor. Se tiver o vetor (SVG), envie para trocar.") });
    }
  }
  function vMarcas() {
    montarMarcas();
    const prova = (src, bg) => `<span class="prova" style="background:${bg}"><img src="${esc(src)}" alt=""></span>`;
    const xadrez = "repeating-conic-gradient(#bbb 0 25%, #eee 0 50%) 0 0/16px 16px";
    const cartao = (m, src, nome, extra) => {
      const cores = m.svg ? coresSvg(m.svg) : [], r = m.svg ? razao(m.svg) : null;
      return `<article class="prod"><h2 style="overflow-wrap:anywhere">${esc(nome)}</h2>
        <div class="provas">${prova(src, "#111")}${prova(src, "#fff")}${prova(src, xadrez)}</div>
        <p class="mudo pequeno">Fundo escuro · fundo claro · transparente (xadrez)</p>
        ${m.svg ? `<div class="chips">${cores.map((c) => `<span class="chip"><i class="amostra" style="background:${esc(c)}"></i>${esc(c)}</span>`).join("")}${r ? `<span class="chip">proporção ${r.l > r.a ? (r.l / r.a).toFixed(1) + ":1" : "1:" + (r.a / r.l).toFixed(1)}</span>` : ""}<span class="chip ok">vetor</span></div>` : '<div class="chips"><span class="chip alerta">imagem, não vetor</span></div>'}
        ${m.nota ? `<p class="mudo pequeno">${esc(m.nota)}</p>` : ""}${extra || ""}
        <div class="linha-btn">${m.svg ? `<button class="btn peq prim" data-baixar-svg="${esc(m.id)}">Baixar SVG (vetor)</button><button class="btn peq" data-baixar-png="${esc(m.id)}">Baixar PNG transparente</button>` : ""}</div></article>`;
    };
    const mttCartoes = MARCAS_MTT.map(([k, arq, o]) => {
      const m = { id: "mtt-" + k, nome: "creat.MTT", svg: S.mttSvg ? S.mttSvg[k] || "" : "", nota: k === "claro" ? USO.mtt : "" };
      return cartao(m, arq, "creat.MTT · " + o, "");
    }).join("");
    if (!S.mttSvg) carregarMtt();
    return `<div class="pilha"><div><h1>Marcas</h1><p class="mudo">Logos em vetor, com fundo transparente e as cores exatas. Baixe o SVG para qualquer tamanho, ou o PNG transparente (3000 px) para quem não abre vetor.</p></div>
      ${mttCartoes}${MARCAS.map((m) => cartao(m, m.src || "", m.nome, "")).join("")}</div>`;
  }
  async function carregarMtt() {
    S.mttSvg = {};
    try { for (const [k, arq] of MARCAS_MTT) S.mttSvg[k] = await (await fetch(arq)).text(); } catch {}
    if (S.aba === "marcas") render();
  }
  function marcaPorId(id) {
    if (id.startsWith("mtt-")) { const k = id.slice(4); return { nome: "creat.MTT" + (k === "claro" ? " - fundo escuro" : " - fundo claro"), svg: (S.mttSvg || {})[k] || "" }; }
    return MARCAS.find((m) => m.id === id);
  }
  function baixar(blob, nome) { const u = URL.createObjectURL(blob), a = document.createElement("a"); a.href = u; a.download = nome; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); }
  const nomeArq = (n) => n.replace(/[\\/:*?"<>|]/g, "").trim();
  async function baixarSvg(id) { const m = marcaPorId(id); if (!m || !m.svg) return aviso("Vetor indisponível.", true); baixar(new Blob([m.svg], { type: "image/svg+xml" }), `${nomeArq(m.nome)} - logo - vetor.svg`); }
  async function baixarPng(id) {
    const m = marcaPorId(id); if (!m || !m.svg) return aviso("Vetor indisponível.", true);
    const r = razao(m.svg), L = 3000, A = Math.max(1, Math.round((L * r.a) / r.l));
    const img = new Image(); const url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(m.svg); // data: (a política do site não aceita blob: em imagem)
    await new Promise((ok, no) => { img.onload = ok; img.onerror = () => no(new Error("Não consegui desenhar o vetor.")); img.src = url; });
    const cv = document.createElement("canvas"); cv.width = L; cv.height = A; // sem fundo: o canvas nasce transparente
    cv.getContext("2d").drawImage(img, 0, 0, L, A);
    cv.toBlob((b) => b ? baixar(b, `${nomeArq(m.nome)} - logo - transparente.png`) : aviso("Não consegui gerar o PNG.", true), "image/png");
  }

  // ---------- EQUIPE (admin) ----------
  function vEquipe() {
    if (!S.eu.admin) return "";
    if (!S.membros) { carregarEquipe(); return '<p class="mudo" style="padding:30px;text-align:center">Carregando…</p>'; }
    return `<div class="pilha"><div><h1>Equipe</h1><p class="mudo">Cada pessoa entra com o próprio nome e código. O registro de atividade mostra quem fez o quê.</p></div>
      <ul class="lista-u">${S.membros.length ? S.membros.map((m) => `<li class="tarefa"><span class="t"><b>${esc(m.nome)}</b><small>desde ${fmt((m.criado || "").slice(0, 10))}</small></span><button class="btn peq perigo" data-rm-membro="${esc(m.nome)}">Remover</button></li>`).join("") : '<li class="mudo">Ninguém cadastrado ainda. Você entra com o código de administrador.</li>'}</ul>
      <form id="formMembro" class="cartao campos"><h3>Cadastrar pessoa</h3><label>Nome<input name="nome" maxlength="40" required></label><label>Código (de 6 a 64 caracteres)<input name="codigo" minlength="6" maxlength="64" required autocomplete="off"></label><p class="erro" id="eqErro" role="alert"></p><button class="btn prim" type="submit">Cadastrar</button><p class="mudo pequeno">Passe o código à pessoa em mãos ou por mensagem direta, nunca em grupo.</p></form>
      <form id="formAdmin" class="cartao campos"><h3>Trocar o código de administrador</h3><label>Novo código (mínimo 8)<input name="codigo" minlength="8" maxlength="64" required autocomplete="off"></label><button class="btn" type="submit">Trocar código</button></form></div>`;
  }
  async function carregarEquipe() {
    try { const j = await api("equipe", { sub: "listar" }); S.membros = j.membros; if (S.aba === "equipe") render(); } catch (err) { aviso(err.message, true); S.membros = []; }
  }

  // ---------- folhas (janelas de baixo) ----------
  function abrirFolha(html, aoAbrir) {
    const f = $("#folha"); S.folha = true; f.hidden = false;
    f.innerHTML = `<div role="dialog" aria-modal="true">${html}</div>`;
    f.onclick = (ev) => { if (ev.target === f) fechar(); };
    if (aoAbrir) aoAbrir(f.firstElementChild);
    const p = f.querySelector("input,textarea,button"); if (p) p.focus();
  }
  function fechar() { S.folha = null; const f = $("#folha"); f.hidden = true; f.innerHTML = ""; }

  function folhaCliente() {
    abrirFolha(`<h2>Novo cliente</h2><form id="fCli" class="campos"><label>Nome (empresa, evento ou local)<input name="nome" maxlength="50" required></label><label>Cor<input name="cor" type="color" value="#7c8cff" style="padding:4px"></label><label>Logo (opcional)<input name="logo" type="file" accept="image/png,image/jpeg,image/webp"></label><p class="erro" id="fErro" role="alert"></p><div class="linha-btn"><button class="btn prim" type="submit">Cadastrar</button><button class="btn" type="button" data-fechar="">Cancelar</button></div></form>`, (el) => {
      $("#fCli", el).addEventListener("submit", async (ev) => {
        ev.preventDefault(); const f = ev.target;
        try {
          const logo = f.logo.files[0] ? await reduzir(f.logo.files[0]) : "";
          const j = await op("cliente.criar", { nome: f.nome.value, cor: f.cor.value, logo });
          fechar(); S.aba = "listas"; S.cli = j.criado; S.lista = null; render(); aviso("Cliente cadastrado.");
        } catch (err) { $("#fErro").textContent = err.message; }
      });
    });
  }

  function folhaChecklist(clienteId) {
    const c0 = clienteId || S.cli || "";
    const sug = { tipo: "evento", data: "", hora: "", local: "", obs: "", titulo: "", cli: c0, itens: null };
    const passo1 = () => {
      abrirFolha(`<h2>Novo checklist</h2><form id="fCl" class="campos">
        <label>Cliente<select name="cli" required>${!c0 ? '<option value="">Escolha…</option>' : ""}${S.e.clientes.map((c) => `<option value="${c.id}" ${c.id === sug.cli ? "selected" : ""}>${esc(c.nome)}</option>`).join("")}</select></label>
        <div><span class="mudo pequeno">Tipo de trabalho</span><div class="tipos" style="margin-top:6px">${Object.entries(M).map(([k, m]) => `<button type="button" class="tipo" data-tipo="${k}" aria-pressed="${sug.tipo === k}"><span class="i">${m.ico}</span><b>${m.nome}</b><small>${m.desc}</small></button>`).join("")}</div></div>
        <label>Nome do checklist<input name="titulo" maxlength="80" placeholder="Ex.: Cobertura do evento de sábado" value="${esc(sug.titulo)}" required></label>
        <div class="dupla"><label>Data do trabalho<input name="data" type="date" value="${esc(sug.data)}"></label><label>Hora<input name="hora" type="time" value="${esc(sug.hora)}"></label></div>
        <label>Local<input name="local" maxlength="80" value="${esc(sug.local)}"></label>
        <label>Observação<textarea name="obs" maxlength="400">${esc(sug.obs)}</textarea></label>
        <p class="erro" id="fErro" role="alert"></p>
        <div class="linha-btn"><button class="btn prim" type="submit">Montar com o Nimbus</button><button class="btn" type="button" data-fechar="">Cancelar</button></div></form>`, (el) => {
        const f = $("#fCl", el);
        el.addEventListener("click", (ev) => { const b = ev.target.closest("[data-tipo]"); if (!b) return; sug.tipo = b.dataset.tipo; el.querySelectorAll("[data-tipo]").forEach((x) => x.setAttribute("aria-pressed", x === b)); });
        f.addEventListener("submit", async (ev) => {
          ev.preventDefault();
          if (!f.cli.value) { $("#fErro").textContent = "Escolha o cliente."; return; }
          Object.assign(sug, { cli: f.cli.value, titulo: f.titulo.value, data: f.data.value, hora: f.hora.value, local: f.local.value, obs: f.obs.value });
          await montando(); passo2();
        });
      });
    };
    const montando = async () => {
      const passos = [["nimbus", "Escolhendo os itens do modelo"], ["nimbus", "Calculando os prazos pela data"], ["crivo", "Marcando o que é obrigatório"], ["verbo", "Ajustando o texto"]];
      abrirFolha(`<h2>A equipe está montando…</h2><ul class="lista-u montando">${passos.map(([a, t]) => `<li>${rosto(a)}<span><b>${A.EQUIPE.find((x) => x.id === a).nome}</b> · ${t}</span></li>`).join("")}</ul>`);
      const lis = document.querySelectorAll(".montando li");
      for (const li of lis) { li.classList.add("on"); await espera(window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 330); }
      sug.itens = A.montar(sug.tipo, { data: sug.data });
    };
    const passo2 = () => {
      const c = cliente(sug.cli);
      abrirFolha(`<h2>Confira a lista</h2><p class="mudo">${esc(c.nome)} · ${esc(sug.titulo)}${sug.data ? " · " + fmt(sug.data) : ""}. Desmarque o que não precisa.</p>
        <form id="fIt" class="campos"><ul class="lista-u">${sug.itens.map((i, k) => `<li class="item"><label class="check-linha" style="padding:10px 12px"><input type="checkbox" data-k="${k}" checked><span style="flex:1;min-width:0;overflow-wrap:anywhere">${esc(i.texto)} ${i.obrigatorio ? '<span class="chip obrig">obrigatório</span>' : ""} ${i.prazo ? `<span class="chip">${fmt(i.prazo)}</span>` : ""}</span></label></li>`).join("")}</ul>
        <label>Acrescentar item (opcional)<input name="extra" maxlength="160" placeholder="Algo específico deste trabalho"></label>
        <p class="erro" id="fErro" role="alert"></p>
        <div class="linha-btn"><button class="btn prim" type="submit">Criar checklist</button><button class="btn" type="button" data-fechar="">Cancelar</button></div></form>`, (el) => {
        $("#fIt", el).addEventListener("submit", async (ev) => {
          ev.preventDefault(); const f = ev.target;
          const itens = sug.itens.filter((_, k) => el.querySelector(`[data-k="${k}"]`).checked);
          if (f.extra.value.trim()) itens.push({ texto: f.extra.value, area: "", obrigatorio: false, resp: "", prazo: "" });
          try {
            const j = await op("lista.criar", { clienteId: sug.cli, titulo: sug.titulo, tipo: sug.tipo, data: sug.data, hora: sug.hora, local: sug.local, obs: sug.obs, itens, montadoPor: "nimbus" });
            fechar(); S.aba = "listas"; S.cli = sug.cli; S.lista = j.criado; render(); aviso("Checklist criado. Marque os itens conforme avançar.");
          } catch (err) { $("#fErro").textContent = err.message; }
        });
      });
    };
    passo1();
  }

  function folhaItem(listaId) {
    abrirFolha(`<h2>Acrescentar item</h2><form id="fAdd" class="campos"><label>Item<input name="texto" maxlength="160" required></label><div class="dupla"><label>Responsável<input name="resp" maxlength="40"></label><label>Prazo<input name="prazo" type="date"></label></div><label class="check-linha"><input type="checkbox" name="obrigatorio"> Obrigatório para concluir</label><p class="erro" id="fErro" role="alert"></p><div class="linha-btn"><button class="btn prim" type="submit">Acrescentar</button><button class="btn" type="button" data-fechar="">Cancelar</button></div></form>`, (el) => {
      $("#fAdd", el).addEventListener("submit", async (ev) => {
        ev.preventDefault(); const f = ev.target;
        try { await op("item.add", { lista: listaId, texto: f.texto.value, resp: f.resp.value, prazo: f.prazo.value, obrigatorio: f.obrigatorio.checked }); fechar(); render(); } catch (err) { $("#fErro").textContent = err.message; }
      });
    });
  }

  function folhaResumo(listaId) {
    const l = S.e.listas.find((x) => x.id === listaId), c = cliente(l.clienteId);
    const txt = A.resumo(l, c);
    abrirFolha(`<div class="cartao fala">${rosto("verbo")}<div><b>Verbo escreveu</b><p class="mudo">Confira e ajuste. Quem envia é a equipe, a casa não manda mensagem sozinha.</p></div></div><textarea id="resTxt" style="min-height:240px">${esc(txt)}</textarea><div class="linha-btn"><button class="btn prim" id="resCopia" type="button">Copiar</button><a class="btn" id="resZap" style="display:inline-grid;place-items:center;text-decoration:none" target="_blank" rel="noopener" href="#">Abrir no WhatsApp</a><button class="btn" type="button" data-fechar="">Fechar</button></div>`, (el) => {
      const ta = $("#resTxt", el), z = $("#resZap", el);
      const link = () => (z.href = "https://wa.me/?text=" + encodeURIComponent(ta.value)); link(); ta.addEventListener("input", link);
      $("#resCopia", el).addEventListener("click", async () => { try { await navigator.clipboard.writeText(ta.value); aviso("Resumo copiado."); } catch { ta.select(); aviso("Selecione e copie o texto."); } });
    });
  }

  // reduz o logo para caber no armazenamento (lado máximo 160 px)
  function reduzir(arq) {
    return new Promise((ok, no) => {
      if (arq.size > 8 * 1024 * 1024) return no(new Error("Imagem grande demais."));
      const img = new Image(), url = URL.createObjectURL(arq);
      img.onload = () => {
        const k = Math.min(1, 160 / Math.max(img.width, img.height)), cv = document.createElement("canvas");
        cv.width = Math.max(1, Math.round(img.width * k)); cv.height = Math.max(1, Math.round(img.height * k));
        cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
        URL.revokeObjectURL(url);
        let d = cv.toDataURL("image/webp", 0.85); if (!d.startsWith("data:image/webp")) d = cv.toDataURL("image/png");
        d.length <= 90000 ? ok(d) : no(new Error("Imagem complexa demais. Use um logo mais simples."));
      };
      img.onerror = () => { URL.revokeObjectURL(url); no(new Error("Não consegui ler essa imagem.")); };
      img.src = url;
    });
  }

  // ---------- eventos ----------
  async function marcar(id) {
    const l = S.e.listas.find((x) => x.id === S.lista), i = l && l.itens.find((x) => x.id === id); if (!i) return;
    const novo = !i.feito;
    i.feito = novo; i.feitoPor = novo ? S.eu.nome : ""; i.feitoEm = novo ? new Date().toISOString() : "";
    render();
    try { await op("item.marcar", { lista: l.id, item: id, feito: novo }); render(); } catch (err) { aviso(err.message, true); recarregar(); }
  }

  document.addEventListener("click", async (ev) => {
    const t = ev.target, q = (s) => t.closest(s);
    try {
      let b;
      if ((b = q("[data-aba]"))) { S.aba = b.dataset.aba; S.lista = null; if (S.aba !== "listas") S.cli = null; S.aberto = null; render(); window.scrollTo(0, 0); }
      else if ((b = q("#sair"))) sair();
      else if ((b = q("[data-fechar]"))) fechar();
      else if ((b = q("[data-abrir]"))) { const l = S.e.listas.find((x) => x.id === b.dataset.abrir); S.aba = "listas"; S.cli = l.clienteId; S.lista = l.id; render(); window.scrollTo(0, 0); }
      else if ((b = q("[data-cli]"))) { S.cli = b.dataset.cli; render(); window.scrollTo(0, 0); }
      else if ((b = q("[data-lista]"))) { S.lista = b.dataset.lista; S.aberto = null; render(); window.scrollTo(0, 0); }
      else if ((b = q("[data-voltar]"))) { if (b.dataset.voltar === "lista") { S.lista = null; S.aberto = null; } else S.cli = null; render(); }
      else if ((b = q("[data-ver-feitas]"))) { S.verFeitas = !S.verFeitas; render(); }
      else if ((b = q("[data-novo-cliente]"))) folhaCliente();
      else if ((b = q("[data-novo-checklist]"))) folhaChecklist(b.dataset.novoChecklist || null);
      else if ((b = q("[data-marca]"))) marcar(b.dataset.marca);
      else if ((b = q("[data-edita]"))) { S.aberto = S.aberto === b.dataset.edita ? null : b.dataset.edita; render(); }
      else if ((b = q("[data-add-item]"))) folhaItem(b.dataset.addItem);
      else if ((b = q("[data-resumo]"))) folhaResumo(b.dataset.resumo);
      else if ((b = q("[data-status]"))) { await op("lista.status", { id: S.lista, status: b.dataset.status }); render(); aviso(b.dataset.status === "concluida" ? "Checklist concluído. O Crivo conferiu os obrigatórios." : "Pronto."); }
      else if ((b = q("[data-rm-item]"))) { if (confirm("Tirar este item?")) { await op("item.remover", { lista: S.lista, item: b.dataset.rmItem }); S.aberto = null; render(); } }
      else if ((b = q("[data-rm-lista]"))) { if (confirm("Apagar este checklist de vez?")) { await op("lista.remover", { id: S.lista }); S.lista = null; render(); } }
      else if ((b = q("[data-rm-cli]"))) { if (confirm("Remover este cliente?")) { await op("cliente.remover", { id: b.dataset.rmCli }); S.cli = null; render(); } }
      else if ((b = q("[data-baixar-svg]"))) await baixarSvg(b.dataset.baixarSvg);
      else if ((b = q("[data-baixar-png]"))) await baixarPng(b.dataset.baixarPng);
      else if ((b = q("[data-prod]"))) { S.prodAberto = S.prodAberto === b.dataset.prod ? null : b.dataset.prod; render(); }
      else if ((b = q("[data-mel]"))) { const [p, m] = b.dataset.mel.split("|"); const pr = S.e.produtos.find((x) => x.id === p), me = pr.melhorias.find((x) => x.id === m); await op("produto.melhoria", { id: p, acao: "marcar", item: m, feito: !me.feito }); render(); }
      else if ((b = q("[data-mel-rm]"))) { const [p, m] = b.dataset.melRm.split("|"); await op("produto.melhoria", { id: p, acao: "remover", item: m }); render(); }
      else if ((b = q("[data-rm-membro]"))) { if (confirm("Remover " + b.dataset.rmMembro + " da equipe?")) { const j = await api("equipe", { sub: "remover", nome: b.dataset.rmMembro }); S.membros = j.membros; render(); } }
    } catch (err) { aviso(err.message, true); }
  });

  document.addEventListener("change", async (ev) => {
    const t = ev.target;
    try {
      if (t.matches("[data-prod-estado]")) { await op("produto.editar", { id: t.dataset.prodEstado, estado: t.value }); render(); }
      else if (t.matches("[data-logo]")) { const f = t.files[0]; if (!f) return; const logo = await reduzir(f); await op("cliente.editar", { id: t.dataset.logo, logo }); render(); aviso("Logo atualizado."); }
    } catch (err) { aviso(err.message, true); }
  });

  document.addEventListener("submit", async (ev) => {
    const f = ev.target;
    try {
      if (f.matches("[data-form-item]")) {
        ev.preventDefault();
        await op("item.editar", { lista: S.lista, item: f.dataset.formItem, texto: f.texto.value, resp: f.resp.value, prazo: f.prazo.value, obrigatorio: f.obrigatorio.checked });
        await op("item.nota", { lista: S.lista, item: f.dataset.formItem, nota: f.nota.value });
        S.aberto = null; render(); aviso("Item salvo.");
      } else if (f.matches("[data-form-mel]")) {
        ev.preventDefault(); await op("produto.melhoria", { id: f.dataset.formMel, acao: "add", texto: f.texto.value }); render();
      } else if (f.id === "formMembro") {
        ev.preventDefault();
        try { const j = await api("equipe", { sub: "salvar", nome: f.nome.value, codigo: f.codigo.value }); S.membros = j.membros; render(); aviso("Pessoa cadastrada."); } catch (err) { $("#eqErro").textContent = err.message; }
      } else if (f.id === "formAdmin") {
        ev.preventDefault(); await api("equipe", { sub: "trocarAdmin", codigo: f.codigo.value }); f.reset(); aviso("Código de administrador trocado.");
      }
    } catch (err) { aviso(err.message, true); }
  });

  // atualização suave: traz o que os outros marcaram, sem atrapalhar quem está digitando
  setInterval(() => {
    if (!S.tok || document.hidden || S.folha) return;
    const a = document.activeElement;
    if (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return;
    if (S.aberto) return;
    recarregar(true).then(() => {});
  }, 25000);

  // ---------- início ----------
  async function iniciar() {
    S.tok = lerSessao();
    if (S.tok) { render(); await recarregar(); if (!S.e) { S.tok = null; render(); } } else render();
  }
  iniciar();
})();
