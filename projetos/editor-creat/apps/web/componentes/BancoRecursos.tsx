'use client';
// Banco de recursos (22/12, comando do dono): o que o editor tem à mão para montar (efeitos gravados, imagens de apoio) e onde ele
// cola a chave gratuita do banco de imagens. A chave só entra: nem o motor nem esta tela a mostram de volta.
import { useCallback, useEffect, useState, type FormEvent } from 'react';

type Banco = { ligado: boolean; origem?: string | null };
type Estado = { bancos: Record<string, Banco>; apoio_externo?: boolean; imagem_ia?: boolean; prateleira?: number };
type Teste = { funciona: boolean | null; motivo?: string; guardada?: boolean };
type Efeitos = { ligado: boolean; gravacoes: number; no_servidor: number; familias?: Record<string, number> };

const NOMES: Record<string, string> = { pixabay: 'Pixabay', pexels: 'Pexels' };

export function resumoBanco(e: Estado | null, ef: Efeitos | null): string {
  const imagens = e && Object.values(e.bancos ?? {}).some((b) => b.ligado);
  return [ef?.gravacoes ? `${ef.gravacoes} efeitos` : '', e ? (imagens ? 'imagens ligadas' : e.prateleira ? `${e.prateleira} imagens` : 'falta a chave de imagens') : ''].filter(Boolean).join(' · ');
}

export async function lerBanco(): Promise<{ estado: Estado | null; efeitos: Efeitos | null }> {
  const pegar = async <T,>(url: string): Promise<T | null> => {
    try {
      const r = await fetch(url, { cache: 'no-store' });
      return r.ok ? ((await r.json()) as T) : null;
    } catch { return null; }
  };
  const [estado, saude] = await Promise.all([pegar<Estado>('/api/motor/v1/bancos/chaves'), pegar<{ efeitos?: Efeitos | null }>('/api/motor/v1/saude')]);
  return { estado, efeitos: saude?.efeitos ?? null };
}

export default function BancoRecursos({ aoMudar }: { aoMudar?: (resumo: string) => void }) {
  const [e, setE] = useState<Estado | null>(null);
  const [ef, setEf] = useState<Efeitos | null>(null);
  const [lido, setLido] = useState(false);
  const [indo, setIndo] = useState(false);
  const [recado, setRecado] = useState('');
  const [erro, setErro] = useState('');

  const ler = useCallback(async () => {
    const r = await lerBanco();
    setE(r.estado); setEf(r.efeitos); setLido(true);
    aoMudar?.(resumoBanco(r.estado, r.efeitos));
  }, [aoMudar]);
  useEffect(() => { void ler(); }, [ler]);

  async function gravar(banco: string, chave: string | null) {
    setIndo(true); setErro(''); setRecado('');
    try {
      const r = await fetch('/api/motor/v1/bancos/chaves', {
        method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ [banco]: chave }),
      });
      if (r.status === 401) { window.location.assign('/entrar?volta=%2Fsistema'); return false; }
      const d = (await r.json().catch(() => null)) as (Estado & { teste?: Record<string, Teste>; detail?: string }) | null;
      if (!r.ok || !d) { setErro(typeof d?.detail === 'string' ? d.detail : 'Não deu para guardar agora. Tente de novo.'); return false; }
      setE(d);
      aoMudar?.(resumoBanco(d, ef));
      const t = d.teste?.[banco];
      if (t && t.funciona === false) { setErro(`O ${NOMES[banco]} recusou esta chave. Confira se copiou inteira.`); return false; }
      setRecado(chave === null ? 'Chave apagada.' : t?.funciona ? 'Chave conferida e guardada. O editor já pode buscar imagens.' : 'Chave guardada. Não deu para conferir agora.');
      return true;
    } catch {
      setErro('O servidor não respondeu. Tente de novo.');
      return false;
    } finally { setIndo(false); }
  }

  const enviar = (banco: string) => async (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const f = ev.currentTarget;
    const campo = f.elements.namedItem('chave') as HTMLInputElement | null;
    const v = campo?.value.trim() ?? '';
    if (!v) { setErro('Cole a chave primeiro.'); return; }
    if (await gravar(banco, v)) f.reset();
  };

  const px = e?.bancos?.pixabay;
  return (
    <div className="pg-gaveta" data-teste="banco-recursos">
      {ef && (
        <p className="pg-nota" data-teste="banco-efeitos">
          {ef.gravacoes} efeitos sonoros gravados, {ef.no_servidor} já no servidor. O resto chega sozinho quando o editor está parado.
        </p>
      )}
      {lido && !e && !ef && <p className="pg-nota">O servidor não respondeu agora. Feche e abra de novo.</p>}
      {(!lido || e) && <p className="pg-nota" data-teste="banco-imagens">
        {!lido ? 'Conferindo…'
          : px?.ligado ? 'Imagens de apoio: ligadas. O editor busca foto e vídeo que combinam com a fala.'
            : e?.prateleira ? `Imagens de apoio: ${e.prateleira} prontas na casa. Com a chave gratuita do Pixabay o editor também busca vídeo.`
              : 'Imagens de apoio: falta a chave gratuita do Pixabay. Sem ela o editor só usa o que você gravou.'}
      </p>}
      {e && (
        <form className="pg-gaveta" onSubmit={enviar('pixabay')} autoComplete="off">
          <label className="campo">
            <span className="campo__rotulo">{px?.ligado ? 'Trocar a chave do Pixabay' : 'Chave do Pixabay'}</span>
            <input className="campo" name="chave" type="password" maxLength={128} autoComplete="off" autoCapitalize="off" spellCheck={false}
              placeholder="Cole a chave aqui" data-teste="banco-chave" />
            <span className="campo__dica">
              É grátis: <a href="https://pixabay.com/api/docs/" target="_blank" rel="noreferrer">abra esta página</a>, entre na conta e copie o código que aparece em “key”.
            </span>
          </label>
          <button className="botao botao--vez" type="submit" disabled={indo} data-teste="banco-guardar">{indo ? 'Conferindo…' : 'Guardar chave'}</button>
          {px?.ligado && px.origem !== 'variavel' && (
            <button className="botao botao--fantasma" type="button" disabled={indo} onClick={() => void gravar('pixabay', null)} data-teste="banco-apagar">Apagar a chave</button>
          )}
        </form>
      )}
      {recado && <p className="pg-nota" role="status" data-teste="banco-recado">{recado}</p>}
      {erro && <p className="erro" role="alert" data-teste="banco-erro">{erro}</p>}
    </div>
  );
}
