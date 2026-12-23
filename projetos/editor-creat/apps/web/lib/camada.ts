'use client';
// Camadas das telas do lápis (folha de meia tela, tela Mudar): cada uma põe uma entrada no histórico, e o voltar do celular
// fecha a última antes de sair da tela.
//
// Como funciona: `pilha` é o que está aberto na tela; `nivel` é quantas entradas nossas há no histórico. Quem abre ou fecha só mexe
// na pilha; logo depois `acertar` iguala as duas contas (empurra o que falta, volta o que sobra). Uma folha que fecha para abrir
// outra no mesmo toque reaproveita a entrada. O estado da entrada leva `lp: n` junto do estado interno do Next (o pushState já
// remendado por ele copia o dele), senão o voltar recarregaria a página.
//
// Para ir a outra tela por código logo depois de fechar uma folha, use `depoisDeFechar(() => router.push(...))`: um voltar em
// andamento cancelaria a navegação. Link comum dentro da folha não precisa disso: `acertar` vê que a página já é outra.
import { useEffect, useRef } from 'react';

type Camada = { fechar: () => void; hash?: string };
const pilha: Camada[] = [];
let nivel = 0;
let caminho = '';                               // página em que `nivel` foi contado
let nossoHash = '';                             // o último hash que uma camada pôs no endereço
let voltando = false;                           // history.go em andamento: o popstate que vem é nosso, não do dono
let prazo: number | undefined;
let marcado: number | undefined;
let ouvindo = false;
let espera: (() => void)[] = [];

const noEstado = () => Number((window.history.state as { lp?: number } | null)?.lp) || 0;
const semHash = () => window.location.pathname + window.location.search;

function agendar(ms = 0) {
  window.clearTimeout(marcado);
  marcado = window.setTimeout(acertar, ms);
}

function empurrar(c: Camada, n: number) {
  const h = window.history;
  // o Next regrava o estado ao reler a página e apaga a nossa marca: repõe na entrada de baixo antes de subir
  if (noEstado() !== n - 1) h.replaceState({ ...(h.state as object | null), lp: n - 1 }, '');
  if (c.hash) {
    // página aberta já com o hash: a entrada de baixo fica sem ele, senão o voltar cairia na mesma camada
    if (window.location.hash === c.hash) h.replaceState({ lp: n - 1 }, '', semHash());
    h.pushState({ lp: n }, '', semHash() + c.hash);
    nossoHash = c.hash;
  } else h.pushState({ lp: n }, '');
}

function acertar() {
  marcado = undefined;
  if (voltando) return;
  // um link dentro da folha já levou para outra página: a entrada dela ficou para trás, e voltar agora desfaria a navegação
  if (nivel > 0 && caminho !== window.location.pathname) { nivel = noEstado(); caminho = window.location.pathname; }
  if (pilha.length < nivel) {
    voltando = true;
    prazo = window.setTimeout(() => { voltando = false; nivel = noEstado(); agendar(); }, 800);
    window.history.go(pilha.length - nivel);
    return;
  }
  if (pilha.length > nivel) {
    for (let i = nivel; i < pilha.length; i++) empurrar(pilha[i], i + 1);
    nivel = pilha.length;
    caminho = window.location.pathname;
  } else if (nivel > 0) {
    // a entrada foi reaproveitada por outra camada: o endereço acompanha a que está aberta
    const certo = [...pilha].reverse().find((c) => c.hash)?.hash ?? '';
    const atual = window.location.hash;
    if (atual !== certo && (certo || atual === nossoHash)) { window.history.replaceState({ lp: nivel }, '', semHash() + certo); nossoHash = certo; }
  }
  const agora = espera;
  espera = [];
  for (const f of agora) f();
}

function aoVoltar(e: PopStateEvent) {
  const n = Number((e.state as { lp?: number } | null)?.lp) || 0;
  nivel = n;
  caminho = window.location.pathname;
  if (voltando) { voltando = false; window.clearTimeout(prazo); agendar(); return; }
  while (pilha.length > n) pilha.pop()!.fechar();
  if (pilha.length < n) agendar();              // entrada de uma camada que não existe mais (Avançar, ou volta de outra página)
}

function ligar() {
  if (ouvindo) return;
  ouvindo = true;
  window.addEventListener('popstate', aoVoltar);
}

/** A Casca chama ao abrir: conta as entradas desta página e descarta a que sobrou de uma página recarregada com folha aberta. */
export function comecarCamadas(): void {
  ligar();
  if (caminho !== window.location.pathname) { nivel = noEstado(); caminho = window.location.pathname; }
  agendar(400);                                 // dá tempo de a tela reabrir a camada dela pelo hash
}

/** `aberta` põe a camada no histórico; o voltar do celular chama `fechar`. `hash` (ex.: '#mudar') entra no endereço. */
export function useCamada(aberta: boolean, fechar: () => void, hash?: string): void {
  const f = useRef(fechar);
  useEffect(() => { f.current = fechar; });
  useEffect(() => {
    if (!aberta) return;
    ligar();
    const c: Camada = { fechar: () => f.current(), hash };
    pilha.push(c);
    agendar();
    return () => {
      const i = pilha.indexOf(c);
      if (i < 0) return;                        // já saiu pelo voltar do celular
      pilha.splice(i, 1);
      agendar();
    };
  }, [aberta, hash]);
}

/** Roda `fn` quando o histórico estiver assentado (a folha que acabou de fechar já saiu dele). */
export function depoisDeFechar(fn: () => void): void {
  espera.push(fn);
  agendar();
}
