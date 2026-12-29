'use client';
// A casca do editor (especificação do redesenho, seção 3).
// Celular (até 1023 px): topo de 48 px + navegação inferior de 56 px (Projetos · Novo · Caderno · Mais), nenhum item âmbar.
// Computador (1024 px ou mais): topo de 56 px com a logo, os links Projetos · Caderno · Mais no centro, o ponto de saúde e
// "+ Novo projeto" (secundário) à direita; sem navegação inferior.
// Dentro do projeto (/projetos/p_…): "‹ Projetos" à esquerda, a luz NO AR à direita e o "…" do menu Mais. A navegação
// inferior NÃO aparece: a barra de ação do projeto toma o lugar dela (a parte fixa cai para 17% da tela).
// A luz lê o estado único (lib/estadoUnico) que a página anuncia em lib/noTopo; sem anúncio, o topo lê o projeto sozinho.
import { ChartColumn, Check, ChevronLeft, Clapperboard, Ellipsis, Hand, LogOut, Music, Notebook, Palette, Plus, Server, Sparkles, Users, Wrench } from 'lucide-react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import ChaveConversa from './conversa/ChaveConversa';
import Gaveta from './Gaveta';
import { limparAparelho } from '@/lib/pendentes';
import { chave, EVENTO_CONVERSA, type EstadoChave } from '@/lib/conversa';
import { estadoDoProjeto, tempoDesde, type EstadoUnico } from '@/lib/estadoUnico';
import { useNoTopo } from '@/lib/noTopo';
import type { Projeto } from '@/lib/estados';

/** A luz do topo dentro do projeto: NO AR com o tempo real da edição, ou o estado parado numa palavra. */
function Luz({ estado, marcando }: { estado: EstadoUnico; marcando?: string | null }) {
  const correndo = estado.chave === 'editando' && estado.vivo && !marcando;
  const [agora, setAgora] = useState(() => Date.now());
  useEffect(() => {
    if (!correndo) return;
    const t = window.setInterval(() => setAgora(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [correndo]);
  // o leitor de tela ouve só a troca de estado, nunca o relógio a cada segundo
  const falado = marcando ? 'Marcando' : estado.chave === 'editando' ? 'No ar, editando' : estado.selo.toLowerCase();
  let corpo: React.ReactNode;
  let tipo: string = estado.chave;
  if (marcando) {
    tipo = 'marcando';
    corpo = <><span className="luz__ponto" />MARCANDO <b className="luz__tempo">{marcando}</b></>;
  } else if (estado.chave === 'editando') {
    corpo = <><span className="luz__ponto" />NO AR{correndo && <b className="luz__tempo">{tempoDesde(estado.desdeISO, agora)}</b>}</>;
  } else if (estado.chave === 'espera') {
    corpo = <><span className="luz__ponto" />{estado.selo}</>;
  } else if (estado.chave === 'pronta') {
    corpo = <><span className="luz__ponto" />PRONTA PARA VOCÊ</>;
  } else if (estado.chave === 'precisa') {
    corpo = <><Hand className="luz__icone" strokeWidth={2} />SUA VEZ</>;
  } else if (estado.chave === 'aprovado') {
    corpo = <><Check className="luz__icone" strokeWidth={2.5} />APROVADO</>;
  } else {
    corpo = <><span className="luz__quadrado" />PAROU</>;
  }
  return (
    <p className="luz" data-luz={tipo} data-vivo={correndo || undefined} data-teste="luz-no-ar">
      <span className="luz__corpo" aria-hidden="true">{corpo}</span>
      <span className="so-leitor" aria-live="polite">{falado}</span>
    </p>
  );
}

export default function Topo() {
  const rota = usePathname() ?? '';
  const pid = /^\/projetos\/(p_[a-z0-9]+)/.exec(rota)?.[1] ?? null;
  const noProjeto = pid !== null;
  const atual = (sim: boolean) => (sim ? ('page' as const) : undefined);

  // Ponto de saúde: só fica verde depois de perguntar ao motor (/api/saude). Motor fora do ar ou backup com falha = cartela.
  // Enquanto não sabe, fica neutro (um anel), nunca verde de enfeite.
  const [saude, setSaude] = useState<'ok' | 'falha' | null>(null);
  useEffect(() => {
    let vivo = true;
    const conferir = async () => {
      if (document.visibilityState === 'hidden') return;
      const r = await fetch('/api/saude', { cache: 'no-store' }).catch(() => null);
      const c = (await r?.json().catch(() => null)) as { motor?: string; backup?: { estado?: string } } | null;
      if (!vivo) return;
      const backupFalhou = ['falha', 'sem destino'].includes(String(c?.backup?.estado ?? ''));
      setSaude(r?.ok && c?.motor === 'ok' && !backupFalhou ? 'ok' : 'falha');
    };
    void conferir();
    const t = window.setInterval(conferir, 120_000);
    document.addEventListener('visibilitychange', conferir);
    return () => { vivo = false; window.clearInterval(t); document.removeEventListener('visibilitychange', conferir); };
  }, []);

  // Quem espera o dono (pergunta ou cartão da conversa): número no item Projetos (ou no "‹ Projetos") e título da aba.
  // Lido ao abrir, ao voltar a página para visível, a cada 30 s com ela visível e sempre que a conversa avisa que mudou.
  const [esperando, setEsperando] = useState<EstadoChave['esperando']>([]);
  useEffect(() => {
    let vivo = true;
    const ler = async () => {
      if (document.visibilityState === 'hidden') return;
      const r = await chave();
      if (vivo && r.ok) setEsperando(Array.isArray(r.dados.esperando) ? r.dados.esperando : []);
    };
    void ler();
    const t = window.setInterval(ler, 30_000);
    const f = () => void ler();
    document.addEventListener('visibilitychange', f);
    window.addEventListener(EVENTO_CONVERSA, f);
    return () => { vivo = false; window.clearInterval(t); document.removeEventListener('visibilitychange', f); window.removeEventListener(EVENTO_CONVERSA, f); };
  }, []);
  const base = useRef('');
  const nosso = useRef('');
  // título da aba: dentro do projeto que espera, "● Precisa de você · <nome>"; fora, "(N) Precisa de você · Editor"
  useEffect(() => {
    const PREFIXO = /^(● Precisa de você · |\(\d+\) Precisa de você · )/;
    const aplicar = () => {
      // o título que o Next pôs é a base; o nosso só vai por cima e sai quando ninguém mais espera
      if (document.title !== nosso.current) base.current = document.title.replace(PREFIXO, '');
      const aqui = pid ? esperando.find((x) => x.projeto === pid) : undefined;
      const novo = aqui ? `● Precisa de você · ${aqui.nome}` : esperando.length ? `(${esperando.length}) Precisa de você · Editor` : base.current;
      nosso.current = novo;
      if (document.title !== novo) document.title = novo;
    };
    aplicar();
    // o Next troca o título ao navegar: reaplica quando o <title> muda
    const alvo = document.querySelector('title');
    const mo = alvo ? new MutationObserver(aplicar) : null;
    if (alvo && mo) mo.observe(alvo, { childList: true, characterData: true, subtree: true });
    return () => { mo?.disconnect(); };
  }, [esperando, pid]);

  // A luz NO AR: o que a página anuncia. Plano B (a página ainda não anunciou): o topo lê o projeto a cada 30 s.
  const anunciado = useNoTopo();
  const doProjeto = anunciado && anunciado.projeto === pid ? anunciado : null;
  const anunciou = doProjeto !== null;
  const [lido, setLido] = useState<{ projeto: string; nome: string; estado: EstadoUnico } | null>(null);
  useEffect(() => {
    if (!pid || anunciou) return;
    let vivo = true;
    let parar = false;
    const ler = async () => {
      if (parar || document.visibilityState === 'hidden') return;
      const r = await fetch(`/api/motor/v1/projetos/${pid}`, { cache: 'no-store' }).catch(() => null);
      if (!r || !vivo) return;
      if (!r.ok) { if (r.status >= 400 && r.status < 500) parar = true; return; }
      const p = (await r.json().catch(() => null)) as Projeto | null;
      if (vivo && p && typeof p.estado === 'string') setLido({ projeto: pid, nome: p.nome, estado: estadoDoProjeto(p) });
    };
    const primeiro = window.setTimeout(ler, 1500);
    const t = window.setInterval(ler, 30_000);
    return () => { vivo = false; window.clearTimeout(primeiro); window.clearInterval(t); };
  }, [pid, anunciou]);
  const luz = doProjeto ?? (lido && lido.projeto === pid ? lido : null);

  // "Mais" é uma gaveta (folha no celular, painel lateral no computador): fecha ao trocar de tela; Esc, véu e arrastar fecham.
  const [maisAberto, setMaisAberto] = useState(false);
  useEffect(() => { setMaisAberto(false); }, [rota]);
  // a gaveta trava a rolagem e devolve a posição antiga quando fecha: o link só navega DEPOIS de ela fechar,
  // senão o salto para a âncora (#backup) é desfeito
  const router = useRouter();
  const destino = useRef<string | null>(null);
  const irDepois = (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    destino.current = e.currentTarget.getAttribute('href');
    setMaisAberto(false);
  };
  const emMais = /^\/(gastos|clientes|biblioteca|acervo|ferramentas|sistema|atualizacoes)(\/|$)/.test(rota);
  const numero = esperando.length > 0 && (
    <span className="nav__numero" data-teste="nav-esperando">{esperando.length}</span>
  );

  return (
    <header className="topo" data-casca={noProjeto ? 'projeto' : 'geral'}>
      {noProjeto ? (
        <>
          <Link className="topo__voltar" href="/projetos">
            <ChevronLeft aria-hidden="true" />Projetos{numero}
            {esperando.length > 0 && <span className="so-leitor">, {esperando.length} esperando você</span>}
          </Link>
          {luz?.nome && <p className="topo__nome" title={luz.nome}>{luz.nome}</p>}
          <div className="topo__direita">
            {luz && <Luz estado={luz.estado} marcando={doProjeto?.marcando ?? null} />}
            <button type="button" className="topo__mais" data-teste="nav-mais" aria-haspopup="dialog" aria-expanded={maisAberto}
              aria-label="Mais: gastos, clientes, sistema" onClick={() => setMaisAberto(true)}>
              <Ellipsis aria-hidden="true" />
            </button>
          </div>
        </>
      ) : (
        <>
          <Link className="topo__marca" href="/projetos" aria-label="Editor creat.MTT, ir para projetos">
            <img className="topo__logo logo-claro" src="/marca/logo_creatMTT_claro.png" alt="" width={111} height={19} />
            <img className="topo__logo logo-escuro" src="/marca/logo_creatMTT_escuro.png" alt="" width={111} height={19} />
          </Link>
          <nav className="nav" aria-label="Principal">
            <Link className="nav__item" href="/projetos" aria-current={atual(rota === '/projetos')}>
              <span className="nav__icone"><Clapperboard aria-hidden="true" />{numero}</span>Projetos
              {esperando.length > 0 && <span className="so-leitor">, {esperando.length} esperando você</span>}
            </Link>
            <Link className="nav__item nav__item--novo" href="/projetos/novo" aria-current={atual(rota === '/projetos/novo')}>
              <span className="nav__icone"><Plus aria-hidden="true" /></span>Novo
            </Link>
            <Link className="nav__item" href="/caderno" aria-current={atual(rota.startsWith('/caderno'))}>
              <span className="nav__icone"><Notebook aria-hidden="true" /></span>Caderno
            </Link>
            <button type="button" className="nav__item" data-teste="nav-mais" aria-haspopup="dialog" aria-expanded={maisAberto}
              aria-current={atual(emMais)} onClick={() => setMaisAberto(true)}>
              <span className="nav__icone"><Ellipsis aria-hidden="true" /></span>Mais
            </button>
          </nav>
          <Link className="topo__saude" href="/sistema" data-saude={saude ?? undefined}
            aria-label={saude === 'ok' ? 'Sistema no ar: ver backup e saúde' : saude === 'falha' ? 'Sistema com problema: ver o que houve' : 'Conferindo o sistema'}
            title={saude === 'ok' ? 'Sistema no ar' : saude === 'falha' ? 'Sistema com problema' : 'Conferindo o sistema'} />
          {rota !== '/projetos/novo' && (
            <Link className="botao botao--sec topo__novo" href="/projetos/novo"><Plus aria-hidden="true" />Novo projeto</Link>
          )}
        </>
      )}
      <Gaveta aberta={maisAberto} aoMudar={setMaisAberto} titulo="Mais" teste="gaveta-mais"
        aoFechar={() => { const d = destino.current; destino.current = null; if (d) router.push(d); }}>
        <div className="nav__menu">
          <ChaveConversa variante="menu" />
          <ul className="lista nav__lista">
            {noProjeto && <>
              <li><Link className="linha nav__menu-item" href="/projetos/novo" onClick={irDepois}><Plus aria-hidden="true" />Novo projeto</Link></li>
              <li><Link className="linha nav__menu-item" href="/caderno" onClick={irDepois}><Notebook aria-hidden="true" />Caderno</Link></li>
            </>}
            <li><Link className="linha nav__menu-item" href="/gastos" onClick={irDepois}><ChartColumn aria-hidden="true" />Gastos do mês</Link></li>
            <li><Link className="linha nav__menu-item" href="/clientes" onClick={irDepois}><Users aria-hidden="true" />Clientes e marcas</Link></li>
            <li><Link className="linha nav__menu-item" href="/ferramentas" onClick={irDepois}><Wrench aria-hidden="true" />Ferramentas</Link></li>
            <li><Link className="linha nav__menu-item" href="/acervo" onClick={irDepois}><Palette aria-hidden="true" />Filtros e legendas</Link></li>
            <li><Link className="linha nav__menu-item" href="/biblioteca" onClick={irDepois}><Music aria-hidden="true" />Trilhas e efeitos</Link></li>
            <li><Link className="linha nav__menu-item" href="/atualizacoes" onClick={irDepois}><Sparkles aria-hidden="true" />Atualizações</Link></li>
            <li><Link className="linha nav__menu-item" href="/sistema" onClick={irDepois}><Server aria-hidden="true" />Sistema e backup</Link></li>
            <li>
              <form action="/api/sair" method="post" onSubmit={(e) => {
                // antes de sair, o aparelho esquece o que a conversa guardou; depois o formulário segue normal
                const f = e.currentTarget;
                if (f.dataset.limpo === '1') return;
                e.preventDefault();
                void limparAparelho().finally(() => { f.dataset.limpo = '1'; f.requestSubmit(); });
              }}>
                <button className="linha nav__menu-item nav__menu-item--sair" type="submit"><LogOut aria-hidden="true" />Sair</button>
              </form>
            </li>
          </ul>
        </div>
      </Gaveta>
    </header>
  );
}
