'use client';
// FILMES: o que espera por ele vem primeiro, grande; depois o que está andando; no fim, os aprovados. Cada capa é o filme de verdade:
// a capa pronta, ou o primeiro quadro do que ele mandou, ou só o nome quando ainda não há imagem.
import Link, { useLinkStatus } from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { CartaoDados } from '@/componentes/ListaProjetos';
import { guardarEscolhidos } from '@/lib/arquivosEscolhidos';
import { depoisDeFechar } from '@/lib/camada';
import { nomeDoFilme } from '@/lib/pedidoLapis';
import { contarMudancas } from '@/lib/rascunhoMudar';
import { estadoDaTela, type Tela } from '@/lib/telaNova';
import { diaCurto, horaCurta, midia, plural, useNoAparelho } from '@/lib/textoLapis';
import type { ProjetoLapisDados } from '@/lib/useProjetoVivo';
import Ajustes from './Ajustes';
import Cartaz from './Cartaz';
import Casca, { avisa } from './Casca';
import Folha from './Folha';
import Icone from './Icone';
import Logo from './Logo';
import { Escolher } from './pedir/Videos';
import './pedir.css';

const ETAPAS = 4;
const APROVADOS_NA_TELA = 9;
type Grupo = 'comvoce' | 'andando' | 'aprovado' | 'pronto';
type Capa = { id: string; nome: string; grupo: Grupo; estado: string; mudancas: number; foto: string | null; toca: boolean; anda: number | null; quando: number; sinal: Tela | 'pronto' };

const COM_VOCE: Partial<Record<Tela, string>> = { pronta: 'Pronto para ver', precisa: 'Precisa de você', parou: 'Parou', recebendo: 'Falta terminar o pedido' };
const ANDANDO: Tela[] = ['trabalhando', 'conferindo', 'esperando'];

function lerCartao(c: CartaoDados, agora: number, aqui: boolean): Capa {
  const p = c.projeto as unknown as ProjetoLapisDados | undefined;
  const base = { ...(p ?? c.resumo), espera: c.resumo.espera ?? null, serie: c.resumo.serie ?? p?.serie ?? null, aprovado: c.resumo.aprovado ?? null };
  const et = estadoDaTela(base as never, c.eventos ?? [], agora);
  // entregue sem o detalhe (lista muito longa, projeto lento): vale o que o resumo diz; sem ele, só «Pronto», sem cobrar nada
  const tela: Tela | 'pronto' = et.tela === 'recebendo' && c.resumo.estado === 'entregue' ? (c.resumo.aprovado === true ? 'aprovado' : c.resumo.aprovado === false ? 'pronta' : 'pronto') : et.tela;
  const v = et.versao?.id ?? null;
  const andando = (ANDANDO as string[]).includes(tela);
  const mudancas = aqui && v && !andando ? contarMudancas(c.resumo.id, v) : 0;
  const aprovadoEm = v ? p?.dados?.aprovadas?.[v]?.em : undefined;
  const sai = p?.previsao?.pronto_em;
  const quadro = p?.arquivos?.find((a) => a.quadros?.length)?.quadros?.[0];
  return {
    id: c.resumo.id, nome: nomeDoFilme(p ?? (c.resumo as CartaoDados['resumo'] & { titulo?: string | null })), sinal: tela, mudancas,
    grupo: mudancas || tela in COM_VOCE ? 'comvoce' : andando ? 'andando' : tela === 'pronto' ? 'pronto' : 'aprovado',
    estado: COM_VOCE[tela as Tela] ?? (tela === 'pronto' ? 'Pronto' : tela === 'esperando' ? 'Esperando a vez'
      : andando ? (aqui && sai && Date.parse(sai) > agora ? `Sai às ${horaCurta(sai)}` : 'Editando') : aqui && aprovadoEm ? diaCurto(aprovadoEm) : 'Aprovado'),
    foto: c.capa ?? (quadro ? midia(quadro) : null), toca: Boolean(c.capa) && !andando && tela !== 'parou' && tela !== 'precisa',
    anda: tela === 'trabalhando' || tela === 'conferindo' ? Math.min(1, ((tela === 'conferindo' ? ETAPAS - 1 : Math.max(0, et.unico.etapa - 1)) + (et.unico.fracao ?? 0)) / ETAPAS) : null,
    quando: Date.parse(c.resumo.atualizado) || 0,
  };
}

/** O servidor demorou a abrir: a capa tocada responde na hora (o CSS espera um instante, para não piscar quando é rápido). */
function Abrindo() {
  return useLinkStatus().pending ? <span className="lp-capa__abrindo" role="status">Abrindo…</span> : null;
}

function CapaFilme({ c, grande }: { c: Capa; grande?: boolean }) {
  const selo = c.mudancas ? plural(c.mudancas, 'mudança', 'mudanças') : null;
  return (
    <Link className={`lp-capa${grande ? ' lp-capa--grande' : ''}`} href={`/projetos/${c.id}`} prefetch={false} data-andando={c.grupo === 'andando' || undefined} data-filme={c.id} data-grupo={c.grupo}>
      <span className="lp-capa__foto">
        {c.foto && <img src={c.foto} alt="" loading={grande ? 'eager' : 'lazy'} decoding="async" />}
        <span className="lp-capa__nome">{c.nome}</span>
        {c.anda !== null && <i className="lp-capa__barra" style={{ ['--p' as string]: `${Math.max(3, c.anda * 100)}%` }} />}
        {selo ? <span className="lp-capa__marca" data-lapis>{selo}<span className={grande ? '' : 'so-leitor'}> para refazer</span></span>
          : grande && !c.toca ? <span className="lp-capa__marca">{c.estado}</span> : null}
        {grande && c.toca && <span className="lp-capa__toca"><Icone nome="play" /></span>}
        <Abrindo />
      </span>
      {grande ? (c.toca && <span className="so-leitor">. {c.estado}</span>) : <span className="lp-capa__estado">{c.estado}</span>}
    </Link>
  );
}
const Tres = ({ titulo, l }: { titulo: string; l: Capa[] }) => (l.length ? <><h2>{titulo}</h2><div className="lp-tres">{l.map((c) => <CapaFilme key={c.id} c={c} />)}</div></> : null);

/** A casa limpa: sem filme nenhum, a tela diz o que ela faz e os três passos, no tamanho de um cartaz. */
function Vazia() {
  return (
    <div className="lp-vazia" data-teste="casa-limpa">
      <Cartaz />
      <ol>
        <li><b>Escolha os vídeos</b><span>Do celular, um ou vários.</span></li>
        <li><b>Fale como quer o filme</b><span>Do seu jeito, por voz ou escrito.</span></li>
        <li><b>Assista e aprove</b><span>Quer mudar algo? É só pedir.</span></li>
      </ol>
    </div>
  );
}

// a leitura mais nova do servidor que esta aba já mostrou. O voltar do celular traz uma lista guardada, com os filmes como estavam:
// ela é igual ou mais velha que essa
let jaMostrada = 0;

export default function Filmes({ cartoes, erro, usuario, lidoEm, guardados = false }: { /** a gaveta dos que saíram da lista */ guardados?: boolean; cartoes: CartaoDados[]; erro?: string; usuario?: string; /** a hora do servidor nesta leitura */ lidoEm: number }) {
  const router = useRouter();
  useEffect(() => {
    if (lidoEm <= jaMostrada && navigator.onLine) router.refresh();      // sem internet, quem relê é o AtualizaLista quando ela volta
    jaMostrada = Math.max(jaMostrada, lidoEm);
  }, [lidoEm, router]);
  const aqui = useNoAparelho();
  const [ajustes, setAjustes] = useState(false);
  const [origem, setOrigem] = useState(false);
  // servidor fora do ar ou cópia de segurança com falha: o botão de Ajustes ganha um ponto, e a linha Sistema diz
  const [alerta, setAlerta] = useState(false);
  useEffect(() => {
    let vivo = true;
    void fetch('/api/saude', { cache: 'no-store' }).then(async (r) => {
      const c = (await r.json().catch(() => null)) as { motor?: string; backup?: { estado?: string } } | null;
      if (vivo && c) setAlerta(c.motor !== 'ok' || c.backup?.estado === 'falha');
    }, () => {});
    return () => { vivo = false; };
  }, []);
  const [todos, setTodos] = useState(false);
  const l = useMemo(() => {
    // o servidor não sabe a hora do celular: o primeiro desenho usa o relógio dos próprios filmes, igual nos dois lados
    const agora = aqui ? Date.now() : Math.max(0, ...cartoes.map((c) => Date.parse(c.resumo.atualizado) || 0));
    const vez: Grupo[] = ['comvoce', 'andando', 'pronto', 'aprovado'];
    return cartoes.map((c) => lerCartao(c, agora, aqui)).sort((a, b) => vez.indexOf(a.grupo) - vez.indexOf(b.grupo) || b.quando - a.quando);
  }, [cartoes, aqui]);

  // ficou pronto com esta tela aberta: a faixa avisa
  const antes = useRef<Map<string, string>>(new Map());
  useEffect(() => {
    for (const c of l) if (c.sinal === 'pronta' && (ANDANDO as string[]).includes(antes.current.get(c.id) ?? '')) avisa(`«${c.nome}» ficou pronto`, 5000);
    antes.current = new Map(l.map((c) => [c.id, c.sinal]));
  }, [l]);

  const novo = (f: File[]) => { if (!f.length) { setOrigem(true); return; } guardarEscolhidos(f); setOrigem(false); depoisDeFechar(() => router.push('/projetos/novo')); };
  const n = l.filter((c) => c.grupo === 'comvoce').length;
  const resto = guardados ? [] : l.slice(3), do_ = (g: Grupo) => resto.filter((c) => c.grupo === g);
  const aprovados = do_('aprovado');
  return (
    <Casca tela="filmes">
      {guardados ? <div className="lp-topo"><Link className="lp-leve" href="/projetos" prefetch={false} data-teste="voltar-lista"><Icone nome="volta" />Filmes</Link></div>
        : <div className="lp-topo lp-topo--logo"><Logo /><button type="button" className="lp-quadrado" aria-label={alerta ? 'Ajustes: o sistema precisa de atenção' : 'Ajustes'} data-alerta={alerta || undefined} onClick={() => setAjustes(true)} data-teste="ajustes"><Icone nome="ajuste" /></button></div>}
      <div className="lp-rolo"><div className="lp-filmes">
        {!l.length && !erro && !guardados ? <Vazia /> : <h1>{erro ? 'Não consegui abrir os seus filmes. Tentando de novo.' : guardados ? (l.length ? 'Filmes guardados' : 'Nenhum filme guardado')
          : n === 1 ? 'Tem um filme esperando você' : n ? `Tem ${n} filmes esperando você` : 'Nada esperando você agora'}</h1>}
        {guardados && l.length > 0 && <div className="lp-tres">{l.map((c) => <CapaFilme key={c.id} c={c} />)}</div>}
        {!guardados && l.length > 0 && (
          <div className="lp-mural" data-poucos={l.length < 3 || undefined}>
            <CapaFilme c={l[0]} grande />
            {l.slice(1, 3).map((c) => <CapaFilme key={c.id} c={c} />)}
          </div>
        )}
        <Tres titulo="Também com você" l={do_('comvoce')} />
        <Tres titulo="Editando agora" l={do_('andando')} />
        <Tres titulo="Prontos" l={do_('pronto')} />
        <Tres titulo="Já aprovados" l={todos ? aprovados : aprovados.slice(0, APROVADOS_NA_TELA)} />
        {!todos && aprovados.length > APROVADOS_NA_TELA && <button type="button" className="lp-leve lp-mais" onClick={() => setTodos(true)}>Ver todos os {aprovados.length} aprovados</button>}
      </div></div>
      {!guardados && <div className="lp-flutua"><Escolher className="lp-botao lp-botao--vez" aoEscolher={novo} aoDesistir={() => setOrigem(true)} teste="novo-filme"><Icone nome="mais" />{l.length || erro ? 'Novo filme' : 'Escolher os vídeos'}</Escolher></div>}
      <Ajustes alerta={alerta} aberta={ajustes} aoFechar={() => setAjustes(false)} usuario={usuario} />
      {/* abriu o seletor e não escolheu nada: talvez os vídeos não estejam no celular */}
      <Folha aberta={origem} aoFechar={() => setOrigem(false)} titulo="De onde vêm os vídeos" teste="folha-origem">
        <Escolher className="lp-botao lp-botao--vez" aoEscolher={novo} teste="origem-celular">Escolher no celular</Escolher>
        <Link className="lp-botao" href="/projetos/novo#link" prefetch={false} data-teste="origem-link">Colar um link do Dropbox ou do Drive</Link>
      </Folha>
    </Casca>
  );
}
