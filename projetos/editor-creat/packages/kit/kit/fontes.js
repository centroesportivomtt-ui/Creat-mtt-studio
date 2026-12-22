// CORTES (22/12): as fontes que um estilo de legenda, um par tipográfico ou um grafismo pede pelo nome (`props.fonte`,
// `props.fonteChave`, `props.fonteApoio`). Um corte é uma família num peso, descrito em assets/fonts/fontes.json (gerado por
// services/motor/motor/ferramentas/fontes_kit.py); o motor mede a largura com o MESMO arquivo e as mesmas medidas
// (montagem/texto_caixas.py). Cena sem nenhum desses campos não lê o manifesto nem carrega fonte: sai como sempre.
//
// `sobe` e `desce` entram como ascent-override e descent-override: toda fonte ocupa a mesma altura de linha (1,2 em) com a
// maiúscula no meio, então trocar a fonte nunca desloca o texto nem corta o til do Ã.
// Corte que não existe (EDL de outra versão) não derruba o render: o modelo desenha com a fonte de sempre.
const CAMPOS = ["fonte", "fonteChave", "fonteApoio"];
const prontos = new Map();

export async function carregarCortes(comp) {
  const quer = new Set();
  for (const c of comp?.camadas ?? []) for (const k of CAMPOS) if (typeof c?.props?.[k] === "string") quer.add(c.props[k]);
  for (const id of prontos.keys()) quer.delete(id);
  if (!quer.size) return;
  let man = {};
  try { man = (await (await fetch("assets/fonts/fontes.json")).json()).cortes ?? {}; } catch (e) { console.warn("fontes.json não abriu: " + e.message); }
  await Promise.all([...quer].map(async (id) => {
    const f = man[id];
    if (!f) { console.warn(`corte de fonte desconhecido: ${id} (fica a fonte do modelo)`); return; }
    const familia = `mk-${id}`;
    try {
      const face = new FontFace(familia, `url("assets/fonts/${encodeURIComponent(f.arquivo)}")`, {
        weight: f.faixa ? `${f.faixa[0]} ${f.faixa[1]}` : String(f.peso), display: "block",
        ascentOverride: `${(f.sobe * 100).toFixed(2)}%`, descentOverride: `${(f.desce * 100).toFixed(2)}%`, lineGapOverride: "0%" });
      await face.load();
      document.fonts.add(face);
      prontos.set(id, { id, familia: `'${familia}'`, peso: f.peso, soAlta: !!f.so_alta, classe: f.classe, sobe: f.sobe, desce: f.desce });
    } catch (e) { console.warn(`a fonte ${f.arquivo} não carregou: ${e.message} (fica a do modelo)`); }
  }));
}

// o corte pedido, ou null (o modelo usa a fonte dele)
export const corte = (id) => (typeof id === "string" ? prontos.get(id) ?? null : null);

// texto de `font` do CSS e do canvas: fonteCss(corte, 100) -> "900 100px 'mk-rubik_black'"
export const fonteCss = (f, px) => `${f.peso} ${px}px ${f.familia}`;

// medidor criado no primeiro uso: os modelos também são lidos fora do navegador (a prova de que kit e motor paginam igual)
let _g = null;
const medidor = () => (_g ??= document.createElement("canvas").getContext("2d"));
// largura em px do texto no corte, com letter-spacing em em (um espaçamento por letra, como o CSS)
export function larguraCorte(f, txt, px, ls = 0) {
  const g = medidor();
  g.font = fonteCss(f, px); g.letterSpacing = "0px";
  return g.measureText(txt).width + ls * px * [...txt].length;
}

// tinta do texto em em: [acima, abaixo] da linha de base
export function tintaCorte(f, txt) {
  const g = medidor();
  g.font = fonteCss(f, 100); g.letterSpacing = "0px";
  const m = g.measureText(txt);
  return [m.actualBoundingBoxAscent / 100, m.actualBoundingBoxDescent / 100];
}

// A menor entrelinha em que duas linhas não se encavalam JÁ COM O CONTORNO (erro real nosso, 22/12: o til de uma linha entrava no
// contorno da outra). `itens`: [{ f, t }] da página; `fora`: quanto o contorno sai da letra (em); `pe`: sombra dura para baixo (em).
export function entrelinhaCom(itens, fora, pe = 0) {
  const sobra = Math.max(...itens.map(({ f, t }) => { const [a, d] = tintaCorte(f, t); return Math.max(a - f.sobe, d + pe - f.desce); }));
  return 1.2 + 2 * (sobra + fora + 0.015);
}

// "0.02em" -> 0.02 (sem valor: o padrão)
export const em = (v, padrao = 0) => { const n = parseFloat(v); return Number.isFinite(n) ? n : padrao; };

// caixa do texto: "alta" | "baixa" | "natural" (o R de real fica maiúsculo em qualquer uma)
export const emCaixa = (t, caixa) => (caixa === "alta" ? t.toLocaleUpperCase("pt-BR") : caixa === "baixa" ? t.toLocaleLowerCase("pt-BR").replace(/r\$/g, "R$") : t);
