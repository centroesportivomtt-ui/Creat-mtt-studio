'use client';
// Acervo (especificação 3.7): filtros de cor, texturas, legendas e trilhas da casa, lidos de GET /v1/acervo (números nunca
// fixos). Abas em chips que quebram em duas linhas no celular (nenhuma escondida). Segue o tema do aparelho. O motor ainda
// não manda a prova de cada filtro (metade original, metade com o filtro), o "usado em: filme · segundo" nem a busca de
// imagem pela frase: a página mostra o que existe e diz o que ainda não chega, sem desenho inventado.
import { useEffect, useMemo, useState } from 'react';
import { naLinguaDoDono } from '@/lib/vocabulario';
import './nova.css';

type Item = { id: string; titulo?: string; descricao?: string; etiquetas?: string[]; forca?: string; usos?: string[]; no_filme?: boolean;
  provado?: boolean; bpm?: number | null; dur?: number | null; energia?: unknown; clima?: unknown };
type Familia = { id: string; nome: string; total: number; itens?: Item[] };
type Tipo = { tipo: 'lut' | 'textura' | 'legenda' | 'trilha'; nome: string; total: number; fora_de_uso?: number; erro?: string; familias: Familia[] };
type Aba = 'lut' | 'textura' | 'legenda' | 'trilha' | 'imagem';

const ABAS: { id: Aba; nome: string }[] = [
  { id: 'lut', nome: 'Filtros de cor' }, { id: 'textura', nome: 'Texturas' }, { id: 'legenda', nome: 'Legendas' }, { id: 'trilha', nome: 'Trilhas' }, { id: 'imagem', nome: 'Achar imagem' },
];
const APOIO: Record<Exclude<Aba, 'imagem'>, string> = {
  lut: 'Cada filtro muda a cor do filme inteiro. O editor escolhe pelo clima da cena.',
  textura: 'No filme a textura vai sempre fraquinha: a porcentagem é a força usada.',
  legenda: 'Os estilos de legenda que o editor escolhe para cada linguagem.',
  trilha: 'As trilhas da casa, liberadas para filme de cliente e anúncio.',
};
const FORCA: Record<string, string> = { suave: 'suave', media: 'média', forte: 'forte' };
const maiuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

export default function Acervo() {
  const [tipos, setTipos] = useState<Tipo[] | null>(null);
  const [erro, setErro] = useState('');
  const [aba, setAba] = useState<Aba>('lut');
  useEffect(() => {
    try { const a = localStorage.getItem('acervo-aba'); if (a && ABAS.some((x) => x.id === a)) setAba(a as Aba); } catch { /* */ }
    let vivo = true;
    void fetch('/api/motor/v1/acervo?limite=500', { cache: 'no-store' }).then(async (r) => {
      if (!vivo) return;
      if (r.status === 401) { window.location.href = '/entrar?volta=/acervo'; return; }
      if (!r.ok) { setErro('Não deu para ler o acervo agora. Tente de novo em instantes.'); return; }
      const c = await r.json().catch(() => null);
      setTipos(Array.isArray(c?.tipos) ? c.tipos : []);
    }).catch(() => vivo && setErro('Sem conexão com o editor agora.'));
    return () => { vivo = false; };
  }, []);
  const trocar = (a: Aba) => { setAba(a); try { localStorage.setItem('acervo-aba', a); } catch { /* */ } };
  const porTipo = useMemo(() => Object.fromEntries((tipos ?? []).map((t) => [t.tipo, t])) as Partial<Record<Tipo['tipo'], Tipo>>, [tipos]);
  const n = (t: Tipo['tipo']) => porTipo[t]?.total ?? 0;
  const tipo = aba === 'imagem' ? null : porTipo[aba];

  return (
    <main className="pagina nv-pg" data-teste="acervo">
      <h1 className="nv-pg__titulo">Filtros e legendas</h1>
      {tipos && (
        <p className="nv-pg__lead">{plural(n('lut'), 'filtro de cor', 'filtros de cor')}, {plural(n('textura'), 'textura', 'texturas')}, {plural(n('legenda'), 'estilo de legenda', 'estilos de legenda')} e {plural(n('trilha'), 'trilha da casa', 'trilhas da casa')}.</p>
      )}
      <p className="nv-pg__apoio">Tudo liberado para usar nos filmes.</p>
      <div className="nv-chips" role="tablist" aria-label="Partes do acervo" onKeyDown={(e) => {
        // padrão de abas: as setas andam entre os chips e só o chip ativo entra no Tab
        const k = ABAS.findIndex((a) => a.id === aba);
        const novo = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (k + 1) % ABAS.length : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (k + ABAS.length - 1) % ABAS.length
          : e.key === 'Home' ? 0 : e.key === 'End' ? ABAS.length - 1 : -1;
        if (novo < 0) return;
        e.preventDefault();
        trocar(ABAS[novo].id);
        window.requestAnimationFrame(() => document.getElementById(`acervo-aba-${ABAS[novo].id}`)?.focus());
      }}>
        {ABAS.map((a) => (
          <button key={a.id} type="button" role="tab" id={`acervo-aba-${a.id}`} aria-selected={aba === a.id} aria-controls="acervo-painel" tabIndex={aba === a.id ? 0 : -1}
            className="nv-chip" onClick={() => trocar(a.id)} data-teste={`acervo-aba-${a.id}`}>{a.nome}</button>
        ))}
      </div>
      {erro && <p className="nv-pg__erro" role="alert">{erro}</p>}
      <div role="tabpanel" id="acervo-painel" aria-labelledby={`acervo-aba-${aba}`} tabIndex={0} className="nv-pg__painel">
      {!tipos && !erro && <p className="nv-pg__apoio" role="status">Lendo o acervo…</p>}

      {aba === 'imagem' && (
        <section className="nv-pg__secao" aria-label="Achar imagem">
          <p className="nv-pg__corpo">Descreva o que você procura e eu acho no seu próprio material.</p>
          <p className="nv-pg__apoio">A busca pela frase já funciona dentro da montagem, mas ainda não tem caminho por esta página. Por enquanto, peça na conversa do projeto, por exemplo: «acha no meu vídeo o cliente com a sacola».</p>
        </section>
      )}

      {tipo && (
        <section className="nv-pg__secao" aria-label={tipo.nome}>
          <p className="nv-pg__apoio">{aba !== 'imagem' && APOIO[aba]}</p>
          {tipo.erro && <p className="nv-pg__erro">{naLinguaDoDono(tipo.erro)}</p>}
          {tipo.familias.map((f) => (
            <div key={f.id} className="nv-pg__familia">
              <h2 className="nv-pg__subtitulo">{naLinguaDoDono(f.nome)} <span className="nv-pg__conta">{f.total}</span></h2>
              <ul className={aba === 'trilha' ? 'nv-pg__lista' : 'nv-pg__grade'}>
                {(f.itens ?? []).map((i) => (
                  <li key={i.id} className={aba === 'trilha' ? 'nv-pg__linha' : 'nv-pg__ladrilho'} data-tipo={aba}>
                    {aba === 'legenda' && <span className="nv-pg__aa" aria-hidden="true">Aa</span>}
                    <p className="nv-pg__nome">{maiuscula(naLinguaDoDono(i.titulo ?? i.id.replace(/[_-]+/g, ' ')))}</p>
                    {i.descricao && <p className="nv-pg__frase">{naLinguaDoDono(i.descricao.replace(/ (da|na) onda \d+/g, ''))}</p>}
                    <p className="nv-pg__meta">
                      {aba === 'trilha'
                        ? [typeof i.bpm === 'number' ? `${Math.round(i.bpm)} batidas por minuto` : null, typeof i.dur === 'number' ? `${Math.round(i.dur)} s` : null].filter(Boolean).join(' · ')
                        : i.forca ? `força ${FORCA[i.forca] ?? i.forca}` : ''}
                    </p>
                    <p className="nv-pg__uso">{i.no_filme === false ? 'Fora de uso' : 'Liberado para usar'}</p>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}
      </div>
    </main>
  );
}
