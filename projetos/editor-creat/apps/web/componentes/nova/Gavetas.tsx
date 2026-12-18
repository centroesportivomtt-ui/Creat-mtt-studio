'use client';
// "Dentro da V2" (especificação 3.4): folha de 90% no celular, coluna fixa no computador. Cabeça de 48 com o fechar de 44,
// abas em grade de 4 colunas iguais (2 x 2 abaixo de 350 px), nenhuma rola de lado. Pedido · Ideia · Feito com · Versões.
// Tudo o que aparece vem do motor (qa.json, edl.json, juri, /editavel, /ferramentas, /acervo); onde o motor ainda não manda
// (notas dos diretores, ficha da linguagem, quadros), a gaveta mostra só o que existe, sem inventar.
import Link from 'next/link';
import { useEffect, useRef, type ReactNode } from 'react';
import { fraseDoJuri, type Criterio, type ItemPedido, type Juri, type Promessa } from '@/lib/contagem';
import { mss } from '@/lib/telaNova';
import { NOME_BLOCO } from '@/lib/vocabulario';
import { Circulo, Sinal, Tique, Tracejado, Vazio, Volta } from './Lapis';
import type { AbaGaveta, Bloco } from './Palco';

export type ItemFeito = { tipo: 'filtro' | 'textura' | 'legenda' | 'trilha'; nome: string; apoio: string };
export type UsoFerramenta = { funcao: string; nome: string; porque: string | null };
export type ArquivoEditavel = { qual: string; nome: string; url: string; bytes?: number };
export type LinhaVersao = { id: string; numero: string; selo: string; frases: string[]; atual: boolean };

export type Dentro = {
  numero: string;
  pedidoTexto: string | null;
  modo: string | null;
  criterios: Criterio[];
  promessas: Promessa[];
  itens: ItemPedido[];
  juri: Juri;
  linguagem: string | null;
  blocos: Bloco[];
  novidade: string | null;
  feito: ItemFeito[];
  usos: UsoFerramenta[] | null;
  editavel: { pronto: boolean; arquivos: ArquivoEditavel[]; motivo?: string } | null;
  versoes: LinhaVersao[];
  /** o motor já numera sem buraco (`numero_mostrado`)? Sem ele, a tela mostra o número do motor e diz isso com outras palavras */
  semBuraco?: boolean;
  aoIrPara?: (t: number) => void;
  /** preenche a conversa (nunca envia): o caminho de hoje para o que ainda não tem botão */
  aoPedir?: (texto: string) => void;
};

const ABAS: { id: AbaGaveta; nome: string }[] = [
  { id: 'pedido', nome: 'Pedido' }, { id: 'ideia', nome: 'Ideia' }, { id: 'feito', nome: 'Feito com' }, { id: 'versoes', nome: 'Versões' },
];

export default function Gavetas({ aba, aoTrocar, aoFechar, modo, d }: {
  aba: AbaGaveta | null; aoTrocar: (a: AbaGaveta) => void; aoFechar: () => void; modo: 'folha' | 'coluna'; d: Dentro;
}) {
  const fechar = useRef<HTMLButtonElement>(null);
  const aberta = modo === 'coluna' || aba !== null;
  const atual = aba ?? 'pedido';
  useEffect(() => {
    if (modo !== 'folha' || !aba) return;
    const volta = document.activeElement as HTMLElement | null;
    fechar.current?.focus({ preventScroll: true });
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') aoFechar(); };
    window.addEventListener('keydown', esc);
    return () => { window.removeEventListener('keydown', esc); volta?.focus?.({ preventScroll: true }); };
  }, [modo, aba === null, aoFechar]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!aberta) return null;

  const corpo = (
    <>
      <div className="nv-gaveta__cabeca">
        <p className="nv-gaveta__titulo" id="nv-gaveta-titulo">DENTRO DA {d.numero}</p>
        {modo === 'folha' && <span className="nv-gaveta__alca" aria-hidden="true" />}
        {modo === 'folha' && (
          <button ref={fechar} type="button" className="nv-icone" onClick={aoFechar} aria-label="Fechar" data-teste="gaveta-fechar">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
          </button>
        )}
      </div>
      <div className="nv-abas" role="tablist" aria-label="Dentro da versão" onKeyDown={(e) => {
        // setas andam entre as abas (padrão de abas: só a aba ativa entra no Tab)
        const k = ABAS.findIndex((a) => a.id === atual);
        const novo = e.key === 'ArrowRight' ? (k + 1) % ABAS.length : e.key === 'ArrowLeft' ? (k + ABAS.length - 1) % ABAS.length
          : e.key === 'Home' ? 0 : e.key === 'End' ? ABAS.length - 1 : -1;
        if (novo < 0) return;
        e.preventDefault();
        aoTrocar(ABAS[novo].id);
        window.requestAnimationFrame(() => document.getElementById(`nv-aba-${ABAS[novo].id}`)?.focus());
      }}>
        {ABAS.map((a) => (
          <button key={a.id} type="button" role="tab" id={`nv-aba-${a.id}`} aria-selected={atual === a.id} aria-controls="nv-painel"
            tabIndex={atual === a.id ? 0 : -1} className="nv-aba" onClick={() => aoTrocar(a.id)} data-teste={`aba-${a.id}`}>{a.nome}</button>
        ))}
      </div>
      <div className="nv-gaveta__corpo" role="tabpanel" id="nv-painel" aria-labelledby={`nv-aba-${atual}`} tabIndex={0}>
        {atual === 'pedido' && <PainelPedido d={d} />}
        {atual === 'ideia' && <PainelIdeia d={d} />}
        {atual === 'feito' && <PainelFeito d={d} />}
        {atual === 'versoes' && <PainelVersoes d={d} />}
      </div>
    </>
  );

  if (modo === 'coluna') return <aside className="nv-gaveta nv-gaveta--coluna" aria-labelledby="nv-gaveta-titulo">{corpo}</aside>;
  return (
    <div className="nv-folha-raiz">
      <div className="nv-veu" onClick={aoFechar} aria-hidden="true" />
      <section className="nv-gaveta nv-gaveta--folha" role="dialog" aria-modal="true" aria-labelledby="nv-gaveta-titulo" data-teste="gaveta-nova">
        {corpo}
      </section>
    </div>
  );
}

function Secao({ titulo, apoio, children }: { titulo: string; apoio?: ReactNode; children: ReactNode }) {
  return (
    <section className="nv-secao">
      <h3 className="nv-secao__titulo">{titulo}</h3>
      {apoio && <p className="nv-apoio">{apoio}</p>}
      {children}
    </section>
  );
}

const ITEM: Record<ItemPedido['estado'], { selo?: string; icone: ReactNode; frase: (t: string) => string }> = {
  atendido: { icone: <span className="nv-sinal" data-estado="ok"><Tique /></span>, frase: () => 'Feito e conferido no filme pronto.' },
  nao_conferivel: { selo: 'FEITO, SEM RÉGUA', icone: <span className="nv-sinal" data-estado="nao_medido"><Tracejado /></span>, frase: () => 'Fiz, mas não tenho régua para conferir: a versão anterior não tinha com o que comparar.' },
  avisado: { selo: 'AVISEI ANTES', icone: <span className="nv-sinal" data-estado="nao_medido"><Vazio /></span>, frase: () => 'Avisei antes de montar que este item não dava para fazer com o material.' },
  desfeito: { selo: 'VOLTOU AO QUE ERA', icone: <span className="nv-sinal" data-estado="ressalva"><Volta /></span>, frase: () => 'Estava feito na versão anterior, mas voltou nesta. Se não foi você quem pediu, peça de novo na conversa.' },
  nao_atendido: { icone: null, frase: () => '' },
};

function PainelPedido({ d }: { d: Dentro }) {
  const itens = d.itens.filter((i) => i.estado !== 'nao_atendido');
  return (
    <>
      <h2 className="nv-painel__titulo">Seu pedido, item a item</h2>
      {d.pedidoTexto && <p className="nv-apoio nv-citacao">«{d.pedidoTexto}»</p>}
      {itens.length > 0 ? (
        <ul className="nv-lista">
          {itens.map((i, k) => {
            const e = ITEM[i.estado];
            return (
              <li key={k} className="nv-linha" data-estado-item={i.estado}>
                {e.icone}
                <div>
                  <p className="nv-linha__titulo">{i.texto}</p>
                  {e.selo && <p className="nv-selo-mono">{e.selo}</p>}
                  <p className="nv-apoio">{e.frase(i.texto)}</p>
                </div>
              </li>
            );
          })}
        </ul>
      ) : <p className="nv-apoio">Esta versão não tem itens do pedido conferidos um a um.</p>}

      <Secao titulo="O QUE A CONTAGEM CONFERIU" apoio="Medido no filme pronto, depois de montar.">
        <ul className="nv-lista">
          {d.criterios.map((c) => (
            <li key={c.id} className="nv-linha" data-estado={c.estado}>
              <Sinal estado={c.estado} />
              <div>
                <p className="nv-linha__titulo">{c.nome}</p>
                <p className="nv-apoio" data-tom={c.estado === 'ressalva' ? 'vez' : undefined}>{c.medida}</p>
                {c.id === 'verdade' && (
                  <ul className="nv-promessas nv-promessas--compacta">
                    {d.promessas.map((p) => (
                      <li key={p.id}><Sinal estado={p.estado} tamanho={18} /><span>{p.nome}</span></li>
                    ))}
                  </ul>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Secao>

      <Secao titulo={d.juri.contra ? `FICOU MELHOR QUE A ${d.juri.contra}?` : 'FICOU MELHOR QUE A ANTERIOR?'}>
        <JuriTexto d={d} />
      </Secao>
    </>
  );
}

function JuriTexto({ d }: { d: Dentro }) {
  const j = d.juri;
  return (
    <>
      <p className="nv-corpo">{j.caso === 'primeira'
        ? 'É a primeira versão. Da próxima em diante, comparo cada versão nova com a anterior sem saber qual é qual.'
        : fraseDoJuri(j, d.numero)}</p>
      {j.caso !== 'primeira' && j.caso !== 'sem' && j.fora.length > 0 && (
        <p className="nv-apoio">Comparei {Math.max(0, 5 - j.fora.length)} pontos de 5. Ficam de fora: {j.fora.join(', ')}. A anterior é de antes dessas conferências.</p>
      )}
      {j.caso === 'perdeu' && (
        <p className="nv-caixa-til"><span className="nv-sinal" data-estado="ressalva" aria-hidden="true">~</span>
          Mostro a {d.numero} porque ela passou em todas as conferências e faz o que você pediu. {j.contra ? `A ${j.contra}` : 'A anterior'} continua aqui, se você preferir.</p>
      )}
    </>
  );
}

function PainelIdeia({ d }: { d: Dentro }) {
  return (
    <>
      <h2 className="nv-painel__titulo">A ideia deste filme</h2>
      {d.linguagem ? (
        <div className="nv-ponta">
          <p className="nv-selo-mono">LINGUAGEM DO FILME</p>
          <p className="nv-ponta__nome">{d.linguagem}</p>
        </div>
      ) : <p className="nv-apoio">A linguagem desta versão não veio gravada na montagem.</p>}
      {d.modo && <p className="nv-apoio">Modo do pedido: <b>{d.modo}</b>.</p>}
      {d.blocos.length > 0 && (
        <Secao titulo="O FILME EM BLOCOS" apoio="Toque num bloco para ver o filme naquele ponto.">
          <ol className="nv-blocos">
            {d.blocos.map((b) => (
              <li key={b.id}>
                <button type="button" className="nv-bloco" onClick={() => d.aoIrPara?.(b.t0)}>
                  <span className="nv-mono">{mss(b.t0)}</span>
                  <span className="nv-bloco__nome">{(b.funcao && NOME_BLOCO[b.funcao]) ?? 'Trecho'}</span>
                </button>
              </li>
            ))}
          </ol>
        </Secao>
      )}
      {d.novidade && <Secao titulo="NÃO REPETI DOS ÚLTIMOS FILMES"><p className="nv-corpo">{d.novidade}</p></Secao>}
    </>
  );
}

const ICONE_FEITO: Record<ItemFeito['tipo'], ReactNode> = {
  filtro: <span className="nv-mini nv-mini--filtro" aria-hidden="true"><i /></span>,
  textura: <span className="nv-mini nv-mini--textura" aria-hidden="true" />,
  legenda: <span className="nv-mini nv-mini--legenda" aria-hidden="true">Aa</span>,
  trilha: <span className="nv-mini nv-mini--trilha" aria-hidden="true">
    <svg viewBox="0 0 24 24" width="22" height="22"><path d="M9 17.5V6l10-2v11.5" fill="none" stroke="currentColor" strokeWidth="1.8" /><circle cx="7" cy="17.5" r="2.2" fill="currentColor" /><circle cx="17" cy="15.5" r="2.2" fill="currentColor" /></svg>
  </span>,
};
const PARA: Record<string, string> = { premiere: 'Premiere Pro', fcpxml: 'DaVinci Resolve e Final Cut' };

function PainelFeito({ d }: { d: Dentro }) {
  const arquivos = (d.editavel?.arquivos ?? []).filter((a) => PARA[a.qual]);
  const pedido = 'Manda o projeto editável desta versão para a pasta 7 do meu Dropbox.';
  return (
    <>
      <h2 className="nv-painel__titulo">Feito com</h2>
      {d.feito.length > 0 ? (
        <ul className="nv-lista">
          {d.feito.map((f, k) => (
            <li key={k} className="nv-linha nv-linha--mini">{ICONE_FEITO[f.tipo]}<div><p className="nv-linha__titulo">{f.nome}</p><p className="nv-apoio">{f.apoio}</p></div></li>
          ))}
        </ul>
      ) : <p className="nv-apoio">A montagem desta versão não registrou recursos do acervo.</p>}
      <p><Link className="nv-link" href="/acervo">Ver o acervo inteiro ›</Link></p>

      <Secao titulo="QUEM FEZ CADA PARTE">
        {d.usos === null ? <p className="nv-apoio">Lendo…</p> : d.usos.length ? (
          <ul className="nv-lista">
            {d.usos.map((u, k) => (
              <li key={k} className="nv-linha nv-linha--sem-icone"><div>
                <p className="nv-linha__titulo">{u.funcao}: {u.nome}</p>
                {u.porque && <p className="nv-apoio">{u.porque}</p>}
              </div></li>
            ))}
          </ul>
        ) : <p className="nv-apoio">Nenhuma ferramenta paga ou de fora entrou nesta versão. Tudo foi feito no nosso servidor.</p>}
        <p><Link className="nv-link" href="/ferramentas">Ver todas as ferramentas ›</Link></p>
      </Secao>

      {/* A tela não baixa nada no aparelho (regra da casa): o caminho certo é o motor mandar para a pasta 7 do Dropbox
          (rota POST .../exportar, que ainda não existe). Até lá, as linhas só informam e o pedido vai pela conversa. */}
      <Secao titulo="LEVAR PARA O SEU PROGRAMA" apoio="A montagem inteira, editável, para mexer no seu computador.">
        {!d.editavel ? <p className="nv-apoio">Lendo…</p> : !d.editavel.pronto || !arquivos.length ? (
          <p className="nv-apoio">{d.editavel.motivo ?? 'A montagem editável sai quando a versão passa na conferência.'}</p>
        ) : (
          <>
            <ul className="nv-lista">
              {arquivos.map((a) => (
                <li key={a.qual} className="nv-linha nv-linha--sem-icone" data-teste={`editavel-${a.qual}`}>
                  <div><p className="nv-linha__titulo">{PARA[a.qual]}</p><p className="nv-apoio">Abre a montagem como está.</p></div>
                </li>
              ))}
            </ul>
            <p className="nv-apoio">A legenda em texto e um leia-me vão junto. As gravações são as suas, pelos mesmos nomes.</p>
            <p className="nv-apoio">O botão que manda tudo para a pasta «7 - Projeto editável» do seu Dropbox ainda não chegou a esta tela. Por enquanto, peça na conversa.</p>
            {d.aoPedir && (
              <button type="button" className="nv-botao nv-botao--sec nv-botao--largo" onClick={() => d.aoPedir?.(pedido)} data-teste="editavel-pedir">
                <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M3.5 7.5h6l2 2h9v9a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 3.5 18.5z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" /></svg>
                Pedir na conversa
              </button>
            )}
          </>
        )}
      </Secao>
    </>
  );
}

function PainelVersoes({ d }: { d: Dentro }) {
  // 18/12 (dono: "esse histórico era para ser retirado"): na gaveta fica só a versão de agora; as antigas ficam guardadas,
  // fechadas, num toque (nada é apagado)
  const linha = (v: Dentro['versoes'][number]) => (
    <li key={v.id} className="nv-linha nv-linha--versao" data-atual={v.atual ? 'sim' : undefined}>
      <span className="nv-versao__n">{v.numero}{v.atual && <Circulo className="nv-versao__circulo" />}</span>
      <div>
        <p className="nv-selo-mono">{v.selo}</p>
        {v.frases.map((f, k) => <p key={k} className="nv-apoio">{f}</p>)}
      </div>
    </li>
  );
  const atual = d.versoes.filter((v) => v.atual);
  const agora = atual.length ? atual : d.versoes.slice(0, 1);
  const antigas = d.versoes.filter((v) => !agora.includes(v));
  return (
    <>
      <h2 className="nv-painel__titulo">Versões</h2>
      <JuriTexto d={d} />
      <Secao titulo="AGORA">
        <ul className="nv-lista">{agora.map(linha)}</ul>
      </Secao>
      {antigas.length > 0 && (
        <details className="nv-antigas">
          <summary className="nv-selo-mono">VERSÕES ANTIGAS ({antigas.length})</summary>
          <ul className="nv-lista">{antigas.map(linha)}</ul>
        </details>
      )}
      <p className="nv-apoio">{d.semBuraco ? 'Só ganha número a versão que passou em tudo. Tentativa que não passou não aparece.'
        : 'Aqui aparece só a versão que passou em tudo. Tentativa que não passou fica de fora, por isso a contagem pode pular números.'}</p>
    </>
  );
}
