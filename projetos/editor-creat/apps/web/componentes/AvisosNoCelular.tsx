'use client';
// 09/12: "Avisar no celular quando ficar pronto" (Web Push). O dono fecha o site e o celular avisa quando a versão sai.
// Um componente, dois lugares: o cartão na tela Sistema (com o teste e a lista de aparelhos) e uma linha discreta no projeto
// enquanto o editor trabalha. A permissão só é pedida depois do toque no interruptor. Sem biblioteca: só a API do navegador.
// No iPhone, o aviso só existe no app instalado na Tela de Início (iOS 16.4+); fora dele, a tela ensina os 2 passos.
import { useCallback, useEffect, useRef, useState } from 'react';

type Estado = 'conferindo' | 'sem-suporte' | 'instalar' | 'negado' | 'indisponivel' | 'desligado' | 'ligando' | 'ligado' | 'desligando';
type Aparelho = { id: string; aparelho: string | null; usuario: string | null; criada_em: string; ultimo_ok: string | null; falhas: number };
type Variante = 'sistema' | 'projeto';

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
async function json<T>(r: Response | null): Promise<T | null> {
  return r?.ok ? ((await r.json().catch(() => null)) as T | null) : null;
}
const pedir = (metodo: 'POST' | 'DELETE', caminho: string, corpo?: unknown) =>
  fetch(`${API}/${caminho}`, { method: metodo, cache: 'no-store', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo ?? {}) }).catch(() => null);
/** espera o service worker ficar ativo (o subscribe exige), com teto de 10 s */
function ativo(reg: ServiceWorkerRegistration): Promise<void> {
  if (reg.active) return Promise.resolve();
  return Promise.race([navigator.serviceWorker.ready.then(() => undefined), new Promise<void>((_, nao) => setTimeout(() => nao(new Error('sw')), 10_000))]);
}
const dia = (iso: string | null) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
};

export default function AvisosNoCelular({ variante, usuario }: { variante: Variante; usuario?: string }) {
  const [estado, setEstado] = useState<Estado>('conferindo');
  const [recado, setRecado] = useState<{ tom: 'ok' | 'erro'; texto: string } | null>(null);
  const [testando, setTestando] = useState(false);
  const [aparelhos, setAparelhos] = useState<Aparelho[] | null>(null);
  const chave = useRef<Uint8Array | null>(null);
  const ios = useRef(false);

  const lerAparelhos = useCallback(async () => {
    if (variante !== 'sistema') return;
    const c = await json<{ assinaturas?: Aparelho[] }>(await fetch(`${API}/assinaturas`, { cache: 'no-store' }).catch(() => null));
    if (c && Array.isArray(c.assinaturas)) setAparelhos(c.assinaturas);
  }, [variante]);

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
      if (ios.current && !instalado()) { setEstado('instalar'); void lerAparelhos(); return; }
      if (!suporta()) { setEstado('sem-suporte'); void lerAparelhos(); return; }
      const c = await json<{ ligado?: boolean; chave_publica?: string | null }>(await fetch(`${API}/chave`, { cache: 'no-store' }).catch(() => null));
      if (!vivo) return;
      if (!c?.ligado || !c.chave_publica) { setEstado('indisponivel'); return; }
      try { chave.current = bytesDaChave(c.chave_publica); } catch { setEstado('indisponivel'); return; }
      void lerAparelhos();
      if (Notification.permission === 'denied') { setEstado('negado'); return; }
      if (Notification.permission !== 'granted') { setEstado('desligado'); return; }
      // permissão já dada: reenvia a assinatura atual em silêncio (o navegador pode ter trocado o endereço dela)
      try {
        const reg = await navigator.serviceWorker.getRegistration('/');
        const sub = reg ? await assinatura(reg, false) : null;
        if (!vivo) return;
        if (!sub) { setEstado('desligado'); return; }
        setEstado('ligado');
        if (await registrar(sub)) void lerAparelhos();
      } catch { if (vivo) setEstado('desligado'); }
    })();
    return () => { vivo = false; };
  }, [assinatura, registrar, lerAparelhos]);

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
      void lerAparelhos();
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
      void lerAparelhos();
    } catch {
      setEstado('ligado');
      setRecado({ tom: 'erro', texto: 'Não deu para desligar agora. Tente de novo.' });
    }
  }
  async function testar() {
    if (testando) return;
    setTestando(true);
    setRecado(null);
    const r = await pedir('POST', 'teste');
    const c = await json<{ enviados?: number; falhas?: number }>(r);
    setTestando(false);
    if (!c) { setRecado({ tom: 'erro', texto: 'O teste não saiu. Tente de novo.' }); return; }
    const n = c.enviados ?? 0;
    setRecado(n > 0
      ? { tom: 'ok', texto: `Teste enviado para ${n} aparelho${n === 1 ? '' : 's'}${c.falhas ? ` (${c.falhas} falhou)` : ''}.` }
      : { tom: 'erro', texto: 'Nenhum aparelho recebeu o teste.' });
    void lerAparelhos();
  }

  const ligado = estado === 'ligado' || estado === 'desligando';
  const indo = estado === 'ligando' || estado === 'desligando';
  const travado = !['ligado', 'desligado'].includes(estado);
  const textoEstado: Record<Estado, string> = {
    conferindo: 'Conferindo…', 'sem-suporte': 'Este navegador não recebe avisos', instalar: 'Só no app instalado', negado: 'Bloqueado neste navegador',
    indisponivel: 'Avisos indisponíveis agora', desligado: 'Desligado neste aparelho', ligando: 'Ligando…', ligado: 'Avisos ligados neste aparelho',
    desligando: 'Desligando…',
  };
  const idEstado = `avisos-estado-${variante}`;
  const interruptor = variante === 'projeto' ? (
    <button type="button" role="switch" aria-checked={ligado} aria-describedby={idEstado} disabled={travado}
      className="chave chave--menu avisos__chave" data-teste="avisos-chave"
      onClick={() => void (ligado ? desligar() : ligar())}>
      <span className="chave__texto">
        {/* no projeto a frase de cima já diz "quando ficar pronto": o nome fica curto */}
        <span className="chave__nome">Avisar neste celular</span>
        <span className="chave__estado" id={idEstado}>{textoEstado[estado]}</span>
      </span>
      <span className="chave__trilho" aria-hidden="true"><span className="chave__bola" /></span>
    </button>
  ) : (
    // tela Sistema (redesenho): interruptor na linha, como os outros ajustes
    <button type="button" role="switch" aria-checked={ligado} aria-describedby={idEstado} disabled={travado}
      className="linha" data-teste="avisos-chave" onClick={() => void (ligado ? desligar() : ligar())}>
      <span className="linha__texto">
        <span className="linha__titulo">Avisar quando ficar pronto</span>
        <span className="linha__apoio" id={idEstado}>{textoEstado[estado]}</span>
      </span>
      <span className="pg-trilho" aria-hidden="true" />
    </button>
  );
  const explica = estado === 'instalar' ? (
    <ol className={variante === 'projeto' ? 'avisos__passos' : 'pg-avisos-passos'} data-teste="avisos-instalar">
      <li>Toque em <b>Compartilhar</b> → <b>Adicionar à Tela de Início</b>.</li>
      <li>Abra por lá e ative aqui.</li>
    </ol>
  ) : estado === 'negado' ? (
    <p className={variante === 'projeto' ? 'aviso' : 'pg-nota'} data-teste="avisos-negado">{ios.current
      ? 'Para reativar: Ajustes do iPhone → Notificações → Editor → Permitir.'
      : 'Para reativar: toque no cadeado ao lado do endereço → Notificações → Permitir.'}</p>
  ) : estado === 'sem-suporte' && variante === 'sistema' ? (
    <p className="pg-nota">Use o Chrome no Android ou o app instalado no iPhone.</p>
  ) : null;
  const linhaRecado = recado && (variante === 'projeto'
    ? <p className={recado.tom === 'ok' ? 'aviso' : 'erro'} role="status" data-teste="avisos-recado">{recado.texto}</p>
    : <p className={recado.tom === 'ok' ? 'pg-ok' : 'cartela cartela--pequena erro'} role="status" data-teste="avisos-recado">{recado.texto}</p>);

  if (variante === 'projeto') {
    // no projeto: só aparece quando ajuda (sem suporte, motor sem avisos ou ainda conferindo, a linha some)
    if (['conferindo', 'sem-suporte', 'indisponivel'].includes(estado)) return null;
    return (
      <div className="avisos avisos--projeto" data-teste="avisos-projeto" data-estado={estado}>
        <p className="avisos__frase">Pode fechar. Aviso você quando ficar pronto.</p>
        {interruptor}
        {explica}
        {linhaRecado}
      </div>
    );
  }
  // tela Sistema: o conteúdo da gaveta "Avisos no celular" (o título é o da gaveta)
  return (
    <div className="pg-gaveta" id="avisos" data-teste="avisos-sistema" data-estado={estado}>
      <p className="pg-nota">Feche o site e o celular avisa quando a versão fica pronta ou quando a equipe precisa de você.</p>
      <ul className="lista"><li>{interruptor}</li></ul>
      {explica}
      {ligado && (
        <div className="pg-acoes">
          <button type="button" className="botao botao--sec" onClick={() => void testar()} disabled={testando || indo} data-teste="avisos-teste">
            {testando ? 'Mandando…' : 'Mandar um teste'}
          </button>
        </div>
      )}
      {linhaRecado}
      {aparelhos && aparelhos.length > 0 && (
        <div className="campo">
          <p className="campo__rotulo">Aparelhos com aviso ligado</p>
          <ul className="pg-aparelhos" data-teste="avisos-aparelhos">
            {aparelhos.map((a) => (
              <li key={a.id}>
                <b>{a.aparelho || 'Aparelho'}</b>{a.usuario ? ` · ${a.usuario}` : ''}{a.criada_em ? ` · desde ${dia(a.criada_em)}` : ''}
                {a.falhas > 0 ? <span> · {a.falhas} falha{a.falhas === 1 ? '' : 's'}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
