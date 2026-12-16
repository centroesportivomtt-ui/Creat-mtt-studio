// DESTAQUE (16/12, releitura do editor, onda 4 "letra legível"): a cor da palavra-chave de cada página vem do motor,
// escolhida pelo contraste medido no fundo daquela página (montagem/rostos.py: razão WCAG >= 4,5 contra o fundo local, dentro
// da paleta da peça). Quando nenhuma cor da paleta chega lá, o motor manda também um contorno (preto ou branco): o contorno
// grosso com brilho justo vira o fundo imediato da letra, e a letra lê em qualquer cena. Nunca destaque ilegível.
//
// props.destaqueTrechos: [[de, ate, "#RRGGBB", "#000000" | "#FFFFFF" | null], ...] (tempos absolutos). Vale para a página o
// trecho em que ela passa mais da metade do tempo (a mesma regra de `legendas.y_trechos` no overlay). Sem trecho: a cor de
// sempre do modelo (corPadrao), com o contorno de sempre.

const NOMES = { vermelho: "#E5231B", ambar: "#F5B84D", dourado: "#D9B45A" };

export function corDoNome(c, padrao) {
  if (!c) return padrao;
  return NOMES[c] ?? (/^#[0-9a-f]{6}$/i.test(c) ? c : padrao);
}

// luminância relativa WCAG de um #RRGGBB
export function luminancia(hex) {
  const v = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}

// { cor, contorno } da página que fica no ar de `ini` a `fim`
export function destaqueDaPagina(props, ini, fim, corPadrao) {
  const dur = Math.max(1e-6, fim - ini);
  for (const tr of props?.destaqueTrechos ?? []) {
    const [a, b, cor, contorno] = tr;
    if (Math.min(fim, b) - Math.max(ini, a) >= 0.5 * dur) {
      return { cor: corDoNome(cor, corPadrao), contorno: /^#[0-9a-f]{6}$/i.test(contorno ?? "") ? contorno : null, medido: true };
    }
  }
  return { cor: corPadrao, contorno: null, medido: false };
}

// CSS do contorno de leitura: traço grosso + brilho justo da mesma cor (o fundo imediato da letra passa a ser o contorno)
export function cssContorno(contorno, px) {
  const t = Math.max(4, Math.round(px * 0.035));
  return {
    WebkitTextStroke: `${t}px ${contorno}`, paintOrder: "stroke fill",
    textShadow: `0 0 ${Math.round(t * 0.8)}px ${contorno}, 0 0 ${Math.round(t * 1.6)}px ${contorno}`,
  };
}
