'use client';
// Para quem é o filme. Cliente sem logo faz o editor parar e pedir o arquivo, então a logo entra aqui mesmo, sem sair do pedido (sair
// pararia o envio dos vídeos). «Cliente novo» só vale com a logo: nome e arquivo na mesma folha, e ele passa a existir para os próximos.
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { lerMarcas, slugCliente, type ListaMarcas } from '@/componentes/Marcas';
import { lerDoEditor } from '@/lib/apiLapis';
import { nomeCliente, type ClientesEntregas } from '@/lib/estados';
import { semJargao } from '@/lib/textoLapis';
import Folha from '../Folha';
import Icone from '../Icone';

export const CASA = 'creat-mtt';
export type Cliente = { slug: string; nome: string; logo: boolean; versao: string };
export type Clientes = { lista: Cliente[]; /** o que o motor sugere para este projeto, quando não é a casa */ sugerido: string | null; /** a lista chegou */ lida: boolean; reler: () => Promise<void> };

const limpo = (t: string) => t.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

/** Sem projeto ainda: só a lista de marcas; o sugerido chega quando ele nasce. */
export function useClientes(pid: string | null): Clientes {
  const [m, setM] = useState<ListaMarcas | null>(null);
  const [e, setE] = useState<ClientesEntregas | null>(null);
  const reler = useCallback(async () => { const l = await lerMarcas(); if (l) setM(l); }, []);
  useEffect(() => { void reler(); }, [reler]);
  useEffect(() => {
    if (!pid) return;
    let vivo = true;
    void lerDoEditor<ClientesEntregas>(`/entregas/clientes?projeto=${encodeURIComponent(pid)}`).then((r) => { if (vivo && r.ok) setE(r.dados); });
    return () => { vivo = false; };
  }, [pid]);
  const lista = useMemo(() => {
    const marcas = new Map((m?.marcas ?? []).map((x) => [x.slug, x]));
    const nomes = new Map((e?.clientes ?? []).map((x) => [x.slug, x.nome]));
    const slugs = [...new Set([CASA, ...(m?.fixos ?? []), ...marcas.keys(), ...nomes.keys()])];
    return slugs.map((s): Cliente => ({ slug: s, nome: nomeCliente(s, marcas.get(s)?.nome ?? nomes.get(s)), logo: s === CASA || Boolean(marcas.get(s)?.logo), versao: marcas.get(s)?.atualizado ?? '0' }));
  }, [m, e]);
  const sugerido = e?.sugerido && e.sugerido !== CASA ? e.sugerido : null;
  return { lista, sugerido, lida: m !== null, reler };
}

/** O cliente que o próprio pedido cita («a promoção da Padaria Trigal»). Citou a creat também: quem decide é o motor. */
export function clienteCitado(texto: string, lista: Cliente[]): string | null {
  const t = ` ${limpo(texto)} `;
  if (/ creat /.test(t)) return null;
  return lista.find((c) => c.slug !== CASA && limpo(c.nome).length > 2 && t.includes(` ${limpo(c.nome)} `))?.slug ?? null;
}

const TIPOS: Record<string, string> = { svg: 'image/svg+xml', pdf: 'application/pdf', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp' };
/** Botão que manda a logo do cliente para o editor. Devolve pelo `aoMandar` só depois que o motor aceitou o arquivo. */
export function MandarLogo({ nome, className, rotulo, aoMandar, aoSessao }: { /** null: falta o nome */ nome: string | null; className: string; rotulo: string; aoMandar: (slug: string) => void | Promise<void>; aoSessao: () => void }) {
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  async function mandar(f: File | undefined) {
    if (!f || !nome) return;
    const tipo = TIPOS[f.name.split('.').pop()?.toLowerCase() ?? ''] ?? f.type;
    if (!Object.values(TIPOS).includes(tipo)) { setErro('Esse arquivo não serve como logo. Mande em SVG, PDF ou PNG.'); return; }
    if (f.size > 8 * 1024 * 1024) { setErro('A logo passa de 8 MB. Mande um arquivo menor.'); return; }
    setIndo(true); setErro('');
    const slug = slugCliente(nome);
    const r = await fetch(`/api/motor/v1/marcas/${slug}/logo`, { method: 'POST', headers: { 'content-type': tipo }, body: f }).catch(() => null);
    const c = (await r?.json().catch(() => null)) as { detail?: unknown } | null;
    if (r?.ok) await aoMandar(slug);
    else if (r?.status === 401) { aoSessao(); return; }
    else setErro(!r ? 'Sem internet agora. Tente de novo.' : typeof c?.detail === 'string' ? semJargao(c.detail) : 'A logo não entrou agora. Tente de novo.');
    setIndo(false);
  }
  return (
    <>
      <label className={`lp-escolher ${className}`} aria-disabled={indo || undefined} data-teste="mandar-logo">
        {indo ? 'Conferindo a logo…' : rotulo}
        <input type="file" accept=".svg,.pdf,image/svg+xml,application/pdf,image/png,image/jpeg,image/webp" disabled={indo}
          onChange={(e) => { const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''; void mandar(f); }} />
      </label>
      {erro && <p className="lp-dizer" role="alert" data-teste="logo-erro">{erro}</p>}
    </>
  );
}

export function SeloCliente({ c }: { c: Cliente }) {
  return (
    <i className="lp-selo-cliente" aria-hidden="true">
      {c.logo && c.slug !== CASA ? <img src={`/api/motor/v1/marcas/${c.slug}/logo?v=${encodeURIComponent(c.versao)}`} alt="" width={36} height={36} loading="lazy" /> : c.nome.slice(0, 1).toUpperCase()}
    </i>
  );
}

export default function ParaQuem({ aberta, aoFechar, clientes, valor, aoEscolher, aoSessao }: {
  aberta: boolean; aoFechar: () => void; clientes: Clientes; valor: string; aoEscolher: (slug: string) => void; aoSessao: () => void;
}) {
  const [novo, setNovo] = useState<string | null>(null);         // null: a lista; texto: o nome do cliente novo
  const [semLogo, setSemLogo] = useState<Cliente | null>(null);  // tocou num cliente sem logo: a folha pede a logo antes de fechar
  const campo = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!aberta) { const t = window.setTimeout(() => { setNovo(null); setSemLogo(null); }, 400); return () => window.clearTimeout(t); } }, [aberta]);
  useEffect(() => { if (novo === '') campo.current?.focus(); }, [novo]);
  const { lista } = clientes;
  const tocar = (c: Cliente) => { aoEscolher(c.slug); if (c.logo) aoFechar(); else setSemLogo(c); };
  const setas = (e: KeyboardEvent<HTMLElement>) => {
    const passo = ({ ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 } as Record<string, number>)[e.key];
    if (!passo) return;
    e.preventDefault();
    const l = [...e.currentTarget.querySelectorAll<HTMLElement>('[role=radio]')];
    l[(l.indexOf(document.activeElement as HTMLElement) + passo + l.length) % l.length]?.focus();
  };
  const slugNovo = novo ? slugCliente(novo) : '';
  const jaTem = lista.find((c) => c.slug === slugNovo);
  const chegou = async (slug: string) => { await clientes.reler(); aoEscolher(slug); aoFechar(); };
  return (
    <Folha aberta={aberta} aoFechar={aoFechar} titulo={semLogo ? semLogo.nome : novo !== null ? 'Cliente novo' : 'Para quem é o filme'} teste="folha-quem">
      {semLogo ? (
        <>
          <p>Sem a logo, o editor para e pede o arquivo. Mande agora e o filme sai de uma vez.</p>
          <MandarLogo nome={semLogo.nome} className="lp-botao lp-botao--vez" rotulo="Mandar a logo" aoMandar={chegou} aoSessao={aoSessao} />
          <button type="button" className="lp-botao" onClick={aoFechar} data-teste="logo-depois">Mandar depois</button>
        </>
      ) : novo !== null ? (
        <>
          <label className="lp-campo">Nome do cliente
            <input ref={campo} type="text" value={novo} maxLength={40} autoComplete="off" onChange={(e) => setNovo(e.currentTarget.value)} data-teste="cliente-nome" />
          </label>
          {jaTem?.logo ? <button type="button" className="lp-botao lp-botao--vez" onClick={() => tocar(jaTem)}>{jaTem.nome} já está na lista. Usar</button> : slugNovo ? (
            <>
              <p className="lp-dizer lp-apoio">O filme termina com a logo dele. O melhor arquivo é SVG ou PDF; PNG grande também serve.</p>
              <MandarLogo nome={novo} className="lp-botao lp-botao--vez" rotulo="Escolher a logo" aoMandar={chegou} aoSessao={aoSessao} />
            </>
          ) : <p className="lp-dizer lp-apoio">Escreva o nome e, em seguida, escolha a logo dele.</p>}
        </>
      ) : (
        <>
          <div className="lp-clientes" role="radiogroup" aria-label="Para quem é o filme" onKeyDown={setas}>
            {lista.map((c) => (
              <button key={c.slug} type="button" role="radio" aria-checked={c.slug === valor} tabIndex={c.slug === valor ? 0 : -1} onClick={() => tocar(c)} data-cliente={c.slug}>
                <SeloCliente c={c} /><span>{c.nome}</span>{!c.logo && <small>sem logo</small>}{c.slug === valor && <Icone nome="certo" />}
              </button>
            ))}
          </div>
          <div className="lp-clientes"><button type="button" style={{ borderTop: '1px solid var(--linha)' }} onClick={() => setNovo('')} data-teste="cliente-novo"><i className="lp-selo-cliente" aria-hidden="true"><Icone nome="mais" /></i><span>Cliente novo</span></button></div>
        </>
      )}
    </Folha>
  );
}
