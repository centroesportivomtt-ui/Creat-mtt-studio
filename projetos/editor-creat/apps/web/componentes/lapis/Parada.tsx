'use client';
// PARADA: o editor parou e depende dele (ou da vez dele na fila). Uma pergunta por tela, uma saída âmbar, e sempre o caminho para o
// filme que já está pronto. Quatro motivos: a conferência segurou, o editor perguntou (ou pede o sim), a edição parou, espera a vez.
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import * as Acoes from '@/lib/acoes';
import { lerDoEditor } from '@/lib/apiLapis';
import type { DadosConfirmacao, DadosPergunta } from '@/lib/conversa';
import { nomeCliente } from '@/lib/estados';
import { causaDaParada, restoDoRecado } from '@/lib/estadoUnico';
import { corpoDoPedido, doGravado, LIMITE_PEDIDO, nomeDoFilme, pedidoVisivel } from '@/lib/pedidoLapis';
import { irEntrar } from '@/lib/pendentes';
import { midia, semJargao } from '@/lib/textoLapis';
import type { Vivo } from '@/lib/useProjetoVivo';
import { semVersao } from '@/lib/versao';
import { fraseDaFalta, naLinguaDoDono } from '@/lib/vocabulario';
import Casca from './Casca';
import { Mic, useFalar } from './Falar';
import Folha from './Folha';
import Guardar from './Guardar';
import Icone from './Icone';
import { MandarLogo, useClientes } from './pedir/ParaQuem';
import './pedir.css';

type Obj = Record<string, unknown>;
const obj = (x: unknown): Obj => (x && typeof x === 'object' && !Array.isArray(x) ? (x as Obj) : {});
const str = (x: unknown): string | null => (typeof x === 'string' && x.trim() ? x.trim() : null);

// ---------- a moldura comum ----------
/** `aoVerFilme`: há filme pronto de antes; o caminho para ele fica na mesa, junto do nome, e não disputa com as respostas. */
function Moldura({ vivo, titulo, children, acoes, aoVerFilme }: { vivo: Vivo; titulo: string; children?: ReactNode; acoes?: ReactNode; aoVerFilme?: () => void }) {
  const { p, et } = vivo;
  const nome = nomeDoFilme(p);
  const quadro = p.arquivos.find((a) => a.quadros?.length)?.quadros?.[0];
  const foto = et.versao ? midia(`saidas/${p.id}/${et.versao.id}/capa.jpg`) : quadro ? midia(quadro) : null;
  const [semFoto, setSemFoto] = useState(false);
  const pedido = pedidoVisivel(p.dados?.pedido?.texto);
  return (
    <>
      <div className="lp-mesa">
        <div className="lp-topo"><Link className="lp-leve" href="/projetos"><Icone nome="volta" />Filmes</Link>{et.tela !== 'esperando' && <Guardar vivo={vivo} leve />}</div>
        <div className="lp-bancada">
          {foto && !semFoto && <div className="lp-vaga"><div className="lp-filme"><img ref={(el) => { if (el?.complete && !el.naturalWidth) setSemFoto(true); }} src={foto} alt="" onError={() => setSemFoto(true)} /></div></div>}
          <div className="lp-ao-lado" style={{ ['--linhas' as string]: aoVerFilme ? 2 : 3 }}>
            <p className="lp-parada__nome">{nome}</p>
            {aoVerFilme && <button type="button" className="lp-leve" onClick={aoVerFilme} data-teste="ver-filme"><Icone nome="play" />Ver o filme pronto</button>}
            {pedido && <p className="lp-nota lp-ouvi">«{pedido}»</p>}
          </div>
        </div>
      </div>
      <div className="lp-papel">
        <div className="lp-rolo"><div className="lp-parada"><h1 className="lp-titulo">{titulo}</h1>{children}</div></div>
        {acoes && <div className="lp-pe lp-pilha">{acoes}</div>}
      </div>
    </>
  );
}

// ---------- responder ou pedir, falando ou escrevendo ----------
/** `aoMandar` devolve a frase do erro, ou null quando foi. */
function FolhaFalar({ aberta, aoFechar, pid, titulo, apoio, comeca = '', botao, aoMandar }: {
  aberta: boolean; aoFechar: () => void; pid: string; titulo: string; apoio: string; comeca?: string; botao: string; aoMandar: (t: string) => Promise<string | null>;
}) {
  return (
    <Folha aberta={aberta} aoFechar={aoFechar} titulo={titulo} teste="folha-falar">
      {aberta && <Dentro pid={pid} apoio={apoio} comeca={comeca} botao={botao} aoMandar={aoMandar} aoFechar={aoFechar} />}
    </Folha>
  );
}
function Dentro({ pid, apoio, comeca, botao, aoMandar, aoFechar }: { pid: string; apoio: string; comeca: string; botao: string; aoMandar: (t: string) => Promise<string | null>; aoFechar: () => void }) {
  const [texto, setTexto] = useState(comeca);
  const [escreve, setEscreve] = useState(false);
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const falar = useFalar(pid, useCallback((t: string) => setTexto((x) => [x.trim(), t.trim()].filter(Boolean).join(' ')), []));
  const ocupado = falar.estado !== 'parado';
  const mandar = async () => {
    if (indo || ocupado || !texto.trim()) return;
    setIndo(true); setErro('');
    const e = await aoMandar(texto.trim());
    if (e) { setErro(e); setIndo(false); } else aoFechar();
  };
  return (
    <>
      <p className="lp-apoio">{apoio}</p>
      {texto || escreve ? <textarea aria-label="Sua mensagem" autoFocus={escreve} value={texto} maxLength={LIMITE_PEDIDO} onChange={(e) => setTexto(e.currentTarget.value)} style={{ marginTop: 14 }} />
        : null}
      <div className="lp-falando">
        <Mic falar={falar} rotulo="Falar" />
        <p role="status">{falar.estado === 'gravando' ? 'Pode falar. Toque para terminar.' : falar.estado === 'escrevendo' ? 'Escrevendo o que você falou…' : falar.nota ?? (texto ? 'Toque para falar mais.' : 'Toque e fale.')}</p>
        {!texto && !escreve && !ocupado && <button type="button" className="lp-leve" onClick={() => setEscreve(true)}>Prefiro escrever</button>}
      </div>
      {erro && <p className="lp-dizer" role="alert">{erro}</p>}
      {(texto || escreve) && <button type="button" className="lp-botao lp-botao--vez" disabled={indo || ocupado || !texto.trim()} onClick={() => void mandar()} data-teste="mandar">{indo ? 'Mandando' : botao}</button>}
    </>
  );
}

export default function Parada({ vivo, aoVerFilme }: { vivo: Vivo; aoVerFilme?: () => void }) {
  const P = vivo.et.tela === 'precisa' ? Precisa : vivo.et.tela === 'parou' ? Parou : Esperando;
  return <Casca tela="parada"><P vivo={vivo} aoVerFilme={aoVerFilme} /></Casca>;
}
type Parte = { vivo: Vivo; aoVerFilme?: () => void };

// ---------- 1. a conferência segurou, ou o editor perguntou ----------
function Precisa({ vivo, aoVerFilme }: Parte) {
  const { p, et, conversa } = vivo;
  const pid = p.id;
  const [folha, setFolha] = useState<'falar' | 'segurada' | null>(null);
  const { itens, espera, rodando } = conversa.montado;
  const aberto = espera ? itens.find((i) => i.id === espera.id) : undefined;
  const pergunta: DadosPergunta | null = aberto?.k === 'pergunta' ? aberto.d : null;
  const confirma: DadosConfirmacao | null = aberto?.k === 'confirmacao' ? aberto.d : null;
  const cartao = pergunta ?? confirma;
  const nomes = { versoes: p.versoes ?? [], nomes: [p.nome, ...p.arquivos.map((a) => a.nome)] };

  const pv = obj(p.dados?.precisa_de_voce), pg = obj(pv.pergunta);
  const frase = pergunta ? pergunta.texto : naLinguaDoDono(semVersao(str(pg.frase) ?? str(pg.pergunta), nomes)) || fraseDaFalta(str(pv.falta) ?? str(pv.frase), nomes)
    || 'A conferência achou um defeito e segurou o filme. Me diga como seguir.';
  const sim = str(pg.sim) ? semVersao(String(pg.sim), nomes) : 'Pode tentar outro caminho';
  const textoSim = str(pg.texto_sim) ? semVersao(String(pg.texto_sim), nomes) : `${sim.replace(/[.!]$/, '')}.`;

  // a resposta dele e o que o editor disse depois: sem isto, uma resposta só em texto deixaria a tela parada na mesma pergunta
  const minhas = itens.filter((i) => i.k === 'dono'), minha = minhas[minhas.length - 1];
  const mandou = useRef<number | null>(null);
  const [mandada, setMandada] = useState(false);
  const saindo = conversa.saindo[conversa.saindo.length - 1];
  const respondeu = mandada && minha && (mandou.current === null || minha.id > mandou.current) ? [...itens].reverse().find((i) => i.k === 'editor' && i.id > minha.id) : undefined;
  const resposta = !cartao && respondeu?.k === 'editor' && !rodando ? respondeu.d.texto : null;
  const esperandoResposta = !cartao && mandada && !resposta && !saindo?.falhou;
  const responder = (t: string) => { mandou.current = minha?.id ?? 0; setMandada(true); conversa.mandarTexto(t); };

  // o filme segurado, só para assistir aqui
  const [segurada, setSegurada] = useState<string | null>(null);
  const deConversa = et.pergunta === 'conversa';
  useEffect(() => {
    if (deConversa) return;
    let ligado = true;
    void lerDoEditor<{ versoes?: { id: string; segurada?: boolean }[] }>(`/projetos/${pid}/versoes`).then((r) => {
      if (ligado && r.ok) setSegurada([...(r.dados.versoes ?? [])].reverse().find((v) => v.segurada)?.id ?? null);
    });
    return () => { ligado = false; };
  }, [pid, deConversa]);

  const desligada = conversa.chave !== null && !conversa.ligada;
  const feito = cartao ? conversa.feitos.has(cartao.tool_use_id) : false;
  const travado = Boolean(cartao && (conversa.ocupado === cartao.tool_use_id || feito));
  const erro = cartao ? conversa.erroCartao[cartao.tool_use_id] : saindo?.falhou;
  const falarBotao = (vez: boolean, rotulo = 'Responder falando') => <button type="button" className={`lp-botao${vez ? ' lp-botao--vez' : ''}`} disabled={travado} onClick={() => setFolha('falar')} data-teste="responder"><Icone nome="mic" />{rotulo}</button>;
  const titulo = pergunta ? 'O editor tem uma pergunta' : confirma ? confirma.titulo : esperandoResposta ? 'O editor recebeu a sua resposta' : resposta ? 'O editor respondeu' : 'Falta uma decisão sua';

  let acoes: ReactNode;
  if (desligada) acoes = <a className="lp-botao lp-botao--vez" href={`/projetos/${pid}?tela=envio`} data-teste="tela-antes">Abrir na tela de antes</a>;
  else if (pergunta) acoes = (
    <>
      {pergunta.opcoes.map((o) => (
        <button key={o.id} type="button" className={`lp-botao${o.id === pergunta.sugestao ? ' lp-botao--vez' : ''}`} disabled={travado} onClick={() => void conversa.escolher(pergunta.tool_use_id, o.id)} data-opcao={o.id}>
          <span>{o.rotulo}{o.efeito && <small>{o.efeito}</small>}</span>
        </button>
      ))}
      {pergunta.aceita_texto && falarBotao(!pergunta.opcoes.length)}
    </>
  );
  else if (confirma) acoes = (
    <>
      <button type="button" className="lp-botao lp-botao--vez" disabled={travado} onClick={() => void conversa.decidir(confirma, true)} data-teste="sim">{travado ? 'Mandando' : confirma.botao || 'Pode fazer'}</button>
      <button type="button" className="lp-botao" disabled={travado} onClick={() => void conversa.decidir(confirma, false)} data-teste="agora-nao">Agora não</button>
    </>
  );
  else if (esperandoResposta) acoes = <><p>Pode sair do aplicativo. Se ele precisar de você, a pergunta aparece aqui.</p>{falarBotao(false, 'Falar mais uma coisa')}</>;
  else if (resposta) acoes = falarBotao(true);
  else acoes = (
    <>
      <button type="button" className="lp-botao lp-botao--vez" onClick={() => responder(textoSim)} data-teste="sim">{sim}</button>
      {falarBotao(false)}
      {segurada && <button type="button" className="lp-leve" style={{ justifyContent: 'center' }} onClick={() => setFolha('segurada')} data-teste="ver-segurada">Assistir ao filme segurado</button>}
    </>
  );
  // o cartão ainda está a caminho (a página abriu antes de a conversa chegar)
  const chegando = deConversa && !cartao && !desligada && !mandada;
  return (
    <>
      <Moldura vivo={vivo} titulo={chegando ? 'O editor precisa de você' : titulo} aoVerFilme={aoVerFilme} acoes={chegando ? falarBotao(true) : acoes}>
        {confirma ? (
          <>
            {/* refazer e trocar a música: a frase é do próprio editor. O resto é o texto que vai valer, entre aspas */}
            {confirma.acao === 'refazer' || confirma.acao === 'trilha' ? <p data-teste="frase">{confirma.faz || confirma.texto_exato}</p>
              : <><p data-teste="frase">«{confirma.texto_exato}»</p>{confirma.faz && <p className="lp-apoio">{confirma.faz}</p>}</>}
            {confirma.nao_muda && <p className="lp-apoio">Não muda: {confirma.nao_muda}</p>}
            {confirma.atencao && <p className="lp-apoio">{semJargao(confirma.atencao)}</p>}
            {confirma.custo_usd_est > 0 && <p className="lp-apoio" data-teste="custo">{custo(confirma.custo_usd_est, Boolean(confirma.custo_ate), confirma.minutos_est)}</p>}
          </>
        ) : <p data-teste="frase">{chegando ? 'Abrindo a pergunta.' : esperandoResposta ? 'Ele está lendo e continua em seguida.' : resposta ?? frase}</p>}
        {desligada && <p className="lp-apoio">A conversa com o editor está desligada. Na tela de antes dá para ligar e responder.</p>}
        {erro && <p className="lp-apoio" role="alert">{semJargao(erro)}{!cartao && saindo && <> <button type="button" className="lp-leve" onClick={() => conversa.tentarSaindo(saindo.cmid)}>Mandar de novo</button></>}</p>}
      </Moldura>
      <FolhaFalar aberta={folha === 'falar'} aoFechar={() => setFolha(null)} pid={pid} titulo="Responder" apoio={frase} botao="Mandar"
        aoMandar={async (t) => { responder(t); return null; }} />
      <Folha aberta={folha === 'segurada'} aoFechar={() => setFolha(null)} titulo="Filme segurado" teste="folha-segurada">
        {segurada && <video className="lp-segurada" controls playsInline preload="metadata" controlsList="nodownload noremoteplayback" disablePictureInPicture onContextMenu={(e) => e.preventDefault()}
          src={`/api/motor/v1/projetos/${pid}/versoes/${segurada}/segurada/video#t=0.1`} aria-label="Filme segurado pela conferência" />}
        <p className="lp-dizer">Só para ver aqui. Não vai para o cliente nem baixa.</p>
      </Folha>
    </>
  );
}
/** "Custa até US$ 0,30 e leva uns 10 minutos." */
const custo = (usd: number, ate: boolean, min: number) => `C${Acoes.custoTexto(usd, ate).slice(1).replace('≈', 'uns')} e leva uns ${Math.max(1, Math.round(min || 0))} minutos.`;

// ---------- 2. a edição parou ----------
function Parou({ vivo, aoVerFilme }: Parte) {
  const { p, et, eventos } = vivo;
  const pid = p.id;
  const [opcoes, setOpcoes] = useState<Acoes.Opcoes | null>(null);
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const [folha, setFolha] = useState(false);
  const [antes, setAntes] = useState('');
  const gravado = useRef<Obj>({});
  useEffect(() => {
    let ligado = true;
    void Acoes.refazerOpcoes(pid).then((r) => { if (!ligado) return; if (r.ok) setOpcoes(r.dados); else if (r.status === 401) irEntrar(pid); else setOpcoes({ opcoes: [], sugerida: null }); });
    return () => { ligado = false; };
  }, [pid, p.estado]);

  const parado = p.estado === 'parado';
  const bruta = [...eventos].reverse().find((e) => e.tipo === 'etapa_erro')?.mensagem ?? [...(p.jobs ?? [])].reverse().find((j) => j.estado === 'falhou')?.erro ?? '';
  const nenhumAbriu = p.arquivos.length > 0 && p.arquivos.every((a) => a.estado === 'falhou');
  const slug = str(obj(p.dados?.pedido).cliente);
  const pedeLogo = /\blogo\b/i.test(bruta) && Boolean(slug);
  const clientes = useClientes(pedeLogo ? pid : null);
  const dono = clientes.lista.find((c) => c.slug === slug);
  const faltaLogo = pedeLogo && !dono?.logo;
  const nome = dono?.nome ?? nomeCliente(slug);
  const sugerida = opcoes ? (opcoes.sugerida !== null ? opcoes.opcoes[opcoes.sugerida] : opcoes.opcoes[0]) ?? null : null;

  const tentar = async (o: Acoes.Opcao) => {
    if (indo) return;
    setIndo(true); setErro('');
    const r = await Acoes.refazer(pid, o);
    if (r.ok) { vivo.recarregar(); return; }                    // a tela troca sozinha
    setIndo(false);
    if (r.status === 401) irEntrar(pid); else setErro(semJargao(r.erro));
  };
  const abrirPedido = async () => {
    const r = await lerDoEditor<Obj>(`/projetos/${pid}/pedido`);
    gravado.current = r.ok ? r.dados : obj(p.dados?.pedido);
    setAntes(doGravado(gravado.current).texto);
    setFolha(true);
  };
  const pedir = async (t: string): Promise<string | null> => {
    const g = doGravado(gravado.current);
    const r = await vivo.postar<{ dirigindo?: boolean }>('/pedido', corpoDoPedido({ ...g, texto: t }, g.cliente));
    if (!r.ok) return r.frase;
    return r.dados.dirigindo === false ? 'O pedido ficou guardado, mas a edição não começou. Tente de novo em instantes.' : null;
  };

  if (nenhumAbriu) return (
    <Moldura vivo={vivo} titulo="Não consegui abrir os vídeos." acoes={<><Link className="lp-botao lp-botao--vez" href="/projetos/novo" data-teste="filme-novo">Fazer um filme novo</Link>{sugerida && <button type="button" className="lp-botao" disabled={indo} onClick={() => void tentar(sugerida)}>{indo ? 'Tentando' : 'Tentar abrir de novo'}</button>}</>} aoVerFilme={aoVerFilme}>
      <p>Mande de novo ou use um link.</p>{erro && <p role="alert">{erro}</p>}
    </Moldura>
  );
  const causa = faltaLogo ? `Falta a logo de ${nome}. Mande o arquivo e a edição continua.` : parado ? 'Você mandou parar esta edição.' : semJargao(et.unico.causa ?? causaDaParada(bruta, p.versoes)) || 'O editor não conseguiu terminar este passo.';
  return (
    <>
      <Moldura vivo={vivo} titulo="A edição parou" acoes={
        <>
          {faltaLogo && <MandarLogo nome={nome} className="lp-botao lp-botao--vez" rotulo="Mandar a logo" aoMandar={async () => { await clientes.reler(); }} aoSessao={() => irEntrar(pid)} />}
          {sugerida ? <button type="button" className={`lp-botao${faltaLogo ? '' : ' lp-botao--vez'}`} disabled={indo} onClick={() => void tentar(sugerida)} data-teste="tentar">{indo ? 'Começando' : sugerida.botao || 'Tentar de novo'}</button>
            : opcoes ? <button type="button" className={`lp-botao${faltaLogo ? '' : ' lp-botao--vez'}`} onClick={() => void abrirPedido()} data-teste="pedir-de-novo">Pedir de novo</button> : null}
        </>} aoVerFilme={aoVerFilme}>
        <p data-teste="frase">{causa}</p>
        {sugerida && !faltaLogo && <p className="lp-apoio" data-teste="faz">{semJargao(sugerida.faz)}{sugerida.custo_usd_est > 0 && ` ${custo(sugerida.custo_usd_est, sugerida.custo_ate, sugerida.minutos_est)}`}</p>}
        {erro && <p role="alert">{erro}</p>}
      </Moldura>
      <FolhaFalar aberta={folha} aoFechar={() => setFolha(false)} pid={pid} titulo="Pedir de novo" apoio="O editor começa de novo, com os mesmos vídeos." comeca={antes} botao="Começar" aoMandar={pedir} />
    </>
  );
}

// ---------- 3. esperando a vez ----------
function Esperando({ vivo, aoVerFilme }: Parte) {
  const { p, et } = vivo;
  const pid = p.id;
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const pode = p.estado === 'esperando' && (p.serie as { pode_soltar?: boolean } | null | undefined)?.pode_soltar === true;
  const resto = restoDoRecado(et.unico).replace(/[^.!?]*\bconversa\b[^.!?]*[.!?]?/g, '').trim();
  const soltar = async () => {
    if (indo) return;
    setIndo(true); setErro('');
    const r = await Acoes.soltarDaSerie(pid);
    if (r.ok) { vivo.recarregar(); return; }
    setIndo(false);
    if (r.status === 401) irEntrar(pid); else setErro(semJargao(r.erro));
  };
  return (
    <Moldura vivo={vivo} titulo={semJargao(et.unico.frase)} acoes={
      <>
        {!pode && <p>Pode sair do aplicativo. Você não precisa fazer nada.</p>}
        {pode && <button type="button" className="lp-botao lp-botao--vez" disabled={indo} onClick={() => void soltar()} data-teste="comecar-agora">{indo ? 'Começando' : 'Começar este agora'}</button>}
      </>} aoVerFilme={aoVerFilme}>
      {resto && <p data-teste="frase">{resto.replace(/\ba equipe\b/g, 'o editor')}</p>}
      {erro && <p role="alert">{erro}</p>}
    </Moldura>
  );
}
