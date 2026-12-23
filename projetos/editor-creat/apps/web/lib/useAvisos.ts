'use client';
// Avisos no celular (Web Push) sem a tela (23/12): saiu de componentes/AvisosNoCelular.tsx sem reescrever. Usam: a tela de sempre
// (Sistema e projeto) e as do lápis (Editando e Ajustes). A permissão só é pedida dentro do toque em ligar(). Sem biblioteca.
// No iPhone, o aviso só existe no app instalado na Tela de Início (iOS 16.4+); fora dele, `estado` é 'instalar'.
import { useCallback, useEffect, useRef, useState } from 'react';

export type EstadoAvisos = 'conferindo' | 'sem-suporte' | 'instalar' | 'negado' | 'indisponivel' | 'desligado' | 'ligando' | 'ligado' | 'desligando';
export type RecadoAvisos = { tom: 'ok' | 'erro'; texto: string };

const API = '/api/motor/v1/avisos';

function ehIos(): boolean {
  const ua = navigator.userAgent;
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
}
function instalado(): boolean {
  try {
    return window.matchMedia('(display-mode: standalone)').matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
  } catch { return false; }
}
function suporta(): boolean {
  return window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
}
/** "iPhone", "iPad", "Android" ou "Computador": o nome do aparelho na lista da tela Sistema. */
export function aparelhoDoNavegador(ua = navigator.userAgent, toque = navigator.maxTouchPoints): string {
  if (/iPhone|iPod/.test(ua)) return 'iPhone';
  if (/iPad/.test(ua) || (/Macintosh/.test(ua) && toque > 1)) return 'iPad';
  if (/Android/.test(ua)) return 'Android';
  return 'Computador';
}
function bytesDaChave(b64url: string): Uint8Array<ArrayBuffer> {
  const b64 = (b64url + '='.repeat((4 - (b64url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/');
  const bruto = atob(b64);
  const out = new Uint8Array(new ArrayBuffer(bruto.length));
  for (let i = 0; i < bruto.length; i++) out[i] = bruto.charCodeAt(i);
  return out;
}
function mesmaChave(sub: PushSubscription, chave: Uint8Array): boolean {
  const atual = sub.options?.applicationServerKey;
  if (!atual) return true;            // navegador que não informa: fica com a assinatura que tem
  const a = new Uint8Array(atual);
  return a.length === chave.length && a.every((b, i) => b === chave[i]);
}
export async function json<T>(r: Response | null): Promise<T | null> {
  return r?.ok ? ((await r.json().catch(() => null)) as T | null) : null;
}
export const pedir = (metodo: 'POST' | 'DELETE', caminho: string, corpo?: unknown) =>
  fetch(`${API}/${caminho}`, { method: metodo, cache: 'no-store', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo ?? {}) }).catch(() => null);
/** espera o service worker ficar ativo (o subscribe exige), com teto de 10 s */
function ativo(reg: ServiceWorkerRegistration): Promise<void> {
  if (reg.active) return Promise.resolve();
  return Promise.race([navigator.serviceWorker.ready.then(() => undefined), new Promise<void>((_, nao) => setTimeout(() => nao(new Error('sw')), 10_000))]);
}

/** `aoMudarAparelhos`: chamado sempre que a lista de aparelhos pode ter mudado (só a tela Sistema mostra a lista) */
export function useAvisos(usuario?: string, aoMudarAparelhos?: () => void) {
  const [estado, setEstado] = useState<EstadoAvisos>('conferindo');
  const [recado, setRecado] = useState<RecadoAvisos | null>(null);
  const chave = useRef<Uint8Array | null>(null);
  const ios = useRef(false);
  const aoMudar = useRef(aoMudarAparelhos);
  useEffect(() => { aoMudar.current = aoMudarAparelhos; });

  /** manda (ou reenvia) a assinatura deste aparelho ao editor */
  const registrar = useCallback(async (sub: PushSubscription) => {
    const j = sub.toJSON();
    const r = await pedir('POST', 'assinatura', {
      endpoint: sub.endpoint, chaves: { p256dh: j.keys?.p256dh ?? '', auth: j.keys?.auth ?? '' },
      aparelho: aparelhoDoNavegador(), ...(usuario ? { usuario } : {}),
    });
    return Boolean(r?.ok);
  }, [usuario]);

  /** a assinatura deste aparelho com a chave atual do editor (troca a velha se a chave mudou) */
  const assinatura = useCallback(async (reg: ServiceWorkerRegistration, criar: boolean): Promise<PushSubscription | null> => {
    const k = chave.current;
    if (!k) return null;
    let sub = await reg.pushManager.getSubscription();
    if (sub && !mesmaChave(sub, k)) { await sub.unsubscribe().catch(() => false); sub = null; }
    if (!sub && criar) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: k as Uint8Array<ArrayBuffer> });
    return sub;
  }, []);

  useEffect(() => {
    let vivo = true;
    (async () => {
      ios.current = ehIos();
      if (ios.current && !instalado()) { setEstado('instalar'); aoMudar.current?.(); return; }
      if (!suporta()) { setEstado('sem-suporte'); aoMudar.current?.(); return; }
      const c = await json<{ ligado?: boolean; chave_publica?: string | null }>(await fetch(`${API}/chave`, { cache: 'no-store' }).catch(() => null));
      if (!vivo) return;
      if (!c?.ligado || !c.chave_publica) { setEstado('indisponivel'); return; }
      try { chave.current = bytesDaChave(c.chave_publica); } catch { setEstado('indisponivel'); return; }
      aoMudar.current?.();
      if (Notification.permission === 'denied') { setEstado('negado'); return; }
      if (Notification.permission !== 'granted') { setEstado('desligado'); return; }
      // permissão já dada: reenvia a assinatura atual em silêncio (o navegador pode ter trocado o endereço dela)
      try {
        const reg = await navigator.serviceWorker.getRegistration('/');
        const sub = reg ? await assinatura(reg, false) : null;
        if (!vivo) return;
        if (!sub) { setEstado('desligado'); return; }
        setEstado('ligado');
        if (await registrar(sub)) aoMudar.current?.();
      } catch { if (vivo) setEstado('desligado'); }
    })();
    return () => { vivo = false; };
  }, [assinatura, registrar]);

  async function ligar() {
    setRecado(null);
    setEstado('ligando');
    try {
      // a permissão vem primeiro, ainda dentro do toque (o Safari só pergunta durante o gesto)
      const perm = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
      if (perm === 'denied') { setEstado('negado'); return; }
      if (perm !== 'granted') { setEstado('desligado'); setRecado({ tom: 'erro', texto: 'Sem permissão. Toque de novo e escolha Permitir.' }); return; }
      const reg = await navigator.serviceWorker.register('/sw.js', { scope: '/', updateViaCache: 'none' });
      await ativo(reg);
      const sub = await assinatura(reg, true);
      if (!sub || !(await registrar(sub))) throw new Error('registro');
      setEstado('ligado');
      setRecado({ tom: 'ok', texto: 'Pronto. Quando a versão sair, o celular avisa.' });
      navigator.vibrate?.(8);
      aoMudar.current?.();
    } catch {
      setEstado('desligado');
      setRecado({ tom: 'erro', texto: 'Não deu para ligar agora. Tente de novo.' });
    }
  }
  async function desligar() {
    setRecado(null);
    setEstado('desligando');
    try {
      const reg = await navigator.serviceWorker.getRegistration('/');
      const sub = reg ? await reg.pushManager.getSubscription() : null;
      if (sub) {
        const endpoint = sub.endpoint;
        await sub.unsubscribe().catch(() => false);
        await pedir('DELETE', 'assinatura', { endpoint });
      }
      setEstado('desligado');
      aoMudar.current?.();
    } catch {
      setEstado('ligado');
      setRecado({ tom: 'erro', texto: 'Não deu para desligar agora. Tente de novo.' });
    }
  }

  return { estado, ligar, desligar, recado, setRecado, ios: ios.current };
}
