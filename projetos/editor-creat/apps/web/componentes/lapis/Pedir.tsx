'use client';
// PEDIR: escolher os vídeos, falar o que quer e tocar em Começar. Os vídeos sobem enquanto ele fala.
//
// O projeto nasce na escolha dos vídeos (uma vez só) e o endereço vira o dele sem recarregar, senão o envio morreria. Começar grava o
// pedido na hora e só fecha o envio quando o último vídeo chegou: fechar antes faria o filme sem os que faltam. Fala em andamento, ou
// fala que ainda não virou texto, segura o Começar: nada do que ele disse fica para trás.
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { apagar } from '@/lib/acoes';
import { lerDoEditor, mandarAoEditor } from '@/lib/apiLapis';
import { pegarEscolhidos } from '@/lib/arquivosEscolhidos';
import { depoisDeFechar, useCamada } from '@/lib/camada';
import { corpoDoPedido, doGravado, guardarRascunhoPedido, lerRascunhoPedido, LIMITE_PEDIDO, nomeDoPedido, PEDIDO_VAZIO, SEM_PROJETO, type RascunhoPedido } from '@/lib/pedidoLapis';
import { audiosGuardados, esquecerFilme, irEntrar } from '@/lib/pendentes';
import { plural } from '@/lib/textoLapis';
import { useEnvio } from '@/lib/useEnvio';
import type { ProjetoLapisDados } from '@/lib/useProjetoVivo';
import Casca, { avisa } from './Casca';
import { Mic, useFalar, type Falar } from './Falar';
import Folha from './Folha';
import Icone from './Icone';
import { Linha } from './Pecas';
import { vibra } from './Tracos';
import ParaQuem, { CASA, clienteCitado, useClientes } from './pedir/ParaQuem';
import TamanhoJeito, { resumoDoJeito } from './pedir/TamanhoJeito';
import { Escolher, Fileira, FolhaVideos, juntarVideos, parouDeVez, type Video } from './pedir/Videos';
import './pedir.css';

type QualFolha = 'videos' | 'quem' | 'jeito' | 'sair' | null;
/** parado → ouvindo (a fala vira texto) → mandando (grava o pedido) → esperando (vídeos subindo) → comecou */
type Fase = 'parado' | 'ouvindo' | 'mandando' | 'esperando' | 'comecou';
const RELER_MS = 5000;
const TENTAR_MS = 6000;
const TOQUE_DUPLO_MS = 700;                      // o segundo toque de um toque duplo em «Apagar este pedido» não confirma sozinho

export default function Pedir({ inicial, parteMB }: { inicial?: ProjetoLapisDados; parteMB: number; usuario?: string }) {
  const router = useRouter();
  const [pid, setPid] = useState<string | null>(inicial?.id ?? null);
  const [lido, setLido] = useState<ProjetoLapisDados | null>(inicial ?? null);
  useEffect(() => { if (inicial) setLido(inicial); }, [inicial]);
  const pidRef = useRef(pid);
  const irParaSenha = useCallback(() => {
    if (pidRef.current) irEntrar(pidRef.current);
    else window.location.assign(`/entrar?volta=${encodeURIComponent('/projetos/novo')}`);
  }, []);

  // ---------- o projeto nasce uma vez, quando chega o primeiro vídeo ou link ----------
  const nascendo = useRef<Promise<string | null> | null>(null);
  const [naoNasceu, setNaoNasceu] = useState('');
  const criar = useCallback((): Promise<string | null> => {
    if (pidRef.current) return Promise.resolve(pidRef.current);
    // o projeto recém-criado vem sem as listas (vídeos e filmes): ainda não tem nenhum
    nascendo.current ??= mandarAoEditor<ProjetoLapisDados>('/projetos', { nome: nomeDoPedido(), nome_auto: true }).then((r) => {
      nascendo.current = null;
      if (r.ok) { pidRef.current = r.dados.id; setLido({ ...r.dados, arquivos: r.dados.arquivos ?? [], versoes: r.dados.versoes ?? [] }); setPid(r.dados.id); setNaoNasceu(''); return r.dados.id; }
      if (r.status === 401) irParaSenha();
      setNaoNasceu(r.status === 0 ? 'Sem internet. Os vídeos sobem quando ela voltar.' : 'O editor não respondeu. Tentando de novo.');
      return null;
    });
    return nascendo.current;
  }, [irParaSenha]);
  useEffect(() => {
    if (!naoNasceu || pid) return;
    const tentar = () => { void criar(); };
    const t = window.setInterval(tentar, TENTAR_MS);
    window.addEventListener('online', tentar);
    return () => { window.clearInterval(t); window.removeEventListener('online', tentar); };
  }, [naoNasceu, pid, criar]);

  const recarregar = useCallback(() => {
    if (!pidRef.current) return;
    void lerDoEditor<ProjetoLapisDados>(`/projetos/${pidRef.current}`).then((r) => { if (r.ok) setLido(r.dados); });
  }, []);
  // tela aberta por /projetos/novo não tem o projeto ao vivo: relê enquanto o editor ainda abre algum vídeo
  const abrindo = !inicial && Boolean(lido?.arquivos.some((a) => a.estado !== 'analisado' && a.estado !== 'falhou'));
  useEffect(() => { if (!abrindo) return; const t = window.setInterval(recarregar, RELER_MS); return () => window.clearInterval(t); }, [abrindo, recarregar]);

  // ---------- vídeos ----------
  const envio = useEnvio(pid, parteMB, recarregar);
  const envioRef = useRef(envio);
  useEffect(() => { envioRef.current = envio; });
  const videos = useMemo(() => juntarVideos(envio.itens, lido?.arquivos ?? [], envio.interrompidos), [envio.itens, envio.interrompidos, lido?.arquivos]);
  const juntar = useCallback((l: File[]) => {
    if (!l.length) { avisa('O celular não entregou nenhum vídeo. Tente de novo ou use um link.', 4000); return; }
    const ja = new Set(envioRef.current.itens.map((i) => `${i.nome}|${i.tamanho}`));
    const novos = l.filter((f) => { const k = `${f.name}|${f.size}`; if (ja.has(k)) return false; ja.add(k); return true; });
    if (!novos.length) { avisa('Esse vídeo já está na lista.'); return; }
    envioRef.current.juntar(novos);
    void criar();
  }, [criar]);
  useEffect(() => { const l = pegarEscolhidos(); if (l.length) juntar(l); }, [juntar]);
  // saiu da tela: o envio para (é o que a folha de sair diz) e, na volta, o vídeo aparece como parado no meio
  useEffect(() => () => { for (const i of envioRef.current.itens) if (i.estado === 'enviando' || i.estado === 'preparando') envioRef.current.pausar(i.chave); }, []);
  const [semRede, setSemRede] = useState(false);
  useEffect(() => {
    const f = () => setSemRede(!navigator.onLine);
    f();
    window.addEventListener('online', f); window.addEventListener('offline', f);
    return () => { window.removeEventListener('online', f); window.removeEventListener('offline', f); };
  }, []);

  // ---------- o pedido ----------
  const [r, setR] = useState<RascunhoPedido>(PEDIDO_VAZIO);
  const mudar = useCallback((m: Partial<RascunhoPedido>) => setR((x) => ({ ...x, ...m })), []);
  const [escrevendo, setEscrevendo] = useState(false);
  const gravado = useRef('');                                  // o último pedido que o motor confirmou, para não mandar igual
  const pidInicial = inicial?.id;
  const pedidoInicial = useRef(inicial?.dados?.pedido);
  useEffect(() => {
    if (!pidInicial) { const solto = lerRascunhoPedido(SEM_PROJETO); if (solto) setR(solto); return; }
    const guardado = lerRascunhoPedido(pidInicial);
    if (guardado) { setR(guardado); return; }
    if (!pedidoInicial.current?.texto) return;
    // já tinha tocado em Começar (ou guardado e saído): o pedido inteiro volta para a tela
    let vivo = true;
    void lerDoEditor<Record<string, unknown>>(`/projetos/${pidInicial}/pedido`).then((x) => {
      if (!vivo) return;
      const g = doGravado(x.ok ? x.dados : pedidoInicial.current!);
      if (x.ok || g.texto.length < 200) gravado.current = JSON.stringify(corpoDoPedido(g, g.cliente));
      setR((y) => ({ ...g, texto: [g.texto, y.texto].filter(Boolean).join(' ') }));
    });
    return () => { vivo = false; };
  }, [pidInicial]);
  useEffect(() => {
    guardarRascunhoPedido(pid ?? SEM_PROJETO, r);
    if (pid && !pidInicial) guardarRascunhoPedido(SEM_PROJETO, null);      // nasceu: o texto passa a ser deste filme
  }, [pid, pidInicial, r]);

  const falar = useFalar(pid, useCallback((t: string) => setR((x) => ({ ...x, texto: [x.texto.trim(), t.trim()].filter(Boolean).join(' ') })), []));
  const mic: Falar = { ...falar, alternar: () => { setEscrevendo(false); limparErro(); falar.alternar(); } };
  const clientes = useClientes(pid);
  const cliente = r.cliente ?? clienteCitado(r.texto, clientes.lista) ?? clientes.sugerido;    // null: a casa, por padrão
  const escolhido = clientes.lista.find((c) => c.slug === (cliente ?? CASA));
  const faltaLogo = clientes.lida && Boolean(escolhido && !escolhido.logo);
  const corpo = corpoDoPedido(r, cliente);

  // ---------- começar ----------
  const [fase, setFase] = useState<Fase>('parado');
  const [erro, setErro] = useState('');
  const porRede = useRef(false);                               // o erro na tela é falta de internet: some quando ela volta
  const limparErro = () => { porRede.current = false; setErro(''); };
  useEffect(() => {
    const voltou = () => { if (porRede.current) { porRede.current = false; setErro(''); } };
    window.addEventListener('online', voltou);
    return () => window.removeEventListener('online', voltou);
  }, []);
  const [falaPresa, setFalaPresa] = useState(false);           // áudio guardado no aparelho que ainda não virou texto
  const antesDaFala = useRef('');
  const falou = useRef(false);
  const corpoRef = useRef(corpo);
  useEffect(() => { corpoRef.current = corpo; if (falar.estado !== 'parado') falou.current = true; });
  const trava = useRef(false);
  const pendentes = envio.itens.filter((i) => i.estado !== 'concluido').length + envio.interrompidos.length;
  const temVideo = videos.some((v) => v.arquivo?.estado !== 'falhou');

  const parar = (texto: string, semInternet = false) => { trava.current = false; porRede.current = semInternet; setFase('parado'); setErro(texto); };
  /** grava o pedido, se mudou. false = não deu, e a tela já diz por quê */
  const gravar = async (id: string): Promise<boolean> => {
    const c = corpoRef.current, k = JSON.stringify(c);
    if (k === gravado.current) return true;
    if (c.texto.length > LIMITE_PEDIDO) { parar('O pedido ficou comprido demais. Corte um pouco escrevendo.'); return false; }
    const x = await mandarAoEditor(`/projetos/${id}/pedido`, c);
    if (x.ok) { gravado.current = k; return true; }
    if (x.status === 401) irParaSenha();
    parar(`O pedido está guardado aqui. ${x.frase}`, x.status === 0);
    return false;
  };
  const mandar = async (semAFala = false) => {
    if (trava.current) return;
    trava.current = true;
    limparErro(); setFalaPresa(false); setFase('mandando');
    const id = await criar();
    if (!id) { parar('O editor não respondeu. Os vídeos e o pedido continuam aqui; toque de novo em instantes.', !navigator.onLine); return; }
    if (!semAFala && (await audiosGuardados(id)).length) { trava.current = false; setFase('parado'); setFalaPresa(true); return; }
    if (!(await gravar(id))) return;
    trava.current = false;
    setFase('esperando');
  };
  const esperarAFala = () => { antesDaFala.current = r.texto; limparErro(); setFalaPresa(false); setFase('ouvindo'); };
  const comecar = () => {
    vibra(10);
    if (falar.estado === 'gravando') { esperarAFala(); falar.alternar(); }
    else if (falar.estado === 'escrevendo') esperarAFala();
    else void mandar();
  };
  const mandarRef = useRef(mandar);
  useEffect(() => { mandarRef.current = mandar; });
  const notaDaFala = falar.nota;
  useEffect(() => {
    if (fase !== 'ouvindo' || falar.estado === 'gravando' || falar.estado === 'escrevendo') return;
    // entre parar e começar a virar texto há um instante em que tudo parece parado: só decide quando continua assim
    const chegou = r.texto !== antesDaFala.current;
    const t = window.setTimeout(() => {
      setFase('parado');
      if (chegou) void mandarRef.current(); else setErro(notaDaFala ?? 'Não ouvi nada nessa gravação. Fale de novo ou toque em Começar.');
    }, chegou ? 600 : 1800);
    return () => window.clearTimeout(t);
  }, [fase, falar.estado, r.texto, notaDaFala]);

  // ---------- os vídeos chegaram: fecha o envio e a edição começa ----------
  const [folha, setFolha] = useState<QualFolha>(null);
  const [certeza, setCerteza] = useState(0);                   // hora do 1º toque em «Apagar este pedido»; 0 = ainda não tocou
  const [saindo, setSaindo] = useState(false);
  const jaFechado = Boolean(lido?.dados?.envio_fechado);
  const fechar = async () => {
    if (trava.current || !pidRef.current) return;
    const id = pidRef.current;
    trava.current = true;
    if (!temVideo) { parar(videos.length ? 'Nenhum vídeo abriu. Mande outro ou use um link.' : 'Escolha pelo menos um vídeo.'); return; }
    if ((await audiosGuardados(id)).length && JSON.stringify(corpoRef.current) !== gravado.current) { trava.current = false; setFase('parado'); setFalaPresa(true); return; }
    if (!(await gravar(id))) return;                           // falou ou escreveu mais enquanto esperava
    if (!jaFechado) {
      const x = await mandarAoEditor(`/projetos/${id}/fechar-envio`);
      if (!x.ok) { if (x.status === 401) irParaSenha(); parar(`Os vídeos e o pedido estão guardados. ${x.frase}`, x.status === 0); return; }
    }
    guardarRascunhoPedido(id, null);
    // folha aberta (ele foi ver «Para quem» enquanto subia): fecha AGORA. Fechada só no próximo desenho, o voltar dela cancelava a ida
    flushSync(() => { setSaindo(true); setFolha(null); setCerteza(0); });
    setFase('comecou');
    vibra([12, 40, 20]);
  };
  const fecharRef = useRef(fechar);
  useEffect(() => { fecharRef.current = fechar; });
  useEffect(() => {
    if (fase !== 'esperando' || pendentes > 0 || falar.estado !== 'parado' || folha === 'sair') return;     // decidindo se sai: não começa por ele
    const t = window.setTimeout(() => void fecharRef.current(), falou.current ? 700 : 0);
    return () => window.clearTimeout(t);
  }, [fase, pendentes, falar.estado, r, folha]);
  useEffect(() => {
    if (fase !== 'comecou') return;
    const id = pidRef.current;
    if (!inicial) depoisDeFechar(() => router.replace(`/projetos/${id}`));
    const t = window.setTimeout(() => window.location.replace(`/projetos/${id}`), 9000);     // o aviso ao vivo não chegou
    return () => window.clearTimeout(t);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fase]);
  // esperando os vídeos, a tela do celular não apaga (com ela apagada o iPhone corta o envio)
  useEffect(() => {
    if (fase !== 'esperando') return;
    let luz: WakeLockSentinel | null = null, vivo = true;
    const acender = () => { if (document.visibilityState === 'visible') navigator.wakeLock?.request('screen').then((x) => { if (vivo) luz = x; else void x.release(); }, () => {}); };
    acender();
    document.addEventListener('visibilitychange', acender);
    return () => { vivo = false; document.removeEventListener('visibilitychange', acender); void luz?.release().catch(() => {}); };
  }, [fase]);

  // ---------- folhas, endereço e sair ----------
  const [erroSair, setErroSair] = useState('');
  const [comLink, setComLink] = useState(false);
  useEffect(() => { if (window.location.hash === '#link') { setComLink(true); setFolha('videos'); } }, []);
  const fecharFolha = useCallback(() => { setFolha(null); setCerteza(0); setErroSair(''); }, []);
  const [noEndereco, setNoEndereco] = useState(Boolean(inicial));
  useEffect(() => {
    if (!pid || noEndereco || folha) return;
    // com o histórico assentado: trocar o endereço com uma folha aberta mudaria a entrada dela, e não a desta tela
    depoisDeFechar(() => { window.history.replaceState(null, '', `/projetos/${pid}`); setNoEndereco(true); });
  }, [pid, noEndereco, folha]);
  // com vídeo subindo, o voltar do celular pergunta antes: sair para o envio
  useCamada(envio.ativos > 0 && noEndereco && !folha && !saindo, useCallback(() => setFolha('sair'), []));
  const vazio = !videos.length && !r.texto.trim();
  // na hora (flushSync): depois de um await, a folha só fecharia no próximo desenho, e o voltar dela cancelaria a ida para Filmes
  const irParaFilmes = (endereco = '/projetos') => { flushSync(() => { setSaindo(true); setFolha(null); }); depoisDeFechar(() => router.replace(endereco)); };
  const [apagando, setApagando] = useState(false);
  const guardarESair = async () => {
    // guarda no motor, e não só neste aparelho. Com o envio já fechado, gravar o pedido começaria a edição: aí fica só no aparelho
    if (pid && r.texto.trim() && !jaFechado) await gravar(pid);
    irParaFilmes();
  };
  const apagarPedido = async () => {
    if (!pid || !lido) { guardarRascunhoPedido(SEM_PROJETO, null); irParaFilmes(); return; }
    if (!certeza) { setErroSair(''); setCerteza(Date.now()); return; }
    if (apagando || Date.now() - certeza < TOQUE_DUPLO_MS) return;
    setApagando(true); setErroSair('');
    // o que está subindo só para; é jogado fora depois que o editor apagou. Se ele recusar, continua de onde estava
    const subindo = envio.itens.filter((i) => i.estado === 'enviando' || i.estado === 'preparando');
    for (const i of subindo) envio.pausar(i.chave);
    const x = await apagar(pid, lido.nome);
    setApagando(false);
    if (x.ok) {
      const e = envioRef.current;
      for (const i of e.itens) if (i.estado !== 'concluido') e.cancelar(i.chave);
      for (const y of e.interrompidos) e.esquecer(y.id);
      await esquecerFilme(pid);
      irParaFilmes('/projetos?apagado=1');
      return;
    }
    for (const i of envioRef.current.itens) if (i.estado === 'pausado' && subindo.some((y) => y.chave === i.chave)) envioRef.current.continuar(i.chave);
    if (x.status === 401) irParaSenha();
    else setErroSair(`Não apaguei: ${x.erro.charAt(0).toLowerCase()}${x.erro.slice(1).replace(/\.$/, '')}.`);
  };

  // ---------- o que a tela diz ----------
  const mortos = envio.itens.filter(parouDeVez).length + envio.interrompidos.length;
  const caiu = envio.itens.some((i) => i.estado === 'erro' && i.retentavel && !parouDeVez(i)) || (semRede && envio.ativos > 0);
  const cansou = envio.itens.filter((i) => parouDeVez(i) && (i.upload || i.controle || i.registrar) && (i.estado === 'pausado' || i.retentavel));
  const fora = lido?.arquivos.filter((a) => a.estado === 'falhou').length ?? 0;
  const noLink = lido?.arquivos.some((a) => !a.chave && !a.bytes && a.estado !== 'falhou') ?? false;
  const linhaDoEnvio = !videos.length ? '' : naoNasceu && !pid ? naoNasceu
    : caiu ? 'A internet caiu. Continua sozinho de onde parou.'
      : mortos ? `${plural(mortos, 'vídeo não terminou', 'vídeos não terminaram')} de subir.`
        : fase === 'esperando' && pendentes ? 'Começa sozinho quando os vídeos chegarem. Deixe esta tela aberta.'
          : pendentes ? 'Enviando. Pode ir pedindo.'
            : noLink ? 'Buscando os vídeos do link. Pode ir pedindo.'
              : fora ? `${plural(fora, 'vídeo não abriu e vai', 'vídeos não abriram e vão')} ficar de fora.` : videos.length === 1 ? 'Vídeo enviado' : 'Vídeos enviados';
  const seguirSem = () => { for (const i of envio.itens) if (parouDeVez(i)) envio.cancelar(i.chave); for (const x of envio.interrompidos) envio.esquecer(x.id); };
  const continuarV = (v: Video) => { if (v.item) envio.continuar(v.item.chave); };
  const tirarV = (v: Video) => { if (v.item) envio.cancelar(v.item.chave); else if (v.pendente) envio.esquecer(v.pendente.id); };
  const oQueVai = [videos.length ? plural(videos.length, 'vídeo', 'vídeos') : '', r.texto.trim() ? 'o que você pediu' : ''].filter(Boolean).join(' e ').replace(/^o/, 'O')
    + (videos.length + Number(Boolean(r.texto.trim())) > 1 ? ' saem do editor para sempre.' : ' sai do editor para sempre.');
  const gravando = falar.estado === 'gravando';
  const vaiVirar = falar.estado === 'escrevendo' || fase === 'ouvindo';
  const ocupado = fase !== 'parado';
  const rotulo = fase === 'ouvindo' ? 'Escrevendo o que você falou' : fase === 'esperando' && pendentes ? 'Esperando os vídeos' : ocupado ? 'Começando' : 'Começar';

  return (
    <Casca tela="pedir">
      <div className="lp-topo"><button type="button" className="lp-quadrado" aria-label="Fechar" onClick={() => (vazio ? irParaFilmes() : setFolha('sair'))} data-teste="fechar"><Icone nome="x" /></button></div>
      {videos.length ? <Fileira videos={videos} aoTocar={() => { setComLink(false); setFolha('videos'); }} /> : (
        <div className="lp-videos lp-videos--vazio">
          <button type="button" className="lp-video lp-video--mais" onClick={() => { setComLink(true); setFolha('videos'); }} data-teste="por-link"><Icone nome="mais" /><span>Trazer por um link do Dropbox ou do Drive</span></button>
        </div>
      )}
      <div className="lp-envio" data-teste="envio">
        <p role="status">{linhaDoEnvio}</p>
        {mortos > 0 && !caiu && (
          <div className="lp-acoes">
            {cansou.length > 0 && <button type="button" className="lp-leve" onClick={() => { for (const i of cansou) envio.continuar(i.chave); }}>Continuar</button>}
            {mortos > cansou.length && <Escolher className="lp-leve" aoEscolher={juntar} teste="de-novo">{mortos - cansou.length === 1 ? 'Escolher o vídeo de novo' : 'Escolher os vídeos de novo'}</Escolher>}
            <button type="button" className="lp-leve" onClick={seguirSem} data-teste="seguir-sem">{mortos === 1 ? 'Seguir sem ele' : 'Seguir sem eles'}</button>
          </div>
        )}
      </div>

      <div className="lp-pedido">
        <div className="lp-dito" data-escrito={r.texto || gravando || vaiVirar || escrevendo || undefined} data-teste="dito">
          {escrevendo ? (
            <textarea autoFocus value={r.texto} maxLength={LIMITE_PEDIDO} aria-label="Escreva o que você quer" placeholder="Escreva o que você quer" onChange={(e) => mudar({ texto: e.currentTarget.value })} />
          ) : gravando || vaiVirar ? (
            <>{r.texto && <>«{r.texto}» </>}<span role="status">{gravando ? 'Pode falar…' : 'Escrevendo o que você falou…'}</span></>
          ) : r.texto ? <>«{r.texto}»</> : (
            <>Fala o que você quer.{!erro && !falaPresa && <small>Do seu jeito, como se fosse um áudio. Se não falar nada, o editor assiste aos vídeos e decide.</small>}</>
          )}
          {falar.nota && !gravando && !erro && !falaPresa && <small role="status" data-teste="nota">{falar.nota}</small>}
        </div>
        <div className="lp-voz">
          {vaiVirar ? <span /> : (
            <button type="button" className="lp-leve" onClick={() => { if (gravando) falar.alternar(); else setEscrevendo((x) => !x); }} data-teste="escrever">
              {gravando ? 'Toque para terminar' : escrevendo ? 'Prefiro falar' : r.texto ? 'Corrigir escrevendo' : 'Prefiro escrever'}
            </button>
          )}
          <Mic falar={mic} />
        </div>
      </div>

      <div className="lp-linhas">
        <Linha rotulo="Para quem" valor={escolhido?.nome ?? 'creat.MTT'} aoTocar={() => setFolha('quem')} />
        <Linha rotulo="Tamanho e jeito" valor={resumoDoJeito(r)} aoTocar={() => setFolha('jeito')} />
      </div>
      <div className="lp-pe lp-pe--pedir">
        {falaPresa ? (
          <>
            <p className="lp-erro" role="alert">Uma fala sua ainda não virou texto. Ela está guardada neste celular.</p>
            <div className="lp-acoes">
              <button type="button" className="lp-leve" onClick={() => { esperarAFala(); window.dispatchEvent(new Event('online')); }} data-teste="ouvir-de-novo">Tentar de novo</button>
              <button type="button" className="lp-leve" onClick={() => void mandar(true)}>Começar sem ela</button>
            </div>
          </>
        ) : erro ? <p className="lp-erro" role="alert" data-teste="erro">{erro}</p>
          : faltaLogo && !ocupado ? <div className="lp-recado" data-teste="sem-logo"><p>Sem a logo, o editor para e pede o arquivo.</p><button type="button" className="lp-leve" onClick={() => setFolha('quem')}>Mandar a logo</button></div> : null}
        {fase === 'esperando' && pendentes > 0 && <div className="lp-acoes"><button type="button" className="lp-leve" onClick={() => setFase('parado')} data-teste="nao-comecar">Não começar ainda</button></div>}
        {!videos.length ? <Escolher className="lp-botao lp-botao--vez" aoEscolher={juntar} teste="escolher"><Icone nome="mais" />Escolher os vídeos</Escolher> : (
          <button type="button" className="lp-botao lp-botao--vez" disabled={ocupado} onClick={comecar} data-teste="comecar">{rotulo}</button>
        )}
      </div>

      <FolhaVideos aberta={folha === 'videos'} aoFechar={fecharFolha} videos={videos} semRede={semRede} aoEscolher={juntar} aoContinuar={continuarV} aoTirar={tirarV}
        criar={criar} aoChegar={recarregar} aoSessao={irParaSenha} focoNoLink={comLink} />
      <ParaQuem aberta={folha === 'quem'} aoFechar={fecharFolha} clientes={clientes} valor={escolhido?.slug ?? CASA} aoEscolher={(s) => mudar({ cliente: s })} aoSessao={irParaSenha} />
      <TamanhoJeito aberta={folha === 'jeito'} aoFechar={fecharFolha} r={r} aoMudar={mudar} />
      <Folha aberta={folha === 'sair'} aoFechar={fecharFolha} titulo={certeza ? 'Apagar este pedido?' : 'Sair sem terminar?'} teste="folha-sair">
        {certeza ? <>
          <p role="status">{oQueVai}</p>
          <button type="button" className="lp-botao lp-botao--vez" onClick={fecharFolha} disabled={apagando}>Não apagar</button>
          <button type="button" className="lp-botao" onClick={() => void apagarPedido()} disabled={apagando} data-teste="apagar-mesmo">{apagando ? 'Apagando' : 'Apagar para sempre'}</button>
        </> : <>
        <p>{envio.ativos > 0 ? 'Os vídeos param de subir se você sair. ' : ''}{pid ? 'O pedido fica em Filmes, para terminar depois.' : 'Este pedido ainda não foi guardado.'}</p>
        <button type="button" className="lp-botao lp-botao--vez" onClick={fecharFolha}>Continuar aqui</button>
        {pid ? <button type="button" className="lp-botao" onClick={() => void guardarESair()} data-teste="guardar-sair">Guardar e sair</button> : null}
        <button type="button" className="lp-botao" onClick={() => void apagarPedido()} data-teste="apagar-pedido">{pid ? 'Apagar este pedido' : 'Sair sem guardar'}</button>
        </>}
        {erroSair && <p className="lp-dizer" role="alert">{erroSair}</p>}
      </Folha>
    </Casca>
  );
}
