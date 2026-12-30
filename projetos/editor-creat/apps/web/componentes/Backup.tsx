'use client';
import { CircleAlert } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

type Estado = {
  destino: string; estado: string; ultimo_ok?: string; ultima_tentativa?: string; bytes?: number; arquivos?: number; erro?: string | null;
  horas_desde_o_ultimo?: number; midia_fora?: { arquivos: number; bytes: number }; destino_fixo?: boolean;
  r2?: boolean; copias?: string[];
};
// Cloudflare no editor (GET /saude): entregas do filme aprovado e espelho do material. Campo ausente = desligado.
type Nuvem = { entregas?: { ligado?: boolean; ultimo_ok?: string }; espelho?: { ligado?: boolean; teto_gb?: number } };
const NOME_COPIA: Record<string, string> = { R2: 'Cloudflare', Dropbox: 'Dropbox' };

export const ROTULO_BACKUP: Record<string, string> = {
  ok: 'em dia', falha: 'falhou', rodando: 'fazendo agora…', 'sem destino': 'falta o endereço do Dropbox', 'nunca rodou': 'ainda não rodou',
};
/** o motor guarda o erro como veio; o texto de programador não chega ao dono */
const limpo = (t: string) => (/error|exception|timeout|traceback|\bpage\.|errno/i.test(t) ? (/dropbox/i.test(t) ? 'A cópia no Dropbox não entrou. Quase sempre é a conta cheia: libere espaço lá e toque em Fazer o backup agora. A cópia no Cloudflare continua valendo.' : 'A última cópia não entrou. Toque em Fazer o backup agora para tentar de novo.') : t);
const mb = (n?: number) => (typeof n === 'number' ? n >= 1073741824 ? `${(n / 1073741824).toFixed(0)} GB` : `${(n / 1048576).toFixed(n < 1048576 ? 2 : 1).replace('.', ',')} MB` : '');
const quando = (iso?: string) => (iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '');

// Backup diário: o que não se refaz (banco, memória da casa, direções e relatórios) vai para o Cloudflare (R2) e/ou o Dropbox
// do dono. Vídeo não entra.
export default function Backup() {
  const [e, setE] = useState<Estado | null>(null);
  const [erro, setErro] = useState('');
  const [indo, setIndo] = useState(false);
  const [nuvem, setNuvem] = useState<Nuvem | null>(null);
  useEffect(() => {
    fetch('/api/motor/v1/saude', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((c) => { if (c) setNuvem(c); }).catch(() => {});
  }, []);
  const carregar = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/backup', { cache: 'no-store' });
      if (r.ok) setE(await r.json());
    } catch { /* tenta de novo no próximo ciclo */ }
  }, []);
  useEffect(() => { carregar(); const t = setInterval(carregar, 8000); return () => clearInterval(t); }, [carregar]);
  async function postar(caminho: string, corpo: unknown) {
    setIndo(true); setErro('');
    try {
      const r = await fetch(`/api/motor/v1/backup/${caminho}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo) });
      const c = await r.json().catch(() => null);
      if (!r.ok) setErro(typeof c?.detail === 'string' ? c.detail : 'Não deu certo. Tente de novo.');
      else setE(c);
      return r.ok;
    } catch { setErro('Sem conexão. Tente de novo.'); return false; } finally { setIndo(false); }
  }
  const configurado = e?.destino === 'configurado';
  return (
    <div className="pg-gaveta" data-teste="backup" id="backup">
      <p className="pg-backup-estado" data-teste="backup-estado">
        <strong>{e ? (ROTULO_BACKUP[e.estado] ?? e.estado) : 'carregando…'}</strong>
        {e?.ultimo_ok ? ` · último backup bom em ${quando(e.ultimo_ok)}` : ''}
        {e?.bytes ? ` · ${e.arquivos} arquivos, ${mb(e.bytes)}` : ''}
      </p>
      <p className="pg-nota">Uma vez por dia, o que não se refaz (projetos, pedidos, direções, relatórios e regras) sai do servidor e fica guardado no Cloudflare e, se você salvar o link, numa pasta do seu Dropbox.</p>
      {(e?.r2 || (e?.copias?.length ?? 0) > 0) && (
        <p className="pg-nota" data-teste="backup-destinos">
          {e?.copias?.length ? <>Último backup guardado em <b>{e.copias.map((c) => NOME_COPIA[c] ?? c).join(' e ')}</b>.</> : <>Vai para o <b>Cloudflare</b>{e?.destino === 'configurado' ? ' e, se você salvar o link, para o Dropbox' : ''}.</>}
        </p>
      )}
      {nuvem && (nuvem.entregas?.ligado || nuvem.espelho?.ligado) && (
        <ul className="pg-aparelhos" data-teste="caderno-cloudflare" aria-label="Cloudflare no editor">
          {nuvem.entregas?.ligado && (
            <li>Página de entregas: <b>ligada</b>. Filme aprovado sobe sozinho{nuvem.entregas.ultimo_ok ? ` · último envio bom em ${quando(nuvem.entregas.ultimo_ok)}` : ''}.</li>
          )}
          {nuvem.espelho?.ligado && (
            <li>Material enviado: guardado também no Cloudflare (até {String(nuvem.espelho.teto_gb ?? 4).replace('.', ',')} GB grátis).</li>
          )}
        </ul>
      )}
      {erro && <p className="cartela cartela--pequena erro" role="alert"><CircleAlert aria-hidden="true" /><span>{erro}</span></p>}
      {e?.erro && <p className="cartela cartela--pequena erro"><CircleAlert aria-hidden="true" /><span>{limpo(e.erro)}</span></p>}
      {e?.midia_fora && e.midia_fora.arquivos > 0 && (
        <p className="pg-nota">Vídeo e áudio não entram no backup ({e.midia_fora.arquivos} arquivos, {mb(e.midia_fora.bytes)}): continuam guardados no servidor.</p>
      )}
      <form className="pg-form-curto" onSubmit={async (ev) => {
        ev.preventDefault();
        const form = ev.currentTarget;
        const pedido = String(new FormData(form).get('pedido') ?? '').trim();
        if (!/^https:\/\/www\.dropbox\.com\/request\/[A-Za-z0-9]{8,40}$/.test(pedido)) {
          setErro('Esse não é o link de uma solicitação de arquivos do Dropbox. Ele começa com https://www.dropbox.com/request/');
          return;
        }
        if (await postar('config', { pedido })) form.reset();
      }}>
        <label className="campo">
          <span className="campo__rotulo">{configurado ? 'Trocar a pasta do Dropbox (link da solicitação de arquivos)' : 'Link da solicitação de arquivos do Dropbox'}</span>
          <input className="campo" name="pedido" type="url" required maxLength={200} placeholder="https://www.dropbox.com/request/..." autoComplete="off" data-teste="backup-pedido" />
        </label>
        <div className="pg-acoes">
          <button className={`botao ${configurado ? 'botao--sec' : 'botao--vez'}`} type="submit" disabled={indo} data-teste="backup-salvar">{configurado ? 'Trocar destino' : 'Salvar destino'}</button>
          <button className={`botao ${configurado ? 'botao--vez' : 'botao--sec'}`} type="button" disabled={indo || !configurado} data-teste="backup-agora" onClick={() => postar('rodar', {})}>Fazer backup agora</button>
        </div>
      </form>
      {e?.destino_fixo && <p className="pg-nota">O destino está fixado nas variáveis da hospedagem; trocar por aqui não tem efeito.</p>}
      <p className="pg-nota">Depois de salvo, o backup sai sozinho uma vez por dia. O link fica só no servidor e não aparece mais na tela.</p>
    </div>
  );
}
