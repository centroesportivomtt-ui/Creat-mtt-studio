'use client';
// Caderno (redesenho, seção 5.6): os chips só filtram (Regras · Conferências · Palavras · Modos · Cor · Estudos). Todos os
// painéis ficam na página e só o escolhido aparece; o endereço com #regras, #conferencias, #palavras, #modos, #cor ou
// #estudos já abre o painel certo.
import { ChevronRight } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import MemoriaLista, { type ItemMemoria } from '@/componentes/MemoriaLista';
import Referencias from '@/componentes/Referencias';

export type Modo = { id: string; nome: string; descricao: string; sem_transicoes?: string[] };
export type Look = { id: string; nome: string; desc: string };
type Painel = 'regras' | 'conferencias' | 'palavras' | 'modos' | 'cor' | 'estudos';
const NOME_FX: Record<string, string> = { whip: 'chicote', aba71: 'Aba 71', impacto: 'impacto', flash: 'flash', mascara: 'máscara' };

type Props = { regras: ItemMemoria[]; checagens: ItemMemoria[]; palavras: ItemMemoria[]; modos: Modo[]; looks: Look[]; irmas: string[] };

export default function CadernoPaineis({ regras, checagens, palavras, modos, looks, irmas }: Props) {
  const [ver, setVer] = useState<Painel>('regras');
  const paineis: { id: Painel; rotulo: string; n?: number }[] = [
    { id: 'regras', rotulo: 'Regras', n: regras.length },
    { id: 'conferencias', rotulo: 'Conferências', n: checagens.length },
    ...(palavras.length ? [{ id: 'palavras' as const, rotulo: 'Palavras', n: palavras.length }] : []),
    { id: 'modos', rotulo: 'Modos', n: modos.length },
    ...(looks.length ? [{ id: 'cor' as const, rotulo: 'Cor', n: looks.length }] : []),
    { id: 'estudos', rotulo: 'Estudos' },
  ];
  useEffect(() => {
    const pelaHash = () => {
      const h = window.location.hash.slice(1);
      const alvo = h === 'c-refs' ? 'estudos' : h;
      if (paineis.some((p) => p.id === alvo)) setVer(alvo as Painel);
    };
    pelaHash();
    window.addEventListener('hashchange', pelaHash);
    return () => window.removeEventListener('hashchange', pelaHash);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // o chip escolhido sempre à vista na fileira (no celular ela rola de lado)
  useEffect(() => {
    document.querySelector(`[data-teste=filtro-${ver}]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [ver]);
  const escolher = (p: Painel) => {
    setVer(p);
    try { history.replaceState(null, '', `#${p}`); } catch { /* sem histórico */ }
  };
  return (
    <>
      <div className="segmentos pg-segmentos" role="group" aria-label="Mostrar no caderno">
        {paineis.map((p) => (
          <button key={p.id} type="button" className="pg-alvo" aria-pressed={ver === p.id} onClick={() => escolher(p.id)} data-teste={`filtro-${p.id}`}>
            <span className="chip">{p.rotulo}</span>
          </button>
        ))}
      </div>

      <div className="pg-painel" hidden={ver !== 'regras'}>
        <MemoriaLista tipo="regra" titulo="Regras" idSecao="c-regras" teste="caderno-regras" itens={regras}
          aviso="{n} nasceram dos seus ajustes." irmas={irmas} vazio="Nenhuma regra ainda." />
      </div>
      <div className="pg-painel" hidden={ver !== 'conferencias'}>
        <MemoriaLista tipo="checagem" titulo="O que a Lupa confere antes de entregar" idSecao="c-checa" teste="caderno-checagens" itens={checagens} />
      </div>
      {palavras.length > 0 && (
        <div className="pg-painel" hidden={ver !== 'palavras'}>
          <MemoriaLista tipo="vocabulario" titulo="Palavras que a transcrição erra" idSecao="c-voc" teste="caderno-vocabulario" itens={palavras} />
        </div>
      )}
      <section className="pg-painel" hidden={ver !== 'modos'} aria-labelledby="c-modos">
        <h2 className="so-leitor" id="c-modos">Modos de edição</h2>
        <ul className="lista" data-teste="caderno-modos">
          {modos.map((m) => (
            <li key={m.id} className="linha">
              <span className="linha__texto">
                <span className="linha__titulo">{m.nome.replace(/^[^\p{L}\p{N}]+/u, '')}</span>
                <span className="linha__apoio">{m.descricao}{m.sem_transicoes?.length ? ` Não usa: ${m.sem_transicoes.map((t) => NOME_FX[t] ?? t).join(', ')}.` : ''}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>
      {looks.length > 0 && (
        <section className="pg-painel" hidden={ver !== 'cor'} aria-labelledby="c-cor">
          <h2 className="so-leitor" id="c-cor">Cor por ambiente</h2>
          <p className="pg-nota">Cada cena é medida (luz, branco e pele) e ganha o look do lugar onde foi gravada. A pele fica protegida.</p>
          <ul className="lista" data-teste="caderno-looks">
            {looks.map((l) => (
              <li key={l.id} className="linha">
                <span className="linha__texto"><span className="linha__titulo">{l.nome}</span><span className="linha__apoio">{l.desc}</span></span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="pg-painel" hidden={ver !== 'estudos'} aria-labelledby="c-refs">
        <h2 className="so-leitor" id="c-refs">Estudos de caso</h2>
        <Referencias />
      </section>

      <section className="pg-secao" aria-labelledby="c-tambem">
        <h2 className="pg-secao__titulo" id="c-tambem">Também no caderno</h2>
        <ul className="lista">
          {[['/clientes', 'Clientes e marcas'], ['/biblioteca', 'Trilhas e efeitos'], ['/sistema', 'Sistema e backup']].map(([href, rotulo]) => (
            <li key={href}>
              <Link className="linha" href={href}>
                <span className="linha__texto"><span className="linha__titulo">{rotulo}</span></span>
                <span />
                <ChevronRight className="linha__seta" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
