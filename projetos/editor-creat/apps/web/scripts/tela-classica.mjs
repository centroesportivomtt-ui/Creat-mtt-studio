// Desde 18/12 o padrão do projeto é a tela nova. Os aceites exercitam a clássica (envio, versões, gavetas), então todo contexto
// do navegador nasce com a preferência dela (cookie ec_tela=atual), como o dono que abriu com ?tela=atual.
export function telaClassica(navegador, BASE) {
  const novo = navegador.newContext.bind(navegador);
  navegador.newContext = async (...a) => { const c = await novo(...a); await c.addCookies([{ name: 'ec_tela2', value: 'atual', url: BASE }]); return c; };
  return navegador;
}
