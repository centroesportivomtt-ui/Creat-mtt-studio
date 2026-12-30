'use client';
// Clientes e marcas (redesenho, seção 5.8): uma linha por cliente (logo de 40 num quadro neutro, nome, estado da logo) que
// abre a gaveta do cliente. Com a logo cadastrada, o fecho do filme daquele cliente assina com ela sozinho. A imagem é
// conferida e regravada pelo motor; a logo nunca vai para o git. Só dentro da gaveta a logo aparece no fundo xadrez, que
// serve para conferir se o fundo é transparente de verdade antes de ela entrar no filme.
import { ChevronRight, CircleAlert, Plus } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import Gaveta from '@/componentes/Gaveta';
import { nomeCliente } from '@/lib/estados';

export type Marca = { slug: string; nome: string; logo: boolean; atualizado: string | null; mascote: string[];
  medidas?: { w: number | null; h: number | null; alfa: boolean | null } | null };
export type ListaMarcas = { marcas: Marca[]; fixos: string[] };

const POSES: { id: string; rotulo: string }[] = [
  { id: 'espiada', rotulo: 'Espiada' }, { id: 'placa', rotulo: 'Com a placa' }, { id: 'aceno', rotulo: 'Acenando' },
  { id: 'moto', rotulo: 'De moto' }, { id: 'carro', rotulo: 'De carro' },
];
const TIPOS = ['image/png', 'image/jpeg', 'image/webp'];
const LIMITE = 8 * 1024 * 1024;

/** Mesma regra do motor e da página de entregas: "Super Kal" e "super_kal" viram "super-kal". */
export function slugCliente(t: string): string {
  return t.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40).replace(/-+$/g, '');
}

export async function lerMarcas(): Promise<ListaMarcas | null> {
  try {
    const r = await fetch('/api/motor/v1/marcas', { cache: 'no-store' });
    return r.ok ? ((await r.json()) as ListaMarcas) : null;
  } catch { return null; }
}

type Recado = { tipo: 'ok' | 'erro'; texto: string } | null;
const iniciais = (nome: string) => nome.split(/[\s.-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '·';

export default function Marcas() {
  const [l, setL] = useState<ListaMarcas | null>(null);
  const [falhou, setFalhou] = useState(false);
  const [extras, setExtras] = useState<string[]>([]);
  const [novo, setNovo] = useState('');
  const [erroNovo, setErroNovo] = useState('');
  const [aberta, setAberta] = useState<string | null>(null);
  const [novoAberto, setNovoAberto] = useState(false);
  const carregar = useCallback(async () => {
    const c = await lerMarcas();
    if (c) { setL(c); setFalhou(false); } else setFalhou(true);
  }, []);
  useEffect(() => { void carregar(); }, [carregar]);

  const cadastradas = new Map((l?.marcas ?? []).map((m) => [m.slug, m]));
  const slugs = [...new Set([...(l?.marcas ?? []).map((m) => m.slug), ...(l?.fixos ?? []), ...extras])];
  return (
    <div data-teste="marcas">
      {falhou && !l && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />Não deu para ler as marcas agora. Recarregue a página.</p>}
      {!l && !falhou && <p className="pg-nota" aria-busy="true">Lendo as marcas…</p>}
      {l && (
        <ul className="lista">
          {slugs.map((s) => {
            const m = cadastradas.get(s) ?? null;
            const nome = nomeCliente(s, m?.nome);
            const versao = encodeURIComponent(m?.atualizado ?? '0');
            return (
              <li key={s}>
                <Gaveta titulo={nome} aberta={aberta === s} aoMudar={(a) => setAberta(a ? s : null)} teste={`gaveta-marca-${s}`}
                  gatilho={
                    <button type="button" className="linha" data-teste={`marca-linha-${s}`}>
                      <span className="pg-logo linha__icone" aria-hidden="true">
                        {m?.logo ? <img src={`/api/motor/v1/marcas/${s}/logo?v=${versao}`} alt="" width={40} height={40} loading="lazy" decoding="async" /> : <span>{iniciais(nome)}</span>}
                      </span>
                      <span className="linha__texto">
                        <span className="linha__titulo">{nome}</span>
                        <span className="linha__apoio">{m?.logo ? 'Logo cadastrada' : s === 'creat-mtt' ? 'A marca da casa' : <span className="pg-etiqueta">sem logo</span>}{m?.mascote.length ? ` · ${m.mascote.length} poses do mascote` : ''}</span>
                      </span>
                      <span />
                      <ChevronRight className="linha__seta" aria-hidden="true" />
                    </button>
                  }>
                  <FichaMarca slug={s} m={m} aoMudar={carregar} />
                </Gaveta>
              </li>
            );
          })}
          <li>
            <Gaveta titulo="Outro cliente" aberta={novoAberto} aoMudar={setNovoAberto} teste="gaveta-marca-nova"
              gatilho={
                <button type="button" className="linha" data-teste="marca-outro">
                  <span className="linha__icone" aria-hidden="true"><Plus /></span>
                  <span className="linha__texto"><span className="linha__titulo">Outro cliente</span></span>
                </button>
              }>
              <form className="pg-form-curto" onSubmit={(e) => {
                e.preventDefault();
                const s = slugCliente(novo);
                if (!s) { setErroNovo('Escreva o nome do cliente com letras ou números.'); return; }
                setErroNovo('');
                setExtras((x) => (x.includes(s) || slugs.includes(s) ? x : [...x, s]));
                setNovo('');
                setNovoAberto(false);
                window.setTimeout(() => setAberta(s), 420);
              }}>
                <label className="campo">
                  <span className="campo__rotulo">Nome do cliente</span>
                  <input className="campo" value={novo} onChange={(e) => setNovo(e.currentTarget.value)} maxLength={60} placeholder="Ex.: Padaria Pão Quente"
                    autoComplete="off" data-teste="marca-novo" />
                </label>
                {erroNovo && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erroNovo}</p>}
                <div className="pg-acoes"><button className="botao botao--vez" type="submit" data-teste="marca-novo-ok">Abrir a ficha</button></div>
              </form>
            </Gaveta>
          </li>
        </ul>
      )}
    </div>
  );
}

function FichaMarca({ slug, m, aoMudar }: { slug: string; m: Marca | null; aoMudar: () => Promise<void> }) {
  const [recado, setRecado] = useState<Recado>(null);
  const [indo, setIndo] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState(false);
  const voltaFoco = useRef<HTMLButtonElement>(null);
  const nome = nomeCliente(slug, m?.nome);
  const versao = encodeURIComponent(m?.atualizado ?? '0');

  async function enviar(alvo: string, f: File | undefined, rotulo: string) {
    if (!f) return;
    if (!TIPOS.includes(f.type)) { setRecado({ tipo: 'erro', texto: 'Mande a imagem em PNG, JPEG ou WEBP (de preferência PNG com fundo transparente).' }); return; }
    if (f.size > LIMITE) { setRecado({ tipo: 'erro', texto: 'A imagem passa de 8 MB. Exporte menor e mande de novo.' }); return; }
    setIndo(alvo); setRecado(null);
    try {
      const r = await fetch(`/api/motor/v1/marcas/${slug}/${alvo}`, { method: 'POST', headers: { 'content-type': f.type }, body: f });
      const c = await r.json().catch(() => null);
      if (r.status === 401) setRecado({ tipo: 'erro', texto: 'A sessão venceu. Entre com a senha de novo.' });
      else if (!r.ok) setRecado({ tipo: 'erro', texto: `Não entrou: ${typeof c?.detail === 'string' ? c.detail : `erro ${r.status}`}.` });
      else {
        // a ficha relê a lista ANTES do recado: o recado "800 × 800 px" nunca aparece ao lado do estado antigo (1024 × 1024)
        await aoMudar();
        setRecado({ tipo: 'ok', texto: `${rotulo} de ${nome} cadastrada (${c.w} × ${c.h} px${c.alfa ? ', fundo transparente' : ', fundo cheio'}).` });
      }
    } catch { setRecado({ tipo: 'erro', texto: 'Sem conexão. Tente de novo.' }); }
    setIndo(null);
  }
  async function apagar(alvo: string, rotulo: string) {
    setIndo(alvo); setRecado(null);
    try {
      const r = await fetch(`/api/motor/v1/marcas/${slug}/${alvo}/apagar`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
      if (!r.ok) setRecado({ tipo: 'erro', texto: `Não apaguei agora (erro ${r.status}). Tente de novo.` });
      else { await aoMudar(); setRecado({ tipo: 'ok', texto: `${rotulo} de ${nome} apagada. Os próximos filmes saem com a marca da creat.MTT no fecho.` }); }
    } catch { setRecado({ tipo: 'erro', texto: 'Sem conexão. Tente de novo.' }); }
    setIndo(null); setConfirmar(false);
    window.setTimeout(() => voltaFoco.current?.focus(), 30);
  }
  const med = m?.medidas;
  return (
    <div className="pg-marca" data-teste={`marca-${slug}`} data-logo={m?.logo ? 'sim' : 'nao'}>
      <div className="pg-marca__topo">
        <div className="pg-xadrez">
          {m?.logo
            ? <img src={`/api/motor/v1/marcas/${slug}/logo?v=${versao}`} alt={`Logo de ${nome}`} width={128} height={128} data-teste="marca-previa" />
            : <span aria-hidden="true">{nome.slice(0, 2).toUpperCase()}</span>}
        </div>
        <p className="pg-nota">
          {m?.logo
            ? <>Logo cadastrada{med?.w ? ` · ${med.w} × ${med.h} px` : ''}{med?.alfa === true ? ' · fundo transparente' : med?.alfa === false ? ' · fundo cheio' : ''}. O fecho dos filmes de {nome} assina com ela.</>
            : slug === 'creat-mtt' ? <>A marca da casa: sem cliente no pedido, o fecho já assina com a creat.MTT.</>
              : <>Sem a logo, o editor para e pede o arquivo antes de fechar o filme de {nome}. Mande PNG com fundo transparente, de 512 a 2048 px.</>}
        </p>
      </div>
      <div className="pg-acoes">
        <label className={`botao ${m?.logo ? 'botao--sec' : 'botao--vez'} pg-arquivo`} data-teste="marca-enviar" aria-busy={indo === 'logo'}>
          {indo === 'logo' ? 'Conferindo a imagem…' : m?.logo ? 'Trocar logo' : 'Enviar a logo'}
          <input className="so-leitor" type="file" accept="image/png,image/jpeg,image/webp" disabled={Boolean(indo)}
            onChange={(e) => { const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''; void enviar('logo', f, 'Logo'); }} />
        </label>
        {m?.logo && !confirmar && (
          <button ref={voltaFoco} type="button" className="botao botao--fantasma" disabled={Boolean(indo)} data-teste="marca-apagar"
            onClick={() => setConfirmar(true)}>Apagar a logo…</button>
        )}
      </div>
      {m?.logo && confirmar && (
        <div className="cartela" role="group" aria-label="Confirmar apagar a logo">
          <CircleAlert aria-hidden="true" />
          <p className="cartela__frase">Apagar a logo de {nome}?</p>
          <p className="cartela__apoio">Os próximos filmes saem com a marca da creat.MTT no fecho.</p>
          <span className="pg-acoes">
            <button type="button" className="botao" disabled={Boolean(indo)} data-teste="marca-apagar-sim" onClick={() => void apagar('logo', 'Logo')}>Apagar</button>
            <button type="button" className="botao botao--fantasma" onClick={() => setConfirmar(false)}>Manter</button>
          </span>
        </div>
      )}
      {recado && (recado.tipo === 'erro'
        ? <p className="cartela cartela--pequena" role="alert" data-teste="marca-recado"><CircleAlert aria-hidden="true" />{recado.texto}</p>
        : <p className="pg-ok" role="status" data-teste="marca-recado">{recado.texto}</p>)}
      <details className="pg-recolhido">
        <summary>Mascote · {m?.mascote.length ?? 0} de {POSES.length} poses</summary>
        <p className="pg-nota">PNG com fundo transparente, a arte aprovada de cada pose. A equipe nunca redesenha o mascote.</p>
        <p className="pg-nota" data-teste="mascote-ainda-nao">Por enquanto as poses só ficam guardadas aqui: o filme ainda não usa o mascote (só a logo entra no fecho).</p>
        <ul className="pg-poses">
          {POSES.map((p) => {
            const tem = Boolean(m?.mascote.includes(p.id));
            return (
              <li key={p.id} data-pose={p.id}>
                <div className="pg-xadrez pg-xadrez--pequeno">
                  {tem ? <img src={`/api/motor/v1/marcas/${slug}/mascote/${p.id}?v=${versao}`} alt={`Mascote de ${nome}: ${p.rotulo.toLowerCase()}`} width={56} height={56} loading="lazy" />
                    : <span aria-hidden="true">—</span>}
                </div>
                <span>{p.rotulo}</span>
                <label className="botao botao--sec botao--pequeno pg-arquivo" aria-busy={indo === `mascote/${p.id}`}>
                  {indo === `mascote/${p.id}` ? 'Conferindo…' : tem ? 'Trocar' : 'Enviar'}
                  <span className="so-leitor"> a pose {p.rotulo.toLowerCase()}</span>
                  <input className="so-leitor" type="file" accept="image/png,image/webp" disabled={Boolean(indo)}
                    onChange={(e) => { const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''; void enviar(`mascote/${p.id}`, f, `Pose “${p.rotulo}”`); }} />
                </label>
              </li>
            );
          })}
        </ul>
      </details>
    </div>
  );
}
