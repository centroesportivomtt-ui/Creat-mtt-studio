'use client';
// O lápis de cera: um traço por linha da frase, que segue o dedo. Porta linhasDe, traco, corta01, anima e risca da maquete.
//
// `caixa` precisa de `position: relative` (use a classe .lp-riscavel) e o `texto` é o <span> de dentro dela, com só o texto. O traço é
// um <svg class="lp-risco"> posto por fora do React, no fim da caixa: não o apague pelo React, use `some()` ou desmonte a caixa.
// O traço se refaz sozinho quando a caixa muda de tamanho ou a fonte termina de carregar.

const SVG = 'http://www.w3.org/2000/svg';
export const CERA = 'lp-cera';                   // id do filtro que a Casca põe na página
type Linha = { a: number; b: number; y: number };
type Grupo = { g: SVGGElement; x: number; w: number; de: number; ate: number };

const calmo = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const limita = (v: number) => Math.max(0, Math.min(1, v));

/** Toque curto no motor de vibração (Android); o iPhone não tem, e segue sem. */
export function vibra(ms: number | number[]): void {
  try { navigator.vibrate?.(ms); } catch { /* sem vibração */ }
}

function linhasDe(texto: HTMLElement, caixa: HTMLElement): Linha[] {
  const r = document.createRange();
  r.selectNodeContents(texto);
  const o = caixa.getBoundingClientRect();
  const l: Linha[] = [];
  for (const b of r.getClientRects()) {
    if (b.width < 2) continue;
    const y = b.top - o.top + b.height / 2, u = l[l.length - 1];
    if (u && Math.abs(u.y - y) < b.height * 0.5) { u.a = Math.min(u.a, b.left - o.left); u.b = Math.max(u.b, b.right - o.left); }
    else l.push({ a: b.left - o.left, b: b.right - o.left, y });
  }
  return l;
}

function risco(d: string, grossura: number): SVGPathElement {
  const p = document.createElementNS(SVG, 'path');
  p.setAttribute('pathLength', '100');
  p.setAttribute('stroke-width', String(grossura));
  p.setAttribute('d', d);
  return p;
}

/** mostra só de `de` a `ate` (0 a 1) da linha */
function corta01(x: Grupo, de: number, ate: number) {
  x.de = de;
  x.ate = ate;
  for (const p of x.g.children as unknown as SVGPathElement[]) {
    p.style.strokeDasharray = `${Math.max(0, (ate - de) * 100)} 400`;
    p.style.strokeDashoffset = String(-de * 100);
    p.style.opacity = ate - de < 0.004 ? '0' : '1';
  }
}

function anima(ms: number, passo: (k: number) => void): Promise<void> {
  return new Promise((fim) => {
    if (calmo() || ms <= 0) { passo(1); fim(); return; }
    const t0 = performance.now();
    const f = (agora: number) => {
      const k = Math.max(0, Math.min(1, (agora - t0) / ms));
      passo(1 - (1 - k) ** 3);
      if (k < 1) requestAnimationFrame(f); else fim();
    };
    requestAnimationFrame(f);
  });
}

/** `largura`: a maior linha, em px. `entre`: o que o dedo já cobriu, em px a partir da esquerda da caixa. */
export type Traco = { svg: SVGSVGElement; largura: number; entre(xa: number, xb: number): void; completa(ms?: number): Promise<void>; some(ms?: number): Promise<void> };
type TracoCheio = Traco & { linhas(): Grupo[] };

function desenha(caixa: HTMLElement, texto: HTMLElement, grossura: number, comeca: 'vazio' | 'cheio'): TracoCheio {
  caixa.querySelector(':scope > .lp-risco')?.remove();
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', 'lp-risco');
  svg.setAttribute('aria-hidden', 'true');
  svg.style.filter = `url(#${CERA})`;            // na folha de estilo, o endereço do filtro seria lido a partir do arquivo CSS
  let grupos: Grupo[] = [];
  let volta = 0;                                 // cada gesto novo cancela a animação que estava no meio
  let largura = 0;
  let medida = '';

  const montar = () => {
    const antes = grupos;
    grupos = linhasDe(texto, caixa).map((l, i) => {
      const a = l.a - 5, b = l.b + 7, w = b - a, y = l.y + 2, k = i % 2 ? 1 : -1;
      const g = document.createElementNS(SVG, 'g');
      g.append(
        risco(`M${a} ${y + 2.4 * k}C${a + w * 0.3} ${y - 2.6 * k} ${a + w * 0.62} ${y + 3 * k} ${b} ${y - 2 * k}`, grossura),
        risco(`M${a + w * 0.06} ${y + 4 * k}C${a + w * 0.4} ${y + 0.5 * k} ${a + w * 0.7} ${y + 4.6 * k} ${b - w * 0.03} ${y + 1.6 * k}`, grossura * 0.5),
      );
      return { g, x: a, w, de: 0, ate: 0 };
    });
    svg.replaceChildren(...grupos.map((x) => x.g));
    largura = Math.max(1, ...grupos.map((x) => x.w));
    medida = `${caixa.clientWidth}x${caixa.clientHeight}`;
    grupos.forEach((x, i) => {
      const u = antes[i] ?? antes[antes.length - 1];
      if (u) corta01(x, u.de, u.ate); else corta01(x, 0, comeca === 'cheio' ? 1 : 0);
    });
  };
  montar();
  caixa.append(svg);
  // girou o celular, mudou o tamanho da letra ou a fonte chegou depois: as linhas são outras, e o risco vai junto
  const refaz = (forca = false) => {
    if (!svg.isConnected) { olho?.disconnect(); return; }
    if (forca || medida !== `${caixa.clientWidth}x${caixa.clientHeight}`) montar();
  };
  const olho = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => refaz());
  olho?.observe(caixa);
  if (document.fonts?.status === 'loading') void document.fonts.ready.then(() => refaz(true));

  return {
    svg,
    get largura() { return largura; },
    linhas: () => grupos,
    entre(xa, xb) {
      volta++;
      for (const x of grupos) corta01(x, limita((Math.min(xa, xb) - x.x) / x.w), limita((Math.max(xa, xb) - x.x) / x.w));
    },
    completa(ms = 220) {
      const v = ++volta, de = grupos.map((x) => [x.de, x.ate]);
      return anima(ms, (k) => { if (v === volta) grupos.forEach((x, i) => { const [a, b] = de[i] ?? [0, 1]; corta01(x, a * (1 - k), b + (1 - b) * k); }); });
    },
    async some(ms = 200) {
      const v = ++volta, de = grupos.map((x) => [x.de, x.ate]);
      await anima(ms, (k) => { if (v === volta) grupos.forEach((x, i) => { const [a, b] = de[i] ?? [0, 0]; corta01(x, a, b - (b - a) * k); }); });
      if (v !== volta) return;                   // riscou de novo no meio do caminho: fica
      olho?.disconnect();
      svg.remove();
    },
  };
}

/** O risco que segue o dedo (`comeca: 'vazio'`) ou já pronto, para a frase que estava cortada ao abrir (`'cheio'`). */
export const traca = (caixa: HTMLElement, texto: HTMLElement, grossura: number, comeca: 'vazio' | 'cheio'): Traco => desenha(caixa, texto, grossura, comeca);

/** O lápis passa sozinho, uma linha depois da outra. Termina quando a última acaba; com movimento reduzido já nasce inteiro. */
export async function risca(caixa: HTMLElement, texto: HTMLElement, grossura: number): Promise<void> {
  const t = desenha(caixa, texto, grossura, 'vazio');
  if (calmo()) return t.completa(0);
  const n = t.linhas().length;
  // pela posição da linha, e não pelo elemento: se a caixa mudar de tamanho no meio, a animação segue nas linhas novas
  await Promise.all(Array.from({ length: n }, (_, i) => new Promise<void>((fim) => {
    window.setTimeout(() => { void anima(260, (k) => { const x = t.linhas()[i]; if (x) corta01(x, 0, k); }).then(fim); }, i * 150);
  })));
  for (const x of t.linhas()) corta01(x, 0, 1);
}

/** O visto da aprovação, por cima do filme (dentro de .lp-filme). `agora`: o lápis desenha; `parado`: já está lá. */
export function Visto({ modo }: { modo: 'parado' | 'agora' }) {
  return (
    <svg className="lp-visto" data-modo={modo} viewBox="0 0 200 160" aria-hidden="true" style={{ filter: `url(#${CERA})` }}>
      <path pathLength="100" d="M18 92C34 104 50 122 66 144 92 92 130 44 186 12" />
    </svg>
  );
}

/** A cera: borda irregular e falhas de grão. A Casca põe uma vez; o tamanho cobre uma tela de 430 px de largura. */
export function CeraFiltro() {
  return (
    <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true">
      <defs>
        <filter id={CERA} filterUnits="userSpaceOnUse" x="-30" y="-30" width="560" height="560">
          <feTurbulence type="fractalNoise" baseFrequency=".55" numOctaves="2" seed="7" result="g" />
          <feDisplacementMap in="SourceGraphic" in2="g" scale="3.2" result="t" />
          <feColorMatrix in="g" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 -9 0 0 5.9" result="f" />
          <feComposite in="t" in2="f" operator="in" />
        </filter>
      </defs>
    </svg>
  );
}
