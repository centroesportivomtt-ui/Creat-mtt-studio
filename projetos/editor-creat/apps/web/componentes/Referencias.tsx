'use client';
import { CircleAlert } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

type Ref = { id: string; url: string; autor?: string | null; titulo?: string | null; licao?: string; duracao_s?: number; planos?: number; plano_medio_s?: number };
type Andamento = { id: string; url: string; estado: string; erro?: string };

// Estudos de caso: cole o link de um Reel (ou TikTok, YouTube, Drive, Dropbox público). O editor baixa, mede ritmo e gancho,
// transcreve e o diretor passa a usar como referência.
export default function Referencias() {
  const [lista, setLista] = useState<Ref[]>([]);
  const [andamento, setAndamento] = useState<Andamento[]>([]);
  const [erro, setErro] = useState('');
  const [indo, setIndo] = useState(false);
  const carregar = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/referencias', { cache: 'no-store' });
      if (r.ok) { const c = await r.json(); setLista(c.referencias ?? []); setAndamento(c.andamento ?? []); }
    } catch { /* tenta de novo no próximo ciclo */ }
  }, []);
  useEffect(() => { carregar(); const t = setInterval(carregar, 5000); return () => clearInterval(t); }, [carregar]);
  return (
    <div className="pg-gaveta">
      <form className="pg-form-curto" data-teste="form-referencia" onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const url = String(f.get('url') ?? '').trim();
        const nota = String(f.get('nota') ?? '').trim();
        if (!url) return;
        setIndo(true); setErro('');
        try {
          const r = await fetch('/api/motor/v1/referencias', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ url, ...(nota ? { nota } : {}) }) });
          const c = await r.json().catch(() => null);
          if (!r.ok) setErro(typeof c?.detail === 'string' ? c.detail : 'Não deu para ler esse link.');
          else (e.target as HTMLFormElement).reset();
        } catch { setErro('Sem conexão. Tente de novo.'); }
        setIndo(false); carregar();
      }}>
        <p className="pg-nota">Cole o link de um Reel que você admira. A equipe mede o ritmo e o gancho e usa como referência nos próximos filmes.</p>
        <label className="campo">
          <span className="campo__rotulo">Link do vídeo de referência</span>
          <input className="campo" name="url" type="url" required maxLength={500} placeholder="https://www.instagram.com/reel/..." autoComplete="off" />
        </label>
        <label className="campo">
          <span className="campo__rotulo">O que aprender dele? (opcional)</span>
          <input className="campo" name="nota" maxLength={300} placeholder="Ex.: o gancho nos 2 primeiros segundos" autoComplete="off" />
        </label>
        {erro && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>}
        <div className="pg-acoes">
          <button className="botao botao--vez" type="submit" disabled={indo} data-teste="ler-referencia">{indo ? 'Mandando…' : 'Ler e aprender'}</button>
        </div>
        <p className="pg-nota">Funciona com link público. Se a rede pedir login, baixe o vídeo e mande como material.</p>
      </form>
      {andamento.length > 0 && (
        <ul className="lista" data-teste="referencias-andamento">
          {andamento.map((a, i) => (
            <li key={`${a.id}-${i}`} className="linha">
              <span className="linha__texto"><span className="linha__titulo">{a.estado === 'lendo' ? 'Lendo…' : 'Não deu'}</span><span className="linha__apoio">{a.erro ?? a.url}</span></span>
            </li>
          ))}
        </ul>
      )}
      <ul className="lista" data-teste="referencias">
        {lista.length === 0 && <li><p className="pg-nota">Nenhum estudo de caso ainda.</p></li>}
        {lista.map((r, i) => (
          <li key={`${r.id}-${i}`} className="linha">
            <span className="linha__texto">
              <span className="linha__titulo">{r.licao}</span>
              <span className="linha__apoio"><a className="pg-pedido__link" href={r.url} target="_blank" rel="noreferrer noopener">{r.autor ?? 'ver o vídeo'}</a>{r.titulo ? ` · ${r.titulo.slice(0, 60)}` : ''}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
