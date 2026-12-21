// Service worker do Editor creat.MTT: SÓ os avisos no celular (Web Push). De propósito, não guarda página nenhuma em cache
// e não intercepta fetch: o site sempre abre na versão nova, nunca uma cópia velha presa no aparelho.
// O aviso traz {titulo, corpo, url, tag}. O toque abre só caminho do próprio site ("/projetos/p_x"); qualquer outra coisa
// (endereço de fora, "//outro.site", barra invertida) vira a lista de projetos.
'use strict';

self.addEventListener('install', () => { self.skipWaiting(); });
self.addEventListener('activate', (e) => { e.waitUntil(self.clients.claim()); });

function caminhoSeguro(u) {
  if (typeof u !== 'string' || u.length > 500 || !u.startsWith('/') || u.startsWith('//') || u.includes('\\')) return '/projetos';
  try {
    const alvo = new URL(u, self.location.origin);
    return alvo.origin === self.location.origin ? alvo.pathname + alvo.search + alvo.hash : '/projetos';
  } catch {
    return '/projetos';
  }
}
// 21/12 (ordem do dono: nada de V1, V2, V3): o aviso chega pronto do motor ("<nome do projeto> · V23", ou "<nome>: a montagem da V3
// parou") e perde o número aqui. O nome do projeto fica intacto ("Lançamento do V8"). Este arquivo roda sozinho, sem o site, e não
// sabe qual filme é qual: diz "a versão", nunca "a nova". scripts/teste-versao.mjs confere.
const semVersao = (t) => {
  const corpo = t.replace(/\s+·\s+v\d{1,4}\s*$/i, '');
  const corte = corpo.indexOf(': ');
  if (corpo !== t || corte < 0) return corpo;
  const nome = corpo.slice(0, corte + 2);
  return nome + corpo.slice(corte + 2)
    .replace(/(igual )à\s+(?:vers[ãa]o\s+)?v\d{1,4}(?!\w)/gi, '$1à de antes')
    .replace(/(^|\s)([ao]|d[ao]|n[ao]|à|pela|esta)\s+(?:vers[ãa]o\s+)?v\d{1,4}(?=[\s.,;:!?…)]|$)/gi, '$1$2 versão');
};
const texto = (v, max) => (typeof v === 'string' ? v.slice(0, max) : '');

self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { corpo: e.data ? e.data.text() : '' }; }
  if (!d || typeof d !== 'object') d = {};
  const titulo = texto(d.titulo, 120) || 'Editor creat.MTT';
  const opcoes = {
    body: semVersao(texto(d.corpo, 300)),
    data: { url: caminhoSeguro(d.url) },
    icon: '/icone-192.png',
    badge: '/icone-192.png',
    lang: 'pt-BR',
  };
  const tag = texto(d.tag, 80);
  // 09/12 (revisão): com tag, o aviso novo troca o anterior do mesmo projeto; sem renotify ele chegaria calado (sem som nem
  // vibração) quando o anterior ainda está na bandeja. renotify só vale junto com tag (sem tag dá TypeError).
  if (tag) { opcoes.tag = tag; opcoes.renotify = true; }
  // o iPhone exige um aviso visível a cada push; sem isso ele corta a assinatura
  e.waitUntil(self.registration.showNotification(titulo, opcoes));
});

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const alvo = new URL(caminhoSeguro(e.notification.data && e.notification.data.url), self.location.origin).href;
  e.waitUntil((async () => {
    const abas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const aba of abas) {
      if (aba.url === alvo && 'focus' in aba) return aba.focus();
    }
    if (self.clients.openWindow) return self.clients.openWindow(alvo);
    return undefined;
  })());
});
