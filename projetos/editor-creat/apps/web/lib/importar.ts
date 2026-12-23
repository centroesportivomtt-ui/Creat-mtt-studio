// Trazer vídeo por link do Dropbox ou do Drive (saiu de componentes/Projeto.tsx em 23/12; a tela de sempre e as do lápis usam daqui).
import { erroSemVersao } from './versao';

export function extrairLinks(texto: string): string[] {
  const achados = texto.match(/https:\/\/[^\s<>"'”“]+/g) ?? [];
  return [...new Set(achados.map((u) => u.replace(/[),.;!?]+$/, '')))].slice(0, 30);
}

// Pasta do Google Drive (o motor lista os vídeos de dentro): /drive/folders/<id>, /drive/u/0/folders, /drive/mobile/folders,
// folderview?id= e embeddedfolderview?id=. Serve só para o texto de espera ("Lendo a pasta…"); quem decide é o motor.
export function ehPastaDrive(url: string): boolean {
  try {
    const u = new URL(url);
    return /(^|\.)drive\.google\.com$/i.test(u.hostname) && (/\/folders\//.test(u.pathname) || /^\/(embedded)?folderview\/?$/.test(u.pathname));
  } catch { return false; }
}

// nome curto do link para a mensagem: o arquivo do caminho (C0016.MP4) ou o site
export function rotuloLink(url: string): string {
  if (ehPastaDrive(url)) return 'pasta do Drive';
  try {
    const u = new URL(url);
    const ultimo = decodeURIComponent(u.pathname.split('/').filter(Boolean).pop() ?? '');
    return /\.[a-z0-9]{2,4}$/i.test(ultimo) ? ultimo.slice(0, 40) : `${u.hostname}${u.pathname}`.slice(0, 40);
  } catch {
    return url.slice(0, 40);
  }
}

/** Manda UM link para a fila do motor. `detalhe`: o que ele achou na pasta. `sessao`: a senha venceu (quem chama leva para entrar). */
export async function importarLink(pid: string, url: string): Promise<{ ok: true; detalhe?: string; aviso?: string } | { ok: false; erro: string; sessao?: boolean }> {
  let host = '';
  try { host = new URL(url).hostname.toLowerCase(); } catch { /* inválido */ }
  if (!/(^|\.)(dropbox\.com|dropboxusercontent\.com|drive\.google\.com|docs\.google\.com)$/.test(host)) return { ok: false, erro: 'não é link do Dropbox nem do Google Drive.' };
  try {
    const r = await fetch(`/api/motor/v1/projetos/${pid}/importar`, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ url }),
    });
    if (r.status === 401) return { ok: false, erro: 'entre com a senha de novo.', sessao: true };
    const c = await r.json().catch(() => null);
    if (r.ok) return { ok: true, ...(typeof c?.detalhe === 'string' && c.detalhe ? { detalhe: c.detalhe } : {}), ...(typeof c?.aviso === 'string' ? { aviso: c.aviso } : {}) };
    return { ok: false, erro: typeof c?.detail === 'string' ? erroSemVersao(c.detail)
      : r.status === 422 ? 'esse link está grande demais ou veio quebrado. Copie de novo e cole aqui.'
        : `o editor não conseguiu agora (erro ${r.status}). Toque em Importar de novo.` };
  } catch {
    return { ok: false, erro: 'sem conexão com o editor agora. Confira a internet e toque em Importar de novo.' };
  }
}
