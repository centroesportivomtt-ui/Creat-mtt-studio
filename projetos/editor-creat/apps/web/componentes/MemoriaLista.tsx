'use client';
// Regras, conferências e palavras do Caderno (redesenho, seção 5.6). Uma lista sem caixa: o texto em 17 com 2 linhas
// (tocar abre ali mesmo), a origem em linguagem natural ("do Kal em 3 lojas · 28/11") e o menu "…" com Apagar, que pede
// confirmação dentro do próprio menu. O que é fixo da casa vem do código e não tem menu: voltaria no próximo deploy.
// Duplicatas idênticas aparecem uma vez, com "2×" (só na tela; o arquivo do motor não muda). Apagar não refaz filme.
import { CircleAlert, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import MenuMais from '@/componentes/MenuMais';
import * as A from '@/lib/acoes';
import { semVersao } from '@/lib/versao';

export type ItemMemoria = A.ItemCaderno & { id: string; texto: string; detalhe?: string; para?: string };
type Props = {
  tipo: A.TipoMemoria; titulo: string; num?: string; idSecao: string; itens: ItemMemoria[];
  aviso?: string; irmas?: string[];          // regras: ids das conferências que nasceram junto (mesmo hash)
  vazio?: string; teste: string;
};
const APAGADA: Record<A.TipoMemoria, string> = { regra: 'Regra apagada.', checagem: 'Conferência apagada.', vocabulario: 'Palavra apagada.' };
const NOME: Record<A.TipoMemoria, string> = { regra: 'esta regra', checagem: 'esta conferência', vocabulario: 'esta palavra' };
const PAGINA = 8;   // a especificação pedia 15; com 8 a lista recolhida cabe perto de 1,5 tela no celular

/** texto do motor limpo para a tela: vírgula dupla, ponto duplo e espaço duplo saem */
export const limparTexto = (t: string) => t.replace(/\s*,\s*,+/g, ',').replace(/\.{2}(?!\.)/g, '.').replace(/\s{2,}/g, ' ').trim();
const chaveIgual = (t: string) => limparTexto(t).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const dataCurta = (iso?: string) => { const m = /^\d{4}-(\d{2})-(\d{2})/.exec(iso ?? ''); return m ? `${m[2]}/${m[1]}` : ''; };

function origem(x: ItemMemoria): string {
  if (!x.apagavel) return ['da casa', x.detalhe].filter(Boolean).join(' · ');
  const d = x.de_onde;
  const de = d?.nome ? `do ${d.nome}` : d ? 'de um projeto antigo' : 'de um ajuste seu';
  return [de, dataCurta(d?.data), x.detalhe].filter(Boolean).join(' · ');
}

export default function MemoriaLista({ tipo, titulo, idSecao, itens: inicial, aviso, irmas = [], vazio, teste }: Props) {
  const [itens, setItens] = useState(inicial);
  const [aberto, setAberto] = useState<string | null>(null);      // item com o texto inteiro à vista
  const [todos, setTodos] = useState(false);
  const [erros, setErros] = useState<Record<string, string>>({});
  const [feito, setFeito] = useState('');
  const trava = useRef(false);
  const relogio = useRef<number | null>(null);
  useEffect(() => () => { if (relogio.current) window.clearTimeout(relogio.current); }, []);

  async function apagar(it: ItemMemoria) {
    if (trava.current) return;
    trava.current = true;
    setErros((e) => { const n = { ...e }; delete n[it.id]; return n; });
    try {
      const r = await A.apagarMemoria(tipo, it.id);
      if (r.ok) {
        setItens((l) => l.filter((x) => x.id !== it.id));
        setFeito(APAGADA[tipo]);
        if (relogio.current) window.clearTimeout(relogio.current);
        relogio.current = window.setTimeout(() => setFeito(''), 6000);
        return;
      }
      if (r.status === 401) { window.location.assign('/entrar?volta=%2Fcaderno'); return; }
      setErros((e) => ({ ...e, [it.id]: r.erro }));
    } finally { trava.current = false; }
  }

  // as do dono primeiro (a ordem que a página mandou); iguais viram uma linha com "N×"
  const grupos: { item: ItemMemoria; vezes: number }[] = [];
  const visto = new Map<string, { item: ItemMemoria; vezes: number }>();
  for (const x of itens) {
    const k = `${chaveIgual(x.texto)}→${chaveIgual(x.para ?? '')}`;
    const g = visto.get(k);
    if (g) { g.vezes += 1; if (!g.item.apagavel && x.apagavel) g.item = x; continue; }
    const novo = { item: x, vezes: 1 };
    visto.set(k, novo);
    grupos.push(novo);
  }
  const naTela = todos ? grupos : grupos.slice(0, PAGINA);
  const doDono = itens.filter((x) => x.apagavel).length;

  return (
    <section aria-labelledby={idSecao} data-teste={teste}>
      <h2 className="so-leitor" id={idSecao}>{titulo} ({itens.length})</h2>
      {aviso && doDono > 0 && <p className="pg-nota">{aviso.replace('{n}', String(doDono))}</p>}
      <p className="pg-ok pg-feito" role="status" data-teste="memoria-feito">{feito}</p>
      {itens.length === 0 && vazio && <p className="pg-nota">{vazio}</p>}
      <ul className="lista">
        {naTela.map(({ item: x, vezes }) => {
          const abre = aberto === x.id;
          const irma = tipo === 'regra' && irmas.includes(x.id.replace(/^r_dono_/, 'c_dono_'));
          return (
            <li key={x.id} className="pg-regra" data-teste="memoria-item" data-id={x.id} data-apagavel={x.apagavel ? 'sim' : 'nao'} data-aberta={abre || undefined}>
              <button type="button" className="pg-regra__corpo" aria-expanded={abre} onClick={() => setAberto(abre ? null : x.id)}>
                {tipo === 'vocabulario'
                  ? <span className="pg-regra__texto pg-regra__voc"><s>{x.texto}</s> → <b>{x.para}</b></span>
                  : <span className="pg-regra__texto">{limparTexto(x.texto)}</span>}
                <span className="pg-regra__origem">
                  <small>{origem(x)}</small>
                  {vezes > 1 && <span className="pg-regra__vezes" title={`Aparece ${vezes} vezes no caderno`}>{vezes}×</span>}
                </span>
              </button>
              {x.apagavel ? (
                <MenuMais rotulo={`Ações: ${limparTexto(x.texto).slice(0, 40)}`} teste="memoria-menu" itens={[{
                  rotulo: 'Apagar', icone: <Trash2 />, destrutivo: true, teste: 'memoria-apagar',
                  confirmar: [semVersao(x.ao_apagar) || `Apagar ${NOME[tipo]}? Não dá para desfazer.`, irma ? 'A conferência que nasceu junto continua.' : ''].filter(Boolean).join(' '),
                  aoTocar: () => void apagar(x),
                }]} />
              ) : <span />}
              {erros[x.id] && (
                <p className="cartela cartela--pequena" role="alert" data-teste="memoria-erro"><CircleAlert aria-hidden="true" />{erros[x.id]}</p>
              )}
            </li>
          );
        })}
      </ul>
      {grupos.length > PAGINA && !todos && (
        <button type="button" className="pg-mais" onClick={() => setTodos(true)}>Ver mais ({grupos.length - PAGINA})</button>
      )}
    </section>
  );
}
