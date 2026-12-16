// Central creat.MTT: acesso da equipe + dados (checklists e produtos). Uma função só.
// Os dados ficam num Vercel Blob PRIVADO; nada de cliente entra no repositório.
// Sem BLOB_READ_WRITE_TOKEN só roda com CENTRAL_LOCAL=1 (teste local, em memória).
"use strict";
const crypto = require("crypto");

const SEGREDO = process.env.CENTRAL_SEGREDO || "";
const ADMIN_ENV = process.env.CENTRAL_ADMIN_CODIGO || "";
const LOCAL = process.env.CENTRAL_LOCAL === "1";
const DIAS_SESSAO = 14;
const memoria = new Map();

// ---------- armazenamento ----------
async function ler(caminho) {
  if (LOCAL) { const v = memoria.get(caminho); return v ? JSON.parse(v) : null; }
  const { get } = require("@vercel/blob");
  const r = await get(caminho, { access: "private", useCache: false });
  if (!r || r.statusCode !== 200) return null;
  return JSON.parse(await new Response(r.stream).text());
}
async function gravar(caminho, obj) {
  const texto = JSON.stringify(obj);
  if (LOCAL) { memoria.set(caminho, texto); return; }
  const { put } = require("@vercel/blob");
  await put(caminho, texto, { access: "private", allowOverwrite: true, addRandomSuffix: false, contentType: "application/json" });
}

// ---------- acesso ----------
const hashCodigo = (codigo, salt) => crypto.scryptSync(String(codigo), salt, 32).toString("hex");
const igual = (a, b) => { const x = Buffer.from(String(a)), y = Buffer.from(String(b)); return x.length === y.length && crypto.timingSafeEqual(x, y); };
const b64 = (s) => Buffer.from(s).toString("base64url");
function assinar(dados) {
  const corpo = b64(JSON.stringify(dados));
  return corpo + "." + crypto.createHmac("sha256", SEGREDO).update(corpo).digest("base64url");
}
function verificar(token) {
  if (!SEGREDO || typeof token !== "string" || !token.includes(".")) return null;
  const [corpo, sig] = token.split(".");
  const esperado = crypto.createHmac("sha256", SEGREDO).update(corpo).digest("base64url");
  if (!igual(sig, esperado)) return null;
  try {
    const d = JSON.parse(Buffer.from(corpo, "base64url").toString());
    return d.e > Date.now() ? d : null;
  } catch { return null; }
}
const falhas = new Map(); // melhor esforço, por instância
function limite(ip) {
  const agora = Date.now(), f = (falhas.get(ip) || []).filter((t) => agora - t < 10 * 60 * 1000);
  falhas.set(ip, f);
  return f.length >= 8;
}
const marcarFalha = (ip) => { const f = falhas.get(ip) || []; f.push(Date.now()); falhas.set(ip, f); };
const espera = (ms) => new Promise((r) => setTimeout(r, ms));

const limpa = (s, n) => String(s ?? "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").trim().slice(0, n);
const id = () => crypto.randomBytes(5).toString("hex");
const agora = () => new Date().toISOString();

// ---------- dados ----------
async function carregarEstado() {
  let e = await ler("central/estado.json");
  if (!e) {
    e = require("./_semente.js").semente();
    await gravar("central/estado.json", e);
  }
  return e;
}
async function salvarEstado(e, por, txt) {
  e.rev = (e.rev || 0) + 1;
  if (txt) { e.log = e.log || []; e.log.unshift({ t: agora(), por, txt: limpa(txt, 200) }); e.log = e.log.slice(0, 150); }
  await gravar("central/estado.json", e);
}
async function carregarEquipe() { return (await ler("central/equipe.json")) || { membros: {} }; }

const TIPOS_LISTA = ["rotina", "visita", "evento", "gravacao", "entrega"];
function logoValido(s) {
  if (typeof s !== "string") return false;
  if (/^data:image\/svg\+xml;base64,[A-Za-z0-9+/=]+$/.test(s)) {
    if (s.length > 140000) return false;
    const svg = Buffer.from(s.split(",")[1], "base64").toString("utf8");
    // só vetor puro: sem script, sem evento, sem imagem ou página externa embutida
    return /^\s*(<\?xml[^>]*>\s*)?<svg[\s>]/i.test(svg) && !/<script|<foreignObject|<iframe|<image|<use|javascript:|\son[a-z]+\s*=|(?:href|src)\s*=\s*["']?(?!#)/i.test(svg);
  }
  return /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(s) && s.length <= 90000;
}
const corValida = (s) => /^#[0-9a-fA-F]{6}$/.test(s) ? s : "#7c8cff";
const dataValida = (s) => (/^\d{4}-\d{2}-\d{2}$/.test(s) ? s : "");
const horaValida = (s) => (/^\d{2}:\d{2}$/.test(s) ? s : "");

function novoItem(i) {
  return {
    id: id(), texto: limpa(i.texto, 160), area: limpa(i.area, 30), resp: limpa(i.resp, 40),
    prazo: dataValida(i.prazo), obrigatorio: !!i.obrigatorio, feito: false, feitoPor: "", feitoEm: "", nota: "",
  };
}
function achaLista(e, lid) { return (e.listas || []).find((l) => l.id === lid); }
function achaItem(l, iid) { return (l.itens || []).find((i) => i.id === iid); }

// cada operação devolve o texto do registro de atividade (ou lança Erro de uso)
const OPS = {
  "cliente.criar"(e, p, eu) {
    const nome = limpa(p.nome, 50); if (!nome) throw erro("Escreva o nome do cliente.");
    if ((e.clientes || []).length >= 60) throw erro("Limite de clientes atingido.");
    const c = { id: id(), nome, tipo: "novo", cor: corValida(p.cor), logo: logoValido(p.logo) ? p.logo : "", criado: agora() };
    e.clientes.push(c);
    return { txt: `${eu.nome} cadastrou o cliente ${nome}`, id: c.id };
  },
  "cliente.editar"(e, p, eu) {
    const c = (e.clientes || []).find((x) => x.id === p.id); if (!c) throw erro("Cliente não encontrado.");
    if (p.nome !== undefined && c.tipo === "novo") c.nome = limpa(p.nome, 50) || c.nome;
    if (p.cor !== undefined) c.cor = corValida(p.cor);
    if (p.logo !== undefined) c.logo = p.logo === "" ? "" : logoValido(p.logo) ? p.logo : c.logo;
    return { txt: `${eu.nome} atualizou ${c.nome}` };
  },
  "cliente.remover"(e, p, eu) {
    if (!eu.admin) throw erro("Só o administrador remove cliente.");
    const c = (e.clientes || []).find((x) => x.id === p.id); if (!c) throw erro("Cliente não encontrado.");
    if (c.tipo !== "novo") throw erro("Os clientes fixos não saem.");
    if ((e.listas || []).some((l) => l.clienteId === c.id)) throw erro("Esse cliente ainda tem checklists. Remova ou arquive antes.");
    e.clientes = e.clientes.filter((x) => x.id !== c.id);
    return { txt: `${eu.nome} removeu o cliente ${c.nome}` };
  },
  "lista.criar"(e, p, eu) {
    const c = (e.clientes || []).find((x) => x.id === p.clienteId); if (!c) throw erro("Escolha o cliente.");
    const titulo = limpa(p.titulo, 80); if (!titulo) throw erro("Dê um nome ao checklist.");
    if ((e.listas || []).length >= 400) throw erro("Limite de checklists atingido. Arquive os antigos.");
    const itens = (Array.isArray(p.itens) ? p.itens : []).slice(0, 120).map(novoItem).filter((i) => i.texto);
    const l = {
      id: id(), clienteId: c.id, titulo, tipo: TIPOS_LISTA.includes(p.tipo) ? p.tipo : "rotina",
      data: dataValida(p.data), hora: horaValida(p.hora), local: limpa(p.local, 80), obs: limpa(p.obs, 400),
      status: "aberta", criada: agora(), por: eu.nome, itens, montadoPor: limpa(p.montadoPor, 20),
    };
    e.listas.unshift(l);
    return { txt: `${eu.nome} criou "${titulo}" para ${c.nome} com ${itens.length} itens`, id: l.id };
  },
  "lista.editar"(e, p, eu) {
    const l = achaLista(e, p.id); if (!l) throw erro("Checklist não encontrado.");
    if (p.titulo !== undefined) l.titulo = limpa(p.titulo, 80) || l.titulo;
    if (p.data !== undefined) l.data = dataValida(p.data);
    if (p.hora !== undefined) l.hora = horaValida(p.hora);
    if (p.local !== undefined) l.local = limpa(p.local, 80);
    if (p.obs !== undefined) l.obs = limpa(p.obs, 400);
    return { txt: `${eu.nome} editou "${l.titulo}"` };
  },
  "lista.status"(e, p, eu) {
    const l = achaLista(e, p.id); if (!l) throw erro("Checklist não encontrado.");
    if (p.status === "concluida") {
      const faltam = l.itens.filter((i) => i.obrigatorio && !i.feito);
      if (faltam.length) throw erro(`Conferência do Crivo: faltam ${faltam.length} item(ns) obrigatório(s): ${faltam.slice(0, 3).map((i) => i.texto).join("; ")}${faltam.length > 3 ? "…" : ""}`);
      l.status = "concluida"; l.concluidaEm = agora(); l.concluidaPor = eu.nome;
      return { txt: `${eu.nome} concluiu "${l.titulo}" (Crivo conferiu os obrigatórios)` };
    }
    if (p.status === "arquivada") { l.status = "arquivada"; return { txt: `${eu.nome} arquivou "${l.titulo}"` }; }
    if (p.status === "aberta") { l.status = "aberta"; delete l.concluidaEm; return { txt: `${eu.nome} reabriu "${l.titulo}"` }; }
    throw erro("Status inválido.");
  },
  "lista.remover"(e, p, eu) {
    if (!eu.admin) throw erro("Só o administrador apaga um checklist.");
    const l = achaLista(e, p.id); if (!l) throw erro("Checklist não encontrado.");
    e.listas = e.listas.filter((x) => x.id !== l.id);
    return { txt: `${eu.nome} apagou "${l.titulo}"` };
  },
  "item.marcar"(e, p, eu) {
    const l = achaLista(e, p.lista); if (!l) throw erro("Checklist não encontrado.");
    const i = achaItem(l, p.item); if (!i) throw erro("Item não encontrado.");
    if (l.status === "arquivada") throw erro("Checklist arquivado: reabra para mexer.");
    i.feito = !!p.feito;
    i.feitoPor = i.feito ? eu.nome : ""; i.feitoEm = i.feito ? agora() : "";
    if (p.nota !== undefined) i.nota = limpa(p.nota, 240);
    if (l.status === "concluida" && !i.feito) { l.status = "aberta"; delete l.concluidaEm; }
    return { txt: `${eu.nome} ${i.feito ? "marcou" : "desmarcou"} "${i.texto}" em ${l.titulo}` };
  },
  "item.nota"(e, p, eu) {
    const l = achaLista(e, p.lista); const i = l && achaItem(l, p.item); if (!i) throw erro("Item não encontrado.");
    i.nota = limpa(p.nota, 240);
    return { txt: `${eu.nome} anotou em "${i.texto}"` };
  },
  "item.add"(e, p, eu) {
    const l = achaLista(e, p.lista); if (!l) throw erro("Checklist não encontrado.");
    if (l.itens.length >= 150) throw erro("Checklist cheio (150 itens).");
    const i = novoItem(p); if (!i.texto) throw erro("Escreva o item.");
    l.itens.push(i);
    if (l.status === "concluida") { l.status = "aberta"; delete l.concluidaEm; }
    return { txt: `${eu.nome} acrescentou "${i.texto}" em ${l.titulo}` };
  },
  "item.editar"(e, p, eu) {
    const l = achaLista(e, p.lista); const i = l && achaItem(l, p.item); if (!i) throw erro("Item não encontrado.");
    if (p.texto !== undefined) i.texto = limpa(p.texto, 160) || i.texto;
    if (p.resp !== undefined) i.resp = limpa(p.resp, 40);
    if (p.prazo !== undefined) i.prazo = dataValida(p.prazo);
    if (p.area !== undefined) i.area = limpa(p.area, 30);
    if (p.obrigatorio !== undefined) i.obrigatorio = !!p.obrigatorio;
    return { txt: `${eu.nome} ajustou "${i.texto}"` };
  },
  "item.remover"(e, p, eu) {
    const l = achaLista(e, p.lista); if (!l) throw erro("Checklist não encontrado.");
    const i = achaItem(l, p.item); if (!i) throw erro("Item não encontrado.");
    l.itens = l.itens.filter((x) => x.id !== i.id);
    return { txt: `${eu.nome} tirou "${i.texto}" de ${l.titulo}` };
  },
  "produto.editar"(e, p, eu) {
    const pr = (e.produtos || []).find((x) => x.id === p.id); if (!pr) throw erro("Produto não encontrado.");
    if (p.estado !== undefined && ["no ar", "pronto", "construindo", "ideia"].includes(p.estado)) pr.estado = p.estado;
    if (p.resumo !== undefined) pr.resumo = limpa(p.resumo, 400);
    if (p.preco !== undefined) pr.preco = limpa(p.preco, 120);
    if (p.url !== undefined) pr.url = /^https:\/\//.test(p.url) ? limpa(p.url, 200) : "";
    return { txt: `${eu.nome} atualizou o produto ${pr.nome}` };
  },
  "produto.melhoria"(e, p, eu) {
    const pr = (e.produtos || []).find((x) => x.id === p.id); if (!pr) throw erro("Produto não encontrado.");
    pr.melhorias = pr.melhorias || [];
    if (p.acao === "add") {
      const t = limpa(p.texto, 200); if (!t) throw erro("Escreva a melhoria.");
      if (pr.melhorias.length >= 60) throw erro("Lista de melhorias cheia.");
      pr.melhorias.push({ id: id(), texto: t, feito: false });
      return { txt: `${eu.nome} anotou melhoria em ${pr.nome}: ${t}` };
    }
    const m = pr.melhorias.find((x) => x.id === p.item); if (!m) throw erro("Melhoria não encontrada.");
    if (p.acao === "marcar") { m.feito = !!p.feito; return { txt: `${eu.nome} ${m.feito ? "fechou" : "reabriu"} melhoria de ${pr.nome}: ${m.texto}` }; }
    if (p.acao === "remover") { pr.melhorias = pr.melhorias.filter((x) => x.id !== m.id); return { txt: `${eu.nome} tirou melhoria de ${pr.nome}` }; }
    throw erro("Ação inválida.");
  },
};

function erro(msg) { const e = new Error(msg); e.uso = true; return e; }

// ---------- equipe (só administrador) ----------
async function acaoEquipe(p, eu) {
  if (!eu.admin) throw erro("Só o administrador mexe na equipe.");
  const eq = await carregarEquipe();
  eq.membros = eq.membros || {};
  if (p.sub === "listar") return { membros: Object.values(eq.membros).map((m) => ({ nome: m.nome, criado: m.criado })) };
  if (p.sub === "salvar") {
    const nome = limpa(p.nome, 40), codigo = String(p.codigo || "");
    if (!nome) throw erro("Escreva o nome da pessoa.");
    if (codigo.length < 6 || codigo.length > 64) throw erro("O código precisa ter de 6 a 64 caracteres.");
    const salt = crypto.randomBytes(12).toString("hex");
    eq.membros[nome.toLowerCase()] = { nome, salt, hash: hashCodigo(codigo, salt), criado: agora() };
    await gravar("central/equipe.json", eq);
    return { membros: Object.values(eq.membros).map((m) => ({ nome: m.nome, criado: m.criado })) };
  }
  if (p.sub === "remover") {
    delete eq.membros[limpa(p.nome, 40).toLowerCase()];
    await gravar("central/equipe.json", eq);
    return { membros: Object.values(eq.membros).map((m) => ({ nome: m.nome, criado: m.criado })) };
  }
  if (p.sub === "trocarAdmin") {
    const codigo = String(p.codigo || "");
    if (codigo.length < 8 || codigo.length > 64) throw erro("O código do administrador precisa ter de 8 a 64 caracteres.");
    const salt = crypto.randomBytes(12).toString("hex");
    eq.admin = { salt, hash: hashCodigo(codigo, salt), trocado: agora() };
    await gravar("central/equipe.json", eq);
    return { ok: true };
  }
  throw erro("Ação inválida.");
}

async function login(p, ip) {
  if (!SEGREDO) throw erro("A Central ainda não foi configurada (falta a chave de sessão).");
  if (limite(ip)) { const e = erro("Muitas tentativas. Espere 10 minutos e tente de novo."); e.status = 429; throw e; }
  const nome = limpa(p.nome, 40), codigo = String(p.codigo || "");
  if (!nome || !codigo) throw erro("Escreva seu nome e o seu código.");
  const eq = await carregarEquipe();
  let admin = false, ok = false;
  if (eq.admin) ok = igual(hashCodigo(codigo, eq.admin.salt), eq.admin.hash);
  else ok = !!ADMIN_ENV && igual(hashCodigo(codigo, "env"), hashCodigo(ADMIN_ENV, "env"));
  if (ok) admin = true;
  else {
    const m = (eq.membros || {})[nome.toLowerCase()];
    ok = !!m && igual(hashCodigo(codigo, m.salt), m.hash);
  }
  if (!ok) { marcarFalha(ip); await espera(500); const e = erro("Nome ou código não conferem."); e.status = 401; throw e; }
  const eu = { nome, admin, e: Date.now() + DIAS_SESSAO * 86400000 };
  return { token: assinar({ n: nome, a: admin, e: eu.e }), eu: { nome, admin } };
}

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("X-Content-Type-Options", "nosniff");
  if (req.method !== "POST") { res.statusCode = 405; return res.end(JSON.stringify({ erro: "Método não permitido." })); }
  let p = req.body;
  if (typeof p === "string") { try { p = JSON.parse(p); } catch { p = null; } }
  const enviar = (status, obj) => { res.statusCode = status; res.setHeader("Content-Type", "application/json; charset=utf-8"); res.end(JSON.stringify(obj)); };
  if (!p || typeof p !== "object") return enviar(400, { erro: "Pedido inválido." });
  const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim() || "?";
  try {
    if (p.acao === "login") return enviar(200, await login(p, ip));
    const sessao = verificar(String(req.headers.authorization || "").replace(/^Bearer /, ""));
    if (!sessao) return enviar(401, { erro: "Sessão vencida. Entre de novo.", sair: true });
    const eu = { nome: sessao.n, admin: !!sessao.a };
    if (p.acao === "estado") return enviar(200, { estado: await carregarEstado(), eu });
    if (p.acao === "equipe") return enviar(200, await acaoEquipe(p, eu));
    if (p.acao === "op") {
      const fn = OPS[p.tipo];
      if (!fn) return enviar(400, { erro: "Operação desconhecida." });
      const e = await carregarEstado();
      const r = fn(e, p.dados || {}, eu);
      await salvarEstado(e, eu.nome, r.txt);
      return enviar(200, { estado: e, eu, criado: r.id || null });
    }
    return enviar(400, { erro: "Ação desconhecida." });
  } catch (err) {
    if (err.uso) return enviar(err.status || 400, { erro: err.message });
    console.error("central:", err && err.stack || err);
    return enviar(500, { erro: "Não consegui falar com o armazenamento agora. Tente de novo em instantes." });
  }
};
module.exports._teste = { OPS };
