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
  const deHoje = (dq) => (props?.semSolta && !(props.fonte && props.corContorno) ? doContorno(dq) : dq);   // (o estilo com contorno próprio tem a conta dele)
  for (const tr of props?.destaqueTrechos ?? []) {
    const [a, b, cor, contorno] = tr;
    if (Math.min(fim, b) - Math.max(ini, a) >= 0.5 * dur) {
      return deHoje({ cor: corDoNome(cor, corPadrao), contorno: /^#[0-9a-f]{6}$/i.test(contorno ?? "") ? contorno : null, medido: true });
    }
  }
  return deHoje({ cor: corPadrao, contorno: null, medido: false });
}

// 23/12 (`semSolta`, filme do olhar de hoje): vermelho com contorno preto (4,6:1) some na carne e pesa na roupa clara. A cor que não lê
// com folga no preto sai com contorno BRANCO e a tinta escurecida no mesmo tom (a mesma conta de rostos.py, `_tinta_no_contorno`)
const FOLGA_CONTORNO = 5.5;
const doContorno = (dq) => (razaoHex(dq.cor, dq.contorno ?? "#000000") >= FOLGA_CONTORNO ? dq
  : { ...dq, cor: corLegivel(dq.cor, "#FFFFFF", FOLGA_CONTORNO), contorno: "#FFFFFF" });

// LEITURA GARANTIDA (16/12, onda 7 "nada sai errado"). Super Kal v9: legenda_contraste mediu 13 de 24 amostras abaixo de 3:1.
// Causa, conferida renderizando este kit sobre os quadros reais da v9: o motor mandava "vermelho COM contorno preto" para a
// página, mas o contorno só entrava na palavra-chave; a palavra FALADA (qualquer uma) também ganha a cor do destaque e saía
// vermelha sem contorno ("UMA" sobre a camisa azul-clara: 1,3:1; "MEU" sobre a camisa: 1,1:1). E a palavra branca só tinha a
// sombra larga (branco sobre camisa branca, ~1,3:1 no lado sem sombra). O fundo do vídeo não chega ao kit (o overlay é
// renderizado à parte, transparente), então a garantia não pode depender de medir: toda palavra de legenda leva o contorno de
// leitura. O fundo imediato da letra passa a ser o contorno, em qualquer cena: branco 21:1, âmbar 11,8:1, vermelho #E5231B
// 4,59:1 (a cor da paleta mais escura; toda cor da paleta passa de 4,5:1 contra o preto ou contra o branco).
// O traço é desenhado por baixo do preenchimento (paint-order), então a letra não afina; metade dele fica para fora.
export function cssLeitura(px, cor = "#000000") {
  const t = Math.max(4, Math.round(px * 0.055));          // 104 px -> 6 px de traço (3 px para fora da letra)
  const h = Math.max(2, Math.round(t * 0.5));
  return {
    WebkitTextStroke: `${t}px ${cor}`, paintOrder: "stroke fill",
    // brilho justo e denso da mesma cor (fecha o anel de 1 a 4 px em volta da letra) + a sombra suave de sempre por baixo
    // (empilhado: o vermelho da casa só tem 4,59:1 contra o preto PURO, então o anel inteiro tem de ser preto pleno)
    textShadow: `0 0 ${h}px ${cor}, 0 0 ${h}px ${cor}, 0 0 ${h}px ${cor}, 0 0 ${t}px ${cor}, 0 0 ${t}px ${cor}, 0 4px 18px rgba(0, 0, 0, 0.45)`,
  };
}

// A TINTA DE LEITURA (16/12, onda 7): o vermelho da casa #E5231B tem 4,59:1 contra o preto PURO, e o filme é H.264 4:2:0: o
// croma do vermelho vaza no contorno e o anel vira (12, 2, 3). Medido: letra vermelha com contorno preto de 3 px sobre o quadro
// real da v9 dá 4,59:1 no PNG e 4,47:1 depois do H.264 (crf 16). Sem folga nenhuma, o vermelho nunca passaria de 4,5:1 no filme.
// Então a cor do destaque, quando não chega a ALVO_LEITURA contra o próprio contorno, sobe (ou desce, no contorno branco) na
// MESMA proporção nos três canais (o tom não muda): #E5231B -> #EC241C (4,87:1 contra o preto; ~4,77:1 depois do H.264). Cor que já passa não muda.
export const ALVO_LEITURA = 4.8;

function razaoHex(a, b) {
  const la = luminancia(a), lb = luminancia(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

export function corLegivel(cor, contorno = "#000000", alvo = ALVO_LEITURA) {
  if (!/^#[0-9a-f]{6}$/i.test(cor ?? "")) return cor;
  const rgb = [1, 3, 5].map((i) => parseInt(cor.slice(i, i + 2), 16));
  const hex = (v) => "#" + v.map((x) => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, "0")).join("").toUpperCase();
  // 22/12 (contorno colorido dos estilos novos, ex. azul-marinho): a tinta clareia contra contorno escuro e escurece contra claro
  const claro = luminancia(contorno) < 0.18;
  let k = 1, h = cor;
  for (let n = 0; n < 60 && razaoHex(h, contorno) < alvo; n++) {
    k = claro ? k * 1.01 : k / 1.01;
    h = hex(rgb.map((x) => (claro ? Math.max(x, 1) : x) * k));
  }
  return h;
}

// a cor do contorno de leitura que separa `cor` (#RRGGBB) do fundo: preto, a não ser que a cor seja escura demais para ele
// (razão < 4,5 contra o preto e maior contra o branco)
export function contornoPara(cor) {
  const l = luminancia(cor);
  const preto = (l + 0.05) / 0.05, branco = 1.05 / (l + 0.05);
  return preto >= 4.5 || preto >= branco ? "#000000" : "#FFFFFF";
}

// 22/12 (estilos com fonte e contorno próprios): a tinta e o contorno da palavra-chave quando o ESTILO traz o contorno dele
// (`props.corContorno`). O fundo imediato da letra é esse contorno, então a cor da chave se mede contra ele; cor trocada pelo motor
// (fundo medido, conserto) que não lê nesse contorno leva o contorno que a separa. Sem `corContorno`: null (vale a conta de sempre).
export function chaveDoEstilo(p, dq) {
  if (!/^#[0-9a-f]{6}$/i.test(p?.corContorno ?? "")) return null;
  const ct = razaoHex(dq.cor, p.corContorno) >= 4.5 ? p.corContorno : (dq.contorno || contornoPara(dq.cor));
  return { cor: corLegivel(dq.cor, ct), contorno: ct };
}

// o traço (px) do contorno de um estilo com fonte própria; metade dele fica para fora da letra
// (23/12: `tetoTraco` = o texto de impacto, letra de 180 px ou mais, pede contorno mais grosso que os 10 px de fora da legenda)
export const tracoEstilo = (px, p = {}) => Math.min(p.tetoTraco ?? 20, Math.max(8, Math.round(px * (p.contorno ?? 0.055))));

// Contorno em ANEL: cópias da letra em volta dela (sombras sem borrão). O -webkit-text-stroke do Chromium junta as pontas em bico
// (não lê stroke-linejoin em texto) e fonte de cartaz ou pincel, cheia de nós, saía com espinhos no contorno (visto a 100% na
// Bowlby One e na Permanent Marker). O anel é redondo em qualquer fonte e nunca come a letra. `dy`: anel deslocado (sombra dura).
function anel(r, cor, dy = 0) {
  const out = [];
  for (const [raio, n] of r > 4 ? [[r, Math.max(16, Math.ceil(r * 3))], [r * 0.5, 12]] : [[r, 16]]) {
    for (let k = 0; k < n; k++) {
      const a = (k / n) * Math.PI * 2;
      out.push(`${(Math.cos(a) * raio).toFixed(2)}px ${(Math.sin(a) * raio + dy).toFixed(2)}px 0 ${cor}`);
    }
  }
  return out;
}

// Contorno e sombra do estilo com fonte própria: `contorno` = traço em em do corpo (metade fica para fora da letra), de 4 a 10 px para
// fora: menos que isso some na cena clara (medido: 1,5:1 com 2 px); mais, a régua de contraste do motor (qa/legenda_contraste,
// CONTORNO_PX 12) já lê o contorno como letra. `sombra` = "suave" (a de sempre), "dura" (degrau da cor `corSombra`, letra de cartaz)
// ou "nenhuma". Estilo sem nenhum dos dois campos: a cssLeitura, byte a byte.
export function cssEstilo(px, cor, p = {}) {
  if (p.contorno == null && p.sombra == null) return cssLeitura(px, cor);
  const r = tracoEstilo(px, p) / 2, d = Math.min(10, Math.max(3, Math.round(px * 0.05)));
  const camadas = anel(r, cor);
  if (p.sombra === "dura") camadas.push(...anel(r, p.corSombra ?? cor, d), `0 ${Math.round(d * 1.8)}px ${d * 2}px rgba(0, 0, 0, 0.35)`);
  else if (p.sombra !== "nenhuma" && luminancia(cor) <= 0.5) camadas.push("0 4px 18px rgba(0, 0, 0, 0.45)");
  return { textShadow: camadas.join(", ") };
}

// o mesmo anel para o adesivo com fonte própria: até 7 px para fora e um degrau curto da cor do contorno embaixo (mais grosso que
// isso, a régua de contraste do motor mede o contorno como se fosse a letra)
export function cssAdesivo(px, cor, traco) {
  const r = Math.min(7, (px * traco) / 2), dy = Math.min(4, px * 0.04);
  return { textShadow: [...anel(r, cor), ...anel(r, cor, dy), `0 ${(px * 0.12).toFixed(1)}px ${(px * 0.18).toFixed(1)}px rgba(0, 0, 0, 0.45)`].join(", ") };
}

// CSS do contorno de leitura: traço grosso + brilho justo da mesma cor (o fundo imediato da letra passa a ser o contorno)
export function cssContorno(contorno, px) {
  const t = Math.max(4, Math.round(px * 0.035));
  return {
    WebkitTextStroke: `${t}px ${contorno}`, paintOrder: "stroke fill",
    textShadow: `0 0 ${Math.round(t * 0.8)}px ${contorno}, 0 0 ${Math.round(t * 1.6)}px ${contorno}`,
  };
}
