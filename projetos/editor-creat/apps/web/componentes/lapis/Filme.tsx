'use client';
// Filme e Mudar: a mesma mesa, com UM <video>. Em Filme ele ocupa a tela; em Mudar (#mudar no endereço) vai para o canto da mesa e o
// papel com a fala sobe. O rascunho das mudanças, o prazo da aprovação e o "Refazer" moram aqui, porque valem para as duas telas.
//   com mudança marcada: não existe "Aprovar", existe "Refazer com N mudanças"
//   aprovar: 8 s para desfazer, e só então vai para o editor (lib/aprovarDepois.ts); o link do cliente só existe depois de aprovado
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties } from 'react';
import { flushSync } from 'react-dom';
import { lerDoEditor } from '@/lib/apiLapis';
import { aprovacaoAndando, aprovacaoPerdida, aprovarEm, aprovouAgora, esquecerPerdida, ouvirAprovacoes, SAIU_ANTES } from '@/lib/aprovarDepois';
import { useCamada } from '@/lib/camada';
import { filmeDaSerie, nomeCliente, type ClientesEntregas } from '@/lib/estados';
import { corpoDoPedido, dizCusto, janelasFora, lerMudar, mesmas, NADA, naoPode, normal, quantas, resumo, tempoFinal, type Frase, type Mudancas, type Mudar, type Pedido } from '@/lib/mudar';
import { nomeDoFilme } from '@/lib/pedidoLapis';
import { gravarRascunho, lerRascunho, limparRascunhos, PASSOS, type Rascunho } from '@/lib/rascunhoMudar';
import { midia, mmss, plural, useNoAparelho } from '@/lib/textoLapis';
import type { Vivo } from '@/lib/useProjetoVivo';
import Casca, { avisa } from './Casca';
import { FolhaCliente, FolhaCorrigir, FolhaFeito, FolhaPedir, motivoDaFalha } from './FolhasFilme';
import Icone from './Icone';
import Papel, { AoLado } from './Mudar';
import Fita from './mudar/Fita';
import { Arrepende } from './Pecas';
import { Corre, DarPlay, useTocador } from './Tocador';
import { vibra, Visto } from './Tracos';
import './filme.css';

const PRAZO_MS = 8000;
const JA_MANDEI = 'A aprovação já foi enviada. Se você mudar, sai outro filme para aprovar.';
const ERA_DO_ANTES = 'Este filme já mudou. O que você marcou era do filme de antes.';
const SEM_JANELAS: [number, number][] = [];

export default function Filme({ vivo }: { vivo: Vivo; usuario?: string }) {
  const v = vivo.et.versao;
  if (!v?.video) return (
    <Casca tela="filme">
      <div className="lp-topo"><Link className="lp-leve" href="/projetos"><Icone nome="volta" />Filmes</Link></div>
      <div className="lp-rolo"><div className="lp-painel"><h1 className="lp-titulo">{nomeDoFilme(vivo.p)}</h1><p>O vídeo deste filme não está mais no editor.</p></div></div>
    </Casca>
  );
  return <Inteiro key={v.id} vivo={vivo} vid={v.id} video={v.video} />;
}

/** Troca de tela com o filme mudando de lugar; sem suporte ou com movimento reduzido, troca direto. */
function comTransicao(fn: () => void) {
  const d = document as Document & { startViewTransition?: (f: () => void) => { ready: Promise<void>; finished: Promise<void>; updateCallbackDone: Promise<void> } };
  if (!d.startViewTransition || document.hidden || window.matchMedia('(prefers-reduced-motion: reduce)').matches) { fn(); return; }
  const t = d.startViewTransition(() => flushSync(fn));
  for (const p of [t.ready, t.finished]) p.catch(() => { /* outra troca entrou na frente: a tela já é a certa */ });
}

type Falhou = { id?: string; versao?: string; motivo?: string } | undefined;

function Inteiro({ vivo, vid, video }: { vivo: Vivo; vid: string; video: string }) {
  const { p, et } = vivo, pid = p.id;
  const router = useRouter();
  const noAparelho = useNoAparelho();

  // ---------- o que dá para mudar ----------
  const [m, setM] = useState<Mudar | null>(null);
  const [erroM, setErroM] = useState<{ texto: string; antigo: boolean } | null>(null);
  const [fita, setFita] = useState<string | null>(null);
  const [volta, setVolta] = useState(0);
  const reler = useCallback(() => { setErroM(null); setM(null); setVolta((n) => n + 1); }, []);

  // ---------- o rascunho (no aparelho) ----------
  const [ficha, setFicha] = useState<Rascunho | null>(null);
  const [lido, setLido] = useState(false);
  const fichaRef = useRef<Rascunho | null>(null);
  const guardar = useCallback((x: Rascunho | null) => { fichaRef.current = x; setFicha(x); gravarRascunho(pid, vid, x); }, [pid, vid]);
  const emCurso = Boolean(p.dados.mudanca_em_curso);
  useLayoutEffect(() => {
    // saiu outro filme por baixo do que ele marcava: esta tela é montada de novo, e o aviso é o que sobra do que sumiu
    if (limparRascunhos(pid, vid)) avisa(ERA_DO_ANTES, 5000);
    fichaRef.current = lerRascunho(pid, vid);
    setFicha(fichaRef.current);
    setLido(true);
  }, [pid, vid]);
  const [indo, setIndo] = useState(false);       // o "Refazer" foi tocado e a tela ainda não trocou
  useEffect(() => {
    // já tinha ido para o editor, nada mais está sendo feito e este continua sendo o filme: não passou na conferência (ou parou).
    // As mudanças voltam a esperar por ele. `emCurso` pode chegar um instante depois do estado: por isso é efeito, e não só ao abrir.
    const f = fichaRef.current;
    if (lido && f?.enviado && !emCurso && !indo) guardar({ ...f, enviado: null, id: null });
  }, [lido, emCurso, indo, guardar]);
  const r = ficha && !ficha.enviado ? ficha.agora : NADA;
  const n = quantas(r);

  useEffect(() => {
    let vale = true;
    void lerMudar(pid, vid).then((x) => {
      if (!vale) return;
      if (!x.ok) {
        if (x.status === 401) { window.location.assign(`/entrar?volta=${encodeURIComponent(`/projetos/${pid}`)}`); return; }
        setErroM({ texto: x.frase, antigo: x.status === 404 });
        return;
      }
      setM(x.dados);
      const f = fichaRef.current;
      if (x.dados.pode && f && f.base !== x.dados.base) { guardar(null); if (!f.enviado && quantas(f.agora)) avisa('O filme mudou. Comece as mudanças de novo.', 4500); }
      if (x.dados.fita) {                        // a fita só aparece inteira; se não vier, ficam os blocos lisos
        const img = new Image(), url = midia(x.dados.fita.url);
        img.onload = () => { if (vale) setFita(url); };
        img.src = url;
      }
    });
    return () => { vale = false; };
  }, [pid, vid, volta, guardar]);

  // ---------- as telas ----------
  const [mudando, setMudando] = useState(false);
  const [folha, setFolha] = useState<'feito' | 'cliente' | 'pedir' | null>(null);
  const [corrigindo, setCorrigindo] = useState<Frase | null>(null);
  useCamada(mudando, () => comTransicao(() => setMudando(false)), '#mudar');
  useEffect(() => { if (window.location.hash === '#mudar') setMudando(true); }, []);
  const fecharFolha = useCallback(() => setFolha(null), []);

  // ---------- o filme ----------
  const fora = useMemo(() => (m?.pode ? janelasFora(m, r) : SEM_JANELAS), [m, r]);
  const toc = useTocador(fora, m?.pode && r.velocidade ? r.velocidade / m.velocidade.atual : 1);
  const [emPe, setEmPe] = useState(true);
  useEffect(() => { const v = toc.video.current; if (v?.videoWidth) setEmPe(Math.abs(v.videoWidth / v.videoHeight - 9 / 16) < 0.02); }, [toc.dur, toc.video]);
  const capa = midia(`saidas/${pid}/${vid}/capa.jpg`);
  const tempo = m?.pode ? tempoFinal(m, r) : toc.dur;

  // ---------- aprovar, com volta ----------
  const andando = useSyncExternalStore(ouvirAprovacoes, () => aprovacaoAndando(pid, vid), () => null);
  const jaFoi = useSyncExternalStore(ouvirAprovacoes, () => aprovouAgora(pid, vid), () => false);
  const aprovado = Boolean((p.dados.aprovadas ?? {})[vid]) || jaFoi;
  const comoAprovado = aprovado || Boolean(andando);
  const [visto, setVisto] = useState<'parado' | 'agora' | null>(null);
  useEffect(() => { if (toc.tocando) setVisto(null); }, [toc.tocando]);
  const [perdida, setPerdida] = useState(false);
  useEffect(() => { if (aprovado) esquecerPerdida(pid, vid); setPerdida(!aprovado && aprovacaoPerdida(pid, vid)); }, [pid, vid, aprovado]);
  const [entregas, setEntregas] = useState<{ slug: string; nome: string } | null>(null);
  useEffect(() => {
    let vale = true;
    void lerDoEditor<ClientesEntregas>(`/entregas/clientes?projeto=${encodeURIComponent(pid)}`).then((x) => {
      if (!vale || !x.ok || !x.dados.ligado) return;
      const slug = x.dados.sugerido || x.dados.padrao;
      setEntregas({ slug, nome: nomeCliente(slug, x.dados.clientes?.find((c) => c.slug === slug)?.nome) });
    });
    return () => { vale = false; };
  }, [pid]);
  const naTela = useRef(true);
  useEffect(() => { naTela.current = true; return () => { naTela.current = false; }; }, []);
  const aprovar = () => {
    if (n || comoAprovado || !lido || emCurso) return;
    toc.pausar();
    vibra([18, 40, 30]);
    setVisto('agora');
    setPerdida(false);
    aprovarEm(pid, vid, entregas ? { cliente: entregas.slug } : {}, PRAZO_MS, (erro) => {
      if (erro) { setVisto(null); avisa(erro, 5000); vivo.recarregar(); return; }      // a resposta pode ter se perdido com a aprovação feita
      avisa('Filme aprovado');
      vivo.recarregar();
      if (!naTela.current) router.refresh();     // ele já está em outra tela: a lista mostra o filme aprovado
    });
  };
  /** Tira a aprovação do caminho, se ainda dá. Depois do prazo ela já foi, e a tela não pode dizer que desfez. */
  const desaprovar = (dizer?: string) => {
    const a = aprovacaoAndando(pid, vid);
    if (!a) return;
    if (!a.desfazer()) { avisa(JA_MANDEI, 4500); return; }
    setVisto(null);
    if (dizer) avisa(dizer, 3600);
  };

  // ---------- mudar ----------
  const [recado, setRecado] = useState<{ texto: string; botao?: string; novo?: boolean } | null>(null);
  const mexer = useCallback((fn: (x: Mudancas) => Mudancas): boolean => {
    if (!m?.pode || indo) return false;
    const f = fichaRef.current;
    const antes = f && !f.enviado ? f.agora : NADA, agora = normal(m, fn(antes));
    if (mesmas(antes, agora)) return true;
    const nao = naoPode(m, antes, agora);
    if (nao) { avisa(nao, 3600); return false; }
    setRecado(null);
    guardar({ v: 1, base: m.base, agora, historia: [...(f && !f.enviado ? f.historia : []), antes].slice(-PASSOS), id: null, enviado: null, em: new Date().toISOString() });
    return true;
  }, [m, indo, guardar]);
  const desfazer = () => {
    const f = fichaRef.current, antes = f?.historia[f.historia.length - 1];
    if (!f || !antes || indo) return;
    const historia = f.historia.slice(0, -1);
    setRecado(null);
    guardar(historia.length || quantas(antes) ? { ...f, agora: antes, historia, id: null, em: new Date().toISOString() } : null);
  };
  const abrirMudar = () => {
    desaprovar('Aprovação desfeita. Mude o filme e aprove depois.');
    setPerdida(false);
    comTransicao(() => setMudando(true));
  };
  const abrirPedir = () => {
    desaprovar('Aprovação desfeita. Peça a mudança e aprove depois.');
    setPerdida(false);
    setFolha('pedir');
  };

  const travado = useRef(false);
  const refazer = async () => {
    if (recado?.novo) { guardar(null); setRecado(null); setMudando(false); vivo.recarregar(); reler(); return; }
    const f = fichaRef.current;
    if (!m?.pode || !f || !quantas(f.agora) || travado.current) return;
    travado.current = true;
    setIndo(true); setRecado(null);
    const id = f.id ?? novoId();
    const indoAgora: Rascunho = { ...f, id, mandado: { fora: janelasFora(m, f.agora), dito: resumo(m, f.agora).map((y) => y.texto) } };
    guardar(indoAgora);
    toc.pausar();
    const x = await vivo.postar<Pedido>(`/versoes/${vid}/mudar`, corpoDoPedido(m, f.agora, id));
    if (x.ok) {
      // o ProjetoLapis troca para Editando quando o estado chega; até lá o botão continua dizendo que foi
      guardar({ ...indoAgora, enviado: new Date().toISOString() });
      window.setTimeout(() => { travado.current = false; if (naTela.current) setIndo(false); }, 15_000);
      return;
    }
    travado.current = false;
    setIndo(false);
    if (x.status === 401) return;                // já está indo para a senha; o rascunho fica
    if (x.codigo === 'base_mudou') {
      if (!naTela.current) { avisa(ERA_DO_ANTES, 5000); return; }      // o filme novo já tomou o lugar desta tela
      guardar({ ...indoAgora, id: null });       // nada disto foi feito: se a tela trocar sozinha, o aviso sai de lá
      setRecado({ texto: 'Este filme já mudou.', botao: 'Ver o filme novo', novo: true });
    }
    // recusa pelo conteúdo (422): tentar igual daria na mesma; quem resolve é mudar a escolha ou desfazer
    else setRecado({ texto: x.status === 0 ? 'Sem internet. As mudanças estão guardadas.' : x.frase, botao: x.status === 422 ? undefined : 'Tentar de novo' });
  };

  // ---------- os textos ----------
  const falhou = p.dados.mudanca_falhou as Falhou;
  const [falhaVista, setFalhaVista] = useState(false);
  const serie = filmeDaSerie(p.serie);
  const numero = Number(et.versao?.numero_mostrado) || 1;
  const dito = [serie, toc.dur ? mmss(toc.dur) : '', aprovado ? 'aprovado' : numero > 1 ? 'refeito' : ''].filter(Boolean).join(', ');
  const sub = n ? (m?.pode ? `Fica com ${mmss(tempo)} quando você mandar refazer` : `Com ${plural(n, 'mudança', 'mudanças')} para refazer`)
    : andando ? (entregas ? `Vai para a página de ${entregas.nome}` : andando.fase === 'prazo' ? 'Ainda dá para desfazer' : 'Mandando a aprovação')
      : `${dito ? `${dito}. ` : ''}Veja o que foi feito`;
  const custo = dizCusto(m?.custo);
  const doCliente = entregas && entregas.slug !== 'creat-mtt' ? entregas.nome : null;
  // sem a edição guardada (filme antigo) a mudança vai falada; ocupado ou versão que não é a última: não há o que tocar
  const falada = Boolean(erroM?.antigo) || Boolean(m && !m.pode && (m.codigo === 'sem_edicao' || m.codigo === 'desligado'));
  const semMudar = Boolean(m && !m.pode && !falada);
  const aviso = falhou?.versao === vid && !falhaVista
    ? { texto: `As mudanças não passaram: ${motivoDaFalha(falhou.motivo).replace(/^./, (c) => c.toLowerCase()) || 'a conferência segurou'}. O filme de antes continua aqui.`, fechar: () => setFalhaVista(true) }
    : perdida ? { texto: SAIU_ANTES, fechar: () => { esquecerPerdida(pid, vid); setPerdida(false); } } : null;

  return (
    <Casca tela={mudando ? 'mudar' : 'filme'}>
      <div className="lp-mesa lp-sala" data-mudando={mudando || undefined}>
        {mudando ? (
          <div className="lp-topo">
            <button type="button" className="lp-leve" onClick={() => comTransicao(() => setMudando(false))}><Icone nome="volta" />Filme</button>
            {Boolean(ficha && !ficha.enviado && ficha.historia.length) && <button type="button" className="lp-leve lp-leve--fim" disabled={indo} onClick={desfazer}><Icone nome="desfaz" />Desfazer</button>}
          </div>
        ) : (
          <div className="lp-topo lp-topo--por-cima">
            <Link className="lp-leve" href="/projetos"><Icone nome="volta" />Filmes</Link>
            <a className="lp-leve" href={midia(video)} download={`${nomeDoFilme(p).replace(/[\\/:*?"<>|]+/g, ' ').trim()}.mp4`} onClick={() => avisa(n ? 'Baixando o filme de antes, sem as mudanças' : 'Baixando o filme')}><Icone nome="baixar" />Baixar</a>
          </div>
        )}
        <div className={mudando ? 'lp-bancada' : 'lp-sala__palco'}>
          {!mudando && <div className="lp-luz" style={{ backgroundImage: `url("${capa}")` } as CSSProperties} />}
          <div className="lp-vaga">
            <div className="lp-filme" data-inteiro={!emPe || undefined}>
              <video ref={toc.video} src={midia(video)} poster={capa} playsInline preload="metadata" aria-label={`Filme ${nomeDoFilme(p)}`} />
              {!mudando && visto && <Visto modo={visto} />}
            </div>
          </div>
          {mudando ? <AoLado m={m} r={r} toc={toc} /> : <>
            <DarPlay toc={toc} some={Boolean(visto)} />
            <Corre toc={toc} />
            {andando?.fase === 'prazo' && <Desfazer ate={andando.ate} aoTocar={() => desaprovar()} />}
          </>}
        </div>
        {mudando && m?.pode && <Fita m={m} r={r} toc={toc} url={fita} />}
      </div>

      {mudando ? (
        <Papel m={m} erro={erroM?.texto ?? null} aoReler={reler} r={r} mexer={mexer} toc={toc} fita={fita}
          refazer={{ n, indo, recado, custo, aoTocar: () => void refazer() }} aoCorrigir={setCorrigindo} aoPedir={() => setFolha('pedir')} />
      ) : (
        <div className="lp-mesa lp-ficha">
          {recado ? <div className="lp-recado" role="alert"><p>{recado.texto}</p></div>
            : aviso && <div className="lp-recado" role="status"><p>{aviso.texto}</p><button type="button" className="lp-quadrado" aria-label="Fechar o aviso" onClick={aviso.fechar}><Icone nome="x" /></button></div>}
          <h1><button type="button" onClick={() => setFolha('feito')}><span><b>{nomeDoFilme(p)}</b><small>{sub}</small></span><Icone nome="frente" /></button></h1>
          <div className="lp-duplo" data-so={semMudar || undefined}>
            {!semMudar && (falada ? <button type="button" className="lp-botao" onClick={abrirPedir}><Icone nome="mic" />Pedir mudança</button>
              : <button type="button" className="lp-botao" onClick={abrirMudar}><Icone nome="lapis" />Mudar</button>)}
            {!noAparelho || !lido ? <span className="lp-botao" aria-hidden="true" />
              : n > 0 ? <button type="button" className="lp-botao lp-botao--vez" disabled={indo || !m?.pode} onClick={() => void refazer()}>{indo ? 'Mandando refazer…' : recado?.botao ?? `Refazer com ${plural(n, 'mudança', 'mudanças')}`}</button>
                : indo || emCurso ? <span className="lp-botao" role="status">{indo ? 'Mandando refazer…' : 'Fazendo as mudanças…'}</span>
                  : aprovado ? <button type="button" className="lp-botao lp-botao--vez" onClick={() => setFolha('cliente')}>Mandar para o cliente</button>
                    : andando ? <span className="lp-botao" role="status">Aprovando…</span>
                    : <button type="button" className="lp-botao lp-botao--vez" onClick={aprovar}>Aprovar</button>}
          </div>
          {n > 0 && !indo && custo && <p className="lp-apoio">{custo}</p>}
          {semMudar && m?.porque && <p className="lp-apoio">{m.porque}</p>}
        </div>
      )}

      <FolhaFeito aberta={folha === 'feito'} aoFechar={fecharFolha} vivo={vivo} vid={vid} dur={toc.dur} m={m} />
      <FolhaCliente aberta={folha === 'cliente'} aoFechar={fecharFolha} cliente={doCliente} vivo={vivo} vid={vid} />
      <FolhaPedir aberta={folha === 'pedir'} aoFechar={fecharFolha} vivo={vivo} vid={vid} aprovado={aprovado} pendentes={n} custo={custo} aoRefazer={() => void refazer()} />
      <FolhaCorrigir frase={corrigindo} texto={corrigindo ? r.textos[corrigindo.id] ?? corrigindo.texto : ''} aoFechar={() => setCorrigindo(null)}
        aoSalvar={(f, t) => { mexer((x) => ({ ...x, textos: { ...x.textos, [f.id]: t } })); }} />
    </Casca>
  );
}

/** O prazo é contado uma vez: redesenhar a tela no meio não pode fazer a barra pular. */
function Desfazer({ ate, aoTocar }: { ate: number; aoTocar: () => void }) {
  const [ms] = useState(() => Math.max(0, ate - Date.now()));
  return <Arrepende rotulo="Desfazer a aprovação" ms={ms} aoTocar={aoTocar} />;
}

/** crypto.randomUUID só existe em endereço seguro; na rede local do estúdio (http) o número sai dos bytes. */
function novoId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
  const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
