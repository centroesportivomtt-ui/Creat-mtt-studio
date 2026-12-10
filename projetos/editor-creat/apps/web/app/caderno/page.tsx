import '../paginas.css';
import { OctagonPause } from 'lucide-react';
import { motorJson } from '@/lib/motor';
import { type ItemMemoria } from '@/componentes/MemoriaLista';
import CadernoPaineis, { type Look, type Modo } from '@/componentes/paginas/CadernoPaineis';
import type { ItemCaderno } from '@/lib/acoes';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Caderno' };

type Regra = ItemCaderno & { id: string; texto: string; origem?: string; data?: string; tipos?: string[] | null };
type Checagem = ItemCaderno & { id: string; descricao: string; origem?: string; gravidade?: string };
type Palavra = ItemCaderno & { de: string; para: string };
type Memoria = { regras: Regra[]; checagens: Checagem[]; vocabulario: Palavra[]; modos?: Modo[]; looks?: Look[] };

const SEMANA = 7 * 86_400_000;
const nova = (iso?: string) => { const t = iso ? Date.parse(iso) : NaN; return Number.isFinite(t) && Date.now() - t < SEMANA; };

// Caderno (redesenho, seção 5.6): o que a equipe segue ao montar um filme. A resposta numa linha em cima, os chips
// filtram, e as outras telas da casa ficam em "Também no caderno", no fim.
export default async function Caderno() {
  const r = await motorJson<Memoria>('/v1/memoria');
  if (!r.ok) {
    return (
      <main className="pagina">
        <div className="pg-cabeca"><h1 className="pg-titulo">Caderno</h1></div>
        <div className="cartela" role="alert">
          <OctagonPause aria-hidden="true" />
          <p className="cartela__frase">Não deu para abrir o caderno agora.</p>
          <p className="cartela__apoio">{r.erro}.</p>
        </div>
      </main>
    );
  }
  const { regras, checagens, vocabulario, modos = [], looks = [] } = r.dados;
  // do dono primeiro (as que dá para apagar), depois as da casa
  const dono = (x: { apagavel?: boolean; id?: string }) => x.apagavel ?? Boolean(x.id?.startsWith('r_dono_'));
  const listaRegras: ItemMemoria[] = [...regras.filter(dono), ...regras.filter((x) => !dono(x))].map((x) => ({
    ...x, apagavel: dono(x), detalhe: x.tipos && x.tipos.length ? `vale para ${x.tipos.join(', ')}` : undefined,
  }));
  const gravidade = (g?: string) => (g === 'bloqueia' ? 'segura a entrega' : g === 'observacao' ? 'em observação: só avisa' : 'avisa');
  const listaChecagens: ItemMemoria[] = checagens.map((c) => ({
    ...c, texto: c.descricao, apagavel: Boolean(c.apagavel), detalhe: gravidade(c.gravidade),
  }));
  const listaPalavras: ItemMemoria[] = vocabulario.map((v) => ({ ...v, id: v.id ?? `v-${v.de}`, texto: v.de, para: v.para, apagavel: Boolean(v.apagavel && v.id) }));
  const novas = [...regras, ...checagens].filter((x) => nova(x.de_onde?.data ?? (x as Regra).data)).length;
  return (
    <main className="pagina">
      <div className="pg-cabeca"><h1 className="pg-titulo">Caderno</h1></div>
      <div className="resumo pg-resumo" data-teste="caderno-resumo">
        <p className="resumo__frase">{regras.length} {regras.length === 1 ? 'regra' : 'regras'} e {checagens.length} {checagens.length === 1 ? 'conferência' : 'conferências'} que a equipe segue</p>
        <p className="resumo__apoio">{novas ? `${novas} ${novas === 1 ? 'nova' : 'novas'} esta semana.` : 'Nenhuma nova esta semana.'} Pedido de ajuste que vale como regra entra aqui.</p>
      </div>
      <CadernoPaineis regras={listaRegras} checagens={listaChecagens} palavras={listaPalavras} modos={modos} looks={looks}
        irmas={checagens.map((c) => c.id)} />
    </main>
  );
}
